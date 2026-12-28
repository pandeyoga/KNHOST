"""GUDANG-1 (T-36, U08) — harga pokok roll yang belum berharga, diisi Keuangan per PT: `/api/finance/harga-pokok`.

Melihat = `costing.view`; mengisi dan membatalkan = `costing.set` (bawaan Finance dan Admin). Pintunya `services/harga_pokok_roll.py`.
Semuanya bekerja di SATU PT yang sedang dibuka; "Semua PT" hanya melihat jumlahnya (`/ringkas`).
"""
from typing import Any, Dict, List

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from dependencies import audit, require_permission
from entity_scope import assert_write_entity, entity_ctx, resolve_scope_ids
from pagination import get_page_params
from services import harga_pokok_roll as hpr
from services.owner_scope import ambil_dokumen

router = APIRouter(prefix="/api/finance", tags=["harga-pokok"])


class KelompokIn(BaseModel):
    product_ids: List[str] = Field(max_length=500)
    satuan: str = Field("", max_length=40)
    mutu: str = Field("", max_length=10)
    nama: str = Field("", max_length=200)
    harga: Any = None


class IsiIn(BaseModel):
    kelompok: List[KelompokIn] = Field(max_length=200)
    dilihat_pada: str = Field("", max_length=40)


class BatalIn(BaseModel):
    alasan: str = Field("", max_length=300)


async def _satu_pt(request: Request) -> str:
    ctx = await entity_ctx(request)
    if ctx.view_all:
        raise HTTPException(status_code=409, detail="Pilih satu PT di kanan atas. Harga pokok diisi per PT.")
    return ctx.active_entity_id


@router.get("/harga-pokok/ringkas")
async def ringkas(request: Request) -> Dict[str, Any]:
    await require_permission(request, "costing", "view")
    return await hpr.ringkas(resolve_scope_ids(await entity_ctx(request)))


@router.get("/harga-pokok")
async def daftar(request: Request) -> Dict[str, Any]:
    """Kelompok artikel dan warna yang rollnya belum berharga, beserta harga usulan dan asalnya."""
    await require_permission(request, "costing", "view")
    page, size, q, _ = get_page_params(request, default_size=25)
    return await hpr.daftar(await _satu_pt(request), cari=q, page=page, page_size=size)


@router.get("/harga-pokok/roll")
async def rolls(request: Request, product_ids: str, satuan: str = "", mutu: str = "") -> Dict[str, Any]:
    await require_permission(request, "costing", "view")
    page, size, _, _ = get_page_params(request, default_size=50)
    return await hpr.rolls_kelompok(await _satu_pt(request), [p for p in product_ids.split(",") if p][:500], satuan, mutu, page=page, page_size=size)


@router.get("/harga-pokok/riwayat")
async def riwayat(request: Request) -> Dict[str, Any]:
    await require_permission(request, "costing", "view")
    page, size, _, _ = get_page_params(request, default_size=25)
    return await hpr.riwayat(await _satu_pt(request), page=page, page_size=size)


@router.post("/harga-pokok")
async def isi(payload: IsiIn, request: Request) -> Dict[str, Any]:
    """Isi harga pokok beberapa kelompok sekaligus. `Idempotency-Key` wajib: kiriman ulang yang sama tidak mengisi dua kali, dan yang
    putus di tengah diteruskan."""
    actor = await require_permission(request, "costing", "set")
    pt = assert_write_entity(await entity_ctx(request), "mengisi harga pokok")
    hasil = await hpr.isi(pt, [k.model_dump() for k in payload.kelompok], dilihat_pada=payload.dilihat_pada, actor=actor,
                          kunci=request.headers.get("Idempotency-Key") or "")
    for d in hasil["dokumen"]:
        await audit(actor["name"], "opening_cost_set", hpr.COLL, d["id"],
                    {"barang": d["nama"], "harga": d["harga"], "roll": d["jumlah_roll"], "nilai": d["nilai"], "dijurnal": d["dijurnal"]}, scope_entity_id=pt)
    return hasil


@router.post("/harga-pokok/{doc_id}/batal")
async def batal(doc_id: str, payload: BatalIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "costing", "set")
    pt = await _satu_pt(request)
    await ambil_dokumen(request, hpr.COLL, doc_id, aktor=actor, ubah=True, pt_aktif=True, tidak_ada="Isian harga pokok ini tidak ditemukan.")
    d = await hpr.batalkan(pt, doc_id, alasan=payload.alasan, actor=actor)
    await audit(actor["name"], "opening_cost_cancelled", hpr.COLL, doc_id,
                {"barang": d["nama"], "roll": (d["batal"] or {}).get("jumlah_roll"), "nilai": (d["batal"] or {}).get("nilai")},
                reason=payload.alasan.strip(), scope_entity_id=pt)
    return d
