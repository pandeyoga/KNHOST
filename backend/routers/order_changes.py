"""G6-B — satu pintu "Permintaan perubahan" pesanan (keputusan pemilik 6; `services/permintaan_perubahan_service.py`).

  GET  /api/sales-orders/{id}/change-context   apa yang boleh diubah sekarang + sebabnya bila tidak
  POST /api/sales-orders/{id}/change-preview   sebelum → sesudah, selisih, dampak stok/faktur/bayar, penyetuju (tidak menulis)
  POST /api/sales-orders/{id}/changes          ajukan: langsung berlaku atau menunggu persetujuan
  GET  /api/sales-orders/{id}/versi            VP-3 — versi warna pesanan ini: yang menunggu, yang tertahan, persetujuan toko
  POST /api/sales-orders/{id}/versi-approval   toko setuju versi lain untuk sisanya (`services/versi_warna.py`)
  POST /api/sales-orders/{id}/versi-approval/{approval_id}/cabut   toko batal setuju

Yang boleh mengajukan: pemegang `finance_amendment.propose` ATAU `order.override`, atas pesanan yang boleh ia ubah
(`owner_scope`). Bukti dan putusan: `routers/amendments.py`.
"""
from typing import Any, Dict, Tuple

from fastapi import APIRouter, HTTPException, Request

from dependencies import audit, require_any_permission, require_permission
from schemas import VersiCabutIn, VersiTawarIn
from schemas_perubahan import PermintaanPerubahanIn
from services import amendment_service as amd_svc
from services import owner_scope
from services import permintaan_perubahan_service as pps
from services import versi_warna
from services.so_override_service import OverrideError

router = APIRouter(prefix="/api")
IZIN_MENGAJUKAN = [("finance_amendment", "propose"), ("order", "override")]


async def _pesanan(order_id: str, request: Request) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    actor = await require_any_permission(request, IZIN_MENGAJUKAN)
    return actor, await owner_scope.ambil_dokumen(request, "sales_orders", order_id, aktor=actor, ubah=True,
                                                  tidak_ada="Pesanan tidak ditemukan.")


async def jalankan(fungsi, *args) -> Dict[str, Any]:
    """Kesalahan isian = 400 berkalimat (penolakan lain sudah membawa kodenya sendiri)."""
    try:
        return await fungsi(*args)
    except (OverrideError, amd_svc.AmendmentError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


#: penolakan yang tetap berkode untuk pemakai lama: pesanannya baru saja diubah atau sedang dikerjakan orang lain
async def catat(actor: Dict[str, Any], order: Dict[str, Any], amd: Dict[str, Any]) -> None:
    """Jejak audit satu permintaan."""
    await audit(actor.get("name", ""), "order_change_requested", "sales_order", order["id"],
                {"number": amd.get("number"), "status": amd.get("status"), "changes": amd.get("changes"),
                 "impact": amd.get("impact")}, reason=amd.get("note", ""), scope_entity_id=order.get("entity_id") or "")
    longgar = next((c for c in amd.get("changes") or [] if c.get("loosened")), None)
    if longgar and amd.get("status") == "auto_applied":
        await audit(actor.get("name", ""), "so_term_loosened", "sales_order", order["id"],
                    {"from": longgar.get("from"), "to": longgar.get("to"), "amendment": amd.get("number")},
                    reason=amd.get("note", ""), scope_entity_id=order.get("entity_id") or "")


@router.get("/sales-orders/{order_id}/change-context")
async def change_context(order_id: str, request: Request) -> Dict[str, Any]:
    actor, order = await _pesanan(order_id, request)
    return await pps.konteks(order, actor)


@router.post("/sales-orders/{order_id}/change-preview")
async def change_preview(order_id: str, payload: PermintaanPerubahanIn, request: Request) -> Dict[str, Any]:
    actor, order = await _pesanan(order_id, request)
    return await jalankan(pps.pratinjau, order, payload.model_dump(), actor)


@router.post("/sales-orders/{order_id}/changes")
async def request_change(order_id: str, payload: PermintaanPerubahanIn, request: Request) -> Dict[str, Any]:
    actor, order = await _pesanan(order_id, request)
    amd = await jalankan(pps.ajukan, order, payload.model_dump(), actor)
    await catat(actor, order, amd)
    return await pps.untuk_layar(amd, actor)


@router.get("/sales-orders/{order_id}/versi")
async def versi_pesanan(order_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "order", "view")
    return await versi_warna.keadaan(await owner_scope.ambil_dokumen(request, "sales_orders", order_id, aktor=actor, tidak_ada="Pesanan tidak ditemukan."))


@router.post("/sales-orders/{order_id}/versi-approval")
async def setujui_versi(order_id: str, payload: VersiTawarIn, request: Request) -> Dict[str, Any]:
    """Yang memutuskan toko; pengguna yang masuk MENCATATNYA (nama orang toko wajib)."""
    actor, order = await _pesanan(order_id, request)
    return await versi_warna.tawarkan(order, payload.product_id, payload.to_product_id, {"approved_by": payload.approved_by, "note": payload.note}, actor)


@router.post("/sales-orders/{order_id}/versi-approval/{approval_id}/cabut")
async def cabut_versi(order_id: str, approval_id: str, payload: VersiCabutIn, request: Request) -> Dict[str, Any]:
    actor, order = await _pesanan(order_id, request)
    return await versi_warna.cabut(order["id"], approval_id, payload.model_dump(), actor)
