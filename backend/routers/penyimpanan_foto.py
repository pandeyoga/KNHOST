"""G9-A — layar "Penyimpanan foto" (Cloudflare R2) di Integrasi & Audit.

Semua endpoint dijaga izin `integration.manage`, sama dengan integrasi lain. Kunci rahasia tidak pernah dikembalikan dan
tidak masuk jejak audit; yang dicatat hanya "kunci diganti".
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from dependencies import audit, require_permission
from routers.integrations import PESAN_403
from services import penyimpanan_foto as foto

router = APIRouter(prefix="/api")
_DOK = "integrations.cloudflare_r2"


class PengaturanFoto(BaseModel):
    """Secret Access Key kosong atau tidak dikirim = tidak diubah."""
    account_id: Optional[str] = None
    bucket: Optional[str] = None
    access_key_id: Optional[str] = None
    secret_access_key: Any = None   # diperiksa di service: jawaban "bentuk isian salah" bawaan ikut mengulang isinya
    jenis: Optional[List[str]] = None
    hapus_kunci: bool = False


class SakelarFoto(BaseModel):
    aktif: bool


async def _coba(kerja):
    try:
        return await kerja
    except foto.KesalahanPenyimpanan as exc:
        raise HTTPException(status_code=exc.status, detail=str(exc)) from exc


@router.get("/admin/integrations/penyimpanan-foto")
async def lihat(request: Request) -> Dict[str, Any]:
    """Pengaturan (tanpa kunci rahasia), jumlah berkas di server dan di Cloudflare, dan kemajuan pemindahan."""
    await require_permission(request, "integration", "manage", PESAN_403)
    return await foto.lihat()


@router.put("/admin/integrations/penyimpanan-foto")
async def simpan(payload: PengaturanFoto, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "integration", "manage", PESAN_403)
    catatan = await _coba(foto.simpan(payload.model_dump(exclude_unset=True), actor["name"]))
    await audit(actor["name"], "penyimpanan_foto_disimpan", "system_settings", _DOK, catatan)
    return await foto.lihat()


@router.post("/admin/integrations/penyimpanan-foto/uji")
async def uji(request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "integration", "manage", PESAN_403)
    hasil = await _coba(foto.uji(actor["name"]))
    await audit(actor["name"], "penyimpanan_foto_diuji", "system_settings", _DOK, {"lulus": hasil["ok"]})
    return hasil


@router.post("/admin/integrations/penyimpanan-foto/aktif")
async def nyalakan(payload: SakelarFoto, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "integration", "manage", PESAN_403)
    if await _coba(foto.nyalakan(payload.aktif, actor["name"])):
        await audit(actor["name"], "penyimpanan_foto_dihidupkan" if payload.aktif else "penyimpanan_foto_dimatikan",
                    "system_settings", _DOK, {"aktif": payload.aktif})
    return await foto.lihat()


@router.post("/admin/integrations/penyimpanan-foto/pindahkan")
async def pindahkan(request: Request) -> Dict[str, Any]:
    """Catat foto lama di server untuk dikirim, lalu mulai mengirim di latar. Berkas di server tidak dihapus."""
    actor = await require_permission(request, "integration", "manage", PESAN_403)
    n = await _coba(foto.pindahkan())
    await audit(actor["name"], "penyimpanan_foto_dipindahkan", "system_settings", _DOK, {"jumlah": n})
    return {"menunggu": n}


@router.post("/admin/integrations/penyimpanan-foto/kosongkan")
async def kosongkan(request: Request) -> Dict[str, Any]:
    """Hapus salinan di server untuk foto yang sudah terbukti ada di Cloudflare (dicek lagi satu per satu)."""
    actor = await require_permission(request, "integration", "manage", PESAN_403)
    n = await _coba(foto.kosongkan())
    await audit(actor["name"], "penyimpanan_foto_server_dikosongkan", "system_settings", _DOK, {"jumlah": n})
    return {"ditandai": n}
