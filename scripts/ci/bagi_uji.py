#!/usr/bin/env python3
"""Membagi berkas uji ke N mesin untuk uji luas di GitHub (`.github/workflows/uji-luas.yml`).

    python scripts/ci/bagi_uji.py server 3 10      # berkas untuk mesin ke-3 dari 10, satu per baris
    python scripts/ci/bagi_uji.py mati 1 4         # uji server mati di tiap langkah: sedikit berkas, sangat lama
    python scripts/ci/bagi_uji.py layar 1 4
    python scripts/ci/bagi_uji.py --periksa        # setiap berkas masuk tepat satu mesin; tidak ada yang tertinggal

Pembagiannya tetap: berkas yang sama selalu masuk mesin yang sama selama daftarnya tidak berubah. Bobotnya detik
yang terukur di GitHub (`lama_uji.json`, berkas 15 detik ke atas); berkas lain ditaksir dari jumlah ujinya ditambah ongkos tetap.

`mati` dipisah karena satu berkasnya bisa setengah jam: ujinya dibagi satu per satu ke semua inti (`--dist load`), sedangkan
berkas lain tetap utuh di satu inti karena datanya boleh berlanjut antar-uji.
"""
import json
import re
import sys
from pathlib import Path

AKAR = Path(__file__).resolve().parents[2]
JENIS = {
    "server": ("backend", "tests_mem/**/test_*.py", re.compile(r"^\s*(?:async )?def test_", re.M), 6),
    "mati": ("backend", "tests_mem/**/test_*.py", re.compile(r"^\s*(?:async )?def test_", re.M), 6),
    "layar": ("frontend", "src/**/*.test.js*", re.compile(r"^\s*(?:it|test)(?:\.each)?\s*[(`]", re.M), 3),
}
MESIN = {"server": 10, "mati": 4, "layar": 4}
LAMA = json.loads((Path(__file__).with_name("lama_uji.json")).read_text(encoding="utf-8"))
#: Uji "server mati / beku di tiap tulisan" yang terukur di atas lima menit.
MATI = {"tests_mem/" + n for n in (
    "test_GB_G6-B_titik_mati.py", "test_GB_G7-T3_mati_kas.py", "test_GB_G7-T3_mati_hutang.py", "test_GB_G1H_pisah_mati.py",
    "test_GB_G7-T3_mati_makloon.py", "test_GB_G7-T3_mati_khusus.py", "test_GB_G7-T3_mati_kasus.py", "test_GB_G7T_titik_mati.py")}


def berkas(jenis):
    folder, pola, uji, ongkos = JENIS[jenis]
    dasar = AKAR / folder
    hasil = []
    for p in dasar.glob(pola):
        if "node_modules" in p.parts:
            continue
        nama = p.relative_to(dasar).as_posix()
        if jenis != "layar" and (nama in MATI) != (jenis == "mati"):
            continue
        hasil.append((LAMA.get(nama) or ongkos + len(uji.findall(p.read_text(encoding="utf-8"))), nama))
    return sorted(hasil, key=lambda x: (-x[0], x[1]))


def bagi(jenis, n):
    isi, beban = [[] for _ in range(n)], [0] * n
    for bobot, nama in berkas(jenis):
        i = beban.index(min(beban))
        isi[i].append(nama)
        beban[i] += bobot
    return isi, beban


def periksa():
    semua_server = {p.relative_to(AKAR / "backend").as_posix() for p in (AKAR / "backend").glob("tests_mem/**/test_*.py")}
    if MATI - semua_server or {n for j in ("server", "mati") for _, n in berkas(j)} != semua_server:
        print("✗ server + mati tidak memuat semua berkas uji server, atau daftar MATI menyebut berkas yang tidak ada")
        return 1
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
