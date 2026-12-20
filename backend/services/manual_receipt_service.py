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
  1. PERIKSA tanpa tulisan (sebelum klaim): status, mode adaptasi PT (`adaptasi_service.wajib_aktif`, 403), gudang boleh
     dipakai PT, rak ada di gudang dan tidak dibekukan pendaftaran awal (`registration_freeze.assert_movable` per rak; tanpa
     rak = beku penuh gudang), periode buku tanggal dokumen terbuka (`book_date.periksa_periode_dokumen_409`), satuan.
  2. CAS `draft` → `posting` (+ `posting_token`, `posting_started_at`, detak `posting_beat_at`); kalah → 409 "Dokumen
     sedang/sudah diposting" (klik ganda / kirim ulang = satu posting). Periksa diulang atas dokumen yang diklaim.
  3. Satu roll per panjang, berurutan, lewat `roll_service.create_inbound_roll(acquired_via="manual_receipt",
     ref_id=<id>, movement_type="manual_receipt", movement_meta={…, adaptasi: True})` — satu mutasi per roll lewat
     `movement_service.record_movement`, lalu `rebuild_balance` (B-7). Id roll turunan (dokumen, baris, urutan); detak per
     roll (token hilang = posting sudah diambil alih → berhenti tanpa menyentuh apa pun).
  4. Gagal di mana pun sesudah klaim — termasuk `CancelledError` (klien putus, server dimatikan/dimuat ulang) →
     kompensasi terlindung (`asyncio.shield`): roll dokumen ini yang BELUM TERSENTUH (masih `available`, tanpa reservasi,
     tag, perpindahan, mutasi lain, panjang utuh) dihapus beserta mutasinya, lot & saldo dihitung ulang, status kembali
     `draft` + `error`. Roll yang sudah tersentuh TIDAK dihapus: dokumen tetap `posting` + `posting_failed` + `error` yang
     menyebut rollnya → posting ulang menyelesaikannya.
  5. Posting yang mati tanpa kompensasi (proses mati/dibunuh) — `posting` tanpa detak lebih dari `KLAIM_BASI_MENIT` — dan
     posting `posting_failed` boleh DIAMBIL ALIH oleh `post` berikutnya: roll yang sudah lahir dipakai lagi (id turunan),
     mutasi `mov_<roll>` yang hilang ditulis, roll yang kurang dibuat, lot & saldo dihitung ulang. `cancel` juga boleh
     mengambil alih (kompensasi lalu `cancelled`; ditolak bila ada roll yang sudah tersentuh).
Tidak memanggil `gl_service` (A-1: nilai persediaan masuk sekali lewat true-up saldo awal saat keuangan mulai dipakai).
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import math
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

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
#: Posting tanpa detak lebih dari ini = prosesnya mati (crash/restart) → `post`/`cancel` berikutnya boleh mengambil alih.
#: Batas teknis (pola `cash_voucher_service.KLAIM_BASI_MENIT`), bukan aturan bisnis; detak ditulis tiap roll.
KLAIM_BASI_MENIT = 10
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


def _jam_wib(iso: Any) -> str:
    try:
        dt = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
        dt = dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
        return f"{dt.astimezone(timezone(timedelta(hours=7))):%H.%M} WIB, {dt.astimezone(timezone(timedelta(hours=7))):%d/%m}"
    except (TypeError, ValueError):
        return "tadi"


def bisa_diambil_alih(doc: Dict[str, Any]) -> bool:
    """Posting yang tertinggal: kompensasinya tertahan roll yang sudah dipakai (`posting_failed`), atau tanpa detak lebih
    dari `KLAIM_BASI_MENIT` (proses mati di tengah)."""
    if doc.get("status") != "posting":
        return False
    batas = (datetime.now(timezone.utc) - timedelta(minutes=KLAIM_BASI_MENIT)).isoformat()
    return bool(doc.get("posting_failed")) or str(doc.get("posting_beat_at") or doc.get("posting_started_at") or "") < batas


def petunjuk_posting(doc: Dict[str, Any]) -> str:
    """Keadaan `posting` yang terbaca manusia (dokumen tidak tampak macet tanpa penjelasan)."""
    if doc.get("status") != "posting":
        return ""
    if doc.get("posting_failed"):
        return ("Posting terhenti di tengah dan tidak bisa dibatalkan otomatis karena sebagian roll sudah dipakai — tekan "
                "Posting lagi untuk menyelesaikannya (roll yang sudah ada dipakai, tidak digandakan).")
    return (f"Posting sedang berjalan (aktivitas terakhir {_jam_wib(doc.get('posting_beat_at') or doc.get('posting_started_at'))}). "
            f"Bila prosesnya terputus, dokumen ini bisa diposting ulang sesudah {KLAIM_BASI_MENIT} menit tanpa aktivitas — "
            "roll yang sudah dibuat dipakai lagi, tidak digandakan.")


async def _nama_gudang(ids: Any) -> Dict[str, str]:
    ids = sorted({i for i in ids if i})
    if not ids:
        return {}
    return {w["id"]: w.get("name") or w.get("code") or "" async for w in db.warehouses.find(
        {"id": {"$in": ids}}, {"_id": 0, "id": 1, "name": 1, "code": 1})}


def _kepala(doc: Dict[str, Any], gudang: Dict[str, str]) -> Dict[str, Any]:
    out = dict(doc)
    out["status_label"] = STATUS_LABEL.get(doc.get("status") or "", doc.get("status") or "")
    out["petunjuk"] = PETUNJUK
    out["petunjuk_posting"] = petunjuk_posting(doc)
    out["warehouse_name"] = gudang.get(doc.get("warehouse_id") or "", "")
    return out


async def tampil_daftar(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Baris daftar: nama gudang satu kueri per halaman."""
    gudang = await _nama_gudang(r.get("warehouse_id") for r in rows)
    return [_kepala(r, gudang) for r in rows]


async def tampil(doc: Dict[str, Any]) -> Dict[str, Any]:
    """Bentuk layar rincian: + nama gudang, label status, petunjuk B-1 (+ keadaan posting), nama produk per baris, roll
    yang lahir (urutan `roll_ids`)."""
    out = _kepala(doc, await _nama_gudang([doc.get("warehouse_id")]))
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
    """Batalkan draf. Posting yang tertinggal (`bisa_diambil_alih`) juga boleh dibatalkan: diambil alih, roll yang belum
    tersentuh dihapus, lalu `cancelled`; ada roll yang sudah dipakai → 409 (selesaikan dengan Posting)."""
    akhir = {"status": "cancelled", "cancelled_by": _aktor(actor), "cancelled_at": now_iso(),
             "cancel_reason": (reason or "").strip(), "updated_at": now_iso()}
    batal = {"id": receipt_id, "status": "draft"}
    doc = await db[COLL].find_one_and_update(batal, {"$set": akhir}, projection={"_id": 0},
                                             return_document=ReturnDocument.AFTER)
    if doc:
        return doc
    cur = await get(receipt_id)
    if not bisa_diambil_alih(cur):
        raise _galat(409, "BUKAN_DRAF", "Hanya draf yang bisa dibatalkan — dokumen ini "
                                        f"{STATUS_LABEL.get(cur.get('status'), cur.get('status'))}. "
                                        f"{petunjuk_posting(cur)}".strip())
    klaimed, tok = await _ambil_alih(cur, actor)
    hasil = await _terlindung(_kompensasi(klaimed, tok, akhir=akhir))
    if hasil.get("diabaikan"):
        raise _galat(409, "SUDAH_DIPOSTING", "Dokumen ini baru saja diambil alih / diposting proses lain — muat ulang.")
    if hasil.get("tertahan"):
        raise _galat(409, "ROLL_SUDAH_DIPAKAI", hasil["pesan"])
    return await get(receipt_id)


# ── Posting ──────────────────────────────────────────────────────────────────────────────────────────────────────────
#: Field keadaan posting (dicabut saat posting selesai / dikembalikan).
_FIELD_POSTING = ("posting_token", "posting_started_at", "posting_beat_at", "posting_by", "posting_failed",
                  "rolls_tertahan")
#: Roll yang BELUM TERSENTUH sejak lahir dari posting (syarat hapus kompensasi; panjang utuh diperiksa per roll).
_SYARAT_UTUH = {"status": "available", "reserved_ref": None, "rfid_tag_id": None, "active_movement": None,
                "earmarked_for": None, "length_reserved": {"$in": [None, 0]}}


async def _rencana(doc: Dict[str, Any]) -> Dict[str, Any]:
    """Langkah PERIKSA posting (tanpa tulisan apa pun): mode adaptasi, isi dokumen, pembekuan per rak, periode."""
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


async def _ambil_alih(cur: Dict[str, Any], actor: Dict[str, Any]) -> Tuple[Dict[str, Any], str]:
    """CAS posting yang tertinggal → token baru milik pemanggil. Saringan = token DAN detak terakhir seperti dibaca
    (posting yang ternyata masih berdetak sesudah dibaca tidak diambil alih). `posting_failed`/`rolls_tertahan` dicabut:
    posting yang diambil alih hanya dilindungi detaknya sendiri (tidak bisa langsung diambil alih orang ketiga). Kalah →
    409."""
    tok, mulai = new_id("pst"), now_iso()
    alih = {"id": cur["id"], "status": "posting", "posting_token": cur.get("posting_token"),
            "posting_beat_at": cur.get("posting_beat_at")}
    doc = await db[COLL].find_one_and_update(alih, {"$set": {
        "posting_token": tok, "posting_started_at": mulai, "posting_beat_at": mulai, "posting_by": _aktor(actor),
        "posting_failed": False,
        "posting_reclaimed": {"at": mulai, "by": _aktor(actor), "from_started_at": cur.get("posting_started_at"),
                              "from_beat_at": cur.get("posting_beat_at"), "failed": bool(cur.get("posting_failed"))},
        "updated_at": mulai}, "$unset": {"rolls_tertahan": ""}}, projection={"_id": 0},
        return_document=ReturnDocument.AFTER)
    if not doc:
        raise _galat(409, "SUDAH_DIPOSTING", "Dokumen ini baru saja diambil alih / diposting proses lain — muat ulang.")
    return doc, tok


async def _masih_milik(receipt_id: str, tok: str) -> bool:
    """Perbarui detak (dasar `KLAIM_BASI_MENIT`) bila dokumen masih `posting` dengan token ini → True; False = sudah
    selesai / diambil alih proses lain."""
    res = await db[COLL].update_one({"id": receipt_id, "status": "posting", "posting_token": tok},
                                    {"$set": {"posting_beat_at": now_iso()}})
    return bool(res.matched_count)


async def _detak(receipt_id: str, tok: str) -> None:
    """Tanda posting masih hidup. Token hilang = posting sudah diambil alih → berhenti tanpa menyentuh apa pun lagi."""
    if not await _masih_milik(receipt_id, tok):
        raise _galat(409, "POSTING_DIAMBIL_ALIH", "Posting dokumen ini sudah diambil alih proses lain (dianggap "
                                                  "terputus) — muat ulang untuk melihat hasilnya.")


#: Tugas kompensasi yang sedang berjalan — rujukan kuat (dokumen asyncio: tugas tanpa rujukan bisa dibuang pengumpul sampah
#: di tengah jalan), dilepas saat selesai.
_TUGAS_LATAR: set = set()


async def _terlindung(coro: Any) -> Any:
    """Jalankan kompensasi sampai selesai walau permintaan dibatalkan (klien putus, server berhenti/dimuat ulang):
    tugas terpisah di balik `asyncio.shield` — bila penunggunya dibatalkan, tugasnya tetap berjalan sampai selesai."""
    tugas = asyncio.ensure_future(coro)
    _TUGAS_LATAR.add(tugas)
    tugas.add_done_callback(_kompensasi_selesai)
    return await asyncio.shield(tugas)


def _kompensasi_selesai(tugas: "asyncio.Future") -> None:
    """Lepas rujukan kuat; galat kompensasi SELALU dicatat di sini (juga bila penunggunya sudah dibatalkan — tidak ada
    lagi yang membaca hasilnya). Membaca `exception()` juga mencegah peringatan "exception was never retrieved"."""
    _TUGAS_LATAR.discard(tugas)
    if tugas.cancelled():
        logger.error("[bmm] kompensasi posting ikut dibatalkan — dokumen tertinggal `posting`, diambil alih sesudah "
                     "%s menit", KLAIM_BASI_MENIT)
        return
    exc = tugas.exception()
    if exc is not None:
        logger.error("[bmm] kompensasi posting gagal: %r — dokumen tertinggal `posting`, diambil alih sesudah %s menit",
                     exc, KLAIM_BASI_MENIT)


async def _rencana_qty(doc: Dict[str, Any], isi: Optional[Dict[str, Any]] = None) -> Dict[str, Dict[str, Any]]:
    """Rencana per roll turunan: `{roll_id: {qty (satuan dasar, 4 desimal), product_id, unit, line}}` dari isi posting
    (`isi`), atau — tanpa isi (pembatalan/pengambilalihan) — periksa ulang dokumen; gagal → baris tersimpan. Pembanding
    KOMPENSASI dan mutasi: field roll yang bisa berubah sah (mis. `length_initial` induk turun saat dipotong) tidak
    pernah dipakai."""
    if isi is None:
        try:
            isi = await _normalisasi(doc, doc["entity_id"])
        except Exception:  # noqa: BLE001 — master berubah/hilang: rencana dari baris tersimpan (draf terakhir)
            isi = {"lines": doc.get("lines") or []}
    out: Dict[str, Dict[str, Any]] = {}
    for ln in isi.get("lines") or []:
        for k, q in enumerate(ln.get("qty_base") or []):
            out[roll_id_for(doc["id"], ln["line_id"], k)] = {"qty": round(float(q), 4), "product_id": ln["product_id"],
                                                             "unit": ln.get("base_unit") or "", "line": ln}
    return out


#: Field roll yang menunjuk roll lain (anak potong, akar, asal) — roll yang dirujuk berarti sudah dipakai (dipotong/diturunkan).
_RUJUKAN_ROLL = ("parent_roll_id", "root_roll_id", "source_roll_id", "split_from", "split_from_roll_id", "origin_roll_id")


async def _roll_dirujuk(ids: List[str]) -> set:
    """Id roll (dari `ids`) yang dirujuk roll LAIN lewat `_RUJUKAN_ROLL` — satu kueri untuk seluruh dokumen."""
    if not ids:
        return set()
    out: set = set()
    async for r in db.inventory_rolls.find({"$or": [{f: {"$in": ids}} for f in _RUJUKAN_ROLL]},
                                           {"_id": 0, "id": 1, **{f: 1 for f in _RUJUKAN_ROLL}}):
        for f in _RUJUKAN_ROLL:
            v = r.get(f)
            if v in ids and v != r["id"]:
                out.add(v)
    return out


async def _tak_tersentuh(r: Dict[str, Any], rencana: Dict[str, Dict[str, Any]], dirujuk: set) -> bool:
    """Roll masih persis seperti saat lahir dari posting ini: roll turunan rencana dokumen, `available`, tanpa
    reservasi/potong tertunda/kunci perpindahan/earmark/tag, `length_initial` = `length_remaining` = panjang RENCANA (induk
    yang dipotong `_split_roll` turun keduanya), tidak dirujuk roll lain (anak potong), dan tanpa mutasi lain selain
    `mov_<roll>` miliknya."""
    rc = rencana.get(r["id"])
    if rc is None or r["id"] in dirujuk:
        return False
    if r.get("status") != "available" or r.get("reserved_ref") or r.get("rfid_tag_id") or r.get("active_movement") \
            or r.get("earmarked_for") or float(r.get("length_reserved") or 0) > 0 or r.get("length_reservations"):
        return False
    for f in ("length_remaining", "length_initial"):
        if abs(float(r.get(f) or 0) - rc["qty"]) > 1e-9:
            return False
    return not await db.inventory_movements.count_documents({"roll_id": r["id"], "id": {"$ne": f"mov_{r['id']}"}})


async def _hitung_ulang(lot_ids: set, segmen: set) -> None:
    from services import lot_service
    from services.roll_service import rebuild_balance
    for lid in sorted(i for i in lot_ids if i):
        try:
            await lot_service.recompute(lid)
        except Exception as exc:  # noqa: BLE001 — lot hasil posting gagal boleh tidak ada lagi
            logger.warning("[bmm] hitung ulang lot %s gagal: %s", lid, exc)
    for pid, wid, owner in sorted(segmen):
        await rebuild_balance(pid, wid, owner)


async def _kompensasi(doc: Dict[str, Any], tok: str, *, akhir: Dict[str, Any],
                      isi: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Batalkan posting milik token `tok`. Hanya bila dokumen MASIH `posting` dengan token itu (posting yang sudah selesai
    atau sudah diambil alih proses lain tidak disentuh sama sekali).

    Roll dokumen ini yang belum tersentuh (`_tak_tersentuh`, dibanding RENCANA dokumen) dihapus (hapus bersyarat:
    status, reservasi, tag, panjang awal & sisa = rencana) beserta
    mutasi `manual_receipt`-nya; lot & saldo dihitung ulang. Semua terhapus → dokumen ditutup dengan `akhir` (draf + error,
    atau `cancelled`). Ada roll yang sudah dipakai → roll itu DIBIARKAN, dokumen tetap `posting` + `posting_failed` + `error`
    yang menyebut rollnya (posting ulang menyelesaikannya; id roll turunan → tidak digandakan).

    Token diperiksa (dan detak diperbarui) sebelum tiap roll: kompensasi yang lama tidak bisa diambil alih di bawahnya,
    dan bila token hilang ia berhenti. Mutasi `manual_receipt` dokumen ini yang rollnya sudah tidak ada (yatim — mis.
    ditulis proses lama sesudah rollnya dihapus) ikut dihapus."""
    if not await _masih_milik(doc["id"], tok):
        return {"diabaikan": True, "tertahan": [], "dihapus": 0}
    segmen, lot_ids, tertahan, dihapus = set(), set(), [], 0
    rencana = await _rencana_qty(doc, isi)
    rolls = await db.inventory_rolls.find({"acquired.via": SOURCE, "acquired.ref_id": doc["id"]},
                                          {"_id": 0}).to_list(MAKS_ROLL * 2)
    dirujuk = await _roll_dirujuk([r["id"] for r in rolls])
    for r in rolls:
        if not await _masih_milik(doc["id"], tok):
            await _hitung_ulang(lot_ids, segmen)
            return {"diabaikan": True, "tertahan": [], "dihapus": dihapus}
        segmen.add((r.get("product_id"), r.get("warehouse_id"), r.get("owner_entity_id")))
        lot_ids.add(r.get("lot_id"))
        if await _tak_tersentuh(r, rencana, dirujuk):
            qty = rencana[r["id"]]["qty"]
            res = await db.inventory_rolls.delete_one({**_SYARAT_UTUH, "id": r["id"], "length_remaining": qty,
                                                       "length_initial": qty})
            if res.deleted_count:
                await db.inventory_movements.delete_many({"roll_id": r["id"], "movement_type": SOURCE,
                                                          "source_doc_id": doc["id"]})
                dihapus += 1
                continue
        tertahan.append(r)
    await _sapu_mutasi_yatim(doc["id"])
    await _hitung_ulang(lot_ids, segmen)
    jaga = {"id": doc["id"], "status": "posting", "posting_token": tok}
    if tertahan:
        nos = [r.get("roll_no") or r["id"] for r in tertahan]
        lagi = f" (+{len(nos) - 10} roll lain)" if len(nos) > 10 else ""
        pesan = (f"Posting terhenti dan tidak bisa dibatalkan otomatis: roll {', '.join(nos[:10])}{lagi} sudah dipakai "
                 "(dicadangkan, dipotong, dipindah, diberi label, atau panjangnya berubah) sehingga tidak dihapus — "
                 "tekan Posting "
                 "lagi untuk menyelesaikan dokumen ini.")
        await db[COLL].update_one(jaga, {"$set": {"posting_failed": True, "error": pesan, "error_at": now_iso(),
                                                  "rolls_tertahan": [r["id"] for r in tertahan],
                                                  "updated_at": now_iso()}})
        return {"tertahan": nos, "pesan": pesan, "dihapus": dihapus}
    await db[COLL].update_one(jaga, {"$set": {**akhir, "roll_ids": [], "updated_at": now_iso()},
                                     "$unset": {k: "" for k in _FIELD_POSTING}})
    return {"tertahan": [], "dihapus": dihapus}


async def _sapu_mutasi_yatim(receipt_id: str) -> int:
    """Hapus mutasi `manual_receipt` dokumen ini yang rollnya sudah tidak ada (dokumen belum `posted` → bukan riwayat)."""
    movs = await db.inventory_movements.find({"movement_type": SOURCE, "source_doc_id": receipt_id},
                                             {"_id": 0, "id": 1, "roll_id": 1}).to_list(MAKS_ROLL * 4)
    ada = {r["id"] async for r in db.inventory_rolls.find({"id": {"$in": [m.get("roll_id") for m in movs]}},
                                                          {"_id": 0, "id": 1})} if movs else set()
    yatim = [m["id"] for m in movs if m.get("roll_id") not in ada]
    if yatim:
        await db.inventory_movements.delete_many({"id": {"$in": yatim}, "movement_type": SOURCE,
                                                  "source_doc_id": receipt_id})
    return len(yatim)


async def _pastikan_mutasi(roll: Dict[str, Any], doc: Dict[str, Any], isi: Dict[str, Any], ln: Dict[str, Any],
                           dasar: float, pelaku: Dict[str, str]) -> None:
    """Posting yang diambil alih (dipanggil untuk SETIAP roll): roll lahir tetapi prosesnya mati sebelum mutasinya
    tertulis → tulis `mov_<roll>` yang hilang lewat penulis baku dengan field yang sama dengan `create_inbound_roll` (id
    tetap: aman diulang). `mov_<roll>` basi (qty/produk/dokumen tidak cocok dengan RENCANA baris — mis. ditulis proses
    lama untuk roll yang sudah dihapus lalu lahir lagi; `$setOnInsert` mempertahankannya) diganti.

    Pembanding dan nilai tulis = rencana baris (`round(dasar, 4)`, produk baris, satuan dasar baris) — BUKAN field roll yang
    bisa berubah sah selama dokumen tertahan (`length_initial` induk turun saat dipotong `_split_roll`; mutasi masuk tetap
    sebesar barang yang datang)."""
    from services.movement_service import record_movement
    mid = f"mov_{roll['id']}"
    m = await db.inventory_movements.find_one({"id": mid}, {"_id": 0, "quantity": 1, "product_id": 1,
                                                            "source_doc_id": 1, "roll_id": 1})
    if m and (m.get("roll_id"), m.get("product_id"), m.get("source_doc_id")) == (roll["id"], ln["product_id"], doc["id"]) \
            and abs(float(m.get("quantity") or 0) - round(float(dasar), 4)) <= 1e-9:
        return
    if m:
        await db.inventory_movements.delete_one({"id": mid, "movement_type": SOURCE, "source_doc_id": doc["id"]})
    await record_movement(
        movement_type=SOURCE, quantity=round(float(dasar), 4), unit=ln["base_unit"],
        product_id=ln["product_id"], warehouse_id=isi["warehouse_id"], owner_entity_id=doc["entity_id"],
        roll_id=roll["id"], lot=roll.get("lot") or "", lot_id=roll.get("lot_id") or "",
        source_document=doc["number"], source_doc_type=SOURCE, source_doc_id=doc["id"], actor=pelaku, adaptasi=True,
        tanggal=isi["date"], to_warehouse_id=isi["warehouse_id"], to_bin_id=ln["bin_id"] or "",
        to_bin_code=ln["bin_code"], movement_id=mid)


async def _tandai_roll(roll: Dict[str, Any], doc: Dict[str, Any], isi: Dict[str, Any], ln: Dict[str, Any]) -> None:
    """Field penanda roll BMM (bukan stok): kode rak, `cost_missing`, rujukan dokumen. Hanya field yang belum ada —
    roll yang sudah dipindah/diubah sesudah posting terputus tidak ditimpa."""
    upd: Dict[str, Any] = {}
    if "bin_code" not in roll and roll.get("bin_id") == ln["bin_id"]:
        upd["bin_code"] = ln["bin_code"]
    if "cost_missing" not in roll:
        upd["cost_missing"] = roll.get("unit_cost") is None
    if not roll.get("manual_receipt"):
        upd["manual_receipt"] = {"id": doc["id"], "number": doc["number"], "line_id": ln["line_id"], "date": isi["date"],
                                 "supplier_name": isi["supplier_name"], "supplier_id": isi["supplier_id"],
                                 "supplier_dn_number": isi["supplier_dn_number"]}
    if upd:
        await db.inventory_rolls.update_one({"id": roll["id"]}, {"$set": upd})


async def post(receipt_id: str, actor: Dict[str, Any]) -> Dict[str, Any]:
    from services import roll_service
    cur = await get(receipt_id)
    pulih = cur.get("status") == "posting"
    if cur.get("status") != "draft" and not bisa_diambil_alih(cur):
        sisa = f" {petunjuk_posting(cur)}" if pulih else " Muat ulang."
        raise _galat(409, "SUDAH_DIPOSTING", "Dokumen sedang/sudah diposting (atau sudah dibatalkan): "
                                             f"{STATUS_LABEL.get(cur.get('status'), cur.get('status'))}.{sisa}")
    await _rencana(cur)   # PERIKSA tanpa tulisan SEBELUM klaim: mode mati / beku / periode tertutup → dokumen tidak disentuh
    pelaku = _aktor(actor)
    if pulih:   # posting tertinggal (proses mati / kompensasi tertahan): diambil alih, roll yang sudah lahir dipakai lagi
        doc, tok = await _ambil_alih(cur, actor)
    else:
        tok, mulai = new_id("pst"), now_iso()
        klaim = {"id": receipt_id, "status": "draft"}
        doc = await db[COLL].find_one_and_update(
            klaim, {"$set": {"status": "posting", "posting_token": tok, "posting_started_at": mulai,
                             "posting_beat_at": mulai, "posting_by": pelaku, "posting_failed": False,
                             "updated_at": mulai}},
            projection={"_id": 0}, return_document=ReturnDocument.AFTER)
        if not doc:
            raise _galat(409, "SUDAH_DIPOSTING", "Dokumen sedang/sudah diposting (atau baru saja diubah) — muat ulang.")
    segmen: set = set()
    lot_ids: set = set()
    roll_ids: List[str] = []
    isi: Optional[Dict[str, Any]] = None
    try:
        isi = await _rencana(doc)   # ulang atas dokumen yang diklaim (draf bisa berubah di antara baca dan klaim)
        wh = isi["warehouse_id"]
        for ln in isi["lines"]:
            segmen.add((ln["product_id"], wh, doc["entity_id"]))
            for k, (panjang, dasar) in enumerate(zip(ln["lengths"], ln["qty_base"])):
                rid = roll_id_for(doc["id"], ln["line_id"], k)
                # HPP baris per satuan baris → per satuan dasar (nilai roll = panjang baris × HPP baris); kosong = HPP
                # master (`create_inbound_roll`), master kosong → `cost_missing` (B-5).
                # Kembar: konversi biaya per satuan yang sama di `roll_service.create_inbound_roll` (blok "INV-GL-DRIFT —
                # unit_cost pemanggil berlaku per satuan PEMANGGIL"); di sini panjang sudah dalam satuan dasar (unit=None).
                biaya = round(ln["unit_cost"] * panjang / dasar, 4) if ln["unit_cost"] else None
                roll = await roll_service.create_inbound_roll(   # id sudah ada (posting terputus) → roll itu apa adanya
                    ln["product_id"], wh, doc["entity_id"], dasar, lot=ln["lot"], dye_lot=ln["lot"],
                    bin_id=ln["bin_id"], grade=ln["grade"], grade_paksa=True, acquired_via=SOURCE, ref_id=doc["id"],
                    created_by=pelaku["name"] or "System", unit_cost=biaya, lot_source="manual",
                    lot_source_ref={"type": SOURCE, "id": doc["id"], "number": doc["number"]},
                    roll_id=rid, movement_type=SOURCE, qty_places=4,
                    movement_meta={"source_document": doc["number"], "source_doc_type": SOURCE,
                                   "source_doc_id": doc["id"], "actor": pelaku, "adaptasi": True,
                                   "tanggal": isi["date"], "to_warehouse_id": wh, "to_bin_id": ln["bin_id"] or "",
                                   "to_bin_code": ln["bin_code"]})
                if pulih:   # posting diambil alih: mutasi tiap roll diperiksa (hilang → ditulis, basi → diganti)
                    await _pastikan_mutasi(roll, doc, isi, ln, dasar, pelaku)
                await _tandai_roll(roll, doc, isi, ln)
                lot_ids.add(roll.get("lot_id"))
                roll_ids.append(roll["id"])
                await _detak(receipt_id, tok)
        if pulih:   # roll dari posting terputus bisa lahir tanpa hitung ulang lot & saldo; mutasi yatim disapu
            await _sapu_mutasi_yatim(receipt_id)
            await _hitung_ulang(lot_ids, segmen)
        selesai = await db[COLL].find_one_and_update(
            {"id": receipt_id, "status": "posting", "posting_token": tok},
            {"$set": {**isi, "status": "posted", "roll_ids": roll_ids, "total_rolls": len(roll_ids),
                      "posted_by": pelaku, "posted_at": now_iso(), "error": None, "updated_at": now_iso()},
             "$unset": {k: "" for k in _FIELD_POSTING}},
            projection={"_id": 0}, return_document=ReturnDocument.AFTER)
        if not selesai:
            raise _galat(409, "POSTING_DIAMBIL_ALIH", "Posting dokumen ini sudah diambil alih proses lain — muat ulang.")
    except BaseException as exc:  # noqa: BLE001 — termasuk CancelledError (klien putus / server berhenti): kompensasi dulu
        pesan = _pesan(exc) if isinstance(exc, HTTPException) else "Posting gagal di tengah dan dibatalkan."
        hasil: Optional[Dict[str, Any]] = None
        try:
            hasil = await _terlindung(_kompensasi(doc, tok, akhir={"status": "draft", "error": pesan,
                                                                   "error_at": now_iso()}, isi=isi))
        except BaseException:  # noqa: BLE001 — dibatalkan lagi / gagal (dicatat `_kompensasi_selesai`): diambil alih nanti
            hasil = None
        if not isinstance(exc, Exception):   # CancelledError / KeyboardInterrupt / SystemExit: tidak ada penerima jawaban
            raise
        if hasil and hasil.get("diabaikan"):   # token hilang (diambil alih proses lain): tidak ada yang dihapus/dikembalikan
            kode = (exc.detail or {}).get("code") if isinstance(exc, HTTPException) and isinstance(exc.detail, dict) else ""
            sebab = "" if kode == "POSTING_DIAMBIL_ALIH" else (
                f" Posting ini berhenti karena: {_pesan(exc)}" if isinstance(exc, HTTPException) else
                " Posting ini berhenti karena gangguan di tengah.")
            raise _galat(409, "POSTING_DIAMBIL_ALIH", "Posting dokumen ini sudah diambil alih proses lain (dianggap "
                                                      f"terputus) — muat ulang untuk melihat hasilnya.{sebab}") from exc
        if hasil and hasil.get("tertahan"):   # roll terpakai dibiarkan → pemanggil diberi tahu, bukan galat asli saja
            sebab = _pesan(exc) if isinstance(exc, HTTPException) else "Posting gagal di tengah."
            raise _galat(exc.status_code if isinstance(exc, HTTPException) else 500, "POSTING_TERHENTI",
                         f"{sebab.rstrip('.')}. {hasil['pesan']}") from exc
        if isinstance(exc, HTTPException):
            raise
        logger.exception("[bmm] posting %s gagal", doc.get("number"))
        if hasil is None:
            raise _galat(500, "BMM_GAGAL_DIPOSTING", "Posting gagal di tengah dan pembersihannya belum selesai — dokumen "
                                                      f"bisa diposting ulang sesudah {KLAIM_BASI_MENIT} menit.") from exc
        raise _galat(500, "BMM_GAGAL_DIPOSTING", "Posting gagal di tengah — roll yang sempat dibuat sudah dihapus lagi "
                                                  "dan dokumen kembali draf. Coba lagi; bila berulang hubungi admin.") from exc
    return selesai
