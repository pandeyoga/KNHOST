"""G6-C — pintu form retur ringkas (komputer & HP). Logika di `services/return_ringkas_service.py`.

    GET  /api/sales-returns-form/pesanan/{order_id}  sales_return.create + pemilik pesanan → semua isi form
    GET  /api/sales-returns-form/roll?code=          sales_return.create → pesanan milik pelaku berisi roll itu
    POST /api/sales-returns-form                     sales_return.create + pemilik pesanan → satu retur, langsung diajukan
                                                     (isi JSON termasuk foto, supaya bisa menunggu di antrean HP; kiriman
                                                     ulang ber-kunci sama dijawab `idempotency.py`, awalan `/api/sales-returns`)
"""
from typing import Any, Dict, List

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from dependencies import audit, require_permission
from entity_scope import entity_ctx
from services import owner_scope
from services import return_ringkas_service as ringkas

router = APIRouter(prefix="/api")


class BarangIn(BaseModel):
    roll_id: str = Field("", max_length=80)
    product_id: str = Field("", max_length=80)    # barang lama tanpa nomor roll: hanya jumlahnya (`roll_id` kosong)
    quantity: float
    unit: str = Field("", max_length=20)          # tampilan saja (antrean HP); satuan dibaca dari kiriman
    reason: str = Field("", max_length=60)        # kode master Alasan Keluhan Retur
    scan_method: str = Field("pilih", max_length=10)
    label_missing: bool = False


class FotoIn(BaseModel):
    name: str = Field("", max_length=200)
    type: str = Field("", max_length=60)
    data: str = Field(..., max_length=14_000_000)  # base64; batas berkas 10 MB diperiksa layanan


class RencanaIn(BaseModel):
    cara: str = Field("", max_length=20)
    address_id: str = Field("", max_length=80)
    date: str = Field("", max_length=10)


class ReturIn(BaseModel):
    order_id: str = Field(..., min_length=1, max_length=80)
    items: List[BarangIn] = Field(default_factory=list, max_length=200)
    wish: str = Field("", max_length=20)
    return_plan: RencanaIn = Field(default_factory=RencanaIn)
    photos: List[FotoIn] = Field(default_factory=list, max_length=20)
    notes: str = Field("", max_length=1000)


@router.get("/sales-returns-form/pesanan/{order_id}")
async def isi_form_retur(order_id: str, request: Request) -> Dict[str, Any]:
    await require_permission(request, "sales_return", "create")
    order = await owner_scope.ambil_dokumen(request, "sales_orders", order_id, tidak_ada="Pesanan tidak ditemukan.")
    return await ringkas.isi_form(order, await entity_ctx(request))


@router.get("/sales-returns-form/roll")
async def cari_roll_retur(request: Request, code: str = Query(..., min_length=1, max_length=120)) -> Dict[str, Any]:
    await require_permission(request, "sales_return", "create")
    return await ringkas.cari_roll(code, await entity_ctx(request))


@router.post("/sales-returns-form")
async def ajukan_retur(payload: ReturIn, request: Request) -> Dict[str, Any]:
    user = await require_permission(request, "sales_return", "create")
    order = await owner_scope.ambil_dokumen(request, "sales_orders", payload.order_id,
                                            tidak_ada="Pesanan tidak ditemukan.")
    try:
        doc = await ringkas.ajukan(payload.model_dump(), order, user)
    except ValueError as e:   # batas klaim per roll / kunci pesanan (kalimat layanan apa adanya)
        raise HTTPException(status_code=400, detail=str(e))
    await audit(user.get("name", ""), "sales_return_created", "sales_return", doc["id"],
                {"number": doc["number"], "order_id": payload.order_id, "type": doc["return_type"], "submitted": True})
    return doc
