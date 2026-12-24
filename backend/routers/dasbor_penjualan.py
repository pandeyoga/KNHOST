"""G5-A — Dasbor Penjualan: `/api/penjualan/{opsi,ringkasan,tren,rincian,dokumen,unduh}`.

Pintu = izin sendiri `sales_dashboard.view` (unduhan: + `sales_dashboard.export`). Pagar = PT (konteks badan usaha),
cakupan data peran (`data_scope`, porsi sales), dan pagar lini akun. Semua angka dari `services/dasbor_penjualan.py`.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response

from dependencies import audit, has_permission, require_permission
from entity_scope import entity_ctx, resolve_scope_ids
from pagination import envelope, get_page_params
from services import dasbor_penjualan as dp
from services import definisi_penjualan as defs

router = APIRouter(prefix="/api/penjualan", tags=["dasbor-penjualan"])


def _pilih() -> Any:
    """Saringan yang boleh diisi beberapa kali. Objek baru per parameter: FastAPI menulis nama parameternya ke objek ini,
    jadi satu objek bersama membuat semua saringan membaca parameter terakhir."""
    return Query(default=[], max_length=50)


def isian(periode: str = "bulan_ini", dari: str = "", sampai: str = "", banding: str = "sebelumnya",
          entity_id: Optional[str] = None, pelanggan: List[str] = _pilih(), barang: List[str] = _pilih(),
          kategori: List[str] = _pilih(), warna: List[str] = _pilih(), kota: List[str] = _pilih(),
          sales: List[str] = _pilih(), saluran: List[str] = _pilih()) -> Dict[str, Any]:
    """Isian saringan yang sama untuk semua endpoint (dibaca dari alamat; belum diperiksa)."""
    return {"periode": periode, "dari": dari, "sampai": sampai, "banding": banding, "entity_id": entity_id,
            "dims": {"pelanggan": pelanggan, "barang": barang, "kategori": kategori, "warna": warna, "kota": kota,
                     "sales": sales, "saluran": saluran}}


async def _masuk(request: Request, isi: Dict[str, Any]) -> Tuple[dp.Saringan, Dict[str, Any]]:
    """Satu pintu semua endpoint dan unduhan: izin, lalu isian layar → `Saringan` bercakupan pelaku."""
    actor = await require_permission(request, "sales_dashboard", "view")
    from services.data_scope import owner_ids
    from services.line_scope import visibility_query
    from services.nominal import tersembunyi_untuk
    ids = resolve_scope_ids(await entity_ctx(request), isi["entity_id"] or None)
    try:
        p = dp.periode_dari(isi["periode"], isi["dari"], isi["sampai"])
        b = dp.pembanding(p, isi["banding"])
    except dp.SaringanSalah as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    s = dp.Saringan(periode=p, entity_ids=ids, banding=b, cara_banding=isi["banding"],
                    dims={k: v for k, v in isi["dims"].items() if v}, pemilik=await owner_ids(actor),
                    lini=visibility_query(actor, "line_code"),
                    tersembunyi="harga_jual" in await tersembunyi_untuk(actor))
    return s, actor


def _cakupan(s: dp.Saringan, actor: Dict[str, Any]) -> Dict[str, Any]:
    if s.pemilik is None:
        return {"milik_sendiri": False, "tim": False, "teks": "Semua pesanan pada PT yang dipilih."}
    tim = len(s.pemilik) > 1
    teks = "Hanya bagian penjualan Anda dan tim Anda." if tim else \
        "Hanya bagian penjualan Anda. Pesanan yang dibagi dengan sales lain dihitung sebesar bagian Anda."
    return {"milik_sendiri": True, "tim": tim, "teks": teks}


async def _jawab(kerja) -> Any:
    try:
        return await kerja
    except dp.SaringanSalah as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/opsi")
async def opsi(request: Request, jenis: str, q: str = "", isi: Dict[str, Any] = Depends(isian)) -> Dict[str, Any]:
    s, _ = await _masuk(request, isi)
    return {"items": await _jawab(dp.opsi(s, jenis, q))}


@router.get("/ringkasan")
async def ringkasan(request: Request, isi: Dict[str, Any] = Depends(isian)) -> Dict[str, Any]:
    s, actor = await _masuk(request, isi)
    segar = await dp.segarkan()
    pt = await dp._nama("pt", s.entity_ids)
    return {**await dp.ringkasan(s), "data": segar, "cakupan": _cakupan(s, actor),
            "pt": [{"id": i, "nama": (pt.get(i) or {}).get("nama", i)} for i in s.entity_ids],
            "bisa_unduh": await has_permission(actor, "sales_dashboard", "export"),
            "definisi": {"pesanan": defs.KETERANGAN[defs.PESANAN], "terkirim": defs.KETERANGAN[defs.TERKIRIM]}}


@router.get("/tren")
async def tren(request: Request, ukuran: str = "pesanan", butir: str = "", isi: Dict[str, Any] = Depends(isian)) -> Dict[str, Any]:
    s, _ = await _masuk(request, isi)
    await dp.segarkan()
    return await _jawab(dp.tren(s, ukuran, butir))


@router.get("/rincian")
async def rincian(request: Request, belah: str = "pelanggan", isi: Dict[str, Any] = Depends(isian)) -> Dict[str, Any]:
    s, _ = await _masuk(request, isi)
    await dp.segarkan()
    page, page_size, q, sort = get_page_params(request)
    r = await _jawab(dp.rincian(s, belah, q, sort or "-pesanan", lewati=(page - 1) * page_size, ambil=page_size))
    return {**envelope(r["rows"], r["jumlah"]["baris"], page, page_size),
            "belah": belah, "judul": r["judul"], "jumlah": r["jumlah"], "sort": r["urut"]}


@router.get("/dokumen")
async def dokumen(request: Request, ukuran: str = "pesanan", sebab: str = "",
                  isi: Dict[str, Any] = Depends(isian)) -> Dict[str, Any]:
    s, _ = await _masuk(request, isi)
    await dp.segarkan()
    page, page_size, q, sort = get_page_params(request)
    r = await _jawab(dp.dokumen(s, ukuran, sebab=sebab, q=q, urut=sort or "-tanggal",
                                lewati=(page - 1) * page_size, ambil=page_size))
    return {**envelope(r.pop("items"), r.pop("total"), page, page_size), **r}


@router.get("/unduh")
async def unduh(request: Request, format: str = Query("xlsx", pattern="^(xlsx|pdf)$"), belah: str = "pelanggan",
                butir: str = "", hanya: str = "", ukuran: str = "pesanan", sebab: str = "", q: str = "", sort: str = "",
                isi: Dict[str, Any] = Depends(isian)) -> Response:
    """Laporan penjualan menurut saringan aktif: ringkas berkop PT, grafik/tabel tren, rincian belahan yang sedang
    dilihat, dan daftar dokumennya (Excel). `hanya` = satu daftar saja: tabel rincian atau daftar dokumen yang dibuka."""
    await require_permission(request, "sales_dashboard", "export")
    from services import dasbor_penjualan_unduh as unduhan
    s, actor = await _masuk(request, isi)
    segar = await dp.segarkan()
    ctx = await entity_ctx(request)
    berkas, nama, tipe = await _jawab(unduhan.buat(s, format, butir=butir, hanya=hanya, oleh=actor.get("name") or "",
                                                   cakupan=_cakupan(s, actor)["teks"], segar=segar,
                                                   daftar=unduhan.Daftar(belah, ukuran, sebab, q[:100], sort),
                                                   kop=s.entity_ids[0] if len(s.entity_ids) == 1 else ctx.active_entity_id))
    await audit(actor.get("name", ""), "export.sales_dashboard", "sales_dashboard", nama,
                {"format": format, "dari": s.periode.date_from.isoformat(), "sampai": s.periode.date_to.isoformat(),
                 "pt": s.entity_ids, "saringan": s.dims, "belah": belah, "hanya": hanya})
    return Response(content=berkas, media_type=tipe, headers={"Content-Disposition": f'attachment; filename="{nama}"'})
