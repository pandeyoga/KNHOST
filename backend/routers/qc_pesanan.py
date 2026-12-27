"""GQ-1 — permintaan QC satu pesanan dari sisi sales.

  GET /api/sales-orders/{id}/qc-request   hasil per roll, SPK yang berjalan, dan sampai mana permintaannya masih bisa diubah
  PUT /api/sales-orders/{id}/qc-request   minta QC, ubah besarnya, atau batalkan dengan alasan (sampai barangnya berangkat)

Aturannya di `services/qc_pesanan.py`; hasil petugas masuk lewat `POST /api/inspections/{id}/finish`.
"""
from typing import Any, Dict

from fastapi import APIRouter, Request
from pydantic import BaseModel, Field

from dependencies import audit, has_permission, require_permission
from services import owner_scope, qc_pesanan

router = APIRouter(prefix="/api")
TIDAK_ADA = "Pesanan tidak ditemukan."


class PermintaanQcIn(BaseModel):
    mode: str = Field(max_length=20)
    sample_pct: float = Field(10, ge=0, le=100)
    reason: str = Field("", max_length=300)


async def _isi(order: Dict[str, Any], actor: Dict[str, Any]) -> Dict[str, Any]:
    sebab = qc_pesanan.tak_bisa_diubah(order)
    qr = order.get("qc_request") or {"mode": "none", "status": "not_required"}
    return {"order_id": order["id"], "order_number": order.get("number", ""), "qc_request": qr, "keadaan": await qc_pesanan.untuk_layar(order),
            "boleh_diubah": not sebab and await has_permission(actor, "order", "update"), "sebab": sebab}


@router.get("/sales-orders/{order_id}/qc-request")
async def lihat_permintaan_qc(order_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "order", "view")
    order = await owner_scope.ambil_dokumen(request, "sales_orders", order_id, aktor=actor, tidak_ada=TIDAK_ADA)
    return await _isi(order, actor)


@router.put("/sales-orders/{order_id}/qc-request")
async def ubah_permintaan_qc(order_id: str, payload: PermintaanQcIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "order", "update")
    order = await owner_scope.ambil_dokumen(request, "sales_orders", order_id, aktor=actor, ubah=True, tidak_ada=TIDAK_ADA)
    semula = order.get("qc_request") or {}
    hasil = await qc_pesanan.ubah(order_id, payload.mode.strip().lower(), payload.sample_pct, payload.reason, actor)
    kini = hasil.get("qc_request") or {}
    if (semula.get("mode"), semula.get("sample_pct")) != (kini.get("mode"), kini.get("sample_pct")):
        await audit(actor.get("name", ""), "qc_request_changed", "sales_order", order_id,
                    {"number": hasil.get("number"), "semula": {k: semula.get(k) for k in ("mode", "sample_pct")}, "menjadi": {k: kini.get(k) for k in ("mode", "sample_pct")}},
                    reason=payload.reason, scope_entity_id=hasil.get("entity_id") or "")
    return await _isi(hasil, actor)
