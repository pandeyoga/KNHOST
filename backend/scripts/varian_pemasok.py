"""VP-2 — memindahkan artikel yang sudah ada: asal dan pemasok pindah ke variannya, kode artikel menjadi pendek.

`CT-WV26000004-L-GST` → `CT-WV26000004`. Kode varian (`CT-WV26000004-L-GST-023-A`), label, tag, stok, harga pokok, nomor dokumen, dan jurnal
TIDAK berubah. Logika dan penjelasannya: `services/varian_pemasok_migrasi.py`; spesifikasi `docs/gelombang-besar/SPEK_VARIAN_PEMASOK.md` §1.8.
Database dipilih dari env `MONGO_URL` + `DB_NAME`, seperti skrip lain.

  python backend/scripts/varian_pemasok.py --rencana --keluaran DIR
      HANYA MEMBACA: `rencana.xlsx` + `rencana.json`: artikel, varian, pemasok yang sama di beberapa PT, barang yang pernah dibeli dari
      beberapa pemasok, artikel yang mirip (untuk diputuskan MD), dan yang bermasalah beserta cara menyelesaikannya.

  python backend/scripts/varian_pemasok.py --terapkan --backup-ok [--artikel ID …] [--langkah A|B|AB] [--ambil-alih] [--keluaran DIR]
      Artikel tanpa masalah dipindahkan satu per satu, masing-masing di dalam kuncinya. Aman diulang: yang selesai dilewati, yang terhenti
      diteruskan. Stok, nilai, dan nomor dihitung sebelum dan sesudah (INV-VP-02); beda satu saja → berhenti dan semuanya dibalik.
      `--ambil-alih` = proses sebelumnya sudah pasti mati (tanpa ini, kunci yang baru saja terhenti ditunggu dulu).

  python backend/scripts/varian_pemasok.py --batalkan ID --backup-ok [--langkah A|B|AB]
      Satu artikel kembali persis seperti sebelumnya. Ditolak bila sudah ada varian dari pemasok kedua.

  python backend/scripts/varian_pemasok.py --hitung FILE.json        tulis hitungan INV-VP-02 sekarang
  python backend/scripts/varian_pemasok.py --banding FILE.json       bandingkan hitungan sekarang dengan berkas itu

  python backend/scripts/varian_pemasok.py --tautkan UTAMA SALINAN --backup-ok     satu perusahaan di buku dua PT memakai satu identitas dan kode
  python backend/scripts/varian_pemasok.py --lepaskan SALINAN --backup-ok

Kode keluar: 0 selesai · 1 ada artikel yang gagal · 2 isian perintah kurang · 3 ditolak, tidak ada yang ditulis · 5 stok atau nilai beda.
Data nyata: HANYA atas perintah pemilik, sesudah cadangan, saat gudang tidak bekerja.
"""
import argparse
import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, List, Optional

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fastapi import HTTPException  # noqa: E402

from db import db  # noqa: E402
from services import kode_produk_service as kps  # noqa: E402
from services import varian_pemasok_migrasi as vpm  # noqa: E402


def _cetak(isi: Any) -> None:
    print(json.dumps(isi, ensure_ascii=False, indent=1, default=str))


def _pesan(exc: BaseException) -> str:
    d = getattr(exc, "detail", None)
    return str((d.get("message") or d.get("code")) if isinstance(d, dict) else (d or exc))


def main(argv: Optional[List[str]] = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--rencana", action="store_true")
    mode.add_argument("--terapkan", action="store_true")
    mode.add_argument("--batalkan", metavar="ID")
    mode.add_argument("--hitung", metavar="FILE")
    mode.add_argument("--banding", metavar="FILE")
    mode.add_argument("--tautkan", nargs=2, metavar=("UTAMA", "SALINAN"))
    mode.add_argument("--lepaskan", metavar="SALINAN")
    p.add_argument("--artikel", nargs="+", metavar="ID", default=None, help="hanya artikel ini (bawaan: semua yang berkode baru)")
    p.add_argument("--langkah", choices=("A", "B", "AB"), default="AB")
    p.add_argument("--ambil-alih", action="store_true", help="proses sebelumnya sudah pasti mati")
    p.add_argument("--backup-ok", action="store_true", help="menyatakan deploy/backup.sh sudah dijalankan dan berhasil")
    p.add_argument("--keluaran", default="", help="folder keluaran")
    a = p.parse_args(argv)
    if (a.terapkan or a.batalkan or a.tautkan or a.lepaskan) and not a.backup_ok:
        print("Ditolak: perintah ini mengubah data. Jalankan deploy/backup.sh dulu, lalu tambahkan --backup-ok.", file=sys.stderr)
        return 2
    print(f"Basis data: {db.name}")
    try:
        return asyncio.run(_jalankan(a))
    except ValueError as exc:
        print(f"Ditolak: {exc}", file=sys.stderr)
        return 3
    except (RuntimeError, HTTPException) as exc:
        print(f"Gagal: {_pesan(exc)}\nArtikel yang berhenti di tengah tetap terkunci; jalankan perintah yang sama lagi untuk meneruskannya.", file=sys.stderr)
        return 5 if isinstance(exc, vpm.BedaHitungan) else 1


async def _jalankan(a: argparse.Namespace) -> int:
    if a.rencana:
        h = await vpm.tulis_rencana(Path(a.keluaran or "rencana_varian_pemasok"))
        _cetak(h["ringkasan"])
        print(f"Ditulis: {', '.join(h['berkas'])}. Tidak ada data yang diubah.")
        return 0
    if a.hitung:
        Path(a.hitung).write_text(json.dumps(await vpm.hitungan(), ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        print(f"Ditulis: {a.hitung}")
        return 0
    if a.banding:
        beda = vpm.bandingkan(json.loads(Path(a.banding).read_text(encoding="utf-8")), json.loads(json.dumps(await vpm.hitungan(), default=str)))
        print("Sama persis." if not beda else "BEDA:\n  " + "\n  ".join(beda))
        return 5 if beda else 0
    if a.tautkan:
        _cetak(await kps.satukan_identitas(*a.tautkan))
        return 0
    if a.lepaskan:
        _cetak(await kps.lepaskan_identitas(a.lepaskan))
        return 0
    if a.batalkan:
        _cetak(await vpm.balikkan(a.batalkan, backup_ok=True, langkah=a.langkah, ambil_alih=a.ambil_alih))
        return 0
    h = await vpm.terapkan(a.artikel, backup_ok=True, langkah=a.langkah, ambil_alih=a.ambil_alih)
    folder = Path(a.keluaran or ".")
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / f"hasil_varian_pemasok_{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.json"
    out.write_text(json.dumps(h, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    _cetak(h["ringkasan"])
    for g in h["gagal"]:
        print(f"  gagal {g.get('nama') or g['id']}: {g['sebab']}")
    if h["beda"]:
        print("STOK ATAU NILAI BEDA, semua artikel di jalan ini dibalik:\n  " + "\n  ".join(h["beda"]))
    print(f"Rincian: {out}")
    return 5 if h["beda"] else 1 if h["gagal"] else 0


if __name__ == "__main__":
    sys.exit(main())
