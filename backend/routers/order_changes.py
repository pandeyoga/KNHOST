"""G6-B — satu pintu "Permintaan perubahan" pesanan (keputusan pemilik 6; `services/permintaan_perubahan_service.py`).

  GET  /api/sales-orders/{id}/change-context   apa yang boleh diubah sekarang + sebabnya bila tidak
  POST /api/sales-orders/{id}/change-preview   sebelum → sesudah, selisih, dampak stok/faktur/bayar, penyetuju (tidak menulis)
  POST /api/sales-orders/{id}/changes          ajukan: langsung berlaku atau menunggu persetujuan

Yang boleh mengajukan: pemegang `finance_amendment.propose` ATAU `order.override`, atas pesanan yang boleh ia ubah
(`owner_scope`). Bukti dan putusan: `routers/amendments.py`.
"""
from typing import Any, Dict, Tuple

from fastapi import APIRouter, HTTPException, Request

from dependencies import audit, require_any_permission
from schemas_perubahan import PermintaanPerubahanIn
from services import amendment_service as amd_svc
from services import owner_scope
from services import permintaan_perubahan_service as pps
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
KALAH_CEPAT = ("pesanan_berubah", "STATE_CHANGED", "SAGA_IN_PROGRESS")


async def jalankan_lama(fungsi, *args) -> Dict[str, Any]:
    """`jalankan` untuk pintu lama (`/override`, `/amendments`): pemakainya membaca `detail` sebagai kalimat."""
    try:
        return await jalankan(fungsi, *args)
    except HTTPException as exc:
        if isinstance(exc.detail, dict) and exc.detail.get("code") not in KALAH_CEPAT:
            raise HTTPException(status_code=400, detail=exc.detail.get("message", "")) from exc
        raise


async def catat(actor: Dict[str, Any], order: Dict[str, Any], amd: Dict[str, Any]) -> None:
    """Jejak audit satu permintaan (dipakai juga pintu lama `/override`)."""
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
