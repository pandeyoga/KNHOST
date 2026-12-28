"""KF-T6 — Katalog **kontrol "harus dua orang"** yang bisa diatur per PT (`docs/blueprint/unit/KF-T6.md`).

Keputusan pemilik 13 Nov 2026 (`docs/blueprint/01_KEPUTUSAN.md` butir 2): setiap aturan "pengaju tidak boleh
memutuskan sendiri" menjadi pengaturan per PT. Aksi yang HARI INI sudah melarang setuju-sendiri mulai dengan "2"
(tidak ada kontrol yang melonggar diam-diam saat dipasang); buka periode dan aksi yang dulu tanpa pemeriksaan mulai
dengan "1".

Satu putaran mendaftarkan, untuk tiap aksi di `KONTROL_AKSI`:
  kontrol.<aksi>.min_orang       enum "1" · "2"                  (35 aksi)
  kontrol.<aksi>.batas_nominal   money, 0 = tidak dipakai        (aksi ber-nominal saja)
plus dua kunci pengecualian Admin. Pembacanya satu: `services/dual_control.py`. Layarnya: Pengaturan › Persetujuan ›
Kontrol dua orang (`frontend/src/features/settings/kontrol/DualControlView.jsx`).

Unit lain menambah aksinya di sini (`bayar_hutang`, `cairkan_uang_muka`, `lembar_insentif`, `ubah_profil_kredit`,
`asisten_uang_keluar`) — cukup satu baris `KONTROL_AKSI` + titik pasang `tolak_bila_pelaku_sama("<aksi>", …)`.
"""
from typing import Any, Dict, List, Tuple

from config_registry import E
# G2-C1 — daftar aksinya data murni di `kontrol_aksi.py` (dibaca juga izin `putus_sendiri`); diekspor ulang di sini.
from kontrol_aksi import BAGIAN, KONTROL_AKSI, _BB, _GD, _PB, _PJ, _SDM, _a  # noqa: F401

G = ("global", "entity")
_DC = "services/dual_control.py"

#: KF-T6 serah-terima (b) — titik pasang tiap aksi (`berkas.py:fungsi`).
_TITIK: Dict[str, Tuple[str, ...]] = {
    "acc_desain": ("services/approval_matrix_service.py:guard",),
    "acc_sample": ("services/approval_matrix_service.py:guard",),
    "po_custom": ("services/approval_matrix_service.py:guard",),
    "permintaan_pembelian": ("services/approval_matrix_service.py:guard", "services/purchase_requisition_service.py:approve_requisition"),
    "harga_khusus": ("routers/price_approvals.py:approve_price_approval", "routers/price_approvals.py:reject_price_approval", "routers/so_approvals.py:_putuskan"),
    "amandemen": ("services/amendment_service.py:_putuskan",),
    "setujui_po": ("routers/purchase_orders.py:approve_purchase_order",),
    "po_tingkat_berikut": ("routers/purchase_orders.py:approve_purchase_order",),
    "tagihan_pemasok": ("routers/vendor_bills.py:approve_vendor_bill",
                        "services/makloon_ap_service.py:putus_selisih"),   # G6-B (O9-2) — selisih faktur jasa makloon
    "biaya_masuk": ("routers/landed_cost.py:approve_landed_cost",),
    "kontrabon": ("services/contra_bon_service.py:approve",),
    "tagihan_kampanye": ("services/marketing_cost_service.py:approve_campaign_bill",),
    "retur_antar_pt": ("services/interco_return_service.py:approve",),
    "buka_periode": ("services/period_unlock_service.py:approve_request",),
    "susut_makloon": ("services/makloon_loss_service.py:decide_loss",),
    "pengecualian_retur": ("services/return_exception_service.py:decide",),
    "klaim_desain": ("services/design_ownership_service.py:decide_claim",),
    "registrasi_stok_awal": ("services/initial_registration_service.py:assert_finance_ready",),
    "transfer_gudang": ("routers/transfers.py:approve_transfer",),
    "stok_opname": ("services/opname_per_pt.py:periksa_wewenang",),   # G3-A — satu pintu untuk opname per barang & per roll
    "retur_penjualan": ("routers/sales_returns.py:approve_return",),
    "retur_pembelian": ("routers/purchase_returns.py:approve_purchase_return",),
    "cuti": ("services/hr_leave_service.py:approve_leave",),
    "lembur": ("services/hr_leave_service.py:approve_overtime",),
    "proses_gaji": ("services/hr_payroll_service.py:approve_run",),
    "uang_muka": ("services/cash_advance_service.py:approve_cash_advance",),
    "lpj_uang_muka": ("services/cash_advance_service.py:approve_settlement",),
    "pengurang_piutang": ("services/penalty_service.py:waive", "services/payment_variance_service.py:decide_receipt", "services/payment_variance_service.py:decide_bill", "routers/payment_variance.py:decide", "services/ar_reduction_guard.py:periksa"),   # PK-38 — + satu pintu pengurang piutang
    "lewat_batas_kredit": ("services/credit_override_service.py:periksa_wewenang",),   # CR-T3, G2-C — Meja Kredit dan pesanan
    "klaim_makloon": ("routers/makloon_orders.py:approve_claim",),
    "permintaan_internal": ("services/internal_request_service.py:convert",),
    "permintaan_desain": ("services/design_request_service.py:approve",),
    "nilai_pesanan": ("routers/sales_orders_extra.py:_setujui_pesanan",),
    "buka_kembali_tutup_buku": ("routers/closing.py:_reopen_dua_orang",),
    "jurnal_manual": ("routers/gl.py:create_journal", "services/journal_proposal_service.py:setujui"),
    # PP-14 — satu aturan di semua pintu bayar hutang (dulu hanya kontrabon), lewat `services/uang_keluar.py:periksa`
    "bayar_hutang": ("services/ap_payment_service.py:_orang_kedua", "routers/landed_cost.py:pay_landed_cost",
                     "services/supplier_prepayment_service.py:bayar"),
    "uang_keluar_langsung": ("services/marketing_cost_service.py:record_cost", "services/fixed_asset_service.py:create_asset",
                             "routers/gl.py:create_journal"),
    "setor_pajak": ("services/tax_remittance_service.py:posting", "services/hr_remittance_service.py:create_remittance"),
    "uang_antar_pt": ("services/interco_service.py:create_settlement", "services/interco_service.py:create_refund",
                      "services/interco_loan_service.py:disburse", "services/interco_loan_service.py:repay",
                      "services/interco_charge_service.py:settle", "services/fixed_asset_transfer_service.py:settle_transfer"),
    "ubah_rekening": ("services/bank_account_change_service.py:_dua_orang",
                      "services/bank_account_change_service.py:putuskan"),   # PM-T1
    "ubah_profil_kredit": ("services/credit_profile_service.py:decide",),   # CR-T1
    "cairkan_uang_muka": ("services/cash_advance_service.py:disburse_cash_advance",),   # PK-24
    "asisten_uang_keluar": ("services/ai_cards.py:decide", "services/ai_cards.py:second"),   # AG-T5
    "lembar_insentif": ("services/incentive_sheet_service.py:approve_sheet",),   # KM-T3
    "pindah_saldo_kas": ("services/cash_account_cutover_service.py:setujui",),   # Kas & Bank 1 (Tugas 3)
    # Kas & Bank 4 (Tugas 3) — Setujui pindah saldo uang muka pemasok menolak penyiapnya (juga Admin, bawaan admin-tetap).
    "pindah_uang_muka_pemasok": ("services/supplier_advance_cutover_service.py:setujui",),
    "pindah_dana": ("services/fund_transfer_service.py:buat",
                    "services/fund_transfer_service.py:setujui"),   # Kas & Bank 1 (Tugas 4)
    # Kas & Bank 2 (C6) — rute kas manual memutuskan "jadi pengajuan" (`butuh_orang_kedua`); Setujui menolak pengaju.
    "kas_keluar_manual": ("routers/cash.py:create_cash_transaction",
                          "services/cash_out_request_service.py:setujui"),
    # Kas & Bank 3 (C3, Tugas 3) — Setujui dan Tolak selisih opname kas menolak penghitungnya (juga Admin, bawaan
    # admin-tetap); tinjauan akhir Important 2 — Batal opname juga.
    "selisih_kas": ("services/cash_count_service.py:setujui", "services/cash_count_service.py:tolak",
                    "services/cash_count_service.py:batal"),
    # G3-E1 (RB-1) — catat dari mutasi memutuskan "jadi pengajuan" (`butuh_orang_kedua`); Setujui menolak pengaju.
    "catat_mutasi": ("services/bank_line_booking_service.py:catat", "services/bank_line_booking_service.py:setujui"),
    # G4-B T2 (D3) — Terima laporan bayar menolak pelapornya; potret keputusan diambil saat laporan dibuat.
    "lapor_bayar": ("services/payment_report_service.py:terima", "services/payment_report_service.py:create_report"),
    # G4-C (VB-2) — Ajukan menilai & memotret "butuh orang kedua"; Setujui menolak pembuat/pengubah/pengaju.
    "tagihan_biaya": ("services/expense_bill_service.py:ajukan", "services/expense_bill_service.py:setujui",
                      "services/supplier_prepayment_service.py:hanguskan"),   # G5-B — jaminan hangus (VB-4)
    # G5-C (KK-1) — Catat menilai "jadi pengajuan" (batas lokasi rekening); Setujui menolak pengaju.
    "pengeluaran_kas_kecil": ("services/petty_expense_service.py:catat", "services/petty_expense_service.py:setujui"),
    # G5-C (KK-1) — Ajukan memotret keputusan; Setujui menolak pengaju / penerima reimbursement.
    "reimbursement": ("services/reimbursement_service.py:ajukan", "services/reimbursement_service.py:setujui"),
    # G5-B (E7) — Ajukan menilai & memotret "butuh orang kedua"; Setujui menolak pembuat/pengubah/pengaju.
    "uang_muka_pemasok_langsung": ("services/ap_payment_service.py:_orang_kedua",   # PP-14 — kelebihan bayar yang menjadi uang muka
                                   "services/supplier_prepayment_service.py:ajukan",
                                   "services/supplier_prepayment_service.py:setujui"),
    # PLB-T9 — keputusan verifikasi toko menolak pengambil fotonya.
    "customer_verify": ("services/customer_verification.py:putuskan",),
}
_TITIK["hapus_bs"] = ("services/bs_penghapusan.py:putuskan",)   # BSK — putusan penghapusan BS menolak pengajunya
# ADAPTASI P1b — posting Barang Keluar Manual (BKL) menolak pembuat/pengubah draf bila aksi "2" (B-3). Titiknya `_kerja`
# (langkah kerja mesin posting bersama `doc_posting_claim.jalankan` yang memanggil `dual_control`), bukan pembungkus `post`.
_TITIK["barang_keluar_manual"] = ("services/manual_issue_service.py:_kerja",)
for _x in KONTROL_AKSI:
    _x["titik"] = _TITIK.get(_x["aksi"], ())

#: G2-C1 (O0-1, keputusan pemilik 29 Nov) — izin yang BERWENANG MEMUTUS tiap aksi (salah satu cukup) = izin pintu
#: endpoint/Aturan Persetujuan titik pasangnya (`_TITIK`). Dipakai `dual_control.pemegang_lain`: aturan empat mata
#: bergantung pada jumlah pemegang izin ini di PT dokumen (≥ 2 → orang kedua; hanya pelaku → boleh sendiri, tercatat).
_IZIN: Dict[str, Tuple[str, ...]] = {
    "acc_desain": ("rnd.assess",),                       # Aturan Persetujuan `rnd_spec`
    "acc_sample": ("rnd.decide",),                       # `rnd_sample`
    "po_custom": ("order.approve",),                     # `special_order`
    "permintaan_pembelian": ("purchase_requisition.approve",),
    "harga_khusus": ("price_approval.approve", "order.approve"),   # harga khusus + persetujuan SO
    "amandemen": ("finance_amendment.approve",),
    "setujui_po": ("purchase_order.approve",),
    "po_tingkat_berikut": ("purchase_order.approve",),
    "tagihan_pemasok": ("vendor_bill.approve",),
    "biaya_masuk": ("landed_cost.approve",),
    "kontrabon": ("contra_bon.approve",),
    "tagihan_kampanye": ("vendor_bill.approve",),        # `vendor_bill.kampanye`
    "retur_antar_pt": ("interco.approve",),
    "buka_periode": ("period.unlock",),
    "susut_makloon": ("makloon_order.approve_loss",),
    "pengecualian_retur": ("sales_return.approve",),     # `sales_return_exception`
    "klaim_desain": ("design_ownership.decide",),
    "registrasi_stok_awal": ("inventory.approve_value",),
    "transfer_gudang": ("transfer.approve",),
    "stok_opname": ("inventory.approve_count",),
    "retur_penjualan": ("sales_return.approve",),
    "retur_pembelian": ("purchase_return.approve",),
    "cuti": ("hr.manage_attendance",),
    "lembur": ("hr.manage_attendance",),
    "proses_gaji": ("payroll.approve",),
    "uang_muka": ("cash_advance.approve",),
    "lpj_uang_muka": ("cash_settlement.approve",),
    "pengurang_piutang": ("payment_variance.decide", "penalty.waive", "finance_case.resolve"),
    "lewat_batas_kredit": ("credit_override.approve",),
    "klaim_makloon": ("makloon_order.claim_approve",),
    "permintaan_internal": ("internal_request.convert",),
    "permintaan_desain": ("design_request.decide",),
    "nilai_pesanan": ("order.approve",),
    "buka_kembali_tutup_buku": ("accounting.reopen",),
    "jurnal_manual": ("accounting.create",),             # `journal_proposal`
    "bayar_hutang": ("contra_bon.pay",),   # PP-14 — pintu lain meneruskan izinnya sendiri (`uang_keluar.periksa(izin=…)`)
    "uang_keluar_langsung": ("expense_bill.approve", "vendor_bill.approve"),   # PP-14 — yang mengesahkan tagihan penggantinya
    "setor_pajak": ("tax_remittance.post", "payroll.pay"),
    "uang_antar_pt": ("interco.settle", "interco.approve"),
    "ubah_rekening": ("cash.approve",),
    "ubah_profil_kredit": ("credit_profile.approve",),
    "cairkan_uang_muka": ("cash_advance.disburse",),
    "asisten_uang_keluar": ("ai_finance.approve",),      # `ai_card_second`
    "lembar_insentif": ("incentive.approve",),
    "pindah_saldo_kas": ("accounting.manage",),
    "pindah_dana": ("cash.approve",),
    "kas_keluar_manual": ("cash.approve",),
    "selisih_kas": ("cash.approve",),
    "pindah_uang_muka_pemasok": ("accounting.manage",),
    "catat_mutasi": ("bank_line.approve",),              # G3-E1
    "lapor_bayar": ("payment_report.decide",),           # G4-B T2 (D3) — pintu `POST /payment-reports/{id}/terima`
    "tagihan_biaya": ("expense_bill.approve",),        # G4-C — `vendor_bill.biaya`
    "pengeluaran_kas_kecil": ("petty_expense.approve",),  # G5-C — pintu `POST /kas-kecil/pengeluaran/{id}/approve`
    "reimbursement": ("reimbursement.approve",),          # G5-C — pintu `POST /kas-kecil/reimbursement/{id}/approve`
    # G5-B — Aturan `supplier_prepayment` (pemasok produk & mitra makloon) / `supplier_prepayment.biaya` (non-produk)
    "uang_muka_pemasok_langsung": ("supplier_prepayment.approve", "expense_bill.approve"),
    "customer_verify": ("customer.verify",),             # PLB-T9 — pintu `POST /customers/{id}/verification/decide`
}
_IZIN["hapus_bs"] = ("bs.approve",)   # BSK — pintu `POST /api/bs/penghapusan/{id}/putuskan`
_IZIN["barang_keluar_manual"] = ("inventory.manual_out",)   # ADAPTASI — pintu posting Barang Keluar Manual (BKL)
for _x in KONTROL_AKSI:
    # Ditulis "sumber_daya.aksi" (pola `approval_kinds`), bukan tupel dua string: tupel dihitung penjaga INV-PERM-01
    # sebagai PEMERIKSA izin, padahal katalog ini hanya menyebut siapa pemegangnya.
    _x["izin"] = tuple(tuple(p.split(".", 1)) for p in _IZIN[_x["aksi"]])   # KeyError saat impor bila aksi baru lupa

#: Kas & Bank 3 (Tugas 1) — aksi yang kuncinya sudah terdaftar, tetapi titik pasangnya dibangun tugas berikutnya. Selama
#: di daftar ini kunci `kontrol.<aksi>.*` bertanda tidak dipakai (alasan di bawah) supaya kesehatan pengaturan tetap
#: jujur (tanpa titik pasang = belum ada pembaca). Tugas yang memasang titiknya (`_TITIK`) menghapus barisnya di sini.
#: Kas & Bank 3 Tugas 3 — `selisih_kas` dipasang (`services/cash_count_service.py:setujui`).
#: Kas & Bank 4 Tugas 3 — `pindah_uang_muka_pemasok` dipasang (`services/supplier_advance_cutover_service.py:setujui`).
#: ADAPTASI P0 — `barang_keluar_manual` terdaftar lebih dulu (kontrak antar-paket); ADAPTASI P1b memasang titiknya
#: (`services/manual_issue_service.py:post`) — `_BELUM_DIPASANG` kosong lagi.
_BELUM_DIPASANG: Dict[str, str] = {}

# KF-T4 — sub-judul di Pengaturan (≤ 14 kunci per sub-judul): bagian layar dipecah bila lebih besar.
_SUB_JUDUL: Dict[str, Tuple[str, ...]] = {
    "dua-orang-pembelian": ("permintaan_pembelian", "setujui_po", "po_tingkat_berikut", "retur_pembelian"),
    # Kas & Bank 4 — + pindah saldo uang muka pemasok ("Dua orang: pembukuan" sudah 14 kunci).
    "dua-orang-hutang": ("tagihan_pemasok", "biaya_masuk", "kontrabon", "tagihan_kampanye", "bayar_hutang",
                         "pindah_uang_muka_pemasok", "tagihan_biaya"),   # G4-C — + tagihan_biaya
    "dua-orang-piutang": ("pengurang_piutang", "lewat_batas_kredit", "ubah_profil_kredit",   # CR-T1 + 1
                          "lapor_bayar"),   # G4-B T2 (D3)
    # Kas & Bank 3 — sub-judul "Dua orang: pembukuan" sudah 14 kunci (batas sub-judul biasa, KF-T4).
    "dua-orang-kas": ("selisih_kas",),
    "dua-orang-mutasi": ("catat_mutasi",),   # G3-E1 — sub-judul sendiri ("Dua orang: opname kas" khusus opname)
    "dua-orang-kas-kecil": ("pengeluaran_kas_kecil", "reimbursement"),   # G5-C — kas kecil & reimbursement
    # G5-B — "Dua orang: tagihan pemasok" sudah 14 kunci (batas sub-judul biasa, KF-T4).
    "dua-orang-uang-muka": ("uang_muka_pemasok_langsung",),
    "dua-orang-uang-keluar": ("uang_keluar_langsung", "setor_pajak", "uang_antar_pt"),   # PP-14
}
_SUB_BAGIAN = {_PJ: "dua-orang-penjualan", _GD: "dua-orang-gudang", _SDM: "dua-orang-sdm", _BB: "dua-orang-buku"}
#: KF-T4 (T1) — nama pendek untuk label Pengaturan (≤ 45 huruf); nama panjang tetap dipakai tab Kontrol dua orang.
_PENDEK: Dict[str, str] = {
    "po_custom": "Pesanan khusus", "permintaan_pembelian": "Permintaan pembelian", "amandemen": "Koreksi dokumen",
    "po_tingkat_berikut": "PO tingkat berikutnya", "susut_makloon": "Susut makloon",
    "registrasi_stok_awal": "Nilai stok awal", "lpj_uang_muka": "Laporan uang muka",
    "pengurang_piutang": "Pengurang piutang", "lewat_batas_kredit": "Izin kredit",   # PK-38 · CR-T3
    "nilai_pesanan": "Nilai pesanan",
    "ubah_profil_kredit": "Profil kredit pelanggan",   # CR-T1
    "asisten_uang_keluar": "Kartu asisten uang keluar",   # AG-T5
    "lembar_insentif": "Lembar insentif",   # KM-T3
    "pindah_saldo_kas": "Pindah saldo kas per rekening",   # Kas & Bank 1
    "pindah_uang_muka_pemasok": "Pindah saldo uang muka pemasok",   # Kas & Bank 4
    "catat_mutasi": "Catat beban dari mutasi",   # G3-E1
    "pengeluaran_kas_kecil": "Pengeluaran kas kecil",   # G5-C
    "reimbursement": "Reimbursement karyawan",   # G5-C
    "uang_muka_pemasok_langsung": "Uang muka pemasok",   # G5-B
    "customer_verify": "Verifikasi toko",   # PLB-T9
}
#: AG-T5 — contoh khusus (`example`) untuk kunci min_orang / batas_nominal satu aksi (spesifikasi unit).
_CONTOH: Dict[str, Tuple[str, str]] = {
    "asisten_uang_keluar": ("2 → kartu bayar pemasok yang disetujui Rina menunggu orang lain",
                            "25.000.000 → kartu di atas Rp 25 juta menunggu orang kedua"),
}
#: PP-12 (PG-528, C12) — batas arti aturan yang tidak terbaca dari namanya.
_CATATAN: Dict[str, str] = {
    "bayar_hutang": (" Berlaku untuk bayar tagihan, kontrabon, biaya masuk, uang muka pemasok, dan bayar dari mutasi bank: yang membayar bukan "
                     "yang mengesahkan dokumennya."),
    "uang_keluar_langsung": (" Berlaku untuk biaya kampanye, beli aset dari kas atau bank, dan jurnal manual yang mengurangi kas atau bank. Di atas "
                             "batas, pencatatannya diarahkan ke tagihan yang disetujui rekan."),
    "setor_pajak": " Berlaku untuk Setor Pajak dan setoran PPh 21 atau BPJS dari gaji.",
    "uang_antar_pt": " Berlaku untuk pelunasan, pengembalian dana, pinjaman, tagihan insentif, dan pindah aset antar-PT.",
    "tagihan_pemasok": (" Hanya untuk tagihan yang berselisih dengan PO atau barang yang diterima; tagihan yang cocok boleh disahkan satu "
                        "orang, berapa pun nilainya."),
}
for _x in KONTROL_AKSI:
    _x["sub_judul"] = next((s for s, aksi in _SUB_JUDUL.items() if _x["aksi"] in aksi), _SUB_BAGIAN.get(_x["bagian"], ""))
AKSI_BY_ID: Dict[str, Dict[str, Any]] = {a["aksi"]: a for a in KONTROL_AKSI}

#: Empat titik † yang dulu TIDAK mengecualikan Admin (ASUMSI unit: dipertahankan lewat daftar ini). Kas & Bank 1
#: (ketetapan pengendali R9) — `pindah_saldo_kas`: Admin yang menyiapkan pindah saldo PT pun butuh orang kedua.
#: Kas & Bank 2 (spesifikasi §7 butir 4) — `kas_keluar_manual`: Admin pun tidak menyetujui kas keluar manualnya sendiri
#: (jalur kas manual berisiko terbesar, alasan pemilik di C6). Bawaan baru hanya berlaku bila tidak ada isian tersimpan
#: (§7.8.6).
#: Kas & Bank 3 (spesifikasi §7 butir 5) — `selisih_kas`: penghitung opname tidak menyetujui selisihnya sendiri, juga
#: Admin.
#: Kas & Bank 4 (spesifikasi §5.4) — `pindah_uang_muka_pemasok`: penyiap pindah saldo uang muka pemasok PT tidak
#: menyetujuinya sendiri, juga Admin (pola `pindah_saldo_kas`).
#: G2-C1 (keputusan pemilik M7 a, 29 Nov: "longgar untuk kas keluar, pengecualian retur, E7, tagihan biaya, dan D3.
#: Pindah saldo (sekali per PT) tetap dua orang. B8/B11 diganti jawaban ini") — `kas_keluar_manual` dan
#: `pengecualian_retur` KELUAR dari daftar (pemegang izin putus sendiri — bawaan Admin — boleh memutus sendiri, tercatat).
#: Aksi E7 dan tagihan biaya belum dibangun: saat lahir, JANGAN dimasukkan ke daftar ini. G4-B T2 — Lapor Bayar (D3,
#: aksi `lapor_bayar`) lahir di luar daftar ini (longgar: izin putus sendiri & satu-satunya pemegang berlaku). Isian yang
#: sudah TERSIMPAN (VPS) tidak berubah oleh bawaan ini — lihat `scripts/blueprint/lapor_kontrol_longgar.py` (H3).
ADMIN_TETAP_DUA_ORANG_AWAL = ["susut_makloon", "klaim_desain", "registrasi_stok_awal",
                              "pindah_saldo_kas", "selisih_kas", "pindah_uang_muka_pemasok"]

#: G2-C1 — dua kunci lama (id tetap supaya isian tersimpan di VPS tetap terbaca) kini bermakna izin, bukan nama peran:
#: `admin_boleh_sendiri` = izin putus sendiri (`putus_sendiri.<aksi>`) berlaku di PT ini; `admin_tetap_dua_orang` = aksi
#: yang selalu dua orang (izin putus sendiri dan aturan satu-satunya pemegang izin tidak berlaku).
K_ADMIN_BOLEH = "kontrol.admin_boleh_sendiri"
K_ADMIN_TETAP = "kontrol.admin_tetap_dua_orang"
#: G2-C1 (O0-1, keputusan pemilik 29 Nov) — satu-satunya pemegang izin memutus di PT boleh memutus dokumennya sendiri.
K_SATU_PEMEGANG = "kontrol.satu_pemegang_boleh_sendiri"


def izin_putus(aksi: str) -> Tuple[Tuple[str, str], ...]:
    """G2-C1 — pasangan izin yang berwenang memutus `aksi` (salah satu cukup). Aksi tak dikenal → `KeyError`."""
    return AKSI_BY_ID[aksi]["izin"]


def kunci_min_orang(aksi: str) -> str:
    return f"kontrol.{aksi}.min_orang"


def kunci_batas(aksi: str) -> str:
    return f"kontrol.{aksi}.batas_nominal"


_OPSI = ({"value": "1", "label": "Cukup satu orang"}, {"value": "2", "label": "Harus dua orang"})

#: PK-38 (FX-10, K-11) — satu batas untuk semua pengurang piutang tanpa uang masuk. Bawaan = batas hapus sisa yang
#: berlaku hari ini (Rp 1.000.000); selama kunci ini belum pernah diisi (grup maupun PT), nilai kunci lama
#: `payment.variance_writeoff_max_amount` yang dipakai (`services/ar_reduction_guard.py:batas`).
_BATAS_KHUSUS: Dict[str, Dict[str, Any]] = {
    "pengurang_piutang": dict(
        default=1000000, min=0, max=1000000000, step=100000, unit="Rp",
        label="Batas pengurang piutang tanpa uang masuk",
        help=("Berlaku untuk hapus sisa kurang bayar dan penyelesaian kasus yang menutup piutang tanpa uang masuk "
              "(biaya bank, uang dipegang karyawan, salah PT). Di atas nilai ini keputusan harus diambil orang yang "
              "berbeda dari pembuat dokumennya. 0 = tidak dipakai."),
        impact="Menaikkan nilai ini memperbesar piutang yang bisa dihapus satu orang.",
        example="Rp 1.000.000 · biaya bank Rp 1.500.000 diputus pembuat kasusnya sendiri → ditolak, harus orang kedua",
        consumers=("services/ar_reduction_guard.py:batas", f"{_DC}:butuh_orang_kedua"),
        related=(kunci_min_orang("pengurang_piutang"), "case.auto_bank_charge_max")),
    # Kas & Bank 2 (C6, keputusan pemilik 25 Nov "Ya, di atas Rp 1.000.000 (Bapak bisa ganti)") — batas bawaan kas
    # keluar manual; "di atas" = nominal lebih dari batas (`dual_control.butuh_orang_kedua`).
    "kas_keluar_manual": dict(
        default=1000000, min=0, max=1000000000000, step=100000, unit="Rp",
        label="Kas keluar manual: dua orang di atas",
        help=("Kas keluar manual di atas nilai ini menjadi pengajuan: kas dan jurnalnya baru tercatat sesudah "
              "disetujui orang selain pengajunya. Kas masuk tidak terkena. 0 = tidak dipakai."),
        impact="Menaikkan nilai ini memperbesar uang yang bisa dikeluarkan satu orang tanpa persetujuan.",
        example="Rp 1.000.000 · Rina mencatat kas keluar Rp 1.500.000 → menunggu persetujuan rekan lain",
        consumers=_TITIK["kas_keluar_manual"] + (f"{_DC}:butuh_orang_kedua",),
        related=(kunci_min_orang("kas_keluar_manual"),)),
    # G2-C1 (keputusan pemilik M7 c) — toleransi selisih opname yang dibukukan penghitungnya sendiri; bawaan = contoh
    # pemilik (Rp 5.000), per PT. "di atas" = |selisih| lebih dari toleransi.
    "selisih_kas": dict(
        default=5000, min=0, max=1000000000, step=1000, unit="Rp",
        label="Selisih opname: dua orang di atas",
        help=("Selisih opname kas (lebih atau kurang) sampai nilai ini langsung dibukukan sebagai selisih kas oleh "
              "penghitungnya saat hitungan disimpan, kecuali Aturan Persetujuan selisih opname PT itu membatasi pemutus "
              "untuk nilai tersebut (termasuk nilai di bawah rentang terendahnya); di atasnya harus diputuskan orang "
              "lain. 0 = tidak dipakai: tidak ada "
              "selisih yang dibukukan otomatis, dan semua selisih boleh diputus penghitungnya bila jumlah orang diatur 1."),
        impact="Menaikkan nilai ini memperbesar selisih kas yang dibukukan satu orang tanpa persetujuan rekan.",
        example="Rp 5.000 · kasir menghitung kurang Rp 3.000 → langsung dibukukan; kurang Rp 7.000 → rekan lain",
        consumers=_TITIK["selisih_kas"] + ("services/cash_count_service.py:_toleransi_sendiri",
                                           f"{_DC}:butuh_orang_kedua"),
        related=(kunci_min_orang("selisih_kas"),),
        bertanggal=False),   # G2-fix (izin Minor 3) — dibaca saat opname dihitung/diputus, bukan pada tanggal dokumen
    # G3-E1 (RB-1, keputusan pemilik O5-1) — batas orang kedua untuk beban yang dicatat dari mutasi bank = batas kas
    # keluar manual (Rp 1.000.000 per PT, bisa diubah); "di atas" = lebih dari. Bukti wajib di atas batas ini (O5-5,
    # `bank.catat_mutasi_lampiran`).
    "catat_mutasi": dict(
        default=1000000, min=0, max=1000000000000, step=100000, unit="Rp",
        label="Catat beban dari mutasi: dua orang di atas",
        help=("Biaya bank, biaya, atau prive yang dicatat dari mutasi bank di atas nilai ini menjadi pengajuan: kas dan "
              "jurnalnya baru tercatat sesudah disetujui orang selain pengajunya. 0 = tidak dipakai."),
        impact="Menaikkan nilai ini memperbesar beban dari mutasi bank yang bisa dicatat satu orang tanpa persetujuan.",
        example="Rp 1.000.000 · Rina mencatat biaya sewa Rp 3.000.000 dari mutasi → menunggu persetujuan rekan lain",
        consumers=_TITIK["catat_mutasi"] + (f"{_DC}:butuh_orang_kedua",), bertanggal=False,
        related=(kunci_min_orang("catat_mutasi"), "bank.catat_mutasi_lampiran")),
    # G4-C (VB-2, keputusan pemilik F6 "Rp1.000.000; pembuat ≠ penyetuju") — di atas batas tagihan biaya menunggu orang
    # kedua; "di atas" = total tagihan lebih dari batas. Dinilai saat diajukan lalu dipotret (`kontrol_potret`).
    "tagihan_biaya": dict(
        default=1000000, min=0, max=1000000000000, step=100000, unit="Rp",
        label="Tagihan biaya: dua orang di atas",
        help=("Tagihan biaya (pemasok non-produk) di atas nilai ini menunggu disetujui orang selain pembuat, pengubah, "
              "dan pengajunya; sampai nilai ini langsung dibukukan oleh pengajunya. 0 = tidak dipakai."),
        impact="Menaikkan nilai ini memperbesar tagihan biaya yang bisa dibukukan satu orang tanpa persetujuan.",
        example="Rp 1.000.000 · tagihan listrik Rp 1.250.000 diajukan Rina → menunggu persetujuan rekan lain",
        consumers=_TITIK["tagihan_biaya"] + (f"{_DC}:butuh_orang_kedua",),
        related=(kunci_min_orang("tagihan_biaya"),),
        bertanggal=False),   # dinilai saat diajukan (potret), bukan pada tanggal tagihan
    # G5-C (KK-1, keputusan pemilik O7-2: "angka sendiri per lokasi, bawaan Rp1.000.000") — batas orang kedua pengeluaran
    # kas kecil berlapis grup → PT → LOKASI rekening kas kecilnya (G3-B 4e); dibaca `petty_expense_service.batas_lokasi`
    # dengan lokasi rekening dan diteruskan ke `butuh_orang_kedua(batas=…)`. "di atas" = lebih dari.
    "pengeluaran_kas_kecil": dict(
        default=1000000, min=0, max=1000000000000, step=100000, unit="Rp",
        scopes=("global", "entity", "location"), bertanggal=False,
        label="Pengeluaran kas kecil: dua orang di atas",
        help=("Pengeluaran kas kecil di atas nilai ini menjadi pengajuan: kas dan jurnalnya baru tercatat sesudah "
              "disetujui orang selain pengajunya. Bisa dibedakan per lokasi rekening kas kecil. 0 = tidak dipakai."),
        impact="Menaikkan nilai ini memperbesar belanja kas kecil yang bisa dicatat satu orang tanpa persetujuan.",
        example="Rp 1.000.000 · kasir Soreang mencatat belanja Rp 1.250.000 → menunggu persetujuan rekan lain",
        consumers=_TITIK["pengeluaran_kas_kecil"] + ("services/petty_expense_service.py:batas_lokasi",
                                                     f"{_DC}:butuh_orang_kedua"),
        related=(kunci_min_orang("pengeluaran_kas_kecil"), "kas.pengeluaran_lampiran"),
        # G5-C R1 (T2 M3) — tab Kontrol dua orang hanya mengubah lapisan Semua PT / satu PT; lapisan LOKASI diubah di panel
        # "Atur per lokasi" kartu Pusat Pengaturan ini (tab itu menautkannya per baris).
        edit_at={"view": "settings-dual-control",
                 "label": "Persetujuan › Kontrol dua orang (semua PT / satu PT); per lokasi: Atur per lokasi di bawah"}),
}
#: G4-C (G2-D konvensi kunci baru) — aksi kontrol yang lahir sesudah garis dasar menulis `bertanggal` eksplisit.
_KONV_BARU = {"tagihan_biaya"}
#: KF-T4 — kartu di "Semua pengaturan" tanpa editor: kontrol dua orang diubah di satu tempat (tab Kontrol dua orang).
_EDIT_AT = {"view": "settings-dual-control", "label": "Persetujuan › Kontrol dua orang"}
#: G3-E1 — aksi kontrol baru sesudah konvensi kunci G2-D: `permission`, `scopes`, `bertanggal` ditulis eksplisit.
_KONV_EKSPLISIT = ("catat_mutasi", "pengeluaran_kas_kecil")   # G5-C — + pengeluaran kas kecil
#: G4-B T2 — konvensi kunci baru (G2-D 4c, INV-CFG-KONV): aksi yang lahir sesudah garis dasar
#: `scripts/guardrails/data/konvensi_kunci_lama.json` menulis `bertanggal=` eksplisit (izin & lingkup sudah ditulis
#: putaran di bawah). Kunci aksi lama tidak disentuh (tetap di garis dasar).
_BERTANGGAL: Dict[str, bool] = {
    "lapor_bayar": False,   # dibaca saat laporan dibuat (potret keputusan) dan saat Terima, bukan pada tanggal dokumen
    "reimbursement": False,   # G5-C — dibaca saat klaim diajukan (potret keputusan) dan saat disetujui
    "uang_muka_pemasok_langsung": False,   # G5-B — dinilai saat diajukan (potret), bukan pada tanggal dokumen
    "customer_verify": False,   # PLB-T9 — dinilai saat keputusan verifikasi, bukan pada tanggal toko didaftarkan
}
_BERTANGGAL.update({"uang_keluar_langsung": False, "setor_pajak": False, "uang_antar_pt": False})   # PP-14 — dinilai saat uangnya keluar
_BERTANGGAL["hapus_bs"] = False   # BSK — dinilai saat diajukan (potret) dan saat diputus, bukan pada tanggal dokumen
_BERTANGGAL["barang_keluar_manual"] = False   # ADAPTASI — dinilai saat BKL diposting, bukan pada tanggal dokumen


def _konvensi(aksi: str) -> Dict[str, Any]:
    return {"bertanggal": _BERTANGGAL[aksi]} if aksi in _BERTANGGAL else {}


for _x in KONTROL_AKSI:
    _cons = tuple(_x["titik"]) + (f"{_DC}:butuh_orang_kedua",)
    E(kunci_min_orang(_x["aksi"]), group="persetujuan", section=_x["sub_judul"], type="enum", default=_x["awal"], options=_OPSI, scopes=G,
      **_konvensi(_x["aksi"]),
      label=f"{_PENDEK.get(_x['aksi'], _x['label'])}: jumlah orang",
      help="1 = orang yang mengajukan boleh memutuskan sendiri. 2 = harus diputuskan orang lain." + _CATATAN.get(_x["aksi"], ""),
      impact=(f"Bila 2, pengaju “{_x['label']}” tidak bisa memutuskannya sendiri — rekan lain yang berwenang "
              "harus memutuskan. Bila 1, satu orang cukup."),
      example=(_CONTOH[_x["aksi"]][0] if _x["aksi"] in _CONTOH else
               f"Rina mengajukan “{_x['label']}” lalu memutuskannya sendiri → ditolak bila 2, lolos bila 1"),
      consumers=_cons, risk="high", requires_reason=True, permission=("settings", "manage"), edit_at=_EDIT_AT,
      **({"bertanggal": False} if (_x["aksi"] in _KONV_EKSPLISIT or _x["aksi"] in _KONV_BARU) else {}),
      related=((kunci_batas(_x["aksi"]),) if _x["punya_nominal"] else ()) + (K_ADMIN_BOLEH,),
      status="not_used" if _x["aksi"] in _BELUM_DIPASANG else "active",
      not_used_reason=_BELUM_DIPASANG.get(_x["aksi"], ""))
    if _x["punya_nominal"] and _x["aksi"] in _BATAS_KHUSUS:
        # G5-C — batas khusus boleh menulis lingkupnya sendiri (pengeluaran kas kecil berlapis lokasi); bawaan G.
        E(kunci_batas(_x["aksi"]), group="persetujuan", section=_x["sub_judul"], type="money",
          risk="high", requires_reason=True, permission=("settings", "manage"),
          **{"scopes": G, "edit_at": _EDIT_AT, **_BATAS_KHUSUS[_x["aksi"]]})
    elif _x["punya_nominal"]:
        E(kunci_batas(_x["aksi"]), group="persetujuan", section=_x["sub_judul"], type="money", default=0, min=0, max=1000000000000,
          step=1000000, unit="Rp", scopes=G, **_konvensi(_x["aksi"]),
          label=f"{_PENDEK.get(_x['aksi'], _x['label'])}: dua orang di atas",
          help="Di atas nilai ini selalu dua orang walau jumlah orang = 1. 0 = tidak dipakai.",
          impact=("Dokumen bernilai di atas batas ini wajib diputuskan orang selain pengajunya, walau jumlah "
                  "orang diatur 1."),
          example=(_CONTOH[_x["aksi"]][1] if _x["aksi"] in _CONTOH else
                   f"Batas 5.000.000 · “{_x['label']}” Rp 6.000.000 diajukan Rina → harus diputuskan rekan lain"),
          consumers=_cons, risk="high", requires_reason=True, permission=("settings", "manage"), edit_at=_EDIT_AT,
          related=(kunci_min_orang(_x["aksi"]),))

# G2-D (c7-6; audit 29 Nov 09-NL-06 "ambang per transaksi bisa dipecah") — batas TOTAL kas keluar manual langsung satu PT
# per tanggal buku. Bila total hari itu + kas baru melewatinya, kas baru menjadi pengajuan orang kedua (PKK, sebab
# `batas_harian`) walau nominalnya sendiri di bawah `kontrol.kas_keluar_manual.batas_nominal`. Bawaan 0 = mati
# ("longgar dulu", tidak ada perilaku hari ini). Dibaca `cash_out_request_service.lewat_batas_harian`.
K_BATAS_HARIAN_KAS = "kontrol.kas_keluar_manual.batas_harian"
E(K_BATAS_HARIAN_KAS, group="persetujuan", section="dua-orang-kas", type="money", default=0, min=0,
  max=1000000000000, step=1000000, unit="Rp", scopes=G, permission=("settings", "manage"), bertanggal=False,
  label="Kas keluar manual: total sehari di atas",
  help=("Bila total kas keluar manual satu PT pada satu tanggal (termasuk kas yang sedang dicatat) melewati nilai ini, "
        "kas berikutnya diajukan untuk disetujui orang kedua walau nominalnya kecil. 0 = tidak dipakai."),
  impact="Mencegah pembayaran besar dipecah menjadi beberapa kas keluar kecil di bawah batas per transaksi.",
  example="Batas Rp 3.000.000 · hari ini sudah Rp 2.500.000 kas keluar · kas baru Rp 800.000 → diajukan ke orang kedua",
  consumers=("routers/cash.py:create_cash_transaction", "services/cash_out_request_service.py:lewat_batas_harian"),
  related=(kunci_batas("kas_keluar_manual"), kunci_min_orang("kas_keluar_manual")), risk="high",
  requires_reason=True)

E(K_ADMIN_BOLEH, group="persetujuan", section="dua-orang-admin", type="bool", default=True, scopes=G,
  label="Izin memutuskan dokumen sendiri berlaku",
  help=("Bila ya, peran yang diberi izin “Memutuskan Dokumen Sendiri” untuk suatu aksi (bawaan: Admin) boleh "
        "memutuskan dokumen yang ia ajukan sendiri; tiap kejadian dicatat di jejak persetujuan."),
  impact=("Bila tidak, pemegang izin itu pun harus meminta rekan lain memutuskan dokumen yang ia ajukan — seperti "
          "pengguna lain."),
  example=("Ya · Admin membuat PO lalu menyetujuinya sendiri → lolos, tercatat 'diputuskan sendiri — izin putus "
           "sendiri'"),
  consumers=(f"{_DC}:alasan_putus_sendiri",), risk="high", requires_reason=True,
  permission=("settings", "manage"), related=(K_SATU_PEMEGANG, K_ADMIN_TETAP), edit_at=_EDIT_AT)

E(K_SATU_PEMEGANG, group="persetujuan", section="dua-orang-admin", type="bool", default=True, scopes=G,
  label="Satu-satunya pemegang izin boleh memutus",
  help=("Bila ya, orang yang menjadi satu-satunya pemegang izin memutus suatu aksi di PT ini boleh memutuskan "
        "dokumen yang ia ajukan sendiri; tiap kejadian dicatat di jejak persetujuan."),
  impact=("Bila tidak, dokumen yang diajukan satu-satunya pemegang izin menunggu sampai peran lain di PT itu diberi "
          "izin memutusnya."),
  example=("Ya · di PT B hanya Rina yang berizin menyetujui kas keluar · Rina mengajukan lalu menyetujuinya → lolos, "
           "tercatat"),
  consumers=(f"{_DC}:alasan_putus_sendiri",), risk="high", requires_reason=True,
  permission=("settings", "manage"), related=(K_ADMIN_BOLEH, K_ADMIN_TETAP), edit_at=_EDIT_AT,
  bertanggal=False)   # G2-fix (izin Minor 3) — dibaca saat keputusan diambil

E(K_ADMIN_TETAP, group="persetujuan", section="dua-orang-admin", type="list", default=list(ADMIN_TETAP_DUA_ORANG_AWAL), scopes=G,
  label="Aksi yang selalu dua orang",
  help=("Untuk aksi di daftar ini, pengaju tidak pernah memutuskan dokumennya sendiri: izin memutuskan dokumen "
        "sendiri dan aturan satu-satunya pemegang izin tidak berlaku."),
  impact="Aksi yang dicentang selalu butuh orang kedua, juga bagi peran yang diberi izin memutuskan dokumen sendiri.",
  example="Daftar memuat Pindah saldo kas · Admin menyiapkan pindah saldo → rekan lain yang menyetujui",
  consumers=(f"{_DC}:alasan_putus_sendiri",), risk="high", requires_reason=True,
  permission=("settings", "manage"), related=(K_ADMIN_BOLEH, K_SATU_PEMEGANG), edit_at=_EDIT_AT)

# PP-14 (C42 butir c, pemilik: "longgar dulu") — dokumen yang dipecah kecil-kecil supaya tidak lewat batas orang kedua.
E("kontrol.batas_dihitung", group="persetujuan", section="dua-orang-uang-keluar", type="enum", default="dokumen", scopes=G,
  options=({"value": "dokumen", "label": "Per dokumen"}, {"value": "pemasok_hari", "label": "Per pemasok per hari"}),
  permission=("settings", "manage"), bertanggal=False, risk="high", requires_reason=True,
  label="Batas orang kedua dihitung",
  help=("Per dokumen: tiap dokumen dibandingkan sendiri ke batasnya. Per pemasok per hari: nilai semua dokumen ke pemasok yang sama hari itu "
        "dijumlah dulu. Berlaku untuk kontrabon, bayar hutang, tagihan biaya, dan persetujuan PO."),
  impact="Per pemasok per hari menutup celah dokumen yang dipecah, tetapi lebih sering meminta orang kedua.",
  example="Tiga kontrabon Rp 900.000 ke satu pemasok, batas Rp 1.000.000 → per dokumen lolos; per hari, yang kedua menunggu rekan lain",
  edit_at=_EDIT_AT, consumers=("services/uang_keluar.py:dihitung_per_hari",), related=(kunci_batas("bayar_hutang"), kunci_batas("kontrabon")))
# PP-14 (PG-845) — aturan orang kedua PO yang sudah berlaku membandingkan penyetuju dengan pembuatnya saja.
E("kontrol.pengubah_po_dihitung", group="persetujuan", section="dua-orang-uang-keluar", type="bool", default=False, scopes=G,
  permission=("settings", "manage"), bertanggal=False, risk="high", requires_reason=True,
  label="Pengubah PO dihitung sebagai pengaju",
  help="Ya: orang yang mengubah PO tidak menyetujui perubahannya sendiri. Tidak: hanya pembuat PO yang tidak boleh menyetujuinya.",
  impact="Bila Ya, perubahan harga atau pemasok PO selalu dilihat orang selain pengubahnya.",
  example="Manajer menaikkan PO dari Rp 21,9 juta ke Rp 36 juta lalu menyetujuinya sendiri → ditolak bila Ya",
  edit_at=_EDIT_AT, consumers=("routers/purchase_orders.py:approve_purchase_order",), related=(kunci_min_orang("setujui_po"),))
# PP-14 (C08, C42) — rekening pemasok atau gaji yang diganti langsung berlaku; form bayar dan daftar transfer gaji menandainya selama ini.
E("kontrol.rekening_baru_hari", group="persetujuan", section="dua-orang-uang-keluar", type="int", default=30, min=0, max=365, step=1, unit="hari",
  scopes=G, permission=("settings", "manage"), bertanggal=False, risk="high", requires_reason=True,
  label="Tanda rekening baru diganti",
  help="Lama form bayar dan daftar transfer gaji menandai rekening pemasok atau karyawan yang baru diganti. 0 = tidak ditandai.",
  impact="Makin lama tandanya, makin besar peluang rekening yang diganti orang lain ketahuan sebelum uangnya terkirim.",
  example="30 hari · rekening pemasok diganti tanggal 1 → pembayaran sampai tanggal 31 menampilkan siapa yang menggantinya",
  consumers=("services/rekening_diganti.py:masih_baru",), related=(kunci_min_orang("ubah_rekening"),))
