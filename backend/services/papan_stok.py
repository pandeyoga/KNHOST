"""Papan Status Persediaan per halaman (G5-D) — hitungan tab, total per satuan, dan pencarian di server.

Dulu layar menerima semua barang (37 MB di data besar) lalu menyaring sendiri. Aturan tiap tab sama dengan yang dulu ada di
layar komputer dan HP; barisnya tetap dari `fulfillment_service.status_board` + `stock_figures`.
"""
from __future__ import annotations

from typing import Any, Dict, List

from pagination import envelope


def _habis(r: Dict[str, Any], cakupan: str) -> bool:
    return ((r.get("stock_figures") or {}).get(cakupan) or {}).get("state") == "habis"


#: kunci tab layar → aturan barisnya ("" = semua).
TAB = {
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


def halaman(rows: List[Dict[str, Any]], tab: str, cari: str, page: int, page_size: int) -> Dict[str, Any]:
    """Amplop satu halaman + `ringkas`."""
    kata = (cari or "").strip().lower()
    uji = TAB.get(tab)
    pilih = [r for r in rows if (not kata or kata in f"{r['product_name']} {r['sku']}".lower()) and (uji is None or uji(r))]
    return {**envelope(pilih[(page - 1) * page_size:page * page_size], len(pilih), page, page_size), "ringkas": ringkas(rows)}
