"""EPIC 1 — Home/landing endpoints per role."""
from typing import Any, Dict, Optional, Union

from fastapi import APIRouter, HTTPException, Request, Query

from dependencies import current_user, permission_matrix, require_any_permission, require_permission
from entity_scope import entity_ctx
from services import home_service

router = APIRouter(prefix="/api/home")


async def _allowed(request: Request) -> Dict[str, Any]:
    """Izin efektif PERAN pemanggil — dipakai memutuskan baris papan mana yang boleh
    dapat tombol keputusan langsung (2026-06). Wewenang diputuskan server; endpoint
    tujuannya tetap memeriksa sendiri (pemisahan tugas, ambang nilai, status dokumen).
    """
    user = await current_user(request)
    matrix = await permission_matrix()
    return matrix.get(user.get("role")) or {}


async def _own_entity(request: Request,
                      entity_id: Optional[str],
                      allow_combined: bool = False) -> Union[str, Dict[str, Any]]:
    """Badan usaha yang BOLEH dibaca pemanggil — jangan pernah "semua" diam-diam.

    KEBOCORAN NYATA yang ditutup (2026-06, ditemukan `audit_entity_isolation`):
    `/api/home/sales` & `/api/home/warehouse` dulu meneruskan `entity_id=None` apa
    adanya ke layanan, dan `None` berarti **tanpa saringan** — sales PT-B yang tidak
    mengirim header entitas ikut melihat dokumen PT-A di papan antrean. Tidak ada
    galat, tidak ada tanda: hanya isolasi yang bocor. Karena itu kosong = badan usaha
    AKTIF pengguna, dan `entity_id` yang diminta wajib termasuk penugasannya.
    """
    ctx = await entity_ctx(request)
    minta = (entity_id or "").strip()
    if minta and minta != "all":
        if not ctx.can_access(minta):
            raise HTTPException(403, "Anda tidak ditugaskan di badan usaha itu.")
        return minta
    if allow_combined and (ctx.view_all or (minta == "all" and ctx.can_view_combined)):
        return {"$in": list(ctx.allowed_entity_ids)}
    return ctx.active_entity_id


@router.get("/sales")
async def home_sales(request: Request, entity_id: Optional[str] = Query(None),
                     sales_id: Optional[str] = Query(None), bagian: str = Query("")) -> Dict[str, Any]:
    """Performa Saya. Sales melihat dirinya sendiri; sales lain hanya bila boleh melihat KPI & komisinya.

    G2-C1 Fase 0 (audit 06 S4) — `sales_id` dipakai bila pemanggil boleh melihat komisi sales itu (satu aturan dengan
    Capaian/komisi: dirinya, anggota timnya bila cakupan data terbatas, atau izin `order.view_sales_kpi`). Dulu nama
    peran admin/manager (+ Finance lewat `SETARA_PERAN`); selain itu diam-diam kembali ke dirinya sendiri (tetap)."""
    user = await current_user(request)
    from services.sales_force_service import boleh_lihat_komisi_sales
    target = sales_id if (sales_id and await boleh_lihat_komisi_sales(user, sales_id)) else user["id"]
    eid = await _own_entity(request, entity_id)
    return await home_service.sales_home(target, eid, await _allowed(request), user, bagian)


@router.get("/admin")
async def home_admin(request: Request, entity_id: Optional[str] = Query(None), bagian: str = Query("")) -> Dict[str, Any]:
    """Control Tower. Izin `manager_home.view` (PR-T2; bawaan admin + manager)."""
    await require_permission(request, "manager_home", "view")
    return await home_service.admin_home(await _scope_entity(request, entity_id), await _allowed(request),
                                         await current_user(request), bagian)


@router.get("/manager")
async def home_manager(request: Request, entity_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    """Manager Home. Izin `manager_home.view` (PR-T2; bawaan admin + manager)."""
    await require_permission(request, "manager_home", "view")
    return await home_service.manager_home(None, await _scope_entity(request, entity_id), await _allowed(request),
                                           await current_user(request))


async def _scope_entity(request: Request, entity_id: Optional[str]) -> str:
    """Kartu Beranda mengikuti badan usaha aktif (dulu None = lintas entitas → beda dgn AR Aging)."""
    if entity_id:
        return entity_id
    ctx = await entity_ctx(request)
    return "all" if ctx.view_all else ctx.active_entity_id


@router.get("/warehouse")
async def home_warehouse(request: Request,
                         entity_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    """Papan antrean gudang (transfer · stock opname · barang ditahan QC).

    Dipakai layar Operasi (WMS). Tidak dibatasi peran gudang: manajer & pemilik yang
    membuka layar yang sama harus melihat papan yang sama — dua angka untuk dokumen
    yang sama adalah kelas cacat yang justru diperangi INV-HOME-01. Yang MEMBATASI
    adalah penugasan badan usaha, bukan nama peran.
    """
    eid = await _own_entity(request, entity_id, allow_combined=True)
    # FIX-1 (B1 UI-04) — papan ACC gudang ikut cakupan lokasi kerja yang sama dengan daftar (bilah cakupan).
    from services import location_scope
    view = await location_scope.view_for(await entity_ctx(request))
    out = await home_service.warehouse_home(eid, await _allowed(request),
                                            await current_user(request), view.get("ids"))
    out["location_view"] = {k: view.get(k) for k in ("mode", "label")}
    return out


@router.get("/finance")
async def home_finance(request: Request,
                       entity_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    """Papan antrean keuangan (kontrabon menunggu verifikasi/ACC/sengketa · tagihan supplier).

    Dipakai Meja Finance. Seperti papan gudang, yang MEMBATASI adalah penugasan badan
    usaha — bukan nama peran: manajer & pemilik yang membuka layar yang sama harus
    melihat angka yang sama (INV-HOME-01).

    PK-17 (IA-03) — dulu cukup login (Sopir pun melihat nominal & nama pemasok). Kini butuh
    `contra_bon.view` atau `vendor_bill.view`; papan disaring per izin di `finance_home`.
    """
    await require_any_permission(request, [("contra_bon", "view"), ("vendor_bill", "view")], detail=(
        "Anda belum punya akses untuk melihat antrean hutang pemasok. Minta Admin menambahkan akses "
        "'Hutang Supplier & Kontrabon'."))
    eid = await _own_entity(request, entity_id, allow_combined=True)
    return await home_service.finance_home(eid, await _allowed(request),
                                           await current_user(request))
