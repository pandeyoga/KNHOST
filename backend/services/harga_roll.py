"""GUDANG-1 — harga pokok roll dan panjangnya berubah bersama, atau tidak sama sekali.

Harga pokok roll bisa diisi Keuangan kapan saja (`services/harga_pokok_roll.py`), juga saat rollnya sedang dipotong, dikoreksi,
atau dikirim. Yang mengubah panjang roll, melahirkan potongannya, atau menjurnal nilainya membaca harga lebih dulu; harga yang
diisi tepat di sela itu membuat potongannya lahir tanpa harga, atau jurnalnya memakai harga lama, padahal bukunya sudah bertambah.

Aturannya satu: tulisan itu mensyaratkan harga yang dibaca masih sama (`syarat`), dan bila hanya harganya yang berubah, diulang
dengan harga terbaru (`dengan_harga_terbaru`). Banyak roll dalam satu tulisan: `masih_seperti`. Pemeriksa: `scripts/guardrails/verify_harga_roll.py` (INV-HPP-ROLL-02).
"""
from __future__ import annotations

from typing import Any, Awaitable, Callable, Dict, Iterable, List, Optional, Tuple

from db import db

#: Kolom yang menentukan nilai roll, beserta jejak pengisiannya. Potongan mewarisi semuanya.
KOLOM = ("unit_cost", "base_unit_cost", "cost_missing", "hpp_isi")
COBA = 5


def foto(roll: Dict[str, Any]) -> Dict[str, Any]:
    """Harga roll ini saat dibaca (kolom yang tidak ada tetap disebut kosong)."""
    return {k: roll.get(k) for k in KOLOM}


def syarat(roll: Dict[str, Any]) -> Dict[str, Any]:
    """Saringan tulisan: harganya masih seperti `roll` yang dibaca."""
    return {"unit_cost": roll.get("unit_cost"), "base_unit_cost": roll.get("base_unit_cost")}


def masih_seperti(rolls: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    """Saringan satu tulisan untuk banyak roll: panjang dan harga tiap roll masih seperti yang dibaca (PP-03). Roll dikelompokkan menurut
    ketiganya, jadi seribu roll cukup beberapa tulisan. Yang tertulis kurang dari yang diminta = ada yang berubah sejak dibaca."""
    per: Dict[tuple, List[Dict[str, Any]]] = {}
    for r in rolls:
        per.setdefault((r.get("length_remaining"), *syarat(r).values()), []).append(r)
    return {"$or": [{"id": {"$in": [r["id"] for r in sama]}, "length_remaining": sama[0].get("length_remaining"), **syarat(sama[0])} for sama in per.values()]}


def satuan(roll: Dict[str, Any]) -> float:
    """Nilai buku per satuan, rumus yang sama dengan `roll_service.roll_value_cents`."""
    return float(roll.get("unit_cost") or roll.get("base_unit_cost") or 0)


async def terbaru(roll: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """`roll` dengan harga terbarunya bila harganya sudah berubah sejak dibaca; None bila harganya masih sama (jadi yang berubah
    hal lain) atau rollnya sudah tidak ada."""
    kini = await db.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0, "id": 1, **{k: 1 for k in KOLOM}})
    return {**roll, **foto(kini)} if kini and syarat(kini) != syarat(roll) else None


async def dengan_harga_terbaru(roll: Dict[str, Any], tulis: Callable[[Dict[str, Any]], Awaitable[Any]]) -> Tuple[Any, Dict[str, Any]]:
    """`await tulis(roll)` (memakai `syarat(roll)` di saringannya); gagal karena harganya baru diisi → diulang dengan harga
    terbaru. → (hasil tulisan, roll yang dipakai). Gagal karena hal lain → hasil kosongnya diteruskan ke pemanggil."""
    for _ in range(COBA):
        hasil = await tulis(roll)
        baru = None if hasil else await terbaru(roll)
        if baru is None:
            return hasil, roll
        roll = baru
    return None, roll
