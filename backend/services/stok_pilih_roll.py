"""PP-17 — kain yang ada di gudang tetapi TIDAK ikut "Tersedia", karena mutunya di bawah grade kode barangnya.

Satu arti untuk "Tersedia" di semua layar: jumlah yang bisa dipesan tanpa memilih roll. Kode A berisi 90 yard A dan 70 yard B → Tersedia 90, lalu disebut
terpisah "70 yard grade B, dipesan dengan memilih rollnya". Barangnya tetap dihitung di stok fisik. Dipotong di satu tempat, `stock_figures.segments`,
jadi pembaca angka stok tidak menguranginya sendiri-sendiri.

Aturannya sama dengan pembagian roll ke pesanan (`bs_penjualan.saring_alokasi`, `di_bawah_kode`).
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Tuple

import domain_registry as dr
from core_utils import DEFAULT_ENTITY_ID
from db import db

EPS = 0.001
_KOLOM = {"_id": 0, "id": 1, "product_id": 1, "owner_entity_id": 1, "warehouse_id": 1, "unit": 1, "length_remaining": 1, "length_reserved": 1,
          "active_movement": 1, "grade": 1}
_SATUAN = {"_id": 0, "id": 1, "grade": 1, "base_unit": 1, "sku": 1, "uom_conversion": 1, "kg_per_meter": 1, "gsm": 1, "width_cm": 1}


def terpisah(kode: Any, mutu: Any) -> bool:
    """Roll bermutu `mutu` di barang berkode grade `kode` tidak dibagikan sendiri ke pesanan: mutunya di bawah kodenya, atau BS di barang yang bukan BS."""
    from services.bs_nilai import GRADE_BS
    k, m = str(kode or "").strip().upper(), str(mutu or "").strip().upper()
    if m == GRADE_BS:
        return k != GRADE_BS
    a, b = dr.grade_rank(k), dr.grade_rank(m)
    return a is not None and b is not None and b > a


async def panjang_bebas(roll: Dict[str, Any], produk: Dict[str, Dict[str, Any]], dihitung: set) -> float:
    """Panjang roll tersedia ini yang terhitung di saldo gudangnya, dalam satuan dasar; 0 = tidak dihitung."""
    from services.roll_service import to_base_qty
    if roll.get("warehouse_id") not in dihitung or (roll.get("active_movement") or {}).get("id"):
        return 0.0
    n = float(roll.get("length_remaining") or 0) - float(roll.get("length_reserved") or 0)
    if n <= EPS:
        return 0.0
    p = produk.get(roll["product_id"]) or {}
    dasar = (p.get("base_unit") or "meter").lower()
    if (roll.get("unit") or dasar).lower() != dasar:
        try:
            n = await to_base_qty(p, n, roll.get("unit"))
        except Exception:  # noqa: BLE001 — hanya angka; satuan tak terkonversi juga dilewati saldo
            return 0.0
    return round(float(n), 4)


async def per_segmen(product_ids: Optional[Iterable[str]], hak: Any = None) -> Dict[Tuple[str, str, str], Dict[str, Tuple[float, int]]]:
    """{(barang, gudang, PT): {grade: (panjang, banyak roll)}} kain yang disebut terpisah. Yang sudah dijanjikan ke pesanan (`hak`) tidak ikut."""
    from services.stock_figures import counted_warehouse_ids
    ids = [p for p in product_ids or [] if p]
    rendah = [g["value"] for g in dr.GRADES if int(g["rank"]) > 1]
    rolls = await db.inventory_rolls.find({"status": "available", "grade": {"$in": rendah}, **({"product_id": {"$in": ids}} if ids else {})}, _KOLOM).to_list(None)
    if not rolls:
        return {}
    produk = {p["id"]: p async for p in db.products.find({"id": {"$in": sorted({r["product_id"] for r in rolls})}}, _SATUAN)}
    rolls = [r for r in rolls if terpisah((produk.get(r["product_id"]) or {}).get("grade"), r["grade"])]
    dihitung = await counted_warehouse_ids() if rolls else set()
    out: Dict[Tuple[str, str, str], Dict[str, Tuple[float, int]]] = {}
    for r in rolls:
        n = await panjang_bebas(r, produk, dihitung) - (hak.lain(r["id"]) if hak else 0.0)
        if n > EPS:
            g = out.setdefault((r["product_id"], r["warehouse_id"], r.get("owner_entity_id") or DEFAULT_ENTITY_ID), {})
            q, k = g.get(r["grade"], (0.0, 0))
            g[r["grade"]] = (round(q + n, 4), k + 1)
    return out


async def pisahkan(segs: List[Dict[str, Any]], product_ids: Optional[Iterable[str]], hak: Any = None) -> None:
    """Pindahkan dari `available_qty` ke `pilih_roll` ({grade: [panjang, roll]}) dan `pilih_roll_qty` di tiap segmen. Tidak pernah membuat Tersedia minus."""
    data = await per_segmen(product_ids, hak)
    for s in segs:
        s["pilih_roll"], s["pilih_roll_qty"] = {}, 0.0
        for grade, (qty, rolls) in (data.get((s["product_id"], s["warehouse_id"], s["owner_entity_id"])) or {}).items():
            n = round(min(qty, max(s["available_qty"], 0.0)), 4)
            if n <= EPS:
                continue
            s["available_qty"] = round(s["available_qty"] - n, 4)
            s["available_rolls"] = max(s["available_rolls"] - rolls, 0)
            s["pilih_roll"][grade] = [n, rolls]
            s["pilih_roll_qty"] = round(s["pilih_roll_qty"] + n, 4)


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
