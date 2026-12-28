# PP-02: bukti per alamat

Diperiksa 27 Des 2026 pada `7a2f996a`. Dari 117 alamat simpan tanpa pemakai: **76 ditutup, 41 dibiarkan dan ditandai**. Ikut ditutup di luar daftar itu: `POST /api/gl/sync`
(tombol Sinkronkan, PG-574) dan 6 alamat baca yang hanya melayani jalan yang ditutup.

## Cara memeriksanya

Tiap alamat dicari di semua berkas repo (metode dan bentuk alamatnya, termasuk alamat yang dirangkai), bukan hanya di layar:

| Yang diperiksa | Tempatnya | Hasil |
| --- | --- | --- |
| Layar komputer dan HP | `frontend/src` seluruhnya (layar HP satu kode dengan layar komputer) | tidak ada yang memanggil; 16 fungsi sisa yang tidak dipanggil ikut dihapus |
| Aplikasi yang tersimpan di HP | riwayat git layar sejak 30 Nov, `frontend/public/sw.js`, `offlineQueue.js` | halaman selalu diambil dari server dulu, jadi hanya tab yang belum dimuat ulang yang masih memakai layar lama. Enam alamat dipakai layar sampai 24 Des. Kiriman yang tertinggal di antrean HP dijawab 410 dan tampil sebagai "Perlu diperbaiki" beserta kalimatnya, isinya tidak hilang |
| Alat pindai C72, printer, pembaca U300 | `middleware/` (aplikasi C72, penghubung printer, agen U300), `docs/rfid`, patch integrasi U300 | hanya memakai alamat pendaftaran, tugas alat, printer, dan `rfid/v2`; yang tertulis di kontraknya tidak ditutup |
| Penjadwal dan proses awal | `services/scheduler_service.py`, `bootstrap.py` | memanggil fungsi layanan langsung, tidak lewat alamat |
| Pemberitahuan dari luar (webhook) | seluruh `backend/routers` | aplikasi ini tidak punya penerima webhook |
| Skrip, data contoh, POC, uji | `scripts/`, `backend/scripts/`, `backend/*_poc.py`, `backend/tests*`, `tests/` | dipindah ke pintunya; kolom "Uji/skrip" = jumlah berkas yang dipindah atau diarahkan |
| Dokumen operasional dan pelatihan | `docs/operasional`, `docs/pelatihan`, `docs/uat` | menyebut tombol, bukan alamat; satu skrip pelatihan (templat dokumen) dipindah |
| Unduhan | alamat ekspor dan cetak | tidak ada unduhan yang memakai alamat simpan ini |

Yang tidak bisa dibuktikan dari repo: orang yang memanggil server langsung dengan alat sendiri. Karena itu tiap panggilan ke alamat yang ditutup ditulis di log server
("alamat ditutup dipanggil"); lihat log itu seminggu sesudah pemasangan.

## Ditutup (76 + 7)

| Alamat | Layar memanggil? | Uji/skrip | Penggantinya (isi jawaban 410) |
| --- | --- | --- | --- |
| `DELETE /api/approval-rules/{rule_id}` | tidak | 1 | Siapa menyetujui apa sekarang diatur di layar Aturan Persetujuan. |
| `DELETE /api/customers/{customer_id}/addresses/{address_id}` | tidak | 1 | Alamat yang tidak dipakai lagi diarsipkan lewat tombol Arsipkan di alamat pelanggannya. |
| `DELETE /api/design-gallery/{gallery_id}` | tidak; sisa fungsi di `rndApi` tidak dipanggil | 2 | Desain yang tidak dipakai lagi diarsipkan lewat tombol Arsipkan di halaman desainnya. |
| `DELETE /api/design-gallery/{gallery_id}/colorways/{cw_id}` | tidak; sisa fungsi di `rndApi` tidak dipanggil | 0 | Varian warna sekarang diunggah sebagai berkas di halaman desain, bagian Berkas. |
| `DELETE /api/design-gallery/{gallery_id}/rating` | tidak; sisa fungsi di `rndApi` tidak dipanggil | 1 | Nilai desain sekarang diberikan sekali saat menyetujui di halaman desainnya. |
| `DELETE /api/document-templates/{template_id}` | tidak | 1 | Kop dan tata letak dokumen sekarang diatur di layar Template Dokumen. |
| `DELETE /api/entities/{entity_id}` | tidak | 5 | PT diarsipkan lewat tombol Arsipkan di layar Perusahaan (PT). |
| `DELETE /api/payment-terms/{term_id}` | tidak | 4 | Syarat pembayaran sekarang diatur di layar Master per PT. |
| `DELETE /api/special-orders/{order_id}` | tidak | 2 | Pesanan khusus tidak diubah atau dihapus lewat cara ini. Barang yang batal dibatalkan di rincian pesanan khususnya. |
| `DELETE /api/uoms/{uom_id}` | tidak | 2 | Satuan yang sudah dibuat tidak dihapus lewat cara ini. Yang salah dibetulkan di layar Satuan & Konversi. |
| `PATCH /api/approval-rules/{rule_id}` | tidak | 2 | Siapa menyetujui apa sekarang diatur di layar Aturan Persetujuan. |
| `PATCH /api/customer-prices/{price_id}` | tidak | 2 | Harga baru selalu dicatat sebagai baris baru di layar Harga per Pelanggan. |
| `PATCH /api/document-templates/{template_id}` | tidak | 2 | Kop dan tata letak dokumen sekarang diatur di layar Template Dokumen. |
| `PATCH /api/expense-categories/{code}` | tidak | 3 | Kategori biaya sekarang diatur di layar Kategori Beban. |
| `PATCH /api/payment-terms/{term_id}` | tidak | 3 | Syarat pembayaran sekarang diatur di layar Master per PT. |
| `PATCH /api/pricelist/{price_id}` | tidak | 1 | Harga baru selalu dicatat sebagai baris baru lewat Atur harga di layar Harga per PT. |
| `PATCH /api/sales-orders/{order_id}` | tidak | 5 | Perubahan pesanan sekarang diajukan lewat tombol Ubah pesanan di rincian pesanannya. |
| `PATCH /api/special-orders/{order_id}` | tidak | 4 | Pesanan khusus tidak diubah atau dihapus lewat cara ini. Barang yang batal dibatalkan di rincian pesanan khususnya. |
| `POST /api/ai/analyze-change` | tidak | 1 | Pertanyaan tentang data diajukan lewat Tanya KN. |
| `POST /api/ai/query` | tidak | 5 | Pertanyaan tentang data diajukan lewat Tanya KN. |
| `POST /api/ai/snapshots/run` | tidak | 1 | Posisi harian dibuat sendiri tiap malam; untuk membuatnya sekarang, jalankan dari layar Pengingat Otomatis. |
| `POST /api/amendments` | sampai 24 Des 2026, sekarang tidak | 10 | Perubahan pesanan sekarang diajukan lewat tombol Ubah pesanan di rincian pesanannya. |
| `POST /api/amendments/preview` | sampai 24 Des 2026, sekarang tidak | 6 | Perubahan pesanan sekarang diajukan lewat tombol Ubah pesanan di rincian pesanannya. |
| `POST /api/approval-rules` | tidak | 3 | Siapa menyetujui apa sekarang diatur di layar Aturan Persetujuan. |
| `POST /api/ar-receipts/{receipt_id}/repost` | tidak | 2 | Jurnal yang gagal terbit diulang di layar Posting Gagal. |
| `POST /api/cash-transactions/{txn_id}/reconcile` | tidak | 3 | Mutasi bank dicocokkan di layar Rekonsiliasi Bank. |
| `POST /api/design-gallery/{gallery_id}/approve` | tidak; sisa fungsi di `rndApi` tidak dipanggil | 2 | Desain sekarang diajukan, dinilai, dan dibuat versi barunya dari halaman desainnya: Ajukan, Minta revisi, Setujui, atau Buat versi baru. |
| `POST /api/design-gallery/{gallery_id}/colorways` | tidak; sisa fungsi di `rndApi` tidak dipanggil | 1 | Varian warna sekarang diunggah sebagai berkas di halaman desain, bagian Berkas. |
| `POST /api/design-gallery/{gallery_id}/files` | tidak; sisa fungsi di `rndApi` tidak dipanggil | 1 | Berkas desain diunggah per jenisnya di halaman desain, bagian Berkas. |
| `POST /api/design-gallery/{gallery_id}/rating` | tidak; sisa fungsi di `rndApi` tidak dipanggil | 1 | Nilai desain sekarang diberikan sekali saat menyetujui di halaman desainnya. |
| `POST /api/design-gallery/{gallery_id}/reject` | tidak | 1 | Desain sekarang diajukan, dinilai, dan dibuat versi barunya dari halaman desainnya: Ajukan, Minta revisi, Setujui, atau Buat versi baru. |
| `POST /api/design-gallery/{gallery_id}/submit` | tidak | 3 | Desain sekarang diajukan, dinilai, dan dibuat versi barunya dari halaman desainnya: Ajukan, Minta revisi, Setujui, atau Buat versi baru. |
| `POST /api/design-gallery/{gallery_id}/version` | tidak; sisa fungsi di `rndApi` tidak dipanggil | 1 | Desain sekarang diajukan, dinilai, dan dibuat versi barunya dari halaman desainnya: Ajukan, Minta revisi, Setujui, atau Buat versi baru. |
| `POST /api/design-requests/{req_id}/deliver` | tidak; sisa fungsi di `designRequestsApi` tidak dipanggil | 1 | Desain sekarang diajukan, dinilai, dan dibuat versi barunya dari halaman desainnya: Ajukan, Minta revisi, Setujui, atau Buat versi baru. |
| `POST /api/document-templates` | tidak; sisa fungsi di `useAppActions` tidak dipanggil | 1 | Kop dan tata letak dokumen sekarang diatur di layar Template Dokumen. |
| `POST /api/documents/generate` | tidak | 6 | Dokumen pesanan sekarang dicetak dan diunduh dari Pusat Dokumen. |
| `POST /api/enums/products/validate` | tidak | 1 | Data barang sekarang diubah dari kartu barangnya di menu Produk & Harga. |
| `POST /api/expense-bills/{bill_id}/cancel` | tidak | 5 | Tagihan biaya sekarang diajukan, ditolak, dan dibatalkan dari rinciannya di Hutang, bagian Tagihan. |
| `POST /api/expense-bills/{bill_id}/reject` | tidak | 3 | Tagihan biaya sekarang diajukan, ditolak, dan dibatalkan dari rinciannya di Hutang, bagian Tagihan. |
| `POST /api/expense-bills/{bill_id}/submit` | tidak | 33 | Tagihan biaya sekarang diajukan, ditolak, dan dibatalkan dari rinciannya di Hutang, bagian Tagihan. |
| `POST /api/interco/transactions/{interco_id}/receive` | tidak | 3 | Status kirim dan terima antar-PT mengikuti gudang: tekan Buat tugas gudang, lalu gudang menyetujuinya. |
| `POST /api/interco/transactions/{interco_id}/ship` | tidak | 2 | Status kirim dan terima antar-PT mengikuti gudang: tekan Buat tugas gudang, lalu gudang menyetujuinya. |
| `POST /api/onboarding/reset` | tidak | 1 | Daftar pengenalan aplikasi sudah tidak dipakai. |
| `POST /api/onboarding/{task_id}/complete` | tidak | 1 | Daftar pengenalan aplikasi sudah tidak dipakai. |
| `POST /api/payment-terms` | tidak | 3 | Syarat pembayaran sekarang diatur di layar Master per PT. |
| `POST /api/payment-terms/{term_id}/override` | tidak | 2 | Syarat pembayaran sekarang diatur di layar Master per PT. |
| `POST /api/pdf/templates/validate-script` | tidak | 3 | Isian templat diperiksa sendiri saat disimpan di layar Template Dokumen. |
| `POST /api/pos/featured/{product_id}` | sampai 24 Des 2026, sekarang tidak | 1 | Barang yang disorot sekarang diatur di layar Sorotan Etalase. |
| `POST /api/product-templates/detach` | tidak | 1 | Data barang sekarang diubah dari kartu barangnya di menu Produk & Harga. |
| `POST /api/product-templates/resolve-orphans` | tidak | 0 | Data barang sekarang diubah dari kartu barangnya di menu Produk & Harga. |
| `POST /api/product-templates/{template_id}/assign` | tidak | 1 | Data barang sekarang diubah dari kartu barangnya di menu Produk & Harga. |
| `POST /api/products/{product_id}/rename` | tidak | 1 | Data barang sekarang diubah dari kartu barangnya di menu Produk & Harga. |
| `POST /api/purchase-orders/{po_id}/pay` | tidak | 1 | Pembayaran ke pemasok sekarang dicatat dari tagihannya di menu Hutang. |
| `POST /api/sales-orders/{order_id}/confirm` | tidak; sisa fungsi di `workDeskApi` tidak dipanggil | 37 | Pesanan sekarang dilepas lewat tombol Periksa & lepas ke gudang di Meja Admin Sales. |
| `POST /api/sales-orders/{order_id}/override` | sampai 24 Des 2026, sekarang tidak | 20 | Perubahan pesanan sekarang diajukan lewat tombol Ubah pesanan di rincian pesanannya. |
| `POST /api/sales-orders/{order_id}/override-preview` | tidak | 1 | Perubahan pesanan sekarang diajukan lewat tombol Ubah pesanan di rincian pesanannya. |
| `POST /api/sales-orders/{order_id}/simulate-payment` | tidak | 9 | Uang masuk dari pelanggan dicatat lewat Terima pembayaran di menu Piutang. |
| `POST /api/sales-orders/{order_id}/verify` | tidak; sisa fungsi di `workDeskApi` tidak dipanggil | 25 | Pesanan sekarang dilepas lewat tombol Periksa & lepas ke gudang di Meja Admin Sales. |
| `POST /api/sales-returns/{return_id}/inspect/complete` | tidak | 25 | Mutu barang retur sekarang diperiksa di SPK Inspeksi, menu Kualitas. |
| `POST /api/sales-returns/{return_id}/inspect/start` | tidak | 26 | Mutu barang retur sekarang diperiksa di SPK Inspeksi, menu Kualitas. |
| `POST /api/sales-returns/{return_id}/relocate` | tidak | 5 | Barang sekarang dipindahkan lewat Pindah Gudang. |
| `POST /api/transfers/inter-company` | tidak | 9 | Barang antar-PT dijual lewat transaksi di menu Antar-PT, atau diminta sales lewat Permintaan Internal. |
| `POST /api/wilayah/validate` | tidak | 2 | Alamat diperiksa sendiri saat datanya disimpan. |
| `POST /api/wms/tasks` | tidak; sisa fungsi di `useAppActions` tidak dipanggil | 5 | Barang datang tanpa PO dicatat di Barang Masuk Manual. Barang dari PO dicatat di Kedatangan Barang, dan stok lama di rak lewat Pendaftaran awal. |
| `POST /api/wms/tasks/{task_id}/scan` | tidak; sisa fungsi di `useAppActions` tidak dipanggil | 3 | Roll dipindai di layar ambil atau muat tugasnya. |
| `PUT /api/customers/{customer_id}/credit` | tidak | 2 | Plafon dan blokir kredit sekarang diubah lewat pengajuan di bagian Kredit pelanggannya. |
| `PUT /api/design-gallery/{gallery_id}/colorways/{cw_id}` | tidak; sisa fungsi di `rndApi` tidak dipanggil | 0 | Varian warna sekarang diunggah sebagai berkas di halaman desain, bagian Berkas. |
| `PUT /api/hr/payroll/settings` | tidak | 0 | Pengaturannya sekarang diubah di Pusat Pengaturan, supaya tercatat siapa yang mengubah, kapan, dan alasannya. |
| `PUT /api/hr/settings` | tidak | 1 | Pengaturannya sekarang diubah di Pusat Pengaturan, supaya tercatat siapa yang mengubah, kapan, dan alasannya. |
| `PUT /api/lots/settings` | tidak | 4 | Pengaturannya sekarang diubah di Pusat Pengaturan, supaya tercatat siapa yang mengubah, kapan, dan alasannya. |
| `PUT /api/permissions` | tidak; sisa fungsi di `useAppActions` tidak dipanggil | 1 | Hak akses peran sekarang diubah di layar Peran & Hak Akses. |
| `PUT /api/receiving/uom-settings` | tidak | 1 | Pengaturannya sekarang diubah di Pusat Pengaturan, supaya tercatat siapa yang mengubah, kapan, dan alasannya. |
| `PUT /api/settings` | tidak | 24 | Pengaturannya sekarang diubah di Pusat Pengaturan, supaya tercatat siapa yang mengubah, kapan, dan alasannya. |
| `PUT /api/supplier-contracts/policy` | tidak | 3 | Pengaturannya sekarang diubah di Pusat Pengaturan, supaya tercatat siapa yang mengubah, kapan, dan alasannya. |
| `PUT /api/suppliers/{supplier_id}/label-pattern` | tidak | 1 | Pola label sekarang diatur di formulir pemasoknya. |
| `PUT /api/uom-conversions/settings` | tidak | 2 | Pengaturannya sekarang diubah di Pusat Pengaturan, supaya tercatat siapa yang mengubah, kapan, dan alasannya. |
| `GET /api/sales-orders/{order_id}/override-context` (di luar 117) | tidak | | Perubahan pesanan sekarang diajukan lewat tombol Ubah pesanan di rincian pesanannya. |
| `GET /api/purchase-orders/payables/summary` (di luar 117) | tidak | | Umur hutang dilihat di menu Hutang. |
| `POST /api/gl/sync` (di luar 117) | tombol Sinkronkan, dihapus | | Jurnal yang gagal terbit diulang di layar Posting Gagal. |
| `GET /api/documents/{doc_id}/print` (di luar 117) | tidak | | Dokumen pesanan sekarang dicetak dan diunduh dari Pusat Dokumen. |
| `GET /api/documents/preview/{order_id}` (di luar 117) | tidak | | Dokumen pesanan sekarang dicetak dan diunduh dari Pusat Dokumen. |
| `GET /api/marketing/analytics` (di luar 117) | tidak | | Kinerja konten dilihat di menu Marketing & Sosmed. |
| `GET /api/onboarding` (di luar 117) | tidak | | Daftar pengenalan aplikasi sudah tidak dipakai. |

## Tidak ditutup (41)

### Bisa dipanggil dari luar (12)

Tidak boleh ditutup sebelum pemakainya di luar repo ditanya.

| Alamat | Keterangan |
| --- | --- |
| `POST /api/ai/facts/rebuild` | dipanggil skrip pemasangan `backend/scripts/vps_enable_ai.py` |
| `POST /api/ar/balances/rebuild` | alat perbaikan yang ditunjuk `verify_data_integrity.py` |
| `POST /api/bank-reconciliation/import` | impor mutasi bank; bisa dipakai alat unggah di luar repo |
| `POST /api/handheld/registration/{sid}/lines/mark-written` | tertulis di kontrak alat pindai C72 (tulis tag); APK di gudang tidak bisa diperiksa dari repo |
| `POST /api/labels/preview` | pratinjau label untuk printer; jalan percobaan pemasang printer |
| `POST /api/rfid/printers/recover-effects` | pemulihan hasil cetak printer RFID yang jawabannya hilang |
| `POST /api/rfid/v2/ops/crossings/move` | operasi gerbang RFID; keputusan gerbang belum selesai |
| `POST /api/rfid/v2/ops/crossings/release` | operasi gerbang RFID; keputusan gerbang belum selesai |
| `POST /api/rfid/v2/ops/devices/{device_id}/gate-parameters` | ada di kontrak agen pembaca U300 |
| `POST /api/rfid/v2/ops/health/check` | ada di kontrak agen pembaca U300 |
| `PUT /api/rfid/v2/ops/devices/{device_id}/config` | ada di kontrak agen pembaca U300 dan uji lapangannya |
| `PUT /api/rfid/v2/ops/devices/{device_id}/protocol` | ada di kontrak agen pembaca U300 |

### Wilayah paket lain (6)

Hanya ditandai; dikerjakan paket pemilik wilayahnya.

| Alamat | Keterangan |
| --- | --- |
| `POST /api/fulfillment/wizard/{so_id}/create-interco` | layar pemenuhan (PG-226) |
| `POST /api/fulfillment/wizard/{so_id}/create-pr` | layar pemenuhan (PG-226) |
| `POST /api/logistics/surat-jalan/{order_id}/rancang` | PP-03, surat jalan |
| `POST /api/supplier-contracts/resolve` | layar makloon |
| `POST /api/wms/tasks/outbound-from-order/{order_id}` | PP-03 dan pemenuhan (PG-407) |
| `POST /api/wms/tasks/{task_id}/advance` | PP-03, muat (PG-407) |

Ditutup sesudahnya (28 Des 2026, `docs/kartu/PEMENUHAN-1.md`): `POST /api/sales-admin/orders/{order_id}/fulfillment-decision` (PG-042), penggantinya Atur pemenuhan.

### Satu-satunya pintu, tanpa tombol (14)

Pekerjaannya ada dan tidak punya cara lain, tetapi tidak ada tombolnya. Menutupnya membuang kemampuan; jalan yang benar adalah memberi tombol atau pemilik memutuskan tidak perlu.

| Alamat | Keterangan |
| --- | --- |
| `DELETE /api/expense-bills/{bill_id}/attachments/{att_id}` | buang lampiran tagihan biaya yang salah unggah |
| `DELETE /api/sales-returns/{return_id}/attachments/{att_id}` | buang foto bukti retur yang salah unggah |
| `DELETE /api/supplier-prepayments/{ump_id}/attachments/{att_id}` | buang lampiran uang muka pemasok |
| `PATCH /api/expense-bills/{bill_id}` | membetulkan tagihan biaya yang belum diajukan |
| `PATCH /api/fixed-assets/{asset_id}` | membetulkan data aset tetap |
| `PATCH /api/warehouse-sites/{site_id}` | mengganti nama lokasi gudang |
| `POST /api/cash-deposits/{dep_id}/cancel` | membatalkan setoran kas |
| `POST /api/hr/compensation/{row_id}/cancel` | membatalkan perubahan gaji yang salah |
| `POST /api/hr/leave-balances/set` | mengisi saldo cuti awal |
| `POST /api/payment-plans/{plan_id}/void` | membatalkan rencana cicilan |
| `POST /api/sales-returns/{return_id}/qc2/ongkir/{entry_id}/billed` | menandai ongkir retur sudah ditagih |
| `POST /api/supplier-prepayments/{ump_id}/attachments` | lampiran susulan uang muka pemasok |
| `POST /api/suppliers/{supplier_id}/vendor-kind` | mengganti jenis pemasok |
| `POST /api/todo/tasks/{tugas_id}/komentar` | komentar di tugas |

### Layarnya hilang, pemilik memutuskan (4)

Kemampuannya pernah ada di layar desain. Pemilik memutuskan: dikembalikan atau dibuang.

| Alamat | Keterangan |
| --- | --- |
| `DELETE /api/design-gallery/{gallery_id}/files/{file_id}/comments/{comment_id}` | komentar pada ilustrasi |
| `POST /api/design-gallery/{gallery_id}/ai-illustrate` | gambar ilustrasi otomatis |
| `POST /api/design-gallery/{gallery_id}/autotag` | usulan kata kunci otomatis |
| `POST /api/design-gallery/{gallery_id}/files/{file_id}/comments` | komentar pada ilustrasi |

### Hanya dibaca uji (2)

Hanya membaca, tidak menyimpan.

| Alamat | Keterangan |
| --- | --- |
| `POST /api/ai/tools/{tool}` | memanggil alat Tanya KN satu per satu; dipakai uji dan menjadi pengganti `/ai/query` |
| `POST /api/hr/payroll/runs/preview` | hitung gaji tanpa menyimpan; dibaca 10 berkas uji |

### Pembuat data uji (2)

Dibuka lagi supaya uji retur tidak dilonggarkan.

| Alamat | Keterangan |
| --- | --- |
| `POST /api/sales-returns` | layarnya pindah ke pengajuan komplain 24 Des 2026; hampir semua uji retur membuat datanya dari sini. Ditutup bersama PP-40/PP-59 |
| `POST /api/sales-returns-precheck` | pasangan alamat di atas |
