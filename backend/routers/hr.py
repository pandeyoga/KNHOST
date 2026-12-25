"""HRD router (FASE H0) — Employee Master, Org Units, HR Settings, ESS.

Koleksi kanonik: `hr_employees` (emp_), `hr_org_units` (orgu_) — entity-scoped.
Config statutory: `system_settings` scope='hr'. Lihat ENTITY_REGISTRY.md + memory/PLAN_HRD.md.

RBAC modul `hr`: view | create | update | delete | view_pii | manage_org | manage_settings.
ESS `/hr/employees/me` hanya butuh autentikasi (karyawan lihat data SENDIRI penuh).
"""
from datetime import datetime
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, HTTPException, Request
from pymongo import ReturnDocument

from db import db
from dependencies import require_permission, current_user, audit
from core_utils import new_id, now_iso, safe_doc
from pagination import get_page_params, is_paged, paginate_list
from entity_scope import entity_ctx, resolve_list_scope, assert_entity_access
from schemas import GenericPatch
from schemas_hr import HrOrgUnitCreate, HrEmployeeCreate, HrSettingsUpdate
from services import master_status, simpan_usang
from services import hr_service
from services.text_normalize import nama_orang
from services.wilayah_service import normalize_location, LOCATION_KEYS

router = APIRouter(prefix="/api")

EMP_UPDATE_FIELDS = {
    "name", "nik", "user_id", "dob", "gender", "phone", "email", "address", "city",
    "country", "country_code", "province", "province_code", "city_code", "district", "district_code", "postal_code",
    "department_id", "position_id", "shift_id", "device_user_id",
    "employment_type", "join_date", "status", "separation_date",
    "npwp", "ptkp_status", "bpjs_kes_enabled", "bpjs_kes_no", "bpjs_tk_enabled",
    "bpjs_tk_no", "jkk_risk_class", "bank_name", "bank_acc_no", "bank_acc_name",
    "photo_url",
}
# PY-T2 (PY-09) — gaji pokok, tunjangan, dan PT kini nilai turunan riwayat bertanggal berlaku (`hr_compensation_service`):
# PATCH master menolaknya; perubahan lewat Riwayat Kompensasi / Penugasan PT di kartu karyawan.
EMP_HISTORY_FIELDS = ("base_salary", "allowances", "entity_id")
EMP_HISTORY_MSG = "Gaji dan penugasan PT diubah lewat Riwayat Kompensasi di kartu karyawan."
ORG_UPDATE_FIELDS = {"name", "code", "unit_type", "parent_id", "head_employee_id",
                     "description", "entity_id", "status"}


async def _can_view_pii(request: Request) -> bool:
    """True bila user punya permission hr.view_pii (tanpa raise)."""
    try:
        await require_permission(request, "hr", "view_pii")
        return True
    except HTTPException:
        return False


# ─── Org Units ───────────────────────────────────────────────────────────────

async def _next_org_code(unit_type: str) -> str:
    prefix = "DEPT-" if unit_type == "department" else "POS-"
    n = await db.hr_org_units.count_documents({"unit_type": unit_type})
    return f"{prefix}{n + 1:03d}"


@router.get("/hr/org-units")
async def list_org_units(request: Request, entity_id: str = None,
                         unit_type: str = None, status: str = None) -> List[Dict[str, Any]]:
    """Daftar unit organisasi (flat) — scoped entitas."""
    await require_permission(request, "hr", "view")
    ctx = await entity_ctx(request)
    query: Dict[str, Any] = {}
    if unit_type:
        query["unit_type"] = unit_type
    if status:
        query["status"] = status
    query = resolve_list_scope("hr_org_units", query, ctx, entity_id)
    rows = await db.hr_org_units.find(query, {"_id": 0}).sort("name", 1).to_list(2000)
    # enrich parent_name
    by_id = {u["id"]: u for u in rows}
    for u in rows:
        parent = by_id.get(u.get("parent_id"))
        u["parent_name"] = parent["name"] if parent else ""
    return rows


@router.get("/hr/org-units/tree")
async def org_units_tree(request: Request, entity_id: str = None) -> List[Dict[str, Any]]:
    """Hierarki organisasi (department > position) untuk entitas."""
    await require_permission(request, "hr", "view")
    ctx = await entity_ctx(request)
    query = resolve_list_scope("hr_org_units", {"status": "active"}, ctx, entity_id)
    rows = await db.hr_org_units.find(query, {"_id": 0}).to_list(2000)
    # hitung jumlah karyawan per unit (department/position)
    emp_q = resolve_list_scope("hr_employees", {"status": {"$ne": "resigned"}}, ctx, entity_id)
    emps = await db.hr_employees.find(emp_q, {"_id": 0, "department_id": 1, "position_id": 1}).to_list(5000)
    counts: Dict[str, int] = {}
    for e in emps:
        for key in (e.get("department_id"), e.get("position_id")):
            if key:
                counts[key] = counts.get(key, 0) + 1
    for u in rows:
        u["employee_count"] = counts.get(u["id"], 0)
    return hr_service.build_org_tree(rows)


@router.post("/hr/org-units")
async def create_org_unit(payload: HrOrgUnitCreate, request: Request) -> Dict[str, Any]:
    """Buat unit organisasi (department/position)."""
    actor = await require_permission(request, "hr", "manage_org")
    ctx = await entity_ctx(request)
    if not payload.name.strip():
        raise HTTPException(status_code=400, detail="Nama unit wajib diisi")
    if payload.unit_type not in ("department", "position"):
        raise HTTPException(status_code=400, detail="unit_type harus department atau position")
    if payload.unit_type == "position" and not payload.parent_id:
        raise HTTPException(status_code=400, detail="Jabatan (position) wajib punya departemen induk")
    code = payload.code.strip() or await _next_org_code(payload.unit_type)
    doc = {
        "id": new_id("orgu"),
        "code": code,
        "name": payload.name.strip(),
        "unit_type": payload.unit_type,
        "parent_id": payload.parent_id or "",
        "head_employee_id": payload.head_employee_id or "",
        "description": payload.description or "",
        "status": "active",
        "created_by": actor["name"],
        "created_at": now_iso(),
        "updated_at": now_iso(),
    }
    doc["entity_id"] = payload.entity_id or ctx.active_entity_id
    await db.hr_org_units.insert_one(doc)
    await audit(actor["name"], "hr_org_unit_created", "hr_org_unit", doc["id"],
                {"code": code, "name": doc["name"], "unit_type": doc["unit_type"]})
    return safe_doc(doc)


@router.patch("/hr/org-units/{unit_id}")
async def update_org_unit(unit_id: str, payload: GenericPatch, request: Request) -> Dict[str, Any]:
    """Update unit organisasi (whitelist field)."""
    actor = await require_permission(request, "hr", "manage_org")
    ctx = await entity_ctx(request)
    unit = safe_doc(await db.hr_org_units.find_one({"id": unit_id}, {"_id": 0}))
    if not unit:
        raise HTTPException(status_code=404, detail="Unit organisasi tidak ditemukan")
    assert_entity_access(unit, "hr_org_units", ctx)
    updates = {k: v for k, v in (payload.data or {}).items() if k in ORG_UPDATE_FIELDS}
    await master_status.periksa("hr_org_units", updates, unit_id)
    if not updates:
        raise HTTPException(status_code=400, detail="Tidak ada field valid untuk diupdate")
    updates["updated_at"] = now_iso()
    updated = await db.hr_org_units.find_one_and_update(
        {"id": unit_id}, {"$set": updates},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    await audit(actor["name"], "hr_org_unit_updated", "hr_org_unit", unit_id, updates)
    return safe_doc(updated)


@router.delete("/hr/org-units/{unit_id}")
async def deactivate_org_unit(unit_id: str, request: Request) -> Dict[str, Any]:
    """Nonaktifkan unit organisasi (soft delete). Tolak bila masih punya anak/karyawan aktif."""
    actor = await require_permission(request, "hr", "manage_org")
    ctx = await entity_ctx(request)
    unit = safe_doc(await db.hr_org_units.find_one({"id": unit_id}, {"_id": 0}))
    if not unit:
        raise HTTPException(status_code=404, detail="Unit organisasi tidak ditemukan")
    assert_entity_access(unit, "hr_org_units", ctx)
    child = await db.hr_org_units.count_documents(
        {"parent_id": unit_id, "status": "active"})
    if child:
        raise HTTPException(status_code=400, detail="Unit masih memiliki sub-unit aktif. Pindahkan/nonaktifkan dulu.")
    emp = await db.hr_employees.count_documents(
        {"$or": [{"department_id": unit_id}, {"position_id": unit_id}], "status": {"$ne": "resigned"}})
    if emp:
        raise HTTPException(status_code=400, detail="Masih ada karyawan aktif pada unit ini.")
    updated = await db.hr_org_units.find_one_and_update(
        {"id": unit_id}, {"$set": {"status": "inactive", "updated_at": now_iso()}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    await audit(actor["name"], "hr_org_unit_deactivated", "hr_org_unit", unit_id, {})
    return safe_doc(updated)


# ─── Employees ───────────────────────────────────────────────────────────────

@router.get("/hr/employees")
async def list_employees(request: Request, entity_id: str = None, department_id: str = None,
                         status: str = None, search: str = None) -> Any:
    """Daftar karyawan (scoped entitas). PII diredaksi tanpa hr.view_pii.

    G7-L5 — dengan `page`: satu halaman urut nama, `q`, dan `counts` per status. Pencarian halaman berjalan di atas baris
    sesudah penyembunyian menurut izin."""
    await require_permission(request, "hr", "view")
    ctx = await entity_ctx(request)
    query: Dict[str, Any] = {}
    if department_id:
        query["department_id"] = department_id
    halaman = is_paged(request)
    if status and not halaman:
        query["status"] = status
    query = resolve_list_scope("hr_employees", query, ctx, entity_id)
    rows = await db.hr_employees.find(query, {"_id": 0}).sort("created_at", -1).to_list(2000)
    omap = await hr_service.org_unit_map(ctx.allowed_entity_ids)
    umap = await hr_service.user_map([r.get("user_id") for r in rows])
    can_pii = await _can_view_pii(request)
    out: List[Dict[str, Any]] = []
    for r in rows:
        e = hr_service.enrich_employee(r, omap, umap)
        if not can_pii:
            e = hr_service.redact_employee_pii(e)
        out.append(e)
    kolom_cari = ("name", "code", "nik", "phone", "email")   # dicari sesudah penyembunyian menurut izin
    if search:
        out = [e for e in out if any(search.lower() in str(e.get(k) or "").lower() for k in kolom_cari)]
    if not halaman:
        return out
    page, page_size, q, _ = get_page_params(request)
    if q:
        kata = q.lower()
        out = [e for e in out if any(kata in str(e.get(k) or "").lower()
                                     for k in (*kolom_cari, "position_name", "department_name"))]
    counts: Dict[str, int] = {}
    for e in out:
        counts[e.get("status") or "active"] = counts.get(e.get("status") or "active", 0) + 1
    if status:
        out = [e for e in out if (e.get("status") or "active") == status]
    out.sort(key=lambda e: str(e.get("name") or "").lower())
    return {**paginate_list(out, page, page_size), "counts": counts}


@router.get("/hr/summary")
async def hr_summary(request: Request, entity_id: str = None) -> Dict[str, Any]:
    """Ringkasan SDM: headcount, status, tipe kerja, akun ter-link, jumlah unit org."""
    await require_permission(request, "hr", "view")
    ctx = await entity_ctx(request)
    q = resolve_list_scope("hr_employees", {}, ctx, entity_id)
    rows = await db.hr_employees.find(
        q, {"_id": 0, "status": 1, "employment_type": 1, "user_id": 1}).to_list(5000)
    by_status: Dict[str, int] = {}
    by_type: Dict[str, int] = {}
    linked = 0
    for r in rows:
        by_status[r.get("status", "")] = by_status.get(r.get("status", ""), 0) + 1
        by_type[r.get("employment_type", "")] = by_type.get(r.get("employment_type", ""), 0) + 1
        if r.get("user_id"):
            linked += 1
    org_q = resolve_list_scope("hr_org_units", {"status": "active"}, ctx, entity_id)
    org_count = await db.hr_org_units.count_documents(org_q)
    dept_count = await db.hr_org_units.count_documents({**org_q, "unit_type": "department"})
    return {
        "total_employees": len(rows),
        "active": by_status.get("active", 0),
        "by_status": by_status,
        "by_type": by_type,
        "linked_accounts": linked,
        "org_units": org_count,
        "departments": dept_count,
    }


@router.get("/hr/employees/me")
async def my_employee(request: Request) -> Dict[str, Any]:
    """ESS — profil karyawan milik user login (data SENDIRI penuh, tanpa redaksi)."""
    user = await current_user(request)
    emp = safe_doc(await db.hr_employees.find_one({"user_id": user["id"]}, {"_id": 0}))
    if not emp:
        raise HTTPException(status_code=404, detail="Profil karyawan belum tersedia untuk akun Anda")
    omap = await hr_service.org_unit_map([emp.get("entity_id")])
    umap = {user["id"]: user}
    return hr_service.enrich_employee(emp, omap, umap)


@router.post("/hr/employees")
async def create_employee(payload: HrEmployeeCreate, request: Request) -> Dict[str, Any]:
    """Buat master karyawan baru."""
    actor = await require_permission(request, "hr", "create")
    ctx = await entity_ctx(request)
    if not payload.name.strip():
        raise HTTPException(status_code=400, detail="Nama karyawan wajib diisi")
    await master_status.periksa("hr_employees", {"status": payload.status})
    # 1 akun login hanya boleh ter-link ke 1 karyawan.
    if payload.user_id:
        dup = await db.hr_employees.find_one({"user_id": payload.user_id}, {"_id": 0, "id": 1})
        if dup:
            raise HTTPException(status_code=409, detail="Akun user ini sudah terhubung ke karyawan lain")
    code = await hr_service.next_employee_code(payload.entity_id or ctx.active_entity_id)   # KP-T5 — PT karyawan
    # FASE G-0 — `hr.feature_toggles.npwp_required` DULU tidak dibaca kode mana pun.
    # Sekarang benar-benar mewajibkan NPWP saat pendaftaran karyawan bila toggle aktif.
    from services.config_resolver import value_of as _cfg_value
    if bool(await _cfg_value("hr.feature_toggles.npwp_required")) and not (payload.npwp or "").strip():
        raise HTTPException(
            status_code=400,
            detail=("NPWP wajib diisi (Pengaturan → SDM & Penggajian → 'Wajibkan NPWP "
                    "karyawan' aktif)."))
    doc = {
        "id": new_id("emp"),
        "code": code,
        "name": nama_orang(payload.name),   # K-1 — EYD otomatis (satu pintu)
        "nik": payload.nik.strip(),
        "user_id": payload.user_id or "",
        "dob": payload.dob or "",
        "gender": payload.gender or "",
        "phone": payload.phone or "",
        "email": payload.email or "",
        "address": payload.address or "",
        "city": payload.city or "",
        **normalize_location(payload.model_dump()),
        "department_id": payload.department_id or "",
        "position_id": payload.position_id or "",
        "shift_id": payload.shift_id or "",
        "device_user_id": (payload.device_user_id or "").strip(),
        "employment_type": payload.employment_type or "tetap",
        "join_date": payload.join_date or "",
        "status": payload.status or "active",
        "npwp": payload.npwp or "",
        "ptkp_status": payload.ptkp_status or "TK0",
        "bpjs_kes_enabled": bool(payload.bpjs_kes_enabled),
        "bpjs_kes_no": payload.bpjs_kes_no or "",
        "bpjs_tk_enabled": bool(payload.bpjs_tk_enabled),
        "bpjs_tk_no": payload.bpjs_tk_no or "",
        "jkk_risk_class": payload.jkk_risk_class or "",
        "bank_name": payload.bank_name or "",
        "bank_acc_no": payload.bank_acc_no or "",
        "bank_acc_name": payload.bank_acc_name or "",
        "base_salary": round(float(payload.base_salary or 0), 2),
        "allowances": [a.model_dump() for a in (payload.allowances or [])],
        "photo_url": payload.photo_url or "",
        "created_by": payload.created_by or actor["name"],
        "created_at": now_iso(),
        "updated_at": now_iso(),
    }
    doc["entity_id"] = payload.entity_id or ctx.active_entity_id
    await db.hr_employees.insert_one(doc)
    # PY-T2 — baris kompensasi + penugasan PT pertama (`approved`), berlaku sejak tanggal masuk (kosong → hari ini WIB).
    # Gagal → karyawan & baris yang sempat lahir dihapus (kompensasi; satu permintaan = satu karyawan utuh).
    from services import hr_compensation_service as _hc
    try:
        mulai = _hc.check_date(doc["join_date"]) if doc["join_date"] else _hc.today()
    except ValueError:
        mulai = _hc.today()
    try:
        await _hc.initial_rows(doc, actor, source="manual", effective_from=mulai)
    except Exception:
        await _hc.remove_rows(doc["id"])
        await db.hr_employees.delete_one({"id": doc["id"]})
        raise
    await audit(actor["name"], "hr_employee_created", "hr_employee", doc["id"],
                {"code": code, "name": doc["name"]})
    return safe_doc(doc)


@router.get("/hr/employees/{employee_id}")
async def get_employee(employee_id: str, request: Request) -> Dict[str, Any]:
    """Detail karyawan. PII diredaksi tanpa hr.view_pii."""
    await require_permission(request, "hr", "view")
    ctx = await entity_ctx(request)
    emp = safe_doc(await db.hr_employees.find_one({"id": employee_id}, {"_id": 0}))
    if not emp:
        raise HTTPException(status_code=404, detail="Karyawan tidak ditemukan")
    assert_entity_access(emp, "hr_employees", ctx)
    omap = await hr_service.org_unit_map([emp.get("entity_id")])
    umap = await hr_service.user_map([emp.get("user_id")])
    emp = hr_service.enrich_employee(emp, omap, umap)
    if not await _can_view_pii(request):
        emp = hr_service.redact_employee_pii(emp)
    return emp


async def _jawab_karyawan(request: Request, emp: Dict[str, Any]) -> Dict[str, Any]:
    """G1-E — jawaban sesudah ubah/nonaktif mengikuti aturan rincian: gaji & rekening diredaksi tanpa `hr.view_pii`."""
    emp = safe_doc(emp)
    return emp if await _can_view_pii(request) else hr_service.redact_employee_pii(emp)


@router.get("/hr/employees/{employee_id}/360")
async def get_employee_360(employee_id: str, request: Request) -> Dict[str, Any]:
    """Karyawan 360° — profil + ringkasan absensi + cuti + slip gaji + KPI + dokumen.
    PII (gaji/rekening) diredaksi tanpa hr.view_pii."""
    await require_permission(request, "hr", "view")
    ctx = await entity_ctx(request)
    emp = safe_doc(await db.hr_employees.find_one({"id": employee_id}, {"_id": 0}))
    if not emp:
        raise HTTPException(status_code=404, detail="Karyawan tidak ditemukan")
    assert_entity_access(emp, "hr_employees", ctx)
    omap = await hr_service.org_unit_map([emp.get("entity_id")])
    umap = await hr_service.user_map([emp.get("user_id")])
    emp = hr_service.enrich_employee(emp, omap, umap)
    can_pii = await _can_view_pii(request)
    if not can_pii:
        emp = hr_service.redact_employee_pii(emp)

    attendance = await db.hr_attendance.find(
        {"employee_id": employee_id}, {"_id": 0}).sort("date", -1).to_list(120)
    leaves = await db.hr_leave_requests.find(
        {"employee_id": employee_id}, {"_id": 0}).sort("created_at", -1).to_list(100)
    payslips = await db.hr_payslips.find(
        {"employee_id": employee_id}, {"_id": 0}).sort("period", -1).to_list(60)
    # BUGFIX 2026-07-26: sebelumnya membaca `db.hr_kpi_entries` — koleksi yang
    # TIDAK PERNAH ditulis siapa pun (nol penulis di seluruh repo), sehingga panel
    # KPI di profil karyawan SELALU KOSONG. Koleksi sebenarnya = `hr_kpi`
    # (ditulis `services/hr_kpi_service.py:51`, field employee_id/period/score).
    kpis = await db.hr_kpi.find(
        {"employee_id": employee_id}, {"_id": 0}).sort("created_at", -1).to_list(60)

    recent = attendance[:30]
    summ = {"present": 0, "late": 0, "leave": 0, "absent": 0, "total": len(recent)}
    for a in recent:
        st = (a.get("status") or "").lower()
        if st in ("hadir", "present", "wfh", "dinas"):
            summ["present"] += 1
        elif st in ("cuti", "izin", "leave", "sakit"):
            summ["leave"] += 1
        elif st in ("alfa", "absent", "mangkir"):
            summ["absent"] += 1
        if (a.get("late_min") or 0) > 0:
            summ["late"] += 1

    _PAY_PII = {"net", "gross", "base_salary", "allowances", "pph21", "bpjs_emp",
                "bpjs_er", "bpjs_emp_total", "bpjs_er_total", "overtime", "commission",
                "salary_earnings", "bank",
                # PY-T1 — daftar komponen & kolom baru slip juga nominal gaji
                "components", "other_earnings", "other_deductions", "tax_gross", "pph21_month",
                "pph21_month_detail", "pph21_annual", "overtime_events"}
    if not can_pii:
        payslips = [{k: (None if k in _PAY_PII else v) for k, v in p.items()} for p in payslips]

    documents: List[Dict[str, Any]] = []
    for p in payslips:
        documents.append({
            "doc_type": "hr_payslip", "label": "Slip Gaji",
            "source_id": p.get("id"), "number": p.get("number") or p.get("period"),
            "date": p.get("created_at"), "status": p.get("status"),
            "amount": p.get("net"), "period": p.get("period"),
        })

    emp["attendance"] = attendance[:60]
    emp["attendance_summary"] = summ
    emp["leave_requests"] = leaves
    emp["payslips"] = payslips
    emp["kpi_entries"] = kpis
    emp["documents"] = documents
    emp["can_view_pii"] = can_pii
    return emp


@router.patch("/hr/employees/{employee_id}")
async def update_employee(employee_id: str, payload: GenericPatch, request: Request,
                          dilihat: Optional[Dict[str, Any]] = Depends(simpan_usang.penanda)) -> Dict[str, Any]:
    """Update field karyawan (whitelist)."""
    actor = await require_permission(request, "hr", "update")
    ctx = await entity_ctx(request)
    emp = safe_doc(await db.hr_employees.find_one({"id": employee_id}, {"_id": 0}))
    if not emp:
        raise HTTPException(status_code=404, detail="Karyawan tidak ditemukan")
    assert_entity_access(emp, "hr_employees", ctx)
    if any(k in (payload.data or {}) for k in EMP_HISTORY_FIELDS):
        raise HTTPException(status_code=400, detail=EMP_HISTORY_MSG)
    updates = {k: v for k, v in (payload.data or {}).items() if k in EMP_UPDATE_FIELDS}
    tertutup = () if await _can_view_pii(request) else hr_service.PII_FIELDS
    if tertutup:
        updates = hr_service.tanpa_isian_tersembunyi(updates)
    if updates:   # P1-C — isian yang tidak dilihat penyimpannya tidak dibandingkan dan nilainya tidak pernah disebut
        updates = await simpan_usang.periksa(emp, updates, dilihat, uang=("bank_name", "bank_acc_no", "bank_acc_name"), tertutup=tertutup)
        if not updates:
            return await _jawab_karyawan(request, emp)
    await master_status.periksa("hr_employees", updates, employee_id)
    if any(k in updates for k in LOCATION_KEYS):
        updates.update(normalize_location({**{k: emp.get(k, "") for k in LOCATION_KEYS}, **{k: v for k, v in updates.items() if k in LOCATION_KEYS}}))
    if not updates:
        raise HTTPException(status_code=400, detail="Tidak ada field valid untuk diupdate")
    if "user_id" in updates and updates["user_id"]:
        dup = await db.hr_employees.find_one(
            {"user_id": updates["user_id"], "id": {"$ne": employee_id}}, {"_id": 0, "id": 1})
        if dup:
            raise HTTPException(status_code=409, detail="Akun user ini sudah terhubung ke karyawan lain")
    _apply_separation(emp, updates)
    updates["updated_at"] = now_iso()
    updated = await simpan_usang.tulis_isian("hr_employees", emp, updates, tertutup=tertutup)
    await audit(actor["name"], "hr_employee_updated", "hr_employee", employee_id,
                {k: v for k, v in updates.items() if k not in hr_service.PII_FIELDS},
                before={k: emp.get(k) for k in updates if k not in hr_service.PII_FIELDS},
                masked_fields=[k for k in updates
                               if k in hr_service.PII_FIELDS and emp.get(k) != updates[k]])
    return await _jawab_karyawan(request, updated)


@router.delete("/hr/employees/{employee_id}")
async def deactivate_employee(employee_id: str, request: Request) -> Dict[str, Any]:
    """Nonaktifkan karyawan (soft delete → status resigned)."""
    actor = await require_permission(request, "hr", "delete")
    ctx = await entity_ctx(request)
    emp = safe_doc(await db.hr_employees.find_one({"id": employee_id}, {"_id": 0}))
    if not emp:
        raise HTTPException(status_code=404, detail="Karyawan tidak ditemukan")
    assert_entity_access(emp, "hr_employees", ctx)
    sep = {"status": "resigned"}
    _apply_separation(emp, sep)
    updated = await db.hr_employees.find_one_and_update(
        {"id": employee_id}, {"$set": {**sep, "updated_at": now_iso()}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    await audit(actor["name"], "hr_employee_deactivated", "hr_employee", employee_id,
                sep, before={"status": emp.get("status"), "separation_date": emp.get("separation_date")})
    return await _jawab_karyawan(request, updated)


def _apply_separation(emp: Dict[str, Any], updates: Dict[str, Any]) -> None:
    """G3 D4-HR-02 — tanggal keluar RESMI. Aktif→nonaktif: isi `separation_date` (input HR, atau
    `end_date` yang ada, atau hari ini WIB). Edit profil tidak mengubahnya. Rehire (nonaktif→aktif):
    tanggal lama dipindah ke `separation_history`, `separation_date` dikosongkan."""
    import re as _re
    from services.analytics_time import now_wib
    sd = updates.get("separation_date")
    if sd not in (None, ""):
        if not _re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(sd)):
            raise HTTPException(status_code=400, detail="Tanggal keluar harus YYYY-MM-DD")
        try:
            datetime.strptime(str(sd), "%Y-%m-%d")
        except ValueError:
            raise HTTPException(status_code=400, detail="Tanggal keluar tidak valid")
    was_active = (emp.get("status") or "active") == "active"
    new_status = updates.get("status", emp.get("status") or "active")
    if was_active and new_status != "active" and not sd:
        updates["separation_date"] = str(emp.get("separation_date") or emp.get("end_date") or "")[:10] \
            or now_wib().strftime("%Y-%m-%d")
    elif not was_active and new_status == "active":
        old = emp.get("separation_date")
        if old:
            updates["separation_history"] = [*(emp.get("separation_history") or []),
                                             {"separation_date": old, "rehired_at": now_iso()}]
        updates["separation_date"] = ""
    elif "separation_date" in updates and sd in (None, ""):
        updates.pop("separation_date")


# ─── HR Settings (config statutory; system_settings scope='hr') ───────────────

@router.get("/hr/settings")
async def read_hr_settings(request: Request) -> Dict[str, Any]:
    """Baca config HR/Payroll YANG BERLAKU untuk badan usaha aktif.

    FASE E-4 (E4.5) — nilai global ditimpa override badan usaha bila ada; daftar
    kunci yang ditimpa dikembalikan pada `entity_overrides` supaya layar bisa
    menandai mana yang "Global" dan mana "Badan usaha ini".
    """
    await require_permission(request, "hr", "view")
    ctx = await entity_ctx(request)
    return await hr_service.get_hr_settings(ctx.active_entity_id)


@router.put("/hr/settings")
async def update_hr_settings(payload: HrSettingsUpdate, request: Request) -> Dict[str, Any]:
    """Update config HR (partial). Hanya hr.manage_settings (admin)."""
    actor = await require_permission(request, "hr", "manage_settings")
    # G3-B (4d) — tarif BPJS, kelas JKK, dan PTKP adalah pengaturan BERTANGGAL: nilai baru wajib bertanggal berlaku
    # (Pusat Pengaturan), supaya slip periode sebelumnya tidak berubah. Jalur lama ini menimpa dokumen tanpa tanggal
    # (dan untuk PTKP sejak PK-46 tidak dibaca mesin sama sekali), jadi ditolak.
    ditolak = [f for f in ("bpjs", "jkk_classes", "ptkp_table") if getattr(payload, f, None) is not None]
    if ditolak:
        raise HTTPException(status_code=400, detail=(
            "Tarif BPJS, kelas JKK, dan PTKP diubah di Pusat Pengaturan › SDM (dengan tanggal berlaku), "
            "supaya slip periode sebelumnya tidak ikut berubah."))
    data: Dict[str, Any] = {"updated_at": now_iso()}
    for field in ("ter_enabled", "feature_toggles", "employment_types", "payroll_commission_mode"):
        val = getattr(payload, field, None)
        if val is not None:
            data[field] = val
    existing = await db.system_settings.find_one({"scope": "hr"}, {"_id": 0})
    if existing:
        await db.system_settings.find_one_and_update(
            {"scope": "hr"}, {"$set": data},
            projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    else:
        doc = {"id": new_id("set"), "scope": "hr", "created_at": now_iso(), **data}
        await db.system_settings.insert_one(doc)
    await audit(actor["name"], "hr_settings_updated", "system_settings", "hr", data,
                before={k: (existing or {}).get(k) for k in data})
    return await hr_service.get_hr_settings()
