# Keputusan rencana besar (24 Des 2026)

Pemilik memerintahkan "mulai saja semua gelombang" tanpa mengubah saran. Sepuluh saran di bawah berlaku sebagai keputusan.

| # | Hal | Yang berlaku |
|---|---|---|
| 1 | Arti Keep dan Pending | Keep: barangnya ada dan ditahan. Pending: barangnya belum ada. "Belum diverifikasi Admin Sales" menjadi status pesanan tersendiri. |
| 2 | Angka utama penjualan | Nilai pesanan tanpa PPN dan tanpa pesanan batal. Nilai yang sudah terkirim tampil sebagai angka kedua dengan nama sendiri. |
| 3 | Yang dilihat gudang dari PT lain | Barang, jumlah, pelanggan, dan tujuan. Harga jual dan harga modal tidak. |
| 4 | Batas waktu mengubah kiriman | Sales sampai gudang mulai menyiapkan. Logistik sampai truk berangkat, termasuk mengubah kirim menjadi ambil sendiri. |
| 5 | Ongkir yang ditanggung pelanggan | Masuk sebagai baris di faktur pesanan yang sama, atau nota tersendiri kalau fakturnya sudah terbit. PPN atas ongkir perlu jawaban konsultan pajak Anda. |
| 6 | Isi koreksi pesanan | Barang, warna, jumlah, alamat, dan tanggal boleh diajukan selama barangnya belum disiapkan. Yang mengubah nilai tetap butuh persetujuan. |
| 7 | Sisa pesanan toko wajib satu lot | Satu lot dihitung per kiriman. Kalau lot sisanya berbeda dari kiriman pertama, toko menyetujui dulu. |
| 8 | Alur retur | Alur ringkas menjadi satu-satunya. Form lama dihapus. |
| 9 | Harga dan stok di e-katalog | Sales memilih dengan atau tanpa harga setiap membagikan. Stok ditulis tersedia atau perkiraan datang, tanpa angka. Berlaku 30 hari. |
| 10 | Saran di tiga rencana sebelumnya | Dipakai semua. Yang menyangkut pajak, data pribadi, data produksi, dan server tetap saya tanyakan lagi sebelum dikerjakan. |
| 11 | Nama pelanggan di surat ke pemasok | Disembunyikan, diganti nomor pesanan (jawaban pemilik 24 Des). Berlaku untuk surat sample, pesanan pembelian, permintaan penawaran, retur ke pemasok, serta surat perintah kerja dan surat jalan makloon. Surat yang sudah ditandatangani tidak diubah. |

## Bawaan yang dipilih pelaksana

- Sorotan etalase diatur per PT oleh pemegang izinnya; bawaan MD dan Manajer.
- Kode Pantone tidak wajib. Target tanggal tiap tahap pesanan khusus sudah terisi bawaan dan bisa diubah.
- Printer mana pun bisa dipakai semua akun gudang. Satu truk boleh membawa barang beberapa PT, surat jalannya tetap per PT.
- Hasil sapuan RFID tetap laporan dan tidak mengubah stok.
- Tampilan: aksen biru KN; klik baris membuka jendela rincian yang sama; tabel satu baris teks; bilah atas disederhanakan; 8 layar digabung.
- Aplikasi HP: semua menu punya pintu di HP. Gudang, QC, dan MD Quality dikerjakan lebih dulu. Pesanan tanpa sinyal menjadi draf yang diperiksa server.
- **Foto dan berkas di Cloudflare (pemilik, 24 Des: "Ikut pindah semua").** Semua jenis ikut pindah, termasuk foto toko, kunjungan, absensi, dan bukti uang.
  Yang tetap di server hanya folder yang bukan foto (hasil export, antrean, arsip RFID). Berkas hanya bisa dibuka lewat aplikasi yang memeriksa izin.
  Bukti uang yang dihapus dari aplikasi tidak dibuang otomatis dari Cloudflare.
- Tombol Kembali = layar sebelumnya. Pengguna bisa mengganti sandinya sendiri. Kas maju: 0 hari (pengaturan). Komisi tidak dibukukan sebelum akhir bulan. Antar-PT memakai tanggal dokumen.
- **Tampilan Arah A (pemilik, 27 Des: kepala tabel biru tua, "ke semua halaman termasuk ke pop up").** Rincian dan daftar pilihan yang
  bisa diubah: `MASUKAN_TAMPILAN_LANJUTAN.md` › Pemasangan. Penjaganya INV-UI-18.

## Aturan lama yang diganti

| Dulu | Sekarang | Asal aturan lama |
|---|---|---|
| Akun gudang dibatasi per PT | Dibatasi per gudang | K-I1/K-I2 |
| Sales memilih lokasi | Sales memilih kota | pemilih lokasi POS |
| Logistik tidak boleh mengubah kirim menjadi ambil sendiri | Boleh, sampai truk berangkat | aturan pemenuhan logistik |
| Info stok hanya dua angka | Tiga angka untuk sales | FIX-2 info stok |
| Form HP sama persis dengan form komputer | Pesanan khusus dan retur diringkas di keduanya | D-05 form HP |
| Tugas tidak pernah selesai otomatis | Tugas dari dokumen selesai saat dokumennya selesai | aturan daftar kerja |

## Menunggu pemilik (tidak dikerjakan tanpa jawaban)

| Hal | Pertanyaan | Sementara |
|---|---|---|
| Alasan saat Lepas barang | Apakah melepas barang Keep wajib menyebut alasan? | Tidak wajib, sama seperti hari ini |
| PPN atas ongkir | Apakah ongkir yang ditagih ke pelanggan kena PPN? (konsultan pajak) | Tarif diambil dari pengaturan, bawaan tanpa PPN dan sakelar penagihan ongkir mati |
| Pajak dari audit | Dua butir pajak (D15, D16) | Tidak diubah |
| Cadangan di luar server | Lokasi salinan dan jam pengerjaan di server (D10) | Skrip dan petunjuk disiapkan, tidak dijalankan |
| Data pribadi | Siapa yang boleh melihat rekening, NIK, KTP pengambil barang (D11, D12) | Hanya aturan yang sudah tertulis yang ditegakkan |
| Kontrak pemasok lama | Bolehkah salinan catatan internal di kontrak pemasok lama dibersihkan? | Data lama dibiarkan; kontrak baru tidak menyalinnya lagi |
| Batas rupiah harga khusus | Apakah harga khusus bernilai besar juga harus disetujui Admin, seperti koreksi pesanan? | Sama seperti hari ini: cukup izin menyetujui harga khusus |
| Data produksi | Menghitung data yang telanjur salah (D19) | Kueri baca disiapkan, dijalankan pemilik |
| Lokasi akun QC dan MD Quality | Apakah lokasi pada akun membatasi gudang yang boleh mereka periksa? | Tidak membatasi, sama seperti hari ini |
| Arti kode cacat QC | Apa kepanjangan kode CG, KO, BL, M, CR, dan BT di lembar inspeksi? | Kode tampil apa adanya; artinya bisa diisi di Pengaturan |
