"""PP-41 — membatalkan uang yang sudah tercatat, dari dokumennya. Satu rute untuk semua jenis (`services/pembatalan.py`): izinnya sama dengan
mencatat uangnya, dan dokumennya dijaga per PT seperti pintu tulis lain."""
from typing import Any, Dict

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel

from db import db
from dependencies import require_permission
from entity_scope import entity_ctx, guard_doc
from services import pembatalan

router = APIRouter(prefix="/api/pembatalan")


class AlasanBatal(BaseModel):
    alasan: str = ""


async def _dokumen(request: Request, jenis: str, doc_id: str):
    j = pembatalan.jenis(jenis)
    doc = await db[j.coll].find_one({"id": doc_id}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="Dokumennya tidak ditemukan.")
    actor: Dict[str, Any] = {}
    for modul, aksi in j.izin(doc):
        actor = await require_permission(request, modul, aksi)
    if j.pembayar:   # uang antar-PT: yang menentukan PT pembayarnya, sama dengan saat uangnya dicatat
        if j.pembayar(doc) not in (await entity_ctx(request)).allowed_entity_ids:
            raise HTTPException(status_code=403, detail="Anda tidak punya akses ke PT yang membayar.")
    else:
        await guard_doc(request, j.coll, doc)
    return doc, actor


@router.get("/{jenis}/{doc_id}")
async def periksa_pembatalan(jenis: str, doc_id: str, request: Request, butir: str = Query("", max_length=80)) -> Dict[str, Any]:
    """Boleh dibatalkan atau tidak, sebabnya, dan akibatnya. Tanpa tulisan."""
    doc, actor = await _dokumen(request, jenis, doc_id)
    return await pembatalan.nilai(jenis, doc, butir, actor)


@router.post("/{jenis}/{doc_id}")
async def batalkan_uang(jenis: str, doc_id: str, payload: AlasanBatal, request: Request, butir: str = Query("", max_length=80)) -> Dict[str, Any]:
    doc, actor = await _dokumen(request, jenis, doc_id)
    return await pembatalan.batalkan(jenis, doc, butir, payload.alasan, actor)
