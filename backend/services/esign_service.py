"""esign_service.py — Logika e-sign: request OTP, verifikasi + simpan tanda tangan,
verifikasi publik. Dokumen ter-hash (SHA-256) untuk anti-tamper; QR/kode publik
di-attach ke PDF via pdf_service._attach_esign.
"""
from __future__ import annotations
import hashlib
import json
import os
import random
import string
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional, Tuple

from db import db
from core_utils import new_id, now_iso, safe_doc
from services import pdf_service as pdfsvc
from services.pdf_resolvers import DOC_REGISTRY
from services.otp import get_otp_channel

# KF-T7 (#69) — masa berlaku kode (dulu 10 menit) dan batas salah kode (dulu 5 kali): pengaturan `esign.otp_ttl_minutes`
# (dibaca `create_request`) dan `esign.max_attempts` (dibaca `verify_and_sign`).


def _now() -> datetime:
    return datetime.now(timezone.utc)


def gen_otp() -> str:
    return f"{random.randint(0, 999999):06d}"


def hash_otp(code: str) -> str:
    return hashlib.sha256(f"esign-otp::{code}".encode()).hexdigest()


def gen_code() -> str:
    return "".join(random.choices(string.ascii_uppercase + string.digits, k=8))


def public_base() -> str:
    """URL publik aplikasi untuk tautan verifikasi tanda tangan (QR di kertas).

    FASE G-4 — memakai resolver bersama `services/app_url.py` supaya QR verifikasi
    selalu absolut, termasuk saat dokumen dirender oleh job/penjadwal (tanpa header
    Origin). QR relatif = pemegang kertas tidak bisa memverifikasi apa pun.
    """
    from services.app_url import configured_app_url
    return configured_app_url()


def doc_number(src: Dict[str, Any]) -> Optional[str]:
    # nomor dokumennya sendiri dulu; nomor pesanan/PO yang ikut tercatat di dokumen lain hanya rujukan
    for k in ("number", "shipment_no", "bill_number", "mko_number", "voucher_number", "receipt_number", "return_number", "transfer_number",
              "po_number", "so_number", "order_number", "code", "id"):
        if src.get(k):
            return src[k]
    return None



async def compute_doc_hash(doc_type: str, source_id: str, entity_id: Optional[str]) -> Tuple[str, dict]:
    """CX-10 — hash versi = hash isi kanonik (bukan layout/QR/referensi yang bisa berubah sendiri)."""
    built = await pdfsvc.build_document(doc_type, source_id, entity_id, public_base=public_base())
    return built["content_hash"], built


async def create_request(doc_type: str, source_id: str, entity_id: Optional[str],
                         signer_name: str, signer_role: str, signer_contact: str,
                         requested_by: str, channel: Optional[str] = None) -> Dict[str, Any]:
    reg = DOC_REGISTRY.get(doc_type)
    if not reg:
        raise ValueError("Jenis dokumen tidak dikenal")
    if not reg.get("esignable"):
        raise ValueError("Dokumen ini tidak mendukung tanda tangan elektronik")
    if not (signer_name or "").strip():
        raise ValueError("Nama penandatangan wajib diisi")
    source = await db[reg["collection"]].find_one({"id": source_id}, {"_id": 0})
    if not source:
        raise LookupError("Dokumen sumber tidak ditemukan")
    alasan = pdfsvc.not_printable_reason(doc_type, source)   # ADAPTASI P1b — aturan cetak yang sama, SEBELUM OTP terbit
    if alasan:
        raise ValueError(alasan)
    eid = entity_id or source.get("entity_id")
    from services.nilai_pengaturan import nilai
    ttl_menit = int(await nilai("esign.otp_ttl_minutes"))
    otp = gen_otp()
    req = {
        "id": new_id("esreq"), "doc_type": doc_type, "source_id": source_id, "entity_id": eid,
        "signer_name": signer_name.strip(), "signer_role": (signer_role or "").strip(),
        "signer_contact": (signer_contact or "").strip(),
        "otp_hash": hash_otp(otp),
        "otp_expires_at": (_now() + timedelta(minutes=ttl_menit)).isoformat(),
        "status": "pending", "attempts": 0, "channel": (channel or "simulated"),
        "requested_by": requested_by, "created_at": now_iso(),
    }
    await db.esign_requests.insert_one(req)
    ch = get_otp_channel(channel)
    send_res = await ch.send(req["signer_contact"] or req["signer_name"], otp,
                             purpose=f"Tanda tangan {reg['label']} {source_id}")
    out = {"request_id": req["id"], "channel": ch.name, "expires_at": req["otp_expires_at"],
           "signer_name": req["signer_name"], "doc_label": reg["label"]}
    for k in ("simulated", "reveal_code", "message", "to"):
        if k in send_res:
            out[k] = send_res[k]
    return out


async def verify_and_sign(request_id: str, otp: str, signature_b64: str, ip: str = "") -> Dict[str, Any]:
    req = await db.esign_requests.find_one({"id": request_id}, {"_id": 0})
    if not req:
        raise LookupError("Permintaan tanda tangan tidak ditemukan")
    if req["status"] == "verified":
        raise ValueError("Permintaan ini sudah selesai ditandatangani")
    if req["status"] in ("expired", "cancelled"):
        raise ValueError("Permintaan tidak berlaku — minta OTP ulang")
    try:
        exp = datetime.fromisoformat(req["otp_expires_at"])
    except (ValueError, TypeError):
        exp = _now()
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    if exp <= _now():
        await db.esign_requests.update_one({"id": request_id}, {"$set": {"status": "expired"}})
        raise ValueError("Kode OTP kedaluwarsa — minta OTP ulang")
    from services.nilai_pengaturan import nilai
    if req.get("attempts", 0) >= int(await nilai("esign.max_attempts")):
        await db.esign_requests.update_one({"id": request_id}, {"$set": {"status": "cancelled"}})
        raise ValueError("Terlalu banyak percobaan salah — minta OTP ulang")
    if hash_otp(str(otp).strip()) != req["otp_hash"]:
        await db.esign_requests.update_one({"id": request_id}, {"$inc": {"attempts": 1}})
        raise ValueError("Kode OTP salah")
    if not (signature_b64 or "").strip():
        raise ValueError("Gambar tanda tangan wajib diisi")

    # INV-ATOMIC-01 — klaim permintaan (status pending) SESUDAH OTP tervalidasi, sebelum
    # tanda tangan ditulis: dua verifikasi bersamaan tidak boleh melahirkan dua signature.
    from services import atomic_claim as _saga
    await _saga.claim("esign_requests", request_id, "esign_verify",
                      precondition={"status": "pending"}, actor=req.get("signer_name", ""))
    try:
        doc_hash, _built = await compute_doc_hash(req["doc_type"], req["source_id"], req["entity_id"])
    except Exception as exc:  # noqa: BLE001
        await _saga.mark_failed("esign_requests", request_id, str(exc))
        raise
    # CX-10 — satu kode verifikasi = satu versi isi; versi berbeda selalu kode baru
    existing = await db.document_signatures.find_one(
        {"doc_type": req["doc_type"], "source_id": req["source_id"], "status": "signed",
         "doc_hash": doc_hash, "hash_version": pdfsvc.ESIGN_HASH_VERSION},
        {"_id": 0, "verification_code": 1})
    code = (existing or {}).get("verification_code") or gen_code()
    sig = {
        "id": new_id("esig"), "request_id": request_id, "doc_type": req["doc_type"],
        "source_id": req["source_id"], "entity_id": req["entity_id"],
        "signer_name": req["signer_name"], "signer_role": req.get("signer_role", ""),
        "signature_b64": signature_b64, "doc_hash": doc_hash, "verification_code": code,
        "hash_version": pdfsvc.ESIGN_HASH_VERSION,
        "doc_snapshot": json.dumps(_built["content_snapshot"], sort_keys=True, default=str, ensure_ascii=False),
        "status": "signed", "signed_at": now_iso(), "ip": ip, "channel": req.get("channel", "simulated"),
    }
    await db.document_signatures.insert_one(sig)
    await db.esign_requests.update_one(
        {"id": request_id},
        _saga.finish_set({"status": "verified", "verified_at": now_iso(), "verification_code": code}))
    return {"status": "signed", "verification_code": code, "signed_at": sig["signed_at"],
            "signer_name": sig["signer_name"], "doc_hash": doc_hash,
            "verify_url": f"{public_base()}/verify-document/{code}"}


async def list_signatures(doc_type: str, source_id: str, entity_id: Optional[str] = None):
    q: Dict[str, Any] = {"doc_type": doc_type, "source_id": source_id, "status": "signed"}
    if entity_id:
        q["entity_id"] = entity_id
    sigs = await db.document_signatures.find(
        q, {"_id": 0, "signature_b64": 0, "doc_snapshot": 0}).sort("signed_at", 1).to_list(50)
    return safe_doc(sigs)


async def public_verify(code: str) -> Dict[str, Any]:
    sigs = await db.document_signatures.find(
        {"verification_code": code, "status": "signed"},
        {"_id": 0, "signature_b64": 0, "doc_snapshot": 0}).sort("signed_at", 1).to_list(50)
    if not sigs:
        return {"valid": False, "code": code}
    first = sigs[0]
    reg = DOC_REGISTRY.get(first["doc_type"], {})
    number = None
    coll = reg.get("collection")
    if coll:
        src = await db[coll].find_one({"id": first["source_id"]}, {"_id": 0})
        if src:
            number = doc_number(src)
    ent = await db.business_entities.find_one(
        {"id": first.get("entity_id")}, {"_id": 0, "legal_name": 1, "short_name": 1}) or {}
    # CX-10 — kode ini memverifikasi VERSI yang ditandatangani; bandingkan dengan isi sekarang
    if first.get("hash_version") != pdfsvc.ESIGN_HASH_VERSION:
        version_status = "legacy_unbound"
    else:
        try:
            cur_hash, _ = await compute_doc_hash(first["doc_type"], first["source_id"], first.get("entity_id"))
        except (LookupError, ValueError):
            cur_hash = ""
        version_status = "current" if cur_hash == first.get("doc_hash") else "superseded"
    return {
        "valid": True, "code": code, "doc_type": first["doc_type"],
        "version_status": version_status, "document_changed": version_status != "current",
        "doc_label": reg.get("label", first["doc_type"]), "number": number,
        "entity_name": ent.get("legal_name") or ent.get("short_name") or "",
        "doc_hash": first.get("doc_hash"), "signed_at": first.get("signed_at"),
        "signers": [{"name": s["signer_name"], "role": s.get("signer_role", ""),
                     "signed_at": s.get("signed_at")} for s in sigs],
        "verify_url": f"{public_base()}/verify-document/{code}",
    }
