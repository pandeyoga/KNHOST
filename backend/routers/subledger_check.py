"""G6-D T7 (kartu pihak Bagian 4, E8) — cek harian buku pembantu (saldo akun vs Σ buku pembantu per pihak).

`GET /api/finance/subledger-check` (`accounting.view`) — hasil tersimpan terakhir per PT dalam cakupan (PT aktif, atau
semua PT penugasan pada mode Semua PT); `POST /api/finance/subledger-check/run` (`accounting.manage`) — periksa sekarang
untuk PT aktif (mode Semua PT → 400). Rumus: `services/subledger_check_service.py`. Nominal disamarkan per pembaca lewat
redaktor nominal (`nominal_registry` jenis `cek_buku_pembantu`, kelompok `laporan_keuangan`).
"""
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, Query, Request

from dependencies import require_permission
from entity_scope import entity_ctx, resolve_scope_ids
from services import subledger_check_service as slc

router = APIRouter(prefix="/api")

PESAN_SEMUA_PT = "Pilih satu PT di kepala aplikasi untuk menjalankan cek buku pembantu."


@router.get("/finance/subledger-check")
async def get_subledger_check(request: Request, entity_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    await require_permission(request, "accounting", "view")
    ctx = await entity_ctx(request)
    ids = resolve_scope_ids(ctx, entity_id or None)
    return {"items": await slc.terakhir([i for i in ids if i])}


@router.post("/finance/subledger-check/run")
async def run_subledger_check(request: Request) -> Dict[str, Any]:
    await require_permission(request, "accounting", "manage")
    ctx = await entity_ctx(request)
    eid = getattr(ctx, "active_entity_id", "") or ""
    if not eid or eid == "all" or getattr(ctx, "view_all", False):
        raise HTTPException(status_code=400, detail=PESAN_SEMUA_PT)
    hasil = await slc.periksa(eid)
    return (await slc.terakhir([eid]) or [hasil])[0]
