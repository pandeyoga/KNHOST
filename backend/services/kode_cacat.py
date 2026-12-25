"""Bentuk kode cacat kain (G3-C): SATU aturan untuk Pengaturan, Lembar Inspect, HP, dan cetakan.

Di lembar, kode ditulis menempel dengan poinnya ("CG2" = kode CG, 2 poin): angka terakhir selalu poinnya, sisanya kodenya. Kode yang
diterima Pengaturan karena itu harus selalu bisa dibaca balik dari tulisan itu. Pasangannya di layar:
`frontend/src/features/inspections/kodeCacat.js`; kesamaannya dijaga `tests_mem/test_GB_G3-C_kode_lebar.py`.
Kode di hasil yang sudah tersimpan tidak diperiksa ulang: lembar mengenalinya dari hasil itu sendiri.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List

MAKS = 10
BENTUK = re.compile(r"[A-Z][A-Z0-9]{0,9}")
TANPA_KODE = "X"   # di lembar: cacat yang kodenya belum dipilih ("X2")


def periksa_daftar(label: str, value: Any) -> List[Dict[str, str]]:
    """Baris Pengaturan `qc.defect_codes` → kode huruf besar berikut artinya. Bentuk yang tidak bisa dibaca di lembar dan kode ganda
    ditolak dengan kalimat yang menyebut barisnya."""
    out: List[Dict[str, str]] = []
    baris: Dict[str, int] = {}
    for i, r in enumerate(value if isinstance(value, list) else [], 1):
        if not isinstance(r, dict):
            raise ValueError(f"{label} baris {i}: isinya tidak sah.")
        kode, arti = str(r.get("code") or "").strip().upper(), str(r.get("label") or "").strip()
        if not kode:
            raise ValueError(f"{label} baris {i}: kodenya belum diisi. Isi kodenya, atau hapus barisnya.")
        if not BENTUK.fullmatch(kode):
            raise ValueError(f"{label} baris {i}: kode “{kode}” tidak bisa dipakai. Tulis huruf dan angka saja tanpa spasi, diawali huruf, "
                             f"paling panjang {MAKS}, misalnya KO atau KOTOR.")
        if kode == TANPA_KODE:
            raise ValueError(f"{label} baris {i}: kode {TANPA_KODE} sudah dipakai lembar pemeriksaan untuk cacat tanpa kode. Pakai kode lain.")
        if kode in baris:
            raise ValueError(f"{label}: kode “{kode}” tertulis dua kali, di baris {baris[kode]} dan {i}. Hapus salah satunya.")
        baris[kode] = i
        out.append({"code": kode, "label": arti})
    for kode, i in baris.items():
        if kode[-1] in "1234" and kode[:-1] in baris:
            raise ValueError(f"{label} baris {i}: kode “{kode}” tertukar dengan kode “{kode[:-1]}” {kode[-1]} poin, karena di lembar poin ditulis "
                             "sesudah kodenya. Ganti salah satunya.")
    return out
