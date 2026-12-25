"""FASE G-1 — Router **Amandemen Dokumen** (koreksi ber-alasan, ber-dampak, ber-jejak).

  GET  /api/amendment-reasons          — label alasan yang boleh dipilih (configurable)
  PUT  /api/amendment-reasons          — tambah/ubah label alasan (admin)
  POST /api/amendments/preview         — dampak & kebijakan SEBELUM mengirim usulan (bentuk lama)
  POST /api/amendments                 — ajukan amandemen (bentuk lama; pintunya sama dengan "Ubah pesanan", G6-B)
  GET  /api/amendments                 — daftar (inbox persetujuan / riwayat)
  GET  /api/amendments/stats/summary   — ringkasan untuk badge & dashboard
  GET  /api/amendments/{id}            — detail satu amandemen
  POST /api/amendments/{id}/decision   — approve / reject
  POST /api/amendments/{id}/attachments        — unggah bukti (G6-B: foto/berkas, bukan alamat web)
  GET  /api/amendments/{id}/attachments/{att}  — buka bukti
  GET  /api/amendments/doc/{type}/{id} — amandemen + nota milik satu dokumen

RBAC memakai modul izin baru `finance_amendment`:
  * `propose` — mengajukan koreksi (admin, manager, sales)
  * `approve` — memutus koreksi (admin, manager)
  * `admin`   — mengelola label alasan (admin)
"""
from typing import Any, Dict, List, Optional, Tuple

from fastapi import APIRouter, File, HTTPException, Request, UploadFile

from dependencies import audit, denied, has_permission, require_any_permission, require_permission
from services import approval_policy_service as _aps   # KP-T4 — satu tabel kebijakan persetujuan
from entity_scope import entity_ctx, guard_doc, pt_dokumen
from services import owner_scope   # G1-E — PT + cakupan pemilik (pesanan sendiri) satu pintu
from routers.order_changes import jalankan_lama
from schemas_amendment import (AmendmentDecisionIn, AmendmentPreviewIn, AmendmentProposeIn,
                               AmendmentReasonIn)
from services import amendment_service as amd_svc
from services import permintaan_perubahan_service as pps   # G6-B
from services import return_attachment_service as lampiran   # satu cara simpan bukti (sama dengan retur)

router = APIRouter(prefix="/api")


def _err(exc: Exception) -> HTTPException:
    return HTTPException(status_code=getattr(exc, "status_code", 400), detail=str(exc))


#: G6-B — tanpa isian internal & jalur berkas; harga lama → baru disamarkan bagi yang tidak boleh melihatnya.
_clean = pps.untuk_layar
#: Yang boleh membuka satu permintaan: pengusul (dua pintu pengajuan) dan pemutus harga (Finance/peran khusus).
IZIN_MEMBUKA = [("finance_amendment", "propose"), ("finance_amendment", "approve"), ("order", "override"),
                ("order", "approve_price_edit")]


# ── Label alasan ─────────────────────────────────────────────────────────────
@router.get("/amendment-reasons")
async def list_reasons(request: Request, doc_type: str = "",
                       include_inactive: bool = False) -> List[Dict[str, Any]]:
    await require_permission(request, "finance_amendment", "propose")
    return await amd_svc.list_reasons(doc_type, include_inactive)


@router.put("/amendment-reasons")
async def upsert_reason(payload: AmendmentReasonIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "finance_amendment", "admin")
    try:
        row = await amd_svc.upsert_reason(payload.model_dump(), actor.get("name", ""))
    except amd_svc.AmendmentError as exc:
        raise _err(exc) from exc
    await audit(actor.get("name", ""), "amendment_reason_saved", "amendment_reasons",
                row.get("id", ""), row)
    return row


async def _guard_doc(request: Request, actor: Dict[str, Any], doc_type: str, doc_id: str) -> Dict[str, Any]:
    """KN-E02 — pagar entitas + pemilik pesanan (sama seperti PATCH /sales-orders/{id}) → pesanannya."""
    if doc_type != "sales_order":
        return {}
    return await owner_scope.ambil_dokumen(request, "sales_orders", doc_id, aktor=actor, ubah=True,
                                           tidak_ada="Pesanan tidak ditemukan.")


async def _bentuk_lama(payload: AmendmentPreviewIn, request: Request, actor: Dict[str, Any]
                       ) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """(pesanan, isian permintaan perubahan). G6-B — koreksi yang mengubah nilai hanya punya satu pintu: di sini pun ia
    menunggu persetujuan, dan jumlah yang ditambah ikut memesan stok; tidak ada nota yang lahir tanpa keduanya."""
    order = await _guard_doc(request, actor, payload.doc_type, payload.doc_id)
    if not order:
        raise HTTPException(status_code=400, detail=f"Jenis dokumen '{payload.doc_type}' belum didukung amandemen.")
    try:
        isi = pps.dari_bentuk_lama([c.model_dump() for c in payload.changes], payload.order_discount_percent)
    except amd_svc.AmendmentError as exc:
        raise _err(exc) from exc
    return order, {**isi, "reason_code": payload.reason_code}


# ── Pratinjau & usul ─────────────────────────────────────────────────────────
@router.post("/amendments/preview")
async def preview(payload: AmendmentPreviewIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "finance_amendment", "propose")
    order, isi = await _bentuk_lama(payload, request, actor)
    return {"doc_type": payload.doc_type, "doc_id": order["id"], "doc_number": order.get("number", ""),
            "entity_id": order.get("entity_id") or "", "reason_code": payload.reason_code,
            **await jalankan_lama(pps.pratinjau, order, isi, actor)}


@router.post("/amendments")
async def propose(payload: AmendmentProposeIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "finance_amendment", "propose")
    order, isi = await _bentuk_lama(payload, request, actor)
    try:   # bentuk lama selalu menyebut alasannya
        await amd_svc._reason_or_fail(payload.reason_code, payload.doc_type)
    except amd_svc.AmendmentError as exc:
        raise _err(exc) from exc
    row = await jalankan_lama(pps.ajukan, order, {**isi, "note": payload.note, "attachments": payload.attachments}, actor)
    await audit(actor.get("name", ""), "amendment_proposed", "doc_amendments",
                row["id"], {"number": row["number"], "doc": row["doc_number"],
                            "reason": row["reason_code"], "impact": row["impact"],
                            "status": row["status"]}, reason=row.get("note", ""))
    return await _clean(row, actor)


# ── Daftar & detail ──────────────────────────────────────────────────────────
@router.get("/amendments")
async def list_amendments(request: Request, status: str = "", doc_type: str = "",
                          doc_id: str = "", entity_id: Optional[str] = None,
                          limit: int = 200) -> List[Dict[str, Any]]:
    actor = await require_any_permission(request, IZIN_MEMBUKA)
    ctx = await entity_ctx(request)
    flt: Dict[str, Any] = await owner_scope.saring_daftar("doc_amendments", {}, ctx,
                                                         pt_dokumen(entity_id, doc_id))
    for key, val in (("status", status), ("doc_type", doc_type), ("doc_id", doc_id)):
        if val:
            flt[key] = val
    rows = await amd_svc.list_amendments(flt, limit)
    return [await _clean(r, actor) for r in rows]


@router.get("/amendments/stats/summary")
async def summary(request: Request, entity_id: Optional[str] = None) -> Dict[str, Any]:
    await require_permission(request, "finance_amendment", "propose")
    ctx = await entity_ctx(request)
    return await amd_svc.stats(await owner_scope.saring_daftar("doc_amendments", {}, ctx, entity_id))


@router.get("/amendments/doc/{doc_type}/{doc_id}")
async def by_document(doc_type: str, doc_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_any_permission(request, IZIN_MEMBUKA)
    await _guard_doc(request, actor, doc_type, doc_id)
    # Dokumennya sudah diketahui: riwayatnya dibaca di semua PT penugasan, bukan hanya PT aktif.
    flt = await owner_scope.saring_daftar("doc_amendments", {}, await entity_ctx(request), "all")
    rows = await amd_svc.list_amendments({**flt, "doc_type": doc_type, "doc_id": doc_id}, 200)
    return {"amendments": [await _clean(r, actor) for r in rows],
            "notes": await amd_svc.notes_for_order(doc_id)}


async def _satu(amd_id: str, request: Request) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """(pelaku, dokumen) — pagar PT + pemilik pesanannya."""
    actor = await require_any_permission(request, IZIN_MEMBUKA)
    row = await amd_svc.get_amendment(amd_id)
    await guard_doc(request, "doc_amendments", row, strict=False, not_found="Permintaan perubahan tidak ditemukan")
    await _guard_doc(request, actor, row.get("doc_type", ""), row.get("doc_id", ""))
    return actor, row


@router.get("/amendments/{amd_id}")
async def detail(amd_id: str, request: Request) -> Dict[str, Any]:
    actor, row = await _satu(amd_id, request)
    out = await _clean(row, actor)
    out["notes"] = await amd_svc.notes_for_amendment(amd_id)   # PK-32 — nota hasil: status, jurnal, tangguh
    return out


# ── Bukti (G6-B) ─────────────────────────────────────────────────────────────
@router.post("/amendments/{amd_id}/attachments")
async def add_evidence(amd_id: str, request: Request, file: UploadFile = File(...)) -> Dict[str, Any]:
    """Foto atau berkas bukti permintaan toko. Boleh menyusul sesudah berlaku; yang ditolak tidak menerima bukti lagi."""
    actor, row = await _satu(amd_id, request)
    if row.get("status") == "rejected":
        raise HTTPException(status_code=409, detail="Permintaan ini sudah ditolak. Ajukan permintaan baru beserta buktinya.")
    try:
        att = await lampiran.store(amd_svc.AMD_COLL, row, file, "", actor.get("name", ""))
    except ValueError as exc:
        raise _err(exc) from exc
    await audit(actor.get("name", ""), "amendment_evidence_added", "doc_amendments", amd_id,
                {"number": row.get("number"), "filename": att["filename"]})
    return {"attachments": (await _clean(await amd_svc.get_amendment(amd_id), actor))["attachments"]}


@router.get("/amendments/{amd_id}/attachments/{att_id}")
async def open_evidence(amd_id: str, att_id: str, request: Request, download: bool = False):
    _actor, row = await _satu(amd_id, request)
    try:
        return await lampiran.download(row, att_id, download)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


# ── Putusan ──────────────────────────────────────────────────────────────────
@router.post("/credit-notes/{cn_id}/finance-review")
async def review_od_cancel_credit_note(cn_id: str, payload: Dict[str, Any], request: Request) -> Dict[str, Any]:
    """Keputusan owner 2026-10-21 — nota kredit batal item OD (SO terbit): Finance mengoreksi nilai (`adjust`),
    menerbitkan (`issue`), atau membatalkan (`void`). Izin: `finance_amendment.review_credit_note` (bawaan Finance,
    Manager, Admin — dapat diatur di matriks izin)."""
    from services import od_cancel_credit_note as occn
    actor = await require_permission(request, "finance_amendment", "review_credit_note")
    await _aps.guard_door("od_cancel_credit_note", actor, collection="credit_notes", doc_id=cn_id)   # KP-T4
    action = str((payload or {}).get("action") or "")
    row = await occn.review(cn_id, action, payload or {}, actor, await entity_ctx(request))
    await audit(actor.get("name", ""), f"od_cancel_credit_note_{action}", "credit_notes", cn_id,
                {"number": row.get("number"), "status": row.get("status"), "gross_amount": row.get("gross_amount")},
                reason=(payload or {}).get("note") or "")
    return row


@router.post("/amendments/{amd_id}/decision")
async def decide(amd_id: str, payload: AmendmentDecisionIn,
                 request: Request) -> Dict[str, Any]:
    existing = await amd_svc.get_amendment(amd_id)
    perm = (existing or {}).get("approval_permission") or "finance_amendment.approve"
    module, _, action = perm.partition(".")
    actor = await require_permission(request, module, action)
    # G6-B — permintaan yang juga mengubah harga: pemutusnya harus boleh menyetujui harga
    tambahan = (existing or {}).get("extra_permission") or ""
    if payload.action == "approve" and tambahan and not await has_permission(actor, *tambahan.split(".", 1)):
        raise denied([tuple(tambahan.split(".", 1))])
    if existing:
        await owner_scope.pagari(existing, "doc_amendments", await entity_ctx(request))
        await _guard_doc(request, actor, existing.get("doc_type", ""), existing.get("doc_id", ""))
    try:
        row = await amd_svc.decide(amd_id, payload.action, actor, payload.note, payload.seen_delta)
    except amd_svc.AmendmentError as exc:
        raise _err(exc) from exc
    await audit(actor.get("name", ""), f"amendment_{payload.action}d", "doc_amendments",
                amd_id, {"number": row["number"], "status": row["status"],
                         "impact": row["impact"], "result_refs": row.get("result_refs")},
                reason=payload.note)
    return await _clean(row, actor)
