"""BSK-T3 (spec `docs/superpowers/specs/2026-12-16-bs-kiloan-design.md` §6.1, §12, §13) — Barang BS: Stok BS, jenis BS
kiloan, terima karung. Router tipis; aturannya di `services/bs_karung.py` dan `services/bs_stok.py`.

Izin: `bs.view` (Stok BS, jenis, karung per SPK) · `bs.create` (terima karung) · `bs.configure` (jenis baru). Izin diperiksa
di pernyataan pertama tiap handler. PT (N1): terima karung dari SPK → PT milik SPK (SPK di luar PT pengguna = 404);
stok lama → `resolve_requested_entity`.
BSK-T4 (§7.2) — `bs.create` Turunkan ke BS, `bs.approve` Turunkan nilai (`services/bs_regrade.py`; PT = PT roll, roll di
luar PT pengguna = 404). Nilai buku di jawaban hanya untuk pemegang `costing.view`.
BSK-T6 (§8) — `order.create` (jual BS): harga jual BS dari Daftar Harga PT untuk layar Jual BS (`services/bs_penjualan`);
Pesanan BS sendiri dibuat lewat `POST /api/sales-orders` ber-`quality_class: "bs"`."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from db import db
from dependencies import audit, has_permission, require_permission
from entity_scope import assert_entity_access, entity_ctx, resolve_list_scope, resolve_requested_entity
from services import bs_karung, bs_penjualan, bs_regrade, bs_stok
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


class TurunkanIn(BaseModel):
    roll_ids: List[str] = Field(default_factory=list, max_length=500)
    hasil: str = "roll"
    alasan: str = Field("", max_length=1000)
    karung: List[KarungIn] = Field(default_factory=list)
    warehouse_id: str = ""
    kunci: str = Field(..., min_length=1, max_length=120)


class TurunkanNilaiIn(BaseModel):
    roll_ids: List[str] = Field(default_factory=list, max_length=500)
    alasan: str = Field("", max_length=1000)
    kunci: str = Field(..., min_length=1, max_length=120)


#: Field nilai buku di dokumen penurunan nilai — hanya untuk pemegang `costing.view`.
_NILAI = ("unit_cost_sebelum", "base_unit_cost_sebelum", "nilai_sebelum", "nilai_sesudah", "selisih",
          "unit_cost_sesudah", "base_unit_cost_sesudah")


def _penurunan(d: Dict[str, Any], lihat_nilai: bool) -> Dict[str, Any]:
    out = {k: d.get(k) for k in ("id", "roll_id", "roll_no", "sumber", "pct", "qty", "unit", "status", "gl_status",
                                 "gl_error", "tanggal", "entity_id")}
    if lihat_nilai:
        out.update({k: d.get(k) for k in _NILAI})
    return out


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


@router.get("/harga")
async def harga_bs(request: Request, customer_id: str = "", product_ids: str = "",
                   entity_id: Optional[str] = None) -> Dict[str, Any]:
    """Harga jual BS (per kg kiloan / per yard roll BS) dari Daftar Harga PT untuk pelanggan ini. `product_ids` =
    daftar id dipisah koma. Izin `order.create` (jual BS)."""
    await require_permission(request, "order", "create")
    ctx = await entity_ctx(request)
    ent = resolve_requested_entity(ctx, entity_id)
    cust = await db.customers.find_one({"id": customer_id}, {"_id": 0, "id": 1, "entity_id": 1}) if customer_id else None
    if not cust:
        raise HTTPException(status_code=404, detail={"code": "PELANGGAN_TIDAK_DITEMUKAN",
                                                     "message": "Pelanggan tidak ditemukan."})
    assert_entity_access(cust, "customers", ctx)
    ids = [p.strip() for p in (product_ids or "").split(",") if p.strip()][:200]
    return await bs_penjualan.harga_bs(ent, cust["id"], ids)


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


@router.post("/turunkan")
async def turunkan_ke_bs(payload: TurunkanIn, request: Request) -> Dict[str, Any]:
    """Turunkan ke BS: hasil `roll` (tetap roll, grade BS) atau `karung` (roll habis menjadi karung kiloan)."""
    actor = await require_permission(request, "bs", "create")
    hasil = await bs_regrade.turunkan_ke_bs(
        roll_ids=payload.roll_ids, hasil=payload.hasil, alasan=payload.alasan, actor=actor, kunci=payload.kunci,
        karung=[k.model_dump() for k in payload.karung], warehouse_id=payload.warehouse_id)
    rolls = hasil["rolls"]
    await audit(actor.get("name", ""), "bs_turun_mutu", "inventory_roll", rolls[0]["id"] if rolls else "",
                {"hasil": payload.hasil, "roll": [r.get("roll_no") for r in rolls],
                 "karung": [k.get("roll_no") for k in hasil["karung"]], "kunci": payload.kunci},
                reason=payload.alasan, scope_entity_id=(rolls[0].get("owner_entity_id") if rolls else "") or "")
    lihat = await has_permission(actor, "costing", "view")
    return {"rolls": [{"id": r["id"], "nomor": r.get("roll_no"), "grade": r.get("grade"), "status": r.get("status"),
                       "length_remaining": r.get("length_remaining"), "unit": r.get("unit")} for r in rolls],
            "karung": [{"id": k["id"], "nomor": k.get("roll_no"), "product_id": k.get("product_id"),
                        "berat_kg": k.get("weight_kg"), "status": k.get("status")} for k in hasil["karung"]],
            "penurunan": [_penurunan(d, lihat) for d in hasil["penurunan"]]}


@router.post("/turunkan-nilai")
async def turunkan_nilai(payload: TurunkanNilaiIn, request: Request) -> Dict[str, Any]:
    """Turunkan nilai roll BS yang masih bernilai (saringan "Masih bernilai")."""
    actor = await require_permission(request, "bs", "approve")
    docs = await bs_regrade.turunkan_nilai_manual(payload.roll_ids, alasan=payload.alasan, actor=actor,
                                                  kunci=payload.kunci)
    await audit(actor.get("name", ""), "bs_turun_nilai", "inventory_roll", docs[0]["roll_id"] if docs else "",
                {"roll": [d.get("roll_no") for d in docs], "kunci": payload.kunci,
                 "total": round(sum(float(d.get("selisih") or 0) for d in docs), 2)},
                reason=payload.alasan, scope_entity_id=(docs[0].get("entity_id") if docs else "") or "")
    lihat = await has_permission(actor, "costing", "view")
    return {"penurunan": [_penurunan(d, lihat) for d in docs], "jumlah": len(docs)}
