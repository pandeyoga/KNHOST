#!/usr/bin/env python3
"""LAPOR SAJA: transaksi antar-PT yang lahir dua kali untuk satu pesanan, dan yang saldo atau eliminasi grupnya belum tertulis.

Sebabnya (sudah dibetulkan 28 Des 2026): server mati sesudah transaksi antar-PT lahir tetapi sebelum keputusannya tercatat di pesanan, lalu "Atur
pemenuhan" dikirim lagi. Yang pertama tidak tercatat di pesanan, yang kedua tercatat. Data lama tidak diubah oleh perbaikannya.

Bagian laporannya:
  1. kembar          satu pesanan, satu barang, lebih dari satu transaksi yang masih berlaku, dan ada yang tidak tercatat di keputusan pesanannya
  2. lebih dari satu sama, tetapi semuanya tercatat: biasanya orangnya memang menambah; perlu dilihat bila jumlahnya melebihi pesanannya
  3. PR              permintaan beli dari pesanan yang tidak tercatat di pesanannya
  4. eliminasi       transaksi yang sudah berlaku tetapi belum punya eliminasi grup (laba grup terlihat terlalu besar)
Yang di bagian 1 dan 2 belum tentu salah: periksa barangnya, lalu batalkan lewat tombol Batalkan di menu Antar-PT.

Skrip ini HANYA MEMBACA (tidak ada pilihan menerapkan). Menjalankannya pada data nyata adalah keputusan pemilik.

Pakai (di dalam kontainer backend, repo = /app; DB dari `backend/.env` atau `--db`):
    python /app/scripts/cek_data_2026_12_28_antar_pt_kembar.py [--db nama] [--json]
Kode keluar: 0 = tidak ada yang kembar · 1 = ada."""
import argparse
import asyncio
import json
import os
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Set

BACKEND = Path(__file__).resolve().parents[1] / "backend"
BERLAKU = {"$nin": ["cancelled", "draft"]}


def _tercatat(pesanan: Dict[str, Any]) -> Set[str]:
    """Dokumen yang disebut keputusan pemenuhan pesanan ini."""
    semua = list(pesanan.get("fulfillment_decisions") or []) or [pesanan.get("fulfillment_decision") or {}]
    return {x for d in semua for x in [d.get("ref_id"), *(p.get("ref_id") for p in d.get("parts") or [])] if x}


async def periksa(db) -> Dict[str, List[Dict[str, Any]]]:
    """Laporan lengkap. Tidak menulis."""
    per: Dict[str, Dict[str, Dict[str, Any]]] = defaultdict(dict)
    async for t in db.interco_transactions.find({"source_order_id": {"$nin": [None, ""]}, "status": BERLAKU}, {
            "_id": 0, "id": 1, "pair_id": 1, "role": 1, "number": 1, "status": 1, "grand_total": 1, "created_at": 1, "created_by": 1, "source_order_id": 1,
            "source_request_number": 1, "seller_entity_name": 1, "buyer_entity_name": 1, "items.product_id": 1, "items.product_name": 1, "items.quantity": 1}):
        per[t["source_order_id"]].setdefault(t["pair_id"], {})[t["role"]] = t
    pesanan = {o["id"]: o async for o in db.sales_orders.find({"id": {"$in": list(per)}}, {
        "_id": 0, "id": 1, "number": 1, "customer_name": 1, "status": 1, "items.product_id": 1, "items.quantity": 1, "fulfillment_decision": 1,
        "fulfillment_decisions": 1})}
    kembar, banyak = [], []
    for oid, pasangan in per.items():
        o = pesanan.get(oid) or {"id": oid}
        catat = _tercatat(o)
        barang: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for p in pasangan.values():
            d = p.get("seller") or p.get("buyer") or {}
            for i in d.get("items") or []:
                barang[i.get("product_id") or ""].append({
                    "nomor_penjual": (p.get("seller") or {}).get("number", ""), "nomor_pembeli": (p.get("buyer") or {}).get("number", ""),
                    "penjual": d.get("seller_entity_name", ""), "pembeli": d.get("buyer_entity_name", ""), "permintaan": d.get("source_request_number", ""),
                    "barang": i.get("product_name", ""), "jumlah": float(i.get("quantity") or 0), "nilai": float(d.get("grand_total") or 0),
                    "status": d.get("status", ""), "dibuat": d.get("created_at", ""), "oleh": d.get("created_by", ""),
                    "tercatat": any(x["id"] in catat for x in p.values())})
        for pid, rows in barang.items():
            if len(rows) < 2:
                continue
            rows.sort(key=lambda r: (r["dibuat"], r["nomor_penjual"]))
            (kembar if not all(r["tercatat"] for r in rows) else banyak).append({
                "pesanan_id": oid, "pesanan": o.get("number", ""), "pelanggan": o.get("customer_name", ""), "status_pesanan": o.get("status", ""),
                "barang_id": pid, "barang": rows[0]["barang"], "jumlah": round(sum(r["jumlah"] for r in rows), 2),
                "dipesan": round(sum(float(i.get("quantity") or 0) for i in o.get("items") or [] if i.get("product_id") == pid), 2), "transaksi": rows})
    pr = []
    async for p in db.purchase_requisitions.find({"source": "so_repeat", "source_ref_id": {"$nin": [None, ""]}, "status": {"$nin": ["cancelled", "rejected"]}}, {
            "_id": 0, "id": 1, "number": 1, "status": 1, "source_ref_id": 1, "created_at": 1}):
        if not await db.sales_orders.find_one({"id": p["source_ref_id"], "restock_requests.pr_id": p["id"]}, {"_id": 1}):
            o = await db.sales_orders.find_one({"id": p["source_ref_id"]}, {"_id": 0, "number": 1}) or {}
            pr.append({"nomor": p.get("number", ""), "status": p.get("status", ""), "pesanan": o.get("number", ""), "dibuat": p.get("created_at", "")})
    punya = set(await db.intercompany_eliminations.distinct("source_g6_pair_id"))
    tanpa = [{"nomor": t.get("number", ""), "status": t.get("status", ""), "nilai": float(t.get("grand_total") or 0), "dibuat": t.get("created_at", "")}
             async for t in db.interco_transactions.find({"role": "seller", "status": {"$nin": ["cancelled", "draft", "returned"]}, "gl_status": "posted"}, {
                 "_id": 0, "pair_id": 1, "number": 1, "status": 1, "grand_total": 1, "created_at": 1}) if t["pair_id"] not in punya]
    urut = lambda rows, k: sorted(rows, key=lambda r: r.get(k) or "")   # noqa: E731
    return {"kembar": urut(kembar, "pesanan"), "lebih_dari_satu": urut(banyak, "pesanan"), "pr_tidak_tercatat": urut(pr, "nomor"),
            "tanpa_eliminasi": urut(tanpa, "nomor")}


def cetak(h: Dict[str, List[Dict[str, Any]]]) -> None:
    for kunci, judul in (("kembar", "Transaksi antar-PT kembar"), ("lebih_dari_satu", "Lebih dari satu transaksi, semuanya tercatat")):
        print(f"\n{judul}: {len(h[kunci])}")
        for k in h[kunci]:
            print(f"  {k['pesanan']} · {k['pelanggan']} · {k['barang']}: dipesan {k['dipesan']:g}, diambil dari PT lain {k['jumlah']:g}")
            for t in k["transaksi"]:
                print(f"      {t['nomor_penjual']} / {t['nomor_pembeli']} · {t['jumlah']:g} · Rp {t['nilai']:,.0f} · {t['status']} · {t['dibuat'][:16]} oleh {t['oleh']}"
                      f"{'' if t['tercatat'] else ' · TIDAK TERCATAT di pesanan'}".replace(",", "."))
    print(f"\nPR dari pesanan yang tidak tercatat di pesanannya: {len(h['pr_tidak_tercatat'])}")
    for p in h["pr_tidak_tercatat"]:
        print(f"  {p['nomor']} · {p['status']} · pesanan {p['pesanan']} · {p['dibuat'][:16]}")
    print(f"\nTransaksi antar-PT tanpa eliminasi grup: {len(h['tanpa_eliminasi'])}")
    for t in h["tanpa_eliminasi"]:
        print(f"  {t['nomor']} · {t['status']} · Rp {t['nilai']:,.0f} · {t['dibuat'][:16]}".replace(",", "."))


async def _jalan() -> Dict[str, List[Dict[str, Any]]]:
    from db import db
    return await periksa(db)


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
    h = asyncio.run(_jalan())
    print(json.dumps(h, ensure_ascii=False, indent=1)) if args.json else cetak(h)
    return 1 if h["kembar"] else 0


if __name__ == "__main__":
    sys.exit(main())
