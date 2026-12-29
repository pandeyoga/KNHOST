# Pencocokan 56 permintaan Oktober dengan aplikasi sekarang

29 Desember 2026, dibaca di `98bc12a5`. Yang dibaca kodenya, bukan status di tracker lama. Status di `BACKLOG.json` dan `TRACKER.md` tidak diubah:
memutuskan "terverifikasi" tetap hak peninjau.

**Sesudah daftar ini ditulis** (29 Des, belum ditinjau): batas mutu toko (LN-012; greige masih menunggu jawaban pemilik), batas retur sejak diterima
(LN-083), lembar inspeksi (LN-051), "Ditagih" dan retur di Pusat Export (LN-111), serta jumlah per satuan di Rapor Sales (LN-112) sudah dikerjakan.
Baris di bawah tetap keadaan saat dibaca.

## Ringkasan

| Putusan | Jumlah | Butir |
|---|---|---|
| Terpenuhi | 24 | LN-001, 002, 003, 010, 011, 013, 014, 020, 021, 022, 024, 030, 034, 042, 050, 052, 061, 062, 090, 091, 092, 100, 101, 113 |
| Sebagian | 28 | LN-012, 015, 023, 031, 032, 033, 040, 041, 043, 051, 060, 080, 081, 082, 083, 093, 102, 110, 111, 112, 120, 121, 122, 130, 131, 140, 141, 143 |
| Belum | 1 | LN-142 (uji bersama pemilik) |
| Tidak berlaku lagi | 0 utuh | Sebagian isinya diganti keputusan yang lebih baru, lihat bagian 3 |
| Dilewati | 3 | LN-070, 071, 072: alur Transit, sedang dibuktikan terpisah |

* **Daftar ini bisa ditutup** sesudah delapan pekerjaan di bagian 1 masuk daftar kerja. Kekurangan yang lain sudah termuat di paket yang menunggu.
* **Yang paling terasa:**
  * Batas mutu terendah sebuah toko belum dipakai saat pesanan dibuat. Dicoba: toko minimum A tetap mendapat roll B (LN-012).
  * Di Pusat Export, kolom "Ditagih" selalu nol. Di data contoh 44 pesanan terkirim senilai Rp859 juta tertulis ditagih Rp0 (LN-111).
  * 121 dari 265 jenis data belum bisa diunduh dari Pusat Export, 89 di antaranya sudah berisi (LN-110).

## 1. Pekerjaan baru: belum termuat di mana pun

Taksiran jam kerja agen, termasuk uji dan tinjauannya. Dasarnya pekerjaan sejenis yang waktunya tercatat hari ini (layar jujur 15 menit, C6 36 menit, aturan gudang 49 menit).

| No | Pekerjaan | Dari | Jam | Yang merasakan | Yang ditunggu |
|---|---|---|---|---|---|
| 1 | Kain mentah (greige) tidak bisa dipesankan untuk toko. Sales sudah ditolak, Admin Sales masih bisa | LN-012 | 0,5 | Admin Sales, Gudang | **Jawaban pemilik:** dilarang untuk semua orang? K-74 menyebut pengeluaran greige untuk pelanggan |
| 2 | Pratinjau peran bisa memilih PT, gudang, dan lini. Sekarang hanya menunya | LN-015 | 1 | Admin | - |
| 3 | Lembar inspeksi (layar dan cetakan) memuat barang, kode, warna KN dan warna pemasok tiap roll, jumlah stoknya, dan nama pelanggan. Sekarang hanya nomor roll; barangnya ditulis satu kali dari roll pertama | LN-051 | 1 | Operator QC, MD Quality | - |
| 4 | Pusat Export: 121 jenis data didaftarkan atau diberi alasan, dan ada pemeriksa supaya jenis data baru tidak terlewat lagi | LN-110 | 2 sampai 3 | Finance, Manajer, SDM | - |
| 5 | Rapor Sales memuat jumlah barang per satuan | LN-112 | 0,5 | Manajer Penjualan | Dikerjakan bersama PP-67 |
| 6 | Mesin absen: setiap ketukan disimpan apa adanya beserta jam diterimanya, dan mesin mengirim langsung tanpa komputer penghubung | LN-130, 131 | 2 sampai 3 | SDM, karyawan | Model mesinnya (HW-02) |
| 7 | Skrip pembetulan data dicoba di salinan data nyata, lalu dicoba dipulihkan | LN-141 | 1 sampai 2 | Finance, Gudang | Cadangan data dari pemilik (C02 sudah mengizinkan) |
| 8 | Lembar uji bersama per peran, dijalankan pemilik dan staf | LN-142 | 1 sampai 2 menyiapkannya | Semua | Waktu pemilik dan staf, sesudah paket-paket di bagian 2 |

Jumlahnya **9 sampai 13 jam**, di luar waktu orang untuk menguji.

## 2. Sudah termuat di pekerjaan yang menunggu

Tidak dihitung sebagai pekerjaan baru. Besarnya sudah ada di rancangan atau di `docs/audit/pintu-2026-12-27/PAKET_PERBAIKAN.md`. Nomor PG = temuan audit.

| Termuat di | Besarnya | Butir | Yang merasakan |
|---|---|---|---|
| Barang masuk (PP-04, PP-38, sebagian PP-20) | 22 sampai 31 jam menurut rancangannya | LN-040, 041, 082 | Petugas Transit, MD Quality, Pembelian |
| Stok satu layar (bagian PP-52) | Menunggu pemilik | LN-102 | Sales, Gudang, MD |
| PP-16 Retur ke pemasok | besar | LN-093 | Finance, MD |
| PP-20 Nomor, label, dan tag | sedang | LN-082 | Gudang |
| PP-24 dan PP-59 Dokumen, retur pelanggan | sedang | LN-083, 112 | Sales, toko |
| PP-30 PO yang berubah | sedang | LN-023 | Finance, Pembelian |
| PP-32, PP-33, PP-76 Pesanan khusus | besar, sedang, kecil | LN-031, 032, 033, 143 | Sales, MD, Designer |
| PP-36 Potong sample | sedang | LN-060 | Admin Cutting |
| PP-37 Roll dibagi dengan satu saringan | sedang | LN-012 | Sales, toko |
| PP-39 Makloon | besar | LN-043, 143 | MD, Finance |
| PP-40 Retur pelanggan | sedang | LN-080, 081, 093 | Gudang, Sales |
| PP-50 Absen melewati tengah malam | sedang | LN-131 | SDM |
| PP-65 dan PP-71 RFID, printer, gerbang | sedang, besar | LN-120, 121, 122 | Gudang |
| PP-67 Satu nama angka | besar | LN-111, 112 | Finance, Manajer |

## 3. Bagian yang diganti keputusan pemilik

Tidak ada butir yang gugur utuh. Bagian ini tidak dikejar lagi:

| Butir | Dulu diminta | Sekarang | Dasar |
|---|---|---|---|
| LN-012 | Sales tidak pernah melihat grade | Ditentukan izin tiap peran | `backend/services/field_visibility.py:80` |
| LN-021, 090 | Pengganti dan selisih dihitung dalam yard | Roll utuh, jumlah roll sama, selisih panjangnya ditagih atau dikembalikan (dikerjakan di PP-37) | C04 |
| LN-032, 033 | Uji wajib yang belum ACC menghentikan rilis | Diperingatkan dan minta alasan | Pemilik 4 Okt, `backend/services/rnd_required_tests.py:1` |
| LN-041 | Pemeriksaan MD Quality lewat SPK | Putusan per roll, tanpa SPK di rancangan Barang masuk | A22 |
| LN-042 | Cetak ulang label memakai tag yang sama | Label baru memakai tag baru, tag lama berlaku sampai label barunya keluar | Pemilik 23 Des, `backend/services/rfid_print_ulang.py:8` |
| LN-083 | Yang lewat batas perlu pengecualian | Tetap bisa diajukan, hanya diberi tanda; batasnya dihitung sejak toko menerima | C11, C43 |
| LN-093 | Tiga cara memulai retur ke pemasok | Satu jalan: Retur ke Supplier | A21 |
| LN-100 | Aturan barang per rak | Diatur per gudang juga, bawaannya semua barang | W4, W6 |

## 4. Satu per satu

| Butir | Permintaan | Putusan | Di mana, atau apa yang kurang |
|---|---|---|---|
| LN-001 | Catatan keadaan awal | Terpenuhi | `evidence/L00/report.md`. Sudah dilampaui audit seluruh aplikasi, `docs/audit/pintu-2026-12-27/README.md` |
| LN-002 | Kontrak dan keputusan | Terpenuhi | `docs/blueprint/01_KEPUTUSAN.md:34` dan `docs/audit/pintu-2026-12-27/KEPUTUSAN_PEMILIK.md` |
| LN-003 | Data uji dan cek data | Terpenuhi | `backend/tests_mem/pembantu_alur.py:36`, `scripts/dev_restore_demo.sh`, dan skrip `scripts/cek_data_*.py` yang hanya membaca |
| LN-010 | Editor hak akses empat tingkat | Terpenuhi | Pengaturan, Peran: `frontend/src/features/settings/entities/RoleEditorDrawer.jsx:360` (modul dan aktivitas), `:369` (menu dan tab) |
| LN-011 | Tahap, jenis kain, warna pemasok | Terpenuhi | Katalog: `frontend/src/features/catalog/CatalogFilters.jsx:11`. Warna pemasok: `frontend/src/features/purchasing/supplier-items/SupplierItemFormModal.jsx:26`. Dinonaktifkan, tidak dihapus: `backend/routers/products.py:413`. Mengisi datanya tetap tugas MD |
| LN-012 | Grade, batas mutu toko, bahan yang dijual | Sebagian | Batas mutu terendah toko hanya dipakai saat Ganti roll, bukan saat pesanan dibuat (`backend/services/alokasi_pesanan.py:135`, PG-001), dan Admin Sales masih bisa memesankan greige (`backend/services/product_exclusivity.py:92`). Keduanya dicoba. Master grade dan penjualan PFD/PFP sudah ada |
| LN-013 | Sumber restock dan PT pembeli | Terpenuhi | `frontend/src/features/catalog/RestockSourcePanel.jsx:57` (jalur lain boleh dengan alasan), `frontend/src/features/admin/po/POBuyerEntitySwitch.jsx:17` |
| LN-014 | Lot pemasok dan lot KN | Terpenuhi | Rincian lot: `frontend/src/features/inventory/lots/LotDetailPanel.jsx:166`, `backend/services/lot_service.py:50`. LAK menyusul di Barang masuk |
| LN-015 | Rincian editor peran | Sebagian | Pratinjaunya belum bisa memilih PT, gudang, dan lini (`frontend/src/features/settings/entities/useRolePreview.js:15`), dan pemakaian di tablet belum pernah dicoba |
| LN-020 | Stok untuk sales, Keep dan Pending | Terpenuhi | `frontend/src/components/SalesStockSummary.jsx:10`, `frontend/src/features/sales_admin/KeepPendingPanel.jsx:37`, `backend/services/keep_pending.py:1` |
| LN-021 | Pilih dan ganti roll | Terpenuhi | `frontend/src/features/orders/ReallocateRollsModal.jsx:20`, genapkan roll `backend/services/roll_service.py:3585` |
| LN-022 | Pengajuan harga khusus ulang | Terpenuhi | Yang lama digantikan: `backend/routers/so_approvals.py:250`. Yang sudah diajukan tidak bisa diubah: `backend/routers/price_approvals.py:304` |
| LN-023 | Piutang, hutang, revisi PO | Sebagian | PO yang diturunkan sesudah ditagih tidak menilai lagi tagihannya (PG-815). Piutang dan "belum dikirim" sudah terpisah: `frontend/src/features/finance/ARAgingDetail.jsx:121` |
| LN-024 | Bayar antar-PT per transaksi | Terpenuhi | Jadwal Bayar: `frontend/src/features/finance/interco/IntercoPaymentSchedule.jsx:47`. Saling hapus mati sebagai bawaan: `backend/config_catalog_interco.py:131` |
| LN-030 | Pesanan khusus banyak barang, HOLD | Terpenuhi | `backend/services/special_order_items.py:1`, melepas HOLD hanya PIC: `backend/routers/design_studio.py:61` |
| LN-031 | Cetak kertas per ronde, ACC | Sebagian | ACC labdip dari pelanggan dianggap ACC untuk barang lain yang masih digambar (`backend/services/special_order_phase2.py:151`, PG-786). Cetak kertas sudah: `frontend/src/features/rnd/design/RoundPaperCheck.jsx:1` |
| LN-032 | Uji per lini, proofing berulang | Sebagian | Motif berganti versi, proofing yang berjalan tetap memakai versi lama tanpa tanda (`backend/services/design_studio_service.py:673`), dan suratnya bisa memuat gambar lama (`backend/services/pdf_resolvers.py:149`) |
| LN-033 | Jalur pemasok atau makloon | Sebagian | Harga pesanan khusus satu barang bisa dikunci sebelum barangnya lahir (PG-127). Memilih jalur sudah: `frontend/src/features/sales/SpecialOrderFulfillmentPanel.jsx:187` |
| LN-034 | Uji ulang per pemasok | Terpenuhi | `frontend/src/features/rnd/RevalDecideModal.jsx:28`, `backend/services/rnd_revalidation_service.py:159` dan `:227` |
| LN-040 | Penerimaan dan baca surat jalan per roll | Sebagian | Lewat Terima per PO, jumlah yang salah ketik tidak bisa dikurangi dan bisa hilang bila dicampur pindaian (PG-263, 264). Yang ragu dari foto sudah ditandai: `backend/services/goods_receipt_ocr_service.py:413` |
| LN-041 | MD Quality memilih roll | Sebagian | Roll yang ditolak sesudah SPK-nya tertutup tidak punya jalan kembali ke pemasok (PG-310). Memeriksa sebagian roll sudah: `backend/services/inspection_service.py:231` |
| LN-042 | Potong uji 0,25 yard dan kg | Terpenuhi | `frontend/src/features/inspections/MdqCutBox.jsx:36`, kg wajib ditimbang atau beraturan: `backend/services/mdq_cut_service.py:31` |
| LN-043 | Bahan makloon | Sebagian | Order bisa dibatalkan padahal sebagian hasilnya sudah di gudang, sehingga tidak pernah menjadi stok (`backend/services/makloon_order_service.py:2588`, PG-1021). Kembali dan susut bahan sudah: `frontend/src/features/purchasing/makloon/MakloonReturnMaterial.jsx:19` |
| LN-050 | Minta QC di pesanan, cek acak | Terpenuhi | `frontend/src/features/pos/CheckoutDrawer.jsx:522`, `frontend/src/features/inspections/RandomCheckModal.jsx:10`, `backend/services/qc_pesanan.py:212` |
| LN-051 | Lembar inspeksi seperti kertas | Sebagian | Tanpa kode, warna, jumlah stok, dan nama pelanggan: `frontend/src/features/inspections/InspectSheetGrid.jsx:174`. Letak cacat lebih dari 150 yard sudah tampil dan tercetak |
| LN-052 | Kode cacat dan grade | Terpenuhi | Diisi orang, aturannya tersimpan bersama hasilnya: `backend/services/qc_inspection_service.py:66`. Hitungan otomatis menunggu contoh resmi |
| LN-060 | Standar, hanger, katalog | Sebagian | Batas 5 yard hanya diperiksa saat pesanan dibuat; saat memotong bisa lebih panjang (`backend/services/sample_sale_service.py:484`, PG-921). Katalog 5 dari 9 warna = 7 yard sudah dicoba dan benar |
| LN-061 | Potong lintas lokasi dan PT | Terpenuhi | `frontend/src/features/samples/CuttingDesk.jsx:71`, `frontend/src/features/samples/CuttingLocations.jsx:11`, `backend/services/cutting_service.py:13` |
| LN-062 | Ecer berbayar | Terpenuhi | `frontend/src/features/pos/SampleLineFields.jsx:74`, memotong: `frontend/src/features/wms/CuttingOpsView.jsx:50` |
| LN-070 sampai 072 | Alur Transit | Dilewati | Dibuktikan terpisah, `docs/kartu/ALUR-KIRIM.md` |
| LN-080 | Form dan menu retur | Sebagian | Barang yang suratnya terbit tetapi belum diterima toko masih bisa diretur (`backend/services/return_rolls_service.py:81`, PG-1447). Form dan menu tunggalnya sudah: `frontend/src/features/sales/retur/AjukanRetur.jsx:3`, `frontend/src/config/hubTabs.js:129` |
| LN-081 | Perjalanan retur terpisah dari uang | Sebagian | Retur yang dikirim sendiri oleh toko tidak tampil di gudang (`backend/services/return_operator_view.py:93`, PG-1053). Linimasanya sudah: `frontend/src/features/sales/ReturnTimelinePanel.jsx:112` |
| LN-082 | Nomor roll retur dan potongan | Sebagian | Roll yang kembali sebagian mendapat nomor baru, tetapi orangnya tidak diberi tahu dan labelnya tetap lama (`backend/services/return_intake_service.py:214`, PG-1052). Larangan kirim ulang ke toko asal sudah: `backend/services/return_identity_service.py:27` |
| LN-083 | Batas hari retur | Sebagian | Masih dihitung sejak surat jalan, belum sejak toko menerima (`backend/services/return_policy_service.py:311`, dicoba). Harinya sudah bisa diatur: `backend/config_catalog_ops.py:1203` |
| LN-090 | Tukar barang sampai toko | Terpenuhi | `frontend/src/features/sales/ReturnReplacementPanel.jsx:18`; grade, QC, dan harga asalnya ikut: `backend/services/return_replacement_service.py:287` |
| LN-091 | Refund, saldo, nilai barang | Terpenuhi | `frontend/src/features/sales/ReturnSettleModal.jsx:97`, rugi turun mutu dicatat terpisah: `frontend/src/features/sales/ReturnGradeLossPanel.jsx:11` |
| LN-092 | Cutloss dan diskon | Terpenuhi | `backend/services/return_cutloss_split_service.py:1`, diskon tanpa barang kembali: `backend/services/return_exception_service.py:15` |
| LN-093 | Sukacita ke CST ke pemasok | Sebagian | Lewat klaim, barang dari PT lain bisa langsung diretur ke pemasok luar (`backend/services/return_supplier_claim_service.py:78`, PG-215), dan yang sudah turun mutu meninggalkan selisih (`backend/services/interco_return_service.py:899`, PG-1054). Jalan resminya sudah: `frontend/src/features/sales/ReturnDispositionPanel.jsx:132` |
| LN-100 | Alamat rak dan penempatan | Terpenuhi | Lokasi Rak: `frontend/src/features/wms/location/SusunanGudang.jsx:59`, penolakan beralasan: `backend/services/placement_rules.py:288` |
| LN-101 | Opname per roll | Terpenuhi | `frontend/src/features/inventory/RollCountPanel.jsx:33`, `frontend/src/features/inventory/RollReconcileTable.jsx:32`, `backend/routers/cycle_count.py:375` |
| LN-102 | Dasbor stok dan antrean meja | Sebagian | "Tersedia" di Lokasi Rak dihitung dengan rumus sendiri (`backend/services/location_stock_tree.py:30`, PG-341). Antrean yang membuka dokumennya sudah: `frontend/src/features/desks/meja/DaftarAntrean.jsx:27` |
| LN-110 | Semua data bisa diunduh | Sebagian | 121 dari 265 jenis data belum terdaftar, antara lain uang muka, mutasi bank, anggaran, dan insentif. Layarnya jujur menyebutnya: `frontend/src/features/export/CoveragePanel.jsx:19` |
| LN-111 | Gabungan data penjualan dan uang | Sebagian | "Ditagih" selalu nol karena membaca daftar faktur lama yang tidak pernah diisi (`backend/services/export_registry_more.py:63`, PG-1244), dan retur selalu nol (31 retur contoh, tidak satu pun terbaca, PG-463) |
| LN-112 | Rapor Designer dan Sales | Sebagian | Rapor Sales tanpa jumlah barang, returnya nol, dan menghitung pesanan batal (`backend/services/export_registry_more.py:91`, PG-463, 1245). Rapor Designer lengkap: `:108` |
| LN-113 | Unduhan mengikuti hak | Terpenuhi | Diperiksa lagi saat mengunduh: `backend/routers/export_center.py:305`. Rumus tidak ikut jalan: `backend/services/export_engine.py:745` |
| LN-120 | Tiga alat, satu kontrak | Sebagian | Ketiga alat sudah punya sambungannya sendiri (`middleware/README.md`), tetapi rangkaiannya belum dibuktikan dengan alat asli dari ujung ke ujung |
| LN-121 | Gerbang dan alat pindai | Sebagian | Gerbang belum bisa membedakan dua truk dan sinyal lemah; uji lapangan dan setelannya masih terbuka di `docs/rfid/KEPUTUSAN_GATE_RFID.md:117` |
| LN-122 | Printer label RFID | Sebagian | Hasil per label dan cetak ulang yang aman sudah ada (`backend/routers/rfid_printers.py`), tetapi di catatan uji alat penulisan chipnya belum terbukti: `docs/rfid/LAB_CP30EN_LOKAL.md:18` |
| LN-130 | Mesin absen langsung | Sebagian | Mesin sudah bisa mengirim dengan kuncinya (`backend/routers/hr_attendance.py:597`), tetapi lewat aplikasi penghubung, dan ketukan aslinya tidak disimpan |
| LN-131 | Hitungan hadir dan koreksi | Sebagian | Hanya jam paling awal dan akhir yang disimpan (`backend/services/hr_attendance_service.py:191`), dan absen melewati tengah malam menunggu PP-50 |
| LN-140 | Rantai utuh dari pesanan sampai uang | Sebagian | Sudah ditelusuri di audit gelombang E: dari 538 catatan masih ada 28 buntu dan 28 selisih (`docs/audit/pintu-2026-12-27/STATUS.md`). Dijalankan sekali lagi sesudah paketnya selesai |
| LN-141 | Migrasi data lama | Sebagian | Skrip cek dan pembetulannya ada di `scripts/`, tetapi belum pernah dicoba di salinan data nyata |
| LN-142 | Uji bersama pemilik | Belum | Belum ada uji yang dijalankan pemilik dan staf untuk rilis ini |
| LN-143 | Pesanan khusus sampai dikirim dan dibayar | Sebagian | Tiap potongan jalannya sudah diuji, rangkaian utuhnya belum. Menunggu PP-32, PP-33, dan PP-39 |

## 5. Cara memeriksanya, dan batasnya

* Lima hal dicoba di aplikasi tiruan: pesanan greige dan PFD, batas mutu toko, batas hari retur, isi katalog sample, dan cakupan Pusat Export di data contoh.
* Yang lain dibaca kodenya. Temuan ber-PG dibuktikan pada audit 27 Desember; kode penyebabnya dilihat lagi hari ini kecuali PG-264 dan 310.
* "Terpenuhi" berarti permintaan Oktober-nya ada di aplikasi. Temuan lain di layar yang sama tetap dikerjakan di paketnya.
* Tidak ada uji dengan alat RFID, printer, atau mesin absen asli.
