"""G5-D (MK-5) — Aturan Hasil makloon (susut/sisa/yield per tahap × artikel × mitra, bertanggal) dan Perkiraan Hasil Jadi.

Wewenang hanya dari izin: lihat aturan = `makloon.view` ATAU `makloon_order.view` (pemakai SPK perlu tahu asal angka);
ubah aturan = `makloon.configure` (izin yang sudah mengubah pengaturan makloon di Pusat Pengaturan); perkiraan hasil jadi
= `makloon_estimate.view`. PT = PT sesi (`resolve_requested_entity` / cakupan daftar), bukan isi permintaan.
"""
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from db import db
from dependencies import audit, require_any_permission, require_permission
from entity_scope import assert_entity_access, entity_ctx, resolve_list_scope
from services import makloon_hasil_service as mh

router = APIRouter(prefix="/api")

#: Lihat aturan = `makloon.view` ATAU `makloon_order.view` (ditulis literal di tiap endpoint supaya peta endpoint → izin
#: statis `sapuan_peran_lib.peta_endpoint_izin` membacanya).


class AturanIn(BaseModel):
    stage_code: str = Field("", max_length=40)
    artikel_id: str = Field("", max_length=80)
    makloon_id: str = Field("", max_length=80)
    susut_pct: Optional[float] = None
    sisa_pct: Optional[float] = None
    yield_factor: Optional[float] = None
    alasan: str = Field("", max_length=300)
    aktif: bool = True
    berlaku_dari: str = Field("", max_length=32)


class BatalIn(BaseModel):
    alasan: str = Field("", max_length=300)


@router.get("/makloon-hasil/aturan")
async def daftar_aturan(request: Request, entity_id: Optional[str] = None, stage_code: str = "", artikel_id: str = "",
                        makloon_id: str = "", q: str = "", semua_versi: bool = False, tanggal: str = "",
                        page: int = 1, page_size: int = 50) -> Dict[str, Any]:
    """Aturan hasil yang berlaku (+ versi mendatang; `semua_versi` = juga yang digantikan/dibatalkan)."""
    await require_any_permission(request, [("makloon", "view"), ("makloon_order", "view")])
    ctx = await entity_ctx(request)
    query = resolve_list_scope(mh.COLL, {}, ctx, entity_id)
    try:
        return await mh.daftar(query, tanggal=tanggal, stage_code=stage_code, artikel_id=artikel_id,
                               makloon_id=makloon_id, q=q, semua_versi=semua_versi, page=page, page_size=page_size)
    except mh.AturanError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/makloon-hasil/aturan/riwayat")
async def riwayat_aturan(request: Request, stage_code: str, artikel_id: str = "", makloon_id: str = "") -> Dict[str, Any]:
    """Semua versi satu aturan (tahap × artikel × mitra) di PT aktif."""
    await require_any_permission(request, [("makloon", "view"), ("makloon_order", "view")])
    ctx = await entity_ctx(request)
    ent = getattr(ctx, "active_entity_id", "") or ""
    if not ent or ent == "all":
        raise HTTPException(status_code=400, detail="Pilih satu PT di bilah atas untuk melihat riwayat aturan.")
    return await mh.riwayat(ent, stage_code, artikel_id, makloon_id)


@router.get("/makloon-hasil/realisasi")
async def hasil_nyata(request: Request, entity_id: Optional[str] = None, stage_code: str = "", artikel_id: str = "",
                      makloon_id: str = "", bulan: int = 0) -> Dict[str, Any]:
    """O12-1 — hasil nyata langkah makloon yang diterima dalam N bulan terakhir (bawaan `makloon.realisasi_jendela_bulan`)
    per tahap × artikel × mitra × satuan: susut rencana vs susut nyata (pembanding aturan)."""
    await require_any_permission(request, [("makloon", "view"), ("makloon_order", "view")])
    ctx = await entity_ctx(request)
    from entity_scope import resolve_scope_ids
    ids = resolve_scope_ids(ctx, entity_id)
    return await mh.realisasi([i for i in ids if i and i != "all"], bulan=max(0, min(int(bulan or 0), 36)) or None,
                              stage_code=stage_code, artikel_id=artikel_id, makloon_id=makloon_id)


def _pt_tunggal(ctx: Any) -> str:
    ent = getattr(ctx, "active_entity_id", "") or ""
    if not ent or ent == "all":
        raise HTTPException(status_code=400, detail="Pilih satu PT di bilah atas: perkiraan dihitung dari stok, kain di "
                                                    "mitra, dan PO milik satu PT.")
    return ent


@router.get("/makloon-perkiraan")
async def perkiraan_hasil_jadi(request: Request, product_id: str) -> Dict[str, Any]:
    """N12-01 / O12-2 — perkiraan qty barang jadi dari stok tersedia, kain di mitra / SPK berjalan, dan PO bahan yang
    belum datang (terpisah), lewat rute utama artikel di PT aktif. HPP per satuan jadi disamarkan redaktor nominal tanpa
    `nominal.harga_pokok` (O12-4)."""
    await require_permission(request, "makloon_estimate", "view")
    ctx = await entity_ctx(request)
    from services import makloon_perkiraan_service as mp
    return await mp.perkiraan_jadi(product_id, entity_id=_pt_tunggal(ctx))


@router.get("/makloon-perkiraan/dari-bahan")
async def perkiraan_dari_bahan(request: Request, product_id: str, qty: Optional[float] = None) -> Dict[str, Any]:
    """Bahan → artikel jadi yang rute utamanya memakai bahan itu, faktor, dan perkiraan jadi untuk `qty` (bawaan: stok
    tersedia bahan di PT aktif)."""
    await require_permission(request, "makloon_estimate", "view")
    ctx = await entity_ctx(request)
    from services import makloon_perkiraan_service as mp
    if qty is not None and qty < 0:
        raise HTTPException(status_code=400, detail="Qty bahan tidak boleh negatif.")
    return await mp.dari_bahan(product_id, entity_id=_pt_tunggal(ctx), qty=qty)


@router.get("/makloon-perkiraan/kebutuhan")
async def kebutuhan_bahan(request: Request, product_id: str, qty: float, bahan_id: str = "") -> Dict[str, Any]:
    """GUDANG-2 (T-37) — bahan yang dibutuhkan untuk `qty` barang ini, dari barang jadi sampai bahan pertamanya, dalam satuan master masing-masing."""
    await require_permission(request, "makloon_estimate", "view")
    ctx = await entity_ctx(request)
    from services import makloon_perkiraan_service as mp
    if not 0 < qty <= 100_000_000:
        raise HTTPException(status_code=400, detail="Isi jumlah yang diinginkan, lebih dari 0.")
    return await mp.kebutuhan(product_id, qty, entity_id=_pt_tunggal(ctx), bahan_id=bahan_id.strip())


@router.get("/makloon-perkiraan/berjalan")
async def order_berjalan(request: Request, entity_id: Optional[str] = None, q: str = "", saring: str = "", page: int = 1,
                         page_size: int = 25) -> Dict[str, Any]:
    """GUDANG-2 (T-37) — order makloon yang sedang berjalan: bahan dikirim, perkiraan hasil, yang sudah kembali, sisa atau selisihnya. Tanpa angka uang.
    Izin: perkiraan (`makloon_estimate.view`) DAN order makloon (`makloon_order.view`), karena menyebut mitra dan nomor ordernya."""
    actor = await require_permission(request, "makloon_estimate", "view")
    await require_permission(request, "makloon_order", "view")
    ctx = await entity_ctx(request)
    from entity_scope import cakupan_daftar
    from services import line_scope as _lines
    from services import makloon_perkiraan_service as mp
    query = _lines.narrow(await cakupan_daftar("makloon_orders", {}, ctx, entity_id), actor, None)
    return await mp.berjalan(query, q=q, saring=saring, page=page, page_size=page_size)


@router.post("/makloon-hasil/aturan")
async def simpan_aturan(payload: AturanIn, request: Request) -> Dict[str, Any]:
    """Versi baru aturan hasil di PT aktif. Berlaku sejak tanggal mulai (paling cepat hari ini)."""
    actor = await require_permission(request, "makloon", "configure")
    ctx = await entity_ctx(request)
    try:
        row = await mh.simpan_versi(payload.model_dump(), entity_id=getattr(ctx, "active_entity_id", "") or "",
                                    actor=actor)
    except mh.AturanError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    await audit(actor.get("name", ""), "makloon_yield_rule_saved", "makloon_yield_rule", row["id"],
                {k: row.get(k) for k in ("stage_code", "artikel_id", "makloon_id", "susut_pct", "sisa_pct",
                                         "yield_factor", "aktif", "berlaku_dari")},
                reason=row.get("alasan") or "", scope_entity_id=row["entity_id"])
    return row


@router.post("/makloon-hasil/aturan/{rule_id}/batal")
async def batal_aturan(rule_id: str, payload: BatalIn, request: Request) -> Dict[str, Any]:
    """Batalkan versi yang BELUM berlaku (alasan wajib). Versi yang sudah berlaku tidak bisa dibatalkan (409)."""
    actor = await require_permission(request, "makloon", "configure")
    ctx = await entity_ctx(request)
    doc = await db[mh.COLL].find_one({"id": rule_id}, {"_id": 0, "entity_id": 1})
    if not doc:
        raise HTTPException(status_code=404, detail="Aturan hasil tidak ditemukan")
    assert_entity_access(doc, mh.COLL, ctx)
    try:
        row = await mh.batalkan(rule_id, entity_ids=[doc["entity_id"]], actor=actor, alasan=payload.alasan)
    except mh.AturanError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except mh.AturanKonflik as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    await audit(actor.get("name", ""), "makloon_yield_rule_cancelled", "makloon_yield_rule", rule_id,
                {"berlaku_dari": row.get("berlaku_dari")}, reason=payload.alasan, scope_entity_id=row["entity_id"])
    return row
