"""PP-17 — kain yang ada di gudang tetapi TIDAK ikut "Tersedia", karena mutunya di bawah grade kode barangnya.

Satu arti untuk "Tersedia" di semua layar: jumlah yang bisa dipesan tanpa memilih roll. Kode A berisi 90 yard A dan 70 yard B → Tersedia 90, lalu disebut
terpisah "70 yard grade B, dipesan dengan memilih rollnya". Barangnya tetap dihitung di stok fisik. Dipotong di satu tempat, `stock_figures.segments` (`keadaan_roll`),
jadi pembaca angka stok tidak menguranginya sendiri-sendiri.

Aturannya sama dengan pembagian roll ke pesanan (`bs_penjualan.saring_alokasi`, `di_bawah_kode`).

LN-012 (PG-001) — di sini juga satu arti "mutu terendah toko" (`customer_grade_rules.min_grade`): roll di bawahnya tidak masuk ke pesanan toko itu
lewat jalan mana pun (`alokasi_pesanan`: otomatis, dipilih orang, diganti, diisi belakangan). Yang tidak diperiksa: Barang BS (jalannya sendiri) dan
pengganti retur (mutunya = yang dulu dijual). Melonggarkannya = mengubah aturan toko itu, dengan catatan alasannya.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional

import domain_registry as dr
from db import db

EPS = 0.001
#: Isian barang untuk menilai grade kodenya dan mengubah satuan rollnya.
KOLOM_SATUAN = {"_id": 0, "id": 1, "grade": 1, "base_unit": 1, "sku": 1, "uom_conversion": 1, "kg_per_meter": 1, "gsm": 1, "width_cm": 1}


def terpisah(kode: Any, mutu: Any) -> bool:
    """Roll bermutu `mutu` di barang berkode grade `kode` tidak dibagikan sendiri ke pesanan: mutunya di bawah kodenya, atau BS di barang yang bukan BS."""
    from services.bs_nilai import GRADE_BS
    k, m = str(kode or "").strip().upper(), str(mutu or "").strip().upper()
    if m == GRADE_BS:
        return k != GRADE_BS
    a, b = dr.grade_rank(k), dr.grade_rank(m)
    return a is not None and b is not None and b > a


def minimum_aturan(aturan: Optional[Dict[str, Any]]) -> str:
    """L01 LN-012 — mutu terendah dari aturan toko; "" = tidak dibatasi. Aturan lama (`allowed_grades`) dibaca sebagai mutu terburuk yang dulu
    diterima (tidak pernah memperketat diam-diam)."""
    if not aturan:
        return ""
    if aturan.get("min_grade"):
        return aturan["min_grade"]
    lama = [g for g in aturan.get("allowed_grades") or [] if g != "BS"]
    return max(lama, key=lambda g: dr.grade_rank(g) or 99) if lama else ""


async def minimum_banyak(customer_ids: Iterable[str]) -> Dict[str, str]:
    """{toko: mutu terendahnya}; toko tanpa batas tidak disebut."""
    ids = sorted({x for x in customer_ids if x})
    per = {r["customer_id"]: minimum_aturan(r) async for r in db.customer_grade_rules.find(
        {"customer_id": {"$in": ids}}, {"_id": 0, "customer_id": 1, "min_grade": 1, "allowed_grades": 1})} if ids else {}
    return {k: v for k, v in per.items() if v}


async def minimum_toko(customer_id: str) -> str:
    return (await minimum_banyak([customer_id])).get(customer_id, "")


BELUM_DIISI = "grade-nya belum diisi"


def belum_diisi(mutu: Any, kode: Any) -> bool:
    """Roll tanpa grade di barang yang kodenya membawa grade. Barang yang kodenya tidak membawa grade memang tidak memakainya: rollnya boleh kosong."""
    return not str(mutu or "").strip() and bool(str(kode or "").strip())


async def kode_mutu(product_ids: Iterable[str]) -> Dict[str, str]:
    """{barang: grade yang dibawa kodenya}; "" = barang itu tidak memakai grade."""
    return {p["id"]: p.get("grade") or "" async for p in db.products.find({"id": {"$in": sorted({x for x in product_ids if x})}}, {"_id": 0, "id": 1, "grade": 1})}


def alasan_batas(minimum: str, mutu: Any, kode: Any) -> str:
    """Sebab roll bermutu `mutu` tidak boleh ke toko yang mutu terendahnya `minimum`; "" = boleh. `kode` = grade yang dibawa kode barangnya
    (`kode_mutu`). Selain `BELUM_DIISI` kalimatnya menyebut mutunya: hanya untuk yang boleh melihatnya."""
    m = str(mutu or "").strip().upper()
    if not minimum or m == "BS":   # BS dijaga aturan Pesanan BS
        return ""
    if not m:
        return BELUM_DIISI if belum_diisi(mutu, kode) else ""
    if dr.grade_rank(m) is None:
        return f"Grade {m} tidak ada di Master Grade, jadi belum bisa dibandingkan dengan minimum pelanggan ({minimum})"
    if dr.grade_rank(m) > (dr.grade_rank(minimum) or 99):
        return f"Grade {m} di bawah minimum pelanggan ({minimum}); grade lebih tinggi boleh"
    return ""


async def tandai_batas(rolls: List[Dict[str, Any]], customer_id: str) -> None:
    """Untuk pemilih roll: roll yang akan ditolak pesanan toko itu diberi `di_bawah_batas`, atau `grade_belum_diisi` (tanpa menyebut mutunya)."""
    minimum = await minimum_toko(customer_id)
    mutu = {r["id"]: r async for r in db.inventory_rolls.find(
        {"id": {"$in": [r["id"] for r in rolls]}}, {"_id": 0, "id": 1, "grade": 1, "product_id": 1})} if minimum and rolls else {}
    kode = await kode_mutu(r["product_id"] for r in mutu.values()) if mutu else {}
    for r in rolls:
        m = mutu.get(r["id"])
        if m and (sebab := alasan_batas(minimum, m.get("grade"), kode.get(m["product_id"]))):
            r["grade_belum_diisi" if sebab == BELUM_DIISI else "di_bawah_batas"] = True


async def saring_belum_diisi() -> Dict[str, Any]:
    """Kueri roll yang grade-nya perlu diisi orang gudang atau QC: masih ada panjangnya, dan kode barangnya membawa grade."""
    return {"grade": {"$in": [None, ""]}, "length_remaining": {"$gt": EPS},
            "product_id": {"$in": await db.products.distinct("id", {"grade": {"$nin": [None, ""]}})}}


async def tandai_belum_diisi(rolls: List[Dict[str, Any]]) -> None:
    kosong = [r for r in rolls if not r.get("grade")]
    kode = await kode_mutu(r.get("product_id") for r in kosong) if kosong else {}
    for r in kosong:
        if belum_diisi("", kode.get(r.get("product_id"))):
            r["grade_belum_diisi"] = True


def jumlahkan(segs: Iterable[Dict[str, Any]]) -> Dict[str, List[float]]:
    out: Dict[str, List[float]] = {}
    for s in segs:
        for g, (n, k) in (s.get("pilih_roll") or {}).items():
            q = out.setdefault(g, [0.0, 0])
            q[0], q[1] = round(q[0] + n, 2), q[1] + k
    return out


def untuk_layar(per_grade: Dict[str, List[float]]) -> Dict[str, Any]:
    """`{qty, rolls, grades: [{grade, qty, rolls}]}`; {} = tidak ada yang disebut terpisah. Kalimatnya satu, di `frontend/src/components/PilihRoll.jsx`;
    `grades` dibuang bagi yang tidak boleh melihat mutu (`field_visibility`), jumlahnya tetap."""
    isi = [{"grade": g, "qty": round(n, 2), "rolls": int(k)} for g, (n, k) in sorted(per_grade.items(), key=lambda x: dr.grade_rank(x[0]) or 99) if n > EPS]
    return {"qty": round(sum(x["qty"] for x in isi), 2), "rolls": sum(x["rolls"] for x in isi), "grades": isi} if isi else {}


def bukan_bs(per_grade: Dict[str, List[float]]) -> float:
    """Bagian yang bisa dipesan dengan memilih rollnya; kain BS dijual lewat pesanan BS."""
    from services.bs_nilai import GRADE_BS
    return round(sum(n for g, (n, _k) in (per_grade or {}).items() if g != GRADE_BS), 4)


def gabungkan(daftar: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    """Jumlah beberapa hasil `untuk_layar` (barang gabungan di layar sales)."""
    return untuk_layar(jumlahkan({"pilih_roll": {g["grade"]: (g["qty"], g["rolls"]) for g in (d or {}).get("grades") or []}} for d in daftar))
