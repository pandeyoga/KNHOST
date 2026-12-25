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

import math
import re


class RupiahMeragukan(ValueError):
    """Angkanya bisa berarti ribuan atau pecahan; penulisnya yang harus memperjelas."""


BUKAN_ANGKA = "bukan angka"
MERAGUKAN = "tidak jelas ribuan atau pecahan. Tulis titik untuk ribuan dan koma untuk sen, contoh 126.540 atau 126.540,50"


def parse_money(text: str) -> float:
    """Angka rupiah dari sel CSV. `ValueError` (alasannya siap ditulis sesudah isi selnya) bila bukan angka atau meragukan."""
    raw = (text or "").strip().replace(" ", "").replace("Rp", "").replace("rp", "")
    if not raw:
        raise ValueError("kosong")
    if re.search(r",\d{3}(\D|$)|,.*\.", raw):
        raise RupiahMeragukan(MERAGUKAN)
    if "," in raw and "." in raw:            # 126.540,50
        raw = raw.replace(".", "").replace(",", ".")
    elif "," in raw:                          # 126540,5
        raw = raw.replace(",", ".")
    elif raw.count(".") > 1:                  # 1.265.400
        raw = raw.replace(".", "")
    elif raw.count(".") == 1:
        head, _, frac = raw.partition(".")
        kepala = head.lstrip("+-")
        if len(frac) == 3 and 1 <= len(kepala) <= 3 and kepala.strip("0"):   # 126.540 → ribuan; 60000.125 = desimal
            raw = head + frac
    try:
        nilai = float(raw)
    except ValueError:
        nilai = math.nan
    if not math.isfinite(nilai):
        raise ValueError(BUKAN_ANGKA)
    return nilai


def sniff_delimiter(first_line: str) -> str:
    """Excel Indonesia menulis `;`, Excel English menulis `,`. Terima keduanya."""
    return ";" if (first_line or "").count(";") >= (first_line or "").count(",") else ","
