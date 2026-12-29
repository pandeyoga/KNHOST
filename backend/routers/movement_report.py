"""ADAPTASI P2 — Laporan Mutasi & Kartu Stok (Operasi Gudang › Mutasi; panel kartu stok di Stok Barang).

Izin `inventory.view`; cakupan PT dari konteks entitas (`entity_ctx`, header X-Entity-Id) + pagar lokasi kerja.
Aturan saldo, tanda qty, dan pemeriksaan diri: `services/movement_report_service.py`.
"""
from typing import Any, Dict

from fastapi import APIRouter, Request
from fastapi.responses import Response

from dependencies import require_permission
from entity_scope import entity_ctx
from services import movement_report_service as svc

router = APIRouter(prefix="/api")

_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _f(dari: str, sampai: str, warehouse_id: str, product_id: str, lot: str, arah: str, jenis: str, cari: str,
       per: str, entity_id: str, location_view: bool) -> svc.Saringan:
    return svc.saringan(dari, sampai, warehouse_id=warehouse_id, product_id=product_id, lot=lot, arah=arah,
                        jenis=jenis, cari=cari, per=per, entity_id=entity_id, location_view=location_view)


async def _boleh(request: Request) -> None:
    """Isinya nama gudang, rak, dan dokumen tiap mutasi, jadi selain `inventory.view` pembacanya melihat rak (STOK-1)."""
    from services.field_visibility import wajib_lihat
    await wajib_lihat(await require_permission(request, "inventory", "view"), "rak", "Barang masuk dan keluar per gudang dilihat oleh gudang.")


@router.get("/inventory/movement-report/summary")
async def movement_report_summary(request: Request, dari: str = "", sampai: str = "", warehouse_id: str = "",
                                  product_id: str = "", lot: str = "", arah: str = "", jenis: str = "",
                                  cari: str = "", per: str = "produk", entity_id: str = "",
                                  location_view: bool = False, format: str = "json", bagian: str = "",
                                  sesudah: str = "", baris: int = 0) -> Any:
    """Ringkasan per produk (opsional per gudang/lot): saldo awal, masuk, keluar, saldo akhir (qty & roll), dalam
    perjalanan, selisih buku + peringatan. `arah`/`jenis`/`cari` memilih segmen yang punya mutasi cocok di periode —
    angkanya tetap utuh. `format=xlsx` → berkas Excel ringkasan yang sama. Layar (G5-D): `bagian=baris` → satu halaman menurut
    SKU (`sesudah` = `lanjut` halaman lalu, `baris` = jumlah baris)."""
    await _boleh(request)
    ctx = await entity_ctx(request)
    f = _f(dari, sampai, warehouse_id, product_id, lot, arah, jenis, cari, per, entity_id, location_view)
    if bagian == "baris":
        return await svc.halaman_ringkasan(ctx, f, sesudah, baris)
    data = await svc.ringkasan(ctx, f)
    if (format or "").lower() == "xlsx":
        nama = f"laporan-mutasi_{f.dari}_{f.sampai}.xlsx"
        return Response(content=svc.xlsx_ringkasan(data), media_type=_XLSX,
                        headers={"Content-Disposition": f'attachment; filename="{nama}"',
                                 "Access-Control-Expose-Headers": "Content-Disposition"})
    return data


@router.get("/inventory/movement-report/check")
async def movement_report_check(request: Request, dari: str = "", sampai: str = "", warehouse_id: str = "",
                                product_id: str = "", lot: str = "", arah: str = "", jenis: str = "", cari: str = "",
                                per: str = "produk", entity_id: str = "", location_view: bool = False) -> Dict[str, Any]:
    """G5-D — pemeriksaan seluruh ringkasan tanpa barisnya: jumlah baris, jumlah selisih buku, peringatan terbesar. Layar
    memintanya sesudah halaman pertama tampil."""
    await _boleh(request)
    ctx = await entity_ctx(request)
    f = _f(dari, sampai, warehouse_id, product_id, lot, arah, jenis, cari, per, entity_id, location_view)
    return await svc.periksa_ringkasan(ctx, f)


@router.get("/inventory/movement-report/rows")
async def movement_report_rows(request: Request, dari: str = "", sampai: str = "", warehouse_id: str = "",
                               product_id: str = "", lot: str = "", arah: str = "", jenis: str = "", cari: str = "",
                               entity_id: str = "", location_view: bool = False, skip: int = 0,
                               limit: int = 50) -> Dict[str, Any]:
    """Rincian mutasi periode, terbaru dulu, berhalaman (`limit` ≤ 200): waktu, jenis (label katalog), dokumen
    (nomor + tautan), roll, lot, qty bertanda, asal → tujuan, pelaku."""
    await _boleh(request)
    ctx = await entity_ctx(request)
    f = _f(dari, sampai, warehouse_id, product_id, lot, arah, jenis, cari, "produk", entity_id, location_view)
    return await svc.rincian(ctx, f, skip, limit)


@router.get("/inventory/stock-card")
async def stock_card(request: Request, product_id: str = "", dari: str = "", sampai: str = "",
                     warehouse_id: str = "", lot: str = "", entity_id: str = "",
                     location_view: bool = False) -> Dict[str, Any]:
    """Kartu stok satu produk (+ gudang/lot): saldo awal, baris mutasi fisik + saldo berjalan, saldo akhir, selisih
    buku."""
    await _boleh(request)
    ctx = await entity_ctx(request)
    f = _f(dari, sampai, warehouse_id, product_id, lot, "", "", "", "produk", entity_id, location_view)
    return await svc.kartu_stok(ctx, f)
