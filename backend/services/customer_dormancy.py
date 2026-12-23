"""PLB-T5 — SATU hitungan "toko tanpa belanja" (spec §5.5, §6.5). Pembaca lain (tugas harian, keputusan manajer, laporan
pergerakan, Tanya KN) memanggil modul ini; tidak ada yang menghitung ulang.

Hari tanpa belanja = selisih hari kalender (tanggal buku WIB) antara "hari ini" dan patokan
`max(belanja terakhir lintas PT, tanggal_buku(owner_since atau created_at))` — toko yang baru diserahkan ke pemegang baru
mulai dihitung dari tanggal serah. Toko dihitung "tanpa belanja" bila hari ≥ batas PT-nya dan (`keep_until` kosong atau
hari ini ≥ `keep_until`; "pertahankan" manajer menunda sampai tanggal itu). Belanja = `customer_activity` (satu definisi).

Yang dihitung: toko `active`/`blocked`, bukan walk-in bersama, punya pemegang. Hari ini selalu bisa disuntik
(`hari_ini`, `None` = `tanggal_buku()`) supaya uji tidak bergantung jam.
"""
from __future__ import annotations

from datetime import date
from typing import Any, Dict, List, Optional

from db import db
from services.book_date import tanggal_buku

STATUS_DIHITUNG = ("active", "blocked")   # nonaktif/digabung tidak pernah dihitung
_BATCH = 1000


async def batas_hari(entity_id: str, hari_ini: Optional[str] = None) -> int:
    """Batas hari tanpa belanja PT `entity_id` yang berlaku pada `hari_ini` (kunci bertanggal
    `pelanggan.hari_tanpa_belanja`; bawaan registry bila tak diatur)."""
    from services.config_resolver import nilai_pada
    return int(await nilai_pada("pelanggan.hari_tanpa_belanja", {"entity_id": entity_id}, hari_ini_atau(hari_ini)))


def _tgl(nilai: Any) -> str:
    return tanggal_buku(nilai) if nilai else ""


def tanggal_patokan(customer: Dict[str, Any], last_order_at: str) -> str:
    """Tanggal patokan hitungan: yang terbaru antara belanja terakhir dan `owner_since`/`created_at`; "" bila tak ada."""
    mulai = _tgl(customer.get("owner_since") or customer.get("created_at"))
    return max(str(last_order_at or ""), mulai)


def hari_tanpa_belanja(customer: Dict[str, Any], last_order_at: str, hari_ini: str) -> int:
    """Jumlah hari kalender sejak patokan sampai `hari_ini`; tanpa patokan apa pun → 0."""
    patokan = tanggal_patokan(customer, last_order_at)
    if not patokan:
        return 0
    return max((date.fromisoformat(hari_ini[:10]) - date.fromisoformat(patokan[:10])).days, 0)


def tanpa_belanja(customer: Dict[str, Any], last_order_at: str, hari_ini: str, batas: int) -> bool:
    """Hari ≥ batas dan tidak sedang ditunda `keep_until`."""
    if hari_tanpa_belanja(customer, last_order_at, hari_ini) < int(batas):
        return False
    tunda = _tgl(customer.get("keep_until"))
    return not tunda or hari_ini[:10] >= tunda


_PROYEKSI = {"_id": 0, "id": 1, "name": 1, "code": 1, "entity_id": 1, "assigned_sales_id": 1, "assigned_sales_name": 1,
             "owner_since": 1, "created_at": 1, "keep_until": 1}


def _baris(c: Dict[str, Any], akt: Dict[str, str], hari_ini: str, batas: int) -> Dict[str, Any]:
    terakhir = akt.get("last_order_at") or ""
    return {"customer_id": c["id"], "name": c.get("name") or "", "code": c.get("code") or "",
            "entity_id": c.get("entity_id") or "", "sales_id": c.get("assigned_sales_id") or "",
            "sales_name": c.get("assigned_sales_name") or "", "last_order_at": terakhir,
            "reference_date": tanggal_patokan(c, terakhir), "hari": hari_tanpa_belanja(c, terakhir, hari_ini),
            "batas": batas, "keep_until": _tgl(c.get("keep_until")),
            "tanpa_belanja": tanpa_belanja(c, terakhir, hari_ini, batas)}


async def daftar_toko_pt(entity_id: str, hari_ini: str) -> List[Dict[str, Any]]:
    """Semua toko berpemegang yang dihitung di PT `entity_id`, lengkap dengan hari dan penanda `tanpa_belanja`
    (pemanggil menyaring). Dibaca per kelompok 1.000 lewat kursor."""
    from services.customer_activity import aktivitas_toko
    batas = await batas_hari(entity_id, hari_ini)
    saring = {"entity_id": entity_id, "status": {"$in": list(STATUS_DIHITUNG)}, "shared_walk_in": {"$ne": True},
              "assigned_sales_id": {"$nin": [None, ""]}}
    out: List[Dict[str, Any]] = []
    grup: List[Dict[str, Any]] = []

    async def _proses() -> None:
        akt = await aktivitas_toko([c["id"] for c in grup])
        out.extend(_baris(c, akt.get(c["id"]) or {}, hari_ini, batas) for c in grup)
        grup.clear()

    async for c in db.customers.find(saring, _PROYEKSI).sort("id", 1):
        grup.append(c)
        if len(grup) >= _BATCH:
            await _proses()
    if grup:
        await _proses()
    return out


def hari_ini_atau(hari_ini: Optional[str]) -> str:
    return (hari_ini or "")[:10] or tanggal_buku()
