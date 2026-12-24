"""G6-D — rencana kunjungan mingguan, usulan toko, papan tim, daftar kunjungan, dan tindak lanjut sales.

Pintu = izin `customer.view` (baca) / `customer.update` (tulis); isi = PT sesi + cakupan data peran
(`services/data_scope.py`: milik sendiri / tim / semua). `sales_id` = membuka milik sales lain dalam cakupan pelaku.
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from db import db
from dependencies import audit, require_permission
from entity_scope import entity_ctx, guard_doc, resolve_list_scope, resolve_scope_ids
from pagination import build_search, envelope, fetch_page, get_page_params, merge_query, parse_sort
from services import kunjungan_rencana as kr
from services import kunjungan_service as kj
from services import tindak_lanjut as tl
from services.data_scope import owner_ids, owns
from services.kunjungan_usulan import usulan

router = APIRouter(prefix="/api")


class SasaranIn(BaseModel):
    customer_id: str = ""
    lead_id: str = ""
    reason: str = Field("", max_length=300)      # alasan usulan, supaya sales ingat kenapa toko ini direncanakan


class RencanaIn(BaseModel):
    date: str
    items: List[SasaranIn] = Field(default_factory=list, max_length=100)
    purpose: str = ""
    note: str = Field("", max_length=500)
    sales_id: str = ""


class RencanaUbah(BaseModel):
    date: Optional[str] = None
    purpose: Optional[str] = None
    note: Optional[str] = Field(None, max_length=500)


class UrutanIn(BaseModel):
    date: str
    ids: List[str] = Field(..., max_length=200)
    sales_id: str = ""


class TindakLanjutIn(BaseModel):
    date: str
    note: str = Field("", max_length=500)
    customer_id: str = ""
    lead_id: str = ""


class CatatanIn(BaseModel):
    note: str = Field("", max_length=500)


class TanggalIn(BaseModel):
    date: str
    note: str = Field("", max_length=500)


async def _pt(request: Request, entity_id: Optional[str] = None) -> List[str]:
    return list(resolve_scope_ids(await entity_ctx(request), entity_id))


async def _pemilik(actor: Dict[str, Any], sales_id: str) -> Optional[List[str]]:
    """Pemilik yang boleh dibaca: satu sales (harus dalam cakupan) atau seluruh cakupan pelaku."""
    if not sales_id:
        return await owner_ids(actor)
    if not await owns(actor, sales_id):
        raise HTTPException(status_code=403, detail="Data sales ini di luar cakupan Anda.")
    return [sales_id]


# ── Rencana mingguan ────────────────────────────────────────────────────────────────────────────────────────────────
@router.get("/visit-plans")
async def rencana_minggu(request: Request, week: str = "", sales_id: str = "") -> Dict[str, Any]:
    actor = await require_permission(request, "customer", "view")
    ctx = await entity_ctx(request)
    sales = await kr.sales_dituju(actor, sales_id, list(ctx.allowed_entity_ids))
    return await kr.minggu(sales, kr.senin(week), ctx.active_entity_id)


@router.post("/visit-plans")
async def rencana_tambah(payload: RencanaIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "customer", "update")
    ctx = await entity_ctx(request)
    sales = await kr.sales_dituju(actor, payload.sales_id, list(ctx.allowed_entity_ids))
    rows = await kr.tambah(actor, sales, ctx.active_entity_id, payload)
    await audit(actor["name"], "visit_plan_added", "visit_plan", rows[0]["id"],
                {"sales": sales.get("name"), "date": rows[0]["date"], "toko": [r["customer_name"] for r in rows]},
                scope_entity_id=ctx.active_entity_id)
    return {"rows": rows}


@router.post("/visit-plans/order")
async def rencana_urutkan(payload: UrutanIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "customer", "update")
    ctx = await entity_ctx(request)
    sales = await kr.sales_dituju(actor, payload.sales_id, list(ctx.allowed_entity_ids))
    await kr.urutkan(sales["id"], payload.date, payload.ids)
    return {"ok": True}


@router.get("/visit-plans/suggestions")
async def rencana_usulan(request: Request, week: str = "", sales_id: str = "") -> Dict[str, Any]:
    actor = await require_permission(request, "customer", "view")
    pt = await _pt(request)
    return await usulan(await kr.sales_dituju(actor, sales_id, pt), kr.senin(week), pt)


@router.get("/visit-plans/team")
async def rencana_tim(request: Request, week: str = "", entity_id: Optional[str] = None) -> Dict[str, Any]:
    actor = await require_permission(request, "customer", "view")
    return await kr.tim(actor, kr.senin(week), await _pt(request, entity_id))


async def _rencana(request: Request, actor: Dict[str, Any], plan_id: str) -> Dict[str, Any]:
    pt = list((await entity_ctx(request)).allowed_entity_ids)
    return await kr.ambil(actor, plan_id, {"entity_id": {"$in": pt}})


@router.patch("/visit-plans/{plan_id}")
async def rencana_ubah(plan_id: str, payload: RencanaUbah, request: Request) -> Dict[str, Any]:
    # tanpa-pagar: `_rencana` menyaring PT penugasan dan cakupan pemiliknya
    actor = await require_permission(request, "customer", "update")
    return await kr.ubah(actor, await _rencana(request, actor, plan_id), payload)


@router.delete("/visit-plans/{plan_id}")
async def rencana_batal(plan_id: str, request: Request) -> Dict[str, Any]:
    # tanpa-pagar: `_rencana` menyaring PT penugasan dan cakupan pemiliknya
    actor = await require_permission(request, "customer", "update")
    d = await _rencana(request, actor, plan_id)
    await kr.batal(d)
    await audit(actor["name"], "visit_plan_cancelled", "visit_plan", plan_id,
                {"date": d["date"], "toko": d["customer_name"]}, scope_entity_id=d["entity_id"])
    return {"ok": True}


# ── Daftar kunjungan (milik sendiri / tim / semua) ──────────────────────────────────────────────────────────────────
@router.get("/sales-visits")
async def daftar_kunjungan(request: Request, date_from: str = "", date_to: str = "", sales_id: str = "", status: str = "",
                           outcome: str = "", customer_id: str = "", entity_id: Optional[str] = None) -> Dict[str, Any]:
    actor = await require_permission(request, "customer", "view")
    q: Dict[str, Any] = {k: v for k, v in (("status", status), ("outcome", outcome), ("customer_id", customer_id)) if v}
    rentang = {k: v for k, v in (("$gte", date_from), ("$lte", date_to)) if v}
    if rentang:
        q["date"] = rentang
    q = merge_query(resolve_list_scope("hr_visits", q, await entity_ctx(request), entity_id),
                    await kj.klausa_sales(await _pemilik(actor, sales_id)))
    page, page_size, cari, sort_raw = get_page_params(request)
    if cari:
        q = merge_query(q, build_search(cari, ["customer_name", "employee_name", "notes"]))
    field, arah = parse_sort(sort_raw, ("created_at", "date", "customer_name", "employee_name", "duration_min"))
    items, total = await fetch_page(db.hr_visits, q, page, page_size, sort_field=field, sort_dir=arah)
    return {**envelope([kj.tampil(v) for v in items], total, page, page_size), "summary": await kj.ringkas(q)}


@router.get("/sales-visits/{visit_id}")
async def satu_kunjungan(visit_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "customer", "view")
    v = await db.hr_visits.find_one({"id": visit_id}, {"_id": 0})
    await guard_doc(request, "hr_visits", v, strict=False, not_found="Kunjungan tidak ditemukan.")
    if not await owns(actor, await kj.akun_kunjungan(v)):
        raise HTTPException(status_code=403, detail="Kunjungan ini di luar cakupan Anda.")
    return kj.tampil(v)


# ── Tindak lanjut ───────────────────────────────────────────────────────────────────────────────────────────────────
@router.get("/follow-ups")
async def tindak_lanjut_daftar(request: Request, sales_id: str = "", done: bool = False,
                               entity_id: Optional[str] = None) -> Dict[str, Any]:
    actor = await require_permission(request, "customer", "view")
    q = {"entity_id": {"$in": await _pt(request, entity_id)}, **tl.klausa_pemilik(await _pemilik(actor, sales_id))}
    return await tl.daftar(q, selesai=done)


@router.post("/follow-ups")
async def tindak_lanjut_buat(payload: TindakLanjutIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "customer", "update")
    tgl = tl.tanggal_isian(payload.date)
    cus = await kj.toko_pelaku(payload.customer_id, actor) if payload.customer_id else None
    lead = await kj.prospek_pelaku(payload.lead_id, actor) if payload.lead_id else None
    if not cus and not lead:
        raise HTTPException(status_code=400, detail="Pilih toko atau prospek yang akan ditindaklanjuti.")
    ent = (await entity_ctx(request)).active_entity_id
    d = await tl.buat(tgl=tgl, catatan=payload.note.strip() or "Hubungi lagi", actor=actor, customer=cus, lead=lead,
                      entity_id=(cus or lead or {}).get("entity_id") or ent)
    await audit(actor["name"], "follow_up_created", "crm_interaction", d["id"], {"date": tgl, "note": d["notes"]}, scope_entity_id=d["entity_id"])
    return tl.tampil(d)


async def _satu(request: Request, actor: Dict[str, Any], fid: str) -> Dict[str, Any]:
    d = await db[tl.KOL].find_one({"id": fid, "follow_up_date": {"$nin": tl.KOSONG}}, {"_id": 0})
    await guard_doc(request, tl.KOL, d, strict=False, not_found="Tindak lanjut tidak ditemukan.")
    if not await owns(actor, tl.pemilik(d)):
        raise HTTPException(status_code=403, detail="Tindak lanjut ini bukan milik Anda.")
    if d.get("follow_up_done_at"):
        raise HTTPException(status_code=409, detail="Tindak lanjut ini sudah selesai.")
    return d


@router.post("/follow-ups/{follow_up_id}/done")
async def tindak_lanjut_selesai(follow_up_id: str, payload: CatatanIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "customer", "update")
    d = await _satu(request, actor, follow_up_id)
    if not await tl.selesaikan([d["id"]], actor, payload.note):
        raise HTTPException(status_code=409, detail="Tindak lanjut ini sudah selesai.")
    await tl.sentuh_prospek(d.get("lead_id") or "")
    await audit(actor["name"], "follow_up_done", "crm_interaction", d["id"], {"note": payload.note}, scope_entity_id=d["entity_id"])
    return tl.tampil(await db[tl.KOL].find_one({"id": d["id"]}, {"_id": 0}))


@router.post("/follow-ups/{follow_up_id}/reschedule")
async def tindak_lanjut_ubah(follow_up_id: str, payload: TanggalIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "customer", "update")
    tgl = tl.tanggal_isian(payload.date)
    d = await tl.ubah_tanggal(await _satu(request, actor, follow_up_id), tgl, payload.note, actor)
    await tl.sentuh_prospek(d.get("lead_id") or "")
    return tl.tampil(d)
