# Temuan uji jalan alur Sales — 17 Des 2026

Daftar ini mengumpulkan semua temuan dari empat sumber:

1. Uji jalan tujuh alur pelatihan Sales (S1–S7, 71/71 langkah lulus). Deck dan skripnya ada di
   `docs/pelatihan/2026-12-17_sales/`.
2. Riset kode untuk bahan deck yang sama.
3. Tangkapan layar pemilik tanggal 17 Des: angka stok terpotong di katalog HP.
4. Catatan lingkungan uji.

**Status: semua butir terbuka.** Belum ada kode aplikasi yang diubah. Daftar ini hanya mencatat.

**Kode yang diuji:**
- Uji di layar dijalankan pada `main` `db0c7fd7` (15 Des 2026).
- `main` sekarang `5cf0cdd4`. Ke-54 commit di antaranya hanya menyentuh Barang BS (BSK) dan greige keluar per yard (GRG).
- Berkas yang ditunjuk temuan tidak berubah, kecuali bagian BSK/GRG di `permissions_config.py`, `access_modules.py`,
  `customer_order_guard.py`, dan `routers/sales_orders*.py`. Bagian itu tidak menyentuh temuan di sini.
- Jadi semua butir masih berlaku di `5cf0cdd4` menurut kode. Uji ulang di layar baru dilakukan untuk UI-01.
- Kode yang dikutip bisa bergeser lagi. Cek ulang setiap butir di `HEAD` sebelum memperbaikinya (aturan `AGENTS.md`).

**Bukti:**
- Tangkapan layar kunci (JPEG) ada di `docs/pelatihan/2026-12-17_sales/gambar/S*/`.
- Bukti tambahan ada di `bukti/` di folder ini.
- PNG asli hasil uji tidak di-commit (`.gitignore` folder pelatihan). Skripnya bisa dijalankan ulang.
- Rincian per agen uji ada di `docs/pelatihan/2026-12-17_sales/uji/temuan_{a,b,c}.md`. Kolom "Sumber" menunjuk ID aslinya.

**Bobot:**
- **Tinggi**: pengguna buntu atau salah membaca angka penting.
- **Sedang**: menyesatkan, atau ada risiko data/uang.
- **Rendah**: kosmetik atau bahasa.
- **Info**: bukan cacat. Dicatat untuk kelas atau persiapan.

## Ringkasan

| Kelompok | Kode | Tinggi | Sedang | Rendah | Info | Jumlah |
|---|---|---|---|---|---|---|
| Izin & cakupan data | IZ | 2 | 2 | 1 | – | 5 |
| Teks & tanda yang menyesatkan | TX | – | 2 | 5 | 1 | 8 |
| Tata letak & format angka | UI | 1 | 3 | 4 | – | 8 |
| Retur | RT | – | 1 | – | – | 1 |
| Celah fitur | CF | – | 1 | 1 | – | 2 |
| Data acuan & persiapan kelas | DT | – | 2 | 1 | 2 | 5 |
| Dokumen & bahan latihan basi | DK | – | 1 | 1 | 2 | 4 |
| Lingkungan uji | LG | – | 1 | – | – | 1 |
| **Jumlah** | | **3** | **13** | **13** | **5** | **34** |

Di luar hitungan ada enam catatan kelas di bagian **IN**. Isinya perilaku yang benar tetapi mudah salah dipahami.

## IZ — Izin & cakupan data

| ID | Bobot | Temuan | Bukti & letak kode | Arah | Sumber |
|---|---|---|---|---|---|
| IZ-01 | Sedang–tinggi | **Sales melihat kwitansi toko milik sales lain.** `sales@` membuka Keuangan › Piutang › Penagihan & Penerimaan. Kartu Riwayat Pembayaran (AR) di sana memuat `KSC/AR-00001…00003` milik toko yang dipegang `sales2@`, lengkap dengan nama toko, nominal, rekening, dan nomor referensi transfer. Daftar tagih di layar yang sama sudah benar (hanya SO milik sendiri). | `GET /api/ar-receipts` hanya memakai `resolve_list_scope("ar_receipts", …)`, yaitu lingkup PT, tanpa saringan pemilik (`backend/routers/ar_receipts.py:88–107`). Bukti: `gambar/S6/01-sales-daftar-tagih.jpg` (bagian bawah). | Saring kwitansi per pemegang toko/pesanan, sama dengan daftar tagih. Perlu keputusan (P1). | C-1 |
| IZ-02 | Tinggi | **"Permintaan pegang toko lepas" tidak bisa diputus di layar oleh peran bawaan selain Admin.** Layar keputusannya hanya kartu `permintaan_pegang` di Meja Admin Sales. Admin Sales punya mejanya tetapi tidak punya izin `sales_force.assign`, jadi kartunya tidak tampil dan `GET /customer-claims` dijawab 403. Manajer punya izinnya, tetapi Meja Admin Sales bukan menunya: di Pusat Persetujuan, [Buka layarnya] abu-abu. Padahal dialog Sales berjanji "Admin Sales/manajer akan memutuskan permintaan Anda". | `bukti/IZ-02_admin-sales-tanpa-kartu-pegang.jpg`, `gambar/S1/11-mgr-pusat-persetujuan.jpg`. Izin bawaan `sales_force` hanya ada pada Admin dan Manajer (`backend/permissions_config.py`, riset D-1). | Jalan sementara di deck: Manajer memakai [Pindah Sales] di kartu toko. Perlu keputusan (P2). | A-1, D-1 |
| IZ-03 | Tinggi | **[Tetapkan sales] di kartu "Pelanggan tanpa sales aktif" buntu bagi Admin Sales bawaan.** Tombolnya meloncat ke kartu toko yang tidak punya [Pindah Sales]. API menjawab 403 "Minta Admin menambahkan akses 'Pengawasan Tim Sales & Kredit'". Pesan penjaga pesanan `TOKO_LEPAS` menyuruh "Minta Admin Sales/manajer menetapkan pemegang dulu". | `bukti/IZ-03_tetapkan-sales-buntu.jpg`. Teks penjaga: `backend/services/customer_order_guard.py`. | Diputus bersama IZ-02 (P2). | A-2 |
| IZ-04 | Sedang | **Pindah Sales oleh Manajer tidak menutup permintaan pegang yang masih terbuka.** Permintaannya tetap `diajukan` dan tetap tampil (basi) di Pusat Persetujuan Manajer. Di pemilih toko, [Batalkan permintaan] hilang karena toko sudah "Milik Anda", jadi Sales tidak bisa membersihkannya dari layar. | Langkah S1.9 dan S1.11. Skrip membersihkannya lewat API. | Saat pemegang toko ditetapkan, tutup otomatis permintaan pegang yang masih terbuka untuk toko itu. | A-3 |
| IZ-05 | Rendah | Layar Pelanggan (kartu dan formulir toko) memanggil `GET /api/config/effective?group=keuangan-dasar`, dan panggilan itu dijawab 403 untuk `sales@` dan `salesadmin@`. Hanya tampak sebagai galat konsol. | `frontend/src/features/settings/entities/entityApi.js:91`. | Panggil hanya bila pengguna punya izinnya, atau sediakan versi baca-saja. | A-6 |

## TX — Teks & tanda di layar yang menyesatkan

| ID | Bobot | Temuan | Bukti & letak kode | Arah | Sumber |
|---|---|---|---|---|---|
| TX-01 | Sedang | **Teks checkout CBD bertentangan dengan perilaku.** Tertulis "… gudang boleh menyiapkan barang, tetapi pengiriman tertahan sampai Finance mencatat pembayaran". Kenyataannya pesanan ditahan **sebelum gudang**: [Periksa & lepas] menjawab "menunggu pembayaran dicek Finance", dan tugas ambil gudang baru lahir sesudah Finance menerima laporan bayar. Akibatnya Sales bisa menjanjikan "barang disiapkan dulu". | `gambar/S4/01-checkout-review-cbd.jpg`. Langkah S4.3: tugas gudang = 0. | Ganti menjadi "… ditahan sebelum gudang sampai Finance menerima pembayaran" (P6). | B-2 |
| TX-02 | Sedang | Sesudah Sales memilih **"Lanjut harga normal"**, entri harga khusus berlencana **"DIBATALKAN — BARIS DIHAPUS"**, padahal barisnya tetap ada dengan harga normal. Toko/Sales bisa mengira barangnya hilang. | `frontend/src/features/orders/SoApprovalsPanel.jsx`: `STATUS_META.cancelled` berlabel tetap. Bukti: `gambar/S3/07-sales-lanjut-harga-normal.jpg`. | Label mengikuti `cancel_reason`, misalnya "Ditutup — lanjut harga normal". | C-2 |
| TX-03 | Rendah | Rincian SO yang tertahan bayar menampilkan lencana **"Sudah diperiksa · siap dilepas"** dan baris "Dikirim ke gudang (otomatis sesudah semua ACC beres)". Keduanya tidak menyebut bahwa yang ditunggu adalah pembayaran. Panel "Bayar sebelum gudang" di atasnya sudah benar. | `gambar/S4/06-sales-instruksi-bayar.jpg` (bagian bawah). | Lencana "Menunggu bayar", atau baris "otomatis sesudah bayar diterima Finance". | B-10 |
| TX-04 | Rendah | Kartu Perjalanan Pesanan menulis **"TAHAP SEKARANG Diterima pelanggan"** ketika SO masih *Dikirim*. Mudah dibaca sebagai "sudah diterima". | `gambar/S5/08-sales-perjalanan.jpg`. | Label "Menunggu: Diterima pelanggan". | B-6 |
| TX-05 | Rendah | Sesudah izin kredit disetujui, kotak Kredit di checkout menampilkan **"Kredit Aman"** (hijau) bersama baris merah "Eksposur Rp 6.694.410 melewati plafon Rp 5.000.000". Tampak seolah masih tertahan. | `gambar/S2/06-izin-dipakai.jpg`. | Bila ada izin kredit yang berlaku, tulis "Lewat plafon — dipakai izin kredit …". | A-5 |
| TX-06 | Rendah | Hasil "Tandai sudah diingatkan" tampil mentah **"Reminded"** di kartu toko › Tindak Lanjut. | `frontend/src/features/crm/crmUtils.jsx`: `OutcomePill` tanpa pemetaan `reminded`. Bukti: `gambar/S6/06-sales-janji-ditepati.jpg`. | Tambah label "Sudah diingatkan". | C-5 |
| TX-07 | Rendah | Pesan sesudah [Kirim foto toko] tidak menyebut nama toko: "Foto **toko** terkirim, menunggu persetujuan Admin Sales." | `VerificationCardSlot` tidak meneruskan `customerName` ke `VerificationSendDialog`. Bukti: `gambar/S1/04-foto-terkirim.jpg`. | Teruskan nama toko. | A-4 |
| TX-08 | Info | Dua label tahap untuk posisi yang sama, yaitu sama-sama menunggu diperiksa Admin Sales. SO harga khusus yang disetujui tampil "Disetujui" (`approved`). SO yang lanjut harga normal tampil "Dipesan · Siap disahkan" (`reserved`/`siap_disahkan`). | `KSC/SO-00019` vs `KSC/SO-00020` (S3). | Samakan label tahap di daftar Pesanan. | C-7 |

## UI — Tata letak & format angka

| ID | Bobot | Temuan | Bukti & letak kode | Arah | Sumber |
|---|---|---|---|---|---|
| UI-01 | Tinggi | **Angka stok terpotong di kartu katalog HP (dua kolom).** Baris "lokasi" dan "Total grup" di kotak Tersedia menampilkan "0 rol", "20 ro", "120 roll · 3.005" tanpa satuan, dan labelnya terpotong menjadi "Rancamalan…", "Jakarta · S…", "Total gr…". Diukur ulang di layar: pada lebar **360 px dan 412 px, 40 dari 40 kartu** angkanya terpotong 34–116 px (390 px juga 40/40 pada pengukuran pertama). Angka ini yang dipakai Sales untuk menjawab toko soal stok. | Tangkapan pemilik: `bukti/UI-01_tangkapan-pemilik.jpg`. Ukur ulang: `bukti/UI-01_katalog-hp-360px.jpg` dan `bukti/ukur_kartu_katalog_hp.json` (skrip `bukti/ukur_kartu_katalog_hp.js`). Penyebab ada di tabel di bawah. Kode ini sama sejak `a4061bc` (yang terpasang di VPS), jadi VPS juga kena. | Di kartu sempit: label di atas, angka di bawah (atau angka boleh membungkus), dan jangan pakai `size="lg"` di kisi dua kolom. Uji di 360 px. Cek pemakai `StockFigures` lain di HP (`MobileQuickView`, `MobileMdProducts`, `MobileStockAtp`). | Pemilik 17 Des |
| UI-02 | Rendah | Judul **"Mulai jualan"** di gerbang katalog HP terbungkus dua baris ("Mulai / jualan") di 360 px karena terdesak teks penjelasnya. | `bukti/UI-02_mulai-jualan-terbungkus.jpg`. | Judul satu baris, penjelas di bawahnya. | Uji ulang 17 Des |
| UI-03 | Sedang | Pemberitahuan "SO dibuat … harga khusus diminta …" tampil **satu baris tanpa bungkus** di bilah atas (1366 px). Ujung kalimat yang terpenting ("belum masuk gudang sampai Manajer memutuskan") dan tombol **Tutup** terdorong ke luar layar. Pada satu jalan uji, seluruh halaman ikut bergeser ke kanan. | `gambar/S3/02-sales-so-dibuat-menunggu-harga.jpg`. | Pemberitahuan panjang membungkus, dan tombol Tutup selalu terlihat. | C-3 |
| UI-04 | Sedang | **Setengah rupiah di layar.** Contoh: "PPN 324.692,5. Grand total Rp 3.276.442,5", dan nominal bawaan Lapor bayar "3276442.5". Layar lain membulatkannya ke Rp 3.276.443. Bila sales mengetik transfer bulat, nominalnya melebihi sisa tagihan Rp 0,5 (kelebihan menjadi titipan). Bagian ini belum diuji. | Uji jalan S4 sebelumnya (SO-00003, LB-00002). Muncul bila panjang roll menghasilkan PPN pecahan. | Aturan pembulatan PPN/total perlu keputusan (P3). | B-3 |
| UI-05 | Sedang | Saat dua orang memesan roll yang sama bersamaan, [Buat Sales Order] gagal 409. Laci checkout menutup, keranjang tetap berisi, dan dalam 30 detik tidak ada pesan galat yang tersisa di layar. | `console_errors` 409 pada uji S4 jalan ke-4. Tangkapan GAGAL tidak tersimpan. | Pesan bentrok roll tetap terlihat sampai ditutup, dan sebut roll mana yang sudah diambil. | B-9 |
| UI-06 | Rendah | Format persen bercampur. Ada "-7.5% dari harga normal", "(-7.5%)", "0.7%", "2.2% dari target", padahal di layar yang sama tertulis "0,7 %". | `gambar/S3/01…`, `gambar/S3/04…`, `gambar/S6/07…`. | Seragamkan ke koma desimal. | C-4 |
| UI-07 | Rendah | Pemberitahuan "Order … ditandai DITERIMA (Selesai)" tampil di belakang lapisan gelap pop-up rincian SO, sehingga terbaca samar. Dua toast "Barang terkirim" (muatan 1 & 2) juga bertumpuk. | `gambar/S5/09-admin-diterima.jpg`, `gambar/S5/07-gudang-muatan-2.jpg`. | Toast di atas lapisan pop-up; toast lama diganti yang baru. | B-7, B-8 |
| UI-08 | Rendah | Semua lencana status ditulis dengan huruf besar di setiap kata, misalnya "Habis Di Lokasi Ini", padahal teksnya "Habis di lokasi ini". | `frontend/src/styles/components.css:160` (`.status-pill { text-transform: capitalize }`). Teks: `frontend/src/components/StockFigures.jsx:92`. Terlihat di `bukti/UI-01_tangkapan-pemilik.jpg`. | Hapus `capitalize`. Periksa lencana yang teksnya ditulis huruf kecil. | Pemilik 17 Des |

**Penyebab UI-01 (kode `5cf0cdd4`):**
- `frontend/src/features/sales/mobile/MobileCatalog.jsx:106` (dan `features/pos/mobile/MobilePOS.jsx:103`) memakai
  `grid-cols-2`, sehingga lebar kartu sekitar 160–190 px.
- `frontend/src/features/pos/mobile/MobileProductCard.jsx:60` memakai `StockFigures size="lg"`: angka 16 px.
- `frontend/src/components/StockFigures.jsx:107` (`FigureLine`) memberi kelas `shrink-0` pada angka (roll · panjang), jadi
  angka tidak mau menyempit. Label dipaksa `truncate` (`:105`).
- `MobileProductCard.jsx:36` memberi `<article>` kelas `overflow-hidden`, sehingga sisa angka terpotong tanpa tanda.

## RT — Retur

| ID | Bobot | Temuan | Bukti & letak kode | Arah | Sumber |
|---|---|---|---|---|---|
| RT-01 | Sedang | **Dua jalur QC retur tidak setara.** Retur per roll yang diselesaikan lewat `POST /sales-returns/{id}/inspect/start` + `/inspect/complete` berstatus "Diinspeksi", tetapi tanpa hasil QC per roll. Akibatnya di [Selesaikan], Pengembalian Dana, Store Credit, dan Tukar Barang terkunci "QC roll ini belum selesai", dan hanya "Tolak klaim" yang bisa dipilih. Jalur yang benar adalah SPK QC retur (tugaskan → mulai → periksa per roll → tutup SPK). | `GET /sales-returns/{id}/roll-settlement` → `ok:false`. Sisa uji `SRET-00001` ada di DB lokal sesi uji ini (lihat DT-05). | Tolak jalur lama untuk retur per roll, atau biarkan jalur lama menulis hasil per roll (P4). | B-11 |

## CF — Celah fitur

| ID | Bobot | Temuan | Bukti & letak kode | Arah | Sumber |
|---|---|---|---|---|---|
| CF-01 | Sedang | **Data seketika belum menutup layar Pesanan dan Meja.** Backend sudah memancarkan sinyal untuk semua tulisan 2xx, tetapi layar SO/Meja Sales belum berlangganan. Akibatnya Sales/Admin Sales harus memuat ulang untuk melihat perubahan status. Deck sengaja tidak menyebut "tanpa refresh" untuk layar ini. | Riset D-9 (spec DS §5.2). | Perluas langganan data seketika ke daftar Pesanan dan Meja. | D-9 |
| CF-02 | Rendah | Janji bayar tidak terlihat di daftar Penagihan. Barisnya hanya memuat "· diingatkan"; tanggal, nominal, dan status janji hanya ada di kartu toko › Tindak Lanjut. Sales yang memegang banyak toko harus membuka kartu satu per satu. | Langkah S6.3–S6.6. | Lencana "Janji Rp … · tgl" di baris daftar tagih. | C-6 |

## DT — Data acuan & persiapan kelas

| ID | Bobot | Temuan | Bukti | Arah | Sumber |
|---|---|---|---|---|---|
| DT-01 | Sedang | Rekening **"BCA Operasional KSC"** di data acuan belum berisi *Atas nama* dan belum ditandai *Tampil di dokumen pelanggan*. Akibatnya kartu Instruksi Pembayaran di rincian SO kosong, walaupun kode bayar (KN-…) sudah lahir. | `GET /sales-orders/{id}/payment-instruction` → `items: []`. | Finance mengisi kedua isian di Kas & Bank sebelum kelas. Cek juga rekening di data nyata (P5). | B-1 |
| DT-02 | Sedang | Toko demo CUST-0001…0003 berstatus **Lepas** (tanpa pemegang), sehingga `seed_demo_transaksi_kn.py` bagian `penjualan_sukacita` gagal 403 `TOKO_LEPAS`. Akibatnya `scripts/dev_restore_demo.sh` tidak lagi memulihkan data acuan dengan lengkap sejak aturan PLG. | Restore 16 Des di sesi ini. `seed_realistic.py:908–925` sebenarnya memberi pemegang, tetapi DB dev tidak mengikutinya. | Seed menetapkan pemegang toko sebelum membuat pesanan (seperti `scripts/latih_keuangan/a_dasar.py:25–35`). | A-8, D-5 |
| DT-03 | Rendah | Komisi berjalan Rp 0 karena tarif komisi artikel HANAMI 12986 kosong di data acuan (`commission_rule.tarif = null`). Ini bukan cacat kode. | `gambar/S6/07-sales-capaian-insentif.jpg`. | Isi tarif di Skema & Tarif Komisi, atau peragakan dengan artikel yang bertarif. | C-8 |
| DT-04 | Info | INV-BAL-02 FAIL di dev untuk `ent_ksc` (Δ 3.996.000): piutang terkirim ≠ saldo akun piutang. Diambil dari hasil Tahap 2 §3.3 dan **belum dicek ulang** di sini. | Riset D-6. | Pakai DB hasil restore bersih untuk tangkapan layar yang memuat angka plafon atau jurnal. | D-6 |
| DT-05 | Info | Sisa uji di **DB lokal container sesi ini saja, bukan VPS**: `KSC/SO-00001` dan `SO-00018` dibatalkan, `SO-00002`/`00003` CBD, dan `SRET-00001` macet "Diinspeksi" (RT-01). Rekening BCA Operasional KSC sempat ditandai sementara untuk peragaan S4, lalu dikembalikan; pengembaliannya sudah dicek di DB. Tidak ada pengaturan global yang diubah. | `docs/pelatihan/2026-12-17_sales/uji/laporan_b.md`. | Tidak perlu tindakan. Bila skrip S4/S7 dijalankan di DB lain, sisa yang sama akan tertinggal. | Laporan B |

## DK — Dokumen & bahan latihan basi

| ID | Bobot | Temuan | Bukti | Arah | Sumber |
|---|---|---|---|---|---|
| DK-01 | Sedang | **Skrip uji pelatihan Keuangan (18 Nov) basi untuk pemilih toko.** Skrip itu masih memakai `pos-customer-select` sebagai `<select>`. Pemilih toko kini berupa pencarian di server (`pos-gate-customer-search` / `-pick-<id>` / `-ajukan-<id>`), sehingga skrip itu akan gagal di `main` sekarang. | `docs/pelatihan/2026-11-18_keuangan/uji/e2e/A1_order_to_cash.js`, `situasi/S3_situasi_penjualan.js`, `konfigurasi/K06_termin_plafon.js`, `variasi/V6_kontrabon_pajak.js`, `F14_sample_berbayar.js`. | Ganti dengan `pilihToko()` dari `docs/pelatihan/2026-12-17_sales/uji/lib.js` sebelum deck keuangan diuji ulang. | D-7 |
| DK-02 | Rendah | Hasil PLG Tahap 1 §7 masih memuat pesan lama "Minta Admin Sales menetapkan pemegang dulu". Kode sekarang menulis "Admin Sales/manajer". | Riset D-2. | Perbarui dokumen hasil, atau beri catatan. | D-2 |
| DK-03 | Info | Istilah **"Meja Sales"** tidak ada di aplikasi. Yang ada adalah "Meja Saya" (tata letak Sales) dan "Meja Admin Sales". | Riset D-8. | Pakai "Meja Saya (Sales)" di bahan latihan. | D-8 |
| DK-04 | Info | Koreksi riset yang sudah dipakai di deck: | S1–S3 `hasil.json`. | Tidak perlu tindakan. | A-7, C-9 |

Isi koreksi DK-04:
- Nama akun demo: `sales@` = Ayu Marketing; `manager@` = Dewi Manager; `finance@` = Sri Mulyani; `salesadmin@` = Rina Kartika.
- Status SO baru di layar = "Dipesan · Siap disahkan".
- SO yang menunggu harga khusus berstatus `reserved` + `menunggu_approval_harga`.
- Izin kredit dari checkout berlingkup bawaan "Pelanggan ini".

## LG — Lingkungan uji

| ID | Bobot | Temuan | Bukti | Arah | Sumber |
|---|---|---|---|---|---|
| LG-01 | Sedang | **Dev server frontend gagal kompilasi** di container uji. Setelah sekitar 17 menit, kompilasi berakhir dengan "Maximum call stack size exceeded" di `FilterBuilder.jsx` dan `StockTreePanel.jsx`. Penyebabnya plugin babel khusus dev `@emergentbase/visual-edits` (`frontend/craco.config.js:124`, aktif bila `NODE_ENV !== "production"`). Menaikkan `--stack-size` atau `ulimit -s` tidak menolong. | Sesi uji 16–17 Des. Belum dicek di `docker-compose.dev.yml` milik pemilik. | Untuk uji jalan, pakai build produksi (`node --stack-size=65500 …/craco/dist/scripts/build.js`). Plugin itu perlu dipertimbangkan dimatikan di luar Emergent (P7). | Catatan sesi |

## IN — Catatan untuk kelas (bukan cacat)

- **IN-1** (B-4, D-10): Pada pesanan CBD yang tertahan, Sales melihat [Terima tunai] di samping [Lapor bayar].
  Bawaannya `pembayaran.sales_terima_tunai` = kas_langsung. Transfer memakai Lapor bayar; uang tunai di tangan sales memakai
  Terima tunai. Kwitansi non-tunai untuk pesanan tertahan ditolak 409 (`services/ar_receipt_service.py:608`).
- **IN-2** (B-5): Sales tidak bisa menerima laporan bayarnya sendiri. Ini kontrol yang benar.
- **IN-3** (D-3): `sales.require_so_validation` mati dan tidak ada ambang persetujuan nilai bawaan. Gerbang bawaan hanya
  kredit dan harga khusus.
- **IN-4** (D-11): Menu Piutang untuk Sales hanya memuat tab Penagihan & Penerimaan dan Kasus. Tab Saldo & Umur hanya untuk
  Admin/Manajer.
- **IN-5** (D-12): `finance.dispatch_payment_gate` = block dan `finance.tahan_kirim_tunai` mati. Hanya termin ber-DP%
  (CBD, DP50) yang ditahan; termin tunai tidak.
- **IN-6** (D-4): Nilai pengaturan bisa berbeda per PT. Cek nilai efektif sebelum menulis teks yang diharapkan.

## Pertanyaan untuk pemilik

| No | Butir | Pertanyaan |
|---|---|---|
| P1 | IZ-01 | Apakah kwitansi (Riwayat Pembayaran AR) untuk Sales dibatasi ke toko/pesanan miliknya sendiri, sama dengan daftar tagih? Usul builder: ya. Data bayar toko sales lain sekarang terbuka. |
| P2 | IZ-02, IZ-03 | Siapa yang memutus permintaan pegang toko lepas dan menetapkan sales? Pilihannya: (a) beri izin `sales_force.assign` ke peran Admin Sales bawaan; (b) buka layar keputusan untuk siapa saja yang memegang izinnya, sehingga Manajer bisa memutus dari Pusat Persetujuan; (c) keduanya. Usul builder: (b), karena wewenang datang dari izin, bukan nama peran. (a) diputuskan terpisah. |
| P3 | UI-04 | Apakah PPN dan total pesanan dibulatkan ke rupiah penuh, dan kapan (per baris atau per dokumen)? Ini menyentuh jalur uang dan faktur pajak. |
| P4 | RT-01 | Apakah jalur QC retur lama (`inspect/start` + `inspect/complete`) ditutup untuk retur per roll, atau dibuat ikut menulis hasil per roll? |
| P5 | DT-01 | Apakah rekening BCA Operasional KSC di data nyata (VPS) sudah berisi Atas nama dan ditandai tampil di dokumen pelanggan? Kalau belum, instruksi bayar ke toko kosong. |
| P6 | TX-01 | Apakah usulan teks CBD "ditahan sebelum gudang sampai Finance menerima pembayaran" sudah sesuai maksud aturan bayar dulu? |
| P7 | LG-01 | Apakah plugin `@emergentbase/visual-edits` masih dipakai? Plugin itu memecah kompilasi dev di luar Emergent. |

Urutan perbaikan yang diusulkan, bila disetujui:
1. UI-01 (angka stok di HP; murah dan berdampak besar).
2. IZ-01 (cakupan kwitansi).
3. IZ-02/IZ-03 (sesuai P2).
4. TX-01, TX-02, TX-03.
5. RT-01.
6. DT-02 (seed demo).
7. Sisanya.
