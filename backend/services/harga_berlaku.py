"""G6-C — SATU pembaca harga barang di satu pesanan untuk retur: nilai retur, perkiraannya di layar, cutloss, dan harga
pesanan pengganti.

Harga berlaku = harga baris sesudah diskon dan sesudah koreksi yang notanya sudah terbit (`amendment_service.effective_order`),
per satuan dasar, belum termasuk PPN. Dulu nilai retur memakai harga sesudah koreksi sedangkan pesanan pengganti memakai harga
semula: toko yang menukar barang yang sama ditagih selisihnya.
"""
from typing import Any, Dict, Iterable, List, Sequence

from db import db

#: field pesanan yang cukup untuk menghitung harga berlaku (daftar banyak pesanan dibaca sekaligus)
PROYEKSI = {"_id": 0, "id": 1, "entity_id": 1, "items": 1, "order_discount_percent": 1, "tax_override": 1, "tax_snapshot": 1,
            "ppn_rate": 1, "ppn_mode": 1, "ppn_amount": 1, "grand_total": 1, "is_pkp": 1, "dpp_nilai_lain": 1,
            **{f"allocations.{k}": 1 for k in ("id", "line_id", "source")}, "rencana_kirim": 1}   # P2-C — baris asal tiap roll


def rasio_ppn(order: Dict[str, Any]) -> float:
    """PPN per rupiah nilai tanpa PPN (F-10: rasio dokumennya, jadi DPP nilai lain ikut)."""
    ppn = float(order.get("ppn_amount") or 0)
    net = round(float(order.get("grand_total") or 0) - ppn, 2)
    return ppn / net if ppn > 0 and net > 0 else 0.0


def baris_berlaku(order: Dict[str, Any]) -> Dict[str, List[List[Any]]]:
    """{produk: [[jumlah dasar, harga berlaku, id baris], …]} per baris pesanan yang nilainya SUDAH berlaku (`pesanan_berlaku`). Id baris
    hanya terisi untuk barang yang ada di beberapa baris."""
    diskon = float(order.get("order_discount_percent") or 0)
    tanpa_ppn = 1 / (1 + rasio_ppn(order)) if order.get("ppn_mode") == "included" else 1.0
    out: Dict[str, List[List[Any]]] = {}
    for it in order.get("items") or []:
        q = float(it.get("base_quantity") or it.get("quantity") or 0)   # KN-B22 — per satuan DASAR
        jual, nilai = float(it.get("quantity") or 0), it.get("line_total")
        if nilai is not None and q > 0:
            harga = float(nilai or 0) / q   # KN-B23 — sesudah diskon baris
        else:
            harga = float(it.get("price", it.get("unit_price", 0)) or 0)
            if q > 0 and jual > 0 and abs(q - jual) > 1e-9:
                harga = harga * jual / q
        if diskon > 0:
            harga = round(harga * (1 - diskon / 100.0), 4)
        out.setdefault(it.get("product_id") or "", []).append([q, harga * tanpa_ppn, it.get("line_id") or ""])
    return out


async def pesanan_berlaku(order: Dict[str, Any]) -> Dict[str, Any]:
    from services.amendment_service import effective_order
    from services.baris_pesanan import urut_keluar
    if not (order or {}).get("id"):
        return dict(order or {})
    o = await effective_order(order)
    return {**o, "items": await urut_keluar(order, o.get("items") or [])}   # P1-G — yang diretur = yang sudah dikirim


def _rata(baris: Iterable[Sequence[Any]]) -> float:
    baris = list(baris)
    q = sum(b[0] for b in baris)
    return round(sum(b[0] * b[1] for b in baris) / q, 4) if q > 0 else 0.0


async def harga_pesanan(order: Dict[str, Any]) -> Dict[str, float]:
    """{produk: harga berlaku} satu pesanan. Barang yang ada di beberapa baris = rata-ratanya, dan tiap rollnya yang sudah dikirim ikut
    disebut dengan harga barisnya sendiri: {roll: harga}. Dibaca lewat `harga_item`."""
    from services.baris_pesanan import baris_roll
    baris = baris_berlaku(await pesanan_berlaku(order))
    per_baris = {b[2]: b[1] for isi in baris.values() for b in isi if b[2]}
    return {**{pid: _rata(b) for pid, b in baris.items()},
            **{r: _rata((q, per_baris[lid]) for lid, q in milik) for r, milik in (await baris_roll(order)).items()}}


def harga_item(per: Dict[str, float], item: Dict[str, Any]) -> float:
    """Harga berlaku satu baris retur dari `harga_pesanan`: milik rollnya sendiri, selain itu milik barangnya."""
    panjang = item.get("roll_qtys") or {}
    milik = [(float(panjang.get(r) or 0) or 1.0, per[r]) for r in item.get("roll_ids") or [] if r in per]
    return _rata(milik) if milik else per.get(item.get("product_id") or "", 0.0)


async def harga_banyak(order_ids: List[str]) -> Dict[str, Dict[str, float]]:
    """{id pesanan: `harga_pesanan`}. Hanya pesanan yang pernah dikoreksi atau berisi barang kembar yang dihitung satu per satu."""
    from services.baris_pesanan import ada_kembar
    ids = [i for i in dict.fromkeys(order_ids) if i]
    if not ids:
        return {}
    terkoreksi = set(await db.doc_amendments.distinct("doc_id", {"doc_id": {"$in": ids}}))
    return {o["id"]: (await harga_pesanan(o) if o["id"] in terkoreksi or ada_kembar(o) else {p: _rata(b) for p, b in baris_berlaku(o).items()})
            async for o in db.sales_orders.find({"id": {"$in": ids}}, PROYEKSI)}
