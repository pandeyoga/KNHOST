"""G2-C (SEK-11) — status data master hanya nilai yang dikenal.

Dulu pembaruan master menerima teks apa pun sebagai status. Barang, pemasok, atau karyawan berstatus asing hilang dari semua
proses yang menyaring "aktif" tanpa satu pesan pun. Data lama tidak diubah: nilai lama yang dikirim ulang apa adanya diterima.
"""
from __future__ import annotations

from typing import Any, Dict

from fastapi import HTTPException

from db import db

LABEL: Dict[str, str] = {
    "active": "Aktif", "inactive": "Nonaktif", "resigned": "Keluar", "hadir": "Hadir", "telat": "Telat", "izin": "Izin", "cuti": "Cuti",
    "alpha": "Alpha", "libur": "Libur", "flagged": "Perlu diperiksa",
    "archived": "Diarsipkan",
}
DASAR = ("active", "inactive")
#: Koleksi yang statusnya bukan sekadar aktif/nonaktif.
KHUSUS: Dict[str, tuple] = {
    "hr_employees": ("active", "inactive", "resigned"),
    "product_templates": ("active", "inactive", "archived"),
    "hr_attendance": ("hadir", "telat", "izin", "cuti", "alpha", "libur", "flagged"),
}


async def periksa(koleksi: str, isian: Dict[str, Any], doc_id: str = "") -> None:
    """Tolak 400 bila `isian["status"]` bukan nilai yang dikenal; status kosong dari formulir dibuang (tidak mengubah apa pun).
    `doc_id` diisi saat memperbarui, supaya data lama yang statusnya sudah asing masih bisa disimpan tanpa mengubah statusnya."""
    if "status" not in isian:
        return
    nilai = isian["status"]
    if nilai in (None, ""):
        isian.pop("status")
        return
    boleh = KHUSUS.get(koleksi, DASAR)
    if isinstance(nilai, str) and nilai in boleh:
        return
    if doc_id:
        lama = await db[koleksi].find_one({"id": doc_id}, {"_id": 0, "status": 1}) or {}
        if "status" in lama and lama["status"] == nilai:
            return
    raise HTTPException(status_code=400, detail=f"Status “{str(nilai)[:40]}” tidak dikenal. Pilihannya: {', '.join(LABEL[x] for x in boleh)}.")
