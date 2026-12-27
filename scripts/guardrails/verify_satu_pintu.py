#!/usr/bin/env python3
"""Kedelapan pemeriksa "satu pekerjaan, satu pintu" (INV-PINTU-01…08) dalam satu proses, supaya kode dibaca sekali. Keluar 1 bila ada yang menahan.

Yang menahan hanya masalah BARU. Masalah lama tercatat di `baselines/satu_pintu/` dan jumlahnya hanya boleh turun (keputusan pemilik P1, 28 Des 2026).
Buku daftar pekerjaan: `data/satu_pintu/`. Mencari pekerjaan dan pintu resminya: `verify_pintu_pekerjaan.py --cari <kata>`.

Pakai: python scripts/guardrails/verify_satu_pintu.py            memeriksa
         --self-test            setiap pemeriksa terbukti bisa menahan dan tidak salah tuduh
         --rapikan (--update)   mencabut masalah lama yang sudah beres dan alamat yang sudah ditutup; tidak pernah menambah
         --hanya pekerjaan,kolom   sebagian saja          --acuan origin/main   cabang pembanding untuk penjaga garis dasar
         --ringkas berkas.md    menambahkan tabel ringkas ke berkas
"""
from __future__ import annotations

import sys
import time

import _satu_pintu as D
import verify_pintu_alamat_yatim
import verify_pintu_angka_sama
import verify_pintu_pekerjaan
import verify_pintu_pengaturan
import verify_pintu_penjaga
import verify_pintu_penulis_kolom
import verify_pintu_pesan_penolakan
import verify_pintu_tanpa_batal

SEMUA = [("pekerjaan", "Pekerjaan berpintu ganda yang aturannya beda", verify_pintu_pekerjaan), ("yatim", "Alamat simpan tanpa pemakai", verify_pintu_alamat_yatim),
         ("batal", "Uang atau stok tanpa pembatalan", verify_pintu_tanpa_batal), ("kolom", "Kolom penting ditulis di luar pintunya", verify_pintu_penulis_kolom),
         ("pengaturan", "Pengaturan yang tidak dibaca", verify_pintu_pengaturan), ("angka", "Angka tanpa pembanding", verify_pintu_angka_sama),
         ("pesan", "Pesan menunjuk tombol yang tidak ada", verify_pintu_pesan_penolakan), ("penjaga", "Garis dasar yang dilonggarkan", verify_pintu_penjaga)]


def main(arg) -> int:
    ambil = lambda n: arg[arg.index(n) + 1] if n in arg else ""  # noqa: E731
    hanya = ambil("--hanya").split(",") if "--hanya" in arg else [k for k, _, _ in SEMUA]
    asing = set(hanya) - {k for k, _, _ in SEMUA}
    if asing:
        print(f"tidak dikenal: {', '.join(sorted(asing))}. Pilihan: {', '.join(k for k, _, _ in SEMUA)}"); return 1
    pilih = [x for x in SEMUA if x[0] in hanya]
    if "--self-test" in arg:
        return max(m.uji_diri() for _, _, m in pilih)
    awal, rapikan = bool({"--awal", "--init"} & set(arg)), bool({"--rapikan", "--update"} & set(arg))
    if rapikan and "pekerjaan" in hanya:
        print(f"  buku daftar: {verify_pintu_pekerjaan.rapikan_buku(D.kini())} alamat yang sudah ditutup dicabut"); D._kini[0] = D.Keadaan(D.kini().srv, D.kini().layar, D.buku(), D.kini().alat)
    baris, kode, t0 = [], 0, time.time()
    for k, judul, m in pilih:
        t = time.time(); h = m.periksa(D.kini(), ambil("--acuan")) if k == "penjaga" else m.periksa(D.kini())
        if awal:
            kode |= D.awal([h]) if k != "penjaga" else 0; continue
        if rapikan:
            for b in h.bagian:
                print(f"  {b.nama}: {len(b.dasar)} → {b.rapikan()}")
            continue
        kode |= h.cetak(); baris.append((judul, h.utang, len(h.beres), len(h.baru), time.time() - t)); print()
    if baris:
        print(f"{'Yang dijaga':46}{'Hasil':>8}{'Masalah lama':>14}{'Sudah beres':>13}{'Baru':>6}{'Detik':>7}")
        for j, u, b, n, d in baris:
            print(f"{j:46}{(D.R + 'DITAHAN') if n else (D.G + '  HIJAU')}{D.X} {u:>14}{b:>13}{n:>6}{d:>7.1f}")
        print(f"selesai dalam {time.time() - t0:.0f} detik")
        if ambil("--ringkas"):
            with open(ambil("--ringkas"), "a", encoding="utf-8") as f:
                f.write("| Yang dijaga | Hasil | Masalah lama | Baru |\n|---|---|---|---|\n" + "".join(f"| {j} | {'DITAHAN' if n else 'hijau'} | {u} | {n} |\n" for j, u, _, n, _ in baris))
    return kode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
