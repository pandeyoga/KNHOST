"""F1b (D-14) — Router **Daftar Harga per Pelanggan**.

  GET    /api/customer-prices?customer_id=&search=       — grid per produk (global·PT·pelanggan·khusus·efektif)
  GET    /api/customer-prices/pelanggan?search=               — pelanggan yang sudah punya harga sendiri + jumlah barangnya
  GET    /api/customer-prices/records?customer_id=&product_id=&status=  — histori record
  GET    /api/customer-prices/quote?customer_id=&product_ids=&quantity= — harga efektif massal (POS/keranjang)
  GET    /api/customer-prices/floor?product_id=&price=                  — batas bawah + apakah butuh persetujuan
  GET    /api/customer-prices/export?customer_id=              — unduh CSV (BOM UTF-8)
  POST   /api/customer-prices                                  — tetapkan harga
  POST   /api/customer-prices/import                           — impor massal (rows / csv_text)
  PATCH  /api/customer-prices/{price_id}                       — ubah harga/masa berlaku
  DELETE /api/customer-prices/{price_id}                       — nonaktifkan (histori tetap)

Akses: permission `pricelist` — `manage` menetapkan, `view` melihat. PP-08 (A14) — pemegang `price_approval.create` (sales, Admin Sales)
mengajukan harga dari layar yang sama; selalu diputus manajer.

Penjagaan harga: harga di bawah batas bawah (harga PT/HPP) TIDAK langsung berlaku —
router hanya menyimpan record `pending_approval`; keputusannya diambil di layar
**Persetujuan Harga** yang sudah ada (`/api/price-approvals/{id}/approve`).
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response

from dependencies import audit, require_permission
from entity_scope import entity_ctx, resolve_list_scope
from pagination import envelope, get_page_params, is_paged
from schemas_customer_price import (CustomerPriceCreate, CustomerPriceImportIn)
from services import customer_price_service as svc
from services import simpan_usang
from services import owner_scope   # G1-E — harga toko hanya untuk pemegang tokonya (peran bercakupan terbatas)
from services import price_guard_service as guard

router = APIRouter(prefix="/api")
BATAS_TANPA_HALAMAN = 1000


def _eid(entity_id: Optional[str], ctx) -> str:
    return entity_id if entity_id and entity_id != "all" else ctx.active_entity_id


def _assert_entity(eid: str, ctx) -> None:
    if eid not in ctx.allowed_entity_ids:
        raise HTTPException(status_code=403, detail="Tidak berwenang atas entitas ini")


@router.get("/customer-prices")
async def customer_price_grid(request: Request, customer_id: str = Query(...),
                              entity_id: Optional[str] = Query(None),
                              search: str = "", only_with_price: bool = False, only_with_special: bool = False) -> Dict[str, Any]:
    """G5-D — `page`/`page_size` = satu halaman (`items`, `total`); tanpa keduanya paling banyak `BATAS_TANPA_HALAMAN`
    baris pada `rows` + tanda `truncated`. Hitungan di atas daftar selalu atas semua barang yang cocok."""
    actor = await require_permission(request, "pricelist", "view")
    await owner_scope.pagari_pelanggan(actor, customer_id)
    ctx = await entity_ctx(request)
    eid = _eid(entity_id, ctx)
    _assert_entity(eid, ctx)
    page, size, q, _ = get_page_params(request)
    paged = is_paged(request)
    skip, limit = ((page - 1) * size, size) if paged else (0, BATAS_TANPA_HALAMAN)
    try:
        out = await svc.grid(eid, customer_id, search=search or q, actor=actor, hanya_berharga=only_with_price, hanya_khusus=only_with_special,
                             skip=skip, limit=limit)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if paged:
        rows = out.pop("rows")
        return {**out, **envelope(rows, out["total"], page, size)}
    return {**out, "truncated": out["total"] > len(out["rows"])}


@router.get("/customer-prices/pelanggan")
async def customer_price_owners(request: Request, entity_id: Optional[str] = Query(None), search: str = "") -> Dict[str, Any]:
    """PRODUK-1 (T-17) — pelanggan yang sudah punya harga sendiri di PT ini (halaman; terakhir berubah di atas)."""
    actor = await require_permission(request, "pricelist", "view")
    ctx = await entity_ctx(request)
    eid = _eid(entity_id, ctx)
    _assert_entity(eid, ctx)
    page, size, q, _ = get_page_params(request, default_size=25)
    out = await svc.pelanggan_berharga(await owner_scope.saring_daftar("customer_prices", {}, ctx, eid),
                                       actor=actor, search=search or q, skip=(page - 1) * size, limit=size)
    return {**envelope(out["rows"], out["total"], page, size), "menunggu": out["menunggu"]}


@router.get("/customer-prices/records")
async def customer_price_records(request: Request, customer_id: Optional[str] = Query(None),
                                 product_id: Optional[str] = Query(None),
                                 status: Optional[str] = Query(None),
                                 entity_id: Optional[str] = Query(None)) -> List[Dict[str, Any]]:
    actor = await require_permission(request, "pricelist", "view")
    ctx = await entity_ctx(request)
    if customer_id:
        await owner_scope.pagari_pelanggan(actor, customer_id)
        scope = resolve_list_scope("customer_prices", {}, ctx, entity_id)
    else:
        scope = await owner_scope.saring_daftar("customer_prices", {}, ctx, entity_id)
    return await svc.list_records(scope, customer_id=customer_id, product_id=product_id,
                                  status=status)


@router.get("/customer-prices/purchase-history")
async def customer_purchase_history(request: Request, customer_id: str = Query(...), product_id: str = Query(...),
                                    entity_id: Optional[str] = Query(None),
                                    limit: int = Query(20, ge=1, le=100)) -> Dict[str, Any]:
    """M21 (pemilik 16 Nov) — harga yang BENAR-BENAR dibeli pelanggan untuk satu barang: tanggal, pesanan, qty, harga,
    dan asal harganya (harga khusus / harga pelanggan / harga PT / umum / pesanan khusus). Pesanan batal & sample
    tidak dihitung. Lingkup PT sama dengan daftar harga pelanggan."""
    actor = await require_permission(request, "pricelist", "view")
    await owner_scope.pagari_pelanggan(actor, customer_id)
    ctx = await entity_ctx(request)
    scope = resolve_list_scope("sales_orders", {}, ctx, entity_id)
    from db import db
    from services.incentive_achievement import PRICE_SOURCE_LABEL as _LBL
    PRICE_SOURCE_LABEL = {**_LBL, "special_order_contract": "Kontrak pesanan khusus"}
    q = {**scope, "customer_id": customer_id, "items.product_id": product_id,
         "status": {"$nin": ["cancelled", "rejected", "expired", "draft"]}, "is_sample": {"$ne": True}}
    q = await owner_scope.saring_pesanan(actor, customer_id, q)
    rows: List[Dict[str, Any]] = []
    async for so in db.sales_orders.find(q, {"_id": 0, "id": 1, "number": 1, "status": 1, "created_at": 1,
                                            "order_date": 1, "items": 1}).sort("created_at", -1).limit(limit):
        for it in so.get("items") or []:
            if it.get("product_id") != product_id:
                continue
            src = str(it.get("price_source") or "")
            rows.append({
                "so_id": so["id"], "so_number": so.get("number", ""), "status": so.get("status", ""),
                "date": so.get("order_date") or so.get("created_at", ""),
                "qty": it.get("quantity"), "unit": it.get("unit", ""), "price": it.get("price"),
                "normal_price": it.get("normal_price") or it.get("list_price"),
                "price_source": src, "price_source_label": PRICE_SOURCE_LABEL.get(src, src or PRICE_SOURCE_LABEL[""]),
                "price_approval_id": it.get("price_approval_id") or it.get("special_price_id") or "",
            })
    return {"items": rows[:limit]}


@router.get("/customer-prices/quote")
async def customer_price_quote(request: Request, customer_id: str = Query(...),
                               product_ids: str = Query(""),
                               quantity: Optional[float] = Query(None),
                               quantities: str = Query(""), units: str = Query(""),
                               include_special: bool = Query(True),
                               entity_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    """Harga efektif (harga khusus → pelanggan → PT → global) untuk banyak produk.

    Dipakai POS/keranjang dalam SATU panggilan (dulu satu panggilan per produk ke
    `/price-approvals/effective`) supaya harga di layar SAMA dengan harga yang
    disimpan pesanan. `quantities` dan `units` (urutannya sama dengan `product_ids`) = isi keranjang: harganya dihitung untuk jumlah
    dan satuan itu, `harga_satuan` = harga baris pesanannya.
    """
    actor = await require_permission(request, "pricelist", "view")
    await owner_scope.pagari_pelanggan(actor, customer_id)
    ctx = await entity_ctx(request)
    eid = _eid(entity_id, ctx)
    _assert_entity(eid, ctx)
    ids = [p.strip() for p in (product_ids or "").split(",") if p.strip()]
    if not ids:
        return {"customer_id": customer_id, "entity_id": eid, "prices": {}, "count": 0,
                "special_count": 0}
    from db import db
    prods = await db.products.find({"id": {"$in": ids}}, {"_id": 0}).to_list(len(ids) + 1)
    pmap = {p["id"]: p for p in prods}
    from services.baris_harga import urai
    baris = [b for b in urai(product_ids, quantities, units) if b[0] in pmap]
    prices = await svc.harga_baris(eid, customer_id, baris, pmap) if baris else await svc.resolve_many(
        eid, customer_id, ids, pmap, include_special=include_special, quantity=quantity)
    return {"customer_id": customer_id, "entity_id": eid, "prices": prices,
            "count": sum(1 for v in prices.values() if v.get("source") == "customer"),
            "special_count": sum(1 for v in prices.values()
                                 if v.get("source") == "special_approval")}


@router.get("/customer-prices/floor")
async def customer_price_floor(request: Request, product_id: str = Query(...),
                               price: Optional[float] = Query(None),
                               entity_id: Optional[str] = Query(None)) -> Dict[str, Any]:
    """Batas bawah harga untuk satu produk + apakah nominal `price` butuh persetujuan.

    Dipakai form "Tetapkan Harga" agar peringatan yang dilihat user PERSIS sama
    dengan keputusan yang nanti diambil server (satu definisi: price_guard_service).
    """
    await require_permission(request, "pricelist", "view")
    ctx = await entity_ctx(request)
    eid = _eid(entity_id, ctx)
    _assert_entity(eid, ctx)
    from db import db
    product = await db.products.find_one({"id": product_id}, {"_id": 0})
    if not product:
        raise HTTPException(status_code=404, detail="Produk tidak ditemukan")
    if price is None:
        return await guard.floor_for(eid, product)
    return await guard.evaluate(float(price), eid, product)


@router.get("/customer-prices/export")
async def customer_price_export(request: Request, customer_id: str = Query(...),
                                only_with_price: bool = Query(False),
                                entity_id: Optional[str] = Query(None)) -> Response:
    actor = await require_permission(request, "pricelist", "view")
    await owner_scope.pagari_pelanggan(actor, customer_id)
    ctx = await entity_ctx(request)
    eid = _eid(entity_id, ctx)
    _assert_entity(eid, ctx)
    try:
        content, fname = await svc.export_csv(eid, customer_id, only_with_price)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return Response(content=content, media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{fname}"'})


async def _penetap(request: Request) -> "tuple[Dict[str, Any], bool]":
    """A14 — (pelaku, hanya mengajukan). Pemegang `pricelist.manage` menetapkan; pemegang `price_approval.create` mengajukan dari layar yang
    sama: alasannya wajib, buktinya dilampirkan sebelum masuk antrean (`/price-approvals/{id}/submit`), dan selalu diputus manajer."""
    from dependencies import current_user, has_permission
    if await has_permission(await current_user(request), "pricelist", "manage"):
        return await require_permission(request, "pricelist", "manage"), False
    return await require_permission(request, "price_approval", "create"), True


@router.post("/customer-prices")
async def create_customer_price(payload: CustomerPriceCreate, request: Request,
                                dilihat: Optional[Dict[str, Any]] = Depends(simpan_usang.penanda)) -> Dict[str, Any]:
    actor, diajukan = await _penetap(request)
    ctx = await entity_ctx(request)
    eid = (payload.entity_id or "").strip() or ctx.active_entity_id
    _assert_entity(eid, ctx)
    await owner_scope.pagari_pelanggan(actor, payload.customer_id, ubah=True)
    if diajukan:   # A14 — syarat yang dulu berlaku di Pengajuan Harga Khusus
        from input_rules import require_reason
        require_reason(payload.note, label="Alasan harga khusus")
    try:
        rec = await svc.create_price(payload.model_dump(), eid, actor, dilihat=dilihat, diajukan=diajukan)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    await audit(actor.get("name", ""), "customer_price_created", "customer_price", rec["id"],
                {"entity_id": eid, "customer": rec.get("customer_name"),
                 "product": rec.get("product_name"), "sell_price": rec.get("sell_price"),
                 "valid_from": rec.get("valid_from"),
                 "approval_required": rec.get("approval_required", False),
                 "price_approval_id": rec.get("price_approval_id", "")})
    return rec


@router.post("/customer-prices/import")
async def import_customer_prices(payload: CustomerPriceImportIn,
                                 request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "pricelist", "manage")
    ctx = await entity_ctx(request)
    eid = (payload.entity_id or "").strip() or ctx.active_entity_id
    _assert_entity(eid, ctx)
    await owner_scope.pagari_pelanggan(actor, payload.customer_id, ubah=True)
    rows = [r.model_dump() for r in payload.rows]
    parse_errors: List[str] = []
    if not rows and payload.csv_text:
        rows, parse_errors = svc.parse_csv(payload.csv_text)
    if not rows:
        raise HTTPException(status_code=400,
                            detail="Tidak ada baris harga yang bisa diimpor. "
                                   + (" ".join(parse_errors[:3]) if parse_errors else
                                      "Isi kolom: sku;nama;harga;berlaku_dari;berlaku_sampai;catatan"))
    try:
        res = await svc.import_rows(eid, payload.customer_id, rows, actor)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    res["errors"] = (parse_errors + res.get("errors", []))[:50]
    await audit(actor.get("name", ""), "customer_price_imported", "customer_price",
                payload.customer_id, {"applied": res["applied"], "rows": res["total_rows"],
                                      "pending": res.get("pending", 0), "entity_id": eid})
    return res


@router.delete("/customer-prices/{price_id}")
async def delete_customer_price(price_id: str, request: Request, dilihat: str = "") -> Dict[str, Any]:
    """`dilihat` (G2-C) = status harga di layar saat tombolnya ditekan; sudah diputus manajer di antaranya → 409."""
    actor, pengaju = await _penetap(request)
    ctx = await entity_ctx(request)
    rec = await svc.get_record(price_id)
    if not rec:
        raise HTTPException(status_code=404, detail="Harga pelanggan tidak ditemukan")
    await owner_scope.pagari(rec, "customer_prices", ctx)
    if pengaju and not (rec.get("status") == svc.STATUS_PENDING and rec.get("created_by_id") == actor.get("id")):   # hanya pengajuannya sendiri
        await require_permission(request, "pricelist", "manage")
    try:
        res = await svc.deactivate_price(price_id, actor, dilihat)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if not res.get("deactivated"):
        return res
    await audit(actor.get("name", ""), "customer_price_deactivated", "customer_price",
                price_id, {"customer": rec.get("customer_name"),
                           "product": rec.get("product_name"),
                           "approval_cancelled": res.get("approval_cancelled", 0)})
    return res
