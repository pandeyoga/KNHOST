# Inventaris jenis dokumen — nomor × registri cetak × mesin

> Dibangkitkan dari `backend/services/doc_print_inventory.py` (jangan diubah tangan; uji `test_G3D_inventaris_penjaga.py` membandingkan isi berkas ini). Paket N3-a, gelombang G3-D.

Jawaban atas pertanyaan pemilik (N3) "apakah semua dokumen bisa diedit di menu edit dokumen?": **semua jenis yang terdaftar di registri cetak** bisa diatur naskah, kop, tanda tangan, dan bagian tampil/sembunyi-nya di Desainer PDF (keputusan O2-1, tahap 1; kolom tabel tahap berikut). Jenis lain tercantum di bawah dengan alasannya.

* Jenis nomor di katalog: **89** · dicetak lewat registri: **37** · tidak dicetak: **33** · ditunda: **19**.
* Jenis cetak di registri (`DOC_REGISTRY`): **38**.

## 1. Jenis nomor × cetakan

| Jenis nomor | Nama | Kelompok | Koleksi | Jenis cetak (Desainer PDF) | Status / alasan |
|---|---|---|---|---|---|
| `so` | Pesanan penjualan | Penjualan | `sales_orders` | `sales_order` — Pesanan Penjualan | Dapat diedit |
| `sos` | Pesanan sampel | Penjualan | `sales_orders` | `sales_order` — Pesanan Penjualan | Dapat diedit |
| `sj` | Surat jalan | Penjualan | `shipments` | `shipment` — Surat Jalan | Dapat diedit |
| `cn` | Nota kredit | Penjualan | `credit_notes` | `credit_note` — Nota Kredit / Debit Penjualan | Dapat diedit |
| `dn` | Nota debit | Penjualan | `credit_notes` | `credit_note` — Nota Kredit / Debit Penjualan | Dapat diedit |
| `amd` | Amandemen dokumen | Penjualan | `doc_amendments` | — | Ditunda (akan dicetak): Amandemen dokumen dikirim ke pelanggan lewat nota kredit/debit yang lahir darinya; naskah amandemen sendiri belum dirancang. (N3 tahap lanjut) |
| `sret` | Retur penjualan | Penjualan | `sales_returns` | `sales_return` — Nota Retur Jual | Dapat diedit |
| `cn_retur` | Nota kredit retur | Penjualan | `credit_notes` | `credit_note` — Nota Kredit / Debit Penjualan | Dapat diedit |
| `scr` | Pemakaian saldo pelanggan | Penjualan | `store_credit_redemptions` | — | Tidak dicetak: Pemakaian saldo pelanggan: catatan internal, tampil di rekening koran. |
| `cf` | Masukan pelanggan | Penjualan | `customer_feedbacks` | — | Tidak dicetak: Masukan pelanggan: catatan internal CRM. |
| `pin` | Permintaan internal | Penjualan | `internal_requests` | — | Tidak dicetak: Permintaan internal antar-PT: catatan internal; dokumen cetaknya adalah transaksi antar-PT. |
| `sord` | Pesanan khusus | Penjualan | `special_orders` | `special_order` — Pesanan Khusus | Dapat diedit |
| `inv` | Faktur penjualan | Penjualan | `invoices` | `invoice` — Faktur Komersial | Dapat diedit |
| `po` | Pesanan pembelian | Pembelian | `purchase_orders` | `purchase_order` — Pesanan Pembelian | Dapat diedit |
| `pr` | Permintaan pembelian | Pembelian | `purchase_requisitions` | `purchase_requisition` — Permintaan Pembelian | Dapat diedit |
| `rfq` | Permintaan penawaran | Pembelian | `rfqs` | `rfq` — Permintaan Penawaran (RFQ) | Dapat diedit |
| `pret` | Retur pembelian | Pembelian | `purchase_returns` | `purchase_return` — Nota Retur Beli | Dapat diedit |
| `dn_retur_beli` | Nota debit retur pembelian | Pembelian | `purchase_returns` | `purchase_return` — Nota Retur Beli | Dapat diedit |
| `vb` | Tagihan pemasok | Pembelian | `vendor_bills` | `vendor_bill` — Tagihan Supplier | Dapat diedit |
| `vbm` | Tagihan jasa makloon | Pembelian | `vendor_bills` | `vendor_bill` — Tagihan Supplier | Dapat diedit |
| `lcv` | Biaya tambahan pembelian | Pembelian | `landed_cost_vouchers` | `landed_cost` — Voucher Biaya Masuk | Dapat diedit |
| `sct` | Kontrak pemasok | Pembelian | `supplier_contracts` | — | Ditunda (akan dicetak): Kontrak pemasok berisi pasal bebas; butuh rancangan naskah sebelum didaftarkan. (N3 tahap lanjut) |
| `mko` | SPK makloon | Pembelian | `makloon_orders` | `makloon_spk` — SPK Makloon | Dapat diedit |
| `msj` | Surat jalan kirim bahan makloon | Pembelian | `makloon_shipments` | `makloon_sj` — Surat Jalan Kirim Bahan Makloon | Dapat diedit |
| `wo` | Perintah kerja produksi | Pembelian | `mfg_work_orders` | — | Ditunda (akan dicetak): Perintah kerja produksi: belum ada layar produksi yang mencetak (modul manufaktur belum aktif). (belum dijadwalkan) |
| `fkt` | Faktur pajak keluaran | Keuangan | `tax_invoices` | `tax_invoice` — Faktur Pajak | Dapat diedit |
| `fpm` | Faktur pajak masukan | Keuangan | `tax_invoices_in` | — | Tidak dicetak: Faktur pajak masukan: dokumen milik pemasok (dicatat, tidak diterbitkan KN). |
| `ar` | Penerimaan piutang | Keuangan | `ar_receipts` | `ar_receipt` — Kwitansi Penerimaan | Dapat diedit |
| `lb` | Laporan bayar pelanggan | Keuangan | `payment_reports` | — | Tidak dicetak: Laporan bayar pelanggan: masukan dari pelanggan, bukan dokumen terbit KN. |
| `cash` | Transaksi kas dan bank | Keuangan | `cash_transactions` | — | Tidak dicetak: Transaksi kas/bank dicetak sebagai Bukti Kas Keluar/Masuk (jenis nomor bkk/bkm) yang menunjuk satu atau beberapa transaksi kas. |
| `je` | Jurnal | Keuangan | `journal_entries` | `journal_entry` — Voucher Jurnal | Dapat diedit |
| `cb` | Kontrabon | Keuangan | `contra_bons` | `contra_bon` — Tanda Terima Kontrabon | Dapat diedit |
| `rpb` | Rencana pembayaran | Keuangan | `payment_plans` | `payment_plan` — Rencana Pembayaran | Dapat diedit |
| `slb` | Keputusan selisih bayar | Keuangan | `payment_variance_decisions` | — | Tidak dicetak: Keputusan selisih bayar: catatan keputusan internal. |
| `denda` | Nota denda | Keuangan | `penalties` | `penalty` — Nota Denda Keterlambatan | Dapat diedit |
| `case` | Kasus keuangan | Keuangan | `finance_cases` | — | Tidak dicetak: Kasus keuangan: catatan internal Pusat Kasus. |
| `fa` | Aset tetap | Keuangan | `fin_fixed_assets` | — | Ditunda (akan dicetak): Voucher aset tetap: dicetak auditor; menunggu paket aset tetap. (AT-1/AT-2 (G3-E, G6-C)) |
| `pd` | Uang muka karyawan | Keuangan | `cash_advances` | — | Ditunda (akan dicetak): Uang muka karyawan (PD): kas pencairannya dicetak sebagai BKK (G5-C); formulir PD masih dicetak di layar (docPrint.js). (N3 tahap lanjut) |
| `stl` | Pertanggungjawaban uang muka | Keuangan | `cash_advance_settlements` | — | Ditunda (akan dicetak): Pertanggungjawaban uang muka (LPJ): kas pengembalian/bayar kelebihannya dicetak sebagai BKM/BKK (G5-C); lembar LPJ masih dicetak di layar (docPrint.js). (N3 tahap lanjut) |
| `mcc` | Biaya kampanye pemasaran | Keuangan | `mkt_campaign_costs` | — | Tidak dicetak: Biaya kampanye pemasaran: catatan internal. |
| `pkr` | Pengajuan perubahan kredit | Keuangan | `credit_profile_requests` | — | Tidak dicetak: Pengajuan perubahan profil kredit: alur persetujuan internal. |
| `ttp` | Titipan tunai sales | Keuangan | `cash_holdings` | — | Ditunda (akan dicetak): Titipan tunai sales: tanda terima titipan belum dirancang. (belum dijadwalkan) |
| `stt` | Setoran titipan tunai sales | Keuangan | `cash_deposits` | — | Ditunda (akan dicetak): Setoran titipan tunai sales: bukti setor belum dirancang. (belum dijadwalkan) |
| `pdn` | Pindah dana antar rekening | Keuangan | `fund_transfers` | `fund_transfer` — Bukti Pindah Dana | Dapat diedit |
| `pkk` | Pengajuan kas keluar manual | Keuangan | `cash_out_requests` | — | Tidak dicetak: Pengajuan kas keluar manual: kas yang terbit sesudah disetujui dicetak sebagai BKK (G5-C). |
| `opk` | Opname kas | Keuangan | `cash_counts` | — | Ditunda (akan dicetak): Opname kas: berita acara hitung kas belum dirancang; kas penyesuaiannya dicetak sebagai BKK/BKM. (belum dijadwalkan) |
| `stp` | Setor pajak | Keuangan | `tax_remittances` | — | Ditunda (akan dicetak): Setor pajak: bukti setor (NTPN) dicetak di paket pajak. (belum dijadwalkan) |
| `exp` | Pengeluaran kas kecil | Keuangan | `petty_expenses` | — | Tidak dicetak: Pengeluaran kas kecil: catatan pencatatan; kertasnya Bukti Kas Keluar (BKK) dari transaksi kasnya. |
| `rmb` | Klaim reimbursement karyawan | Keuangan | `reimbursement_claims` | — | Ditunda (akan dicetak): Klaim reimbursement karyawan: formulir klaim belum dirancang; bukti bayar Finance = BKK dari kas bayarnya. (belum dijadwalkan) |
| `bkk` | Bukti kas keluar (BKK) | Keuangan | `cash_vouchers` | `cash_voucher_out` — Bukti Kas Keluar (BKK) | Dapat diedit |
| `bkm` | Bukti kas masuk (BKM) | Keuangan | `cash_vouchers` | `cash_voucher_in` — Bukti Kas Masuk (BKM) | Dapat diedit |
| `ump` | Uang muka pemasok | Keuangan | `supplier_prepayments` | — | Tidak dicetak: Uang muka pemasok: catatan persetujuan; kertasnya Bukti Kas Keluar (BKK) dari transaksi kas bayarnya. |
| `trf` | Mutasi gudang | Gudang | `warehouse_transfers` | `transfer` — Surat Jalan Transfer | Dapat diedit |
| `grn` | Penerimaan barang | Gudang | `goods_receipts` | `goods_receipt` — Bukti Kedatangan Barang (GRN) | Dapat diedit |
| `ins` | Inspeksi mutu | Gudang | `inspections` | `inspection_spk` — SPK Inspeksi & QC | Dapat diedit |
| `reg` | Registrasi awal stok | Gudang | `cycle_count_sessions` | `cycle_count` — Stock Opname | Dapat diedit |
| `lot` | Nomor lot | Gudang | `inventory_lots` | — | Tidak dicetak: Nomor lot: atribut stok; dicetak sebagai label roll, bukan dokumen. |
| `rtn` | Roll hasil retur | Gudang | `inventory_rolls` | — | Tidak dicetak: Nomor roll hasil retur: label roll (editor label RFID). |
| `rpr` | Perintah perbaikan | Gudang | `repair_orders` | — | Ditunda (akan dicetak): Perintah perbaikan/celup ulang: lembar kerja belum dirancang. (belum dijadwalkan) |
| `lg` | Pengiriman logistik | Gudang | `logistics_deliveries` | `delivery_manifest` — Manifest Kendaraan | Dapat diedit |
| `jln` | Perjalanan kirim | Gudang | `perjalanan_kirim` | `trip_recap` — Surat Rekap Perjalanan | Dapat diedit |
| `vhl` | Catatan pemakaian kendaraan | Gudang | `vehicle_usage_logs` | — | Tidak dicetak: Catatan pemakaian kendaraan: catatan internal. |
| `cc` | Hitung stok RFID | Gudang | `rfid_cycle_counts` | — | Tidak dicetak: Nomor internal RFID dekat gerbang (terkunci, H7); label ZPL lewat editor label RFID sendiri. |
| `btg` | Kedatangan barang RFID | Gudang | `putaway_orders` | — | Tidak dicetak: Nomor internal RFID dekat gerbang (terkunci, H7); label ZPL lewat editor label RFID sendiri. |
| `pa` | Perintah simpan barang | Gudang | `putaway_orders` | — | Tidak dicetak: Nomor internal RFID dekat gerbang (terkunci, H7); label ZPL lewat editor label RFID sendiri. |
| `pj` | Tugas cetak label RFID | Gudang | `rfid_print_jobs` | — | Tidak dicetak: Nomor internal RFID dekat gerbang (terkunci, H7); label ZPL lewat editor label RFID sendiri. |
| `hbs` | Penghapusan barang BS | Gudang | `bs_penghapusan` | — | Tidak dicetak: Penghapusan barang BS: catatan persetujuan internal; barangnya dibuang, bukan dikirim. |
| `bmm` | Barang masuk manual | Gudang | `manual_receipts` | — | Tidak dicetak: Barang Masuk Manual (mode adaptasi): catatan internal gudang; yang dicetak adalah label RFID tiap roll (sumber cetak manual_receipt:<id>). |
| `bkl` | Barang keluar manual | Gudang | `manual_issues` | `manual_issue` — Surat Jalan Barang Keluar Manual | Dapat diedit lewat templat `shipment` (Surat Jalan) |
| `ic` | Transaksi antar-PT | Antar-PT | `interco_transactions` | — | Ditunda (akan dicetak): Transaksi antar-PT: faktur antar-PT sudah lewat Faktur Pajak/Retur Antar-PT; lembar transaksi sendiri belum dirancang. (N3 tahap lanjut) |
| `ics` | Pelunasan antar-PT | Antar-PT | `interco_settlements` | — | Ditunda (akan dicetak): Pelunasan antar-PT: bukti pelunasan belum dirancang. (N3 tahap lanjut) |
| `icl` | Pinjaman antar-PT | Antar-PT | `interco_loans` | — | Ditunda (akan dicetak): Pinjaman antar-PT: perjanjian pinjaman belum dirancang. (N3 tahap lanjut) |
| `icr` | Retur antar-PT | Antar-PT | `interco_returns` | `interco_return` — Nota Retur / Kredit Antar-PT | Dapat diedit |
| `icc` | Tagihan insentif antar-PT | Antar-PT | `interco_charges` | — | Tidak dicetak: Tagihan insentif antar-PT: catatan internal grup. |
| `dsr` | Permintaan desain | R&D | `design_requests` | — | Tidak dicetak: Permintaan desain: catatan alur R&D. |
| `smp` | Sampel | R&D | `md_samples` | `md_sample_work_order` — Surat Perintah Kerja Sampel R&D | Dapat diedit |
| `spec` | Spesifikasi produk | R&D | `md_specs` | — | Ditunda (akan dicetak): Spesifikasi produk R&D: lembar spesifikasi belum dirancang. (N3 tahap lanjut) |
| `lv` | Pengajuan cuti | SDM | `hr_leave_requests` | — | Tidak dicetak: Pengajuan cuti: alur persetujuan internal. |
| `ot` | Pengajuan lembur | SDM | `hr_overtime` | — | Tidak dicetak: Pengajuan lembur: alur persetujuan internal. |
| `pay` | Penggajian | SDM | `hr_payroll_runs` | — | Tidak dicetak: Proses penggajian: rekap internal; cetakannya adalah slip gaji. |
| `slip` | Slip gaji | SDM | `hr_payslips` | — | Ditunda (akan dicetak): Slip gaji: dicetak reportlab di `hr_payroll_pdf.py` (mesin lain); ditulis ulang ke Desainer menjadi butir terakhir urutan cetak (O2-3). (PY-6a (G8-A)) |
| `str` | Setoran kewajiban gaji (BPJS/PPh 21) | SDM | `hr_statutory_remittances` | — | Tidak dicetak: Setoran kewajiban gaji (BPJS/PPh 21): dibuktikan dokumen setor instansi. |
| `emp` | Kode karyawan | SDM | `hr_employees` | — | Tidak dicetak: Kode master/identitas (bukan dokumen kertas). |
| `lin` | Lembar insentif | SDM | `incentive_sheets` | — | Tidak dicetak: Lembar insentif: rekap internal. |
| `sup` | Kode pemasok | Master | `suppliers` | — | Tidak dicetak: Kode master/identitas (bukan dokumen kertas). |
| `mak` | Kode makloon | Master | `makloons` | — | Tidak dicetak: Kode master/identitas (bukan dokumen kertas). |
| `cust` | Kode pelanggan | Master | `customers` | — | Tidak dicetak: Kode master/identitas (bukan dokumen kertas). |
| `krt` | Kiriman retur ke Rancamalang | Penjualan | `return_manifests` | — | Ditunda (akan dicetak): Kiriman retur ke Rancamalang (manifes): daftar roll per retur tampil di layar Kiriman; naskah surat jalan manifes belum dirancang. (belum dijadwalkan) |
| `krp` | Klaim retur ke pemasok/makloon | Penjualan | `return_supplier_claims` | — | Ditunda (akan dicetak): Klaim retur ke pemasok/makloon: rincian baris & ongkir tampil di layar Klaim pemasok; naskah surat klaim ke pemasok/makloon belum dirancang. (belum dijadwalkan) |

## 2. Jenis cetak registri

| Jenis cetak | Nama | Koleksi | Modul (izin lihat) | E-sign | Deret nomor |
|---|---|---|---|---|---|
| `sales_order` | Pesanan Penjualan | `sales_orders` | `order` | ya | `so`, `sos` |
| `quotation` | Penawaran | `sales_orders` | `order` | ya | turunan: Penawaran: tampilan pesanan (`sales_orders`) sebelum konfirmasi. |
| `purchase_order` | Pesanan Pembelian | `purchase_orders` | `purchase_order` | ya | `po` |
| `vendor_bill` | Tagihan Supplier | `vendor_bills` | `vendor_bill` | ya | `vb`, `vbm` |
| `contra_bon` | Tanda Terima Kontrabon | `contra_bons` | `contra_bon` | ya | `cb` |
| `ar_receipt` | Kwitansi Penerimaan | `ar_receipts` | `ar_receipt` | ya | `ar` |
| `sales_return` | Nota Retur Jual | `sales_returns` | `sales_return` | ya | `sret` |
| `purchase_return` | Nota Retur Beli | `purchase_returns` | `purchase_return` | ya | `pret`, `dn_retur_beli` |
| `interco_return` | Nota Retur / Kredit Antar-PT | `interco_returns` | `interco` | ya | `icr` |
| `makloon_spk` | SPK Makloon | `makloon_orders` | `makloon_order` | ya | `mko` |
| `makloon_sj` | Surat Jalan Kirim Bahan Makloon | `makloon_shipments` | `makloon_order` | ya | `msj` |
| `special_order` | Pesanan Khusus | `special_orders` | `order` | ya | `sord` |
| `transfer` | Surat Jalan Transfer | `warehouse_transfers` | `transfer` | tidak | `trf` |
| `cycle_count` | Stock Opname | `cycle_count_sessions` | `inventory` | tidak | `reg` |
| `picking_list` | Surat Pengambilan Barang | `sales_orders` | `wms` | tidak | turunan: Surat Pengambilan Barang: turunan pesanan. |
| `delivery_note` | Rekap Pengiriman | `sales_orders` | `order` | tidak | turunan: Rekap Pengiriman: turunan pesanan (G1-E). |
| `shipment` | Surat Jalan | `shipments` | `wms` | ya | `sj` |
| `surat_jalan_siap` | Surat Jalan (disiapkan) (memakai templat `shipment`) | `perjalanan_kirim` | `logistics` | tidak | turunan: Surat Jalan yang dicetak sebelum truknya berangkat: turunan pengiriman, nomornya dipakai surat jalan yang berlaku kemudian. |
| `manual_issue` | Surat Jalan Barang Keluar Manual (memakai templat `shipment`) | `manual_issues` | `inventory` | ya | `bkl` |
| `delivery_manifest` | Manifest Kendaraan | `logistics_deliveries` | `logistics` | ya | `lg` |
| `trip_recap` | Surat Rekap Perjalanan | `perjalanan_kirim` | `logistics` | ya | `jln` |
| `put_away` | Daftar Put-Away | `purchase_orders` | `wms` | tidak | turunan: Daftar Put-Away: turunan PO. |
| `md_sample_work_order` | Surat Perintah Kerja Sampel R&D | `md_samples` | `rnd` | tidak | `smp` |
| `po_receipt` | Bukti Terima per PO | `purchase_orders` | `wms` | ya | turunan: Bukti Terima per PO: turunan PO. |
| `goods_receipt` | Bukti Kedatangan Barang (GRN) | `goods_receipts` | `wms` | ya | `grn` |
| `purchase_requisition` | Permintaan Pembelian | `purchase_requisitions` | `purchase_order` | ya | `pr` |
| `invoice` | Faktur Komersial | `sales_orders` | `order` | ya | `inv` |
| `tax_invoice` | Faktur Pajak | `tax_invoices` | `tax_invoice` | ya | `fkt` |
| `rfq` | Permintaan Penawaran (RFQ) | `rfqs` | `purchase_order` | ya | `rfq` |
| `landed_cost` | Voucher Biaya Masuk | `landed_cost_vouchers` | `purchase_order` | ya | `lcv` |
| `credit_note` | Nota Kredit / Debit Penjualan | `credit_notes` | `sales_return` | ya | `cn`, `dn`, `cn_retur` |
| `penalty` | Nota Denda Keterlambatan | `penalties` | `penalty` | ya | `denda` |
| `journal_entry` | Voucher Jurnal | `journal_entries` | `accounting` | tidak | `je` |
| `fund_transfer` | Bukti Pindah Dana | `fund_transfers` | `cash` | tidak | `pdn` |
| `cash_voucher_out` | Bukti Kas Keluar (BKK) | `cash_vouchers` | `cash_voucher` | tidak | `bkk` |
| `cash_voucher_in` | Bukti Kas Masuk (BKM) | `cash_vouchers` | `cash_voucher` | tidak | `bkm` |
| `payment_plan` | Rencana Pembayaran | `payment_plans` | `payment_plan` | ya | `rpb` |
| `inspection_spk` | SPK Inspeksi & QC | `inspections` | `inspection` | ya | `ins` |

## 3. Cetakan di luar Desainer PDF (mesin lain)

| Cetakan | Berkas | Mesin | Nominal | Penjaga nominal | Catatan |
|---|---|---|---|---|---|
| Rekening koran pelanggan | `backend/services/customer_statement_service.py` | desainer-bawaan | `harga_jual`, `piutang` | Tersamar per pembaca (redaktor nominal) | Memakai gaya `__default__` saja; cukup didaftarkan ke registri. Tagihan & pembayaran per pesanan = rantai harga jual (M36 d): tersamar per pembaca (`statement_html(viewer=…)`). |
| Rekening koran gabungan pelanggan & rekening koran pemasok | `backend/services/party_statement_service.py` | desainer-bawaan | `harga_jual`, `piutang`, `hutang` | Tersamar per pembaca (redaktor nominal) | G5-A (Kartu Bagian 2): gaya `__default__`. Pelanggan = rantai harga jual × piutang (M36 d), pemasok = hutang; tersamar per pembaca (`html(st, jenis, viewer=…)`). |
| Jejak dokumen | `backend/services/trace_print_service.py` | desainer-bawaan | `harga_jual`, `harga_pokok`, `harga_beli`, `piutang`, `hutang`, `komisi_gaji`, `laporan_keuangan`, `kas_bank` | Tersamar per pembaca (redaktor nominal) | Memakai `__default__`; cukup didaftarkan. Nominal per simpul menurut jenis dokumennya (`doc_refs_service.redact_node` → `nominal_registry.JEJAK`/`CETAK`). |
| Slip gaji | `backend/services/hr_payroll_pdf.py` | reportlab | `komisi_gaji` | Kelompok masih rencana — disamarkan saat izinnya lahir (G9-A) | Tata letak di kode; ditulis ulang ke HTML (butir terakhir O2-3). |
| Kalender pemasaran | `backend/routers/marketing.py` | html-sendiri | — | Tanpa nominal | Cetakan sendiri. |
| Kartu warna | `backend/services/color_card_pdf.py` | reportlab | — | Tanpa nominal | Cetakan sendiri. |
| Label RFID | `backend/services/rfid_label_template.py` | zpl | — | Tanpa nominal | Editor label sendiri. |
| Manifest dan rencana trip (layar) | `frontend/src/features/logistics/ManifestPanel.jsx` | window.print | — | Tanpa nominal | Manifest resmi sudah di registri (`delivery_manifest`, G1-E); cetak layar tetap tersedia. |
| Lembar inspeksi | `frontend/src/features/inspections/InspectSheetGrid.jsx` | window.print | — | Tanpa nominal | SPK Inspeksi sudah di registri; lembar isian grid dicetak dari layar. |
| Templat lama `document_templates` | `backend/routers/documents.py` | document_templates | `harga_jual` | Tersamar per pembaca (redaktor nominal) | Mesin kedua (header/footer/kolom/logo, khusus pesanan); pensiun di N3-c (G9-B). Nominal per pembaca (`nominal_registry.CETAK_LAMA`; generate, cetak tersimpan, pratinjau templat & pesanan). |

## 4. Urutan dokumen baru dicetak (keputusan O2-3)

1. Surat Jalan per pengiriman — **sudah** (G1-E, `shipment`).
2. BKK/BKM (`cash`, `pkk`, `pd`, `stl`, `opk`) — ditunda ke paket BK-1 (G5-C).
3. Nota kredit/debit (`cn`, `dn`, `cn_retur`) — **sudah** (G3-D).
4. Nota denda (`denda`) — **sudah** (G3-D).
5. Slip gaji (`slip`) — ditunda (PY-6a, G8-A).

## 5. Cara menjaga daftar ini

Jenis nomor baru di `doc_number_kinds.py` tanpa entri di `KIND_PRINT` atau `NOT_PRINTED` memerahkan `test_G3D_inventaris_penjaga.py`. Pengecualian wajib beralasan; yang `ditunda` wajib menyebut paket. Setelah mengubah data, bangkitkan ulang berkas ini: `python -c "from services import doc_print_inventory as d; open('../docs/dokumen/INVENTARIS_JENIS_DOKUMEN.md','w').write(d.render_markdown())"` dari folder `backend/`.
