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


#: P1-E (N1) — batas longgar untuk nama BARU, supaya cetakan dan daftar tetap terbaca; nama lama yang lebih panjang tetap sah.
MAKS_NAMA_TOKO = 160


def periksa_nama_toko(name: str, pic_name: str, *, baru: bool = False) -> str:
    """Nama toko/brand sah → kembalikan `nama_usaha(name)`; kalau tidak, 400. `baru` = nama yang sedang disimpan."""
    if baru and len((name or "").strip()) > MAKS_NAMA_TOKO:
        raise _galat(400, "NAMA_TERLALU_PANJANG", f"Nama toko paling panjang {MAKS_NAMA_TOKO} huruf.")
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


# ── Alamat (G2-A) — SATU pemilih untuk semua pemakai; `addresses[0]` bukan alamat utama (dijaga
#    `scripts/guardrails/verify_pemilih_alamat.py`). Padanan di layar: `frontend/src/utils/alamatPelanggan.js`.
#    Kota pelanggan (`customers.city` + wilayah) = DOMISILI, bukan alamat kirim.
def alamat_aktif(customer: dict) -> list:
    """Alamat yang masih dipakai. Yang diarsipkan (`archived_at`) tetap tersimpan untuk pesanan lama."""
    return [a for a in customer.get("addresses") or [] if not a.get("archived_at")]


def alamat_utama(customer: dict) -> dict | None:
    """Alamat kirim utama: bertanda `is_primary`, selain itu yang pertama."""
    alamat = alamat_aktif(customer)
    return next((a for a in alamat if a.get("is_primary")), alamat[0] if alamat else None)


def alamat_kirim(customer: dict, address_id: str = "") -> dict | None:
    """Alamat kirim yang dipilih; tanpa pilihan (atau pilihannya sudah tidak dipakai) → alamat kirim utama."""
    return next((a for a in alamat_aktif(customer) if address_id and a.get("id") == address_id), None) \
        or alamat_utama(customer)


def alamat_tagih(customer: dict) -> dict | None:
    """Alamat untuk faktur: bertanda `is_billing`, selain itu sama dengan alamat kirim utama."""
    return next((a for a in alamat_aktif(customer) if a.get("is_billing")), None) or alamat_utama(customer)


def _terisi(nilai) -> bool:
    return len(str(nilai or "").strip().strip("-").strip()) >= 3


def kekurangan_alamat(alamat: dict | None, customer: dict | None = None) -> list:
    """Yang masih kurang supaya barang bisa dikirim, dalam kata sehari-hari; kosong = lengkap. Nama & telepon penerima
    boleh diambil dari PIC pelanggan. Kecamatan dan kode pos tidak wajib."""
    a, kontak = alamat or {}, kontak_penerima(customer or {})
    return [kata for kata, ada in (
        ("alamat jalan", _terisi(a.get("address"))), ("kota", bool(str(a.get("city") or "").strip())),
        ("nama penerima", bool(str(a.get("recipient_name") or kontak["name"]).strip())),
        ("telepon penerima", bool(str(a.get("phone") or kontak["phone"]).strip()))) if not ada]


def berpenerima(alamat: dict | None, customer: dict) -> dict:
    """Potret alamat untuk disimpan di pesanan: nama & telepon penerima yang kosong diisi PIC pelanggan saat itu."""
    if not alamat:
        return {}
    kontak = kontak_penerima(customer)
    return {**alamat, "recipient_name": alamat.get("recipient_name") or kontak["name"],
            "phone": alamat.get("phone") or kontak["phone"]}


def kontak_penerima(customer: dict) -> dict:
    """PIC pelanggan (`pic_name`/`phone`), lalu kontak `is_primary`, lalu kontak pertama."""
    if customer.get("pic_name"):
        return {"name": customer["pic_name"], "phone": customer.get("phone") or ""}
    kontak = customer.get("contacts") or []
    pilihan = next((k for k in kontak if k.get("is_primary")), kontak[0] if kontak else None)
    if pilihan:
        return {"name": pilihan.get("name") or "", "phone": pilihan.get("phone") or ""}
    return {"name": "", "phone": customer.get("phone") or ""}


def alamat_pesanan(customer: dict, address_id: str = "", *, metode: str = "kirim", lanjutan: bool = False) -> dict:
    """Potret alamat untuk pesanan baru: alamat yang dipilih (`address_id`), selain itu alamat kirim utama.

    `metode="ambil"` tidak butuh alamat → alamat yang ada, atau `{}`. `lanjutan` (pesanan khusus yang jadi pesanan,
    pengganti retur) tidak diputus di tengah jalan → yang kurang ditahan verifikasi Admin Sales. Selain itu: pelanggan
    tanpa alamat → 409 `ALAMAT_KOSONG`; alamat kurang → 409 `ALAMAT_BELUM_LENGKAP` (`kurang`, `address_id`); alamat yang
    sudah diarsipkan → 409 `ALAMAT_DIARSIPKAN` (bukan diam-diam dikirim ke alamat lain)."""
    longgar = lanjutan or metode == "ambil"
    pilihan = next((a for a in customer.get("addresses") or [] if address_id and a.get("id") == address_id), None)
    if pilihan and pilihan.get("archived_at") and not longgar:
        raise _galat(409, "ALAMAT_DIARSIPKAN", "Alamat yang dipilih sudah diarsipkan. Pilih alamat lain.")
    alamat = pilihan or alamat_utama(customer)
    if not longgar:
        if not alamat:
            raise _galat(409, "ALAMAT_KOSONG", "Lengkapi alamat pelanggan dulu.")
        kurang = kekurangan_alamat(alamat, customer)
        if kurang:
            raise galat_alamat_kurang(alamat, kurang)
    return berpenerima(alamat, customer)


def galat_alamat_kurang(alamat: dict, kurang: list, status: int = 409) -> HTTPException:
    nama = str(alamat.get("label") or "").strip() or "kirim"
    return HTTPException(status_code=status, detail={
        "code": "ALAMAT_BELUM_LENGKAP", "message": f"Alamat {nama} belum lengkap. Isi dulu: {', '.join(kurang)}.",
        "kurang": kurang, "address_id": alamat.get("id") or ""})
