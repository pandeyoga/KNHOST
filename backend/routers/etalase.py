"""G5-B (S5) — pengelola bagian sorotan etalase: `/api/etalase*`.

Pintu = izin `etalase.view/update` (bawaan MD dan Manajer); isi = SATU PT penugasan akun (PT aktif bila tidak disebut).
Yang membaca hasilnya di kasir: `GET /api/pos/sections` (izin `order.view`).
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from db import db
from dependencies import audit, require_permission
from entity_scope import assert_entity_access, entity_ctx, resolve_requested_entity
from services import etalase_service as svc
from services.catalog_access import product_for

router = APIRouter(prefix="/api/etalase")


class IsiBarang(BaseModel):
    product_id: str = Field(..., max_length=80)
    catatan: str = Field("", max_length=svc.MAKS_CATATAN)
    sampai: str = Field("", max_length=10)


class BagianIn(BaseModel):
    nama: str = Field("", max_length=200)
    aktif: bool = True
    mulai: str = Field("", max_length=10)
    selesai: str = Field("", max_length=10)
    barang: List[IsiBarang] = Field(default_factory=list, max_length=500)
    entity_id: Optional[str] = None


class BagianUbah(BaseModel):
    nama: Optional[str] = Field(None, max_length=200)
    aktif: Optional[bool] = None
    mulai: Optional[str] = Field(None, max_length=10)
    selesai: Optional[str] = Field(None, max_length=10)
    barang: Optional[List[IsiBarang]] = Field(None, max_length=500)


class UrutanIn(BaseModel):
    ids: List[str] = Field(..., max_length=500)
    entity_id: Optional[str] = None


class BarangBagianIn(BaseModel):
    bagian: List[str] = Field(..., max_length=500)
    entity_id: Optional[str] = None


async def _pt(request: Request, diminta: Optional[str] = None) -> str:
    ctx = await entity_ctx(request)
    if diminta == "all" or (not diminta and getattr(ctx, "view_all", False)):
        raise HTTPException(status_code=400, detail="Sorotan etalase disusun per PT. Pilih satu PT dulu di bagian atas layar.")
    return resolve_requested_entity(ctx, diminta)


async def _satu(request: Request, bagian_id: str) -> Dict[str, Any]:
    """Bagian milik PT penugasan akun; PT lain dijawab 404."""
    ctx = await entity_ctx(request)
    d = await db.etalase_bagian.find_one({"id": bagian_id}, {"_id": 0, "entity_id": 1})
    # Sorotan & Terlaris yang belum pernah diubah belum punya dokumen: PT-nya = PT aktif.
    b = await svc.ambil((d or {}).get("entity_id") or ctx.active_entity_id, bagian_id)
    if not b:
        raise HTTPException(status_code=404, detail="Bagian etalase tidak ditemukan.")
    assert_entity_access(b, "etalase_bagian", ctx)
    return b


async def _catat(actor: Dict[str, Any], aksi: str, b: Dict[str, Any], sebelum: Optional[Dict[str, Any]] = None) -> None:
    def ringkas(x: Dict[str, Any]) -> Dict[str, Any]:
        return {**{k: x.get(k) for k in ("nama", "aktif", "mulai", "selesai")}, "barang": [i["product_id"] for i in x.get("barang") or []]}
    await audit(actor.get("name", ""), aksi, "etalase_bagian", b["id"], ringkas(b), scope_entity_id=b["entity_id"],
                before=ringkas(sebelum) if sebelum else None)


@router.get("/bagian")
async def daftar(request: Request, entity_id: Optional[str] = None) -> Dict[str, Any]:
    await require_permission(request, "etalase", "view")
    ent = await _pt(request, entity_id)
    from services.config_resolver import value_of
    return {"entity_id": ent, "bagian": await svc.untuk_kelola(ent), "maks_barang": svc.MAKS_BARANG,
            "bagian_nyala": bool(await value_of(svc.KUNCI_BAGIAN, {"entity_id": ent}))}


@router.post("/bagian")
async def buat(payload: BagianIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "etalase", "update")
    isi = payload.model_dump(exclude={"entity_id"})
    try:
        b = await svc.buat(await _pt(request, payload.entity_id), isi, actor)
    except svc.EtalaseError as e:
        raise HTTPException(status_code=400, detail=str(e)) from None
    await _catat(actor, "etalase_bagian_dibuat", b)
    return b


@router.put("/bagian/{bagian_id}")
async def ubah(bagian_id: str, payload: BagianUbah, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "etalase", "update")
    b = await _satu(request, bagian_id)
    try:
        baru = await svc.ubah(b, payload.model_dump(exclude_none=True), actor)
    except svc.EtalaseError as e:
        raise HTTPException(status_code=400, detail=str(e)) from None
    await _catat(actor, "etalase_bagian_diubah", baru, b)
    return baru


@router.delete("/bagian/{bagian_id}")
async def hapus(bagian_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "etalase", "update")
    b = await _satu(request, bagian_id)
    try:
        await svc.hapus(b)
    except svc.EtalaseError as e:
        raise HTTPException(status_code=400, detail=str(e)) from None
    await _catat(actor, "etalase_bagian_dihapus", b, b)
    return {"ok": True}


@router.put("/urutan")
async def urutan(payload: UrutanIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "etalase", "update")
    ent = await _pt(request, payload.entity_id)
    await svc.susun_urutan(ent, payload.ids, actor)
    rows = await svc.semua(ent)
    await audit(actor.get("name", ""), "etalase_urutan_diubah", "etalase_bagian", ent, {"urutan": [b["nama"] for b in rows]},
                scope_entity_id=ent)
    return {"ids": [b["id"] for b in rows]}


@router.get("/barang/{product_id}")
async def bagian_barang(product_id: str, request: Request) -> Dict[str, Any]:
    """Bagian mana saja yang memuat barang ini (dipakai layar ubah barang)."""
    actor = await require_permission(request, "etalase", "view")
    await product_for(actor, product_id)
    return {"bagian": await svc.bagian_barang(await _pt(request), product_id)}


@router.put("/barang/{product_id}")
async def atur_barang(product_id: str, payload: BarangBagianIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "etalase", "update")
    await product_for(actor, product_id)
    ent = await _pt(request, payload.entity_id)
    try:
        berubah = await svc.atur_barang(ent, product_id, payload.bagian, actor)
    except svc.EtalaseError as e:
        raise HTTPException(status_code=400, detail=str(e)) from None
    if berubah:
        await audit(actor.get("name", ""), "etalase_barang_diatur", "product", product_id, {"bagian_berubah": berubah}, scope_entity_id=ent)
    return {"bagian": await svc.bagian_barang(ent, product_id)}
