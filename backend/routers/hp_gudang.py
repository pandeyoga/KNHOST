"""HP gudang (G3-B): kartu roll hasil pindai + jumlah pekerjaan per menu. Aturannya di `services/hp_gudang.py`."""
from typing import Any, Dict, Optional

from fastapi import APIRouter, Query, Request

from dependencies import require_permission
from entity_scope import entity_ctx
from services import hp_gudang as svc

router = APIRouter(prefix="/api")


@router.get("/wms/hp/kartu-roll")
async def kartu_roll(request: Request, code: str = Query(..., min_length=1), record: bool = True,
                     bin_id: Optional[str] = None) -> Dict[str, Any]:
    """Pindai label (nomor roll) atau tag → roll, tempatnya, tugas terbukanya, dan semua tindakan yang boleh bagi pembaca.
    Isi dasarnya sama dengan `GET /rfid/lookup` (pagar gudang, jejak pindai, harga pokok disamarkan)."""
    actor = await require_permission(request, "wms", "view")
    from routers.rfid import lookup_code
    dasar = await lookup_code(request, code=code, record=record, warehouse_id=None, bin_id=bin_id)
    roll = dasar["roll"]
    return {**dasar, **await svc.tempat_roll(roll), "tindakan": await svc.tindakan_roll(roll, actor, dasar["open_tasks"])}


@router.get("/wms/hp/ringkas")
async def ringkas(request: Request) -> Dict[str, Any]:
    """Jumlah pekerjaan yang menunggu per menu HP gudang (lencana tab dan menu Lainnya)."""
    actor = await require_permission(request, "wms", "view")
    return {"jumlah": await svc.ringkas(actor, await entity_ctx(request))}
