# ENTITY REGISTRY — SSOT Map
## Kain Nusantara Platform

**WAJIB DIBACA SEBELUM MEMBUAT COLLECTION, SCHEMA, ATAU ENDPOINT BARU.**

File ini adalah satu-satunya sumber kebenaran untuk semua entitas bisnis.
Sebelum membuat apapun yang baru, tanya: **"Apakah ini sudah ada di sini?"**

**Update wajib setiap kali ada:**
- Collection baru ditambahkan
- Schema baru dibuat
- Endpoint baru untuk entitas yang sudah ada
- Component baru untuk entitas yang sudah ada

---

## 📋 QUICK LOOKUP TABLE

| Entitas | Collection | Router | Schema | Frontend Component |
|---|---|---|---|---|
| User | `users` | `routers/auth.py`, `routers/users.py` | `UserCreate` | `AdminView` (tab Users) |
| Session (Auth) | `sessions` | `routers/auth.py` | — | `LoginScreen` |
| Product | `products` | `routers/products.py` | `ProductPayload` | `ProductCard`, `AdminView` (tab Product) |
| **Registry Enum Domain** *(FASE A — KODE, bukan koleksi)* | `backend/domain_registry.py` | `routers/enums.py` (`GET /api/enums*`) | — | `hooks/useDomainEnums.js`, `DomainRegistryView` (Produk & Harga → Registry Domain) |
| **Riwayat & Override Grade Roll** *(FASE A · PS-09)* | `inventory_rolls.grade_history[]` | `routers/qc_inspection.py`, `services/grade_service.py` | `RollGradeOverrideIn` | `RollGradePanel` (Gudang → Inspeksi QC → tombol Grade) |
| Customer | `customers` | `routers/customers.py` | `CustomerCreate` | `CustomerPanel`, `AdminView` (tab Customer) |
| Warehouse | `warehouses` | `routers/warehouses.py` | `WarehousePayload` | `AdminView` (tab Warehouse) |
| UOM | `uoms` | `routers/uoms.py` | `UOMPayload` | `AdminView` (tab UOM) |
| Sales Order | `sales_orders` | `routers/sales_orders.py` | `SalesOrderCreate` | `SalesPortal`, `OrdersView`, `CartPanel` |
| Invoice | `invoices` | `routers/invoices.py` | `PaymentSimulationCreate` | `DocumentsView` |
| Inventory Balance | `inventory_balances` | `routers/inventory.py` | — | `InventoryStockView` |
| Inventory Roll *(IMPLEMENTED Fase 0.5)* | `inventory_rolls` | `routers/inventory.py`, `services/roll_service.py` | `RollPayload` | `InventoryStockView`, `SalesPortal` |
| Inventory Movement | `inventory_movements` | `routers/inventory.py`, `routers/movement_report.py` | — | `InventoryStockView` (tab Mutasi = `MovementReport`, Kartu Stok = `StockCardPanel`) |
| Barang Masuk Manual *(ADAPTASI P1a)* | `manual_receipts` | `routers/manual_receipt.py`, `services/manual_receipt_service.py` | `BmmIn`, `BatalIn` | (layar Operasi Gudang › Barang Masuk Manual — ADAPTASI Task 3) |
| Token impor Excel BMM *(BMM-IMPOR)* | `bmm_import_tokens` | `routers/manual_receipt_import.py`, `services/bmm_import_service.py` | `KonfirmasiIn` | (pop-up Impor Excel di daftar Barang Masuk Manual) |
| Barang Keluar Manual *(ADAPTASI P1b)* | `manual_issues` | `routers/manual_issue.py`, `services/manual_issue_service.py` (mesin posting bersama `services/doc_posting_claim.py`) | `BklIn`, `BatalIn` | (layar Operasi Gudang › Barang Keluar Manual — ADAPTASI Task 3) |
| WMS Task | `wms_tasks` | `routers/wms.py` | `WMSTaskCreate` | `ScannerTaskPanel` |
| Inbound Task | `wms_tasks` *(flow_type=inbound)* | `routers/inbound_receiving.py` | — | `InboundScanInterface` |
| Outbound Task | `wms_tasks` *(flow_type=outbound)* | `routers/outbound_picking.py` | — | `OutboundScanInterface` |
| Transfer | `warehouse_transfers` | `routers/transfers.py` | `TransferCreate` | `TransferManagement` |
| Cycle Count | `cycle_count_sessions` | `routers/cycle_count.py` | — | `CycleCount` |
| Purchase Order | `purchase_orders` | `routers/purchase_orders.py` | `PurchaseOrderCreate` | `PurchaseOrderManagement` |
| Makloon (Subkontraktor) | `makloons` | `routers/makloons.py` | `MakloonCreate` | `MakloonsView`, `Makloon360Panel` (Pembelian → Master Pembelian) |
| Resep Proses (Konversi) | `process_recipes` | `routers/process_recipes.py` | `ProcessRecipeCreate` | `ProcessRecipesView` (Pembelian → Master Pembelian) |
| Rute Produk (MP-T1) | `product_routes` | `routers/product_routes.py` | — (dict, divalidasi `product_route_service.validate`) | `FamilyRoutesTab` (Master Produk › induk › Rute) |
| Order Makloon (Subkontrak) | `makloon_orders` | `routers/makloon_orders.py`, `services/makloon_order_service.py` | — | `MakloonOrdersView`, `MakloonOrderCreateModal` (Pembelian → PO → tab Order Makloon) |
| Order Perbaikan / Celup Ulang | `repair_orders` | `routers/repair_orders.py`, `services/repair_order_service.py`, `services/repair_tagihan_service.py` (PP-17: `peringatan_mutu` list string, roll hasil yang tidak bisa pindah kode grade; P1-A: tagihan mitra; `service_bill_id`, `service_invoice_status`, `gl_status`; tagihannya `vendor_bills.repair_order_id`) | — | `RepairOrdersView`, `RepairOrderDetail`, `RepairBillSection` (Gudang → Operasi Gudang → tab Perbaikan) |
| Aturan Hasil Makloon (G5-D) | `makloon_yield_rules` | `routers/makloon_hasil.py`, `services/makloon_hasil_service.py` | `AturanIn` (router) | `MakloonYieldRulesView` (Pembelian → Master Pembelian → Aturan Hasil Makloon) |
| Daftar Kirim Bahan Makloon (GRG) | `makloon_issue_plans` | `routers/makloon_daftar_kirim.py`, `services/makloon_daftar_kirim.py`, `services/makloon_cek_muat.py`, `services/handheld_makloon.py` | model di router (`DaftarKirimIn`, `AlasanIn`, `SetujuiIn`, `KirimDaftarIn`) | `MkoDaftarKirimSlot`/`Panel`/`Modal` (kartu langkah Order Makloon); C5 jenis tugas `outbound_makloon` |
| Document Template | `document_templates` | `routers/documents.py` | `TemplatePayload` | `DocumentsView`, `AdminView` (tab Templates) |
| Generated Document | `generated_documents` | `routers/documents.py` | `DocumentGenerate` | `DocumentsView` |
| Permission Settings | `permission_settings` | `routers/admin.py` | `PermissionUpdate` | `AdminView` (tab Permissions) |
| Audit Log | `audit_logs` | `routers/audit.py` | — | `AdminView` (tab Audit) |
| Onboarding *(ditutup PP-02)* | `user_onboarding` | — (hanya dibaca `routers/auth.py` saat masuk) | — | — |
| KPI Design *(FASE H5)* | `hr_kpi` | `routers/hr_kpi.py` | `KpiInput`, `KpiUpdate` | `KpiView`, `MyKpiCard` (ESS) |
| Design Gallery *(FASE H5)* | `design_gallery` | `routers/design_gallery.py` | `GalleryInput`, `GalleryUpdate` | `DesignGalleryView` |
| AI Integrations *(FASE H5)* | `system_settings` *(scope=integrations)* | `routers/integrations.py` | `IntegrationsUpdate` | `IntegrationsPanel` (AdminView tab Integrasi AI) |
| Kebijakan Persetujuan *(KP-T4)* | `approval_policies` | `routers/approval_policies.py`, `services/approval_policy_service.py` (dipanggil semua pintu persetujuan), katalog `approval_kinds.py` | — | `ApprovalPoliciesView` (Pengaturan › Persetujuan › Aturan Persetujuan) |
| Penomoran Dokumen *(KP-T5)* | `doc_number_formats` (+ penghitung `number_sequences`) | `core_utils.next_doc_number` (satu-satunya pembuat nomor), `services/doc_numbering_service.py`, katalog `doc_number_kinds.py`, `routers/doc_numbering.py` | `DocNumberingPut`, `DocNumberingPreview` | `DocNumberingView` (Pengaturan › Dokumen & Cetak › Penomoran Dokumen) |
| Kode Produk Baru *(KODE, 22 Des)* | penghitung `number_sequences` (`entity_id`=PT, `doc_type`=`ARTIKEL:{KAT}{YY}`) + kode singkat `business_entities.kode_produk`, `product_categories.kode2`, `suppliers.kode_singkat`; Task 6: klaim kode pemasok `klaim_kode_pemasok` (satu kode per IDENTITAS pemasok, P-10/R-15), `makloons.supplier_id` (P-11/R-17); Task 7: mutasi `inventory_movements.movement_type = ganti_varian_grade`, penanda `inventory_rolls.ganti_varian_op` | `services/kode_produk_service.py` (satu pintu kode artikel/varian, pengurai, penyamaran, kunci kode singkat `info_kunci`/`kunci_bila_dipakai`; Task 6: `identitas_pemasok`, `klaim_kode_pemasok`, `siapkan/rampungkan/batalkan_kode_pemasok`, `pemasok_mitra_makloon`, `peringatan_makloon`, `migrasi_kode_pemasok_grup`), `services/kode_migrasi_service.py` (alat ganti kode; Task 6: satu wakil per identitas, lewati induk/produk nonaktif P-9 → ringkasan `nonaktif_dilewati`, `varian_nonaktif_dilewati`; usulan pemasok dari order makloon terakhir), `routers/suppliers.py` (`GET /suppliers?per_identitas=true&pt=`), `routers/makloons.py` (tautan pemasok), `routers/makloon_orders.py` (`peringatan`); Task 7: `services/grade_variant_service.py` (ganti grade roll = PINDAH VARIAN grade, P-12; dipanggil `grade_service.set_roll_grade`, `roll_correction_service`, `bs_regrade`, `qc_service`, `qc_inspection_service`, retur, BMM, GRN, terima makloon langkah terakhir), `rfid_label_template.grade_tampil` (label tanpa "Grade …" bila kode membawanya, P-13; kode format baru tanpa kode lama & tanpa teks asal, `TEMPLATE_VERSION` 7); Task 8: `rfid_print_service.replace_tags` (ganti tag massal = satu job), `rfid_print_plan.retag_candidates`/`preview_retag`/`cetak_ulang_kode`, `routers/rfid_printers.py` (`/rfid/rolls/replace-tag` + `/preview`), `routers/rfid.py` (`/rfid/retag-candidates`), `handheld_tasks._list_print` (tugas C5 bertag mati hilang) | — | Layar (Task 3): Profil PT, Master Kategori, Master Pemasok (isian kode singkat + kunci), formulir Induk Artikel (`features/catalog/FamilyForm.jsx`, pratinjau `kode-pratinjau`, `kodeProduk.js`), generator varian, pemilih produk (kode lama), layar ACC R&D (`features/rnd/KodeSkuAcc.jsx`, `kode_sku` di spesifikasi / master_data sample / antrean Persetujuan Saya). Task 6: Master Pemasok baris grup (formulir kode singkat saja, `SuppliersView.jsx`), pemilih pemasok induk per identitas (`FamilyForm.jsx`, `kodeApi.pemasokPerIdentitas`), Mitra Makloon "Pemasok untuk kode produk" (`MakloonFormModal.jsx`, baris `makloon-pemasok-<id>` di `MakloonsView.jsx`). Task 7: `RollCorrectionDialog.jsx` & `RollGradePanel.jsx` (pesan pindah varian), Laporan Mutasi kolom "Ganti varian" (`MovementReport.jsx`, `StockCardPanel.jsx`), label QR peramban `utils/rollLabels.js` (`gradeTertulis`). Task 8: Tag RFID › "Ganti Tag (EPC baru)" (`features/rfid/RetagRollsPanel.jsx`), tombol massal "Ganti tag (EPC baru)" di Cetak & Verifikasi (`RfidPrintVerifyPanel.jsx`), `PrintRfidDialog.jsx` `mode="retag"`; C5 0.5.1-lab teks Cetak ulang = tag (EPC) baru |
| Usulan Jurnal Manual *(KF-T6)* | `journal_proposals` | `routers/gl.py` (`POST /gl/journal` → 202, `/gl/journal-proposals*`), `services/journal_proposal_service.py` | `JournalEntryCreate`, `ProposalReject` | `JournalProposalsPanel` (Buku Besar › Jurnal › Menunggu persetujuan) |
| Cara Bayar *(PM-T1)* | `payment_methods` (master berlapis `payment-methods`) | `routers/payment_methods.py` (`GET /api/payment-methods`), `routers/entity_masters.py` (kelola, `cash.configure`), `services/payment_method_service.py` (`normalize`, `get`, `active_for`, `is_cash` — dipanggil kwitansi, bayar hutang, kontrabon, biaya masuk, uang muka, denda, selisih bayar, antar-PT) | — | `config/paymentMethods.js` (`usePaymentMethods`), `EntityMastersView` (Pengaturan › Keuangan & Pajak › Master per Badan Usaha) |
| Kode Bayar & Instruksi Bayar *(PM-T2)* | `payment_codes` (+ field pesanan `payment_method_code`, `receiving_account_id`, `receiving_account`, `payment_code`; `payment_plans.lines[].pay_code`) | `services/payment_code_service.py` (`resolve_destination` dipanggil `create_order` & override SO; `ensure_for_order` dari `confirm_core`; `ensure_for_line` untuk jadwal tagihan CR-T2; `find_in_text` untuk PM-T3; `instruction`), `routers/payment_methods.py` (`GET /api/sales-orders/{id}/payment-instruction`), `services/pdf_resolvers.py` (blok "Instruksi Pembayaran" Konfirmasi Pesanan & Faktur) | `SalesOrderCreate`, `SoOverrideIn` | `CheckoutPaymentDestination` (checkout desktop & HP), `OrderPaymentInstructionCard` (detail pesanan), `SalesOrderOverrideDialog` |
| Perubahan Rekening *(PM-T1)* | `bank_account_changes` | `routers/bank.py` (`POST/PATCH /bank-accounts` → 202 bila dua orang, `GET /bank-account-changes`, `POST …/{id}/decision`), `services/bank_account_change_service.py` | `BankAccountCreate`, `BankAccountUpdate`, `BankAccountChangeDecision` | `BankAccountChangesPanel`, `BankAccountForm` (Keuangan › Kas & Bank › Rekening & Saldo) |
| Pindah Saldo Kas per Rekening *(Kas & Bank 1, Tugas 3)* | `cash_account_cutovers` | `routers/cash_account_cutover.py` (`GET /kas-per-rekening/usulan`, `GET /kas-per-rekening/{entity_id}/pratinjau`, `POST …/{entity_id}/siapkan`, `POST /kas-per-rekening/usulan/{id}/setujui`, `…/tolak` — `accounting.manage`), `services/cash_account_cutover_service.py` | `PindahSaldoSiapkan`, `PindahSaldoSetujui`, `PindahSaldoTolak` | (layar Kas & Bank › Akun per rekening — Tugas 6) |
| Pindah Dana *(Kas & Bank 1, Tugas 4)* | `fund_transfers` (+ kas `cash_transactions` ber-`ref_type: fund_transfer`, `seq` kirim/biaya/terima) | `routers/fund_transfers.py` (`GET/POST /fund-transfers`, `GET /fund-transfers/{id}`, `POST …/{id}/receive` — `cash.create`, `…/approve` — `cash.approve`, `…/cancel` — `cash.delete`), `services/fund_transfer_service.py` (`buat`, `setujui`, `terima`, `batal`, `lanjut_batal`, `daftar`, `rincian`, `dalam_perjalanan` — butir tutup buku) | `FundTransferCreate`, `FundTransferReceive`, `FundTransferCancel` | (layar Kas & Bank › Pindah Dana — Tugas 6) |
| Pengajuan Kas Keluar Manual *(Kas & Bank 2, C6)* | `cash_out_requests` (+ kas `cash_transactions` ber-`ref_type: manual`, `ref_id` = id pengajuan, terbit saat disetujui) | `routers/cash.py` (`POST /cash-transactions` → 202 `{request}` bila kas keluar di atas batas `kontrol.kas_keluar_manual`), `routers/cash_out_requests.py` (`GET /cash-out-requests`, `GET /cash-out-requests/batas`, `GET /cash-out-requests/{id}` — `cash.view`, `POST …/{id}/approve` & `…/reject` — `cash.approve` + Aturan Persetujuan `cash_out_request`, `…/cancel` — pengaju `cash.create` atau `cash.delete`), `services/cash_out_request_service.py` (`ajukan`, `kiriman_ulang`, `setujui`, `tolak`, `batal`, `daftar`, `rincian`, `batas_pt`) | `CashTransactionCreate`, `CashOutRequestReject`, `CashOutRequestCancel` | `features/purchasing/CashManagementView.jsx` (form: catatan + "Ajukan"), `features/finance/cashout/CashOutPendingSection.jsx` (bagian Menunggu persetujuan), pratinjau `documents/preview/bodies/CashOutRequestPreview.jsx` |
| Opname Kas *(Kas & Bank 3, C3)* | `cash_counts` (+ kas `cash_transactions` ber-`ref_type: cash_count`, `ref_id` = id opname, terbit saat selisih disetujui) | `routers/cash_counts.py` (`GET /cash-counts`, `GET /cash-counts/karyawan`, `GET /cash-counts/{id}` — `cash.view`, `POST /cash-counts` — `cash.create`, `POST …/{id}/approve` · `…/reject` · `…/batal` — `cash.approve` + Aturan Persetujuan `cash_count`), `services/cash_count_service.py` (`buat`, `setujui`, `tolak`, `batal`, `daftar`, `rincian`, `karyawan`, `jatuh_tempo`, `ensure_aktif_sejak`) | `CashCountCreate`, `CashCountPecahan`, `CashCountApprove`, `CashCountReject`, `CashCountCancel` | `features/finance/cashcount/CashCountsView.jsx` (tab tersembunyi Kas & Bank › Opname Kas), `CashCountForm`, `CashCountApproveModal`, `OpnameKartuAksi` (aksi Opname di kartu rekening), pratinjau `documents/preview/bodies/CashCountPreview.jsx` |
| Dana Tetap Kas Kecil & Isi Ulang *(Kas & Bank 3, C2)* | bidang `bank_accounts.dana_tetap` / `location_id` (rekening kas kecil); isi ulang = `fund_transfers` ber-`jenis: isi_ulang_kas_kecil` + potret posisi; kunci `petty_float_locks` | `routers/petty_float.py` (`GET /kas-kecil/dana-tetap`, `GET /kas-kecil/dana-tetap/{account_id}` — `cash.view`, `POST …/{account_id}/isi-ulang` — `cash.create`), `services/petty_float_service.py` (`posisi`, `daftar`, `isi_ulang`) | `IsiUlangKasKecil` (`sumber_account_id`, `catatan`, `tanggal`, `nominal_dilihat`; `nominal` dari klien ditolak) | `features/pettycash/DanaTetapView.jsx` (Kas Kecil › chip Dana tetap), `IsiUlangModal.jsx`, aksi Isi ulang di kartu rekening |
| Jadwal Tagihan & Saldo Piutang *(CR-T2)* | `payment_plans` (`origin: term` = jadwal tagihan mesin per surat jalan / uang muka / nota debit; `manual` = rencana cicilan), `customer_balances` (saldo turunan per pelanggan × PT) | `services/billing_schedule_service.py` (kait `on_order_confirmed` dari `confirm_core`, `on_shipment_posted` sesudah jurnal surat jalan, `on_order_changed` dari `so_transition` status mati, `on_debit_note`; `open_lines` = satu-satunya pembaca jatuh tempo), `services/customer_balance_service.py` (`compute`, `refresh`, `get`, `rebuild_all`, `job_refresh_overdue`), `routers/customer_balances.py` (`GET /customers/{id}/billing-schedule`, `GET /customers/{id}/balance`, `POST /ar/balances/rebuild`), `scripts/build_billing_schedule.py` | — | `ARAgingDetail` (rincian pelanggan: baris jadwal tersimpan) |
| Proses Terhenti *(G7-T)* | `niat_transaksi` (satu baris per dokumen yang sedang lahir: `jenis`, `doc_id`, `isi` permintaan pertama, `langkah` yang sudah jalan, `kunci` kirim ulang, `gl_status` pending → posted / failed / not_required); perbuatan pada dokumen yang sudah ada menyimpan niatnya di `saga_lock.niat` + `saga_lock.langkah`; potongan roll yang belum lahir di `inventory_rolls.belah_tertunda[]`; langkah titipan pelanggan yang sudah jalan di `customers.titipan_langkah[]` | `services/niat.py` (`mulai`, `catat`, `tutup`, `lanjutkan`, `sapu`), `routers/saga_locks.py` (`POST /saga-locks/{collection}/{doc_id}/resume`), `routers/posting_failures.py` (jenis `niat_transaksi` dan jenis "… Terhenti") | — | `PostingFailuresView`, `SagaLocksPanel` (tombol Lanjutkan) |
| Barang bawaan ke Transit *(ALUR-KIRIM)* | `warehouse_transfers` ber-`jenis: "bawa_transit"` (`sales_order_id`, `rencana_id`; tidak tampil di Pindah Gudang), niat `bawa_transit` dan `kembali_bawaan`; `wms_tasks.asal_bawaan[]` = gudang asal tugas yang lahir di Transit; `sales_orders.allocations[].bawaan`; `warehouses.jalur_kirim` ("" otomatis, `transit`, `langsung`) dan `gudang_transit_id` | `services/bawa_transit.py`, `services/picking_list.py` (tidak menyimpan), `services/siap_dimuat.py` (tidak menyimpan), `services/jalur_kirim.py`, `routers/alur_kirim.py` | — | Picking list, Bawaan, Siap dimuat |
| Pindah Gudang *(PINDAH-1)* | niat `buat_pindah` di `niat_transaksi` (`isi.bagian[].{id, kode, pt, items}`), niat `lepas_tertahan`, kunci `transfer_return`; `warehouse_transfers.roll_lepas[]` (roll yang keluar dari dokumen saat dikirim beserta sebabnya) | `services/pindah_gudang.py` (`buat`, `lanjutkan_buat`, `batalkan_buat`, `pastikan_berisi`, `isi_berangkat`, `cari_tertahan`, `lepas_tertahan`), `routers/transfers.py` | — | `TransferManagement`, HP `gudang/Transfer` |
| Rencana Pemenuhan *(28 Des 2026)* | niat `rencana_pemenuhan` di `niat_transaksi`; `internal_requests.rencana_ref`, `purchase_requisitions.rencana_ref` (penanda rencana yang melahirkannya), `sales_orders.fulfillment_decisions[].rencana_id`, `doc_amendments.penanda`, `interco_transactions.kunci_kirim` (kiriman yang melahirkannya) | `services/fulfillment_plan_service.py` (`decide_plan`, `lanjutkan`), `routers/work_desks.py` | — | `FulfillmentDecisionDialog` |
| Ongkir & Barang Retur di Truk *(G4-B)* | niat `ongkir_retur` dan `jemput_retur` di `niat_transaksi`; `sales_returns.logistics_costs.{tinjau, dibatalkan}` (ongkir retur yang ditolak: periksa / sudah dibatalkan); surat jalan kembali = `shipments.kind: return_back` | `services/ongkir_retur_niat.py`, `services/jemput_niat.py`, `routers/sales_returns_qc2.py` (`POST /sales-returns/{id}/kembalikan`), `routers/logistik_rencana.py` (`POST /logistics/perjalanan/{pid}/jemput/{rid}/kembalikan`) | — | `KembalikanRetur`, `JemputSopir`, `ReturnLogisticsPanel` |
| Buku Titipan Pelanggan per PT *(G5-A T1, keputusan M1)* | bidang `customers.titipan_per_pt.{PT}` (titipan per PT), `customers.titipan_rev` (versi tulis bersyarat), `customers.deposit_balance` (jumlah semua PT — cermin), `customers.titipan_pemetaan[]` (jejak skrip pemetaan titipan lama); titipan lama = `deposit_balance − Σ titipan_per_pt` dibaca milik PT pemilik data. G5-A R2 — dua ember: `customers.titipan_menunggu.{PT}.{id kwitansi asal}` = `{nominal, sebab, sejak, nomor, sumber}` (titipan dari uang belum pasti), siap = jumlah PT − Σ menunggu efektif; `ar_receipts.titipan_dilepas` (nominal yang dilepas peristiwa kepastian) dan `ar_receipts.titipan_kunci_ulang` (`{diminta, dikunci, kurang}` saat tautan mutasi dilepas) | `services/customer_deposit_service.py` (`saldo_dari`, `per_pt_dari`, `ubah` — satu pintu tulis; dipanggil `ar_receipt_service._adjust_deposit`), `routers/ar_receipts.py` (`GET /ar-receipts/deposit?entity_id`), `backend/scripts/titipan_per_pt.py` (`--cek` bawaan / `--apply --sidik` / `--undo`, H3) | — | `ReceivePaymentModal` (Pakai titipan PT kwitansi), `CustomerPaymentsSection` (titipan per PT) |
| Profil Kredit Pelanggan *(CR-T1)* | `customer_credit_profiles` (satu per pelanggan × PT pesanan), `credit_profile_requests` | `routers/credit_profiles.py` (`GET /customers/{id}/credit-profile`, `POST /customers/{id}/credit-profile-requests`, `GET /credit-profile-requests`, `POST …/{id}/decision`, `POST …/{id}/cancel`), `services/credit_profile_service.py` (`effective`, `status_from` — dipakai `customer_service.compute_customer_credit`, `ar_aging_service`) | `CreditProfileRequestCreate`, `CreditProfileDecision`, `CreditProfileCancel` | `CustomerCreditTab` + `CreditProfileRequestModal` (kartu pelanggan › Kredit), `CreditProfileRequestsPanel` (Keuangan › Piutang › Kredit & Plafon) |
| Meja Insentif — data dasar *(KM-T1)* | `sales_targets` (kunci baru PT × sales × jenis periode × periode), `incentive_components`, `incentive_definitions`, `fact_shipment_sales`, `fact_collections` (turunan) | `routers/incentive.py` (`GET/PUT /api/incentive/targets`, `POST …/targets/copy`, `GET/POST/PATCH /api/incentive/components`, `GET …/definitions/current`, `GET …/reconciliation`, `POST …/facts/rebuild`; KM-T2 hanya baca: `GET …/achievement`, `GET …/achievement/sources`, `GET …/achievement/export`), `services/incentive_targets.py`, `incentive_periods.py`, `incentive_definitions.py`, `incentive_facts.py`, `incentive_achievement.py` (KM-T2) | `IncentiveTargetSave`, `IncentiveTargetCopy`, `IncentiveComponentCreate`, `IncentiveComponentUpdate`, `IncentiveFactRebuild` (`schemas_incentive.py`) | `IncentiveSetupView` (SDM › Kinerja & Insentif › Target & Aturan), `CapaianView` + `CapaianSourcesPanel` (… › Capaian, KM-T2) |
| Meja Insentif — Lembar Insentif *(KM-T3)* | `incentive_sheets` (dokumen keputusan per PT per periode bayar; baris + potret angka dasar) | `routers/incentive.py` (`GET/POST /api/incentive/sheets`, `GET …/sheets/options`, `GET …/sheets/adjustable-lines`, `GET …/sheets/{id}` (+ `drift`), `POST/PATCH/DELETE …/{id}/lines[/{line_id}]`, `POST …/{id}/refresh · submit · approve · return · cancel`, `GET …/{id}/export`), `services/incentive_sheet_service.py` | `IncentiveSheetCreate`, `IncentiveSheetLineRef`, `IncentiveSheetLineAdd`, `IncentiveSheetLinePatch`, `IncentiveSheetApprove`, `IncentiveSheetCorrection`, `IncentiveSheetReason` (`schemas_incentive.py`) | `IncentiveSheetsView` + `IncentiveSheetDetail` (SDM › Kinerja & Insentif › Lembar Insentif); tombol "Buat lembar insentif dari tampilan ini" di `CapaianView` |
| Lembar Insentif → gaji & buku besar; tagihan insentif antar-PT *(KM-T4)* | `incentive_sheets` (+ `payroll_linked`, `gl_status`, `journal_entry_id`, `journal_date`, status `approving`; baris `employee_id`, `pay_entity_id`, `input_key`, `paid_run_id`), `hr_pay_inputs` (sumber `incentive_sheet`), `hr_pay_components` (`INSENTIF`), `interco_charges` | `routers/incentive.py` (`POST …/sheets/{id}/approve` bercabang menurut `hr.payroll_commission_mode`; `GET /api/incentive/switch-readiness`), `routers/interco_charges.py` (`GET /api/interco/charges[/{id}]`, `POST …/{id}/settle`), `services/incentive_payroll.py`, `services/interco_charge_service.py`, `services/hr_payroll_service.py` (`commission_mode`, `post_run_gl`, `void_run`) | `ChargeSettleInput` (`routers/interco_charges.py`) | `IncentiveSheetDetail` (lencana jurnal, "Dibayar lewat …", pita PT belum dialihkan); kartu Kesiapan di `IncentiveSetupView`; `IntercoChargesPanel` (Antar-PT › Pinjaman Antar-PT); tarif komisi tanpa Satuan |
| Kartu "Capaian & Insentif Saya"; layar insentif lama dicabut *(KM-T5)* | — (tanpa koleksi/field baru; membaca `fact_*`, `sales_targets`, `incentive_sheets`; `incentive_rates` & `sales_incentives` tetap untuk PT bermode komisi otomatis) | `routers/incentive.py` (`GET /api/incentive/me` — login, milik sendiri; `GET …/targets` + `commission_mode(s)`), `services/incentive_me.py`; `routers/home.py` (`/api/home/sales` + `incentive_mode`, `/api/home/admin` + `incentive_payout_label`); `routers/crm.py` (`/api/sales-users` & papan peringkat dari `sales_roster`; `/api/sales/commission[-history]` 409 di PT `sheet`/`off`; `GET /api/sales/incentive/gl-status` + `mode`, `estimate`; **`GET`/`POST /api/sales-targets` dihapus**) | — | `MyIncentiveCard` (Beranda Sales, Profil Saya, HP Target & Insentif, HP Beranda PT Lembar Insentif); bagian "Komisi otomatis (cara lama)" di `IncentiveSetupView` (`LegacyRatesEditor`, `LegacySchemeEditor`) — KA-9: dipindah ke tab Skema & Tarif (`IncentiveSchemeView`), `LegacyRatesEditor` dihapus; `SalesForceDashboard`, `IncentiveSchemeEditor`, `IncentiveRatesEditor` dihapus |
| Komisi per artikel + tab Skema & Tarif *(KA-1…KA-10)* | `incentive_rates` (+ `template_id`, `product_id`, `rate_key`, `target_name`, `target_code`, `price_bands`, `price_source_rules`; indeks `uq_incentive_rate_key`), `commission_period_rules` (baru, potret aturan bulan saat akrual; indeks `uq_commission_period`), `sales_orders.items[].commission_rule` (potret aturan baris); kunci `commission.price_basis`/`price_bands`/`price_source_rules`/`achievement_multiplier`/`achievement_basis`/`achievement_tiers`; pilihan `hr.payroll_commission_mode` = `auto_and_sheet` | `routers/incentive_rates.py` (`GET …/categories`, `…/articles`, `…/articles/{template_id}/variants`, `POST …/bulk`, `GET …/export`, `POST …/import/preview`, `…/import/apply`, `…/simulate`; POST/PATCH tarif + isian artikel/varian), `services/commission_rules.py` (tarif, potret, pengali harga, hitung baris, pengali capaian, `bekukan_periode`), `services/commission_rate_service.py` (pohon, ubah banyak, Excel), `services/sales_force_service.py` (`_compute_commission_per_sku` membaca potret, `simulate_commission`), `routers/sales_orders.py:create_order` (`potret_pesanan`), `bootstrap.py` (`backfill_incentive_rate_key`, `backfill_so_line_commission_rule`), `gl_service.post_incentive_accrual` (beku sesudah jurnal), `services/incentive_payroll.py` (`MODE_BOTH`, `akru`, `lembar_ke_gaji`), `services/incentive_me.py` (rincian daftar putih) | `RatePayload`, `GenericPatch`, `BulkPayload`, `ImportApplyPayload`, `SimulatePayload` | `IncentiveSchemeView` (SDM › Kinerja & Insentif › Skema & Tarif: `SchemeSourcePicker`, `ArticleRatesTable`, `RateFormModal`, `RatesExcelImport`, `GroupRatesList`, `KartuAkrual`, `SchemeSimulation`); rincian faktor di `MyIncentiveCard` & `SalesHome` |
| Titipan Tunai Sales & Setoran *(PM-T4)* | `cash_holdings` (satu per kwitansi tunai yang menjadi titipan, nomor `TTP-`), `cash_deposits` (setoran, nomor `STT-`) (+ field `ar_receipts.cash_holding_id`) | `routers/cash_holdings.py` (`GET /api/cash-holdings`, `GET /api/cash-holdings/me/summary`, `GET/POST /api/cash-deposits`, `POST …/{id}/receive` · `/reject` · `/cancel`), `services/cash_holding_service.py` (`mode_tunai`, `periksa_batas`, `buat_titipan` dipanggil `ar_receipt_service.create_receipt`; `terima_setoran` → `cash_ledger.create_cash(ref_type="cash_deposit")`; `rekonsiliasi` = INV-TTP-01), `gl_service.post_cash_holding` / `reverse_cash_holding` | `DepositIn`, `ReceiveIn`, `ReasonIn` | `CashHoldingsView` (Keuangan › Kas & Bank › Titipan Sales), `MobileCashHoldingCard` (Beranda HP sales "Titipan Saya"), `ARReceiptModal` (teks bantu tunai) |
| Kartu Tindakan Asisten *(AG-T1, AG-T3, AG-T5)* | `ai_action_proposals` | `routers/ai_assist.py` (`GET /api/ai/actions?box=`, `GET /api/ai/actions/{id}`, `POST …/{id}/confirm`, `POST …/{id}/dismiss`, `POST …/{id}/second` — orang kedua AG-T5), `services/ai_actions.py` (jenis lama, alat `propose_action`), `services/ai_cards.py` (golongan A/B/C, alat `prepare_action`, `POST /api/ai/tools/prepare_action`), `services/ai_card_rules.py` (daftar larangan) | — | `TanyaActionCard` (percakapan & tab), `TanyaActions` (Tanya KN › Tindakan) |
| Templat Berulang *(G6-A, VB-3)* | `recurring_templates` (templat tagihan biaya & jurnal berulang per PT; id `rtpl_…`) (+ field draf `recurring_template_id`, `recurring_key`, `recurring_name`, `period`, `nominal_mode`, `dipindah_dari` di `vendor_bills` & `journal_proposals`; `journal_proposals.status = draft`, `editors`, `riwayat`) | `routers/recurring_templates.py` (`/api/recurring-bills*` izin `expense_bill.*`, `/api/recurring-journals*` izin `accounting.*`), `services/recurring_template_service.py` (templat, job `recurring_drafts` 06:40, pengingat akhir templat), `expense_bill_service.terbit_dari_templat`, `journal_proposal_service.draf_dari_templat`/`ubah_draf`; `PATCH /api/gl/journal-proposals/{id}` | `TemplatIn`, `AlasanIn` | `RecurringTemplatesView` (Hutang › Tagihan Berulang; Buku Besar › Jurnal Berulang), `RecurringTemplateModal`, `JournalDraftModal` |
| Kotak Kerja *(G4-E, G8-B)* | `todo_tasks` (tugas manual, berulang, dan otomatis per PT; id `tdo_…`), `todo_templates` (templat; `tdt_…`), `kerja_pesan` (obrolan dokumen/tugas/kanal; `kps_…`), `kerja_kanal` (`kkn_…`), `kerja_baca` | `routers/todo.py` (`/api/todo/*`, izin `task.*`), `routers/kerja.py` (`/api/kerja/*`: kotak, obrolan, berkas, kanal, asisten), `services/kotak_kerja_service.py` (daftar gabungan), `todo_service.py`, `todo_berulang_service.py`, `tugas_otomatis.py` (aturan `tugas.aturan_otomatis`, job `tugas_otomatis`), `obrolan_service.py`, `kanal_service.py`, `asisten_kerja.py`, `dokumen_kerja.py` (pagar dokumen untuk orang lain) | model di router | `features/kerja/KotakKerjaView` (menu Kotak Kerja; `todo-tasks` = alias), `Obrolan` (jendela tugas, Jejak Dokumen, kanal) |
| Penjualan Saya *(G4-E, N2-b)* | — (membaca `sales_orders`, `sales_returns`, daftar tagih; tanpa koleksi baru) | `routers/penjualan_saya.py` (`/api/penjualan-saya/{ringkasan,pesanan,retur,outstanding}`), `services/penjualan_saya_service.py` (kelompok status kerja; kepemilikan = `sales_ownership.owner_clause`, outstanding = `customer_service.collection_worklist`) | — | `PenjualanSayaView` (tab Pesanan › Penjualan Saya) |
| E-katalog untuk pelanggan *(G8-A)* | `ekatalog` (katalog milik satu PT & satu pemilik; id `ekt_…`, `token` acak, `publik` = potret untuk umum), `ekatalog_kunjungan` (jejak dibuka per katalog × pengunjung) | `routers/ekatalog.py` (`/api/ekatalog*`, izin `ekatalog.view/create/update`), `routers/ekatalog_publik.py` (`/api/katalog/{token}`, `…/foto/{kunci}`, `…/jejak` — tanpa akun, berbatas laju), `services/ekatalog_service.py`, `ekatalog_barang.py` (barang yang boleh ditawarkan & penyusun potret), `ekatalog_publik.py`, `ekatalog_halaman.py`, `ekatalog_pdf.py` | model di router (`KatalogIn`, `BarangIn`) | `EkatalogView` (tab Pelanggan › E-katalog; aplikasi HP sales › E-katalog) |
| Sorotan etalase *(G5-B)* | `etalase_bagian` (bagian sorotan bernama per PT: urutan, masa tampil, daftar barang; id `etl_…`) | `routers/etalase.py` (`/api/etalase/*`, izin `etalase.view/update`), `routers/pos.py` (`GET /api/pos/sections`), `services/etalase_service.py`, `pos_recommendation_service.py` (isi kartu & Terlaris) | model di router | `EtalaseView` (menu Penjualan › Sorotan Etalase), `PosHighlightStrips` (deretan di kasir & katalog HP) |
| Kunjungan & prospek sales *(G6-D gelombang besar)* | `visit_plans` (satu rencana = satu toko/prospek pada satu hari; id `vpl_…`), `hr_visits` (+ `user_id`, `lead_id`, `purpose`, `plan_id`, `check_in/out.{distance_m,far,limit_m}`, `photos[]`, `links[]`, `follow_up_date/_note`), `crm_interactions` (sumber tunggal tindak lanjut bertanggal), `crm_leads` (+ `stage_history[]`, `lost_reason`, `lost_note`) | `routers/visit_plans.py` (`/api/visit-plans*`, `/api/sales-visits*`, `/api/follow-ups*`; izin `customer.view/update` + cakupan data), `routers/hr_tracking.py` (`/api/hr/visits/*`: masuk, keluar, foto, dokumen), `routers/crm_omnichannel.py`, `services/kunjungan_service.py`, `services/kunjungan_rencana.py`, `services/kunjungan_usulan.py`, `services/tindak_lanjut.py` (job `sales_followup_reminder`) | model di router / `schemas_hr_tracking.py` | `VisitsView` (Kunjungan Sales), `LeadsPipeline` (CRM › Prospek), HP sales: Kunjungan, Prospek |
| Setor Pajak *(G1-B, TAX-S)* | `tax_remittances` (nomor `STP-` per PT; kas keluar `ref_type: tax_remittance`) | `routers/tax_remittances.py` (`/api/tax/remittances*`, izin `tax_remittance.*`), `services/tax_remittance_service.py` | model di router (`SetorPajakInput`, `SetorPajakUbah`, `AlasanInput`) | `TaxCenterView` tab Setor pajak |
| Kunci Masa Pajak *(PK-40)* | `tax_period_locks` | `routers/tax_center.py` (`/api/tax/periods*`), `services/tax_center_service.py` (`assert_masa_terbuka` dipanggil layanan faktur & PPh) | `TaxPeriodLockInput`, `TaxPeriodUnlockInput` | `TaxCenterView` (Akuntansi & Pajak › Pusat Pajak) |
| Uang Muka Pemasok *(G5-B: E7, VB-4, O9-3)* | `supplier_prepayments` (nomor `UMP-` per PT; kas keluar `ref_type: supplier_prepayment`, kas masuk kembali `supplier_prepayment_return`), `uang_muka_pemakaian` (pemakaian bernama: potong saat bayar tagihan / faktur makloon, kembali, hangus), `uang_muka_kunci` (kunci kolam berversi per PT × pihak × jenis hutang) | `routers/supplier_prepayments.py` (`/api/supplier-prepayments*`, izin `supplier_prepayment.*` / `expense_bill.*` per jenis hutang), `services/supplier_prepayment_service.py`, `services/uang_muka_pemakaian_service.py`, `services/supplier_advance_service.py` (buku pembantu & `uang_muka_tersedia`), `ap_payment_service` (potong saat bayar, `potong_saat_faktur`) | model di router (`UangMukaIsi`, `_Bayar`, `_Kembali`, `_Hangus`, `_Alasan`) | `SupplierPrepaymentsPanel` (rincian Hutang per Pemasok, rincian Pemasok Non-produk, Makloon 360); potongan di `PaySupplierModal` |
| Niat Bayar Hutang *(PK-05)* | `ap_payment_intents` | `routers/ap_payments.py`, `services/ap_payment_service.py` (dipanggil bayar faktur & bayar kontrabon) | `VendorBillPaymentCreate`, `ContraBonPayIn` | `VendorBillDetailPanel` & `contrabon/PayModal` (panel bayar, `features/purchasing/apPayment.jsx`) |
| Kontrabon *(FASE G-7)* | `contra_bons` | `routers/contra_bons.py`, `services/contra_bon_service.py`, `services/contra_bon_reminder.py` | `ContraBonCreate`, `ContraBonDeductionIn`, `ContraBonDecisionIn`, `ContraBonScheduleIn`, `ContraBonPayIn`, `InvoiceExchangeIn` | `ContraBonsView` (Pembelian → Hutang Supplier (AP) → Kontrabon) |
| Transaksi Antar Entitas *(FASE G-6)* | `interco_transactions`, `interco_accounts`, `interco_settlements` | `routers/interco.py`, `services/interco_service.py`, `services/consolidation_service.py` (eliminasi margin) | `IntercoCreate`, `IntercoActionIn`, `IntercoSettlementCreate` | `IntercoView` (Pembelian → Hutang Supplier (AP) → Antar Entitas (Jual-Beli)) · `GroupConsolidationView` (eliminasi AUTO G-6) |
| Finance Case *(FASE G-9)* | `finance_cases` | `routers/finance_cases.py`, `services/finance_case_service.py` | `CaseCreate`, `CaseResolveInput`, `CaseRejectInput` | `FinanceCasesView` (Keuangan → Pusat Kasus Keuangan) |
| Bank Statement Line *(R6.1)* | `bank_statement_lines` | `routers/bank_reconciliation.py`, `services/bank_recon_service.py` | — | `BankReconciliationView` (Keuangan → Rekonsiliasi Bank) |
| Fixed Asset *(R6.2)* | `fin_fixed_assets` | `routers/fixed_assets.py`, `services/fixed_asset_service.py` | `FixedAssetIn/Patch` | `FixedAssetsView` (Kas & Aset → Aset Tetap) |
| Depreciation Entry *(R6.2)* | `fin_depreciation_entries` | `routers/fixed_assets.py`, `services/fixed_asset_service.py` | — | `FixedAssetsView` (histori penyusutan) |
| Budget *(P1-4 / R6.3)* | `budgets` | `routers/budgets.py`, `services/budget_service.py` | `BudgetCreate/Update` | `BudgetView` (Keuangan → Laporan & Analitik → Anggaran vs Realisasi) |
| Budget Rule *(R6.3)* | `fin_budget_rules` | `routers/budgets.py`, `services/budget_service.py` | `BudgetRulesIn` | `BudgetView` (panel Kebijakan Anggaran) |
| Riwayat Pagu *(PK-39)* | `budget_history` | `services/budget_service.py` (`_write_history` dari `create_budget`/`update_budget`/`delete_budget`), `routers/budgets.py` (`GET /api/finance/budgets/{id}/history`) | `BudgetUpdate.reason`, `?reason=` | `BudgetHistoryModal` (`BudgetDialogs.jsx`) |
| BOM / Resep Produksi *(R6.4)* | `mfg_boms` | `routers/production.py`, `services/production_service.py` | `BomIn/BomPatch` | `ProductionView` (Gudang → Produksi (BOM & WO) → tab BOM/Resep) |
| Work Order *(R6.4)* | `mfg_work_orders` | `routers/production.py`, `services/production_service.py` | `WorkOrderIn` | `ProductionView` + `ProductionWO` (tab Work Order) |
| Histori Job Scheduler *(R6.5)* | `sys_scheduler_runs` | `routers/scheduler.py`, `services/scheduler_service.py` | — | `SchedulerView` (Pengaturan → Penjadwal & Notifikasi → tab Riwayat Eksekusi) |
| Outbox WhatsApp *(R6.5)* | `sys_wa_outbox` | `routers/scheduler.py`, `services/wa_alert_service.py` | `WaTestRequest` | `SchedulerWa` (tab WhatsApp → Outbox) |
| Pengaturan Alert *(R6.5)* | `system_settings` *(scope=alerts)* | `routers/scheduler.py`, `services/wa_alert_service.py` | `SchedulerSettingsUpdate` | `SchedulerWa` + `JobTable` (editor jadwal inline) |
| Tampilan Tersimpan Daftar *(FIX-8 · K-B4-12)* | `saved_views` | `routers/saved_views.py`, `services/saved_view_service.py` | `SavedViewIn`, `SavedViewPatch` | `SavedViewsMenu` + `useSavedViews` (Operasi Gudang › Stok › Roll · Transfer · Barang Keluar) |

---

## 🗂️ DETAIL ENTITAS

### users
```
Collection:  users
Routers:     routers/auth.py (login, me, logout)
             routers/users.py (CRUD)
Schema:      schemas.py → UserCreate, UserResponse
Component:   AdminView.jsx (tab Users), LoginScreen (CoreWidgets.jsx)
Key Fields:
  id          string   prefix "user_"
  name        string
  email       string   UNIQUE
  role        enum     admin | sales | manager | warehouse
  password_hash string  SHA256 hash (kain-nusantara::password)
  status      enum     active | inactive
  allowed_line_codes list  [FASE L] lini produk yang boleh dikerjakan akun ini
                           (mis. ["printing"]). **KOSONG = SEMUA LINI** — itu
                           bawaannya, supaya akun lama tidak kehilangan apa pun.
                           Divalidasi ke master `product_lines` (services/line_scope.py);
                           mengubahnya MENCABUT sesi (hak baca berubah).
  ai_finance  object   [AG-T2] `{"enabled": bool}` sakelar Asisten Keuangan per akun (K-45). TIDAK ADA = mati.
                           Diubah lewat `PATCH /api/users/{id}` `{"data": {"ai_finance": {...}}}` hanya oleh pemegang
                           izin `ai.configure` (jejak `ai_finance_toggled`). Memakai mode Keuangan = izin
                           `ai_finance.view` DAN sakelar ini.
                           [AG-T3] `classes`: daftar golongan kartu tindakan yang boleh disetujui akun ini; nilai sah
                           hanya `"B"` (uang masuk: kwitansi, pencocokan bank, alokasi titipan, ulang jurnal gagal).
                           Kosong/tidak ada = golongan B ditolak. PATCH boleh mengirim `enabled` dan/atau `classes`; yang
                           tidak dikirim dipertahankan. Golongan B juga menuntut izin `ai_finance.create` dan
                           `ai.tindakan_uang_masuk` menyala untuk PT kartu.
                           [AG-T5] nilai `"C"` = uang keluar dan jurnal (bayar tagihan pemasok & kontrabon, kas manual);
                           layar Akun menawarkan "Baca saja" `[]` · "Uang masuk" `["B"]` · "Uang masuk, uang keluar, dan
                           jurnal" `["B","C"]`. Golongan C juga menuntut izin `ai_finance.pay` dan `ai.tindakan_uang_keluar`
                           menyala untuk PT kartu; orang kedua = izin `ai_finance.approve` + `C` + izin pintu tindakannya.
  created_at  string   ISO 8601 UTC

⚠️ JANGAN BUAT: staff, karyawan, operator, employee (untuk user system)
⚠️ Auth: Bearer token via Authorization header (BUKAN cookie)
⚠️ Password: hash_password() dari core_utils.py — jangan pake bcrypt
```

### sessions
```
Collection:  sessions
Router:      routers/auth.py (auto-managed)
Key Fields:
  token       string   format: "sess_[hex12]"
  user_id     string   FK → users.id
  created_at  string
  expires_at  datetime kedaluwarsa (indeks TTL); diperpanjang saat sisa < ½ umur sesi
  ttl_hours   int      KF-T7 — umur sesi saat dibuat (`keamanan.umur_sesi_jam`); kosong pada sesi lama = 24

⚠️ JANGAN query sessions langsung dari router lain
⚠️ Gunakan current_user() dari dependencies.py
```

### products
```
Collection:  products
Router:      routers/products.py
Schema:      schemas.py → ProductPayload
Component:   ProductCard.jsx, AdminView.jsx (tab Product), SalesPortal.jsx
Key Fields:
  id          string   prefix "prod_"
  sku         string   UNIQUE — format: CAT-MOTIF-NNN (e.g. BTK-MEGA-001)
  name        string
  category    enum     Batik | Tenun | Lurik | Songket | Ulos | Jumputan | Endek
  variant     string
  color       string
  motif       string
  grade       enum     [FASE A · D-01] A | A1 | A2 | B | BS   (rank 1..5; BS = barang sortir)
                       ⚠️ A+ / C DIPENSIUNKAN → dimigrasi (A+→A, C→BS) oleh
                       backend/scripts/migrate_fase_a_domain.py; nilai asli disimpan di grade_legacy
  grade_legacy string?  [FASE A] nilai grade lama sebelum normalisasi (audit migrasi)
  stage       enum     [FASE A · PS-01] yarn | grey | pfd | pfp | finished | remnant | byproduct
                       (transisi dikunci server — GET /api/enums/stage-transitions)
  fabric_type enum     [FASE A · PS-02/D-02] woven | knit  — WAJIB sejak stage yarn
  line_code   string   [FASE L] LINI PRODUK = pembagian kerja MD (woven|knit|printing|…,
                       bisa ditambah pemilik di master `product_lines`). **BUKAN**
                       pengganti `fabric_type`: lini = siapa yang mengerjakan & papan
                       mana; `fabric_type` = fisika kain (SSOT rumus & satuan kendali).
                       Kosong = belum bergolong lini → TETAP terlihat semua akun.
                       Dijaga INV-LINE-01/02 (scripts/guardrails/verify_line_scope.py).
  fabric_type_migrated bool?  [FASE A · D-20] true bila diisi otomatis oleh migrasi (default woven)
  yarn_count        string?  [FASE A · D-22] nomor benang (WAJIB bila stage=yarn & woven), mis. "30s"
  yarn_count_system enum?    [FASE A · D-22] Ne | Nm | Denier | Tex
  needs_review      bool     [FASE A · D-22] true bila kelengkapan domain kurang (GSM/lebar/yarn_count)
  needs_review_reasons list   field yang disarankan tapi belum terisi (turunan validasi)
  domain_gaps       list      pesan kelengkapan WAJIB yang belum terpenuhi (turunan validasi migrasi)
  gramasi     float    GSM (gram/m²) — WAJIB stage ≥ grey untuk woven (PS-03/D-22)
  lebar       float    lebar kain (meter) — WAJIB stage ≥ grey untuk woven (PS-03)
  supplier    string   (string only saat ini, bukan FK)
  base_unit   string   meter | yard | roll | pcs
  price       float    IDR per base_unit
  image       string   URL
  status      enum     active | inactive
  uom_conversions  list  [{from_unit, to_unit, factor}]
  batch_lot_rolls  list  [{batch, lot, roll_id}]
  --- METADATA SMART-SEARCH / AI-READY [PROPOSED KN_16 §8B.6] (disiapkan, diisi bertahap) ---
  description      text   deskripsi panjang (marketing/search)
  specifications   object {komposisi, lebar_cm, gramasi, perawatan, asal, ...} (key-value terstruktur)
  tags             list   [string]
  media            list   [{type: image|video, url}]  (multi-media; image lama tetap kompat)
  search_keywords  list   [string]  (untuk smart search)
  attributes       object {} facet/filter terstruktur
  ai_meta          object { embedding: [], recommender_tags: [], updated_at }  (KOSONG dulu — engine nanti)
  created_at  string
  updated_at  string

⚠️ SSOT TUNGGAL: Sales-view & Inventory-view = PROYEKSI dari products yang sama, BUKAN tabel terpisah
   (mis. GET /products?view=sales vs ?view=inventory). Cegah data ganda/konflik.
⚠️ JANGAN BUAT: items, goods, materials, kain, fabric, accessories, products_sales, products_inventory
⚠️ Stok ADA DI inventory_balances/inventory_rolls, BUKAN di products
  # KODE (kode produk baru, 22 Des 2026 — spec docs/superpowers/specs/2026-12-22-kode-produk-baru-design.md §5.2–§5.4):
  #   produk biasa BARU wajib lahir dari induk artikel (POST /products tanpa template_id → 400 INDUK_WAJIB; MTO/BSK lewat
  #   jalurnya sendiri). Varian induk berkode baru: sku = {artikel}-{WWW}[-{GRADE}] (KF-WV26000001-L-ABC-002, …-002-B),
  #   dibuat penyusun kode (product_variant_service.save_product / product_template_service.generate_variants), tidak diketik.
  nomor_warna int?    KODE — nomor warna urut per artikel (1–999), sama untuk semua grade satu warna, stabil; varian berkode
                      baru tidak bisa ganti induk/warna/grade (409 IDENTITAS_VARIAN_TETAP)
  supplier_id string? KODE — pemasok artikel (diwarisi dari induk berkode baru); `supplier` = nama master pemasok. VP-1 — artikel yang pemasoknya di
                      varian: ditentukan per varian (`varian_pemasok_service`), tidak bisa diganti sesudah varian lahir
  variant_options.supplier string? VP-1 — identitas pemasok varian (`kode_produk_service.identitas_pemasok`); sumbu sistem, ikut `variant_key`, tidak ada di
                      `variant_attrs`/`variant_label`/nama. Hanya di artikel yang ber-`pemasok[]`
  versi_pemasok int?  VP-1 — nomor pemasok di artikelnya (1, 2, 3), tetap; boleh dilihat sales ("Versi 2")
  kelompok_jual string? VP-1 — `<id artikel>:<nomor warna>`; semua versi pemasok satu warna berkunci sama (indeks `ix_kelompok_jual`). Dibaca semua layar;
                        per mutu hanya di server (`varian_pemasok_service.saudara_versi`)
  origin      string? lokal | impor — asal (induk berkode baru: diwarisi dari induk); tersembunyi tanpa field_visibility.origin
  kode_lama   list[string]? KODE — kode sebelum diganti ke format baru (ditulis alat ganti kode, Task 4) — DISIMPAN HURUF BESAR.
                      Dicari PERSIS (teks dibandingkan huruf besar; `kode_produk_service.kueri_kode_lama`/`cocok_kode_lama`) oleh GET /products?q=, /inventory/rolls?q=, /inventory/roll-groups?q=, katalog Daftar
                      Awal C5, lookup C5 (404 menyebut produknya), impor barang pemasok & dataset klien → hasil cari memuat
                      `ditemukan_lewat: "kode_lama"` (jawaban saja, tidak disimpan). Kode lama di dokumen historis tetap teks.
                      Indeks UNIK multikey parsial `uq_kode_lama` (satu kode lama milik satu produk). Jalur SKU baru
                      (save_product, ACC R&D induk lama, generate induk lama, GANTI_KODE khusus) menolak SKU yang menjadi
                      kode lama produk lain (409 `SKU_KODE_LAMA`).
  ganti_kode  object? KODE Task 4 — jejak alat ganti kode {batch, at, kode_lama, selesai, selesai_at, sebelum} (selesai=false =
                      berhenti di tengah → dilanjutkan dengan identitas induk yang sudah ditulis). `sebelum` = potret field yang
                      ditulis ulang {nilai, tidak_ada, salinan{"koleksi:field": [{id, nilai}]}} (juga audit `before`) →
                      `ganti_kode_produk.py --batalkan INDUK_ID --backup-ok` mengembalikan satu artikel HANYA bila tidak ada yang
                      terjadi sesudahnya (`sesudah` = nilai yang ditulis; field diubah lagi / salinan, roll, label, job cetak
                      berkode baru / varian baru → ditolak). Induk: + peta_warna.
  # KODE (R-11) — cari bebas `q` (produk, roll, katalog C5) dicocokkan pada SKU SEPERTI TERLIHAT pelaku
  #   (`kode_produk_service.cocok_cari_produk`): sales tidak bisa menyaring asal/pemasok lewat `-I-`/`-ABC-`; cabang lot/grade
  #   cari roll dilewati bagi peran tanpa visibilitasnya.
  # KODE (R-9) — jawaban PO (buat/rincian/amandemen) & GRN memuat `peringatan: [{kode: "PEMASOK_BEDA", produk, product_id,
  #   pemasok_artikel, pemasok_artikel_id, pesan}]` bila induk produk ber-supplier_id lain dari pemasok dokumen (tidak
  #   disimpan, tidak memblokir; PO tanpa supplier_id → []; nama/id pemasok artikel hanya untuk visibilitas `supplier`). KODE (R-10) — PDF dokumen pelanggan (`pdf_resolvers.DOKUMEN_PELANGGAN`) mencetak kode format
  #   baru tersamar {origin, supplier, grade}; dokumen internal & label roll lengkap. R&D: ACC tanpa induk → 400 INDUK_WAJIB.
  #   Layar ACC (Task 3) membaca `kode_sku {mode: otomatis|wajib|konsep|tanpa_induk, induk_id, induk_nama, induk_kode, sku}`
  #   (`rnd_spec_service.kode_sku_acc`, aturan = approve_spec; dihitung) di GET /rnd/specs/{id}, master_data sample, dan
  #   baris design_acc GET /approvals/my-queue.
  # product_templates (induk) — KODE: sku_prefix = kode artikel {PT}-{KAT}{YY}{NNNNNN}-{ASAL}-{SUP} (kode_artikel_baru, tidak
  #   berubah sesudah dibuat: PATCH → 400 KODE_TETAP); pt_pendaftar (id PT), supplier_id + supplier (nama master),
  #   origin (lokal|impor, dari isian `asal`) — pt_pendaftar/category/asal/supplier_id TERKUNCI sesudah dibuat (PATCH beda →
  #   409 IDENTITAS_KODE_TERKUNCI; pemasok lain = induk baru); nomor_warna_terakhir (penghitung nomor warna, $inc atomik);
  #   sumbu hanya color & grade (400 SUMBU_TIDAK_DIDUKUNG). Induk format lama (KNWVN…, TMP-…) tetap sampai diganti kodenya.
  #   GET /api/product-templates/kode-pratinjau?pt=&kategori=&asal=&supplier_id= → {kode, lengkap, kurang[{bagian,pesan}]}.
  #   PRODUK-1 — `catatan_kerja` (kalimat pendaftaran: berkas, batch, pemasok; hanya untuk yang mengubah produk) dan `perkiraan`
  #   {gramasi, lebar} (angka bawaan yang belum diukur) di induk dan varian, terpisah dari `description` (keterangan untuk pelanggan).
  #   `perkiraan: {}` = sudah dinyatakan diukur (PATCH `sudah_diukur: ["gramasi"]`).
  #   Dibaca lewat services/catatan_artikel; di jawaban API `perkiraan` = daftar nama ukuran yang nilainya masih angka bawaan.
  #   VP-1 (U01, 28 Des 2026) — artikel yang pemasoknya di varian: sku_prefix PENDEK {PT}-{KAT}{YY}{NNNNNN}, kode_baru: true (indeks unik `uq_kode_artikel`),
  #   pemasok[] {identitas, supplier_id, nama, kode, asal, nomor, awalan, sejak} (nomor = versi_pemasok; hanya ditulis varian_pemasok_service.daftarkan), tanpa
  #   supplier_id/supplier/origin. Pindahan dari kode panjang: kode sebelumnya di `kode_lama[]`, nilai sebelumnya di koleksi `pindah_pemasok` {id, artikel, batch,
  #   sebelum, sesudah} (per artikel & varian; hanya dibaca alat pembaliknya, dihapus sesudah dibalik). Lahir hanya bila `katalog.pemasok_kedua` PT pendaftarnya menyala; artikel lama dipindahkan alat VP-2. Batas 300 warna.
  #   KODE Task 4 — ganti kode produk LAMA di tempat (services/kode_migrasi_service.py, scripts/ganti_kode_produk.py
  #   --rencana | --terapkan --rencana FILE --backup-ok): product_id tetap; induk diberi sku_prefix baru, kode_lama[]
  #   (kode artikel lama), pt_pendaftar, category, origin, supplier_id/supplier, sumbu color/grade saja,
  #   nomor_warna_terakhir, ganti_kode; varian sku baru + kode_lama[] + nomor_warna, pilihan varian color/grade saja; salinan
  #   SKU (rfid_tags, inventory_lots, entity_prices, customer_prices, supplier_items, supplier_price_lists,
  #   special_orders.linked_product_sku, md_specs.product_sku, md_samples.decision.product_sku,
  #   supplier_contracts.product_sku, mfg_boms.output_sku + components[].sku, incentive_rates.target_code (varian &
  #   artikel), base_fabric_sku_prefix/base_fabric_alts) ikut; dokumen historis tidak (kode BOM `code` tetap). Impor
  #   berbasis kode teks (harga PT, harga pelanggan, tarif komisi, dataset klien) mengenali kode lama
  #   (`kode_produk_service.cari_per_kode`/`peta_kode`). Aturan 8 Nov "SKU tidak diubah" dikecualikan hanya untuk alat ini (P-5). GANTI_KODE lembar perbaikan
  #   master kini hanya untuk produk khusus MTO-/BSK- (R-5).
  #   KODE Task 6 (P-9/R-16) — alat ganti kode MELEWATI yang nonaktif (`kode_migrasi_service.nonaktif`: status
  #   archived/inactive/deleted/arsip/nonaktif, `archived`, `active`/`is_active` False, `deleted_at`, `is_deleted`): induk
  #   diarsip, induk yang SEMUA variannya nonaktif, varian nonaktif, produk yatim nonaktif (yang berhenti di tengah tetap
  #   dituntaskan); ringkasan rencana `nonaktif_dilewati` + `varian_nonaktif_dilewati`, hasil `terapkan` + keduanya.
  #   Kolom pemasok rencana: satu wakil per IDENTITAS pemasok (`KFB` / nama "Kanda Fabric" = satu pemasok, wakil = salinan
  #   di buku PT pendaftar); makloon (P-11) = pemasok tertaut mitra langkah TERAKHIR order makloon terbaru (`_usulan_makloon`;
  #   isian pemilik > usulan makloon > `supplier_id`/teks induk).
  #   KODE Task 6 (R-15) — penyaring `GET /product-templates?supplier_id=` menemukan juga induk yang menunjuk salinan lain
  #   beridentitas sama; peringatan `PEMASOK_BEDA` (R-9) membandingkan IDENTITAS pemasok, bukan id baris.
  #   Pemilih pemasok induk (`FamilyForm`) = `GET /suppliers?per_identitas=true&pt=<PT pendaftar>` (lihat `suppliers`).
  #   KODE Task 7 (P-12) — varian grade dibuat otomatis saat roll pindah grade (`grade_variant_service._buat_saudara`, jalur
  #   `product_variant_service.save_product`): `dibuat_dari {sebab: "ganti_grade_roll", product_id, sku}` + SELALU
  #   `needs_review` (alasan pertama "Varian grade X dibuat otomatis … periksa harga jual (sementara = harga dasar induk N)";
  #   harga = `base_price` induk). KODE perbaikan I-3 (22 Des) — selama alasan berpenanda `rnd_gate.HARGA_GRADE_PENANDA`
  #   ("dibuat otomatis saat grade roll diubah") masih ada di `needs_review_reasons`, varian TIDAK bisa dipesan
  #   (`rnd_gate.is_orderable`/`assert_orderable` 400 "… menunggu penetapan harga", apa pun mode penegakan R&D; katalog
  #   `orderable_only` menyembunyikannya); simpan produk di Data SKU (PATCH menghitung ulang `needs_review`) = ditinjau.
  #   Pemegang `product.update` diberi notifikasi `varian_grade_menunggu_harga` (per orang, sekali per varian).
  #   Induk berkode baru tanpa sumbu grade: sumbu grade (A + grade yang ada + target)
  #   ditambahkan ke `product_templates.axes` di dalam `family_lock`, varian yang ada diberi `variant_options.grade` /
  #   `variant_attrs.grade` (`variant_key`/`variant_label` dihitung ulang, mis. "Merah" → "Merah · A"). Induk FORMAT LAMA
  #   tanpa varian grade target (dan induk berkode baru yang diarsipkan) → roll tidak pindah (perilaku lama).
  # BSK (BS kiloan, 17 Des 2026):
  bs_kiloan   bool    true = jenis BS kiloan (satuan kg, grade BS, stage remnant, kategori "BS Kiloan"); "BS Kiloan Campur" (SKU BSK-CAMPUR)
              dipastikan ada saat start (bs_karung.pastikan_jenis_bawaan). Harga per kg = Daftar Harga PT yang ada
```

### product_categories  [EPIC2 IMPLEMENTED — Master Kategori Produk]
```
Collection:  product_categories         Prefix: cat_
Router:      routers/categories.py
Schema:      routers/categories.py → CategoryPayload (inline)
Component:   features/admin/CategoryManager.jsx, AdminView.jsx (tab Kategori + dropdown form produk)
Key Fields:
  id            string   prefix "cat_"
  code          string   UNIQUE — uppercase slug (mis. BATIK)
  kode2         string   KODE — kode kategori 2 huruf A–Z di kode produk baru (WOVEN→WV, KNITTING→KN, PRINTING→PR; isi
                         awal migrasi `kode_produk_master_2026_12_22`, lainnya diisi admin). WAJIB untuk kategori baru
                         (POST tanpa kode2 → 400; kategori lama yang kosong tetap sah). Unik (indeks parsial `uq_kode2`);
                         terkunci 409 `KODE_SUDAH_DIPAKAI` sesudah dipakai satu kode artikel. `code` tetap.
                         Jawaban GET/POST/PATCH memuat `kode2_kunci {terkunci, contoh, alasan}` (dihitung, tidak disimpan;
                         kalimat = penolakan 409) → layar menampilkan isian non-aktif + alasan (KODE Task 3).
  name          string   UNIQUE — nama kategori (mis. Batik) = nilai products.category
  nama_lama     [string] nama-nama sebelum diganti (SSOT-09); dipakai `kategori_rujukan` supaya aturan komisi/retur dan data
                         lama yang menyimpan nama tetap terbaca. Nama yang dipakai kategori lain = milik kategori itu.
  base_unit     string   default UOM kategori (meter|yard|kg|roll|pcs) → default produk baru
  description   string
  sort_order    int      urutan tampil
  status        enum     active | inactive
  product_count int      DERIVED (count products by name) — tidak disimpan
  created_at    string
  updated_at    string

ℹ️ SSOT nama kategori. products.category menyimpan NAME (string), bukan id → kompat data historis.
ℹ️ Rename kategori mem-propagasi ke products.category (jaga konsistensi).
ℹ️ SO line meng-snapshot `category` (+base_unit, base_quantity) saat create; backfill historis idempotent.
⚠️ JANGAN BUAT: categories, product_category, kategori, product_groups
```

### color_library  [M0 IMPLEMENTED — Master Warna Pantone-style]
```
Collection:  color_library              Prefix: col_
Scope:       SHARED (tak di-scope entitas, mirip products/uoms)
Router:      routers/color_library.py
Service:     services/color_service.py
Schema:      schemas.py → ColorCreate, ColorPatch
Component:   features/sales/ColorLibraryView.jsx, components/PantoneFinder.jsx
Key Fields:
  id          string   prefix "col_"
  code        string   UNIQUE — kode warna (mis. KN-BLU-01, TCX-19-4052)
  name        string   nama warna (mis. Biru Indigo)
  hex         string   "#RRGGBB" (uppercase)
  system      enum     TPX | TCX | C | U | KN (default KN)
  family      string   kelompok warna (Biru/Merah/…)
  status      enum     active | inactive (delete = soft/nonaktif)
  nama_barang string[]  G5-B — nama warna di master barang yang sudah dicocokkan orang ke warna ini (kunci `warna_varian.kunci_cocok`; nomor warna = `<id induk>|<nomor>`)
  created_by  string
  created_at  string
  updated_at  string

ℹ️ Master warna dipakai lintas menu (Master Produk, Template Varian, POS, Makloon).
ℹ️ G5-B — warna tampil barang (`warna_hex`) diturunkan saat dibaca oleh `services/warna_varian.py`; tidak ditulis ke `products`.
   Nama tanpa padanan: `GET/POST /api/color-library/pencocokan` (tab Cocokkan Warna).
ℹ️ Produk meng-snapshot warna: products.color_code / color_name / color_hex (fallback teks `color`).
ℹ️ Endpoint /api/color-library/nearest?hex= → cari warna terdekat (ΔE redmean).
⚠️ JANGAN BUAT: colors, warna, pantone, color_master
```

### makloons  [M1 IMPLEMENTED — Master Mitra Makloon/Subkontraktor]
```
Collection:  makloons                    Prefix: mak_
Scope:       SCOPED (entity_id) — mirror suppliers
Router:      routers/makloons.py
Service:     services/makloon_service.py (makloon_360, compute_makloon_scorecard)
Schema:      schemas_makloon.py → MakloonCreate (+ GenericPatch untuk update)
Component:   features/purchasing/MakloonsView.jsx, Makloon360Panel.jsx, MakloonFormModal.jsx, components/MakloonSelect.jsx
Key Fields:
  id, code (MAK-NNNNN), name, npwp, pic_name, phone, email, address, city,
  process_types [tenun|celup|finishing|printing|lainnya], capacity_note,
  capacity_per_month, capacity_unit, default_tariff, tariff_unit [output|input|roll],
  payment_term_code, lead_time_days, entity_id, notes, status, created_*
  supplier_id  string?  KODE Task 6 (P-11/R-17 opsi B) — tautan ke baris `suppliers` (pemasok PRODUK) yang mewakili mitra
                        ini di kode produk: barang hasil makloon memakai pemasok tertaut mitra langkah TERAKHIR. Kosong =
                        belum tertaut. Diubah izin `makloon.create`/`makloon.update` + visibilitas `supplier` (tanpa → 403);
                        pemasok tidak ada → 400, non-produk → 409 (sebelum nomor MAK-), pemasok wajib terbaca akun
                        (`kode_produk_service.pemasok_terbaca`, sama dengan pilihan `per_identitas`) → selain itu 403;
                        PATCH dengan nilai sama tidak diperiksa ulang. Audit `makloon_updated` memuat `before`.
  (jawaban)    `tertaut` bool (semua) + `pemasok_tertaut {id, name, kode_singkat}` (dihitung, None = belum tertaut) HANYA
               untuk pemegang visibilitas `supplier`; lainnya (sales) `supplier_id`/`pemasok_tertaut` dibuang
               (`routers/makloons._dengan_pemasok`) — GET daftar, GET rincian 360, POST, PATCH, DELETE.
Endpoints:   GET/POST /makloons · GET /makloons/{id} (360) · PATCH/DELETE /makloons/{id} · GET /makloons/{id}/scorecard
⚠️ JANGAN BUAT: makloon, subcontractors, vendors_makloon, toll_manufacturers
```

### process_recipes  [M1 IMPLEMENTED — Resep Konversi Proses]
```
Collection:  process_recipes             Prefix: prcp_
Scope:       SCOPED (entity_id)
Router:      routers/process_recipes.py
Service:     services/process_recipe_service.py (compute_forecast + safe formula eval)
Schema:      schemas_makloon.py → ProcessRecipeCreate, ForecastPreviewIn (+ GenericPatch)
Component:   features/purchasing/ProcessRecipesView.jsx, RecipeFormModal.jsx
Key Fields:
  id, name, process_type, input_product_id, input_stage, output_product_id, output_stage,
  yield_factor, waste_pct, byproduct_pct, byproduct_product_id,
  default_makloon_id, default_tariff, tariff_unit, aux_cost_default,
  formula (ekspresi bebas opsional; var: input_qty/gramasi/lebar/yield_factor/waste_pct/byproduct_pct),
  entity_id, status, created_*
Endpoints:   GET/POST /process-recipes · PATCH/DELETE /process-recipes/{id} · POST /process-recipes/forecast
⚠️ JANGAN BUAT: recipes, konversi, bom_makloon, process_bom
```

> MP-T3 (16 Nov 2026): peserta & round `md_samples` boleh mitra makloon — `participants[]/rounds[]` membawa
> `partner_kind` (`supplier`|`makloon`; `supplier_id` tetap nama kolomnya); keputusan membawa `partner_kind`, `process_type`.
> Master jenis sampling (`sample_types`) mendapat `partner_process_types` (labdip → celup, proofing → printing, handfeel →
> tenun/rajut/pre_treatment). Pemenang mitra makloon → kontrak `makloon` (per proses / borongan `lot`) + rute utama
> `origin=rnd`. Produk dari spesifikasi membawa `color_id`. Sample membawa `base_fabric_override` bila kain dasar proofing
> menyimpang (K-72).

### makloon_shipments  [MP-T5a IMPLEMENTED — Surat jalan kirim bahan makloon, 16 Nov 2026]
```
Collection:  makloon_shipments           Prefix: msj_    Nomor: SJM- (jenis penomoran `msj`, per PT)
Scope:       SCOPED (entity_id)
Writer:      services/makloon_order_service._record_shipment (dipanggil issue_step; idempoten per mko_id × step_seq)
Router:      GET /makloon-orders/{id}/shipments · cetak `makloon_sj` (services/pdf_resolvers.resolve_makloon_sj)
Key Fields:  id, entity_id, number, kind (kirim|teruskan), mko_id, mko_number, step_seq, stage_label,
             from{kind gudang|mitra, id, name}, to{makloon_id, name, address, phone}, product{id, sku, name, color},
             rolls[{roll_id, roll_no, lot, length, unit, grade}], total_rolls, total_qty, unit, purpose, created_*
```
> MP-T5b: `makloon_orders.purpose {kind pelanggan|toko|stok|pr, label, customer_id?, customer_name?, store_name?, note}`.

### product_routes  [MP-T1 IMPLEMENTED — Rute Produk, 16 Nov 2026]
```
Collection:  product_routes              Prefix: rte_
Scope:       SCOPED (entity_id) — rute per artikel per PT (mitra, kontrak, resep, BOM milik PT)
Router:      routers/product_routes.py
Service:     services/product_route_service.py (validate R1–R9, effective_for_product, suggest, step_options)
Component:   frontend/src/features/catalog/FamilyRoutesTab.jsx
Key Fields:
  id, entity_id, template_id, product_id ("" = semua varian; diisi = pengecualian varian), name, is_primary,
  status (active|inactive), origin (manual|rute_awal|rnd), origin_ref{kind,id,number},
  steps[{seq, kind (purchase|makloon|inhouse), stage_code, stage_label, process_type, from_stage, to_stage,
         input_product_id, output_product_id, partner_kind, partner_id, partner_name, contract_id, contract_number,
         recipe_id, bom_id, note}], created_*, updated_*, history[]
Aturan:      tahap asal/hasil langkah makloon dari master `process_stages` (K-57), rantai bersambung, berakhir di
             tahap artikel/varian; satu rute utama per (PT, artikel, varian).
Pembaca:     restock_source_service.check_lines/auto_route (jalur PR/PO/SPK), rnd_spec_service.release_product
             (rilis wajib rute utama, `rnd.release_requires_route`).
Endpoints:   GET/POST /product-templates/{id}/routes · GET /product-templates/{id}/routes/suggest ·
             PATCH /product-routes/{id} · POST /product-routes/{id}/primary · GET /products/{id}/route ·
             GET /product-routes/step-options
Skrip data:  backend/scripts/mpt1_rute_awal.py (rute awal dari resep/BOM/sumber restock; data nyata = H3)
⚠️ JANGAN BUAT: product_route_steps, routings, bom_routes — langkah tinggal di `steps[]`.
```
> G2-E (MK-3, 29 Nov 2026 — rantai artikel, keputusan pemilik O11-1…O11-4; `services/article_chain_service.py`):
> * `product_templates.base_fabric_alt_template_ids` (list id induk) + potret `base_fabric_alts[{template_id, name,
>   sku_prefix}]` — **kain dasar pengganti** terdaftar (O11-2), divalidasi `base_fabric.alt_snapshot` (ada, aktif, bukan diri
>   sendiri, bukan kain dasar utama; maks. 10). Varian TIDAK menyalin pengganti; dibaca dari induk. Keluarga artikel
>   (`leluhur`) = penutupan transitif kain dasar utama (varian menimpa induk) + pengganti.
> * Rute: R11 melengkapi `steps[].output_product_id` kosong dari bahan langkah berikutnya (dan sebaliknya) di semua mode;
>   R11/R12/R13 (bersambung, sekeluarga kain dasar, hasil akhir varian artikel ini) menurut `makloon.rantai_artikel` PT;
>   jawaban buat/ubah rute membawa `warnings[]` (tidak disimpan).
> * `makloon_orders.chain_check {mode, checked_at, artikel, route_id, route_name, route_is_primary, findings[{kind, seq,
>   product_id, message}], info[], deviation {reason, by, at, kinds[]} | null}` — hanya bila mode PT ≠ `off`; linimasa
>   `route_deviation`; audit `makloon_route_deviation`. Jenis temuan: data (`tanpa_tahap`, `tanpa_induk`,
>   `tanpa_kain_dasar`, `tanpa_rute`), menyimpang (`bukan_keluarga`, `beda_rute`), keterangan (`mitra_beda`).
> * Endpoint: `POST /makloon-orders/chain-check` (pratinjau Wizard) · `GET /product-routes/chain-gaps` (daftar MD).

> G2-D (4a, O9-6): `makloon_orders.steps[].byproduct_value_cap_pct` — batas nilai barang sisa (% WIP) yang dipakai saat
> hasil langkah diterima (`makloon.batas_nilai_sisa_pct` PT, bawaan 95; null bila tanpa sisa bahan); dipotret dulu di
> `steps[].receive_progress.batas_sisa_pct` supaya terima ulang memakai angka yang sama. Langkah lama tanpa bidang = 95.

> G6-B (MK-2; O9-2 b, O9-4, O9-5):
> * `vendor_bills` jasa makloon: `invoice_variance {amount, pct, tolerance_pct, path otomatis|disetujui,
>   invoice_net_amount, ref, at, split {rate, inventory_amount, wip_amount, out_amount, per_roll[]}, alasan?,
>   disetujui_oleh?}` (potret selisih faktur; `net_amount` tetap = nilai GR/IR, `grand_total` = nilai diterima + selisih +
>   PPN) · `invoice_variance_request {id, status menunggu, supplier_invoice_no, invoice_date, net_amount, ppn_amount,
>   amount, pct, tolerance_pct, alasan, keterangan, requested_by(_id), requested_at, kontrol_potret}` (`id` = versi
>   pengajuan: putusan menyertakan `request_id` + `nominal` yang dilihat pemutus, beda → 409; `keterangan` = kalimat siap
>   tampil untuk papan persetujuan) · `invoice_variance_history[]` ·
>   tagihan per kiriman: `kiriman_ke`, `kiriman_grn_id`, `receive_op_id = kiriman:<GRN>`.
> * `makloon_orders.steps[]`: `partial_receipts[].mode` (`ditahan` | `per_kiriman`) + bidang kiriman per kiriman (`n`,
>   `fraction`, `consumed_qty`, `material_value`, `service_value`, `value`, `bill_id`, `lots[]`, `gl_part k<n>`,
>   `tariff_trace`, `receipt_qc`); `kiriman_qty`, `kiriman_value`, `kiriman_service`, `kiriman_material` (Σ kiriman per
>   kiriman; `kiriman_value` dikurangkan dari jurnal terima akhir); `kiriman_n` (jumlah kiriman per kiriman yang selesai
>   — versi langkah: klaim kiriman/terima akhir/tutup berprasyarat nilai yang dibaca); `kiriman_progress {grn_id, op_id,
>   n, hit {n, f, rencana[] bahan per roll, jasa, jejak_tarif}, consumed, bill_id, lots, receipt_qc, qc_done, after_done}` (sementara, saga
>   kiriman; `hit` = angka yang dihitung dari langkah yang DIKUNCI, dipakai ulang saat dilanjutkan); `tutup_kiriman
>   {nilai, ref, at, rate, inventory_amount, wip_amount, out_amount, per_roll[]}` (langkah per kiriman ditutup tanpa
>   hasil tambahan lewat `POST /makloon-orders/{id}/steps/{seq}/tutup-kiriman`, izin `makloon_order.receive`; `null` =
>   penerimaan biasa);
>   `claim.effect.susut_abnormal {perlakuan ke_hpp|ke_beban, value, abnormal_qty, allowed_qty, tolerance_pct,
>   inventory_amount, wip_amount, out_amount, per_roll[], ref, at}`.
> * `inventory_rolls.biaya_refs[]` — rujukan koreksi biaya roll G6-B (selisih faktur `<tagihan>:selisih_faktur`, susut
>   `<SPK>:<langkah>:susut`), idempoten.
> * `inventory_rolls.tahanan {<pemilik>: {reason, by, at, spk}}`, `tahanan_aktif[]`, `tahanan_rev` (G3-C): tahanan roll per
>   pemilik (`md_quality`, `qc`, `periksa_acak`, `gudang`, `transfer`), hanya ditulis `roll_hold_service`; `hold` = ringkasannya.
>   `tahanan.qc.lain[]` (PP-06) = tahanan QC dari SPK lain di roll yang sama. `inspections.lines[].hold_released_by/_at/hold_release_reason` = yang
>   melepas tahanannya. `purchase_returns.panjang_disesuaikan[]` = roll yang panjangnya berubah sebelum sempat ditahan. `bucket_ref.type = turun_bs` =
>   roll yang sedang diturunkan ke karung; isiannya di `niat_transaksi` jenis `turun_bs`.
> * Jurnal baru: `subcon_invoice_variance` (per tagihan), `makloon_susut_abnormal` (`<SPK>:<langkah>`),
>   `subcon_receipt` `<SPK>:<langkah>:k<n>` (kiriman per kiriman), `subcon_tutup_kiriman` (`<SPK>:<langkah>`, langkah per
>   kiriman ditutup tanpa hasil tambahan: Dr 1-1300 porsi roll di gudang / Dr 1-1350 porsi roll di mitra / Dr HPP
>   `persediaan.hpp` porsi roll yang sudah terjual — Cr 1-1350 nilai penutup; putusan lead R2 (a)(ii): bagian terjual ke
>   HPP, BUKAN `makloon.selisih_harga_jasa`, yang tetap hanya untuk selisih faktur jasa) — semuanya resep langkah
>   `makloon_step` (Posting Gagal).


> MP-T2 (16 Nov 2026): SPK baru menolak langkah yang bahan masuk/hasilnya tidak bertahap sesuai Master Tahapan Proses
> (`makloon_order_service._assert_stage_chain`); `GET /makloon-orders/plan-from-route` mengisi langkah dari rute utama
> (`product_route_service.plan_makloon`, juga dipakai prefill PR); `POST /makloon-orders/{id}/steps/{seq}/partner` mengisi
> mitra langkah draf; kirim bahan ditolak bila mitra kosong (K-61). Modal lama `MakloonOrderCreateModal` dihapus — kedua
> pintu memakai `MakloonWizard`.

> MP-T4a (16 Nov 2026): `steps[].forwarded_to {seq, partner, at, by, qty, roll_ids}` / `steps[].forwarded_from` — kain
> diteruskan langsung mitra → mitra (`POST /makloon-orders/{id}/steps/{seq}/forward`, izin `makloon_order.forward`, bawaan
> Admin/Manajer/MD); jurnal yang sudah ada (terima langkah N + kirim langkah N+1). `steps[].claim.qc_rejects[]` (tolak QC
> hasil makloon membuka klaim); klaim yang ditolak kembali `open` dengan `rejected_*` (SPK tetap Sebagian).
> G1-D MK-0 (29 Nov 2026, N10-01): `forecast` dibangun ulang tiap hitung ulang SPK (`_refresh_forecast`: `input_qty`,
> `expected_finished_qty`, `expected_byproduct_qty`, `explain[]`, `based_on_step` = langkah diterima terakhir, 0 = rencana);
> estimasi langkah yang belum dikirim dihitung ulang beruntun. `steps[].formula` = rumus resep yang dipakai estimasi saat
> SPK dibuat (hanya bila metode `formula`). `steps[].estimate.factor` (N12-02) = hasil per 1 satuan bahan.
> G2-F (29 Nov 2026, N10-03): `steps[].due_date` (tenggat WIB `YYYY-MM-DD`), `due_lead_days`, `due_basis`
> (`langkah|kontrak|mitra`, kosong = tanpa lead time → tanpa tenggat) dipasang saat bahan dikirim (`issue_step`, juga
> teruskan mitra → mitra), dari lead time langkah > kontrak > mitra (`makloon_wip_service.tenggat_untuk`). SPK yang sudah
> di mitra sebelumnya tanpa tenggat (tidak dihitung ulang). ETA "akan datang" (`perkiraan_tiba`) membaca janji/tenggat.
> G2-F (N10-06, O10-2): `steps[].progress_notes[] {id mkp_, at, by, by_id, pct, qty_done, promised_date, note}` +
> ringkasan `progress_pct`, `progress_qty_done`, `promised_date` (janji kirim terbaru), `progress_at`; tiap catatan juga
> satu baris `timeline` (`event: progress`). Ditulis `POST /api/makloon-wip/{id}/steps/{seq}/progress` (izin
> `makloon_order.update`, `routers/makloon_wip.py`); posisi di mitra `GET /api/makloon-wip`, rantai lintas SPK
> `GET /api/makloon-wip/rantai/{id}` (diturunkan dari `inventory_rolls.acquired.ref_id` × `bucket_ref.mko_id`, tanpa field
> baru). Pengingat `notifications.type = makloon_tenggat` (ref `mko_tenggat:<mko>:<seq>:<dekat|lewat>:<tenggat>`).
> G4-D (N10-06, O10-2): larik tingkat dokumen `progress_attachments[] {id att_, note_id (= progress_notes[].id), seq,
> filename, path, content_type, size, uploaded_by, uploaded_by_id, uploaded_at, is_deleted}` — lampiran opsional (JPG/PNG/
> WEBP/GIF/PDF ≤ 10 MB, paling banyak 3 per catatan) ditulis `POST /api/makloon-wip/{id}/steps/{seq}/progress/{note}/lampiran`
> (izin `makloon_order.update`), dibaca `GET .../progress` (riwayat) dan `GET .../progress/{note}/lampiran/{att}`; tiap
> lampiran satu baris `timeline` (`event: progress_attachment`). Tanpa jurnal. Tinjauan akhir G4 (MT I-1): unggahan ditolak 409
> selama `saga_lock`; tulisan akhir saga makloon (`makloon_order_service._tulisan_akhir_saga`) tidak menyentuh
> `progress_attachments`/`refs` dan hanya MENAMBAH baris `timeline`. Posisi per artikel: baris `GET /api/makloon-wip`
> + `artikel_id/artikel_nama/output_product_id` dan `per_artikel[]` (satu fungsi pengelompok `makloon_wip_service.agregat_posisi`
> — dipakai MK-1/MK-5; kunci `pt|mitra|artikel|tahap|spk|semua`, keluaran + `umur_tertua`; Σ agregat = roll `subcon` yang
> terikat langkah berjalan, BUKAN saldo akun — rekonsiliasi akun = `buku_besar_wip`, tinjauan akhir G4 M-2). Rantai artikel dengan posisi tiap mata rantai `GET /api/makloon-wip/rantai-artikel/{product_id}`
> (keluarga dari kain dasar master; gudang = roll `available`, di mitra = roll `subcon`, menuju = estimasi hasil langkah di mitra).

> G5-D (MK-5, 29 Nov 2026; tambahan pemilik 3, O12-1…O12-4): `steps[].hasil_sumber {susut|yield|sisa: {tingkat
> (langkah|kontrak_artikel|mitra_artikel|kontrak|mitra_tahap|artikel_tahap|tahap|resep|kebijakan|tanpa_ubah_kain), label,
> rule_id (makloon_yield_rules.id bila dari tabel), berlaku_dari} | null, tanggal}` — potret asal susut/yield/sisa pada
> tanggal SPK (satu penyelesai `makloon_order_service.resolve_hasil`, urutan pengaturan `makloon.urutan_sumber_hasil`);
> estimasi ulang beruntun memakai `shrinkage_pct`/`yield_factor`/`byproduct_pct` tersimpan, tidak membaca tabel lagi.
> `steps[].estimate.method` bisa `yard_per_kg`; `steps[].estimate.konversi {bahan, hasil, utama}` = asal kg per satuan
> (`berat|gsm|yard_per_kg`). `product_templates.yard_per_kg` (angka, 0 = tidak dipakai; O12-3) dibaca mesin estimasi lewat
> `makloon_order_service.produk_estimasi` menurut `makloon.konversi_berat_utama`.

### makloon_yield_rules  [G5-D IMPLEMENTED — Aturan Hasil makloon bertanggal, 29 Nov 2026]
```
Collection:  makloon_yield_rules         Prefix: myr_
Scope:       SCOPED (entity_id) — satu dokumen = SATU VERSI aturan untuk kunci (PT, tahap, artikel atau "", mitra atau "")
Router:      routers/makloon_hasil.py  (GET/POST /api/makloon-hasil/aturan, POST …/{id}/batal, GET …/aturan/riwayat,
             GET /api/makloon-hasil/realisasi, GET /api/makloon-perkiraan, GET /api/makloon-perkiraan/dari-bahan)
Service:     services/makloon_hasil_service.py (simpan_versi, batalkan, aturan_berlaku, daftar, riwayat, realisasi,
             pembanding) · services/makloon_perkiraan_service.py (perkiraan_jadi, dari_bahan — tanpa koleksi sendiri)
Component:   frontend/src/features/purchasing/makloon/MakloonYieldRulesView.jsx, MakloonYieldRuleModal.jsx,
             MakloonEstimateView.jsx (Gudang › Stok & ATP › Perkiraan Hasil Jadi)
Key Fields:
  id, entity_id, stage_code, stage_label, process_type, artikel_id (product_templates.id; "" = semua), artikel_nama,
  makloon_id (makloons.id; "" = semua), makloon_name, susut_pct, sisa_pct|null, yield_factor|null, alasan, aktif
  (false = aturan diakhiri sejak berlaku_dari), berlaku_dari (YYYY-MM-DD WIB, ≥ hari dibuat), tingkat
  (mitra_artikel|mitra_tahap|artikel_tahap|tahap), status (active|cancelled), created_by/_id/_at,
  cancelled_by/_at, cancel_reason
Aturan:      tidak pernah diubah sesudah dibuat (perubahan = versi baru, tidak berlaku mundur); hanya versi yang belum
             berlaku boleh dibatalkan (beralasan). Versi berlaku pada tanggal D = versi tak-batal terbaru dengan
             berlaku_dari ≤ D (versi kemudian pada tanggal sama menang). Izin: lihat makloon.view ATAU makloon_order.view,
             ubah makloon.configure; perkiraan makloon_estimate.view; HPP perkiraan disamarkan tanpa nominal.harga_pokok.
Pembaca:     makloon_order_service.resolve_hasil (SPK baru, step_forward_estimate → plan_makloon/prefill PR,
             estimate_step_preview), makloon_perkiraan_service, Tanya KN list_records `makloon_perkiraan`.
```

### makloon_orders  [M3 IMPLEMENTED — Transaksi Makloon/Subkontrak (Procure→Process→Pay)]
```
Collection:  makloon_orders             Prefix: mko_   (number: MKO-#####)
Scope:       SCOPED (entity_id)
Router:      routers/makloon_orders.py
Service:     services/makloon_order_service.py (create/issue/receive/cancel + costing)
Schema:      schemas_makloon.py → MakloonOrderCreate, MakloonStepInput, MakloonIssueIn,
             MakloonReceiveIn, MakloonReceiveRoll, MakloonOrderCancel
Component:   features/purchasing/MakloonOrdersView.jsx, MakloonOrderCreateModal.jsx,
             MakloonOrderDetailPanel.jsx
Key Fields:
  id, mko_number, entity_id, mode (process_only|buy_process),
  material_product_id/sku/name/qty/unit, material_source (stock|purchase),
  from_warehouse_id, target_warehouse_id, po_id, po_number,
  final_output_product_id, steps[] (seq, process_type, makloon_id, recipe_id,
    input_product_id, input_qty, output_product_id, expected_output_qty,
    actual_output_qty, expected_byproduct_qty, actual_byproduct_qty, byproduct_product_id,
    tariff, aux_cost, service_bill_id, issue_ref, material_value, service_value, output_value,
    output_unit_cost, status(pending|issued|received|cancelled), issued_at, received_at, lots[]),
  forecast{}, costing{material_cost, service_cost, aux_cost, byproduct_credit, hpp_output, hpp_per_unit},
  status(draft|in_process|partially_received|completed|cancelled), timeline[], created_*
FASE D (additive · D-04/D-05/D-07/D-09) pada steps[]:
    contract_id, contract_number, tariff_basis, tariff_rate,
    tariff_plan{} (rencana saat create) · tariff_actual{source, basis, basis_qty, rate,
      amount, explain[], conversion{}} (aktual saat receive · INV-MKO-03),
    shrinkage_pct, shrinkage_source (input langkah|kontrak <no>|resep proses|kebijakan global),
    tolerance_pct, estimate{method(gsm|yield|formula|unknown), expected_output_qty,
      expected_byproduct_qty, explain[]},
    issue_uom_trail{}, receive_uom_trail{} (doc→base · D-04),
    variance{variance_qty, variance_pct, tolerance_pct, shortfall_qty, shortfall_value,
      unit, unit_value, claim_required, message},
    claim{status(none|open|pending_approval|approved|rejected), required, action
      (potong_bon|tagih_ganti|terima_catatan), amount, amount_suggested, reason, history[],
      proposed_by/at, approved_by/at, approval_note, rejected_by/at/reason, effect{}},
    input_lot_ids[], output_lot_ids[], output_lot_id
  order-level: order_warnings[] (mode kontrak `warn`),
    claim_summary{open, pending_approval, approved, rejected, approved_amount, needs_action}
GL:          Dr 1-1350 WIP/Cr 1-1300 (issue) · Dr 1-1350+PPN/Cr 2-1100 (service via vendor_bills
             bill_type=makloon_service) · Dr 1-1300/Cr 1-1350 (receive). WIP net 0 per siklus.
             KLAIM (D-09): potong_bon Dr 2-1100/Cr 4-9200 (+vendor_bill dipotong) ·
             tagih_ganti Dr 1-1260/Cr 4-9200 · terima_catatan TANPA jurnal (kerugian sudah
             terserap ke HPP output saat receive).
             MP-T4b (K-78…K-82, 16 Nov 2026) — sakelar per PT `makloon.jasa_jadi_hutang`
             (bawaan `saat_faktur` sejak K-82, semua PT; `saat_terima` = baris di atas). `saat_faktur`: terima →
             Dr 1-1350/Cr GR/IR 2-1150
             (tagihan `awaiting_invoice`, `ap_mode` dipotret di tagihan, PPN 0); faktur mitra dicocokkan
             (POST /makloon-orders/{id}/steps/{seq}/service-invoice, izin vendor_bill.create, nilai jasa = nilai
             tagihan) → Dr 2-1150 + Dr 1-1500 / Cr 2-1100 (source `subcon_service_invoice`), tagihan `posted`.
             Klaim di mode ini dibagi per roll hasil: di stok → Cr 1-1300 (unit_cost roll turun, `claim_refs`,
             roll_cost_history), di mitra → Cr 1-1350, sudah keluar → Cr 4-9200; debit 2-1150 bila faktur
             belum dicocokkan. Borongan (K-81): kontrak basis `lot` yang sama di beberapa langkah →
             langkah sebelumnya tarif 0 (`borongan_contract_id`, `borongan_billed_at_seq`, `tariff_note`),
             ditagih sekali di langkah terakhir. Langkah: `service_invoice_status` (menunggu_faktur|cocok).
             Jurnal yang menyentuh GR/IR membawa `ref.grir_mko_id` → Hutang › GR/IR berbaris per SPK (kunci
             `mko:<id>` di `vendor_bill_service.grir_by_po`). Susut di mitra (L01) potong bon dari tagihan
             `awaiting_invoice` → Dr 2-1150 (bukan 2-1100).
Stock:       roll status 'subcon' (WIP-at-vendor, owned non-ATP) → 'consumed' saat receive;
             output+barang sisa (is_remnant) jadi roll 'available' dgn LOT manual per roll.
Endpoints:   GET/POST /makloon-orders · GET /makloon-orders/{id} ·
             POST /makloon-orders/{id}/issue|receive|cancel ·
             POST /makloon-orders/estimate (pratinjau wizard) ·
             GET /makloon-orders/claims · GET /makloon-orders/claims/stats ·
             POST /makloon-orders/{id}/claim|claim/approve|claim/reject
KODE Task 6 (P-11/R-17) — jawaban POST buat order, POST `/steps/{seq}/partner`, GET rincian, dan (hanya bila langkah itu
             langkah TERAKHIR) POST `/receive`, `/steps/{seq}/tutup-kiriman`, `/record-service` (dua terakhir: langkah kini `received`) memuat
             `peringatan: [{kode: PEMASOK_MAKLOON_BEDA | MITRA_MAKLOON_BELUM_TERTAUT, pesan, …}]` (dihitung, TIDAK
             disimpan; `kode_produk_service.peringatan_makloon_untuk`): langkah ber-`seq` terbesar, induk produk hasil
             berkode baru & ber-`supplier_id`; identitas pemasok induk ≠ identitas pemasok tertaut mitra → BEDA
             (+ `pemasok_artikel(_id)`, `pemasok_mitra(_id)` hanya untuk visibilitas `supplier`); mitra belum tertaut →
             BELUM_TERTAUT; induk format lama / tanpa mitra / galat → []. Rencana ganti kode memakai mitra langkah terakhir
             order makloon terbaru yang langkah terakhirnya `received` (`kode_migrasi_service._riwayat_makloon`).
KODE Task 7 (P-13) — terima hasil langkah kain TERAKHIR tanpa QC kedatangan (`receive_step` & kiriman per kiriman
             `makloon_kiriman_service`): roll hasil ber-grade non-A (mis. baris BS pada `…-001`) pindah ke varian grade-nya
             (`grade_variant_service.selaraskan_roll`, mode kait — tidak pernah menggagalkan penerimaan; dilaporkan
             `varian_grade`, `varian_grade_peringatan` di jawaban terima) SESUDAH tulisan akhir, sebelum tag RFID otomatis
             & isi ulang backorder (+ backorder varian tujuan). Dengan QC kedatangan → saat keputusan QC (`qc_service`).
             `steps[].lots[]` tetap mencatat lot lahir (lot anak pindah varian bertaut genealogi ke lot itu).
Invariants:  INV-MKO-01..06 (verify_data_integrity blok L4-MKO)
Docs:        docs/KN_24_PLAN_FASE_D_MAKLOON.md
⚠️ JANGAN BUAT: subcon_orders, toll_orders, maklon_orders, work_orders, makloon_claims
```

### supplier_contracts  [FASE D IMPLEMENTED — Kontrak Mitra Makloon & Supplier]
```
Collection:  supplier_contracts          Prefix: sct_   (number: <ENT>/SCT-#####)
Scope:       SCOPED (entity_id)
Router:      routers/supplier_contracts.py
Service:     services/contract_service.py (kebijakan + CRUD + resolve_active + compute_tariff
             + tariff_preview + stats + mark_used)
Schema:      schemas_contracts.py → SupplierContractCreate, SupplierContractPatch,
             ContractStatusIn, ContractAuxFee, TariffPreviewIn, ContractResolveIn
Component:   features/purchasing/contracts/ContractsView.jsx, ContractFormModal.jsx,
             MakloonPolicyModal.jsx
             (Pembelian → Master Pembelian → tab "Kontrak Mitra & Supplier")
Key Fields:
  id, contract_number, entity_id, contract_type (makloon|purchase),
  partner_kind, partner_id, partner_name, title,
  process_type (WAJIB bila makloon; enum registry process_type),
  product_id/sku/name, input_product_id,
  tariff_basis (pick|kg|meter|yard|ball|cone|roll|lot|lumpsum|custom · D-07),
  tariff_rate, tariff_formula (safe-eval AST), tariff_qty_source (output|input), ppi,
  aux_fees[{code,label,basis(lumpsum|per_roll|per_color|per_repeat|per_kg|per_meter|
    per_output_unit),amount}], min_charge, currency,
  shrinkage_pct (D-05), tolerance_pct (nullable → kebijakan · D-09), yield_factor, byproduct_pct,
  moq, lead_time_days, payment_term_code, valid_from, valid_to,
  status (draft|active|expired|terminated), sample_ref, notes,
  usage_count (>0 ⇒ DELETE 409), created_at/by, updated_at/by
Policy:      system_settings scope `makloon` → variance_tolerance_pct, default_shrinkage_pct,
             contract_mode (off|warn|block), auto_claim, claim_approval_roles[],
             require_output_product, require_yield_reason  (configurable TANPA deploy)
Endpoints:   GET/POST /supplier-contracts · GET /supplier-contracts/stats ·
             GET/PUT /supplier-contracts/policy · POST /supplier-contracts/resolve ·
             POST /supplier-contracts/tariff-preview · GET /supplier-contracts/{id} ·
             PATCH /supplier-contracts/{id} · POST /supplier-contracts/{id}/status ·
             DELETE /supplier-contracts/{id} (409 bila terpakai) ·
             GET /makloon-partners/scorecard
RBAC:        permission resource `supplier_contract` (admin/manager CRUD · warehouse view ·
             sales TIDAK punya akses — data komersial)
Indexes:     indexes.py → (entity_id, contract_type, status), (partner_id, process_type, status),
             contract_number unik
Invariant:   INV-MKO-06 (steps[].contract_id valid & bernomor sah)
Docs:        docs/KN_24_PLAN_FASE_D_MAKLOON.md
ℹ️ contract_type=`purchase` dipakai **Fase E** (routing PR/PO berbasis kontrak): `tariff_basis`
   = satuan harga, `tariff_rate` = harga per satuan itu, `moq` = MOQ kontrak.
⚠️ JANGAN BUAT: contracts, makloon_contracts, purchase_contracts, tariffs, price_contracts
```

### supplier_items  [FASE E IMPLEMENTED — Barang Supplier (katalog versi supplier)]
```
Collection:  supplier_items              Prefix: sit_
Scope:       SCOPED (entity_id)
Router:      routers/supplier_items.py
Service:     services/supplier_item_service.py (CRUD + lookup + resolve_for_product
             + validate_rows/import_rows + csv_template + segarkan_harga_terakhir (PP-07: `last_price` ditulis dari PO sah terakhir,
             dalam satuan pemasok; layarnya hanya menampilkan))
Schema:      schemas_supplier_items.py → SupplierItemCreate, SupplierItemPatch,
             SupplierItemImportRow, SupplierItemImportIn
Component:   features/purchasing/supplier-items/SupplierItemsView.jsx,
             SupplierItemFormModal.jsx, SupplierItemImportModal.jsx
             (Pembelian → Master Pembelian → tab "Barang Supplier")
Masalah yang diselesaikan:
  Supplier menyebut barang dengan KODE & NAMA sendiri (mis. `TX-COT-30S` "Cotton Combed 30s
  Cone 1,89kg") sementara KN memakai SKU sendiri (`BNG-KTN-001`). Tanpa peta ini, tim
  purchasing menerjemahkan manual saat buat PO & saat terima barang → salah barang/satuan/harga.
Key Fields:
  id, entity_id, supplier_id, supplier_name,
  product_id, sku, product_name, base_unit            (sisi KN)
  supplier_sku          KODE barang versi supplier — WAJIB (kunci logis)
  supplier_item_name    NAMA barang versi supplier
  supplier_uom          satuan supplier ("" = sama dengan base_unit produk)
  conv_factor           1 supplier_uom = conv_factor × base_unit  (> 0 · E-03)
  last_price, currency, moq, lead_time_days, expected_grade, barcode, notes,
  status (active|inactive), usage_count (>0 ⇒ DELETE 409),
  created_at/by, updated_at/by, last_used_at
🔑 KUNCI LOGIS UNIK: (supplier_id, supplier_sku) → impor **idempotent** (upsert · E-02)
Endpoints:   GET/POST /supplier-items · GET /supplier-items/stats ·
             GET /supplier-items/lookup?supplier_sku=&supplier_id=  (cari barang KN dari kode supplier) ·
             GET /supplier-items/import-template  (unduh template CSV) ·
             POST /supplier-items/import          (JSON: rows[] atau csv_text · dry_run) ·
             POST /supplier-items/import-file     (multipart CSV/XLSX · dry_run) ·
             GET/PATCH/DELETE /supplier-items/{id}
Impor:       kolom dikenali + alias Indonesia (kode_supplier, nama_barang_supplier, satuan_supplier,
             faktor_konversi, harga, …). Pemisah CSV auto-deteksi `,` atau `;`.
             `dry_run=true` → pratinjau (will_create/will_update + errors[] per baris).
RBAC:        resource `supplier_item` — admin/manager: view/create/update/delete/**import** ·
             warehouse: view · sales: TIDAK punya akses
Indexes:     indexes.py → (supplier_id, supplier_sku), (entity_id, created_at),
             (supplier_id, product_id, status), (product_id), (supplier_sku), (barcode)
Invariant:   INV-SRC-05 (kunci unik, referensi & faktor konversi valid, referensi PO hidup)
Docs:        docs/KN_25_PLAN_FASE_E_SOURCING_CONTRACTS.md
⚠️ JANGAN BUAT: supplier_products, supplier_skus, vendor_items, item_supplier_map, supplier_catalog
```

### purchase_requisitions  [FASE E EXTENDED — routing pemenuhan per baris + realisasi]
```
Collection:  purchase_requisitions       Prefix: pr_   (number: PR-#####)
Router:      routers/purchase_requisitions.py
Service:     services/purchase_requisition_service.py (CRUD/approval/reorder) +
             services/pr_sourcing_service.py (FASE E: routing & realisasi)
FASE E — field additive:
  items[].line_no             nomor baris 1-based (unik per PR)
  items[].fulfillment_mode    purchase | makloon   (default `purchase`, backward-compatible)
  items[].realized_qty        akumulasi qty yang sudah direalisasi
  items[].realizations[]      [{type(purchase_order|makloon_order), ref_id, ref_number, qty, at, by}]
  realization{}               TURUNAN: realization_status, realized_lines, total_lines,
                              realized_qty, total_qty, realized_pct, purchase_lines, makloon_lines
  realization_status          open | partially_realized | realized  (turunan · INV-SRC-03)
  po_ids[], makloon_order_ids[], timeline[]
Endpoints (FASE E):
  GET  /purchase-requisitions/{id}/sourcing          ringkasan realisasi + aksi per baris
  POST /purchase-requisitions/realize-many           realisasi baris `purchase` dari satu atau beberapa PR (boleh sebagian): form Buat PO
  GET  /purchase-requisitions/{id}/makloon-prefill?line_no=N   payload Wizard Makloon ter-prefill
  POST /purchase-requisitions/{id}/realize-makloon   realisasi 1 baris `makloon` → Order Makloon
ℹ️ PP-07 — `convert-to-po` dan `realize-po` ditutup; keduanya diganti `realize-many`. PR jadi `converted` HANYA bila semua baris penuh.
ℹ️ PP-07 — semua PO disusun `services/po_susun.py`; harga belinya dicari `services/harga_beli.py` (INV-PO-BELI-01). Kolom baru di PO:
`price_includes_ppn` selalu terisi, `nilai_tanpa_ppn` (harga neto baris tanpa PPN, `po_pricing`), `budget_date` (bulan anggarannya), `items[].over_request`
(dibeli di atas permintaannya beserta alasannya), `items[].blanket_value` (nilainya menurut kontrak); di Kontrak Pembelian `contract_items[].harga_asal`
dan `harga_dipastikan`. Dasar PPN juga dicatat di `supplier_contracts`, `supplier_price_lists`, `supplier_items.last_price_*`, dan penawaran di `rfqs.suppliers[]`.
`suppliers.status_pkp` ("" | "pkp" | "non_pkp") menentukan PPN PO yang tidak dipilih orang. `items[].sourcing_explain[]` = `{teks, harga, per, ke_harga, ke_per}`
(PO lama: kalimat). `purchase_returns.barang_termasuk_ppn` = PO lama yang barangnya dinilai beserta PPN; `items[].price_source`/`price_ref` = asal harga returnya (`tagihan`, `po`, `roll`, `last_po`, `manual`, `diisi`).
`purchase_returns.harga_belum_diisi` (di baris dan dokumennya) = tidak ada satu pun sumber harganya; barang yang ada di PO-nya dengan harga 0 = gratis, bukan ini. Nilainya `null`
(bukan 0), dan pembaca memakai `retur_tanpa_harga.tandai`, jadi yang tersimpan 0 pun tampil kosong. Tidak bisa disetujui atau dibukukan sampai terisi;
diisi lewat `POST /purchase-returns/{id}/price` (`price_source` "diisi", `harga_diisi_oleh`/`_id`/`_at` = yang terakhir;
`harga_riwayat[]` = {by, by_id, at, prices[{line, price}], tagihan?} semua pengisian, juga dari tagihan yang tercatat sesudahnya (`tagihan` = nomornya); semuanya dihitung pengaju).
ℹ️ PO hasil realisasi membawa jejak sourcing per baris: `contract_id`/`contract_number`,
   `supplier_item_id`/`supplier_sku`/`supplier_item_name`, `price_source`, `sourcing_explain[]`,
   `pr_line_no`; order-level `source_pr_line_nos[]`, `contract_ids[]`.
ℹ️ [FASE F-1] Baris PO (manual **dan** hasil realisasi PR) juga membawa `supplier_uom` +
   `supplier_conv_factor` — diteruskan ke `wms_tasks` agar penerimaan bisa menerima qty dalam
   SATUAN SUPPLIER. `_create_po_core` me-resolve `supplier_items` per (supplier × produk).
Invariants:  INV-SRC-01..04
⚠️ JANGAN BUAT: requisitions, pr_lines, pr_realizations, purchase_requests
```

### ar_receipts  [EPIC3B IMPLEMENTED — AR Receipt / Payment Application]
```
Collection:  ar_receipts                Prefix: arc_   (number: AR-#####)
Router:      routers/ar_receipts.py
Service:     services/ar_receipt_service.py
Component:   features/crm/CollectionWorklist.jsx (modal Catat Pembayaran) + ARReceiptsList
Key Fields:
  id              string   prefix "arc_"
  number          string   UNIQUE — AR-00001 (next_doc_number, deletion-safe)
  customer_id     string   FK customers.id
  customer_name   string   snapshot
  entity_id       string   FK entities.id
  receipt_date    string   ISO
  method          enum     transfer | cash | giro | qris | ...
  amount          float    nominal diterima
  applied_total   float    total ter-alokasi ke order
  unapplied_amount float   sisa (amount - applied_total)
  allocations     array    [{order_id, order_number, applied, outstanding_after, payment_status,
                            parts: [{kind: kas|deposit, amount, payment_id}]}]   (PK-19 — pecahan sumber dana)
  notes           string
  status          enum     posted | void
  void_intent     object   PK-19 — niat pembatalan: {status: pending|done, reason, by, at, done_at,
                            steps: {deposit_pulled, decision_reversed, orders: [id pesanan], cash: [id kas],
                            deposit_restored}}; panggilan ulang meneruskan dari langkah yang belum bertanda
  reversed_orders array    PK-19 — [{order_id, reversed, outstanding_after, payment_status}] per pesanan yang dibalik
  variance.decision_status  pending | failed | done — PK-19, cermin status keputusan selisih kwitansi ini
  ai_card_id      string   AG-T3 — id kartu tindakan asisten yang mencatat kwitansi ini (tidak ada = dicatat di layar)
  dup_decision    object   PK-25 — keputusan kasus "pembayaran dobel" atas kwitansi ini: {case_id, case_number,
                            status: resolved|rejected, at}; pemindai kasus tidak membuat kasus dobel lagi
  account_id      string   PK-20 — rekening penerima (`bank_accounts`) kas kwitansi; kosong = tanpa uang baru (deposit saja)
  payment_method_code string PM-T3 — kode cara bayar kanonik (PM-T1); `method` tetap ditulis sama untuk pembaca lama
  account_snapshot object  PM-T3 — potret rekening penerima {name, bank_name, account_number} saat kwitansi dibuat (D3)
  reference_no    string   PM-T3 — nomor referensi bukti bayar; wajib bila cara bayar `needs_reference` DAN
                            `payment.wajib_nomor_referensi` menyala untuk PT kwitansi
  giro_due_date   string   PM-T3 — YYYY-MM-DD, hanya cara bayar ber-`needs_due_date` (giro); wajib dengan syarat sama
  proof_url       string   PM-T3 — tautan bukti bayar (opsional)
  instruction_mismatch bool PM-T3 — true bila rekening penerima ≠ `receiving_account_id` salah satu pesanan yang
                            dialokasi; `mismatch_note` (≥ 5 huruf) wajib; `instruction_mismatch_orders[]`
                            = [{order_id, order_number, account_id, account_text}] potret instruksi yang tidak diikuti
  bank_verified   bool     PM-T3 — "Terverifikasi bank": kas kwitansi cocok PENUH dengan mutasi rekening yang sama
                            (ditulis `bank_recon_service.sinkron_verifikasi_kwitansi` sesudah cocok/lepas; bawaan false);
                            `bank_verified_at` ISO, `bank_verified_by` nama pelaku, `bank_line_ids[]` id mutasi.
                            Kwitansi terverifikasi (atau kasnya sudah dicocokkan sebagian) tidak bisa dibatalkan (409)
  created_by / created_by_name / created_at / updated_at

Indeks: `(entity_id, bank_verified, receipt_date)` (PM-T3 — daftar "Belum terverifikasi lebih dari N hari").
PM-T4 — `cash_holding_id` (id `cth_…`, kosong = kwitansi biasa): kwitansi tunai yang dicatat bukan pemegang `cash.create`
di PT ber-`pembayaran.sales_terima_tunai = titipan` — TANPA kas (`cash_txn_id` kosong) dan tanpa rekening; uangnya
tercatat di `cash_holdings` sampai disetor. `gl_status` kwitansi = cermin jurnal titipannya. Pembatalan: titipan yang
sudah (sebagian) disetor atau sedang diajukan dalam setoran → 409; selain itu titipan `batal` + jurnal pembalik
(`void_gl_status`, sumber `cash_holding_reversal`). `bootstrap.backfill_ar_cash_postings` melewati kwitansi ini.
Saringan daftar `GET /api/ar-receipts?bank_verified=&older_than_days=&method=` (PM-T3): kwitansi tunai & titipan tidak
pernah masuk daftar belum terverifikasi; `older_than_days` tanpa nilai = `payment.hari_wajar_verifikasi_bank`.

ℹ️ PK-19 — baris `sales_orders.payments[]` HANYA ditulis lewat `services/ar_allocation_service.py` (`allocate`,
   `reverse`, `withdraw`, `remove_unborn`; pemeriksa `validate_targets`: pelanggan, PT, status pesanan, sisa tagihan).
   Bentuk baris baru (baris lama tidak diubah; tanpa `kind` → `payment_kind(row)` dari `method`):
     id               "pay_" + 24 heksadesimal SHA-1 dari "kind|source_id|order_id|seq" (rujukan sama → id sama)
     kind             kas | deposit | titipan_bank | saldo_kredit | nota_kredit | hapus_sisa | kasus
     amount           positif = alokasi; negatif = pembalik (atau penarikan `withdrawal: true` kasus realokasi)
     recorded_at      G2-B (KB-0, M26 b) — saat baris dicatat (`date`/`created_at` = tanggal kwitansi); bayar bertanggal
                      bulan komisi yang sudah final dihitung di bulan pencatatan (`komisi_kb0.PembacaBayar`)
     receipt_id, receipt_number   dokumen sumber (kwitansi, keputusan, baris mutasi, penebusan, nota kredit, kasus)
     method, date, created_at, plan_line_seq, gl_bucket   seperti sebelumnya (`date` pembalik = tanggal pembatalan)
     reverses         (hanya pembalik) id baris yang dibalik — menyalin kind/method/gl_bucket/plan_line_seq asalnya
     reversed_by      (pada baris asal) id pembaliknya
   Pembatalan MENAMBAH baris pembalik bertanggal (tidak menghapus), jadi angka periode lalu tidak berubah mundur.
ℹ️ EFEK SAMPING: meng-apply ke sales_orders.payments[] (+paid_total, +payment_status).
   payment_status: unpaid | partial | paid. Credit gate & Collection Worklist membaca payments[] → auto-update.
ℹ️ Alokasi eksplisit (allocations) atau auto-FIFO (order terbuka tertua) bila kosong.
ℹ️ SSOT outstanding = nilai tagihan (grand_total + Σ extra_billing_lines.gross, `customer_service._order_grand_total`)
   − Σ payments[].amount (lihat customer_service._order_paid).
ℹ️ PK-32 — baris `kind="nota_kredit"` nota kredit AMANDEMEN ber-`gl_bucket`: `nota_koreksi` (bagian yang dijurnal
   Cr 1-1200) atau `nota_tangguh` (bagian yang pendapatannya belum diakui). Keduanya mengurangi sisa tagihan tetapi tidak
   dihitung `gl_service.order_direct_ar_paid` (piutangnya dihitung dari jurnal nota di `order_revenue_recognized`).
⚠️ JANGAN BUAT: payments, receipts, ar_payments, collections (sebagai koleksi).
```

### incentive_rates  [EPIC4 IMPLEMENTED — Incentive Engine v2 rate matrix]
```
Collection:  incentive_rates             Prefix: irate_
Router:      routers/incentive_rates.py
Service:     services/sales_force_service.py (_compute_commission_per_sku), services/commission_rules.py
             (rate_key, muat_indeks_tarif, pilih_tarif, potret), services/commission_rate_service.py (pohon, ubah banyak, Excel)
Component:   features/incentive/ArticleRatesTable.jsx + RateFormModal.jsx (tab Skema & Tarif, KA-9; pohon kategori →
             artikel → varian) · GroupRatesList.jsx (tarif Semua PT). `IncentiveRatesEditor`/`LegacyRatesEditor` dihapus
Key Fields:
  id                      string  prefix "irate_"
  entity_id               string  FK entities.id | "all" (fallback semua entitas)
  category                string  = products.category / SO line snapshot (baris artikel/varian: dipotret dari katalog)
  template_id             string  KA-2 · FK product_templates.id ("" = bukan tarif artikel)
  product_id              string  KA-2 · FK products.id — pengecualian per varian ("" = bukan varian); template_id & product_id tidak boleh keduanya
  rate_key                string  KA-2 · "varian:<product_id>" | "artikel:<template_id>" | "kategori:<category>" (indeks unik (entity_id, rate_key))
  target_name / target_code string KA-2 · potret nama & kode (sku_prefix artikel / sku varian); "" untuk baris kategori
  price_bands             list?   KA-2 · pita pengali harga khusus artikel/varian; null = ikut `commission.price_bands` PT
  price_source_rules      list?   KA-2 · aturan sumber harga khusus; null = ikut `commission.price_source_rules` PT
  incentive_unit          string  UOM dasar per_unit_amount (default meter)
  per_unit_amount         float   Rp per incentive_unit
  discount_threshold_type enum    pct | rp_per_unit  (basis ambang diskon line)
  discount_threshold      float   ambang diskon (>= → mekanik aktif)
  discount_mechanic       enum    tier_factor | potong_rp | cutoff
  discount_factor         float   tier_factor: komisi × faktor bila diskon > ambang
  discount_potong_rp      float   potong_rp: kurangi per_unit_amount (Rp/unit)
  margin_cap_pct          float   komisi/line ≤ X% margin line (margin-aware, WAC EPIC3)
  status                  enum    active | inactive
  created_at / updated_at

ℹ️ UNIK per (entity_id, rate_key) — indeks `uq_incentive_rate_key` (KA-2; bootstrap `backfill_incentive_rate_key`). Lookup engine: entity spesifik → fallback "all".
ℹ️ KA-3/KA-4 — urutan pencarian varian → artikel → kategori (tiap tingkat PT dulu lalu "all"); hasilnya DIPOTRET ke
   `sales_orders.items[].commission_rule` saat pesanan dibuat. Mengubah/menghapus tarif tidak mengubah pesanan lama.
   Tulisan banyak (`POST …/bulk`, `…/import/apply`) lewat `commission_rate_service.terapkan_tarif` (jejak audit beralasan).
ℹ️ Mode strategi di system_settings.commission.strategy (per_sku default | achievement_tiered arsip).
ℹ️ Engine on-collection: iterasi line terbayar (pro-rata partial payment), cap by margin.
⚠️ JANGAN BUAT: incentive_rate, commission_rates, rates, sku_rates (sebagai koleksi).
```

### commission_period_rules  [KA-6 — potret aturan komisi per PT per bulan saat akrual dibukukan]
```
Collection:  commission_period_rules     Prefix: cmpr_  (`cpr_` sudah dipakai credit_profile_requests & customer_prices)
Penulis:     services/commission_rules.py (bekukan_periode) — dipanggil gl_service.post_incentive_accrual SESUDAH jurnal
             akrual pertama tersimpan dan SEBELUM jurnal koreksi (bulan yang diakru sebelum KA-6 dibekukan pada koreksi
             pertamanya). Akrual ditolak (mis. periode tertutup) → tidak ada potret.
Pembaca:     services/commission_rules.py (pengali_capaian, capaian_aktif — jenjang beku menang atas nilai kunci akhir
             bulan, HANYA selama jurnal `journal_id` tidak dianulir)
Key Fields:
  id            string  prefix "cmpr_"
  entity_id     string  FK business_entities.id (PT spesifik, bukan "all")
  period        string  "YYYY-MM" bulan komisi (bulan uang masuk)
  achievement   object  {aktif, basis, jenjang} = kunci `commission.achievement_*` yang berlaku pada akhir bulan
                        23.59.59 WIB (kunci bertanggal)
  sales         list    CATATAN per sales (tinjauan akhir I2 — tidak pernah menggagalkan akrual):
                        posting gaji → [{sales_id (user_id slip), employee_id, total}] = komisi mesin slip yang diakru;
                        akrual manual → [{sales_id, total, breakdown[]}] = hasil mesin yang sama dengan total jurnal;
                        tanpa rincian pemanggil → dihitung ulang upaya terbaik, sales yang mesinnya galat =
                        {sales_id, total: null, galat}
  sales_sumber  string  "slip_gaji" | "akrual" | "hitung_ulang" — asal catatan `sales`
  sales_galat   string? kalimat bila daftar sales / rincian slip tidak bisa disusun (sales = [])
  journal_id    string  FK journal_entries.id — jurnal `incentive_accrual` (source_id "<entity_id>:<period>") yang
                        membekukan; dianulir → dokumen diabaikan pembaca dan DIGANTI pada akrual berikutnya
  recorded_at   string  ISO UTC
  recorded_by   string  nama pembuat akrual
  replaces      object? {id, journal_id, recorded_at, recorded_by} potret yang diganti (jurnalnya tidak hidup lagi)

ℹ️ UNIK per (entity_id, period) — indeks wajib `uq_commission_period` (PK-14 REQUIRED_UNIQUE_INDEXES). Dokumen yang
   jurnal akrualnya hidup dikembalikan, tidak ditimpa; yang jurnalnya tidak ada/dianulir diganti di tempat
   (replace_one); dua akrual bersamaan → yang kalah membaca pemenang.
ℹ️ Yang dibekukan = ATURAN (jenjang capaian bulan itu; aturan per baris sudah dipotret di `items[].commission_rule`).
   Gaji/kartu/koreksi akrual tetap menghitung dari aturan beku ini, sehingga angka hanya berubah karena data sumber
   (bayar/retur). `sales[]` adalah catatan (D3), bukan sumber angka.
⚠️ JANGAN BUAT: commission_freezes, commission_snapshots, period_commission (sebagai koleksi).
```

### commission_carry_balances  [BTP-5 — finalisasi komisi & saldo potongan per PT per sales per bulan (A1-6, R13/R16/R17)]
```
Collection:  commission_carry_balances   Prefix: cmsb_
Penulis:     services/commission_rules.py (catat_saldo_potongan) — dipanggil setiap komisi PT·bulan DIFINALKAN:
             gl_service.post_incentive_accrual (akrual manual, termasuk total PT 0 tanpa jurnal; akrual diulang/koreksi)
             dan posting_registry.post_payroll (akrual dari slip; tanpa akrual — mode `pay_on_invoice` atau komisi slip 0
             — dicatat sesudah jurnal gaji, bertaut jurnal gaji). Sumber angka = hasil mesin (`compute_commission`):
             akrual manual langsung, posting gaji dari `hr_payslips.commission_engine`. Satu catatan per sales yang
             difinalkan (juga saldo 0).
Pembaca:     services/commission_rules.py (saldo_potongan_awal → `carry_in` bulan berikutnya = `carry_out` bulan ini, PT
             yang sama; "Semua PT" = jumlah per PT; penilai_final → bulan bayar final sebelum batal/tutup sisa, R16) →
             sales_force_service._compute_commission_per_sku
Key Fields:
  id              string  prefix "cmsb_"
  entity_id       string  FK business_entities.id (PT spesifik)
  sales_id        string  FK users.id
  period          string  "YYYY-MM" bulan yang difinalkan
  carry_out       number  ≤ 0 — sisa potongan yang dibawa ke bulan berikutnya (min(0, commission_raw + carry_in))
  carry_in        number  ≤ 0 — saldo yang masuk ke bulan ini
  commission_raw  number  komisi mentah bulan ini (bisa negatif karena koreksi batal / tutup sisa)
  total           number  komisi yang dibayar/diakru bulan ini (≥ 0)
  versi_aturan    int     G2-B (KB-0) — versi aturan komisi angka yang difinalkan (`komisi_kb0`): tidak ada / 0 = aturan
                          lama, 1 = KB-0. Ditulis hanya pada finalisasi BARU (catatan lama yang masih berlaku tidak
                          berubah); dibaca `commission_rules.CatatanFinal` — bulan final dihitung ulang dengan versinya
  jenis_uang      list    G2-B putaran 1 — potret `insentif.jenis_uang_dibayar` angka yang difinalkan (versi KB-0); bulan
                          final membaca potret ini, bukan nilai pengaturan sekarang
  source          string  "akrual" | "slip_gaji" — jalur finalisasi
  journal_id      string  jurnal finalisasi: `incentive_accrual` hidup, atau jurnal gaji `payroll_run` (mode tanpa
                          akrual / komisi slip 0); "" = bulan difinalkan tanpa jurnal (akrual bertotal 0)
  finalized_at    string  ISO UTC — saat ANGKA yang difinalkan dihitung (R19): `computed_at` slip (buat / hitung ulang
                          proses gaji) atau hitung mesin saat akrual; ditimpa HANYA bila finalisasi lama sudah tidak
                          berlaku (jurnalnya void / dibalik) saat catatan ditulis
  recorded_at     string  ISO UTC — finalisasi terakhir
  recorded_by     string  nama pemfinal

ℹ️ UNIK per (entity_id, sales_id, period) — indeks wajib `uq_commission_carry` (PK-14 REQUIRED_UNIQUE_INDEXES).
   Setiap finalisasi = upsert (tidak pernah basi). Bulan bayar "final sebelum batal/tutup sisa" (R16) =
   `finalized_at` < waktu peristiwa dan catatan berlaku.
ℹ️ Catatan berlaku (`catatan_berlaku`) bila `journal_id` kosong atau jurnalnya tidak `void` dan belum dibalik (anulir
   proses gaji membalik jurnal gaji); tidak berlaku → saldo & status final bulan itu tidak dibaca sampai difinalkan lagi.
⚠️ JANGAN BUAT: commission_carry, carry_balances, commission_deductions (sebagai koleksi); saldo TIDAK disimpan di
   `commission_period_rules.sales[]`.
```

### cash_holdings + cash_deposits  [PM-T4 — tunai yang diterima sales dicatat sebagai titipan sampai disetor]

Bila PT memilih `pembayaran.sales_terima_tunai = titipan` (bawaan `kas_langsung` = perilaku lama), kwitansi tunai yang
dicatat orang tanpa izin `cash.create` tidak membuat kas: piutang tetap turun (alokasi kwitansi biasa), uangnya tercatat
di sini. `dilarang` = 403. Logika: `services/cash_holding_service.py`. Kedua koleksi ber-PT (`entity_scope`).

```
cash_holdings — satu per kwitansi titipan (id `cth_` + id kwitansi tanpa awalan; `$setOnInsert`), nomor `TTP-` per PT
  id, number, entity_id                PT kwitansi
  holder_user_id, holder_name          pencatat kwitansi = pemegang uang
  receipt_id, receipt_number, customer_id, customer_name
  amount                               uang baru kwitansi (tetap)
  deposited_amount                     sudah disetor — naik HANYA lewat penerimaan setoran (syarat ≤ amount − alokasi)
  deposit_ids[]                        setoran yang sudah diterapkan (penanda: ulang tidak menggandakan)
  status                               dipegang · sebagian_disetor · disetor · batal
  received_at, due_at                  waktu terima (= tanggal kwitansi); batas setor saat dibuat ("" = PT tanpa tenggat)
  gl_status, gl_error, gl_failed_at, journal_entry_id, je_id   jurnal titipan (P3; jenis Posting Gagal `cash_holding`)
  void_gl_status …                     hanya kompensasi kwitansi gagal lahir
  voided_at, voided_reason
cash_deposits — setoran, id `cdp_…`, nomor `STT-` per PT (`STR-` sudah dipakai setoran kewajiban gaji PK-22)
  id, number, entity_id, holder_user_id, holder_name, amount, note
  allocations[] {holding_id, holding_number, receipt_number, amount}   tanpa pilihan = titipan tertua lebih dulu
  status                               diajukan · diterima · ditolak · dibatalkan
  receive_intent {status pending|done, account_id, cash_txn_id, by, by_id, at, done_at}   NIAT penerimaan (id kas tetap)
  account_id, account_snapshot, received_by, received_by_id, received_at
  cash_txn_id                          kas masuk `ref_type: cash_deposit` (Dr kas rekening / Cr 1-1280 lewat `contra_account_code`)
  gl_status, gl_error, journal_entry_id   jurnal kas setoran (jenis Posting Gagal `cash_deposit`)
  decided_by(_id), decided_at, decision_reason   tolak / batal
```

Jurnal: titipan = Dr `kas_bank.piutang_karyawan` (1-1280) / Cr sisi kredit jurnal kas kwitansi biasa
(`gl_service._receipt_lines`: Piutang untuk bagian yang sudah diakui, Uang Muka Pelanggan untuk sisanya), sumber
`cash_holding`. Setoran diterima = jurnal kas biasa. Indeks: `cash_holdings.uq_holding_receipt` (unik `receipt_id`,
wajib-ada), `(entity_id, holder_user_id, status)`, `(entity_id, status, received_at)`; `cash_deposits (entity_id, status,
created_at)`, `(entity_id, holder_user_id, status)`. Invarian INV-TTP-01 (`verify_data_integrity.py` lapisan `titipan`):
per PT Σ (amount − deposited_amount) titipan tidak batal = Σ debit 1-1280 jurnal `cash_holding` − Σ kreditnya di
`cash_holding_reversal` − Σ kredit 1-1280 jurnal kas `cash_deposit`; pembangun ulang `hitung_ulang_disetor`.
⚠️ JANGAN BUAT: titipan_sales, sales_cash, setoran (sebagai koleksi).

### bank_accounts  [EPIC7-B IMPLEMENTED — Kas & Bank multi-akun + rekonsiliasi]
Koleksi kanonik `bank_accounts` (prefix `bank_`). Master akun kas/bank; mutasi tetap
di `cash_transactions` (SSOT kas) dgn field opsional `account_id`.
```
Collection:  bank_accounts                Prefix: bank_
Router:      routers/bank.py
Service:     services/bank_service.py
Component:   features/finance/BankAccountsView.jsx
Key Fields:
  id                string  prefix "bank_"
  name              string  nama tampilan akun
  account_type      enum    bank | cash
  bank_name         string  nama bank (kosong utk cash)
  account_number    string  no rekening
  entity_id         string  FK entities.id | "all"
  opening_balance   float   saldo awal
  currency          string  default IDR
  is_active         bool
  created_at / updated_at
  — PM-T1 (K-34): field atas nama, peruntukan, cara bayar, bawaan per PT —
  holder_name               string  atas nama ("" = belum diisi)
  purposes                  list    penerimaan_pelanggan · pembayaran_pemasok · gaji · operasional
  payment_method_codes      list    kode `payment_methods` yang dilayani (bank: ber-rekening bank; kas: tunai)
  default_receiving_methods list    rekening ini bawaan penerimaan PT-nya untuk cara bayar itu
                                    (indeks wajib uq_default_receiving: unik (entity_id, kode), parsial ".0 ada")
  show_on_documents         bool    tampil di dokumen pelanggan (wajib atas nama + nomor, jenis bank)
  Rekening lama tanpa field ini dibaca dengan nilai awal (`bank_service.bidang_efektif`); disimpan saat rekening PT
  itu ditulis lagi, atau lewat `scripts/blueprint/pmt1_isi_rekening.py --terapkan` (bawaan lapor; data nyata = H3).
  Field peka (nomor, bank, atas nama, peruntukan, cara bayar, bawaan, tampil di dokumen, aktif) + rekening baru
  mengikuti `kontrol.ubah_rekening.*` → `bank_account_changes`.

Saldo akun (derived) = opening_balance + Σ(in) − Σ(out) cash_transactions
  posted (status≠void) dengan account_id = akun tsb.
Rekonsiliasi (PK-21): saldo terekonsiliasi & "belum dicocokkan" diturunkan dari
  cash_transactions.reconciled_amount (`bank_recon_service.txn_reconciled`), bukan dari tanda tersimpan.
ℹ️ Endpoint: GET /api/bank-accounts, POST /api/bank-accounts,
  PATCH /api/bank-accounts/{id}, GET /api/bank-accounts/{id}/ledger. RBAC: permission "cash" (admin/manager).
  PM-T1: GET /api/bank-accounts/receiving?entity_id=&method= (salah satu `order.create`, `ar_receipt.create`,
  `cash.view`; tanpa saldo) — rekening penerima uang pelanggan per PT & cara bayar, `is_default`.
  POST /api/cash-transactions/{id}/reconcile — PK-21: DIMATIKAN, selalu 410 (sesudah cek izin `cash.create`
  + entitas); tanda manual ya/tidak tidak ada lagi.
⚠️ JANGAN BUAT: bank, banks, accounts, rekening (sebagai koleksi).
```

### bank_statement_lines  [R6.1 IMPLEMENTED — Bank Reconciliation otomatis]
Koleksi baru `bank_statement_lines` (prefix `stmtline_`, batch `stmtbatch_`). Mutasi
rekening koran yang diimpor untuk direkonsiliasi terhadap `cash_transactions` (SSOT kas).
**GL-SAFE**: rekonsiliasi TIDAK mengubah jurnal terposting — hanya MENAUTKAN
statement line ↔ cash_transaction + menandai `reconciled`.
```
Collection:  bank_statement_lines        Prefix: stmtline_ (import_batch: stmtbatch_)
Router:      routers/bank_reconciliation.py
Service:     services/bank_recon_service.py
Component:   features/finance/BankReconciliationView.jsx (Keuangan → Rekonsiliasi Bank)
Key Fields:
  id                string  prefix "stmtline_"
  bank_account_id   string  FK bank_accounts.id
  entity_id         string  FK business_entities.id
  stmt_date         string  YYYY-MM-DD (tanggal mutasi)
  amount            float   >0 (nilai absolut)
  direction         enum    in | out
  description       string  keterangan mutasi
  ref               string  referensi (no. dok/invoice) utk heuristik match
  external_id       string  id unik dari bank (dedupe kuat bila tersedia)
  status            enum    unmatched | matched | ignored | holding   (holding = FASE G-8)
  matched_txn_id    string  FK cash_transactions.id (bila matched 1:1)
  matched_txn_ids[] string  FASE G-8 — daftar transaksi tertaut (split 1:N / gabung N:1)
  allocations[]     object  FASE G-8 — {txn_id, amount} Σ == amount baris (INV-BNK-01)
  match_kind        enum    FASE G-8 — 1:1 | 1:N | N:1
  score             float   FASE G-8 — skor berbobot pencocokan (0..100+)
  score_explain[]   object  FASE G-8 — {label, points} alasan skor yang dibaca manusia
  suggestions[]     object  FASE G-8 — usulan berperingkat (pita 60..79) belum ditautkan
  counterparty      string  FASE G-8 — nama pihak hasil tebakan parser
  desc_key          string  FASE G-8 — sidik jari berita transfer (untuk aturan belajar)
  holding           object  FASE G-8 — {cash_txn_id, cash_number, je_id, je_number, at, by, note}
  holding_allocated[] object FASE G-8 — {order_id, amount, je_id, reason_code, by, at}
                     PK-15 — + id (`bha_…`, bagian kunci jurnal `<id baris>:<id alokasi>`), status
                     pending|applied|done (butir lama tanpa status = done), gl_status posted|failed, gl_error,
                     je_number, order_number, outstanding_after. `sales_orders.payments[].alloc_id` = id alokasi
                     (metode `bank_holding`). Sisa tersedia = holding_remaining − Σ butir pending.
  holding_remaining float   FASE G-8 — sisa titipan belum dialokasikan (INV-BNK-03)
  ai_card_id        string  AG-T3 — catatan cocok dari kartu tindakan asisten (dicocokkan di layar → field dihapus);
                     juga `holding_allocated[].ai_card_id` untuk alokasi titipan dari kartu
  format_id         string  FASE G-8 — FK bank_statement_formats.id (template pembaca)
  pay_code_hits[]   object  PM-T3 — kode bayar (PM-T2, `payment_codes`) milik PT mutasi yang ditemukan di berita +
                     referensi saat impor: {code, order_id, order_number, customer_id}. Mutasi lama tanpa field ini
                     dihitung di memori saat dibaca (tidak ditulis). Skor: kode menunjuk pesanan yang dialokasi kwitansi
                     di balik kas → nominal sama = minimal ambang otomatis; nominal beda = usulan saja (tidak otomatis)
  match_type        enum    auto | manual | charge | dokumen | auto_receipt …  (G3-E1: `charge` = dicatat langsung
                     dari baris — biaya bank, bunga, biaya, pendapatan lain, prive; `dokumen` = tertaut ke kas dokumen
                     yang dibuat dari baris — Pindah Dana, Setor pajak, setoran gaji)
  charge            object  FASE G-8 / G3-E1 — {kind, jenis, label, cash_txn_id, cash_number, je_id, je_number,
                     account_code, account_name, note, lampiran[], at, by, diajukan_oleh(_id), disetujui_oleh(_id),
                     disetujui_pada}; kas `ref_type="bank_statement_line"`, `seq` per jenis
  dari_mutasi       object  G3-E1 — {jenis, label, doc_type fund_transfer|tax_remittance|statutory_remittance|vendor_bill
                     (G6-C RB-2: jenis tagihan_biaya_baru — tagihan biaya dibuat & dibayar dari baris), doc_id,
                     doc_number, cash_txn_id, cash_number, status proses|menunggu_persetujuan|tertaut, generasi,
                     pasangan_dari (baris pasangan Pindah Dana), at, by}; `{}` sesudah dilepas/dibatalkan
  catat_generasi    int     G3-E1 — naik tiap pencatatan dokumen dibatalkan (id dokumen tetap dari baris + generasi)
  catat_riwayat[]   object  G3-E1 — pencatatan dokumen yang dibatalkan (+ alasan, dibatalkan_oleh, dibatalkan_pada)
  ajuan_catat       object  G3-E1 — pengajuan di atas `kontrol.catat_mutasi` (tanpa kas): {id `cdma_…`, status
                     menunggu, jenis, label, account_code, account_name, akun_dipilih, nominal, note, lampiran[],
                     dua_orang, diajukan_oleh(_id), diajukan_pada}; dicabut saat disetujui/ditolak/dibatalkan
  ajuan_catat_riwayat[] object G3-E1 — pengajuan yang diputus (+ status disetujui|ditolak|dibatalkan, diputus_oleh, alasan)
  lampiran_catat[]  object  G3-E1 — bukti transfer/nota {id `att_…`, filename, content_type, size, path, uploaded_by,
                     uploaded_at} (`bank.catat_mutasi_lampiran`)
  saga_lock         object  klaim atomik `book_charge`/`catat_mutasi` (atomic_claim)
  matched_at / matched_by / import_batch / created_at / updated_at
Auto-match:  1:1 line↔txn (akun sama, arah sama, |Δamount| ≤ toleransi,
             |Δtanggal| ≤ window hari; prioritas ref cocok lalu tanggal terdekat).
             Idempotent: hanya proses line unmatched & txn reconciled≠true.
Efek match:  cash_transactions.reconciled_amount += alokasi (bersyarat ≤ amount) dan turunannya
             (reconciled, reconciled_at, matched_line_ids, matched_line_id) dalam SATU pembaruan ber-pipeline.
             Unmatch (PK-21): klaim baris `match_lock` (status matched) → pengurangan bersyarat
             reconciled_amount ≥ alokasi − 0,01 per alokasi → baris unmatched; kalah klaim = 409 (append-only;
             GL tak berubah, kecuali baris biaya bank: kas void + jurnal dibalik sesudah klaim).
  match_lock / match_lock_at  string  kunci operasi cocok/lepas (basi > 10 menit boleh diambil alih)
Endpoints:   POST /api/bank-reconciliation/import · POST /api/bank-reconciliation/auto-match ·
             GET /api/bank-reconciliation/lines · GET /api/bank-reconciliation/summary ·
             POST /api/bank-reconciliation/lines/{id}/match|unmatch|ignore ·
             G3-E1: GET …/lines/{id}/catat-pilihan · POST …/lines/{id}/catat · …/catat/setujui|tolak|batal-ajuan|batal ·
             POST|GET|DELETE …/lines/{id}/lampiran[/{att_id}]
RBAC:        permission "cash" (admin/manager); G3-E1 "bank_line" post|approve (catat langsung & orang kedua),
             jenis dokumen = izin dokumennya (`services/bank_line_booking_service.IZIN`).
⚠️ JANGAN BUAT: bank_statements, rekening_koran, statements, reconciliations,
   fin_bank_statements, fin_reconciliation_sessions — gunakan bank_statement_lines.
```

### bank_statement_formats + bank_match_rules  [FASE G-8 IMPLEMENTED — parser multi-bank & aturan belajar]
Dua koleksi pendukung rekonsiliasi bank. **Keduanya SCOPED** (`entity_id`) bersama
`bank_statement_lines` — sebelum FASE G-8 mutasi bank TIDAK ter-scope sehingga user PT-A
cukup mengirim `bank_account_id` PT-B untuk membacanya (ditutup + POC bukti-merah).
```
Collections: bank_statement_formats (prefix bsf_) · bank_match_rules (prefix bmr_)
Router:      routers/bank_reconciliation.py
Services:    services/bank_statement_parser.py (murni, tanpa DB) · services/bank_recon_service.py
Components:  features/finance/bank/ReconFormatsPanel.jsx · ReconRulesPanel.jsx
Config:      config_catalog_bank.py (grup `bank` di Pusat Pengaturan)

bank_statement_formats — TEMPLATE cara membaca rekening koran (bisa dibuat user):
  id                string  prefix "bsf_"
  entity_id         string  FK business_entities.id  (SCOPED)
  name              string  nama template
  bank_code         string  bca | mandiri | bni | bri | permata | generic | custom
  file_kind         enum    csv | mt940 | ofx
  delimiter         string  pemisah kolom CSV
  has_header        bool    baris pertama header?
  skip_rows         int     baris awal yang dilewati
  decimal_style     enum    auto | id (1.234.567,89) | en (1,234,567.89)
  date_format       string  auto | dd/mm/yyyy | dd-mm-yyyy | yyyy-mm-dd | yyyymmdd | yymmdd
  columns           object  {date, description, ref, amount, amount_in, amount_out,
                            direction, balance, external_id} → NAMA header ATAU indeks kolom
  in_markers[] / out_markers[]  penanda arah dana (mis. CR/DB, K/D)
  header_signature[]  tanda tangan untuk DETEKSI OTOMATIS template
  builtin           bool    preset bawaan (5 bank + MT940 + OFX), boleh disalin & diubah
  active            bool    hapus = nonaktifkan (bukan hilang)

bank_match_rules — aturan hasil PEMBELAJARAN dari pencocokan manual:
  id                string  prefix "bmr_"
  entity_id         string  FK business_entities.id  (SCOPED)
  bank_account_id   string  FK bank_accounts.id
  desc_key          string  sidik jari berita transfer (angka dibuang)
  direction         enum    in | out
  counterparty      string  nama pihak hasil tebakan parser
  sample_desc       string  contoh berita transfer asli
  hits              int     berapa kali pola ini dicocokkan manual
  status            enum    suggested | active | rejected
  created_by / decided_by / decided_at / created_at / updated_at

Aturan HANYA ditawarkan (status `suggested`) setelah pola sama dicocokkan manual
`bank.rule_learn_after` kali (bawaan 3×) dan baru berlaku setelah MANUSIA menyetujui
(`activate`). Aturan aktif menambah `bank.rule_bonus_score` poin pada skor pencocokan.
Endpoints:   GET/POST /api/bank-reconciliation/formats · DELETE .../formats/{id} ·
             POST /api/bank-reconciliation/preview · POST .../import-file ·
             GET /api/bank-reconciliation/rules · POST .../rules/{id}/decide
RBAC:        permission "cash" (admin/manager).
⚠️ JANGAN BUAT: bank_formats, statement_templates, bank_rules, match_rules — gunakan
   bank_statement_formats & bank_match_rules.
```

### contra_bons  [FASE G-7 IMPLEMENTED — Kontrabon / siklus tukar faktur supplier]
Supplier tekstil tidak ditagih per surat jalan: mereka datang **sekali per siklus** membawa
setumpuk faktur, lalu terjadi ritual **tukar faktur** (faktur supplier ditukar tanda terima
kami, pembayarannya dijadwalkan). Satu kontrabon menggabungkan BANYAK `vendor_bills` satu
supplier menjadi **satu tanda terima + satu pembayaran**, berikut potongan terstruktur yang
menunjuk dokumen nyata. **SCOPED** (`entity_id`) — kontrabon PT lain tidak terlihat (403).
```
Collection:  contra_bons                Prefix: cbn_   Nomor: <ENT>/CB-#####
Router:      routers/contra_bons.py
Services:    services/contra_bon_service.py   (siklus, potongan, 3-way, pembayaran)
             services/contra_bon_reminder.py  (jadwal tukar faktur + pengingat H-n)
             services/contra_bon_scan.py      (pemeriksa INV-CB-01..04)
Components:  features/purchasing/contrabon/ContraBonsView.jsx · ContraBonListTable.jsx ·
             ContraBonDetailPanel.jsx · ContraBonParts.jsx · ContraBonCreateWizard.jsx ·
             UnbilledReceiptsTab.jsx · ExchangeSchedulesTab.jsx · ExchangeScheduleModal.jsx ·
             DeductionModal.jsx · DecisionModal.jsx · PayModal.jsx ·
             PaymentScheduleModal.jsx · ReasonNoteModal.jsx · contraBonApi.js
             (jembatan G-8: features/finance/bank/ReconContraBonModal.jsx)
Config:      config_catalog_contrabon.py (grup `kontrabon` di Pusat Pengaturan — 10 kunci)
Invarian:    INV-CB-01..04 (scripts/verify_data_integrity.py lapisan `contrabon`)
Job:         contra_bon_reminder (harian 07:30 WIB, services/scheduler_service.py)
PDF:         doc_type `contra_bon` → "Tanda Terima Kontrabon" (esignable)

  id                string  prefix "cbn_"
  number            string  <ENT>/CB-##### (sequence atomik number_sequences, doc_type CB)
  entity_id         string  FK business_entities.id  (SCOPED)
  supplier_id       string  FK suppliers.id · supplier_name/code/npwp/supplier_pic snapshot
  cycle_date        string  tanggal tukar faktur · due_date: jatuh tempo (dari termin supplier)
  status            enum    draft | submitted | verified | approved | scheduled_payment |
                            paid | disputed | cancelled
  bills[]           object  {bill_id, bill_number, supplier_invoice_no, po_id, po_number,
                            bill_date, due_date, grand_total, outstanding_at_pick,
                            applied_amount, settled_amount, claim_deduction_info,
                            match:{status, exceptions[], po_status, evaluated_at}}
  deductions[]      object  {id, kind, label, ref_type, ref_id, ref_number, bill_id,
                            exception_key, amount, reason_code, note, posts_gl,
                            gl_journal_id, applied_at, added_by, added_at}
                            kind: purchase_return | supplier_advance | supplier_penalty |
                                  match_variance | other_agreed
  decisions[]       object  {at, by, exception_key, bill_id, action(accept|deduct|dispute),
                            reason_code, reason_label, amount, note, exception_detail}
  totals            object  {bills_total, deductions_total, net_payable, paid_total, outstanding}
  match_summary     object  {status, exceptions_count, pending_count, pending_keys[],
                            exceptions_value}
  schedule          object  {planned_payment_date, method, bank_account_id, notes}
  payments[]        object  {id, amount, method, cash_type, cash_txn_id, cash_txn_number,
                            bank_account_id, bank_line_id, notes, paid_by, paid_at,
                            allocations[]}
  policy_snapshot   object  toleransi & ambang yang berlaku saat dokumen dibuat
  timeline[]        object  {at, event, label, actor, note}
  refs[]            object  relasi dokumen dua arah (FASE G-4)
  created_by / created_by_id / created_at / updated_at · submitted_* verified_* approved_*
  paid_at · disputed_at · dispute_reason_code · dispute_note · cancelled_at · cancel_note

PK-05 — field tambahan: `version` (bilangan; simpan berprasyarat versi, kalah → 409), `gl_status`/`gl_error`
(jurnal potongan; panel Posting Gagal jenis `contra_bon`), `payments[].payment_intent_id`.

### journal_proposals  [KF-T6 — jurnal manual yang menunggu orang kedua]
Bila `kontrol.jurnal_manual.min_orang` PT itu = "2" (atau nilai jurnal di atas `kontrol.jurnal_manual.batas_nominal`),
`POST /api/gl/journal` memvalidasi isi + periode (`gl_service.create_manual_entry(hanya_periksa=True)`) lalu menyimpan
USULAN (202 `menunggu_orang_kedua`); tidak ada baris `journal_entries`. Orang lain yang berwenang menyetujui → jurnal
diposting lewat `create_manual_entry` (periode diperiksa ulang) dengan `created_by` = pengusul, `approved_by` = penyetuju.
**SCOPED** (`entity_id` = PT buku). Dataset Pusat Export `journal_proposals`.
```
Collection:  journal_proposals          Prefix: jprop_
Router:      routers/gl.py              (GET /gl/journal-proposals?status=, POST {id}/approve, POST {id}/reject)
Service:     services/journal_proposal_service.py  (ajukan, daftar, setujui, tolak)
Index:       uq_id (unik) · (entity_id, status, proposed_at)

  id · entity_id · payload (isi JournalEntryCreate) · total_debit
  status            pending | posting (klaim sementara) | posted | rejected
  proposed_by_id · proposed_by · proposed_at · decided_by_id · decided_by · decided_at
  reject_reason · journal_id · journal_number · updated_at
```
`journal_entries` jurnal manual dua orang mendapat `created_by_id`, `approved_by`, `approved_by_id`, `approved_at`,
`proposal_id`.

### ap_payment_intents  [PK-05 — niat bayar hutang: satu pintu bayar faktur pemasok & kontrabon]
Setiap pembayaran hutang (faktur langsung, kontrabon, kontrabon dari mutasi bank) lahir sebagai NIAT dengan id tetap
dari kunci idempotensi. Langkahnya berurutan dan masing-masing idempoten: periksa (tanpa tulis) → niat → faktur → kas →
dokumen kontrabon → jurnal (tahan-gagal) → selesai. **SCOPED** (`entity_id` = PT dokumen sasaran).
```
Collection:  ap_payment_intents         Prefix: apn_ (apn_ + 24 heksa SHA-256 dari kind|target_id|kunci)
Router:      routers/ap_payments.py     (GET pending, GET accounts, POST {id}/resume, POST {id}/cancel)
Service:     services/ap_payment_service.py  (pay_payable, resume, cancel, repost_journals)
Index:       uq_id (unik) · (kind, target_id, status) · (entity_id, status, created_at)

  id · entity_id · kind (vendor_bill | contra_bon) · target_id · target_number
  request_hash      SHA-256 nominal|tanggal|rekening|metode — kunci sama + isi beda → 409
  amount · advance_amount · deduction_total · paid_at · bank_account_id · cash_type · method · notes · bank_line_id
  allocations[]     {bill_id, bill_number, amount, source(deduction|cash), payment_entry_id (pay_<24 heksa>_<n>), applied_at}
  deductions[]      {deduction_id, kind, amount, posts_gl, journal_id, label}
  cash_txn_id / cash_txn_number · advance_cash_txn_id / advance_cash_txn_number  (cash_<24 heksa>, …a)
  status            pending | done | cancelled      step: intent | bills | cash | document | journal
  gl_status/gl_error · lock_token · error · attempts · variance_decision_id · created_* · updated_at · done_at
```
`cash_transactions` mendapat `payment_intent_id` dan selalu `account_id` untuk kas bayar hutang. `vendor_bills`: indeks
unik parsial `uq_supplier_invoice` (entity_id, supplier_id, supplier_invoice_no) untuk status aktif.

suppliers.invoice_exchange (BUKAN koleksi baru — jadwal adalah ATRIBUT supplier):
  {mode: none|weekly|biweekly|monthly, weekday 0..6, day_of_month 1..28, pic_name,
   notes, anchor_date, updated_by, updated_at}

ATURAN YANG DIJAGA:
  * Satu `vendor_bill` hanya boleh berada di SATU kontrabon belum `cancelled`, dan
    Σ `applied_amount` atas satu faktur ≤ `grand_total` (INV-CB-01).
  * `net_payable == Σ bills.applied_amount − Σ deductions.amount` (≥ 0); kontrabon `paid`
    → `Σ payments.amount == net_payable` (INV-CB-02).
  * Setiap pengecualian 3-way DI LUAR toleransi wajib punya keputusan berlabel sebelum
    status melewati `verified` (INV-CB-03).
  * Satu dokumen potongan (`purchase_return`/`ap_advance`) hanya boleh dipakai di SATU
    kontrabon belum `cancelled`; potongan klaim makloon yang sudah menempel di faktur
    DITOLAK jadi potongan kontrabon (INV-CB-04) — kalau tidak, hutang berkurang dua kali.
  * Pembuat kontrabon TIDAK boleh menyetujui kontrabonnya sendiri; di atas
    `contra_bon.approval_threshold_rupiah` wewenangnya naik ke `high_value_approval_role`.
Jurnal potongan saat kontrabon DIBAYAR (services/gl_service.post_contra_bon_deduction):
  purchase_return  : TIDAK ada jurnal baru (Dr 2-1100 / Cr 1-1300 sudah lahir saat retur
                     disetujui) — di kontrabon ia jadi pelunasan NON-KAS pada faktur
  supplier_advance : Dr 2-1100 / Cr 1-1400      supplier_penalty : Dr 2-1100 / Cr 4-9300
  (Kas & Bank 4: akun uang muka pemasok = `gl_service.akun_uang_muka_pemasok(PT)` — 1-1400 sebelum PT pindah, akun
   pemetaan `hutang.uang_muka_pemasok` (bawaan 1-1410, akun kontrol) sesudahnya.)
  match_variance   : Dr 2-1100 / Cr 2-1150      other_agreed     : Dr 2-1100 / Cr 4-9000
Pembayaran        : SATU `cash_transactions` (ref_type `contra_bon`, nomor kontrabon di
                    deskripsi → langsung jadi kandidat Rekonsiliasi Bank G-8)
Endpoints:   GET /api/contra-bons · .../meta · .../summary · .../status-counts ·
             .../prepare · .../unbilled-receipts · .../exchange-schedules ·
             .../bank-line-candidates/{line_id} · GET .../{id} · .../{id}/receipt ·
             POST /api/contra-bons · .../{id}/deductions · DELETE .../deductions/{ded_id} ·
             POST .../{id}/decide · submit · verify · approve · schedule · pay ·
             pay-from-bank-line/{line_id} · dispute · cancel · POST .../run-reminder ·
             PUT /api/suppliers/{supplier_id}/invoice-exchange
RBAC:        permission "contra_bon": view · create · update · verify · approve · pay
             (warehouse: view saja — mereka pemilik jawaban "GR belum ditagih",
              tetapi tidak memutus uang)
⚠️ JANGAN BUAT: contrabons, contra_bon_items, invoice_exchanges, supplier_cycles,
   contra_bon_deductions — gunakan `contra_bons` (potongan & jadwal sudah inline).
```

### interco_transactions + interco_accounts + interco_settlements  [FASE G-6 IMPLEMENTED — Transaksi Antar Entitas (jual-beli antar-PT)]
PK-06 — field tambahan: `interco_transactions` dan `interco_returns` (tiap dokumen = satu sisi) `gl_status`
(`pending|posted|failed|not_required`), `gl_error`, `gl_journal_id`; `interco_transactions.settlement_ids`.
`interco_settlements`: `status` `pending|posted|cancelled`, `gl_status_payer/_payee`, `gl_error_payer/_payee`,
`gl_journal_id_payer/_payee`, ringkasan `gl_status`/`gl_error`, `payer_account_id`, `payee_account_id`, `cash_out_id`,
`cash_in_id`, `idempotency_key`, `cancel_reason`, `applied[].applied_at`, `applied[].previous_status`. Jurnal kembar lewat
`services/twin_journal.py` (`preflight_twin`, `post_twin`); panel Posting Gagal jenis `interco_transaction`,
`interco_return`, `interco_settlement_payer`, `interco_settlement_payee`.
G1-F — pembatalan transaksi terkonfirmasi: `interco_transactions.gl_status_batal` (`pending|posted|failed`), `gl_error_batal`,
`gl_journal_id_batal` (jurnal pembalik `{pair}:{jenis}:reversal`; panel Posting Gagal jenis `interco_cancel`). Dokumen
`gl_status: pending` yang berjurnal = prosesnya terhenti, ikut tampil di panel.
PK-30 — field tambahan `interco_transactions` (kedua dokumen kembar): `items[].quantity_ordered` (jumlah pesanan semula,
diisi saat penyesuaian panjang; `quantity`/`line_subtotal` = nilai aktual), `length_adjustment` `{transfer_id,
from_subtotal, to_subtotal, delta_subtotal, delta_tax, delta_total, lines[{product_id, from_qty, to_qty}], by, at}` (ada =
sudah disesuaikan, penanda aman-diulang), `gl_status_adj`/`gl_error_adj`/`gl_journal_id_adj` (jurnal
`{pair}:adj:seller|buyer`; panel Posting Gagal jenis `interco_adj`), `terms_override` `{by, by_id, reason, at,
pricing_mode {standar, dipakai}|null, ppn_mode {standar, dipakai}|null, lines[{product_id, standard_price|null,
used_price}]}`, `seller_is_pkp`/`buyer_is_pkp` (potret PKP saat dibuat), `tax_warning` (`pembeli_non_pkp` | ""). Tanpa
migrasi. Kunci `antar_entitas.selisih_panjang` (PT penjual). Jalur `POST /api/transfers/inter-company` ditutup (410).
Antar-PT itu **jual-beli**, bukan pindah gudang: PT KSC menjual kain ke CV Kanda dengan
**harga internal dari kontrak** dan mengambil **margin**; keduanya PT terpisah dengan buku,
pajak, dan pelanggan sendiri. Satu transaksi lahir sebagai **DOKUMEN KEMBAR** (satu di tiap
PT, saling menunjuk lewat `pair_id`) sehingga isolasi lintas-PT TIDAK dilonggarkan. Barang
fisiknya tetap berjalan lewat **tugas gudang** (`warehouse_transfers` ber-`interco_pair_id`)
— dan justru karena itu jurnal at-cost M-3 DILEWATI supaya tidak dobel. **SCOPED** (`entity_id`).
```
Collections: interco_transactions  Prefix: ict_   Nomor: <ENT>/IC-#####   (2 dokumen per pair)
             interco_accounts      id: ica_{from}_{to}   (saldo per pasangan PT, proyeksi)
             interco_settlements   Prefix: ics_   Nomor: <ENT>/ICS-#####  (netting)
Router:      routers/interco.py            (/api/interco/*)
             routers/consolidation.py      (POST /api/consolidation/sync-g6)
Services:    services/interco_service.py       (harga · PPN · siklus · jurnal · saldo · netting ·
                                                jembatan gudang · pembalikan · pair_journal)
             services/consolidation_service.py (eliminasi unrealized profit: create/update/remove)
             services/roll_service.py          (execute_ownership_transfer + lot pindah pemilik)
Components:  features/finance/interco/IntercoView.jsx · IntercoCreateModal.jsx ·
             IntercoSettlementModal.jsx · IntercoDetailPanel.jsx · IntercoCancelModal.jsx ·
             InternalContractWizardModal.jsx · intercoApi.js
             (eliminasi: features/finance/GroupConsolidationView.jsx)
Config:      config_catalog_interco.py (grup `antar_entitas` — 8 kunci; `ppn_mode`, `selisih_panjang` ber-scope PT)
Invarian:    INV-IC-01..06 (scripts/verify_data_integrity.py lapisan `interco`)
POC:         backend/tests/test_g6_poc.py (21 skenario, bukti-merah, nol residu)
Doc types:   `interco_transaction` & `interco_settlement` terdaftar di doc_refs_service (G-4)
Akun GL:     1-1250 IC-AR · 2-1250 IC-AP · 1-1310 **Persediaan Dalam Perjalanan (Antar-PT)** ·
             1-1300 Persediaan · 4-1000 Pendapatan · 5-1000 HPP · 2-1200/1-1500 PPN

interco_transactions:
  id                string  prefix "ict_"          pair_id  string  prefix "icp_" (dokumen kembar)
  number            string  <ENT>/IC-##### (sequence per entitas)
  entity_id         string  SCOPE = PT pemilik dokumen ini
  role              enum    seller | buyer         counterpart_id / counterpart_number
  seller_entity_id / seller_entity_name · buyer_entity_id / buyer_entity_name
  items[]           object  {product_id, sku, product_name, quantity, unit, unit_price,
                            price_source(fixed_price|at_cost|cost_plus_pct|override),
                            contract_id, line_subtotal, notes}
  subtotal / tax_apply / tax_rate / tax_amount / grand_total / settled_amount
  pricing_mode      enum    fixed_price | at_cost | cost_plus_pct   (bawaan dari config)
  ppn_mode          enum    ikut_pkp | tanpa_ppn | dengan_ppn       (scope PT)
  status            enum    draft | confirmed | shipped | received | invoiced | settled |
                            disputed | cancelled
  doc_date / due_date / notes
  warehouse_transfer_id / warehouse_transfer_code / warehouse_transfer_status
                            (jembatan US8: waiting_approval | completed | cancelled)
  timeline stamp    created_at/by · confirmed_at/by · shipped_at/by · received_at/by ·
                    invoiced_at/by · settled_at · cancelled_at/by · cancel_reason
  refs[]            object  relasi dokumen dua arah (FASE G-4)

interco_accounts (PROYEKSI — jangan pernah $inc, selalu hitung ulang):
  id ica_{from}_{to} · entity_id (SCOPE) · from_entity_id/name · to_entity_id/name
  role enum receivable|payable · open_count · gross_amount · settled_amount · outstanding
  aging_days · reminder_active (dari `antar_entitas.settlement_reminder_days`) · updated_at

interco_settlements:
  id ics_ · number <ENT>/ICS-##### · entity_id = PT pembayar (SCOPE)
  payer_entity_id/name · payee_entity_id/name · settle_date · method netting|transfer|cash
  applied[]  {interco_id, counterpart_id, pair_id, number, counterpart_number, grand_total,
              previous_settled, applied_amount}
  total_applied · status posted · notes · created_by/at

ATURAN YANG DIJAGA:
  * Harga `fixed_price` WAJIB dari kontrak internal aktif (`supplier_contracts` dengan
    `partner_kind="entity"`, `partner_id` = PT pembeli, `product_id` = barang). Tidak ada
    kontrak → transaksi DITOLAK dengan kalimat menuntun (sistem TIDAK menebak harga).
  * Jurnal saat DIKONFIRMASI: penjual `Dr 1-1250 / Cr 4-1000 (+2-1200)`; pembeli
    `Dr 1-1310 (+1-1500) / Cr 2-1250`. Jurnal saat BARANG BERPINDAH: penjual
    `Dr 5-1000 / Cr 1-1300` (biaya nyata roll yang keluar); pembeli `Dr 1-1300 / Cr 1-1310`.
    (INV-IC-01 · INV-IC-06 · menutup drift GL↔subledger)
  * `IC-AR` penjual == `IC-AP` pembeli untuk setiap pasangan PT (INV-IC-02); saldo
    `interco_accounts` == Σ transaksi terbuka − Σ settlement (INV-IC-04).
  * Margin antar-PT WAJIB tereliminasi di konsolidasi selama barang belum terjual keluar —
    dijaga OTOMATIS (`intercompany_eliminations.source_g6_pair_id`, `auto_generated=true`),
    ikut diperbarui saat settlement & dihapus saat pembatalan (INV-IC-03).
  * PPN keluaran penjual == PPN masukan pembeli; mode `tanpa_ppn` → nol di KEDUA sisi (INV-IC-05).
  * Tugas gudang tertaut `interco_pair_id`: jurnal at-cost M-3 TIDAK diposting lagi & roll
    pembeli dinilai ulang ke harga beli internal (INV-IC-06). Satu tugas per transaksi.
  * "Tandai Diterima" DITOLAK bila belum ada tugas gudang selesai (persediaan pembeli tidak
    boleh naik untuk barang yang tidak ada di gudang mana pun).
  * Pembatalan sesudah dikonfirmasi WAJIB ber-alasan (≥5 huruf) → jurnal pembalik
    `{pair}:{sisi}:reversal` di kedua buku + tugas gudang menunggu ikut batal (roll dilepas).
Endpoints:   GET /api/interco/meta · /summary · /transactions · /transactions/{id} ·
             /transactions/{id}/journal · /accounts · /accounts/{from}/{to} · /settlements ·
             /settlements/{id} · /contracts
             POST /api/interco/transactions · .../{id}/confirm|ship|receive|invoice|cancel ·
             .../{id}/warehouse-task · POST /api/interco/settlements ·
             POST /api/consolidation/sync-g6
RBAC:        permission "interco": view · create · update · approve · ship · receive ·
             invoice · cancel · settle   (warehouse: view · ship · receive saja)
⚠️ JANGAN BUAT: intercompany_transactions, interco_docs, interco_balances, ic_settlements,
   internal_price_lists — harga internal hidup di `supplier_contracts` (`partner_kind="entity"`),
   saldo di `interco_accounts`, pelunasan di `interco_settlements`.
```

### finance_cases  [FASE G-9 IMPLEMENTED — Pusat Kasus Keuangan (Finance Exception Desk)]
Antrean **uang yang nyangkut**: salah transfer rekening, masuk rekening pribadi karyawan,
bayar dobel, bayar invoice yang salah, nominal terpotong biaya bank, giro ditolak, dana
tak dikenal, salah PT, kelebihan bayar supplier. **SCOPED** (`entity_id`) — kasus PT lain
tidak boleh terlihat maupun ditutup (403).
```
Collection:  finance_cases              Prefix: fcs_   Nomor: <ENT>/CASE-#####
Router:      routers/finance_cases.py
Services:    services/finance_case_service.py   (siklus, SLA, wewenang, ringkasan)
             services/finance_case_playbooks.py (11 playbook — kesepakatan bisnis)
             services/finance_case_actions.py   (eksekutor: uang benar-benar berpindah)
             services/finance_case_scan.py      (kasus otomatis + pemeriksa INV-CASE)
Components:  features/finance/cases/FinanceCasesView.jsx · CaseInboxTable.jsx ·
             CaseDetailPanel.jsx · CasePlaybookWizard.jsx · CaseCreateModal.jsx
Config:      config_catalog_case.py (grup `kasus` di Pusat Pengaturan — 12 kunci)
Invarian:    INV-CASE-01..03 (scripts/verify_data_integrity.py lapisan `case`)
Job:         finance_case_scan (harian 08:25 WIB, services/scheduler_service.py)

  id                string  prefix "fcs_"
  number            string  <ENT>/CASE-##### (sequence atomik number_sequences)
  entity_id         string  FK business_entities.id  (SCOPED)
  case_type         enum    dana_tak_dikenal | bayar_dobel | salah_rekening_internal |
                            rekening_pribadi_karyawan | pembayar_pihak_ketiga |
                            salah_invoice | selisih_biaya_bank | giro_ditolak |
                            refund_pelanggan | salah_entitas | lebih_bayar_supplier
  title / description string  kalimat manusia (bukan kode)
  amount            float   nominal uang yang dipertaruhkan
  customer_id       string  FK customers.id (opsional)
  supplier_id       string  FK suppliers.id (opsional)
  order_ids[]       string  FK sales_orders.id
  source            object  {kind: bank_holding|bank_line|ar_receipt|vendor_bill|manual,
                             id, label} — asal kasus (deep-link dari layar sumbernya)
  status            enum    open | in_progress | resolved | rejected
  assignee          string  penanggung jawab
  attachments[]     object  {name, path, content_type} — bukti (wajib utk jenis ber-klaim)
  sla_hours         int     dari `case.sla_hours` / `case.sla_hours_high` (nominal besar)
  sla_due_at        string  batas waktu; lewat = TERLAMBAT di inbox
  escalation_level  int     0..2 (naik ke manager lalu admin lewat notifikasi critical)
  reason_code       string  FK amendment_reasons.code (applies_to `finance_case`, G-1)
  reason_label      string  snapshot label alasan
  resolution        object  {action, action_label, effect, produces, amount, note,
                             extra, next_action, auto_resolved, at, by}
  documents[]       object  {kind, id, number, label} — DOKUMEN TURUNAN yang benar-benar
                            lahir: journal_entry · cash_transaction · order_payment ·
                            ar_receipt · penalty · store_credit_entry · supplier_advance ·
                            interco_loan (PK-25 — dokumen antar-PT salah transfer di PT kasus)
  approved_by / approved_at   penyetuju bila nominal >= `case.require_approval_above`
  resolved_by / resolved_at   siapa & kapan kasus ditutup
  auto_source       string  "" | "titipan menganggur" | "kwitansi kembar"
  resolution_intent object  PK-25 — niat penyelesaian: {op_id, action, payload, status: pending|done, started_by,
                            started_at, approver, auto_resolved, steps: {<efek sekali>: {hasil, at}}, last_error,
                            done_at}. `op_id` = "{id kasus}_{aksi}_{jumlah dokumen saat mulai}" (id kas, baris
                            pelunasan, dan nomor kunci jurnal diturunkan darinya). `pending` = efek tersimpan, belum
                            tuntas → `resolve` dengan aksi & isi sama meneruskan, isi lain 409; tutup-tanpa-tindakan 409
  gl_status / gl_error / gl_failed_at / journal_entry_id   PK-18/PK-25 — status jurnal penyelesaian terakhir
                            (posted | failed | not_required); `failed` = panel Posting Gagal jenis `finance_case`
                            (ulang = `resolve` dengan isi niat). Kasus salah PT: juga `gl_status_ic_ap` / `_ic_ar`
                            (+ `gl_error_*`, `gl_journal_id_*`) per sisi jurnal kembar PK-06
  timeline[]        object  {event, label, actor, note, at} — jejak waktu kasus
  refs[]            object  relasi dokumen dua arah (FASE G-4)
  created_by / created_at / updated_at

ATURAN YANG DIJAGA:
  * Kasus `resolved` WAJIB punya dokumen turunan + alasan berlabel + penyelesai
    (INV-CASE-01) — tidak ada "sudah beres kok" tanpa surat.
  * Titipan dana (2-1950) menganggur > `case.holding_case_after_days` WAJIB punya kasus
    terbuka (INV-CASE-02) — uang tak dikenal tidak boleh terlupakan.
  * Playbook `moves_cash=True` WAJIB melahirkan jurnal seimbang (INV-CASE-03). Playbook
    `salah_invoice` dikecualikan DENGAN SENGAJA: realokasi antar pesanan memakai akun GL
    yang sama (1-1200) sehingga jurnal baru justru menyesatkan.
  * Kasus yang sudah melahirkan dokumen TIDAK bisa dibuka ulang (ledger tambah-saja) —
    tindak lanjutnya kasus BARU.
  * PK-25 — penyelesaian = PERIKSA (tanpa tulisan; `finance_case_actions.precheck`, periode SETIAP PT) → NIAT →
    EFEK → JURNAL (`post_durable`; kunci `finance_case` · `{id}:{suffix}:{n}`, kunci lama `{id}:{suffix}` dikenali
    untuk n = 0) → SELESAI. Kasus salah PT: jurnal kembar dua buku (`{id}:ic_ap:{n}` di PT penerima, `{id}:ic_ar:{n}`
    di PT pemilik) + dokumen `interco_loans` `kind="salah_transfer"`.
  * PK-25 — pemindai: kasus `bayar_dobel` untuk kwitansi yang sama tidak lahir lagi bila sudah ada kasus BERSTATUS APA
    PUN atau kwitansinya ber-`ar_receipts.dup_decision`; `dana_tak_dikenal` tetap hanya kasus terbuka.
Akun GL baru: 1-1150 Kas & Bank Transit (pindah-buku) · 1-1280 Piutang Titipan Karyawan.
Endpoints:   GET /api/finance-cases · GET .../playbooks · .../reasons · .../policy ·
             .../stats · GET .../{id} · POST /api/finance-cases ·
             POST .../{id}/assign · .../note · .../resolve · .../reject · .../reopen ·
             POST /api/finance-cases/scan
RBAC:        permission "finance_case": view · create · resolve · admin
             (sales: view+create — melapor & memantau, TIDAK menutup kasus uang)
⚠️ JANGAN BUAT: fin_cases, exception_cases, finance_exceptions, case_files — gunakan
   finance_cases.
```

### fin_fixed_assets + fin_depreciation_entries  [R6.2 IMPLEMENTED — Aset Tetap & Penyusutan]
Master aset tetap + histori penyusutan (straight-line) + disposal (gain/loss). Semua event
diposting ke GL & **idempotent** per sumber.
```
Collections: fin_fixed_assets (prefix fasset_, number FA-##### per entitas)
             fin_depreciation_entries (prefix depe_)
Router:      routers/fixed_assets.py   Service: services/fixed_asset_service.py
             services/fixed_asset_transfer_service.py (PK-23 — pindah antar-PT & pembayarannya)
             services/depreciation_methods.py (G3-E2 — mesin hitung murni lima metode, ruas estimasi, bulan pertama)
Component:   features/finance/FixedAssetsView.jsx (Kas & Aset → Aset Tetap) + FixedAssetsParts.jsx,
             FixedAssetAddDialog.jsx, FixedAssetMethodParts.jsx (G3-E2)
fin_fixed_assets fields:
  id, number, name, category (G3-E2: nama baris pengaturan `aset.kategori` PT — bawaan Peralatan & Mesin|Kendaraan|
                  Inventaris & Perabot Kantor|Bangunan), category_policy (potret baris kategori saat dibuat),
  acquisition_cost, acquisition_date, useful_life_months (TOTAL sejak bulan mulai; ubah estimasi menggantinya),
  salvage_value (nilai sisa yang berlaku), method (G3-E2: straight_line|declining_balance|double_declining|
                  sum_of_years|units_of_production; aset lama = straight_line), method_source (kategori|aset),
  declining_rate_pct (saldo menurun, %/tahun), units_total + unit_label (unit produksi: kapasitas total & satuan),
  usage {"YYYY-MM": {quantity, note, by, at}} (unit produksi; periode yang sudah diklaim/disusutkan terkunci),
  depreciation_start_period (G3-E2 — bulan pertama dipotret menurut `aset.bulan_pertama`; aset lama tanpa field =
                  bulan perolehan), first_month_rule {rule, cutoff_day},
  estimate_changes [{rev, effective_period, months_done, book_value, accumulated, units_used, before{…}, after{…},
                  reason, by, at}] (ruas ubah estimasi prospektif) + estimate_rev (revisi masukan nominal — naik saat ubah estimasi,
                  PATCH isian penyusutan sebelum penyusutan pertama, catat pemakaian; klaim penyusutan bersyarat),
  entity_id (FK business_entities), gl_account_asset (bawaan pemetaan `aset.akun.<kelompok>`),
  account_group (G3-E2 — kelompok akun kategori: peralatan_mesin|kendaraan|inventaris|bangunan),
  gl_account_dep_exp / gl_account_acc_dep (G3-E2: dipotret dari `aset.beban.<k>` / `aset.akumulasi.<k>` bila
                  dipetakan sendiri, selain itu kode umum 6-6000 / 1-2900 yang dialihkan pemetaan umum saat jurnal),
  gl_accounts_fixed [kode] (akun kelompok yang dipetakan sendiri — baris jurnalnya tidak dialihkan pemetaan umum),
  funding_source (PK-23: kas|hutang|saldo_awal|antar_pt — wajib untuk aset baru; aset lama tanpa field = kas;
                  antar_pt hanya diisi pindah aset), funding_account (DITURUNKAN dari funding_source, bukan isian
                  klien: kas → 1-1100/1-1110 menurut jenis rekening; hutang → pemetaan aset.sumber_hutang;
                  saldo_awal → pemetaan aset.sumber_saldo_awal; antar_pt → 2-1250),
  account_id + funding_cash_type + acquisition_cash_txn_id (sumber kas: rekening, jenis kasnya, kas keluar
                  ref_type="fixed_asset" · ref_id=id aset, dijurnal dokumen induk → not_required),
  monthly_depreciation, accumulated_depreciation, book_value, depreciated_months,
  last_depreciation_period, status (active|fully_depreciated|disposed|transferred
                  + PK-23 status antara transferring|disposing — klaim yang belum selesai),
  acquisition_je, disposal {date, proceeds, book_value, gain_loss, result, je_id, je_number},
  disposal_intent {prev_status, proceeds, date, note, by, at} + disposal_gl_status/_error/_failed_at
                  (PK-23, hanya selama `disposing`),
  transfer {intent {id, status pending|done, steps {target_created, journals, source_marked}, plan, lease_until},
            from/to_entity_id+name, transfer_date, book_value, price, gain, reason, new_asset_id/number,
            useful_life_left_months, settled, settle_status none|settling|settled (PK-23), settle_lease_until,
            settled_at, settled_by, cash_txn_ids}  — field `settled` tetap diisi,
  gl_status_transfer/_error_transfer/gl_journal_id_transfer (sisi pengirim jurnal kembar pindah),
  gl_status_settle_payer|payee (+_error, gl_journal_id_…) (jurnal kembar pembayaran),
  transfer_from {asset_id, number, entity_id, entity_name} (aset pengganti di PT penerima, id `{id lama}_tr`)
  G6-C (AT-2): funding_source + `tagihan` (aset dari baris tagihan biaya: acquisition_bill {bill_id, bill_number,
                  line_no}, gl_status not_required — jurnal perolehan = jurnal tagihan) dan `aset_dalam_penyelesaian`
                  (ADP: status `in_progress`, adp_contributions [{bill_id, bill_number, line_no, key, amount, date,
                  description}], funding_account = akun pemetaan `aset.dalam_penyelesaian`; diselesaikan → active +
                  completed_at/by, jurnal Dr aset / Cr ADP), status + `in_progress|cancelled|cancelling` (aset dari tagihan
                  yang tagihannya batal: cancelled_at/by, cancel_reason),
  serial_number, location_id (FK warehouse_sites — lokasi kerja), holder_name, location_history [{from, to,
                  holder_from, holder_to, date, note, by, at}] (pindah lokasi tanpa jurnal),
  disposal + {buyer_name, customer_id, payment kas|piutang|tanpa (kas_lama = pelepasan lama), bank_account_id,
                  cash_txn_id (kas masuk ref_type fixed_asset_disposal), tax_mode, ppn_amount, tax_snapshot,
                  total_received, receivable_account, receivable, received, receivable_outstanding, receipts [{no,
                  cash_txn_id, cash_number, amount, date, bank_account_id, by, at}] (kas ref_type
                  fixed_asset_disposal_receipt), source_id, susut_otomatis [periode]},
  disposals [{…disposal, portion_pct, no, cost, accumulated}] (pelepasan sebagian; jurnal source_id `<id>:lepas:<n>`)
fin_depreciation_entries fields:
  id, asset_id, asset_number, entity_id, period (YYYY-MM), amount,
  accumulated_after, book_value_after, je_id, je_number, created_at, created_by ("Penyusutan otomatis" = job),
  method, estimate_rev, units (G3-E2 — metode ruas, revisi estimasi, pemakaian unit produksi),
  gl_status (PK-23: pending → posted|failed; register aset diperbarui HANYA sesudah posted; entri lama tanpa
  field = posted; G3-E2: not_required = unit produksi berpemakaian 0, tanpa jurnal, register maju),
  gl_error, gl_failed_at, journal_entry_id, gl_label ("{nomor aset} · {periode}", baris panel)
Rumus (G3-E2, `services/depreciation_methods.py`): garis lurus (perolehan − residu)/umur (identik dengan rumus lama);
  saldo menurun tarif tetap & ganda (24/umur) per tahun ruas, pindah garis lurus bila lebih besar; jumlah angka tahun;
  unit produksi = (basis − residu)/kapasitas × pemakaian. Semua: ≤ sisa, bulan terakhir umur = SELURUH sisa
  (PK-23 · FY-20). Idempotent per (asset_id, period). Penyusutan otomatis: job `depreciation_auto` per PT
  (`aset.penyusutan_otomatis`, bawaan mati).
Posting GL (via gl_service):
  Perolehan  : Dr <akun aset> / Cr <akun sumber dana>          (source_type fixed_asset_acquisition)
  Penyusutan : Dr <beban kelompok, bawaan 6-6000> / Cr <akumulasi kelompok, bawaan 1-2900>
               (source_type fixed_asset_depreciation, sid=asset:period; akun = gl_account_dep_exp/acc_dep aset)
  Disposal   : Dr 1-2900 akum + Dr 1-1100 proceeds [+Dr 6-9500 rugi]
               / Cr <akun aset> perolehan [+Cr 4-9100 laba]   (source_type fixed_asset_disposal)
Akun COA baru: 1-2200 Kendaraan, 1-2300 Inventaris & Perabot, 1-2400 Bangunan,
  1-2900 Akumulasi Penyusutan (contra-asset, saldo kredit), 6-6000 Beban Penyusutan,
  4-9100 Laba Pelepasan Aset, 6-9500 Rugi Pelepasan Aset.
  Pindah PT  : pengirim Dr 1-2900 akum + Dr 1-1250 harga [+Dr 6-9500] / Cr <akun aset> [+Cr 4-9100]
               (fixed_asset_transfer · {id}:from); penerima = perolehan aset pengganti Dr <akun aset> / Cr 2-1250
               (fixed_asset_acquisition · {id}_tr) — dua sisi lewat twin_journal (PK-06)
  Bayar pindah: Dr 2-1250 / Cr kas (pembayar) & Dr kas / Cr 1-1250 (penerima uang)
               (fixed_asset_transfer_settlement · {id}:settle:a|b)
Endpoints: GET /api/fixed-assets (+ next_depreciation, method_label) · GET /api/fixed-assets/meta (+ funding_sources,
  categories, methods, first_month, auto per PT) · GET /api/fixed-assets/schedule-preview (G3-E2, tanpa tulisan) ·
  POST /api/fixed-assets/{id}/estimate (G3-E2, ubah estimasi) · POST /api/fixed-assets/{id}/usage (G3-E2) ·
  GET /api/fixed-assets/summary ·
  POST /api/fixed-assets (funding_source wajib, account_id untuk kas) · GET/PATCH /api/fixed-assets/{id} ·
  POST /api/fixed-assets/run-depreciation (+ failed[], skipped_assets[]) · POST /api/fixed-assets/{id}/dispose ·
  POST /api/fixed-assets/{id}/transfer · POST /api/fixed-assets/{id}/transfer/settle (pelaku wajib berwenang di PT
  pembayar)
RBAC: permission "fixed_asset" (admin/manager).
Invarian integritas: FA-1 accumulated==Σentri · FA-2 book_value==cost−akum ·
  FA-3 GL akun akumulasi (1-2900 + pemetaan umum/kelompok + potret aset)==Σakum aktif ·
  FA-4 GL akun aset (1-2100…1-2400 + pemetaan kelompok + potret aset)==Σperolehan aktif.
⚠️ JANGAN BUAT: fixed_assets, assets, aset, depreciation, penyusutan (koleksi) —
   gunakan fin_fixed_assets & fin_depreciation_entries.
```

### budgets + fin_budget_rules  [P1-4 / R6.3 IMPLEMENTED — Budget Control penuh]
Anggaran per entitas dengan **dua dimensi** (akun COA & kategori beban) + kebijakan
over-budget per entitas. Komitmen & realisasi **diturunkan (derived)** — tidak ada
materialized cache sehingga selalu konsisten dengan sumber (GL-safe).
```
Collections: budgets            (prefix budget_)
             fin_budget_rules   (prefix bgrule_, 1 dokumen per entity_id)
             budget_history     (prefix bgh_, PK-39 — satu baris per buat/ubah/hapus pagu)
Router:      routers/budgets.py    Service: services/budget_service.py
Component:   features/finance/BudgetView.jsx + BudgetParts.jsx + BudgetDialogs.jsx
             (Keuangan → Laporan & Analitik → Anggaran vs Realisasi)
budgets fields:
  id, entity_id (FK business_entities), year, month (0=tahunan | 1–12 bulanan),
  dimension ("account" | "category"), key (kode akun COA | kode expense_categories),
  label, account_code, account_name, account_type, amount, note, created_at, updated_at
  UNIK per (entity_id, year, month, dimension, key)  → invarian BG-1; PK-39: indeks wajib `uq_budget_key`
  (REQUIRED_UNIQUE_INDEXES, parsial key terisi) — simpan kembar / bersamaan → 409.
budget_history fields (PK-39):
  id, budget_id, entity_id, dimension, key, label, action ("created"|"updated"|"deleted"),
  before {amount, year, month, note}, after {…; kosong saat hapus}, reason, by, by_id, at · indeks (budget_id, at)
fin_budget_rules fields:
  id, entity_id, warn_threshold_pct (0–100, default 85),
  unbudgeted_action ("allow"|"warn"|"block"), enforce_po_create, enforce_po_approve,
  updated_by, updated_at
  `mode` ("off"|"warn"|"block") TIDAK DIBACA lagi sejak PK-39: mode = pengaturan `budget.mode`
  (mati · peringatan · blokir; global → PT). Nilai lama PT dipakai sebagai penimpa terdaftar
  (`config_overrides.mode_anggaran_lama`) sampai lapisan PT kunci baru diisi; tanpa penulisan data.
Sumber angka (derived; bulan = bulan buku WIB `book_date.periode_buku`; dihitung PER PT pemilik pagu):
  Realisasi dimension=account   → journal_entries (non-void, exclude closing): pendapatan kredit−debit,
                                   beban debit−kredit, ASET = Σ debit `goods_receipt` − Σ kredit
                                   `purchase_return` (HPP/opname/transfer diabaikan; jurnal yang dibalik tidak)
  Realisasi dimension=category  → jurnal `petty_cash_settlement` tahun itu → LPJ (`source_id`) `category_totals`
                                   pada bulan JURNAL (teks `periode` LPJ tidak dipakai)
  Komitmen  PO terbuka          → purchase_orders status ∉ (cancelled, rejected, closed_short, completed)
                                   (termasuk `partial`); key = PO.budget_dimension/budget_key atau akun
                                   pemetaan `persediaan.persediaan`; nilai = SISA PO `po_open_value`
                                   = net_subtotal × (1 − nilai diterima / nilai dipesan)
  Komitmen  LPJ petty cash      → cash_advance_settlements status draft|submitted|approved (per kategori, bulan created_at WIB)
Rumus: spent = actual + committed · remaining = budget − spent · variance = budget − actual
Mode gabungan: tiap baris `entity_id`/`entity_name`; `is_combined` + `combined_note` (belum dieliminasi).
Pemeriksaan (budget_service.enforce_budget; enforce_po_budget = pembungkus PO), hasil di dokumen `budget_check`
  {mode, mode_label, when, warnings[], checks[], blocked, skipped}:
  po_create/po_approve (router PO, PR→PO) · bill_approve (tagihan tanpa PO berakun beban: kampanye) ·
  cash_out (kas keluar manual, akun lawan `gl_service.cash_contra_account` berjenis beban) ·
  lpj_submit (tolak = peringatan) / lpj_approve.
  mode off → dilewati · warn → peringatan (transaksi jalan) · block → HTTP 400 (PO setujui 409).
PO menyimpan: budget_dimension, budget_key, budget_check {mode, when, warnings[], checks[], blocked}
Endpoints: GET/POST /api/finance/budgets · PATCH/DELETE /api/finance/budgets/{id} (+ reason) ·
  GET /api/finance/budgets/{id}/history · GET /api/finance/budget-vs-actual · GET /api/finance/budget-keys ·
  GET/PUT /api/finance/budget-rules (PUT dengan `mode` → 400) · POST /api/finance/budget-check
  (+ `source="cash_out"` + `category`: pratinjau form kas)
RBAC: permission "budget" (admin: view/create/update/delete/configure; manager: tanpa configure).
Invarian integritas: BG-1 tak ada duplikat kunci · BG-2 amount>0 & month 0–12 ·
  BG-3 key terdaftar (akun COA/kategori) · BG-4 kebijakan rules valid.
⚠️ JANGAN BUAT: fin_budgets, anggaran, budget_lines, fin_budget_commitments,
   fin_budget_actuals — gunakan `budgets` (+ derived) & `fin_budget_rules`.
```

### mfg_boms + mfg_work_orders  [R6.4 IMPLEMENTED — Produksi In-House (BOM & Work Order)]
Resep produksi MULTI-komponen + perintah kerja yang **mengonsumsi roll bahan (FEFO)** dan
**memproduksi roll barang jadi** (Roll-as-SSOT). HPP = Σ nilai bahan + overhead (opsional).
```
Collections: mfg_boms          (prefix bom_)
             mfg_work_orders   (prefix wo_, number WO-##### )
Router:      routers/production.py   Service: services/production_service.py
Component:   features/production/ProductionView.jsx + ProductionWO.jsx + ProductionParts.jsx
             (Gudang → Produksi (BOM & WO))
mfg_boms fields:
  id, entity_id (FK business_entities), name, output_product_id (FK products), output_sku,
  output_name, output_unit, overhead_per_unit (>=0, Rp per unit output),
  components[] {material_product_id (FK products), sku, name, unit, qty_per_unit (>0)},
  status ("active"|"inactive"), notes, created_by, created_at, updated_at
  Validasi: >=1 komponen · qty_per_unit>0 · bahan != output · tanpa komponen duplikat.
mfg_work_orders fields:
  id, wo_number, entity_id, bom_id (FK mfg_boms), bom_name, output_product_id, output_sku,
  output_name, output_unit, warehouse_id (FK warehouses), warehouse_name, planned_qty (>0),
  overhead_per_unit (snapshot dari BOM), material_plan[] {material_product_id, sku, name, unit,
  qty_per_unit, required_qty, available_qty, sufficient}, status ("draft"|"released"|
  "completed"|"cancelled"), notes, consumed[] {material_product_id, sku, name, unit, qty, value},
  produced_roll_ids[] (FK inventory_rolls), produced_qty, material_cost, overhead_cost,
  total_cost, unit_cost, je_id (FK journal_entries, hanya bila overhead>0),
  created_by/at, released_by/at, completed_by/at, cancelled_by/at, cancel_reason
Alur: draft → released → completed (cancel hanya dari draft/released; completed TIDAK bisa dibatalkan).
Complete (idempotent per WO):
  1. Pre-check ketersediaan SEMUA bahan (fail-fast 400 sebelum mutasi apa pun)
  2. Konsumsi roll bahan FEFO per (product, warehouse, owner_entity) → movement
     `production_consume` (qty negatif) + rebuild_balance
  3. Produksi 1 roll barang jadi via roll_service.create_inbound_roll
     (acquired.via="production_output", unit_cost = HPP/unit)
  4. GL: hanya OVERHEAD dikapitalisasi → Dr 1-1300 / Cr 5-1100 (source_type production_output)
HPP: material_cost = Σ(qty konsumsi × unit_cost roll) · overhead_cost = overhead_per_unit × qty
     total_cost = material + overhead · unit_cost = total_cost / planned_qty
GL-safe: bahan & barang jadi memakai akun Persediaan 1-1300 yang sama → porsi bahan NET-0
  (subledger roll sudah menyeimbangkan); akun baru 5-1100 Overhead Produksi Diserap.
Endpoints: GET/POST /api/production/boms · GET/PATCH/DELETE /api/production/boms/{id} ·
  GET/POST /api/production/work-orders · GET /api/production/work-orders/{id} ·
  POST /api/production/work-orders/{id}/release|complete|cancel · GET /api/production/summary
RBAC: permission "production" — admin/manager: view, manage_bom, create, release, complete, cancel;
  warehouse: view, create, release, complete (TANPA manage_bom & cancel); sales: tidak ada akses (403).
Invarian integritas: MFG-1 resep BOM valid · MFG-2 HPP WO konsisten (total=bahan+overhead,
  unit=total/qty, roll output ada) · MFG-3 konsumsi == movement & roll output senilai HPP ·
  MFG-4 overhead terkapitalisasi tepat di GL 5-1100 (je_id iff overhead>0).
Seed demo: `seed_production()` di seed_realistic.py (2 BOM + 3 WO: 1 selesai, 1 dirilis, 1 draft).
⚠️ JANGAN BUAT: boms, bill_of_materials, work_orders, production_orders, resep_produksi —
   gunakan `mfg_boms` & `mfg_work_orders`. (Resep MAKLOON/subkon tetap `process_recipes`.)
```

### sys_scheduler_runs + sys_wa_outbox  [R6.5 IMPLEMENTED — Penjadwal, Notifikasi & Kanal WhatsApp]
Scheduler **APScheduler** (AsyncIOScheduler, zona **Asia/Jakarta**) menjalankan **12 job** alert dari
**data nyata** → menulis ke koleksi `notifications` yang SUDAH ADA (Fase 0) dan — bila kanal
WhatsApp diaktifkan — mendorong pesan ke `sys_wa_outbox` lewat provider pluggable `services/wa/`.
Mode default provider = **`simulated`**: pesan TIDAK dikirim ke jaringan tetapi TETAP tercatat
lengkap (tujuan + isi) agar user bisa verifikasi sebelum mengisi kredensial nyata.
```
Collections: sys_scheduler_runs  (prefix srun_)   — histori eksekusi job
             sys_wa_outbox       (prefix waout_)  — antrean/arsip pesan WhatsApp
             system_settings (scope="alerts")     — jadwal job override + config WA + lock
Router:      routers/scheduler.py     Schemas: schemas_scheduler.py
Services:    services/scheduler_service.py (registry job + APScheduler + histori)
             services/alert_service.py     (7 generator alert dari data nyata)
             services/alert_ops_service.py (PS-21 — 3 generator operasional + notifikasi restock)
             services/wa_alert_service.py  (penerima, compose, dispatch, outbox, dedupe)
             services/digest_service.py    (R6.6 — ringkasan harian per penerima)
             services/escalation_service.py (R6.6 — eskalasi bertingkat)
             services/wa/{simulated,meta_cloud,fonnte}.py (provider pluggable)
Component:   features/admin/scheduler/SchedulerView.jsx + SchedulerParts.jsx + SchedulerWa.jsx
             + SchedulerPolicy.jsx (R6.6 — panel eskalasi & pratinjau ringkasan)
             (Pengaturan & Master Data → Penjadwal & Notifikasi) · bell: components/NotificationCenter.jsx

Registry job (12, di services/scheduler_service.py — JADWAL dapat diubah user tanpa deploy):
  ar_overdue         harian 08:00 WIB  piutang lewat jatuh tempo (ar_aging_service)
  ap_due             harian 08:05 WIB  tagihan supplier due<=7 hari / lewat (vendor_bills + payment_terms)
  depreciation_due   harian 08:10 WIB  penyusutan bulan lalu belum dijalankan (fin_fixed_assets)
  budget_alert       harian 08:15 WIB  anggaran over/mendekati batas (budget_service)
  production_stalled harian 08:20 WIB  WO dirilis >3 hari / draft >7 hari / bahan kurang
  ops_stalled        tiap 4 jam        tugas gudang terbuka >2 hari (wms_tasks)
  event_scan         tiap 4 jam        stok menipis · reservasi kedaluwarsa · approval SO/PO
  escalation_scan    tiap 2 jam        [R6.6] alert belum dibaca > batas jam → naik ke atasan
  daily_digest       harian 08:30 WIB  [R6.6] semua alert hari ini → 1 pesan ringkas/penerima
  po_arrival         tiap 2 jam        [PS-21] GR/inbound PO selesai <24 jam → MD + gudang + sales
                                        pemilik order pendingan (juga dipanggil SEKETIKA saat GR selesai)
  backorder_ready    tiap 2 jam        [PS-21] pendingan (backorder) yang stoknya sudah tersedia →
                                        sales pemegang akun + manager (juga dipanggil saat auto-fulfill)
  ar_due_soon        harian 07:55 WIB  [PS-21] piutang pada offset H-3/H-1/H/H+1 (melengkapi ar_overdue);
                                        sumber angka = ar_aging_service.orders_due_soon (SSOT AR)

sys_scheduler_runs fields:
  id (srun_), job_id, job_label, trigger ("schedule"|"manual"), actor, started_at, finished_at,
  status ("running"|"success"|"failed"), created (jml notifikasi baru), scanned, wa_queued,
  detail, error, duration_ms
sys_wa_outbox fields:
  id (waout_), dedupe_key ("<dedupe_key notif>|<nomor>" → maks 1 pesan/hari/tujuan;
    untuk ringkasan harian: "digest:<YYYY-MM-DD>|<nomor>"),
  to (E.164 tanpa '+', mis. 6281...), to_name, to_role, notification_id (FK notifications),
  notif_type (termasuk "daily_digest" & "escalation" sejak R6.6), severity,
  title, text (isi pesan LENGKAP untuk audit), provider,
  status ("simulated"|"sent"|"failed"), error, message_id, entity_id, created_at, sent_at, retried_at,
  digest_groups / digest_alerts (hanya baris ringkasan harian — jumlah kelompok & alert)
system_settings scope="alerts" fields:
  jobs{<job_id>: {enabled, hour, minute | interval_hours | interval_minutes}}, updated_at,
    (KP-T7: `interval_minutes` 1–1440 hanya untuk job bersatuan menit, `interval_hours` hanya untuk job bersatuan jam;
     sisa `interval_hours` pada job bersatuan menit dibuang `scripts/migrate_kpt7_jadwal.py --apply`)
  wa{enabled, provider, phone_number_id, template_name, template_lang, sender, pic_number,
     send_to_roles, min_severity, access_token*, fonnte_token*,
     delivery_mode ("instant"|"digest", R6.6), critical_bypass (bool, R6.6)},
  escalation{enabled, after_hours (1–72), min_severity, max_level (1–3)}   ← R6.6
  lock{owner, heartbeat, since}  ← guard single-instance scheduler (TTL 180s, heartbeat 60s;
    R6.6: lock dengan PID mati di node yang sama langsung diambil alih + retry tiap 30s)
  (*) kredensial: TIDAK PERNAH dikembalikan API — respons hanya `has_access_token`/`has_fonnte_token`.

notifications — field tambahan R6.6 (koleksi Fase 0, JANGAN ganti nama):
  escalation_level    0/absen = belum dieskalasi · 1 = sudah dinaikkan (anti-berulang)
  escalated_to        role tujuan eskalasi ("manager"|"admin")
  escalated_at        ISO waktu eskalasi
  escalation_notif_id FK notifications (anak eskalasi)
  escalation_depth    kedalaman rantai pada notifikasi ESKALASI (1..max_level)
  escalated_from      FK notifications (induk) pada notifikasi ESKALASI
  escalated_from_role role induk saat dieskalasi
  Rantai: sales/warehouse → manager · manager/all → admin · admin = berhenti.

Idempotensi & anti-spam:
  - `create_notification(dedupe_scope="day")` → dedupe_key `<type>:<ref>:<YYYY-MM-DD>`
    ⇒ job dijalankan berkali-kali dalam hari yang sama TIDAK menduplikasi notifikasi.
  - WA hanya untuk severity >= `min_severity` (default `warning`) + dedupe per (kunci, nomor).
  - **R6.6** `delivery_mode="digest"` → pesan per-alert DITEKAN, digabung job `daily_digest`
    (1 pesan/penerima/hari, dedupe `digest:<hari>|<nomor>`); alert `critical` tetap dikirim
    seketika bila `critical_bypass` aktif.
  - MAX_ALERTS_PER_JOB = 40 per run · MAX_PER_RUN eskalasi = 40 (pagar anti-flood).
Endpoints: GET /api/scheduler/jobs · /summary · /runs?job_id&limit · /settings ·
  /digest-preview?role= (R6.6) · PUT /api/scheduler/settings (jobs | wa | escalation) ·
  POST /api/scheduler/jobs/{job_id|all}/run ·
  GET /api/scheduler/wa-outbox?status&limit · POST /api/scheduler/wa-outbox/{id}/retry ·
  POST /api/scheduler/wa-test   (bell: GET /api/notifications · /unread-count · POST .../read · /read-all)
RBAC: permission "scheduler" — admin: view+run+configure · manager: view+run (TANPA configure) ·
  sales/warehouse: tidak ada akses (403). Nav: tab "Penjadwal & Notifikasi" (admin + manager).
Invarian integritas: SCH-1 histori run valid (status/durasi/urutan waktu, error iff gagal) ·
  SCH-2 notifikasi valid & dedupe_key konsisten · SCH-3 alert scheduler idempotent harian
  (tanpa dedupe_key ganda) · SCH-4 outbox ternormalisasi 62xx + tanpa kebocoran kredensial +
  pengaturan provider konsisten · **SCH-5** rantai eskalasi valid (1 eskalasi per induk,
  critical, depth 1..max_level, induk ditandai, tanpa yatim) · **SCH-6** ringkasan harian &
  konfigurasi kanal (maks 1 ringkasan/nomor/hari, isi bergrup, delivery_mode & kebijakan valid).
Invarian PS-21: **INV-PS21-01** dedupe harian job operasional (kunci unik & konsisten) ·
  **INV-PS21-02** ar_due_soon hanya pada offset H-3/H-1/H/H+1 · **INV-PS21-03** jejak dua arah
  restock SO↔PR · **INV-PS21-04** item PR restock menunjuk produk master yang sah.
Jenis notifikasi PS-21 (label FE di components/NotificationCenter.jsx TYPE_LABEL):
  `po_arrival` · `backorder_ready` · `ar_due_soon` · `restock_request`
Seed demo: `scripts/seed_escalation_demo.py` (R6.6) menggeser umur beberapa alert NYATA
  (default 20 jam, dedupe_key disesuaikan) lalu menjalankan job eskalasi agar rantai terlihat.
  `scripts/seed_ar_due_soon_demo.py` (PS-21) menggeser TANGGAL beberapa order berpiutang NYATA
  agar jatuh tempo mendarat tepat di H-3/H-1/H/H+1 (nominal & pelanggan tidak diubah).
⚠️ JANGAN BUAT: `sys_notifications`, `notification_queue`, `alerts`, `wa_messages`,
   `scheduler_jobs`, `job_logs` — pakai `notifications` (sudah ada) + `sys_scheduler_runs` +
   `sys_wa_outbox`. Jadwal job disimpan sebagai override di `system_settings` scope="alerts",
   BUKAN koleksi terpisah.
```

### gl_accounts  [EPIC7-C IMPLEMENTED — Chart of Accounts / Bagan Akun]
Koleksi kanonik `gl_accounts` (prefix `gla_`). Master bagan akun double-entry.
Normal balance: asset & expense = debit; liability, equity, income = credit.
```
Collection:  gl_accounts                  Prefix: gla_
Router:      routers/gl.py
Service:     services/gl_service.py
Component:   features/finance/ChartOfAccounts.jsx
Key Fields:
  id                string  prefix "gla_"
  code              string  UNIK, mis. "1-1100"
  name              string  nama akun
  type              enum    asset | liability | equity | income | expense
  normal_balance    enum    debit | credit (derived dari type)
  parent_code       string  FK gl_accounts.code (hierarki; "" = root)
  is_postable       bool    true = akun detail (boleh dijurnal); false = header
  is_active         bool
  system            bool    akun baku — tak boleh dihapus (boleh dinonaktifkan)
  currency          string  default IDR
  created_at / updated_at
ℹ️ Endpoint: GET/POST /api/gl/accounts, PATCH/DELETE /api/gl/accounts/{code},
  GET /api/gl/accounts/{code}/ledger. RBAC: permission "accounting" (admin/manager).
⚠️ JANGAN BUAT: accounts, coa, chart_of_accounts, akun (sebagai koleksi).
```

### journal_entries  [EPIC7-C IMPLEMENTED — General Ledger / Jurnal Umum]
Koleksi kanonik `journal_entries` (prefix `je_`). Jurnal double-entry SEIMBANG
(Σdebit == Σkredit). Auto-posting idempotent diturunkan dari SSOT
(`sales_orders` → pengakuan pendapatan; `cash_transactions` → mutasi kas) via
`POST /api/gl/sync` (source_type + source_id mencegah double-post).
```
Collection:  journal_entries              Prefix: je_
Router:      routers/gl.py
Service:     services/gl_service.py
Component:   features/finance/GeneralLedger.jsx
Key Fields:
  id                string  prefix "je_"
  number            string  JE-NNNNN (number series)
  date              string  tanggal buku WIB `YYYY-MM-DD` (10 huruf) — PK-37 (GL-05): semua jurnal baru lewat
                            `services/book_date.tanggal_buku` (stempel ber-zona → WIB; isian tanpa zona apa adanya).
                            Jurnal LAMA bisa masih berstempel ISO UTC; skrip `scripts/blueprint/pk37_tanggal_buku_lama.py`
                            (bawaan baca-saja; `--terapkan` = keputusan pemilik H3) mengubahnya dan menyimpan
  date_asli         string  (hanya jurnal yang diubah skrip PK-37) nilai `date` lama
  description       string
  source / source_type  enum  manual | sales_order | cash_transaction
  source_id         string  FK dokumen sumber ("" utk manual)
  source_label      string  label dokumen (mis. SO-0007, CASH-00001)
  lines             array   [{account_code, account_name, debit, credit, description}]
  total_debit       float   == total_credit (invarian)
  total_credit      float
  status            enum    posted | void (hanya manual yg boleh di-void)
  entity_id         string  FK entities.id
  created_by / created_at / updated_at
  ai_card_id        string  AG-T5 — id kartu tindakan asisten bila jurnal lahir dari permintaan kartu (jurnal manual,
                            jurnal pembalik, jurnal kas bayar hutang / kas manual); tidak ada = dari layar / sistem
  -- Penanda pembalik (PK-10; satu aturan untuk pembalik manual, pembatalan dokumen, batal kas/deposit) --
  reversed_by_entry_id      string  (di jurnal ASAL) id pembalik; "pending" selama klaim
  reversed_by_entry_number  string  nomor pembalik
  reversal_id               string  = reversed_by_entry_id (nama lama, tetap ditulis)
  reversed / reversed_at    bool / string
  ref.reverses_entry_id     string  (di jurnal PEMBALIK) id jurnal asal
  Tipe pembalik: source_type `reversal`, berakhiran `_reversal` atau `_void` → tidak bisa dibalik
  (`gl_service.is_reversal_type`). Jurnal sudah dibalik: `gl_service.reversal_of`.
  Invarian: INV-GL-REV-02 (`scripts/verify_data_integrity.py`) — satu jurnal ≤ 1 pembalik bukan void.
  -- ID pihak per baris (G6-D, kartu pihak Bagian 4 E8) — hanya baris AKUN PIHAK (`gl_mapping_service.party_accounts`) --
  lines[].party_type    enum    pelanggan | pemasok (termasuk mitra makloon) | karyawan
  lines[].party_id      string  FK customers.id / suppliers.id / makloons.id / karyawan
  lines[].party_src     enum    pemanggil (pemanggil posting / pembalik menyalin asal / jurnal manual) | dokumen (pemeta
                                `party_resolver.cap_baris` dari dokumen sumber) | isi_lama (skrip
                                `backend/scripts/isi_pihak_jurnal.py`, hanya atas izin pemilik — H3)
  lines[].party_status  enum    ada | belum (akun wajib, pihak tak ditemukan; ditolak bila `gl.pihak_wajib_akun_kontrol` =
                                tolak) | campuran (reklas pindah saldo uang muka pemasok) | tak_terdaftar (biaya masuk:
                                penyedia jasa tanpa kartu pemasok)
  Dicap di `gl_service._insert_entry` (`_cap_pihak`) untuk jurnal yang lahir SESUDAH G6-D; jurnal lama tanpa bidang ini
  dibaca lewat pemeta yang sama. Akun opsional (1-1400, hutang reimburse, piutang kekurangan kas) hanya dicap bila
  pihaknya ditemukan. Indeks: `(entity_id, lines.party_id, date)`.
Laporan derived: Neraca Saldo (GET /api/gl/trial-balance) & Buku Besar per-akun
  (GET /api/gl/accounts/{code}/ledger). KPI: GET /api/gl/summary.
ℹ️ Endpoint: GET/POST /api/gl/journal, GET /api/gl/journal/{id},
  POST /api/gl/journal/{id}/void, POST /api/gl/sync. RBAC: permission "accounting".
⚠️ JANGAN BUAT: journals, general_ledger, gl, jurnal, ledger (sebagai koleksi).
```

### subledger_checks — Cek harian buku pembantu  [G6-D — kartu pihak Bagian 4, E8]
```
Collection:  subledger_checks           Id: slc:<entity_id>:<YYYY-MM-DD> (satu per PT per hari, upsert)
Router:      routers/subledger_check.py (GET /api/finance/subledger-check · accounting.view;
             POST /api/finance/subledger-check/run · accounting.manage, PT aktif)
Service:     services/subledger_check_service.py (periksa, terakhir, job_cek_buku_pembantu 00.40 WIB, butir_tutup_buku)
Component:   features/finance/SubledgerCheckPanel.jsx (panel di Posting Gagal)
Key Fields:
  entity_id, tanggal (WIB), status hijau|kuning|merah, toleransi (Rp, `gl.cek_buku_pembantu_toleransi`), dibuat_pada
  buku[]  {buku: piutang|piutang_denda|titipan|saldo_kredit|hutang_usaha|hutang_biaya|uang_muka_pemasok|
           uang_muka_vendor_biaya, label, akun[], saldo_akun, saldo_pembantu, selisih, terjelaskan[{sebab, nilai}],
           tak_terjelaskan, tanpa_pihak {jumlah, nilai, contoh[]}, per_pihak[≤20 {party_id, nama, buku_besar, pembantu,
           selisih}], status hijau|kuning|merah|lewat, catatan}
Turunan (dihitung ulang tiap job/Periksa sekarang; bukan sumber angka). Invarian: INV-SUB-01…03 (WARN,
`scripts/verify_data_integrity.py`). Pemberitahuan `subledger_mismatch` (pemegang accounting.view, tanpa angka rupiah).
```

### journal_party_backfills — Catatan skrip ID pihak jurnal lama  [G6-D — kartu pihak Bagian 4, E8; H3]
```
Collection:  journal_party_backfills    Id: jpb:<run_id>:<je_id> (satu per jurnal per putaran)
Script:      backend/scripts/isi_pihak_jurnal.py (--cek baca-saja · --apply --sidik · --batalkan [--apply])
             + kueri baca-saja scripts/kartu_pihak/cek_pihak_jurnal_vps.js. DISIAPKAN; dijalankan hanya atas izin
             tertulis pemilik sesudah cadangan K2 (keputusan M11, M46).
Key Fields:
  run_id, je_id, je_number, entity_id, sidik, oleh, at
  lines_lama / lines_baru   baris jurnal sebelum/sesudah (akun, debit, kredit identik; hanya bidang party_* bertambah)
  dibatalkan_pada / dibatalkan_oleh   diisi `--batalkan` (baris kembali ke lines_lama bila belum diubah sesudahnya)
Jurnal yang diisi mendapat `journal_entries.party_backfill_run` = run_id dan baris `party_src = "isi_lama"`.
```

### Penanda jurnal dokumen (`gl_status` dan kerabatnya) + registri Posting Gagal  [PK-18]

Status jurnal ditulis dari **hasil** posting oleh satu pintu tahan-gagal `gl_service.post_durable(...)` (kas:
`post_cash_durable`, pembungkus tipisnya). Jenis dokumen yang menjurnal, saringan "gagal", nomor, nominal, dan jalur ulang
terdaftar di **`backend/services/posting_registry.py::KINDS`** (dibaca `routers/posting_failures.py`; dijaga
`scripts/guardrails/verify_posting_coverage.py`, INV-POST-01). Tanpa migrasi: dokumen lama tanpa `gl_status` tidak berlencana
(mencari dokumen lama tanpa jurnal = PK-03).

| Field | Tipe | Arti |
|---|---|---|
| `gl_status` | `pending` · `posted` · `failed` · `not_required` | `pending` = efek bisnis sudah ditulis, jurnal belum dicoba (ditulis bersama perubahan status dokumen); `not_required` = fungsi posting sengaja tidak menjurnal (nominal nol, sudah dijurnal jalur lain) |
| `gl_error` | teks ≤ 300 | galat terakhir; dikosongkan saat `posted`/`not_required` |
| `gl_failed_at` | ISO | waktu gagal terakhir (urutan panel) |
| `journal_entry_id` | id `je_…` | jurnal yang terbit (utama) |

| Koleksi | Letak penanda | Tambahan |
|---|---|---|
| `credit_notes` | dokumen (dicerminkan ke `sales_returns` untuk nota kredit retur) | PK-27: **`cogs_source`** (`surat_jalan` · `rata_surat_jalan` · `wac`) — dari mana HPP balik (`cogs_amount`) diambil (`return_service.return_unit_cost`); nota dengan baris campuran memakai sumber paling kasar |
| `vendor_bills` | dokumen | G4-C: tagihan biaya (`bill_type="expense"`) memakai penanda yang sama; jurnal tertanggal `bill_date` |
| `landed_cost_vouchers` | dokumen | **`allocated_total`** (angka, wajib saat `applied`): nominal voucher yang dialokasikan — ulang posting memakai angka ini; sejak PK-26 beserta pecahannya **`capitalization`** (lihat bagian koleksi) |
| `makloon_orders` | tiap unsur **`steps[]`** (`steps.$.gl_status`, `…gl_error`, `…gl_failed_at`, `…journal_entry_id`) | `steps[].material_returns[].gl_part` = akhiran `source_id` jurnal pembalik retur bahan |
| `inventory_movements` | baris `movement_type: cut_waste` | `gl_amount` (susut × biaya roll), `gl_source_id` (`cutw:<op>`), `gl_reason`, `gl_label` |
| `ar_receipts` | **`void_gl_status`**, `void_gl_error`, `void_gl_failed_at`, `void_journal_entry_id` | status jurnal PEMBALIK saat kwitansi dibatalkan (`gl_status` tetap milik jurnal penerimaan) |
| `ar_receipts` | **`jadikan_titipan`** (bool, G5-A T2) | "Terima titipan" (E6): seluruh uang menjadi titipan pelanggan di PT kwitansi, tanpa alokasi/keputusan selisih; daftar kwitansi menambah `setor` (`belum_disetor`/`sebagian_disetor`/`sudah_disetor` dari `cash_holdings`, bukan bidang tersimpan) |
| `fin_fixed_assets` | dokumen | `acquisition_je` (nomor jurnal perolehan) diisi saat `posted`; PK-23: `disposal_gl_status` (jenis `fixed_asset_disposal`, hanya pelepasan macet), `gl_status_transfer` (jenis `fixed_asset_transfer`), `gl_status_settle_payer`/`_payee` (jenis `fixed_asset_settle_payer`/`_payee`); aset pengganti pindah antar-PT memakai `gl_status` (jenis `fixed_asset`, ulang = teruskan niat pindah) |
| `fin_depreciation_entries` | entri per (aset, periode) — PK-23 | jenis `asset_depreciation` ("Penyusutan Aset"); tautan panel → aset (`link_id_field: asset_id`) |
| `shipments` | dokumen (sudah ada) | `posted` hanya bila jurnal `shipment_revenue` surat jalan itu ada (GL-12); `journal_entry_id` baru |
| `cash_transactions` | dokumen (sudah ada) | `gl_failed_at` baru |
| `purchase_orders` | tiap unsur **`grir_clearings[]`** (`grir_clearings.$.gl_status`, …) — PK-28 | jenis registri `grir_clearing` ("Kliring GR/IR"), baris panel `<po_id>:<seq>` |
| `payment_variance_decisions` | dokumen (`gl_status` = jurnal keputusan; **`reversal_gl_status`** = jurnal pembaliknya) — PK-19 | jenis registri `payment_variance` ("Keputusan Selisih Bayar"); ulang hanya untuk keputusan `done`/`reversed` |
| `cash_holdings` | dokumen — PM-T4 | jenis registri `cash_holding` ("Titipan Tunai Sales"); status dicerminkan ke kwitansinya |
| `cash_deposits` | dokumen — PM-T4 | jenis registri `cash_deposit` ("Setoran Titipan Tunai"); ulang = jurnal kas setoran yang sama |

### Sisa GR/IR per PO, selisih harga faktur, dan kliring  [PK-28 · IV-03]

Sumber angka sisa GR/IR = **buku besar** akun `pembelian.gr_ir` (semua kode yang pernah dipakai kebutuhan itu), dikelompokkan
per PO oleh `services/vendor_bill_service.grir_by_po(entity_id, po_id="")` (satu agregasi, tanpa batas `to_list`). Tidak ada
angka GR/IR yang disimpan di PO (D1). Daftar: `GET /api/finance/gr-ir` (`vendor_bill.view`, satu PT); kliring:
`POST /api/finance/gr-ir/{po_id}/clear` (`accounting.manage`, `services/grir_service.py`). Tanpa migrasi.

| Koleksi · field | Tipe | Arti |
|---|---|---|
| `vendor_bills.grir_amount` | angka | Σ `billed_qty` × harga neto baris PO (`services/po_pricing.po_line_net_unit_price`); ditulis sekali pada tulisan `posted` (faktur ber-PO; bukan kampanye/jasa makloon) |
| `vendor_bills.price_variance_amount` | angka | neto faktur (grand − PPN) − `grir_amount`; positif = faktur lebih mahal dari PO |
| `vendor_bills.price_variance_posted` | boolean | `true` = selisih sudah masuk akun `pembelian.selisih_harga` (atau selisih nol); `false` = akun belum dipetakan saat faktur dijurnal → selisih masih di GR/IR (tampil di daftar GR/IR) |
| `purchase_returns.ap_basis` | `gr_ir` · `hutang` · `kas` | akun yang didebit jurnal retur; ditentukan sekali dan ditulis bersama `gl_status: pending` (ulang memakai dasar tersimpan). `gr_ir` = retur sebelum ada faktur terposting: Dr GR/IR **tanpa PPN**, PPN masukan tidak dibalik; qty-nya mengurangi boleh-tagih (`returned_unbilled_map`). Retur lama tanpa field: `gr_ir` bila jurnalnya mendebit akun GR/IR |
| `purchase_orders.grir_clearings[]` | larik `{id, seq, amount, direction: debit_grir\|kredit_grir, reason, by, by_id, at, gl_status, gl_error, gl_failed_at, journal_entry_id}` | tiap kliring sisa GR/IR; lahir `pending` (bersyarat: tidak ada unsur `pending`/`failed`, larik tidak berubah sejak saldo dibaca), jurnal `grir_clearing` (`source_id = <po_id>:<seq>`) lewat `posting_registry.durable_grir_clearing` |
| `journal_entries.ref.po_id` | teks | diisi pada jurnal **baru** ber-sumber `goods_receipt`, `vendor_bill` (ber-PO), `purchase_return` (ber-PO), `grir_clearing`. Jurnal lama dihubungkan lewat `wms_tasks.po_id` / `vendor_bills.po_id` / `purchase_returns.po_id` (sumber `…_reversal` mengikuti asalnya); sisanya = "tidak terhubung ke PO" |
| `purchase_orders.close_settlement.grir_balance` | angka | sisa GR/IR saat tutup-kurang; tindak lanjut `grir_clearing` (Finance) bila sisa ≠ 0 dan tidak ada lagi nilai terima yang belum ditagih. Tidak ada jurnal otomatis |

Kunci pemetaan akun baru `pembelian.selisih_harga` (`gl_mapping_registry`, bawaan **kosong** — akun dipilih pemilik, titik
henti H4; jenis beban/pendapatan; wajib).

### Peta jenis dokumen Jejak Dokumen (`services/doc_refs_service.py::DOC_TYPES`)  [PK-44]
Bukan koleksi: SATU peta jenis dokumen → koleksi · field nomor · label · tujuan layar (`view` · `tab` · `focus_type` ·
`focus_from`) · izin modul sumber (`perm`, dipakai penyaring nominal PK-17 `SOURCE_PERMISSION`). Tujuan tautan dibentuk
`doc_refs_service.link_of(doc_type, doc)` — satu-satunya pembentuk tautan (Jejak Dokumen, panel Dokumen Terkait,
linimasa proses `document_relations_service`); `nav_id` tidak dikirim server.
```
43 jenis (PK-44: 39 + 4). Jenis baru — koleksi yang SUDAH ada, tanpa field baru selain `refs[]` G-4:
  payroll_run      hr_payroll_runs · number           "Penggajian"                      perm hr.view            → hr-payroll-runs
  cash_advance     cash_advances · number             "Pengajuan Dana (PD)"             perm cash_advance.view  → cash-advances
  cash_settlement  cash_advance_settlements · number  "Pertanggungjawaban Dana (LPJ)"   perm cash_settlement.view → settlements
                   WAJIB berinduk PD (`source_fk` cash_advance_id): relasi `parent` ditulis saat LPJ lahir
                   (`cash_advance_service.create_settlement`) + `backfill()`; LPJ lama: `scripts/apply_pk44_lpj_refs.py`
                   (bawaan laporan baca-saja; `--apply` = keputusan pemilik H3)
  fixed_asset      fin_fixed_assets · number          "Aset Tetap"                      perm fixed_asset.view   → fixed-assets
Jurnal → dokumen (`JOURNAL_SOURCE_TYPE`, source_id berawalan id dokumen): petty_cash_settlement → cash_settlement ·
  fixed_asset_acquisition/_depreciation/_disposal → fixed_asset · makloon_claim, makloon_material_loss,
  subcon_service_unabsorbed, subcon_issue_reversal → makloon_order · penalty_reversal/_payment → penalty ·
  payment_variance_writeoff/_alloc/_reversal, ap_variance_writeoff → payment_variance · cash_transaction_void →
  cash_transaction · vendor_bill_reversal → vendor_bill. Gaji (payroll_run, payroll_pay): PK-22 — source_id = id
  proses (`prun_…`); jurnal lama "{entity_id}:{period}" → run dicari lewat journal_id/paid_journal_id lalu (entity_id,
  period) non-void (`gl_service.payroll_source_id`).
Label (satu dokumen satu nama): Tagihan Pemasok · Kontrak Pemasok · Permintaan Pembelian (PR) · Pesanan Pembelian (PO)
  · Pesanan Penjualan (SO) · Biaya Masuk (Landed Cost) · Kwitansi Pelanggan · Pelunasan Antar-PT · Jurnal.
⚠️ JANGAN BUAT peta tujuan kedua (dulu `document_relations_service._link` menulis `view` sendiri).
```







### customers
```
Collection:  customers
Router:      routers/customers.py (+ routers/customer_addresses.py — alamat per alamat)
Schema:      schemas.py → CustomerCreate, CustomerPatch (bertipe, extra=forbid) · schemas_crm.py → CustomerAddressPatch
Component:   CustomerPanel.jsx, CustomerFormModal.jsx, AdminView.jsx (tab Customer)
Penulis:     HANYA `customer_write_service` (buat/ubah) dan `customer_ownership` (pemegang/PT/tim). Router tidak menulis langsung.
Aturan murni: `customer_identity` (nama toko ≠ PIC, kunci baku, status, alamat utama, kontak penerima) — PLG Tahap 1, 12 Des 2026
Key Fields:
  id          string   prefix "cust_"
  code        string   format: "CUST-NNNN"
  name        string   NAMA TOKO / BRAND — wajib ≥ 2 huruf, ≠ pic_name setelah baku (NAMA_TOKO_KOSONG / NAMA_SAMA_PIC)
  name_key    string   TURUNAN name (huruf kecil, tanpa tanda/kata sapaan & badan usaha) — cari & cek kembar; ditulis satu fungsi
  pic_name    string   PIC toko (orang di pihak pelanggan) — satu sumber PIC
  phone       string   selalu bentuk baku `62…` (tulisan `08…` dinormalkan saat ditulis; data lama dirapikan skrip)
  email       string   huruf kecil
  npwp, npwp_digits  string  npwp_digits = TURUNAN (hanya angka) untuk cek kembar
  entity_id   string   PT PENGELOLA toko (bukan "pemilik uang"); hanya berubah lewat pintu pindah PT; toko hanya belanja di PT ini
  status      enum     active | inactive | merged. `blocked` lama diperlakukan seperti active (blokir kredit = profil kredit
                       `blokir_manual`). PATCH tidak menerima merged; PATCH pelanggan merged → 409. `assert_customer_usable()`
                       dipakai semua jalur yang memakai pelanggan (PELANGGAN_DIGABUNG / PELANGGAN_NONAKTIF).
  segment     enum     tertutup: Retail | Wholesale | Distributor | VIP | Umum (KLASIFIKASI saja, bukan penentu harga)
  assigned_sales_id    string  SATU-SATUNYA sumber sales pemilik; ditulis HANYA `customer_ownership`; wajib anggota daftar sales
                               aktif PT pengelola (SALES_BUKAN_DAFTAR); kosong hanya untuk toko "lepas" / pelanggan umum
  assigned_sales_name  string  cache tampilan (penulis tunggal = pintu kepemilikan)
  sales_team  list     [{sales_id, sales_name, split, …}] — PIC tim SELALU = assigned_sales_id (diturunkan pintu); anggota dicek ke daftar sales PT
  owner_since string   tanggal kepemilikan sekarang dimulai (= valid_from baris riwayat terbuka)
  keep_until  string   tanggal (WIB) sampai kapan toko dikecualikan dari "tanpa belanja" — hasil keputusan "Pertahankan" (PLB-T6, Tahap 2).
                       DIBACA `customer_dormancy` (toko dihitung tanpa belanja hanya bila `keep_until` kosong atau hari ini ≥ `keep_until`);
                       tidak memutar kepemilikan (tanpa baris riwayat)
  verification object  (PLB-T9, Tahap 2) bukti verifikasi toko: {status belum(tanpa field)|menunggu|terverifikasi|ditolak, photo{id "cvp_…", path,
                       content_type, size}, lat, lng, accuracy_m, captured_at (waktu HP, apa adanya), captured_by_id/name, submitted_at,
                       decided_by_id/name, decided_at, note}. Ditulis HANYA `services/customer_verification` (kirim bukti → `menunggu`;
                       putuskan → `terverifikasi`/`ditolak`, aksi dual control `customer_verify`: pemutus ≠ pengambil foto). Izin keputusan `customer.verify`.
                       Pengunci pesanan opsional `pelanggan.verifikasi_sebelum_order` (bertanggal, bawaan mati) hanya mengunci bila menyala PADA saat toko
                       didaftarkan DAN hari ini (mati = tidak mengunci); toko lama/tanpa `created_at`, walk-in, dan pesanan lanjutan tak pernah terkunci.
                       Jawaban API (GET dan kedua POST) = metadata tanpa `photo.path`. Indeks (verification.status, entity_id).
  addresses   list     [{id, label, recipient_name, phone, city, address, lat, lng, is_primary}] — ditulis per alamat lewat
                       `routers/customer_addresses.py` (POST/PATCH/DELETE/set-primary); PATCH customers dengan `addresses` → 400 LEWAT_ALAMAT
                       G2-A: + notes, is_billing (utama tagih; kosong = utama kirim), archived_at ("" = dipakai) · rute …/billing, /archive,
                       /restore · boleh [] (daftar cukup sampai kota; `city` + wilayah = DOMISILI, tidak ditimpa alamat kirim) · dipilih
                       HANYA lewat `customer_identity.alamat_utama/kirim/tagih` & `utils/alamatPelanggan.js` (INV-ALAMAT-01)
  addresses_rev int    CAS larik alamat (ALAMAT_SIBUK bila berubah di tengah jalan); INV: TEPAT SATU alamat is_primary
  city + wilayah      DOMISILI toko (G2-A, keputusan S2): isian langsung di pendaftaran/PATCH pelanggan, wajib, dipakai cek kembar;
                       alamat kirim tidak menimpanya (dulu TURUNAN dari alamat utama)
  contacts    list     [{name, role, phone, email, is_primary}] kontak tambahan; pembaca "kontak penerima" = satu fungsi (PIC dulu)
  created_by_id / created_by_name  string  pembuat (mengganti `created_by` campur id/nama/email; skrip rapikan mengonversi lalu membuang `created_by`)
  created_at, updated_at
  kembar_diakui  object  {alasan, ids[], oleh_id, pada} — ditulis bila pembuat/pengubah menyimpan walau ada calon kembar
                         (KEMUNGKINAN_KEMBAR 409 → alasan ≥ 5 huruf); kebijakan per PT: setelan `pelanggan.hp_kembar` /
                         `pelanggan.npwp_kembar` = biarkan | peringatan (bawaan) | tolak (KEMBAR_DITOLAK). Nama+kota sama selalu peringatan.
  --- gabung (customer_merge_service) ---
  merged_into, merged_at, merge_reason  (sumber yang sudah digabung; status merged) · merged_customers[{id, at}] (target)
  merge_lock / merge_target_tertunda  penanda gabung berjalan + tujuan tertunda (percobaan ulang WAJIB ke tujuan sama, 409 bila beda)
              `merge_lock` = "<now_iso>#<acak>"; PLG-AKHIR (I4): kunci > `MERGE_LOCK_BASI_MENIT` (30 menit, batas teknis) = ditinggal
              proses mati → gabung ulang / pemeriksaan target / kredit titipan mengambil alih (CAS nilai kunci lama); waktu tak terbaca = segar
  aktivitas_gabung  object  {first_order_at, first_order_id, first_entity_id, toko_first_order_at} — BELANJA PERTAMA toko asal
                            yang DIBEKUKAN saat digabung (`customer_activity.beku_gabung`); dasar "pelanggan baru" tak berubah (KP-2)
  titipan_gabung_keluar  object  penanda pindah titipan 3-langkah CAS saat gabung (idempoten; dihapus saat tuntas)
  --- CRM-LITE [KN_17] ---
  tags, lot_policy, enforce_single_dye_lot, payment_profile, credit (turunan; limit = profil kredit efektif CR-T1)
  credit_limit  USANG (CR-T1) — POST selalu 0; plafon = `customer_credit_profiles`
  --- USANG (Tahap 1; jangan dibaca/ditulis baru; skrip `scripts/pelanggan_rapikan.py` langkah `usang` membuangnya) ---
  type (→ segment) · sales_pic (→ assigned_sales_name) · customer_group_id (tak pernah dibaca; indeks dibuang)
  allocation_policy lewat PATCH (→ FIELD_USANG 400) · default_payment_term (dibuang dari proyeksi) · contact_person · whatsapp · user_id/user_name

Indeks (indexes.py): (entity_id, name_key) · (phone) · (npwp_digits, sebagian) · (entity_id, assigned_sales_id, status) ·
  sales_team.sales_id · uq_code (unik). Tidak ada indeks unik nama/HP: duplikat dijaga lewat cek (`periksa_kembar`). `code_1` ganda dibuang.

⚠️ Aturan pengecekan HANYA pada field yang berubah: PATCH `{tags}` pada pelanggan lama yang belum rapi (HP 08…, tanpa name_key,
   tanpa riwayat) = 200 tanpa memaksa perapian.
⚠️ Kode galat (detail {code, message,…}): NAMA_TOKO_KOSONG, NAMA_SAMA_PIC, KEMUNGKINAN_KEMBAR (409), KEMBAR_DITOLAK (409),
   PELANGGAN_DIGABUNG, PELANGGAN_NONAKTIF, BUKAN_PT_PENGELOLA, TOKO_SALES_LAIN (403), TOKO_LEPAS (403), LEWAT_PINDAH_SALES, LEWAT_ALAMAT,
   ALASAN_WAJIB, SALES_BUKAN_DAFTAR, PEMBUAT_PEMEGANG, ALAMAT_DIPAKAI, ALAMAT_UTAMA, ALAMAT_SIBUK, FIELD_USANG.
   Tahap 2 (PLB): NAMA_TOKO_BELUM_SAH (409, pesanan pada toko bernama belum sah — nama kosong/pendek/sama PIC), TOKO_BELUM_TERVERIFIKASI (409,
   hanya bila `pelanggan.verifikasi_sebelum_order` menyala), KASUS_SUDAH_DIPUTUS (409; dipakai juga permintaan pegang yang sudah diputus),
   KASUS_TIDAK_BERLAKU (409, toko sudah belanja lagi/pemegang berubah → kasus ditutup `batal`), PERMINTAAN_PEGANG_ADA (409), TOKO_SUDAH_DIPEGANG (409),
   SUDAH_TERVERIFIKASI (409), VERIFIKASI_TIDAK_MENUNGGU (409), FOTO_LOKASI_WAJIB (400), LOKASI_TIDAK_SAH (400), TANGGAL_TIDAK_SAH (400, laporan pergerakan),
   GANTI_BERSAING (409, pintu `pindah_pengelola` dengan `harap_sales_id` — pemegang berubah di tengah jalan). ALASAN_WAJIB juga untuk keputusan
   kasus, permintaan pegang, dan tolak verifikasi.
⚠️ Akses (`customer_service.can_access_customer(user, cust, untuk=…)`): PENGELOLA (bawaan; kartu 360, riwayat pemilik — PT pengelola)
   · BACA_PT (bacaan tersaring PT: rekening koran, umur piutang, daftar tagih — juga PT lain yang punya dokumen/saldo nyata toko itu)
   · UBAH (tulis atas nama toko — PT pengelola saja). Sales (own_scoped) hanya pemegang/anggota tim.
⚠️ Pesanan: `services/customer_order_guard` — status pelanggan + PT pengelola + pemegang (sales lain → 403 TOKO_SALES_LAIN; toko tanpa pemegang → 403 TOKO_LEPAS "Toko ini belum dipegang sales. Minta Admin Sales/manajer menetapkan pemegang dulu.").
   Pengecualian "pesanan lanjutan" (tidak ditolak): pengganti retur (PT & atribusi pesanan asal), konversi pesanan khusus yang sudah
   disetujui, pengajuan harga atas so_id yang ada.
⚠️ scoped entity_id: customer terpisah per PT pengelola; HP/NPWP yang sama lintas PT = calon kembar (dicek lintas PT).
⚠️ JANGAN BUAT: clients, buyers, pembeli, pelanggan_toko, crm_customers
```

### customer_owner_history  [PLG Tahap 1 — riwayat pemilik toko bertanggal]
```
Collection:  customer_owner_history   Prefix: coh_
Service:     services/customer_ownership.py (SATU-SATUNYA penulis: `buka_riwayat`, `pindah_pengelola`, `lepas`, `pemilik_pada`,
             `pemilik_pada_banyak`, `riwayat_pemilik`) · pembaca atribusi: services/atribusi_sales.py
Router:      routers/customers.py (`POST /customers/{id}/reassign` = Pindah Sales) · routers/crm.py (`GET /customers/{id}/owner-history`)
Satu baris per masa kepemilikan:
  id · customer_id · entity_id (PT pengelola masa itu) · sales_id · sales_name · valid_from · valid_to (null = sekarang) · terbuka (bool)
  kind    enum  buat | pindah_sales | pindah_pt | lepas | ambil | impor | lead | isi_awal | pertahankan
  reason · by_id · by_name · ref (kasus/permintaan, Tahap 2) · created_at
  dari_sales_id · dari_sales_name · dari_entity_id   pada baris `pindah_*`: pemegang SEBELUMNYA (dasar baris `isi_awal` bila toko belum punya riwayat — R2)
  ditutup_karena  string  alasan penutupan baris (mis. "pindah", "gabung") · gabung_ke  string  id target gabung (baris tutup karena gabung)
Index:       uq_owner_history_open — UNIK SEBAGIAN (customer_id) untuk terbuka=true (satu baris terbuka per pelanggan; WAJIB-ADA di verify_contract)
Aturan:      tulis enam langkah terikat CAS (filter pemegang+PT lama + owner_since); `pemilik_pada(customer_id, tanggal)` untuk tanggal
             sebelum baris pertama mengembalikan baris paling awal (R3). Pesanan hasil gabung tanpa potret memakai riwayat toko ASAL
             (`sales_orders.merged_from_customer_id`). Invarian INV-PLG-01/02 di `scripts/integrity_pelanggan.py`.
⚠️ JANGAN tulis koleksi ini dari tempat lain; JANGAN ubah customers.assigned_sales_id / entity_id / sales_team tanpa pintu kepemilikan.
```

### customer_dormancy_cases  [PLB-T5/T6 — kasus toko tanpa belanja, Tahap 2]
```
Collection:  customer_dormancy_cases   Prefix: cdc_
Service:     services/customer_dormancy_cases.py (`buka_kasus`, `putuskan`, `tutup_kasus_basi`) · hitungan "tanpa belanja" SATU-SATUNYA di
             services/customer_dormancy.py (`tanpa_belanja`, `daftar_toko_pt`, `batas_hari`) · tugas harian services/customer_dormancy_job.py
             (06.30 WIB, job `customer_dormancy_scan`) · antrean meja: services/customer_desk_queues.py
Router:      routers/customer_dormancy.py (`GET /customer-dormancy-cases`, `POST /customer-dormancy-cases/{id}/decide`, `GET /customers/{id}/dormancy-case`)
Fields:      id · customer_id · customer_name · customer_code · entity_id · owner_sales_id · owner_sales_name · reference_date · days_without_order · batas
             · status terbuka | dipertahankan | dipindah | dilepas | batal · decision {aksi, by_id, by_name (aktor otomatis = Sistem), at, reason,
             to_sales_id, to_entity_id} · created_at · closed_at
Index:       uq_dormancy_open — UNIK SEBAGIAN (customer_id) untuk status "terbuka" (WAJIB-ADA di verify_contract) · (entity_id, status, created_at)
Aturan:      hari tanpa belanja = hari sejak max(last_order_at lintas PT, tanggal_buku(owner_since atau created_at)); dihitung bila ≥ batas DAN
             (keep_until kosong atau hari ini ≥ keep_until). Pengaturan per PT (bertanggal): `pelanggan.hari_tanpa_belanja` (60),
             `pelanggan.tindakan_tanpa_belanja` (laporan|antrean|lepas; bawaan laporan), `pelanggan.hari_pengingat_sebelum` (0 = mati). Tugas harian idempoten
             (dua kali sehari tak membuat kasus/notifikasi kembar atau lepas ganda). Pindah/lepas lewat `customer_ownership.pindah_pengelola`
             (`ref` = id kasus, `harap_sales_id` = pemegang saat kasus dibuka → 409 GANTI_BERSAING bila berubah). Memutus kasus basi (juga GANTI_BERSAING di
             pintu) → 409 KASUS_TIDAK_BERLAKU, kasus `batal`. Notifikasi mode antrean = ringkas per jalan per PT. Gabung toko: kasus terbuka sumber ditutup
             `batal` "Toko digabung" (`tutup_kasus_toko`) sebelum sapuan `customer_id`.
⚠️ JANGAN tulis koleksi ini dari tempat lain; JANGAN menghitung "tanpa belanja" di luar customer_dormancy.
```

### customer_claim_requests  [PLB-T8 — permintaan pegang toko lepas, Tahap 2]
```
Collection:  customer_claim_requests   Prefix: ccr_
Service:     services/customer_claims.py (`ajukan`, `putuskan`, `batalkan`, `permintaan_terbuka`)
Router:      routers/customer_claims.py (`POST /customers/{id}/claim-requests`, `GET /customer-claims`, `POST /customer-claims/{id}/decide`, `POST /customer-claims/{id}/cancel`)
Fields:      id · customer_id · customer_name · entity_id · requested_by_id · requested_by_name · reason · status diajukan | disetujui | ditolak | dibatalkan
             · decided_by_id · decided_by_name · decided_at · decision_reason · created_at
Index:       uq_claim_open — UNIK SEBAGIAN (customer_id) untuk status "diajukan" (WAJIB-ADA di verify_contract) · (entity_id, status, created_at) · (requested_by_id, status)
Aturan:      sales hanya mengajukan untuk toko tanpa pemegang di PT yang boleh ia akses; satu permintaan terbuka per toko (409 PERMINTAAN_PEGANG_ADA).
             Setuju = `pindah_pengelola(kind="ambil", harap_sales_id="")` (CAS atas "masih lepas"); toko sudah dipegang lewat jalur lain →
             409 TOKO_SUDAH_DIPEGANG + permintaan `dibatalkan` (pemegang yang ada tak tertimpa); toko digabung/nonaktif → 409 PELANGGAN_DIGABUNG/
             PELANGGAN_NONAKTIF + `dibatalkan`. Gabung toko: permintaan terbuka sumber `dibatalkan` "Toko digabung" (`batalkan_terbuka`). Izin memutus:
             `sales_force.assign`.
⚠️ JANGAN tulis koleksi ini dari tempat lain.
```

### pengisian_harga_pokok  [GUDANG-1 — harga pokok roll stok awal / Barang Masuk Manual yang belum berharga (U08)]
```
Collection:  pengisian_harga_pokok   Prefix: ihp_ (id = "ihp_" + sha1(kunci kirim|PT|satuan|barang…)[:20], satu per kelompok × kiriman)
Service:     services/harga_pokok_roll.py   Router: routers/harga_pokok.py (/api/finance/harga-pokok)
Fields:      entity_id · product_ids[] · nama · satuan · harga (per satuan dasar) · rolls[{roll_id, roll_no, product_id, qty, lama}] ·
             dilewati[] · jumlah_roll · panjang · nilai · tanggal · efek_pada · tanpa_jurnal(+_karena) · gl_status · journal_entry_id ·
             batal{rolls, tetap, nilai, alasan, oleh, pada, tanpa_jurnal, efek_pada} · batal_gl_status
Status:      proses → selesai → membatalkan → batal (yang berhenti di tengah diteruskan dari langkah tercatat)
Roll:        unit_cost · base_unit_cost · cost_missing=false · hpp_isi{id, pada, batal}; jejak `roll_cost_history` ber-kunci
Jurnal:      inventory_opening_cost / inventory_opening_cost_reversal (Dr Persediaan / Cr Ekuitas Saldo Awal); tanpa jurnal selama
             nilainya masih akan ikut saldo awal persediaan
Kunci:       `gl_service.kunci_saldo_awal_persediaan(PT)`, sama dengan saldo awal; belum tuntas → `persediaan_berjalan` menahan saldo awal
Index:       uq_ihp_id UNIK (id) · ix_ihp_pt (entity_id, status, created_at)
Izin:        baca = costing.view · isi dan batal = costing.set (Finance, Admin)
```

### bs_penurunan_nilai  [BSK-T1 — penurunan nilai barang BS (turun mutu), BS kiloan]
```
Collection:  bs_penurunan_nilai   Prefix: bpn_ (id = kunci = "bpn_" + sha1(roll_id|sumber|ref_id)[:16], satu per roll × kejadian)
Service:     services/bs_nilai.py (`turunkan_nilai` — satu pintu turun mutu, `ulang_penurunan`) · jurnal gl_service.post_bs_penurunan_mutu
             lewat post_durable (source_type `bs_penurunan_mutu`, source_id = id dokumen) · panel Posting Gagal: posting_registry.KINDS
             `bs_penurunan_nilai`
Fields:      id · kunci · entity_id (PT roll) · roll_id · roll_no · product_id · qty · unit · unit_cost_sebelum · base_unit_cost_sebelum ·
             nilai_sebelum · pct · nilai_sesudah · selisih · unit_cost_sesudah · base_unit_cost_sesudah · sumber regrade | kiloan | po | qc |
             grade | manual | retur · ref {type, id, number} · alasan · tanggal (tanggal buku) · status pending | done · gl_status pending |
             posted | failed | not_required · gl_error · gl_failed_at · journal_entry_id · efek_pada · catatan · created_by {id, name} ·
             created_at · updated_at
Index:       uq_bpn_id — UNIK SEBAGIAN (id) (REQUIRED_UNIQUE_INDEXES) · ix_bpn_status (entity_id, gl_status)
Aturan:      PERIKSA (akses PT, roll stok bersisa, grade BS kecuali sumber kiloan, preflight jurnal) → NIAT → EFEK (nilai roll turun dengan
             CAS atas unit_cost/base_unit_cost/sisa lama + penanda roll `bs_nilai {alasan: turun_mutu, doc_id}` + roll_cost_history) →
             JURNAL (Dr `persediaan.penurunan_mutu` 5-9600 / Cr persediaan) → SELESAI. Persen sisa = pengaturan bertanggal
             `inventory.bs_nilai_sisa_pct` (bawaan 0). Mode kait (`ketat=False`): galat preflight → dokumen `failed`, roll utuh.
⚠️ JANGAN tulis koleksi ini atau menurunkan nilai roll BS dari tempat lain — pakai bs_nilai.turunkan_nilai.
```

### bs_penghapusan  [BSK-T10 — pengajuan penghapusan barang BS, BS kiloan]
```
Collection:  bs_penghapusan   Prefix: hbs_ (id = "hbs_" + kunci kirim layar; nomor "{KODE PT}/HBS-00001", deret per PT `hbs`)
Service:     services/bs_penghapusan.py (`ajukan`, `putuskan`, `lanjutkan`, `daftar`) · jurnal gl_service.post_bs_penghapusan lewat
             post_durable (source_type `bs_penghapusan`, source_id = id dokumen) · panel Posting Gagal: posting_registry.KINDS
             `bs_penghapusan` (status disetujui + gl_status failed/pending) · antrean Pusat Persetujuan `bs_hapus` (jenis `bs_penghapusan`)
Router:      routers/bs.py (`POST /api/bs/penghapusan` bs.create · `GET /api/bs/penghapusan[/{id}]` bs.view ·
             `POST /api/bs/penghapusan/{id}/putuskan` bs.approve)
Fields:      id · kunci · number · entity_id · status menunggu | disetujui | ditolak | selesai · alasan · items [{roll_id, roll_no, bentuk,
             product_id, qty, unit, nilai, unit_cost, base_unit_cost, status_sebelum, hasil "" | dihapus | berubah}] · total_nilai ·
             nilai_dihapus · kontrol_potret (dual_control `hapus_bs`) · diajukan_oleh {id, name} · diajukan_pada · tanggal_ajukan ·
             diputus_oleh {id, name} · diputus_pada · alasan_putusan · tanggal (tanggal buku putusan) · gl_status pending | posted |
             failed | not_required · gl_error · gl_failed_at · journal_entry_id · journal_entry_ids · selesai_pada · created_at · updated_at
Index:       uq_hbs_id — UNIK SEBAGIAN (id) · uq_hbs_number — UNIK SEBAGIAN (entity_id, number) (REQUIRED_UNIQUE_INDEXES) ·
             ix_hbs_status (entity_id, status, created_at)
Aturan:      Ajukan: barang BS satu PT, status available/damaged, tidak dipesan → roll `hold` + `bs_hapus_id` (tidak bisa dijual).
             Setujui: PERIKSA semua barang (masih hold dengan id ini, sisa & nilai sama) + preflight jurnal bila bernilai → CAS dokumen
             menunggu→disetujui → per barang mutasi `bs_dihapus` + `hold → consumed` (sisa 0) + tag RFID pensiun (`bs_dihapus`) →
             JURNAL Dr `persediaan.penghapusan` 5-9500 / Cr persediaan (Σ nilai barang yang dihapus; 0 → tanpa jurnal) → selesai.
             Tolak (alasan wajib): barang kembali ke `status_sebelum`. Kontrol dua orang `kontrol.hapus_bs.*` (potret saat diajukan).
⚠️ JANGAN tulis koleksi ini atau menghapus barang BS dari tempat lain — pakai bs_penghapusan.ajukan / putuskan.
```

### warehouses
```
Collection:  warehouses
Router:      routers/warehouses.py
Schema:      schemas.py → WarehousePayload
Component:   AdminView.jsx (tab Warehouse)
Key Fields:
  id          string   prefix "wh_" (contoh: wh_jakarta, wh_bandung)
  code        string   format: "WH-XXX"
  name        string
  city        string
  lat, lng    float    koordinat GPS
  active      bool
  zones       list     [{id, name, racks: [{id, name, bins: [{id, code, capacity}]}]}]
  created_at  string
  is_test     bool     FIX-1 (K-B1-10) — penanda data uji (skrip fix_data_2026_11_09_tandai_data_uji.py, bisa
                       dibalik); gudang bertanda tidak ditawarkan di pemilih bawaan & tampilan "semua lokasi".
                       Field yang sama dipakai `warehouse_sites` & `business_entities`.

⚠️ Hierarchy: Zone → Rack → Bin
⚠️ FIX-1 — `zones` lewat PATCH dialihkan ke jalur struktur berpenjaga (save_warehouse_structure); kunci
   struktur/profil (zones, sharing_mode, entity_ids, site_id, roles, storage_rules, gate_config, stock_mode,
   storage_form, active, loading_check_policy) hanya admin & Admin Gudang.
⚠️ Lokasi kerja akun: users.location_site_ids / location_warehouse_ids — pagar keras peran `warehouse`
   (setelan wms.location_scope_enforced) + saringan TAMPILAN bawaan semua peran (header X-Location-Scope).
⚠️ JANGAN BUAT: gudang, depot, storage_location sebagai collection terpisah
⚠️ Zone/Rack/Bin adalah EMBEDDED dalam warehouse document
```

### uoms
```
Collection:  uoms
Router:      routers/uoms.py
Schema:      schemas.py → UOMPayload
Component:   AdminView.jsx (tab UOM)
Default UOMs:
  uom_meter  → MTR (length, precision 2)
  uom_yard   → YRD (length, precision 2)
  uom_roll   → RLL (volume, precision 0)
  uom_pcs    → PCS (count, precision 0)
Key Fields:
  id, code, name, base_type (length|volume|weight|count), precision, status

⚠️ JANGAN BUAT: satuan, unit_ukur, measurement
```

### sales_orders
```
Collection:  sales_orders
Router:      routers/sales_orders.py
Schema:      schemas.py → SalesOrderCreate, SalesOrderItemIn
Component:   SalesPortal.jsx, OrdersView.jsx, CartPanel.jsx
Status Lifecycle:
  reserved → waiting_approval → approved → confirmed → dispatched → done
  (cancelled tersedia di setiap stage)
Key Fields:
  id          string   prefix "so_"
  number       string  format: "SO-NNNNN"  (FIELD = "number", BUKAN "order_number")
  customer_id  string  FK → customers.id
  customer_name string SNAPSHOT (denormalized)
  # PLG Tahap 1 (12 Des 2026) — sales, alamat & cap waktu (audit B §1.1 baris 1):
  sales_name / sales_team[] / sales_attribution[]  POTRET sales saat pesanan dibuat: sales_attribution = [{sales_id, split}]
                       (KP-1/KP-6: angka lama tetap milik sales pada waktu itu; pesanan lama tanpa potret diisi skrip `atribusi`)
  sales_attribution_sumber  string  "isi_awal" = potret diisi belakangan oleh `scripts/pelanggan_rapikan.py` (bukan saat buat)
  merged_from_customer_id   string  diset SEKALI saat pesanan dipindah karena gabung pelanggan (toko ASAL) — dasar pemilik-pada-tanggal
                       & belanja pertama per toko asal
  shipping_address_id  string  SELALU id alamat pelanggan yang dipakai (bukan teks bebas); alamat dipakai pesanan tak bisa dihapus (ALAMAT_DIPAKAI)
  shipping_address     {recipient_name, phone, city, address,…} POTRET saat buat · customer_city / shipping_city potret kota
  billing_address      {…} POTRET alamat tagih bila lengkap saat pesanan dibuat (G2-A); {} = dibaca dari pelanggan saat cetak.
                       Pesanan lama tanpa kunci ini memakai shipping_address. `shipping_address` boleh {} untuk ambil sendiri
  created_at           cap waktu; tanggal "belanja" = book_date.tanggal_buku(created_at) (WIB)
  # Definisi BELANJA (satu fungsi: services/customer_activity.saring_belanja / adalah_belanja): status ∉ {cancelled, draft, expired,
  # rejected}, order_type ≠ "sample", replacement_for_return kosong, pelanggan bukan shared_walk_in.
  # Pesanan hanya lahir di PT pengelola toko oleh pemegangnya (customer_order_guard), kecuali pengganti retur / pesanan lanjutan.
  items        list    [{product_id, product_name, sku, quantity, unit, price, subtotal,
                          discount_percent, discount_amount, line_total}]
                        (FIELD item = "quantity" & "price"; BUKAN "qty"/"unit_price")
                        subtotal = price×quantity (GROSS, invarian); line_total = subtotal−discount_amount
                        items[].commission_rule  KA-4 — potret aturan komisi baris (v1) saat pesanan dibuat:
                          {v, sumber (pesanan|isi_awal), dipotret_pada, artikel{id,nama,kode}|null,
                           tarif{id, asal_tingkat (varian|artikel|kategori), asal_lingkup (pt|semua_pt), per_unit_amount,
                           margin_cap_pct, discount_*}|null, price_basis, acuan, price_bands, price_source_rules}
                          Pesanan lama diisi sekali oleh `bootstrap.backfill_so_line_commission_rule` (sumber "isi_awal").
                        items[].versi_warna  int  VP-3 — nomor versi warnanya; hanya bila warna itu punya lebih dari satu versi
  versi_approvals list VP-3 — kata toko soal versi warna: [{id "vera_", jenis (campur|ganti), product_ids, versi, product_name, approved_by,
                       note, source, by, by_id, at, dicabut?{by, by_id, at, reason, pertahankan}}]. Hanya "campur" yang belum dicabut mengizinkan dua
                       versi satu warna di satu pesanan. Satu penulis: `services/versi_warna.py` (INV-VP-03)
  backorders   list    [{…, versi_wait}]  VP-3 — true = menunggu versi itu juga, tidak diisi sebagian
  allocations  list    [{warehouse_id, warehouse_name, warehouse_city, product_id, quantity}]
                        SNAPSHOT fulfillment (top-level, dipakai render dokumen)
  status       enum    (lihat lifecycle di atas)
  credit_hold  bool    CR-T3 — penanda TUNGGAL "Tahan kredit" (gerbang kredit; sub-status `tahan_kredit`): ditolak
                       `confirm_core` & `dispatch_guard` walau titik periksanya mati
  credit_hold_info     {since, checkpoint, reasons[{code, result, message}], exposure, by} — tahanan berjalan (null = tidak)
  credit_hold_history  [{…info, released_at, released_by, release_reason, release_result, override_id}] satu baris/tahanan
  pay_before_ship bool CR-T3 (K-27) — lahir untuk pelanggan yang sedang ditahan dengan termin bayar penuh dulu →
                       gerbang bayar kirim memakai 100 %
  pay_hold     {since, due_at, required, basis} | absen — Lapor Bayar LB-T2: pesanan `approved` wajib bayar dulu
                       (hitungan `dispatch_payment_gate.evaluate`; bukan sample / SO Pesanan Khusus) ditahan SEBELUM
                       gudang (sub-status `menunggu_bayar`);
                       ditulis `pay_hold_service.start` (idempoten), dicabut `clear_if_paid` / `confirm_core` / OD;
                       `release.waiting = "bayar"` = "Periksa & lepas" sudah ditekan, dilepas otomatis sesudah dibuka
                       · laporan bayarnya di koleksi `payment_reports` (`services/payment_report_service.py`). G4-B:
                       `lebih_sisa_dikonfirmasi` bool (T1/D2 — pelapor mengonfirmasi nominal di atas sisa tagihan),
                       `lebih_bayar_titipan` float (T1 — bagian kwitansi laporan yang jadi titipan pelanggan; jejak =
                       keputusan selisih `deposit` alasan `customer_overtransfer`), `kontrol_potret` object (T2/D3 —
                       potret `dual_control.potret_keputusan("lapor_bayar")` saat laporan dibuat; empat mata Terima).
                       G5-A T2: `jenis` ("titipan" = Lapor titipan tanpa pesanan: `order_id` kosong, `customer_id`
                       wajib; Terima → kwitansi `jadikan_titipan`) — rute `GET/POST /customers/{id}/payment-reports`
  credit_gate_at_order potret hasil gerbang kredit saat pesanan dibuat (D3) · credit_override_id · credit_override_used
                       {id, amount, reason_label, decided_by}
  total_amount float    = Σ items.subtotal (GROSS — invarian verify_data_integrity L4)
  # Fase 1B — breakdown diskon + PPN (field TERPISAH agar total_amount tetap GROSS):
  items_discount_total   float
  order_discount_percent float   order_discount_amount float   discount_total float
  net_subtotal float   = total_amount − discount_total (= DPP base)
  dpp float   ppn_rate float   ppn_mode enum(excluded|included)   is_pkp bool
  ppn_amount float   grand_total float  (= yang dibayar customer)
  payment_term_code string   payment_term_name string   payment_status enum(pending|paid_partial|paid)
  payment_term_days int      potret hari termin saat pesanan dibuat/diganti termin (SSOT-10); pesanan lama tanpa ini → master
  # PK-32 (K-14) — tagihan tambahan dari nota debit amandemen; `grand_total` dan `items[]` TIDAK diubah nota
  extra_billing_lines list [{id "xbl_", debit_note_id, debit_note_number, description, net, ppn, gross,
                          due_date (tanggal nota + hari termin pesanan), created_at}] — ditulis HANYA
                          `credit_note_service.settle` ($push bersyarat id nota belum ada)
  # NILAI TAGIHAN = grand_total + Σ extra_billing_lines.gross (`customer_service._order_grand_total`);
  # nilai efektif pendapatan = nilai tagihan − Σ nota kredit amandemen (`gl_service.order_effective_totals`)
  credit_note_lock / credit_note_lock_until  PK-32 — kunci penerbitan nota kredit (batas total, ±30 dtk)
  # PM-T2 — cara bayar & rekening tujuan (master PM-T1), kode bayar:
  payment_method_code string  kode kanonik daftar induk cara bayar | "" (belum ditentukan; pesanan lama & bawaan)
  receiving_account_id string FK → bank_accounts.id (PT pesanan, penerimaan pelanggan, melayani cara bayar) | ""
  receiving_account  {bank_name, account_number, holder_name}  POTRET saat dipilih (D3) — dokumen lama tetap
                     menyebut rekening yang berlaku saat itu; {} bila tanpa rekening
  payment_code string  kode bayar tingkat pesanan (hanya pesanan bayar-dulu, diisi saat dikonfirmasi) | ""
  tax_override string  "" (ikut PKP PT) | "non_ppn" — PK-45 (K-33): "non_ppn" butuh izin `order.tax_override`
  tax_override_reason string  PK-45 — alasan pesanan tanpa PPN (≥ 10 huruf); terisi HANYA bila tax_override == "non_ppn"
  # Fase 1B — approval dinamis (dari approval_rules):
  approval_required bool   required_approval_role string|null   approval_amount float
  sales_name   string
  # PS-21 — permintaan repeat/restock dari layar order (jejak ke PR; TANPA koleksi baru)
  restock_requests list  [{pr_id, pr_number, status, items[{product_id, product_name,
                          quantity, unit}], total_est_amount, requested_by, requested_by_id,
                          requested_at, reason}]
  last_restock_note string  ringkasan permintaan terakhir (untuk tampilan cepat)
  ar_demo_offset int?   HANYA data demo — ditulis scripts/seed_ar_due_soon_demo.py
  shipping_address_id string
  reservation_expires_at string  UTC ISO
  created_at, updated_at string

⚠️ JANGAN BUAT: orders, customer_orders, so_list, penjualan
⚠️ Stock reservation terjadi di inventory_balances SAAT order dibuat
⚠️ Alur kirim: pesanan dilepas ke gudang → tugas ambil turun sendiri → picking list → (Transit) → Siap dimuat → Buat pengiriman → Berangkat (`docs/kartu/ALUR-KIRIM.md`)
⚠️ Fase 1B: pricing dihitung services/config_service.compute_order_pricing (PPN ikut PKP entitas);
   approval via evaluate_approval + role_satisfies. INVARIAN: total_amount & item.subtotal tetap GROSS.
  # BSK (BS kiloan, 17 Des 2026):
  quality_class string  "bs" = Pesanan BS (juga di setiap baris items[].quality_class); tanpa field = pesanan reguler. Pendapatan ke akun
                        penjualan.pendapatan_bs (4-1100), tanpa insentif (insentif.hitung_penjualan_bs). Pintu: services/bs_penjualan.py
```

### inventory_lots  [FASE C IMPLEMENTED — Lot KELAS SATU + Genealogi + Recall (D-10/D-26/D-27)]
```
Collection:  inventory_lots           Prefix: lot_
Router:      routers/lots.py                  Schema: schemas_lots.py
Services:    services/lot_service.py        (SSOT: nomor, agregat, split/merge/rework, kebijakan)
             services/lot_trace_service.py  (silsilah · recall · label/QR)
             services/lot_migration.py      (backfill IDEMPOTEN — dipakai bootstrap, seed, CLI)
Migrasi:     backend/scripts/migrate_fase_c_lots.py  (--dry-run)
Component:   features/inventory/lots/LotsView.jsx + LotParts.jsx + LotDetailPanel.jsx
             + LotGenealogyTree.jsx + LotRecallPanel.jsx + LotActionModals.jsx + lotApi.js
Nav:         Gudang → Stok & ATP → tab "Lot & Silsilah" (view: admin/manager/warehouse/sales;
             mutasi: inventory:update; kebijakan: admin/manager)
Key Fields:
  id                string  prefix "lot_"
  lot_number        string  UNIK — "KSC/LOT-YYMM-####" (per entitas · D-26; deletion-safe)
  entity_id         string  entitas penomoran (dipakai sequence number_sequences)
  owner_entity_id   string  PEMILIK lot (selaras inventory_rolls · KN_15) → SCOPED
  product_id, sku, product_name, unit, warehouse_id   (snapshot ringan utk tampilan/label)
  stage, fabric_type  enum  snapshot domain Fase A (roll_domain_snapshot)
  source            enum    receiving|makloon|production|split|merge|rework|return|transfer|
                            adjustment|migration|manual      (registry enum `lot_source`)
  source_ref        object  {type,id,number} → wms_task|purchase_order|makloon_order|
                            work_order|lot|sales_return|legacy_roll|manual
  supplier_lot      string  nomor lot versi supplier (titik input GR & inspeksi QC)
  dye_lot           string  batch warna; shade_ref string (referensi shade/Pantone)
  supplier_id, supplier_name
  process           object  {process_type, partner_id, partner_name}  (rework/makloon)
  parent_lot_ids    array   genealogi HULU (dua arah, WAJIB bebas siklus)
  child_lot_ids     array   genealogi HILIR
  lot_status        enum    karantina|released|in_process|hold_shade|rework  (registry `lot_status`)
  status_history    array   {status, status_before, reason, actor, at}
  roll_count, active_roll_count, qty_initial, qty_remaining, qty_available, status_breakdown
                            ← PROYEKSI: selalu recompute dari inventory_rolls (TIDAK pernah $inc)
  legacy_lot_codes  array   jejak string lot lama (mis. "LOT-001", "LOT-MIGRATED")
  merged_into       string? diisi bila lot digabung ke lot lain (jejak audit)
  ganti_varian_sewa object? KODE Task 7 — sewa SINGKAT {token, at} (TTL 30 dtk) di lot ASAL saat lot anak pindah varian
                            grade dicari/dibuat (satu lot anak per lot asal × produk tujuan walau regrade serentak).
                            Lot anak: `source=split`, `source_ref {type: "ganti_varian_grade", id: <lot asal>}`, genealogi ke
                            lot asal (`lot_service.resolve_or_create`; lot tidak lintas produk, INV-LOT-05). Roll kembali
                            ke varian asal → lot asal.
  note, created_at, updated_at, created_by, created_by_name
Index:  lot_number · (owner_entity_id, created_at) · (product_id, owner_entity_id) ·
        (source_ref.id, product_id) · legacy_lot_codes · dye_lot · supplier_lot ·
        lot_status · parent_lot_ids · child_lot_ids
Invarian: INV-LOT-01..06 (scripts/verify_data_integrity.py → L4-LOT)
Field baru pada koleksi lain: inventory_rolls.lot_id + .supplier_lot ·
        inventory_movements.lot_id · wms_tasks.lot_ids/lot_numbers/supplier_lot/lot_warnings ·
        mfg_work_orders.output_lot_id/input_lot_ids · makloon_orders.steps[].lots[].lot_id
LARANGAN NAMA: jangan buat `lots`, `dye_lots`, `batches`, `stock_lots` — pakai `inventory_lots`.
```
```
Collection:  uom_conversion_rules   Prefix: uomr_
Router:      routers/uom_conversions.py      Schema: schemas_uom.py
Services:    services/uom_rules_service.py (registry + toleransi + JEJAK konversi)
             services/uom_service.py        (MATEMATIKA konversi — SATU tempat, R3)
Component:   features/admin/uom/UomConversionView.jsx + UomConversionParts.jsx
             components/UomInputConvert.jsx · components/UomConvertHint.jsx
             hooks/useUomConversions.js   (SSOT FE — komponen dilarang hardcode satuan, R7)
Nav:         Produk & Harga → Konversi Satuan (admin & manager; ubah butuh izin uom:update)
Key Fields:
  id            string  prefix "uomr_"
  from_unit     string  kode satuan asal (ternormalisasi: "yd" → "yard", "pcs" → "piece")
  to_unit       string  kode satuan tujuan
  kind          enum    fixed (faktor fisika/standar) | pack (ukuran kemasan roll/bal/cone/box)
                        | formula (lintas dimensi, butuh spesifikasi produk)
  factor        float   > 0 untuk fixed/pack (1 from_unit = factor × to_unit); 0 untuk formula
  formula       enum?   gsm_width  (kg = meter × GSM × lebar ÷ 1000 — KN_18 §3.1)
  dimension     enum    length | weight | count | area | cross
  label, note   string  label ringkas + catatan user
  status        enum    active | inactive   (SATU aturan aktif per pasangan from→to)
  source        enum    standard (di-seed migrasi/bootstrap) | user
  created_by, created_at, updated_by, updated_at
Endpoints:   GET  /api/uom-conversions/catalog   (katalog satuan + jenis + formula + setting)
             GET  /api/uom-conversions/rules?status&dimension&kind
             POST /api/uom-conversions/rules · PATCH /api/uom-conversions/rules/{id}
             POST /api/uom-conversions/rules/{id}/status?status=active|inactive
             GET/PUT /api/uom-conversions/settings      (toleransi — configurable)
             POST /api/uom-conversions/convert          (hasil + JEJAK; dipakai FE & dokumen)
             POST /api/uom-conversions/check-variance   (level ok|warn|block)
             GET  /api/uom-conversions/usage?limit      (jejak konversi dokumen — audit D-07)
Urutan resolusi faktor (dikunci server):
  satuan sama → uoms.factor_to_base → products.uom_conversions[] → aturan GLOBAL aktif
  → formula GSM × lebar → 1-hop lewat satuan dasar → HTTP 400 (tidak pernah diam-diam 1:1)
system_settings scope="uom" (kebijakan toleransi, dapat diubah user tanpa deploy):
  warn_pct (default 2) · block_pct (default 5) · allow_override (bool) ·
  precision (0–6) · require_trail (bool) · updated_at · updated_by
JEJAK konversi (D-07) disimpan sebagai objek `uom_trail` pada:
  purchase_orders.items[] · purchase_requisitions.items[] · wms_tasks (GR)
  {doc_uom, doc_qty, base_uom, base_qty, factor, source, rule_id, formula, path[],
   context, converted_at, source_migrated?}
  source ∈ same_unit | fixed_uom | product_override | global_rule | formula_gsm_width | hop_base
wms_tasks (GR) tambahan Fase B:
  conversion_variance {level(ok|warn|block), variance_pct, expected_kg, actual_kg, factor,
                       message, override_reason?, overridden?} · needs_review bool
Invarian: INV-UOM-01 aturan sah & satu aktif per pasangan · INV-UOM-02 jejak konsisten
  (doc_qty × factor == base_qty == quantity_base) · INV-UOM-03 toleransi sah
  (0 < warn ≤ block ≤ 100, precision 0–6) · INV-UOM-04 selisih di luar toleransi ditandai
  needs_review & yang di atas blokir wajib beralasan.
Migrasi:  backend/scripts/migrate_fase_b_uom.py (idempoten; --dry-run tersedia)
⚠️ JANGAN BUAT: `uom_conversions` (koleksi), `unit_conversions`, `konversi_satuan`,
   tabel konversi per kontrak/mitra — keputusan pemilik: registry GLOBAL + override
   master produk. Faktor per produk TETAP di `products.uom_conversions[]`.
⚠️ JANGAN menghitung faktor di frontend — pakai POST /api/uom-conversions/convert.
```

### invoices
```
Collection:  invoices
Router:      routers/invoices.py
Schema:      schemas.py → PaymentSimulationCreate
Key Fields:
  id, number ("INV-NNNNN-NN"), order_id, order_number, customer_id, customer_name, entity_id,
  amount (= grand_total order), status (paid), method, created_by, created_at
  # Fase 1B — snapshot pajak untuk Faktur/Invoice:
  total_amount, discount_total, net_subtotal, dpp, ppn_rate, ppn_mode, ppn_amount, grand_total,
  payment_term_code, payment_term_name

⚠️ SIMULATED payment — belum real gateway
⚠️ amount default = order.grand_total (server-authoritative); jangan embed _id sub-dok (RC ObjectId)
⚠️ JANGAN BUAT: bills, tagihan, faktur sebagai collection terpisah
```

### inventory_balances
```
Collection:  inventory_balances
Router:      routers/inventory.py
Component:   InventoryStockView.jsx
Key Fields:
  id           string   prefix "bal_"
  product_id   string   FK → products.id
  warehouse_id string   FK → warehouses.id
  owner_entity_id string FK → business_entities.id   [IMPLEMENTED Fase 0.5 — kepemilikan, 3-key]
  on_hand_qty  float    total fisik (= Σ bucket fisik)
  available_qty / reserved_qty / committed_qty / picked_qty / packed_qty / quarantine_qty / blocked_qty / damaged_qty  float (bucket fisik)
  on_order_qty / in_transit_inbound_qty / in_transit_transfer_qty / in_transit_intercompany_qty / in_transit_sales_qty  float (pipeline/transit)
  owned_qty / incoming_qty / atp_qty  float (derived)
  in_transit_qty float  legacy alias (= Σ transit)
  updated_at   string

⚠️ UNIQUE per (product_id + warehouse_id + owner_entity_id)  [IMPLEMENTED Fase 0.5]
   Balance = PROYEKSI/cache yang diturunkan dari inventory_rolls (SSOT fisik) via roll_service.rebuild_balance().
   [KN_15 §3.4] Bucket DETAIL: fisik (available/reserved/committed/picked/packed/quarantine/blocked/damaged→on_hand)
   + transit (on_order/in_transit_*) + derived (owned/incoming/atp). Status: IMPLEMENTED Fase 0.5.
⚠️ JANGAN pindahkan stok dengan update langsung — selalu buat inventory_movements + rebuild_balance
⚠️ JANGAN BUAT: stock, stok, stock_levels, inventory_count, stock_units, rolls (lepas)
```

### inventory_rolls  [IMPLEMENTED Fase 0.5 — koleksi baru, SSOT fisik]
```
Collection:  inventory_rolls            Prefix: roll_
Router:      routers/inventory.py (atau routers/rolls.py saat coding)
Component:   InventoryStockView.jsx (+ stock-breakdown matrix), SalesPortal (visibilitas)
Status:      DRAFT / PROPOSED (belum ada di DB/kode). Lihat KN_15.
Key Fields:
  id               string   prefix "roll_"  (1 dokumen = 1 roll fisik)
  product_id       string   FK → products.id  (katalog SHARED)
  owner_entity_id  string   FK → business_entities.id  (KEPEMILIKAN — wajib utk internal)
  ownership_type   enum     internal | supplier_consignment | reseller_consignment
                            (DEFAULT internal; konsinyasi DISIAPKAN, default OFF — KN_16 G1)
  consignor_ref    object?  {type: supplier|customer, id, name}  (bila konsinyasi)
  warehouse_id     string   FK → warehouses.id  (LOKASI gudang — netral)
  bin_id           string   lokasi detail (Zone→Rack→[Level]→Bin)
  lot              string   dye-lot generik (WAJIB) — penentu warna/celup (gate: harus terisi)
  dye_lot          string   P0-4 — dye lot AKTUAL tekstil (default = `lot` agar backward-compatible)
  batch            string   batch produksi/pembelian
  roll_no          string   nomor/serial roll fisik (label)
  length_initial   float    panjang awal aktual (catch weight)
  length_remaining float    sisa panjang (0 ≤ x ≤ length_initial)
  unit             string   base unit (meter|yard|...)
  grade            enum     [FASE A · D-01] A | A1 | A2 | B | BS  (rank 1..5; BS = barang sortir)
                            ⚠️ diubah HANYA lewat services/grade_service.py (PS-09)
                            KODE Task 7 (P-12): pada produk yang KODE-nya membawa grade (`grade_dalam_kode`: varian
                            `…-002[-B]`, induk lama bersumbu grade) ganti grade = PINDAH roll ke varian grade-nya
                            (`grade_variant_service`; lihat `ganti_varian_op`)
  grade_source     enum?    [FASE A · D-23] qc_inspection | quarantine_release | manager_override | migration
                            [PP-17] + repair_receive | cutting_remnant | return_reversed (`domain_registry.GRADE_CHANGE_SOURCES`)
  grade_updated_at string?  [FASE A] waktu perubahan grade terakhir
  grade_history    list     [FASE A · PS-09] [{grade_before, grade_after, rank_before, rank_after,
                            direction, source, source_label, reason, changed_by, changed_by_id,
                            changed_by_role, changed_at}] — WAJIB terisi setiap perubahan grade;
                            PP-17: kolom dan riwayatnya hanya dari `grade_service.tulisan` / `set_roll_grade`
  stage            enum?    [FASE A · PS-01] snapshot stage produk saat roll dibuat
  fabric_type      enum?    [FASE A · PS-02] snapshot woven|knit dari master produk
  qc_grade         string   P0-4 — grade hasil keputusan QC (saat accept; = grade)
  defects          list     P0-4 — profil cacat tekstil [string] (mis. ["belang","noda"])
  status           enum     receiving|quarantine|available|reserved|committed|picked|packed|hold|wip|
                            blocked|damaged|in_transit_transfer|in_transit_sales|in_transit_inbound|
                            in_transit_intercompany|subcon|delivered|consumed|returned_supplier
                            — [FIX-10 · SSOT-1] SSOT kosakata = `services/roll_state.STATUSES` (label = FE
                            `utils/statusVocab.js` DOMAIN_LABELS.roll). ⚠️ status DIUBAH HANYA lewat
                            `roll_state.transition()` (daftar-izin `ROLL_TRANSITIONS` + CAS + `status_history[]`
                            + rebuild saldo) — guardrail INV-ROLL-02 `verify_roll_status_writer.py`. Kode lama
                            registry `on_order/cross_dock/sold/returned/scrapped` tidak pernah ditulis (dibuang);
                            `allocated` = status alokasi SO (`sales_orders.allocations[].status`), BUKAN status roll.
  status_history   list     [FIX-10] [{status, timestamp, user, note, from, action, ref_type, ref_id, ref_no}]
                            (bentuk SSOT `services/status_history.py`, ≤ 30 entri terakhir; roll lama tanpa riwayat)
  tracking_mode    enum     rfid | barcode | document | manual   (stok visible TANPA RFID — KN_15 §7B)
  earmarked_for    object?  {type: sales_order|special_order, id}  (pegging supply↔demand)
  location_type    enum     warehouse_bin|transit_in|transit_out|cross_dock|drop_ship|transit_transfer
  reserved_ref     object   {type: sales_order|transfer, id}
  unit_cost        float?   HPP final per BASE unit (P0-5: base + Σ landed cost; NULLABLE bila tak ada harga PO)
  base_unit_cost   float?   P0-5 — HPP dasar per unit dari harga PO saat GR (sebelum landed cost)
  landed_cost_total float   P0-5 — Σ biaya landed cost yang dialokasikan ke roll ini (audit; default 0)
  landed_cost_refs list     P0-5 — daftar voucher landed cost (LCV-NNNNN) yang sudah di-apply
  writeoff_je_id, writeoff_je_number, writeoff_amount  — jurnal hapus-buku scrap retur (R5.1)
  writeoff_unit_cost, writeoff_base_unit_cost  float  [PK-27 · IV-02] biaya roll sesaat sebelum di-scrap; scrap
                            menolkan `unit_cost`/`base_unit_cost` (nilai sudah keluar dari 1-1300), batal scrap
                            (`reverse_writeoff`) memulihkannya dari dua field ini. Roll scrap lama: skrip
                            `scripts/migrasi_pk27_biaya_roll_scrap.py` (H3); invarian GL-SCRAP
  acquired         object   {via: po|transfer|initial|adjustment|return, ref_id, date}
  grade            string?  Grade tekstil (A|A+|B|C|BS) — P0-4 / di-set objektif oleh inspeksi 4-Point (6.2)
  defects          list     profil cacat; P0-4 free-text atau 6.2 [{point_value 1..4, count, note}]
  inspection       object?  Fase 6.2 — {points, grade, defects[], gsm_actual?, width_actual?, thresholds, inspected_by, inspected_at}
  rfid_tag_id      string?  FK → rfid_tags (Fase 5)
  label_cetak_ulang object? KODE Task 4 — {sebab "kode_produk_diganti", kode_lama, kode_baru, batch, at}: label tertempel masih
                            mencetak kode produk LAMA (alat ganti kode). Roll ber-tag aktif masuk daftar Cetak & Verifikasi
                            (`/rfid/print-candidates` `print_state: "kode_berubah"`; cetak → GANTI TAG (KODE Task 8, R-T8a):
                            SATU job `rfid_tag` source `retag` `reason_code kode_berubah` — EPC baru ditulis ke chip, tag
                            lama pensiun `replaced:kode_berubah`; izin `wms.approve`, tanpa izin → baris dilewati
                            `butuh_izin_ganti_tag`; job teks lama terbuka / perpindahan → `di_antrean` / `bergerak`. Tidak
                            ada lagi job `text_reprint` dari jalur ini. Roll tanpa tag → label QR berkode baru `kind
                            qr_label`); `label_changes` memuat "kode". Padam saat label berkode baru terkonfirmasi
                            tercetak (`rfid_print_service.padam_tanda_kode_lama`). Indeks parsial `ix_kode_label_cetak_ulang`.
                            KODE Task 7 — juga `sebab "grade_varian"` (`batch` = id pindah `gvg_…`, `kode_lama` = kode yang
                            tercetak, `kode_baru`): roll pindah varian grade; kembali ke kode yang tercetak → tanda padam.
                            KODE perbaikan M-4 — alat ganti kode pada roll yang SUDAH bertanda: `kode_lama` tanda lama (kode
                            tercetak) dipertahankan, tanda lama disimpan di `sebelum` (dipulihkan `--batalkan`). Perbaikan
                            (i) — roll berlabel QR saja (tanpa tag RFID) tampil `print_state "kode_berubah"`
                            `label_jenis "qr"` (label QR kode baru, `kind qr_label`); daftar disaring sebelum batas.
  ganti_varian_op  object?  KODE Task 7 (P-12) — penanda SEMENTARA pindah varian grade (`grade_variant_service`):
                            {id gvg_…, dari, ke, kode_lama, kode_baru, nama_baru, grade_lama, grade, varian_dibuat, qty, unit,
                            warehouse_id, owner_entity_id, lot_lama, lot_lama_id, lot_baru, lot_baru_id, source, reason,
                            actor, at, jalan}. Ditulis BERSAMA `product_id`/lot/salinan `sku`·`product_name` (+ grade lewat
                            `set_roll_grade`) dalam SATU CAS; langkah lanjutan (`selesaikan`, idempoten, sewa `jalan` TTL 120
                            dtk: mutasi `ganti_varian_grade`, saldo 2 segmen, agregat 2 lot, `rfid_tags`, `label_cetak_ulang`,
                            audit `roll_varian_grade`) menghapusnya; tertinggal (proses mati) → diteruskan saat roll disentuh
                            grade/Ubah data/pindah lagi, saat server start, dan oleh job penjadwal `grade_varian_sweep`
                            (KODE perbaikan M-3: penanda lebih tua dari `SEWA_TTL`, `sapu_ganti_varian_macet`).
                            HPP/`unit_cost` TIDAK berubah, tanpa jurnal.
                            `grade_history[]` entri pindah + `varian_op, product_id_before/after, sku_before/after`.
                            Roll lahir/diputus ber-grade lain dari grade kodenya (QC kedatangan, retur lepas karantina /
                            cutloss / qc2 stok, BMM, GRN tanpa QC, terima makloon langkah terakhir) → `selaraskan_roll`
                            (mode kait). Roll dicadangkan/dipindah/bukan di gudang → 409 `GRADE_ROLL_DIPEGANG` /
                            `GRADE_ROLL_BUKAN_DI_GUDANG`; varian target nonaktif → 409 `VARIAN_GRADE_NONAKTIF`.
  is_remnant       bool     true bila roll = sisa potongan (barang sisa; BUKAN BS = barang sortir)
  created_at, updated_at, created_by, created_by_name

⚠️ SSOT fisik stok. inventory_balances = PROYEKSI yang di-rebuild dari sini.
⚠️ Reservasi terjadi di LEVEL ROLL (atomic find_one_and_update status available→reserved).
⚠️ Penjualan owner-scoped: roll hanya boleh dijual entitas pemiliknya (owner_entity_id == SO.entity_id).
⚠️ JANGAN BUAT: stock_units, rolls (lepas), stock — gunakan inventory_rolls (namespace inventory_*).
  # BSK (BS kiloan, 17 Des 2026) — field tambahan, semua opsional (tanpa field = roll biasa):
  bentuk        string  "karung" (BS kiloan: satuan kg, nomor KRG-…, tidak pernah dipotong) | tanpa field = roll. Enum BENTUK_STOK
  bs_asal       object  {sumber makloon|regrade|stok_awal, ref_type, ref_id, ref_number, step_seq, roll_asal[]} — asal karung (BS_SUMBER)
  bs_nilai      object  {alasan makloon|karung|turun_mutu, pada, ref, doc_id} — penanda "bernilai 0 dengan sengaja" / sudah diturunkan nilainya
  bs_po         object  {keputusan klaim|terima, grn_id, po_id, oleh, pada, alasan} — keputusan BS dari PO (penerimaan barang)
  bs_hapus_id   string  id bs_penghapusan yang menahan roll/karung (status hold) sampai disetujui/ditolak
  bs_jadi_karung string kunci kirim Turunkan ke BS (hasil karung) — penanda roll sudah dikonsumsi jadi karung (idempotensi)
⚠️ BSK: roll BS & karung TIDAK ikut alokasi pesanan reguler; hanya Pesanan BS (sales_orders.quality_class "bs"). Nilai roll diubah hanya lewat
   bs_nilai.turunkan_nilai; karung dibuat hanya lewat services/bs_karung.py.
```

### inventory_movements
```
Collection:  inventory_movements
Router:      routers/inventory.py · routers/movement_report.py (ADAPTASI P2: Laporan Mutasi & Kartu Stok —
             GET /api/inventory/movement-report/summary|rows, GET /api/inventory/stock-card)
Component:   InventoryStockView.jsx (tab Mutasi → wms/inventory/MovementReport.jsx; panel saldo → StockCardPanel.jsx)
Movement Types: SATU katalog — backend/services/movement_catalog.py (MOVEMENT_TYPES: label, arah
  masuk|keluar|pindah|non_fisik, fisik), dibaca layar lewat GET /api/inventory/movement-types
  (frontend useMovementTypes). Jenis baru WAJIB didaftarkan di katalog (uji test_ADP0_katalog_mutasi).
  ADAPTASI: manual_receipt (+) · manual_issue (−) · roll_correction (±/0); pindah rak = putaway.
Key Fields (penulis baku services/movement_service.record_movement, ADAPTASI P0):
  id, movement_type, quantity (bertanda, satuan dasar), unit, product_id, warehouse_id, owner_entity_id,
  roll_id, qty_rolls, lot, lot_id, batch, source_document (nomor manusia), source_doc_type, source_doc_id,
  actor_id, actor_name, from_/to_warehouse_id, from_/to_bin_id, from_/to_bin_code, from_/to_lot,
  reason, adaptasi, timestamp, book_date (tanggal buku WIB, PK-37)
  Penulis lama: field lama tetap (by/created_by/notes/direction/ref_type/ref_id; ownership_transfer:
  from_owner_entity_id & to_owner_entity_id) — laporan menormalkan saat dibaca.
  Pembaca saldo: services/movement_report_service.py — tanda dari ARAH katalog (qty keluar lama tanpa minus),
  saldo = stok fisik (B-6), pemeriksaan diri selisih_buku vs roll berstatus fisik. JANGAN menjumlah `quantity` mentah.
  KODE Task 7 (P-12) — jenis `ganti_varian_grade` "Ganti Varian Grade" (katalog arah None = ±, bertanda): SEPASANG baris
  per roll pindah varian grade — `mov_<op>_keluar` (−qty, `qty_rolls` −1, produk lama) + `mov_<op>_masuk` (+qty, +1, produk
  baru), `source_doc_type=ganti_varian_grade`, `source_doc_id=gvg_…`, extra `from_product_id, to_product_id, from_sku,
  to_sku, grade_before, grade_after`. Laporan Mutasi & Kartu Stok TIDAK menghitungnya masuk/keluar gudang: kolom sendiri
  `ganti_varian` (Σ satu gudang = 0), `saldo_akhir = awal + masuk − keluar + ganti_varian`; rincian bertanda
  `ganti_varian: true` (asal → tujuan = kode lama → kode baru); Excel kolom "Ganti varian grade (stok gudang tetap)"
  (paling akhir); Pusat Export `FIELD_EKSPOR` + `from_sku`, `to_sku`. Saringan arah masuk/keluar tidak memuatnya.

⚠️ APPEND-ONLY — tidak pernah update/delete movement yang sudah ada
⚠️ JANGAN BUAT: stock_history, gerakan_stok, stock_log
```

### manual_receipts  [ADAPTASI P1a — Barang Masuk Manual (`BMM-`), mode adaptasi inventory]
```
Collection:  manual_receipts      Prefix: bmm_   Nomor: BMM-YYMM-#### (jenis `bmm`, deret bersama, sisipan = bulan
             tanggal dokumen, ulang bulanan — Penomoran Dokumen)
Router:      routers/manual_receipt.py — /api/inventory/manual-receipts (POST buat draf, GET daftar, GET /{id}, PUT /{id},
             POST /{id}/post, POST /{id}/cancel)
Service:     services/manual_receipt_service.py (periksa, posting CAS draft → posting → posted, kompensasi)
Fields:      id · number · entity_id (PT pemilik roll) · warehouse_id · date (tanggal barang datang, ≤ hari ini) ·
             supplier_name (teks bebas) · supplier_id (pemasok master, opsional) · supplier_dn_number · note ·
             status draft | posting | posted | cancelled · lines[{line_id, product_id, lot (teks persis kain/Excel → dye_lot
             + kode lot ERP, B-2), grade, unit (satuan input), base_unit, unit_cost (HPP per satuan baris | null, B-5),
             bin_id | null, bin_code, lengths [panjang per roll, satuan baris], qty_base [satuan dasar, 4 desimal],
             total_rolls, total_qty}] · line_count · roll_ids (urutan roll = urutan cetak) · total_rolls · total_qty
             (satuan dasar) · total_unit · created_by{id,name} · posted_by{id,name} · posted_at · adaptasi: true ·
             error (pesan posting gagal terakhir | null) · cancelled_by/at · cancel_reason ·
             selama `posting`: posting_token · posting_started_at · posting_beat_at (detak per roll) · posting_by ·
             posting_failed (kompensasi tertahan roll terpakai) · rolls_tertahan · posting_reclaimed {at, by, from_*}
Roll:        create_inbound_roll(acquired_via="manual_receipt", ref_id=<id>, dye_lot=lot, qty_places=4) → acquired.via
             manual_receipt, acquired.ref_id, manual_receipt{id, number, line_id, date, supplier_*}, cost_missing,
             bin_code. Id roll turunan (dokumen, baris, urutan).
Mutasi:      manual_receipt (+) lewat record_movement: source_document = nomor, source_doc_type manual_receipt,
             source_doc_id, actor, adaptasi true, book_date = tanggal dokumen, to_warehouse_id/to_bin_id/to_bin_code.
             Posting gagal sebelum `posted` (juga CancelledError) → roll dokumen itu yang BELUM TERSENTUH dihapus beserta
             mutasinya (kompensasi, pola initial-stock); roll terpakai dibiarkan → `posting_failed`, posting ulang
             menyelesaikan. `posting` tanpa detak > KLAIM_BASI_MENIT (10) → post/cancel berikutnya mengambil alih
             (roll yang sudah lahir dipakai lagi, mutasi `mov_<roll>` yang hilang ditulis).
Index:       ix_adp_bmm_status (entity_id, status, date) · ix_adp_bmm_number UNIK (number)
Izin:        tulis = inventory.manual_in (hanya saat inventory.mode_adaptasi PT menyala, 403 MODE_ADAPTASI_MATI) ·
             baca = inventory.view
Cetak:       sumber label RFID `manual_receipt:<id>` (rfid_print_plan; urutan roll_ids; source_label = nomor)
⚠️ Tanpa jurnal (A-1): tidak memanggil gl_service. HPP kosong dilengkapi Keuangan lewat `pengisian_harga_pokok`.
⚠️ Hanya barang BARU DATANG (B-1) — stok yang sudah di rak lewat Pendaftaran awal.
```

### bmm_import_tokens  [BMM-IMPOR — token pratinjau impor Excel Barang Masuk Manual (pemilik 23 Des 2026)]
```
Collection:  bmm_import_tokens    _id = id = imp_<hex32>   (BUKAN dokumen bisnis — tanpa entity_id, tidak tampil di layar)
Router:      routers/manual_receipt_import.py — /api/inventory/manual-receipts/import/{template, preview, confirm}
Service:     services/bmm_import_service.py (baca berkas opname → rencana → konfirmasi lewat lapisan layanan bersama)
Fields:      user_id (pengguna pratinjau; konfirmasi hanya oleh pengguna ini) · sha256 (berkas) · warehouse_id · nama_berkas ·
             lembar[] · baris_mentah[] (baris berisi barang hasil baca berkas) · sidik (sha256 rencana: status/id master/isi
             baris & dokumen — beda saat konfirmasi = 409 DATA_BERUBAH) · status pratinjau | memproses | selesai ·
             error · hasil (jawaban konfirmasi — konfirmasi ulang = jawaban sama) · created_at · kedaluwarsa (+30 menit) ·
             simpan_sampai (+24 jam; dihapus pratinjau berikutnya) · mulai / selesai_at / gagal_at
Tulisan:     pratinjau = sisip token saja; konfirmasi = CAS pratinjau → memproses → selesai (gagal → kembali pratinjau +
             error). Pemasok/induk/varian/BMM dibuat lewat jalur router yang sama (klaim kode singkat atomik, nomor SUP-,
             kode artikel, generate varian, DRAF BMM — tidak diposting).
```

### manual_issues  [ADAPTASI P1b — Barang Keluar Manual (`BKL-`), mode adaptasi inventory]
```
Collection:  manual_issues        Prefix: bkl_   Nomor: BKL-YYMM-#### (jenis `bkl`, deret bersama, sisipan = bulan
             tanggal dokumen, ulang bulanan — `BKM-` sudah dipakai Bukti Kas Masuk)
Router:      routers/manual_issue.py — /api/inventory/manual-issues (POST buat draf, GET daftar, GET /roll-lookup?code=,
             GET /{id}, PUT /{id}, POST /{id}/post, POST /{id}/cancel); surat jalan GET /api/pdf/render/manual_issue/{id}
             (hanya `posted` — `printable` + `printable_query`, juga Pusat Dokumen & permintaan e-sign; templat Surat Jalan
             `shipment` — DOC_REGISTRY `template_of`, bukan templat sendiri; token SJ `no_pesanan` = nomor BKL,
             `pengiriman_ke` = penerima)
Service:     services/manual_issue_service.py (periksa, kerja keluar, kompensasi) + mesin posting bersama
             services/doc_posting_claim.py (klaim CAS + token, detak, ambil alih, kompensasi terlindung — juga dipakai BMM)
Fields:      id · number · entity_id · warehouse_id · date (≤ hari ini) · tujuan (kode `inventory.tujuan_keluar_manual`) ·
             tujuan_label · status_akhir delivered | consumed · recipient_name · customer_id · vehicle · driver · note
             (wajib bila tujuan menuntut) · status draft | posting | posted | cancelled · lines[{line_id, roll_id, qty | null
             (kosong / ≥ panjang = utuh)}] · line_count · issued[{roll_id, roll_no, qty, unit, status_akhir, child_of | null}]
             · parents_needing_label [roll induk yang dipotong — label perlu cetak ulang] · total_rolls · total_qty ·
             created_by · updated_by · posted_by · posted_at · adaptasi: true · error · cancelled_* · selama `posting`:
             posting_token · posting_started_at · posting_beat_at · posting_by · posting_failed · rolls_tertahan ·
             posting_reclaimed · posting_blocked {code: BARIS_TIDAK_DIPEGANG, rolls} (posting ulang tidak menyelesaikan)
Roll:        SATU reserve_specific_rolls(semua baris, ref {type manual_issue, id, number}, qty_places=4, rollback=False;
             potong = anak keluar, induk tetap) → SATU roll_state.transition reserved → delivered | consumed (B-4; extra
             manual_issue{…}, delivered_at / consumed_at, consumed_ref). Tag RFID: delivered tidak diubah (sama dengan kirim
             SO); consumed dicabut (retire_tags_of_roll, pola opname). Kompensasi potongan (kebalikan tanpa mutasi dari potong
             tanpa mutasi): anak dipegang dulu (`merge_into` = id induk), panjang + berat anak kembali ke induk
             (`merged_children` di induk, idempoten), lalu anak dihapus. Lanjutan posting yang sudah mengeluarkan roll:
             status akhir = status roll yang sudah keluar; baris tanpa roll dipegang → klien menerima 409
             `POSTING_TERHENTI` (sebab `BARIS_TIDAK_DIPEGANG` di pesan; dokumen `posting_blocked {code, rolls}`, petunjuk
             "hubungi admin" — runbook docs/operasional/MODE_ADAPTASI.md › BKL macet).
Mutasi:      manual_issue (−qty) per roll yang keluar lewat record_movement, id tetap per (dokumen, roll); adaptasi true,
             from_warehouse_id/from_bin_id/from_bin_code, reason = tujuan · keterangan, extra tujuan/recipient_name. Induk
             yang dipotong tanpa mutasi (Σ mutasi = Σ roll fisik).
Index:       ix_adp_bkl_status (entity_id, status, date) · ix_adp_bkl_number UNIK (number) · id unik
Izin:        tulis = inventory.manual_out (hanya saat inventory.mode_adaptasi PT menyala) · baca = inventory.view ·
             kontrol dua orang `kontrol.barang_keluar_manual.min_orang` ("2" → pembuat/pengubah draf ≠ pemosting)
⚠️ Tanpa jurnal (A-1). Roll yang dicadangkan dokumen lain ditolak dengan nama dokumennya. Gerbang U300 tidak diubah:
   roll `delivered`/`consumed` yang melintas gerbang keluar dinilai "sudah keluar" (keputusan gerbang = spec §9).
```

### system_settings  [Fase 1A IMPLEMENTED — Configuration Foundation]
```
Collection:  system_settings          Prefix: set_
Router:      routers/settings.py       Service: services/config_service.py
Component:   SettingsPanel.jsx (Admin → Pengaturan)
Key Fields:
  id, scope ("global" | entity_id),
  tax       {ppn_rate, ppn_mode(excluded|included), efaktur_enabled, is_pkp(derived)}
  finance   {base_currency, fiscal_year_end_month, default_payment_term_code}
  sales     {quotation_enabled, allow_partial_shipment, allow_order_discount, allow_item_discount}
  inventory {default_uom, min_cut_qty, intercompany_transfer_required}
  created_at, updated_at

⚠️ Effective settings = global di-override per-entitas (config_service.get_effective_settings).
⚠️ SEMUA configurable — JANGAN hardcode PPN/term/currency di kode.
⚠️ JANGAN BUAT: settings, config, configuration (lepas) — gunakan system_settings.
```

### config_values — sifat `bertanggal` pada pengaturan  [PK-46]
```
Collection:  config_values            Prefix: cfgv_   (append-only; FASE G-0)
Service:     services/config_resolver.py (set_value · resolve(key, ctx, at=…) · apply_due_values)
Registry:    config_registry.E(..., bertanggal=True, value_format="tarif_berjenjang")
Key Fields:  key, scope_type, scope_id, value, prev_value, effective_from, reason, changed_by, applied_at, cleared

⚠️ Kunci `bertanggal` (PK-46): nilai HANYA dari bawaan registry + baris config_values menurut effective_from;
   TIDAK diproyeksikan ke system_settings dan resolver TIDAK membaca lapisan lama (legacy_global/legacy_entity).
   Pembaca wajib memberi tanggal: resolve(key, ctx, at=<akhir hari tanggal dokumen, WIB>). value_of() = hari ini (layar).
⚠️ Enam kunci PPh 21 bertanggal (grup sdm, lapisan grup saja, izin hr.manage_payroll, alasan wajib):
   hr.pph21.ter_table · hr.pph21.ptkp_to_ter · hr.ptkp_table (kini aktif) · hr.pph21.pasal17_table ·
   hr.pph21.biaya_jabatan_pct · hr.pph21.biaya_jabatan_maks_bulanan
   Pembaca: services/hr_payroll_service.py:aturan_pph21(tanggal akhir periode gaji).
Berkas data pajak:
   backend/data/pph21_bawaan.py — bawaan registry = konstanta kode lama dipindah apa adanya (BELUM diverifikasi, PY-03)
   docs/blueprint/data/pph21_terverifikasi.json — berkas PEMILIK (K-42); BELUM ADA (titik henti H4).
     Dimuat dengan scripts/muat_pph21_terverifikasi.py --dry-run | --apply (--apply di data nyata = H3)
   backend/tests_mem/data/pph21_sintetis.json — tabel uji sintetis, BUKAN tarif nyata
   backend/tests_mem/data/pph21_snapshot_kode_lama.json — perilaku kode lama (dibuat buat_snapshot_pph21.py)
```

### config_values — pembaca umum bertanggal + lapisan lokasi  [G3-B, 4d–4e]
```
Collection:  config_values            Prefix: cfgv_   (append-only; FASE G-0) — tanpa migrasi
Service:     services/config_resolver.py — saat_tanggal · nilai_pada · nilai_pada_banyak · timpa_bertanggal ·
             lokasi_scope_id · urai_lokasi · titik_ubah_lapisan · pratinjau_tulisan · rentang_tulisan
Field baru (tinjauan akhir G3, B-I1; hanya baris kunci bertanggal yang ditulis sesudahnya — isian TAMPILAN):
  nilai_pada_tanggal  any   nilai tersimpan yang berlaku PADA effective_from baris ini sebelum ditulis ("dari" di
                            riwayat). `prev_value` tetap = nilai tersimpan sekarang saat menulis (dipakai _nilai_awal).
⚠️ Baris bertanggal berlaku sejak effective_from SAMPAI titik ubah berikutnya di lapisan yang sama. Tulisan mundur ke X
   sebelum baris T yang sudah ada hanya mengisi X … sebelum T: `GET /api/config/explain?at=&scope_type=&scope_id=` →
   `pratinjau_tulisan`; `PUT /api/config/values` → `berlaku_sampai` + `tertutup_sesudah` per baris; riwayat →
   `berlaku_sampai`, `tertimpa`.
Registry:    config_registry.E(..., bertanggal=True, awal_dari_lama=True) · SCOPE_LEVELS memuat "location"

⚠️ SATU pembaca kunci bertanggal: nilai_pada(_banyak)(keys, ctx, tanggal_dokumen) — TTTT-BB-HH = akhir hari WIB,
   TTTT-BB = akhir bulan WIB. Kunci TIDAK bertanggal dalam panggilan yang sama dibaca SEKARANG.
⚠️ awal_dari_lama (kunci lama yang dijadikan bertanggal: tax.ppn_rate/dpp_nilai_lain/ppn_mode/faktor DPP, hr.bpjs.*,
   hr.jkk_classes, hr.overtime.* kecuali hitung_absensi, ar.denda_rate_pct_per_month, ar.grace_days,
   payment.penalty_mode/_base/_cap_pct/_min_amount): nilai system_settings dibaca sebagai BARIS AWAL lapisan grup/PT
   (bila lapisan sudah punya baris: prev_value baris pertama). Tidak diproyeksikan; "Ikuti nilai grup" tidak menghapus
   nilai lama. get_effective_settings / get_hr_settings(at=) menimpa jalurnya dengan nilai resolver.
⚠️ scope_type "location": scope_id = "<entity_id>|<warehouse_sites.id>" (nilai lokasi milik PT itu; lokasi bisa
   dipakai beberapa PT). Konteks baca {entity_id, location_id}; tanpa PT lapisan lokasi tidak dibaca. Kunci berlapis
   lokasi wajib berlapis PT. Pertama: kas.opname_kasir_hari, kas.opname_kas_kecil_hari (bank_service.hari_opname).
```

### config_values — pembatalan jadwal  [KF-T3]
```
Collection:  config_values            Prefix: cfgv_   (append-only; FASE G-0)
Service:     services/config_resolver.py (cancel_scheduled · ensure_due_applied · apply_due_values · history)
Router:      POST /api/config/values/cancel-scheduled  {id, reason} — izin pengubah kunci itu + lapisan barisnya
Field baru (PENANDA, bukan field nilai — hanya pada baris berjadwal yang dibatalkan sebelum berlaku):
  cancelled_at      teks ISO   saat jadwal dibatalkan; ada = baris diabaikan resolver & apply_due_values
  cancelled_by      teks       nama pembatal
  cancelled_by_id   teks       id pembatal
  cancel_reason     teks       alasan (wajib untuk kunci berisiko tinggi)

⚠️ INV-CFG-03 diperluas: penanda yang boleh diisi SEKALI = applied_at, cancelled_at. Field nilai tetap tidak diubah.
⚠️ Riwayat (`GET /api/config/history`) tetap memuat baris yang dibatalkan dengan `cancelled: true`.
⚠️ Tanpa migrasi. Penimpaan terdaftar (PT bukan PKP, wajib transfer antar-PT, Master Grade) = services/config_overrides.py
   — tidak menyimpan apa pun; resolver menambah `stored_value` + `overridden_by` pada jawabannya.
```

### payment_methods  [PM-T1 — daftar induk cara bayar, master berlapis global → PT]
```
Collection:  payment_methods           Prefix: pmeth_
Router:      routers/payment_methods.py (GET /api/payment-methods?direction=&entity_id= — login, data rujukan)
             routers/entity_masters.py  (kind `payment-methods`, tulis = `cash.configure`)
Service:     services/payment_method_service.py (normalize · get · active_for · is_cash · ensure_seed)
Component:   config/paymentMethods.js (usePaymentMethods) · Pengaturan › Keuangan & Pajak › Master per Badan Usaha
Key Fields:
  id, entity_id ("all" = global), code (kanonik huruf kecil, unik per lapisan), name,
  needs_account (bank|kas|tidak), needs_reference, needs_due_date, is_new_money,
  directions [masuk, keluar], aliases [kata lama], sort, active, notes
Benih global: transfer · cash (tunai, kontan) · giro (cek) · qris · va (nonaktif) · edc (nonaktif, kartu) ·
  deposit (titipan; is_new_money false). Baris khusus PT MENANG walau nonaktif (mematikan untuk satu PT).
⚠️ BUKAN termin: `payment_terms` (tunai/kredit/DP/bertahap) dan profil bayar pelanggan tetap kosakata termin.
```

### payment_codes  [PM-T2 — kode bayar per pesanan / baris tagihan (berita transfer pelanggan)]
```
Collection:  payment_codes             Prefix: pyc_
Service:     services/payment_code_service.py (ensure_for_order, ensure_for_line, find_in_text, instruction,
             keadaan_kode + segarkan — G2-A pembetul tunggal nominal/status)
Router:      routers/payment_methods.py (GET /api/sales-orders/{id}/payment-instruction — `order.view` + PT + pemilik)
Index:       uq_id · (entity_id, status, created_at) · WAJIB uq_pay_code (code, unik LINTAS PT) ·
             WAJIB uq_pay_code_line (order_id, line_id)
**SCOPED** (`entity_id` = PT pesanan).

  id · code "{awalan}-{5 karakter}" (karakter 23456789ABCDEFGHJKLMNPQRSTUVWXYZ — tanpa 0, 1, I, O; awalan
       `payment.kode_bayar_awalan`, bawaan "KN"; dibuat `secrets`, tabrakan → ulang ≤ 5 kali)
  entity_id · order_id · order_number · customer_id
  plan_id · line_id   baris tagihan `payment_plans.lines[].line_id`; "" = kode tingkat pesanan
  order_level bool    kode tingkat pesanan (baris `dp` jadwal tagihan memakai ulang kode ini: plan_id/line_id diisi)
  percent             persen wajib bayar-dulu saat kode lahir (tunai 100, DP50 50; 0 untuk kode baris)
  amount · due_date   jumlah tagihan kode & jatuh tempo saat kode lahir ("" = sebelum barang dikirim). G2-A (10-CC-02):
                      `amount` dibetulkan `payment_code_service.segarkan` (nilai pesanan × persen, atau nilai baris jadwal)
  status              aktif | lunas | batal — G2-A: ditulis `segarkan` dari `keadaan_kode` (pesanan ditutup → aktif
                      jadi batal; baris jadwal void/0 → batal; sisa ≤ Rp 1 → lunas; terbayar turun → aktif lagi)
  riwayat[]           G2-A — {at, oleh, status_dari, status_ke, dari, ke, alasan} satu butir per perubahan pembetul
  created_at · updated_at
Lahir: pesanan bayar-dulu (termin `type: cash` atau `dp_percent > 0`) dikonfirmasi → satu kode (nilai × persen);
  pesanan tempo → belum ada kode sampai jadwal tagihan CR-T2 memanggil `ensure_for_line`.
Instruksi bayar dicetak hanya bila cara bayar ber-rekening bank DAN rekening tujuan `show_on_documents: true`.
```

### bank_account_changes  [PM-T1 — perubahan rekening kas/bank, menunggu orang kedua / riwayat]
```
Collection:  bank_account_changes      Prefix: bac_
Router:      routers/bank.py (GET /api/bank-account-changes?status=&page=, POST /{id}/decision — `cash.approve`)
Service:     services/bank_account_change_service.py (buat, ubah, putuskan, daftar, daftar_penerima)
Index:       uq_id (unik) · (entity_id, status, created_at)
**SCOPED** (`entity_id` = PT rekening).

  id · entity_id · entity_name · account_id ("" untuk rekening baru) · account_name
  action            buat | ubah
  changes[]         {field, from, to}   (nilai lama yang BERLAKU, termasuk nilai awal rekening lama)
  payload · reason
  status            menunggu | diterapkan | ditolak
  requested_by(_id) · decided_by(_id) · decision_note · created_at · decided_at
Setujui: pengaju ≠ pemutus bila `kontrol.ubah_rekening.min_orang` = 2; diterapkan hanya bila nilai `from` masih
sama (beda → 409 "…sudah diputus atau datanya sudah berubah. Ajukan ulang.").
```

### cash_account_cutovers  [Kas & Bank 1, Tugas 3 — pindah saldo kas lama ke akun buku besar per rekening, per PT]
```
Collection:  cash_account_cutovers     Prefix: psk_ (psk_{id PT}_{urut 3 digit} — dua siapkan bersamaan = satu usulan)
Router:      routers/cash_account_cutover.py (semua `accounting.manage`)
Service:     services/cash_account_cutover_service.py (pratinjau, siapkan, setujui, lanjutkan, tolak, posting_tertunda)
Index:       uq_id (unik) · (entity_id, status, created_at)
**SCOPED** (`entity_id` = PT yang dipindah).

  id · entity_id · label · pilihan_akun {id rekening: kode akun}
  status            menunggu | memproses (klaim persetujuan, `lease_until`) | disetujui | ditolak
  hitungan_disiapkan · sidik_disiapkan · total_dipindah
  disiapkan_oleh(_id) · disiapkan_pada · disetujui_oleh(_id) · disetujui_pada · tanggal_jurnal (hari persetujuan WIB)
  sidik_disetujui (dilihat penyetuju) · sidik_diposting (hitung ulang sesudah `nyalakan`) · hitungan_diposting
  selisih_diperiksa · selisih_disetujui[{rekening_id, nama, selisih}] (R10: wajib dicentang bila ada selisih)
  rencana {aktif_sejak, baris_jurnal, tunggal[{rekening_id, kas_ids}]} (niat; tidak dikirim API) · aktif_sejak
  gl_status · gl_error · gl_failed_at · journal_entry_id · journal_number (jurnal `pindah_saldo_kas`, Posting Gagal
  jenis `pindah_saldo_kas`) · kas_ditautkan · selesai_pada
  ditolak_oleh(_id) · ditolak_pada · alasan_tolak · jejak[{aksi, oleh, oleh_id, pada, catatan}]
  akun_pilihan_sebelum[{rekening_id, kode, akun_id, sebelum{is_cash, bank_account_id, is_cash_dari_rekening}}] (potret
  akun bagan PT pilihan Finance sebelum ditandai; tidak dikirim API) · akun_pilihan_dilepas[kode] (saat ditolak)
  created_at · updated_at
Tolak: sub-akun buatan sistem tetap (kosong); akun pilihan Finance dipulihkan persis dari potret, rekening kembali tanpa
akun (tinjauan akhir I2). Pratinjau PT aktif = keadaan sesudah pindah (saldo akun rekening vs buku kas, angka
`hitungan_diposting`; tinjauan akhir I1).
Setujui: penyiap ≠ penyetuju (`kontrol.pindah_saldo_kas.min_orang`, bawaan 2); sidik beda → 409 "Angka berubah, muat
ulang."; jurnal Dr akun rekening / Cr akun asal per rekening per akun asal; `cash_account_mode.nyalakan`; kas lama tanpa
rekening yang ikut rekening tunggal mendapat `account_id` + `account_id_dari_pindah_saldo`.
```

### fund_transfers  [Kas & Bank 1, Tugas 4 — Pindah Dana antar dua rekening satu PT]
```
Collection:  fund_transfers     Prefix: pdn_ (acak)   Nomor: {KODE PT}/PDN-NNNNN (deret per PT, `doc_number_kinds` `pdn`)
Router:      routers/fund_transfers.py (lihat `cash.view`, buat/terima `cash.create`, setujui `cash.approve`, batal
             `cash.delete`)
Service:     services/fund_transfer_service.py
Index:       uq_id (unik) · uq_number (unik) · (entity_id, status, tanggal_kirim) · (entity_id, dua_tahap, tanggal_kirim)
**SCOPED** (`entity_id` = PT kedua rekening).

  id · number · entity_id
  status            menunggu_persetujuan (kas belum terbit) | dalam_perjalanan (kas kirim terbit, belum diterima) |
                    selesai | batal
  rekening_asal_id · rekening_asal_nama · rekening_tujuan_id · rekening_tujuan_nama (nama = potret saat dibuat)
  nominal · biaya (biaya transfer, dibebankan ke rekening asal) · catatan
  tanggal_kirim · tanggal_terima (rencana; = tanggal kirim bila sekali jalan) · tanggal_diterima (nyata) · dua_tahap
  butuh_persetujuan (kontrol.pindah_dana saat dibuat) · disetujui_oleh(_id) · disetujui_pada
  kas_ids {kirim, biaya, terima} (juga kas yang sudah terbit bila terbit terhenti) · akun_transit · akun_beban_bank (akun lawan saat kas terbit) · terbit_pada · terbit_error
  gl_status · gl_error (ringkasan jurnal kasnya; ulang dari Posting Gagal › Transaksi Kas menyegarkan)
  diterima_oleh(_id) · diterima_pada
  alasan_batal · dibatalkan_oleh(_id) · dibatalkan_pada · status_sebelum_batal · batal_gl_status (pending | posted |
  failed — Posting Gagal jenis `fund_transfer_cancel`) · batal_gl_error · batal_gl_failed_at · batal_selesai_pada ·
  void_journal_entry_ids · jejak[{aksi, oleh, oleh_id, pada, catatan}] · saga_lock (selama aksi berjalan)
  created_by(_id) · created_at · updated_at
Kas: `create_cash(ref_type="fund_transfer", ref_id=id, seq=kirim|biaya|terima)` dengan `contra_account_code` = akun
transit (`kas_bank.kas_transit`) atau beban bank (`kas_bank.beban_bank`); akun kas dipilih pintu kas (`akun_kas`).
Batal: semua kas tidak-batal dibalik (`post_cash_void`), ditolak bila ada kas ber-`reconciled_amount` > 0.
```

### cash_out_requests  [Kas & Bank 2, C6 — kas keluar manual di atas batas menunggu orang kedua]
```
Collection:  cash_out_requests  Prefix: pkk_ (turunan PT + Idempotency-Key; tanpa kunci: acak)
             Nomor: {KODE PT}/PKK-NNNNN (deret per PT, `doc_number_kinds` `pkk`)
Router:      routers/cash.py (`POST /cash-transactions` → 202 `{request}`), routers/cash_out_requests.py (lihat
             `cash.view`, setujui/tolak `cash.approve`, batal pengaju `cash.create` atau `cash.delete`)
Service:     services/cash_out_request_service.py
Index:       uq_id (unik) · uq_number (unik) · uq_cor_idem_key (entity_id, idempotency_key | kunci tidak kosong) UNIK,
             WAJIB-ADA · (entity_id, status, created_at)
**SCOPED** (`entity_id` = PT rekening kas). BUKAN dokumen kas: tidak terhitung di saldo kas, daftar/ringkasan Transaksi
Kas, maupun buku kas rekening sampai disetujui.

  id · number · entity_id
  status            menunggu_persetujuan | disetujui (kas terbit) | ditolak | dibatalkan
  cash_type · direction ("out") · amount · category · description · account_id · account_name (rekening hasil
  pemeriksaan saat diajukan) · txn_date (tanggal yang diajukan = tanggal kas saat disetujui)
  idempotency_key (kunci kiriman; unik per PT) · sidik (sidik isi kiriman, tidak dikirim API)
  pengaju {id, name} · created_by(_id) (= pengaju) · ai_card_id (bila dari kartu Asisten)
  budget_check (pemeriksaan anggaran saat diajukan) · budget_check_setuju (saat disetujui — yang menentukan)
  cash_id · cash_number (kas yang terbit) · terbit_error (kas ditolak di tengah terbit; bisa disetujui lagi)
  disetujui_oleh(_id) · disetujui_pada · alasan_tolak · ditolak_oleh(_id) · ditolak_pada
  alasan_batal · dibatalkan_oleh(_id) · dibatalkan_pada
  jejak[{aksi (ajukan | setujui | tolak | batal), oleh, oleh_id, pada, catatan}] · saga_lock (selama aksi berjalan)
  kontrol_potret {aksi, dua_orang, min_orang, batas_nominal, nominal, sebab (jumlah_orang | batas_nominal |
  batas_harian), dinilai_pada} — G2-D (4c): potret keputusan "butuh orang kedua" saat diajukan
  (`dual_control.potret_keputusan`; dokumen lama tanpa bidang ini)
  created_at · updated_at
Kontrol: `kontrol.kas_keluar_manual.{min_orang,batas_nominal}` per PT (bawaan "1" + Rp 1.000.000, "di atas" = lebih
dari); dinilai saat diajukan dan TIDAK dinilai ulang saat disetujui. Pengaju ≠ penyetuju (`tolak_bila_pelaku_sama`;
Admin pun — bawaan `kontrol.admin_tetap_dua_orang`).
Kas: `create_cash(ref_type="manual", ref_id=id, txn_date=txn_date)`; pembuat kas = pengaju, `extra` = `disetujui_oleh(_id)`,
`disetujui_pada`, `cash_out_request_number`, `budget_check`. Kas yang terbit = kas manual biasa (batal lewat Transaksi Kas).
Antrean (Tugas 4): `approval_backlog_service.QUEUES` "Kas keluar manual menunggu" (status `menunggu_persetujuan`, umur
tunggu dari `created_at`, layar `cash-management` + preset) · jenis Aturan Persetujuan `cash_out_request` (satu jenjang;
`guard_door` di Setujui & Tolak) · Jejak Dokumen `doc_refs_service.DOC_TYPES["cash_out_request"]` (kas yang terbit =
turunan) · notifikasi `kas_keluar_diajukan|diputus` membawa `doc` · dataset Pusat Export `cash_out_requests`.
```

### cash_counts  [Kas & Bank 3, C3 — opname kas: hitung fisik rekening tunai, selisih diputus orang kedua]
```
Collection:  cash_counts        Prefix: opk_ (acak)   Nomor: {KODE PT}/OPK-NNNNN (deret per PT, `doc_number_kinds` `opk`)
Router:      routers/cash_counts.py (lihat `cash.view`, hitung `cash.create`, setujui/tolak/batal `cash.approve` +
             Aturan Persetujuan `cash_count` — `guard_door`)
Service:     services/cash_count_service.py
Index:       uq_id (unik) · uq_number (unik) · (entity_id, status, dihitung_pada) · (account_id, status, dihitung_pada)
**SCOPED** (`entity_id` = PT rekening). Hanya rekening `account_type="cash"` (kas kasir, kas kecil, kas besar tunai).

  id · number · entity_id · account_id · account_name · cash_type
  status            selesai (selisih 0, tanpa kas) | menunggu_persetujuan | disetujui (kas terbit) | ditolak | batal
  tanggal (tanggal buku saat dihitung = tanggal kas penyesuaian) · dihitung_pada · potret_pada (G2-fix: waktu saldo buku
  dipotret, sebelum dibaca) · urutan_potret (G2-fix putaran 4: urutan keputusan rekening `cash_count_urutan` yang dibaca
  SEBELUM saldo; ≠ urutan sekarang → potret basi) · urutan_putus (G2-fix putaran 5: urutan rekening yang sama dengan
  uang fisik opname ini sesudah diputus — selesai = urutan_potret, disetujui = urutan sesudah kasnya tersimpan; urutan
  sekarang lebih besar → rekening langsung jatuh tempo hitung ulang)
  saldo_buku (DIPOTRET saat dihitung) · jumlah_fisik · pecahan[] (opsional) · selisih (= fisik − buku) ·
  selisih_nominal (|selisih|, `amount_field` Aturan Persetujuan) · arah_selisih (lebih | kurang | "") · catatan
  penghitung {id, name} · created_by(_id) (= penghitung)
  perlakuan (selisih_kas | piutang_karyawan — piutang hanya untuk kurang) · karyawan_id · karyawan_nama · karyawan_kode
  (karyawan HR PT yang sama) · cash_id · cash_number · terbit_error
  disetujui_oleh(_id) · disetujui_pada · alasan_tolak · ditolak_oleh(_id) · ditolak_pada
  alasan_batal · dibatalkan_oleh(_id) · dibatalkan_pada · batal_gl_status (pending | posted | failed — Posting Gagal
  jenis `cash_count_cancel`) · batal_gl_error · batal_gl_failed_at · batal_selesai_pada
  dibukukan_sendiri · toleransi_sendiri (G2-fix M7 c: selisih dalam toleransi PT dibukukan penghitung saat disimpan)
  alasan_menunggu (G2-fix putaran 3: mengapa tidak dibukukan sendiri — aturan, rekening sibuk, potret basi; BUKAN
  kegagalan seperti `terbit_error`); jawaban API menambah potret_basi (kalimat bila opname lain diputus/dibatalkan/kasnya
  terbit sesudah potret — Setujui ditolak 409, tolak lalu hitung ulang)
  jejak[{aksi (hitung | setujui | bukukan_sendiri | tolak | batal), oleh, oleh_id, pada, catatan}] · saga_lock (selama
  aksi berjalan; G2-fix putaran 5: klaim Setujui/Batal yang masih terpasang menahan keputusan opname lain di rekening itu)
  created_at · updated_at
  (jawaban API menambah status_label, perlakuan_label, boleh_piutang, batal_tertunda — layar: "Teruskan pembatalan" —,
  kontrol penghitung ≠ penyetuju; jawaban Batal menambah hitung_ulang)
Kontrol: `kontrol.selisih_kas.min_orang` (bawaan "2"; masuk bawaan `kontrol.admin_tetap_dua_orang`) di Setujui, Tolak,
Batal — penghitung (Admin juga) tidak memutus hitungannya sendiri. Satu opname menunggu per rekening; opname yang sudah
digantikan opname lebih baru tidak bisa disetujui.
Kas: `create_cash(ref_type="cash_count", ref_id=id, txn_date=tanggal)` berlawan eksplisit — selisih kas `6-9200`
(lebih: kas masuk; kurang: kas keluar) / piutang karyawan `1-1290` (kas keluar); pemetaan `kas_bank.selisih_kas`,
`kas_bank.piutang_kurang_kas`. Batal → `post_cash_void` di pintu tahan-gagal, kas `void`. Kas ini tidak bisa dibatalkan
dari Transaksi Kas (FN-07) — jalan baliknya Batal opname.
Pengingat: antrean Meja Keuangan `opname_kas_jatuh_tempo` (`kas.opname_kasir_hari` 1, `kas.opname_kas_kecil_hari` 7,
`kas.opname_kas_besar_hari` 7; dihitung sejak penanda sekali tulis `system_settings.__migrations__`
`kb3_opname_kas_aktif_sejak`, hanya rekening yang punya kas sesudahnya). Antrean persetujuan `approval_backlog_service.QUEUES`
`cash_count` (layar `cash-counts` + preset) · Jejak Dokumen & pemberitahuan `opname_kas_menunggu|diputus` · dataset
Pusat Export · `saga_locks.LOCKED_COLLECTIONS`.
```

### petty_expenses  [G5-C KK-1 — pengeluaran kas kecil berkategori, langsung terjurnal]
```
Collection:  petty_expenses  Prefix: exp_ (turunan PT + Idempotency-Key; tanpa kunci: acak)
             Nomor: {KODE PT}/EXP-NNNNN (deret per PT, `doc_number_kinds` `exp`)
Router:      routers/petty_expenses.py (`/api/kas-kecil/pengeluaran`; lihat `petty_expense.view`, draf/bukti/catat
             `petty_expense.create`, batal draf orang lain & anulir `petty_expense.void`)
Service:     services/petty_expense_service.py
Component:   features/pettycash/PengeluaranKasKecilView.jsx (Kas & Bank › Kas Kecil, chip Pengeluaran)
Index:       uq_id (unik) · uq_number (unik) · (entity_id, status, tanggal)
**SCOPED** (`entity_id` = PT aktif saat dibuat = PT rekening kas kecil).

  id · number · entity_id · status  draf | menunggu_persetujuan | dicatat | ditolak | dibatalkan | dianulir
  tanggal (tanggal buku WIB pengeluaran = tanggal kas) · uraian · pihak (opsional) · amount
  ppn_termasuk (PPN yang termasuk di nota; ditandai, nominal penuh tetap ke beban — E6)
  category · category_label (master `expense_categories` efektif PT, sama dengan LPJ — O7-1)
  account_id · account_name · location_id (rekening Kas Kecil; lokasi dipotret) · cash_type ("kas_kecil")
  account_code · account_code_name (akun beban kategori saat dicatat) · budget_check
  lampiran[{id, filename, content_type, size, path (tidak dikirim API), uploaded_by(_id), uploaded_at}]
  pengaju {id, name} · idempotency_key · cash_id · cash_number · dicatat_pada
  alasan_batal · dibatalkan_oleh(_id) · dibatalkan_pada · alasan_anulir · dianulir_oleh(_id) · dianulir_pada
  kontrol_potret {aksi, dua_orang, min_orang, batas_nominal (batas LOKASI rekening), location_id, nominal, sebab,
  dinilai_pada} · diajukan_pada · budget_check_setuju · terbit_error (kas ditolak saat disetujui; bisa disetujui lagi)
  disetujui_oleh(_id) · disetujui_pada · alasan_tolak · ditolak_oleh(_id) · ditolak_pada
  jejak[{aksi (buat | ubah | catat | ajukan | setujui | tolak | batal | anulir), oleh, oleh_id, pada, catatan}] ·
  saga_lock (selama catat / setujui) · created_at · updated_at
Kontrol: `kontrol.pengeluaran_kas_kecil.{min_orang,batas_nominal}` (bawaan "1" + Rp 1.000.000; batas berlapis grup → PT
→ lokasi rekening, O7-2); dinilai saat dicatat, dibekukan untuk Setujui. Setujui/Tolak `petty_expense.approve` + Aturan
Persetujuan `petty_expense`; antrean Pusat Persetujuan "Pengeluaran kas kecil menunggu persetujuan" (layar `petty-cash`).
Kas: `cash_ledger.create_cash(ref_type="petty_expense", ref_id=id, account_id=rekening kas kecil, txn_date=tanggal,
contra_account_code=akun kategori)` → jurnal kas tahan-gagal Dr beban / Cr kas kecil; `extra` = `petty_expense_number`,
`budget_check`. Kas turunan: tidak dianulir dari Transaksi Kas; anulir dokumen = `post_cash_void` + kas `void`.
Pengaturan: `kas.pengeluaran_lampiran` (tidak | di_atas_batas | selalu), `kas.batas_biaya_tanpa_tagihan` (F8).
Anggaran: akun & kategori (`budget_service.enforce_budget`); realisasi kategori menghitung pengeluaran `dicatat`.
```

### reimbursement_claims  [G5-C KK-1 — klaim reimbursement karyawan tanpa uang muka (O7-5)]
```
Collection:  reimbursement_claims  Prefix: rmb_ (turunan PT + Idempotency-Key; tanpa kunci: acak)
             Nomor: {KODE PT}/RMB-NNNNN (deret per PT, `doc_number_kinds` `rmb`)
Router:      routers/reimbursements.py (`/api/kas-kecil/reimbursement`; lihat `reimbursement.view` — tanpa izin memutus
             hanya klaim sendiri; draf/bukti/ajukan `create`; setujui/tolak `approve` + Aturan Persetujuan
             `reimbursement`; bayar `pay`; batal klaim orang lain & anulir `void`)
Service:     services/reimbursement_service.py
Component:   features/pettycash/ReimbursementView.jsx (Kas & Bank › Kas Kecil, chip Reimbursement)
Index:       uq_id (unik) · uq_number (unik) · (entity_id, status, created_at) · (entity_id, hutang.status)
**SCOPED** (`entity_id` = PT aktif saat dibuat).

  id · number · entity_id · status  draf | diajukan | disetujui | ditolak | dibatalkan | dianulir
  karyawan {jenis (pengguna | karyawan), id, nama, user_id?} (orang yang mengeluarkan uang)
  lines[{tanggal, category, category_label, uraian, amount}] · category_totals {kategori: nominal} · total
  cara_bayar (finance | slip_gaji, O7-5 — `kas.reimbursement_cara_bayar`) · periode_gaji (YYYY-MM, slip) · catatan
  lampiran[{id, filename, content_type, size, path (tidak dikirim API), uploaded_by(_id), uploaded_at}]
  pengaju {id, name} · idempotency_key · kontrol_potret (saat diajukan) · diajukan_pada
  gl_status (pending | posted | failed) · gl_error · journal_entry_id · jurnal_baris[{account_code, amount, category,
  desc}] · tanggal_jurnal (tanggal pengeluaran terakhir) · budget_check · disetujui_oleh(_id) · disetujui_pada
  hutang {amount, status (open | paid | lewat_gaji | batal), cash_id, cash_number, account_id, paid_at, paid_by(_id),
  dibuka_pada, pay_input_id, komponen_gaji, periode_gaji, gaji_error (jalur slip gaji)} · alasan_tolak · ditolak_oleh(_id) · alasan_batal · alasan_anulir · anulir_gl_status
  jejak[{aksi, oleh, oleh_id, pada, catatan}] · saga_lock (selama bayar) · created_at · updated_at
Jurnal: `gl_service.post_reimbursement_claim` lewat `post_durable` (source_type `reimbursement_claim`, source_id = id):
Dr akun beban kategori PT / Cr pemetaan `kas_bank.hutang_reimburse` (2-1650). Posting Gagal jenis `reimbursement_claim`
(ulang `reimbursement_service.repost`). Anulir = `reverse_document` (`reimbursement_claim_reversal`).
Bayar Finance: `create_cash(ref_type="reimbursement_claim", ref_id=id, contra_account_code=hutang reimburse PT)`
Dr hutang / Cr kas; `extra.reimbursement_number`. Laporan Hutang Reimburse (`reimburse_payables`) memuat klaim terbuka
(`sumber` klaim / klaim_gaji). Slip gaji (O7-5): disetujui → `hr_pay_inputs.enqueue_input` (disahkan, `source_type`
`reimbursement`, `source_key` `reimbursement:<id>`) ke komponen PENDAPATAN bercara masukan yang akunnya = hutang
reimburse PT (dibuat HR; tidak ada/ganda/kena pajak → 409) → jurnal gaji Dr hutang reimburse; anulir membatalkan
masukannya dulu (ditolak bila sudah dipakai penggajian yang diajukan). Kontrol: `kontrol.reimbursement.{min_orang,
batas_nominal}` (bawaan "1" + 0). Antrean Pusat Persetujuan
"Klaim reimbursement karyawan menunggu persetujuan". Anggaran: akun & kategori; realisasi kategori memuat klaim dijurnal.
```

### cash_vouchers  [G5-C BK-1 — Bukti Kas Keluar / Masuk (BKK/BKM), tanpa jurnal]
```
Collection:  cash_vouchers  Prefix: bkv_ (per transaksi: turunan id kas + generasi batal; gabungan: turunan
             Idempotency-Key, tanpa kunci acak)
             Nomor: {KODE PT}/BKK-YYMM-NNNN · {KODE PT}/BKM-YYMM-NNNN (per PT, ulang tiap bulan; `doc_number_kinds`
             `bkk`/`bkm`, sisipan dari tanggal bukti = tanggal kas terakhir)
Router:      routers/cash_vouchers.py (`/api/bukti-kas`; lihat & cetak `cash_voucher.view` (+ `document.print`), buat
             per transaksi / gabung / dari mutasi `cash_voucher.create`, batal `cash_voucher.void`)
Service:     services/cash_voucher_service.py · cetak `pdf_resolvers.resolve_cash_voucher` (jenis `cash_voucher_out` /
             `cash_voucher_in`)
Component:   features/finance/buktikas/BuktiKasModal.jsx (tombol Bukti kas: baris Transaksi Kas, baris tercocok Rekonsiliasi
             Bank, rincian jurnal kas, rincian pengeluaran/klaim) · BuktiKasView.jsx (bagian Bukti kas di Transaksi Kas)
Index:       uq_id (unik) · uq_number (unik) · (entity_id, jenis, status, tanggal) · (cash_ids, status)
**SCOPED** (`entity_id` = PT kas-nya).

  id · number · jenis (bkk | bkm) · direction (out | in) · entity_id · status  aktif | batal
  account_id · account_name · account_code · cash_type · location_id (rekening kas/bank yang sama untuk semua kas)
  mode (per_transaksi | gabung) · sumber ("" | `mutasi:<id baris>` — dibuat dari Rekonsiliasi Bank)
  cash_ids[] · items[{cash_id, number, txn_date, description, category, amount, ref_type, ref_label}] (potret saat
  dibuat) · total · tanggal · dibuat_oleh(_id) · idempotency_key · alasan_batal · dibatalkan_oleh(_id) ·
  dibatalkan_pada · jejak[{aksi (buat | batal), oleh, oleh_id, pada, catatan}] · created_at · updated_at
Tidak menjurnal dan tidak mengubah kas selain penanda di `cash_transactions`: `bukti_kas_id` (klaim bersyarat — satu
kas di satu bukti aktif; klaim tertinggal tanpa dokumen > 10 menit diambil alih), `bukti_kas_number`,
`bukti_kas_klaim_pada` (selama dibuat). Batal (beralasan ≥ 5 huruf) melepas penanda kas. Kas yang batal sesudah masuk
bukti: bukti tetap, rinciannya menandai `kas_batal` / `ada_batal`. Nominal kelompok `kas_bank` (`nominal_registry`
jalur `bukti_kas`).
```

### cash_count_locks  [G2-fix (M7 c; putaran 4) — kunci keputusan opname per rekening tunai]
```
Collection:  cash_count_locks   `_id` = id rekening tunai (satu kunci per rekening)
Service:     services/cash_count_service.py (`_kunci_rekening`, `_lepas_rekening_aman`, `_pegang_rekening`; dipegang
             pembukuan sendiri `_bukukan_sendiri`, Setujui, dan Batal)
  _id · token · oleh · mulai — kunci basi > 300 dtk (`KUNCI_BASI_DETIK`) diambil alih; kunci hidup → pembukuan sendiri
  menunggu orang kedua (tanpa kas), Setujui/Batal 409 sementara; dilepas dengan token (galat melepas dicatat di log).
  Bukan `saga_lock` (tidak tampil di Kunci Saga; lepas sendiri sesudah 300 dtk). Pola `petty_float_locks`.
Bukan dokumen bisnis.
```

### cash_count_urutan  [G2-fix putaran 4 — urutan keputusan opname per rekening tunai]
```
Collection:  cash_count_urutan  `_id` = id rekening tunai
Service:     services/cash_count_service.py (`_urutan`, `_majukan_urutan`, `_naikkan_urutan`)
  _id · urutan (int, di bawah kunci rekening: putaran 5 — PAGAR compare-and-set pada nilai yang diperiksa SEBELUM kas
  penyesuaian ditulis / dibalik, gagal → 409 tanpa tulisan; lalu naik `$inc` SESUDAH kas tersimpan / dibalik, juga saat
  Batal diteruskan) · sebab ("opname X disetujui" / "… dibatalkan") · diubah_pada. Hitung mencatat `urutan_potret`
  sebelum membaca saldo; urutan > `urutan_putus` opname terakhir yang diputus → pengingat opname jatuh tempo.
Bukan dokumen bisnis; tidak ada pembangun ulang (hilang = semua opname menunggu dinilai basi → tolak lalu hitung ulang).
```

### order_work_locks  [kunci bersama satu pesanan: koreksi, batal, faktur, uang masuk, retur, pindai]
```
Collection:  order_work_locks   `_id` = id pesanan (satu kunci per pesanan)
Service:     services/kunci_pesanan.py (`kunci_pesanan`, `dipegang`)
  _id · token · aksi · sejak · sampai — diperpanjang tiap 15 dtk selama pemiliknya hidup, lepas sendiri 60 dtk sesudah
  servernya mati; penunggu menunggu 8 dtk lalu 409 sementara. Bukan `saga_lock` (tidak tampil di Kunci Saga).
Dipakai juga (G1-I) untuk pencatat yang membaca saldo lalu menulis selisihnya: `saldo_awal_persediaan:<PT>` dan
`rekening:<id rekening>`. Jurnalnya ber-`_id` tetap (`inventory_opening:<PT>:<urutan>`,
`bank_opening_adjustment:<rekening>:<urutan>`, `advance_reclass:<source_id>`) sehingga penulis kedua ditolak walau
kuncinya sudah kedaluwarsa.
Bukan dokumen bisnis.
```

### petty_float_locks  [Kas & Bank 3, C2 — kunci isi ulang dana tetap per rekening kas kecil]
```
Collection:  petty_float_locks  `_id` = id rekening kas kecil (satu kunci per rekening)
Service:     services/petty_float_service.py (`isi_ulang`)
  _id · token · oleh · mulai — kunci basi > 300 dtk (`KUNCI_BASI_DETIK`) diambil alih; kunci hidup → 409; dilepas
  dengan token. Bukan `saga_lock` (tidak tampil di Kunci Saga; lepas sendiri sesudah 300 dtk).
Bukan dokumen bisnis. Isi ulang = Pindah Dana (`fund_transfers`, `jenis: isi_ulang_kas_kecil`, potret posisi dana tetap,
nominal = usulan dihitung server dan dibekukan; `nominal_dilihat` dari layar harus sama) lewat `fund_transfer_service.buat`.
Satu isi ulang terbuka per rekening = Pindah Dana bertanda yang masih menunggu / dalam perjalanan.
Rekening (`bank_accounts`): `cash_type` kini kas_besar | kas_kecil | **kas_kasir** (induk akun `1-1105`, kunci
`kas_bank.kas_kasir`); `dana_tetap` (≥ 0, > 0 hanya kas kecil; tanpa bidang = 0) · `location_id` / `location_name`
(lokasi kerja `warehouse_sites`, kas kasir & kas kecil; satu kas kecil per lokasi — ditegakkan layanan, tanpa indeks) ·
jenis kas terkunci sesudah rekening punya kas / sub-akun.
```

### supplier_advance_cutovers  [Kas & Bank 4, C8 — pindah saldo uang muka pemasok per PT ke akun 1-1410]
```
Collection:  supplier_advance_cutovers   Prefix: acak   (tanpa nomor dokumen; pola cash_account_cutovers KB-1)
Router:      routers/supplier_advance_cutover.py (pratinjau/siapkan/setujui/tolak — izin `accounting.manage`; setujui +
             Aturan Persetujuan `pindah_uang_muka_pemasok` guard_door; kontrol `kontrol.pindah_uang_muka_pemasok` bawaan "2")
Service:     services/supplier_advance_cutover_service.py · buku pembantu services/supplier_advance_service.py
Index:       uq_id · (entity_id, status, created_at)
**SCOPED** (`entity_id` = PT).
  id · entity_id · label · status (menunggu | memproses | disetujui | ditolak)
  baris[{supplier_id, nama, dari_kas, dipotong_terjurnal, dari_kasus, refund_kasus, sisa}] · total · sidik (dibekukan saat
  siapkan; setujui menghitung ulang, sidik beda → 409) · saldo_1_1400 · peringatan[{jenis, kalimat}] (tidak menahan)
  disiapkan_oleh(_id) · disetujui_oleh(_id) · disetujui_pada · alasan_tolak · ditolak_oleh · journal_entry_id/number (reklas
  Dr akun pemasok / Cr 1-1400) · susulan_journal_entry_id/number · susulan_gl_status (failed → Posting Gagal jenis
  `pindah_uang_muka_pemasok`) · total_dipindah · jejak[] · saga_lock · created_at · updated_at
Penahan siapkan: kontrabon belum dibayar berpotongan uang muka pemasok, jurnal uang muka pemasok gagal/tertunda/sedang dibalik,
baris pemasok negatif, akun 1-1410 PT sudah bersaldo. Sesudah setujui: penanda PT (`supplier_advance_mode`, sekali tulis) →
semua jalur uang muka pemasok memakai akun baru; pembalik jurnal pra-pindah dialihkan ke akun baru (`baris_uang_muka_pemasok`).
```

### cash_advance_locks  [Kas & Bank 4, C7 — kunci per pemegang saat ajukan / cairkan PD]
```
Collection:  cash_advance_locks   `_id` = kunci pemegang kanonik ("u:<user_id>" / "k:<employee_id>")
  _id · token · pd_id · mulai — kunci basi diambil alih; tunggu ≤ beberapa detik lalu periksa ulang; bukan saga_lock.
cash_advances (tambahan KB-4): pemegang {jenis: pengguna|karyawan, id, nama, user_id?} (PD lama tanpa bidang = pembuat) ·
lpj_jatuh_tempo · lpj_tenggat_hari (dipotret saat cair; PD cair sebelum fitur aktif dihitung dari penanda
`system_settings.__migrations__.kb4_lpj_tenggat_aktif_sejak`) · status `cancelled` + alasan/oleh/pada pembatalan ·
pemberitahuan H-1 & lewat (job `lpj_tenggat_reminder`) · antrean Meja `lpj_uang_muka_lewat_tenggat`.
Pengaturan: `kas.pd_terbuka_maks` (bawaan 1, 0 = tanpa batas), `kas.lpj_tenggat_hari` (bawaan 7).
```

### suppliers.vendor_kind + tagihan biaya (`vendor_bills` jenis `expense`)  [G4-C VB-1 + VB-2, 29 Nov]
```
suppliers (tambahan G4-C): vendor_kind  produk (bawaan; field kosong = produk) | non_produk (pemasok biaya)
  non_produk: entity_id="all" (dipakai semua PT; tagihannya per PT) · default_expense_account_code (akun beban bawaan baris)
  Master: /api/expense-vendors (izin `vendor_biaya.*`) · ubah jenis: POST /api/suppliers/{id}/vendor-kind (+ pratinjau
  penahan: kontrabon terbuka; ke non_produk juga PO terbuka, kontrak aktif, nota debit/uang muka tersisa)
  Pagar: services/vendor_kind.py — tulis `assert_pemasok_produk` (PO, PR, RFQ, blanket PO, kontrak, barang & harga
  pemasok, retur beli, sampel R&D, tagihan ber-PO) · baca `Q_PRODUK` (pemilih & daftar pembelian)
vendor_bills (tambahan G4-C):
  bill_type="expense" (tagihan biaya, tanpa PO: po_id="") · ap_ledger  usaha | biaya — POTRET jenis hutang saat dibuat
    (tagihan biaya selalu "biaya"; tagihan kampanye "biaya" bila pemasoknya non-produk DAN PT memakai tagihan biaya)
  items[]: description · expense_account_code · expense_account_name · line_total (unit "jasa", qty 1)
  total_amount (harga) · dpp (DPP nilai lain bila aturan PT memakainya) · ppn_rate · ppn_mode · dpp_nilai_lain · is_pkp ·
  tax_snapshot (aturan pajak PT pada bill_date, R1) · ppn_amount (≤ ⌈harga × tarif efektif⌉) · grand_total ·
  editors[] (pengubah draf + pengunggah/penghapus lampiran) · attachments[]
  kontrol_potret (dual_control.potret_keputusan aksi `tagihan_biaya`; ditulis dalam tulisan ajukan/posting bersyarat
  versi `updated_at`, R1 C6-1) · submitted_by(_id) · void_gl_status/void_gl_error/void_journal_entry_id (pembalik batal,
  `post_durable`, R1 I6-1)
  G6-C: dari_mutasi {line_id, bank_account_id, stmt_date, generasi} (RB-2 — tagihan dibuat dari baris mutasi, id tetap
  `vbill_<sha1(PT|bank_line:<baris>:tagihan_biaya_baru:<generasi>)>`, total = nominal mutasi, dibayar dari baris itu
  lewat niat bayar berkunci yang sama) · items[].jenis_baris aset|aset_dp + items[].aset {category, name, serial_number,
  location_id, holder_name | adp_id} (AT-2 — akun debit = akun aset kelompok / `aset.dalam_penyelesaian`) · aset_ids[]
  (aset/ADP yang lahir sesudah posting) · attachments[].dari_mutasi (lampiran baris mutasi yang disalin)
  Jurnal (gl_service.post_vendor_bill, tanggal = bill_date): Dr akun beban per baris + Dr PPN masukan / Cr akun hutang
    dari `gl_service.akun_hutang_dokumen` (ap_ledger "biaya" → 2-1120 Hutang Biaya, kebutuhan `hutang.biaya`; lainnya
    `pembelian.hutang`). Bayar/kontrabon/selisih bayar membaca akun yang sama lewat `akun_hutang_rujukan` (INV-HB-01).
  Router: routers/expense_bills.py (/api/expense-bills: buat, ubah, lampiran, ajukan/setujui/tolak/batalkan; izin
    `expense_bill.*`) + routers/vendor_bills.py (daftar/rincian/ringkasan per jenis: `vendor_bill.view` → usaha,
    `expense_bill.view` → biaya; `?ledger=usaha|biaya`; bayar/ajukan/batal per jenis `_izin_jenis`)
  Antrean: approval_backlog_service.QUEUES `expense_bill` (Pusat Persetujuan) · Meja Keuangan `tagihan_biaya` — satu
    definisi `vendor_kind.Q_TAGIHAN_BIAYA` (tagihan biaya ATAU berpotret Hutang Biaya, termasuk tagihan kampanye; R1 M9-1)
  Sakelar PT: `tagihan_biaya.aktif` (bawaan mati) · `tagihan_biaya.wajib_lampiran` · batas `kontrol.tagihan_biaya.*`
contra_bons (tambahan G4-C): ap_ledger  usaha | biaya — satu jenis per kontrabon (campur ditolak); kontrabon biaya
  menolak potongan retur beli dan selisih 3-way; bayar butuh `expense_bill.pay`. G5-B: potongan uang muka pemasok
  memakai kolam jenis hutang kontrabon (biaya → 1-1420), dari `supplier_advance_service.uang_muka_tersedia`.
Invarian: verify_data_integrity INV-VB-01 (potret jenis, pemasok non-produk, jurnal ke Hutang Biaya) · INV-VB-02
  (Σ sisa tagihan biaya = saldo akun Hutang Biaya per PT)
```

### supplier_prepayments — Uang Muka Pemasok  [G5-B — E7 tanpa PO, VB-4 jaminan vendor biaya, O9-3 mitra makloon]
```
Collection:  supplier_prepayments   Prefix: ump_   Nomor: {KODE PT}/UMP-NNNNN (`doc_number_kinds` `ump`; cetak ditunda BK-1)
Router:      routers/supplier_prepayments.py (GET daftar · /meta · /tersedia?bill_id&amount · /{id}; POST buat · PATCH ubah ·
             /submit · /approve · /reject · /cancel · /pay (+ bank_line_id: klaim baris mutasi dulu) · /return · /forfeit ·
             lampiran). Izin per jenis hutang (M25 a): usaha → `supplier_prepayment.*`, biaya → `expense_bill.*`; hangus =
             `expense_bill.approve` + kontrol `kontrol.tagihan_biaya.*`
Service:     services/supplier_prepayment_service.py · services/uang_muka_pemakaian_service.py
Index:       uq_id · number UNIK · (entity_id, status, created_at↓) · (entity_id, pihak_id, ledger, status)
**SCOPED** (`entity_id` = PT aktif saat dibuat, N1).
  id · number · entity_id · pihak_jenis (pemasok | makloon) · pihak_id · pihak_nama · vendor_kind (potret)
  ledger (usaha | biaya — potret saat dibuat; pemasok non-produk → biaya, hanya di PT `tagihan_biaya.aktif`)
  jenis (uang_muka | jaminan — jaminan hanya biaya; tidak pernah dipotong otomatis) · amount · alasan (wajib ≥ 5)
  rencana_tanggal · rencana_rekening_id · notes · attachments[] · editors[]
  status draft → submitted → approved → paid (sisa 0 = "Habis") | rejected (bisa diubah & diajukan lagi) | cancelled
  kontrol_potret (dual_control.potret_keputusan aksi `uang_muka_pemasok_langsung`, bawaan dua orang) · submitted_by(_id)
  approved_by(_id) · pembayaran {cash_txn_id, …} · akun_kode (akun uang muka saat dibayar)
  gl_status/gl_error (dibaca dari kas) · version (tulisan status bersyarat versi) · saga_lock · timeline[]
  Jurnal bayar (kas keluar `ref_type: supplier_prepayment`): Dr `gl_service.akun_uang_muka_vendor(PT, ledger)` / Cr kas
    — usaha: `akun_uang_muka_pemasok` (1-1400; 1-1410 sesudah pindah saldo PT) · biaya: `hutang.uang_muka_vendor_biaya`
    (bawaan 1-1420 Uang Muka & Jaminan Vendor Biaya; AKUN_TERPISAH dari uang muka pemasok & uang muka karyawan).
  Antrean: approval_backlog_service.QUEUES `supplier_prepayment` (Pusat Persetujuan); Aturan Persetujuan
    `supplier_prepayment` / `supplier_prepayment.biaya`. Isian uang: `nominal_registry` JENIS `uang_muka_pemasok`.

uang_muka_pemakaian  (id tetap per niat — bayar tagihan `ump_<hash niat>`, faktur makloon `umf_<tagihan>`, kembali
  `umk_*`, hangus `umh_*`; SCOPED; index (entity_id, pihak_id, ledger, status) · dokumen_id)
  entity_id · pihak_id · pihak_nama · ledger · pintu (bayar_tagihan | faktur_makloon | kembali | hangus) · dokumen_jenis ·
  dokumen_id · dokumen_nomor · nominal · sumber[] (FIFO tertua dulu; jaminan tidak ikut potong) · tanggal · kunci_versi ·
  akun_beban/alasan (hangus) · status dipesan → diterapkan | batal · gl_status/gl_error/journal_entry_id (Posting Gagal
  jenis `uang_muka_pemakaian`) · created_by(_id) · created_at · updated_at
  Jurnal: potong — Dr akun hutang tagihan (`akun_hutang_rujukan`) / Cr akun uang muka kolam; hangus — Dr akun beban
    pilihan / Cr 1-1420; kembali — kas masuk `ref_type: supplier_prepayment_return` Dr kas / Cr akun uang muka kolam.
uang_muka_kunci  `id` = "{PT}|{pihak}|{ledger}" · versi — naik di setiap pemakaian (pesan bersyarat versi; bentrok → 409
  "uang muka berubah, muat ulang").
Pembaca: supplier_advance_service.uang_muka_tersedia(PT, pihak, ledger) (sumber: ap_advance lebih bayar, UMP dibayar, kasus
  refund; dikurangi pemakaian & potongan kontrabon) · subledger(PT, ledger) · closing_checklist `uang_muka_cocok`
  (+ UMP belum dibayar, pemakaian gagal) · expense_vendor_service.penahan_ubah_jenis (sisa uang muka/UMP menahan ubah jenis).
Pengaturan: `finance.potong_uang_muka_pemasok` (bawaan ya; per PT) · `kontrol.uang_muka_pemasok_langsung.min_orang`
  ("2") / `.batas_nominal` · F8 `kas.batas_biaya_tanpa_tagihan` (kas keluar manual berakun beban di PT bertagihan biaya).
```

`rekening_terakhir`  [PP-14] (id `<suppliers|hr_employees>:<id dokumen>`; SHARED; uq_id)
  bank · nomor · pemilik · at: rekening yang terakhir berlaku, ditulis sebelum rekeningnya berubah (`rekening_diganti.tanda`), pembanding saat
  rekeningnya diisi lagi. Nomornya utuh, jadi koleksi ini TIDAK dibuka lewat layar, unduhan, atau laporan.

`uang_keluar_hari`  [PP-14] (id `<aksi>|<PT>|<pemasok>|<tanggal>`; SCOPED; uq_id · (pihak, tanggal))
  Jumlah nilai dokumen ke satu pemasok hari itu, hanya ditulis bila `kontrol.batas_dihitung = pemasok_hari`. aksi · entity_id · pihak · tanggal ·
  butir{} {kunci, nominal, oleh, at, rujukan, batal}: satu butir per dokumen atau niat bayar, ditulis sebelum uangnya keluar dalam satu tulisan. Butir yang
  dokumennya batal langsung tidak dihitung; yang prosesnya mati dibuang sesudah 2 menit. Tidak pernah dibaca laporan.

`nota_debit_pemakaian`  [PP-13] (id tetap per niat bayar `ndp_<hash niat>`; SCOPED; uq_id · (sumber.id, status) · dokumen_id)
  Nota debit retur beli yang memotong tagihan saat dibayar LANGSUNG. entity_id · supplier_id · dokumen_id · dokumen_nomor · nominal ·
  sumber[] {id retur, nomor, nominal} · tanggal · status dipesan → diterapkan | batal · payment_intent_id · alasan. Tanpa jurnal: returnya sudah
  mendebit hutang. Potongan lewat kontrabon tetap di `contra_bons.deductions`; keduanya hanya dibaca bersama lewat
  `nota_debit_service.pakaian` / `tersedia`. Pengaturan `finance.potong_nota_debit_pemasok` (bawaan ya; per PT).

⚠️ **JANGAN BUAT** koleksi uang muka pemasok kedua (`supplier_deposits`, `vendor_advances`, …) — uang muka tanpa PO,
jaminan vendor biaya, dan uang muka mitra makloon semuanya `supplier_prepayments`; pemakaiannya `uang_muka_pemakaian`.

### payment_plans — jadwal tagihan  [CR-T2 — tambahan field; satu jadwal hidup per pesanan]
```
Collection:  payment_plans   Prefix: pyp_   (tidak ada koleksi kedua, `02` D1)
Service:     services/billing_schedule_service.py (jadwal `term`) · services/payment_plan_service.py (rencana `manual`)
Index:       uq_plan_active_doc (doc_type, doc_id | status active) · uq_plan_live_doc (doc_id, doc_type | status
             active/closed) UNIK, WAJIB-ADA (H6 bila data kembar) · lines.line_id · (origin, status) · (customer_id, status)

  origin            term | manual   (term = lahir otomatis dari termin, tidak bisa diubah/di-void tangan;
                                     manual = rencana cicilan buatan orang; membuatnya me-void jadwal term)
  mode              + `term` ("Mengikuti termin")
  term_code · term_type · net_days · dp_percent   potret termin saat jadwal lahir (lapisan PT menang)
  billed_total      Σ lines[].amount (jadwal term = total_amount)
  recognized_total  Σ debit akun piutang jurnal pengakuan penjualan pesanan (cara `recognized_by_order`)
  billed_complete   Σ baris ≥ nilai tagihan − nota kredit tertangguh (jadwal term boleh `closed` bila juga lunas)
  rev               int; syarat tulis-bersyarat (`recompute_paid`, `sync_order`, ubah/void)
  lines[]:
    line_id         ppl_… identitas tetap (semua baris; baris lama diisi `scripts/build_billing_schedule.py`)
    kind            + shipment (per nomor surat jalan) · debit_note (nota debit PK-32); dp = uang muka
    source_type · source_id   shipment + nomor surat jalan · order + `dp:<id pesanan>` (uang muka) / id pesanan (jurnal
                              lama per pesanan) · debit_note + id nota · manual — kunci idempotensi baris
    shipment_ids    dokumen `shipments` yang dicakup · journal_ids · journal_numbers (tautan jurnal, L8)
    billed_at       saat baris lahir (posisi "per tanggal")
    due_date        jatuh tempo = `report_basis.jatuh_tempo(tanggal, report_basis.hari_termin(...))` (satu rumus)
Baris term: K-16 — tempo/tunai: per nomor surat jalan berjurnal; DP: baris dp saat konfirmasi + surat jalan ×
(100 − DP) %; nota debit: satu baris senilai tagihan tambahan. Pesanan sample/mati tidak berjadwal (batal → void).
INV-PAY-01 (term): Σ baris = billed_total ≤ nilai + toleransi; = nilai bila terkirim penuh. INV-PAY-05 (WARN): pesanan
berjurnal tanpa jadwal tersimpan.
```

### customer_balances  [CR-T2 — saldo piutang tersimpan per pelanggan per PT; TURUNAN]
```
Collection:  customer_balances   Prefix: cbl_
Service:     services/customer_balance_service.py (compute murni dari dokumen · refresh hitung ulang penuh · get ·
             rebuild_all · job_refresh_overdue 00.10 WIB · verify_stored INV-BAL-01 · reconcile_gl INV-BAL-02)
Router:      routers/customer_balances.py
Index:       uq_id (unik) · uq_customer_entity (customer_id, entity_id) UNIK, WAJIB-ADA · (entity_id, overdue_as_of)
**SCOPED** (`entity_id` = PT pesanan).

  id · customer_id · entity_id
  ar_delivered          Σ min(sisa, max(0, pengakuan − terbayar)) pesanan hidup (barang terkirim belum lunas)
  cash_term_amount      bagiannya dari pesanan bertermin tunai tanpa DP
  open_orders_amount    Σ (sisa − bagian terkirim) — pesanan belum dikirim
  cash_term_open_amount bagiannya dari pesanan bertermin tunai tanpa DP
  open_orders_count     pesanan berpiutang (bukan tunai) yang masih bersisa
  overdue_amount        Σ sisa baris jadwal ber-jatuh tempo < hari ini (pesanan berpiutang)
  oldest_due_date       jatuh tempo tertua baris yang masih bersisa · overdue_as_of = tanggal hitung (WIB)
  giro_outstanding      Σ kwitansi giro tidak-batal belum terverifikasi bank (PM-T3)
  deposit_balance       titipan pelanggan di PT pasangan (G5-A T1, M1: `customer_deposit_service.saldo_dari`) · store_credit_balance (buku saldo
                        kredit pasangan) · penalty_outstanding (Σ nota denda terbit − terbayar)
  last_payment_at · last_payment_amount   kwitansi tidak-batal terakhir
  # PLG Tahap 1 — TURUNAN AKTIVITAS (definisi belanja `customer_activity`; ikut `compute`/`rebuild_all`, ikut sidik basi):
  first_order_at · first_order_id          belanja PERTAMA toko ASAL di PT ini (per toko asal: pesanan hasil gabung dihitung ke toko asalnya)
  last_order_at · last_order_id · last_order_number   belanja terakhir (pesanan hidup menurut definisi belanja)
  last_shipped_at                          surat jalan terakhir (join order_id; di luar sidik, andal pada kait SJ + invarian INV-BAL-01)
  Sidik (fingerprint) mencakup order_type / replacement_for_return / surat jalan agar baris basi terdeteksi.
  Toko yang belum pernah belanja TIDAK punya baris; pembaca memakai owner_since / created_at.
  stale · stale_reason  refresh gagal (dibetulkan pembaca `get` / job harian) · rebuilt_at · updated_at · created_at
Ditulis HANYA `customer_balance_service` (`refresh`, `rebuild_all`). Pemicu refresh: fungsi alokasi PK-19 (`_segarkan`,
`remove_unborn`), simpan/batal kwitansi, deposit, saldo kredit, kait jadwal tagihan, nota denda, rencana cicilan baru.
`days_overdue` dihitung saat baca (`GET /customers/{id}/balance`).
```

### customer_credit_profiles  [CR-T1 — profil kredit per pelanggan per PT]
```
Collection:  customer_credit_profiles   Prefix: ccp_
Service:     services/credit_profile_service.py (effective, status_from, migrasi_data_lama)
Index:       uq_id (unik) · uq_customer_entity (customer_id, entity_id) UNIK, WAJIB-ADA (D7)
**SCOPED** (`entity_id` = PT PESANAN, bukan PT pemilik data pelanggan). Tidak ada dokumen = semua nilai ikut bawaan PT.

  id · customer_id · entity_id
  limit_mode          ikut_pt | khusus | tanpa_batas   ("tanpa batas" pilihan tersendiri, bukan angka 0)
  credit_limit        angka ≥ 0 (wajib bila khusus)
  limit_valid_until   YYYY-MM-DD | ""   (lewat tanggal → plafon efektif = `ar.default_credit_limit` PT, asal "kedaluwarsa")
  allowed_term_codes  [kode termin]  (kosong = semua termin aktif PT; ditegakkan CR-T3)
  default_term_code   string (anggota allowed_term_codes bila terisi)
  overdue_block_days  int ≥ 0 | null  (null = `ar.overdue_block_days` PT)
  credit_status       normal | blokir_manual   (awas/tahan DIHITUNG, tidak disimpan)
  block_reason        string (≥ 5 huruf bila blokir_manual)
  penalty_rule        null (= ikut PT) | {mode: khusus|bebas, rate_pct_per_month, base, cap_pct, grace_days, reason,
                      valid_until} — CR-T4: DIBACA mesin denda (`penalty_service.penalty_policy`, lapisan pelanggan per
                      PT; satu-satunya pemilik — lima kunci denda Pusat Pengaturan tanpa lapisan `customer`).
                      khusus: angka/`base` terisi menimpa PT (null/"" = ikut PT; tarif & batas 0–100, tenggang 0–180);
                      bebas: `reason` ≥ 5 huruf + `valid_until` WAJIB, lewat tanggal → dibaca ikut PT (mode mati selama
                      berlaku, nota draf lama tidak disentuh). Diubah lewat pengajuan (`credit_profile_service.submit`)
                      atau skrip `scripts/migrate_penalty_customer_layer.py` (H3)
  credit_group_id     string (K-29, belum dihitung mesin)
  version             int (naik 1 tiap perubahan; syarat tulis)
  updated_at · updated_by(_id) · last_request_id · created_at
Ditulis HANYA `credit_profile_service.decide` (pengajuan disetujui) dan skrip migrasi.
```

### credit_profile_requests  [CR-T1 — pengajuan perubahan profil kredit]
```
Collection:  credit_profile_requests    Prefix: cpr_    Nomor: {KODE PT}/PKR-NNNNN (`next_doc_number`, jenis `pkr`)
Router:      routers/credit_profiles.py
Index:       uq_id (unik) · uq_open_request (customer_id, entity_id) UNIK parsial status "diajukan", WAJIB-ADA ·
             (entity_id, status, created_at) · (customer_id, entity_id, status, decided_at)
**SCOPED** (`entity_id` = PT profil yang diubah).

  id · number · customer_id · customer_name · entity_id
  changes[]        {field, from, to}   (`from` = nilai tersimpan saat diajukan; null bila belum ada profil)
  base_version     versi profil saat diajukan
  reason (≥ 5 huruf) · attachment_url
  credit_snapshot  potret `compute_customer_credit` saat diajukan (D3; tidak dihitung ulang)
  status           diajukan → disetujui | ditolak | dibatalkan
  requested_by(_id) · created_at · decided_by(_id) · decided_at · decision_note · profile_version
Putus: `credit_profile.approve` + `kontrol.ubah_profil_kredit.*` (nominal = plafon baru). `from` berbeda dari profil
sekarang → 409 "Profil kredit sudah berubah sejak pengajuan dibuat. Buat pengajuan baru." (pengajuan dibatalkan otomatis).

### credit_overrides  [KN_17 S37 · CR-T3 — izin kredit bernominal, berlingkup, bermasa berlaku]
```
Collection:  credit_overrides          Prefix: cro_
Layanan:     services/credit_override_service.py (`create`, `decide`, `reasons`, `tampil`) · services/credit_gate.py
             (`use_override` — pembaruan bersyarat sisa + masa berlaku; `release_use`)
Router:      routers/crm.py (`POST /customers/{id}/credit-override` credit_override.create · `GET /credit-overrides`,
             `GET …/{id}` credit_override.view · `POST …/{id}/decision` credit_override.approve + Aturan Persetujuan
             `credit_override` + `kontrol.lewat_batas_kredit.*`) · routers/so_approvals.py (pembungkus
             `request-credit-approval` → lingkup pesanan + entri persetujuan `kredit`)
SCOPED lewat `entity_id` (PT izin = PT pesanan; `guard_doc`).

  id · customer_id · customer_name · entity_id · status pending → approved | rejected | cancelled
  scope            pesanan | pelanggan   (CR-T3; dokumen lama tanpa `scope` = pelanggan)
  order_id · order_number    wajib bila `scope: pesanan` · has_so_entry (true = diajukan lewat entri persetujuan pesanan)
  amount (> 0, PK-45) · remaining_amount (mulai = amount; dikurangi tiap pemakaian, tidak pernah negatif)
  valid_until      ISO | ""  — diisi saat disetujui = waktu putus + `ar.izin_kredit_masa_berlaku_hari` (0 = "" tanpa batas)
  reason_code · reason_label (master alasan `amendment_reasons`, applies_to `credit_override`) · reason (catatan)
  used_by[]        {order_id, order_number, amount, at}   jejak pemakaian (kartu pelanggan, pesanan)
  credit_snapshot · gate_snapshot (potret saat diajukan, D3) · rejection_id · evidence_url
  requested_by(_id) · created_at · decided_by(_id) · decided_at · decision_reason · consumed (jejak lama)
⚠️ Izin lama bernominal 0 (dulu "tanpa batas") yang belum dipakai dianggap KEDALUWARSA (tidak melepas tahan). Kueri pencari:
   db.credit_overrides.find({status:"approved", $or:[{amount:0},{amount:null}], consumed:{$ne:true}})
```

### credit_gate_rejections  [CR-T3 — pesanan yang ditolak gerbang kredit saat dibuat]
```
Collection:  credit_gate_rejections    Prefix: cgr_
Layanan:     services/credit_gate.py (`record_rejection`, `tandai_penolakan_dilanjutkan`)
Router:      routers/crm.py (`GET /credit-gate-rejections?status=&customer_id=` berhalaman, `GET …/{id}` memuat
             `payload_snapshot`; credit_override.view — pembuat pesanan sendiri selalu boleh)
Index:       uq_id (unik) · (entity_id, status, created_at)
**SCOPED** (`entity_id` = PT pesanan yang ditolak).

  id · entity_id · customer_id · customer_name · actor_id · actor_name · amount · term_code · result
  reasons[]        {code, result, message, data}
  exposure · limit · overdue    potret hasil gerbang (D3; tidak dihitung ulang)
  payload_snapshot isi permintaan `POST /api/sales-orders`
  status           terbuka → dilanjutkan (izin kredit pelanggan itu di PT itu disetujui) | kedaluwarsa · override_id
  created_at · updated_at
```

### ai_action_proposals  [AG-T1 — kartu tindakan Tanya KN: draf PO, pengingat tagih, tindak lanjut pelanggan]
Kartu disiapkan asisten (alat `propose_action`) dan baru dijalankan saat pembuatnya menekan Setujui. **USER_SCOPED**
(dibaca pemiliknya, `user_id`; izin `ai.configure` boleh melihat milik orang lain); PT kartu = `entity_id` (PT aktif saat
disiapkan; mode "Semua PT" ditolak) dan kartu hanya bisa disetujui saat PT aktif = PT kartu.
```
Collection:  ai_action_proposals       Prefix: aiact_
Router:      routers/ai_assist.py      (GET /api/ai/actions/{id}, POST {id}/confirm, POST {id}/dismiss)
Service:     services/ai_actions.py    (propose_action, load, confirm, dismiss)
Index:       uq_id (unik) · (user_id, status, created_at)

  id · type (draft_po | collection_followup | customer_followup) · title · reason · note · payload {pos | reminders}
  user_id · user_name · entity_id · session_id · created_at
  expires_at        created_at + `ai.kartu_masa_berlaku_jam` PT kartu (kartu baru). Kartu lama tanpa field ini dianggap
                    berlaku sampai created_at + nilai pengaturan PT kartu (dihitung saat dibaca, tidak disimpan)
  status            pending → running → confirmed | failed · pending → dismissed | expired (tidak pernah kembali ke pending)
  result[]          nomor PO / pengingat yang sudah jadi, ditambahkan BERTAHAP (sebelum butir berikutnya dijalankan)
  error             ≤ 500 huruf, galat asli pelaksana bila `failed`
  started_at · updated_at · finished_at (saat confirmed/failed/dismissed/expired) · confirmed_at (lama, tetap diisi)
Saat dibaca: `pending` lewat `expires_at` → `expired`; `running` tak berubah > 10 menit (batas teknis) → `failed`
"Proses berhenti sebelum selesai. Periksa daftar PO sebelum meminta draf baru."
```

**AG-T3 — kartu golongan A/B** (`services/ai_cards.py`, satu koleksi untuk semua kartu; tanpa migrasi). Kartu disiapkan
alat `prepare_action` (hanya GET lewat pintu baca-saja) dan sesudah disetujui memanggil SATU endpoint layar
(`Idempotency-Key` + `X-Asisten-Kartu` = id kartu). Field tambahan:
```
  type              followup_note | payment_promise | collection_reminder (golongan A) · ar_receipt_create | bank_match |
                    holding_allocate | posting_retry (golongan B) — atau tiga jenis lama
  class · risk      A | B · low | medium | high (tingkat konfirmasi: high = alasan ≥ 10 huruf + ketik ulang nominal)
  request           ≤ 500 — kalimat permintaan pengguna
  args · args_initial   isian yang dikirim ke endpoint · salinan awal sebelum diubah pengguna
  editable[]        {path, label, kind} isian yang boleh diubah di kartu (kwitansi: tanggal, cara bayar, catatan)
  plan              {summary, rows: [{label, kind: money|text|date, before, after}], amount, confirm_text (nominal tanpa
                    pemisah), note ("Jurnal dibuat sistem saat disimpan."), meta}
  fingerprint · fingerprint_source[] · fingerprint_snapshot[]   sha256 potret data dasar saat disiapkan + cara membacanya
                    ulang ({path, params, pick}) + potretnya (D3). Sidik berbeda saat disetujui → `failed`/`stale`
  reason · edits    alasan & isian yang diubah pengguna saat menyetujui/mengabaikan
  decided_by · decided_at   {id, name} · ISO — siapa menyetujui atau mengabaikan
  result            {status_code, document: {type, label, id, number, link}, gl_status, message}
  error_code        stale (data berubah) | door (endpoint menolak) | uncertain (hasil tidak pasti)
  superseded_by     id kartu baru di percakapan yang sama
  status            + superseded (pending → superseded saat kartu baru disiapkan di percakapan yang sama)
Index:  (entity_id, status) · uq_pending_session — unik parsial (session_id) {status: "pending", session_id > ""}
        (REQUIRED_UNIQUE_INDEXES, satu kartu menunggu per percakapan; berlaku juga untuk jenis lama)
Dokumen hasil ber-`ai_card_id` (id kartu; diisi dari konteks `ai_card_context` hanya bila kartu `running` milik sesi):
  ar_receipts.ai_card_id · collection_followups.ai_card_id · bank_statement_lines.ai_card_id (catatan cocok) dan
  bank_statement_lines.holding_allocated[].ai_card_id · ulang jurnal: `audit_logs` `posting_failure_retried` saja.
```

**AG-T5 — kartu golongan C (uang keluar dan jurnal) dan orang kedua.** Tindakan `vendor_bill_pay`
(`POST /api/vendor-bills/{id}/pay`), `contra_bon_pay` (`POST /api/contra-bons/{id}/pay`), `cash_manual`
(`POST /api/cash-transactions`) — izin kartu `ai_finance.pay`; `journal_manual` (`POST /api/gl/journal`) dan
`journal_reverse` (`POST /api/gl/journal/{id}/reverse`, ketik ulang NOMOR jurnal) — izin kartu `ai_finance.post`; semua
`high`. Antrean Pusat Persetujuan `ai_card_second` (`approval_backlog_service.QUEUES`, preset tab Tindakan › Menunggu orang
lain). Kode di
luar REGISTRY yang cocok daftar larangan (`services/ai_card_rules.FORBIDDEN`, L1–L13) dijawab alasan barisnya. Field tambahan:
```
  class             + C (uang keluar dan jurnal)
  status            + awaiting_second ("Menunggu orang kedua"): pending → awaiting_second → running → confirmed | failed ·
                    awaiting_second → dismissed (ditolak orang kedua / ditarik pembuat) | expired. Masuk awaiting_second →
                    `expires_at` dihitung ulang dari saat itu (`ai.kartu_masa_berlaku_jam` PT kartu)
  second_required   {needed: bool, basis: "min_orang" | "batas_nominal" | ""} — potret keputusan kontrol
                    `kontrol.asisten_uang_keluar.*` saat pembuat menyetujui (D3)
  first_by · first_at              {id, name} · ISO — pembuat yang menyetujui tahap pertama
  second_by · second_at · second_reason   {id, name} · ISO · teks — orang kedua (alasan wajib saat menolak)
  executor_id       id pengguna yang sesinya menjalankan pintu (pembuat, atau orang kedua) — dibaca `ai_card_context`
  retype_kind       amount (ketik ulang digit nominal) | text (ketik ulang nomor dokumen persis: balik jurnal)
Index:  (entity_id, status) yang sudah ada melayani kotak "Menunggu orang lain" (`box=others`)
Dokumen hasil ber-`ai_card_id`: cash_transactions.ai_card_id (kas bayar hutang dan kas manual) · ap_payment_intents.ai_card_id ·
  vendor_bills.payments[].ai_card_id · contra_bons.payments[].ai_card_id · journal_entries.ai_card_id (jurnal manual, jurnal
  pembalik, dan jurnal kas yang lahir di permintaan kartu) · journal_proposals.ai_card_id (usulan bila pintu jurnal
  menuntut dua orang, KF-T6).
```

### ai_chat_sessions · ai_results — field AG-T2 (Asisten Keuangan)
Percakapan Tanya KN (`services/ai_chat_service.py`) dan hasil alat (`services/analytics_engine.save_result`). AG-T2 menambah
field berikut (tanpa migrasi; dokumen lama tanpa field = mode umum / tanpa keterangan):
```
ai_chat_sessions
  mode        umum | keuangan    mode percakapan (diisi saat sesi dibuat; giliran mode Keuangan menimpanya)
  alias_map   {by_name: {nama asli → kode}, counters: {awalan → nomor}}  peta samaran nama pihak sesi itu
              (PLG- pelanggan, PMS- pemasok, KRY- sales/karyawan, PHK- pihak lain; 3 digit berurutan per sesi).
              HANYA di server — tidak pernah dikirim ke penyedia model maupun ke layar (`services/ai_privacy.py`).
              Diisi di kedua mode (umum & keuangan) selama `ai.samarkan_nama` menyala untuk salah satu PT cakupan
  turns[].mode · turns[].sources   giliran mode Keuangan: sumber jawaban {result_id, title, entity_label, period_label,
              notes, link} yang disusun server dari hasil alat; `verification` tanpa daftar angka yang tidak cocok
ai_results (hasil alat keuangan `fin_*`, `services/ai_finance_tools.py`)
  entity_label  label PT / cakupan dari `scope_meta` endpoint (gabungan = "Penjumlahan … belum dieliminasi")
  period_label  periode atau "per {tanggal}" / "saat ini"
  notes[]       keterangan wajib (PT gabungan belum dieliminasi, rentang tanggal, dasar jatuh tempo, batas pemindaian …)
  link          {view, nav_id, focus_type, focus_id, tab?} — tombol "Buka di layar" di bagian Sumber
```

### ai_finance_packs  [AG-T4 — paket tutup buku bulanan Asisten Keuangan]
Paket satu bulan untuk satu PT, disusun dari endpoint layar lewat pintu baca-saja `SelfApi` (sesi & PT pembuat). **USER_SCOPED**
(dibaca pembuatnya, `user_id`); PT paket = `entity_id` (PT aktif saat dibuat; mode "Semua PT" ditolak 409). Tiap lembar
disimpan sebagai satu dokumen `ai_results` (bentuk hasil Tanya KN, 30 hari); koleksi ini tidak dibaca kode lain.
```
Collection:  ai_finance_packs          Prefix: aipack_
Router:      routers/ai_finance_packs.py  (POST /api/ai/finance/closing-pack [?stream=1], GET …/{id}, GET …/{id}/export.xlsx)
Service:     services/ai_finance_reports.py (build_closing_pack, iter_closing_pack, month_bounds, build_morning_brief)
Index:       uq_id (unik) · (user_id, created_at)

  id · user_id · user_name · entity_id · entity_label · entity_code · created_at
  period        YYYY-MM (bulan yang sudah berakhir) · period_label "Februari 2026" · start · end (hari pertama/terakhir)
  sections[]    {key, title, status ok|skipped|error, note, result_id} — 12 lembar berurutan (Ringkasan … Status Periode);
                `skipped` = endpoint menjawab 403 ("Tidak disertakan: Anda belum punya akses {modul}.")
  summary · summary_source auto|model   ringkasan; `model` hanya bila teks penyedia lolos pemeriksa angka
  verification  {checked, unmatched, ok} pemeriksa angka atas ringkasan yang dipakai
```

### ai_schedules — field AG-T4 (ringkasan pagi keuangan)
```
  kind          template (bawaan; dokumen lama tanpa field = template) | finance_morning
  finance_morning: template_id "" · frequency daily (selalu) · entity_id = PT aktif saat dibuat · entity_label
                title "Ringkasan pagi keuangan · {nama PT}". Saat dijalankan: izin `ai_finance.view` + sakelar akun pemilik
                diperiksa; sesi sementara pemilik (10 menit, `purpose: ai_schedule`) ditutup di `finally`
ai_schedule_runs (finance_morning): kind · sections[] {key, title, status, note, result_id} · narrative (teks notifikasi)
```

### payment_terms  [Fase 1A IMPLEMENTED]
```
Collection:  payment_terms             Prefix: pterm_
Router:      routers/settings.py
Component:   SettingsPanel.jsx (tab Term Pembayaran)
Key Fields:
  id, code (UNIQUE), name, type (cash|credit|dp|installment),
  net_days, dp_percent, installment_count, sort, active, created_at, updated_at

⚠️ JANGAN BUAT: terms, payment_term (singular) — gunakan payment_terms.
```

### product_lines  [FASE L IMPLEMENTED 2026-08-18]
```
Collection:  product_lines             Prefix: pline_
Jenis:       MASTER BERLAPIS global → badan usaha (entity_id="all" = global, override PT menang)
Router:      routers/entity_masters.py  (`/api/entity-masters/product-lines`)
Service:     services/entity_master_service.py (MASTERS["product-lines"])
             services/master_registry.py  → nilai HIDUP untuk `/api/enums` (enum `product_line`)
             services/line_scope.py       → pagar baca/tulis per akun (`users.allowed_line_codes`)
Component:   features/settings/masters/EntityMastersView.jsx + masters/masterFieldsConfig.js
             components/LineFilter.jsx (chip penyaring lini — dipakai 12 layar)
Key Fields:
  id                   string  prefix "pline_"
  entity_id            string  "all" = GLOBAL (INHERITED_GLOBAL_VALUES) | ent_xxx = override PT
  code                 string  UNIK per lapisan — woven | knit | printing | (bisa ditambah)
  name                 string  nama untuk manusia (mis. "Woven (Tenun)")
  sort                 int     urutan tampil di chip & dropdown
  active               bool
  fabric_type_required enum    "" | woven | knit — INV-LINE-02: produk ber-lini ini WAJIB
                               ber-`fabric_type` sama. `printing` SENGAJA "" (kain print
                               bisa woven maupun knit).
  measure_unit_default string  USULAN satuan saat membuat produk/PO (yard|kg|panel).
                               BUKAN sumber satuan kendali (itu `fabric_type.control_uom`
                               + `products.base_unit`) — kalau dipakai sebagai sumber,
                               FASE U melahirkan satuan ketiga.
  stage_sequence       list    urutan tahap untuk papan PO & SPK makloon (kode master FASE T)
  sample_types_default list    usulan jenis sampling saat membuat permintaan sample (FASE S)
  notes                string

Pemakai `line_code` (snapshot, bukan join):
  products.line_code · users.allowed_line_codes · inventory_rolls/inventory_lots
  (lewat domain_registry.roll_domain_snapshot) · wms_tasks · md_specs · md_samples ·
  design_gallery · makloon_orders · dan baris dokumen: sales_orders/purchase_orders/
  purchase_requisitions/warehouse_transfers/sales_returns/purchase_returns/
  interco_transactions/special_orders/internal_requests/rfqs → `items[].line_code`
  + turunan `line_codes[]` di kepala dokumen.

⚠️ TURUNAN: `line_codes[]` WAJIB == kumpulan `items[].line_code`. Dihitung SATU pintu
  `line_scope.stamp_doc()` / `codes_from_items()`; dijaga gate INV-LINE-01.
⚠️ SNAPSHOT: mengubah lini master produk TIDAK mengubah baris dokumen yang sudah terbit.
⚠️ KOSONG BUKAN PELANGGARAN: dokumen/produk tanpa lini TETAP terlihat semua akun
  (data lama) — pagar hanya menyembunyikan lini LAIN, bukan yang belum bergolong.
⚠️ JANGAN BUAT: lines, product_line (singular), fabric_lines — gunakan product_lines.
⚠️ JANGAN memakai `line_code` di rumus/konversi apa pun — itu tugas `fabric_type`.
Migrasi: scripts/migrate_lini_produk.py (idempotent · --dry-run · laporan
  docs/LAPORAN_MIGRASI_LINI_PRODUK.md untuk dikoreksi pemilik lewat layar).
```

### process_stages  [FASE T IMPLEMENTED 2026-08-19]
```
Collection:  process_stages            Prefix: pstg_
Jenis:       MASTER BERLAPIS global → badan usaha (entity_id="all" = global, override PT menang)
Router:      routers/entity_masters.py  (`/api/entity-masters/process-stages`)
             routers/makloon_orders.py  (`/api/process-stages`, `/api/process-stages/for-line/{code}`)
Service:     services/entity_master_service.py (MASTERS["process-stages"])
             services/master_registry.py  → nilai HIDUP untuk `/api/enums` (enum `process_stage`)
                                            + `process_types()` (benih ∪ nilai master)
             services/makloon_order_service.py → `_resolve_stage()` & `_resolve_material_flow()`
Component:   features/settings/masters/EntityMastersView.jsx + masters/masterFieldsConfig.js
             features/purchasing/MakloonOrderCreateModal.jsx (pemilih TAHAP langkah SPK)
             features/purchasing/MakloonOrderDetailPanel.jsx (aksi Issue / Terima / Catat Jasa)
Key Fields:
  id                    string  prefix "pstg_"
  entity_id             string  "all" = GLOBAL (INHERITED_GLOBAL_VALUES) | ent_xxx = override PT
  code                  string  UNIK per lapisan — benang | tenun | rajut | pfp | pfd |
                                celup | screen | printing | proofing | inspect | (bisa ditambah)
  name                  string  nama untuk manusia
  kind                  enum    material | makloon | sampling | inspection
                                (`process_stage_kind`; hanya makloon & sampling boleh jadi
                                 langkah SPK — lihat `spk_step` di registry)
  seq                   int     urutan papan PO & dropdown langkah
  active                bool
  applies_to_lines      list    KOSONG = SEMUA lini (aturan yang sama dengan
                                `users.allowed_line_codes` FASE L — jangan dijadikan wajib-isi)
  needs_vendor          bool    langkah dikerjakan mitra. SPK tanpa mitra hanya DIPERINGATKAN
                                (keputusan pemilik 3b); gate INV-DOMAIN-06 aturan E memerah
                                bila TIDAK ADA mitra terdaftar untuk prosesnya
  process_type          enum    sambungan ke `domain_registry.PROCESS_TYPES` (mesin tarif &
                                estimasi). KOSONG untuk tahap non-makloon
  target_use            enum    "" | dye | print — pemilah `pre_treatment` (PFD vs PFP)
  changes_stage         bool    FALSE = tahap TIDAK mengubah kain → mesin memaksa susut 0,
                                yield 1, qty keluar = qty masuk, `estimate.method="no_transform"`
  from_stage/to_stage   enum    tahap KAIN (`stage`). Bila `changes_stage=true`, pasangan
                                (from, process_type, to) WAJIB ada di STAGE_TRANSITIONS
  tariff_basis_default  enum    usulan basis tarif saat membuat langkah (`tariff_basis`)
  material_flow         enum    moves | service_only | either  ← APAKAH KAIN BERGERAK
                                moves        = kain dikirim ke mitra & kembali (jalur
                                               Issue → Terima, biaya masuk HPP kain)
                                service_only = JASA MURNI, kain tidak bergerak (jalur
                                               "Catat Jasa"; tidak ada roll yang lahir)
                                either       = boleh dua-duanya, dipilih per langkah SPK
  material_flow_default enum    moves | service_only — dipakai bila langkah SPK tidak memilih
                                (hanya berlaku saat `material_flow="either"`); pilihannya
                                DICATAT di `estimate.explain[]`, bukan ditebak diam-diam

Pemakai:
  makloon_orders.steps[].stage_code + stage_label · stage_kind · stage_seq ·
  stage_from_stage · stage_to_stage · stage_source · changes_stage · needs_vendor ·
  material_flow · material_flow_source
  product_lines.stage_sequence (urutan tahap per lini kerja)

ALIRAN UANG langkah `service_only` (FASE T — tiga pintu, tidak boleh ada pintu keempat):
  1. dicatat  → vendor_bill (`service_only: true`) + Dr 1-1350 WIP / Cr 2-1100 Hutang,
                lalu `makloon_orders.service_absorption_pending` bertambah
  2. diserap  → langkah kain berikutnya menambahkannya ke `wip_total` saat Terima Hasil
                → mendarat di HPP kain (`steps[].absorbed_service_value`)
  3. tak terserap → SPK selesai tanpa langkah kain sesudahnya:
                Dr 5-1200 Beban Jasa Makloon Tak Terserap / Cr 1-1350 WIP
                (`costing.service_unabsorbed`)
  Dijaga gate INV-MKO-07: Σ jasa murni == Σ diserap + menggantung + dibebankan.

⚠️ DUA KOSAKATA, JANGAN DICAMPUR: `process_stages` = LANGKAH KERJA (daftar pemilik) ·
  `stage` = KEADAAN KAIN · `process_type` = JENIS PROSES. Tahap MENUNJUK ke dua yang
  terakhir, tidak menggantikannya.
⚠️ `changes_stage=false` BUKAN "tahap tidak penting": ia punya mitra, tarif & tagihan
  sendiri. Yang tidak berubah hanyalah KAINNYA.
⚠️ JANGAN BUAT: process_steps, stages, makloon_stages — gunakan process_stages.
⚠️ Langkah SPK sebelum FASE T tidak punya `stage_code`; `_resolve_stage()` mencarinya
  dari `process_type` (+`target_use`) supaya angka SPK lama TIDAK bergeser.
Gate:    scripts/guardrails/verify_master_stages.py (INV-DOMAIN-06, ber-`--self-test`)
Migrasi: scripts/migrate_process_stages.py (idempotent · --dry-run = hasil sungguhan ·
  hanya MENAMBAH field turunan; `estimate`/`tariff*`/nilai HPP tidak disentuh)
```

### sample_types  [FASE S IMPLEMENTED 2026-08-23]
```
Collection:  sample_types              Prefix: stype_
Jenis:       MASTER BERLAPIS global → badan usaha (entity_id="all" = global, override PT menang)
Router:      routers/entity_masters.py  (`/api/entity-masters/sample-types`)
             routers/rnd.py             (`/api/rnd/sample-types?line=`, `/api/rnd/meta`)
Service:     services/entity_master_service.py (MASTERS["sample-types"])
             services/master_registry.py  → nilai HIDUP untuk `/api/enums` (enum `sample_type`)
                                            + `sample_type_options()` · `measurement_fields_of()`
                                            + `default_sample_types_for_line()`
             services/rnd_sample_service.py → `_resolve_types()` & `_validate_measurements()`
Component:   features/settings/masters/EntityMastersView.jsx + masters/masterFieldsConfig.js
             features/rnd/SampleFormModal.jsx (pemilih JENIS — boleh lebih dari satu)
             features/rnd/RoundActionModal.jsx (kolom hasil ukur DINAMIS dari master)
Key Fields:
  id                    string  prefix "stype_"
  entity_id             string  "all" = GLOBAL (INHERITED_GLOBAL_VALUES) | ent_xxx = override PT
  code                  string  UNIK per lapisan — labdip | handfeel | proofing |
                                bulk_sample | (bisa ditambah pemilik)
  name                  string  nama untuk manusia
  seq                   int     urutan form & pemilih jenis
  active                bool    `bulk_sample` = FALSE (keputusan pemilik #4, 2026-08-19):
                                dinonaktifkan, TIDAK dihapus dari enum, supaya dokumen lama
                                tetap punya labelnya
  applies_to_lines      list    KOSONG = SEMUA lini (aturan yang sama dengan FASE L/T —
                                jangan dijadikan wajib-isi, layar akan mendadak kosong)
  requires_design       bool    TRUE = permintaan yang memuat jenis ini WAJIB merujuk kode
                                desain. Dulu `if stype == "proofing"` di dalam kode; kini
                                DATA, sehingga jenis baru yang butuh desain tidak perlu
                                programmer. Tombol mati/hidupnya: kebijakan
                                `rnd.require_design_for_proofing`
  measurement_fields    list    nama field hasil ukur yang WAJIB diisi saat menutup round
                                jenis ini. Bentuk tiap field (label · satuan · batas wajar)
                                ada di `domain_registry.SAMPLE_MEASUREMENTS` (enum
                                `sample_measurement`) — SATU sumber untuk validator server,
                                form setor hasil, dan ringkasan panel
  notes                 string

Pemakai:
  md_samples.sample_types[]  (DAFTAR — satu permintaan boleh menempuh labdip + handfeel)
  md_samples.rounds[].type_code  (tiap round milik SATU jenis; kuota `rnd.max_rounds`
                                  dihitung per (supplier × jenis))
  md_samples.rounds[].measurements  (kunci ⊆ measurement_fields jenis round itu)
  md_specs.sample_type_hint  (usulan jenis saat spesifikasi dibuat)
  product_lines.sample_types_default  (usulan jenis per lini — keputusan pemilik #3:
                                       woven/knit = labdip+handfeel · printing = proofing)

⚠️ SATU SUMBER JENIS: `md_samples.sample_type` (tunggal) **DIHAPUS** oleh
  `scripts/migrate_sample_types.py`. Selama dua field hidup bersama, tiap pembaca baru
  punya dua tempat untuk bertanya dan keduanya menyimpang dalam beberapa sesi.
⚠️ JANGAN BUAT: sampling_types, sample_type (singular), sampling_kinds — gunakan sample_types.
⚠️ SKOR TIDAK SEBANDING ANTAR-JENIS: 90 pada labdip = warnanya tepat, 90 pada handfeel =
  rasanya tepat. Karena itu papan perbandingan supplier dipecah PER JENIS, dan
  `participants[].types[type_code]` menyimpan ringkasannya masing-masing.
Gate:    scripts/guardrails/verify_sample_types.py (INV-SAMPLE-01, ber-`--self-test`)
Migrasi: scripts/migrate_sample_types.py (idempotent · --dry-run = hasil sungguhan ·
  memindahkan `sample_type` → `sample_types[]`, memberi `rounds[].type_code`, lalu
  MENGHAPUS field lama)
```

### complaint_reasons  [FASE I IMPLEMENTED 2026-08-23]
```
Collection:  complaint_reasons          Prefix: creas_
Jenis:       MASTER BERLAPIS global → badan usaha (entity_id="all" = global, override PT menang)
Router:      routers/entity_masters.py  (`/api/entity-masters/complaint-reasons`)
             routers/sales_returns.py   (`/api/sales-returns/meta/complaint-reasons`)
Service:     services/entity_master_service.py (MASTERS["complaint-reasons"])
             services/master_registry.py  → nilai HIDUP untuk `/api/enums`
                                            (enum `complaint_reason`) +
                                            `complaint_reason_options()` ·
                                            `complaint_reason_meta()` ·
                                            `complaint_reason_label()`
             services/return_service.py   → `_resolve_complaint()` (SATU validator untuk
                                            `create_return` DAN `set_complaint`)
Component:   features/settings/masters/EntityMastersView.jsx + masters/masterFieldsConfig.js
             features/sales/ReturnJourneyPanel.jsx (pemilih sebab keluhan + garis waktu)
Key Fields:
  id                    string  prefix "creas_"
  entity_id             string  "all" = GLOBAL (INHERITED_GLOBAL_VALUES) | ent_xxx = override PT
  code                  string  UNIK per lapisan — warna_beda | kotor_stain | sobek_lubang |
                                salah_kirim | kurang_yard | handfeel | lain
                                (bisa ditambah pemilik lewat layar Master Data)
  name                  string  nama untuk manusia
  seq                   int     urutan pemilih di form retur
  active                bool    FALSE = tidak ditawarkan lagi, TETAPI labelnya tetap terbaca
                                untuk retur LAMA (pola yang sama dengan `bulk_sample` FASE S)
  applies_to_lines      list    KOSONG = SEMUA lini (aturan sama dengan FASE L/T/S)
  needs_inspection      bool    TRUE = keluhan yang WAJIB dibuktikan lewat inspeksi fisik
                                (SPK `inspections`) sebelum kredit/ganti diberikan. Keluhan
                                administratif (mis. `salah_kirim`) = FALSE. Dulu tidak ada
                                sama sekali: semua retur diperlakukan sama
  claimable             bool    TRUE = wajar diteruskan sebagai klaim ke supplier/makloon
  notes                 string

Pemakai:
  sales_returns.complaint_code + complaint_label + complaint_note
  sales_returns.complaint_needs_inspection · complaint_claimable   (snapshot keputusan
                                                                    master saat dicatat)

⚠️ BUKAN teks bebas. Tiga pertanyaan pemilik — supplier/lini mana yang paling sering
  bermasalah · keluhan mana yang berujung klaim · apakah inspeksi MENYETUJUI keluhan
  pelanggan — hanya bisa dijawab kalau sebabnya punya kode yang stabil.
⚠️ JANGAN BUAT: return_reasons, complaint_codes, alasan_retur — gunakan complaint_reasons.
⚠️ Label DI-SNAPSHOT ke dokumen (`complaint_label`) supaya retur lama tetap terbaca kalau
  baris master kelak diganti namanya — pola yang sama dengan snapshot lini (FASE L) dan
  satuan (FASE U).
```

### inspections   *(prefix `ins_` · nomor `<ENT>/INS-#####` · SCOPED `entity_id`)*  [FASE I IMPLEMENTED 2026-08-23]
**SPK INSPEKSI & QC** — dokumen **PEKERJAAN PEMERIKSAAN**: siapa memeriksa, kapan, atas
dasar sample yang mana, dan apa keputusannya. Angka cacat & grade sudah lama dihitung
`qc_inspection_service` (4-point) dan tersimpan di roll; yang TIDAK pernah ada adalah
**SPK-nya**. Praktik pemilik memakai lembar kertas "Inspect PO", "Inspect Retur (per PT)",
"Inspect retur & replacement" — tanpa dokumennya, tiga pertanyaan tidak terjawab: siapa
memeriksa, kapan, dan atas dasar apa barang diterima/ditolak.

Collection: `inspections`   Prefix: `ins_`   Router: `routers/inspections.py`
Service: `services/inspection_service.py`   Schema: `schemas_inspection.py`
SCOPED via `entity_id` (`entity_scope.SCOPED_COLLECTIONS`; `qc_inspections` DICABUT pada
commit yang sama — koleksi hantu, 0 dokumen, 0 penulis) · `doc_refs` type `inspection`
(order 26, `source_fk=["ref_doc_id"]`) · dipantau `scripts/gate_residue.py` WATCH ·
index di `indexes.py` · PDF `pdf_resolvers.resolve_inspection_spk` (doc_type
`inspection_spk`, e-signable).

```
id · number (<ENT>/INS-#####) · entity_id · line_code        (FASE L: snapshot lini)
kind: po_receipt | makloon_output | return_customer | return_supplier | replacement
ref_doc_type · ref_doc_id · ref_doc_number                   (PO / MKO / retur)
task_id                                                       (tugas penerimaan QC)
supplier_id · supplier_name | customer_id · customer_name
spk_date · assigned_to · assigned_name · bagian ("Bagian Inspect")
started_at · finished_at
status: draft → assigned → in_progress → done (→ closed)     (reopen: done → in_progress)
        [FIX-10] tabel transisi `services/inspection_state.py` (daftar-izin per aksi + CAS status asal di filter
        tulis `inspection_service._save`); `status_history[]` bentuk SSOT `{status,timestamp,user,note,from,action}`
        — terpisah dari linimasa peristiwa `history[]`
baseline_sample_id · baseline_sample_number · baseline_contract_id · baseline_color
summary {lines, rolls, measure, unit, points_total, grade_after_counts{},
         inspected, color_mismatch, handfeel_mismatch, hold, rejected}   (DIHITUNG)
decision: terima | terima_sebagian | turun_grade | tolak  · decision_label
remark · reject_reason · reopen_reason · decided_by · decided_at
history[] · created_at · updated_at

lines[] {
  id · roll_id · roll_no · lot · dye_lot · product_id · sku · article
  color_id · color_code · gsm_standard · width_standard
  qty_rolls · quantity · unit                     (FASE U — bentuk KANONIK & DATAR)
  points_snapshot · grade_before · grade_after     (RINGKASAN — bukan sumber angka)
  gsm_actual · width_actual
  color_result: sesuai | beda_shade | tolak        · delta_e
  handfeel_result: sesuai | beda | tolak           · handfeel_score (1..5)
  decision · remark · hold · hold_reason
  hold_released_by · hold_released_at · hold_release_reason
  inspected_by · inspected_at
  return_item_index                                (baris retur: menunjuk items[] retur)
  qc_photos[] · md_photos[] {id, ref, filename, content_type, path, …}
                                                   (G3-C — foto cacat QC dan foto kain MD Quality, paling banyak 6 per bagian; berkasnya lewat
                                                   `storage_service`, dibuka lewat `GET /inspections/{id}/lines/{line}/photos/{foto}`; `ref` = tanda dari HP,
                                                   kiriman ulang dengan `ref` yang sama tidak menyimpan foto dua kali)
  qc_kunci · md_kunci                              (G3-C — kunci kirim hasil terakhir per bagian; pengirimnya mengenali hasilnya sendiri)
  qc_by_id · md_quality_by_id                      (G3-C — akun pengisi hasil terakhir per bagian)
  hasil_lama[] {part, at, by, by_id, <seluruh isian bagian itu: `hasil_baris.ISIAN`>, points, photos[], replaced_by, replaced_at}
                                                   (G3-C — seluruh hasil yang digantikan, juga hasil sendiri yang isinya berubah, paling banyak 20; ditulis hanya oleh
                                                   `services/hasil_baris.py`)
  defects[].at_yard                                (G3-C — letak persis cacat dalam yard, boleh kosong; `interval` diturunkan darinya)
}
```

**BATAS TEGAS: DOKUMEN INI BUKAN PINTU KE-3 UNTUK GRADE** (§3.4 rencana MD-ERP).
Melanggarnya = dua angka untuk satu roll, dan tidak ada cara memilih mana yang benar.
* poin cacat & grade **hanya** dihitung `qc_inspection_service.inspect_roll()` yang
  memanggil `grade_service.set_roll_grade(source="qc_inspection")`;
* warna & handfeel disimpan **DI ROLL** (`inventory_rolls.inspection.color_result`,
  `handfeel_result`, `handfeel_score`, `baseline_sample_id`, `hold{}`) karena pertanyaan
  "roll ini warnanya beda dari sample — boleh masuk gudang?" ditanyakan di ROLL, dan di
  sanalah pagar putaway (`services/location_service.py`) membacanya;
* `lines[]` = **RINGKASAN + keputusan**; `points_snapshot`/`grade_after` DISALIN dari
  hasil pemanggilan di atas, tidak dihitung ulang.

* **RBAC** (modul `inspection`, `permissions_config.py`): `view` admin·manajer·gudang·
  Admin Sales · `create`/`assign`/`decide`/`reopen` admin·manajer ·
  `inspect` admin·manajer·**gudang** (petugas Bagian Inspect).
* **Pelepas tahanan = MANAJER/admin** (`inspection_service.HOLD_RELEASE_ROLES`,
  keputusan pemilik #5 dikonfirmasi 2026-08-23). Gudang yang mencoba → **403**
  ber-kalimat menuntun.
* **Antrean keputusan**: `approval_backlog_service.QUEUES` baris `inspection_hold`
  (`lines.hold=true` + status assigned|in_progress|done) → KPI beranda & Pusat
  Persetujuan. Yang menunggu BUKAN "inspeksi belum selesai" (itu pekerjaan, bukan
  keputusan) melainkan **tahanan** yang hanya manajer boleh lepas. Hitung-ulang mandiri
  di `verify_home_kpi.EXPECT` (**INV-HOME-01**) & pintunya di `DOOR_QUEUE`
  (**INV-APPR-01**).
* **Kebijakan selisih** dari Pusat Pengaturan: `qc.color_mismatch_action` (bawaan
  **tahan**) · `qc.handfeel_mismatch_action` (bawaan **peringatkan**) ∈
  `abaikan | peringatkan | tahan` — tipe registry `enum` (BUKAN `select`: itu galat yang
  menghentikan backend 2026-08-23).
* **`tolak` & `reopen` & lepas-tahanan WAJIB ber-alasan**, dan alasannya tersimpan di
  DOKUMEN (`reject_reason` / `reopen_reason` / `lines[].hold_release_reason`) — bukan
  hanya di jejak audit yang tidak pernah dibaca orang yang sedang bertanya.
* **Jejak dua arah**: ke dokumen sumber `rel="parent"`; ke sample acuan
  `rel="references"` (BUKAN `parent` — inspeksi tidak LAHIR dari sample, ia hanya
  membandingkan diri dengannya; pasangan `references`/`referenced_by` lahir di FASE I
  bersama pencabutan label mati `applied_to`, DRIFT D6).
* **LAHIR OTOMATIS**: `ensure_for_qc_task()` dipanggil jalur penerimaan
  (`routers/inbound_receiving.py`) tepat saat tugas menjadi `qc_pending` — idempotent.
  Jaring pengamannya `GET /api/inspections/queue/qc-tasks` (tugas QC yang belum punya
  SPK) supaya otomatisasi yang pernah gagal TERLIHAT, bukan ditemukan setahun kemudian.
* Layar: `features/inspections/InspectionsView.jsx` (daftar berhalaman + Unduh CSV +
  chip jenis/status + penyaring "hanya yang DITAHAN") · `InspectionDetailPanel` ·
  `InspectionFormModal` · `InspectLineModal`. Nav: hub **Gudang → Operasi Gudang (WMS)**
  tab "SPK Inspeksi & QC" (`view: "inspections"`).
* Gate: **INV-QC-01/02a/02b/03** di `scripts/verify_data_integrity.py`
  (lapisan `inspection`) · POC `backend/test_core_inspeksi_poc.py`.

⚠️ **JANGAN BUAT** koleksi baru: `qc_inspections` (DICABUT), `inspection_orders`,
`qc_docs`, `inspeksi` — gunakan `inspections`.
⚠️ **JANGAN** menyimpan angka poin/grade sebagai SUMBER di sini (itu
`inventory_rolls.inspection` + `grade_history[]`), dan JANGAN menyimpan hasil per barang
retur di sini (itu `sales_returns.items[].inspection`, ditulis `return_service`).

### sales_returns — field baru (FASE I.F)
Milestone perjalanan retur dari lembar pemilik + sebab keluhan:
`complaint_code` · `complaint_label` · `complaint_note` · `complaint_needs_inspection` ·
`complaint_claimable` (master `complaint_reasons`) · `shipped_to_store_at` ("SJ Kirim
Toko") · `shipped_to_customer_at` ("Kirim ke pelanggan") · `goods_arrived_at` ("Barang
sampai") · `milestones[]` {id, milestone, label, at, by, note, replaced, recorded_at} ·
`inspection_id` · `inspection_number` · `inspect_done_at`.

* Tiga tonggak pertama ditandai manusia: `POST /api/sales-returns/{id}/milestone`
  (izin `update` — ini pencatatan pekerjaan, BUKAN keputusan, jadi sengaja TIDAK
  terdaftar di `QUEUES`). Server menolak **tanggal masa depan** dan menolak "Barang
  sampai" sebelum ada pengiriman — supaya garis waktunya bisa dibaca sebagai cerita.
* Tonggak keempat **DITURUNKAN** dari dokumen: `inspection_service.finish()` mengisi
  `inspect_done_at`. Tidak ada endpoint manual untuk field itu — dua tanggal "inspeksi
  selesai" yang bisa berbeda adalah kelas cacat yang paling sering menipu di repo ini.
* Menandai ULANG diperbolehkan (koreksi salah tanggal itu wajar) tetapi tanggal lama
  TIDAK hilang: setiap penandaan menambah baris `milestones[]` ber-`replaced`.
* Layar: `features/sales/ReturnJourneyPanel.jsx` (di dalam `ReturnDetail`).

### sales_returns — pengajuan ringkas satu kali kirim  [G6-C, 24 Des 2026]
Satu pintu pengajuan untuk komputer dan HP; alur (`flow`) tetap dipotret dari `returns.alur_dua_tahap`. Retur lama tidak
punya field di bawah dan tetap terbaca.
```
Field baru:
  customer_wish        ganti_barang | nota_kredit | perbaikan (permintaan toko; keputusan tetap di pemutus/Finance).
                       `perbaikan` tidak ditawarkan lagi (belum punya jalur kerja); dokumen lama tetap terbaca
  customer_wish_label  teksnya saat diajukan
  return_plan          {cara dijemput|dikirim_toko|diantar_sales, cara_label, date YYYY-MM-DD, address_id,
                       address (potret alamat pelanggan; kosong bila bukan dijemput), set_by, set_at}
                       = RENCANA dari sales; kejadian nyata tetap di `return_shipment` / `roll_locations`
  items[].roll_details[rid].reason_code   kode alasan (master alasan keluhan)
  attachments[]        foto umum: berlaku untuk seluruh barang di retur itu
  exceptions[]         kind "window" dibuat sekaligus diputus saat retur lewat batas disetujui (`window_reason` di approve,
                       `return_exception_service.periksa_batas`/`catat_batas`); fotonya dari form
Barang tanpa nomor roll: baris dengan jumlah saja (tanpa `roll_ids`), retur itu memakai alur lama (uang sesudah QC).
Router:    routers/sales_returns_form.py — GET /api/sales-returns-form/pesanan/{order_id} · GET …/roll?code= · POST /api/sales-returns-form
Service:   return_ringkas_service (isi_form · cari_roll · ajukan) → return_service / return_qc2_precheck yang sudah ada
Layar:     features/sales/retur/AjukanRetur.jsx (dipakai komputer & HP) · InfoPengajuan.jsx (rincian & persetujuan)
```

### sales_returns — alur pemeriksaan dua tahap `flow = "qc2"`  [RQC — retur QC dua tahap, 17 Des 2026]
Spec `docs/superpowers/specs/2026-12-16-retur-qc-dua-tahap-design.md` §6 · hasil `docs/superpowers/plans/2026-12-16-retur-qc-dua-tahap-hasil.md`.
Penanda dipotret saat retur dibuat bila pengaturan `returns.alur_dua_tahap` (bawaan **nyala** sejak G6-C) nyala untuk PT-nya; retur tanpa
`flow` = alur lama dan tidak menyentuh kode qc2 (`return_qc2_flow.is_qc2`). Status dokumen = sisi uang pelanggan
(`return_state.TRANSITIONS_QC2`; `*_settled` = "Uang pelanggan selesai", pembalikan → `approved`); urusan barang di field terpisah.
```
Field baru (qc2 saja):
  flow                 "qc2" | kosong (alur lama) — tidak pernah diubah
  precheck             {session_id (rqcs_…), place toko|gudang, warehouse_id, by_id, by_name, at}
  items[].roll_details[rid]  + scan_method qr|ketik|pilih · label_missing · est_length (null = utuh) · shipped_qty
                       (potret panjang SJ); hangtag_missing / cut_by_customer yang ada dipakai
  ongkir_bearer        kn | pelanggan (potret master alasan) · ongkir_bearer_locked (sejak disetujui)
  approval_ack         {flags[{roll_id, roll_no, hangtag_missing, label_missing}], note, by, by_id, at}
  estimate_history[]   {roll_id, from, to, by, at, note}
  roll_locations[rid]  tahap baru with_holder (+ holder {type sales|armada|ekspedisi, name, user_id, manifest_id}),
                       returned_to_customer, lost — satu penulis `return_journey_service.scan`
  manifest_rolls[rid]  {manifest_id, number} selama roll di kiriman terbuka (CAS satu roll satu kiriman)
  goods_stage · goods_counts · goods_rev   turunan; SATU penulis `return_qc2_flow.refresh_goods_stage` (INV-RQC-01)
                       at_customer < with_holder < at_warehouse < in_transit < at_qc < qc_done < done
                       (+ returned_to_customer · not_returning · lost)
  ongkir_pelanggan[]   {id, manifest_id, manifest_number, amount, status terbuka|dipotong|perlu_ditagih|ditagih,
                       settlement_id, billed_ref, at}
  (jawaban API, tidak disimpan) goods_open = barang masih harus diurus · window_exception = syarat retur lewat batas
  receipt_log[]        {receipt_no, channel cetak|wa, by, at}
  qc2_summary          {inspection_number, rolls_done, at} saat SPK QC retur ditutup
Index:     (flow, goods_stage, entity_id)
Router:    routers/sales_returns_qc2.py — /api/sales-returns-precheck{,/meta,/lookup} · /api/sales-returns/{id}/qc2/
           {pickup, return-to-customer, receipt, receipt-log, rolls/{roll}/lost, fates, rolls/{roll}/fate} ·
           /api/sales-returns-findings
Service:   return_qc2_flow (penanda, tahap barang) · return_qc2_precheck · return_qc2_approval · return_custody_service ·
           return_qc2_stock / return_qc2_transit (nilai sejak nota kredit) · return_qc2_ongkir · return_qc2_bandung (SPK) ·
           return_qc2_nasib{,_baca} · return_qc2_desk (meja) · return_qc2_migrasi (bootstrap)
```

### return_transit_values  [RQC-T4/T5 — buku pembantu akun Persediaan Retur Dalam Perjalanan]
```
Collection:  return_transit_values      ID: rtv_<retur>_<roll>_<penyelesaian> (tetap, idempoten)
Service:     services/return_qc2_stock.py (tulis saat langkah stok penyelesaian per roll qc2; `land_transit`) ·
             services/return_qc2_transit.py (tandai hilang, pembalikan qc2, ulang posting)
Fields:      id · return_id · return_number · entity_id · settlement_id · roll_id · roll_no · item_index · product_id · qty · unit
             · unit_cost · base_unit_cost · amount · condition · status open | landed | lost | reversed · value_state pending |
             valuing | done | failed · landed_roll_id · landed_warehouse_id · landed_at · gl_status · gl_error ·
             journal_entry_id · loss_gl_status · loss_gl_error · loss_journal_entry_id · reversal_gl_status · created_by ·
             created_at · updated_at
Index:       uq_transit_roll_settlement — UNIK WAJIB (return_id, roll_id, settlement_id) · (entity_id, status) · (return_id)
Jurnal:      nota kredit Dr 1-1320 / Cr HPP (roll belum di gudang KN) · tiba `return_transit_landing` Dr 1-1300 / Cr 1-1320 ·
             hilang `return_transit_loss` Dr 5-9500 / Cr 1-1320 · pembalikan qc2 membalik pendaratan
Registri:    posting_registry `return_transit_value`, `return_transit_loss`, `return_transit_reversal`
Invarian:    INV-RQC-02 — per PT Σ amount baris open (+ landed yang jurnal pendaratannya belum terposting) = saldo akun
             pemetaan `retur.persediaan_perjalanan` (bawaan 1-1320; buku pembantu kontrol `persediaan_retur_perjalanan`,
             jurnal manual ke akun ini ditolak, P10)
⚠️ JANGAN tulis koleksi ini dari luar return_qc2_stock / return_qc2_transit.
```

### return_manifests  [RQC-T6 — kiriman retur ke Rancamalang (manifes `KRT-`)]
```
Collection:  return_manifests           Prefix: krt_   Nomor: KRT- per PT (jenis `krt`, doc_number_kinds)
Router:      routers/return_manifests.py — /api/sales-returns-manifests (GET daftar+CSV, GET /{id}, POST, POST /{id}/rolls,
             DELETE /{id}/rolls/{roll}, POST /{id}/dispatch, /receive, /cancel, PUT /{id}/cost) ·
             POST /api/sales-returns/{id}/qc2/ongkir/{entry}/billed
Service:     services/return_manifest_service.py · return_manifest_trip.py (berangkat/tiba) · return_manifest_cost.py (biaya,
             jurnal, pembagian per roll) · return_qc2_ongkir.py (ongkir pelanggan)
Fields:      id · number · entity_id · status draft | dispatched | partially_arrived | arrived | cancelled · origin {kind,
             warehouse_id, customer_id} · destination_warehouse_id (wajib gudang area QC) · mode own_fleet | third_party ·
             carrier · tracking_no · driver · vehicle · rolls[{roll_id, roll_no, return_id, return_number, customer_id,
             arrived_at}] · cost {amount, vat_amount, pay_account_code, rev, set_by, set_at} · allocations[{return_id,
             return_number, rolls, amount, bearer}] · gl_status · gl_error · journal_entry_id · …
Index:       number unik (UNIQUE_DOC_NUMBER_FIELDS) · (entity_id, status, created_at) · (rolls.return_id)
Jurnal:      `return_manifest` / `<kiriman>:<rev>` Dr 6-4500 (+ PPN masukan) / Cr akun bayar; ubah biaya = balik + baru
Izin:        isi/berangkat/terima = sales_return.update atau wms.scan · biaya = sales_return.post_logistics
⚠️ Satu roll hanya di satu kiriman terbuka (sales_returns.manifest_rolls, 409 ROLL_SUDAH_DI_KIRIMAN).
```

### return_roll_fates + customer_return_findings  [RQC-T8 — nasib barang per roll & temuan QC retur]
```
Collection:  return_roll_fates          ID: <retur>:<roll>
Service:     services/return_qc2_nasib.py (tulis; "Terapkan nasib") · return_qc2_nasib_baca.py (panel, temuan)
Fields:      id · return_id · return_number · entity_id · customer_id · roll_id · roll_no · product_id · unit · line_id · qc
             (potret baris SPK) · fate stok | potong | buang · grade · cut_from · cut_to · cut_treatment bs | dispose · cause ·
             finding · qty_claim · qty_valued ·
             qty_qc · unit_cost · base_unit_cost · sold_grade · adjust_qty · adjust_amount · impairment_amount ·
             writeoff_amount · stock_roll_id · stock_roll_no · steps {adjust, value, split} · adjust_gl_status ·
             writeoff_gl_status · status pending | done | failed · error · by · by_id · created_at · updated_at
Index:       uq_fate_return_roll — UNIK WAJIB (return_id, roll_id) · (entity_id, status)
Jurnal:      `return_qc_qty_adjust` / id nasib (kurang Dr 5-9500 / Cr 1-1300; lebih kebalikannya) · `inventory_writeoff` / roll
             (buang) · impairment & cutloss lewat jalur yang ada (`return_grade_impairment`, `return_cutloss`)

Collection:  customer_return_findings   ID: = id nasib
Fields:      id · customer_id · customer_name · entity_id · return_id · return_number · roll_id · roll_no · product_id · note ·
             qty_claim · qty_qc · unit · fate · by · by_id · at
Index:       uq_finding_return_roll — UNIK WAJIB (return_id, roll_id) · (customer_id, at)
Pemakai:     kartu pelanggan "Temuan QC retur" (GET /api/sales-returns-findings, `customer.view` + akses toko). Uang tidak berubah.
```

### return_supplier_claims  [RQC-T9 — draf klaim retur ke pemasok/makloon (`KRP-`)]
```
Collection:  return_supplier_claims     Prefix: krp_   Nomor: KRP- per PT (jenis `krp`)
Router:      routers/return_claims.py — /api/sales-returns-claims (GET daftar, GET /{id}, POST /{id}/check, /forward, /cancel)
Service:     services/return_supplier_claim_service.py (lahir dari nasib `step_from_fate`; periksa; teruskan)
Fields:      id · number · entity_id · return_id · return_number · party_type pemasok | makloon | belum_diketahui ·
             party_id · party_name · po_id · po_number · makloon_order_id · lines[{roll_id, roll_no, product_id, qty, unit,
             unit_price, amount, basis, defect_summary, fate, ongkir_share}] · ongkir_amount · total · status draf |
             diperiksa | diteruskan | dibatalkan · aktif · checked_by/at · forwarded {kind retur_beli | manual,
             purchase_return_id, reference, by, at} · cancel_reason
Index:       uq_claim_return_party — UNIK WAJIB (return_id, party_type, party_id) parsial {aktif: true} · number unik ·
             (entity_id, status) · (return_id)
Izin:        periksa/teruskan/batal = sales_return.post (+ purchase_return.create untuk "Buat retur beli")
⚠️ Tanpa jurnal sendiri: retur beli yang dibuat dari klaim memakai `purchase_return_service.create_from_sales_return`.
```

**Master `complaint_reasons` (RQC):** field baru `ongkir_ditanggung` `kn` | `pelanggan` (baris tanpa field = `kn`,
`return_qc2_ongkir.bearer_for`) — kolom "Ongkir ditanggung" di Master Data. Kode baru `salah_pesan` "Salah pesan (alasan
pelanggan)" → `pelanggan`, `claimable=False`, `needs_inspection=False` (benih `domain_registry.COMPLAINT_REASONS`; disisip sekali
ke lapisan global master yang sudah berisi oleh `return_qc2_migrasi.migrate_rqc_salah_pesan`).

**Kode galat RQC** (bentuk `HTTPException(status, detail={"code", "message", …})`, teks persis spec §12):
`ROLL_TIDAK_DIKENAL` 404 · `ROLL_BUKAN_PELANGGAN_INI` 409 · `ROLL_SUDAH_DIKLAIM` 409 · `QC2_BUTUH_ROLL` 400 · `ALUR_QC2_MATI` 409 ·
`PERIKSA_AWAL_BELUM_LENGKAP` 400 · `PERKIRAAN_DI_LUAR_BATAS` 400 · `TANDA_BELUM_DIPERIKSA` 400 · `ALUR_QC2_JALUR_LAIN` 409
(endpoint lama `/settle`, `/settle-preview`, `/inspect/start`, `/inspect/complete`, `/quarantine/release`, `/return-shipment`,
`/milestone`, biaya logistik `customer_return`/`qc_trip`) · `BUKAN_ALUR_QC2` 409 · `BARANG_TIDAK_DI_TEMPAT` 409 ·
`ROLL_SUDAH_DI_KIRIMAN` 409 · `TUJUAN_BUKAN_AREA_QC` 400 · `KIRIMAN_TIDAK_BISA_DIUBAH` 409 · `BELUM_TIBA_DI_QC` 409 ·
`ROLL_TIDAK_KEMBALI` 409 · `UANG_PELANGGAN_BELUM_DIPROSES` 409 · `HASIL_QC_BELUM_ADA` 409 · `NASIB_SUDAH_DITERAPKAN` 409 ·
`HILANG_BELUM_BISA` 409 · `PEMBALIKAN_SUDAH_ADA_NASIB` 409 · `KLAIM_SUDAH_DIPUTUS` 409 · `ALASAN_WAJIB` 400.

⚠️ JANGAN BUAT koleksi `return_shipments_qc`, `return_qc_results`, `supplier_claims`, `return_findings` — pakai lima koleksi di atas.

### approval_policies  [KP-T4 — satu tabel kebijakan persetujuan untuk semua antrean]
Satu baris = satu rentang nominal pada satu jenjang satu jenis dokumen (`approval_kinds.APPROVAL_KINDS`: tiap kunci
`approval_backlog_service.QUEUES` punya ≥ 1 jenis, dijaga INV-APPR-01 aturan G). Yang boleh memutus = pemegang izin
setujui jenis itu **dan** (`any_holder` atau perannya ∈ `roles` rentang yang memuat nilai dokumen) — tidak ada peringkat
peran. Baris PT menggantikan baris grup jenis yang sama; tanpa baris sama sekali → baris bawaan dihitung dari sumber lama
(`approval_policy_service.default_rows_for`, sumber `bawaan`) sampai `scripts/migrate_kpt4_kebijakan_persetujuan.py`
menuliskannya (bawaan hanya-lapor; data nyata = H3). Pembuat ≠ penyetuju tetap `kontrol.<aksi>.*` (KF-T6).
**SCOPED** dengan baris grup `entity_id = "all"` (INHERITED_GLOBAL_VALUES).
```
Collection:  approval_policies          Prefix: appol_
Router:      routers/approval_policies.py   (GET /kinds, GET ?entity_id=&doc_kind=, GET /check, PUT /{doc_kind},
             DELETE /{doc_kind}?entity_id=&reason=, GET /can-decide/me)
Service:     services/approval_policy_service.py  (required_levels, can_decide, assert_can_decide, who_can_decide,
             build_default_rows, default_rows_for, rows_for, policy_view, check_view)
Index:       uq_id (unik) · (doc_kind, entity_id, level, sort)

  id · doc_kind · entity_id ("all" | id PT) · level (≥ 1) · label (mis. "Direksi")
  min_amount (≥ 0) · max_amount (kosong = tanpa batas; berlaku bila min ≤ nilai < max) — jenis tanpa nominal: 0 & kosong
  roles (id peran; kosong = rentang ini tidak butuh persetujuan) · any_holder (benar = siapa pun pemegang izinnya)
  sort · active · source (bawaan | migrasi | pengguna) · version · reason · created_at · created_by · updated_at · updated_by
```
Batas nominal sebuah peran untuk satu jenis = batas atas rentang tempat peran itu tercantum (K-51).
`PUT` mengganti SELURUH baris (jenis, lapisan): baris lama `active=false` + `replaced_at/by` (jejak tetap), baris baru
`source="pengguna"`, `version+1` (`expected_version` basi → 409). `legacy_role` = nilai kompatibel `required_role`
(tampilan/notifikasi lama), tidak pernah dipakai memutus.
Field dokumen yang ikut lahir (KP-T4, D3 — potret saat dokumen dibuat): `purchase_orders.approval_chain[]` dan
`special_orders.approval_chain[]` menambah `roles`, `rule_id`, `policy_kind`; `doc_amendments.approval_amount` (nilai yang
dinilai saat diusulkan, termasuk akumulasi); `special_orders.approved_automatically` (tidak butuh persetujuan menurut tabel).
⚠️ JANGAN BUAT daftar peran penyetuju baru di kode pintu atau kunci registry — tambah baris/jenis di sini.

### doc_number_formats  [KP-T5 — Penomoran Dokumen: format nomor per jenis dokumen per PT]
Hanya format yang **diubah**; tanpa baris = bawaan katalog `doc_number_kinds.py` = bentuk nomor sebelum KP-T5 (tidak ada
migrasi data, tidak ada dokumen dinomori ulang — H3). Pembaca: `doc_numbering_service.effective_format` (baris PT → baris
grup `entity_id = "all"` → katalog); `scope` hanya pada baris grup. Pembuat nomor tetap `core_utils.next_doc_number`.
```
Collection:  doc_number_formats         Prefix: dnf_
Router:      routers/doc_numbering.py   (GET ?entity_id=, POST /preview, PUT /{kind}, DELETE /{kind}?entity_id=&reason=)
Service:     services/doc_numbering_service.py  (effective_format, plan, seed_number, render, list_formats, row_view,
             preview, save_format, clear_format)
Index:       uq_id (unik) · uq_kind_entity (kind, entity_id) unik — wajib-ada (indexes.REQUIRED_UNIQUE_INDEXES, D7)

  id · kind (kunci katalog, mis. so, cn_retur, lot) · entity_id ("all" = grup | id PT)
  prefix  teks [A-Z0-9][A-Z0-9-]{0,11} — awalan tercetak (awalan IDENTITAS katalog tetap kunci deret)
  width   bilangan 3–8 · date_token "" | YY | YYYY | YYMM | YYYYMM | YYMMDD · reset tidak | tahunan | bulanan | harian
  scope   per_pt | bersama — hanya baris grup
  version · reason · created_at · created_by · updated_at · updated_by
```
Bentuk nomor: per PT `{KODE PT}/{prefix}{sisipan-}{angka}`; bersama `{prefix}{sisipan-}{angka}`. Kunci `number_sequences`
tidak berubah: per PT (`entity_id`=PT, `doc_type` = awalan identitas + bagian periode, tanpa `-` akhir, huruf besar),
bersama (`"__shared__"`, `koleksi:field:awalan identitas + bagian periode-`). Bagian periode menurut `reset`. Deret
periode baru disemai dari nomor tertinggi yang sudah ada. Perubahan dicatat di `audit_logs` (`doc_number_format_saved`,
`doc_number_format_cleared`) beserta format sebelum/sesudah dan alasan.
⚠️ JANGAN menulis awalan/lebar nomor baru di titik panggil tanpa entri katalog `doc_number_kinds.py` (uji U1 KP-T5).

### approval_rules  [Fase 1A IMPLEMENTED]
```
Collection:  approval_rules            Prefix: aprule_
Router:      routers/settings.py       Service: config_service.evaluate_approval()
Component:   SettingsPanel.jsx (tab Matriks Approval)
Key Fields:
  id, doc_type (sales_order|purchase_order|transfer|discount), entity_id ("all"|entity_id),
  min_amount, max_amount (null = tak terhingga), required_role ("" = tanpa approval),
  is_percent (utk discount), sort, active, created_at, updated_at

⚠️ Matriks CONFIGURABLE menyesuaikan flow. Rule entitas-spesifik diutamakan, fallback "all".
⚠️ JANGAN BUAT: approval_matrix, approvals (lepas) — gunakan approval_rules.
FASE F-6 (2026-08-17): koleksi ini **TETAP HIDUP**. Rute CRUD-nya kini
  `routers/approval_rules.py` (+ `services/approval_service.py`), layar
  Pengaturan → "Aturan Persetujuan" (`features/settings/ApprovalRulesSettings.jsx`).
  Penilai ambang yang BERLAKU hanya `config_service.evaluate_approval()` /
  `build_approval_chain()` (dipakai `routers/sales_orders.py` & `routers/purchase_orders.py`);
  penilai kembar `approval_service.check_approval_required()` DIHAPUS agar tak ada dua pendapat.
KP-T4 (2026-11-14): jalur tulis `POST/PATCH/DELETE /api/approval-rules` DIMATIKAN (410). Baris di sini hanya terbaca
  (riwayat, Master per PT, `/approval-rules/effective`) dan membentuk baris BAWAAN `approval_policies` (SO/PO/PR) selama
  tabel kebijakan belum punya baris untuk jenis itu. Penilai mesin = `approval_policy_service` (`evaluate_approval` /
  `build_approval_chain` kini pembungkusnya).
KP-T3 (2026-11-14): doc_type yang dinilai mesin hanya sales_order|purchase_order|purchase_requisition
  (`discount` dipensiunkan: tidak dibenihkan, ditolak saat simpan, tidak ditampilkan); required_role =
  "" atau peran di registry peran (`owner` ditolak). Pemilih aturan satu fungsi
  `config_service.approval_pool()` (dipakai `evaluate_approval` dan `GET /api/approval-rules/effective`).
  Field opsional, DITULIS HANYA oleh `scripts/migrate_kpt3_aturan_persetujuan.py` (--apply):
    migrated_from_role  teks — nilai required_role lama yang tidak dikenal (mis. "owner") sebelum diganti "manager"
    retired_reason      teks — alasan aturan dinonaktifkan migrasi ("Jenis aturan tidak dipakai mesin", aturan discount)
```

### approval_requests  [DIPENSIUNKAN FASE F-6 (2026-08-17) — JANGAN DIPAKAI LAGI]
```
Collection:  approval_requests         Prefix: appreq_        STATUS: RETIRED
Router:      (DIHAPUS — dulu routers/approval_requests.py)
Alasan pensiun (semuanya TERUKUR, bukan pendapat):
  · `create_approval_request()` NOL pemanggil → koleksi selalu kosong (0 dok), sementara
    `POST /approval-requests/{id}/approve|reject` ADA & izin `approval.approve` dipegang
    admin+manajer → wewenang di kertas tanpa satu pun dokumen yang bisa diputuskan.
    (KPI beranda yang berbohong 0-padahal-17 lahir dari koleksi mati ini — lihat F-3.)
  · NOL pemakai di layar: tak satu pun berkas `frontend/src` memanggil `/approval-requests`.
  · Menghidupkannya MELANGGAR arsitektur: setiap persetujuan nyata diputuskan di endpoint
    dokumennya sendiri (Pusat Persetujuan sengaja read-only) → mesin generik akan menjadi
    JALUR PENULISAN STATUS KEDUA untuk dokumen yang sama.
  · Endpointnya membaca tanpa saringan badan usaha (pada `get` bahkan `resolve_scope_ids()`
    dihitung lalu tak dipakai) → pagar multi-PT bocor pada fitur yang tak pernah dipakai.
Gantinya: 14 antrean keputusan NYATA didaftarkan di
  `services/approval_backlog_service.QUEUES` (transfer gudang · kontrabon verifikasi/
  persetujuan/sengketa · permintaan internal · retur antar-PT · tagihan supplier · biaya
  masuk · uang muka + pertanggungjawaban · klaim makloon · buka periode · cuti · lembur),
  dijaga gate **INV-APPR-01** (`scripts/guardrails/verify_approval_queues.py`).
⚠️ JANGAN MEMBUAT ULANG mesin generik tanpa produsen: invarian F pada INV-APPR-01 akan
   MEMERAH bila `approval_requests` dipakai lagi sementara produsennya masih nol.
```

### price_approvals  [Sub-fase 1.7 IMPLEMENTED — Special Price / Approval Harga]
```
Collection:  price_approvals           Prefix: pra_
Router:      routers/price_approvals.py
Service:     services/storage_service.py (upload bukti — Emergent Object Storage)
Component:   features/sales/PriceApprovals.jsx
Consumed by: routers/sales_orders.py (get_effective_special_price → override harga item)
Key Fields:
  id, entity_id, customer_id, customer_name, product_id, sku, product_name,
  normal_price (snapshot harga produk), requested_price (harga khusus/unit),
  min_quantity, unit, reason, valid_from, valid_until ("" = tanpa kadaluarsa),
  status (draft|pending|approved|rejected), attachments[] (bukti),
  requested_by, requested_by_name, approved_by, approved_by_name,
  decision_notes, decided_at, created_at, updated_at
Attachment item:
  id (att_), storage_path, original_filename, content_type, size,
  uploaded_by, uploaded_at, is_deleted (soft-delete; storage tak punya delete API)
Status flow:  draft → pending → approved | rejected
RBAC:
  sales   → create/update/delete pengajuan SENDIRI (row-level)
  manager → approve/reject; admin → semua
Konsumsi SO:
  item.price_approval_id valid (approved, berlaku, qty ≥ min_quantity) → price = requested_price.
  INVARIAN tetap: item.subtotal = price × quantity.

⚠️ Special Price = price_approvals (BUKAN koleksi 'special_prices'/'price_lists' lepas).
⚠️ JANGAN BUAT: special_prices, nego_harga, price_overrides — gunakan price_approvals.
```


### shipments  [Sub-fase 1.8 IMPLEMENTED — Status SO diperluas + Partial Shipment]
```
Collection:  shipments               Prefix: shp_   (No. Surat Jalan: SJ-#####)
Router:      routers/outbound_picking.py (GET /shipments, GET /shipments/{id}/surat-jalan)
Service:     services/shipment_service.py (dispatch_task), services/fulfillment_status.py
Component:   features/wms/OutboundScanInterface.jsx, features/orders/OrderDetailPanel.jsx
Key Fields:
  id, shipment_no (SJ-#####), order_id, order_number, task_id, allocation_id,
  warehouse_id, warehouse_name, warehouse_city, product_id, product_name, sku,
  qty (BASE UNIT), unit, rolls[] ({roll_id, lot, length, unit}),
  is_partial, status (dispatched), created_by, created_at
Dibuat saat:  dispatch task outbound (parsial/penuh) — 1 record per event dispatch.
INVARIAN (verify_data_integrity L4-SHIP):
  shipped_qty ≤ quantity per task · Σ shipments.qty == Σ task.shipped_qty per order ·
  status SO ⟺ progres task (picked / partially_shipped / shipped / done).
SSOT-safe (KN_15 §10): pengiriman = roll committed → in_transit_sales (BUKAN $inc balance);
  mark-delivered → roll in_transit_sales → 'delivered' (keluar dari owned_qty).
Status SO (Sub-fase 1.8): confirmed → partially_picked → picked → partially_shipped
  → shipped → done (manual via /sales-orders/{id}/mark-delivered).
⚠️ Status 'dispatched' di SO DEPRECATED → gunakan shipped/done. Task tetap pakai 'dispatched'.
```

### tax_invoices  [Sub-fase 1.9 IMPLEMENTED — Faktur Pajak Jual]
```
Collection:  tax_invoices             Prefix: fkt_   (No. Internal: FKT-##### + NSFP resmi 16-digit)
Router:      routers/tax_invoices.py (GET /tax-invoices?status=&doc_kind=, POST /sales-orders/{id}/tax-invoice,
             PATCH /tax-invoices/{id}/nsfp, POST .../replace, POST .../cancel, GET .../document;
             TX-T2: POST .../{id}/issue, POST .../{id}/discard, POST /tax-invoices/drafts/rebuild,
             GET /tax/output-reconciliation; G6-B: GET /sales-orders/{id}/tax-invoice = pratinjau, status=perlu_diganti)
Service:     services/tax_invoice_service.py (issue/replace/cancel/set_nsfp/render_faktur_html; TX-T2:
             draft_for_shipment, draft_for_credit_note, issue_draft, discard_draft, rebuild_drafts,
             output_reconciliation, job_tax_draft_backfill) · services/faktur_koreksi.py (G6-B: nilai sesudah koreksi harga,
             tanda "Perlu diganti", `periksa` = INV-TAX-OUT-02)
Component:   features/finance/TaxInvoices.jsx, features/finance/TaxOutputRecon.jsx, features/orders/OrderDetailPanel.jsx
Key Fields:
  id, number (FKT-#####), nsfp (16-digit resmi, opsional/menyusul), kode_transaksi (01..09),
  status (TX-T2: draf|normal|pengganti|diganti|batal), replaces_id, replaced_by_id, cancel_reason, replace_reason,
  doc_kind (TX-T2: faktur|retur — tanpa field = faktur), trigger (TX-T2: pesanan|surat_jalan|retur — tanpa field =
  pesanan), shipment_no, shipment_ids, credit_note_id, credit_note_number, ref_tax_invoice_id, ref_tax_invoice_number,
  journal_entry_ids, journal_entry_numbers (jurnal sumber angka draf), status_before_replaced (status sebelum
  `diganti`), drafted_at, issued_at, issued_by, discard_reason, discarded_at, discarded_by,
  faktur_date, order_id, order_number, entity_id,
  seller_name, seller_npwp, seller_address (snapshot entitas PKP),
  customer_id, customer_name, customer_npwp, customer_address, has_customer_npwp (snapshot),
  items[] ({product_name, sku, quantity, unit, price, subtotal, discount_amount, line_total}),
  total_amount, discount_total, net_subtotal, dpp, ppn_rate, ppn_mode, ppn_amount, grand_total,
  is_pkp, created_by, created_at, updated_at,
  active_key (PK-40: HANYA pada dokumen hidup — `so:{order_id}` / `ic:{interco_pair_id}`; TX-T2 + `sj:{order_id}:{nomor
  surat jalan}` / `retur:{credit_note_id}`; dimiliki draf/normal/pengganti, dicabut saat diganti/batal),
  nsfp_key (PK-40: digit NSFP faktur aktif ber-NSFP),
  nota_ongkir_ids[], nota_koreksi_ids[] (nota yang nilainya sudah dimuat faktur ini; tidak mendapat dokumen pajak lagi),
  perlu_diganti {ppn_seharusnya, selisih_ppn, nota[], sejak} (G6-B: faktur TERBIT yang nilai pesanannya berubah; bukan status,
  dihitung `faktur_koreksi.segarkan`, hilang sesudah diganti)
Dibuat saat:  MANUAL (opsional — pajak TIDAK wajib) dari Order detail; PKP-only + ppn_amount>0; idempotent (1 aktif/order).
  TX-T2 (K-32): pengaturan `tax.pemicu_faktur` per PT — `pesanan` (bawaan = perilaku di atas) · `surat_jalan` (draf
  otomatis sesudah jurnal tiap surat jalan, `shipment_service.dispatch_task`; angka dari jurnal surat jalan; pemulih
  job harian `tax_draft_backfill`; terbit per pesanan ditolak 409) · `uang_muka` (terdaftar, ditolak saat disimpan — H4).
  Dokumen pajak retur (`doc_kind: retur`) lahir sebagai draf dari `credit_note_service.settle` (nota kredit ber-PPN atas
  pesanan berfaktur terbit; angka = PPN yang dibalik jurnal nota). Draf diterbitkan orang (`issue_draft`) atau dibuang
  beralasan (`discard_draft`, tidak dibuat ulang otomatis). Faktur asal yang diganti → `diganti`; membatalkan pengganti
  memulihkan status asal. Data lama: scripts/migrate_tax_invoice_status.py (H3).
Rekap PPN keluaran (TX-T2): Σ faktur `normal`/`pengganti` (belum diganti) − Σ dokumen retur `normal`.
Keunikan (PK-40, dijamin indeks unik wajib): `uq_fkt_active` (satu faktur aktif per pesanan / transaksi antar-PT),
  `uq_fkt_nsfp` (satu NSFP per faktur aktif, lintas PT). Penulis kunci: services/tax_invoice_service.py
  (`kunci_aktif_keluaran`), services/interco_tax_service.py; data lama: scripts/blueprint/pk40_kunci_faktur.py.
  Masa pajak terkunci (`tax_period_locks`) → terbit/ganti/batal/ubah NSFP ditolak 409.
INVARIAN (verify_data_integrity L4-FKT):
  PPN == DPP × rate · Grand == DPP + PPN · ref order valid · normal/pengganti ⟹ is_pkp & ppn>0 ·
  ≤1 faktur aktif (bukan batal & belum diganti) per pemilik (`so:`/`ic:`) · nomor unik · rantai pengganti (replaces_id
  valid) · FKT-5 (PK-40) active_key/nsfp_key = keadaan faktur (kunci lama belum diisi = WARN) · TX-T2: FKT-3 per
  `active_key` (sj:/retur: ikut; pesanan tidak boleh berfaktur per pesanan sekaligus per surat jalan) ·
  INV-TAX-OUT-01 (wajib hijau): tiap PT PKP × masa — selisih faktur − retur vs buku besar akun pemetaan
  `penjualan.ppn_keluaran` terjelaskan seluruhnya (`output_reconciliation.unexplained == 0`; sebab terjelaskan = WARN).
  INV-TAX-OUT-02 (G6-B): PPN faktur terbit tiap pesanan − dokumen returnya = PPN nilai pesanan sesudah nota koreksi = PPN buku
  (terkirim penuh), atau selisihnya persis yang tertulis di `perlu_diganti`.
⚠️ Penomoran HYBRID: FKT-##### internal + NSFP resmi diisi menyusul (alokasi DJP/Coretax e-Faktur).
⚠️ JANGAN BUAT: faktur, faktur_pajak, bills, tagihan — gunakan tax_invoices.
```



### wms_tasks
```
Collection:  wms_tasks
Routers:     routers/wms.py (generic CRUD)
             routers/inbound_receiving.py (inbound-specific ops)
             routers/outbound_picking.py (outbound-specific ops)
Schema:      schemas.py → WMSTaskCreate, ScannerScan
Components:  ScannerTaskPanel.jsx (generic)
             InboundScanInterface.jsx (inbound)
             OutboundScanInterface.jsx (outbound)
flow_type:   inbound | outbound
Status Inbound:
  waiting_goods → receiving → qc_check → completed | escalated
  [Depth #3a] QC Hold aktif (config.purchasing.qc_on_receipt=True, default):
    waiting_goods → receiving → qc_check → (complete) → qc_pending
      → (qc-decision) → completed | qc_rejected
Status Outbound:
  created → picking → packing → staging → dispatched | escalated
Key Fields:
  id, flow_type, source_type, product_id, product_name, sku,
  quantity, unit, warehouse_id, bin_id, batch, lot, roll_id,
  status, scanned_items: [{scan_value, scan_type, timestamp, actor}],
  source_document (PO id atau SO id), escalation_info, created_at
  [Depth #3a QC] quarantine_qty, qc_status (pending|passed|partial|rejected),
  qc_accept_qty, qc_reject_qty, qc_reject_disposition (damaged|return),
  qc_reason, qc_by, qc_at
  [FASE E] supplier_sku, supplier_item_name, supplier_item_id, expected_grade
           (penamaan versi supplier tampil berdampingan dengan nama KN saat penerimaan)
  [FASE F-1] supplier_uom, supplier_conv_factor    # satuan & faktor versi supplier
             last_receive_doc_uom                  # satuan terakhir yang dipakai operator
             receive_uom_trails: [{...uom_trail, scan_id, actor}]   # akumulasi jejak
             scan_log[].uom_trail: {doc_uom, doc_qty, doc_uom_label, task_uom, task_qty,
               base_uom, base_qty, factor, source, rule_id, path[], supplier_item_id,
               supplier_sku, supplier_item_name, supplier_uom, context, converted_at}
             source ∈ same_unit | supplier_item | fixed_uom | product_override |
                      global_rule | formula_gsm_width | hop_base
  Invarian FASE F-1: INV-RCV-01 jejak lengkap · INV-RCV-02 doc_qty×factor == task_qty ==
    scan_log[].actual_qty · INV-RCV-03 source sah + supplier_item_id hidup +
    receive_uom_trails sinkron dengan scan_log.
  Kebijakan (system_settings scope `receiving`, tanpa deploy):
    supplier_uom_input_mode (off|optional|prefer) · require_supplier_item_for_supplier_uom ·
    block_over_remaining        → services/receiving_uom_service.py
  ⚠️ JANGAN BUAT koleksi baru untuk jejak satuan penerimaan — jejak tinggal di dalam
     `wms_tasks` (scan_log[].uom_trail + receive_uom_trails[]).

⚠️ Depth #3a — QC Hold/Quarantine saat GR:
  • inbound_receiving.complete → roll dibuat status `quarantine` (BUKAN available)
    + roll.qc_task_id = task.id; task → `qc_pending`; TIDAK auto-fulfill.
  • Endpoints (routers/inbound_receiving.py + services/qc_service.py):
    GET  /api/inbound/qc/queue             — antrian qc_pending + quarantine_qty
    POST /api/inbound/tasks/{id}/qc-decision {accept_qty, reject_qty,
         reject_disposition: damaged|return, reason}
  • Accept → roll quarantine→available + auto_fulfill_backorders.
  • Reject damaged → roll quarantine→`damaged`.
  • Reject return  → roll quarantine→`returned_supplier` (keluar on_hand) +
    buat purchase_returns (Nota Debit, stock_adjusted=True, source=qc_reject).
  • SSOT: semua transisi level ROLL (split bila parsial) → rebuild_balance.

⚠️ SATU collection untuk inbound DAN outbound — dibedakan oleh flow_type
⚠️ JANGAN BUAT: inbound_tasks, outbound_tasks, receiving_tasks sebagai collection terpisah
```

### warehouse_transfers
```
Collection:  warehouse_transfers
Router:      routers/transfers.py
Schema:      schemas.py → TransferCreate, TransferApprove, TransferReject
Component:   TransferManagement.jsx
Status Lifecycle:
  draft → waiting_approval → approved → picking → staging → dispatched → received | rejected
Key Fields:
  id, transfer_number, source_warehouse_id, dest_warehouse_id,
  items: [{product_id, product_name, qty, unit, batch, lot, roll_id}],
  status, requested_by, approved_by, notes, created_at, updated_at
  [PROPOSED KN_15] + transfer_kind (intra_entity | inter_entity),
                     source_entity_id, dest_entity_id, transfer_price?, linked_order_id?

⚠️ [PROPOSED KN_15] Inter-company (beda entitas) = EXTEND koleksi ini (transfer_kind=inter_entity),
   BUKAN koleksi baru. Memicu ownership_transfer movement + (Fase 4) AR/AP antar entitas. Lihat KN_15 §7.
⚠️ JANGAN BUAT: transfers, stock_transfer, pemindahan_barang, inter_entity_transfers
```

### cycle_count_sessions
```
Collection:  cycle_count_sessions
Router:      routers/cycle_count.py
Component:   CycleCount.jsx
Status Lifecycle:  [FIX-10 — tabel transisi `services/cycle_count_state.py`, CAS + `status_history[]` SSOT]
  opname (item / mode roll): open → submitted → approved | approved_with_exceptions | rejected;
                             submitted|rejected → open (buka kembali); mode roll: open → approved[_with_exceptions]; open → rejected (batal, PP-18)
  pendaftaran awal (mode=registration): draft → running → pending_approval → approved[_with_exceptions];
                             running → draft (kalah balapan mulai); pending_approval → running; draft|running|pending → rejected
  (status lama "in_progress" di dokumen ini tidak pernah ditulis kode)
  opname RFID = koleksi lain `rfid_verify_sessions` kind=cycle_count: open → completed (+ status_history)
Key Fields:
  id, session_number, warehouse_id, status, status_history[],
  items: [{id, product_id, expected_qty, actual_qty, variance, status}],
  submitted_by, approved_by, created_at

PP-18 (29 Des 2026) — `items` hanya di sesi lama (opname per barang ditutup, A03); yang dilanjutkan per roll memindahkannya ke `items_lama`. `dibatalkan` bool: `rejected`
  oleh penghitungnya sebelum dikirim. `roll_count.di_bengkel` int. Pindaian: `riwayat[]` (hitungan sebelumnya: bin_id, measured_qty, tag, by, at), `live_repair`,
  `bin_id` "" = di luar rak, `adjustment.status` + `dilewati` (keluar sesudah dihitung), `adjustment.tanggal` = tanggal buku selisihnya (hari dihitung, C17).

PP-05 (28 Des 2026) — opname per roll yang rollnya lebih dari 1.000: isinya di koleksi `cycle_count_lines`, satu dokumen per roll
  (`session_id`, `potret`, `jenis` = harap | pindai | dicari | ops, `kunci`, `urut`, `isi`); kepala sesinya menyimpan `roll_count.potret`, `n_harap`, `pt`.
  Dibaca dan ditulis HANYA lewat `services/isi_opname.py` (`muat`, `tambah_pindai`, …). Sesi kecil dan sesi lama tetap menyimpannya di dalam sesinya.

⚠️ Approval generate inventory_movements (cycle_count_adjustment)
⚠️ JANGAN BUAT: stock_count, physical_count, stock_opname
```

### purchase_orders
```
Collection:  purchase_orders
Router:      routers/purchase_orders.py
Schema:      schemas.py → PurchaseOrderCreate, POItemCreate, POReceiveItem
Component:   PurchaseOrderManagement.jsx
Status Lifecycle:
  [waiting_approval →] pending → receiving → completed | partial | cancelled
  (waiting_approval hanya jika total_amount memicu approval_rules; lihat Fase 1B)
Key Fields:
  id, po_number (format: PO-NNNNN), supplier_name, supplier_contact,
  warehouse_id, items: [{product_id, quantity, unit, price, subtotal, received_qty}],
  status, expected_delivery_date, notes, created_by, created_at, total_amount
  # Fase 1B — approval dinamis:
  approval_required bool   required_approval_role string|null
  approval_status enum(not_required|pending|approved)   approval_amount float   approved_by string
  # Depth #3 — guard penyimpangan harga:
  approval_reason string(amount_threshold|price_deviation|amount_threshold+price_deviation|"")
  price_deviation {flagged bool, threshold_pct, max_deviation_pct, items:[{sku,price,ref_price,unit,deviation_pct}]}
  last_received_at string|null   # Depth #3 — timestamp penerimaan (scorecard)
  # Setting terkait: settings.purchasing.price_deviation_approval_percent (default 10.0)
  grir_clearings[]   # PK-28 — kliring sisa GR/IR (lihat "Sisa GR/IR per PO …" di bagian penanda jurnal)

⚠️ Supplier adalah STRING saat ini — belum ada supplier master collection
⚠️ Supplier: gunakan FK `supplier_id` → suppliers.id (Fase 3). `supplier_name`/
   `supplier_npwp`/`supplier_contact` = SNAPSHOT saat PO dibuat (backward compat;
   PO lama tanpa supplier_id tetap valid via string).
⚠️ PO tanpa approval → langsung buat wms_tasks (inbound). PO butuh approval → wms_tasks
   dibuat HANYA setelah /purchase-orders/{id}/approve (role_satisfies dari approval_rules).
   /purchase-orders/{id}/reject → status 'rejected' (tanpa task).
⚠️ Depth 1A — status lifecycle: waiting_approval → pending → receiving → partial → completed
   (dihitung dari Σ received_qty vs quantity ± toleransi via recompute_po_status).
   /purchase-orders/{id}/close → 'closed_short' (tutup kurang; batalkan task terbuka).
⚠️ Depth 1C — keuangan/AP: field amount_paid, returned_amount, outstanding, payment_status
   (unpaid|partial|paid), payments[]. /purchase-orders/{id}/pay → cash_transaction(out,
   ref_type=purchase_order) + update AP. /purchase-orders/payables/summary → AP + aging.
⚠️ JANGAN BUAT: po, pembelian, supplier_orders, procurement
```

### makloons
```
Collection:  makloons          Prefix: mak_
Router:      routers/makloons.py
Schema:      schemas.py → MakloonCreate (PATCH via GenericPatch)
Component:   MakloonsView.jsx + Makloon360Panel.jsx (Pembelian → Master Pembelian → Mitra Makloon)
Scope:       SCOPED (entity_id) — mirror suppliers (bisa dipakai lintas-entitas)
Status:      active | inactive (soft delete via DELETE)
Key Fields:
  id, code, name, npwp, pic_name, phone, email, address, city,
  process_types [tenun|celup|printing|jahit|finishing|...], payment_term_code,
  lead_time_days, entity_id, notes, status, created_by, created_at, updated_at
  supplier_id (KODE Task 6, P-11) — pemasok produk tertaut untuk kode produk barang hasil makloon; jawaban + `tertaut`,
    `pemasok_tertaut` (hanya visibilitas `supplier`) — rincian di bagian `makloons` [M1] di atas.
Endpoints:   GET/POST /makloons · GET/PATCH/DELETE /makloons/{id}
             GET /makloons/{id}/scorecard   (metrik dari makloon_orders)
⚠️ Mitra subkontrak (bukan supplier beli-putus). JANGAN BUAT: subcon, subkontraktor, vendor_makloon
```

### process_recipes
```
Collection:  process_recipes   Prefix: prcp_
Router:      routers/process_recipes.py
Schema:      schemas.py → ProcessRecipeCreate (PATCH via GenericPatch)
Component:   ProcessRecipesView.jsx (Pembelian → Master Pembelian → Resep Proses)
Scope:       SCOPED (entity_id)
Status:      active | inactive
Key Fields:
  id, name, process_type, input_product_id, output_product_id, byproduct_product_id,
  input_unit, yield_factor, waste_pct, byproduct_pct, default_makloon_id,
  default_tariff, aux_cost_default, entity_id, notes, status, created_at, updated_at
Endpoints:   GET/POST /process-recipes · PATCH/DELETE /process-recipes/{id}
             POST /process-recipes/forecast   (hitung expected_output & byproduct)
⚠️ Rumus konversi bahan→output makloon. JANGAN BUAT: bom, recipe, formula, konversi_makloon
```

### makloon_orders
```
Collection:  makloon_orders    Prefix: mko_
Router:      routers/makloon_orders.py
Service:     services/makloon_order_service.py (create/issue/receive/cancel + costing + GL)
Schema:      payload dict (steps[]) — divalidasi di service
Component:   MakloonOrdersView.jsx, MakloonOrderCreateModal.jsx, MakloonOrderDetailPanel.jsx
             (Pembelian → Pesanan Pembelian → tab "Order Makloon"; dibuat via Mode Pengadaan
              "Raw Material & Proses" / "Proses Saja" pada tombol Buat di hub PO)
Scope:       SCOPED (entity_id). Respons list = ARRAY.
Status Lifecycle:
  draft → in_process → partially_received → completed | cancelled
Mode:        process_only (bahan dari stok) | buy_process (spawn PO bahan)
Key Fields:
  id, mko_number, mode, material_product_id, material_qty, material_unit,
  from_warehouse_id, target_warehouse_id, supplier_id, material_price,
  steps: [{process_type, makloon_id, recipe_id, input_product_id, output_product_id,
           byproduct_product_id, yield_factor, waste_pct, byproduct_pct, tariff,
           aux_cost, status, lots[]}],
  forecast {expected_finished_qty, ...}, final_output_name, timeline[],
  entity_id, status, created_by, created_at, updated_at
Endpoints:   GET/POST /makloon-orders · GET /makloon-orders/{id}
             POST /makloon-orders/{id}/issue     (kirim bahan → roll status subcon / WIP)
             POST /makloon-orders/{id}/receive   (terima output + barang sisa + costing/GL)
             POST /makloon-orders/{id}/cancel
GL:          akun WIP 1-1350 (WIP-at-Vendor); vendor bill per-step via vendor_bills.
KODE:        jawaban + `peringatan` (Task 6, P-11/R-17) dan roll hasil langkah terakhir ber-grade non-A pindah varian grade
             (Task 7) — rincian di bagian `makloon_orders` [M3] di atas.
⚠️ JANGAN BUAT: subcon_orders, order_subkontrak, makloon_transactions
```

### suppliers
```
Collection:  suppliers          Prefix: sup_
Router:      routers/suppliers.py
Schema:      schemas.py → SupplierCreate, SupplierPriceListCreate, GenericPatch
Component:   SuppliersView.jsx (Pembelian → Pemasok) + SupplierDetailPanel.jsx
Status:      active | inactive (soft delete via DELETE)
Key Fields:
  id, code (format: SUP-NNNNN), name, npwp, pic_name, phone, email, address,
  city, goods_type (jenis barang), payment_term_code, lead_time_days (Depth #3),
  entity_id, notes, status, created_by, created_at, updated_at
  identitas_bersama string? VP-2 — perusahaan yang sama di buku beberapa PT: id baris pemasok yang utama; identitas & kode singkatnya satu untuk semuanya
    (`kode_produk_service.satukan_identitas`/`lepaskan_identitas`; `POST /suppliers {sama_dengan}`, `PATCH /suppliers/{id} {sama_dengan}`; calonnya `GET /suppliers/kembar`).
  kode_singkat (KODE) — kode pemasok 3 karakter A–Z0–9 di kode produk baru (`KF-WV26000001-L-ABC`); diisi admin.
    Unik PER IDENTITAS (KODE Task 6, P-10/R-15): identitas = `grp:<group_entity_id>` untuk salinan pemasok grup
    (`sup_grp_<tuan>_<mitra>`, satu PT mitra = satu pemasok di semua buku PT), selain itu id baris
    (`kode_produk_service.identitas_pemasok`). Semua salinan satu identitas BERKODE SAMA (mis. `KFB` untuk Kanda Fabric):
    mengisi/mengganti satu → semua ikut (satu `update_many`), salinan baru dari `group_partner_service.sync_group_entity_suppliers`
    mewarisi kode identitasnya, salinan kosong diisi. Keunikan atomik lewat klaim `klaim_kode_pemasok` (lihat di bawah);
    indeks pencarian NON-unik `ix_kode_singkat` (indeks unik lama per baris `uq_kode_singkat` DIBUANG migrasi start
    `kode_singkat_pemasok_grup_2026_12_22` — jalan setiap start, idempoten; jalan pertama dicatat di `migrations`;
    identitas berkode beda-beda / satu kode dipakai beberapa identitas → `ragu`, dicatat, tidak diubah). Identitas lain
    memakai kode itu → 409 berpesan nama pemasok lain. Terkunci 409 `KODE_SUDAH_DIPAKAI` sesudah dipakai satu kode artikel
    — berlaku per identitas (kode salinan mana pun yang sudah dipakai). Baris grup: dari layar Master Pemasok hanya kode
    singkat yang bisa diubah (formulir "Ubah Kode Singkat Pemasok Grup"). Audit PATCH memuat `kode_singkat_salinan_ikut`
    (id salinan yang ikut).
    Daftar berhalaman (`?page=`), GET/PATCH `/suppliers/{id}` memuat `kode_singkat_kunci {terkunci, contoh, alasan}`
    (dihitung; daftar tanpa halaman untuk pemilih tidak) → layar Master Pemasok (KODE Task 3).
    `GET /suppliers?per_identitas=true&pt=<PT>` (KODE Task 6, izin `supplier.view`): pemilih pemasok induk & tautan mitra
    makloon — pemasok PRODUK semua PT yang boleh dibaca akun + salinan pemasok grup PT-PT akun itu sendiri di buku PT mana
    pun, SATU baris per identitas (wakil = salinan di buku `pt`, selain itu id terkecil; `wakil_per_identitas`), urut nama,
    proyeksi `id, name, kode_singkat, status, entity_id, group_entity_id, partner_kind` + `identitas` (dihitung).
    Visibilitas `field_visibility.supplier` (bawaan semua peran kecuali sales): tanpa izin itu `supplier`, `supplier_id`,
    `supplier_name`, `supplier_code`, `kode_singkat` disembunyikan HANYA di data produk/katalog (produk, induk, varian
    beserta isinya; penyaring `?supplier_id=` dibuang hanya di jalur produk & katalog) dan segmen pemasok kode produk
    tersamar `•••`. Dokumen pembelian/keuangan (PO, tagihan, kontrabon, retur pemasok) tetap memuat pemasok.
    KODE Task 6 — kunci `pemasok_mitra`, `pemasok_mitra_id` (peringatan makloon) juga di `field_visibility.KEYS["supplier"]`.
Endpoints:   GET/POST /suppliers · GET/PATCH/DELETE /suppliers/{id}
             # Depth #3 — Supplier Intelligence:
             GET /suppliers/{id}/scorecard       (metrik dari PO + penerimaan + retur)
⚠️ entity_id = default scoped (ent_ksc); supplier bisa dipakai lintas-entitas.
⚠️ JANGAN BUAT: vendor, vendors, pemasok
```

### klaim_kode_pemasok  [KODE Task 6 IMPLEMENTED — klaim kode singkat pemasok per identitas, 22 Des 2026]
```
Collection:  klaim_kode_pemasok     (tanpa endpoint; tanpa prefix tampil — id `kkp_<KODE>`)
Pemilik:     services/kode_produk_service.py (`klaim_kode_pemasok`, `lepas_klaim_kode_pemasok`,
             `siapkan_kode_pemasok` → `rampungkan_kode_pemasok` / `batalkan_kode_pemasok`, `migrasi_kode_pemasok_grup`)
             — dipanggil `routers/suppliers.py` POST/PATCH (sesudah semua validasi, sebelum nomor SUP- / tepat sebelum tulis).
Key Fields:
  _id          string   = kode singkat (huruf besar) — keunikan `_id` = SATU kode SATU identitas pemasok (dua penyisip
                        serentak: hanya satu menang; ditegakkan juga database tiruan uji)
  id           string   `kkp_<KODE>`
  kode         string   kode singkat
  identitas    string   `grp:<group_entity_id>` (salinan pemasok grup) | id baris `suppliers` (pemasok biasa)
  created_at   string
Aturan:      klaim identitas lain → 409 berpesan nama pemasok lain. Dilepas hanya bila tidak ada lagi baris identitas itu yang
             memakai kodenya (ganti kode → klaim lama dilepas; tulisan gagal → klaim baru dilepas). Klaim yatim (proses mati
             di antara klaim dan tulis) → kode itu 409 sampai start berikutnya: migrasi start membuang klaim basi (pemegang
             tidak memakai kodenya, > 600 detik `KLAIM_BASI_DETIK`) dan membuat klaim untuk kode yang dipakai tepat satu
             identitas. Pengganti indeks unik per baris `suppliers.uq_kode_singkat` (dibuang; kini `ix_kode_singkat` non-unik).
⚠️ JANGAN BUAT koleksi klaim kode pemasok kedua (mis. `supplier_code_claims`, `kode_pemasok_klaim`) — pakai koleksi ini.
```

### pindah_pemasok  [VP-2 IMPLEMENTED — nilai sebelum artikel dipindahkan ke kode pendek, 28 Des 2026]
```
Collection:  pindah_pemasok     (tanpa endpoint; hanya `services/varian_pemasok_migrasi.py`)
Key Fields:
  _id, id      string   id artikel (`product_templates`) atau id varian (`products`)
  artikel      string   id artikelnya
  batch        string   satu jalan alat (`vpm_…`)
  A, B         object   dokumen artikel: langkah A (pemasok ke varian) dan B (kode dipendekkan) {at, sebelum, sesudah, selesai, kode}
  sebelum, sesudah, isian   dokumen varian: isian yang ditulis (atau dibuang), nilai sebelum dan sesudahnya
Aturan:      ditulis SEBELUM dokumennya diubah; dihapus sesudah artikelnya dibalik. Bila dihapus sebelum itu, artikelnya tidak bisa dibalik lagi oleh alatnya.
             Penanda keadaannya: `migrations` `_id` `pindah_pemasok_varian` {artikel, at, catatan}, ada hanya selama ada artikel berkode pendek; disamakan setiap
             start server (`varian_pemasok_service.tandai_keadaan`) dan ditulis di log.
```

### supplier_price_lists
```
Collection:  supplier_price_lists   Prefix: spl_
Router:      routers/suppliers.py
Schema:      schemas.py → SupplierPriceListCreate (PATCH via GenericPatch)
Service:     services/supplier_service.py → resolve_price()
Component:   SupplierPriceList.jsx (tab di SupplierDetailPanel)
Status:      active | inactive (soft delete via DELETE)
Key Fields:
  id, supplier_id (FK → suppliers.id), supplier_name (snapshot),
  product_id (FK → products.id), sku, product_name (snapshot),
  price (per unit), unit (UOM; default base_unit produk — ikut UOM engine 1.13),
  min_qty (MOQ), lead_time_days (0=pakai default supplier),
  valid_from, valid_until ("" = open), currency (IDR), entity_id, notes,
  status, created_by, created_at, updated_at
Endpoints:   GET/POST /suppliers/{id}/price-list ·
             PATCH/DELETE /supplier-price-list/{entry_id} ·
             GET /supplier-price-list/resolve?supplier_id=&product_id=&qty=
Dipakai:     auto-isi harga di PO create + PR→PO convert (Depth #3).
⚠️ JANGAN BUAT: price_list, harga, vendor_prices
```

### cash_transactions
```
Collection:  cash_transactions  Prefix: cash_
Router:      routers/cash.py
Index:       uq_id · (ref_type, ref_id, direction) · kn_ref_journal_entry_id & kn_ref_parent_journal (parsial `$gt ""`,
             Kas & Bank 1 — `gl_service.kas_jurnal`)
Schema:      schemas.py → CashTransactionCreate
Component:   CashManagementView.jsx (Pembelian → Pengelolaan Kas)
cash_type:   kas_kecil | kas_besar (buku bank) — jenis BUKU, bukan kepemilikan (kas grup dihapus, E7.4)
direction:   in (masuk) | out (keluar)   ·   status: posted | void
Key Fields:
  id, number (format: CASH-NNNNN), cash_type, direction, amount, category,
  description, entity_id, ref_type, ref_id, txn_date, status, created_by,
  created_at, updated_at
Satu pembuat (PK-20 · SL-11, `02` §1 P5) — kas BARU hanya lahir dari `services/cash_ledger.create_cash` (penjaga
INV-CASH-01 `scripts/guardrails/verify_cash_single_door.py`); nomor hanya dari `cash_ledger.next_cash_number`:
  id                 string  tetap: `cash_` + 24 heksa pertama SHA-1 `ref_type|ref_id|direction|seq` (atau id turunan
                             pemanggil, mis. niat bayar PK-05 / kasus keuangan). Kejadian sesudah kas lama `void` →
                             `seq#2`, `#3`…  Unik: indeks `uq_id` (`indexes.ID_INDEX_COLLECTIONS`).
  ref_type, ref_id   string  WAJIB — dokumen induk. Kas manual: `ref_type="manual"`, `ref_id` = kunci idempotensi
                             permintaan (atau id baru); kas keluar manual dari pengajuan yang disetujui (Kas & Bank 2,
                             C6): `ref_id` = id `cash_out_requests` + `disetujui_oleh(_id)`, `disetujui_pada`,
                             `cash_out_request_number` (pembuat = pengaju). Indeks tidak unik (ref_type, ref_id, direction).
  sidik_kiriman      string  Kas & Bank 2 (C6) — kas manual langsung berkunci: sidik isi kiriman
                             (`cash_out_request_service.sidik_isian`); kiriman ulang kas keluar berkunci sama berisi lain
                             → 409, berisi sama → kas yang sama (bukan pengajuan di sampingnya).
  ai_card_id         string  AG-T5 — id kartu tindakan asisten (kas manual, bayar tagihan pemasok / kontrabon) yang
                             mencatat kas ini; tidak ada = dicatat di layar.
  catat_ajuan_id     string  G3-E1 tinjauan akhir (U-I3) — kas "catat dari mutasi" yang lahir dari Setujui pengajuan:
                             id `ajuan_catat` + `disetujui_oleh(_id)`, `disetujui_pada`. Ulang dari Posting Gagal
                             (`lanjut_dari_kas`) menyelesaikan pengajuan itu sebagai "disetujui" atas nama penyetuju.
  seq                string  pembeda kas searah satu dokumen (id pembayaran landed cost, `out`/`in` antar-PT, langkah
                             kasus, `charge`/`holding` baris mutasi bank); kosong untuk satu kas per dokumen.
  account_id         string  WAJIB — id `bank_accounts` AKTIF milik `entity_id` (dikirim, atau rekening tunggal PT
                             untuk jenis kasnya). Tidak pernah berisi kode akun (dulu refund retur / gaji: kode akun).
  account_code       string  akun kas buku besar jurnalnya (1-1110 kas kecil · 1-1100 bank), dari jenis rekening.
  cash_type                  diturunkan dari rekening (`bank_service.account_cash_type`), bukan dari pemanggil.
  entity_id          string  PT dokumen induk; tidak pernah "all".
  gl_status          string  pending (baru lahir) → posted | failed | not_required (`gl_posted: true` — dijurnal
                             dokumen induk: nota kredit/nota debit/gaji/antar-PT; `parent_journal` = id/rujukan
                             jurnal induk). Jurnal kas gagal → kas TETAP tersimpan `failed` (panel Posting Gagal).
  void_gl_status     string  hasil jurnal pembalik saat kas dibatalkan (batal kas manual, lepas biaya bank,
                             batal titipan) lewat `gl_service.post_durable`.
  Kas lama tanpa rekening / berkode akun di `account_id` TIDAK dimigrasi (paket perbaikan data, H3).
  rekening_ditetapkan object Kas & Bank 3 (temuan tangkapan A, R7) — kas lama tanpa rekening yang diberi `account_id`
                             rekening TUNGGAL jenis kasnya tepat sebelum rekening kedua sejenis aktif karena tindakan
                             pengguna (`bank_service.tetapkan_kas_tanpa_rekening`: dibuat / disetujui / diaktifkan
                             kembali / jenis kas diubah): {id, pada, oleh, oleh_id, alasan}. Tanpa jurnal; nominal,
                             tanggal, status, `account_code` tetap. Tidak pernah ditulis saat aplikasi menyala (pengisian
                             jenis kas dari riwayat `backfill_cash_type` tidak menetapkan). PT mode akun per rekening: kas
                             yang pembaliknya akan dialihkan ke sub-akun (sebelum PT menyala / tanpa jurnal) tidak
                             ditetapkan (jawaban `kas_lama_tertinggal`). ≥ 2 rekening + kas tanpa rekening = saldo belum
                             pasti → opname & isi ulang jenis itu 409 (`pesan_saldo_belum_pasti`). Saringan kas tanpa
                             rekening satu ejaan: `bank_service.saring_kas_tanpa_rekening` / `TANPA_REKENING`.
                             G4-B T4 (B5) — keadaan ambigu itu ditetapkan Finance ke rekening PILIHAN lewat layar
                             penetapan (`bank_service.tetapkan_kas_lama_pilihan`, `POST /bank-accounts/kas-lama/tetapkan`,
                             `cash.configure`): bentuk jejak sama, `alasan` "Ditetapkan lewat layar penetapan kas lama ke
                             …"; audit `kas_lama_rekening_ditetapkan` ber-`pilihan: true`. Kas pra-penanda PT ber-akun per
                             rekening tetap tidak ditetapkan (butuh jurnal pindah akun — ditahan H4).
  counterparty_name  string  PM-T3 — kas kwitansi: nama pelanggan (bahan skor nama rekonsiliasi); `reference_no` =
                             nomor referensi kwitansi; `description` memuat nomor referensi dan kode bayar pesanan
                             yang dialokasi ("Penerimaan AR-… — {pelanggan} · Ref … · Kode KN-…").
  bukti_kas_id       string  G5-C (BK-1) — id `cash_vouchers` aktif yang memuat kas ini (PEMILIK:
                             `services/cash_voucher_service.py`); `bukti_kas_number` = nomornya; `bukti_kas_klaim_pada`
                             = selama bukti dibuat. Kosong = belum berbukti.
Rekonsiliasi bank (PK-21, satu pemilik — `02` D1):
  reconciled_amount  float   PEMILIK: hanya services/bank_recon_service.py (`_link`, `_unlink`, titipan,
                             biaya bank). = Σ allocations[].amount baris bank_statement_lines `matched` yang
                             menunjuk transaksi ini + `amount` bila ia kas titipan baris `holding`.
  reconciled         bool    TURUNAN = reconciled_amount ≥ amount − 0,01 (dan > 0). Tidak pernah ditulis
                             sendirian; pembaca memakai `txn_reconciled()` (tanda manual lama tidak dipercaya).
  matched_line_ids[] string  TURUNAN = id baris yang masuk hitungan di atas (matched_line_id bila tepat satu).
  reconciled_at      string  kosong bila tidak penuh.
  Pembangun ulang: `bank_recon_service.rebuild_reconciled(txn_id)` (skrip perbaikan/uji). Invarian: INV-BNK-02.
  Batal kas ditahan hanya bila reconciled_amount > 0 (cash.py, vendor_bills.py, marketing_cost_service.py).
Endpoints:   GET /cash-transactions · GET /cash-transactions/summary ·
             POST /cash-transactions · POST /cash-transactions/{id}/void ·
             POST /cash-transactions/{id}/reconcile → 410 (PK-21)
Invarian:    saldo = Σ(amount where direction=in) − Σ(amount where direction=out)
             untuk status≠void.
⚠️ JANGAN BUAT: kas, petty_cash, cash
```

### purchase_returns
```
Collection:  purchase_returns  Prefix: pret_
Router:      routers/purchase_returns.py · Service: services/purchase_return_service.py
Schema:      schemas.py → PurchaseReturnCreate, PurchaseReturnItem, PurchaseReturnDecision
Component:   PurchaseReturns.jsx (Pembelian → Retur Beli)
Status:      draft → pending_approval → approved | rejected
Key Fields:
  id, number (PRET-NNNNN), supplier_id, supplier_name, po_id, po_number,
  warehouse_id, warehouse_name, entity_id, items[{product_id, sku, product_name,
  quantity, unit, price, subtotal, reason, condition, harga_ketik, produk_po, qty_belum_ditagih,
  nilai_belum_ditagih}], total_amount, ppn_rate, ppn_amount, grand_total, nilai_belum_ditagih, belum_ditagih,
  tagihan_dasar[] (PP-12: nilai dari tagihannya, atau PO bila belum ditagih; `services/nilai_retur_beli.py`), harga_belum_diisi, barang_termasuk_ppn, reason,
  status, debit_note_number (DN-NNNNN saat approved), stock_adjusted,
  ap_basis (gr_ir|hutang|kas — PK-28: akun yang didebit jurnal retur),
  created_by, approved_by, rejected_by, ...
Endpoints:   GET/POST /purchase-returns · GET /purchase-returns/{id} ·
             POST /{id}/submit · /{id}/price (harga yang belum diketahui) · /{id}/approve (`nilai_dilihat`; nilainya sudah lain = 409 `angka_berubah`) · /{id}/reject
Efek approve: KURANGI inventory_rolls available (FIFO, status→returned_supplier),
             movement return_out, terbitkan Nota Debit, KURANGI AP (PO.returned_amount).
PK-27:       (IV-06) nilai buku roll yang keluar, potret ditulis SEKALI bersama `stock_adjusted: true` (`02` D3):
             `book_value` = Σ (panjang diretur × biaya roll) dalam sen → rupiah 2 desimal;
             `book_value_rolls[{roll_id, qty, unit_cost, value}]`; sesudah jurnal: `book_value_diff` (nilai buku −
             nilai nota tanpa PPN) dan `book_value_posted` (selisih nol, atau jurnal memuat baris
             `retur.selisih_retur_beli`). Jurnal: Cr persediaan = nilai buku + baris selisih bila kunci
             `retur.selisih_retur_beli` terpetakan untuk PT; belum terpetakan / retur lama tanpa `book_value` =
             jurnal lama (Cr persediaan = nilai nota tanpa PPN).
⚠️ JANGAN BUAT: retur_beli, debit_notes, po_returns, vendor_returns
```

### purchase_requisitions
```
Collection:  purchase_requisitions  Prefix: pr_
Router:      routers/purchase_requisitions.py · Service: services/purchase_requisition_service.py
Schema:      schemas.py → PurchaseRequisitionCreate, PurchaseRequisitionItem,
             PurchaseRequisitionDecision, PurchaseRequisitionConvert, SpecialOrderToPR
Component:   PurchaseRequisitions.jsx, ReorderSuggestions.jsx (Pembelian)
Status:      draft → pending_approval → approved → converted | rejected | cancelled
Key Fields:
  id, number (PR-NNNNN), entity_id, warehouse_id, warehouse_name,
  items[{product_id (opsional), sku, product_name, description, quantity, unit,
  est_price, subtotal, note, base_unit, quantity_base, uom_trail{...} ← FASE B/D-07}],
  total_est_amount,
  source (manual|reorder|special_order|**so_repeat** ← PS-21 repeat/restock dari SO),
  source_ref_id, preferred_supplier_id, preferred_supplier_name, reason,
  needed_by_date, status, approval_required, required_approval_role, approval_status,
  po_id, po_number (saat converted), created_by, approved_by, rejected_by, ...
Endpoints:   GET/POST /purchase-requisitions · GET /purchase-requisitions/{id} ·
             GET /purchase-requisitions/reorder-suggestions ·
             POST /{id}/submit · /{id}/approve · /{id}/reject · /{id}/cancel ·
             POST /realize-many · POST /special-orders/{id}/create-pr (jembatan OD)
             POST /sales-orders/{id}/repeat-restock (PS-21 — 1 klik SO → PR + notifikasi MD) ·
             GET  /sales-orders/{id}/restock-state (kandidat restock + pendingan + PR terkait)
             Service PS-21: services/restock_service.py · Component: features/orders/RestockPanel.jsx
Depth #2a:   PR → approval (matriks 'purchase_requisition') → konversi ke PO (catalog only)
Depth #2b:   reorder-suggestions berbasis products.reorder_point/reorder_qty + on_order (anti double-order)
Depth #2c:   jembatan Special Order → PR (item non-katalog) + on_order/ATP (status_board)
⚠️ JANGAN BUAT: requisitions, pr_list, permintaan_pembelian, material_requests
```

### vendor_bills  [Fase 5.2 P0-2 IMPLEMENTED — Vendor Bill + 3-Way Matching]
```
Collection:  vendor_bills      Prefix: vbill_
Router:      routers/vendor_bills.py · Service: services/vendor_bill_service.py
Schema:      schemas.py → VendorBillCreate, VendorBillItemInput,
             VendorBillPaymentCreate, VendorBillDecision
Component:   VendorBillsView.jsx (Pembelian → Tagihan Supplier) +
             VendorBillCreateModal.jsx + VendorBillDetailPanel.jsx
Status:      draft → pending_approval → posted → paid (+ cancelled)
Key Fields:
  id, bill_number (VB-NNNNN), supplier_invoice_no (dedupe per supplier),
  nomor_kunci (PP-12: nomor tanpa spasi, tanda baca, dan huruf kecil; unik per PT + pemasok),
  po_id (PO pertama), po_ids[] (PP-12: satu faktur beberapa PO), po_number, supplier_id, supplier_name, supplier_npwp,
  warehouse_id, warehouse_name, entity_id (= PT PO-nya), bill_date, due_date,
  tanggal_buku (PP-12: biaya dan kampanye = bill_date; yang lain kosong = hari dibukukan),
  match_mode (selalu received; "ordered" hanya di tagihan lama),
  items[{product_id, po_id, sku, product_name, unit, quantity (satuan faktur), po_unit, billed_qty (satuan PO),
    price, po_price, discount_percent, discount_amount, subtotal, line_total,
    ordered_qty, received_qty, already_billed_qty, remaining_qty,
    match{qty_status, price_status, price_variance_pct, messages[]}}],
  total_amount (GROSS Σ subtotal), items_discount_total, order_discount_percent,
  order_discount_amount, discount_total, net_subtotal, dpp, ppn_rate, ppn_mode,
  is_pkp, ppn_amount, ppn_hitungan, grand_total, tax_mode, attachments[] (semua jenis tagihan),
  match_status (matched|warning|blocked), match_exceptions[], match_notes[], within_tolerance,
  approval_required, required_approval_role, approval_status, approved_by,
  amount_paid, outstanding, payment_status (unpaid|partial|paid), payments[],
  grir_amount, price_variance_amount, price_variance_posted   # PK-28 — nilai GR/IR & selisih harga terhadap PO
  ppn_di_barang (PP-12, PO lama termasuk PPN: bagian `grir_amount` yang PPN)
  grir_per_po[{po_id, grir_amount, net_amount, price_variance_amount, ppn_di_barang}]   # PP-12 — faktur beberapa PO; uang per PO dibaca `isi_tagihan.bagi_per_po`
  timeline[], created_by, created_by_id, created_at, updated_at
Endpoints:   GET/POST /vendor-bills · GET /vendor-bills/{id} ·
             GET /vendor-bills/payables/summary ·
             GET /purchase-orders/{id}/billing-context ·
             POST /vendor-bills/{id}/submit · /{id}/approve · /{id}/reject ·
             POST /vendor-bills/{id}/pay · /{id}/cancel
             POST/GET/DELETE /vendor-bills/{id}/attachments[/{att_id}]
Isi:         diperiksa `services/isi_tagihan.py` dan lahir lewat `isi_tagihan.lahirkan`, dari cara mencatat yang mana pun
             (INV-ISI-TAGIHAN-01). Isian dari PO disusun `services/tagihan_po_service.py`.
3-Way Match: faktur ↔ PO ↔ barang diterima, sesudah diskon dan sebelum PPN. Beda ≤ contra_bon.value_tolerance_rupiah
             diabaikan; ≤ bill_price_tolerance_percent dan ≤ purchasing.bill_diff_max_rupiah = beda kecil, dicatat (matched);
             selain itu warning (disetujui orang lain). blocked = melebihi barang yang diterima (tetap draf).
             matched = langsung menjadi hutang, satu orang, tanpa batas nilai (C12).
Efek post:   AP berbasis bill. sync_po_billing() update PO.billed_total/unbilled_total.
Pay:         cash_transaction(out, ref_type=vendor_bill) + update AP bill.
⚠️ JANGAN BUAT: bills, tagihan, vendor_invoice, ap_bills, supplier_bills, vendor_invoices
```

### landed_cost_vouchers  [Fase 5.4 P0-5 IMPLEMENTED — Landed Cost → alokasi HPP roll]
```
Collection:  landed_cost_vouchers   Prefix: lcv_
Router:      routers/landed_cost.py · Service: services/landed_cost_service.py
Schema:      schemas.py → LandedCostCreate, LandedCostLineInput,
             LandedCostPaymentCreate, LandedCostDecision
Component:   LandedCostView.jsx (Pembelian → Landed Cost) +
             LandedCostCreateModal.jsx + LandedCostDetailPanel.jsx
Status:      draft → pending_approval → applied → paid (+ cancelled)
Key Fields:
  id, voucher_number (LCV-NNNNN), provider_name, supplier_invoice_no (dedupe),
  po_ids[], po_numbers[], entity_id,
  basis (value|quantity), effective_basis,
  cost_lines[{category(freight|duty|insurance|handling|other), description, amount}],
  total_cost, voucher_date, due_date, target_roll_count,
  allocation_preview[{… , treatment}], allocations[{roll_id, roll_no, product_id, length, weight,
    base_unit_cost, current_unit_cost, alloc_amount, per_unit, new_unit_cost,
    treatment, capitalized_amount}],
  capitalization{inventory_amount, wip_amount, expensed_amount, expensed_to, computed_at},
  approval_required(true), required_approval_role(manager), approval_status,
  approved_by, approved_at, applied_at,
  amount_paid, payment_status (n/a|unpaid|partial|paid), payments[],
  timeline[], created_by, created_by_id, created_at, updated_at
Endpoints:   GET/POST /landed-costs · GET /landed-costs/{id} ·
             GET /landed-costs/payables/summary ·
             GET /purchase-orders/{id}/landed-cost-context ·
             POST /landed-costs/{id}/submit · /{id}/approve · /{id}/reject ·
             POST /landed-costs/{id}/pay · /{id}/cancel
Alokasi:     biaya total dibagi ke roll (acquired.ref_id ∈ po_ids). Basis value =
             base_unit_cost × length; quantity = length. Fallback value→quantity bila
             Σbobot=0; lalu bagi rata. Σalloc == total_cost (sisa pembulatan ke roll akhir).
Efek apply:  HANYA saat APPROVE (manager+, SoD pembuat≠approver, idempotent via status).
             roll.unit_cost += per_unit (additive); roll.landed_cost_total += alloc;
             roll.landed_cost_refs += voucher_number.
PK-26:       (IV-01, K-05) golongan roll saat disetujui → `allocations[].treatment`:
             `persediaan` (status lain) · `wip` (`subcon`) · `keluar` (`in_transit_sales`, `delivered`,
             `returned_supplier`, `in_transit_intercompany`). `allocations[].capitalized_amount` = kenaikan nilai
             roll itu (sisa × per_unit dalam sen; 0 untuk `keluar`). `capitalization` (wajib saat `applied`,
             ditulis bersama status, tidak dihitung ulang — 02 D3): `inventory_amount` (Dr persediaan),
             `wip_amount` (Dr WIP makloon), `expensed_amount` (sisa = roll keluar + bagian roll yang sudah susut +
             pembulatan; Dr HPP bila `expensed_to="hpp"`, Dr `pembelian.landed_cost` bila `varians` — pengaturan
             `inventory.landed_cost_porsi_terjual` PT voucher); jumlah ketiganya = `allocated_total` = Cr hutang.
             `allocation_preview[].treatment` hanya tampilan (dihitung saat dibuat). Voucher lama tanpa
             `capitalization`: jurnal & ulang posting seperti dulu (seluruhnya Dr persediaan). Tanpa migrasi.
Pay:         cash_transaction(out, ref_type=landed_cost) (opsional, setelah applied).
⚠️ JANGAN BUAT: landed_costs, import_costs, freight_vouchers, biaya_impor, hpp_adjustments
```

### tax_invoices_in  [Fase 5.5 P0-3 IMPLEMENTED — Faktur Pajak Masukan / Input VAT]
```
Collection:  tax_invoices_in   Prefix: fpm_   (No. internal FPM-NNNNN)
Router:      routers/input_tax.py · Service: services/input_tax_service.py
Schema:      schemas.py → InputTaxInvoiceCreate, InputTaxInvoiceCancel
Component:   InputTaxView.jsx (Pembelian → Faktur Pajak Masukan) + InputTaxCreateModal.jsx
Status:      recorded → cancelled
Sumber:      Vendor Bill (status posted|paid, ppn_amount>0). DPP/PPN/supplier disalin dari bill.
Key Fields:
  id, number (FPM-NNNNN), nsfp (NSFP supplier), nsfp_digits (dedupe key), kode_transaksi,
  status (recorded|cancelled), faktur_date, period (YYYY-MM),
  vendor_bill_id, bill_number, supplier_invoice_no, po_id, po_number,
  supplier_id, supplier_name, supplier_npwp, entity_id,
  dpp, ppn_rate, ppn_mode, ppn_amount, grand_total,
  notes, timeline[], cancel_reason, cancelled_by, cancelled_at,
  created_by, created_by_id, created_at, updated_at,
  active_key (PK-40: hanya status=recorded — `vb:{vendor_bill_id}` / `ic:{interco_pair_id}`), nsfp_key (= nsfp_digits)
Dedupe:      NSFP (digit-only) unik di antara faktur status=recorded → 409 bila ganda.
             1 Vendor Bill → max 1 faktur masukan aktif (vendor_bills.input_faktur_status).
             PK-40: dijamin indeks unik wajib `uq_fpm_active`, `uq_fpm_nsfp` (`kunci_aktif_masukan`); indeks biasa
             (entity_id, faktur_date) untuk rekap per masa.
Endpoints:   GET/POST /input-tax-invoices · GET /input-tax-invoices/{id} ·
             GET /input-tax-invoices/eligible-bills · POST /input-tax-invoices/{id}/cancel ·
             GET /tax/vat-summary?period=YYYY-MM (Rekap PPN Masukan vs Keluaran)
Rekap PPN:   /tax/vat-summary → keluaran (tax_invoices aktif: bukan batal & belum diganti) vs masukan
             (tax_invoices_in, status=recorded) per period; net = keluaran−masukan →
             >0 kurang_bayar (setor), <0 lebih_bayar (kredit), =0 nihil.
             PK-40: masa = periode WIB `faktur_date` (saringan di kueri, tanpa batas 5.000 baris); keluaran/masukan
             memuat `gl_ppn` (mutasi akun PPN keluaran/masukan buku besar masa itu) + `selisih` (rekap − buku besar).
Efek:        create → vendor_bills.input_faktur_id/number/status='recorded'/nsfp.
             cancel → unset flag bill (eligible lagi), NSFP bisa dipakai ulang.
⚠️ JANGAN BUAT: faktur_masukan, input_vat, ppn_masukan, vat_in, purchase_tax_invoices
```

### rfqs  [Fase 6.1 P1 IMPLEMENTED — RFQ / Quotation (sourcing)]
```
Collection:  rfqs   Prefix: rfq_   (No. RFQ-NNNNN)
Router:      routers/rfq.py · Service: services/rfq_service.py
Schema:      schemas.py → RFQCreate, RFQItemInput, RFQQuoteSubmit, RFQQuoteLine, RFQAward, RFQLineAward, RFQDecision
Component:   RFQView.jsx (Pembelian → RFQ / Quotation) + RFQCreateModal.jsx + RFQDetailPanel.jsx
Status:      draft → open → awarded | cancelled
Sumber:      PR approved (tarik item) | manual (pilih produk). Undang N supplier.
Key Fields:
  id, rfq_number (RFQ-NNNNN), title, entity_id, source ("manual"|"pr"), pr_id, pr_number,
  warehouse_id, warehouse_name, status, needed_by_date, due_date, notes,
  items[] { line_id, product_id, sku, product_name, quantity, unit, note },
  suppliers[] { supplier_id, supplier_name, quote_status ("pending"|"quoted"), quoted_at,
                valid_until, lead_time_days, note, lines[]{line_id,price,available,note}, total },
  award { mode ("full"|"line"), full_supplier_id, line_awards[]{line_id,supplier_id,price},
          po_ids[], po_numbers[], awarded_by, awarded_at },
  timeline[], created_by, created_by_id, created_at, updated_at
Endpoints:   GET/POST /rfqs · GET /rfqs/{id} · GET /rfqs/{id}/compare ·
             POST /rfqs/{id}/send · POST /rfqs/{id}/quote · POST /rfqs/{id}/award ·
             POST /rfqs/{id}/cancel
Compare:     matriks item×supplier + lowest_per_line + total/supplier + recommended_full +
             recommended_line_awards (harga termurah per baris).
Award:       FULL (1 supplier → 1 PO) | LINE (split → 1 PO per supplier). Reuse pricing P0-1
             (compute_order_pricing) + approval threshold + inbound tasks. PO.source_rfq_id/number.
             Upsert supplier_price_lists dari harga pemenang (source=rfq_award, min_qty=0).
             Bila pr_id → PR.status='converted', po_id=PO pertama.
⚠️ JANGAN BUAT: quotations, tenders, bid_requests, penawaran, request_for_quote
```

### document_templates
```
Collection:  document_templates
Router:      routers/documents.py
Schema:      schemas.py → TemplatePayload
Component:   DocumentsView.jsx, AdminView.jsx (tab Templates)
document_type: surat_jalan | invoice
Key Fields:
  id, document_type, name, header, footer, columns, logo_url,
  paper_size, orientation, margin_mm, signature_left, signature_right,
  section_order, status, created_by, created_at

⚠️ JANGAN BUAT: templates, print_templates, doc_config
```

### generated_documents
```
Collection:  generated_documents
Router:      routers/documents.py
Schema:      schemas.py → DocumentGenerate
Key Fields:
  id, document_type, source_id (order_id atau po_id),
  html_content, generated_by, generated_at

⚠️ Dokumen disimpan sebagai HTML string untuk print
```

### permission_settings
```
Collection:  permission_settings
Router:      routers/admin.py
Schema:      schemas.py → PermissionUpdate
Component:   AdminView.jsx (tab Permissions)
Struktur:    {id: "default", matrix: {role: {module: [actions]}}}
Field lain:  hidden_views {role: [nav id]}, cross_entity {role: bool},
             assignable_roles {<id peran pengelola>: [<id peran>]} — PR-T1: peran yang akunnya boleh dikelola
             pemegang peran pengelola (buat/ubah/reset sandi/nonaktifkan/cabut sesi). Tanpa kunci = tidak boleh
             mengelola akun siapa pun. `admin` tidak pernah disimpan sebagai isi; Admin selalu boleh semua.
             Hanya Admin yang mengubahnya (`PATCH /api/access/roles/{rid}` field `assignable_roles`).
             defaults_applied {role: {resource: [actions]}} — aksi bawaan yang sudah pernah ditambahkan
             `sync_permission_modules` (pencabutan Admin tidak dihidupkan lagi).
             migrations_applied [id] — PR-T9: id butir `bootstrap.PERMISSION_MIGRATIONS` (cabut/atur ulang izin
             SEKALI-JALAN) yang sudah dijalankan; butir yang id-nya ada tidak dijalankan lagi. Tidak ada field =
             belum dicatat → garis dasar `ensure_permission_ledger` mencatat semua butir lama tanpa mengubah matrix.
             role_traits {<id peran>: {data_scope?, home_view?, kategori_kerja?, notify_like?}} — PR-T4: sifat peran
             (bawaan & kustom) yang DISIMPAN Admin di Peran & Hak Akses › Sifat peran. `data_scope` ∈ milik_sendiri ·
             tim · semua; `home_view` ∈ `role_registry.HOME_CHOICES`; `kategori_kerja` ∈ "" · sales · sopir ·
             desainer · gudang · pengawas; `notify_like` = daftar id peran bawaan. Kunci yang tidak ada = nilai
             turunan (peran bawaan → bawaan sistem; kustom → efektif peran dasarnya). Diterapkan ke registry oleh
             `role_registry.apply_traits` (`custom_role_service.sync_registry`). Migrasi sekali `prt4:sifat-peran`
             (peran kustom tanpa peran dasar yang hanya memegang `design_request.view` → `data_scope: milik_sendiri`)
             dan `prt4:izin-kpi-sales` (`order.view_sales_kpi` untuk peran yang dulu melihat KPI sales lain lewat nama).

⚠️ Hanya ADA 1 document dengan id="default"
⚠️ Izin peran bawaan TIDAK lagi ditimpa saat start (PR-T9); bawaan tunggal = permissions_config.DEFAULT_PERMISSIONS
⚠️ KF-T1 — penanda migrasi sekali-jalan `system_settings{scope:"__migrations__"}.kft1_izin_pengaturan`: peran
   kustom ber-base_role manager menerima rnd.manage, inventory.configure, goods_receipt.configure, makloon.configure
   (pengganti jalur nama peran `roles=("manager",)` di Pusat Pengaturan). Pencabutan Admin sesudahnya bertahan.
```

### custom_roles
```
Collection:  custom_roles
Router:      routers/access_roles.py
Service:     services/custom_role_service.py
Component:   RoleAccessPanel.jsx / RoleEditorDrawer.jsx (tab Peran & Hak Akses)
Key Fields:
  id (cr_*), label, description, base_role, levels {module: level}, created_at, updated_at,
  pending_defaults {resource: [actions]} — PR-T9: izin BARU peran dasar yang belum diikuti peran ini karena
    modulnya pernah diubah; diikuti lewat `POST /api/access/roles/{rid}/follow-base`
Izin efektif peran kustom ada di permission_settings.matrix[id], bukan di dokumen ini.
⚠️ Fallback: DEFAULT_PERMISSIONS dari permissions_config.py
```

### audit_logs
```
Collection:  audit_logs
Router:      routers/audit.py (read-only list)
Ditulis:     dependencies.py → audit() helper
Component:   AdminView.jsx (tab Audit)
Key Fields:
  id, actor (user name), role, action, entity_type, entity_id,
  before, after, reason, timestamp
  KODE Task 6/7 — action `roll_varian_grade` (satu per roll pindah varian grade); `roll_grade_changed` + `product_id_after`,
  `sku_after`; `supplier_updated` + `kode_singkat_salinan_ikut` (salinan pemasok grup yang ikut); `makloon_updated` + `before`.
  KODE Task 8 — action `rfid_tags_replaced` (entity `rfid_print_job`, SATU per job ganti tag massal / kode berubah / cetak
  ulang teks: `job_number, reason_code, source, count, rolls[{roll_id, roll_no, old_epc, new_epc}], ditolak[{roll_id,
  roll_no, code}]` + `with_job` / `channel`). Tidak lagi dihasilkan: `roll_label_text_reprint`, `rfid_print_job_created`
  ber-`kind text_reprint reason_code kode_berubah`.

⚠️ APPEND-ONLY — tidak pernah update atau delete
⚠️ Gunakan audit() helper dari dependencies.py, BUKAN insert langsung
```

### user_onboarding
```
Collection:  user_onboarding
Router:      tidak ada lagi (ditutup PP-02; layarnya sudah lama tidak ada). Isi lama hanya dibaca saat masuk (`routers/auth.py`)
Key Fields:
  id (= user_id), tasks: [{id, title, completed, completed_at}]

⚠️ Satu document per user
```

---

<!-- Discovery module (koleksi discovery_sessions/answers/attachments) dihapus 2026-06-17 — fitur assessment online-form. -->



---

## 🚨 FORBIDDEN — NAMA YANG PERNAH MENYEBABKAN DUPLIKAT

Jangan pernah buat collection atau schema dengan nama berikut
(karena sudah ada atau sudah pernah jadi sumber duplikat):

```
❌ items           → gunakan products
❌ goods           → gunakan products
❌ materials       → gunakan products
❌ accessories     → gunakan products
❌ kain            → gunakan products
❌ stock           → gunakan inventory_balances
❌ stok            → gunakan inventory_balances
❌ stock_levels    → gunakan inventory_balances
❌ orders          → gunakan sales_orders
❌ customer_orders → gunakan sales_orders
❌ penjualan       → gunakan sales_orders
❌ inbound_tasks   → gunakan wms_tasks (flow_type=inbound)
❌ outbound_tasks  → gunakan wms_tasks (flow_type=outbound)
❌ receiving_tasks → gunakan wms_tasks (flow_type=inbound)
❌ transfers       → gunakan warehouse_transfers
❌ stock_transfer  → gunakan warehouse_transfers
❌ po              → gunakan purchase_orders
❌ pembelian       → gunakan purchase_orders
❌ bills           → gunakan invoices
❌ tagihan         → gunakan invoices
❌ templates       → gunakan document_templates
❌ staff           → gunakan users
❌ operator        → gunakan users
❌ gudang          → gunakan warehouses
❌ depot           → gunakan warehouses
```

---

## 📐 BASE SCHEMA TEMPLATE

Setiap document baru WAJIB punya field-field ini:
```python
{
    "id":           new_id("prefix"),   # dari core_utils.new_id()
    "created_at":   now_iso(),           # dari core_utils.now_iso()
    "updated_at":   now_iso(),
    "created_by":   user["id"],          # dari token auth
    "created_by_name": user["name"],    # snapshot
    # ... business fields
}
```

Prefix ID yang sudah digunakan:
```
user_   → users
sess_   → sessions
prod_   → products
cust_   → customers
wh_     → warehouses
uom_    → uoms
so_     → sales_orders
bal_    → inventory_balances
roll_   → inventory_rolls            [Fase 0.5 IMPLEMENTED]
mov_    → inventory_movements
wms_    → wms_tasks
trf_    → warehouse_transfers
cc_     → cycle_count_sessions
po_     → purchase_orders
tmpl_   → document_templates
doc_    → generated_documents
inv_    → invoices
audit_  → audit_logs
addr_   → customer addresses (embedded)
ent_    → business_entities         [Fase 0 IMPLEMENTED]
ntf_    → notifications             [Fase 0 IMPLEMENTED]
set_    → system_settings           [Fase 1A IMPLEMENTED]
pterm_  → payment_terms             [Fase 1A IMPLEMENTED]
pmeth_  → payment_methods           [PM-T1]
bac_    → bank_account_changes      [PM-T1]
ccp_    → customer_credit_profiles  [CR-T1]
cpr_    → credit_profile_requests   [CR-T1]
cmpr_   → commission_period_rules   [KA-6]
cmsb_   → commission_carry_balances [BTP-5]
cgr_    → credit_gate_rejections    [CR-T3]
aiact_  → ai_action_proposals       [AG-T1]
pyc_    → payment_codes             [PM-T2]
bgh_    → budget_history            [PK-39]
aprule_ → approval_rules            [Fase 1A IMPLEMENTED]
```
> Prefix PLANNED (lihat bagian PLANNED ENTITIES): `pra_` price_approvals (= "special price"),
> `sord_` special_orders, `bank_` bank_accounts, `cpl_` customer_price_lists, `sret_` sales_returns, `fkt_` tax_invoices.

---

## 🆕 PLANNED ENTITIES (IA KN_14 — belum diimplementasi)

> **Sumber:** `KN_14_INFORMATION_ARCHITECTURE.md`. Entitas berikut **direncanakan**
> per fase roadmap. Didaftarkan di sini lebih dulu (Navigation-First + SSOT) agar
> tidak terjadi duplikat/drift saat coding. Status: **[PLANNED]** — belum ada di DB/kode.
> Saat diimplementasi: pindahkan ke bagian DETAIL di atas + daftarkan ke `verify_contract.py`.

### Lapis Fundamental — Multi-Entity  (✅ IMPLEMENTED Fase 0)
```
Collection: business_entities            Prefix: ent_    Fase 0  [IMPLEMENTED]
  id, legal_name, short_name, type(PT|CV), npwp, address, city,
  default_tax_mode(ppn|non_ppn), doc_prefix, logo_url, status, created_at, updated_at
  is_group            bool    PT induk grup: tidak ikut dijumlahkan sebagai baris konsolidasi / pilihan PT tutup buku
  ownership_pct       float   KP-T1 (K-10) — persen kepemilikan grup atas PT, > 0 dan ≤ 100 (2 desimal), bawaan 100.
                              Belum dibaca hitungan (PK-31). Diisi untuk data lama: scripts/migrate_kpt1_profil_pt.py
  tax_status_history  list    KP-T1 — riwayat ubah status PKP (hanya ditambah):
                              {from, to, effective_date YYYY-MM-DD, reason, by, by_id, at[, scheduled_at]}
  tax_status_pending  obj?    KP-T1 — perubahan status PKP bertanggal berlaku maju:
                              {to, effective_date, reason, by, by_id, at}; diterapkan job `entity_tax_status_due`
  provisioning        obj?    KP-T2 — langkah penyiapan awal yang sudah berhasil:
                              {coa: bool, config_layer: bool, group_partners: bool, at: iso}. Ditulis saat PT dibuat
                              (bagan akun bersama dipastikan SEBELUM PT disimpan → {coa: true, …}) dan oleh
                              POST /api/entities/{id}/provisioning/retry (izin entity.update; tiap langkah aman diulang).
                              Hanya catatan: butir kesiapan "Penyiapan awal" dihitung dari DATA (gl_accounts bersama > 0
                              + system_settings{scope: id}), jadi PT lama tanpa field ini tetap terbaca. Tanpa migrasi.
  print_name          str?    KP-T6 — nama yang dicetak di kop surat bila berbeda dari nama legal; kosong = legal_name.
                              Nama legal tetap dipakai faktur pajak & dokumen hukum.
  tagline             str?    KP-T6 — slogan di bawah nama pada kop surat
  website             str?    KP-T6 — situs web di kop surat
                              (phone, email, npwp, address + city juga dibaca kop: Profil PT = satu sumber identitas kop,
                              `pdf_service.get_branding`; dulu teks terpisah di document_branding)
  kode_produk         str?    KODE (kode produk baru §5.1) — kode PT 2 huruf A–Z di kode artikel `KF-WV26000001-L-ABC`
                              (KF Kanda Fabric, ST Sukacita, CS Cipta Sandang; isi awal migrasi start
                              `kode_produk_master_2026_12_22`). Unik (indeks parsial `uq_kode_produk`); PATCH /entities
                              (izin entity.update); terkunci 409 `KODE_SUDAH_DIPAKAI` sesudah dipakai satu kode artikel.
                              GET/PATCH `/entities/{id}` memuat `kode_produk_kunci {terkunci, contoh, alasan}` (dihitung)
                              → bagian "Kode produk" Profil PT non-aktif + alasan (KODE Task 3).
  ⚠️ default_tax_mode TETAP nilai yang dibaca mesin (K-08); diubah HANYA lewat POST /api/entities/{id}/tax-status
     (PATCH ditolak 400). Tanpa indeks baru.
  ⚠️ KP-T1 — TIDAK DIPAKAI LAGI (tidak dibaca, ditulis, atau dikirim; field lama di dokumen tidak dihapus):
     numbering_scheme (→ tabel Penomoran Dokumen, KP-T5) · incentive_payer (→ commission.*) ·
     coa_template (→ bagan akun bersama gl_service.seed_default_coa) · parent_entity_id (→ is_group + ownership_pct) ·
     fiscal_year_start (→ registry finance.fiscal_year_end_month, lapisan PT) ·
     currency (→ registry finance.base_currency, lapisan PT; jawaban API `currency` = nilai registry)
⚠️ entity_id (FK) ditambahkan ke koleksi TRANSAKSI (scoped): sales_orders, invoices,
   tax_invoices, purchase_orders, cash_transactions, journal_entries, bank_accounts,
   tax_records, fiscal_periods, price_approvals, sales_returns, special_orders.
   Master SHARED (products, warehouses, uoms, document_templates) TIDAK wajib entity_id.
   customers & suppliers = default scoped (opsi shared). JANGAN buat: tenant, company.
```

#### 🔒 FASE E-0 — REGISTRY CAKUPAN ENTITAS DIRAPIKAN (2026-08-10)
`backend/entity_scope.py` adalah **satu-satunya** sumber kebenaran cakupan entitas.
Sebelum FASE E-0 ada **18 koleksi ber-`entity_id` yang tidak terdaftar** (bukan SCOPED,
bukan SHARED) sehingga lolos dari gate kepatuhan dan bocor lintas badan usaha.

**Ditambahkan ke `SCOPED_COLLECTIONS`** (keputusan per koleksi, eksplisit):
`notifications` · `audit_logs` · `payment_plans` · `payment_variance_decisions` ·
`penalties` · `sales_targets` · `sales_incentives` · `warehouse_transfers` ·
`purchase_returns` · `credit_notes` · `budgets` · `fin_budget_rules` ·
`approval_rules` · `cycle_count_sessions` · `supplier_price_lists` · `rfid_tags` ·
`rfid_reads` · `rnd_person_divisions` · `landed_cost_vouchers`.

**Field entitas non-standar** (`SCOPE_FIELD`):
| Koleksi | Field | Alasan |
|---|---|---|
| `inventory_rolls` / `balances` / `movements` / `lots` | `owner_entity_id` | semantik KEPEMILIKAN (dukung konsinyasi) |
| `rfid_tags`, `rfid_reads` | `owner_entity_id` | mengikuti kepemilikan roll |
| `audit_logs` | **`scope_entity_id`** | `audit_logs.entity_id` SUDAH lama berarti **id sumber daya** (mis. `so_001`), bukan badan usaha. Menimpanya akan merusak arti kolom lama. |

**Drift nama koleksi yang dibetulkan:**
- `input_tax_invoices` → **`tax_invoices_in`** (koleksi nyata di DB; nama lama tak pernah ada).
- `landed_costs` → koleksi nyata **`landed_cost_vouchers`** (nama lama dipertahankan sebagai alias).

**`INHERITED_GLOBAL_VALUES`** — koleksi yang SAH punya baris global dan WAJIB dibaca
dengan `resolve_list_scope_inherit()` supaya baris global tidak hilang dari layar:
`notifications` (`None`) · `audit_logs` (`None`) · `incentive_rates` (`"all"`) ·
`approval_rules` (`"all"`) · `cash_transactions` (`"all"`) · `bank_accounts` (`"all"`).

**Helper baru di `entity_scope.py`:**
`resolve_list_scope_inherit()` · `scope_value()` (nilai siap-pakai `str`/`{"$in":[…]}`) ·
`assert_write_entity()` (pagar mode “Semua Entitas” = hanya-baca) ·
`resolve_requested_entity()` (payload boleh menyebut entitas, **wajib** ∈ allowed → tutup L21) ·
`guard_party()` / `doc_parties()` (PK-09 — penjaga pihak dokumen antar-PT) · `resolve_write_entity()` (PK-09 — tulis:
`all` → 400, di luar penugasan → 403).

**Pagar anti-regresi:** `scripts/audit_entity_isolation.py` (masuk `scripts/gate.sh`) —
sapuan 301 endpoint GET × 2 sales beda entitas + IDOR 15 endpoint by-id + 3 pemeriksaan
statik registry. POC bukti-merah: `backend/test_core_e0_isolation_poc.py` (83 assert).
Migrasi data: `scripts/fix_orphan_entity_refs.py`.

**Izin baru (`permissions_config.py`):** `audit: [view]` (admin saja — dulu jejak audit
digerbang `product.view` sehingga sales & gudang membacanya) dan
`interco_finance: [view]` (admin/manager — memisahkan sisi UANG antar-PT dari sisi BARANG
`interco: [view, ship, receive]` yang tetap boleh gudang).

### Platform  (✅ `notifications` IMPLEMENTED Fase 0)
```
Collection: notifications    Prefix: ntf_    Fase 0  [IMPLEMENTED]
  id, entity_id, recipient_role|recipient_user, type, title, body,
  link(navigation_target), severity(info|warning|critical), ref, read, read_at, created_at
⚠️ JANGAN buat: notif, alerts (gunakan notifications)
```

### Sales (Fase 1)
```
customer_price_lists   Prefix: cpl_   — harga khusus per customer/kategori/produk + periode [DEPRIORITAS: harga manual/nego]
price_approvals        Prefix: pra_   — special price (negosiasi harga + upload bukti + approval Finance/Admin)
Collection:  sales_returns   Prefix: sret_  — retur/tukar/Barang Sisa (BS) cacat + dampak stok
Collection:  sales_return_policies Prefix: srp_ — R0 kebijakan retur JUAL (scope global|category|customer): window_days, allowed_return_types[], allowed_outcomes[], restocking_fee_pct, require_inspection, enforce_window, link_to_supplier_window, condition_requirements, custom_fields{} (extensible), valid_from/until. SHARED master (entity_id ""=semua). Router: routers/return_policies.py · Service: services/return_policy_service.py
Collection:  special_orders  Prefix: sord_  — Special Order (SKU belum ada → MD + Purchasing) + estimasi
tax_invoices           Prefix: fkt_   — Faktur Pajak (nomor, DPP, PPN, status) per entitas
sales_targets          Prefix: starg_ — target sales per salesperson per periode (penjualan/pencairan/customer baru) [KN_17]
sales_incentives       Prefix: sinc_  — komisi/bonus per sales per periode (basis sales|pencairan|tiered) [KN_17]
campaigns              Prefix: camp_  — product focus / campaign + target per sales (advanced) [KN_17]
collection_followups   Prefix: cfu_   — jejak follow-up penagihan jatuh tempo [KN_17 S39]
                       AG-T3 — `ai_card_id` bila dicatat lewat kartu tindakan asisten (tindak lanjut, janji bayar
                       `outcome=promised` + `next_action_date` = tanggal janji, tanda sudah diingatkan)
                       CR-T5 — janji bayar: `promise_date` (YYYY-MM-DD, tidak lampau) + `promise_amount` (> 0) WAJIB bila
                       `outcome=promised` (POST /api/customers/{id}/followups → 400 berkalimat). Status janji TIDAK disimpan,
                       dihitung saat dibaca (`credit_desk_service.promise_status`): ditepati = Σ kwitansi tidak-batal
                       pelanggan itu di PT itu bertanggal catatan s.d. `promise_date` ≥ nominal; menunggu (tanggal belum
                       lewat) / ingkar. Indeks (`entity_id`, `outcome`, `promise_date`). Catatan lama tanpa `promise_date`
                       tidak masuk antrean "Janji bayar".
                       PLG-AKHIR (I3) — `entity_id` = PT PESANAN bila `order_id` = pesanan toko itu (penagih PT lama → antrean
                       PT lama), selain itu PT pengelola toko (POST …/followups dan /collection-reminders/mark).
credit_overrides       Prefix: cro_   — bypass blokir kredit via approval Finance + bukti (case-by-case) [KN_17 S37]
⚠️ KPI salesperson = DERIVED (dari sales_orders/invoices/payments/customers), BUKAN koleksi.
⚠️ JANGAN buat: discounts, faktur, returns_generic, salespersons (pakai users role=sales), leads/crm_* (fase lanjut)
```

### Procurement (Fase 3)
```
suppliers          Prefix: sup_    — master pemasok (nama, npwp, kontak, jenis barang, entity_id?). R0: +origin_type (local|import), +country, +return_policy{} embedded (window_days, refund_modes[], returnable_to_supplier, rma_required, restocking_fee_pct, condition_requirements, custom_fields{} extensible). purchase_orders.import_flag (bool|None) = override asal per-PO.
bom_printing       Prefix: bom_    — BOM benang + bahan printing per produk/order
cash_transactions  Prefix: cash_   — kas kecil per entitas + kas besar gabungan
⚠️ purchase_orders.supplier_name (string) → refactor jadi FK suppliers.id
⚠️ Approval pembelian = workflow state + attachment pada purchase_orders (bukan koleksi baru)
⚠️ JANGAN buat: vendor, procurement, kas (pakai suppliers/cash_transactions)
```

### Finance (Fase 4)
```
chart_of_accounts  Prefix: coa_    — COA fleksibel (Aktiva/Hutang/Modal/Pendapatan/Beban)
journal_entries    Prefix: je_     — jurnal/GL double-entry (auto-posting dari invoice/kas)
bank_accounts      Prefix: bank_   — rekening per entitas (MULTI-rekening/entitas), entity_id,
                                    bank_name, account_no, account_name, branch,
                                    designation(ppn|non_ppn|both), is_active, is_default
                                    ⚠️ SO + destination_bank_account_id (dipilih saat buat SO; KN_16 §8B.3).
                                       Invoice PPN→akun ppn/both; non-PPN→non_ppn/both.
tax_records        Prefix: tax_    — rekap PPN/PPH (export Coretax = fase lanjut)
fiscal_periods     Prefix: fper_   — periode + closing (28/30/31) + lock
period_closings    Prefix: close_  — Tutup Buku per PT (services/closing_service.py): period_type month|year,
                                    period_key, start_date/end_date, status closing|closed|reopened
                                    (PK-11: `closing` = sedang ditutup, tidak mengunci posting; hanya `closed`
                                    yang mengunci), journal_entry_id (jurnal source_type `closing`),
                                    stale/stale_at/stale_reason ("Perlu tutup ulang"), suspense_override.
                                    Tutup hanya bila akhir periode < hari ini (WIB).
                                    KF-T6: reopen_request {by_id, by, at} = pengajuan buka kembali yang menunggu
                                    orang kedua (`kontrol.buka_kembali_tutup_buku.min_orang` = 2); dihapus saat
                                    dijalankan orang kedua.
period_close_locks _id = id PT     — kunci proses tutup buku per PT: token (pemilik; hanya pemilik yang
                                    melepas — PK-11), period, by, started_at (diambil alih bila > 600 dtk)
INDEKS UNIK WAJIB (PK-14, `backend/indexes.py` REQUIRED_UNIQUE_INDEXES — aplikasi tidak mulai bila tak terpasang;
  periksa baca-saja: `scripts/check_required_indexes.py`; sakelar `KN_REQUIRED_INDEX_MODE` enforce|warn):
  journal_entries.uq_je_source_active (source_type, source_id | status posted/draft) ·
  interco_transactions / interco_settlements / interco_returns / interco_loans .uq_number (number) ·
  penalties.uq_penalty_line_period (doc_id, plan_id, line_seq, period_key) ·
  payment_plans.uq_plan_active_doc (doc_type, doc_id | status active) ·
  CR-T2: payment_plans.uq_plan_live_doc (doc_id, doc_type | status active/closed) ·
  customer_balances.uq_customer_entity (customer_id, entity_id) ·
  finance_cases.uq_case_open_source (case_type, source.id | status open/in_progress) ·
  PK-40: tax_invoices.uq_fkt_active (active_key) · tax_invoices.uq_fkt_nsfp (nsfp_key) ·
  tax_invoices_in.uq_fpm_active (active_key) · tax_invoices_in.uq_fpm_nsfp (nsfp_key) ·
  tax_period_locks.uq_tax_period (entity_id, period) ·
  PK-31: intercompany_eliminations.uq_pair_period (source_g6_pair_id, period_key | keduanya terisi)
  PM-T1: bank_accounts.uq_default_receiving (entity_id, default_receiving_methods) ·
  PM-T2: payment_codes.uq_pay_code (code) · payment_codes.uq_pay_code_line (order_id, line_id)
  PK-39: budgets.uq_budget_key (entity_id, year, month, dimension, key | key terisi)
⚠️ AR aging/Outstanding = DERIVED dari invoices + credit_limit; denda 1–3% pada invoices
⚠️ JANGAN buat: ledger, accounts, gl (pakai journal_entries/chart_of_accounts/bank_accounts)
```

### Warehouse & RFID (Fase 5)
```
inventory_classifications Prefix: icls_ — klasifikasi fast/slow/dead (>3 bln) + analitik tren
warehouse_locations   Prefix: loc_  — master lokasi RFID hierarki (Zone→Rack→Level→Bin)
rfid_tags             Prefix: tag_  — registrasi tag ↔ item/lot/roll
rfid_devices          Prefix: dev_  — printer/reader/handheld/gate/server
rfid_events           Prefix: evt_  — log scan/gate (green/red) + alarm → notifications
⚠️ warehouses: tambah level "Level" (Zone→Rack→Level→Bin) — enhancement embedded
⚠️ JANGAN buat: rfid (terlalu generik), locations, tags_generic
```

### HRD (Fase 2)

#### hr_org_units  [FASE H0 IMPLEMENTED — Struktur Organisasi berjenjang]
```
Collection:  hr_org_units      Prefix: orgu_
Router:      routers/hr.py
Schema:      schemas_hr.py → HrOrgUnitCreate (PATCH via GenericPatch)
Service:     services/hr_service.py → build_org_tree()
Component:   features/hr/OrgUnitsView.jsx (SDM → Struktur Organisasi)
unit_type:   department | position        (hierarki: Company(entitas) > department > position)
Status:      active | inactive (soft delete via DELETE)
Key Fields:
  id, code, name, unit_type, parent_id (position→department; department→""),
  head_employee_id (opsional), description, entity_id, status,
  created_by, created_at, updated_at
Endpoints:   GET/POST /hr/org-units · GET /hr/org-units/tree ·
             GET/PATCH/DELETE /hr/org-units/{id}
⚠️ entity_id = SCOPED (per-PT). Company = entitas (business_entities) sebagai root tree.
⚠️ JANGAN BUAT: departments, positions, divisi, jabatan, org_chart (pakai hr_org_units).
```

#### hr_employees  [FASE H0 IMPLEMENTED — Master Karyawan HR]
```
Collection:  hr_employees      Prefix: emp_
Router:      routers/hr.py
Schema:      schemas_hr.py → HrEmployeeCreate, AllowanceInput (PATCH via GenericPatch)
Service:     services/hr_service.py → redact_employee_pii(), enrich_employee()
Component:   features/hr/EmployeesView.jsx + EmployeeFormDrawer.jsx (SDM → Karyawan),
             features/hr/EmployeeSelfService.jsx (ESS → Profil Saya)
employment_type: tetap | kontrak | harian | borongan
Status:      active | inactive | resigned (soft delete via DELETE → resigned)
Key Fields:
  id, code (EMP-NNNNN), user_id (nullable FK → users.id), name, nik,
  dob, gender (L|P), phone, email, address,
  department_id (FK hr_org_units), position_id (FK hr_org_units),
  employment_type, join_date, status,
  # PII-sensitive (redacted tanpa hr.view_pii; ESS lihat data sendiri penuh):
  npwp, ptkp_status (TK0..K3), bpjs_kes_enabled, bpjs_kes_no,
  bpjs_tk_enabled, bpjs_tk_no, jkk_risk_class,
  bank_name, bank_acc_no, bank_acc_name, base_salary, allowances[] {name, amount},
  photo_url, entity_id, created_by, created_at, updated_at
Endpoints:   GET/POST /hr/employees · GET /hr/employees/me (ESS, auth only) ·
             GET/PATCH/DELETE /hr/employees/{id} · GET /hr/summary
⚠️ entity_id = SCOPED (per-PT). user_id menyatukan karyawan dgn akun login (sales→komisi→payroll).
⚠️ employees/employee/staff/karyawan = TERLARANG (alias→users). Domain HRD WAJIB 'hr_employees'.
⚠️ PY-T2 — base_salary, allowances, entity_id = NILAI TURUNAN baris riwayat yang berlaku hari ini (WIB)
   (hr_compensation_history / hr_employee_assignments), ditulis HANYA hr_compensation_service.apply_effective;
   PATCH /hr/employees/{id} menolak ketiganya (400). Invarian INV-PY-2. Lihat bagian PY-T2.
```

#### system_settings (scope="hr")  [FASE H0 — Config HR/Payroll]
```
Collection:  system_settings (scope="hr")     (SHARED, bukan koleksi baru)
Router:      routers/hr.py → GET/PUT /hr/settings
Schema:      schemas_hr.py → HrSettingsUpdate
Key Fields:  bpjs (rates+ceiling), jkk_classes[], ptkp_table, ter_enabled,
             feature_toggles {bpjs_kesehatan, bpjs_ketenagakerjaan, pph21, npwp_required},
             employment_types[], payroll_commission_mode (default accrue_then_settle)
⚠️ Config-driven (regulasi mudah update). Perhitungan statutory dipakai di FASE H4 (payroll).
⚠️ PK-46 — `ptkp_table` di dokumen ini TIDAK dibaca mesin gaji. Tabel PPh 21 (TER, kategori PTKP, PTKP setahun,
   pasal 17, biaya jabatan) = kunci `bertanggal` di config_values (lihat bagian config_values), tidak diproyeksikan ke sini.
```

#### HRD H1 — Absensi (IMPLEMENTED · FASE H1)
```
hr_shifts (shift_)      — Router: routers/hr_attendance.py → GET/POST /hr/shifts, PATCH/DELETE /hr/shifts/{id}
  Fields: id, code, name, jam_in(HH:MM WIB), jam_out, grace_late_min, break_min,
          work_days[1..7], status(active|inactive), entity_id, created_at/by, updated_at
hr_geofences (geo_)     — GET/POST /hr/geofences, PATCH/DELETE /hr/geofences/{id}
  Fields: id, name, lat, lon, radius_m, address, status, entity_id, audit. (validasi haversine)
hr_devices (dev_)       — GET/POST /hr/devices, PATCH/DELETE /hr/devices/{id}, POST /hr/devices/{id}/rotate-token (KP-T8)
  Fields: id, name, code(SN), location, device_token_hash(SHA-256 token, auth ingest; indeks unik parsial
          uq_device_token_hash), device_token_hint(4 karakter terakhir), device_token_at, token_rotation_required,
          last_sync, status, entity_id, audit
  KP-T8: token tampil SEKALI saat buat/ganti (`at_`+32 heks); daftar tidak pernah mengirim token/hash. Bentuk lama
          `device_token` polos masih dibaca ingest sampai `scripts/migrate_kpt8_rahasia.py` dijalankan pemilik (H3).
hr_attendance (att_)    — GET /hr/attendance, /hr/attendance/recap, /hr/attendance/me,
                          POST /hr/attendance/{clock-in,clock-out,manual,import,ingest}, PATCH /hr/attendance/{id}
  Fields: id, employee_id, employee_name, date(YYYY-MM-DD WIB), shift_id, shift_name,
          clock_in(iso+07:00), clock_out, method(geo|fingerprint|manual), status(hadir|telat|flagged|izin|cuti|alpha|libur),
          outside_geofence, geo{in{lat,lon,distance_m,inside,geofence_id},out{...}}, photo_url, note,
          work_min, late_min, early_leave_min, overtime_min, std_min, approved, entity_id, audit
  IDEMPOTENT: unik per (employee_id, date). Import/ingest gabung multi-punch (in=min, out=max).
Schema: schemas_hr_attendance.py · Service: services/hr_attendance_service.py (haversine, metrics, ZKTeco parse, recap)
RBAC:   hr.view (read) · hr.manage_attendance (CRUD master + manual/approve/import; admin+manager)
        clock-in/out + /me = auth + karyawan ter-link (lihat data sendiri) · ingest = device_token
Employee link: hr_employees.shift_id (FK hr_shifts) + hr_employees.device_user_id (ID enroll mesin)
⚠️ entity_id = SCOPED. JANGAN pakai 'attendance/absensi/shift/device' polos → WAJIB prefiks 'hr_'.
```

#### HRD H5 — KPI Design + Design Gallery + AI (IMPLEMENTED · FASE H5)
```
hr_kpi (hkpi_)         — Router: routers/hr_kpi.py → GET/POST /hr/kpi, PUT/DELETE /hr/kpi/{id}, GET /hr/kpi/me (ESS)
  Fields: id, employee_id, employee_name, entity_id, period(YYYY-MM), metric,
          target(num), actual(num), score(0–150; auto=min(actual/target,1.5)*100 bila kosong),
          weight, note, status(recorded), created_by, created_at, updated_at
  Service: services/hr_kpi_service.py (compute_score, list/submit/update/delete, my_kpi rekap tertimbang)
  RBAC:   hr.view (read) · hr.manage_attendance (CRUD; admin+manager) · /me = auth + karyawan ter-link
  Frontend: features/hr/KpiView.jsx (HRD) + features/hr/MyKpiCard.jsx (ESS "KPI Saya")
design_gallery (dsgn_) — Router: routers/design_gallery.py → GET/POST /design-gallery, GET/PUT/DELETE /design-gallery/{id},
          POST /design-gallery/{id}/files (UploadFile), GET/DELETE /design-gallery/{id}/files/{file_id},
          POST /design-gallery/{id}/autotag (AI, graceful)
  Fields: id, title, story, tags[], files[]({id,filename,path,content_type,size,uploaded_at}),
          product_id(opsional), ai_meta{enabled,model,tags[],summary,attributes,analyzed_at,error},
          entity_id, created_by, created_at, updated_at
  Service: services/design_gallery_service.py (storage lokal via storage_service; get_object MENGEMBALIKAN TUPLE)
  RBAC:   hr.view (read+file) · hr.manage_attendance (create/update/delete/upload/autotag; admin+manager)
  Frontend: features/hr/DesignGalleryView.jsx (gambar via blob-fetch ber-Authorization → objectURL)
  AI:     services/hr_ai_service.py — Anthropic Claude DIRECT SDK (paket `anthropic`), key di
          system_settings scope='integrations'. GRACEFUL: key kosong → autotag {enabled:false} (galeri tetap jalan).
system_settings (scope="integrations")  (SHARED, bukan koleksi baru) — Router: routers/integrations.py →
          GET/PUT /admin/integrations (izin integration.manage — KP-T8; dulu hr.manage_settings). Key TIDAK pernah
          dikembalikan plaintext (GET → has_key:bool + model + enabled + secrets_key_configured). Service:
          services/integrations_service.py (deep-merge anti data-loss). Kunci dibungkus services/secret_box.py
          (`enc:v1:`, KN_SECRETS_KEY). `anthropic.enabled|model` = kunci registry `integrations.anthropic.*` (KP-T8).
  KP-T8 objek `whatsapp` = KONEKSI WhatsApp TUNGGAL untuk Pengingat & Kirim Dokumen: {provider, access_token,
          fonnte_token (keduanya selalu terbungkus), phone_number_id, sender, sender_label, default_country_code,
          template_name, template_lang, source(manual|alerts|documents|gabungan), updated_at, updated_by}.
          Service: services/wa_connection.py (`for_consumer("alerts"|"documents")`). Router: GET/PUT
          /admin/integrations/whatsapp, POST …/whatsapp/adopt, POST …/whatsapp/test (integration.manage). Pengaturan
          pemakaian tetap di system_settings{scope:"alerts"}.wa (enabled, pic_number, send_to_roles, min_severity,
          delivery_mode, critical_bypass) dan integration_settings{id:"whatsapp"} (enabled, simulate); field koneksi
          lama di dua tempat itu hanya dibaca selama koneksi tunggal belum ada.
⚠️ entity_id = SCOPED (hr_kpi, design_gallery). JANGAN pakai 'kpi/gallery/motif' polos.
```

#### HRD — koleksi fase berikut (BELUM, planned)
```
hr_schedules                                                 (H1+ — jadwal shift per-tanggal, opsional)
⚠️ Semua prefiks 'hr_'. JANGAN BUAT: attendance/absensi/payroll/gaji/kpi polos.
```

---

### Gate G-1 — Koleksi operasional HR & Pajak (didaftarkan Gelombang 3, anti self-drift)

#### hr_shifts  [FASE H1 IMPLEMENTED — Master Shift Kerja]
```
Collection:  hr_shifts         Prefix: shift_
Router:      routers/hr_attendance.py
Service:     services/hr_attendance_service.py
Key Fields:  id, code, name, jam_in, jam_out, grace_late_min, break_min, work_days[], status, entity_id
⚠️ entity_id = SCOPED (per-PT).
```

#### hr_geofences  [FASE H1 IMPLEMENTED — Geofence Absensi GPS]
```
Collection:  hr_geofences      Prefix: geo_
Router:      routers/hr_attendance.py
Service:     services/hr_attendance_service.py
Key Fields:  id, name, lat, lon, radius_m, address, status, entity_id
⚠️ entity_id = SCOPED (per-PT).
```

#### hr_attendance  [FASE H1 IMPLEMENTED — Kehadiran Harian]
```
Collection:  hr_attendance     Prefix: att_
Router:      routers/hr_attendance.py
Service:     services/hr_attendance_service.py → upsert_attendance()
Key Fields:  id, employee_id, date, check_in, check_out, method (fingerprint|geo|manual),
             late_min, overtime_min, status, entity_id
⚠️ entity_id = SCOPED (per-PT). Unik per (employee_id, date).
```

#### hr_devices  [FASE H1 IMPLEMENTED — Registry Mesin Absensi]
```
Collection:  hr_devices        Prefix: dev_
Router:      routers/hr_attendance.py
Service:     services/hr_attendance_service.py
Key Fields:  id, name, code, location, device_token_hash, device_token_hint, device_token_at,
             token_rotation_required, last_sync, status, entity_id
⚠️ entity_id = SCOPED (per-PT). Token mesin = kredensial push mesin: disimpan hanya hash-nya (KP-T8); `device_token`
   polos = bentuk lama (dibaca ingest sampai dimigrasi `scripts/migrate_kpt8_rahasia.py`).
```

#### hr_field_tracks  [FASE H2 IMPLEMENTED — Breadcrumb GPS Live Tracking]
```
Collection:  hr_field_tracks   Prefix: trk_
Router:      routers/hr_tracking.py
Service:     services/tracking_service.py → hydrate_latest()
Key Fields:  id, employee_id, employee_name, lat, lon, accuracy, battery, ts, source, entity_id
⚠️ entity_id = SCOPED (per-PT). Append-only (jejak posisi).
```

#### hr_visits  [FASE H2 IMPLEMENTED — Kunjungan Lapangan Sales]
```
Collection:  hr_visits         Prefix: visit_
Router:      routers/hr_tracking.py
Service:     services/tracking_service.py
Key Fields:  id, employee_id, customer_id, date, check_in{ts,lat,lon,photo_url},
             check_out{...}, notes, outcome (enum visit_outcome), linked_so_id,
             status, duration_min, entity_id
G6-D:        user_id, lead_id, purpose (enum visit_purpose), plan_id; check_in/check_out + accuracy, distance_m,
             limit_m, far, store_located (peringatan jarak, bukan larangan); photos[]{id, content_type, size, at}
             (jalur berkas tidak pernah keluar API); links[]{type, id, number}; follow_up_date, follow_up_note
⚠️ entity_id = SCOPED (per-PT).
```

#### visit_plans  [G6-D — Rencana kunjungan sales]
```
Collection:  visit_plans       Prefix: vpl_ (turunan sales + hari + toko/prospek: kiriman ganda = satu baris)
Router:      routers/visit_plans.py          Service: services/kunjungan_rencana.py, services/kunjungan_usulan.py
Key Fields:  id, entity_id, sales_id/_name, customer_id/_name | lead_id, date, urutan, purpose, note, reason,
             status (rencana|selesai|batal), moved_to, visit_id, created_by/_at
Aturan:      selesai saat kunjungannya ditutup; pindah hari = baris baru, yang lama batal.
             Tindak lanjut bertanggal TIDAK disimpan di sini → `crm_interactions` (`follow_up_date`, `follow_up_done_at`,
             `owner_id`); kunjungan ber-tindak lanjut memakai id tetap `intx_<id kunjungan>`.
⚠️ entity_id = SCOPED (per-PT).
```

#### tax_pph_records  [EPIC 7 IMPLEMENTED — Rekam PPh Manual/Omzet]
```
Collection:  tax_pph_records   Prefix: pph_
Router:      routers/tax_center.py
Service:     services/tax_center_service.py → record_pph()
Key Fields:  id, code (pph21|pph23|...), period (YYYY-MM), rate, dpp, amount, note,
             status, entity_id, created_by
⚠️ entity_id = SCOPED (per-PT). Basis payroll dihitung dari hr_payroll_runs (bukan koleksi ini).
   PK-40 (FY-16): butir PPh 21 = penggajian `posted`/`paid` saja; dpp = Σ hr_payslips.tax_gross (slip lama: gross),
   amount = Σ pph21 slip, gl_amount = kredit − debit 2-1800 jurnal `payroll_run` berkunci proses itu (PK-22: id proses;
   proses lama `{entity_id}:{period}` — `gl_service.payroll_source_id`), selisih.
   Rekam/hapus rekaman pada masa yang sudah dilaporkan (`tax_period_locks`) → 409.
```

#### tax_period_locks  [PK-40 — masa pajak ditandai dilaporkan / terkunci]
```
Collection:  tax_period_locks   Prefix: tpl_
Router:      routers/tax_center.py (GET /api/tax/periods · POST /api/tax/periods/{period}/lock ·
             POST /api/tax/periods/{period}/unlock) — baca `accounting.view`, kunci/buka `accounting.manage`
Service:     services/tax_center_service.py (`assert_masa_terbuka`, `lock_period`, `unlock_period`,
             `list_period_locks`)
Component:   features/finance/TaxCenterView.jsx (lencana Sudah/Belum dilaporkan, Tandai Sudah Dilaporkan, Buka Masa Pajak)
Key Fields:  id, entity_id, period (YYYY-MM), status (reported|reopened), reported_at, reported_by, reported_by_id,
             note, snapshot {keluaran_ppn, masukan_ppn, net_ppn, pph_total, gl_keluaran_ppn, gl_masukan_ppn}
             (potret saat ditandai — tidak dihitung ulang, D3), reopened_at, reopened_by, reopened_by_id,
             reopen_reason, history[] (kejadian laporan yang dibuka lagi: reported_* + snapshot + reopen_*),
             created_at, updated_at
Indeks:      uq_tax_period (entity_id, period) — unik, wajib-ada (PK-14 REQUIRED_UNIQUE_INDEXES)
Aturan:      kunci hanya untuk masa yang SUDAH berakhir (WIB); buka wajib alasan ≥ 5 huruf; satu orang berizin.
             `status == reported` → terbit/ganti/batal/ubah NSFP faktur keluaran, catat/batal faktur masukan, faktur
             internal antar-PT, rekam/hapus PPh masa itu ditolak 409 (langkah PERIKSA, sebelum tulisan).
⚠️ entity_id = SCOPED (per-PT). Tanpa dokumen = masa terbuka (perilaku sebelum PK-40).
```

#### recurring_templates  [G6-A (VB-3; keputusan F2, F7, M19, M23) — Templat tagihan biaya & jurnal berulang]
```
Collection:  recurring_templates   Prefix: rtpl_
Router:      routers/recurring_templates.py (`/api/recurring-bills` izin `expense_bill.view|create|update`;
             `/api/recurring-journals` izin `accounting.view|create`; PT = PT aktif sesi, `guard_doc`)
Service:     services/recurring_template_service.py · penjadwal job `recurring_drafts` (06:40 WIB)
Key Fields:  id, kind (tagihan|jurnal), entity_id, name, vendor_id/vendor_name (tagihan), description (jurnal), lines[]
             (tagihan: description, expense_account_code, amount · jurnal: account_code, debit, credit, description),
             tax_mode, ppn_amount, total, nominal_mode (tetap|perkiraan), hari_terbit (1–28), jatuh_tempo_hari, mulai (YYYY-MM),
             berakhir (YYYY-MM-DD; wajib tagihan), status (aktif|jeda|selesai), next_period, versi, editors[], riwayat[]
             {at, aksi dibuat|ubah|lahir|jeda|lanjut(+dilewati)|akhiri|selesai, oleh, period, dokumen_id, tanggal,
             dipindah_dari}, lahir_klaim{period, token, at} (sementara), terakhir_gagal / terakhir_dilewati,
             pengingat_akhir_at, created_by_id/_name, created_at, updated_at.
Draf turunan: vendor_bills (bill_type expense, status draft, id `vbill_rec_<sha1>`) / journal_proposals (status draft, id
             `jprop_rec_<sha1>`) + recurring_template_id, recurring_key "<templat>:<YYYY-MM>", recurring_name, period,
             nominal_mode, dipindah_dari (M23: tanggal semula di periode tertutup).
Indeks:      (status, next_period) · (entity_id, kind, status); uq_id. WAJIB: vendor_bills.uq_recurring_key,
             journal_proposals.uq_recurring_key (REQUIRED_UNIQUE_INDEXES).
Aturan:      satu draf per templat × bulan (klaim CAS next_period → id tetap → majukan); draf tidak pernah terposting
             sendiri; pembanding orang kedua = pembuat templat + pengubah; templat aktif menahan ubah jenis pemasok.
⚠️ entity_id = SCOPED (per-PT). Nominal: jalur `templat_tagihan` (hutang) / `templat_jurnal` (laporan keuangan).
```
Field baru lain G6-A: `cash_transactions.void_klaim` + `status_sebelum_void` (klaim batal kas kontrabon sebelum pembalik,
sementara; `services/kas_void_klaim.py`).

#### ekatalog / ekatalog_kunjungan  [G8-A — E-katalog untuk pelanggan]
```
Collection:  ekatalog             Prefix: ekt_
             ekatalog_kunjungan   id = turunan katalog + penanda acak pengunjung (kiriman bersamaan = satu baris)
Scope:       SCOPED (entity_id); pemilik = sales_id, dibatasi cakupan data peran (milik sendiri / tim / semua)
Key Fields:  ekatalog — id, entity_id, judul, catatan, sales_id/_name, customer_id/_name, dengan_harga, kontak_nama, kontak_wa,
             pilihan {barang[{artikel, warna[]}], bagian[], kategori[]}, token, berlaku_sampai, dicabut_at/_oleh, diperbarui_at,
             jumlah_artikel, jumlah_warna, dibuka {kali, pengunjung, terakhir},
             publik {judul, catatan, penjual, kontak_nama, kontak_wa, keadaan_per, berlaku_sampai, dengan_harga, catatan_harga,
                     barang[{kunci, nama, kode, kategori, bagian, lebar, gramasi, satuan, harga, ada_foto, ilustrasi,
                             warna[{kunci, nama, hex, kode, stok, harga}]}]},
             dalam {kunci, foto} (peta dalam, tidak pernah dijawabkan)
             ekatalog_kunjungan — id, ekatalog_id, entity_id, pertama, terakhir, kali, dilihat[], dipilih[], tanya
Status:      dihitung: aktif · kedaluwarsa (lewat berlaku_sampai) · dicabut (dicabut_at terisi)
Aturan:      halaman umum & PDF hanya membaca `publik`. Isian baru untuk umum ditambah di `ekatalog_barang.ISIAN_*` DAN uji
             `tests_mem/test_GB_G8A_publik.py`. Pemasok, harga modal, kode asli, mutu, lot, angka stok, dan nama pelanggan tidak
             pernah masuk `publik`.
Indeks:      ekatalog (token) · (entity_id, sales_id, created_at) · ekatalog_kunjungan (ekatalog_id, terakhir); uq_id
```

#### etalase_bagian  [G5-B — Bagian sorotan etalase sales]
```
Collection:  etalase_bagian       Prefix: etl_ (bagian bawaan: etl_sorotan_<PT>, etl_terlaris_<PT>)
Scope:       SCOPED (entity_id)
Key Fields:  id, entity_id, jenis (bagian | sorotan | terlaris), nama, urutan, aktif, mulai, selesai (YYYY-MM-DD, WIB; kosong = tanpa
             batas), barang[{product_id, catatan, sampai}], ikut_tanda_lama, created_*/updated_*
Status:      dihitung: tampil · terjadwal (belum mulai) · selesai (lewat) · mati
Aturan:      `sorotan` membaca tanda lama `products.is_featured*` sampai isinya diubah di PT itu; barang tidak ditulis. `terlaris`
             otomatis (definisi_penjualan); nyala/matinya = pengaturan `pos.best_sellers.enabled` PT itu.
Indeks:      (entity_id, urutan); uq_id
```

ℹ️ G5-B — `sales_orders.backorders[].kedatangan` = [{source (po | interco | transfer | makloon), doc_id, label, number, eta, qty, at, dipegang}],
satu per dokumen: bagian Pending yang sudah dijanjikan dari barang yang akan datang. Ditulis hanya oleh `alokasi_pesanan._tulis_ikatan`
(`ikat_kedatangan` saat pesanan disimpan, `kedatangan_berubah` saat PO disetujui/diubah/ditutup/batal atau hasil QC keluar; pembagian dari
`pasokan_bebas.baris`, mutex `datang:<PT>:<barang>` di `material_reservation_locks`), hilang bersama baris kekurangannya. `dipegang` = roll
dokumen itu yang sudah di tangan pesanan saat ditulis. Yang belum ada pasokannya = `backorder_qty` dikurangi ini, dihitung
`pasokan_bebas.pasokan_pesanan` (field `pasokan` di `POST`/`GET /sales-orders`); kedatangannya bertanda `tahap` (hanya di jawaban):
periksa_mutu (di karantina), siap (lulus, menunggu dibagikan), diproses (penerimaan atau periksa mutunya sedang ditulis), setuju_ulang (PO
diubah, menunggu persetujuan), atau kosong. Janji yang gugur → doc_events "Pasokan berkurang" + notifikasi `pasokan_gugur`.
Roll yang sudah tiba untuk janji itu TIDAK ditandai: bagian per roll dihitung `services/hak_roll.hitung` (pintu semua pengambil stok) dan tampil
sebagai `janji_qty` di segmen stok ("Tersedia" → "Dipesan"). Permintaan hitung ulang yang bersamaan digabung lewat dokumen
`giliran:<PT>:<barang>` {minta, selesai} di `material_reservation_locks` (dua nomor urut, menetap, tanpa TTL). Indeks parsial (hanya
`has_backorder`): `ix_kurang_barang` (backorders.product_id, entity_id), `ix_kurang_kedatangan` (backorders.kedatangan.doc_id).

#### todo_tasks / todo_templates  [G4-E (N5-1), G8-B — Tugas manual, berulang, dan otomatis per staf]
```
Collection:  todo_tasks        Prefix: tdo_ (atau SHA-1 kunci klien / templat+periode+penerima = idempoten)
             todo_templates    Prefix: tdt_
Router:      routers/todo.py (tasks: GET/POST `task.view`/`task.create`/`task.assign`; templates: `task.template_manage`)
Service:     services/todo_service.py · services/todo_berulang_service.py · penjadwal job `todo_recurring` (05:35 WIB)
Key Fields:  todo_tasks — id, entity_id, title, note, due_date, due_sort, priority, priority_rank, assignee_id/_name, created_by_id/_name,
             perlu_periksa, status (terbuka|menunggu_periksa|selesai|batal), doc_ref{type,id,number}, comments[] (sebelum G8-B;
             kini `kerja_pesan`), source (manual|berulang|otomatis), template_id, period_key, overdue_notified_at, done_at, done_by,
             created_at, updated_at. G8-B: daftar_periksa[]{id,teks,selesai}, jawaban (''|menunggu|diterima|ditolak), alasan_tolak,
             delegasi_ids[], penonton_ids[], jumlah_pesan; tugas otomatis: aturan, putaran, tim_izin, tim_gudang_id, tim_nama, kerjakan{type,id},
             selesai_otomatis.
             todo_templates — id, entity_id, title, note, priority, jadwal{jenis harian|mingguan|bulanan, hari_minggu, tanggal},
             target{jenis akun|izin, user_ids | resource+action}, tenggat_hari, perlu_periksa, active, created_by_id/_name,
             penerima_dilewati[]{user_id, name, alasan} + penerima_dilewati_at (tinjauan akhir G4 Tugas I-3: penerima yang
             dilewati saat tugas terakhir dilahirkan; tampil di tab Berulang).
Indeks:      todo_tasks (entity_id, assignee_id, status, due_sort) · (entity_id, created_by_id, status) · (template_id, period_key) ·
             (doc_ref.id, aturan) · (aturan, status) · (tim_izin, status); uq_id
Aturan:      pelaksana dicentang sendiri (perlu_periksa → pemberi menyetujui/mengembalikan); lewat tenggat diberitahukan ke pemberi
             sekali (`tugas.lewat_tenggat_beri_tahu`); tugas berulang idempoten per templat × periode × penerima. Penerima =
             satu aturan `todo_service.alasan_bukan_penerima` (aktif, ditugaskan di PT tugas, memegang `task.view`) untuk
             pemilih orang, buat/tugaskan, dan templat. Rincian & aksi satu tugas = cakupan PT sesi seketat daftar (404).
             G8-B: tugas otomatis dicocokkan dengan KEADAAN dokumennya (id tetap per aturan × dokumen × gudang × putaran, jadi
             kejadian berulang tidak menggandakan); selesai sendiri saat keadaannya selesai; aturan mati = tugas terbukanya batal.
⚠️ entity_id = SCOPED (per-PT). Tanpa angka uang.
```

#### kerja_pesan / kerja_kanal / kerja_baca  [G8-B — obrolan dan kanal tim]
```
Collection:  kerja_pesan  Prefix: kps_ (satu ruang = ruang_tipe + ruang_id: jenis dokumen, `tugas`, atau `kanal`)
             kerja_kanal  Prefix: kkn_ · kerja_baca  _id = <user>:<kanal>
Router:      routers/kerja.py
Key Fields:  kerja_pesan — id, entity_id, ruang_tipe, ruang_id, teks, sebut[]{id,name}, berkas[]{id,filename,path,size,content_type},
             by_id, by_name, at, dihapus_at. kerja_kanal — id, entity_id, nama, keterangan, cakupan (semua|lokasi|peran|orang),
             lokasi_ids[], peran_ids[], anggota_ids[], arsip, dibuat_oleh_id, pesan_terakhir_at. kerja_baca — user_id, ruang_id, at.
Aturan:      pagar pesan & berkas = pagar ruangnya (Jejak Dokumen, tugasnya, keanggotaan kanal); yang disebut harus boleh membuka
             ruangnya; berkas gambar/PDF ≤ 10 MB, ≤ 5 per pesan; pesan hanya dihapus penulisnya (isi hilang, barisnya tinggal).
Indeks:      kerja_pesan (ruang_tipe, ruang_id, at) · kerja_kanal (entity_id, arsip) · kerja_baca (user_id)
⚠️ kerja_kanal SCOPED (entity_id); kerja_pesan dibaca per ruang, bukan per PT.
```

#### tax_remittances  [G1-B (TAX-S, 14-RB-04) — Setor pajak: PPN, PPh 23, PPh 4(2), jenis tambahan]
```
Collection:  tax_remittances   Prefix: trm_ (dari kunci idempotensi bila ada)   Nomor: {KODE PT}/STP-NNNNN (`doc_number_kinds` `stp`)
Router:      routers/tax_remittances.py (GET /api/tax/remittances · /jenis · /outstanding?period · /{id} —
             `tax_remittance.view`; POST /api/tax/remittances · PATCH /{id} — `tax_remittance.create`;
             POST /{id}/post — `tax_remittance.post`; POST /{id}/void — `tax_remittance.void`; lampiran
             POST /{id}/attachments · DELETE /{id}/attachments/{att} — `create`, GET …/{att} — `view`)
Service:     services/tax_remittance_service.py (`daftar_jenis`, `jenis_untuk_layar`, `buat_draf`, `ubah`, `daftar`,
             `kewajiban`, `posting`, `selesaikan_posting`, `selesaikan_dari_kas`, `batal`, `kas_setor_pajak_ids`)
Component:   features/finance/TaxCenterView.jsx — tab Setor pajak (Tugas 7)
Key Fields:  id, number, entity_id, jenis (kode baris `tax.setor_pajak_jenis`), jenis_nama, akun_key (kunci Pemetaan Akun
             `pajak.*` jenis itu), masa (YYYY-MM), nominal, tanggal_setor (= tanggal jurnal), account_id (rekening sumber),
             cash_type, account_name, ntpn, catatan, attachments[], status (draf|memposting|diposting|membatalkan|batal),
             gl_status, gl_error, contra_account_code, cash_txn_id, cash_txn_number, journal_entry_id,
             journal_entry_number, created_by(_id), created_at, updated_at, updated_by, posted_by(_id),
             posting_started_at, posted_at, gl_failed_at, potret_kewajiban {kewajiban, disetor_akun, sisa, selisih}
             (potret saat posting — tidak dihitung ulang, D3), void_reason, voided_by(_id), voided_at, void_journal_id,
             void_journal_number
Indeks:      (entity_id, masa, jenis, status) · (entity_id, tanggal_setor, created_at) — tidak unik (boleh >1 setoran per
             masa); `number` unik (UNIQUE_DOC_NUMBER_FIELDS); `uq_id`
Aturan:      draf tanpa kas & jurnal; isian diperiksa (jenis aktif, masa, nominal > 0, tanggal, rekening aktif milik PT).
             Posting (§1): PERIKSA akun Pemetaan Akun `pajak.*` jenis itu (KOSONG → 409, H4; akun kontrol buku pembantu
             atau akun yang dialihkan pemetaan ulang otomatis → 409, `masalah_akun`), akun aktif, rekening, periode
             tanggal setor → NIAT `draf → memposting` bersyarat → satu kas keluar `ref_type="tax_remittance"`, `ref_id`
             = id setoran, `contra_account_code` = akun hutang (pembuat kas PK-20) → jurnal kas Dr hutang / Cr kas →
             `diposting`. Jurnal gagal: kas `failed` di Posting Gagal "Transaksi Kas", ulang lewat `_retry_cash` →
             `selesaikan_dari_kas`. Kewajiban masa = kredit − debit akun hutang (known_codes) bertanggal di masa itu
             tanpa jurnal setor; disetor = Σ setoran `memposting|diposting|membatalkan`; selisih nominal ≠ sisa boleh.
             Jurnal setor juga dikecualikan dari pembanding buku besar rekap PPN (`input_tax_service._gl_ppn_masa`).
             Batal (alasan ≥ 5 huruf): draf → `batal` tanpa jurnal; diposting → `membatalkan` → pembalik kas
             (`cash_transaction_void`, bertanggal setor) → kas `void` → `batal`; pembalik gagal → kembali `diposting`;
             kas tercocok mutasi bank / periode tertutup / `memposting` → 409.
             Lampiran `attachments[]` {id, filename, content_type, size, path `tax_remittances/{id}/{att}.{ext}`,
             uploaded_by(_id), uploaded_at}: unggah saat draf/diposting, hapus hanya saat draf.
⚠️ entity_id = SCOPED (per-PT).
```

#### rfid_tags  [FASE 5 IMPLEMENTED — RFID Simulator: tag ↔ roll]
```
Collection:  rfid_tags         Prefix: rtag_
Router:      routers/rfid.py
Service:     services/rfid_service.py
Key Fields:  id, epc (unik saat active), roll_id (FK inventory_rolls), product_id, sku,
             product_name, roll_no, lot, owner_entity_id, warehouse_id, status (active|retired),
             last_seen_at, last_seen_device_id, last_seen_device_name, last_seen_location,
             last_seen_warehouse_id, encoded_at, encoded_by
⚠️ owner_entity_id = SCOPED (per-PT). Roll-as-SSOT: encode hanya set inventory_rolls.rfid_tag_id
   + tracking_mode="rfid" (TIDAK ubah kuantitas / inventory_balances).
KODE Task 7 — `product_id`, `sku`, `product_name`, `lot` ikut saat roll pindah varian grade (`grade_variant_service.selesaikan`).
KODE Task 8 — `retire_reason` + `replaced:kode_berubah` dan `replaced:<alasan cetak ulang>` (text_damaged | text_lost |
             qty_changed | data_changed | other); `REPLACE_REASONS` + `kode_berubah`, `RETAG_REASONS` = alasan ganti tag + alasan
             cetak ulang. Tautan `replaced_by_tag_id` / `replaces_tag_id`; riwayat `replacement_issued`, kompensasi
             `retire_reverted` / `retire_revert_skipped` (`current_tag_id`; roll yang sudah memegang tag lain → tag lama TETAP
             pensiun — satu roll tidak pernah punya dua identitas hidup).
KODE perbaikan I-1 (22 Des) — label pengganti (ganti tag) dibatalkan operator sebelum dicetak / diputus gagal-tutup tanpa
             pernah dimulai printer → tag lama dipulihkan (status, `label_pending`, `journey.verified_tag_id`; riwayat
             `retire_reverted`, `replaced_by_tag_id` dilepas) hanya bila roll tidak memegang tag hidup lain; pembatalan
             karena roll keluar stok fisik tidak memulihkan.
```

#### rfid_devices  [FASE 5 IMPLEMENTED — RFID Reader/Gate (infra per-gudang)]
```
Collection:  rfid_devices      Prefix: rdev_
Router:      routers/rfid.py
Service:     services/rfid_service.py
Key Fields:  id, code (unik), name, type (gate|fixed_reader|handheld), direction (in|out|n/a),
             warehouse_id, warehouse_name, location, status (online|offline), last_heartbeat,
             created_at, created_by
ℹ️ SHARED (infra fisik per-gudang, bukan per-PT). Write = role admin.
RFID-C (20 Des 2026) — field handheld (type=handheld): handheld_profile_seen {version, at} = versi profil (digest 16
             huruf, sama dengan `profile_version`) yang terakhir DIKIRIM ke alat lewat `GET /api/handheld/device/config`
             (ditulis `handheld_core.touch_device`); layar Perangkat handheld membandingkannya dengan versi ERP.
PRN-ERP (18 Des 2026) — field printer (type=printer): capabilities ["rfid"] bawaan | ["rfid","qr"] (jenis label
             yang boleh diklaim; migrasi `prn_erp_printer_caps_rfid_2026_12_18`), connector_owner {instance_id,
             seen_at, since} (satu instance connector per printer), connector_conflict {at, instance_id, instances,
             jobs, message} (hilang sendiri 10 mnt tanpa konflik baru), printer_contract "kn-printer-1" +
             printer_contract_at (perangkat yang memakai kontrak per label; ACK job lama = bukan bukti chip).
rfid_print_jobs (PRN-ERP) — status job + `cancelled`; items[].status + `cancelled` (resolution.action "cancel",
             reason operator | roll_retired | roll_not_physical), items[].tag_born (tag lahir di job ini),
             items[].check_read (EPC label tindak lanjut terbaca perangkat di sesi verifikasi), items[].reprint_error.
             KODE Task 8 — GANTI TAG MASSAL = SATU job `rfid_tag` source `retag` (`rfid_print_service.replace_tags`; satu PT +
             satu gudang, batas `RETAG_MAX_ROLLS` 500, roll bermasalah ditolak beralasan, kompensasi memulihkan tag lama bila
             job gagal): + `replaced_tags [{roll_id, tag_id, epc, status, label_pending?, verified}]` (tag lama yang diganti;
             status/penanda/bukti verifikasi sejak KODE perbaikan I-1 — dipakai memulihkannya), `reason_code` (alasan ganti tag,
             `kode_berubah`, atau alasan cetak ulang text_damaged|text_lost|qty_changed|data_changed|other), `reason_note`,
             + `replaces_tag_id`/`replaces_epc` bila satu roll (kompatibel `replace_tag`). + `verify_excluded_items [item_id]`
             (item bertag mati saat sesi verifikasi dimulai — tidak dituntut tercakup untuk `verified`). Cetak ulang label
             TEKS roll ber-tag hidup (`POST /rfid/rolls/{id}/reprint-label`, izin tetap `wms.print`; C5
             `POST /api/handheld/rolls/{id}/reprint-label`, kontrak 0.5.0-lab tetap) = ganti tag (`create_text_reprint_job`);
             job `text_reprint` BARU tidak dibuat lagi (job lama tetap dibaca/dirender). KODE perbaikan I-1 — semua pintu
             ganti tag (massal, per roll, cetak ulang ERP/C5, kode berubah) DITOLAK 409 `{code: PRINTER_TIDAK_SIAP,
             message, retryable: false}` bila printer RFID gudang belum `ready` dan ada tag lama hidup (tag lama TIDAK
             diganti; pratinjau `blocked` / baris `printer_tidak_siap`); batal item → jawaban & audit `restored_epcs`. C5 "Cek label cetak"
             (`handheld_tasks._list_print`): job yang SEMUA label-nya bertag mati tidak tampil, job campuran hanya label hidup
             (`dead_tag_ids`, `verify_targets`); data job tidak dihapus.
             **G1-B (pemilik 23 Des) menggantikan aturan I-1 di atas**: printer mana pun boleh dipilih semua gudang
             (`target_device_id/_name`, `target_warehouse_id` pada job = printer tujuan; kosong = printer gudang roll) dan
             printer mati tidak menolak — label menunggu. Tag lama TETAP berlaku sampai label baru terkonfirmasi tercetak:
             `rfid_tags.replacement_tag_id/replacement_at` (tag lama → calon pengganti, klaim atom), `rfid_tags.replaces_tag_id`,
             `items[].replaces_tag_id/replaces_epc`; ditukar saat item `confirmed` (atau EPC terbaca di verifikasi bila
             ditandai manual). Batal/gagal → `kept_epcs`; `restored_epcs` hanya untuk job sebelum G1-B. + `created_by_user_id`
             (pembuat boleh membatalkan), `inventory_rolls.label_qr_job {id, at}` (klaim label QR, basi 60 detik),
             `users.printer_tujuan {rfid_tag, qr_label, terakhir}` (printer terakhir dipilih). Endpoint: `GET
             /api/rfid/printers/tujuan`, `POST /api/rfid/print-jobs/ulang` + `/ulang/preview` `{roll_ids, printer_id?, kind?,
             reason_code, note}`, `POST /api/rfid/print-jobs/{id}/pindah-printer` `{printer_id}`.
             Endpoint KODE Task 8: `POST /api/rfid/rolls/replace-tag` `{roll_ids, reason_code, note}` · `POST
             /api/rfid/rolls/replace-tag/preview` (`rfid_print_plan.preview_retag`, `mode: "retag"`) · `GET
             /api/rfid/retag-candidates?warehouse_id=&q=&entity_id=&limit≤500` (roll stok fisik ber-tag hidup, pagar PT &
             lokasi tugas, `blocked`, `truncated`; layar Tag RFID › "Ganti Tag (EPC baru)" `RetagRollsPanel.jsx`) — semua
             izin `wms.approve`. `POST /rfid/print-jobs` & `/preview` kini izin `wms.approve` (jalur kode berubah = ganti
             tag; jawaban + `retag_job`).
rfid_verify_sessions (PRN-ERP) — expected[].check / check_reason / check_label: label tindak lanjut "periksa"
             (tidak ikut hasil bersih/bermasalah); result `checked` = sesi periksa saja.
             KODE Task 8 — print_verify + `excluded_items [item_id]` (item bertag mati); job yang semua tag-nya mati →
             `start_verify` 400.
```

#### rfid_reads  [FASE 5 IMPLEMENTED — Log pembacaan RFID (event)]
```
Collection:  rfid_reads        Prefix: rread_
Router:      routers/rfid.py
Service:     services/rfid_service.py
Key Fields:  id, epc, tag_id, roll_id, sku, product_name, roll_no, device_id, device_name,
             device_type, read_type (gate_in|gate_out|inventory), warehouse_id, location,
             owner_entity_id, result (green|red|info), reason, timestamp
⚠️ owner_entity_id = SCOPED (per-PT). Append-only event log; gate memutuskan HIJAU/MERAH
   berbasis status roll (kontrol keluar-masuk). Tidak mengubah stok.
```

---

## ADDENDUM — Koleksi berujukan pelanggan yang belum tercatat (PLG Tahap 1, 12 Des 2026; audit `docs/audit/skema-pelanggan-2026-12-11/B` §1.1, butir 15)

> Semuanya merujuk `customers.id` lewat `customer_id` (+ potret `customer_name`). Gabung pelanggan memindahkan semuanya lewat
> `services/customer_merge_refs.py` (daftar rujukan tunggal; `customer_grade_rules` = satu per pelanggan → digabung/ditolak, bukan acak).

| Collection | Prefix/ID | Penulis utama | Catatan |
|-----------|-----------|---------------|---------|
| crm_leads | lead_ | routers/crm_omnichannel.py, services/crm_omnichannel_service.py | Prospek; konversi ke pelanggan lewat pintu `customer_write_service` (kind riwayat `lead`); `customer_id` terisi setelah konversi. G6-D: `stage_history[]` (tahap, alasan, siapa, kapan), `lost_reason` (enum `lead_lost_reason`) + `lost_note`. |
| crm_interactions | intx_ | routers/crm_omnichannel.py, services/crm_omnichannel_service.py | Interaksi/percakapan dengan lead atau pelanggan; `customer_id` + `lead_id`. |
| customer_feedbacks | cf_ | services/customer_feedback_service.py, routers/customer_feedback.py | Umpan balik pelanggan per pesanan; potret `customer_name`, `sales_name` dari SO. |
| customer_grade_rules | cgr_ | services/sales_p04_service.py, routers/sales_p04.py, services/grade_master_service.py | Aturan grade per pelanggan; TANPA indeks unik dan TANPA `entity_id` (global) — gabung wajib memilih satu aturan. |
| store_credit_ledger | scl_ | services/store_credit_service.py | Buku saldo kredit toko per pelanggan dan PT; satu baris per tambah/pakai, `running_balance` per (pelanggan, PT). |
| store_credit_redemptions | scr_ | services/store_credit_service.py | Penukaran saldo kredit toko; `customer_id` + potret nama. Status `pending` (terhenti, dilanjutkan dari Posting Gagal jenis `store_credit_redeem`) → `posted` → `void`; `planned`, `chosen_orders`, `gl_status`. |
| fact_ar_daily | — (tabel fakta) | services/analytics_snapshots.py, services/analytics_engine.py | Potret piutang harian per (PT, pelanggan, sales, kelompok umur). PLG-AKHIR (R-T14d, KP-6): baris dari `analytics_snapshots.baris_piutang` — piutang per pesanan dibagi porsi atribusi pesanan; `sales_id` = pemilik angka pesanan (potret / rantai bertanggal), "" = tanpa sales; Σ semua sales per (pelanggan, kelompok) = Umur Piutang. Potret sebelum 13 Des 2026 (`sales_id` = pemegang toko kini) TIDAK diisi ulang. |
| logistics_deliveries | — | services/logistics_*.py, routers/documents.py | Pengiriman logistik; `orders[]` memuat id pelanggan bersarang (ikut dipindah gabung). `sj_gagal[]` = surat jalan yang dibatalkan sesudah truknya jalan, `truk_gagal` = perjalanan yang gagal sebelum barangnya jadi diambil sendiri (dasar ongkirnya, G4-A). `angkut_gagal` = kendaraan atau ekspedisi yang gagal itu, untuk pengiriman tanpa perjalanan. |

## ADDENDUM — Collections registered during copy+fix session (2026-07-05)

> Koleksi berikut sudah dipakai di kode lintas router/service namun belum tercatat eksplisit
> di atas. Didaftarkan resmi di sini + di allowlist `scripts/validate_compliance.py`
> (CHECK 8 ENTITY_REGISTRY & CHECK 13 NAMING). Semua adalah domain-entity yang sah.

| Collection | Prefix/ID | Router utama | Catatan |
|-----------|-----------|--------------|---------|
| vendor_bills | vb_ | routers/vendor_bills.py | Tagihan vendor (AP). owner_entity_id SCOPED. |
| landed_cost_vouchers | lcv_ | routers/landed_cost.py | Voucher biaya masuk (impor/logistik). |
| rfqs | rfq_ | routers/rfq.py | Request for Quotation (procurement). |
| tax_invoices_in | tii_ | routers/input_tax.py | Faktur Pajak Masukan (PPN in). |
| credit_notes | cn_ | routers/sales_returns.py, crm | Nota kredit pelanggan. |
| amendment_reasons | amr_ | services/amendment_service.py, services/penalty_service.py | FASE G-1/G-2 — taksonomi label alasan koreksi & keputusan denda (dikelola admin). |
| customer_balances | cbl_ | services/customer_balance_service.py, routers/customer_balances.py | CR-T2 — saldo piutang tersimpan per (pelanggan, PT), turunan (hitung ulang penuh; INV-BAL-01/02). |
| `mkt_campaign_costs` | mcc_ (nomor `MCC-`) | services/marketing_cost_service.py, routers/marketing.py | COMM-04 — realisasi biaya kampanye pemasaran (uang satu PT: kas + jurnal Beban Pemasaran). `entity_id` SCOPED. Didaftarkan 18 Nov 2026 (gate L0: sudah di `scripts/verify_contract.py`, belum di sini). |
| `roll_label_prints` | rlp_ | services/rfid_print_service.py, services/putaway_order_service.py | LN-042-T03 — histori cetak label roll, append-only (satu baris per label; `reprint`, `print_seq`). `owner_entity_id` mengikuti pemilik roll (SCOPED). Didaftarkan 18 Nov 2026 (gate L0). |
| `roll_corrections` | rcor_ (nomor `KOR-<roll_no>-<urut>`) | services/roll_correction_service.py, routers/inventory.py, routers/handheld.py | ADAPTASI P4 — dokumen Ubah data roll (ERP/C5): `changes`, `before`/`after` (qty, lot tampil, grade, rak, catatan), `reason`, `actor`, `source` (`erp` / `handheld:<alat>`), `adaptasi`, `status` processing→applied·partial·failed, `applied[]`, `movement_ids[]`; jurnal selisih qty (mode adaptasi mati) lewat `post_durable`: `gl_plan`, `gl_status`/`gl_error`/`journal_entry_id` (source_type `cycle_count_variance`, source_id = id dokumen). Roll membawa kunci sementara `correction_op` + urutan `correction_seq`. `entity_id` = PT pemilik roll (SCOPED). |
| payment_plans | pyp_ | services/payment_plan_service.py, services/billing_schedule_service.py, routers/payment_plans.py | FASE G-2 — rencana pembayaran fleksibel per dokumen (DP/cicilan/milestone), nomor `<ENT>/RPB-#####`. CR-T2: juga jadwal tagihan mesin (`origin: term`, tanpa nomor) — satu jadwal hidup per pesanan. Scoped `entity_id`. PK-09: `schedule_history[]` (`at` · `by` · `reason` · `lines_before`) — satu butir tiap ubah baris jadwal; status & terbayar baris tidak dari klien. PM-T2: `lines[].pay_code` = kode bayar baris tagihan (`payment_codes`, diisi `payment_code_service.ensure_for_line`). |
| penalties | pnl_ | services/penalty_service.py, routers/payment_plans.py | FASE G-2 — nota denda keterlambatan (`draft` tanpa jurnal → `issued`/`waived`/`adjusted`/`paid`), nomor `<ENT>/DN-DENDA-#####`. Scoped `entity_id`. CR-T4: lahir dari SEMUA jadwal hidup (`payment_plans` `origin` `term` jadwal tagihan CR-T2 maupun `manual`; `plan_id` = jadwal, `line_seq` = baris) — jalur "pesanan tanpa rencana" (`plan_id: ""`, `line_seq: 0`) tidak lagi membuat nota baru; `policy_snapshot` = aturan yang dipakai (`penalty_service.penalty_policy`) + `sources` {mode, base, rate_pct_per_month, cap_pct, grace_days, min_amount: `global`·`pt`·`pelanggan`·`rencana`} + `waiver` ({reason, valid_until} bila bebas denda) — diperbarui selama nota masih `draft`. PK-08: `days_prior` (hari yang sudah dimuat nota sebelumnya untuk baris yang sama; `billable_days` = hari nota ini saja, `days_late` kumulatif), `payments[]` (`id` pnp_ · `amount` · `method` · `account_id` · `cash_txn_id` · `status` pending→applied→done · `at` · `by` · `cash_doc`), `adjustments[]` (`seq` · `from` · `to` · `delta` · `reason_code` · `je_id` · `at` · `by`; jurnal pembalik `<id>:adjust:<seq>`). Bayar denda = kas `cash_transactions` `cash_pnl_<id pembayaran>` (`ref_type: "penalty"`, `ref_id` = nota, lawan 1-1270). |
| payment_variance_decisions | pvd_ | services/payment_variance_service.py, routers/payment_variance.py | FASE G-3 — keputusan **selisih pembayaran** (lebih/kurang bayar), nomor `<ENT>/SLB-#####`. Jenis: `outstanding`/`reschedule`/`writeoff`/`deposit`/`allocate`/`refund` (+`rounding_*` otomatis, +`ap_*` sisi supplier). Wajib `reason_code` & pemutus; pemindahan uang selalu ber-jurnal; `status: reversed` bila dianulir. Scoped `entity_id`. PK-19: `status` `pending` → `done` · `failed` · `reversed` (niat dulu; ulang dengan pilihan sama meneruskan), `plan[]` (baris rencana efek: `{order_id, amount, deposit_taken, allocated, ar}` untuk alih deposit; `{order_id, amount}` untuk hapus sisa), `gl_status`/`gl_error`/`journal_entry_id` (jurnal keputusan, PK-18; jenis registri `payment_variance`), `reversal_gl_status`/`reversal_gl_error` + `reversal_steps.deposit_restored` (pembatalan), `error` (galat efek terakhir). Jurnal alih deposit per baris `source_id = <id>:<id pesanan>`. |
| credit_overrides | cro_ | services/credit_override_service.py, services/credit_gate.py, routers/crm.py, routers/so_approvals.py | Izin kredit (pending→approved). CR-T3: `scope` pesanan/pelanggan, `amount` > 0, `remaining_amount`, `valid_until`, `reason_code`/`reason_label`, `used_by[]`. |
| credit_gate_rejections | cgr_ | services/credit_gate.py, routers/crm.py | CR-T3 — pesanan yang ditolak gerbang kredit saat dibuat (potret eksposur + isi permintaan). Scoped `entity_id`. |
| collection_followups | cf_ | routers/crm.py | Follow-up penagihan AR. CR-T5: + `promise_date`, `promise_amount` (janji bayar; status dihitung saat dibaca, `services/credit_desk_service.py`). |
| sales_targets | st_ | routers/hr_kpi, home | Target penjualan per sales/periode. |
| sales_incentives | si_ | routers/incentive_rates, home | Perhitungan insentif sales. |
| login_attempts | la_ | routers/auth.py | Log percobaan login (rate-limit/security). |
| hr_employees | emp_ | routers/hr*.py | Master karyawan (SCOPED). |
| hr_attendance | att_ | routers/hr_attendance.py | Absensi harian. |
| hr_devices | dev_ | routers/hr_tracking.py | Device absensi/tracking. |
| hr_field_tracks | trk_ | routers/hr_tracking.py | Jejak posisi lapangan (live tracking). |
| hr_geofences | gf_ | routers/hr_tracking.py | Area geofence kunjungan. |
| hr_kpi | kpi_ | routers/hr_kpi.py | KPI karyawan/periode. |
| hr_leave_requests | lv_ | routers/hr_leave.py | Pengajuan cuti. |
| hr_org_units | org_ | routers/hr.py | Unit organisasi (struktur). |
| hr_overtime | ot_ | routers/hr_attendance.py | Lembur. |
| hr_shifts | shf_ | routers/hr_attendance.py | Shift kerja. |
| hr_visits | vis_ | routers/hr_tracking.py | Kunjungan lapangan sales/karyawan. |

> **Modul Digitalisasi Formulir Sukacita (Petty Cash / PD · Settlement · Kendaraan)** — koleksi baru
> FASE 0-5: `cash_advances`, `cash_advance_settlements`, `expense_categories`, `vehicles`, `vehicle_usage_logs`.
> Semua entity-scoped (`entity_id`), terdaftar di `entity_scope.SCOPED_COLLECTIONS` &
> `verify_contract.CANONICAL_COLLECTIONS`.

| Collection | Prefix/ID | Router utama | Catatan |
|-----------|-----------|--------------|---------|
| cash_advances | ca_ (number: {PT}/PD-#####) | routers/cash_advances.py | Form Pengajuan Dana (PD). State-machine draft→pending_atasan→pending_pimpinan→pending_finance→approved→disbursed→settled. SCOPED. |
| cash_advance_settlements | stl_ (number: {PT}/STL-#####) | routers/cash_advances.py | Laporan Pertanggungjawaban (LPJ) atas PD. Posting GL saat approved (Dr beban/Cr Kas Kecil). SCOPED. PK-44: `refs[]` (G-4) — relasi `parent` ke PD-nya ditulis saat lahir (jenis dokumen `cash_settlement`). PK-24: lihat blok "PK-24 — kas kecil" di bawah. |
| expense_categories | — (code kategori) | routers/cash_advances.py | Mapping kategori beban petty cash → akun COA (6-4100..6-4900). Config. |

**PK-24 — kas kecil (pengembalian sisa uang muka, LPJ terkunci, lampiran).** Tanpa migrasi: LPJ lama tanpa field baru
tetap terbaca (LPJ `posted_to_gl` lama yang bersisa tidak dibuka kewajiban kembalinya — keputusan pemilik, H3).

| Koleksi · field | Tipe | Arti |
|---|---|---|
| `cash_advance_settlements.status` | teks | `draft` → `submitted` → **`approved`** (disetujui, jurnal belum terbit/gagal) → `posted_to_gl`; `rejected` (pembuat bisa `POST …/reopen` → `draft`). Ubah & lampiri hanya `draft`; setujui/tolak hanya `submitted` |
| `cash_advance_settlements.gl_status`, `gl_error`, `gl_failed_at`, `journal_entry_id` | menurut PK-18 | Status jurnal LPJ (`post_durable`); gagal → panel Posting Gagal jenis `petty_cash_settlement` |
| `cash_advance_settlements.sisa_dikembalikan` | `{amount, status: none\|open\|returning\|returned, cash_txn_id, cash_txn_number, journal_entry_number, account_id, returned_at, returned_by, returned_by_id, last_error}` | Sisa uang muka (uang muka − pengeluaran) yang harus kembali; ditulis saat LPJ dijurnal, ditutup `POST …/return-remainder` (kas masuk `ref_type="cash_advance_return"`, `ref_id` = id LPJ: Dr kas / Cr `kas_bank.uang_muka_karyawan`) |
| `cash_advance_settlements.attachments[]` | `{id, filename, content_type, size, path, uploaded_by, uploaded_by_id, uploaded_at}` | Bukti pengeluaran (`services/storage_service`, `cash_advance_settlements/{id}/{att}.{ext}`); wajib ≥ 1 saat diajukan bila `finance.lpj_wajib_lampiran` menyala untuk PT itu |
| `cash_advance_settlements.submitted_by_id`, `approved_by_id`, `rejected_by_id`, `reopened_by_id` (+ nama & waktu) | teks | Id pelaku (bahan kontrol dua orang) |
| `cash_advance_settlements.hutang_reimburse.paid_by_id`, `.account_id` | teks | Pembayar & rekening bayar reimburse |
| `cash_advances.disbursed_by_id`, `disbursement.account_id`, `disbursement.disbursed_by_id` | teks | Pencair & rekening sumber pencairan (kontrol `kontrol.cairkan_uang_muka.*`, pembanding = pemohon PD) |
| vehicles | veh_ | routers/vehicle_logs.py | Master kendaraan ringan (no_polisi/nama/jenis). SCOPED. |
| vehicle_usage_logs | vhl_ (number: {PT}/VHL-#####) | routers/vehicle_logs.py | Laporan Penggunaan & Biaya Kendaraan (km, BBM, tol, parkir). SCOPED. |

> **Fix terkait:** `routers/hr_payroll.py` sebelumnya query `db.entities` (koleksi salah/kosong) →
> diperbaiki ke `db.business_entities` agar nama entitas muncul benar di PDF slip gaji.

---

### Platform Dokumen (PDF · WhatsApp · e-Sign) + Payroll Slip  [DIDAFTARKAN 2026-07-26]

Empat koleksi ini sudah dipakai mesin sejak lama tetapi **belum pernah tercatat** di registry,
sehingga muncul sebagai WARN `[ENTITY_REGISTRY]`/`[NAMING]` di `validate_compliance`.
Didaftarkan di sini beserta penulis/pembacanya yang sebenarnya.

| Collection | Prefix/ID | Penulis (SSOT) | Pembaca | Catatan |
|-----------|-----------|----------------|---------|---------|
| `document_deliveries` | `wadlv_` | `services/delivery_service.py:108` | `routers/pdf.py:141`, `delivery_service.list_deliveries()` | Arsip pengiriman dokumen PDF via kanal (WhatsApp). Menyimpan `doc_type`, `source_id`, `to`, `caption`, `status`, `provider`, `simulated`, `attachment_name/size`, `trigger`, `auto`, `rule_id`. **SCOPED** (`entity_id`). Provider `simulated` tetap mencatat penuh tanpa mengirim ke jaringan. |
| `document_signatures` | `esig_` | `services/esign_service.py:138` | `esign_service` (verifikasi + status ttd di daftar dokumen) | Tanda tangan elektronik terverifikasi OTP. Menyimpan `doc_hash` (integritas isi), `verification_code` (QR publik `/verify-document/<code>`), `signer_name/role`, `signature_b64`, `ip`, `channel`. Pasangannya `esign_requests` (OTP, attempts, expiry). **SCOPED**. |
| `hr_payslips` | `id` + `number` | `services/hr_payroll_service.py:287` (`insert_many`) | `routers/hr.py:344` (profil karyawan), `hr_payroll_service:295/366` | Slip gaji per karyawan per periode. Turunan dari `hr_payroll_runs` (bukan sumber). Menyimpan komponen PPh21 metode **TER** (`ter_category`, `pph21_rate`), BPJS (`bpjs_emp/er`), lembur (`overtime_auto_min`/`overtime_filed_min`), `pdf_url`. G1-A (PY-07a): `commission_error` = pesan galat mesin komisi slip itu (komisi 0, proses tertahan); daftar per proses di `hr_payroll_runs.commission_errors` (`[{employee_id, employee_name, message}]`, ditulis saat dibuat/dihitung ulang; kosong = tidak ada galat). **SCOPED**. |
| `pdf_templates` | kunci majemuk `doc_type` + `entity_id` | `services/pdf_service.py` (`save_template_cfg`, `reset_template_cfg`) | `pdf_service.get_template_cfg` (`build_document`), `routers/pdf.py` (`/api/pdf/templates*`) | Konfigurasi template cetak BERLAPIS: bawaan kode → `__default__` grup → jenis dokumen grup → `__default__` PT → jenis dokumen PT. Lapisan grup menyimpan konfigurasi penuh (`__default__`) atau perbedaan (jenis dokumen); `config`, `version`, `updated_by`, `updated_at`. **KP-T6** — `entity_id`: `"all"` (semua PT) atau id PT; baris lama tanpa `entity_id` dibaca sebagai `"all"` (diisi `scripts/migrate_kpt6_template_pt.py`, H3). Lapisan PT hanya `intro_text`, `closing_note`, `footer_text`, `show_place_date`, `place`, `signature_slots`, `watermark_text`, `watermark_opacity` (`PT_LAYER_KEYS`). Indeks unik wajib `uq_doctype_entity` (`indexes.REQUIRED_UNIQUE_INDEXES`). |
| `document_branding` | kunci `entity_id` | `services/pdf_service.py` (`save_branding`, `resolve_identity`) | `pdf_service.get_branding` (semua dokumen cetak, kartu warna, jejak cetak, materi pemasaran), `entity_readiness_service` (kesiapan logo/kop & penanda tangan) | Kop per PT. **KP-T6** — yang masih DITULIS hanya gambar & tanda tangan: `logo_b64`, `header_image_b64`, `footer_image_b64`, `stamp_b64`, `signatures[]` ({label, role, name, signature_b64}). Teks lama `company_name`, `address`, `phone`, `email`, `website`, `npwp`, `tagline` tidak dihapus dan tetap DIBACA (menang atas Profil PT) sampai PT itu diselesaikan pemilik (`POST /api/pdf/branding/{id}/identity` → `identity_resolved_at`, `identity_resolved_by`, `identity_resolved_action` `pakai_profil`/`salin_ke_profil`, `identity_resolved_reason`). Membatalkan: kosongkan `identity_resolved_at`. |
| `hr_kpi` | `hkpi_` | `services/hr_kpi_service.py:51` | `routers/hr.py:346`, `routers/hr_kpi.py` | KPI karyawan per periode (`metric`, `target`, `actual`, `score`, `weight`). **SCOPED**. |
| `rnd_person_divisions` | kunci majemuk `entity_id` + `name` | `services/rnd_org_service.py:set_member_division` | `rnd_org_service.division_map/list_members`, `services/rnd_kpi_service.py` (kolom & filter DIVISI), `services/approval_matrix_service.py` | **PS-17 (D-13)** penempatan divisi orang R&D. Disimpan per-NAMA karena desainer sering BUKAN akun user (hanya nama pada round sample); bila namanya seorang user, nilainya dicerminkan ke `users.division`. 1 orang = 1 divisi. **SCOPED** (`entity_id`). |
| `approval_matrix_log` | `amlog_` | `services/approval_matrix_service.py:record` | `services/approval_matrix_service.py:log`, `routers/approvals_matrix.py` (`GET /api/approvals/matrix-log`), `MyApprovalsView` (panel Jejak Persetujuan) | **PS-20 (D-14)** jejak keputusan matriks persetujuan divisi untuk 4 tahap (`design_acc`, `sample_acc`, `po_custom`, `purchase_request`): siapa memutus, tingkat berapa, hasilnya, dan **percobaan yang ditolak sistem** (`violation=true`, mis. peran salah / pengaju menyetujui dokumen sendiri). Jejak ganda juga ditulis ke `audit_logs` (`approval_matrix_*`). **SCOPED** (`entity_id`). |

> 🔴 **BUG DITUTUP 2026-07-26 (ditemukan setelah `check_imports` diperbaiki):**
> `routers/hr.py:346` membaca `db.hr_kpi_entries` — koleksi yang **nol penulis** di seluruh repo
> (0 dokumen). Akibatnya seksi **KPI di profil karyawan selalu kosong** tanpa error.
> Koleksi yang benar adalah **`hr_kpi`** (6 dokumen di data demo, field `employee_id`/`period`/`score`).
> Sudah diperbaiki. `hr_kpi_entries` **tidak dipakai lagi** — jangan dihidupkan kembali.

**Dibuat:** 28 Mei 2026 · **Update IA:** 15 Jun 2026 (planned entities KN_14) · **Update H5:** 01 Jul 2026 (hr_kpi, design_gallery, integrations) · **Update G-1:** Gelombang 3 (hr_shifts, hr_geofences, hr_attendance, hr_devices, hr_field_tracks, hr_visits, tax_pph_records) · **Update 2026-07-26:** document_deliveries, document_signatures, hr_payslips, hr_kpi didaftarkan  
**Update wajib:** Setiap kali ada entitas baru ditambahkan  
**IA induk:** `KN_14_INFORMATION_ARCHITECTURE.md` (SSOT triangle: KN_14 ⇄ KN_13 ⇄ ENTITY_REGISTRY)


---

## ADDENDUM — FASE G-6b (lanjutan Transaksi Antar Entitas) · 2026-08-06

### interco_returns   *(prefix `icr_` · nomor `<ENT>/ICR-#####` · SCOPED `entity_id`)*
**RETUR ANTAR-PT** — jalan resmi ketika barang antar-PT SUDAH berpindah (pembatalan
dokumen sengaja ditolak saat itu). **Dokumen kembar**, satu per PT:
`role="returner"` (nota retur di PT pembeli) ↔ `role="receiver"` (nota kredit di PT
penjual), saling menunjuk `return_pair_id` + `counterpart_id`/`counterpart_number`.

```
id · number · return_pair_id · role(returner|receiver) · entity_id
origin_pair_id · origin_number
seller_entity_id/name · buyer_entity_id/name
items[] {product_id, sku, product_name, unit, quantity, unit_price, line_subtotal, notes}
subtotal · tax_apply · tax_rate · tax_amount · grand_total · returned_cost
reason (WAJIB ≥5 huruf) · notes · doc_date
status: draft → approved → completed  (+ cancelled)
warehouse_transfer_id/code/status   (tugas gudang ARAH BALIK)
timeline[] · created_by/at · approved_by/at · completed_by/at · cancel_reason
```
* Jurnal (`source_type="interco_return"`): `{rp}:seller` `{rp}:buyer` (sisi dokumen,
  saat disetujui) · `{rp}:goods_out` `{rp}:goods_in` (sisi barang, saat tugas gudang
  selesai). Akun: 4-1000 · 2-1200 · 1-1250 · 2-1250 · 1-1310 · 1-1500 · 1-1300 · 5-1000.
* RBAC: `interco:{return, approve, ship}` · **dual-control**: pembuat ≠ penyetuju.
* Invarian: **INV-IC-08**. Endpoint: `/api/interco/returns*`,
  `/api/interco/transactions/{id}/returnable`.
* **JANGAN BUAT**: koleksi retur antar-PT lain (`intercompany_returns`,
  `ic_returns`), dan JANGAN mengedit `grand_total` transaksi asal — retur dicatat
  sebagai `returned_amount`/`returned_subtotal`/`returned_tax`/`returned_cost`/
  `returned_qty` pada dokumen kembar transaksi (ledger append-only).

### tax_invoices / tax_invoices_in — kini juga memuat **FAKTUR PAJAK INTERNAL**
Transaksi antar-PT ber-PPN menerbitkan pasangan dokumen pajak di koleksi yang SUDAH
ADA (sengaja tanpa koleksi baru, supaya rekap `vat_summary` & layar Pusat Pajak ikut
memperhitungkannya tanpa perubahan di sana). Penanda: `source_type="interco"` ·
`is_internal: true` · `interco_pair_id` · `interco_seller_id`/`interco_buyer_id` ·
`counterpart_faktur_id`/`counterpart_faktur_number` · `needs_replacement` (+ `_note`).
`order_id` KOSONG untuk dokumen internal (referensinya `interco_pair_id`).
Invarian: **INV-IC-07**. Jalur pengganti umum (`/api/tax-invoices/{id}/replace`)
MENOLAK dokumen internal dengan kalimat menuntun ke layar Antar Entitas.

### interco_accounts — field baru
`returned_amount` (Σ retur yang berlaku) · `last_activity_at` (aktivitas NYATA
terakhir: dokumen terbuka & settlement — dipakai untuk umur saldo, menggantikan
`updated_at` yang bisa direset oleh hitung-ulang; lihat KN-G6-IDLE-FAKE).

### intercompany_eliminations — field baru (auto G-6)
`g6_unsold_ratio` · `g6_subtotal_effective` · `g6_cost_effective` · `g6_qty_base` ·
`g6_qty_remaining` — jejak angka yang dipakai mesin eliminasi, dibaca invarian
INV-IC-03 & layar Rapor Margin Grup (satu sumber kebenaran, bukan dua rumus).
**PK-31 — field `g6_*` di atas hanya ada di entri LAMA (satu per pasangan, tanpa `period_key`); entri baru per bulan
di bawah.**

### PK-31 — eliminasi antar-PT per bulan, rantai roll, refund retur sesudah lunas
Mesin: `backend/services/interco_elimination_engine.py` (`pair_state`, `period_entry`, `sync_period`, `eliminations_for`).
| Koleksi · field | Tipe | Arti |
|---|---|---|
| `intercompany_eliminations.period_key` | `YYYY-MM` | Entri otomatis antar-PT **satu per pasangan per bulan** (`source_g6_pair_id` + `period_key`, indeks unik `uq_pair_period`); `effective_date` = hari terakhir bulan; `lines` = keadaan akhir bulan − akhir bulan sebelumnya |
| `.cumulative` / `.previous` | objek | Potret keadaan akhir bulan / akhir bulan sebelumnya `{revenue, cogs, urp, delivered, unsold_ratio, moved_len, sold_len, ic_balance}` |
| `.frozen` | bool | Bulan sudah ditutup di PT penjual DAN pembeli; entri beku tidak ditimpa (hitung ulang yang berbeda → `stale`, INV-IC-03) |
| `.period_label`, `.seller_number` | teks | "Desember 2026"; nomor dokumen penjual |
| `inventory_rolls.cost_basis.chain[]` | larik `{interco_pair_id, interco_number, seller_entity_id, buyer_entity_id, unit_price, previous_unit_cost, at}` | Satu unsur per perpindahan antar-PT (`interco_service.on_warehouse_task_executed`); retur antar-PT membuang unsur pasangan asal; potongan roll mewarisi `cost_basis`. Tingkat atas `cost_basis` tetap = perpindahan terakhir. Roll lama tanpa `chain` dikenali dari `cost_basis.interco_pair_id` |
| `interco_transactions.refund_due`, `.refund_paid`, `.refund_ids` | angka · larik | `refund_due = max(0, returned_amount + settled_amount − grand_total)` (ditulis `interco_return_service._refresh_origin`, kedua dokumen kembar); `refund_paid` dinaikkan CAS oleh refund; `refund_ids` = id refund yang sudah diterapkan |
| `interco_accounts.refund_due`, `.refund_paid`, `.refund_outstanding`, `.refund_count` | angka | Σ per arah dagang; `refund_outstanding` = Σ (`refund_due − refund_paid`); tidak masuk `outstanding` |
| `interco_settlements.kind` | `settlement` (bawaan, field tidak ada) · `refund` | Refund (`POST /api/interco/refunds`, izin `interco.settle`): `payer_entity_id` = PT penjual; jurnal `{id}:payer` Dr 1-1250 / Cr kas, `{id}:payee` Dr kas / Cr 2-1250; kas kembar `ref_type="interco_settlement"` |
Migrasi entri lama → per bulan: `scripts/migrasi_pk31_eliminasi_per_periode.py` (baca-saja; `--apply` = H3).
⚠️ JANGAN membuat koleksi eliminasi kedua (`interco_eliminations`, `consolidation_entries`) — pakai `intercompany_eliminations`.

### customer_prices — F1b (D-14) **Daftar Harga per Pelanggan** (harga langganan)
Collection: `customer_prices`   Prefix: `cpr_`   Router: `routers/customer_prices.py`
Service: `services/customer_price_service.py`   SCOPED via `entity_id` (entity_scope.SCOPED_COLLECTIONS).

Menjawab "harga tetap pelanggan X untuk produk Y" — beda dari `entity_prices` (harga per PT)
dan dari `price_approvals` (izin potong harga). Rantai resolusi SATU definisi
(`customer_price_service.resolve_many`, dipakai SO, POS, dan grid):
    harga khusus disetujui → harga pelanggan → harga PT → harga umum (`products.price`)

Field: `{id, entity_id, customer_id, customer_name, product_id, sku, product_name,
base_unit, sell_price (per base unit), currency, valid_from, valid_until, is_listed,
status (active|pending_approval|rejected|inactive), price_approval_id, guard{...},
note, created_by, created_by_id, approved_by/approved_at | rejected_by/rejected_at |
revoked_by/revoked_at, created_at, updated_at}`

PENJAGAAN HARGA: harga di bawah batas bawah (harga PT / HPP — dihitung
`services/price_guard_service.py`, diatur 3 kunci `pricelist.customer_price_*` di Pusat
Pengaturan) TIDAK langsung berlaku. Record disimpan `pending_approval` dan pengajuan
dibuka di `price_approvals` (`source="customer_pricelist"`, `customer_price_id`) —
MESIN PERSETUJUAN YANG SUDAH ADA, bukan koleksi/alur baru. Approve → record `active`;
reject → `rejected`; aturan diakhiri (`/revoke`) → record `inactive`.

⚠️ JANGAN BUAT koleksi baru: `customer_pricelists`, `harga_pelanggan`,
`contract_prices` — gunakan `customer_prices`.
⚠️ Record `price_approvals` yang punya `customer_price_id` BUKAN aturan harga khusus
tersendiri (hanya jejak keputusan) → dikecualikan dari resolusi aturan STANDING.

### price_approvals — field baru (F1b)
`source` (`sales_request` bawaan | `customer_pricelist`) · `customer_price_id` ·
`guard{floor, floor_from, threshold, basis, hpp, entity_reference, below_floor, gap,
gap_pct, margin_pct, reasons[], summary, tolerance_pct}` (snapshot batas bawah saat
diajukan) · status baru `cancelled` (pengaju menarik) dan `revoked` (approver
mengakhiri aturan yang sudah disetujui, lewat `POST /api/price-approvals/{id}/revoke`
— sebelumnya aturan `approved` TIDAK BISA dihentikan sama sekali) ·
`revoked_by`/`revoked_by_name`/`revoked_at`.

---
## ADDENDUM — FASE D (Permintaan Desain + peran ke-7 `designer`) · 2026-08-20

### design_requests   *(prefix `dsr_` · nomor `<ENT>/DSR-#####` · SCOPED `entity_id`)*
**PERMINTAAN DESAIN ("Design PO")** — dokumen **PEKERJAAN DESAIN**: siapa mengerjakan,
kapan tenggatnya, dan apa keputusan atasannya. Sebelum ini penugasan desain hidup di
WhatsApp, jadi tidak ada satu pun angka yang bisa menjawab "desain ini diminta siapa,
untuk pesanan mana, berapa lama dikerjakan, dan berapa kali direvisi".

Collection: `design_requests`   Prefix: `dsr_`   Router: `routers/design_requests.py`
Service: `services/design_request_service.py`   Schema: `schemas_design_request.py`
SCOPED via `entity_id` (`entity_scope.SCOPED_COLLECTIONS`) · `doc_refs` type
`design_request` · dipantau `scripts/gate_residue.py` WATCH · index di `indexes.py`.

```
id · number (<ENT>/DSR-#####) · entity_id · line_code        (FASE L: snapshot lini)
source (so | customer | internal)
so_id · so_number · customer_id · customer_name
requested_by · requested_by_id · requested_at
assigned_to · assigned_name · division · assigned_at         (desainer)
due_date · brief (min. 5 huruf) · target_type (motif | pattern | artwork)
color_targets[] {color_id, code, name, hex}                  (dari Pustaka Warna)
status: draft → submitted → assigned → in_progress → delivered → approved
        (+ revision → kembali ke desainer · cancelled)
gallery_ids[]            (hasil kerja → `design_gallery`, 1..n VERSI)
delivered_at · decided_by · decided_at · reject_reason · revision_count
cancelled_reason · history[] · created_at · updated_at
```

**BATAS TEGAS ANTAR TIGA DOKUMEN DESAIN** (melanggarnya = melahirkan dokumen ke-4 yang
saling menimpa, dan rapor mana pun jadi tidak bisa dipercaya):
* `design_requests` = **pekerjaan siapa & kapan** (penugasan · tenggat · keputusan)
* `design_gallery`  = **artwork-nya** (berkas · versi · kode `DSG-…` · ACC · bintang)
* `md_specs`        = **angka tekniknya** (gramasi · lebar · konstruksi → melahirkan produk)

* **RBAC** (modul `design_request`, `permissions_config.py`):
  `view` admin·manajer·Admin Sales·**Desainer** (desainer: HANYA tugasnya — pagar
  kepemilikan di router, pola E8.4) · `create` admin·manajer·Admin Sales ·
  `update`/`assign`/`decide`/`cancel` admin·manajer ·
  `deliver` admin·manajer·**Desainer** · `report` admin·manajer.
* **Antrean keputusan**: `approval_backlog_service.QUEUES` baris `design_request`
  (`status="delivered"`) → muncul di KPI beranda & Pusat Persetujuan. Pintunya
  (`/approve`, `/reject`) terdaftar di `verify_approval_queues.DOOR_QUEUE`
  (**INV-APPR-01**) dan punya hitung-ulang mandiri di `verify_home_kpi.EXPECT`
  (**INV-HOME-01**). `revision` SENGAJA tidak dihitung: bolanya sudah kembali ke
  desainer, bukan di meja atasan.
* **Alasan WAJIB** saat minta revisi / batal (`reason`) — revisi tanpa alasan adalah
  cara termurah membuat desainer mengulang kerja tanpa tahu apa yang salah.
* **`deliver` wajib menunjuk artwork NYATA** di `design_gallery` badan usaha yang sama
  (bukan catatan bebas "sudah dikirim lewat email").
* **Jejak dua arah**: dibuat dari SO → `doc_refs.safe_link(design_request ↔ sales_order,
  "parent")`; panel "permintaan desain untuk pesanan ini" lewat
  `GET /api/design-requests-for-so/{so_id}`.
* **Rapor**: `GET /api/design/reports/by-designer` (lintas desainer — izin `report`,
  wewenang atasan) dan `GET /api/design/reports/mine` (**angka DIRI SENDIRI** — izin
  `view` saja, tanpa satu nama rekan pun; pola privasi PS-18 seperti
  `/rnd/reports/my-kpi`). Keduanya dihitung dari dokumen, tidak pernah diketik.
* Layar: `features/design/DesignRequestsView.jsx` (papan kanban + daftar berhalaman
  + Unduh CSV) · `DesignRequestCreateModal` · `DesignRequestDetailPanel` ·
  `DesignerReportPanel` · `MyDesignerReportPanel`. Nav: hub **Desainer**
  (`designer-hub`) tab "Permintaan Desain".

⚠️ **JANGAN BUAT** koleksi baru: `design_orders`, `design_po`, `permintaan_desain`,
`design_tasks`, `design_assignments` — gunakan `design_requests`.
⚠️ **JANGAN** menyimpan berkas/versi artwork di sini (itu `design_gallery.files[]`),
dan JANGAN menyimpan gramasi/lebar/konstruksi di sini (itu `md_specs`).

### design_gallery — field baru (FASE D)
`request_id` — tautan balik ke `design_requests` yang melahirkan artwork ini (satu
permintaan boleh punya beberapa versi, jadi relasinya 1-permintaan → n-galeri).
Perbaikan **DRIFT D4**: `code` (`DSG-<slug>-NN`) kini WAJIB terisi saat artwork dibuat;
`scripts/migrate_design_codes.py` mengisi entri lama (idempotent).

### users — peran ke-7 `designer` (FASE D)
`users.role` menerima `designer` (registry: `backend/role_registry.py`, cermin layar
`frontend/src/config/roles.js`). **Bukan** koleksi baru — peran adalah nilai, bukan
entitas. Wilayahnya SENGAJA sempit: papan pekerjaannya + galeri karyanya + Profil Saya.
Akun demo: `designer@kainnusantara.id` (lihat `memory/test_credentials.md`).
⚠️ Daftar peran TIDAK boleh di-hardcode lagi di gate/POC — baca dari registry
(pelajaran FASE D: `check_nav_map.py` CRASH `KeyError: 'designer'` karena daftar basi).

### ocr_samples · ocr_sample_runs — Sampel Uji OCR (2026-09-28)
`ocr_samples` (prefix `ocs_`, SCOPED per entitas): foto SJ nyata (`files[]` — path storage, boleh berbagi
dengan `goods_receipts.files[]`) + kunci jawaban `answer {dn_number, dn_date, supplier_name, lines[{qty, unit,
rolls, po_ref, is_non_stock}]}` yang dicek manusia. `ocr_sample_runs` (prefix `ocr_run_`, SCOPED): hasil uji per
sampel + ringkasan akurasi per field (gerbang: nomor SJ ≥98%, qty & satuan ≥95%). Layanan:
`backend/services/ocr_sample_service.py`, router `/api/ocr-samples`.
`supplier_dn_profiles` — field baru: `corrections[]` (koreksi manusia terakhir, maks 30) & `format_notes`
(catatan admin) → dikirim ke AI sebagai petunjuk saat membaca SJ mitra yang sama (belajar dari koreksi).

## KF-T6 — kontrol "harus dua orang" (field pengaju & potret aturan)

Aturan "pengaju tidak boleh memutuskan sendiri" dibaca dari `kontrol.<aksi>.min_orang` / `.batas_nominal`
(`backend/config_catalog_kontrol.py`, pembantu `services/dual_control.py`). Titik pengajuan yang dulu hanya menyimpan
NAMA pengaju kini juga menyimpan id akun (pembanding nama tetap dipakai untuk dokumen lama):

| Koleksi · field baru | Diisi oleh |
|---|---|
| `warehouse_transfers.requested_by_id` | `POST /transfers`, `POST /transfers/inter-company` |
| `cycle_count_sessions.submitted_by_id` | submit sesi opname |
| `purchase_returns.created_by_id` | `POST /purchase-returns` |
| `hr_payroll_runs.submitted_by_id` | `submit_run` |
| `cash_advances.created_by_id`, `cash_advance_settlements.created_by_id` | buat pengajuan dana / LPJ |
| `makloon_orders.steps[].claim.proposed_by_id` | `propose_claim` |

Potret aturan saat diputus (dibaca invarian `scripts/verify_data_integrity.py`): `period_unlock_requests.kontrol_dua_orang`
(INV-CLS-02) dan `doc_amendments.kontrol_dua_orang` (INV-AMD-02) = `{dua_orang, sendiri, admin_sendiri}`. Sakelar lama
`approval.matrix_sod` dan `amendment.dual_control` berstatus `not_used` (dipindahkan sekali jalan, penanda
`system_settings{scope:"__migrations__"}.kft6_kontrol`). Jejak Admin yang memutuskan sendiri: `approval_matrix_log`
`outcome = "diputuskan sendiri oleh admin"` (`stage` = nama aksi).


## TX-T1 — potret aturan pajak di dokumen & data pajak pelanggan (K-33)

Aturan pajak per PT dibaca SATU pintu `backend/services/tax_config_service.py` (`tax_settings(entity_id, at)`) dari
kunci Pusat Pengaturan `tax.ppn_rate`, `tax.dpp_nilai_lain`, `tax.ppn_mode`, `tax.dpp_nilai_lain_pembilang` / `_penyebut`,
`tax.pembulatan_tingkat`, `tax.pembulatan_satuan`, `tax.kode_transaksi_diizinkan`, `tax.kode_transaksi_bawaan`,
`tax.kode_transaksi_bawaan_dpp_nilai_lain` (lapisan PT + jadwal "berlaku sejak"; PT bukan PKP → tarif 0).

| Koleksi · field baru | Isi | Ditulis oleh |
|---|---|---|
| `sales_orders.tax_snapshot`, `purchase_orders.tax_snapshot`, `vendor_bills.tax_snapshot`, `tax_invoices.tax_snapshot` | `{ppn_rate, dpp_nilai_lain, dpp_pembilang, dpp_penyebut, ppn_mode, pembulatan_tingkat, pembulatan_satuan, is_pkp, berlaku_pada}` — aturan saat dokumen dibuat (D3: tidak pernah dihitung ulang; hitung ulang dokumen = DARI potret). Faktur: potret pesanannya; dokumen lama tanpa potret dianggap 11/12 · per dokumen · dua desimal (`asal: "dokumen_lama"`, tanpa migrasi) | `compute_order_pricing` (`create_order`, pembuat PO/tagihan pemasok), `tax_invoice_service`, `interco_tax_service` |
| `sales_orders.items[].ppn_amount` | PPN baris — HANYA bila `pembulatan_tingkat = baris` | `compute_order_pricing` |
| `sales_orders.tax_override_by` | Nama pembuat pesanan tanpa PPN (melengkapi `tax_override_reason` PK-45) | `create_order` |
| `interco_transactions.tax_dpp_pembilang` / `tax_dpp_penyebut` | Faktor DPP nilai lain saat transaksi antar-PT dibuat | `interco_service.create` |
| `customers.tax_profile` | `{id_type: npwp·nik·"", nik, tax_name, tax_address, is_pkp: true·false·null, kode_transaksi ("" = ikut PT), always_tax_invoice}` — `customers.npwp` tetap pemilik nomor NPWP | `POST/PATCH /api/customers` (izin `customer.update`), `tax_config_service.periksa_profil_pajak` |
| `tax_invoices.customer_tax` | Potret pembeli: `{id_type, id_number, tax_name, tax_address, is_pkp}` | `tax_invoice_service` |
| `tax_invoices.data_incomplete` | Daftar kekurangan: `identitas_pajak`, `alamat_pajak` (penerbitan tidak ditolak di TX-T1) | `tax_invoice_service` |
| `products.tax_treatment` / `products.tax_item_code` | `kena` (bawaan) · `dibebaskan` · `tidak_dipungut` / kode barang pajak — disimpan & ditampilkan, **belum dipakai mesin** | `POST/PATCH /api/products` |

⚠️ Kode transaksi sah faktur = `tax.kode_transaksi_diizinkan` PT (dulu konstanta `KODE_TRANSAKSI_VALID`); bawaan faktur =
kode pelanggan → bawaan PT menurut DPP nilai lain (`default_kode`).

## PK-22 — penggajian: tanggal buku, hitung ulang, batal, anulir, setoran kewajiban

`hr_payroll_runs` — daur `draft → pending_approval → approved → posted → paid`; batal dari tiga status pertama →
`cancelled`; anulir dari `posted` → `void` (status antara `posting`, `paying`, `voiding` = klaim langkah). Proses
`cancelled`/`void` tidak menghalangi proses baru PT+periode yang sama (`hr_payroll_service.existing_run`). Kunci jurnal
gaji, bayar, dan pembaliknya = **id proses** (`gl_service.payroll_source_id`; proses lama tetap "{entity_id}:{period}").

| Field baru | Arti | Ditulis oleh |
|---|---|---|
| `journal_date` | Tanggal buku jurnal gaji (`periodic_posting.journal_date`: akhir periode atau hari posting, `gl.tanggal_jurnal_periodik`) | `post_run_gl` (klaim) |
| `gl_status`, `gl_error`, `gl_failed_at`, `journal_entry_id` | Penanda jurnal gaji (PK-18); `failed` → proses tetap `approved`, tampil di Posting Gagal jenis `payroll_run` | `post_run_gl` lewat `post_durable` |
| `pay_gl_status`, `pay_gl_error`, `pay_journal_entry_id` · `void_gl_status`, `void_gl_error`, `void_journal_entry_id` | Penanda jurnal bayar / pembalik (gagal → status kembali `posted`) | `pay_run`, `void_run` |
| `recalculated_at`, `recalculated_by`, `recalculated_by_id`, `recalc_count`, `recalc_claim` (sementara) | Jejak hitung ulang draf (slip diperbarui di tempat) | `recalculate_run` |
| `cancelled_by`, `cancelled_by_id`, `cancelled_at`, `cancel_reason`, `cancelled_from` | Jejak batal | `cancel_run` |
| `voided_by`, `voided_by_id`, `voided_at`, `void_reason`, `void_journal_id`, `void_journal_number` | Jejak anulir | `void_run` |
| `created_by_id`, `approved_by_id`, `rejected_by_id`, `posted_by`, `posted_by_id`, `paid_by`, `paid_by_id` | Id pelaku tiap langkah (kontrol dua orang KF-T6 `kontrol.proses_gaji.*` pada sahkan, posting, bayar) | langkah masing-masing |

`hr_payslips.status` mengikuti proses (`cancelled`, `void`).

| Collection | Prefix/ID | Penulis (SSOT) | Pembaca | Catatan |
|-----------|-----------|----------------|---------|---------|
| `hr_statutory_remittances` | `strm_` (id dari kunci idempotensi bila ada) + `number` `STR-` per PT | `services/hr_remittance_service.py:create_remittance` / `finish_remittance` | `GET /api/hr/payroll/remittances`, `/outstanding`; `PayrollRemittancesView` | **PK-22 (FY-07)** setoran hutang BPJS (2-1700, `sdm.hutang_bpjs`) dan PPh 21 (2-1800, `sdm.hutang_pph21`): `kind` (`bpjs`·`pph21`), `period` (masa gaji), `amount`, `paid_date` (= tanggal jurnal), `account_id` (rekening), `cash_type`, `contra_account_code`, `cash_txn_id`, `journal_entry_id`, `status` (`pending` → `done`), `gl_status`/`gl_error`, `reference`, `notes`, `created_by(_id)`. Satu setoran = satu kas keluar `ref_type="statutory_remittance"` (pembuat kas PK-20) → jurnal kas Dr hutang / Cr kas. Sisa kewajiban masa = Σ `totals` proses `posted`/`paid` (BPJS = `bpjs_emp + bpjs_er`, PPh 21 = `pph21`) − Σ setoran masa itu. Indeks `(entity_id, period, kind)` tidak unik; `uq_id`. **SCOPED**. |

## PK-25 — dokumen antar-PT dari kasus "pelanggan membayar ke PT yang salah"

| Koleksi · field | Tipe | Arti |
|---|---|---|
| `interco_loans.kind` | `pinjaman` (bawaan; dokumen lama tanpa field = pinjaman) · `salah_transfer` | Jenis dokumen kembar di koleksi pinjaman antar-PT. `salah_transfer` lahir dari `interco_loan_service.create_from_case` saat kasus `salah_entitas` diselesaikan |
| `interco_loans.origin` | `{kind: "finance_case", id, number}` | Kasus asal dokumen `salah_transfer` |
| `interco_loans.pair_id` / `id` | `iclp_case_{id kasus}` · `icl_case_{id kasus}_l` (PT pemilik tagihan, `role="lender"`) / `_b` (PT penerima uang, `role="borrower"`) | Tetap per kasus — sisip bersyarat, tanpa nomor baru saat diulang; `uq_id` |

Dokumen `salah_transfer` lahir `status="disbursed"`, `outstanding = nominal`, TANPA kas dan TANPA jurnal pencairan (jurnal
kedua buku = jurnal kembar kasus: PT penerima Dr 2-1950 / Cr 2-1250, PT pemilik Dr 1-1250 / Cr 1-1200). Saldonya dibaca
`interco_money_service.non_trade_outstanding` (Saldo Antar-PT non-dagang) dan dieliminasi otomatis; pelunasan lewat
`repay` yang ada (kas kembar + jurnal di dua buku).

## KM-T1 — Meja Insentif: target per PT, komponen, definisi angka, fakta omzet terkirim & pencairan

`sales_targets` — **kunci baru** (`entity_id`, `sales_id`, `period_type`, `period`), indeks unik WAJIB-ADA
`uq_target_pt_sales_periode` (D7; baris tanpa `entity_id`/`period_type` belum ikut sampai
`scripts/migrate_sales_targets_km_t1.py` — data nyata H3, kunci kembar H6). Ditulis `services/incentive_targets.py:save_target`
(PUT `/api/incentive/targets`; KM-T1 (b): juga `POST /api/sales-targets` lama — layar "Set Target" sampai KM-T5 —
dengan `period_type = "month"` dan PT konteks; **KM-T5: `GET`/`POST /api/sales-targets` dihapus**) dan `copy_targets`.

| Field | Arti |
|---|---|
| `entity_id` | PT target = PT konteks pengguna (N1), **bukan** PT asal sales |
| `sales_id`, `sales_name` | Akun aktif mana pun yang ditugaskan di PT itu (`allowed_entity_ids`/`home_entity_id`) |
| `period_type`, `period` | `month` `YYYY-MM` · `quarter` `YYYY-Qn` · `year` `YYYY`; triwulan & tahun mengikuti tahun buku PT (`YYYY` = tahun berakhirnya, K-24; `services/incentive_periods.py:period_bounds`) |
| `target_sales_amount`, `target_collection_amount` | Angka ≥ 0, **tersendiri** per jenis periode (triwulan/tahun tidak dijumlah dari bulan) |
| `target_new_customers`, `notes`, `copied_from` | — |
| `created_by`, `created_at`, `updated_by`, `updated_at` | Jejak |

| Collection | Prefix/ID | Penulis (SSOT) | Pembaca | Catatan |
|-----------|-----------|----------------|---------|---------|
| `incentive_components` | `icomp_` | `services/incentive_targets.py:create_component` / `update_component` | `GET /api/incentive/components`; `IncentiveSetupView` | Per PT: `code` (huruf besar, unik per PT — indeks `uq_component_code` WAJIB-ADA), `name`, `basis_period_type` (`month`·`quarter`·`year`·`free`), `columns` (⊆ `omzet`·`pencairan`·`harga`), `taxable` (bawaan ya), `is_active`, jejak. Tanpa isi bawaan. **SCOPED**. |
| `incentive_definitions` | `idef_` | `services/incentive_definitions.py:current_definition` (hanya-tambah) | `GET /api/incentive/definitions/current`; KM-T3 (potret lembar) | Versi definisi angka per PT: `version` (naik; unik per PT `uq_definition_version` WAJIB-ADA), `effective_from` (tanggal WIB terbaca), `dasar_omzet`, `isi_pencairan`, `pemilik_angka`, `harga_acuan`, `recorded_at`. Pemilik nilai = Pusat Pengaturan (`insentif.*`, `config_catalog_insentif.py`); versi baru disisipkan bila nilai PT berbeda dari versi terakhir. **SCOPED**. |
| `fact_shipment_sales` | `_id` = `<source_kind>:<source_id>:<line_idx>:<sales_id>` | `services/incentive_facts.py` (`rebuild`, `sync`; tugas `incentive_fact_sync` 5 menit, `incentive_fact_nightly` 02.30 bangun ulang 90 hari) | `GET /api/incentive/reconciliation`; KM-T2 | **TURUNAN** (D2). Satu dokumen per (sumber × baris pesanan × sales). `source_kind` `kirim` (surat jalan; nilai bersih pesanan × `shipment_value_share`, surat jalan terakhir pesanan `shipped`/`done` mengambil sisa) · `retur` (nota kredit retur, negatif) · `koreksi` (nota kredit amandemen / batal item OD berjurnal, negatif) · `pesanan_lama` (pesanan berpendapatan tanpa surat jalan); `source_id`, `source_number`; dari pesanan `entity_id`, `so_id`, `so_number`, `customer_id`, `customer_name`, `line_idx` (kosong untuk nota kredit); `sales_id`, `split` (dari `sales_attribution`; `""` = tanpa sales); `product_id`, `sku`, `category`, `line_code`, `price_source`, `qty_base`; `net` (tanpa PPN × split); `list_value`, `global_value`, `floor_value` (`net × pembanding ÷ price`, kosong bila pembanding kosong); `cost`, `cost_known`; `date_wib` (= tanggal jurnal pendapatannya), `period`, `built_at`, `build_gen`. Indeks (`entity_id`,`date_wib`), (`entity_id`,`sales_id`,`date_wib`), (`so_id`). Invarian INV-KM-1 (= mutasi akun pendapatan penjualan) dan INV-KM-3 (`scripts/verify_data_integrity.py` lapisan `incentive`). **SCOPED**. |
| `fact_collections` | `_id` = `<so_id>:<id baris payments>:<sales_id>` | `services/incentive_facts.py` (sama) | sama | **TURUNAN** (D2). Satu dokumen per (baris `sales_orders.payments[]` × sales): `entity_id`, `so_id`, `so_number`, `customer_id`, `sales_id`, `split`, `receipt_id`, `receipt_number`, `source_kind` (= `ar_allocation_service.payment_kind`: `kas`·`deposit`·`titipan_bank`·`saldo_kredit`·`nota_kredit`·`hapus_sisa`·`kasus`), `method`, `is_reversal` (baris ber-`reverses` — pembatalan mengurangi periode batal), `amount` (± × split), `date_wib`, `period`, `settles_order`, `giro_uncleared` (giro dihitung pada tanggal kwitansi sampai PM-T3), `built_at`, `build_gen`. Kwitansi lama tanpa `kind` yang memakai deposit dalam satu baris: deposit dianggap terpakai lebih dulu menurut urutan `allocations[]` (baris `…:deposit`). Invarian INV-KM-2 (pencairan + kas belum dialokasikan = kwitansi = kas masuk) dan INV-KM-3. **SCOPED**. |

Tanda air kedua fakta: `ai_fact_state` id `fact_shipment_sales` / `fact_collections` (`watermark`, `last_sync_at`,
`last_rebuild_at`, `build_lock_until` = satu pembangun pada satu waktu).

**G5-A — field tambahan fakta penjualan (turunan; sumber angka Dasbor Penjualan, `services/definisi_penjualan.py`):** `fact_sales_lines`
+ `is_replacement` (pengganti retur, tidak dihitung), `channel` (golongan pelanggan), `tanpa_rincian` (pesanan tanpa baris barang), `skema`;
`fact_shipment_sales` + `product_category`, `product_name`, `color`, `customer_city`, `channel`, `is_sample`, `base_unit` (`category` tetap
penyaring insentif), `untuk` (kosong = insentif dan dasbor; `insentif` = nota utuh, hanya dasar insentif; `dasbor` = pecahan nota per
barang menurut tanggal pengakuan buku besar, hanya angka Terkirim). `source_kind` baru `koreksi_naik` (nota debit `amendment_debit_note`,
selalu `untuk="dasbor"`). Pembaca wajib memilih: `definisi_penjualan.saring_fakta_terkirim()` atau `incentive_facts.BACA_INSENTIF`.
`ai_fact_state.cocok_bulan` = bulan terakhir yang selesai dicocokkan tugas malam. `ai_fact_state.skema` = bentuk baris; berbeda dari kode → dicocokkan/dibangun ulang sekali oleh tugas 5 menit.

**KM-T1 (b) — field baru pesanan (`routers/sales_orders.py:create_order`, semua pesanan baru):**

| Field | Arti |
|---|---|
| `items[].list_price` | Harga daftar PT per satuan jual saat pesanan dibuat; PT belum punya harga → harga umum (K-23) |
| `items[].list_price_source` | `entity` (harga daftar PT) · `global` (harga umum) |
| `items[].global_price` | Harga umum (`products.price`) per satuan jual |
| `items[].floor_price`, `items[].floor_from` | Batas bawah `price_guard_service.floor_for` per satuan jual (kosong bila tidak ada batas); asal batas (`entity_price` · `hpp`) |
| `sales_attribution` | `[{sales_id, split}]` — potret pemilik angka saat pesanan dibuat (`analytics_facts.attribute_sales` mode tim; K-21). Dibaca `incentive_facts` dan `analytics_facts.build_rows` (mode tim); pesanan lama tanpa potret memakai aturan tim |

Pesanan lama: `scripts/backfill_order_price_refs.py` mengisi `list_price = price` hanya untuk baris ber-`price_source`
`entity`/`global` (baris lain dibiarkan kosong dan dilaporkan). Target lama: `scripts/migrate_sales_targets_km_t1.py`
(`YYYY-MM` → `period_type = "month"`, `entity_id` kosong → PT asal sales; kunci kembar = H6). Serah-terima pelanggan
(`POST /api/customers/{id}/reassign`) kini juga mengganti anggota `pic` `customers.sales_team` (pendamping tetap) dan hanya
menerima akun dari `incentive_targets.sales_roster` PT pelanggan (KM-06).

## KM-T3 — Lembar Insentif: dokumen keputusan dengan nominal diketik dan angka dasar dipotret

| Collection | Prefix/ID | Penulis (SSOT) | Pembaca | Catatan |
|-----------|-----------|----------------|---------|---------|
| `incentive_sheets` | `isheet_` (baris `iline_`); nomor `{KODE PT}/LIN-00001` (`doc_number_kinds` `lin`, per PT) | `services/incentive_sheet_service.py` (`create_sheet`, `add_line`, `patch_line`, `delete_line`, `refresh_sheet`, `submit_sheet`, `approve_sheet`, `return_sheet`, `cancel_sheet`; semua lewat `_simpan` = pembaruan bersyarat status lama + `rev`) | `GET /api/incentive/sheets[/{id}]`, ekspor `.xlsx`; antrean Pusat Persetujuan `incentive_sheet` (`{status: "submitted"}`); KM-T4 (`incentive_payroll`: gaji, jurnal, tanda bayar) | **KM-T3 (KM-05, K-25)**. `entity_id` (PT konteks, N1), `pay_period` (`YYYY-MM` bulan penggajian), `title`, `status` (`draft`·`submitted`·`approving` (KM-T4, status antara pengesahan di PT bermode `sheet`)·`approved`·`paid`·`cancelled`; `paid` ditulis KM-T4), `lines[]`, `active_keys[]` (`<sales_id>\|<component_id>\|<basis_period>` tiap baris bukan penyesuaian; dikosongkan saat `cancelled`), `totals` `{lines, amount}` (Σ nominal rupiah bulat), `prepared_by`/`submitted_by`/`approved_by`/`returned_by`/`cancelled_by` `{id, name}`, `submitted_at`, `approved_at`, `returned_at`+`return_reason`, `cancelled_at`+`cancel_reason`, `created_at`, `updated_at`, `rev`, `history[]` `{action, by_id, by_name, at, reason, from_status, to_status}` (hanya-tambah: buat, segarkan, ajukan, sahkan, kembalikan, batal). Indeks: unik `number` (UNIQUE_DOC_NUMBER_FIELDS), unik WAJIB `uq_isheet_active_key` (`entity_id`, `active_keys`, parsial `active_keys` teks terisi) — satu (sales, komponen, periode dasar) diputus sekali di lembar yang masih berlaku; (`entity_id`, `pay_period`, `status`), (`entity_id`, `status`, `created_at`). Lembar `approved`/`paid`/`cancelled` tidak bisa diubah; koreksi = baris penyesuaian di lembar lain. KM-T3 tidak menjurnal; KM-T4 di bawah. **SCOPED**. |

Baris (`incentive_sheets.lines[]`):

| Field | Arti |
|---|---|
| `id` | `iline_…`, tetap seumur baris |
| `sales_id`, `sales_name`, `employee_id` | Akun sales yang ditugaskan di PT (`incentive_targets.assigned_user`); karyawan tertaut `hr_employees.user_id` (boleh kosong sampai KM-T4) |
| `component_id`, `component_code`, `component_name` | Komponen `incentive_components` PT itu yang aktif; jenis periode baris = periode dasar komponen (komponen `free`: bulan/triwulan/tahun) |
| `basis_period_type`, `basis_period`, `basis_label` | `month` · `2026-10` · "Okt 2026"; `quarter` · `2026-Q3` · "Triwulan III 2026"; `year` · `2026` · "Tahun buku 2026" |
| `snapshot` | Potret saat baris dibuat / disegarkan (draf): `taken_at`, `definition_version`, `definition_effective_from`, `definition` (`dasar_omzet`, `isi_pencairan`, `pemilik_angka`, `harga_acuan`), `basis_from`, `basis_to`, `target_sales`, `omzet`, `retur`, `omzet_bersih`, `pct_omzet`, `target_collection`, `uang_masuk`, `pct_pencairan`, `realisasi_harga_pct`, `porsi_bawah_acuan_pct`, `margin_pct` (dikirim hanya ke pemegang `incentive.view_margin`), `catatan_data`, `fingerprint` (SHA-256 daftar terurut `doc_id:amount` dokumen omzet, retur, uang masuk), `source_counts`. Disalin apa adanya dari pengumpul Capaian `incentive_achievement.angka_sales` (D3) |
| `amount` | Nominal rupiah bulat, **diketik orang** (server tidak pernah mengisi). Negatif hanya pada baris penyesuaian; kosong boleh selama draf |
| `note` | Catatan; wajib untuk baris penyesuaian |
| `is_adjustment`, `adjusts` | Baris penyesuaian dan rujukannya `{sheet_id, sheet_number, line_id}` ke baris bukan penyesuaian lembar `approved`/`paid` PT yang sama untuk sales yang sama |
| `amount_prepared`, `approver_note` | Terisi bila pemutus mengoreksi nominal saat mengesahkan (nominal penyiap + catatan pemutus) |
| `created_by`, `created_at`, `updated_by`, `updated_at` | Jejak baris |

`drift` (jawaban `GET …/sheets/{id}`, tidak disimpan): per baris, angka `omzet_bersih` · `uang_masuk` · `realisasi_harga_pct` yang kini
berbeda dari potret, dihitung dengan definisi yang dipotret baris itu → `{line_id, field, label, snapshot, current, diff}`.

## KM-T4 — Lembar Insentif ke gaji dan buku besar; tagihan insentif antar-PT

Sakelar per PT `hr.payroll_commission_mode` (`hr_payroll_service.commission_mode`, bawaan `accrue_then_settle`): `off` dan
`sheet` mematikan komisi mesin di slip; `sheet` membuat lembar yang disahkan menjadi jurnal dan masukan gaji.

Field tambahan `incentive_sheets` (penulis `services/incentive_payroll.py`, kecuali disebut lain):

| Field | Arti |
|---|---|
| `payroll_linked` | `true` = disahkan saat PT bermode `sheet` (jurnal + masukan gaji); `false` = keputusan saja (`incentive_sheet_service.approve_sheet`) |
| `gl_status`, `gl_error`, `gl_failed_at`, `journal_entry_id` | Hasil `post_durable` jurnal lembar (`posted` · `failed` · `not_required` · `pending`); gagal → Posting Gagal jenis `incentive_sheet` |
| `journal_date` | `periodic_posting.journal_date(PT lembar, bulan terakhir periode dasar paling akhir)` (K-13) |
| `approval_note`, `approving_lease_until` | Catatan koreksi pemutus (masuk riwayat saat selesai); jatah kerja status antara `approving` (2 menit; habis → Sahkan berikutnya meneruskan) |
| `lines[].employee_id`, `lines[].pay_entity_id` | Karyawan aktif tertaut akun sales (`hr_employees.user_id`) dan PT induknya (PT antrean masukan gaji) |
| `lines[].input_key` | `isheet:<id lembar>:<id baris>` = `hr_pay_inputs.source_key` |
| `lines[].paid_run_id`, `paid_run_number`, `paid_at` | Diisi sesudah proses gaji yang memuat masukan baris itu diposting (`tandai_dibayar`); dikosongkan saat proses dianulir (`lepas_dibayar`). Semua baris bernominal terbayar → lembar `paid` |

Masukan gaji (`hr_pay_inputs`, sumber `incentive_sheet`): `entity_id` = PT induk karyawan, `component_code` `INSENTIF`,
`label` "{komponen} — {periode dasar}", `source_ref` `{sheet_id, sheet_number, number, line_id, charge_entity_id}`
(`charge_entity_id` = PT lembar, penanggung beban). Baris slip (`hr_payslips.components[]`) membawa `charge_entity_id` dan
`source.sheet_id`/`line_id`. Komponen `INSENTIF` (isi awal tiap PT): pendapatan, `masukan`, kena pajak, kolom `commission`,
proses `regular` & `susulan`, `system`.

| Collection | Prefix/ID | Penulis (SSOT) | Pembaca | Catatan |
|-----------|-----------|----------------|---------|---------|
| `interco_charges` | `icc_` + SHA-1 (`run_id`\|`to_entity_id`, turunan — ulang posting = tagihan yang sama; `uq_id`); nomor `{KODE PT penagih}/ICC-00001` (`doc_number_kinds` `icc`) | `services/interco_charge_service.py` (`siapkan` saat posting gaji PT penagih, `terbitkan` sesudah jurnal gaji, `settle`, `batal_tertunda`, `batal_void`, `ulang`) | `GET /api/interco/charges[/{id}]` (`interco.view`); `interco_money_service.non_trade_outstanding` (+ `charge_outstanding`, `charge_count`); eliminasi konsolidasi `sync_non_trade_elimination` (`source_non_trade_key` `icc:<id>`); INV-KM-5 | **KM-T4 (K-26)**. `kind` (`incentive`), `entity_id` = `from_entity_id` (PT penagih = PT induk karyawan, yang menggaji), `from_entity_name`, `to_entity_id` (PT tertagih = PT lembar), `to_entity_name`, `amount`, `outstanding`, `status` (`pending` niat sebelum jurnal gaji · `open` · `settled` · `cancelled`), `source` `{run_id, run_number, period, lines: [{sheet_id, sheet_number, line_id, employee_id, employee_name, label, amount}]}`, `journal_date`, `payroll_journal_id`, `journals[]` `{kind: payroll·charge·settlement, entity_id, journal_id}`, `gl_status`/`gl_error`/`gl_journal_id` (jurnal PT tertagih `interco_incentive_charge`, kunci = id tagihan), `void_gl_status` (pembalik saat anulir), `settle_status` (`none`·`settling`), `pending_settlement`, `settle_lease_until`, `gl_status_settle_payer`/`_payee`, `settlements[]` `{seq, amount, date, account_id_from, account_id_to, note, by, by_id, at, cash_ids, cash_numbers, journal_ids}`, `history[]`, `cancel_reason`/`cancelled_by`/`cancelled_at`, `created_by`, `created_at`, `updated_at`. Indeks: unik `number`; unik WAJIB `uq_charge_run_to` (`source.run_id`, `to_entity_id`, parsial `source.run_id` terisi); (`from_entity_id`, `status`, `created_at`), (`to_entity_id`, `status`, `created_at`). Baris jurnal piutang/utang antar-PT tagihan ber-`memo` = nomor tagihan. **SCOPED** (`entity_id`; daftar & pelunasan memakai pihak). |

Jurnal (`journal_entries.source_type`): `incentive_sheet` (lembar; id lembar), `interco_incentive_charge` (sisi PT
tertagih; id tagihan) + `_reversal`, `interco_incentive_charge_settlement` (`<id>:st<n>:a`/`:b`); kas pelunasan
`cash_transactions.ref_type` `interco_incentive_charge_settlement`.

## PK-32 — satu pembuat nota kredit / nota debit (`credit_notes`)

Semua dokumen `credit_notes` lahir lewat **`backend/services/credit_note_service.py::issue`** (satu-satunya penyisip,
INV-POST-01 + uji U12) lalu efeknya dijalankan **`settle`**: retur per barang (`return_service`), retur per roll
(`return_roll_settlement_service.issue_settlement_note`), amandemen (`amendment_service._apply_note`), batal item Pesanan
Khusus (`od_cancel_credit_note`), dan migrasi nota debit lama (`scripts/migrasi_pk32_nota_debit_menunggu.py`). Field lama
dipertahankan; data lama dibaca `credit_note_service.normalize` tanpa migrasi.

| Field | Tipe | Arti |
|---|---|---|
| `kind` | `credit_note` · `debit_note` | Dokumen lama tanpa field = `credit_note` |
| `source` | `sales_return` · `sales_return_roll` · `amendment` · `od_item_cancel` | Nota retur lama tanpa field dibaca dari `settlement_id`/`return_id` |
| `status` | `pending_finance` · `issued` · `posted` · `void` | `issued` = terbit, efek belum tuntas; `posted` = semua efek tuntas. Nilai lama `offset` dibaca `posted`; nota batal item lama `issued` + `accounting` dibaca `posted`. Label layar: Menunggu Finance · Terbit · Selesai · Batal (`status_label` di jawaban API) |
| `effects` | `{allocation, store_credit, journal}` = `pending` · `done` · `skipped` | Penanda langkah `settle`; ulang (panel Posting Gagal jenis `credit_note`) meneruskan dari yang belum `done`. Nota debit: `allocation` = baris tagihan tambahan |
| `gl_status`, `gl_error`, `gl_failed_at`, `journal_entry_id` | seperti PK-18 | Untuk semua sumber |
| `revenue_reversed_net`, `revenue_reversed_ppn` | angka | Nota kredit amandemen/batal item: bagian yang dijurnal saat terbit (= pendapatan yang sudah diakui − porsi terkirim × nilai efektif baru) |
| `revenue_added_net`, `revenue_added_ppn` | angka | Nota debit: bagian yang dijurnal saat terbit (porsi terkirim × nilai nota) |
| `deferred_net`, `deferred_ppn` | angka | Bagian yang tidak dijurnal karena barangnya belum dikirim; diakui surat jalan berikutnya lewat nilai efektif |
| `shipped_share` | 0..1 | Porsi terkirim saat rencana dibuat |
| `ar_part`, `store_credit_part` | angka | Jurnal nota koreksi: Cr 1-1200 sebesar piutang yang masih terbuka; sisanya Cr 2-1450 saldo kredit pelanggan (rujukan `credit_note` = id nota) |
| `excess_payment` | angka | Uang pelanggan di atas nilai efektif baru yang tidak menjadi saldo kredit; tetap uang muka pelanggan (2-1400) |
| `allocation_amount`, `allocation_deferred` | angka | Rencana baris `payments[]` (≤ sisa tagihan); bagian di atas `ar_part` = `nota_tangguh` |
| `debit_note_offset`, `debit_note_offsets[]` | angka / larik | Nota kredit amandemen yang menutup nota debit LAMA yang belum ditagih (perilaku lama dipertahankan) |
| `billing_status` (nota debit) | `billed` | Menggantikan `awaiting_billing_rule` untuk nota baru; nota lama ditagihkan skrip migrasi (H3) |
| `bill_gross`, `bill_ppn`, `migrated_pk32_at`, `migrated_pk32_by` | | Hanya nota debit lama yang ditagihkan skrip migrasi |
| `issued_at`, `posted_at`, `voided_at`, `void_reason`, `voided_by` | | Jejak langkah |

Batas: Σ `gross_amount` nota kredit tidak-`void` sumber retur/roll/amandemen ≤ nilai tagihan + 0,01 (`assert_cap`, 409
"…melebihi nilai pesanan…"; nota batal item tidak dihitung karena total pesanannya sudah turun saat batal). Batal nota
(`void`) hanya `pending_finance`/`issued` tanpa efek `done` (409 "…sudah mengurangi tagihan atau sudah dijurnal…").
Jurnal baru `amendment_debit_note` (Dr 1-1200 / Cr 4-1000 / Cr 2-1200, `ref.order_id`).

## PY-T1 — slip gaji sebagai daftar komponen per PT, antrean masukan

| Collection | Prefix/ID | Penulis (SSOT) | Pembaca | Catatan |
|-----------|-----------|----------------|---------|---------|
| `hr_pay_components` | `pcomp_` | `services/hr_pay_components.py:ensure_defaults` (isi awal tiap PT, saat server menyala dan saat daftar PT pertama dibaca) · `create_component` / `update_component` | `GET /api/hr/payroll/components`; `hr_payroll_service.compute_payslip`; `PayComponentsView` | **PY-T1 (K-37)** komponen gaji per PT: `entity_id`, `code` (huruf besar), `name` (tampil di slip), `kind` (`pendapatan`·`potongan`·`tanggungan_perusahaan`), `calc` (`tetap_bulanan`·`per_jam`·`masukan`·`undang_undang`), `bucket` (kolom lama slip tempat nominalnya dijumlahkan: `base_salary`·`allowances`·`overtime`·`commission`·`other_earnings`·`bpjs_emp`·`bpjs_er`·`pph21`·`other_deductions`), `taxable`, `in_bpjs_base`/`in_overtime_base`/`prorate` (disimpan; **belum dipakai mesin** sampai PY-T3), `statutory_code` (BPJS & PPh 21), `account_code` (wajib untuk potongan non-undang-undang = akun yang dikredit; opsional untuk pendapatan), `allowed_run_types` (`regular`·`thr`·`susulan`), `sort`, `is_active`, `system` (komponen bawaan: tidak bisa dihapus, diganti jenis, atau dinonaktifkan). Isi awal 14 komponen menghasilkan slip yang sama persis dengan hitungan kolom lama. Unik `(entity_id, code)` (`uq_entity_code`, REQUIRED_UNIQUE_INDEXES). **SCOPED**. |
| `hr_pay_inputs` | `pinp_` | `services/hr_pay_inputs.py:enqueue_input` (modul sumber, langsung `approved`) · `create_manual_input` (`pending`) · `approve_input` · `cancel_input(_by_id)` · `take_for_run` · `release_for_run` | `GET /api/hr/payroll/inputs`; proses gaji (serah-terima b); `PayComponentsView` | **PY-T1 (K-37, K-40)** antrean masukan komponen: `employee_id`(+`employee_name`), `pay_period` (`YYYY-MM`, proses gaji PT itu yang dituju), `component_code`(+`component_name`, harus `masukan` & aktif), `label` (teks baris slip), `basis_period`, `amount` (rupiah bulat ≠ 0, boleh negatif), `source_type` (`incentive_sheet`·`overtime`·`cash_advance`·`rapel`·`manual`·`reimbursement` — G5-C klaim reimbursement lewat slip gaji, `source_key` `reimbursement:<id klaim>`), `source_key` (unik per baris sumber; kirim ulang = dokumen sama), `source_ref`, `status` (`pending` → `approved` → `used` ⇄ `approved`; `cancelled`), `reason` (wajib untuk manual), `created_by(_id)`, `approved_by(_id)/_at`, `used_run_id`, `used_run_number`, `used_at`, `cancelled_by(_id)/_at`, `cancel_reason`, `cancelled_from`. Pindah status bersyarat status lama. Indeks: unik `source_key` (`uq_source_key`), `(entity_id, pay_period, status)`, `(used_run_id)`. **SCOPED**. |

`hr_payslips.components[]` = `{code, name, label, kind, bucket, amount, taxable, statutory_code?, account_code?, qty?,
rate? (persen), method? (PPh 21), basis_period?, source?: {type, key, id, number?}}` — satu baris per komponen (tunjangan
satu baris per nama di master karyawan, masukan satu baris per masukan). **Kolom lama slip diturunkan dari komponen**
(`hr_pay_components.derive_columns`): tiap kolom = Σ `amount` komponen ber-`bucket` itu; `salary_earnings = base_salary +
allowances + overtime + other_earnings`; `gross = salary_earnings + commission`; `net = gross − bpjs_emp_total − pph21 −
other_deductions`; `tax_gross` = Σ komponen kena pajak. Slip lama tanpa `components` tetap dibaca dari kolomnya.

| Field baru | Arti | Ditulis oleh |
|---|---|---|
| `hr_payroll_runs.run_type` | `regular` · `thr` · `susulan` (proses lama tanpa field = reguler) | `create_run` |
| `hr_payroll_runs.seq` | Urutan proses per PT, periode, jenis | `create_run` |
| `hr_payroll_runs.active_key` | "<PT>:<periode>:regular" — hanya proses reguler yang tidak dibatalkan/dianulir; unik parsial `uq_active_key` (REQUIRED_UNIQUE_INDEXES, menggantikan penjaga baca-lalu-hapus); dilepas saat batal/anulir. Proses lama: `scripts/migrasi_pyt1_proses_gaji.py` | `create_run`, `cancel_run`, `void_run` |
| `hr_payroll_runs.inputs_stale_at` | Masukan yang dipakai proses draf dibatalkan → ajukan ditolak (409) sampai dihitung ulang | `hr_pay_inputs._cancel` / dihapus `recalculate_run` |
| `hr_payroll_runs.totals.other_deductions` | Σ potongan lain (komponen) | `_accumulate` |
| `hr_payslips.run_type`, `other_earnings`, `other_deductions` | Jenis proses; Σ pendapatan lain (THR, bonus, …); Σ potongan lain (berakun) | `compute_payslip` |
| `hr_payslips.pph21_month`, `pph21_month_detail` | PPh 21 gabungan bulan (bruto pajak slip ini + slip terdahulu bulan itu di proses lain yang hidup dan dibuat lebih dulu) dan rinciannya `{tax_gross_month, rate, prior_pph21, prior[]}`; `pph21` slip = `pph21_month − prior_pph21` | `compute_payslip` |

Jurnal gaji dari komponen (`gl_service.payroll_journal_lines`): pendapatan → Dr 6-1000 (atau `account_code` komponen),
komisi menurut `commission_mode`, tanggungan → Dr 6-1100, BPJS → Cr 2-1700, PPh 21 → Cr/Dr 2-1800, potongan lain → Cr
`account_code` komponen, bersih → Cr 2-1600; kunci = id proses (PK-22). PDF slip dari `hr_payroll_pdf.payslip_pdf_rows`.

## PY-T2 — riwayat kompensasi dan penugasan PT karyawan bertanggal berlaku

| Collection | Prefix/ID | Penulis (SSOT) | Pembaca | Catatan |
|-----------|-----------|----------------|---------|---------|
| `hr_compensation_history` | `hcomp_` | `services/hr_compensation_service.py:propose_compensation` (`pending`) · `decide_compensation` (sahkan / tolak / batal, bersyarat status lama) · `initial_rows` (karyawan baru `POST /hr/employees`, migrasi `scripts/migrate_hr_compensation_py_t2.py`) | `segments` / `employees_for_run` (proses gaji), `compensation_at`, `rapel_lines`, `master_drift` (INV-PY-2); `GET /api/hr/employees/{id}/compensation`; kartu karyawan (`EmployeeCompensationSection`) | **PY-T2 (PY-09, K-37, K-38)** per karyawan (TIDAK ber-PT — PT pada tanggal berlaku dibaca dari penugasan): `employee_id`(+`employee_name`), `effective_from` (`YYYY-MM-DD`), `effective_to` (diisi sistem: sehari sebelum baris sah berikutnya; kosong = terbuka), `base_salary` (rupiah ≥ 0), `fixed_components[]` `{component_code, label, amount}` (komponen `tetap_bulanan` PT selain Gaji Pokok, mis. TUNJANGAN berlabel nama tunjangan), `status` (`pending`·`approved`·`rejected`·`cancelled` — hanya `approved` dibaca proses gaji), `reason`, `source` (`manual`·`migrasi`), `proposed_by`/`approved_by` `{id, name}`, `proposed_at`, `approved_at`, `decision_reason`, `rejected_by/_at`, `cancelled_by/_at`, `applied_at`. Baris sah paling awal berlaku sejak awal (prorata masuk/keluar = PY-T3). Unik parsial `(employee_id, effective_from)` untuk `status: "approved"` (`uq_employee_effective_approved`, REQUIRED_UNIQUE_INDEXES); indeks `(employee_id, status, effective_from)`. Nilai gaji = data pribadi: baca butuh `hr.view_pii`. |
| `hr_employee_assignments` | `hasg_` | `services/hr_compensation_service.py:propose_assignment` (`pending`; PT tujuan dalam cakupan pelaku, departemen/jabatan milik PT tujuan) · `decide_assignment` · `initial_rows` | `employees_for_run` (pemilihan karyawan proses gaji per PT), `assignment_at`, `master_drift`; `GET /api/hr/employees/{id}/compensation` | **PY-T2** PT tempat karyawan digaji: `employee_id`, `entity_id` (PT tujuan), `effective_from`, `effective_to`, `department_id`, `position_id`, `status`, `reason`, `source`, `proposed_by`, `approved_by`, `approved_at`, `applied_at` (departemen/jabatan disalin ke master saat baris pertama kali berlaku). Unik parsial sama (`uq_employee_effective_approved`); indeks `(employee_id, status, effective_from)`, `(entity_id, status)`. **SCOPED**. |

Aturan hitung (`hr_compensation_service.build_segments`, pengaturan `hr.prorata_perubahan_gaji` global → PT, bawaan
`mati` = perilaku sebelum PY-T2): `mati` → satu potongan sebulan penuh bernilai baris yang berlaku pada hari terakhir
periode (atau hari terakhir bekerja); PT pada hari itu yang menggaji. `hari_kalender` → potongan menurut perubahan
kompensasi dan penugasan di PT itu; baris slip "{nama} ({tgl awal}–{tgl akhir} {bulan})" = nilai × hari ÷ hari kalender
(rupiah penuh). Karyawan tanpa riwayat (sebelum migrasi) → master (perilaku lama).

| Field / perubahan | Arti | Ditulis oleh |
|---|---|---|
| `hr_employees.base_salary`, `allowances`, `entity_id` | Nilai turunan baris yang berlaku hari ini (WIB); PATCH master menolaknya (400 "Gaji dan penugasan PT diubah lewat Riwayat Kompensasi di kartu karyawan.") | `apply_effective` (saat pengesahan + tugas terjadwal `hr_compensation_effective` harian 00.10 WIB) |
| `hr_pay_components` kode `RAPEL` | Komponen bawaan baru tiap PT: pendapatan, `masukan`, kena pajak, kolom `other_earnings`, proses reguler & susulan | `hr_pay_components.ensure_defaults` |
| `hr_pay_inputs` ber-`source_type: "rapel"` | Baris kompensasi disahkan dengan `effective_from` pada periode yang proses regulernya `posted`/`paid` → satu masukan `pending` per periode (`pay_period` = bulan berjalan, `amount` = nilai baru − nilai dibayar, label "Rapel gaji {bulan tahun}", `source_key` `rapel:<id baris>:<periode>`, PT = PT karyawan akhir bulan berjalan) | `hr_compensation_service.enqueue_rapel` → `hr_pay_inputs.enqueue_input(status="pending")` |
| PPh 21 hitung ulang tahunan | Slip terdahulu hanya di PT proses itu (`_prior_year_slips` disaring `entity_id`) | `hr_payroll_service.compute_payslip` |


## MN-T3 — kartu pelanggan & kartu pemasok (tanpa koleksi/field baru)

Tidak ada koleksi atau field tersimpan baru. Jawaban baca yang bertambah (dihitung saat dibaca, `services/party_card.py`):
`GET /api/customers/{id}/360` + `sections_allowed` (bagian kartu yang izinnya dipegang; angka kredit/piutang yang sudah
ada = `null` tanpa izin `payment_plan.view`/`credit_profile.view`, K-18); `GET /api/suppliers/{id}/360` + `payables`
(`outstanding` · `due_soon` · `advance` per PT dari `vendor_bills` lewat `vendor_bill_service.open_payables` dan uang muka
`contra_bon_service.available_credits`), `bills`, `contra_bons`, `payments` (= `vendor_bills.payments[]` tidak batal),
`landed_costs`, `sections_allowed` — `null` bila izin sumbernya tidak dipegang. Saringan baru: `vendor_bills.supplier_id`
(`GET /vendor-bills?supplier_id`), `finance_cases.customer_id` (`GET /finance-cases?customer_id`).

**G5-A (Kartu Bagian 2)** — tanpa koleksi baru. Bidang tersimpan baru: `customers.titipan_per_pt` / `titipan_rev` /
`titipan_pemetaan[]` / `titipan_menunggu` (R2) (buku titipan per PT, lihat baris "Buku Titipan Pelanggan per PT"), `ar_receipts.jadikan_titipan` / `titipan_dilepas` / `titipan_kunci_ulang` (R2),
`payment_reports.jenis`. Dibaca (tidak disimpan): `suppliers.vendor_kind` (bawaan `produk`; isiannya lahir di VB-1) →
`/suppliers/{id}/360` `vendor_kind` + `sections_allowed` tanpa bagian barang untuk `non_produk`, bagian `rekening_koran`.
Jawaban baca baru: `GET /customers/{id}/net-position` & `GET /suppliers/{id}/net-position` (posisi bersih per PT dari buku
pembantu, `services/party_statement_service.py`), `GET /customers/{id}/statement/combined[.pdf]` & `GET
/suppliers/{id}/statement[.pdf]` (buku besar per pihak per PT; pemeta jurnal → pihak satu modul
`services/party_resolver.py`).

## PY-T3 — aturan hitung gaji dari pengaturan per PT: prorata, potongan, lembur, kalender libur, saldo awal pajak

| Collection | Prefix/ID | Penulis (SSOT) | Pembaca | Catatan |
|-----------|-----------|----------------|---------|---------|
| `hr_holidays` | `hhol_` | `services/hr_work_calendar.py:add_holiday` / `delete_holiday` (`POST`/`DELETE /api/hr/holidays`, izin `hr.manage_attendance`, PT aktif; 409 saat "Semua PT") | `hr_work_calendar.calendar_for` / `is_holiday` / `work_days` → proses gaji (jenis hari lembur; hari kerja untuk prorata & potongan); `GET /api/hr/holidays`; layar Pengaturan › SDM › Kalender Libur (`HolidaysView`) | **PY-T3 (PY-07)** hari libur PT: `entity_id`, `date` (`YYYY-MM-DD`), `name`, `kind` (`nasional`·`cuti_bersama`·`perusahaan`), `created_by(_id)`, `created_at`. **Tanpa isi awal** — tanggal libur resmi diisi pemilik (H4). Unik `(entity_id, date)` (`uq_entity_date`, REQUIRED_UNIQUE_INDEXES; tanggal kembar → 409 "Tanggal {tanggal} sudah terdaftar sebagai hari libur di PT ini."). Menggantikan daftar tersembunyi `system_settings{scope:"hr"}.overtime.holidays` (tanpa layar; tidak dibaca lagi). **SCOPED**. |
| `hr_tax_opening_balances` | `htob_` | `services/hr_pay_rules.py:set_tax_opening` (`PUT /api/hr/employees/{id}/tax-opening`, izin `hr.manage_payroll`, PT aktif; upsert per kunci unik) | `hr_pay_rules.tax_opening(s)` → `hr_payroll_service.compute_payslip` masa pajak terakhir; `GET …/tax-opening` (`hr.view` + `hr.view_pii`); kartu karyawan (`EmployeeTaxOpeningSection`) | **PY-T3 (PY-12)** saldo awal pajak per PT per karyawan per tahun: `entity_id`, `employee_id`(+`employee_name`), `year`, `months` (1–11: masa pajak tahun itu yang dibayar di luar sistem), `tax_gross`, `pension_deduction` (JHT + JP karyawan), `pph21_withheld`, `note`, `created_by(_id)/_at`, `updated_by(_id)/_at`. Terkunci (409 "Pajak {tahun} karyawan ini sudah dihitung ulang, jadi saldo awalnya tidak bisa diubah.") bila slip masa pajak terakhir (`pph21_method: annual_pasal17`) tahun itu di PT itu sudah `posted`/`paid`. Unik `(entity_id, employee_id, year)` (`uq_entity_employee_year`). Nominal = data pribadi. **SCOPED**. |

Aturan hitung (`services/hr_pay_rules.py:rules` — satu-satunya pembaca kunci `hr.prorata_masuk_keluar`,
`hr.potongan_alpha`, `hr.potongan_cuti_tanpa_gaji`, `hr.potongan_telat_per_menit`, `hr.overtime.sumber` (bawaan
`pengajuan`, K-39), `hr.overtime.ambang_menit`, `hr.overtime.mode`, `hr.overtime.work_days_per_week`,
`hr.overtime.hitung_absensi`, `hr.pembulatan_rupiah`, dan — juga dibaca di tempat lamanya — `hr.prorata_perubahan_gaji`,
`hr.overtime.multiplier`, `hr.overtime.hours_divisor`). Kalender kerja PT: `services/hr_work_calendar.py`.

| Field / perubahan | Arti | Ditulis oleh |
|---|---|---|
| `hr_payslips.pay_rules` | Potret aturan hitung yang dipakai slip (prorata, potongan, sumber/menit minimal/cara pengali lembur, hari kerja seminggu, pembulatan) — 02 §5 D3 | `hr_payroll_service.compute_payslip` |
| `hr_payslips.overtime_base`, `bpjs_base` | Dasar upah lembur (Σ komponen ber-`in_overtime_base`) dan dasar iuran BPJS (Σ komponen ber-`in_bpjs_base`); isi awal = gaji pokok saja (angka sama dengan sebelum unit ini) | `compute_payslip` |
| `hr_payslips.pph21_annual.opening` | Saldo awal pajak yang ikut hitung ulang setahun (`{year, months, tax_gross, pension_deduction, pph21_withheld}`) atau `null` | `compute_payslip` |
| `hr_payslips.components[]` LEMBUR, KOMISI | Kembali masuk slip reguler (sejak PY-T2 tidak pernah masuk — lembur & komisi tidak terbayar) | `hr_pay_components.earning_components` |
| `hr_payslips.tax_gross` | Σ pendapatan & tanggungan kena pajak − Σ potongan bertanda kena pajak | `hr_pay_components.derive_columns` |
| `hr_pay_components.in_bpjs_base`, `in_overtime_base` | Dipakai mesin (dulu "belum dipakai") | layar Komponen & Masukan |
| `hr_attendance.overtime_min` | `hr.overtime.hitung_absensi`: `jam_kerja_lebih` (bawaan, menit kerja − durasi shift) · `lewat_jam_pulang` (menit sesudah jam pulang shift) | `hr_attendance_service.compute_metrics` (absen manual/impor/mesin, clock-out, ubah jam) |
| `hr_pay_components` kode `POT_ALPHA`, `POT_CUTI_TG`, `POT_TELAT` | Komponen bawaan baru tiap PT ("Potongan tidak hadir", "Potongan cuti tanpa gaji", "Potongan terlambat"): `kind: potongan`, `calc: absensi`, `bucket: other_deductions`, `taxable: true` (mengurangi bruto pajak), `account_code` = `gl_service.ACC_BEBAN_GAJI` (dikredit → mengurangi beban gaji). Muncul di slip hanya bila pengaturan potongannya menyala | `hr_pay_components.ensure_defaults` |
| `hr_pay_components.prorate` | Isi awal `GAJI_POKOK` & `TUNJANGAN` = `true` (dibagi saat prorata masuk/keluar menyala; dasar upah sehari potongan). PT lama: `scripts/migrasi_pyt3_aturan_gaji.py --apply` (H3) | `ensure_defaults` · layar Komponen & Masukan |
| `hr_pay_components.calc` `per_hari_hadir` / `persen_dasar` + `rate` | Komponen buatan pengguna: `rate` × hari hadir (rekaman hadir/telat, atau di luar lokasi yang disetujui) / `rate` % × gaji pokok slip (sesudah prorata). Hanya proses reguler (`allowed_run_types = ["regular"]`) | `create_component` / `update_component` |
| `hr_payslips.attendance_summary` | Ringkasan kehadiran masa kerja bila dipakai (potongan / per hari hadir): `work_days`, `alpha_days`, `unpaid_days`, `late_min`, `present_days` | `compute_payslip` (`hr_pay_rules.hitung_kehadiran`) |
| Baris slip prorata masuk/keluar | `hr.prorata_masuk_keluar` `hari_kalender` / `hari_kerja`: komponen ber-`prorate` × hari (kerja) masa kerja ÷ hari (kerja) bulan, label "{nama} ({tgl}–{tgl} {bulan})", pembulatan slip. Karyawan yang masuk sesudah akhir periode tidak ikut proses (tanpa sakelar) | `hr_pay_rules.atur_potongan` + `hr_pay_components.nilai_tetap` |

## PY-T4 — bayar gaji dari rekening berperuntukan Gaji, daftar transfer, batal setoran kewajiban

Bayar gaji (`services/hr_payroll_pay.py:pay_run`, `POST /api/hr/payroll/runs/{id}/pay`, izin `payroll.pay`): rekening
sumber = rekening AKTIF milik PT proses yang `purposes`-nya (PM-T1) memuat `gaji` (kosong → satu-satunya rekening gaji
PT); tanggal bayar `paid_date` (bawaan hari ini WIB, tidak sebelum tanggal jurnal gaji). Satu kas keluar
`cash_transactions` `ref_type="payroll_run"`, `ref_id` = id proses (id kas tetap dari id proses — kirim ulang = kas yang
sama), `contra_account_code` = akun pemetaan `sdm.hutang_gaji` → jurnal kas (`source_type="cash_transaction"`) Dr hutang
gaji / Cr kas rekening itu, bertanggal bayar. Jurnal bayar `payroll_pay` (jalur lama, kode akun dari isi permintaan) tidak
terbit lagi; jurnal lama tetap dibaca (Jejak Dokumen, label sumber). Proses dengan jurnal `payroll_pay` lama yang kasnya
gagal: kas baru menumpang jurnal itu (`journal_by_parent`). **Daftar transfer tidak disimpan** — diturunkan dari slip
(`hr_payslips.net` + potret `bank`) tiap kali dibaca (`transfer_list`), Σ wajib = `totals.net` (selain itu 409).

| Field (`hr_payroll_runs`, ditambah) | Arti | Ditulis oleh |
|---|---|---|
| `pay_account_id`, `pay_account_name` | Rekening sumber pembayaran (nama = potret saat dibayar, untuk tampilan "Dibayar … dari …") | `pay_run` (niat) → `_selesai` (dari kas) |
| `paid_date` (`YYYY-MM-DD`) | Tanggal bayar = tanggal kas & jurnal bayar | `pay_run` (niat) → `_selesai` |
| `transfer_total`, `transfer_count` | Σ nominal daftar transfer (= kas keluar) dan jumlah penerima saat dibayar | `_selesai` |
| `paid_by`, `paid_by_id` | Pembayar (kontrol dua orang `kontrol.proses_gaji`, K-41) | `pay_run` (niat) |
| `cash_txn_id`, `cash_txn_number`, `paid_journal_id`, `paid_journal_number` | Kas keluar dan jurnal kasnya (L8) | `_selesai` (kas juga saat jurnal gagal) |
| `pay_gl_status` (`pending` · `posted` · `failed` · `not_required`), `pay_gl_error`, `pay_gl_failed_at` | Penanda jurnal bayar; `failed` → proses kembali `posted`, kas tersimpan dan tampil di Posting Gagal jenis Transaksi Kas; ulang dari panel → `hr_payroll_pay.selesaikan_dari_kas` (`posting_registry._retry_cash`) | `pay_run` |

Tanpa migrasi: proses lama yang sudah dibayar tidak diisi field baru. Proses `posted` dengan kas pembayaran hidup tidak
bisa dianulir (`void_run` 409).

| Field (`hr_statutory_remittances`, ditambah) | Arti | Ditulis oleh |
|---|---|---|
| `status` `voiding` · `void` | Batal setoran (`POST /api/hr/payroll/remittances/{id}/void`, izin `payroll.void`, alasan ≥ 5 huruf): klaim `done → voiding` → kas setoran dibalik lewat `post_durable` (`cash_transaction_void`, bertanggal setor) lalu kas `void` → `void`; gagal → kembali `done`. Setoran `void` tidak dihitung "sudah disetor" (`outstanding`, `outstanding_year`) | `hr_remittance_service.void_remittance` |
| `void_reason`, `voided_by`, `voided_by_id`, `voided_at`, `void_journal_id`, `void_journal_number` | Jejak batal setoran | `void_remittance` |

`GET /api/hr/payroll/remittances` dan `…/outstanding` (`?period=` atau `?year=` → 12 masa per jenis) menerima `hr.view`
**atau** `payroll.pay`. `cash_transactions` setoran yang dibatalkan: `status: void`, `void_journal_entry_id`, `void_reason`,
`voided_by`, `voided_at`.

## KM-T5 — kartu "Capaian & Insentif Saya"; layar insentif lama dicabut

Tidak ada koleksi atau field tersimpan baru. Endpoint baru dan perubahan jawaban (semua hanya baca kecuali disebut):

| Endpoint | Isi / perubahan | Sumber |
|---|---|---|
| `GET /api/incentive/me?period=YYYY-MM` | Cukup login (`login_only_endpoints.LOGIN_ONLY`, milik sendiri). PT = PT aktif; sales = pelaku (`sales_id` diabaikan). `{period, entity_id, mode, achievement: {target_sales, omzet_bersih, pct_omzet, target_collection, uang_masuk, pct_pencairan, realisasi_harga_pct, facts_as_of}, sheets: [{sheet_number, pay_period, status, lines: [{component_name, basis_label, amount, is_adjustment, note, paid_run_number, snapshot: {target_sales, omzet_bersih, target_collection, uang_masuk, realisasi_harga_pct}}]}], auto_commission: {mtd, projection_month_end} \| null}`. `sheets` = lembar `approved`/`paid` PT itu dengan `pay_period` = `period`, hanya baris pelaku; persen tanpa pembagi = `null`; tanpa margin & piutang | `services/incentive_me.py` (pengumpul Capaian KM-T2, `incentive_sheets`, mesin komisi lama hanya untuk PT bukan `sheet`/`off`) |
| `GET /api/incentive/targets` | + `commission_mode` (PT aktif; "" di Semua PT) dan `commission_modes` `{PT: mode}` | `incentive_payroll.mode_pt` |
| `GET /api/home/sales` | + `incentive_mode`; PT `sheet`/`off`: `commission` = `null`, `history` = `[]`, `target` tanpa `amount`/`achievement_pct` (mesin komisi tidak dipanggil) | `home_service.sales_home` |
| `GET /api/home/admin` | `incentive_payout` per PT: `sheet` → Σ baris lembar disahkan belum ber-`paid_run_id` (`incentive_payroll.belum_dibayar`); lain → estimasi mesin. + `incentive_payout_label` ("Belum dibayar" · "Estimasi bulan ini" · "Belum dibayar + estimasi bulan ini" untuk Semua PT campuran) | `home_service._incentive_payout` |
| `GET /api/sales-users`, `GET /api/sales/leaderboard`, `GET /api/sales/my-rank` | Daftar sales = `incentive_targets.sales_roster` PT itu (Semua PT = gabungan) — akun berperan kustom beracuan sales ikut; sales PT lain tidak | `routers/crm.py`, `sales_force_service.leaderboard` |
| `GET /api/sales/commission`, `…/commission-history` | 409 "PT ini tidak memakai komisi otomatis. Lihat Capaian & Insentif." untuk PT bermode `sheet`/`off` | `routers/crm.py:_tolak_tanpa_komisi` |
| `GET /api/sales/incentive/gl-status` | + `mode`, `estimate` (Σ komisi otomatis daftar sales PT = angka akrual manual; 0 bila mode ≠ `accrue_then_settle`) | `gl_service.incentive_accrual_estimate` |
| `GET`/`POST /api/sales-targets` | **Dihapus** (pemanggil terakhir: layar lama yang dihapus unit ini). Target: `GET`/`PUT /api/incentive/targets` | — |

Tetap: `GET/POST /api/sales-incentives`, `GET/POST/PATCH/DELETE /api/incentive-rates` (bagian "Komisi otomatis (cara lama)"),
koleksi `incentive_rates` dan `sales_incentives` (dibaca mesin komisi PT bermode otomatis). Menghapus mesin komisi dan kedua
koleksi = pekerjaan lanjutan sesudah tidak ada PT bermode komisi otomatis.
**KA (23 Nov 2026):** mesin komisi otomatis tidak lagi dianggap "cara lama" — dikembangkan menjadi komisi per artikel
(tarif varian/artikel/kategori, pengali harga & capaian, potret aturan per baris pesanan) dan diatur di tab **Skema & Tarif**;
PT boleh memakai keduanya bersama Lembar Insentif (`auto_and_sheet`). Rute `/api/incentive-rates` + rute layar KA-8 tetap.

### saved_views — Tampilan Tersimpan Daftar Gudang  [FIX-8 IMPLEMENTED — K-B4-12, 10 Nov 2026]
Satu dokumen = kombinasi **saringan + urut + kolom (+ mode)** satu daftar, milik satu pengguna, opsional dibagikan
admin ke peran dan/atau PT. Dipulihkan saat daftar dibuka (bawaan pribadi → bawaan bersama).
* Field: `id` (`sv_…`) · `list_key` (`wms.inventory_rolls` | `wms.transfers` | `wms.outbound_tasks` — daftar di
  `saved_view_service.LISTS`) · `name` (1–60) · `state {filters{…}, sort{key,dir}|null, columns[kunci kolom
  DISEMBUNYIKAN], mode}` (di-whitelist per daftar, ≤ 4 KB) · `share {roles[], entity_ids[], is_default}` ·
  `is_default` (bawaan pribadi; satu per pengguna per daftar) · `owner_user_id` · `owner_name` · `created_at` ·
  `updated_at` · `updated_by`.
* **Cakupan:** USER-SCOPED (`entity_scope.USER_SCOPED_COLLECTIONS`) — TANPA `entity_id`. Kunci cakupan PT/lokasi
  (`entity_id`, `owner_entity_id`, `location_view`, `site_id`, …) DITOLAK 400 di `state`: cakupan tetap dari bilah
  "Lokasi: … ▾" + PT aktif dan dipagari endpoint daftarnya (FIX-1). Penerima tampilan bersama = peran cocok DAN PT
  yang bisa ia baca beririsan (`share.entity_ids` ⊆ PT yang dibaca admin pembuatnya).
* **Izin:** = izin LIHAT daftar (`product.view` roll · `transfer.view` transfer · `wms.view` tugas keluar). Pribadi:
  hanya pemilik (orang lain 404). Bersama: buat/ubah/hapus hanya `admin`. Jejak: `audit_logs` `saved_view.*`.
* Pagar tulis "Semua Entitas": `/api/saved-views` terdaftar (S) di `entity_write_guard.GROUP_LEVEL_EXACT`.
* Index: `(list_key, owner_user_id)`, `id`. Batas 30 tampilan per pengguna per daftar.

⚠️ **JANGAN BUAT** koleksi preferensi daftar lain (`list_presets`, `user_filters`, `view_prefs`) — perluas `LISTS`.
⚠️ Preset navigasi (`useViewPreset`, alias menu) BUKAN tampilan tersimpan — itu sekali-jalan dari tautan.

### material_reservations — Cadangan Bahan Makloon  [FIX-9 IMPLEMENTED — kunci per roll, 10 Nov 2026]
Cadangan bahan (produk × PT) untuk PR/MKO makloon (`services/material_reservation_service.py`). Sejak FIX-9 panjangnya
**dikunci di roll nyata** (`services/makloon_roll_lock.py`) — roll = SSOT, cadangan hanya cermin.
* Field inti: `id` (unik — dulu bisa ganda saat replan PR, bentrok `uq_id` FIX-5) · `product_id` · `owner_entity_id` ·
  `ref_type` (`purchase_requisition` | `makloon_order`) · `ref_id` · `pr_id`/`pr_number` · `mko_id`/`mko_number` ·
  `required_qty` · `qty` · `shortage_qty` · `status` (`active` | `consumed` | `released`) · `history[]`.
* Field FIX-9: `source_warehouse_id` (gudang sumber MKO `from_warehouse_id` / PR `warehouse_id`; kosong → gudang
  ber-panjang-bebas terbesar) · `locked_qty` · `locks[] {roll_id, roll_no, warehouse_id, lot, qty, unit, status}` —
  dibangun ulang dari roll sesudah setiap operasi. `qty − locked_qty` = **cadangan belum terkunci** (stok kurang); hanya
  bagian ini yang masih dikurangi `stock_figures.allocate_makloon`.
* Kunci di roll: `inventory_rolls.length_reservations[] {id: "rsv_…", qty, status: "reserved", ref: {type: "makloon",
  id: <id cadangan>, number, mko_id, mko_number, pr_id, pr_number, entity_id}}` — skema reservasi panjang WM-02 yang
  sama dengan potong SO (bukan skema kedua). Saldo: `inventory_balances.makloon_locked_qty` (bagian dari `reserved_qty`).
* Mutex per bahan × PT: `material_reservation_locks` (`_id = "rl:<id>"`, dihapus sesudah operasi).
* Migrasi cadangan lama: `scripts/fix_data_2026_11_10_fix9_kunci_makloon.py` (dry-run bawaan, `--undo`, pagar produksi).

⚠️ **JANGAN** mengunci cadangan makloon di field roll lain (`reserved_ref`, `makloon_hold`, …) — pakai
`makloon_roll_lock` (CAS per roll + cermin). Pengurang angka stok tetap satu: `stock_figures`.

## GRG — Greige keluar per yard: daftar kirim bahan makloon, toleransi kirim, cek muat C5 (16–17 Des 2026)

Spec `docs/superpowers/specs/2026-12-16-greige-keluar-per-yard-design.md` (§6–§8), hasil
`docs/superpowers/plans/2026-12-16-greige-keluar-per-yard-hasil.md`.

### makloon_issue_plans  [GRG-T3 IMPLEMENTED — daftar kirim roll utuh per langkah SPK]
```
Collection:  makloon_issue_plans         Prefix: mip_    Nomor: "<mko_number>/L<seq>" (tampilan, tidak unik)
Scope:       SCOPED (entity_id = PT SPK)
Service:     services/makloon_daftar_kirim.py (simpan/ganti ber-rev, batal, setujui selisih, kirim dari daftar, sinkron
             saat dibaca) · services/makloon_cek_muat.py (sesi cek muat C5) · services/handheld_makloon.py (jenis tugas
             C5 `outbound_makloon`) · services/makloon_roll_saran.py (saran roll utuh, dipotret ke `saran`)
Router:      routers/makloon_daftar_kirim.py (prefix /api):
             GET  /makloon-orders/{id}/steps/{seq}/roll-suggestion        (makloon_order.view)
             GET  /makloon-orders/{id}/steps/{seq}/issue-plan             (makloon_order.view)  → {plan|null}
             POST /makloon-orders/{id}/steps/{seq}/issue-plan             (makloon_order.issue) {warehouse_id, roll_ids, rev?}
             POST …/issue-plan/cancel {alasan}                            (makloon_order.issue)
             POST …/issue-plan/check/cancel {alasan}                      (makloon_order.issue)
             POST …/issue-plan/approve {alasan, rev?}                     (makloon_order.approve_issue_deviation)
             POST …/issue-plan/issue {alasan_selisih?, rev?}              (makloon_order.issue; idempoten Idempotency-Key)
Key Fields:  id, nomor, mko_id, mko_number, step_seq (int), entity_id, warehouse_id, product_id, product_name, unit,
             makloon_id, makloon_name,
             rolls[{roll_id, roll_no, epc, length, lot, bin_code, grade, asal: saran|tambahan}] (urut rak lalu nomor
               roll; `grade` sejak GRG-BSK-FIX — kolom Grade layar, roll BS terlihat),
             saran{roll_ids, total_qty, status, dibuat_pada}|null (potret saran asli),
             status draft|loading|checked|issued|cancelled, aktif: true (field DIHAPUS saat issued/cancelled),
             rev (int; naik tiap simpan), session_id|null, check{…}|null, checks_riwayat[≤ 20],
             approval{by, by_id, at, alasan, qty, rencana, bawah, atas, toleransi_pct, selisih_pct, roll_ids,
               session_id}|null,
             issued{at, by, qty, roll_ids, lanjut_aman?}|null, cancel{at, by, alasan, otomatis?}|null,
             created_at, created_by, created_by_id, updated_at, history[{at, event, by, note}] (≤ 100)
  check (hasil cek muat C5, spec §8.1): {session_id, result clean|with_issues|simulated, shipped_roll_ids, shipped_qty,
             shipped_count, tidak_dimuat[{roll_id, roll_no, length, alasan tidak_terbaca|manual|tanpa_tag}],
             kembalikan[{epc, roll_no, sumber asing|ditolak, …}], excluded_count, nearby_count,
             manifest[{roll_id, length}], dalam_toleransi, selisih_qty, selisih_pct, checked_at, checked_by, device}
Index:       uq_mip_active — UNIK WAJIB (mko_id, step_seq) parsial {aktif: true} (REQUIRED_UNIQUE_INDEXES, mode enforce
             aman: koleksi baru) · (entity_id, status, warehouse_id) · (mko_id, step_seq) · id unik-parsial
Aturan:      target & batas TIDAK disimpan — dihitung saat dibaca dari step.input_qty + `makloon.toleransi_kirim_pct`;
             hanya `approval` dan `check` memotret angka. Daftar TIDAK mengunci roll (KP-3): kirim memvalidasi ulang
             (`block_reason`) dan 409 menyebut nomor roll. Kirim dari `checked` = hanya roll terbaca (`shipped_roll_ids`),
             manifest panjang dibandingkan (ROLL_BERUBAH_SESUDAH_CEK). Langkah dikirim lewat jalur lama / SPK batal →
             daftar `cancelled` otomatis saat dibaca (`sinkron`; roll identik → `issued` lanjut aman).
Audit:       makloon_issue_plan_saved|_cancelled|_approved|_issued|_check_started|_checked|_check_cancelled
             (entity_type makloon_issue_plan), makloon_issue_check_completed (C5, entity makloon_order).
⚠️ JANGAN BUAT: koleksi kunci roll daftar kirim kedua (pakai `length_reservations`/`makloon_roll_lock` bila kelak perlu),
   makloon_loading_lists, issue_lists, palet_* (keputusan pemilik: per roll, tanpa entitas palet).
```

### rfid_verify_sessions — kind `makloon_loading`  [GRG-T4/T5]
```
Kind baru di koleksi sesi verifikasi RFID yang sama dengan cek muat SO (`rfid_print_service.scan_session` generik per kind).
Writer:      services/makloon_cek_muat.py (mulai / selesai / batal_cek / segarkan_harapan); pindaian C5 lewat
             handheld_sync (SESSION_KIND["outbound_makloon"] = "makloon_loading") + handheld_range (LOADING_KINDS).
Fields:      id rvs_…, kind "makloon_loading", plan_id (= makloon_issue_plans.id), nomor, mko_id, mko_number, step_seq,
             owner_entity_id (= PT daftar), warehouse_id, print_job_id null,
             expected[{epc, roll_id, roll_no, sku, product_name}] (roll daftar bertag AKTIF), untagged[], untagged_count,
             scanned_epcs, scan_sources, proof_epcs?, manual_epcs?, simulated_epcs?, excluded_reads?, nearby_reads?,
             rejected_exclusions?, scan_ranges?, expected_refreshed_at?, missing[], extra[],
             status open|completed|cancelled, result, completed_by, device_name, cancel_reason, cancelled_by
             TANPA order_id (audit radio → makloon_order/mko_id lewat handheld_range._sasaran_audit).
Aturan:      bukti = pindaian perangkat; manual bukan bukti; roll daftar tak terbaca = `tidak_dimuat` (tidak mengotori
             hasil, KP-10); asing kuat tak dikeluarkan + pengecualian ditolak ERP = `kembalikan` (kotor).
```

### makloon_orders.steps[].issue_deviation.persetujuan  [GRG-T1]
```
Field baru (hanya tulisan baru) bila kiriman dari gudang sendiri di luar toleransi lolos karena persetujuan:
  {sumber: "daftar_kirim"|"langsung", oleh, alasan, pada, toleransi_pct, bawah, atas, qty, rencana, selisih_pct}
  daftar_kirim = approval daftar kirim cocok roll & qty (|Δ| ≤ 0,01; batas dari potret persetujuan);
  langsung = pelaku ber-izin `makloon_order.approve_issue_deviation` + `deviation_reason` (MakloonIssueIn, ≥ 5 huruf).
  Riwayat SPK: event `issue_deviation_approved`. Terusan dari mitra (`sent_from`) tidak dinilai.
Pengaturan:  `makloon.toleransi_kirim_pct` (pct, bawaan 3, 0–50, global/PT, Pusat Pengaturan › Pembelian › Makloon: kirim bahan).
             GRG-BSK-FIX — `makloon.bs_lanjut_langkah` (bool, bawaan MATI, global/PT, sub-judul sama, izin `makloon.configure`):
             mati = roll grade BS tidak disarankan (kode `GRADE_BS` di "Tidak disarankan"; tetap boleh ditambah manual) dan
             bahan langkah berikutnya = hasil langkah − Σ panjang roll BS (`_reestimate_next`, penjelasan estimasi
             menyebutnya); hidup = cara lama (BS ikut disarankan & dihitung).
Izin:        `makloon_order.approve_issue_deviation` "Setujui kirim bahan di luar toleransi" (bawaan admin, manager, finance).
```

### Kode galat GRG (detail `{code, message, …}`, dibaca layar lewat `apiErrorText`)
```
Penjaga & saran:  DI_LUAR_TOLERANSI (409; + qty, rencana, bawah, atas, toleransi_pct, satuan, bisa_setujui),
                  JUMLAH_SPK_KOSONG (400)
Simpan daftar:    ROLL_TANPA_TAG, PANJANG_BELUM_TERVERIFIKASI (juga panjang kosong), SATUAN_ROLL_BERBEDA (400),
                  ROLL_TIDAK_BISA_DIKIRIM (kode HTTP dari block_reason / 400), DAFTAR_KIRIM_BERUBAH (409),
                  LANGKAH_SUDAH_DIKIRIM (409), SPK_DIBATALKAN (409, di luar spec)
Aksi daftar:      DAFTAR_KIRIM_TIDAK_ADA (404), CEK_MUAT_BERJALAN (409), PERSETUJUAN_TIDAK_PERLU (409)
Kirim dari cek:   CEK_MUAT_TIDAK_BERSIH, CEK_MUAT_SIMULASI, ROLL_BERUBAH_SESUDAH_CEK, TIDAK_ADA_ROLL_TERBACA (409)
Sesi cek muat:    CEK_MUAT_TIDAK_BERLAKU, CEK_MUAT_TIDAK_BERJALAN, CEK_MUAT_SEDANG_DISELESAIKAN (409),
                  SESI_CEK_TIDAK_ADA (404), DI_LUAR_ENTITAS (403)  — di luar daftar spec, pola sama
C5 (handheld):    pola jenis lain: DOC_CLOSED (konflik batch/complete), DOC_NOT_FOUND, SESSION_REQUIRED,
                  SESSION_NOT_FOUND, SESSION_MISMATCH
Kode alasan saran (`tidak_disarankan[].kode`, bukan galat HTTP): TANPA_TAG, PANJANG_BELUM_TERVERIFIKASI, PANJANG_KOSONG,
                  SATUAN_BERBEDA, TERTAHAN
```

## KODE — kode produk baru Task 6, 7 & 8: jawaban API, label, ganti tag, migrasi (22 Des 2026)
```
Spec:        docs/superpowers/specs/2026-12-22-kode-produk-baru-design.md (P-7..P-13, R-15..R-17); runbook
             docs/operasional/GANTI_KODE_PRODUK.md. Field & koleksi: `suppliers.kode_singkat` (per identitas),
             `klaim_kode_pemasok`, `makloons.supplier_id`, `makloon_orders` (`peringatan`), `inventory_rolls.ganti_varian_op`,
             `inventory_lots.ganti_varian_sewa`, `inventory_movements` `ganti_varian_grade`, `products` (`dibuat_dari`).
Migrasi:     `kode_singkat_pemasok_grup_2026_12_22` (`bootstrap.migrate_kode_singkat_pemasok_grup_2026_12_22`, jalan
             SEBELUM sinkron pemasok grup setiap start; jalan pertama dicatat di `migrations`).
Jawaban (dihitung, tidak disimpan kecuali disebut):
  POST /inventory/rolls/{id}/grade-override → + `varian` (ringkasan pindah + `pesan`); 500 `VARIAN_GRADE_TERTUNDA` bila
    langkah lanjutan terhenti (ulangi simpan — diteruskan tanpa tercatat dua kali).
  POST …/correct (Ubah data ERP & C5) → + `varian`, `message`; DISIMPAN `roll_corrections.varian`.
  Keputusan QC kedatangan → + `varian_grade`, `varian_grade_peringatan`; inspeksi 4-point → + `varian`.
  Lepas karantina retur `_release_summary` → + `varian_grade(_peringatan)`; posting BMM → + `varian_grade(_peringatan)`;
  terima makloon langkah terakhir → + `varian_grade(_peringatan)`; GRN `complete_task.created_rolls[]` → + `sku`
  (+ `grade_kode` bila pindah).
Label:       `rfid_label_template.TEMPLATE_VERSION` 7 — "Grade X" disembunyikan HANYA bila kode yang TERCETAK membawa grade
             itu (`grade_tampil`/`kode_tercetak_utuh`; grade A tidak pernah ditulis); kode format baru dipotong di TENGAH
             (`potong_kode`, ekor nomor warna + grade utuh). Snapshot item cetak membekukan `grade_kode`. Versi 7 (keputusan
             pemilik 22 Des): kode format baru TIDAK mencetak kode lama (`legacy_sku`) dan tidak mencetak LOKAL/IMPOR bila kode
             yang tercetak membawa asal (`asal_tercetak`) — RFID "PT · <kode baru utuh>", QR 58×40 "PT · kode" bila muat, selain
             itu kode utuh saja, baru dipotong tengah; kode format lama: perilaku lama. Label QR peramban
             `frontend/src/utils/rollLabels.js` (`gradeTertulis`) mencerminkan aturan yang sama dan mencetak kode produk.
Ganti tag:   KODE Task 8 — lihat `rfid_print_jobs` (PRN-ERP), `rfid_tags`, `inventory_rolls.label_cetak_ulang`, `audit_logs`
             `rfid_tags_replaced`.
```

### Isi pesanan khusus sampai ke penerima — G1-A (24 Des 2026)

```
Penyusun:    `services/special_order_brief.py` — `susun_brief(od, item)` SATU pintu untuk semua jalur (permintaan desain, spesifikasi &
             sample R&D, proofing, revisi, PR → PO, order makloon). Jangan merangkai brief pesanan khusus di tempat lain.
Pesanan:     `special_orders.items[].color_targets[]` dan `special_orders.spec.color_targets[]`
             = {color_id, code, name, hex, pantone_code, family, new_color, note}; `color_id` kosong = warna bebas (belum ada di
             Pustaka). `items[].color_id` = warna Pustaka pertama (layar & data lama). Labdip: satu warna per item.
             `special_orders.references[].item_id` — foto milik satu item; kosong = milik seluruh pesanan.
Penerima:    `order_briefs[]` di `md_samples`, `purchase_requisitions`, `purchase_orders`, `makloon_orders` = potret
             {special_order_id, special_order_number, special_order_item_id, line_no, customer_name, title,
             notes[{key,label,text,internal}], specs[{label,value}], colors[], quantity, unit, target_date, references[]}.
             Foto = RUJUKAN `path` yang sama, bukan salinan; harga target tidak ikut. `notes[].internal` tidak keluar ke supplier.
             `design_requests` memakai kolomnya sendiri; `color_targets[]` + `pantone_code`, `note`.
Foto:        GET `/api/rnd/samples|purchase-requisitions|purchase-orders|makloon-orders/{id}/order-references/{file_id}`.
```

### doc_events — catatan kejadian dokumen  [G2-B, 24 Des 2026]

```
Collection:  doc_events (hanya-tambah; `_id` = `id` = turunan dokumen + versi + perpindahan, jadi permintaan terulang tidak ganda)
Fields:      id, at, entity_id, warehouse_id, customer_id, doc_type, doc_id, doc_no, event (dibuat|status|ditugaskan|tenggat|…),
             status_dari, status_ke, actor {id, name}, pic_id, due_at, note
Kamus:       `backend/doc_status_registry.py` — SATU sumber jenis dokumen, status, label, selesai/belum, kolom pemegang, tenggat,
             gudang. Layar: `frontend/src/utils/kamusStatus.json` (dibangkitkan `scripts/buat_kamus_status.py`) dan
             `GET /api/enums` → `doc_status`. Kode di luar kamus tetap terbaca.
Pemegang:    `doc_status_registry.pemegang(jenis, dok)` → {pemilik: orang|gudang, pic_id, warehouse_id, due_at}. Kolom `pic_id`
             pada dokumen (bila diisi) menang atas kolom lamanya (sales_id, assigned_to, …). Tugas gudang dimiliki gudangnya.
Penulis:     `services/doc_events.catat_kejadian(...)` — tidak pernah menggagalkan aksi utama. Dipanggil `services/pintu_status.py`
             (`tulis` | `ambil` | `tulis_banyak`, pintu menulis status dokumen) dan jaring `sesudah_audit` (dokumen baru +
             penulis status yang belum lewat pintu). Penjaga INV-STATUS-01.
Pembaca:     `doc_events.linimasa(jenis, dok)` · `GET /api/documents/kejadian/{doc_type}/{doc_id}` (jendela Jejak Dokumen).
             Dokumen lama: riwayat dari `status_history` miliknya; tidak dimigrasi.
Kesehatan:   `doc_events.kesehatan()` di `GET /api/config/health` → `kejadian` {gagal, tertunda, contoh, …}.
Notifikasi:  `notifications.doc_type`, `notifications.doc_id` = dokumen yang dibicarakan (notifikasi lama: diturunkan saat dibaca).
             Giliran kerja selesai pada `resolved_at`, bukan `read`.
```

### Perkiraan selesai pesanan khusus — G6-A (24 Des 2026)

```
Penghitung:  `services/special_order_perkiraan.py` — satu-satunya. Tahap: desain · labdip/sample · ACC pelanggan · bahan/PO · makloon
             · QC · kirim. Perkiraan pesanan = barang yang jalurnya paling lambat; dihitung ulang tiap dokumennya berubah + 07.10.
Lama bawaan: pengaturan `sales.special_order_lama_*` (hari).
Pesanan:     `special_orders.perkiraan` = {tanggal, tahap, nama_tahap, pemegang, terlambat, lewat_hari, tahap_terlambat[], sebab_umum,
             rinci, dihitung_at} (simpanan hasil hitung untuk daftar); `special_orders.rencana_tahap` = target tiap tahap, dibekukan saat disetujui.
             `special_orders.items[].fabric_type|gramasi|lebar` = kain per barang (kosong = spesifikasi pesanan, data lama).
             `special_orders.arahan` = arahan untuk pembuat (tampil di desain, R&D, PO, makloon; tercetak di surat pemasok).
             `special_orders.notes` = catatan internal, tidak pernah tercetak.
Isian divisi: `perkiraan_selesai`, `perkiraan_sebab` (kode dari daftar `SEBAB`; sales membaca labelnya), `perkiraan_alasan` (catatan
             internal, tidak ikut ke sales; di riwayat dokumennya tersimpan terpisah sebagai `catatan_internal`), `perkiraan_at`, `perkiraan_oleh` di `design_requests`, `md_samples`,
             `purchase_orders` lewat PATCH `/api/perkiraan-selesai/{desain|sample|po}/{id}`. Tanggal dokumennya sendiri (`due_date`,
             `target_date`, `expected_delivery_date`) TIDAK berubah; tanggal PO resmi tetap lewat amandemen.
Sample:      `services/penyaji_sample.py`, dipanggil `redaksi_respons` untuk SEMUA jawaban JSON (baca dan tulis): sample, spesifikasi, dan
             kabarnya di dokumen lain dikenali dari bentuknya; rute tidak memanggil apa-apa. Catatan divisi untuk pemegang
             `rnd.assess|decide|manage`; harga pemenang & biaya untuk `rnd.decide` / `od_pricing.view_cost`; pemasok mengikuti
             `field_visibility.supplier`. Tanpa hak itu `supplier_id|supplier_name` berisi penanda netral, bukan kosong: `mitra-a` "Pemasok A"
             = urutan peserta di satu sample; `mitra-1` "Pemasok 1" = urutan versi warna di satu warna. Server mengembalikannya ke pemasok asli
             lewat `pemasok_asli(sample, id)` (ronde, kirim, keputusan, uji wajib, surat perintah kerja). Cetakan memakai `field_visibility.redact`.
Baca:        GET `/api/special-orders/{id}/lacak` (tahap tiap barang) · GET `/api/special-orders?terlambat=true`.
Pemberitahuan: `special_order_perkiraan` ke sales pemegang tokonya dan pembuat pesanan saat perkiraan mundur, beserta sebab umumnya.
Realisasi PR: `services/pr_sourcing_service.py` satu-satunya penulis `purchase_requisitions.items[].realized_qty|realizations[]`: PO
             biasa, PO gabungan, PO dari RFQ (`kunci_pr_rfq` → `catat_po_rfq`), makloon. PO diamandemen, ditutup kurang, diretur,
             ditolak, atau batal → `samakan_realisasi_po` (`realizations[].qty_awal|disamakan_at|disamakan_oleh`).
             PO yang berubah selagi PR-nya terkunci disamakan `sesudah_kunci_lepas` (semua PO milik PR) begitu kuncinya lepas; yang
             masih tertinggal dibetulkan `sapu_realisasi` di pemeriksaan berkala `saga_lock_watch`.
             Status pemenuhan `partial` + `sisa_beli` = bagian yang masih perlu dibeli. `rfqs.items[].pr_line_no` = baris PR asalnya.
Spesifikasi: `md_specs.jenis_kain_belum_tahu` = jenis kain di spesifikasi masih sementara; surat menulis "Belum ditentukan".
```

### Permintaan perubahan pesanan — G6-B (24 Des 2026)

```
Dokumen:     `doc_amendments` dengan `jenis: "perubahan_pesanan"` (bukan koleksi baru). `lines[]`, `stock_impact`,
             `payment_impact`, `invoice_impact` = dampak yang dilihat pengusul dan penyetuju; `payload.permintaan` = isi yang
             diminta; `payload.dasar` = isi pesanan saat diajukan (berubah → tidak bisa disetujui); `extra_permission` =
             izin kedua pemutus bila harganya ikut berubah; `attachments[]` = bukti unggahan; `city_result[]` = roll kota lain
             yang benar-benar dilepas dan gantinya.
Pesanan:     `sales_orders.applied_change_ids[]` — permintaan yang sudah berlaku, ditulis bersama perubahannya.
Nota:        `credit_notes.source: "perubahan_pesanan"` = dokumen selisih terhadap faktur yang sudah terbit. Nilainya sudah ada
             di pesanan, jadi nota ini tidak menambah tagihan, bayaran, atau jurnal.
Layanan:     `services/permintaan_perubahan_service.py` (rancang, dampak, ajukan, terapkan) memakai mesin
             `so_override_service.apply` dan `amendment_service`. Rute: `routers/order_changes.py`; `/override` dan `POST /amendments` ditutup (410) oleh PP-02.
```

### Rencana kirim, perjalanan, ekspedisi — G4-A (24 Des 2026)

| Collection | Prefix/ID | Penulis utama | Catatan |
|-----------|-----------|---------------|---------|
| perjalanan_kirim | pjl_ (nomor `JLN-`) | services/perjalanan_service.py, services/terbit_sj.py, services/batal_sj.py | Satu armada sekali jalan. Bersama antar-PT (`entity_ids[]`, `gudang_ids[]`); `warehouse_id` = gudang asal, dipilih petugas atau terisi dari surat jalan pertamanya (`gudang_otomatis`); `muatan[]` = {pesanan, kiriman, barang (kosong = seluruh kiriman), `roll.<gudang>[]` = roll yang naik truk ini (PP-03; hanya `services/daftar_muat.py` yang menulis, kosong = semua yang sudah diambil)}. Surat jalan yang terbit dari daftar itu bertanda `shipments.daftar_truk`; hasil cek muatnya di `sales_orders.loading_checks_truk.<gudang>.<perjalanan>`. `muatan[].surat` = {nomor, batch_id, delivery_id, cetakan}: nomor surat jalan sebelum truknya jalan; `muatan[].surat_lama` = surat jalan versi lama yang ikut diangkut; `surat_batal[]` = nomor yang batal; `mode` `own_fleet`, `expedition`, atau `diambil` (`kode_ambil`). Izin bayar yang diminta di `sales_orders.izin_bayar_diminta`; izin kirim yang diminta gudang dan belum diputus di `sales_orders.izin_muat_diminta.<gudang>.<kiriman>` (`services/izin_muat.py`). Pindah gudang menyimpan yang sejenis di `warehouse_transfers.muat.rolls[]`, dan yang tidak ikut di `tertinggal[]` (`services/muat_pindah.py`). Dibuka bila salah satu PT terjangkau, diubah bila semuanya. Status `disusun` → `berangkat` → `selesai`, atau `batal`. |
| ekspedisi | eks_ | services/ekspedisi_service.py | Master ekspedisi: nama, `layanan[]`, kontak, `supplier_id` (pemasok penagih ongkir). Bersama semua PT. |
| biaya_kirim | okr_ | services/ongkir_service.py, services/ongkir_nota.py | Ongkos kirim nyata satu perjalanan/pengiriman untuk satu PT: `rincian[]` per pesanan {ongkir, `ditanggung` kn/pelanggan, `nota`}, `bukti[]`, `dokumen[]` (draf tagihan ekspedisi `vendor_bills` atau `petty_expenses`; satu tagihan boleh menagih beberapa catatan, `vendor_bills.ongkir_ids`, PP-15). Tidak menjurnal; uangnya lewat dokumen itu dan nota debit `credit_notes.source: "ongkir_kirim"`. |

```
Pesanan:     `sales_orders.rencana_kirim[]` = {id, baris:[{line_id, qty}], cara, address_id|alamat_ringkas, lokasi_ambil, tanggal,
             kurir:{jenis, ekspedisi_id, layanan}, ongkir:{perkiraan, ditanggung}, status, versi, riwayat[]}. Pesanan tanpa isian ini
             dibaca sebagai SATU kiriman turunan (`services/rencana_kirim.baca`); tidak ada data lama yang diubah.
Tugas ambil: `wms_tasks.rencana_id` = kiriman yang disiapkan tugas itu; `hold_until` = ditahan sampai tanggal ambil; `rencana_ditahan` = kirimannya
             sedang diubah, belum boleh mulai diambil (`services/rencana_tugas.py`, `services/rencana_ubah.py`).
Surat jalan: `shipments.rencana_id`, `perjalanan_id`, `ship_to`, `fulfillment_method`, `rencana_tanggal` (salinan saat terbit),
             `menggantikan` (surat jalan batal yang diganti); surat jalan batal: `status: cancelled` + `batal` {alasan, oleh,
             pada, pengganti}.
Tagihan:     `sales_orders.extra_billing_lines[]` dari nota ongkir membawa `jenis: "ongkir"` dan `di_faktur` (tampil sebagai baris di
             faktur pesanan, bukan nota tersendiri). Bukan nilai barang: tidak dibagi ke surat jalan.
```

### Letak berkas foto: server atau Cloudflare — G9-A (24 Des 2026)

```
Koleksi:     sys_berkas_awan (SHARED; `_id` = path berkas, jadi satu berkas satu baris). Kosong selama Cloudflare belum dihidupkan.
Kolom:       path, jenis, ukuran, md5, asal (langsung|gagal_kirim|lama), status (menunggu|terkirim|hapus|dihapus|tidak_ada),
             di_server, kosongkan, percobaan, galat, coba_lagi_pada, klaim, sewa_sampai, dikirim_pada, dihapus_pada.
Pintu:       `services/storage_service.py` (put_object | get_object | delete_object) — SATU-SATUNYA untuk semua modul.
             Bagian Cloudflare: `services/berkas_awan.py` (aturan) dan `services/penyimpanan_awan.py` (sambungan).
Jenis:       `services/penyimpanan_jenis.py` = awalan path → nama. Semua jenis terdaftar ikut pindah. Awalan baru WAJIB
             didaftarkan (dijaga `tests_mem/test_GB_G9-A_penjaga.py`); yang tidak terdaftar tetap di server.
             `simpan_terus` (bukti uang, laporan bayar, persetujuan) = salinan di `terhapus/` tidak dibuang otomatis.
Pengaturan:  `system_settings{scope: "integrations"}.cloudflare_r2`; kunci rahasia terbungkus `secret_box`, tidak pernah dikirim balik.
             Masa simpan foto terhapus: `ops.deleted_photo_retention_days`.
Rute:        `/api/admin/integrations/penyimpanan-foto` (GET, PUT, /uji, /aktif, /pindahkan, /kosongkan), izin `integration.manage`.
Penjadwal:   foto_awan_kirim (10 menit), foto_terhapus_buang (03.50).
Baca gagal:  Cloudflare putus = 503 `PenyimpananTakTerhubung`, bukan 404.
```

### Pemegang roll (PP-06, 28 Des 2026)
```
Pintu:       `services/pemegang_roll.py`: `catatan(roll)` = semua yang memegang roll ini, dibaca dari kolomnya sendiri; `kalimat` / `alasan` / `tolak` = sebabnya, satu kalimat
             untuk semua layar; `sisihkan` = penulis `earmarked_for`. Tidak ada koleksi baru.
Kolom yang dibaca di `inventory_rolls`: status, reserved_ref, length_reservations[], repair_open, bucket_ref, supplier_return_ref, return_id + qc_status, qc_task_id, bs_hapus_id, bs_po,
             active_movement, tahanan{} / inspection.hold, earmarked_for.
Kolom baru:  `inventory_rolls.disposed_qty`, `disposed_at` = panjang roll yang dibuang (`length_remaining` = 0), juga dari Nasib barang retur · `inventory_rolls.pindah_lot` = penanda pindah lot terakhir ·
             `mfg_work_orders.qc.{task_id}` + `completion.{qc, roll_ids[]}` · `wms_tasks.source_type: "work_order"` (`wo_id`, `wo_number`) = QC hasil produksi sendiri ·
             `purchase_returns.dampak_diajukan[]` = pesanan yang kehilangan barang saat retur diajukan · `inventory_lots.saga_lock` aksi `lot_pindah_roll` ·
             `cycle_count_sessions.items[].adjustment.sebab` = mengapa selisihnya tidak diterapkan.
Untuk layar: `GET /api/inventory/rolls` membawa `aksi_tahan {aksi: hold|release|"", minimal}`; `GET /api/production/work-orders/{id}` membawa `roll_bahan {bahan: [roll]}` selama dirilis.
```
