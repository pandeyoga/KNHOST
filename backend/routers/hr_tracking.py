"""HRD H2 router — Field Tracking + Visits (Kunjungan).

Koleksi kanonik (entity-scoped): hr_field_tracks (trk_), hr_visits (visit_).
RBAC: baca peta/kunjungan = hr.view (admin+manager). Push posisi + check-in/out =
autentikasi + karyawan ter-link (lihat/ubah data SENDIRI). Lihat memory/PLAN_HRD.md §H2.
"""
import re
import logging
from datetime import datetime, timezone, timedelta
from typing import Any, Dict, List

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import Response

from db import db
from dependencies import require_any_permission, require_permission, current_user, audit
from core_utils import safe_doc
from entity_scope import entity_ctx, guard_doc, resolve_list_scope
from pagination import is_paged, get_page_params, fetch_page, envelope
from schemas_hr_tracking import PositionInput, VisitCheckIn, VisitCheckOut
from services import kunjungan_service as kj
from services import tracking_service as trk
from services.data_scope import owns
logger = logging.getLogger(__name__)


router = APIRouter(prefix="/api")
WIB = timezone(timedelta(hours=7))


def _wib_today() -> str:
    return datetime.now(WIB).date().isoformat()


async def _emp_for_user(request: Request) -> Dict[str, Any]:
    user = await current_user(request)
    emp = safe_doc(await db.hr_employees.find_one({"user_id": user["id"]}, {"_id": 0}))
    if not emp:
        raise HTTPException(status_code=404, detail="Profil karyawan belum tersedia untuk akun Anda")
    return emp


# ════════════ FIELD TRACKS ═════════════════════════════════════════
async def _latest_positions(scope_q: Dict[str, Any]) -> List[Dict[str, Any]]:
    pipeline = [
        {"$match": scope_q},
        {"$sort": {"ts": -1}},
        {"$group": {"_id": "$employee_id", "doc": {"$first": "$$ROOT"}}},
    ]
    out = []
    async for row in db.hr_field_tracks.aggregate(pipeline):
        d = safe_doc(row["doc"])
        d.pop("_id", None)
        d["online"] = trk.is_online(d.get("ts", ""))
        out.append(d)
    out.sort(key=lambda x: (not x["online"], x.get("employee_name", "")))
    return out


@router.get("/hr/field-tracks/latest")
async def latest_tracks(request: Request, entity_id: str = None) -> List[Dict[str, Any]]:
    """Posisi terkini per karyawan lapangan (Live Map manager + fallback polling)."""
    await require_permission(request, "hr", "view")
    ctx = await entity_ctx(request)
    scope_q = resolve_list_scope("hr_field_tracks", {}, ctx, entity_id)
    return await _latest_positions(scope_q)


@router.get("/hr/field-tracks")
async def track_history(request: Request, employee_id: str, date: str = None,
                        entity_id: str = None):
    """Breadcrumb (jejak) seorang karyawan pada tanggal tertentu (default hari ini).
    T-03 Lapis 4 — opt-in paginasi (`?page=&page_size=`) → envelope; tanpa param → array."""
    await require_permission(request, "hr", "view")
    ctx = await entity_ctx(request)
    day = date or _wib_today()
    q = {"employee_id": employee_id, "ts": {"$gte": f"{day}T00:00:00", "$lte": f"{day}T23:59:59.999999+07:00"}}
    q = resolve_list_scope("hr_field_tracks", q, ctx, entity_id)
    if is_paged(request):
        page, page_size, _, _ = get_page_params(request, default_size=200, max_size=1000)
        items, total = await fetch_page(db.hr_field_tracks, q, page, page_size, sort_field="ts", sort_dir=1)
        return envelope(items, total, page, page_size)
    rows = await db.hr_field_tracks.find(q, {"_id": 0}).sort("ts", 1).to_list(5000)
    return rows


@router.post("/hr/field-tracks")
async def push_track(payload: PositionInput, request: Request) -> Dict[str, Any]:
    """Push posisi via REST (fallback bila WS tak tersedia). Hanya untuk diri sendiri."""
    emp = await _emp_for_user(request)
    pos = await trk.store_track(emp, payload.lat, payload.lon,
                                payload.accuracy, payload.battery, source="rest")
    return pos


# ════════════ VISITS (KUNJUNGAN) ═══════════════════════════════════
@router.get("/hr/visits")
async def list_visits(request: Request, entity_id: str = None, date_from: str = None,
                      date_to: str = None, employee_id: str = None,
                      status: str = None):
    """Daftar kunjungan (scoped). Default: hari ini bila tanpa rentang.
    T-03 Lapis 4 — opt-in paginasi (`?page=&page_size=`) → envelope; tanpa param → array."""
    await require_permission(request, "hr", "view")
    ctx = await entity_ctx(request)
    q: Dict[str, Any] = {}
    if employee_id:
        q["employee_id"] = employee_id
    if status:
        q["status"] = status
    if date_from or date_to:
        rng: Dict[str, Any] = {}
        if date_from:
            rng["$gte"] = date_from
        if date_to:
            rng["$lte"] = date_to + "~"
        q["date"] = rng
    else:
        q["date"] = _wib_today()
    q = resolve_list_scope("hr_visits", q, ctx, entity_id)
    if is_paged(request):
        page, page_size, _, _ = get_page_params(request, default_size=50)
        items, total = await fetch_page(db.hr_visits, q, page, page_size, sort_field="created_at", sort_dir=-1)
        return envelope([kj.tampil(v) for v in items], total, page, page_size)
    return [kj.tampil(v) for v in await db.hr_visits.find(q, {"_id": 0}).sort("created_at", -1).to_list(3000)]


@router.get("/hr/visits/summary")
async def visits_summary(request: Request, entity_id: str = None, month: str = None) -> Dict[str, Any]:
    """KPI kunjungan per sales untuk satu bulan (YYYY-MM)."""
    await require_permission(request, "hr", "view")
    ctx = await entity_ctx(request)
    month = month or datetime.now(WIB).strftime("%Y-%m")
    q = resolve_list_scope("hr_visits", {"date": {"$regex": f"^{re.escape(month)}"}}, ctx, entity_id)
    rows = await db.hr_visits.find(q, {"_id": 0}).to_list(20000)
    by_emp: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        eid = r.get("employee_id") or ""
        e = by_emp.setdefault(eid, {
            "employee_id": eid, "employee_name": r.get("employee_name", ""),
            "total": 0, "done": 0, "with_order": 0, "total_minutes": 0})
        e["total"] += 1
        if r.get("status") == "done":
            e["done"] += 1
        if r.get("outcome") == "order" or r.get("linked_so_id"):
            e["with_order"] += 1
        e["total_minutes"] += int(r.get("duration_min", 0) or 0)
    rows_out = sorted(by_emp.values(), key=lambda x: -x["total"])
    totals = {"visits": len(rows), "with_order": sum(e["with_order"] for e in rows_out),
              "sales": len(rows_out)}
    return {"month": month, "totals": totals, "rows": rows_out}


@router.get("/hr/visits/me")
async def my_visits(request: Request) -> Dict[str, Any]:
    """ESS — kunjungan hari ini + kunjungan berjalan (ongoing) milik user login."""
    emp = await _emp_for_user(request)
    today = _wib_today()
    ongoing = kj.tampil(await db.hr_visits.find_one(
        {"employee_id": emp["id"], "status": "ongoing"}, {"_id": 0}))
    todays = await db.hr_visits.find(
        {"employee_id": emp["id"], "date": today}, {"_id": 0}).sort("created_at", -1).to_list(100)
    return {"employee": {"id": emp["id"], "name": emp.get("name", "")},
            "ongoing": ongoing, "today": [kj.tampil(v) for v in todays], "count_today": len(todays)}


@router.get("/hr/visits/mine")
async def my_visits_history(request: Request, month: str = None) -> Dict[str, Any]:
    """FASE E-8 (E8.3 · SD4) — **RIWAYAT kunjungan MILIK SENDIRI** + KPI ringkasnya.

    Menu "Kunjungan Sales" terlihat untuk sales, tetapi `/api/hr/visits` memakai izin
    `hr.view` yang TIDAK dimiliki sales — jadi layarnya selalu 403. Dua obat yang salah
    adalah (a) memberi sales `hr.view` (ikut membuka kunjungan seluruh karyawan) atau
    (b) menyembunyikan menunya (sales kehilangan catatan kerjanya sendiri).

    Endpoint ini obat yang benar: **hanya kunjungan milik akun yang login**, tanpa izin
    HR, tanpa data rekan. Pagarnya bukan filter opsional melainkan `employee_id` yang
    diambil dari sesi (`_emp_for_user`), sehingga tidak ada parameter yang bisa
    diputar untuk melihat orang lain.
    """
    emp = await _emp_for_user(request)
    bulan = month or datetime.now(WIB).strftime("%Y-%m")
    rows = await db.hr_visits.find(
        {"employee_id": emp["id"], "date": {"$regex": f"^{re.escape(bulan)}"}},
        {"_id": 0}).sort("created_at", -1).to_list(2000)
    rows = [kj.tampil(r) for r in rows]
    selesai = [r for r in rows if r.get("status") == "done"]
    berbuah = [r for r in rows if r.get("outcome") == "order" or r.get("linked_so_id")]
    menit = sum(int(r.get("duration_min") or 0) for r in rows)
    return {
        "employee": {"id": emp["id"], "name": emp.get("name", "")},
        "month": bulan,
        "totals": {"total": len(rows), "done": len(selesai),
                   "with_order": len(berbuah), "total_minutes": menit,
                   "conversion_percent": (round(100.0 * len(berbuah) / len(rows), 1)
                                          if rows else 0.0)},
        "rows": rows,
    }


async def _kunjungan_saya(request: Request, visit_id: str) -> tuple:
    """(akun, karyawan, kunjungan) — hanya kunjungan milik akun yang masuk."""
    emp = await _emp_for_user(request)
    v = safe_doc(await db.hr_visits.find_one({"id": visit_id}, {"_id": 0}))
    if not v:
        raise HTTPException(status_code=404, detail="Kunjungan tidak ditemukan")
    if v["employee_id"] != emp["id"]:
        raise HTTPException(status_code=403, detail="Bukan kunjungan Anda")
    return await current_user(request), emp, v


@router.post("/hr/visits/check-in")
async def visit_check_in(payload: VisitCheckIn, request: Request) -> Dict[str, Any]:
    """Mulai kunjungan ke toko atau prospek (`services/kunjungan_service.mulai`)."""
    emp = await _emp_for_user(request)
    doc = await kj.mulai(await current_user(request), emp, payload)
    await audit(emp.get("name", ""), "hr_visit_checkin", "hr_visit", doc["id"],
                {"customer": doc["customer_name"], "distance_m": doc["check_in"]["distance_m"], "far": doc["check_in"]["far"]})
    return kj.tampil(doc)


@router.post("/hr/visits/{visit_id}/check-out")
async def visit_check_out(visit_id: str, payload: VisitCheckOut, request: Request) -> Dict[str, Any]:
    """Selesai kunjungan: hasil, dokumen yang terjadi, dan tindak lanjut bertanggal (`services/kunjungan_service.selesai`)."""
    # tanpa-pagar: `_kunjungan_saya` hanya meloloskan kunjungan milik akun yang masuk
    user, emp, cur = await _kunjungan_saya(request, visit_id)
    if cur.get("status") != "ongoing":
        raise HTTPException(status_code=409, detail="Kunjungan sudah selesai.")
    v = await kj.selesai(cur, user, payload, list((await entity_ctx(request)).allowed_entity_ids))
    await audit(emp.get("name", ""), "hr_visit_checkout", "hr_visit", visit_id,
                {"duration_min": v["duration_min"], "outcome": v["outcome"], "follow_up_date": v["follow_up_date"]})
    return kj.tampil(v)


@router.get("/hr/visits/{visit_id}/linkable")
async def visit_linkable(visit_id: str, request: Request) -> Dict[str, Any]:
    """Isi awal form selesai: dokumen toko itu yang dibuat sejak hari kunjungan, dan tindak lanjut yang masih terbuka."""
    # tanpa-pagar: `_kunjungan_saya` hanya meloloskan kunjungan milik akun yang masuk
    user, _, v = await _kunjungan_saya(request, visit_id)
    return {"documents": await kj.dokumen_kunjungan(v, user, list((await entity_ctx(request)).allowed_entity_ids)),
            "follow_ups": await kj.janji_terbuka(v, user)}


@router.post("/hr/visits/{visit_id}/photo")
async def visit_photo_add(visit_id: str, request: Request, file: UploadFile = File(...)) -> Dict[str, Any]:
    # tanpa-pagar: `_kunjungan_saya` hanya meloloskan kunjungan milik akun yang masuk
    _, _, v = await _kunjungan_saya(request, visit_id)
    return kj.tampil(await kj.tambah_foto(v, data=await file.read(), filename=file.filename or "foto.jpg",
                                          content_type=file.content_type or ""))


@router.get("/hr/visits/{visit_id}/photo/{photo_id}")
async def visit_photo(visit_id: str, photo_id: str, request: Request):
    """Foto kunjungan: pemilik kunjungan, sales dalam cakupan data pembaca, atau pemegang izin SDM di PT itu."""
    actor = await require_any_permission(request, [("customer", "view"), ("hr", "view")])
    v = await db.hr_visits.find_one({"id": visit_id}, {"_id": 0})
    if not v:
        raise HTTPException(status_code=404, detail="Kunjungan tidak ditemukan")
    pemilik = await kj.akun_kunjungan(v)
    if pemilik != actor["id"]:
        await guard_doc(request, "hr_visits", v, strict=False)
        if not await owns(actor, pemilik):
            raise HTTPException(status_code=403, detail="Foto kunjungan ini di luar cakupan Anda.")
    foto = next((f for f in v.get("photos") or [] if f["id"] == photo_id), None)
    if not foto:
        raise HTTPException(status_code=404, detail="Foto tidak ditemukan")
    from services import storage_service as st
    try:
        isi = await st.get_object(foto["path"])
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Berkas foto tidak ditemukan")
    data = isi[0] if isinstance(isi, tuple) else isi
    return Response(content=data, media_type=foto.get("content_type") or "image/jpeg", headers=st.TANPA_SIMPAN)
