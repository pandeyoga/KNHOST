"""RQC-T9 — draf klaim retur ke pemasok / makloon (`return_supplier_claims`, nomor `KRP-`; spec
`docs/superpowers/specs/2026-12-16-retur-qc-dua-tahap-design.md` §5.5(7), §6.2, §9, §12).

    GET  /api/sales-returns-claims                 `sales_return.view` — daftar berhalaman (`pagination.envelope`;
                                                   ?status=draf,diperiksa&return_id=&party_type=&q=&entity_id=)
    GET  /api/sales-returns-claims/{id}            `sales_return.view`
    POST /api/sales-returns-claims/{id}/check      `sales_return.post`
                                                   {lines:[{roll_id, unit_price}], ongkir_amount?, note}
    POST /api/sales-returns-claims/{id}/forward    `sales_return.post` (+ `purchase_return.create` untuk `retur_beli`)
                                                   {mode: retur_beli|manual, reference, warehouse_id}
    POST /api/sales-returns-claims/{id}/cancel     `sales_return.post` {reason}

Pagar PT dokumen (`assert_entity_access`); peran bercakupan pemilik (sales) hanya klaim atas pesanannya
(`sales_returns._own_returns` atas `order_id` klaim). Nilai uang (harga PO, nilai buku, ongkir, total) hanya untuk
pemegang `sales_return.post` atau `costing.view`. Awalan `/api/sales-returns-…`: ikut `IDEMPOTENT_PREFIXES`. Logika di
`services/return_supplier_claim_service.py`.
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from db import db
from dependencies import audit, has_permission, require_permission
from entity_scope import assert_entity_access, entity_ctx, resolve_list_scope
from pagination import build_search, envelope, get_page_params, merge_query
from services import return_supplier_claim_service as svc

router = APIRouter(prefix="/api")
CARI = ("number", "return_number", "party_name", "lines.roll_no")


class LineIn(BaseModel):
    roll_id: str = Field(..., min_length=1, max_length=80)
    unit_price: float = Field(..., ge=0)


class CheckIn(BaseModel):
    lines: List[LineIn] = Field(default_factory=list, max_length=500)
    ongkir_amount: Optional[float] = Field(None, ge=0)
    note: str = Field("", max_length=500)


class ForwardIn(BaseModel):
    mode: str = Field(..., max_length=20)
    reference: str = Field("", max_length=200)
    warehouse_id: str = Field("", max_length=80)


class CancelIn(BaseModel):
    reason: str = Field("", max_length=500)


def _terbatas(user: Dict[str, Any]) -> bool:
    from services import sales_ownership
    return sales_ownership.is_owner_locked(user)


async def _nilai_terlihat(user: Dict[str, Any]) -> bool:
    return await has_permission(user, "sales_return", "post") or await has_permission(user, "costing", "view")


async def _klaim(request: Request, claim_id: str, user: Dict[str, Any]) -> Dict[str, Any]:
    """Klaim ada + pagar PT dokumen + (peran pemilik) klaim atas pesanannya."""
    from routers.sales_returns import _own_returns
    k = await svc.get(claim_id)
    assert_entity_access(k, svc.COLL, await entity_ctx(request))
    if _terbatas(user) and not await db[svc.COLL].count_documents(await _own_returns({"id": k["id"]}, user)):
        raise HTTPException(status_code=404, detail="Klaim tidak ditemukan")
    return k


async def _jejak(user: Dict[str, Any], aksi: str, k: Dict[str, Any], data: Optional[Dict[str, Any]] = None) -> None:
    await audit(user.get("name", ""), f"return_supplier_claim_{aksi}", "return_supplier_claim", k["id"],
                {"number": k.get("number", ""), "return_number": k.get("return_number", ""),
                 "status": k.get("status", ""), "total": k.get("total", 0), **(data or {})})


@router.get("/sales-returns-claims")
async def list_claims(request: Request, status: str = "", return_id: str = "", party_type: str = "",
                      entity_id: Optional[str] = None) -> Dict[str, Any]:
    from routers.sales_returns import _own_returns
    user = await require_permission(request, "sales_return", "view")
    page, page_size, q, _ = get_page_params(request, default_size=20)
    flt = resolve_list_scope(svc.COLL, {}, await entity_ctx(request), entity_id)
    if status.strip():
        flt["status"] = {"$in": [s for s in status.split(",") if s]}
    if return_id.strip():
        flt["return_id"] = return_id.strip()
    if party_type.strip():
        flt["party_type"] = party_type.strip()
    if q:
        flt = merge_query(flt, build_search(q, CARI))
    if _terbatas(user):
        flt = await _own_returns(flt, user)
    total = await db[svc.COLL].count_documents(flt)
    rows = await db[svc.COLL].find(flt, {"_id": 0}).sort([("created_at", -1), ("id", 1)]) \
        .skip((page - 1) * page_size).limit(page_size).to_list(page_size)
    nilai = await _nilai_terlihat(user)
    return envelope([svc.tampil(x, nilai) for x in rows], total, page, page_size)


@router.get("/sales-returns-claims/{claim_id}")
async def get_claim(claim_id: str, request: Request) -> Dict[str, Any]:
    user = await require_permission(request, "sales_return", "view")
    return svc.tampil(await _klaim(request, claim_id, user), await _nilai_terlihat(user))


@router.post("/sales-returns-claims/{claim_id}/check")
async def check_claim(claim_id: str, payload: CheckIn, request: Request) -> Dict[str, Any]:
    """Finance memeriksa draf (boleh ubah harga baris & ongkir) → `diperiksa`."""
    user = await require_permission(request, "sales_return", "post")
    await _klaim(request, claim_id, user)
    k = await svc.check(claim_id, [x.model_dump() for x in payload.lines], payload.note, user,
                        ongkir_amount=payload.ongkir_amount)
    await _jejak(user, "checked", k, {"lines": [x.model_dump() for x in payload.lines],
                                      "ongkir_amount": k.get("ongkir_amount", 0)})
    return k


@router.post("/sales-returns-claims/{claim_id}/forward")
async def forward_claim(claim_id: str, payload: ForwardIn, request: Request) -> Dict[str, Any]:
    """Teruskan klaim diperiksa: buat retur beli (pemasok, roll utuh di stok) atau tandai diteruskan manual."""
    user = await require_permission(request, "sales_return", "post")
    if payload.mode == "retur_beli":
        await require_permission(request, "purchase_return", "create")
    k = await _klaim(request, claim_id, user)
    if payload.mode == "retur_beli" and payload.warehouse_id:   # E4.1 — roll cacat keluar dari gudang yang sah
        from services import warehouse_scope_service as whscope
        await whscope.assert_usable(payload.warehouse_id, k.get("entity_id") or "",
                                    action="mengembalikan barang dari sini")
    try:
        k = await svc.forward(claim_id, user, mode=payload.mode, reference=payload.reference,
                              warehouse_id=payload.warehouse_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    await _jejak(user, "forwarded", k, {"mode": payload.mode, "forwarded": k.get("forwarded") or {}})
    return k


@router.post("/sales-returns-claims/{claim_id}/cancel")
async def cancel_claim(claim_id: str, payload: CancelIn, request: Request) -> Dict[str, Any]:
    user = await require_permission(request, "sales_return", "post")
    await _klaim(request, claim_id, user)
    k = await svc.cancel(claim_id, payload.reason, user)
    await _jejak(user, "cancelled", k, {"reason": payload.reason.strip()})
    return k
