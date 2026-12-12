"""PLG-T10 (KP-5) — penjaga pesanan: SATU pemeriksaan pelanggan untuk semua jalur buat pesanan dari pelanggan.

Keputusan pemilik KP-5: toko hanya belanja di PT pengelolanya (`customers.entity_id`); pindah PT = PT lama berhenti
melayaninya. Uang tetap per (pelanggan, PT dokumen) — penjaga ini hanya menjaga dokumen BARU, tidak menyentuh pesanan
yang sudah ada (konfirmasi, setujui, kirim pesanan lama toko yang sudah pindah tetap jalan).

Dipasang di (`grep "sales_orders.insert_one|special_orders.insert_one"` + pengajuan harga):
* `routers/sales_orders.create_order` — checkout/POS, pesanan sampel & katalog; juga dipanggil konversi pesanan khusus
  (`routers/special_orders.convert_special_order_to_so`) dan pengganti retur (`return_replacement_service.create`);
* `routers/special_orders.create_special_order` — pesanan khusus baru;
* `routers/price_approvals.create_price_approval` — pengajuan harga khusus/langganan.

Pesanan LANJUTAN — dibuat sistem dari dokumen yang sudah berjalan: pengganti retur (Review Focus 2), SO hasil konversi
pesanan khusus yang sudah disetujui, pengajuan harga untuk pesanan yang sudah ada — hanya diperiksa status
pelanggannya; PT dan pemegang tidak (anti-sasaran: aturan baru tidak menolak pesanan yang sedang berjalan). Penanda
lanjutan di `create_order` = `pesanan_lanjutan(...)` (ContextVar yang dipasang pemanggil di server): bukan isian badan
permintaan dan bukan parameter rute, jadi API publik tidak berubah dan klien tidak bisa memintanya sendiri.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Dict, Iterator

from fastapi import HTTPException

from db import db
from services.customer_identity import assert_customer_usable

#: Asal pesanan lanjutan (nilai penanda `pesanan_lanjutan`).
PENGGANTI_RETUR = "pengganti_retur"
KONVERSI_PESANAN_KHUSUS = "konversi_pesanan_khusus"

_LANJUTAN: ContextVar[str] = ContextVar("kn_pesanan_lanjutan", default="")


@contextmanager
def pesanan_lanjutan(asal: str) -> Iterator[None]:
    """Tandai pesanan yang dibuat DI DALAM blok ini sebagai lanjutan dokumen yang sudah berjalan (`asal`)."""
    token = _LANJUTAN.set(asal)
    try:
        yield
    finally:
        _LANJUTAN.reset(token)


def lanjutan_berjalan() -> bool:
    """Benar di dalam `pesanan_lanjutan(...)` — dipakai `create_order` untuk meneruskan `pengganti_retur`."""
    return bool(_LANJUTAN.get())


def _galat(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


async def _nama_pemegang(customer: Dict[str, Any]) -> str:
    from services.customer_ownership import _nama_sales
    return customer.get("assigned_sales_name") or await _nama_sales(customer.get("assigned_sales_id") or "") or "-"


async def periksa_pelanggan_pesanan(customer: Dict[str, Any], actor: Dict[str, Any], entity_id: str, *,
                                    pengganti_retur: bool = False) -> None:
    """Pelanggan boleh dipesankan di PT `entity_id` oleh `actor`, kalau tidak → galat (tanpa tulisan apa pun).

    1. `assert_customer_usable` — 409 `PELANGGAN_DIGABUNG` / `PELANGGAN_NONAKTIF` (selalu, juga untuk lanjutan).
    2. Bukan lanjutan: PT pesanan ≠ PT pengelola → 409 `BUKAN_PT_PENGELOLA`. Pelanggan lama tanpa PT pengelola tidak
       diperiksa (data lama tidak boleh mengunci operasional).
    3. Bukan lanjutan: pelaku tidak berhak atas toko (`customer_service.can_access_customer`: sales = pemegang, anggota
       tim, atau pelanggan umum `shared_walk_in`) → 403 `TOKO_SALES_LAIN`.
    `pengganti_retur=True` = pesanan lanjutan (lihat kepala modul): langkah 2 dan 3 dilewati."""
    await assert_customer_usable(customer)
    if pengganti_retur:
        return
    nama = customer.get("name") or "-"
    pengelola = customer.get("entity_id") or ""
    if pengelola and entity_id and entity_id != "all" and entity_id != pengelola:
        from services.customer_ownership import _nama_pt
        raise _galat(409, "BUKAN_PT_PENGELOLA",
                     f"Toko {nama} dikelola {await _nama_pt(pengelola)}. Pesanan hanya bisa dibuat di PT pengelolanya.")
    from services.customer_service import UBAH, can_access_customer
    if not await can_access_customer(actor, customer, untuk=UBAH):   # pesanan baru = tulis (R-T10a)
        raise _galat(403, "TOKO_SALES_LAIN",
                     f"Toko {nama} dipegang {await _nama_pemegang(customer)}. "
                     "Pesanan hanya bisa dibuat oleh sales pemegangnya.")


async def pesanan_berjalan(so_id: str, customer_id: str, entity_id: str) -> bool:
    """Pengajuan yang menempel pada pesanan pelanggan itu yang SUDAH ADA di PT itu (pesanan hidup) = lanjutan."""
    from services.customer_service import DEAD_STATUSES
    so_id = (so_id or "").strip()
    if not so_id:
        return False
    return bool(await db.sales_orders.find_one(
        {"id": so_id, "customer_id": customer_id, "entity_id": entity_id, "status": {"$nin": sorted(DEAD_STATUSES)}},
        {"_id": 1}))
