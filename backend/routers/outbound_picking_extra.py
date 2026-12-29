"""Outbound Picking router (extra): daftar shipment, Surat Jalan per muatan, pengalihan cetakan SJ lama, dan kabar barang siap ke logistik.

Dipisah dari `routers/outbound_picking.py` agar file router di bawah batas guardrail.
Semua endpoint memakai prefix /api yang sama; tidak ada konflik path dengan router utama.
"""
from typing import Any, Dict, List
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from db import db
from dependencies import require_permission
from entity_scope import entity_ctx, pastikan_akses, proyeksi_pagar, resolve_list_scope
from core_utils import safe_doc

router = APIRouter(prefix="/api")


@router.get("/shipments")
async def list_shipments(request: Request, order_id: str = None) -> List[Dict[str, Any]]:
    """Daftar shipment (surat jalan) — Sub-fase 1.8."""
    await require_permission(request, "wms", "view")
    ctx = await entity_ctx(request)
    query = {}
    if order_id:
        query["order_id"] = order_id
    query = resolve_list_scope("shipments", query, ctx)
    shipments = await db.shipments.find(query, {"_id": 0}).sort("created_at", -1).to_list(500)
    return shipments


@router.get("/shipments/loads")
async def list_shipment_loads(request: Request, order_id: str = "", shipment_id: str = "") -> List[Dict[str, Any]]:
    """G1-E (SJ-1) — Surat Jalan per MUATAN satu pesanan: satu baris per nomor SJ ("Pengiriman ke-n"), barang, roll,
    jumlah, tujuan, pengangkut, dan `id` kepala untuk cetak (`/api/pdf/render/shipment/{id}`). Tanpa harga/biaya roll.
    `shipment_id` = hanya muatan yang memuat Surat Jalan itu (rincian baris "belum diangkut" di Meja Gudang)."""
    await require_permission(request, "wms", "view")
    if shipment_id:
        shp = await db.shipments.find_one({"id": shipment_id}, {"_id": 0})
        if not shp:
            raise HTTPException(status_code=404, detail="Surat Jalan tidak ditemukan")
        from entity_scope import guard_doc
        await guard_doc(request, "shipments", shp, strict=False)
        from services import shipment_load_service as sls
        return await sls.load_of(shp)
    order = await db.sales_orders.find_one({"id": order_id}, {"_id": 0, "id": 1, "entity_id": 1})
    if not order:
        raise HTTPException(status_code=404, detail="Pesanan tidak ditemukan")
    await pastikan_akses(order, "sales_orders", await entity_ctx(request))
    from services import shipment_load_service as sls
    return await sls.loads_for_order(order_id)


@router.get("/shipments/{shipment_id}/surat-jalan")
async def shipment_surat_jalan(shipment_id: str, request: Request):
    """G1-E (T11, keputusan O13-11) — SJ HTML lama per dokumen barang DIPENSIUNKAN: kop "Kain Nusantara" tertanam, tanggal
    = tanggal cetak, satu lembar per barang. Tautan lama (rincian pesanan, relasi dokumen) dialihkan ke Surat Jalan per
    muatan (`/api/pdf/render/shipment/{kepala}`): kop PT, nomor SJ utuh, lampiran daftar kemasan, izin `document.print`."""
    await require_permission(request, "wms", "view")
    shp = safe_doc(await db.shipments.find_one({"id": shipment_id}, {"_id": 0}))
    if not shp:
        raise HTTPException(status_code=404, detail="Shipment tidak ditemukan")
    from entity_scope import guard_doc
    await guard_doc(request, "shipments", shp, strict=False)   # P18 AUTH-02 IDOR
    from services import shipment_load_service as sls
    head = (await sls.siblings(shp))[0]
    return RedirectResponse(f"/api/pdf/render/shipment/{head['id']}?format=html&download=false", status_code=307)


@router.get("/outbound/so/{order_id}/surat-jalan")
async def generate_surat_jalan(order_id: str, request: Request, warehouse_id: str = None):
    """G1-E (T11, keputusan O13-11) — SJ HTML lama per SO × gudang DIPENSIUNKAN: bernomor SO, jumlah = qty pesanan
    (bukan yang terkirim), dan memuat "Total keseluruhan order: Rp…". Dialihkan ke Rekap Pengiriman SO (daftar SJ per
    muatan + sisa); SJ tiap muatan dicetak dari daftarnya. `warehouse_id` diterima demi tautan lama, tidak dipakai."""
    await require_permission(request, "wms", "view")
    order = safe_doc(await db.sales_orders.find_one({"id": order_id}, {"_id": 0, "id": 1, "entity_id": 1}))
    if not order:
        raise HTTPException(status_code=404, detail="Sales Order tidak ditemukan")
    await pastikan_akses(order, "sales_orders", await entity_ctx(request))
    return RedirectResponse(f"/api/pdf/render/delivery_note/{order_id}?format=html&download=false", status_code=307)


class MintaIzinIn(BaseModel):
    warehouse_id: str = Field("", max_length=100)
    rencana_id: str = Field("", max_length=100)
    perjalanan_id: str = Field("", max_length=100)
    roll_ids: List[str] = Field(..., min_length=1, max_length=5000)


@router.post("/outbound/so/{order_id}/loading-check/minta-izin")
async def minta_izin_muat(order_id: str, payload: MintaIzinIn, request: Request) -> Dict[str, Any]:
    """PP-03 — orang gudang tanpa wewenang meminta izin mengirim roll yang belum bertag atau belum dicek muat. Izinnya sendiri tetap lewat
    `loading-check/override`."""
    actor = await require_permission(request, "wms", "update")
    so = await db.sales_orders.find_one({"id": order_id}, proyeksi_pagar("sales_orders", "number"))
    if not so:
        raise HTTPException(status_code=404, detail="Pesanan tidak ditemukan")
    ctx = await entity_ctx(request)
    await pastikan_akses(so, "sales_orders", ctx)
    from routers.outbound_picking import _gudang_muat
    wid = await _gudang_muat(ctx, payload.warehouse_id, order_id=order_id, aksi="memuat barang dari gudang ini") or ""
    from services import izin_muat
    return await izin_muat.minta(order_id, wid, payload.rencana_id, payload.perjalanan_id, payload.roll_ids, actor)


class KabarSiapIn(BaseModel):
    warehouse_id: str = Field("", max_length=100)
    rencana_id: str = Field("", max_length=100)


@router.post("/outbound/so/{order_id}/kabari-logistik")
async def kabari_logistik(order_id: str, payload: KabarSiapIn, request: Request) -> Dict[str, Any]:
    """PP-03 — barangnya siap tetapi penekan tombolnya tidak berwenang menyusun perjalanan: bagian logistik dikabari, dan kabarnya tampil."""
    actor = await require_permission(request, "wms", "update")
    so = await db.sales_orders.find_one({"id": order_id}, proyeksi_pagar("sales_orders", "number"))
    if not so:
        raise HTTPException(status_code=404, detail="Pesanan tidak ditemukan")
    ctx = await entity_ctx(request)
    await pastikan_akses(so, "sales_orders", ctx)
    from routers.outbound_picking import _gudang_muat
    wid = await _gudang_muat(ctx, payload.warehouse_id, order_id=order_id, aksi="memuat barang dari gudang ini") or ""
    from services import kabar_siap
    return await kabar_siap.kabari(order_id, wid, payload.rencana_id, actor)
