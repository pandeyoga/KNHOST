"""RQC-T6 — kiriman retur ke Rancamalang (manifes `KRT-`) + antrean ongkir pelanggan (spec
`docs/superpowers/specs/2026-12-16-retur-qc-dua-tahap-design.md` §5.4, §5.5(4), §9, §12).

    GET    /api/sales-returns-manifests                    daftar berhalaman (amplop `pagination.envelope`; ?status=&q=)
    GET    /api/sales-returns-manifests/{id}
    POST   /api/sales-returns-manifests                    {origin{kind, warehouse_id, customer_id},
                                                            destination_warehouse_id, mode, carrier, tracking_no, driver,
                                                            vehicle, note}
    POST   /api/sales-returns-manifests/{id}/rolls         {codes}
    DELETE /api/sales-returns-manifests/{id}/rolls/{roll_id}
    POST   /api/sales-returns-manifests/{id}/dispatch      {carrier?, tracking_no?, driver?, vehicle?}
    POST   /api/sales-returns-manifests/{id}/receive       {codes, warehouse_id}
    POST   /api/sales-returns-manifests/{id}/cancel        {reason}
        izin `sales_return.update` ATAU `wms.scan` + pagar PT dokumen; peran bercakupan pemilik (sales): hanya kiriman
        buatannya, hanya roll retur atas pesanannya, nama toko retur lain tidak ditampilkan.
    PUT    /api/sales-returns-manifests/{id}/cost          {amount, vat_amount, pay_account_code}
                                                            `sales_return.post_logistics`
    POST   /api/sales-returns/{id}/qc2/ongkir/{entry_id}/billed  {reference}                    `sales_return.post`

Awalan `/api/sales-returns-…` (P15): ikut `IDEMPOTENT_PREFIXES`. Logika barang di `services/return_manifest_service.py`,
biaya di `services/return_manifest_cost.py`, ongkir pelanggan di `services/return_qc2_ongkir.py`.
"""
from typing import Any, Dict, List, Optional, Tuple

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from db import db
from dependencies import audit, require_any_permission, require_permission
from entity_scope import cakupan_daftar, entity_ctx, pastikan_akses
from pagination import build_search, envelope, get_page_params, merge_query
from services import return_manifest_service as rms

router = APIRouter(prefix="/api")
PERMS = [("sales_return", "update"), ("wms", "scan")]
CARI = ("number", "carrier", "tracking_no", "rolls.roll_no", "rolls.return_number")


class OriginIn(BaseModel):
    kind: str = Field(..., max_length=10)
    warehouse_id: str = ""
    customer_id: str = ""


class ManifestIn(BaseModel):
    origin: OriginIn
    destination_warehouse_id: str = Field(..., min_length=1)
    mode: str = Field(..., max_length=20)
    carrier: str = Field("", max_length=120)
    tracking_no: str = Field("", max_length=80)
    driver: str = Field("", max_length=120)
    vehicle: str = Field("", max_length=40)
    note: str = Field("", max_length=500)
    owner_entity_id: str = Field("", max_length=80)   # G3-A — PT pemilik kiriman (isian orang gudang)


class CodesIn(BaseModel):
    codes: List[str] = Field(..., min_length=1, max_length=500)


class ReceiveIn(CodesIn):
    warehouse_id: str = Field(..., min_length=1)


class DispatchIn(BaseModel):
    carrier: Optional[str] = Field(None, max_length=120)
    tracking_no: Optional[str] = Field(None, max_length=80)
    driver: Optional[str] = Field(None, max_length=120)
    vehicle: Optional[str] = Field(None, max_length=40)


class CostIn(BaseModel):
    amount: float
    vat_amount: float = 0
    pay_account_code: str = Field("", max_length=40)
    pay_account_id: str = Field("", max_length=80)   # PP-15 — rekening yang membayar; kosong = satu-satunya rekening PT untuk akun itu


class ReasonIn(BaseModel):
    reason: str = Field("", max_length=500)


class BilledIn(BaseModel):
    reference: str = Field("", max_length=120)


def _terbatas(user: Dict[str, Any]) -> bool:
    from services import sales_ownership
    return sales_ownership.is_owner_locked(user)


async def _retur_milik(user: Dict[str, Any], ids: List[str]) -> set:
    from routers.sales_returns import _own_returns
    flt = await _own_returns({"id": {"$in": ids}}, user)
    return {r["id"] async for r in db.sales_returns.find(flt, {"_id": 0, "id": 1})}


async def _tampil(m: Dict[str, Any], user: Dict[str, Any]) -> Dict[str, Any]:
    """Peran bercakupan pemilik: nama/id toko roll retur yang bukan miliknya dikosongkan (anti-bocor, spec §3)."""
    if not m or not _terbatas(user):
        return m
    milik = await _retur_milik(user, list({r["return_id"] for r in m.get("rolls") or []}))
    return {**m, "rolls": [r if r["return_id"] in milik else {**r, "customer_id": "", "customer_name": ""}
                           for r in m.get("rolls") or []]}


async def _pintu(request: Request, manifest_id: str) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Izin barang kiriman + kiriman ada + pagar PT dokumen + (peran pemilik) kiriman buatannya. → (pengguna, kiriman)."""
    user = await require_any_permission(request, PERMS)
    m = await rms.get(manifest_id)
    from entity_scope import guard_doc
    await guard_doc(request, rms.COLL, m, strict=False)   # G3-A — orang gudang: kiriman PT lain ke gudangnya
    if _terbatas(user) and m.get("created_by_id") != user.get("id"):
        raise HTTPException(status_code=403, detail=f"Kiriman {m['number']} bukan buatan Anda.")
    return user, m


def _pemilik(user: Dict[str, Any]):
    if not _terbatas(user):
        return None

    async def boleh(ret: Dict[str, Any]) -> bool:
        return ret["id"] in await _retur_milik(user, [ret["id"]])
    return boleh


async def _jejak(user: Dict[str, Any], aksi: str, m: Dict[str, Any], data: Optional[Dict[str, Any]] = None) -> None:
    await audit(user.get("name", ""), f"return_manifest_{aksi}", "return_manifest", m["id"],
                {"number": m.get("number", ""), "status": m.get("status", ""), **(data or {})})


@router.get("/sales-returns-manifests")
async def list_manifests(request: Request, status: str = "", entity_id: Optional[str] = None) -> Dict[str, Any]:
    user = await require_any_permission(request, PERMS)
    page, page_size, q, _ = get_page_params(request, default_size=20)
    flt = await cakupan_daftar(rms.COLL, {}, await entity_ctx(request), entity_id)
    if status.strip():
        flt["status"] = {"$in": [s for s in status.split(",") if s]}
    if _terbatas(user):
        flt["created_by_id"] = user.get("id") or "__none__"
    if q:
        flt = merge_query(flt, build_search(q, CARI))
    total = await db[rms.COLL].count_documents(flt)
    rows = await db[rms.COLL].find(flt, {"_id": 0}).sort([("created_at", -1), ("id", 1)]) \
        .skip((page - 1) * page_size).limit(page_size).to_list(page_size)
    return envelope([await _tampil(x, user) for x in rows], total, page, page_size)


@router.get("/sales-returns-manifests/{manifest_id}")
async def get_manifest(manifest_id: str, request: Request) -> Dict[str, Any]:
    user, m = await _pintu(request, manifest_id)
    return await _tampil(m, user)


@router.post("/sales-returns-manifests")
async def create_manifest(payload: ManifestIn, request: Request) -> Dict[str, Any]:
    user = await require_any_permission(request, PERMS)
    ctx = await entity_ctx(request)
    pt, lintas = ctx.active_entity_id, ctx.lintas_pt_gudang
    if lintas:   # G3-A — PT pemilik kiriman disebut di formulir bila petugasnya melayani lebih dari satu PT
        from services.lingkup_gudang import pt_isian
        pt = pt_isian(ctx, payload.owner_entity_id)
    m = await rms.create(payload.model_dump(exclude={"owner_entity_id"}), user, pt, lintas_gudang=lintas)
    await _jejak(user, "created", m, {"origin": m["origin"]["kind"], "destination": m["destination_warehouse_id"]})
    return m


@router.post("/sales-returns-manifests/{manifest_id}/rolls")
async def add_manifest_rolls(manifest_id: str, payload: CodesIn, request: Request) -> Dict[str, Any]:
    user, _ = await _pintu(request, manifest_id)
    m = await rms.add_rolls(manifest_id, payload.codes, user, pemilik=_pemilik(user))
    await _jejak(user, "rolls_added", m, {"codes": payload.codes})
    return await _tampil(m, user)


@router.delete("/sales-returns-manifests/{manifest_id}/rolls/{roll_id}")
async def remove_manifest_roll(manifest_id: str, roll_id: str, request: Request) -> Dict[str, Any]:
    user, _ = await _pintu(request, manifest_id)
    m = await rms.remove_roll(manifest_id, roll_id, user)
    await _jejak(user, "roll_removed", m, {"roll_id": roll_id})
    return await _tampil(m, user)


@router.post("/sales-returns-manifests/{manifest_id}/dispatch")
async def dispatch_manifest(manifest_id: str, payload: DispatchIn, request: Request) -> Dict[str, Any]:
    user, _ = await _pintu(request, manifest_id)
    m = await rms.dispatch(manifest_id, user, isian=payload.model_dump())
    await _jejak(user, "dispatched", m, {"rolls": len(m.get("rolls") or [])})
    return await _tampil(m, user)


@router.post("/sales-returns-manifests/{manifest_id}/receive")
async def receive_manifest(manifest_id: str, payload: ReceiveIn, request: Request) -> Dict[str, Any]:
    user, m = await _pintu(request, manifest_id)
    from services import warehouse_scope_service as whscope
    from services.lingkup_gudang import wajib_di_gudang
    await wajib_di_gudang(await entity_ctx(request), payload.warehouse_id, "menerima kiriman retur di gudang ini")   # G3-A
    # RQC-T14 — pagar E4.1: gudang penerima (= tujuan kiriman, dicek di layanan) masih boleh dipakai PT kiriman saat ini.
    await whscope.assert_usable(payload.warehouse_id, m.get("entity_id"), action="menerima kiriman retur",
                                field_label="Gudang tujuan")
    m = await rms.receive(manifest_id, payload.codes, payload.warehouse_id, user)
    await _jejak(user, "received", m, {"codes": payload.codes})
    return await _tampil(m, user)


@router.post("/sales-returns-manifests/{manifest_id}/cancel")
async def cancel_manifest(manifest_id: str, payload: ReasonIn, request: Request) -> Dict[str, Any]:
    user, _ = await _pintu(request, manifest_id)
    m = await rms.cancel(manifest_id, payload.reason, user)
    await _jejak(user, "cancelled", m, {"reason": payload.reason.strip()})
    return await _tampil(m, user)


@router.put("/sales-returns-manifests/{manifest_id}/cost")
async def set_manifest_cost(manifest_id: str, payload: CostIn, request: Request) -> Dict[str, Any]:
    """Biaya kiriman & akun bayar (Finance) — jurnal sekali per revisi, dibagi per roll ke tiap retur."""
    user = await require_permission(request, "sales_return", "post_logistics")
    m = await rms.get(manifest_id)
    await pastikan_akses(m, rms.COLL, await entity_ctx(request))
    m = await rms.set_cost(manifest_id, payload.amount, payload.vat_amount, payload.pay_account_code, user, pay_account_id=payload.pay_account_id)
    await _jejak(user, "cost_set", m, {"amount": m["cost"]["amount"], "rev": m["cost"]["rev"],
                                       "gl_status": m.get("gl_status", "")})
    return m


@router.post("/sales-returns/{return_id}/qc2/ongkir/{entry_id}/billed")
async def mark_ongkir_billed(return_id: str, entry_id: str, payload: BilledIn, request: Request) -> Dict[str, Any]:
    """Finance menandai ongkir pelanggan `perlu_ditagih` sudah ditagih lewat nota debit (rujukan wajib, P9)."""
    user = await require_permission(request, "sales_return", "post")
    ret = await db.sales_returns.find_one({"id": return_id}, {"_id": 0})
    if not ret:
        raise HTTPException(status_code=404, detail="Retur tidak ditemukan")
    await pastikan_akses(ret, "sales_returns", await entity_ctx(request))
    res = await rms.mark_billed(return_id, entry_id, payload.reference, user)
    await audit(user.get("name", ""), "sales_return_qc2_ongkir_billed", "sales_return", return_id,
                {"entry_id": entry_id, "reference": payload.reference.strip()})
    return res
