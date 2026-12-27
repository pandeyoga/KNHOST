#!/usr/bin/env python3
"""Semua pemeriksa "satu pintu" dalam satu proses (kode dibaca sekali). Keluar 1 bila ada yang merah.

Pakai: python jalankan_semua.py [--self-test] [--rapikan] [--awal] [--hanya pekerjaan,kolom] [--acuan origin/main] [--ringkas berkas.md]
"""
from __future__ import annotations

import contextlib
import io
import re
import sys
import time

import periksa_alamat_yatim
import periksa_pekerjaan
import periksa_pengaturan
import periksa_penjaga
import periksa_penulis_kolom
import periksa_pesan_penolakan
import periksa_tanpa_batal
import uji_angka_sama
from _dasar import G, R, X

SEMUA = [("pekerjaan", "Satu pekerjaan satu pintu", periksa_pekerjaan), ("yatim", "Alamat simpan tanpa pemakai", periksa_alamat_yatim),
         ("batal", "Uang/stok tanpa pembatalan", periksa_tanpa_batal), ("kolom", "Kolom penting ditulis di luar pintu", periksa_penulis_kolom),
         ("pengaturan", "Pengaturan yang tidak dibaca", periksa_pengaturan), ("angka", "Angka tanpa pembanding", uji_angka_sama),
         ("pesan", "Pesan menunjuk tombol yang tidak ada", periksa_pesan_penolakan), ("penjaga", "Penjaga tidak dilonggarkan", periksa_penjaga)]


def main() -> int:
    arg = sys.argv[1:]; uji = "--self-test" in arg
    hanya = arg[arg.index("--hanya") + 1].split(",") if "--hanya" in arg else None
    if "--ringkas" in arg:
        berkas = arg.pop(arg.index("--ringkas") + 1); arg.remove("--ringkas")
    else:
        berkas = ""
    baris, kode, t0 = [], 0, time.time()
    for k, judul, m in SEMUA:
        if hanya and k not in hanya or (k == "penjaga" and ({"--awal", "--rapikan"} & set(arg))):
            continue
        t, tampung = time.time(), io.StringIO()
        with contextlib.redirect_stdout(tampung):
            rc = m.uji_diri() if uji else m.jalan([a for a in arg if a != "--hanya" and a != ",".join(hanya or [])])
        isi = tampung.getvalue(); kode |= rc
        merah = re.findall(r"✗\S* (.+)", isi); angka = re.search(r"hari ini (\d+) · garis dasar (\d+)", isi)
        baris.append((judul, rc, angka.group(1) if angka else "-", len(merah), time.time() - t))
        if rc or "PERLU DIBACA" in isi or "--daftar" in arg:
            print(isi)
    print(f"\n{'Pemeriksa':42}{'Hasil':>8}{'Utang':>8}{'Baru':>6}{'Detik':>8}")
    for j, rc, a, n, d in baris:
        print(f"{j:42}{(R + '   MERAH') if rc else (G + '   HIJAU')}{X}{a:>8}{n:>6}{d:>8.1f}")
    print(f"total {time.time() - t0:.0f} detik")
    if berkas:
        with open(berkas, "a", encoding="utf-8") as f:
            f.write("| Pemeriksa | Hasil | Utang lama | Baru |\n|---|---|---|---|\n" + "".join(f"| {j} | {'MERAH' if rc else 'hijau'} | {a} | {n} |\n" for j, rc, a, n, _ in baris))
    return kode


if __name__ == "__main__":
    sys.exit(main())
