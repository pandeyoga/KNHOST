"""RQC-T8 — "Terapkan nasib" barang retur pemeriksaan dua tahap (`flow="qc2"`) per roll, sesudah QC Rancamalang.

Spesifikasi `docs/superpowers/specs/2026-12-16-retur-qc-dua-tahap-design.md` §5.5(7), §6.2 (`return_roll_fates`,
`customer_return_findings`), §7, §12, §14 P4/P7/P17. Usulan nasib di baris SPK: `return_qc2_bandung`; bacaan (panel,
temuan): `return_qc2_nasib_baca` (tiap berkas ≤ 400 baris).

PERIKSA tanpa tulisan: retur qc2 & roll klaim; nasib belum `done` (409 `NASIB_SUDAH_DITERAPKAN`); roll karantina retur
BERNILAI = uang pelanggan sudah diproses (409 `UANG_PELANGGAN_BELUM_DIPROSES`, P7); baris SPK ber-`grade_after` (409
`HASIL_QC_BELUM_ADA`, `return_qc2_flow.spk_lines`); usulan + koreksi `override` lolos `validate_line_extras`; periode
terbuka. Lalu klaim retur (`atomic_claim`) → dokumen `return_roll_fates` (`id = "<retur>:<roll>"`) `pending` dengan
potret qty dinilai / biaya / grade jual yang TIDAK PERNAH dipotret ulang → langkah idempoten `steps` (`started` ditulis
SEBELUM tulisan fisik pertama, `done` sesudahnya; keputusan terkunci begitu ada langkah `started`/`done`):
1. `adjust` — selisih qty QC − qty dinilai → panjang roll (CAS) + mutasi `return_qc_adjust` + jurnal
   `post_return_qc_qty_adjust` lewat `post_durable(field="adjust_gl_status")` (biaya satuan tetap, P4).
2. `value` — `stok`: `roll_state` quarantine → available dengan grade QC (semantik pelepasan karantina, sumber
   `quarantine_release` + `grade_history`; TANPA `grade_service.set_roll_grade`), penurunan nilai HANYA lewat
   `return_grade_impairment.record` (grade jual → grade QC), mutasi `quarantine_release`, pengarahan gudang.
   `buang`: quarantine → damaged + biaya 0 (pola scrap `release_quarantine`) + `post_inventory_writeoff` lewat
   `post_durable(field="writeoff_gl_status")`. `split` — `potong`: entri cutloss sintetis `qc2_<roll>` →
   `return_cutloss_split_service.execute(..., good_to_stock=True)`; pecah sudah `done` → `post_split_values` diulang.
3. Penyebab `pelanggan` → `customer_return_findings`. 4. `claim` — penyebab pemasok/makloon → baris draf klaim
   (`return_supplier_claim_service.step_from_fate`, idempoten per nasib).
5. `done` + `refresh_goods_stage`. Langkah yang melempar → `failed`; "Terapkan nasib" lagi meneruskan.
Grade jual = `grade_before` entri `return_history` retur ini di roll (cadangan: grade roll saat dinilai Finance).
"""
import logging
from typing import Any, Dict, List, Optional

from fastapi import HTTPException
from pymongo.errors import DuplicateKeyError

from core_utils import new_id, now_iso
from db import db
from services import return_qc2_flow as qflow
from services import roll_hold_service as _rh
from services import roll_state as _rs
from services.return_qc2_flow import galat
from services.return_qc2_nasib_baca import COLL, FINDINGS, QC_KEYS, nilai_tertunda, roll_no_of, stock_roll

_log = logging.getLogger(__name__)

SOURCE_ADJUST = "return_qc_qty_adjust"
JENIS = "nasib barang retur"
PESAN_BELUM_DIPROSES = "Nasib barang baru bisa diterapkan sesudah Finance memproses uang pelanggan untuk roll {roll}."
PESAN_BELUM_BERNILAI = ("Nilai roll {roll} belum masuk persediaan, biasanya karena bulannya terkunci saat barang diterima. Tekan Lanjutkan "
                        "di Posting Gagal, lalu terapkan nasibnya.")
PESAN_BELUM_QC = "Roll {roll} belum diperiksa di SPK QC retur."
PESAN_SUDAH = "Nasib roll {roll} sudah diterapkan ({nasib})."
PESAN_BUKAN_KLAIM = "Roll {roll} bukan roll klaim retur {nomor}."
PESAN_BUKAN_KARANTINA = "Roll {roll} tidak lagi di karantina retur (status {status}) — nasib tidak bisa diterapkan."
PESAN_DITAHAN = "Roll {roll} masih ditahan ({alasan}). Lepas tahanannya dulu, lalu terapkan nasibnya."
PESAN_BUANG = ("Membuang roll {roll} wajib beralasan (minimal 5 huruf) dan berfoto. {kurang}")
PESAN_BERHENTI = "Nasib roll {roll} berhenti di tengah: {galat} Tekan Terapkan nasib lagi untuk meneruskan."
PESAN_TERKUNCI = ("Nasib roll {roll} sudah mulai diterapkan ({nasib}) — usulan tidak bisa diubah lagi. Tekan Terapkan "
                  "nasib tanpa koreksi untuk meneruskan.")
#: isian usulan yang boleh dikoreksi Admin/QC saat menerapkan (`override`)
OVERRIDE_KEYS = ("fate", "grade", "cut_from", "cut_to", "cut_treatment", "cause", "finding")
EPS = 0.005


def fate_id(return_id: str, roll_id: str) -> str:
    return f"{return_id}:{roll_id}"


def _claims(ret: Dict[str, Any]) -> Dict[str, float]:
    return {r: float((it.get("roll_qtys") or {}).get(r) or 0) for it in ret.get("items") or []
            for r in it.get("roll_ids") or []}


def _sold_grade(ret: Dict[str, Any], roll: Dict[str, Any]) -> str:
    return next((h.get("grade_before") for h in reversed(roll.get("return_history") or [])
                 if h.get("return_id") == ret["id"] and h.get("grade_before")), "") or roll.get("grade") or "A"


def _decide(line: Dict[str, Any], override: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Usulan baris SPK (`qc2`) + koreksi `override` → keputusan tervalidasi (`validate_line_extras`; galat → 400)."""
    from services import return_qc2_bandung as bandung
    from services.inspection_service import InspectionError
    ov = {k: v for k, v in (override or {}).items() if k in OVERRIDE_KEYS and v is not None}
    usulan = {"grade": line.get("grade_after") or "", **(line.get("qc2") or {})}
    try:
        out = bandung.validate_line_extras({**usulan, **ov}, float(line.get("actual_qty") or 0))
    except InspectionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {**out, "override": bool(ov)}


def _steps_started(fate: Optional[Dict[str, Any]]) -> bool:
    return any(v in ("started", "done") for v in ((fate or {}).get("steps") or {}).values())


async def _set(fid: str, at: str, **fields: Any) -> Dict[str, Any]:
    await db[COLL].update_one({"id": fid}, {"$set": {**fields, "updated_at": at}})
    return await db[COLL].find_one({"id": fid}, {"_id": 0}) or {}


async def _movement(fate: Dict[str, Any], roll: Dict[str, Any], mtype: str, direction: str, qty: float,
                    notes: str, at: str) -> None:
    """Satu mutasi per (nasib, jenis) — percobaan ulang tidak menggandakan."""
    if await db.inventory_movements.find_one({"fate_id": fate["id"], "movement_type": mtype}, {"_id": 0, "id": 1}):
        return
    await db.inventory_movements.insert_one({
        "id": new_id("mov"), "product_id": roll.get("product_id"), "warehouse_id": roll.get("warehouse_id", ""),
        "owner_entity_id": roll.get("owner_entity_id", ""), "type": mtype, "movement_type": mtype,
        "direction": direction, "quantity": round(abs(float(qty or 0)), 2), "unit": roll.get("unit") or "",
        "roll_id": roll["id"], "qty_rolls": 1, "lot": roll.get("lot", ""), "ref_type": "sales_return",
        "ref_id": fate["return_id"], "source_document": fate.get("return_number", ""), "fate_id": fate["id"],
        "notes": notes, "timestamp": at, **({"adaptasi": True} if fate.get("adaptasi") else {})})


async def _rebuild(roll: Dict[str, Any]) -> None:
    from services.roll_service import rebuild_balance
    await rebuild_balance(roll.get("product_id"), roll.get("warehouse_id", ""), roll.get("owner_entity_id", ""))


def _ref(fate: Dict[str, Any]) -> Dict[str, str]:
    return {"type": "sales_return", "id": fate["return_id"], "no": fate.get("return_number", "")}


# ─── Jurnal (dipanggil juga oleh jalur ulang `posting_registry`) ─────────────────────────────────────────────────────
async def post_adjust(fate: Dict[str, Any], *, raise_on_fail: bool = False) -> Dict[str, Any]:
    """Jurnal koreksi panjang hasil QC lewat `post_durable(field="adjust_gl_status")`; idempoten per id nasib."""
    from services import gl_service as gl
    cur = await db[COLL].find_one({"id": fate["id"]}, {"_id": 0}) or fate
    return await gl.post_durable(COLL, cur["id"], lambda: gl.post_return_qc_qty_adjust(fate=cur),
                                 source_type=SOURCE_ADJUST, source_id=cur["id"], field="adjust_gl_status",
                                 raise_on_fail=raise_on_fail, tanpa_jurnal=bool(cur.get("adaptasi")))


async def post_writeoff(fate: Dict[str, Any], *, raise_on_fail: bool = False) -> Dict[str, Any]:
    """Jurnal hapus-buku roll yang dibuang (Dr beban penghapusan / Cr persediaan, jalur `inventory_writeoff` yang ada,
    sumber = roll) lewat `post_durable(field="writeoff_gl_status")`; idempoten per roll."""
    from services import gl_service as gl
    cur = await db[COLL].find_one({"id": fate["id"]}, {"_id": 0}) or fate
    sid = cur["stock_roll_id"]
    return await gl.post_durable(
        COLL, cur["id"], lambda: gl.post_inventory_writeoff(
            roll_id=sid, entity_id=cur.get("entity_id", ""), amount=float(cur.get("writeoff_amount") or 0),
            reason="nasib QC retur: dibuang", label=cur.get("label", "")),
        source_type="inventory_writeoff", source_id=sid, field="writeoff_gl_status", raise_on_fail=raise_on_fail,
        tanpa_jurnal=bool(cur.get("adaptasi")))


# ─── Langkah ────────────────────────────────────────────────────────────────────────────────────────────────────────
async def _adjust(fate: Dict[str, Any], who: str, at: str) -> Dict[str, Any]:
    delta = round(float(fate["qty_qc"]) - float(fate["qty_valued"]), 2)
    if abs(delta) <= EPS:
        return await _set(fate["id"], at, **{"steps.adjust": "skip"})
    fate = await _set(fate["id"], at, adjust_qty=delta, **{"steps.adjust": "started"},
                      adjust_amount=round(abs(delta) * float(fate.get("unit_cost") or 0), 2))
    roll = await db.inventory_rolls.find_one({"id": fate["stock_roll_id"]}, {"_id": 0}) or {}
    qc = float(fate["qty_qc"])
    if abs(float(roll.get("length_remaining") or 0) - qc) > EPS:
        uc, base = float(roll.get("unit_cost") or 0), float(roll.get("base_unit_cost") or 0)
        res = await db.inventory_rolls.update_one(
            {"id": roll.get("id") or "", "status": "quarantine", "length_remaining": roll.get("length_remaining")},
            {"$set": {"length": qc, "length_remaining": qc, "updated_at": at,
                      "length_initial": max(qc, float(roll.get("length_initial") or 0)),
                      "landed_cost_total": round(max(uc - base, 0.0) * qc, 2)}})
        if not res.matched_count:
            raise ValueError(f"Roll {fate.get('stock_roll_no') or fate['roll_no']} berubah bersamaan — muat ulang.")
    await _movement(fate, roll, "return_qc_adjust", "in" if delta > 0 else "out", delta,
                    f"Koreksi panjang hasil QC retur {fate.get('return_number', '')}: {fate['qty_valued']:g} → {qc:g}",
                    at)
    await _rebuild(roll)
    await post_adjust(fate)   # gagal → `adjust_gl_status=failed` (panel Posting Gagal), tidak melempar
    return await _set(fate["id"], at, **{"steps.adjust": "done"})   # G7-T2 — terakhir: mati sebelum ini = langkahnya diulang


async def _stok(ret: Dict[str, Any], fate: Dict[str, Any], who: str, at: str) -> Dict[str, Any]:
    from services import grade_service
    from services import return_grade_impairment as _rgi
    roll = await db.inventory_rolls.find_one({"id": fate["stock_roll_id"]}, {"_id": 0}) or {}
    grade, old = fate["grade"], roll.get("grade") or "A"
    if roll.get("status") == "quarantine":
        extra = {"qc_status": "released", "grade": grade, "released_by": who, "released_at": at,
                 "return_fate_id": fate["id"]}
        hist = None
        if grade != old:
            extra.update(regraded_from=old, regraded_at=at, grade_source="quarantine_release", grade_updated_at=at)
            hist = grade_service.history_entry(old, grade, "quarantine_release",
                                               f"Nasib QC retur {fate.get('return_number', '')}: masuk stok",
                                               {"name": who}, {"roll_no": roll.get("roll_no", "")})
        await _set(fate["id"], at, **{"steps.value": "started"})
        if not await _rs.transition(roll["id"], "available", from_="quarantine", actor=who,
                                    action="return_qc2_fate_stock", ref=_ref(fate), extra_set=extra,
                                    reason=f"nasib QC retur {fate.get('return_number', '')}: masuk stok grade {grade}",
                                    push={"grade_history": hist} if hist else None):
            raise ValueError(f"Roll {roll.get('roll_no', '')} berubah bersamaan — muat ulang.")
    elif not (roll.get("status") in ("available", _rh.HOLD_STATUS) and roll.get("return_fate_id") == fate["id"]):
        raise ValueError(PESAN_BUKAN_KARANTINA.format(roll=roll.get("roll_no", ""), status=roll.get("status")))
    # G7-T2 — juga untuk roll yang sudah lepas sebelum prosesnya mati: mutasi dan saldonya mungkin belum tertulis.
    await _movement(fate, roll, "quarantine_release", "internal", roll.get("length_remaining"),
                    f"Nasib QC retur → {'ditahan' if _rh.aktif(roll) else 'tersedia'} (grade {grade})", at)
    await _rebuild(roll)
    imp = await _rgi.record(ret, roll, fate["sold_grade"], grade, who,
                            tanpa=bool(fate.get("adaptasi"))) if grade != fate["sold_grade"] else None
    fate = await _set(fate["id"], at, impairment_amount=float((imp or {}).get("amount") or 0),
                      **{"steps.value": "done"})
    # KODE Task 7 (P-13) — roll masuk stok ber-grade lain dari grade kode produknya → varian grade-nya (mode kait)
    from services import grade_variant_service as _gvs
    await _gvs.selaraskan_roll([roll["id"]], actor={"name": who},
                               reason=f"Nasib QC retur {fate.get('return_number', '')}: masuk stok",
                               source="quarantine_release")
    await _route(ret, [roll["id"]], who)
    return fate


async def _buang(fate: Dict[str, Any], who: str, at: str) -> Dict[str, Any]:
    from services import roll_cost_history as _rch
    roll = await db.inventory_rolls.find_one({"id": fate["stock_roll_id"]}, {"_id": 0}) or {}
    if roll.get("status") == "quarantine":
        uc, base = float(roll.get("unit_cost") or 0), float(roll.get("base_unit_cost") or 0)
        amount = round(float(roll.get("length_remaining") or 0) * uc, 2)
        fate = await _set(fate["id"], at, writeoff_amount=amount, **{"steps.value": "started"})
        # PK-27 (IV-02) — nilai roll keluar dari 1-1300 lewat jurnal hapus-buku → roll bernilai 0 di tulisan yang sama
        extra = {"qc_status": "released", "released_by": who, "released_at": at, "return_fate_id": fate["id"],
                 "length_remaining": 0, "disposed_qty": roll.get("length_remaining"), "disposed_at": at, "writeoff_reason": fate.get("alasan") or "",
                 "writeoff_amount": amount, "writeoff_at": at, "writeoff_unit_cost": uc,
                 "writeoff_base_unit_cost": base,
                 "unit_cost": 0.0, "base_unit_cost": 0.0, "landed_cost_total": 0.0}
        if not await _rs.transition(roll["id"], "damaged", from_="quarantine", actor=who, ref=_ref(fate),
                                    action="return_qc2_fate_scrap", extra_set=extra,
                                    reason=f"nasib QC retur {fate.get('return_number', '')}: dibuang" + (f", {fate['alasan']}" if fate.get("alasan") else "")):
            raise ValueError(f"Roll {roll.get('roll_no', '')} berubah bersamaan — muat ulang.")
    elif not (roll.get("status") == "damaged" and roll.get("return_fate_id") == fate["id"]):
        raise ValueError(PESAN_BUKAN_KARANTINA.format(roll=roll.get("roll_no", ""), status=roll.get("status")))
    # G7-T2 — juga untuk roll yang sudah dibuang sebelum prosesnya mati: catatan dan jurnalnya mungkin belum tertulis.
    qty = roll["disposed_qty"] if roll.get("disposed_qty") is not None else roll.get("length_remaining")   # sesudah dibuang sisanya nol
    await _rch.record({**roll, "length_remaining": qty, "unit_cost": roll.get("writeoff_unit_cost", roll.get("unit_cost"))}, 0.0, "scrap_writeoff", actor=who,
                      ref_type="sales_return", ref_id=fate["return_id"], ref_number=fate.get("return_number", ""),
                      note="nasib QC retur: dibuang", kunci=f"{fate['id']}_buang")
    await _movement(fate, roll, "quarantine_scrap", "internal", qty,
                    "Nasib QC retur → dibuang (hapus-buku)", at)
    await _rebuild(roll)
    await post_writeoff(fate)   # gagal → `writeoff_gl_status=failed` (panel Posting Gagal), tidak melempar
    return await _set(fate["id"], at, **{"steps.value": "done"})


async def _potong(ret: Dict[str, Any], fate: Dict[str, Any], actor: Dict[str, Any], at: str) -> Dict[str, Any]:
    from services import return_cutloss_split_service as split_svc
    ctl = f"qc2_{fate['roll_id']}"
    nama = next((it.get("product_name", "") for it in ret.get("items") or [] if fate["roll_id"] in
                 (it.get("roll_ids") or [])), "")
    qty = round(float(fate["cut_to"]) - float(fate["cut_from"]), 4)
    # entri lengkap (`product_id`, `qty_base`) supaya pembaca cutloss lama (`return_compensation_service.preview`) aman
    entry = {"id": ctl, "source": "qc2", "fate_id": fate["id"], "roll_id": fate["stock_roll_id"],
             "claim_roll_id": fate["roll_id"], "product_id": fate.get("product_id", ""),
             "product_name": nama, "defect_from": fate["cut_from"],
             "defect_to": fate["cut_to"], "defect_yard": qty, "qty_base": qty, "unit_base": fate.get("unit", ""),
             "treatment": fate["cut_treatment"], "good_grade": fate["grade"], "sold_grade": fate["sold_grade"],
             "tanpa_jurnal": bool(fate.get("adaptasi")),   # G1-I — keputusan nasibnya ikut ke pecah roll
             "note": "Nasib QC retur: potong bagian cacat", "recorded_by": actor.get("name", ""),
             "recorded_by_id": actor.get("id", ""), "recorded_at": at}
    await _set(fate["id"], at, **{"steps.split": "started"})
    await db.sales_returns.update_one({"id": ret["id"], "cutloss.id": {"$ne": ctl}}, {"$push": {"cutloss": entry}})
    ret = await db.sales_returns.find_one({"id": ret["id"]}, {"_id": 0}) or ret
    split = await split_svc.execute(ret, ctl, actor, good_to_stock=True)   # percobaan yang berhenti diteruskan dari rencananya
    pieces = [{k: p.get(k) for k in ("kind", "treatment", "from", "to", "qty", "unit", "grade", "value",
                                     "impairment_amount", "roll_id", "roll_no", "status")} for p in split["pieces"]]
    fate = await _set(fate["id"], at, split={"ctl_id": ctl, "pieces": pieces, "summary": split.get("summary", "")},
                      impairment_amount=round(sum(float(p.get("impairment_amount") or 0) for p in pieces), 2),
                      **{"steps.split": "done"})
    await _route(ret, [p["roll_id"] for p in pieces if p.get("status") == "available"], actor.get("name", ""))
    return fate


async def _route(ret: Dict[str, Any], roll_ids: List[str], who: str) -> None:
    """Pengarahan gudang roll yang lepas (pola `release_quarantine`); gagal tidak menggagalkan nasib yang final."""
    from services import return_service as rs
    try:
        await rs.route_released_return_rolls(roll_ids, ret, who)
    except Exception as exc:  # noqa: BLE001
        _log.warning("[rqc] pengarahan roll nasib retur %s gagal: %s", ret.get("number"), exc)


async def _finding(ret: Dict[str, Any], fate: Dict[str, Any], who: str, by_id: str, at: str) -> None:
    """Penyebab "Kesalahan pelanggan" → satu temuan di kartu pelanggan per (retur, roll). Uang tidak berubah."""
    if await db[FINDINGS].find_one({"return_id": fate["return_id"], "roll_id": fate["roll_id"]}, {"_id": 0, "id": 1}):
        return
    try:
        await db[FINDINGS].insert_one({
            "id": fate["id"], "customer_id": ret.get("customer_id", ""), "customer_name": ret.get("customer_name", ""),
            "entity_id": ret.get("entity_id", ""), "return_id": ret["id"], "return_number": ret.get("number", ""),
            "roll_id": fate["roll_id"], "roll_no": fate["roll_no"], "product_id": fate.get("product_id", ""),
            "note": fate.get("finding", ""), "qty_claim": fate["qty_claim"], "qty_qc": fate["qty_qc"],
            "unit": fate.get("unit", ""), "fate": fate["fate"], "by": who, "by_id": by_id, "at": at})
    except DuplicateKeyError:   # penerap bersamaan / percobaan ulang
        return


# ─── Pintu ──────────────────────────────────────────────────────────────────────────────────────────────────────────
async def _start(ret: Dict[str, Any], roll_id: str, stock: Dict[str, Any], line: Dict[str, Any],
                 decision: Optional[Dict[str, Any]], who: str, by_id: str, at: str) -> Dict[str, Any]:
    """Dokumen nasib `pending` (baru), atau dokumen yang ada (lanjutan) — keputusan & potret diganti hanya bila belum
    ada langkah yang selesai. Dipanggil di bawah klaim retur (satu penerap per retur)."""
    fid = fate_id(ret["id"], roll_id)
    num, no = ret.get("number", ""), line.get("roll_no") or await roll_no_of(roll_id)
    snap = {"stock_roll_id": stock["id"], "stock_roll_no": stock.get("roll_no", ""),
            "qty_valued": round(float(stock.get("length_remaining") or 0), 2),
            "qty_qc": round(float(line["actual_qty"]) if line.get("actual_qty") is not None
                            else float(stock.get("length_remaining") or 0), 2),
            "unit_cost": float(stock.get("unit_cost") or 0), "base_unit_cost": float(stock.get("base_unit_cost") or 0),
            "sold_grade": _sold_grade(ret, stock), "line_id": line.get("id", ""),
            "qc": {k: line.get(k) for k in QC_KEYS}}
    cur = await db[COLL].find_one({"id": fid}, {"_id": 0})
    if cur:   # potret (qty dinilai, biaya, grade jual) TIDAK dipotret ulang; keputusan hanya sebelum langkah dimulai
        if decision and not _steps_started(cur) and cur.get("status") != "done":
            return await _set(fid, at, **decision, steps=_steps(decision["fate"]), status="pending", error="")
        return cur
    from services.adaptasi_service import penyesuaian_tanpa_jurnal   # G1-I — diputuskan sekali, sebelum roll berubah
    if await penyesuaian_tanpa_jurnal(stock.get("owner_entity_id") or ret.get("entity_id") or ""):
        snap["adaptasi"] = True
    doc = {"id": fid, "return_id": ret["id"], "return_number": num, "entity_id": ret.get("entity_id", ""),
           "customer_id": ret.get("customer_id", ""), "roll_id": roll_id, "roll_no": no,
           "product_id": stock.get("product_id", ""), "unit": stock.get("unit", ""), "label": f"{num} · roll {no}",
           "qty_claim": round(_claims(ret).get(roll_id, 0.0), 2), **snap, **(decision or {}),
           "adjust_qty": 0.0, "adjust_amount": 0.0, "impairment_amount": 0.0, "writeoff_amount": 0.0, "split": None,
           "steps": _steps((decision or {}).get("fate", "")), "status": "pending", "error": "",
           "adjust_gl_status": "", "writeoff_gl_status": "", "by": who, "by_id": by_id, "created_at": at,
           "updated_at": at}
    try:
        await db[COLL].insert_one(dict(doc))
    except DuplicateKeyError:   # indeks unik (retur, roll): penerap lain menang
        return await db[COLL].find_one({"id": fid}, {"_id": 0}) or doc
    return doc


def _steps(fate: str) -> Dict[str, str]:
    """Langkah yang berlaku untuk nasib ini ("" = belum; "skip" = tidak berlaku)."""
    return {"adjust": "", "value": "" if fate in ("stok", "buang") else "skip",
            "split": "" if fate == "potong" else "skip"}


async def _run(ret: Dict[str, Any], fate: Dict[str, Any], actor: Dict[str, Any], at: str) -> Dict[str, Any]:
    who = actor.get("name") or actor.get("email") or ""
    steps = fate.get("steps") or {}
    if steps.get("adjust") not in ("done", "skip"):
        fate = await _adjust(fate, who, at)
    if fate["fate"] == "stok" and steps.get("value") != "done":
        fate = await _stok(ret, fate, who, at)
    elif fate["fate"] == "buang" and steps.get("value") != "done":
        fate = await _buang(fate, who, at)
    elif fate["fate"] == "potong" and steps.get("split") != "done":
        fate = await _potong(ret, fate, actor, at)
    if fate.get("cause") == "pelanggan":
        await _finding(ret, fate, who, actor.get("id", ""), at)
    if fate.get("cause") in ("pemasok", "makloon") and steps.get("claim") != "done":   # RQC-T9 — draf klaim pihak
        from services import return_supplier_claim_service as klaim
        fate = await klaim.step_from_fate(ret, fate, actor, at)
    return await _set(fate["id"], at, status="done", done_at=at, error="")


def _wajib_bukti_buang(ret: Dict[str, Any], line: Dict[str, Any], alasan: str, no: str) -> None:
    """PP-06 (PG-450) — syaratnya sama dengan Buang di Tujuan barang retur: alasan, dan foto dari SPK QC-nya atau dari lampiran returnya."""
    from input_rules import reason_problem
    if reason_problem(alasan):
        raise galat(400, "ALASAN_WAJIB", PESAN_BUANG.format(roll=no, kurang="Tulis alasannya."))
    foto = [*(line.get("qc_photos") or []), *(line.get("photos") or [])] or [
        a for a in [*(ret.get("attachments") or []), *(ret.get("disposition_photos") or [])]
        if not a.get("is_deleted") and str(a.get("content_type") or "").startswith("image/")]
    if not foto:
        raise galat(400, "FOTO_WAJIB", PESAN_BUANG.format(roll=no, kurang="Tambahkan fotonya di SPK QC retur ini, atau di lampiran returnya."))


async def apply_fate(return_id: str, roll_id: str, actor: Dict[str, Any], *, override: Optional[Dict[str, Any]] = None,
                     sekarang: Optional[str] = None, alasan: Optional[str] = "") -> Dict[str, Any]:
    """Terapkan nasib QC satu roll retur qc2 (lihat docstring modul). Izin `sales_return.treat_cutloss` diperiksa
    router. → dokumen `return_roll_fates`."""
    from services import atomic_claim as saga
    from services.book_date import periksa_periode_dokumen_409
    at = sekarang or now_iso()
    who = actor.get("name") or actor.get("email") or ""
    ret = await db.sales_returns.find_one({"id": return_id}, {"_id": 0})
    if not ret:
        raise HTTPException(status_code=404, detail="Retur tidak ditemukan")
    qflow.wajib_qc2(ret)
    no = await roll_no_of(roll_id)
    if roll_id not in _claims(ret):
        raise HTTPException(status_code=404, detail=PESAN_BUKAN_KLAIM.format(roll=no, nomor=ret.get("number", "")))
    from services.return_qc2_bandung import FATES
    fate = await db[COLL].find_one({"id": fate_id(return_id, roll_id)}, {"_id": 0})
    if fate and fate.get("status") == "done":
        raise galat(409, "NASIB_SUDAH_DITERAPKAN", PESAN_SUDAH.format(roll=no, nasib=FATES.get(fate["fate"], "-")))
    if roll_id in qflow.diskon_roll_ids(ret):
        raise galat(409, "ROLL_TIDAK_KEMBALI", qflow.PESAN_TIDAK_KEMBALI.format(roll=no))
    stock = (await db.inventory_rolls.find_one({"id": fate["stock_roll_id"]}, {"_id": 0}) if fate
             else await stock_roll(return_id, roll_id))
    if not stock:
        from services.return_qc2_nasib_baca import stok_gagal   # RQC-FIX T4 — jalan perbaikan yang tampil
        pesan = "" if fate else await stok_gagal(ret, roll_id, no)
        if pesan:
            raise galat(409, "PENERIMAAN_STOK_GAGAL", pesan)
        if await nilai_tertunda(ret, roll_id):   # P2-C
            raise galat(409, "NILAI_BELUM_MASUK", PESAN_BELUM_BERNILAI.format(roll=no))
        raise galat(409, "UANG_PELANGGAN_BELUM_DIPROSES", PESAN_BELUM_DIPROSES.format(roll=no))
    if not fate and stock.get("status") == _rh.HOLD_STATUS and _rh.aktif(stock):
        alasan = "; ".join(str(v.get("reason") or "") for v in _rh.aktif(stock).values())
        raise HTTPException(status_code=409, detail=PESAN_DITAHAN.format(roll=no, alasan=alasan))
    if not fate and stock.get("status") != "quarantine":
        raise HTTPException(status_code=409, detail=PESAN_BUKAN_KARANTINA.format(roll=no, status=stock.get("status")))
    if not fate:
        from services import retur_beli_roll
        try:
            await retur_beli_roll.tolak_bila_dipegang([stock])   # P2-A
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
    line = (await qflow.spk_lines(ret, db)).get(roll_id) or {}
    if not line.get("grade_after"):
        raise galat(409, "HASIL_QC_BELUM_ADA", PESAN_BELUM_QC.format(roll=no))
    decision = None if _steps_started(fate) else _decide(line, override)
    if decision is None and override:   # langkah sudah dimulai: keputusan tersimpan terkunci
        ov = [k for k, v in override.items() if k in OVERRIDE_KEYS and v is not None]
        baru = _decide(line, override)
        if any(baru.get(k) != fate.get(k) for k in ov):
            raise HTTPException(status_code=409,
                                detail=PESAN_TERKUNCI.format(roll=no, nasib=FATES.get(fate["fate"], "-")))
    if decision and decision.get("fate") == "buang" and alasan is not None:   # None = niat dari sebelum aturan ini, sudah diputus orang
        _wajib_bukti_buang(ret, line, alasan, no)
        decision["alasan"] = alasan.strip()
    await periksa_periode_dokumen_409(ret.get("entity_id") or "", None, jenis=JENIS)
    await saga.claim("sales_returns", return_id, "sales_return_qc2_fate", precondition={"status": ret["status"]},
                     actor=who, niat={"roll_id": roll_id, "override": override, "alasan": alasan,   # G7-T2 — mati di tengah diteruskan
                                      "pelaku": {k: actor.get(k) for k in ("id", "name", "email", "role")}})
    try:
        fate = await _start(ret, roll_id, stock, line, decision, who, actor.get("id", ""), at)
        if fate.get("status") == "done":   # penerap lain selesai lebih dulu (di sela PERIKSA dan klaim)
            raise galat(409, "NASIB_SUDAH_DITERAPKAN", PESAN_SUDAH.format(roll=no, nasib=FATES.get(fate["fate"], "-")))
        try:
            fate = await _run(ret, fate, actor, at)
        except HTTPException:
            raise
        except Exception as exc:  # noqa: BLE001 — langkah berhenti: tercatat, ulang meneruskan
            _log.error("[rqc] nasib %s berhenti: %s", fate.get("id"), exc)
            await db[COLL].update_one({"id": fate["id"], "status": {"$ne": "done"}}, {"$set": {
                "status": "failed", "error": str(exc)[:300], "failed_at": at, "updated_at": at}})
            raise HTTPException(status_code=409, detail=PESAN_BERHENTI.format(roll=no, galat=str(exc)[:300]))
    finally:
        await saga.release("sales_returns", return_id)
        await qflow.refresh_goods_stage(return_id)
    return fate


async def lanjutkan(doc: Dict[str, Any], _aktor: Dict[str, Any]) -> Dict[str, Any]:
    """G7-T2 — nasib yang servernya mati di tengah: langkahnya tersimpan di dokumen nasibnya, jadi pintunya dijalankan lagi."""
    from services import niat as _niat

    async def kerja(ret: Dict[str, Any], n: Dict[str, Any]) -> Dict[str, Any]:
        fate = await db[COLL].find_one({"id": fate_id(ret["id"], n["roll_id"])}, {"_id": 0})
        if (fate or {}).get("status") == "done":   # tinggal kuncinya
            await qflow.refresh_goods_stage(ret["id"])
            return fate
        return await apply_fate(ret["id"], n["roll_id"], n["pelaku"], override=n["override"], alasan=n.get("alasan"))
    return await _niat.teruskan("sales_returns", doc, "sales_return_qc2_fate", kerja)
