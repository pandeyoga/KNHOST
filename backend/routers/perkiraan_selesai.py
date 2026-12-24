"""G6-A — perkiraan selesai yang diisi divisi pemegang tahap, langsung dari layar kerjanya (permintaan desain, sample, PO).

Makloon memakai janji mitra di catatan progresnya dan pengiriman memakai perkiraan tiba; keduanya sudah punya isian sendiri."""
from typing import Any, Dict

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from db import db
from dependencies import audit, current_user, denied, has_permission
from entity_scope import assert_entity_access, entity_ctx
from services import line_scope
from services import special_order_perkiraan as svc

router = APIRouter(prefix="/api")

#: Pemegang salah satu izin kerja divisinya boleh mengisi.
IZIN = {"desain": (("design_request", "deliver"), ("design_request", "assign")), "sample": (("rnd", "submit"),),
        "po": (("purchase_order", "update"), ("purchase_order", "create_bahan"))}


class PerkiraanIn(BaseModel):
    tanggal: str = Field(..., max_length=32)
    sebab: str = Field("", max_length=40, description="Pilihan sebab umum (`special_order_perkiraan.SEBAB`) — dibaca sales")
    alasan: str = Field("", max_length=300, description="Catatan bebas — hanya di riwayat dokumennya")


@router.patch("/perkiraan-selesai/{jenis}/{dok_id}")
async def isi(jenis: str, dok_id: str, payload: PerkiraanIn, request: Request) -> Dict[str, Any]:
    if jenis not in IZIN:
        raise HTTPException(status_code=404, detail="Dokumen tidak ditemukan.")
    actor = await current_user(request)
    if not any([await has_permission(actor, *izin) for izin in IZIN[jenis]]):
        raise denied(list(IZIN[jenis]))
    koleksi = svc.KOLEKSI[jenis][0]
    if jenis == "desain":
        from routers.design_requests import _get_guarded   # desainer bercakupan "milik sendiri" hanya tugasnya
        dok = await _get_guarded(dok_id, request, actor)
    else:
        dok = await db[koleksi].find_one({"id": dok_id}, {"_id": 0})
        if not dok:
            raise HTTPException(status_code=404, detail="Dokumen tidak ditemukan.")
        assert_entity_access(dok, koleksi, await entity_ctx(request))
        line_scope.assert_can_touch(actor, dok)
    if dok.get("status") in svc.TUTUP[jenis]:
        raise HTTPException(status_code=409, detail="Pekerjaan ini sudah selesai atau dibatalkan, jadi perkiraannya tidak bisa diubah.")
    try:
        hasil = await svc.isi_perkiraan(jenis, dok, payload.tanggal, payload.alasan, actor, payload.sebab)
    except svc.PerkiraanError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await audit(actor.get("name", ""), "perkiraan_selesai", koleksi, dok_id,
                {"tanggal": hasil["perkiraan_selesai"], "sebelumnya": dok.get("perkiraan_selesai", ""), "sebab": hasil["perkiraan_sebab"]},
                reason=payload.alasan)
    return hasil
