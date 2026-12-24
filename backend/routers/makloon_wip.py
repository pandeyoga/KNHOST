"""G2-F (MK-4 dimajukan) — stok WIP di mitra makloon: posisi per mitra × SPK × tahap, rantai lintas SPK, catatan progres.

Router sendiri (bukan `routers/makloon_orders.py`) supaya pemantauan tidak bercampur dengan pembuatan/validasi SPK.
Wewenang hanya dari izin: lihat = `makloon_order.view`; kolom nilai = `costing.view`; catat progres =
`makloon_order.update`. Entitas = entitas dokumen (`assert_entity_access`) / cakupan daftar (`resolve_list_scope`).
"""
from typing import Any, Dict, Optional

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from db import db
from dependencies import audit, has_permission, require_permission
from entity_scope import assert_entity_access, cakupan_daftar, entity_ctx, proyeksi_pagar, resolve_scope_ids
from services import makloon_wip_service as wip

router = APIRouter(prefix="/api")


@router.get("/makloon-wip")
async def list_wip(request: Request, entity_id: Optional[str] = None, line: Optional[str] = None, q: str = "",
                   makloon_id: str = "", tenggat: str = "", sort: str = "umur",
                   artikel: str = "") -> Dict[str, Any]:
    """Tambahan pemilik 4 — kain yang sedang di mitra: per mitra × SPK × tahap (dikirim, kembali, sisa qty & roll, umur,
    tenggat, janji/progres, ETA, estimasi hasil). Kolom nilai (bahan + jasa diterima) hanya untuk pemegang `costing.view`
    (izin lihat HPP yang sudah ada); tanpa izin itu server tidak mengirim angkanya."""
    actor = await require_permission(request, "makloon_order", "view")
    ctx = await entity_ctx(request)
    query = await cakupan_daftar("makloon_orders", {}, ctx, entity_id)
    from services import line_scope as _lines
    query = _lines.narrow(query, actor, line)   # FASE L — pagar & penyaring lini (sama dengan daftar Order Makloon)
    active = getattr(ctx, "active_entity_id", "") or ""
    return await wip.posisi_di_mitra(query, nilai_terlihat=await has_permission(actor, "costing", "view"), q=q,
                                     makloon_id=makloon_id, tenggat=tenggat, sort=sort, artikel=artikel,
                                     active_entity="" if active == "all" else active)


@router.get("/makloon-wip/rantai/{mko_id}")
async def chain(mko_id: str, request: Request) -> Dict[str, Any]:
    """N10-05 / O10-3 — satu tampilan rantai SPK terpisah per tahap (benang → greige → PFD/PFP → jadi) dengan posisi saat
    ini, ditelusuri dari roll hasil yang dikirim ke SPK berikutnya."""
    await require_permission(request, "makloon_order", "view")
    ctx = await entity_ctx(request)
    doc = await db.makloon_orders.find_one({"id": mko_id}, proyeksi_pagar("makloon_orders"))
    if not doc:
        raise HTTPException(status_code=404, detail="Order makloon tidak ditemukan")
    assert_entity_access(doc, "makloon_orders", ctx)
    return await wip.rantai(mko_id, list(getattr(ctx, "allowed_entity_ids", None) or []))


class ProgressIn(BaseModel):
    progress_pct: Optional[float] = Field(None, ge=0, le=100)
    qty_done: Optional[float] = Field(None, ge=0)
    promised_date: str = Field("", max_length=32)
    note: str = Field("", max_length=300)


@router.post("/makloon-wip/{mko_id}/steps/{seq}/progress")
async def record_progress(mko_id: str, seq: int, payload: ProgressIn, request: Request) -> Dict[str, Any]:
    """O10-2 — catat progres mitra (persen, jumlah selesai, janji kirim baru → perkiraan tiba) di langkah yang kainnya
    sedang di mitra. Tercatat di Riwayat SPK. Tanpa jurnal. Jawaban = ringkasan langkah tanpa nilai uang."""
    actor = await require_permission(request, "makloon_order", "update")
    ctx = await entity_ctx(request)
    doc = await db.makloon_orders.find_one({"id": mko_id}, proyeksi_pagar("makloon_orders"))
    if not doc:
        raise HTTPException(status_code=404, detail="Order makloon tidak ditemukan")
    assert_entity_access(doc, "makloon_orders", ctx)
    out = await wip.catat_progres(mko_id, seq, payload.model_dump(), actor)
    await audit(actor.get("name", ""), "makloon_progress_recorded", "makloon_order", mko_id,
                {"step_seq": seq, **{k: v for k, v in out["catatan"].items() if k not in ("by", "by_id", "at")}})
    # G2-fix (tinjauan akhir makloon Minor 6) — ringkasan langkah tanpa angka uang (dulu rincian SPK penuh).
    return await wip.ringkasan_progres(mko_id)


async def _dokumen_terbaca(mko_id: str, request: Request) -> None:
    """Entitas dokumen SPK harus dalam cakupan pelaku (404 bila SPK tidak ada)."""
    ctx = await entity_ctx(request)
    doc = await db.makloon_orders.find_one({"id": mko_id}, proyeksi_pagar("makloon_orders"))
    if not doc:
        raise HTTPException(status_code=404, detail="Order makloon tidak ditemukan")
    assert_entity_access(doc, "makloon_orders", ctx)


@router.get("/makloon-wip/rantai-artikel/{product_id}")
async def article_chain(product_id: str, request: Request, entity_id: Optional[str] = None) -> Dict[str, Any]:
    """MK-4 / O11-1 — rantai artikel benang → greige → PFD/PFP → jadi untuk satu produk dengan posisi tiap mata rantai
    (stok gudang · di mitra · menuju). Izin `makloon_order.view`; angka stok gudang hanya untuk `inventory.view`; nilai
    hanya untuk `costing.view`. Cakupan PT = sama dengan daftar posisi."""
    actor = await require_permission(request, "makloon_order", "view")
    ctx = await entity_ctx(request)
    query = await cakupan_daftar("makloon_orders", {}, ctx, entity_id)
    from services import line_scope as _lines
    query = _lines.narrow(query, actor, None)
    out = await wip.rantai_artikel(
        product_id, query=query, entity_ids=resolve_scope_ids(ctx, entity_id),
        nilai_terlihat=await has_permission(actor, "costing", "view"),
        gudang_terlihat=await has_permission(actor, "inventory", "view"))
    if out is None:
        raise HTTPException(status_code=404, detail="Produk tidak ditemukan")
    return out


@router.get("/makloon-wip/{mko_id}/progress")
async def progress_history(mko_id: str, request: Request) -> Dict[str, Any]:
    """N10-06 — riwayat catatan progres SPK (semua langkah, terbaru dulu): siapa, kapan, isi, lampiran. Tanpa angka uang."""
    await require_permission(request, "makloon_order", "view")
    await _dokumen_terbaca(mko_id, request)
    return await wip.riwayat_progres(mko_id)


@router.post("/makloon-wip/{mko_id}/steps/{seq}/progress/{note_id}/lampiran")
async def upload_progress_attachment(mko_id: str, seq: int, note_id: str, request: Request,
                                     file: UploadFile = File(...)) -> Dict[str, Any]:
    """O10-2 — lampiran opsional (foto/PDF) pada catatan progres. Izin `makloon_order.update`; paling banyak 3 per catatan."""
    actor = await require_permission(request, "makloon_order", "update")
    await _dokumen_terbaca(mko_id, request)
    data = await file.read()
    att = await wip.tambah_lampiran(mko_id, seq, note_id, file.filename or "", file.content_type or "", data, actor)
    await audit(actor.get("name", ""), "makloon_progress_attachment", "makloon_order", mko_id,
                {"step_seq": seq, "note_id": note_id, "filename": att["filename"], "size": att["size"]})
    return att


@router.get("/makloon-wip/{mko_id}/progress/{note_id}/lampiran/{att_id}")
async def get_progress_attachment(mko_id: str, note_id: str, att_id: str, request: Request,
                                  download: bool = False) -> Response:
    await require_permission(request, "makloon_order", "view")
    await _dokumen_terbaca(mko_id, request)
    att, data = await wip.ambil_lampiran(mko_id, note_id, att_id)
    from services.return_attachment_service import disposition
    return Response(content=data, media_type=att.get("content_type") or "application/octet-stream",
                    headers={"Content-Disposition": disposition(att, download)})
