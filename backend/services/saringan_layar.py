"""G1-C — saringan LAYAR untuk unduhan: layar yang menyaring memakai aturan server (kelompok status "Penjualan Saya",
kwitansi yang belum dicocokkan) mengirim NAMA saringannya (`screen_filter = "nama"` atau `"nama:pilihan"`), dan Pusat Export
memakai kueri yang SAMA dengan daftar di layar itu.

Kenapa ada: saringan seperti itu tidak bisa ditulis sebagai kondisi kolom, sehingga tombol Unduh dulu diam-diam
mengunduh semua baris. Menambah saringan: satu fungsi `(user, ctx, pilihan) → {"query", "text"}` yang memanggil service
pemilik daftarnya (jangan menyalin kuerinya), lalu daftarkan di `SARINGAN` per dataset. `search_fields` (opsional) = kolom
yang dicari kotak cari layar itu bila berbeda dari kolom cari datasetnya.
"""
from __future__ import annotations

from typing import Any, Awaitable, Callable, Dict, Tuple

Hasil = Dict[str, Any]


async def _pesanan_saya(user: Dict[str, Any], _ctx, pilihan: str) -> Hasil:
    from services import penjualan_saya_service as svc
    kelompok = pilihan or "semua"
    if kelompok not in svc.KELOMPOK_STATUS:
        raise KeyError(kelompok)
    return {"query": svc.klausa_pesanan(user, {}, kelompok), "search_fields": list(svc.PESANAN_CARI), "text": f"Penjualan Saya · {svc.KELOMPOK_STATUS[kelompok][0]}"}


async def _retur_saya(user: Dict[str, Any], _ctx, pilihan: str) -> Hasil:
    from services import sales_ownership
    if pilihan:
        raise KeyError(pilihan)
    return {"query": await sales_ownership.return_clause(user, mine=True), "text": "Penjualan Saya · Retur"}


async def _kwitansi_belum_cocok(_user: Dict[str, Any], ctx, pilihan: str) -> Hasil:
    from services.ar_receipt_service import saringan_verifikasi
    if pilihan:
        raise KeyError(pilihan)
    pt = "" if ctx.view_all else (ctx.active_entity_id or "")
    return {"query": await saringan_verifikasi(bank_verified="false", older_than_days="", entity_id=pt),
            "text": "Belum dicocokkan dengan mutasi bank melewati batas wajar"}


async def _status_ekatalog(_user: Dict[str, Any], _ctx, pilihan: str) -> Hasil:
    from services.ekatalog_service import STATUS, klausa_status
    if pilihan not in STATUS:
        raise KeyError(pilihan)
    return {"query": klausa_status(pilihan), "text": f"Status katalog: {pilihan}"}


async def _prospek_diam(_user: Dict[str, Any], ctx, pilihan: str) -> Hasil:
    from services.crm_omnichannel_service import klausa_diam
    if pilihan:
        raise KeyError(pilihan)
    return {"query": await klausa_diam(ctx.allowed_entity_ids if ctx.view_all else [ctx.active_entity_id]), "text": "Prospek diam"}


async def _kunjungan_sales(user: Dict[str, Any], _ctx, pilihan: str) -> Hasil:
    from services.kunjungan_service import klausa_sales
    from services.data_scope import owns
    if not pilihan or not await owns(user, pilihan):
        raise KeyError(pilihan)
    return {"query": await klausa_sales([pilihan]), "text": "Satu sales"}


async def _keep_pending(user: Dict[str, Any], ctx, pilihan: str) -> Hasil:
    """Pesanan di balik kartu Keep & Pending. `keep_barang` = semua pemegang di daftar per barang (termasuk pesanan yang
    sebagian barangnya masih ditunggu, yang di daftar per pesanan tampil di Pending)."""
    from doc_status_registry import KEADAAN_BARANG
    from entity_scope import resolve_list_scope
    from services import keep_pending as kp, sales_ownership
    ambil = {"keep": lambda d: d["keep"], "pending": lambda d: d["pending_orders"], "belum": lambda d: d["belum_verifikasi"],
             "keep_barang": lambda d: [o for b in d["keep_products"] for o in b["orders"]]}[pilihan]
    d = await kp.isi(sales_ownership.apply_scope(resolve_list_scope("sales_orders", {}, ctx, None), user), ctx.active_entity_id or "")
    kata = {"keep": "keep", "keep_barang": "keep", "pending": "pending", "belum": "belum_verifikasi"}[pilihan]
    return {"query": {"id": {"$in": sorted({o["order_id"] for o in ambil(d)})}}, "text": f"Keep & Pending · {KEADAAN_BARANG[kata]}",
            "search_fields": ["number", "customer_name", "sales_name", "items.product_name", "items.sku"]}


async def _roll_di_gudang(_user: Dict[str, Any], _ctx, pilihan: str) -> Hasil:
    """GUDANG-2 — isi rak dan roll yang belum punya rak: hanya yang benar-benar ada di gudang; `pilihan` = satu dokumen kedatangan."""
    from services.location_service import klausa_fisik, klausa_kedatangan
    from services.movement_label_service import nomor_dokumen
    if not pilihan:
        return {"query": klausa_fisik(), "text": "Roll yang ada di gudang"}
    nomor = (await nomor_dokumen([pilihan])).get(pilihan) or ""
    return {"query": {"$and": [klausa_fisik(), klausa_kedatangan(pilihan)]}, "text": f"Kedatangan {nomor}".strip()}


def _posisi(jenis: str) -> Callable[..., Awaitable[Hasil]]:
    """G4-B — saringan "Posisi" daftar retur jual dan retur beli (`a` atau `a,b`)."""
    async def bangun_posisi(_user: Dict[str, Any], _ctx, pilihan: str) -> Hasil:
        from services.posisi_retur import PILIHAN
        from services.posisi_retur_saring import saringan
        nama = [PILIHAN[jenis][k] for k in pilihan.split(",")]      # KeyError bila tidak dikenal
        return {"query": saringan(jenis, pilihan), "text": f"Posisi: {', '.join(nama)}"}
    return bangun_posisi


#: (nama saringan, dataset) → pembangun kueri.
SARINGAN: Dict[Tuple[str, str], Callable[..., Awaitable[Hasil]]] = {
    ("penjualan_saya", "sales_orders"): _pesanan_saya,
    ("penjualan_saya", "sales_returns"): _retur_saya,
    ("belum_cocok_bank", "ar_receipts"): _kwitansi_belum_cocok,
    ("ekatalog_status", "ekatalog"): _status_ekatalog,   # G8-A
    ("prospek_diam", "crm_leads"): _prospek_diam,        # G6-D
    ("kunjungan_sales", "sales_visits"): _kunjungan_sales,   # G6-D
    ("keep_pending", "sales_orders"): _keep_pending,         # G5-C
    ("roll_di_gudang", "inventory_rolls"): _roll_di_gudang,   # GUDANG-2
    ("posisi", "sales_returns"): _posisi("sales_return"),    # G4-B
    ("posisi", "purchase_returns"): _posisi("purchase_return"),
}


async def bangun(dataset: str, isi: str, user: Dict[str, Any], ctx) -> Hasil:
    """`KeyError` bila saringan/pilihannya tidak dikenal untuk dataset itu (pemanggil menolak, bukan mengabaikan)."""
    nama, _, pilihan = isi.partition(":")
    return await SARINGAN[(nama, dataset)](user, ctx, pilihan)
