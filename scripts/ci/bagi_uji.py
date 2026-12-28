#!/usr/bin/env python3
"""Membagi berkas uji ke N mesin untuk uji luas di GitHub (`.github/workflows/uji-luas.yml`).

    python scripts/ci/bagi_uji.py server 3 12      # berkas untuk mesin ke-3 dari 12, satu per baris
    python scripts/ci/bagi_uji.py layar 1 4
    python scripts/ci/bagi_uji.py --periksa        # setiap berkas masuk tepat satu mesin; tidak ada yang tertinggal

Pembagiannya tetap: berkas yang sama selalu masuk mesin yang sama selama daftarnya tidak berubah. Bobotnya jumlah uji di
berkas itu, ditambah ongkos tetap per berkas (tiap berkas server menyalakan aplikasi dari database kosong).
"""
import re
import sys
from pathlib import Path

AKAR = Path(__file__).resolve().parents[2]
JENIS = {
    "server": ("backend", "tests_mem/**/test_*.py", re.compile(r"^\s*(?:async )?def test_", re.M), 6),
    "layar": ("frontend", "src/**/*.test.js*", re.compile(r"^\s*(?:it|test)(?:\.each)?\s*[(`]", re.M), 3),
}
MESIN = {"server": 12, "layar": 4}


def berkas(jenis):
    folder, pola, uji, ongkos = JENIS[jenis]
    dasar = AKAR / folder
    hasil = []
    for p in dasar.glob(pola):
        if "node_modules" in p.parts:
            continue
        hasil.append((ongkos + len(uji.findall(p.read_text(encoding="utf-8"))), p.relative_to(dasar).as_posix()))
    return sorted(hasil, key=lambda x: (-x[0], x[1]))


def bagi(jenis, n):
    isi, beban = [[] for _ in range(n)], [0] * n
    for bobot, nama in berkas(jenis):
        i = beban.index(min(beban))
        isi[i].append(nama)
        beban[i] += bobot
    return isi, beban


def periksa():
    for jenis, n in MESIN.items():
        semua = sorted(nama for _, nama in berkas(jenis))
        isi, beban = bagi(jenis, n)
        if not semua or sorted(x for m in isi for x in m) != semua:
            print(f"✗ {jenis}: pembagian tidak memuat setiap berkas tepat satu kali")
            return 1
        print(f"✓ {jenis}: {len(semua)} berkas di {n} mesin, beban {min(beban)} sampai {max(beban)}")
    return 0


if __name__ == "__main__":
    if sys.argv[1:] == ["--periksa"]:
        raise SystemExit(periksa())
    jenis, ke, dari = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
    if not 1 <= ke <= dari:
        raise SystemExit("nomor mesin di luar jumlahnya")
    print("\n".join(sorted(bagi(jenis, dari)[0][ke - 1])))
