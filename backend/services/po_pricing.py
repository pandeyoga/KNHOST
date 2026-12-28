"""PK-28 (IV-03) — harga neto satu baris PO: SATU hitungan untuk nilai penerimaan barang (Dr Persediaan / Cr GR/IR)
dan nilai GR/IR yang dihapus faktur pemasok (`vendor_bills.grir_amount`).

Dipindahkan apa adanya dari penyelesaian penerimaan (`inbound_complete_service`, KN-A09): `line_total ÷ quantity` bila
`line_total` ada, selain itu `price × (1 − discount_percent/100)`; lalu dikali `(1 − order_discount_percent/100)` (diskon
kepala PO dibagi rata ke tiap baris); dibulatkan 4 desimal. Satuannya = satuan baris PO.

PP-07 — PO yang harganya sudah termasuk PPN: PPN-nya dikeluarkan dari harga neto, karena pajaknya dicatat sendiri dari faktur. Dulu barangnya
bernilai termasuk PPN dan fakturnya membukukan selisih harga yang tidak ada. Hanya untuk PO yang lahir sesudah aturan ini (`nilai_tanpa_ppn`):
PO lama yang barangnya mungkin sudah diterima tetap dihitung dengan cara saat ia diterima, supaya penerimaan dan fakturnya tetap sama.
"""
from typing import Any, Dict, Optional

from services.vendor_bill_service import po_line_id


def _line_of(po: Dict[str, Any], product_id: str, line_id: str) -> Optional[Dict[str, Any]]:
    items = po.get("items") or []
    if line_id:
        hit = next((it for i, it in enumerate(items) if po_line_id(it, i) == line_id), None)
        if hit is not None:
            return hit
    if product_id:
        return next((it for it in items if it.get("product_id") == product_id), None)
    return None


def po_line_net_unit_price(po: Dict[str, Any], *, product_id: str = "", line_id: str = "") -> float:
    """Harga neto per satuan baris PO. Baris dicari lewat `line_id` (id baris PO, FN-02), lalu produk pertama yang
    cocok (perilaku penerimaan lama). Baris tidak ada → 0 (pemanggil memakai cadangannya sendiri).

    PP-11 — harganya dari isi yang sudah disetujui (`po_persetujuan.po_berlaku`): perubahan harga yang masih menunggu tidak menilai barang."""
    from services.po_persetujuan import po_berlaku
    po = po_berlaku(po or {})
    it = _line_of(po, product_id, line_id)
    if it is None:
        return 0.0
    q = float(it.get("quantity", it.get("qty", 0)) or 0)
    lt = it.get("line_total")
    if lt is not None and q > 0:
        price = float(lt or 0) / q
    else:
        price = float(it.get("price", 0) or 0) * (1 - float(it.get("discount_percent", 0) or 0) / 100.0)
    hdr = float((po or {}).get("order_discount_percent", 0) or 0)
    if hdr > 0:
        price *= (1 - hdr / 100.0)
    return round(price * bagian_tanpa_ppn(po or {}), 4)


#: Kolom PO yang dibaca hitungan ini, untuk pemanggil yang memuat sebagian isi PO.
KOLOM = {"_id": 0, "items": 1, "order_discount_percent": 1, "net_subtotal": 1, "ppn_amount": 1, "ppn_mode": 1, "nilai_tanpa_ppn": 1,
         "price_includes_ppn": 1, "tax_mode": 1, "status": 1, "isi_berlaku": 1, "amendments": 1}


def bagian_tanpa_ppn(po: Dict[str, Any]) -> float:
    """Bagian harga PO ini yang bukan PPN: 1 bila harganya memang belum termasuk PPN, atau PO lama yang barangnya dinilai apa adanya."""
    return tanpa_ppn(po) if po.get("nilai_tanpa_ppn") else 1.0


def tanpa_ppn(po: Dict[str, Any]) -> float:
    """Sama dengan `bagian_tanpa_ppn`, untuk PO lama juga: dipakai nota yang menyebut PPN-nya sendiri (retur beli)."""
    from services.harga_beli import dasar_ppn
    neto, ppn = float(po.get("net_subtotal") or 0), float(po.get("ppn_amount") or 0)
    return (neto - ppn) / neto if dasar_ppn(po) and neto > ppn > 0 else 1.0


def barang_termasuk_ppn(po: Optional[Dict[str, Any]]) -> bool:
    """PO lama yang harganya sudah termasuk PPN: barangnya dulu dinilai beserta PPN-nya, jadi Barang Belum Ditagihnya juga dihapus beserta
    PPN-nya. SATU tanda untuk tagihan (`vendor_bill_service`) dan retur (`nilai_retur_beli`)."""
    return bool(po) and tanpa_ppn(po) < bagian_tanpa_ppn(po)


#: Sakelar "Izinkan diskon" di Pengaturan Pembelian mengatur diskon BARU. Diskon yang sudah disepakati di PO tetap dihitung: di revisi, saat
#: perubahan yang ditolak kembali ke isi semula, dan di tagihannya. Diteruskan sebagai `settings` ke `compute_order_pricing`.
DISKON_DISEPAKATI = {"purchasing": {"allow_item_discount": True, "allow_order_discount": True}}


async def sakelar_diskon(entity_id: str) -> Dict[str, bool]:
    """{barang, pesanan}: diskon baru boleh dicatat di PO PT ini?"""
    from services.config_service import get_effective_settings
    beli = (await get_effective_settings(entity_id)).get("purchasing") or {}
    return {"barang": beli.get("allow_item_discount") is not False, "pesanan": beli.get("allow_order_discount") is not False}
