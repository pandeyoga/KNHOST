"""G4-A (Kartu Bagian 1) — pintu baca daftar kartu pemasok, berhalaman (`services/supplier_card_lists.py`).

  GET /api/suppliers/{id}/card/tagihan       vendor_bill.view ATAU expense_bill.view (G4-C: baris per jenis hutang)
  GET /api/suppliers/{id}/card/pembayaran    vendor_bill.view ATAU expense_bill.view (riwayat, tanpa saringan Terbuka)
  GET /api/suppliers/{id}/card/kontrabon     contra_bon.view
  GET /api/suppliers/{id}/card/po            purchase_order.view
  GET /api/suppliers/{id}/card/retur         purchase_return.view
  GET /api/suppliers/{id}/card/biaya_masuk   landed_cost.view          (riwayat, tanpa saringan Terbuka)
  GET /api/suppliers/{id}/card/penerimaan    goods_receipt.view ATAU purchase_order.view (pagar lokasi daftar GRN)
  GET /api/suppliers/{id}/statement[.pdf]    vendor_bill.view ATAU expense_bill.view (+ document.print) — G5-A T5
                                             rekening koran pemasok (akun per jenis hutang yang terlihat)
  GET /api/suppliers/{id}/net-position       vendor_bill.view ATAU expense_bill.view — G5-A T6 posisi bersih per PT
                                             (tagihan & uang muka per jenis hutang yang terlihat)
      ?state=all|open&page&page_size&q

Satu rute per daftar dengan izin tertulis di handler (Z1) — peta endpoint → izin dan cermin U15 membaca pasangan yang
sama dengan `supplier_card_lists.SUPPLIER_LISTS`. Urutan periksa: izin daftar (403) → pemasok ada (404) →
`assert_entity_access` pemasok (403). PT = PT sesi (`resolve_scope_ids`; Semua PT = semua PT yang ditugaskan).
Bawaan 10 baris per halaman; daftar lain di bawah `card/` = 404.

G4-C (VB-1, M25) — kartu pemasok NON-PRODUK tanpa `vendor_biaya.view` = 404 (sama dengan `/suppliers/{id}/360`);
tagihan, pembayaran, dan kontrabon disaring per jenis hutang yang terlihat pelaku (`services/supplier_card_lists.py`).
G5 perbaikan akhir (I-1, M-3) — rekening koran & posisi bersih memakai pagar yang SAMA: non-produk tanpa
`vendor_biaya.view` = 404, izin "salah satu" jenis hutang, dan isinya per jenis yang terlihat
(`vendor_kind.jenis_terlihat`).
"""
import asyncio
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, Query, Request

from db import db
from dependencies import require_any_permission, require_permission
from entity_scope import assert_entity_access, entity_ctx, resolve_scope_ids
from pagination import get_page_params
from services import supplier_card_lists as scl

router = APIRouter(prefix="/api")
STATE = Query("all", pattern="^(all|open)$")


async def _jalankan(request: Request, actor: Dict[str, Any], supplier_id: str, daftar: str,
                    state: str) -> Dict[str, Any]:
    sup = await db.suppliers.find_one({"id": supplier_id}, {"_id": 0, "id": 1, "entity_id": 1, "vendor_kind": 1})
    if not sup:
        raise HTTPException(status_code=404, detail="Pemasok tidak ditemukan.")
    from routers.suppliers import _tolak_non_produk_tanpa_izin
    await _tolak_non_produk_tanpa_izin(actor, sup)   # G4-C (VB-1)
    ctx = await entity_ctx(request)
    assert_entity_access(sup, "suppliers", ctx)
    page, page_size, q, _sort = get_page_params(request, default_size=10)
    if daftar in scl.TANPA_SARINGAN:
        state = "all"
    return await scl.PEMBANGUN[daftar](supplier_id, resolve_scope_ids(ctx, None), actor, ctx, state=state, page=page,
                                       page_size=page_size, q=q)


@router.get("/suppliers/{supplier_id}/card/tagihan")
async def card_tagihan(supplier_id: str, request: Request, state: str = STATE) -> Dict[str, Any]:
    actor = await require_any_permission(request, [("vendor_bill", "view"), ("expense_bill", "view")])
    return await _jalankan(request, actor, supplier_id, "tagihan", state)


@router.get("/suppliers/{supplier_id}/card/pembayaran")
async def card_pembayaran(supplier_id: str, request: Request, state: str = STATE) -> Dict[str, Any]:
    actor = await require_any_permission(request, [("vendor_bill", "view"), ("expense_bill", "view")])
    return await _jalankan(request, actor, supplier_id, "pembayaran", state)


@router.get("/suppliers/{supplier_id}/card/kontrabon")
async def card_kontrabon(supplier_id: str, request: Request, state: str = STATE) -> Dict[str, Any]:
    actor = await require_permission(request, "contra_bon", "view")
    return await _jalankan(request, actor, supplier_id, "kontrabon", state)


@router.get("/suppliers/{supplier_id}/card/po")
async def card_po(supplier_id: str, request: Request, state: str = STATE) -> Dict[str, Any]:
    actor = await require_permission(request, "purchase_order", "view")
    return await _jalankan(request, actor, supplier_id, "po", state)


@router.get("/suppliers/{supplier_id}/card/retur")
async def card_retur(supplier_id: str, request: Request, state: str = STATE) -> Dict[str, Any]:
    actor = await require_permission(request, "purchase_return", "view")
    return await _jalankan(request, actor, supplier_id, "retur", state)


@router.get("/suppliers/{supplier_id}/card/biaya_masuk")
async def card_biaya_masuk(supplier_id: str, request: Request, state: str = STATE) -> Dict[str, Any]:
    actor = await require_permission(request, "landed_cost", "view")
    return await _jalankan(request, actor, supplier_id, "biaya_masuk", state)


@router.get("/suppliers/{supplier_id}/card/penerimaan")
async def card_penerimaan(supplier_id: str, request: Request, state: str = STATE) -> Dict[str, Any]:
    actor = await require_any_permission(request, [("goods_receipt", "view"), ("purchase_order", "view")])
    return await _jalankan(request, actor, supplier_id, "penerimaan", state)


# ─── G5-A (Kartu Bagian 2, E5) — rekening koran & posisi bersih pemasok ─────────────────────────────────────────────
PESAN_RK_PEMASOK = ("Anda belum punya akses untuk melihat rekening koran pemasok. Minta Admin menambahkan akses "
                    "'Hutang'.")
PESAN_CETAK = "Anda belum punya akses untuk mencetak dokumen. Minta Admin menambahkan akses 'Dokumen & Cetak'."
#: G5 perbaikan akhir (I-1, M-3) — izin rute = salah satu izin lihat jenis hutang (sama dengan bagian tagihan kartu).
IZIN_RK_PEMASOK = [("vendor_bill", "view"), ("expense_bill", "view")]


async def _izin_rk(request: Request) -> Dict[str, Any]:
    return await require_any_permission(request, IZIN_RK_PEMASOK, detail=PESAN_RK_PEMASOK)


async def _pemasok_berpagar(request: Request, actor: Dict[str, Any], supplier_id: str) -> Dict[str, Any]:
    """Pemasok ada (404) → non-produk tanpa `vendor_biaya.view` = 404 (G4-C VB-1, sama dengan `/360`) → PT (403)."""
    sup = await db.suppliers.find_one({"id": supplier_id}, {"_id": 0, "id": 1, "entity_id": 1, "name": 1, "code": 1,
                                                            "vendor_kind": 1})
    if not sup:
        raise HTTPException(status_code=404, detail="Pemasok tidak ditemukan.")
    from routers.suppliers import _tolak_non_produk_tanpa_izin
    await _tolak_non_produk_tanpa_izin(actor, sup)   # G5 perbaikan akhir (I-1)
    assert_entity_access(sup, "suppliers", await entity_ctx(request))
    return sup


async def _rekening_pemasok(request: Request, actor: Dict[str, Any], supplier_id: str, entity_id: Optional[str],
                            date_from: Optional[str], date_to: Optional[str]) -> Dict[str, Any]:
    from entity_scope import resolve_requested_entity
    from services import party_statement_service as pss
    from services import vendor_kind as vk
    await _pemasok_berpagar(request, actor, supplier_id)
    ctx = await entity_ctx(request)
    req = (entity_id or "").strip()
    if req == "all" or (not req and ctx.view_all):
        raise HTTPException(status_code=400, detail="Pilih satu PT untuk rekening koran.")
    eid = resolve_requested_entity(ctx, req or None)
    try:
        return await pss.rekening_pemasok(supplier_id, eid, date_from, date_to, terlihat=await vk.jenis_terlihat(actor))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/suppliers/{supplier_id}/statement")
async def supplier_statement(supplier_id: str, request: Request, entity_id: Optional[str] = None,
                             date_from: Optional[str] = Query(None, alias="from"),
                             date_to: Optional[str] = Query(None, alias="to")) -> Dict[str, Any]:
    """G5-A T5 — rekening koran pemasok satu PT (hutang · uang muka · posisi bersih, dari buku besar). `vendor_bill.view`
    atau `expense_bill.view` (G5 perbaikan akhir I-1/M-3; akun per jenis yang terlihat); Semua PT → 400."""
    actor = await _izin_rk(request)
    return await _rekening_pemasok(request, actor, supplier_id, entity_id, date_from, date_to)


@router.get("/suppliers/{supplier_id}/statement.pdf")
async def supplier_statement_pdf(supplier_id: str, request: Request, entity_id: Optional[str] = None,
                                 date_from: Optional[str] = Query(None, alias="from"),
                                 date_to: Optional[str] = Query(None, alias="to"),
                                 format: str = Query("pdf", pattern="^(pdf|html)$")):
    """G5-A T5 — cetak rekening koran pemasok (+ `document.print`; nominal kelompok hutang per pembaca)."""
    from fastapi.responses import HTMLResponse, Response
    from services import party_statement_service as pss
    actor = await _izin_rk(request)
    await require_permission(request, "document", "print", detail=PESAN_CETAK)
    st = await _rekening_pemasok(request, actor, supplier_id, entity_id, date_from, date_to)
    html = await pss.html(st, "pemasok", viewer=actor)
    if format == "html":
        return HTMLResponse(content=html)
    from services.pdf_engine import render_pdf
    from services.samar_berkas import html_terlihat
    try:
        pdf, _engine = await asyncio.to_thread(render_pdf, await html_terlihat(html))
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"Gagal membuat PDF rekening koran: {exc}") from exc
    nama = f"rekening-koran-pemasok-{(st['supplier'].get('code') or supplier_id)}-{st['from']}-{st['to']}.pdf"
    return Response(content=pdf, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{nama.replace("/", "-")}"'})


@router.get("/suppliers/{supplier_id}/net-position")
async def supplier_net_position(supplier_id: str, request: Request) -> Dict[str, Any]:
    """G5-A T6 (E5) — posisi bersih kepala kartu pemasok per PT sesi (Semua PT = baris per PT, tanpa dijumlah):
    hutang − (nota debit belum dipotong + uang muka pemasok). `vendor_bill.view` atau `expense_bill.view`; tagihan &
    uang muka per jenis hutang yang terlihat (G5 perbaikan akhir I-1/M-3)."""
    from services import party_statement_service as pss
    from services import vendor_kind as vk
    actor = await _izin_rk(request)
    await _pemasok_berpagar(request, actor, supplier_id)
    return await pss.posisi_pemasok(supplier_id, resolve_scope_ids(await entity_ctx(request), None),
                                    terlihat=await vk.jenis_terlihat(actor))
