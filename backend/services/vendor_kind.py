"""G4-C (VB-1, keputusan pemilik F2, M17) — JENIS vendor di satu master `suppliers`.

`vendor_kind`: `produk` (bawaan; dokumen lama tanpa field dibaca produk) | `non_produk` (pemasok biaya: ATK, sewa,
listrik, jasa, kurir — dikelola Keuangan lewat `/expense-vendors`, tanpa PO/stok). Satu vendor satu jenis (M17: vendor
yang memasok barang sekaligus jasa dibuat dua kartu).

Dua pagar di sini, dipakai semua pintu pembelian:
* **tulis** — `assert_pemasok_produk`: dokumen pembelian (PO, PR, RFQ, blanket PO, kontrak, barang & harga pemasok,
  retur beli, sampel R&D, tagihan ber-PO) menolak entitas grup (penjaga E7.2 yang sudah ada) DAN pemasok non-produk;
* **baca** — `Q_PRODUK` untuk pemilih/daftar pembelian dan pengukur kinerja pemasok (scorecard, peringatan).
Tagihan vendor kampanye SENGAJA tidak memakai pagar tulis (F9: vendor kampanye pindah ke non-produk).
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import HTTPException

PRODUK = "produk"
NON_PRODUK = "non_produk"
JENIS = (PRODUK, NON_PRODUK)
LABEL = {PRODUK: "Produk", NON_PRODUK: "Non-produk"}

#: Saringan Mongo "hanya pemasok produk" (field kosong/tidak ada = produk).
Q_PRODUK: Dict[str, Any] = {"vendor_kind": {"$ne": NON_PRODUK}}
Q_NON_PRODUK: Dict[str, Any] = {"vendor_kind": NON_PRODUK}


def jenis(sup: Optional[Dict[str, Any]]) -> str:
    """Jenis pemasok dokumen pemasok; kosong/tak dikenal = produk."""
    v = str((sup or {}).get("vendor_kind") or "").strip()
    return v if v in JENIS else PRODUK


def non_produk(sup: Optional[Dict[str, Any]]) -> bool:
    return jenis(sup) == NON_PRODUK


def pesan_bukan_produk(sup: Dict[str, Any], doc_label: str) -> str:
    return (f"“{(sup or {}).get('name') or 'Pemasok ini'}” terdaftar sebagai pemasok non-produk (pemasok biaya), jadi "
            f"tidak dipakai di {doc_label}. Biaya dari pemasok ini dicatat sebagai tagihan biaya di Keuangan › Hutang. "
            "Bila pemasok ini juga memasok barang, buat kartu pemasok produk tersendiri.")


async def assert_pemasok_produk(sup: Optional[Dict[str, Any]], *, doc_label: str) -> None:
    """Pagar tulis dokumen PEMBELIAN: entitas grup (409, kalimat E7.2) dan pemasok non-produk (409) ditolak."""
    from services import group_partner_service as _grp
    await _grp.assert_supplier_not_group_entity(sup, doc_label=doc_label)
    if non_produk(sup):
        raise HTTPException(status_code=409, detail=pesan_bukan_produk(sup or {}, doc_label))
