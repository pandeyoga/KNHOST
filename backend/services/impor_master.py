"""G2-D — kaidah bersama semua impor (CSV/Excel) ke data yang SUDAH ADA.

1. Kolom yang tidak ada di berkas atau kosong = TIDAK DIUBAH. Nilai bawaan hanya untuk data baru.
2. Angka 0 yang benar-benar diketik tetap ditulis (juga dari Excel).
3. Baris yang isinya sama dengan yang tersimpan tidak ditulis ulang: ekspor lalu impor balik tanpa ubahan = tidak ada yang
   berubah. Tanda petik pengaman yang ditambahkan ekspor di depan `= + - @` dilepas lagi saat dibaca.
4. Pratinjau memakai pemeriksaan yang sama dengan impor nyata dan menyebut per baris nilai lama → baru (`Catatan`).
5. Isian yang tidak tampil untuk pengimpor: kosong atau "••••" = tidak diubah, diketik = barisnya ditolak
   (`isian_tersembunyi.mata`).

Hasil impor: `updated` = baris yang cocok dengan data yang ada, terdiri dari `berubah` + `tidak_berubah`.
"""
from __future__ import annotations

import csv
import io
import math
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from core_utils import now_iso, teks_angka
from services.csv_money import RupiahMeragukan, parse_money, sniff_delimiter

try:
    import openpyxl
except ImportError:  # pragma: no cover
    openpyxl = None

#: Awalan yang dibaca Excel sebagai rumus; ekspor memberi tanda petik di depannya.
AWALAN_RUMUS = ("=", "+", "-", "@", "\t", "\r")
#: Rincian per baris yang dikirim ke layar (jumlahnya sendiri selalu dihitung penuh).
MAKS_RINCIAN = 2000


def sel(v: Any) -> str:
    """Isi satu sel → teks. Angka dari Excel tetap angka: 0 jadi "0", 126,125 tidak terbaca sebagai ribuan."""
    if v is None:
        return ""
    if isinstance(v, float):
        return teks_angka(v)
    s = str(v).strip()
    return s[1:].strip() if s[:1] == "'" and s[1:2] in AWALAN_RUMUS else s


def baca_berkas(isi: bytes, nama: str) -> Tuple[List[str], List[Dict[str, str]]]:
    """CSV (pemisah koma atau titik koma) atau Excel → (judul kolom huruf kecil, baris berisi teks; sel hilang = "")."""
    if (nama or "").lower().endswith(".xlsx") and openpyxl:
        try:
            buku = openpyxl.load_workbook(io.BytesIO(isi), read_only=True, data_only=True)
        except Exception as exc:  # noqa: BLE001 — berkas bukan Excel
            raise HTTPException(status_code=400, detail="File XLSX tidak valid atau rusak.") from exc
        mentah = list(buku.active.iter_rows(values_only=True))
    else:
        try:
            teks = isi.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise HTTPException(status_code=400, detail="File bukan UTF-8. Simpan ulang sebagai CSV berenkoding UTF-8.") from exc
        pertama = teks.split("\n", 1)[0]
        pisah = sniff_delimiter(pertama) if ";" in pertama else ","
        mentah = [b for b in csv.reader(io.StringIO(teks), delimiter=pisah) if b]
    if not mentah:
        return [], []
    judul = [sel(h).lower() for h in mentah[0]]
    return judul, [{j: sel(b[i]) if i < len(b) else "" for i, j in enumerate(judul) if j}
                   for b in mentah[1:] if any(c is not None for c in b)]


def isian(baris: Dict[str, Any], *kolom: str) -> str:
    """Kolom pertama yang berisi. "" = tidak ada, kosong, atau tersamar ("••••") → tidak diubah."""
    for k in kolom:
        v = sel(baris.get(k))
        if v and "•" not in v:
            return v
    return ""


def uang(teks: str, nama: str = "Harga") -> float:
    """Rupiah dari sel (`csv_money`), 0 atau lebih; selain itu `ValueError` berkalimat."""
    try:
        v = parse_money(teks)
    except RupiahMeragukan as exc:
        raise RupiahMeragukan(f"{nama} “{teks}” {exc}.") from exc
    except ValueError:
        v = math.nan
    if not math.isfinite(v) or v < 0:
        raise ValueError(f"{nama} harus angka 0 atau lebih (tertulis “{teks}”).")
    return round(v, 4)


def sama(lama: Any, baru: Any) -> bool:
    """Isian berkas sama dengan yang tersimpan (angka dibanding sebagai angka, kosong = 0/teks kosong)."""
    if isinstance(baru, (int, float)) and not isinstance(baru, bool):
        try:
            return lama not in (None, "") and abs(float(lama) - float(baru)) < 1e-9
        except (TypeError, ValueError):
            return False
    return str(lama if lama is not None else "").strip() == str(baru if baru is not None else "").strip()


class Catatan:
    """Penghitung + rincian lama → baru satu kali impor; `ke(hasil)` menambahkannya ke jawaban."""

    def __init__(self, label: Dict[str, str], harga: str = "price"):
        self.label, self.harga = label, harga
        self.berubah = self.tidak_berubah = self.harga_berubah = 0
        self.perubahan: List[Dict[str, Any]] = []
        self.diabaikan: List[Dict[str, Any]] = []

    def ubah(self, baris: int, kode: str, nama: str, lama: Dict[str, Any], baru: Dict[str, Any]) -> None:
        """`baru` = isian yang berubah saja (urut `label`)."""
        self.berubah += 1
        self.harga_berubah += self.harga in baru
        if len(self.perubahan) < MAKS_RINCIAN:
            urut = [k for k in self.label if k in baru] + [k for k in baru if k not in self.label]
            self.perubahan.append({"baris": baris, "kode": kode, "nama": nama, "ubah": [
                {"kolom": k, "label": self.label.get(k, k), "lama": lama.get(k), "baru": baru[k]} for k in urut]})

    def tetap(self) -> None:
        self.tidak_berubah += 1

    def abaikan(self, baris: int, kode: str, kolom: str, alasan: str) -> None:
        """Kolom berisi yang sengaja tidak ditulis, supaya pengimpor tidak mengira sudah berubah."""
        if len(self.diabaikan) < MAKS_RINCIAN:
            self.diabaikan.append({"baris": baris, "kode": kode, "kolom": kolom, "alasan": alasan})

    def ke(self, hasil: Dict[str, Any]) -> Dict[str, Any]:
        hasil.update(berubah=self.berubah, tidak_berubah=self.tidak_berubah, harga_berubah=self.harga_berubah,
                     perubahan=self.perubahan, diabaikan=self.diabaikan)
        return hasil


# ─── Harga khusus (PT dan pelanggan) ─────────────────────────────────────────────────────────────────────────────────
LABEL_HARGA = {"sell_price": "Harga jual", "valid_from": "Berlaku dari", "valid_until": "Berlaku sampai", "note": "Catatan"}


def ubahan_harga(kini: Optional[Dict[str, Any]], baris: Dict[str, Any]) -> Dict[str, Any]:
    """Isian berkas yang berbeda dari harga khusus yang sedang berlaku; `{}` = sama, jangan buat catatan harga baru. Tanggal
    dibandingkan sesudah dibaca (`17/12/2026` = `2026-12-17`); yang tidak terbaca = `ValueError`."""
    from services.pricelist_service import _norm_dt
    if not kini:
        return {"sell_price": float(baris.get("sell_price") or 0)}
    out: Dict[str, Any] = {}
    if not sama(kini.get("sell_price"), round(float(baris.get("sell_price") or 0), 2)):
        out["sell_price"] = float(baris.get("sell_price") or 0)
    for k in ("valid_from", "valid_until"):
        v = _norm_dt(baris.get(k), end_of_day=k == "valid_until")[:10]
        if v and v != str(kini.get(k) or "")[:10]:
            out[k] = v
    if (v := str(baris.get("note") or "").strip()) and v != str(kini.get("note") or "").strip():
        out["note"] = v
    return out


def warisan_harga(kini: Optional[Dict[str, Any]], baris: Dict[str, Any]) -> Dict[str, Any]:
    """Kolom kosong atau sama di berkas = tidak diubah: batas akhir, jam mulai, dan tampil/tidaknya harga lama ikut ke catatan
    harga barunya. Berkas hanya memuat tanggal; tanpa jam mulai yang sama, harga lama yang dibuat siang hari tetap menang."""
    from services.pricelist_service import _norm_dt, sudah_berakhir
    if not kini:
        return {}
    out: Dict[str, Any] = {"is_listed": kini.get("is_listed", True)}
    mulai = _norm_dt(baris.get("valid_from"))
    if mulai and mulai[:10] == str(kini.get("valid_from") or "")[:10]:
        out["valid_from"] = mulai = kini["valid_from"]
    if not str(baris.get("valid_until") or "").strip():
        try:
            akhir = _norm_dt(kini.get("valid_until"), end_of_day=True)
        except ValueError:      # catatan lama yang tanggalnya tidak terbaca: memang tidak pernah berakhir (dilaporkan INV-HRG)
            akhir = ""
        if akhir and not sudah_berakhir(akhir, mulai or now_iso()):
            out["valid_until"] = akhir
    return out


# ─── Produk ──────────────────────────────────────────────────────────────────────────────────────────────────────────
LABEL_PRODUK = {"name": "Nama", "category": "Kategori", "variant": "Varian", "color": "Warna", "motif": "Motif", "grade": "Grade", "supplier": "Pemasok",
                "base_unit": "Satuan", "price": "Harga jual", "image": "Foto", "stage": "Tahap", "fabric_type": "Jenis kain", "yarn_count": "Nomor benang",
                "yarn_count_system": "Sistem nomor benang", "gramasi": "Gramasi", "lebar": "Lebar"}
_TEKS = ("name", "category", "variant", "color", "motif", "grade", "supplier", "base_unit", "stage", "fabric_type", "yarn_count", "yarn_count_system")
LEWAT_IMPOR = "tidak bisa diganti lewat impor"


def _isi_produk(baris: Dict[str, str], lama: Dict[str, Any], gambar_aman) -> Dict[str, Any]:
    """Kolom berkas yang berisi dan BERBEDA dari produknya. `ValueError` = isiannya tidak sah."""
    from core_utils import parse_decimal
    from services.uom_service import lebar_isian
    isi: Dict[str, Any] = {}
    for k in _TEKS:
        v = isian(baris, k)
        if v and not sama(lama.get(k), v):
            isi[k] = v
    for k, kolom, baca in (("price", ("price",), uang), ("gramasi", ("gramasi", "gsm"), parse_decimal),
                           ("lebar", ("lebar", "width"), lambda t: lebar_isian(t, lama.get("lebar")))):
        t = isian(baris, *kolom)
        if not t:
            continue
        try:
            v = baca(t)
        except ValueError as exc:
            raise ValueError("gramasi harus angka (mis. 180,5)" if k == "gramasi" else str(exc)) from exc
        if v is not None and not sama(lama.get(k), v):
            isi[k] = v
    foto = isian(baris, "image")
    if foto and not sama(lama.get("image"), foto):
        if gambar_aman(foto) is None:
            raise ValueError("URL gambar tidak valid (hanya http/https diizinkan)")
        isi["image"] = foto
    return isi


async def rencana_produk(baris: Dict[str, str], no: int, lama: Dict[str, Any], actor: Dict[str, Any], mata, catat: Catatan,
                         gambar_aman) -> Tuple[Optional[Dict[str, Any]], Dict[str, Any]]:
    """(dokumen yang akan disimpan, isian yang berubah) untuk SKU yang sudah ada; `(None, {})` = tidak ada yang berubah.
    Pemeriksaannya sama untuk pratinjau dan impor nyata; pelanggaran = `ValueError` atau `HTTPException`."""
    import domain_registry as dr
    from services import line_scope
    from services.kode_produk_service import urai_kode
    from services.product_variant_service import periksa_ubahan
    kode = lama.get("sku") or ""
    status = isian(baris, "status").lower()
    if status and status != str(lama.get("status") or "active"):
        catat.abaikan(no, kode, "Status", LEWAT_IMPOR)
    isi = await mata.isian(_isi_produk(baris, lama, gambar_aman), lama)
    isi = {k: v for k, v in isi.items() if not sama(lama.get(k), v)}
    if "price" in isi:   # A13 — impor barang hanya mengisi harga barang baru
        isi.pop("price")
        catat.abaikan(no, kode, "Harga jual", "diganti lewat Harga per PT, satu PT atau semua PT")
    if "supplier" in isi and urai_kode(kode):
        isi.pop("supplier")
        catat.abaikan(no, kode, "Pemasok", "mengikuti pemasok induknya")
    if "image" in isi and lama.get("media"):
        isi.pop("image")
        catat.abaikan(no, kode, "Foto", "diatur dari galeri foto produk")
    if not isi:
        catat.tetap()
        return None, {}
    if lama.get("spec_id"):
        raise ValueError("SKU R&D harus diubah melalui alur spesifikasi.")
    line_scope.assert_can_touch(actor, lama)
    baru = {**lama, **isi}
    dr.stamp_domain_defaults(baru, source="import_csv", existing=lama)   # kelengkapannya dinilai dari hasil gabungan
    for k in {*baru, *lama} - {*isi, "needs_review", "needs_review_reasons", "domain_gaps"}:
        if k in lama:
            baru[k] = lama[k]
        else:
            baru.pop(k)
    jadi = await periksa_ubahan(baru, lama)
    beda = {k: jadi.get(k) for k in isi if not sama(lama.get(k), jadi.get(k))}
    for k in isi:
        if k not in beda:
            catat.abaikan(no, kode, LABEL_PRODUK[k], "mengikuti pilihan varian di induknya")
    if not beda:
        catat.tetap()
        return None, {}
    return baru, beda
