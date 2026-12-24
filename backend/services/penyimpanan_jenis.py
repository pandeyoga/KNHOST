"""G9-A — jenis berkas yang disimpan aplikasi: awalan path → nama sehari-hari → boleh pindah ke Cloudflare atau tetap di server.

SATU daftar untuk seluruh aplikasi. Setiap pemanggil `storage_service.put_object` wajib memakai awalan yang ada di sini
(dijaga `tests_mem/test_GB_G9-A_penjaga.py`). Awalan yang tidak terdaftar selalu tetap di server; begitu juga folder yang
memang bukan foto: `exports/` (Pusat Export), `antrean/` (catatan kejadian), `rfid_archive/` (arsip bukti gate).

`boleh=False` = data pribadi atau bukti uang. Cloudflare tidak punya lokasi Indonesia, jadi memindahkannya menunggu jawaban
pemilik (`docs/gelombang-besar/KEPUTUSAN.md`, "Foto di Cloudflare"); server menolak memilihnya sampai baris ini diubah.
"""
from __future__ import annotations

from typing import Dict, NamedTuple, Optional, Tuple


class Jenis(NamedTuple):
    id: str
    nama: str
    awalan: Tuple[str, ...]
    boleh: bool


JENIS: Tuple[Jenis, ...] = (
    Jenis("foto_barang", "Foto barang", ("kn7/product_media/",), True),
    Jenis("desain", "Galeri dan permintaan desain", ("kn7/design_gallery/", "kn7/design_gallery_ai/", "kn7/design_requests/"), True),
    Jenis("sample", "Sample R&D", ("kn7/rnd_samples/",), True),
    Jenis("pesanan_khusus", "Pesanan khusus", ("kn7/special_orders/",), True),
    Jenis("marketing", "Konten marketing", ("kn7/marketing/",), True),
    Jenis("makloon", "Progres makloon", ("kn7/makloon-progres/",), True),
    Jenis("surat_jalan_pemasok", "Scan surat jalan pemasok", ("kn7/grn/", "kn7/ocr_samples/"), True),
    Jenis("pengiriman", "Foto pengiriman", ("kn7/logistics/",), True),
    Jenis("retur", "Foto retur", ("sales_returns/", "purchase_returns/", "interco_returns/"), True),
    # ── tetap di server: data pribadi dan bukti uang ──
    Jenis("verifikasi_toko", "Foto pemeriksaan toko pelanggan", ("kn7/customer-verification/",), False),
    Jenis("kunjungan", "Foto kunjungan sales", ("kn7/visit/",), False),
    Jenis("bukti_uang", "Bukti kas, bank, pajak, kasbon, tagihan, dan uang muka", (
        "bank_statement_lines/", "cash_advance_settlements/", "petty_expenses/", "reimbursement_claims/",
        "supplier_prepayments/", "tax_remittances/", "vendor_bills/"), False),
    Jenis("laporan_bayar", "Laporan pembayaran pelanggan", ("kn7/payment_reports/",), False),
    Jenis("persetujuan", "Lampiran persetujuan dan perubahan dokumen", (
        "kn7/price_approvals/", "kn7/so_approvals/", "doc_amendments/"), False),
    Jenis("pendaftaran_awal", "Foto pendaftaran stok awal", ("initial_registration/",), False),
)
PETA: Dict[str, Jenis] = {j.id: j for j in JENIS}
#: Jenis yang boleh dipilih untuk pindah = bawaan pilihan di layar.
BOLEH: Tuple[str, ...] = tuple(j.id for j in JENIS if j.boleh)


def jenis_dari(kunci: str) -> Optional[Jenis]:
    """Jenis sebuah path berkas; None bila awalannya tidak terdaftar (berkas itu tetap di server)."""
    return next((j for j in JENIS if kunci.startswith(j.awalan)), None)
