"""G1-B (TAX-S, 14-RB-04) — Setor pajak: PPN, PPh 23, PPh 4(2), dan jenis tambahan per PT (tab Pajak › PPN & PPh ›
Setor pajak). Layanan: `services/tax_remittance_service.py`.

Izin (`02_STANDAR.md` §3, Z1 — pernyataan pertama handler): `tax_remittance.view` daftar/rincian/kewajiban/jenis;
`tax_remittance.create` buat & ubah draf (dan NTPN sesudah diposting), lampiran; `tax_remittance.post` posting (kas
keluar + jurnal Dr hutang pajak / Cr kas-bank); `tax_remittance.void` batal (draf tanpa jurnal; diposting = jurnal balik).
Entitas (N1): buat = PT aktif (bukan "Semua PT"); aksi berdokumen = PT dokumen, diadu dengan cakupan pengguna
(`guard_doc`). Uang (N4): awalan `/api/tax/remittances` di `IDEMPOTENT_PREFIXES`.
"""
from typing import Any, Dict, Optional

from fastapi import APIRouter, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel

from core_utils import rupiah
from db import db
from dependencies import audit, require_permission
from entity_scope import entity_ctx, guard_doc, resolve_list_scope
from services import tax_remittance_service as svc

router = APIRouter(prefix="/api")
BASE = "/tax/remittances"


class SetorPajakInput(BaseModel):
    jenis: str = ""
    masa: str = ""
    nominal: Any = None
    tanggal_setor: str = ""
    account_id: str = ""
    cash_type: str = "kas_besar"
    ntpn: str = ""
    catatan: str = ""


class SetorPajakUbah(BaseModel):
    jenis: Optional[str] = None
    masa: Optional[str] = None
    nominal: Optional[Any] = None
    tanggal_setor: Optional[str] = None
    account_id: Optional[str] = None
    cash_type: Optional[str] = None
    ntpn: Optional[str] = None
    catatan: Optional[str] = None


class AlasanInput(BaseModel):
    reason: str = ""


def _http(e: Exception) -> HTTPException:
    """Keadaan dokumen/pengaturan & periode tertutup = 409; isian = 400; tidak ditemukan = 404."""
    from services import gl_service as gl
    if isinstance(e, (svc.SetorPajakConflict, gl.ClosedPeriodError)):
        return HTTPException(status_code=409, detail=str(e))
    if isinstance(e, svc.SetorPajakNotFound):
        return HTTPException(status_code=404, detail=str(e))
    return HTTPException(status_code=400, detail=str(e))


async def _pt_aktif(request: Request, aksi: str) -> str:
    ctx = await entity_ctx(request)
    if ctx.view_all or not ctx.active_entity_id or ctx.active_entity_id == "all":
        raise HTTPException(status_code=400, detail=f"Pilih satu PT dulu untuk {aksi}.")
    return ctx.active_entity_id


async def _dokumen(request: Request, sid: str, *, tulis: bool = True) -> Dict[str, Any]:
    doc = await db[svc.COLL].find_one({"id": sid}, {"_id": 0})
    await guard_doc(request, svc.COLL, doc, strict=tulis, not_found="Setor pajak tidak ditemukan")
    return doc


@router.get(BASE)
async def list_setor_pajak(request: Request, masa: Optional[str] = Query(None), jenis: Optional[str] = Query(None),
                           status: Optional[str] = Query(None), entity_id: Optional[str] = Query(None),
                           page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=200)) -> Dict[str, Any]:
    await require_permission(request, "tax_remittance", "view")
    scope = resolve_list_scope(svc.COLL, {}, await entity_ctx(request), entity_id)
    try:
        return await svc.daftar(scope, masa=masa or "", jenis=jenis or "", status=status or "", page=page,
                                page_size=page_size)
    except ValueError as e:
        raise _http(e)


@router.get(f"{BASE}/jenis")
async def jenis_setor_pajak(request: Request) -> Dict[str, Any]:
    """Jenis aktif PT aktif + akun hutang yang sedang dipetakan (`akun_siap` False = posting akan ditolak)."""
    await require_permission(request, "tax_remittance", "view")
    ctx = await entity_ctx(request)
    eid = "" if ctx.view_all else (ctx.active_entity_id or "")
    return {"entity_id": eid, "items": await svc.jenis_untuk_layar(eid or None)}


@router.get(f"{BASE}/outstanding")
async def kewajiban_setor_pajak(request: Request, period: str = Query(...)) -> Dict[str, Any]:
    """Per jenis aktif PT aktif: kewajiban masa itu menurut buku besar, sudah disetor, sisa (bantuan isi nominal)."""
    await require_permission(request, "tax_remittance", "view")
    eid = await _pt_aktif(request, "melihat kewajiban setor pajak")
    try:
        return await svc.kewajiban(eid, period)
    except ValueError as e:
        raise _http(e)


@router.get(f"{BASE}/{{sid}}")
async def get_setor_pajak(request: Request, sid: str) -> Dict[str, Any]:
    await require_permission(request, "tax_remittance", "view")
    from core_utils import safe_doc
    return safe_doc(await _dokumen(request, sid, tulis=False))


@router.post(BASE)
async def create_setor_pajak(request: Request, body: SetorPajakInput) -> Dict[str, Any]:
    """Draf setor pajak di PT aktif (tanpa kas, tanpa jurnal). Kirim ulang berkunci sama = draf yang sama."""
    actor = await require_permission(request, "tax_remittance", "create")
    eid = await _pt_aktif(request, "membuat setor pajak")
    from idempotency import HEADER as _IDEM
    try:
        doc = await svc.buat_draf(eid, body.model_dump(), actor, idem_key=(request.headers.get(_IDEM) or "").strip())
    except ValueError as e:
        raise _http(e)
    await audit(actor["name"], "tax_remittance_created", svc.COLL, doc["id"],
                {"number": doc.get("number"), "jenis": doc.get("jenis"), "masa": doc.get("masa"),
                 "nominal": doc.get("nominal")}, scope_entity_id=eid)
    return doc


@router.patch(f"{BASE}/{{sid}}")
async def update_setor_pajak(request: Request, sid: str, body: SetorPajakUbah) -> Dict[str, Any]:
    """Ubah draf (semua isian) atau NTPN setoran yang sudah diposting."""
    actor = await require_permission(request, "tax_remittance", "create")
    await _dokumen(request, sid)
    try:
        doc = await svc.ubah(sid, body.model_dump(exclude_none=True), actor)
    except ValueError as e:
        raise _http(e)
    await audit(actor["name"], "tax_remittance_updated", svc.COLL, sid,
                {"number": doc.get("number"), "fields": sorted(body.model_dump(exclude_none=True))},
                scope_entity_id=doc.get("entity_id"))
    return doc


@router.post(f"{BASE}/{{sid}}/post")
async def post_setor_pajak(request: Request, sid: str) -> Dict[str, Any]:
    """Posting: kas keluar dari rekening sumber + jurnal Dr hutang pajak jenisnya / Cr kas-bank (akun dari Pemetaan Akun
    PT; kosong → 409). Jurnal gagal → 409, kas tersimpan dan diulang dari Posting Gagal ("Transaksi Kas")."""
    actor = await require_permission(request, "tax_remittance", "post")
    await _dokumen(request, sid)
    try:
        doc = await svc.posting(sid, actor)   # audit `tax_remittance_posted` ditulis layanannya, sekali saat jadi `diposting`
    except ValueError as e:
        raise _http(e)
    potret = doc.get("potret_kewajiban") or {}
    if float(potret.get("selisih") or 0) > 0.005:   # PP-14 (PG-600) — melebihi hutang masanya: boleh, tetapi disebut
        doc["peringatan"] = (f"Setoran ini {rupiah(potret['selisih'])} lebih besar daripada sisa kewajiban masa {doc.get('masa') or ''} "
                             f"({rupiah(potret.get('sisa') or 0)}). Periksa apakah masa atau nominalnya benar; bila keliru, batalkan setorannya.")
    return doc


@router.post(f"{BASE}/{{sid}}/void")
async def void_setor_pajak(request: Request, sid: str, body: AlasanInput) -> Dict[str, Any]:
    """Batal (alasan ≥ `payment.alasan_min_huruf` huruf, bawaan 5): draf tanpa jurnal; diposting = kas setoran
    dibatalkan dan jurnalnya dibalik bertanggal setor (P7). Kas yang sudah dicocokkan dengan mutasi bank menahan batal
    (409)."""
    actor = await require_permission(request, "tax_remittance", "void")
    await _dokumen(request, sid)
    try:
        doc = await svc.batal(sid, actor, body.reason)
    except ValueError as e:
        raise _http(e)
    await audit(actor["name"], "tax_remittance_voided", svc.COLL, sid,
                {"number": doc.get("number"), "jenis": doc.get("jenis"), "masa": doc.get("masa"),
                 "nominal": doc.get("nominal"), "void_journal_number": doc.get("void_journal_number")},
                reason=body.reason, scope_entity_id=doc.get("entity_id"))
    return doc


# ─── Lampiran bukti setor (opsional) ─────────────────────────────────────────────────────────────────────────────────
@router.post(f"{BASE}/{{sid}}/attachments")
async def upload_lampiran_setor_pajak(request: Request, sid: str, file: UploadFile = File(...)) -> Dict[str, Any]:
    """Unggah bukti setor (JPG, PNG, WEBP, GIF, PDF ≤ 10 MB) saat draf atau sesudah diposting."""
    actor = await require_permission(request, "tax_remittance", "create")
    doc = await _dokumen(request, sid)
    data = await file.read()
    try:
        att = await svc.tambah_lampiran(sid, file.filename or "", file.content_type or "", data, actor)
    except ValueError as e:
        raise _http(e)
    await audit(actor["name"], "tax_remittance_attachment_added", svc.COLL, sid,
                {"attachment_id": att["id"], "filename": att["filename"]}, scope_entity_id=doc.get("entity_id"))
    return att


@router.get(f"{BASE}/{{sid}}/attachments/{{att_id}}")
async def get_lampiran_setor_pajak(request: Request, sid: str, att_id: str, download: bool = False) -> Response:
    await require_permission(request, "tax_remittance", "view")
    await _dokumen(request, sid, tulis=False)
    try:
        att, data = await svc.ambil_lampiran(sid, att_id)
    except ValueError as e:
        raise _http(e)
    from services.return_attachment_service import kepala_berkas
    return Response(content=data, media_type=att.get("content_type") or "application/octet-stream",
                    headers=kepala_berkas(att, download))


@router.delete(f"{BASE}/{{sid}}/attachments/{{att_id}}")
async def delete_lampiran_setor_pajak(request: Request, sid: str, att_id: str) -> Dict[str, Any]:
    """Hapus lampiran — hanya saat draf."""
    actor = await require_permission(request, "tax_remittance", "create")
    await _dokumen(request, sid)
    try:
        doc = await svc.hapus_lampiran(sid, att_id, actor)
    except ValueError as e:
        raise _http(e)
    await audit(actor["name"], "tax_remittance_attachment_deleted", svc.COLL, sid, {"attachment_id": att_id},
                scope_entity_id=doc.get("entity_id"))
    return doc
