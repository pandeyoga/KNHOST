"""G1-H — keadaan pesanan khusus yang DITAMPILKAN. Satu aturan untuk saringan & angka daftar, unduhan, dan cetakan (layar:
`SpecialOrderShared.jsx::odPhaseOf`, dijaga `test_GB_G1H_label_sebagian`).

Pesanan yang baru sebagian barangnya terkirim tetap berstatus "Dalam produksi"/"Siap" di datanya (alurnya belum maju), tetapi
semua orang membacanya sebagai "Dikirim sebagian"."""
from __future__ import annotations

from typing import Any, Dict

SEBAGIAN = "partially_shipped"
BERJALAN = ("in_production", "ready")
_TERKIRIM = "shipping_progress.shipped_qty"   # ditulis `special_order_phase2`, dicabut saat terkirim penuh

#: Rumus basis data yang sama dengan `status_tampil` (angka per keadaan, kolom unduhan).
EKSPRESI = {"$cond": [{"$and": [{"$in": ["$status", list(BERJALAN)]}, {"$gt": [{"$ifNull": [f"${_TERKIRIM}", 0]}, 0]}]}, SEBAGIAN, "$status"]}


def status_tampil(od: Dict[str, Any]) -> str:
    sebagian = od.get("status") in BERJALAN and float((od.get("shipping_progress") or {}).get("shipped_qty") or 0) > 0
    return SEBAGIAN if sebagian else od.get("status") or ""


def label(od: Dict[str, Any]) -> str:
    from services.pdf_engine import status_label
    return status_label(status_tampil(od))


def saring(status: str) -> Dict[str, Any]:
    """Syarat daftar untuk satu keadaan tampil: "Siap" tidak lagi memuat yang sudah sebagian terkirim."""
    if status == SEBAGIAN:
        return {"status": {"$in": list(BERJALAN)}, _TERKIRIM: {"$gt": 0}}
    return {"status": status, **({_TERKIRIM: {"$not": {"$gt": 0}}} if status in BERJALAN else {})}


def keterangan_kiriman(od: Dict[str, Any]) -> str:
    """"96 dari 109,36 yard, sisa 13,36 yard" selama baru sebagian terkirim; selain itu kosong."""
    if status_tampil(od) != SEBAGIAN:
        return ""
    p = od["shipping_progress"]
    satuan = f" {p['unit']}" if p.get("unit") else ""
    return f"{angka(p['shipped_qty'])} dari {angka(p['total_qty'])}{satuan}, sisa {angka(p['remaining_qty'])}{satuan}"


def angka(n: Any) -> str:
    return f"{float(n or 0):,.2f}".rstrip("0").rstrip(".").translate(str.maketrans(",.", ".,"))
