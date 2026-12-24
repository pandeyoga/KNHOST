"""RQC-T4 — nilai barang retur qc2 SEJAK NOTA KREDIT (spec §5.5(3), §6.2, §7; keputusan pemilik RQ-6 membalik D5).

Finance memproses uang pelanggan sebelum QC Rancamalang. Di langkah stok penyelesaian per roll
(`return_roll_settlement_service._apply`, cabang qc2) tiap roll yang kembali ke stok dinilai pada biaya nota kreditnya
(potret biaya Surat Jalan `return_service.return_unit_cost`, PK-27 — dibawa baris rencana `unit_cost`/`base_unit_cost`):

* roll yang SUDAH di gudang KN (karantina retur terbuka hasil pindai, `return_intake_service.find_open`) → dinilai
  langsung lewat `_restock_returned_items(..., cost_override=…, only_intake=…)` (hanya roll karantina itu, CAS
  `finalize`, tanpa roll cadangan) → `cogs_stock` (Dr Persediaan / Cr HPP);
* roll yang BELUM di gudang KN → satu baris `return_transit_values` (buku pembantu akun 1-1320, status `open`, id tetap
  `rtv_<retur>_<roll>_<penyelesaian>`) → `cogs_transit` (Dr Persediaan retur dalam perjalanan / Cr HPP). Sesudah baris
  disisip karantina retur dicek ULANG: roll yang dipindai diterima di sela itu langsung didaratkan (`land_transit`,
  keputusan pelaksanaan 4); CAS `open → landed` (+ klaim penilaian `value_state`) dan CAS karantina
  `received → valued` pada roll `landed_roll_id` menjamin sekali.

Pembagian akun ditetapkan DI SINI (pratinjau hanya memperkirakan, `estimate_split`) dan disimpan ke rencana penyelesaian
sebelum nota kredit dijurnal (`apply_valuation`), sehingga jurnal (`journal_kwargs`) dan Ulang Posting memakai angka yang
sama. Idempoten per roll: `settlements.$.restocked` + baris transit ber-id tetap + karantina yang sudah `valued`.
"""
import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from core_utils import from_cents, now_iso, to_cents
from db import db
from services import return_intake_service as _intake

_log = logging.getLogger(__name__)

TRANSIT_KEY = "retur.persediaan_perjalanan"
COLL = "return_transit_values"
SOURCE_LANDING = "return_transit_landing"

#: pilihan per roll yang tidak ditawarkan di alur qc2 (spec §5.5(3), P6) — alasan tampil di layar Finance
WHY_CUTLOSS = "Tidak dipakai di alur pemeriksaan dua tahap — potongan cacat ditentukan QC Rancamalang."
WHY_TOLAK = "Penolakan roll diputus sebelum persetujuan (Terima/tolak per roll)."
WHY_TUKAR = "Kebijakan retur tidak mengizinkan tukar barang."
BASIS_QC2 = ("Harga transaksi neto efektif SO asal × panjang Surat Jalan / perkiraan disetujui (pemeriksaan dua tahap) · "
             "nominal Finance (diskon)")


def transit_id(return_id: str, roll_id: str, settlement_id: str) -> str:
    return f"rtv_{return_id}_{roll_id}_{settlement_id}"


# ─── Pilihan per roll & pratinjau ───────────────────────────────────────────────────────────────────────────────────
def qc2_options(opts: List[Dict[str, Any]], exchange_ok: bool) -> List[Dict[str, Any]]:
    """Pilihan Finance qc2: Pengembalian Dana / Store Credit / Tukar Barang sah saat `approved` tanpa syarat terima/QC;
    Diskon = aturan lama; Cutloss dan Tolak klaim tidak ditawarkan."""
    why = {"refund": "", "store_credit": "", "exchange": "" if exchange_ok else WHY_TUKAR,
           "cutloss": WHY_CUTLOSS, "reject": WHY_TOLAK}
    return [{**o, "ok": not why[o["value"]], "why": why[o["value"]]} if o["value"] in why else o for o in opts]


async def estimate_split(ret: Dict[str, Any], lines: List[Dict[str, Any]], cogs: float) -> Dict[str, Any]:
    """Pratinjau qc2 (tanpa tulisan): HPP balik roll yang SEKARANG di karantina retur terbuka → persediaan, sisanya →
    transit. Hanya perkiraan; pembagian sebenarnya ditetapkan `value_at_credit` di langkah stok.
    → argumen jurnal `{"cogs", "cogs_transit", "transit_account"}`."""
    from services import gl_service as gl
    stok = 0
    for ln in lines:
        if to_cents(ln.get("cogs") or 0) and await _intake.find_open(ret["id"], ln.get("roll_id", "")):
            stok += to_cents(ln["cogs"])
    return {"cogs": from_cents(stok), "cogs_transit": from_cents(to_cents(cogs) - stok),
            "transit_account": await gl.account_for(TRANSIT_KEY, ret.get("entity_id") or None)}


async def journal_kwargs(ret: Dict[str, Any], plan: Dict[str, Any]) -> Dict[str, Any]:
    """Argumen HPP jurnal nota kredit qc2 dari rencana yang SUDAH ditetapkan langkah stok (`apply_valuation`)."""
    from services import gl_service as gl
    if not plan.get("stock_split_at"):
        raise ValueError("Pembagian HPP persediaan / dalam perjalanan belum ditetapkan — lengkapi penyelesaian dulu.")
    return {"cogs": float(plan["cogs_stock"]), "cogs_transit": float(plan["cogs_transit"]),
            "transit_account": await gl.account_for(TRANSIT_KEY, ret.get("entity_id") or None)}


# ─── Langkah stok ───────────────────────────────────────────────────────────────────────────────────────────────────
def _item(ret: Dict[str, Any], row: Dict[str, Any], qty: float, intake: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Satu baris restock untuk satu roll: qty = qty nota kredit; grade & cacat tetap milik roll (QC belum ada)."""
    it = (ret.get("items") or [])[int(row.get("item_index") or 0)]
    rid = row["roll_id"]
    roll = intake or {}
    return {**it, "roll_ids": [rid], "roll_qtys": {rid: (it.get("roll_qtys") or {}).get(rid, qty)},
            "quantity_returned": qty, "condition": row.get("condition") or it.get("condition", "ok"),
            "inspection": {"grade": roll.get("grade") or "A", "defects": list(roll.get("defects") or []),
                           "roll_actuals": {rid: qty}}}


async def _value_intake(ret: Dict[str, Any], row: Dict[str, Any], qty: float, intake_id: str, uc: float,
                        base: float, sekarang: Optional[str] = None) -> bool:
    """Nilai SATU roll karantina retur tertentu (`intake_id`) pada biaya nota: `_restock_returned_items(...,
    cost_override, only_intake)` → `return_intake_service.finalize` (CAS `received → valued`) TANPA jalur roll utuh /
    anak cadangan — penilai yang kalah CAS tidak membuat roll kedua. Dokumen retur dibaca ulang (lokasi pindai terbaru).
    → True bila roll itu kini bernilai (oleh panggilan ini atau penilai lain)."""
    from services import return_service as rs
    intake = await db.inventory_rolls.find_one({"id": intake_id}, {"_id": 0})
    if intake and _intake.state_of(intake) == "received":
        ret = await db.sales_returns.find_one({"id": ret["id"]}, {"_id": 0}) or ret
        await rs._restock_returned_items(ret, [_item(ret, row, qty, intake)], sekarang or now_iso(),
                                         owner_entity_id=ret.get("entity_id", ""), cost_override=(uc, base),
                                         only_intake=intake_id)
    roll = await db.inventory_rolls.find_one({"id": intake_id}, {"_id": 0, _intake.KEY: 1})
    return _intake.state_of(roll) == "valued"


async def _valued(return_id: str, roll_id: str) -> bool:
    """Karantina retur roll klaim ini sudah dinilai (percobaan sebelumnya berhenti sebelum penanda `restocked`)."""
    return bool(await db.inventory_rolls.find_one(
        {f"{_intake.KEY}.return_id": return_id, f"{_intake.KEY}.source_roll_id": roll_id,
         f"{_intake.KEY}.state": "valued"}, {"_id": 0, "id": 1}))


async def _insert_transit(ret: Dict[str, Any], settlement_id: str, row: Dict[str, Any], qty: float, uc: float,
                          base: float, actor: str, now: str) -> Dict[str, Any]:
    tid = transit_id(ret["id"], row["roll_id"], settlement_id)
    doc = {"id": tid, "return_id": ret["id"], "return_number": ret.get("number", ""),
           "entity_id": ret.get("entity_id", ""), "settlement_id": settlement_id, "roll_id": row["roll_id"],
           "roll_no": row.get("roll_no", ""), "item_index": int(row.get("item_index") or 0),
           "product_id": row.get("product_id", ""), "qty": round(qty, 4), "unit": row.get("unit", ""),
           "unit_cost": round(uc, 4), "base_unit_cost": round(base, 4), "amount": round(qty * uc, 2),
           "condition": row.get("condition") or "ok", "status": "open", "value_state": "pending", "landed_roll_id": "",
           "landed_warehouse_id": "", "landed_at": "", "gl_status": "", "gl_error": "", "journal_entry_id": "",
           "loss_gl_status": "", "loss_gl_error": "", "loss_journal_entry_id": "", "created_by": actor,
           "created_at": now, "updated_at": now}
    try:
        await db[COLL].insert_one(dict(doc))
    except DuplicateKeyError:   # percobaan ulang / balapan: baris yang sudah ada dipakai
        return await db[COLL].find_one({"id": tid}, {"_id": 0}) or doc
    return doc


async def value_at_credit(ret: Dict[str, Any], settlement_id: str, rows: List[Dict[str, Any]],
                          actor: Dict[str, Any], *, sekarang: Optional[str] = None) -> Dict[str, float]:
    """Langkah stok qc2 satu penyelesaian (lihat docstring modul). `rows` = `plan["rolls"]`. Idempoten per roll.
    → `{"cogs_stock", "cogs_transit"}` (Σ qty × biaya nota per roll, sesuai tempat roll saat stok ditulis)."""
    now = sekarang or now_iso()
    who = actor.get("name", "")
    ev = next((e for e in ret.get("settlements") or [] if e.get("id") == settlement_id), {})
    done = set(ev.get("restocked") or [])
    stok = transit = 0
    for row in rows:
        qty = float(row.get("qty_stock") or 0)
        if qty <= 0:
            continue
        rid = row["roll_id"]
        uc, base = float(row.get("unit_cost") or 0), float(row.get("base_unit_cost") or 0)
        tr = await db[COLL].find_one({"id": transit_id(ret["id"], rid, settlement_id)}, {"_id": 0})
        if tr is None and rid not in done and not await _valued(ret["id"], rid):
            intake = await _intake.find_open(ret["id"], rid)
            if intake:   # sudah di gudang KN → dinilai sekarang
                if not await _value_intake(ret, row, qty, intake["id"], uc, base, now):
                    raise ValueError(f"Roll {row.get('roll_no') or rid} berubah bersamaan sehingga nilainya belum "
                                     "tertulis — tekan Lengkapi untuk meneruskan penyelesaian.")
            else:        # belum di gudang KN → nilai dalam perjalanan
                tr = await _insert_transit(ret, settlement_id, row, qty, uc, base, who, now)
        if tr is not None and tr.get("status") == "open" and await _intake.find_open(ret["id"], rid):
            await land_transit(ret, tr, who, sekarang=now)   # diterima di sela langkah ini (keputusan pelaksanaan 4)
        if tr is not None:
            transit += to_cents(round(qty * uc, 2))
        else:
            stok += to_cents(round(qty * uc, 2))
        if rid not in done:
            await db.sales_returns.update_one({"id": ret["id"], "settlements.id": settlement_id},
                                              {"$addToSet": {"settlements.$.restocked": rid},
                                               "$unset": {"quarantine_released": ""}})
            done.add(rid)
    return {"cogs_stock": from_cents(stok), "cogs_transit": from_cents(transit)}


async def apply_valuation(ret: Dict[str, Any], settlement_id: str, plan: Dict[str, Any],
                          actor: Dict[str, Any], *, sekarang: Optional[str] = None) -> Dict[str, Any]:
    """`value_at_credit` lalu pembagian HPP disimpan ke rencana penyelesaian SEBELUM nota kredit dijurnal. → rencana."""
    at = sekarang or now_iso()
    figs = await value_at_credit(ret, settlement_id, plan["rolls"], actor, sekarang=at)
    await db.sales_returns.update_one(
        {"id": ret["id"], "settlements.id": settlement_id},
        {"$set": {"settlements.$.plan.cogs_stock": figs["cogs_stock"],
                  "settlements.$.plan.cogs_transit": figs["cogs_transit"], "settlements.$.plan.stock_split_at": at}})
    return {**plan, **figs, "stock_split_at": at}


# ─── Pendaratan ─────────────────────────────────────────────────────────────────────────────────────────────────────
#: `value_state` baris transit (penilaian roll saat mendarat): pending → valuing (diklaim CAS) → done | failed;
#: failed → valuing (ulang, diklaim CAS). Hanya pemegang klaim `valuing` yang menilai roll `landed_roll_id`.
VALUE_PENDING, VALUE_CLAIMED, VALUE_DONE, VALUE_FAILED = "pending", "valuing", "done", "failed"
#: RQC-T5 — penyelesaian dibalik saat roll sedang dinilai: nilai roll yang baru ditulis dibatalkan (`unvalue_landed`)
VALUE_CANCELLED = "cancelled"
#: G6-C — penilaian yang tidak selesai dalam waktu ini dianggap terputus (server mati): "Ulang" di Posting Gagal boleh
#: mengambil alih klaimnya. Batas teknis, bukan aturan bisnis: menilai satu roll hanya beberapa puluh milidetik.
BASI_DETIK = 60
PESAN_TERPUTUS = ("Penerimaan roll {roll} terputus di tengah: rollnya sudah dipindai diterima, tetapi nilainya belum masuk "
                  "persediaan. Tekan Ulang untuk menuntaskannya.")


def penanda_mulai(roll_no: str, at: str) -> Dict[str, Any]:
    """Penanda "sedang diproses" yang ditulis SEBELUM pekerjaannya dan hilang saat jurnalnya terbit: bila servernya mati
    di tengah, baris ini tampil di Posting Gagal beserta sebabnya."""
    return {"gl_status": "pending", "gl_error": PESAN_TERPUTUS.format(roll=roll_no or "ini"), "gl_failed_at": at,
            "updated_at": at}


def _terputus(cur: Dict[str, Any]) -> bool:
    batas = (datetime.now(timezone.utc) - timedelta(seconds=BASI_DETIK)).isoformat()
    return cur.get("value_state") == VALUE_CLAIMED and str(cur.get("updated_at") or "") < batas


async def _claim(flt: Dict[str, Any], upd: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    return await db[COLL].find_one_and_update(flt, {"$set": upd}, projection={"_id": 0},
                                              return_document=ReturnDocument.AFTER)


async def unvalue_landed(row: Dict[str, Any], actor: str, why: str) -> bool:
    """RQC-T5 — roll yang mendarat dari baris transit `row` kembali bernilai nol (`return_intake_service.unvalue`, CAS
    `valued → received`; barang tetap di gudang KN) + saldo gudang dibangun ulang. Idempoten. → True bila diubah."""
    from services.roll_service import rebuild_balance
    roll = await db.inventory_rolls.find_one({"id": row.get("landed_roll_id") or "__tidak_ada__"}, {"_id": 0})
    if not roll or not await _intake.unvalue(roll, actor, why):
        return False
    await rebuild_balance(roll.get("product_id"), roll.get("warehouse_id"), roll.get("owner_entity_id", ""))
    return True


async def _value_landed(ret: Dict[str, Any], cur: Dict[str, Any], at: str, raise_on_fail: bool) -> Dict[str, Any]:
    """Pemegang klaim `valuing`: nilai roll `landed_roll_id` pada biaya transit → `done`; gagal / roll tidak lagi
    menunggu nilai → `failed` + `gl_status failed` (panel Posting Gagal; ulang = `land_transit`)."""
    tid = cur["id"]
    try:
        ok = await _value_intake(ret, cur, float(cur.get("qty") or 0), cur.get("landed_roll_id") or "",
                                 float(cur.get("unit_cost") or 0), float(cur.get("base_unit_cost") or 0), at)
        why = "" if ok else f"roll karantina retur {cur.get('landed_roll_id')} tidak lagi menunggu nilai"
    except Exception as exc:  # noqa: BLE001 — terlihat di panel Posting Gagal; ulang = pendaratan ulang
        _log.error("[rqc] nilai roll transit %s gagal: %s", tid, exc)
        ok, why = False, str(exc)
    if ok:
        done = await _claim({"id": tid, "status": "landed", "value_state": VALUE_CLAIMED},
                            {"value_state": VALUE_DONE, "valued_at": at, "updated_at": at})
        if done:
            return done
        now_row = await db[COLL].find_one({"id": tid}, {"_id": 0}) or cur
        if now_row.get("status") == "reversed":   # RQC-T5 — penyelesaian dibalik selagi dinilai: nilai ikut batal
            await unvalue_landed(now_row, cur.get("landed_by") or "", "Penyelesaian retur dibalik saat roll dinilai")
            await db[COLL].update_one({"id": tid, "value_state": VALUE_CLAIMED},
                                      {"$set": {"value_state": VALUE_CANCELLED, "updated_at": at}})
        return await db[COLL].find_one({"id": tid}, {"_id": 0}) or now_row
    await _gagal_nilai(tid, why, at)
    if raise_on_fail:
        raise RuntimeError(f"Nilai roll gagal ditulis: {why}")
    return await db[COLL].find_one({"id": tid}, {"_id": 0}) or cur


async def _gagal_nilai(tid: str, why: str, at: str) -> None:
    await db[COLL].update_one({"id": tid, "value_state": VALUE_CLAIMED}, {"$set": {
        "value_state": VALUE_FAILED, "gl_status": "failed", "gl_error": f"Nilai roll gagal ditulis: {why}"[:300],
        "gl_failed_at": at, "updated_at": at}})


async def land_transit(ret: Dict[str, Any], transit: Dict[str, Any], actor: str, *, raise_on_fail: bool = False,
                       sekarang: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Roll bernilai transit masuk karantina retur → CAS `open → landed` (+ klaim penilaian `valuing`, roll
    `landed_roll_id` = karantina saat itu); HANYA pemenang klaim menilai roll itu pada biaya transitnya (`finalize`, tanpa
    roll cadangan), lalu jurnal Dr persediaan / Cr persediaan retur dalam perjalanan lewat `post_durable` — jurnal hanya
    sesudah roll bernilai (`value_state done`). Ulang (`landed` + `failed`): klaim CAS `failed → valuing` lebih dulu;
    kalah → tidak berbuat apa-apa. `landed` + `valuing` yang terputus (`_terputus`) → klaimnya diambil alih. `landed` +
    `done` → jurnal saja (idempoten). Roll belum tiba / kalah klaim / sedang
    dinilai / status lain → None. Periode diperiksa pemanggil."""
    from services import gl_service as gl
    tid, at = transit["id"], sekarang or now_iso()
    cur = await db[COLL].find_one({"id": tid}, {"_id": 0}) or {}
    if cur.get("status") == "open":
        intake = await _intake.find_open(ret["id"], cur["roll_id"])
        if not intake:
            return None
        cur = await _claim({"id": tid, "status": "open"}, {
            "status": "landed", "value_state": VALUE_CLAIMED, "landed_roll_id": intake["id"], "landed_at": at,
            "landed_by": actor, "landed_warehouse_id": intake.get("warehouse_id", ""),
            **penanda_mulai(cur.get("roll_no", ""), at)})
        if not cur:
            return None   # pendarat lain menang: dia yang menilai & menjurnal
        cur = await _value_landed(ret, cur, at, raise_on_fail)
    elif cur.get("status") == "landed" and cur.get("value_state") == VALUE_FAILED:
        cur = await _claim({"id": tid, "status": "landed", "value_state": VALUE_FAILED},
                           {"value_state": VALUE_CLAIMED, "updated_at": at})
        if not cur:
            return None   # pengulang lain memegang klaim
        cur = await _value_landed(ret, cur, at, raise_on_fail)
    elif cur.get("status") == "landed" and _terputus(cur):   # G6-C — penilai sebelumnya mati di tengah
        cur = await _claim({"id": tid, "status": "landed", "value_state": VALUE_CLAIMED, "updated_at": cur.get("updated_at")},
                           penanda_mulai(cur.get("roll_no", ""), at))
        if not cur:
            return None
        cur = await _value_landed(ret, cur, at, raise_on_fail)
        roll = await db.inventory_rolls.find_one({"id": cur.get("landed_roll_id") or ""}, {"_id": 0})
        if roll:   # bisa mati sesudah roll bernilai, sebelum saldo gudangnya dihitung ulang
            from services.roll_service import rebuild_balance
            await rebuild_balance(roll.get("product_id"), roll.get("warehouse_id"), roll.get("owner_entity_id", ""))
    elif cur.get("status") != "landed":
        return None
    if cur.get("value_state") != VALUE_DONE:
        return None   # sedang dinilai pemegang klaim lain / gagal (baris panel)
    if (await db[COLL].find_one({"id": tid}, {"_id": 0, "status": 1}) or {}).get("status") != "landed":
        return None   # RQC-T5 — dibalik bersamaan (pembalikan penyelesaian, `return_qc2_transit`): tidak dijurnal
    await gl.post_durable(COLL, tid, lambda: gl.post_return_transit_landing(transit=cur),
                          source_type=SOURCE_LANDING, source_id=tid, raise_on_fail=raise_on_fail)
    akhir = await db[COLL].find_one({"id": tid}, {"_id": 0}) or {}
    if akhir.get("status") == "reversed":   # RQC-T5 — dibalik di sela cek & jurnal: jurnal yang sempat terbit dibalik
        from services import return_qc2_transit as rq2t
        await rq2t.balik_jurnal(akhir, actor, akhir.get("reversal_reason") or "Penyelesaian retur dibalik bersamaan")
        return None
    return akhir
