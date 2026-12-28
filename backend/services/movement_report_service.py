"""ADAPTASI P2 (spec `docs/superpowers/specs/2026-12-20-mode-adaptasi-inventory-design.md` §6.3, §6.8 B-6) —
Laporan Mutasi & Kartu Stok: SATU pembaca buku mutasi (`inventory_movements`) yang memeriksa dirinya terhadap roll.

Aturan (rencana Task 4, B-6):
  * Saldo = stok FISIK di gudang. Tanda tiap baris dari ARAH katalog (`movement_catalog`), bukan dari qty mentah:
    masuk = +|q|, keluar = −|q|, pindah & non_fisik = 0; jenis dua arah / tak dikenal → `direction` lama → tanda qty.
    Penulis lama banyak yang menulis qty keluar TANPA minus — menjumlahkan `quantity` mentah = saldo salah.
    Aturan ini ditulis SEKALI sebagai ekspresi agregasi (`tahap_arah`) dan dipakai ringkasan, rincian, kartu stok,
    dan dataset Pusat Export; cerminnya di Python (`arah_baris`/`efek_baris`) dan uji
    `test_tanda_mongo_sama_dengan_katalog` memaku kesamaannya dengan `movement_catalog.arah_dari`.
    Qty yang bukan angka (teks, kosong, boolean) = 0 — laporan tidak pernah gagal karena satu baris rusak.
  * Saldo awal = Σ mutasi fisik sebelum `dari`; saldo akhir = saldo awal + Σ periode. Tanggal = tanggal buku WIB
    (`book_date`, PK-37), inklusif; baris lama tanpa `book_date` memakai `timestamp`. Stempel waktu tersimpan = ISO
    UTC (`core_utils.now_iso`; `export_engine._date_bounds` "Kolom datetime tersimpan ISO UTC"); stempel lama TANPA
    zona juga dibaca UTC (`book_date.tanggal_buku`: datetime tanpa zona dianggap UTC) — penyaring periode (batas UTC
    hari WIB) dan tanggal tampil (`_tanggal`) memakai anggapan yang sama. Satu klausa periode (`saring_periode`)
    dipakai layar DAN Pusat Export (basis tanggal "Tanggal buku").
  * Pemeriksaan diri: `selisih_buku` = Σ SELURUH mutasi fisik segmen − Σ `length_remaining` roll segmen berstatus
    fisik (`movement_catalog.status_fisik`). |selisih| > 0,01 → peringatan `SELISIH_BUKU` (angka tidak disembunyikan).
    Barang dalam perjalanan (roll ber-kind `transit`) = kolom info `dalam_perjalanan`, bukan bagian saldo.
    Celah yang diketahui ikut tampil sebagai selisih: Perintah Simpan (PA) menulis mutasinya saat tiba (roll berangkat
    tanpa mutasi keluar).
  * Jenis tak dikenal (data lama) dihitung menurut tanda qty + peringatan `JENIS_TAK_DIKENAL`.
  * KODE Task 7 — ganti grade roll = pindah varian (`ganti_varian_grade`, SEPASANG baris −/+ di produk lama/baru):
    saldo PER PRODUK berpindah (pemeriksaan diri tetap cocok), tetapi barang tidak masuk/keluar gudang → baris itu
    TIDAK dihitung di kolom masuk/keluar (juga saringan arah masuk/keluar), melainkan kolom tersendiri `ganti_varian`
    (bertanda; Σ seluruh produk satu gudang = 0): saldo akhir = awal + masuk − keluar + ganti_varian. Rincian & kartu
    stok menandai barisnya `ganti_varian` (asal → tujuan = kode lama → kode baru).
Agregasi dikerjakan Mongo (`$group` per segmen), bukan loop Python atas semua mutasi; rincian berhalaman di server.
Operator agregasi dipilih yang jalan di MongoDB asli DAN database tiruan uji (mongomock: tanpa `$convert`/`$toDouble`/
`$type`/`$unset`) — pola repo yang sama dengan `routers/customer_addresses.py` & `services/makloon_ap_service.py`.
"""
from __future__ import annotations

import asyncio
import io
import re
from dataclasses import dataclass, replace
from datetime import date, timedelta
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException
from pymongo.errors import OperationFailure

from db import db
from entity_scope import resolve_list_scope, scope_meta
from services import movement_catalog as mc
from services.book_date import tanggal_buku

AMBANG = 0.01            # |selisih| di atas ini = buku mutasi tidak lengkap
BATAS_RINCIAN = 200      # batas `limit` rincian per permintaan
BATAS_KARTU = 5000       # baris kartu stok per permintaan (lebih → `terpotong`)
BATAS_SEGMEN = 100000    # segmen ringkasan per permintaan (lebih → peringatan `TERPOTONG`; dulu 20.000 < barang satu PT besar)
BARIS_HALAMAN = 25       # G5-D — baris ringkasan per halaman layar (`halaman_ringkasan`)
BATAS_BARIS = 500        # batas `baris` per permintaan (muat ulang diam membaca lagi sebanyak yang sudah tampil)
PITA_SELISIH = 5         # selisih buku terbesar yang disebut satu per satu di layar; sisanya dijumlah
MUTASI_SEDIKIT = 5000    # cakupan bermutasi ≤ ini: urutan barangnya dihitung sekaligus
BATAS_CARI_ROLL = 500    # roll yang cocok dengan kata cari (lebih → peringatan `CARI_TERPOTONG`)
BATAS_LOT = 200          # kode lot ERP yang cocok dengan saringan lot (teks label / kode lama → lot ERP)
BATAS_LOT_ROLL = 2000    # roll yang mutasinya tidak menyebut lot (lebih → sisanya tetap "tanpa lot")
PER = ("produk", "gudang", "lot")
ARAH = ("masuk", "keluar", "pindah", "non_fisik")
#: KODE Task 7 — jenis pindah varian grade: saldo produk berpindah, bukan barang masuk/keluar gudang.
GANTI_VARIAN = "ganti_varian_grade"
_GV = {"$eq": ["$_j", GANTI_VARIAN]}
_BUKAN_GV = {"$ne": ["$_j", GANTI_VARIAN]}   # `$ne` (bukan `$not`): database tiruan uji tidak membuka `$not: [...]`


def _saring_arah(arah: str) -> Dict[str, Any]:
    """Saringan arah baris (sesudah `tahap_arah`): masuk/keluar tidak memuat pindah varian grade (barang tidak
    masuk/keluar gudang; saring jenis `ganti_varian_grade` untuk melihatnya)."""
    return {"arah": arah, **({"_j": {"$ne": GANTI_VARIAN}} if arah in ("masuk", "keluar") else {})}
#: Pelaku baris mutasi: field baku penulis baru, lalu field penulis lama (spec §5 butir 2).
PELAKU = ("actor_name", "by", "created_by_name", "created_by")
_TGL = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_ISO_TANPA_ZONA = re.compile(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2}(\.\d{1,6})?)?$")


# ── Ekspresi agregasi (satu aturan untuk semua pembaca) ─────────────────────────────────────────────────────────
def _teks(path: str) -> Dict[str, Any]:
    return {"$ifNull": [path, ""]}


def _ada(path: str) -> Dict[str, Any]:
    return {"$gt": [_teks(path), ""]}


def qty_angka(v: Any) -> float:
    """Cermin Python `_q` di `tahap_arah`: angka (int/float, bukan boolean) apa adanya; selain itu 0."""
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else 0.0


def arah_baris(mov: Dict[str, Any]) -> str:
    """Cermin Python ekspresi `arah` di `tahap_arah` (= `movement_catalog.arah_dari` atas qty yang dinormalkan)."""
    return mc.arah_dari({**mov, "quantity": qty_angka(mov.get("quantity"))})


def efek_baris(mov: Dict[str, Any]) -> float:
    """Cermin Python `efek_saldo`: masuk +|q|, keluar −|q|, selain itu 0."""
    arah, q = arah_baris(mov), abs(qty_angka(mov.get("quantity")))
    return q if arah == "masuk" else -q if arah == "keluar" else 0.0


def tahap_arah() -> List[Dict[str, Any]]:
    """Tahap agregasi: `_j` (kode jenis; `movement_type`, data lama `type`), `kode_jenis` (= `_j`, untuk saringan
    Pusat Export), `_q` (qty angka; bukan angka → 0), `arah`, `efek_saldo` (efek ke saldo fisik), `qty_bertanda`
    (qty tampil bertanda: masuk +|q|, keluar −|q|, pindah/non_fisik apa adanya). Cermin: `arah_baris`/`efek_baris`."""
    per: Dict[str, List[str]] = {a: [] for a in ARAH}
    for kode, v in mc.MOVEMENT_TYPES.items():
        if v["arah"]:
            per[v["arah"]].append(kode)
    arah = [{"case": {"$in": ["$_j", kode]}, "then": a} for a, kode in per.items() if kode]
    d = {"$toLower": _teks("$direction")}
    arah += [{"case": {"$eq": [d, "in"]}, "then": "masuk"}, {"case": {"$eq": [d, "out"]}, "then": "keluar"},
             {"case": {"$gt": ["$_q", 0]}, "then": "masuk"}, {"case": {"$lt": ["$_q", 0]}, "then": "keluar"}]
    mutlak = {"$abs": "$_q"}
    bertanda = [{"case": {"$eq": ["$arah", "masuk"]}, "then": mutlak},
                {"case": {"$eq": ["$arah", "keluar"]}, "then": {"$multiply": [-1, mutlak]}}]
    return [
        # `$isNumber` (MongoDB ≥ 4.4, juga mongomock) — `$convert … onError: 0` tidak didukung database tiruan uji;
        # bedanya hanya qty berupa TEKS angka ("5"): di sini 0 (data rusak), bukan 5. Data dev: 100 % double/int.
        {"$addFields": {"_j": {"$cond": [_ada("$movement_type"), "$movement_type", _teks("$type")]},
                        "_q": {"$cond": [{"$isNumber": "$quantity"}, "$quantity", 0]}}},
        {"$addFields": {"arah": {"$switch": {"branches": arah, "default": "pindah"}}, "kode_jenis": "$_j"}},
        {"$addFields": {"efek_saldo": {"$switch": {"branches": bertanda, "default": 0}},
                        "qty_bertanda": {"$switch": {"branches": bertanda, "default": "$_q"}}}},
    ]


def _pertama(fields: Tuple[str, ...]) -> Any:
    """Nilai teks pertama yang tidak kosong dari `fields` (rantai `$cond`)."""
    out: Any = ""
    for f in reversed(fields):
        out = {"$cond": [_ada(f"${f}"), f"${f}", out]}
    return out


def _gabung(*parts: str) -> Dict[str, Any]:
    """Gabung field teks (sudah dijamin string) yang tidak kosong dengan " · "."""
    out: List[Any] = []
    for i, p in enumerate(parts):
        if i:
            sebelum = {"$or": [{"$ne": [x, ""]} for x in parts[:i]]}
            out.append({"$cond": [{"$and": [sebelum, {"$ne": [p, ""]}]}, " · ", ""]})
        out.append(p)
    return {"$concat": out}


def tahap_tampil() -> List[Dict[str, Any]]:
    """Tahap agregasi sesudah `tahap_arah`: `label_jenis` (label katalog; asing "Mutasi lain (<kode>)"), `pelaku`,
    `dari`/`ke` mentah (rak · lot terstruktur; cadangan putaway lama `"putaway:A->B"`). Sengaja tanpa `$lookup`
    (tahap ini berjalan atas SEMUA baris ekspor: 84 rb mutasi data dev 0,5 dtk vs 4,3 dtk dengan dua `$lookup`
    gudang). Nama gudang asal/tujuan dan kode rak untuk id rak lama diterjemahkan SATU fungsi Python
    (`terjemah_tampil`) yang dipakai rincian layar, kartu stok, DAN berkas Pusat Export (`bentuk_ekspor`)."""
    depan, belakang = mc.info("\x00")["label"].split("\x00")
    label = {"$switch": {"branches": [{"case": {"$eq": ["$_j", k]}, "then": v["label"]}
                                      for k, v in mc.MOVEMENT_TYPES.items()],
                         "default": {"$cond": [{"$eq": ["$_j", ""]}, mc.info("")["label"],
                                               {"$concat": [depan, "$_j", belakang]}]}}}
    pa_isi = {"$ifNull": [{"$arrayElemAt": [{"$split": ["$_sd", "putaway:"]}, 1]}, ""]}
    sisi: Dict[str, Any] = {}
    for s in ("from", "to"):
        sisi[f"_r_{s}"] = _teks(f"${s}_bin_code")
        sisi[f"_l_{s}"] = {"$cond": [_ada(f"${s}_lot"), {"$concat": ["Lot ", f"${s}_lot"]}, ""]}
    akhir: Dict[str, Any] = {}
    for s, nama, idx in (("from", "dari", 0), ("to", "ke", 1)):
        lama = {"$ifNull": [{"$arrayElemAt": [{"$split": ["$_pa", "->"]}, idx]}, ""]}
        lama = {"$cond": [{"$eq": [lama, "-"]}, "", lama]}
        akhir[nama] = {"$cond": [{"$or": [{"$ne": [f"$_{x}_{s}", ""]} for x in ("r", "l")]},
                                 _gabung(f"$_r_{s}", f"$_l_{s}"), {"$cond": ["$_is_pa", lama, ""]}]}
    return [
        {"$addFields": {"label_jenis": label, "pelaku": _pertama(PELAKU), "_sd": _teks("$source_document")}},
        {"$addFields": {"_is_pa": {"$eq": [{"$arrayElemAt": [{"$split": ["$_sd", ":"]}, 0]}, "putaway"]},
                        "_pa": pa_isi, **sisi}},
        {"$addFields": akhir},
    ]


def tahap_ekspor() -> List[Dict[str, Any]]:
    """Tahap dataset Pusat Export `inventory_movements` — kolom turunan yang sama dengan rincian layar."""
    return [*tahap_arah(), *tahap_tampil()]


def _lo_utc(dari: str) -> str:
    """Awal hari WIB `dari` dalam UTC: (D−1)T17:00 (WIB = UTC+7, pola `export_engine._date_bounds`)."""
    return (date.fromisoformat(dari) - timedelta(days=1)).isoformat() + "T17:00:00"


def _hi_utc(sampai: str) -> str:
    """Akhir (eksklusif) hari WIB `sampai` dalam UTC: DT17:00."""
    return date.fromisoformat(sampai).isoformat() + "T17:00:00"


def _tahap_tanggal(dari: str, sampai: str) -> Dict[str, Any]:
    """`_sbl` (sebelum `dari`), `_ssd` (sesudah `sampai`), `_dlm` (di periode) — aturan `saring_periode`."""
    lo, hi = _lo_utc(dari), _hi_utc(sampai)
    bd, ts = _teks("$book_date"), _teks("$timestamp")
    sbl = {"$cond": [_ada("$book_date"), {"$lt": [bd, dari]}, {"$lt": [ts, lo]}]}
    ssd = {"$cond": [_ada("$book_date"), {"$gt": [bd, sampai]}, {"$gte": [ts, hi]}]}
    return {"$addFields": {"_sbl": sbl, "_ssd": ssd,
                           "_dlm": {"$and": [{"$eq": [sbl, False]}, {"$eq": [ssd, False]}]}}}


def saring_periode(dari: str = "", sampai: str = "") -> Dict[str, Any]:
    """SATU klausa periode (tanggal buku WIB, inklusif): `book_date` bila ada, selain itu `timestamp` ISO UTC di
    dalam batas UTC hari WIB. Dipakai rincian, kartu stok, dan basis tanggal "Tanggal buku" dataset Pusat Export
    (`export_registry` → `export_engine`, kait `match`). Ujung kosong = terbuka."""
    bd: Dict[str, Any] = {}
    ts: Dict[str, Any] = {}
    if dari:
        bd["$gte"], ts["$gte"] = dari, _lo_utc(dari)
    if sampai:
        bd["$lte"], ts["$lt"] = sampai, _hi_utc(sampai)
    return {"$or": [{"book_date": bd}, {"book_date": {"$in": [None, ""]}, "timestamp": ts}]}


def saring_jenis(jenis: str) -> Dict[str, Any]:
    """Saringan jenis yang sama dengan `_j`: `movement_type`, atau `type` lama bila `movement_type` kosong."""
    return {"$or": [{"movement_type": jenis}, {"movement_type": {"$in": [None, ""]}, "type": jenis}]}


# ── Saringan ───────────────────────────────────────────────────────────────────────────────────────────────────
@dataclass
class Saringan:
    dari: str
    sampai: str
    warehouse_id: str = ""
    product_id: str = ""
    lot: str = ""
    arah: str = ""
    jenis: str = ""
    cari: str = ""
    per: str = "produk"
    entity_id: str = ""
    location_view: bool = False
    #: Uji pakai T1 — kode lot ERP yang cocok dengan `lot` (dihitung SEKALI per permintaan oleh `_kode_lot`).
    lot_kode: Optional[List[str]] = None
    #: G1-I (X1-11) — lot roll untuk mutasi yang tidak menyebut lot (dihitung SEKALI per permintaan, `_lot_dari_roll`).
    lot_roll: Optional[Dict[str, str]] = None
    #: G5-D — hanya barang ini (satu halaman ringkasan); None = semua barang di cakupan.
    produk: Optional[List[Any]] = None


def saringan(dari: str = "", sampai: str = "", **kw: Any) -> Saringan:
    """Saringan tervalidasi (400 berpesan). Periode bawaan = bulan berjalan WIB s.d. hari ini."""
    hari_ini = tanggal_buku(None)
    dari, sampai = (dari or hari_ini[:8] + "01").strip(), (sampai or hari_ini).strip()
    for nilai in (dari, sampai):
        if not _TGL.match(nilai):
            raise HTTPException(status_code=400, detail="Format tanggal harus YYYY-MM-DD.")
        try:
            date.fromisoformat(nilai)
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Tanggal {nilai} tidak ada di kalender.") from None
    if dari > sampai:
        raise HTTPException(status_code=400, detail="Tanggal awal periode sesudah tanggal akhirnya.")
    f = Saringan(dari=dari, sampai=sampai, **{k: (v.strip() if isinstance(v, str) else v) for k, v in kw.items()})
    f.per = f.per or "produk"
    if f.per not in PER:
        raise HTTPException(status_code=400, detail="Ringkasan hanya per produk, per gudang, atau per lot.")
    if f.arah and f.arah not in ARAH:
        raise HTTPException(status_code=400, detail="Arah mutasi harus masuk, keluar, pindah, atau non_fisik.")
    return f


#: Indeks per barang (`indexes.INDEX_SPECS`) untuk ringkasan sehalaman barang.
_INDEKS_BARANG = {"inventory_movements": {"product_id": 1, "warehouse_id": 1, "timestamp": -1},
                  "inventory_rolls": {"product_id": 1, "warehouse_id": 1, "owner_entity_id": 1, "status": 1}}


async def _agregasi(koleksi: str, pipe: List[Dict[str, Any]], f: Saringan, n: int) -> List[Dict[str, Any]]:
    """Agregasi laporan. Sehalaman barang (`f.produk`) = dibaca lewat indeks barang: tanpa petunjuk itu database kerap memilih
    indeks PT lalu memindai seluruh mutasi PT untuk 25 barang. Indeksnya belum ada → dibaca biasa."""
    if f.produk is not None:
        try:
            return await db[koleksi].aggregate(pipe, allowDiskUse=True, hint=_INDEKS_BARANG[koleksi]).to_list(n)
        except OperationFailure:
            pass
    return await db[koleksi].aggregate(pipe, allowDiskUse=True).to_list(n)


async def _cakupan(koleksi: str, ctx: Any, f: Saringan, *, segmen: bool = True) -> Dict[str, Any]:
    """Cakupan PT (`entity_ctx`) + pagar lokasi (+ saringan produk/gudang/lot bila `segmen`) — sama untuk mutasi dan
    roll."""
    q: Dict[str, Any] = resolve_list_scope(koleksi, {}, ctx, f.entity_id or None)
    if f.location_view and not f.warehouse_id:
        from services import location_scope
        q = location_scope.narrow_view(koleksi, q, await location_scope.view_for(ctx))
    for kunci in ("product_id", "warehouse_id") if segmen else ():
        if getattr(f, kunci):
            q[kunci] = getattr(f, kunci)
    if segmen and f.produk is not None:
        q = {"$and": [q, {"product_id": {"$in": f.produk}}]}
    if segmen and koleksi == "inventory_movements" and (f.lot or f.per == "lot"):
        await _lot_dari_roll(f, q)
    if segmen and f.lot:
        kode = await _kode_lot(ctx, f)
        cocok = kode[0] if len(kode) == 1 else {"$in": kode}
        if koleksi == "inventory_movements":   # B-8 — pindah lot ikut lot ASALNYA juga (dibelah `tahap_lot`)
            ids = [r for r, lot in (f.lot_roll or {}).items() if lot in kode]
            tanpa = [{"lot": {"$in": ["", None]}, "roll_id": {"$in": ids}}] if ids else []
            q = {"$and": [q, {"$or": [{"lot": cocok}, {"from_lot_code": cocok}, *tanpa]}]}
        else:
            q["lot"] = cocok
    return q


async def _lot_dari_roll(f: Saringan, q: Dict[str, Any]) -> None:
    """G1-I (X1-11) — beberapa penulis mutasi tidak menyebut lot (penghapusan BS, retur, opname lama); di tingkat lot
    barisnya jatuh ke "tanpa lot" padahal rollnya ber-lot, jadi dua baris tampil selisih. Mutasi fisik tanpa lot memakai
    lot rollnya sekarang. `q` = cakupan mutasi (PT, lokasi, produk, gudang)."""
    if f.lot_roll is not None:
        return
    nol = [k for k, v in mc.MOVEMENT_TYPES.items() if v["arah"] in ("pindah", "non_fisik")]
    ids = [r["_id"] for r in await _agregasi("inventory_movements", [
        {"$match": {"$and": [q, {"lot": {"$in": ["", None]}, "roll_id": {"$nin": ["", None]},
                                 "movement_type": {"$nin": nol}}]}},
        {"$group": {"_id": "$roll_id"}}, {"$limit": BATAS_LOT_ROLL}], f, BATAS_LOT_ROLL)]
    f.lot_roll = {r["id"]: r["lot"] async for r in db.inventory_rolls.find(
        {"id": {"$in": ids}, "lot": {"$nin": ["", None]}}, {"_id": 0, "id": 1, "lot": 1})} if ids else {}


async def _kode_lot(ctx: Any, f: Saringan) -> List[str]:
    """Uji pakai T1 — saringan lot menerima kode lot ERP ("KANDA/LOT-2612-0005") MAUPUN teks lot yang dikenal staf
    (label/Excel "LOT 9" = `dye_lot`, lot pemasok, kode lot lama). Mutasi & roll menyimpan kode ERP di `lot`, jadi teks
    itu diterjemahkan ke kode ERP lewat SATU kueri master lot (`inventory_lots`, cakupan PT yang sama; cocok persis tanpa
    beda huruf besar/kecil). Teks aslinya selalu ikut (data lama tanpa master lot). Dihitung sekali per permintaan dan
    dipakai ringkasan, rincian, kartu stok — dan dikembalikan ke layar (`lot_kode`) supaya Unduh memakai kode yang sama."""
    if f.lot_kode is not None:
        return f.lot_kode
    teks = f.lot.strip()
    rx = {"$regex": f"^{re.escape(teks)}$", "$options": "i"}
    q: Dict[str, Any] = {"$and": [resolve_list_scope("inventory_lots", {}, ctx, f.entity_id or None),
                                  {"$or": [{"lot_number": rx}, {"dye_lot": rx}, {"supplier_lot": rx},
                                           {"legacy_lot_codes": rx}]}]}
    if f.product_id:
        q["$and"].append({"product_id": f.product_id})
    kode = [teks]
    async for d in db.inventory_lots.find(q, {"_id": 0, "lot_number": 1}).limit(BATAS_LOT):
        if d.get("lot_number") and d["lot_number"] not in kode:
            kode.append(d["lot_number"])
    f.lot_kode = kode
    return kode


async def label_lot(kode: List[str], ctx: Any = None, entity_id: str = "",
                    pemilik: Optional[List[str]] = None) -> Dict[str, str]:
    """Uji pakai T1 — teks lot yang dikenal staf (label/Excel: `dye_lot`, cadangan lot pemasok / kode lama) per kode
    lot ERP, SATU kueri untuk satu halaman/ringkasan (tanpa N+1). Kode tanpa master lot / tanpa teks lain → tidak ada
    di peta (layar menampilkan kodenya saja)."""
    kode = sorted({k for k in kode if k})
    if not kode:
        return {}
    q: Dict[str, Any] = {"lot_number": {"$in": kode}}
    if ctx is not None:
        q = {"$and": [resolve_list_scope("inventory_lots", {}, ctx, entity_id or None), q]}
    elif any(pemilik or []):   # baris yang sudah ter-cakup (rincian/kartu/ekspor): master lot PT pemilik baris itu
        q["owner_entity_id"] = {"$in": sorted({p for p in pemilik or [] if p})}
    out: Dict[str, str] = {}
    async for d in db.inventory_lots.find(q, {"_id": 0, "lot_number": 1, "dye_lot": 1, "supplier_lot": 1,
                                              "legacy_lot_codes": 1}).limit(len(kode) * 4 + 10):
        no = d.get("lot_number") or ""
        teks = next((str(t).strip() for t in [d.get("dye_lot"), d.get("supplier_lot"), *(d.get("legacy_lot_codes") or [])]
                     if t and str(t).strip() and str(t).strip() != no), "")
        if no and teks and no not in out:
            out[no] = teks
    return out


async def _saring_cari(ctx: Any, f: Saringan) -> Tuple[Optional[Dict[str, Any]], List[Dict[str, Any]]]:
    """Cari nomor roll / nomor dokumen / lot / batch → (klausa, peringatan). Roll dicari di cakupan PT & lokasi yang
    sama; nomor dokumen lama yang tersimpan sebagai id teknis ditemukan lewat nomor manusianya
    (`movement_label_service.source_ids_matching`). Hasil yang terpotong batas → peringatan `CARI_TERPOTONG`."""
    teks = (f.cari or "").strip()[:80]
    if not teks:
        return None, []
    from services.movement_label_service import source_ids_matching
    rx = {"$regex": re.escape(teks), "$options": "i"}
    ors: List[Dict[str, Any]] = [{"source_document": rx}, {"lot": rx}, {"batch": rx}]
    q_roll = await _cakupan("inventory_rolls", ctx, f, segmen=False)
    rolls = await db.inventory_rolls.find({"$and": [q_roll, {"roll_no": rx}]}, {"_id": 0, "id": 1}).limit(
        BATAS_CARI_ROLL + 1).to_list(BATAS_CARI_ROLL + 1)
    peringatan: List[Dict[str, Any]] = []
    if len(rolls) > BATAS_CARI_ROLL:
        peringatan.append({"kode": "CARI_TERPOTONG", "teks": (
            f"Lebih dari {BATAS_CARI_ROLL} roll cocok dengan \"{teks}\" — hanya {BATAS_CARI_ROLL} roll pertama yang "
            "dicari mutasinya. Ketik nomor roll lebih lengkap.")})
    if rolls:
        ors.append({"roll_id": {"$in": [r["id"] for r in rolls[:BATAS_CARI_ROLL]]}})
    doc_ids, doc_terpotong = await source_ids_matching(rx)
    if doc_terpotong:
        peringatan.append({"kode": "CARI_TERPOTONG", "teks": (
            f"Terlalu banyak nomor dokumen cocok dengan \"{teks}\" — sebagian dokumen lama tidak ikut dicari. Ketik "
            "nomor dokumen lebih lengkap.")})
    if doc_ids:
        ors += [{"source_document": {"$in": doc_ids}}, {"source_doc_id": {"$in": doc_ids}},
                {"source_document": {"$regex": "^(" + "|".join(re.escape(i) for i in doc_ids) + "):"}}]
    return {"$or": ors}, peringatan


async def _saring_baris(ctx: Any, f: Saringan) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Saringan baris mutasi di periode: cakupan + periode + jenis + cari (arah disaring sesudah `tahap_arah`)."""
    ands: List[Dict[str, Any]] = [await _cakupan("inventory_movements", ctx, f), saring_periode(f.dari, f.sampai)]
    if f.jenis:
        ands.append(saring_jenis(f.jenis))
    cari, peringatan = await _saring_cari(ctx, f)
    if cari:
        ands.append(cari)
    return {"$and": ands}, peringatan


_PISAH = "\x1f"   # pemisah kode lot di `tahap_lot` (tidak pernah ada di kode lot)


def tahap_lot(f: Saringan, per: str) -> List[Dict[str, Any]]:
    """B-8 — pindah lot (koreksi roll lot X → Y) = SATU baris `roll_correction` qty 0 ber-arah pindah yang menyimpan
    `lot_move_qty` (panjang yang pindah) + `from_lot_code`/`to_lot_code`. Di tingkat produk/gudang efeknya 0 (tahap ini
    tidak dipakai); di tingkat LOT (ringkasan per lot, saringan lot: rincian, kartu stok, jumlah roll, selisih buku)
    baris itu dibelah dua: −L "keluar" dari lot asal dan +L "masuk" ke lot tujuan. Sesudah `tahap_arah`. Tanpa array
    literal ber-field (database tiruan uji tidak mengevaluasinya): pasangan kode dibentuk `$concat` lalu `$split`.
    Mutasi tanpa lot memakai lot rollnya (`_lot_dari_roll`, sudah dibaca `_cakupan`)."""
    if not (per == "lot" or f.lot):
        return []
    pindah = {"$gt": [{"$ifNull": ["$lot_move_qty", 0]}, 0]}
    dua = {"$split": [{"$concat": [_teks("$from_lot_code"), _PISAH, _teks("$to_lot_code")]}, _PISAH]}
    sisi_asal = {"$eq": ["$_li", 0]}
    tahap: List[Dict[str, Any]] = []
    if f.lot_roll:
        kosong = {"$eq": [_teks("$lot"), ""]}
        # Elemen penutup menjamin `$filter` selalu berhasil menemukan sesuatu.
        peta = [{"r": r, "l": lot} for r, lot in f.lot_roll.items()] + [{"r": "", "l": ""}]
        cocok = {"$filter": {"input": {"$literal": peta}, "as": "x",
                             "cond": {"$or": [{"$eq": ["$$x.r", "$roll_id"]}, {"$eq": ["$$x.r", ""]}]}}}
        tahap = [{"$addFields": {"_lr": {"$cond": [kosong, cocok, [{"r": "", "l": ""}]]}}},
                 {"$addFields": {"_lr": {"$arrayElemAt": ["$_lr", 0]}}},
                 {"$addFields": {"lot": {"$cond": [kosong, "$_lr.l", "$lot"]}}}]
    tahap += [
        {"$addFields": {"_lm": {"$cond": [pindah, dua, {"$split": [_teks("$lot"), _PISAH]}]}}},
        {"$unwind": {"path": "$_lm", "includeArrayIndex": "_li"}},
        {"$addFields": {"lot": "$_lm",
                        "efek_saldo": {"$cond": [pindah, {"$cond": [sisi_asal, {"$multiply": [-1, "$lot_move_qty"]},
                                                                    "$lot_move_qty"]}, "$efek_saldo"]},
                        "arah": {"$cond": [pindah, {"$cond": [sisi_asal, "keluar", "masuk"]}, "$arah"]}}},
        {"$addFields": {"qty_bertanda": {"$cond": [pindah, "$efek_saldo", "$qty_bertanda"]}}},
    ]
    if f.lot:   # sisi yang bukan lot saringan dibuang
        tahap.append({"$match": {"lot": {"$in": f.lot_kode or [f.lot]}}})
    return tahap


def _kunci(per: str) -> Dict[str, Any]:
    k: Dict[str, Any] = {"p": _teks("$product_id")}
    if per == "gudang":
        k["w"] = _teks("$warehouse_id")
    elif per == "lot":
        k["l"] = _teks("$lot")
    return k


def _kt(doc_id: Dict[str, Any]) -> Tuple[str, str, str]:
    return (doc_id.get("p") or "", doc_id.get("w") or "", doc_id.get("l") or "")


def _r(v: Any) -> float:
    return round(qty_angka(v), 2) + 0.0   # + 0.0 → tidak ada "-0.0"


def _id_roll(roll_id: Any) -> List[str]:
    """Id roll satu baris mutasi — reservasi lama menyimpan beberapa id dipisah koma (`record_reservation_movements`)."""
    return [r for r in str(roll_id or "").split(",") if r]


# ── Pembaca ────────────────────────────────────────────────────────────────────────────────────────────────────
async def _buku(q: Dict[str, Any], f: Saringan, per: str) -> Dict[Tuple[str, str, str], Dict[str, Any]]:
    pipe = [{"$match": q}, *tahap_arah(), *tahap_lot(f, per), _tahap_tanggal(f.dari, f.sampai), {"$group": {
        "_id": _kunci(per),
        "awal": {"$sum": {"$cond": ["$_sbl", "$efek_saldo", 0]}},
        "masuk": {"$sum": {"$cond": [{"$and": ["$_dlm", {"$gt": ["$efek_saldo", 0]}, _BUKAN_GV]},
                                     "$efek_saldo", 0]}},
        "keluar": {"$sum": {"$cond": [{"$and": ["$_dlm", {"$lt": ["$efek_saldo", 0]}, _BUKAN_GV]},
                                      {"$multiply": [-1, "$efek_saldo"]}, 0]}},
        "varian": {"$sum": {"$cond": [{"$and": ["$_dlm", _GV]}, "$efek_saldo", 0]}},
        "pindah": {"$sum": {"$cond": [{"$and": ["$_dlm", {"$eq": ["$arah", "pindah"]}]}, {"$abs": "$_q"}, 0]}},
        "buku": {"$sum": "$efek_saldo"},
        "n": {"$sum": {"$cond": ["$_dlm", 1, 0]}},
        "unit": {"$first": "$unit"}}}]
    rows = await _agregasi("inventory_movements", pipe, f, BATAS_SEGMEN + 1)
    return {_kt(r["_id"]): r for r in rows}


async def _jumlah_roll(q: Dict[str, Any], f: Saringan, per: str) -> Dict[Tuple[str, str, str], Dict[str, int]]:
    """Jumlah roll ber-saldo buku > 0 di awal dan di akhir periode (per roll, lalu per segmen). `roll_id` berisi
    beberapa id dipisah koma dibelah seperti `_id_roll`; efeknya dibagi rata (baris seperti itu hanya reservasi,
    efek 0)."""
    pipe = [{"$match": {"$and": [q, {"roll_id": {"$nin": [None, ""]}}]}}, *tahap_arah(), *tahap_lot(f, per),
            _tahap_tanggal(f.dari, f.sampai),
            {"$addFields": {"_rolls": {"$split": [_teks("$roll_id"), ","]}}},
            {"$addFields": {"_bagian": {"$divide": ["$efek_saldo", {"$size": "$_rolls"}]}}},
            {"$unwind": "$_rolls"}, {"$match": {"_rolls": {"$ne": ""}}},
            {"$group": {"_id": {"k": _kunci(per), "r": "$_rolls"},
                        "a": {"$sum": {"$cond": ["$_sbl", "$_bagian", 0]}},
                        "z": {"$sum": {"$cond": ["$_ssd", 0, "$_bagian"]}}}},
            {"$group": {"_id": "$_id.k", "roll_awal": {"$sum": {"$cond": [{"$gt": ["$a", AMBANG]}, 1, 0]}},
                        "roll_akhir": {"$sum": {"$cond": [{"$gt": ["$z", AMBANG]}, 1, 0]}}}}]
    rows = await _agregasi("inventory_movements", pipe, f, BATAS_SEGMEN + 1)
    return {_kt(r["_id"]): r for r in rows}


async def _roll_sekarang(ctx: Any, f: Saringan, per: str) -> Dict[Tuple[str, str, str], Dict[str, Any]]:
    """Σ `length_remaining` roll berstatus fisik (pembanding pemeriksaan diri) dan transit (info) per segmen."""
    from services.roll_state import STATUSES
    fisik = list(mc.status_fisik())
    transit = [s for s, v in STATUSES.items() if v["kind"] == "transit"]
    q = await _cakupan("inventory_rolls", ctx, f)
    lr = {"$ifNull": ["$length_remaining", 0]}
    pipe = [{"$match": {"$and": [q, {"status": {"$in": fisik + transit}}]}},
            {"$group": {"_id": _kunci(per), "fisik": {"$sum": {"$cond": [{"$in": ["$status", fisik]}, lr, 0]}},
                        "transit": {"$sum": {"$cond": [{"$in": ["$status", transit]}, lr, 0]}},
                        "unit": {"$first": "$unit"}}}]
    rows = await _agregasi("inventory_rolls", pipe, f, BATAS_SEGMEN + 1)
    return {_kt(r["_id"]): r for r in rows}


async def _jenis_asing(q: Dict[str, Any], f: Saringan) -> List[Dict[str, Any]]:
    """Jenis yang tidak ada di katalog (data lama) s.d. akhir periode, per jenis × produk."""
    kenal = [k for k in mc.MOVEMENT_TYPES if k]   # saringan awal: berjenis dikenal = pasti bukan jenis asing
    pipe = [{"$match": {"$and": [q, {"movement_type": {"$nin": kenal}}]}}, *tahap_arah()[:1],
            _tahap_tanggal(f.dari, f.sampai),
            {"$match": {"_ssd": False, "_j": {"$nin": list(mc.MOVEMENT_TYPES)}}},
            {"$group": {"_id": {"j": "$_j", "p": _teks("$product_id")}, "n": {"$sum": 1}}}]
    return await db.inventory_movements.aggregate(pipe, allowDiskUse=True).to_list(1000)


def _peringatan_jenis(asing: List[Dict[str, Any]], prods: Dict[str, Any]) -> List[Dict[str, Any]]:
    out = []
    for a in asing:
        kode, pid = a["_id"].get("j") or "", a["_id"].get("p") or ""
        nama = (prods.get(pid) or {}).get("sku") or "produk"
        out.append({"kode": "JENIS_TAK_DIKENAL", "product_id": pid, "jenis": kode, "jumlah": int(a["n"]),
                    "teks": (f"{a['n']} mutasi {nama} berjenis tidak dikenal ({mc.info(kode)['label']}) — "
                             "dihitung menurut tanda qty-nya; periksa asal datanya.")})
    return out


async def _segmen_cocok(ctx: Any, f: Saringan, per: str) -> Tuple[set, List[Dict[str, Any]]]:
    """Saringan arah/jenis/cari pada ringkasan: segmen yang punya ≥1 mutasi cocok di periode (angkanya tetap utuh)."""
    q, peringatan = await _saring_baris(ctx, f)
    pipe = [{"$match": q}, *tahap_arah(), *tahap_lot(f, per)]
    if f.arah:
        pipe.append({"$match": _saring_arah(f.arah)})
    pipe.append({"$group": {"_id": _kunci(per)}})
    rows = await db.inventory_movements.aggregate(pipe, allowDiskUse=True).to_list(BATAS_SEGMEN + 1)
    return {_kt(r["_id"]) for r in rows}, peringatan


async def _nama(product_ids: List[str], warehouse_ids: List[str]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    prods = {p["id"]: p for p in await db.products.find(
        {"id": {"$in": product_ids}}, {"_id": 0, "id": 1, "sku": 1, "name": 1, "base_unit": 1}).to_list(len(product_ids) + 1)}
    whs = {w["id"]: w for w in await db.warehouses.find(
        {"id": {"$in": warehouse_ids}}, {"_id": 0}).to_list(len(warehouse_ids) + 1)}
    return prods, whs


def _angka(v: float) -> str:
    from core_utils import qty_num_id
    return qty_num_id(v)


def _teks_selisih(row: Dict[str, Any]) -> str:
    seg = row["sku"] or row["product_name"] or "produk ini"
    seg += f" · {row['warehouse_name']}" if row.get("warehouse_name") else ""
    seg += f" · lot {row['lot']}" if row.get("lot") else ""
    u = row["unit"]
    teks = (f"Buku mutasi tidak lengkap untuk {seg}: selisih {_angka(row['selisih_buku'])} {u} (saldo menurut "
            f"mutasi {_angka(row['saldo_buku'])} {u}, roll fisik sekarang {_angka(row['saldo_roll'])} {u}).")
    if row["selisih_buku"] > 0 and abs(row["selisih_buku"] - row["dalam_perjalanan"]) <= AMBANG:
        teks += (" Sebesar barang dalam perjalanan — kemungkinan Perintah Simpan (PA) antar gedung yang mutasinya "
                 "baru ditulis saat barang tiba.")
    return teks


async def _baris_ringkas(ctx: Any, f: Saringan, keys: Any, buku: Dict[Any, Any], roll_now: Dict[Any, Any],
                         prods: Dict[str, Any], whs: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Baris ringkasan (tanpa jumlah roll) untuk `keys`, terurut; segmen yang seluruh angkanya nol tidak ikut."""
    per = f.per
    labels = await label_lot([k[2] for k in keys], ctx, f.entity_id) if per == "lot" else {}
    rows: List[Dict[str, Any]] = []
    for k in keys:
        b, rn = buku.get(k) or {}, roll_now.get(k) or {}
        p = prods.get(k[0]) or {}
        awal, masuk, keluar = _r(b.get("awal")), _r(b.get("masuk")), _r(b.get("keluar"))
        varian = _r(b.get("varian"))
        row: Dict[str, Any] = {"product_id": k[0], "sku": p.get("sku", ""), "product_name": p.get("name", ""),
                               "unit": p.get("base_unit") or b.get("unit") or rn.get("unit") or "",
                               "saldo_awal": awal, "masuk": masuk, "keluar": keluar, "pindah": _r(b.get("pindah")),
                               "ganti_varian": varian, "saldo_akhir": _r(awal + masuk - keluar + varian),
                               "roll_awal": 0, "roll_akhir": 0,
                               "dalam_perjalanan": _r(rn.get("transit")), "saldo_buku": _r(b.get("buku")),
                               "saldo_roll": _r(rn.get("fisik")), "jumlah_mutasi": int(b.get("n") or 0)}
        if per == "gudang":
            row.update(warehouse_id=k[1], warehouse_name=(whs.get(k[1]) or {}).get("name") or "Gudang tanpa nama")
        elif per == "lot":
            row["lot"], row["lot_label"] = k[2], labels.get(k[2], "")
        row["selisih_buku"] = _r(row["saldo_buku"] - row["saldo_roll"])
        kosong = not any((row["saldo_awal"], row["masuk"], row["keluar"], row["pindah"], row["ganti_varian"],
                          row["jumlah_mutasi"], row["dalam_perjalanan"], abs(row["selisih_buku"]) > AMBANG))
        if not kosong:
            rows.append(row)
    rows.sort(key=lambda r: (r["sku"] or r["product_name"] or r["product_id"], r.get("warehouse_name", ""),
                             r.get("lot", "")))
    return rows


def _isi_roll(rows: List[Dict[str, Any]], rolls_led: Dict[Any, Any]) -> None:
    for row in rows:
        rl = rolls_led.get((row["product_id"], row.get("warehouse_id") or "", row.get("lot") or "")) or {}
        row["roll_awal"], row["roll_akhir"] = int(rl.get("roll_awal") or 0), int(rl.get("roll_akhir") or 0)


def _pita_selisih(row: Dict[str, Any]) -> Dict[str, Any]:
    return {"kode": "SELISIH_BUKU", "teks": _teks_selisih(row), "product_id": row["product_id"],
            "nilai": row["selisih_buku"], **{x: row[x] for x in ("warehouse_id", "lot") if x in row}}


def _pita_potong(*isi: Any) -> List[Dict[str, Any]]:
    if max((len(x) for x in isi), default=0) <= BATAS_SEGMEN:
        return []
    return [{"kode": "TERPOTONG", "teks": f"Lebih dari {BATAS_SEGMEN:,} segmen — persempit saringan; "
                                          "ringkasan ini tidak lengkap.".replace(",", ".")}]


async def ringkasan(ctx: Any, f: Saringan) -> Dict[str, Any]:
    """Ringkasan LENGKAP per segmen (produk | produk×gudang | produk×lot) + peringatan pemeriksaan diri — berkas Excel
    dan pemakai API. Layar memakai `halaman_ringkasan` + `periksa_ringkasan` (G5-D)."""
    per = f.per
    q = await _cakupan("inventory_movements", ctx, f)
    buku, rolls_led, roll_now, asing, cocok, meta = await asyncio.gather(
        _buku(q, f, per), _jumlah_roll(q, f, per), _roll_sekarang(ctx, f, per), _jenis_asing(q, f),
        _cocok_bila_saring(ctx, f, per), scope_meta(ctx, f.entity_id or None))
    keys = set(buku) | set(roll_now)
    if cocok is not None:
        keys &= cocok[0]
    prods, whs = await _nama(sorted({k[0] for k in keys if k[0]} | {a["_id"].get("p") or "" for a in asing}),
                             sorted({k[1] for k in keys if k[1]}))
    rows = await _baris_ringkas(ctx, f, keys, buku, roll_now, prods, whs)
    _isi_roll(rows, rolls_led)
    peringatan = [_pita_selisih(r) for r in rows if abs(r["selisih_buku"]) > AMBANG]
    peringatan += _peringatan_jenis(asing, prods) + (cocok[1] if cocok else []) + _pita_potong(buku, roll_now, rolls_led)
    return {"periode": {"dari": f.dari, "sampai": f.sampai}, "per": per, "cakupan": meta.get("label", ""),
            "rows": rows, "peringatan": peringatan, "lot_kode": f.lot_kode or []}


async def _cocok_bila_saring(ctx: Any, f: Saringan, per: str) -> Optional[Tuple[set, List[Dict[str, Any]]]]:
    return await _segmen_cocok(ctx, f, per) if (f.arah or f.jenis or f.cari) else None


# ── G5-D — ringkasan untuk layar: halaman dulu, pemeriksaan seluruh buku menyusul ────────────────────────────────
async def _barang_urut(ids: List[Any]) -> List[Any]:
    """Barang bermaster urut SKU, lalu sisanya (tanpa SKU / masternya tidak ada) menurut id."""
    sku = {p["id"]: p["sku"] async for p in db.products.find({"id": {"$in": ids}, "sku": {"$gt": ""}},
                                                             {"_id": 0, "id": 1, "sku": 1})}
    return sorted(ids, key=lambda i: (i not in sku, sku.get(i, ""), str(i or "")))


async def _calon(ctx: Any, f: Saringan, q: Dict[str, Any], cocok: Optional[set]) -> Optional[List[Any]]:
    """Semua barang yang mungkin tampil, terurut; None = cakupan besar tanpa saringan (barang dibaca bertahap menurut SKU)."""
    if f.product_id:
        return [f.product_id]
    if cocok is not None:
        return await _barang_urut(sorted({k[0] for k in cocok}))
    if not f.lot and await db.inventory_movements.count_documents(q, limit=MUTASI_SEDIKIT + 1) > MUTASI_SEDIKIT:
        return None
    return await _barang_urut(await _barang_bermutasi(ctx, f, q))


async def _barang_bermutasi(ctx: Any, f: Saringan, q: Dict[str, Any]) -> List[Any]:
    """Id barang yang punya mutasi atau roll di cakupan ("" = tanpa barang)."""
    qr = await _cakupan("inventory_rolls", ctx, f)
    pipe = lambda x: [{"$match": x}, {"$group": {"_id": _teks("$product_id")}}]   # noqa: E731
    a, b = await asyncio.gather(db.inventory_movements.aggregate(pipe(q)).to_list(None),
                                db.inventory_rolls.aggregate(pipe(qr)).to_list(None))
    return sorted({r["_id"] for r in [*a, *b]})


async def _kelompok_barang(ctx: Any, f: Saringan, q: Dict[str, Any], cocok: Optional[set], sesudah: str):
    """Barang sesudah `sesudah` (id barang terakhir halaman lalu), bertahap: kelompok kecil dulu, lalu membesar."""
    semua = await _calon(ctx, f, q, cocok)
    n = 50
    if semua is not None:
        i = semua.index(sesudah) + 1 if sesudah in semua else 0
        while i < len(semua):
            yield semua[i:i + n]
            i, n = i + n, n * 4
        return
    akhir = await db.products.find_one({"id": sesudah, "sku": {"$gt": ""}}, {"_id": 0, "sku": 1}) if sesudah else None
    if akhir or not sesudah:
        sku = akhir["sku"] if akhir else ""   # SKU unik (`uniq_sku`): cukup SKU sebagai penanda urutan
        while True:
            isi = await db.products.find({"sku": {"$gt": sku}}, {"_id": 0, "id": 1, "sku": 1}).sort("sku", 1).limit(n).to_list(n)
            if isi:
                yield [p["id"] for p in isi]
            if len(isi) < n:
                break
            sku, n = isi[-1]["sku"], n * 4
        sesudah = ""
    ids = await _barang_bermutasi(ctx, f, q)
    ber_sku = {p["id"] async for p in db.products.find({"id": {"$in": ids}, "sku": {"$gt": ""}}, {"_id": 0, "id": 1})}
    sisa = [i for i in ids if i not in ber_sku]
    sisa = sisa[sisa.index(sesudah) + 1:] if sesudah in sisa else sisa
    if sisa:
        yield sisa


async def halaman_ringkasan(ctx: Any, f: Saringan, sesudah: str = "", baris: int = BARIS_HALAMAN) -> Dict[str, Any]:
    """Satu halaman ringkasan menurut SKU, angkanya sama dengan `ringkasan`: hanya mutasi & roll barang halaman itu yang
    dibaca. Seluruh segmen satu barang selalu sehalaman, jadi `lanjut` cukup id barang terakhir ("" = habis)."""
    per, baris = f.per, max(1, min(int(baris or BARIS_HALAMAN), BATAS_BARIS))
    q = await _cakupan("inventory_movements", ctx, f if f.lot else replace(f, per="produk"))   # lot roll dibaca per kelompok
    cocok, meta = await asyncio.gather(_cocok_bila_saring(ctx, f, per), scope_meta(ctx, f.entity_id or None))
    rows: List[Dict[str, Any]] = []
    lanjut = ""
    async for barang in _kelompok_barang(ctx, f, q, cocok[0] if cocok else None, sesudah):
        if len(rows) >= baris:   # masih ada barang sesudah halaman ini
            lanjut = rows[-1]["product_id"]
            break
        fb = replace(f, produk=[*barang, None] if "" in barang else barang, lot_roll=None)
        qb = await _cakupan("inventory_movements", ctx, fb)
        buku, roll_now = await asyncio.gather(_buku(qb, fb, per), _roll_sekarang(ctx, fb, per))
        keys = set(buku) | set(roll_now)
        if cocok:
            keys &= cocok[0]
        prods, whs = await _nama(sorted({k[0] for k in keys if k[0]}), sorted({k[1] for k in keys if k[1]}))
        baru = await _baris_ringkas(ctx, fb, keys, buku, roll_now, prods, whs)
        urut = {p: i for i, p in enumerate(barang)}
        baru.sort(key=lambda r: urut[r["product_id"]])   # segmen satu barang tetap urut gudang/lot (urutan stabil)
        i = max(0, baris - len(rows))
        while 0 < i < len(baru) and baru[i]["product_id"] == baru[i - 1]["product_id"]:
            i += 1
        rows += baru[:i]
        if len(baru) > i:
            lanjut = rows[-1]["product_id"]
            break
    if rows:
        ids = sorted({r["product_id"] for r in rows})
        fb = replace(f, produk=[*ids, None] if "" in ids else ids, lot_roll=None)
        _isi_roll(rows, await _jumlah_roll(await _cakupan("inventory_movements", ctx, fb), fb, per))
    return {"periode": {"dari": f.dari, "sampai": f.sampai}, "per": per, "cakupan": meta.get("label", ""),
            "rows": rows, "lanjut": lanjut, "peringatan": cocok[1] if cocok else [], "lot_kode": f.lot_kode or []}


async def periksa_ringkasan(ctx: Any, f: Saringan) -> Dict[str, Any]:
    """Pemeriksaan seluruh ringkasan tanpa mengirim barisnya: jumlah baris, jumlah selisih buku, selisih terbesar
    (`PITA_SELISIH`), jenis yang tidak dikenal. Dibaca layar SESUDAH halaman pertama tampil."""
    per = f.per
    q = await _cakupan("inventory_movements", ctx, f)
    buku, roll_now, asing, cocok = await asyncio.gather(
        _buku(q, f, per), _roll_sekarang(ctx, f, per), _jenis_asing(q, f), _cocok_bila_saring(ctx, f, per))
    keys = set(buku) | set(roll_now)
    if cocok is not None:
        keys &= cocok[0]
    rows = await _baris_ringkas(ctx, f, keys, buku, roll_now, {}, {})
    beda = sorted((r for r in rows if abs(r["selisih_buku"]) > AMBANG), key=lambda r: (-abs(r["selisih_buku"]), r["product_id"]))
    sebut = {(r["product_id"], r.get("warehouse_id") or "", r.get("lot") or "") for r in beda[:PITA_SELISIH]}
    prods, whs = await _nama(sorted({k[0] for k in sebut if k[0]} | {a["_id"].get("p") or "" for a in asing[:PITA_SELISIH]}),
                             sorted({k[1] for k in sebut if k[1]}))
    pita = sorted((_pita_selisih(r) for r in await _baris_ringkas(ctx, f, sebut, buku, roll_now, prods, whs)),
                  key=lambda p: -abs(p["nilai"]))
    if len(beda) > PITA_SELISIH:
        pita.append({"kode": "SELISIH_BUKU", "teks": (
            f"Masih ada {_angka(len(beda) - PITA_SELISIH)} baris lain yang buku mutasinya berselisih — lihat kolom Selisih "
            "buku, atau unduh ringkasan Excel untuk daftar lengkapnya.")})
    pita += _peringatan_jenis(asing[:PITA_SELISIH], prods)
    if len(asing) > PITA_SELISIH:
        pita.append({"kode": "JENIS_TAK_DIKENAL", "teks": (
            f"Masih ada {_angka(len(asing) - PITA_SELISIH)} kelompok mutasi lain berjenis tidak dikenal — unduh ringkasan "
            "Excel untuk daftar lengkapnya.")})
    return {"jumlah": len(rows), "jumlah_selisih": len(beda), "peringatan": pita + _pita_potong(buku, roll_now)}


# ── Rincian & kartu stok ───────────────────────────────────────────────────────────────────────────────────────
_PROYEKSI = {"_id": 0, "id": 1, "timestamp": 1, "book_date": 1, "movement_type": 1, "label_jenis": 1, "arah": 1,
             "efek_saldo": 1, "qty_bertanda": 1, "unit": 1, "product_id": 1, "warehouse_id": 1, "owner_entity_id": 1,
             "roll_id": 1, "qty_rolls": 1, "lot": 1, "source_document": 1, "source_doc_type": 1, "source_doc_id": 1,
             "dari": 1, "ke": 1, "pelaku": 1, "from_owner_entity_id": 1, "to_owner_entity_id": 1, "type": 1,
             "from_warehouse_id": 1, "to_warehouse_id": 1, "_li": 1, "lot_move_qty": 1, "from_sku": 1, "to_sku": 1}
#: Field mentah yang dibutuhkan kait baris Pusat Export (`bentuk_ekspor`; proyeksi `hook_paths` di `export_registry`).
FIELD_EKSPOR = ("book_date", "timestamp", "roll_id", "warehouse_id", "from_warehouse_id", "to_warehouse_id",
                "dari", "ke", "source_document", "source_doc_type", "source_doc_id", "product_id", "movement_type",
                "type", "label_jenis", "arah", "qty_bertanda", "efek_saldo", "unit", "lot", "qty_rolls", "pelaku",
                "owner_entity_id", "from_sku", "to_sku")   # KODE Task 7 — asal/tujuan pindah varian grade (kode)
#: Kolom kait baris Pusat Export ← kunci baris layar (`_bentuk`): nilai yang SAMA dengan rincian layar.
KOLOM_EKSPOR = {"timestamp": "timestamp", "tanggal_buku": "tanggal", "dokumen": "dokumen", "sku": "sku", "produk": "product_name",
                "gudang": "warehouse_name", "roll_no": "roll_no", "dari": "dari", "ke": "ke", "lot_label": "lot_label"}


def iso_utc(ts: Any) -> str:
    """Stempel waktu tersimpan → ISO ber-zona. Stempel lama tanpa zona dibaca UTC (konvensi stempel tersimpan,
    lihat kepala modul) — sama dengan penyaring periode yang membandingkannya dengan batas UTC."""
    s = str(ts or "").strip()
    return f"{s}+00:00" if _ISO_TANPA_ZONA.match(s) else s


def _tanggal(m: Dict[str, Any]) -> str:
    """Tanggal buku WIB baris: `book_date` (PK-37); baris lama → `timestamp` (UTC) → tanggal WIB; tanpa waktu → ""."""
    if m.get("book_date"):
        return str(m["book_date"])
    ts = iso_utc(m.get("timestamp"))
    if not ts:
        return ""   # `tanggal_buku("")` = hari ini — salah untuk baris tanpa stempel waktu
    try:
        return tanggal_buku(ts)
    except ValueError:
        return ""


async def _peta_tampil(docs: List[Dict[str, Any]]) -> Tuple[Dict[str, Any], Dict[str, Dict[str, str]], Dict[str, str]]:
    """Gudang (id → dokumen), rak per gudang (id rak → kode), nomor roll (id → nomor) untuk satu halaman baris."""
    from services.placement_rules import flatten_nodes
    roll_ids = sorted({r for d in docs for r in _id_roll(d.get("roll_id"))})
    nomor = {r["id"]: r.get("roll_no") or "" for r in await db.inventory_rolls.find(
        {"id": {"$in": roll_ids}}, {"_id": 0, "id": 1, "roll_no": 1}).to_list(len(roll_ids) + 1)}
    wids = sorted({d.get(k) or "" for d in docs for k in ("warehouse_id", "from_warehouse_id", "to_warehouse_id")} - {""})
    whs = {w["id"]: w for w in await db.warehouses.find({"id": {"$in": wids}}, {"_id": 0}).to_list(len(wids) + 1)}
    rak = {wid: {str(n["bin"].get("id")): n["bin"].get("code") or n["bin"].get("name") or "" for n in flatten_nodes(w)}
           for wid, w in whs.items()}
    return whs, rak, nomor


def _terapkan(d: Dict[str, Any], whs: Dict[str, Any], rak: Dict[str, Dict[str, str]], nomor: Dict[str, str]) -> None:
    """Isi teks tampil SATU baris (in-place): `dari`/`ke` = nama gudang asal/tujuan · nilai aturan bersama (id rak
    lama → kode rak gudang baris itu), `roll_no`, `tanggal_buku`, `timestamp` ber-zona."""
    kode_rak = rak.get(d.get("warehouse_id") or "") or {}
    for sisi, kunci in (("from", "dari"), ("to", "ke")):
        nilai = d.get(kunci) or ""
        gudang = (whs.get(d.get(f"{sisi}_warehouse_id") or "") or {}).get("name") or ""
        d[kunci] = " · ".join(x for x in (gudang, kode_rak.get(nilai, nilai)) if x)
    ids = _id_roll(d.get("roll_id"))
    d["roll_no"] = ", ".join(nomor.get(i) or "" for i in ids[:3]) + (" …" if len(ids) > 3 else "")
    d["tanggal_buku"] = _tanggal(d)
    if d.get("timestamp"):
        d["timestamp"] = iso_utc(d["timestamp"])


async def terjemah_tampil(docs: List[Dict[str, Any]]) -> Tuple[Dict[str, Any], Dict[str, Dict[str, str]],
                                                                 Dict[str, str]]:
    """SATU penerjemah teks tampil untuk rincian layar, kartu stok, dan berkas Pusat Export (in-place)."""
    peta = await _peta_tampil(docs)
    for d in docs:
        _terapkan(d, *peta)
    return peta


async def bentuk_ekspor(docs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Kait baris Pusat Export (`export_registry` `row_hook`): baris dibentuk `_bentuk` yang SAMA dengan rincian layar,
    lalu kolom tampilnya (`KOLOM_EKSPOR`: tanggal buku, dokumen bernomor manusia, SKU/produk/gudang, nomor roll,
    asal/tujuan terbaca) disalin ke dokumen ekspor — tanpa id teknis."""
    rows = await _bentuk([dict(d) for d in docs], cross_entity=True)
    for d, r in zip(docs, rows):
        d.update({kolom: r.get(kunci, "") for kolom, kunci in KOLOM_EKSPOR.items()})
    return docs


async def _bentuk(docs: List[Dict[str, Any]], cross_entity: bool) -> List[Dict[str, Any]]:
    """Baris tampil: nomor dokumen manusia + tautan, nomor roll, nama produk/gudang, asal/tujuan terbaca."""
    from services.doc_refs_service import link_of
    from services.movement_label_service import attach_counterparty_labels, attach_source_labels, source_doc_ref
    if not docs:
        return []
    await attach_source_labels(docs)
    await attach_counterparty_labels(docs, cross_entity=cross_entity)
    whs, _rak, _nomor = await terjemah_tampil(docs)
    prods = (await _nama(sorted({d.get("product_id") or "" for d in docs}), []))[0]
    labels = await label_lot([d.get("lot") or "" for d in docs],
                             pemilik=[d.get("owner_entity_id") or "" for d in docs])
    out = []
    for d in docs:
        ref = source_doc_ref(d)
        sd = str(d.get("source_document") or "")
        p, wid = prods.get(d.get("product_id") or "") or {}, d.get("warehouse_id") or ""
        gv = (d.get("movement_type") or "") == GANTI_VARIAN   # KODE Task 7 — satu peristiwa pindah varian (sepasang)
        if gv:   # asal → tujuan = kode varian lama → baru (+ lot)
            d["dari"] = " · ".join(x for x in (d.get("from_sku"), d.get("dari")) if x)
            d["ke"] = " · ".join(x for x in (d.get("to_sku"), d.get("ke")) if x)
        out.append({
            # B-8: dua belahan pindah lot (lot asal & tujuan sama-sama cocok saringan) → id baris tetap unik
            "id": f"{d.get('id')}#masuk" if d.get("lot_move_qty") and d.get("_li") else d.get("id"),
            "timestamp": d.get("timestamp") or "", "tanggal": d["tanggal_buku"],
            "movement_type": d.get("movement_type") or d.get("type") or "", "label": d.get("label_jenis", ""),
            "arah": d.get("arah"), "fisik": d.get("arah") != "non_fisik", "ganti_varian": gv,
            "dokumen": "" if sd.startswith("putaway:") else d.get("source_document_label", "") if sd else "",
            "dokumen_hilang": bool(d.get("source_document_missing")),
            "dokumen_link": ({**link_of(ref["doc_type"], {"id": ref["doc_id"]}), **ref,
                              "number": d.get("source_document_label", "")}
                             if ref and not d.get("source_document_missing") else None),
            "roll_id": d.get("roll_id") or "", "roll_no": d["roll_no"],
            "lot": d.get("lot") or "", "lot_label": labels.get(d.get("lot") or "", ""),
            "quantity": _r(d.get("qty_bertanda")), "efek_saldo": _r(d.get("efek_saldo")),
            "unit": d.get("unit") or p.get("base_unit") or "", "qty_rolls": d.get("qty_rolls"),
            "dari": d["dari"], "ke": d["ke"], "pelaku": d.get("pelaku") or "",
            "product_id": d.get("product_id") or "", "sku": p.get("sku", ""), "product_name": p.get("name", ""),
            "warehouse_id": wid, "warehouse_name": (whs.get(wid) or {}).get("name", ""),
            **{k: d[k] for k in ("counterparty_entity_name", "counterparty_direction", "counterparty_label") if d.get(k)},
        })
    return out


async def rincian(ctx: Any, f: Saringan, skip: int = 0, limit: int = 50) -> Dict[str, Any]:
    """Rincian berhalaman (terbaru dulu): `{total, skip, limit, rows, peringatan}`."""
    skip, limit = max(0, int(skip or 0)), max(1, min(int(limit or 50), BATAS_RINCIAN))
    q, peringatan = await _saring_baris(ctx, f)
    halaman = [{"$sort": {"timestamp": -1, "id": -1}}, {"$skip": skip}, {"$limit": limit}]
    turunan = [*tahap_arah(), *tahap_lot(f, "produk")]
    if f.arah or len(turunan) > len(tahap_arah()):
        turunan += [{"$match": _saring_arah(f.arah)}] if f.arah else []
        hitung, pipe = [{"$match": q}, *turunan, {"$count": "n"}], [{"$match": q}, *turunan, *halaman]
    else:   # G5-D — tanpa saringan arah/lot, tanda qty tidak ikut menyaring: cukup dihitung untuk baris halaman ini
        hitung, pipe = [{"$match": q}, {"$count": "n"}], [{"$match": q}, *halaman, *turunan]
    hit, docs = await asyncio.gather(
        db.inventory_movements.aggregate(hitung, allowDiskUse=True).to_list(1),
        db.inventory_movements.aggregate([*pipe, *tahap_tampil(), {"$project": _PROYEKSI}], allowDiskUse=True).to_list(limit))
    return {"total": int(hit[0]["n"]) if hit else 0, "skip": skip, "limit": limit,
            "rows": await _bentuk(docs, ctx.is_cross_entity), "peringatan": peringatan, "lot_kode": f.lot_kode or []}


async def kartu_stok(ctx: Any, f: Saringan) -> Dict[str, Any]:
    """Kartu stok satu produk (+ gudang/lot): saldo awal, baris mutasi FISIK naik waktu + saldo berjalan, saldo akhir,
    selisih buku. Mutasi non-fisik (reservasi, tahan, QC) tidak mengubah saldo → tidak masuk kartu."""
    if not f.product_id:
        raise HTTPException(status_code=400, detail="Pilih produk untuk kartu stok.")
    f.per, f.arah, f.jenis, f.cari = "produk", "", "", ""
    q = await _cakupan("inventory_movements", ctx, f)
    pipe = [{"$match": {"$and": [q, saring_periode(f.dari, f.sampai)]}}, *tahap_arah(), *tahap_lot(f, "produk"),
            {"$match": {"arah": {"$ne": "non_fisik"}}}, {"$sort": {"timestamp": 1, "id": 1}},
            {"$limit": BATAS_KARTU + 1}, *tahap_tampil(), {"$project": _PROYEKSI}]
    buku_semua, roll_semua, asing, docs, nama = await asyncio.gather(
        _buku(q, f, "produk"), _roll_sekarang(ctx, f, "produk"), _jenis_asing(q, f),
        db.inventory_movements.aggregate(pipe, allowDiskUse=True).to_list(BATAS_KARTU + 1),
        _nama([f.product_id], []))
    buku = buku_semua.get((f.product_id, "", "")) or {}
    roll = roll_semua.get((f.product_id, "", "")) or {}
    terpotong = len(docs) > BATAS_KARTU
    rows = await _bentuk(docs[:BATAS_KARTU], ctx.is_cross_entity)
    rows.sort(key=lambda r: (r["tanggal"], r["timestamp"]))   # urut tanggal buku (dokumen bertanggal mundur)
    awal = _r(buku.get("awal"))
    berjalan = awal
    for r in rows:
        berjalan = _r(berjalan + r["efek_saldo"])
        r["saldo_berjalan"] = berjalan
    varian = _r(buku.get("varian"))
    akhir = _r(awal + _r(buku.get("masuk")) - _r(buku.get("keluar")) + varian)
    p = nama[0].get(f.product_id) or {}
    seg = {"sku": p.get("sku", ""), "product_name": p.get("name", ""), "unit": p.get("base_unit") or "",
           "ganti_varian": varian,
           "dalam_perjalanan": _r(roll.get("transit")), "saldo_buku": _r(buku.get("buku")),
           "saldo_roll": _r(roll.get("fisik"))}
    seg["selisih_buku"] = _r(seg["saldo_buku"] - seg["saldo_roll"])
    peringatan = []
    if abs(seg["selisih_buku"]) > AMBANG:
        peringatan.append({"kode": "SELISIH_BUKU", "product_id": f.product_id, "nilai": seg["selisih_buku"],
                           "teks": _teks_selisih({**seg, "warehouse_name": "", "lot": f.lot})})
    peringatan += _peringatan_jenis(asing, nama[0])
    if terpotong:
        peringatan.append({"kode": "TERPOTONG", "teks": f"Lebih dari {BATAS_KARTU:,} baris di periode ini — kartu hanya "
                                                         "menampilkan baris awal; persempit periode.".replace(",", ".")})
    # judul kartu: teks lot staf bila yang disaring kode lot ERP (saringan berupa teks label sudah terbaca apa adanya)
    lot_label = (await label_lot([f.lot], ctx, f.entity_id)).get(f.lot, "") if f.lot else ""
    return {"periode": {"dari": f.dari, "sampai": f.sampai}, "product_id": f.product_id,
            "warehouse_id": f.warehouse_id, "lot": f.lot, "lot_label": lot_label, "lot_kode": f.lot_kode or [],
            **seg, "saldo_awal": awal, "rows": rows,
            "saldo_akhir": akhir, "terpotong": terpotong, "peringatan": peringatan}


# ── Excel ringkasan ────────────────────────────────────────────────────────────────────────────────────────────
_KOLOM_XLSX = (("sku", "SKU"), ("product_name", "Produk"), ("warehouse_name", "Gudang"), ("lot", "Lot"),
               ("lot_label", "Lot label/Excel"),
               ("unit", "Satuan"), ("saldo_awal", "Saldo awal"), ("masuk", "Masuk"), ("keluar", "Keluar"),
               ("pindah", "Pindah (tidak mengubah saldo)"), ("saldo_akhir", "Saldo akhir"),
               ("roll_awal", "Roll awal"), ("roll_akhir", "Roll akhir"), ("dalam_perjalanan", "Dalam perjalanan"),
               ("selisih_buku", "Selisih buku"),
               # KODE Task 7 — kolom baru DI AKHIR (kolom lama tidak bergeser; saldo akhir sudah memuatnya)
               ("ganti_varian", "Ganti varian grade (stok gudang tetap)"))


def xlsx_ringkasan(data: Dict[str, Any]) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from services.export_engine import safe_text
    per = data.get("per") or "produk"
    kolom = [c for c in _KOLOM_XLSX if (c[0] != "warehouse_name" or per == "gudang")
             and (c[0] not in ("lot", "lot_label") or per == "lot")]
    wb = Workbook()
    ws = wb.active
    ws.title = "Ringkasan"
    p = data["periode"]
    for baris in (["Laporan Mutasi Stok"], ["Periode (tanggal buku WIB)", f"{p['dari']} s/d {p['sampai']}"],
                  ["Cakupan", data.get("cakupan") or "—"], ["Ringkasan per", per], []):
        ws.append([safe_text(v) for v in baris])
    ws["A1"].font = Font(bold=True, size=13)
    ws.append([lbl for _k, lbl in kolom])
    for c in ws[ws.max_row]:
        c.font = Font(bold=True)
    for r in data["rows"]:
        ws.append([safe_text(r.get(k, "")) for k, _l in kolom])
    if data.get("peringatan"):
        ws.append([])
        ws.append(["Peringatan"])
        ws.cell(row=ws.max_row, column=1).font = Font(bold=True)
        for w in data["peringatan"]:
            ws.append([w["kode"], safe_text(w["teks"])])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
