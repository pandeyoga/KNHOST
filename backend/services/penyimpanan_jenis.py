"""G9-A — jenis berkas yang disimpan aplikasi: awalan path → nama sehari-hari.

SATU daftar untuk seluruh aplikasi. Setiap pemanggil `storage_service.put_object` wajib memakai awalan yang ada di sini
(dijaga `tests_mem/test_GB_G9-A_penjaga.py`). Semua jenis di daftar ini bisa disimpan di Cloudflare dan terpilih sejak awal,
termasuk foto toko, kunjungan, dan bukti uang (keputusan pemilik 24 Des 2026); pemilik bisa mengeluarkan satu jenis di
layar. Awalan yang tidak terdaftar selalu tetap di server; begitu juga folder yang memang bukan foto: `exports/` (Pusat
Export), `antrean/` (catatan kejadian), `rfid_archive/` (arsip bukti gate).

`simpan_terus` = bukti uang dan persetujuan. Bila dihapus dari aplikasi, salinannya di `terhapus/` tidak pernah dibuang
otomatis; jenis lain dibuang sesudah masa simpannya.
"""
from __future__ import annotations

from typing import Dict, NamedTuple, Optional, Tuple


class Jenis(NamedTuple):
    id: str
    nama: str
    awalan: Tuple[str, ...]
    simpan_terus: bool = False


JENIS: Tuple[Jenis, ...] = (
    Jenis("foto_barang", "Foto barang", ("kn7/product_media/",)),
    Jenis("desain", "Galeri dan permintaan desain", ("kn7/design_gallery/", "kn7/design_gallery_ai/", "kn7/design_requests/")),
    Jenis("sample", "Sample R&D", ("kn7/rnd_samples/",)),
    Jenis("pesanan_khusus", "Pesanan khusus", ("kn7/special_orders/",)),
    Jenis("marketing", "Konten marketing", ("kn7/marketing/",)),
    Jenis("makloon", "Progres makloon", ("kn7/makloon-progres/",)),
    Jenis("surat_jalan_pemasok", "Scan surat jalan pemasok", ("kn7/grn/", "kn7/ocr_samples/")),
    Jenis("pemeriksaan", "Foto pemeriksaan kain (QC)", ("kn7/inspections/",)),
    Jenis("pengiriman", "Foto pengiriman", ("kn7/logistics/",)),
    Jenis("retur", "Foto retur", ("sales_returns/", "purchase_returns/", "interco_returns/")),
    Jenis("verifikasi_toko", "Foto pemeriksaan toko pelanggan", ("kn7/customer-verification/",)),
    Jenis("kunjungan", "Foto kunjungan sales", ("kn7/visit/",)),
    Jenis("bukti_uang", "Bukti kas, bank, pajak, dan tagihan", (
        "bank_statement_lines/", "biaya_kirim/", "cash_advance_settlements/", "petty_expenses/", "reimbursement_claims/",
        "supplier_prepayments/", "tax_remittances/", "vendor_bills/"), simpan_terus=True),
    Jenis("laporan_bayar", "Laporan pembayaran pelanggan", ("kn7/payment_reports/",), simpan_terus=True),
    Jenis("persetujuan", "Lampiran persetujuan", (
        "kn7/price_approvals/", "kn7/so_approvals/", "doc_amendments/"), simpan_terus=True),
    Jenis("obrolan", "Foto dan berkas obrolan", ("kn7/obrolan/",)),
    Jenis("pendaftaran_awal", "Foto pendaftaran stok awal", ("initial_registration/",)),
)
PETA: Dict[str, Jenis] = {j.id: j for j in JENIS}
#: Bawaan pilihan di layar.
SEMUA: Tuple[str, ...] = tuple(PETA)
SIMPAN_TERUS: Tuple[str, ...] = tuple(j.id for j in JENIS if j.simpan_terus)


def jenis_dari(kunci: str) -> Optional[Jenis]:
    """Jenis sebuah path berkas; None bila awalannya tidak terdaftar (berkas itu tetap di server)."""
    return next((j for j in JENIS if kunci.startswith(j.awalan)), None)
