"""BMM-IMPOR (pemilik 23 Des 2026) — impor Excel Barang Masuk Manual format opname. Logika di
`services/bmm_import_service.py`; kontrak `.superpowers/sdd/2026-12-22-kode-produk-baru/bmm-impor-kontrak.md`.

    GET  /api/inventory/manual-receipts/import/template   `inventory.manual_in` — berkas templat .xlsx
    POST /api/inventory/manual-receipts/import/preview    `inventory.manual_in` — multipart `file` + `warehouse_id`; tidak
                                                          menulis apa pun selain token pratinjau (30 menit)
    POST /api/inventory/manual-receipts/import/confirm    `inventory.manual_in` (+ `supplier.create` bila ada pemasok
                                                          baru, `product.create` bila ada induk/varian baru) —
                                                          {token, kode_pemasok} → DRAF BMM per (PT, pemasok, gudang)

Mode adaptasi PT, penugasan PT, dan lokasi kerja gudang diperiksa per baris (pratinjau) dan diulang saat konfirmasi.
"""
from typing import Any, Dict

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from dependencies import require_permission
from services import bmm_import_service as svc

router = APIRouter(prefix="/api")
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class KonfirmasiIn(BaseModel):
    token: str = Field(..., min_length=1, max_length=80)
    kode_pemasok: Dict[str, str] = Field(default_factory=dict)


@router.get("/inventory/manual-receipts/import/template")
async def unduh_templat_impor(request: Request) -> Response:
    await require_permission(request, "inventory", "manual_in")
    return Response(content=svc.templat_xlsx(), media_type=XLSX,
                    headers={"Content-Disposition": 'attachment; filename="templat-impor-barang-masuk-manual.xlsx"'})


@router.post("/inventory/manual-receipts/import/preview")
async def pratinjau_impor(request: Request, file: UploadFile = File(...), warehouse_id: str = Form("")) -> Dict[str, Any]:
    user = await require_permission(request, "inventory", "manual_in")
    isi = await file.read(svc.MAKS_BERKAS + 1)
    return await svc.pratinjau(isi, file.filename or "", warehouse_id, user)


@router.post("/inventory/manual-receipts/import/confirm")
async def konfirmasi_impor(payload: KonfirmasiIn, request: Request) -> Dict[str, Any]:
    user = await require_permission(request, "inventory", "manual_in")
    return await svc.konfirmasi(payload.token, payload.kode_pemasok, user)
