"""BMM-IMPOR (pemilik 23 Des 2026) — impor Excel Barang Masuk Manual dalam format berkas opname pemilik.

Kontrak API (layar dibangun terpisah terhadap kontrak yang sama):
`.superpowers/sdd/2026-12-22-kode-produk-baru/bmm-impor-kontrak.md`. Keputusan pemilik 23 Des: hasil impor = DRAF BMM per
(PT, pemasok, gudang) — admin memposting sendiri dari rincian BMM; baris yang SAMA PERSIS dengan barang dari BMM sebelumnya
dilewati otomatis; kode singkat pemasok baru diisi di pratinjau (usulan dari nama, bisa diubah).

Format berkas (contoh `Opname_Woven_4.xlsx`): tiap lembar = satu kelompok; judul kolom PT, Kode Barang, Kelompok, Import /
Lokal, Grade, Nama Barang, LOT, No Design, Warna, Kemasan, Status, SUPLIER **atau** Keterangan (= nama pemasok), Total Qty
Roll, Total Yard, lalu yard per roll di "Yard Roll 1..n" DAN kolom tanpa judul sesudahnya — SEMUA sel angka sesudah Total
Yard dibaca (kecuali kolom berjudul yang dikenal). Kolom opsional (templat): Lebar (m), Gramasi (g/m²), HPP per satuan.
Baris tanpa barang (Total Qty Roll, Total Yard, dan sel yard kosong/0) diabaikan; baris berstatus "CONTOH" (templat) juga.

Alur:
  `pratinjau`   baca berkas (`baca_berkas`) → rencana (`susun_rencana`, HANYA membaca) → token `imp_…` (30 menit, terikat
                pengguna + sha berkas + gudang; disimpan di `bmm_import_tokens` bersama baris mentah + sidik rencana).
  `konfirmasi`  rencana disusun ULANG dari baris mentah token dengan keadaan database sekarang → sidik beda = 409
                `DATA_BERUBAH`; izin & kode singkat pemasok baru diperiksa; token diklaim atomik (`pratinjau` → `memproses`);
                lalu lewat LAPISAN LAYANAN yang sama dengan router (klaim kode singkat atomik, nomor SUP-/artikel/BMM,
                generate varian, audit): pemasok baru (`buat_pemasok` = `POST /api/suppliers`), induk baru jalur kode baru
                (`buat_induk` = `POST /api/product-templates`), pilihan warna/grade + varian (`buat_varian` = `POST
                …/generate-variants`), DRAF BMM (`buat_draf_bmm` = `POST /api/inventory/manual-receipts`, TIDAK diposting →
                roll belum lahir). Hasil disimpan di token: konfirmasi ulang = jawaban yang sama, tanpa dokumen ganda.
                Gagal di tengah → token kembali `pratinjau` (+ `error`); yang sudah dibuat tetap ada dan pratinjau ulang
                menandainya "ada" (konfirmasi ulang dengan token lama → `DATA_BERUBAH`).

Baris dilewati: varian sama + lot sama + daftar yard per roll (diurutkan) sama dengan baris BMM sebelumnya yang tidak batal
(draf/posting/posted) — baris dokumennya sendiri atau baris asal roll BMM yang kini ada di varian itu (roll pindah varian
grade, P-13).

Fungsi pembuat (`buat_pemasok`, `buat_induk`, `buat_varian`, `buat_draf_bmm`, `kode_opsi_warna`, `kunci_nama`) dipakai juga
skrip pendaftaran barang baru 22 Des (`scripts/opname_awal/daftar_barang_baru_cst_2026_12_22.py` + batch 2).
"""
from __future__ import annotations

import hashlib
import io
import json
import logging
import math
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException

from core_utils import now_iso
from db import db
from services.csv_money import parse_money
from services import nama_pemasok

logger = logging.getLogger(__name__)

KOLEKSI_TOKEN = "bmm_import_tokens"
AWALAN_TOKEN = "imp_"
TTL_MENIT = 30
SIMPAN_JAM = 24                     # token (dan hasil konfirmasinya) dibersihkan sesudah ini
MAKS_BERKAS = 15 * 1024 * 1024      # byte
MAKS_BARIS = 5000                   # baris berisi barang per berkas
LOT_BAWAAN = "000000"
SATUAN = "yard"
KATA_BUKAN_YARD = {"meter", "meters", "metre", "mtr", "mtrs", "mt", "m", "kg", "kgs", "kilo", "kilogram", "pcs",
                   "piece", "pieces", "lembar", "potong", "cm", "inch", "inci"}
LEBAR_PERKIRAAN = 1.48              # m (58") — sama dengan skrip pendaftaran 22 Des
GRAMASI_PERKIRAAN = 160.0           # g/m²
TOLERANSI_YARD = 0.005
STATUS_CONTOH = "contoh"
STATUS_BMM_HIDUP = ("draft", "posting", "posted")
GRADE_A = "A"

#: field → judul kolom yang dikenal (dibandingkan tanpa huruf besar/spasi/tanda baca).
JUDUL: Dict[str, Tuple[str, ...]] = {
    "pt": ("pt",),
    "kode_barang": ("kodebarang",),
    "kelompok": ("kelompok", "kategori"),
    "asal": ("importlokal", "imporlokal", "lokalimport", "lokalimpor", "asal"),
    "grade": ("grade",),
    "nama": ("namabarang", "namaartikel", "artikel"),
    "lot": ("lot",),
    "no_design": ("nodesign", "nodesain"),
    "warna": ("warna",),
    "kemasan": ("kemasan",),
    "status": ("status",),
    "suplier": ("suplier", "supplier", "pemasok"),
    "keterangan": ("keterangan",),
    "lebar": ("lebarm", "lebar"),
    "gramasi": ("gramasigm2", "gramasigm", "gramasi"),
    "hpp": ("hpppersatuan", "hppsatuan", "hpp"),
    "total_roll": ("totalqtyroll", "totalroll", "jumlahroll"),
    "total_yard": ("totalyard",),
}
JUDUL_LABEL = {"pt": "PT", "nama": "Nama Barang", "warna": "Warna", "asal": "Import / Lokal", "grade": "Grade",
               "total_roll": "Total Qty Roll", "total_yard": "Total Yard", "suplier": "SUPLIER / Keterangan"}
WAJIB = ("pt", "nama", "warna", "asal", "grade", "total_roll", "total_yard")
_PETA_JUDUL = {alias: f for f, aliases in JUDUL.items() for alias in aliases}
#: Kata bentuk badan usaha / sapaan yang dilewati saat mengusulkan kode singkat pemasok.
_AWALAN_BADAN = {"PT", "CV", "UD", "PD", "FA", "TB", "TOKO", "KOPERASI", "MR", "MRS", "MS", "BPK", "BAPAK", "IBU", "HJ",
                 "H", "TBK"}


# ─── Pembantu kecil ──────────────────────────────────────────────────────────────────────────────────────────────────
def _galat(status: int, code: str, message: str, **extra: Any) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message, **extra})


def teks(v: Any) -> str:
    """Teks sel; angka bulat (warna angka 39 tersimpan sebagai bilangan) → '39', bukan '39.0'."""
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    if isinstance(v, datetime):
        return v.date().isoformat()
    return "" if v is None else str(v).strip()


def angka(v: Any) -> Optional[float]:
    """Angka sel (bilangan, atau teks angka dengan arti yang sama seperti CSV: `csv_money`); selain itu None."""
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        f = float(v)
        return f if math.isfinite(f) else None
    try:
        return parse_money(teks(v))
    except ValueError:
        return None


def panjang_roll(v: Any) -> Optional[float]:
    """Panjang satu roll dari sel. None bila tidak terbaca, negatif, atau teksnya bisa dua arti ("45.125": titik = ribuan, padahal
    roll 45 ribu hampir pasti salah ketik), sama dengan isian layar (`parseLengths.js`)."""
    if isinstance(v, str) and re.fullmatch(r"[1-9]\d{0,2}\.\d{3}", v.strip()):
        return None
    q = angka(v)
    return None if q is None or q < 0 else q


def kunci_nama(s: Any) -> str:
    """Kunci pembanding nama (huruf/angka, huruf besar): "PT. BUDI AGUNG" = "PT Budi Agung"."""
    return re.sub(r"[^A-Z0-9]", "", str(s or "").upper())


def kode_opsi_warna(warna: Any) -> str:
    """Kode opsi sumbu warna = aturan bawaan `catalog_rules.normalize_axes` (huruf/angka, huruf besar, ≤16)."""
    return re.sub(r"[^A-Za-z0-9]", "", str(warna or ""))[:16].upper()


def _rapi(s: Any) -> str:
    return " ".join(teks(s).split())


def yd(x: float) -> str:
    return f"{x:,.0f}".replace(",", ".") if abs(x - round(x)) < 1e-6 else f"{x:,.2f}"


def _kunci_judul(v: Any) -> str:
    return re.sub(r"[^a-z0-9]", "", teks(v).casefold())


def _sekarang() -> datetime:
    return datetime.now(timezone.utc)


# ─── Baca berkas (tanpa database) ────────────────────────────────────────────────────────────────────────────────────
def _peta_judul(r: Tuple[Any, ...]) -> Optional[Dict[str, int]]:
    """Baris judul → {field: indeks kolom} (kemunculan pertama); None bila bukan baris judul (tanpa PT & Total Yard)."""
    out: Dict[str, int] = {}
    for j, c in enumerate(r):
        f = _PETA_JUDUL.get(_kunci_judul(c))
        if f and f not in out:
            out[f] = j
    return out if "pt" in out and "total_yard" in out else None


def _lot(v: Any) -> str:
    """LOT kosong → 000000; angka 0 (Excel membuang nol depan "000000") → 000000; selain itu teks apa adanya."""
    if v is None or teks(v) == "":
        return LOT_BAWAAN
    if isinstance(v, (int, float)) and not isinstance(v, bool) and float(v) == 0:
        return LOT_BAWAAN
    return teks(v)


def _nilai(v: Any) -> Any:
    """Nilai sel yang aman disimpan (JSON): bilangan apa adanya, selain itu teks."""
    if isinstance(v, bool):
        return teks(v)
    if isinstance(v, (int, float)):
        return float(v) if math.isfinite(float(v)) else teks(v)
    return teks(v)


def _baca_lembar(ws: Any) -> Optional[Dict[str, Any]]:
    """Satu lembar → `{baris: [...]}`; None bila lembar tanpa baris judul format opname; `{kurang: [...]}` bila baris
    judulnya ada (PT + Total Yard) tetapi kolom wajib lain tidak ada."""
    from openpyxl.utils import get_column_letter
    kolom: Optional[Dict[str, int]] = None
    yard_idx: List[int] = []
    baris: List[Dict[str, Any]] = []
    for no, r in enumerate(ws.iter_rows(values_only=True), start=1):
        if kolom is None:
            if no > 20:
                return None
            kolom = _peta_judul(r)
            if kolom is None:
                continue
            kurang = [JUDUL_LABEL[f] for f in WAJIB if f not in kolom]
            if "suplier" not in kolom and "keterangan" not in kolom:
                kurang.append(JUDUL_LABEL["suplier"])
            if kurang:
                return {"kurang": kurang}
            dikenal = set(kolom.values())
            yard_idx = [j for j in range(kolom["total_yard"] + 1, max(len(r), kolom["total_yard"] + 1) + 4096)
                        if j not in dikenal]
            continue

        def sel(f: str) -> Any:
            j = kolom.get(f)
            return r[j] if j is not None and j < len(r) else None

        t_roll, t_yard = sel("total_roll"), sel("total_yard")
        if not ((angka(t_roll) or 0) > 0 or (angka(t_yard) or 0) > 0) and \
                all(v is None or v == "" or v == 0 for v in r[kolom["total_yard"] + 1:]):
            continue   # baris tanpa barang (stok 0, atau hanya catatan) — tidak dihitung (jalur cepat: lembar 23 ribu baris)
        yards: List[float] = []
        salah: List[List[str]] = []
        for j in yard_idx:
            if j >= len(r):
                break
            v = r[j]
            if teks(v) == "":
                continue
            q = panjang_roll(v)
            if q is None:
                salah.append([get_column_letter(j + 1), teks(v)])
                continue
            if q == 0:
                continue
            yards.append(round(q, 4))
        if not ((angka(t_roll) or 0) > 0 or (angka(t_yard) or 0) > 0 or yards or salah):
            continue   # baris tanpa barang (stok 0) — tidak dihitung
        if teks(sel("status")).casefold() == STATUS_CONTOH:
            continue   # baris contoh templat
        pemasok = sel("suplier") if "suplier" in kolom else sel("keterangan")
        baris.append({
            "lembar": ws.title, "baris": no, "pt": teks(sel("pt")), "kode_barang": teks(sel("kode_barang")),
            "kelompok": teks(sel("kelompok")), "asal": teks(sel("asal")), "grade": teks(sel("grade")),
            "nama": _rapi(sel("nama")), "lot": _lot(sel("lot")), "warna": _rapi(sel("warna")), "pemasok": _rapi(pemasok),
            "total_roll": _nilai(t_roll), "total_yard": _nilai(t_yard), "yards": yards, "yard_salah": salah,
            "lebar": _nilai(sel("lebar")), "gramasi": _nilai(sel("gramasi")), "hpp": _nilai(sel("hpp")),
            "kemasan": teks(sel("kemasan")),
        })
    return None if kolom is None else {"baris": baris}


def baca_berkas(isi: bytes, nama: str = "") -> Dict[str, Any]:
    """Berkas .xlsx → `{sha256, nama, lembar: [judul lembar data], baris: [baris mentah]}`. Galat berkas → 400
    `{code, message}` (BERKAS_KOSONG, BERKAS_TERLALU_BESAR, BUKAN_XLSX, KOLOM_WAJIB_KURANG, BARIS_TERLALU_BANYAK)."""
    if not isi:
        raise _galat(400, "BERKAS_KOSONG", "Berkas kosong — pilih berkas Excel (.xlsx) format opname.")
    if len(isi) > MAKS_BERKAS:
        raise _galat(400, "BERKAS_TERLALU_BESAR", f"Berkas lebih dari {MAKS_BERKAS // (1024 * 1024)} MB — hapus lembar "
                                                  "yang tidak dipakai atau pecah berkasnya.")
    import openpyxl
    try:
        wb = openpyxl.load_workbook(io.BytesIO(isi), read_only=True, data_only=True)
    except Exception as exc:  # noqa: BLE001 — zip rusak, bukan xlsx, .xls lama, dll.
        raise _galat(400, "BUKAN_XLSX", "Berkas bukan Excel .xlsx yang bisa dibaca — simpan ulang sebagai Excel Workbook "
                                        "(.xlsx) lalu unggah lagi.") from exc
    lembar: List[str] = []
    baris: List[Dict[str, Any]] = []
    kurang: List[str] = []
    try:
        for ws in wb.worksheets:
            h = _baca_lembar(ws)
            if h is None:
                continue
            if h.get("kurang"):
                kurang.append(f"lembar “{ws.title}” tanpa kolom {', '.join(h['kurang'])}")
                continue
            lembar.append(ws.title)
            baris.extend(h["baris"])
            if len(baris) > MAKS_BARIS:
                raise _galat(400, "BARIS_TERLALU_BANYAK", f"Berkas berisi lebih dari {MAKS_BARIS} baris barang — pecah "
                                                          "berkasnya.")
    finally:
        wb.close()
    if kurang:
        raise _galat(400, "KOLOM_WAJIB_KURANG", "Judul kolom wajib tidak lengkap: " + "; ".join(kurang)
                     + ". Pakai judul kolom templat impor.")
    if not lembar:
        raise _galat(400, "KOLOM_WAJIB_KURANG", "Tidak ada lembar berformat opname (judul kolom PT, Nama Barang, Warna, "
                                                "Import / Lokal, Grade, SUPLIER/Keterangan, Total Qty Roll, Total Yard). "
                                                "Unduh templat impor.")
    return {"sha256": hashlib.sha256(isi).hexdigest(), "nama": nama, "lembar": lembar, "baris": baris}


# ─── Pemeriksaan isian satu baris (tanpa database) ───────────────────────────────────────────────────────────────────
def kemasan_bukan_yard(t: Any) -> str:
    """G1-I (X1-19) — kolom Kemasan yang menyebut satuan selain yard ("METER", "Kg") → teksnya; selain itu "". Isi
    seperti "ROLL"/"PLASTIK"/kosong bukan satuan panjang. Impor selalu yard (judul kolomnya "Total Yard"), jadi ini
    peringatan saja."""
    kata = set(re.findall(r"[a-z]+", teks(t).casefold()))
    return teks(t) if kata & KATA_BUKAN_YARD and not kata & {"yard", "yards", "yd", "yds"} else ""


def _asal(t: str) -> Optional[str]:
    k = kunci_nama(t)
    if k in ("LOKAL", "L", "LOCAL", "LOK"):
        return "lokal"
    if k in ("IMPORT", "IMPOR", "I", "IMP"):
        return "impor"
    return None


def _periksa_isian(m: Dict[str, Any], boleh_hpp: bool) -> Tuple[Optional[Dict[str, Any]], str]:
    """Isian baris mentah → (isian rapi, "") atau (None, alasan ditolak)."""
    import domain_registry as dr
    from services.manual_receipt_service import MAKS_ROLL
    from services.uom_service import lebar_meter
    nama, warna, pemasok = m.get("nama") or "", m.get("warna") or "", m.get("pemasok") or ""
    if not nama:
        return None, "Nama Barang kosong."
    if not warna:
        return None, "Warna kosong."
    if not kode_opsi_warna(warna):
        return None, f"Warna “{warna}” tanpa huruf/angka — tidak bisa dijadikan varian."
    if not pemasok:
        return None, "Pemasok kosong (kolom SUPLIER / Keterangan)."
    if not m.get("asal"):
        return None, "Kolom Import / Lokal kosong — isi Lokal atau Import."
    asal = _asal(m["asal"])
    if not asal:
        return None, f"Import / Lokal “{m['asal']}” tidak dikenal — isi Lokal atau Import."
    try:
        grade = dr.require_grade(m.get("grade") or "", GRADE_A)
    except ValueError as exc:
        return None, f"Grade “{m.get('grade')}” tidak sah: {exc}"
    if m.get("yard_salah"):
        kol, v = m["yard_salah"][0]
        return None, f"Yard tidak valid di kolom {kol}: “{v}” — isi angka yard per roll."
    n, t = angka(m.get("total_roll")), angka(m.get("total_yard"))
    if n is None or n <= 0 or not float(n).is_integer():
        return None, f"Total Qty Roll “{teks(m.get('total_roll'))}” tidak valid."
    if t is None or t <= 0:
        return None, f"Total Yard “{teks(m.get('total_yard'))}” tidak valid."
    yards = [float(x) for x in m.get("yards") or []]
    if len(yards) != int(n):
        return None, f"Jumlah roll {len(yards)} (sel yard terisi) ≠ Total Qty Roll {int(n)}."
    if abs(sum(yards) - t) > TOLERANSI_YARD:
        return None, f"Jumlah yard per roll {yd(sum(yards))} ≠ Total Yard {yd(t)}."
    if len(yards) > MAKS_ROLL:
        return None, f"Satu baris {len(yards)} roll — paling banyak {MAKS_ROLL} roll per dokumen; pecah barisnya."
    out = {"nama": nama, "warna": warna, "kode_warna": kode_opsi_warna(warna), "pemasok": pemasok, "asal": asal,
           "grade": grade, "yards": yards, "roll": len(yards), "yard": round(sum(yards), 4), "lot": m.get("lot") or
           LOT_BAWAAN, "lebar": None, "gramasi": None, "hpp": None}
    if teks(m.get("lebar")) != "":   # G3-C — satuan dan batasnya sama dengan isian lebar lain
        if not dr.lebar_wajar(teks(m["lebar"])):
            return None, dr.kalimat_lebar(teks(m["lebar"]))
        out["lebar"] = lebar_meter(teks(m["lebar"]))
    if teks(m.get("gramasi")) != "":
        v = angka(m.get("gramasi"))
        if v is None or not 30.0 <= v <= 800.0:
            return None, f"Gramasi “{teks(m.get('gramasi'))}” tidak valid (g/m², 30–800)."
        out["gramasi"] = v
    if teks(m.get("hpp")) != "":
        v = angka(m.get("hpp"))
        if v is None or v < 0:
            return None, f"HPP “{teks(m.get('hpp'))}” tidak valid (angka per yard)."
        if v > 0 and not boleh_hpp:
            return None, ("HPP diisi tetapi akun Anda tidak berizin melihat HPP — kosongkan kolom HPP (HPP master produk "
                          "dipakai; Finance bisa melengkapinya di Lengkapi HPP).")
        out["hpp"] = round(v, 4) if v > 0 else None
    return out, ""


# ─── Pencocokan master (hanya membaca) ───────────────────────────────────────────────────────────────────────────────
def _cari_pt(t: str, ents: List[Dict[str, Any]]) -> Tuple[Optional[Dict[str, Any]], str]:
    """Kolom PT → badan usaha: kode produk (CT/KF/ST), kode produk lama (`kode_produk_lama`, mis. CS untuk Cipta Sandang
    sebelum 23 Des 2026 — berkas opname lama tetap terbaca), awalan dokumen/kode/nama singkat (CST/KANDA/KSC), atau nama."""
    k = kunci_nama(t)
    if not k:
        return None, "Kolom PT kosong."
    persis = [e for e in ents if k in ({kunci_nama(e.get(f)) for f in
                                        ("kode_produk", "doc_prefix", "code", "short_name", "legal_name", "id")}
                                       | {kunci_nama(x) for x in e.get("kode_produk_lama") or []}) - {""}]
    calon = persis
    if not persis and len(k) >= 4:
        calon = [e for e in ents if k in kunci_nama(e.get("legal_name")) or k in kunci_nama(e.get("short_name"))]
    if len(calon) == 1:
        return calon[0], ""
    if len(calon) > 1:
        return None, (f"PT “{t}” cocok ke beberapa PT ({', '.join(e.get('short_name') or e['id'] for e in calon)}) — "
                      "tulis kode PT (mis. CT, KF, ST).")
    return None, f"PT “{t}” tidak dikenal — tulis kode PT (mis. CT, KF, ST) atau nama singkatnya."


def _cari_kategori(t: str, cats: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Kelompok/nama lembar → kategori produk (nama/kode/kode2, tanpa peka huruf besar); "WOVEN PRINT" → Printing."""
    k = " ".join(t.split()).casefold()
    if not k:
        return None
    hit = [c for c in cats if k in {str(c.get(f) or "").strip().casefold() for f in ("name", "code", "kode2")} - {""}]
    if len(hit) == 1:
        return hit[0]
    if not hit and "print" in k:
        hit = [c for c in cats if str(c.get("name") or "").strip().casefold() == "printing"] or \
            [c for c in cats if "print" in str(c.get("name") or "").casefold()]
        if len(hit) == 1:
            return hit[0]
    return None


def _jenis_kain(kelompok: str, kat: Dict[str, Any]) -> Tuple[str, str, str]:
    """(jenis kain, lini, motif) induk baru dari kelompok/lembar + kategori."""
    s = f"{kelompok} {kat.get('name') or ''} {kat.get('code') or ''}".upper()
    fabric = "knit" if ("KNIT" in s or "RAJUT" in s) else "woven"
    cetak = "PRINT" in s
    return fabric, ("printing" if cetak else fabric), ("Print" if cetak else "Polos")


def _cari_pemasok(nama: str, pt_id: str, sups: List[Dict[str, Any]]) -> Tuple[Optional[Dict[str, Any]], str]:
    """Pemasok yang SUDAH ADA (nama sama setelah dirapikan) di buku PT ini (atau pemasok bersama tanpa PT). Lebih dari
    satu identitas → ditolak (rapikan master dulu)."""
    from services import kode_produk_service as kps
    from services import vendor_kind
    k = kunci_nama(nama)
    calon = [s for s in sups if s.get("entity_id") in (pt_id, "", "all", None) and kunci_nama(s.get("name")) == k]
    buku = [s for s in calon if s.get("entity_id") == pt_id]
    wakil = kps.wakil_per_identitas(buku or calon, pt_id)
    if not wakil:
        return None, ""
    if len(wakil) > 1:
        return None, (f"Pemasok “{nama}” ada {len(wakil)} di master ({', '.join(s.get('code') or s['id'] for s in wakil)})"
                      " — rapikan dulu di master Pemasok.")
    s = wakil[0]
    if str(s.get("status") or "active") != "active":
        return None, f"Pemasok “{s.get('name')}” ({s.get('code') or s['id']}) nonaktif — aktifkan dulu di master Pemasok."
    if vendor_kind.non_produk(s):
        return None, vendor_kind.pesan_bukan_produk(s, "Barang Masuk Manual")
    return s, ""


def usul_kode(nama: str, terpakai: set) -> str:
    """Usulan kode singkat pemasok 3 huruf/angka dari nama, yang belum dipakai: MR. JAE HYUN → JHY, PT. BUDI AGUNG → BAG,
    SURITEX → SRT, GISTEX → GST."""
    kata = [w for w in re.split(r"[^A-Z0-9]+", str(nama or "").upper()) if w]
    inti = [w for w in kata if w not in _AWALAN_BADAN] or kata or ["SUP"]
    calon: List[str] = []
    if len(inti) >= 3:
        calon.append("".join(w[0] for w in inti[:3]))
    if len(inti) >= 2:
        calon += [inti[0][0] + inti[1][:2], inti[0][:2] + inti[1][0]]
    w = inti[0]
    konsonan = [c for c in w[1:] if c not in "AEIOU"]
    if len(konsonan) >= 2:
        calon.append(w[0] + "".join(konsonan[:2]))
    calon.append(w[:3])
    huruf = "".join(inti)[:12]
    calon += [huruf[0] + huruf[i] + huruf[j] for i in range(1, len(huruf)) for j in range(i + 1, len(huruf))]
    for c in calon:
        if len(c) == 3 and re.fullmatch(r"[A-Z0-9]{3}", c) and c not in terpakai:
            return c
    for d in range(1, 100):
        c = f"{huruf[0]}{d:02d}"
        if c not in terpakai:
            return c
    return ""


async def _kode_terpakai() -> set:
    from services import kode_produk_service as kps
    out = {str(s.get("kode_singkat") or "") async for s in db.suppliers.find(
        {"kode_singkat": {"$type": "string", "$gt": ""}}, {"_id": 0, "kode_singkat": 1})}
    out |= {str(k.get("_id") or "") async for k in db[kps.KOLEKSI_KLAIM].find({}, {"_id": 1})}
    return out - {""}


async def _cari_induk(nama: str, pt_id: str, sup: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], str]:
    """Induk berkode baru yang SUDAH ADA untuk (nama, PT pendaftar, identitas pemasok)."""
    from services import kode_produk_service as kps
    from services.product_template_service import induk_kode_baru
    from services.varian_pemasok_service import artikel_dari_pemasok
    rx = {"$regex": f"^{re.escape(nama)}$", "$options": "i"}
    rows = [t async for t in db.product_templates.find(
        {"name": rx, "pt_pendaftar": pt_id, **await artikel_dari_pemasok(kps.identitas_pemasok(sup)),
         "status": {"$ne": "archived"}}, {"_id": 0})]
    rows = [t for t in rows if induk_kode_baru(t)]
    if len(rows) > 1:
        return None, (f"Induk “{nama}” pemasok {sup.get('name')} ada {len(rows)} di PT ini "
                      f"({', '.join(t.get('sku_prefix') or t['id'] for t in rows)}) — rapikan dulu di Master Produk.")
    return (rows[0] if rows else None), ""


def _sumbu(tpl: Dict[str, Any], key: str) -> Optional[Dict[str, Any]]:
    return next((a for a in tpl.get("axes") or [] if a.get("key") == key), None)


def _opsi_warna(axis: Optional[Dict[str, Any]], warna: str) -> Optional[Dict[str, Any]]:
    kode = kode_opsi_warna(warna)
    for o in (axis or {}).get("options") or []:
        if str(o.get("code") or "").upper() == kode or str(o.get("label") or "").strip().casefold() == warna.casefold():
            return o
    return None


def _opsi_grade(axis: Optional[Dict[str, Any]], grade: str) -> Optional[Dict[str, Any]]:
    from services.variant_axes import grade_sku_code
    for o in (axis or {}).get("options") or []:
        if grade in {str(o.get(f) or "").strip().upper() for f in ("label", "value")} or \
                str(o.get("code") or "").strip().upper() in (grade, grade_sku_code(grade)):
            return o
    return None


async def _peta_dobel(pids: List[str]) -> Dict[Tuple[str, str, Tuple[float, ...]], Tuple[str, str]]:
    """(produk, lot, yard per roll terurut) → (nomor BMM, status) dari baris BMM tidak batal yang memuat produk itu, dan
    dari baris asal roll BMM yang kini ada di produk itu (roll pindah varian grade)."""
    if not pids:
        return {}
    from services import manual_receipt_service as mr
    out: Dict[Tuple[str, str, Tuple[float, ...]], Tuple[str, str]] = {}
    ps = set(pids)

    def catat(pid: str, ln: Dict[str, Any], d: Dict[str, Any]) -> None:
        if str(ln.get("unit") or "").casefold() != SATUAN:
            return
        kunci = (pid, str(ln.get("lot") or ""), tuple(sorted(round(float(x), 4) for x in ln.get("lengths") or [])))
        if kunci not in out or (out[kunci][1] != "posted" and d.get("status") == "posted"):
            out[kunci] = (d.get("number") or d.get("id") or "", d.get("status") or "")

    async for d in db[mr.COLL].find({"status": {"$in": list(STATUS_BMM_HIDUP)}, "lines.product_id": {"$in": pids}},
                                    {"_id": 0, "id": 1, "number": 1, "status": 1, "lines": 1}):
        for ln in d.get("lines") or []:
            if ln.get("product_id") in ps:
                catat(ln["product_id"], ln, d)
    asal: Dict[Tuple[str, str], set] = {}
    async for r in db.inventory_rolls.find({"acquired.via": mr.SOURCE, "product_id": {"$in": pids}},
                                           {"_id": 0, "product_id": 1, "acquired": 1, "manual_receipt": 1}):
        bmm = r.get("manual_receipt") or {}
        did = bmm.get("id") or (r.get("acquired") or {}).get("ref_id")
        if did and bmm.get("line_id"):
            asal.setdefault((did, bmm["line_id"]), set()).add(r["product_id"])
    if asal:
        async for d in db[mr.COLL].find({"id": {"$in": sorted({k[0] for k in asal})},
                                         "status": {"$in": list(STATUS_BMM_HIDUP)}},
                                        {"_id": 0, "id": 1, "number": 1, "status": 1, "lines": 1}):
            for ln in d.get("lines") or []:
                for pid in asal.get((d["id"], ln.get("line_id")), ()):
                    catat(pid, ln, d)
    return out


def _alasan_dobel(nomor: str, status: str) -> str:
    if status == "draft":
        return f"sudah ada di draf {nomor} (belum diposting)"
    if status == "posting":
        return f"sudah terdaftar ({nomor}, sedang diposting)"
    return f"sudah terdaftar ({nomor})"


# ─── Rencana (hanya membaca) ─────────────────────────────────────────────────────────────────────────────────────────
async def susun_rencana(mentah: List[Dict[str, Any]], user: Dict[str, Any], gudang: Dict[str, Any]) -> Dict[str, Any]:
    """Baris mentah → rencana impor (bentuk jawaban pratinjau tanpa token/berkas) + bagian dalam `_dalam` untuk
    konfirmasi. HANYA membaca database. Urutan keluaran = urutan berkas."""
    from dependencies import has_permission
    from entity_scope import allowed_entities_for
    from routers.manual_receipt import _lihat_hpp
    from services import adaptasi_service, group_partner_service as grp, line_scope
    from services import kode_produk_service as kps
    from services import warehouse_scope_service as whscope
    from services.book_date import tanggal_buku
    from services.catalog_rules import batas_pilihan, pemasok_di_varian
    from services import varian_pemasok_service as vps
    from services.grade_variant_service import _kode_warna
    from services.manual_receipt_service import MAKS_BARIS as MAKS_BARIS_BMM, MAKS_ROLL
    import domain_registry as dr

    izin = {"supplier_create": await has_permission(user, "supplier", "create"),
            "product_create": await has_permission(user, "product", "create")}
    boleh_hpp = _lihat_hpp(user)
    allowed = set(await allowed_entities_for(user))
    ents = [e async for e in db.business_entities.find(
        {"status": {"$in": ["active", None]}}, {"_id": 0, "id": 1, "legal_name": 1, "short_name": 1, "kode_produk": 1,
                                               "kode_produk_lama": 1, "doc_prefix": 1, "code": 1})]
    cats = [c async for c in db.product_categories.find({"status": {"$ne": "inactive"}},
                                                        {"_id": 0, "id": 1, "name": 1, "code": 1, "kode2": 1})]
    sups = [s async for s in db.suppliers.find({}, {"_id": 0})]
    mode: Dict[str, bool] = {}
    cek_grup: Dict[Tuple[str, str], str] = {}
    cek_lini: Dict[Tuple[str, str, str], str] = {}
    induk_cache: Dict[Tuple[str, str, str], Tuple[Optional[Dict[str, Any]], str]] = {}

    hasil: List[Dict[str, Any]] = []       # per baris: {mentah, isi, status, alasan, kunci…}
    pemasok: Dict[Tuple[str, str], Dict[str, Any]] = {}
    artikel: Dict[Tuple, Dict[str, Any]] = {}

    async def pt_dari(m: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], str]:
        ent, alasan = _cari_pt(m.get("pt") or "", ents)
        if not ent:
            return None, alasan
        nama_pt = ent.get("short_name") or ent.get("legal_name") or ent["id"]
        if ent["id"] not in allowed:
            return None, f"PT {nama_pt} di luar PT yang ditugaskan ke akun Anda."
        if ent["id"] not in mode:
            mode[ent["id"]] = await adaptasi_service.mode_aktif(ent["id"])
        if not mode[ent["id"]]:
            return None, f"Mode adaptasi PT {nama_pt} mati — Barang Masuk Manual tidak bisa dicatat."
        if not whscope.is_usable(gudang, ent["id"]):
            return None, f"Gudang {gudang.get('name') or gudang['id']} tidak boleh dipakai PT {nama_pt}."
        return ent, ""

    for m in mentah:
        b: Dict[str, Any] = {"m": m, "status": "ditolak", "alasan": "", "isi": None}
        hasil.append(b)
        isi, alasan = _periksa_isian(m, boleh_hpp)
        if not isi:
            b["alasan"] = alasan
            continue
        b["isi"] = isi
        ent, alasan = await pt_dari(m)
        if not ent:
            b["alasan"] = alasan
            continue
        pt = ent["id"]
        b["pt"] = pt
        # Pemasok dokumen (kolom SUPLIER/Keterangan): ada di master atau baru.
        kp = (pt, kunci_nama(isi["pemasok"]))
        if kp not in pemasok:
            sup, alasan = _cari_pemasok(isi["pemasok"], pt, sups)
            if not sup and not alasan:
                if kp not in cek_grup:
                    try:
                        await grp.assert_new_supplier_allowed(isi["pemasok"], "", host_entity_id=pt)
                        cek_grup[kp] = ""
                    except HTTPException as exc:
                        cek_grup[kp] = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
                alasan = cek_grup[kp]
            if alasan:
                b["alasan"] = alasan
                continue
            pemasok[kp] = {"nama": sup["name"] if sup else isi["pemasok"], "pt": pt,
                           "pt_kode": ent.get("kode_produk") or "", "status": "ada" if sup else "baru", "sup": sup,
                           "asal": set()}
        p = pemasok[kp]
        b["kp"] = kp
        # Barang: lewat Kode Barang (produk yang sudah ada) atau lewat nama + pemasok + PT (induk ada/baru).
        if m.get("kode_barang"):
            hit = await kps.produk_lewat_kode(m["kode_barang"])
            prod = await db.products.find_one({"id": hit["produk"]["id"]}, {"_id": 0}) if hit else None
            if not prod:
                b["alasan"] = (f"Kode Barang “{m['kode_barang']}” tidak ditemukan di master produk — kosongkan kolom itu "
                               "untuk barang baru.")
                continue
            if (prod.get("status") or "active") != "active" or prod.get("is_active") is False:
                b["alasan"] = f"Produk {prod.get('sku')} nonaktif — aktifkan dulu di Data SKU."
                continue
            tpl = await db.product_templates.find_one({"id": prod.get("template_id")}, {"_id": 0}) \
                if prod.get("template_id") else None
            ka = ("tpl", tpl["id"]) if tpl else ("prod", prod["id"])
            if ka not in artikel:
                asal_brg = prod if pemasok_di_varian(tpl) else tpl or prod
                artikel[ka] = await _entri_artikel("ada", pt, ent, tpl or prod, tpl, None, kp, "",
                                                   asal_brg.get("origin") or "", asal_brg.get("supplier") or p["nama"])
            a = artikel[ka]
            kv = ("prod", prod["id"])
            a["varian"].setdefault(kv, {"warna": prod.get("color") or isi["warna"], "grade": isi["grade"],
                                        "status": "ada", "prod": prod})
            b.update(ka=ka, kv=kv)
            b["status"] = "masuk"
            continue
        kel = m.get("kelompok") or m.get("lembar") or ""
        kat = _cari_kategori(kel, cats)
        if not kat:
            b["alasan"] = f"Kategori “{kel}” tidak dikenal — samakan Kelompok/nama lembar dengan master Kategori Produk."
            continue
        sup = p["sup"]
        tpl, alasan = None, ""
        if sup:
            ki = (pt, isi["nama"].casefold(), sup["id"])
            if ki not in induk_cache:
                induk_cache[ki] = await _cari_induk(isi["nama"], pt, sup)
            tpl, alasan = induk_cache[ki]
        if alasan:
            b["alasan"] = alasan
            continue
        if tpl:
            nama_kat = str(tpl.get("category") or "")
            asal_tpl = (vps.entri(tpl, kps.identitas_pemasok(sup)) or tpl).get("asal" if pemasok_di_varian(tpl) else "origin")
            if nama_kat.casefold() != str(kat.get("name") or "").casefold() or asal_tpl != isi["asal"]:
                b["alasan"] = (f"Induk “{tpl.get('name')}” ({tpl.get('sku_prefix')}) sudah ada dengan kategori "
                               f"{nama_kat or '-'} / asal {asal_tpl or '-'} — berkas: {kat.get('name')} / "
                               f"{isi['asal']}.")
                continue
            if (tpl.get("status") or "active") != "active":
                b["alasan"] = f"Induk {tpl.get('sku_prefix')} berstatus {tpl.get('status')} — aktifkan dulu."
                continue
            if not _sumbu(tpl, "color"):
                b["alasan"] = f"Induk {tpl.get('sku_prefix')} tanpa sumbu Warna — varian warna tidak bisa ditambah lewat impor."
                continue
            ka = ("tpl", tpl["id"])
        else:
            ka = ("baru", pt, kp[1], isi["nama"].casefold())
            # Induk baru — bagian pembentuk kode harus lengkap sebelum nomor dikonsumsi (pesan per bagian).
            if not str(ent.get("kode_produk") or "").strip():
                b["alasan"] = (f"Kode produk PT {ent.get('short_name') or pt} belum diisi — isi dulu di Pengaturan › "
                               "Perusahaan (PT) › Profil PT.")
                continue
            if not str(kat.get("kode2") or "").strip():
                b["alasan"] = f"Kode kategori {kat.get('name')} belum diisi — isi dulu di master Kategori Produk."
                continue
            if sup and not str(sup.get("kode_singkat") or "").strip():
                b["alasan"] = (f"Kode singkat pemasok {sup.get('name')} belum diisi — isi dulu di master Pemasok, lalu "
                               "pratinjau ulang.")
                continue
            fabric, lini, motif = _jenis_kain(kel, kat)
            kl = (pt, lini, fabric)
            if kl not in cek_lini:
                try:
                    await line_scope.normalize_product({"line_code": lini, "fabric_type": fabric}, entity_id=pt)
                    line_scope.assert_can_order(user, {"line_code": lini, "name": isi["nama"]})
                    cek_lini[kl] = ""
                except HTTPException as exc:
                    cek_lini[kl] = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
            if cek_lini[kl]:
                b["alasan"] = cek_lini[kl]
                continue
            cek = dr.validate_product({"name": isi["nama"], "category": kat.get("name"), "fabric_type": fabric,
                                       "stage": "finished", "motif": motif, "base_unit": SATUAN,
                                       "lebar": isi["lebar"] or LEBAR_PERKIRAAN,
                                       "gramasi": isi["gramasi"] or GRAMASI_PERKIRAAN})
            if cek["errors"]:
                b["alasan"] = "Induk baru tidak sah: " + " ".join(cek["errors"])
                continue
        if ka not in artikel:
            artikel[ka] = await _entri_artikel("ada" if tpl else "baru", pt, ent,
                                               tpl or {"name": isi["nama"], "category": kat.get("name")}, tpl, kat, kp,
                                               kel, isi["asal"], p["nama"])
        a = artikel[ka]
        if a.get("kat") is None:
            a.update(kat=kat, kelompok=kel)
        # Warna: kode opsi (bawaan sumbu) — label berbeda berkode sama → bentrok (dua warna jadi satu varian).
        kw = isi["kode_warna"]
        opsi = _opsi_warna(_sumbu(tpl, "color"), isi["warna"]) if tpl else None
        if opsi:
            kw = str(opsi.get("code") or "").upper()
            label = opsi.get("label") or isi["warna"]
        else:
            label = a["warna_label"].get(kw, isi["warna"])
            if label.casefold() != isi["warna"].casefold():
                b["alasan"] = (f"Warna “{isi['warna']}” berkode sama ({kw}) dengan warna “{label}” di artikel yang sama — "
                               "bedakan penulisannya.")
                continue
            baru_warna = kw not in a["warna_label"]
            ada_opsi = len((_sumbu(tpl, "color") or {}).get("options") or []) if tpl else 0
            maks = batas_pilihan(tpl)
            if baru_warna and ada_opsi + len(a["warna_label"]) + 1 > maks:
                b["alasan"] = f"Artikel “{a['nama']}” sudah {maks} warna — buat induk baru untuk warna lain."
                continue
            a["warna_label"].setdefault(kw, isi["warna"])
        if kw not in a["warna_urut"]:
            a["warna_urut"].append(kw)
        kv = ("warna", kw, isi["grade"])
        if kv not in a["varian"]:
            prod = None
            if tpl:
                milik = kps.identitas_pemasok(sup) if pemasok_di_varian(tpl) else ""
                cocok = [x for x in a["anak"] if _kode_warna(x, tpl) == kw and vps.identitas_varian(x) == milik
                         and str(x.get("grade") or GRADE_A).strip().upper() == isi["grade"]]
                if len(cocok) > 1:
                    b["alasan"] = (f"Varian {a['nama']} {label} grade {isi['grade']} ganda "
                                   f"({', '.join(x.get('sku') or x['id'] for x in cocok)}) — rapikan dulu di Data SKU.")
                    continue
                prod = cocok[0] if cocok else None
                if prod and ((prod.get("status") or "active") != "active" or prod.get("is_active") is False):
                    b["alasan"] = f"Varian {prod.get('sku')} nonaktif — aktifkan dulu di Data SKU."
                    continue
            a["varian"][kv] = {"warna": label, "grade": isi["grade"], "status": "ada" if prod else "baru", "prod": prod}
        b.update(ka=ka, kv=kv)
        b["status"] = "masuk"

    # Pemasok baru bernama sama di dua PT → kode singkat per identitas tidak bisa dibagi: hanya PT pertama.
    pt_baru: Dict[str, str] = {}
    for b in hasil:
        if b["status"] == "masuk" and pemasok[b["kp"]]["status"] == "baru":
            pt0 = pt_baru.setdefault(b["kp"][1], b["pt"])
            if pt0 != b["pt"]:
                b["status"], b["alasan"] = "ditolak", (f"Pemasok baru “{pemasok[b['kp']]['nama']}” juga dipakai PT lain di "
                                                       "berkas ini — impor per PT (satu PT per berkas).")

    # Dilewati: sama persis dengan BMM sebelumnya (varian + lot + yard per roll terurut).
    pids = sorted({artikel[b["ka"]]["varian"][b["kv"]]["prod"]["id"] for b in hasil if b["status"] == "masuk"
                   and artikel[b["ka"]]["varian"][b["kv"]]["prod"]})
    dobel = await _peta_dobel(pids)
    for b in hasil:
        if b["status"] != "masuk":
            continue
        v = artikel[b["ka"]]["varian"][b["kv"]]
        if v["prod"]:
            hit = dobel.get((v["prod"]["id"], b["isi"]["lot"], tuple(sorted(b["isi"]["yards"]))))
            if hit:
                b["status"], b["alasan"] = "dilewati", _alasan_dobel(*hit)

    # ── Keluaran dari baris MASUK saja (baris ditolak/dilewati tidak membuat apa pun) ──
    masuk = [b for b in hasil if b["status"] == "masuk"]
    terpakai = await _kode_terpakai()
    yy = tanggal_buku()[2:4]
    urut_pakai: Dict[Tuple[str, str], int] = {}
    out_pemasok: List[Dict[str, Any]] = []
    for kp in dict.fromkeys(b["kp"] for b in masuk):
        p = pemasok[kp]
        s = p["sup"]
        if s:
            kode = s.get("kode_singkat") or None
            out_pemasok.append({"nama": s.get("name") or p["nama"], "pt": p["pt"], "pt_kode": p["pt_kode"],
                                "status": "ada", "supplier_id": s["id"],
                                "kode_singkat": kode, "kode_usulan": kode, "butuh_izin": False})
        else:
            usul = usul_kode(p["nama"], terpakai)
            terpakai.add(usul)
            p["usul"] = usul
            out_pemasok.append({"nama": p["nama"], "pt": p["pt"], "pt_kode": p["pt_kode"], "status": "baru",
                                "supplier_id": None,
                                "kode_singkat": None, "kode_usulan": usul or None,
                                "butuh_izin": not izin["supplier_create"]})
        p["asal"] = {b["isi"]["asal"] for b in masuk if b["kp"] == kp}
    out_artikel: List[Dict[str, Any]] = []
    for ka in dict.fromkeys(b["ka"] for b in masuk):
        a = artikel[ka]
        rows = [b for b in masuk if b["ka"] == ka]
        tpl = a["tpl"]
        lebar = next((b["isi"]["lebar"] for b in rows if b["isi"]["lebar"] is not None), None)
        gramasi = next((b["isi"]["gramasi"] for b in rows if b["isi"]["gramasi"] is not None), None)
        a["lebar"] = lebar if lebar is not None else LEBAR_PERKIRAAN
        a["gramasi"] = gramasi if gramasi is not None else GRAMASI_PERKIRAAN
        a["perkiraan"] = a["status"] == "baru" and (lebar is None or gramasi is None)
        if a["status"] == "baru":
            kat2 = str(a["kat"].get("kode2") or "")
            ku = (a["pt"], kat2)
            if ku not in urut_pakai:
                urut_pakai[ku] = await kps.urut_terakhir(a["pt"], {"pt": a["pt_kode"], "kat": kat2, "yy": yy})
            urut_pakai[ku] += 1
            sup = pemasok[a["kp"]]["sup"]
            bagian = {"pt": a["pt_kode"], "kat": kat2, "yy": yy, "asal": kps.ASAL[a["asal"]],
                      "sup": (sup or {}).get("kode_singkat") or "???"}
            awalan = kps.rakit_artikel(bagian, urut_pakai[ku])
            prefix = kps.rakit_artikel({**bagian, "asal": "", "sup": ""}, urut_pakai[ku]) if await vps.dibuka(a["pt"]) else awalan
            dipakai = {b["kv"][1] for b in rows if b["kv"][0] == "warna"}
            nomor = {kw: i for i, kw in enumerate([kw for kw in a["warna_urut"] if kw in dipakai], start=1)}
        else:
            prefix = awalan = (tpl or {}).get("sku_prefix") or ""
            nomor = await _nomor_warna(a, rows)
            if tpl and pemasok_di_varian(tpl) and (e := vps.entri(tpl, kps.identitas_pemasok(pemasok[a["kp"]]["sup"]))):
                awalan = kps.awalan_pemasok(prefix, kps.ASAL[e["asal"]], e["kode"])
        a["prefix"] = prefix
        out_var: List[Dict[str, Any]] = []
        for kv in dict.fromkeys(b["kv"] for b in rows):
            v = a["varian"][kv]
            vr = [b for b in rows if b["kv"] == kv]
            if v["prod"]:
                kode = v["prod"].get("sku") or ""
                perk = kode
            else:
                kode = None
                # P-14 (24 Des) — kode varian baru selalu berakhiran grade, termasuk A (`…-001-A`), sama dengan
                # penyusun kode `kode_produk_service.kode_varian` yang dipakai saat varian dibuat.
                perk = f"{awalan}-{nomor.get(kv[1], 0):03d}-{v['grade'] or GRADE_A}"
            out_var.append({"warna": v["warna"], "grade": v["grade"], "status": v["status"],
                            "product_id": v["prod"]["id"] if v["prod"] else None, "kode": kode, "kode_perkiraan": perk,
                            "roll": sum(b["isi"]["roll"] for b in vr),
                            "yard": round(sum(b["isi"]["yard"] for b in vr), 4)})
        butuh = (a["status"] == "baru" or any(v["status"] == "baru" for v in out_var)) and not izin["product_create"]
        out_artikel.append({"pt": a["pt"], "pt_kode": a["pt_kode"], "nama": a["nama"], "kategori": a["kategori"],
                            "asal": a["asal"], "pemasok_nama": a["pemasok_nama"], "status": a["status"],
                            "template_id": tpl["id"] if tpl else None, "kode": (tpl or {}).get("sku_prefix") or None,
                            "kode_perkiraan": prefix, "lebar_perkiraan": a["status"] == "baru" and lebar is None,
                            "gramasi_perkiraan": a["status"] == "baru" and gramasi is None, "butuh_izin": butuh,
                            "varian": out_var})
    # Dokumen: satu per (PT, pemasok, gudang); dipecah bila melewati batas baris/roll satu BMM.
    out_dok: List[Dict[str, Any]] = []
    dalam_dok: List[Dict[str, Any]] = []
    for kp in dict.fromkeys(b["kp"] for b in masuk):
        rows = [b for b in masuk if b["kp"] == kp]
        potong: List[List[Dict[str, Any]]] = [[]]
        for b in rows:
            cur = potong[-1]
            if cur and (len(cur) + 1 > MAKS_BARIS_BMM or sum(x["isi"]["roll"] for x in cur) + b["isi"]["roll"] > MAKS_ROLL):
                potong.append([])
            potong[-1].append(b)
        for grp_rows in potong:
            out_dok.append({"pt": kp[0], "pt_kode": pemasok[kp]["pt_kode"], "pemasok_nama": pemasok[kp]["nama"],
                            "gudang_id": gudang["id"],
                            "baris": len(grp_rows), "roll": sum(b["isi"]["roll"] for b in grp_rows),
                            "yard": round(sum(b["isi"]["yard"] for b in grp_rows), 4)})
            dalam_dok.append({"kp": kp, "rows": grp_rows})
    out_baris = []
    for b in hasil:
        m, isi = b["m"], b["isi"] or {}
        n_roll = angka(m.get("total_roll"))
        n_yard = angka(m.get("total_yard"))
        lain = kemasan_bukan_yard(m.get("kemasan"))   # G1-I (X1-19) — peringatan, baris tetap diproses
        out_baris.append({"lembar": m.get("lembar"), "baris": m.get("baris"), "status": b["status"], "alasan": b["alasan"],
                          "pt": m.get("pt") or "", "artikel": m.get("nama") or "", "warna": m.get("warna") or "",
                          "pemasok": m.get("pemasok") or "",
                          "roll": isi.get("roll", int(n_roll) if n_roll is not None and n_roll.is_integer() else 0),
                          "yard": isi.get("yard", n_yard or 0.0), "lot": m.get("lot") or LOT_BAWAAN,
                          **({"kemasan_lain": lain} if lain else {})})
    hit = {s: sum(1 for b in hasil if b["status"] == s) for s in ("masuk", "dilewati", "ditolak")}
    ringkasan = {"baris": len(hasil), **hit, "roll": sum(b["isi"]["roll"] for b in masuk),
                 "yard": round(sum(b["isi"]["yard"] for b in masuk), 4),
                 "pemasok_baru": sum(1 for p in out_pemasok if p["status"] == "baru"),
                 "induk_baru": sum(1 for a in out_artikel if a["status"] == "baru"),
                 "varian_baru": sum(1 for a in out_artikel for v in a["varian"] if v["status"] == "baru"),
                 "dokumen": len(out_dok)}
    publik = {"ringkasan": ringkasan, "pemasok": out_pemasok, "artikel": out_artikel, "baris": out_baris,
              "dokumen": out_dok}
    return {**publik, "sidik": sidik(publik), "izin": izin,
            "_dalam": {"pemasok": pemasok, "artikel": artikel, "dokumen": dalam_dok, "masuk": masuk}}


async def _entri_artikel(status: str, pt: str, ent: Dict[str, Any], src: Dict[str, Any], tpl: Optional[Dict[str, Any]],
                         kat: Optional[Dict[str, Any]], kp: Tuple[str, str], kelompok: str, asal: str,
                         pemasok_nama: str) -> Dict[str, Any]:
    """Entri artikel rencana (bentuk sama untuk jalur Kode Barang dan jalur nama); induk yang ada membawa variannya."""
    return {"pt": pt, "pt_kode": ent.get("kode_produk") or "", "nama": src.get("name") or "",
            "kategori": src.get("category") or (kat or {}).get("name") or "", "kat": kat, "asal": asal,
            "pemasok_nama": pemasok_nama, "kp": kp, "status": status, "tpl": tpl, "kelompok": kelompok, "varian": {},
            "warna_urut": [], "warna_label": {},
            "anak": [x async for x in db.products.find({"template_id": tpl["id"]}, {"_id": 0})] if tpl else []}


async def _nomor_warna(a: Dict[str, Any], rows: List[Dict[str, Any]]) -> Dict[str, int]:
    """Induk yang ada: kode warna → nomor warna (warna yang sudah bervarian memakai nomornya; warna baru = nomor
    berikutnya, urut berkas) — hanya untuk kode perkiraan."""
    from services import kode_produk_service as kps
    from services.grade_variant_service import _kode_warna
    tpl = a["tpl"]
    nomor: Dict[str, int] = {}
    for x in a.get("anak") or []:
        if int(x.get("nomor_warna") or 0) > 0:
            nomor.setdefault(_kode_warna(x, tpl), int(x["nomor_warna"]))
    berikut = max(int(tpl.get("nomor_warna_terakhir") or 0), await kps.nomor_warna_berikut(tpl["id"]) - 1)
    for b in rows:
        kw = b["kv"][1] if b["kv"][0] == "warna" else None
        if kw and kw not in nomor:
            berikut += 1
            nomor[kw] = berikut
    return nomor


def sidik(publik: Dict[str, Any]) -> str:
    """Sidik isi rencana yang menentukan tulisan (status, id master, isi baris & dokumen) — TANPA kode perkiraan/usulan
    (nomor urut bisa bergeser oleh penyimpan lain tanpa mengubah apa yang akan dibuat)."""
    inti = {
        "baris": [(b["lembar"], b["baris"], b["status"], b["alasan"], b["roll"], b["yard"], b["lot"])
                  for b in publik["baris"]],
        "pemasok": [(p["pt"], kunci_nama(p["nama"]), p["status"], p["supplier_id"], p["kode_singkat"])
                    for p in publik["pemasok"]],
        "artikel": [(a["pt"], a["nama"], a["status"], a["template_id"],
                     [(v["warna"], v["grade"], v["status"], v["product_id"], v["roll"], v["yard"]) for v in a["varian"]])
                    for a in publik["artikel"]],
        "dokumen": [(d["pt"], d["pemasok_nama"], d["gudang_id"], d["baris"], d["roll"], d["yard"])
                    for d in publik["dokumen"]],
    }
    return hashlib.sha256(json.dumps(inti, sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


# ─── Pratinjau ───────────────────────────────────────────────────────────────────────────────────────────────────────
async def _gudang(user: Dict[str, Any], warehouse_id: str) -> Dict[str, Any]:
    from services import location_scope
    wid = str(warehouse_id or "").strip()
    if not wid:
        raise _galat(400, "GUDANG_WAJIB", "Pilih gudang tujuan barang masuk.")
    wh = await db.warehouses.find_one({"id": wid}, {"_id": 0})
    if not wh:
        raise _galat(404, "GUDANG_TIDAK_ADA", "Gudang tidak ditemukan.")
    if wh.get("active") is False:
        raise _galat(400, "GUDANG_NONAKTIF", f"Gudang {wh.get('name') or wid} NONAKTIF — pilih gudang lain.")
    try:
        await location_scope.assert_warehouse(user, wid, "mencatat Barang Masuk Manual di gudang ini")
    except HTTPException as exc:
        raise _galat(403, "GUDANG_DI_LUAR_LOKASI", exc.detail if isinstance(exc.detail, str) else str(exc.detail)) \
            from exc
    return wh


def _publik(r: Dict[str, Any]) -> Dict[str, Any]:
    return {k: r[k] for k in ("ringkasan", "pemasok", "artikel", "baris", "dokumen")}


async def pratinjau(isi: bytes, nama_berkas: str, warehouse_id: str, user: Dict[str, Any]) -> Dict[str, Any]:
    """`POST …/import/preview` — tidak menulis apa pun selain token pratinjau."""
    gudang = await _gudang(user, warehouse_id)
    berkas = baca_berkas(isi, nama_berkas)
    r = await susun_rencana(berkas["baris"], user, gudang)
    token = AWALAN_TOKEN + uuid.uuid4().hex
    sekarang = _sekarang()
    await db[KOLEKSI_TOKEN].delete_many({"simpan_sampai": {"$lt": sekarang.isoformat()}})
    await db[KOLEKSI_TOKEN].insert_one({
        "_id": token, "id": token, "user_id": user.get("id"), "sha256": berkas["sha256"], "warehouse_id": gudang["id"],
        "nama_berkas": (nama_berkas or "")[:200], "lembar": berkas["lembar"], "baris_mentah": berkas["baris"],
        "sidik": r["sidik"], "status": "pratinjau", "error": None, "hasil": None, "created_at": sekarang.isoformat(),
        "kedaluwarsa": (sekarang + timedelta(minutes=TTL_MENIT)).isoformat(),
        "simpan_sampai": (sekarang + timedelta(hours=SIMPAN_JAM)).isoformat()})
    return {"token": token, "berkas": {"nama": nama_berkas, "sha256": berkas["sha256"], "lembar": berkas["lembar"]},
            "gudang": {"id": gudang["id"], "nama": gudang.get("name") or gudang.get("code") or gudang["id"]},
            "kedaluwarsa": (sekarang + timedelta(minutes=TTL_MENIT)).isoformat(), **_publik(r)}


# ─── Konfirmasi ──────────────────────────────────────────────────────────────────────────────────────────────────────
async def _periksa_kode(r: Dict[str, Any], kode_map: Dict[str, str]) -> Dict[Tuple[str, str], str]:
    """Kode singkat tiap pemasok baru: wajib, format, tidak ganda di permintaan, belum dipakai/diklaim pemasok lain."""
    from services import kode_produk_service as kps
    peta = {kunci_nama(k): str(v or "").strip().upper() for k, v in (kode_map or {}).items()}
    out: Dict[Tuple[str, str], str] = {}
    for kp, p in r["_dalam"]["pemasok"].items():
        if p["status"] != "baru" or not any(b["kp"] == kp for b in r["_dalam"]["masuk"]):
            continue
        kode = peta.get(kunci_nama(p["nama"]), "")
        if not kode:
            raise _galat(400, "KODE_PEMASOK_WAJIB", f"Kode singkat pemasok baru “{p['nama']}” wajib diisi (3 huruf/angka"
                                                    f"{', mis. ' + p['usul'] if p.get('usul') else ''}).",
                         pemasok=p["nama"])
        if not kps.KODE_PEMASOK_RE.match(kode):
            raise _galat(400, "KODE_PEMASOK_TIDAK_SAH", f"Kode singkat “{kode}” untuk {p['nama']} tidak sah: harus 3 "
                                                        "huruf/angka A–Z 0–9, mis. ABC.", pemasok=p["nama"])
        if kode in out.values():
            raise _galat(400, "KODE_PEMASOK_TIDAK_SAH", f"Kode singkat “{kode}” diisi untuk dua pemasok baru — tiap "
                                                        "pemasok perlu kode sendiri.", pemasok=p["nama"])
        lain = await kps.pemakai_kode_lain(kode, "")
        klaim = await db[kps.KOLEKSI_KLAIM].find_one({"_id": kode}, {"_id": 1})
        if lain or klaim:
            siapa = f" “{lain.get('name')}”" if lain else ""
            raise _galat(409, "KODE_SUDAH_DIPAKAI", f"Kode singkat “{kode}” sudah dipakai pemasok lain{siapa} — pilih "
                                                    f"kode lain untuk {p['nama']}.", pemasok=p["nama"])
        out[kp] = kode
    return out


async def _muat_token(token: str, user: Dict[str, Any]) -> Dict[str, Any]:
    tok = await db[KOLEKSI_TOKEN].find_one({"_id": str(token or "")})
    if not tok or tok.get("user_id") != user.get("id"):
        raise _galat(409, "TOKEN_KEDALUWARSA", "Pratinjau impor tidak ditemukan atau sudah kedaluwarsa — unggah ulang "
                                               "berkasnya.")
    return tok


async def konfirmasi(token: str, kode_map: Dict[str, str], user: Dict[str, Any]) -> Dict[str, Any]:
    """`POST …/import/confirm` — buat pemasok/induk/varian baru dan DRAF BMM sesuai pratinjau (lihat docstring modul)."""
    from dependencies import denied
    tok = await _muat_token(token, user)
    if tok.get("status") == "selesai":
        return tok["hasil"]
    if tok.get("status") == "memproses":
        raise _galat(409, "SEDANG_DIPROSES", "Impor ini sedang diproses — tunggu sebentar lalu muat ulang.")
    if str(tok.get("kedaluwarsa") or "") < _sekarang().isoformat():
        raise _galat(409, "TOKEN_KEDALUWARSA", f"Pratinjau impor sudah lebih dari {TTL_MENIT} menit — unggah ulang "
                                               "berkasnya.")
    gudang = await _gudang(user, tok["warehouse_id"])
    r = await susun_rencana(tok.get("baris_mentah") or [], user, gudang)
    if r["sidik"] != tok.get("sidik"):
        ulang = await db[KOLEKSI_TOKEN].find_one({"_id": tok["_id"]}, {"status": 1, "hasil": 1})
        if (ulang or {}).get("status") == "selesai":
            return ulang["hasil"]
        raise _galat(409, "DATA_BERUBAH", "Stok atau master (pemasok, produk, BMM) berubah sejak pratinjau — pratinjau "
                                          "ulang berkasnya.")
    if not r["_dalam"]["masuk"]:
        raise _galat(400, "TIDAK_ADA_BARIS", "Tidak ada baris yang bisa dimasukkan (semua dilewati/ditolak).")
    if r["ringkasan"]["pemasok_baru"] and not r["izin"]["supplier_create"]:
        raise denied([("supplier", "create")], note="Impor ini membuat pemasok baru.")
    if (r["ringkasan"]["induk_baru"] or r["ringkasan"]["varian_baru"]) and not r["izin"]["product_create"]:
        raise denied([("product", "create")], note="Impor ini membuat induk/varian produk baru.")
    kode = await _periksa_kode(r, kode_map)
    klaim = await db[KOLEKSI_TOKEN].find_one_and_update(
        {"_id": tok["_id"], "status": "pratinjau"}, {"$set": {"status": "memproses", "mulai": now_iso()}})
    if not klaim:
        ulang = await db[KOLEKSI_TOKEN].find_one({"_id": tok["_id"]}, {"status": 1, "hasil": 1})
        if (ulang or {}).get("status") == "selesai":
            return ulang["hasil"]
        raise _galat(409, "SEDANG_DIPROSES", "Impor ini sedang diproses — tunggu sebentar lalu muat ulang.")
    try:
        hasil = await _terapkan(r, kode, user, gudang, tok)
    except BaseException as exc:
        det = getattr(exc, "detail", None)
        await db[KOLEKSI_TOKEN].update_one({"_id": tok["_id"], "status": "memproses"}, {"$set": {
            "status": "pratinjau", "error": str(det if det is not None else exc)[:1000], "gagal_at": now_iso()}})
        raise
    await db[KOLEKSI_TOKEN].update_one({"_id": tok["_id"]}, {"$set": {"status": "selesai", "hasil": hasil,
                                                                      "selesai_at": now_iso()}})
    return hasil


async def _terapkan(r: Dict[str, Any], kode: Dict[Tuple[str, str], str], user: Dict[str, Any], gudang: Dict[str, Any],
                    tok: Dict[str, Any]) -> Dict[str, Any]:
    """Tulis berurutan lewat lapisan layanan: pemasok baru → induk baru → varian baru → draf BMM → audit ringkas."""
    from dependencies import audit
    d = r["_dalam"]
    berkas = tok.get("nama_berkas") or "berkas impor"
    dibuat = {"pemasok": 0, "induk": 0, "varian": 0}
    sup_doc: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for kp in dict.fromkeys(b["kp"] for b in d["masuk"]):
        p = d["pemasok"][kp]
        if p["sup"]:
            sup_doc[kp] = p["sup"]
            continue
        try:
            sup_doc[kp] = await buat_pemasok(
                nama=p["nama"], kode=kode[kp], entity_id=p["pt"], aktor=user,
                origin_type="import" if p["asal"] == {"impor"} else "local",
                goods_type="Kain",
                notes=f"Dibuat dari impor Excel Barang Masuk Manual ({berkas[:120]}).",
                created_by=user.get("name") or "")
        except HTTPException as exc:
            teks_galat = exc.detail if isinstance(exc.detail, str) else ""
            if exc.status_code == 409 and "Kode singkat" in teks_galat:
                raise _galat(409, "KODE_SUDAH_DIPAKAI", teks_galat, pemasok=p["nama"]) from exc
            raise
        dibuat["pemasok"] += 1
    produk: Dict[Tuple[Tuple, Tuple], str] = {}
    for ka in dict.fromkeys(b["ka"] for b in d["masuk"]):
        a = d["artikel"][ka]
        rows = [b for b in d["masuk"] if b["ka"] == ka]
        kvs = list(dict.fromkeys(b["kv"] for b in rows))
        for kv in kvs:
            if kv[0] == "prod":
                produk[(ka, kv)] = kv[1]
        perlu = [kv for kv in kvs if kv[0] == "warna" and a["varian"][kv]["status"] == "baru"]
        if a["status"] == "baru":
            tpl = await buat_induk(_isian_induk(a, rows, sup_doc[a["kp"]], perlu, berkas), user, a["pt"])
            dibuat["induk"] += 1
        else:
            tpl = await db.product_templates.find_one({"id": a["tpl"]["id"]}, {"_id": 0}) if a["tpl"] else None
        if tpl is None:
            continue
        if perlu:
            dibuat["varian"] += await _pastikan_varian(tpl, [(kv[1], a["varian"][kv]["warna"], kv[2]) for kv in perlu],
                                                       user, a["pt"], supplier_id=sup_doc[a["kp"]]["id"])
        if any(kv[0] == "warna" for kv in kvs):
            peta = await _peta_varian(tpl["id"], sup_doc[a["kp"]])
            for kv in kvs:
                if kv[0] == "warna":
                    pid = peta.get((kv[1], kv[2]))
                    if not pid:
                        raise _galat(500, "VARIAN_TIDAK_TERBENTUK", f"Varian {a['nama']} {a['varian'][kv]['warna']} grade "
                                                                    f"{kv[2]} tidak terbentuk — pratinjau ulang.")
                    produk[(ka, kv)] = pid
    bmm: List[Dict[str, Any]] = []
    for dok in d["dokumen"]:
        sup = sup_doc[dok["kp"]]
        rows = dok["rows"]
        roll = sum(b["isi"]["roll"] for b in rows)
        yard = round(sum(b["isi"]["yard"] for b in rows), 4)
        catatan = (f"Impor Excel {berkas[:120]} — {len(rows)} baris, {roll} roll, {yd(yard)} yard. Draf dari impor "
                   f"(periksa lalu posting). [{tok['_id']}]")[:500]
        payload = {"warehouse_id": gudang["id"], "date": "", "supplier_name": sup.get("name") or "",
                   "supplier_id": sup["id"], "supplier_dn_number": "", "note": catatan,
                   "lines": [{"product_id": produk[(b["ka"], b["kv"])], "lot": b["isi"]["lot"], "grade": b["isi"]["grade"],
                              "unit": SATUAN, "unit_cost": b["isi"]["hpp"], "bin_id": None, "lengths": b["isi"]["yards"]}
                             for b in rows]}
        doc = await buat_draf_bmm(payload, user, dok["kp"][0])
        bmm.append({"id": doc["id"], "number": doc["number"], "status": doc["status"], "pemasok": sup.get("name") or "",
                    "roll": int(doc.get("total_rolls") or roll), "yard": yard})
    await _kabari_harga_kosong(list(dict.fromkeys(produk.values())), tok["_id"], berkas)
    hasil = {"bmm": bmm, "dibuat": dibuat, "dilewati": r["ringkasan"]["dilewati"]}
    for pt in dict.fromkeys(dok["kp"][0] for dok in d["dokumen"]):
        await audit(user.get("name", ""), "manual_receipt_import_confirmed", "manual_receipt_import", tok["_id"],
                    {"berkas": berkas, "sha256": tok.get("sha256"), "gudang": gudang["id"], "dibuat": dibuat,
                     "bmm": [b["number"] for b, dok in zip(bmm, d["dokumen"]) if dok["kp"][0] == pt],
                     "dilewati": r["ringkasan"]["dilewati"], "ditolak": r["ringkasan"]["ditolak"]},
                    scope_entity_id=pt)
    return hasil


#: G1-I (X1-18) — barang impor yang belum punya harga jual (ditolak masuk pesanan, `harga_pesanan`).
NOTIF_HARGA_KOSONG = "barang_impor_belum_ada_harga"


async def _kabari_harga_kosong(ids: List[str], token: str, berkas: str) -> None:
    """Pemegang izin ubah produk (per orang, sekali per impor) diberi tahu berapa barang impor ini yang harga jualnya
    masih kosong. Tandanya sendiri ada di produk (`needs_review`). Tidak pernah menggagalkan impor."""
    try:
        kosong = await db.products.find({"id": {"$in": ids}, "price": {"$in": [0, None]}},
                                        {"_id": 0, "name": 1, "sku": 1}).sort("name", 1).to_list(len(ids) or 1)
        if not kosong:
            return
        from services.notification_service import create_addressed
        contoh = ", ".join(p.get("name") or p.get("sku") or "-" for p in kosong[:3])
        await create_addressed(
            permission=("product", "update"), notif_type=NOTIF_HARGA_KOSONG, ref=token, dedupe_scope="ever",
            title=f"{len(kosong)} barang impor belum ada harga jual",
            body=(f"Dari impor {berkas[:80]}: {contoh}{' dan lainnya' if len(kosong) > 3 else ''}. Barang ini belum bisa "
                  "dipesan sampai harganya diisi di Data SKU atau Daftar Harga.")[:400],
            severity="warning", link="products-pricing")
    except Exception:  # noqa: BLE001 — pemberitahuan tidak boleh menggagalkan impor
        logger.exception("[bmm_impor] pemberitahuan harga kosong gagal dibuat (%s)", token)


def _isian_induk(a: Dict[str, Any], rows: List[Dict[str, Any]], sup: Dict[str, Any], perlu: List[Tuple],
                 berkas: str) -> Dict[str, Any]:
    """Isian `ProductTemplateCreate` induk baru: sumbu Warna (label PERSIS berkas, urut berkas) × Grade (urut mutu)."""
    import domain_registry as dr
    from schemas import ProductTemplateCreate
    from services.variant_axes import grade_sku_code
    fabric, lini, motif = _jenis_kain(a.get("kelompok") or "", a["kat"])
    warna = [kw for kw in a["warna_urut"] if any(kv[1] == kw for kv in perlu)]
    grades = sorted({kv[2] for kv in perlu}, key=lambda g: (dr.grade_rank(g) or 99, g))
    axes = [{"key": "color", "label": "Warna",
             "options": [{"code": kw, "label": a["warna_label"].get(kw) or kw, "value": "", "hex": ""} for kw in warna]},
            {"key": "grade", "label": "Grade",
             "options": [{"code": grade_sku_code(g), "label": g, "value": g, "hex": ""} for g in grades]}]
    perkiraan = (f" Lebar {a['lebar']:g} m & gramasi {a['gramasi']:g} g/m² PERKIRAAN (belum diukur; wajib untuk kain jadi) "
                 "— lengkapi di Master Produk." if a.get("perkiraan") else "")
    isi = ProductTemplateCreate(
        name=a["nama"], category=a["kat"].get("name") or a["kategori"], fabric_type=fabric, motif=motif, stage="finished", description="",
        base_unit=SATUAN, base_price=0, harga_pokok=0, gramasi=a["gramasi"], lebar=a["lebar"], pt_pendaftar=a["pt"],
        asal=a["asal"], supplier_id=sup["id"], axes=axes, line_code=lini, exclusivity="umum").model_dump()
    # PRODUK-1 — asal-usulnya catatan kerja, bukan keterangan produk: dulu nama berkas dan pemasok tampil di katalog dan kasir.
    isi["catatan_kerja"] = (f"Didaftarkan dari impor Excel Barang Masuk Manual ({berkas[:120]}), pemasok {sup.get('name')}."
                            f"{perkiraan} Harga jual belum diisi.")
    bawaan = {k: a[k] for k in ("lebar", "gramasi") if a.get("perkiraan") and all((b["isi"] or {}).get(k) is None for b in rows)}
    if bawaan:
        isi["perkiraan"] = bawaan
    return isi


async def _peta_varian(template_id: str, sup: Dict[str, Any]) -> Dict[Tuple[str, str], str]:
    """(kode warna, grade) → id varian aktif induk itu; artikel yang pemasoknya di varian (VP-1): hanya milik pemasok `sup`."""
    from services.catalog_rules import pemasok_di_varian
    from services.grade_variant_service import _kode_warna
    from services.kode_produk_service import identitas_pemasok
    from services.varian_pemasok_service import identitas_varian
    tpl = await db.product_templates.find_one({"id": template_id}, {"_id": 0}) or {}
    milik = identitas_pemasok(sup) if pemasok_di_varian(tpl) else ""
    out: Dict[Tuple[str, str], str] = {}
    async for p in db.products.find({"template_id": template_id}, {"_id": 0}):
        if identitas_varian(p) == milik and (p.get("status") or "active") == "active" and p.get("is_active") is not False:
            out.setdefault((_kode_warna(p, tpl), str(p.get("grade") or GRADE_A).strip().upper()), p["id"])
    return out


async def _pastikan_varian(tpl: Dict[str, Any], perlu: List[Tuple[str, str, str]], user: Dict[str, Any],
                           entity_id: str, supplier_id: str = "") -> int:
    """Varian (kode warna, label, grade) yang belum ada: pilihan warna/grade yang kurang ditambahkan ke sumbu induk (di
    dalam kunci induk), lalu generator varian dijalankan per kelompok warna berurutan dengan himpunan grade sama
    (kombinasi yang tidak diminta tidak ikut dibuat). → jumlah varian dibuat."""
    from services import catalog_rules
    from services import grade_variant_service as gvs
    from services.product_variant_service import family_lock
    tid = tpl["id"]
    nama = user.get("name", "")
    for g in dict.fromkeys(x[2] for x in perlu):
        cur = await db.product_templates.find_one({"id": tid}, {"_id": 0}) or {}
        gx = _sumbu(cur, "grade")
        if gx is None and g == GRADE_A:
            continue   # induk tanpa sumbu grade: varian warna saja = grade A (kode tetap berakhiran -A, P-14)
        if not _opsi_grade(gx, g):
            await gvs._pastikan_sumbu_grade(tid, g, nama)   # jalur KODE Task 7 (sumbu/pilihan grade di kunci induk)
    cur = await db.product_templates.find_one({"id": tid}, {"_id": 0}) or {}
    cx = _sumbu(cur, "color")
    kurang = [(kw, label) for kw, label in dict.fromkeys((x[0], x[1]) for x in perlu)
              if not _opsi_warna(cx, label) and not any(str(o.get("code") or "").upper() == kw
                                                        for o in (cx or {}).get("options") or [])]
    if kurang:
        async with family_lock(tid, "impor_bmm_warna", actor=nama):
            cur = await db.product_templates.find_one({"id": tid}, {"_id": 0}) or {}
            maks = catalog_rules.batas_pilihan(cur)
            axes = catalog_rules.normalize_axes(cur.get("axes") or [], maks)
            cx = next(a for a in axes if a["key"] == "color")
            for kw, label in kurang:
                if not _opsi_warna(cx, label):
                    cx["options"].append({"code": kw, "label": label, "value": "", "hex": ""})
            axes = catalog_rules.normalize_axes(axes, maks)
            await db.product_templates.update_one({"id": tid}, {"$set": {"axes": axes, "updated_at": now_iso()}})
    cur = await db.product_templates.find_one({"id": tid}, {"_id": 0}) or {}
    axes = catalog_rules.normalize_axes(cur.get("axes") or [], catalog_rules.batas_pilihan(cur))
    cx, gx = _sumbu({"axes": axes}, "color"), _sumbu({"axes": axes}, "grade")
    urut: List[Tuple[Dict[str, Any], List[str]]] = []
    for kw, label in dict.fromkeys((x[0], x[1]) for x in perlu):
        opsi = next(o for o in cx["options"] if o["code"] == kw or o["label"].casefold() == label.casefold())
        gr = sorted({x[2] for x in perlu if x[0] == kw})
        if urut and urut[-1][1] == gr:
            urut[-1][0].setdefault("_opsi", []).append(opsi)
        else:
            urut.append(({"_opsi": [opsi]}, gr))
    dibuat = 0
    for wadah, gr in urut:
        sumbu = []
        for ax in axes:
            if ax["key"] == "color":
                sumbu.append({**ax, "options": wadah["_opsi"]})
            elif ax["key"] == "grade":
                sumbu.append({**ax, "options": [_opsi_grade(gx, g) for g in gr]})
            else:
                sumbu.append(ax)
        res = await buat_varian(tid, user, entity_id, axes=sumbu, supplier_id=supplier_id)
        dibuat += int(res.get("created") or 0)
    return dibuat


# ─── Pembuat bersama (cermin router; dipakai juga skrip pendaftaran 22 Des) ──────────────────────────────────────────
async def buat_pemasok(*, nama: str, kode: str, entity_id: str, aktor: Dict[str, Any], origin_type: str = "local",
                       goods_type: str = "", notes: str = "", created_by: str = "") -> Dict[str, Any]:
    """Cermin `routers/suppliers.create_supplier` (KODE §5.1 / P-10): format & ganda kode → pagar pemasok grup → klaim
    ATOMIK kode singkat → nomor `SUP-` → tulis (gagal → klaim dilepas) → audit `supplier_created`."""
    from core_utils import new_id, safe_doc
    from dependencies import audit
    from routers.suppliers import _clean_bank, _next_supplier_code
    from schemas import SupplierCreate
    from services import group_partner_service as _grp, kode_produk_service as _kode
    from services.label_decoder_service import normalize_pattern as _normalize_label_pattern
    from services.return_policy_service import ORIGIN_TYPES, normalize_supplier_policy
    from services.text_normalize import nama_orang, nama_usaha
    from services.wilayah_service import normalize_location

    payload = SupplierCreate(name=nama, kode_singkat=kode, entity_id=entity_id, origin_type=origin_type,
                             goods_type=goods_type, notes=notes, created_by=created_by)
    if not payload.name.strip():
        raise HTTPException(status_code=400, detail="Nama supplier wajib diisi")
    kode_singkat = _kode.normalisasi_kode("pemasok", payload.kode_singkat)
    await _kode.tolak_kode_ganda("pemasok", kode_singkat)
    await _grp.assert_new_supplier_allowed(payload.name, payload.npwp, host_entity_id=payload.entity_id)
    sid = new_id("sup")
    prep = await _kode.siapkan_kode_pemasok({"id": sid}, kode_singkat) if kode_singkat else None
    try:
        code = await _next_supplier_code()
    except Exception:
        await _kode.batalkan_kode_pemasok(prep, kode_singkat)
        raise
    origin = (payload.origin_type or "local").strip().lower()
    if origin not in ORIGIN_TYPES:
        origin = "local"
    return_policy = normalize_supplier_policy(payload.return_policy.dict() if payload.return_policy else None)
    doc = {
        "id": sid, "code": code, "kode_singkat": kode_singkat, "name": nama_usaha(payload.name),
        "npwp": payload.npwp.strip(), "pic_name": nama_orang(payload.pic_name), "phone": payload.phone.strip(),
        "email": payload.email.strip(), "address": payload.address.strip(), "city": payload.city.strip(),
        "goods_type": payload.goods_type.strip(), "payment_term_code": payload.payment_term_code,
        "lead_time_days": int(payload.lead_time_days or 0), "entity_id": payload.entity_id, "notes": payload.notes,
        "status": "active", "origin_type": origin, "country": (payload.country or "").strip(),
        **normalize_location(payload.model_dump()), "return_policy": return_policy, "bank": _clean_bank(payload.bank),
        "label_pattern": _normalize_label_pattern(payload.label_pattern), "created_by": payload.created_by,
        "created_at": now_iso(), "updated_at": now_iso(),
    }
    try:
        await db.suppliers.insert_one(doc)
    except Exception:
        await _kode.batalkan_kode_pemasok(prep, kode_singkat)
        raise
    nama_pemasok.lupakan()
    await audit(aktor["name"], "supplier_created", "supplier", doc["id"],
                {"code": code, "name": doc["name"], "npwp": doc["npwp"], "origin_type": origin},
                scope_entity_id=entity_id)
    return safe_doc(doc)


async def buat_induk(data: Dict[str, Any], aktor: Dict[str, Any], entity_id: str) -> Dict[str, Any]:
    """Cermin `routers/product_templates.create_template`: PT pendaftar dalam penugasan → lini → eksklusivitas →
    `create_template` (nomor artikel dikonsumsi paling akhir) → audit `product_template_created`."""
    from dependencies import audit
    from entity_scope import allowed_entities_for
    from services import line_scope, product_exclusivity, product_template_service as svc
    pt = str(data.get("pt_pendaftar") or "").strip()
    if pt and pt not in await allowed_entities_for(aktor):
        raise HTTPException(status_code=403, detail={"code": "PT_PENDAFTAR_DI_LUAR_PENUGASAN", "message": (
            f"PT pendaftar “{pt}” di luar PT yang ditugaskan ke akun Anda.")})
    await line_scope.normalize_product(data, entity_id=entity_id)
    line_scope.assert_can_order(aktor, data)
    await product_exclusivity.normalize(db, data)
    try:
        tpl = await svc.create_template(data, aktor["name"])
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await audit(aktor["name"], "product_template_created", "product_template", tpl["id"],
                {"name": tpl["name"], "axes": len(tpl.get("axes", [])), "sku_prefix": tpl.get("sku_prefix", ""),
                 "pt_pendaftar": tpl.get("pt_pendaftar", ""), "supplier_id": tpl.get("supplier_id", "")},
                scope_entity_id=entity_id)
    return tpl


async def buat_varian(template_id: str, aktor: Dict[str, Any], entity_id: str,
                      axes: Optional[List[Dict[str, Any]]] = None, supplier_id: str = "") -> Dict[str, Any]:
    """Cermin `routers/product_templates.generate_variants` → audit `variants_generated`. `axes` = sebagian pilihan
    sumbu induk (None = semua kombinasi). `supplier_id` = pemasok variannya (VP-1; kosong = satu-satunya pemasok artikel)."""
    from dependencies import audit
    from schemas import VariantGenerateIn
    from services import product_template_service as svc
    isian = VariantGenerateIn().model_dump()
    if axes is not None:
        isian["axes"] = axes
    if supplier_id:
        isian["supplier_id"] = supplier_id
    try:
        res = await svc.generate_variants(template_id, isian, actor=aktor, entity_id=entity_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await audit(aktor["name"], "variants_generated", "product_template", template_id,
                {"created": res["created"], "skipped": res["skipped"]}, scope_entity_id=entity_id)
    return res


async def buat_draf_bmm(payload: Dict[str, Any], aktor: Dict[str, Any], entity_id: str) -> Dict[str, Any]:
    """Cermin `routers/manual_receipt.create_manual_receipt`: isian `BmmIn` → pagar mode adaptasi + lokasi kerja →
    `create` (DRAF; roll baru lahir saat diposting) → audit `manual_receipt_created`."""
    from routers.manual_receipt import BmmIn, _jejak, _pagar_tulis
    from services import manual_receipt_service as svc
    isi = BmmIn(**payload).model_dump()
    await _pagar_tulis(aktor, entity_id, isi["warehouse_id"])
    doc = await svc.create(isi, aktor, entity_id)
    await _jejak(aktor, "created", doc)
    return doc


# ─── Templat ─────────────────────────────────────────────────────────────────────────────────────────────────────────
JUDUL_TEMPLAT = (["PT", "Kode Barang", "Kelompok", "Import / Lokal", "Grade", "Nama Barang", "LOT", "No Design", "Warna",
                  "Kemasan", "Status", "SUPLIER", "Lebar (m)", "Gramasi (g/m²)", "HPP per satuan", "Total Qty Roll",
                  "Total Yard"] + [f"Yard Roll {i}" for i in range(1, 21)])
PETUNJUK_TEMPLAT = [
    "Impor Barang Masuk Manual (format opname) — petunjuk",
    "",
    "1. Satu lembar = satu kelompok barang. Nama lembar dipakai sebagai kategori bila kolom Kelompok kosong "
    "(nama kategori harus ada di master Kategori Produk, mis. Woven; WOVEN PRINT = Printing).",
    "2. PT: kode produk PT (CT, KF, ST), awalan dokumen/nama singkat (CST, KANDA, KSC), atau nama PT.",
    "3. Import / Lokal wajib (Lokal atau Import). Grade kosong = A.",
    "4. SUPLIER = nama pemasok (berkas opname lama memakai kolom Keterangan). Pemasok baru dibuat saat konfirmasi; "
    "kode singkat 3 huruf diisi di layar pratinjau.",
    "5. Kode Barang diisi hanya untuk produk yang SUDAH ADA (kode SKU atau kode lama). Kosong = cari/buat dari Nama Barang "
    "+ Warna + Grade + pemasok.",
    "6. LOT kosong = 000000. Warna dicatat persis seperti ditulis.",
    "7. Total Qty Roll = jumlah roll; Total Yard = jumlah yard. Yard per roll diisi mulai kolom Yard Roll 1 ke kanan — "
    "kolom tanpa judul sesudahnya juga dibaca (semua sel angka sesudah Total Yard). Jumlah roll dan yard harus cocok.",
    "8. Lebar (m), Gramasi (g/m²), HPP per satuan (per yard) boleh kosong. Lebar/gramasi kosong untuk induk baru = "
    "perkiraan 1,48 m / 160 g/m² (lengkapi di Master Produk).",
    "9. Baris yang sama persis dengan barang dari Barang Masuk Manual sebelumnya (varian + lot + yard per roll) dilewati.",
    "10. Hasil impor = DRAF Barang Masuk Manual per PT + pemasok + gudang — periksa lalu posting dari rincian dokumen.",
    "11. Baris berstatus CONTOH (baris 2 lembar data) tidak diimpor — hapus atau timpa dengan data Anda.",
]


def templat_xlsx() -> bytes:
    """`GET …/import/template` — berkas .xlsx: lembar data (judul kolom + satu baris contoh berstatus CONTOH) + Petunjuk."""
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    wb = Workbook()
    ws = wb.active
    ws.title = "Woven"
    ws.append(JUDUL_TEMPLAT)
    for c in ws[1]:
        c.font = Font(bold=True)
        c.fill = PatternFill("solid", fgColor="DDEBF7")
    ws.append(["CT", "", "Woven", "Lokal", "A", "CERUTY CONTOH", "000000", "", "HITAM", "YARD", "CONTOH",
               "PEMASOK CONTOH", 1.48, 160, None, 3, 180, 60, 58, 62])
    ws["G2"].number_format = "@"
    ws.freeze_panes = "A2"
    for kol, lebar in (("A", 8), ("B", 14), ("C", 14), ("D", 14), ("F", 26), ("I", 16), ("L", 22)):
        ws.column_dimensions[kol].width = lebar
    pj = wb.create_sheet("Petunjuk")
    for i, baris in enumerate(PETUNJUK_TEMPLAT, start=1):
        pj.cell(row=i, column=1, value=baris)
    pj["A1"].font = Font(bold=True)
    pj.column_dimensions["A"].width = 130
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
