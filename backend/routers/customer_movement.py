"""PLB-T11 — laporan pergerakan pelanggan (spec §6.8): `GET /api/customer-movement/summary | stores | moves`.

Parameter: `entity_id`, `date_from`, `date_to` (`YYYY-MM-DD` tanggal buku WIB, inklusif; kosong = bulan berjalan),
`sales_id`, `status` (stores), `q` (stores), `page`, `page_size`. Izin `customer.view`. Pengguna ber-cakupan sendiri
(`own_scoped`, bawaan Sales) dipaksa `sales_id` = dirinya: nilai lain diabaikan, ringkasan hanya barisnya sendiri, dan
peralihan yang tampil hanya yang melibatkan dirinya (asal atau tujuan). Hitungan ada di `services/customer_movement`."""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Request

from dependencies import require_permission
from entity_scope import entity_ctx, resolve_scope_ids
from pagination import envelope, get_page_params
from services import customer_movement as gerak
from services.data_scope import own_scoped

router = APIRouter(prefix="/api/customer-movement", tags=["customer-movement"])


async def _konteks(request: Request, user: Dict[str, Any], entity_id: Optional[str], sales_id: Optional[str]):
    """`user` = hasil `require_permission(request, "customer", "view")` yang dipanggil di tiap rute (bukan di sini), supaya
    peta endpoint → izin statis (`scripts/sapuan_peran_lib.peta_endpoint_izin`) membaca izinnya."""
    ctx = await entity_ctx(request)
    pt: List[str] = resolve_scope_ids(ctx, (entity_id or "").strip() or None)
    sid = user["id"] if own_scoped(user) else (sales_id or "").strip()
    return pt, sid


def _periode(date_from: Optional[str], date_to: Optional[str]):
    try:
        return gerak.periode(date_from, date_to)
    except ValueError as exc:
        pesan = str(exc) if str(exc).startswith("Tanggal awal") else "Tanggal harus berformat TTTT-BB-HH."
        raise HTTPException(status_code=400, detail={"code": "TANGGAL_TIDAK_SAH", "message": pesan}) from None


@router.get("/summary")
async def ringkasan(request: Request, entity_id: Optional[str] = None, date_from: Optional[str] = None,
                    date_to: Optional[str] = None, sales_id: Optional[str] = None) -> Dict[str, Any]:
    user = await require_permission(request, "customer", "view")
    pt, sid = await _konteks(request, user, entity_id, sales_id)
    a, z = _periode(date_from, date_to)
    baris = await gerak.ringkasan(pt, date_from=a, date_to=z, sales_id=sid)
    return envelope(baris, len(baris), 1, max(len(baris), 1))


@router.get("/stores")
async def toko(request: Request, entity_id: Optional[str] = None, date_from: Optional[str] = None,
               date_to: Optional[str] = None, sales_id: Optional[str] = None, status: str = "",
               q: str = "") -> Dict[str, Any]:
    user = await require_permission(request, "customer", "view")
    pt, sid = await _konteks(request, user, entity_id, sales_id)
    a, z = _periode(date_from, date_to)
    page, page_size, _, _ = get_page_params(request, default_size=50)
    try:
        return await gerak.daftar_toko(pt, date_from=a, date_to=z, sales_id=sid, status=status.strip(),
                                       q=q, page=page, page_size=page_size)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail={"code": "STATUS_TOKO_TIDAK_DIKENAL",
                                                     "message": "Status toko tidak dikenal."}) from None


@router.get("/moves")
async def pindah(request: Request, entity_id: Optional[str] = None, date_from: Optional[str] = None,
                 date_to: Optional[str] = None, sales_id: Optional[str] = None) -> Dict[str, Any]:
    user = await require_permission(request, "customer", "view")
    pt, sid = await _konteks(request, user, entity_id, sales_id)
    a, z = _periode(date_from, date_to)
    page, page_size, _, _ = get_page_params(request, default_size=50)
    return await gerak.riwayat_pindah(pt, date_from=a, date_to=z, sales_id=sid, page=page, page_size=page_size)
