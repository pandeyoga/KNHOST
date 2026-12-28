"""Papan Status Persediaan per halaman (G5-D) — hitungan tab, total per satuan, dan pencarian di server.

Dulu layar menerima semua barang (37 MB di data besar) lalu menyaring sendiri. Aturan tiap tab sama dengan yang dulu ada di
layar komputer dan HP; barisnya tetap dari `fulfillment_service.status_board` + `stock_figures`.
"""
from __future__ import annotations

import asyncio
import time
from typing import Any, Awaitable, Callable, Dict, List, Optional, Tuple

from db import db


def _habis(r: Dict[str, Any], cakupan: str) -> bool:
    return ((r.get("stock_figures") or {}).get(cakupan) or {}).get("state") == "habis"


def _ada(r: Dict[str, Any]) -> bool:
    """Barang yang berurusan dengan gudang yang dilihat: ada fisiknya, dipesan, ditunggu pesanan, atau akan datang."""
    return any(abs(float(r.get(k) or 0)) > 0.001 for k in ("total_on_hand", "total_reserved", "total_incoming", "total_pending_demand"))


#: kunci tab layar → aturan barisnya ("" = semua). `ada` = bawaan menu Gudang & Logistik, `kosong` lawannya; `tertahan` = keadaan baris
#: (`stock_figures.keadaan_stok`), sama dengan lencana di Saldo Stok.
TAB = {
    "ada": _ada,
    "kosong": lambda r: not _ada(r),
    "tertahan": lambda r: r.get("state") == "tertahan",
    "empty": lambda r: _habis(r, "local"),
    "empty_global": lambda r: _habis(r, "global"),
    "short": lambda r: r["total_atp"] < 0 or r["total_pending_demand"] > 0,
    "incoming": lambda r: r["total_incoming"] > 0,
    "interco": lambda r: bool(r["has_intercompany_opportunity"]),
}


def _per_satuan(rows: List[Dict[str, Any]], ambil: Any) -> Dict[str, float]:
    """Kg dan yard tidak dijumlahkan menjadi satu angka."""
    out: Dict[str, float] = {}
    for r in rows:
        u = r.get("unit") or "meter"
        out[u] = out.get(u, 0.0) + float(ambil(r) or 0)
    return {u: round(q, 2) for u, q in out.items()}


def ringkas(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Angka kartu dan lencana tab untuk SEMUA barang di cakupan (tidak ikut pencarian)."""
    milik = any(r.get("detail_scope") == "own_entity" for r in rows)
    return {"tab": {"": len(rows), **{k: sum(1 for r in rows if f(r)) for k, f in TAB.items()}},
            "atp": _per_satuan(rows, lambda r: r["total_atp"]), "incoming": _per_satuan(rows, lambda r: r["total_incoming"]),
            "atp_grup": _per_satuan(rows, lambda r: r["global_total"]["atp"]) if milik else None}


#: Hitungan tab per cakupan pembaca: (berlaku sampai, isi). Isinya angka dan id barang saja, bukan baris papannya.
_SIMPAN: Dict[tuple, tuple] = {}
_LAMA = 60.0


async def angka_tab(kunci: tuple, baris: Callable[[], Awaitable[List[Dict[str, Any]]]], segar: bool = False) -> Dict[str, Any]:
    """`{ringkas, id: {tab: [id barang]}}` untuk semua barang. Disimpan sebentar supaya membalik halaman dan berpindah tab tidak
    menghitung ulang semua barang; angka di tiap baris selalu dihitung baru."""
    ada = _SIMPAN.get(kunci)
    if ada and not segar and ada[0] > time.monotonic():
        return ada[1]
    rows = await baris()
    isi = {"ringkas": ringkas(rows), "id": {k: [r["product_id"] for r in rows if f(r)] for k, f in TAB.items()}}
    for k in [k for k, v in _SIMPAN.items() if v[0] <= time.monotonic()]:
        _SIMPAN.pop(k, None)
    _SIMPAN[kunci] = (time.monotonic() + _LAMA, isi)
    return isi


async def saring_pelaku(actor: Dict[str, Any]) -> Dict[str, Any]:
    """Saringan barang untuk pelaku berkategori kerja sales: sama dengan katalognya, supaya setiap barang di papan bisa dibuka.
    Kategori lain → `{}` (semua barang, seperti semula)."""
    from services import catalog_access, product_exclusivity
    if not product_exclusivity.is_restricted_role(actor):
        return {}
    await product_exclusivity.refresh_hidden_stages()
    return catalog_access.visible_query(actor)


async def barang_halaman(cari: str, hanya: Optional[List[str]], page: int, page_size: int, actor: Dict[str, Any]) -> Tuple[List[str], int]:
    """Id barang satu halaman (urut nama; nama kembar menurut id) dan jumlah semuanya. `hanya` = isi tab yang dipilih.
    Pencariannya sama dengan katalog: kode dan nama seperti yang terlihat oleh `actor`."""
    from services.katalog_service import lewat_cari
    saring: Dict[str, Any] = {"id": {"$in": hanya}} if hanya is not None else {}
    batas = await saring_pelaku(actor)
    if batas:
        saring = {"$and": [saring, batas]} if saring else batas
    if cari.strip():
        saring = await lewat_cari(saring, cari.strip(), actor)
    total, rows = await asyncio.gather(
        db.products.count_documents(saring),
        db.products.find(saring, {"_id": 0, "id": 1}).sort([("name", 1), ("id", 1)]).skip(
            (page - 1) * page_size).limit(page_size).to_list(page_size))
    return [r["id"] for r in rows], total
