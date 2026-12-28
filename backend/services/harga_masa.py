"""PP-08 — SATU aturan masa berlaku harga jual, untuk harga per PT (`entity_prices`) dan harga per pelanggan (`customer_prices`).

Dulu masing-masing menulis aturannya sendiri dan keduanya membandingkan teks tanggal: harga yang mulai berlaku pukul 10.00 (persetujuan, impor
tanpa tanggal) mengalahkan harga yang diketik di form pada hari yang sama (tersimpan pukul 00.00), dan tidak pernah ditutup.

  siapa yang menang   `peringkat`: hari mulai berlaku (WIB) terbaru, lalu yang ditetapkan paling akhir. "Ditetapkan" = saat disetujui, atau saat dibuat.
  kapan ditutup       `tutup_yang_lama`: harga baru menutup semua harga yang kalah darinya dan masih berjalan pada hari mulainya. Yang ditutup
                      mencatat penutupnya (`ditutup_oleh`) dan batas akhirnya semula (`valid_until_semula`).
  dibatalkan          `buka_yang_ditutup`: harga yang salah dimatikan → harga yang ditutupnya berlaku lagi.

Penjaga: `scripts/guardrails/verify_harga_jual.py` (INV-HARGA-JUAL-01).
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional

from core_utils import now_iso
from db import db
from services.book_date import tanggal_buku

# Penanda batas hari dari isian tanggal saja (`pricelist_service._norm_dt`, `price_approval_service.norm_until`).
AWAL_HARI, AKHIR_HARI = "T00:00:00+00:00", "T23:59:59+00:00"


def hari_buku(saat: str) -> str:
    """Hari WIB satu stempel. Isian TANGGAL saja (tersimpan `YYYY-MM-DDT00:00:00+00:00`) = tanggal itu sendiri."""
    if len(saat) == 25 and saat.endswith((AWAL_HARI, AKHIR_HARI)):
        return saat[:10]
    try:
        return tanggal_buku(saat)
    except ValueError:
        return str(saat)[:10]


def belum_mulai(vf: str, now: str) -> bool:
    """`valid_from` masih di depan `now`. Isian TANGGAL saja = berlaku mulai tanggal itu WIB: dibanding tanggal buku WIB `now`. Dulu
    dibanding stempel UTC → harga baru baru berlaku pukul 07.00 WIB pada tanggal mulainya."""
    if not vf:
        return False
    if len(vf) == 25 and vf.endswith(AWAL_HARI):
        return vf[:10] > hari_buku(now)
    return vf > now


def sudah_berakhir(vu: str, now: str) -> bool:
    """`valid_until` sudah lewat pada `now`. Isian TANGGAL saja (`YYYY-MM-DDT23:59:59+00:00`) = berlaku sampai akhir
    tanggal itu WIB. Dulu dibanding stempel UTC → harga yang berakhir tanggal X masih dipakai sampai 06.59 WIB X+1."""
    if not vu:
        return False
    if len(vu) == 25 and vu.endswith(AKHIR_HARI):
        return vu[:10] < hari_buku(now)
    return vu < now


def ditetapkan(r: Dict[str, Any]) -> str:
    return r.get("approved_at") or r.get("created_at") or ""


def peringkat(r: Dict[str, Any]) -> tuple:
    return (hari_buku(r.get("valid_from") or ""), ditetapkan(r), r.get("id") or "")


def pilih(calon: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Harga yang dipakai di antara yang sama-sama sedang berlaku."""
    return max(calon, key=peringkat) if calon else None


async def tutup_yang_lama(koleksi: str, ada: Iterable[Dict[str, Any]], baru: Dict[str, Any]) -> int:
    """Tutup harga di `ada` yang digantikan `baru`. Dipanggil SESUDAH `baru` tersimpan, supaya tidak ada saat tanpa harga; yang terputus di
    antaranya tidak salah harga, karena `peringkat` sudah memilih `baru`. Harga terjadwal yang mulainya sesudah `baru` dibiarkan."""
    mulai, n = baru.get("valid_from") or "", 0
    for r in ada:
        if r.get("id") == baru.get("id") or r.get("status") != "active" or peringkat(r) > peringkat(baru):
            continue
        if sudah_berakhir(r.get("valid_until") or "", mulai):
            continue
        n += (await db[koleksi].update_one({"id": r["id"], "status": "active"}, {"$set": {
            "valid_until": mulai, "ditutup_oleh": baru["id"], "updated_at": now_iso(),
            "valid_until_semula": r.get("valid_until_semula", r.get("valid_until") or "")}})).modified_count
    return n


async def buka_yang_ditutup(koleksi: str, rec: Dict[str, Any]) -> int:
    """`rec` baru saja dimatikan → harga yang ditutupnya berlaku lagi sampai batas akhirnya semula. Bila `rec` sendiri sudah digantikan harga
    lain, harga itu yang kini menutupnya. Harga yang ditutup sebelum catatan ini ada tidak ditebak batas akhirnya: tetap tertutup."""
    penerus, n = rec.get("ditutup_oleh") or "", 0
    async for r in db[koleksi].find({"ditutup_oleh": rec["id"], "status": "active"}, {"_id": 0, "id": 1, "valid_until_semula": 1}):
        semula = r.get("valid_until_semula") or ""
        batas = rec.get("valid_until") or ""
        ubah = ({"$set": {"valid_until": batas, "ditutup_oleh": penerus, "updated_at": now_iso()}} if penerus and not (semula and semula < batas) else
                {"$set": {"valid_until": semula, "updated_at": now_iso()}, "$unset": {"ditutup_oleh": "", "valid_until_semula": ""}})
        n += (await db[koleksi].update_one({"id": r["id"], "ditutup_oleh": rec["id"]}, ubah)).modified_count
    return n
