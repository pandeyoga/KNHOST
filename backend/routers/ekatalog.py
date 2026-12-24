"""G8-A — e-katalog, sisi sales: `/api/ekatalog*`.

Pintu = izin `ekatalog.view/create/update`; isi = cakupan PT sesi + cakupan data peran (milik sendiri / tim / semua), di luar
itu 404. Katalog berharga menuntut `nominal.harga_jual` (menyusun, memperbarui, membuka tautan, dan PDF).
"""
from typing import Any, Dict, List, Optional, Tuple

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from db import db
from dependencies import audit, require_permission
from entity_scope import entity_ctx, resolve_list_scope, resolve_requested_entity
from pagination import build_search, envelope, fetch_page, get_page_params, merge_query, parse_sort
from services import ekatalog_barang as barang
from services import ekatalog_service as svc
from services.app_url import public_app_url

router = APIRouter(prefix="/api/ekatalog")


class BarangIn(BaseModel):
    artikel: str = Field(..., max_length=80)
    warna: List[str] = Field(default_factory=list, max_length=500)   # kosong = semua warna


class KatalogIn(BaseModel):
    judul: str = Field("", max_length=80)
    catatan: str = Field("", max_length=500)
    customer_id: str = Field("", max_length=80)
    dengan_harga: bool = False
    kontak_nama: str = Field("", max_length=60)
    kontak_wa: str = Field("", max_length=30)
    barang: List[BarangIn] = Field(default_factory=list, max_length=200)
    bagian: List[str] = Field(default_factory=list, max_length=10)
    kategori: List[str] = Field(default_factory=list, max_length=50)
    entity_id: Optional[str] = None


async def _satu(request: Request, actor: Dict[str, Any], katalog_id: str, *, harga: bool = False) -> Tuple[Dict[str, Any], bool]:
    """(katalog, boleh melihat harga). `harga=True`: katalog berharga ditolak bagi akun tanpa izin harga jual."""
    d = await svc.ambil(actor, resolve_list_scope("ekatalog", {"id": katalog_id}, await entity_ctx(request)))
    lihat = await svc.boleh_harga(actor)
    if harga and d.get("dengan_harga") and not lihat:
        raise HTTPException(status_code=403, detail=svc.PESAN_TANPA_HARGA)
    return d, lihat


async def _catat(actor: Dict[str, Any], aksi: str, d: Dict[str, Any]) -> None:
    await audit(actor["name"], aksi, "ekatalog", d["id"],
                {"judul": d["judul"], "customer_name": d["customer_name"], "dengan_harga": d["dengan_harga"],
                 "jumlah_artikel": d["jumlah_artikel"], "berlaku_sampai": d["berlaku_sampai"]}, scope_entity_id=d["entity_id"])


@router.get("")
async def daftar(request: Request, status: str = "", entity_id: Optional[str] = None) -> Dict[str, Any]:
    actor = await require_permission(request, "ekatalog", "view")
    q = resolve_list_scope("ekatalog", {}, await entity_ctx(request), entity_id)
    q = merge_query(q, await svc.klausa_pemilik(actor))
    if status:
        q = merge_query(q, svc.klausa_status(status))
    page, page_size, cari, sort_raw = get_page_params(request)
    if cari:
        q = merge_query(q, build_search(cari, ["judul", "customer_name", "sales_name"]))
    field, arah = parse_sort(sort_raw, ("created_at", "judul", "berlaku_sampai", "dibuka.kali", "dibuka.terakhir"))
    items, total = await fetch_page(db.ekatalog, q, page, page_size, sort_field=field, sort_dir=arah,
                                    projection=svc.PROYEKSI_BARIS)
    alamat, lihat = public_app_url(request), await svc.boleh_harga(actor)
    return envelope([svc.tampil(d, alamat, lihat) for d in items], total, page, page_size)


@router.get("/pilihan")
async def pilihan(request: Request, customer_id: str = "") -> Dict[str, Any]:
    """Isi awal form: kategori & sorotan yang ada barangnya, masa berlaku, batas artikel, dan kontak sales."""
    actor = await require_permission(request, "ekatalog", "create")
    ent = (await entity_ctx(request)).active_entity_id
    await svc.pelanggan_tujuan(actor, customer_id)
    grup = barang.kelompokkan(await barang.daftar_tawar(actor, customer_id))
    kategori: Dict[str, int] = {}
    asal = {}
    for a, varian in grup.items():
        kat = str(varian[0].get("category") or "")
        if kat:
            kategori[kat] = kategori.get(kat, 0) + 1
        asal.update({p["id"]: a for p in varian})
    bagian = []
    for kode, label in barang.BAGIAN.items():
        ids = await barang.sumber_bagian(kode, ent, customer_id)
        bagian.append({"kode": kode, "label": label, "jumlah": len({asal[i] for i in ids if i in asal})})
    u = await db.users.find_one({"id": actor["id"]}, {"_id": 0, "name": 1, "phone": 1}) or {}
    return {"kategori": [{"kode": k, "label": k, "jumlah": n} for k, n in sorted(kategori.items())], "bagian": bagian,
            "berlaku_sampai": await svc.batas_berlaku(ent), "berlaku_hari": int(await svc.nilai("ekatalog.berlaku_hari", ent)),
            "maks_artikel": await svc.maks_artikel(ent), "boleh_harga": await svc.boleh_harga(actor),
            "kontak": {"nama": u.get("name") or "", "wa": u.get("phone") or await svc.wa_terakhir(actor["id"])}}


@router.get("/barang")
async def daftar_barang(request: Request, kategori: str = "", customer_id: str = "") -> Dict[str, Any]:
    """Pemilih barang: artikel yang boleh ditawarkan ke pelanggan tujuan, dengan warna dan ketersediaannya (tanpa angka)."""
    actor = await require_permission(request, "ekatalog", "create")
    await svc.pelanggan_tujuan(actor, customer_id)
    page, page_size, cari, _ = get_page_params(request)
    grup = [(a, v) for a, v in barang.kelompokkan(await barang.daftar_tawar(actor, customer_id)).items()
            if (not kategori or str(v[0].get("category") or "") == kategori) and (not cari or barang.cocok_cari(v, cari))]
    awal = (page - 1) * page_size
    return envelope(await barang.baris_pemilih(grup[awal:awal + page_size]), len(grup), page, page_size)


@router.post("")
async def buat(payload: KatalogIn, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "ekatalog", "create")
    ent = resolve_requested_entity(await entity_ctx(request), payload.entity_id)
    d = await svc.buat(actor, ent, payload.model_dump())
    await _catat(actor, "ekatalog_dibuat", d)
    return await svc.rincian(d, public_app_url(request), await svc.boleh_harga(actor))


@router.get("/{katalog_id}")
async def rincian(katalog_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "ekatalog", "view")
    d, lihat = await _satu(request, actor, katalog_id)
    return await svc.rincian(d, public_app_url(request), lihat)


@router.post("/{katalog_id}/perbarui")
async def perbarui(katalog_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "ekatalog", "update")
    d, lihat = await _satu(request, actor, katalog_id, harga=True)
    d = await svc.perbarui(actor, d)
    await _catat(actor, "ekatalog_diperbarui", d)
    return await svc.rincian(d, public_app_url(request), lihat)


@router.post("/{katalog_id}/cabut")
async def cabut(katalog_id: str, request: Request) -> Dict[str, Any]:
    actor = await require_permission(request, "ekatalog", "update")
    d, lihat = await _satu(request, actor, katalog_id)
    if await svc.cabut(actor, d):
        await _catat(actor, "ekatalog_dicabut", d)
    return await svc.rincian(d, public_app_url(request), lihat)


@router.get("/{katalog_id}/pdf")
async def unduh_pdf(katalog_id: str, request: Request) -> Response:
    actor = await require_permission(request, "ekatalog", "view")
    d, _ = await _satu(request, actor, katalog_id, harga=True)
    from services.ekatalog_pdf import pdf
    isi, nama = await pdf(d)
    return Response(content=isi, media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="{nama}"', "Cache-Control": "no-store"})
