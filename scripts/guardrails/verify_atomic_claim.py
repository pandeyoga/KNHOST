#!/usr/bin/env python3
"""INV-ATOMIC-01 — endpoint tulis multi-koleksi memakai klaim atomik (T-01 Opsi B, saga).

Keputusan 2026-09: TANPA replica set/transaksi Mongo. Endpoint yang menulis ≥2 koleksi
substantif wajib (a) `atomic_claim.claim()` sebelum tulisan turunan + tulisan akhir
mencabut `saga_lock` (`finish_set` / `$unset`), ATAU (b) CAS: `find_one_and_update`
induk berprasyarat `status` + tulisan turunan idempoten, ATAU (c) alasan tertulis di
`REVIEWED` (≥20 huruf), ATAU (d) `unit`: jalur tulisnya diganti unit blueprint yang belum
selesai. Sisanya "BELUM DITINJAU" — angkanya RATCHET: hanya boleh turun dari
`BASELINE_UNREVIEWED`; entri `REVIEWED` yang fungsinya tak lagi berpola → MERAH.

PK-33 (DB-01): kunci `REVIEWED` = (berkas router, "METODE /path persis") dan dicocokkan
SAMA PERSIS — entri `/x` tidak lagi menutupi `/x/{id}/go`, dan dua metode pada path yang
sama adalah dua entri. Mekanisme `claim`/`cas` juga sah bila polanya ada di fungsi
pembantu modul router yang sama yang dipanggil endpoint (satu tingkat). Mekanisme `unit`
sah hanya bila ID-nya ada di `docs/blueprint/INDEKS_UNIT.md` dan statusnya di
`docs/blueprint/STATUS.md` belum `selesai`/`tervalidasi` (begitu unit selesai → MERAH
sampai diganti mekanisme nyata).

G7-T3 — setiap aksi yang mengunci dokumen (`claim*`, `kunci_baru`) punya nasib tertulis bila prosesnya mati: berniat dan
terdaftar di `niat.PELANJUT_KUNCI`, tanpa niat dan terdaftar di `niat.LEPAS_OTOMATIS`, atau beralasan di `TANPA_PELANJUT`
(daftar yang hanya boleh berkurang).

Pakai:  python3 scripts/guardrails/verify_atomic_claim.py
        python3 scripts/guardrails/verify_atomic_claim.py --self-test
"""
from __future__ import annotations

import ast
import os
import re
import sys
from functools import lru_cache
from pathlib import Path

sys.path.insert(0, os.path.dirname(__file__))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from _common import Guard, BACKEND, ROOT, G, R, X, buka_pintu_status  # noqa: E402
import inventaris_multi_koleksi as inv  # noqa: E402

# Baseline "BELUM DITINJAU" saat penjaga lahir (2026-09-05). Turunkan angka ini setiap
# kali satu endpoint selesai ditinjau — jangan pernah dinaikkan.
BASELINE_UNREVIEWED = 0

# (berkas router, "METODE /path persis") → (mekanisme, alasan[, rujukan layanan]).
# mekanisme ∈ MECHS (lihat di bawah REVIEWED). `unit`: alasan berbentuk "<ID unit>: <alasan ≥ 20 huruf>".
REVIEWED: dict[tuple[str, str], tuple[str, str]] = {
    # ── Tanya KN F1 (2026-09-27) ────────────────────────────────────────────────────────
    ("ai_analytics.py", "POST /schedules/{schedule_id}/run"): ("none", "laporan terjadwal manual: hasil template (ai_results baru, id acak) + riwayat run append-only + notifikasi log + $set last_run_* satu dokumen jadwal; tidak ada saldo/status bisnis; ulangan hanya membuat run baru"),
    ("ai_analytics.py", "POST /facts/rebuild"): ("none", "bangun ulang tabel turunan fact_sales_lines (delete_many+insert_many per SO, idempoten; ulangan menghasilkan baris identik) + audit append-only; tidak menyentuh dokumen bisnis/saldo"),
    # ── G8-B (2026-12-24) — obrolan dokumen, tugas, dan kanal ──────────────────────────────
    ("kerja.py", "POST /obrolan/{tipe}/{ruang_id}"): ("none", "sisip satu pesan (kerja_pesan, id acak) lalu $set penanda pesan terakhir kanal / $addToSet pemantau tugas (idempoten) + notifikasi; tidak ada saldo/status dokumen; ulangan hanya menambah pesan"),
    # ── G6-D (2026-12-24) — kunjungan & prospek ─────────────────────────────────────────
    ("hr_tracking.py", "POST /hr/visits/{visit_id}/check-out"): ("service_cas", "find_one_and_update hr_visits berprasyarat status ongoing (kalah → 409) SEBELUM rencana kunjungan ditutup; visit_plans juga bersyarat status rencana", "kunjungan_service.selesai"),
    ("crm_omnichannel.py", "PATCH /crm/leads/{lead_id}"): ("none", "satu dokumen crm_leads ($set isian + $push riwayat tahap); catatan kegiatan memakai id tetap + $setOnInsert sehingga ulangan tidak menggandakan; tidak ada saldo/stok/jurnal"),
    # ── Audit 2026-09-22 — 2 endpoint baru ditinjau ─────────────────────────────────────
    ("data_hygiene.py", "POST /data-hygiene/run"): ("none", "pembersihan master (kota/provinsi) per dokumen: update_one $set nilai ternormalisasi + log append-only + ringkasan run; idempoten (ulangan menulis nilai sama), tidak ada saldo/status bersama"),
    # ── Audit 2026-09-21 (sesi 3) — 16 endpoint ditinjau; alasan per baris ─────────────
    ("inbound_scan_label.py", "POST /inbound/tasks/{task_id}/scan-label"): ("service_cas", "find_one_and_update wms_tasks berprasyarat status hidup + $inc received_qty/qty_rolls_scanned (bukan $set hasil baca); kalah → roll baru dihapus (kompensasi) + 409 (GRN Fase 1: dipindah ke layanan)", "receiving_roll_service.attach_roll_to_task"),
    ("inbound_scan_label.py", "POST /inbound/rolls/{roll_id}/confirm-measure"): ("cas", "find_one_and_update inventory_rolls berprasyarat status receiving + actual_task_qty seperti dibaca → 409; selisih ke wms_tasks via $inc berprasyarat status hidup"),
    ("inbound_scan_label.py", "POST /inbound/rolls/{roll_id}/putaway"): ("cas", "prasyarat status receiving diteruskan ke penulis bin tunggal `location_service.place_roll(…, cas={\"status\": \"receiving\"})` = filter update_one inventory_rolls (matched 0 → 409 bila kalah); bin_id tugas idempoten ($set nilai sama) — PK-33: CAS pindah ke layanan"),
    ("inbound_scan_label.py", "POST /inbound/rolls/{roll_id}/tag"): ("none", "satu koleksi: encode_tag menulis rfid_tags + rfid_tag_id roll; tag ganda ditolak oleh rfid_service (EPC unik) — tak ada saldo bersama"),
    ("inbound_scan_label.py", "DELETE /inbound/rolls/{roll_id}/scan"): ("service_cas", "DELETE: delete_one inventory_rolls berprasyarat status receiving (deleted_count 0 → 409) SEBELUM tag/klaim nomor roll/tugas disentuh; received_qty/qty_rolls_scanned tugas dikurangi $inc berprasyarat status hidup lalu dijepit ≥ 0 — PK-33: hapus bersyarat pindah ke layanan", "receiving_roll_service.undo_receiving_roll"),
    ("sample_sales.py", "POST /outbound/tasks/{task_id}/cut-sample"): ("service", "klaim wms_tasks (status created|picking) sebelum roll induk dipotong; CAS roll induk length_remaining ≥ take; finish_set status packing", "sample_sale_service.cut_sample_task"),
    ("special_orders.py", "POST /special-orders/{order_id}/procure"): ("none", "auto_procure idempoten: menolak bila linked_po_id/linked_pr_id sudah ada (ODError 400); PR/PO lahir lewat generator nomor atomik; pemanggilan ganda → yang kedua 400"),
    ("special_orders.py", "POST /special-orders/{order_id}/route"): ("none", "route_on_approve idempoten per jenis (design_request_id/sample_ids sudah ada → dilewati); dokumen turunan tidak digandakan"),
    ("special_orders.py", "POST /special-orders/{order_id}/approve"): ("cas", "tingkat menengah: update_one berprasyarat status pending_approval + approval_level_current seperti dibaca → 409; tingkat akhir lewat transition_status CAS status saat ini (KN-B10)"),
    ("special_orders.py", "POST /special-orders/{order_id}/lock-price"): ("service", "update_one special_orders berprasyarat price_locked != True (matched_count 0 → ODError) sebelum produk/spec disentuh; kunci harga = satu penulis", "special_order_phase2.lock_price"),
    ("special_orders.py", "POST /special-orders/{order_id}/items/{item_id}/cancel"): ("service", "FE-01 batal item OD (2026-10-21): semua syarat dicek dulu; baris SO dibatalkan lewat klaim sales_orders (prasyarat status seperti dibaca, finish_set); PO/MKO/sample/permintaan desain dibatalkan lewat layanan masing-masing (status batal dilewati); penanda item batal = update_one berprasyarat item.status != cancelled → pemanggil kedua 409", "so_line_cancel_service._batalkan_baris+_jalankan"),
    ("special_orders.py", "POST /special-orders/{order_id}/prepare-shipment"): ("none", "membuat SO turunan hanya bila linked_sales_order_id kosong (cek + tulis satu dokumen); pemanggilan ganda → 400 sudah ada"),
    ("rnd.py", "POST /rnd/samples/{sample_id}/decide"): ("service", "decide_sample memakai so-style transition berprasyarat status (md_samples) sebelum keputusan pelanggan/keputusan OD disalin; amx.record idempoten per (stage, doc)", "rnd_sample_service.decide_sample"),
    ("data_hygiene.py", "POST /data-hygiene/location/{collection}/{doc_id}"): ("none", "satu update_one field lokasi (kota/provinsi) pada master + satu baris log append-only; tidak ada saldo/status bersama, ulangan menulis nilai sama"),
    ("marketing.py", "PATCH /marketing/campaigns/{cid}"): ("none", "PATCH satu dokumen mkt_campaigns ($set field yang dikirim) — tidak ada koleksi kedua ber-saldo"),
    ("marketing.py", "PATCH /marketing/accounts/{aid}"): ("none", "PATCH satu dokumen mkt_accounts ($set) — tidak ada koleksi kedua ber-saldo"),
    ("sample_orders.py", "POST /sample-orders/{order_id}/confirm"): ("service_cas", "P2-B: di bawah kunci pesanan, so_transition CAS status approved → confirmed yang sekaligus memasang saga_lock beserta niatnya; tugas ambil hanya yang belum lahir dan diteruskan `so_lifecycle_service.lanjutkan_lepas`; status sudah confirmed → `fulfillment_status.lahirkan_tugas` (klaim)", "so_lifecycle_service.lepas_ke_gudang"),
    ("outbound_picking.py", "POST /outbound/tasks/{task_id}/resolve-escalation"): ("service_cas", "G6-B: di bawah kunci pesanan, find_one_and_update wms_tasks berprasyarat status escalated + escalation.status belum diputus + belum terkunci → resolving beserta niatnya; pesanan ditulis sekali ber-putusan_id, sisanya aman diulang dan diteruskan `kendala_ambil.lanjutkan`", "kendala_ambil._mulai"),
    ("inbound_receiving.py", "POST /inbound/tasks/{task_id}/complete"): ("service", "klaim wms_tasks sebelum roll/mutasi/PO ditulis; tulisan akhir $unset saga_lock (GRN Fase 1: logika dipindah ke layanan)", "inbound_complete_service.complete_task"),
    # BTP-2 — isi batal pindah ke `so_cancel_service.execute_cancel` (dipanggil `submit` dan `decide`); permintaan baru
    # dipasang lewat klaim bersyarat `cancel_request.status != pending` + finish_set.
    ("sales_orders_extra.py", "POST /sales-orders/{order_id}/cancel"): ("service", "klaim sales_orders sebelum roll dilepas; so_transition CAS + $unset (di layanan, dipanggil lewat submit)", "so_cancel_service._batalkan+_jalankan_batal"),
    ("so_approvals.py", "POST /sales-orders/{order_id}/approvals/{approval_id}/decide"): ("claim", "klaim sales_orders per entri approval ($elemMatch pending); release di akhir"),
    ("transfers.py", "POST /transfers/{transfer_id}/approve"): ("claim", "klaim warehouse_transfers sebelum kepemilikan roll + jurnal; finish_set"),
    ("transfers.py", "POST /transfers/{transfer_id}/reject"): ("claim", "klaim warehouse_transfers sebelum roll dilepas; finish_set"),
    ("transfers.py", "POST /transfers/{transfer_id}/status"): ("claim", "klaim warehouse_transfers sebelum dispatch/receive roll; finish_set"),
    ("cycle_count.py", "POST /cycle-count/sessions/{session_id}/approve"): ("claim", "klaim cycle_count_sessions sebelum selisih diterapkan ke roll; finish_set"),
    ("purchase_orders_extra.py", "POST /purchase-orders/{po_id}/close"): ("cas", "find_one_and_update induk berprasyarat status di pembantu modul yang sama `short_close_po` (PK-33 B.3); wms_tasks update_many idempoten"),
    ("purchase_orders_extra.py", "POST /purchase-orders/{po_id}/cancel"): ("cas", "find_one_and_update induk berprasyarat status; wms_tasks update_many idempoten"),
    ("vendor_bills.py", "POST /vendor-bills/{bill_id}/pay"): ("service", "PK-05 — niat bayar: periksa tanpa tulis → klaim faktur → niat pending → faktur (CAS per alokasi, id pembayaran turunan) → kas (id turunan) → jurnal tahan-gagal → selesai+lepas", "ap_payment_service.pay_payable"),
    ("contra_bons.py", "POST /contra-bons/{cb_id}/pay"): ("service", "PK-05 — niat bayar kontrabon: klaim berprasyarat status+sisa, alokasi faktur idempoten, kas turunan, dokumen berversi, jurnal potongan tahan-gagal", "ap_payment_service.pay_payable"),
    ("contra_bons.py", "POST /contra-bons/{cb_id}/pay-from-bank-line/{line_id}"): ("service", "PK-05 — sama dengan bayar kontrabon; kunci niat = bank_line:<id baris>", "ap_payment_service.pay_payable"),
    # Perbaikan tinjauan akhir G4 (X-1) — batal satu pembayaran kontrabon membuka SEMUA tagihannya.
    ("contra_bons.py", "POST /contra-bons/{cb_id}/payments/{payment_id}/void"): ("service", "G4-fix X-1 — PERIKSA (izin per jenis, kas belum dicocokkan, periode & baris pembalik) → klaim saga kontrabon berprasyarat pembayaran belum batal → pembalik kas post_durable(raise_on_fail; gagal = lepas kunci, 409) → pelunasan kas tiap tagihan dibatalkan bersyarat $elemMatch belum batal (idempoten) → dokumen kontrabon ditulis bersyarat token kunci + $unset saga_lock", "contra_bon_service.void_payment"),
    ("interco.py", "POST /interco/transactions/{interco_id}/confirm"): ("service", "PK-06 — periksa jurnal KEDUA PT (preflight_twin) → klaim dokumen penjual berprasyarat draft → status confirmed → jurnal per sisi tahan-gagal → release", "interco_service.confirm+kunci_pasangan"),
    ("interco.py", "POST /interco/returns/{ret_id}/approve"): ("service", "PK-06 — periksa jurnal kedua PT + transaksi asal tidak gagal → klaim dokumen pengembali berprasyarat draft → approved → jurnal per sisi → release", "interco_return_service.approve"),
    ("interco.py", "POST /interco/settlements"): ("service_cas", "PK-06 — settlement pending ber-id dari kunci; sisa tiap dokumen dinaikkan CAS (status terbuka + settlement_ids + Σ ≤ nilai), gagal → dikembalikan; kas kembar idempoten; jurnal per sisi", "interco_service._apply_settlement_rows"),
    ("interco.py", "POST /interco/refunds"): ("service_cas", "PK-31 — refund pending ber-id dari kunci; refund_paid tiap dokumen kembar dinaikkan CAS (status bukan draf/batal + refund_ids + refund_paid ≤ retur + lunas − nilai), gagal → dikembalikan; kas kembar idempoten; jurnal per sisi", "interco_service._apply_refund_rows"),
    ("sales_orders_extra.py", "POST /sales-orders/{order_id}/approve"): ("cas", "so_transition CAS status $in expected_from; set_order_rolls_status idempoten"),
    # Trial 22 Okt (E8) — inti dipindah ke layanan supaya "Periksa & lepas ke gudang" memakai logika yang sama.
    ("sales_orders_extra.py", "POST /sales-orders/{order_id}/submit-for-approval"): ("service_cas", "so_transition CAS status $in expected_from; set_order_rolls_status idempoten", "so_lifecycle_service.submit_core"),
    ("sales_orders_extra.py", "POST /sales-orders/{order_id}/release-reservation"): ("service", "klaim sales_orders sebelum roll dilepas, dengan niat (G7-T2): kunci lepas sesudah statusnya draft, diteruskan bila mati", "lepas_reservasi.lepas_semua"),
    ("sales_orders_extra.py", "POST /sales-orders/{order_id}/items/{product_id}/reallocate"): ("claim", "klaim sales_orders sesudah validasi, sebelum roll baru direservasi/roll lama dilepas; release bila reserve gagal; finish_set"),
    ("sales_orders_extra.py", "POST /sales-orders/{order_id}/items/{product_id}/release-rolls"): ("service", "klaim sales_orders (berniat, dilanjutkan pemulih) sebelum roll dilepas + mutasi ber-id tetap; tulisan akhir finish_set (+$push reservation_releases)", "lepas_reservasi.lepas+_jalankan"),
    ("vendor_bills.py", "POST /vendor-bills/{bill_id}/cancel"): ("claim", "klaim vendor_bills berprasyarat status+amount_paid sebelum jurnal dibalik; mark_failed bila reversal gagal; finish_set status cancelled"),
    ("payment_variance.py", "POST /payment-variances/{decision_id}/reverse"): ("service", "klaim payment_variance_decisions (status != reversed) di service sebelum payments SO/deposit/kas/JE dibalik; finish_set", "payment_variance_service.reverse_decision"),
    ("purchase_returns.py", "POST /purchase-returns/{return_id}/reverse"): ("service", "klaim purchase_returns di service sesudah guard, sebelum JE/roll/AP/kas; finish_set", "purchase_return_service.reverse_settlement"),
    ("sales_returns.py", "POST /sales-returns/{return_id}/reverse"): ("service", "klaim sales_returns di service sesudah guard, sebelum JE/roll/kas/CN; finish_set", "return_service.reverse_settlement"),
    ("sales_returns.py", "POST /sales-returns/{return_id}/reverse-writeoff"): ("service", "klaim sales_returns sesudah target roll scrap ditentukan, sebelum JE write-off dibalik/roll dipulihkan/mutasi; finish_set", "return_service.reverse_writeoff"),
    ("sales_returns.py", "POST /sales-returns/{return_id}/journey/scan"): ("service_cas", "find_one_and_update sales_returns berprasyarat status + journey_rev (CAS) → 409; roll inventori tidak disentuh", "return_journey_service.scan"),
    ("sales_returns.py", "POST /sales-returns/{return_id}/quarantine/release"): ("service", "klaim sales_returns (quarantine_released != True) sesudah roll karantina & keputusan ditentukan, sebelum roll/JE write-off/mutasi; finish_set quarantine_released", "return_service.release_quarantine"),
    ("crm_omnichannel.py", "POST /crm/leads/{lead_id}/convert"): ("service", "klaim crm_leads (customer_id kosong) sesudah validasi lead/pelanggan tujuan, sebelum customers/interaksi ditulis; finish_set customer_id+stage won", "crm_omnichannel_service.convert_lead"),
    ("purchase_returns.py", "POST /purchase-returns/{return_id}/goods-back"): ("service", "klaim purchase_returns (supplier_status != goods_back) sesudah assert_transition, sebelum roll/mutasi/balance; niat (G7-T2), kunci lepas sesudah supplier_status tertulis", "purchase_return_service._barang_kembali"),
    ("putaway_orders.py", "POST /putaway-orders/{order_id}/resolve-exception"): ("service", "klaim putaway_orders sesudah target item exception ditentukan, sebelum roll/tag/jejak/balance/BTG; finish_set status", "putaway_order_service.resolve_exception"),
    ("purchase_returns.py", "POST /purchase-returns/{return_id}/ship-to-supplier"): ("service", "klaim purchase_returns (supplier_status != shipped) sesudah assert_transition, sebelum roll dikarantina/balance; finish_set supplier_status", "purchase_return_service.ship_to_supplier"),
    ("closing.py", "POST /finance/closing/{closing_id}/reopen"): ("service", "klaim period_closings (status closed) sebelum JE penutup di-void; finish_set status reopened", "closing_service.reopen_period"),
    ("closing.py", "POST /finance/closing/{closing_id}/reclose"): ("service", "klaim period_closings (status closed) sebelum JE lama di-void & JE baru dibuat; finish_set angka penutup", "closing_service.reclose_period"),
    ("transfers.py", "DELETE /transfers/{transfer_id}"): ("claim", "DELETE: klaim warehouse_transfers (status hidup) sesudah guard, SEBELUM roll dilepas; finish_set status cancelled dalam find_one_and_update"),
    # PM-T4 — terima setoran titipan tunai sales: periksa tanpa tulis → klaim cash_deposits (status diajukan) → niat
    # (id kas tetap) → titipan naik bersyarat + penanda deposit_ids (ulang tidak ganda) → kas tahan-gagal → finish_set.
    ("cash_holdings.py", "POST /cash-deposits/{dep_id}/receive"): ("service", "PM-T4 — klaim cash_deposits berprasyarat status diajukan sebelum titipan (cash_holdings) dinaikkan bersyarat deposited_amount ≤ amount − alokasi dengan penanda deposit_ids; kas lewat create_cash ber-id tetap dari niat; finish_set status diterima", "cash_holding_service.terima_setoran"),
    # Kas & Bank 1 (Tugas 4) — Pindah Dana: periksa tanpa tulis (rekening, periode, akun jurnal, rekonsiliasi) → klaim
    # fund_transfers berprasyarat status → kas lewat create_cash ber-id tetap per `seq` (kirim ulang = kas yang sama) /
    # pembalik kas lewat post_durable → finish_set. Buat (`POST ""`) memakai `_terbit` yang sama.
    ("fund_transfers.py", "POST /{transfer_id}/approve"): ("service", "klaim fund_transfers berprasyarat status menunggu_persetujuan sebelum kas kirim/biaya/terima terbit (id kas tetap per seq); finish_set status dalam_perjalanan/selesai", "fund_transfer_service._terbit"),
    ("fund_transfers.py", "POST /{transfer_id}/receive"): ("service", "klaim fund_transfers berprasyarat status dalam_perjalanan sebelum kas masuk rekening tujuan terbit (id kas tetap seq terima); finish_set status selesai", "fund_transfer_service.terima"),
    ("fund_transfers.py", "POST /{transfer_id}/cancel"): ("service", "klaim fund_transfers berprasyarat status hidup (atau batal yang pembaliknya tertunda) sebelum niat batal ditulis dan tiap kas dibalik lewat post_cash_void tahan-gagal lalu void; gagal → batal_gl_status failed (Posting Gagal), kunci dilepas; finish_set", "fund_transfer_service.batal"),
    # Kas & Bank 2 (C6) — pengajuan kas keluar manual: rute kas manual menulis SATU dokumen per panggilan — pengajuan
    # (id turunan PT + Idempotency-Key, `$setOnInsert`) ATAU kas langsung (`create_cash`, id tetap dari rujukan), tidak
    # pernah keduanya; Setujui = periksa ulang tanpa tulis → klaim berprasyarat status → kas ber-id tetap → finish_set.
    ("cash.py", "POST /cash-transactions"): ("none", "satu tulisan per panggilan: pengajuan cash_out_requests ber-id turunan (PT, Idempotency-Key) lewat $setOnInsert ATAU kas langsung lewat create_cash ber-id tetap dari rujukan; kiriman ulang berkunci sama dijawab pengajuan/kas keluar yang sudah ada dengan isi sama (kas_keluar_langsung_sama; isi lain → 409), tidak pernah keduanya"),
    ("cash_out_requests.py", "POST /{pengajuan_id}/approve"): ("service", "klaim cash_out_requests berprasyarat status menunggu_persetujuan sesudah periksa ulang (rekening, kategori, periode, anggaran) sebelum kas manual terbit lewat create_cash (ref_id = id pengajuan, id kas tetap); kas ditolak → terbit_error, kunci dilepas; finish_set status disetujui", "cash_out_request_service.setujui"),
    ("cash_out_requests.py", "POST /{pengajuan_id}/reject"): ("service", "klaim cash_out_requests berprasyarat status menunggu_persetujuan; kas pengajuan dibaca ulang sesudah klaim (ada → 409, kunci dilepas); finish_set status ditolak", "cash_out_request_service._tutup"),
    # Kas & Bank 3 (C3) — opname kas: setujui/tolak = periksa tanpa tulis → klaim berprasyarat status → kas penyesuaian
    # ber-id tetap (ref_id = id opname) → finish_set. G2-fix (M7 c; tinjauan ulang Z-I3) — Hitung (`POST /api/cash-counts`,
    # jalur kosong — tidak bisa ditulis sebagai kunci 'METODE /path' PK-33 di bawah) kini menulis opname DAN, bila selisih
    # dalam toleransi PT, kas + jurnal: `cash_count_service._bukukan_sendiri` = Aturan Persetujuan dihormati → kunci per
    # rekening `cash_count_locks` (pola petty_float_locks; kalah → opname menunggu orang kedua; kunci yang sama dipegang
    # Setujui & Batal) → di bawah kunci, opname lain di rekening itu yang disimpan/berubah sesudah potret saldo → menunggu
    # → `_bukukan` (urutan keputusan rekening = urutan_potret, klaim cash_counts berprasyarat menunggu_persetujuan, kas
    # ber-id tetap dari rujukan, urutan naik, finish_set); kunci rekening selalu dilepas.
    # Bukti: `backend/tests_mem/test_G2fix_izin_opname_balapan.py`.
    ("cash_counts.py", "POST /{count_id}/approve"): ("service", "klaim cash_counts berprasyarat status menunggu_persetujuan sesudah periksa ulang (penghitung ≠ penyetuju, perlakuan, karyawan, opname pengganti, rekening, jurnal & periode tanggal hitung) sebelum kas penyesuaian terbit lewat create_cash (ref_id = id opname, id kas tetap); kas ditolak → terbit_error, kunci dilepas; finish_set status disetujui (G2-fix M7 c: jalur bersama Setujui & dibukukan sendiri dalam toleransi; putaran 3–4: di bawah kunci rekening cash_count_locks yang sama dengan Batal & pembukuan sendiri; sebelum & sesudah klaim, opname lain belum tuntas (sedang diputus, kas tercatat, batal tertunda) lalu potret basi — urutan keputusan rekening ≠ urutan_potret (opname lama: stempel waktu) — 409; putaran 5: pagar compare-and-set urutan pada nilai yang diperiksa sebelum kas ditulis (gagal → 409 tanpa kas), urutan naik lagi sesudah kas tersimpan = urutan_putus)", "cash_count_service._bukukan"),
    ("cash_counts.py", "POST /{count_id}/reject"): ("service", "penghitung ≠ penolak (kontrol selisih_kas) lalu klaim cash_counts berprasyarat status menunggu_persetujuan; kas opname dibaca ulang sesudah klaim (ada → 409, kunci dilepas); finish_set status ditolak", "cash_count_service.tolak"),
    # Tinjauan akhir KB3 Important 2 — Batal opname (pola fund_transfer_service.batal).
    ("cash_counts.py", "POST /{count_id}/batal"): ("service", "penghitung ≠ pembatal (kontrol selisih_kas) lalu periksa rekonsiliasi, periode & jurnal pembalik tanpa tulisan; klaim cash_counts berprasyarat status disetujui (atau batal yang pembaliknya tertunda) sebelum niat batal ditulis dan kas penyesuaian dibalik lewat post_cash_void tahan-gagal lalu void; kas dibaca ulang sesudah klaim (berbeda → 409, kunci dilepas); gagal → batal_gl_status failed (Posting Gagal); finish_set (G2-fix putaran 4: `batal` memegang kunci rekening cash_count_locks yang sama dengan Setujui & pembukuan sendiri, lalu `_batal`; urutan keputusan rekening naik sesudah pembalikan; putaran 5: opname lain belum tuntas → 409 sebelum & sesudah klaim, pagar compare-and-set urutan sebelum niat batal & pembalik (gagal → 409 tanpa tulisan), diteruskan → urutan selalu naik)", "cash_count_service._batal"),
    ("cash_out_requests.py", "POST /{pengajuan_id}/cancel"): ("service", "klaim cash_out_requests berprasyarat status menunggu_persetujuan; kas pengajuan dibaca ulang sesudah klaim (ada → 409, kunci dilepas); finish_set status dibatalkan", "cash_out_request_service._tutup"),
    ("ar_receipts.py", "POST /ar-receipts/{receipt_id}/void"): ("service", "klaim ar_receipts (status != void) sebelum keputusan selisih/payments SO/kas/deposit dibalik; release bila reverse_decision gagal; finish_set status void", "ar_receipt_service._batalkan_kwitansi"),
    ("inventory.py", "POST /inventory/initial-stock"): ("compensate", "roll baru per permintaan (tak ada dokumen bersama); mutasi+rebuild di try, except → rollback_initial_stock menghapus roll & mutasi yang lahir"),
    ("inbound_receiving.py", "POST /inbound/tasks/{task_id}/resolve-escalation"): ("cas", "find_one_and_update wms_tasks berprasyarat escalation.status != resolved → 409 bila kalah (pola outbound)"),
    # ── FIX-3a (9 Nov 2026) — tabel transisi tugas barang masuk (`services/inbound_task_state.py`) ──────────────
    ("inbound_receiving.py", "POST /inbound/tasks/{task_id}/scan-receive"): ("cas", "FIX-3a: inbound_task_state.transition = find_one_and_update wms_tasks berprasyarat status asal (daftar-izin) + received_qty seperti dibaca → 409 bila kalah; warehouses/cycle_count_sessions hanya DIBACA (validasi bin & pembekuan), audit append-only"),
    ("inbound_receiving.py", "POST /inbound/tasks/{task_id}/escalate"): ("cas", "FIX-3a: inbound_task_state.transition = find_one_and_update wms_tasks berprasyarat status ∈ daftar-izin + bukan dihitung GRN → 409; koleksi lain hanya dibaca (mode GRN) + audit append-only"),
    ("putaway_orders.py", "POST /putaway-orders/{order_id}/confirm-arrival"): ("service", "klaim putaway_orders di service sebelum bulk roll/tag/mutasi; finish_set", "putaway_order_service.confirm_arrival"),
    # ── PREP-C (2026-11-08) — draf otomatis & tiba bertahap per trip ──────────────────────
    ("putaway_orders.py", "POST /putaway-orders/{order_id}/dispatch"): ("service", "klaim putaway_orders (status open) sebelum roll → in_transit_transfer; gagal satu roll → kompensasi roll yang sudah pindah + release; finish_set status in_transit", "putaway_order_service.dispatch"),
    ("putaway_orders.py", "POST /putaway-orders/{order_id}/publish"): ("service", "klaim putaway_orders (status draft + draft_rev) sesudah semua validasi kesiapan, sebelum roll diklaim (active_movement CAS per roll); gagal → klaim roll dilepas + release; finish_set status open", "putaway_draft_service.publish"),
    ("putaway_orders.py", "POST /putaway-orders/{order_id}/arrival-trips"): ("service", "klaim putaway_orders (status open/in_transit/partially_received) sebelum roll/tag/mutasi ber-id deterministik; trip ber-passage_id/client_trip_id idempoten; gagal → release; finish_set status turunan item", "putaway_arrival_service.confirm_arrival_trip"),
    ("putaway_orders.py", "POST /putaway-orders/{order_id}/close"): ("service", "klaim putaway_orders sesudah validasi alasan/aksi, sebelum adopsi roll & sisa → transit/exception; gagal → release; finish_set status akhir", "putaway_arrival_service.close_remaining"),
    ("sales_orders.py", "POST /sales-orders"): ("compensate", "id SO baru per permintaan (tak ada dokumen bersama); roll direservasi lebih dulu dan DILEPAS (release_order_rolls) di except bila insert gagal — kompensasi saga"),
    ("rfid.py", "POST /rfid/ingest"): ("service", "rfid_reads append-only (id baru per baca) + rfid_tags.last_seen idempoten + rfid_devices.status; tidak ada saldo/stok/status dokumen — aman diulang, tak butuh kunci"),
    ("sales_returns.py", "POST /sales-returns/{return_id}/rolls/{roll_id}/transfer-ownership"): ("service", "klaim sales_returns sesudah semua validasi (roll/entitas/E9.3), sebelum roll direservasi/ownership dipindah/JE; release bila CAS roll kalah atau engine gagal; finish_set + $push ownership_transfers", "return_service.transfer_return_roll_ownership"),
    ("transfers.py", "POST /transfers"): ("niat", "PINDAH-1 — niat `buat_pindah` beserta id dan nomor pindahannya ditulis SEBELUM roll pertama ditahan; galat → semua roll dilepas dan niatnya ditutup, mati → diteruskan pelanjutnya", "pindah_gudang.buat+_kerjakan"),
    ("outbound_picking.py", "POST /outbound/tasks/{task_id}/scan-pick"): ("cas", "FIX-3b: _ots.transition (outbound_task_state) = find_one_and_update wms_tasks berprasyarat status ∈ daftar-izin scan_pick + picked_qty sama seperti saat dibaca → 409 STATE_CHANGED bila kalah; SO status diturunkan sesudahnya (idempoten)"),
    # ── FIX-3b (9 Nov 2026) — batal perbaikan saat barang di luar (B2b FLW-OUT-11) ───────────
    ("repair_orders.py", "POST /repair-orders/{ro_id}/receive"): ("service", "G1-I — klaim repair_orders (status sent) sesudah semua validasi + periksa jurnal, sebelum roll/mutasi susut/jurnal biaya; release bila belum ada roll yang berubah, selain itu mark_failed; status done + cabut kunci dalam satu tulisan (_push token)", "repair_order_service.receive"),
    ("repair_orders.py", "POST /repair-orders/{ro_id}/receive-back"): ("none", "FIX-3b: per roll update_one inventory_rolls berprasyarat repair_open = RO & status wip (CAS, ulangan = no-op) + mutasi hanya untuk roll yang benar-benar berubah; status dokumen lewat _push CAS status 'returning' (kalah → RepairError); tanpa saldo uang/jurnal"),
    ("outbound_picking.py", "POST /outbound/tasks/{task_id}/dispatch"): ("service", "klaim wms_tasks (status dispatchable) sesudah validasi qty, sebelum roll dikirim/surat jalan; release bila ship_order_rolls gagal; finish_set status+shipped_qty", "shipment_service._kirim+_jalankan_kirim"),
    ("inbound_receiving_extra.py", "POST /inbound/tasks/{task_id}/qc-decision"): ("service", "klaim wms_tasks (status qc_pending) sesudah validasi qty/grade/disposisi, sebelum roll karantina dikonsumsi/retur/balance; mark_failed bila gagal; finish_set status+jejak QC", "qc_service.process_qc_decision+_jalankan_qc"),
    # ── PREP-F (9 Nov 2026) — printer label CP30EN ──────────────────────────────────────
    ("rfid_printers.py", "POST /rfid/device-jobs/claim"): ("service_cas", "klaim lease per job: find_one_and_update rfid_print_jobs berprasyarat status queued|printing + lease kosong/kedaluwarsa + tanpa item started (pemenang tunggal); redelivery tanpa tulis; sapuan efek tertunda idempoten (tag pending_print→active, label print unik per job+roll, riwayat ber-kunci)", "rfid_printer_protocol.claim_jobs"),
    ("rfid_printers.py", "POST /rfid/print-jobs/{job_id}/items/{item_id}/resolve"): ("service", "update_one rfid_print_jobs berprasyarat $elemMatch item_id+status seperti dibaca (+ arrayFilters sama; modified_count≠1 → 409) SEBELUM efek; PRN-ERP K7: roll pengganti divalidasi sebelum keputusan ditulis; pensiun tag = find_one_and_update berprasyarat status hidup; efek konfirmasi idempoten (apply_item_effects); job cetak ulang lewat create_print_job (EPC baru)"),
    ("rfid_printers.py", "POST /rfid/print-jobs/{job_id}/cancel"): ("service_cas", "PRN-ERP K-A — per item update_one rfid_print_jobs berprasyarat $elemMatch item_id + status pending (kalah dari start printer → tidak dibatalkan, dilaporkan) SEBELUM efek; pensiun tag lahir-di-job = find_one_and_update berprasyarat status pending_print; riwayat tag berkunci (print_cancelled:<job>:<item>) idempoten; refresh_job CAS state_seq", "rfid_print_service.cancel_items"),
    ("rfid_printers.py", "POST /rfid/print-jobs/{job_id}/pindah-printer"): ("service_cas", "G1-B — update_one rfid_print_jobs berprasyarat revision seperti dibaca + tidak ada item started (kalah → 409); lease printer lama dilepas & revision naik di tulisan yang sama, sehingga printer lama tidak bisa memulai label lagi; koleksi lain hanya dibaca + audit append-only", "rfid_printer_tujuan.pindah_printer"),
    ("rfid_printers.py", "POST /rfid/rolls/{roll_id}/replace-tag"): ("service_cas", "tolak bila roll dalam perpindahan / tag masih di item terbuka; G1-B — calon tag pengganti diklaim atom di tag lama (find_one_and_update replacement_tag_id kosong; kalah → tag baru dihapus + 409), tag lama tetap berlaku; penukaran sesudah label terkonfirmasi: CAS inventory_rolls.rfid_tag_id lama → baru lalu pensiun tag lama berprasyarat status hidup, idempoten; gagal di tengah → klaim dilepas", "rfid_service.encode_tag"),
    ("rfid.py", "POST /rfid/tags/encode"): ("service_cas", "insert rfid_tags lalu CAS inventory_rolls (find_one_and_update rfid_tag_id kosong → tag); kalah → tag baru dihapus (kompensasi) + 409 STATE_CHANGED", "rfid_service.encode_tag"),
    ("rfid.py", "POST /rfid/print-jobs"): ("service_cas", "Review A–D I-1/N-1/N-3: tiap tag ber-EPC dipesan ATOM untuk job (find_one_and_update rfid_tags berprasyarat status hidup + print_job_id kosong + tanpa penanda bukti chip; kalah → roll dilewati); roll tanpa tag: encode_tag (CAS rfid_tag_id kosong) — kalah 400/409 → roll dilewati (N2-5) — lalu pesanan CAS kosong; pesanan diperpanjang & diperiksa ulang (matched_count) tepat sebelum sisip, yang hilang dilewati (N2-3); tautan basi dilepas CAS rfid_tag_id lama; job disisipkan sekali (id dibuat dulu); gagal di tengah → tag baru dicabut + pesanan job dilepas; pesanan dilepas refresh_job saat item tertutup (terbukti di MongoDB asli: tests/test_rfid_abcd_balapan_cetak.py). Batas jaminan 'tidak ada dua job ber-EPC sama': pesanan yatim diambil alih sesudah RESERVATION_ORPHAN_S; bukti chip yang lahir DI LUAR printer sesudah job antre ('Tag sudah ditulis' ditolak 409, C5/gerbang) ditangkap start_items CHIP_PROVEN (N2-1)", "rfid_print_service.reserve_tag"),
    ("rfid.py", "DELETE /rfid/tags/{tag_id}"): ("service_cas", "DELETE: find_one_and_update rfid_tags berprasyarat status active → retired; kalah → 409; roll dilepas hanya bila rfid_tag_id masih menunjuk tag ini (idempoten)", "rfid_service.retire_tag"),
    ("wms.py", "POST /wms/tasks/{task_id}/advance"): ("cas", "find_one_and_update wms_tasks berprasyarat status == status saat dibaca → 409 STATE_CHANGED; jalur dispatched didelegasikan ke dispatch_task (klaim sesi 12)"),
    ("rfid.py", "POST /rfid/verify-sessions/{session_id}/complete"): ("service", "klaim rfid_verify_sessions (status open) sesudah validasi scope/status, sebelum print job & journey ditulis; mark_failed bila gagal; finish_set status completed", "rfid_print_service.complete_verify"),
    ("rfid.py", "POST /rfid/cycle-count/{session_id}/complete"): ("service", "klaim rfid_verify_sessions (status open) sesudah validasi; insert rfid_cycle_counts lalu finish_set sesi → klik ganda/balapan hanya satu CC", "cycle_count_service.complete"),
    ("rfid.py", "POST /rfid/roll-scans"): ("service", "POST: roll_scans append-only (id baru per pindai) + inventory_rolls.last_scan CAS 'hanya maju' (last_scan.at < at) — idempoten via Idempotency-Key; tak ada saldo/status dokumen"),
    ("bank_reconciliation.py", "POST /bank-reconciliation/lines/{line_id}/book-charge"): ("service", "G3-E1 — pintasan catat dari mutasi: periksa (periode, akun, baris jurnal) tanpa tulisan → klaim bank_statement_lines (status unmatched) → kas id tetap + jurnal tahan-gagal → tautan; gagal → release; finish_set", "bank_line_booking_service.bukukan_langsung"),
    ("bank_reconciliation.py", "POST /bank-reconciliation/lines/{line_id}/catat"): ("service", "G3-E1 — catat dari mutasi: periksa jenis tanpa tulisan → klaim bank_statement_lines (status unmatched) → kas/dokumen id tetap dari id baris + jurnal tahan-gagal → tautan; gagal → release; finish_set", "bank_line_booking_service.bukukan_langsung"),
    ("bank_reconciliation.py", "POST /bank-reconciliation/lines/{line_id}/holding"): ("service", "POST: klaim bank_statement_lines (bukan matched/holding) sesudah validasi arah/status, sebelum kas titipan+jurnal; finish_set status holding", "bank_recon_service.to_holding"),
    ("bank_reconciliation.py", "POST /bank-reconciliation/lines/{line_id}/holding/allocate"): ("service", "klaim bank_statement_lines (status holding) sesudah validasi Σ alokasi, AR+jurnal per alokasi di dalam klaim; mark_failed bila gagal; finish_set holding_remaining", "bank_recon_service.allocate_holding"),
    ("bank_reconciliation.py", "POST /bank-reconciliation/lines/{line_id}/holding/cancel"): ("service", "klaim bank_statement_lines (status holding) sesudah validasi, sebelum kas void + jurnal balik; finish_set status unmatched", "bank_recon_service.cancel_holding"),
    ("access_review.py", "POST /access/role-reality/{user_id}/apply"): ("service", "dua tulisan idempoten: users.role (update_user) + sesi dicabut (delete_many); pengulangan → 400 'peran sudah sama'; tidak ada saldo/stok"),
    ("entities.py", "POST /entities"): ("service", "POST: id badan usaha baru per permintaan; insert lalu seed COA (idempoten) + upsert system_settings; sinkron partner grup best-effort — tak ada saldo bersama, aman diulang"),
    ("entities.py", "POST /entities/{entity_id}/archive"): ("service_cas", "find_one_and_update business_entities berprasyarat status ≠ archived → 409 STATE_CHANGED; sesi pengguna dicabut idempoten (delete_many)", "entity_lifecycle_service.archive_entity"),
    # ── KP-T6 (14 Nov 2026) ──
    ("pdf.py", "POST /branding/{entity_id}/identity"): ("service", "validasi Profil PT (400) SEBELUM menulis; klaim = update_one document_branding berprasyarat identity_resolved_at kosong (kalah → 409, tanpa tulisan lain); baru sesudah menang $set isian Profil PT (idempoten, nilai sama bila diulang) + jejak append-only — tak ada saldo/stok"),
    ("config.py", "POST /impact-apply"): ("service", "klaim products sesudah validasi alasan/cakupan (ImpactError), master + SO ditulis ulang di dalam klaim; mark_failed bila gagal; release di finally", "config_impact_service.apply"),
    ("auth.py", "POST /auth/password"): ("service_cas", "ganti sandi sendiri: tulisan users bersyarat sandi tersimpan (kalah = 409), baru sesi lain dihapus", "kata_sandi_service.ganti_sendiri"),
    ("auth.py", "POST /auth/login"): ("service", "login_attempts + sessions + users(last_login): tulisan independen, tidak ada saldo/stok — aman diulang"),
    ("categories.py", "PATCH /product-categories/{category_id}"): ("claim", "PATCH: klaim product_categories sesudah validasi nama/duplikat, sebelum products.update_many (rename kaskade); mark_failed bila gagal; finish_set"),
    ("special_orders.py", "POST /special-orders/{order_id}/convert-to-so"): ("claim", "klaim special_orders (linked_sales_order_id kosong) sesudah validasi status/SKU, sebelum SO lahir; release bila create_order gagal; finish_set tautan SO"),
    ("wms.py", "POST /wms/tasks/outbound-from-order/{order_id}"): ("service", "klaim sales_orders sesudah validasi status, sebelum tugas outbound lahir (cek 'belum ada tugas' + insert tak lagi bisa balapan), dengan niat (G7-T2)", "fulfillment_status.lahirkan_tugas"),
    # ── PREP-B (8 Nov 2026) — pendaftaran awal gedung (opname awal RFID) ──
    ("initial_registration.py", "POST /registration/sessions/{sid}/approve"): ("service", "klaim cycle_count_sessions (status pending_approval) sebelum roll baru dibuat / roll lama dipakai ulang atau dihapus, tag ditautkan & jurnal per produk; langkah idempoten (id roll deterministik, catatan operasi bertahap, jurnal per source_id); gagal → release agar pengulangan melanjutkan; finish_set", "initial_registration_approve.approve"),
    ("initial_registration.py", "POST /registration/sessions/{sid}/reject"): ("service_cas", "find_one_and_update cycle_count_sessions berprasyarat status terbuka & tanpa saga_lock → rejected + pembekuan dilepas; baris draf dibatalkan sesudahnya (update_many idempoten, tanpa saldo)", "initial_registration_service.reject"),
    # ── Sesi 18 — ratchet ke 0 ──
    ("esign.py", "POST /request"): ("service", "POST: hanya esign_requests yang ditulis (id baru per permintaan); sample_requests/wms_tasks cuma DIBACA untuk hash dokumen — tak ada saldo/status bersama"),
    ("esign.py", "POST /verify"): ("service", "klaim esign_requests (status pending) sesudah OTP tervalidasi, sebelum document_signatures ditulis; mark_failed bila hash gagal; finish_set status verified", "esign_service.verify_and_sign"),
    ("fixed_assets.py", "POST /fixed-assets/run-depreciation"): ("service_cas", "per aset: find_one_and_update berprasyarat status + depreciation_periods $ne periode ($addToSet) — kalah → dilewati; entri+JE hanya oleh pemenang", "fixed_asset_service.run_depreciation"),
    ("hr_payroll.py", "POST /hr/payroll/runs"): ("service", "POST: run baru per permintaan; balapan run kedua untuk entitas+periode sama → run milik permintaan ini dihapus & run lain dikembalikan; slip gagal → rollback_run (kompensasi saga)"),
    ("input_tax.py", "POST /input-tax-invoices"): ("claim", "POST: klaim vendor_bills (input_faktur_status bukan aktif) sesudah validasi NSFP/dedupe, sebelum tax_invoices_in lahir; release bila insert gagal; finish_set penanda bill"),
    ("input_tax.py", "POST /input-tax-invoices/{fpm_id}/cancel"): ("claim", "klaim tax_invoices_in (status != cancelled) sesudah validasi alasan, sebelum bill dilepas; finish_set status cancelled"),
    ("inventory.py", "POST /inventory/putaway"): ("service", "putaway_roll: roll.bin_id di-set idempoten + inventory_movements putaway qty 0 (jejak, bukan saldo) — aman diulang, tak butuh kunci"),
    ("landed_cost.py", "POST /landed-costs/{voucher_id}/approve"): ("claim", "klaim landed_cost_vouchers (status pending) sesudah validasi peran/roll target, sebelum HPP roll ditulis; mark_failed bila alokasi gagal; finish_set applied"),
    ("landed_cost.py", "POST /landed-costs/{voucher_id}/pay"): ("claim", "klaim landed_cost_vouchers (status applied) sesudah validasi sisa, sebelum kas+GL lahir; mark_failed bila kas gagal; finish_set + $inc amount_paid"),
    ("makloon_orders.py", "POST /makloon-orders/{mko_id}/receive"): ("service", "klaim makloon_orders sesudah validasi qty/lot, sebelum roll input dikonsumsi/tagihan jasa/lot output; replace_one tanpa saga_lock + release", "makloon_order_service.receive_step"),
    ("makloon_orders.py", "POST /makloon-orders/{mko_id}/record-service"): ("service", "klaim makloon_orders sesudah validasi biaya, sebelum vendor_bills jasa lahir; replace_one tanpa saga_lock + release", "makloon_order_service.record_service_step"),
    ("outbound_picking.py", "POST /outbound/loading-check/{session_id}/complete"): ("service", "klaim rfid_verify_sessions (status open) sesudah validasi jenis/scope, sebelum sales_orders.loading_check ditulis; finish_set completed", "loading_check_service.complete"),
    ("product_templates.py", "DELETE /product-templates/{template_id}"): ("service", "DELETE: klaim product_templates sebelum varian dilepas (update_many); release bila detach gagal; delete_one mencabut dokumen beserta kuncinya", "product_template_service.delete_template"),
    ("rfq.py", "POST /rfqs/{rfq_id}/award"): ("service", "klaim rfqs (status open) sesudah validasi mode/harga, sebelum PO lahir; release bila belum ada PO, mark_failed bila PO parsial (diteruskan dari niat di kuncinya, id PO per pemasok tetap); finish_set awarded", "rfq_service.award_rfq+_tetapkan"),
    ("rnd.py", "POST /rnd/samples/{sample_id}/issue-material"): ("service_cas", "find_one_and_update inventory_rolls berprasyarat status + length_remaining sama seperti saat dibaca → kalah = RndError; JE gagal → mutasi & roll dipulihkan (kompensasi pra-eksisting)", "rnd_sample_service.issue_material"),
    ("sales_orders_extra.py", "POST /sales-orders/{order_id}/mark-delivered"): ("cas", "_transition CAS status shipped → done (409 bila kalah); deliver_order_rolls idempoten (set status delivered pada roll order)"),
    ("sales_returns.py", "POST /sales-returns/{return_id}/create-purchase-return"): ("service", "klaim sales_returns (linked_purchase_return_id kosong) sesudah validasi roll/supplier, sebelum purchase_returns lahir; release bila gagal; finish_set tautan", "purchase_return_service.create_from_sales_return"),
    ("so_approvals.py", "POST /sales-orders/{order_id}/request-credit-approval"): ("claim", "klaim sales_orders sesudah validasi status/duplikat pending, sebelum credit_overrides lahir; finish_set credit_hold"),
    ("purchase_requisitions.py", "POST /purchase-requisitions"): ("none", "PR lahir lebih dulu sebagai satu dokumen; tautan ke barang pesanan khusus = update_one special_orders berprasyarat pr_id barang seperti dibaca (PR bersamaan: yang pertama yang tercatat), tanpa saldo/stok/jurnal (special_order_beli.tautkan_pr)"),
    ("special_orders.py", "POST /special-orders/{order_id}/create-pr"): ("claim", "klaim special_orders (berprasyarat status) sesudah validasi status/gudang, lalu barang yang belum punya PR dibaca ulang di dalam klaim sebelum PR lahir (G1-H: PR per barang); release bila create_requisition gagal; finish_set tautan PR"),
    ("special_orders.py", "POST /special-orders/{order_id}/create-sku"): ("service", "klaim special_orders (linked_product_id kosong) sesudah validasi, sebelum products lahir; release bila insert gagal; finish_set tautan SKU", "special_order_service.create_sku_from_special_order"),
    ("users.py", "POST /users"): ("service", "POST: users baru per permintaan; hr_employees.user_id gagal → akun yang baru lahir dihapus (kompensasi saga); tak ada saldo bersama"),
    ("users.py", "PATCH /users/{user_id}"): ("service", "PATCH: users $set + hr_employees.user_id (idempoten, tautan satu arah) + sesi dicabut (delete_many) — tulisan independen tanpa saldo/stok, aman diulang"),
    ("warehouse_sites.py", "POST /warehouse-sites/seed-blueprint"): ("service", "POST seed: warehouses/warehouse_sites di-upsert per kode (idempoten) — pengulangan tidak menggandakan; tak ada saldo"),
    # ── FIX-6 (keputusan pemilik 10 Nov 2026) — penanda "minta inspeksi" saat penerimaan ─────────────
    ("inbound_receiving_extra.py", "POST /inbound/tasks/{task_id}/inspection-request"): ("cas", "FIX-6: find_one_and_update wms_tasks berprasyarat status ∈ (belum lepas karantina) → 409 bila kalah; penanda yang sama ditempel ke roll tugas (update_many idempoten, nilai sama bila diulang) + audit append-only; tanpa saldo/stok"),
    # ── PREP-A (K-OPN-06, 9 Nov 2026) — lembar perbaikan master produk ─────────────────────
    ("master_governance.py", "POST /master-governance/cleanup/apply"): ("service", "rencana batch durable (status planned) → klaim master_cleanup_batches sesudah validasi+tanda tangan pratinjau; per baris CAS produk (status/updated_at/belum digantikan seperti dibaca), produk baru insert ber-SKU unik + kompensasi; finish_set status applied", "master_cleanup_service.apply_cleanup"),
    ("master_governance.py", "POST /master-governance/cleanup/batches/{batch_id}/rollback"): ("service", "klaim master_cleanup_batches (status applied*) sesudah validasi alasan/peran; tiap baris dibalik dengan CAS last_cleanup_batch + nilai sesudah; produk yatim dipindai dari penanda batch; finish_set rolled_back", "master_cleanup_service.rollback_cleanup"),
    # ── PK-33 (14 Nov 2026) — penggolongan endpoint yang muncul sesudah pencacah & kunci diperbaiki ─────────────────
    # Golongan 1 — sudah berklaim/CAS (dicatat, kode tidak diubah).
    ("cycle_count.py", "POST /cycle-count/sessions/{session_id}/roll-finalize"): ("claim", "PK-33: klaim cycle_count_sessions (status open) sesudah validasi izin/cakupan PT/spesifikasi roll/alasan/periode buku, sebelum penyesuaian roll, hapus roll hilang & roll temuan; mark_failed bila gagal; release bila ada roll yang harus dihitung ulang; finish_set status approved*"),
    ("sales_return_exceptions.py", "POST /sales-returns/{return_id}/replacement-order"): ("service", "PK-33 + G6-C: di bawah kunci pesanan asal, klaim sales_returns berprasyarat masih ada roll Tukar Barang yang menunggu, dengan niat berisi id pesanan yang akan lahir; dilepas bila gagal sebelum pesanannya lahir, selain itu diteruskan", "return_replacement_service.buat+_jaga"),
    ("sales_returns.py", "POST /sales-returns/{return_id}/settle"): ("service", "PK-33: klaim sales_returns berprasyarat status seperti dibaca di settle_return sesudah assert_transition + pemeriksaan rekening, sebelum stok/nota kredit/kas; finish_set; tulisan router sesudahnya ($set decision/return_type nilai sama) idempoten — jalur nota kredit milik PK-32", "return_service.settle_return"),
    ("vendor_bills.py", "POST /vendor-bills/{bill_id}/payments/{payment_id}/void"): ("service", "G6-C putaran perbaikan 1 + G6-A putaran perbaikan 1 — SATU layanan batal bayar tagihan: PERIKSA (X-1, alasan, niat selesai, selisih/uang muka, kas belum dicocokkan, periode & baris pembalik kas_void_klaim.periksa_pembalik) → klaim saga vendor_bills berprasyarat $elemMatch pembayaran belum batal (kalah → 409) → kas diklaim bersyarat + pembalik post_durable(raise_on_fail) lewat kas_void_klaim.batalkan (gagal → kas dipulihkan, release, 409, tagihan tidak dibuka) → pembayaran ditandai batal bersyarat token kunci + $unset saga_lock; sync_po_billing idempoten", "bill_payment_void_service.jalankan"),
    ("goods_receipts.py", "POST /goods-receipts"): ("service_cas", "PP-07: kedatangan ditulis, lalu tiap PO-nya ditandai update_one bersyarat supplier_id = pemasok kedatangan dan status PO masih terbuka; matched_count 0 → kedatangannya dibatalkan dan 409. Pergantian pemasok yang masih berjalan kalah karena updated_at PO-nya berubah. Uji: scripts/uji_mati/retur_ppn.py buka", "goods_receipt_service.create_grn"),
    ("goods_receipts.py", "POST /goods-receipts/{grn_id}/start-count"): ("service_cas", "PK-33: CAS goods_receipts status review + versi (`cas(grn, [review], expected_version)`) → 409; tugas PO diambil find_one_and_update berprasyarat status hidup + grn_active_id kosong/sama, kalah → tugas dilepas + GRN kembali review + 409", "goods_receipt_service.start_count"),
    ("cutting.py", "POST /tasks/{task_id}/receive"): ("service_cas", "PK-33: find_one_and_update wms_tasks berprasyarat status bukan terminal + cutting_handoff.received_at kosong (pemenang tunggal); timeline SO $push & alokasi $set hanya oleh pemenang; transfer lintas gedung dipakai ulang bila sudah ada (CAS transfer_ref roll)", "cutting_service.receive"),
    ("purchase_orders.py", "POST /purchase-orders/{po_id}/approve"): ("cas", "PK-33: find_one_and_update(_cas) — filter bernama berprasyarat status waiting_approval + tingkat berjalan + versi → 409 bila kalah; tugas penerimaan hanya oleh pemenang (dedupe per produk), close_amendment_tasks CAS per tugas, notifikasi idempoten"),
    ("purchase_orders.py", "POST /purchase-orders/{po_id}/amend"): ("service_cas", "PK-33: update_one(_cas) berprasyarat status + updated_at + tingkat seperti dibaca, modified_count 0 → 409 SEBELUM tugas 0-diterima dihapus; router sesudahnya: close_amendment_tasks CAS per tugas, tugas penerimaan dedupe per produk. PP-07: di bawah kunci sisa kontrak berjumlah", "po_amendment_service._terapkan"),
    ("client_dataset.py", "POST /batches/{batch_id}/rollback"): ("service_cas", "PK-33: find_one_and_update client_dataset_imports berprasyarat status committed|failed → rolling_back (pemenang tunggal) sebelum templat/produk/item pemasok dipulihkan ke potret before; pembatalan berurutan dari impor terakhir dicek lebih dulu", "client_dataset_service.rollback"),
    ("makloon_orders.py", "POST /makloon-orders/{mko_id}/steps/{seq}/service-invoice"): ("service_cas", "MP-T4b: update_one vendor_bills berprasyarat status awaiting_invoice → posted, modified_count 0 → 409 (pemenang tunggal) SEBELUM langkah SPK ditandai cocok ($set idempoten) dan jurnal faktur lewat post_durable (idempoten per tagihan). G6-B: CAS itu dipindah ke pelaksana bersama `_jalankan_cocok` (dipakai juga pengajuan selisih yang disetujui); pengajuan selisih = update_one berprasyarat status awaiting_invoice + tanpa pengajuan menunggu", "makloon_ap_service._jalankan_cocok"),
    ("makloon_orders.py", "POST /makloon-orders/{mko_id}/steps/{seq}/partial-receipts/{grn_id}/cancel"): ("service_cas", "PK-33: update_one makloon_orders berprasyarat tanpa saga_lock + $elemMatch langkah issued berisi kiriman ini belum posted, modified_count 0 → 409; GRN dibatalkan update_one berprasyarat status closed (ulangan = no-op)", "makloon_order_service.cancel_partial_receipt"),
    ("customers.py", "POST /customers/{customer_id}/merge"): ("service_cas", "PK-33: kunci gabung = update_one customers sumber berprasyarat status != merged + merge_lock kosong, modified_count 0 → 409, SEBELUM dokumen dipindah (update_many customer_id, $set nilai sama bila diulang); tulisan akhir status merged + $unset merge_lock", "customer_merge_service.merge"),
    ("hr_payroll.py", "POST /hr/payroll/runs/{run_id}/recalculate"): ("service_cas", "PK-33: find_one_and_update hr_payroll_runs berprasyarat status draft + recalc_claim kosong (pemenang tunggal) sebelum slip diganti di tempat (id & nomor tetap); recalc_claim dicabut di finally", "hr_payroll_service.recalculate_run"),
    ("master_governance.py", "POST /master-governance/batches/{batch_id}/rollback"): ("service_cas", "PK-33: find_one_and_update master_governance_batches berprasyarat status applied|applying → rolling_back (pemenang tunggal); tiap produk dibalik CAS field == after + last_governance_batch batch ini", "master_governance_service.rollback_batch"),
    ("transfers.py", "POST /transfers/{transfer_id}/exceptions/{exc_id}/resolve"): ("service", "PINDAH-1 — klaim warehouse_transfers berniat (`transfer_return`) sesudah semua validasi; roll dikembalikan CAS (`roll_state.transition`: status/gudang/komitmen seperti dibaca), mutasi, saldo, catatan, dan status pindahannya diteruskan bila mati", "transfer_receipt_service.resolve"),
    # Golongan 2 — tulisan aman diulang & aman berbalapan (alasan MENGAPA per baris).
    ("inspections.py", "POST /inspections/{ins_id}/lines/{line_id}/mdq-cut"): ("none", "PK-33: kunci idempotensi mdq_cuts `_id` = inspeksi:baris (sisip-bila-belum-ada; kembar → 409, posted → jawaban ulang tanpa tulis); pengurangan roll update_one berprasyarat status + panjang bebas ≥ qty (kalah → catatan pending dihapus + 409); jurnal hapus-buku per source_id mdq:<kunci>"),
    ("sales_returns.py", "POST /sales-returns"): ("none", "PK-33: id retur baru per permintaan; kunci per SO = insert return_create_locks `_id` = order_id (kembar → 400 'sedang disimpan') membungkus cek batas retur + pembuatan, dilepas di finally — dua retur bersamaan untuk SO yang sama tidak bisa sama-sama lolos cek batas"),
    ("inventory.py", "POST /inventory/rolls/{roll_id}/fix-location"): ("none", "PK-33: satu roll — bin ditulis lewat penulis bin tunggal putaway_roll/place_roll (CAS bin & gudang seperti dibaca, qty tidak berubah) atau dikosongkan ($set nilai sama); location_corrections = jejak tambah-saja; tidak ada saldo/stok/status dokumen"),
    ("design_gallery.py", "PUT /design-gallery/{gallery_id}"): ("none", "PK-33: $set field master satu dokumen design_gallery + timeline tambah-saja; sync_products menulis ulang turunan desain di SKU dari dokumen desain terbaru (update_many $set nilai yang sama bila diulang) — tidak ada saldo/stok/status bisnis"),
    ("access_roles.py", "PATCH /roles/{rid}"): ("none", "PK-33: tulisan pengaturan peran ($set level/izin/sifat/label ke custom_roles + permission_settings) — mengulang PATCH yang sama menulis nilai yang sama; tidak ada saldo/stok/dokumen bisnis. Sisa di luar INV-ATOMIC-01: matriks disimpan utuh, dua PATCH peran berbeda bersamaan bisa saling menimpa"),
    ("access_roles.py", "DELETE /roles/{rid}"): ("none", "PK-33: hapus peran kustom + $unset pengaturan per peran (idempoten; ulangan → 400 karena peran sudah tidak ada); ditolak 409 selama masih ada akun berperan itu; tidak ada saldo/stok/dokumen bisnis"),
    ("warehouses.py", "PUT /warehouses/{warehouse_id}/structure"): ("none", "PK-33: $set zones satu dokumen gudang + location_migrations jejak tambah-saja (lahir hanya bila bin berisi berubah; ulangan isi sama → tanpa perubahan → tanpa jejak baru); bin berisi roll/tugas tidak bisa dihapus (409); tidak ada saldo/stok"),
    ("warehouses.py", "PATCH /warehouses/{warehouse_id}"): ("none", "PK-33: $set field master gudang (find_one_and_update satu dokumen); zona lewat jalur struktur berpenjaga save_warehouse_structure (jejak migrasi tambah-saja); ulangan menulis nilai sama; tidak ada saldo/stok"),
    ("handheld.py", "POST /tag-writes/{write_id}/confirm"): ("none", "PK-33 · H7 (RFID, kode tidak diubah): idempoten per client_request_id lewat `once(...)`; niat tulis confirmed → jawaban ulang tanpa tulis; tag baru lewat rfid_service.encode_tag (CAS rfid_tag_id kosong, kalah → 409 + tag lama dipulihkan); niat ditutup update_one berprasyarat status pending; tanpa saldo/stok"),
    ("outbound_picking.py", "POST /outbound/so/{order_id}/loading-check/simulate-tags"): ("none", "PK-33 · H7 (RFID, kode tidak diubah): hanya saat mode simulasi RFID menyala (selain itu 409); tiap roll SO tanpa tag hidup di-encode lewat rfid_service.encode_tag (CAS rfid_tag_id kosong → yang kalah 409); ulangan melewati roll yang sudah bertag hidup; tanpa saldo/stok/status dokumen"),
    ("master_governance.py", "POST /master-governance/batches"): ("none", "PK-33: batch baru (id acak) per permintaan dengan rencana durable dulu; tiap produk diubah update_one CAS field == nilai pratinjau (kalah → tidak masuk changes batch itu), jadi dua eksekusi bersamaan tidak mengubah satu produk dua kali; tidak ada saldo/stok"),
    ("special_orders.py", "POST /special-orders/{order_id}/fulfillment/{item_key}/route"): ("none", "PK-33: jalur sama → jawaban tanpa tulis; update_one special_orders berprasyarat versi jalur item (matched 0 → 409) SEBELUM PR lama dibatalkan, jadi hanya pemenang yang membatalkan PR (cancel_requisition berpenjaga status; $set source_item_key nilai sama)"),
    # Golongan 4 — klaim ditambahkan PK-33 (uji: tests_mem/test_PK33_atomisitas.py U7/U9; lapis A tests/test_bp_PK33_klaim_bersamaan.py U8).
    ("sales_returns.py", "POST /sales-returns/{return_id}/roll-settlement/back-shipment"): ("service", "PK-33 (golongan 4): klaim sales_returns berprasyarat roll yang dikirim masih back_pending, sesudah validasi, sebelum nomor + surat jalan lahir; mark_failed bila gagal; finish_set back_pending False + nomor surat jalan", "return_roll_settlement_service.back_shipment"),
    ("hr_leave.py", "POST /hr/leave-requests"): ("service", "PK-33 (golongan 4): klaim hr_employees sesudah validasi isian, sebelum cek tabrakan tanggal + reservasi saldo (CAS $inc pending) + sisip pengajuan; kunci milik pemanggil dilepas di finally (semua tulisan bisa dihitung ulang dari pengajuan)", "hr_leave_service.submit_leave"),
    ("hr_leave.py", "POST /hr/leave-requests/me"): ("service", "PK-33 (golongan 4): layanan sama dengan pengajuan oleh HR — klaim hr_employees sesudah validasi isian, sebelum cek tabrakan + reservasi saldo + sisip; dilepas di finally", "hr_leave_service.submit_leave"),
    # LB-T4 — Lapor Bayar: keputusan Finance atas laporan (uji: tests_mem/test_LB4_putus.py, terima ganda/bersamaan).
    ("payment_reports.py", "POST /payment-reports/{report_id}/terima"): ("service_cas", "LB-T4: find_one_and_update payment_reports berprasyarat status menunggu (atau memproses dengan klaim basi) → memproses ber-token (kalah → 409) SEBELUM create_receipt; kwitansi dicari dulu lewat rujukan balik payment_report_id (ada → dipakai, tidak menerbitkan kedua); gagal → kembali menunggu bersyarat token; selesai → diterima bersyarat token", "payment_report_service._klaim"),
    ("payment_reports.py", "POST /payment-reports/{report_id}/tolak"): ("service_cas", "LB-T4: find_one_and_update payment_reports berprasyarat status menunggu → ditolak (kalah → 409); tanpa uang, hanya notifikasi + audit sesudahnya", "payment_report_service.tolak"),
    # G5-B (E7 + VB-4) — bayar Uang Muka Pemasok (uji: tests_mem/test_G5B_T3_bayar_ump.py U1/U3/U4/U6).
    ("supplier_prepayments.py", "POST /supplier-prepayments/{ump_id}/return"): ("service", "G5-B T7: PERIKSA tanpa tulisan lalu klaim supplier_prepayments berprasyarat status paid SEBELUM NIAT pemakaian `kembali` (id tetap dari kunci; kunci kolam uang muka bersyarat versi, kalah → batal + 409) dan kas masuk (create_cash id tetap); finish_set bersyarat token, release bila gagal", "supplier_prepayment_service.kembalikan+_jalankan_kembali"),
    ("supplier_prepayments.py", "POST /supplier-prepayments/{ump_id}/forfeit"): ("service", "G5-B T7: PERIKSA (izin, kontrol dua orang, akun beban, jurnal dry_run) tanpa tulisan lalu klaim supplier_prepayments berprasyarat status paid SEBELUM NIAT pemakaian `hangus` (kunci kolam bersyarat versi, kalah → batal + 409); jurnal lewat post_durable (Posting Gagal); finish_set bersyarat token", "supplier_prepayment_service.hanguskan+_jalankan_hangus"),
    ("supplier_prepayments.py", "POST /supplier-prepayments/{ump_id}/pay"): ("service", "G5-B T3: PERIKSA tanpa tulisan (izin per jenis hutang, status, rekening, periode, akun) lalu klaim supplier_prepayments berprasyarat status approved + versi bacaan SEBELUM kas lahir; kas id tetap dari rujukan (create_cash); finish_set status paid bersyarat token; baris mutasi diklaim sebelum uang bergerak", "supplier_prepayment_service.bayar+_jalankan_bayar"),
    # GRG-T4 — batal cek muat C5 daftar kirim makloon (uji: tests_mem/test_GRG4_cek_muat.py U9).
    ("makloon_daftar_kirim.py", "POST /makloon-orders/{mko_id}/steps/{seq}/issue-plan/check/cancel"): ("service_cas", "GRG-T4: find_one_and_update rfid_verify_sessions berprasyarat status open + tanpa saga_lock → cancelled (sedang diklaim `selesai` → 409); daftar update_one berprasyarat status loading + session_id → draft; ulangan → 409 CEK_MUAT_TIDAK_BERJALAN; tanpa stok/uang/jurnal", "makloon_cek_muat.batal_cek"),
    # RQC — retur QC dua tahap (uji: tests_mem/test_RQC1_pemeriksaan_awal.py U4/U5/U8).
    ("sales_returns_qc2.py", "POST /sales-returns-precheck"): ("none", "RQC-T1: id retur baru per permintaan (tanpa saldo/stok/jurnal); semua roll & kelompok diperiksa dulu (toko, PT & status pesanan, perkiraan, sakelar PT, batas klaim per SO) sebelum tulisan pertama; tiap retur per SO lahir lewat return_service.create_return di bawah kunci per SO return_create_locks `_id` = order_id (kembar → 400 'sedang disimpan', dilepas di finally) — dua sesi bersamaan atas roll yang sama tidak bisa sama-sama lolos batas klaim roll"),
    # G6-C — ajukan retur satu kali isi (uji: tests_mem/test_GB_G6-C_retur_ringkas.py).
    ("sales_returns_form.py", "POST /sales-returns-form"): ("none", "G6-C: id retur baru per permintaan (tanpa saldo/stok/jurnal); alasan, permintaan, alamat, foto, dan jumlah diperiksa dulu di bawah order_lock per pesanan, lalu SATU insert lewat return_service.create_return (kunci per SO return_create_locks `_id` = order_id, kembar → 400) — langsung menunggu persetujuan, jadi tidak ada retur setengah jadi; kiriman ulang diputar oleh Idempotency-Key; foto dihapus bila returnya tidak lahir"),
    # RQC-T3 — pemegang barang (uji: tests_mem/test_RQC3_pemegang.py U1, U5, U6 serentak → satu kejadian AMB).
    ("sales_returns_qc2.py", "POST /sales-returns/{return_id}/qc2/pickup"): ("service_cas", "RQC-T3: return_custody_service.pickup → journey.scan tahap picked_up: find_one_and_update sales_returns berprasyarat status + journey_rev (CAS) → kalah 409; roll yang sudah tidak di pelanggan → 409 BARANG_TIDAK_DI_TEMPAT; roll inventori tidak disentuh (belum masuk stok); refresh_goods_stage CAS goods_rev", "return_journey_service.scan"),
    ("sales_returns_qc2.py", "POST /sales-returns/{return_id}/qc2/return-to-customer"): ("service_cas", "RQC-T3: return_custody_service.return_to_customer → journey.scan tahap returned: CAS sales_returns berprasyarat status + journey_rev SEBELUM karantina retur roll itu dibalik (return_intake_service.reverse idempoten: hanya state received + CAS roll_state); kalah → 409 tanpa tulisan turunan", "return_journey_service.scan"),
    # RQC-T5 — tandai hilang (uji: tests_mem/test_RQC5_transit.py U5/U6, test_RQC5_transit_b.py U11/U12).
    # RQC-T6 — kiriman retur ke Rancamalang (uji: tests_mem/test_RQC6_kiriman_ongkir.py U3 serentak → satu roll satu
    # kiriman, U4; test_RQC6_kiriman_ongkir_b.py U6, U7, U13).
    ("return_manifests.py", "POST /sales-returns-manifests"): ("none", "RQC-T6: kiriman draf baru ber-id acak + nomor KRT- dari deret atomik next_doc_number; belum menyentuh retur, roll, stok, maupun jurnal — kirim ulang hanya membuat draf kosong lain yang bisa dibatalkan, tidak ada saldo/status bersama"),
    ("return_manifests.py", "POST /sales-returns-manifests/{manifest_id}/rolls"): ("service", "RQC-T6: semua roll diperiksa dulu (retur qc2, PT, masih ditunggu, di asal, belum terkunci) lalu klaim return_manifests berprasyarat status draft; kunci roll = CAS sales_returns.manifest_rolls.<roll> $exists False per retur (kalah 409 ROLL_SUDAH_DI_KIRIMAN, kunci yang sudah diambil dilepas); finish_set + $push roll; galat → kompensasi + release", "return_manifest_service.add_rolls"),
    ("return_manifests.py", "DELETE /sales-returns-manifests/{manifest_id}/rolls/{roll_id}"): ("service", "RQC-T6: hanya draft & roll belum berangkat (diperiksa sebelum klaim); klaim return_manifests berprasyarat draft → lepas kunci roll milik kiriman ini (update_one bersyarat manifest_id) → finish_set + $pull; galat → release", "return_manifest_service.remove_roll"),
    ("return_manifests.py", "POST /sales-returns-manifests/{manifest_id}/cancel"): ("service", "RQC-T6: alasan ≥ 5 huruf, draft, belum ada roll berangkat (sebelum klaim); klaim return_manifests berprasyarat draft → kunci roll milik kiriman dilepas (bersyarat manifest_id) → finish_set status cancelled; galat → release", "return_manifest_service.cancel"),
    ("return_manifests.py", "POST /sales-returns-manifests/{manifest_id}/dispatch"): ("service", "RQC-T6: roll diperiksa masih ditunggu & di asal sebelum klaim return_manifests berprasyarat draft; lokasi roll per retur lewat journey.scan (CAS status + journey_rev, roll terkunci kiriman lain 409); roll yang sudah berangkat dengan kiriman ini dilewati (ulang meneruskan); finish_set dispatched; galat → release", "return_manifest_trip.dispatch"),
    ("return_manifests.py", "POST /sales-returns-manifests/{manifest_id}/receive"): ("service", "RQC-T6: gudang tujuan & roll kiriman diperiksa sebelum klaim return_manifests berprasyarat dispatched/partially_arrived; journey.scan arrived/received per retur (CAS journey_rev; karantina retur & pendaratan transit idempoten), kunci roll dilepas bersyarat manifest_id; finish_set status tiba; galat → release, ulang melewati roll yang sudah tiba", "return_manifest_trip.receive"),
    ("return_manifests.py", "PUT /sales-returns-manifests/{manifest_id}/cost"): ("service", "RQC-T6: PERIKSA (status, nominal, PPN, akun bayar, periode) tanpa tulisan; klaim return_manifests berprasyarat cost.rev yang dibaca → pembalik revisi lama (reverse_document di post_durable, gagal = berhenti) → biaya + alokasi → jurnal revisi baru post_durable (idempoten per <kiriman>:<rev>) → ongkir pelanggan per retur (CAS ongkir_rev + status + kunci saga) → finish_set; galat → release, ulang aman", "return_manifest_cost.set_cost"),
    # RQC-T8 — terapkan nasib barang per roll (uji: tests_mem/test_RQC8_nasib_barang.py U1–U8; U6 kedua kali → 409 tanpa
    # jurnal, U8 periode tertutup → 409 tanpa tulisan).
    ("sales_returns_qc2.py", "POST /sales-returns/{return_id}/qc2/rolls/{roll_id}/fate"): ("service", "RQC-T8: PERIKSA tanpa tulisan (retur qc2, roll klaim, nasib belum done, roll karantina retur bernilai, baris SPK ber-grade, usulan/override lolos validate_line_extras, periode) lalu klaim sales_returns berprasyarat status SEBELUM dokumen return_roll_fates pending (dibaca ulang di bawah klaim; done → 409) dan langkah idempoten per steps: panjang roll CAS length_remaining seperti dibaca + mutasi per (nasib, jenis), roll_state CAS quarantine → available/damaged, potong lewat cutloss_split execute (kunci cutloss_split_lock), temuan cek-lalu-sisip + indeks unik; jurnal lewat post_durable (panel Posting Gagal); galat langkah → status failed, ulang meneruskan; klaim dilepas di finally", "return_qc2_nasib.apply_fate"),
    ("sales_returns_qc2.py", "POST /sales-returns/{return_id}/qc2/rolls/{roll_id}/lost"): ("service","RQC-T5: PERIKSA tanpa tulisan (retur qc2, alasan, baris transit open & roll belum tiba, periode) lalu klaim sales_returns berprasyarat status SEBELUM lokasi roll `lost` (journey.scan CAS journey_rev — pindai terima bersamaan kalah/menang bersih) dan CAS return_transit_values open → lost (kalah → 409); jurnal penghapusan lewat post_durable (loss_gl_status, panel Posting Gagal); klaim dilepas di finally; ulang meneruskan (lokasi sudah lost tidak dipindai lagi)", "return_qc2_transit.mark_lost"),
    ("sales_returns_qc2.py", "POST /sales-returns/{return_id}/qc2/rolls/{roll_id}/found"): ("service", "P2-C: PERIKSA tanpa tulisan (retur qc2 belum berakhir, alasan, roll berlokasi `lost`, jurnal penghapusannya sudah terbit, periode) lalu klaim sales_returns berprasyarat status + niat, dibaca ulang di bawah kunci; jurnal dibalik (reverse_document sekali per jurnal, gagal = berhenti) → CAS return_transit_values lost → open → lokasi (journey.scan CAS journey_rev) paling akhir; mati di tengah diteruskan `lanjutkan_ketemu` (uji: tests_mem/test_GB_P2-C_retur.py test_6)", "return_qc2_transit.batal_hilang"),
    # RQC-T9 — teruskan draf klaim ke retur beli (uji: tests_mem/test_RQC9_klaim.py U5 kedua kali → 409
    # KLAIM_SUDAH_DIPUTUS dan satu retur beli; U6/U8 manual & ditolak tanpa tulisan).
    # ADAPTASI P1a — posting Barang Masuk Manual (uji: tests_mem/test_ADP1_barang_masuk_manual.py posting kedua 409 + gagal
    # di tengah dikompensasi; tests/test_bp_ADP1_posting_ganda.py 5 posting serentak → tepat satu 200 di MongoDB asli).
    ("manual_receipt.py", "POST /inventory/manual-receipts/{receipt_id}/post"): ("service_cas", "ADAPTASI P1a: PERIKSA tanpa tulisan (status, mode adaptasi, gudang, rak & pembekuan pendaftaran, periode) lalu find_one_and_update manual_receipts berprasyarat status draft → posting + posting_token SEBELUM roll apa pun lahir (kalah → 409, klik ganda = satu posting); posting tertinggal (tanpa detak > KLAIM_BASI_MENIT, atau posting_failed) diambil alih lewat CAS token + detak lama (posting_failed dicabut → yang diambil alih hanya dilindungi detaknya); roll per panjang lewat create_inbound_roll ber-id turunan (dokumen, baris, urutan) + detak per roll berprasyarat token; galat apa pun termasuk CancelledError → kompensasi terlindung (shield) hanya bila token masih milik pemanggil: roll yang belum tersentuh (panjang awal & sisa = rencana, tidak dirujuk roll lain/anak potong) dihapus bersyarat + mutasinya, roll terpakai dibiarkan (posting_failed + error menyebut roll), token & detak diperiksa per roll, mutasi yatim disapu, mutasi dilanjutkan dinilai & ditulis dari rencana baris (bukan field roll); selesai = CAS posting+token → posted (mesin bersama doc_posting_claim.jalankan; klaim CAS draft di klaim_draf)", "doc_posting_claim.klaim_draf"),
    # ADAPTASI P1b — posting Barang Keluar Manual (uji: tests_mem/test_ADP2_barang_keluar_manual.py posting kedua 409, roll
    # dicadangkan SO ditolak tanpa tulisan, gagal di tengah dikompensasi; tests/test_bp_ADP2_balapan_keluar.py BKL vs SO dan
    # 5 posting serentak di MongoDB asli).
    ("manual_issue.py", "POST /inventory/manual-issues/{issue_id}/post"): ("service_cas", "ADAPTASI P1b: mesin bersama doc_posting_claim.jalankan — PERIKSA tanpa tulisan (mode adaptasi, isi draf, kontrol dua orang barang_keluar_manual, ketersediaan tiap roll dengan nama pemegangnya, pembekuan pendaftaran, periode) lalu find_one_and_update manual_issues berprasyarat status draft → posting + posting_token SEBELUM roll apa pun dipesan (kalah → 409); reserve_specific_rolls per baris (CAS status available + tanpa pegangan; potong 4 desimal) → mutasi manual_issue id tetap per roll → SATU roll_state.transition reserved → status akhir tujuan berprasyarat reserved_ref.id dokumen; detak per roll berprasyarat token; galat apa pun termasuk CancelledError → kompensasi terlindung hanya bila token masih milik pemanggil: roll sudah keluar tidak dibalik (posting_failed, posting ulang menyelesaikan), selain itu mutasi dihapus, potongan digabung ke induk (CAS induk available + merged_children), reservasi dilepas; selesai = CAS posting+token → posted", "doc_posting_claim.klaim_draf"),
    ("logistik_rencana.py", "POST /perjalanan/{perjalanan_id}/berangkat"): ("service", "G4-A: dalam kunci pesanan; perjalanan disusun → berangkat ditulis lewat pintu_status berprasyarat status LEBIH DULU (kalah → 409), tiap pengiriman pindah status berprasyarat status asal, pengiriman pengganti ber-id tetap ($setOnInsert); ulang = hanya yang belum. Uji: test_GB_G4-A_p2_truk, scripts/uji_mati/kirim_armada.py ulang"),
    ("return_claims.py", "POST /sales-returns-claims/{claim_id}/forward"): ("service", "RQC-T9: PERIKSA tanpa tulisan (status diperiksa + aktif, cara, rujukan manual, pihak pemasok diketahui, retur jual belum tertaut retur beli lain, roll utuh available/quarantine) lalu klaim return_supplier_claims berprasyarat status diperiksa + aktif + rev SEBELUM purchase_return_service.create_from_sales_return (yang mengklaim sales_returns berprasyarat belum tertaut → dua klik = satu retur beli); finish_set diteruskan + aktif False; galat → release; ulang sesudah berhenti mengambil retur beli tertaut yang memuat semua roll klaim (tanpa retur beli kedua). Cara manual = CAS satu dokumen (rev + status + tanpa saga_lock)", "return_supplier_claim_service.forward"),
}

MECHS = {"claim", "cas", "service", "service_cas", "compensate", "niat", "none", "unit"}
RE_KEY = re.compile(r"^(POST|PUT|PATCH|DELETE) /")

# `family_lock(` = context manager di product_variant_service yang MEMBUNGKUS
# atomic_claim.claim() + release() (klaim per keluarga produk). Diakui sebagai klaim
# + pencabut kunci yang sah — bukan allowlist per fungsi.
# G1-D — `claim_terbaca(` (klaim + isi masih sama dengan yang dibaca) dan `claim_tunggu(` (klaim dengan coba lagi) = klaim.
# G6-C — `klaim_uang(` (`services/kunci_uang_retur.py`) = `atomic_claim.claim(` beserta niatnya, untuk uang retur.
RE_CLAIM = re.compile(r"atomic_claim|\b_?saga\.claim(_\w+)?\(|family_lock\(|\bklaim_uang\(")
RE_CLAIM_LINE = re.compile(r"(saga|atomic_claim)\.claim(_terbaca|_tunggu)?\(|\bklaim_uang\(")
# PK-33 — pencabut kunci lewat alias modul (`from services import atomic_claim as saga` → `saga.release(`) dan nama
# kanoniknya (`atomic_claim.release(`) juga sah; dulu hanya `_saga.release(` yang dikenali.
# FIX-10 — `claimed=True` (`cycle_count_state.transition`) & `_pst.finish_claimed(` (`putaway_state`) = tulisan akhir
# klaim yang mensyaratkan kunci masih dipegang lalu mencabutnya (setara finish_set).
# G7-T2 — `niat.jalankan(` (`services/niat.py`) = pekerjaan di bawah kunci berniat: tuntas → kuncinya lepas, gagal → tertanda
# gagal beserta sebabnya, mati → diteruskan pelanjutnya (aksi berniat tanpa pelanjut tetap MERAH di `periksa_nasib`).
RE_FINISH = re.compile(r"finish_set\(|\$unset\"?\s*:\s*\{\s*\"saga_lock\"|so_transition|_transition\(|\b_?saga\.release\(|atomic_claim\.release\(|family_lock\(|claimed=True|_pst\.finish_claimed\(|\b_?niat\.jalankan\(")
# FIX-3a — `_its.transition(` = `services/inbound_task_state.transition` (CAS: filter id + status asal ∈ daftar-izin).
# FIX-3b — `_ots.transition(` = `services/outbound_task_state.transition` (CAS daftar-izin tugas ambil keluar).
# FIX-10 — `_rs.transition(` (`roll_state`: CAS status asal roll + daftar-izin), `ccs.transition(` (`cycle_count_state`),
# `_ist.cas_filter(` (`inspection_state`) = CAS status asal ∈ daftar-izin di filter tulis.
# PK-33 — pola CAS sah yang dulu tak dikenali (masing-masing berpasangan uji-diri hijau/merah):
#   · `$elemMatch` berprasyarat pada unsur larik di filter tulis (`{"payments": {"$elemMatch": {"id": p, "voided": {"$ne": True}}}}`)
#   · prasyarat status yang DITERUSKAN ke penulis tunggal (`place_roll(…, cas={"status": "receiving"})` → filter update_one)
#   · hapus bersyarat status (`delete_one({"id": i, "status": "receiving"})` → deleted_count 0 = kalah)
#   · filter bernama berisi status (`_cas = {"id": …, "status": …}` → `find_one_and_update(_cas, …)`, atau
#     `update_one(_cas, …)` yang hasilnya diperiksa `modified_count`/`matched_count` ≤ 3 baris)
#   · `update_one({… "status": …}, …)` yang hasilnya diperiksa `modified_count`/`matched_count` ≤ 3 baris
#   · `update_one(held_cas(roll), …)` — `roll_service.held_cas` = status + gudang + komitmen roll seperti dibaca
RE_CAS = re.compile(r"find_one_and_update\(\s*\{[^}]*\"(status|escalation\.status|rfid_tag_id)\"|_transition\(|_its\.transition\(|_ots\.transition\(|find_one_and_update\(\s*\n?\s*\{\"id\": bill_id, \"status\""
                    r"|(find_one_and_update|update_one)\([^)]*?\"\$elemMatch\":\s*\{[^}]*(\"status\"|\"\$(ne|nin|in|eq)\")"
                    r"|\bcas=\{\s*\"status\""
                    r"|delete_one\(\s*\{[^}]*\"status\""
                    r"|(?P<cv1>\b\w+)\s*=\s*\{[^}]*\"status\"[\s\S]*?find_one_and_update\(\s*(?P=cv1)\s*,"
                    r"|(?P<cv2>\b\w+)\s*=\s*\{[^}]*\"status\"[\s\S]*?update_one\(\s*(?P=cv2)\s*,[^\n]*\n(?:[^\n]*\n){0,2}?[^\n]*(modified|matched)_count"
                    r"|update_one\(\s*\{[^}]*\"status\"[^\n]*\n(?:[^\n]*\n){0,2}?[^\n]*(modified|matched)_count"
                    r"|\bupdate_one\(\s*held_cas\("
                    r"|_rs\.transition\(|\bccs\.transition\(|_ist\.cas_filter\(")
RE_COMP = re.compile(r"except[^\n]*:\s*\n\s*await (release_|_release|rollback|compensate)")
# Validasi 400/404/422 SESUDAH klaim meninggalkan saga_lock → percobaan ulang yang benar ditolak 409
# (bukti: inbound complete × pagar lot mode block, sesi 4). Klaim wajib SESUDAH semua validasi.
RE_LATE_VALIDATION = re.compile(r"raise HTTPException\(\s*status_code=4(00|04|22)")
RE_RELEASE_BEFORE = re.compile(r"await _?saga\.release\(|await atomic_claim\.release\(|await _?saga\.mark_failed\(|await atomic_claim\.mark_failed\(")
# PK-33 — mekanisme `unit`: "<ID>: <alasan>"; ID dari INDEKS_UNIT.md, status dari STATUS.md.
RE_UNIT_REASON = re.compile(r"^\s*([A-Z]{2}-[A-Z0-9]+)\s*:\s*(.+)$", re.S)
RE_UNIT_ID = re.compile(r"^[A-Z]{2}-[A-Z0-9]+$")
UNIT_DONE = {"selesai", "tervalidasi"}
BLUEPRINT = ROOT / "docs" / "blueprint"


def validation_after_claim(src: str) -> str | None:
    """Baris pertama `raise HTTPException(status_code=400/404/422)` sesudah `_saga.claim(`; None bila bersih.
    Raise yang didahului `release(` atau `mark_failed(` (≤3 baris sebelumnya) dianggap sudah menangani kunci
    (dilepas, atau sengaja dibiarkan dengan alasan tercatat karena tulisan turunan sudah terjadi) → bukan pelanggaran."""
    lines = src.splitlines()
    # PK-33 — `saga.claim(` (alias tanpa garis bawah) juga klaim; raise di dalam `try:` yang `finally:`-nya melepas
    # kunci (≤4 baris sesudah raise) juga sudah menangani kunci.
    idx = next((i for i, l in enumerate(lines) if RE_CLAIM_LINE.search(l)), None)
    if idx is None:
        return None
    for j in range(idx + 1, len(lines)):
        l = lines[j]
        if RE_LATE_VALIDATION.search(l):
            if any(RE_RELEASE_BEFORE.search(p) for p in lines[max(idx + 1, j - 3):j]):
                continue
            fin = next((k for k in range(j + 1, min(j + 5, len(lines))) if lines[k].strip() == "finally:"), None)
            if fin is not None and any(RE_RELEASE_BEFORE.search(p) for p in lines[fin + 1:fin + 3]):
                continue
            return l.strip()
    return None


def service_function_source(ref: str) -> str | None:
    """'modul.fungsi' → sumber fungsi di backend/services/modul.py (None bila tak ada). G7-T — 'modul.pintu+langkah':
    pintu mengklaim, `langkah` (dipakai juga oleh pelanjut) yang mencabut kunci; SEMUA nama wajib ada."""
    mod, _, fn = ref.rpartition(".")
    if "+" in fn:
        bagian = [service_function_source(f"{mod}.{x}") for x in fn.split("+")]
        return None if None in bagian else "\n".join(bagian)
    f = BACKEND / "services" / f"{mod}.py"
    if not f.exists():
        return None
    src = buka_pintu_status(f.read_text(errors="ignore"))
    tree = ast.parse(src)
    lines = src.splitlines()
    for n in tree.body:
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == fn:
            return "\n".join(lines[n.lineno - 1:n.end_lineno])
    return None


#: Panggilan yang sudah mengubah stok, uang, atau dokumen.
RE_EFEK = re.compile(r"^_?(reserve|attach|release_|dispatch|rebuild|cadangkan|transition|insert_(one|many)|update_(one|many)|replace_one|delete_(one|many)"
                     r"|find_one_and_\w+|bulk_write)")


def efek_sebelum_niat(sumber: str, fn: str) -> str | None:
    """PINDAH-1 — panggilan pertama di `fn` yang sudah mengubah sesuatu SEBELUM `niat.mulai(`, juga lewat fungsi lain di berkas yang sama; None =
    niatnya memang ditulis lebih dulu. Roll yang ditahan sebelum niatnya ada tertinggal bila servernya mati di antaranya."""
    fungsi = {n.name: n for n in ast.parse(sumber).body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}

    def nama(c: ast.Call) -> str:
        return c.func.attr if isinstance(c.func, ast.Attribute) else c.func.id if isinstance(c.func, ast.Name) else ""

    def panggilan(f) -> list:           # hanya yang ditunggu (`await`): tulisan ke basis data tidak bisa lain
        return sorted((c.value for c in ast.walk(f) if isinstance(c, ast.Await) and isinstance(c.value, ast.Call)), key=lambda c: (c.lineno, c.col_offset))

    def telusur(f, batas: tuple | None, dilihat: frozenset) -> str | None:
        for c in panggilan(f):
            if batas and (c.lineno, c.col_offset) >= batas:
                return None
            x = nama(c)
            if RE_EFEK.match(x):
                return f"{x}() di {f.name}"
            if isinstance(c.func, ast.Name) and x in fungsi and x not in dilihat and (dalam := telusur(fungsi[x], None, dilihat | {x})):
                return dalam
        return None
    f = fungsi.get(fn)
    mulai = next((c for c in panggilan(f) if nama(c) == "mulai"), None) if f else None
    return telusur(f, (mulai.lineno, mulai.col_offset), frozenset({fn})) if mulai else f"pintu {fn} tidak memanggil niat.mulai(); isinya"


@lru_cache(maxsize=1)
def _router_index() -> tuple[dict, dict]:
    """(sumber endpoint, sumber pembantu modul yang sama) berkunci (berkas router, "METODE /path")."""
    out: dict[tuple[str, str], str] = {}
    helpers: dict[tuple[str, str], list[str]] = {}
    for f in sorted((BACKEND / "routers").glob("*.py"), key=lambda p: p.name):
        src = buka_pintu_status(f.read_text(errors="ignore"))
        try:
            tree = ast.parse(src)
        except SyntaxError:
            continue
        lines = src.splitlines()
        fns = {n.name: n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
        for n in fns.values():
            keys = [k for k in inv.route_keys(n) if not k.endswith(" ?")]
            if not keys:
                continue
            body = "\n".join(lines[n.lineno - 1:n.end_lineno])
            # PK-33 B.3 — pembantu tingkat modul di berkas router yang sama yang dipanggil endpoint (satu tingkat;
            # pembantu yang juga endpoint tidak dihitung).
            called = sorted({c.func.id for c in ast.walk(n) if isinstance(c, ast.Call) and isinstance(c.func, ast.Name)
                             and c.func.id in fns and c.func.id != n.name and not inv.route_keys(fns[c.func.id])})
            hsrc = ["\n".join(lines[fns[h].lineno - 1:fns[h].end_lineno]) for h in called]
            for k in keys:
                out[(f.name, k)] = body
                helpers[(f.name, k)] = hsrc
    return out, helpers


def endpoint_sources() -> dict[tuple[str, str], str]:
    """{(router file, "METODE /path"): sumber fungsi} untuk semua endpoint tulis di backend/routers."""
    return dict(_router_index()[0])


def helper_sources() -> dict[tuple[str, str], list[str]]:
    """{(router file, "METODE /path"): [sumber pembantu modul yang sama yang dipanggil endpoint]}."""
    return dict(_router_index()[1])


def unit_statuses(indeks: str | None = None, status: str | None = None) -> dict[str, str | None]:
    """{ID unit: status} — ID dari INDEKS_UNIT.md, status dari STATUS.md (None bila tak tercatat di papan)."""
    if indeks is None:
        indeks = (BLUEPRINT / "INDEKS_UNIT.md").read_text(errors="ignore")
    if status is None:
        status = (BLUEPRINT / "STATUS.md").read_text(errors="ignore")

    def rows(text):
        for line in text.splitlines():
            cells = [c.strip() for c in line.split("|")]
            if len(cells) > 3 and RE_UNIT_ID.match(cells[2]):
                yield cells
    st = {c[2]: c[5] for c in rows(status) if len(c) > 5}
    return {c[2]: st.get(c[2]) for c in rows(indeks)}


def _tanpa_aman(reason: str) -> str:
    """Alasan tanpa kata 'aman' (alasan `none` yang hanya berbunyi "aman" tidak menjelaskan MENGAPA)."""
    return re.sub(r"\baman\b", "", reason, flags=re.I).strip(" .,;:-—")


def unreviewed_rows(reviewed=REVIEWED, rows: list | None = None) -> list[tuple[str, str]]:
    """Endpoint ≥2 koleksi substantif (dari inventaris) yang belum masuk REVIEWED (kunci sama persis)."""
    rows = inv.collect_rows() if rows is None else rows
    out = []
    for fn, _ln, path, _direct, _via, allc in rows:
        if len([c for c in allc if c not in inv.LOG_ONLY]) < 2:
            continue
        if (fn, path) not in reviewed:
            out.append((fn, path))
    return out


def check(sources: dict[tuple[str, str], str], reviewed=REVIEWED, unreviewed: list | None = None,
          baseline: int = BASELINE_UNREVIEWED, helpers: dict | None = None, units: dict | None = None) -> Guard:
    g = Guard("INV-ATOMIC-01", "endpoint tulis multi-koleksi memakai klaim atomik / CAS (saga, tanpa transaksi)")
    for (rf, key), entry in sorted(reviewed.items()):
        mech, reason = entry[0], entry[1]
        svc_ref = entry[2] if len(entry) > 2 else None
        g.bump()
        if not RE_KEY.match(key):
            g.add(f"REVIEWED {rf} '{key}': kunci wajib berbentuk 'METODE /path persis' (PK-33).")
            continue
        if mech not in MECHS:
            g.add(f"REVIEWED {rf} {key}: mekanisme '{mech}' tidak dikenal ({', '.join(sorted(MECHS))}).")
            continue
        if (rf, key) not in sources:
            g.add(f"REVIEWED {rf} {key}: endpoint tidak lagi ada di kode — hapus entrinya (ratchet).")
            continue
        src = sources[(rf, key)]
        pieces = [src] + list((helpers or {}).get((rf, key), []))
        allsrc = "\n".join(pieces)
        if len(reason.strip()) < 20:
            g.add(f"{rf} {key}: alasan REVIEWED terlalu pendek (<20 huruf).")
        if mech == "none" and len(_tanpa_aman(reason)) < 20:
            g.add(f"{rf} {key}: alasan 'none' harus menyebut MENGAPA pengulangan & balapan aman (bukan sekadar 'aman').")
        if mech == "unit":
            m = RE_UNIT_REASON.match(reason)
            st = unit_statuses() if units is None else units
            if not m:
                g.add(f"{rf} {key}: mekanisme 'unit' wajib beralasan '<ID unit>: <alasan>'.")
            elif len(m.group(2).strip()) < 20:
                g.add(f"{rf} {key}: alasan 'unit' {m.group(1)} terlalu pendek (<20 huruf sesudah ID).")
            elif m.group(1) not in st:
                g.add(f"{rf} {key}: unit '{m.group(1)}' tidak dikenal di docs/blueprint/INDEKS_UNIT.md.")
            elif (st[m.group(1)] or "").strip().lower() in UNIT_DONE or st[m.group(1)] is None:
                g.add(f"{rf} {key}: unit {m.group(1)} sudah {st[m.group(1)] or 'tidak tercatat di STATUS.md'} — "
                      "ganti mekanisme 'unit' dengan mekanisme nyata (claim/cas/service/none).")
        if mech == "claim" and not RE_CLAIM.search(allsrc):
            g.add(f"backend/routers/{rf} {key}: dicatat 'claim' tetapi tidak memanggil atomic_claim.claim(). Pasang klaim atau ubah mekanisme.")
        if mech == "claim" and not RE_FINISH.search(allsrc):
            g.add(f"backend/routers/{rf} {key}: klaim tanpa pencabut kunci (finish_set / $unset saga_lock / so_transition / release).")
        if mech == "claim":
            for piece in pieces:
                if (late := validation_after_claim(piece)):
                    g.add(f"backend/routers/{rf} {key}: validasi 4xx SESUDAH klaim (`{late[:70]}`) — kunci tertinggal; pindahkan ke atas klaim atau release() dulu.")
                    break
        if mech == "cas" and not RE_CAS.search(allsrc):
            g.add(f"backend/routers/{rf} {key}: dicatat 'cas' tetapi find_one_and_update induk tidak berprasyarat status.")
        if mech == "compensate" and not RE_COMP.search(allsrc):
            g.add(f"backend/routers/{rf} {key}: dicatat 'compensate' tetapi tidak ada `except → await release_/rollback` (kompensasi hilang).")
        if mech == "niat":              # PINDAH-1 — dokumen yang baru lahir: belum ada yang bisa dikunci, jadi niatnya yang menjaga
            ssrc = service_function_source(svc_ref or "")
            if ssrc is None:
                g.add(f"{rf} {key}: rujukan service '{svc_ref}' tidak ditemukan di backend/services.")
            elif not re.search(r"\bniat\.mulai\(", ssrc.replace("_niat.", "niat.")) or not re.search(r"\bniat\.tutup\(", ssrc.replace("_niat.", "niat.")):
                g.add(f"backend/services/{svc_ref}: dicatat 'niat' tetapi tidak memanggil niat.mulai() dan niat.tutup().")
            elif f'"services.{svc_ref.rpartition(".")[0]}:' not in (BACKEND / "services" / "niat.py").read_text(errors="ignore"):
                g.add(f"backend/services/{svc_ref}: niatnya tidak punya pelanjut di `services/niat.py`.")
            else:
                mod, _, fn = svc_ref.rpartition(".")
                if efek := efek_sebelum_niat((BACKEND / "services" / f"{mod}.py").read_text(errors="ignore"), fn.split("+")[0]):
                    g.add(f"backend/services/{svc_ref}: {efek} dijalankan SEBELUM niat.mulai(); mati di antaranya meninggalkannya tanpa dokumen.")
                if luar := next((m.group(0) for m in re.finditer(r"\bawait [\w.]*?\b(reserve_|attach_|insert_one|insert_many|update_one|update_many)\w*\(", allsrc)), None):
                    g.add(f"backend/routers/{rf} {key}: `{luar}…` di rutenya, di luar niatnya. Pindahkan ke {svc_ref}.")
        if mech == "service" and svc_ref:
            ssrc = service_function_source(svc_ref)
            if ssrc is None:
                g.add(f"{rf} {key}: rujukan service '{svc_ref}' tidak ditemukan di backend/services.")
            elif not RE_CLAIM.search(ssrc) or not RE_FINISH.search(ssrc):
                g.add(f"backend/services/{svc_ref}: dicatat klaim di service tetapi tidak ada atomic_claim.claim() + finish_set/release.")
            elif (late := validation_after_claim(ssrc)):
                g.add(f"backend/services/{svc_ref}: validasi 4xx SESUDAH klaim (`{late[:70]}`) — kunci tertinggal.")
        if mech == "service_cas":
            ssrc = service_function_source(svc_ref or "")
            if ssrc is None:
                g.add(f"{rf} {key}: rujukan service '{svc_ref}' tidak ditemukan di backend/services.")
            elif not RE_CAS.search(ssrc):
                g.add(f"backend/services/{svc_ref}: dicatat 'service_cas' tetapi find_one_and_update di service tidak berprasyarat status/rfid_tag_id.")
    if unreviewed is not None:
        g.bump()
        if len(unreviewed) > baseline:
            g.add(f"BELUM DITINJAU = {len(unreviewed)} > baseline {baseline}. Endpoint multi-koleksi BARU wajib memakai "
                  "atomic_claim.claim()/CAS dan dicatat di REVIEWED: " +
                  "; ".join(f"{a} {b}" for a, b in unreviewed[:5]))
        elif len(unreviewed) < baseline:
            g.add(f"BELUM DITINJAU = {len(unreviewed)} < baseline {baseline}: turunkan BASELINE_UNREVIEWED ke {len(unreviewed)} (ratchet hanya turun).")
    return g


# ── G7-T3 — setiap kunci tahu nasibnya bila prosesnya mati ──────────────────────────────────────────────────────────
#: pintu pembuat kunci → letak argumen aksinya.
PINTU_KUNCI = {"claim": 2, "claim_tunggu": 2, "claim_terbaca": 2, "kunci_baru": 0}
#: Aksi yang tidak diteruskan dan tidak lepas sendiri, dengan alasannya. Isinya hanya boleh berkurang: aksi baru didaftarkan di
#: `services/niat.py`, dan yang sudah terdaftar atau hilang harus dihapus dari sini.
TANPA_PELANJUT: dict[str, str] = {
    **{f"store_credit_{a}": "kunci saldo pelanggan yang tertinggal diambil alih pemakai saldo berikutnya (`store_credit_service._warisi`)"
       for a in ("adjust", "adjust_reverse", "issue", "payout", "payout_reversal", "redeem", "redeem_reverse", "repost", "reversal")},
    **{a: "belum ditinjau: kunci yang tertinggal menunggu orang di layar Kunci Saga" for a in (
        # katalog dan lainnya
        "apply", "catalog_write", "category_update", "esign_verify", "ganti_kode_produk", "ganti_kode_produk_batal", "generate_variants",
        "grade_varian", "impor_bmm_warna", "lead_convert", "price_impact_apply", "product_mockup",
        "rnd_catalog_release", "rollback", "template_archive", "template_update")},
}


def _sumber_backend() -> dict[str, str]:
    return {str(p.relative_to(BACKEND)): p.read_text(encoding="utf-8") for p in sorted(BACKEND.rglob("*.py"))
            if not {"tests", "tests_mem", "__pycache__"} & set(p.relative_to(BACKEND).parts)}


def _nama_panggilan(n: ast.Call) -> str:
    return n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "")


class _Modul:
    """Satu berkas: nilai yang diberikan ke tiap nama per cakupan, panggilannya beserta rantai fungsi pembungkusnya, dan nama
    yang dipakainya untuk `atomic_claim`."""

    def __init__(self, sumber: str):
        self.nilai: dict[tuple, list] = {}
        self.panggilan: list[tuple[tuple, ast.Call]] = []
        self.alias, self.pintu, self.sebut = set(), {}, set()
        self._jalan(ast.parse(sumber), ())

    def _jalan(self, n, rantai):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            rantai = (n, *rantai)
        elif isinstance(n, (ast.Import, ast.ImportFrom)):
            dari = (getattr(n, "module", "") or "").split(".")[-1]
            self.sebut |= {dari, *(x.name.split(".")[-1] for x in n.names)}
            self.alias |= {x.asname or x.name for x in n.names if x.name == "atomic_claim"}
            self.pintu.update({x.asname or x.name: x.name for x in n.names if dari == "atomic_claim" and x.name in PINTU_KUNCI})
        elif isinstance(n, ast.Assign):
            for t in n.targets:
                self._beri(t, n.value, rantai)
        elif isinstance(n, ast.AnnAssign) and n.value:
            self._beri(n.target, n.value, rantai)
        elif isinstance(n, ast.Call):
            self.panggilan.append((rantai, n))
        for a in ast.iter_child_nodes(n):
            self._jalan(a, rantai)

    def _beri(self, t, v, rantai):
        if isinstance(t, ast.Name):
            self.nilai.setdefault((rantai[0] if rantai else None, t.id), []).append(v)
        elif isinstance(t, ast.Tuple):   # a, b = x, y  atau  a, b = PETA[kunci]
            for i, x in enumerate(t.elts):
                self._beri(x, ast.Subscript(v, ast.Constant(i), ast.Load()), rantai)

    def pintu_kunci(self, c: ast.Call) -> str:
        f = c.func
        if isinstance(f, ast.Attribute):
            return f.attr if f.attr in PINTU_KUNCI and getattr(f.value, "id", "") in self.alias else ""
        return self.pintu.get(getattr(f, "id", ""), "")


def _argumen(c: ast.Call, letak: int, nama: str):
    return c.args[letak] if len(c.args) > letak else next((k.value for k in c.keywords if k.arg == nama), None)


def aksi_kunci(sumber: dict[str, str]) -> list[tuple[str, bool | None, str]]:
    """Semua aksi yang mengunci dokumen → [(aksi atau "?teks", berniat, "berkas:baris")]; berniat `None` = tergantung pemanggilnya.
    Nama dibaca dari fungsinya, lalu modulnya, lalu modul yang diimpor; yang datang dari parameter dibaca dari pemanggilnya."""
    modul = lru_cache(None)(lambda b: _Modul(sumber[b]))

    def pemanggil(b, f):
        for bb, teks in sumber.items():
            if f"{f.name}(" in teks and (bb == b or Path(b).stem in teks):
                for rantai, c in modul(bb).panggilan:
                    if _nama_panggilan(c) == f.name and (bb == b or isinstance(c.func, ast.Attribute) or f.name in modul(bb).sebut):
                        yield bb, rantai, c

    def wujud(n, b, rantai, dalam=0) -> list[tuple]:
        """Nama, isi peta, dan pilihan diurai sampai nilainya → [(simpul, berkas, rantai)]."""
        if isinstance(n, ast.IfExp):
            return wujud(n.body, b, rantai, dalam) + wujud(n.orelse, b, rantai, dalam)
        if dalam > 8 or not isinstance(n, (ast.Name, ast.Attribute, ast.Subscript)):
            return [(n, b, rantai)]
        temu = None
        if isinstance(n, ast.Subscript):
            temu = []
            for w, bb, r in wujud(n.value, b, rantai, dalam + 1):
                if isinstance(w, ast.Dict):
                    temu += [(v, bb, r) for v in w.values]
                elif isinstance(w, (ast.Tuple, ast.List)) and isinstance(n.slice, ast.Constant) and isinstance(n.slice.value, int):
                    temu += [(w.elts[n.slice.value], bb, r)]
                else:
                    return [(n, b, rantai)]
        elif isinstance(n, ast.Name):
            for i, f in enumerate(rantai):
                par, kw = [a.arg for a in [*f.args.posonlyargs, *f.args.args]], [a.arg for a in f.args.kwonlyargs]
                if (f, n.id) in modul(b).nilai:
                    temu = [(v, b, rantai[i:]) for v in modul(b).nilai[(f, n.id)]]
                elif n.id in par + kw:
                    letak = par.index(n.id) - (par[0] in ("self", "cls")) if n.id in par else 99
                    temu = [(a, bb, r) for bb, r, c in pemanggil(b, f) if (a := _argumen(c, letak, n.id)) is not None]
                    bawaan = {**dict(zip(reversed(par), reversed(f.args.defaults))), **dict(zip(kw, f.args.kw_defaults))}.get(n.id)
                    temu += [(bawaan, b, ())] if bawaan is not None else []
                if temu is not None:
                    break
            else:
                temu = [(v, b, ()) for v in modul(b).nilai.get((None, n.id), [])]
        if not temu and not isinstance(n, ast.Subscript):
            nama = n.attr if isinstance(n, ast.Attribute) else n.id
            temu = [(v, bb, ()) for bb in sumber if bb != b and Path(bb).stem in modul(b).sebut and nama in sumber[bb]
                    for v in modul(bb).nilai.get((None, nama), [])]
        return [x for v, bb, r in temu for x in wujud(v, bb, r, dalam + 1)] or [(n, b, rantai)]

    def baca(n, b, rantai) -> list[str]:
        out = []
        for w, bb, r in wujud(n, b, rantai):
            if isinstance(w, ast.Constant):
                out.append(str(w.value))
            elif isinstance(w, ast.JoinedStr):
                hasil = [""]
                for v in w.values:
                    isi = [str(v.value)] if isinstance(v, ast.Constant) else ["*" if x.startswith("?") else x for x in baca(v.value, bb, r)]
                    hasil = [h + x for h in hasil for x in isi]
                out += ["?" + x if "*" in x.split(":")[0] else x for x in hasil]
            elif not (isinstance(w, ast.Subscript) and getattr(w.slice, "value", "") in ("action", "aksi")):   # aksi yang sudah tersimpan
                out.append("?" + ast.unparse(w))
        return out

    out = []
    for b, teks in sumber.items():
        if b == "services/atomic_claim.py" or not any(f"{p}(" in teks for p in PINTU_KUNCI):
            continue
        for rantai, c in modul(b).panggilan:
            pintu = modul(b).pintu_kunci(c)
            if pintu:
                niat = _argumen(c, 2 if pintu == "kunci_baru" else 99, "niat")
                berniat = niat is not None
                if isinstance(niat, ast.Name) and any(isinstance(w, ast.Constant) and w.value is None for w, *_ in wujud(niat, b, rantai)):
                    berniat = None
                a = _argumen(c, PINTU_KUNCI[pintu], "action")
                out += [(x, berniat, f"{b}:{c.lineno}") for x in dict.fromkeys(baca(a, b, rantai) if a is not None else ["?tanpa aksi"])]
    return out


def daftar_niat(sumber: str | None = None) -> tuple[set[str], set[str]]:
    """Aksi di `PELANJUT_KUNCI` dan `LEPAS_OTOMATIS` (`services/niat.py`), dibaca tanpa menjalankan aplikasinya."""
    isi = {}
    for n in ast.parse(sumber if sumber is not None else (BACKEND / "services" / "niat.py").read_text(encoding="utf-8")).body:
        if isinstance(n, (ast.Assign, ast.AnnAssign)):
            t = n.target if isinstance(n, ast.AnnAssign) else n.targets[0]
            if getattr(t, "id", "") in ("PELANJUT_KUNCI", "LEPAS_OTOMATIS"):
                isi[t.id] = set(eval(compile(ast.Expression(n.value), "niat.py", "eval"), {"__builtins__": {}}))   # noqa: S307
    return isi["PELANJUT_KUNCI"], isi["LEPAS_OTOMATIS"]


def periksa_niat_dulu(g: Guard) -> Guard:
    """PINDAH-1 — setiap pintu yang menulis niatnya sendiri (`niat.mulai`) menulisnya sebelum mengubah apa pun."""
    for b in sorted([*(BACKEND / "services").glob("*.py"), *(BACKEND / "routers").glob("*.py")]):
        s = b.read_text(errors="ignore")
        if b.stem == "niat" or not re.search(r"niat\.mulai\(", s):
            continue
        for n in ast.parse(s).body:
            if isinstance(n, ast.AsyncFunctionDef) and any(isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute) and c.func.attr == "mulai"
                                                           and isinstance(c.func.value, ast.Name) and c.func.value.id.strip("_") == "niat" for c in ast.walk(n)):
                g.bump()
                if efek := efek_sebelum_niat(s, n.name):
                    g.add(f"backend/{b.parent.name}/{b.name} {n.name}: {efek} dijalankan SEBELUM niat.mulai(); mati di antaranya meninggalkannya tanpa dokumen.")
    return g


def periksa_nasib(g: Guard, aksi: list[tuple[str, bool | None, str]], pelanjut: set[str], lepas: set[str], menunggu: dict[str, str]) -> Guard:
    """Aksi berniat wajib punya pelanjut; aksi tanpa niat wajib terdaftar lepas sendiri. Selain itu: `TANPA_PELANJUT`."""
    dipakai = set()
    for x, berniat, letak in aksi:
        g.bump()
        k = x.split(":")[0]
        if x.startswith("?"):
            g.add(f"backend/{letak}: aksi kuncinya tidak terbaca (`{x[1:]}`). Tulis sebagai teks tetap atau konstanta modul.")
        elif k in (pelanjut | lepas if berniat is None else pelanjut if berniat else lepas):
            continue
        elif k in menunggu:
            dipakai.add(k)
        elif berniat:
            g.add(f"backend/{letak}: aksi '{k}' menyimpan niat tetapi tidak ada pelanjutnya di `niat.PELANJUT_KUNCI`: dokumennya terkunci bila prosesnya mati.")
        else:
            g.add(f"backend/{letak}: aksi '{k}' tidak terdaftar. Simpan niatnya dan daftarkan pelanjutnya di `niat.PELANJUT_KUNCI`, atau daftarkan di "
                  "`niat.LEPAS_OTOMATIS` bila kuncinya aman dilepas sendiri.")
    for k, alasan in menunggu.items():
        g.bump()
        if k not in dipakai:
            g.add(f"TANPA_PELANJUT '{k}': aksinya sudah terdaftar atau tidak ada lagi. Hapus barisnya (daftar ini hanya boleh berkurang).")
        elif len(alasan.strip()) < 20:
            g.add(f"TANPA_PELANJUT '{k}': alasannya terlalu pendek (<20 huruf).")
    return g


def periksa() -> Guard:
    g = check(endpoint_sources(), REVIEWED, unreviewed_rows(), helpers=helper_sources())
    return periksa_niat_dulu(periksa_nasib(g, aksi_kunci(_sumber_backend()), *daftar_niat(), TANPA_PELANJUT))


def self_test() -> int:
    fails = 0
    n_case = 0

    def report(name, ok, got):
        nonlocal fails, n_case
        n_case += 1
        fails += 0 if ok else 1
        print(f"  [{G if ok else R}{'PASS' if ok else 'FAIL'}{X}] {name} → {got}")

    def case(name, sources, reviewed, expect_red, unreviewed=None, baseline=0, helpers=None, units=None, expect_msg=""):
        g = check(sources, reviewed, unreviewed, baseline, helpers=helpers, units=units)
        red = bool(g.violations)
        ok = red == expect_red and (not expect_msg or any(expect_msg in v for v in g.violations))
        report(name, ok, "MERAH" if red else "hijau")

    K = ("r.py", "POST /x/{id}/go")
    good_claim = "async def f():\n    await _saga.claim('x', i, 'a')\n    await db.x.find_one_and_update({'id': i}, _saga.finish_set({'status': 'b'}))\n"
    no_finish = "async def f():\n    await _saga.claim('x', i, 'a')\n    await db.x.update_one({'id': i}, {'$set': {'status': 'b'}})\n"
    no_claim = "async def f():\n    await db.x.update_one({'id': i}, {'$set': {'status': 'b'}})\n"
    cas_ok = "async def f():\n    u = await db.x.find_one_and_update({'id': i, \"status\": {'$in': ['a']}}, {'$set': {}})\n"
    R1 = {K: ("claim", "alasan yang cukup panjang untuk lolos uji")}
    R2 = {K: ("cas", "alasan yang cukup panjang untuk lolos uji")}
    case("claim + finish_set → hijau", {K: good_claim}, R1, False)
    case("claim tanpa pencabut kunci → MERAH", {K: no_finish}, R1, True)
    berniat = "async def f():\n    k = await _saga.claim('x', i, 'a', niat={})\n    return await _niat.jalankan('x', k, _kerja)\n"
    case("claim berniat + niat.jalankan (G7-T2) → hijau", {K: berniat}, R1, False)
    case("claim berniat tanpa niat.jalankan (G7-T2) → MERAH", {K: berniat.replace("_niat.jalankan('x', k, _kerja)", "_kerja(k)")}, R1, True)
    case("dicatat claim tapi tak memanggil claim() → MERAH", {K: no_claim}, R1, True)
    late_400 = "async def f():\n    await _saga.claim('x', i, 'a')\n    if bad:\n        raise HTTPException(status_code=400, detail='x')\n    await db.x.find_one_and_update({'id': i}, _saga.finish_set({'status': 'b'}))\n"
    early_400 = "async def f():\n    if bad:\n        raise HTTPException(status_code=400, detail='x')\n    await _saga.claim('x', i, 'a')\n    await db.x.find_one_and_update({'id': i}, _saga.finish_set({'status': 'b'}))\n"
    case("validasi 400 SESUDAH klaim (kunci tertinggal) → MERAH", {K: late_400}, R1, True)
    case("validasi 400 SEBELUM klaim → hijau", {K: early_400}, R1, False)
    released_400 = "async def f():\n    await _saga.claim('x', i, 'a')\n    try:\n        await sub()\n    except Err:\n        await _saga.release('x', i)\n        raise HTTPException(status_code=400, detail='x')\n    await db.x.find_one_and_update({'id': i}, _saga.finish_set({'status': 'b'}))\n"
    case("validasi 400 sesudah klaim TAPI release() dulu → hijau", {K: released_400}, R1, False)
    case("cas berprasyarat status → hijau", {K: cas_ok}, R2, False)
    case("dicatat cas tapi tanpa prasyarat status → MERAH", {K: no_claim}, R2, True)
    comp_ok = "async def f():\n    try:\n        await reserve()\n    except HTTPException:\n        await release_order_rolls(i)\n        raise\n"
    for ket, ref, merah in (("mulai dan tutup → hijau", "pindah_gudang.buat+_kerjakan", False), ("tanpa tutup → MERAH", "pindah_gudang.buat", True), ("fungsinya tidak ada → MERAH", "pindah_gudang.tidak_ada", True)):
        case(f"niat {ket}", {K: "async def f():\n    return await pindah_gudang.buat(i)\n"}, {K: ("niat", "alasan yang cukup panjang untuk lolos uji", ref)}, merah)
    N0 = "async def pintu(isi):\n    n = await _niat.mulai('j', 'd')\n    await _tahan(isi)\n\nasync def _tahan(isi):\n    await roll_service.reserve_rolls(isi)\n"
    for ket, src, merah in (("niat dulu, roll kemudian → hijau", N0, False),
                            ("roll ditahan sebelum niatnya → MERAH", N0.replace("    n = await", "    await roll_service.reserve_rolls(isi)\n    n = await"), True),
                            ("roll ditahan sebelum niatnya lewat fungsi lain → MERAH", N0.replace("    n = await", "    await _tahan(isi)\n    n = await"), True),
                            ("nomor dokumen sebelum niatnya → hijau", N0.replace("    n = await", "    no = await next_doc_number('x')\n    n = await"), False)):
        report(f"niat: {ket}", bool(efek_sebelum_niat(src, "pintu")) == merah, "MERAH" if efek_sebelum_niat(src, "pintu") else "hijau")
    case("niat: rutenya sendiri menahan roll → MERAH", {K: "async def f():\n    await roll_service.reserve_rolls(i)\n    return await pindah_gudang.buat(i)\n"},
         {K: ("niat", "alasan yang cukup panjang untuk lolos uji", "pindah_gudang.buat+_kerjakan")}, True)
    R3 = {K: ("compensate", "alasan yang cukup panjang untuk lolos uji")}
    case("compensate dengan except→release → hijau", {K: comp_ok}, R3, False)
    case("dicatat compensate tanpa kompensasi → MERAH", {K: no_claim}, R3, True)
    R4 = {K: ("service", "alasan yang cukup panjang untuk lolos uji", "modul_tidak_ada.fungsi")}
    case("service merujuk fungsi yang tak ada → MERAH", {K: no_claim}, R4, True)
    R5 = {K: ("service", "alasan yang cukup panjang untuk lolos uji", "putaway_order_service.confirm_arrival")}
    case("service nyata berklaim (putaway confirm_arrival) → hijau", {K: no_claim}, R5, False)
    # PK-33 — rujukan lama (`putaway_order_service.dispatch`) kini berklaim (PREP-C), jadi kasus merahnya diganti fungsi
    # layanan yang memang tidak pernah mengklaim: `atomic_claim.finish_set` (hanya membangun dokumen update).
    R6 = {K: ("service", "alasan yang cukup panjang untuk lolos uji", "atomic_claim.finish_set")}
    case("service nyata TANPA klaim (atomic_claim.finish_set) → MERAH", {K: no_claim}, R6, True)
    R7 = {K: ("service_cas", "alasan yang cukup panjang untuk lolos uji", "rfid_service.retire_tag")}
    case("service_cas nyata berprasyarat status (retire_tag) → hijau", {K: no_claim}, R7, False)
    R8 = {K: ("service_cas", "alasan yang cukup panjang untuk lolos uji", "atomic_claim.release")}
    case("service_cas nyata TANPA find_one_and_update berprasyarat (atomic_claim.release) → MERAH", {K: no_claim}, R8, True)
    case("entri REVIEWED basi (endpoint hilang) → MERAH", {}, R1, True)
    case("alasan pendek → MERAH", {K: good_claim}, {K: ("claim", "pendek")}, True)
    case("BELUM DITINJAU naik di atas baseline → MERAH", {}, {}, True, unreviewed=[("a.py", "POST /b")], baseline=0)
    case("BELUM DITINJAU turun di bawah baseline → MERAH (turunkan baseline)", {}, {}, True, unreviewed=[], baseline=1)
    case("BELUM DITINJAU == baseline → hijau", {}, {}, False, unreviewed=[("a.py", "POST /b")], baseline=1)

    # ── PK-33 B.5 — pencacah: nama polos tidak lagi dihitung (dua arah) ─────────────────────────────────────────────
    idx = {"ocr_sample_service.delete": {"ocr_samples"}, "ocr_sample_service.update": {"ocr_samples"}}
    tanpa_impor = ("@router.delete('/a/{i}')\nasync def f(i):\n    await db.alpha.delete_one({'id': i})\n"
                   "    x.delete(i)\n    d = {}\n    d.update({'k': 1})\n")
    rows = inv.rows_for_source("r.py", tanpa_impor, idx)
    report("pencacah: `x.delete`/`d.update` TANPA impor layanan tidak dihitung → 0 baris", rows == [], f"{len(rows)} baris")
    impor_modul = "from services import ocr_sample_service as x\n" + tanpa_impor
    rows = inv.rows_for_source("r.py", impor_modul, idx)
    report("pencacah: `from services import X as x` + `x.delete` → dihitung (alpha+ocr_samples)",
           [r[5] for r in rows] == [["alpha", "ocr_samples"]], f"{[r[5] for r in rows]}")
    impor_fungsi = ("@router.post('/a/{i}/go')\nasync def f(i):\n    from services.ocr_sample_service import update as ubah\n"
                    "    await db.alpha.update_one({'id': i}, {})\n    await ubah(i)\n")
    rows = inv.rows_for_source("r.py", impor_fungsi, idx)
    report("pencacah: `from services.X import fn as g` di badan endpoint + `g()` → dihitung, bermetode POST",
           [(r[2], r[5]) for r in rows] == [("POST /a/{i}/go", ["alpha", "ocr_samples"])], f"{[(r[2], r[5]) for r in rows]}")

    # ── PK-33 B.5 — path persis & dua metode pada path sama ─────────────────────────────────────────────────────────
    row = lambda key: ("r.py", 1, key, ["a"], {}, ["a", "b"])  # noqa: E731
    un = unreviewed_rows({("r.py", "POST /x"): ("none", "x" * 30)}, [row("POST /x/{id}/go")])
    report("path persis: entri 'POST /x' TIDAK menutupi 'POST /x/{id}/go' → tetap belum ditinjau",
           un == [("r.py", "POST /x/{id}/go")], f"{un}")
    case("path persis: entri 'POST /x' untuk endpoint yang hanya ada '/x/{id}/go' → MERAH (basi)",
         {K: good_claim}, {("r.py", "POST /x"): ("claim", "alasan yang cukup panjang untuk lolos uji")}, True)
    KD, KP = ("r.py", "DELETE /x/{id}"), ("r.py", "PATCH /x/{id}")
    RD = {KD: ("claim", "alasan yang cukup panjang untuk lolos uji")}
    case("dua metode path sama: entri DELETE diperiksa pada fungsi DELETE (berklaim) → hijau",
         {KP: no_claim, KD: good_claim}, RD, False)
    case("dua metode path sama: fungsi DELETE tanpa klaim (PATCH berklaim) → MERAH",
         {KP: good_claim, KD: no_claim}, RD, True)
    un = unreviewed_rows(RD, [row("PATCH /x/{id}"), row("DELETE /x/{id}")])
    report("dua metode path sama: entri DELETE tidak menutupi PATCH → PATCH tetap belum ditinjau",
           un == [("r.py", "PATCH /x/{id}")], f"{un}")
    case("kunci tanpa metode HTTP → MERAH", {("r.py", "/x/{id}/go"): good_claim},
         {("r.py", "/x/{id}/go"): ("claim", "alasan yang cukup panjang untuk lolos uji")}, True)
    case("mekanisme tak dikenal → MERAH", {K: good_claim}, {K: ("aman", "alasan yang cukup panjang untuk lolos uji")}, True)

    # ── PK-33 B.3 — pola di pembantu modul router yang sama (satu tingkat) ──────────────────────────────────────────
    calls_helper = "async def f():\n    return await _tutup(po)\n"
    helper_cas = "async def _tutup(po):\n    await db.po.find_one_and_update({'id': po['id'], \"status\": po['status']}, {'$set': {}})\n"
    helper_claim = "async def _tutup(po):\n    await _saga.claim('po', i, 'a')\n    await db.po.find_one_and_update({'id': i}, _saga.finish_set({}))\n"
    case("cas di pembantu modul yang sama → hijau", {K: calls_helper}, R2, False, helpers={K: [helper_cas]})
    case("cas: endpoint memanggil pembantu TANPA prasyarat → MERAH", {K: calls_helper}, R2, True, helpers={K: [no_claim]})
    case("claim di pembantu modul yang sama → hijau", {K: calls_helper}, R1, False, helpers={K: [helper_claim]})
    case("claim: pembantu tidak dipanggil (tidak ada di peta pembantu) → MERAH", {K: calls_helper}, R1, True, helpers={})
    late_helper = helper_claim.replace("    await db.po", "    raise HTTPException(status_code=400, detail='x')\n    await db.po")
    case("claim di pembantu, validasi 400 SESUDAH klaim di pembantu → MERAH", {K: calls_helper}, R1, True, helpers={K: [late_helper]})

    # ── PK-33 B.3 — pola RE_CAS baru, masing-masing dua arah ────────────────────────────────────────────────────────
    em_ok = "async def f():\n    c = await db.vb.find_one_and_update(\n        {\"id\": b, \"payments\": {\"$elemMatch\": {\"id\": p, \"voided\": {\"$ne\": True}}}}, {})\n"
    em_no = "async def f():\n    c = await db.vb.find_one_and_update(\n        {\"id\": b, \"payments\": {\"$elemMatch\": {\"id\": p}}}, {})\n"
    case("RE_CAS $elemMatch berprasyarat unsur larik ($ne) → hijau", {K: em_ok}, R2, False)
    case("RE_CAS $elemMatch hanya mencocokkan id (tanpa prasyarat) → MERAH", {K: em_no}, R2, True)
    pas_ok = "async def f():\n    await place_roll(roll, wh, node, actor=a, cas={\"status\": \"receiving\"})\n"
    pas_no = "async def f():\n    await place_roll(roll, wh, node, actor=a)\n"
    case("RE_CAS prasyarat status diteruskan ke penulis (cas={\"status\"…}) → hijau", {K: pas_ok}, R2, False)
    case("RE_CAS penulis dipanggil tanpa prasyarat cas= → MERAH", {K: pas_no}, R2, True)
    del_ok = "async def f():\n    r = await db.rolls.delete_one({\"id\": i, \"status\": \"receiving\"})\n"
    del_no = "async def f():\n    r = await db.rolls.delete_one({\"id\": i})\n"
    case("RE_CAS hapus bersyarat status → hijau", {K: del_ok}, R2, False)
    case("RE_CAS hapus tanpa syarat status → MERAH", {K: del_no}, R2, True)

    nd_ok = ("async def f():\n    _cas = {\"id\": i, \"status\": \"waiting\"}\n"
             "    u = await db.po.find_one_and_update(\n        _cas, {\"$set\": {}})\n")
    nd_no = ("async def f():\n    _cas = {\"id\": i}\n    u = await db.po.find_one_and_update(\n        _cas, {\"$set\": {}})\n")
    case("RE_CAS filter bernama berisi status → find_one_and_update(_cas, …) → hijau", {K: nd_ok}, R2, False)
    case("RE_CAS filter bernama TANPA status → MERAH", {K: nd_no}, R2, True)
    nu_ok = ("async def f():\n    _cas = {\"id\": i, \"status\": s}\n    res = await db.po.update_one(_cas, {\"$set\": u,\n"
             "                                       \"$push\": {}})\n    if not res.modified_count:\n        raise X\n")
    nu_no = nu_ok.replace("    if not res.modified_count:\n        raise X\n", "    return res\n")
    case("RE_CAS update_one(filter bernama berstatus) + modified_count diperiksa → hijau", {K: nu_ok}, R2, False)
    case("RE_CAS update_one(filter bernama berstatus) TANPA memeriksa hasil → MERAH", {K: nu_no}, R2, True)
    ui_ok = ("async def f():\n    lock = await db.c.update_one({\"id\": s, \"status\": {\"$ne\": \"merged\"}},\n"
             "                                {\"$set\": {\"merge_lock\": t}})\n    if not lock.modified_count:\n        raise X\n")
    ui_no = ui_ok.replace("    if not lock.modified_count:\n        raise X\n", "")
    case("RE_CAS update_one berprasyarat status + modified_count diperiksa → hijau", {K: ui_ok}, R2, False)
    case("RE_CAS update_one berprasyarat status TANPA memeriksa hasil → MERAH", {K: ui_no}, R2, True)
    hc_ok = "async def f():\n    res = await db.inventory_rolls.update_one(held_cas(roll), {\"$set\": {}})\n"
    hc_no = "async def f():\n    res = await db.inventory_rolls.update_one({\"id\": roll[\"id\"]}, {\"$set\": {}})\n"
    case("RE_CAS update_one(held_cas(roll)) → hijau", {K: hc_ok}, R2, False)
    case("RE_CAS update_one roll tanpa held_cas → MERAH", {K: hc_no}, R2, True)
    emu_ok = ("async def f():\n    res = await db.mko.update_one(\n        {\"id\": m, \"saga_lock\": {\"$exists\": False},\n"
              "         \"steps\": {\"$elemMatch\": {\"seq\": q, \"status\": \"issued\"}}}, {})\n")
    emu_no = emu_ok.replace("\"status\": \"issued\"", "\"seq2\": q")
    case("RE_CAS update_one $elemMatch berprasyarat status unsur → hijau", {K: emu_ok}, R2, False)
    case("RE_CAS update_one $elemMatch tanpa prasyarat → MERAH", {K: emu_no}, R2, True)
    # ── PK-33 — klaim lewat alias `saga` + pelepasan di `finally:` ────────────────────────────────────────────────
    alias_ok = ("async def f():\n    from services import atomic_claim as saga\n    await saga.claim('x', i, 'a')\n"
                "    try:\n        out = await sub()\n    except ValueError as e:\n"
                "        raise HTTPException(status_code=400, detail=str(e))\n    finally:\n        await saga.release('x', i)\n")
    alias_no = alias_ok.replace("        await saga.release('x', i)\n", "        pass\n")
    case("claim alias `saga` + release di finally (400 di dalam try) → hijau", {K: alias_ok}, R1, False)
    case("claim alias `saga`, finally TANPA release → MERAH", {K: alias_no}, R1, True)

    # ── PK-33 B.4 — mekanisme `unit` ─────────────────────────────────────────────────────────────────────────────────
    UNITS = {"PK-99": "dikerjakan", "PK-98": "selesai", "PK-97": "tervalidasi", "PK-96": "siap"}
    RU = lambda r: {K: ("unit", r)}  # noqa: E731
    case("unit: ID dikenal, status dikerjakan → hijau", {K: no_claim}, RU("PK-99: jalur tulis ini diganti satu pintu oleh unit itu"), False, units=UNITS)
    case("unit: ID dikenal, status siap → hijau", {K: no_claim}, RU("PK-96: jalur tulis ini diganti satu pintu oleh unit itu"), False, units=UNITS)
    case("unit: ID tak dikenal di INDEKS_UNIT → MERAH", {K: no_claim}, RU("PK-00: jalur tulis ini diganti satu pintu oleh unit itu"), True,
         units=UNITS, expect_msg="tidak dikenal")
    case("unit: status selesai → MERAH (basi, sebut unit sudah selesai)", {K: no_claim}, RU("PK-98: jalur tulis ini diganti satu pintu oleh unit itu"), True,
         units=UNITS, expect_msg="sudah selesai")
    case("unit: status tervalidasi → MERAH", {K: no_claim}, RU("PK-97: jalur tulis ini diganti satu pintu oleh unit itu"), True, units=UNITS)
    case("unit: alasan sesudah ID < 20 huruf → MERAH", {K: no_claim}, RU("PK-99: diganti unit itu sendiri"[:20]), True, units=UNITS)
    case("unit: alasan tanpa awalan ID → MERAH", {K: no_claim}, RU("jalur tulis ini diganti satu pintu oleh unit lain"), True, units=UNITS)
    st = unit_statuses("| 1 | PK-99 | a | — | r |\n| 2 | PK-98 | b | — | r |\n", "| 1 | PK-99 | a | — | dikerjakan |  |\n| 2 | PK-98 | b | — | selesai | x |\n")
    report("unit_statuses membaca ID dari INDEKS dan status dari STATUS", st == {"PK-99": "dikerjakan", "PK-98": "selesai"}, f"{st}")
    # ── PK-33 U10 — alasan `none` yang hanya berbunyi "aman" ─────────────────────────────────────────────────────────
    case("none: alasan hanya 'aman …' (tanpa MENGAPA) → MERAH", {K: no_claim}, {K: ("none", "aman. aman, aman — aman; aman aman")}, True)
    case("none: alasan menyebut mengapa ulangan aman → hijau", {K: no_claim},
         {K: ("none", "satu dokumen $set nilai sama; ulangan menulis nilai yang sama")}, False)

    # ── G7-T3 — nasib kunci bila prosesnya mati ─────────────────────────────────────────────────────────────────────
    def nasib(name, sumber, expect_red, expect_msg="", menunggu=None):
        kepala = "from services import atomic_claim as saga\n"
        aksi = aksi_kunci({b: kepala + s for b, s in sumber.items()})
        g = periksa_nasib(Guard("INV-ATOMIC-01", name), aksi, {"terus"}, {"lepas"}, menunggu or {})
        ok = bool(g.violations) == expect_red and (not expect_msg or any(expect_msg in v for v in g.violations))
        report(name, ok, "MERAH" if g.violations else "hijau")

    klaim = "async def f(d, n=None):\n    await saga.claim('x', d, {}{})\n"
    nasib("kunci: aksi baru tanpa pelanjut → MERAH", {"a.py": klaim.format("'baru'", "")}, True, "tidak terdaftar")
    nasib("kunci: aksi baru lewat kunci_baru → MERAH", {"a.py": "def f():\n    return saga.kunci_baru('baru', 'x', {})\n"}, True, "tidak ada pelanjutnya")
    nasib("kunci: berniat dan berpelanjut → hijau", {"a.py": klaim.format("'terus'", ", niat={'a': 1}")}, False)
    nasib("kunci: berniat tetapi hanya terdaftar lepas sendiri → MERAH", {"a.py": klaim.format("'lepas'", ", niat={'a': 1}")}, True)
    nasib("kunci: tanpa niat dan terdaftar lepas sendiri → hijau", {"a.py": klaim.format("'lepas'", "")}, False)
    nasib("kunci: berpelanjut tetapi klaimnya tanpa niat (tidak pernah diteruskan) → MERAH", {"a.py": klaim.format("'terus'", "")}, True)
    nasib("kunci: aksi bertambahan `:rincian` dibaca awalannya → hijau", {"a.py": klaim.format("f'lepas:{d}'", "")}, False)
    nasib("kunci: aksi tidak terbaca → MERAH", {"a.py": klaim.format("d.jenis()", "")}, True, "tidak terbaca")
    nasib("kunci: `claim` milik modul lain tidak dihitung → hijau", {"a.py": "async def f(d):\n    await desain.claim(d, 1, 'baru')\n"}, False)
    lewat = "async def pegang(d, aksi, n=None):\n    await saga.claim('x', d, aksi, niat=n)\n"
    nasib("kunci: aksi dari parameter, pemanggil modul lain memakai aksi baru → MERAH",
          {"m.py": lewat, "a.py": "from services import m\nasync def f(d):\n    await m.pegang(d, 'baru')\n"}, True, "'baru'")
    nasib("kunci: aksi dari parameter, semua pemanggil terdaftar → hijau", {"m.py": lewat + "async def f(d):\n    await pegang(d, 'lepas')\n"}, False)
    nasib("kunci: aksi dari peta konstanta → isinya dibaca (MERAH karena 'baru')",
          {"a.py": "P = {'a': ('x', 'lepas'), 'b': ('y', 'baru')}\nasync def f(d, k):\n    c, aksi = P[k]\n    await saga.claim(c, d, aksi)\n"}, True, "'baru'")
    nasib("kunci: aksi beralasan di TANPA_PELANJUT → hijau", {"a.py": klaim.format("'lama'", "")}, False, menunggu={"lama": "alasan yang cukup panjang untuk lolos"})
    nasib("kunci: baris TANPA_PELANJUT yang aksinya sudah terdaftar → MERAH", {"a.py": klaim.format("'lepas'", "")}, True, "Hapus barisnya",
          {"lepas": "alasan yang cukup panjang untuk lolos"})
    nasib("kunci: alasan TANPA_PELANJUT pendek → MERAH", {"a.py": klaim.format("'lama'", "")}, True, "terlalu pendek", {"lama": "nanti"})

    real = periksa()
    ok = not real.violations
    report(f"kode nyata saat ini HIJAU ({len(real.violations)} pelanggaran)", ok, "hijau" if ok else "MERAH")
    for v in real.violations:
        print(f"    ✗ {v[:200]}")
    print(f"{G if not fails else R}  SELF-TEST {'HIJAU' if not fails else 'MERAH'} ({n_case} kasus, {fails} gagal).{X}")
    return 1 if fails else 0


def main() -> int:
    if "--self-test" in sys.argv:
        return self_test()
    return periksa().finish()


if __name__ == "__main__":
    sys.exit(main())
