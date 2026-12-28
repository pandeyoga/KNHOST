"""services/approval_backlog_service.py — SATU sumber "apa yang menunggu keputusan".

MASALAH YANG DISELESAIKAN (terukur 2026-08-15)
=============================================
Angka "berapa yang menunggu persetujuan" dulu dihitung di TIGA tempat berbeda dan
ketiganya tidak pernah sama:

  1. KPI beranda (`home_service`) → `approval_service.get_pending_approvals_count()`
     yang menghitung koleksi `approval_requests`. Koleksi itu **tak pernah diisi
     siapa pun** (`create_approval_request()` nol pemanggil) → KPI SELALU **0**.
  2. Daftar rincian di beranda manajer → 4 baris buatan sendiri → **6**.
  3. Layar "Pusat Persetujuan" → 7 sumber yang diambil & dihitung di BROWSER,
     jadi angkanya hanya sebesar yang boleh dibaca peran itu.

Kenyataan di basis data: **16** dokumen memang menunggu keputusan. Orang yang
pekerjaannya menyetujui melihat "0" di berandanya lalu pulang; kalau ia membuka
Pusat Persetujuan ia melihat angka ketiga lagi. Tidak ada error, tidak ada uji
yang gagal — hanya angka yang berbohong.

Modul ini menjadi SATU-SATUNYA tempat definisi itu ditulis. KPI beranda, rincian
beranda, dan ringkasan Pusat Persetujuan semuanya membaca dari sini, sehingga
mustahil berbeda pendapat. Penjaga `scripts/guardrails/verify_home_kpi.py`
(INV-HOME-01) menegakkannya lewat HTTP nyata + hitung-ulang mandiri dari MongoDB.

ATURAN MENAMBAH ANTREAN BARU
---------------------------
Satu baris = satu keadaan dokumen yang MENUNGGU KEPUTUSAN ORANG, dan `view`-nya
WAJIB layar yang benar-benar ada di `AppViewRouter.jsx` (dijaga invarian D). Jangan
menambah baris yang tak punya tempat kerja — angka tanpa jalan hanya membuat panik.
"""
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from db import db

#: Fase 4 · R5 (26 Okt) — SO yang sudah MATI. Kedaluwarsa/batal tidak membersihkan entri `pending_approvals`, jadi
#: dulu baris `sales_order` menghitung keputusan yang tak akan pernah berarti (data acuan: ketiga SO di antrean =
#: KANDA/SO-00001 & KSC/SOS-00003 kedaluwarsa, KSC/SOS-00013 batal). "Reservasi kedaluwarsa — buat pesanan baru".
SO_DEAD_STATUSES: Tuple[str, ...] = ("cancelled", "expired", "rejected", "void", "done")

#: (kunci, label, layar tujuan, koleksi, query) — urut sesuai kelaziman kerja.

#: Tinjauan akhir G6 M-1 (INV-HOME-01) — SATU definisi "tagihan menunggu keputusan": diajukan (`pending_approval`) ATAU
#: faktur jasa makloon yang SELISIHNYA menunggu persetujuan (tagihan tetap `awaiting_invoice`, pengajuan
#: `invoice_variance_request` menunggu — G6-B T3-I3). Dipakai antrean `vendor_bill` (+ saringan jenis Hutang Usaha) dan
#: tab "Menunggu Persetujuan" Tagihan Supplier (`GET /vendor-bills?status=pending_approval` + hitungan tabnya). `$nor`
#: (bukan `$or`/`$and`) supaya tidak bertabrakan dengan saringan cakupan/lokasi/jenis.
Q_TAGIHAN_MENUNGGU_ACC: Dict[str, Any] = {
    "status": {"$in": ["pending_approval", "awaiting_invoice"]},
    "$nor": [{"status": "awaiting_invoice", "invoice_variance_request.status": {"$ne": "menunggu"}}]}

#: SATU definisi "pesanan menunggu keputusan" (antrean, beranda, Tanya KN). SSOT = `pending_approvals`; `status` lama tetap
#: dihitung supaya dokumen tahap sebelumnya tidak hilang. SO mati tidak menunggu siapa pun (R5). SO yang permintaannya sudah
#: DITOLAK tanpa ada yang masih menunggu = giliran sales (ajukan ulang / harga normal / batal), bukan antrean pemutus.
Q_SO_MENUNGGU_ACC: Dict[str, Any] = {
    "status": {"$nin": list(SO_DEAD_STATUSES)},
    "$or": [{"pending_approvals.status": "pending"},
            {"status": "waiting_approval", "pending_approvals.status": {"$ne": "rejected"}}]}

QUEUES: List[tuple] = [
    ("sales_order", "Pesanan penjualan menunggu ACC", "approval-inbox", "sales_orders",
     Q_SO_MENUNGGU_ACC),
    ("so_cancel", "Pembatalan/tutup sisa pesanan menunggu ACC", "approval-inbox", "sales_orders",
     {"cancel_request.status": "pending"}),
    ("purchase_order", "Pesanan pembelian menunggu ACC", "purchase-approval",
     "purchase_orders", {"status": "waiting_approval"}),
    ("price", "Permintaan harga khusus", "price-approvals", "price_approvals",
     # yang tertaut SO sudah terhitung di baris `sales_order` (hindari dobel).
     {"status": "pending", "$or": [{"so_id": ""}, {"so_id": None},
                                   {"so_id": {"$exists": False}}]}),
    ("purchase_requisition", "Permintaan pembelian (PR) menunggu ACC",
     "purchase-requisitions", "purchase_requisitions", {"status": "pending_approval"}),
    # G1-H — order makloon tanpa PR, atau yang nilainya naik sesudah lahir; jenjangnya sama dengan PR.
    ("makloon_order", "Order makloon menunggu ACC", "makloon-orders", "makloon_orders",
     {"approval_status": "pending", "status": {"$ne": "cancelled"}}),
    ("sales_return", "Retur penjualan menunggu ACC", "returns", "sales_returns",
     {"status": "pending_approval"}),
    ("purchase_return", "Retur pembelian menunggu ACC", "purchase-returns", "purchase_returns",
     {"status": "pending_approval"}),
    ("amendment", "Koreksi & amandemen menunggu ACC", "amendments", "doc_amendments",
     # Koleksinya `doc_amendments` (bukan `amendments` — itu nama ROUTE-nya). Versi
     # pertama baris ini salah menebak nama koleksi sehingga menghitung 0 sementara
     # layar Pusat Persetujuan menampilkan 1 amandemen menunggu: ketidaksesuaian itu
     # langsung terlihat begitu KEDUA angka dipasang di satu layar — alasan kenapa
     # ringkasan antrean ditaruh persis di atas daftarnya.
     {"status": "pending_approval"}),
    ("interco", "Transaksi antar-PT menunggu ACC", "interco-transactions",
     # US22 — di atas `antar_entitas.approval_threshold_rupiah` transaksi antar-PT
     # otomatis menunggu persetujuan. Tanpa baris ini ambang itu menahan uang
     # tanpa satu pun angka yang memberi tahu siapa pun.
     "interco_transactions", {"status": "waiting_approval"}),
    ("cycle_count", "Stock opname menunggu ACC", "operations", "cycle_count_sessions",
     {"status": "submitted"}),
    ("rnd_spec", "Spesifikasi produk menunggu ACC (SKU lahir)", "rnd-specs", "md_specs",
     {"status": "review"}),
    ("rnd_sample", "Sample menunggu keputusan", "rnd-samples", "md_samples",
     {"status": {"$in": ["in_progress", "assessed"]},
      "decision.supplier_id": {"$in": ["", None]}}),
    # ── FASE S (2026-08-23) — SENGAJA BUKAN ANTREAN: `POST /rnd/samples/{id}/finish`
    # dan `POST /rnd/samples/{id}/deliver`.
    # Keputusan pemilik sesi FASE S: menandai sample JADI dan mencatat PENGIRIMANNYA
    # adalah **pencatatan pelaksanaan**, bukan keputusan yang menunggu persetujuan
    # siapa pun. Karena itu keduanya memakai izin `rnd.submit` (pelaksana), bukan
    # `rnd.decide`, dan TIDAK didaftarkan sebagai antrean di sini.
    # Alasan itu ditulis DI SINI — bukan di `verify_approval_queues.DOOR_EXEMPT` —
    # karena `DOOR_RE` hanya mengenali path ber-kata `approve|reject|verify|decide`,
    # sehingga entri di sana akan langsung dianggap "klasifikasi basi" dan
    # memerahkan INV-APPR-01 atas alasan yang salah.
    # Yang MENJAGA keputusan ini tetap benar adalah `INV-SAMPLE-01` aturan G: gate itu
    # memeriksa kedua endpoint masih memakai izin pelaksana dan urutannya (jadi → kirim)
    # ditegakkan server. Begitu suatu hari pengiriman sample memang harus disetujui,
    # ganti izinnya ke pintu keputusan dan daftarkan barisnya di sini — gate akan
    # menuntutnya.
    ("special_order", "Pesanan khusus menunggu ACC", "special-orders", "special_orders",
     {"status": "pending_approval"}),
    # ── FASE F-6 (2026-08-17) — 14 ANTREAN YANG SELAMA INI TAK TERHITUNG ─────────
    # Baris `generic` (mesin persetujuan `approval_requests`) DIHAPUS: koleksinya tak
    # pernah diisi siapa pun, endpoint & izin `approval.approve` dipensiunkan — rincian
    # di `services/approval_service.py`. Menghitung koleksi mati membuat orang percaya
    # ada pintu yang sebenarnya tidak ada.
    #
    # Sebagai gantinya, sapuan bukti (endpoint `approve|reject|verify|decide` di KODE +
    # sapuan status di DATA) menemukan pintu keputusan NYATA yang sudah lama hidup tanpa
    # satu pun baris antrean yang menghitungnya. Selama itu KPI "Persetujuan Menunggu"
    # tetap berbohong — hanya dengan selisih yang lebih kecil. Penjaga INV-APPR-01
    # (`scripts/guardrails/verify_approval_queues.py`) kini membuat pintu baru mustahil
    # ditambahkan tanpa antreannya.
    ("transfer", "Transfer gudang menunggu ACC", "operations", "warehouse_transfers",
     {"status": "waiting_approval"}),
    ("contra_bon_verify", "Kontrabon menunggu verifikasi", "contra-bons", "contra_bons",
     {"status": "submitted"}),
    ("contra_bon_approve", "Kontrabon menunggu persetujuan", "contra-bons", "contra_bons",
     {"status": "verified"}),
    ("contra_bon_dispute", "Kontrabon bersengketa menunggu keputusan", "contra-bons",
     "contra_bons", {"status": "disputed"}),
    ("internal_request", "Permintaan internal antar-PT menunggu keputusan",
     "internal-requests", "internal_requests", {"status": "submitted"}),
    # FASE D — permintaan desain yang HASILNYA sudah diserahkan menunggu keputusan
    # atasan (ACC / minta revisi ber-alasan). Tanpa baris ini `INV-APPR-01` memerah
    # karena menemukan pintu `/approve` & `/reject` di router tanpa antrean.
    ("design_request", "Permintaan desain menunggu keputusan", "design-requests",
     "design_requests", {"status": "delivered"}),
    # FASE I — barang yang DITAHAN karena warna/handfeel beda dari sample yang di-ACC.
    # Yang menunggu di sini BUKAN "inspeksi belum selesai" (itu pekerjaan, bukan
    # keputusan) melainkan tahanan yang hanya MANAJER boleh melepas (keputusan
    # pemilik #5). Tanpa antrean ini, barang bisa tertahan di gudang berminggu-minggu
    # tanpa ada satu pun layar yang menyebutnya.
    ("inspection_hold", "Barang ditahan (warna/handfeel) menunggu keputusan manajer",
     "inspections", "inspections",
     # Fase 4 · R5 — pintu `reject-hold` (MD Quality MENOLAK barang) memutus tahanan tetapi roll TETAP ditahan
     # (`hold` tidak dilepas). Baris yang sudah ditolak bukan lagi "menunggu keputusan" → dikecualikan.
     {"lines": {"$elemMatch": {"hold": True, "md_quality_decision.action": {"$ne": "reject"}}},
      "status": {"$in": ["assigned", "in_progress", "done"]}}),
    ("interco_return", "Retur antar-PT menunggu persetujuan", "interco-transactions",
     # Dual control: pembuat ≠ penyetuju, dan dokumen retur langsung menunggu begitu
     # dibuat (`draft` → `approved`), jadi `draft` di SINI benar-benar keadaan menunggu.
     "interco_returns", {"status": "draft"}),
    # G4-C T9 (VB-2) — tagihan BIAYA punya antreannya sendiri (izin `expense_bill.approve`); antrean tagihan pemasok tidak
    # menghitungnya lagi. R1 (M9-1) — SATU definisi tagihan biaya (`vendor_kind.Q_TAGIHAN_BIAYA`: tagihan biaya ATAU
    # berpotret Hutang Biaya, mis. tagihan kampanye ke pemasok non-produk) — sama dengan pembaca & izin T6–T8.
    # G6-B (putaran perbaikan 1, T3-I3; L3 tanpa antrean baru) — + faktur jasa makloon yang SELISIHNYA menunggu
    # persetujuan (tagihan tetap `awaiting_invoice`, pengajuan `invoice_variance_request` menunggu). `$nor` (bukan
    # `$or`/`$and`) supaya tidak bertabrakan dengan saringan cakupan/lokasi papan.
    # Tinjauan akhir G6 M-1 (INV-HOME-01) — definisinya SATU dengan tab "Menunggu Persetujuan" layar tujuannya
    # (`Q_TAGIHAN_MENUNGGU_ACC`; layar dibuka dengan saringan itu, `QUEUE_PRESETS`).
    ("vendor_bill", "Tagihan supplier menunggu ACC", "vendor-bills", "vendor_bills",
     {**Q_TAGIHAN_MENUNGGU_ACC, "bill_type": {"$ne": "expense"}, "ap_ledger": {"$ne": "biaya"}}),
    ("expense_bill", "Tagihan biaya menunggu ACC", "vendor-bills", "vendor_bills",
     {"status": "pending_approval", "$or": [{"bill_type": "expense"}, {"ap_ledger": "biaya"}]}),
    # G5-B (E7 + VB-4) — Uang Muka Pemasok tanpa PO yang diajukan (pemasok produk, mitra makloon, pemasok non-produk);
    # pintu `/supplier-prepayments/{id}/approve` dengan izin per jenis hutang dokumen.
    ("supplier_prepayment", "Uang muka pemasok menunggu ACC", "ap-by-supplier", "supplier_prepayments",
     {"status": "submitted"}),
    ("landed_cost", "Voucher biaya masuk menunggu ACC", "landed-cost",
     "landed_cost_vouchers", {"status": "pending_approval"}),
    ("cash_advance", "Uang muka (panjar) menunggu ACC", "cash-advances", "cash_advances",
     # Persetujuan berjenjang: atasan → pimpinan → finance. Ketiganya = menunggu orang.
     {"status": {"$in": ["pending_atasan", "pending_pimpinan", "pending_finance"]}}),
    ("cash_advance_settlement", "Pertanggungjawaban uang muka menunggu ACC",
     "cash-advances", "cash_advance_settlements", {"status": "submitted"}),
    ("makloon_claim", "Klaim makloon menunggu ACC", "makloon-claims", "makloon_orders",
     # Klaim menempel pada LANGKAH proses (`steps[].claim`), bukan dokumen tersendiri.
     {"steps.claim.status": "pending_approval"}),
    ("period_unlock", "Permintaan buka periode menunggu ACC", "period-unlock",
     "period_unlock_requests", {"status": "pending"}),
    # KF-T6 (GL-06) — usulan jurnal manual yang menunggu orang kedua (`kontrol.jurnal_manual.min_orang` = 2); pintu
    # keputusannya `gl.py` `/gl/journal-proposals/{id}/approve|reject`, layarnya pita di Buku Besar.
    ("journal_proposal", "Usulan jurnal manual menunggu orang kedua", "general-ledger", "journal_proposals",
     {"status": "pending"}),
    # Kas & Bank 1 (Tugas 6) — Pindah Dana yang menunggu orang kedua (`kontrol.pindah_dana.*`; juga dokumen yang kasnya
    # gagal terbit dan diteruskan lewat Setujui). Pintunya `POST /api/fund-transfers/{id}/approve` (`cash.approve`);
    # layar Kas & Bank › Pindah Dana (preset saringan "Menunggu persetujuan").
    ("fund_transfer", "Pindah Dana menunggu persetujuan", "fund-transfers", "fund_transfers",
     {"status": "menunggu_persetujuan"}),
    # Kas & Bank 1 (Tugas 6) — usulan pindah saldo kas ke akun per rekening yang menunggu orang kedua (sekali per PT).
    # Pintunya `POST /api/kas-per-rekening/usulan/{id}/setujui|tolak` (`accounting.manage`); layar Kas & Bank › Akun per
    # rekening. Usulan `memproses` (persetujuan terhenti) tampil di Posting Gagal bila jurnalnya gagal, bukan di sini.
    ("pindah_saldo_kas", "Pindah saldo kas per rekening menunggu persetujuan", "kas-per-rekening",
     "cash_account_cutovers", {"status": "menunggu"}),
    # Kas & Bank 4 (Tugas 4b) — usulan pindah saldo uang muka pemasok ke akun uang muka pemasok PT yang menunggu orang
    # kedua (sekali per PT, pola `pindah_saldo_kas`). Pintunya `POST /api/uang-muka-pemasok/pindah/{id}/setujui|tolak`
    # (`accounting.manage`); layar Kas & Bank › Pindah saldo uang muka pemasok (tab tersembunyi). Usulan `memproses`
    # (jurnal susulan gagal) tampil di Posting Gagal, bukan di sini.
    ("pindah_uang_muka_pemasok", "Pindah saldo uang muka pemasok menunggu persetujuan", "uang-muka-pemasok",
     "supplier_advance_cutovers", {"status": "menunggu"}),
    # Kas & Bank 2 (Tugas 4) — kas keluar manual di atas batas PT yang menunggu orang kedua
    # (`kontrol.kas_keluar_manual.*`; juga pengajuan yang kasnya gagal terbit dan diteruskan lewat Setujui). Pintunya
    # `POST /api/cash-out-requests/{id}/approve|reject` (`cash.approve`); layar Kas & Bank › Transaksi Kas bagian
    # "Menunggu persetujuan" (preset).
    ("cash_out_request", "Kas keluar manual menunggu", "cash-management", "cash_out_requests",
     {"status": "menunggu_persetujuan"}),
    # Kas & Bank 3 (C3) — opname kas berselisih yang menunggu orang kedua (`kontrol.selisih_kas`; juga opname yang kas
    # penyesuaiannya gagal terbit dan diteruskan lewat Setujui). Pintunya `POST /api/cash-counts/{id}/approve|reject`
    # (`cash.approve`); layar Kas & Bank › Opname Kas (tab tersembunyi, preset "Menunggu persetujuan").
    ("cash_count", "Selisih opname kas menunggu keputusan", "cash-counts", "cash_counts",
     {"status": "menunggu_persetujuan"}),
    # G5-C (KK-1) — pengeluaran kas kecil di atas batas lokasi yang menunggu orang kedua (`kontrol.pengeluaran_kas_kecil`).
    # Pintunya `POST /api/kas-kecil/pengeluaran/{id}/approve|reject` (`petty_expense.approve`); layar Kas & Bank › Kas
    # Kecil bagian Pengeluaran (preset saringan "Menunggu persetujuan").
    ("petty_expense", "Pengeluaran kas kecil menunggu persetujuan", "petty-cash", "petty_expenses",
     {"status": "menunggu_persetujuan"}),
    # G5-C (KK-1) — klaim reimbursement karyawan yang diajukan dan menunggu persetujuan (`reimbursement.approve`). Pintunya
    # `POST /api/kas-kecil/reimbursement/{id}/approve|reject`; layar Kas Kecil bagian Reimbursement (preset).
    ("reimbursement", "Klaim reimbursement karyawan menunggu persetujuan", "petty-cash", "reimbursement_claims",
     {"status": "diajukan"}),
    # AG-T5 — kartu tindakan asisten golongan C (uang keluar dan jurnal) yang disetujui pembuatnya dan menunggu orang
    # kedua (`kontrol.asisten_uang_keluar.*`). Pintu keputusannya `POST /api/ai/actions/{id}/second`; layar Tanya KN ›
    # Tindakan › Menunggu orang lain (preset `QUEUE_PRESETS`).
    ("ai_card_second", "Tindakan asisten menunggu orang kedua", "tanya-kn", "ai_action_proposals",
     {"status": "awaiting_second"}),
    ("hr_leave", "Pengajuan cuti menunggu ACC", "hr-leave", "hr_leave_requests",
     {"status": "pending"}),
    # KM-T3 — lembar insentif yang diajukan penyiap dan menunggu pengesahan (`incentive.approve`; kontrol dua orang
    # `kontrol.lembar_insentif.*`). Pintunya `POST /api/incentive/sheets/{id}/approve|return`; layar SDM › Kinerja &
    # Insentif › Lembar Insentif.
    ("incentive_sheet", "Lembar insentif menunggu pengesahan", "incentive-sheets", "incentive_sheets",
     {"status": "submitted"}),
    ("hr_overtime", "Pengajuan lembur menunggu ACC", "hr-overtime", "hr_overtime",
     {"status": "pending"}),
    # ── UTANG ALUR F-6.7 DIBAYAR (2026-08-18) — 4 antrean yang dulu SENGAJA dibebaskan
    # dari penjaga karena alurnya belum memungkinkan menghitungnya dengan jujur.
    # Alasan pembebasannya bertanda "UTANG ALUR" di `verify_approval_queues.DOOR_EXEMPT`;
    # sekarang alurnya diperbaiki, jadi pembebasannya DIHAPUS dan digantikan baris ini.
    ("hr_payroll", "Penggajian menunggu pengesahan", "hr-payroll-runs", "hr_payroll_runs",
     # Dulu pengesahan bekerja dari `draft` → draf yang masih dikerjakan HR tak bisa
     # dibedakan dari yang siap disahkan, sehingga menghitungnya = menyebut pekerjaan
     # orang sebagai antrean. Kini ada langkah "Ajukan" (`pending_approval`).
     {"status": "pending_approval"}),
    # Fase 3 · P8 (D-09) — tujuan `cs-design-gallery` → `rnd-designs`: id lama kini alias ke mode GALERI (hanya desain
    # ACC), padahal antrean ini berisi desain yang BELUM disahkan — itu tampil di mode Master Desain & Pattern.
    ("design_gallery", "Desain menunggu pengesahan", "rnd-designs", "design_gallery",
     # Sama seperti payroll: `draft` adalah keadaan bekerja milik desainer.
     {"status": "pending_approval"}),
    ("payment_variance", "Selisih pembayaran menunggu keputusan", "payment-plans",
     # Keadaan menunggunya TIDAK butuh status dokumen baru: ia sudah presisi sebagai
     # (selisih perlu diputus) DAN (belum ada dokumen keputusannya) pada kwitansi.
     # Query ini SAMA dengan `payment_variance_service.pending()` yang sudah lama
     # dipakai layar antrean finance — jadi angka beranda & layar mustahil berbeda.
     "ar_receipts", {"status": {"$ne": "void"}, "variance.needs_decision": True,
                     "variance.decision_id": ""}),
    ("so_verify", "Pesanan menunggu verifikasi administratif", "sales-admin-desk",
     # Verifikasi menempel sebagai `sales_orders.verification` (bukan status dokumen),
     # jadi barisnya harus dibatasi ke tahap yang memang menunggu Admin Sales DAN
     # dikecualikan dari yang sudah dihitung baris `sales_order` (anti dobel-hitung:
     # pesanan yang menunggu keputusan manajer bukan pekerjaan verifikasi).
     "sales_orders", {"status": {"$in": ["reserved", "waiting_stock"]},
                      "verification.status": {"$ne": "verified"},
                      "pending_approvals.status": {"$ne": "pending"}}),
    # ── Fase 4 · R5 (26 Okt, keputusan pemilik #1) — pintu keputusan tanpa antrean & antrean bayangan yang ditemukan
    # INV-APPR-01 masuk Pusat Persetujuan + KPI Beranda. Keputusannya tetap di layar kerja masing-masing (`view`).
    # Klaim kepemilikan desain (Manajer, `design_ownership.decide`). Desain yang SEKALIGUS menunggu pengesahan
    # sudah dihitung `design_gallery` — satu dokumen satu antrean (invarian C); klaimnya diputus di layar yang sama.
    ("design_claim", "Klaim kepemilikan desain menunggu keputusan", "rnd-designs", "design_gallery",
     {"claims.status": "pending", "status": {"$ne": "pending_approval"}}),
    # Override batas kredit MANDIRI (Pelanggan/POS, tanpa SO; diputus Manajer di Pusat Persetujuan tab Kredit).
    # Yang tertaut SO (`order_id`) sudah dihitung baris `sales_order` lewat entri `pending_approvals` kredit.
    ("credit_override", "Override batas kredit pelanggan menunggu ACC", "approval-inbox", "credit_overrides",
     {"status": "pending", "$or": [{"order_id": ""}, {"order_id": None}, {"order_id": {"$exists": False}},
                                   # CR-T3 — izin lingkup pesanan dari kartu pelanggan/checkout (tanpa entri di pesanan)
                                   {"scope": "pesanan", "has_so_entry": {"$ne": True}}]}),
    # Nota kredit batal item Pesanan Khusus (SO terbit) menunggu tinjauan Finance (`finance_amendment.
    # review_credit_note`: koreksi/terbitkan/batalkan) — antreannya di Meja Finance ("Nota kredit batal item").
    ("od_cancel_credit_note", "Nota kredit batal item menunggu Finance", "finance-desk", "credit_notes",
     {"status": "pending_finance", "source": "od_item_cancel"}),
    # Susut/hilang bahan di mitra makloon DI ATAS toleransi (`makloon_order.approve_loss`; pencatat ≠ penyetuju).
    # MKO yang sekaligus punya klaim selisih menunggu sudah dihitung `makloon_claim` (invarian C).
    ("makloon_loss", "Susut bahan di mitra makloon menunggu persetujuan", "makloon-orders", "makloon_orders",
     {"steps.material_losses.status": "pending_approval", "steps.claim.status": {"$ne": "pending_approval"}}),
    # Selisih penerimaan PO di luar toleransi: MD penanggung jawab memutus tunggu / amendment / short-close.
    ("po_variance", "Selisih penerimaan PO menunggu keputusan", "purchasing", "po_variance_tasks",
     {"status": "open"}),
    # Pengecualian retur (di luar batas waktu / diskon tanpa barang) menunggu `sales_return.approve`. Retur yang
    # masih menunggu ACC sudah dihitung `sales_return`; retur yang ditolak/batal tidak menunggu siapa pun.
    ("sales_return_exception", "Pengecualian retur menunggu keputusan", "returns", "sales_returns",
     {"exceptions.status": "pending", "status": {"$nin": ["pending_approval", "rejected", "cancelled"]}}),
    # PLB-T6 — toko tanpa belanja menunggu keputusan manajer (pertahankan/pindah/lepas); dikerjakan di dialog meja Admin Sales.
    ("customer_dormancy", "Toko tanpa belanja menunggu keputusan", "sales-admin-desk", "customer_dormancy_cases",
     {"status": "terbuka"}),
    # PLB-T8 — permintaan pegang toko lepas menunggu keputusan Admin Sales (dialog di meja Admin Sales).
    ("customer_claim", "Permintaan pegang toko lepas", "sales-admin-desk", "customer_claim_requests",
     {"status": "diajukan"}),
    # PLB-T9 — verifikasi toko (foto + lokasi) menunggu keputusan Admin Sales (dialog di meja Admin Sales).
    ("customer_verification", "Verifikasi toko menunggu keputusan", "sales-admin-desk", "customers",
     {"verification.status": "menunggu", "status": {"$nin": ["merged", "inactive"]}}),   # review akhir M5
    # BSK (spec §9/§12) — pengajuan penghapusan barang BS menunggu `bs.approve` (layar Stok & ATP › Barang BS ›
    # Penghapusan). Yang sudah disetujui tetapi belum selesai tampil di Posting Gagal, bukan di sini.
    ("bs_hapus", "Penghapusan BS menunggu persetujuan", "stock-bs", "bs_penghapusan", {"status": "menunggu"}),
    # P1-E (G-9) — barang datang atau diambil tidak sesuai jumlahnya dan petugas meminta keputusan. Dulu hanya terlihat di
    # Kotak Kerja komputer. Pintunya `POST /inbound|outbound/tasks/{id}/resolve-escalation` (`wms.approve`).
    ("wms_escalation", "Barang gudang tidak sesuai menunggu keputusan", "escalations", "wms_tasks", {"status": "escalated"}),
]


#: AG-T5 — preset layar tujuan baris antrean (tab/saringan di layar `view`), dikirim bersama barisnya ke Pusat
#: Persetujuan. Baris tanpa preset tidak membawa field ini.
QUEUE_PRESETS: Dict[str, Dict[str, str]] = {"ai_card_second": {"tab": "actions", "box": "others"},
                                            # KM-T3 — Lembar Insentif dibuka dengan saringan "Diajukan".
                                            "incentive_sheet": {"status": "submitted"},
                                            # Kas & Bank 1 — Pindah Dana dibuka dengan saringan "Menunggu persetujuan".
                                            "fund_transfer": {"status": "menunggu_persetujuan"},
                                            # Kas & Bank 2 — Transaksi Kas dibuka di bagian "Menunggu persetujuan".
                                            "cash_out_request": {"status": "menunggu_persetujuan"},
                                            # Kas & Bank 3 — Opname Kas dibuka dengan saringan "Menunggu persetujuan".
                                            "cash_count": {"status": "menunggu_persetujuan"},
                                            # G5-C — Kas Kecil dibuka di bagian Pengeluaran, saringan menunggu.
                                            "petty_expense": {"bagian": "pengeluaran",
                                                              "status": "menunggu_persetujuan"},
                                            "reimbursement": {"bagian": "reimbursement", "status": "diajukan"},
                                            # Tinjauan akhir G6 M-1 — Tagihan Supplier dibuka di tab "Menunggu
                                            # Persetujuan" (definisinya `Q_TAGIHAN_MENUNGGU_ACC`, sama dengan antrean).
                                            "vendor_bill": {"status": "pending_approval"}}
QUEUE_PRESETS["bs_hapus"] = {"bagian": "penghapusan", "status": "menunggu"}   # BSK — Barang BS › Penghapusan, menunggu


def _preset(key: str) -> Dict[str, Any]:
    p = QUEUE_PRESETS.get(key)
    return {"preset": dict(p)} if p else {}


def _scope(entity_id: Optional[Any]) -> Dict[str, Any]:
    """Saringan badan usaha. Menerima `str`, `{"$in": [...]}`, atau kosong (gabungan)."""
    if not entity_id or entity_id == "all":
        return {}
    return {"entity_id": entity_id}


#: Dari mana UMUR TUNGGU satu dokumen dihitung, dan bagaimana ia disebut di layar.
#: `since` = kandidat field tanggal (yang pertama ADA & terisi dipakai) — yang paling
#: benar lebih dulu: kapan ia MULAI menunggu keputusan (diajukan), bukan kapan dibuat.
#: Tanpa daftar ini "sudah menunggu berapa lama" hanya bisa ditebak dari `created_at`,
#: padahal dokumen bisa lama berstatus draf sebelum diajukan → umurnya jadi
#: kelihatan lebih tua daripada kenyataan dan pengingat berbohong.
AGING_META: Dict[str, Dict[str, List[str]]] = {
    # INV-AGING-01 (2026-08-25) — temuan TAMBAHAN penjaga anti-tebak-field, kelas
    # yang sama dengan B1: `submitted_for_approval_at` NOL jalur tulis di seluruh
    # backend (`grep` = nol hasil di luar berkas ini) → seluruh dokumen null dan umur
    # tunggu diam-diam jatuh ke cadangan. Kebenaran yang memang ADA: entri
    # `pending_approvals[].requested_at` dibuat pada saat SO LAHIR
    # (`routers/sales_orders.py` → `so_approvals.make_approval`), jadi `created_at`
    # adalah tanggal yang SAMA — dan ia benar-benar ada di tiap dokumen.
    "sales_order": {"since": ["created_at"],
                    "number": ["number"], "title": ["customer_name"]},
    "purchase_order": {"since": ["submitted_at", "created_at"],
                       "number": ["po_number", "number"], "title": ["supplier_name"]},
    "price": {"since": ["created_at"], "number": ["number", "sku"],
              "title": ["product_name", "customer_name"]},
    "purchase_requisition": {"since": ["submitted_at", "created_at"],
                             "number": ["number"], "title": ["reason", "warehouse_name"]},
    "makloon_order": {"since": ["approval_request.at", "created_at"], "number": ["mko_number"], "title": ["final_output_name", "material_name"]},
    "sales_return": {"since": ["submitted_at", "created_at"], "number": ["number"],
                     "title": ["customer_name", "order_number"]},
    "purchase_return": {"since": ["submitted_at", "created_at"], "number": ["number"],
                        "title": ["supplier_name", "po_number"]},
    "amendment": {"since": ["proposed_at", "created_at"], "number": ["number"],
                  "title": ["doc_number", "reason_label"]},
    "interco": {"since": ["submitted_at", "created_at"], "number": ["number"],
                "title": ["counterparty_name", "notes"]},
    "cycle_count": {"since": ["submitted_at", "created_at"], "number": ["number"],
                    "title": ["name", "warehouse_name"]},
    "rnd_spec": {"since": ["submitted_at", "created_at"], "number": ["number"],
                 "title": ["title", "design_title"]},
    "rnd_sample": {"since": ["sent_at", "created_at"], "number": ["number"],
                   "title": ["title", "spec_number"]},
    # B1 DIBAYAR (2026-08-25) — versi lama menyebut `submitted_at` DAN
    # `approval_requested_at` padahal TIDAK ADA satu pun jalur tulis yang mengisinya
    # (grep di `routers/special_orders.py` + `services/special_order_service.py` = nol
    # hasil). Umur tunggu karena itu SELALU jatuh ke `created_at`: dokumen yang lama
    # berstatus `draft` lalu baru diajukan dilaporkan JAUH lebih tua dari kenyataan —
    # dan tidak ada galat apa pun yang memberi tahu. Sekarang `approval_requested_at`
    # BENAR-BENAR ditulis saat dokumen MASUK keadaan menunggu (create + ajukan +
    # naik tingkat) dan dokumen lama di-backfill dari `status_history`
    # (`scripts/migrate_special_order_approval_requested_at.py`). Penjaga
    # `scripts/guardrails/verify_aging_fields.py` (INV-AGING-01) melarang kelas
    # "field ditebak" ini lahir kembali di antrean mana pun.
    "special_order": {"since": ["approval_requested_at", "created_at"],
                      "number": ["number"], "title": ["customer_name"]},
    # ── FASE F-6 — antrean baru (field nomor/judul/tanggal DIVERIFIKASI dari dokumen
    # nyata di basis data & dari fungsi pembuatnya, bukan ditebak). Nomor yang salah
    # nama field berarti pengingat harian menyebut sesuatu yang tak bisa dicari orang.
    # INV-AGING-01 (2026-08-25) — `dest_warehouse_name`/`source_warehouse_name` BUKAN
    # field dokumen: keduanya ditempelkan saat DIBACA (`routers/transfers.py:133-134`,
    # dari koleksi `warehouses`). Membacanya dari dokumen mentah selalu kosong →
    # judul baris antrean jatuh ke "—" tanpa satu pun galat. Diganti field yang
    # BENAR-BENAR tersimpan saat transfer dibuat (`routers/transfers.py:238-239`).
    "transfer": {"since": ["created_at"], "number": ["code", "id"],
                 "title": ["notes", "requested_by"]},
    "contra_bon_verify": {"since": ["submitted_at", "created_at"], "number": ["number"],
                          "title": ["supplier_name"]},
    "contra_bon_approve": {"since": ["verified_at", "submitted_at", "created_at"],
                           "number": ["number"], "title": ["supplier_name"]},
    "contra_bon_dispute": {"since": ["disputed_at", "submitted_at", "created_at"],
                           "number": ["number"],
                           "title": ["supplier_name", "dispute_reason_code"]},
    "internal_request": {"since": ["created_at"], "number": ["number"],
                         "title": ["source_entity_name", "reason", "notes"]},
    "interco_return": {"since": ["created_at"], "number": ["number"],
                       "title": ["counterparty_name", "reason", "notes"]},
    "vendor_bill": {"since": ["invoice_variance_request.requested_at", "bill_date", "created_at"],   # G6-B
                    "number": ["bill_number", "number"],
                    "title": ["supplier_name", "supplier_invoice_no"]},
    "expense_bill": {"since": ["submitted_at", "bill_date", "created_at"],   # G4-C T9 — menunggu sejak diajukan
                     "number": ["bill_number"],
                     "title": ["supplier_name", "supplier_invoice_no"]},
    "supplier_prepayment": {"since": ["submitted_at", "created_at"], "number": ["number"],   # G5-B
                            "title": ["pihak_nama", "alasan"]},
    "landed_cost": {"since": ["submitted_at", "created_at"],
                    "number": ["voucher_number", "number"],
                    "title": ["supplier_name", "po_number"]},
    "cash_advance": {"since": ["tanggal_pengajuan", "created_at"], "number": ["number"],
                     "title": ["kegiatan", "divisi", "created_by"]},
    "cash_advance_settlement": {"since": ["created_at"], "number": ["number"],
                                "title": ["cash_advance_number", "kegiatan"]},
    "makloon_claim": {"since": ["created_at"], "number": ["mko_number", "po_number"],
                      "title": ["material_name", "final_output_name"]},
    "period_unlock": {"since": ["requested_at", "created_at"],
                      "number": ["number", "period_label", "id"],
                      "title": ["reason", "period_label"]},
    "journal_proposal": {"since": ["proposed_at"], "number": ["id"],
                         "title": ["payload.description", "proposed_by"]},
    # Kas & Bank 1 (Tugas 6) — Pindah Dana: menunggu sejak dibuat (langsung berstatus menunggu, tanpa draf); judul =
    # rekening asal. Usulan pindah saldo: sejak disiapkan; nomor = label usulan ("Pindah saldo kas {PT}").
    "fund_transfer": {"since": ["created_at"], "number": ["number"], "title": ["rekening_asal_nama", "catatan"]},
    "pindah_saldo_kas": {"since": ["disiapkan_pada", "created_at"], "number": ["label", "id"],
                         "title": ["disiapkan_oleh", "label"]},
    # Kas & Bank 4 (Tugas 4b) — usulan pindah saldo uang muka pemasok: pola `pindah_saldo_kas`.
    "pindah_uang_muka_pemasok": {"since": ["disiapkan_pada", "created_at"], "number": ["label", "id"],
                                 "title": ["disiapkan_oleh", "label"]},
    # Kas & Bank 2 (Tugas 4) — pengajuan kas keluar: menunggu sejak diajukan (langsung berstatus menunggu, tanpa draf);
    # judul = keterangan kas, cadangan nama pengaju.
    "cash_out_request": {"since": ["created_at"], "number": ["number"], "title": ["description", "pengaju.name"]},
    # Kas & Bank 3 — opname kas: menunggu sejak dihitung (langsung berstatus menunggu bila berselisih); judul = rekening.
    "cash_count": {"since": ["dihitung_pada", "created_at"], "number": ["number"],
                   "title": ["account_name", "penghitung.name"]},
    # G5-C — pengeluaran kas kecil: menunggu sejak diajukan; judul = uraian belanja, cadangan nama pengaju.
    "petty_expense": {"since": ["diajukan_pada", "created_at"], "number": ["number"],
                      "title": ["uraian", "pengaju.name"]},
    "reimbursement": {"since": ["diajukan_pada", "created_at"], "number": ["number"],
                      "title": ["karyawan.nama", "pengaju.name"]},
    # AG-T5 — umur tunggu sejak pembuat menyetujui (`first_at`), bukan sejak kartu disiapkan.
    "ai_card_second": {"since": ["first_at", "created_at"], "number": ["title"],
                       "title": ["user_name"]},
    "hr_leave": {"since": ["created_at"], "number": ["number"],
                 "title": ["employee_name", "leave_label"]},
    # KM-T3 — umur tunggu sejak diajukan (dikembalikan lalu diajukan ulang = mulai lagi).
    "incentive_sheet": {"since": ["submitted_at", "created_at"], "number": ["number"],
                        "title": ["title", "pay_period"]},
    "hr_overtime": {"since": ["created_at"], "number": ["number"],
                    "title": ["employee_name", "reason"]},
    # ── UTANG ALUR F-6.7 DIBAYAR — umur tunggu dihitung dari kapan ia MULAI menunggu
    # (diajukan), bukan kapan dibuat; kalau tidak, payroll yang lama berstatus draf
    # akan tampak menunggu berbulan-bulan dan pengingat harian berbohong.
    "hr_payroll": {"since": ["submitted_at", "created_at"],
                   "number": ["number", "period"], "title": ["period", "entity_id"]},
    "design_gallery": {"since": ["submitted_at", "created_at"],
                       "number": ["code"], "title": ["title", "design_type"]},
    "payment_variance": {"since": ["created_at"], "number": ["number"],
                         "title": ["customer_name", "method"]},
    "so_verify": {"since": ["created_at"], "number": ["number"],
                  "title": ["customer_name", "sales_name"]},
    # 2026-06 — antrean ini dipakai papan GUDANG. Fieldnya diperiksa langsung dari
    # dokumen `inspections` nyata: `started_at` ada di tiap SPK yang sudah dikerjakan,
    # dan judulnya memakai nama pemasok/pelanggan + nomor dokumen asalnya supaya
    # petugas tahu barang SIAPA yang ditahan (sebelum ini judulnya "—").
    "inspection_hold": {"since": ["started_at", "spk_date", "created_at"],
                        "number": ["number"],
                        "title": ["supplier_name", "customer_name", "ref_doc_number"]},
    # Fase 4 · R5 — antrean baru. Klaim/susut/pengecualian menempel sebagai SUB-dokumen (array) tanpa tanggal
    # tingkat-dokumen yang khusus; `updated_at` ditulis saat entri itu didorong (claim/record_loss/request).
    "design_claim": {"since": ["updated_at", "created_at"], "number": ["code"], "title": ["title"]},
    "credit_override": {"since": ["created_at"], "number": ["customer_name", "id"],
                        "title": ["reason", "requested_by"]},
    "od_cancel_credit_note": {"since": ["created_at"], "number": ["number"],
                              "title": ["customer_name", "order_number"]},
    "makloon_loss": {"since": ["updated_at", "created_at"], "number": ["mko_number", "po_number"],
                     "title": ["material_name", "final_output_name"]},
    "po_variance": {"since": ["created_at"], "number": ["po_number"],
                    "title": ["product_name", "supplier_name"]},
    "sales_return_exception": {"since": ["updated_at", "created_at"], "number": ["number"],
                               "title": ["customer_name", "order_number"]},
    # BTP (tinjauan akhir I4) — permintaan batal/tutup sisa menunggu sejak DIAJUKAN (`cancel_request.requested_at`,
    # ditulis `so_cancel_service.submit`), bukan sejak pesanan dibuat: dulu permintaan baru di pesanan 55 hari tampil
    # "menunggu 55 hari" (judul "—") → kartu Paling Lama Menunggu & pengingat MANDEK palsu.
    "so_cancel": {"since": ["cancel_request.requested_at", "created_at"], "number": ["number"],
                  "title": ["customer_name"]},
    "customer_dormancy": {"since": ["created_at"], "number": ["customer_code"], "title": ["customer_name"]},   # PLB-T6
    "customer_claim": {"since": ["created_at"], "number": ["requested_by_name"], "title": ["customer_name"]},   # PLB-T8
    "customer_verification": {"since": ["verification.submitted_at", "created_at"], "number": ["code"],
                              "title": ["name"]},   # PLB-T9
    "bs_hapus": {"since": ["diajukan_pada"], "number": ["number"], "title": ["alasan"]},   # BSK
    "wms_escalation": {"since": ["escalation.escalated_at", "created_at"], "number": ["po_number", "order_number"],
                       "title": ["product_name"]},   # P1-E
}


def _pick(doc: Dict[str, Any], fields: List[str], default: str = "") -> str:
    """Field pertama yang terisi (teks); titik = jalur bersarang (`cancel_request.requested_at`)."""
    for f in fields:
        v: Any = doc
        for part in f.split("."):
            v = v.get(part) if isinstance(v, dict) else None
        if v not in (None, "", [], {}):
            return str(v)
    return default


def days_waiting(since: str) -> int:
    """Umur tunggu dalam hari penuh (0 = hari ini). Tanggal kosong/rusak → 0."""
    if not since:
        return 0
    try:
        d = datetime.fromisoformat(str(since).replace("Z", "+00:00"))
    except Exception:  # noqa: BLE001
        return 0
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return max(0, (datetime.now(timezone.utc) - d).days)


#: Berapa dokumen per antrean yang dibaca saat menyusun daftar "paling lama menunggu".
#: Dibaca TERURUT dari yang tertua (lihat `oldest()`), jadi batas ini memotong yang
#: paling MUDA — bukan yang paling lama, yang justru sedang dicari.
_OLDEST_SCAN = 200


async def oldest(entity_id: Optional[Any] = None, limit: int = 8,
                 actor: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """Dokumen yang PALING LAMA menunggu keputusan, lintas semua antrean.

    KENAPA PENTING: angka "17 menunggu" memberi tahu ADA pekerjaan, tetapi tidak
    memberi tahu MANA yang paling menyakitkan. Yang membuat orang bertindak adalah
    "PO-00010 · Palembang Silk House · menunggu 12 hari". Dipakai kartu "Paling Lama
    Menunggu" di beranda dan pengingat harian (`services/approval_reminder.py`).
    `actor` bercakupan terbatas → hanya dokumennya (G1-E, `owner_scope`).
    """
    rows: List[Dict[str, Any]] = []
    for key, label, view, coll, query in QUEUES:
        meta = AGING_META.get(key) or {"since": ["created_at"], "number": ["number"],
                                       "title": ["title"]}
        try:
            # DI-URUT DI BASIS DATA, bukan hanya di Python. Sebelumnya barisnya
            # `.to_list(200)` tanpa `sort`: 200 dokumen diambil dalam URUTAN ALAMI
            # koleksi, jadi begitu SATU antrean berisi lebih dari 200 dokumen menunggu,
            # dokumen yang PALING LAMA bisa tidak ikut terbaca sama sekali — kartu
            # "Paling Lama Menunggu" dan pengingat harian lalu menyebut dokumen yang
            # SALAH tanpa satu pun galat. Ini kelas kerusakan "angka yang tenang-tenang
            # salah", persis yang paling mahal di sini. Bukti-merahnya permanen di
            # `test_core_f67_workflow_poc.py` (W2b, 201 dokumen muda + 1 tertua).
            # `limit()` bukan hiasan: dengan limit, MongoDB memakai sort ber-batas-K
            # (memori terbatas) alih-alih memuat seluruh hasil ke memori. Dokumen yang
            # field umurnya kosong bernilai null → terbaca paling awal, dan umurnya
            # tetap dihitung dari field cadangan di Python (`_pick`).
            docs = await (db[coll].find(await _kueri(key, query, entity_id, actor), {"_id": 0})
                          .sort([(meta["since"][0], 1)])
                          .limit(_OLDEST_SCAN).to_list(_OLDEST_SCAN))
        except Exception:  # noqa: BLE001
            continue
        hold_extra = await inspection_hold_extras(docs) if key == "inspection_hold" else {}
        tautan = await _row_links(key, docs)   # G6-B R3 (b) — tautan per baris yang sama dengan papan
        for d in docs:
            since = _pick(d, meta["since"])
            row = {
                "key": key, "queue_label": label, "view": view, **_preset(key),
                "id": d.get("id", ""),
                "number": _pick(d, meta["number"], d.get("id", "")),
                "title": _pick(d, meta["title"], "—"),
                "entity_id": d.get("entity_id", ""),
                "since": since, "days_waiting": days_waiting(since),
            }
            _apply_hold_extras(row, hold_extra.get(d.get("id", "")), with_note=False)
            if d.get("id") in tautan:
                row["link"] = tautan[d["id"]]
            rows.append(row)
    rows.sort(key=lambda r: (-r["days_waiting"], r["since"] or ""))
    return rows[:limit]


#: Kolom TAMBAHAN yang hanya berarti untuk papan khusus satu antrean (nilai rupiah,
#: keterangan barang, peran yang wewenangnya diminta). Dipisah dari `AGING_META` supaya
#: kartu "Paling Lama Menunggu" — yang harus seragam lintas 33 antrean — tidak berubah.
#: Titik berarti bersarang (`custom_item.description`).
DETAIL_META: Dict[str, Dict[str, List[str]]] = {
    "makloon_order": {"amount": ["approval_request.amount"], "note": ["approval_request.note"], "role": ["approval_request.required_role"]},   # G1-H
    # G2-D — nilai PO (termasuk PPN, sama dengan layar Persetujuan Pembelian) ikut tampil di papan dan di HP.
    "purchase_order": {
        "amount": ["grand_total", "total_amount"],
        "role": ["required_approval_role"],
    },
    "special_order": {
        "amount": ["total_amount"],
        "note": ["custom_item.description", "notes"],
        "role": ["required_approval_role", "approval_role"],
    },
    # 2026-06 — dua antrean lain yang salah-tundanya MAHAL, karena itu keduanya
    # mendapat papan ber-umur-tunggu yang sama dengan PO custom:
    # · kontrabon bersengketa: uang pemasok tertahan & hubungan dagang memburuk
    #   selama sengketanya menggantung;
    # · retur antar-PT: barang fisik sudah/akan bergerak antar badan usaha, tetapi
    #   dua buku belum berjurnal sampai dokumennya diputuskan.
    # `role` sengaja TIDAK diisi untuk keduanya: dokumennya tidak menyimpan peran
    # penyetuju yang diminta, dan menebaknya persis kelas cacat B1.
    "contra_bon_dispute": {
        "amount": ["totals.net_payable", "totals.bills_total"],
        "note": ["dispute_reason_code", "notes"],
    },
    "interco_return": {
        "amount": ["grand_total", "subtotal"],
        "note": ["reason", "notes"],
    },
    # ── Papan meja SALES & GUDANG (2026-06) ─────────────────────────────────
    # Field DIVERIFIKASI dari dokumen nyata di basis data (bukan ditebak — INV-AGING-01):
    # `sales_orders.grand_total`/`required_approval_role`, `price_approvals.requested_price`,
    # `warehouse_transfers.transfer_price`, `cycle_count_sessions.warehouse_name`,
    # `inspections.bagian`. Tanpa baris ini papan baru menampilkan "—" dan Rp 0 —
    # angka yang tidak bisa dipakai orang mengambil keputusan.
    "sales_order": {
        "amount": ["grand_total", "total_amount"],
        "note": ["sales_name", "notes"],
        "role": ["required_approval_role"],
    },
    "price": {
        "amount": ["requested_price", "normal_price"],
        "note": ["reason", "customer_name"],
    },
    "transfer": {
        # `note` sengaja TIDAK diisi: judul barisnya sudah memakai `notes` (AGING_META),
        # dan menampilkan teks yang sama dua kali membuat papan terasa berisik.
        "amount": ["transfer_price"],
    },
    "cycle_count": {
        "note": ["warehouse_name", "notes"],
    },
    "inspection_hold": {
        # UAT 24 Okt (audit UI tahap 2) — `bagian` ("Bagian Inspect") bukan keterangan barang. Note & judul baris
        # papan ini dirakit dari baris yang DITAHAN (produk · roll · gudang) oleh `inspection_hold_extras`.
        "note": ["assigned_name"],
    },
    # 2026-06 (lanjutan ke-4) — TAGIHAN SUPPLIER: papan ini menahan UANG, jadi nominalnya
    # harus terlihat tanpa membuka layar. Field diperiksa dari dokumen `vendor_bills`
    # nyata (`grand_total` · `net_amount`, bukan `total_amount` yang tidak pernah ada).
    # G6-B — baris selisih faktur jasa makloon: nominal = selisih yang diputus, keterangan menunjuk Order Makloon.
    "vendor_bill": {
        "amount": ["invoice_variance_request.amount", "grand_total", "net_amount"],
        "note": ["invoice_variance_request.keterangan", "supplier_invoice_no", "bill_type"],
        "role": ["required_approval_role"],
    },
    # G4-C T9 — tagihan biaya: total tagihan (DPP + PPN), no. faktur pemasok.
    "expense_bill": {
        "amount": ["grand_total"],
        "note": ["supplier_invoice_no", "notes"],
    },
    # G5-B — uang muka pemasok: nominal, alasan.
    "supplier_prepayment": {
        "amount": ["amount"],
        "note": ["alasan", "notes"],
    },
    # Kontrabon: nominal yang benar-benar akan dibayar (net setelah retur/potongan).
    "contra_bon_approve": {
        "amount": ["totals.net_payable", "totals.bills_total"],
        "note": ["match_summary.status", "notes"],
    },
    "contra_bon_verify": {
        "amount": ["totals.net_payable", "totals.bills_total"],
        "note": ["match_summary.status", "notes"],
    },
}


#: ── PAPAN BISA DITINDAK (2026-06, lanjutan ke-4) ────────────────────────────────
#: Pintu keputusan yang bisa diselesaikan LANGSUNG dari baris papan. Yang dideklarasikan
#: di sini hanya endpoint yang MEMANG sudah ada di router (lengkap dengan izin & aturan
#: pemisahan tugasnya) — papan tidak boleh punya jalur tulis sendiri, karena itu berarti
#: aturan persetujuan hidup di dua tempat dan cepat atau lambat berbeda.
#:
#: `path` menerima dokumen dan mengembalikan path LENGKAP (server yang menyusunnya, bukan
#: layar — lihat `sales_order` yang butuh id entri `pending_approvals`). Bila `path`
#: mengembalikan kosong, barisnya tidak dapat tombol: lebih baik tidak ada tombol
#: daripada tombol yang menjanjikan sesuatu lalu dijawab 404.
#:
#: SENGAJA TIDAK ADA di sini (dan alasannya):
#:  · `contra_bon_dispute` — keputusan sengketa butuh PILIHAN (terima klaim / tolak /
#:    potong sebagian) + alasan; memeras itu jadi satu tombol "Setujui" akan membuat
#:    orang menekan sesuatu yang artinya tidak jelas.
#:  · `inspection_hold` — pelepasan tahanan bersifat PER BARIS inspeksi (`line_id`) dan
#:    alasannya WAJIB; barisnya papan mewakili dokumen, bukan baris barangnya.
#:  · `payment_variance`, `rnd_sample` — keputusannya memilih di antara beberapa
#:    kemungkinan, bukan "setujui".
def _so_decide_path(doc: Dict[str, Any]) -> str:
    """Path keputusan SO — menunjuk ENTRI `pending_approvals` yang masih menunggu."""
    entry = next((p for p in (doc.get("pending_approvals") or [])
                  if p.get("status") == "pending"), None)
    if not entry or not entry.get("id"):
        return ""
    return f"/sales-orders/{doc['id']}/approvals/{entry['id']}/decide"


ACTION_META: Dict[str, Dict[str, Any]] = {
    "special_order": {
        "label": "Setujui", "method": "POST", "permission": ("order", "approve"),
        "path": lambda d: f"/special-orders/{d['id']}/approve", "note_field": "notes"},
    "sales_order": {
        "label": "Setujui", "method": "POST", "permission": ("order", "approve"),
        # Keputusan menempel pada ENTRI `pending_approvals`, bukan pada dokumennya.
        "path": lambda d: _so_decide_path(d),
        "note_field": "notes", "body": {"decision": "approve"}},
    "price": {
        "label": "Setujui", "method": "POST", "permission": ("price_approval", "approve"),
        "path": lambda d: f"/price-approvals/{d['id']}/approve",
        "note_field": "decision_notes"},
    "transfer": {
        "label": "Setujui", "method": "POST", "permission": ("transfer", "approve"),
        "path": lambda d: f"/transfers/{d['id']}/approve", "note_field": ""},
    "cycle_count": {
        "label": "Setujui", "method": "POST", "permission": ("inventory", "approve_count"),
        "path": lambda d: f"/cycle-count/sessions/{d['id']}/approve",
        "note_field": "reason"},
    "contra_bon_verify": {
        "label": "Verifikasi", "method": "POST", "permission": ("contra_bon", "verify"),
        "path": lambda d: f"/contra-bons/{d['id']}/verify", "note_field": ""},
    "contra_bon_approve": {
        "label": "Setujui", "method": "POST", "permission": ("contra_bon", "approve"),
        "path": lambda d: f"/contra-bons/{d['id']}/approve", "note_field": ""},
    "vendor_bill": {
        "label": "Setujui", "method": "POST", "permission": ("vendor_bill", "approve"),
        # G6-B — selisih faktur jasa makloon diputus di Order Makloon (tubuh berversi), bukan di pintu tagihan biasa.
        "path": lambda d: ("" if (d.get("invoice_variance_request") or {}).get("status") == "menunggu"
                           else f"/vendor-bills/{d['id']}/approve"), "note_field": ""},
    # G4-C T9 — pintu tagihan biaya (kontrol dua orang `tagihan_biaya` ditegakkan endpointnya, T6). R1 (M9-1) — tagihan
    # kampanye berpotret Hutang Biaya diputus di pintu tagihan kampanye (izin per jenis `expense_bill.approve`).
    "expense_bill": {
        "label": "Setujui", "method": "POST", "permission": ("expense_bill", "approve"),
        "path": lambda d: (f"/expense-bills/{d['id']}/approve" if d.get("bill_type") == "expense"
                           else f"/vendor-bills/{d['id']}/approve"), "note_field": ""},
    "interco_return": {
        "label": "Setujui", "method": "POST", "permission": ("interco", "approve"),
        "path": lambda d: f"/interco/returns/{d['id']}/approve", "note_field": "note"},
    # G5-B — Uang Muka Pemasok; izin per jenis hutang dokumen diperiksa `_action_block_reason` (pintu menegakkannya).
    "supplier_prepayment": {
        "label": "Setujui", "method": "POST", "permission": ("supplier_prepayment", "approve"),
        "path": lambda d: f"/supplier-prepayments/{d['id']}/approve", "note_field": ""},
}


#: Tahap matriks persetujuan untuk papan yang memang ditegakkan `approval_matrix_service`.
#: Dipakai PRA-CEK T5 (SoD & ambang Direksi) supaya tombol yang untuk dokumen itu PASTI
#: gagal tidak pernah digambar. Papan lain tetap hanya diperiksa izin peran.
_STAGE_BY_KEY: Dict[str, str] = {"special_order": "po_custom"}


async def _action_block_reason(key: str, doc: Dict[str, Any],
                               actor: Optional[Dict[str, Any]]) -> str:
    """Alasan-tak-boleh yang SUDAH pasti sekarang — "" bila tidak ada.

    T5 DIBAYAR (2026-06c): `_row_action` dulu hanya memeriksa matriks izin PERAN,
    sehingga pemisahan tugas (pembuat ≠ penyetuju) dan ambang Direksi baru terasa
    SESUDAH tombol ditekan (403). Server tetap menolak — jadi ini bukan lubang
    keamanan — tetapi tombol yang pasti gagal adalah janji yang tak bisa ditepati.
    Aturannya TIDAK dipindahkan ke sini: dibaca dari `approval_matrix_service` yang
    juga dipakai endpointnya.
    """
    if not actor:
        return ""
    from services import approval_matrix_service as amx

    entity_id = str(doc.get("entity_id") or "")
    stage = _STAGE_BY_KEY.get(key)
    if stage:
        cfg = await amx.settings(entity_id)
        ev = await amx.evaluate(stage, actor, doc, cfg,
                                amount=_as_float(doc.get("total_amount")))   # KP-T4 — Aturan Persetujuan
        if ev.get("blocked"):
            return " ".join(r["message"] for r in ev.get("reasons") or [])
        return ""
    # G4-C R1 (M9-2) — tagihan biaya: kontrol dua orang dari POTRET saat diajukan (`dual_control.periksa`, tanpa efek
    # samping) — pengaju/pengubah draf tidak ditawari tombol yang pasti 403.
    if key == "expense_bill" and doc.get("bill_type") == "expense":
        from services import dual_control as dc
        from services import expense_bill_service as ebs
        res = await dc.periksa(ebs.AKSI_KONTROL, doc, actor, entity_id, nominal=_as_float(doc.get("grand_total")),
                               pengaju=ebs.pengaju(doc), dua_orang=dc.dua_orang_dari(doc.get("kontrol_potret")))
        return res["pesan"] if res.get("ditolak") else ""
    # G5-B — Uang Muka Pemasok: izin per jenis hutang + kontrol dua orang dari POTRET saat diajukan (tanpa efek samping).
    if key == "supplier_prepayment":
        from services import dual_control as dc
        from services import supplier_prepayment_service as sps
        res = await dc.periksa(sps.AKSI_KONTROL, doc, actor, entity_id, nominal=_as_float(doc.get("amount")),
                               pengaju=sps.pengaju(doc), dua_orang=dc.dua_orang_dari(doc.get("kontrol_potret")))
        return res["pesan"] if res.get("ditolak") else ""
    # Papan tanpa tahap matriks: pemisahan tugas tetap berlaku sebagai kebijakan umum
    # HANYA bila endpointnya memang menegakkannya (dipakai `sod_blocked`).
    return ""


async def _row_action(key: str, doc: Dict[str, Any],
                      allowed: Optional[Dict[str, List[str]]],
                      actor: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """Aksi inline untuk SATU baris papan — atau `None` bila tak boleh/tak ada.

    `allowed` = matriks izin peran pemanggil (`{modul: [aksi]}`). Bila `None`, tombol
    TIDAK diberikan: layar tidak boleh menebak wewenang orang.
    """
    meta = ACTION_META.get(key)
    if not meta or allowed is None:
        return None
    module, action = meta["permission"]
    if key == "supplier_prepayment":   # G5-B — izin per jenis hutang dokumen (non-produk: `expense_bill.approve`)
        from services import supplier_prepayment_service as _sps
        module, action = _sps.izin(_sps.ledger(doc), "approve")
    perms = allowed.get(module) or []
    if action not in perms and "*" not in perms:
        return None
    try:
        path = meta["path"](doc)
    except Exception:  # noqa: BLE001 — dokumen aneh tak boleh menjatuhkan papan
        path = ""
    if not path:
        return None
    blocked = await _action_block_reason(key, doc, actor)
    if blocked:
        return {"label": meta["label"], "method": meta["method"], "path": "",
                "note_field": "", "body": {}, "blocked_reason": blocked}
    return {"label": meta["label"], "method": meta["method"], "path": path,
            "note_field": meta.get("note_field", ""),
            "body": dict(meta.get("body") or {})}


def _pick_path(doc: Dict[str, Any], fields: List[str], default: Any = "") -> Any:
    """Seperti `_pick`, tetapi mengerti jalur bersarang `a.b.c` dan menjaga tipe angka."""
    for f in fields:
        cur: Any = doc
        for part in f.split("."):
            cur = cur.get(part) if isinstance(cur, dict) else None
            if cur is None:
                break
        if cur not in (None, "", [], {}):
            return cur
    return default


async def inspection_hold_extras(docs: List[Dict[str, Any]]) -> Dict[str, Dict[str, str]]:
    """UAT 24 Okt (audit UI tahap 2) — papan "Barang ditahan QC" dulu berbaris "KSC/INS-00072 · —" + "Bagian Inspect":
    SPK QC 4-point/random check tak punya pemasok/pelanggan/dokumen asal, jadi judulnya kosong dan barang yang
    ditahan tidak tersebut. Rakit {id_spk: {"title", "note"}} dari baris yang DITAHAN: judul = produk (bila judul
    asal kosong), note = roll · gudang. Satu kueri roll + satu kueri gudang untuk semua SPK."""
    held: Dict[str, List[Dict[str, Any]]] = {}
    roll_ids: List[str] = []
    for d in docs:
        # R5 — baris yang sudah DITOLAK MD Quality tetap `hold` (roll ditahan) tetapi bukan lagi yang menunggu.
        lines = [ln for ln in (d.get("lines") or []) if ln.get("hold")
                 and (ln.get("md_quality_decision") or {}).get("action") != "reject"]
        held[d.get("id", "")] = lines
        roll_ids += [ln["roll_id"] for ln in lines if ln.get("roll_id")]
    roll_wh: Dict[str, str] = {}
    wh_name: Dict[str, str] = {}
    if roll_ids:
        try:
            rolls = await db.inventory_rolls.find(
                {"id": {"$in": sorted(set(roll_ids))}}, {"_id": 0, "id": 1, "warehouse_id": 1}).to_list(len(set(roll_ids)))
            roll_wh = {r["id"]: r.get("warehouse_id") or "" for r in rolls}
            wids = sorted({w for w in roll_wh.values() if w})
            if wids:
                whs = await db.warehouses.find({"id": {"$in": wids}}, {"_id": 0, "id": 1, "name": 1}).to_list(len(wids))
                wh_name = {w["id"]: w.get("name") or "" for w in whs}
        except Exception:  # noqa: BLE001 — keterangan tambahan tidak boleh menjatuhkan papan
            pass
    out: Dict[str, Dict[str, str]] = {}
    for doc_id, lines in held.items():
        if not lines:
            continue
        products = []
        for ln in lines:
            p = ln.get("article") or ln.get("product_name") or ln.get("sku") or ""
            if p and p not in products:
                products.append(p)
        rolls_txt = [ln.get("roll_no") for ln in lines if ln.get("roll_no")]
        roll_part = ""
        if rolls_txt:
            roll_part = ", ".join(rolls_txt[:2]) + (f" +{len(rolls_txt) - 2} roll" if len(rolls_txt) > 2 else "")
        whs_txt = []
        for ln in lines:
            n = wh_name.get(roll_wh.get(ln.get("roll_id") or "", ""), "")
            if n and n not in whs_txt:
                whs_txt.append(n)
        product_txt = products[0] + (f" +{len(products) - 1} produk" if len(products) > 1 else "") if products else ""
        out[doc_id] = {"product": product_txt,
                       "note": " · ".join(x for x in (roll_part, ", ".join(whs_txt)) if x)}
    return out


_ISI_TUGAS = ("id", "status", "flow_type", "sku", "product_name", "unit", "warehouse_name", "po_number", "order_number",
              "supplier_name", "customer_name", "expected_qty", "received_qty", "quantity", "picked_qty", "shipped_qty")


def _isi_kendala(task: Dict[str, Any]) -> Dict[str, Any]:
    """P1-E (G-9) — baris barang tidak sesuai: selisihnya di keterangan, dan jumlah yang dibutuhkan jendela keputusan
    (`tugas`), jadi layarnya tidak membaca daftar tugas lagi."""
    from services.makloon_wip_service import angka
    masuk = task.get("flow_type") == "inbound"
    beda = round(_as_float(task.get("expected_qty" if masuk else "quantity"))
                 - _as_float(task.get("received_qty" if masuk else "picked_qty")), 2)
    kendala = task.get("escalation") or {}
    selisih = f"{'Kurang' if beda > 0 else 'Lebih'} {angka(abs(beda))} {task.get('unit') or ''}".strip() if beda else ""
    return {"note": " · ".join(x for x in (selisih, kendala.get("reason") or "", task.get("warehouse_name") or "") if x),
            "tugas": {**{k: task.get(k) for k in _ISI_TUGAS}, "task_type": "inbound" if masuk else "outbound",
                      "escalation": {k: kendala.get(k) for k in ("status", "reason", "escalated_by", "escalated_at", "resolving_at")}}}


def _apply_hold_extras(row: Dict[str, Any], extra: Optional[Dict[str, str]], with_note: bool) -> None:
    """Judul kosong ("—") → nama produk yang ditahan; note → produk/roll/gudang (tanpa " · —")."""
    if not extra:
        return
    if row.get("title") in (None, "", "—") and extra.get("product"):
        row["title"] = extra["product"]
        note = extra.get("note", "")
    else:
        note = " · ".join(x for x in (extra.get("product", ""), extra.get("note", "")) if x)
    if with_note and note:
        row["note"] = note


def _as_float(value: Any) -> float:
    """Angka rupiah yang BERTAHAN-GALAT.

    B4 DIBAYAR (2026-08-25): versi lama memanggil `float(...)` mentah. Satu dokumen
    dengan `total_amount` berupa teks (mis. `"43.500.000"` hasil impor/entri lama)
    melempar `ValueError` yang tidak ditangkap → `GET /api/home/admin` **HTTP 500**,
    sehingga SELURUH Control Tower pemilik kosong — bukan hanya papannya. Satu
    dokumen aneh tidak boleh menjatuhkan beranda; nilainya cukup dilaporkan 0 dan
    `verify_data_integrity` (INV-DB-SORD) yang menuntut tipenya dibetulkan.
    """
    if isinstance(value, bool) or value in (None, "", [], {}):
        return 0.0
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


#: Keputusan pemilik K-11 (26 Okt) — papan yang ISINYA dibatasi ke milik aktor bagi peran ber-pagar kepemilikan
#: (`sales_ownership.OWNER_LOCKED_ROLES` = sales). Dulu beranda HP sales memuat "PO Custom — menunggu keputusan (9)"
#: berisi pesanan pelanggan rekan, semuanya "perlu Manajer" tanpa aksi. Kini sales hanya melihat PO Custom untuk
#: pelanggannya sendiri (PIC/anggota tim sales pelanggan) atau dokumen buatannya. Peran lain tidak berubah.
#: G1-E (E8.10) — papan lain mengikuti aturan pemilik koleksinya (`services/pemilik_dokumen.py`), sama dengan daftarnya:
#: pesanan, harga khusus, retur, koreksi, izin kredit, … Yang ditulis di sini hanya papan beraturan sendiri.
OWNER_SCOPED_BOARDS: Tuple[str, ...] = ("special_order",)


async def owner_scope(key: str, actor: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Klausa Mongo "milik aktor" untuk papan `key` — `{}` bila papan/peran tidak dibatasi."""
    from services import pemilik_dokumen, sales_ownership
    if not actor or not sales_ownership.is_owner_locked(actor):
        return {}
    if key not in OWNER_SCOPED_BOARDS:
        coll = next((q[3] for q in QUEUES if q[0] == key), "")
        return (await pemilik_dokumen.klausa(coll, actor) or {}) if coll in pemilik_dokumen.ATURAN else {}
    uid = str(actor.get("id") or "")
    email = str(actor.get("email") or "")
    if not uid and not email:
        return {"id": "__tanpa_pemilik__"}   # tanpa identitas → jangan buka semuanya diam-diam
    ors: List[Dict[str, Any]] = []
    if uid:
        # Pelanggan "ber-sales dia": PIC atau anggota tim sales (walk-in bersama PT TIDAK termasuk — bukan miliknya).
        cust_ids = await db.customers.distinct(
            "id", {"$or": [{"assigned_sales_id": uid}, {"sales_team.sales_id": uid}]})
        if cust_ids:
            ors.append({"customer_id": {"$in": cust_ids}})
        ors += [{"created_by": uid}, {"sales_id": uid}]
    if email:
        ors.append({"created_by": email})   # `special_orders.created_by` menyimpan email pembuat
    return {"$or": ors}


#: FIX-1 (B1 UI-04) — papan antrean GUDANG ikut cakupan lokasi kerja (dulu "semua gudang" tetap, sementara daftar di
#: bawahnya disaring). Field gudang per papan; papan lain tidak berubah (`location_ids=None`).
LOCATION_BOARD_FIELDS: Dict[str, Tuple[str, ...]] = {
    "transfer": ("source_warehouse_id", "dest_warehouse_id"),
    "cycle_count": ("warehouse_id",),
    "wms_escalation": ("warehouse_id",),
}


async def _location_clause(key: str, location_ids: Optional[List[str]]) -> Optional[Dict[str, Any]]:
    if location_ids is None:
        return None
    if key == "inspection_hold":
        from services import location_scope
        return await location_scope.inspection_clause(location_ids)
    fields = LOCATION_BOARD_FIELDS.get(key)
    if not fields:
        return None
    ors = [{f: {"$in": list(location_ids)}} for f in fields]
    return ors[0] if len(ors) == 1 else {"$or": ors}


async def _row_links(key: str, docs: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """Tautan dokumen per baris yang BUKAN dokumen papan itu sendiri ({id dokumen: link}); baris lain memakai tautan papan.
    G6-B (putaran perbaikan 2, b) — selisih faktur jasa makloon yang menunggu diputus di Order Makloon (tubuh berversi),
    jadi barisnya membuka SPK itu (layar `makloon-orders`, fokus `makloon_order`), bukan layar Tagihan Supplier."""
    if key != "vendor_bill":
        return {}
    beda = [d for d in docs if (d.get("invoice_variance_request") or {}).get("status") == "menunggu"]
    perbaikan = {d["id"]: {"view": "repair-orders", "nav_id": "repair-orders", "focus_type": "repair_order", "focus_id": d["repair_order_id"],
                           "number": d.get("repair_number", "")} for d in beda if d.get("repair_order_id")}   # P1-A — diputus di Perbaikan itu
    tunggu = {d["id"]: d["makloon_order_id"] for d in beda if d.get("makloon_order_id")}
    if not tunggu:
        return perbaikan
    nomor = {o["id"]: o.get("mko_number") or "" async for o in db.makloon_orders.find(
        {"id": {"$in": sorted(set(tunggu.values()))}}, {"_id": 0, "id": 1, "mko_number": 1})}
    return {**perbaikan, **{bid: {"view": "makloon-orders", "nav_id": "purchase-orders", "focus_type": "makloon_order",
                                  "focus_id": mko, "number": nomor.get(mko, "")} for bid, mko in tunggu.items()}}


async def _kueri(key: str, query: Dict[str, Any], entity_id: Any, actor: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Definisi antrean + PT + pemilik. Pemilik digabung lewat `$and`: sebagian antrean sudah memakai `$or` sendiri."""
    from services.sales_ownership import merge
    return merge({**_scope(entity_id), **query}, await owner_scope(key, actor))


async def _selisih_tagihan(rows: List[Dict[str, Any]], docs: Dict[str, Dict[str, Any]], actor: Optional[Dict[str, Any]]) -> None:
    """PP-12 (PG-1109, A18) — selisih tagihan dengan PO dan penerimaannya, menurut keadaan sekarang, tampil di semua pintu sebelum disetujui.
    Isinya harga beli: pembaca antrean yang tidak boleh melihat tagihan jenis itu mendapat kalimatnya tanpa nominal."""
    from services import vendor_kind as vk
    from services.isi_tagihan import teks_selisih
    from services.nominal import samarkan_teks
    from services.tagihan_po_service import terkini
    terlihat = await vk.jenis_terlihat(actor) if actor else None
    for row in rows:
        d = await terkini(docs[row["id"]])
        teks = teks_selisih(d)
        row["peringatan"] = teks
        if teks and teks not in row["note"]:
            row["note"] = " · ".join(x for x in (teks, row["note"]) if x)
        if terlihat is not None and vk.ledger_tagihan(d) not in terlihat:
            row.update(peringatan=samarkan_teks(teks), note=samarkan_teks(row["note"]))


async def queue_detail(key: str, entity_id: Optional[Any] = None,
                       limit: int = 12,
                       allowed: Optional[Dict[str, List[str]]] = None,
                       actor: Optional[Dict[str, Any]] = None,
                       location_ids: Optional[List[str]] = None) -> Dict[str, Any]:
    """Isi SATU antrean beserta umur tunggu tiap dokumen — untuk papan khusus.

    KENAPA ADA: kartu "Paling Lama Menunggu" mencampur 33 antrean dan hanya memuat 5
    baris, jadi sebuah PO custom yang menunggu bisa TIDAK PERNAH terlihat di beranda
    hanya karena antrean lain lebih tua. Untuk dokumen yang salah-tundanya paling
    mahal (kain dipesan khusus — tak bisa dijual ke pelanggan lain) pemilik butuh
    papannya sendiri: semua yang menunggu, terurut dari yang paling lama.

    Definisi "menunggu" & umur tunggunya TETAP dibaca dari `QUEUES`/`AGING_META` di
    modul ini — papan baru tidak boleh melahirkan definisi ke-empat (INV-HOME-01).
    """
    row = next((q for q in QUEUES if q[0] == key), None)
    if row is None:
        return {"key": key, "count": 0, "shown": 0, "hidden": 0,
                "truncated": False, "rows": []}
    _, label, view, coll, query = row
    meta = AGING_META.get(key) or {"since": ["created_at"], "number": ["number"],
                                   "title": ["title"]}
    extra = DETAIL_META.get(key, {})
    # K-11 — saringan kepemilikan ikut ke HITUNGAN dan BARIS (angka judul papan = isi papan).
    owner = await owner_scope(key, actor)
    from services.sales_ownership import merge
    isi = merge({**_scope(entity_id), **query}, owner)   # `$and`: `$or` antrean sendiri tidak tertimpa
    loc = await _location_clause(key, location_ids)   # FIX-1 (UI-04) — angka judul & baris ikut lokasi yang sama
    if loc:
        isi = merge(isi, loc)
    count = await db[coll].count_documents(isi)
    # B3 DIBAYAR (2026-08-25) — dulu barisnya `.sort([(meta["since"][0], 1)]).limit(limit)`.
    # Field pengurutnya bisa TIDAK ADA di dokumen mana pun (lihat B1): seluruh dokumen
    # bernilai `null`, jadi urutannya = urutan alami koleksi dan `limit(10)` memotong
    # sembarang — termasuk dokumen yang PALING TUA, yang justru sedang dicari. Bukti-merah
    # permanennya di `backend/test_core_papan_po_custom_poc.py` (dokumen 60 hari
    # disisipkan TERAKHIR wajib tetap muncul). Polanya sama dengan `oldest()`: urut di
    # basis data dengan `created_at` (field yang PASTI ada), ambil `_OLDEST_SCAN`, lalu
    # potong SETELAH diurutkan di Python berdasarkan umur tunggu yang sesungguhnya.
    docs = await (db[coll].find(isi, {"_id": 0})
                  .sort([("created_at", 1)])
                  .limit(_OLDEST_SCAN).to_list(_OLDEST_SCAN))
    rows = []
    hold_extra = await inspection_hold_extras(docs) if key == "inspection_hold" else {}
    tautan = await _row_links(key, docs)
    # Alasan sengketa disimpan sebagai kode; di layar yang tampil labelnya (sumber: daftar alasan yang sama dengan kontrabon).
    kode = {d.get("dispute_reason_code") for d in docs if d.get("dispute_reason_code")} if key == "contra_bon_dispute" else set()
    alasan = {r["code"]: r.get("label") or "" async for r in db.amendment_reasons.find(
        {"code": {"$in": sorted(kode)}}, {"_id": 0, "code": 1, "label": 1})} if kode else {}
    terlihat = None
    if coll == "contra_bons" and actor:
        from nominal_registry import MASK
        from services.contra_bon_service import boleh_nominal
        from services.nominal import samarkan_teks
        from services.vendor_kind import jenis_terlihat
        terlihat = await jenis_terlihat(actor)
    for d in docs:
        since = _pick(d, meta["since"])
        row = {
            "id": d.get("id", ""), "number": _pick(d, meta["number"], d.get("id", "")),
            "title": _pick(d, meta["title"], "—"),
            "amount": _as_float(_pick_path(d, extra.get("amount", []), 0)),
            "note": str(_pick_path(d, extra.get("note", []), "") or ""),
            "role": str(_pick_path(d, extra.get("role", []), "") or ""),
            "action": await _row_action(key, d, allowed, actor),
            "entity_id": d.get("entity_id", ""),
            "since": since, "days_waiting": days_waiting(since),
        }
        if d.get("dispute_reason_code") in kode:
            row["note"] = " · ".join(x for x in (alasan.get(d["dispute_reason_code"], ""), d.get("dispute_note") or "") if x)
        if coll == "contra_bons" and actor and not await boleh_nominal(actor, d, terlihat=terlihat):
            # G1-E (IA-03) — aturan nominal yang SAMA dengan layar Kontrabon (PK-17 §5); penanda "••••" seperti kartu.
            row.update(amount=MASK, note=samarkan_teks(row["note"]), amount_hidden=True)
        _apply_hold_extras(row, hold_extra.get(d.get("id", "")), with_note=True)
        if key == "wms_escalation":
            row.update(_isi_kendala(d))
        if key == "payment_variance":   # P1-E (M-1) — yang diputus adalah selisihnya, jadi jumlah itu yang tampil
            sel = d.get("variance") or {}
            row.update(amount=abs(_as_float(sel.get("delta"))) or None,
                       note={"under": "Kurang bayar", "over": "Lebih bayar"}.get(sel.get("direction") or "", row.get("note") or ""))
        if d.get("id") in tautan:
            row["link"] = tautan[d["id"]]
        rows.append(row)
    rows.sort(key=lambda r: (-r["days_waiting"], r["since"] or ""))
    rows = rows[:max(1, limit)]
    if coll == "vendor_bills":
        await _selisih_tagihan(rows, {d.get("id"): d for d in docs}, actor)
    # B2 DIBAYAR (2026-08-25) — angka di judul papan bisa lebih besar dari jumlah baris
    # yang dikirim. Tanpa `shown`/`truncated` layar berbunyi "(12)" sementara hanya 10
    # baris tampil dan TAK ADA satu pun tanda bahwa 2 disembunyikan: angka yang tidak
    # cocok dengan daftar di layar yang sama adalah kelas cacat yang justru diperangi
    # INV-HOME-01. Invarian H `verify_home_kpi` sekarang MENUNTUT penanda ini.
    shown = len(rows)
    return {"key": key, "label": label, "view": view, "count": int(count),
            "shown": shown, "hidden": max(0, int(count) - shown),
            "truncated": int(count) > shown, "rows": rows,
            # K-11 — layar memberi label cakupan ("pelanggan Anda") hanya bila server memang menyaring.
            "owner_scoped": bool(owner), "location_scoped": bool(loc)}


async def boards(keys: List[str], entity_id: Optional[Any] = None,
                 limit: int = 10,
                 allowed: Optional[Dict[str, List[str]]] = None,
                 actor: Optional[Dict[str, Any]] = None,
                 location_ids: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    """Beberapa papan antrean sekaligus, dalam urutan yang diminta.

    Dipakai beranda pemilik & manajer. Satu pintu supaya papan baru cukup
    ditambahkan di daftar kunci beranda — bukan dengan menulis ulang logika
    "menunggu" untuk kali ke-empat (INV-HOME-01).
    """
    out: List[Dict[str, Any]] = []
    for key in keys:
        out.append(await queue_detail(key, entity_id, limit=limit, allowed=allowed,
                                      actor=actor, location_ids=location_ids))
    return out


async def backlog(entity_id: Optional[str] = None,
                  with_oldest: bool = False, oldest_limit: int = 5,
                  actor: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """`{total, items (hanya yang > 0), all_items[, oldest]}` — antrean keputusan NYATA.

    `with_oldest=True` menambahkan daftar dokumen yang paling lama menunggu (dipakai
    beranda & Pusat Persetujuan). Dimatikan secara bawaan supaya pemanggil yang hanya
    butuh ANGKA tidak membayar biaya membaca dokumen. `actor` bercakupan terbatas →
    angka & isi hanya dokumennya (G1-E, `owner_scope`).
    """
    rows: List[Dict[str, Any]] = []
    for key, label, view, coll, query in QUEUES:
        try:
            count = await db[coll].count_documents(await _kueri(key, query, entity_id, actor))
        except Exception:  # noqa: BLE001 — koleksi belum ada di instalasi baru
            count = 0
        rows.append({"key": key, "label": label, "view": view, "count": int(count), **_preset(key)})
    out = {"total": sum(r["count"] for r in rows),
           "items": [r for r in rows if r["count"] > 0], "all_items": rows}
    if with_oldest:
        out["oldest"] = await oldest(entity_id, limit=oldest_limit, actor=actor)
    return out
