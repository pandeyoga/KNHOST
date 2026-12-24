"""Router AKUN PENGGUNA (FASE E-2 — akun tertaut badan usaha via HR).

Semua aturan hidup di `services/user_admin_service.py` supaya router tetap tipis
dan tidak ada dua tempat yang memutuskan hal sama (pelajaran dari FASE E-1).

Endpoint:
  GET    /api/users                      daftar + filter + paging + pengayaan (E2.5)
  GET    /api/users/{id}                 satu akun (dengan label badan usaha & HR)
  GET    /api/hr-employees-available     karyawan HR yang belum punya akun (E2.1)
  POST   /api/users                      buat akun (badan usaha dari HR bila tertaut)
  PATCH  /api/users/{id}                 ubah akun (role/entitas → cabut sesi)
  DELETE /api/users/{id}                 NONAKTIFKAN (soft) — bukan hapus
  POST   /api/users/{id}/reactivate      aktifkan kembali
  POST   /api/users/{id}/reset-password  reset password (audit, tanpa bocor)
  POST   /api/users/{id}/revoke-sessions cabut sesi (paksa login ulang)
"""
from typing import Any, Dict, List, Union

from fastapi import APIRouter, HTTPException, Query, Request

from db import db
from dependencies import require_permission, audit
from core_utils import safe_doc
from pagination import search_pattern
from pagination import (build_search, envelope, fetch_page, get_page_params,
                       is_paged, merge_query)
from schemas import GenericPatch, UserCreate, UserResetPasswordBody
from services import user_admin_service as svc
from entity_scope import entity_ctx, resolve_list_scope

router = APIRouter(prefix="/api")


@router.get("/users")
async def list_users(
    request: Request,
    entity_id: str = Query("", description="filter badan usaha (home ATAU diizinkan)"),
    role: str = Query(""),
    status: str = Query(""),
) -> Union[List[Dict[str, Any]], Dict[str, Any]]:
    """E2.5 — daftar akun dengan filter, paging, dan pengayaan.

    Tanpa param `page`/`page_size` tetap mengembalikan array telanjang supaya
    konsumen lama (AdminView, gate kontrak API) tidak patah.
    """
    actor = await require_permission(request, "user", "view")
    page, page_size, q, _sort = get_page_params(request, default_size=25)
    query: Dict[str, Any] = {}
    if entity_id:
        query["$or"] = [{"home_entity_id": entity_id},
                        {"allowed_entity_ids": entity_id}]
    if role:
        query["role"] = role
    if status:
        query["status"] = status
    query = merge_query(query, build_search(q, ["name", "email", "phone"]))

    if is_paged(request):
        rows, total = await fetch_page(
            db.users, query, page, page_size, sort_field="created_at", sort_dir=-1,
            projection={"_id": 0, "password_hash": 0})
        return envelope(await _with_can_manage(actor, await svc.enrich_users(rows)), total, page, page_size)
    rows = await db.users.find(query, {"_id": 0, "password_hash": 0}).sort(
        "created_at", -1).to_list(200)
    return await _with_can_manage(actor, await svc.enrich_users(rows))


async def _with_can_manage(actor: Dict[str, Any], rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """PR-T1 — `can_manage` per akun supaya layar mematikan tombol ubah/reset/nonaktifkan yang akan ditolak server."""
    from services.access_guard import manageable_roles
    allowed = await manageable_roles(actor)
    for r in rows:
        r["can_manage"] = allowed is None or (r.get("role") in allowed)
    return rows


@router.get("/users/manageable-roles")
async def manageable_roles_of_actor(request: Request) -> Dict[str, Any]:
    """PR-T1 — peran yang boleh diberikan/dikelola pelaku. `all: true` = semua (Admin)."""
    actor = await require_permission(request, "user", "view")
    from services.access_guard import manageable_roles
    allowed = await manageable_roles(actor)
    return {"all": allowed is None, "roles": sorted(allowed or [])}


@router.get("/users/count")
async def count_users(request: Request, entity_id: str = Query(""),
                      status: str = Query("")) -> Dict[str, Any]:
    await require_permission(request, "user", "view")
    query: Dict[str, Any] = {}
    if entity_id:
        query["$or"] = [{"home_entity_id": entity_id}, {"allowed_entity_ids": entity_id}]
    if status:
        query["status"] = status
    return {"count": await db.users.count_documents(query)}


@router.get("/hr-employees-available")
async def available_employees(request: Request,
                              entity_id: str = Query(""),
                              q: str = Query(""),
                              limit: int = Query(50, ge=1, le=200)) -> List[Dict[str, Any]]:
    """E2.1 — karyawan HR yang BELUM punya akun (untuk pencarian di formulir akun).

    Dipakai supaya admin memilih karyawan, bukan mengetik ulang nama & badan
    usahanya (sumber utama data tidak sinkron antara HR dan akun).
    `hr_employees` adalah koleksi ter-scope, jadi daftar ini WAJIB lewat
    `resolve_list_scope` — kalau tidak, admin sales satu badan usaha bisa melihat
    daftar karyawan badan usaha lain lewat pintu formulir akun.
    """
    await require_permission(request, "user", "view")
    ctx = await entity_ctx(request)
    base: Dict[str, Any] = {"status": "active",
                            "$or": [{"user_id": ""}, {"user_id": None},
                                    {"user_id": {"$exists": False}}]}
    if q:
        base["name"] = {"$regex": search_pattern(q), "$options": "i"}
    query = resolve_list_scope("hr_employees", base, ctx,
                               entity_id_param=(entity_id or "all"))
    rows = await db.hr_employees.find(
        query, {"_id": 0, "id": 1, "code": 1, "name": 1, "email": 1, "phone": 1,
                "entity_id": 1, "department_id": 1, "position_id": 1}).sort(
        "name", 1).to_list(limit)
    ents = {e["id"]: e for e in await db.business_entities.find(
        {}, {"_id": 0, "id": 1, "legal_name": 1, "short_name": 1}).to_list(500)}
    for r in rows:
        e = ents.get(r.get("entity_id")) or {}
        r["entity_name"] = e.get("legal_name") or e.get("short_name") or r.get("entity_id", "")
    return [safe_doc(r) for r in rows]


@router.get("/users/{user_id}")
async def get_user(user_id: str, request: Request) -> Dict[str, Any]:
    await require_permission(request, "user", "view")
    user = await svc.get_user_or_404(user_id)
    enriched = await svc.enrich_users([user])
    return enriched[0]


@router.post("/users")
async def create_user(payload: UserCreate, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "user", "create")
    from services.access_guard import assert_can_manage_account   # PR-T1 — tidak bisa memberi peran di luar daftar
    await assert_can_manage_account(actor, new_role=payload.role)
    from services.text_normalize import nama_orang
    user, info = await svc.create_user({**payload.model_dump(), "name": nama_orang(payload.name)})   # K-1
    await audit(actor["name"], "user_created", "user", user["id"],
                {**user, "home_from_hr": info.get("home_from_hr", False)},
                scope_entity_id=user.get("home_entity_id", ""))
    out = (await svc.enrich_users([user]))[0]
    out["home_from_hr"] = info.get("home_from_hr", False)
    return out


AI_FINANCE_DENIED = "Asisten Keuangan hanya bisa dinyalakan oleh pemegang akses konfigurasi asisten."


#: AG-T3 — golongan kartu tindakan yang bisa dinyalakan per akun (`users.ai_finance.classes`). Golongan A tidak butuh
#: sakelar; golongan B = tindakan uang masuk (kwitansi, pencocokan bank, alokasi titipan, ulang jurnal gagal).
#: AG-T5 — golongan C = uang keluar dan jurnal (bayar tagihan pemasok & kontrabon, kas manual, jurnal manual, balik
#: jurnal). Layar Akun menawarkan "Baca saja" ([]) · "Uang masuk" (["B"]) · "Uang masuk, uang keluar, dan jurnal".
AI_FINANCE_CLASSES = ("B", "C")


async def _guard_ai_finance(actor: Dict[str, Any], value: Any) -> None:
    """AG-T2 (K-45) — sakelar Asisten Keuangan per akun: hanya pemegang `ai.configure` (izin, bukan nama peran).
    AG-T3 — isian boleh memuat `enabled` (nyala/mati) dan/atau `classes` (daftar golongan kartu, nilai `B`); yang tidak
    dikirim dipertahankan (lihat `update_user`)."""
    from dependencies import has_permission
    if not await has_permission(actor, "ai", "configure"):
        raise HTTPException(status_code=403, detail=AI_FINANCE_DENIED)
    if (not isinstance(value, dict) or not value or not set(value) <= {"enabled", "classes"}
            or ("enabled" in value and not isinstance(value.get("enabled"), bool))):
        raise HTTPException(status_code=400, detail="Sakelar Asisten Keuangan harus berisi nyala atau mati.")
    if "classes" in value:
        cl = value.get("classes")
        if (not isinstance(cl, list) or any(c not in AI_FINANCE_CLASSES for c in cl) or len(set(cl)) != len(cl)):
            raise HTTPException(status_code=400, detail=(
                "Golongan tindakan asisten hanya boleh uang masuk (B) dan/atau uang keluar dan jurnal (C)."))


@router.patch("/users/{user_id}")
async def update_user(user_id: str, payload: GenericPatch,
                      request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "user", "update")
    # Status sengaja tidak lewat sini — pakai DELETE / reactivate supaya pagar
    # “admin terakhir” & pencabutan sesi tidak bisa dilewati dengan patch biasa.
    if "status" in (payload.data or {}):
        raise HTTPException(
            status_code=400,
            detail="Status akun diubah lewat tombol Nonaktifkan / Aktifkan kembali, "
                   "bukan lewat pembaruan biasa.")
    if "ai_finance" in (payload.data or {}):
        await _guard_ai_finance(actor, payload.data["ai_finance"])
    from services.access_guard import assert_can_manage_account   # PR-T1
    target = await svc.get_user_or_404(user_id)
    await assert_can_manage_account(actor, target_user=target, new_role=(payload.data or {}).get("role"))
    if "ai_finance" in (payload.data or {}):
        # AG-T3 — isian yang tidak dikirim (nyala/mati atau golongan) dipertahankan dari akun.
        lama = target.get("ai_finance") if isinstance(target.get("ai_finance"), dict) else {}
        payload.data["ai_finance"] = {**{k: v for k, v in lama.items() if k in ("enabled", "classes")},
                                      **payload.data["ai_finance"]}
    after = await svc.update_user(user_id, payload.data or {})
    if "ai_finance" in (payload.data or {}):
        af = payload.data["ai_finance"]
        await audit(actor["name"], "ai_finance_toggled", "user", user_id,
                    {"enabled": bool(af.get("enabled")), "classes": list(af.get("classes") or [])},
                    scope_entity_id=after.get("home_entity_id", ""))
    await audit(actor["name"], "user_updated", "user", user_id,
                {"changed": after.get("changed_fields", []),
                 "home_entity_id": after.get("home_entity_id"),
                 "allowed_entity_ids": after.get("allowed_entity_ids"),
                 "role": after.get("role"),
                 "sessions_revoked": after.get("sessions_revoked", 0),
                 "revoke_reasons": after.get("revoke_reasons", [])},
                scope_entity_id=after.get("home_entity_id", ""))
    out = (await svc.enrich_users([after]))[0]
    out["sessions_revoked"] = after.get("sessions_revoked", 0)
    out["revoke_reasons"] = after.get("revoke_reasons", [])
    return out


@router.delete("/users/{user_id}")
async def deactivate_user(user_id: str, request: Request) -> Dict[str, Any]:
    """E2.4 — NONAKTIFKAN akun (soft). Baris tidak pernah dihapus."""
    actor = await require_permission(request, "user", "delete")
    from services.access_guard import assert_can_manage_account   # PR-T1
    await assert_can_manage_account(actor, target_user=await svc.get_user_or_404(user_id))
    user = await svc.set_status(user_id, "inactive")
    await audit(actor["name"], "user_deactivated", "user", user_id,
                {"status": "inactive",
                 "sessions_revoked": user.get("sessions_revoked", 0)},
                scope_entity_id=user.get("home_entity_id", ""))
    out = (await svc.enrich_users([user]))[0]
    out["sessions_revoked"] = user.get("sessions_revoked", 0)
    return out


@router.post("/users/{user_id}/reactivate")
async def reactivate_user(user_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "user", "update")
    from services.access_guard import assert_can_manage_account   # PR-T1
    await assert_can_manage_account(actor, target_user=await svc.get_user_or_404(user_id))
    user = await svc.set_status(user_id, "active")
    await audit(actor["name"], "user_reactivated", "user", user_id,
                {"status": "active"}, scope_entity_id=user.get("home_entity_id", ""))
    return (await svc.enrich_users([user]))[0]


@router.post("/users/{user_id}/reset-password")
async def reset_password(user_id: str, body: UserResetPasswordBody,
                         request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "user", "update")
    user = await svc.get_user_or_404(user_id)
    from services.access_guard import assert_can_manage_account   # PR-T1 — tidak bisa mereset sandi Admin
    await assert_can_manage_account(actor, target_user=user)
    result = await svc.reset_password(user_id, body.new_password)
    # Password TIDAK pernah masuk jejak audit — hanya faktanya.
    await audit(actor["name"], "user_password_reset", "user", user_id,
                {"sessions_revoked": result["sessions_revoked"]},
                scope_entity_id=user.get("home_entity_id", ""))
    return result


@router.post("/users/{user_id}/revoke-sessions")
async def revoke_sessions(user_id: str, request: Request) -> Dict[str, Any]:
    """Paksa login ulang (mis. setelah penugasan badan usaha diubah manual di DB)."""
    actor = await require_permission(request, "user", "update")
    user = await svc.get_user_or_404(user_id)
    from services.access_guard import assert_can_manage_account   # PR-T1
    await assert_can_manage_account(actor, target_user=user)
    revoked = await svc.revoke_sessions(user_id, "dicabut admin")
    await audit(actor["name"], "user_sessions_revoked", "user", user_id,
                {"sessions_revoked": revoked},
                scope_entity_id=user.get("home_entity_id", ""))
    return {"user_id": user_id, "sessions_revoked": revoked,
            "message": f"{revoked} sesi dicabut — pengguna harus masuk lagi."}
