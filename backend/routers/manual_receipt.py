"""ADAPTASI P1a — Barang Masuk Manual (BMM, `manual_receipts`; spec
`docs/superpowers/specs/2026-12-20-mode-adaptasi-inventory-design.md` §6.2, §7). Logika di
`services/manual_receipt_service.py`.

    POST /api/inventory/manual-receipts                  `inventory.manual_in` — buat draf
    GET  /api/inventory/manual-receipts                  `inventory.view` — ?status=draft,posted&warehouse_id=&dari=&sampai=
                                                         &q=&skip=&limit= → {items, total, skip, limit, truncated, petunjuk}
    GET  /api/inventory/manual-receipts/{id}             `inventory.view` — + baris (nama produk), roll yang lahir, petunjuk
    PUT  /api/inventory/manual-receipts/{id}             `inventory.manual_in` — ganti isi draf
    POST /api/inventory/manual-receipts/{id}/post        `inventory.manual_in` — posting (roll per panjang, tanpa jurnal)
    POST /api/inventory/manual-receipts/{id}/cancel      `inventory.manual_in` — batalkan draf {reason}

Tulis hanya saat mode adaptasi PT dokumen menyala (403 `MODE_ADAPTASI_MATI`); baca selalu boleh. Dokumen dipagari PT
AKTIF (detail seketat daftar — `assert_active_entity_access`; mode gabungan = PT penugasan) dan lokasi kerja gudang
(`location_scope`). HPP baris hanya tampil bagi pemegang izin lihat HPP
(`strip_cost_fields`). Layarnya tidak memuat isian harga (GUDANG-1, U08): kosong = HPP master, HPP master kosong = rollnya diisi
Keuangan di Harga Pokok Stok. Mengirimnya tanpa `costing.set` → 403 `HPP_TANPA_IZIN`; draf yang diubah mempertahankan HPP barisnya. Awalan ikut `IDEMPOTENT_PREFIXES`
(kirim ulang ber-`Idempotency-Key` = satu draf / satu posting).
"""
from contextlib import nullcontext
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, Field

import penjaga_isian
from core_utils import OptMoneyDecimal, QtyDecimal, strip_cost_fields
from db import db
from dependencies import audit, has_permission, require_permission
from entity_scope import assert_active_entity_access, entity_ctx, resolve_list_scope
from pagination import build_search, clamp_limit, merge_query, window_meta
from services import manual_receipt_service as svc

router = APIRouter(prefix="/api")
CARI = ("number", "supplier_name", "supplier_dn_number", "note")


class BarisIn(BaseModel):
    line_id: str = Field("", max_length=40)
    product_id: str = Field(..., min_length=1, max_length=80)
    lot: str = Field(..., min_length=1, max_length=60)
    grade: str = Field("", max_length=20)
    unit: str = Field("", max_length=20)
    unit_cost: OptMoneyDecimal = Field(None, ge=0, allow_inf_nan=False)   # HPP per satuan baris (opsional, B-5)
    bin_id: Optional[str] = Field(None, max_length=80)
    lengths: List[QtyDecimal] = Field(default_factory=list, max_length=svc.MAKS_ROLL)   # panjang per roll (satuan baris)


class BmmIn(BaseModel):
    warehouse_id: str = Field(..., min_length=1, max_length=80)
    date: str = Field("", max_length=10)
    supplier_name: str = Field("", max_length=160)
    supplier_id: str = Field("", max_length=80)
    supplier_dn_number: str = Field("", max_length=80)
    note: str = Field("", max_length=500)
    lines: List[BarisIn] = Field(default_factory=list, max_length=svc.MAKS_BARIS)
    owner_entity_id: str = Field("", max_length=80)   # G3-A — pemilik barang (hanya dipakai saat membuat, orang gudang)


class BatalIn(BaseModel):
    reason: str = Field("", max_length=500)


def _keluar(doc: Dict[str, Any], user: Dict[str, Any]) -> Dict[str, Any]:
    return strip_cost_fields(doc, user.get("role"))


async def boleh_isi_hpp(user: Dict[str, Any]) -> bool:
    """GUDANG-1 (U08) — harga pokok ditetapkan Keuangan: hanya pemegang `costing.set`. Layarnya sudah tidak punya isiannya."""
    return await has_permission(user, "costing", "set")


async def _tolak_hpp_tanpa_izin(user: Dict[str, Any], payload: "BmmIn") -> None:
    """Yang dinilai HPP yang DIKETIK orangnya (`diketik`): HPP tersimpan yang dikembalikan pintu tulis-balik ke barisnya
    bukan ketikan, jadi draf ber-HPP tetap bisa disimpan gudang."""
    from services.isian_tersembunyi import diketik
    if not await boleh_isi_hpp(user) and any(isinstance(ln, dict) and ln.get("unit_cost") for ln in diketik(payload).get("lines") or []):
        raise HTTPException(status_code=403, detail={
            "code": "HPP_TANPA_IZIN",
            "message": "Harga pokok diisi bagian Keuangan. Kosongkan harganya; barangnya tetap tercatat."})


async def _dokumen(request: Request, receipt_id: str) -> Dict[str, Any]:
    """Dokumen ada + milik PT aktif + gudangnya di lokasi kerja pengguna (404 bila tidak)."""
    doc = await svc.get(receipt_id)
    ctx = await entity_ctx(request)
    assert_active_entity_access(doc, svc.COLL, ctx)
    # tinjauan akhir m2 — pagar lokasi kerja (gudang dokumen) sama dengan daftar: di luar lokasi = tidak ada (404)
    from services import location_scope
    if not location_scope.doc_in_scope(svc.COLL, doc, getattr(ctx, "warehouse_ids", None)):
        raise HTTPException(status_code=404, detail="Barang Masuk Manual tidak ditemukan di PT dan lokasi kerja Anda.")
    return doc


async def _pagar_tulis(user: Dict[str, Any], entity_id: str, warehouse_id: str) -> None:
    from services import adaptasi_service, location_scope
    await adaptasi_service.wajib_aktif(entity_id)
    await location_scope.assert_warehouse(user, warehouse_id, "mencatat Barang Masuk Manual di gudang ini")


async def _jejak(user: Dict[str, Any], aksi: str, doc: Dict[str, Any], data: Optional[Dict[str, Any]] = None) -> None:
    await audit(user.get("name", ""), f"manual_receipt_{aksi}", "manual_receipt", doc["id"],
                {"number": doc.get("number", ""), "status": doc.get("status", ""), "warehouse_id": doc.get("warehouse_id"),
                 "total_rolls": doc.get("total_rolls", 0), "total_qty": doc.get("total_qty", 0), **(data or {})},
                scope_entity_id=doc.get("entity_id") or "")


@router.post("/inventory/manual-receipts")
async def create_manual_receipt(payload: BmmIn, request: Request) -> Dict[str, Any]:
    """Buat draf Barang Masuk Manual untuk PT aktif."""
    user = await require_permission(request, "inventory", "manual_in")
    ctx = await entity_ctx(request)
    if not ctx.lintas_pt_gudang and (ctx.view_all or not ctx.active_entity_id):
        raise HTTPException(status_code=400, detail="Pilih satu PT di bilah atas sebelum mencatat Barang Masuk Manual.")
    from services.lingkup_gudang import pt_isian   # G3-A — petugas gudang menyebut pemilik barangnya di formulir
    ent = pt_isian(ctx, payload.owner_entity_id) if ctx.lintas_pt_gudang else ctx.active_entity_id
    await _pagar_tulis(user, ent, payload.warehouse_id)
    await _tolak_hpp_tanpa_izin(user, payload)
    from services import mungkin_kembar   # PP-15 (PG-299)
    await mungkin_kembar.tanya_surat_jalan(ent, payload.supplier_id or "", payload.supplier_dn_number or "", nama=payload.supplier_name or "")
    doc = await svc.create(payload.model_dump(exclude={"owner_entity_id"}), user, ent)
    await _jejak(user, "created", doc)
    return _keluar(await svc.tampil(doc), user)


@router.get("/inventory/manual-receipts")
async def list_manual_receipts(request: Request, status: str = "", warehouse_id: str = "", dari: str = "",
                               sampai: str = "", q: str = "", entity_id: Optional[str] = None,
                               skip: int = Query(0), limit: int = Query(50)) -> Dict[str, Any]:
    user = await require_permission(request, "inventory", "view")
    flt = resolve_list_scope(svc.COLL, {}, await entity_ctx(request), entity_id)
    sts = [s for s in (x.strip() for x in status.split(",")) if s]
    if sts:
        flt["status"] = {"$in": sts}
    if warehouse_id.strip():
        flt["warehouse_id"] = warehouse_id.strip()
    rentang = {k: v for k, v in (("$gte", dari.strip()[:10]), ("$lte", sampai.strip()[:10])) if v}
    if rentang:
        flt["date"] = rentang
    if q.strip():
        flt = merge_query(flt, build_search(q.strip(), list(CARI)))
    lim, sk = clamp_limit(limit, 50, 200), clamp_limit(skip, 0, 10 ** 7, minimum=0)
    total = await db[svc.COLL].count_documents(flt)
    rows = await db[svc.COLL].find(flt, {"_id": 0, "lines": 0, "roll_ids": 0}) \
        .sort([("date", -1), ("created_at", -1), ("id", 1)]).skip(sk).limit(lim).to_list(lim)
    items = [_keluar(r, user) for r in await svc.tampil_daftar(rows)]
    return {"items": items, **window_meta(total, len(items), sk, lim), "petunjuk": svc.PETUNJUK}


@router.get("/inventory/manual-receipts/{receipt_id}")
async def get_manual_receipt(receipt_id: str, request: Request) -> Dict[str, Any]:
    user = await require_permission(request, "inventory", "view")
    return _keluar(await svc.tampil(await _dokumen(request, receipt_id)), user)


@router.put("/inventory/manual-receipts/{receipt_id}")
async def update_manual_receipt(receipt_id: str, payload: BmmIn, request: Request) -> Dict[str, Any]:
    """Ganti isi draf (kepala + semua baris)."""
    user = await require_permission(request, "inventory", "manual_in")
    lama = await _dokumen(request, receipt_id)
    await _pagar_tulis(user, lama["entity_id"], payload.warehouse_id)
    await _tolak_hpp_tanpa_izin(user, payload)
    isi = payload.model_dump()
    nama_lain = isi["supplier_id"] == lama.get("supplier_id") and isi["supplier_name"].strip() != str(lama.get("supplier_name") or "").strip()
    if nama_lain:
        isi["supplier_id"] = ""
    with penjaga_isian.boleh("nama lain diketik: bukan lagi pemasok yang tadinya dipilih dari master") if nama_lain else nullcontext():
        doc = await svc.update(receipt_id, isi, user)
    await _jejak(user, "updated", doc)
    return _keluar(await svc.tampil(doc), user)


@router.post("/inventory/manual-receipts/{receipt_id}/post")
async def post_manual_receipt(receipt_id: str, request: Request) -> Dict[str, Any]:
    """Posting: satu roll per panjang (stok masuk), tanpa jurnal (mode adaptasi, A-1). Klik ganda → 409."""
    user = await require_permission(request, "inventory", "manual_in")
    lama = await _dokumen(request, receipt_id)
    from services import location_scope
    await location_scope.assert_warehouse(user, lama.get("warehouse_id") or "", "mencatat Barang Masuk Manual di gudang ini")
    from services import mungkin_kembar   # PP-15 (PG-299) — dua draf untuk surat jalan yang sama: yang kedua ditanya saat barangnya masuk
    await mungkin_kembar.tanya_surat_jalan(lama["entity_id"], lama.get("supplier_id") or "", lama.get("supplier_dn_number") or "", nama=lama.get("supplier_name") or "",
                                           kecuali=[receipt_id])
    doc = await svc.post(receipt_id, user)
    await _jejak(user, "posted", doc, {"roll_ids": doc.get("roll_ids") or []})
    return _keluar(await svc.tampil(doc), user)


@router.post("/inventory/manual-receipts/{receipt_id}/cancel")
async def cancel_manual_receipt(receipt_id: str, payload: BatalIn, request: Request) -> Dict[str, Any]:
    user = await require_permission(request, "inventory", "manual_in")
    lama = await _dokumen(request, receipt_id)
    await _pagar_tulis(user, lama["entity_id"], lama.get("warehouse_id") or "")
    doc = await svc.cancel(receipt_id, payload.reason, user)
    await _jejak(user, "cancelled", doc, {"reason": payload.reason.strip()})
    return _keluar(await svc.tampil(doc), user)
