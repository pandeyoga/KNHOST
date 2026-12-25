"""SATU definisi “cara membaca angka rupiah dari CSV” untuk seluruh sistem.

Kenapa dipisah: dua layar harga (harga per badan usaha & harga per pelanggan)
sama-sama mengimpor CSV buatan orang, dan file dari lapangan datang dalam dua
gaya penulisan sekaligus. Kalau tiap layar menebak sendiri, satu layar akan
membaca `126.540` sebagai 1.265.400 — pernah terjadi dan mahal.

Kasus nyata yang WAJIB benar:
    "126.540"    → 126540    (titik = pemisah ribuan, gaya Indonesia)
    "1.265.400"  → 1265400   (banyak titik = ribuan)
    "126540.00"  → 126540.0  (titik = desimal, hasil ekspor sistem)
    "126.540,50" → 126540.5  (titik ribuan + koma desimal)
    "126540,5"   → 126540.5  (koma desimal)
    "Rp 126.540" → 126540    (orang menempel “Rp”)

Yang DITOLAK karena bisa dibaca dua cara (G2-D): koma dengan tepat tiga angka di belakangnya ("126,540" = 126 ribu atau 126,54?)
dan koma di depan titik ("1,265.40", gaya Inggris). Dulu terbaca Rp 126,54 dan Rp 1,27 tanpa pemberitahuan. Faktor dan
konversi ("0,914") bukan rupiah: dibaca `core_utils.parse_decimal`, bukan di sini.
"""
from __future__ import annotations

import re

from core_utils import baca_angka


class RupiahMeragukan(ValueError):
    """Angkanya bisa berarti ribuan atau pecahan; penulisnya yang harus memperjelas."""


BUKAN_ANGKA = "bukan angka"
MERAGUKAN = "tidak jelas ribuan atau pecahan. Tulis titik untuk ribuan dan koma untuk sen, contoh 126.540 atau 126.540,50"


def parse_money(text: str) -> float:
    """Angka rupiah dari sel CSV. `ValueError` (alasannya siap ditulis sesudah isi selnya) bila bukan angka atau meragukan.
    Artinya sama dengan isian layar (`core_utils.baca_angka`); di berkas yang meragukan ditolak karena tidak ada yang melihatnya
    terbaca berapa: koma berisi tiga angka, koma sebelum titik, dan titik ribuan yang diakhiri titik desimal ("1.400.5")."""
    raw = (text or "").strip()
    if not re.sub(r"(?i)rp\.?|\s", "", raw):
        raise ValueError("kosong")
    if re.search(r",\d{3}(\D|$)|,.*\.|\.\d{3}\.(?!\d{3}(\D|$))\d", raw):
        raise RupiahMeragukan(MERAGUKAN)
    try:
        return baca_angka(raw, uang=True)
    except ValueError:
        raise ValueError(BUKAN_ANGKA) from None


def sniff_delimiter(first_line: str) -> str:
    """Excel Indonesia menulis `;`, Excel English menulis `,`. Terima keduanya."""
    return ";" if (first_line or "").count(";") >= (first_line or "").count(",") else ","
