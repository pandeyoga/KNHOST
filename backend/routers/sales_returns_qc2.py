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
    POST /api/sales-returns/{id}/qc2/rolls/{roll_id}/found {reason} → roll hilang ternyata ada: penghapusannya dibalik
    RQC-T8 (spec §5.4, §5.5(7)) — pagar PT dokumen; nilai uang hanya untuk `costing.view`. Logika di
    `services/return_qc2_nasib.py` (tulis) dan `services/return_qc2_nasib_baca.py` (baca).
    GET  /api/sales-returns/{id}/qc2/fates                 sales_return.view / treat_cutloss / inspection / qc .view
                                                           → per roll: hasil QC SPK, usulan, status nasib
    POST /api/sales-returns/{id}/qc2/rolls/{roll_id}/fate  sales_return.treat_cutloss {override?} → terapkan nasib
    GET  /api/sales-returns-findings?customer_id=          customer.view + akses toko → temuan QC retur (kartu toko)

Awalan koleksi `/api/sales-returns-…` (P15): ikut `IDEMPOTENT_PREFIXES` dan tidak tertangkap rute `/sales-returns/{id}`.
Foto per roll lewat `POST /sales-returns/{id}/attachments` (`roll_id`), ajukan lewat `POST /sales-returns/{id}/submit`
(gerbang `return_qc2_flow.gerbang_ajukan`). Logika di `services/return_qc2_precheck.py`.
"""
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

from db import db
from dependencies import audit, require_any_permission, require_permission
from entity_scope import entity_ctx
from services import owner_scope   # G1-E — PT + cakupan pemilik satu pintu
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
    if payload.place == "gudang":
        from services.lingkup_gudang import wajib_di_gudang
        await wajib_di_gudang(ctx, payload.warehouse_id, "menerima barang retur di gudang ini")   # G3-A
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
    (UAT 24 Okt P14, `services.owner_scope`): peran bercakupan terbatas (sales) hanya retur atas SO miliknya
    atau yang ia buat; peran bercakupan "semua" (gudang ber-`wms.scan`, admin) tidak dibatasi. Pesan 403 tanpa nama toko.
    → pengguna."""
    user = await require_any_permission(request, QC2_GOODS_PERMS)
    ret = await db.sales_returns.find_one({"id": return_id}, {"_id": 0})
    if not ret:
        raise HTTPException(status_code=404, detail="Retur tidak ditemukan")
    await owner_scope.pagari(ret, "sales_returns", await entity_ctx(request))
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
    res = await custody.return_to_customer(return_id, payload.codes, payload.note, user)   # + surat jalan kembali (G4-B)
    await audit(user.get("name", ""), "sales_return_qc2_returned", "sales_return", return_id,
                {"doc_no": res["event"]["doc_no"], "rolls": res["event"]["roll_nos"], "note": payload.note.strip()})
    return res


class KembalikanIn(BaseModel):
    note: str = Field("", max_length=500)


@router.post("/sales-returns/{return_id}/kembalikan")
async def kembalikan_ke_pelanggan(return_id: str, payload: KembalikanIn, request: Request) -> Dict[str, Any]:
    """G4-B — semua barang retur yang harus kembali ke pelanggan (kedua alur) diserahkan sekaligus; surat jalan kembalinya terbit.
    Izin dan pagarnya sama dengan pengembalian per roll."""
    from services import jemput_niat
    user = await _pintu(request, return_id)
    if len(payload.note.strip()) < custody.CATATAN_MIN:
        raise qflow.galat(400, "ALASAN_WAJIB", custody.PESAN_ALASAN)
    res = await jemput_niat.kembalikan(return_id, user, catatan=payload.note)
    await audit(user.get("name", ""), "return_goods_sent_back", "sales_return", return_id, {"surat_jalan": res["shipment_no"], "note": payload.note.strip()})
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
    await owner_scope.pagari(ret, "sales_returns", await entity_ctx(request))
    res = await transit.mark_lost(return_id, roll_id, payload.reason, user)
    await audit(user.get("name", ""), "sales_return_qc2_lost", "sales_return", return_id,
                {"roll_id": res["transit"]["roll_id"], "roll_no": res["transit"]["roll_no"],
                 "reason": payload.reason.strip(), "loss_gl_status": res["loss_gl_status"]})
    return res


@router.post("/sales-returns/{return_id}/qc2/rolls/{roll_id}/found")
async def qc2_found(return_id: str, roll_id: str, payload: LostIn, request: Request) -> Dict[str, Any]:
    """P2-C — "Batalkan hilang": roll yang ditandai hilang ternyata ada. Penghapusan nilainya dibalik, lalu bisa dipindai terima."""
    from services import return_qc2_transit as transit
    user = await require_permission(request, "sales_return", "post")
    ret = await db.sales_returns.find_one({"id": return_id}, {"_id": 0})
    if not ret:
        raise HTTPException(status_code=404, detail="Retur tidak ditemukan")
    await owner_scope.pagari(ret, "sales_returns", await entity_ctx(request))
    res = await transit.batal_hilang(return_id, roll_id, payload.reason, user)
    await audit(user.get("name", ""), "sales_return_qc2_found", "sales_return", return_id,
                {"roll_id": res["roll_id"], "roll_no": res["roll_no"], "reason": payload.reason.strip()})
    return res


# ─── RQC-T8 — nasib barang per roll & temuan pelanggan (spec §5.4, §5.5(7)) ─────────────────────────────────────────
FATE_VIEW_PERMS = [("sales_return", "view"), ("sales_return", "treat_cutloss"), ("inspection", "view"), ("qc", "view")]
LUAR_CAKUPAN = "Pelanggan ini di luar cakupan Anda."


class FateIn(BaseModel):
    #: koreksi usulan baris SPK oleh Admin/QC: fate, grade, cut_from, cut_to, cut_treatment, cause, finding
    override: Optional[Dict[str, Any]] = None
    alasan: str = Field("", max_length=500)   # PP-06 — wajib bila nasibnya dibuang


async def _retur_qc2(request: Request, return_id: str) -> Dict[str, Any]:
    ret = await db.sales_returns.find_one({"id": return_id}, {"_id": 0})
    if not ret:
        raise HTTPException(status_code=404, detail="Retur tidak ditemukan")
    await owner_scope.pagari(ret, "sales_returns", await entity_ctx(request))
    qflow.wajib_qc2(ret)
    return ret


@router.get("/sales-returns/{return_id}/qc2/fates")
async def qc2_fates(return_id: str, request: Request) -> Dict[str, Any]:
    """Panel Nasib barang: per roll yang ditunggu — hasil QC baris SPK, usulan, status nasib, penahan (§12)."""
    from dependencies import has_permission
    from services import return_qc2_nasib_baca as baca
    user = await require_any_permission(request, FATE_VIEW_PERMS)
    ret = await _retur_qc2(request, return_id)
    return await baca.list_fates(ret, await has_permission(user, "costing", "view"))


@router.post("/sales-returns/{return_id}/qc2/rolls/{roll_id}/fate")
async def qc2_apply_fate(return_id: str, roll_id: str, payload: FateIn, request: Request) -> Dict[str, Any]:
    """Terapkan nasib QC satu roll (koreksi panjang, stok + penurunan nilai, potong, buang, temuan pelanggan): klaim
    retur + langkah idempoten; jurnal tahan-gagal (panel Posting Gagal)."""
    from dependencies import has_permission
    from services import return_qc2_nasib as nasib
    from services import return_qc2_nasib_baca as baca
    user = await require_permission(request, "sales_return", "treat_cutloss")
    ret = await _retur_qc2(request, return_id)
    from services.lingkup_gudang import wajib_barang_retur
    await wajib_barang_retur(await entity_ctx(request), ret, "memutus barang retur di gudang ini", roll_id)   # G3-A
    fate = await nasib.apply_fate(return_id, roll_id, user, override=payload.override, alasan=payload.alasan)
    from services import kabar_retur
    await kabar_retur.selesai(return_id, user)   # G4-B — hanya bila barangnya sudah tuntas semua
    await audit(user.get("name", ""), "sales_return_qc2_fate", "sales_return", return_id,
                {"roll_id": fate["roll_id"], "roll_no": fate["roll_no"], "fate": fate["fate"], "grade": fate["grade"],
                 "cause": fate["cause"], "override": fate.get("override", False), "status": fate["status"],
                 "adjust_gl_status": fate.get("adjust_gl_status", ""),
                 "writeoff_gl_status": fate.get("writeoff_gl_status", "")})
    return baca.ringkas(fate, await has_permission(user, "costing", "view"))


@router.get("/sales-returns-findings")
async def return_findings(request: Request, customer_id: str = Query(..., min_length=1)) -> Dict[str, Any]:
    """Temuan QC retur (penyebab kesalahan pelanggan) untuk kartu pelanggan — `customer.view` + akses toko."""
    from services import return_qc2_nasib_baca as baca
    from services.customer_service import can_access_customer
    actor = await require_permission(request, "customer", "view")
    customer = await db.customers.find_one({"id": customer_id}, {"_id": 0})
    if not customer:
        raise HTTPException(status_code=404, detail="Pelanggan tidak ditemukan.")
    if not await can_access_customer(actor, customer):
        raise HTTPException(status_code=403, detail=LUAR_CAKUPAN)
    return {"items": await baca.findings_for(customer_id)}
