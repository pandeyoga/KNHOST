"""Katalog barang per halaman (G5-D). Isi & aturan: `services/katalog_service.py`."""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Query, Request

from dependencies import require_permission
from entity_scope import entity_ctx, resolve_requested_entity
from services import katalog_service as ks

router = APIRouter(prefix="/api")


def _daftar(teks: str) -> List[str]:
    return [t.strip() for t in (teks or "").split("|") if t.strip()]


@router.get("/products/katalog")
async def katalog(
    request: Request, entity_id: Optional[str] = Query(None), q: str = "", ids: str = Query("", description="koma"),
    category: str = Query("", description="dipisah |"), grade: str = "", color: str = "", design_code: str = "",
    pattern_category: str = "", design_category: str = "", stage: str = "", line: str = "",
    harga_min: Optional[float] = None, harga_max: Optional[float] = None,
    stok: str = Query("", pattern="^(|ada|rendah)$"), city: str = "", hanya_kota: bool = False, customer_id: str = "",
    jual: bool = False, tergantikan: bool = False, per: str = Query("induk", pattern="^(induk|barang)$"),
    page: int = Query(1, ge=1), page_size: int = Query(12, ge=1, le=ks.UKURAN_MAKS), sort: str = "relevance",
) -> Dict[str, Any]:
    """Satu halaman barang seperti yang dilihat pelaku. `city` → `site_stock` (stok di kota itu) untuk barang yang tampil."""
    actor = await require_permission(request, "product", "view")
    ctx = await entity_ctx(request)
    f: Dict[str, Any] = {
        "q": q, "ids": [i for i in ids.split(",") if i.strip()], "category": _daftar(category), "grade": _daftar(grade),
        "color": _daftar(color), "design_code": _daftar(design_code), "pattern_category": _daftar(pattern_category),
        "design_category": _daftar(design_category), "stage": [s for s in stage.replace("|", ",").split(",") if s.strip()],
        "line": line, "harga_min": harga_min, "harga_max": harga_max, "stok": stok, "customer_id": customer_id,
        "jual": jual, "tergantikan": tergantikan}
    from services import site_stock_service as sss
    from services.kota import kunci_kota
    kota = kunci_kota(city)
    pt = resolve_requested_entity(ctx, entity_id) if kota else None
    if kota and hanya_kota:
        f["hanya_kota"] = [pid for pid, s in (await sss.site_stock("", pt, None, city=kota)).items() if s["own_qty"] > 0]
    out = await ks.halaman(actor, ctx, f, entity_id=entity_id, per_induk=per == "induk", page=page, page_size=page_size,
                           urut=sort if sort in ks.URUTAN else "relevance")
    if kota:
        tampil = [p["id"] for p in out["items"]]
        out["site_stock"] = await sss.site_stock("", pt, tampil, city=kota) if tampil else {}
    return out


@router.get("/products/katalog/saringan")
async def saringan(request: Request, customer_id: str = "", line: str = "", jual: bool = False) -> Dict[str, Any]:
    actor = await require_permission(request, "product", "view")
    return await ks.pilihan_saringan(actor, {"customer_id": customer_id, "line": line, "jual": jual, "tergantikan": not jual})
