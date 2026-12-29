#!/usr/bin/env python3
"""LAPOR SAJA: transaksi antar-PT yang lahir dua kali untuk satu pesanan, dan yang saldo atau eliminasi grupnya belum tertulis.

Sebabnya (sudah dibetulkan 28 Des 2026): server mati sesudah transaksi antar-PT lahir tetapi sebelum keputusannya tercatat di pesanan, lalu "Atur
pemenuhan" dikirim lagi. Yang pertama tidak tercatat di pesanan, yang kedua tercatat. Data lama tidak diubah oleh perbaikannya.

Bagian laporannya:
  1. pasti kembar    lahir dari Atur pemenuhan tetapi tidak tercatat di pesanannya, lalu disusul transaksi yang sama persis (barang, jumlah, PT)
  2. perlu dilihat   tidak tercatat dan disusul transaksi lain, disusul "beli ke pemasok", atau tidak disusul apa pun; juga pesanan yang diambil dari
                     PT lain melebihi yang dipesan. Belum tentu salah: sebabnya tertulis di tiap baris
  3. PR              permintaan beli dari pesanan yang tidak tercatat di pesanannya
  4. eliminasi       transaksi yang sudah berlaku tetapi belum punya eliminasi grup (laba grup terlihat terlalu besar)
Permintaan sales dari menu Permintaan Internal memang tidak tercatat sebagai keputusan pesanan, jadi tidak disebut selama jumlahnya wajar. Yang
memang kembar dibatalkan lewat tombol Batalkan di menu Antar-PT.

Skrip ini HANYA MEMBACA (tidak ada pilihan menerapkan). Menjalankannya pada data nyata adalah keputusan pemilik.

Pakai (di dalam kontainer backend, repo = /app; DB dari `backend/.env` atau `--db`):
    python /app/scripts/cek_data_2026_12_28_antar_pt_kembar.py [--db nama] [--json]
Kode keluar: 0 = tidak ada yang kembar atau perlu dilihat · 1 = ada."""
import argparse
import asyncio
import json
import os
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List

BACKEND = Path(__file__).resolve().parents[1] / "backend"
BERLAKU = {"$nin": ["cancelled", "draft"]}
EPS = 0.01


def _keputusan(pesanan: Dict[str, Any]) -> List[Dict[str, Any]]:
    return list(pesanan.get("fulfillment_decisions") or []) or [d for d in [pesanan.get("fulfillment_decision")] if d]


def _dari_rencana(t: Dict[str, Any]) -> bool:
    """Ditulis Atur pemenuhan saat transaksinya lahir; permintaan sales yang dijadikan transaksi bercatatan lain."""
    return str(t.get("notes") or "").startswith("Pemenuhan ")


def _nilai(rows: List[Dict[str, Any]], dipesan: float, dibeli: List[str]) -> Dict[str, str]:
    """→ {} (wajar) atau {golongan, sebab} untuk semua transaksi satu barang di satu pesanan."""
    for i, r in enumerate(rows):
        if r["tercatat"] or not r["dari_rencana"]:
            continue
        nyusul = [x for x in rows[i + 1:] if x["dari_rencana"]]
        if any(abs(x["jumlah"] - r["jumlah"]) <= EPS and x["penjual"] == r["penjual"] for x in nyusul):
            return {"golongan": "pasti_kembar", "sebab": f"{r['nomor_penjual']} tidak tercatat di pesanan, lalu transaksi yang sama dibuat lagi"}
        if nyusul:
            return {"golongan": "perlu_dilihat", "sebab": f"{r['nomor_penjual']} tidak tercatat di pesanan, lalu diambil lagi dengan jumlah atau PT yang lain"}
        if any(t > r["dibuat"] for t in dibeli):
            return {"golongan": "perlu_dilihat", "sebab": f"{r['nomor_penjual']} tidak tercatat di pesanan, lalu barangnya juga dibeli ke pemasok"}
        return {"golongan": "perlu_dilihat", "sebab": f"{r['nomor_penjual']} tidak tercatat di pesanan"}
    jumlah = sum(r["jumlah"] for r in rows)
    if len(rows) > 1 and jumlah > dipesan + EPS:
        return {"golongan": "perlu_dilihat", "sebab": f"diambil dari PT lain {jumlah:g}, padahal yang dipesan {dipesan:g}"}
    return {}


async def periksa(db) -> Dict[str, List[Dict[str, Any]]]:
    """Laporan lengkap. Tidak menulis."""
    per: Dict[str, Dict[str, Dict[str, Any]]] = defaultdict(dict)
    async for t in db.interco_transactions.find({"source_order_id": {"$nin": [None, ""]}, "status": BERLAKU}, {
            "_id": 0, "id": 1, "pair_id": 1, "role": 1, "number": 1, "status": 1, "grand_total": 1, "created_at": 1, "created_by": 1, "source_order_id": 1, "notes": 1,
            "source_request_number": 1, "seller_entity_name": 1, "buyer_entity_name": 1, "items.product_id": 1, "items.product_name": 1, "items.quantity": 1}):
        per[t["source_order_id"]].setdefault(t["pair_id"], {})[t["role"]] = t
    pesanan = {o["id"]: o async for o in db.sales_orders.find({"id": {"$in": list(per)}}, {
        "_id": 0, "id": 1, "number": 1, "customer_name": 1, "status": 1, "items.product_id": 1, "items.quantity": 1, "fulfillment_decision": 1,
        "fulfillment_decisions": 1})}
    hasil: Dict[str, List[Dict[str, Any]]] = {"pasti_kembar": [], "perlu_dilihat": []}
    for oid, pasangan in per.items():
        o = pesanan.get(oid) or {"id": oid}
        putusan = _keputusan(o)
        catat = {x for d in putusan for x in [d.get("ref_id"), *(p.get("ref_id") for p in d.get("parts") or [])] if x}
        barang: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for p in pasangan.values():
            d = p.get("seller") or p.get("buyer") or {}
            for i in d.get("items") or []:
                barang[i.get("product_id") or ""].append({
                    "nomor_penjual": (p.get("seller") or {}).get("number", ""), "nomor_pembeli": (p.get("buyer") or {}).get("number", ""),
                    "penjual": d.get("seller_entity_name", ""), "pembeli": d.get("buyer_entity_name", ""), "permintaan": d.get("source_request_number", ""),
                    "barang": i.get("product_name", ""), "jumlah": float(i.get("quantity") or 0), "nilai": float(d.get("grand_total") or 0),
                    "status": d.get("status", ""), "dibuat": d.get("created_at", ""), "oleh": d.get("created_by", ""),
                    "tercatat": any(x["id"] in catat for x in p.values()), "dari_rencana": _dari_rencana(d)})
        for pid, rows in barang.items():
            rows.sort(key=lambda r: (r["dibuat"], r["nomor_penjual"]))
            dipesan = round(sum(float(i.get("quantity") or 0) for i in o.get("items") or [] if i.get("product_id") == pid), 2)
            dibeli = [d.get("at") or "" for d in putusan if d.get("mode") == "reorder" and pid in (d.get("products") or [pid])
                      or any(p.get("mode") == "reorder" and p.get("product_id") == pid for p in d.get("parts") or [])]
            n = _nilai(rows, dipesan, dibeli)
            if n:
                hasil[n["golongan"]].append({
                    "pesanan_id": oid, "pesanan": o.get("number", ""), "pelanggan": o.get("customer_name", ""), "status_pesanan": o.get("status", ""),
                    "barang_id": pid, "barang": rows[0]["barang"], "jumlah": round(sum(r["jumlah"] for r in rows), 2), "dipesan": dipesan, "sebab": n["sebab"],
                    "transaksi": rows})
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
    return {**{k: urut(v, "pesanan") for k, v in hasil.items()}, "pr_tidak_tercatat": urut(pr, "nomor"),
            "tanpa_eliminasi": urut(tanpa, "nomor")}


def cetak(h: Dict[str, List[Dict[str, Any]]]) -> None:
    for kunci, judul in (("pasti_kembar", "Pasti kembar"), ("perlu_dilihat", "Perlu dilihat orang")):
        print(f"\n{judul}: {len(h[kunci])}")
        for k in h[kunci]:
            print(f"  {k['pesanan']} · {k['pelanggan']} · {k['barang']}: dipesan {k['dipesan']:g}, diambil dari PT lain {k['jumlah']:g}. {k['sebab'][0].upper() + k['sebab'][1:]}.")
            for t in k["transaksi"]:
                print(f"      {t['nomor_penjual']} / {t['nomor_pembeli']} · {t['jumlah']:g} · Rp {t['nilai']:,.0f} · {t['status']} · {t['dibuat'][:16]} oleh {t['oleh']}"
                      f"{'' if t['tercatat'] else ' · tidak tercatat di pesanan' if t['dari_rencana'] else ' · permintaan ' + (t['permintaan'] or 'langsung')}".replace(",", "."))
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
    return 1 if h["pasti_kembar"] or h["perlu_dilihat"] else 0


if __name__ == "__main__":
    sys.exit(main())
