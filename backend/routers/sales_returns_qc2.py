"""RQC — retur QC dua tahap: pemeriksaan awal di HP sales (spec `docs/superpowers/specs/2026-12-16-retur-qc-dua-tahap-design.md`
§5.5(1), §10.1, §12).

    GET  /api/sales-returns-precheck/meta     sales_return.create  → {aktif, foto_min, alasan: [{value, label}]}
    GET  /api/sales-returns-precheck/lookup   sales_return.create + akses toko + PT pesanan → roll yang bisa diklaim
    POST /api/sales-returns-precheck          sales_return.create + akses toko + PT & status pesanan → retur qc2 (draf)
                                              per pesanan
    RQC-T3 (spec §5.4, §5.5(4)) — `sales_return.update` ATAU `wms.scan` + pagar PT dokumen; retur lama → 409
    `BUKAN_ALUR_QC2`. Logika di `services/return_custody_service.py`.
    POST /api/sales-returns/{id}/qc2/pickup              {codes, holder_type, holder_name, note} → pindai AMB
    POST /api/sales-returns/{id}/qc2/return-to-customer  {codes, note} → pindai KMB
    GET  /api/sales-returns/{id}/qc2/receipt             tanda terima kejadian AMB terakhir
    POST /api/sales-returns/{id}/qc2/receipt-log         {channel: cetak|wa}
    RQC-T5 (spec §5.4, §5.5(5), P8) — `sales_return.post` + pagar PT dokumen. Logika di `services/return_qc2_transit.py`.
    POST /api/sales-returns/{id}/qc2/rolls/{roll_id}/lost  {reason} → nilai dalam perjalanan roll itu dihapus ke beban

Awalan koleksi `/api/sales-returns-…` (P15): ikut `IDEMPOTENT_PREFIXES` dan tidak tertangkap rute `/sales-returns/{id}`.
Foto per roll lewat `POST /sales-returns/{id}/attachments` (`roll_id`), ajukan lewat `POST /sales-returns/{id}/submit`
(gerbang `return_qc2_flow.gerbang_ajukan`). Logika di `services/return_qc2_precheck.py`.
"""
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from db import db
from dependencies import audit, require_any_permission, require_permission
from entity_scope import assert_entity_access, entity_ctx
from services import return_custody_service as custody
from services import return_qc2_flow as qflow
from services import return_qc2_precheck as precheck

router = APIRouter(prefix="/api")


class PrecheckRollIn(BaseModel):
    roll_id: str = Field(..., min_length=1)
    scan_method: Literal["qr", "ketik", "pilih"]
    hangtag_ok: bool
    label_ok: bool
    cut: bool
    est_length: Optional[float] = None
    reason: str = Field("", max_length=300)
    note: str = Field("", max_length=300)


class PrecheckIn(BaseModel):
    customer_id: str = Field(..., min_length=1)
    place: Literal["toko", "gudang"]
    warehouse_id: str = ""
    complaint_code: str
    notes: str = Field("", max_length=1000)
    rolls: List[PrecheckRollIn] = Field(..., min_length=1, max_length=200)


@router.get("/sales-returns-precheck/meta")
async def precheck_meta(request: Request) -> Dict[str, Any]:
    """Sakelar alur PT aktif, foto minimal per roll, dan alasan keluhan yang berlaku (master)."""
    await require_permission(request, "sales_return", "create")
    ctx = await entity_ctx(request)
    eid = ctx.active_entity_id or ""
    from services import master_registry as mr
    return {"aktif": bool(await qflow.flow_for_new(eid)), "foto_min": await precheck.foto_minimal(eid),
            "alasan": [{"value": a["value"], "label": a["label"],
                        "ongkir_ditanggung": a["ongkir_ditanggung"]}   # RQC-T6 — label "Ongkir ditanggung KN/pelanggan"
                       for a in await mr.complaint_reason_options(eid)]}


@router.get("/sales-returns-precheck/lookup")
async def precheck_lookup(request: Request, code: str = Query(..., min_length=1),
                          customer_id: str = Query(..., min_length=1)) -> Dict[str, Any]:
    user = await require_permission(request, "sales_return", "create")
    return await precheck.lookup_roll(code, customer_id, user, await entity_ctx(request))


@router.post("/sales-returns-precheck")
async def precheck_create(payload: PrecheckIn, request: Request) -> Dict[str, Any]:
    user = await require_permission(request, "sales_return", "create")
    ctx = await entity_ctx(request)   # PT penugasan pelaku — pagar pesanan sama dengan POST /sales-returns
    try:
        rows = await precheck.create_from_precheck(payload.model_dump(), user, ctx=ctx)
    except ValueError as e:   # batas klaim per roll / kunci pesanan / alasan keluhan (pesan lama apa adanya)
        raise HTTPException(status_code=400, detail=str(e))
    for x in rows:
        await audit(user.get("name", ""), "sales_return_created", "sales_return", x["id"],
                    {"number": x["number"], "precheck": True, "rolls": x["roll_nos"]})
    return {"returns": rows}


# ─── RQC-T3 — pemegang barang & tanda terima (spec §5.4: `sales_return.update` ATAU `wms.scan`) ─────────────────────
QC2_GOODS_PERMS = [("sales_return", "update"), ("wms", "scan")]


class PickupIn(BaseModel):
    codes: List[str] = Field(..., min_length=1, max_length=200)
    holder_type: str = Field(..., max_length=20)       # sales | armada | ekspedisi (diperiksa layanan, pesan 400)
    holder_name: str = Field("", max_length=120)
    note: str = Field("", max_length=300)


class ReturnToCustomerIn(BaseModel):
    codes: List[str] = Field(..., min_length=1, max_length=200)
    note: str = Field("", max_length=500)


class ReceiptLogIn(BaseModel):
    channel: Literal["cetak", "wa"]


async def _pintu(request: Request, return_id: str) -> Dict[str, Any]:
    """Izin barang qc2 + retur ada + pagar PT dokumen + pagar pemilik retur yang SAMA dengan `GET /sales-returns/{id}`
    (UAT 24 Okt P14, `routers.sales_returns._own_returns`): peran bercakupan terbatas (sales) hanya retur atas SO miliknya
    atau yang ia buat; peran bercakupan "semua" (gudang ber-`wms.scan`, admin) tidak dibatasi. Pesan 403 tanpa nama toko.
    → pengguna."""
    user = await require_any_permission(request, QC2_GOODS_PERMS)
    ret = await db.sales_returns.find_one({"id": return_id}, {"_id": 0})
    if not ret:
        raise HTTPException(status_code=404, detail="Retur tidak ditemukan")
    assert_entity_access(ret, "sales_returns", await entity_ctx(request))
    from routers.sales_returns import _own_returns
    if not await db.sales_returns.count_documents(await _own_returns({"id": return_id}, user)):
        raise HTTPException(status_code=403, detail=f"Retur {ret.get('number') or ''} bukan atas pesanan Anda.")
    return user


@router.post("/sales-returns/{return_id}/qc2/pickup")
async def qc2_pickup(return_id: str, payload: PickupIn, request: Request) -> Dict[str, Any]:
    """Ambil barang dari pelanggan (pemegang: sales = pelaku / armada KN / ekspedisi) — lokasi via `journey.scan` (CAS)."""
    user = await _pintu(request, return_id)
    res = await custody.pickup(return_id, payload.codes, {"type": payload.holder_type, "name": payload.holder_name},
                               user, note=payload.note)
    await audit(user.get("name", ""), "sales_return_qc2_pickup", "sales_return", return_id,
                {"doc_no": res["event"]["doc_no"], "holder": res["event"].get("holder"), "rolls": res["event"]["roll_nos"]})
    return res


@router.post("/sales-returns/{return_id}/qc2/return-to-customer")
async def qc2_return_to_customer(return_id: str, payload: ReturnToCustomerIn, request: Request) -> Dict[str, Any]:
    """Kembalikan barang yang dipegang KN ke pelanggan (retur ditolak/dibatalkan atau roll tertolak)."""
    user = await _pintu(request, return_id)
    res = await custody.return_to_customer(return_id, payload.codes, payload.note, user)
    await audit(user.get("name", ""), "sales_return_qc2_returned", "sales_return", return_id,
                {"doc_no": res["event"]["doc_no"], "rolls": res["event"]["roll_nos"], "note": payload.note.strip()})
    return res


@router.get("/sales-returns/{return_id}/qc2/receipt")
async def qc2_receipt(return_id: str, request: Request) -> Dict[str, Any]:
    await _pintu(request, return_id)
    return await custody.receipt(return_id)


@router.post("/sales-returns/{return_id}/qc2/receipt-log")
async def qc2_receipt_log(return_id: str, payload: ReceiptLogIn, request: Request) -> Dict[str, Any]:
    """Catat tanda terima dicetak / dikirim WA (saluran saja; isi pesan dibangun layar)."""
    user = await _pintu(request, return_id)
    await custody.log_receipt(return_id, payload.channel, user)
    return {"ok": True}


# ─── RQC-T5 — tandai roll hilang di perjalanan (spec §5.4: `sales_return.post`, P8) ─────────────────────────────────
class LostIn(BaseModel):
    reason: str = Field("", max_length=500)


@router.post("/sales-returns/{return_id}/qc2/rolls/{roll_id}/lost")
async def qc2_mark_lost(return_id: str, roll_id: str, payload: LostIn, request: Request) -> Dict[str, Any]:
    """Roll yang tidak pernah tiba sesudah nota kredit → nilai dalam perjalanannya dihapus ke beban penghapusan
    (klaim retur + CAS baris transit, jurnal tahan-gagal). Hanya baris transit `open` (409 `HILANG_BELUM_BISA`)."""
    from services import return_qc2_transit as transit
    user = await require_permission(request, "sales_return", "post")
    ret = await db.sales_returns.find_one({"id": return_id}, {"_id": 0})
    if not ret:
        raise HTTPException(status_code=404, detail="Retur tidak ditemukan")
    assert_entity_access(ret, "sales_returns", await entity_ctx(request))
    res = await transit.mark_lost(return_id, roll_id, payload.reason, user)
    await audit(user.get("name", ""), "sales_return_qc2_lost", "sales_return", return_id,
                {"roll_id": res["transit"]["roll_id"], "roll_no": res["transit"]["roll_no"],
                 "reason": payload.reason.strip(), "loss_gl_status": res["loss_gl_status"]})
    return res
