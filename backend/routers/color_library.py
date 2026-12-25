"""M0 — Color Library router (master warna Pantone-style).

Koleksi `color_library` = SHARED (tak di-scope entitas), mirip products/uoms.
Endpoint auth wajib via require_permission resource "color".
Respons = ARRAY/OBJEK telanjang (kontrak KN, tanpa envelope).
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Request, Query
from fastapi.responses import Response
from pydantic import BaseModel

from db import db
from dependencies import has_permission, require_permission, audit
from entity_scope import entity_ctx, resolve_list_scope
from schemas import ColorCreate, ColorPatch
from services import color_service as svc
from services import color_lock_service as lock
from services.color_card_pdf import render_customer_color_card

router = APIRouter(prefix="/api")


@router.get("/color-library")
async def list_color_library(
    request: Request,
    q: str = Query(""),
    family: str = Query(""),
    system: str = Query(""),
    status: str = Query("active"),
    scope: str = Query("", description="internal | customer | kosong = semua"),
    customer_id: Optional[str] = Query(None, description="pemesan: hanya warna yang boleh dipakainya; kosong = belum ada pemesan"),
) -> List[Dict[str, Any]]:
    await require_permission(request, "color", "view")
    rows = await svc.list_colors(q=q, family=family, system=system, status=status, scope=scope)
    if customer_id is None:
        return rows
    tutup = await lock.terkunci_untuk(customer_id)
    return [r for r in rows if r["id"] not in tutup]


@router.get("/color-library/customer-colors")
async def list_customer_colors(request: Request, customer_id: str = Query(""),
                               entity_id: Optional[str] = Query(None)) -> List[Dict[str, Any]]:
    """Tab "Warna Pelanggan": per pelanggan (yang terlihat di badan usaha aktif) — warna milik & warna produk eksklusif."""
    await require_permission(request, "color", "view")
    return await svc.list_customer_colors(await _visible_customers(request, entity_id), customer_id)


async def _visible_customers(request: Request, entity_id: Optional[str] = None) -> set:
    ctx = await entity_ctx(request)
    return {c["id"] async for c in db.customers.find(resolve_list_scope("customers", {}, ctx, entity_id), {"_id": 0, "id": 1})}


@router.get("/color-library/customer-colors/{customer_id}/card")
async def customer_color_card(customer_id: str, request: Request):
    """Kartu Warna Pelanggan (PDF): swatch, kode, versi supplier + kop badan usaha aktif."""
    actor = await require_permission(request, "color", "view")
    if customer_id not in await _visible_customers(request):
        raise HTTPException(status_code=404, detail="Pelanggan tidak ditemukan di badan usaha aktif")
    ctx = await entity_ctx(request)
    eid = ctx.active_entity_id if ctx.active_entity_id and ctx.active_entity_id != "all" else ""
    pdf, filename = await render_customer_color_card(customer_id, eid, actor)
    return Response(content=pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


class UseRequestIn(BaseModel):
    target_customer_id: str = ""
    reason: str = ""
    context: str = ""


class DecisionIn(BaseModel):
    note: str = ""


@router.get("/color-library/use-requests")
async def list_use_requests(request: Request, status: str = Query("")) -> List[Dict[str, Any]]:
    """Kunci Warna Eksklusif — permintaan izin pakai warna milik pelanggan (badan usaha aktif)."""
    await require_permission(request, "color", "view")
    return await lock.list_requests(status, await _visible_customers(request))


@router.post("/color-library/{color_id}/use-requests")
async def create_use_request(color_id: str, payload: UseRequestIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "color", "view")
    ctx = await entity_ctx(request)
    try:
        row = await lock.create_request(color_id, payload.model_dump(), actor, ctx.active_entity_id or "")
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except lock.ColorLockError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(actor.get("name", ""), "color_use_requested", "color", color_id,
                {"request_id": row["id"], "target_customer_id": row["target_customer_id"]})
    return row


async def _decide(req_id: str, request: Request, action: str, note: str) -> Dict[str, Any]:
    actor = await require_permission(request, "color", "approve")
    ents = list((await entity_ctx(request)).allowed_entity_ids or [])
    try:
        row = await (lock.revoke(req_id, note, actor, ents) if action == "revoke"
                     else lock.decide(req_id, action == "approve", note, actor, ents))
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except lock.ColorLockError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(actor.get("name", ""), f"color_use_{row['status']}", "color", row["color_id"], {"request_id": req_id, "note": note})
    return row


@router.post("/color-library/use-requests/{req_id}/approve")
async def approve_use_request(req_id: str, payload: DecisionIn, request: Request) -> Dict[str, Any]:
    return await _decide(req_id, request, "approve", payload.note)


@router.post("/color-library/use-requests/{req_id}/reject")
async def reject_use_request(req_id: str, payload: DecisionIn, request: Request) -> Dict[str, Any]:
    return await _decide(req_id, request, "reject", payload.note)


@router.post("/color-library/use-requests/{req_id}/revoke")
async def revoke_use_request(req_id: str, payload: DecisionIn, request: Request) -> Dict[str, Any]:
    return await _decide(req_id, request, "revoke", payload.note)


@router.get("/color-library/nearest")
async def nearest_color(request: Request, hex: str = Query(...), limit: int = Query(8),
                        customer_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    await require_permission(request, "color", "view")
    try:
        return await svc.nearest(hex, limit, () if customer_id is None else await lock.terkunci_untuk(customer_id))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/color-library/supplier-variants")
async def list_supplier_color_variants(request: Request) -> List[Dict[str, Any]]:
    """Tab 'Warna Supplier': semua versi warna supplier (rata) + warna internal & jumlah produk terkait."""
    await require_permission(request, "color", "view")
    return await svc.list_supplier_variants()


class CocokIn(BaseModel):
    nama: str
    artikel: str = ""       # id induk barang; wajib bila namanya hanya nomor
    color_id: str = ""      # kosong = lepaskan padanannya


@router.get("/color-library/pencocokan")
async def daftar_pencocokan(request: Request, tampil: str = Query("belum", description="belum | cocok")) -> Dict[str, Any]:
    """G5-B (S16) — tab "Cocokkan Warna": nama warna di barang yang belum punya padanan di pustaka, beserta sarannya.
    G5-D — dengan `page`: satu halaman (cari lewat `q`); tanpa `page` semua baris seperti dulu."""
    actor = await require_permission(request, "color", "view")
    from pagination import envelope, get_page_params
    from services import warna_varian
    from services.field_visibility import hidden_for_user
    page, page_size, q, _ = get_page_params(request)
    isi = await warna_varian.pencocokan(tampil, q, await hidden_for_user(actor))
    if "page" not in request.query_params:
        return isi
    rows = isi["items"]
    return {**isi, **envelope(rows[(page - 1) * page_size:page * page_size], len(rows), page, page_size)}


@router.post("/color-library/pencocokan")
async def cocokkan_warna(payload: CocokIn, request: Request) -> Dict[str, Any]:
    """Terima atau ubah padanan satu nama warna. Yang dicatat hanya padanan di pustaka; barangnya tidak diubah."""
    actor = await require_permission(request, "color", "update")
    from services import warna_varian
    try:
        c = await warna_varian.cocokkan(payload.nama, payload.color_id.strip(), payload.artikel.strip())
    except LookupError as e:
        raise HTTPException(status_code=404, detail=str(e)) from None
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from None
    await audit(actor.get("name", ""), "color_name_matched" if c else "color_name_unmatched", "color", (c or {}).get("id") or "",
                {"nama_barang": payload.nama.strip(), "artikel": payload.artikel.strip(), "kode_warna": (c or {}).get("code") or ""})
    return {"nama": payload.nama.strip(), "warna": {"id": c["id"], "kode": c.get("code") or "", "nama": c.get("name") or "",
                                                    "hex": c.get("hex") or ""} if c else None}


@router.get("/color-library/{color_id}/links")
async def color_links(color_id: str, request: Request) -> Dict[str, Any]:
    """Keterkaitan satu warna: warna internal ↔ versi supplier ↔ master produk (via spesifikasi) ↔ sample R&D."""
    await require_permission(request, "color", "view")
    try:
        return await svc.color_links(color_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.post("/color-library")
async def create_color(payload: ColorCreate, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "color", "create")
    try:
        color = await svc.create_color(payload.model_dump(), actor.get("name", ""))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(actor.get("name", ""), "color_created", "color", color["id"],
                {"code": color["code"], "name": color["name"]})
    return color


@router.patch("/color-library/{color_id}")
async def patch_color(color_id: str, payload: ColorPatch, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "color", "update")
    patch = payload.model_dump(exclude_none=True)
    if "exclusive_customer_id" in patch and not await has_permission(actor, "color", "approve"):
        # KN-E47 — kepemilikan warna eksklusif hanya diubah pemegang `color.approve` (PR-T2; dulu nama peran
        # admin/manajer — md dulu bisa mengosongkannya).
        from db import db as _db
        cur = await _db.color_library.find_one({"id": color_id}, {"_id": 0, "exclusive_customer_id": 1}) or {}
        if (cur.get("exclusive_customer_id") or "") != (patch.get("exclusive_customer_id") or ""):
            raise HTTPException(status_code=403, detail=(
                "Anda belum punya akses untuk mengubah pelanggan eksklusif warna. Minta Admin menambahkan akses "
                "'Produk, Kategori & Satuan'."))
    try:
        color = await svc.update_color(color_id, patch)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if color is None:
        raise HTTPException(status_code=404, detail="Warna tidak ditemukan")
    await audit(actor.get("name", ""), "color_updated", "color", color_id,
                {k: v for k, v in payload.model_dump(exclude_none=True).items() if k in ("status", "exclusive_customer_id")})
    return color


@router.delete("/color-library/{color_id}")
async def delete_color(color_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "color", "delete")
    from services.master_usage_service import assert_lifecycle_role
    await assert_lifecycle_role(actor, "menonaktifkan warna")
    try:
        res = await svc.delete_color(color_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    await audit(actor.get("name", ""), "color_deleted", "color", color_id, res)
    return res
