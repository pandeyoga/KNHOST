// X-1 / X-2 (audit 2026-09-02) — label Indonesia untuk kunci mentah modul izin & aksi audit.
// Kunci yang belum terpetakan jatuh ke pemformatan generik (snake_case → "Kata Kata").

// PR-T5 (PR-UX-28) — SATU KAMUS LABEL: nama halaman (sumber daya izin) dan aksi izin datang dari server
// (`GET /api/access/labels` = `backend/access_modules.RESOURCE_LABEL`/`ACTION_LABEL`, diisi saat sesi dimuat lewat
// `setServerLabels`), sama dengan yang dipakai editor peran. Peta setempat di bawah HANYA untuk kunci yang BUKAN sumber
// daya izin (mis. jenis dokumen/peran di jejak audit). Kunci yang belum terpetakan jatuh ke pemformatan generik.
const SERVER = { resources: {}, actions: {}, modules: {} };

/** Isi kamus label dari jawaban `GET /api/access/labels` ({resources, actions, modules}). */
export function setServerLabels(data) {
  ["resources", "actions", "modules"].forEach((k) => {
    SERVER[k] = data && typeof data[k] === "object" && data[k] ? { ...data[k] } : {};
  });
}

export const MODULE_LABEL = {
  sales: "Penjualan", sales_admin: "Meja Admin Sales", invoice: "Invoice", tax: "Pajak", cycle_count: "Stock Opname",
  designer: "Desainer", finance: "Keuangan", report: "Laporan", pegging: "Alokasi Stok", driver: "Sopir",
  special_order: "Pesanan Khusus",
};

/** Aksi izin: semuanya dari kamus server (tidak ada aksi di luar katalog izin). */
export const ACTION_LABEL = {};

// Aksi audit (audit_logs.action). Awalan modul dipakai untuk kunci yang belum terdaftar.
export const AUDIT_ACTION_LABEL = {
  login: "Masuk", logout: "Keluar", user_password_changed: "Mengganti kata sandi sendiri", user_password_reset: "Kata sandi disetel ulang",
  CREATE: "Dibuat", APPROVE: "Disetujui", COMPLETE: "Diselesaikan",
  customer_credit_changed: "Plafon/status kredit pelanggan diubah",   // PK-45
  // CR-T1 — profil kredit pelanggan lewat pengajuan
  credit_profile_requested: "Perubahan kredit diajukan",
  credit_profile_changed: "Profil kredit pelanggan diubah (pengajuan disetujui)",
  credit_profile_request_rejected: "Pengajuan perubahan kredit ditolak",
  credit_profile_request_cancelled: "Pengajuan perubahan kredit dibatalkan",
  ESCALATE: "Dieskalasi", RESOLVE_ESCALATION: "Eskalasi diselesaikan",
  order_created: "Pesanan dibuat", order_verified: "Pesanan diverifikasi", order_confirmed: "Pesanan dikonfirmasi",
  order_auto_approved: "Pesanan disetujui otomatis", sales_order_verified: "Pesanan diverifikasi",
  outbound_tasks_auto_created: "Tugas outbound dibuat otomatis", backorder_auto_fulfilled: "Pending terisi otomatis",
  inbound_scan_receive: "Scan penerimaan barang", inbound_completed: "Penerimaan selesai", restock_requested: "Permintaan restock",
  roll_grade_changed: "Grade roll diubah", qc_decision: "Keputusan QC",
  po_created: "PO dibuat", vendor_bill_created: "Tagihan supplier dibuat", vendor_bill_posted: "Tagihan supplier diposting",
  vendor_bill_payment: "Pembayaran tagihan supplier", supplier_contract_created: "Kontrak supplier dibuat",
  supplier_invoice_exchange_set: "Tukar faktur ditetapkan", purchase_return_created: "Retur pembelian dibuat", purchase_return_price_filled: "Harga retur pembelian diisi",
  contra_bon_created: "Kontrabon dibuat", contra_bon_submitted: "Kontrabon diajukan", contra_bon_verified: "Kontrabon diverifikasi",
  contra_bon_approved: "Kontrabon disetujui", contra_bon_scheduled: "Kontrabon dijadwalkan", contra_bon_paid: "Kontrabon dibayar",
  contra_bon_deduction_added: "Potongan kontrabon ditambah",
  sales_return_created: "Retur penjualan dibuat", sales_return_approved: "Retur penjualan disetujui",
  sales_return_inspect_started: "Inspeksi retur dimulai", sales_return_inspected: "Retur diinspeksi",
  sales_return_quarantine_released: "Karantina retur dilepas", sales_return_settled: "Retur penjualan diselesaikan",
  interco_transaction_created: "Transaksi antar-BU dibuat", interco_transaction_invoiced: "Transaksi antar-BU ditagihkan",
  interco_return_created: "Retur antar-BU dibuat", interco_return_approved: "Retur antar-BU disetujui",
  interco_return_task_created: "Tugas retur antar-BU dibuat", interco_warehouse_task_created: "Tugas gudang antar-BU dibuat",
  inter_company_transfer_executed: "Transfer antar-BU dijalankan",
  internal_request_created: "Permintaan internal dibuat", internal_request_converted: "Permintaan internal dikonversi",
  logistics_create: "Pengiriman dibuat", logistics_update: "Pengiriman diubah", logistics_status: "Status pengiriman diubah",
  logistics_photo: "Foto pengiriman diunggah", logistics_photo_delete: "Foto pengiriman dihapus", logistics_position: "Posisi pengiriman dicatat",
  logistics_position_delete: "Posisi pengiriman dihapus", logistics_route: "Urutan rute sopir disusun",
  design_gallery_ai_illustrate: "Ilustrasi AI galeri dibuat", design_gallery_ai_comment: "Komentar ilustrasi AI",
  design_gallery_ai_comment_delete: "Komentar ilustrasi AI dihapus", design_gallery_autotag: "Auto-tag AI galeri",
  integrations_update: "Integrasi AI diubah", integrations_gemini_test: "Uji koneksi Gemini",
  penyimpanan_foto_disimpan: "Pengaturan penyimpanan foto diubah", penyimpanan_foto_diuji: "Sambungan penyimpanan foto diuji",
  penyimpanan_foto_dihidupkan: "Penyimpanan foto di Cloudflare dihidupkan", penyimpanan_foto_dimatikan: "Penyimpanan foto di Cloudflare dimatikan",
  penyimpanan_foto_dipindahkan: "Foto lama dipindahkan ke Cloudflare", penyimpanan_foto_server_dikosongkan: "Salinan foto di server dikosongkan",
  document_generated: "Dokumen dihasilkan", journal_entry_created: "Jurnal dibuat", gl_posted: "Diposting ke GL",
  // UAT 24 Okt (audit UI tahap 2) — G0-16: kunci yang tampil di Jejak Audit dengan humanize Inggris
  // ("Reservation Expired", "Login") atau tak cocok dengan pola <sumber daya>_<kata kerja> di bawah.
  reservation_expired: "Reservasi kedaluwarsa", reservation_released: "Reservasi dilepas", reservation_created: "Reservasi dibuat",
  create: "Dibuat", update: "Diubah", delete: "Dihapus", activate: "Diaktifkan", import: "Impor data",
  earmark: "Stok ditandai untuk pesanan", unearmark: "Penandaan stok dilepas",
  "export.create": "Ekspor dibuat", "export.download": "Ekspor diunduh", "export.download_denied": "Unduhan ekspor ditolak",
  "esign.sign": "Dokumen ditandatangani", "delivery.whatsapp": "Dokumen dikirim lewat WhatsApp",
  "hr.payroll.run": "Penggajian dijalankan", "hr.payroll.run_post_gl": "Penggajian diposting ke GL",
  uang_dibatalkan: "Uang yang tercatat dibatalkan dari dokumennya", cash_advance_returned_in_full: "Uang muka kembali utuh", cash_count_repaid: "Kurang kas dibayar karyawan",
  "hr.payroll.run_pay": "Gaji dibayarkan", "hr.payroll.settings": "Pengaturan penggajian diubah",
  approval_matrix_approve: "Persetujuan diberikan", approval_matrix_reject: "Persetujuan ditolak",
  special_order_customer_acc: "Pelanggan ACC pesanan khusus", special_order_customer_revisi: "Pelanggan minta revisi pesanan khusus",
  special_order_price_locked: "Harga pesanan khusus dikunci", special_order_converted_to_so: "Pesanan khusus dijadikan SO",
  special_order_prepare_shipment: "Pesanan khusus disiapkan kirim", special_order_fulfillment_realize: "Pemenuhan pesanan khusus direalisasi",
  special_order_fulfillment_route: "Rute pemenuhan pesanan khusus ditetapkan", special_order_fulfillment_cancel: "Pemenuhan pesanan khusus dibatalkan",
  special_order_redesign: "Pesanan khusus didesain ulang",
  outbound_scan_pick: "Scan ambil barang keluar", outbound_dispatched: "Barang keluar diberangkatkan",
  inbound_scan_label: "Label penerimaan dicetak", grn_manual_entry: "Penerimaan dicatat manual",
  sample_cut: "Sample dipotong", cutting_handoff: "Hasil potong diserahkan", loading_check_override: "Cek muat dikecualikan",
  loading_check_read_excluded: "Bacaan cek muat dikeluarkan operator C5",   // DS-FR3 (ulasan akhir I2)
  rfid_simulated_tags: "Tag RFID simulasi dibuat", ai_tool_run_report: "Laporan alat AI dijalankan",
  catalogue_soft_changed: "Katalog diubah", sales_target_set: "Target penjualan ditetapkan",
  pr_realized_po: "PR direalisasi jadi PO", pr_realized_makloon: "PR direalisasi jadi makloon",
  so_rolls_released_partial: "Sebagian roll SO dilepas", so_line_reallocated: "Baris SO dialokasikan ulang",
  special_order_to_warehouse: "Barang pesanan khusus dilepas ke gudang", special_order_goods_reserved: "Barang pesanan khusus dipesan, menunggu syarat bayar",
  sample_forwarded_to_warehouse: "Sample diteruskan ke gudang", design_paper_check: "Cek kertas desain",
  design_paper_uncheck: "Cek kertas desain dibatalkan", design_submit: "Desain diajukan", design_submit_final: "Desain final diajukan",
  design_approve: "Desain di-ACC", design_start_review: "Review desain dimulai", design_hold: "Desain ditahan",
  design_release_hold: "Tahanan desain dilepas", sales_return_journey_scan: "Scan perjalanan retur",
  sales_return_complaint_set: "Keluhan retur dicatat", sales_return_logistics_set: "Logistik retur ditetapkan",
  sales_return_roll_decisions: "Keputusan per roll retur", sales_return_milestone: "Tahap retur dicatat",
  sales_return_shipment: "Pengiriman retur dicatat", sales_return_cutloss_recorded: "Potongan cacat retur dicatat",
  sales_return_cutloss_split: "Roll retur dipecah (potongan cacat)", sales_return_cutloss_return_sj: "SJ potongan baik retur dibuat",
  material_loss_recorded: "Susut bahan dicatat", material_loss_approved: "Susut bahan disetujui",
  role_access_updated: "Akses peran diubah", role_access_reset: "Akses peran diatur ulang", permissions_updated: "Matriks izin diubah",
  // PR-T6 — tiga aksi peran yang belum berlabel (Riwayat peran & jejak audit).
  custom_role_created: "Peran dibuat", custom_role_deleted: "Peran dihapus", role_users_moved: "Akun dipindahkan ke peran lain",
  so_approval_approved: "Persetujuan SO diberikan", so_approval_rejected: "Persetujuan SO ditolak",
  so_special_price_requested: "Harga khusus SO diajukan", entity_provisioned: "Badan usaha disiapkan",
  // KP-T1 — tindakan "Ubah status PKP" (bertanggal berlaku, beralasan).
  entity_tax_status_changed: "Status PKP diubah", entity_tax_status_scheduled: "Perubahan status PKP dijadwalkan",
  entity_tax_status_cancelled: "Jadwal status PKP dibatalkan",
  branding_identity_resolved: "Identitas kop PT diselesaikan",   // KP-T6
  entity_provisioning_retried: "Penyiapan PT diulang",   // KP-T2 — tombol "Ulangi penyiapan"
  etalase_bagian_dibuat: "Bagian sorotan etalase dibuat", etalase_bagian_diubah: "Bagian sorotan etalase diubah",   // G5-B
  etalase_bagian_dihapus: "Bagian sorotan etalase dihapus", etalase_urutan_diubah: "Urutan sorotan etalase diubah",
  etalase_barang_diatur: "Barang diatur di sorotan etalase",
  color_name_matched: "Nama warna barang dicocokkan ke Pustaka Warna", color_name_unmatched: "Padanan nama warna barang dilepas",
  ekatalog_dibuat: "E-katalog dibuat", ekatalog_diperbarui: "Isi e-katalog diperbarui", ekatalog_dicabut: "Tautan e-katalog dicabut",   // G8-A
  // Keputusan pemilik K-15 (26 Okt) — admin menutup buku walau saldo Suspense ≠ 0 (alasan wajib, baris audit terpisah).
  period_close_suspense_override: "Tutup buku menembus blokir Suspense",
};

const humanize = (key) => String(key || "").replace(/[_-]+/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
const _own = (map, k) => (Object.prototype.hasOwnProperty.call(map, k) ? map[k] : undefined);

// UAT 24 Okt (audit UI tahap 2) — G0-16: kunci audit berpola `<sumber daya>_<kata kerja>` dirakit dari dua peta ini
// ("reservation_expired" → "Reservasi kedaluwarsa", "bank_line_ignored" → "Baris mutasi bank diabaikan") supaya
// kunci baru tidak jatuh ke humanize Inggris. Kunci yang tidak cocok → "Aksi lain" (kode mentah hanya untuk tooltip).
const AUDIT_VERB = {
  created: "dibuat", create: "dibuat", updated: "diubah", update: "diubah", changed: "diubah", edited: "diubah",
  deleted: "dihapus", delete: "dihapus", removed: "dihapus", cancelled: "dibatalkan", cancel: "dibatalkan",
  rejected: "ditolak", reject: "ditolak", approved: "disetujui", approve: "disetujui", deactivated: "dinonaktifkan",
  activated: "diaktifkan", reactivated: "diaktifkan kembali", set: "ditetapkan", submitted: "diajukan", submit: "diajukan",
  added: "ditambahkan", decided: "diputuskan", requested: "diminta", released: "dilepas", completed: "diselesaikan",
  finished: "selesai", resolved: "diselesaikan", voided: "dianulir", started: "dimulai", run: "dijalankan",
  reopened: "dibuka kembali", issued: "diterbitkan", imported: "diimpor", reversed: "dibalik", reset: "diatur ulang",
  generated: "dihasilkan", assigned: "ditugaskan", verified: "diverifikasi", revoked: "dicabut", recorded: "dicatat",
  received: "diterima", posted: "diposting", matched: "dicocokkan", confirmed: "dikonfirmasi", uploaded: "diunggah",
  settled: "diselesaikan", sent: "dikirim", saved: "disimpan", reverted: "dikembalikan", printed: "dicetak", paid: "dibayar",
  closed: "ditutup", unlocked: "dibuka kuncinya", proposed: "diusulkan", expired: "kedaluwarsa", delivered: "diserahkan",
  inspected: "diinspeksi", transferred: "dipindahkan", replaced: "diganti", reminded: "diingatkan", split: "dipecah",
  merged: "digabung", disbursed: "dicairkan", escalated: "dieskalasi", shipped: "dikirim", archived: "diarsipkan",
  renamed: "diganti nama", corrected: "dikoreksi", overridden: "dikecualikan", override: "dikecualikan",
  applied: "diterapkan", converted: "dikonversi", awarded: "pemenang ditetapkan", quoted: "penawaran masuk",
  encoded: "dienkode", retired: "dipensiunkan", ignored: "diabaikan", unignored: "batal diabaikan", booked: "dibukukan",
  allocated: "dialokasikan", waived: "dibebaskan", adjusted: "disesuaikan", disposed: "dihapusbukukan",
  synced: "disinkronkan", repaid: "dilunasi", linked: "ditautkan", unlinked: "dilepas tautannya", scheduled: "dijadwalkan",
  disputed: "disengketakan", amended: "diamandemen", acknowledged: "ditandai sudah dilihat", seeded: "dibuat awal",
  dispatched: "diberangkatkan", reclosed: "ditutup kembali", rated: "dinilai", accrued: "diakru", opened: "dibuka",
  assessed: "dinilai", hold: "ditahan", undone: "dibatalkan", reconciled: "direkonsiliasi", depreciation: "disusutkan",
};
const AUDIT_RESOURCE = {
  ...MODULE_LABEL,
  reservation: "Reservasi", order: "Pesanan", sales_order: "Pesanan penjualan", design_request: "Permintaan desain",
  sales_return: "Retur penjualan", rnd_sample: "Sample R&D", price_approval: "Persetujuan harga", purchase_return: "Retur pembelian",
  contra_bon: "Kontrabon", vendor_bill: "Tagihan supplier", transfer: "Transfer gudang", settlement: "Pelunasan",
  rnd_spec: "Spesifikasi R&D", pr: "PR", po: "PO", finance_case: "Kasus keuangan", cycle_count: "Stock opname",
  cash_advance: "Kasbon", work_order: "Perintah kerja", user: "Pengguna", supplier_contract: "Kontrak supplier",
  repair_order: "Order perbaikan", payment_term: "Termin pembayaran", makloon_order: "Order makloon", lot: "Lot",
  landed_cost: "Landed cost", interco_transaction: "Transaksi antar-BU", inspection: "Inspeksi", hr_overtime: "Lembur",
  hr_leave: "Cuti", grn: "Penerimaan barang (GRN)", entity_price: "Harga per badan usaha", customer_price: "Harga pelanggan",
  warehouse_site: "Lokasi gudang", warehouse: "Gudang", vehicle_log: "Log kendaraan", vehicle: "Kendaraan",
  uom_rule: "Aturan konversi satuan", uom: "Satuan", template: "Template dokumen", tax_invoice: "Faktur pajak",
  supplier_price: "Harga supplier", supplier: "Supplier", sales_return_policy: "Kebijakan retur", rfid_device: "Perangkat RFID",
  recipe: "Resep proses", product_template: "Template produk", product_media: "Foto produk", product: "Produk",
  period_unlock: "Buka kunci periode", payment_plan: "Rencana pembayaran", ocr_sample: "Contoh OCR",
  makloon_claim: "Klaim makloon", makloon: "Makloon", logistics: "Pengiriman", lead: "Prospek", journal_entry: "Jurnal",
  internal_request: "Permintaan internal", interco_tax_invoice: "Faktur pajak antar-BU", interco_return: "Retur antar-BU",
  incentive_rate: "Tarif insentif", hr_shift: "Shift", hr_org_unit: "Unit organisasi", hr_kpi: "KPI karyawan",
  hr_geofence: "Geofence absensi", hr_employee: "Karyawan", hr_device: "Perangkat absensi", grn_line: "Baris GRN",
  grn_count: "Hitung GRN", gl_account: "Akun GL", fleet_vehicle: "Armada", fixed_asset: "Aset tetap",
  entity_master: "Master badan usaha", design_gallery: "Galeri desain", design_colorway: "Colorway desain",
  data_hygiene: "Kebersihan data", customer: "Pelanggan", color: "Warna", category: "Kategori", budget: "Anggaran",
  bom: "BOM", vendor_bill_payment: "Pembayaran tagihan supplier", variants: "Varian", stock_wip: "Stok WIP",
  stock_hold: "Tahanan stok", special_order: "Pesanan khusus", sample: "Sample", roll: "Roll", rfq: "RFQ",
  interco_settlement: "Pelunasan antar-BU", interco_loan: "Pinjaman antar-BU", mkt_post: "Posting pemasaran",
  mkt_campaign: "Kampanye pemasaran", mkt_template: "Template pemasaran", bank_line: "Baris mutasi bank",
  bank_rule: "Aturan bank", bank_account: "Rekening bank", bank_statement: "Mutasi bank", cash_transaction: "Transaksi kas",
  blanket_po: "Kontrak blanket", customer_feedback: "Umpan balik pelanggan", custom_role: "Peran kustom",
  config_value: "Nilai pengaturan", design_category: "Kategori desain", design_claim: "Klaim desain", design: "Desain",
  putaway_order: "Perintah simpan", putaway_exception: "Pengecualian simpan", outbound_tasks: "Tugas barang keluar",
  outbound_task: "Tugas barang keluar", inspection_hold: "Tahanan inspeksi", inspection_line: "Baris inspeksi",
  inspection_random_check: "Cek acak inspeksi", rfid_print_job: "Cetak tag RFID", rfid_verify: "Verifikasi RFID",
  material_loss: "Susut bahan", customer_address: "Alamat pelanggan", sales_target: "Target penjualan",
  role_access: "Akses peran", settings: "Pengaturan", scheduler: "Penjadwal", rnd_round: "Ronde R&D", rnd_product: "Produk R&D",
  rnd_division: "Divisi R&D", rnd_revalidation: "Validasi ulang R&D", rnd_labdip_batch: "Batch labdip",
  rnd_round_attachment: "Lampiran ronde R&D", sales_return_attachment: "Lampiran retur", price_approval_attachment: "Lampiran persetujuan harga",
  purchase_return_attachment: "Lampiran retur pembelian", interco_return_attachment: "Lampiran retur antar-BU",
  design_request_reference: "Referensi permintaan desain", design_request_design: "Desain permintaan",
  makloon_material: "Bahan makloon", loading_check: "Cek muat", roll_cut: "Potong roll", cycle_count_roll: "Roll stock opname",
  interco_warehouse_task: "Tugas gudang antar-BU", interco_return_task: "Tugas retur antar-BU", wms_task: "Tugas gudang",
  fulfillment: "Pemenuhan", gl_mapping: "Pemetaan akun GL", pph_record: "Catatan PPh", penalty: "Denda",
  pdf_template: "Template PDF", payment_variance: "Selisih bayar", input_tax: "PPN masukan", ic_elimination: "Eliminasi antar-BU",
  contra_bon_deduction: "Potongan kontrabon", hr_attendance: "Absensi", hr_visit: "Kunjungan", expense_category: "Kategori biaya",
  ar_receipt: "Penerimaan piutang", period: "Periode", entity: "Badan usaha", user_password: "Sandi pengguna",
  user_sessions: "Sesi pengguna", products: "Produk", warehouses: "Gudang", customers: "Pelanggan", amendment: "Amandemen",
  credit_override: "Override kredit", collection: "Penagihan", wizard_pr: "Wizard PR", wizard_interco: "Wizard antar-BU",
};

/** Nama isian profil kredit; dipakai layar kredit (`creditProfileUi`) dan riwayat perubahan. */
export const LABEL_KREDIT = {
  limit_mode: "Jenis plafon", credit_limit: "Plafon kredit", limit_valid_until: "Berlaku sampai",
  allowed_term_codes: "Termin yang diizinkan", default_term_code: "Termin bawaan",
  overdue_block_days: "Tahan pesanan bila telat lebih dari", credit_status: "Status kredit",
  block_reason: "Alasan blokir", penalty_rule: "Aturan denda", credit_group_id: "Kelompok kredit",
};
/** P1-E — nama isian di Riwayat perubahan (pelanggan, pemasok, produk, dan lain-lain) seperti yang tertulis di formulirnya. */
const LABEL_ISIAN = {
  ...LABEL_KREDIT, name: "Nama", code: "Kode", sku: "Kode barang", status: "Status", active: "Aktif", notes: "Catatan", note: "Catatan",
  reason: "Alasan", description: "Keterangan", address: "Alamat", addresses: "Alamat", city: "Kota", province: "Provinsi", phone: "Telepon",
  email: "Email", npwp: "NPWP", nik: "NIK", pic_name: "Nama PIC", contact_name: "Nama kontak", sales_id: "Sales", sales_name: "Sales",
  assigned_sales_id: "Sales", assigned_sales_name: "Sales", customer_type: "Jenis pelanggan", segment: "Kelompok pelanggan",
  payment_term: "Termin", payment_terms: "Termin", payment_term_code: "Termin", term_code: "Termin", term_days: "Lama termin (hari)",
  entity_id: "PT", price: "Harga", base_price: "Harga dasar", cost_price: "Harga pokok", unit: "Satuan", base_unit: "Satuan dasar",
  category: "Kategori", color: "Warna", color_id: "Warna", supplier_id: "Pemasok", warehouse_id: "Gudang", min_stock: "Stok paling sedikit",
  bank_name: "Bank", account_number: "Nomor rekening", bank_account_number: "Nomor rekening", account_holder: "Atas nama", bank_accounts: "Rekening bank",
  tax_status: "Status pajak", is_pkp: "PKP", valid_from: "Berlaku mulai", valid_until: "Berlaku sampai", is_blocked: "Diblokir",
  tags: "Tanda", role: "Peran", allowed_line_codes: "Lini yang boleh dilihat", portal_enabled: "Akses portal",
};
/** Isian yang belum punya nama → kata-katanya dipisah, bukan kode bergaris bawah. Bagian isian (`a.b`) dibaca per bagian. */
export const auditFieldLabel = (key) => String(key || "").split(".").map((k) => _own(LABEL_ISIAN, k) || k.replace(/[_-]+/g, " ").replace(/^./, (c) => c.toUpperCase())).join(", ");

/** Label aksi audit tanpa humanize Inggris: peta tetap → pola `<sumber daya>_<kata kerja>` → "Aksi lain". */
export function auditActionInfo(key) {
  const k = String(key || "");
  const fixed = _own(AUDIT_ACTION_LABEL, k);
  if (fixed) return { label: fixed, known: true, code: k };
  const m = /^(.+)_([a-z]+)$/.exec(k.toLowerCase());
  if (m) {
    const verb = _own(AUDIT_VERB, m[2]);
    const res = _own(AUDIT_RESOURCE, m[1]) || permissionResourceLabel(m[1]);   // PR-T5 — + kamus server
    if (verb && res) return { label: `${res} ${verb}`, known: true, code: k };
  }
  return { label: "Aksi lain", known: false, code: k };
}

/** PR-T5 — label sumber daya izin dari kamus server ("" bila tidak dikenal). */
export const permissionResourceLabel = (key) => _own(SERVER.resources, key) || "";
/** PR-T5 — label aksi izin dari kamus server; label khusus `<sumber daya>.<aksi>` didahulukan ("" bila tidak dikenal). */
export const permissionActionLabel = (act, resource) =>
  (resource ? _own(SERVER.actions, `${resource}.${act}`) : "") || _own(SERVER.actions, act) || "";
/** PR-T5 — label modul pemilik sumber daya izin (nama tombol di editor peran) ("" bila tidak dikenal). */
export const permissionModuleLabel = (resource) => _own(SERVER.modules, resource) || "";

export const moduleLabel = (key) => permissionResourceLabel(key) || _own(MODULE_LABEL, key) || humanize(key);
export const actionLabel = (key, resource) => permissionActionLabel(key, resource) || _own(ACTION_LABEL, key) || humanize(key);
/** UAT 24 Okt — G0-16: tidak lagi jatuh ke humanize Inggris ("Reservation Expired"); kunci tak dikenal → "Aksi lain".
 *  Pakai `auditActionInfo(key).known` untuk menampilkan kode mentah di tooltip. */
export const auditActionLabel = (key) => auditActionInfo(key).label;
export const isKnownAuditAction = (key) => auditActionInfo(key).known;
