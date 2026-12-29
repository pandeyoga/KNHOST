#!/usr/bin/env python3
"""LAPOR SAJA: roll yang masih ditandai milik pindah gudang yang tidak ada, atau yang pindahannya sudah selesai atau batal.

Sebabnya (sudah dibetulkan 29 Des 2026, PINDAH-1): saat pindah gudang dibuat, rollnya ditahan dulu dan dokumennya menyusul. Server yang mati di antaranya
meninggalkan roll "dipesan" yang tidak dimiliki siapa pun: tidak bisa dijual, tidak tampil di pindahan mana pun.

Tiga golongan:
  menahan        rollnya tidak bisa dipakai. Dilepas orang yang berwenang dari layar Transfer, bilah "roll masih ditandai", dengan alasan
  tanda saja     rollnya tetap bisa dipakai, tandanya saja yang tertinggal. Dibersihkan dari bilah yang sama
  di jalan       tercatat masih di perjalanan. Dilepas dari bilah yang sama, sesudah barangnya terlihat di gudang yang disebut

Skrip ini HANYA MEMBACA (tidak ada pilihan menerapkan), memakai daftar yang sama dengan layarnya (`services/pindah_gudang.cari_tertahan`).
Menjalankannya pada data nyata adalah keputusan pemilik.

Pakai (di dalam kontainer backend, repo = /app; DB dari `backend/.env` atau `--db`):
    python /app/scripts/cek_data_2026_12_29_roll_pindah_tertahan.py [--db nama] [--json]
Kode keluar: 0 = tidak ada · 1 = ada."""
import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List

BACKEND = Path(__file__).resolve().parents[1] / "backend"


async def periksa(db=None) -> List[Dict[str, Any]]:
    if db is None:
        from db import db
    from services.pindah_gudang import cari_tertahan
    rows = await cari_tertahan()
    gudang = {w["id"]: w.get("name", "") async for w in db.warehouses.find({"id": {"$in": sorted({r["warehouse_id"] for r in rows})}}, {"_id": 0, "id": 1, "name": 1})}
    barang = {p["id"]: p.get("name", "") async for p in db.products.find({"id": {"$in": sorted({r["product_id"] for r in rows})}}, {"_id": 0, "id": 1, "name": 1})}
    return [{**r, "gudang": gudang.get(r["warehouse_id"], r["warehouse_id"]), "barang": barang.get(r["product_id"], r["product_id"]),
             "golongan": "di jalan" if r["di_jalan"] else "menahan" if r["menahan"] else "tanda saja"} for r in rows]


def cetak(rows: List[Dict[str, Any]]) -> None:
    for g in ("menahan", "tanda saja", "di jalan"):
        isi = [r for r in rows if r["golongan"] == g]
        print(f"\n{g[0].upper()}{g[1:]}: {len(isi)} roll")
        for r in isi:
            print(f"  {r['roll_no']} · {r['barang']} · {float(r['length_remaining'] or 0):g} {r['unit'] or ''} · {r['gudang']} · {r['owner_entity_id']} · {r['sebab']}")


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
