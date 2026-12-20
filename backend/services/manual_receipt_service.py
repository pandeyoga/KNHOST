"""ADAPTASI P1a — Barang Masuk Manual (BMM, `manual_receipts`; spec
`docs/superpowers/specs/2026-12-20-mode-adaptasi-inventory-design.md` §5, §6.2, §6.8 B-1/B-2/B-5/B-7, §7).

Barang yang BARU DATANG tanpa PO dicatat per roll selama mode adaptasi PT menyala (B-1: stok yang sudah ada di rak masuk
lewat Pendaftaran awal, bukan BMM). Nomor `BMM-YYMM-####` dari Penomoran Dokumen (jenis `bmm`, sisipan = bulan tanggal
dokumen). Status: `draft` → `posting` (klaim) → `posted`; `draft` → `cancelled`. `posted` tidak bisa dibatalkan — salah
ketik dikoreksi lewat Ubah data roll atau Barang Keluar Manual.

Baris: produk master, lot (teks PERSIS seperti di kain/Excel — B-2: disimpan ke `dye_lot` dan dipakai sebagai kode lot
ERP), grade, HPP per satuan baris (opsional — B-5), rak (opsional), dan daftar panjang per roll dalam satuan baris.
Konversi satuan = mesin `POST /inventory/initial-stock` (`receiving_roll_service.conv_qty`, dibulatkan 4 desimal).

Posting (`post`):
  1. CAS `draft` → `posting`; kalah → 409 "Dokumen sedang/sudah diposting" (klik ganda / kirim ulang = satu posting).
  2. Periksa: mode adaptasi PT (`adaptasi_service.wajib_aktif`, 403), gudang boleh dipakai PT, rak ada di gudang dan tidak
     dibekukan pendaftaran awal (`registration_freeze.assert_movable` per rak; tanpa rak = beku penuh gudang), periode buku
     tanggal dokumen terbuka (`book_date.periksa_periode_dokumen_409`), satuan terkonversi.
  3. Satu roll per panjang, berurutan, lewat `roll_service.create_inbound_roll(acquired_via="manual_receipt",
     ref_id=<id>, movement_type="manual_receipt", movement_meta={…, adaptasi: True})` — satu mutasi per roll lewat
     `movement_service.record_movement`, lalu `rebuild_balance` (B-7). Id roll turunan (dokumen, baris, urutan).
  4. Gagal di mana pun sesudah klaim → roll + mutasi dokumen ini dihapus, lot & saldo dihitung ulang, status kembali
     `draft` dengan `error` (kompensasi seperti `initial-stock`).
Tidak memanggil `gl_service` (A-1: nilai persediaan masuk sekali lewat true-up saldo awal saat keuangan mulai dipakai).
"""
from __future__ import annotations

import hashlib
import logging
import math
import re
from datetime import datetime
from typing import Any, Dict, List, Optional

from fastapi import HTTPException
from pymongo import ReturnDocument

from core_utils import new_id, next_doc_number, now_iso
from db import db

logger = logging.getLogger(__name__)

COLL = "manual_receipts"
SOURCE = "manual_receipt"   # acquired.via roll · jenis mutasi · source_doc_type · sumber cetak `manual_receipt:<id>`
JENIS = "Barang Masuk Manual"
STATUS_LABEL = {"draft": "Draf", "posting": "Sedang diposting", "posted": "Sudah diposting", "cancelled": "Dibatalkan"}
#: Batas teknis satu dokumen: roll = batas cetak label per dokumen (`rfid_print_plan.MAX_DOC_ROLLS`), baris = layar.
MAKS_ROLL = 500
MAKS_BARIS = 200
#: B-1 — teks layar (dikembalikan di setiap GET sebagai `petunjuk`).
PETUNJUK = ("Barang Masuk Manual hanya untuk barang yang BARU DATANG (tanpa PO). Stok yang sudah ada di rak dicatat lewat "
            "Pendaftaran awal gedung, bukan di sini — supaya stok tidak tercatat dua kali.")
_TGL = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _galat(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def _pesan(exc: Exception) -> str:
    if isinstance(exc, HTTPException):
        d = exc.detail
        return str(d.get("message") or d) if isinstance(d, dict) else str(d)
    return str(exc) or exc.__class__.__name__


def _aktor(actor: Dict[str, Any]) -> Dict[str, str]:
    return {"id": actor.get("id") or "", "name": actor.get("name") or ""}


def roll_id_for(receipt_id: str, line_id: str, k: int) -> str:
    """Id roll turunan (dokumen, baris, urutan panjang): satu panjang = satu roll, juga bila posting diulang."""
    return "roll_" + hashlib.sha1(f"{receipt_id}:bmm:{line_id}:{k}".encode()).hexdigest()[:12]


def _tanggal(raw: Any) -> str:
    from services.book_date import tanggal_buku
    teks = str(raw or "").strip()
    if teks and not _TGL.match(teks):
        raise _galat(400, "TANGGAL_TIDAK_SAH", f"Tanggal '{teks}' tidak dikenali — pakai bentuk TTTT-BB-HH.")
    try:
        tgl = tanggal_buku(teks or None)
    except ValueError as exc:
        raise _galat(400, "TANGGAL_TIDAK_SAH", f"Tanggal '{teks}' tidak dikenali — pakai bentuk TTTT-BB-HH.") from exc
    if tgl > tanggal_buku():
        raise _galat(400, "TANGGAL_TIDAK_SAH", "Tanggal barang datang tidak boleh sesudah hari ini.")
    return tgl


def _ke_dasar(prod: Dict[str, Any], qty: float, unit: str, base: str, eng: Any) -> float:
    """Panjang satuan baris → satuan dasar produk (mesin `initial-stock`, 4 desimal)."""
    if unit.lower() == base.lower():
        return round(float(qty), 4)
    from services.receiving_roll_service import conv_qty
    return round(conv_qty(prod, float(qty), unit, base, eng), 4)


async def _normalisasi(body: Dict[str, Any], entity_id: str, *, lama: Optional[Dict[str, Any]] = None,
                       lihat_biaya: bool = True) -> Dict[str, Any]:
    """Periksa + rapikan isi dokumen (draf disimpan / dokumen diposting) → field dokumen. 4xx berpesan siap tampil.
    `lama` + `lihat_biaya=False`: HPP baris yang tidak terlihat pengirim (tanpa izin lihat HPP) tetap dipertahankan."""
    import domain_registry as dr
    from services import placement_rules
    from services import warehouse_scope_service as whscope
    from services.receiving_roll_service import uom_engine
    wh = await whscope.assert_usable(str(body.get("warehouse_id") or ""), entity_id,
                                     action="menerima Barang Masuk Manual di sini")
    wh_doc = await db.warehouses.find_one({"id": wh["id"]}, {"_id": 0}) or wh
    tanggal = _tanggal(body.get("date"))
    sup_id = str(body.get("supplier_id") or "").strip()
    sup_name = str(body.get("supplier_name") or "").strip()
    if sup_id:
        sup = await db.suppliers.find_one({"id": sup_id}, {"_id": 0, "id": 1, "name": 1, "entity_id": 1})
        if not sup or (sup.get("entity_id") not in (None, "", "all", entity_id)):
            raise _galat(400, "PEMASOK_TIDAK_ADA", "Pemasok tidak ditemukan untuk PT ini — pilih dari daftar pemasok "
                                                   "atau ketik namanya saja.")
        sup_name = sup_name or sup.get("name") or ""
    lines_in = list(body.get("lines") or [])
    if len(lines_in) > MAKS_BARIS:
        raise _galat(400, "BARIS_TERLALU_BANYAK", f"Satu dokumen paling banyak {MAKS_BARIS} baris — pecah jadi dua dokumen.")
    pids = sorted({str(ln.get("product_id") or "") for ln in lines_in})
    prods = {p["id"]: p async for p in db.products.find({"id": {"$in": pids}}, {"_id": 0})} if pids else {}
    biaya_lama = {ln.get("line_id"): ln.get("unit_cost") for ln in (lama or {}).get("lines") or []}
    eng = await uom_engine() if lines_in else None
    lines: List[Dict[str, Any]] = []
    dipakai, total_roll, total_qty, satuan = set(), 0, 0.0, set()
    for i, ln in enumerate(lines_in, start=1):
        pfx = f"Baris {i}: "
        prod = prods.get(str(ln.get("product_id") or ""))
        if not prod:
            raise _galat(400, "PRODUK_TIDAK_ADA", pfx + "Produk tidak ditemukan — pilih dari master produk.")
        lot = str(ln.get("lot") or "").strip()
        if not lot:
            raise _galat(400, "LOT_WAJIB", pfx + "Lot wajib diisi (teks lot persis seperti di kain/Excel, mis. LOT 7).")
        try:   # kosong = grade master produk (lalu "A")
            grade = dr.require_grade(ln.get("grade"), dr.normalize_grade(prod.get("grade"))["value"] or "A")
        except ValueError as exc:
            raise _galat(400, "GRADE_TIDAK_SAH", pfx + str(exc)) from exc
        base = prod.get("base_unit") or "meter"
        unit = str(ln.get("unit") or "").strip() or base
        panjang = [float(x) for x in ln.get("lengths") or []]
        for k, x in enumerate(panjang, start=1):
            if not math.isfinite(x) or x <= 0:
                raise _galat(400, "PANJANG_TIDAK_SAH", pfx + f"Panjang roll ke-{k} harus lebih dari 0.")
        try:
            dasar = [_ke_dasar(prod, x, unit, base, eng) for x in panjang]
        except HTTPException as exc:
            raise _galat(400, "SATUAN_TIDAK_DIKENAL", pfx + (
                f"Satuan '{unit}' tidak dikenal untuk produk ini (satuan dasar {base}) — pakai satuan dasar produk "
                "atau satuan yang punya konversi di master satuan.")) from exc
        if any(q <= 0 for q in dasar):
            raise _galat(400, "PANJANG_TIDAK_SAH", pfx + "Panjang hasil konversi harus lebih dari 0.")
        bin_id, bin_code = None, ""
        if str(ln.get("bin_id") or "").strip():
            node = placement_rules.resolve_bin(wh_doc, str(ln["bin_id"]).strip())
            if not node:
                raise _galat(400, "RAK_TIDAK_ADA", pfx + f"Rak '{ln['bin_id']}' tidak ada di struktur gudang "
                                                        f"{wh_doc.get('name') or ''} — pilih dari daftar lokasi.")
            bin_id, bin_code = node["bin"]["id"], node["bin"].get("code", "")
        line_id = str(ln.get("line_id") or "").strip()
        if not line_id or line_id in dipakai:
            line_id = new_id("ln")
        dipakai.add(line_id)
        biaya = ln.get("unit_cost")
        if biaya is None and not lihat_biaya:
            biaya = biaya_lama.get(line_id)
        biaya = round(float(biaya), 4) if biaya not in (None, "") and float(biaya) > 0 else None
        lines.append({"line_id": line_id, "product_id": prod["id"], "lot": lot, "grade": grade, "unit": unit,
                      "base_unit": base, "unit_cost": biaya, "bin_id": bin_id, "bin_code": bin_code,
                      "lengths": panjang, "qty_base": dasar, "total_rolls": len(panjang),
                      "total_qty": round(sum(dasar), 4)})
        total_roll += len(panjang)
        total_qty += sum(dasar)
        satuan.add(base)
    if total_roll > MAKS_ROLL:
        raise _galat(400, "ROLL_TERLALU_BANYAK", f"Satu dokumen paling banyak {MAKS_ROLL} roll (batas cetak label per "
                                                 "dokumen) — pecah jadi dua dokumen.")
    return {"warehouse_id": wh["id"], "date": tanggal, "supplier_id": sup_id, "supplier_name": sup_name,
            "supplier_dn_number": str(body.get("supplier_dn_number") or "").strip(),
            "note": str(body.get("note") or "").strip(), "lines": lines, "line_count": len(lines),
            "total_rolls": total_roll, "total_qty": round(total_qty, 4),
            "total_unit": next(iter(satuan)) if len(satuan) == 1 else ""}


# ── Baca ─────────────────────────────────────────────────────────────────────────────────────────────────────────────
async def get(receipt_id: str) -> Dict[str, Any]:
    doc = await db[COLL].find_one({"id": receipt_id}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="Barang Masuk Manual tidak ditemukan")
    return doc


async def tampil(doc: Dict[str, Any], *, rinci: bool = True) -> Dict[str, Any]:
    """Bentuk layar: + nama gudang, label status, petunjuk B-1; rinci = nama produk per baris + roll yang lahir."""
    out = dict(doc)
    out["status_label"] = STATUS_LABEL.get(doc.get("status") or "", doc.get("status") or "")
    out["petunjuk"] = PETUNJUK
    wh = await db.warehouses.find_one({"id": doc.get("warehouse_id")}, {"_id": 0, "name": 1, "code": 1}) or {}
    out["warehouse_name"] = wh.get("name") or wh.get("code") or ""
    if not rinci:
        return out
    pids = sorted({ln.get("product_id") for ln in doc.get("lines") or [] if ln.get("product_id")})
    prods = {p["id"]: p async for p in db.products.find({"id": {"$in": pids}}, {"_id": 0, "id": 1, "name": 1, "sku": 1})}
    out["lines"] = [{**ln, "product_name": (prods.get(ln.get("product_id")) or {}).get("name", ""),
                     "sku": (prods.get(ln.get("product_id")) or {}).get("sku", "")} for ln in doc.get("lines") or []]
    ids = list(doc.get("roll_ids") or [])
    if ids:
        found = {r["id"]: r async for r in db.inventory_rolls.find(
            {"id": {"$in": ids}}, {"_id": 0, "id": 1, "roll_no": 1, "product_id": 1, "lot": 1, "dye_lot": 1,
                                   "length_remaining": 1, "unit": 1, "status": 1, "bin_code": 1, "rfid_tag_id": 1})}
        out["rolls"] = [found[i] for i in ids if i in found]
    else:
        out["rolls"] = []
    return out


# ── Tulis draf ───────────────────────────────────────────────────────────────────────────────────────────────────────
async def create(body: Dict[str, Any], actor: Dict[str, Any], entity_id: str) -> Dict[str, Any]:
    isi = await _normalisasi(body, entity_id)
    tgl = isi["date"]
    yymm = tgl[2:4] + tgl[5:7]   # sisipan = bulan TANGGAL DOKUMEN (bukan jam sekarang), pola BKK/BKM
    number = await next_doc_number(COLL, "number", f"BMM-{yymm}-", width=4, scheme="shared",
                                   at=datetime.strptime(tgl, "%Y-%m-%d"))
    doc = {"id": new_id("bmm"), "number": number, "entity_id": entity_id, **isi, "status": "draft",
           "roll_ids": [], "adaptasi": True, "error": None, "created_by": _aktor(actor), "created_at": now_iso(),
           "updated_at": now_iso(), "posted_by": None, "posted_at": None}
    await db[COLL].insert_one(dict(doc))
    return doc


async def update(receipt_id: str, body: Dict[str, Any], actor: Dict[str, Any], *, lihat_biaya: bool) -> Dict[str, Any]:
    lama = await get(receipt_id)
    if lama.get("status") != "draft":
        raise _galat(409, "BUKAN_DRAF", f"Hanya draf yang bisa diubah — dokumen ini {STATUS_LABEL.get(lama.get('status'), lama.get('status'))}.")
    isi = await _normalisasi(body, lama["entity_id"], lama=lama, lihat_biaya=lihat_biaya)
    doc = await db[COLL].find_one_and_update(
        {"id": receipt_id, "status": "draft"},
        {"$set": {**isi, "updated_at": now_iso(), "updated_by": _aktor(actor)}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not doc:
        raise _galat(409, "BUKAN_DRAF", "Dokumen ini baru saja diposting/dibatalkan orang lain — muat ulang.")
    return doc


async def cancel(receipt_id: str, reason: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    doc = await db[COLL].find_one_and_update(
        {"id": receipt_id, "status": "draft"},
        {"$set": {"status": "cancelled", "cancelled_by": _aktor(actor), "cancelled_at": now_iso(),
                  "cancel_reason": (reason or "").strip(), "updated_at": now_iso()}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not doc:
        cur = await get(receipt_id)
        raise _galat(409, "BUKAN_DRAF", "Hanya draf yang bisa dibatalkan — dokumen ini "
                                        f"{STATUS_LABEL.get(cur.get('status'), cur.get('status'))}.")
    return doc


# ── Posting ──────────────────────────────────────────────────────────────────────────────────────────────────────────
async def _rencana(doc: Dict[str, Any]) -> Dict[str, Any]:
    """Langkah PERIKSA posting (tanpa tulisan stok): mode adaptasi, isi dokumen, pembekuan per rak, periode."""
    from services import adaptasi_service
    from services import registration_freeze
    from services.book_date import periksa_periode_dokumen_409
    await adaptasi_service.wajib_aktif(doc["entity_id"])
    isi = await _normalisasi(doc, doc["entity_id"])
    if not isi["total_rolls"]:
        raise _galat(400, "TANPA_ROLL", "Belum ada roll — isi minimal satu baris dengan panjang roll.")
    tujuan = sorted({(ln["bin_id"] or "") for ln in isi["lines"]})
    for bin_id in tujuan:
        await registration_freeze.assert_movable(action="mencatat Barang Masuk Manual", to_warehouse_id=isi["warehouse_id"],
                                                 to_bin_id=bin_id)
    await periksa_periode_dokumen_409(doc["entity_id"], isi["date"], jenis=JENIS)
    return isi


async def _kompensasi(doc: Dict[str, Any], segmen: set, lot_ids: set) -> None:
    """Hapus roll + mutasi dokumen ini (dokumen belum pernah `posted` → semuanya lahir dari posting yang gagal), lalu
    hitung ulang lot dan saldo segmen yang tersentuh."""
    from services import lot_service
    from services.roll_service import rebuild_balance
    async for r in db.inventory_rolls.find({"acquired.via": SOURCE, "acquired.ref_id": doc["id"]},
                                           {"_id": 0, "product_id": 1, "warehouse_id": 1, "owner_entity_id": 1,
                                            "lot_id": 1}):
        segmen.add((r.get("product_id"), r.get("warehouse_id"), r.get("owner_entity_id")))
        if r.get("lot_id"):
            lot_ids.add(r["lot_id"])
    await db.inventory_movements.delete_many({"movement_type": SOURCE, "source_doc_id": doc["id"]})
    await db.inventory_rolls.delete_many({"acquired.via": SOURCE, "acquired.ref_id": doc["id"]})
    for lid in sorted(lot_ids):
        try:
            await lot_service.recompute(lid)
        except Exception as exc:  # noqa: BLE001 — lot hasil posting gagal boleh tidak ada lagi
            logger.warning("[bmm] hitung ulang lot %s gagal: %s", lid, exc)
    for pid, wid, owner in sorted(segmen):
        await rebuild_balance(pid, wid, owner)


async def post(receipt_id: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    from services import roll_service
    doc = await db[COLL].find_one_and_update(
        {"id": receipt_id, "status": "draft"},
        {"$set": {"status": "posting", "posting_started_at": now_iso(), "posting_by": _aktor(actor),
                  "updated_at": now_iso()}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    if not doc:
        cur = await get(receipt_id)
        raise _galat(409, "SUDAH_DIPOSTING", "Dokumen sedang/sudah diposting (atau sudah dibatalkan): "
                                             f"{STATUS_LABEL.get(cur.get('status'), cur.get('status'))}. Muat ulang.")
    segmen: set = set()
    lot_ids: set = set()
    roll_ids: List[str] = []
    pelaku = _aktor(actor)
    try:
        isi = await _rencana(doc)
        wh = isi["warehouse_id"]
        for ln in isi["lines"]:
            segmen.add((ln["product_id"], wh, doc["entity_id"]))
            for k, (panjang, dasar) in enumerate(zip(ln["lengths"], ln["qty_base"])):
                # HPP baris per satuan baris → per satuan dasar (nilai roll = panjang baris × HPP baris); kosong = HPP
                # master (`create_inbound_roll`), master kosong → `cost_missing` (B-5).
                biaya = round(ln["unit_cost"] * panjang / dasar, 4) if ln["unit_cost"] else None
                roll = await roll_service.create_inbound_roll(
                    ln["product_id"], wh, doc["entity_id"], dasar, lot=ln["lot"], dye_lot=ln["lot"],
                    bin_id=ln["bin_id"], grade=ln["grade"], grade_paksa=True, acquired_via=SOURCE, ref_id=doc["id"],
                    created_by=pelaku["name"] or "System", unit_cost=biaya, lot_source="manual",
                    lot_source_ref={"type": SOURCE, "id": doc["id"], "number": doc["number"]},
                    roll_id=roll_id_for(doc["id"], ln["line_id"], k), movement_type=SOURCE, qty_places=4,
                    movement_meta={"source_document": doc["number"], "source_doc_type": SOURCE,
                                   "source_doc_id": doc["id"], "actor": pelaku, "adaptasi": True,
                                   "tanggal": isi["date"], "to_warehouse_id": wh, "to_bin_id": ln["bin_id"] or "",
                                   "to_bin_code": ln["bin_code"]})
                if roll.get("lot_id"):
                    lot_ids.add(roll["lot_id"])
                await db.inventory_rolls.update_one({"id": roll["id"]}, {"$set": {
                    "bin_code": ln["bin_code"], "cost_missing": roll.get("unit_cost") is None,
                    "manual_receipt": {"id": doc["id"], "number": doc["number"], "line_id": ln["line_id"],
                                       "date": isi["date"], "supplier_name": isi["supplier_name"],
                                       "supplier_id": isi["supplier_id"],
                                       "supplier_dn_number": isi["supplier_dn_number"]}}})
                roll_ids.append(roll["id"])
    except Exception as exc:
        try:
            await _kompensasi(doc, segmen, lot_ids)
        except Exception as kexc:  # noqa: BLE001 — id roll turunan: ulang posting tidak menggandakan roll yang tersisa
            logger.error("[bmm] kompensasi %s gagal: %s", doc.get("number"), kexc)
        pesan = _pesan(exc) if isinstance(exc, HTTPException) else "Posting gagal di tengah dan dibatalkan."
        await db[COLL].update_one({"id": receipt_id, "status": "posting"}, {
            "$set": {"status": "draft", "error": pesan, "error_at": now_iso(), "roll_ids": [], "updated_at": now_iso()},
            "$unset": {"posting_started_at": "", "posting_by": ""}})
        if isinstance(exc, HTTPException):
            raise
        logger.exception("[bmm] posting %s gagal", doc.get("number"))
        raise _galat(500, "BMM_GAGAL_DIPOSTING", "Posting gagal di tengah — roll yang sempat dibuat sudah dihapus lagi "
                                                  "dan dokumen kembali draf. Coba lagi; bila berulang hubungi admin.") from exc
    selesai = await db[COLL].find_one_and_update(
        {"id": receipt_id, "status": "posting"},
        {"$set": {**isi, "status": "posted", "roll_ids": roll_ids, "total_rolls": len(roll_ids),
                  "posted_by": pelaku, "posted_at": now_iso(), "error": None, "updated_at": now_iso()},
         "$unset": {"posting_started_at": "", "posting_by": ""}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    return selesai or await get(receipt_id)
