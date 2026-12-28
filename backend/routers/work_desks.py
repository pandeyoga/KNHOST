"""FASE E-8 (E8.7/E8.13/E8.15/E8.20) — **MEJA KERJA** Admin Sales & Finance.

Endpoint di sini TIDAK membangun mesin baru; ia menyusun antrean kerja dari mesin
yang sudah terbukti (papan pending SO · backorder · retur · permintaan internal ·
pengingat penagihan · selisih bayar · denda) dan menyediakan **satu tindakan per
baris**. Lihat `services/work_desk_service.py` untuk alasan lengkapnya.

Pembagian meja mengikuti keputusan pemilik E8.10b#2: faktur pajak & uang masuk ada di
**Meja Finance**, bukan di meja Admin Sales.
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel

from db import db
from services import approval_policy_service as _aps   # KP-T4 — satu tabel kebijakan persetujuan
from core_utils import safe_doc
from dependencies import require_any_permission, require_permission, permission_matrix, audit
from entity_scope import entity_ctx, resolve_list_scope
from services import owner_scope   # G1-E — PT + cakupan pemilik satu pintu
from services import fulfillment_decision_service as fds
from services import simpan_usang
from services import so_verify_service as verify_svc
from services import work_desk_service as desks
from services import desk_queue_access as _dqa   # G2-C2 — pintu meja = salah satu izin antreannya (M43 b)
from services import kelompok_antrean
from services.lingkup_gudang import CakupanMeja, cakupan_meja_campur, cakupan_meja_gudang, gudang_petugas   # G3-A

router = APIRouter(prefix="/api")


class VerifyIn(BaseModel):
    note: str = ""


class FulfillmentIn(BaseModel):
    mode: str                      # interco | reorder | wait
    source_entity_id: str = ""     # wajib untuk mode `interco`
    product_ids: List[str] = []    # kosong = seluruh baris yang kurang
    note: str = ""


class PlanIntercoIn(BaseModel):
    entity_id: str
    qty: float = 0
    roll_ids: List[str] = []            # Trial 22 Okt (E5) — roll pilihan di PT sumber


class PlanLineIn(BaseModel):
    product_id: str
    stock_qty: float = 0
    stock_roll_ids: List[str] = []      # Trial 22 Okt (E5) — roll stok sendiri yang DIPILIH (kosong = FIFO)
    interco: List[PlanIntercoIn] = []
    reorder_qty: float = 0
    wait_qty: float = 0


class FulfillmentPlanIn(BaseModel):
    lines: List[PlanLineIn]
    note: str = ""


async def _scope(request: Request, entity_id: Optional[str]):
    """(konteks, saringan antrean, PT antrean yang bukan pekerjaan gudang). G3-A — orang gudang: antrean gudangnya lintas PT
    (`lingkup_gudang.saring_antrean`), antrean lain tetap PT penugasannya. T-41 — peran lain juga: antrean gudang di meja mana pun
    menurut gudang di bilah atas, antrean lain menurut PT yang dipilih (`cakupan_meja_campur`)."""
    ctx = await entity_ctx(request)
    if gudang_petugas(ctx) is not None:
        scope = CakupanMeja(ctx, entity_id)
        return ctx, scope, scope["entity_id"]["$in"]
    scope = await cakupan_meja_campur(ctx, resolve_list_scope("sales_orders", {}, ctx, entity_id), entity_id)
    if ctx.lintas_pt_gudang:
        return ctx, scope, CakupanMeja(ctx, entity_id)["entity_id"]["$in"]
    ids = ([entity_id] if entity_id and entity_id != "all"
           else list(ctx.allowed_entity_ids) if getattr(ctx, "view_all", False)
           else [ctx.active_entity_id])
    return ctx, scope, ids


async def _perms(actor: Dict[str, Any]) -> Dict[str, List[str]]:
    """Izin efektif pelaku (matriks) — G2-C2: dasar saringan antrean meja di server (`desk_queue_access`)."""
    return (await permission_matrix()).get(actor.get("role") or "", {}) or {}


async def saji_meja_peran(meja: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    """Isi Meja Peran siap tampil: warna umur, kelompok dan urutan (U13), dan siapa yang memegang tiap izin kerjanya."""
    return {**await kelompok_antrean.susun(meja, await desks.cap_warna_umur(payload)), "pemegang": await _dqa.pemegang(meja)}


async def _order_in_scope(request: Request, order_id: str) -> Dict[str, Any]:
    order = safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0}))
    if not order:
        raise HTTPException(status_code=404, detail="Pesanan tidak ditemukan")
    await owner_scope.pagari(order, "sales_orders", await entity_ctx(request))
    return order


async def _assert_may_choose_source(actor: Dict[str, Any]) -> None:
    """Yang MEMILIH badan usaha sumber wajib boleh MENGESAHKANNYA.

    Dulu daftar kandidat (berisi rincian stok badan usaha lain) hanya untuk peran
    lintas-entitas. Sejak keputusan pemilik E8.10b#4, **Admin Sales** yang memutuskan
    "ambil dari PT lain" — tanpa melihat kandidat, keputusan itu tidak mungkin diambil.
    Karena itu gerbangnya dipindah ke izin `internal_request.convert` (sales & gudang
    TIDAK punya, jadi rincian stok PT lain tetap tertutup bagi mereka).
    """
    matrix = await permission_matrix()
    actions = (matrix.get(actor.get("role") or "", {}) or {}).get("internal_request", [])
    if "convert" not in actions and "*" not in actions:
        raise HTTPException(
            status_code=403,
            detail=("Rincian stok badan usaha lain bukan wewenang peran Anda. Ajukan "
                    "permintaannya saja — Admin Sales/manajer yang memilih sumbernya."))


# ═══════════════════════════════════════════════════════════════════════════
# MEJA ADMIN SALES
# ═══════════════════════════════════════════════════════════════════════════
@router.get("/sales-admin/desk")
async def sales_admin_desk(request: Request, entity_id: str = Query(""), antrean: str = "") -> Dict[str, Any]:
    """8 antrean kerja Admin Sales + jumlah, nilai, dan umur tertua per antrean.

    G2-C2 — pintu = salah satu izin pekerjaan antreannya (`desk_queue_access.pintu("sales_admin")` = `order.confirm`:
    setiap antrean meja ini mensyaratkannya); antrean disaring per izin di server. `antrean` = antrean yang sedang dibuka (barisnya utuh)."""
    actor = await require_any_permission(request, _dqa.pintu("sales_admin"))
    _, scope, ids = await _scope(request, entity_id or None)
    desks.ANTREAN_UTUH.set(antrean)
    return await saji_meja_peran("sales_admin", await desks.sales_admin_desk(actor, scope, ids, await _perms(actor)))


@router.get("/sales-orders/{order_id}/verification")
async def verification_preview(order_id: str, request: Request) -> Dict[str, Any]:
    """Daftar periksa kelengkapan (read-only) — dipakai dialog sebelum Verifikasi."""
    await require_permission(request, "order", "view")
    order = await _order_in_scope(request, order_id)
    return await verify_svc.preview(order)


@router.post("/sales-orders/{order_id}/verify")
async def verify_order(order_id: str, payload: VerifyIn, request: Request) -> Dict[str, Any]:
    """E8.13 — verifikasi ADMINISTRATIF (bukan persetujuan nilai)."""
    actor = await require_permission(request, "order", "verify")
    order = await _order_in_scope(request, order_id)
    await _aps.guard_door("so_verify", actor, doc=order)   # KP-T4 — Aturan Persetujuan
    try:
        res = await verify_svc.verify(order, actor, note=payload.note)
    except verify_svc.VerifyError as exc:
        raise HTTPException(status_code=409,
                            detail={"message": str(exc), "checks": exc.checks}) from exc
    await audit(actor.get("name", ""), "sales_order_verified", "sales_orders", order_id,
                {"number": order.get("number"), "warnings": res.get("warnings", [])},
                reason=payload.note or "")
    return res


@router.get("/sales-admin/orders/{order_id}/fulfillment")
async def fulfillment_options(order_id: str, request: Request) -> Dict[str, Any]:
    """US16 — kekurangan pesanan + TIGA pilihan pemenuhan beserta kelayakannya."""
    actor = await require_permission(request, "order", "confirm")
    order = await _order_in_scope(request, order_id)
    await _assert_may_choose_source(actor)
    try:
        return await fds.options(order)
    except fds.FulfillmentError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/sales-admin/orders/{order_id}/fulfillment-decision")
async def fulfillment_decision(order_id: str, payload: FulfillmentIn,
                               request: Request) -> Dict[str, Any]:
    """US16/E8.10b#4 — putuskan pemenuhan: ambil dari PT lain · reorder · tahan.

    Wewenang PENUH Admin Sales (tanpa persetujuan manajer). Satu-satunya penahan
    adalah ambang rupiah antar-PT di Pusat Pengaturan.
    """
    actor = await require_permission(request, "order", "confirm")
    await _order_in_scope(request, order_id)
    if payload.mode == "interco":
        await _assert_may_choose_source(actor)
    try:
        res = await fds.decide(order_id, payload.mode, actor,
                               source_entity_id=payload.source_entity_id,
                               note=payload.note, product_ids=payload.product_ids)
    except fds.FulfillmentError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await audit(actor.get("name", ""), "fulfillment_decided", "sales_orders", order_id,
                {"mode": payload.mode, "ref": res["decision"].get("ref_number", ""),
                 "summary": res["decision"]["summary"]},
                reason=payload.note or "")
    return res


# ═══════════════════════════════════════════════════════════════════════════
# 2026-10 — RENCANA PEMENUHAN per baris (stok · transfer PT lain · PO supplier · tunggu; penuh/sebagian)
@router.get("/sales-admin/orders/{order_id}/fulfillment-plan")
async def fulfillment_plan_options(order_id: str, request: Request) -> Dict[str, Any]:
    from services import fulfillment_plan_service as fps
    actor = await require_permission(request, "order", "confirm")
    order = await _order_in_scope(request, order_id)
    await _assert_may_choose_source(actor)
    from dependencies import has_permission
    res = await fps.plan_options(order)
    res["can_set_internal_price"] = await has_permission(actor, "interco_price", "set")
    return res


@router.post("/sales-admin/orders/{order_id}/fulfillment-plan")
async def fulfillment_plan_decide(order_id: str, payload: FulfillmentPlanIn, request: Request,
                                  dilihat: Optional[Dict[str, Any]] = Depends(simpan_usang.penanda)) -> Dict[str, Any]:
    from services import fulfillment_plan_service as fps
    actor = await require_permission(request, "order", "confirm")
    await _order_in_scope(request, order_id)
    if any(ln.interco for ln in payload.lines):
        await _assert_may_choose_source(actor)
    try:
        res = await fps.decide_plan(order_id, [ln.model_dump() for ln in payload.lines], actor, payload.note, dilihat=dilihat, dari_layar=True)
    except fds.FulfillmentError as exc:
        raise HTTPException(status_code=400, detail=exc.detail()) from exc
    await audit(actor.get("name", ""), "fulfillment_planned", "sales_orders", order_id,
                {"mode": res["decision"]["mode"], "scope": res["decision"]["scope"],
                 "summary": res["decision"]["summary"]}, reason=payload.note or "")
    return res


# ═══════════════════════════════════════════════════════════════════════════
# MEJA MD & MEJA ADMIN GUDANG — Sesi #087
# ═══════════════════════════════════════════════════════════════════════════
@router.get("/desks/so-tracker")
async def desk_so_tracker(request: Request, desk: str = Query("me"), entity_id: str = Query("")) -> Dict[str, Any]:
    """SO aktif + tahap berikutnya + pemilik tahap; `can_act` bila peran meja ini pemiliknya."""
    from dependencies import current_user, has_permission
    from services import so_tracker_service as sot
    actor = await current_user(request)
    # FIX-1 (audit B1b UI-56) — pelacak SO memuat nilai Rupiah & pelanggan; dulu terbuka untuk SEMUA akun login (sopir
    # dengan izin logistik saja melihat 89 SO beserta nilainya). Kini hanya pemegang `order.view`.
    if not await has_permission(actor, "order", "view"):   # PR-T2 — tanpa jalan pintas nama peran Admin
        raise HTTPException(status_code=403, detail="Pelacak SO hanya untuk peran yang berizin melihat pesanan.")
    _, scope, _ = await _scope(request, entity_id or None)
    scope = await owner_scope.saring(actor, "sales_orders", scope)   # G1-E — cakupan yang sama dengan daftar pesanan
    return await sot.so_tracker(sot.desk_for(desk), actor, scope)


@router.get("/md/desk")
async def md_desk(request: Request, entity_id: str = Query(""), antrean: str = "") -> Dict[str, Any]:
    """Antrean MD: permintaan desain, sample/labdip, PR bahan, SPK tanpa acuan.

    G3-A — pintu tetap `design_request.view` (= `desk_queue_access.pintu("md")`); antrean disaring per izin di server."""
    actor = await require_permission(request, "design_request", "view")
    _, scope, ids = await _scope(request, entity_id or None)
    desks.ANTREAN_UTUH.set(antrean)
    return await saji_meja_peran("md", await desks.md_desk(actor, scope, ids, await _perms(actor)))


@router.get("/warehouse-admin/desk")
async def warehouse_admin_desk(request: Request, entity_id: str = Query(""), antrean: str = "") -> Dict[str, Any]:
    """Antrean Admin Gudang: SJ belum diangkut, outbound, inbound PO, SPK, opname/transfer, logistik.

    G3-A — pintu tetap `wms.view` (= `desk_queue_access.pintu("warehouse_admin")`); antrean disaring per izin di server. Gudang yang
    dipilih di pemilih lokasi menyaring semua antreannya (`cakupan_meja_gudang`)."""
    actor = await require_permission(request, "wms", "view")
    ctx, scope, ids = await _scope(request, entity_id or None)
    scope = await cakupan_meja_gudang(ctx, scope, entity_id or None)
    desks.ANTREAN_UTUH.set(antrean)
    return await saji_meja_peran("warehouse_admin", await desks.warehouse_admin_desk(actor, scope, ids, await _perms(actor)))


# ═══════════════════════════════════════════════════════════════════════════
# MEJA FINANCE
# ═══════════════════════════════════════════════════════════════════════════
@router.get("/finance/desk")
async def finance_desk(request: Request, entity_id: str = Query("")) -> Dict[str, Any]:
    """5 antrean kerja Finance: faktur pajak · uang masuk · selisih · denda · jatuh tempo.

    Gerbangnya `ar_receipt.create`, **bukan** `ar_receipt.view`. Sales tetap boleh
    MELIHAT kwitansi (dia yang ditanya pelanggan "pembayaran saya sudah masuk belum?"),
    jadi izin `view` masih dimilikinya — memakai `view` sebagai gerbang membuat Meja
    Finance terbuka untuk sales (terukur: 200, bukan 403), padahal keputusan pemilik
    E8.10b#2 menaruh uang masuk & pajak keluaran di peran `finance`. Yang membedakan
    meja ini adalah wewenang MENCATAT.
    """
    # G2-C2 (12-IZ-01, keputusan pemilik M43 b) — pintu = SALAH SATU izin antrean meja ini (kwitansi, pajak, denda, kas,
    # …; `desk_queue_access.pintu("finance")`), bukan satu izin memutus selisih (Sesi 16). Antrean disaring per izin di
    # server, jadi pemegang izin kwitansi saja (mis. Sales) hanya menerima antrean kwitansinya — baris tunai & CBD
    # mengikuti cakupan pemilik (`work_desk_service.finance_desk`).
    actor = await require_any_permission(request, _dqa.pintu("finance"))
    _, scope, ids = await _scope(request, entity_id or None)
    return await desks.cap_warna_umur(await desks.finance_desk(actor, scope, ids, await _perms(actor)))


# ═══════════════════════════════════════════════════════════════════════════
# U-2 (2026-09) — MEJA 6 PERAN TERSISA: admin · manager · sales · warehouse · designer · driver
# ═══════════════════════════════════════════════════════════════════════════
@router.get("/desks/me")
async def my_desk(request: Request, entity_id: str = Query("")) -> Dict[str, Any]:
    """Meja kerja pengguna yang login: antrean 'Giliran saya' + antrean berizin.

    PR-T4 — tiap antrean hanya tampil bila pelaku memegang izin lihat dokumennya. G3-A (06-D1) — kategori kerja (Peran &
    Hak Akses › Sifat peran) hanya memilih TATA LETAK bawaan; tanpa kategori, meja DIRAKIT dari antrean yang izin kerjanya
    dipegang (`role_desk_service.rencana_meja`; predikat yang sama dengan menu & halaman awal). Tidak satu pun izin kerja
    antrean → 404 berkalimat manusia (login saja: meja milik sendiri, isi disaring izin)."""
    from dependencies import current_user, permission_matrix
    from services import role_desk_service as rdesk
    actor = await current_user(request)
    perms = (await permission_matrix()).get(actor.get("role", ""), {}) or {}
    desk, sumber = rdesk.rencana_meja(actor, perms)
    if desk not in rdesk.ROLES:
        raise HTTPException(status_code=404,
                            detail="Peran Anda belum punya meja kerja. Buka menu yang tersedia di samping.")
    _, scope, ids = await _scope(request, entity_id or None)
    return await desks.cap_warna_umur(await rdesk.role_desk(desk, actor, scope, ids, perms, sumber))
