"""Notifications router (Notification Center — Fase 0).

Notifikasi in-app (polling). Sumber event REAL (bukan mock): stok menipis &
reservasi mendekati kedaluwarsa — di-generate dari data inventory & sales_orders.
WebSocket realtime menyusul di Fase 5 (lihat KN_14 §8.2).
"""
from typing import Any, Dict, List, Optional  # noqa: F401
from fastapi import APIRouter, HTTPException, Request
from db import db
from dependencies import current_user, require_permission
from entity_scope import entity_ctx, resolve_scope_ids
from pagination import envelope, fetch_page, get_page_params, is_paged
from services.notification_doc_ref import attach_doc_refs
from services.notification_service import generate_system_notifications
from services.nominal import kabar_untuk
from services.notification_read import mark_read as _mark_read_for, personalize, unread_for

router = APIRouter(prefix="/api")


async def _scope_query(request: Request, entity_id: Optional[str] = None, syarat: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Notifikasi terlihat bila ditujukan ke role user, ke 'all', atau ke user spesifik
    **DAN** milik entitas yang boleh dilihat pengguna.

    FASE E-0 (L1) — sebelumnya `notifications` terdaftar SHARED sehingga penyaringan
    hanya per user/role: sales CV Kanda menerima notifikasi "SO-0007" milik
    PT Kain Suka Cita. Sekarang entitas ikut menyaring, tetapi notifikasi **sistem**
    (`entity_id` None/kosong) tetap tampil di semua konteks.

    `syarat` = saringan tambahan pemanggil (mis. belum dibaca), supaya pemeriksaan gudang hanya menyentuh yang diperlukan.
    """
    user = await current_user(request)
    ctx = await entity_ctx(request)
    # `all` DITERUSKAN apa adanya (FASE E-8): `resolve_scope_ids` sudah mengartikannya
    # sebagai "semua badan usaha yang DITUGASKAN ke saya". Dulu nilai itu diubah dulu
    # menjadi None sehingga permintaan gabungan yang TIDAK memakai header `X-Entity-Id`
    # jatuh ke satu badan usaha aktif saja — akibatnya notifikasi penting badan usaha
    # lain (mis. peringatan selisih persediaan `inventory_drift` milik CV Kanda Suka)
    # tak pernah terlihat, padahal orangnya memang berwenang atas kedua buku. Isolasi
    # tetap utuh: yang dibuka hanya `allowed_entity_ids`.
    ids = resolve_scope_ids(ctx, entity_id or None)
    # PERAN & HAK AKSES — audiens (peran / acuan peran kustom / diri sendiri) DAN relevansi
    # (layar tujuan boleh dibuka). Satu aturan di `services/notification_scope.py`.
    from services.notification_scope import relevance_filter
    audience = await relevance_filter(user)
    scope = {"$or": [{"entity_id": {"$in": list(ids)}},
                     {"entity_id": None}, {"entity_id": ""},
                     {"entity_id": {"$exists": False}},
                     # Peringatan KRITIS tidak boleh tersembunyi hanya karena pemilih
                     # konteks sedang menunjuk badan usaha lain: pemilik yang berwenang
                     # atas KEDUA buku dulu tidak pernah melihat peringatan selisih
                     # persediaan CV Kanda Suka selagi konteksnya PT Kain Suka Cita —
                     # persis kelas "salah tetapi tenang" yang dilawan pemantau itu.
                     # Isolasi tetap utuh: batasnya `allowed_entity_ids` (penugasan),
                     # jadi pengguna satu badan usaha tidak berubah perilakunya.
                     {"severity": "critical",
                      "entity_id": {"$in": list(ctx.allowed_entity_ids)}}]}
    from services.lingkup_gudang import kabar_gudang_lain, klausa_kabar
    gudang = await klausa_kabar(user)   # G3-A — kabar pekerjaan gudang dari PT mana pun, sepanjang gudangnya
    if gudang:
        scope["$or"].append(gudang)
    # … dan tanpa pekerjaan gudang lain, walau PT-nya penugasan akun ini (saringan yang sama dengan "Giliran saya").
    query = {"$and": [audience, scope, *([syarat] if syarat else [])]}
    luar = await kabar_gudang_lain(user, query)
    return {"$and": [query, {"id": {"$nin": luar}}]} if luar else query


@router.get("/notifications")
async def list_notifications(
    request: Request, entity_id: str = None, unread_only: bool = False
) -> Any:
    """Daftar notifikasi — PAGINASI opt-in (`?page`/`?page_size`).

    KENAPA BERHALAMAN (2026-06): daftarnya dipotong keras di 100 baris TANPA halaman
    berikutnya, sementara lencana lonceng menghitung SEMUA yang belum dibaca. Begitu
    kotaknya melewati 100 pesan, angka di lencana tidak lagi bisa dibuktikan dari
    layar — pesan ke-101 tak terjangkau dari mana pun. Tanpa parameter halaman bentuk
    responsnya tetap array telanjang (kompatibel mundur).
    """
    user = await current_user(request)
    uid = user["id"]
    query = await _scope_query(request, entity_id, unread_for(uid) if unread_only else None)
    if is_paged(request):
        page, page_size, _q, _sort = get_page_params(request)
        items, total = await fetch_page(db.notifications, query, page, page_size,
                                        sort_field="created_at", sort_dir=-1)
        items = [await kabar_untuk(user, personalize(i, uid)) for i in items]
        return envelope(await attach_doc_refs(items), total, page, page_size)
    rows = await db.notifications.find(query, {"_id": 0}).sort("created_at", -1).to_list(100)
    # Fase 4 · R6 (G5-09) — `doc` = dokumen yang dituju (nota kredit → SO-nya, desain → rinciannya), bukan hanya layar.
    return await attach_doc_refs([await kabar_untuk(user, personalize(r, uid)) for r in rows])


@router.get("/notifications/unread-count")
async def unread_count(request: Request, entity_id: str = None) -> Dict[str, int]:
    uid = (await current_user(request))["id"]
    query = await _scope_query(request, entity_id, unread_for(uid))
    return {"count": await db.notifications.count_documents(query)}


@router.post("/notifications/read-all")
async def mark_all_read(request: Request, entity_id: str = None) -> Dict[str, Any]:
    uid = (await current_user(request))["id"]
    return {"updated": await _mark_read_for(await _scope_query(request, entity_id, unread_for(uid)), uid)}


@router.post("/notifications/{notification_id}/read")
async def mark_read(notification_id: str, request: Request) -> Dict[str, Any]:
    """Tandai satu notifikasi terbaca — hanya bila notifikasi itu memang milik
    audiens & entitas pengguna (anti-IDOR: dulu `id` saja sudah cukup)."""
    user = await current_user(request)
    uid = user["id"]
    query = await _scope_query(request, syarat={"id": notification_id})
    if not await db.notifications.find_one(query, {"_id": 1}):
        raise HTTPException(status_code=404, detail="Notifikasi tidak ditemukan")
    await _mark_read_for(query, uid)
    return await kabar_untuk(user, personalize(await db.notifications.find_one(query, {"_id": 0}), uid))


@router.post("/notifications/generate")
async def generate(request: Request) -> Dict[str, Any]:
    """Pindai event sistem (stok menipis, reservasi kedaluwarsa) → buat notifikasi."""
    await require_permission(request, "system_tools", "update")
    created = await generate_system_notifications()
    return {"created": created}
