# Rencana besar: 9 gelombang

Dibuat 24 Des 2026 dari permintaan pemilik (sales 17, gudang 4, logistik, retur, lot, WorkHub), rencana tampilan komputer,
rencana aplikasi HP, dan laporan audit Desember. Dasar kode `fab01541`. Keputusan: [`KEPUTUSAN.md`](KEPUTUSAN.md) ·
papan kerja: [`PAPAN.md`](PAPAN.md) · keputusan dan temuan selama pemilik pergi: [`LOG.md`](LOG.md) · hasil per unit: `hasil/`.

Aturan tiap gelombang: tulis daftar dampak lintas fitur → bangun dengan uji lebih dulu → jalankan alur nyatanya di data uji dan foto
sebelum/sesudah → pemilik mencoba → masuk `main` hanya dengan izin pemilik. Layar yang disentuh langsung memakai komponen baku
di komputer dan HP, supaya tidak dibuka dua kali.

## Gelombang

| # | Nama | Isi | Selesai bila |
|---|---|---|---|
| 1 | Perbaiki yang rusak | Sebelas kerusakan di bawah, ditambah perbaikan uang, stok, dan akses yang paling mendesak dari audit. Termasuk: Salinan cadangan disiapkan di luar server. | Percobaan yang tadinya gagal sekarang berhasil. |
| 2 | Fondasi bersama | Satu tempat untuk tiap aturan, supaya kesalahan yang sama tidak muncul lagi di layar lain. Termasuk: Komponen tampilan yang sama untuk komputer dan HP; Catatan kejadian tiap dokumen, bekal WorkHub. | Pemeriksaan otomatis menolak layar atau rumus baru yang menyimpang. |
| 3 | Gudang | Orang gudang bekerja per gudang, bukan per PT. Termasuk: Aplikasi HP gudang, QC, dan inspeksi lengkap. | Opname Gudang Woven selesai sekali jalan untuk semua PT, dari HP. |
| 4 | Kirim dan logistik | Dari rencana sales, ke logistik, sampai surat jalan dan ongkirnya. Termasuk: Aplikasi HP sopir. | Satu pesanan terkirim ke dua alamat, dua tanggal, dan dua kurir dengan dokumen yang benar. |
| 5 | Angka penjualan dan katalog | Satu angka penjualan yang sama di semua layar. Termasuk: Siap data besar. Setelah ini data aplikasi lama aman dimasukkan. | Dasbor, unduhan, dan hitungan langsung sama. Dasbor terbuka kurang dari 2 detik. |
| 6 | Pesanan khusus, koreksi, retur, kunjungan | Form lebih pendek, dan sales tahu kapan pesanannya selesai. | Satu pesanan khusus bisa diikuti dari form sampai kirim, dengan perkiraan yang berubah sendiri. |
| 7 | Sisa layar dan ketahanan | Layar yang belum tersentuh ikut dirapikan. Termasuk: Rencana tampilan komputer, 182 layar; Rencana aplikasi HP, 126 baris layar; Sisa temuan audit. | Semua layar komputer dan HP lolos pemeriksaan. Server dimatikan di tengah transaksi tanpa stok atau uang ganda. |
| 8 | E-katalog dan WorkHub | Dibangun terakhir karena memakai semua yang di atas. | Tugas dari dokumen muncul dan selesai sendiri. Katalog bisa dibuka pelanggan tanpa akun. |
| 9 | Penyimpanan foto di Cloudflare | Permintaan 24 Des: foto dan berkas besar tidak lagi memenuhi server. | Foto lama terpindah dan tetap terbuka, dan unggahan tetap berhasil saat Cloudflare tidak bisa dihubungi. |

## Kerusakan yang sudah dibuktikan (gelombang 1)

1. Isi pesanan khusus hilang di jalan — Permintaan ke Desain datang tanpa warna, dan tiga dari empat catatan sales tidak ikut. Dari kode, foto per barang juga tidak disalin.
2. Cetak ulang label ditolak — Tiga sebab: gudangnya tidak punya printer, printernya sedang mati, atau roll belum punya tag RFID.
3. Prospek macet di HP — Tahap Dihubungi dan Negosiasi ditolak server. Menjadikan pelanggan gagal di dua percobaan karena nama toko tidak ditanyakan.
4. Belum lunas ikut menghitung pesanan batal — Tujuh pelanggan di data uji terkena. Salah satunya tertulis Rp 20.083.230, seharusnya Rp 6.694.410.
5. Unduhan retur dan pesanan khusus kosong — Berkas berisi 0 baris, padahal di layar ada 8 retur dan 11 pesanan khusus.
6. Unduhan Penjualan Saya mengabaikan saringan — Yang terunduh semua baris, bukan yang sedang disaring.
7. Hasil kunjungan di HP selalu Lainnya — Sales tidak ditanya hasilnya dan tidak bisa mengaitkannya ke pesanan.
8. Kota Bandung tidak dikenali sebagai Bandung — Saat barang diambil dari luar lokasi pilihan, sistem mendahulukan stok Jakarta untuk pelanggan Bandung.
9. Sisa pending melanggar aturan lot — Toko yang wajib satu lot bisa menerima lot campur saat sisa pesanannya terisi otomatis.
10. Surat jalan barang keluar manual tanpa alamat — Cetakannya mencari alamat di tempat lama yang sudah tidak diisi.
11. Kurir dan resi retur ke pemasok tidak ditanya — Server siap menyimpannya, tetapi tombol Kirim tidak menanyakannya.

## 25 permintaan

| Kelompok | No | Nama | Keadaan sekarang | Yang dibangun | Dampak ke fitur lain |
|---|---|---|---|---|---|
| Sales | 1 | Dasbor penjualan | Grafik sudah ada, tetapi tidak bisa memilih tanggal, melihat per pelanggan, atau membandingkan. Ada enam cara menghitung penjualan, jadi angkanya berbeda antar layar. Mesin hitung yang lengkap sudah ada, baru dipakai Tanya KN. | Satu layar di komputer dan HP. Tanggal bebas, bulan berjalan dibanding bulan lalu atau tahun lalu pada jumlah hari yang sama, per pelanggan, barang, kota, sales, dan PT. | KPI, insentif, dan Tanya KN memakai definisi yang sama |
| Sales | 2 | Daftar pelanggan cukup sampai kota | Jalan dan kode pos wajib diisi di awal. Server sudah bisa menyimpan banyak alamat, tetapi di komputer belum ada tempat untuk mengelolanya. | Awalnya cukup nama toko, PIC, telepon, dan kota. Alamat lengkap diminta saat pertama kali kirim. Satu pelanggan bisa punya banyak alamat, satu yang utama. | Prospek menjadi pelanggan, cek pelanggan ganda, faktur, surat jalan, pesanan ambil sendiri |
| Sales | 3 | Rencana kirim terbagi | Satu pesanan hanya punya satu alamat, satu tanggal, dan satu cara kirim. Sales tidak bisa memilih kurir. | Pesanan bisa dibagi: barang dan jumlahnya, alamat, tanggal, kurir atau ambil sendiri. Logistik melihatnya sebelum barang disiapkan dan menetapkan yang final. Sales diberi tahu kalau berubah. | Penyiapan gudang, surat jalan, faktur, jatuh tempo |
| Sales | 4 | E-katalog | Belum tersedia. Yang ada hanya katalog di dalam aplikasi. | Sales memilih barang, lalu membagikan tautan atau PDF dengan masa berlaku. Terlihat kapan tautannya dibuka. | Pemasok, harga modal, dan kode asli tidak pernah ikut tampil |
| Sales | 5 | Sorotan di etalase | Ada satu daftar yang diisi tangan, Produk Unggulan. Sisanya otomatis, seperti Terlaris. | Bagian bisa dibuat sendiri, misalnya Produk fokus. Pilih banyak barang sekaligus, atur urutan, tanggal mulai dan selesai, per PT. | Etalase komputer dan HP, harga khusus, e-katalog |
| Sales | 6 | Perkiraan selesai pesanan khusus | Tanggalnya ada di dokumen tiap divisi, tetapi tidak pernah digabung. Sales harus bertanya. | Tiap divisi mengisi target tahapnya. Perkiraan selesai dihitung sendiri dan ikut mundur kalau ada tahap yang mundur, lengkap dengan alasan dan orangnya. | Desain, R&D, pembelian, makloon, QC, logistik |
| Sales | 7 | Koreksi pesanan | Hanya jumlah, harga, dan diskon yang bisa diubah. Jumlah yang ditambah setelah uang muka hanya menjadi nota, barangnya tidak ikut disiapkan. Bukti hanya berupa tautan. | Satu permintaan perubahan untuk barang, warna, jumlah, alamat, tanggal, dan cara kirim. Ada foto bukti, dan selisih uang serta stok terlihat sebelum diajukan. | Stok yang ditahan, tagihan, uang muka, persetujuan, penyiapan gudang |
| Sales | 8 | Pilih kota, bukan gudang | Di awal sales memilih "Lokasi gudang". Nama kota juga ditulis berbeda-beda, misalnya Bandung dan Kota Bandung. | Sales memilih kota. Tingkatannya kota, lokasi, lalu gudang: Rancamalang dan Soreang terhitung Bandung. Stok yang tampil adalah semua stok di kota itu. | Etalase, info stok, harga khusus, tempat ambil sendiri, pemilihan roll otomatis |
| Sales | 9 | Kunjungan dan prospek | Di HP hasil kunjungan selalu tercatat Lainnya, dua tahap prospek ditolak, dan prospek gagal dijadikan pelanggan. Belum ada jadwal, foto, atau pengingat. | Rencana kunjungan mingguan, hasil yang jelas, foto, jarak ke toko, dan tindak lanjut bertanggal. Prospek punya riwayat tahap dan alasan kalah. | Pelanggan, pesanan, KPI sales, data HR |
| Sales | 10 | Unduh Excel dan PDF | Excel ada di komputer. PDF dan tombol di HP belum ada. Untuk sales, unduhan retur dan pesanan khusus isinya kosong. | Tombol unduh Excel atau PDF di dasbor dan daftar, mengikuti tanggal dan saringan yang sedang dipakai. | Catatan siapa mengunduh apa tetap berjalan |
| Sales | 11 | Info stok untuk sales | Kartu barang sudah memisahkan barang datang untuk stok dan untuk pesanan. Layar stok belum. | Tiga angka: tersedia, dipesan, dan akan datang yang masih bebas. Barang datang yang sudah milik pesanan tidak dihitung. | Etalase, layar stok, Tanya KN, e-katalog |
| Sales | 12 | Form pesanan khusus | Enam langkah dengan lima kotak catatan. Judul dan deskripsi diisi dua kali, dan sebagian isinya tidak sampai ke divisi. | Satu form pendek: pelanggan, tanggal, lalu tiap barang dengan sumber, jumlah, warna, foto, dan satu catatan. Yang bisa diambil dari barang induk terisi sendiri. | Permintaan desain, contoh R&D, penawaran harga |
| Sales | 13 | Form retur | Alasan ditanya empat kali dan bukti tiga kali. Ada dua alur yang berbeda. | Satu alur: pilih roll, satu alasan per roll, foto. Sisanya diisi gudang dan QC. | Kebijakan retur, nota kredit, barang pengganti |
| Sales | 14 | Keep dan Pending | Satu pesanan bisa muncul di keduanya. Keep hanya bisa dilihat per pesanan. | Keep: barangnya ada dan ditahan, dengan sisa harinya. Pending: barangnya belum ada, dengan perkiraan datang. Keduanya bisa dilihat per barang atau per pesanan. | Info stok, peringatan tahanan hampir habis, pembagian barang datang |
| Sales | 15 | Rincian pelanggan | Di komputer lengkap. Di HP tidak ada surat jalan, isi pesanan, harga khusus, dan titipan. Angka Belum lunas di HP salah. | Isi HP disamakan dengan komputer. Ditambah tren belanja, barang yang sering dibeli, dan kapan terakhir belanja. | Piutang, harga khusus, kunjungan |
| Sales | 16 | Titik warna di etalase | Titiknya sudah dibuat, tetapi kode warnanya kosong pada 268 dari 268 barang berwarna di data uji. | Kode warna diisi sekaligus dengan mencocokkan Pustaka Warna, sisanya dipilih sekali oleh MD. Titik juga tampil di kartu etalase. | Impor barang, Pustaka Warna, e-katalog |
| Sales | 17 | Warna di luar pustaka | Hanya bisa memilih dari Pustaka Warna. | Tiga cara: pustaka, kode Pantone, atau pilih sendiri. Warna pustaka yang paling mirip ikut ditunjukkan. | Permintaan desain dan labdip. Warna baru masuk pustaka setelah labdip disetujui |
| Gudang | 1 | Gudang tanpa batas PT | Daftar tugas sudah lintas PT. Stok, roll, QC, retur, dan dasbor masih mengikuti PT yang dipilih, dan opname tidak bisa dibuat dalam mode Semua PT. | Orang gudang hanya memilih gudang. Semua barang di gudang itu terlihat apa pun PT-nya, dan opname cukup sekali. Kepemilikan, nilai persediaan, dan jurnal tetap dipisah per PT oleh sistem. | Penerimaan, rak, transfer, QC, retur, opname, RFID, akses akun gudang |
| Gudang | 2 | Saringan barang kirim | Belum ada saringan tanggal kirim, terlambat, kurir, atau kota tujuan. | Hari ini, terlambat, besok, dan ambil sendiri. Lalu kurir, kota tujuan, dan armada. | Saringan kurir lengkap setelah rencana kirim jadi di gelombang 4 |
| Gudang | 3 | Printer tidak dibatasi gudang | Printer terikat ke gudang tempat roll berada. Di data uji hanya satu gudang yang punya printer. | Semua gudang bisa memilih printer mana pun. Kalau printernya mati, cetakan mengantre atau dipindah ke printer lain. | Antrean cetak, izin memakai printer |
| Gudang | 4 | Cetak ulang label | Ditolak karena tiga sebab, lihat daftar kerusakan. Di antrean cetak tidak ada tombol cetak ulang per barang. | Pilih satu label atau beberapa, pilih printer, cetak. Label lama baru dimatikan setelah label baru keluar. | Tag RFID: satu nomor tidak pernah dicetak dua kali |
| Logistik | 1 | Kurir, ongkir, dan surat jalan | Satu pesanan sudah bisa dikirim beberapa kali. Ongkir hanya dicatat, belum menjadi nota, faktur, atau hutang ke ekspedisi. Satu truk hanya bisa membawa barang satu PT. | Ada daftar kurir. Ongkir ditanggung pelanggan atau KN, lengkap dengan nota dan jurnalnya. Satu keberangkatan bisa banyak armada: tiap armada membawa surat jalannya sendiri, ditambah satu rekap total. | Faktur, hutang ekspedisi, laba per pesanan, aplikasi sopir |
| Tambahan | 1 | WorkHub | Tugas berulang, notifikasi, dan antrean persetujuan sudah ada, tetapi terpisah-pisah. | Satu kotak kerja: tugas otomatis dari dokumen, tugas manual, obrolan di dokumen, kanal tim, dan asisten AI. | Bekalnya disiapkan mulai gelombang 2 |
| Tambahan | 2 | Info pengiriman retur | Posisi roll retur sudah tercatat, tetapi tidak tampil di HP. Tidak ada perkiraan tiba, dan sales tidak diberi tahu saat barangnya diterima. | Satu garis perjalanan: diambil, diterima gudang mana, dikirim ke mana dengan kurir dan resi apa, diperiksa, selesai. Berlaku juga untuk retur ke pemasok dan antar PT. | Aplikasi sopir, gudang tujuan, nota kredit |
| Tambahan | 3 | Satu lot atau campur | Aturan per toko sudah ada, dan pemilihan roll otomatis mengikutinya. Sisa pending, pilih roll manual, dan ganti roll belum. | Aturan berlaku di semua jalan keluar barang. Kalau satu lot tidak cukup, pilihannya: tunggu, bagi kiriman per lot, atau minta persetujuan toko. | Keep, pending, ganti roll, rencana kirim, surat jalan |
