"""ALUR-KIRIM — picking list per gudang, bawaan ke Transit, dan Siap dimuat. Pengirimannya sendiri di `routers/logistik_rencana.py`.

Pagar: PT dan gudang tempat kerja penekannya. Petugas Gudang Woven tidak melihat, tidak bisa membuka, memindai, atau membawa barang Gudang
Knitting, dari komputer, HP, maupun alat pindai: semuanya lewat pagar yang sama (`location_scope`).
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from db import db
from dependencies import audit, has_permission, require_permission
from entity_scope import cakupan_daftar, entity_ctx, proyeksi_pagar, resolve_work_scope
from schemas_kirim import AlasanIn
from services import bawa_transit, owner_scope, picking_list, siap_dimuat
from services import saringan_gudang as sg
from services.lingkup_gudang import gudang_dilihat, lingkup_gudang, wajib_di_gudang

router = APIRouter(prefix="/api")


async def _ctx_gudang(request: Request, gudang: str = "", aksi: str = "melihat pekerjaan gudang ini") -> Any:
    ctx = await entity_ctx(request)
    if gudang:
        await wajib_di_gudang(ctx, gudang, aksi)
    return ctx


# ── picking list ────────────────────────────────────────────────────────────────────────────────────────────────────
async def _milik(warehouse_id: str, order_id: str, request: Request, aksi: str) -> Any:
    """Pesanannya boleh dibuka dan gudangnya gudang tugas penekannya."""
    ctx = await _ctx_gudang(request, warehouse_id, aksi)
    so = await db.sales_orders.find_one({"id": order_id}, proyeksi_pagar("sales_orders", "number"))
    if not so:
        raise HTTPException(status_code=404, detail="Pesanan tidak ditemukan.")
    await owner_scope.pagari(so, "sales_orders", ctx)
    return ctx


@router.get("/picking-list")
async def daftar_picking_list(request: Request, status: str = "", cari: str = "", gudang: str = "", kapan: str = "", dari: str = "", sampai: str = "", kota: str = "", pengantar: str = "",
                              entity_id: Optional[str] = None) -> Dict[str, Any]:
    """Satu baris per gudang per kiriman, dikelompokkan per gudang. Saringannya sama dengan daftar barang keluar."""
    await require_permission(request, "wms", "view")
    ctx = await _ctx_gudang(request, gudang)
    query = await resolve_work_scope("wms_tasks", {"warehouse_id": gudang} if gudang else {}, ctx, entity_id)
    return {"gudang": await picking_list.daftar(query, status=status, lihat=[gudang] if gudang else gudang_dilihat(ctx),
                                                saring=sg.SaringKirim(kapan=kapan, dari=dari, sampai=sampai, kota=kota, pengantar=pengantar, cari=cari))}


@router.get("/picking-list/{warehouse_id}/{order_id}/{rencana_id}")
async def satu_picking_list(warehouse_id: str, order_id: str, rencana_id: str, request: Request) -> Dict[str, Any]:
    await require_permission(request, "wms", "view")
    await _milik(warehouse_id, order_id, request, "membuka picking list gudang ini")
    return await picking_list.rinci(warehouse_id, order_id, picking_list.rid_alamat(rencana_id))


class BawaIn(BaseModel):
    roll_ids: List[str] = Field(min_length=1, max_length=5000)


@router.post("/picking-list/{warehouse_id}/{order_id}/{rencana_id}/bawa")
async def bawa_ke_transit(warehouse_id: str, order_id: str, rencana_id: str, payload: BawaIn, request: Request) -> Dict[str, Any]:
    """Roll yang sudah diambil dibawa ke Transit. Ditekan sebelum lewat gerbang; boleh bertahap."""
    actor = await require_permission(request, "wms", "update")
    ctx = await _milik(warehouse_id, order_id, request, "membawa barang dari gudang ini")
    rid = picking_list.rid_alamat(rencana_id)
    t = await bawa_transit.bawa(warehouse_id, order_id, rid, payload.roll_ids, actor)
    return {"bawaan": (await bawa_transit.tampil([t], await lingkup_gudang(ctx)))[0], "picking_list": await picking_list.rinci(warehouse_id, order_id, rid)}


# ── bawaan ke Transit ───────────────────────────────────────────────────────────────────────────────────────────────
async def _bawaan(bawaan_id: str, ctx: Any, sisi: str = "", aksi: str = "") -> Dict[str, Any]:
    t = await db.warehouse_transfers.find_one({"id": bawaan_id, "jenis": bawa_transit.BAWA}, {"_id": 0})
    if not t or t.get("entity_id") not in ctx.allowed_entity_ids:
        raise HTTPException(status_code=404, detail="Bawaan ini tidak ditemukan.")
    if sisi:
        await wajib_di_gudang(ctx, t[sisi], aksi)
    else:
        boleh = await lingkup_gudang(ctx)
        if boleh is not None and not {t["source_warehouse_id"], t["dest_warehouse_id"]} & set(boleh):
            raise HTTPException(status_code=404, detail="Bawaan ini tidak ditemukan.")
    return t


@router.get("/bawaan")
async def daftar_bawaan(request: Request, arah: str = "", status: str = "", cari: str = "", gudang: str = "") -> Dict[str, Any]:
    """`arah` = `masuk` dilihat dari Transit, `keluar` dari gudang asal, kosong = keduanya."""
    await require_permission(request, "wms", "view")
    ctx = await _ctx_gudang(request, gudang)
    pts = [ctx.saring_pt] if getattr(ctx, "saring_pt", "") else list(ctx.allowed_entity_ids)
    rows = await bawa_transit.daftar(arah, [gudang] if gudang else gudang_dilihat(ctx), pts, status=status, cari=cari, boleh=await lingkup_gudang(ctx))
    return {"items": rows, "total": len(rows)}


@router.get("/bawaan/{bawaan_id}")
async def satu_bawaan(bawaan_id: str, request: Request) -> Dict[str, Any]:
    await require_permission(request, "wms", "view")
    ctx = await entity_ctx(request)
    return (await bawa_transit.tampil([await _bawaan(bawaan_id, ctx)], await lingkup_gudang(ctx)))[0]


class TibaIn(BaseModel):
    """Cocok jumlahnya (`jumlah`), atau dipindai satu per satu (`roll_ids` / `kode`)."""
    jumlah: Optional[int] = Field(None, ge=0, le=5000)
    roll_ids: List[str] = Field(default_factory=list, max_length=5000)
    kode: List[str] = Field(default_factory=list, max_length=5000)
    sisanya_tidak_ada: bool = False
    catatan: str = Field("", max_length=300)


@router.post("/bawaan/{bawaan_id}/tiba")
async def tiba_di_transit(bawaan_id: str, payload: TibaIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "wms", "update")
    ctx = await entity_ctx(request)
    t = await bawa_transit.tiba(await _bawaan(bawaan_id, ctx, "dest_warehouse_id", "menerima barang di gudang ini"), actor, **payload.model_dump())
    await audit(actor["name"], "transit_carry_arrived", "transfer", bawaan_id, {"code": t["code"], "status": t["status"]})
    return (await bawa_transit.tampil([t], await lingkup_gudang(ctx)))[0]


@router.post("/bawaan/{bawaan_id}/batal")
async def batal_bawaan(bawaan_id: str, payload: AlasanIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "wms", "update")
    ctx = await entity_ctx(request)
    t = await bawa_transit.batal(await _bawaan(bawaan_id, ctx, "source_warehouse_id", "membatalkan bawaan dari gudang ini"), payload.alasan, actor)
    await audit(actor["name"], "transit_carry_cancelled", "transfer", bawaan_id, {"code": t["code"]}, reason=payload.alasan)
    return (await bawa_transit.tampil([t], await lingkup_gudang(ctx)))[0]


class KembaliIn(BaseModel):
    jumlah: Optional[int] = Field(None, ge=0, le=5000)
    roll_ids: List[str] = Field(default_factory=list, max_length=5000)
    kode: List[str] = Field(default_factory=list, max_length=5000)


@router.post("/bawaan/{bawaan_id}/kembali")
async def bawaan_kembali(bawaan_id: str, payload: KembaliIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "wms", "update")
    ctx = await entity_ctx(request)
    t = await bawa_transit.kembali(await _bawaan(bawaan_id, ctx, "source_warehouse_id", "menerima kembali barang di gudang ini"), actor, **payload.model_dump())
    await audit(actor["name"], "transit_carry_returned", "transfer", bawaan_id, {"code": t["code"], "status": t["status"]})
    return (await bawa_transit.tampil([t], await lingkup_gudang(ctx)))[0]


# ── siap dimuat ─────────────────────────────────────────────────────────────────────────────────────────────────────
@router.get("/logistics/siap-dimuat")
async def daftar_siap_dimuat(request: Request, cari: str = "", gudang: str = "", entity_id: Optional[str] = None) -> Dict[str, Any]:
    """Barang yang sudah di tempat muatnya, per tempat muat. Surat jalan versi lama yang belum diangkut hanya untuk yang membuat pengiriman."""
    from services import tugas_sopir
    actor = await require_permission(request, "logistics", "view")
    ctx = await _ctx_gudang(request, gudang)
    if await tugas_sopir.hanya_tugasnya(ctx.user):      # sopir hanya melihat pengirimannya sendiri
        return {"tempat": []}
    query = await resolve_work_scope("wms_tasks", {"warehouse_id": gudang} if gudang else {}, ctx, entity_id)
    sj = await cakupan_daftar("shipments", {"warehouse_id": gudang} if gudang else {}, ctx, entity_id)
    return {"tempat": await siap_dimuat.daftar(query, sj, cari=cari, surat_lama=await has_permission(actor, "logistics", "manage"))}


class MintaIzinBayarIn(BaseModel):
    order_id: str = Field(max_length=100)
    rencana_id: str = Field("", max_length=100)
    warehouse_id: str = Field(max_length=100)


@router.post("/logistics/siap-dimuat/minta-izin")
async def minta_izin_bayar(payload: MintaIzinBayarIn, request: Request) -> Dict[str, Any]:
    """Barangnya siap tetapi ditahan syarat bayar: yang berwenang mengecualikannya dikabari. Putusannya tetap di pintu yang sudah ada."""
    actor = await require_permission(request, "logistics", "update")
    await _milik(payload.warehouse_id, payload.order_id, request, "meminta izin kirim dari gudang ini")
    from services import izin_muat
    m = await izin_muat.minta_bayar(payload.order_id, payload.warehouse_id, payload.rencana_id, actor)
    await audit(actor["name"], "dispatch_exception_requested", "sales_order", payload.order_id, {"warehouse_id": payload.warehouse_id, "penerima": m["penerima"]})
    return m
