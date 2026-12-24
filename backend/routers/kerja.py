"""G8-B — Kotak Kerja: obrolan dokumen/tugas/kanal, berkasnya, kanal tim, dan asisten (`/api/kerja/*`).

Setiap pintu obrolan melewati `_ruang`: tugas memakai pagar tugasnya, kanal memakai keanggotaannya, dan dokumen memakai pintu
dokumennya sendiri (`dokumen_kerja.PINTU`: izin, PT, pemilik, syarat khususnya). Daftar pekerjaan = `GET /api/kerja/kotak`;
tugasnya sendiri di `/api/todo/tasks`.
"""
import json
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel

from db import db
from dependencies import audit, has_permission, require_any_permission, require_permission
from entity_scope import assert_active_entity_access, entity_ctx, pastikan_akses, resolve_list_scope, resolve_requested_entity
from routers.documents import _assert_doc_entity
from services import asisten_kerja
from services import dokumen_kerja as dk
from services import kanal_service as kanal_svc
from services import obrolan_service as svc
from services import storage_service as storage
from services import todo_service as td
from services.return_attachment_service import disposition

router = APIRouter(prefix="/api/kerja")


async def _kanal(request: Request, kanal_id: str):
    actor = await require_permission(request, "task", "view")
    k = await db.kerja_kanal.find_one({"id": kanal_id}, {"_id": 0})
    if not k:
        raise HTTPException(status_code=404, detail="Kanal tidak ditemukan.")
    assert_active_entity_access(k, "kerja_kanal", await entity_ctx(request))
    if not await kanal_svc.anggota(actor, k):
        raise HTTPException(status_code=404, detail="Kanal tidak ditemukan.")
    return actor, k


async def _ruang(request: Request, tipe: str, ruang_id: str):
    """(pelaku, ruang) sesudah pagarnya lolos."""
    if tipe == svc.TUGAS:
        actor = await require_permission(request, "task", "view")
        t = await td.ambil(actor, ruang_id, view_team=await has_permission(actor, "task", "view_team"), ctx=await entity_ctx(request))
        return actor, {"tipe": tipe, "id": ruang_id, "entity_id": t["entity_id"], "judul": f"tugas “{t['title'][:60]}”",
                       "sebutan": "tugas", "isi": t}
    if tipe == svc.KANAL:
        actor, k = await _kanal(request, ruang_id)
        return actor, {"tipe": tipe, "id": ruang_id, "entity_id": k["entity_id"], "judul": f"kanal {k['nama']}", "sebutan": "kanal", "isi": k}
    if not dk.terdaftar(tipe):
        raise HTTPException(status_code=404, detail="Dokumen tidak ditemukan")
    actor = await require_any_permission(request, dk.izin(tipe))
    dok = await dk.muat(tipe, ruang_id)
    if not dok:
        raise HTTPException(status_code=404, detail="Dokumen tidak ditemukan")
    if tipe in dk.IZIN_JENIS:
        await pastikan_akses(dok, dk.koleksi(tipe), await entity_ctx(request))
    else:
        await _assert_doc_entity(request, tipe, ruang_id)
    if not await dk.boleh_isinya(actor, tipe, dok):
        raise HTTPException(status_code=403, detail="Dokumen ini di luar wewenang Anda.")
    return actor, {"tipe": tipe, "id": ruang_id, "entity_id": dok.get("entity_id") or dok.get("source_entity_id") or "",
                   "judul": f"{dk.label(tipe)} {dk.nomor(tipe, dok)}", "sebutan": "dokumen", "isi": dok}


@router.get("/obrolan/{tipe}/{ruang_id}")
async def baca_obrolan(tipe: str, ruang_id: str, request: Request, sebelum: str = "") -> Dict[str, Any]:
    actor, ruang = await _ruang(request, tipe, ruang_id)
    if sebelum:
        return await svc.daftar(ruang, actor["id"], sebelum)
    if tipe == svc.KANAL:
        await kanal_svc.tandai_dibaca(actor["id"], ruang_id)
    asisten = await has_permission(actor, "task", "create") and await asisten_kerja.siap(actor, ruang)
    return {**await svc.daftar(ruang, actor["id"]),
            "asisten": {"boleh_menugaskan": await has_permission(actor, "task", "assign")} if asisten else None}


@router.post("/obrolan/{tipe}/{ruang_id}/asisten")
async def ringkas_obrolan(tipe: str, ruang_id: str, request: Request) -> Dict[str, Any]:
    """Ringkasan obrolan dan usulan tugas. Tidak membuat apa pun: tugas dibuat orangnya lewat formulir tugas biasa."""
    actor, ruang = await _ruang(request, tipe, ruang_id)
    try:
        return await asisten_kerja.rangkum(ruang, actor)
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/obrolan/{tipe}/{ruang_id}/orang")
async def orang_obrolan(tipe: str, ruang_id: str, request: Request, q: str = "") -> Dict[str, Any]:
    """Yang bisa disebut: hanya yang boleh membuka ruang ini."""
    actor, ruang = await _ruang(request, tipe, ruang_id)
    return {"items": await svc.orang_ruang(ruang, actor["id"], q)}


@router.post("/obrolan/{tipe}/{ruang_id}")
async def kirim_pesan(tipe: str, ruang_id: str, request: Request, teks: str = Form(""), sebut: str = Form("[]"),
                      berkas: List[UploadFile] = File(default=[])) -> Dict[str, Any]:
    actor, ruang = await _ruang(request, tipe, ruang_id)
    try:
        ids = json.loads(sebut or "[]")
    except ValueError:
        ids = None
    if not isinstance(ids, list):
        raise HTTPException(status_code=422, detail="Daftar orang yang disebut tidak terbaca.")
    return await svc.kirim(ruang, actor, teks, ids, berkas)


async def _pesan(request: Request, pesan_id: str):
    p = await db.kerja_pesan.find_one({"id": pesan_id}, {"_id": 0})
    if not p:
        raise HTTPException(status_code=404, detail="Pesan tidak ditemukan.")
    actor, _ = await _ruang(request, p["ruang_tipe"], p["ruang_id"])
    return actor, p


@router.post("/pesan/{pesan_id}/hapus")
async def hapus_pesan(pesan_id: str, request: Request) -> Dict[str, Any]:
    actor, p = await _pesan(request, pesan_id)
    out = await svc.hapus(p, actor)
    await audit(actor.get("name", ""), "delete", "kerja_pesan", pesan_id, {"ruang": f"{p['ruang_tipe']}:{p['ruang_id']}"},
                scope_entity_id=p.get("entity_id") or "")
    return out


@router.get("/berkas/{pesan_id}/{berkas_id}")
async def buka_berkas(pesan_id: str, berkas_id: str, request: Request, download: bool = False) -> Response:
    _, p = await _pesan(request, pesan_id)
    b = next((x for x in p.get("berkas") or [] if x["id"] == berkas_id and not p.get("dihapus_at")), None)
    if not b:
        raise HTTPException(status_code=404, detail="Berkas tidak ditemukan.")
    try:
        data, _ = await storage.get_object(b["path"])
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="Berkasnya tidak ada di penyimpanan.") from exc
    return Response(content=data, media_type=b["content_type"], headers={"Content-Disposition": disposition(b, download)})


# ── Kotak Kerja ───────────────────────────────────────────────────────────────────────────────────────────────────
async def _meja_peran(request: Request, actor: Dict[str, Any], entity_id: str) -> Optional[Dict[str, Any]]:
    """Meja kerja yang menjadi halaman awal peran ini, dibaca lewat pintunya sendiri (izin dan cakupannya ikut)."""
    from role_registry import HOME_BY_VIEW, ROLES
    from routers import sample_orders, work_desks as wd
    pintu = {"finance-desk": wd.finance_desk, "sales-admin-desk": wd.sales_admin_desk, "md-desk": wd.md_desk,
             "warehouse-admin-desk": wd.warehouse_admin_desk, "sample-admin-desk": sample_orders.sample_desk}
    view = (ROLES.get(actor.get("role") or "") or {}).get("home_view") or ""
    if view not in pintu:
        return None
    isi = await pintu[view](request, entity_id)
    return {"view": view, "judul": HOME_BY_VIEW[view]["label"], "queues": isi.get("queues") or []}


@router.get("/kotak")
async def kotak_kerja(request: Request, tab: str = "giliran", entity_id: str = "", tunggu_meja: bool = False) -> Dict[str, Any]:
    """Satu tab Kotak Kerja sebagai daftar antrean (bentuk yang sama dengan `/api/desks/me`). Meja peran yang lama dimuat
    ditandai `meja_menyusul`; permintaan berikutnya dengan `tunggu_meja` memuatnya sampai lengkap."""
    from dependencies import current_user, permission_matrix
    from routers.work_desks import _scope
    from services import kotak_kerja_service as kotak, role_desk_service as rdesk
    if tab not in kotak.TAB:
        raise HTTPException(status_code=422, detail="Tab Kotak Kerja tidak dikenal.")
    actor = await current_user(request)
    perms = (await permission_matrix()).get(actor.get("role") or "", {}) or {}
    if "view" not in (perms.get("task") or []) and not rdesk.rencana_meja(actor, perms)[0]:
        raise HTTPException(status_code=403, detail="Peran Anda belum diberi izin melihat tugas.")
    _, scope, ids = await _scope(request, entity_id or None)
    return await kotak.susun(actor, perms, scope, ids, tab, lambda: _meja_peran(request, actor, entity_id), tunggu_meja=tunggu_meja)


# ── Kanal tim ─────────────────────────────────────────────────────────────────────────────────────────────────────
class KanalIn(BaseModel):
    nama: Optional[str] = None
    keterangan: Optional[str] = None
    cakupan: Optional[str] = None
    lokasi_ids: Optional[List[str]] = None
    peran_ids: Optional[List[str]] = None
    anggota_ids: Optional[List[str]] = None
    arsip: Optional[bool] = None
    entity_id: str = ""


@router.get("/kanal")
async def daftar_kanal(request: Request, entity_id: Optional[str] = None) -> Dict[str, Any]:
    actor = await require_permission(request, "task", "view")
    scope = resolve_list_scope("kerja_kanal", {}, await entity_ctx(request), entity_id)
    kelola = await has_permission(actor, "task", "template_manage")
    return {"items": await kanal_svc.daftar_saya(actor, scope), "boleh_kelola": kelola}


@router.get("/kanal/pilihan")
async def pilihan_kanal(request: Request) -> Dict[str, Any]:
    """Isian formulir kanal: lokasi, peran, dan orang di PT aktif."""
    await require_permission(request, "task", "template_manage")
    import role_registry as rr
    ent = (await entity_ctx(request)).active_entity_id
    orang = [{"id": u["id"], "name": u.get("name") or ""} async for u in db.users.find({"status": "active"}, {"_id": 0}).sort("name", 1)
             if not await td.alasan_bukan_penerima(u, ent)]
    return {"cakupan": [{"value": k, "label": v} for k, v in kanal_svc.CAKUPAN.items()], "orang": orang,
            "lokasi": [{"value": s["id"], "label": s.get("name") or s["id"]}
                       async for s in db.warehouse_sites.find({}, {"_id": 0, "id": 1, "name": 1}).sort("name", 1)],
            "peran": [{"value": r, "label": rr.role_label(r, long=True)} for r in rr.role_ids()]}


@router.post("/kanal")
async def buat_kanal(payload: KanalIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "task", "template_manage")
    ent = resolve_requested_entity(await entity_ctx(request), payload.entity_id)
    k = await kanal_svc.buat(actor, payload.model_dump(exclude_none=True), ent)
    await audit(actor.get("name", ""), "create", "kerja_kanal", k["id"], {"nama": k["nama"], "cakupan": k["cakupan"]}, scope_entity_id=ent)
    return k


@router.patch("/kanal/{kanal_id}")
async def ubah_kanal(kanal_id: str, payload: KanalIn, request: Request) -> Dict[str, Any]:
    await require_permission(request, "task", "template_manage")
    actor, k = await _kanal(request, kanal_id)
    k2 = await kanal_svc.ubah(k, payload.model_dump(exclude_none=True))
    await audit(actor.get("name", ""), "update", "kerja_kanal", kanal_id, {"nama": k2["nama"], "arsip": k2["arsip"]},
                scope_entity_id=k["entity_id"])
    return k2
