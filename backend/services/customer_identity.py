"""PLG-T1 — aturan identitas & status pelanggan (modul murni, tanpa efek samping selain baca pelanggan tujuan gabung).

Dipakai form pelanggan, penjaga pesanan, dan gabung pelanggan. Pesan galat persis dari rancangan
(`.superpowers/sdd/.../global-constraints.md`); bentuk: `detail={"code", "message"}`.
"""
import re

from fastapi import HTTPException

from services.text_normalize import nama_usaha, phone_id

CUSTOMER_STATUSES = ("active", "inactive", "merged")
SEGMENTS = ("Retail", "Wholesale", "Distributor", "VIP", "Umum")
#: PLB-T9 — status verifikasi toko (`customers.verification.status`); tanpa field = `belum`.
VERIFIKASI_STATUS = ("belum", "menunggu", "terverifikasi", "ditolak")
OWNER_KINDS = ("buat", "pindah_sales", "pindah_pt", "lepas", "ambil", "impor", "lead", "isi_awal", "pertahankan")

# Kata yang dibuang saat membandingkan nama toko dengan nama PIC / membentuk `name_key`.
_KATA_BUANG = {"toko", "pt", "cv", "ud", "bapak", "ibu", "bu", "pak"}


def status_verifikasi(customer: dict) -> str:
    """PLB-T9 — status verifikasi toko: `belum` bila belum pernah mengirim bukti (atau nilainya tidak dikenal)."""
    status = ((customer or {}).get("verification") or {}).get("status") or "belum"
    return status if status in VERIFIKASI_STATUS else "belum"


def kunci_nama(nama: str) -> str:
    """Huruf kecil, tanpa tanda baca, spasi tunggal, tanpa kata sapaan/badan usaha."""
    s = re.sub(r"[^\w]+|_", " ", (nama or "").lower())
    return " ".join(w for w in s.split() if w not in _KATA_BUANG)


def _galat(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def periksa_nama_toko(name: str, pic_name: str) -> str:
    """Nama toko/brand sah → kembalikan `nama_usaha(name)`; kalau tidak, 400."""
    huruf_angka = re.sub(r"[\W_]+", "", name or "")
    kunci = kunci_nama(name)
    if len(huruf_angka) < 2 or not kunci:
        raise _galat(400, "NAMA_TOKO_KOSONG", "Isi nama toko / brand (minimal 2 huruf).")
    kunci_pic = kunci_nama(pic_name)
    if kunci_pic and kunci == kunci_pic:
        raise _galat(400, "NAMA_SAMA_PIC",
                     "Nama toko tidak boleh sama dengan nama PIC — isi nama toko/brand, misalnya Toko Michi, PIC Christine.")
    return nama_usaha(name)


def npwp_digits(npwp: str) -> str:
    return re.sub(r"\D", "", npwp or "")


def phone_baku(raw: str) -> str:
    """Bentuk WhatsApp `62…`; kosong tetap kosong; tidak valid → ValueError (dari `phone_id`)."""
    return phone_id(raw or "")


def email_baku(raw: str) -> str:
    return (raw or "").strip().lower()


async def assert_customer_usable(customer: dict) -> None:
    """`merged` dan `inactive` ditolak (409); `active` dan `blocked` (lama) lolos."""
    status = customer.get("status")
    if status == "merged":
        from db import db
        tujuan = None
        if customer.get("merged_into"):
            tujuan = await db.customers.find_one({"id": customer["merged_into"]}, {"_id": 0, "name": 1, "code": 1})
        tujuan = tujuan or {}
        nama = tujuan.get("name") or customer.get("merged_into") or "-"
        kode = tujuan.get("code") or "-"
        raise _galat(409, "PELANGGAN_DIGABUNG", f"Pelanggan ini sudah digabung ke {nama} ({kode}). Pakai pelanggan itu.")
    if status == "inactive":
        raise _galat(409, "PELANGGAN_NONAKTIF",
                     f"Pelanggan {customer.get('name') or '-'} nonaktif. Aktifkan dulu di CRM & Pelanggan.")


def alamat_utama(customer: dict) -> dict | None:
    alamat = customer.get("addresses") or []
    for a in alamat:
        if a.get("is_primary"):
            return a
    return alamat[0] if alamat else None


def kontak_penerima(customer: dict) -> dict:
    """PIC pelanggan (`pic_name`/`phone`), lalu kontak `is_primary`, lalu kontak pertama."""
    if customer.get("pic_name"):
        return {"name": customer["pic_name"], "phone": customer.get("phone") or ""}
    kontak = customer.get("contacts") or []
    pilihan = next((k for k in kontak if k.get("is_primary")), kontak[0] if kontak else None)
    if pilihan:
        return {"name": pilihan.get("name") or "", "phone": pilihan.get("phone") or ""}
    return {"name": "", "phone": customer.get("phone") or ""}


def alamat_pesanan(customer: dict, address_id: str = "") -> dict:
    """Alamat kirim pesanan: alamat yang dipilih (`address_id`) bila ada pada pelanggan, selain itu alamat utama.
    Pelanggan tanpa alamat → 409 `ALAMAT_KOSONG` (bukan KeyError/500)."""
    pilihan = next((a for a in customer.get("addresses") or [] if address_id and a.get("id") == address_id), None)
    alamat = pilihan or alamat_utama(customer)
    if not alamat:
        raise _galat(409, "ALAMAT_KOSONG", "Lengkapi alamat pelanggan dulu.")
    return alamat
