"""FASE G-0 — `inventory.min_cut_qty` (Pengaturan, Stok, Satuan & Alokasi): kain tidak dipotong lebih pendek dari batas ini, karena sisa roll
yang terlalu pendek praktis tidak terjual. PP-27 (PG-033) — satu pemeriksa untuk membuat pesanan dan mengubahnya; dulu hanya saat dibuat."""
from __future__ import annotations

from typing import Any, Dict, List

from fastapi import HTTPException


KUNCI = "inventory.min_cut_qty"


async def periksa(items: List[Dict[str, Any]], entity_id: str) -> None:
    from config_registry import default_of
    from services.config_resolver import value_of
    if not items:
        return
    nilai = await value_of(KUNCI, {"entity_id": entity_id})
    batas = float(default_of(KUNCI) if nilai in (None, "") else nilai)   # 0 = tidak dibatasi
    if batas <= 0:
        return
    for it in items:
        qty = float(it.get("base_quantity") or it.get("quantity") or 0)
        if 0 < qty < batas:
            raise HTTPException(status_code=400, detail=(
                f"{it.get('product_name') or it.get('product_id')}: qty {qty:g} {it.get('base_unit', '')} di bawah minimum potong {batas:g}. "
                "Naikkan qty atau ubah 'Minimum panjang potong kain' di Pengaturan."))
