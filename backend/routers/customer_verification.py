"""PLB-T9 — verifikasi toko (spec §6.7).

* `POST /api/customers/{id}/verification` — kirim foto depan toko + lokasi (multipart: `file`, `lat`, `lng`, `accuracy_m`,
  `captured_at`); izin `customer.update` + akses toko (`can_access_customer(untuk=UBAH)` di layanan).
* `GET  /api/customers/{id}/verification` — metadata (tanpa jalur berkas) untuk dialog; aturan akses sama dengan foto.
* `GET  /api/customers/{id}/verification/photo` — foto bukti: `customer.view` + akses toko, atau `customer.verify` + akses PT.
* `POST /api/customers/{id}/verification/decide` — body `{hasil: terverifikasi|ditolak, note}`; `customer.verify` + akses PT.

Aturan bisnis (akses toko, file, CAS keputusan, kontrol dua orang) ada di `services/customer_verification`; router hanya
izin + akses PT."""
from typing import Any, Dict, Literal, Optional

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict

from db import db
from dependencies import has_permission, require_any_permission, require_permission
from entity_scope import entity_ctx
from services import customer_verification as verifikasi

router = APIRouter(prefix="/api", tags=["customer-verification"])


class VerificationDecision(BaseModel):
    """`POST /customers/{id}/verification/decide`."""
    model_config = ConfigDict(extra="forbid")
    hasil: Literal["terverifikasi", "ditolak"]
    note: str = ""


async def _pagar_pt(request: Request, entity_id: str) -> None:
    ctx = await entity_ctx(request)
    if entity_id and entity_id != "all" and not ctx.can_access(entity_id):
        from services.entity_lifecycle_service import entity_denied_message
        raise HTTPException(status_code=403, detail=await entity_denied_message(entity_id, ctx.allowed_entity_ids))


async def _toko(customer_id: str, proyeksi: Dict[str, int]) -> Dict[str, Any]:
    c = await db.customers.find_one({"id": customer_id}, {"_id": 0, **proyeksi})
    if not c:
        raise HTTPException(status_code=404, detail="Customer tidak ditemukan")
    return c


@router.post("/customers/{customer_id}/verification")
async def kirim_bukti(customer_id: str, request: Request, file: Optional[UploadFile] = File(None), lat: str = Form(""),
                      lng: str = Form(""), accuracy_m: str = Form(""), captured_at: str = Form("")) -> Dict[str, Any]:
    actor = await require_permission(request, "customer", "update")
    c = await _toko(customer_id, {"entity_id": 1})
    await _pagar_pt(request, c.get("entity_id") or "")
    return await verifikasi.kirim_bukti(
        customer_id, data=(await file.read()) if file else b"", filename=(file.filename if file else "") or "foto.jpg",
        content_type=(file.content_type if file else "") or "",
        lat=lat, lng=lng, accuracy_m=accuracy_m, captured_at=captured_at, actor=actor)


async def _toko_terlihat(customer_id: str, request: Request):
    """(pembaca, toko + `verification`) bila pembaca boleh melihat bukti verifikasinya (foto dan metadata satu aturan): `customer.view`
    + akses toko, atau `customer.verify` + akses PT. Selain itu 403."""
    actor = await require_any_permission(request, [("customer", "view"), ("customer", "verify")])
    from services.customer_service import PENGELOLA, can_access_customer
    c = await _toko(customer_id, {"id": 1, "entity_id": 1, "assigned_sales_id": 1, "sales_team": 1,
                                  "shared_walk_in": 1, "verification": 1})
    sah = False
    if await has_permission(actor, "customer", "view") and await can_access_customer(actor, c, untuk=PENGELOLA):
        sah = True
    elif await has_permission(actor, "customer", "verify"):
        ctx = await entity_ctx(request)
        sah = not c.get("entity_id") or ctx.can_access(c["entity_id"])
    if not sah:
        raise HTTPException(status_code=403, detail="Anda tidak berhak melihat foto verifikasi toko ini.")
    return actor, c


_METADATA = ("status", "lat", "lng", "accuracy_m", "captured_at", "captured_by_name", "submitted_at", "decided_by_name",
             "decided_at", "note")


@router.get("/customers/{customer_id}/verification")
async def baca_verifikasi(customer_id: str, request: Request) -> Dict[str, Any]:
    """Metadata verifikasi untuk dialog keputusan/kartu 360: tanpa `photo.path` (jalur penyimpanan), `has_photo` saja."""
    actor, c = await _toko_terlihat(customer_id, request)
    v = c.get("verification") or {}
    # `pengambil_adalah_anda`: kontrol dua orang (pengambil foto tidak memutus fotonya sendiri) — id pengambil tidak dikirim.
    return {**{k: v.get(k) for k in _METADATA}, "has_photo": bool((v.get("photo") or {}).get("path")),
            "pengambil_adalah_anda": bool(v.get("captured_by_id")) and v.get("captured_by_id") == actor.get("id")}


@router.get("/customers/{customer_id}/verification/photo")
async def foto_bukti(customer_id: str, request: Request):
    _, c = await _toko_terlihat(customer_id, request)
    foto = (c.get("verification") or {}).get("photo") or {}
    if not foto.get("path"):
        raise HTTPException(status_code=404, detail="Toko ini belum punya foto verifikasi.")
    from services import storage_service as st
    try:
        data, ct = await st.get_object(foto["path"])
    except (ValueError, FileNotFoundError):
        raise HTTPException(status_code=404, detail="Foto verifikasi tidak ditemukan.")
    return Response(content=data, media_type=foto.get("content_type") or ct,
                    headers={"Cache-Control": "private, max-age=300"})


@router.post("/customers/{customer_id}/verification/decide")
async def putuskan(customer_id: str, payload: VerificationDecision, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "customer", "verify")
    c = await _toko(customer_id, {"entity_id": 1})
    await _pagar_pt(request, c.get("entity_id") or "")
    return await verifikasi.putuskan(customer_id, hasil=payload.hasil, note=payload.note, actor=actor)
