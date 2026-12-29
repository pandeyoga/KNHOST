"""C4 — kiriman yang dibawa ekspedisi: resi per surat jalan, tanda sampai, dan daftar yang masih menunggu. Semuanya milik admin logistik
(`logistics.manage`); pengirimannya sendiri tetap dibuat dan diserahkan dari `logistik_rencana.py`."""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Query, Request

from dependencies import audit, require_permission
from entity_scope import cakupan_daftar, entity_ctx
from pagination import get_page_params
from routers.logistics import _guard
from schemas_kirim import IsiResiIn, SampaiIn
from services import kirim_ekspedisi, owner_scope

router = APIRouter(prefix="/api/logistics/kiriman-ekspedisi", tags=["logistics"])


async def _boleh(ids: List[str], request: Request) -> Dict[str, Dict[str, Any]]:
    """Semua kiriman yang diminta milik PT dan gudang yang terjangkau penekannya. → keadaannya sebelum ditulis."""
    ctx = await entity_ctx(request)
    return {i: await _guard(i, ctx) for i in dict.fromkeys(ids)}


@router.get("")
async def daftar_kiriman(request: Request, entity_id: Optional[str] = Query(None), kelompok: str = "") -> Dict[str, Any]:
    await require_permission(request, "logistics", "manage")
    page, page_size, q, _ = get_page_params(request, default_size=25)
    ctx = await entity_ctx(request)
    cakupan = await owner_scope.saring(ctx.user, "logistics_deliveries", await cakupan_daftar("logistics_deliveries", {}, ctx, entity_id))
    return await kirim_ekspedisi.daftar(cakupan, kelompok=kelompok, q=q, page=page, page_size=page_size)


@router.post("/resi")
async def isi_resi(payload: IsiResiIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "logistics", "manage")
    semula = await _boleh([x.id for x in payload.isian], request)
    hasil = await kirim_ekspedisi.isi_resi([x.model_dump() for x in payload.isian], actor)
    for x in payload.isian:
        if x.id in hasil["tersimpan"] and (semula[x.id].get("tracking_no") or "") != " ".join(x.resi.split()):
            await audit(actor["name"], "delivery_tracking_filled", "logistics_deliveries", x.id, {"number": semula[x.id].get("number"), "resi": x.resi, "semula": semula[x.id].get("tracking_no") or ""},
                        scope_entity_id=semula[x.id].get("entity_id") or "")
    return hasil


@router.post("/sampai")
async def tandai_sampai(payload: SampaiIn, request: Request) -> Dict[str, Any]:
    """Satu atau beberapa kiriman ekspedisi sampai di tujuan. Fotonya tidak diminta."""
    actor = await require_permission(request, "logistics", "manage")
    semula = await _boleh(payload.ids, request)
    hasil = await kirim_ekspedisi.sampai(payload.ids, actor, tanggal=payload.tanggal, penerima=payload.penerima, catatan=payload.catatan)
    for i in hasil["tersimpan"]:
        if semula[i].get("status") == "in_transit":
            await audit(actor["name"], "logistics_status", "logistics_deliveries", i, {"from": "in_transit", "to": "delivered", "tanggal": payload.tanggal}, reason=payload.catatan,
                        scope_entity_id=semula[i].get("entity_id") or "")
    return hasil
