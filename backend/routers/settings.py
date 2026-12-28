"""Settings router (Fase 1A) — Configuration Foundation.

Mengelola pengaturan global/per-entitas, term pembayaran, dan matriks approval —
semua CONFIGURABLE (tidak hardcode). Konsumsi engine ada di services/config_service.py.
"""
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, HTTPException, Request
from dependencies import current_user
from entity_scope import entity_ctx, resolve_requested_entity
from services.config_service import (
    get_global_settings, get_effective_settings, compute_tax, evaluate_approval,
)

router = APIRouter(prefix="/api")


# ── Settings (global + per-entity override) ─────────────────────────────────

@router.get("/settings")
async def read_settings(request: Request) -> Dict[str, Any]:
    # KF-T1 — dokumen mentah (memuat aturan komisi, ambang persetujuan, bank) hanya untuk pemegang `settings.view`.
    from dependencies import permission_matrix
    user = await current_user(request)
    perms = (await permission_matrix()).get(user.get("role") or "", {}) or {}
    if user.get("role") != "admin" and "view" not in (perms.get("settings") or []):
        raise HTTPException(status_code=403, detail=(
            "Anda belum punya akses untuk melihat pengaturan. Minta Admin menambahkan akses "
            "'Pusat Pengaturan'."))   # PR-T5 — modul pemilik `settings`
    return await get_global_settings()


@router.get("/settings/effective")
async def read_effective_settings(request: Request, entity_id: Optional[str] = None) -> Dict[str, Any]:
    """Pengaturan EFEKTIF (global ← override entitas).

    FASE E-0 (L10) — dulu endpoint ini hanya membaca query `?entity_id=`, sehingga
    header `X-Entity-Id: ent_kanda` diabaikan dan CV Kanda (non-PKP) tetap menerima
    PPN 12% & `is_pkp=true`. Sekarang entitas diambil dari konteks bila param kosong.
    """
    ctx = await entity_ctx(request)
    resolved = resolve_requested_entity(ctx, entity_id) if entity_id else (
        None if ctx.view_all else ctx.active_entity_id)
    doc = await get_effective_settings(resolved)
    # TX-T1 (L6) — bagian pajak = nilai yang DIPAKAI mesin hari ini (lapisan PT, jadwal yang sudah berlaku, bawaan
    # registry untuk kunci yang belum pernah diatur): pratinjau harga POS/PO dan pilihan kode transaksi faktur.
    from services.tax_config_service import bagian_pajak_layar
    doc["tax"] = {**(doc.get("tax") or {}), **(await bagian_pajak_layar(resolved or ""))}
    # KF-T1 — tanpa `settings.view` hanya bagian yang dibaca layar umum (POS, PO, tagihan pemasok, menu).
    from dependencies import permission_matrix
    from services.config_service import saring_bagi_pembaca
    user = await current_user(request)
    perms = (await permission_matrix()).get(user.get("role") or "", {}) or {}
    if user.get("role") == "admin" or "view" in (perms.get("settings") or []):
        return doc
    return saring_bagi_pembaca(doc)


# ── Tax & Approval helper endpoints (dipakai FE Sales nanti) ─────────────────

@router.get("/settings/compute-tax")
async def compute_tax_endpoint(request: Request, subtotal: float, entity_id: Optional[str] = None) -> Dict[str, Any]:
    ctx = await entity_ctx(request)
    resolved = resolve_requested_entity(ctx, entity_id) if entity_id else ctx.active_entity_id
    return await compute_tax(subtotal, resolved)


@router.get("/settings/evaluate-approval")
async def evaluate_approval_endpoint(request: Request, doc_type: str, amount: float,
                                     entity_id: Optional[str] = None) -> Dict[str, Any]:
    ctx = await entity_ctx(request)
    resolved = resolve_requested_entity(ctx, entity_id) if entity_id else ctx.active_entity_id
    return await evaluate_approval(doc_type, amount, resolved)


# ── Payment Terms CRUD ───────────────────────────────────────────────────────

@router.get("/payment-terms")
async def list_payment_terms(request: Request,
                             layered: bool = False) -> List[Dict[str, Any]]:
    """Syarat pembayaran yang BERLAKU untuk badan usaha aktif (FASE E-4 · E4.3).

    Bawaan: baris EFEKTIF — override badan usaha menutupi baris global ber-kode sama,
    sehingga dropdown pesanan/POS tidak pernah menampilkan "NET30" dua kali.
    `layered=true` memperlihatkan kedua lapisan + lencana asalnya (dipakai layar
    Master per Badan Usaha).
    """
    await current_user(request)
    from services import entity_master_service as ems
    ctx = await entity_ctx(request)
    if layered:
        return (await ems.list_layered("payment-terms", ctx))["rows"]
    return await ems.effective_rows("payment-terms", ctx.active_entity_id)


# NOTE: Approval Rules CRUD telah dipindah ke routers/approval_rules.py
# Jangan duplikasi di sini — RC-11 (service contract drift + G2 duplicate route)
