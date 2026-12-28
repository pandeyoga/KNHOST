"""F1a — Pricelist per-entitas router (harga jual per-PT, histori & tanggal efektif).

Akses: permission module "pricelist" (admin/manager: view+manage; sales: view).
Kontrak respons: list = ARRAY langsung (records), grid = objek {rows,...}.
Koleksi `entity_prices` SCOPED via entity_id (entity_scope).

FASE E-4 (E4.7) menambah: grid **tiga angka + asal harga**, tombol
**kembalikan ke harga global** (melepas override tanpa menghapus riwayat), serta
**ekspor/impor CSV** di server (bukan loop satu-satu dari layar).
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Query, Response

from dependencies import audit, has_permission, require_permission
from entity_scope import entity_ctx, resolve_list_scope, assert_entity_access
from pagination import envelope, get_page_params, is_paged
from schemas import EntityPriceCreate, EntityPriceImportIn
from services import pricelist_service as svc
from services import simpan_usang

router = APIRouter(prefix="/api")
BATAS_TANPA_HALAMAN = 1000


def _assert_entity(eid: str, ctx) -> None:
    if eid not in ctx.allowed_entity_ids:
        raise HTTPException(status_code=403, detail="Tidak berwenang atas entitas ini")


@router.get("/pricelist")
async def pricelist_grid(request: Request, entity_id: Optional[str] = Query(None),
                         search: str = "", only_with_price: bool = False) -> Dict[str, Any]:
    """Grid pricelist: satu baris per produk (harga global + harga entitas + efektif).

    G5-D — `page`/`page_size` = satu halaman (`items`, `total`); tanpa keduanya paling banyak `BATAS_TANPA_HALAMAN` baris
    pada `rows` dan `truncated` menandai sisanya. `summary` selalu atas semua barang yang cocok."""
    actor = await require_permission(request, "pricelist", "view")
    ctx = await entity_ctx(request)
    eid = entity_id or ctx.active_entity_id
    _assert_entity(eid, ctx)
    page, size, q, _ = get_page_params(request)
    paged = is_paged(request)
    skip, limit = ((page - 1) * size, size) if paged else (0, BATAS_TANPA_HALAMAN)
    out = await svc.daftar_harga(eid, search=search or q, actor=actor, hanya_khusus=only_with_price, skip=skip, limit=limit)
    if paged:
        return {**envelope(out["rows"], out["total"], page, size), "entity_id": eid, "summary": out["summary"]}
    return {"entity_id": eid, "rows": out["rows"], "count": out["total"], "summary": out["summary"],
            "truncated": out["total"] > len(out["rows"])}


@router.get("/pricelist/records")
async def pricelist_records(request: Request, product_id: str = None,
                            entity_id: str = None) -> List[Dict[str, Any]]:
    """Histori harga (semua record) ter-scope entitas, filter opsional per produk."""
    await require_permission(request, "pricelist", "view")
    ctx = await entity_ctx(request)
    scope = resolve_list_scope("entity_prices", {}, ctx, entity_id)
    return await svc.list_records(scope, product_id=product_id)


@router.get("/pricelist/export")
async def pricelist_export(request: Request, entity_id: Optional[str] = Query(None),
                           only_with_price: bool = Query(False)) -> Response:
    """Unduh CSV harga badan usaha (siap dibuka Excel, pemisah `;`)."""
    await require_permission(request, "pricelist", "view")
    ctx = await entity_ctx(request)
    eid = entity_id or ctx.active_entity_id
    _assert_entity(eid, ctx)
    content, fname = await svc.export_csv(eid, only_with_price)
    return Response(content=content, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{fname}"'})


@router.post("/pricelist/import")
async def pricelist_import(payload: EntityPriceImportIn, request: Request) -> Dict[str, Any]:
    """Impor massal harga badan usaha dari CSV (atau baris terurai).

    Baris tanpa kolom harga DILEWATI (bukan dianggap nol) — supaya satu impor
    tidak diam-diam menghapus harga khusus ribuan produk.
    """
    actor = await require_permission(request, "pricelist", "manage")
    ctx = await entity_ctx(request)
    eid = (payload.entity_id or "").strip() or ctx.active_entity_id
    _assert_entity(eid, ctx)
    rows = [r.model_dump() for r in payload.rows]
    parse_errors: List[str] = []
    if not rows and payload.csv_text:
        rows, parse_errors = svc.parse_csv(payload.csv_text)
    if not rows:
        raise HTTPException(
            status_code=400,
            detail="Tidak ada baris harga yang bisa diimpor. "
                   + (" ".join(parse_errors[:3]) if parse_errors else
                      "Isi kolom: sku;nama_produk;harga_global;harga_entitas;"
                      "berlaku_dari;berlaku_sampai;catatan"))
    res = await svc.import_rows(eid, rows, actor.get("name", ""), pratinjau=payload.pratinjau, alasan=payload.alasan,
                                tetap_lanjut=payload.tetap_lanjut, dilihat=payload.dilihat)
    res["errors"] = (parse_errors + res.get("errors", []))[:50]
    if payload.pratinjau:
        return res
    await audit(actor.get("name", ""), "entity_price_imported", "entity_price", eid,
                {"applied": res["applied"], "rows": res["total_rows"], "entity_id": eid, "impor_id": res["impor_id"],
                 "harga": res["perubahan"][:500]})   # harga lama tiap baris ikut tercatat
    return res


@router.get("/pricelist/impor")
async def pricelist_imports(request: Request, entity_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    """PG-769 — impor harga terakhir yang masih bisa dibatalkan."""
    await require_permission(request, "pricelist", "manage")
    ctx = await entity_ctx(request)
    eid = entity_id or ctx.active_entity_id
    _assert_entity(eid, ctx)
    return {"items": await svc.daftar_impor(eid)}


@router.get("/pricelist/tiap-pt")
async def price_per_entity(request: Request, product_id: str = Query(...), mulai: str = Query(""), sampai: str = Query("")) -> Dict[str, Any]:
    """A13 — harga umum satu barang dan harga yang dipakai di tiap PT yang boleh dilihat pemakainya. Bagi penggantinya: pesanan berjalan yang
    memuat barang itu, sebagai pengingat bahwa harganya tidak ikut berubah."""
    actor = await require_permission(request, "pricelist", "view")
    ctx = await entity_ctx(request)
    try:
        out = await svc.harga_tiap_pt(product_id, list(ctx.allowed_entity_ids), mulai, sampai)
        if await has_permission(actor, "pricelist", "manage") and await has_permission(actor, "order", "view"):
            out["pesanan_berjalan"] = await svc.pesanan_berjalan(product_id, list(ctx.allowed_entity_ids))
        return out
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.delete("/pricelist/override/{product_id}")
async def revert_to_global(product_id: str, request: Request,
                           entity_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    """Kembalikan satu produk ke HARGA GLOBAL untuk badan usaha ini.

    Riwayat tidak dihapus (record dinonaktifkan) supaya angka pada pesanan lama
    tetap bisa dijelaskan.
    """
    actor = await require_permission(request, "pricelist", "manage")
    ctx = await entity_ctx(request)
    eid = entity_id or ctx.active_entity_id
    _assert_entity(eid, ctx)
    try:
        res = await svc.remove_override(eid, product_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(actor.get("name", ""), "entity_price_reverted_to_global", "entity_price",
                product_id, {"entity_id": eid, "deactivated": res["deactivated"],
                             "product": res.get("product_name", "")})
    return res


@router.post("/pricelist")
async def create_price(payload: EntityPriceCreate, request: Request,
                       dilihat: Optional[Dict[str, Any]] = Depends(simpan_usang.penanda)) -> Dict[str, Any]:
    actor = await require_permission(request, "pricelist", "manage")
    ctx = await entity_ctx(request)
    eid = (payload.entity_id or "").strip() or ctx.active_entity_id
    if payload.semua_pt:
        return await _semua_pt(payload, eid, ctx, actor, dilihat)
    _assert_entity(eid, ctx)
    try:
        rec = await svc.create_price(payload.model_dump(), eid, actor.get("name", ""), dilihat=dilihat)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(actor.get("name", ""), "entity_price_created", "entity_price", rec["id"], {
        "entity_id": eid, "product": rec.get("product_name"),
        "sell_price": rec.get("sell_price"), "valid_from": rec.get("valid_from"), "alasan_di_bawah_modal": rec.get("alasan_di_bawah_modal", ""),
    })
    return rec


async def _semua_pt(payload: EntityPriceCreate, eid: str, ctx, actor: Dict[str, Any], dilihat: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """A13 — satu harga untuk semua PT aktif yang boleh diatur penggunanya."""
    pts = [e for e in await svc.pt_aktif() if e in ctx.allowed_entity_ids]
    if not pts:
        raise HTTPException(status_code=403, detail="Tidak berwenang atas entitas ini")
    try:
        res = await svc.tetapkan_semua({**payload.model_dump(), "entity_id": eid if eid in pts else ""}, pts, actor.get("name", ""), dilihat=dilihat)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(actor.get("name", ""), "price_set_all_entities", "products", payload.product_id, {
        "product": res["product_name"], "sell_price": res["sell_price"], "valid_from": res["valid_from"], "entity_ids": pts,
        "global_price_changed": res["harga_umum_berubah"], "global_price_before": res["harga_umum_lama"],
        "alasan_di_bawah_modal": payload.alasan.strip()})
    return res


@router.delete("/pricelist/{price_id}")
async def delete_price(price_id: str, request: Request, satu_impor: bool = Query(False)) -> Dict[str, Any]:
    """Harga dimatikan, harga sebelumnya berlaku lagi. `satu_impor` = berikut semua harga lain dari impor yang sama (PG-769)."""
    actor = await require_permission(request, "pricelist", "manage")
    ctx = await entity_ctx(request)
    rec = await svc.get_record(price_id)
    if not rec:
        raise HTTPException(status_code=404, detail="Harga tidak ditemukan")
    assert_entity_access(rec, "entity_prices", ctx)
    if satu_impor:
        try:
            res = await svc.batalkan_impor(rec["entity_id"], rec.get("impor_id") or "")
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e))
        await audit(actor.get("name", ""), "entity_price_import_undone", "entity_price", rec["entity_id"], {**res, "entity_id": rec["entity_id"]})
        return res
    try:
        res = await svc.deactivate_price(price_id)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(actor.get("name", ""), "entity_price_deactivated", "entity_price", price_id,
                {"product": rec.get("product_name"), "sell_price": rec.get("sell_price"), "harga_dibuka_lagi": res["harga_dibuka_lagi"]})
    return res
