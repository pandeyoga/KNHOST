"""PK-05 — Niat bayar hutang (faktur pemasok / kontrabon): status, rekening sumber, lanjutkan, batalkan.

Pembayarannya sendiri tetap lewat `POST /api/vendor-bills/{id}/pay` dan `POST /api/contra-bons/{id}/pay`; keduanya
memanggil `services/ap_payment_service.pay_payable`. Endpoint ber-id niat menjaga PT lewat `entity_id` niat (di luar
penugasan → 404).

PR-T8b (Z1) — endpoint ber-id niat memeriksa sesi + izin bayar (salah satu jenis) SEBELUM niat dimuat, supaya tanpa sesi
→ 401 dan tanpa izin → 403, bukan 404 (dulu id yang tidak ada bisa ditebak tanpa login). Izin sesuai jenis niat tetap
diperiksa sesudahnya.

G4-C R1 (I7-1/I8-1, M25 a) — izin per JENIS hutang dokumen sasaran: tagihan biaya (`vendor_kind.ledger_tagihan`) =
`expense_bill.view|pay`, tagihan pemasok = `vendor_bill.view|pay`; kontrabon = `contra_bon.view|pay` + `expense_bill.pay`
untuk kontrabon berjenis biaya. Tagihan berjenis yang tidak boleh dilihat → 404 (sama dengan rincian tagihan).
"""
from typing import Any, Dict

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from db import db
from dependencies import audit, require_any_permission
from entity_scope import guard_doc
from services import ap_payment_service as aps
from services import vendor_kind as vk

router = APIRouter(prefix="/api")

_RES = {"vendor_bill": "vendor_bill", "contra_bon": "contra_bon"}
_COLL = {"vendor_bill": "vendor_bills", "contra_bon": "contra_bons"}


class CancelIn(BaseModel):
    reason: str = ""


def _kind(kind: str) -> str:
    if kind not in _RES:
        raise HTTPException(status_code=400, detail="Jenis dokumen harus vendor_bill atau contra_bon.")
    return kind


async def _guard_target(request: Request, kind: str, target_id: str) -> Dict[str, Any]:
    doc = await db[_COLL[kind]].find_one({"id": target_id}, {"_id": 0})
    await guard_doc(request, _COLL[kind], doc, not_found="Dokumen tidak ditemukan")
    return doc


async def _guard_intent(request: Request, intent_id: str) -> Dict[str, Any]:
    intent = await db[aps.COLL].find_one({"id": intent_id}, {"_id": 0})
    await guard_doc(request, aps.COLL, intent, not_found="Pembayaran tidak ditemukan")
    return intent


#: PR-T8b — gerbang pertama endpoint ber-id niat: pemegang izin bayar salah satu jenis (pesan Z6). G4-C R1 — + tagihan biaya.
_PAY_ANY = [("vendor_bill", "pay"), ("expense_bill", "pay"), ("contra_bon", "pay")]
_PAY_DENIED = ("Anda belum punya akses untuk membayar tagihan pemasok, tagihan biaya, atau kontrabon. Minta Admin "
               "menambahkan akses 'Hutang Supplier & Kontrabon' atau 'Pemasok Non-produk & Tagihan Biaya'.")


async def _izin_dokumen(actor: Dict[str, Any], kind: str, doc: Dict[str, Any], aksi: str) -> None:
    """G4-C R1 (I7-1) — izin per jenis hutang dokumen sasaran niat bayar. Lihat tagihan berjenis tak terlihat → 404."""
    if kind == "contra_bon":
        await vk.periksa_izin_kontrabon(actor, doc, aksi)
        return
    if aksi == "view":
        if vk.ledger_tagihan(doc) not in await vk.jenis_terlihat(actor):
            raise HTTPException(status_code=404, detail="Dokumen tidak ditemukan")
        return
    await vk.periksa_izin_tagihan(actor, doc, aksi)


async def _izin_niat(actor: Dict[str, Any], intent: Dict[str, Any]) -> None:
    """Lanjutkan/batalkan niat = izin BAYAR jenis hutang dokumen sasarannya (G4-C R1, M25 a)."""
    kind = _kind(intent.get("kind") or "")
    doc = await db[_COLL[kind]].find_one({"id": intent.get("target_id") or ""}, {"_id": 0}) or {}
    await _izin_dokumen(actor, kind, doc, "pay")


def _http(exc: aps.ApPaymentError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.detail())


@router.get("/ap-payments/pending")
async def pending_payment(kind: str, target_id: str, request: Request) -> Any:
    actor = await require_any_permission(request, [("vendor_bill", "view"), ("expense_bill", "view"),
                                                   ("contra_bon", "view")])
    doc = await _guard_target(request, _kind(kind), target_id)
    await _izin_dokumen(actor, kind, doc, "view")
    return await aps.pending_for(kind, target_id)


@router.get("/ap-payments/accounts")
async def payable_accounts(kind: str, target_id: str, request: Request) -> Any:
    actor = await require_any_permission(request, [("vendor_bill", "pay"), ("expense_bill", "pay"),
                                                   ("contra_bon", "pay")], detail=_PAY_DENIED)
    doc = await _guard_target(request, _kind(kind), target_id)
    await _izin_dokumen(actor, kind, doc, "pay")
    return await aps.payable_accounts(kind, target_id)


@router.post("/ap-payments/{intent_id}/resume")
async def resume_payment(intent_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_any_permission(request, _PAY_ANY, detail=_PAY_DENIED)
    intent = await _guard_intent(request, intent_id)
    await _izin_niat(actor, intent)
    try:
        res = await aps.resume(intent_id, actor)
    except aps.ApPaymentError as exc:
        raise _http(exc) from exc
    await audit(actor["name"], "ap_payment_resumed", intent["kind"], intent["target_id"], {"intent": intent_id})
    return res


@router.post("/ap-payments/{intent_id}/cancel")
async def cancel_payment(intent_id: str, payload: CancelIn, request: Request) -> Dict[str, Any]:
    actor = await require_any_permission(request, _PAY_ANY, detail=_PAY_DENIED)
    intent = await _guard_intent(request, intent_id)
    await _izin_niat(actor, intent)
    try:
        res = await aps.cancel(intent_id, actor, payload.reason)
    except aps.ApPaymentError as exc:
        raise _http(exc) from exc
    await audit(actor["name"], "ap_payment_cancelled", intent["kind"], intent["target_id"],
                {"intent": intent_id}, reason=payload.reason)
    return res
