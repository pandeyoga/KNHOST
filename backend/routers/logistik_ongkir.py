"""G4-A — ongkos kirim nyata per perjalanan/pengiriman, per PT.

Lihat = `logistics.view`; mencatat, bukti, membatalkan = `logistics.manage`. Uangnya memakai izin modul tujuannya: draf tagihan
ekspedisi `expense_bill.create`, draf kas kecil `petty_expense.create`, tagihan ke pelanggan `finance_amendment.review_credit_note`.
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import Response

from dependencies import audit, require_permission
from entity_scope import cakupan_daftar, entity_ctx, pastikan_akses
from pagination import get_page_params
from schemas_kirim import AlasanIn, BatalTagihIn, KasOngkirIn, OngkirIn, TagihanOngkirIn, TagihPelangganIn
from services import ongkir_nota, ongkir_service, owner_scope
from services.data_scope import own_scoped
from services.lingkup_gudang import wajib_di_gudang

router = APIRouter(prefix="/api/logistics/ongkir", tags=["logistics"])
TAGIH_PELANGGAN = ("finance_amendment", "review_credit_note")


async def _catatan(biaya_id: str, request: Request, *, gudang: bool = False) -> Dict[str, Any]:
    d = await ongkir_service.ambil(biaya_id)
    ctx = await entity_ctx(request)
    await pastikan_akses(d, ongkir_service.COLL, ctx)
    if own_scoped(ctx.user) and not {r["order_id"] for r in d["rincian"]} & set(await owner_scope.pesanan_saya(ctx.user)):
        raise HTTPException(status_code=403, detail="Catatan ongkir ini bukan untuk pesanan Anda.")
    if gudang and d.get("warehouse_id"):
        await wajib_di_gudang(ctx, d["warehouse_id"], "mengurus ongkir gudang ini")
    return d


async def _sumber(jenis: str, sumber_id: str, request: Request, untuk: str) -> None:
    """Ongkir satu truk mencatat semua PT yang dibawanya, jadi semuanya harus terjangkau."""
    s = await ongkir_service.sumber(jenis, sumber_id)
    ctx = await entity_ctx(request)
    for k in s["kiriman"]:
        await pastikan_akses(k, "logistics_deliveries", ctx)
    if own_scoped(ctx.user):
        raise HTTPException(status_code=403, detail="Ongkir dicatat oleh bagian logistik.")
    if s["warehouse_id"]:
        await wajib_di_gudang(ctx, s["warehouse_id"], untuk)


@router.get("")
async def daftar_ongkir(request: Request, entity_id: Optional[str] = Query(None), kelompok: str = "", dari: str = "",
                        sampai: str = "") -> Dict[str, Any]:
    await require_permission(request, "logistics", "view")
    page, page_size, q, _ = get_page_params(request, default_size=25)
    ctx = await entity_ctx(request)
    dasar = {"warehouse_id": {"$in": [*ctx.warehouse_ids, ""]}} if ctx.warehouse_ids is not None else {}
    if own_scoped(ctx.user):   # sales: hanya ongkir pesanannya sendiri
        dasar["rincian.order_id"] = {"$in": await owner_scope.pesanan_saya(ctx.user)}
    return await ongkir_service.daftar(await cakupan_daftar(ongkir_service.COLL, dasar, ctx, entity_id), kelompok=kelompok, dari=dari,
                                       sampai=sampai, q=q, page=page, page_size=page_size)


@router.get("/rancang")
async def rancang_ongkir(request: Request, jenis: str, sumber_id: str, amount: float = Query(0, ge=0)) -> Dict[str, Any]:
    await require_permission(request, "logistics", "view")
    await _sumber(jenis, sumber_id, request, "melihat ongkir gudang ini")
    return await ongkir_service.rancang(jenis, sumber_id, amount)


@router.post("")
async def catat_ongkir(payload: OngkirIn, request: Request) -> List[Dict[str, Any]]:
    actor = await require_permission(request, "logistics", "manage")
    await _sumber(payload.jenis, payload.sumber_id, request, "mencatat ongkir gudang ini")
    rows = await ongkir_service.catat(payload.model_dump(), actor)
    for d in rows:
        await audit(actor["name"], "shipping_cost_recorded", "biaya_kirim", d["id"], {"sumber": d["sumber"]["number"], "amount": d["amount"],
                                                                                       "nomor_tagihan": d["nomor_tagihan"]}, scope_entity_id=d["entity_id"])
    return rows


@router.get("/{biaya_id}")
async def satu_ongkir(biaya_id: str, request: Request) -> Dict[str, Any]:
    await require_permission(request, "logistics", "view")
    return (await ongkir_service.lengkapi([await _catatan(biaya_id, request)]))[0]


@router.post("/{biaya_id}/batal")
async def batalkan_ongkir(biaya_id: str, payload: AlasanIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "logistics", "manage")
    await _catatan(biaya_id, request, gudang=True)
    d = await ongkir_service.batalkan(biaya_id, payload.alasan, actor)
    await audit(actor["name"], "shipping_cost_cancelled", "biaya_kirim", biaya_id, {"sumber": d["sumber"]["number"], "amount": d["amount"]},
                reason=payload.alasan, scope_entity_id=d["entity_id"])
    return d


# ── bukti ───────────────────────────────────────────────────────────────────────────────────────────────────────────
@router.post("/{biaya_id}/lampiran")
async def unggah_bukti(biaya_id: str, request: Request, file: UploadFile = File(...)) -> Dict[str, Any]:
    actor = await require_permission(request, "logistics", "manage")
    await _catatan(biaya_id, request, gudang=True)
    return await ongkir_service.tambah_bukti(biaya_id, file.filename or "bukti.jpg", file.content_type or "", await file.read(), actor)


@router.get("/{biaya_id}/lampiran/{bukti_id}")
async def lihat_bukti(biaya_id: str, bukti_id: str, request: Request):
    await require_permission(request, "logistics", "view")
    from services import storage_service as storage
    a = next((x for x in (await _catatan(biaya_id, request)).get("bukti") or [] if x["id"] == bukti_id), None)
    if not a:
        raise HTTPException(status_code=404, detail="Bukti tidak ditemukan.")
    try:
        data, _ = await storage.get_object(a["path"])
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=404, detail="Berkas bukti tidak ditemukan di penyimpanan.") from exc
    return Response(content=data, media_type=a["content_type"], headers={"Cache-Control": "private, max-age=300"})


# ── uang ────────────────────────────────────────────────────────────────────────────────────────────────────────────
@router.post("/{biaya_id}/tagihan-ekspedisi")
async def tagihan_ekspedisi(biaya_id: str, payload: TagihanOngkirIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "expense_bill", "create")
    await _catatan(biaya_id, request)
    d = await ongkir_service.buat_tagihan(biaya_id, payload.model_dump(), actor)
    await audit(actor["name"], "shipping_cost_billed", "biaya_kirim", biaya_id, {"dokumen": (d["dokumen_aktif"] or {}).get("number"), "amount": d["amount"]},
                scope_entity_id=d["entity_id"])
    return d


@router.post("/{biaya_id}/kas-kecil")
async def kas_kecil(biaya_id: str, payload: KasOngkirIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "petty_expense", "create")
    await _catatan(biaya_id, request)
    d = await ongkir_service.buat_kas(biaya_id, payload.model_dump(), actor)
    await audit(actor["name"], "shipping_cost_petty_cash", "biaya_kirim", biaya_id, {"dokumen": (d["dokumen_aktif"] or {}).get("number"), "amount": d["amount"]},
                scope_entity_id=d["entity_id"])
    return d


@router.post("/{biaya_id}/tagih/rancang")
async def rancang_tagihan(biaya_id: str, payload: TagihPelangganIn, request: Request) -> Dict[str, Any]:
    await require_permission(request, *TAGIH_PELANGGAN)
    await _catatan(biaya_id, request)
    return await ongkir_nota.rancang(biaya_id, payload.baris_id, payload.amount)


@router.post("/{biaya_id}/tagih")
async def tagih_pelanggan(biaya_id: str, payload: TagihPelangganIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, *TAGIH_PELANGGAN)
    await _catatan(biaya_id, request)
    r = await ongkir_nota.tagih(biaya_id, payload.baris_id, actor, amount=payload.amount)
    n = r["nota"]
    await audit(actor["name"], "shipping_cost_charged", "sales_order", n["order_id"], {"nota": n["number"], "gross": n["gross_amount"],
                                                                                      "di_faktur": bool(n.get("di_faktur"))}, scope_entity_id=n["entity_id"])
    return r["catatan"]


@router.post("/{biaya_id}/tagih/batal")
async def batalkan_tagihan(biaya_id: str, payload: BatalTagihIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, *TAGIH_PELANGGAN)
    await _catatan(biaya_id, request)
    d = await ongkir_nota.batalkan(biaya_id, payload.baris_id, payload.alasan, actor)
    await audit(actor["name"], "shipping_cost_charge_cancelled", "biaya_kirim", biaya_id, {"baris": payload.baris_id}, reason=payload.alasan,
                scope_entity_id=d["entity_id"])
    return d
