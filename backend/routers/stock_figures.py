"""FIX-2 — API "dua angka" stok (LOKAL + GLOBAL) + rincian saat diminta + site POS tersimpan di server.

* GET `/api/stock/figures?product_ids=a,b[&site_id=]` → {scope, definitions, items: {pid: {unit, local, global}}}
* GET `/api/stock/figures/{product_id}[?site_id=&city=&customer_id=&gabung=]` → jendela satu barang (STOK-1): tujuh kartu, asal angka Siap
  dijanjikan, yang akan datang, Tersedia per gudang, per PT, nilai (pemegang `costing.view`), dan `sales` = tiga angka Tersedia · Dipesan ·
  Akan datang bebas per kota (G5-B; `sales=0` = tidak dihitung, untuk layar yang tidak menampilkannya). `gabung` = barang lain yang di layar sales tampil sebagai satu pilihan (grade/asal/pemasok disembunyikan).
* GET/PUT `/api/stock/my-site` → site POS pilihan pengguna (keputusan B3a #3 — dulu hanya `sessionStorage` klien)

Angka dari SATU layanan `services/stock_figures.py`. `site_id` hanya mengubah cakupan TAMPILAN angka LOKAL (bukan
pagar akses); rincian PT di luar izin pengguna tetap tampil sebagai angka tanpa dokumen roll/HPP (keputusan B3a #7).
"""
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel

from db import db
from core_utils import now_iso
from dependencies import current_user, require_permission
from entity_scope import entity_ctx
from services import stock_figures as sf

router = APIRouter(prefix="/api")


async def _site_or_400(site_id: str) -> str:
    site_id = (site_id or "").strip()
    if site_id and not await db.warehouse_sites.find_one({"id": site_id}, {"_id": 1}):
        raise HTTPException(status_code=400, detail=f"Site tidak dikenal: {site_id}")
    return site_id


async def _city_or_400(city: str) -> str:
    """G1-D — kunci kota yang punya lokasi terdaftar; "" bila tidak diisi."""
    from services import kota as _kota
    k = _kota.kunci_kota(city)
    if (city or "").strip() and not await _kota.lokasi_di_kota(k):
        raise HTTPException(status_code=400, detail=f"Belum ada lokasi gudang di {_kota.nama_kota(city) or city}.")
    return k


@router.get("/stock/figures")
async def stock_figures(request: Request, product_ids: str = Query("", description="koma; wajib"),
                        site_id: Optional[str] = Query(None), entity_id: Optional[str] = Query(None),
                        city: Optional[str] = Query(None)) -> Dict[str, Any]:
    await require_permission(request, "product", "view")
    ids: List[str] = [x.strip() for x in (product_ids or "").split(",") if x.strip()][:1000]
    if not ids:
        raise HTTPException(status_code=400, detail="Isi product_ids (dipisah koma).")
    ctx = await entity_ctx(request)
    if entity_id and entity_id != "all" and entity_id not in (ctx.allowed_entity_ids or []):
        raise HTTPException(status_code=403, detail="Tidak berwenang atas entitas ini")
    scope = await sf.viewer_scope(ctx, site_id=await _site_or_400(site_id or ""), entity_id=entity_id or "",
                                  city=await _city_or_400(city or ""))
    return {"scope": sf.scope_public(scope), "definitions": sf.DEFINITIONS,
            "items": await sf.figures_for(ids, scope)}


@router.get("/stock/figures/{product_id}")
async def stock_figures_detail(product_id: str, request: Request, site_id: Optional[str] = Query(None),
                               entity_id: Optional[str] = Query(None), city: Optional[str] = Query(None),
                               customer_id: Optional[str] = Query(None), gabung: str = Query(""), sales: bool = Query(True)) -> Dict[str, Any]:
    actor = await require_permission(request, "product", "view")
    prod = await db.products.find_one({"id": product_id}, {"_id": 0})
    if not prod:
        raise HTTPException(status_code=404, detail="Produk tidak ditemukan")
    from services import line_scope
    line_scope.assert_can_touch(actor, prod, what=f"Produk '{prod.get('name', product_id)}'")
    ctx = await entity_ctx(request)
    if entity_id and entity_id != "all" and entity_id not in (ctx.allowed_entity_ids or []):
        raise HTTPException(status_code=403, detail="Tidak berwenang atas entitas ini")
    scope = await sf.viewer_scope(ctx, site_id=await _site_or_400(site_id or ""), entity_id=entity_id or "",
                                  city=await _city_or_400(city or ""))
    kota = _kota_dipilih(city or "", actor)
    lain = [x for x in dict.fromkeys(i.strip() for i in gabung.split(",")) if x and x != product_id][:20]
    for p in await db.products.find({"id": {"$in": lain}}, {"_id": 0}).to_list(None) if lain else []:
        line_scope.assert_can_touch(actor, p, what=f"Produk '{p.get('name', p['id'])}'")
    from dependencies import has_permission
    from services.field_visibility import hidden_for_user
    tertutup = await hidden_for_user(actor)
    out = await sf.detail(product_id, scope, visible_entity_ids=list(ctx.allowed_entity_ids or []), city=kota, customer_id=customer_id or "",
                          cakupan=sf.cakupan_stok(ctx, entity_id or ""), gabung=lain, nilai=await has_permission(actor, "costing", "view"),
                          tanpa_rak="rak" in tertutup, tanpa_mutu="grade" in tertutup, sales=sales)
    if lain and sales:
        from services import stok_sales
        out["sales"] = stok_sales.gabung([out["sales"], *[
            await stok_sales.satu_barang(x, scope, city=kota, customer_id=customer_id or "") for x in lain]])
    return out


def _kota_dipilih(city: str, user: Dict[str, Any]) -> str:
    """Kota yang ditandai di tabel tiga angka: yang diminta layar, selain itu kota jualan tersimpan."""
    from services import kota as _kota
    return _kota.kunci_kota(city or user.get("pos_city") or "")


class MySiteIn(BaseModel):
    site_id: str = ""
    city: str = ""   # G1-D — kota jualan (nama atau kunci); klien lama mengirim `site_id`


async def _lokasi_jualan(site_id: str, city: str) -> Dict[str, Any]:
    """Bentuk jawaban `/stock/my-site`: kota jualan + lokasinya. Lokasi hanya terisi bila sudah pasti (dipilih, atau
    kota itu hanya punya satu lokasi)."""
    from services import kota as _kota
    site = await db.warehouse_sites.find_one({"id": site_id}, {"_id": 0}) if site_id else None
    k = _kota.kunci_kota(city) or _kota.kota_lokasi(site)
    return {"site_id": site_id if site else "", "site_name": (site or {}).get("name", ""),
            "city": k, "city_name": _kota.nama_kota(k)}


@router.get("/stock/my-site")
async def get_my_site(request: Request) -> Dict[str, Any]:
    user = await current_user(request)
    return {**await _lokasi_jualan(user.get("pos_site_id") or "", user.get("pos_city") or ""),
            "home_site_ids": user.get("location_site_ids") or []}


@router.put("/stock/my-site")
async def put_my_site(payload: MySiteIn, request: Request) -> Dict[str, Any]:
    """Simpan lokasi jualan (POS/HP) pengguna di server — dipakai angka LOKAL & bawaan "Mulai jualan". G1-D — sales
    memilih KOTA; `site_id` (klien lama) tetap diterima dan kotanya ikut disimpan."""
    user = await current_user(request)
    from services import kota as _kota
    sid = await _site_or_400(payload.site_id)
    city = await _city_or_400(payload.city) or await _kota.kota_dari_lokasi(sid)
    if payload.city.strip():
        di_kota = await _kota.lokasi_di_kota(city)
        sid = sid if sid in di_kota else (di_kota[0] if len(di_kota) == 1 else "")
    await db.users.update_one({"id": user["id"]}, {"$set": {"pos_site_id": sid, "pos_city": city,
                                                            "pos_site_updated_at": now_iso()}})
    return await _lokasi_jualan(sid, city)
