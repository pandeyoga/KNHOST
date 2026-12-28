"""RQC-T9 — draf klaim retur ke pemasok / makloon dari hasil QC Rancamalang (`return_supplier_claims`, nomor `KRP-`).

Spesifikasi `docs/superpowers/specs/2026-12-16-retur-qc-dua-tahap-design.md` §2 (RQ-3e, RQ-5), §5.5(7), §6.2, §7
(draf klaim TANPA jurnal; retur beli dari klaim memakai jurnal retur beli yang ada), §12 (`KLAIM_SUDAH_DIPUTUS`), §14
P10/P13/P18. Router: `routers/return_claims.py`.

* Pihak (`resolve_party`, P18 — tidak menebak): asal roll klaim = pemasok/PO di roll (`roll_supplier_provenance`: field
  roll, warisan `_source_roll_provenance`, lalu riwayat penerimaan roll itu) → lot `source == "makloon"`
  (`source_ref.id` → `makloon_orders` → mitra tahap terakhir `inspection_service.makloon_vendor`) → `belum_diketahui`.
  Penyebab QC ≠ asal (penyebab makloon, asal pemasok, atau sebaliknya) → jenis pihak = penyebab, pihak kosong
  (`party_for_cause`); Finance meneruskan manual.
* Baris per roll (`upsert_from_fate`, dipanggil langkah `claim` "Terapkan nasib" — `step_from_fate`): qty = qty QC;
  harga = harga baris PO asal (produk & satuan sama; basis `harga_po`) selain itu nilai buku sebelum penurunan (biaya
  satuan yang dipotret nasib; basis `nilai_buku`); bagian ongkir KN per roll (P10) = bagian retur di tiap kiriman
  berbiaya yang memuat roll itu ÷ roll retur itu di kiriman (`split_by_rolls`, Σ pas sen), hanya bila penanggung ongkir
  retur `kn` (0 tanpa kiriman berbiaya). Biaya kiriman yang diubah SESUDAH draf terbentuk tidak memperbarui draf —
  Finance menyesuaikan `ongkir_amount` saat memeriksa.
* Satu draf `aktif` per (retur, jenis pihak, pihak) — indeks unik wajib parsial `{aktif: true}`; baris baru masuk draf
  yang sama (draf `diperiksa` kembali `draf`: nilainya berubah, periksa ulang). Diteruskan/dibatalkan → `aktif=False`
  (roll pihak yang sama yang menyusul membuka draf baru). Idempoten per nasib (`lines.fate_id`, termasuk klaim batal).
* Finance (`sales_return.post`): `check` draf/diperiksa → `diperiksa` (ubah harga baris & ongkir, total dihitung ulang);
  `forward` diperiksa → `diteruskan`: `retur_beli` hanya pemasok yang diketahui, roll masih utuh `available`/
  `quarantine`, retur jual belum tertaut retur beli lain (P13) → `purchase_return_service.create_from_sales_return`
  di bawah klaim atomik dokumen klaim; `manual` wajib rujukan ≥ 3 huruf; `cancel` draf/diperiksa → `dibatalkan` (alasan
  ≥ 5). Putusan atas klaim yang sudah diteruskan/dibatalkan → 409 `KLAIM_SUDAH_DIPUTUS`. Tulisan satu koleksi = CAS
  `rev` + status + tanpa `saga_lock`.
"""
import math
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException
from pymongo.errors import DuplicateKeyError

from core_utils import new_id, next_doc_number, now_iso
from db import db
from services.return_qc2_flow import galat

COLL = "return_supplier_claims"
FATES = "return_roll_fates"
PEMASOK, MAKLOON, UNKNOWN = "pemasok", "makloon", "belum_diketahui"
CAUSES = (PEMASOK, MAKLOON)
DRAF, DIPERIKSA, DITERUSKAN, DIBATALKAN = "draf", "diperiksa", "diteruskan", "dibatalkan"
OPEN = (DRAF, DIPERIKSA)
MODES = ("retur_beli", "manual")
ROLL_OK = ("available", "quarantine")
EPS = 0.005
MIN_ALASAN, MIN_RUJUKAN = 5, 3
#: nilai uang klaim — layar hanya untuk pemegang `sales_return.post` / `costing.view` (router)
MONEY = ("ongkir_amount", "total")
LINE_MONEY = ("unit_price", "unit_price_proposed", "amount", "book_unit_cost", "ongkir_share")
PESAN_DIPUTUS = "Klaim {nomor} sudah {status}."
PESAN_BELUM_DIPERIKSA = "Klaim {nomor} belum diperiksa — periksa nilainya dulu sebelum diteruskan."
PESAN_ALASAN = "Tulis alasan klaim dibatalkan (minimal 5 huruf)."
PESAN_RUJUKAN = "Isi rujukan klaim yang diteruskan manual (minimal 3 huruf), mis. nomor surat ke pemasok/makloon."
PESAN_MAKLOON = "Klaim makloon belum punya jalur retur beli — pakai Tandai diteruskan manual dengan rujukan suratnya."
PESAN_PIHAK = "Pemasok klaim {nomor} belum diketahui — teruskan manual dengan rujukan suratnya."
PESAN_ROLL = ("Roll {roll} tidak lagi utuh di stok (status {status}, sisa {sisa:g} {unit}) — retur beli butuh roll "
              "utuh di stok atau karantina; teruskan klaim ini manual.")
PESAN_TERTAUT = "Retur {retur} sudah tertaut retur beli {pr} — klaim pemasok kedua dalam satu retur diteruskan manual."
PESAN_SEDANG = "Klaim {nomor} sedang diproses langkah lain — tekan Terapkan nasib lagi sebentar lagi."
PESAN_BERUBAH = "Klaim {nomor} baru saja berubah oleh pengguna lain — muat ulang lalu ulangi."


def _who(actor: Dict[str, Any]) -> str:
    return actor.get("name") or actor.get("email") or ""


def _rp(v: Any) -> str:
    return f"{float(v or 0):,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")


def _kosong(party_type: str = UNKNOWN) -> Dict[str, str]:
    return {"party_type": party_type, "party_id": "", "party_name": "", "po_id": "", "po_number": "",
            "makloon_order_id": ""}


# ─── Pihak klaim (P18) ──────────────────────────────────────────────────────────────────────────────────────────────
async def resolve_party(roll: Optional[Dict[str, Any]]) -> Dict[str, str]:
    """Usulan pihak dari ASAL roll (lihat docstring modul); tanpa asal tercatat → `belum_diketahui`."""
    from services.inspection_service import makloon_vendor
    from services.purchase_return_service import roll_supplier_provenance
    out = _kosong()
    if not roll:
        return out
    sup, po_id = await roll_supplier_provenance(roll)
    if sup:
        s = await db.suppliers.find_one({"id": sup}, {"_id": 0, "name": 1}) or {}
        po = await db.purchase_orders.find_one({"id": po_id}, {"_id": 0, "po_number": 1}) if po_id else None
        return {**out, "party_type": PEMASOK, "party_id": sup, "party_name": s.get("name") or roll.get("supplier_name")
                or "", "po_id": po_id, "po_number": (po or {}).get("po_number") or roll.get("po_number") or ""}
    lot = await db.inventory_lots.find_one({"id": roll["lot_id"]}, {"_id": 0}) if roll.get("lot_id") else None
    if lot and lot.get("source") == "makloon":
        mko_id = str((lot.get("source_ref") or {}).get("id") or "")
        mko = await db.makloon_orders.find_one({"id": mko_id}, {"_id": 0}) if mko_id else None
        mid, nama = makloon_vendor(mko) if mko else ("", "")
        return {**out, "party_type": MAKLOON, "party_id": mid, "party_name": nama, "makloon_order_id": mko_id}
    return out


def party_for_cause(party: Dict[str, str], cause: str) -> Dict[str, str]:
    """Penyebab QC menang atas asal yang berbeda jenis (pihak dikosongkan); asal tak dikenal tetap `belum_diketahui`."""
    if party["party_type"] in (UNKNOWN, cause):
        return dict(party)
    return _kosong(cause)


# ─── Baris klaim ────────────────────────────────────────────────────────────────────────────────────────────────────
async def ongkir_share(ret: Dict[str, Any], roll_id: str) -> Tuple[float, List[str]]:
    """Bagian ongkir KN roll ini dari kiriman berbiaya yang memuatnya (P10) → (nominal, nomor kiriman)."""
    from services import return_manifest_service as rms
    from services.return_qc2_ongkir import bearer_of
    if bearer_of(ret) != "kn":
        return 0.0, []
    total, nomor = 0.0, []
    async for m in db.return_manifests.find(
            {"rolls": {"$elemMatch": {"roll_id": roll_id, "return_id": ret["id"]}}, "status": {"$ne": rms.CANCELLED},
             "cost.amount": {"$gt": 0}}, {"_id": 0, "number": 1, "rolls": 1, "allocations": 1}):
        alok = next((a for a in m.get("allocations") or [] if a.get("return_id") == ret["id"]), None)
        if not alok:
            continue
        mine = {x["roll_id"]: 1 for x in m.get("rolls") or [] if x.get("return_id") == ret["id"]}
        total += rms.split_by_rolls(float(alok.get("amount") or 0), mine).get(roll_id, 0.0)
        nomor.append(m.get("number", ""))
    return round(total, 2), nomor


async def _harga_po(po_id: str, product_id: str, unit: str) -> float:
    """Harga baris PO asal untuk produk & satuan roll ini, sesudah diskonnya (0 = tidak ada / satuan berbeda → nilai buku)."""
    from services.po_pricing import KOLOM, po_line_net_unit_price
    po = await db.purchase_orders.find_one({"id": po_id}, KOLOM) if po_id else None
    for it in (po or {}).get("items") or []:
        if it.get("product_id") == product_id and float(it.get("price") or 0) > 0 \
                and (not it.get("unit") or not unit or it["unit"] == unit):
            return round(po_line_net_unit_price(po, product_id=product_id), 2)
    return 0.0


def _ringkas_cacat(fate: Dict[str, Any]) -> str:
    from services.return_qc2_bandung import CAUSES as SEBAB, FATES as NASIB
    qc = fate.get("qc") or {}
    bag = [f"Grade {fate.get('grade') or qc.get('grade_after') or '-'}"]
    if qc.get("points_snapshot") not in (None, ""):
        bag.append(f"{float(qc['points_snapshot']):g} poin")
    cacat = [f"{d.get('code') or d.get('note') or 'cacat'} {d.get('point_value')}p×{d.get('count')}"
             for d in qc.get("defects") or []]
    if cacat:
        bag.append("cacat: " + ", ".join(cacat[:8]))
    nasib = NASIB.get(fate.get("fate") or "", fate.get("fate") or "")
    if fate.get("fate") == "potong":
        nasib += f" {float(fate.get('cut_from') or 0):g}–{float(fate.get('cut_to') or 0):g}"
    bag += [nasib, SEBAB.get(fate.get("cause") or "", fate.get("cause") or "")]
    return " · ".join(b for b in bag if b)[:300]


async def _line(ret: Dict[str, Any], fate: Dict[str, Any], party: Dict[str, str]) -> Dict[str, Any]:
    qty = round(float(fate.get("qty_qc") or 0), 2)
    harga = await _harga_po(party["po_id"], fate.get("product_id", ""), fate.get("unit", "")) \
        if party["party_type"] == PEMASOK else 0.0
    basis = "harga_po" if harga > 0 else "nilai_buku"
    harga = harga or round(float(fate.get("unit_cost") or 0), 2)
    share, kiriman = await ongkir_share(ret, fate["roll_id"])
    return {"fate_id": fate["id"], "roll_id": fate["roll_id"], "roll_no": fate.get("roll_no", ""),
            "stock_roll_id": fate.get("stock_roll_id") or fate["roll_id"], "stock_roll_no": fate.get("stock_roll_no")
            or fate.get("roll_no", ""), "product_id": fate.get("product_id", ""), "qty": qty,
            "unit": fate.get("unit", ""), "unit_price": harga, "unit_price_proposed": harga,
            "amount": round(qty * harga, 2), "basis": basis, "book_unit_cost": float(fate.get("unit_cost") or 0),
            "defect_summary": _ringkas_cacat(fate), "fate": fate.get("fate", ""), "grade": fate.get("grade", ""),
            "cause": fate.get("cause", ""), "ongkir_share": share, "manifests": kiriman}


def _total(lines: List[Dict[str, Any]], ongkir: float) -> float:
    return round(sum(float(ln.get("amount") or 0) for ln in lines) + float(ongkir or 0), 2)


def _hist(actor: Dict[str, Any], at: str, aksi: str, note: str = "") -> Dict[str, Any]:
    return {"at": at, "by": _who(actor), "by_id": actor.get("id", ""), "action": aksi, "note": note}


async def upsert_from_fate(ret: Dict[str, Any], fate: Dict[str, Any], actor: Dict[str, Any], *,
                           sekarang: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Nasib berpenyebab pemasok/makloon → baris di draf `aktif` pihaknya (dibuat bila belum ada). Penyebab lain →
    None. Idempoten per nasib. Galat tulis bersamaan → `ValueError` (langkah nasib `failed`, ulang meneruskan)."""
    if fate.get("cause") not in CAUSES:
        return None
    ada = await db[COLL].find_one({"return_id": ret["id"], "lines.fate_id": fate["id"]}, {"_id": 0})
    if ada:
        return ada
    at = sekarang or now_iso()
    asal = (await db.inventory_rolls.find_one({"id": fate["roll_id"]}, {"_id": 0})
            or await db.inventory_rolls.find_one({"id": fate.get("stock_roll_id") or ""}, {"_id": 0}))
    party = party_for_cause(await resolve_party(asal), fate["cause"])
    line = await _line(ret, fate, party)
    h = _hist(actor, at, "baris", f"Roll {line['roll_no']} ({line['fate']}, {line['cause']})")
    kunci = {"return_id": ret["id"], "party_type": party["party_type"], "party_id": party["party_id"]}
    for _ in range(5):
        cur = await db[COLL].find_one({**kunci, "aktif": True}, {"_id": 0})
        if not cur:
            doc = {"id": new_id("krp"), "number": await next_doc_number(COLL, "number", "KRP-",
                                                                        entity_id=ret.get("entity_id") or None,
                                                                        kind="krp"),
                   "entity_id": ret.get("entity_id", ""), "return_id": ret["id"],
                   "return_number": ret.get("number", ""),
                   "order_id": ret.get("order_id", ""), "customer_id": ret.get("customer_id", ""),
                   "customer_name": ret.get("customer_name", ""), **party, "lines": [line],
                   "ongkir_amount": line["ongkir_share"], "total": _total([line], line["ongkir_share"]),
                   "status": DRAF, "aktif": True, "rev": 1, "checked_by": "", "checked_at": "", "check_note": "",
                   "forwarded": None, "cancel_reason": "", "history": [_hist(actor, at, "dibuat"), h],
                   "created_by": _who(actor), "created_by_id": actor.get("id", ""), "created_at": at, "updated_at": at}
            try:
                await db[COLL].insert_one(dict(doc))
            except DuplicateKeyError:   # draf pihak ini lahir bersamaan → tambahkan baris ke draf itu
                continue
            return doc
        if cur.get("saga_lock"):
            raise ValueError(PESAN_SEDANG.format(nomor=cur["number"]))
        lines = [*cur["lines"], line]
        ongkir = round(float(cur.get("ongkir_amount") or 0) + line["ongkir_share"], 2)
        res = await db[COLL].update_one(
            {"id": cur["id"], "rev": cur.get("rev", 0), "aktif": True, "saga_lock": {"$exists": False}},
            {"$set": {"lines": lines, "ongkir_amount": ongkir, "total": _total(lines, ongkir), "status": DRAF,
                      "rev": int(cur.get("rev") or 0) + 1, "updated_at": at}, "$push": {"history": h}})
        if res.matched_count:
            return await db[COLL].find_one({"id": cur["id"]}, {"_id": 0})
    raise ValueError(PESAN_SEDANG.format(nomor=(cur or {}).get("number", "")))


async def step_from_fate(ret: Dict[str, Any], fate: Dict[str, Any], actor: Dict[str, Any],
                         at: str) -> Dict[str, Any]:
    """Langkah `claim` "Terapkan nasib" (`return_qc2_nasib._run`): `started` sebelum tulisan, `done` + tautan klaim."""
    await db[FATES].update_one({"id": fate["id"]}, {"$set": {"steps.claim": "started", "updated_at": at}})
    k = await upsert_from_fate(ret, fate, actor, sekarang=at) or {}
    await db[FATES].update_one({"id": fate["id"]}, {"$set": {
        "steps.claim": "done", "claim_id": k.get("id", ""), "claim_number": k.get("number", ""), "updated_at": at}})
    return await db[FATES].find_one({"id": fate["id"]}, {"_id": 0}) or fate


# ─── Putusan Finance ────────────────────────────────────────────────────────────────────────────────────────────────
async def get(claim_id: str) -> Dict[str, Any]:
    k = await db[COLL].find_one({"id": claim_id}, {"_id": 0})
    if not k:
        raise HTTPException(status_code=404, detail="Klaim tidak ditemukan")
    return k


def _wajib_status(k: Dict[str, Any], boleh: Tuple[str, ...]) -> None:
    status = k.get("status")
    if status in boleh and k.get("aktif"):
        return
    if status in (DITERUSKAN, DIBATALKAN) or not k.get("aktif"):
        raise galat(409, "KLAIM_SUDAH_DIPUTUS", PESAN_DIPUTUS.format(nomor=k.get("number", ""), status=status))
    raise HTTPException(status_code=409, detail=PESAN_BELUM_DIPERIKSA.format(nomor=k.get("number", "")))


def _uang(v: Any, nama: str) -> float:
    try:
        x = round(float(v), 2)
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail=f"{nama} harus angka.")
    if not math.isfinite(x) or x < 0:
        raise HTTPException(status_code=400, detail=f"{nama} tidak boleh negatif.")
    return x


async def _tulis(k: Dict[str, Any], fields: Dict[str, Any], h: Dict[str, Any]) -> Dict[str, Any]:
    """CAS satu dokumen klaim (rev + status + aktif + tanpa kunci saga); kalah → 409 (diputus / berubah)."""
    res = await db[COLL].update_one(
        {"id": k["id"], "rev": k.get("rev", 0), "status": k["status"], "aktif": True, "saga_lock": {"$exists": False}},
        {"$set": {**fields, "rev": int(k.get("rev") or 0) + 1, "updated_at": h["at"]}, "$push": {"history": h}})
    if not res.matched_count:
        cur = await get(k["id"])
        if cur.get("status") in (DITERUSKAN, DIBATALKAN):
            _wajib_status(cur, ())
        raise HTTPException(status_code=409, detail=PESAN_BERUBAH.format(nomor=k.get("number", "")))
    return await get(k["id"])


async def check(claim_id: str, lines: List[Dict[str, Any]], note: str, actor: Dict[str, Any], *,
                ongkir_amount: Optional[float] = None, sekarang: Optional[str] = None) -> Dict[str, Any]:
    """Finance memeriksa: `draf`/`diperiksa` → `diperiksa`; harga baris (`lines` = `[{roll_id, unit_price}]`) dan ongkir
    boleh diubah, total dihitung ulang. Tanpa jurnal."""
    at = sekarang or now_iso()
    k = await get(claim_id)
    _wajib_status(k, OPEN)
    ada = {ln["roll_id"]: ln for ln in k.get("lines") or []}
    ubah: Dict[str, float] = {}
    for x in lines or []:
        rid = str(x.get("roll_id") or "")
        if rid not in ada:
            raise HTTPException(status_code=400, detail=f"Roll {rid} tidak ada di klaim {k['number']}.")
        ubah[rid] = _uang(x.get("unit_price"), f"Harga klaim roll {ada[rid].get('roll_no') or rid}")
    baru = [{**ln, "unit_price": ubah[ln["roll_id"]], "amount": round(float(ln["qty"]) * ubah[ln["roll_id"]], 2)}
            if ln["roll_id"] in ubah else ln for ln in k.get("lines") or []]
    ongkir = _uang(ongkir_amount, "Ongkir klaim") if ongkir_amount is not None else float(k.get("ongkir_amount") or 0)
    note = (note or "").strip()[:500]
    return await _tulis(k, {"lines": baru, "ongkir_amount": ongkir, "total": _total(baru, ongkir), "status": DIPERIKSA,
                            "checked_by": _who(actor), "checked_by_id": actor.get("id", ""), "checked_at": at,
                            "check_note": note}, _hist(actor, at, "diperiksa", note))


async def _retur_beli_ada(ret: Dict[str, Any], roll_ids: List[str]) -> Optional[Dict[str, Any]]:
    """Retur jual sudah tertaut retur beli: yang memuat SEMUA roll klaim ini diambil (ulang sesudah berhenti di
    tengah); selain itu → 400 (pemasok kedua dalam satu retur = manual, P13)."""
    if not ret.get("linked_purchase_return_id"):
        return None
    links = ret.get("linked_purchase_returns") or [{"id": ret["linked_purchase_return_id"]}]
    prs = await db.purchase_returns.find({"id": {"$in": [x["id"] for x in links]},
                                          "status": {"$nin": ["cancelled", "rejected"]}},
                                         {"_id": 0, "id": 1, "number": 1, "items.roll_ids": 1}).to_list(20)
    dicakup = {r for p in prs for it in p.get("items") or [] for r in it.get("roll_ids") or []}
    if prs and set(roll_ids) <= dicakup:
        return {"id": prs[0]["id"], "number": ", ".join(p["number"] for p in prs),
                "split_purchase_returns": [{"id": p["id"], "number": p["number"]} for p in prs]}
    raise HTTPException(status_code=400, detail=PESAN_TERTAUT.format(
        retur=ret.get("number", ""), pr=ret.get("linked_purchase_return_number") or ret["linked_purchase_return_id"]))


async def _periksa_roll(k: Dict[str, Any]) -> None:
    for ln in k.get("lines") or []:
        roll = await db.inventory_rolls.find_one({"id": ln["stock_roll_id"]}, {"_id": 0}) or {}
        sisa = float(roll.get("length_remaining") or 0)
        if roll.get("status") not in ROLL_OK or roll.get("return_id") != k["return_id"] \
                or abs(sisa - float(ln["qty"])) > EPS:
            raise HTTPException(status_code=400, detail=PESAN_ROLL.format(
                roll=ln.get("stock_roll_no") or ln["roll_no"], status=roll.get("status") or "tidak ada", sisa=sisa,
                unit=ln.get("unit", "")))


async def lanjutkan(doc: Dict[str, Any], aktor: Dict[str, Any]) -> Dict[str, Any]:
    """G7-T2 — klaim yang servernya mati selagi retur belinya dibuat: retur belinya dituntaskan dulu, lalu klaimnya diteruskan."""
    from services import atomic_claim as saga
    from services import niat as _niat
    from services import purchase_return_service as prs
    ret = await db.sales_returns.find_one({"id": doc["return_id"]}, {"_id": 0}) or {}
    if (ret.get(saga.LOCK) or {}).get("action") == "sales_return_create_purchase_return":
        await prs.lanjutkan_dari_retur_jual(ret, aktor)
    return await _niat.teruskan(COLL, doc, "return_supplier_claim_forward", lambda d, n: forward(d["id"], **n["isian"]))


async def forward(claim_id: str, actor: Dict[str, Any], *, mode: str, reference: str = "", warehouse_id: str = "",
                  sekarang: Optional[str] = None) -> Dict[str, Any]:
    """Finance meneruskan klaim `diperiksa` → `diteruskan` (lihat docstring modul). `ValueError` dari pembuat retur beli
    diteruskan apa adanya (router → 400)."""
    from services import atomic_claim as saga
    at, who = sekarang or now_iso(), _who(actor)
    k = await get(claim_id)
    _wajib_status(k, (DIPERIKSA,))
    if mode not in MODES:
        raise HTTPException(status_code=400, detail="Cara meneruskan harus 'retur_beli' atau 'manual'.")
    fwd: Dict[str, Any] = {"kind": mode, "by": who, "by_id": actor.get("id", ""), "at": at}
    if mode == "manual":
        ref = (reference or "").strip()
        if len(ref) < MIN_RUJUKAN:
            raise galat(400, "ALASAN_WAJIB", PESAN_RUJUKAN)
        return await _tulis(k, {"status": DITERUSKAN, "aktif": False, "forwarded": {**fwd, "reference": ref[:200]}},
                            _hist(actor, at, "diteruskan manual", ref[:200]))
    if k.get("party_type") == MAKLOON:
        raise HTTPException(status_code=400, detail=PESAN_MAKLOON)
    if k.get("party_type") != PEMASOK or not k.get("party_id"):
        raise HTTPException(status_code=400, detail=PESAN_PIHAK.format(nomor=k["number"]))
    ret = await db.sales_returns.find_one({"id": k["return_id"]}, {"_id": 0}) or {}
    roll_ids = [ln["stock_roll_id"] for ln in k.get("lines") or []]
    pr = await _retur_beli_ada(ret, roll_ids)
    if not pr:
        await _periksa_roll(k)
    await saga.claim(COLL, k["id"], "return_supplier_claim_forward",
                     precondition={"status": DIPERIKSA, "aktif": True, "rev": k.get("rev", 0)}, actor=who, niat={"isian": {
                         "mode": mode, "reference": reference, "warehouse_id": warehouse_id,
                         "actor": {x: actor.get(x) for x in ("id", "name", "email", "role") if actor.get(x)}}})
    try:
        if not pr:
            from services import purchase_return_service as prs
            pr = await prs.create_from_sales_return(
                k["return_id"], who, roll_ids=roll_ids, supplier_id=k["party_id"], warehouse_id=warehouse_id,
                reason="cacat", notes=(f"Klaim {k['number']} (retur {k.get('return_number', '')}): nilai klaim "
                                       f"Rp {_rp(k.get('total'))} termasuk ongkir KN "
                                       f"Rp {_rp(k.get('ongkir_amount'))}."))
    except Exception:
        await saga.release(COLL, k["id"])
        raise
    ids = [x["id"] for x in pr.get("split_purchase_returns") or [pr]]
    fwd.update(purchase_return_id=ids[0], purchase_return_ids=ids, purchase_return_number=pr.get("number", ""),
               reference=pr.get("number", ""))
    await db[COLL].update_one({"id": k["id"]}, {
        **saga.finish_set({"status": DITERUSKAN, "aktif": False, "forwarded": fwd, "rev": int(k.get("rev") or 0) + 1,
                           "updated_at": at}),
        "$push": {"history": _hist(actor, at, "diteruskan retur beli", pr.get("number", ""))}})
    return await get(k["id"])


async def cancel(claim_id: str, reason: str, actor: Dict[str, Any], *,
                 sekarang: Optional[str] = None) -> Dict[str, Any]:
    """Batal klaim `draf`/`diperiksa` → `dibatalkan`, `aktif=False` (alasan ≥ 5 huruf, 400 `ALASAN_WAJIB`)."""
    at = sekarang or now_iso()
    k = await get(claim_id)
    _wajib_status(k, OPEN)
    alasan = (reason or "").strip()
    if len(alasan) < MIN_ALASAN:
        raise galat(400, "ALASAN_WAJIB", PESAN_ALASAN)
    return await _tulis(k, {"status": DIBATALKAN, "aktif": False, "cancel_reason": alasan[:500],
                            "cancelled_by": _who(actor), "cancelled_by_id": actor.get("id", ""), "cancelled_at": at},
                        _hist(actor, at, "dibatalkan", alasan[:500]))


def tampil(k: Optional[Dict[str, Any]], nilai_terlihat: bool) -> Optional[Dict[str, Any]]:
    """Dokumen klaim untuk layar; nilai uang (harga PO, nilai buku, ongkir) hanya bila `nilai_terlihat`."""
    if not k or nilai_terlihat:
        return k
    return {**{a: b for a, b in k.items() if a not in MONEY},
            "lines": [{a: b for a, b in ln.items() if a not in LINE_MONEY} for ln in k.get("lines") or []]}
