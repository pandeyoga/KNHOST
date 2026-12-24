"""RQC — pemeriksaan awal retur di HP sales (spec retur QC dua tahap §5.5(1), §6.1, §12).

* `parse_kode` — isi QR label = nomor roll; teks tercetak "Roll <nomor>" boleh diketik (awalan "Roll" dan spasi
  dibuang, huruf besar).
* `lookup_roll` — roll dicari dari id / nomor roll / tag RFID, lalu Surat Jalan TIDAK batal berisi roll itu yang
  pesanannya milik toko PILIHAN dan berada di PT penugasan pelaku (pagar `entity_scope.assert_entity_access`, sama dengan
  `POST /sales-returns`). Roll toko lain / pesanan PT lain ditolak tanpa menyebut pemilik, nomor pesanan, atau Surat
  Jalannya (pesan menyebut toko pilihan).
* `create_from_precheck` — satu retur per pesanan (aturan lama: retur per SO), semuanya `flow="qc2"` dan berbagi
  `precheck.session_id` + satu alasan keluhan (P12) → penanggung ongkir `ongkir_bearer` dipotret `create_return`
  (RQC-T6) dan disebut di ringkasan hasil. Gerbang per SO sama dengan form web: PT penugasan pelaku + status pesanan `SO_BOLEH_RETUR`.
  Klaim per roll = panjang Surat Jalan (utuh) atau perkiraan sisa (dipotong, 0 < x ≤ panjang SJ), divalidasi
  `return_rolls_service.assert_shipped_items` yang sama; dibuat lewat `return_service.create_return` di bawah
  `return_rolls_service.order_lock`.
* `tandai_roll` — tanda per roll retur qc2 dari form web (tanpa data pemeriksaan): dipilih manual = label hilang.
* `assert_precheck_complete` — gerbang ajukan: tiap roll dipindai/dipilih → foto ≥ minimal → perkiraan bila dipotong.
  G6-C: bukti ditanya satu kali, jadi foto untuk seluruh retur (tanpa `roll_id`) berlaku untuk tiap rollnya.
"""
import copy
import re
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from core_utils import new_id, now_iso
from db import db
from entity_scope import EntityContext, allowed_entities_for, assert_entity_access, pastikan_akses
from services import return_qc2_flow as qflow
from services.return_qc2_flow import galat
from services.return_rolls_service import ACTIVE, EPS, assert_shipped_items, order_lock, returnable

CARA_PINDAI = ("qr", "ketik", "pilih")
TEMPAT = ("toko", "gudang")
#: status pesanan yang boleh diretur — sama dengan `POST /sales-returns` (`routers/sales_returns.py:create_return`)
SO_BOLEH_RETUR = ("confirmed", "partially_picked", "picked", "partially_shipped", "shipped", "done")
_AWALAN = re.compile(r"^roll(?=[\s:])[\s:]*", re.I)
_SPASI = re.compile(r"\s+")

PESAN_TIDAK_DIKENAL = 'Kode {kode} bukan nomor roll yang dikenal. Ketik nomor yang tercetak sesudah kata "Roll" di label.'
PESAN_BUKAN_PELANGGAN = "Roll {roll} tidak pernah dikirim ke {toko}. Periksa labelnya atau pilih toko yang benar."
PESAN_SUDAH_DIKLAIM = "Roll {roll} sudah diklaim di retur {nomor}."
PESAN_PERKIRAAN = ("Perkiraan panjang {roll} harus lebih dari 0 dan tidak lebih dari {maks} {satuan} "
                   "(panjang di Surat Jalan).")
PESAN_BELUM_LENGKAP = "Roll {roll}: {kurang}. Lengkapi pemeriksaan awal dulu."
#: tanpa nama toko — pelaku tidak berhak atas toko itu, namanya pun tidak boleh bocor (spec §3 anti-sasaran)
PESAN_BUKAN_TOKO_ANDA = "Toko ini bukan toko Anda — pilih toko pelanggan Anda sendiri."


def _tanpa_awalan(code: str) -> str:
    return _SPASI.sub("", _AWALAN.sub("", str(code or "").strip()))


def parse_kode(code: str) -> str:
    return _tanpa_awalan(code).upper()


async def foto_minimal(entity_id: str) -> int:
    from config_registry import default_of
    from services import config_resolver
    nilai = await config_resolver.value_of("returns.pemeriksaan_foto_min_per_roll", qflow.ctx_pt(entity_id))
    # 0 = foto tidak wajib (sah, jadi bukan `or`); kosong → bawaan registry (INV-CFG-09)
    return int(default_of("returns.pemeriksaan_foto_min_per_roll") if nilai is None else nilai)


async def _toko(customer_id: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    from services.customer_service import can_access_customer
    toko = await db.customers.find_one({"id": customer_id}, {"_id": 0}) if customer_id else None
    if not toko:
        raise HTTPException(status_code=404, detail="Toko tidak ditemukan.")
    if not await can_access_customer(actor, toko):
        raise HTTPException(status_code=403, detail=PESAN_BUKAN_TOKO_ANDA)
    return toko


async def _konteks(actor: Dict[str, Any], ctx: Optional[EntityContext]) -> EntityContext:
    """Konteks PT pelaku: dari router (`entity_ctx`), atau — pemanggil layanan langsung — PT penugasan akunnya."""
    if ctx is not None:
        return ctx
    return EntityContext(user=actor, active_entity_id="", allowed_entity_ids=await allowed_entities_for(actor))


def _pesanan_terjangkau(order: Dict[str, Any], ctx: EntityContext) -> bool:
    try:
        assert_entity_access(order, "sales_orders", ctx)
    except HTTPException:
        return False
    return True


async def _roll_dikenal(code: str) -> Tuple[str, List[Dict[str, Any]]]:
    kode, asli = parse_kode(code), _tanpa_awalan(code)
    calon = list(dict.fromkeys(x for x in (kode, asli) if x))
    rolls: List[Dict[str, Any]] = []
    if calon:
        rolls = await db.inventory_rolls.find(
            {"$or": [{"roll_no": {"$in": calon}}, {"id": {"$in": calon}}, {"rfid_tag_id": {"$in": calon}}]},
            {"_id": 0, "id": 1, "roll_no": 1, "grade": 1}).to_list(20)
        if not rolls:   # EPC tag RFID terdaftar (pola `return_journey_service._resolve_codes`)
            tag = await db.rfid_tags.find_one({"epc": {"$in": calon}}, {"_id": 0, "roll_id": 1})
            if tag and tag.get("roll_id"):
                rolls = await db.inventory_rolls.find({"id": tag["roll_id"]},
                                                      {"_id": 0, "id": 1, "roll_no": 1, "grade": 1}).to_list(1)
    if not rolls:
        raise galat(404, "ROLL_TIDAK_DIKENAL", PESAN_TIDAK_DIKENAL.format(kode=kode))
    return kode, rolls


async def _cari(code: str, toko: Dict[str, Any], ctx: EntityContext) -> Dict[str, Any]:
    _kode, rolls = await _roll_dikenal(code)
    by_id = {r["id"]: r for r in rolls}
    nomor = rolls[0].get("roll_no") or rolls[0]["id"]
    ships = await db.shipments.find({"rolls.roll_id": {"$in": list(by_id)}, "status": {"$ne": "cancelled"}},
                                    {"_id": 0, "id": 1, "order_id": 1, "rolls": 1, "created_at": 1}).to_list(50)
    oids = list(dict.fromkeys(s["order_id"] for s in ships if s.get("order_id")))
    # Pesanan di PT yang tidak ditugaskan ke pelaku (mis. toko pindah PT, PLG-T10) terbaca "tidak pernah dikirim".
    orders = {o["id"]: o async for o in db.sales_orders.find(
        {"id": {"$in": oids}, "customer_id": toko["id"]}, {"_id": 0, "id": 1, "number": 1, "entity_id": 1})
        if _pesanan_terjangkau(o, ctx)}
    milik = sorted((s for s in ships if s.get("order_id") in orders),
                   key=lambda s: str(s.get("created_at") or ""), reverse=True)   # Surat Jalan terbaru dulu
    if not milik:
        raise galat(409, "ROLL_BUKAN_PELANGGAN_INI", PESAN_BUKAN_PELANGGAN.format(roll=nomor, toko=toko.get("name") or ""))
    habis: Optional[Tuple[Dict[str, Any], str]] = None
    data_so: Dict[str, Dict[str, Any]] = {}
    for s in milik:
        oid = s["order_id"]
        data_so.setdefault(oid, await returnable(oid))
        for row in data_so[oid]["rolls"]:
            if row["shipment_id"] != s["id"] or row["roll_id"] not in by_id:
                continue
            if row["remaining"] > EPS:
                return {"roll_id": row["roll_id"], "roll_no": row["roll_no"] or nomor, "product_id": row["product_id"],
                        "product_name": row["product_name"], "unit": row["unit"], "order_id": oid,
                        "order_number": orders[oid].get("number", ""), "shipment_no": row["shipment_no"],
                        "shipped_qty": row["shipped_qty"], "remaining": row["remaining"],
                        "grade": by_id[row["roll_id"]].get("grade") or ""}
            habis = habis or (row, oid)
    row, oid = habis or ({"roll_id": rolls[0]["id"], "roll_no": nomor}, "")
    ret = await db.sales_returns.find_one({"order_id": oid, "status": {"$in": ACTIVE}, "items.roll_ids": row["roll_id"]},
                                          {"_id": 0, "number": 1}, sort=[("created_at", -1)]) if oid else None
    raise galat(409, "ROLL_SUDAH_DIKLAIM", PESAN_SUDAH_DIKLAIM.format(roll=row.get("roll_no") or nomor,
                                                                       nomor=(ret or {}).get("number", "")))


async def lookup_roll(code: str, customer_id: str, actor: Dict[str, Any],
                      ctx: Optional[EntityContext] = None) -> Dict[str, Any]:
    """Roll hasil pindai/ketik yang masih bisa diklaim toko ini (spec §5.5(1))."""
    return await _cari(code, await _toko(customer_id, actor), await _konteks(actor, ctx))


def _baris_roll(info: Dict[str, Any], x: Dict[str, Any]) -> Tuple[float, Dict[str, Any]]:
    """(klaim, roll_details) satu roll pemeriksaan awal."""
    cara = x.get("scan_method")
    if cara not in CARA_PINDAI:
        raise HTTPException(status_code=400, detail=f"Cara pindai roll {info['roll_no']} tidak dikenal.")
    est = None
    if x.get("cut"):
        est = x.get("est_length")
        if est is None or float(est) <= 0 or float(est) > info["shipped_qty"] + EPS:
            raise galat(400, "PERKIRAAN_DI_LUAR_BATAS", PESAN_PERKIRAAN.format(
                roll=info["roll_no"], maks=f"{info['shipped_qty']:g}", satuan=info["unit"]))
        est = round(float(est), 2)
    detail = {"reason": str(x.get("reason") or ""), "note": str(x.get("note") or ""), "condition": "ok",
              "scan_method": cara, "hangtag_missing": not x.get("hangtag_ok", True),
              "label_missing": (not x.get("label_ok", True)) or cara == "pilih",
              "cut_by_customer": bool(x.get("cut")), "est_length": est, "shipped_qty": info["shipped_qty"]}
    return (est if est is not None else info["shipped_qty"]), detail


def _baris_retur(rows: List[Tuple[Dict[str, Any], float, Dict[str, Any]]]) -> List[Dict[str, Any]]:
    per_prod: Dict[str, Dict[str, Any]] = {}
    for info, klaim, detail in rows:
        it = per_prod.setdefault(info["product_id"], {
            "product_id": info["product_id"], "product_name": info["product_name"], "unit": info["unit"],
            "quantity_returned": 0.0, "reason": "", "condition": "ok", "roll_ids": [], "roll_qtys": {},
            "roll_details": {}})
        rid = info["roll_id"]
        it["roll_ids"].append(rid)
        it["roll_qtys"][rid] = klaim
        it["roll_details"][rid] = detail
        it["quantity_returned"] = round(it["quantity_returned"] + klaim, 2)
    return list(per_prod.values())


async def create_from_precheck(payload: Dict[str, Any], actor: Dict[str, Any], *, ctx: Optional[EntityContext] = None,
                               sekarang: Optional[str] = None) -> List[Dict[str, Any]]:
    """Retur qc2 (draf) per pesanan dari satu sesi pemeriksaan awal. → `[{id, number, order_number, roll_nos}]`."""
    from services import return_service
    toko = await _toko(payload.get("customer_id") or "", actor)
    ctx = await _konteks(actor, ctx)
    place = payload.get("place")
    if place not in TEMPAT:
        raise HTTPException(status_code=400, detail="Tempat pemeriksaan harus di toko atau di gudang.")
    wid = str(payload.get("warehouse_id") or "").strip() if place == "gudang" else ""
    if place == "gudang" and not (wid and await db.warehouses.find_one({"id": wid}, {"_id": 0, "id": 1})):
        raise HTTPException(status_code=400, detail="Pilih gudang tempat pemeriksaan.")
    if not payload.get("rolls"):
        raise HTTPException(status_code=400, detail="Pindai minimal satu roll.")
    kelompok: Dict[str, List[Tuple[Dict[str, Any], float, Dict[str, Any]]]] = {}
    seen = set()
    for x in payload["rolls"]:
        info = await _cari(x.get("roll_id") or "", toko, ctx)
        if info["roll_id"] in seen:
            raise HTTPException(status_code=400, detail=f"Roll {info['roll_no']} tercantum dua kali.")
        seen.add(info["roll_id"])
        klaim, detail = _baris_roll(info, x)
        kelompok.setdefault(info["order_id"], []).append((info, klaim, detail))
    orders = {o["id"]: o async for o in db.sales_orders.find(
        {"id": {"$in": list(kelompok)}}, {"_id": 0, "id": 1, "number": 1, "entity_id": 1, "status": 1})}
    items = {oid: _baris_retur(rows) for oid, rows in kelompok.items()}
    for oid in kelompok:   # semua diperiksa dulu — satu kelompok gagal = tidak ada retur yang lahir
        order = orders.get(oid) or {}
        await pastikan_akses(order, "sales_orders", ctx)   # gerbang yang sama dengan POST /sales-returns
        if order.get("status") not in SO_BOLEH_RETUR:
            raise HTTPException(status_code=400, detail=(
                f"Retur hanya bisa dibuat dari pesanan yang sudah dikonfirmasi. Pesanan {order.get('number') or oid} "
                f"berstatus {order.get('status') or '-'}."))
        await qflow.wajib_alur_nyala(order.get("entity_id", ""))
        await assert_shipped_items(oid, copy.deepcopy(items[oid]))
    precheck = {"session_id": new_id("rqcs"), "place": place, "warehouse_id": wid, "by_id": actor.get("id", ""),
                "by_name": actor.get("name", ""), "at": sekarang or now_iso()}
    out: List[Dict[str, Any]] = []
    for oid, rows in kelompok.items():
        async with order_lock(oid):
            doc = await return_service.create_return(
                order_id=oid, return_type="retur", items=items[oid], notes=str(payload.get("notes") or ""),
                entity_id=orders[oid].get("entity_id", ""), created_by=actor.get("name", actor.get("email", "")),
                submit_now=False, complaint_code=payload.get("complaint_code") or "",
                extra={"precheck": dict(precheck), "created_by_id": actor.get("id", "")})
        out.append({"id": doc["id"], "number": doc["number"], "order_number": doc.get("order_number", ""),
                    "roll_nos": [info["roll_no"] for info, _, _ in rows],
                    "ongkir_bearer": doc.get("ongkir_bearer", "kn")})   # RQC-T6 — dipotret dari alasan sesi (P12)
    return out


async def tandai_roll(order_id: str, items: List[Dict[str, Any]], *, dari_pemeriksaan: bool) -> None:
    """Tanda per roll retur qc2 (dipanggil `create_return` sesudah `normalize_roll_details`). Form web (tanpa data
    pemeriksaan): roll dipilih manual = label hilang (pemutus melihat tandanya); klaim di bawah panjang SJ atau roll
    dipotong = perkiraan sisa panjang."""
    panjang = {r["roll_id"]: r["shipped_qty"] for r in (await returnable(order_id))["rolls"]}
    for it in items:
        qtys, details = it.get("roll_qtys") or {}, it.setdefault("roll_details", {})
        for rid in it.get("roll_ids") or []:
            d = details.setdefault(rid, {})
            sj = panjang.get(rid, 0.0)
            if dari_pemeriksaan:
                d.setdefault("shipped_qty", sj)
                continue
            klaim = round(float(qtys.get(rid) or 0), 2)
            d.update(scan_method="pilih", label_missing=True, shipped_qty=sj,
                     est_length=klaim if (d.get("cut_by_customer") or klaim < sj - EPS) else None)


async def assert_precheck_complete(ret: Dict[str, Any]) -> None:
    """400 `PERIKSA_AWAL_BELUM_LENGKAP` untuk roll pertama yang belum lengkap (urutan pemeriksaan per roll)."""
    minimal = await foto_minimal(ret.get("entity_id", ""))
    foto: Dict[str, int] = {}
    for a in ret.get("attachments") or []:
        if not a.get("is_deleted"):
            foto[a.get("roll_id") or ""] = foto.get(a.get("roll_id") or "", 0) + 1
    rids = [rid for it in ret.get("items") or [] for rid in it.get("roll_ids") or []]
    nos = {r["id"]: r.get("roll_no") or r["id"] async for r in db.inventory_rolls.find(
        {"id": {"$in": rids}}, {"_id": 0, "id": 1, "roll_no": 1})}
    for it in ret.get("items") or []:
        for rid in it.get("roll_ids") or []:
            d = (it.get("roll_details") or {}).get(rid) or {}
            n = foto.get(rid, 0) + foto.get("", 0)
            if not d.get("scan_method"):
                kurang = "belum dipindai atau dipilih"
            elif n < minimal:
                kurang = f"foto kurang (ada {n}, minimal {minimal})"
            elif d.get("cut_by_customer") and not d.get("est_length"):
                kurang = "perkiraan panjang sisa belum diisi"
            else:
                continue
            raise galat(400, "PERIKSA_AWAL_BELUM_LENGKAP",
                        PESAN_BELUM_LENGKAP.format(roll=nos.get(rid, rid), kurang=kurang), roll_id=rid)
