"""P1 — Performance indexes (idempotent, non-fatal).

Membuat index untuk koleksi terpanas agar query umum menjadi IXSCAN
(bukan COLLSCAN). Dipanggil saat startup via bootstrap.run_bootstrap().

Aman dijalankan berulang: setiap index diberi nama deterministik; bila
sudah ada (atau field belum ada di data) proses tidak menggagalkan startup.
Semua index dibuat non-unique (kecuali yang sudah ada di tempat lain, mis.
products.sku) agar tidak bentrok dengan data seed/legacy.
"""
from __future__ import annotations

import json
import logging
import os
import sys
from typing import Any, Dict, List, Tuple

from pymongo import ASCENDING, DESCENDING

from db import db

logger = logging.getLogger("indexes")

# Tipe: daftar spesifikasi index per koleksi. Setiap index = list (field, arah).
IndexKeys = List[Tuple[str, int]]
A = ASCENDING
D = DESCENDING

#: PP-05 — koleksi yang tumbuh sampai ratusan ribu baris: indeks urutan daftarnya memuat pemecah seri (`pagination.urut_pasti`), supaya satu
#: halaman tetap dibaca lewat indeks. Indeks lama yang menjadi awalannya dibuang sesudah penggantinya jadi: {koleksi: [kunci lamanya]}.
INDEKS_DIGANTI: Dict[str, List[IndexKeys]] = {
    "inventory_rolls": [[("created_at", D)]],
    "inventory_movements": [[("timestamp", D)]],
    "audit_logs": [[("entity_id", A), ("timestamp", D)], [("timestamp", D)]],
    "sales_orders": [[("created_at", D)]],
    "wms_tasks": [[("created_at", D)]],
}

INDEX_SPECS: Dict[str, List[IndexKeys]] = {
    # ── Inventory (paling panas) ──────────────────────────────────────────
    "inventory_rolls": [
        [("product_id", A), ("warehouse_id", A), ("owner_entity_id", A), ("status", A)],
        [("status", A), ("length_remaining", A)],
        [("warehouse_id", A), ("status", A)],
        [("owner_entity_id", A), ("status", A)],
        [("product_id", A), ("status", A)],
        [("reserved_ref", A)],
        [("earmarked_for", A)],
        [("rfid_tag_id", A)],
        [("roll_no", A)],
        [("dye_lot", A)],
        [("lot_id", A)],
        [("created_at", D), ("id", D)],
        [("line_code", A), ("status", A)],   # FASE L — penyaring lini di Daftar Roll
        # FIX-7 — kotak cari roll (`/inventory/rolls?q=`): tiap cabang `$or` wajib ber-index agar planner memakai
        # rencana OR (bukan pindai penuh); nilai berbeda dibaca lewat index (DISTINCT_SCAN). `lot` juga dipakai
        # saringan lot & tampilan Kelompok roll (FIX-5).
        [("lot", A)],
        [("batch", A)],
        [("grade", A)],
        [("consignor_ref", A)],
        [("unit_cost", A)], [("cost_missing", A)],   # G5-D — pita "roll belum punya HPP" (dulu memindai semua roll)
        [("disposition.internal.decision", A)],   # G5-D — retur yang menunggu keputusan pemasok (beranda)
    ],
    # RF-12 — autentikasi device via hash key
    "rfid_devices": [
        [("api_key_hash", A)],
    ],
    # ── Fase C — Lot kelas satu (D-10/D-26) ───────────────────────────────
    "inventory_lots": [
        [("lot_number", A)],
        [("owner_entity_id", A), ("created_at", D)],
        [("product_id", A), ("owner_entity_id", A)],
        [("source_ref.id", A), ("product_id", A)],
        [("legacy_lot_codes", A)],
        [("dye_lot", A)],
        [("supplier_lot", A)],
        [("lot_status", A)],
        [("parent_lot_ids", A)],
        [("child_lot_ids", A)],
    ],
    # ── Fase D/E — Kontrak mitra & supplier (D-05/D-07/D-09) ──────────────
    "supplier_contracts": [
        [("contract_number", A)],
        [("entity_id", A), ("created_at", D)],
        [("contract_type", A), ("partner_id", A), ("status", A)],
        [("partner_id", A), ("process_type", A), ("product_id", A)],
        [("status", A), ("valid_to", A)],
    ],
    # ── MP-T5a — Surat jalan kirim bahan makloon (satu per pengiriman langkah) ─
    "makloon_shipments": [
        [("mko_id", A), ("step_seq", A)],
        [("entity_id", A), ("created_at", D)],
    ],
    # ── MP-T1 — Rute Produk (per artikel per PT; satu rute utama per artikel/varian) ─
    "product_routes": [
        [("entity_id", A), ("template_id", A), ("product_id", A), ("status", A)],
        [("entity_id", A), ("origin", A)],
    ],
    # ── Fase E — Barang Supplier (katalog versi supplier · E-01/E-02/E-03) ─
    "supplier_items": [
        [("entity_id", A), ("created_at", D)],
        [("supplier_id", A), ("product_id", A), ("status", A)],
        [("product_id", A)],
        [("supplier_sku", A)],
        [("barcode", A)],
    ],
    "inventory_movements": [
        # ADAPTASI P2 (Laporan Mutasi & Kartu Stok) memakai dua index berikut untuk {PT, waktu} dan {produk, gudang,
        # waktu}. Arah kunci terakhir tidak berpengaruh (index dibaca dua arah), jadi kembaran ber-arah naik TIDAK
        # dibuat — hanya menambah beban tulis koleksi terpanas. Tanggal buku: `ADP_INDEXES` (dijaga `test_ADP4_…`).
        [("product_id", A), ("warehouse_id", A), ("timestamp", D)],
        [("owner_entity_id", A), ("timestamp", D)],
        [("roll_id", A)],
        [("lot_id", A)],
        [("movement_type", A), ("timestamp", D)],
        [("timestamp", D), ("id", D)],
        # FIX-7 (FIX-5 §8.3) — daftar mutasi petugas berpagar lokasi (`warehouse_id ∈ gedung lokasi kerja`, urut waktu):
        # dulu index (owner_entity_id, timestamp) memindai mutasi SEMUA gedung PT lalu menyaring gedung.
        [("warehouse_id", A), ("timestamp", D)],
        [("source_document", A)],   # G5-D — mutasi per dokumen asal (dulu memindai seluruh mutasi)
    ],
    "inventory_balances": [
        [("product_id", A), ("warehouse_id", A), ("owner_entity_id", A)],
        [("warehouse_id", A)],
        [("owner_entity_id", A)],
    ],
    # ── Sales & Purchase Orders ───────────────────────────────────────────
    "sales_orders": [
        [("entity_id", A), ("status", A), ("created_at", D)],
        [("customer_id", A), ("created_at", D)],
        [("customer_id", A), ("entity_id", A), ("created_at", A)],   # PLG-T6 — aktivitas belanja per (toko, PT)
        [("status", A), ("created_at", D)],
        [("number", A)],
        [("stage", A)],
        [("payment_status", A)],
        [("created_at", D), ("id", D)],
        # FASE L — penyaring lini di daftar & papan. `line_codes` adalah array
        # turunan dari baris; index multikey dipakai chip `?line=` supaya
        # penyaringan tidak COLLSCAN pada daftar terpanas.
        [("line_codes", A)],
        # Tanya KN F0.3 — analitik per entitas/sales/produk menurut tanggal pesanan.
        [("entity_id", A), ("created_at", A)],
        [("sales_id", A), ("created_at", A)],
        [("created_by", A), ("created_at", A)],
        [("sales_team.sales_id", A)],   # G8-B — "pesanan saya" (pembuat / sales / anggota tim): ketiganya berindeks, tidak memindai semua
        [("items.product_id", A)],
        [("updated_at", A)],
        [("allocations.rolls.roll_id", A)],   # G5-D — pesanan pemegang satu roll
        [("cancel_request.status", A), ("entity_id", A)],   # G5-D — antrean permintaan pembatalan di beranda (hampir selalu kosong)
        # G5-D — uang masuk & komisi satu periode (`komisi_kb0.saring_periode`): 25.006 → ±5.000 pesanan dibaca
        [("payments.date", A)], [("payments.created_at", A)], [("payments.recorded_at", A)],
        [("closed_short", A)], [("advance_to_deposit", A)],
        # G5-D — Meja Keuangan: tagihan yang belum lunas, sample menunggu ACC bayar, dan ada tidaknya pesanan ber-PPN di satu PT
        [("entity_id", A), ("payment_status", A), ("status", A)],
        [("sample_payment_status", A), ("entity_id", A)], [("entity_id", A), ("ppn_amount", A)],
    ],
    "shipments": [
        [("entity_id", A), ("created_at", A)],
        # G4-A — kartu pelanggan › Surat Jalan (id pesanan → muatan) dan SJ per pesanan (`shipment_load_service`).
        [("order_id", A), ("created_at", A)],
        [("perjalanan_id", A)],   # G4-A — surat jalan satu perjalanan
        [("updated_at", A)], [("created_at", A)],   # G5-A — dokumen berubah sejak penyusulan fakta terakhir
        # G5-D — surat jalan pemuat satu roll (gerbang & kartu roll) dan daftar per status terbaru dulu
        [("rolls.roll_id", A)],
        [("status", A), ("created_at", D)],
        [("gl_status", A), ("entity_id", A)], [("billing_status", A), ("entity_id", A)],   # G5-D — lencana "jurnal gagal" di setiap layar
    ],
    "credit_notes": [
        [("entity_id", A), ("created_at", A)],
        [("order_id", A), ("created_at", A)],   # G6-B — nota satu pesanan (nilai efektif, sisa kelebihan nota)
        [("updated_at", A)], [("created_at", A)],   # G5-A
        [("gl_status", A)],   # G5-D — lencana "jurnal gagal" di setiap layar
        [("koreksi_susulan", A)],   # G6-B — koreksi harga yang belum menyusul sesudah retur dibatalkan, dibaca lencana yang sama
    ],
    # Tanya KN F1 — tabel fakta penjualan.
    "fact_sales_lines": [
        [("entity_id", A), ("date_wib", A)],
        [("entity_id", A), ("sales_id", A), ("date_wib", A)],
        [("entity_id", A), ("customer_id", A), ("date_wib", A)],
        [("entity_id", A), ("product_id", A), ("date_wib", A)],
        [("so_id", A)],
    ],
    # KM-T1 — fakta insentif (turunan, dibangun ulang `services/incentive_facts.py`) dan target per PT.
    "fact_shipment_sales": [
        [("entity_id", A), ("date_wib", A)],
        [("entity_id", A), ("sales_id", A), ("date_wib", A)],
        [("so_id", A)],
    ],
    "fact_collections": [
        [("entity_id", A), ("date_wib", A)],
        [("entity_id", A), ("sales_id", A), ("date_wib", A)],
        [("so_id", A)],
    ],
    "sales_targets": [
        [("entity_id", A), ("period_type", A), ("period", A)],
    ],
    # KM-T3 — lembar insentif per PT per periode bayar (unik `number`: UNIQUE_DOC_NUMBER_FIELDS; unik baris berlaku
    # `active_keys`: REQUIRED_UNIQUE_INDEXES).
    "incentive_sheets": [
        [("entity_id", A), ("pay_period", A), ("status", A)],
        [("entity_id", A), ("status", A), ("created_at", D)],
    ],
    # KM-T4 — tagihan antar-PT non-dagang (insentif sales lintas PT): daftar per PT penagih / tertagih (unik `number`:
    # UNIQUE_DOC_NUMBER_FIELDS; unik (proses gaji, PT tertagih): REQUIRED_UNIQUE_INDEXES; `id` turunan: uq_id).
    "interco_charges": [
        [("from_entity_id", A), ("status", A), ("created_at", D)],
        [("to_entity_id", A), ("status", A), ("created_at", D)],
    ],
    # PM-T4 — titipan tunai sales (unik `receipt_id`: REQUIRED_UNIQUE_INDEXES) dan setorannya.
    "cash_holdings": [
        [("entity_id", A), ("holder_user_id", A), ("status", A)],
        [("entity_id", A), ("status", A), ("received_at", A)],
    ],
    "cash_deposits": [
        [("entity_id", A), ("status", A), ("created_at", D)],
        [("entity_id", A), ("holder_user_id", A), ("status", A)],
    ],
    "purchase_orders": [
        [("entity_id", A), ("status", A), ("created_at", D)],
        [("supplier_id", A), ("created_at", D)],
        [("status", A), ("created_at", D)],
        [("warehouse_id", A), ("status", A)],
        [("line_codes", A)],   # FASE L
        [("po_number", A)],
        [("payment_status", A)],
        [("created_at", D)],
        [("grir_clearings.gl_status", A)],   # G5-D — lencana "jurnal gagal" di setiap layar
        [("parent_po_id", A)], [("items.blanket_id", A)],   # PP-07 — sisa kontrak berjumlah dibaca tiap PO ditulis
        [("supplier_id", A), ("items.product_id", A), ("created_at", D)],   # PP-07 — harga PO terakhir
        [("kunci_kirim", A)],
    ],
    "goods_receipts": [   # GRN Fase 2
        [("entity_id", A), ("status", A), ("created_at", D)],
        [("lines.target.task_id", A)],
        [("source.po_ids", A)],
        [("partner_id", A), ("created_at", D)],   # G4-A — kartu pemasok › Penerimaan
        [("entity_id", A), ("files.sha256_original", A)],
    ],
    "supplier_dn_profiles": [[("entity_id", A), ("partner_id", A)]],
    "ocr_samples": [[("entity_id", A), ("created_at", A)], [("source_grn_id", A)]],
    "ocr_sample_runs": [[("entity_id", A), ("created_at", A)]],
    "wms_tasks": [
        [("flow_type", A), ("status", A)],
        [("entity_id", A), ("status", A)],
        [("warehouse_id", A), ("status", A)],
        [("po_id", A)],
        [("product_id", A)],
        [("source_type", A), ("status", A)],
        [("created_at", D), ("id", D)],
        # FIX-7 (butir 4) — Meja Cutting & saringan tugas potong (`task_subtype` + status terbuka, terbaru dulu)
        [("task_subtype", A), ("status", A), ("created_at", D)],
        [("order_id", A), ("flow_type", A)],   # G5-D — tugas ambil satu pesanan
        [("gl_posting.status", A)],   # G5-D — lencana "jurnal gagal" di setiap layar
    ],
    # FIX-7 (butir 4) — daftar berhalaman server: urutan & hitung atas status/tanggal
    "logistics_deliveries": [
        [("status", A), ("created_at", D)],
        [("created_at", D)],
        [("status", A), ("updated_at", D)],
        [("perjalanan_id", A)],   # G4-A — kiriman satu perjalanan
        [("truk_gagal", A)],   # G4-A — ongkir truk yang gagal, barangnya lalu diambil sendiri
    ],
    # G4-A — perjalanan yang disusun (saringan status/tanggal) dan kiriman yang dibawanya
    "perjalanan_kirim": [[("status", A), ("tanggal", D)], [("muatan.order_id", A)], [("muatan.id", A)], [("driver_user_id", A), ("status", A)],
                         [("jemput.return_id", A)]],   # G4-B — perjalanan yang menjemput satu retur
    "biaya_kirim": [[("entity_id", A), ("tanggal", D)], [("sumber.id", A)], [("rincian.order_id", A)]],
    "repair_orders": [[("entity_id", A), ("created_at", D)], [("status", A), ("created_at", A)]],
    "rfid_print_jobs": [[("owner_entity_id", A), ("created_at", D)]],
    "rfid_cycle_counts": [[("warehouse_id", A), ("created_at", D)]],
    # ── Finance / GL ──────────────────────────────────────────────────────
    "journal_entries": [
        [("entity_id", A), ("date", D)],
        [("source_type", A), ("source_id", A)],
        [("status", A), ("date", D)],
        [("entity_id", A), ("lines.account_code", A), ("date", A)],   # Tanya KN F0.3
        [("entity_id", A), ("lines.party_id", A), ("date", A)],       # G6-D — baris jurnal per pihak (rekening koran, cek)
        [("number", A)],
        [("date", D)],
        [("ref.order_id", A), ("source_type", A)],   # G5-D — jurnal satu pesanan
    ],
    "subledger_checks": [            # G6-D — cek harian buku pembantu (satu per PT per hari; id `slc:<PT>:<tanggal>`)
        [("entity_id", A), ("tanggal", D)],
    ],
    "journal_party_backfills": [     # G6-D — catatan skrip ID pihak jurnal lama (per jurnal per putaran)
        [("run_id", A), ("dibatalkan_pada", A)],
        [("dibatalkan_pada", A), ("at", D)],
    ],
    "gl_accounts": [
        [("entity_id", A), ("code", A)],
        [("type", A), ("is_active", A)],
        [("parent_code", A)],
    ],
    "gl_postings": [
        [("entity_id", A), ("account_code", A), ("date", D)],
        [("source_type", A), ("source_id", A)],
        [("date", D)],
    ],
    "ap_payment_intents": [          # PK-05 — niat bayar hutang
        [("kind", A), ("target_id", A), ("status", A)],
        [("entity_id", A), ("status", A), ("created_at", D)],
    ],
    "journal_proposals": [           # KF-T6 — usulan jurnal manual menunggu orang kedua (antrean per PT)
        [("entity_id", A), ("status", A), ("proposed_at", D)],
    ],
    "bank_account_changes": [        # PM-T1 — perubahan rekening menunggu orang kedua (antrean per PT)
        [("entity_id", A), ("status", A), ("created_at", D)],
    ],
    "cash_account_cutovers": [       # Kas & Bank 1 (Tugas 3) — usulan pindah saldo kas per PT (antrean per PT)
        [("entity_id", A), ("status", A), ("created_at", D)],
    ],
    "supplier_advance_cutovers": [   # Kas & Bank 4 (Tugas 3) — usulan pindah saldo uang muka pemasok per PT
        [("entity_id", A), ("status", A), ("created_at", D)],
    ],
    # Kas & Bank 1 (Tugas 4) — Pindah Dana: daftar per PT (status, tanggal kirim) dan butir tutup buku "dana dalam
    # perjalanan" (PT, dua tahap, tanggal kirim). Unik `number`: UNIQUE_DOC_NUMBER_FIELDS.
    "fund_transfers": [
        [("entity_id", A), ("status", A), ("tanggal_kirim", D)],
        [("entity_id", A), ("dua_tahap", A), ("tanggal_kirim", A)],
    ],
    # Kas & Bank 2 (C6) — pengajuan kas keluar manual: daftar / antrean per PT (status, terbaru dulu). Unik `number`:
    # UNIQUE_DOC_NUMBER_FIELDS; satu pengajuan per (PT, Idempotency-Key): REQUIRED_UNIQUE_INDEXES `uq_cor_idem_key`.
    "cash_out_requests": [
        [("entity_id", A), ("status", A), ("created_at", D)],
    ],
    # Kas & Bank 3 (C3) — opname kas: daftar / antrean per PT (status, terbaru dulu) dan per rekening (opname terakhir
    # untuk pengingat Meja Keuangan; satu opname menunggu per rekening). Unik `number`: UNIQUE_DOC_NUMBER_FIELDS.
    "cash_counts": [
        [("entity_id", A), ("status", A), ("dihitung_pada", D)],
        [("account_id", A), ("status", A), ("dihitung_pada", D)],
    ],
    "hr_statutory_remittances": [    # PK-22 — setoran BPJS/PPh 21 per masa (tidak unik: boleh >1 setoran per masa)
        [("entity_id", A), ("period", A), ("kind", A)],
    ],
    # G1-B (TAX-S) — setor pajak per PT per masa per jenis (tidak unik: boleh >1 setoran per masa); daftar terbaru dulu.
    # Unik `number`: UNIQUE_DOC_NUMBER_FIELDS; `id` turunan kunci idempotensi: uq_id.
    # G5-C (KK-1) — pengeluaran kas kecil (`EXP-` per PT; id turunan PT + Idempotency-Key)
    "petty_expenses": [[("entity_id", A), ("status", A), ("tanggal", D)]],
    # G5-C (KK-1) — klaim reimbursement karyawan (`RMB-` per PT; id turunan PT + Idempotency-Key)
    "reimbursement_claims": [[("entity_id", A), ("status", A), ("created_at", D)], [("entity_id", A), ("hutang.status", A)]],
    # G5-C (BK-1) — Bukti Kas Keluar/Masuk (`BKK-`/`BKM-` per PT; id per transaksi turunan kas, gabungan dari kunci)
    "cash_vouchers": [[("entity_id", A), ("jenis", A), ("status", A), ("tanggal", D)], [("cash_ids", A), ("status", A)]],
    "tax_remittances": [
        [("entity_id", A), ("masa", A), ("jenis", A), ("status", A)],
        [("entity_id", A), ("tanggal_setor", D), ("created_at", D)],
    ],
    # G5-B (E7 + VB-4) — uang muka pemasok: daftar per PT/pihak & antrean (status, terbaru dulu); pembaca kolam uang muka
    # per (PT, pihak, jenis hutang). Unik `number`: UNIQUE_DOC_NUMBER_FIELDS; `id`: uq_id.
    "supplier_prepayments": [
        [("entity_id", A), ("status", A), ("created_at", D)],
        [("entity_id", A), ("pihak_id", A), ("ledger", A), ("status", A)],
    ],
    # G5-B — pemakaian uang muka (potong tagihan / faktur makloon, kembali, hangus) per kolam; id turunan niat (uq_id).
    "uang_muka_pemakaian": [
        [("entity_id", A), ("pihak_id", A), ("ledger", A), ("status", A)],
        [("dokumen_id", A)],
    ],
    # PP-13 — nota debit retur yang memotong tagihan saat dibayar: dibaca per nota (`nota_debit_service.pakaian`).
    # PP-14 — jumlah uang keluar per aksi, pemasok, dan hari (`uang_keluar._jumlahkan`); satu dokumen per id = `uq_id` wajib di bawah.
    "uang_keluar_hari": [
        [("pihak", A), ("tanggal", A)],
    ],
    "nota_debit_pemakaian": [
        [("sumber.id", A), ("status", A)],
        [("dokumen_id", A)],
    ],
    # G4-E (N5-1) — tugas per PT: daftar "tugas saya" (pelaksana, status, tenggat) & "dibuat saya"; tugas berulang lahir idempoten
    # (`id` turunan templat+periode+penerima: uq_id).
    "todo_tasks": [
        [("entity_id", A), ("assignee_id", A), ("status", A), ("due_sort", A)],
        [("entity_id", A), ("created_by_id", A), ("status", A)],
        [("template_id", A), ("period_key", A)],
        # G8-B — tugas otomatis: cari tugas satu dokumen, dan semua tugas terbuka satu aturan
        [("doc_ref.id", A), ("aturan", A)],
        [("aturan", A), ("status", A)],
        [("tim_izin", A), ("status", A)],
    ],
    # G8-B — obrolan (satu ruang urut waktu), kanal per PT, dan kapan kanal terakhir dibuka seseorang
    "kerja_pesan": [
        [("ruang_tipe", A), ("ruang_id", A), ("at", D)],
    ],
    "kerja_kanal": [
        [("entity_id", A), ("arsip", A)],
    ],
    "kerja_baca": [
        [("user_id", A)],
    ],
    "todo_templates": [
        [("entity_id", A), ("active", A)],
    ],
    # G6-D — rencana mingguan per sales; kunjungan per sales/toko; tindak lanjut terbuka per pemilik.
    "visit_plans": [
        [("sales_id", A), ("date", A), ("status", A)],
        [("entity_id", A), ("date", A)],
        [("lead_id", A)],
    ],
    "hr_visits": [
        [("employee_id", A), ("date", D)],
        [("customer_id", A), ("date", D)],
        [("entity_id", A), ("date", D)],
    ],
    "crm_interactions": [
        [("created_by_id", A), ("follow_up_date", A)],
        [("customer_id", A), ("occurred_at", D)],
        [("lead_id", A)],
    ],
    "crm_leads": [
        [("entity_id", A), ("owner_id", A), ("updated_at", D)],
    ],
    # G8-A — daftar e-katalog per PT & pemilik; kunjungan per katalog; token = pintu halaman umum.
    "ekatalog": [
        [("token", A)],
        [("entity_id", A), ("sales_id", A), ("created_at", D)],
    ],
    "etalase_bagian": [   # gelombang besar G5-B — bagian sorotan etalase per PT, urut tampil
        [("entity_id", A), ("urutan", A)],
    ],
    "ekatalog_kunjungan": [
        [("ekatalog_id", A), ("terakhir", D)],
    ],
    # G6-A (VB-3) — templat tagihan & jurnal berulang per PT (job memindai `status`; daftar per PT × jenis)
    "recurring_templates": [
        [("status", A), ("next_period", A)],
        [("entity_id", A), ("kind", A), ("status", A)],
    ],
    "hr_pay_inputs": [               # PY-T1 — antrean masukan komponen gaji (unik `source_key`: REQUIRED_UNIQUE_INDEXES)
        [("entity_id", A), ("pay_period", A), ("status", A)],
        [("used_run_id", A)],
    ],
    # PY-T2 — riwayat kompensasi & penugasan PT per karyawan (unik baris sah per tanggal: REQUIRED_UNIQUE_INDEXES);
    # penugasan juga dicari per PT (pemilihan karyawan proses gaji).
    "hr_compensation_history": [
        [("employee_id", A), ("status", A), ("effective_from", A)],
    ],
    "hr_employee_assignments": [
        [("employee_id", A), ("status", A), ("effective_from", A)],
        [("entity_id", A), ("status", A)],
    ],
    "credit_gate_rejections": [      # CR-T3 — pesanan yang ditolak gerbang kredit saat dibuat (antrean per PT)
        [("entity_id", A), ("status", A), ("created_at", A)],
    ],
    "credit_profile_requests": [     # CR-T1 — pengajuan perubahan profil kredit (antrean per PT, riwayat per pelanggan)
        [("entity_id", A), ("status", A), ("created_at", A)],
        [("customer_id", A), ("entity_id", A), ("status", A), ("decided_at", D)],
    ],
    "payment_methods": [             # PM-T1 — master cara bayar berlapis (baris efektif per kode × PT)
        [("code", A), ("entity_id", A)],
    ],
    "payment_codes": [               # PM-T2 — kode bayar per pesanan / baris tagihan (unik: REQUIRED_UNIQUE_INDEXES)
        [("entity_id", A), ("status", A), ("created_at", D)],
    ],
    "payment_plans": [               # CR-T2 — jadwal tagihan: baris per `line_id`; jadwal hidup per asal (job denda)
        [("lines.line_id", A)],
        [("origin", A), ("status", A)],
        [("customer_id", A), ("status", A)],
        # G5-D — jadwal satu dokumen apa pun statusnya (indeks uniknya parsial, tidak dipakai kueri `status != void`)
        [("doc_id", A), ("doc_type", A), ("status", A)],
        [("customer_id", A), ("entity_id", A)],
    ],
    "customer_balances": [           # CR-T2 — saldo piutang tersimpan (unik pasangan: REQUIRED_UNIQUE_INDEXES)
        [("entity_id", A), ("overdue_as_of", A)],
        [("customer_id", A), ("entity_id", A)],   # G5-D — indeks uniknya parsial, tidak dipakai kueri biasa
    ],
    "customer_owner_history": [      # PLG-T2 — riwayat pemilik toko (satu baris terbuka: REQUIRED_UNIQUE_INDEXES)
        [("customer_id", A), ("valid_from", A)],
        [("sales_id", A), ("terbuka", A)],
        [("valid_from", A)],         # PLB-T11 — laporan pergerakan: peralihan yang berlaku dalam periode
    ],
    "customer_dormancy_cases": [     # PLB-T5 — kasus toko tanpa belanja (satu terbuka per toko: REQUIRED_UNIQUE_INDEXES)
        [("entity_id", A), ("status", A), ("created_at", A)],
    ],
    "customer_claim_requests": [     # PLB-T8 — permintaan pegang toko lepas (satu diajukan per toko: REQUIRED_UNIQUE_INDEXES)
        [("entity_id", A), ("status", A), ("created_at", A)],
        [("requested_by_id", A), ("status", A)],
    ],
    "collection_followups": [        # CR-T5 — antrean "Janji bayar" per PT (status janji dihitung saat dibaca)
        [("entity_id", A), ("outcome", A), ("promise_date", A)],
    ],
    "budget_history": [              # PK-39 — riwayat pagu per pagu (terbaru dulu) · pagu unik: REQUIRED_UNIQUE_INDEXES
        [("budget_id", A), ("at", D)],
    ],
    "approval_policies": [           # KP-T4 — satu tabel kebijakan persetujuan (jenis, PT, jenjang, urutan)
        [("doc_kind", A), ("entity_id", A), ("level", A), ("sort", A)],
    ],
    "vendor_bills": [
        [("entity_id", A), ("status", A), ("created_at", D)],
        [("supplier_id", A)],
        [("po_id", A)], [("po_ids", A)],   # PP-12 — satu faktur boleh memuat beberapa PO
        [("makloon_order_id", A)],
        [("repair_order_id", A)],
        [("bill_number", A)],
        [("bill_date", D)],
        [("gl_status", A), ("entity_id", A)], [("aset_status", A)], [("dari_mutasi.bayar_status", A)],   # G5-D — lencana "jurnal gagal" di setiap layar
    ],
    "payment_reports": [   # LB-T1 — laporan bayar CBD & DP
        [("order_id", A), ("status", A)],
        [("entity_id", A), ("status", A), ("created_at", D)],
        [("number", A)],
    ],
    "ar_receipts": [
        [("entity_id", A), ("status", A), ("created_at", D)],
        [("customer_id", A)],
        [("number", A)],
        [("receipt_date", D)],
        [("entity_id", A), ("receipt_date", A)],   # G5-D — pencocokan pencairan satu bulan (Capaian Insentif)
        # PM-T3 — daftar "Belum terverifikasi lebih dari N hari" per PT.
        [("entity_id", A), ("bank_verified", A), ("receipt_date", A)],
        [("updated_at", A)], [("created_at", A)], [("voided_at", A)],   # G5-A — penyusulan fakta insentif
        # LB-T4 — kwitansi dari laporan bayar (rujukan balik `payment_report_id`): unik parsial di REQUIRED_UNIQUE_INDEXES.
        [("allocations.order_id", A)],   # G5-D — kwitansi yang membayar satu pesanan
        [("variance.needs_decision", A), ("entity_id", A)],   # G5-D — antrean selisih bayar di beranda dan meja keuangan
        [("gl_status", A), ("entity_id", A)], [("void_gl_status", A)],   # G5-D — lencana "jurnal gagal" di setiap layar
    ],
    "tax_invoices": [
        [("entity_id", A), ("status", A)],
        [("customer_id", A)],
        [("order_id", A)],
        [("number", A)],
        [("faktur_date", D)],
    ],
    "tax_invoices_in": [             # PK-40 — rekap PPN per PT per masa (saringan `faktur_date` di kueri)
        [("entity_id", A), ("faktur_date", A)],
    ],
    # ── Master data ───────────────────────────────────────────────────────
    "customers": [
        [("entity_id", A), ("status", A)],
        [("assigned_sales_id", A)],
        [("segment", A)],
        # PLG-T4 — cari & cek kembar (`customer_write_service.cari_kembar`), daftar per pemegang, tim pendamping.
        # `customer_group_id` (tak pernah dibaca) dan `code` (ganda dengan unik `uq_code`) dibuang.
        [("entity_id", A), ("name_key", A)],
        [("phone", A)],
        [("npwp_digits", A)],
        [("entity_id", A), ("assigned_sales_id", A), ("status", A)],
        [("sales_team.sales_id", A)],
        [("verification.status", A), ("entity_id", A)],   # PLB-T9 — antrean verifikasi toko (`verification.status == "menunggu"`)
    ],
    "suppliers": [
        [("entity_id", A), ("status", A)],
        [("code", A)],
        [("goods_type", A)],
    ],
    "products": [
        [("status", A)],
        [("category", A)],
        [("template_id", A)],
        [("stage", A)],
        [("supplier", A)],
        # FASE L — pagar & penyaring lini dipakai di SETIAP daftar produk
        # (katalog, POS, Master Produk), jadi ini index terpanas fase ini.
        [("line_code", A), ("status", A)],
    ],
    # ── FASE L — master lini produk (berlapis global → badan usaha) ────────
    # `(entity_id, code)` melayani `resolve_list_scope_inherit` + keunikan kunci
    # per lapisan; `(sort, code)` melayani urutan tampilan master & dropdown.
    "product_lines": [
        [("entity_id", A), ("code", A)],
        [("sort", A), ("code", A)],
        [("active", A)],
    ],
    # ── FASE T — master tahapan proses (berlapis global → badan usaha) ────
    # `(entity_id, code)` melayani `resolve_list_scope_inherit` + keunikan kunci per
    # lapisan; `(seq, code)` melayani urutan papan & dropdown langkah SPK;
    # `(process_type)` melayani gate INV-DOMAIN-06 (mencari tahap per jenis proses).
    "process_stages": [
        [("entity_id", A), ("code", A)],
        [("seq", A), ("code", A)],
        [("active", A)],
        [("process_type", A)],
        [("kind", A)],
    ],
    # ── FASE S — master jenis sampling (berlapis global → badan usaha) ────
    # `(entity_id, code)` melayani `resolve_list_scope_inherit` + keunikan kunci per
    # lapisan; `(seq, code)` melayani urutan form & pemilih jenis; `(requires_design)`
    # melayani gate INV-SAMPLE-01 (mencari jenis yang menuntut kode desain).
    "sample_types": [
        [("entity_id", A), ("code", A)],
        [("seq", A), ("code", A)],
        [("active", A)],
        [("requires_design", A)],
    ],
    # ── Returns / Requisitions / Transfers / Cycle Count ──────────────────
    "purchase_returns": [
        [("entity_id", A), ("status", A), ("created_at", D)],
        [("supplier_id", A)],
        [("po_id", A)],
        [("number", A)],
        [("gl_status", A)],   # G5-D — lencana "jurnal gagal" di setiap layar
        # G4-B — saringan "Posisi" (`posisi_retur_saring`)
        [("entity_id", A), ("created_at", D)],
        [("entity_id", A), ("status", A), ("supplier_status", A), ("created_at", D)],
        [("entity_id", A), ("supplier_rejected_rolls.roll_id", A)],
    ],
    "sales_returns": [
        [("entity_id", A), ("status", A), ("created_at", D)],
        [("customer_id", A)],
        [("order_id", A)],
        [("number", A)],
        [("flow", A), ("goods_stage", A), ("entity_id", A)],   # RQC-T3 — saringan meja retur qc2 per tahap barang
        # RQC-FIX 6c — kueri meja retur qc2 (`return_qc2_desk`) yang tidak lagi selektif begitu semua retur qc2:
        [("flow", A), ("ongkir_pelanggan.status", A), ("entity_id", A)],    # Finance: ongkir perlu ditagih
        [("flow", A), ("goods_return_pending", A), ("entity_id", A)],       # Gudang: kembalikan ke pelanggan
        [("flow", A), ("goods_counts.with_holder", A), ("entity_id", A)],   # Gudang: menunggu kiriman ($or)
        [("flow", A), ("goods_counts.at_warehouse", A), ("entity_id", A)],
        # G4-B — saringan "Posisi" (`posisi_retur_saring`)
        [("entity_id", A), ("created_at", D)],
        [("jemput.status", A), ("entity_id", A), ("status", A)],
    ],
    "purchase_requisitions": [
        [("entity_id", A), ("status", A), ("created_at", D)],
        [("approval_status", A)],
        [("po_id", A)],
        [("number", A)],
        [("line_codes", A)],   # FASE L
    ],
    "special_orders": [
        [("entity_id", A), ("status", A), ("created_at", D)],
        [("customer_id", A)],
        [("number", A)],
    ],
    "warehouse_transfers": [
        [("entity_id", A), ("status", A), ("created_at", D)],
        [("source_warehouse_id", A)],
        [("dest_warehouse_id", A)],
        [("code", A)],
    ],
    "cycle_count_sessions": [
        [("entity_id", A), ("status", A)],
        [("warehouse_id", A)],
        [("number", A)],
    ],
    # PP-05 — isi opname besar, satu dokumen per roll (`services/isi_opname.py`)
    "cycle_count_lines": [
        [("potret", A), ("jenis", A), ("urut", A)],
        [("session_id", A), ("jenis", A), ("ber_roll", A)],
    ],
    "makloon_orders": [
        [("entity_id", A), ("status", A)],
        [("po_id", A)],
        [("mko_number", A)],
    ],
    # ── Audit & Notifications ─────────────────────────────────────────────
    "audit_logs": [
        [("entity_id", A), ("timestamp", D), ("id", D)],
        [("entity_type", A), ("entity_id", A), ("timestamp", D)],
        [("resource", A), ("resource_id", A)],
        [("user_id", A)],
        [("timestamp", D), ("id", D)],
    ],
    # G2-B — catatan kejadian dokumen: linimasa satu dokumen, sapuan per PT, dan riwayat satu toko. Tanpa indeks unik
    # tambahan: kembar dicegah `_id` yang diturunkan dari dokumen + versinya (`services/doc_events.py`).
    "doc_events": [
        [("doc_type", A), ("doc_id", A), ("at", D)],
        [("entity_id", A), ("at", D)],
        [("customer_id", A), ("at", D)],
        [("at", D)],
    ],
    "notifications": [
        [("recipient_user", A), ("read", A)],
        [("recipient_role", A), ("read", A)],
        [("entity_id", A), ("created_at", D)],
        [("created_at", D)],
        [("dedupe_key", A)],          # R6.5 — dedupe notifikasi per (type, ref, hari)
        [("type", A), ("ref", A), ("read", A)],
    ],
    # ── R6.5 Scheduler & Outbox WhatsApp ──────────────────────────────────
    "sys_scheduler_runs": [
        [("job_id", A), ("started_at", D)],
        [("started_at", D)],
        [("status", A), ("started_at", D)],
    ],
    "sys_wa_outbox": [
        [("dedupe_key", A)],
        [("status", A), ("created_at", D)],
        [("created_at", D)],
        [("notification_id", A)],
    ],
    # G9-A — antrean berkas ke Cloudflare (`_id` = path, jadi kembar tidak mungkin; indeks untuk pekerja & layar)
    "sys_berkas_awan": [
        [("status", A), ("coba_lagi_pada", A)],
    ],
    # FASE F — R&D: spesifikasi & permintaan sample (labdip/proofing)
    "md_specs": [
        [("entity_id", A), ("created_at", D)],
        [("status", A), ("created_at", D)],
        [("number", A)],
        [("product_id", A)],
    ],
    "md_samples": [
        [("entity_id", A), ("created_at", D)],
        [("status", A), ("created_at", D)],
        [("spec_id", A)],
        [("number", A)],
        # FASE S — `sample_types` adalah ARRAY (satu permintaan boleh menempuh
        # labdip + handfeel). Index multikey ini melayani penyaring jenis di layar
        # Permintaan Sample; index lama `sample_type` dibuang bersama fieldnya
        # supaya tidak ada index yang menunjuk field yang tak pernah ada lagi.
        [("sample_types", A), ("status", A)],
        # FASE S — tautan pesanan (user story S.F-2: dari layar pesanan bisa
        # melihat sample-nya) + penanda pelaksanaan.
        [("so_id", A)],
        [("delivered_at", D)],
    ],
    # ── FASE D — Permintaan Desain (papan kanban + rapor desainer) ─────────
    "design_requests": [
        [("entity_id", A), ("status", A)],
        [("entity_id", A), ("created_at", D)],
        [("assigned_to", A), ("status", A)],
        [("so_id", A)],
        [("number", A)],
        [("line_code", A), ("status", A)],
        [("due_date", A), ("status", A)],
    ],
    # ── FASE I — Inspeksi & QC sebagai dokumen (SPK + hasil warna/handfeel) ─
    "inspections": [
        [("entity_id", A), ("status", A)],
        [("entity_id", A), ("created_at", D)],
        [("kind", A), ("ref_doc_id", A)],
        [("task_id", A)],
        [("assigned_to", A), ("status", A)],
        [("line_code", A), ("status", A)],
        [("number", A)],
        [("lines.roll_id", A)],
    ],
    # ── FASE I — master alasan keluhan retur (berlapis global→badan usaha) ───
    "complaint_reasons": [
        [("entity_id", A), ("code", A)],
        [("entity_id", A), ("seq", A)],
        [("active", A)],
    ],
    # AG-T1 — kartu tindakan Tanya KN milik pengguna (kunci `id` unik: ID_INDEX_COLLECTIONS).
    "ai_action_proposals": [
        [("user_id", A), ("status", A), ("created_at", D)],
        [("entity_id", A), ("status", A)],   # AG-T3 — daftar kartu per PT & status
    ],
    # AG-T4 — paket tutup buku milik pengguna (kunci `id` unik: ID_INDEX_COLLECTIONS).
    "ai_finance_packs": [
        [("user_id", A), ("created_at", D)],
    ],
    "entity_prices": [               # G5-D — harga PT satu barang (dibaca di tiap cari harga dan daftar barang)
        [("entity_id", A), ("product_id", A), ("status", A)],
        [("product_id", A), ("status", A)],
    ],
    # G5-D — koleksi yang belum punya indeks sendiri: pencarian jurnal gagalnya berjalan di setiap layar
    "contra_bons": [[("gl_status", A)]],
    "interco_transactions": [[("gl_status", A)], [("gl_status_batal", A)], [("gl_status_adj", A)]],
    "interco_returns": [[("gl_status", A)], [("gl_status_batal", A)]],
    "fin_depreciation_entries": [[("gl_status", A)]],
    # PK-20 — kas dicari per rujukan dokumen induknya (`cash_ledger.create_cash`); id kas tetap dijaga `uq_id`.
    "cash_transactions": [
        [("ref_type", A), ("ref_id", A), ("direction", A)],
        # G5-D — buku kas per PT dan per rekening, terbaru dulu
        [("entity_id", A), ("status", A), ("txn_date", D)],
        [("entity_id", A), ("txn_date", A)],   # G5-D — pencocokan pencairan satu bulan, apa pun statusnya
        [("account_id", A), ("txn_date", D)],
        [("gl_status", A), ("entity_id", A)],   # G5-D — lencana "jurnal gagal" di setiap layar
        [("voiding", A)],                       # G5-D — lencana yang sama: pembatalan kas yang terhenti (G7-T)
    ],
    # ── FIX-8 (K-B4-12) — tampilan tersimpan daftar: dibaca per daftar, disaring pemilik/berbagi di layanan ──
    "saved_views": [
        [("list_key", A), ("owner_user_id", A)],
        [("id", A)],
    ],
    # ── RQC-T4 — buku pembantu akun Persediaan Retur Dalam Perjalanan: baris terbuka per PT (invarian & meja Finance);
    #    unik (retur, roll, penyelesaian) di REQUIRED_UNIQUE_INDEXES ──
    "return_transit_values": [
        [("entity_id", A), ("status", A)],
        [("return_id", A)],
    ],
    # ── RQC-T6 — kiriman retur ke Rancamalang (manifes `KRT-`): daftar per PT & status; roll per retur. Unik `number`:
    #    UNIQUE_DOC_NUMBER_FIELDS ──
    "return_manifests": [
        [("entity_id", A), ("status", A), ("created_at", D)],
        [("rolls.return_id", A)],
    ],
    # ── RQC-T8 — nasib barang retur qc2 per roll (unik (retur, roll): REQUIRED_UNIQUE_INDEXES) dan temuan QC retur per
    #    toko untuk kartu pelanggan (terbaru dulu; unik (retur, roll): REQUIRED_UNIQUE_INDEXES) ──
    "return_roll_fates": [
        [("entity_id", A), ("status", A)],
    ],
    "customer_return_findings": [
        [("customer_id", A), ("at", D)],
    ],
    # ── RQC-T9 — draf klaim retur ke pemasok/makloon (`KRP-`): daftar per PT & status, klaim per retur. Unik `number`:
    #    UNIQUE_DOC_NUMBER_FIELDS; satu draf aktif per (retur, pihak): REQUIRED_UNIQUE_INDEXES ──
    "return_supplier_claims": [
        [("entity_id", A), ("status", A)],
        [("return_id", A)],
    ],
}


# KN-A12 — kolom nomor dokumen yang WAJIB unik (koleksi, field).
UNIQUE_DOC_NUMBER_FIELDS = [
    ("sales_orders", "number"), ("sales_returns", "number"), ("credit_notes", "number"),
    ("purchase_orders", "po_number"), ("purchase_returns", "number"),
    ("purchase_returns", "debit_note_number"), ("purchase_requisitions", "number"),
    ("vendor_bills", "bill_number"), ("landed_cost_vouchers", "voucher_number"),
    ("rfqs", "rfq_number"), ("makloon_orders", "mko_number"), ("mfg_work_orders", "wo_number"),
    ("inventory_rolls", "roll_no"),   # temuan lama #12 — nomor roll unik
    ("customers", "code"),            # temuan lama #13 — kode pelanggan unik
    ("ar_receipts", "number"), ("cash_transactions", "number"), ("journal_entries", "number"),
    ("contra_bons", "number"), ("special_orders", "number"), ("tax_invoices", "number"),
    ("store_credit_redemptions", "number"), ("hr_employees", "code"),
    ("suppliers", "code"), ("makloons", "code"),
    ("goods_receipts", "number"),   # GRN Fase 2
    ("incentive_sheets", "number"),   # KM-T3 — lembar insentif (`LIN-` per PT)
    ("interco_charges", "number"),    # KM-T4 — tagihan antar-PT (`ICC-` per PT penagih)
    ("fund_transfers", "number"),     # Kas & Bank 1 (Tugas 4) — Pindah Dana (`PDN-` per PT)
    ("cash_out_requests", "number"),  # Kas & Bank 2 (C6) — pengajuan kas keluar manual (`PKK-` per PT)
    ("cash_counts", "number"),        # Kas & Bank 3 (C3) — opname kas (`OPK-` per PT)
    ("tax_remittances", "number"),    # G1-B (TAX-S) — setor pajak (`STP-` per PT)
    ("cash_vouchers", "number"),   # G5-C (BK-1) — Bukti Kas Keluar/Masuk (`BKK-`/`BKM-` per PT; id per transaksi turunan kas, gabungan dari kunci)
    ("reimbursement_claims", "number"),   # G5-C (KK-1) — klaim reimbursement karyawan (`RMB-` per PT; id turunan PT + Idempotency-Key)
    ("petty_expenses", "number"),   # G5-C (KK-1) — pengeluaran kas kecil (`EXP-` per PT; id turunan PT + Idempotency-Key)
    ("supplier_prepayments", "number"),   # G5-B — uang muka pemasok (`UMP-` per PT)
]
# RQC-T6 — kiriman retur ke Rancamalang (`KRT-` per PT; koleksi baru → data lama tidak kembar)
UNIQUE_DOC_NUMBER_FIELDS += [("return_manifests", "number")]
# RQC-T9 — draf klaim retur ke pemasok/makloon (`KRP-` per PT; koleksi baru → data lama tidak kembar)
UNIQUE_DOC_NUMBER_FIELDS += [("return_supplier_claims", "number")]


# ── FIX-5 (B3a SCH-9, PREP-H §9) — kunci aplikasi `id` ────────────────────────────────────────────────────────
# Dulu 131/132 koleksi tanpa index `id`: setiap `find_one/update_one({"id": …})` = COLLSCAN (roll 46.700 dok di data
# acuan, 346.700 di uji beban; mutasi 85 rb). Index `uq_id` = UNIK + PARSIAL `{id: {$gt: ""}}`:
#   * parsial `$gt ""` (bukan `$type`) — dipakai planner untuk `{id: "…"}` dan `{id: {$in: […]}}` (diuji `explain`,
#     Mongo 7); dokumen tanpa `id` / `id` null / kosong tidak ikut index → tidak saling bentrok;
#   * unik hanya bila data mengizinkan: bila sudah ada `id` kembar, pembuatan unik GAGAL → index NON-UNIK parsial
#     `kn_id_dupe` (tetap mempercepat) + galat berisik di log + daftar `id_dupes` di ringkasan (temuan data);
#   * index non-unik `kn_gate_id_1` (PREP-H) di koleksi yang sama dibuang sesudah `uq_id` ada (kunci identik).
# Cakupan: koleksi yang dicari per `id` di jalur WMS-RFID & stok + dokumen yang dirujuknya (sensus 9 Nov 2026: 0 `id`
# kembar di data acuan). Koleksi lain belum (sisa FIX-5).
ID_PARTIAL = {"id": {"$gt": ""}}
ID_INDEX_COLLECTIONS: List[str] = [
    # stok & roll
    "inventory_rolls", "inventory_movements", "inventory_balances", "inventory_lots", "material_reservations",
    "products", "warehouses", "warehouse_sites",
    # RFID
    "rfid_tags", "rfid_devices", "rfid_print_jobs", "rfid_verify_sessions", "rfid_incidents", "rfid_cycle_counts",
    "rfid_reads", "rfid_passages", "roll_label_prints", "roll_corrections",
    # dokumen WMS
    "putaway_orders", "warehouse_transfers", "shipments", "logistics_deliveries", "goods_receipts", "wms_tasks",
    "cycle_count_sessions", "inspections", "makloon_orders", "repair_orders", "mdq_cuts", "internal_requests",
    "cycle_count_lines",   # PP-05 — id-nya memuat rollnya: satu roll dipindai dua orang bersamaan tetap satu baris
    # dokumen order/mitra yang dibaca jalur gudang
    "sales_orders", "purchase_orders", "sales_returns", "purchase_returns", "special_orders",
    "interco_transactions", "interco_returns", "customers", "suppliers", "business_entities", "users",
    # G4-A — id catatan ongkir diturunkan dari perjalanannya, jadi dua klik bertemu di dokumen yang sama
    "biaya_kirim", "perjalanan_kirim", "ekspedisi",
    # PK-05 — id niat bayar = kunci idempotensi (turunan SHA-256): keunikannya dijaga database.
    "ap_payment_intents",
    # PK-06 — id settlement antar-PT turunan kunci idempotensi.
    "interco_settlements",
    # PK-25 — dokumen antar-PT salah transfer ber-id turunan id kasus (`icl_case_…`, sisip bersyarat).
    "interco_loans",
    # KF-T6 — usulan jurnal manual (`jprop_…`).
    "journal_proposals",
    # KP-T4 — baris kebijakan persetujuan (`appol_…`).
    "approval_policies",
    # KP-T5 — baris format nomor dokumen (`dnf_…`).
    "doc_number_formats",
    # PM-T1 — master cara bayar (`pmeth_…`) dan perubahan rekening (`bac_…`).
    "payment_methods", "bank_account_changes",
    # CR-T1 — profil kredit (`ccp_…`) dan pengajuan perubahannya (`cpr_…`).
    "customer_credit_profiles", "credit_profile_requests",
    # AG-T1 — kartu tindakan Tanya KN (`aiact_…`).
    "ai_action_proposals",
    # AG-T4 — paket tutup buku Asisten Keuangan (`aipack_…`).
    "ai_finance_packs",
    # PM-T2 — kode bayar (`pyc_…`).
    "payment_codes",
    # PK-20 — id kas turunan rujukan (`cash_` + SHA-1 `ref_type|ref_id|direction|seq`): upsert bersamaan = satu kas.
    "cash_transactions",
    # PK-22 — setoran kewajiban gaji: id dari kunci idempotensi (`strm_` + SHA-1), upsert bersamaan = satu setoran.
    "hr_statutory_remittances",
    # PY-T1 — komponen gaji per PT (`pcomp_…`) dan antrean masukan komponen (`pinp_…`).
    "hr_pay_components", "hr_pay_inputs",
    # PY-T2 — riwayat kompensasi (`hcomp_…`) dan penugasan PT (`hasg_…`).
    "hr_compensation_history", "hr_employee_assignments",
    # CR-T2 — saldo piutang tersimpan per pelanggan per PT (`cbl_…`).
    "customer_balances",
    # PLG-T2 — riwayat pemilik toko (`coh_…`).
    "customer_owner_history",
    # PY-T3 — hari libur PT (`hhol_…`) dan saldo awal pajak karyawan per PT per tahun (`htob_…`).
    "hr_holidays", "hr_tax_opening_balances",
    # CR-T3 — penolakan gerbang kredit saat pesanan dibuat (`cgr_…`).
    "credit_gate_rejections",
    # KM-T4 — tagihan antar-PT ber-id turunan (proses gaji × PT tertagih, `icc_` + SHA-1).
    "interco_charges",
    # Kas & Bank 1 (Tugas 3) — usulan pindah saldo ber-id per PT (`psk_{PT}_{urut}`): dua siapkan bersamaan = satu
    # usulan.
    "cash_account_cutovers",
    # Kas & Bank 4 (Tugas 3) — usulan pindah saldo uang muka pemasok ber-id per PT (`pum_{PT}_{urut}`).
    "supplier_advance_cutovers",
    # Kas & Bank 1 (Tugas 4) — Pindah Dana (dicari per `id` di setiap aksi; kas menunjuknya lewat `ref_id`).
    "fund_transfers",
    # Kas & Bank 2 (C6) — pengajuan kas keluar manual ber-id turunan (PT + Idempotency-Key, `$setOnInsert`): dua kiriman
    # bersamaan berkunci sama = satu pengajuan; kas yang terbit menunjuknya lewat `ref_id`.
    "cash_out_requests",
    # Kas & Bank 3 (C3) — opname kas (dicari per `id` di setiap aksi; kas penyesuaian menunjuknya lewat `ref_id`).
    "cash_counts",
    # G1-B (TAX-S) — setor pajak: id dari kunci idempotensi (`trm_` + SHA-1), upsert bersamaan = satu draf; kas setoran
    # menunjuknya lewat `ref_id`.
    "tax_remittances",
    # G5-C (KK-1) — pengeluaran kas kecil (`EXP-` per PT; id turunan PT + Idempotency-Key)
    "petty_expenses",
    # G5-C (KK-1) — klaim reimbursement karyawan (`RMB-` per PT; id turunan PT + Idempotency-Key)
    "reimbursement_claims",
    # G5-C (BK-1) — Bukti Kas Keluar/Masuk (`BKK-`/`BKM-` per PT; id per transaksi turunan kas, gabungan dari kunci)
    "cash_vouchers",
    # G4-E (N5-1) — tugas: id turunan templat+periode+penerima (upsert bersamaan = satu tugas) atau kunci klien.
    "todo_tasks", "todo_templates",
    # G8-B — pesan obrolan (`kps_…`) dan kanal tim (`kkn_…`)
    "kerja_pesan", "kerja_kanal",
    # G6-D — rencana kunjungan: id turunan PT+sales+tanggal+toko (kirim ulang = satu baris).
    "visit_plans",
    # G8-A — katalog (`ekt_…`) dan kunjungan (id turunan katalog + penanda pengunjung: kiriman bersamaan = satu baris).
    "ekatalog", "ekatalog_kunjungan",
    # Gelombang besar G5-B — bagian sorotan (`etl_…`); Sorotan & Terlaris ber-id tetap per PT (simpan bersamaan = satu baris).
    "etalase_bagian",
    # G6-A (VB-3) — templat berulang (draf turunannya ber-id tetap di `vendor_bills` / `journal_proposals`).
    "recurring_templates",
    # G5-B — uang muka pemasok (dicari per `id` di setiap aksi; kas menunjuknya lewat `ref_id`). Pemakaiannya dan kunci
    # kolam uang muka: indeks WAJIB di REQUIRED_UNIQUE_INDEXES (G5-B putaran 1, butir 1 — dibuat saat mulai).
    "supplier_prepayments",
]
# FIX-7 (butir 7, FIX-5 §8.7) — koleksi bisnis/master lain yang dicari per `id` di jalur permintaan (sensus kode: ≥ 3
# pemakaian `find_one/update_one({"id": …})`; sensus data acuan 10 Nov 2026: 0 `id` kembar di semua kandidat).
# DIKECUALIKAN (bukan dokumen bisnis / boleh berulang menurut rancangan): `audit_logs`, `migrations`, `ai_usage_log`,
# `sys_wa_outbox`, `ai_fact_state`, `permission_settings`, `data_hygiene_*`, `*_runs` penjadwal. Aturan sama dengan
# FIX-5: unik-parsial; data yang sudah kembar → index non-unik `kn_id_dupe` + galat berisik (start tidak gagal).
ID_INDEX_COLLECTIONS_MORE: List[str] = [
    # penjualan & keuangan
    "purchase_requisitions", "vendor_bills", "ar_receipts", "cash_transactions", "credit_notes", "journal_entries",
    "tax_invoices", "contra_bons", "landed_cost_vouchers", "finance_cases", "intercompany_eliminations",
    "store_credit_ledger", "bank_accounts", "bank_statement_lines", "bank_statement_formats", "bank_match_rules",
    "gl_accounts", "payment_terms", "period_closings", "fin_fixed_assets", "entity_prices", "price_approvals",
    "esign_requests", "sales_return_policies",
    # produk, desain, R&D, pemasok, produksi
    "product_templates", "design_gallery", "design_requests", "md_samples", "md_specs", "color_library",
    "supplier_items", "supplier_contracts", "makloons", "mfg_work_orders", "process_recipes", "rfqs",
    "product_routes",   # MP-T1
    "makloon_shipments",   # MP-T5a
    "po_variance_tasks", "uoms", "ocr_samples", "ocr_sample_runs", "master_governance_batches",
    # SDM, pemasaran, CRM
    "hr_employees", "hr_attendance", "hr_org_units", "hr_payroll_runs", "hr_leave_requests", "hr_overtime",
    "hr_shifts", "hr_kpi", "hr_devices", "mkt_posts", "mkt_campaigns", "mkt_templates", "mkt_accounts", "crm_leads",
    # aplikasi (dibuka per id dari layar/notifikasi)
    "notifications", "export_jobs", "export_templates", "client_dataset_imports", "ai_action_proposals",
    "ai_chat_sessions", "ai_schedules",
]

# FIX-5 — rujukan bersarang roll yang dicari per nilai (B3a SCH-9: index `reserved_ref` utuh tidak terpakai oleh
# kueri `reserved_ref.id`). Parsial `$gt ""` → hanya roll yang punya rujukan itu yang masuk index (kecil).
ROLL_REF_FIELDS = ("reserved_ref.id", "transfer_ref.id", "last_transfer.ref_id", "returned_from_transfer.ref_id",
                   "active_movement.id", "bucket_ref.id", "length_reservations.id", "length_reservations.ref.id",
                   "earmarked_for.id", "acquired.ref_id",
                   "return_id")   # G3-A — roll retur per gudang (meja petugas, `lingkup_gudang`)
# Kas & Bank 1 (tinjauan akhir Minor 2, T2-M3) — kas yang menumpang jurnal dicari per id jurnal
# (`gl_service.kas_jurnal`: `$or journal_entry_id | parent_journal`; dipanggil pindah saldo per jurnal non-kas yang
# menyentuh akun kas lama, dan pembalik kas lama). Tiap cabang `$or` wajib ber-index agar bukan pindai penuh. Non-unik,
# parsial `$gt ""` (pola `ROLL_REF_FIELDS`) → hanya kas yang punya rujukan itu; nama `kn_ref_<field>`.
PARTIAL_REF_INDEXES: Dict[str, Tuple[str, ...]] = {
    "cash_transactions": ("journal_entry_id", "parent_journal"),
}
# FIX-5 — index jalur panas lain (profil/explain uji beban FIX-5): non-unik, nama `kn_…` deterministik.
HOT_PATH_INDEXES: Dict[str, List[IndexKeys]] = {
    "putaway_orders": [[("status", A), ("created_at", D)]],          # PA hidup per roll (`rolls_in_live_orders`)
    "warehouse_transfers": [[("status", A), ("created_at", D)]],
    "wms_tasks": [[("allocation_id", A), ("flow_type", A), ("status", A)]],   # pindah alokasi saat terima transfer
    "material_reservations": [[("product_id", A), ("status", A)]],
    "rfid_tags": [[("epc", A)],
                  [("owner_entity_id", A), ("status", A), ("encoded_at", D)]],   # daftar tag (`/rfid/tags`) + jumlahnya
    # ADAPTASI P4 — dokumen Ubah data roll per roll (info roll / audit)
    "roll_corrections": [[("roll_id", A), ("created_at", D)]],
}


async def ensure_id_index(coll_name: str) -> str:
    """Index `id` satu koleksi (idempoten). → "existed" | "unique" | "non_unique_dupes" | "failed"."""
    from pymongo.errors import OperationFailure
    coll = db[coll_name]
    try:
        info = await coll.index_information()
    except Exception:  # noqa: BLE001
        info = {}
    state = "existed" if ("uq_id" in info or "kn_id_dupe" in info) else ""
    # FIX-7 — index `{id: 1}` lain yang sudah dibuat modulnya sendiri (mis. `product_templates.catalog_parent_id`,
    # unik penuh) dihormati: tidak dibuat index kedua dengan kunci sama. `kn_gate_id_1` (PREP-H) tetap diganti.
    if not state and any(n != "kn_gate_id_1" and [(k, str(d)) for k, d in (v.get("key") or [])] in ([("id", "1")], [("id", "1.0")])
                         for n, v in info.items()):
        return "existed"
    if not state:
        try:
            await coll.create_index([("id", ASCENDING)], name="uq_id", unique=True, background=True,
                                    partialFilterExpression=ID_PARTIAL)
            state = "unique"
        except OperationFailure as exc:
            if getattr(exc, "code", None) not in (11000, 11001) and "E11000" not in str(exc):
                logger.warning("[indexes] %s.uq_id gagal: %s", coll_name, exc)
                return "failed"
            logger.error("[indexes] UNIK %s.id GAGAL — ada `id` kembar di data (temuan data, FIX-5): %s", coll_name, exc)
            try:
                await coll.create_index([("id", ASCENDING)], name="kn_id_dupe", background=True,
                                        partialFilterExpression=ID_PARTIAL)
                state = "non_unique_dupes"
            except Exception as exc2:  # noqa: BLE001
                logger.warning("[indexes] %s.kn_id_dupe gagal: %s", coll_name, exc2)
                return "failed"
        except Exception as exc:  # noqa: BLE001
            logger.warning("[indexes] %s.uq_id gagal: %s", coll_name, exc)
            return "failed"
    if "kn_gate_id_1" in info:   # PREP-H — index non-unik penuh dengan kunci sama: tidak perlu dua
        try:
            await coll.drop_index("kn_gate_id_1")
        except Exception as exc:  # noqa: BLE001
            logger.warning("[indexes] drop %s.kn_gate_id_1 dilewati: %s", coll_name, exc)
    return state


async def ensure_id_indexes() -> Dict[str, Any]:
    """FIX-5 — index `id` + rujukan bersarang roll + jalur panas. Non-fatal & idempoten.
    Hanya koleksi yang SUDAH ada (tidak membuat koleksi kosong); koleksi baru ikut di start berikutnya."""
    out: Dict[str, Any] = {"unique": [], "existed": 0, "id_dupes": [], "failed": []}
    try:
        present = set(await db.list_collection_names())
    except Exception:  # noqa: BLE001
        present = set(ID_INDEX_COLLECTIONS) | set(ID_INDEX_COLLECTIONS_MORE) | {"inventory_rolls"} | set(HOT_PATH_INDEXES)
    for name in ID_INDEX_COLLECTIONS + ID_INDEX_COLLECTIONS_MORE:
        if name not in present:
            continue
        st = await ensure_id_index(name)
        if st == "unique":
            out["unique"].append(name)
        elif st == "existed":
            out["existed"] += 1
        elif st == "non_unique_dupes":
            out["id_dupes"].append(name)
        else:
            out["failed"].append(name)
    rolls = db.inventory_rolls
    try:
        have = set((await rolls.index_information()).keys())
    except Exception:  # noqa: BLE001
        have = set()
    for field in (ROLL_REF_FIELDS if "inventory_rolls" in present else ()):
        name = "kn_ref_" + field.replace(".", "_")
        if name in have:
            continue
        try:
            await rolls.create_index([(field, ASCENDING)], name=name, background=True,
                                     partialFilterExpression={field: {"$gt": ""}})
        except Exception as exc:  # noqa: BLE001
            out["failed"].append(f"inventory_rolls.{field}")
            logger.warning("[indexes] inventory_rolls.%s gagal: %s", field, exc)
    for coll_name, specs in HOT_PATH_INDEXES.items():
        if coll_name not in present:
            continue
        coll = db[coll_name]
        try:
            have = set((await coll.index_information()).keys())
        except Exception:  # noqa: BLE001
            have = set()
        for keys in specs:
            name = _index_name(keys)
            if name in have:
                continue
            try:
                await coll.create_index(keys, name=name, background=True)
            except Exception as exc:  # noqa: BLE001
                out["failed"].append(f"{coll_name}.{name}")
                logger.warning("[indexes] %s.%s gagal: %s", coll_name, name, exc)
    if out["id_dupes"]:
        logger.error("[indexes] FIX-5 — koleksi dengan `id` kembar (index non-unik dipakai): %s", out["id_dupes"])
    return out


def _index_name(keys: IndexKeys) -> str:
    """Nama index deterministik & pendek (< 128 char)."""
    parts = []
    for field, direction in keys:
        suffix = "1" if direction == ASCENDING else "-1"
        parts.append(f"{field}_{suffix}")
    name = "kn_" + "__".join(parts)
    return name[:120]


async def ensure_performance_indexes() -> dict:
    """Buat semua index performa. Non-fatal & idempotent.

    Return ringkasan {created, existed, failed} untuk logging/verifikasi.
    """
    created = existed = failed = 0
    for collection, specs in INDEX_SPECS.items():
        coll = db[collection]
        # Ambil daftar index yang sudah ada agar hemat & log akurat.
        try:
            existing = set((await coll.index_information()).keys())
        except Exception:  # noqa: BLE001
            existing = set()
        for keys in specs:
            name = _index_name(keys)
            if name in existing:
                existed += 1
                continue
            try:
                await coll.create_index(keys, name=name, background=True)
                created += 1
            except Exception as exc:  # noqa: BLE001 — index bentrok / field issue
                failed += 1
                logger.warning("[indexes] %s.%s gagal: %s", collection, name, exc)
    for collection, lama in INDEKS_DIGANTI.items():
        try:
            ada = set((await db[collection].index_information()).keys())
            for keys in lama:
                if {_index_name(keys), _index_name([*keys, ("id", D)])} <= ada:
                    await db[collection].drop_index(_index_name(keys))
        except Exception as exc:  # noqa: BLE001 — indeks lama yang tertinggal hanya memakan tempat
            logger.warning("[indexes] indeks lama %s belum terbuang: %s", collection, exc)
    for collection, fields in PARTIAL_REF_INDEXES.items():   # Kas & Bank 1 — rujukan jurnal kas (parsial)
        coll = db[collection]
        try:
            existing = set((await coll.index_information()).keys())
        except Exception:  # noqa: BLE001
            existing = set()
        for field in fields:
            name = "kn_ref_" + field.replace(".", "_")
            if name in existing:
                existed += 1
                continue
            try:
                await coll.create_index([(field, ASCENDING)], name=name, background=True,
                                        partialFilterExpression={field: {"$gt": ""}})
                created += 1
            except Exception as exc:  # noqa: BLE001
                failed += 1
                logger.warning("[indexes] %s.%s gagal: %s", collection, name, exc)
    summary = {"created": created, "existed": existed, "failed": failed}
    summary["bsk"] = await _ensure_bsk_indexes()   # BSK — indeks bernama Barang BS (`BSK_INDEXES`)
    summary["rfid_ab"] = await _ensure_named_indexes(RFID_AB_INDEXES)   # review A–D I-3 — jalur cetak label RFID
    summary["adaptasi"] = await _ensure_named_indexes(ADP_INDEXES)   # ADAPTASI — dokumen BMM/BKL + tanggal buku mutasi per PT
    summary["kode"] = await _ensure_named_indexes(KODE_INDEXES)   # KODE — kode singkat PT/kategori/pemasok unik
    try:   # FIX-5 — index `id` & rujukan roll (juga dipanggil di awal bootstrap; idempoten)
        summary["id_index"] = await ensure_id_indexes()
    except Exception as exc:  # noqa: BLE001
        logger.warning("[indexes] ensure_id_indexes gagal: %s", exc)
    # D-01 — kunci UNIK pada sequence nomor: dua proses tak bisa membuat counter kembar.
    try:
        await db.number_sequences.create_index(
            [("entity_id", ASCENDING), ("doc_type", ASCENDING)],
            name="uq_entity_doctype", unique=True, background=True)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[indexes] number_sequences unique gagal: %s", exc)
    # KN-A12 / KN-B09 (audit 2026-09-21) — INDEKS UNIK pada nomor dokumen & idempotensi GL.
    # Dulu hanya satu unique=True di seluruh berkas: nomor kembar dan jurnal ganda tersimpan
    # tanpa ditolak. `partialFilterExpression` menjaga baris lama tanpa field / kosong tetap
    # sah; bila data lama sudah kembar, pembuatan indeks GAGAL BERISIK di log (startup tidak
    # mati) — duplikatnya harus dibereskan dulu, lalu indeks lahir di restart berikutnya.
    uq_summary = {"created": 0, "failed": []}
    for coll_name, field in UNIQUE_DOC_NUMBER_FIELDS:
        try:
            await db[coll_name].create_index(
                [(field, ASCENDING)], name=f"uq_{field}", unique=True, background=True,
                partialFilterExpression={field: {"$type": "string", "$gt": ""}})
            uq_summary["created"] += 1
        except Exception as exc:  # noqa: BLE001
            uq_summary["failed"].append(f"{coll_name}.{field}")
            logger.error("[indexes] UNIK %s.%s GAGAL (kemungkinan nomor kembar di data lama): %s",
                         coll_name, field, exc)
    # KN-B09 `uq_je_source_active` (satu jurnal aktif per sumber) pindah ke REQUIRED_UNIQUE_INDEXES (PK-14):
    # gagal dibuat = aplikasi tidak dijalankan, bukan sekadar baris log.
    try:
        # PK-05 (SL-12) — satu nomor faktur pemasok AKTIF per (PT, pemasok). Data lama kembar → gagal berisik (H6);
        # cek-lalu-sisip di router tetap berjalan.
        await db.vendor_bills.create_index(
            [("entity_id", ASCENDING), ("supplier_id", ASCENDING), ("supplier_invoice_no", ASCENDING)],
            name="uq_supplier_invoice", unique=True, background=True,
            partialFilterExpression={"supplier_invoice_no": {"$type": "string", "$gt": ""},
                                     "status": {"$in": ["draft", "pending_approval", "posted", "paid"]}})
    except Exception as exc:  # noqa: BLE001
        uq_summary["failed"].append("vendor_bills.supplier_invoice")
        logger.error("[indexes] UNIK vendor_bills(entity_id,supplier_id,supplier_invoice_no) GAGAL "
                     "(nomor faktur pemasok kembar di data lama): %s", exc)
    # PP-12 (PG-1132) — sama, tetapi huruf besar, spasi, dan tanda baca tidak membedakan nomor. Kolom kuncinya baru, jadi data lama tidak
    # bisa menggagalkannya; nomor kembar di tagihan lama dicari pemeriksanya (`isi_tagihan.tolak_nomor_ganda`).
    for coll_kunci, pihak_kunci, nama_kunci, aktif_kunci in (
            ("vendor_bills", "supplier_id", "uq_supplier_invoice_kunci", ["draft", "pending_approval", "posted", "paid"]),
            ("landed_cost_vouchers", "pihak_kunci", "uq_lc_faktur_kunci", ["draft", "pending_approval", "applied", "paid"])):
        try:
            await db[coll_kunci].create_index(
                [("entity_id", ASCENDING), (pihak_kunci, ASCENDING), ("nomor_kunci", ASCENDING)], name=nama_kunci, unique=True, background=True,
                partialFilterExpression={"nomor_kunci": {"$type": "string", "$gt": ""}, pihak_kunci: {"$type": "string", "$gt": ""},
                                         "status": {"$in": aktif_kunci}})
        except Exception as exc:  # noqa: BLE001
            uq_summary["failed"].append(f"{coll_kunci}.nomor_kunci")
            logger.error("[indexes] UNIK %s.nomor_kunci GAGAL: %s", coll_kunci, exc)
    try:
        # GRN Fase 2 (§4.6) — satu SJ aktif per (entitas, mitra, nomor, tahun); dua GRN tak bisa dihitung bersamaan.
        await db.goods_receipts.create_index(
            [("active_key", ASCENDING)], name="uq_active_key", unique=True, background=True,
            partialFilterExpression={"active_key": {"$type": "string", "$gt": ""}})
    except Exception as exc:  # noqa: BLE001
        uq_summary["failed"].append("goods_receipts.active_key")
        logger.error("[indexes] UNIK goods_receipts.active_key GAGAL: %s", exc)
    try:
        # GRN Fase 0.7 — (supplier_id, supplier_sku) UNIK: lookup kode supplier tidak boleh ambigu.
        # Cek duplikat dulu: `python scripts/check_supplier_item_duplicates.py`.
        si_info = await db.supplier_items.index_information()
        if "supplier_id_1_supplier_sku_1" in si_info:
            await db.supplier_items.drop_index("supplier_id_1_supplier_sku_1")
        await db.supplier_items.create_index(
            [("supplier_id", ASCENDING), ("supplier_sku", ASCENDING)],
            name="uq_supplier_sku", unique=True, background=True,
            partialFilterExpression={"supplier_sku": {"$type": "string", "$gt": ""}})
    except Exception as exc:  # noqa: BLE001
        uq_summary["failed"].append("supplier_items.supplier_sku")
        logger.error("[indexes] UNIK supplier_items(supplier_id,supplier_sku) GAGAL — jalankan "
                     "scripts/check_supplier_item_duplicates.py: %s", exc)
    try:
        # KP-T8 (KP-14) — satu token mesin absen per perangkat: hash token unik (hanya dokumen yang punya field itu).
        await db.hr_devices.create_index(
            [("device_token_hash", ASCENDING)], name="uq_device_token_hash", unique=True, background=True,
            partialFilterExpression={"device_token_hash": {"$type": "string"}})
    except Exception as exc:  # noqa: BLE001
        uq_summary["failed"].append("hr_devices.device_token_hash")
        logger.error("[indexes] UNIK hr_devices.device_token_hash GAGAL: %s", exc)
    summary["unique"] = uq_summary
    logger.info(
        "[indexes] performance indexes → created=%d existed=%d failed=%d",
        created, existed, failed,
    )
    return summary



# ─── PK-14 (GL-09, IC-12, FX-19) — INDEKS UNIK KEUANGAN WAJIB ADA ────────────────────────────────────────────────
# Delapan keunikan yang dulu hanya dijaga "cek dulu, lalu sisip". Bila salah satunya tidak terpasang (mis. data lama
# kembar), `assert_required_indexes` menolak mulai (mode `enforce`, bawaan) dan menyebut indeks serta kueri pencari data
# kembarnya. Sakelar operasi `KN_REQUIRED_INDEX_MODE` = `enforce` | `warn` (lingkungan uji / darurat).
_NONEMPTY = {"$type": "string", "$gt": ""}


def _finder_dup(coll: str, match: str, group: str, push: str = "$number") -> str:
    return (f"db.{coll}.aggregate([{{$match:{match}}},{{$group:{{_id:{group},n:{{$sum:1}},nomor:{{$push:\"{push}\"}}}}}},"
            f"{{$match:{{n:{{$gt:1}}}}}}])")


REQUIRED_UNIQUE_INDEXES: List[Dict[str, Any]] = [
    {"collection": "journal_entries", "name": "uq_je_source_active", "label": "jurnal per sumber",
     "keys": [("source_type", 1), ("source_id", 1)],
     "partial": {"source_type": dict(_NONEMPTY), "source_id": dict(_NONEMPTY), "status": {"$in": ["posted", "draft"]}},
     "finder": _finder_dup("journal_entries",
                           '{source_type:{$type:"string",$gt:""},source_id:{$type:"string",$gt:""},'
                           'status:{$in:["posted","draft"]}}', '{t:"$source_type",s:"$source_id"}')},
] + [
    {"collection": c, "name": "uq_number", "label": f"nomor {lbl}", "keys": [("number", 1)],
     "partial": {"number": dict(_NONEMPTY)},
     "finder": _finder_dup(c, '{number:{$type:"string",$gt:""}}', '"$number"', "$id")}
    for c, lbl in (("interco_transactions", "transaksi antar-PT"), ("interco_settlements", "settlement antar-PT"),
                   ("interco_returns", "retur antar-PT"), ("interco_loans", "pinjaman antar-PT"))
] + [
    {"collection": "penalties", "name": "uq_penalty_line_period", "label": "nota denda per baris per periode",
     "keys": [("doc_id", 1), ("plan_id", 1), ("line_seq", 1), ("period_key", 1)],
     "partial": {"period_key": dict(_NONEMPTY)},
     "finder": _finder_dup("penalties", '{period_key:{$type:"string",$gt:""}}',
                           '{d:"$doc_id",p:"$plan_id",s:"$line_seq",k:"$period_key"}')},
    {"collection": "payment_plans", "name": "uq_plan_active_doc", "label": "satu rencana bayar aktif per dokumen",
     "keys": [("doc_type", 1), ("doc_id", 1)], "partial": {"status": "active"},
     "finder": _finder_dup("payment_plans", '{status:"active"}', '{t:"$doc_type",d:"$doc_id"}')},
    {"collection": "finance_cases", "name": "uq_case_open_source", "label": "satu kasus terbuka per sumber",
     "keys": [("case_type", 1), ("source.id", 1)],
     "partial": {"source.id": dict(_NONEMPTY), "status": {"$in": ["open", "in_progress"]}},
     "finder": _finder_dup("finance_cases", '{"source.id":{$type:"string",$gt:""},status:{$in:["open","in_progress"]}}',
                           '{t:"$case_type",s:"$source.id"}')},
    # KP-T5 (D7) — satu baris format nomor per (jenis, PT|grup); simpan bersamaan tidak bisa membuat baris kembar.
    {"collection": "doc_number_formats", "name": "uq_kind_entity", "label": "format nomor per jenis per PT",
     "keys": [("kind", 1), ("entity_id", 1)], "partial": {"kind": dict(_NONEMPTY)},
     "finder": _finder_dup("doc_number_formats", '{kind:{$type:"string",$gt:""}}', '{k:"$kind",e:"$entity_id"}',
                           "$id")},
    # KP-T6 (D7) — satu lapisan template cetak per (jenis dokumen, PT | "all"); baris lama tanpa `entity_id` = null.
    {"collection": "pdf_templates", "name": "uq_doctype_entity", "label": "lapisan template cetak per jenis per PT",
     "keys": [("doc_type", 1), ("entity_id", 1)], "partial": {"doc_type": dict(_NONEMPTY)},
     "finder": _finder_dup("pdf_templates", '{doc_type:{$type:"string",$gt:""}}', '{d:"$doc_type",e:"$entity_id"}',
                           "$updated_at")},
]


# PK-40 (SL-13) — satu faktur pajak aktif per pesanan / transaksi antar-PT / tagihan pemasok, satu NSFP per faktur
# aktif (lintas PT), satu dokumen kunci per (PT, masa pajak). Field kunci diisi layanan faktur; data lama diisi
# `scripts/blueprint/pk40_kunci_faktur.py --terapkan` (baca-saja dulu: kembar = titik henti H6).
REQUIRED_UNIQUE_INDEXES += [
    {"collection": c, "name": n, "label": lbl, "keys": [(f, 1)], "partial": {f: dict(_NONEMPTY)},
     "finder": _finder_dup(c, f'{{{f}:{{$type:"string",$gt:""}}}}', f'"${f}"')}
    for c, n, f, lbl in (
        ("tax_invoices", "uq_fkt_active", "active_key", "satu faktur pajak keluaran aktif per pesanan"),
        ("tax_invoices", "uq_fkt_nsfp", "nsfp_key", "satu nomor seri per faktur pajak keluaran aktif"),
        ("tax_invoices_in", "uq_fpm_active", "active_key", "satu faktur pajak masukan aktif per tagihan"),
        ("tax_invoices_in", "uq_fpm_nsfp", "nsfp_key", "satu nomor seri per faktur pajak masukan aktif"))
] + [
    {"collection": "tax_period_locks", "name": "uq_tax_period", "label": "satu kunci masa pajak per PT per masa",
     "keys": [("entity_id", 1), ("period", 1)], "partial": {"period": dict(_NONEMPTY)},
     "finder": _finder_dup("tax_period_locks", '{period:{$type:"string",$gt:""}}', '{e:"$entity_id",p:"$period"}',
                           "$id")},
]


# PM-T1 (K-34) — satu rekening bawaan penerimaan per (PT, cara bayar). Indeks multikey atas daftar
# `default_receiving_methods`; hanya rekening yang punya bawaan (`default_receiving_methods.0` ada). Field ini baru,
# jadi data lama tidak bisa kembar; dua PATCH bersamaan → satu kena DuplicateKeyError lalu diulang (`bank_service`).
REQUIRED_UNIQUE_INDEXES += [
    {"collection": "bank_accounts", "name": "uq_default_receiving", "label": "satu rekening bawaan per PT per cara bayar",
     "keys": [("entity_id", 1), ("default_receiving_methods", 1)],
     "partial": {"default_receiving_methods.0": {"$exists": True}},
     "finder": ('db.bank_accounts.aggregate([{$unwind:"$default_receiving_methods"},{$group:{_id:{e:"$entity_id",'
                'm:"$default_receiving_methods"},n:{$sum:1},rekening:{$push:"$id"}}},{$match:{n:{$gt:1}}}])')},
]


# CR-T1 (D7) — satu profil kredit per (pelanggan, PT) dan satu pengajuan TERBUKA per (pelanggan, PT). Koleksi baru, jadi
# data lama tidak bisa kembar; dua pengajuan bersamaan → satu kena DuplicateKeyError → 409 (`credit_profile_service`).
REQUIRED_UNIQUE_INDEXES += [
    {"collection": "customer_credit_profiles", "name": "uq_customer_entity",
     "label": "satu profil kredit per pelanggan per PT", "keys": [("customer_id", 1), ("entity_id", 1)],
     "partial": {"customer_id": dict(_NONEMPTY)},
     "finder": _finder_dup("customer_credit_profiles", '{customer_id:{$type:"string",$gt:""}}',
                           '{c:"$customer_id",e:"$entity_id"}', "$id")},
    {"collection": "credit_profile_requests", "name": "uq_open_request",
     "label": "satu pengajuan perubahan kredit terbuka per pelanggan per PT",
     "keys": [("customer_id", 1), ("entity_id", 1)], "partial": {"status": "diajukan"},
     "finder": _finder_dup("credit_profile_requests", '{status:"diajukan"}', '{c:"$customer_id",e:"$entity_id"}',
                           "$id")},
]

# PK-31 (IC-03, D7) — satu entri eliminasi otomatis antar-PT per (pasangan, bulan). Hanya dokumen yang punya KEDUANYA
# (entri lama tanpa `period_key` dan entri manual tidak ikut). Field `period_key` baru → data lama tidak bisa kembar;
# dua sinkron bersamaan → satu kena DuplicateKeyError lalu dilewati (`interco_elimination_engine.sync_period`).
REQUIRED_UNIQUE_INDEXES += [
    {"collection": "intercompany_eliminations", "name": "uq_pair_period",
     "label": "satu eliminasi otomatis antar-PT per pasangan per bulan",
     "keys": [("source_g6_pair_id", 1), ("period_key", 1)],
     "partial": {"source_g6_pair_id": dict(_NONEMPTY), "period_key": dict(_NONEMPTY)},
     "finder": _finder_dup("intercompany_eliminations",
                           '{source_g6_pair_id:{$type:"string",$gt:""},period_key:{$type:"string",$gt:""}}',
                           '{p:"$source_g6_pair_id",k:"$period_key"}', "$id")},
]

# PY-T1 (D7) — satu kode komponen gaji per PT; satu masukan per baris sumber (kirim ulang kunci sama = dokumen yang
# sama). Koleksi baru: data lama tidak bisa kembar. Sisip bersamaan → `DuplicateKeyError` → 409 / membaca pemenangnya.
REQUIRED_UNIQUE_INDEXES += [
    {"collection": "hr_pay_components", "name": "uq_entity_code", "label": "satu kode komponen gaji per PT",
     "keys": [("entity_id", 1), ("code", 1)], "partial": {"code": dict(_NONEMPTY)},
     "finder": _finder_dup("hr_pay_components", '{code:{$type:"string",$gt:""}}', '{e:"$entity_id",c:"$code"}',
                           "$id")},
    {"collection": "hr_pay_inputs", "name": "uq_source_key", "label": "satu masukan gaji per baris sumber",
     "keys": [("source_key", 1)], "partial": {"source_key": dict(_NONEMPTY)},
     "finder": _finder_dup("hr_pay_inputs", '{source_key:{$type:"string",$gt:""}}', '"$source_key"', "$id")},
    # PY-T1 (FY-06 → PY-13) — satu proses gaji REGULER hidup per (PT, periode): `active_key` = "<PT>:<periode>:regular"
    # hanya pada proses reguler yang tidak dibatalkan/dianulir (THR dan susulan tanpa kunci → tidak dibatasi). Proses
    # lama belum berkunci → isi lewat `scripts/migrasi_pyt1_proses_gaji.py --apply` (kembar = titik henti H6).
    {"collection": "hr_payroll_runs", "name": "uq_active_key", "label": "satu proses gaji reguler hidup per PT per periode",
     "keys": [("active_key", 1)], "partial": {"active_key": dict(_NONEMPTY)},
     "finder": _finder_dup("hr_payroll_runs", '{active_key:{$type:"string",$gt:""}}', '"$active_key"')},
]

# PY-T2 (D7) — satu baris SAH per (karyawan, tanggal berlaku) untuk riwayat kompensasi dan penugasan PT: dua
# pengesahan bersamaan bertanggal sama → yang kalah `DuplicateKeyError` → 409 "Sudah ada perubahan … yang berlaku …".
# Koleksi baru: data lama tidak bisa kembar (migrasi membuat satu baris per karyawan).
REQUIRED_UNIQUE_INDEXES += [
    {"collection": c, "name": "uq_employee_effective_approved", "label": lbl,
     "keys": [("employee_id", 1), ("effective_from", 1)], "partial": {"status": "approved"},
     "finder": _finder_dup(c, '{status:"approved"}', '{k:"$employee_id",t:"$effective_from"}', "$id")}
    for c, lbl in (("hr_compensation_history", "satu perubahan kompensasi sah per karyawan per tanggal berlaku"),
                   ("hr_employee_assignments", "satu penugasan PT sah per karyawan per tanggal berlaku"))
]

# PY-T3 (D7) — satu hari libur per (PT, tanggal); satu saldo awal pajak per (PT, karyawan, tahun). Dua tambahan bersamaan
# bertanggal sama → yang kalah `DuplicateKeyError` → 409 "Tanggal … sudah terdaftar sebagai hari libur di PT ini.";
# saldo awal ditulis upsert berkunci sama. Koleksi baru: data lama tidak bisa kembar.
REQUIRED_UNIQUE_INDEXES += [
    {"collection": "hr_holidays", "name": "uq_entity_date", "label": "satu hari libur per PT per tanggal",
     "keys": [("entity_id", 1), ("date", 1)], "partial": {"date": dict(_NONEMPTY)},
     "finder": _finder_dup("hr_holidays", '{date:{$type:"string",$gt:""}}', '{e:"$entity_id",d:"$date"}', "$id")},
    {"collection": "hr_tax_opening_balances", "name": "uq_entity_employee_year",
     "label": "satu saldo awal pajak per karyawan per PT per tahun",
     "keys": [("entity_id", 1), ("employee_id", 1), ("year", 1)], "partial": {"employee_id": dict(_NONEMPTY)},
     "finder": _finder_dup("hr_tax_opening_balances", '{employee_id:{$type:"string",$gt:""}}',
                           '{e:"$entity_id",k:"$employee_id",y:"$year"}', "$id")},
]

# LB-T4 (R10-c, R11, D7) — satu kwitansi HIDUP per laporan bayar: rujukan balik `payment_report_id` (hanya kwitansi dari
# Terima lapor bayar yang memilikinya) pada kwitansi berstatus `posted`. Terima yang mengambil alih klaim basi dari proses
# yang MASIH hidup tidak bisa menerbitkan kwitansi kedua: yang kalah kena `DuplicateKeyError` saat sisip → rollback
# `create_receipt` (alokasi dicabut, deposit dikembalikan) → `payment_report_service.terima` memakai kwitansi pemenang.
# Kwitansi yang dibatalkan (`status: void`) keluar dari indeks, jadi tidak mengunci laporannya (sama dengan pencari
# `payment_report_service._kwitansi_laporan`). Field baru: data lama tidak bisa kembar.
REQUIRED_UNIQUE_INDEXES += [
    {"collection": "ar_receipts", "name": "uq_payment_report", "label": "satu kwitansi per laporan bayar",
     "keys": [("payment_report_id", 1)], "partial": {"payment_report_id": {"$exists": True}, "status": "posted"},
     "finder": _finder_dup("ar_receipts", '{payment_report_id:{$exists:true},status:"posted"}',
                           '"$payment_report_id"')},
    {"collection": "ar_receipts", "name": "uq_bank_line_receipt", "label": "satu kwitansi per mutasi bank",
     "keys": [("bank_line_id", 1)], "partial": {"bank_line_id": {"$exists": True}, "status": "posted"},
     "finder": _finder_dup("ar_receipts", '{bank_line_id:{$exists:true},status:"posted"}', '"$bank_line_id"')},
]

# Kas & Bank 2 (C6, spesifikasi §7.8.5) — Idempotency-Key unik per PT pada pengajuan kas keluar manual: kiriman ulang
# berkunci sama tidak pernah membuat pengajuan kedua (id pengajuan juga diturunkan dari PT + kunci). Pengajuan tanpa
# kunci (`idempotency_key` kosong) tidak ikut indeks. Koleksi baru → data lama tidak kembar.
REQUIRED_UNIQUE_INDEXES += [
    {"collection": "cash_out_requests", "name": "uq_cor_idem_key",
     "label": "satu pengajuan kas keluar manual per PT dan kunci kiriman",
     "keys": [("entity_id", 1), ("idempotency_key", 1)], "partial": {"idempotency_key": dict(_NONEMPTY)},
     "finder": _finder_dup("cash_out_requests", '{idempotency_key:{$type:"string",$gt:""}}',
                           '{e:"$entity_id",k:"$idempotency_key"}')},
]

# PM-T2 (D7) — kode bayar unik LINTAS PT (berita transfer tidak ambigu, mutasi yang salah masuk rekening PT lain tetap
# dikenali) dan satu kode per (pesanan, baris tagihan; "" = tingkat pesanan). Koleksi baru: data lama tidak bisa kembar.
# Tabrakan kode acak → `DuplicateKeyError` pada `uq_pay_code` → diulang (`payment_code_service._sisip`, ≤ 5 kali).
REQUIRED_UNIQUE_INDEXES += [
    {"collection": "payment_codes", "name": "uq_pay_code", "label": "kode bayar unik lintas PT",
     "keys": [("code", 1)], "partial": {"code": dict(_NONEMPTY)},
     "finder": _finder_dup("payment_codes", '{code:{$type:"string",$gt:""}}', '"$code"', "$id")},
    {"collection": "payment_codes", "name": "uq_pay_code_line", "label": "satu kode bayar per pesanan per baris tagihan",
     "keys": [("order_id", 1), ("line_id", 1)], "partial": {"order_id": dict(_NONEMPTY)},
     "finder": _finder_dup("payment_codes", '{order_id:{$type:"string",$gt:""}}', '{o:"$order_id",l:"$line_id"}',
                           "$code")},
]


# PK-39 (FY-12, D7) — satu pagu per (PT, tahun, bulan, dimensi, kunci). Dulu dicegah "cari dulu, lalu sisip" (dua simpan
# bersamaan → dua pagu). Hanya pagu yang kuncinya terisi (dokumen lama tanpa `key` diisi `backfill_dimensions`). Data
# kembar yang sudah ada → indeks gagal dibuat → titik henti H6; kueri pencarinya = `finder` (FY-11/FY-12).
REQUIRED_UNIQUE_INDEXES += [
    {"collection": "budgets", "name": "uq_budget_key", "label": "satu pagu per PT per tahun per bulan per akun/kategori",
     "keys": [("entity_id", 1), ("year", 1), ("month", 1), ("dimension", 1), ("key", 1)],
     "partial": {"key": dict(_NONEMPTY)},
     "finder": _finder_dup("budgets", '{key:{$type:"string",$gt:""}}',
                           '{e:"$entity_id",y:"$year",m:"$month",d:"$dimension",k:"$key"}', "$id")},
]


# AG-T3 (D7) — satu kartu tindakan asisten `pending` per percakapan: kartu baru di percakapan yang sama menandai kartu
# sebelumnya `superseded` lalu menyisip (`ai_cards.prepare`, `ai_actions.propose_action`); dua penyiapan bersamaan → satu
# kena DuplicateKeyError lalu diulang sekali. Kartu tanpa percakapan (`session_id` kosong, mis. alat dipanggil langsung)
# tidak ikut. Data lama yang kembar → indeks gagal dibuat → titik henti H6; kueri pencarinya = `finder`.
REQUIRED_UNIQUE_INDEXES += [
    {"collection": "ai_action_proposals", "name": "uq_pending_session",
     "label": "satu kartu tindakan asisten menunggu per percakapan", "keys": [("session_id", 1)],
     "partial": {"status": "pending", "session_id": {"$gt": ""}},
     "finder": _finder_dup("ai_action_proposals", '{status:"pending",session_id:{$gt:""}}', '"$session_id"', "$id")},
]


# KM-T1 (D7) — target per (PT, sales, jenis periode, periode) — kunci baru `sales_targets`; komponen insentif unik per
# (PT, kode); versi definisi angka unik per (PT, versi). Target lama tanpa `period_type`/`entity_id` belum ikut sampai
# `scripts/migrate_sales_targets_km_t1.py` mengisinya (data nyata = H3; kunci kembar sesudah migrasi = H6). Dua simpan
# bersamaan → satu kena DuplicateKeyError lalu diulang sebagai pembaruan (`services/incentive_targets.save_target`).
REQUIRED_UNIQUE_INDEXES += [
    {"collection": "sales_targets", "name": "uq_target_pt_sales_periode",
     "label": "satu target per PT per sales per jenis periode per periode",
     "keys": [("entity_id", 1), ("sales_id", 1), ("period_type", 1), ("period", 1)],
     "partial": {"entity_id": dict(_NONEMPTY), "sales_id": dict(_NONEMPTY), "period_type": dict(_NONEMPTY),
                 "period": dict(_NONEMPTY)},
     "finder": _finder_dup("sales_targets",
                           '{entity_id:{$type:"string",$gt:""},sales_id:{$type:"string",$gt:""},'
                           'period_type:{$type:"string",$gt:""},period:{$type:"string",$gt:""}}',
                           '{e:"$entity_id",s:"$sales_id",t:"$period_type",p:"$period"}', "$id")},
    {"collection": "incentive_components", "name": "uq_component_code", "label": "kode komponen insentif per PT",
     "keys": [("entity_id", 1), ("code", 1)], "partial": {"code": dict(_NONEMPTY)},
     "finder": _finder_dup("incentive_components", '{code:{$type:"string",$gt:""}}', '{e:"$entity_id",c:"$code"}',
                           "$id")},
    {"collection": "incentive_definitions", "name": "uq_definition_version", "label": "versi definisi angka per PT",
     "keys": [("entity_id", 1), ("version", 1)], "partial": {"entity_id": dict(_NONEMPTY)},
     "finder": _finder_dup("incentive_definitions", '{entity_id:{$type:"string",$gt:""}}',
                           '{e:"$entity_id",v:"$version"}', "$id")},
]


# CR-T2 (D7) — satu jadwal HIDUP (aktif atau lunas) per dokumen: `payment_plans` kini juga memuat jadwal tagihan mesin
# (`origin: "term"`). Indeks lama `uq_plan_active_doc` hanya menjaga status `active`; yang ini ikut `closed`. Kunci sengaja
# dibalik (`doc_id`, `doc_type`) supaya tidak berpola kunci sama dengan indeks lama. Dua kait bersamaan (konfirmasi +
# surat jalan) → satu kena DuplicateKeyError lalu memakai jadwal pemenangnya (`billing_schedule_service._buat_jadwal`).
# Data lama yang kembar (aktif + lunas) → indeks gagal dibuat → titik henti H6; kueri pencarinya = `finder`.
# Saldo piutang tersimpan (`customer_balances`): satu baris per (pelanggan, PT); koleksi baru → data lama tidak kembar.
REQUIRED_UNIQUE_INDEXES += [
    {"collection": "payment_plans", "name": "uq_plan_live_doc", "label": "satu jadwal tagihan hidup per dokumen",
     "keys": [("doc_id", 1), ("doc_type", 1)], "partial": {"status": {"$in": ["active", "closed"]}},
     "finder": _finder_dup("payment_plans", '{status:{$in:["active","closed"]}}', '{t:"$doc_type",d:"$doc_id"}',
                           "$id")},
    {"collection": "customer_balances", "name": "uq_customer_entity", "label": "satu saldo piutang per pelanggan per PT",
     "keys": [("customer_id", 1), ("entity_id", 1)], "partial": {"customer_id": dict(_NONEMPTY)},
     "finder": _finder_dup("customer_balances", '{customer_id:{$type:"string",$gt:""}}',
                           '{c:"$customer_id",e:"$entity_id"}', "$id")},
]


# PM-T4 (D7) — satu titipan tunai per kwitansi. Id titipan sudah diturunkan dari id kwitansi (`$setOnInsert`), indeks ini
# menjamin juga titipan yang lahir dari jalur lain tidak kembar. Data kembar (tidak mungkin sebelum unit ini) → H6.
REQUIRED_UNIQUE_INDEXES += [
    {"collection": "cash_holdings", "name": "uq_holding_receipt", "label": "satu titipan tunai per kwitansi",
     "keys": [("receipt_id", 1)], "partial": {"receipt_id": dict(_NONEMPTY)},
     "finder": _finder_dup("cash_holdings", '{receipt_id:{$type:"string",$gt:""}}', '"$receipt_id"', "$id")},
]


# KM-T3 (D7) — satu (sales, komponen, periode dasar) hanya diputus sekali di lembar insentif yang masih berlaku: tiap baris
# bukan penyesuaian menulis `<sales>|<komponen>|<periode dasar>` ke `active_keys` (indeks multikunci); lembar dibatalkan
# mengosongkan daftarnya (tidak ikut indeks). Dua lembar bersamaan dengan baris yang sama → satu kena DuplicateKeyError →
# 409 (`services/incentive_sheet_service._simpan`/`create_sheet`). Koleksi baru → data lama tidak kembar.
REQUIRED_UNIQUE_INDEXES += [
    {"collection": "incentive_sheets", "name": "uq_isheet_active_key",
     "label": "satu baris lembar insentif berlaku per sales, komponen, dan periode dasar",
     "keys": [("entity_id", 1), ("active_keys", 1)], "partial": {"active_keys": dict(_NONEMPTY)},
     "finder": ('db.incentive_sheets.aggregate([{$match:{active_keys:{$type:"string",$gt:""}}},{$unwind:"$active_keys"},'
                '{$group:{_id:{e:"$entity_id",k:"$active_keys"},n:{$sum:1},nomor:{$push:"$number"}}},'
                '{$match:{n:{$gt:1}}}])')},
]

# KM-T4 (D7) — satu tagihan insentif antar-PT per (proses gaji PT penagih, PT tertagih): dua posting bersamaan →
# yang kalah membaca tagihan pemenang (`services/interco_charge_service.siapkan`). Koleksi baru → data lama tidak kembar.
REQUIRED_UNIQUE_INDEXES += [
    {"collection": "interco_charges", "name": "uq_charge_run_to",
     "label": "satu tagihan insentif antar-PT per proses gaji dan PT tertagih",
     "keys": [("source.run_id", 1), ("to_entity_id", 1)], "partial": {"source.run_id": dict(_NONEMPTY)},
     "finder": _finder_dup("interco_charges", '{"source.run_id":{$type:"string",$gt:""}}',
                           '{r:"$source.run_id",t:"$to_entity_id"}', "$number")},
]

# KA-2 — satu tarif insentif per (PT, kunci tarif): `kategori:<kategori>` · `artikel:<id>` · `varian:<id>`. `rate_key` diisi
# `bootstrap.backfill_incentive_rate_key` SEBELUM indeks dibuat (baris lama tanpa kunci tidak ikut indeks parsial).
REQUIRED_UNIQUE_INDEXES += [
    {"collection": "incentive_rates", "name": "uq_incentive_rate_key", "label": "satu tarif insentif per PT dan kunci tarif",
     "keys": [("entity_id", 1), ("rate_key", 1)], "partial": {"rate_key": dict(_NONEMPTY)},
     "finder": _finder_dup("incentive_rates", '{rate_key:{$type:"string",$gt:""}}', '{e:"$entity_id",k:"$rate_key"}',
                           "$id")},
]

# KA-6 (D7) — satu potret aturan komisi per (PT, bulan): akrual pertama membekukan, akrual/koreksi berikutnya membaca
# dokumen yang sama; dua akrual bersamaan → yang kalah membaca dokumen pemenang (`commission_rules.bekukan_periode`).
# Koleksi baru → data lama tidak kembar.
REQUIRED_UNIQUE_INDEXES += [
    {"collection": "commission_period_rules", "name": "uq_commission_period",
     "label": "satu potret aturan komisi per PT dan bulan",
     "keys": [("entity_id", 1), ("period", 1)], "partial": {"period": dict(_NONEMPTY)},
     "finder": _finder_dup("commission_period_rules", '{period:{$type:"string",$gt:""}}',
                           '{e:"$entity_id",p:"$period"}', "$id")},
]

# G5-B (putaran perbaikan 1, butir 1; tinjauan T4 Critical / I6-4) — kunci kolam uang muka (`id` = PT|pihak|jenis hutang)
# dan pemakaian uang muka (id turunan niat: potong tagihan / faktur makloon / kembali / hangus). Penulis PERTAMA tiap kolam
# dan setiap kiriman ulang pemakaian bergantung pada keunikan `id`: indeks dibuat SAAT MULAI (koleksi kosong pun), bukan
# menunggu start berikutnya sesudah koleksinya lahir (`ensure_id_indexes`). Data kembar → start ditolak (mode `enforce`)
# dengan kueri pencarinya. Bentuk = `uq_id` FIX-5 (parsial `id > ""`).
REQUIRED_UNIQUE_INDEXES += [
    {"collection": c, "name": "uq_id", "label": lbl, "keys": [("id", 1)], "partial": {"id": {"$gt": ""}},
     "finder": _finder_dup(c, '{id:{$gt:""}}', '"$id"', "$_id")}
    for c, lbl in (("uang_muka_kunci", "satu kunci kolam uang muka per PT, pihak, dan jenis hutang"),
                   ("uang_muka_pemakaian", "satu pemakaian uang muka per niat"),
                   ("uang_keluar_hari", "satu jumlah harian per pemasok"),   # PP-14
                   ("nota_debit_pemakaian", "satu pemakaian nota debit per niat"))   # PP-13
]

# BTP-5 (A1-6, ruling R13) — satu catatan saldo potongan komisi per (PT, sales, bulan): finalisasi bulan (akrual manual,
# akrual bertotal 0, posting gaji, akrual diulang) = upsert ke dokumen yang sama
# (`commission_rules.catat_saldo_potongan`). Koleksi baru → data lama tidak kembar.
REQUIRED_UNIQUE_INDEXES += [
    {"collection": "commission_carry_balances", "name": "uq_commission_carry",
     "label": "satu saldo potongan komisi per PT, sales, dan bulan",
     "keys": [("entity_id", 1), ("sales_id", 1), ("period", 1)], "partial": {"period": dict(_NONEMPTY)},
     "finder": _finder_dup("commission_carry_balances", '{period:{$type:"string",$gt:""}}',
                           '{e:"$entity_id",s:"$sales_id",p:"$period"}', "$id")},
]

# G6-A (VB-3, D7) — satu draf per templat berulang × periode (`recurring_key = "<templat>:<YYYY-MM>"`). Field baru →
# data lama tidak kembar; dua job bersamaan → yang kalah kena DuplicateKeyError lalu menganggap draf sudah lahir
# (`expense_bill_service.terbit_dari_templat`, `journal_proposal_service.draf_dari_templat`).
REQUIRED_UNIQUE_INDEXES += [
    {"collection": c, "name": "uq_recurring_key", "label": f"satu {lbl} berulang per templat per bulan",
     "keys": [("recurring_key", 1)], "partial": {"recurring_key": dict(_NONEMPTY)},
     "finder": _finder_dup(c, '{recurring_key:{$type:"string",$gt:""}}', '"$recurring_key"', "$id")}
    for c, lbl in (("vendor_bills", "draf tagihan biaya"), ("journal_proposals", "draf jurnal"))
]

# PLG-T2 (D7) — satu masa kepemilikan TERBUKA per toko: dua pindah bersamaan sudah dicegah tulisan bersyarat di
# `customers` (`customer_ownership.pindah_pengelola`); indeks ini menjaga riwayatnya juga. Koleksi baru → data lama tidak
# kembar. Filter parsial harus persis `{terbuka: True}` (dibandingkan `diff_required`).
REQUIRED_UNIQUE_INDEXES += [
    {"collection": "customer_owner_history", "name": "uq_owner_history_open",
     "label": "satu pemilik terbuka per pelanggan", "keys": [("customer_id", 1)], "partial": {"terbuka": True},
     "finder": _finder_dup("customer_owner_history", '{terbuka:true}', '"$customer_id"', "$id")},
    # PLB-T5 — satu kasus "toko tanpa belanja" terbuka per toko (tugas harian boleh jalan berkali-kali).
    {"collection": "customer_dormancy_cases", "name": "uq_dormancy_open",
     "label": "satu kasus tanpa belanja terbuka per toko", "keys": [("customer_id", 1)], "partial": {"status": "terbuka"},
     "finder": _finder_dup("customer_dormancy_cases", '{status:"terbuka"}', '"$customer_id"', "$id")},
    # PLB-T8 — satu permintaan pegang `diajukan` per toko lepas (dua sales berlomba: yang kalah 409 PERMINTAAN_PEGANG_ADA).
    {"collection": "customer_claim_requests", "name": "uq_claim_open",
     "label": "satu permintaan pegang terbuka per toko", "keys": [("customer_id", 1)], "partial": {"status": "diajukan"},
     "finder": _finder_dup("customer_claim_requests", '{status:"diajukan"}', '"$customer_id"', "$id")},
]

# BSK (Barang BS, spec §15) — satu dokumen penurunan nilai per (roll × kejadian): `id` turunan `bs_nilai.id_penurunan`;
# kirim ulang / klik ganda = upsert ke dokumen yang sama. Koleksi baru → data lama tidak kembar. Bentuk `uq_id` FIX-5.
REQUIRED_UNIQUE_INDEXES += [
    {"collection": "bs_penurunan_nilai", "name": "uq_bpn_id", "label": "satu penurunan nilai BS per roll dan kejadian",
     "keys": [("id", 1)], "partial": {"id": {"$gt": ""}},
     "finder": _finder_dup("bs_penurunan_nilai", '{id:{$gt:""}}', '"$id"', "$_id")},
    # GUDANG-1 — satu isian harga pokok per kunci kirim dan kelompok (`harga_pokok_roll.isi`): kirim ulang jatuh ke dokumen yang sama.
    {"collection": "pengisian_harga_pokok", "name": "uq_ihp_id", "label": "satu isian harga pokok per kunci kirim",
     "keys": [("id", 1)], "partial": {"id": {"$gt": ""}},
     "finder": _finder_dup("pengisian_harga_pokok", '{id:{$gt:""}}', '"$id"', "$_id")},
    # BSK-T10 (spec §15) — satu pengajuan penghapusan BS per `kunci` (`id = hbs_{kunci}`: kirim ulang / klik ganda jatuh
    # ke dokumen yang sama) dan nomor HBS- unik per PT. Koleksi baru → data lama tidak kembar.
    {"collection": "bs_penghapusan", "name": "uq_hbs_id", "label": "satu pengajuan penghapusan BS per kunci kirim",
     "keys": [("id", 1)], "partial": {"id": {"$gt": ""}},
     "finder": _finder_dup("bs_penghapusan", '{id:{$gt:""}}', '"$id"', "$_id")},
    {"collection": "bs_penghapusan", "name": "uq_hbs_number", "label": "nomor penghapusan BS per PT",
     "keys": [("entity_id", 1), ("number", 1)], "partial": {"number": dict(_NONEMPTY)},
     "finder": _finder_dup("bs_penghapusan", '{number:{$type:"string",$gt:""}}', '{e:"$entity_id",n:"$number"}',
                           "$id")},
]

# BSK (spec §15) — indeks non-unik bernama tetap untuk Barang BS (bukan nama `kn_…` otomatis): `collection`, `name`,
# `keys`, `partial` (opsional). Dibuat `ensure_performance_indexes` (idempoten, non-fatal, online).
BSK_INDEXES: List[Dict[str, Any]] = [
    {"collection": "pengisian_harga_pokok", "name": "ix_ihp_pt", "keys": [("entity_id", A), ("status", A), ("created_at", -1)]},
    {"collection": "bs_penurunan_nilai", "name": "ix_bpn_status", "keys": [("entity_id", A), ("gl_status", A)]},
    # BSK-T3 — Stok BS (basis daftar) dan karung per SPK / asal.
    {"collection": "inventory_rolls", "name": "ix_bs_stok",
     "keys": [("owner_entity_id", A), ("grade", A), ("status", A)]},
    {"collection": "inventory_rolls", "name": "ix_bs_asal_ref", "keys": [("bs_asal.ref_id", A)],
     "partial": {"bs_asal.ref_id": {"$exists": True}}},
    # BSK-T10 — daftar Penghapusan BS (saringan status, terbaru dulu) dan antrean `bs_hapus`.
    {"collection": "bs_penghapusan", "name": "ix_hbs_status",
     "keys": [("entity_id", A), ("status", A), ("created_at", A)]},
    # G7-T — proses terhenti (penyapu tiap 10 menit, panel Posting Gagal), kunci kirim ulangnya, dan potongan roll yang
    # belum lahir (hanya roll yang sedang dibelah masuk indeks).
    {"collection": "niat_transaksi", "name": "ix_niat_status", "keys": [("gl_status", A), ("updated_at", A)]},
    {"collection": "niat_transaksi", "name": "ix_niat_pesanan", "keys": [("isi.order_id", A), ("gl_status", A)], "partial": {"isi.order_id": {"$gt": ""}}},   # PP-03, dibaca setiap pesanan dikunci
    {"collection": "niat_transaksi", "name": "ix_niat_dokumen", "keys": [("doc_id", A), ("gl_status", A)]},      # ALUR-KIRIM, bawaan dan penerimaan yang terhenti
    {"collection": "niat_transaksi", "name": "ix_niat_truk", "keys": [("isi.order_ids", A), ("gl_status", A)], "partial": {"isi.order_ids": {"$gt": ""}}},      # ALUR-KIRIM, truk yang terhenti
    {"collection": "warehouse_transfers", "name": "ix_bawaan_pesanan", "keys": [("sales_order_id", A), ("jenis", A)], "partial": {"jenis": "bawa_transit"}},
    {"collection": "warehouse_transfers", "name": "ix_bawaan_gudang", "keys": [("jenis", A), ("status", A), ("created_at", D)], "partial": {"jenis": "bawa_transit"}},
    {"collection": "niat_transaksi", "name": "ix_niat_kunci", "keys": [("kunci", A)], "partial": {"kunci": {"$gt": ""}}},
    {"collection": "inventory_rolls", "name": "ix_belah_tertunda", "keys": [("belah_tertunda.at", A)],
     "partial": {"belah_tertunda.at": {"$exists": True}}},
    # STOK-1 — layar Stok membaca roll yang keadaannya khusus saja (`keadaan_roll._cabang_khusus`): satu cabang satu indeks. Parsial, jadi roll biasa
    # (grade A, tidak dipotong, tidak ditahan) tidak masuk dan mencatat roll tidak bertambah berat. Cabang lainnya sudah berindeks.
    {"collection": "inventory_rolls", "name": "ix_stok_mutu", "keys": [("product_id", A), ("grade", A)], "partial": {"grade": {"$gt": "A"}}},
    {"collection": "inventory_rolls", "name": "ix_stok_dipotong", "keys": [("length_reserved", A)], "partial": {"length_reserved": {"$gt": 0}}},
    {"collection": "inventory_rolls", "name": "ix_stok_bentuk", "keys": [("bentuk", A)], "partial": {"bentuk": {"$gt": ""}}},
    {"collection": "inventory_rolls", "name": "ix_stok_ditahan", "keys": [("inspection.hold.held", A)], "partial": {"inspection.hold.held": True}},
    {"collection": "inventory_rolls", "name": "ix_stok_tahanan", "keys": [("tahanan_aktif.0", A)], "partial": {"tahanan_aktif.0": {"$exists": True}}},
    {"collection": "inventory_rolls", "name": "ix_stok_tunggu_qc", "keys": [("qc_hold_pending.reason", A)], "partial": {"qc_hold_pending.reason": {"$exists": True}}},
    # G5-B — pesanan yang menunggu satu barang, dan yang dijanjikan satu kedatangan: dibaca di setiap pencadangan roll
    # (`hak_roll`) dan setiap kali pasokannya berubah. Hanya pesanan yang masih kurang masuk indeks.
    {"collection": "sales_orders", "name": "ix_kurang_barang", "keys": [("backorders.product_id", A), ("entity_id", A)],
     "partial": {"has_backorder": True}},
    {"collection": "sales_orders", "name": "ix_kurang_kedatangan", "keys": [("backorders.kedatangan.doc_id", A)],
     "partial": {"has_backorder": True}},
]


# Review A–D I-3 (20 Des 2026) — jalur cetak label RFID: cek antrean/bukti chip per tag & roll (`rfid_print_plan`),
# baris pendaftaran per tag, dan roll per dokumen (tombol "Cetak label RFID" di PO/penerimaan/sesi/potong). Belum ada
# indeks dengan kunci ini (diperiksa: `INDEX_SPECS.inventory_rolls`, `ROLL_REF_FIELDS`, indeks modul pendaftaran).
# Rujukan roll parsial `$gt ""` (pola `ROLL_REF_FIELDS`): hanya roll yang punya rujukan itu masuk indeks.
_REF = {"$gt": ""}
RFID_AB_INDEXES: List[Dict[str, Any]] = [
    {"collection": "rfid_print_jobs", "name": "ix_rfidab_items_tag", "keys": [("items.tag_id", A)]},
    {"collection": "rfid_print_jobs", "name": "ix_rfidab_items_roll", "keys": [("items.roll_id", A)]},
    {"collection": "initial_registration_lines", "name": "ix_rfidab_reg_tag", "keys": [("result.tag_id", A)],
     "partial": {"result.tag_id": {"$type": "string"}}},
    {"collection": "inventory_rolls", "name": "ix_rfidab_po", "keys": [("po_id", A)], "partial": {"po_id": _REF}},
    {"collection": "inventory_rolls", "name": "ix_rfidab_grn_task", "keys": [("grn_task_id", A)],
     "partial": {"grn_task_id": _REF}},
    {"collection": "inventory_rolls", "name": "ix_rfidab_inbound_task", "keys": [("inbound_task_id", A)],
     "partial": {"inbound_task_id": _REF}},
    {"collection": "inventory_rolls", "name": "ix_rfidab_qc_task", "keys": [("qc_task_id", A)],
     "partial": {"qc_task_id": _REF}},
    {"collection": "inventory_rolls", "name": "ix_rfidab_reg_session", "keys": [("registration.session_id", A)],
     "partial": {"registration.session_id": _REF}},
    # PP-05 — memindai roll (opname, `find_roll`) mencari id, nomor, atau EPC-nya: tanpa indeks ini setiap pindaian membaca seluruh roll
    {"collection": "inventory_rolls", "name": "ix_rfidab_epc", "keys": [("rfid_epc", A)], "partial": {"rfid_epc": _REF}},
    {"collection": "inventory_rolls", "name": "ix_rfidab_parent_roll", "keys": [("parent_roll_id", A)],
     "partial": {"parent_roll_id": _REF}},
    # Review ulang I-3/N-2/N-4 — daftar "tag belum dicetak" (penanda positif `label_pending`, dipasang `encode_tag`),
    # pesanan tag job cetak (sapuan pesanan basi & pelepasan per job), batch terakhir per handheld (`find_one` per
    # perangkat berhenti di dokumen pertama; `scope` ada di kunci).
    {"collection": "rfid_tags", "name": "ix_rfidab_label_pending",
     "keys": [("owner_entity_id", A), ("warehouse_id", A), ("encoded_at", A)], "partial": {"label_pending": True}},
    {"collection": "rfid_tags", "name": "ix_rfidab_print_job", "keys": [("print_job_id", A)],
     "partial": {"print_job_id": {"$type": "string"}}},
    # review N2-3 — sapuan pesanan basi `release_stale_reservations`: kunci `print_reserved_at` (rentang + urut) hanya
    # untuk tag berpesanan
    {"collection": "rfid_tags", "name": "ix_rfidab_reserved_at", "keys": [("print_reserved_at", A)],
     "partial": {"print_job_id": {"$type": "string"}}},
    {"collection": "handheld_requests", "name": "ix_rfidab_hh_batch",
     "keys": [("device_id", A), ("scope", A), ("created_at", D)]},
]

# ADAPTASI P1a (spec 2026-12-20 mode adaptasi inventory §6.2) — Barang Masuk Manual (`manual_receipts`, `BMM-`): daftar per
# PT/status/tanggal dan nomor UNIK (koleksi baru → data lama tidak kembar); `id` unik lewat `ensure_id_indexes` (dibuka per
# id di setiap aksi). Roll per dokumen memakai indeks rujukan roll `acquired.ref_id` yang sudah ada (`ROLL_REF_FIELDS`).
ID_INDEX_COLLECTIONS_MORE.append("manual_receipts")
ID_INDEX_COLLECTIONS_MORE.append("manual_issues")   # ADAPTASI P1b — Barang Keluar Manual (`BKL-`)
ADP_INDEXES: List[Dict[str, Any]] = [
    {"collection": "manual_receipts", "name": "ix_adp_bmm_status",
     "keys": [("entity_id", A), ("status", A), ("date", D)]},
    {"collection": "manual_receipts", "name": "ix_adp_bmm_number", "keys": [("number", A)], "unique": True,
     "partial": {"number": {"$type": "string", "$gt": ""}}},
    # ADAPTASI P1b — Barang Keluar Manual (`manual_issues`, `BKL-`; awalan nama indeks mengikuti nomornya).
    {"collection": "manual_issues", "name": "ix_adp_bkl_status",
     "keys": [("entity_id", A), ("status", A), ("date", D)]},
    {"collection": "manual_issues", "name": "ix_adp_bkl_number", "keys": [("number", A)], "unique": True,
     "partial": {"number": {"$type": "string", "$gt": ""}}},
    # ADAPTASI P2 — penyaring periode Laporan Mutasi / Kartu Stok / Pusat Export (`movement_report_service.saring_periode`):
    # cabang `book_date` (tanggal buku WIB) per PT. Belum ada index ber-`book_date` (diperiksa: `INDEX_SPECS`, indeks bernama).
    {"collection": "inventory_movements", "name": "ix_adp_mov_book", "keys": [("owner_entity_id", A), ("book_date", A)]},
    # G1-I — mutasi mode adaptasi per PT (`adaptasi_service.saldo_awal_pertama`, penjelas selisih persediaan).
    {"collection": "inventory_movements", "name": "ix_g1i_mov_adaptasi",
     "keys": [("owner_entity_id", A), ("timestamp", A)], "partial": {"adaptasi": True}},
]


# KODE (kode produk baru §5.1) — kode singkat pembentuk kode artikel `KF-WV26000001-L-ABC` unik per master. Parsial: hanya
# string tak kosong (master yang belum diisi tetap sah). Data lama kembar → indeks gagal tercatat di log, start tidak mati.
KODE_INDEXES: List[Dict[str, Any]] = [
    {"collection": "business_entities", "name": "uq_kode_produk", "keys": [("kode_produk", A)], "unique": True,
     "partial": {"kode_produk": {"$type": "string", "$gt": ""}}},
    {"collection": "product_categories", "name": "uq_kode2", "keys": [("kode2", A)], "unique": True,
     "partial": {"kode2": {"$type": "string", "$gt": ""}}},
    # P-10 — kode singkat pemasok unik PER IDENTITAS (salinan pemasok grup satu PT mitra berkode SAMA): keunikan lewat klaim
    # `klaim_kode_pemasok` (`_id` = kode, `kode_produk_service.klaim_kode_pemasok`). Indeks unik lama per baris
    # `uq_kode_singkat` dibuang migrasi start (`migrasi_kode_pemasok_grup`); indeks ini hanya untuk pencarian.
    {"collection": "suppliers", "name": "ix_kode_singkat", "keys": [("kode_singkat", A)],
     "partial": {"kode_singkat": {"$type": "string", "$gt": ""}}},
    # Task 4 — kode lama produk yang diganti kodenya (alat ganti kode, disimpan HURUF BESAR): satu kode lama hanya milik
    # satu produk (multikey; parsial = hanya larik berisi teks, produk tanpa kode lama / larik kosong tidak diindeks).
    {"collection": "products", "name": "uq_kode_lama", "keys": [("kode_lama", A)], "unique": True,
     "partial": {"kode_lama": {"$type": "string", "$gt": ""}}},
    # Task 4 — roll yang labelnya masih mencetak kode lama (daftar "Cetak & Verifikasi", `print_state: kode_berubah`).
    {"collection": "inventory_rolls", "name": "ix_kode_label_cetak_ulang", "keys": [("label_cetak_ulang.kode_baru", A)],
     "partial": {"label_cetak_ulang.kode_baru": {"$type": "string"}}},
]


async def _ensure_named_indexes(specs: List[Dict[str, Any]]) -> int:
    """Indeks bernama tetap (latar, idempoten): nama yang sudah ada dilewati; galat hanya dicatat. `unique: True` (ADAPTASI)
    = indeks unik (gagal karena data kembar → tercatat di log, startup tidak mati — pola `UNIQUE_DOC_NUMBER_FIELDS`)."""
    dibuat = 0
    for it in specs:
        coll = db[it["collection"]]
        try:
            if it["name"] in await coll.index_information():
                continue
            kw: Dict[str, Any] = {"partialFilterExpression": it["partial"]} if it.get("partial") else {}
            if it.get("unique"):
                kw["unique"] = True
            await coll.create_index(list(it["keys"]), name=it["name"], background=True, **kw)
            dibuat += 1
        except Exception as exc:  # noqa: BLE001
            logger.warning("[indexes] %s.%s gagal: %s", it["collection"], it["name"], exc)
    return dibuat


async def _ensure_bsk_indexes() -> int:
    dibuat = 0
    for it in BSK_INDEXES:
        try:
            kw = {"partialFilterExpression": it["partial"]} if it.get("partial") else {}
            await db[it["collection"]].create_index(list(it["keys"]), name=it["name"], background=True, **kw)
            dibuat += 1
        except Exception as exc:  # noqa: BLE001
            logger.warning("[indexes] %s.%s gagal: %s", it["collection"], it["name"], exc)
    return dibuat

# RQC-T4 (spec §6.2) — satu nilai dalam perjalanan per (retur, roll, penyelesaian): langkah stok penyelesaian per roll yang
# diulang ("Lengkapi") tidak menggandakan baris transit (id turunan + indeks ini). Koleksi baru → data lama tidak kembar.
REQUIRED_UNIQUE_INDEXES += [
    {"collection": "return_transit_values", "name": "uq_transit_roll_settlement",
     "label": "satu nilai dalam perjalanan per retur, roll, dan penyelesaian",
     "keys": [("return_id", 1), ("roll_id", 1), ("settlement_id", 1)], "partial": {"return_id": dict(_NONEMPTY)},
     "finder": _finder_dup("return_transit_values", '{return_id:{$type:"string",$gt:""}}',
                           '{r:"$return_id",o:"$roll_id",s:"$settlement_id"}', "$id")},
]
# RQC-T8 (spec §6.2) — satu nasib barang per (retur, roll) (dua penerap bersamaan tidak menulis dua nasib) dan satu temuan
# pelanggan per (retur, roll). Koleksi baru → data lama tidak kembar.
REQUIRED_UNIQUE_INDEXES += [
    {"collection": c, "name": n, "label": lbl, "keys": [("return_id", 1), ("roll_id", 1)],
     "partial": {"return_id": dict(_NONEMPTY)},
     "finder": _finder_dup(c, '{return_id:{$type:"string",$gt:""}}', '{r:"$return_id",o:"$roll_id"}', "$id")}
    for c, n, lbl in (("return_roll_fates", "uq_fate_return_roll", "satu nasib barang per retur dan roll"),
                      ("customer_return_findings", "uq_finding_return_roll", "satu temuan pelanggan per retur dan roll"))
]
# RQC-T9 (spec §6.2) — satu draf klaim AKTIF per (retur, jenis pihak, pihak): nasib dua roll pihak yang sama masuk satu
# draf; diteruskan/dibatalkan → `aktif=False` (draf baru boleh lahir). Koleksi baru → data lama tidak kembar.
REQUIRED_UNIQUE_INDEXES += [
    {"collection": "return_supplier_claims", "name": "uq_claim_return_party",
     "label": "satu draf klaim aktif per retur dan pihak",
     "keys": [("return_id", 1), ("party_type", 1), ("party_id", 1)], "partial": {"aktif": True},
     "finder": _finder_dup("return_supplier_claims", '{aktif:true}', '{r:"$return_id",t:"$party_type",p:"$party_id"}')},
]


class RequiredIndexError(RuntimeError):
    """Indeks unik wajib tidak terpasang — aplikasi tidak dijalankan (mode `enforce`)."""


def required_index_mode() -> str:
    return "warn" if (os.environ.get("KN_REQUIRED_INDEX_MODE") or "").strip().lower() == "warn" else "enforce"


def is_duplicate_on(exc: BaseException, *fields: str) -> bool:
    """`DuplicateKeyError` dari indeks yang memuat semua `fields` (dibaca dari `details["keyPattern"]`)."""
    from pymongo.errors import DuplicateKeyError
    if not isinstance(exc, DuplicateKeyError):
        return False
    kp = (getattr(exc, "details", None) or {}).get("keyPattern") or {}
    return all(f in kp for f in fields)


async def ensure_required_indexes() -> List[Dict[str, Any]]:
    """Buat tiap indeks wajib (idempoten). Mengembalikan butir yang GAGAL dibuat beserta teks galatnya."""
    failed: List[Dict[str, Any]] = []
    for it in REQUIRED_UNIQUE_INDEXES:
        try:
            await db[it["collection"]].create_index(
                list(it["keys"]), name=it["name"], unique=True, partialFilterExpression=it["partial"])
        except Exception as exc:  # noqa: BLE001 — dilaporkan lewat diff/assert
            failed.append({**it, "error": str(exc)[:300]})
    return failed


def _plain(v: Any) -> Any:
    if isinstance(v, dict) or hasattr(v, "items"):
        return {str(k): _plain(x) for k, x in dict(v).items()}
    if isinstance(v, (list, tuple)):
        return [_plain(x) for x in v]
    if isinstance(v, float) and v.is_integer():
        return int(v)
    return v


def _keys(key: Any) -> List[Tuple[str, int]]:
    return [(str(k), int(d)) for k, d in (key or [])]


def diff_required(index_info_by_collection: Dict[str, Dict]) -> List[Dict[str, Any]]:
    """Fungsi murni: bandingkan `index_information()` per koleksi dengan daftar wajib.

    Tiap selisih: koleksi, nama, label, `problem` (`tidak ada` | `tidak unik` | `kunci berbeda` |
    `ekspresi parsial berbeda`), dan `finder` (kueri pencari data kembar)."""
    out: List[Dict[str, Any]] = []
    for it in REQUIRED_UNIQUE_INDEXES:
        info = (index_info_by_collection.get(it["collection"]) or {}).get(it["name"])
        if not info:
            problem = "tidak ada"
        elif not info.get("unique"):
            problem = "tidak unik"
        elif _keys(info.get("key")) != _keys(it["keys"]):
            problem = "kunci berbeda"
        elif json.dumps(_plain(info.get("partialFilterExpression") or {}), sort_keys=True) != \
                json.dumps(_plain(it["partial"]), sort_keys=True):
            problem = "ekspresi parsial berbeda"
        else:
            continue
        out.append({"collection": it["collection"], "name": it["name"], "label": it["label"],
                    "problem": problem, "finder": it["finder"]})
    return out


def required_index_message(diffs: List[Dict[str, Any]]) -> str:
    lines = ["INDEKS WAJIB BELUM TERPASANG — aplikasi tidak dijalankan."]
    for d in diffs:
        lines.append(f"- {d['collection']}.{d['name']} ({d['label']}): {d['problem']}")
        lines.append(f"  Cari data kembar: {d['finder']}")
    lines.append("Jangan menghapus atau menggabung data sendiri. Serahkan hasil kueri kepada pemilik data.")
    return "\n".join(lines)


async def required_index_diffs() -> List[Dict[str, Any]]:
    """`ensure` lalu `diff`; butir yang tidak ada karena gagal dibuat membawa teks galatnya."""
    failed = {(f["collection"], f["name"]): f["error"] for f in await ensure_required_indexes()}
    info: Dict[str, Dict] = {}
    for coll in sorted({it["collection"] for it in REQUIRED_UNIQUE_INDEXES}):
        try:
            info[coll] = await db[coll].index_information()
        except Exception:  # noqa: BLE001 — koleksi belum ada
            info[coll] = {}
    diffs = diff_required(info)
    for d in diffs:
        err = failed.get((d["collection"], d["name"]))
        if err and d["problem"] == "tidak ada":
            d["problem"] = f"gagal dibuat: {err}"
    return diffs


async def assert_required_indexes() -> None:
    """Dipanggil `run_bootstrap` DI LUAR try/except: mode `enforce` → `RequiredIndexError` (lifespan gagal, server tidak
    menerima permintaan); mode `warn` → galat di log, lanjut."""
    diffs = await required_index_diffs()
    if not diffs:
        return
    msg = required_index_message(diffs)
    print(msg, file=sys.stderr, flush=True)
    if required_index_mode() == "warn":
        logger.error(msg)
        return
    raise RequiredIndexError(msg)


# GRG (greige keluar per yard, spec §7.1/§11) — daftar kirim bahan makloon `makloon_issue_plans`. Ketiga struktur dibaca
# SAAT JALAN (`ensure_performance_indexes`, `ensure_id_indexes`, `ensure_required_indexes`/`diff_required`), jadi blok di
# akhir berkas ikut terpasang. Indeks unik wajib: satu daftar AKTIF per (SPK, langkah) — field `aktif` dihapus saat daftar
# `issued`/`cancelled`. Koleksi baru → data lama tidak kembar; filter parsial harus persis `{aktif: True}`.
INDEX_SPECS["makloon_issue_plans"] = [[("entity_id", A), ("status", A), ("warehouse_id", A)],
                                      [("mko_id", A), ("step_seq", A)]]
ID_INDEX_COLLECTIONS_MORE.append("makloon_issue_plans")
REQUIRED_UNIQUE_INDEXES += [
    {"collection": "makloon_issue_plans", "name": "uq_mip_active", "label": "satu daftar kirim aktif per langkah SPK",
     "keys": [("mko_id", 1), ("step_seq", 1)], "partial": {"aktif": True},
     "finder": _finder_dup("makloon_issue_plans", '{aktif:true}', '{m:"$mko_id",s:"$step_seq"}', "$id")},
]
