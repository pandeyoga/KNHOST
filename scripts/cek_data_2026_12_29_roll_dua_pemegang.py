#!/usr/bin/env python3
"""LAPOR SAJA: roll yang sudah telanjur dipegang dua pihak, beserta nomor kedua dokumennya.

Sebabnya (sudah dibetulkan 29 Des 2026, PP-06): tiap dokumen menandai rollnya sendiri tanpa melihat tanda yang lain. Roll yang dikerjakan
menurut jumlah di Stok terinci dilepas kembali ke stok jual padahal masih di bengkel, lot proses ulang tidak mengeluarkan rollnya dari stok,
dan roll sisihan satu toko diambil pihak lain.

Empat golongan:
  dua pemegang        dua dokumen berbeda mengaku memegang seluruh roll yang sama
  dipegang tapi bebas dokumennya masih memegang (bengkel, usulan hapus, mitra proses ulang), tetapi rollnya bisa dijual atau dipesan
  lebih dari isinya   bagian yang dijanjikan ke beberapa dokumen melebihi panjang rollnya
  cara lama           masih ditahan atau diproses menurut jumlah; dilepas dari kartu rollnya, dengan alasan

Skrip ini HANYA MEMBACA (tidak ada pilihan menerapkan). Rollnya dibereskan orang lewat dokumen yang disebut. Menjalankannya pada data nyata adalah
keputusan pemilik.

Pakai (di dalam kontainer backend, repo = /app; DB dari `backend/.env` atau `--db`):
    python /app/scripts/cek_data_2026_12_29_roll_dua_pemegang.py [--db nama] [--json]
Kode keluar: 0 = tidak ada · 1 = ada."""
import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

BACKEND = Path(__file__).resolve().parents[1] / "backend"
GOLONGAN = ("dua pemegang", "dipegang tapi bebas", "lebih dari isinya", "cara lama")
#: Memegang seluruh rollnya: dua di antaranya dengan dokumen berbeda = bentrok.
UTUH = ("perbaikan", "mitra", "retur_beli", "hapus_bs", "pesanan", "pindah", "keluar_manual", "dokumen", "sisihan")
KELUAR = ("consumed", "delivered", "returned_supplier")
BEBAS = ("available", "reserved", "committed", "picked", "packed")


def nilai(roll: Dict[str, Any], pelanggan: Dict[str, str], proses_ulang: Dict[str, str]) -> List[Tuple[str, List[Dict[str, str]]]]:
    """`[(golongan, pemegang yang bersangkutan)]` satu roll. `pelanggan` = {id pesanan: pelanggannya}: sisihan toko itu sendiri bukan bentrok."""
    from services import pemegang_roll
    if roll.get("status") in KELUAR:
        return []
    semua, out = pemegang_roll.catatan(roll), []
    sebagian = {(x.get("ref") or {}).get("id") for x in roll.get("length_reservations") or []}
    utuh = [c for c in semua if c["jenis"] in UTUH and not (c["id"] in sebagian and c["id"] != (roll.get("reserved_ref") or {}).get("id"))]
    milik = {pelanggan.get(c["id"], "") for c in semua if c["jenis"] == "pesanan"} | {c["id"] for c in semua if c["jenis"] == "pesanan"}
    pindah = (roll.get("reserved_ref") or {}).get("type") == "wh_transfer"      # roll sisihan boleh pindah gudang; sisihannya ikut
    utuh = [c for c in utuh if not (c["jenis"] == "sisihan" and (c["id"] in milik or pindah))]
    if len({c["id"] for c in utuh}) > 1:
        out.append(("dua pemegang", utuh))
    if roll.get("status") in BEBAS:
        lepas = [c for c in semua if c["jenis"] in ("perbaikan", "hapus_bs")]
        if roll.get("lot_id") in proses_ulang:
            lepas.append({"jenis": "mitra", "id": "", "nomor": f"lot proses ulang {proses_ulang[roll['lot_id']]}"})
        if lepas:
            out.append(("dipegang tapi bebas", lepas))
    janji = sum(float(x.get("qty") or 0) for x in roll.get("length_reservations") or [])
    if janji > float(roll.get("length_remaining") or 0) + 0.01:
        out.append(("lebih dari isinya", [c for c in semua if c["id"] in sebagian]))
    if any(c["jenis"] == "ember" for c in semua):
        out.append(("cara lama", [{"jenis": "ember", "id": "", "nomor": (roll.get("bucket_ref") or {}).get("reason") or (roll.get("bucket_ref") or {}).get("note") or ""}]))
    return out


async def periksa(db=None) -> List[Dict[str, Any]]:
    if db is None:
        from db import db
    from services import pemegang_roll
    proses_ulang = {x["id"]: x.get("lot_number") or x["id"] async for x in db.inventory_lots.find({"source": "rework", "process.partner_id": {"$nin": [None, ""]}},
                                                                                                    {"_id": 0, "id": 1, "lot_number": 1})}
    ada = [{k: {"$nin": [None, ""]}} for k in ("reserved_ref.id", "repair_open", "supplier_return_ref.id", "bs_hapus_id", "earmarked_for.id")]
    rolls = await db.inventory_rolls.find({"status": {"$nin": list(KELUAR)}, "$or": [
        *ada, {"length_reservations.0": {"$exists": True}}, {"status": {"$in": ["hold", "wip", "subcon"]}}, {"lot_id": {"$in": list(proses_ulang)}}]}, {"_id": 0}).to_list(None)
    so = sorted({c["id"] for r in rolls for c in pemegang_roll.catatan(r) if c["jenis"] == "pesanan"})
    pelanggan = {x["id"]: x.get("customer_id") or "" async for x in db.sales_orders.find({"id": {"$in": so}}, {"_id": 0, "id": 1, "customer_id": 1})}
    gudang = {w["id"]: w.get("name", "") async for w in db.warehouses.find({}, {"_id": 0, "id": 1, "name": 1})}
    out = []
    for r in rolls:
        for golongan, pegang in nilai(r, pelanggan, proses_ulang):
            nomor = await pemegang_roll._nomor(pegang)
            out.append({"golongan": golongan, "roll_no": r.get("roll_no") or r["id"], "status": r.get("status"), "panjang": float(r.get("length_remaining") or 0),
                        "satuan": r.get("unit") or "", "gudang": gudang.get(r.get("warehouse_id"), ""), "pt": r.get("owner_entity_id") or "",
                        "pemegang": [f"{pemegang_roll._JENIS[c['jenis']][2]} {nomor.get((c['jenis'], c['id'])) or c['nomor'] or c['id']}".strip() for c in pegang]})
    return sorted(out, key=lambda x: (GOLONGAN.index(x["golongan"]), x["roll_no"]))


def cetak(rows: List[Dict[str, Any]]) -> None:
    for g in GOLONGAN:
        isi = [r for r in rows if r["golongan"] == g]
        print(f"\n{g[0].upper()}{g[1:]}: {len(isi)} roll")
        for r in isi:
            print(f"  {r['roll_no']} · {r['panjang']:g} {r['satuan']} · {r['status']} · {r['gudang']} · {r['pt']} · {'; '.join(r['pemegang'])}")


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
