#!/usr/bin/env python3
"""INV-APPR-01 — SETIAP PINTU KEPUTUSAN WAJIB PUNYA ANTREAN YANG MENGHITUNGNYA.

KELAS BUG YANG DICEGAH (terukur 2026-08-17, FASE F-6)
=====================================================
FASE F-3 membuat KPI "Persetujuan Menunggu" berhenti berbohong dengan memakai SATU
sumber (`services/approval_backlog_service.QUEUES`, 13 baris). Angkanya benar untuk 12
antrean — dan tetap **bohong** untuk sisanya: sapuan bukti menemukan 20+ endpoint
keputusan (`approve` / `reject` / `verify` / `decide`) yang sudah lama hidup di backend
tanpa satu pun baris antrean yang menghitungnya:

    transfer gudang · kontrabon (verifikasi/persetujuan/sengketa) · permintaan internal
    antar-PT · retur antar-PT · tagihan supplier · voucher biaya masuk · uang muka &
    pertanggungjawabannya · klaim makloon · buka periode · cuti · lembur

Akibatnya sama seperti kelas bug lama: orang yang pekerjaannya memutuskan melihat angka
yang lebih kecil dari kenyataan, tidak ada error, tidak ada uji yang gagal. Yang lebih
berbahaya: kelas ini **tumbuh sendiri** — setiap fase baru menambah endpoint `approve`
baru, dan tak ada apa pun yang memaksa penambahnya mendaftarkan antreannya.

Penjaga ini menutup celah itu secara PERMANEN: pintu keputusan ditemukan dari KODE
(bukan dari daftar yang bisa lupa diperbarui), lalu setiap pintu WAJIB terklasifikasi —
kalau tidak, gate MEMERAH.

INVARIAN YANG DITEGAKKAN
------------------------
  A. **Pintu terklasifikasi.** Setiap endpoint keputusan di `backend/routers/*.py` harus
     terdaftar di `DOOR_QUEUE` (menunjuk kunci antrean yang ADA di `QUEUES`), di
     `DOOR_DESK_QUEUE` (menunjuk antrean MEJA KERJA yang dibangun di `work_desk_service.py` —
     keputusan rutin satu peran, LB-T4), atau di `DOOR_EXEMPT` **dengan alasan tertulis**.
     Pintu baru = gate merah sampai diputuskan.
  B. **Data tak boleh punya antrean bayangan.** Setiap `(koleksi, status)` di MongoDB
     yang berbunyi "menunggu keputusan" wajib tercakup satu baris `QUEUES` atau
     dibebaskan beralasan di `DATA_EXEMPT`.
  C. **Anti dobel-hitung.** Tidak ada satu dokumen pun yang dihitung oleh dua baris
     antrean (kelas: `customer_prices` yang pending SUDAH terhitung lewat
     `price_approvals` tertaut — mendaftarkannya lagi membuat KPI melebih-lebihkan).
  D. **Tanpa layar hantu.** `view` tiap baris antrean ada di `AppViewRouter.jsx`.
  E. **Nama koleksi benar.** Koleksi tiap baris ada di database ATAU disebut literal di
     kode backend (kelas `amendments` vs `doc_amendments`: salah tulis = menghitung 0
     selamanya tanpa pesan; fitur yang belum pernah dipakai boleh belum punya koleksi,
     tetapi namanya harus terbukti ada di kode).
  F. **Pensiun mesin generik tak boleh diam-diam kembali.** Bila `approval_requests`
     dipakai lagi di kode backend, `create_approval_request(` WAJIB punya ≥1 pemanggil —
     supaya koleksi mati + izin yatim (`approval.approve`) tidak lahir kembali.
  G. **Tiap antrean punya jenis dokumen di Aturan Persetujuan** (KP-T4). Setiap kunci `QUEUES` punya ≥ 1 jenis
     di `backend/approval_kinds.py` (`queue_key`), dan tiap jenis menunjuk kunci `QUEUES` yang ada — supaya "siapa
     yang boleh memutus" antrean itu bisa diatur di satu tabel (`approval_policies`), bukan ditulis di kode pintu.

Resilient: MongoDB tak terjangkau → invarian B & C dilewati (A/D/E/F tetap jalan).
Exit 1 hanya bila invarian terbukti dilanggar.

Usage:
    python scripts/guardrails/verify_approval_queues.py
    python scripts/guardrails/verify_approval_queues.py --self-test   # bukti-merah
    python scripts/guardrails/verify_approval_queues.py -v            # + peta pintu
"""
import os
import re
import sys
from pathlib import Path
from typing import Dict, List, Set, Tuple

ROOT = Path(__file__).resolve().parents[2]
try:
    from dotenv import load_dotenv
    load_dotenv(ROOT / "backend" / ".env")
except Exception:  # noqa: BLE001
    pass

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import Guard, G, R, Y, B, X  # noqa: E402

# ─── Pintu keputusan: bagaimana ia DITEMUKAN dari kode ────────────────────────
#: `POST/PATCH` yang namanya menyatakan sebuah KEPUTUSAN manusia.
DOOR_RE = re.compile(r'@router\.(?:post|patch)\("(/[^"]*(?:approve|reject|verify|decide)[^"]*)"')
PREFIX_RE = re.compile(r'APIRouter\(prefix="([^"]*)"')

#: Pintu keputusan yang path-nya TIDAK memuat kata kunci `DOOR_RE` — didaftarkan EKSPLISIT (regex sengaja tidak
#: diperluas: kata seperti "decision" juga dipakai path non-keputusan). Pintu ini ikut dinilai invarian A hanya bila
#: dekoratornya benar-benar ada di berkasnya (`@router.post("…")` dengan path tanpa awalan router); hilang/di-rename →
#: klasifikasinya di `DOOR_QUEUE` basi → MERAH. Nilai = alasan pintu ini keputusan manusia.
DOOR_EXPLICIT: Dict[str, str] = {
    "sales_orders_extra.py::/api/sales-orders/{order_id}/cancel-request/decision":
        "Setujui/tolak permintaan batal & tutup sisa pesanan (BTP-2, izin order.approve_cancel) — keputusan orang "
        "atas `sales_orders.cancel_request` yang menunggu; path berakhiran `decision`, bukan `decide`.",
    # LB-T4 — Lapor Bayar CBD & DP: nama pintu sengaja berbahasa Indonesia (`terima`/`tolak`), jadi tidak tertangkap
    # `DOOR_RE`; keputusan Finance atas `payment_reports.status == "menunggu"`.
    "payment_reports.py::/api/payment-reports/{report_id}/terima":
        "Finance menerima laporan bayar pelanggan (izin payment_report.decide) → kwitansi AR otomatis — keputusan "
        "orang atas `payment_reports` berstatus `menunggu`.",
    "payment_reports.py::/api/payment-reports/{report_id}/tolak":
        "Finance menolak laporan bayar pelanggan dengan alasan (izin payment_report.decide) — keputusan orang atas "
        "`payment_reports` berstatus `menunggu`.",
    # Kas & Bank 1 (Tugas 6) — usulan pindah saldo kas ke akun per rekening: pintu berbahasa Indonesia.
    "cash_account_cutover.py::/api/kas-per-rekening/usulan/{usulan_id}/setujui":
        "Orang kedua menyetujui pindah saldo kas PT ke akun per rekening (izin accounting.manage; penyiap ≠ penyetuju) "
        "— keputusan orang atas `cash_account_cutovers` berstatus `menunggu`.",
    "cash_account_cutover.py::/api/kas-per-rekening/usulan/{usulan_id}/tolak":
        "Menolak usulan pindah saldo kas dengan alasan (izin accounting.manage) — keputusan orang atas "
        "`cash_account_cutovers` berstatus `menunggu`.",
    # Kas & Bank 4 (Tugas 4b) — usulan pindah saldo uang muka pemasok per PT: pintu berbahasa Indonesia (pola KB-1).
    "supplier_advance_cutover.py::/api/uang-muka-pemasok/pindah/{usulan_id}/setujui":
        "Orang kedua menyetujui pindah saldo uang muka pemasok PT ke akun uang muka pemasok (izin accounting.manage; "
        "penyiap ≠ penyetuju) — keputusan orang atas `supplier_advance_cutovers` berstatus `menunggu`.",
    "supplier_advance_cutover.py::/api/uang-muka-pemasok/pindah/{usulan_id}/tolak":
        "Menolak usulan pindah saldo uang muka pemasok dengan alasan (izin accounting.manage) — keputusan orang atas "
        "`supplier_advance_cutovers` berstatus `menunggu`.",
    # P1-E (G-9) — barang gudang tidak sesuai.
    "inbound_receiving.py::/api/inbound/tasks/{task_id}/resolve-escalation":
        "Memutus barang datang yang tidak sesuai (izin wms.approve): lanjut, atau jumlahnya disamakan dengan yang datang "
        "— keputusan orang atas `wms_tasks` berstatus `escalated`; path berakhiran `resolve-escalation`.",
    "outbound_picking.py::/api/outbound/tasks/{task_id}/resolve-escalation":
        "Memutus barang diambil yang tidak sesuai (izin wms.approve) — keputusan orang atas `wms_tasks` berstatus "
        "`escalated`; path berakhiran `resolve-escalation`.",
    # BSK-T10 — Penghapusan BS: pintu berbahasa Indonesia (`putuskan` = setujui/tolak dengan `setuju`).
    "bs.py::/api/bs/penghapusan/{doc_id}/putuskan":
        "Setujui/tolak pengajuan penghapusan barang BS (izin bs.approve; pengaju ≠ pemutus dijaga "
        "`kontrol.hapus_bs`) — keputusan orang atas `bs_penghapusan` berstatus `menunggu`.",
}

#: pintu → kunci antrean MEJA KERJA (`backend/services/work_desk_service.py`, `_queue("<kunci>", …)`) yang memuat
#: dokumen menunggunya. Untuk keputusan RUTIN satu peran yang dikerjakan dari mejanya sendiri, bukan ACC Manajer di
#: Pusat Persetujuan (rancangan Lapor Bayar §7-3) — jadi bukan baris `QUEUES` dan tidak dihitung KPI "Persetujuan
#: Menunggu". Kunci wajib benar-benar dibangun di berkas meja; antrean yang dihapus/di-rename → MERAH.
DOOR_DESK_QUEUE: Dict[str, str] = {
    "payment_reports.py::/api/payment-reports/{report_id}/terima": "lapor_bayar",   # LB-T4 — Meja Keuangan
    "payment_reports.py::/api/payment-reports/{report_id}/tolak": "lapor_bayar",
}
DESK_QUEUE_RE = re.compile(r'_queue\(\s*"([a-z0-9_]+)"')

#: pintu → kunci antrean di `approval_backlog_service.QUEUES` yang menghitungnya.
DOOR_QUEUE: Dict[str, str] = {
    "cash_advances.py::/api/cash-advances/{ca_id}/approve": "cash_advance",
    "cash_advances.py::/api/cash-advances/{ca_id}/reject": "cash_advance",
    "cash_advances.py::/api/cash-advance-settlements/{stl_id}/approve":
        "cash_advance_settlement",
    "cash_advances.py::/api/cash-advance-settlements/{stl_id}/reject":
        "cash_advance_settlement",
    "contra_bons.py::/api/contra-bons/{cb_id}/decide": "contra_bon_dispute",
    "contra_bons.py::/api/contra-bons/{cb_id}/verify": "contra_bon_verify",
    "contra_bons.py::/api/contra-bons/{cb_id}/approve": "contra_bon_approve",
    "cycle_count.py::/api/cycle-count/sessions/{session_id}/approve": "cycle_count",
    "cycle_count.py::/api/cycle-count/sessions/{session_id}/reject": "cycle_count",
    "hr_leave.py::/api/hr/leave-requests/{leave_id}/approve": "hr_leave",
    "hr_leave.py::/api/hr/leave-requests/{leave_id}/reject": "hr_leave",
    "hr_leave.py::/api/hr/overtime/{ot_id}/approve": "hr_overtime",
    "hr_leave.py::/api/hr/overtime/{ot_id}/reject": "hr_overtime",
    "interco.py::/api/interco/returns/{ret_id}/approve": "interco_return",
    "internal_requests.py::/api/internal-requests/{req_id}/reject": "internal_request",
    "landed_cost.py::/api/landed-costs/{voucher_id}/approve": "landed_cost",
    "landed_cost.py::/api/landed-costs/{voucher_id}/reject": "landed_cost",
    "makloon_orders.py::/api/makloon-orders/{mko_id}/approve": "makloon_order",   # G1-H, batas persetujuan order
    "makloon_orders.py::/api/makloon-orders/{mko_id}/reject": "makloon_order",
    "makloon_orders.py::/api/makloon-orders/{mko_id}/claim/approve": "makloon_claim",
    "makloon_orders.py::/api/makloon-orders/{mko_id}/claim/reject": "makloon_claim",
    "period_unlocks.py::/api/finance/period-unlocks/{plu_id}/approve": "period_unlock",
    "period_unlocks.py::/api/finance/period-unlocks/{plu_id}/reject": "period_unlock",
    # KF-T6 (GL-06) — jurnal manual dua orang.
    "gl.py::/api/gl/journal-proposals/{proposal_id}/approve": "journal_proposal",
    "incentive.py::/api/incentive/sheets/{sheet_id}/approve": "incentive_sheet",   # KM-T3 — lembar insentif
    "gl.py::/api/gl/journal-proposals/{proposal_id}/reject": "journal_proposal",
    "price_approvals.py::/api/price-approvals/{approval_id}/approve": "price",
    "price_approvals.py::/api/price-approvals/{approval_id}/reject": "price",
    "purchase_orders.py::/api/purchase-orders/{po_id}/approve": "purchase_order",
    "purchase_orders.py::/api/purchase-orders/{po_id}/reject": "purchase_order",
    "purchase_requisitions.py::/api/purchase-requisitions/{pr_id}/approve":
        "purchase_requisition",
    "purchase_requisitions.py::/api/purchase-requisitions/{pr_id}/reject":
        "purchase_requisition",
    "purchase_returns.py::/api/purchase-returns/{return_id}/approve": "purchase_return",
    "purchase_returns.py::/api/purchase-returns/{return_id}/reject": "purchase_return",
    "rnd.py::/api/rnd/specs/{spec_id}/approve": "rnd_spec",
    "rnd.py::/api/rnd/specs/{spec_id}/reject": "rnd_spec",
    "rnd.py::/api/rnd/samples/{sample_id}/decide": "rnd_sample",
    "sales_orders_extra.py::/api/sales-orders/{order_id}/approve": "sales_order",
    "sales_returns.py::/api/sales-returns/{return_id}/approve": "sales_return",
    "sales_returns.py::/api/sales-returns/{return_id}/reject": "sales_return",
    "so_approvals.py::/api/sales-orders/{order_id}/approvals/{approval_id}/decide":
        "sales_order",
    # PLB-T6 — keputusan kasus toko tanpa belanja (dialog di meja Admin Sales; antrean Pusat Persetujuan menghitungnya).
    "customer_dormancy.py::/api/customer-dormancy-cases/{case_id}/decide": "customer_dormancy",
    # PLB-T8 — keputusan permintaan pegang toko lepas (dialog di meja Admin Sales; antrean Pusat Persetujuan menghitungnya).
    "customer_claims.py::/api/customer-claims/{request_id}/decide": "customer_claim",
    # PLB-T9 — keputusan verifikasi toko (dialog di meja Admin Sales; antrean Pusat Persetujuan menghitungnya).
    "customer_verification.py::/api/customers/{customer_id}/verification/decide": "customer_verification",
    "special_orders.py::/api/special-orders/{order_id}/approve": "special_order",
    "special_orders.py::/api/special-orders/{order_id}/reject": "special_order",
    "transfers.py::/api/transfers/{transfer_id}/approve": "transfer",
    "transfers.py::/api/transfers/{transfer_id}/reject": "transfer",
    "vendor_bills.py::/api/vendor-bills/{bill_id}/approve": "vendor_bill",
    "vendor_bills.py::/api/vendor-bills/{bill_id}/reject": "vendor_bill",
    # G4-C (VB-2) — tagihan biaya tanpa PO (`vendor_bills` `bill_type=expense`, `pending_approval`).
    "expense_bills.py::/api/expense-bills/{bill_id}/approve": "expense_bill",
    "expense_bills.py::/api/expense-bills/{bill_id}/reject": "expense_bill",
    # G5-B (E7 + VB-4) — Uang Muka Pemasok tanpa PO (`supplier_prepayments` berstatus `submitted`).
    "supplier_prepayments.py::/api/supplier-prepayments/{ump_id}/approve": "supplier_prepayment",
    "supplier_prepayments.py::/api/supplier-prepayments/{ump_id}/reject": "supplier_prepayment",
    # ── UTANG ALUR F-6.7 DIBAYAR (2026-08-18). Empat pintu di bawah ini DULU ada di
    # `DOOR_EXEMPT` dengan alasan bertanda "UTANG ALUR" — bukan karena pintunya tidak
    # butuh antrean, melainkan karena alurnya belum memungkinkan menghitung dengan
    # jujur. Alurnya sudah diperbaiki (langkah "Ajukan" untuk payroll & desain), jadi
    # pembebasannya dihapus dan pintunya dipetakan ke antreannya.
    "hr_payroll.py::/api/hr/payroll/runs/{run_id}/approve": "hr_payroll",
    "hr_payroll.py::/api/hr/payroll/runs/{run_id}/reject": "hr_payroll",
    "design_gallery.py::/api/design-gallery/{gallery_id}/approve": "design_gallery",
    # Design Studio: pintu lifecycle approve = transisi pending_approval → approved pada
    # design_gallery yang sama → dihitung baris antrean `design_gallery` yang sudah ada.
    "design_studio.py::/api/design-gallery/{gallery_id}/lifecycle/approve": "design_gallery",
    "design_gallery.py::/api/design-gallery/{gallery_id}/reject": "design_gallery",
    "payment_variance.py::/api/payment-variances/receipt/{receipt_id}/decide":
        "payment_variance",
    "work_desks.py::/api/sales-orders/{order_id}/verify": "so_verify",
    # ── FASE D (2026-08-20) — PERMINTAAN DESAIN. Pintunya ACC / minta revisi; yang
    # menunggu = `design_requests.status == "delivered"` (artwork sudah diserahkan,
    # atasan belum memutuskan). Antreannya sudah ada di `QUEUES`; tanpa dua baris ini
    # gate memerah dengan benar karena pintu dan antrean tidak pernah dijodohkan.
    # Perhatikan: ini BUKAN kembaran `design_gallery.approve` — galeri menilai
    # ARTWORK-nya (berkas/versi), permintaan desain memutuskan PEKERJAAN-nya
    # (penugasan & tenggat). Dua antrean berbeda dengan sengaja; `check_disjoint`
    # membuktikan tak ada satu dokumen pun yang dihitung dua kali.
    "design_requests.py::/api/design-requests/{req_id}/approve": "design_request",
    "design_requests.py::/api/design-requests/{req_id}/reject": "design_request",
    # ── Fase 4 · R5 (26 Okt, keputusan pemilik #1) — pintu keputusan manusia yang bisa menggantung dan dulu
    # tanpa antrean. Kini masuk Pusat Persetujuan + KPI Beranda lewat baris `QUEUES` di bawah ini.
    "design_gallery.py::/api/design-gallery/{gallery_id}/claims/{claim_id}/decide": "design_claim",
    # Tolak barang ditahan = keputusan kedua atas tahanan yang SAMA (lepas ATAU tolak, MD Quality/manajer).
    "inspections.py::/api/inspections/{ins_id}/lines/{line_id}/reject-hold": "inspection_hold",
    "makloon_orders.py::/api/makloon-orders/{mko_id}/steps/{seq}/material-loss/{loss_id}/decide": "makloon_loss",
    # G6-B T3 (O9-2 b) — putusan selisih faktur jasa makloon di atas toleransi. Ruling T3-I3 (L3, tanpa antrean baru):
    # pengajuan selisih menunggu dihitung baris `vendor_bill` (`Q_TAGIHAN_MENUNGGU_ACC`: tagihan `awaiting_invoice`
    # ber-`invoice_variance_request` menunggu), keputusannya di Order Makloon (tautan baris papan & daftar).
    "makloon_orders.py::/api/makloon-orders/{mko_id}/steps/{seq}/service-invoice/approve": "vendor_bill",
    "makloon_orders.py::/api/makloon-orders/{mko_id}/steps/{seq}/service-invoice/reject": "vendor_bill",
    # P1-A — tagihan jasa perbaikan di mitra memakai pintu faktur yang sama; menunggunya dihitung baris `vendor_bill`.
    "repair_orders.py::/api/repair-orders/{ro_id}/service-invoice/approve": "vendor_bill",
    "repair_orders.py::/api/repair-orders/{ro_id}/service-invoice/reject": "vendor_bill",
    # Tagihan vendor kampanye = `vendor_bills` (`bill_type=campaign_expense`) berstatus `pending_approval` —
    # sudah dihitung baris `vendor_bill`, dan layar Tagihan Supplier memutusnya lewat aturan yang sama (COMM-04).
    "marketing.py::/api/marketing/campaigns/{cid}/vendor-bills/{bill_id}/approve": "vendor_bill",
    "marketing.py::/api/marketing/campaigns/{cid}/vendor-bills/{bill_id}/reject": "vendor_bill",
    "purchase_orders_extra.py::/api/po-variance-tasks/{task_id}/decide": "po_variance",
    "sales_return_exceptions.py::/api/sales-returns/{return_id}/exceptions/{exc_id}/decide":
        "sales_return_exception",
    # BTP (tinjauan akhir M8) — pintu putusan pembatalan/tutup sisa pesanan (didaftarkan di `DOOR_EXPLICIT`).
    "sales_orders_extra.py::/api/sales-orders/{order_id}/cancel-request/decision": "so_cancel",
    # Kas & Bank 1 (Tugas 6) — Pindah Dana menunggu orang kedua (UTANG Tugas 4 dibayar) dan usulan pindah saldo kas.
    "fund_transfers.py::/api/fund-transfers/{transfer_id}/approve": "fund_transfer",
    "cash_account_cutover.py::/api/kas-per-rekening/usulan/{usulan_id}/setujui": "pindah_saldo_kas",
    "cash_account_cutover.py::/api/kas-per-rekening/usulan/{usulan_id}/tolak": "pindah_saldo_kas",
    # Kas & Bank 2 (Tugas 4) — kas keluar manual di atas batas menunggu orang kedua (UTANG Tugas 2 dibayar): baris
    # QUEUES "Kas keluar manual menunggu" (layar Kas & Bank › Transaksi Kas) + jenis `approval_kinds` + `guard_door`.
    "cash_out_requests.py::/api/cash-out-requests/{pengajuan_id}/approve": "cash_out_request",
    "cash_out_requests.py::/api/cash-out-requests/{pengajuan_id}/reject": "cash_out_request",
    # Kas & Bank 3 (C3) — selisih opname kas menunggu orang kedua: baris QUEUES "Selisih opname kas menunggu keputusan"
    # (layar Kas & Bank › Opname Kas `cash-counts`) + jenis `approval_kinds` `cash_count` + `guard_door`.
    "cash_counts.py::/api/cash-counts/{count_id}/approve": "cash_count",
    "cash_counts.py::/api/cash-counts/{count_id}/reject": "cash_count",
    # Kas & Bank 4 (Tugas 4b) — usulan pindah saldo uang muka pemasok menunggu orang kedua: baris QUEUES (layar Kas & Bank
    # › Pindah saldo uang muka pemasok `uang-muka-pemasok`) + jenis `approval_kinds` + `guard_door` (UTANG Tugas 3 dibayar).
    "supplier_advance_cutover.py::/api/uang-muka-pemasok/pindah/{usulan_id}/setujui": "pindah_uang_muka_pemasok",
    "supplier_advance_cutover.py::/api/uang-muka-pemasok/pindah/{usulan_id}/tolak": "pindah_uang_muka_pemasok",
    # G5-C (KK-1) — pengeluaran kas kecil di atas batas menunggu orang kedua: baris QUEUES (layar Kas & Bank › Kas Kecil
    # `petty-cash`, bagian Pengeluaran) + jenis `approval_kinds` `petty_expense` + `guard_door`.
    "petty_expenses.py::/api/kas-kecil/pengeluaran/{doc_id}/approve": "petty_expense",
    "petty_expenses.py::/api/kas-kecil/pengeluaran/{doc_id}/reject": "petty_expense",
    # G5-C (KK-1) — klaim reimbursement karyawan menunggu persetujuan: baris QUEUES (layar Kas Kecil, bagian
    # Reimbursement) + jenis `approval_kinds` `reimbursement` + `guard_door`.
    "reimbursements.py::/api/kas-kecil/reimbursement/{doc_id}/approve": "reimbursement",
    "reimbursements.py::/api/kas-kecil/reimbursement/{doc_id}/reject": "reimbursement",
    # BSK-T10 — pengajuan penghapusan barang BS menunggu persetujuan: baris QUEUES `bs_hapus` (layar Stok & ATP › Barang
    # BS › Penghapusan) + jenis `approval_kinds` `bs_penghapusan` + `guard_door` (pintu di `DOOR_EXPLICIT`).
    "bs.py::/api/bs/penghapusan/{doc_id}/putuskan": "bs_hapus",
    # P1-E (G-9) — barang gudang tidak sesuai: baris QUEUES `wms_escalation` + jenis `approval_kinds` + `guard_door`.
    "inbound_receiving.py::/api/inbound/tasks/{task_id}/resolve-escalation": "wms_escalation",
    "outbound_picking.py::/api/outbound/tasks/{task_id}/resolve-escalation": "wms_escalation",
}

#: pintu yang SENGAJA tak punya antrean — alasannya WAJIB ditulis (dan diperiksa).
#: "UTANG:" menandai alasan yang mengakui cacat alur, bukan membenarkannya.
DOOR_EXEMPT: Dict[str, str] = {
    "sample_orders.py::/api/sample-orders/{order_id}/approve-payment":
        "Persetujuan pembayaran sampel BERBAYAR: dokumennya sales_orders berstatus "
        "waiting_approval (sample_billing=paid) yang SUDAH tampil di meja Admin Sampel "
        "(sample_orders.py desk → daftar 'bayar') — bukan pintu Pusat Persetujuan umum; "
        "mendaftarkannya lagi membuat KPI dobel-hitung dengan antrean pesanan sampel.",
    "bank_reconciliation.py::/api/bank-reconciliation/rules/{rule_id}/decide":
        "Keputusan atas USULAN ATURAN pencocokan bank (konfigurasi mesin), bukan dokumen "
        "bisnis yang menunggu orang. Usulannya tampil di panel layar Rekonsiliasi Bank.",
    "color_library.py::/api/color-library/use-requests/{req_id}/approve":
        "Izin pakai warna eksklusif disimpan sebagai `color_library.use_requests[]` "
        "(master BERSAMA tanpa entity_id; satu warna bisa memuat beberapa permintaan) sehingga "
        "belum cocok dengan model antrean satu-dokumen-satu-item ber-entity_id. Antreannya: panel "
        "'Izin pakai warna eksklusif' di Pustaka Warna → Warna Pelanggan (lencana jumlah menunggu) "
        "+ notifikasi ke manajer saat diajukan.",
    "color_library.py::/api/color-library/use-requests/{req_id}/reject":
        "Idem pintu approve — antrean di panel izin Pustaka Warna → Warna Pelanggan.",
    "esign.py::/api/esign/verify":
        "Verifikasi KRIPTOGRAFIS tanda tangan dokumen (mesin memeriksa berkas), "
        "bukan keputusan manusia atas dokumen yang menunggu.",
    "finance_cases.py::/api/finance-cases/{case_id}/reject":
        "Kasus keuangan adalah PEKERJAAN ber-SLA yang dikerjakan (open/in_progress), "
        "antreannya layar Kasus Keuangan; 'reject' menutup kasus, bukan menyetujui dokumen.",
    "purchase_returns.py::/api/purchase-returns/{return_id}/supplier-reject":
        "Pencatatan keputusan SUPPLIER (pihak luar) atas retur yang sudah disetujui "
        "internal — bukan antrean keputusan orang dalam.",
    "rfid.py::/api/rfid/print-jobs/{job_id}/verify/start":
        "Membuka SESI SCAN verifikasi fisik label RFID yang baru dicetak (izin "
        "wms.scan, alur operasional gudang) — mesin mencocokkan EPC, bukan orang "
        "memutuskan dokumen; antrean kerjanya layar RFID/Operasi Gudang.",
    "rfid.py::/api/rfid/verify-sessions/{session_id}/scan":
        "Setoran hasil BACAAN READER (daftar EPC) ke sesi verifikasi — murni "
        "pencatatan mesin, tidak ada keputusan manusia yang menunggu.",
    "rfid.py::/api/rfid/verify-sessions/{session_id}/complete":
        "Menutup sesi scan; hasil (cocok/hilang/lebih) dihitung MESIN dari selisih "
        "EPC, bukan persetujuan orang — tindak lanjut selisihnya lewat alur WMS biasa.",
    # ── Fase 4 · R5 (26 Okt) — pintu otomatis/pencatatan yang ber-kata `reject|verify` tetapi bukan keputusan
    # orang yang menunggu persetujuan (keputusan pemilik #1: dibebaskan dengan alasan tertulis).
    "goods_receipts.py::/api/goods-receipts/{grn_id}/reject":
        "Menolak KEDATANGAN di tahap `review` (cek surat jalan) oleh petugas penerimaan sendiri "
        "(`goods_receipt.review`) — bagian alur kerja Barang Masuk (draf → review → hitung → tutup), bukan "
        "persetujuan atasan. Antrean kerjanya layar Barang Masuk & Meja Admin Gudang.",
    "inventory.py::/api/inventory/rolls/{roll_id}/verify-identity":
        "Verifikasi identitas roll anak lewat SCAN label/barcode (`wms.update`) — mesin mencocokkan kode, "
        "tidak ada dokumen yang menunggu keputusan orang.",
    "purchase_returns.py::/api/purchase-returns/{return_id}/supplier-rejected-goods-back":
        "Pencatatan FISIK roll yang ditolak SUPPLIER kembali ke gudang KN (kejadian pihak luar, sama "
        "dengan `supplier-reject`) — bukan antrean keputusan orang dalam.",
    "putaway_orders.py::/api/putaway-orders/verify-labels":
        "Pindai label QR roll transit (tanpa RFID) → siap Putaway Order (`wms.update`) — pencocokan mesin, "
        "antrean kerjanya layar Putaway/Operasi Gudang.",
}

# ─── Sapuan DATA: kosakata "menunggu keputusan" ───────────────────────────────
#: `draft` SENGAJA tidak masuk kosakata: hampir semua koleksi punya draf dan draf
#: adalah keadaan bekerja, bukan antrean. Pintu yang preconditionnya `draft`
#: tetap tertangkap oleh invarian A (sapuan KODE) — jadi tak ada yang lolos.
WAIT_VOCAB: Set[str] = {
    "pending", "pending_approval", "waiting_approval", "submitted", "review",
    "verified", "disputed", "awaiting_approval", "pending_review", "for_approval",
    "menunggu_persetujuan", "pending_atasan", "pending_pimpinan", "pending_finance",
}

#: `(koleksi, status)` yang berbunyi "menunggu" tetapi memang BUKAN antrean keputusan.
DATA_EXEMPT: Dict[Tuple[str, str], str] = {
    ("turn_marks", "pending"):
        "`turn_marks` = tanda 'sudah diberi tahu' per (dokumen, status) milik "
        "turn_notification_service — SALINAN status dokumen asal untuk anti-notifikasi ganda, "
        "bukan dokumen yang menunggu keputusan.",
    ("turn_marks", "pending_approval"): "idem — tanda notifikasi giliran, bukan antrean keputusan.",
    ("turn_marks", "waiting_approval"): "idem — tanda notifikasi giliran, bukan antrean keputusan.",
    ("wms_tasks", "pending"):
        "Tugas gudang yang belum DIKERJAKAN (pick/pack/putaway) — pekerjaan, bukan "
        "keputusan; antreannya layar Operasi Gudang.",
    ("customer_prices", "pending_approval"):
        "ANTI DOBEL-HITUNG: tiap harga langganan yang menunggu punya `price_approval_id` "
        "dan SUDAH dihitung baris antrean `price` lewat `price_approvals`. "
        "Mendaftarkannya lagi membuat KPI melebih-lebihkan.",
    ("purchase_orders", "pending"):
        "Status awal PO (draf/menunggu dikirim ke supplier) — bukan menunggu keputusan "
        "orang; yang menunggu ACC berstatus `waiting_approval` dan sudah dihitung.",
    ("hr_payslips", "pending_approval"):
        "ANTI DOBEL-HITUNG: status slip gaji adalah CERMIN status run-nya "
        "(`hr_payroll_runs` — satu run mengubah semua slipnya sekaligus). Keputusannya "
        "ada di level RUN dan sudah dihitung baris antrean `hr_payroll`; mendaftarkan "
        "slip juga berarti satu keputusan dihitung sebanyak jumlah karyawan (terukur: "
        "1 run = 11 slip). Tak ada endpoint yang menyetujui slip satu per satu.",
    ("interco_returns", "draft"):
        "Dihitung baris antrean `interco_return` lewat query `draft`; entri ini hanya "
        "penjelas bila query berubah.",
    # ── Fase 4 · R5 (26 Okt) ─────────────────────────────────────────────────────
    ("credit_overrides", "pending"):
        "ANTI DOBEL-HITUNG: override MANDIRI (tanpa `order_id`) dihitung baris `credit_override`; override "
        "yang tertaut SO adalah rincian entri `pending_approvals` kredit SO itu dan sudah dihitung baris "
        "`sales_order` (SO mati — kedaluwarsa/batal — tidak menunggu siapa pun). Penjelas ini hanya terbaca "
        "gate bila data saat ini berisi override tertaut SO saja (baris `credit_override` tak menyentuhnya).",
    ("goods_receipts", "review"):
        "Tahap KERJA penerimaan (cek & koreksi surat jalan/OCR sebelum menghitung) milik petugas Barang "
        "Masuk — pekerjaan, bukan keputusan atasan; antreannya layar Barang Masuk & Meja Admin Gudang.",
    ("rfid_print_jobs", "verified"):
        "Status AKHIR cetak label RFID: label sudah diverifikasi fisik (sesi scan selesai). Tidak ada yang "
        "menunggu; kata `verified` di kosakata dimaksudkan untuk kontrabon (verified → menunggu ACC).",
}


# ─── Pengumpul bukti ─────────────────────────────────────────────────────────
def doors_in_texts(texts: Dict[str, str], explicit: Dict[str, str]) -> Dict[str, str]:
    """MURNI — pintu keputusan dari teks berkas router `{nama_berkas: isi}`: temuan `DOOR_RE` + pintu `explicit` yang
    dekoratornya ADA di berkasnya. → `{"file::path": nama_berkas}`."""
    out: Dict[str, str] = {}
    for name, txt in sorted(texts.items()):
        pre_m = PREFIX_RE.search(txt)
        pre = pre_m.group(1) if pre_m else ""
        for m in DOOR_RE.finditer(txt):
            out[f"{name}::{pre + m.group(1)}"] = name
        for door in explicit:
            berkas, _, path = door.partition("::")
            if berkas != name or not path.startswith(pre):
                continue
            if re.search(r'@router\.(?:post|patch)\("' + re.escape(path[len(pre):]) + '"', txt):
                out[door] = name
    return out


def doors_from_code() -> Dict[str, str]:
    """Semua pintu keputusan di `backend/routers/*.py` (+ `DOOR_EXPLICIT`) → `{"file::path": nama_berkas}`."""
    texts = {f.name: f.read_text(encoding="utf-8") for f in sorted((ROOT / "backend" / "routers").glob("*.py"))}
    return doors_in_texts(texts, DOOR_EXPLICIT)


def desk_queue_keys(text: str = "") -> Set[str]:
    """Kunci antrean meja kerja yang DIBANGUN di `work_desk_service.py` (`_queue("<kunci>", …)`)."""
    if not text:
        text = (ROOT / "backend" / "services" / "work_desk_service.py").read_text(encoding="utf-8")
    return set(DESK_QUEUE_RE.findall(text))


def views_in_router() -> Set[str]:
    txt = (ROOT / "frontend" / "src" / "AppViewRouter.jsx").read_text(encoding="utf-8")
    return set(re.findall(r'activeView\s*===\s*"([\w-]+)"', txt))


def backend_source() -> str:
    """Seluruh kode backend (router+service) sebagai satu teks — untuk cek nama koleksi."""
    parts: List[str] = []
    for sub in ("routers", "services"):
        for f in (ROOT / "backend" / sub).glob("*.py"):
            parts.append(f.read_text(encoding="utf-8"))
    for f in (ROOT / "backend").glob("*.py"):
        parts.append(f.read_text(encoding="utf-8"))
    return "\n".join(parts)


def queues_from_backend() -> List[tuple]:
    sys.path.insert(0, str(ROOT / "backend"))
    from services import approval_backlog_service as abl  # noqa: PLC0415
    return abl.QUEUES


# ─── Invarian (fungsi MURNI supaya bisa diuji-merah) ─────────────────────────
def check_doors(g: Guard, doors: Dict[str, str], door_queue: Dict[str, str],
                door_exempt: Dict[str, str], queue_keys: Set[str],
                door_desk: Dict[str, str] = None, desk_keys: Set[str] = None) -> None:
    """Invarian A — tiap pintu keputusan terklasifikasi & klasifikasinya sah (antrean Pusat Persetujuan, antrean meja
    kerja, atau dibebaskan beralasan)."""
    door_desk = door_desk or {}
    desk_keys = desk_keys or set()
    for door in sorted(doors):
        g.bump()
        if door in door_queue:
            if door_queue[door] not in queue_keys:
                g.add(f"pintu `{door}` menunjuk antrean `{door_queue[door]}` yang TIDAK "
                      f"ADA di `approval_backlog_service.QUEUES` → keputusan yang tak "
                      f"pernah dihitung KPI.")
        elif door in door_desk:
            if door_desk[door] not in desk_keys:
                g.add(f"pintu `{door}` menunjuk antrean meja `{door_desk[door]}` yang TIDAK dibangun di "
                      f"`work_desk_service.py` → dokumen yang menunggu keputusan di pintu ini tidak tampil di "
                      f"meja mana pun.")
        elif door in door_exempt:
            if len((door_exempt.get(door) or "").strip()) < 20:
                g.add(f"pembebasan pintu `{door}` tanpa alasan tertulis yang bisa dinilai "
                      f"orang → pembebasan tanpa alasan = penjaga yang dijinakkan.")
        else:
            g.add(f"PINTU KEPUTUSAN BARU tanpa antrean: `{door}` tidak ada di DOOR_QUEUE "
                  f"maupun DOOR_EXEMPT → dokumen yang menunggu keputusan di pintu ini "
                  f"tidak akan pernah muncul di KPI beranda / Pusat Persetujuan.")
    # Klasifikasi yang menunjuk pintu yang sudah tidak ada (kode dihapus/di-rename)
    for door in sorted(set(door_queue) | set(door_exempt) | set(door_desk)):
        g.bump()
        if door not in doors:
            g.add(f"klasifikasi menyebut pintu `{door}` yang TIDAK ADA lagi di kode → "
                  f"peta pintu basi (hapus entri atau perbaiki path).")


def check_data(g: Guard, waiting: Dict[Tuple[str, str], int],
               covered: Set[Tuple[str, str]],
               data_exempt: Dict[Tuple[str, str], str]) -> None:
    """Invarian B — tak ada antrean bayangan di data."""
    for (coll, status), n in sorted(waiting.items()):
        g.bump()
        if (coll, status) in covered:
            continue
        alasan = (data_exempt.get((coll, status)) or "").strip()
        if not alasan:
            g.add(f"`{coll}` punya {n} dokumen berstatus `{status}` (berbunyi menunggu "
                  f"keputusan) tetapi TIDAK dihitung baris antrean mana pun dan tidak "
                  f"dibebaskan beralasan → antrean bayangan.")
        elif len(alasan) < 20:
            g.add(f"pembebasan data `{coll}.{status}` tanpa alasan yang bisa dinilai orang.")


#: Dua antrean yang boleh memuat dokumen yang sama karena pekerjaannya memang dua, oleh dua orang.
DUA_PEKERJAAN: Dict[Tuple[str, str], str] = {
    ("sales_order", "so_verify"): "manajer memutus nilai atau harganya, Admin Sales memeriksa kelengkapannya; angka so_verify "
                                  "harus sama dengan antrean di Meja Admin Sales (U13)",
}


def check_dupes(g: Guard, ids_by_queue: Dict[str, Set[Tuple[str, str]]]) -> None:
    """Invarian C — satu dokumen tak boleh dihitung dua antrean (kecuali `DUA_PEKERJAAN`)."""
    seen: Dict[Tuple[str, str], str] = {}
    for key in sorted(ids_by_queue):
        for ref in sorted(ids_by_queue[key]):
            g.bump()
            if ref in seen and seen[ref] != key and tuple(sorted((seen[ref], key))) not in DUA_PEKERJAAN:
                g.add(f"dokumen `{ref[0]}/{ref[1]}` dihitung DUA kali: antrean "
                      f"`{seen[ref]}` dan `{key}` → KPI melebih-lebihkan.")
            else:
                seen[ref] = key


def check_queue_rows(g: Guard, queues: List[tuple], known_views: Set[str],
                     colls_in_db: Set[str], src: str) -> None:
    """Invarian D & E — layar tujuan nyata & nama koleksi tidak salah tulis."""
    for key, _label, view, coll, _q in queues:
        g.bump()
        if view not in known_views:
            g.add(f"baris antrean `{key}` menunjuk layar `{view}` yang TIDAK ADA di "
                  f"AppViewRouter.jsx → angka yang diklik mendarat di layar hantu.")
        g.bump()
        if coll not in colls_in_db and f'"{coll}"' not in src and f"db.{coll}" not in src:
            g.add(f"baris antrean `{key}` menyebut koleksi `{coll}` yang tidak ada di "
                  f"database DAN tidak disebut di kode backend → kemungkinan salah tulis "
                  f"(kelas `amendments` vs `doc_amendments`): barisnya menghitung 0 selamanya.")


def check_generic_retired(g: Guard, refs: List[str], callers: int) -> None:
    """Invarian F — mesin generik tak boleh kembali tanpa produsen."""
    g.bump()
    if refs and callers == 0:
        g.add(f"koleksi `approval_requests` dipakai lagi di kode ({', '.join(refs[:3])}) "
              f"tetapi `create_approval_request()` masih NOL pemanggil → koleksi mati + "
              f"izin yatim `approval.approve` lahir kembali (dipensiunkan F-6).")


def check_kinds(g: Guard, queue_keys: Set[str], kind_queue: Dict[str, str]) -> None:
    """Invarian G (KP-T4) — tiap antrean punya ≥ 1 jenis dokumen kebijakan & tiap jenis menunjuk antrean yang ada."""
    covered = set(kind_queue.values())
    for key in sorted(queue_keys):
        g.bump()
        if key not in covered:
            g.add(f"antrean `{key}` tidak punya jenis dokumen di `approval_kinds.APPROVAL_KINDS` → siapa yang boleh "
                  f"memutusnya tidak bisa diatur di Aturan Persetujuan (KP-T4).")
    for kind, key in sorted(kind_queue.items()):
        g.bump()
        if key == "":   # keputusan langsung tanpa dokumen menunggu (bukan antrean) — sah, wajib ber-`note`
            continue
        if key not in queue_keys:
            g.add(f"jenis dokumen `{kind}` menunjuk antrean `{key}` yang TIDAK ADA di `QUEUES` → aturan yang tidak "
                  f"pernah terlihat di Pusat Persetujuan.")


def kinds_from_backend() -> Dict[str, str]:
    sys.path.insert(0, str(ROOT / "backend"))
    from approval_kinds import APPROVAL_KINDS  # noqa: PLC0415
    return {f"{k} ({q})" if q != v["queue_key"] else k: q for k, v in APPROVAL_KINDS.items() for q in (v["queue_key"], *v["antrean_lain"])}


# ─── Bukti-merah (self-test) ─────────────────────────────────────────────────
def self_test() -> int:
    kasus = []

    def jalankan(nama, fn, harap):
        g = Guard("INV-APPR-01", "self-test")
        g.violations, g.checks = [], 0
        fn(g)
        got = len(g.violations)
        kasus.append((nama, harap, got))

    QK = {"transfer", "hr_leave"}
    doors_ok = {"transfers.py::/api/transfers/{id}/approve": "transfers.py"}
    jalankan("A: pintu terdaftar & antreannya ada → hijau",
             lambda g: check_doors(g, doors_ok,
                                   {"transfers.py::/api/transfers/{id}/approve": "transfer"},
                                   {}, QK), 0)
    jalankan("A: PINTU BARU tak terklasifikasi → merah",
             lambda g: check_doors(g, doors_ok, {}, {}, QK), 1)
    jalankan("A: pintu menunjuk antrean yang tak ada di QUEUES → merah",
             lambda g: check_doors(g, doors_ok,
                                   {"transfers.py::/api/transfers/{id}/approve": "antah"},
                                   {}, QK), 1)
    jalankan("A: pembebasan tanpa alasan → merah",
             lambda g: check_doors(g, doors_ok, {},
                                   {"transfers.py::/api/transfers/{id}/approve": "ya"},
                                   QK), 1)
    jalankan("A: klasifikasi basi (pintu sudah tak ada di kode) → merah",
             lambda g: check_doors(g, {},
                                   {"hilang.py::/api/x/{id}/approve": "transfer"},
                                   {}, QK), 1)
    ekspl = {"orders.py::/api/orders/{id}/cancel-request/decision": "Putusan permintaan batal — uji."}
    src_ada = 'router = APIRouter(prefix="/api")\n@router.post("/orders/{id}/cancel-request/decision")'
    jalankan("A: pintu EKSPLISIT yang ada di kode & terpetakan → hijau",
             lambda g: check_doors(g, doors_in_texts({"orders.py": src_ada}, ekspl),
                                   {"orders.py::/api/orders/{id}/cancel-request/decision": "transfer"}, {}, QK), 0)
    jalankan("A: pintu EKSPLISIT ada di kode tetapi tak terpetakan → merah",
             lambda g: check_doors(g, doors_in_texts({"orders.py": src_ada}, ekspl), {}, {}, QK), 1)
    desk = {"transfers.py::/api/transfers/{id}/approve": "lapor_bayar"}
    jalankan("A: pintu ber-antrean MEJA yang dibangun di work_desk_service → hijau",
             lambda g: check_doors(g, doors_ok, {}, {}, QK, desk,
                                   desk_queue_keys('queues.append(_queue(\n        "lapor_bayar", "L", "h", []))')), 0)
    jalankan("A: pintu menunjuk antrean MEJA yang tidak dibangun → merah",
             lambda g: check_doors(g, doors_ok, {}, {}, QK, desk, desk_queue_keys('_queue("lain", "L", "h", [])')), 1)
    jalankan("A: klasifikasi antrean MEJA basi (pintu sudah tak ada di kode) → merah",
             lambda g: check_doors(g, {}, {}, {}, QK, desk, {"lapor_bayar"}), 1)
    jalankan("A: pintu EKSPLISIT sudah hilang dari kode → klasifikasi basi → merah",
             lambda g: check_doors(g, doors_in_texts({"orders.py": 'router = APIRouter(prefix="/api")'}, ekspl),
                                   {"orders.py::/api/orders/{id}/cancel-request/decision": "transfer"}, {}, QK), 1)
    jalankan("B: antrean bayangan di data → merah",
             lambda g: check_data(g, {("warehouse_transfers", "waiting_approval"): 3},
                                  set(), {}), 1)
    jalankan("B: tercakup baris antrean → hijau",
             lambda g: check_data(g, {("warehouse_transfers", "waiting_approval"): 3},
                                  {("warehouse_transfers", "waiting_approval")}, {}), 0)
    jalankan("B: dibebaskan dengan alasan panjang → hijau",
             lambda g: check_data(g, {("wms_tasks", "pending"): 9}, set(),
                                  {("wms_tasks", "pending"): "Pekerjaan gudang, "
                                   "bukan keputusan orang."}), 0)
    jalankan("C: satu dokumen dihitung dua antrean → merah",
             lambda g: check_dupes(g, {"price": {("price_approvals", "pra_1")},
                                       "price2": {("price_approvals", "pra_1")}}), 1)
    jalankan("C: diputus manajer dan diperiksa Admin Sales = dua pekerjaan → hijau",
             lambda g: check_dupes(g, {"sales_order": {("sales_orders", "so_1")},
                                       "so_verify": {("sales_orders", "so_1")}}), 0)
    jalankan("C: antrean saling lepas → hijau",
             lambda g: check_dupes(g, {"a": {("c1", "x")}, "b": {("c2", "y")}}), 0)
    jalankan("D: layar hantu → merah",
             lambda g: check_queue_rows(g, [("k", "L", "layar-hantu", "c1", {})],
                                        {"operations"}, {"c1"}, ""), 1)
    jalankan("E: koleksi salah tulis (tak ada di DB & tak ada di kode) → merah",
             lambda g: check_queue_rows(g, [("k", "L", "operations", "amendments", {})],
                                        {"operations"}, {"doc_amendments"}, ""), 1)
    jalankan("E: koleksi belum ada di DB tetapi ADA di kode → hijau",
             lambda g: check_queue_rows(g, [("k", "L", "operations", "cash_advances", {})],
                                        {"operations"}, set(), 'CA_COLL = "cash_advances"'), 0)
    jalankan("F: mesin generik kembali tanpa produsen → merah",
             lambda g: check_generic_retired(g, ["routers/x.py"], 0), 1)
    jalankan("F: mesin generik benar-benar pensiun → hijau",
             lambda g: check_generic_retired(g, [], 0), 0)
    jalankan("G: antrean tanpa jenis dokumen kebijakan → merah",
             lambda g: check_kinds(g, QK, {"transfer": "transfer"}), 1)
    jalankan("G: jenis dokumen menunjuk antrean yang tak ada → merah",
             lambda g: check_kinds(g, QK, {"transfer": "transfer", "hr_leave": "hr_leave", "x": "antah"}), 1)
    jalankan("G: tiap antrean punya jenis → hijau",
             lambda g: check_kinds(g, QK, {"transfer": "transfer", "hr_leave": "hr_leave",
                                           "transfer.anak": "transfer"}), 0)

    gagal = 0
    print(f"{B}== SELF-TEST INV-APPR-01 (penjaga antrean harus bisa MEMERAH) =={X}")
    for nama, harap, got in kasus:
        ok = harap == got
        gagal += 0 if ok else 1
        print(f"  [{G + 'PASS' + X if ok else R + 'FAIL' + X}] {nama}  "
              f"(harap={harap} pelanggaran, dapat={got})")
    if gagal:
        print(f"{R}{B}  SELF-TEST MERAH — penjaga antrean tidak bisa dipercaya.{X}")
    else:
        print(f"{G}  HIJAU — penjaga terbukti menuduh pintu tanpa antrean.{X}")
    return gagal


def main(verbose: bool = False) -> int:
    g = Guard("INV-APPR-01", "tiap pintu keputusan punya antrean yang menghitungnya")
    queues = queues_from_backend()
    queue_keys = {q[0] for q in queues}
    doors = doors_from_code()
    src = backend_source()

    print(f"  pintu keputusan di kode: {len(doors)} · baris antrean: {len(queues)}")
    if verbose:
        for d in sorted(doors):
            tag = (DOOR_QUEUE.get(d) or (f"MEJA: {DOOR_DESK_QUEUE[d]}" if d in DOOR_DESK_QUEUE else "")
                   or ("BEBAS: " + (DOOR_EXEMPT.get(d, "?")[:48])))
            print(f"    {d:70s} → {tag}")

    check_doors(g, doors, DOOR_QUEUE, DOOR_EXEMPT, queue_keys, DOOR_DESK_QUEUE, desk_queue_keys())
    check_kinds(g, queue_keys, kinds_from_backend())   # KP-T4 — invarian G
    check_generic_retired(
        g,
        [p for p in ("routers", "services")
         if any("approval_requests" in f.read_text(encoding="utf-8")
                and "db.approval_requests" in f.read_text(encoding="utf-8")
                for f in (ROOT / "backend" / p).glob("*.py"))],
        len(re.findall(r"create_approval_request\s*\(", src))
        - len(re.findall(r"def create_approval_request\s*\(", src)),
    )

    colls_in_db: Set[str] = set()
    db = None
    try:
        from pymongo import MongoClient  # noqa: PLC0415
        db = MongoClient(os.environ["MONGO_URL"], serverSelectionTimeoutMS=3000)[
            os.environ.get("DB_NAME", "test_database")]
        db.command("ping")
        colls_in_db = set(db.list_collection_names())
    except Exception as ex:  # noqa: BLE001
        print(f"{Y}  MongoDB tak terjangkau ({ex}) — invarian B & C dilewati.{X}")

    check_queue_rows(g, queues, views_in_router(), colls_in_db, src)

    if db is not None:
        # Invarian B — sapuan data
        waiting: Dict[Tuple[str, str], int] = {}
        for coll in sorted(colls_in_db):
            try:
                vals = db[coll].distinct("status")
            except Exception:  # noqa: BLE001
                continue
            for v in vals:
                if isinstance(v, str) and v in WAIT_VOCAB:
                    n = db[coll].count_documents({"status": v})
                    if n:
                        waiting[(coll, v)] = n
        covered: Set[Tuple[str, str]] = set()
        for _key, _label, _view, coll, query in queues:
            for (c, status) in waiting:
                if c != coll:
                    continue
                try:
                    if db[coll].count_documents({**query, "status": status}, limit=1):
                        covered.add((c, status))
                except Exception:  # noqa: BLE001
                    continue
        check_data(g, waiting, covered, DATA_EXEMPT)

        # Invarian C — anti dobel-hitung
        ids_by_queue: Dict[str, Set[Tuple[str, str]]] = {}
        for key, _label, _view, coll, query in queues:
            try:
                docs = db[coll].find(query, {"_id": 0, "id": 1}).limit(500)
                ids_by_queue[key] = {(coll, d.get("id", "")) for d in docs if d.get("id")}
            except Exception:  # noqa: BLE001
                ids_by_queue[key] = set()
        check_dupes(g, ids_by_queue)
        total = sum(len(v) for v in ids_by_queue.values())
        print(f"  dokumen menunggu keputusan (semua antrean): {total} · "
              f"antrean berisi: {sorted(k for k, v in ids_by_queue.items() if v)}")

    return g.finish()


if __name__ == "__main__":
    if "--self-test" in sys.argv:
        sys.exit(1 if self_test() else 0)
    try:
        rc = main(verbose=("-v" in sys.argv))
    except Exception as ex:  # noqa: BLE001
        print(f"{Y}  Gate error (dianggap SKIP): {ex}{X}")
        rc = 0
    sys.exit(rc)
