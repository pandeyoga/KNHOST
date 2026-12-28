"""F1b — Product Templates & Variants (pendekatan ADDITIVE/non-destruktif).

Katalog `products` TETAP unit jual ber-SKU (POS/stok/SO/harga tidak berubah).
`product_templates` = lapisan induk (definisi + atribut bersama + axis varian).
`products.template_id` menautkan varian ke template. SHARED lintas-entitas (D1).

Axis varian fleksibel:
  axis = {"key": "color", "label": "Warna",
          "options": [{"code": "MRH", "label": "Merah", "value": ""}, ...]}
Generate = cartesian product semua axis → buat produk ber-SKU
  SKU  = f"{sku_prefix}-{kode1}-{kode2}..." (uppercase, lewati SKU yang sudah ada)   ← induk FORMAT LAMA
  Nama = f"{template.name} {label1} {label2}..."

KODE (spec `docs/superpowers/specs/2026-12-22-kode-produk-baru-design.md` §5.2–§5.4, R-12/R-14) — SATU pintu kode produk
biasa: induk BARU selalu berkode `{PT}-{KAT}{YY}{NNNNNN}-{ASAL}-{SUP}` (`kode_produk_service.kode_artikel_baru`) dan
variannya `{artikel}-{WWW}[-{GRADE}]` (`kode_varian`). Isian wajib induk baru: `pt_pendaftar`, `category`, `asal` (disimpan
di field `origin` — visibilitas asal yang sudah ada menyembunyikannya dari sales), `supplier_id`; sumbu hanya `color` &
`grade`. Nomor warna urut per artikel, SAMA untuk semua grade satu warna, tidak pernah dipakai ulang (penghitung
`nomor_warna_terakhir` di induk). VP-1 (28 Des 2026, U01) — artikel yang pemasoknya di varian (`varian_pemasok_service`)
berkode pendek `{PT}-{KAT}{YY}{NNNNNN}`, tanpa isian asal dan pemasok; kode variannya tetap lengkap. Induk format lama (`KNWVN0012`, `TMP-…`) tetap seperti sekarang sampai diganti kodenya
(alat ganti kode, Task 4).
"""
import logging
import itertools
import json
import re
from typing import Any, Dict, List, Optional

import domain_registry as dr
from fastapi import HTTPException
from pymongo import ReturnDocument
from pymongo.errors import BulkWriteError, DuplicateKeyError
from db import db
from core_utils import new_id, now_iso, safe_doc
from services import base_fabric, simpan_usang
from services import kode_produk_service as kps
from services import varian_pemasok_service as vps
from services.catalog_rules import batas_pilihan, pemasok_di_varian
from services.uom_service import lebar_isian, lebar_meter
logger = logging.getLogger(__name__)


PREFIX = "ptpl"
DEFAULT_IMAGE = ""


def _slug(text: str, n: int = 8) -> str:
    s = re.sub(r"[^A-Za-z0-9]", "", str(text or "")).upper()
    return s[:n]


def _prefix_from_name(name: str) -> str:
    words = [w for w in re.split(r"\s+", str(name or "").strip()) if w]
    initials = "".join(w[0] for w in words)[:6].upper()
    return initials or _slug(name, 6) or "PRD"


# ─── KODE — kode artikel & varian format baru ────────────────────────────────

def _galat(status: int, code: str, message: str, **extra: Any) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message, **extra})


def induk_kode_baru(tpl: Optional[Dict[str, Any]]) -> bool:
    """Induk ber-`sku_prefix` kode artikel format baru (panjang atau pendek, tanpa segmen warna)?"""
    d = kps.urai_kode(str((tpl or {}).get("sku_prefix") or ""))
    return bool(d and not d["warna"])


def tolak_sumbu_lain(axes: List[Dict[str, Any]]) -> None:
    """R-14 — sumbu induk berkode baru hanya warna & grade (`catalog_rules.SUMBU_KODE_BARU`) → selain itu 400."""
    from services.catalog_rules import sumbu_di_luar_kode_baru
    lain = sumbu_di_luar_kode_baru(axes)
    if lain:
        raise _galat(400, "SUMBU_TIDAK_DIDUKUNG",
                     f"Induk berkode baru hanya boleh memakai jenis atribut Warna dan Grade (R-14); "
                     f"{', '.join(lain)} tidak didukung. Lebar, pelanggan, lot, dan asal dicatat di induk/roll, "
                     "bukan sebagai varian.")


def galat_kode_kurang(exc: kps.KodeBelumLengkap) -> HTTPException:
    return _galat(400, "KODE_BELUM_LENGKAP", str(exc), kurang=[{"bagian": exc.bagian, "pesan": str(exc)}])


async def periksa_kode_artikel(*, pt: str, kategori: str, asal: str, supplier_id: str,
                               pemasok_varian: bool = False) -> List[Dict[str, str]]:
    """Semua kekurangan isian pembentuk kode artikel sekaligus (urut segmen kode). [] = lengkap. Hanya membaca.
    `pemasok_varian` (VP-1) = asal dan pemasok milik varian, jadi hanya diperiksa bila salah satunya diisi."""
    kurang: List[Dict[str, str]] = []
    if not str(pt or "").strip():
        kurang.append({"bagian": "pt", "pesan": "PT pendaftar artikel belum dipilih."})
    else:
        try:
            await kps.kode_pt(pt)
        except kps.KodeBelumLengkap as exc:
            kurang.append({"bagian": "pt", "pesan": str(exc)})
    try:
        await kps.kode_kategori(kategori)
    except kps.KodeBelumLengkap as exc:
        kurang.append({"bagian": "kategori", "pesan": str(exc)})
    if pemasok_varian and not str(supplier_id or "").strip():
        return kurang
    try:   # VP-1 — asal yang dikosongkan mengikuti asal pemasoknya di master (`varian_pemasok_service.pilih`)
        kps.kode_asal(asal) if asal or not pemasok_varian else None
    except ValueError as exc:
        kurang.append({"bagian": "asal", "pesan": f"{exc}."})
    try:
        await kps.kode_pemasok(supplier_id)
    except kps.KodeBelumLengkap as exc:
        kurang.append({"bagian": "pemasok", "pesan": str(exc)})
    return kurang


async def pratinjau_kode(*, pt: str, kategori: str, asal: str, supplier_id: str) -> Dict[str, Any]:
    """`GET /api/product-templates/kode-pratinjau` — kode yang AKAN dibuat (tanpa mengonsumsi nomor)."""
    pendek = await vps.dibuka(pt)   # VP-1 — PT yang artikelnya boleh dari beberapa pemasok: kode pendek, tanpa asal & pemasok
    tanda = {"pemasok_varian": True} if pendek else {}
    kurang = await periksa_kode_artikel(pt=pt, kategori=kategori, asal=asal, supplier_id=supplier_id, pemasok_varian=pendek)
    if kurang:
        return {"kode": "", "lengkap": False, "kurang": kurang, **tanda}
    kode = await kps.pratinjau_kode_artikel(entity_id=pt, kategori=kategori, asal=asal, supplier_id=supplier_id, pendek=pendek)
    return {"kode": kode, "lengkap": True, "kurang": [], **tanda}


async def _pemasok(supplier_id: str) -> Dict[str, Any]:
    return await db.suppliers.find_one({"id": supplier_id}, {"_id": 0, "id": 1, "name": 1}) or {}


async def _isian_induk_baru(data: Dict[str, Any]) -> Dict[str, Any]:
    """Isian wajib induk baru → field induk (`pt_pendaftar`, `category` = nama master, `supplier_id`, `supplier`,
    `origin`). Kurang → 400 `KODE_BELUM_LENGKAP` (pesan per bagian + `kurang[]`) SEBELUM nomor dikonsumsi."""
    pt = str(data.get("pt_pendaftar") or "").strip()
    sid = str(data.get("supplier_id") or "").strip()
    asal = str(data.get("asal") or "").strip().casefold()
    kategori = " ".join(str(data.get("category") or "").split())
    pendek = await vps.dibuka(pt)
    kurang = await periksa_kode_artikel(pt=pt, kategori=kategori, asal=asal, supplier_id=sid, pemasok_varian=pendek)
    if kurang:
        raise _galat(400, "KODE_BELUM_LENGKAP", "Kode artikel belum bisa dibuat: " + " ".join(k["pesan"] for k in kurang),
                     kurang=kurang)
    # Produk menautkan kategori lewat NAMA (ganti nama di master ikut menurun lewat nama persis) → simpan nama master.
    kat = await db.product_categories.find_one({"name": {"$regex": f"^{re.escape(kategori)}$", "$options": "i"}},
                                               {"_id": 0, "name": 1}) or {}
    if pendek:   # VP-1 — pemasok & asal bukan isian artikel; yang disebut pembuatnya (impor) menjadi pemasok pertama
        return {"pt_pendaftar": pt, "category": kat.get("name") or kategori, "pemasok": (
            [await vps.pilih({"id": "", "pemasok": []}, supplier_id=sid, asal=asal)] if sid else [])}
    return {"pt_pendaftar": pt, "category": kat.get("name") or kategori, "supplier_id": sid,
            "supplier": (await _pemasok(sid)).get("name") or sid, "origin": asal}


async def _warna_terpakai(template_id: str) -> Dict[str, int]:
    """Kode opsi warna (`variant_options.color`, "" = induk tanpa sumbu warna) → nomor warna varian yang sudah ada."""
    out: Dict[str, int] = {}
    async for p in db.products.find({"template_id": template_id, "nomor_warna": {"$gt": 0}},
                                    {"_id": 0, "variant_options": 1, "nomor_warna": 1}):
        out.setdefault(str((p.get("variant_options") or {}).get("color") or ""), int(p["nomor_warna"]))
    return out


async def _pesan_nomor_warna(template_id: str, n: int) -> int:
    """Pesan `n` nomor warna baru di induk (atomik `$inc`, benih `$max` dari varian yang ada) → nomor pertama.
    Nomor yang sudah keluar tidak dipakai ulang walau variannya terhapus."""
    benih = await kps.nomor_warna_berikut(template_id) - 1
    await db.product_templates.update_one({"id": template_id}, {"$max": {"nomor_warna_terakhir": benih}})
    doc = await db.product_templates.find_one_and_update(
        {"id": template_id}, {"$inc": {"nomor_warna_terakhir": n}}, projection={"_id": 0, "nomor_warna_terakhir": 1},
        return_document=ReturnDocument.AFTER)
    akhir = int(doc["nomor_warna_terakhir"])
    if akhir > kps.WARNA_MAKS:
        raise _galat(400, "NOMOR_WARNA_HABIS", f"Nomor warna artikel sudah habis ({kps.WARNA_MAKS}). Buat induk baru.")
    return akhir - n + 1


async def tetapkan_kode_varian(tpl: Dict[str, Any], products: List[Dict[str, Any]]) -> None:
    """Varian BARU induk berkode baru: `nomor_warna` (satu nomor per warna, dipakai semua grade warna itu; warna baru →
    nomor baru dari penghitung induk) + `sku = kode_varian(...)`. Dipanggil DI DALAM `family_lock` induk, sesudah semua
    validasi (nomor tidak terbakar oleh penolakan). Grade dibaca dari `product["grade"]` yang sudah dinormalisasi;
    grade kosong = A — kode tetap berakhiran `-A` (P-14, 24 Des 2026)."""
    terpakai = await _warna_terpakai(tpl["id"])
    baru: List[str] = []
    for p in products:
        k = str((p.get("variant_options") or {}).get("color") or "")
        if k not in terpakai and k not in baru:
            baru.append(k)
    if baru:
        awal = await _pesan_nomor_warna(tpl["id"], len(baru))
        terpakai.update({k: awal + i for i, k in enumerate(baru)})
    for p in products:
        nomor = terpakai[str((p.get("variant_options") or {}).get("color") or "")]
        try:
            p["sku"] = kps.kode_varian(tpl["sku_prefix"], nomor, p.get("grade") or "A", **vps.segmen_kode(tpl, p))
        except ValueError as exc:
            raise _galat(400, "KODE_VARIAN_TIDAK_SAH", str(exc)) from exc
        p["nomor_warna"] = nomor
        if pemasok_di_varian(tpl):
            p["kelompok_jual"] = vps.susun_kelompok(tpl["id"], nomor)


async def sku_bentrok(products: List[Dict[str, Any]]) -> bool:
    """Sesudah `DuplicateKeyError`: apakah salah satu SKU hasil penyusun sudah dimiliki produk LAIN (bukan kombinasi
    ganda)? Benar → penyusun boleh mencoba nomor berikutnya (penghitung induk dibenihkan ulang dari SKU yang ada)."""
    skus = [p["sku"] for p in products if p.get("sku")]
    ids = [p["id"] for p in products]
    return bool(skus) and bool(await db.products.find_one({"sku": {"$in": skus}, "id": {"$nin": ids}}, {"_id": 1}))


async def ulang_kode_varian(tpl: Dict[str, Any], products: List[Dict[str, Any]]) -> None:
    """Percobaan ulang sesudah bentrok SKU: lepas nomor tetapan lalu susun lagi. Penghitung induk dibenihkan ulang
    (`$max`) dari SKU berawalan kode artikel yang ada, termasuk SKU yang bentrok — warna baru dapat nomor sesudahnya."""
    for p in products:
        p.pop("nomor_warna", None)
        p["sku"] = ""
    await tetapkan_kode_varian(tpl, products)


def _duplikat(exc: Exception) -> bool:
    """Tulis ditolak indeks unik? `insert_many` melempar `BulkWriteError` (kode 11000), bukan `DuplicateKeyError` —
    dulu tidak dikenali sehingga bentrok saat generate menjadi 500, bukan 409."""
    if isinstance(exc, DuplicateKeyError):
        return True
    return isinstance(exc, BulkWriteError) and any(
        e.get("code") == 11000 for e in (exc.details or {}).get("writeErrors") or [])


def _kunci_opsi(opsi: Optional[Dict[str, Any]]) -> str:
    return json.dumps(dict(opsi or {}), sort_keys=True, ensure_ascii=False)


def warisan_kode(tpl: Dict[str, Any]) -> Dict[str, Any]:
    """Field pembentuk kode induk berkode baru yang diwarisi varian BARU: kategori, pemasok tertaut, asal (pemasok & asal
    tersembunyi dari sales lewat visibilitas `supplier`/`origin`). VP-1 — artikel yang pemasoknya di varian hanya mewariskan
    kategori; pemasoknya dipasang `varian_pemasok_service`."""
    if pemasok_di_varian(tpl):
        return {"category": tpl["category"]} if tpl.get("category") else {}
    out = {"supplier": tpl.get("supplier") or "", "supplier_id": tpl.get("supplier_id") or "",
           "origin": tpl.get("origin") or ""}
    if tpl.get("category"):
        out["category"] = tpl["category"]
    return out


# ─── CRUD Template ───────────────────────────────────────────────────────────

async def susun_induk_baru(data: Dict[str, Any], actor_name: str = "") -> Dict[str, Any]:
    """Semua pemeriksaan induk BARU tanpa menulis apa pun dan tanpa mengonsumsi nomor → `{doc, check, arg}` (`doc` belum
    ber-`sku_prefix`). Dipakai `create_template` dan uji kering impor (hasil uji kering = hasil sungguhan)."""
    name = (data.get("name") or "").strip()
    if not name:
        raise ValueError("Nama template wajib diisi")
    kode_isian: Dict[str, Any] = {"pemasok": []} if await vps.dibuka(str(data.get("pt_pendaftar") or "").strip()) else {}
    axes = _normalize_axes(data.get("axes") or [], kode_isian)
    tolak_sumbu_lain(axes)
    kode_isian = await _isian_induk_baru(data)
    arg = dict(entity_id=kode_isian["pt_pendaftar"], kategori=kode_isian["category"], asal=kode_isian.get("origin", ""),
               supplier_id=kode_isian.get("supplier_id", ""), pendek=pemasok_di_varian(kode_isian))
    ketik = str(data.get("sku_prefix") or "").strip().upper()
    if ketik and ketik != await kps.pratinjau_kode_artikel(**arg):
        raise _galat(400, "KODE_OTOMATIS",
                     f"Kode artikel dibuat otomatis saat induk disimpan; isian kode “{ketik}” tidak dipakai. "
                     "Kosongkan isian kode artikel.")
    doc = {
        "id": new_id(PREFIX),
        "name": name,
        "fabric_type": (data.get("fabric_type") or "").strip(),
        "motif": (data.get("motif") or "Polos").strip(),
        "stage": (data.get("stage") or "finished").strip(),
        # Fase A · D-22 — atribut benang (dipakai bila stage=yarn)
        "yarn_count": (data.get("yarn_count") or "").strip(),
        "yarn_count_system": (data.get("yarn_count_system") or "").strip(),
        "description": (data.get("description") or "").strip(),
        # PRODUK-1 — catatan pendaftaran dan ukuran yang masih angka bawaan (hanya dari impor, bukan isian layar).
        **({"catatan_kerja": str(data["catatan_kerja"]).strip()} if data.get("catatan_kerja") else {}),
        **({"perkiraan": dict(data["perkiraan"])} if data.get("perkiraan") else {}),
        "image": (data.get("image") or "").strip() or DEFAULT_IMAGE,
        "base_unit": (data.get("base_unit") or "meter").strip(),
        "base_price": round(float(data.get("base_price") or 0), 2),
        "harga_pokok": round(float(data.get("harga_pokok") or 0), 2),
        "gramasi": float(data.get("gramasi") or 0),
        "lebar": lebar_isian(data.get("lebar")),
        "yard_per_kg": float(data.get("yard_per_kg") or 0),   # G5-D (O12-3) — opsional, dibaca estimasi makloon
        # KODE — pemasok tertaut master (teks `supplier` = nama pemasok, kompatibel), PT pendaftar, asal di `origin`.
        # VP-1 — artikel berkode pendek: daftar `pemasok` (biasanya masih kosong) menggantikan ketiganya.
        **kode_isian, **({"kode_baru": True} if pemasok_di_varian(kode_isian) else {}),
        "sku_prefix": "",                 # diisi `kode_artikel_baru` sesudah semua validasi lulus
        "nomor_warna_terakhir": 0,
        "axes": axes,
        **(await base_fabric.snapshot(data.get("base_fabric_template_id"))),
        # G2-E (O11-2) — kain dasar pengganti terdaftar (rantai artikel).
        **(await base_fabric.alt_snapshot(data.get("base_fabric_alt_template_ids"),
                                          main_id=str(data.get("base_fabric_template_id") or "").strip())),
        "line_code": data.get("line_code") or "",
        "exclusivity": data.get("exclusivity") or "umum",
        "owner_sales_ids": data.get("owner_sales_ids") or [],
        "status": "active",
        "created_by": actor_name, "created_at": now_iso(), "updated_at": now_iso(),
    }
    # Fase A (PS-01/02/03) — template = induk produk: domain WAJIB sah sejak awal.
    dr.apply_normalization(doc)
    check = dr.validate_product(doc)
    if check["errors"]:
        raise ValueError(" ".join(check["errors"]))
    doc["needs_review"] = check["needs_review"]
    doc["needs_review_reasons"] = check["needs_review_reasons"]
    return {"doc": doc, "check": check, "arg": arg}


async def create_template(data: Dict[str, Any], actor_name: str) -> Dict[str, Any]:
    """Induk BARU = selalu berkode baru (satu pintu kode). Urutan: validasi semua isian & domain (`susun_induk_baru`) →
    konsumsi nomor urut artikel → simpan. Isian `sku_prefix` dari klien diabaikan bila sama dengan pratinjau, selain itu
    400."""
    susun = await susun_induk_baru(data, actor_name)
    doc, check, arg = susun["doc"], susun["check"], susun["arg"]
    try:   # nomor urut artikel dikonsumsi PALING AKHIR (semua penolakan di atas tidak membakar nomor)
        doc["sku_prefix"] = await kps.kode_artikel_baru(**arg)
    except kps.KodeBelumLengkap as exc:   # master berubah di antara pemeriksaan dan konsumsi
        raise galat_kode_kurang(exc) from exc
    for e in doc.get("pemasok") or []:   # VP-1 — pemasok pertama dari impor: kodenya baru lengkap sesudah nomor artikel terbit
        e["awalan"] = vps.awalan(doc, e["asal"], e["kode"])
    await db.product_templates.insert_one(doc)
    out = safe_doc(doc)
    out["domain_warnings"] = check["warnings"]
    return out


def _normalize_axes(axes: List[Dict[str, Any]], tpl: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    from services.catalog_rules import normalize_axes
    return normalize_axes(axes, batas_pilihan(tpl))


async def _teruskan_kain_dasar(template_id: str, tpl: Dict[str, Any], upd: Dict[str, Any]) -> int:
    """G2-fix (tinjauan akhir makloon I1) — kain dasar induk berubah → varian yang MEWARISI-nya ikut (salinan = kain dasar
    induk lama, atau kosong). Varian yang sengaja memakai kain dasar lain (O11-1, `product_variant_service`) tetap.
    Tanpa ini salinan basi di varian dibaca `article_chain_service.leluhur` sebagai "varian menimpa": rute dari induk
    lolos, SPK dari rencana rute itu ditolak `bukan_keluarga`, dan kain dasar lama yang salah lolos. Dipanggil di dalam
    `family_lock` induk. → jumlah varian yang diubah."""
    if "base_fabric_template_id" not in upd:
        return 0
    lama = str(tpl.get("base_fabric_template_id") or "")
    if str(upd.get("base_fabric_template_id") or "") == lama:
        return 0
    pewaris = {"template_id": template_id, "$or": [{"base_fabric_template_id": {"$in": sorted({lama, ""})}},
                                                   {"base_fabric_template_id": None},
                                                   {"base_fabric_template_id": {"$exists": False}}]}
    res = await db.products.update_many(pewaris, {"$set": {**{k: upd.get(k, "") for k in base_fabric.FIELDS},
                                                           "updated_at": now_iso()}})
    return int(res.modified_count or 0)


#: Isian pembentuk kode artikel (selain nomor urut) — terkunci sesudah induk berkode baru dibuat.
IDENTITAS_KODE = ("pt_pendaftar", "category", "asal", "supplier_id")
PESAN_IDENTITAS_KODE = "Kode artikel memuat PT/kategori/asal/pemasok — buat induk baru untuk barang dari pemasok lain"
#: VP-1 — artikel yang pemasoknya di varian: PT & kategori terkunci, asal & pemasok bukan isian artikel.
PESAN_IDENTITAS_PENDEK = ("PT dan kategori membentuk kode artikel, jadi tidak bisa diganti. Asal dan pemasok diisi di variannya, bukan "
                          "di artikelnya")


def _sama_teks(a: Any, b: Any) -> bool:
    return " ".join(str(a or "").split()).casefold() == " ".join(str(b or "").split()).casefold()


def _kunci_nama(v: Any) -> str:
    return " ".join(str(v or "").split()).casefold()


async def peta_kode_kategori() -> Dict[str, str]:
    """Nama kategori (spasi dirapikan, tanpa peka huruf besar) → kode2 master Kategori Produk. Dipakai pembanding identitas
    kode (`identitas_kode_berubah`): kategori master sedikit, satu kueri."""
    return {_kunci_nama(c.get("name")): str(c.get("kode2") or "").strip().upper()
            async for c in db.product_categories.find({}, {"_id": 0, "name": 1, "kode2": 1}) if c.get("name")}


def _kategori_sama(tpl: Dict[str, Any], nama: Any, kode_kategori: Optional[Dict[str, str]]) -> bool:
    """KODE perbaikan M-6 — kategori yang dikirim = kategori kode artikel induk: nama sama (tanpa peka huruf besar), ATAU
    kode2 master kategori bernama itu = segmen kategori kode artikel (`sku_prefix`) — ganti nama kategori tidak mengubah
    kode2, jadi nama baru (atau nama induk yang basi) bukan "ganti identitas"."""
    if _sama_teks(nama, tpl.get("category")):
        return True
    kat = (kps.urai_kode(str(tpl.get("sku_prefix") or "")) or {}).get("kat") or ""
    return bool(kat and kode_kategori and kode_kategori.get(_kunci_nama(nama)) == kat)


def identitas_kode_berubah(tpl: Optional[Dict[str, Any]], perubahan: Dict[str, Any],
                           kode_kategori: Optional[Dict[str, str]] = None) -> List[str]:
    """Isian identitas kode (`IDENTITAS_KODE`; asal = kunci `asal`, tersimpan di `origin`) di `perubahan` yang nilainya
    BERBEDA dari induk berkode baru `tpl` → daftar field (urut `IDENTITAS_KODE`). Nilai sama tanpa peka huruf besar/spasi
    = bukan perubahan; `None` = tidak dikirim. Induk format lama → [] (isian itu boleh diisi sampai diganti kodenya). Satu
    aturan untuk PATCH induk dan penulis lain (impor dataset klien & pembatalannya). `kode_kategori` =
    `peta_kode_kategori()` (KODE perbaikan M-6): kategori dibandingkan lewat kode2, bukan ejaan nama."""
    if not induk_kode_baru(tpl):
        return []
    lama = {"pt_pendaftar": tpl.get("pt_pendaftar"), "asal": tpl.get("origin"), "supplier_id": tpl.get("supplier_id")}
    if pemasok_di_varian(tpl):   # yang terkirim ulang dari layar lama = pemasok/asal yang memang ada di artikel ini
        lama["asal"] = next((e["asal"] for e in tpl["pemasok"] if _sama_teks(e.get("asal"), perubahan.get("asal"))), lama["asal"])
        lama["supplier_id"] = next((e["supplier_id"] for e in tpl["pemasok"]
                                    if e.get("supplier_id") == perubahan.get("supplier_id")), lama["supplier_id"])
    out = []
    for k in IDENTITAS_KODE:
        if perubahan.get(k) is None:
            continue
        sama = _kategori_sama(tpl, perubahan[k], kode_kategori) if k == "category" else _sama_teks(perubahan[k], lama[k])
        if not sama:
            out.append(k)
    return out


def _tolak_ganti_identitas(tpl: Dict[str, Any], patch: Dict[str, Any], upd: Dict[str, Any],
                           kode_kategori: Optional[Dict[str, str]] = None) -> None:
    """Induk berkode baru: PT pendaftar, kategori, asal, pemasok = isi kodenya → tidak bisa diganti (409
    `IDENTITAS_KODE_TERKUNCI`). Kode tidak pernah berubah, dan barang dari pemasok lain = artikel lain (P-4), jadi varian
    tidak pernah memuat kode yang basi. Nilai yang sama (kategori/asal tanpa peka huruf besar) = bukan perubahan.
    KODE perbaikan M-6 — kategori bernama lain dengan kode2 SAMA (kategori diganti namanya) diterima dan ejaan induk
    disamakan dengan nama master (induk yang namanya basi dipulihkan)."""
    beda = identitas_kode_berubah(tpl, patch, kode_kategori)
    if beda:
        raise _galat(409, "IDENTITAS_KODE_TERKUNCI", PESAN_IDENTITAS_PENDEK if pemasok_di_varian(tpl) else PESAN_IDENTITAS_KODE,
                     fields=beda, kode=tpl.get("sku_prefix"))
    kat = upd.pop("category", None)   # sama dengan yang tersimpan → ejaan master tetap
    if kat is not None and not _sama_teks(kat, tpl.get("category")):
        upd["_kategori_master"] = kat   # nama lain, kode2 sama → nama master ditulis (`_patch_kode`)
    upd.pop("supplier", None)   # teks pemasok induk berkode baru = nama master pemasok (`supplier_id`)


async def _patch_kode(tpl: Dict[str, Any], patch: Dict[str, Any], upd: Dict[str, Any]) -> Dict[str, Any]:
    """KODE — bagian PATCH induk yang menyentuh kode. Induk berkode baru: kode artikel tidak berubah (400 `KODE_TETAP`),
    PT pendaftar/kategori/asal/pemasok terkunci (409 `IDENTITAS_KODE_TERKUNCI`), sumbu hanya warna & grade. Induk format
    lama: perilaku lama (pemasok/asal/PT boleh diisi) kecuali diberi kode format baru lewat ketikan (nomor urut dilewati)
    → 400 `KODE_OTOMATIS`. Mengubah `upd` di tempat (membuang isian yang dikunci) dan mengembalikan field tambahan."""
    if induk_kode_baru(tpl):
        if "sku_prefix" in upd and upd["sku_prefix"] != tpl.get("sku_prefix"):
            raise _galat(400, "KODE_TETAP", f"Kode artikel {tpl.get('sku_prefix')} tidak berubah sesudah dibuat.")
        _tolak_ganti_identitas(tpl, patch, upd,
                               await peta_kode_kategori() if patch.get("category") is not None else None)
        kat = upd.pop("_kategori_master", None)
        if kat is not None:   # KODE perbaikan M-6 — ejaan nama master kategori (kode2 sama dengan kode artikel)
            master = await db.product_categories.find_one(
                {"name": {"$regex": f"^{re.escape(' '.join(str(kat).split()))}$", "$options": "i"}}, {"_id": 0, "name": 1})
            upd["category"] = (master or {}).get("name") or " ".join(str(kat).split())
        if "axes" in upd:
            tolak_sumbu_lain(upd["axes"])
        return {}
    out: Dict[str, Any] = {}
    if "sku_prefix" in upd and upd["sku_prefix"] != tpl.get("sku_prefix") and kps.urai_kode(upd["sku_prefix"]):
        raise _galat(400, "KODE_OTOMATIS", "Kode format baru hanya dibuat sistem (nomor urut artikel). Induk lama "
                                           "diganti kodenya lewat alat ganti kode produk.")
    pt = patch.get("pt_pendaftar")
    if pt is not None and str(pt).strip() != str(tpl.get("pt_pendaftar") or ""):
        if str(pt).strip() and not await db.business_entities.find_one({"id": str(pt).strip()}, {"_id": 1}):
            raise ValueError(f"PT “{pt}” tidak ditemukan.")
        out["pt_pendaftar"] = str(pt).strip()
    sid = patch.get("supplier_id")
    if sid is not None and str(sid).strip() != str(tpl.get("supplier_id") or ""):
        sid = str(sid).strip()
        sup = await _pemasok(sid) if sid else {}
        if sid and not sup:
            raise ValueError(f"Pemasok “{sid}” tidak ditemukan.")
        out.update(supplier_id=sid, supplier=sup.get("name") or upd.get("supplier") or tpl.get("supplier") or "")
    asal = patch.get("asal")
    if asal is not None and str(asal).strip():
        kps.kode_asal(asal)    # ValueError → 400 "Asal wajib Lokal atau Impor"
        out["origin"] = str(asal).strip().casefold()
    return out


async def update_template(template_id: str, patch: Dict[str, Any], dilihat: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """`dilihat` = nilai isian saat layarnya dibuka (P1-C)."""
    tpl = await db.product_templates.find_one({"id": template_id}, {"_id": 0})
    if not tpl:
        return None
    from services import catatan_artikel
    patch = await simpan_usang.periksa(catatan_artikel.seperti_dilihat(tpl), patch, dilihat, uang=("base_price", "harga_pokok"))
    if not patch:
        return safe_doc(tpl)
    allowed = ["name", "category", "fabric_type", "motif", "description", "image", "line_code", "exclusivity", "owner_sales_ids",
               "base_unit", "base_price", "harga_pokok", "gramasi", "lebar", "yard_per_kg",
               "supplier", "sku_prefix", "status", "stage",
               "yarn_count", "yarn_count_system"]   # Fase A · D-22
    upd: Dict[str, Any] = {}
    for k in allowed:
        if k in patch and patch[k] is not None:
            upd[k] = patch[k]
    upd.update(catatan_artikel.susun_simpanan(tpl, upd))
    if patch.get("sudah_diukur"):
        upd.update(catatan_artikel.nyatakan_diukur({**tpl, **upd}, patch["sudah_diukur"]))
    from services import master_status   # SEK-11
    await master_status.periksa("product_templates", upd, template_id)
    if "axes" in patch and patch["axes"] is not None:
        upd["axes"] = _normalize_axes(patch["axes"], tpl)
    if patch.get("base_fabric_template_id") is not None:
        upd.update(await base_fabric.snapshot(patch["base_fabric_template_id"], exclude_id=template_id))
    # G2-E (O11-2) — kain dasar pengganti: [] mengosongkan; tidak dikirim = tetap. Kain dasar utama baru yang tadinya
    # pengganti dilepas dari daftar pengganti (tidak terdaftar dua kali).
    main_id = upd.get("base_fabric_template_id", tpl.get("base_fabric_template_id") or "")
    if patch.get(base_fabric.ALT_IDS) is not None:
        upd.update(await base_fabric.alt_snapshot(patch[base_fabric.ALT_IDS], exclude_id=template_id, main_id=main_id))
    elif main_id and main_id in (tpl.get(base_fabric.ALT_IDS) or []):
        upd.update(await base_fabric.alt_snapshot([i for i in tpl[base_fabric.ALT_IDS] if i != main_id],
                                                  exclude_id=template_id))
    if "sku_prefix" in upd:
        upd["sku_prefix"] = (str(upd["sku_prefix"]).strip().upper() or tpl.get("sku_prefix"))
    upd.update(await _patch_kode(tpl, patch, upd))
    if "lebar" in upd:
        upd["lebar"] = lebar_isian(upd["lebar"], tpl.get("lebar"))
    # Fase A — normalisasi + validasi domain terhadap dokumen gabungan (patch parsial).
    dr.apply_normalization(upd)
    check = dr.validate_product(upd, tpl)
    if check["errors"]:
        raise ValueError(" ".join(check["errors"]))
    upd["needs_review"] = check["needs_review"]
    upd["needs_review_reasons"] = check["needs_review_reasons"]
    upd["updated_at"] = now_iso()
    from services.product_variant_service import family_lock
    async with family_lock(template_id, "template_update"):
        # Diperiksa sebelum varian ikut disentuh: isian yang ditimpa masih seperti yang dibaca di awal.
        await simpan_usang.tolak_bila_berubah(await db.product_templates.find_one({"id": template_id}, {"_id": 0}) or {}, tpl, upd)
        children = await db.products.find({"template_id": template_id}, {"_id": 0}).to_list(10000)
        if children:
            if upd.get('status', 'active') not in ('active', tpl.get('status')):   # status lama yang dikirim ulang bukan perubahan
                raise ValueError('Induk yang masih memiliki SKU tidak boleh diarsipkan melalui perubahan status.')
            for key in ("fabric_type", "stage", "base_unit", "line_code", "exclusivity", "owner_sales_ids"):
                if key in upd and upd[key] != tpl.get(key, "umum" if key == "exclusivity" else [] if key == "owner_sales_ids" else ""):
                    raise ValueError(f"{key} induk yang sudah memiliki SKU tidak dapat diubah massal. Kelola varian tanpa memutus riwayat.")
            if "axes" in upd:
                old = {a['key']: a for a in tpl.get('axes', [])}
                new = {a['key']: a for a in upd['axes']}
                if set(old) != set(new):
                    raise ValueError("Jenis atribut tidak dapat ditambah/dihapus setelah SKU terbentuk. Buat induk baru untuk struktur berbeda.")
                for key, axis in old.items():
                    for opt in axis.get('options', []):
                        if not any(all(n.get(k, '') == opt.get(k, '') for k in ('code', 'label', 'value')) for n in new[key]['options']):
                            raise ValueError("Pilihan yang sudah dipakai tidak boleh dihapus atau diganti. Tambah pilihan baru.")
            await _teruskan_kain_dasar(template_id, tpl, upd)
        return safe_doc(await simpan_usang.tulis_isian("product_templates", tpl, upd))


async def delete_template(template_id: str) -> Dict[str, Any]:
    tpl = await db.product_templates.find_one({"id": template_id}, {"_id": 0})
    if not tpl:
        raise ValueError("Template tidak ditemukan")
    from services.product_variant_service import family_lock
    async with family_lock(template_id, "template_archive"):
        if await db.products.count_documents({"template_id": template_id}):
            from fastapi import HTTPException
            raise HTTPException(409, "Induk masih memiliki SKU. Hapus induk dilarang agar stok dan riwayat tetap terhubung; nonaktifkan SKU yang tidak dijual.")
        if await db.md_specs.count_documents({"template_id": template_id}):
            from fastapi import HTTPException
            raise HTTPException(409, "Induk masih dirujuk spesifikasi R&D.")
        await db.product_templates.update_one({"id": template_id}, {"$set": {"status": "archived", "updated_at": now_iso()}})
    return {"deleted": False, "archived": True, "id": template_id, "detached_variants": 0}


# ─── List / detail (dengan jumlah varian) ────────────────────────────────────

async def _template_filters(f: Dict[str, Any]) -> Dict[str, Any]:
    """IMP-15 — filter gabungan induk: jenis kain, tahap, lini, warna, supplier, lifecycle SKU."""
    clauses: List[Dict[str, Any]] = []
    for key in ("stage", "fabric_type", "line_code"):
        if f.get(key):
            clauses.append({key: f[key]})
    sku_q: Dict[str, Any] = {}
    if f.get("color"):
        rx = {"$regex": re.escape(f["color"]), "$options": "i"}
        sku_q["$or"] = [{"color_code": rx}, {"color_name": rx}, {"motif": rx}]
    if f.get("lifecycle") in ("active", "inactive"):
        sku_q["status"] = f["lifecycle"]
    if f.get("supplier_id"):
        sup = await db.suppliers.find_one({"id": f["supplier_id"]}, kps._PROJ_IDENTITAS) or {}
        pids = await db.supplier_items.distinct("product_id", {"supplier_id": f["supplier_id"]})
        # KODE — induk tertaut master pemasok; P-10: salinan pemasok grup mana pun dari PT mitra yang sama = pemasok sama
        sids = [s["id"] for s in await kps.salinan_identitas(kps.identitas_pemasok(sup))] if sup else []
        ors = [{"id": {"$in": await db.products.distinct("template_id", {"id": {"$in": pids}})}},
               {"supplier_id": {"$in": sorted(set(sids) | {f["supplier_id"]})}},
               {"pemasok.identitas": kps.identitas_pemasok(sup) or f["supplier_id"]}]   # VP-1 — pemasok di varian
        if sup.get("name"):
            ors.append({"supplier": {"$regex": re.escape(sup["name"]), "$options": "i"}})
        clauses.append({"$or": ors})
    if sku_q:
        clauses.append({"id": {"$in": await db.products.distinct("template_id", sku_q)}})
    return {"$and": clauses} if clauses else {}

async def _variant_counts() -> Dict[str, int]:
    rows = await db.products.aggregate([
        {"$match": {"template_id": {"$exists": True, "$nin": ["", None]}}},
        {"$group": {"_id": "$template_id", "count": {"$sum": 1}}},
    ]).to_list(2000)
    return {r["_id"]: r["count"] for r in rows}


async def _induk_terlihat(search: str, actor, manage: bool, filters, kolom):
    """Induk yang boleh dilihat pelaku menurut saringan, terbaru dulu (satu aturan untuk daftar dan pilihan formulir).
    Kode induk dicari seperti yang terlihat oleh pelaku (`cocok_cari_produk`)."""
    from services.catalog_access import visible_query
    from services.field_visibility import hidden_for_user
    from services.kode_produk_service import cocok_cari_produk
    f = filters or {}
    q = visible_query(actor, {"status": "archived"} if f.get("lifecycle") == "archived" else {"status": {"$ne": "archived"}})
    extra = await _template_filters(f)
    if extra:
        q = {"$and": [q, extra]}
    teks = search.strip()
    if teks:
        rx = {"$regex": re.escape(teks), "$options": "i"}
        q = {"$and": [q, {"$or": [{"name": rx}, {"category": rx}, *kps.cabang_kode_artikel(teks)]}]}
        kolom = {*kolom, "name", "category", "sku_prefix"}
    bantu = ("kode_lama", "pemasok") if teks else ()   # hanya untuk mencocokkan, tidak ikut dikembalikan
    rows = [t async for t in db.product_templates.find(q, {"_id": 0, "id": 1, **{k: 1 for k in (*kolom, *bantu)}}).sort([("created_at", -1), ("id", 1)])]
    tersembunyi = await hidden_for_user(actor) if teks else set()
    if tersembunyi:
        rows = [t for t in rows if teks.lower() in str(t.get("category") or "").lower()
                or cocok_cari_produk(kps.untuk_dicari(t), teks, tersembunyi)]
    rows = [{k: v for k, v in t.items() if k not in bantu} for t in rows] if bantu else rows
    if not manage:   # tanpa izin kelola, induk tanpa varian terlihat tidak ditampilkan
        punya = set(await db.products.distinct("template_id", visible_query(actor, {"template_id": {"$nin": [None, ""]}})))
        rows = [t for t in rows if t["id"] in punya]
    return rows


KOLOM_PILIHAN = ("name", "code", "sku_prefix", "category", "base_unit", "stage", "status")


async def pilihan_induk(search: str = "", *, actor, manage=False, filters=None):
    """G5-D — semua induk untuk kotak pilihan formulir (dulu memakai daftar yang berhenti di 500 induk terbaru)."""
    return await _induk_terlihat(search, actor, manage, filters, KOLOM_PILIHAN)


async def list_templates(search: str = "", *, actor, manage=False, offset=0, limit=500, paginate=False, filters=None, stok=False):
    """`stok` = sertakan stok semua PT per artikel (`{roll, jumlah: {satuan: n}}`), angka yang sama dengan kepala rinciannya."""
    from services.catalog_access import jumlah_tampak, sumbu_tersembunyi, susun_induk, visible_query
    from services.warna_varian import pasang_warna, pustaka as pustaka_warna
    # G5-D — hanya induk pada halaman ini yang dibaca lengkap (dulu dua kueri untuk SETIAP induk: 4.405 induk = 8.800 kueri).
    ids = [t["id"] for t in await _induk_terlihat(search, actor, manage, filters, ())]
    hal = ids[offset:offset + limit]
    induk = {t["id"]: t async for t in db.product_templates.find({"id": {"$in": hal}}, {"_id": 0})}
    anak = [p async for p in db.products.find(visible_query(actor, {"template_id": {"$in": hal}}), {"_id": 0}).sort("sku", 1)]
    await pasang_warna(anak, await pustaka_warna())
    per_induk = {}
    for p in anak:
        per_induk.setdefault(p["template_id"], []).append(p)
    tersembunyi = await sumbu_tersembunyi(actor, manage)
    tampak = await jumlah_tampak(per_induk, actor)
    angka = await _stok_artikel(per_induk) if stok else {}
    result = []
    for tid in hal:
        if tid not in induk:   # terhapus di sela dua bacaan
            continue
        out = susun_induk(induk[tid], per_induk.get(tid, []), actor, manage=manage, tersembunyi=tersembunyi)
        variants = out.pop('variants')
        out['variant_count'] = tampak.get(tid, 0)   # sama dengan jumlah baris di rinciannya
        if stok:
            out['stok'] = angka.get(tid) or {"roll": 0, "jumlah": {}}
        prices = [float(v.get('price') or 0) for v in variants]
        out['price_min'] = min(prices) if prices else out.get('base_price', 0)
        out['price_max'] = max(prices) if prices else out.get('base_price', 0)
        # Satuan harga di daftar induk: hanya bila semua varian bersatuan sama (selain itu rentangnya tidak sebanding).
        satuan = {v.get('base_unit') or '' for v in variants} or {out.get('base_unit') or ''}
        out['price_unit'] = satuan.pop() if len(satuan) == 1 else ''
        cover = next((v for v in variants if any(m.get('status') == 'approved' for m in v.get('media', []))), None)
        out['cover_product'] = cover or next((v for v in variants if v.get('image')), None)
        out['media_count'] = sum(len(v.get('media', [])) for v in variants)
        result.append(out)
    return {"items": result, "total": len(ids), "offset": offset, "limit": limit} if paginate else result


async def _stok_artikel(per_induk: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Dict[str, Any]]:
    """Tersedia di semua PT per artikel, dari satu bacaan saldo untuk seluruh halaman (`stock_figures`)."""
    from services import stock_figures as sf
    milik = {p["id"]: (tid, p.get("base_unit") or "") for tid, ps in per_induk.items() for p in ps}
    if not milik:
        return {}
    per: Dict[tuple, List[Dict[str, Any]]] = {}
    for s in await sf.segments(list(milik)):
        per.setdefault(milik[s["product_id"]], []).append(s)
    out: Dict[str, Dict[str, Any]] = {}
    for (tid, satuan), segs in per.items():
        t, a = sf.sum_segments(segs), out.setdefault(tid, {"roll": 0, "jumlah": {}})
        a["roll"] += int(t["available_rolls"])
        if t["available_qty"]:
            a["jumlah"][satuan] = round(t["available_qty"], 2)   # tidak pernah dijumlah lintas satuan
    return out


async def get_template(template_id: str, *, actor, manage=False):
    from services.catalog_access import template_for
    return await template_for(actor, template_id, manage=manage)


# ─── Generate varian massal (cartesian) ──────────────────────────────────────

async def _pemasok_generator(tpl: Dict[str, Any], data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Pemasok varian yang akan dibuat; None = pemasoknya milik artikel. Pemasok lain di artikel berkode panjang ditolak."""
    sid = str(data.get("supplier_id") or "").strip()
    if pemasok_di_varian(tpl):
        return await vps.pilih(tpl, supplier_id=sid, asal=data.get("asal") or "")
    await vps.tolak_pemasok_lain(tpl, sid)
    return None


async def generate_variants(template_id: str, data: Dict[str, Any], *, actor, entity_id="", tinjau: str = "") -> Dict[str, Any]:
    """`data.supplier_id` (+ `asal`) = pemasok varian yang dibuat, untuk artikel yang pemasoknya di varian (VP-1); kosong =
    satu-satunya pemasok artikel itu. `tinjau` = alasan varian yang lahir perlu diperiksa orang (pembuat otomatis)."""
    tpl = await db.product_templates.find_one({"id": template_id}, {"_id": 0})
    if not tpl:
        raise ValueError("Template tidak ditemukan")
    from services import catalog_rules, catatan_artikel, rnd_gate
    tpl['axes'] = _normalize_axes(tpl.get('axes') or [], tpl)
    from services.catalog_access import template_for
    from services.product_variant_service import family_lock, check_duplicate
    await template_for(actor, template_id, manage=True)
    if tpl.get('status') != 'active':
        raise ValueError("Induk sudah diarsipkan.")
    axes = _normalize_axes(data.get("axes") if data.get("axes") is not None else tpl.get("axes") or [], tpl)
    if {a['key'] for a in axes} != {a['key'] for a in tpl.get('axes', [])}:
        raise ValueError("Pilih semua jenis atribut yang didefinisikan induk.")
    allowed_axes = {a['key']: a for a in tpl.get('axes', [])}
    for a in axes:
        if any(o not in allowed_axes[a['key']]['options'] for o in a['options']):
            raise ValueError("Pilihan generator harus berasal dari induk yang tersimpan.")
    axis_lists = [(ax, ax["options"]) for ax in axes if ax.get("options")]
    if not axis_lists:
        raise ValueError("Minimal satu axis dengan opsi diperlukan untuk generate varian")
    base_price = catalog_rules.finite_number(data.get("base_price") if data.get("base_price") is not None
                       else tpl.get("base_price", 0) or 0, 'Harga dasar')
    baru = induk_kode_baru(tpl)   # KODE — induk berkode baru: SKU disusun penyusun kode di dalam kunci induk
    if baru:
        tolak_sumbu_lain(tpl['axes'])
        ketik = str(data.get("sku_prefix") or "").strip().upper()
        if ketik and ketik != tpl["sku_prefix"]:
            raise _galat(400, "KODE_TETAP", f"Kode artikel {tpl['sku_prefix']} tidak berubah; varian memakai kode itu.")
        prefix = tpl["sku_prefix"]
    else:
        prefix = (data.get("sku_prefix") or tpl.get("sku_prefix") or _prefix_from_name(tpl["name"])).strip().upper()
    combos = catalog_rules.combinations(axes)
    pemasok = await _pemasok_generator(tpl, data)
    if baru:
        # Kombinasi yang sudah dimiliki induk ini dikenali dari kode pilihannya (SKU-nya disusun belakangan).
        ada = {_kunci_opsi(p.get("variant_options")): p.get("sku", "") async for p in db.products.find(
            {"template_id": template_id}, {"_id": 0, "sku": 1, "variant_options": 1})}
        existing: Dict[str, Any] = {}
    else:
        # INV-PERF-01 — hanya SKU kandidat yang dibaca, bukan seluruh katalog.
        candidate_skus = [(f"{prefix}-" + "-".join(o["code"] for o in combo)).upper() for combo in combos]
        existing = {p["sku"]: p for p in await db.products.find(
            {"sku": {"$in": candidate_skus}}, {"_id": 0, "sku": 1, "template_id": 1, "variant_options": 1}).to_list(len(candidate_skus))}
        lama = await kps.pemilik_kode_lama(candidate_skus)   # KODE (Task 4) — kode lama produk lain bukan SKU baru
        if lama:
            raise ValueError(kps.pesan_kode_lama(lama["kode"], lama))
    lifecycle = await rnd_gate.default_new_lifecycle(entity_id)
    created: List[Dict[str, Any]] = []
    skipped: List[str] = []
    for combo in combos:
        codes, labels, attrs = [], [], {}
        color = tpl.get("color", "Natural")
        grade = tpl.get("grade", "A")
        color_code = ""
        color_hex = ""
        lebar = dr.lebar_tercatat(tpl.get("lebar"))   # induk lama bisa tersimpan dalam cm
        for (ax, _), opt in zip(axis_lists, combo):
            codes.append(opt["code"])
            labels.append(opt["label"])
            key = ax["key"]
            attrs[key] = opt["label"]
            if key == "color":
                color = opt["label"]
                color_code = str(opt.get("value") or "").strip()   # M0 — axis color option.value = color_library.code
                color_hex = str(opt.get("hex") or "").strip()
            elif key == "grade":
                grade = opt["label"]
            elif key == "lebar":
                # Temuan lama #15 — sumbu "lebar" diisi CM (150), master produk menyimpan METER (1.5).
                isi = opt.get("value") or opt["label"]
                lebar = dr.lebar_tercatat(isi) if lebar_meter(isi) else lebar
        expected = {a['key']: o['code'] for (a, _), o in zip(axis_lists, combo)}
        if pemasok:
            expected[catalog_rules.SUMBU_PEMASOK] = pemasok["identitas"]
        if baru:
            if _kunci_opsi(expected) in ada:
                skipped.append(ada[_kunci_opsi(expected)])
                continue
            sku = ""   # `tetapkan_kode_varian` di dalam kunci induk
        else:
            sku = (f"{prefix}-" + "-".join(codes)).upper()
        if sku in existing:
            old = existing[sku]
            if old.get('template_id') == template_id and old.get('variant_options') == expected:
                skipped.append(sku)
                continue
            raise ValueError(f"SKU {sku} sudah digunakan. Ganti prefix/kode pilihan; tidak dilewati diam-diam.")
        prod = {
            "id": new_id("prod"), "sku": sku,
            "name": f"{tpl['name']} " + " ".join(labels),
            "category": tpl.get("category", "Kain"),
            "variant": " ".join(labels) or "Regular",
            "color": color, "motif": tpl.get("motif", "Polos"), "grade": grade,
            "color_code": color_code, "color_name": color if color_code else "", "color_hex": color_hex,
            "stage": tpl.get("stage", "finished"),
            # Fase A · PS-02/D-02 — varian WAJIB mewarisi jenis kain & atribut benang induk.
            "fabric_type": tpl.get("fabric_type", ""),
            "yarn_count": tpl.get("yarn_count", ""),
            "yarn_count_system": tpl.get("yarn_count_system", ""),
            "supplier": tpl.get("supplier", "Internal"),
            "base_unit": tpl.get("base_unit", "meter"),
            "price": round(base_price, 2), "harga_pokok": float(tpl.get("harga_pokok", 0) or 0),
            "gramasi": float(tpl.get("gramasi", 0) or 0), "lebar": lebar, "kg_per_meter": 0,
            "reorder_point": 0, "reorder_qty": 0,
            "image": tpl.get("image") or DEFAULT_IMAGE,
            "description": catatan_artikel.pisahkan(tpl)["description"],
            "media": [], "media_revision": 0,
            "lifecycle": lifecycle,
            "line_code": tpl.get("line_code") or "",
            "exclusivity": tpl.get("exclusivity") or "umum",
            "owner_sales_ids": tpl.get("owner_sales_ids") or [],
            **{k: tpl.get(k, "") for k in base_fabric.FIELDS},
            "status": "active", "uom_conversions": [],
            "template_id": template_id, "variant_attrs": attrs,
            "template_name": tpl['name'], "catalog_version": 2,
            "variant_options": {a['key']: o['code'] for (a, _), o in zip(axis_lists, combo)},
            "batch_lot_rolls": [], "created_at": now_iso(), "updated_at": now_iso(),
        }
        if baru:
            prod.update(warisan_kode(tpl))
        if pemasok:
            vps.pasang(prod, pemasok)
        # Fase A — varian yang dihasilkan WAJIB lulus validasi domain (tanpa ini,
        # generator bisa menyisipkan produk cacat yang menembus validasi router).
        catalog_rules.combination(tpl, prod)
        dr.apply_normalization(prod)
        vcheck = dr.validate_product(prod, {"lebar": tpl.get("lebar")})   # lebar warisan induk bukan lebar yang baru diisi
        if vcheck["errors"]:
            raise ValueError(f"Varian {sku or prod['name']} tidak sah: " + " ".join(vcheck["errors"]))
        prod["needs_review"] = vcheck["needs_review"]
        prod["needs_review_reasons"] = vcheck["needs_review_reasons"]
        if tinjau:
            prod.update(needs_review=True, needs_review_reasons=[tinjau, *vcheck["needs_review_reasons"]])
        if not baru:
            existing[sku] = prod
        created.append(safe_doc(prod))
    # Validate the WHOLE batch before the first write. Family claim + compensation.
    from fastapi import HTTPException
    async with family_lock(template_id, 'generate_variants', actor.get('name', '')):
        current = await db.product_templates.find_one({'id': template_id}, {'_id': 0})
        if current.get('updated_at') != tpl.get('updated_at') or current.get('status') != 'active':
            raise HTTPException(409, 'Induk berubah. Muat ulang sebelum membuat varian.')
        from services import color_lock_service as _clock
        for p in created:
            await check_duplicate(p)
            if p.get("color_code"):   # KN-E47 — warna eksklusif pelanggan tak boleh lolos lewat generate varian
                await _clock.assert_can_use(code=p["color_code"],
                                            target_customer_id=tpl.get("exclusive_customer_id") or "",
                                            context=f"generate varian {p.get('sku') or p.get('name', '')}")
        if tpl.get("design_id"):   # UAT 24 Okt (P1.2/P6.1) — desain induk diwarisi varian hasil generate
            for p in created:
                p.setdefault("design_id", tpl["design_id"])
        if baru and created:   # KODE — nomor warna & SKU sesudah semua validasi, di dalam kunci induk
            if pemasok:
                await vps.daftarkan(current, created[0])
            await tetapkan_kode_varian(current, created)
        for percobaan in range(3):
            try:
                if created:
                    await db.products.insert_many([dict(p) for p in created], ordered=True)
                break
            except Exception as exc:
                try:
                    await db.products.delete_many({'id': {'$in': [p['id'] for p in created]}})
                except Exception as rollback_error:
                    from services import atomic_claim
                    await atomic_claim.mark_failed('product_templates', template_id, str(rollback_error))
                    raise
                # KODE — SKU hasil penyusun sudah dimiliki produk lain (mis. sisipan di luar jalur ini): coba nomor
                # warna berikutnya. Kombinasi ganda tetap 409.
                if baru and _duplikat(exc) and percobaan < 2 and await sku_bentrok(created):
                    await ulang_kode_varian(current, created)
                    continue
                if _duplikat(exc):
                    raise HTTPException(409, 'SKU/kombinasi sudah dibuat oleh proses lain. Muat ulang.') from exc
                raise
    if created and tpl.get("design_id"):
        from services import design_ownership_service as _own
        await _own.sync_products(tpl["design_id"])
    return {"created": len(created), "skipped": len(skipped),
            "skipped_skus": skipped, "variants": created,
            "total_combinations": len(combos)}


# ─── Assign / detach produk existing ─────────────────────────────────────────

async def assign_products(template_id: str, product_ids: List[str]) -> Dict[str, Any]:
    tpl = await db.product_templates.find_one({"id": template_id}, {"_id": 0})
    if not tpl:
        raise ValueError("Template tidak ditemukan")
    from fastapi import HTTPException
    raise HTTPException(409, "Pemindahan massal tanpa pemetaan atribut dilarang. Gunakan Tautkan SKU lama pada induk tujuan dan pilih seluruh atribut.")


async def detach_products(product_ids: List[str]) -> Dict[str, Any]:
    from fastapi import HTTPException
    raise HTTPException(409, "Setiap SKU wajib memiliki induk. Pelepasan tanpa induk pengganti tidak diizinkan.")
