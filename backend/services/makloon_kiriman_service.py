"""G6-B (MK-2; laporan 15 N9-06, usulan §2.5-6; keputusan pemilik O9-4) — kiriman hasil makloon SEBAGIAN.

Pengaturan per PT `makloon.posting_kiriman_sebagian`:
  * `ditahan` (bawaan = perilaku hari ini): kiriman sebagian dicatat di langkah tanpa roll, nilai, maupun tagihan; semua
    diposting bersama kiriman terakhir (`makloon_order_service.receive_step`).
  * `per_kiriman`: kiriman langsung menjadi stok bernilai dan tagihan jasa per kiriman (lihat `terima_per_kiriman`);
    kiriman terakhir menyelesaikan sisanya.
Mode dipotret di tiap kiriman (`partial_receipts[].mode`), jadi mengubah pengaturan tidak menggeser kiriman yang sudah ada.
"""
from __future__ import annotations

K_KIRIMAN = "makloon.posting_kiriman_sebagian"
DITAHAN, PER_KIRIMAN = "ditahan", "per_kiriman"


async def mode_kiriman(entity_id: str) -> str:
    """Mode kiriman sebagian PT (tidak bertanggal: dipotret saat kiriman diterima)."""
    from services.nilai_pengaturan import nilai
    v = await nilai(K_KIRIMAN, entity_id or "")
    return v if v in (DITAHAN, PER_KIRIMAN) else DITAHAN
