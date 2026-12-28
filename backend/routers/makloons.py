"""M1 — Makloons router (master mitra makloon/subkontraktor).

Koleksi kanonik `makloons` (prefix mak_), SCOPED per entitas (mirror suppliers).
Pola dari routers/suppliers.py. Respons ARRAY/OBJEK telanjang (kontrak KN).

KODE P-11 (R-17, opsi B) — `supplier_id` = tautan ke baris `suppliers` yang mewakili mitra ini di kode produk (barang
hasil makloon memakai pemasok tertaut mitra langkah terakhir). Diubah pemegang izin ubah master mitra makloon
(`makloon.create`/`makloon.update`) yang juga memegang visibilitas `supplier`; pemasok tertaut wajib terbaca akun itu.
Jawaban memuat `tertaut` (bool) dan — HANYA untuk pemegang visibilitas `supplier` (P-4/R-11; sales tidak) —
`supplier_id` + `pemasok_tertaut {id, name, kode_singkat}` (dihitung).
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pymongo import ReturnDocument

from db import db
from services import master_status, simpan_usang
from dependencies import require_permission, audit
from core_utils import new_id, now_iso, safe_doc
from entity_scope import entity_ctx, resolve_list_scope_inherit, assert_entity_access
from pagination import halaman_berstatus, is_paged
from schemas import MakloonCreate, GenericPatch
from services.wilayah_service import LOCATION_KEYS, normalize_location
from services.isi_tagihan import periksa_status_pkp
from services.makloon_service import makloon_360, compute_makloon_scorecard

router = APIRouter(prefix="/api")

_ALLOWED = {"name", "npwp", "status_pkp", "pic_name", "phone", "email", "address", "city",
            "process_types", "capacity_note", "capacity_per_month", "capacity_unit",
            "default_tariff", "tariff_unit", "payment_term_code", "lead_time_days",
            "entity_id", "notes", "status", "supplier_id", *LOCATION_KEYS}


async def _pemasok_tersembunyi(actor: Dict[str, Any]) -> bool:
    """Pelaku tanpa visibilitas `supplier` (P-4/R-11 — bawaan: sales) tidak melihat/mengubah pemasok tertaut mitra."""
    from services.field_visibility import hidden_for_user
    return "supplier" in await hidden_for_user(actor or {})


async def _pemasok_tautan(supplier_id: Any, actor: Dict[str, Any], ctx) -> str:
    """KODE P-11 — isian pemasok tertaut mitra makloon yang BERUBAH: kosong = lepas tautan; selain itu wajib baris pemasok
    PRODUK yang ada (pemasok non-produk/biaya tidak punya kode produk) dan terbaca akun ini (sama dengan pilihan
    `GET /suppliers?per_identitas=true`). Pelaku tanpa visibilitas `supplier` → 403."""
    if await _pemasok_tersembunyi(actor):
        raise HTTPException(status_code=403, detail=("Menautkan mitra makloon ke pemasok butuh izin “Lihat pemasok barang”. "
                                                     "Minta Admin menambahkannya."))
    sid = str(supplier_id or "").strip()
    if not sid:
        return ""
    sup = await db.suppliers.find_one({"id": sid}, {"_id": 0, "id": 1, "name": 1, "vendor_kind": 1, "entity_id": 1,
                                                    "group_entity_id": 1})
    if not sup:
        raise HTTPException(status_code=400, detail="Pemasok tertaut tidak ditemukan di master Pemasok.")
    from services import vendor_kind as _vk
    from services.kode_produk_service import pemasok_terbaca
    _vk.tolak_bukan_produk(sup, "tautan pemasok mitra makloon")
    if not pemasok_terbaca(sup, ctx.allowed_entity_ids):
        raise HTTPException(status_code=403, detail=("Pemasok tertaut harus pemasok di PT yang ditugaskan ke akun Anda. "
                                                     "Pilih dari daftar pemasok."))
    return sid


async def _dengan_pemasok(rows: List[Dict[str, Any]], actor: Dict[str, Any]) -> List[Dict[str, Any]]:
    """KODE P-11 — `tertaut` (bool) untuk semua; `pemasok_tertaut {id, name, kode_singkat}` (None = belum tertaut /
    pemasoknya hilang) HANYA untuk pemegang visibilitas `supplier` — bagi lainnya `supplier_id` & `pemasok_tertaut`
    dibuang (`redact` hanya menyaring kunci pemasok di data produk/katalog; baris `mak_…` bukan katalog)."""
    sembunyi = await _pemasok_tersembunyi(actor)
    sids = sorted({str(r.get("supplier_id") or "") for r in rows} - {""})
    sups = {s["id"]: s async for s in db.suppliers.find({"id": {"$in": sids}},
                                                        {"_id": 0, "id": 1, "name": 1, "kode_singkat": 1})}
    for r in rows:
        s = sups.get(str(r.get("supplier_id") or ""))
        r["tertaut"] = bool(s)
        if sembunyi:
            r.pop("supplier_id", None)
            r.pop("pemasok_tertaut", None)
            continue
        r["pemasok_tertaut"] = ({"id": s["id"], "name": s.get("name", ""), "kode_singkat": s.get("kode_singkat", "")}
                                if s else None)
    return rows


async def _next_makloon_code() -> str:
    """KN-A12 / KN-D15 — sequence ATOMIK bersama, satu generator untuk seluruh pemanggil."""
    from core_utils import next_doc_number
    return await next_doc_number("makloons", "code", "MAK-", scheme="shared")


@router.get("/makloons")
async def list_makloons(request: Request, entity_id: str = None, status: str = None) -> Any:
    actor = await require_permission(request, "makloon", "view")
    ctx = await entity_ctx(request)
    query: Dict[str, Any] = {}
    halaman = is_paged(request)
    if status and not halaman:
        query["status"] = status
    query = resolve_list_scope_inherit("makloons", query, ctx, entity_id)   # mitra grup ("all") ikut tampil
    if halaman:
        hal = await halaman_berstatus(request, db.makloons, query, status=status or "", cari=("name", "code", "city", "pic_name"))
        return {**hal, "items": await _dengan_pemasok(hal["items"], actor)}
    return await _dengan_pemasok(await db.makloons.find(query, {"_id": 0}).sort("created_at", -1).to_list(500), actor)


@router.post("/makloons")
async def create_makloon(payload: MakloonCreate, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "makloon", "create")
    ctx = await entity_ctx(request)
    if not payload.name.strip():
        raise HTTPException(status_code=400, detail="Nama makloon wajib diisi")
    # KODE P-11 — diperiksa sebelum nomor MAK- dikonsumsi (tanpa isian = tanpa pemeriksaan)
    tautan = await _pemasok_tautan(payload.supplier_id, actor, ctx) if str(payload.supplier_id or "").strip() else ""
    code = await _next_makloon_code()
    doc = {
        "id": new_id("mak"),
        "code": code,
        "name": payload.name.strip(),
        "npwp": payload.npwp.strip(), "status_pkp": periksa_status_pkp(payload.status_pkp),
        "pic_name": payload.pic_name.strip(),
        "phone": payload.phone.strip(),
        "email": payload.email.strip(),
        "address": payload.address.strip(),
        "city": payload.city.strip(),
        **normalize_location(payload.model_dump()),
        "process_types": [p.strip() for p in (payload.process_types or []) if p.strip()],
        "capacity_note": payload.capacity_note.strip(),
        "capacity_per_month": float(payload.capacity_per_month or 0),
        "capacity_unit": (payload.capacity_unit or "yard").strip(),
        "default_tariff": float(payload.default_tariff or 0),
        "tariff_unit": (payload.tariff_unit or "output").strip(),
        "payment_term_code": payload.payment_term_code,
        "lead_time_days": int(payload.lead_time_days or 0),
        "entity_id": payload.entity_id or ctx.active_entity_id,
        "notes": payload.notes,
        "supplier_id": tautan,   # KODE P-11
        "status": "active",
        "created_by": payload.created_by or actor.get("name", ""),
        "created_at": now_iso(),
        "updated_at": now_iso(),
    }
    await db.makloons.insert_one(doc)
    await audit(actor.get("name", ""), "makloon_created", "makloon", doc["id"],
                {"code": code, "name": doc["name"], "supplier_id": doc["supplier_id"]})
    return (await _dengan_pemasok([safe_doc(doc)], actor))[0]


@router.get("/makloons/{makloon_id}")
async def get_makloon(makloon_id: str, request: Request) -> Dict[str, Any]:
    """Makloon 360 — profil + riwayat order + tagihan jasa + resep + scorecard."""
    actor = await require_permission(request, "makloon", "view")
    ctx = await entity_ctx(request)
    data = await makloon_360(makloon_id)
    if not data:
        raise HTTPException(status_code=404, detail="Makloon tidak ditemukan")
    assert_entity_access(data, "makloons", ctx)
    await _dengan_pemasok([data], actor)
    return data


@router.patch("/makloons/{makloon_id}")
async def update_makloon(makloon_id: str, payload: GenericPatch, request: Request,
                         dilihat: Optional[Dict[str, Any]] = Depends(simpan_usang.penanda)) -> Dict[str, Any]:
    actor = await require_permission(request, "makloon", "update")
    mk = await db.makloons.find_one({"id": makloon_id}, {"_id": 0})
    if not mk:
        raise HTTPException(status_code=404, detail="Makloon tidak ditemukan")
    assert_entity_access(mk, "makloons", await entity_ctx(request))   # P1-G: tulisan sama pagarnya dengan pembacaan
    updates = {k: v for k, v in (payload.data or {}).items() if k in _ALLOWED}
    if not updates:
        raise HTTPException(status_code=400, detail="Tidak ada field valid untuk diupdate")
    updates = await simpan_usang.periksa(mk, updates, dilihat, uang=("default_tariff", "payment_term_code"),   # P1-C
                                         tertutup=("supplier_id",) if await _pemasok_tersembunyi(actor) else ())
    if not updates:
        return (await _dengan_pemasok([safe_doc(mk)], actor))[0]
    await master_status.periksa("makloons", updates, makloon_id)
    if any(k in updates for k in LOCATION_KEYS):   # dulu provinsi dan kode pos yang diubah tidak tersimpan
        updates.update(normalize_location({**{k: mk.get(k, "") for k in LOCATION_KEYS}, **{k: v for k, v in updates.items() if k in LOCATION_KEYS}}))
    if "lead_time_days" in updates:
        try:
            updates["lead_time_days"] = int(updates["lead_time_days"] or 0)
        except (ValueError, TypeError):
            updates["lead_time_days"] = 0
    for numf in ("capacity_per_month", "default_tariff"):
        if numf in updates:
            try:
                updates[numf] = float(updates[numf] or 0)
            except (ValueError, TypeError):
                updates[numf] = 0
    if "status_pkp" in updates:
        updates["status_pkp"] = periksa_status_pkp(updates["status_pkp"])
    if "supplier_id" in updates:   # KODE P-11 — tautan pemasok untuk kode produk barang hasil makloon
        if str(updates["supplier_id"] or "").strip() == str(mk.get("supplier_id") or ""):
            updates.pop("supplier_id")   # tidak berubah → tidak diperiksa ulang
            if not updates:
                raise HTTPException(status_code=400, detail="Tidak ada field valid untuk diupdate")
        else:
            updates["supplier_id"] = await _pemasok_tautan(updates["supplier_id"], actor, await entity_ctx(request))
    updates["updated_at"] = now_iso()
    updated = await simpan_usang.tulis_isian("makloons", mk, updates)
    await audit(actor.get("name", ""), "makloon_updated", "makloon", makloon_id, updates,
                before={k: mk.get(k) for k in updates})
    return (await _dengan_pemasok([safe_doc(updated)], actor))[0]


@router.delete("/makloons/{makloon_id}")
async def deactivate_makloon(makloon_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "makloon", "delete")
    mk = await db.makloons.find_one({"id": makloon_id}, {"_id": 0})
    if not mk:
        raise HTTPException(status_code=404, detail="Makloon tidak ditemukan")
    assert_entity_access(mk, "makloons", await entity_ctx(request))   # P1-G: tulisan sama pagarnya dengan pembacaan
    updated = await db.makloons.find_one_and_update(
        {"id": makloon_id}, {"$set": {"status": "inactive", "updated_at": now_iso()}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER)
    await audit(actor.get("name", ""), "makloon_deactivated", "makloon", makloon_id, {})
    return (await _dengan_pemasok([safe_doc(updated)], actor))[0]   # KODE P-11 — tanpa pemasok tertaut bagi sales


@router.get("/makloons/{makloon_id}/scorecard")
async def get_makloon_scorecard(makloon_id: str, request: Request) -> Dict[str, Any]:
    await require_permission(request, "makloon", "view")
    mk = await db.makloons.find_one({"id": makloon_id}, {"_id": 0, "id": 1, "entity_id": 1})
    if mk:
        assert_entity_access(mk, "makloons", await entity_ctx(request))
    card = await compute_makloon_scorecard(makloon_id)
    if card is None:
        raise HTTPException(status_code=404, detail="Makloon tidak ditemukan")
    return card
