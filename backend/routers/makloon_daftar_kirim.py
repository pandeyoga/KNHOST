"""GRG — daftar kirim bahan makloon: saran roll utuh (Task 2) dan daftar kirim `makloon_issue_plans` (Task 3)
(`docs/superpowers/specs/2026-12-16-greige-keluar-per-yard-design.md` §5, §7.4). Entitas dari dokumen SPK; gudang
sumber diperiksa `warehouse_scope_service.assert_usable` seperti `/issue`."""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from db import db
from dependencies import has_permission, require_permission
from entity_scope import assert_entity_access, entity_ctx, proyeksi_pagar

router = APIRouter(prefix="/api")


class DaftarKirimIn(BaseModel):
    warehouse_id: str = Field(..., min_length=1, max_length=100)
    roll_ids: List[str] = Field(..., min_length=1, max_length=500)
    rev: Optional[int] = None


class AlasanIn(BaseModel):
    alasan: str = Field("", max_length=500)


class SetujuiIn(AlasanIn):
    rev: Optional[int] = None   # `rev` yang dilihat pengguna; diisi & beda → 409 DAFTAR_KIRIM_BERUBAH


class KirimDaftarIn(BaseModel):
    alasan_selisih: str = Field("", max_length=300)
    rev: Optional[int] = None   # sama dengan SetujuiIn; kosong = perilaku lama (spec §7.4)


async def assert_akses_spk(mko_id: str, ctx) -> None:
    """Entitas SPK harus dalam cakupan pengguna (N1) — dipakai semua endpoint daftar kirim."""
    doc = await db.makloon_orders.find_one({"id": mko_id}, proyeksi_pagar("makloon_orders"))
    if not doc:
        raise HTTPException(status_code=404, detail="Order makloon tidak ditemukan")
    assert_entity_access(doc, "makloon_orders", ctx)


async def _gudang_boleh(warehouse_id: str, ctx) -> None:
    from services import warehouse_scope_service as whscope
    await whscope.assert_usable(warehouse_id, ctx.active_entity_id, action="mengeluarkan bahan dari sini",
                                field_label="Gudang asal")


@router.get("/makloon-orders/{mko_id}/steps/{seq}/roll-suggestion")
async def roll_suggestion_ep(mko_id: str, seq: int, request: Request, warehouse_id: str = "") -> Dict[str, Any]:
    """Saran roll utuh yang jumlahnya paling dekat jumlah SPK (subset-sum). Aturan kelayakan = `pilah_roll`."""
    await require_permission(request, "makloon_order", "view")
    ctx = await entity_ctx(request)
    await assert_akses_spk(mko_id, ctx)
    if warehouse_id.strip():
        await _gudang_boleh(warehouse_id.strip(), ctx)
    from services import makloon_roll_saran as saran
    return await saran.saran_untuk_langkah(mko_id, seq, warehouse_id.strip())


# ── GRG-T3 — daftar kirim (spec §7.4); GRG-T4 — `check/cancel` ──
@router.get("/makloon-orders/{mko_id}/steps/{seq}/issue-plan")
async def issue_plan_get_ep(mko_id: str, seq: int, request: Request) -> Dict[str, Any]:
    """Daftar kirim aktif langkah ini sesudah sinkron (SPK batal / langkah terkirim jalur lain → `cancelled`) + angka
    saat dibaca (target, batas, selisih, progres sesi cek muat). Tidak ada → `{plan: null}`."""
    await require_permission(request, "makloon_order", "view")
    await assert_akses_spk(mko_id, await entity_ctx(request))
    from services import makloon_daftar_kirim as dk
    return {"plan": await dk.ambil(mko_id, seq)}


@router.post("/makloon-orders/{mko_id}/steps/{seq}/issue-plan")
async def issue_plan_save_ep(mko_id: str, seq: int, payload: DaftarKirimIn, request: Request) -> Dict[str, Any]:
    """Simpan daftar kirim (baru) atau ganti rollnya (`rev` wajib sama dengan daftar aktif)."""
    actor = await require_permission(request, "makloon_order", "issue")
    ctx = await entity_ctx(request)
    await assert_akses_spk(mko_id, ctx)
    # Pagar gudang ditulis langsung di endpoint (penjaga statik E4.1 `audit_warehouse_scope` membaca badan endpoint).
    from services import warehouse_scope_service as whscope
    await whscope.assert_usable(payload.warehouse_id.strip(), ctx.active_entity_id,
                                action="mengeluarkan bahan dari sini", field_label="Gudang asal")
    from services import makloon_daftar_kirim as dk
    return {"plan": await dk.simpan(mko_id, seq, warehouse_id=payload.warehouse_id, roll_ids=payload.roll_ids,
                                    rev=payload.rev, actor=actor)}


@router.post("/makloon-orders/{mko_id}/steps/{seq}/issue-plan/cancel")
async def issue_plan_cancel_ep(mko_id: str, seq: int, payload: AlasanIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "makloon_order", "issue")
    await assert_akses_spk(mko_id, await entity_ctx(request))
    from services import makloon_daftar_kirim as dk
    return {"plan": await dk.batal(mko_id, seq, alasan=payload.alasan, actor=actor)}


@router.post("/makloon-orders/{mko_id}/steps/{seq}/issue-plan/check/cancel")
async def issue_plan_check_cancel_ep(mko_id: str, seq: int, payload: AlasanIn, request: Request) -> Dict[str, Any]:
    """Batalkan cek muat C5 yang berjalan (alasan wajib): sesi `cancelled`, daftar `loading` → `draft`."""
    actor = await require_permission(request, "makloon_order", "issue")
    await assert_akses_spk(mko_id, await entity_ctx(request))
    from services import makloon_cek_muat as cm
    return {"plan": await cm.batal_cek(mko_id, seq, alasan=payload.alasan, actor_name=actor.get("name") or "")}


@router.post("/makloon-orders/{mko_id}/steps/{seq}/issue-plan/check/override")
async def issue_plan_check_override_ep(mko_id: str, seq: int, payload: SetujuiIn, request: Request) -> Dict[str, Any]:
    """PP-03 — kirim tanpa cek muat (izin `wms.approve`, alasan wajib), sama dengan pesanan. Untuk roll di daftar ini saja."""
    actor = await require_permission(request, "wms", "approve")
    ctx = await entity_ctx(request)
    await assert_akses_spk(mko_id, ctx)
    from services import makloon_daftar_kirim as dk
    plan = await dk.aktif_untuk(mko_id, seq)
    if plan and plan.get("warehouse_id"):
        await _gudang_boleh(plan["warehouse_id"], ctx)
    return {"plan": await dk.izinkan_tanpa_cek(mko_id, seq, alasan=payload.alasan, actor=actor, rev=payload.rev)}


@router.post("/makloon-orders/{mko_id}/steps/{seq}/issue-plan/approve")
async def issue_plan_approve_ep(mko_id: str, seq: int, payload: SetujuiIn, request: Request) -> Dict[str, Any]:
    """Setujui selisih daftar di luar toleransi (izin `makloon_order.approve_issue_deviation`, alasan wajib)."""
    actor = await require_permission(request, "makloon_order", "approve_issue_deviation")
    await assert_akses_spk(mko_id, await entity_ctx(request))
    from services import makloon_daftar_kirim as dk
    return {"plan": await dk.setujui(mko_id, seq, alasan=payload.alasan, actor=actor, rev=payload.rev)}


@router.post("/makloon-orders/{mko_id}/steps/{seq}/issue-plan/issue")
async def issue_plan_issue_ep(mko_id: str, seq: int, request: Request,
                              payload: Optional[KirimDaftarIn] = None) -> Dict[str, Any]:
    """Kirim bahan sesuai daftar (draft) atau sesuai cek muat (checked) → `{plan, order}`. Kunci idempotensi:
    `IDEMPOTENT_PATTERNS` (blok GRG `idempotency.py`)."""
    actor = await require_permission(request, "makloon_order", "issue")
    ctx = await entity_ctx(request)
    await assert_akses_spk(mko_id, ctx)
    from services import makloon_daftar_kirim as dk
    plan = await dk.aktif_untuk(mko_id, seq)
    if plan and plan.get("warehouse_id"):
        await _gudang_boleh(plan["warehouse_id"], ctx)
    return await dk.kirim(mko_id, seq, actor=actor,
                          can_approve=await has_permission(actor, "makloon_order", "approve_issue_deviation"),
                          alasan_selisih=(payload.alasan_selisih if payload else ""),
                          rev=(payload.rev if payload else None))
