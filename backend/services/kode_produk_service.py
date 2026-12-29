"""KODE (spec `docs/superpowers/specs/2026-12-22-kode-produk-baru-design.md` §5.1–§5.5, ruling R-11/R-14) — SATU pintu kode
produk biasa format baru.

    artikel          {PT}-{KAT}{YY}{NNNNNN}                     KF-WV26000001            (VP-1, 28 Des 2026)
    artikel (lama)   {PT}-{KAT}{YY}{NNNNNN}-{ASAL}-{SUP}        KF-WV26000001-L-ABC      (sebelum VP-1)
    varian (produk)  {PT}-{KAT}{YY}{NNNNNN}-{ASAL}-{SUP}-{WWW}-{GRADE}
                                                                KF-WV26000001-L-ABC-002-A, …-002-B, …-002-BS

* VP-1 (U01, D1; `docs/gelombang-besar/SPEK_VARIAN_PEMASOK.md` §1.1) — satu kain = satu artikel, pemasok berbeda = varian
  berbeda. Asal dan pemasok pindah ke variannya, jadi kode artikel menjadi pendek; kode VARIAN tidak berubah bentuk sama
  sekali (label, tag, dan dokumen lama tetap terbaca). Pola kode hanya ditulis di berkas ini (INV-VP-01).

* Kode singkat: PT `business_entities.kode_produk` (2 huruf), kategori `product_categories.kode2` (2 huruf, dicari per
  NAMA kategori — produk menautkan kategori lewat nama), pemasok `suppliers.kode_singkat` (3 huruf/angka). Ketiganya
  terkunci sesudah dipakai satu kode (`kunci_bila_dipakai`).
* P-10 — kode singkat pemasok unik PER IDENTITAS (`identitas_pemasok`): semua salinan pemasok grup satu PT mitra
  (`sup_grp_<tuan>_<mitra>`) memakai SATU kode bersama; keunikan atomik lewat klaim `klaim_kode_pemasok` (`_id` = kode).
* `YY` = tahun tanggal buku WIB (`services.book_date.tanggal_buku`) saat induk pertama disimpan. `NNNNNN` = urut per
  (PT, kategori, tahun) di `number_sequences` (`entity_id` = id PT, `doc_type` = `ARTIKEL:{KAT}{YY}`), `$inc` atomik.
  Benih sekali = urut terbesar kode format-baru yang sudah ada untuk (PT, KAT, YY) — bukan digit ekor SKU lain.
* P-14 (pemilik 24 Des 2026) — SETIAP kode varian BARU berakhiran grade, termasuk A (`-A`, `-A1`, `-B`, `-BS`). Kode
  varian LAMA tanpa akhiran (dibuat sebelum 24 Des: `kode_lama`, label fisik, dokumen historis) tetap sah dan DIBACA
  grade A (`urai_kode` → `grade` ""; pembaca memakai `grade or "A"`); `kode_setara` / `calon_kode_varian` menyamakan
  kedua bentuk. Penyusun (`kode_varian`) tidak pernah lagi menghasilkan bentuk tanpa akhiran.
* Penyamaran: segmen asal → `•`, pemasok → `•••`, grade → selalu `-••` pada kode varian (ada/tidaknya grade tidak bocor).
  Kode format lama tetap lewat `field_visibility._mask_sku`.

Produk khusus sistem (`MTO-`, `BSK-`) tidak lewat sini (R-6).
"""
from __future__ import annotations

import re
from typing import Any, Dict, Optional, Set

from fastapi import HTTPException
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from core_utils import now_iso
from db import db
from services.book_date import tanggal_buku
from services.catalog_rules import SUMBU_PEMASOK

_POLA_PENDEK = r"(?P<pt>[A-Z]{2})-(?P<kat>[A-Z]{2})(?P<yy>\d{2})(?P<urut>\d{6})"
#: Kode bersegmen asal & pemasok (artikel lama atau varian). Kelompok: pt, kat, yy, urut, asal, sup, warna, grade.
KODE_RE = re.compile(rf"^{_POLA_PENDEK}-(?P<asal>[LI])-"
                     r"(?P<sup>[A-Z0-9]{3})(?:-(?P<warna>\d{3})(?:-(?P<grade>[A-Z0-9]{1,3}))?)?$")
#: VP-1 — kode artikel pendek, tanpa asal dan pemasok.
KODE_PENDEK_RE = re.compile(rf"^{_POLA_PENDEK}$")
#: Potongan pola untuk kueri: segmen asal & pemasok sesudah kode artikel pendek.
_POLA_ASAL_SUP = "-[LI]-[A-Z0-9]{3}"
#: Kode format baru di dalam teks (nama, catatan, nomor) — untuk penyamaran respons.
KODE_TEKS_RE = re.compile(r"(?<![A-Za-z0-9])([A-Z]{2}-[A-Z]{2}\d{8})-([LI])-([A-Z0-9]{3})"
                          r"(?:-(\d{3})(?:-([A-Z0-9]{1,3}))?)?(?![A-Za-z0-9])")
KODE_PT_RE = re.compile(r"^[A-Z]{2}$")
KODE_KATEGORI_RE = re.compile(r"^[A-Z]{2}$")
KODE_PEMASOK_RE = re.compile(r"^[A-Z0-9]{3}$")
_GRADE_RE = re.compile(r"^[A-Z0-9]{1,3}$")
ASAL = {"lokal": "L", "impor": "I"}
DOC_TYPE_AWALAN = "ARTIKEL:"
URUT_MAKS = 999_999
WARNA_MAKS = 999
MIGRASI_ID = "kode_produk_master_2026_12_22"

#: R-6 — produk khusus sistem tetap berawalan sendiri (pesanan khusus, BS kiloan): tidak diganti ke format baru.
AWALAN_KHUSUS = ("MTO-", "BSK-")


def kode_khusus(sku: Any) -> bool:
    """SKU/kode artikel produk khusus sistem (`MTO-…`, `BSK-…`, R-6)?"""
    return str(sku or "").strip().upper().startswith(AWALAN_KHUSUS)


#: Isi awal (migrasi `MIGRASI_ID`): potongan nama PT → kode PT (P-1); kode/nama kategori → kode2 (§5.1).
PT_AWAL = (("Kanda", "KF"), ("Sukacita", "ST"), ("Cipta Sandang", "CT"))
KATEGORI_AWAL = {"WOVEN": "WV", "KNITTING": "KN", "PRINTING": "PR"}

#: jenis master → (koleksi, field kode, label manusia, pola, teks aturan format)
MASTER = {
    "pt": ("business_entities", "kode_produk", "Kode produk PT", KODE_PT_RE, "2 huruf A–Z, mis. KF"),
    "kategori": ("product_categories", "kode2", "Kode kategori", KODE_KATEGORI_RE, "2 huruf A–Z, mis. WV"),
    "pemasok": ("suppliers", "kode_singkat", "Kode singkat pemasok", KODE_PEMASOK_RE, "3 huruf/angka A–Z 0–9, mis. ABC"),
}


class KodeBelumLengkap(ValueError):
    """Kode singkat PT/kategori/pemasok belum diisi (atau masternya tidak ada). `bagian` = pt | kategori | pemasok."""

    def __init__(self, pesan: str, bagian: str = "") -> None:
        super().__init__(pesan)
        self.bagian = bagian


# ─── master kode singkat ──────────────────────────────────────────────────────────────────────────────────────────────

def normalisasi_kode(jenis: str, nilai: Any) -> str:
    """Kode singkat dari isian pengguna: dipangkas + huruf besar. Kosong boleh (belum diisi); format salah → HTTP 400."""
    _, _, label, pola, aturan = MASTER[jenis]
    kode = str(nilai or "").strip().upper()
    if kode and not pola.match(kode):
        raise HTTPException(status_code=400, detail=f"{label} “{kode}” tidak sah: harus {aturan}.")
    return kode


async def tolak_kode_ganda(jenis: str, kode: str, kecuali_id: str = "") -> None:
    """Kode singkat sudah dipakai master lain sejenis → HTTP 409. Pemasok: "lain" = identitas lain (P-10 — salinan pemasok
    grup beridentitas sama memakai satu kode bersama)."""
    if not kode:
        return
    if jenis == "pemasok":
        sup = await db.suppliers.find_one({"id": kecuali_id}, _PROJ_IDENTITAS) if kecuali_id else None
        await tolak_kode_pemasok_ganda(kode, identitas_pemasok(sup) if sup else kecuali_id)
        return
    coll, field, label, _, _ = MASTER[jenis]
    # PT: kode produk LAMA PT lain (`kode_produk_lama`, mis. CS Cipta Sandang sebelum 23 Des 2026) juga tidak boleh dipakai —
    # kode artikel lama berawalan itu masih bisa dicari (`products.kode_lama`) dan kolom PT impor BMM masih menerimanya.
    sama = {"$or": [{field: kode}, {"kode_produk_lama": kode}]} if jenis == "pt" else {field: kode}
    lain = await db[coll].find_one({**sama, "id": {"$ne": kecuali_id}}, {"_id": 0, "id": 1, "name": 1, "legal_name": 1})
    if lain:
        nama = lain.get("legal_name") or lain.get("name") or lain.get("id")
        raise HTTPException(status_code=409, detail=f"{label} “{kode}” sudah dipakai “{nama}”. Pilih kode lain.")


async def kode_pt(entity_id: str) -> str:
    pt = await db.business_entities.find_one({"id": entity_id}, {"_id": 0, "kode_produk": 1, "legal_name": 1,
                                                                 "short_name": 1})
    if not pt:
        raise KodeBelumLengkap(f"PT “{entity_id}” tidak ditemukan.", "pt")
    kode = str(pt.get("kode_produk") or "").strip()
    if not kode:
        nama = pt.get("legal_name") or pt.get("short_name") or entity_id
        raise KodeBelumLengkap(f"Kode produk PT {nama} belum diisi. Isi dulu di Pengaturan › Perusahaan (PT) › "
                               "Profil PT.", "pt")
    return kode


async def kode_kategori(nama: str) -> str:
    nama = " ".join(str(nama or "").split())
    if not nama:
        raise KodeBelumLengkap("Kategori produk belum dipilih.", "kategori")
    kat = await db.product_categories.find_one({"name": {"$regex": f"^{re.escape(nama)}$", "$options": "i"}},
                                               {"_id": 0, "name": 1, "kode2": 1})
    if not kat:
        raise KodeBelumLengkap(f"Kategori “{nama}” tidak ada di master kategori produk.", "kategori")
    kode = str(kat.get("kode2") or "").strip()
    if not kode:
        raise KodeBelumLengkap(f"Kode kategori {kat.get('name') or nama} belum diisi. Isi dulu di master Kategori "
                               "Produk.", "kategori")
    return kode


async def kode_pemasok(supplier_id: str) -> str:
    if not str(supplier_id or "").strip():
        raise KodeBelumLengkap("Pemasok artikel belum dipilih.", "pemasok")
    sup = await db.suppliers.find_one({"id": supplier_id}, {"_id": 0, "name": 1, "kode_singkat": 1})
    if not sup:
        raise KodeBelumLengkap(f"Pemasok “{supplier_id}” tidak ditemukan.", "pemasok")
    kode = str(sup.get("kode_singkat") or "").strip()
    if not kode:
        raise KodeBelumLengkap(f"Kode singkat pemasok {sup.get('name') or supplier_id} belum diisi. Isi dulu di "
                               "master Pemasok.", "pemasok")
    return kode


def kode_asal(asal: str) -> str:
    kode = ASAL.get(str(asal or "").strip().casefold())
    if not kode:
        raise ValueError("Asal wajib Lokal atau Impor")
    return kode


# ─── nomor urut artikel ───────────────────────────────────────────────────────────────────────────────────────────────

async def _urut_terbesar(pt: str, kat: str, yy: str) -> int:
    """Urut terbesar kode format-baru (PT, KAT, YY) yang sudah ada di induk & produk (digit warna tidak dipakai)."""
    awalan = {"$regex": f"^{pt}-{kat}{yy}\\d{{6}}(-|$)"}
    top = 0
    for coll, field in (("product_templates", "sku_prefix"), ("products", "sku")):
        async for d in db[coll].find({field: awalan}, {"_id": 0, field: 1}):
            m = urai_kode(str(d.get(field) or ""))
            if m and m["pt"] == pt and m["kat"] == kat and m["yy"] == yy:
                top = max(top, int(m["urut"]))
    return top


async def _bagian(entity_id: str, kategori: str, asal: str, supplier_id: str, tanggal: Any,
                  pendek: bool = False) -> Dict[str, str]:
    """Periksa semua isian SEBELUM nomor dikonsumsi (asal dulu: tanpa baca database). `pendek` (VP-1) = kode artikel tanpa
    asal dan pemasok, jadi keduanya tidak diminta."""
    if pendek:
        return {"pt": await kode_pt(entity_id), "kat": await kode_kategori(kategori), "asal": "", "sup": "",
                "yy": tanggal_buku(tanggal)[2:4]}
    a = kode_asal(asal)
    yy = tanggal_buku(tanggal)[2:4]
    return {"pt": await kode_pt(entity_id), "kat": await kode_kategori(kategori), "asal": a,
            "sup": await kode_pemasok(supplier_id), "yy": yy}


def _kunci_urut(entity_id: str, b: Dict[str, str]) -> Dict[str, str]:
    return {"entity_id": entity_id, "doc_type": f"{DOC_TYPE_AWALAN}{b['kat']}{b['yy']}"}


def _rakit(b: Dict[str, str], urut: int) -> str:
    if urut > URUT_MAKS:
        raise ValueError(f"Nomor urut artikel {b['pt']}-{b['kat']}{b['yy']} sudah habis ({URUT_MAKS}).")
    return _artikel_dari({**b, "urut": f"{urut:06d}"})


def rakit_artikel(b: Dict[str, str], urut: int) -> str:
    """Kode artikel dari bagian `{pt, kat, yy, asal, sup}` + nomor urut (tanpa membaca/menulis apa pun). `asal` & `sup`
    kosong = kode artikel pendek (VP-1)."""
    return _rakit(b, urut)


async def urut_terakhir(entity_id: str, b: Dict[str, str]) -> int:
    """Nomor urut artikel TERAKHIR (PT, KAT, YY) TANPA menulis apa pun: penghitung `number_sequences` bila sudah ada,
    selain itu benih yang akan dipakai `kode_artikel_baru` (urut terbesar kode format-baru yang ada)."""
    seq = await db.number_sequences.find_one(_kunci_urut(entity_id, b), {"_id": 0, "last_no": 1})
    return int(seq.get("last_no") or 0) if seq else await _urut_terbesar(b["pt"], b["kat"], b["yy"])


async def kode_artikel_baru(*, entity_id: str, kategori: str, asal: str = "", supplier_id: str = "", tanggal: Any = None,
                            pendek: bool = False) -> str:
    """Kode artikel berikutnya — MENGONSUMSI satu nomor (`find_one_and_update` `$inc`). Isian kurang → `KodeBelumLengkap`
    / `ValueError` tanpa mengonsumsi nomor. `pendek` = tanpa asal & pemasok (VP-1); deret nomornya sama."""
    b = await _bagian(entity_id, kategori, asal, supplier_id, tanggal, pendek)
    q = _kunci_urut(entity_id, b)
    if not await db.number_sequences.find_one(q, {"_id": 1}):
        top = await _urut_terbesar(b["pt"], b["kat"], b["yy"])
        try:
            await db.number_sequences.update_one(q, {"$setOnInsert": {
                "prefix": f"{b['pt']}-{b['kat']}{b['yy']}", "last_no": top, "created_at": now_iso()}}, upsert=True)
        except DuplicateKeyError:
            pass   # inisialisasi paralel: dokumen penghitung sudah dibuat pemanggil lain
    seq = await db.number_sequences.find_one_and_update(
        q, {"$inc": {"last_no": 1}, "$set": {"updated_at": now_iso()}}, return_document=ReturnDocument.AFTER)
    return _rakit(b, int(seq["last_no"]))


async def pratinjau_kode_artikel(*, entity_id: str, kategori: str, asal: str = "", supplier_id: str = "",
                                 tanggal: Any = None, pendek: bool = False) -> str:
    """Seperti `kode_artikel_baru` tanpa menulis apa pun (nomor bisa direbut penyimpan lain sebelum disimpan)."""
    b = await _bagian(entity_id, kategori, asal, supplier_id, tanggal, pendek)
    return _rakit(b, await urut_terakhir(entity_id, b) + 1)


# ─── kode varian ──────────────────────────────────────────────────────────────────────────────────────────────────────

#: Grade bila kode varian tidak membawa akhiran (kode lama sebelum P-14) atau grade kosong.
GRADE_BAWAAN = "A"


def kode_varian(kode_artikel: str, nomor_warna: int, grade: str = GRADE_BAWAAN, *, asal: str = "", sup: str = "") -> str:
    """Kode varian BARU — selalu berakhiran grade (P-14, 24 Des 2026): grade kosong / A → `-A`. Bentuknya sama untuk kode
    artikel panjang dan pendek; artikel pendek (VP-1) wajib menyebut `asal` (L/I) dan `sup` (kode singkat pemasok varian)."""
    d = urai_kode(str(kode_artikel or "").strip())
    if not d or d["warna"]:
        raise ValueError(f"“{kode_artikel}” bukan kode artikel format baru (mis. KF-WV26000001-L-ABC).")
    if d["asal"]:
        if (asal and asal != d["asal"]) or (sup and sup != d["sup"]):
            raise ValueError(f"Kode artikel {kode_artikel} memuat pemasoknya, jadi variannya tidak bisa memakai pemasok lain.")
    else:
        if asal not in ASAL.values() or not KODE_PEMASOK_RE.match(str(sup or "")):
            raise ValueError(f"Varian artikel {kode_artikel} memerlukan asal dan kode singkat pemasoknya.")
        d.update(asal=asal, sup=sup)
    if isinstance(nomor_warna, bool) or not isinstance(nomor_warna, int) or not 1 <= nomor_warna <= WARNA_MAKS:
        raise ValueError(f"Nomor warna harus 1–{WARNA_MAKS}.")
    g = str(grade or "").strip().upper() or GRADE_BAWAAN
    if not _GRADE_RE.match(g):
        raise ValueError(f"Grade “{grade}” tidak bisa dipakai di kode varian (1–3 huruf/angka, mis. B atau BS).")
    return f"{_artikel_dari(d)}-{nomor_warna:03d}-{g}"


def kode_varian_lama_a(kode: str) -> str:
    """Bentuk LAMA (sebelum P-14) kode varian grade A: `…-002-A` → `…-002` (tanpa akhiran). "" bila `kode` bukan kode
    varian format baru ber-grade A. Hanya untuk MENCARI data lama — kode baru tidak pernah disusun tanpa akhiran."""
    d = urai_kode(str(kode or "").strip().upper())
    if not d or not d["warna"] or (d["grade"] or GRADE_BAWAAN) != GRADE_BAWAAN:
        return ""
    return f"{_artikel_dari(d)}-{d['warna']}"


def kode_setara(kode: Any) -> str:
    """Bentuk baku kode untuk MEMBANDINGKAN (huruf besar, spasi tepi dibuang): kode varian format baru tanpa akhiran grade
    (kode lama sebelum P-14) → berakhiran `-A`; kode lain apa adanya. `kode_setara("…-002") == kode_setara("…-002-A")`."""
    t = str(kode or "").strip().upper()
    d = urai_kode(t)
    if d and d["warna"] and not d["grade"]:
        return f"{t}-{GRADE_BAWAAN}"
    return t


def calon_kode_varian(kode_artikel: str, nomor_warna: int, grade: str = GRADE_BAWAAN) -> list:
    """Semua kode yang MUNGKIN dipakai varian (artikel, nomor warna, grade) di database: kode baru (`kode_varian`), dan
    untuk grade A juga bentuk lama tanpa akhiran (varian yang dibuat sebelum P-14 dan belum dimigrasi)."""
    baru = kode_varian(kode_artikel, nomor_warna, grade)
    lama = kode_varian_lama_a(baru)
    return [baru, lama] if lama else [baru]


async def nomor_warna_berikut(template_id: str) -> int:
    """1 + nomor warna terbesar varian induk itu (varian tertaut `template_id`, atau ber-SKU awalan kode artikelnya).
    Hanya membaca — penyimpan varian dijaga indeks unik `products.sku`. Artikel pendek (VP-1): nomor semua pemasoknya
    dihitung bersama, karena satu nomor = satu warna di artikel itu."""
    tpl = await db.product_templates.find_one({"id": template_id}, {"_id": 0, "sku_prefix": 1}) or {}
    artikel = str(tpl.get("sku_prefix") or "").strip()
    d_art = urai_kode(artikel)
    artikel = artikel if d_art and not d_art["warna"] else ""
    pendek = bool(artikel and not d_art["asal"])
    q: Dict[str, Any] = {"template_id": template_id}
    if artikel:
        q = {"$or": [q, {"sku": {"$regex": f"^{re.escape(artikel)}{_POLA_ASAL_SUP if pendek else ''}-\\d{{3}}"}}]}
    top = 0
    async for p in db.products.find(q, {"_id": 0, "sku": 1}):
        d = urai_kode(str(p.get("sku") or ""))
        if d and d["warna"] and (not artikel or (artikel_pendek(p["sku"]) if pendek else _artikel_dari(d)) == artikel):
            top = max(top, int(d["warna"]))
    return top + 1


# ─── pengurai & penyamaran ────────────────────────────────────────────────────────────────────────────────────────────

def kode_baku(kode: Any) -> str:
    """Penulisan baku satu kode: tanpa spasi tepi, huruf besar. Kode tersimpan yang berbeda dari ini tidak rapi."""
    return str(kode or "").strip().upper()


def urai_kode(sku: str) -> Optional[Dict[str, str]]:
    """Kelompok regex kode format baru (segmen yang tidak ada = ""); None bila bukan format baru. Tiga bentuk dikenali:
    artikel pendek (`asal`/`sup`/`warna` ""), artikel lama (`warna` ""), dan varian. Kode varian tanpa akhiran grade (kode
    lama sebelum P-14) → `grade` "" — pembaca mengartikannya grade A (`grade or "A"`)."""
    t = str(sku or "").strip()
    m = KODE_RE.match(t) or KODE_PENDEK_RE.match(t)
    if not m:
        return None
    return {**dict.fromkeys(("asal", "sup", "warna", "grade"), ""), **{k: (v or "") for k, v in m.groupdict().items()}}


def _artikel_dari(d: Dict[str, str]) -> str:
    """Kode artikel dari segmennya: panjang bila asal & pemasok disebut, selain itu pendek."""
    dasar = f"{d['pt']}-{d['kat']}{d['yy']}{d['urut']}"
    return f"{dasar}-{d['asal']}-{d['sup']}" if d.get("asal") or d.get("sup") else dasar


def rakit_segmen(d: Dict[str, str]) -> str:
    """Kode artikel dari segmen `{pt, kat, yy, urut, asal, sup}` apa adanya (dipakai usulan yang segmennya belum lengkap)."""
    return _artikel_dari(d)


def artikel_pendek(kode: Any) -> str:
    """Kode artikel pendek dari kode artikel atau varian format baru; "" bila bukan format baru."""
    d = urai_kode(str(kode or ""))
    return _artikel_dari({**d, "asal": "", "sup": ""}) if d else ""


def awalan_pemasok(kode_artikel: Any, asal: str, sup: str) -> str:
    """Bagian kode varian sebelum nomor warna untuk pemasok `sup` (asal L/I) di artikel ini."""
    return _artikel_dari({**(urai_kode(str(kode_artikel or "")) or {}), "asal": asal, "sup": sup})


def awalan_varian(kode: Any) -> str:
    """Bagian kode varian sebelum nomor warna (`KF-WV26000001-L-ABC`): sama untuk semua warna dan grade SATU pemasok."""
    d = urai_kode(str(kode or ""))
    return _artikel_dari(d) if d and d["asal"] else ""


def _samarkan_bagian(dasar: str, asal: str, sup: str, warna: Optional[str], grade: Optional[str],
                     hidden: Set[str]) -> str:
    out = f"{dasar}-{'•' if 'origin' in hidden else asal}-{'•••' if 'supplier' in hidden else sup}"
    if warna:
        out += f"-{warna}"
        if "grade" in hidden:
            out += "-••"
        elif grade:
            out += f"-{grade}"
    return out


def samarkan_teks(teks: str, hidden: Set[str]) -> str:
    """Samarkan SEMUA kode format baru di dalam teks (dipakai `field_visibility._mask_sku`)."""
    if not hidden or "-" not in teks or not hidden & {"origin", "supplier", "grade"}:
        return teks
    return KODE_TEKS_RE.sub(lambda m: _samarkan_bagian(m[1], m[2], m[3], m[4], m[5], hidden), teks)


def samarkan_kode(sku: str, hidden: Set[str]) -> str:
    """Kode untuk peran/pelanggan tanpa visibilitas `origin`/`supplier`/`grade`; format lama lewat `_mask_sku` lama."""
    sku = str(sku or "")
    if not hidden:
        return sku
    m = KODE_RE.match(sku.strip())
    if m:
        return _samarkan_bagian(f"{m['pt']}-{m['kat']}{m['yy']}{m['urut']}", m["asal"], m["sup"], m["warna"],
                                m["grade"], hidden)
    from services.field_visibility import _mask_sku
    return _mask_sku(sku, hidden)


# ─── kode lama (spec §5.7): produk yang sudah diganti kodenya tetap bisa dicari dengan kode lamanya ──────────────────
#: Tanda di hasil cari/lookup bila produk ditemukan lewat `products.kode_lama` (bukan SKU/nama sekarang).
LEWAT_KODE_LAMA = "kode_lama"


def kueri_kode_lama(teks: str) -> Optional[Dict[str, Any]]:
    """Saringan Mongo `products.kode_lama` sama PERSIS dengan `teks` tanpa peka huruf besar: kode lama DISIMPAN huruf besar
    (alat ganti kode, Task 4) dan teks dibandingkan dalam huruf besar — aturan yang sama dengan `cocok_kode_lama`. None bila
    teks kosong."""
    t = str(teks or "").strip().upper()
    if not t:
        return None
    return {"kode_lama": t}


def cocok_kode_lama(produk: Optional[Dict[str, Any]], teks: str) -> bool:
    """Apakah salah satu `kode_lama` produk sama persis dengan `teks` (keduanya dibandingkan huruf besar, spasi tepi
    dibuang)? Aturan yang sama dengan `kueri_kode_lama`."""
    t = str(teks or "").strip().upper()
    return bool(t) and any(str(k or "").strip().upper() == t for k in (produk or {}).get("kode_lama") or [])


async def pemilik_kode_lama(skus: Any, kecuali_id: str = "") -> Optional[Dict[str, Any]]:
    """Produk LAIN (bukan `kecuali_id`) yang salah satu `kode_lama`-nya sama dengan salah satu `skus` → `{id, sku, name,
    kode}`; None bila tidak ada. Dipakai jalur SKU baru: kode lama produk yang sudah diganti kodenya tetap menunjuk produk
    itu (cari/lookup/impor), jadi tidak boleh lahir lagi sebagai SKU produk lain. Hanya membaca."""
    daftar = sorted({str(s or "").strip().upper() for s in ([skus] if isinstance(skus, str) else skus or [])} - {""})
    if not daftar:
        return None
    q: Dict[str, Any] = {"kode_lama": {"$in": daftar}}
    if kecuali_id:
        q["id"] = {"$ne": kecuali_id}
    p = await db.products.find_one(q, {"_id": 0, "id": 1, "sku": 1, "name": 1, "kode_lama": 1})
    if not p:
        return None
    kode = next((k for k in p.get("kode_lama") or [] if str(k).upper() in daftar), daftar[0])
    return {"id": p["id"], "sku": p.get("sku", ""), "name": p.get("name", ""), "kode": kode}


def peta_kode(dokumen: Any, field: str) -> Dict[str, Dict[str, Any]]:
    """SATU aturan impor berbasis kode teks: peta KODE (HURUF BESAR) → dokumen dari kode sekarang (`field`, mis. `sku` /
    `sku_prefix`) LALU `kode_lama[]` (kode sekarang menang bila bentrok). Murni — dokumen wajib memuat `field` &
    `kode_lama`."""
    docs = list(dokumen or [])
    out = {str(d.get(field) or "").strip().upper(): d for d in docs if str(d.get(field) or "").strip()}
    for d in docs:
        for k in d.get("kode_lama") or []:
            if str(k or "").strip():
                out.setdefault(str(k).strip().upper(), d)
    return out


async def cari_per_kode(koleksi: str, field: str, kode: Any, proj: Optional[Dict[str, Any]] = None
                        ) -> Dict[str, Dict[str, Any]]:
    """Dokumen `koleksi` yang `field`-nya (apa adanya / huruf besar) ATAU salah satu `kode_lama`-nya ada di `kode` →
    `peta_kode` (kunci HURUF BESAR). Satu kueri; hanya membaca. Dipakai impor harga, harga pelanggan, tarif komisi."""
    ks = {str(k or "").strip() for k in ([kode] if isinstance(kode, str) else kode or [])} - {""}
    if not ks:
        return {}
    up = sorted({k.upper() for k in ks})
    p = {"_id": 0, **(proj or {})}
    if len(p) > 1:
        p.update({field: 1, "kode_lama": 1})
    docs = await db[koleksi].find({"$or": [{field: {"$in": sorted(ks | set(up))}}, {"kode_lama": {"$in": up}}]},
                                  p).to_list(None)
    return peta_kode(docs, field)


def pesan_kode_lama(sku: str, pemilik: Dict[str, Any]) -> str:
    nama = f" ({pemilik['name']})" if pemilik.get("name") else ""
    return (f"SKU {str(sku).strip().upper()} adalah kode lama produk {pemilik.get('sku')}{nama} yang sudah diganti "
            "kodenya — kode lama tetap menunjuk produk itu. Pakai kode lain.")


# ─── cari bebas produk (`q`) tanpa membocorkan segmen kode yang dirahasiakan (R-11) ────────────────────────────────────
#: Tanda samar di tampilan kode (asal •, pemasok •••, grade -••) — teks cari yang disalin dari tampilan sales memuatnya.
_TANDA_SAMAR = re.compile("•+")


def sku_terlihat(sku: Any, hidden: Set[str]) -> str:
    """SKU seperti TERLIHAT peran dengan atribut tersembunyi `hidden` (format baru `samarkan_kode`; format lama
    `field_visibility._mask_sku` — asal/grade/lot)."""
    sku = str(sku or "")
    return samarkan_kode(sku, set(hidden)) if hidden else sku


def pola_cari_luas(teks: str) -> str:
    """Pola regex Mongo untuk saringan PERTAMA (lebar) cari SKU/nama. Hasilnya WAJIB disaring lagi `cocok_cari_produk`
    (kode tersamar per pelaku). Teks bertanda samar (kode disalin dari tampilan sales) → potongan terpanjang di luar tanda
    samar, supaya kode tersamar tetap bisa dicari."""
    from pagination import search_pattern
    t = str(teks or "").strip()
    if "•" not in t:
        return search_pattern(t)
    potong = max((x.strip(' -"') for x in _TANDA_SAMAR.split(t)), key=len, default="")
    return re.escape(potong)


def cabang_kode_artikel(teks: str) -> list:
    """Cabang `$or` kotak cari artikel menurut kodenya: kode sekarang (longgar), dan untuk artikel yang pemasoknya di varian
    (VP-1) juga awalan kode variannya per pemasok (`CT-WV26000004-L-GST`, jadi "GST" tetap menemukan artikel Gistex) atau kode
    sebelumnya, sama persis. Hasilnya disaring lagi `cocok_cari_produk` untuk pelaku yang sebagian kodenya disamarkan."""
    rx = {"$regex": pola_cari_luas(teks), "$options": "i"}
    return [{"sku_prefix": rx}, {"pemasok.awalan": rx}, {**(kueri_kode_lama(teks) or {"kode_lama": None}), "pemasok": {"$exists": True}}]


def _kode_rahasia(teks: str, hidden: Set[str]) -> bool:
    """Kode lengkap yang memuat asal/pemasok, diketik pelaku yang tidak boleh melihatnya: mencocokkannya membenarkan tebakannya."""
    d = urai_kode(str(teks or "").strip().upper())
    return bool(d and d["asal"] and sku_terlihat(teks.strip().upper(), hidden) != teks.strip().upper())


def cocok_cari_produk(produk: Optional[Dict[str, Any]], teks: str, hidden: Set[str]) -> Optional[str]:
    """SATU aturan cari bebas produk (daftar produk, cari roll, katalog C5): lewat apa `teks` menemukan produk SEPERTI
    TERLIHAT pelaku → `"kode_lama"` (sama persis, `cocok_kode_lama`), `"sku"` (memuat, tanpa peka huruf besar; tanda kutip =
    persis — `pagination.search_pattern`) pada SKU TERSAMAR sesuai `hidden`, `"name"`, atau None. Dengan begitu peran tanpa
    visibilitas asal/pemasok/grade tidak bisa menyaring lewat `-I-`, `-ABC-`, `-B` (R-11; pola penyaring bernama
    `field_visibility.QUERY_KEYS`). Kode lama hanya cocok persis (ruling: menebak kode lama utuh tidak bernilai)."""
    from pagination import search_pattern
    t = str(teks or "").strip()
    if not t or not produk:
        return None
    if cocok_kode_lama(produk, t) and not ("awalan" in produk and _kode_rahasia(t, hidden)):   # kode lama ARTIKEL memuat pemasoknya
        return LEWAT_KODE_LAMA
    rx = re.compile(search_pattern(t), re.IGNORECASE)
    if any(rx.search(sku_terlihat(k, hidden)) for k in (produk.get("sku"), *(produk.get("awalan") or []))):
        return "sku"
    if rx.search(nama_terlihat(produk, hidden)):
        return "name"
    return None


def nama_terlihat(produk: Dict[str, Any], hidden: Set[str]) -> str:
    """KODE perbaikan M-1 — nama produk seperti TERLIHAT pelaku untuk cari bebas: tanpa visibilitas grade, akhiran grade
    nama varian ("… HITAM BS", nama otomatis varian grade Task 7) dibuang — aturan yang SAMA dengan penyamaran nama di
    respons (`field_visibility._strip_name`), jadi `?q=BS` tidak bisa menyaring produk per grade. Grade dari `grade` /
    `variant_attrs.grade` / segmen kode."""
    nama = str(produk.get("name") or "")
    if "grade" not in (hidden or ()) or not nama:
        return nama
    from services import field_visibility as fv   # impor tunda: field_visibility memuat modul ini
    va = produk.get("variant_attrs") if isinstance(produk.get("variant_attrs"), dict) else {}
    grades = {str(g).strip() for g in (produk.get("grade"), va.get("grade"), fv._grade_of(produk)) if str(g or "").strip()}
    return fv._strip_name(nama, grades, set(hidden)) if grades else nama


def untuk_dicari(tpl: Dict[str, Any]) -> Dict[str, Any]:
    """Artikel dalam bentuk yang dibaca `cocok_cari_produk`."""
    return {"sku": tpl.get("sku_prefix"), "name": tpl.get("name"), "kode_lama": tpl.get("kode_lama"),
            "awalan": [e.get("awalan") for e in tpl.get("pemasok") or [] if e.get("awalan")]}


async def produk_lewat_kode(teks: str) -> Optional[Dict[str, Any]]:
    """Produk yang SKU-nya, atau salah satu kode lamanya, sama persis dengan `teks` → `{produk: {id, sku, name},
    ditemukan_lewat: "sku"|"kode_lama"}` (SKU menang). None bila tidak ada. Hanya membaca."""
    t = str(teks or "").strip()
    if not t:
        return None
    proj = {"_id": 0, "id": 1, "sku": 1, "name": 1}
    p = await db.products.find_one({"sku": {"$in": list(dict.fromkeys([t, t.upper()]))}}, proj)
    lewat = "sku"
    if not p:
        p, lewat = await db.products.find_one(kueri_kode_lama(t), proj), LEWAT_KODE_LAMA
    if not p:
        return None
    return {"produk": {k: p.get(k) for k in ("id", "sku", "name")}, "ditemukan_lewat": lewat}


# ─── P-10: identitas pemasok — satu kode singkat bersama untuk semua salinan pemasok grup ────────────────────────────
#: Klaim kode singkat pemasok `{_id: KODE, id, kode, identitas, created_at}`. `_id` = kode, jadi satu kode hanya bisa
#: dimiliki SATU identitas — ditegakkan atomik oleh keunikan `_id` (juga di database tiruan), tanpa jendela balapan.
#: Pengganti indeks unik per baris `suppliers.uq_kode_singkat`: salinan pemasok grup beridentitas sama kini BERKODE SAMA.
KOLEKSI_KLAIM = "klaim_kode_pemasok"
INDEKS_KODE_LAMA = "uq_kode_singkat"
INDEKS_KODE_CARI = "ix_kode_singkat"
MIGRASI_GRUP_ID = "kode_singkat_pemasok_grup_2026_12_22"
#: Klaim yang pemegangnya tidak lagi memakai kodenya dibersihkan migrasi start hanya bila lebih tua dari ini (klaim yang
#: baru dibuat bisa sedang menunggu tulisan barisnya di proses lain).
KLAIM_BASI_DETIK = 600
_PROJ_IDENTITAS = {"_id": 0, "id": 1, "name": 1, "kode_singkat": 1, "partner_kind": 1, "group_entity_id": 1,
                   "identitas_bersama": 1, "origin_type": 1,
                   "group_entity_short_name": 1, "entity_id": 1, "status": 1}


def identitas_pemasok(sup: Optional[Dict[str, Any]]) -> str:
    """P-10 — identitas pemasok (pemilik kode singkat; dasar pembanding pemasok R-9): `grp:<group_entity_id>` untuk baris
    pemasok grup (cermin badan usaha grup; satu PT mitra punya satu baris per PT tuan rumah, `sup_grp_<tuan>_<mitra>`),
    selain itu `identitas_bersama` (perusahaan yang sama di buku beberapa PT, VP-2: isinya id baris yang pertama dipakai),
    selain itu id barisnya."""
    s = sup or {}
    gid = str(s.get("group_entity_id") or "").strip()
    return f"grp:{gid}" if gid else str(s.get("identitas_bersama") or s.get("id") or "")


def identitas_dari_id(sid: str, sups: Dict[str, Dict[str, Any]]) -> str:
    """Identitas pemasok ber-id `sid` dari peta `sups` (id → baris); baris tidak ada → id itu sendiri."""
    s = sups.get(sid)
    return identitas_pemasok(s) if s else str(sid or "")


def _q_identitas(identitas: str) -> Dict[str, Any]:
    return {"group_entity_id": identitas[4:]} if identitas.startswith("grp:") else \
        {"$or": [{"id": identitas}, {"identitas_bersama": identitas}]}


async def salinan_identitas(identitas: str) -> list:
    """Semua baris pemasok beridentitas `identitas` (urut id). Hanya membaca."""
    if not identitas:
        return []
    rows = [s async for s in db.suppliers.find(_q_identitas(identitas), _PROJ_IDENTITAS)]
    return sorted(rows, key=lambda s: str(s.get("id") or ""))


def pilih_salinan(rows: Any, pt_id: str = "") -> Optional[Dict[str, Any]]:
    """Satu baris wakil SATU identitas, deterministik: salinan di buku PT `pt_id` bila ada, selain itu id terkecil."""
    rows = sorted(rows or [], key=lambda s: str(s.get("id") or ""))
    if not rows:
        return None
    return next((s for s in rows if pt_id and s.get("entity_id") == pt_id), rows[0])


def wakil_per_identitas(rows: Any, pt_id: str = "") -> list:
    """Baris pemasok → satu wakil per identitas (`pilih_salinan`), urut identitas. Pencari pemasok dari isian memakainya:
    kode singkat bersama / nama sama salinan pemasok grup = SATU pemasok, bukan "cocok ke beberapa pemasok"."""
    grup: Dict[str, list] = {}
    for s in rows or []:
        grup.setdefault(identitas_pemasok(s), []).append(s)
    return [pilih_salinan(grup[k], pt_id) for k in sorted(grup)]


async def pemasok_dari_isian(teks: Any, pt_id: str = "") -> Optional[Dict[str, Any]]:
    """Isian pemasok (id, kode SUP-…, atau kode singkat) → satu baris pemasok; None bila tidak ada. Id/kode SUP- persis
    menang; kode singkat bersama salinan pemasok grup → wakil identitasnya (`pilih_salinan` dengan PT `pt_id`)."""
    t = str(teks or "").strip()
    if not t:
        return None
    rows = [s async for s in db.suppliers.find({"$or": [{"id": t}, {"code": t}, {"kode_singkat": t.upper()}]},
                                              {**_PROJ_IDENTITAS, "code": 1})]
    for kunci in ("id", "code"):
        hit = sorted((s for s in rows if s.get(kunci) == t), key=lambda s: str(s.get("id") or ""))
        if hit:
            return hit[0]
    wakil = wakil_per_identitas(rows, pt_id)
    return wakil[0] if wakil else None


async def pemakai_kode_lain(kode: str, identitas: str) -> Optional[Dict[str, Any]]:
    """Baris pemasok beridentitas LAIN yang memakai kode singkat `kode` (None bila tidak ada). Hanya membaca."""
    async for s in db.suppliers.find({"kode_singkat": kode}, _PROJ_IDENTITAS).sort("id", 1):
        if identitas_pemasok(s) != identitas:
            return s
    return None


async def tolak_kode_pemasok_ganda(kode: str, identitas: str) -> None:
    """Kode singkat sudah dipakai pemasok beridentitas LAIN → HTTP 409. Salinan beridentitas sama boleh (dan memang)
    berkode sama."""
    if not kode:
        return
    lain = await pemakai_kode_lain(kode, identitas)
    if lain:
        raise HTTPException(status_code=409, detail=(f"{MASTER['pemasok'][2]} “{kode}” sudah dipakai "
                                                     f"“{lain.get('name') or lain.get('id')}”. Pilih kode lain."))


async def klaim_kode_pemasok(kode: str, identitas: str) -> bool:
    """Klaim ATOMIK kode singkat untuk satu identitas: sisip `_id` = kode → dari dua penyisip serentak hanya satu yang
    menang. True = klaim baru dibuat (pemanggil melepasnya bila tulisan sesudahnya gagal); False = sudah milik identitas
    ini (atau kode kosong). Milik identitas lain → HTTP 409."""
    if not kode or not identitas:
        return False
    for _ in range(2):   # klaim bisa dilepas pemiliknya di antara sisip yang gagal dan baca
        try:
            await db[KOLEKSI_KLAIM].insert_one({"_id": kode, "id": f"kkp_{kode}", "kode": kode, "identitas": identitas,
                                                "created_at": now_iso()})
            return True
        except DuplicateKeyError:
            pass
        ada = await db[KOLEKSI_KLAIM].find_one({"_id": kode}, {"_id": 0, "identitas": 1})
        if ada is None:
            continue
        if ada.get("identitas") == identitas:
            return False
        break
    raise HTTPException(status_code=409, detail=(f"{MASTER['pemasok'][2]} “{kode}” sudah dipakai pemasok lain. "
                                                 "Pilih kode lain."))


async def lepas_klaim_kode_pemasok(kode: str, identitas: str) -> None:
    """Lepas klaim `kode` milik `identitas` — hanya bila tidak ada lagi baris identitas itu yang memakai kode itu."""
    if not kode or not identitas:
        return
    if any(str(s.get("kode_singkat") or "") == kode for s in await salinan_identitas(identitas)):
        return
    await db[KOLEKSI_KLAIM].delete_one({"_id": kode, "identitas": identitas})


async def siapkan_kode_pemasok(sup: Dict[str, Any], kode: str) -> Dict[str, Any]:
    """POST/PATCH kode singkat pemasok `sup` (baris yang ada, atau `{id}` baris baru) — diperiksa & diklaim SEBELUM
    menulis, sesudah semua validasi lain: (1) kunci sesudah dipakai berlaku PER IDENTITAS (kode salinan mana pun yang
    sudah dipakai kode artikel → 409 `KODE_SUDAH_DIPAKAI`), (2) dipakai identitas lain → 409, (3) klaim atomik.
    → `{identitas, salinan: [id baris lain beridentitas sama], lama: [kode lama], klaim_baru}`. Pemanggil menulis barisnya
    lalu `rampungkan_kode_pemasok`, atau `batalkan_kode_pemasok` bila tulisannya gagal."""
    identitas = identitas_pemasok(sup)
    rows = await salinan_identitas(identitas)
    diperiksa: Set[str] = set()
    for r in rows:
        k = str(r.get("kode_singkat") or "")
        if k and k != kode and k not in diperiksa:
            diperiksa.add(k)
            await kunci_bila_dipakai("pemasok", r["id"])
    await tolak_kode_pemasok_ganda(kode, identitas)
    klaim_baru = await klaim_kode_pemasok(kode, identitas)
    return {"identitas": identitas, "salinan": [r["id"] for r in rows if r["id"] != sup.get("id")],
            "lama": sorted(diperiksa), "klaim_baru": klaim_baru}


async def rampungkan_kode_pemasok(prep: Dict[str, Any], kode: str) -> list:
    """Sesudah baris yang diedit tertulis: semua baris beridentitas sama ikut berkode `kode` (P-10), klaim kode lama
    dilepas. Satu `update_many` per identitas (bukan per daftar id): dua penyunting serentak pada salinan berbeda berakhir
    dengan SEMUA salinan berkode sama (penulis terakhir), tidak bercampur. → id salinan lain yang ikut diubah."""
    q = {**_q_identitas(prep["identitas"]), "kode_singkat": {"$ne": kode}}
    salinan = set(prep.get("salinan") or [])
    ikut = [s["id"] async for s in db.suppliers.find(q, {"_id": 0, "id": 1}) if s["id"] in salinan]
    if prep["identitas"].startswith("grp:") or salinan:
        await db.suppliers.update_many(q, {"$set": {"kode_singkat": kode, "updated_at": now_iso()}})
    for k in prep.get("lama") or []:
        await lepas_klaim_kode_pemasok(k, prep["identitas"])
    return sorted(ikut)


async def batalkan_kode_pemasok(prep: Optional[Dict[str, Any]], kode: str) -> None:
    """Tulisan baris gagal sesudah `siapkan_kode_pemasok` → klaim yang baru dibuat dilepas."""
    if prep and prep.get("klaim_baru"):
        await lepas_klaim_kode_pemasok(kode, prep["identitas"])


# ─── VP-2: satu perusahaan di buku beberapa PT ───────────────────────────────────────────────────────────────────────
_BENTUK_USAHA = {"PT", "CV", "UD", "PD", "TBK", "FIRMA", "MR", "MRS"}


def nama_usaha_baku(nama: Any) -> str:
    """Nama perusahaan untuk DIBANDINGKAN: huruf besar, tanpa tanda baca dan bentuk usaha ("PT. Gistex" = "GISTEX")."""
    return " ".join(k for k in re.sub(r"[^A-Z0-9 ]", " ", str(nama or "").upper()).split() if k not in _BENTUK_USAHA)


def npwp_baku(npwp: Any) -> str:
    angka = re.sub(r"\D", "", str(npwp or ""))
    return angka if angka.strip("0") else ""


async def pemasok_kembar(nama: Any, npwp: Any, entity_id: str, kecuali: str = "") -> list:
    """Pemasok bernama atau ber-NPWP sama di buku PT LAIN, satu baris per identitas: calon perusahaan yang sama. Hanya membaca;
    orang yang menentukan (nama sama belum tentu perusahaan sama)."""
    n, w = nama_usaha_baku(nama), npwp_baku(npwp)
    sendiri = identitas_pemasok(await db.suppliers.find_one({"id": kecuali}, _PROJ_IDENTITAS)) if kecuali else ""
    rows = [s async for s in db.suppliers.find({"group_entity_id": {"$in": [None, ""]}, "id": {"$ne": kecuali}, "status": {"$ne": "inactive"}},
                                               {**_PROJ_IDENTITAS, "npwp": 1})]
    cocok = [s for s in rows if str(s.get("entity_id") or "") != str(entity_id or "") and identitas_pemasok(s) != sendiri
             and ((n and nama_usaha_baku(s.get("name")) == n) or (w and npwp_baku(s.get("npwp")) == w))]
    return wakil_per_identitas(cocok)


def _tolak(kode: str, pesan: str) -> HTTPException:
    return HTTPException(status_code=409, detail={"code": kode, "message": pesan})


async def _boleh_satu_identitas(utama: Optional[Dict[str, Any]], pt_salinan: str) -> str:
    if not utama:
        raise HTTPException(status_code=404, detail={"code": "PEMASOK_TIDAK_ADA", "message": "Pemasok yang disamakan tidak ditemukan."})
    if utama.get("group_entity_id"):
        raise _tolak("PEMASOK_GRUP", f"{utama.get('name')} adalah PT grup sendiri, dan salinannya sudah memakai satu kode bersama.")
    if str(utama.get("entity_id") or "") == str(pt_salinan or ""):
        raise _tolak("PT_SAMA", f"{utama.get('name')} sudah ada di buku PT yang sama. Pakai baris itu, jangan membuat yang kedua.")
    return identitas_pemasok(utama)


async def salinan_baru(utama_id: str, entity_id: str) -> Dict[str, Any]:
    """Isian pemasok BARU di PT `entity_id` yang perusahaannya sama dengan `utama_id` di PT lain → `{identitas_bersama, kode_singkat}`."""
    utama = await db.suppliers.find_one({"id": utama_id}, _PROJ_IDENTITAS)
    ident = await _boleh_satu_identitas(utama, entity_id)
    return {"identitas_bersama": ident, "kode_singkat": str(utama.get("kode_singkat") or "")}


async def satukan_identitas(utama_id: str, salinan_id: str) -> Dict[str, Any]:
    """Dua baris pemasok di buku PT berbeda = satu perusahaan: baris `salinan_id` memakai identitas dan kode singkat `utama_id`, sehingga
    barangnya menjadi satu varian, bukan dua (spesifikasi §0 nomor 5). Kode salinan yang SUDAH dipakai kode barang tidak bisa
    diganti → 409; tukar urutannya bila yang utama belum dipakai. Aman diulang."""
    utama = await db.suppliers.find_one({"id": utama_id}, _PROJ_IDENTITAS)
    salinan = await db.suppliers.find_one({"id": salinan_id}, _PROJ_IDENTITAS)
    if not salinan or salinan.get("group_entity_id"):
        raise _tolak("PEMASOK_GRUP" if salinan else "PEMASOK_TIDAK_ADA", "Pemasok yang akan disamakan harus pemasok biasa yang ada di master.")
    ident = await _boleh_satu_identitas(utama, salinan.get("entity_id"))
    lama = identitas_pemasok(salinan)
    kode_u, kode_s = str(utama.get("kode_singkat") or ""), str(salinan.get("kode_singkat") or "")
    if lama == ident:
        return {"identitas": ident, "kode_singkat": kode_u, "berubah": []}
    dipakai = await contoh_pemakai("pemasok", salinan_id) or str((await db.product_templates.find_one(
        {"pemasok.identitas": lama}, {"_id": 0, "sku_prefix": 1}) or {}).get("sku_prefix") or "")
    if dipakai and kode_s != kode_u:
        raise _tolak("IDENTITAS_SUDAH_DIPAKAI", (
            f"Kode {kode_s} milik {salinan.get('name')} sudah dipakai kode barang {dipakai}, jadi tidak bisa diganti. Bila {utama.get('name')} belum punya kode "
            "barang, jadikan yang ini sebagai yang utama."))
    kode = kode_u or kode_s
    if kode and not kode_u:   # kodenya pindah pemilik lebih dulu, supaya tidak sempat direbut pemasok lain
        await db[KOLEKSI_KLAIM].update_one({"_id": kode, "identitas": lama}, {"$set": {"identitas": ident}})
        await klaim_kode_pemasok(kode, ident)
        await db.suppliers.update_many(_q_identitas(ident), {"$set": {"kode_singkat": kode, "updated_at": now_iso()}})
    anggota = [r["id"] for r in await salinan_identitas(lama)]
    await db.suppliers.update_many({"id": {"$in": anggota}}, {"$set": {"identitas_bersama": ident, "kode_singkat": kode, "updated_at": now_iso()}})
    if kode_s and kode_s != kode:
        await lepas_klaim_kode_pemasok(kode_s, lama)
    return {"identitas": ident, "kode_singkat": kode, "berubah": anggota}


async def lepaskan_identitas(salinan_id: str) -> Dict[str, Any]:
    """Kebalikan `satukan_identitas`: barisnya menjadi pemasok sendiri lagi, tanpa kode singkat (kodenya milik yang utama). Ditolak bila
    sudah ada barang yang memakai baris ini."""
    s = await db.suppliers.find_one({"id": salinan_id}, _PROJ_IDENTITAS)
    if not s or not s.get("identitas_bersama"):
        raise _tolak("BUKAN_SALINAN", "Pemasok ini tidak sedang disamakan dengan pemasok PT lain.")
    barang = await db.products.find_one({"supplier_id": salinan_id, "sku": {"$regex": f"^[A-Z]{{2}}-[A-Z]{{2}}\\d{{8}}{_POLA_ASAL_SUP}-"}}, {"_id": 0, "sku": 1})
    if barang:
        raise _tolak("IDENTITAS_SUDAH_DIPAKAI", f"Barang {barang['sku']} sudah tercatat dari pemasok ini, jadi tidak bisa dipisahkan lagi.")
    await db.suppliers.update_one({"id": salinan_id}, {"$set": {"kode_singkat": "", "updated_at": now_iso()}, "$unset": {"identitas_bersama": ""}})
    return {"id": salinan_id, "identitas": salinan_id}


async def kode_bersama_grup() -> Dict[str, str]:
    """`group_entity_id` → kode singkat bersama salinan pemasok grupnya (hanya bila salinan yang berkode memakai SATU
    kode). Dipakai `sync_group_entity_suppliers`: salinan baru (PT tuan rumah baru) mewarisi kode identitasnya."""
    kode: Dict[str, Set[str]] = {}
    async for s in db.suppliers.find({"group_entity_id": {"$nin": [None, ""]}, "kode_singkat": {"$nin": [None, ""]}},
                                     {"_id": 0, "group_entity_id": 1, "kode_singkat": 1}):
        kode.setdefault(str(s["group_entity_id"]), set()).add(str(s["kode_singkat"]))
    return {g: next(iter(k)) for g, k in kode.items() if len(k) == 1}


async def migrasi_kode_pemasok_grup() -> Dict[str, Any]:
    """P-10 — dijalankan SETIAP start sebelum `sync_group_entity_suppliers` (idempoten; menulis hanya bila perlu):
    1. indeks unik lama per baris `suppliers.uq_kode_singkat` dibuang (salinan grup kini berkode sama);
    2. identitas yang barisnya memakai SATU kode → salinan yang masih kosong ikut kode itu; identitas berkode beda-beda
       (data lama) → `ragu`, tidak disamakan otomatis;
    3. klaim basi (pemegangnya tidak lagi memakai kodenya, lebih tua dari `KLAIM_BASI_DETIK`) dibersihkan;
    4. klaim dibuat untuk setiap kode yang dipakai tepat satu identitas; satu kode dipakai beberapa identitas → `ragu`."""
    from datetime import datetime, timedelta, timezone
    hasil: Dict[str, Any] = {"indeks_dibuang": False, "diisi": [], "klaim_dibuat": [], "klaim_basi": [], "ragu": []}
    try:
        if INDEKS_KODE_LAMA in await db.suppliers.index_information():
            await db.suppliers.drop_index(INDEKS_KODE_LAMA)
            hasil["indeks_dibuang"] = True
    except Exception as exc:  # noqa: BLE001 — pembuangan indeks tidak boleh menggagalkan start
        hasil["ragu"].append({"indeks": INDEKS_KODE_LAMA, "sebab": str(exc)[:200]})
    # Indeks pencarian pengganti dibuat di sini juga (start pertama: `ensure_performance_indexes` berjalan lebih dulu
    # selagi indeks unik lama masih ada); idempoten — nama yang sudah ada dilewati.
    from indexes import KODE_INDEXES, _ensure_named_indexes
    await _ensure_named_indexes([x for x in KODE_INDEXES if x["name"] == INDEKS_KODE_CARI])
    per_ident: Dict[str, list] = {}
    async for s in db.suppliers.find({}, _PROJ_IDENTITAS):
        per_ident.setdefault(identitas_pemasok(s), []).append(s)
    pemakai: Dict[str, Set[str]] = {}
    for ident, anggota in sorted(per_ident.items()):
        kode = sorted({str(s.get("kode_singkat") or "").strip() for s in anggota} - {""})
        for k in kode:
            pemakai.setdefault(k, set()).add(ident)
        if len(kode) > 1:
            hasil["ragu"].append({"identitas": ident, "kode": kode,
                                  "sebab": "salinan berkode berbeda — tidak disamakan otomatis"})
            continue
        kosong = sorted(s["id"] for s in anggota if kode and not str(s.get("kode_singkat") or "").strip())
        if kosong:
            await db.suppliers.update_many({"id": {"$in": kosong}}, {"$set": {"kode_singkat": kode[0],
                                                                              "updated_at": now_iso()}})
            hasil["diisi"] += kosong
    batas = (datetime.now(timezone.utc) - timedelta(seconds=KLAIM_BASI_DETIK)).isoformat()
    async for c in db[KOLEKSI_KLAIM].find({}, {"_id": 1, "identitas": 1, "created_at": 1}):
        if c.get("identitas") in pemakai.get(c["_id"], set()) or str(c.get("created_at") or "") > batas:
            continue
        await db[KOLEKSI_KLAIM].delete_one({"_id": c["_id"], "identitas": c.get("identitas")})
        hasil["klaim_basi"].append(c["_id"])
    for k, idents in sorted(pemakai.items()):
        if len(idents) > 1:
            hasil["ragu"].append({"kode": k, "identitas": sorted(idents), "sebab": "satu kode dipakai beberapa identitas"})
            continue
        ident = next(iter(idents))
        ada = await db[KOLEKSI_KLAIM].find_one({"_id": k}, {"_id": 0, "identitas": 1})
        if ada:
            if ada.get("identitas") != ident:
                hasil["ragu"].append({"kode": k, "identitas": [ident, ada.get("identitas")],
                                      "sebab": "klaim milik identitas lain yang belum basi"})
            continue
        try:
            await db[KOLEKSI_KLAIM].insert_one({"_id": k, "id": f"kkp_{k}", "kode": k, "identitas": ident,
                                                "created_at": now_iso()})
            hasil["klaim_dibuat"].append(k)
        except DuplicateKeyError:
            pass
    return hasil


# ─── VP-1: pemasok satu barang ───────────────────────────────────────────────────────────────────────────────────────
_PROJ_BARANG = {"_id": 0, "id": 1, "sku": 1, "template_id": 1, "supplier": 1, "supplier_id": 1,
                f"variant_options.{SUMBU_PEMASOK}": 1}


def pemasok_barang(prod: Optional[Dict[str, Any]], tpl: Optional[Dict[str, Any]],
                   sups: Dict[str, Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Pemasok SATU barang → `{identitas, supplier_id, nama, di_varian}`; None = belum tertaut. Barang bersumbu pemasok
    (VP-1) dibaca dari barangnya sendiri; artikel lama yang kodenya memuat pemasok dibaca dari artikelnya. Satu-satunya
    tempat yang memilih di antara keduanya."""
    ident = str(((prod or {}).get("variant_options") or {}).get(SUMBU_PEMASOK) or "")
    sumber = (prod if ident else tpl) or {}
    sid = str(sumber.get("supplier_id") or "").strip()
    if not ident and not sid:
        return None
    return {"identitas": ident or identitas_dari_id(sid, sups), "supplier_id": sid, "di_varian": bool(ident),
            "nama": (sups.get(sid) or {}).get("name") or sumber.get("supplier") or sid}


# ─── R-9: pemasok dokumen pembelian ≠ pemasok artikel → peringatan (tidak memblokir) ─────────────────────────────────
KODE_PEMASOK_BEDA = "PEMASOK_BEDA"


async def peringatan_pemasok_beda(supplier_id: str, baris: Any, *, tampil_pemasok: bool = True) -> list:
    """Baris PO/GRN (dict ber-`product_id`) yang produknya ber-induk dengan pemasok LAIN dari pemasok dokumen
    → `[{kode: "PEMASOK_BEDA", produk, product_id, pemasok_artikel, pemasok_artikel_id, pesan}]` (satu per produk, urut
    baris). `produk` = SKU; `pemasok_artikel` = nama pemasok induk. Hanya membaca — pembelian dari pemasok lain tetap boleh
    (R-9: peringatan, bukan blokir). "Lain" = IDENTITAS pemasok berbeda (`identitas_pemasok`, P-10): salinan pemasok grup
    "Kanda Fabric" di buku ST dan di buku CS adalah pemasok yang sama.

    * Dokumen tanpa `supplier_id` (PO pemasok ketik bebas) → [] (tidak bisa dibandingkan; dulu setiap baris diberi peringatan).
    * Induk tanpa `supplier_id` (format lama) tidak diperiksa.
    * `tampil_pemasok=False` (pelaku tanpa visibilitas `supplier`) → peringatan tanpa `pemasok_artikel`/`pemasok_artikel_id`
      dan tanpa nama pemasok di `pesan`."""
    if not str(supplier_id or "").strip():
        return []
    pids = list(dict.fromkeys(str((b or {}).get("product_id") or "") for b in baris or [] if (b or {}).get("product_id")))
    if not pids:
        return []
    prods = {p["id"]: p async for p in db.products.find({"id": {"$in": pids}}, _PROJ_BARANG)}
    tids = sorted({p.get("template_id") for p in prods.values() if p.get("template_id")})
    tpls = {t["id"]: t async for t in db.product_templates.find(
        {"id": {"$in": tids}, "supplier_id": {"$nin": [None, ""]}}, {"_id": 0, "id": 1, "supplier_id": 1, "supplier": 1})}
    sids = sorted({t["supplier_id"] for t in tpls.values()} | {str(supplier_id)}
                  | {p["supplier_id"] for p in prods.values() if p.get("supplier_id")})
    sups = {s["id"]: s async for s in db.suppliers.find({"id": {"$in": sids}}, _PROJ_IDENTITAS)}
    # P-10 — yang dibandingkan IDENTITAS pemasok, bukan id baris: salinan pemasok grup di buku PT mana pun = pemasok sama.
    ident_dok = identitas_dari_id(str(supplier_id), sups)
    out = []
    for pid in pids:
        p = prods.get(pid) or {}
        milik = pemasok_barang(p, tpls.get(p.get("template_id")), sups)
        if not milik or milik["identitas"] == ident_dok:
            continue
        sku = p.get("sku") or pid
        saran = ("Pakai varian milik pemasok dokumen ini (tidak diblokir)." if milik["di_varian"] else
                 "Periksa lagi — barang dari pemasok lain biasanya artikel lain (tidak diblokir).")
        if not tampil_pemasok:
            out.append({"kode": KODE_PEMASOK_BEDA, "produk": sku, "product_id": pid,
                        "pesan": f"{sku}: artikel ini dari pemasok lain, bukan pemasok dokumen ini. {saran}"})
            continue
        pemasok = milik["nama"]
        out.append({"kode": KODE_PEMASOK_BEDA, "produk": sku, "product_id": pid,
                    "pemasok_artikel": pemasok, "pemasok_artikel_id": milik["supplier_id"],
                    "pesan": f"{sku}: artikel ini dari pemasok {pemasok}, bukan pemasok dokumen ini. {saran}"})
    return out


async def peringatan_untuk(user: Optional[Dict[str, Any]], supplier_id: str, baris: Any) -> list:
    """`peringatan_pemasok_beda` per pelaku: nama/id pemasok artikel hanya untuk pemegang visibilitas `supplier`."""
    from services.field_visibility import hidden_for_user
    tampil = "supplier" not in await hidden_for_user(user or {})
    return await peringatan_pemasok_beda(supplier_id, baris, tampil_pemasok=tampil)


# ─── P-11 (R-17, opsi B): mitra makloon → pemasok artikel lewat tautan `makloons.supplier_id` ───────────────────────
KODE_PEMASOK_MAKLOON_BEDA = "PEMASOK_MAKLOON_BEDA"
KODE_MITRA_BELUM_TERTAUT = "MITRA_MAKLOON_BELUM_TERTAUT"
_SARAN_MAKLOON = ("Barang hasil makloon memakai pemasok = mitra makloon langkah terakhir (P-11). Periksa lagi — tidak "
                  "diblokir.")


def pemasok_terbaca(sup: Optional[Dict[str, Any]], allowed: Any) -> bool:
    """Baris pemasok termasuk pilihan `GET /suppliers?per_identitas=true` akun ber-PT `allowed`: di buku PT yang ditugaskan
    (atau baris grup `entity_id="all"`), atau salinan pemasok grup PT akun itu sendiri (di buku PT mana pun)."""
    s, ids = sup or {}, set(allowed or [])
    return s.get("entity_id") == "all" or s.get("entity_id") in ids or str(s.get("group_entity_id") or "") in ids


async def pemasok_mitra_makloon(makloon_id: str) -> Dict[str, Any]:
    """Mitra makloon → pemasok tertautnya (`makloons.supplier_id`, baris `suppliers`) → `{makloon: {id, code, name,
    supplier_id}, supplier: baris | None, identitas}`. Identitas mitra untuk kode produk = `identitas_pemasok` baris
    tertaut; belum tertaut / tautan hilang → `identitas` "". Hanya membaca."""
    mk = await db.makloons.find_one({"id": makloon_id}, {"_id": 0, "id": 1, "code": 1, "name": 1, "supplier_id": 1}) or {}
    sid = str(mk.get("supplier_id") or "").strip()
    sup = await db.suppliers.find_one({"id": sid}, _PROJ_IDENTITAS) if sid else None
    return {"makloon": mk, "supplier": sup, "identitas": identitas_pemasok(sup) if sup else ""}


def langkah_terakhir(order: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Langkah ber-`seq` terbesar order makloon (langkah terakhir rantai); None bila tanpa langkah."""
    steps = list((order or {}).get("steps") or [])
    return max(steps, key=lambda s: int(s.get("seq") or 0)) if steps else None


async def peringatan_makloon(order: Dict[str, Any], *, tampil_pemasok: bool = True) -> list:
    """R-17 — order makloon: induk produk hasil LANGKAH TERAKHIR berkode baru dan identitas pemasoknya ≠ identitas pemasok
    tertaut mitra langkah terakhir → `[{kode: "PEMASOK_MAKLOON_BEDA", seq, makloon_id, mitra, produk, product_id, pesan,
    (+ pemasok_artikel, pemasok_artikel_id, pemasok_mitra, pemasok_mitra_id bila tampil_pemasok)}]`. Mitra belum tertaut ke
    pemasok → `MITRA_MAKLOON_BELUM_TERTAUT` (pemasok artikel tidak bisa dicocokkan). Keduanya peringatan, tidak memblokir
    (pola R-9). Induk format lama / tanpa pemasok, langkah tanpa mitra atau tanpa produk hasil → []. Hanya membaca."""
    last = langkah_terakhir(order)
    pid, mk_id = str((last or {}).get("output_product_id") or ""), str((last or {}).get("makloon_id") or "")
    if not pid or not mk_id:
        return []
    prod = await db.products.find_one({"id": pid}, _PROJ_BARANG) or {}
    tpl = await db.product_templates.find_one({"id": prod.get("template_id")}, {
        "_id": 0, "id": 1, "sku_prefix": 1, "supplier_id": 1, "supplier": 1}) if prod.get("template_id") else None
    d = urai_kode(str((tpl or {}).get("sku_prefix") or ""))
    sup_ids = [x for x in ((tpl or {}).get("supplier_id"), prod.get("supplier_id")) if str(x or "").strip()]
    sups = {s["id"]: s async for s in db.suppliers.find({"id": {"$in": sup_ids}}, _PROJ_IDENTITAS)} if sup_ids else {}
    milik = pemasok_barang(prod, tpl, sups)
    if not tpl or not d or d["warna"] or not milik:
        return []
    mitra = await pemasok_mitra_makloon(mk_id)
    nama_mitra = mitra["makloon"].get("name") or last.get("makloon_name") or mk_id
    sku, seq = prod.get("sku") or pid, int(last.get("seq") or 0)
    dasar = {"seq": seq, "makloon_id": mk_id, "mitra": nama_mitra, "produk": sku, "product_id": pid}
    if not mitra["supplier"]:
        return [{"kode": KODE_MITRA_BELUM_TERTAUT, **dasar,
                 "pesan": (f"Mitra makloon {nama_mitra} (langkah {seq}) belum tertaut ke pemasok, jadi pemasok artikel "
                           f"{sku} tidak bisa dicocokkan. Tautkan mitra ke pemasok di Master Mitra Makloon (tidak "
                           "diblokir).")}]
    if milik["identitas"] == mitra["identitas"]:
        return []
    if not tampil_pemasok:
        return [{"kode": KODE_PEMASOK_MAKLOON_BEDA, **dasar,
                 "pesan": f"{sku}: pemasok artikel ini bukan mitra makloon langkah terakhir ({nama_mitra}). {_SARAN_MAKLOON}"}]
    pa = milik["nama"]
    pm = mitra["supplier"].get("name") or mitra["supplier"]["id"]
    return [{"kode": KODE_PEMASOK_MAKLOON_BEDA, **dasar, "pemasok_artikel": pa, "pemasok_artikel_id": milik["supplier_id"],
             "pemasok_mitra": pm, "pemasok_mitra_id": mitra["supplier"]["id"],
             "pesan": (f"{sku}: pemasok artikel {pa}, sedangkan mitra makloon langkah terakhir {nama_mitra} tertaut ke "
                       f"pemasok {pm}. {_SARAN_MAKLOON}")}]


async def peringatan_makloon_untuk(user: Optional[Dict[str, Any]], order: Dict[str, Any]) -> list:
    """`peringatan_makloon` per pelaku: nama/id pemasok hanya untuk pemegang visibilitas `supplier`."""
    from services.field_visibility import hidden_for_user
    tampil = "supplier" not in await hidden_for_user(user or {})
    return await peringatan_makloon(order, tampil_pemasok=tampil)


# ─── kunci kode singkat sesudah dipakai ───────────────────────────────────────────────────────────────────────────────

async def _contoh_kode(rx: str) -> str:
    for coll, field in (("product_templates", "sku_prefix"), ("products", "sku")):
        d = await db[coll].find_one({field: {"$regex": rx}}, {"_id": 0, field: 1})
        if d:
            return str(d[field])
    return ""


async def contoh_pemakai(jenis: str, id_: str) -> str:
    """Contoh kode artikel yang memakai kode singkat master ini ("" = belum dipakai). Dipakai = ada kode format-baru
    berisi kode itu di induk/produk, atau (PT/kategori) penghitung nomor artikelnya sudah pernah mengeluarkan nomor."""
    coll, field, _, _, _ = MASTER[jenis]
    doc = await db[coll].find_one({"id": id_}, {"_id": 0, field: 1})
    kode = str((doc or {}).get(field) or "").strip()
    if not kode:
        return ""
    k = re.escape(kode)
    if jenis == "pt":
        rx = f"^{k}-[A-Z]{{2}}\\d{{8}}({_POLA_ASAL_SUP}(-|$)|$)"
        seq_q: Optional[Dict[str, Any]] = {"entity_id": id_, "doc_type": {"$regex": f"^{DOC_TYPE_AWALAN}"}}
    elif jenis == "kategori":
        rx = f"^[A-Z]{{2}}-{k}\\d{{8}}({_POLA_ASAL_SUP}(-|$)|$)"
        seq_q = {"doc_type": {"$regex": f"^{DOC_TYPE_AWALAN}{k}\\d{{2}}$"}}
    else:
        rx = f"^[A-Z]{{2}}-[A-Z]{{2}}\\d{{8}}-[LI]-{k}(-|$)"
        seq_q = None
    contoh = await _contoh_kode(rx)
    if not contoh and jenis == "pemasok":   # pemasok tercatat di artikel berkode pendek, variannya belum lahir: kodenya sudah dipesan di sana
        art = await db.product_templates.find_one({"pemasok.kode": kode}, {"_id": 0, "sku_prefix": 1, "pemasok": 1}) or {}
        contoh = next((str(e.get("awalan") or art.get("sku_prefix") or "") for e in art.get("pemasok") or [] if e.get("kode") == kode), "")
    if contoh:
        return contoh
    if seq_q is not None:
        seq = await db.number_sequences.find_one({**seq_q, "last_no": {"$gt": 0}}, {"_id": 0})
        if seq:
            return f"{seq.get('prefix') or seq.get('doc_type')}{int(seq.get('last_no') or 0):06d}…"
    return ""


async def info_kunci(jenis: str, id_: str) -> Dict[str, Any]:
    """Status kunci kode singkat untuk layar master (Task 3): `{terkunci, contoh, alasan}` — isian kode tampil non-aktif
    beserta alasannya SEBELUM pengguna mencoba mengubahnya. Aturan & kalimat sama dengan `kunci_bila_dipakai` (satu
    sumber `contoh_pemakai`). Hanya membaca."""
    contoh = await contoh_pemakai(jenis, id_)
    if not contoh:
        return {"terkunci": False, "contoh": "", "alasan": ""}
    coll, field, label, _, _ = MASTER[jenis]
    doc = await db[coll].find_one({"id": id_}, {"_id": 0, field: 1}) or {}
    return {"terkunci": True, "contoh": contoh,
            "alasan": (f"{label} “{doc.get(field, '')}” sudah dipakai kode artikel {contoh}, jadi tidak bisa diubah "
                       "lagi. Kode produk tidak berubah sesudah dibuat.")}


async def kunci_bila_dipakai(jenis: str, id_: str) -> None:
    """Dipanggil router master SEBELUM mengubah kode singkat: sudah dipakai kode artikel → HTTP 409 `KODE_SUDAH_DIPAKAI`
    (kode tidak berubah sesudah dibuat, jadi kode singkat pembentuknya ikut terkunci)."""
    info = await info_kunci(jenis, id_)
    if info["terkunci"]:
        raise HTTPException(status_code=409, detail={"code": "KODE_SUDAH_DIPAKAI", "message": info["alasan"]})


# ─── migrasi izin visibilitas pemasok (dipanggil bootstrap SEBELUM sync_permission_modules) ───────────────────────────
MIGRASI_IZIN_ID = "kode:visibilitas-pemasok"


MIGRASI_RAK_ID = "stok1:visibilitas-rak"


async def migrasi_izin_pemasok() -> Dict[str, Any]:
    return await _beri_visibilitas("supplier", MIGRASI_IZIN_ID, "role_supplier_visibility_migrated",
                                   "Kode produk baru (R-11) — hak melihat pemasok barang untuk semua peran kecuali sales")


async def migrasi_izin_rak() -> Dict[str, Any]:
    """STOK-1 (W10) — `field_visibility.rak`: siapa yang melihat rak dan gudang tempat rollnya. Yang tidak memegangnya melihat kotanya."""
    return await _beri_visibilitas("rak", MIGRASI_RAK_ID, "role_rack_visibility_migrated",
                                   "Satu layar Stok (W10): hak melihat rak dan gudang roll untuk semua peran kecuali sales")


async def _beri_visibilitas(aksi: str, tanda: str, kejadian: str, alasan: str) -> Dict[str, Any]:
    """Sekali jalan (`permission_settings.migrations_applied` ∋ `tanda`): kunci visibilitas baru
    `field_visibility.<aksi>` diberikan ke SETIAP peran TERSIMPAN (bawaan yang matriksnya diubah Admin maupun kustom,
    dengan atau tanpa `origin`) KECUALI sales dan peran kustom beracuan sales (`permissions_config.KODE_TANPA_PEMASOK`)
    — hari pertama tidak ada layar yang kehilangan isinya. Pasangan bawaan dicatat di `defaults_applied` supaya
    pencabutan Admin sesudahnya bertahan (`sync_permission_modules` tidak menambahkannya lagi). Pola
    `custom_role_service.migrate_g5c_kas_kecil_permission`."""
    from access_modules import levels_of
    from permissions_config import KODE_DEFAULT_PAIRS, KODE_TANPA_PEMASOK
    record = await db.permission_settings.find_one({"id": "default"}, {"_id": 0})
    if not record or record.get("migrations_applied") is None or \
            tanda in (record.get("migrations_applied") or []):
        return {"diberi": []}
    matrix: Dict[str, Any] = record.get("matrix") or {}
    customs = {c["id"]: c for c in await db.custom_roles.find({}, {"_id": 0}).to_list(1000)}
    granted = []
    for rid, perms in matrix.items():
        if not isinstance(perms, dict) or rid in KODE_TANPA_PEMASOK or \
                (customs.get(rid) or {}).get("base_role") in KODE_TANPA_PEMASOK:
            continue
        cur = list(perms.get("field_visibility") or [])
        if aksi not in cur and "*" not in cur:
            perms["field_visibility"] = cur + [aksi]
            granted.append(rid)
    patch: Dict[str, Any] = {}
    applied = record.get("defaults_applied")
    if applied is not None:   # None = instalasi sebelum L01: garis dasar dibuat dari bawaan oleh sync_permission_modules
        for rid in KODE_DEFAULT_PAIRS:
            cur = list(applied.setdefault(rid, {}).get("field_visibility") or [])
            applied[rid]["field_visibility"] = cur + [a for a in (aksi,) if a not in cur]
        patch["defaults_applied"] = applied
    if granted:
        patch.update({"matrix": matrix, "updated_at": now_iso()})
    update: Dict[str, Any] = {"$addToSet": {"migrations_applied": tanda}}
    if patch:
        update["$set"] = patch
    await db.permission_settings.update_one({"id": "default"}, update)
    for cid in granted:
        c = customs.get(cid)
        if not c:
            continue
        pending = {k: [a for a in v if not (k == "field_visibility" and a == aksi)]
                   for k, v in (c.get("pending_defaults") or {}).items()}
        await db.custom_roles.update_one({"id": cid}, {"$set": {
            "levels": {k: v["level"] for k, v in levels_of(matrix.get(cid) or {}).items()},
            "pending_defaults": {k: v for k, v in pending.items() if v}, "updated_at": now_iso()}})
    if granted:
        from dependencies import audit
        await audit("Sistem (migrasi izin)", kejadian, "permission_settings", "default", {"izin": f"field_visibility.{aksi}", "peran": granted}, reason=alasan)
    from services import field_visibility as _fv
    _fv.invalidate()
    return {"diberi": granted}


# ─── migrasi isi awal (dipanggil bootstrap) ───────────────────────────────────────────────────────────────────────────

async def isi_awal_master() -> Dict[str, Any]:
    """Isi kode PT dari nama (KF/ST/CT) dan kode kategori WOVEN/KNITTING/PRINTING bila masih kosong. Tidak menimpa isian
    yang ada; nama PT yang cocok ke lebih dari satu PT (atau satu PT cocok ke dua kode) dilewati sebagai `ragu`."""
    hasil: Dict[str, Any] = {"pt": {}, "kategori": {}, "ragu": []}
    pts = await db.business_entities.find({"is_test": {"$ne": True}}, {"_id": 0}).to_list(1000)

    def cocok(e: Dict[str, Any], potongan: str) -> bool:
        teks = f"{e.get('legal_name') or ''} {e.get('short_name') or ''}".casefold()
        return potongan.casefold() in teks

    for potongan, kode in PT_AWAL:
        calon = [e for e in pts if cocok(e, potongan)]
        if len(calon) != 1 or sum(cocok(calon[0], p) for p, _ in PT_AWAL) != 1:
            if calon:
                hasil["ragu"].append({"kode": kode, "pt": [e["id"] for e in calon]})
            continue
        e = calon[0]
        if str(e.get("kode_produk") or "").strip():
            continue
        if await db.business_entities.find_one({"kode_produk": kode}, {"_id": 1}):
            hasil["ragu"].append({"kode": kode, "pt": [e["id"]], "sebab": "kode sudah dipakai PT lain"})
            continue
        await db.business_entities.update_one({"id": e["id"]}, {"$set": {"kode_produk": kode, "updated_at": now_iso()}})
        hasil["pt"][e["id"]] = kode
    async for c in db.product_categories.find({}, {"_id": 0, "id": 1, "code": 1, "name": 1, "kode2": 1}):
        kode = KATEGORI_AWAL.get(str(c.get("code") or "").strip().upper()) or \
            KATEGORI_AWAL.get(str(c.get("name") or "").strip().upper())
        if not kode or str(c.get("kode2") or "").strip():
            continue
        if await db.product_categories.find_one({"kode2": kode}, {"_id": 1}):
            hasil["ragu"].append({"kode": kode, "kategori": c["id"], "sebab": "kode sudah dipakai kategori lain"})
            continue
        await db.product_categories.update_one({"id": c["id"]}, {"$set": {"kode2": kode, "updated_at": now_iso()}})
        hasil["kategori"][c["id"]] = kode
    return hasil
