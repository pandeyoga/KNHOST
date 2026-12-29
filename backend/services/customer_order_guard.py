"""PLG-T10 (KP-5) — penjaga pesanan: SATU pemeriksaan pelanggan untuk semua jalur buat pesanan dari pelanggan.

Keputusan pemilik KP-5: toko hanya belanja di PT pengelolanya (`customers.entity_id`); pindah PT = PT lama berhenti
melayaninya. Uang tetap per (pelanggan, PT dokumen) — penjaga ini hanya menjaga dokumen BARU, tidak menyentuh pesanan
yang sudah ada (konfirmasi, setujui, kirim pesanan lama toko yang sudah pindah tetap jalan).

Dipasang di (`grep "sales_orders.insert_one|special_orders.insert_one"` + pengajuan harga):
* `routers/sales_orders.create_order` — checkout/POS, pesanan sampel & katalog; juga dipanggil konversi pesanan khusus
  (`routers/special_orders.convert_special_order_to_so`) dan pengganti retur (`return_replacement_service.create`);
* `routers/special_orders.create_special_order` — pesanan khusus baru;
* `routers/price_approvals.create_price_approval` — pengajuan harga khusus/langganan;
* `routers/special_orders.redesign_special_order` — redesign = pesanan khusus BARU (`periksa_pesanan_turunan`, PT
  asal).

Pesanan LANJUTAN — dibuat sistem dari dokumen yang sudah berjalan: pengganti retur (Review Focus 2), SO hasil konversi
pesanan khusus yang sudah disetujui, pengajuan harga berlingkup pesanan atas pesanan yang sudah ada dan boleh dibuka
pelaku (`pengajuan_lanjutan`) — hanya diperiksa status pelanggannya; PT dan pemegang tidak (anti-sasaran: aturan baru
tidak menolak pesanan yang sedang berjalan). Redesign BUKAN lanjutan: ia pesanan khusus baru (penjaga penuh). Penanda
lanjutan di `create_order` = `pesanan_lanjutan(...)` (ContextVar yang dipasang pemanggil di server): bukan isian badan
permintaan dan bukan parameter rute, jadi API publik tidak berubah dan klien tidak bisa memintanya sendiri.
"""
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Dict, Iterator, Optional

from fastapi import HTTPException

from db import db
from services.customer_identity import assert_customer_usable

#: Asal pesanan lanjutan (nilai penanda `pesanan_lanjutan`).
PENGGANTI_RETUR = "pengganti_retur"
KONVERSI_PESANAN_KHUSUS = "konversi_pesanan_khusus"

_LANJUTAN: ContextVar[str] = ContextVar("kn_pesanan_lanjutan", default="")
_WARISAN: ContextVar[Optional[Dict[str, Any]]] = ContextVar("kn_warisan_pesanan", default=None)


@contextmanager
def pesanan_lanjutan(asal: str, warisan: Optional[Dict[str, Any]] = None) -> Iterator[None]:
    """Tandai pesanan yang dibuat DI DALAM blok ini sebagai lanjutan dokumen yang sudah berjalan (`asal`). `warisan`
    (G6-C) = yang diturunkan dokumen itu: `id` pesanan, `pajak` (field pajak pesanan asal), `isi` (field yang ikut tersimpan
    sejak pesanannya lahir), `niat` (rujukan di niat pembuatannya), `versi` (VP-3: nomor dan persetujuan versi warna pesanan asal)."""
    token, token_w = _LANJUTAN.set(asal), _WARISAN.set(warisan)
    try:
        yield
    finally:
        _LANJUTAN.reset(token)
        _WARISAN.reset(token_w)


def warisan_pesanan() -> Dict[str, Any]:
    """Warisan dari `pesanan_lanjutan(…)`; {} di luar blok itu. Sama dengan penandanya: hanya server yang memasangnya."""
    return _WARISAN.get() or {}


def lanjutan_berjalan() -> bool:
    """Benar di dalam `pesanan_lanjutan(...)` — dipakai `create_order` untuk meneruskan `pengganti_retur`."""
    return bool(_LANJUTAN.get())


def pengganti_retur_berjalan() -> bool:
    """GRG-BSK-FIX (review akhir, M5) — benar hanya di dalam `pesanan_lanjutan(PENGGANTI_RETUR)` (pesanan pengganti
    retur yang dibuat server). Dipakai `create_order`: `required_grade` baris hanya sah dari jalur ini."""
    return _LANJUTAN.get() == PENGGANTI_RETUR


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
    2a. PLB-T2: bukan lanjutan dan bukan `shared_walk_in`: nama toko tidak sah → 409 `NAMA_TOKO_BELUM_SAH`.
    4. PLB-T9: bukan lanjutan (walk-in dilewati): `pelanggan.verifikasi_sebelum_order` menyala pada saat toko didaftarkan
       DAN hari ini, dan toko belum `terverifikasi` → 409 `TOKO_BELUM_TERVERIFIKASI` (sesudah cek pemegang).
    `pengganti_retur=True` = pesanan lanjutan (lihat kepala modul): langkah 2 dan 3 dilewati."""
    await assert_customer_usable(customer)
    if pengganti_retur:
        return
    nama = customer.get("name") or "-"
    if not customer.get("shared_walk_in"):   # PLB-T2 — nama toko sah (kosong/pendek/sama dengan PIC ditolak)
        from services.customer_identity import periksa_nama_toko
        try:
            periksa_nama_toko(customer.get("name") or "", customer.get("pic_name") or "")
        except HTTPException:
            raise _galat(409, "NAMA_TOKO_BELUM_SAH",
                         f"Nama toko {nama} belum lengkap (kosong, terlalu pendek, atau sama dengan PIC). "
                         "Lengkapi nama toko di CRM & Pelanggan dulu.")
    pengelola = customer.get("entity_id") or ""
    if pengelola and entity_id and entity_id != "all" and entity_id != pengelola:
        from services.customer_ownership import _nama_pt
        raise _galat(409, "BUKAN_PT_PENGELOLA",
                     f"Toko {nama} dikelola {await _nama_pt(pengelola)}. Pesanan hanya bisa dibuat di PT pengelolanya.")
    from services.customer_service import UBAH, can_access_customer
    if not await can_access_customer(actor, customer, untuk=UBAH):   # pesanan baru = tulis (R-T10a)
        if not (customer.get("assigned_sales_id") or "").strip():   # R-T14a: toko lepas ≠ "dipegang -"
            raise _galat(403, "TOKO_LEPAS", "Toko ini belum dipegang sales. Minta Admin Sales/manajer menetapkan pemegang dulu.")
        raise _galat(403, "TOKO_SALES_LAIN",
                     f"Toko {nama} dipegang {await _nama_pemegang(customer)}. "
                     "Pesanan hanya bisa dibuat oleh sales pemegangnya.")
    from services import customer_verification as verifikasi   # PLB-T9 — verifikasi toko (opsional, bertanggal)
    from services.customer_identity import status_verifikasi
    if await verifikasi.wajib_terverifikasi(customer) and status_verifikasi(customer) != "terverifikasi":
        raise _galat(409, "TOKO_BELUM_TERVERIFIKASI",
                     f"Toko {nama} belum terverifikasi. Kirim foto depan toko dan lokasinya, "
                     "lalu tunggu persetujuan Admin Sales.")


async def pengajuan_lanjutan(so_id: str, lingkup_pesanan: bool, customer_id: str, entity_id: str,
                             actor: Dict[str, Any]) -> bool:
    """Pengajuan harga = lanjutan pesanan yang sudah ada HANYA bila lingkup akhirnya `order` (`lingkup_pesanan`),
    `so_id` menunjuk pesanan HIDUP pelanggan itu di PT itu, DAN pelaku boleh membuka pesanan itu
    (`sales_ownership.assert_may_open` — pagar yang sama dengan rincian pesanan). Selain itu → penjaga penuh
    (tinjauan Task 10, I2: dulu lingkup langganan + `so_id` pesanan sales lain lolos)."""
    from services import sales_ownership
    from services.customer_service import DEAD_STATUSES
    so_id = (so_id or "").strip()
    if not (lingkup_pesanan and so_id):
        return False
    order = await db.sales_orders.find_one(
        {"id": so_id, "customer_id": customer_id, "entity_id": entity_id, "status": {"$nin": sorted(DEAD_STATUSES)}},
        {"_id": 0, "id": 1, "number": 1, "created_by": 1, "sales_id": 1, "sales_name": 1, "sales_team": 1})
    if not order:
        return False
    try:
        sales_ownership.assert_may_open(order, actor)
    except HTTPException:
        return False
    return True


async def periksa_pesanan_turunan(dokumen: Dict[str, Any], actor: Dict[str, Any]) -> None:
    """Pesanan BARU yang diturunkan dari dokumen yang ada (redesign pesanan khusus — tinjauan Task 10, I3): penjaga
    penuh dengan PT = PT dokumen asal. Pelanggan yang tidak ada lagi (data lama) tidak diperiksa."""
    customer = await db.customers.find_one({"id": dokumen.get("customer_id") or ""}, {"_id": 0})
    if customer:
        await periksa_pelanggan_pesanan(customer, actor, dokumen.get("entity_id") or "")
