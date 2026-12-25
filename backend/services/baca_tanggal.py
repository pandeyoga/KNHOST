"""SATU definisi "cara membaca tanggal yang diketik orang atau ditulis Excel" untuk seluruh sistem.

Berkas yang disimpan ulang dari Excel menulis `17/12/2026`, mutasi bank menulis `12 JUL 2026` atau `12/07`. Hari selalu di depan
bulan (gaya Indonesia). Yang tidak terbaca menjadi "" (`parse_date`) atau ditolak berkalimat (`batas_berlaku`), tidak pernah
disimpan apa adanya: masa berlaku dibandingkan sebagai teks, jadi `17/12/2026` yang tersimpan membuat harga baru tidak pernah
menang atau tidak pernah berakhir.

`parse_date`     mutasi bank, impor absensi, dan semua yang di bawah ini.
`batas_berlaku`  masa berlaku harga (harga PT, harga pelanggan, pengajuan harga khusus): satu pintu tanggal → batas hari.
"""
from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from services.book_date import hari_ini, tanggal_buku

# ── Bulan Indonesia & Inggris (mis. "12 JUL 2026", "12 AGU 2026") ────────────
MONTHS = {
    "jan": 1, "feb": 2, "peb": 2, "mar": 3, "apr": 4, "mei": 5, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "agu": 8, "ags": 8, "sep": 9, "okt": 10, "oct": 10,
    "nov": 11, "des": 12, "dec": 12,
}

#: `17/12` atau `17 Des`: hanya sah bila tahunnya diketahui dari berkasnya (mutasi bank).
TANPA_TAHUN = re.compile(r"^\d{1,2}([/.-]\d{1,2}|[\s./-]*[A-Za-z]{3,})$")


def strict_iso_date(s: Any) -> str:
    """G3 D4-BANK-01 — 'YYYY-MM-DD' hanya bila tanggal kalender sah (2026-02-30/13-01 → "")."""
    txt = str(s or "").strip()[:10]
    try:
        return datetime.strptime(txt, "%Y-%m-%d").strftime("%Y-%m-%d") if len(txt) == 10 else ""
    except ValueError:
        return ""


def parse_date(raw: Any, fmt: str = "auto", year_hint: int = 0, wajib_tahun: bool = False) -> str:
    """Tanggal isian → `YYYY-MM-DD`, "" bila tidak terbaca. `wajib_tahun` = `17/12` tanpa tahun dianggap tidak terbaca."""
    if wajib_tahun and TANPA_TAHUN.match(str(raw or "").strip()):
        return ""
    return strict_iso_date(_parse_date_loose(raw, fmt, year_hint))


def _parse_date_loose(raw: Any, fmt: str = "auto", year_hint: int = 0) -> str:
    """Ubah teks tanggal menjadi `YYYY-MM-DD` ("" bila tidak terbaca).

    Mendukung `dd/mm/yyyy`, `dd-mm-yy`, `yyyy-mm-dd`, `yyyymmdd`, `yymmdd`,
    `dd MMM yyyy` (bulan Indonesia/Inggris), dan **`dd/mm` tanpa tahun**
    (BCA) — tahunnya diambil dari `year_hint` (mis. tahun periode statement).
    """
    if raw is None:
        return ""
    s = str(raw).strip()
    if not s:
        return ""
    s = s.split(" ")[0] if (" " in s and re.match(r"^\d{4}-\d{2}-\d{2}", s)) else s
    y = year_hint or hari_ini().year

    # ISO / kompak
    m = re.match(r"^(\d{4})-(\d{1,2})-(\d{1,2})", s)
    if m:
        return f"{int(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    if fmt == "yyyymmdd" and re.fullmatch(r"\d{8}", s):
        return f"{s[0:4]}-{s[4:6]}-{s[6:8]}"
    if fmt == "yymmdd" and re.fullmatch(r"\d{6}", s):
        return f"20{s[0:2]}-{s[2:4]}-{s[4:6]}"
    if re.fullmatch(r"\d{8}", s):
        return f"{s[0:4]}-{s[4:6]}-{s[6:8]}"

    # dd MMM yyyy / dd-MMM-yy
    m = re.match(r"^(\d{1,2})[\s./-]*([A-Za-z]{3,})[\s./-]*(\d{2,4})?$", s)
    if m:
        mon = MONTHS.get(m.group(2)[:3].lower())
        if mon:
            yy = m.group(3)
            year = int(yy) if yy and len(yy) == 4 else (2000 + int(yy) if yy else y)
            return f"{year:04d}-{mon:02d}-{int(m.group(1)):02d}"

    # dd/mm[/yyyy]  ·  dd-mm[-yy]
    m = re.match(r"^(\d{1,2})[/.-](\d{1,2})(?:[/.-](\d{4}|\d{2}))?$", s)
    if m:
        d, mo, yy = int(m.group(1)), int(m.group(2)), m.group(3)
        if fmt.startswith("mm/"):            # format Amerika bila diminta eksplisit
            d, mo = mo, d
        year = int(yy) if yy and len(yy) == 4 else (2000 + int(yy) if yy else y)
        if 1 <= mo <= 12 and 1 <= d <= 31:
            return f"{year:04d}-{mo:02d}-{d:02d}"
    return ""


def batas_berlaku(nilai: Any, *, akhir_hari: bool = False, nama: str = "Tanggal") -> str:
    """Isian masa berlaku → batas hari `YYYY-MM-DDT00:00:00+00:00` (atau `T23:59:59+00:00`). Kosong → "". Stempel waktu lengkap
    yang sah dipakai apa adanya. Selain itu `ValueError` berkalimat yang menyebut isinya."""
    v = str(nilai if nilai is not None else "").strip()
    if not v:
        return ""
    v = re.sub(r"^(\d{4}-\d{2}-\d{2}) 00:00:00$", r"\1", v)   # sel tanggal Excel yang diubah jadi teks
    iso = re.match(r"\d{4}-\d{1,2}-\d{1,2}", v)
    if iso and iso.end() < len(v):
        try:
            tanggal_buku(v)
            return v.replace(" ", "T", 1)
        except ValueError:
            hari = ""
    else:
        hari = parse_date(v, wajib_tahun=True)
    if not hari:
        raise ValueError(f"{nama} \u201c{v}\u201d tidak terbaca. Tulis hari/bulan/tahun, contoh 31/12/2026, atau 2026-12-31.")
    return f"{hari}T23:59:59+00:00" if akhir_hari else f"{hari}T00:00:00+00:00"
