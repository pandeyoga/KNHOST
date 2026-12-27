# Logistik dan pengiriman: semua fitur dan kekurangannya

> **Ditampung, 27 Des 2026. Laporan saja, tidak ada kode yang diubah.** 187 aktivitas diperiksa dari pesanan sampai laporan, dijalankan di salinan data
> contoh sebagai sales, Admin Sales, Admin Gudang, petugas gudang, sopir, dan Finance. Yang tidak dicoba: kiriman tanpa sinyal, WhatsApp
> sungguhan, faktur pajak ongkir, dan resi ekspedisi yang sebenarnya.

## Ringkasan

| Kelompok | Aktivitas | Jalan | Ada catatan | Rusak | Belum ada |
|---|---|---|---|---|---|
| Pilihan kirim oleh sales | 10 | 6 | 4 | 0 | 0 |
| Sinkron sales dan logistik | 11 | 4 | 3 | 4 | 0 |
| Layar logistik | 7 | 5 | 1 | 0 | 1 |
| Perjalanan dan muat | 18 | 7 | 3 | 7 | 1 |
| Armada dan sopir | 5 | 3 | 2 | 0 | 0 |
| Surat jalan dan cetakan | 8 | 4 | 3 | 1 | 0 |
| Perjalanan sopir | 20 | 6 | 7 | 1 | 6 |
| Memantau di komputer | 8 | 3 | 3 | 1 | 1 |
| Pelacakan dan riwayat | 12 | 3 | 5 | 2 | 2 |
| Kurir luar | 4 | 1 | 2 | 0 | 1 |
| Ambil sendiri | 3 | 1 | 2 | 0 | 0 |
| Gagal kirim dan barang kembali | 6 | 2 | 1 | 2 | 1 |
| Kabar dan keterlihatan | 7 | 2 | 0 | 3 | 2 |
| Pelacakan retur | 10 | 7 | 1 | 2 | 0 |
| Ongkir ekspedisi | 15 | 6 | 3 | 4 | 2 |
| Biaya armada sendiri | 6 | 2 | 1 | 1 | 2 |
| Ongkir ditanggung pelanggan | 6 | 3 | 2 | 1 | 0 |
| Data ekspedisi (master) | 5 | 1 | 1 | 2 | 1 |
| Ongkir retur | 2 | 0 | 1 | 1 | 0 |
| Laporan dan unduhan | 9 | 3 | 2 | 2 | 2 |
| Pengaturan logistik | 5 | 4 | 1 | 0 | 0 |
| Kiriman selain penjualan | 7 | 1 | 4 | 0 | 2 |
| Hak akses | 3 | 2 | 1 | 0 | 0 |
| **Jumlah** | **187** | **76** | **53** | **34** | **24** |

## Jawaban atas empat pertanyaan pemilik

**1. Apakah pengiriman sudah sinkron dengan cara pengambilan yang dipilih sales?** Sebagian besar ya. Pilihan sales (armada KN, ekspedisi tertentu, ambil
sendiri, alamat, tanggal, dibagi beberapa kiriman) sampai ke Rencana kirim, tugas gudang, dan surat jalan, dan logistik bisa mengubahnya dengan
alasan yang dikabarkan ke sales. **Yang putus:** begitu kirimannya sudah masuk truk, perubahan lewat "Ubah pesanan" tidak sampai ke truknya (LG-015,
LG-016), dan logistik tidak dikabari (LG-119). "Kurir pelanggan" ada di sales tetapi tidak ada di logistik (LG-017).

**2. Biaya kirim armada sendiri dan ekspedisi?** Keduanya diketik tangan. Tagihan ekspedisi, pembayaran, jurnal, dan nota ke pelanggan berjalan benar.
**Yang kurang:** tarif per kota atau berat tidak ada (LG-135, LG-146), sales tidak melihat perkiraan (LG-136), selisih perkiraan dan nyata tidak
tampil (LG-137), satu nota kurir tidak bisa untuk banyak kiriman (LG-140), BBM dan tol tidak tersambung ke kiriman maupun kas (LG-147).
Menagih ongkir ke pelanggan memang sengaja dimatikan sampai konsultan pajak menjawab (LG-153, LG-156).

**3. Master ekspedisi?** **Sudah ada**: Pengiriman › Ekspedisi. Isinya nama, layanan dan lama kirim, kontak, telepon, pemasok terkait, catatan, aktif atau
nonaktif. Dipakai di pesanan, Rencana kirim, dan Perjalanan. **Belum ada:** tarif, kota layanan, rekening, tautan cek resi (LG-158); dan tiga layar
masih mengetik nama ekspedisi bebas (LG-160).

**4. Tracking dan riwayat?** **Sudah ada**: tahap disiapkan sampai diterima atau gagal, dengan jam, orang, foto, dan nama penerima; sales, Admin Sales,
gudang, manajer, dan Finance bisa melihatnya. **Yang kurang:** resi dicek manual di situs ekspedisi (LG-095), pelanggan tidak bisa melacak sendiri
(LG-096), tidak ada rekap per sopir, truk, atau ekspedisi (LG-093), riwayat roll tidak menyebut truk dan resinya (LG-094), dan kiriman gagal hilang
dari riwayat bila surat jalannya dibatalkan (LG-099).

## Pola di baliknya

1. **Dua pintu untuk satu perubahan.** Kiriman bisa diubah dari bagian Kiriman (benar) dan dari "Ubah pesanan" (truk tidak ikut).
2. **Status pesanan bisa mendahului barangnya.** "Tandai diterima" tidak melihat apakah kirimannya gagal atau masih di jalan (LG-111, LG-112).
3. **Satu pesanan di dua mobil belum matang**: pembagian roll, cek muat, dan tanggalnya masih memikirkan satu mobil (LG-020, LG-029, LG-032, LG-035).
4. **Kegagalan tidak mengabari orang yang harus bertindak** (LG-070, LG-109, LG-114).
5. **Biaya kirim dicatat di tempat yang tidak saling mencocokkan** (LG-141, LG-147, LG-162, LG-164).

## Yang paling berat

| No | Aktivitas | Yang terjadi | Bukti | Usul |
|---|---|---|---|---|
| LG-015 | Kiriman yang sudah masuk truk diganti menjadi ambil sendiri dari Ubah pesanan | Truk disiapkan untuk barang yang tidak jadi dikirim, lalu buntu: tidak bisa berangkat dan tidak bisa dibatalkan sebelum surat jalannya dibatalkan. Perubahan yang sama lewat Atur kiriman (KSC/SO-00121, JLN-00010) benar: dikeluarkan dari truk dan logistik dikabari. | KSC/SO-00116 sudah di JLN-00008 lalu sales memilih Ambil sendiri: langsung berlaku, barang tetap tercantum di truk, logistik tidak dikabari. Layar truk menulis "Semua surat jalan sudah terbit. Truk siap berangkat" untuk barang yang akan diambil pelanggan; tombol Berangkat menolak "Surat jalan belum terbit" padahal SJ-00056 sudah terbit; membatalkan perjalanan ditolak "Surat jalan sudah terbit". | Ubah pesanan harus memakai aturan yang sama dengan bagian Kiriman: keluarkan dari truk, kembalikan ke Menunggu, kabari logistik. |
| LG-016 | Alamat dan tanggal kiriman yang sudah masuk truk diganti dari Ubah pesanan | Barang bisa dikirim 4 hari lebih awal dari permintaan, dan rute truk disusun untuk kota yang salah, tanpa ada yang diberi tahu. | KSC/SO-00118 di JLN-00009 (31 Des, Bandung) diubah sales menjadi Jakarta Pusat tanggal 4 Jan: truk tetap 31 Des, tidak ada kabar ke logistik. Daftar Perjalanan tetap menulis tujuan Kota Bandung, sedangkan surat jalan SJ-00057 dan layar sopir menulis Jakarta Pusat; SJ mencatat 4 Jan, pengiriman LG-00022 mencatat 31 Des. | Sama dengan baris di atas; keputusan logistik harus gugur dan ditinjau ulang. |
| LG-029 | Satu jenis kain dibagi ke dua mobil | Sistem membagi roll sendiri menurut angka yard yang diketik, padahal panjang roll tidak pernah pas. Layar tidak punya pilihan roll mana naik mobil mana. Barang tertinggal di gudang atau mobil tidak bisa berangkat. | 2 dari 2 percobaan bermasalah. SO-00111, 200 yard dibagi 100 dan 100: mobil 1 terisi 98,2, mobil 2 hanya 50,99, roll 50,81 yard tertinggal tanpa mobil. SO-00114, 100 yard dibagi 50 dan 50: mobil 1 terisi 49,29, mobil 2 tidak mendapat apa pun. | Di layar perjalanan, pilih roll per mobil; menurut kode, server sudah bisa menerimanya. |
| LG-032 | Petugas mencocokkan roll saat memuat bila satu pesanan naik dua mobil | Petugas bisa menaikkan semua roll ke mobil pertama tanpa peringatan; isi mobil jadi tidak sama dengan surat jalannya. | Untuk KSC/SO-00114 layar Muat menulis "Armada D 1290 ABC, 100 yard", padahal mobil itu hanya membawa 50; mobil kedua tidak disebut. Pemeriksaan muat dihitung per kiriman, bukan per mobil. | Pilih mobil dulu, lalu pindai roll hanya untuk mobil itu. |
| LG-035 | Sopir membaca di gudang mana saja barang harus diambil | Sopir bisa melewatkan dua gudang; barang tertinggal. | JLN-00004 memuat barang di Jakarta, Soreang, dan Rancamalang, tetapi HP sopir, rincian, dan rekap hanya menyebut satu gudang. Semula Jakarta, lalu berubah menjadi Soreang setelah satu surat jalan dibatalkan. | Tampilkan semua gudang jemput beserta barangnya, berurutan. |
| LG-111 | Menandai pesanan diterima padahal kirimannya gagal | Barang masih di truk atau gudang, tetapi sistem menganggap pelanggan sudah menerimanya. Tombol "Tandai Diterima (Selesai)" besar dan biru, dan bagian atas layarnya tidak menyebut kirimannya gagal. | SO-00058: sopir mencatat gagal kirim (toko tutup). Admin Sales tetap bisa menandai diterima: 20 roll, 1.006,94 yard menjadi Terkirim, pesanan Selesai, tagihan 27.942.585 tetap penuh. Kirim ulang lalu ditolak ("semua barangnya sudah diterima") dan pesanan hilang dari Rencana kirim. Contoh lain di data awal: SO-00077. | Tolak tombol ini selama ada kiriman yang masih di jalan atau gagal; minta bukti untuk yang tanpa kiriman. |
| LG-112 | Barang yang ditandai diterima, gagal, lalu surat jalannya dibatalkan | Satu roll hilang dari stok, nilai persediaan di buku tidak cocok dengan rollnya, dan pesanan tertutup tanpa barang maupun uang. Tidak ada peringatan. | SO-00041: ditandai diterima saat ekspedisi masih jalan, lalu gagal, lalu SJ-00049 dibatalkan. Hasilnya: penjualan 1.414.973 dan HPP 917.820 dibalik, mutasi menulis +50,99 yard, tetapi roll RL-15865 tetap "Terkirim" dan stok tidak bertambah. Pesanan tetap Selesai tanpa tagihan. Kirim lagi ditolak ("tidak lagi milik order ini"). | Batal surat jalan harus menolak bila rollnya sudah Terkirim, atau mengembalikan roll dan status pesanannya sekaligus. |
| LG-140 | Mencatat satu nota kurir untuk banyak kiriman | Kurir biasanya menagih mingguan atau bulanan dalam satu nota. Finance terpaksa mengarang nomor nota. | Nota JNE-INV-1201 dipakai untuk kiriman kedua ditolak: "sudah pernah ditagihkan". Satu truk dua PT juga ditolak, karena nomor JNE-INV-1301 sudah dipakai PT Sukacita. Baru berhasil sesudah nomornya diakali menjadi .../CST (VB-00055). | Beri tombol "Gabungkan ke satu tagihan": pilih beberapa catatan ongkir, satu nomor nota. Untuk truk beberapa PT, nomor yang sama boleh di PT berbeda. |
| LG-162 | Membayar ongkir kiriman retur ke Rancamalang | Pembukuan mengurangi Kas Kecil tanpa ada pengeluaran kas, jadi hitung kas selalu berbeda dari pembukuan. Mirip temuan lama SL-11. | Ongkir KSC/KRT-00009 diubah dari 120.000 ke 200.000: Kas Kecil di pembukuan turun Rp 80.000, saldo buku kas kecil tidak berubah. Selisih yang terkumpul Rp 1.070.000, persis jumlah semua ongkir kiriman retur (saldo kas 39.478.503, pembukuan 38.408.503). | Bayar ongkir retur lewat pintu yang sama dengan ongkir penjualan: pengeluaran kas kecil atau tagihan kurir. |

## Semua temuan

Nomor di kolom pertama tetap, dipakai saat memutuskan mana yang dikerjakan.

### Pilihan kirim oleh sales

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| LG-007 | Memilih cara kirim pada pesanan khusus | Sales, Admin Sales | Jalan, ada catatan, sedang | Pelanggan pesanan khusus yang mau ambil sendiri atau minta ekspedisi tertentu tidak bisa dicatat sejak awal. Logistik hanya melihat perkiraan 21 Jan, bukan tanggal yang diminta pelanggan. | Tambahkan pilihan kiriman yang sama dengan checkout, dan tampilkan tanggal diminta di samping perkiraan. |
| LG-006 | Mengganti kurir, ekspedisi, atau penanggung ongkir lewat Ubah pesanan | Sales, Admin Sales | Jalan, ada catatan, ringan | Ada dua pintu untuk mengubah pengiriman, isinya berbeda dan akibatnya juga berbeda (lihat baris truk pada Sinkron sales dan logistik). | Pakai satu pintu saja: bagian pengiriman di Ubah pesanan membuka isian Kiriman yang sama. |
| LG-009 | Meminta kurir atau ekspedisi untuk sampel | Sales, Admin Sales | Jalan, ada catatan, ringan | Sampel biasanya justru dikirim lewat ekspedisi, tetapi sales tidak bisa memintanya atau mencatat siapa yang menanggung ongkirnya. | Tampilkan pilihan kurir yang sama pada checkout sampel. |
| LG-010 | Memilih kirim atau ambil saat menjual kain BS | Admin Gudang, Sales | Jalan, ada catatan, ringan | Permintaan kurir baru bisa diisi sesudah pesanan jadi, lewat bagian Kiriman. | Pakai isian kiriman yang sama dengan checkout. |

### Sinkron sales dan logistik

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| LG-015 | Kiriman yang sudah masuk truk diganti menjadi ambil sendiri dari Ubah pesanan | Sales, Admin Sales | Rusak, berat | Truk disiapkan untuk barang yang tidak jadi dikirim, lalu buntu: tidak bisa berangkat dan tidak bisa dibatalkan sebelum surat jalannya dibatalkan. Perubahan yang sama lewat Atur kiriman (KSC/SO-00121, JLN-00010) benar: dikeluarkan dari truk dan logistik dikabari. | Ubah pesanan harus memakai aturan yang sama dengan bagian Kiriman: keluarkan dari truk, kembalikan ke Menunggu, kabari logistik. |
| LG-016 | Alamat dan tanggal kiriman yang sudah masuk truk diganti dari Ubah pesanan | Sales, Admin Sales | Rusak, berat | Barang bisa dikirim 4 hari lebih awal dari permintaan, dan rute truk disusun untuk kota yang salah, tanpa ada yang diberi tahu. | Sama dengan baris di atas; keputusan logistik harus gugur dan ditinjau ulang. |
| LG-017 | Pelanggan mengirim kurirnya sendiri untuk mengambil barang | Sales, Admin Gudang | Rusak, sedang | Pilihan ini ada di sales tetapi tidak ada pasangannya di logistik. Petugas harus mengarang nomor resi atau mengubahnya menjadi ambil sendiri, dan nama kurir yang membawa barang tidak tercatat. | Tambahkan cara serah Kurir pelanggan: nama kurir, nomor kendaraan, foto, dan kode ambil seperti pada ambil sendiri. |
| LG-020 | Logistik menggeser tanggal truk kedua dari kiriman yang dibagi ke dua truk | Admin Gudang | Rusak, sedang | Pelanggan dijanjikan tanggal yang salah untuk sebagian barangnya. Kiriman utuh mewajibkan alasan dan mengabari sales, kiriman yang dibagi tidak. | Berlakukan aturan alasan dan kabar yang sama; tampilkan tanggal per mobil. |
| LG-018 | Surat jalan yang belum diangkut memperlihatkan kurir pilihan sales | Admin Gudang | Jalan, ada catatan, sedang | Bila pengiriman dibuat lewat tombol ini (bukan lewat Perjalanan), pilihan ekspedisi sales tidak terlihat sehingga bisa salah kurir. | Isi otomatis dari pilihan sales dan pilih ekspedisi dari data Ekspedisi. |
| LG-019 | Sales melihat perkiraan ongkir, penanggungnya, dan nomor resi kiriman | Sales, Admin Sales | Jalan, ada catatan, sedang | Sales tidak bisa memeriksa ulang ongkir yang sudah dijanjikan ke pelanggan. | Tampilkan ongkir, penanggung, dan resi pada tiap kiriman. |
| LG-021 | Pesanan ekspedisi diganti menjadi ambil sendiri lewat Ubah pesanan | Sales, Admin Sales | Jalan, ada catatan, ringan | Angka ongkir lama masih menempel pada barang yang diambil sendiri. Belum terbukti sampai tertagih. | Kosongkan kurir dan ongkir saat cara berubah menjadi ambil sendiri. |

### Layar logistik

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| LG-023 | Melihat rencana kirim dan menyusun perjalanan dari HP | Admin Gudang, Petugas gudang | Belum ada, sedang | Kepala gudang di lantai gudang harus kembali ke komputer untuk melihat atau mengubah rencana truk. | Tambahkan daftar perjalanan hari ini di HP gudang, minimal untuk dilihat. |
| LG-028 | Membaca urutan kejadian pengiriman pada pesanan | Sales, Admin Sales | Jalan, ada catatan, sedang | Jam selisih 7 jam dan surat jalan tidak lengkap, jadi menyesatkan saat menjawab pelanggan. | Tulis jam WIB dan sebut semua surat jalan. |

### Perjalanan dan muat

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| LG-029 | Satu jenis kain dibagi ke dua mobil | Admin Gudang, Petugas gudang | Rusak, berat | Sistem membagi roll sendiri menurut angka yard yang diketik, padahal panjang roll tidak pernah pas. Layar tidak punya pilihan roll mana naik mobil mana. Barang tertinggal di gudang atau mobil tidak bisa berangkat. | Di layar perjalanan, pilih roll per mobil; menurut kode, server sudah bisa menerimanya. |
| LG-032 | Petugas mencocokkan roll saat memuat bila satu pesanan naik dua mobil | Petugas gudang | Rusak, berat | Petugas bisa menaikkan semua roll ke mobil pertama tanpa peringatan; isi mobil jadi tidak sama dengan surat jalannya. | Pilih mobil dulu, lalu pindai roll hanya untuk mobil itu. |
| LG-035 | Sopir membaca di gudang mana saja barang harus diambil | Sopir | Rusak, berat | Sopir bisa melewatkan dua gudang; barang tertinggal. | Tampilkan semua gudang jemput beserta barangnya, berurutan. |
| LG-031 | Membaca keadaan mobil kedua | Admin Gudang | Rusak, sedang | Petugas tidak tahu apa yang harus dilakukan. | Tulis satu keadaan per mobil: "Belum ada roll untuk mobil ini". |
| LG-040 | Mobil mogok di tengah jalan lalu diganti | Admin Gudang | Rusak, sedang | Bila mobil mogok, catatan mobil dan sopir yang benar-benar mengantar tidak bisa dibetulkan. | Sediakan Ganti mobil atau sopir di jalan dengan alasan, riwayat lama tetap tersimpan. |
| LG-041 | Truk masih di gudang tetapi tanggalnya mundur sesudah surat jalan terbit | Admin Gudang | Rusak, sedang | Logistik seharusnya bisa mengubah sampai truk berangkat. Sekarang semua surat jalan harus dibatalkan dulu, dan pesan galatnya tidak benar. | Izinkan ganti tanggal dengan alasan selama truk belum berangkat. |
| LG-044 | Membetulkan nomor resi sesudah berangkat | Admin Gudang | Rusak, sedang | Pelanggan bisa diberi nomor resi yang salah. | Simpan resi di satu tempat, atau ubah keduanya sekaligus. |
| LG-037 | Peringatan bila muatan melebihi daya angkut | Admin Gudang | Belum ada, sedang | Mobil bisa disusun kelebihan muatan dan baru ketahuan saat memuat. | Isi kapasitas sebagai angka (kg dan roll), beri peringatan, jangan menolak. |
| LG-030 | Menyelesaikan roll yang tertinggal | Admin Gudang | Jalan, ada catatan, sedang | Bisa diselesaikan, tetapi caranya tidak ditunjukkan layar dan pelanggan menandatangani dua surat untuk satu mobil. | Selesai bila roll bisa dipilih per mobil; gabungkan surat jalan satu mobil satu tujuan. |
| LG-043 | Petugas satu PT mencoba mengubah truk bersama | Petugas gudang | Jalan, ada catatan, ringan | Penolakannya wajar, kalimatnya menyesatkan. | Ganti: "Truk ini memuat barang beberapa PT. Minta Admin Gudang mengubahnya." |
| LG-046 | Lupa mengisi nama pengambil | Petugas gudang | Jalan, ada catatan, ringan | Kalimat Inggris bisa membingungkan petugas. | Pesan Indonesia: "Isi nama pengambil." |

### Armada dan sopir

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| LG-049 | Menandai kendaraan Perawatan saat sudah dijadwalkan | Admin Gudang | Jalan, ada catatan, sedang | Masalah baru ketahuan saat barang sudah dimuat. | Saat menandai Perawatan, sebutkan perjalanan yang terdampak. |
| LG-051 | Mencatat kilometer dan perjalanan kendaraan | Admin Gudang | Jalan, ada catatan, ringan | Lihat 2.json. | Lihat 2.json. |

### Surat jalan dan cetakan

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| LG-055 | Kotak "Kepada Yth" menyebut toko pembeli | Petugas gudang | Rusak, sedang | Penerima, ekspedisi, dan bagian tagihan tidak tahu surat ini milik toko mana. | Cetak nama toko, lalu "u.p." nama penerima. |
| LG-054 | Rincian barang yang belum terkirim | Admin Gudang | Jalan, ada catatan, sedang | Barang tertinggal tampak seperti belum dikerjakan. | Bedakan: belum diambil, sudah diambil belum dimuat, menunggu potong. |
| LG-056 | Kolom tanda tangan sesuai pengangkut | Petugas gudang | Jalan, ada catatan, ringan | Label kurang tepat untuk ekspedisi. | Tulis "Petugas ekspedisi". |
| LG-059 | Menandatangani surat jalan di layar dan mengirimnya lewat WhatsApp | Petugas gudang, Admin Gudang | Jalan, ada catatan, ringan | Belum diuji. | Uji terpisah. |

### Perjalanan sopir

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| LG-070 | Logistik dan gudang diberi tahu ada kiriman gagal | Admin Gudang, petugas gudang | Rusak, sedang | Orang yang harus menerima barangnya kembali dan mengatur kirim ulang tidak tahu, kecuali membuka Meja Gudang. | Tambahkan Admin Gudang dan petugas gudang asal ke penerima kabar gagal kirim. |
| LG-061 | Sopir diberi tahu saat mendapat tugas atau tugasnya diubah | Sopir | Belum ada, sedang | Sama dengan GD-456. Sopir harus membuka aplikasi sendiri untuk tahu ada tugas, atau tugasnya dicabut. | Kirim pemberitahuan ke sopir saat ditugaskan, diganti, atau perjalanannya dibatalkan. |
| LG-067 | Pelanggan menerima sebagian roll dan menolak sisanya di tempat | Sopir | Belum ada, sedang | Roll yang ditolak tercatat sudah diterima dan ditagih sampai ada yang membuat retur. Tidak ada yang diberi tahu. | Di layar serah terima, sopir memilih roll yang ditolak dan alasannya; sistem membuat returnya dan mencatat rollnya masih di truk. |
| LG-071 | Sopir mencatat uang tunai atau giro yang diterima saat mengantar | Sopir | Belum ada, sedang | Bila sopir pernah membawa pulang uang pelanggan, uang itu tidak tercatat sampai Finance menerimanya. | Tanyakan ke pemilik apakah sopir boleh menerima uang. Bila ya, catat jumlah dan fotonya per tujuan, lalu Finance mengesahkan saat disetor. |
| LG-073 | Mengganti sopir atau truk di tengah jalan pada perjalanan (cara utama) | Admin Gudang | Belum ada, sedang | Truk mogok atau sopir sakit di jalan: sopir pengganti tidak bisa mencatat serah terima, harus petugas gudang yang mencatatkan. | Izinkan ganti sopir dan truk pada perjalanan yang sudah berangkat, dengan alasan. |
| LG-076 | Membetulkan "Terkirim" yang tertekan keliru | Admin Gudang | Belum ada, sedang | Salah tekan di HP hanya bisa dibetulkan dengan membuat retur yang tidak pernah terjadi. | Beri Admin Gudang tombol "Batalkan tanda terima" dengan alasan, selama belum ada retur atau pembayaran. |
| LG-068 | Jalan memutar: sales membuat retur untuk roll yang ditolak | Sales, manajer, gudang | Jalan, ada catatan, sedang | Sampai dipindai gudang, posisinya tertulis "Di pelanggan, jadwalkan penjemputan", padahal rollnya sudah di truk kita. | Beri pilihan "barangnya sudah dibawa sopir" saat retur dibuat. |
| LG-072 | Mengganti sopir di tengah jalan pada pengiriman satuan | Admin Gudang | Jalan, ada catatan, sedang | Nama sopir lama hilang dari kiriman; riwayat tidak menyebut dari siapa ke siapa. | Tulis "Sopir diganti dari A ke B" di riwayat dan simpan sopir sebelumnya supaya tetap bisa dicari. |
| LG-075 | Satu pengiriman untuk dua toko, dibuat lewat tombol Buat pengiriman | Admin Gudang, sopir | Jalan, ada catatan, sedang | Toko kedua tercatat menerima barang tanpa bukti terima miliknya. Bila satu toko gagal, keduanya ikut gagal. | Arahkan kiriman beberapa toko ke Susun perjalanan (di sana buktinya per toko), dan tolak pengiriman gabungan beda pelanggan. |
| LG-077 | Foto, tiba, dan serah terima saat tidak ada sinyal | Sopir | Jalan, ada catatan, sedang | Sama dengan GD-308. Sudah diketahui: catatan sopir gagal tersimpan tanpa sinyal walau pita menulis "dikirim otomatis". | Lihat temuan sebelumnya. |
| LG-066 | Penerima menandatangani di layar HP sopir | Sopir, pelanggan | Belum ada, ringan | Bukti terima digital hanya foto, dan isi fotonya tidak diperiksa siapa pun. | Tambah kolom tanda tangan jari (tidak wajib). |
| LG-065 | Nama penerima terisi sendiri dari nama kontak toko | Sopir | Jalan, ada catatan, ringan | Bila yang menerima satpam atau karyawan, bukti terima tetap mudah tertulis atas nama pemilik toko. | Kosongkan kolomnya dan tampilkan nama kontak sebagai pilihan sekali sentuh. |
| LG-074 | Dua pesanan ke toko yang sama dalam satu perjalanan | Sopir | Jalan, ada catatan, ringan | Sopir harus mencatat tiba, memotret, dan mengisi nama dua kali di toko yang sama. Dirancang begitu: satu bukti terima per pesanan. | Gabungkan tampilannya per alamat, simpan buktinya ke semua pesanan di alamat itu. |
| LG-078 | Sopir, sales, dan logistik berkirim pesan di kiriman dan perjalanan | Sopir, sales, Admin Gudang | Jalan, ada catatan, ringan | Pesan kiriman tidak tampil di obrolan pesanan yang biasa dibuka sales. | Tampilkan pesan kiriman juga di obrolan pesanannya. |

### Memantau di komputer

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| LG-080 | Melihat surat jalan yang belum dibuatkan pengiriman | Admin Gudang | Rusak, sedang | Antrean sungguhan tenggelam, dan barang yang sudah diterima bisa dibuatkan pengiriman lagi. | Keluarkan surat jalan milik pesanan yang sudah Selesai dari antrean dan hitungannya. |
| LG-085 | Laporan berapa kiriman yang tiba tepat waktu, per sopir atau ekspedisi | Admin Gudang, pemilik | Belum ada, sedang | Pemilik tidak bisa menilai ekspedisi atau sopir mana yang sering terlambat atau gagal. | Simpan selisih hari perkiraan dan nyata, lalu tampilkan per ekspedisi, sopir, dan kota. |
| LG-081 | Kiriman gagal terlihat di halaman pertama Pengiriman | Admin Gudang | Jalan, ada catatan, sedang | Kiriman gagal hanya terlihat di tab Rencana kirim dan di bagian bawah Meja Gudang, bercampur dengan yang sudah terkirim. | Tambah kartu "Gagal kirim" (angkanya sudah dihitung server) dan masukkan gagal ke "Belum selesai". |
| LG-083 | Melihat titik posisi truk di peta | Admin Gudang, sales | Jalan, ada catatan, ringan | Posisi hanya berubah bila sopir mencatatnya; bukan pelacakan langsung. Dirancang begitu. |  |
| LG-086 | Mengisi tanggal diterima | Petugas gudang, sopir | Jalan, ada catatan, ringan | Tanggal di masa depan tidak ditolak. | Tolak tanggal di masa depan atau sebelum berangkat. |

### Pelacakan dan riwayat

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| LG-097 | Mengunduh riwayat pengiriman | Admin Gudang, sales, Admin Sales, manajer | Rusak, sedang | Laporan yang diunduh per tanggal tampak tanpa kegagalan. Berkasnya juga tidak memuat nomor surat jalan, penerima, alasan gagal, dan biaya; jamnya bukan WIB dan cara kirim ditulis "own_fleet". | Pakai tanggal yang sama dengan layar, dan tambahkan kolom yang hilang. |
| LG-099 | Mencari kiriman gagal yang surat jalannya kemudian dibatalkan | Admin Gudang, manajer | Rusak, sedang | Jumlah kegagalan kirim di laporan lebih kecil dari kenyataan. | Masukkan yang dibatalkan ke Riwayat dan tetap hitung gagalnya; tampilkan nomor surat jalan lamanya. |
| LG-095 | Mengecek nomor resi | Admin Gudang, sales | Belum ada, sedang | Untuk menjawab pelanggan, resi harus disalin ke situs ekspedisi satu per satu. | Mulai dari tautan lacak per ekspedisi (alamat situs disimpan di data ekspedisi). |
| LG-093 | Melihat riwayat kiriman satu sopir, satu truk, atau satu ekspedisi | Admin Gudang, manajer | Jalan, ada catatan, sedang | Tidak ada saringan sopir, truk, atau ekspedisi, dan tidak ada rekap (jumlah kirim, gagal, lama, biaya) per masing-masing. | Tambah saringan sopir, kendaraan, dan ekspedisi, serta tab riwayat di kartu armada dan ekspedisi. |
| LG-094 | Melihat riwayat pengiriman satu roll | Gudang, sales | Jalan, ada catatan, sedang | Riwayat roll tidak menyebut nomor surat jalan, truk, sopir, resi, penerima, maupun gagal kirimnya; hanya nomor pesanan. | Tambahkan baris dimuat, berangkat, gagal, dan diterima dari pengirimannya. |
| LG-096 | Pelanggan melacak sendiri kirimannya | Pelanggan | Belum ada, ringan | Semua pertanyaan "barang saya di mana" jatuh ke sales. | Tautan lacak sederhana per surat jalan yang bisa dikirim lewat WhatsApp. |
| LG-090 | Riwayat kejadian mudah dibaca | Sales, Admin Gudang | Jalan, ada catatan, ringan | Sulit dibaca petugas; perubahan resi dan sopir tidak menyebut nilai lama dan barunya. | Terjemahkan dan tulis nilai lama serta barunya. |
| LG-092 | Melihat semua surat jalan satu pelanggan | Sales, Admin Sales | Jalan, ada catatan, ringan | Surat jalan yang sudah dibatalkan (SJ-00049) tampil "Belum diangkut". Sopir, resi, dan penerima tidak ada di daftar ini. | Tulis "Dibatalkan" dan tambah tautan ke pengirimannya. |
| LG-098 | Menyaring riwayat menurut tanggal | Admin Gudang, manajer | Jalan, ada catatan, ringan | Kiriman yang selesai sebelum jam 7 pagi masuk ke tanggal kemarin. | Hitung tanggalnya memakai jam WIB. |

### Kurir luar

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| LG-103 | Mencatat paket hilang atau rusak di tangan ekspedisi dan menagih gantinya | Admin Gudang, Finance | Belum ada, sedang | Tidak ada catatan kerugian dan tidak ada klaim ke ekspedisi. Bila surat jalannya dibatalkan, roll yang hilang malah kembali menjadi stok. | Tambah hasil "Hilang/rusak di jalan": roll keluar dari stok, kerugian dibukukan, dan klaim ke ekspedisi dicatat sampai dibayar. |
| LG-101 | Membetulkan resi saat barang sudah di jalan | Admin Gudang | Jalan, ada catatan, ringan | Dua resi berbeda untuk barang yang sama; petugas bisa melacak nomor yang salah. | Ubah resi di satu tempat dan tolak pengosongan sesudah berangkat. |
| LG-102 | Mencatat barang sudah diterima lewat ekspedisi | Petugas gudang | Jalan, ada catatan, ringan | Untuk kiriman ekspedisi kita jarang punya foto serah terima, dan layar tidak menyebut bukti lain yang boleh dipakai. | Sebut di layar bahwa tangkapan layar status ekspedisi boleh dipakai sebagai bukti. |

### Ambil sendiri

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| LG-106 | Barang yang tidak kunjung diambil | Admin Gudang, sales | Jalan, ada catatan, sedang | Pesanan sudah "Dikirim" dan penjualannya sudah dicatat padahal barangnya masih di gudang. Pengingat otomatis tidak ditemukan. | Ingatkan sales sesudah beberapa hari (jumlah hari jadi pengaturan). |
| LG-105 | Kuasa pelanggan mengambil barang | Petugas gudang | Jalan, ada catatan, ringan | Bukti hanya nama dan kode. Pengantaran wajib foto, ambil sendiri tidak. | Wajibkan satu foto, seperti serah terima sopir. |

### Gagal kirim dan barang kembali

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| LG-111 | Menandai pesanan diterima padahal kirimannya gagal | Admin Sales, gudang | Rusak, berat | Barang masih di truk atau gudang, tetapi sistem menganggap pelanggan sudah menerimanya. Tombol "Tandai Diterima (Selesai)" besar dan biru, dan bagian atas layarnya tidak menyebut kirimannya gagal. | Tolak tombol ini selama ada kiriman yang masih di jalan atau gagal; minta bukti untuk yang tanpa kiriman. |
| LG-112 | Barang yang ditandai diterima, gagal, lalu surat jalannya dibatalkan | Admin Sales, Admin Gudang | Rusak, berat | Satu roll hilang dari stok, nilai persediaan di buku tidak cocok dengan rollnya, dan pesanan tertutup tanpa barang maupun uang. Tidak ada peringatan. | Batal surat jalan harus menolak bila rollnya sudah Terkirim, atau mengembalikan roll dan status pesanannya sekaligus. |
| LG-109 | Memastikan barang gagal benar-benar sudah kembali | Petugas gudang | Belum ada, sedang | Sistem menyatakan barang ada di gudang tanpa ada yang memeriksanya. Roll yang tertinggal atau tertukar tidak ketahuan. | Minta gudang memindai roll yang turun dari truk sebelum surat jalannya dibatalkan atau dikirim ulang. |
| LG-108 | Menjadwalkan ulang pengiriman satuan | Admin Gudang | Jalan, ada catatan, ringan | Tidak ada bukti muat untuk keberangkatan kedua, dan percobaan pertama tidak terhitung gagal. | Minta foto muat baru dan simpan jumlah percobaan kirim. |

### Kabar dan keterlihatan

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| LG-114 | Sales tahu dari awal layar bahwa kirimannya gagal | Sales, Admin Sales | Rusak, sedang | Sales bisa menjawab pelanggan bahwa barangnya sudah diterima. "Tahap sekarang" sebenarnya tahap berikutnya. | Tulis "Menunggu diterima pelanggan", dan tampilkan pita merah "Gagal kirim" di atas pesanan dan di daftarnya. |
| LG-115 | Membaca jam dikirim dan posisi di Perjalanan pesanan | Sales, Admin Sales | Rusak, sedang | Jam di layar sales mundur 7 jam; kiriman pagi bisa tampak bertanggal kemarin. | Pakai pemformat jam WIB yang sudah dipakai layar Pengiriman. |
| LG-119 | Logistik diberi tahu saat sales mengubah kiriman yang sudah ditetapkan | Admin Gudang | Rusak, sedang | Admin Gudang, yang menyusun perjalanan, baru tahu saat truknya sudah kosong. | Betulkan nama perannya menjadi warehouse_admin. |
| LG-118 | Pelanggan menerima kabar barang berangkat, resi, atau tiba | Pelanggan | Belum ada, sedang | Pelanggan harus bertanya ke sales. | Isi pesan WhatsApp dengan nomor surat jalan, truk atau resi, dan perkiraan tiba. Kirim otomatis menyusul bila WhatsApp resmi sudah aktif. |
| LG-117 | Sales diberi tahu saat barangnya berangkat | Sales | Belum ada, ringan | Sales tidak bisa memberi tahu toko untuk bersiap menerima, kecuali rajin membuka pesanan. | Kirim kabar singkat ke sales pemilik pesanan saat berangkat, berisi truk atau resi. |

### Pelacakan retur

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| LG-124 | Surat jalan pengembalian sesudah barangnya diserahkan | Admin Gudang | Rusak, sedang | Gudang diminta mengirim barang yang sudah kembali ke pelanggan. | Tandai surat jalan kembali sebagai sudah diterima bila sopir yang menyerahkan. |
| LG-128 | Gudang mencatat barang dikirim ke pemasok dan diterima kembali | Petugas gudang, Admin Gudang | Rusak, sedang | Sama dengan GD-352. Orang yang memegang barangnya tidak bisa mencatatnya; pelacakannya bergantung pada manajer. | Beri gudang izin tersendiri untuk mencatat kirim dan terima kembali, terpisah dari izin menyetujui, dan minta pengangkutnya. |
| LG-126 | Sopir melihat kiriman retur yang ia bawa ke Rancamalang | Sopir | Jalan, ada catatan, ringan | Kiriman antar gudang tidak masuk HP sopir; hanya penjemputan dari toko yang masuk. | Masukkan kiriman retur ke perjalanan sopir seperti jemput retur. |

### Ongkir ekspedisi

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| LG-140 | Mencatat satu nota kurir untuk banyak kiriman | Finance | Rusak, berat | Kurir biasanya menagih mingguan atau bulanan dalam satu nota. Finance terpaksa mengarang nomor nota. | Beri tombol "Gabungkan ke satu tagihan": pilih beberapa catatan ongkir, satu nomor nota. Untuk truk beberapa PT, nomor yang sama boleh di PT berbeda. |
| LG-134 | Memilih tanggal ongkir | Admin Gudang, Finance | Rusak, sedang | Salah pilih tanggal membuat uang keluar hari ini masuk laporan tiga bulan lagi. | Tolak atau minta konfirmasi bila tanggalnya sesudah hari ini. |
| LG-137 | Membandingkan perkiraan dengan ongkir nyata | Admin Gudang, manajer | Rusak, sedang | Selisih perkiraan dan ongkir nyata tidak terlihat. Untuk kiriman yang ditanggung KN, selisihnya otomatis menjadi beban KN tanpa ada yang diberi tahu. | Pakai perkiraan sebagai isian awal, tampilkan selisihnya, dan beri batas selisih yang perlu disetujui. |
| LG-141 | Mengubah jumlah tagihan supaya sama dengan nota kurir | Finance | Rusak, sedang | Laba pesanan khusus dan tagihan ke pelanggan memakai angka catatan, bukan yang benar-benar dibayar. Tidak ada peringatan. | Tampilkan selisihnya dan perbarui catatan ongkir saat tagihan dibukukan. |
| LG-135 | Menghitung ongkir ekspedisi dari tarif per kota, berat, atau layanan | Admin Gudang, sales | Belum ada, sedang | Tanpa tarif, sales tidak bisa menyebut ongkir ke pelanggan dan Finance tidak bisa memeriksa apakah tagihan kurir wajar. | Tambahkan daftar tarif per ekspedisi: kota tujuan, layanan, harga per kg atau per koli, minimum, berlaku sejak. |
| LG-136 | Memberi perkiraan ongkir saat memesan | Sales | Belum ada, sedang | Sales dan pelanggan tidak tahu besarnya ongkir sampai barang sudah dikirim. | Tampilkan perkiraan dari tarif ekspedisi, dan simpan di pesanan. |
| LG-144 | Melihat seluruh biaya kirim di satu akun | Finance | Jalan, ada catatan, sedang | Biaya kirim barang terpecah di dua akun, dan bercampur dengan kirim dokumen dan BBM kantor. | Satu akun "Beban ongkir penjualan" untuk kedua cara bayar, terpisah dari kirim dokumen. |
| LG-133 | Memperbaiki nomor tagihan atau angka ongkir yang salah | Admin Gudang | Jalan, ada catatan, ringan | Nomor tagihan baru hilang tanpa pemberitahuan. | Sediakan tombol Ubah untuk nomor tagihan dan catatan, atau beri tahu bahwa isiannya tidak dipakai. |
| LG-143 | PPN dan potongan PPh 23 di tagihan kurir | Finance | Jalan, ada catatan, ringan | Dirancang begitu: PPh 23 sengaja di luar rencana sampai diminta (keputusan K-08). | Putuskan bersama PPN ongkir saat konsultan pajak menjawab. |

### Biaya armada sendiri

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| LG-147 | Menghubungkan BBM dan tol dengan kiriman dan uang kas | Petugas gudang, Finance | Rusak, sedang | Rekap biaya kendaraan dan buku kas adalah dua catatan terpisah yang tidak pernah dicocokkan. Biaya yang sama bisa tercatat dua kali atau tidak sama sekali. | Dari perjalanan, buat satu catatan BBM dan tol yang sekaligus menjadi pengeluaran kas dan biaya kirim. |
| LG-146 | Menghitung biaya kirim dari km, kota, berat, atau perjalanan | Admin Gudang, manajer | Belum ada, sedang | Tidak bisa dibandingkan mana yang lebih murah: mobil sendiri atau ekspedisi. | Simpan biaya per km tiap kendaraan, lalu isi ongkir otomatis dari jarak. |
| LG-150 | Mencatat uang yang diterima sopir dari pelanggan | Sopir, Finance | Belum ada, sedang | Sama dengan LG-071. Bila toko membayar tunai ke sopir, tidak ada catatan siapa memegang uang itu sampai disetor. | Saat serah terima: jumlah yang harus dibayar, jumlah diterima, foto; lalu masuk Titipan Tunai atas nama sopir. Putuskan dulu apakah sopir boleh menerima uang. |
| LG-149 | Memberi uang jalan dan mempertanggungjawabkannya | Finance | Jalan, ada catatan, ringan | Uang jalan tidak tersambung ke perjalanan, jadi sisa uang jalan per perjalanan tidak terlihat. | Tambahkan pilihan perjalanan di uang muka, dan biarkan sopir melihat miliknya. |

### Ongkir ditanggung pelanggan

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| LG-153 | Ongkir belum ditagihkan selama sakelarnya mati | Finance | Jalan, ada catatan, sedang | Dirancang begitu: menunggu jawaban PPN ongkir (aturan 11). Selama itu ongkir yang seharusnya dibayar pelanggan menjadi beban KN. | Percepat jawaban konsultan pajak; minta daftar ongkir pelanggan yang belum ditagih. |
| LG-155 | Mencetak ulang faktur bila ongkirnya nota tersendiri | Finance, sales | Rusak, ringan | Pelanggan akan mempertanyakan angkanya. | Tulis baris "Nota ongkir KSC/DN-00003" di atas sisa tagihan. |
| LG-156 | PPN atas ongkir yang ditagih | Finance | Jalan, ada catatan, ringan | Dirancang begitu: tarif dan sakelar menunggu konsultan pajak. Faktur pajaknya tidak diuji. | Bila diputuskan kena PPN, tulis dasar dan PPN ongkir terpisah di faktur. |

### Data ekspedisi (master)

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| LG-159 | Memilih pemasok terkait untuk tagihan ongkir | Admin Gudang, Finance | Rusak, sedang | Tidak ada satu peran pun, selain Admin, yang bisa menautkannya dengan benar. | Tampilkan pemasok jasa di pilihan ini, tolak pemasok barang, dan izinkan Finance mengisi kolom ini. |
| LG-160 | Memakai daftar ekspedisi di semua layar kirim | Sales, Admin Gudang, Admin Sales | Rusak, sedang | Nama yang sama tertulis berbeda-beda, pemasok terkait tidak terbawa, dan rekap per ekspedisi tidak bisa dipercaya. | Ganti ketikan bebas dengan pilihan dari daftar di ketiga layar. |
| LG-158 | Isian yang belum ada di data ekspedisi | Admin Gudang, Finance | Belum ada, sedang | Petugas mencari tarif dan cek resi di luar sistem. | Tambah tarif, kota layanan, dan alamat cek resi; nomor rekening tetap di pemasok supaya satu tempat. |
| LG-161 | Mengubah nama atau menonaktifkan ekspedisi | Admin Gudang | Jalan, ada catatan, ringan | Dirancang begitu agar riwayat tidak berubah, tetapi kiriman lama dan baru satu ekspedisi tampak seperti dua perusahaan. | Riwayat dicari lewat nomor ekspedisinya, dan tampilkan "dahulu bernama ...". Ingatkan bila namanya mirip. |

### Ongkir retur

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| LG-162 | Membayar ongkir kiriman retur ke Rancamalang | Finance | Rusak, berat | Pembukuan mengurangi Kas Kecil tanpa ada pengeluaran kas, jadi hitung kas selalu berbeda dari pembukuan. Mirip temuan lama SL-11. | Bayar ongkir retur lewat pintu yang sama dengan ongkir penjualan: pengeluaran kas kecil atau tagihan kurir. |
| LG-163 | Mengisi PPN ongkir retur | Finance | Jalan, ada catatan, ringan | PPN yang diisi hilang tanpa pesan. Diuji lewat server, bukan lewat layar. | Tolak dengan penjelasan bila pengaturannya mati. |

### Laporan dan unduhan

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| LG-164 | Melihat jumlah biaya ekspedisi | Finance, manajer | Rusak, sedang | Angkanya menjumlah biaya yang diketik di awal, bukan yang dibayar. Dua tab di layar yang sama memberi angka berbeda. | Ambil angka dari catatan ongkir; bila belum ada, tulis "perkiraan". |
| LG-167 | Melihat persen kiriman tepat waktu | Manajer | Belum ada, sedang | Sama dengan LG-085. Tanpa angka ini kurir dan sopir tidak bisa dinilai, dan janji kirim sales tidak bisa diperiksa. | Tambahkan persen tepat waktu per bulan, per ekspedisi, dan per sopir. |
| LG-168 | Membandingkan kiriman per sopir atau per ekspedisi | Manajer | Belum ada, sedang | Sama dengan LG-085. Pemilihan ekspedisi tidak punya dasar angka. | Satu tabel: jumlah kiriman, gagal, tepat waktu, biaya, per ekspedisi dan per sopir. |
| LG-165 | Menyaring riwayat menurut tanggal | Finance, Admin Gudang | Rusak, ringan | Sama dengan LG-098. Kiriman yang selesai antara 00.00 dan 07.00 WIB masuk hari sebelumnya; layar dan unduhan berbeda. | Hitung hari menurut WIB, sama dengan unduhannya. |
| LG-170 | Mengunduh ongkir, perjalanan, dan catatan kendaraan | Finance | Jalan, ada catatan, ringan | Unduhan terjadwal dan gabungan data biaya kirim tidak bisa dibuat. | Daftarkan Ongkir dan Catatan Kendaraan di Pusat Export. |
| LG-172 | Mengurangi laba dengan ongkir | Manajer, sales | Jalan, ada catatan, ringan | Laba pesanan biasa tampak lebih besar dari sebenarnya. | Tampilkan ongkir di laba pesanan biasa. |

### Pengaturan logistik

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| LG-177 | Izinkan kirim sebagian, perkiraan hari retur, toleransi kirim makloon, aturan tagihan biaya | Admin | Jalan, ada catatan, ringan |  |  |

### Kiriman selain penjualan

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| LG-178 | Menentukan mobil dan sopir untuk pindah gudang | Petugas gudang | Belum ada, sedang | Barang di jalan antar gudang tidak punya pemegang, dan mobilnya bisa dijadwalkan lagi untuk kiriman lain. | Pindah gudang bisa dimuat ke Perjalanan seperti pesanan pelanggan. Lihat juga ALUR_DAN_LACAK_BARANG.md butir 4. |
| LG-180 | Mengirim bahan ke mitra makloon dan mengambil hasilnya | Petugas gudang, Admin Gudang | Belum ada, sedang | Biaya angkut makloon tidak masuk biaya barang, dan bahan di jalan tidak punya pemegang. | Bisa dimuat ke Perjalanan, dan ongkirnya bisa dicatat. |
| LG-182 | Mencatat barang retur sudah dikirim ke pemasok | Petugas gudang, Admin Gudang | Jalan, ada catatan, sedang | Sama dengan GD-352. Yang menaikkan barang ke mobil tidak bisa mencatatnya. Setiap kiriman menunggu orang kantor. | Pisahkan izin "kirim" dari "setujui", dan masukkan ke Perjalanan. |
| LG-184 | Mengeluarkan barang untuk pameran, hibah, atau pemakaian sendiri | Petugas gudang | Jalan, ada catatan, sedang | Sama dengan GD-315. Dirancang begitu untuk masa peralihan. Sesudahnya hanya ada pesanan sampel; barang pameran atau hibah tidak punya jalan keluar selain koreksi opname. | Sediakan "Barang keluar bukan penjualan" yang berjurnal, dengan tujuan dan persetujuan. |
| LG-179 | Mengirim barang antar PT | Petugas gudang | Jalan, ada catatan, ringan | Bila gudangnya berbeda, perjalanannya tidak tercatat, sama seperti pindah gudang. | Ikut perbaikan pindah gudang. |
| LG-183 | Mengirim retur dengan mobil KN atau ekspedisi | Admin Gudang | Jalan, ada catatan, ringan | Sama dengan LG-126. Sopir tidak menerima tugas ini di HP-nya. | Pilih mobil dan sopir dari daftar, dan tampilkan di tugas sopir. |

### Hak akses

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| LG-186 | Membayar ongkir dan menagih pelanggan | Finance, manajer | Jalan, ada catatan, ringan | Tulisannya salah untuk Finance. | Hilangkan tulisan itu bagi yang boleh membayar atau menagih. |

## Yang sudah jalan

### Pilihan kirim oleh sales

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| LG-001 | Pecah kiriman saat checkout: Satu pesanan dibagi: A ke alamat A tanggal A armada sendiri, B ke alamat B tanggal B Dakota Cargo, C diambil sendiri | Sales, Admin Sales | komputer, HP | dijalankan |
| LG-002 | Pecah kiriman saat checkout: Isian salah ditolak: jumlah belum terbagi habis, tanggal sudah lewat, ambil tanpa tanggal | Sales, Admin Sales | komputer, HP | dijalankan |
| LG-003 | Pilih kurir dan penanggung ongkir: Sales memilih Ditentukan logistik, Armada sendiri, Ekspedisi beserta layanan, atau Kurir pelanggan; ongkir ditanggung kita atau ditagih ke pelanggan | Sales, Admin Sales | komputer, HP | dijalankan |
| LG-004 | Ubah kiriman dari rincian pesanan: Sales mengubah tanggal, alamat, atau kurir satu kiriman sesudah pesanan jadi | Sales, Admin Sales | komputer, HP | dijalankan |
| LG-005 | Ubah pesanan (permintaan perubahan): Sales mengganti cara kirim, tanggal, alamat, atau tempat ambil pesanan satu kiriman yang belum masuk truk | Sales, Admin Sales | komputer, HP | dijalankan |
| LG-008 | Pesanan sampel: Sampel dikirim atau diambil di gudang | Sales, Admin Sales | komputer, HP | dijalankan |

### Sinkron sales dan logistik

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| LG-011 | Nilai dari sales ke gudang: Cara, tanggal, alamat, penerima, dan kurir terbaca sama di layar gudang | Petugas gudang | komputer, HP | dijalankan |
| LG-012 | Nilai dari sales ke surat jalan: Alamat dan penerima pada surat jalan sama dengan pilihan sales per kiriman | Petugas gudang | komputer, HP | dijalankan |
| LG-013 | Keputusan akhir di logistik: Logistik menetapkan atau mengubah pilihan sales; alasan wajib bila berbeda dan sales dikabari | Admin Gudang | komputer | dijalankan |
| LG-014 | Sales mengubah sesudah logistik menetapkan (lewat Kiriman): Kiriman yang sudah masuk truk diubah sales dari bagian Kiriman | Sales, Admin Sales | komputer, HP | dijalankan |

### Layar logistik

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| LG-022 | Papan Rencana kirim: Mencari dan menyaring menurut kota, kurir, tanggal, dan keadaan | Admin Gudang | komputer | dijalankan |
| LG-024 | Tab Perjalanan: Menyaring status, tanggal, sopir, dan resi | Admin Gudang | komputer | dijalankan |
| LG-025 | Tab lain: Antrean, Daftar pengiriman, Armada, Ongkir, dan Ekspedisi terbuka dan terbaca | Admin Gudang | komputer | dijalankan |
| LG-026 | Data ekspedisi: Menambah ekspedisi beserta layanannya dan dipakai sales | Admin Gudang | komputer | dijalankan |
| LG-027 | Daftar ambil gabungan: Mencetak daftar ambil dan memeriksa kesiapan beberapa kiriman | Admin Gudang, Petugas gudang | komputer, HP | dijalankan |

### Perjalanan dan muat

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| LG-033 | Satu mobil banyak pesanan dan lintas PT: Tiga pesanan dari tiga PT dan tiga gudang dalam satu mobil | Admin Gudang | komputer, HP | dijalankan |
| LG-034 | Urutan rute: Kantor mengubah urutan tujuan dan sopir melihat urutan yang sama | Admin Gudang, Sopir | komputer, HP | dijalankan |
| LG-036 | Batas jumlah muatan: Memuat melebihi sisa pesanan atau memasukkan barang ambil sendiri ke truk | Admin Gudang | komputer | dijalankan |
| LG-038 | Berangkat: Syarat berangkat: surat jalan terbit, foto muat, barang lengkap, resi untuk ekspedisi | Petugas gudang, Sopir | komputer, HP | dijalankan |
| LG-039 | Ganti mobil atau sopir sebelum berangkat: Mobil dan sopir diganti sesudah surat jalan terbit | Admin Gudang | komputer | dijalankan |
| LG-042 | Batal sesudah berangkat: Membatalkan atau mengubah perjalanan yang sudah berjalan | Admin Gudang | komputer | dijalankan |
| LG-045 | Ambil sendiri: Gudang menyiapkan barang, pelanggan datang membawa kode ambil | Petugas gudang | komputer, HP | dijalankan |

### Armada dan sopir

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| LG-047 | Data kendaraan: Menambah dan mengubah kendaraan, plat ganda ditolak | Admin Gudang, Petugas gudang | komputer | dijalankan |
| LG-048 | Data sopir: Akun sopir baru muncul di pilihan sopir | Admin | komputer | dijalankan |
| LG-050 | Sopir masih di jalan: Memakai sopir atau mobil yang belum kembali | Admin Gudang | komputer | dijalankan |

### Surat jalan dan cetakan

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| LG-052 | Surat jalan per mobil: Isi surat jalan sama persis dengan roll yang naik mobil itu | Petugas gudang | komputer, HP | dijalankan |
| LG-053 | Surat rekap total: Satu surat untuk seluruh pesanan dan satu surat untuk seluruh truk | Admin Gudang, Sales, Admin Sales | komputer, HP | dijalankan |
| LG-057 | Batal dan ganti surat jalan: Surat jalan salah dibatalkan sebelum berangkat lalu diterbitkan lagi | Petugas gudang | komputer | dijalankan |
| LG-058 | Nomor surat jalan: Nomor berurut per PT | Petugas gudang | komputer | dijalankan |

### Perjalanan sopir

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| LG-060 | Daftar tugas hari ini: Sopir membuka perjalanan hari ini: tujuan, isi surat jalan, jemputan retur | Sopir | HP | dijalankan |
| LG-062 | Muat: Sopir memotret muatan lalu berangkat | Sopir, petugas gudang | komputer, HP | dijalankan |
| LG-063 | Tiba: Sopir mencatat sudah tiba, dengan atau tanpa GPS | Sopir | komputer, HP | dijalankan |
| LG-064 | Serah terima: Sopir menyerahkan barang: foto dan nama penerima | Sopir | komputer, HP | dijalankan |
| LG-069 | Gagal kirim: Sopir mencatat barang tidak bisa diserahkan | Sopir | komputer, HP | dijalankan |
| LG-079 | Dua orang bersamaan: Sopir dan petugas menekan tombol yang sama pada saat yang sama | Sopir, petugas gudang | komputer, HP | dijalankan |

### Memantau di komputer

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| LG-082 | Rincian pengiriman: Membuka rincian: tahap, foto muat, bukti terima, posisi, telepon, manifest | Admin Gudang | komputer, HP | dijalankan |
| LG-084 | Terlambat: Menandai kiriman yang lewat perkiraan tiba | Admin Gudang | komputer, HP | dijalankan |
| LG-087 | Surat rekap: Mencetak surat jalan per pesanan dan surat rekap seluruh isi truk | Admin Gudang | komputer, HP | dijalankan |

### Pelacakan dan riwayat

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| LG-088 | Siapa bisa melacak: Melihat posisi dan keadaan satu kiriman | Sales, Admin Sales, petugas dan Admin Gudang, manajer, Finance, sopir | komputer, HP | dijalankan |
| LG-089 | Tahapan: Melihat tiap tahap dengan jam dan orangnya | Sales, Admin Sales, gudang, manajer | komputer, HP | dijalankan |
| LG-091 | Per pesanan: Melihat riwayat kiriman satu pesanan | Sales, Admin Sales, gudang, manajer | komputer, HP | dijalankan |

### Kurir luar

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| LG-100 | Kirim lewat ekspedisi: Mengirim lewat ekspedisi dengan nomor resi | Admin Gudang, petugas gudang | komputer, HP | dijalankan |

### Ambil sendiri

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| LG-104 | Serah terima: Pelanggan mengambil barang dengan kode | Petugas gudang | komputer, HP | dijalankan |

### Gagal kirim dan barang kembali

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| LG-107 | Kirim ulang: Mengirim ulang barang gagal dengan truk atau ekspedisi lain | Admin Gudang | komputer, HP | dijalankan |
| LG-110 | Batal surat jalan: Barang gagal kembali menjadi stok dan uangnya dibalik | Petugas gudang, Admin Gudang | komputer, HP | dijalankan |

### Kabar dan keterlihatan

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| LG-113 | Keadaan kiriman di pesanan: Sales melihat kirimannya sampai di mana | Sales | komputer, HP | dijalankan |
| LG-116 | Kabar terkirim: Sales diberi tahu saat kiriman diterima atau gagal | Sales, Admin Sales | komputer, HP | dijalankan |

### Pelacakan retur

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| LG-120 | Jadwal jemput: Retur yang disetujui dengan cara "dijemput" masuk daftar jemput | Sales, manajer, logistik | komputer, HP | dijalankan |
| LG-121 | Jemput retur: Sopir mengambil barang retur di toko | Sopir | komputer, HP, alat pindai | dijalankan |
| LG-122 | Jemput gagal: Barang retur tidak terambil | Sopir, logistik | komputer, HP | dijalankan |
| LG-123 | Retur ditolak di jalan: Retur ditolak saat barangnya sudah di truk | Manajer, sopir | komputer, HP | dijalankan |
| LG-125 | Kiriman ke gudang retur: Barang retur dikirim ke Rancamalang dan diterima di sana | Petugas gudang | komputer, HP, alat pindai | dijalankan |
| LG-127 | Retur ke pemasok: Mengirim barang cacat ke pemasok dan menerima jawabannya | Manajer | komputer, HP | dijalankan |
| LG-129 | Daftar posisi retur: Melihat semua retur dan posisinya dalam satu daftar | Admin Gudang | komputer, HP | dijalankan |

### Ongkir ekspedisi

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| LG-130 | Catat ongkir: Mencatat ongkir satu pengiriman | Admin Gudang, Admin Sales, petugas gudang | komputer | dijalankan |
| LG-131 | Catat ongkir: Membagi ongkir satu truk untuk beberapa pesanan dan beberapa PT | Admin Gudang | komputer | dijalankan |
| LG-132 | Catat ongkir: Empat orang mencatat ongkir yang sama bersamaan | Admin Gudang | komputer | dijalankan |
| LG-138 | Tagihan ekspedisi: Membuat tagihan kurir dari catatan ongkir, membukukan, dan membayar | Finance | komputer | dijalankan |
| LG-139 | Tagihan ekspedisi: Tagihan besar disetujui orang lain | Finance, manajer | komputer | dijalankan |
| LG-142 | Tagihan ekspedisi: Membatalkan tagihan kurir yang salah lalu membayar dengan cara lain | Finance | komputer | dijalankan |

### Biaya armada sendiri

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| LG-145 | Ongkir armada sendiri: Mencatat biaya kirim dengan mobil sendiri | Admin Gudang | komputer | dijalankan |
| LG-148 | Catatan BBM, tol, parkir: Melihat biaya dan jarak per kendaraan | Admin Gudang, Finance, manajer | komputer, HP | dijalankan |

### Ongkir ditanggung pelanggan

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| LG-151 | Menentukan penanggung: Memilih ongkir ditanggung KN atau pelanggan | Sales, Admin Gudang | komputer | dijalankan |
| LG-152 | Menagih pelanggan: Menagih ongkir lewat faktur pesanan | Finance | komputer | dijalankan |
| LG-154 | Menagih pelanggan: Nota ongkir tersendiri bila pesanan sudah dibayar sebagian | Finance | komputer | dijalankan |

### Data ekspedisi (master)

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| LG-157 | Data ekspedisi: Membuat data ekspedisi | Admin, Admin Gudang, Admin Sales, petugas gudang | komputer | dijalankan |

### Laporan dan unduhan

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| LG-166 | Dasbor pengiriman: Melihat jumlah kiriman menurut keadaan | Admin Gudang, manajer | komputer | dijalankan |
| LG-169 | Pusat Export: Mengunduh daftar pengiriman dan surat jalan | Finance, gudang, sales | komputer | dijalankan |
| LG-171 | Tab Ongkir: Melihat semua ongkir dan pembayarannya | Finance, manajer | komputer | dijalankan |

### Pengaturan logistik

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| LG-173 | Tagih ongkir ke pelanggan: Menyalakan dan mematikan | Admin | komputer | dijalankan |
| LG-174 | Ongkir yang ditagih kena PPN: Menyalakan dan mematikan | Admin | komputer | dijalankan |
| LG-175 | Sopir hanya melihat tugasnya: Menyalakan dan mematikan | Admin | komputer, HP | dijalankan |
| LG-176 | Tahan kirim sebelum dibayar: Menahan surat jalan pesanan tunai, bayar di muka, dan yang ditahan kredit | Admin, Finance | komputer | dijalankan |

### Kiriman selain penjualan

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| LG-181 | Sampel: Mengirim pesanan sampel | Admin Sampel, Admin Gudang | komputer | dijalankan |

### Hak akses

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| LG-185 | Ongkir: Mencatat ongkir | Admin Gudang, Admin Sales, petugas gudang | komputer | dijalankan |
| LG-187 | Ongkir: Melihat ongkir | Semua peran logistik | komputer | dijalankan |
