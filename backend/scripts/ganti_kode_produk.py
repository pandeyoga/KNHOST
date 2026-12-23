"""KODE Task 4 — ganti kode produk LAMA ke format baru `KF-WV26000001-L-ABC-002-A` di tempat (product_id tetap).

Dua mode (logika: `services/kode_migrasi_service.py`; spec `docs/superpowers/specs/2026-12-22-kode-produk-baru-design.md`
§5.6). Database dipilih seperti skrip backend lain: env `MONGO_URL` + `DB_NAME` (bawaan dari `backend/.env`; nilai env
yang sudah diset menang).

  python backend/scripts/ganti_kode_produk.py --rencana --keluaran DIR
      HANYA MEMBACA: menulis `rencana.xlsx` (lembar Rencana + Petunjuk) dan `rencana.json` ke DIR. Tidak ada tulisan ke
      database, tidak ada nomor urut yang dipesan (kode_usulan = usulan).

  python backend/scripts/ganti_kode_produk.py --terapkan --rencana FILE.xlsx|FILE.json --backup-ok [--keluaran DIR]
      Menerapkan artikel TANPA masalah dari induk yang ada di berkas (isian pemilik pt/asal/pemasok dibaca dari berkas,
      semua diperiksa ulang). Hasil → DIR/hasil_terapkan_<waktu>.json (bawaan: folder berkas rencana). Idempoten.
      WAJIB sesudah `deploy/backup.sh` — tanda `--backup-ok` adalah pernyataan itu. Produksi HANYA atas perintah pemilik.

  python backend/scripts/ganti_kode_produk.py --batalkan INDUK_ID --backup-ok
      Kembalikan SATU artikel hasil alat ini dari potret sebelum (`ganti_kode.sebelum`): kode, field induk/varian, kode
      lama, salinan SKU, tanda label — HANYA bila tidak ada yang terjadi sejak ganti kode (field diubah lagi, salinan /
      roll / label / job cetak berkode baru, varian baru → ditolak, exit 3, tidak ada yang ditulis). Dokumen berubah
      bersamaan / induk dikunci proses lain → exit 4 (pesan, tanpa traceback; aman diulang). Nomor artikel yang
      terbit tidak dipakai ulang. Sesudahnya hapus baris induk itu dari berkas rencana sebelum --terapkan lagi.
      HANYA atas perintah pemilik.

Contoh salinan produksi lokal:  MONGO_URL=mongodb://kn-dev-mongo-1:27017 DB_NAME=kn_salin_kode \\
    python backend/scripts/ganti_kode_produk.py --rencana --keluaran /tmp/rencana_kode
"""
import argparse
import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import List, Optional

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fastapi import HTTPException  # noqa: E402

from db import db  # noqa: E402
from services import kode_migrasi_service as kms  # noqa: E402


def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--rencana", nargs="?", const="", default=None, metavar="FILE",
                   help="tanpa nilai: susun rencana (hanya membaca); bersama --terapkan: berkas rencana .xlsx/.json")
    p.add_argument("--terapkan", action="store_true", help="terapkan berkas rencana (butuh --rencana FILE --backup-ok)")
    p.add_argument("--backup-ok", action="store_true", help="menyatakan deploy/backup.sh sudah dijalankan & berhasil")
    p.add_argument("--keluaran", default="", help="folder keluaran (rencana.xlsx/json, atau hasil terapkan)")
    p.add_argument("--batalkan", default="", metavar="INDUK_ID", help="batalkan ganti kode satu artikel (butuh --backup-ok)")
    a = p.parse_args(argv)
    if a.batalkan:
        if a.terapkan or a.rencana is not None:
            p.error("--batalkan berdiri sendiri (tanpa --rencana/--terapkan)")
        if not a.backup_ok:
            print("Ditolak: --batalkan memerlukan --backup-ok (jalankan deploy/backup.sh dulu).", file=sys.stderr)
            return 2
        print(f"Membatalkan ganti kode induk {a.batalkan} di database {db.name} …")
        try:
            hasil = asyncio.run(kms.batalkan_artikel(a.batalkan, backup_ok=True))
        except ValueError as exc:   # ada penghalang (sudah ada yang terjadi sesudah ganti kode) — tidak ada yang ditulis
            print(f"Ditolak: {exc}", file=sys.stderr)
            return 3
        except (RuntimeError, HTTPException) as exc:
            # KODE perbaikan (persiapan --terapkan iii) — kalah CAS (dokumen berubah bersamaan) / induk sedang dikunci
            # proses lain: pesan bersih, bukan traceback. Varian yang sudah dikembalikan tidak disentuh lagi saat diulang.
            d = getattr(exc, "detail", None)
            pesan = (d.get("message") or d.get("code")) if isinstance(d, dict) else (d or str(exc))
            print(f"Gagal: {pesan}\nTidak ada data yang rusak — varian yang sudah dikembalikan tetap; jalankan lagi "
                  f"--batalkan {a.batalkan} --backup-ok sesudah proses lain selesai.", file=sys.stderr)
            return 4
        print(json.dumps(hasil, ensure_ascii=False, indent=1, default=str))
        print(hasil["pengingat"])
        return 0
    if not a.terapkan:
        if a.rencana is None:
            p.error("pilih mode: --rencana --keluaran DIR, atau --terapkan --rencana FILE --backup-ok")
        if a.rencana:
            p.error("--rencana FILE hanya bersama --terapkan; untuk menyusun rencana: --rencana --keluaran DIR")
        keluaran = Path(a.keluaran or "rencana_ganti_kode")
        print(f"Menyusun rencana dari database {db.name} (hanya membaca) …")
        hasil = asyncio.run(kms.tulis_rencana(keluaran))
        print(json.dumps(hasil["ringkasan"], ensure_ascii=False, indent=1, default=str))
        print(f"Rencana ditulis: {', '.join(hasil['berkas'])} (database {hasil['database']}; tidak ada yang diubah).")
        return 0
    if not a.backup_ok:
        print("Ditolak: --terapkan memerlukan --backup-ok (jalankan deploy/backup.sh dulu).", file=sys.stderr)
        return 2
    if not a.rencana:
        print("Ditolak: --terapkan memerlukan --rencana FILE (.xlsx hasil tinjau pemilik, atau .json).", file=sys.stderr)
        return 2
    berkas = Path(a.rencana)
    if not berkas.is_file():
        print(f"Ditolak: berkas rencana {berkas} tidak ada.", file=sys.stderr)
        return 2
    print(f"Menerapkan {berkas} ke database {db.name} …")
    hasil = asyncio.run(kms.terapkan(berkas, backup_ok=True))
    keluaran = Path(a.keluaran) if a.keluaran else berkas.parent
    keluaran.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = keluaran / f"hasil_terapkan_{stamp}.json"
    out.write_text(json.dumps(hasil, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(json.dumps(hasil["ringkasan"], ensure_ascii=False, indent=1, default=str))
    print(f"Hasil lengkap: {out}")
    return 1 if hasil["gagal"] else 0


if __name__ == "__main__":
    sys.exit(main())
