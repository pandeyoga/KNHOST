"""BSK-T3 (spec `docs/superpowers/specs/2026-12-16-bs-kiloan-design.md` §6.1, §12, §13) — Barang BS: Stok BS, jenis BS
kiloan, terima karung. Router tipis; aturannya di `services/bs_karung.py` dan `services/bs_stok.py`.

Izin: `bs.view` (Stok BS, jenis, karung per SPK) · `bs.create` (terima karung) · `bs.configure` (jenis baru). Izin diperiksa
di pernyataan pertama tiap handler. PT (N1): terima karung dari SPK → PT milik SPK (SPK di luar PT pengguna = 404);
stok lama → `resolve_requested_entity`."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from db import db
from dependencies import audit, has_permission, require_permission
from entity_scope import entity_ctx, resolve_list_scope, resolve_requested_entity
from services import bs_karung, bs_stok
from services import warehouse_scope_service as whscope

router = APIRouter(prefix="/api/bs", tags=["bs"])


class JenisIn(BaseModel):
    nama: str = Field(..., max_length=120)
    fabric_type: str = ""


class KarungIn(BaseModel):
    berat_kg: float = 0
    product_id: str = ""


class TerimaKarungIn(BaseModel):
    sumber: str = "makloon"
    mko_id: str = ""
    step_seq: Optional[int] = None
    entity_id: str = ""
    warehouse_id: str = ""
    bin_id: str = ""
    karung: List[KarungIn] = Field(default_factory=list)
    catatan: str = Field("", max_length=500)
    kunci: str = Field(..., min_length=1, max_length=120)


@router.get("/stok")
async def stok_bs(request: Request, bentuk: str = "", keadaan: str = "", product_id: str = "",
                  warehouse_id: str = "", q: str = "", page: int = 1, page_size: int = 50,
                  entity_id: Optional[str] = None) -> Dict[str, Any]:
    actor = await require_permission(request, "bs", "view")
    ctx = await entity_ctx(request)
    v = resolve_list_scope("inventory_rolls", {}, ctx, entity_id).get("owner_entity_id")
    scope_ids = list(v["$in"]) if isinstance(v, dict) else [v]
    return await bs_stok.daftar(
        scope_ids, bentuk=bentuk, keadaan=keadaan, product_id=product_id, warehouse_id=warehouse_id, q=q,
        page=page, page_size=page_size, lihat_nilai=await has_permission(actor, "costing", "view"),
        warehouse_ids=ctx.warehouse_ids)


@router.get("/jenis")
async def jenis_bs(request: Request) -> List[Dict[str, Any]]:
    await require_permission(request, "bs", "view")
    return await bs_karung.daftar_jenis()


@router.post("/jenis", status_code=201)
async def buat_jenis(payload: JenisIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "bs", "configure")
    jenis = await bs_karung.buat_jenis(payload.nama, payload.fabric_type, actor)
    await audit(actor.get("name", ""), "bs_jenis_dibuat", "product", jenis["id"], {"nama": jenis["name"]})
    return jenis


@router.get("/karung")
async def karung_spk(request: Request, mko_id: str = "") -> List[Dict[str, Any]]:
    await require_permission(request, "bs", "view")
    ctx = await entity_ctx(request)
    if not mko_id:
        raise HTTPException(status_code=400, detail={"code": "SPK_WAJIB", "message": "Pilih SPK-nya."})
    return await bs_karung.karung_per_spk(mko_id, list(ctx.allowed_entity_ids))


@router.post("/karung", status_code=201)
async def terima_karung(payload: TerimaKarungIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "bs", "create")
    ctx = await entity_ctx(request)
    if payload.sumber not in ("makloon", "stok_awal"):   # `regrade` hanya dari `bs_regrade` (bukan lewat layar ini)
        raise HTTPException(status_code=400, detail={"code": "SUMBER_TIDAK_DIKENAL",
                                                     "message": "Asal karung tidak dikenal."})
    if payload.sumber == "makloon":
        spk = await db.makloon_orders.find_one({"id": payload.mko_id}, {"_id": 0}) if payload.mko_id else None
        if not spk or spk.get("entity_id") not in ctx.allowed_entity_ids:
            raise HTTPException(status_code=404, detail={"code": "SPK_TIDAK_DITEMUKAN",
                                                         "message": "SPK tidak ditemukan."})
        if spk.get("status") == "cancelled":
            raise bs_karung.galat(409, "SPK_BATAL", nomor=spk.get("mko_number") or spk["id"])
        entity_id = spk["entity_id"]
    else:
        entity_id = resolve_requested_entity(ctx, payload.entity_id)
    await whscope.assert_usable(payload.warehouse_id, entity_id, action="menerima karung BS")
    rows = await bs_karung.terima_karung(
        entity_id=entity_id, sumber=payload.sumber, karung=[k.model_dump() for k in payload.karung],
        warehouse_id=payload.warehouse_id, bin_id=payload.bin_id,
        mko_id=payload.mko_id if payload.sumber == "makloon" else "", step_seq=payload.step_seq,
        catatan=payload.catatan, actor=actor, kunci=payload.kunci)
    await audit(actor.get("name", ""), "bs_karung_diterima", "inventory_roll", rows[0]["id"] if rows else "",
                {"jumlah": len(rows), "sumber": payload.sumber, "mko_id": payload.mko_id,
                 "total_kg": round(sum(float(r.get("weight_kg") or 0) for r in rows), 2)},
                scope_entity_id=entity_id)
    return {"karung": [{"id": r["id"], "nomor": r["roll_no"], "product_id": r["product_id"],
                        "berat_kg": r["weight_kg"], "status": r["status"]} for r in rows],
            "jumlah": len(rows), "total_kg": round(sum(float(r.get("weight_kg") or 0) for r in rows), 2)}
