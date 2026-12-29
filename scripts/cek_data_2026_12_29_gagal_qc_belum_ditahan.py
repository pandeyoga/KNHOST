#!/usr/bin/env python3
"""LAPOR SAJA: roll yang akan ditahan sendiri begitu PP-06 dipasang, supaya gudang dan sales tahu lebih dulu.

Sebelum PP-06, roll yang ditolak di SPK QC 4 poin baru ditahan saat SPK-nya ditutup. Sesudah dipasang, penyapu (saat server menyala dan tiap 10
menit) menahan roll dari SPK yang masih terbuka dan barisnya tertulis tolak dalam 7 hari terakhir. Pesanan yang memakai rollnya diganti roll lain dan
salesnya dikabari. Skrip ini menyebut roll-roll itu dengan syarat yang sama persis (`inspection_service.gagal_belum_ditahan`).

HANYA MEMBACA (tidak ada pilihan menerapkan). Menjalankannya pada data nyata adalah keputusan pemilik. Yang memang boleh dipakai dikoreksi dulu
hasilnya di SPK itu, sebelum pemasangan.

Pakai (di dalam kontainer backend, repo = /app; DB dari `backend/.env` atau `--db`):
    python /app/scripts/cek_data_2026_12_29_gagal_qc_belum_ditahan.py [--db nama] [--json]
Kode keluar: 0 = tidak ada · 1 = ada."""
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
    from core_utils import now_iso
    from services import pemegang_roll
    from services.inspection_service import gagal_belum_ditahan
    from services.niat import OTOMATIS_HARI, batas_basi
    baris = await gagal_belum_ditahan(batas_basi(OTOMATIS_HARI * 24 * 60), now_iso())
    rolls = {r["id"]: r async for r in db.inventory_rolls.find({"id": {"$in": [ln["roll_id"] for _, ln in baris]}}, {"_id": 0})}
    gudang = {w["id"]: w.get("name", "") async for w in db.warehouses.find({}, {"_id": 0, "id": 1, "name": 1})}
    out = []
    for spk, ln in baris:
        r = rolls.get(ln["roll_id"]) or {"id": ln["roll_id"]}
        pegang = [c for c in pemegang_roll.catatan(r) if c["jenis"] in ("pesanan", "sisihan")]
        nomor = await pemegang_roll._nomor(pegang)
        out.append({"roll_no": r.get("roll_no") or ln.get("roll_no") or r["id"], "spk": spk.get("number") or spk["id"], "ditolak_oleh": ln.get("qc_by") or "",
                    "pada": ln.get("qc_at") or spk.get("updated_at") or "", "sebab": ln.get("qc_remark") or ln.get("remark") or "", "status": r.get("status") or "tidak ditemukan",
                    "panjang": float(r.get("length_remaining") or 0), "satuan": r.get("unit") or "", "gudang": gudang.get(r.get("warehouse_id"), ""),
                    "pt": r.get("owner_entity_id") or "", "dipakai": [nomor.get((c["jenis"], c["id"])) or c["nomor"] or c["id"] for c in pegang]})
    return sorted(out, key=lambda x: (x["gudang"], x["spk"], x["roll_no"]))


def cetak(rows: List[Dict[str, Any]]) -> None:
    if not rows:
        print("Tidak ada roll yang akan ditahan sendiri sesudah pemasangan.")
        return
    print(f"{len(rows)} roll akan ditahan sendiri sesudah pemasangan. Kabari gudang dan sales pesanannya dulu.\n")
    for x in rows:
        print(f"{x['gudang'] or 'gudang tidak dikenal'} · {x['roll_no']} · {x['panjang']:g} {x['satuan']} · {x['pt']} · {x['spk']} ditolak {x['ditolak_oleh'] or 'QC'} {x['pada'][:10]}"
              + (f": {x['sebab']}" if x["sebab"] else "") + (f" · dipakai {', '.join(x['dipakai'])}" if x["dipakai"] else ""))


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
