"""AR Receipts router (EPIC3B) — penerimaan pembayaran customer.

Akses: admin/manager/sales (view+create), admin/manager (void).
Respons: ARRAY/OBJEK telanjang (kontrak KN3).
"""
import logging
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Request, Response, Query
from pydantic import BaseModel, Field

from dependencies import require_permission, audit
from entity_scope import entity_ctx, guard_doc, resolve_requested_entity
from services import ar_receipt_service
from services import owner_scope   # G1-E — cakupan pemilik (toko & pesanan sendiri) satu pintu
from pagination import get_page_params, is_paged
logger = logging.getLogger(__name__)


router = APIRouter(prefix="/api")


class AllocationIn(BaseModel):
    order_id: str
    amount: float
    # FASE G-3 — pembayaran boleh MENYEBUT baris jadwal tujuan ("ini untuk cicilan ke-3").
    plan_line_seq: int = 0


class ReceiptPayload(BaseModel):
    customer_id: str
    amount: float
    method: str = "transfer"
    receipt_date: Optional[str] = None
    entity_id: Optional[str] = None
    notes: str = ""
    use_deposit_amount: float = 0.0
    # PK-20 — rekening penerima (`bank_accounts` milik PT kwitansi); kosong = rekening tujuan pesanan / bawaan PT untuk
    # cara bayar ini (PM-T3) / rekening tunggal PT untuk jenis kasnya.
    account_id: str = ""
    # PM-T3 — nomor referensi bukti bayar (wajib bila cara bayar memintanya dan `payment.wajib_nomor_referensi`
    # menyala), jatuh tempo giro (YYYY-MM-DD), tautan bukti, dan catatan bila rekening ≠ instruksi bayar pesanan.
    reference_no: str = Field("", max_length=80)
    giro_due_date: str = Field("", max_length=10)
    proof_url: str = Field("", max_length=500)
    mismatch_note: str = Field("", max_length=500)
    allocations: List[AllocationIn] = Field(default_factory=list)
    # G5-A T2 (keputusan pemilik E6) — "Terima titipan": seluruh uang menjadi titipan pelanggan di PT kwitansi (tanpa
    # alokasi, tanpa pakai titipan lama, tanpa keputusan selisih). Non-tunai oleh bukan pemutus → 409 `lapor_titipan`.
    jadikan_titipan: bool = False
    # FASE G-3 — keputusan selisih pembayaran yang dipilih petugas di dialog:
    #   {"kind": "outstanding|reschedule|writeoff|deposit|allocate|refund",
    #    "reason_code": "...", "note": "...", "due_date": "...", "amount": 0,
    #    "allocations": [{"order_id": "...", "amount": 0}], "method": "transfer"}
    variance: Optional[Dict[str, Any]] = None


@router.get("/ar-receipts/open-orders")
async def open_orders(request: Request, response: Response, customer_id: str = Query(...)) -> List[Dict[str, Any]]:
    """Order AR terbuka customer (untuk alokasi pembayaran). Header `X-Held-By-Others` = jumlah tagihan toko sendiri yang
    masih dipegang sales sebelumnya (tidak tampil di daftar), supaya form tidak berkata "belum ada tagihan"."""
    actor = await require_permission(request, "ar_receipt", "view")
    from entity_scope import entity_ctx, resolve_scope_ids  # CX-02
    await owner_scope.pagari_pelanggan(actor, customer_id)
    rows = await ar_receipt_service.list_open_orders(customer_id, resolve_scope_ids(await entity_ctx(request), None))
    semua, rows = rows, await owner_scope.saring_baris_pesanan(actor, customer_id, rows)
    response.headers["X-Held-By-Others"] = str(await owner_scope.tagihan_dipegang_lain(actor, customer_id, semua, rows))
    return await ar_receipt_service.isi_tagih_sekarang(rows)   # S3 — `due_now` uang muka termin DP (isian bawaan form)


@router.get("/ar-receipts/deposit")
async def deposit_balance(request: Request, customer_id: str = Query(...),
                          entity_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    """Titipan pelanggan (P2-5) — G5-A T1 (keputusan pemilik M1): PER PT. `entity_id` (bawaan PT aktif; di luar
    penugasan → 403) → `deposit_balance` titipan PT itu; G5-A R1 (T2 I-1) `deposit_ready` = yang boleh dipakai kwitansi PT
    itu, `deposit_pending` + `pending[]` = titipan dari uang yang belum pasti (per kwitansi + sebab). Mode "Semua PT" →
    `entity_id: "all"`, `deposit_balance: null` (tidak dijumlah lintas PT, N3) dan `by_entity` per PT cakupan."""
    actor = await require_permission(request, "ar_receipt", "view")
    from entity_scope import resolve_scope_ids
    from services import customer_deposit_service as cds
    await owner_scope.pagari_pelanggan(actor, customer_id)
    ctx = await entity_ctx(request)
    req = (entity_id or "").strip()
    rows = await cds.baris_per_pt(customer_id, resolve_scope_ids(ctx, None))
    if req == "all" or (not req and ctx.view_all):
        return {"customer_id": customer_id, "entity_id": "all", "deposit_balance": None, "by_entity": rows}
    eid = resolve_requested_entity(ctx, req or None)
    r = await cds.rincian(customer_id, eid)   # G5-A R1 (T2 I-1) — siap pakai vs menunggu kepastian
    return {"customer_id": customer_id, "entity_id": eid,
            "deposit_balance": await ar_receipt_service.get_deposit_balance(customer_id, eid),
            "deposit_ready": r["siap"], "deposit_pending": r["menunggu"], "pending": r["pending"], "by_entity": rows}


@router.get("/ar-receipts")
async def list_receipts(request: Request, customer_id: Optional[str] = Query(None),
                        entity_id: Optional[str] = Query(None), bank_verified: Optional[str] = Query(None),
                        older_than_days: Optional[str] = Query(None), method: Optional[str] = Query(None)) -> Any:
    """Riwayat kwitansi, terbaru dulu. PK-42 (UX-12): `page`/`page_size` → `{items, total, page, page_size,
    has_more}` (`q` = nomor / nama pelanggan); tanpa keduanya → larik seperti sebelumnya (batas 2.000 sesudah urut).
    PM-T3 — saringan `bank_verified` (true/false), `older_than_days` (tanpa nilai = `payment.hari_wajar_verifikasi_bank`),
    `method` (cara bayar)."""
    await require_permission(request, "ar_receipt", "view")
    ctx = await entity_ctx(request)
    scope = await owner_scope.saring_daftar("ar_receipts", {}, ctx, entity_id)
    pt = entity_id if entity_id and entity_id != "all" else (ctx.active_entity_id or "")
    extra = await ar_receipt_service.saringan_verifikasi(
        bank_verified=bank_verified, older_than_days=older_than_days, method=method,
        entity_id="" if pt == "all" else pt)
    if is_paged(request):
        page, page_size, q, _sort = get_page_params(request)
        return await ar_receipt_service.list_receipts_page(customer_id, scope, page=page, page_size=page_size, q=q,
                                                           extra=extra)
    return await ar_receipt_service.list_receipts(customer_id, scope=scope, extra=extra)


async def _perm_ar_receipt_create(request: Request) -> Dict[str, Any]:
    # T-10 (audit 2026-09) — izin dicek sebagai DEPENDENCY supaya berjalan SEBELUM
    # validasi body: pemanggil tak berwenang menerima 403, bukan 422 berisi bentuk skema.
    return await require_permission(request, "ar_receipt", "create")


@router.post("/ar-receipts")
async def create_receipt(payload: ReceiptPayload, request: Request,
                         actor: Dict[str, Any] = Depends(_perm_ar_receipt_create)) -> Dict[str, Any]:
    ctx = await entity_ctx(request)
    body = payload.model_dump()
    # KN-B29 — entity_id dari body diadu dengan penugasan (403 bila di luar).
    body["entity_id"] = resolve_requested_entity(ctx, body.get("entity_id"))
    body["allocations"] = [a for a in body.get("allocations", [])]
    # G1-E — mencatat uang atas nama toko: aturan yang sama dengan membuat pesanan (toko / pesanan sendiri).
    await owner_scope.pagari_uang_toko(actor, body["customer_id"], body["allocations"])
    if (body.get("variance") or {}).get("allocations"):
        await owner_scope.pagari_uang_toko(actor, body["customer_id"], body["variance"]["allocations"])
    receipt = await ar_receipt_service.create_receipt(body, actor)
    # Fase 5 — auto-kirim WhatsApp kwitansi bila ada aturan aktif (best-effort).
    try:
        from services import delivery_service as _ds
        _rid = receipt.get("id") if isinstance(receipt, dict) else None
        if _rid:
            await _ds.dispatch_event("ar_receipt", _rid, "created",
                                     body.get("entity_id"),
                                     actor.get("name") if isinstance(actor, dict) else str(actor))
    except Exception as exc:  # noqa: BLE001
        logger.warning("[create_receipt] efek samping gagal diabaikan: %s", exc)  # KN-C10
    return receipt


@router.post("/ar-receipts/{receipt_id}/void")
async def void_receipt(receipt_id: str, request: Request,
                       reason: str = Query("", max_length=500)) -> Dict[str, Any]:
    """Batalkan penerimaan AR — balik payments[], void kas, koreksi deposit (P2-6).

    FASE P5 — dua hal diperbaiki di sini:
      1. `reason` (opsional di API, WAJIB di layar) disimpan sebagai `voided_reason`:
         pembatalan kwitansi MEMBALIK uang yang sudah tercatat masuk (pembayaran pada
         order + kas + deposit), jadi sebabnya harus bisa dibaca ulang.
      2. **Jejak audit yang hilang** — pembatalan ini sebelumnya tidak menulis satu baris
         pun ke `audit_logs` (baik router maupun service), padahal ia membalik uang.
         Sekarang dicatat.
    """
    actor = await require_permission(request, "ar_receipt", "void")
    from db import db as _db
    await guard_doc(request, "ar_receipts", await _db.ar_receipts.find_one({"id": receipt_id}, {"_id": 0}),
                    not_found="Kwitansi tidak ditemukan")  # KN-B29
    result = await ar_receipt_service.void_receipt(receipt_id, actor, reason=(reason or "").strip())
    await audit(actor["name"], "ar_receipt_voided", "ar_receipt", receipt_id,
                {"reason": (reason or "").strip(), "number": result.get("number", ""),
                 "amount": result.get("amount", 0)})
    return result


@router.post("/ar-receipts/{receipt_id}/repost")
async def repost_receipt(receipt_id: str, request: Request) -> Dict[str, Any]:
    """FN-10 — ulangi jurnal kas kwitansi berstatus gl_status=failed (idempotent)."""
    actor = await require_permission(request, "ar_receipt", "create")
    from db import db as _db
    await guard_doc(request, "ar_receipts", await _db.ar_receipts.find_one({"id": receipt_id}, {"_id": 0}),
                    not_found="Kwitansi tidak ditemukan")
    result = await ar_receipt_service.repost_receipt(receipt_id)
    await audit(actor["name"], "ar_receipt_reposted", "ar_receipt", receipt_id, {"gl_status": result.get("gl_status")})
    return result


@router.get("/ar-receipts/{receipt_id}")
async def get_receipt(receipt_id: str, request: Request) -> Dict[str, Any]:
    await require_permission(request, "ar_receipt", "view")
    doc = await ar_receipt_service.get_receipt(receipt_id)
    await guard_doc(request, "ar_receipts", doc, strict=False, not_found="Receipt tidak ditemukan")
    return doc
