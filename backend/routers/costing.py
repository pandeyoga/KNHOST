"""Costing router (EPIC3A) — endpoint WAC / margin per produk.

Akses: izin `costing.view` (PR-T2; bawaan admin + manager — sales tidak melihat HPP/biaya, konsisten EPIC1).
Respons: ARRAY/OBJEK telanjang (kontrak KN3).
"""
from typing import Any, Dict, Optional

from fastapi import APIRouter, Request, Query

from dependencies import require_permission
from pagination import envelope, get_page_params
from services import costing_service

router = APIRouter(prefix="/api/costing")


@router.get("/wac")
async def list_wac(request: Request, entity_id: Optional[str] = Query(None), kategori: str = "", masalah: str = "",
                   ringkas: bool = False, segar: bool = False, batas_rendah: float = 15.0) -> Any:
    """WAC + margin produk aktif. entity_id opsional (cost per entitas). G5-D — dengan `page`: satu halaman (cari `q`, `kategori`,
    `masalah` = rendah | tanpa); `ringkas=1`: angka kartu saja. Tanpa keduanya: semua barang sebagai larik (bentuk lama)."""
    actor = await require_permission(request, "costing", "view")
    if ringkas:
        r = await costing_service.ringkasan_wac(entity_id, batas_rendah, segar)
        return {**r, "rendah": len(r["rendah"]), "tanpa": len(r["tanpa"])}
    if "page" in request.query_params:
        page, page_size, q, _ = get_page_params(request)
        rows, total = await costing_service.wac_halaman(actor, page, page_size, q, kategori, masalah, entity_id, batas_rendah)
        return envelope(rows, total, page, page_size)
    return await costing_service.wac_all(entity_id=entity_id)


@router.get("/wac/{product_id}")
async def get_wac(product_id: str, request: Request, entity_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    """WAC + margin satu produk."""
    await require_permission(request, "costing", "view")
    return await costing_service.wac_for_product(product_id, entity_id=entity_id)
