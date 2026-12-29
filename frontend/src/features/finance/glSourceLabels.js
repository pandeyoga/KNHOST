// UAT 24 Okt (audit UI tahap 2) — G1-07/G1-26: label Indonesia untuk kode sumber jurnal (source_type) & asal roll
// (acquired.via). Dulu disalin di GeneralLedger.jsx saja; panel "Kenapa berselisih?" mencetak kode mentah.
// Padanan backend: gl_service.ROLL_ORIGIN_LABEL / JOURNAL_SOURCE_LABEL (kalimat dugaan penyebab).

export const SOURCE_LABELS = {
  manual: "Manual", sales_order: "Penjualan", cash_transaction: "Kas", reversal: "Pembalik",
  shipment_revenue: "Pendapatan Kirim", shipment_cogs: "HPP Kirim", sales_cogs: "HPP Penjualan",
  sales_invoice: "Faktur Penjualan", sales_return: "Retur Penjualan", sales_return_reversal: "Pembalik Retur Jual",
  purchase_order: "Pembelian (PO)", po: "Pembelian (PO)", purchase: "Pembelian", purchase_return: "Retur Pembelian",
  goods_receipt: "Penerimaan Barang", vendor_bill: "Tagihan Supplier", vendor_bill_reversal: "Pembalik Tagihan Supplier",
  grir_clearing: "Kliring GR/IR",   // PK-28
  landed_cost: "Biaya Masuk", landed_cost_reversal: "Pembatalan Biaya Masuk", contra_bon_deduction: "Potongan Kontrabon", ap_variance_writeoff: "Hapus Selisih Hutang",
  interco_transaction: "Antar-PT", interco: "Antar-PT", interco_return: "Retur Antar-PT",
  interco_settlement: "Pelunasan Antar-PT", interco_loan: "Pinjaman Antar-PT", interco_loan_repayment: "Cicilan Pinjaman Antar-PT",
  inter_company_transfer: "Transfer Antar-PT",
  cash_transaction_void: "Anulir Kas", cash_transaction_reversal: "Pembalik Kas", petty_cash_settlement: "LPJ Kas Kecil",
  bank_holding_alloc: "Alokasi Dana Titipan", bank_opening_adjustment: "Penyesuaian Saldo Awal Bank",
  // PM-T4 — sama dengan backend gl_service.JOURNAL_SOURCE_LABEL (dulu tampil mentah "Cash holding" di Buku Besar).
  cash_holding: "Titipan Tunai Sales", cash_holding_reversal: "Pembalik Titipan Tunai",
  ar_receipt_deposit: "Penerimaan Piutang", ar_receipt_deposit_void: "Anulir Penerimaan Piutang",
  advance_reclass: "Reklas Uang Muka", advance_reclass_reversal: "Pembalik Reklas Uang Muka",
  uang_muka_ditandai: "Uang Pesanan Jadi Uang Muka",
  payment_variance_alloc: "Alokasi Selisih Bayar", payment_variance_reversal: "Pembalik Selisih Bayar",
  payment_variance_writeoff: "Hapus Selisih Bayar", amendment_credit_note: "Nota Kredit Koreksi",
  store_credit_adjust: "Penyesuaian Saldo Pelanggan", store_credit_redeem: "Pemakaian Saldo Pelanggan",
  penalty: "Denda", penalty_payment: "Pembayaran Denda", penalty_reversal: "Pembalik Denda",
  inventory_opening: "Saldo Awal Persediaan", inventory_writeoff: "Hapus Persediaan", cycle_count_variance: "Selisih Stok Opname",
  return_cutloss: "Rugi Retur (cut-loss)", return_grade_impairment: "Penurunan Grade Retur", return_logistics: "Ongkir Retur",
  // G1-I — sama dengan backend `gl_service.JOURNAL_SOURCE_LABEL`.
  inventory_writeoff_reversal: "Pembalik Hapus Persediaan", bs_penurunan_mutu: "Penurunan Nilai BS",
  bs_penghapusan: "Penghapusan BS",
  inventory_opening_cost: "Harga Pokok Stok Awal", inventory_opening_cost_reversal: "Pembatalan Harga Pokok Stok Awal",   // GUDANG-1
  repair_order: "Perbaikan", repair_order_reklas: "Ongkos Perbaikan Menunggu Faktur", production_output: "Hasil Produksi", rnd_sample_issue: "Pemakaian Sample R&D",
  subcon_issue: "Kirim ke Makloon", subcon_issue_reversal: "Pembalik Kirim Makloon", subcon_receipt: "Terima dari Makloon",
  subcon_service: "Jasa Makloon", subcon_service_unabsorbed: "Jasa Makloon Tak Terserap",
  makloon_claim: "Klaim Makloon", makloon_material_loss: "Susut Bahan Makloon",
  payroll_run: "Penggajian", payroll_pay: "Pembayaran Gaji", payroll_run_reversal: "Pembalik Penggajian",   // PK-22
  incentive_accrual: "Akrual Insentif", incentive_accrual_adj: "Koreksi Akrual Insentif",
  // KM-T4 — Lembar Insentif disahkan & tagihan insentif antar-PT
  incentive_sheet: "Lembar Insentif", interco_incentive_charge: "Tagihan Insentif Antar-PT",
  interco_incentive_charge_reversal: "Pembalik Tagihan Insentif Antar-PT",
  interco_incentive_charge_settlement: "Pelunasan Tagihan Insentif Antar-PT",
  fixed_asset_acquisition: "Perolehan Aset", fixed_asset_depreciation: "Penyusutan Aset", fixed_asset_disposal: "Pelepasan Aset",
  fixed_asset_transfer: "Mutasi Aset", fixed_asset_transfer_settlement: "Pelunasan Mutasi Aset",
  closing: "Tutup Buku", suspense_reclass: "Reklas Akun Penampung", finance_case: "Kasus Keuangan",
  finance_case_reversal: "Pembalik Kasus Keuangan",   // P1-F
  manual_void: "Anulir Manual", "tanpa sumber": "Tanpa sumber",
  // Kas & Bank 1 (Tugas 3/6) — sama dengan backend `gl_service.SOURCE_PINDAH_SALDO_KAS` (label jurnal pindah saldo).
  pindah_saldo_kas: "Pindah Saldo Kas per Rekening",
  // Kas & Bank 4 (Tugas 4b) — sama dengan backend `gl_service.SOURCE_PINDAH_UANG_MUKA_PEMASOK`.
  pindah_uang_muka_pemasok: "Pindah Saldo Uang Muka Pemasok",
  // G5-B — sama dengan backend `gl_service.JOURNAL_SOURCE_LABEL["uang_muka_pemakaian"]`.
  uang_muka_pemakaian: "Pemakaian Uang Muka Pemasok",
  // G5-B putaran 1–2 — pembalik potongan uang muka yang dibatalkan (`JOURNAL_SOURCE_LABEL["uang_muka_pemakaian_reversal"]`).
  uang_muka_pemakaian_reversal: "Pembalik Pemakaian Uang Muka Pemasok",
};

/** Asal roll (`acquired.via` / `origin_type`) → kalimat Indonesia. */
export const ORIGIN_LABELS = {
  initial: "Saldo awal", inbound: "Barang masuk (penerimaan PO)", transfer: "Transfer antar-PT",
  production_output: "Hasil produksi", subcon_receipt: "Terima dari makloon",
  subcon_receipt_byproduct: "Hasil sampingan makloon", return: "Retur penjualan",
  cycle_count_found: "Temuan stock opname", cut: "Hasil potong roll", split: "Pecahan roll",
  pod_auto: "Konfirmasi terima otomatis", spesifikasi: "Spesifikasi", sample: "Sample",
  "tidak tercatat": "Asal tidak tercatat", manual_receipt: "Barang Masuk Manual",
};

const humanize = (code) => {
  const s = String(code || "").replace(/_/g, " ").trim();
  return s ? s.charAt(0).toUpperCase() + s.slice(1) : "—";
};

export const sourceLabel = (code) => SOURCE_LABELS[code] || humanize(code);
export const originLabel = (code) => ORIGIN_LABELS[code] || humanize(code);

/** Status roll yang ikut dinilai di rekonsiliasi persediaan (catatan kaki). */
export const ROLL_STATUS_LABELS = {
  available: "tersedia", reserved: "dipesan", committed: "terikat", picked: "diambil", packed: "dikemas",
  quarantine: "karantina", hold: "ditahan",
  // PK-29 — status lain yang DIHITUNG rekonsiliasi (`gl_service.OWNED_ROLL_STATUSES`, dikirim server `roll_statuses`)
  wip: "dalam proses", blocked: "diblokir", damaged: "rusak", in_transit_transfer: "dalam transfer gudang",
};
