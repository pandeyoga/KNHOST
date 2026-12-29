"""PP-02: satu daftar alamat lama yang sudah ditutup, dan satu tempat yang menjawabnya.

Alamat di sini TIDAK punya rute lagi. Permintaan yang masih datang ke sana (tab yang belum dimuat ulang, aplikasi di HP, antrean kirim
yang tertinggal, skrip lama) dijawab 410 dengan kalimat yang menyebut jalan penggantinya; tidak ada yang dibaca atau ditulis.

* Rute yang masih hidup selalu menang: daftar ini baru dibaca sesudah pencarian rute gagal (404 atau 405 dari perutean).
* Tiap panggilan ditulis di log ("alamat ditutup dipanggil"), supaya sesudah pemasangan terlihat bila masih ada yang memakainya.
* Tidak bisa dibuka lagi diam-diam: `scripts/guardrails/verify_pintu_alamat_yatim.py` menahan rute yang hidup lagi selama alamatnya
  tertulis di sini, dan `verify_pintu_pekerjaan.py` menahan alamat baru yang tidak terdaftar.

Menambah baris: hapus dulu rutenya, lalu tulis di sini jalan penggantinya dengan nama yang terbaca di layar.
"""
from __future__ import annotations

import logging
import re
from typing import Dict, List, Pattern, Tuple

from fastapi import Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as GalatHttp

log = logging.getLogger("alamat_ditutup")

PEMBUKA = "Cara lama ini sudah ditutup."
PENUTUP = "Bila tombolnya masih tampak, muat ulang aplikasinya."

#: jalan penggantinya, dalam kalimat untuk pemakainya → "METODE alamat" yang ditutup.
_PENGGANTI: Dict[str, Tuple[str, ...]] = {
    "Barang pesanan sekarang berangkat dari Pengiriman, bagian Siap dimuat: pilih barangnya, tekan Buat pengiriman, lalu Berangkat. Gudang penyimpanan cukup menekan Bawa ke Transit.": (
        "POST /api/outbound/so/{order_id}/dispatch-batch", "POST /api/outbound/so/{order_id}/kabari-logistik", "POST /api/logistics/perjalanan/{perjalanan_id}/surat-jalan",
        "POST /api/logistics/surat-jalan/{order_id}/terbit", "POST /api/logistics/deliveries",
        "POST /api/outbound/tasks/{task_id}/dispatch", "POST /api/logistics/surat-jalan/{order_id}/rancang",),
    "Tugas ambil turun sendiri begitu pesanannya dilepas lewat Periksa & lepas ke gudang di Meja Admin Sales. Yang tertahan syarat bayar turun sesudah syaratnya terpenuhi.": (
        "POST /api/wms/tasks/outbound-from-order/{order_id}",),
    "Tahap tugas sekarang mengikuti pekerjaannya: ambil rollnya di Picking list, lalu Bawa ke Transit atau Siap dimuat. Pindah gudang dan penerimaan punya layarnya sendiri.": (
        "POST /api/wms/tasks/{task_id}/advance",),
    "Pengaturannya sekarang diubah di Pusat Pengaturan, supaya tercatat siapa yang mengubah, kapan, dan alasannya.": (
        "PUT /api/settings", "PUT /api/lots/settings", "PUT /api/uom-conversions/settings", "PUT /api/receiving/uom-settings",
        "PUT /api/supplier-contracts/policy", "PUT /api/hr/settings", "PUT /api/hr/payroll/settings",),
    "Siapa menyetujui apa sekarang diatur di layar Aturan Persetujuan.": (
        "POST /api/approval-rules", "PATCH /api/approval-rules/{rule_id}", "DELETE /api/approval-rules/{rule_id}",),
    "Harga jual sekarang diganti di Harga per PT, untuk satu PT atau semua PT. Harga di pesanan yang sudah ada diubah lewat Ubah pesanan.": (
        "POST /api/config/impact-preview", "POST /api/config/impact-apply",),
    "Sekarang lewat Lepas semua roll, dengan alasan; pesanannya tetap ada sebagai Pending. Kalau memang tidak jadi, tekan Batal.": (
        "POST /api/sales-orders/{order_id}/release-reservation",),
    "Hak akses peran sekarang diubah di layar Peran & Hak Akses.": (
        "PUT /api/permissions",),
    "Harga pokok roll sekarang diisi Keuangan di Buku Besar, tab Harga Pokok Stok.": (
        "PATCH /api/inventory/rolls/{roll_id}/opening-cost", "GET /api/inventory/rolls-without-cost",),
    "Syarat pembayaran sekarang diatur di layar Master per PT.": (
        "POST /api/payment-terms", "PATCH /api/payment-terms/{term_id}", "DELETE /api/payment-terms/{term_id}", "POST /api/payment-terms/{term_id}/override",),
    "Kop dan tata letak dokumen sekarang diatur di layar Template Dokumen.": (
        "POST /api/document-templates", "PATCH /api/document-templates/{template_id}", "DELETE /api/document-templates/{template_id}",),
    "Kategori biaya sekarang diatur di layar Kategori Beban.": (
        "PATCH /api/expense-categories/{code}",),
    "Satuan yang sudah dibuat tidak dihapus lewat cara ini. Yang salah dibetulkan di layar Satuan & Konversi.": (
        "DELETE /api/uoms/{uom_id}",),
    "PT diarsipkan lewat tombol Arsipkan di layar Perusahaan (PT).": (
        "DELETE /api/entities/{entity_id}",),
    "Desain sekarang diajukan, dinilai, dan dibuat versi barunya dari halaman desainnya: Ajukan, Minta revisi, Setujui, atau Buat versi baru.": (
        "POST /api/design-gallery/{gallery_id}/submit", "POST /api/design-gallery/{gallery_id}/approve", "POST /api/design-gallery/{gallery_id}/reject",
        "POST /api/design-gallery/{gallery_id}/version", "POST /api/design-requests/{req_id}/deliver",),
    "Desain yang tidak dipakai lagi diarsipkan lewat tombol Arsipkan di halaman desainnya.": (
        "DELETE /api/design-gallery/{gallery_id}",),
    "Berkas desain diunggah per jenisnya di halaman desain, bagian Berkas.": (
        "POST /api/design-gallery/{gallery_id}/files",),
    "Nilai desain sekarang diberikan sekali saat menyetujui di halaman desainnya.": (
        "POST /api/design-gallery/{gallery_id}/rating", "DELETE /api/design-gallery/{gallery_id}/rating",),
    "Varian warna sekarang diunggah sebagai berkas di halaman desain, bagian Berkas.": (
        "POST /api/design-gallery/{gallery_id}/colorways", "PUT /api/design-gallery/{gallery_id}/colorways/{cw_id}",
        "DELETE /api/design-gallery/{gallery_id}/colorways/{cw_id}",),
    "Barang datang tanpa PO dicatat di Barang Masuk Manual. Barang dari PO dicatat di Kedatangan Barang, dan stok lama di rak lewat Pendaftaran awal.": (
        "POST /api/wms/tasks",),
    "Roll dipindai di layar ambil atau muat tugasnya.": (
        "POST /api/wms/tasks/{task_id}/scan",),
    "Barang sekarang dipindahkan lewat Pindah Gudang.": (
        "POST /api/sales-returns/{return_id}/relocate",),
    "Roll yang disisihkan sekarang dilihat di Stok Barang, bagian Roll.": (
        "GET /api/pegging/rolls",),
    "Barang masuk dan keluar sekarang dilihat di Operasi Gudang, bagian Mutasi.": (
        "GET /api/inventory/movements",),
    "Stok sekarang dilihat di satu layar: Stok Barang, bagian Stok. Tekan barangnya untuk melihat rollnya dan asal angka siap dijanjikan.": (   # STOK-1, W10
        "GET /api/stock/buckets", "GET /api/stock/atp", "GET /api/sales/stock-summary", "GET /api/products/{product_id}/stock-breakdown",),
    "Roll yang ditahan atau sedang dikerjakan sekarang dilihat di Stok Barang, bagian Roll, dengan keadaan Belum bisa dipakai.": (
        "GET /api/stock/holds", "GET /api/stock/wip",),
    "Pesanan yang menunggu barang sekarang dilihat di Keep & Pending. Jumlahnya tertulis di Stok Barang, kolom Siap dijanjikan.": (
        "GET /api/stock/pending-so",),
    "Barang sekarang ditahan dan dilepas per roll, dari kartu rollnya atau SPK Inspeksi.": (   # PP-06, A04
        "POST /api/stock/hold", "POST /api/stock/hold/{hold_id}/release",),
    "Kain yang dikerjakan sekarang lewat dokumen Perbaikan atau perintah kerja produksi.": (
        "POST /api/stock/wip/start", "POST /api/stock/wip/{wip_id}/complete",),
    "Opname sekarang dihitung per roll: pilih bagian gudangnya, lalu pindai rollnya satu per satu.": (   # PP-18, A03
        "POST /api/cycle-count/sessions/{session_id}/items", "PATCH /api/cycle-count/sessions/{session_id}/items/{item_id}",),
    "Celup ulang sekarang lewat dokumen Perbaikan. Bila hasilnya menjadi barang lain, lewat order makloon.": (   # PP-06, A24
        "POST /api/lots/{lot_id}/rework",),
    "Barang antar-PT dijual lewat transaksi di menu Antar-PT, atau diminta sales lewat Permintaan Internal.": (
        "POST /api/transfers/inter-company",),
    "Status kirim dan terima antar-PT mengikuti gudang: tekan Buat tugas gudang, lalu gudang menyetujuinya.": (
        "POST /api/interco/transactions/{interco_id}/ship", "POST /api/interco/transactions/{interco_id}/receive",),
    "Pesanan sekarang dilepas lewat tombol Periksa & lepas ke gudang di Meja Admin Sales.": (
        "POST /api/sales-orders/{order_id}/verify", "POST /api/sales-orders/{order_id}/confirm",),
    "Barang yang kurang sekarang diputuskan lewat tombol Atur pemenuhan di Meja Admin Sales.": (
        "POST /api/sales-admin/orders/{order_id}/fulfillment-decision",),
    "Perubahan pesanan sekarang diajukan lewat tombol Ubah pesanan di rincian pesanannya.": (
        "PATCH /api/sales-orders/{order_id}", "GET /api/sales-orders/{order_id}/override-context", "POST /api/sales-orders/{order_id}/override",
        "POST /api/sales-orders/{order_id}/override-preview", "POST /api/amendments", "POST /api/amendments/preview",),
    "Pesanan khusus tidak diubah atau dihapus lewat cara ini. Barang yang batal dibatalkan di rincian pesanan khususnya.": (
        "PATCH /api/special-orders/{order_id}", "DELETE /api/special-orders/{order_id}",),
    "Mutu barang retur sekarang diperiksa di SPK Inspeksi, menu Kualitas.": (
        "POST /api/sales-returns/{return_id}/inspect/start", "POST /api/sales-returns/{return_id}/inspect/complete",),
    "Plafon dan blokir kredit sekarang diubah lewat pengajuan di bagian Kredit pelanggannya.": (
        "PUT /api/customers/{customer_id}/credit",),
    "Alamat yang tidak dipakai lagi diarsipkan lewat tombol Arsipkan di alamat pelanggannya.": (
        "DELETE /api/customers/{customer_id}/addresses/{address_id}",),
    "Harga baru selalu dicatat sebagai baris baru lewat Atur harga di layar Harga per PT.": (
        "PATCH /api/pricelist/{price_id}",),
    "Harga baru selalu dicatat sebagai baris baru di layar Harga per Pelanggan.": (
        "PATCH /api/customer-prices/{price_id}",),
    "Barang yang disorot sekarang diatur di layar Sorotan Etalase.": (
        "POST /api/pos/featured/{product_id}",),
    "Data barang sekarang diubah dari kartu barangnya di menu Produk & Harga.": (
        "POST /api/products/{product_id}/rename", "POST /api/product-templates/{template_id}/assign", "POST /api/product-templates/detach",
        "POST /api/product-templates/resolve-orphans", "POST /api/enums/products/validate",),
    "Pola label sekarang diatur di formulir pemasoknya.": (
        "PUT /api/suppliers/{supplier_id}/label-pattern",),
    "Tagihan biaya sekarang diajukan, ditolak, dan dibatalkan dari rinciannya di Hutang, bagian Tagihan.": (
        "POST /api/expense-bills/{bill_id}/submit", "POST /api/expense-bills/{bill_id}/reject", "POST /api/expense-bills/{bill_id}/cancel",),
    "Bukti tagihan biaya sekarang diunggah dan dihapus dari rincian tagihannya di Hutang, bagian Tagihan.": (   # PP-12
        "POST /api/expense-bills/{bill_id}/attachments", "DELETE /api/expense-bills/{bill_id}/attachments/{att_id}",),
    "Pembayaran ke pemasok sekarang dicatat dari tagihannya di menu Hutang.": (
        "POST /api/purchase-orders/{po_id}/pay",),
    "Umur hutang dilihat di menu Hutang.": (
        "GET /api/purchase-orders/payables/summary",),
    "Uang masuk dari pelanggan dicatat lewat Terima pembayaran di menu Piutang.": (
        "POST /api/sales-orders/{order_id}/simulate-payment",),
    "Mutasi bank dicocokkan di layar Rekonsiliasi Bank.": (
        "POST /api/cash-transactions/{txn_id}/reconcile",),
    "Jurnal yang gagal terbit diulang di layar Posting Gagal.": (
        "POST /api/gl/sync", "POST /api/ar-receipts/{receipt_id}/repost",),
    "Dokumen pesanan sekarang dicetak dan diunduh dari Pusat Dokumen.": (
        "POST /api/documents/generate", "GET /api/documents/{doc_id}/print", "GET /api/documents/preview/{order_id}",),
    "Isian templat diperiksa sendiri saat disimpan di layar Template Dokumen.": (
        "POST /api/pdf/templates/validate-script",),
    "Kinerja konten dilihat di menu Marketing & Sosmed.": (
        "GET /api/marketing/analytics",),
    "Pertanyaan tentang data diajukan lewat Tanya KN.": (
        "POST /api/ai/query", "POST /api/ai/analyze-change",),
    "Posisi harian dibuat sendiri tiap malam; untuk membuatnya sekarang, jalankan dari layar Pengingat Otomatis.": (
        "POST /api/ai/snapshots/run",),
    "Alamat diperiksa sendiri saat datanya disimpan.": (
        "POST /api/wilayah/validate",),
    "Daftar pengenalan aplikasi sudah tidak dipakai.": (
        "GET /api/onboarding", "POST /api/onboarding/reset", "POST /api/onboarding/{task_id}/complete",),
}
DITUTUP: Dict[str, str] = {alamat: jalan for jalan, daftar in _PENGGANTI.items() for alamat in daftar}


def _pola(alamat: str) -> Pattern[str]:
    return re.compile("".join("[^/]+" if q.startswith("{") else re.escape(q) for q in re.split(r"(\{[^{}]+\})", alamat)) + r"/?")


_POLA: List[Tuple[str, Pattern[str], str]] = [(k.split(" ", 1)[0], _pola(k.split(" ", 1)[1]), k) for k in DITUTUP]


def cari(metode: str, jalur: str) -> str:
    """Kunci `DITUTUP` untuk satu permintaan, atau "" bila alamatnya tidak ada di daftar."""
    return next((k for m, p, k in _POLA if m == metode.upper() and p.fullmatch(jalur)), "")


def pesan(kunci: str) -> str:
    return f"{PEMBUKA} {DITUTUP[kunci]} {PENUTUP}"


async def jawab(request: Request, exc: GalatHttp):
    """Penangan galat HTTP aplikasi: alamat yang ditutup → 410 beserta penggantinya; selain itu persis bawaan FastAPI."""
    if exc.status_code in (404, 405):
        kunci = cari(request.method, request.url.path)
        if kunci:
            log.warning("alamat ditutup dipanggil: %s", kunci)
            return JSONResponse(status_code=410, content={"detail": pesan(kunci)})
    return await http_exception_handler(request, exc)
