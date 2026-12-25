"""Documents router: templates CRUD + document generation + barcode labels.

FASE G-4 menambahkan lapisan **relasi dokumen tersimpan** (`refs[]`):
`/documents/trace/...` (graf dari jangkar mana pun), `/documents/refs/...`,
pencarian dokumen lintas jenis, dan backfill idempotent untuk data lama.
"""
from typing import Any, Dict, FrozenSet, List, Tuple
from fastapi import APIRouter, Body, HTTPException, Query, Request
from fastapi.responses import HTMLResponse
from pymongo import ReturnDocument
import doc_status_registry as kamus_status
from db import db
from dependencies import require_any_permission, require_permission, audit, current_user, permission_matrix
from core_utils import new_id, now_iso, safe_doc
from schemas import BarcodeGenerate, DocumentGenerate, GenericPatch, TemplatePayload
from services.inventory_service import render_order_html
from services.document_relations_service import build_relations, SUPPORTED as RELATION_TYPES
from services import master_status
from services import doc_events, doc_refs_service as refs_svc, dokumen_kerja
from services import owner_scope   # G1-E — cakupan pemilik (toko & pesanan sendiri) satu pintu
from entity_scope import entity_ctx, pastikan_akses, resolve_scope_ids

router = APIRouter(prefix="/api")

# Permission module per anchor doc-type (EPIC6 document hub / process timeline).
_RELATION_PERMISSION = {"sales_order": "order", "purchase_order": "purchase_order"}

# ─── FASE E-0 (E0.8c / L18-L19) — pagar entitas untuk dokumen ────────────────
# Bukti audit: sales CV Kanda Suka bisa MENCETAK Surat Jalan `SO-0007` milik
# PT Kain Suka Cita (HTTP 200, HTML lengkap) dan sales KSC bisa melihat jejak
# `SO-0002` Kanda beserta nama pelanggannya. Cetak/jejak dokumen PT lain kini 404.
#
# Peta jenis dokumen → koleksi tempat entitasnya disimpan.
_DOC_COLLECTION = {
    "sales_order": "sales_orders", "purchase_order": "purchase_orders",
    "purchase_requisition": "purchase_requisitions", "shipment": "shipments",
    "tax_invoice": "tax_invoices", "tax_invoice_in": "tax_invoices_in",
    "ar_receipt": "ar_receipts", "sales_return": "sales_returns",
    "purchase_return": "purchase_returns", "vendor_bill": "vendor_bills",
    "credit_note": "credit_notes", "contra_bon": "contra_bons",
    "interco_transaction": "interco_transactions", "interco_return": "interco_returns",
    "penalty": "penalties", "payment_plan": "payment_plans",
    "makloon_order": "makloon_orders", "special_order": "special_orders",
    "landed_cost": "landed_costs", "wms_task": "wms_tasks",
    "warehouse_transfer": "warehouse_transfers", "rfq": "rfqs",
}

# Koleksi yang mungkin memuat satu `source_id` dokumen cetak (Surat Jalan / Invoice).
_PRINTABLE_SOURCES = ("sales_orders", "shipments", "wms_tasks", "purchase_orders")


async def _assert_doc_entity(request: Request, doc_type: str, doc_id: str) -> None:
    """404 bila dokumen jangkar bukan milik entitas yang boleh dilihat pengguna.

    PK-44 — koleksi diambil dari peta jenis dokumen (`doc_refs_service.DOC_TYPES`) lebih dulu, supaya jenis yang baru
    didaftarkan (penggajian, PD, LPJ, aset tetap) langsung terpagar PT; `_DOC_COLLECTION` tinggal untuk jenis di luar
    peta. (Peta lama menulis `landed_cost` → `landed_costs`, koleksi yang tidak ada: jejak Biaya Masuk selalu 404.)

    G1-E — sesudah PT, pagar pemilik dokumennya (`owner_scope.pagari_jejak`, 403 untuk peran bercakupan terbatas)."""
    coll = (refs_svc.DOC_TYPES.get(doc_type) or {}).get("collection") or _DOC_COLLECTION.get(doc_type)
    if not coll:
        return
    ctx = await entity_ctx(request)
    doc = await db[coll].find_one({"id": doc_id}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="Dokumen tidak ditemukan")
    ids = set(resolve_scope_ids(ctx))
    involved = {doc.get("entity_id"), doc.get("owner_entity_id"),
                doc.get("source_entity_id"), doc.get("dest_entity_id")}
    involved = {e for e in involved if e}
    if ctx.lintas_pt_gudang and involved and not (involved & set(ctx.pt_tugas)):   # G3-A — PT lain: barangnya di gudangnya
        await pastikan_akses({**doc, "entity_id": doc.get("entity_id") or sorted(involved & ids or involved)[0]}, coll, ctx)
    elif involved and not (involved & ids):
        raise HTTPException(status_code=404,
                            detail="Dokumen tidak ditemukan untuk entitas ini")
    if not involved:
        await pastikan_akses(doc, coll, ctx)
    await owner_scope.pagari_jejak(ctx.user, coll, doc)


async def _assert_printable_entity(request: Request, source_id: str) -> None:
    """Pagar entitas untuk `documents/preview|generate` yang hanya menerima `source_id`."""
    ctx = await entity_ctx(request)
    ids = set(resolve_scope_ids(ctx))
    for coll in _PRINTABLE_SOURCES:
        doc = await db[coll].find_one({"id": source_id}, {"_id": 0})
        if not doc:
            continue
        ent = doc.get("entity_id") or doc.get("owner_entity_id")
        if ctx.lintas_pt_gudang:
            await pastikan_akses(doc, coll, ctx)
        elif ent and ent not in ids:
            raise HTTPException(status_code=404,
                                detail="Dokumen tidak ditemukan untuk entitas ini")
        await owner_scope.pagari_jejak(ctx.user, coll, doc)
        return


# ─── Tinjauan akhir G3 (C-1) — nominal di mesin cetak lama ────────────────────────────────────────────────────────
# Mesin ini (`render_order_html`) selalu merender pesanan penjualan berharga; dulu hanya `/pdf/render` dan kirim WA yang
# lewat redaktor nominal, sehingga "Admin Sales tanpa harga" membaca faktur utuh dari tombol "Faktur (PPN)". Kini keempat
# rute (generate, cetak tersimpan, pratinjau templat, pratinjau pesanan) menyamarkan setiap "Rp …" per PEMBACA bila
# kelompok jenis cetak padanannya tersembunyi (`nominal_registry.CETAK_LAMA` → `CETAK`); HTML tersimpan tetap asli
# sehingga pemegang izin harga yang membuka dokumen yang sama melihat angka utuh. Pensiun mesin: N3-c (G9-B).
async def _samar_lama(actor: Dict[str, Any], document_type: str, html: Any) -> Tuple[Any, FrozenSet[str]]:
    from services import nominal
    return nominal.samarkan_html(html, nominal.jenis_cetak_lama(document_type),
                                 await nominal.tersembunyi_untuk(actor))


def _html_lama(content: Any, hit: FrozenSet[str]) -> HTMLResponse:
    import nominal_registry as nreg
    out = HTMLResponse(content=content)
    if hit:
        out.headers[nreg.HEADER] = ",".join(sorted(hit))
    return out


async def _viewer_perms(actor: Dict[str, Any]) -> Dict[str, List[str]]:
    """PK-17 (K-18) — izin PERAN pembaca; dipakai `doc_refs_service.redact_node` menyembunyikan nominal dokumen
    yang modul sumbernya tidak boleh dilihat (izin `document.view` saja tidak membuka nilai uang)."""
    from services.nominal import izin_pembaca
    role = actor.get("role") or ""
    return izin_pembaca(role, (await permission_matrix()).get(role))


@router.get("/documents/trace/{doc_type}/{doc_id}")
async def document_trace(doc_type: str, doc_id: str, request: Request,
                         depth: int = Query(0, ge=0, le=8)) -> Dict[str, Any]:
    """FASE G-4 — **Jejak Dokumen**: seluruh rantai dokumen dari jangkar MANA PUN.

    Berbeda dengan `/documents/relations/...` (turunan, hanya SO & PO), endpoint ini
    membaca relasi yang benar-benar TERSIMPAN di `refs[]` sehingga Faktur, Kwitansi,
    Retur, Tagihan Supplier, atau Nota Kredit pun bisa jadi titik masuk penelusuran.
    """
    actor = await require_permission(request, "document", "view")
    await _assert_doc_entity(request, doc_type, doc_id)     # FASE E-0 (L19)
    try:
        return await refs_svc.trace(doc_type, doc_id, depth=depth or None,
                                    viewer_perms=await _viewer_perms(actor), pembaca=actor)
    except refs_svc.RefsError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/documents/trace/{doc_type}/{doc_id}/print")
async def document_trace_print(doc_type: str, doc_id: str, request: Request,
                               depth: int = Query(0, ge=0, le=8), format: str = Query("pdf", pattern="^(pdf|html)$")):
    """Cetak seluruh rantai dokumen (Jejak Dokumen) sebagai SATU PDF untuk audit."""
    from fastapi.responses import Response
    from services.trace_print_service import render_trace
    actor = await require_permission(request, "document", "print")
    await _assert_doc_entity(request, doc_type, doc_id)
    try:
        content, media, doc = await render_trace(doc_type, doc_id, depth or None,
                                                 actor.get("name", ""), fmt=format,
                                                 viewer_perms=await _viewer_perms(actor), pembaca=actor)
    except refs_svc.RefsError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    await audit(actor.get("name", ""), "doc_trace_printed", doc_type, doc_id, {"depth": depth, "format": format})
    if format == "html":
        return HTMLResponse(content=content)
    num = str(doc.get("number") or doc_id).replace("/", "-")
    return Response(content=content, media_type=media,
                    headers={"Content-Disposition": f'attachment; filename="jejak-{num}.pdf"'})


@router.get("/documents/refs/{doc_type}/{doc_id}")
async def document_refs(doc_type: str, doc_id: str, request: Request) -> Dict[str, Any]:
    """Daftar referensi satu dokumen (induk & turunan) + status hidup targetnya."""
    actor = await require_permission(request, "document", "view")
    await _assert_doc_entity(request, doc_type, doc_id)     # FASE E-0 (L19)
    try:
        return await refs_svc.refs_of(doc_type, doc_id, viewer_perms=await _viewer_perms(actor), pembaca=actor)
    except refs_svc.RefsError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


async def pagar_linimasa(request: Request, doc_type: str, doc_id: str) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Pagar linimasa satu dokumen → (pelaku, dokumen). Jenis di luar Jejak Dokumen, seperti kunjungan dan perjalanan kirim,
    memakai pintu dokumennya sendiri (`dokumen_kerja.PINTU`), sama dengan obrolannya (G8-B)."""
    di_jejak = doc_type in refs_svc.DOC_TYPES
    actor = await require_any_permission(request, [("document", "view")] if di_jejak else dokumen_kerja.izin(doc_type))
    meta = kamus_status.JENIS.get(doc_type)
    if not meta:
        raise HTTPException(status_code=404, detail="Jenis dokumen tidak dikenal")
    doc = await db[meta["koleksi"]].find_one({"id": doc_id, **meta["saring"]}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="Dokumen tidak ditemukan")
    if di_jejak:
        await _assert_doc_entity(request, doc_type, doc_id)
    else:
        await dokumen_kerja.periksa(await dokumen_kerja.konteks_sesi(request, doc_type), doc_type, doc)
    return actor, doc


@router.get("/documents/kejadian/{doc_type}/{doc_id}")
async def document_events(doc_type: str, doc_id: str, request: Request) -> Dict[str, Any]:
    """G2-B — linimasa satu dokumen: status dari/ke, kapan, oleh siapa, serta pemegang dan tenggatnya sekarang.

    Pagar sama dengan Jejak Dokumen (`document.view`, PT, pemilik). Jenis di luar Jejak Dokumen terbuka bagi yang bisa
    membuka dokumennya. Catatan mengikuti aturan nominal jejak."""
    if doc_type not in kamus_status.JENIS:   # jenis tanpa status terdaftar: tidak ada linimasa, bukan kesalahan
        await require_permission(request, "document", "view")
        if doc_type not in refs_svc.DOC_TYPES:
            raise HTTPException(status_code=404, detail="Jenis dokumen tidak dikenal")
        return {"doc_type": doc_type, "doc_id": doc_id, "kejadian": []}
    actor, doc = await pagar_linimasa(request, doc_type, doc_id)
    out = await doc_events.linimasa(doc_type, doc)
    perms = await _viewer_perms(actor)
    for k in out["kejadian"]:
        simpul = refs_svc.redact_node({"doc_type": doc_type, "note": k["note"], "amount": None}, perms)
        k["note"] = "" if simpul.get("amount_hidden") else simpul["note"]
    return out


@router.get("/documents/trace-search")
async def document_trace_search(request: Request, q: str = Query("", min_length=0),
                                entity_id: str = Query(""),
                                limit: int = Query(20, ge=1, le=50)) -> List[Dict[str, Any]]:
    """Cari dokumen lintas jenis (nomor / pelanggan / supplier) untuk layar Jejak Dokumen."""
    actor = await require_permission(request, "document", "view")
    ctx = await entity_ctx(request)
    ids = resolve_scope_ids(ctx, entity_id or None)
    perms = await _viewer_perms(actor)
    # Pencarian lintas-jenis hanya di dalam entitas yang boleh dilihat (FASE E-0/L19).
    from services.data_scope import sekali_hitung
    out = []
    with sekali_hitung():   # G1-E — id pesanan & toko milik pembaca dibaca sekali untuk ±20 jenis dokumen
        for eid in ids:
            out.extend(await refs_svc.search(q, limit=limit, entity_id=eid, viewer_perms=perms, pembaca=actor))
    if len((q or "").strip()) < 2:   # M42 — daftar terbaru lintas PT diurut tanggal
        out.sort(key=lambda n: str(n.get("date") or ""), reverse=True)
    return out[:limit]


@router.get("/documents/ref-types")
async def document_ref_types(request: Request) -> Dict[str, Any]:
    """Jenis dokumen yang ikut dalam graf relasi + kosakata relasinya (untuk UI)."""
    await require_permission(request, "document", "view")
    types = [{"doc_type": m["doc_type"], "label": m["label"], "order": m["order"],
              "needs_parent": m["needs_parent"], "view": m["view"], "tab": m["tab"]}
             for m in sorted(refs_svc.DOC_TYPES.values(), key=lambda x: x["order"])]
    return {"types": types, "rel_labels": refs_svc.REL_LABEL}


@router.post("/documents/refs/backfill")
async def document_refs_backfill(request: Request,
                                 dry_run: bool = Query(True)) -> Dict[str, Any]:
    """Bentuk relasi dokumen lama dari kolom penghubung yang sudah ada (idempotent).

    `dry_run=true` (default) hanya MENGHITUNG; tidak ada satu pun dokumen berubah.
    """
    actor = await require_permission(request, "pdf_template", "manage")
    result = await refs_svc.backfill(dry_run=dry_run)
    if not dry_run:
        await audit(actor.get("name", ""), "doc_refs_backfill", "document", "refs", result)
    return result


@router.get("/documents/relations/{doc_type}/{doc_id}")
async def document_relations(doc_type: str, doc_id: str, request: Request) -> Dict[str, Any]:
    """EPIC6 — Graf relasi antar-dokumen (process timeline / document hub).

    sales_order → SpecialOrder*/SO/Shipment/Faktur/AR/Komisi.
    purchase_order → PR/PO/GRN/LandedCost/VendorBill. Stage kosong tetap dikembalikan
    (no dead-end). RBAC mengikuti modul anchor (order vs purchase_order, action view).
    """
    if doc_type not in RELATION_TYPES:
        raise HTTPException(status_code=400, detail="doc_type tidak didukung (sales_order|purchase_order)")
    await require_permission(request, _RELATION_PERMISSION[doc_type], "view")
    await _assert_doc_entity(request, doc_type, doc_id)     # FASE E-0 (L19)
    result = await build_relations(doc_type, doc_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Dokumen tidak ditemukan")
    return result


@router.get("/document-templates")
async def list_templates(request: Request,
                         layered: bool = Query(False)) -> List[Dict[str, Any]]:
    """Template cetak yang BERLAKU untuk badan usaha aktif (FASE E-4 · E4.2).

    Bawaan: baris EFEKTIF (override badan usaha menutupi global) supaya layar cetak
    tidak menampilkan dua "Template Invoice Standard". `layered=true` memperlihatkan
    kedua lapisan beserta lencana asalnya — dipakai layar Master per Badan Usaha.
    """
    await require_permission(request, "template", "view")
    from services import entity_master_service as ems
    ctx = await entity_ctx(request)
    if layered:
        return (await ems.list_layered("document-templates", ctx))["rows"]
    return await ems.effective_rows("document-templates", ctx.active_entity_id)


@router.post("/document-templates")
async def create_template(payload: TemplatePayload, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "template", "create")
    template = {**payload.model_dump(), "id": new_id("tmpl"), "status": "active",
                "created_by": actor["name"], "created_at": now_iso()}
    await db.document_templates.insert_one(template)
    await audit(actor["name"], "template_created", "document_template", template["id"], template)
    return safe_doc(template)


@router.patch("/document-templates/{template_id}")
async def update_template(template_id: str, payload: GenericPatch, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "template", "update")
    await owner_scope.ambil_dokumen(request, "document_templates", template_id, tidak_ada="Template tidak ditemukan")
    allowed = ["document_type", "name", "header", "footer", "columns", "logo_url",
               "paper_size", "orientation", "margin_mm", "signature_left", "signature_right",
               "section_order", "status"]
    data = {k: v for k, v in payload.data.items() if k in allowed}
    await master_status.periksa("document_templates", data, template_id)
    data["updated_at"] = now_iso()
    template = await db.document_templates.find_one_and_update(
        {"id": template_id}, {"$set": data},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER
    )
    if not template:
        raise HTTPException(status_code=404, detail="Template tidak ditemukan")
    await audit(actor["name"], "template_updated", "document_template", template_id, data)
    return template


@router.delete("/document-templates/{template_id}")
async def delete_template(template_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "template", "delete")
    await owner_scope.ambil_dokumen(request, "document_templates", template_id, tidak_ada="Template tidak ditemukan")
    template = await db.document_templates.find_one_and_update(
        {"id": template_id},
        {"$set": {"status": "inactive", "updated_at": now_iso()}},
        projection={"_id": 0}, return_document=ReturnDocument.AFTER
    )
    if not template:
        raise HTTPException(status_code=404, detail="Template tidak ditemukan")
    await audit(actor["name"], "template_deactivated", "document_template", template_id, template)
    return template


@router.post("/documents/generate")
async def generate_document(payload: DocumentGenerate, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "document", "create")
    await _assert_printable_entity(request, payload.source_id)   # FASE E-0 (L18)
    html_content = await render_order_html(payload.source_id, payload.document_type)
    doc = {
        "id": new_id("doc"),
        "document_type": payload.document_type,
        "source_id": payload.source_id,
        "html": html_content,
        "created_by": actor["name"],
        "created_at": now_iso(),
    }
    await db.generated_documents.insert_one(dict(doc))
    await audit(actor["name"], "document_generated", "document", doc["id"],
                {"document_type": payload.document_type, "source_id": payload.source_id})
    out = safe_doc(doc)
    out["html"], hit = await _samar_lama(actor, payload.document_type, html_content)   # C-1 — per pembaca
    if hit:
        import nominal_registry as nreg
        out[nreg.FLAG] = sorted(hit)
    return out


@router.get("/documents/{doc_id}/print", response_class=HTMLResponse)
async def print_generated_document(doc_id: str, request: Request) -> HTMLResponse:
    """U-02 (audit 2026-09-02) — tautan "Buka tampilan cetak" dulu menunjuk rute yang tidak ada."""
    actor = await require_permission(request, "document", "view")
    doc = await db.generated_documents.find_one({"id": doc_id}, {"_id": 0})
    if not doc:
        raise HTTPException(status_code=404, detail="Dokumen tidak ditemukan")
    await _assert_printable_entity(request, doc.get("source_id", ""))
    html, hit = await _samar_lama(actor, doc.get("document_type") or "", doc.get("html") or "<p>Dokumen kosong.</p>")
    return _html_lama(html, hit)


@router.post("/document-templates/{template_id}/preview", response_class=HTMLResponse)
async def preview_template(template_id: str, request: Request,
                           payload: Dict[str, Any] = Body(default_factory=dict)) -> HTMLResponse:
    """G3 D4-DOC-01 — pratinjau TEMPLATE TERPILIH (id) atas dokumen sumber, tanpa side effect.

    Jenis dokumen diambil dari template itu sendiri (bukan dipatok invoice). Template
    override badan usaha lain ditolak; template nonaktif ditolak jelas; tidak ada
    generated_documents / jurnal yang dibuat.
    """
    await require_permission(request, "template", "view")
    actor = await require_permission(request, "document", "view")
    source_id = str(payload.get("source_id") or "").strip()
    if not source_id:
        raise HTTPException(status_code=400, detail="source_id (pesanan sumber) wajib diisi")
    tmpl = await db.document_templates.find_one({"id": template_id}, {"_id": 0})
    if not tmpl:
        raise HTTPException(status_code=404, detail="Template tidak ditemukan")
    if (tmpl.get("status") or "active") != "active":
        raise HTTPException(status_code=409, detail="Template nonaktif — aktifkan dulu untuk pratinjau")
    req_type = str(payload.get("document_type") or "").strip()
    if req_type and req_type != tmpl.get("document_type"):
        raise HTTPException(status_code=400, detail="document_type tidak cocok dengan template terpilih")
    await _assert_printable_entity(request, source_id)
    order = await db.sales_orders.find_one({"id": source_id}, {"_id": 0, "entity_id": 1})
    if not order:
        raise HTTPException(status_code=404, detail="Pesanan sumber tidak ditemukan")
    from services.entity_master_service import GLOBAL_VALUES
    t_ent = tmpl.get("entity_id")
    if t_ent and t_ent not in GLOBAL_VALUES and t_ent != order.get("entity_id"):
        raise HTTPException(status_code=400, detail="Template milik badan usaha lain dari pesanan sumber")
    html_content = await render_order_html(source_id, tmpl.get("document_type") or "invoice",
                                           template_override=tmpl)
    return _html_lama(*await _samar_lama(actor, tmpl.get("document_type") or "invoice", html_content))


@router.get("/documents/preview/{order_id}")
async def preview_document(order_id: str, request: Request, document_type: str = "surat_jalan") -> HTMLResponse:
    # INV-AUTH-01 (KN-076-AUTH-DOC-PREVIEW P0): dokumen bisnis WAJIB login + izin view.
    actor = await require_permission(request, "document", "view")
    await _assert_printable_entity(request, order_id)            # FASE E-0 (L18)
    html_content = await render_order_html(order_id, document_type)
    return _html_lama(*await _samar_lama(actor, document_type, html_content))   # C-1


@router.post("/documents/barcode")
async def generate_barcode(payload: BarcodeGenerate, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "document", "create")
    if payload.target_type == "product":
        product = safe_doc(await db.products.find_one({"id": payload.target_id}, {"_id": 0}))
        if not product:
            raise HTTPException(status_code=404, detail="Produk tidak ditemukan")
        # Label = teks jadi, tidak terbaca penyaring isian: grade dan pemasok hanya dicetak untuk yang boleh melihatnya.
        from services.field_visibility import pelaku_boleh_lihat
        sifat = " | ".join([f"{judul}: {product.get(isian) or ''}" for judul, isian in (("Grade", "grade"), ("Supplier", "supplier"))
                            if await pelaku_boleh_lihat(isian)])
        label_html = f"""
        <html><head><style>body{{font-family:Arial,sans-serif;margin:0;padding:4px}}
        .label{{width:80mm;padding:6px;border:1px solid #ccc;text-align:center}}
        h3{{margin:0;font-size:11px}} p{{margin:2px 0;font-size:9px}} .barcode{{font-size:22px;letter-spacing:4px}}</style></head>
        <body><div class='label'><h3>{product.get('name','-')}</h3><div class='barcode'>||| {product.get('sku','')} |||</div>
        <p>SKU: {product.get('sku','')}</p><p>{product.get('category','')} | {product.get('variant','')} | {product.get('color','')}</p>
        <p>{sifat}</p></div></body></html>
        """
        await audit(actor["name"], "barcode_generated", "product", payload.target_id,
                    {"label_size": payload.label_size})
        return {"label_html": label_html, "target_type": payload.target_type, "target_id": payload.target_id}
    elif payload.target_type == "wms_task":
        task = safe_doc(await db.wms_tasks.find_one({"id": payload.target_id}, {"_id": 0}))
        if not task:
            raise HTTPException(status_code=404, detail="WMS task tidak ditemukan")
        label_html = f"""
        <html><head><style>body{{font-family:Arial,sans-serif;margin:0;padding:4px}}
        .label{{width:80mm;padding:6px;border:1px solid #ccc;text-align:center}}
        h3{{margin:0;font-size:11px}} p{{margin:2px 0;font-size:9px}} .barcode{{font-size:22px;letter-spacing:4px}}</style></head>
        <body><div class='label'><h3>{task.get('product_name','-')}</h3><div class='barcode'>||| {task.get('sku','')} |||</div>
        <p>Batch: {task.get('batch','-')} | Lot: {task.get('lot','-')} | Roll: {task.get('roll_id','-')}</p>
        <p>Bin: {task.get('bin_id','-')} | WH: {task.get('warehouse_name','-')}</p>
        <p>Task: {str(task.get('id',''))[:12]} | {str(task.get('flow_type','')).upper()}</p></div></body></html>
        """
        await audit(actor["name"], "barcode_generated", "wms_task", payload.target_id,
                    {"label_size": payload.label_size})
        return {"label_html": label_html, "target_type": payload.target_type, "target_id": payload.target_id}
    raise HTTPException(status_code=400, detail="target_type tidak valid")


# ─── ALAMAT DOKUMEN (S#093) — `?doc=SO-0007` bisa dibagikan (WA/chat) dan dibuka satu klik ───
# Nomor dokumen dipetakan ke (ref_type, ref_id) — layar tujuan yang memegang izin baca.
DOC_LOOKUP = [
    ("sales_order",          "sales_orders",          "number"),
    ("purchase_order",       "purchase_orders",       "po_number"),
    ("shipment",             "shipments",             "shipment_no"),
    ("logistics_delivery",   "logistics_deliveries",  "number"),
    ("sales_return",         "sales_returns",         "number"),
    ("design_request",       "design_requests",       "number"),
    ("purchase_requisition", "purchase_requisitions", "number"),
    ("ar_receipt",           "ar_receipts",           "number"),
    ("inspection",           "inspections",           "number"),
    ("internal_request",     "internal_requests",     "number"),
    ("tax_invoice",          "tax_invoices",          "number"),
    ("wms_task",             "wms_tasks",             "task_no"),
    ("md_sample",            "md_samples",            "number"),
    ("customer",             "customers",             "code"),
]


@router.get("/documents/resolve")
async def resolve_document_number(request: Request, number: str = Query(..., min_length=2, max_length=64)) -> Dict[str, Any]:
    """Cari dokumen berdasarkan NOMOR (persis, tanpa case; boleh tanpa awalan PT, mis. 'SO-00131'
    cocok dengan 'KSC/SO-00131'). Hanya dokumen dalam cakupan badan usaha pengguna."""
    user = await current_user(request)
    ctx = await entity_ctx(request)
    allowed = set(ctx.allowed_entity_ids or [])
    # Izin modul: jenis dokumen yang modulnya tidak boleh DILIHAT peran ini tidak ikut dicari
    # (sopir tidak bisa mengonfirmasi keberadaan SO lewat resolver). Modul yang tidak dikenal
    # matriks dianggap boleh — layar tujuan tetap memegang pemeriksaan izin sesungguhnya.
    from dependencies import permission_matrix
    matrix = (await permission_matrix()).get(user.get("role"), {})
    MODULE_OF = {"sales_order": "order", "purchase_order": "purchase_order", "shipment": "logistics",
                 "logistics_delivery": "logistics", "sales_return": "sales_return", "design_request": "design_request",
                 "purchase_requisition": "purchase_requisition", "ar_receipt": "ar_receipt", "inspection": "inspection",
                 "internal_request": "internal_request", "tax_invoice": "tax_invoice", "wms_task": "wms",
                 "md_sample": "md_sample", "customer": "customer", "sample_order": "sample_order"}
    def _may_view(ref_type: str) -> bool:
        mod = MODULE_OF.get(ref_type, "")
        if not mod:   # PR-T2 — tanpa jalan pintas nama peran Admin: Admin memegang semua izin (matriks terkunci)
            return True
        acts = matrix.get(mod)
        return True if acts is None and mod not in {"order", "purchase_order", "logistics"} else bool(acts and ("view" in acts or "*" in acts))
    num = number.strip()
    import re as _re
    rx = {"$regex": f"^(?:[A-Z0-9]+/)?{_re.escape(num)}$", "$options": "i"}
    for ref_type, coll, field in DOC_LOOKUP:
        if not _may_view(ref_type):
            continue
        rows = await db[coll].find({field: rx}, {"_id": 0}).to_list(5)
        rows = [r for r in rows if not allowed or not r.get("entity_id") or r.get("entity_id") in allowed | {"all"}]
        rows = [r for r in rows if await owner_scope.milik_jejak(user, coll, r)]   # G1-E — cakupan pemilik
        if rows:
            r = rows[0]
            rt = ref_type
            if ref_type == "sales_order" and r.get("sample_billing") in ("free", "paid"):
                # Cek UI F-15 — pesanan SAMPLE (SOS-) hidup di layar Pesanan Sample, bukan daftar Pesanan Penjualan
                # (yang tidak memuat sample → "Tidak ada pesanan yang cocok").
                rt = "sample_order"
                if not _may_view(rt):
                    continue
            return {"ref_type": rt, "ref_id": r["id"], "number": r.get(field, num),
                    "entity_id": r.get("entity_id", "")}
    raise HTTPException(status_code=404, detail=f"Dokumen '{num}' tidak ditemukan atau di luar cakupan Anda.")
