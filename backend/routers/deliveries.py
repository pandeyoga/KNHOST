"""routers/deliveries.py — Pengiriman dokumen (WhatsApp, mode simulasi) + riwayat +
pengaturan integrasi WhatsApp.
"""
from __future__ import annotations
from typing import Optional
from fastapi import APIRouter, Request, HTTPException
from pydantic import BaseModel

from dependencies import require_permission, audit
from services import delivery_service as ds

router = APIRouter(prefix="/api/deliveries", tags=["deliveries"])


class WASendBody(BaseModel):
    doc_type: str
    source_id: str
    entity_id: Optional[str] = None
    to: str
    caption: Optional[str] = ""
    message: Optional[str] = ""


class WASettingsBody(BaseModel):
    provider: Optional[str] = None
    simulate: Optional[bool] = None
    enabled: Optional[bool] = None
    phone_number_id: Optional[str] = None
    access_token: Optional[str] = None
    default_country_code: Optional[str] = None
    sender_label: Optional[str] = None


class WARuleBody(BaseModel):
    doc_type: Optional[str] = None
    event: Optional[str] = None
    recipient_mode: Optional[str] = None  # customer | supplier | fixed
    fixed_number: Optional[str] = None
    caption_template: Optional[str] = None
    enabled: Optional[bool] = None


@router.post("/whatsapp/send")
async def send_whatsapp(body: WASendBody, request: Request):
    user = await require_permission(request, "document_delivery", "send")
    actor = user.get("email") or user.get("name") or user.get("id")
    # G1-fix (07-G4 M8) — PT dokumen dalam penugasan pelaku, sama dengan cetak (`assert_entity_access`); izin modul
    # diperiksa DULU supaya 404 tidak membocorkan keberadaan dokumen yang jenisnya tidak boleh dilihat.
    from services import pdf_service as pdfsvc
    reg = ds.DOC_REGISTRY.get(body.doc_type)
    if reg:
        from db import db
        from entity_scope import guard_doc
        await pdfsvc.assert_may_print(user, body.doc_type)
        src = await db[reg["collection"]].find_one({"id": body.source_id}, {"_id": 0})
        await guard_doc(request, reg["collection"], src, strict=False, not_found="Dokumen sumber tidak ditemukan")
    try:
        res = await ds.send_whatsapp(body.doc_type, body.source_id, body.entity_id,
                                     body.to, body.caption, body.message, actor, user=user)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    await audit(actor, "delivery.whatsapp", body.doc_type, body.source_id, res, "")
    return res


@router.get("/whatsapp/settings")
async def get_wa_settings(request: Request):
    await require_permission(request, "document_delivery", "view")
    return await ds.get_settings()


@router.put("/whatsapp/settings")
async def put_wa_settings(body: WASettingsBody, request: Request):
    """KP-T8 — setelah koneksi WhatsApp tunggal ada, field koneksi (penyedia, nomor, token, label, kode negara) ditolak:
    diatur di Pengaturan › Sistem › Integrasi & Audit. Field pemakaian (`enabled`, `simulate`) tetap diterima."""
    user = await require_permission(request, "document_delivery", "manage")
    actor = user.get("email") or user.get("name") or user.get("id")
    from services import wa_connection
    data = body.model_dump(exclude_none=True)
    if wa_connection.field_lama_ditolak(data) and await wa_connection.ada_koneksi_tunggal():
        raise HTTPException(status_code=400, detail=wa_connection.PESAN_DIATUR_DI_INTEGRASI)
    return await ds.save_settings(data, actor)


async def _pagari_sumber(request: Request, user: dict, doc_type: str, source_id: str) -> None:
    """G1-E — riwayat kirim & saran nomor penerima mengikuti pagar dokumennya: izin lihat jenis dokumennya (G2-D, sama
    dengan `/whatsapp/send`), PT (404), lalu cakupan per dokumen yang sama dengan cetak & kirim
    (`pdf_service.assert_doc_scope`). Jenis tak terdaftar dijawab layanannya."""
    reg = ds.DOC_REGISTRY.get(doc_type)
    if not reg:
        return
    from db import db
    from entity_scope import guard_doc
    from services import owner_scope, pdf_service as pdfsvc
    src = await db[reg["collection"]].find_one({"id": source_id}, {"_id": 0})
    # SPK inspeksi retur mengikuti returnya: cukup izin melihat retur (kepemilikannya diperiksa di bawah)
    jenis, nilai, _ = owner_scope.IKUT_RETUR.get(reg["collection"], ("", "", ""))
    ikut_retur = bool(jenis) and (src or {}).get(jenis) == nilai
    await pdfsvc.assert_may_print(user, nilai if ikut_retur else doc_type)
    await guard_doc(request, reg["collection"], src, strict=False, not_found="Dokumen sumber tidak ditemukan")
    await pdfsvc.assert_doc_scope(user, doc_type, src)
    if reg["collection"] in owner_scope.IKUT_RETUR:   # SPK inspeksi retur mengikuti pemilik returnya
        await owner_scope.pagari_jejak(user, reg["collection"], src)


@router.get("/whatsapp/recipient/{doc_type}/{source_id}")
async def wa_recipient(doc_type: str, source_id: str, request: Request,
                       entity_id: Optional[str] = None):
    """Saran nomor WA lawan-bicara (auto-fill di modal kirim)."""
    user = await require_permission(request, "document_delivery", "view")
    await _pagari_sumber(request, user, doc_type, source_id)
    return await ds.resolve_recipient(doc_type, source_id, entity_id)


@router.get("/whatsapp/rules")
async def list_wa_rules(request: Request):
    await require_permission(request, "document_delivery", "view")
    return {"rules": await ds.list_rules()}


@router.post("/whatsapp/rules")
async def create_wa_rule(body: WARuleBody, request: Request):
    user = await require_permission(request, "document_delivery", "manage")
    actor = user.get("email") or user.get("name") or user.get("id")
    try:
        return await ds.create_rule(body.model_dump(exclude_none=True), actor)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.put("/whatsapp/rules/{rule_id}")
async def update_wa_rule(rule_id: str, body: WARuleBody, request: Request):
    user = await require_permission(request, "document_delivery", "manage")
    actor = user.get("email") or user.get("name") or user.get("id")
    try:
        return await ds.update_rule(rule_id, body.model_dump(exclude_none=True), actor)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.delete("/whatsapp/rules/{rule_id}")
async def delete_wa_rule(rule_id: str, request: Request):
    await require_permission(request, "document_delivery", "manage")
    try:
        return await ds.delete_rule(rule_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/{doc_type}/{source_id}")
async def list_deliveries(doc_type: str, source_id: str, request: Request):
    user = await require_permission(request, "document_delivery", "view")
    await _pagari_sumber(request, user, doc_type, source_id)
    return {"deliveries": await ds.list_deliveries(doc_type, source_id)}
