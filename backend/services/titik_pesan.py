"""G1-I (temuan X1-12) — titik pesan ulang & jumlah pesan yang BERLAKU untuk satu barang.

Urutan: BS kiloan dan barang berkode grade BS → tidak pernah dipesan ulang (`dibeli_ulang`); angka milik barang (0 = barang itu tidak dipantau); selain itu bawaan PT
`inventory.reorder.titik_bawaan` / `jumlah_bawaan` (0 = tidak dipantau / pakai kekurangan stok).

Dulu server menulis 300/500 ke setiap barang tanpa isian saat menyala. Barang yang masih membawa pasangan titipan itu
dibaca sebagai "ikut bawaan PT" (nilainya tidak diubah di data); angka yang disimpan pengguna bertanda
`titik_pesan_sendiri` (`routers/products.update_product`). Dipakai Saran Beli dan asisten; peringatan stok menipis punya
ambang bawaannya sendiri (`inventory.low_stock_default_qty`).
"""
from __future__ import annotations

from typing import Any, Dict, Tuple

K_TITIK = "inventory.reorder.titik_bawaan"
K_JUMLAH = "inventory.reorder.jumlah_bawaan"
#: Angka yang dulu dititipkan server ke barang tanpa isian.
TITIPAN_LAMA = (300.0, 500.0)
#: Penanda barang yang titik pesannya disimpan pengguna.
TANDA_SENDIRI = "titik_pesan_sendiri"
#: Isian barang yang dibutuhkan `berlaku` (untuk pemanggil yang memakai proyeksi).
KOLOM = {"reorder_point": 1, "reorder_qty": 1, "bs_kiloan": 1, "grade": 1, TANDA_SENDIRI: 1}
#: Barang yang memang dibeli lagi, sebagai saringan `products`; bentuk satu barangnya `dibeli_ulang`. Barang BS datang dari sortiran, bukan dari pemasok.
DIBELI_ULANG = {"bs_kiloan": {"$ne": True}, "grade": {"$ne": "BS"}}


def dibeli_ulang(produk: Dict[str, Any]) -> bool:
    return not produk.get("bs_kiloan") and str(produk.get("grade") or "").strip().upper() != "BS"


async def bawaan(entity_id: str = "") -> Tuple[float, float]:
    """(titik, jumlah) bawaan PT; tanpa PT / Semua PT → nilai grup."""
    from services.config_resolver import value_of
    ctx = {"entity_id": entity_id if entity_id and entity_id != "all" else ""}
    return float(await value_of(K_TITIK, ctx) or 0), float(await value_of(K_JUMLAH, ctx) or 0)


def sendiri(produk: Dict[str, Any]) -> bool:
    """Barang ini punya titik pesan sendiri (bukan ikut bawaan PT)?"""
    if produk.get(TANDA_SENDIRI):
        return True
    if produk.get("reorder_point") is None:
        return False
    return (float(produk.get("reorder_point") or 0), float(produk.get("reorder_qty") or 0)) != TITIPAN_LAMA


async def catatan_pengaturan() -> str:
    """Kalimat kartu pengaturan titik pesan bawaan: berapa barang aktif yang memakainya dan berapa yang tidak."""
    from db import db
    ikut = punya = nol = 0
    async for p in db.products.find({"status": "active", **DIBELI_ULANG}, {"_id": 0, **KOLOM}):
        if not sendiri(p):
            ikut += 1
        elif float(p.get("reorder_point") or 0) > 0:
            punya += 1
        else:
            nol += 1
    return (f"Barang aktif saat ini: {ikut} mengikuti angka bawaan, {punya} punya titik pesan sendiri, {nol} bertitik "
            "pesan 0 (tidak dipantau dan tidak mengikuti angka bawaan). Barang BS tidak dihitung.")


def berlaku(produk: Dict[str, Any], nilai_bawaan: Tuple[float, float]) -> Tuple[float, float]:
    """(titik pesan, jumlah pesan) yang berlaku. Titik 0 = tidak disarankan."""
    if not dibeli_ulang(produk):
        return 0.0, 0.0
    if sendiri(produk):
        return float(produk.get("reorder_point") or 0), float(produk.get("reorder_qty") or 0)
    return nilai_bawaan
