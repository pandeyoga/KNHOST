"""KODE Task 4 (spec `docs/superpowers/specs/2026-12-22-kode-produk-baru-design.md` §5.6; ruling R-3, R-4, R-5, R-6, R-7,
R-13, R-14) — ganti kode produk LAMA ke format baru `KF-WV26000001-L-ABC-002-A` DI TEMPAT: `product_id` tetap, jadi roll,
saldo, dokumen, dan tag RFID tetap tertaut. Alat sekali jalan, dua langkah (pola pembersihan P6):

1. **Rencana** (`susun_rencana`, `tulis_rencana`) — HANYA MEMBACA. Satu baris per induk & varian: kode lama → kode usulan,
   PT (pendaftar, R-3), kategori, asal, pemasok, tahun (`YY` = tahun induk dibuat), nomor warna, jumlah roll, dokumen
   terbuka (info, R-13 — tidak memblokir), kolom `masalah`. Nomor urut = USULAN (dibaca dari penghitung tanpa dipesan;
   bisa bergeser bila induk lain dibuat sebelum diterapkan). Kolom `pt`, `asal`, `pemasok` boleh diedit pemilik di Excel.
2. **Terapkan** (`terapkan`) — wajib `backup_ok`. Rencana disusun ULANG dari database + isian pemilik di berkas (baris
   induk), hanya untuk induk yang ada di berkas, dan hanya artikel TANPA masalah:
   * nomor urut artikel dipesan atomik (`kode_produk_service.kode_artikel_baru`, tanggal = induk dibuat);
   * `sku_prefix` induk & `sku` varian diganti di tempat; kode lama (HURUF BESAR) masuk `kode_lama[]` (unik, bisa dicari);
     induk mendapat `pt_pendaftar`, `category` (nama master), `origin` (asal), `supplier_id`/`supplier`, sumbu hanya
     warna & grade (R-14; sumbu asal/pelanggan/lot/lainnya yang satu nilai dibuang dari induk & pilihan varian),
     `nomor_warna_terakhir` (generate varian berikutnya melanjutkan nomor);
   * salinan operasional SKU diperbarui (`SALINAN` + `base_fabric_sku_prefix`), dokumen historis TIDAK diubah;
   * label roll produk itu ditandai perlu cetak ulang (`inventory_rolls.label_cetak_ulang` → daftar "Cetak & Verifikasi");
   * satu audit per produk & per induk; idempoten — artikel yang sudah selesai dilewati, artikel yang berhenti di tengah
     dilanjutkan (nomor artikel & nomor warna yang sudah terbit dipakai lagi, kode lama tidak dobel).
   Aturan pemilik 8 Nov "SKU tidak diubah" dikecualikan HANYA untuk jalur ini (P-5).

Produk khusus `MTO-`/`BSK-` (R-6), produk yang sudah digantikan (`superseded_by`), dan (P-9) induk yang diarsip / induk yang
semua variannya nonaktif / varian yang dinonaktifkan atau dihapus-lunak (`nonaktif`) tidak diganti kodenya — dihitung
`nonaktif_dilewati` / `varian_nonaktif_dilewati` di ringkasan. Pemasok dari isian (kode singkat, SUP-…, nama) = satu per
IDENTITAS (P-10): kode singkat bersama salinan pemasok grup menunjuk satu pemasok, bukan "cocok ke beberapa pemasok". Varian yang
kode barunya bentrok (hanya beda pelanggan/lot, R-4) TIDAK digabung otomatis — ditandai masalah untuk keputusan pemilik.
"""
from __future__ import annotations

import copy
import json
import re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from core_utils import new_id, now_iso
from db import db
from services import catalog_rules
from services import kode_produk_service as kps
from services.book_date import tanggal_buku

# ─── kamus masalah (kolom `masalah`; penjelasan juga di lembar Petunjuk) ──────────────────────────────────────────────
#: kode → (arti, cara menyelesaikan) — bahasa sehari-hari untuk pemilik/admin.
MASALAH: Dict[str, Tuple[str, str]] = {
    "PEMASOK_BELUM": ("Pemasok artikel belum tertaut ke master pemasok (mis. masih tertulis \"Internal\").",
                      "Isi kolom pemasok dengan kode singkat pemasok (mis. ABC). Barang buatan sendiri/R&D memakai pemasok "
                      "PT sendiri: salinan pemasok grup PT itu (mis. \"Kanda Fabric\"), satu kode singkat bersama — R-7/P-10. "
                      "Barang hasil makloon memakai pemasok tertaut mitra makloon langkah terakhir (tautkan mitra ke "
                      "pemasok di Master Mitra Makloon) — P-11."),
    "KODE_PEMASOK_BELUM": ("Pemasok sudah dipilih tetapi belum punya kode singkat 3 huruf/angka.",
                           "Isi kode singkat pemasok itu di master Pemasok, lalu jalankan rencana lagi."),
    "KODE_KATEGORI_BELUM": ("Kategori induk tidak ada di master Kategori Produk atau belum punya kode 2 huruf.",
                            "Isi kode 2 huruf kategori (mis. WV) di master Kategori Produk, lalu jalankan rencana lagi."),
    "KODE_PT_BELUM": ("PT pendaftar belum punya kode produk 2 huruf.",
                      "Isi kode produk PT (KF/ST/CT) di Pengaturan › Perusahaan (PT), lalu jalankan rencana lagi."),
    "PT_RAGU": ("PT pendaftar artikel tidak bisa dipastikan (tidak tercatat, tercatat di lebih dari satu PT, atau isian "
                "tidak dikenal).", "Isi kolom pt di baris induk dengan kode PT pendaftar (KF, ST, atau CT) — R-3."),
    "ASAL_X": ("Asal barang belum diketahui (X), asal varian berbeda-beda, atau varian hanya beda asal.",
               "Isi kolom asal di baris induk: L (lokal) atau I (impor). Varian yang hanya beda asal tidak bisa disatukan "
               "otomatis — pisahkan dulu."),
    "BENTROK_CUSTOMER_LOT": ("Dua varian atau lebih hanya beda pelanggan/lot, jadi kode barunya akan sama (sumbu pelanggan & "
                             "lot tidak dipakai lagi — R-4).",
                             "Tidak digabung otomatis (menggabung memindah stok & harga). Putuskan: gabungkan, nonaktifkan, "
                             "atau pisahkan ke induk lain; lalu jalankan rencana lagi."),
    "SUMBU_LAIN": ("Induk memakai jenis atribut selain warna & grade (mis. lebar) dengan lebih dari satu pilihan — kode baru "
                   "hanya mengenal warna & grade (R-14).", "Pisahkan varian ke induk berbeda dulu, lalu jalankan rencana lagi."),
    "BENTROK_KODE": ("Dua varian mendapat kode baru yang sama (warna & grade sama, tanpa beda lain) — varian ganda.",
                     "Nonaktifkan atau gabungkan varian gandanya dulu, lalu jalankan rencana lagi."),
    "GRADE_TIDAK_SAH": ("Grade varian tidak bisa dipakai di kode (harus 1–3 huruf/angka, mis. B atau BS).",
                        "Perbaiki grade varian, lalu jalankan rencana lagi."),
    "VARIAN_TIDAK_COCOK": ("Pilihan atribut varian tidak cocok dengan jenis atribut induknya (data lama tidak lengkap).",
                           "Perbaiki atribut varian di layar Induk & Varian, lalu jalankan rencana lagi."),
    "PRODUK_KHUSUS": ("Induk ini memuat produk khusus (MTO-/BSK-) yang tetap berawalan sendiri (R-6).",
                      "Pindahkan produk khusus itu ke induknya sendiri dulu."),
    "TANPA_INDUK": ("Produk tidak punya induk artikel (atau induknya hilang).", "Tautkan ke induk artikel dulu."),
    "ISIAN_BEDA_INDUK": ("Isian pt/asal/pemasok di baris varian berbeda dengan baris induknya.",
                         "Ubah pt/asal/pemasok di baris INDUK saja (varian selalu mengikuti induk)."),
    "KODE_LAMA_GANDA": ("Kode lama varian ini sama dengan kode lama produk lain bila huruf besar/kecil diabaikan (kode lama "
                        "disimpan HURUF BESAR dan harus unik).",
                        "Rapikan produk kembar itu dulu (mis. NONAKTIFKAN/GABUNG_KE di lembar perbaikan master), lalu "
                        "jalankan rencana lagi."),
    "BENTROK_DIGANTIKAN": ("Kombinasi warna & grade varian ini sama dengan produk lain di induk yang sama yang tidak ikut "
                           "diganti (mis. produk yang sudah digantikan) — indeks kombinasi varian akan menolak.",
                           "Pindahkan atau rapikan produk lama itu dulu, lalu jalankan rencana lagi."),
}
#: Kolom lembar Rencana / baris JSON (urutan tampil). `EDIT` = kolom yang boleh diubah pemilik.
KOLOM = ("jenis", "id", "induk_id", "nama", "kode_lama", "kode_usulan", "pt", "kategori", "kode_kategori", "asal",
         "pemasok", "pemasok_id", "pemasok_nama", "tahun", "nomor_warna", "warna", "grade", "jumlah_roll",
         "dokumen_terbuka", "perubahan", "masalah", "keterangan")
EDIT = ("pt", "asal", "pemasok")
#: Salinan operasional SKU (spec §3) yang diperbarui per produk: (koleksi, field kode, field tautan produk).
SALINAN = (("rfid_tags", "sku", "product_id"), ("inventory_lots", "sku", "product_id"),
           ("entity_prices", "sku", "product_id"), ("customer_prices", "sku", "product_id"),
           ("supplier_items", "sku", "product_id"), ("supplier_price_lists", "sku", "product_id"),
           ("special_orders", "linked_product_sku", "linked_product_id"), ("md_specs", "product_sku", "product_id"),
           # tinjauan Task 4 — salinan hidup lain (bentuk field diperiksa): sample R&D pemenang (`color_service` menautkan
           # versi warna pemasok ke produk lewat teks SKU ini), kontrak pemasok/jasa, resep produksi (keluaran; komponen
           # `components[].sku` ditulis `_perbarui_salinan`), tarif komisi tingkat varian (potret kode sasaran).
           ("md_samples", "decision.product_sku", "decision.product_id"),
           ("supplier_contracts", "product_sku", "product_id"), ("mfg_boms", "output_sku", "output_product_id"),
           ("incentive_rates", "target_code", "product_id"))
SUMBU_DIBUANG = ("origin", "customer", "lot")   # R-4/R-14: dicatat di induk/roll, bukan varian
AKSI_AUDIT = "ganti_kode_produk"
ALASAN_AUDIT = ("P-5 — ganti kode produk lama ke format baru di tempat (product_id tetap); aturan 8 Nov \"SKU tidak "
                "diubah\" dikecualikan hanya untuk alat ini")
_ASAL_KATA = {"l": "L", "lokal": "L", "i": "I", "impor": "I", "import": "I", "x": "X"}
_KATA_ASAL = {"L": "lokal", "I": "impor"}
_INTERNAL = {"", "internal", "-"}
_PROJ_PRODUK = {"_id": 0, "id": 1, "sku": 1, "name": 1, "template_id": 1, "variant_options": 1, "variant_attrs": 1,
                "variant_key": 1, "variant_label": 1, "grade": 1, "color": 1, "color_name": 1, "color_code": 1,
                "created_at": 1, "status": 1, "superseded_by": 1, "entity_ids": 1, "entity_id": 1, "origin": 1,
                "supplier": 1, "supplier_id": 1, "category": 1, "kode_lama": 1, "ganti_kode": 1, "customer_code": 1,
                "lot_code": 1, "catalog_version": 1, "nomor_warna": 1, "archived": 1, "active": 1, "is_active": 1,
                "deleted_at": 1, "is_deleted": 1}


def _teks(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return " ".join(str(v).split())


def _baru(kode: Any) -> bool:
    return kps.urai_kode(str(kode or "")) is not None


#: P-9 — status induk/produk yang sudah diarsip/dinonaktifkan/dihapus (katalog: induk `status: archived`, produk
#: `status: inactive`); alat ganti kode MELEWATINYA.
STATUS_NONAKTIF = frozenset({"archived", "inactive", "deleted", "arsip", "nonaktif"})


def nonaktif(doc: Optional[Dict[str, Any]]) -> bool:
    """Induk/produk yang diarsip, dinonaktifkan, atau dihapus-lunak (`status` arsip/nonaktif/dihapus, `archived: True`,
    `active`/`is_active: False`, `deleted_at`, `is_deleted: True`)."""
    d = doc or {}
    return (str(d.get("status") or "").strip().casefold() in STATUS_NONAKTIF or d.get("archived") is True
            or d.get("active") is False or d.get("is_active") is False or bool(d.get("deleted_at"))
            or d.get("is_deleted") is True)


def _dilewati(doc: Optional[Dict[str, Any]]) -> bool:
    """Dilewati alat (P-9): nonaktif DAN belum pernah disentuh alat ini — artikel yang berhenti di tengah tetap dituntaskan."""
    return nonaktif(doc) and not (doc or {}).get("ganti_kode")


def _urut_waktu(d: Dict[str, Any]) -> Tuple[str, str, str]:
    return (str(d.get("created_at") or ""), str(d.get("sku") or d.get("sku_prefix") or ""), str(d.get("id") or ""))


# ─── pemuat master (hanya membaca) ────────────────────────────────────────────────────────────────────────────────────

class _Master:
    """Master PT / kategori / pemasok yang dibaca sekali per rencana."""

    def __init__(self, pts: List[Dict[str, Any]], kats: List[Dict[str, Any]], sups: List[Dict[str, Any]]) -> None:
        self.pt = {e["id"]: e for e in pts}
        self.kat = {" ".join(str(k.get("name") or "").split()).casefold(): k for k in kats if k.get("name")}
        self.sup = {s["id"]: s for s in sups}
        #: P-11 — product_id → riwayat order makloon yang langkah terakhirnya sudah diterima (terbaru dulu)
        self.makloon: Dict[str, List[Dict[str, Any]]] = {}

    def cari_pt(self, isian: str) -> List[str]:
        t = _teks(isian).casefold()
        if not t:
            return []
        if isian in self.pt:
            return [isian]
        hit = [i for i, e in self.pt.items() if str(e.get("kode_produk") or "").casefold() == t]
        return hit or [i for i, e in self.pt.items()
                       if t in (str(e.get("short_name") or "").casefold(), str(e.get("legal_name") or "").casefold())]

    def kode_pt(self, pt_id: str) -> str:
        return str((self.pt.get(pt_id) or {}).get("kode_produk") or "").strip()

    def cari_pemasok(self, isian: str, pt_id: str = "") -> List[Dict[str, Any]]:
        """Pemasok dari isian (id, kode singkat, kode SUP-…, atau nama) → SATU baris per identitas (P-10): kode singkat
        bersama / nama sama salinan pemasok grup = satu pemasok, diwakili salinan di buku PT pendaftar `pt_id` bila ada,
        selain itu id terkecil (`kode_produk_service.pilih_salinan`). Lebih dari satu = memang beberapa pemasok."""
        t = _teks(isian)
        if t.casefold() in _INTERNAL:
            return []
        if t in self.sup:
            return [self.sup[t]]
        up = t.upper()
        for field in ("kode_singkat", "code"):
            hit = [s for s in self.sup.values() if str(s.get(field) or "").strip().upper() == up]
            if hit:
                return kps.wakil_per_identitas(hit, pt_id)
        return kps.wakil_per_identitas([s for s in self.sup.values()
                                        if " ".join(str(s.get("name") or "").split()).casefold() == t.casefold()], pt_id)


async def _muat_master() -> _Master:
    pts = [e async for e in db.business_entities.find({}, {"_id": 0, "id": 1, "kode_produk": 1, "legal_name": 1,
                                                           "short_name": 1})]
    kats = [k async for k in db.product_categories.find({}, {"_id": 0, "id": 1, "name": 1, "kode2": 1})]
    sups = [s async for s in db.suppliers.find({}, {**kps._PROJ_IDENTITAS, "code": 1})]
    return _Master(pts, kats, sups)


async def _riwayat_makloon() -> Dict[str, List[Dict[str, Any]]]:
    """P-11 (R-17) — product_id hasil LANGKAH TERAKHIR order makloon → `[{mko, at, makloon_id, mitra, supplier_id}]`,
    terbaru dulu (waktu langkah terakhir diterima). Hanya order tidak batal yang langkah terakhirnya sudah `received`;
    `supplier_id` = pemasok tertaut mitra (`makloons.supplier_id`, "" = belum tertaut). Hanya membaca."""
    out: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    async for o in db.makloon_orders.find({"status": {"$ne": "cancelled"}, "steps.status": "received"},
                                          {"_id": 0, "id": 1, "mko_number": 1, "steps": 1, "updated_at": 1}):
        last = kps.langkah_terakhir(o) or {}
        if last.get("status") != "received" or not last.get("output_product_id") or not last.get("makloon_id"):
            continue
        out[last["output_product_id"]].append({"mko": o.get("mko_number") or o["id"], "makloon_id": last["makloon_id"],
                                               "at": str(last.get("received_at") or o.get("updated_at") or ""),
                                               "mitra": last.get("makloon_name") or ""})
    ids = sorted({x["makloon_id"] for v in out.values() for x in v})
    mks = {mk["id"]: mk async for mk in db.makloons.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "name": 1,
                                                                                "supplier_id": 1})}
    for v in out.values():
        for x in v:
            mk = mks.get(x["makloon_id"]) or {}
            x["mitra"] = mk.get("name") or x["mitra"] or x["makloon_id"]
            x["supplier_id"] = str(mk.get("supplier_id") or "")
        v.sort(key=lambda x: (x["at"], x["mko"]), reverse=True)
    return dict(out)


def _usulan_makloon(members: List[Dict[str, Any]], m: _Master, pt_id: str) -> Dict[str, Any]:
    """P-11 (R-17) — artikel yang variannya pernah menjadi hasil langkah terakhir order makloon: pemasok usulan = pemasok
    tertaut mitra langkah terakhir order yang DITERIMA TERAKHIR (wakil identitasnya, `pilih_salinan` dengan PT pendaftar).
    Mitra belum tertaut → info, tanpa usulan. Mitra berbeda di order lain → info (bukan masalah). → `{sup, ket}`."""
    riwayat = sorted((x for p in members for x in m.makloon.get(p["id"], [])), key=lambda x: (x["at"], x["mko"]),
                     reverse=True)
    if not riwayat:
        return {"sup": None, "ket": []}
    akhir, ket, sup = riwayat[0], [], None
    tertaut = m.sup.get(akhir["supplier_id"]) if akhir["supplier_id"] else None
    if tertaut:
        ident = kps.identitas_pemasok(tertaut)
        sup = kps.pilih_salinan([s for s in m.sup.values() if kps.identitas_pemasok(s) == ident], pt_id)
        ket.append(f"usulan dari order makloon {akhir['mko']} (mitra langkah terakhir {akhir['mitra']})")
    else:
        ket.append(f"mitra order makloon {akhir['mko']} ({akhir['mitra']}) belum tertaut ke pemasok — pemasok tidak "
                   "diusulkan; tautkan di Master Mitra Makloon")
    lain = list(dict.fromkeys(f"{x['mitra']} ({x['mko']})" for x in riwayat if x["makloon_id"] != akhir["makloon_id"]))
    if lain:
        ket.append("order makloon lain untuk artikel ini memakai mitra berbeda: " + ", ".join(lain)
                   + " — yang diusulkan mitra order terakhir")
    return {"sup": sup, "ket": ket}


async def _jumlah_roll(pids: List[str]) -> Dict[str, int]:
    from services.roll_service import PHYSICAL_ROLL_STATUSES
    if not pids:
        return {}
    rows = await db.inventory_rolls.aggregate([
        {"$match": {"product_id": {"$in": pids}, "status": {"$in": list(PHYSICAL_ROLL_STATUSES)}}},
        {"$group": {"_id": "$product_id", "n": {"$sum": 1}}}]).to_list(len(pids) + 1)
    return {r["_id"]: int(r["n"]) for r in rows}


# ─── penentu isian artikel ────────────────────────────────────────────────────────────────────────────────────────────

def _asal_varian(p: Dict[str, Any]) -> str:
    v = _ASAL_KATA.get(str(p.get("origin") or "").strip().casefold())
    if v:
        return v
    return _ASAL_KATA.get(str((p.get("variant_options") or {}).get("origin") or "").strip().casefold(), "")


def _asal_turunan(tpl: Dict[str, Any], members: List[Dict[str, Any]]) -> Tuple[str, str]:
    """(huruf asal L/I atau "", keterangan bila belum pasti). Asal induk menang; varian X dianggap belum diketahui."""
    induk = _ASAL_KATA.get(str(tpl.get("origin") or "").strip().casefold(), "")
    varian = {_asal_varian(p) for p in members} - {"", "X"}
    if induk in ("L", "I"):
        if varian <= {induk}:
            return induk, ""
        return "", f"asal induk {induk}, tetapi ada varian ber-asal {'/'.join(sorted(varian - {induk}))}"
    if len(varian) == 1:
        return "", f"asal induk belum diketahui; varian tertulis {next(iter(varian))} — pastikan"
    if varian:
        return "", f"asal varian berbeda-beda ({'/'.join(sorted(varian))})"
    return "", "asal belum diketahui (X)"


def _pt_turunan(tpl: Dict[str, Any], members: List[Dict[str, Any]], m: _Master) -> List[str]:
    if tpl.get("pt_pendaftar"):
        return [tpl["pt_pendaftar"]]
    calon: List[str] = []
    for d in [tpl] + members:
        for e in list(d.get("entity_ids") or []) + ([d["entity_id"]] if d.get("entity_id") else []):
            if e in m.pt and e not in calon:
                calon.append(e)
    return calon


def _pemasok_turunan(tpl: Dict[str, Any], m: _Master, pt_id: str = "") -> Tuple[Optional[Dict[str, Any]], str]:
    sid = str(tpl.get("supplier_id") or "").strip()
    if sid and sid in m.sup:
        return m.sup[sid], ""
    teks = _teks(tpl.get("supplier"))
    if teks.casefold() in _INTERNAL:
        return None, f"pemasok tertulis \"{teks or '-'}\""
    hit = m.cari_pemasok(teks, pt_id)
    if len(hit) == 1:
        return hit[0], ""
    return None, (f"pemasok \"{teks}\" cocok ke {len(hit)} pemasok" if hit else f"pemasok \"{teks}\" tidak ada di master")


def _tampil_pemasok(sup: Optional[Dict[str, Any]], mentah: str) -> str:
    if not sup:
        return mentah
    return str(sup.get("kode_singkat") or "").strip() or str(sup.get("code") or "") or sup["id"]


def _grade(p: Dict[str, Any]) -> str:
    g = str(p.get("grade") or (p.get("variant_attrs") or {}).get("grade") or "A").strip().upper()
    return "" if g in ("", "A") else g


def _tahun(tpl: Dict[str, Any], members: List[Dict[str, Any]]) -> Tuple[str, Any]:
    """(YY, tanggal pemesanan nomor) — tahun induk dibuat (WIB); tanpa tanggal sah → varian tertua → hari ini."""
    for cand in [tpl.get("created_at")] + sorted(str(p.get("created_at") or "") for p in members):
        if not cand:
            continue
        try:
            return tanggal_buku(cand)[2:4], cand
        except (ValueError, TypeError):
            continue
    return tanggal_buku()[2:4], None


# ─── rencana ──────────────────────────────────────────────────────────────────────────────────────────────────────────

def _isian_induk(isian: Optional[Dict[str, Any]], tid: str) -> Dict[str, str]:
    return ((isian or {}).get("induk") or {}).get(tid) or {}


async def _susun_artikel(tpl: Dict[str, Any], members: List[Dict[str, Any]], m: _Master,
                         isian: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Satu artikel (induk + varian yang perlu diganti kodenya) → isian kode, masalah, nomor warna. Hanya membaca."""
    tid = tpl["id"]
    lanjut = _baru(tpl.get("sku_prefix"))        # induk sudah berkode baru (berhenti di tengah) → melanjutkan
    gk = tpl.get("ganti_kode") or {}
    art: Dict[str, Any] = {"tpl": tpl, "id": tid, "lanjut": lanjut, "masalah": [], "ket": [],
                           "kode_lama": (gk.get("kode_lama") if lanjut else tpl.get("sku_prefix")) or "",
                           "kode_artikel": tpl["sku_prefix"] if lanjut else ""}

    def masalah(kode: str, ket: str = "") -> None:
        if kode not in art["masalah"]:
            art["masalah"].append(kode)
        if ket:
            art["ket"].append(ket)

    if lanjut:
        _isian_lanjut(art, tpl, m)
        _susun_varian(art, members)
        return art
    own = _isian_induk(isian, tid)
    # PT pendaftar (R-3)
    derived_pt = _pt_turunan(tpl, members, m)
    art["pt_turunan"] = derived_pt[0] if len(derived_pt) == 1 else ""
    if own.get("pt"):
        calon = m.cari_pt(own["pt"])
        if len(calon) != 1:
            masalah("PT_RAGU", f"PT \"{own['pt']}\" tidak dikenal")
    else:
        calon = derived_pt
        if len(calon) != 1:
            masalah("PT_RAGU", ("tercatat di PT " + "/".join(m.kode_pt(c) or c for c in calon)) if calon
                    else "PT pendaftar tidak tercatat")
    art["pt_id"] = calon[0] if len(calon) == 1 else ""
    if art["pt_id"] and not m.kode_pt(art["pt_id"]):
        e = m.pt.get(art["pt_id"]) or {}
        masalah("KODE_PT_BELUM", f"PT {e.get('legal_name') or e.get('short_name') or art['pt_id']} belum punya kode produk")
    # kategori
    kat_nama = " ".join(str(tpl.get("category") or "").split())
    kat = m.kat.get(kat_nama.casefold())
    art["kat_nama"] = (kat or {}).get("name") or kat_nama
    art["kat"] = str((kat or {}).get("kode2") or "").strip()
    if not kat_nama or not kat or not art["kat"]:
        masalah("KODE_KATEGORI_BELUM", f"kategori \"{kat_nama or '-'}\" " + (
            "belum punya kode 2 huruf" if kat else "tidak ada di master"))
    # asal
    asal_turunan, asal_ket = _asal_turunan(tpl, members)
    art["asal_turunan"] = asal_turunan
    if own.get("asal"):
        art["asal"] = _ASAL_KATA.get(own["asal"].casefold(), "")
        if art["asal"] not in ("L", "I"):
            art["asal"] = ""
            masalah("ASAL_X", f"asal \"{own['asal']}\" bukan L/I")
    else:
        art["asal"] = asal_turunan
        if not asal_turunan:
            masalah("ASAL_X", asal_ket)
    # pemasok (R-7: "Internal" = belum)
    sup_turunan, sup_ket = _pemasok_turunan(tpl, m, art["pt_id"])
    usulan = _usulan_makloon(members, m, art["pt_id"])   # P-11 — barang hasil makloon: mitra langkah terakhir
    art["ket"] += usulan["ket"]
    if usulan["sup"]:
        sup_turunan, sup_ket = usulan["sup"], ""
    art["sup_turunan"] = (sup_turunan or {}).get("id", "")
    art["sup_mentah"] = _teks(tpl.get("supplier"))
    if own.get("pemasok") and own["pemasok"].casefold() not in _INTERNAL:
        hit = m.cari_pemasok(own["pemasok"], art["pt_id"])
        sup = hit[0] if len(hit) == 1 else None
        if not sup:
            masalah("PEMASOK_BELUM", f"pemasok \"{own['pemasok']}\" " + (
                f"cocok ke {len(hit)} pemasok" if hit else "tidak ada di master"))
    else:
        sup = sup_turunan
        if not sup:
            masalah("PEMASOK_BELUM", sup_ket)
    art["sup"] = sup
    if sup and not str(sup.get("kode_singkat") or "").strip():
        masalah("KODE_PEMASOK_BELUM", f"pemasok {sup.get('name') or sup['id']} belum punya kode singkat")
    art["yy"], art["tanggal"] = _tahun(tpl, members)
    art["perubahan"] = _perubahan(tpl, art, m)
    # Isian baris varian: varian selalu mengikuti induk. Nilai yang sama dengan isian induk ATAU usulan sistem (berkas
    # yang tidak diedit) diterima; nilai lain = pemilik mengedit baris varian → artikel ditunda (tidak ditebak).
    sah = {   # kolom → (teks tampil yang sah, id yang sah, pencari id dari isian)
        "pt": ({m.kode_pt(i).casefold() for i in (art["pt_id"], art["pt_turunan"]) if i and m.kode_pt(i)},
               {i for i in (art["pt_id"], art["pt_turunan"]) if i}, m.cari_pt),
        "asal": ({x.casefold() for x in (art["asal"], asal_turunan) if x}, {art["asal"], asal_turunan} - {""},
                 lambda t: [_ASAL_KATA.get(t.casefold(), "")]),
        "pemasok": ({_tampil_pemasok(s, art["sup_mentah"]).casefold() for s in (sup, sup_turunan)},
                    {x for x in ((sup or {}).get("id"), art["sup_turunan"]) if x},
                    lambda t: [s["id"] for s in m.cari_pemasok(t, art["pt_id"])]),
    }
    for p in members:
        vi = ((isian or {}).get("varian") or {}).get(p["id"]) or {}
        beda = []
        for f, (teks_sah, id_sah, cari) in sah.items():
            t = vi.get(f) or ""
            if t and t.casefold() not in teks_sah and not set(cari(t)) & id_sah:
                beda.append(f)
        if beda:
            masalah("ISIAN_BEDA_INDUK", f"{p.get('sku')}: {'/'.join(beda)} beda dengan baris induk")
    _susun_varian(art, members)
    return art


def _tandai(art: Dict[str, Any], v: Dict[str, Any], kode: str, ket: str) -> None:
    for d in (art, v):
        if kode not in d["masalah"]:
            d["masalah"].append(kode)
    v["ket"].append(ket)
    art["ket"].append(f"{v['p'].get('sku')}: {ket}")


def _cek_kombinasi(art: Dict[str, Any], semua: List[Dict[str, Any]]) -> None:
    """Indeks `catalog_combination_v2` (template_id, variant_key; catalog_version 2): kunci kombinasi baru varian yang akan
    diganti tidak boleh sama dengan produk lain induk ini yang TIDAK ikut diganti (mis. sudah digantikan)."""
    ganti = {v["p"]["id"]: v for v in art["varian"] if not v["sudah"]}
    lain = {p.get("variant_key"): p for p in semua if p["id"] not in ganti and p.get("variant_key")
            and p.get("catalog_version") == 2}
    for v in ganti.values():
        kunci = (v.get("varian_baru") or {}).get("variant_key") or v["p"].get("variant_key")
        p = lain.get(kunci) if kunci else None
        if p:
            _tandai(art, v, "BENTROK_DIGANTIKAN", f"kombinasi warna/grade sama dengan {p.get('sku')}"
                    + (" (sudah digantikan)" if p.get("superseded_by") else ""))


def _cek_kode_lama(artikel: List[Dict[str, Any]], prods: List[Dict[str, Any]]) -> None:
    """Indeks unik `uq_kode_lama`: kode lama varian yang akan diganti (HURUF BESAR) tidak boleh sama dengan kode lama
    produk lain — termasuk SKU lama yang hanya beda huruf besar/kecil — atau kode lama yang sudah tersimpan."""
    ada: Dict[str, str] = {}
    for p in prods:
        for k in p.get("kode_lama") or []:
            ada.setdefault(str(k).strip().upper(), p["id"])
    calon: Dict[str, List[Tuple[Dict[str, Any], Dict[str, Any]]]] = defaultdict(list)
    for a in artikel:
        for v in a["varian"]:
            if not v["sudah"] and v["kode_lama"]:
                calon[v["kode_lama"].strip().upper()].append((a, v))
    for k, daftar in calon.items():
        pemilik = ada.get(k)
        if len(daftar) < 2 and not (pemilik and pemilik != daftar[0][1]["p"]["id"]):
            continue
        skus = ", ".join(v["p"].get("sku") or "" for _, v in daftar)
        for a, v in daftar:
            _tandai(a, v, "KODE_LAMA_GANDA", f"kode lama {k} kembar ({skus}" + (", sudah dimiliki produk lain)"
                                                                                  if pemilik else ")"))


def _beda(lama: Any, baru: Any) -> bool:
    return str(lama if lama is not None else "") != str(baru if baru is not None else "")


def _perubahan(tpl: Dict[str, Any], art: Dict[str, Any], m: _Master) -> List[str]:
    """Isian induk SELAIN kode yang akan ditulis ulang saat diterapkan — tampil eksplisit di kolom `perubahan` (tidak
    diam-diam): teks kategori (diseragamkan ke nama master), PT pendaftar, asal, pemasok."""
    out = []
    if art.get("kat") and _beda(tpl.get("category"), art["kat_nama"]):
        out.append(f"kategori \"{tpl.get('category') or ''}\" → \"{art['kat_nama']}\"")
    if art.get("pt_id") and _beda(tpl.get("pt_pendaftar"), art["pt_id"]):
        out.append(f"PT pendaftar → {m.kode_pt(art['pt_id']) or art['pt_id']}")
    if art.get("asal") in _KATA_ASAL and _beda(tpl.get("origin"), _KATA_ASAL[art["asal"]]):
        out.append(f"asal \"{tpl.get('origin') or ''}\" → \"{_KATA_ASAL[art['asal']]}\"")
    sup = art.get("sup") or {}
    if sup.get("id") and (_beda(tpl.get("supplier_id"), sup["id"]) or _beda(tpl.get("supplier"), sup.get("name"))):
        out.append(f"pemasok \"{tpl.get('supplier') or ''}\" → \"{sup.get('name') or sup['id']}\"")
    return out


def _perubahan_varian(art: Dict[str, Any], v: Dict[str, Any]) -> List[str]:
    """Field varian selain kode yang ditulis ulang (warisan induk + pilihan sumbu yang dibuang) — kolom `perubahan`."""
    if v["sudah"]:
        return []
    p, out = v["p"], []
    if art.get("kat_nama") and _beda(p.get("category"), art["kat_nama"]):
        out.append(f"kategori \"{p.get('category') or ''}\" → \"{art['kat_nama']}\"")
    if art.get("asal") in _KATA_ASAL and _beda(p.get("origin"), _KATA_ASAL[art["asal"]]):
        out.append(f"asal \"{p.get('origin') or ''}\" → \"{_KATA_ASAL[art['asal']]}\"")
    sup = art.get("sup") or {}
    if sup.get("id") and (_beda(p.get("supplier_id"), sup["id"]) or _beda(p.get("supplier"), sup.get("name"))):
        out.append(f"pemasok \"{p.get('supplier') or ''}\" → \"{sup.get('name') or sup['id']}\"")
    buang = sorted(set(p.get("variant_options") or {}) - set((v.get("varian_baru") or {}).get("variant_options")
                                                              or p.get("variant_options") or {}))
    if buang:
        out.append("pilihan varian dibuang: " + ", ".join(buang))
    return out


def _isian_lanjut(art: Dict[str, Any], tpl: Dict[str, Any], m: _Master) -> None:
    """Artikel yang BERHENTI DI TENGAH (induk sudah berkode baru): identitas yang ditulis langkah induk (`pt_pendaftar`,
    `category`, `origin`, `supplier_id`/`supplier`) TETAP — kodenya sudah terbit. Isian berkas pemilik, pemeriksaan master,
    konsistensi asal varian (varian yang belum diganti masih membawa asal lamanya), dan pemeriksaan baris varian TIDAK
    dijalankan lagi; hanya pemeriksaan varian (nomor warna, bentrok) yang tersisa."""
    d = kps.urai_kode(tpl["sku_prefix"]) or {}
    sid = str(tpl.get("supplier_id") or "")
    art.update(pt_id=str(tpl.get("pt_pendaftar") or ""), pt_turunan=str(tpl.get("pt_pendaftar") or ""),
               kat_nama=str(tpl.get("category") or ""), kat=d.get("kat", ""), asal=d.get("asal", ""),
               asal_turunan=d.get("asal", ""), sup=m.sup.get(sid) or {"id": sid, "name": tpl.get("supplier") or ""},
               sup_turunan=sid, sup_mentah=_teks(tpl.get("supplier")), yy=d.get("yy", ""), tanggal=tpl.get("created_at"),
               perubahan=[])


def _kunci_warna(p: Dict[str, Any], ada_warna: bool) -> str:
    return str((p.get("variant_options") or {}).get("color") or "") if ada_warna else ""


def _susun_varian(art: Dict[str, Any], members: List[Dict[str, Any]]) -> None:
    """Nomor warna urut per artikel menurut urutan varian dibuat (satu nomor per warna, dipakai semua grade warna itu),
    sumbu baru (warna & grade), bentrok kode. Varian yang sudah berkode baru (berhenti di tengah) mempertahankan nomornya."""
    tpl = art["tpl"]
    axes = list(tpl.get("axes") or [])
    keys = [a.get("key") for a in axes]
    ada_warna = "color" in keys

    def masalah(kode: str, ket: str = "") -> None:
        if kode not in art["masalah"]:
            art["masalah"].append(kode)
        if ket:
            art["ket"].append(ket)

    if any(kps.kode_khusus(p.get("sku")) for p in members):
        masalah("PRODUK_KHUSUS", ", ".join(p["sku"] for p in members if kps.kode_khusus(p.get("sku"))))
    lain = [k for k in keys if k not in catalog_rules.SUMBU_KODE_BARU and k not in SUMBU_DIBUANG]
    for k in lain:
        nilai = {str((p.get("variant_options") or {}).get(k) or "") for p in members}
        if len(nilai) > 1:
            masalah("SUMBU_LAIN", f"jenis atribut \"{k}\" berisi {len(nilai)} pilihan")
    art["axes_baru"] = [a for a in axes if a.get("key") in catalog_rules.SUMBU_KODE_BARU]
    ubah_sumbu = len(art["axes_baru"]) != len(axes)
    if ubah_sumbu:
        art.setdefault("perubahan", []).append(
            "jenis atribut dibuang dari induk: " + ", ".join(a.get("key") or "" for a in axes
                                                             if a.get("key") not in catalog_rules.SUMBU_KODE_BARU))
    nomor: Dict[str, int] = {}
    # Artikel yang dilanjutkan: peta warna → nomor yang disimpan saat induk diganti kodenya, lalu nomor varian yang sudah
    # berkode baru — warna yang variannya belum sempat diganti tetap mendapat nomor yang sama dengan jalan pertama.
    for x in (tpl.get("ganti_kode") or {}).get("peta_warna") or []:
        nomor.setdefault(str(x.get("warna") or ""), int(x.get("nomor") or 0))
    for p in members:
        d = kps.urai_kode(p.get("sku") or "")
        if d and d["warna"]:
            nomor.setdefault(_kunci_warna(p, ada_warna), int(d["warna"]))
    akhir = max([int(tpl.get("nomor_warna_terakhir") or 0)] + list(nomor.values()))
    varian = []
    for p in sorted(members, key=_urut_waktu):
        k = _kunci_warna(p, ada_warna)
        if k not in nomor:
            akhir += 1
            nomor[k] = akhir
        v: Dict[str, Any] = {"p": p, "nomor": nomor[k], "grade": _grade(p), "sudah": _baru(p.get("sku")),
                             "kode_lama": ((p.get("ganti_kode") or {}).get("kode_lama") if _baru(p.get("sku"))
                                           else p.get("sku")) or "", "masalah": [], "ket": []}
        if v["grade"] and not re.fullmatch(r"[A-Z0-9]{1,3}", v["grade"]):
            v["masalah"].append("GRADE_TIDAK_SAH")
            v["ket"].append(f"grade \"{v['grade']}\"")
        sisa = set(p.get("variant_options") or {}) - set(catalog_rules.SUMBU_KODE_BARU)
        if (ubah_sumbu or sisa) and not v["sudah"]:   # pilihan varian hanya warna & grade, kunci kombinasi dihitung ulang
            q = copy.deepcopy(p)
            q["variant_options"] = {a: c for a, c in (p.get("variant_options") or {}).items() if a in catalog_rules.SUMBU_KODE_BARU}
            q["variant_attrs"] = {a: c for a, c in (p.get("variant_attrs") or {}).items() if a in catalog_rules.SUMBU_KODE_BARU}
            try:
                catalog_rules.combination({**tpl, "axes": art["axes_baru"]}, q)
                v["varian_baru"] = {f: q[f] for f in ("variant_options", "variant_attrs", "variant_key", "variant_label")}
            except ValueError as exc:
                v["masalah"].append("VARIAN_TIDAK_COCOK")
                v["ket"].append(str(exc))
        varian.append(v)
    art["nomor_warna_terakhir"] = akhir
    art["peta_warna"] = [{"warna": k, "nomor": n} for k, n in sorted(nomor.items(), key=lambda x: x[1])]
    kelompok: Dict[Tuple[int, str], List[Dict[str, Any]]] = defaultdict(list)
    for v in varian:
        kelompok[(v["nomor"], v["grade"])].append(v)
    for (_n, _g), vs in kelompok.items():
        if len(vs) < 2:
            continue
        beda: Set[str] = set()
        for a in vs:
            for b in vs:
                oa, ob = a["p"].get("variant_options") or {}, b["p"].get("variant_options") or {}
                beda |= {k for k in set(oa) | set(ob) if k not in catalog_rules.SUMBU_KODE_BARU and oa.get(k) != ob.get(k)}
                for f, k in (("customer_code", "customer"), ("lot_code", "lot")):
                    if str(a["p"].get(f) or "") != str(b["p"].get(f) or ""):
                        beda.add(k)
        kode = []
        if beda & {"customer", "lot"}:
            kode.append("BENTROK_CUSTOMER_LOT")
        if "origin" in beda:
            kode.append("ASAL_X")
        if beda - {"customer", "lot", "origin"}:
            kode.append("SUMBU_LAIN")
        kode = kode or ["BENTROK_KODE"]
        skus = ", ".join(v["p"].get("sku") or v["p"]["id"] for v in vs)
        for v in vs:
            for k in kode:
                if k not in v["masalah"]:
                    v["masalah"].append(k)
            v["ket"].append(f"kode baru sama dengan {skus}")
        for k in kode:
            masalah(k, f"varian bentrok: {skus}")
    for v in varian:
        for k in v["masalah"]:
            masalah(k)
    art["varian"] = varian


#: Pengganti segmen kode yang belum diketahui di kode USULAN (artikel bermasalah) — supaya bentuk kodenya tetap terlihat.
TANDA_BELUM = {"pt": "??", "kat": "??", "asal": "?", "sup": "???", "urut": "??????"}


def _bagian(art: Dict[str, Any], m: _Master) -> Dict[str, str]:
    """Segmen kode artikel; segmen yang belum diketahui = "" (diganti `TANDA_BELUM` di kode usulan)."""
    sup = art.get("sup") or {}
    return {"pt": m.kode_pt(art.get("pt_id") or ""), "kat": art.get("kat") or "", "yy": art.get("yy") or "",
            "asal": art.get("asal") or "", "sup": str(sup.get("kode_singkat") or "").strip()}


async def _usulkan_nomor(artikel: List[Dict[str, Any]], m: _Master) -> None:
    """Kode artikel USULAN per (PT, kategori, tahun): nomor terakhir penghitung (DIBACA, tidak dipesan) + 1, 2, … menurut
    urutan terapkan (artikel tanpa masalah dulu, urut induk dibuat); artikel bermasalah sesudahnya. Segmen yang belum
    diketahui tampil `?` (PT/kategori belum diketahui → nomor urut juga `??????`)."""
    grup: Dict[Tuple[str, str, str], List[Dict[str, Any]]] = defaultdict(list)
    for a in artikel:
        if a["lanjut"]:
            continue
        b = a["bagian"] = _bagian(a, m)
        a["kode_lengkap"] = all(b.values())
        if b["pt"] and b["kat"]:
            grup[(a["pt_id"], b["kat"], b["yy"])].append(a)
        else:
            a["kode_artikel"] = _rakit_usulan(b, None)
    for (pt_id, _k, _y), anggota in grup.items():
        n = await kps.urut_terakhir(pt_id, anggota[0]["bagian"])
        for a in sorted(anggota, key=lambda x: (bool(x["masalah"]), _urut_waktu(x["tpl"]))):
            n += 1
            a["kode_artikel"] = _rakit_usulan(a["bagian"], n)


def _rakit_usulan(b: Dict[str, str], urut: Optional[int]) -> str:
    if all(b.values()) and urut is not None and urut <= kps.URUT_MAKS:
        return kps.rakit_artikel(b, urut)
    s = {k: b.get(k) or TANDA_BELUM.get(k, "") for k in ("pt", "kat", "asal", "sup")}
    nomor = f"{urut:06d}" if urut is not None else TANDA_BELUM["urut"]
    return kps.rakit_segmen({**s, "yy": b.get("yy") or "??", "urut": nomor})


def _usulan_varian(art: Dict[str, Any], v: Dict[str, Any]) -> str:
    """Kode varian usulan: penyusun kode (`kode_varian`) bila kode artikel lengkap; selain itu rakitan apa adanya."""
    kode = art.get("kode_artikel") or ""
    if not kode:
        return ""
    if kps.urai_kode(kode):
        try:
            return kps.kode_varian(kode, v["nomor"], v["grade"] or "A")
        except ValueError:
            pass
    return f"{kode}-{v['nomor']:03d}-{v['grade'] or kps.GRADE_BAWAAN}"   # P-14: selalu berakhiran grade


async def susun_rencana(isian: Optional[Dict[str, Any]] = None,
                        induk_ids: Optional[Set[str]] = None) -> Dict[str, Any]:
    """Rencana ganti kode — HANYA MEMBACA. `isian` = isian pemilik dari berkas (`baca_rencana`); `induk_ids` membatasi
    artikel (terapkan: hanya induk di berkas). → `{artikel, baris, ringkasan}`."""
    m = await _muat_master()
    m.makloon = await _riwayat_makloon()
    tpls = [t async for t in db.product_templates.find({}, {"_id": 0})]
    prods = [p async for p in db.products.find({}, _PROJ_PRODUK)]
    per_induk: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for p in prods:
        per_induk[str(p.get("template_id") or "")].append(p)
    ring: Dict[str, Any] = {"induk_semua": len(tpls), "produk_semua": len(prods), "khusus_dilewati": 0,
                            "sudah_kode_baru": 0, "digantikan_dilewati": 0, "nonaktif_dilewati": 0,
                            "varian_nonaktif_dilewati": 0}
    dilewati_nonaktif: List[Dict[str, Any]] = []
    artikel: List[Dict[str, Any]] = []
    tpl_ids = set()
    for tpl in sorted(tpls, key=_urut_waktu):
        tpl_ids.add(tpl["id"])
        if induk_ids is not None and tpl["id"] not in induk_ids:
            continue
        semua = per_induk.get(tpl["id"], [])
        if kps.kode_khusus(tpl.get("sku_prefix")):
            ring["khusus_dilewati"] += 1
            continue
        hidup = [p for p in semua if not p.get("superseded_by")]
        ring["digantikan_dilewati"] += len(semua) - len(hidup)
        # P-9 — induk diarsip, atau induk yang SEMUA variannya nonaktif, dilewati utuh; varian nonaktif dilewati sendiri.
        aktif = [p for p in hidup if not _dilewati(p)]
        if _dilewati(tpl) or (hidup and not aktif):
            ring["nonaktif_dilewati"] += 1
            ring["varian_nonaktif_dilewati"] += len(hidup)
            dilewati_nonaktif.append({"jenis": "induk", "id": tpl["id"], "kode": tpl.get("sku_prefix") or ""})
            continue
        ring["varian_nonaktif_dilewati"] += len(hidup) - len(aktif)
        dilewati_nonaktif += [{"jenis": "varian", "id": p["id"], "kode": p.get("sku") or ""} for p in hidup
                              if _dilewati(p)]
        hidup = aktif
        belum = [p for p in hidup if not _baru(p.get("sku")) or (p.get("ganti_kode") or {}).get("selesai") is False]
        induk_belum = not _baru(tpl.get("sku_prefix")) or (tpl.get("ganti_kode") or {}).get("selesai") is False
        if not belum and not induk_belum:
            ring["sudah_kode_baru"] += 1
            continue
        if _baru(tpl.get("sku_prefix")) and not tpl.get("ganti_kode"):
            ring["sudah_kode_baru"] += 1   # induk berkode baru dari penyusun kode (bukan hasil alat ini)
            continue
        art = await _susun_artikel(tpl, hidup, m, isian)
        art["varian"] = [v for v in art["varian"] if not v["sudah"] or (v["p"].get("ganti_kode") or {}).get("selesai") is False]
        _cek_kombinasi(art, semua)
        artikel.append(art)
    yatim = [p for p in prods if str(p.get("template_id") or "") not in tpl_ids and not p.get("superseded_by")
             and not kps.kode_khusus(p.get("sku")) and not _baru(p.get("sku"))]
    if induk_ids is not None:
        yatim = []
    ring["varian_nonaktif_dilewati"] += sum(1 for p in yatim if _dilewati(p))
    yatim = [p for p in yatim if not _dilewati(p)]
    _cek_kode_lama(artikel, prods)
    await _usulkan_nomor(artikel, m)
    pids = [v["p"]["id"] for a in artikel for v in a["varian"]] + [p["id"] for p in yatim]
    from services import master_cleanup_refs as refs
    roll = await _jumlah_roll(pids)
    dok = (await refs.open_docs_by_product(pids))["by_product"] if pids else {}
    baris = _baris(artikel, yatim, m, roll, dok)
    per_masalah: Dict[str, int] = defaultdict(int)
    for a in artikel:
        for k in a["masalah"]:
            per_masalah[k] += 1
    ring.update({"induk_rencana": len(artikel), "varian_rencana": sum(len(a["varian"]) for a in artikel),
                 "induk_siap": sum(1 for a in artikel if not a["masalah"]),
                 "induk_bermasalah": sum(1 for a in artikel if a["masalah"]), "tanpa_induk": len(yatim),
                 "masalah_per_kode": dict(sorted(per_masalah.items()))})
    return {"artikel": artikel, "baris": baris, "ringkasan": ring, "nonaktif": dilewati_nonaktif,
            "pt_kode": sorted({m.kode_pt(i) for i in m.pt if m.kode_pt(i)})}


def _baris(artikel: List[Dict[str, Any]], yatim: List[Dict[str, Any]], m: _Master, roll: Dict[str, int],
           dok: Dict[str, List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    from services import master_cleanup_refs as refs
    out: List[Dict[str, Any]] = []
    for a in artikel:
        tpl, sup = a["tpl"], a.get("sup")
        umum = {"pt": m.kode_pt(a["pt_id"]) if a["pt_id"] else "", "kategori": a["kat_nama"],
                "kode_kategori": a["kat"], "asal": a["asal"],
                "pemasok": _tampil_pemasok(sup, a["sup_mentah"]), "pemasok_id": (sup or {}).get("id", ""),
                "pemasok_nama": (sup or {}).get("name", "") or a["sup_mentah"], "tahun": a["yy"]}
        n_dok = sum(len(dok.get(v["p"]["id"], [])) for v in a["varian"])
        out.append({**umum, "jenis": "induk", "id": a["id"], "induk_id": a["id"], "nama": tpl.get("name", ""),
                    "kode_lama": a["kode_lama"], "kode_usulan": a["kode_artikel"], "nomor_warna": "", "warna": "",
                    "grade": "", "jumlah_roll": sum(roll.get(v["p"]["id"], 0) for v in a["varian"]),
                    "dokumen_terbuka": f"{n_dok} dokumen terbuka (info, tidak memblokir)" if n_dok else "",
                    "perubahan": " · ".join(a.get("perubahan") or []),
                    "masalah": ", ".join(a["masalah"]),
                    "keterangan": " · ".join(dict.fromkeys(
                        a["ket"] + (["melanjutkan ganti kode yang berhenti di tengah"] if a["lanjut"] else [])
                        + (["kode usulan belum lengkap (? = belum diketahui)"]
                           if not a["lanjut"] and not a.get("kode_lengkap") else [])))})
        for v in sorted(a["varian"], key=lambda x: (x["nomor"], x["grade"], _urut_waktu(x["p"]))):
            p = v["p"]
            kode = p["sku"] if v["sudah"] else _usulan_varian(a, v)
            warna = (p.get("variant_attrs") or {}).get("color") or p.get("color") or ""
            if p.get("color_code") and str(p["color_code"]) not in str(warna):
                warna = f"{warna} ({p['color_code']})".strip()
            out.append({**umum, "jenis": "varian", "id": p["id"], "induk_id": a["id"], "nama": p.get("name", ""),
                        "kode_lama": v["kode_lama"], "kode_usulan": kode, "nomor_warna": f"{v['nomor']:03d}",
                        "warna": warna, "grade": v["grade"] or "A", "jumlah_roll": roll.get(p["id"], 0),
                        "dokumen_terbuka": refs.docs_text(dok.get(p["id"], [])),
                        "perubahan": " · ".join(_perubahan_varian(a, v)),
                        "masalah": ", ".join(v["masalah"]),
                        "keterangan": " · ".join(v["ket"] + (["artikel induknya bermasalah — ikut ditunda"]
                                                             if a["masalah"] and not v["masalah"] else []))})
    for p in yatim:
        out.append({"jenis": "varian", "id": p["id"], "induk_id": "", "nama": p.get("name", ""), "kode_lama": p.get("sku", ""),
                    "kode_usulan": "", "pt": "", "kategori": p.get("category", ""), "kode_kategori": "", "asal": "",
                    "pemasok": _teks(p.get("supplier")), "pemasok_id": "", "pemasok_nama": "", "tahun": "",
                    "nomor_warna": "", "warna": p.get("color") or "", "grade": p.get("grade") or "",
                    "jumlah_roll": roll.get(p["id"], 0), "dokumen_terbuka": refs.docs_text(dok.get(p["id"], [])),
                    "masalah": "TANPA_INDUK", "keterangan": MASALAH["TANPA_INDUK"][0]})
    return [{k: r.get(k, "") for k in KOLOM} for r in out]


# ─── berkas rencana (xlsx + json) ─────────────────────────────────────────────────────────────────────────────────────
LEBAR_KOLOM = {"jenis": 8, "id": 22, "induk_id": 22, "nama": 34, "kode_lama": 28, "kode_usulan": 28, "pt": 6,
               "kategori": 14, "kode_kategori": 8, "asal": 6, "pemasok": 12, "pemasok_id": 18, "pemasok_nama": 24,
               "tahun": 7, "nomor_warna": 8, "warna": 20, "grade": 7, "jumlah_roll": 8, "dokumen_terbuka": 36,
               "perubahan": 44, "masalah": 30, "keterangan": 60}


def _petunjuk(ringkasan: Dict[str, Any], database: str) -> List[List[str]]:
    r = ringkasan
    baris = [
        ["RENCANA GANTI KODE PRODUK LAMA → FORMAT BARU (KF-WV26000001-L-ABC-002-A)"],
        [f"Dibuat {datetime.now(timezone.utc).isoformat(timespec='seconds')} dari database {database}. Rencana TIDAK "
         "mengubah data apa pun; nomor urut di kolom kode_usulan masih USULAN (dipesan saat diterapkan, bisa bergeser). "
         "Tanda ? = bagian kode yang belum diketahui (lihat kolom masalah)."],
        [""],
        ["KOLOM YANG BOLEH DIEDIT (berwarna kuning) — hanya di baris jenis = induk; varian selalu mengikuti induknya:"],
        ["pt", "Kode PT pendaftar artikel: KF (Kanda Fabric), ST (Sukacita), CS (Cipta Sandang). Kosong = pakai usulan "
               "sistem."],
        ["asal", "L = lokal, I = impor. Kosong = pakai usulan sistem."],
        ["pemasok", "Kode singkat pemasok (mis. ABC; boleh juga kode SUP-… dari master). \"Internal\" belum boleh: barang "
                    "buatan sendiri memakai pemasok PT sendiri (salinan pemasok grup, mis. Kanda Fabric — satu kode "
                    "singkat bersama di semua PT); barang makloon memakai pemasok tertaut mitra makloon langkah terakhir "
                    "(diusulkan otomatis dari order makloon terakhir — lihat keterangan)."],
        ["", "Kolom lain hanya bacaan. Jangan ubah kolom id/induk_id. Hapus baris induk untuk MENUNDA satu artikel "
             "(seluruh variannya ikut ditunda)."],
        ["", "Induk yang diarsip dan produk yang dinonaktifkan/dihapus TIDAK ikut rencana maupun terapkan (P-9) — induk yang "
             "semua variannya nonaktif juga dilewati."],
        [""],
        ["SESUDAH DIEDIT", "Simpan berkas ini (tetap .xlsx), lalu admin menjalankan --terapkan --rencana <berkas> "
                           "--backup-ok SESUDAH backup (atas perintah pemilik). Saat diterapkan semua diperiksa ulang: "
                           "hanya artikel TANPA masalah yang diganti kodenya; artikel bermasalah dilewati utuh."],
        ["", "Yang terjadi pada artikel yang diterapkan: kode diganti di tempat (stok, roll, harga, dokumen, tag RFID tetap "
             "tertaut), kode lama tetap bisa dicari, label roll masuk daftar Cetak & Verifikasi untuk dicetak ulang, "
             "dokumen lama tetap mencetak kode lama."],
        [""],
        ["ARTI KOLOM masalah", "Arti", "Cara menyelesaikan"],
    ]
    baris += [[k, arti, cara] for k, (arti, cara) in MASALAH.items()]
    baris += [[""], ["RINGKASAN"],
              ["Induk direncanakan", str(r.get("induk_rencana", 0))], ["Varian direncanakan", str(r.get("varian_rencana", 0))],
              ["Induk siap (tanpa masalah)", str(r.get("induk_siap", 0))],
              ["Induk bermasalah", str(r.get("induk_bermasalah", 0))], ["Produk tanpa induk", str(r.get("tanpa_induk", 0))],
              ["Induk khusus MTO-/BSK- (tidak diganti)", str(r.get("khusus_dilewati", 0))],
              ["Induk sudah berkode baru", str(r.get("sudah_kode_baru", 0))],
              ["Produk sudah digantikan (tidak diganti)", str(r.get("digantikan_dilewati", 0))],
              ["Induk diarsip / semua varian nonaktif (dilewati)", str(r.get("nonaktif_dilewati", 0))],
              ["Varian nonaktif / dihapus (dilewati)", str(r.get("varian_nonaktif_dilewati", 0))]]
    baris += [[f"Masalah {k}", str(n)] for k, n in (r.get("masalah_per_kode") or {}).items()]
    return baris


def tulis_xlsx(path: Path, baris: List[Dict[str, Any]], ringkasan: Dict[str, Any], database: str,
               pt_kode: List[str]) -> None:
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation
    huruf, tebal = Font(name="Arial", size=10), Font(name="Arial", size=10, bold=True)
    kepala, kuning = PatternFill("solid", fgColor="D9E2F3"), PatternFill("solid", fgColor="FFF4C2")
    bermasalah = PatternFill("solid", fgColor="FDE2E1")
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Rencana"
    for j, c in enumerate(KOLOM, 1):
        cell = ws.cell(row=1, column=j, value=c)
        cell.font, cell.fill = tebal, (kuning if c in EDIT else kepala)
        ws.column_dimensions[cell.column_letter].width = LEBAR_KOLOM.get(c, 12)
    for i, r in enumerate(baris, 2):
        for j, c in enumerate(KOLOM, 1):
            v = r.get(c, "")
            cell = ws.cell(row=i, column=j, value=v)
            if isinstance(v, str) and v.startswith(("=", "+", "-", "@")):
                cell.data_type = "s"          # anti formula injection: teks tetap teks
            cell.font = tebal if r.get("jenis") == "induk" and c in ("jenis", "nama", "kode_usulan") else huruf
            if c in EDIT:
                cell.fill = kuning
            elif c == "masalah" and v:
                cell.fill = bermasalah
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    akhir = max(len(baris) + 1, 2)
    kol = {c: ws.cell(row=1, column=KOLOM.index(c) + 1).column_letter for c in EDIT}
    dv = DataValidation(type="list", formula1='"L,I"', allow_blank=True, errorTitle="Asal tidak dikenal",
                        error="Isi L (lokal) atau I (impor).")
    ws.add_data_validation(dv)
    dv.add(f"{kol['asal']}2:{kol['asal']}{akhir}")
    if pt_kode:
        dvp = DataValidation(type="list", formula1='"' + ",".join(pt_kode) + '"', allow_blank=True,
                             errorTitle="PT tidak dikenal", error="Isi kode PT: " + ", ".join(pt_kode))
        ws.add_data_validation(dvp)
        dvp.add(f"{kol['pt']}2:{kol['pt']}{akhir}")
    info = wb.create_sheet("Petunjuk")
    for w, lebar in zip("ABC", (26, 90, 70)):
        info.column_dimensions[w].width = lebar
    for i, isi in enumerate(_petunjuk(ringkasan, database), 1):
        for j, v in enumerate(isi, 1):
            cell = info.cell(row=i, column=j, value=v)
            cell.font = tebal if j == 1 and v else huruf
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    info.cell(row=1, column=1).font = Font(name="Arial", size=12, bold=True)
    wb.save(path)


async def tulis_rencana(keluaran: Path) -> Dict[str, Any]:
    """`--rencana`: susun rencana (hanya membaca database) → `rencana.xlsx` + `rencana.json` di `keluaran`."""
    r = await susun_rencana()
    keluaran = Path(keluaran)
    keluaran.mkdir(parents=True, exist_ok=True)
    doc = {"versi": 1, "dibuat": now_iso(), "database": db.name, "kolom": list(KOLOM), "kolom_edit": list(EDIT),
           "ringkasan": r["ringkasan"], "baris": r["baris"]}
    (keluaran / "rencana.json").write_text(json.dumps(doc, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    tulis_xlsx(keluaran / "rencana.xlsx", r["baris"], r["ringkasan"], db.name, r["pt_kode"])
    return {"ringkasan": r["ringkasan"], "database": db.name, "berkas": [str(keluaran / "rencana.xlsx"),
                                                                         str(keluaran / "rencana.json")]}


def baca_rencana(berkas: Any) -> Dict[str, Any]:
    """Berkas rencana (.xlsx hasil edit pemilik, atau .json) → `{induk: {id: {pt, asal, pemasok}}, varian: {id: {…,
    induk_id}}}`. Hanya kolom `jenis`, `id`, `induk_id`, dan kolom edit yang dibaca."""
    p = Path(berkas)
    if p.suffix.lower() == ".json":
        baris = json.loads(p.read_text(encoding="utf-8")).get("baris") or []
    elif p.suffix.lower() in (".xlsx", ".xlsm"):
        import openpyxl
        wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
        if "Rencana" not in wb.sheetnames:
            raise ValueError("Lembar \"Rencana\" tidak ada di berkas — pakai berkas hasil --rencana.")
        it = wb["Rencana"].iter_rows(values_only=True)
        kepala = [_teks(h) for h in next(it, [])]
        if "id" not in kepala or "jenis" not in kepala:
            raise ValueError("Kepala lembar Rencana tidak dikenali (kolom id/jenis hilang).")
        baris = [dict(zip(kepala, r)) for r in it if r and any(x not in (None, "") for x in r)]
        wb.close()
    else:
        raise ValueError("Berkas rencana harus .xlsx atau .json hasil --rencana.")
    out: Dict[str, Any] = {"induk": {}, "varian": {}}
    for b in baris:
        jenis, id_ = _teks(b.get("jenis")).casefold(), _teks(b.get("id"))
        if not id_:
            continue
        isi = {k: _teks(b.get(k)) for k in EDIT}
        if jenis == "induk":
            out["induk"][id_] = isi
        elif jenis == "varian":
            out["varian"][id_] = {**isi, "induk_id": _teks(b.get("induk_id"))}
    return out


# ─── terapkan ─────────────────────────────────────────────────────────────────────────────────────────────────────────
#: Field yang ditulis ulang di produk / induk — POTRET SEBELUM-nya disimpan (`ganti_kode.sebelum` + audit `before`) supaya
#: satu artikel bisa dibatalkan tanpa pemulihan penuh (`batalkan_artikel`).
SEBELUM_PRODUK = ("sku", "nomor_warna", "supplier_id", "supplier", "origin", "category", "variant_options",
                  "variant_attrs", "variant_key", "variant_label", "kode_lama")
SEBELUM_INDUK = ("sku_prefix", "pt_pendaftar", "category", "origin", "supplier_id", "supplier", "axes",
                 "nomor_warna_terakhir", "kode_lama")
INDEKS_WAJIB = "uq_kode_lama"


def potret_sebelum(doc: Dict[str, Any], fields: Tuple[str, ...]) -> Dict[str, Any]:
    """Nilai field `fields` sebelum diubah: `nilai` (yang ada) + `tidak_ada` (field yang belum ada — dibuang saat batal)."""
    return {"nilai": {f: copy.deepcopy(doc[f]) for f in fields if f in doc},
            "tidak_ada": [f for f in fields if f not in doc]}


def _sesudah(sebelum: Dict[str, Any], tulis: Dict[str, Any], fields: Tuple[str, ...], kode_lama: str) -> Dict[str, Any]:
    """Nilai field `fields` SESUDAH ditulis alat ini (murni): potret sebelum ditimpa isian yang ditulis + `kode_lama` hasil
    `$addToSet`. Field yang tidak ada sebelum dan tidak ditulis tetap tidak ada."""
    out = copy.deepcopy(dict(sebelum.get("nilai") or {}))
    out.update({f: copy.deepcopy(tulis[f]) for f in fields if f in tulis})
    if kode_lama and "kode_lama" in fields:
        daftar = list(out.get("kode_lama") or [])
        k = kode_lama.strip().upper()
        out["kode_lama"] = daftar + ([k] if k not in daftar else [])
    return out


def operasi_pulih(sebelum: Dict[str, Any]) -> Dict[str, Any]:
    """Update Mongo yang mengembalikan field ke `potret_sebelum` (murni)."""
    op: Dict[str, Any] = {}
    if sebelum.get("nilai"):
        op["$set"] = dict(sebelum["nilai"])
    if sebelum.get("tidak_ada"):
        op["$unset"] = {f: "" for f in sebelum["tidak_ada"]}
    return op


async def _pastikan_indeks() -> None:
    """Indeks unik `uq_kode_lama` WAJIB ada sebelum kode lama ditulis (satu kode lama = satu produk). Gagal dibuat (mis.
    data kode lama kembar) → `--terapkan` dibatalkan dengan pesan jelas SEBELUM menulis apa pun. Mode
    `KN_REQUIRED_INDEX_MODE=warn` (database tiruan uji, pola PK-14) hanya mencatat peringatan."""
    import logging
    from indexes import KODE_INDEXES, _ensure_named_indexes, required_index_mode
    spek = [x for x in KODE_INDEXES if x["name"] in (INDEKS_WAJIB, "ix_kode_label_cetak_ulang")]
    await _ensure_named_indexes(spek)
    info = (await db.products.index_information()).get(INDEKS_WAJIB) or {}
    if info.get("unique"):
        return
    pesan = (f"Indeks unik products.{INDEKS_WAJIB} tidak bisa dibuat — --terapkan dibatalkan, tidak ada yang diubah. "
             "Kemungkinan ada kode lama kembar; cari dengan: db.products.aggregate([{$unwind:\"$kode_lama\"},"
             "{$group:{_id:\"$kode_lama\",n:{$sum:1},sku:{$push:\"$sku\"}}},{$match:{n:{$gt:1}}}]). Serahkan hasilnya "
             "kepada pemilik data; jangan menghapus data sendiri.")
    if required_index_mode() == "warn":
        logging.getLogger(__name__).warning("[ganti_kode] %s (mode warn — dilanjutkan)", pesan)
        return
    raise RuntimeError(pesan)


async def _sudah_diaudit(entity_id: str, kode_baru: str, aksi: str = AKSI_AUDIT) -> bool:
    return bool(await db.audit_logs.find_one({"action": aksi, "entity_id": entity_id, "after.kode_baru": kode_baru},
                                             {"_id": 1}))


def kunci_salinan(coll: str, field: str) -> str:
    """Kunci potret/hitungan salinan TANPA titik (nama field ber-titik tidak dipakai di dokumen Mongo): `koleksi:field`,
    titik di jalur field → `/` (mis. `md_samples:decision/product_sku`)."""
    return f"{coll}:{field.replace('.', '/')}"


def urai_kunci_salinan(kunci: str) -> Tuple[str, str]:
    coll, _, field = kunci.partition(":")
    return coll, field.replace("/", ".")


KUNCI_BOM = "mfg_boms:components/sku"          # komponen resep produksi (larik, ditulis ulang per BOM)
KUNCI_ALTS = "product_templates:base_fabric_alts"   # kain dasar pengganti di induk lain (larik utuh)


def _ambil(doc: Any, jalur: str) -> Any:
    for bag in jalur.split("."):
        doc = doc.get(bag) if isinstance(doc, dict) else None
    return doc


async def _potret_salinan(pid: str, baru: str) -> Dict[str, List[Dict[str, Any]]]:
    """Nilai salinan SKU produk SEBELUM diperbarui: `{"koleksi:field": [{id, nilai}]}` + komponen BOM."""
    out: Dict[str, List[Dict[str, Any]]] = {}
    for coll, field, kunci in SALINAN:
        rows = [{"id": d.get("id"), "nilai": _ambil(d, field)}
                async for d in db[coll].find({kunci: pid, field: {"$ne": baru}}, {"_id": 0, "id": 1, field: 1})]
        if rows:
            out[kunci_salinan(coll, field)] = rows
    bom = [{"id": b["id"], "nilai": [c.get("sku") for c in b.get("components") or [] if c.get("material_product_id") == pid]}
           async for b in db.mfg_boms.find({"components.material_product_id": pid}, {"_id": 0, "id": 1, "components": 1})]
    if bom:
        out[KUNCI_BOM] = bom
    return out


async def _perbarui_salinan(pid: str, baru: str) -> Dict[str, int]:
    out = {}
    for coll, field, kunci in SALINAN:
        r = await db[coll].update_many({kunci: pid, field: {"$ne": baru}}, {"$set": {field: baru}})
        out[kunci_salinan(coll, field)] = r.modified_count
    n = 0   # komponen resep produksi (`mfg_boms.components[]` {material_product_id, sku}) — tulis ulang larik per BOM
    async for b in db.mfg_boms.find({"components.material_product_id": pid}, {"_id": 0, "id": 1, "components": 1}):
        komp = [{**c, "sku": baru} if c.get("material_product_id") == pid else c for c in b.get("components") or []]
        if komp != b.get("components"):
            await db.mfg_boms.update_one({"id": b["id"]}, {"$set": {"components": komp}})
            n += 1
    out[KUNCI_BOM] = n
    return out


_SALINAN_INDUK = (("product_templates", "base_fabric_sku_prefix", {"base_fabric_template_id": "{tid}"}),
                  ("products", "base_fabric_sku_prefix", {"base_fabric_template_id": "{tid}"}),
                  ("md_specs", "base_fabric_sku_prefix", {"base_fabric_template_id": "{tid}"}),
                  ("incentive_rates", "target_code", {"template_id": "{tid}", "product_id": {"$in": ["", None]}}))


def _saring_induk(q: Dict[str, Any], tid: str) -> Dict[str, Any]:
    return {k: (tid if v == "{tid}" else v) for k, v in q.items()}


async def _potret_salinan_induk(tid: str, kode: str) -> Dict[str, List[Dict[str, Any]]]:
    out: Dict[str, List[Dict[str, Any]]] = {}
    for coll, field, q in _SALINAN_INDUK:
        rows = [{"id": d.get("id"), "nilai": d.get(field)} async for d in db[coll].find(
            {**_saring_induk(q, tid), field: {"$ne": kode}}, {"_id": 0, "id": 1, field: 1})]
        if rows:
            out[kunci_salinan(coll, field)] = rows
    alt = [{"id": t["id"], "nilai": copy.deepcopy(t.get("base_fabric_alts"))} async for t in db.product_templates.find(
        {"base_fabric_alts.template_id": tid}, {"_id": 0, "id": 1, "base_fabric_alts": 1})]
    if alt:
        out[KUNCI_ALTS] = alt
    return out


async def _salinan_induk(tid: str, kode: str) -> Dict[str, int]:
    """`base_fabric_sku_prefix` (induk & produk yang memakai induk ini sebagai kain dasar), potret kain dasar pengganti, dan
    `incentive_rates.target_code` tarif tingkat artikel."""
    out: Dict[str, int] = {}
    for coll, field, q in _SALINAN_INDUK:
        r = await db[coll].update_many({**_saring_induk(q, tid), field: {"$ne": kode}}, {"$set": {field: kode}})
        out[kunci_salinan(coll, field)] = r.modified_count
    out[KUNCI_ALTS] = 0
    async for t in db.product_templates.find({"base_fabric_alts.template_id": tid}, {"_id": 0, "id": 1}):
        out[KUNCI_ALTS] += await _ganti_kode_alts(t["id"], tid, kode)
    return out


def _kode_alts(nilai: Any, tid: str) -> Any:
    """Kode artikel `tid` di satu daftar kain dasar pengganti; None = artikel itu tidak (lagi) di daftarnya."""
    return next((x.get("sku_prefix") for x in nilai or [] if x.get("template_id") == tid), None)


async def _ganti_kode_alts(induk_id: str, tid: str, kode: Any, hanya_dari: Any = None) -> int:
    """Kode artikel `tid` di daftar kain dasar pengganti induk `induk_id` → `kode`; pilihan lain di daftar itu tidak disentuh.
    Bersyarat pada isi daftar yang dibaca: orang yang mengubah daftarnya di saat yang sama tidak tertimpa."""
    for _ in range(5):
        alts = (await db.product_templates.find_one({"id": induk_id}, {"_id": 0, "base_fabric_alts": 1}) or {}).get("base_fabric_alts")
        if _kode_alts(alts, tid) in (None, kode) or (hanya_dari is not None and _kode_alts(alts, tid) != hanya_dari):
            return 0
        if (await db.product_templates.update_one({"id": induk_id, "base_fabric_alts": alts},
                                                  {"$set": {"base_fabric_alts": _alts_sesudah(alts, tid, kode)}})).modified_count:
            return 1
    raise RuntimeError(f"Daftar kain dasar pengganti di induk {induk_id} terus berubah. Ulangi sebentar lagi.")


async def keadaan_salinan_induk(snap: Dict[str, List[Dict[str, Any]]], tid: str, kode: str) -> List[Dict[str, Any]]:
    """Setiap salinan kode artikel `tid` dibanding potret sebelum diganti menjadi `kode` → `{salinan, id, keadaan, lama, kini}`:
      utuh     masih kode yang ditulis alat ini: boleh dikembalikan ke `lama`
      diubah   sudah diganti orang, atau tidak lagi menunjuk artikel ini: tidak boleh ditimpa
      baru     lahir sesudahnya dan memakai kode baru (tidak ada di potret)
    Satu-satunya pembanding salinan kode artikel; dipakai `--batalkan` alat ini dan alat pemasok (`varian_pemasok_migrasi`)."""
    out: List[Dict[str, Any]] = []

    async def bandingkan(kunci: str, coll: str, menunjuk: Dict[Any, Any], potret: Dict[Any, Any]) -> None:
        masih_ada = set(menunjuk) | set(await db[coll].distinct("id", {"id": {"$in": sorted(set(potret) - set(menunjuk))}}))
        for id_ in sorted(i for i in (set(potret) & masih_ada) | set(menunjuk) if i):   # yang sudah dihapus orang tidak dibahas
            kini = menunjuk.get(id_)
            if id_ in potret or kini == kode:
                out.append({"salinan": kunci, "id": id_, "lama": potret.get(id_), "kini": kini,
                            "keadaan": "baru" if id_ not in potret else "utuh" if kini == kode else "diubah"})

    for coll, field, q in _SALINAN_INDUK:
        kunci = kunci_salinan(coll, field)
        potret = {x["id"]: x.get("nilai") for x in snap.get(kunci) or [] if x.get("id")}
        menunjuk = {d.get("id"): d.get(field) async for d in db[coll].find(_saring_induk(q, tid), {"_id": 0, "id": 1, field: 1})}
        await bandingkan(kunci, coll, menunjuk, potret)
    potret = {x["id"]: _kode_alts(x.get("nilai"), tid) for x in snap.get(KUNCI_ALTS) or [] if x.get("id")}
    kini = {t["id"]: t["base_fabric_alts"] async for t in db.product_templates.find(
        {"base_fabric_alts.template_id": tid}, {"_id": 0, "id": 1, "base_fabric_alts": 1})}
    await bandingkan(KUNCI_ALTS, "product_templates", {i: _kode_alts(x, tid) for i, x in kini.items()}, potret)
    lama = {x.get("id"): x.get("nilai") for x in snap.get(KUNCI_ALTS) or []}
    for b in out:
        if b["salinan"] == KUNCI_ALTS and b["keadaan"] == "utuh":   # pilihan LAIN di daftar itu berubah sejak dipotret
            b["daftar_berubah"] = kini[b["id"]] != _alts_sesudah(lama[b["id"]], tid, kode)
    return out


async def pulihkan_salinan_induk(baris: List[Dict[str, Any]], tid: str, kode: str, kode_lama: str) -> int:
    """Salinan "utuh" (`keadaan_salinan_induk`) kembali ke nilai potretnya, yang "baru" mengikuti `kode_lama`; yang "diubah" dibiarkan.
    Bersyarat pada kodenya, jadi yang diganti orang sesudah dibandingkan pun tidak tertimpa."""
    n = 0
    for b in baris:
        if b["keadaan"] == "diubah":
            continue
        nilai = b["lama"] if b["keadaan"] == "utuh" else kode_lama
        if b["salinan"] == KUNCI_ALTS:
            n += await _ganti_kode_alts(b["id"], tid, nilai, hanya_dari=kode)
            continue
        coll, field = urai_kunci_salinan(b["salinan"])
        q = next(q for c, f, q in _SALINAN_INDUK if (c, f) == (coll, field))
        n += (await db[coll].update_one({**_saring_induk(q, tid), "id": b["id"], field: kode},
                                        {"$set": {field: nilai}} if nilai is not None else {"$unset": {field: ""}})).modified_count
    return n


def isian_berubah(doc: Dict[str, Any], sesudah: Dict[str, Any], fields: Any) -> List[str]:
    """Isian yang sudah bukan nilai tulisan alat (`sesudah`; isian yang tidak ada di sana = yang dibuang alat)."""
    return [f for f in fields if doc.get(f) != sesudah.get(f)]


async def _tandai_label(pid: str, lama: str, baru: str, batch: str) -> int:
    """Roll fisik produk ini yang berlabel (ber-tag, atau pernah dicetak labelnya) → `label_cetak_ulang` (daftar Cetak &
    Verifikasi; padam saat label berkode baru tercetak).

    KODE perbaikan M-4 — roll yang SUDAH bertanda (mis. tanda ganti grade Task 7: label tercetak = kode sebelum pindah
    varian) tetap menyimpan kode yang TERCETAK (`kode_lama` tanda itu, bukan kode produk sebelum ganti kode); tanda
    sebelumnya disimpan di `sebelum` (dipulihkan `--batalkan`, `_pulihkan_tanda_label`). Kode tercetak = kode baru →
    tanda padam. Tanda yang sudah menunjuk kode baru ini tidak disentuh (lanjut-setelah-berhenti idempoten)."""
    from services.rfid_service import PHYSICAL_STATUSES
    rolls = [r async for r in db.inventory_rolls.find(
        {"product_id": pid, "status": {"$in": list(PHYSICAL_STATUSES)}, "length_remaining": {"$gt": 0}},
        {"_id": 0, "id": 1, "rfid_tag_id": 1, "label_cetak_ulang": 1})]
    if not rolls:
        return 0
    dicetak = set(await db.roll_label_prints.distinct("roll_id", {"roll_id": {"$in": [r["id"] for r in rolls]}}))
    pilih = [r for r in rolls if (r.get("rfid_tag_id") or r["id"] in dicetak)
             and (r.get("label_cetak_ulang") or {}).get("kode_baru") != baru]
    if not pilih:
        return 0
    tanda = {"sebab": "kode_produk_diganti", "kode_lama": lama, "kode_baru": baru, "batch": batch, "at": now_iso()}
    polos = [r["id"] for r in pilih if not (r.get("label_cetak_ulang") or {}).get("kode_baru")]
    n = 0
    if polos:
        n += (await db.inventory_rolls.update_many(
            {"id": {"$in": polos}, "label_cetak_ulang.kode_baru": {"$exists": False}},
            {"$set": {"label_cetak_ulang": tanda}})).modified_count
    for r in pilih:
        ada = r.get("label_cetak_ulang") or {}
        if not ada.get("kode_baru"):
            continue
        cas = {"id": r["id"], "label_cetak_ulang.kode_baru": ada["kode_baru"]}
        tercetak = ada.get("kode_lama") or lama
        if tercetak == baru:   # label yang menempel sudah mencetak kode baru ini
            n += (await db.inventory_rolls.update_one(cas, {"$unset": {"label_cetak_ulang": ""}})).modified_count
            continue
        n += (await db.inventory_rolls.update_one(cas, {"$set": {"label_cetak_ulang": {
            **tanda, "kode_lama": tercetak, "sebelum": ada}}})).modified_count
    return n


async def _pulihkan_tanda_label(pid: str, kode_dibatalkan: str) -> int:
    """`--batalkan` — tanda label berkode `kode_dibatalkan` (hasil `_tandai_label`) padam; tanda yang tadinya ditimpa
    (`sebelum`, mis. tanda ganti grade) dikembalikan. → jumlah roll yang diubah."""
    n = 0
    async for r in db.inventory_rolls.find({"product_id": pid, "label_cetak_ulang.kode_baru": kode_dibatalkan},
                                           {"_id": 0, "id": 1, "label_cetak_ulang": 1}):
        sebelum = (r.get("label_cetak_ulang") or {}).get("sebelum")
        op = {"$set": {"label_cetak_ulang": sebelum}} if sebelum else {"$unset": {"label_cetak_ulang": ""}}
        n += (await db.inventory_rolls.update_one({"id": r["id"], "label_cetak_ulang.kode_baru": kode_dibatalkan},
                                                  op)).modified_count
    return n


async def _terapkan_varian(art: Dict[str, Any], v: Dict[str, Any], kode_artikel: str, batch: str, aktor: str) -> Dict:
    p, tpl = v["p"], art["tpl"]
    sup = art["sup"] or {}
    if v["sudah"]:   # dilanjutkan: potret sebelum yang disimpan jalan pertama
        baru, lama = p["sku"], v["kode_lama"]
        sebelum = ((p.get("ganti_kode") or {}).get("sebelum")) or {}
    else:
        lama = p["sku"]
        baru = kps.kode_varian(kode_artikel, v["nomor"], v["grade"] or "A")
        cur = await db.products.find_one({"id": p["id"], "sku": lama}, {"_id": 0}) or {}
        sebelum = {**potret_sebelum(cur, SEBELUM_PRODUK), "salinan": await _potret_salinan(p["id"], baru)}
        ubah = {"sku": baru, "nomor_warna": v["nomor"], "supplier_id": sup.get("id", ""), "supplier": sup.get("name", ""),
                "origin": _KATA_ASAL[art["asal"]], "category": art["kat_nama"], "updated_at": now_iso()}
        ubah.update(v.get("varian_baru") or {})
        # `sesudah` = nilai yang DITULIS jalan ini (untuk `batalkan_artikel`: field yang sudah diubah lagi → tolak batal)
        ubah["ganti_kode"] = {"batch": batch, "at": now_iso(), "kode_lama": lama, "selesai": False, "sebelum": sebelum,
                              "sesudah": _sesudah(sebelum, ubah, SEBELUM_PRODUK, lama)}
        res = await db.products.update_one({"id": p["id"], "sku": lama, "saga_lock": {"$exists": False}},
                                           {"$set": ubah, "$addToSet": {"kode_lama": lama.strip().upper()}})
        if not res.modified_count:
            raise RuntimeError(f"Produk {lama} berubah / sedang diproses sejak rencana — artikel dihentikan, ulangi.")
    salinan = await _perbarui_salinan(p["id"], baru)
    label = await _tandai_label(p["id"], lama, baru, batch)
    if not await _sudah_diaudit(p["id"], baru):
        from dependencies import audit
        await audit(aktor, AKSI_AUDIT, "products", p["id"],
                    {"kode_lama": lama, "kode_baru": baru, "induk_id": tpl["id"], "kode_artikel": kode_artikel,
                     "nomor_warna": v["nomor"], "batch": batch, "salinan": salinan, "label_ditandai": label},
                    reason=ALASAN_AUDIT, before=sebelum, scope_entity_id=art["pt_id"], source=AKSI_AUDIT)
    await db.products.update_one({"id": p["id"]}, {"$set": {"ganti_kode.selesai": True,
                                                            "ganti_kode.selesai_at": now_iso()}})
    return {"product_id": p["id"], "kode_lama": lama, "kode_baru": baru, "salinan": salinan, "label_ditandai": label}


async def _terapkan_artikel(art: Dict[str, Any], batch: str, aktor: str) -> Dict[str, Any]:
    from services.product_variant_service import family_lock
    tpl = art["tpl"]
    tid = tpl["id"]
    async with family_lock(tid, action=AKSI_AUDIT, actor=aktor):
        cur = await db.product_templates.find_one({"id": tid}, {"_id": 0}) or {}
        if _baru(cur.get("sku_prefix")):
            kode = cur["sku_prefix"]
            sebelum = (cur.get("ganti_kode") or {}).get("sebelum") or {}
        else:
            if cur.get("sku_prefix") != tpl.get("sku_prefix"):
                raise RuntimeError("Induk berubah sejak rencana disusun — jalankan rencana lagi.")
            sup = art["sup"]
            kode = await kps.kode_artikel_baru(entity_id=art["pt_id"], kategori=art["kat_nama"],
                                               asal=_KATA_ASAL[art["asal"]], supplier_id=sup["id"],
                                               tanggal=art["tanggal"])
            sebelum = {**potret_sebelum(cur, SEBELUM_INDUK), "salinan": await _potret_salinan_induk(tid, kode)}
            tulis = {"sku_prefix": kode, "pt_pendaftar": art["pt_id"], "category": art["kat_nama"],
                     "origin": _KATA_ASAL[art["asal"]], "supplier_id": sup["id"], "supplier": sup.get("name", ""),
                     "axes": art["axes_baru"], "updated_at": now_iso(),
                     "nomor_warna_terakhir": max(int((sebelum["nilai"].get("nomor_warna_terakhir") or 0)),
                                                 int(art["nomor_warna_terakhir"]))}
            ubah: Dict[str, Any] = {
                "$set": {**{k: v for k, v in tulis.items() if k != "nomor_warna_terakhir"},
                         "ganti_kode": {"batch": batch, "at": now_iso(), "kode_lama": art["kode_lama"], "selesai": False,
                                        "peta_warna": art["peta_warna"], "sebelum": sebelum,
                                        "sesudah": _sesudah(sebelum, tulis, SEBELUM_INDUK, art["kode_lama"])}},
                "$max": {"nomor_warna_terakhir": art["nomor_warna_terakhir"]}}
            if art["kode_lama"]:
                ubah["$addToSet"] = {"kode_lama": art["kode_lama"].strip().upper()}
            res = await db.product_templates.update_one({"id": tid, "sku_prefix": tpl.get("sku_prefix")}, ubah)
            if not res.modified_count:
                raise RuntimeError(f"Induk berubah saat diterapkan — nomor {kode} tidak terpakai (celah), ulangi.")
        await db.product_templates.update_one({"id": tid}, {"$max": {"nomor_warna_terakhir": art["nomor_warna_terakhir"]}})
        varian = [await _terapkan_varian(art, v, kode, batch, aktor) for v in art["varian"]]
        salinan = await _salinan_induk(tid, kode)
        if not await _sudah_diaudit(tid, kode):
            from dependencies import audit
            await audit(aktor, AKSI_AUDIT, "product_templates", tid,
                        {"kode_lama": art["kode_lama"], "kode_baru": kode, "batch": batch, "pt_pendaftar": art["pt_id"],
                         "supplier_id": (art["sup"] or {}).get("id", ""), "asal": art["asal"],
                         "varian": len(varian), "salinan": salinan},
                        reason=ALASAN_AUDIT, before=sebelum, scope_entity_id=art["pt_id"], source=AKSI_AUDIT)
        await db.product_templates.update_one({"id": tid}, {"$set": {"ganti_kode.selesai": True,
                                                                     "ganti_kode.selesai_at": now_iso()}})
    return {"induk_id": tid, "kode_lama": art["kode_lama"], "kode_baru": kode, "varian": varian, "salinan": salinan}


async def terapkan(berkas: Any, *, backup_ok: bool, aktor: str = "skrip ganti_kode_produk") -> Dict[str, Any]:
    """`--terapkan`: hanya artikel tanpa masalah dari induk yang ada di `berkas`. Tanpa `backup_ok` → ditolak SEBELUM
    membaca/menulis apa pun; indeks `uq_kode_lama` tidak bisa dibuat → dibatalkan sebelum menulis data."""
    if not backup_ok:
        raise ValueError("Tolak: --terapkan memerlukan --backup-ok (jalankan deploy/backup.sh dulu dan pastikan berhasil).")
    isian = baca_rencana(berkas)
    await _pastikan_indeks()
    r = await susun_rencana(isian=isian, induk_ids=set(isian["induk"]))
    batch = new_id("gkp")
    siap = sorted((a for a in r["artikel"] if not a["masalah"]), key=lambda a: _urut_waktu(a["tpl"]))
    hasil: Dict[str, Any] = {"batch": batch, "database": db.name, "induk_di_berkas": len(isian["induk"]),
                             "diterapkan": [], "dilewati": [], "gagal": [],
                             # P-9 — induk di berkas yang sejak rencana diarsip / semua variannya dinonaktifkan
                             "nonaktif_dilewati": [x for x in r["nonaktif"] if x["jenis"] == "induk"]}
    for a in r["artikel"]:
        if a["masalah"]:
            hasil["dilewati"].append({"induk_id": a["id"], "kode_lama": a["kode_lama"], "masalah": a["masalah"],
                                      "keterangan": " · ".join(dict.fromkeys(a["ket"]))})
    for a in siap:
        try:
            selesai = await _terapkan_artikel(a, batch, aktor)
            hasil["diterapkan"].append(selesai)
            from services import varian_pemasok_migrasi as vpm, varian_pemasok_service as vps
            if await vps.dibuka(a["pt_id"]):   # VP-2 — PT yang artikelnya boleh dari beberapa pemasok langsung memakai bentuk barunya
                selesai["kode_pendek"] = (await vpm.pindahkan(a["id"], batch=batch, aktor=aktor))["kode_baru"]
        except Exception as exc:  # noqa: BLE001 — satu artikel gagal tidak menghentikan yang lain; tercatat & bisa diulang
            d = getattr(exc, "detail", None)
            hasil["gagal"].append({"induk_id": a["id"], "kode_lama": a["kode_lama"],
                                   "alasan": str((d.get("message") if isinstance(d, dict) else d) or exc)[:300]})
    hasil["ringkasan"] = {"induk_diterapkan": len(hasil["diterapkan"]),
                          "varian_diterapkan": sum(len(x["varian"]) for x in hasil["diterapkan"]),
                          "induk_dilewati": len(hasil["dilewati"]), "induk_gagal": len(hasil["gagal"]),
                          "sudah_kode_baru": r["ringkasan"]["sudah_kode_baru"],
                          "nonaktif_dilewati": r["ringkasan"]["nonaktif_dilewati"],
                          "varian_nonaktif_dilewati": r["ringkasan"]["varian_nonaktif_dilewati"]}
    return hasil


# ─── batalkan satu artikel (dari potret sebelum) — HANYA bila tidak ada yang terjadi sesudahnya ─────────────────────────
PENGINGAT_BATAL = ("PENTING: hapus baris induk {id} (dan variannya) dari berkas rencana yang ditinjau sebelum menjalankan "
                   "--terapkan lagi — bila tidak, artikel ini diganti kodenya lagi dengan nomor BARU.")


def _alts_sesudah(nilai: Any, tid: str, kode: str) -> List[Dict[str, Any]]:
    return [{**x, "sku_prefix": kode} if x.get("template_id") == tid else x for x in nilai or []]


async def _cek_salinan(snap: Dict[str, List[Dict[str, Any]]], spek: List[Tuple[str, str, Dict[str, Any]]], kode: str,
                       label: str, alasan: List[str], tanpa_id: List[str]) -> None:
    """Salinan satu produk/induk: baris di potret harus masih berisi kode yang ditulis alat ini; baris LAIN berkode baru
    (lahir sesudah ganti kode) menghalangi batal. Baris tanpa `id` dilaporkan & dilewati."""
    for coll, field, q in spek:
        key = kunci_salinan(coll, field)
        ids = {x.get("id") for x in snap.get(key) or [] if x.get("id")}
        async for d in db[coll].find(q, {"_id": 0, "id": 1, field: 1}):
            nilai = _ambil(d, field)
            if not d.get("id"):
                if nilai == kode:
                    tanpa_id.append(key)
            elif d["id"] in ids:
                if nilai != kode:
                    alasan.append(f"{label}: {key} id {d['id']} sudah diubah lagi ({nilai!r})")
            elif nilai == kode:
                alasan.append(f"{label}: {key} id {d['id']} lahir/berubah sesudah ganti kode dan memakai kode baru")


async def _penghalang_batal(tpl: Dict[str, Any], hasil_alat: List[Dict[str, Any]]) -> Tuple[List[str], List[str]]:
    """Semua alasan artikel TIDAK boleh dibatalkan otomatis (batal = "tidak ada yang terjadi sejak ganti kode"). Hanya
    membaca. → (alasan, baris salinan tanpa id)."""
    alasan: List[str] = []
    tanpa_id: List[str] = []
    tid, kode = tpl["id"], tpl["sku_prefix"]
    gk = tpl.get("ganti_kode") or {}
    if not gk.get("selesai"):
        alasan.append(f"induk {kode}: ganti kode belum tuntas (selesai=false) — tuntaskan dulu dengan --terapkan")
    if "sesudah" not in gk:
        alasan.append(f"induk {kode}: jejak nilai hasil terapkan tidak ada (diterapkan versi lama) — batalkan manual")
    else:
        beda = isian_berubah(tpl, gk["sesudah"], SEBELUM_INDUK)
        if beda:
            alasan.append(f"induk {kode}: {', '.join(beda)} sudah diubah sesudah ganti kode")
    for p in hasil_alat:
        gp = p.get("ganti_kode") or {}
        if not gp.get("selesai"):
            alasan.append(f"{p['sku']}: ganti kode varian belum tuntas — tuntaskan dulu dengan --terapkan")
        if "sesudah" not in gp:
            alasan.append(f"{p['sku']}: jejak nilai hasil terapkan tidak ada (diterapkan versi lama) — batalkan manual")
        else:
            beda = isian_berubah(p, gp["sesudah"], SEBELUM_PRODUK)
            if beda:
                alasan.append(f"{p['sku']}: {', '.join(beda)} sudah diubah sesudah ganti kode")
        snap = (gp.get("sebelum") or {}).get("salinan") or {}
        await _cek_salinan(snap, [(c, f, {k: p["id"]}) for c, f, k in SALINAN], p["sku"], p["sku"], alasan, tanpa_id)
        ids_bom = {x.get("id") for x in snap.get(KUNCI_BOM) or []}
        async for b in db.mfg_boms.find({"components.material_product_id": p["id"]}, {"_id": 0, "id": 1, "components": 1}):
            nilai = [c.get("sku") for c in b.get("components") or [] if c.get("material_product_id") == p["id"]]
            if b["id"] in ids_bom and any(x != p["sku"] for x in nilai):
                alasan.append(f"{p['sku']}: komponen BOM {b['id']} sudah diubah lagi")
            elif b["id"] not in ids_bom and p["sku"] in nilai:
                alasan.append(f"{p['sku']}: komponen BOM {b['id']} lahir/berubah sesudah ganti kode dan memakai kode baru")
    snap_i = (gk.get("sebelum") or {}).get("salinan") or {}
    for b in await keadaan_salinan_induk(snap_i, tid, kode):
        if b.get("daftar_berubah"):
            alasan.append(f"induk {kode}: kain dasar pengganti di induk {b['id']} sudah diubah sesudah ganti kode")
        elif b["keadaan"] == "diubah":
            alasan.append(f"induk {kode}: {b['salinan']} id {b['id']} sudah diubah lagi ({b['kini']!r})")
        elif b["keadaan"] == "baru":
            alasan.append(f"induk {kode}: {b['salinan']} id {b['id']} lahir/berubah sesudah ganti kode dan memakai kode baru")
    for coll, field, q in _SALINAN_INDUK:
        if await db[coll].find_one({**_saring_induk(q, tid), field: kode, "id": {"$in": [None, ""]}}, {"_id": 1}):
            tanpa_id.append(kunci_salinan(coll, field))
    # label & roll: cetakan/antrean berkode baru, roll lahir sesudah ganti kode
    skus = [p["sku"] for p in hasil_alat]
    pids = [p["id"] for p in hasil_alat]
    async for j in db.rfid_print_jobs.find({"items.label.sku": {"$in": skus}},
                                           {"_id": 0, "id": 1, "job_number": 1, "items.label.sku": 1, "items.status": 1}):
        if any((it.get("label") or {}).get("sku") in skus and it.get("status") != "cancelled" for it in j.get("items") or []):
            alasan.append(f"job cetak {j.get('job_number') or j['id']} memuat label berkode baru (antre/tercetak)")
    sejak = {p["id"]: (p.get("ganti_kode") or {}).get("at") or "" for p in hasil_alat}
    roll_ids = []
    async for r in db.inventory_rolls.find({"product_id": {"$in": pids}}, {"_id": 0, "id": 1, "product_id": 1,
                                                                           "roll_no": 1, "created_at": 1}):
        roll_ids.append(r["id"])
        if r.get("created_at") and sejak.get(r["product_id"]) and str(r["created_at"]) >= sejak[r["product_id"]]:
            alasan.append(f"roll {r.get('roll_no') or r['id']} lahir sesudah ganti kode (label/stok berkode baru)")
    awal = min((v for v in sejak.values() if v), default="")
    if roll_ids and awal:
        async for c in db.roll_label_prints.find({"roll_id": {"$in": roll_ids}, "at": {"$gte": awal}},
                                                 {"_id": 0, "roll_id": 1, "roll_no": 1, "at": 1}):
            alasan.append(f"label roll {c.get('roll_no') or c['roll_id']} sudah dicetak sesudah ganti kode ({c['at']})")
    return list(dict.fromkeys(alasan)), sorted(set(tanpa_id))


async def _salinan_sekarang(salinan: Dict[str, List[Dict[str, Any]]]) -> Dict[str, List[Dict[str, Any]]]:
    """Nilai SEKARANG baris salinan yang ada di potret (untuk audit `before` batal)."""
    out: Dict[str, List[Dict[str, Any]]] = {}
    for kunci, rows in (salinan or {}).items():
        coll, field = urai_kunci_salinan(kunci)
        if kunci == KUNCI_BOM:
            field = "components"
        for x in rows:
            if not x.get("id"):
                continue
            d = await db[coll].find_one({"id": x["id"]}, {"_id": 0, field: 1}) or {}
            out.setdefault(kunci, []).append({"id": x["id"], "nilai": _ambil(d, field)})
    return out


async def _pulihkan_salinan(salinan: Dict[str, List[Dict[str, Any]]], dilewati: List[str]) -> int:
    n = 0
    for kunci, rows in (salinan or {}).items():
        coll, field = urai_kunci_salinan(kunci)
        for x in rows:
            if not x.get("id"):   # potret tanpa id (dokumen salinan tanpa field id) — tidak bisa ditunjuk: dilewati & dilaporkan
                dilewati.append(kunci)
                continue
            if kunci == KUNCI_BOM:   # komponen berproduk sama dikembalikan berurutan
                b = await db.mfg_boms.find_one({"id": x["id"]}, {"_id": 0, "components": 1}) or {}
                lama, pid = iter(x.get("nilai") or []), x.get("product_id")
                komp = [({**c, "sku": next(lama, c.get("sku"))} if c.get("material_product_id") == pid else c)
                        for c in b.get("components") or []]
                if komp:
                    await db.mfg_boms.update_one({"id": x["id"]}, {"$set": {"components": komp}})
                    n += 1
                continue
            op = {"$set": {field: x["nilai"]}} if x.get("nilai") is not None else {"$unset": {field: ""}}
            n += (await db[coll].update_one({"id": x["id"]}, op)).modified_count
    return n


async def batalkan_artikel(induk_id: str, *, backup_ok: bool, aktor: str = "skrip ganti_kode_produk") -> Dict[str, Any]:
    """Kembalikan SATU artikel hasil alat ini ke keadaan sebelum diganti kodenya, dari `ganti_kode.sebelum` — HANYA bila
    TIDAK ADA yang terjadi sejak itu (`_penghalang_batal`): field yang ditulis alat ini masih bernilai sama, tidak ada
    salinan/roll/label/job cetak berkode baru yang lahir sesudahnya, tidak ada varian baru. Ada penghalang → `ValueError`
    berisi daftarnya, tidak ada yang ditulis. Urutan: CAS produk/induk DULU, baru salinannya. Nomor artikel yang sudah terbit
    tidak dipakai ulang (celah). Sesudah batal, baris induk itu WAJIB dihapus dari berkas rencana sebelum --terapkan lagi."""
    if not backup_ok:
        raise ValueError("Tolak: --batalkan memerlukan --backup-ok (jalankan deploy/backup.sh dulu dan pastikan berhasil).")
    from dependencies import audit
    from services.product_variant_service import family_lock
    tpl = await db.product_templates.find_one({"id": induk_id}, {"_id": 0})
    if not tpl or not (tpl.get("ganti_kode") or {}).get("sebelum"):
        raise ValueError(f"Induk {induk_id} bukan hasil alat ganti kode (tanpa potret sebelum) — tidak ada yang dibatalkan.")
    async with family_lock(induk_id, action=f"{AKSI_AUDIT}_batal", actor=aktor):
        tpl = await db.product_templates.find_one({"id": induk_id}, {"_id": 0, "saga_lock": 0}) or {}
        prods = [p async for p in db.products.find({"template_id": induk_id}, {"_id": 0})]
        lahir = [p["sku"] for p in prods if _baru(p.get("sku")) and not (p.get("ganti_kode") or {}).get("sebelum")]
        alat = [p for p in prods if _baru(p.get("sku")) and (p.get("ganti_kode") or {}).get("sebelum")]
        alasan, tanpa_id = await _penghalang_batal(tpl, alat)
        if lahir:
            alasan.insert(0, "varian berkode baru dibuat sesudah ganti kode: " + ", ".join(lahir[:5]))
        if alasan:
            raise ValueError(f"Artikel {tpl.get('sku_prefix')} tidak bisa dibatalkan otomatis — sudah ada yang terjadi sesudah "
                             "ganti kode: " + "; ".join(alasan[:20]) + (f" (+{len(alasan) - 20} lagi)" if len(alasan) > 20
                                                                       else ""))
        hasil: Dict[str, Any] = {"induk_id": induk_id, "kode_dibatalkan": tpl["sku_prefix"], "varian": [],
                                 "salinan_dilewati": [], "pengingat": PENGINGAT_BATAL.format(id=induk_id)}
        for p in alat:
            sb = p["ganti_kode"]["sebelum"]
            sal = {k: [{**x, "product_id": p["id"]} for x in rows] for k, rows in (sb.get("salinan") or {}).items()}
            sebelum_batal = {"dokumen": {k: v for k, v in p.items() if k != "saga_lock"},
                             "salinan": await _salinan_sekarang(sal)}
            op = operasi_pulih(sb)
            op.setdefault("$unset", {})["ganti_kode"] = ""
            op.setdefault("$set", {})["updated_at"] = now_iso()
            res = await db.products.update_one({"id": p["id"], "sku": p["sku"], "updated_at": p.get("updated_at"),
                                                "saga_lock": {"$exists": False}}, op)   # CAS DULU, salinan sesudahnya
            if not res.modified_count:
                raise RuntimeError(f"Produk {p['sku']} berubah saat dibatalkan — salinannya tidak disentuh; ulangi.")
            n_sal = await _pulihkan_salinan(sal, hasil["salinan_dilewati"])
            n_lbl = await _pulihkan_tanda_label(p["id"], p["sku"])   # M-4 — tanda yang ditimpa (ganti grade) kembali
            await audit(aktor, f"{AKSI_AUDIT}_batal", "products", p["id"],
                        {"kode_dikembalikan": (sb.get("nilai") or {}).get("sku"), "kode_dibatalkan": p["sku"],
                         "salinan_dipulihkan": n_sal, "label_dipadamkan": n_lbl},
                        before=sebelum_batal, reason="Batalkan ganti kode satu artikel", source=AKSI_AUDIT)
            hasil["varian"].append({"product_id": p["id"], "kode_dibatalkan": p["sku"],
                                    "kode_dikembalikan": (sb.get("nilai") or {}).get("sku")})
        sb = tpl["ganti_kode"]["sebelum"]
        sebelum_batal = {"dokumen": dict(tpl), "salinan": await _salinan_sekarang(sb.get("salinan") or {})}
        op = operasi_pulih(sb)
        op.setdefault("$unset", {})["ganti_kode"] = ""
        op.setdefault("$set", {})["updated_at"] = now_iso()
        res = await db.product_templates.update_one({"id": induk_id, "sku_prefix": tpl["sku_prefix"],
                                                     "updated_at": tpl.get("updated_at")}, op)
        if not res.modified_count:
            raise RuntimeError(f"Induk {tpl['sku_prefix']} berubah saat dibatalkan — salinan induk tidak disentuh; ulangi.")
        snap = sb.get("salinan") or {}
        hasil["salinan_dilewati"] += [k for k, rows in snap.items() if any(not x.get("id") for x in rows)]
        await pulihkan_salinan_induk(await keadaan_salinan_induk(snap, induk_id, tpl["sku_prefix"]), induk_id, tpl["sku_prefix"],
                                     (sb.get("nilai") or {}).get("sku_prefix") or "")
        await audit(aktor, f"{AKSI_AUDIT}_batal", "product_templates", induk_id,
                    {"kode_dikembalikan": (sb.get("nilai") or {}).get("sku_prefix"), "kode_dibatalkan": tpl["sku_prefix"],
                     "varian": len(hasil["varian"]), "salinan_dilewati": hasil["salinan_dilewati"]},
                    before=sebelum_batal, reason="Batalkan ganti kode satu artikel", source=AKSI_AUDIT)
    hasil["salinan_dilewati"] = sorted(set(hasil["salinan_dilewati"]) | set(tanpa_id))
    return hasil
