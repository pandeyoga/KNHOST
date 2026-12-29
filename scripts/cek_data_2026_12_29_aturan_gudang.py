#!/usr/bin/env python3
"""LAPOR SAJA: aturan barang tiap gudang, dijalankan sebelum memasang ATURAN-GUDANG (29 Des 2026).

Sesudah dipasang, gudang yang aturannya terisi menolak barang lain di semua jalan masuk. Aturan yang sudah ada tidak dihapus; skrip ini menyebutkannya
supaya pemilik tahu gudang mana yang mulai menolak:
  terbatas       aturannya terisi: barang lain akan ditolak. Disebut juga berapa roll di sana yang tidak sesuai (tidak diusir)
  belum diisi    aturannya dipilih tetapi kosong: menerima semua barang, seperti sekarang

Skrip ini HANYA MEMBACA (tidak ada pilihan menerapkan), lewat `services/placement_rules`. Menjalankannya pada data nyata adalah keputusan pemilik.

Pakai (di dalam kontainer backend, repo = /app; DB dari `backend/.env` atau `--db`):
    python /app/scripts/cek_data_2026_12_29_aturan_gudang.py [--db nama] [--json]
Kode keluar: 0 = semua gudang menerima semua barang · 1 = ada yang terbatas atau belum diisi."""
import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List

BACKEND = Path(__file__).resolve().parents[1] / "backend"


async def periksa() -> List[Dict[str, Any]]:
    from db import db
    from services import placement_rules as pr
    rows = []
    async for w in db.warehouses.find({"active": {"$ne": False}}, {"_id": 0}).sort("code", 1):
        if pr.beraturan(w) or pr.belum_diisi(w):
            aturan = {k: v for k, v in pr.warehouse_rules(w).items() if k in pr.DAFTAR_ATURAN and v}
            rows.append({"gudang": w.get("name") or w.get("code") or w["id"], "fungsi": w.get("roles") or [], "aturan": aturan,
                         "golongan": "terbatas" if aturan else "belum diisi", "hanya_disinggahi": pr.hanya_disinggahi(w), "roll_tidak_sesuai": await pr.di_luar_aturan(w)})
    return rows


def cetak(rows: List[Dict[str, Any]]) -> None:
    for g in ("terbatas", "belum diisi"):
        isi = [r for r in rows if r["golongan"] == g]
        print(f"\n{g[0].upper()}{g[1:]}: {len(isi)} gudang")
        for r in isi:
            print(f"  {r['gudang']} ({', '.join(r['fungsi']) or 'fungsi belum diatur'})" + (
                f": {json.dumps(r['aturan'], ensure_ascii=False)}; {r['roll_tidak_sesuai']} roll di sana tidak sesuai" if r["aturan"] else "")
                + (" [hanya disinggahi, aturannya tidak berlaku]" if r["hanya_disinggahi"] else ""))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--db", default="", help="nama database (bawaan: DB_NAME di backend/.env)")
    ap.add_argument("--json", action="store_true", help="cetak JSON, bukan daftar")
    args = ap.parse_args()
    sys.path.insert(0, str(BACKEND))
    try:
        from dotenv import load_dotenv
        load_dotenv(BACKEND / ".env")
    except ImportError:
        pass
    if args.db:
        os.environ["DB_NAME"] = args.db
    print(f"Basis data: {os.environ.get('DB_NAME', '?')} (hanya membaca)", file=sys.stderr)
    rows = asyncio.run(periksa())
    print(json.dumps(rows, ensure_ascii=False, indent=1)) if args.json else cetak(rows)
    return 1 if rows else 0


if __name__ == "__main__":
    sys.exit(main())
