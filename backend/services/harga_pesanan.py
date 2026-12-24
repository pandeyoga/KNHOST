"""G1-I (X1-18) — harga nol tidak boleh masuk pesanan (satu pintu untuk semua pembuat baris pesanan).

Dulu barang tanpa harga jual (mis. hasil impor Excel barang masuk manual) bisa dipesan dengan nilai Rp0, lolos verifikasi,
dan terkirim: harga pokok dibebankan tanpa pendapatan. Sekarang baris berharga ≤ 0 ditolak SEBELUM nomor diambil dan stok
dipesan, kecuali:
  * Pesanan Sample (sample gratis memang Rp0; jenis pesanannya sendiri);
  * pesanan pengganti retur — harganya potret transaksi asal, bukan harga daftar;
  * PT yang menyalakan `sales.boleh_harga_nol` (bawaan mati).

Pemakai: `routers/sales_orders.create_order` (kasir komputer & HP, admin sales, pesanan khusus) dan
`so_override_service._new_item` (barang ditambahkan ke pesanan yang sudah ada); `routers/dashboard` memakai penandanya.
Pesanan BS punya pemeriksaan sendiri (`bs_penjualan.periksa_harga`), dan mengubah harga lewat amandemen sudah menolak
harga ≤ 0.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List

from fastapi import HTTPException

KUNCI = "sales.boleh_harga_nol"


async def boleh_harga_nol(entity_id: str) -> bool:
    from services.config_resolver import value_of
    return bool(await value_of(KUNCI, {"entity_id": entity_id}))


def pesan(nama: Iterable[str]) -> str:
    """"Harga <barang> belum ditetapkan. …" — barang kembar disebut sekali, lebih dari tiga diringkas."""
    urut: List[str] = list(dict.fromkeys(str(n) for n in nama if n))
    sisa = len(urut) - 3
    daftar = ", ".join(urut[:3]) + (f" dan {sisa} barang lain" if sisa > 0 else "")
    return f"Harga {daftar or 'barang'} belum ditetapkan. Minta MD mengisi harganya dulu."


def tanpa_harga(items: Iterable[Dict[str, Any]]) -> List[str]:
    """Nama barang di baris pesanan yang harganya ≤ 0 (baris sample tidak dihitung)."""
    return [it.get("product_name") or it.get("sku") or it.get("product_id") or "" for it in items or []
            if not it.get("is_sample") and float(it.get("price") or 0) <= 0]


async def alasan_tolak(items: Iterable[Dict[str, Any]], entity_id: str) -> str:
    """Kalimat penolakan, atau "" bila semua baris boleh masuk pesanan PT itu."""
    kosong = tanpa_harga(items)
    return pesan(kosong) if kosong and not await boleh_harga_nol(entity_id) else ""


async def tandai_harga_pt(products: List[Dict[str, Any]], entity_id: str = "") -> None:
    """Katalog: barang yang harga UMUM-nya nol tetapi sudah punya harga PT → `harga_pt_ada: True` (tanda saja).
    Tanpa PT (Semua PT) = punya harga di PT mana pun."""
    nol = {p["id"]: p for p in products if p.get("price") in (None, 0)}
    if not nol:
        return
    if entity_id:
        from services import pricelist_service
        harga = await pricelist_service.resolve_many(entity_id, list(nol), nol)
        ada = [pid for pid, h in harga.items() if h["source"] == "entity" and h["price"] > 0]
    else:
        from db import db
        ada = await db.entity_prices.distinct("product_id", {"product_id": {"$in": list(nol)}, "status": "active"})
    for pid in ada:
        nol[pid]["harga_pt_ada"] = True


async def periksa(items: Iterable[Dict[str, Any]], entity_id: str) -> None:
    """Untuk pembuat pesanan baru: 400 bila ada barang tanpa harga."""
    from services.customer_order_guard import pengganti_retur_berjalan
    if pengganti_retur_berjalan():
        return
    alasan = await alasan_tolak(items, entity_id)
    if alasan:
        raise HTTPException(status_code=400, detail=alasan)
