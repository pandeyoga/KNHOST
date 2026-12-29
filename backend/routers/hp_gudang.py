"""HP gudang (G3-B): kartu roll hasil pindai + jumlah pekerjaan per menu. Aturannya di `services/hp_gudang.py`.
Kartu roll dipakai juga aplikasi mutu (G3-C, `untuk=mutu`): tambahannya di `services/hp_mutu.py`."""
from typing import Any, Dict, Optional

from fastapi import APIRouter, Query, Request

from dependencies import require_any_permission, require_permission
from entity_scope import entity_ctx
from services import hp_gudang as svc

router = APIRouter(prefix="/api")


@router.get("/wms/hp/kartu-roll")
async def kartu_roll(request: Request, code: str = Query(..., min_length=1), record: bool = True,
                     bin_id: Optional[str] = None, untuk: str = "") -> Dict[str, Any]:
    """Pindai label (nomor roll) atau tag → roll, tempatnya, tugas terbukanya, dan semua tindakan yang boleh bagi pembaca.
    Isi dasarnya sama dengan `GET /rfid/lookup` (pagar gudang, jejak pindai, harga pokok disamarkan)."""
    actor = await require_any_permission(request, [("wms", "view"), ("qc", "view"), ("md_quality", "view")])
    from routers.rfid import cari_roll
    dasar = await cari_roll(request, actor, code, record=record, bin_id=bin_id)
    roll = dasar["roll"]
    tindakan = await svc.tindakan_roll(roll, actor, dasar["open_tasks"])
    if untuk == "mutu":
        from services import hp_mutu
        tindakan = await hp_mutu.tindakan_mutu(roll, actor, tindakan, dasar["open_tasks"])
    return {**dasar, **await svc.tempat_roll(roll), "tindakan": tindakan}


@router.get("/wms/hp/ringkas")
async def ringkas(request: Request) -> Dict[str, Any]:
    """Jumlah pekerjaan yang menunggu per menu HP gudang (lencana tab dan menu Lainnya). `di_transit` = akun ini hanya bekerja di gedung Transit."""
    actor = await require_permission(request, "wms", "view")
    ctx = await entity_ctx(request)
    return {"jumlah": await svc.ringkas(actor, ctx), "di_transit": await svc.bekerja_di_transit(ctx)}
