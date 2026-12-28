"""F1b — Product Templates & Variants router (ADDITIVE/non-destruktif).

Katalog SHARED lintas-entitas (D1). Akses: permission module "product"
(create/update/delete = admin; view = semua). Kontrak respons OBJEK/ARRAY telanjang.
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Query

from dependencies import require_permission, audit, permission_matrix
from entity_scope import entity_ctx
from services import catalog_access, catatan_artikel, line_scope, product_exclusivity, simpan_usang
from db import db
from schemas import ProductTemplateCreate, ProductTemplatePatch, VariantGenerateIn, AssignProductsIn
from services import product_template_service as svc

router = APIRouter(prefix="/api")


@router.get("/product-templates")
async def list_templates(request: Request, search: str = Query(""), offset: int = Query(0, ge=0), limit: int = Query(500, ge=1, le=500), paginate: bool = False, ringkas: bool = False,
                         stage: str = "", fabric_type: str = "", line_code: str = "", color: str = "",
                         supplier_id: str = "", lifecycle: str = "", stok: bool = False):
    actor = await require_permission(request, "product", "view")
    matrix = await permission_matrix()
    manage = 'update' in matrix.get(actor.get('role'), {}).get('product', [])
    filters = {"stage": stage, "fabric_type": fabric_type, "line_code": line_code, "color": color,
               "supplier_id": supplier_id, "lifecycle": lifecycle}
    if ringkas:   # G5-D — pilihan "induk artikel" di formulir: SEMUA induk, kolom seperlunya
        return await svc.pilihan_induk(search=search, actor=actor, manage=manage, filters=filters)
    return await svc.list_templates(search=search, actor=actor, manage=manage, offset=offset, limit=limit, paginate=paginate, filters=filters, stok=stok)


@router.get("/product-templates/kode-pratinjau")
async def kode_pratinjau(request: Request, pt: str = "", kategori: str = "", asal: str = "",
                         supplier_id: str = "") -> Dict[str, Any]:
    """KODE — pratinjau kode artikel induk baru `{kode, lengkap, kurang[]}` TANPA mengonsumsi nomor urut (nomor bisa
    direbut penyimpan lain sebelum disimpan). Izin sama dengan membuat induk. Didaftarkan sebelum `/{template_id}`."""
    await require_permission(request, "product", "create")
    return await svc.pratinjau_kode(pt=pt.strip(), kategori=kategori, asal=asal, supplier_id=supplier_id.strip())


@router.get("/product-templates/{template_id}/summary")
async def template_summary(template_id: str, request: Request) -> Dict[str, Any]:
    """Induk = katalog & agregasi: varian + stok tersedia/dipesan + roll (bertag) per varian."""
    actor = await require_permission(request, "product", "view")
    from services import product_variant_service as pvs
    matrix = await permission_matrix()
    manage = 'update' in matrix.get(actor.get('role'), {}).get('product', [])
    out = await pvs.family_summary(template_id, actor, await entity_ctx(request), manage=manage)
    if not out:
        raise HTTPException(status_code=404, detail="Template tidak ditemukan")
    from core_utils import strip_cost_fields   # M28 — HPP hanya untuk pemegang izin HPP & margin
    return strip_cost_fields(out, actor.get("role"))


@router.post("/product-templates/resolve-orphans")
async def resolve_orphans(request: Request, dry_run: bool = True) -> Dict[str, Any]:
    """Migrasi idempoten: setiap produk (varian) mendapat induk hidup (tak ada `template_id` yatim)."""
    actor = await require_permission(request, "product", "delete")
    from services import product_variant_service as pvs
    res = await pvs.resolve_orphans(actor.get("name", "System"), dry_run=dry_run)
    await audit(actor.get("name", ""), "product_variants_reparented", "product_template", "all", res)
    return res


@router.get("/product-templates/{template_id}")
async def get_template(template_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "product", "view")
    matrix = await permission_matrix()
    tpl = await svc.get_template(template_id, actor=actor, manage='update' in matrix.get(actor.get('role'), {}).get('product', []))
    if not tpl:
        raise HTTPException(status_code=404, detail="Template tidak ditemukan")
    # FASE SL — alias supplier (kode & nama versi pabrik) per varian untuk katalog MD.
    from services.supplier_item_service import attach_supplier_codes
    await attach_supplier_codes(tpl.get("variants") or [])
    from services import varian_pemasok_service as vps
    if vps.pemasok_di_varian(tpl):   # VP-1 — layar menawarkan pemasok lain hanya bila server akan menerimanya
        tpl["pemasok_lain_boleh"] = vps.kode_pendek(tpl) and await vps.dibuka(str(tpl.get("pt_pendaftar") or ""))
    return tpl


@router.post("/product-templates")
async def create_template(payload: ProductTemplateCreate, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "product", "create")
    data = payload.model_dump()
    ctx = await entity_ctx(request)
    # KODE — PT pendaftar artikel harus PT yang boleh dioperasikan akun ini (bukan sembarang PT).
    pt = str(data.get("pt_pendaftar") or "").strip()
    if pt and pt not in ctx.allowed_entity_ids:
        raise HTTPException(status_code=403, detail={"code": "PT_PENDAFTAR_DI_LUAR_PENUGASAN", "message": (
            f"PT pendaftar “{pt}” di luar PT yang ditugaskan ke akun Anda. Pilih PT tempat Anda bekerja.")})
    await line_scope.normalize_product(data, entity_id=ctx.active_entity_id)
    line_scope.assert_can_order(actor, data)
    await product_exclusivity.normalize(db, data)
    try:
        tpl = await svc.create_template(data, actor.get("name", ""))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(actor.get("name", ""), "product_template_created", "product_template", tpl["id"],
                {"name": tpl["name"], "axes": len(tpl.get("axes", [])), "sku_prefix": tpl.get("sku_prefix", ""),
                 "pt_pendaftar": tpl.get("pt_pendaftar", ""), "supplier_id": tpl.get("supplier_id", "")})
    return tpl


@router.patch("/product-templates/{template_id}")
async def patch_template(template_id: str, payload: ProductTemplatePatch, request: Request,
                         dilihat: Optional[Dict[str, Any]] = Depends(simpan_usang.penanda)) -> Dict[str, Any]:
    actor = await require_permission(request, "product", "update")
    existing = await catalog_access.template_for(actor, template_id, manage=True)
    data = payload.model_dump(exclude_none=True)
    await line_scope.normalize_product(data, existing, (await entity_ctx(request)).active_entity_id)
    await product_exclusivity.normalize(db, data)
    try:
        tpl = await svc.update_template(template_id, data, dilihat)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    if tpl is None:
        raise HTTPException(status_code=404, detail="Template tidak ditemukan")
    tpl = catatan_artikel.untuk_layar(tpl, manage=True)
    berubah = [k for k in (*data, "perkiraan") if not simpan_usang.sama(existing.get(k), tpl.get(k))]
    await audit(actor.get("name", ""), "product_template_updated", "product_template", template_id,
                {k: tpl.get(k) for k in berubah}, before={k: existing.get(k) for k in berubah})
    return tpl


@router.delete("/product-templates/{template_id}")
async def delete_template(template_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "product", "delete")
    from services.master_usage_service import assert_lifecycle_role
    await assert_lifecycle_role(actor, "mengarsipkan induk produk")
    await catalog_access.template_for(actor, template_id, manage=True)
    try:
        res = await svc.delete_template(template_id)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    await audit(actor.get("name", ""), "product_template_deleted", "product_template", template_id, res)
    return res


@router.post("/product-templates/{template_id}/generate-variants")
async def generate_variants(template_id: str, payload: VariantGenerateIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "product", "create")
    try:
        res = await svc.generate_variants(template_id, payload.model_dump(), actor=actor, entity_id=(await entity_ctx(request)).active_entity_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(actor.get("name", ""), "variants_generated", "product_template", template_id,
                {"created": res["created"], "skipped": res["skipped"]})
    return res


@router.post("/product-templates/{template_id}/assign")
async def assign_products(template_id: str, payload: AssignProductsIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "product", "update")
    try:
        res = await svc.assign_products(template_id, payload.product_ids)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    await audit(actor.get("name", ""), "variants_assigned", "product_template", template_id, res)
    return res


@router.post("/product-templates/detach")
async def detach_products(payload: AssignProductsIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "product", "update")
    res = await svc.detach_products(payload.product_ids)
    await audit(actor.get("name", ""), "variants_detached", "product", "batch", res)
    return res
