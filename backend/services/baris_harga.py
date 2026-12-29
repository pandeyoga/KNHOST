"""Isian harga yang datang lewat alamat (`?product_ids=a,b&jumlah=10,2&satuan=yard,meter`), satu pembaca untuk keranjang dan Jual BS."""
from __future__ import annotations

from typing import List, Tuple

from fastapi import HTTPException


def urai(product_ids: str, jumlah: str, satuan: str) -> List[Tuple[str, float, str]]:
    """[(barang, jumlah, satuan)]. Jumlahnya kosong = daftar kosong (harga dibaca tanpa jumlah). Urutannya harus sepanjang daftar barangnya."""
    if not (jumlah or "").strip():
        return []
    ids, qty = [x.strip() for x in (product_ids or "").split(",")], [x.strip() for x in jumlah.split(",")]
    unit = [x.strip() for x in (satuan or "").split(",")] if satuan else [""] * len(ids)
    try:
        angka = [max(0.0, float(x or 0)) for x in qty]
    except ValueError:
        angka = []
    if not len(ids) == len(angka) == len(unit):
        raise HTTPException(status_code=400, detail="Jumlah atau satuan barang tidak cocok dengan daftar barangnya.")
    return [(p, q, u) for p, q, u in zip(ids, angka, unit) if p]
