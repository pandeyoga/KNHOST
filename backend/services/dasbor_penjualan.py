"""G5-A — angka Dasbor Penjualan: kartu, tren, rincian yang bisa dibelah, dan dokumen pembentuk angka.

Definisi angkanya di `definisi_penjualan` (Pesanan dan Terkirim); berkas ini hanya memotong tabel fakta menurut tanggal,
PT, cakupan data peran, dan saringan layar. Semua keluaran satu layar (kartu, grafik, tabel, daftar dokumen, unduhan)
berasal dari `Saringan` yang sama, jadi jumlah di setiap bagian selalu bertemu.

Cakupan: PT dari konteks badan usaha; peran bercakupan "milik sendiri"/"tim" (`data_scope`) hanya melihat PORSI sales
mereka (`sales_id` fakta = pembagian pesanan yang juga dipakai insentif); pagar lini produk akun ikut berlaku.
Nominal: bila kelompok harga jual tersembunyi bagi pembaca, tidak ada nilai, persen perubahan nilai, porsi, atau urutan
menurut nilai yang dihitung keluar dari sini (penyamaran respons `nominal_registry` tetap lapis kedua;
karena itu uang memakai kunci `nilai`, hitungan memakai `angka`).
"""
from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass, field, replace
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple
from weakref import WeakKeyDictionary

from db import db
from pagination import build_search
from services import definisi_penjualan as defs
from services.analytics_time import Period, _add_months, _month_end, compare_period, fmt_id, now_wib, resolve_period
from services.cari_dokumen import id_barang, klausa_cari, seperti_terlihat
from services.definisi_penjualan import PESANAN, TERKIRIM

FAKTA = {PESANAN: "fact_sales_lines", TERKIRIM: "fact_shipment_sales"}
NILAI = {PESANAN: defs.NILAI_FAKTA_PESANAN, TERKIRIM: defs.NILAI_FAKTA_TERKIRIM}

#: Isian kosong di saringan & tabel (toko tanpa kota, barang tanpa warna, …).
KOSONG = "__kosong__"
#: Cara membelah angka → (isian fakta, judul, teks bila kosong).
BELAH: Dict[str, Tuple[str, str, str]] = {
    "pelanggan": ("customer_id", "Pelanggan", "Tanpa pelanggan"),
    "barang": ("product_id", "Barang", "Tanpa rincian barang"),
    "kategori": ("category", "Kategori", "Tanpa kategori"),
    "warna": ("color", "Warna", "Tanpa warna"),
    "kota": ("customer_city", "Kota", "Tanpa kota"),
    "sales": ("sales_id", "Sales", "Tanpa sales"),
    "saluran": ("channel", "Saluran", "Belum digolongkan"),
    "pt": ("entity_id", "PT", "Tanpa PT"),
}
#: Isian yang namanya berbeda di fakta Terkirim (`category` di sana = penyaring insentif).
ISIAN_TERKIRIM = {"category": "product_category"}
BUTIR = ("hari", "minggu", "bulan")
#: Batas panjang periode per butir grafik; lebih panjang → butir berikutnya dipakai.
MAKS_HARI = {"hari": 186, "minggu": 1100}
MAKS_PERIODE_HARI = 3700

BANDING = {"tidak": "Tanpa pembanding", "sebelumnya": "Periode sebelumnya",
           "bulan_lalu": "Bulan lalu, jumlah hari yang sama", "tahun_lalu": "Tahun lalu"}
#: Yang tidak dihitung sebagai Pesanan, ditampilkan terpisah supaya pembaca tahu ke mana selisihnya.
TIDAK_DIHITUNG = {"batal": "Batal", "draf": "Draf", "ditolak": "Ditolak atau kedaluwarsa", "sample": "Pesanan sample",
                  "pengganti": "Pengganti retur"}
JENIS_KIRIM = {"kirim": "Pengiriman", "pesanan_lama": "Pesanan tanpa surat jalan", "retur": "Retur",
               "koreksi": "Koreksi turun (nota kredit)", "koreksi_naik": "Koreksi naik (nota debit)"}
_HARI = ("Sen", "Sel", "Rab", "Kam", "Jum", "Sab", "Min")
_BULAN = ("Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des")


class SaringanSalah(ValueError):
    """Pilihan layar tidak sah → kalimat untuk pengguna."""


@dataclass(frozen=True)
class Saringan:
    periode: Period
    entity_ids: List[str]
    banding: Optional[Period] = None
    cara_banding: str = "tidak"
    dims: Dict[str, List[str]] = field(default_factory=dict)
    pemilik: Optional[List[str]] = None        # None = semua sales; selain itu hanya porsi sales ini
    lini: Dict[str, Any] = field(default_factory=dict)
    tersembunyi: bool = False                  # nominal harga jual disembunyikan bagi pembaca

    def ditambah(self, belah: str, nilai: str) -> "Saringan":
        return replace(self, dims={**self.dims, belah: [nilai]})


# ── Periode ──────────────────────────────────────────────────────────────────────────────────────────────────────────
PRESET = {"hari_ini": "today", "kemarin": "yesterday", "7_hari": "last_7d", "30_hari": "last_30d", "bulan_ini": "mtd",
          "bulan_lalu": "last_month", "kuartal_ini": "qtd", "kuartal_lalu": "last_quarter", "tahun_ini": "ytd",
          "tahun_lalu": "last_year", "12_bulan": "last_12m", "bebas": "custom"}


def periode_dari(pilihan: str, dari: str = "", sampai: str = "", hari_ini: Optional[date] = None) -> Period:
    if pilihan not in PRESET:
        raise SaringanSalah("Pilihan periode tidak dikenal.")
    try:
        p = resolve_period(PRESET[pilihan], dari or None, sampai or None, today=hari_ini)
    except ValueError as exc:
        if pilihan == "bebas" and not dari:
            raise SaringanSalah("Isi tanggal awal periode.") from exc
        if "lebih awal" in str(exc):
            raise SaringanSalah("Tanggal akhir lebih awal dari tanggal awal.") from exc
        raise SaringanSalah("Tanggal tidak terbaca. Pakai bentuk tahun-bulan-tanggal, misalnya 2026-12-01.") from exc
    if p.days > MAKS_PERIODE_HARI:
        raise SaringanSalah("Periode paling panjang sepuluh tahun.")
    return p


def pembanding(p: Period, cara: str) -> Optional[Period]:
    """`sebelumnya` = satuan sebelumnya (bulan ini → tanggal yang sama bulan lalu; tanggal bebas → sepanjang itu tepat
    sebelumnya); `bulan_lalu` = mundur satu bulan sepanjang jumlah hari yang sama, tidak pernah masuk ke periode ini;
    `tahun_lalu` = tanggal yang sama tahun lalu."""
    if cara not in BANDING:
        raise SaringanSalah("Pilihan pembanding tidak dikenal.")
    if cara == "tidak":
        return None
    if cara == "bulan_lalu":
        if p.days > 31:
            raise SaringanSalah("Pembanding bulan lalu hanya untuk periode paling panjang satu bulan.")
        a = _add_months(p.date_from, -1)
        return Period("custom", a, min(a + timedelta(days=p.days - 1), p.date_from - timedelta(days=1)))
    return compare_period(p, {"sebelumnya": "previous_period", "tahun_lalu": "same_period_last_year"}[cara])


def _tgl(p: Optional[Period]) -> Optional[Dict[str, Any]]:
    if not p:
        return None
    satu = p.date_from == p.date_to
    return {"dari": p.date_from.isoformat(), "sampai": p.date_to.isoformat(), "hari": p.days,
            "teks": fmt_id(p.date_from) if satu else f"{fmt_id(p.date_from)} – {fmt_id(p.date_to)}"}


# ── Saringan ke kueri fakta ──────────────────────────────────────────────────────────────────────────────────────────
def _isian(belah: str, ukuran: str) -> str:
    f = BELAH[belah][0]
    return ISIAN_TERKIRIM.get(f, f) if ukuran == TERKIRIM else f


def _isi(values: List[str]) -> Dict[str, Any]:
    vals: List[Any] = []
    for v in values:
        vals += ["", None] if v == KOSONG else [v]
    return {"$in": vals}


def _cocok(s: Saringan, p: Optional[Period], ukuran: str, *, semua_status: bool = False) -> Dict[str, Any]:
    syarat: List[Dict[str, Any]] = [{_isian(b, ukuran): _isi(v)} for b, v in s.dims.items() if v]
    if s.pemilik is not None:
        syarat.append({"sales_id": {"$in": s.pemilik}})
    if s.lini:
        syarat.append(s.lini)
    q: Dict[str, Any] = {"entity_id": {"$in": s.entity_ids}}
    if p:
        q["date_wib"] = {"$gte": p.date_from.isoformat(), "$lte": p.date_to.isoformat()}
    if ukuran == PESANAN and not semua_status:
        q.update(defs.saring_fakta_pesanan())
    elif ukuran == TERKIRIM:
        q.update(defs.saring_fakta_terkirim())
    return {**q, **({"$and": syarat} if syarat else {})}


async def _satu(koleksi: str, pipa: List[Dict[str, Any]]) -> Dict[str, Any]:
    r = await db[koleksi].aggregate(pipa, allowDiskUse=True).to_list(1)
    return r[0] if r else {}


async def _semua(koleksi: str, pipa: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return await db[koleksi].aggregate(pipa, allowDiskUse=True).to_list(None)


def _r(v: Any) -> float:
    return round(float(v or 0), 2)


def _pct(kini: float, dulu: Optional[float]) -> Optional[float]:
    """Perubahan dalam persen; `None` bila tidak ada dasar pembanding."""
    if not dulu:
        return None
    return round((kini - dulu) / abs(dulu) * 100, 1)


# ── Kartu ────────────────────────────────────────────────────────────────────────────────────────────────────────────
async def _angka_pesanan(s: Saringan, p: Optional[Period]) -> Dict[str, Any]:
    if not p:
        return {}
    r = await _satu(FAKTA[PESANAN], [
        {"$match": _cocok(s, p, PESANAN)},
        {"$group": {"_id": "$so_id", "v": {"$sum": NILAI[PESANAN]}, "c": {"$first": "$customer_id"}}},
        {"$group": {"_id": "$c", "v": {"$sum": "$v"}, "n": {"$sum": 1}}},
        {"$group": {"_id": None, "v": {"$sum": "$v"}, "n": {"$sum": "$n"},
                    "c": {"$sum": {"$cond": [{"$in": ["$_id", ["", None]]}, 0, 1]}}}}])
    n = int(r.get("n") or 0)
    v = _r(r.get("v"))
    return {"pesanan": v, "jumlah_pesanan": n, "pelanggan_aktif": int(r.get("c") or 0),
            "rata_rata": round(v / n, 2) if n else 0.0}


async def _angka_terkirim(s: Saringan, p: Optional[Period]) -> Dict[str, Any]:
    if not p:
        return {}
    rows = await _semua(FAKTA[TERKIRIM], [{"$match": _cocok(s, p, TERKIRIM)}, {"$group": {
        "_id": {"k": "$source_kind", "s": "$is_sample"}, "v": {"$sum": NILAI[TERKIRIM]}}}])
    bagian = {k: 0.0 for k in JENIS_KIRIM}
    sample = 0.0
    for r in rows:
        bagian[r["_id"].get("k") or "kirim"] = bagian.get(r["_id"].get("k") or "kirim", 0.0) + float(r["v"] or 0)
        if r["_id"].get("s"):
            sample += float(r["v"] or 0)
    return {"terkirim": _r(sum(bagian.values())), "bagian": {k: _r(v) for k, v in bagian.items()}, "sample": _r(sample)}


async def _tidak_dihitung(s: Saringan) -> List[Dict[str, Any]]:
    """Pesanan pada periode yang sama yang TIDAK masuk angka Pesanan, menurut sebabnya."""
    q = _cocok(s, s.periode, PESANAN, semua_status=True)
    q["$or"] = [{"is_live": False}, {"is_sample": True}, {"is_replacement": True}]
    rows = await _semua(FAKTA[PESANAN], [{"$match": q}, {"$group": {
        "_id": "$so_id", "v": {"$sum": NILAI[PESANAN]}, "st": {"$first": "$status"}, "sm": {"$first": "$is_sample"},
        "rp": {"$first": "$is_replacement"}}}])
    out: Dict[str, List[float]] = {}
    for r in rows:
        k = _sebab(r)
        a = out.setdefault(k, [0, 0.0])
        a[0] += 1
        a[1] += float(r["v"] or 0)
    return [{"kunci": k, "label": lbl, "jumlah": out[k][0], **({} if s.tersembunyi else {"nilai": _r(out[k][1])})}
            for k, lbl in TIDAK_DIHITUNG.items() if k in out]


def _sebab(r: Dict[str, Any]) -> str:
    if r.get("sm"):
        return "sample"
    if r.get("st") == "cancelled":
        return "batal"
    if r.get("st") == "draft":
        return "draf"
    if r.get("st") in defs.STATUS_TIDAK_DIHITUNG:
        return "ditolak"
    return "pengganti"


_SEBAB_KUERI: Dict[str, Dict[str, Any]] = {
    "sample": {"is_sample": True},
    "batal": {"is_sample": {"$ne": True}, "status": "cancelled"},
    "draf": {"is_sample": {"$ne": True}, "status": "draft"},
    "ditolak": {"is_sample": {"$ne": True}, "status": {"$in": ["rejected", "expired"]}},
    "pengganti": {"is_sample": {"$ne": True}, "is_live": True, "is_replacement": True},
}


async def ringkasan(s: Saringan) -> Dict[str, Any]:
    """Kartu dasbor + pembandingnya + yang tidak dihitung."""
    kini, dulu, kirim, kirim_dulu, luar, laris = await asyncio.gather(
        _angka_pesanan(s, s.periode), _angka_pesanan(s, s.banding), _angka_terkirim(s, s.periode),
        _angka_terkirim(s, s.banding), _tidak_dihitung(s), _terlaris(s))
    a, b = {**kini, **kirim}, {**dulu, **kirim_dulu}
    kartu: Dict[str, Any] = {}
    for k in ("pesanan", "terkirim", "jumlah_pesanan", "rata_rata", "pelanggan_aktif"):
        uang = k in ("pesanan", "terkirim", "rata_rata")
        if uang and s.tersembunyi:
            kartu[k] = {"label": defs.NAMA[k], "keterangan": defs.KETERANGAN[k], "satuan": "rupiah"}
            continue
        v, z = a.get(k, 0), b.get(k, 0)
        kepala = {"label": defs.NAMA[k], "keterangan": defs.KETERANGAN[k]}
        if uang:
            kartu[k] = {**kepala, "satuan": "rupiah", "nilai": v,
                        **({"banding": z, "selisih": _r(v - z), "pct": _pct(v, z)} if s.banding else {})}
        else:   # hitungan berkunci lain supaya tidak ikut tersamar bersama uang
            kartu[k] = {**kepala, "satuan": "jumlah", "angka": v,
                        **({"angka_banding": z, "angka_selisih": v - z, "angka_naik_pct": _pct(v, z)} if s.banding else {})}
    kartu["barang_terlaris"] = laris
    out: Dict[str, Any] = {"periode": _tgl(s.periode), "pembanding": _tgl(s.banding), "kartu": kartu,
                           "tidak_dihitung": luar, "nominal_tampil": not s.tersembunyi}
    if not s.tersembunyi:
        out["isi_terkirim"] = [{"kunci": k, "label": lbl, "nilai": kirim["bagian"][k]}
                               for k, lbl in JENIS_KIRIM.items() if kirim["bagian"][k]]
        out["sample_terkirim"] = kirim["sample"]
    return out


async def _terlaris(s: Saringan) -> Optional[Dict[str, Any]]:
    """Barang dengan Pesanan terbesar (nominal tersembunyi: yang paling sering dipesan)."""
    q = {"$and": [_cocok(s, s.periode, PESANAN), {"product_id": {"$nin": ["", None]}}]}
    if s.tersembunyi:
        pipa = [{"$match": q}, {"$group": {"_id": {"k": "$product_id", "o": "$so_id"}, "q": {"$sum": "$qty_base"},
                                           "u": {"$first": "$base_unit"}}},
                {"$group": {"_id": "$_id.k", "n": {"$sum": 1}, "q": {"$sum": "$q"}, "u": {"$first": "$u"}}},
                {"$sort": {"n": -1, "_id": 1}}, {"$limit": 1}]
    else:
        pipa = [{"$match": q}, {"$group": {"_id": "$product_id", "v": {"$sum": NILAI[PESANAN]}, "q": {"$sum": "$qty_base"},
                                           "u": {"$first": "$base_unit"}}},
                {"$sort": {"v": -1, "_id": 1}}, {"$limit": 1}]
    r = await _satu(FAKTA[PESANAN], pipa)
    if not r:
        return None
    nama = (await _nama("barang", [r["_id"]])).get(r["_id"]) or {}
    return {"kunci": r["_id"], "nama": nama.get("nama") or r["_id"], "kode": nama.get("kode", ""), "qty": _r(r["q"]),
            "satuan_qty": r.get("u") or "", **({"jumlah_pesanan": r["n"]} if s.tersembunyi else {"nilai": _r(r["v"])})}


# ── Grafik ───────────────────────────────────────────────────────────────────────────────────────────────────────────
def pilih_butir(p: Period, minta: str = "") -> str:
    """Butir grafik yang dipakai: pilihan pengguna, atau otomatis; terlalu panjang untuk butir itu → butir berikutnya."""
    if minta and minta not in BUTIR:
        raise SaringanSalah("Pilihan grafik tidak dikenal.")
    b = minta or ("hari" if p.days <= 31 else "minggu" if p.days <= 183 else "bulan")
    while b in MAKS_HARI and p.days > MAKS_HARI[b]:
        b = BUTIR[BUTIR.index(b) + 1]
    return b


def _indeks(p: Period, butir: str, hari: date, p_ini: Period) -> int:
    """Urutan titik grafik untuk `hari` di periode `p` (`p_ini` = periode utama). Pembanding disejajarkan: per bulan
    menurut bulan ke-berapa; per hari/minggu menurut hari ke-berapa, supaya hari ke-3 dibanding hari ke-3."""
    if butir == "bulan" and p.date_from.day == p_ini.date_from.day:
        return (hari.year - p.date_from.year) * 12 + hari.month - p.date_from.month
    maya = p_ini.date_from + (hari - p.date_from)
    if butir == "hari":
        return (maya - p_ini.date_from).days
    if butir == "minggu":
        senin = p_ini.date_from - timedelta(days=p_ini.date_from.weekday())
        return (maya - senin).days // 7
    return (maya.year - p_ini.date_from.year) * 12 + maya.month - p_ini.date_from.month


def _rentang(p: Period, butir: str, i: int) -> Tuple[date, date]:
    """Tanggal awal–akhir titik ke-`i` pada periode utama (dipotong ke batas periode)."""
    a0 = p.date_from
    if butir == "hari":
        a = z = a0 + timedelta(days=i)
        return a, z
    if butir == "minggu":
        a = a0 - timedelta(days=a0.weekday()) + timedelta(days=7 * i)
        z = a + timedelta(days=6)
    else:
        a = _add_months(a0.replace(day=1), i)
        z = _month_end(a.year, a.month)
    return max(a, a0), min(z, p.date_to)


def _label(a: date, z: date, butir: str, panjang: bool = False) -> str:
    if butir == "bulan":
        return f"{_BULAN[a.month - 1]} {a.year}"
    if a == z or butir == "hari":
        return f"{_HARI[a.weekday()]}, {fmt_id(a)}" if panjang else f"{a.day} {_BULAN[a.month - 1]}"
    if panjang:
        return f"{fmt_id(a)} – {fmt_id(z)}"
    return f"{a.day}–{z.day} {_BULAN[z.month - 1]}" if a.month == z.month else \
        f"{a.day} {_BULAN[a.month - 1]}–{z.day} {_BULAN[z.month - 1]}"


async def _harian(s: Saringan, p: Optional[Period], ukuran: str) -> List[Tuple[date, float]]:
    if not p:
        return []
    if ukuran == "jumlah_pesanan":
        rows = await _semua(FAKTA[PESANAN], [
            {"$match": _cocok(s, p, PESANAN)}, {"$group": {"_id": "$so_id", "d": {"$first": "$date_wib"}}},
            {"$group": {"_id": "$d", "v": {"$sum": 1}}}])
    else:
        rows = await _semua(FAKTA[ukuran], [{"$match": _cocok(s, p, ukuran)},
                                            {"$group": {"_id": "$date_wib", "v": {"$sum": NILAI[ukuran]}}}])
    return [(date.fromisoformat(r["_id"]), float(r["v"] or 0)) for r in rows if r["_id"]]


UKURAN = {"pesanan": "rupiah", "terkirim": "rupiah", "jumlah_pesanan": "jumlah"}


async def tren(s: Saringan, ukuran: str = PESANAN, butir: str = "") -> Dict[str, Any]:
    """Titik grafik garis + garis pembanding yang disejajarkan. Hari yang belum terjadi: `nilai` kosong."""
    if ukuran not in UKURAN:
        raise SaringanSalah("Pilihan angka grafik tidak dikenal.")
    if s.tersembunyi and UKURAN[ukuran] == "rupiah":
        ukuran = "jumlah_pesanan"
    p, dipakai = s.periode, pilih_butir(s.periode, butir)
    kini, dulu = await asyncio.gather(_harian(s, p, ukuran), _harian(s, s.banding, ukuran))
    n = _indeks(p, dipakai, p.date_to, p) + 1
    if s.banding:
        n = max(n, _indeks(s.banding, dipakai, s.banding.date_to, p) + 1)
    utama, lalu = [0.0] * n, [0.0] * n
    ada = [False] * n
    for d, v in kini:
        utama[_indeks(p, dipakai, d, p)] += v
    tgl_lalu: List[List[date]] = [[] for _ in range(n)]
    if s.banding:
        for d, v in dulu:
            lalu[_indeks(s.banding, dipakai, d, p)] += v
        for k in range(s.banding.days):
            d = s.banding.date_from + timedelta(days=k)
            i = _indeks(s.banding, dipakai, d, p)
            ada[i] = True
            tgl_lalu[i] = [tgl_lalu[i][0] if tgl_lalu[i] else d, d]
    hari_ini = now_wib().date()
    kv, kb = ("nilai", "banding") if UKURAN[ukuran] == "rupiah" else ("angka", "angka_banding")
    titik = []
    for i in range(n):
        a, z = _rentang(p, dipakai, i)
        di_dalam = a <= z and a <= p.date_to
        t: Dict[str, Any] = {"i": i, kv: _r(utama[i]) if di_dalam and a <= hari_ini else None}
        if di_dalam:
            t.update({"dari": a.isoformat(), "sampai": z.isoformat(), "label": _label(a, z, dipakai),
                      "label_panjang": _label(a, z, dipakai, True)})
        else:
            t.update({"dari": "", "sampai": "", "label": "", "label_panjang": "Tidak ada di periode ini"})
        if s.banding:
            t[kb] = _r(lalu[i]) if ada[i] else None
            t["label_banding"] = _label(tgl_lalu[i][0], tgl_lalu[i][1], dipakai, True) if ada[i] else ""
        titik.append(t)
    return {"ukuran": ukuran, "satuan": UKURAN[ukuran], "label": defs.NAMA[ukuran], "butir": dipakai,
            "butir_diminta": butir or "", "butir_bisa": [b for b in BUTIR if p.days <= MAKS_HARI.get(b, 10 ** 6)],
            "periode": _tgl(p), "pembanding": _tgl(s.banding), "titik": titik,
            "jumlah": {kv: _r(sum(utama)), **({kb: _r(sum(lalu))} if s.banding else {})}}


# ── Rincian yang bisa dibelah ────────────────────────────────────────────────────────────────────────────────────────
async def _nama(belah: str, kunci: List[str]) -> Dict[str, Dict[str, str]]:
    ids = [k for k in kunci if k]
    if belah == "pelanggan":
        return {c["id"]: {"nama": c.get("name") or c["id"], "kode": c.get("code") or "", "ket": c.get("city") or ""}
                async for c in db.customers.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "name": 1, "code": 1, "city": 1})}
    if belah == "barang":
        # Kode dan nama seperti terlihat pembaca: baris, pencarian, dan unduhannya memakai teks yang sama.
        return {p["id"]: {"nama": p.get("name") or p.get("sku") or p["id"], "kode": p.get("sku") or "", "ket": p.get("color") or ""}
                for p in await seperti_terlihat([p async for p in db.products.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "name": 1, "sku": 1, "color": 1})])}
    if belah == "sales":
        return {u["id"]: {"nama": u.get("name") or u["id"]}
                async for u in db.users.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "name": 1})}
    if belah == "pt":
        return {e["id"]: {"nama": e.get("short_name") or e.get("legal_name") or e.get("name") or e["id"]}
                async for e in db.business_entities.find({"id": {"$in": ids}}, {"_id": 0, "id": 1, "short_name": 1,
                                                                                "legal_name": 1, "name": 1})}
    return {k: {"nama": k} for k in ids}


async def _per_kunci(s: Saringan, p: Optional[Period], ukuran: str, belah: str) -> Dict[str, Dict[str, Any]]:
    if not p:
        return {}
    isian = _isian(belah, ukuran)
    out: Dict[str, Dict[str, Any]] = {}
    if ukuran == PESANAN:
        rows = await _semua(FAKTA[PESANAN], [
            {"$match": _cocok(s, p, PESANAN)},
            {"$group": {"_id": {"k": f"${isian}", "o": "$so_id"}, "v": {"$sum": NILAI[PESANAN]}, "q": {"$sum": "$qty_base"},
                        "u": {"$first": "$base_unit"}}},
            {"$group": {"_id": "$_id.k", "v": {"$sum": "$v"}, "n": {"$sum": 1}, "q": {"$sum": "$q"}, "u": {"$first": "$u"}}}])
    else:
        rows = await _semua(FAKTA[ukuran], [{"$match": _cocok(s, p, ukuran)},
                                            {"$group": {"_id": f"${isian}", "v": {"$sum": NILAI[ukuran]}}}])
    for r in rows:   # kosong dan tidak terisi = satu baris
        a = out.setdefault(r["_id"] or "", {"v": 0.0, "n": 0, "q": 0.0, "u": ""})
        a["v"] += float(r["v"] or 0)
        a["n"] += int(r.get("n") or 0)
        a["q"] += float(r.get("q") or 0)
        a["u"] = a["u"] or r.get("u") or ""
    return out


URUT = ("pesanan", "terkirim", "jumlah_pesanan", "nama", "banding", "pct")
URUT_NOMINAL = ("pesanan", "terkirim", "banding", "pct")


async def rincian(s: Saringan, belah: str, q: str = "", urut: str = "-pesanan", *, lewati: int = 0,
                  ambil: Optional[int] = None) -> Dict[str, Any]:
    """Baris belahan (sepotong halaman; `ambil=None` = semua, untuk unduhan) + jumlah SEMUA barisnya. Nama dibaca dari
    master hanya untuk baris yang dipakai: puluhan ribu barang tidak perlu dimuat untuk satu halaman."""
    if belah not in BELAH:
        raise SaringanSalah("Pilihan rincian tidak dikenal.")
    _f, judul, kosong = BELAH[belah]
    kini, dulu, kirim = await asyncio.gather(
        _per_kunci(s, s.periode, PESANAN, belah), _per_kunci(s, None if s.tersembunyi else s.banding, PESANAN, belah),
        _per_kunci(s, None if s.tersembunyi else s.periode, TERKIRIM, belah))
    kunci = list(dict.fromkeys([*kini, *kirim, *dulu]))
    f = urut.lstrip("-+")
    arah = -1 if urut.startswith("-") else 1
    if f not in URUT or (s.tersembunyi and f in URUT_NOMINAL):
        f, arah = ("jumlah_pesanan" if s.tersembunyi else "pesanan"), -1
    butuh_nama = bool(q) or f == "nama" or ambil is None
    nama = await _nama(belah, kunci) if butuh_nama else {}

    def _beri_nama(r: Dict[str, Any], k: str) -> None:
        info = nama.get(k) or {}
        r.update({"nama": (info.get("nama") or k) if k else kosong, "kode": info.get("kode", ""), "ket": info.get("ket", "")})
    total_v = sum(x["v"] for x in kini.values())
    rows: List[Dict[str, Any]] = []
    for k in kunci:
        a, z, t = kini.get(k) or {}, dulu.get(k) or {}, kirim.get(k) or {}
        r: Dict[str, Any] = {"kunci": k or KOSONG, "jumlah_pesanan": int(a.get("n") or 0)}
        _beri_nama(r, k)
        if belah == "barang":
            r.update({"qty": _r(a.get("q")), "satuan_qty": a.get("u") or ""})
        if not s.tersembunyi:
            r.update({"pesanan": _r(a.get("v")), "terkirim": _r(t.get("v")),
                      "porsi_pct": round(float(a.get("v") or 0) / total_v * 100, 1) if total_v else None})
            if s.banding:
                r.update({"banding": _r(z.get("v")), "pct": _pct(_r(a.get("v")), _r(z.get("v")))})
        rows.append(r)
    if q:
        rx = re.compile(re.escape(q.strip()), re.IGNORECASE)
        rows = [r for r in rows if any(rx.search(str(r.get(f) or "")) for f in ("nama", "kode", "ket"))]
    if f == "nama":
        rows.sort(key=lambda r: r["nama"].casefold(), reverse=arah < 0)
    else:
        rows.sort(key=lambda r: r["kunci"])   # nilai sama → urutan tetap di semua halaman
        isi = [r for r in rows if r.get(f) is not None]
        rows = sorted(isi, key=lambda r: r[f], reverse=arah < 0) + [r for r in rows if r.get(f) is None]
    jumlah: Dict[str, Any] = {"baris": len(rows)}
    if not s.tersembunyi:
        jumlah.update({"pesanan": _r(sum(r["pesanan"] for r in rows)), "terkirim": _r(sum(r["terkirim"] for r in rows))})
        if s.banding:
            jumlah["banding"] = _r(sum(r["banding"] for r in rows))
            jumlah["pct"] = _pct(jumlah["pesanan"], jumlah["banding"])
    if ambil is not None:
        rows = rows[max(0, lewati):max(0, lewati) + ambil]
        if not butuh_nama:
            nama = await _nama(belah, [r["kunci"] for r in rows if r["kunci"] != KOSONG])
            for r in rows:
                _beri_nama(r, "" if r["kunci"] == KOSONG else r["kunci"])
    return {"belah": belah, "judul": judul, "rows": rows, "jumlah": jumlah, "urut": f"{'-' if arah < 0 else ''}{f}"}


# ── Dokumen pembentuk angka ──────────────────────────────────────────────────────────────────────────────────────────
def _status_label(kode: Any) -> str:
    from services.pdf_engine import status_label
    return status_label(kode) if kode else ""


async def dokumen(s: Saringan, ukuran: str = PESANAN, *, sebab: str = "", q: str = "", urut: str = "-tanggal",
                  lewati: int = 0, ambil: int = 20) -> Dict[str, Any]:
    """Dokumen yang membentuk angka: pesanan (`pesanan`; `sebab` = yang tidak dihitung menurut sebabnya) atau
    pengiriman, retur, dan koreksi (`terkirim`). Σ `nilai` seluruh halaman = angka kartunya."""
    if ukuran not in FAKTA:
        raise SaringanSalah("Pilihan daftar tidak dikenal.")
    if sebab and sebab not in _SEBAB_KUERI:
        raise SaringanSalah("Pilihan daftar tidak dikenal.")
    if ukuran == PESANAN:
        cocok = _cocok(s, s.periode, PESANAN, semua_status=bool(sebab))
        if sebab:
            cocok = {"$and": [cocok, _SEBAB_KUERI[sebab]]}
        kolom = ("so_number", "customer_name", "sales_name", "sku", "product_name")
        kunci: Any = "$so_id"
        isi = {"nomor": {"$first": "$so_number"}, "so_id": {"$first": "$so_id"}, "status": {"$first": "$status"},
               "bayar": {"$first": "$payment_status"}}
    else:
        cocok = _cocok(s, s.periode, TERKIRIM)
        kolom = ("source_number", "so_number", "customer_name", "sku", "product_name")
        kunci = {"k": "$source_kind", "i": "$source_id"}
        isi = {"nomor": {"$first": "$source_number"}, "so_id": {"$first": "$so_id"}, "so": {"$first": "$so_number"},
               "jenis": {"$first": "$source_kind"}}
    cari = await klausa_cari(FAKTA[ukuran], cocok, q, kolom)
    if cari:   # cocokkan dokumennya dulu, lalu jumlahkan SEMUA barisnya (bukan hanya baris yang cocok)
        isian = "so_id" if ukuran == PESANAN else "source_id"
        ids = await db[FAKTA[ukuran]].distinct(isian, {"$and": [cocok, cari]})
        cocok = {"$and": [cocok, {isian: {"$in": ids}}]}
    grup = {"$group": {"_id": kunci, **isi, "tanggal": {"$first": "$date_wib"}, "pelanggan": {"$first": "$customer_name"},
                       "pelanggan_id": {"$first": "$customer_id"}, "pt": {"$first": "$entity_id"},
                       "v": {"$sum": NILAI[ukuran]}}}
    arah = -1 if urut.startswith("-") else 1
    f = {"tanggal": "tanggal", "nilai": "v", "nomor": "nomor", "pelanggan": "pelanggan"}.get(urut.lstrip("-+"), "tanggal")
    if f == "v" and s.tersembunyi:
        f, arah = "tanggal", -1
    r = await _satu(FAKTA[ukuran], [{"$match": cocok}, grup, {"$facet": {
        "jml": [{"$group": {"_id": None, "n": {"$sum": 1}, "v": {"$sum": "$v"}}}],
        "rows": [{"$sort": {f: arah, "nomor": -1, "_id": 1}}, {"$skip": max(0, lewati)}, {"$limit": max(1, ambil)}]}}])
    jml, rows = (r.get("jml") or [{}])[0], r.get("rows") or []
    pt = await _nama("pt", list({r["pt"] for r in rows})) if len(s.entity_ids) > 1 else {}
    items = []
    for r in rows:
        x = {"id": r["_id"] if ukuran == PESANAN else f"{r['_id']['k']}:{r['_id']['i']}", "so_id": r["so_id"],
             "nomor": r.get("nomor") or r.get("so") or "", "tanggal": r["tanggal"], "pelanggan": r.get("pelanggan") or "",
             "pelanggan_id": r.get("pelanggan_id") or ""}
        if pt:
            x["pt"] = (pt.get(r["pt"]) or {}).get("nama", "")
        if ukuran == PESANAN:
            x.update({"status": r.get("status") or "", "status_label": _status_label(r.get("status")),
                      "bayar": r.get("bayar") or ""})
        else:
            x.update({"jenis": r.get("jenis") or "", "jenis_label": JENIS_KIRIM.get(r.get("jenis") or "", ""),
                      "nomor_pesanan": r.get("so") or ""})
        if not s.tersembunyi:
            x["nilai"] = _r(r["v"])
        items.append(x)
    return {"ukuran": ukuran, "sebab": sebab, "items": items, "total": int(jml.get("n") or 0),
            **({} if s.tersembunyi else {"jumlah_nilai": _r(jml.get("v"))})}


# ── Isi saringan ─────────────────────────────────────────────────────────────────────────────────────────────────────
MAKS_CALON = 2000


async def opsi(s: Saringan, belah: str, q: str = "", maks: int = 50) -> List[Dict[str, str]]:
    """Pilihan saringan `belah` yang benar-benar ada di cakupan pembaca (semua tanggal), cocok dengan `q`."""
    if belah not in BELAH:
        raise SaringanSalah("Pilihan saringan tidak dikenal.")
    isian = BELAH[belah][0]
    bebas = replace(s, dims={})
    cocok = _cocok(bebas, None, PESANAN)
    if belah in ("pelanggan", "barang"):
        if q.strip():   # cari di master dulu, lalu ambil yang benar-benar ada di cakupan pembaca
            ids = await id_barang(q) if belah == "barang" else [d["id"] async for d in db.customers.find(
                build_search(q, ("name", "code")), {"_id": 0, "id": 1}).limit(MAKS_CALON)]
            cocok[isian] = {"$in": ids}
        else:           # belum mengetik: yang dipesan setahun terakhir, terbaru lebih dulu
            cocok["date_wib"] = {"$gte": (now_wib().date() - timedelta(days=365)).isoformat()}
        rows = await _semua(FAKTA[PESANAN], [{"$match": cocok}, {"$group": {"_id": f"${isian}", "d": {"$max": "$date_wib"}}},
                                             {"$sort": {"d": -1, "_id": 1}}, {"$limit": maks}])
        kunci = [r["_id"] or "" for r in rows]
    else:
        kunci = [k or "" for k in await db[FAKTA[PESANAN]].distinct(isian, cocok)]
    nama = await _nama(belah, kunci)
    out = [{"value": k or KOSONG, "label": (nama.get(k) or {}).get("nama", k) if k else BELAH[belah][2],
            "ket": " · ".join(x for x in ((nama.get(k) or {}).get("kode"), (nama.get(k) or {}).get("ket")) if x)}
           for k in dict.fromkeys(kunci)]
    if belah not in ("pelanggan", "barang"):
        if q:
            out = [o for o in out if q.strip().casefold() in o["label"].casefold()]
        out.sort(key=lambda o: (o["value"] == KOSONG, o["label"].casefold()))
        return out[:maks * 10]
    return sorted(out, key=lambda o: (o["value"] == KOSONG, o["label"].casefold()))


async def nama_saringan(s: Saringan) -> List[Dict[str, str]]:
    """Saringan aktif dalam kata-kata (kepala unduhan)."""
    out = []
    for b, vals in s.dims.items():
        if not vals:
            continue
        # Nama hanya untuk yang memang ada di cakupan pembaca: isian saringan datang dari alamat, bukan selalu dari pilihan.
        cakupan = _cocok(replace(s, dims={}), None, PESANAN, semua_status=True)
        ada = await db[FAKTA[PESANAN]].distinct(BELAH[b][0], {"$and": [cakupan, {BELAH[b][0]: {"$in": vals}}]})
        nama = await _nama(b, ada)
        out.append({"label": BELAH[b][1], "nilai": ", ".join(
            BELAH[b][2] if v == KOSONG else (nama.get(v) or {}).get("nama", v) if v in ada else "tidak ditemukan"
            for v in vals)})
    return out


# ── Kesegaran ────────────────────────────────────────────────────────────────────────────────────────────────────────
UMUR_FAKTA_DETIK = 5
#: Data yang tertinggal lebih lama dari ini sesudah dicoba disusulkan (penyusul lain macet atau gagal) → layar memberi tanda.
DISUSUL_DETIK = 30
_giliran: "WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Lock]" = WeakKeyDictionary()


async def segarkan() -> Dict[str, Any]:
    """Susulkan perubahan terakhir ke tabel fakta sebelum menjawab. `siap=False` = tabel sedang dibangun pertama kali
    atau sedang diperbarui bentuknya (tugas terjadwal 5 menit); layar memberi tahu angkanya belum lengkap. `disusul=True` =
    perubahan sesudah `per` belum terhitung karena penyusulnya masih berjalan, macet, atau gagal."""
    from services import analytics_facts, incentive_facts
    # Kartu, grafik, dan rincian diminta layar bersamaan: yang belakangan menunggu penyusulan yang sedang berjalan, supaya
    # semuanya membaca data yang sama.
    async with _giliran.setdefault(asyncio.get_running_loop(), asyncio.Lock()):
        await asyncio.gather(analytics_facts.ensure_fresh(UMUR_FAKTA_DETIK), incentive_facts.ensure_fresh(UMUR_FAKTA_DETIK))
    st = {d["id"]: d async for d in db.ai_fact_state.find(
        {"id": {"$in": [analytics_facts.STATE_ID, incentive_facts.SHIP]}}, {"_id": 0})}
    a, b = st.get(analytics_facts.STATE_ID) or {}, st.get(incentive_facts.SHIP) or {}
    jam = min(str(a.get("last_sync_at") or ""), str(b.get("last_sync_at") or ""))
    siap = bool(a.get("watermark") and b.get("watermark") and a.get("skema") == analytics_facts.SKEMA
                and b.get("skema") == incentive_facts.SKEMA)
    return {"siap": siap, "per": jam, "disusul": siap and _umur_detik(jam) > DISUSUL_DETIK}


def _umur_detik(jam: str) -> float:
    try:
        return (datetime.now(timezone.utc) - datetime.fromisoformat(jam)).total_seconds()
    except ValueError:
        return float("inf")
