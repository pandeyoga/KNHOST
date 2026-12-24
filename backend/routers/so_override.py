"""2026-10 — pintu LAMA ubah pesanan (izin `order.override`). G6-B: layarnya sudah satu pintu "Permintaan perubahan"
(`routers/order_changes.py`); rute ini tetap untuk pemakai lama dan meneruskan ke layanan yang sama, jadi perubahan yang
mengubah nilai juga menunggu persetujuan di sini."""
from typing import Any, Dict

from fastapi import APIRouter, HTTPException, Request

from db import db
from core_utils import safe_doc, strip_cost_fields
from dependencies import has_permission, require_permission
from routers.order_changes import catat, jalankan
from schemas import SoOverrideIn
from services import owner_scope
from services import permintaan_perubahan_service as pps
from services import payment_code_service as _pcs
from services import pesanan_ganti_kota
from services import so_override_service as svc
from services.customer_identity import alamat_aktif
from services.wilayah_service import LOCATION_KEYS

router = APIRouter(prefix="/api")
KALAH_CEPAT = ("pesanan_berubah", "STATE_CHANGED", "SAGA_IN_PROGRESS")


async def _order(order_id: str, request: Request) -> Dict[str, Any]:
    return safe_doc(await owner_scope.ambil_dokumen(request, "sales_orders", order_id, ubah=True,
                                                    tidak_ada="Order tidak ditemukan"))


@router.get("/sales-orders/{order_id}/override-context")
async def override_context(order_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "order", "override")
    order = await _order(order_id, request)
    cust = await db.customers.find_one({"id": order.get("customer_id")}, {
        "_id": 0, "id": 1, "name": 1, "pic_name": 1, "phone": 1, "addresses": 1, **{k: 1 for k in LOCATION_KEYS}}) or {}
    return {"locked_reason": await svc.lock_reason(order), "addresses": alamat_aktif(cust),
            "customer": cust,   # G2-A — tambah alamat di tempat: penerima & kota bawaan dari pelanggan
            # G2-A T3 (M4) — harga, jumlah, dan termin terkunci selama instruksi bayar berlaku / laporan bayar menunggu
            "value_locked_reason": await _pcs.alasan_kunci_ubah(order),
            # PK-38 (FX-16) — layar mematikan pilihan termin yang lebih longgar bila pelaku tidak berizin.
            "can_loosen_term": await has_permission(actor, "order", "release_unpaid"),
            "current_term": await svc.current_term(order),
            # PM-T2 — pilihan cara bayar & rekening penerima PT pesanan untuk dua isian override (tanpa saldo).
            **await _pcs.receiving_options(order.get("entity_id") or "")}


@router.post("/sales-orders/{order_id}/override-preview")
async def override_preview(order_id: str, payload: SoOverrideIn, request: Request) -> Dict[str, Any]:
    """G1-D — baca saja: roll di kota lain yang akan dilepas bila isian ini disimpan (pesanan jadi ambil sendiri). Layar
    "Ubah pesanan" memakai `/change-preview`, yang memuat dampak yang sama."""
    await require_permission(request, "order", "override")
    order = await _order(order_id, request)
    isi = payload.model_dump()
    return {"city_impact": await pesanan_ganti_kota.pratinjau(order, isi["header"], isi["lines"])}


@router.post("/sales-orders/{order_id}/override")
async def override_order(order_id: str, payload: SoOverrideIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "order", "override")
    order = await _order(order_id, request)
    if len(payload.note.strip()) < 5:
        raise HTTPException(status_code=400, detail="Catatan wajib diisi (min. 5 huruf) sebagai jejak perubahan.")
    try:
        amd = await jalankan(pps.ajukan, order, payload.model_dump(), actor)
    except HTTPException as exc:   # pemakai lama membaca `detail` sebagai kalimat; kalah cepat tetap 409 berkode (G1-D)
        if isinstance(exc.detail, dict) and exc.detail.get("code") not in KALAH_CEPAT:
            raise HTTPException(status_code=400, detail=exc.detail.get("message", "")) from exc
        raise
    await catat(actor, order, amd)
    amd = await pps.untuk_layar(amd, actor)
    menunggu = amd if amd["status"] == "pending_approval" else None
    baru = safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0}))
    return {"order": strip_cost_fields(baru, actor.get("role")), "amendment": amd, "changes": amd["changes"],
            "city_impact": amd.get("city_result") or [],
            "price_amendment": menunggu if amd.get("approval_permission") else None}
