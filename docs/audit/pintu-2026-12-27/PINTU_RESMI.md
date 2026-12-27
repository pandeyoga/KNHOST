# Pintu resmi tiap pekerjaan

> Dibuat skrip (`python alat/pintu_resmi.py`) dari `hasil/B/putusan_pintu_resmi.json`; jangan diubah dengan tangan.

Ada **484 pekerjaan** yang bisa dilakukan dari lebih dari satu tempat. Usulnya untuk semua sudah ditulis. Yang perlu Anda jawab hanya Bagian A dan C.

| Bagian | Isi | Yang diminta dari Anda |
|---|---|---|
| **A** | 30 hal yang mengubah cara kerja orang (89 pekerjaan) | Jawab per nomor: setuju, tidak, atau ubah |
| **B** | 395 pekerjaan yang layarnya boleh tetap, aturannya disatukan | Tidak perlu dijawab |
| **C** | 41 pertanyaan usaha lain | Jawab per nomor. C01, C02, C03, C04, C05, C06, C07, C08 paling menahan perbaikan |

**Arti nasib pintu lain.** *Ditutup*: tombolnya hilang, alamat lamanya mengantar ke yang baru. *Jalan pintas*: tombolnya tetap, tetapi membuka jendela yang sama. *Tetap*: layarnya sendiri, aturannya satu.
Dari pintu yang bukan pintu resmi: 144 ditutup, 192 menjadi jalan pintas, 916 tetap. Data lama tidak dihapus.

Contoh jawaban: *"A semua setuju, kecuali A17 tetap. C01 sampai C08 ikut saran."*

Empat pertanyaan tentang penjaganya ada di `PENCEGAHAN.md` dan tidak diulang di sini.

## Bagian A. Yang perlu Anda putuskan (30)

Huruf dan angka dalam kurung (K, S, N) adalah nomor di daftar fitur kembar. Menyetujui sebuah baris berarti menyetujui nomor itu juga.

Bila ingin bertahap, mulai dari A01, A07, A08, dan A10 (dipakai tiap hari), lalu A25, A26, dan A27 (uang).

### Gudang

**A01. Barang dari pemasok datang** (K01, K02, S12)

| | |
|---|---|
| Sekarang | 7 pintu. Terima per PO dan Kedatangan terbuka bersamaan, di komputer dan di HP. Terima per PO tidak mengecek surat jalan, bisa kehilangan jumlah yang diketik, dan sisa PO-nya tidak bisa diterima lagi. |
| Usul pintu resmi | **Kedatangan** saja: foto surat jalan, hitung per roll, putuskan selisihnya, tutup. |
| Cara lainnya | Terima per PO (komputer dan HP): ditutup. Keputusan Eskalasi: tetap, hanya untuk barang keluar. |
| Dipindahkan dulu | Cetak label dan taruh di rak sesudah selesai. Isian panjang nyata dan mutu untuk roll yang dipindai. Tombol lapor kendala. Tugas yang sudah mulai diisi diselesaikan dengan cara lama. |
| Yang terdampak | Petugas gudang dan Admin Gudang. Yang berubah: petugas menghitung, Admin Gudang yang menutup. Gudang kecil yang hanya satu orang perlu diberi izin menutup. |
| Temuan | 67, 13 berat |

**A02. Menambah stok tanpa PO** (K10)

| | |
|---|---|
| Sekarang | 7 pintu. Tombol Tambah stok membuat barang siap jual tanpa alasan, tanpa orang kedua, dan tanpa pembukuan. Sebaliknya, sesudah saldo awal dicatat, barang yang memang datang tanpa PO tidak punya pintu sama sekali. |
| Usul pintu resmi | **Barang Masuk Manual** untuk barang datang tanpa PO. **Pendaftaran awal** untuk stok lama di rak. Yang ditemukan lebih saat dihitung: **Opname**. |
| Cara lainnya | Tombol Tambah stok: ditutup. Tugas gudang masuk cara lama: ditutup. |
| Dipindahkan dulu | Barang Masuk Manual boleh dipakai terus. Sesudah masa penyesuaian, barangnya ditahan dulu: belum bisa dijual atau dibayar sampai PO susulannya ada atau alasannya disetujui. |
| Yang terdampak | Admin dan Admin Gudang. |
| Catatan | Ini mengubah aturan masa penyesuaian 20 Des, yang menutup Barang Masuk Manual sesudah saldo awal dicatat. |
| Temuan | 10, 2 berat |

**A03. Opname** (K11)

| | |
|---|---|
| Sekarang | 3 cara menghitung dalam satu sesi. Opname per barang hanya tahu jumlahnya kurang, lalu mengurangi roll yang salah. Roll yang hilang tetap tercatat ada. |
| Usul pintu resmi | **Hitung per roll**, dipindai di HP atau komputer. |
| Cara lainnya | Opname per barang: ditutup. |
| Dipindahkan dulu | Pendaftaran awal selesai dulu, supaya semua roll punya label. Sesi yang masih terbuka diselesaikan. |
| Yang terdampak | Petugas gudang dan Admin Gudang. Menghitung menjadi lebih teliti, tetapi gudang yang belum berlabel belum bisa ikut. |
| Temuan | 18, 8 berat |

**A04. Menahan kain dan menandai sedang dikerjakan** (K03)

| | |
|---|---|
| Sekarang | 5 cara menahan, 8 cara melepas. Di Stok terinci orang mengetik jumlah, lalu sistem membelah roll yang kainnya masih utuh. Tombol Selesai di sana mengembalikan kain yang masih di tempat celup ke stok jual. |
| Usul pintu resmi | **Tahan per roll** dari kartu roll atau SPK. Kain yang dikerjakan lewat **Perbaikan** atau perintah kerja produksi. |
| Cara lainnya | Tahan, Lepas, Proses, Selesai di Stok terinci: ditutup. |
| Dipindahkan dulu | Roll yang sekarang ditahan atau diproses menurut jumlah dilepas atau dipindah dulu. |
| Yang terdampak | Admin Gudang dan manajer. Tolong jawab juga: apakah gudang benar-benar memotong kain saat menekan Proses, dan untuk pekerjaan apa? |
| Temuan | 14, 4 berat |

**A05. Memindahkan kain ke gedung lain** (S13)

| | |
|---|---|
| Sekarang | 5 pintu. Untuk gedung di lokasi yang sama ada dua jalan: Perintah simpan langsung jalan tanpa persetujuan, Pindah Gudang harus disetujui dan punya surat jalan. Aturannya tergantung tombol yang dipilih. |
| Usul pintu resmi | **Pindah Gudang** untuk beda lokasi. **Perintah simpan** hanya di dalam satu lokasi. |
| Cara lainnya | Pindah Gudang untuk gedung di lokasi yang sama: diarahkan ke Perintah simpan. Yang otomatis sesudah potong: tetap, dengan pemeriksaan yang sama. |
| Dipindahkan dulu | Daftar gedung mana yang dianggap satu lokasi. |
| Yang terdampak | Petugas gudang dan Admin Gudang. |
| Temuan | 2, 0 berat |

**A06. Kain hilang, rusak, atau salah ukur**

| | |
|---|---|
| Sekarang | 7 pintu mengurangi stok, 6 pintu menjadikan BS. Satu petugas bisa menghapus nilai puluhan juta. Salah ketik 2510 untuk 25,10 langsung menjadi stok dan laba. |
| Usul pintu resmi | Hilang: **Opname**. Rusak: **Turunkan ke BS**. Dipakai sendiri: **Barang Keluar Manual**. Salah ukur: **Ubah data roll**. Batas nilai dan orang keduanya satu. |
| Cara lainnya | Mengisi panjang 0 di Ubah data roll: ditutup. Koreksi grade tanpa pemeriksaan: ditutup. |
| Dipindahkan dulu | Jawaban C03. |
| Yang terdampak | Petugas gudang, Admin Gudang, manajer. |
| Catatan | Selama masa penyesuaian Anda membolehkan Ubah data roll langsung berlaku dengan alasan (20 Des, A-3). Belum tertulis sampai kapan. |
| Temuan | 11, 3 berat |

### Kirim

**A07. Siapa yang membawa barangnya** (K07, K08)

| | |
|---|---|
| Sekarang | 4 pintu. Buat pengiriman menggabung beberapa toko menjadi satu bukti terima, jadi toko yang tutup ikut tercatat menerima. Surat jalan yang terbit lebih dulu tidak bisa naik truk lewat perjalanan. HP sopir punya dua macam layar. |
| Usul pintu resmi | **Susun perjalanan** di Rencana kirim, juga untuk satu toko. Sopir melihat satu layar **Perjalanan**. |
| Cara lainnya | Buat pengiriman (komputer dan HP): ditutup. Kartu pengiriman satuan di HP sopir: ditutup sesudah yang di jalan selesai. Jadwalkan ulang: diganti Kirim ulang dengan truk lain. |
| Dipindahkan dulu | Truk sewaan, sopir tanpa akun, ekspedisi untuk surat jalan yang sudah terbit, dan ambil sendiri harus bisa di Susun perjalanan. Sekitar 42 surat jalan lama dibereskan. |
| Yang terdampak | Admin Gudang, petugas gudang, Admin Sales, sopir. |
| Temuan | 16, 2 berat |

**A08. Menerbitkan surat jalan** (K09)

| | |
|---|---|
| Sekarang | 6 pintu. Satu kali Berangkatkan bisa menerbitkan surat jalan semua truk, termasuk truk besok, dan ikut membawa roll yang baru diambil rekan. |
| Usul pintu resmi | **Terbitkan dari perjalanan**. Isinya roll yang dicek muat untuk truk itu. **Kirim satu muatan** hanya untuk ambil sendiri. |
| Cara lainnya | Kirim semua dan Kirim sebagian per barang: ditutup. |
| Dipindahkan dulu | Kirim satu muatan harus muncul juga untuk pesanan satu barang. Kirim sebagian roll. |
| Yang terdampak | Petugas gudang dan Admin Gudang. Truknya harus dipilih dulu sebelum surat jalan terbit. |
| Temuan | 12, 5 berat |

**A09. Mengganti alamat, tanggal, atau cara kirim** (S23)

| | |
|---|---|
| Sekarang | 5 pintu. Yang diganti lewat Ubah pesanan tidak sampai ke truk. Yang diganti di rincian pengiriman berbeda dengan surat jalannya. |
| Usul pintu resmi | Sales: **Atur kiriman**. Logistik: **Tetapkan pengiriman**. |
| Cara lainnya | Bagian pengiriman di Ubah pesanan: jalan pintas ke Atur kiriman. Isian tujuan di rincian pengiriman: ditutup. |
| Dipindahkan dulu | Tidak ada. |
| Yang terdampak | Sales, Admin Sales, logistik. Batas waktunya tetap keputusan 24 Des no. 4. |
| Temuan | 9, 3 berat |

**A10. Menyatakan barang sudah diterima toko**

| | |
|---|---|
| Sekarang | 4 pintu. Tandai Diterima di pesanan bisa ditekan walau truknya belum berangkat. Sopir hanya punya Serahkan semua atau gagal. |
| Usul pintu resmi | **Bukti terima di pengirimannya**, per roll: diterima, ditolak, tidak ada. Pesanan selesai sendiri sesudah semua kiriman berbukti. Ambil sendiri: **Serahkan dengan kode**. |
| Cara lainnya | Tandai Diterima di pesanan: ditutup. Selesaikan pengiriman: menjadi otomatis. Tandai terkirim di rincian pengiriman: tetap, untuk kiriman lewat ekspedisi. |
| Dipindahkan dulu | Kiriman lama tanpa bukti terima diselesaikan sekali. |
| Yang terdampak | Sales dan Admin Sales kehilangan tombol Tandai Diterima. Sopir mengisi per roll bila ada yang ditolak. |
| Temuan | 14, 3 berat |

**A11. Data mobil dan catatan pemakaiannya** (K17)

| | |
|---|---|
| Sekarang | Mobil didaftarkan di 2 tempat, jadi mobil yang sudah dijual masih bisa dipilih. Truk yang jalan lewat Pengiriman dicatat lagi di menu Kendaraan. |
| Usul pintu resmi | **Armada** di Pengiriman. Kilometer dan biaya truk antar terisi dari perjalanannya; menu Kendaraan untuk pemakaian lain. |
| Cara lainnya | Tab Data kendaraan: ditutup. |
| Dipindahkan dulu | Jenis dan nama kendaraan, rekap biaya per mobil. Mobil kembar digabung menurut nomor polisi. |
| Yang terdampak | Admin, Admin Gudang, petugas gudang, sopir. |
| Temuan | 8, 0 berat |

**A12. Mencatat dan membayar ongkir** (S17)

| | |
|---|---|
| Sekarang | 5 pintu mencatat, 6 pintu membayar, ditambah Biaya Masuk. Satu perjalanan bisa ditagih dan dibayar dua kali. |
| Usul pintu resmi | **Satu catatan ongkir**: pilih kirim ke pelanggan, barang masuk, atau retur. Dibayar dari catatan itu. |
| Cara lainnya | Ongkir di retur dan kiriman retur: jalan pintas ke form yang sama. Ongkir yang diketik langsung di kas kecil atau tagihan: ditutup. |
| Dipindahkan dulu | Isian ongkir retur. Bayar biaya masuk dipindah ke Hutang supaya bisa dibatalkan. |
| Yang terdampak | Admin Gudang, Finance, pembelian. |
| Temuan | 15, 3 berat |

### Penjualan

**A13. Harga jual** (S09)

| | |
|---|---|
| Sekarang | Harga umum bisa diganti dari 6 tempat, tetapi hampir semua barang punya harga PT yang selalu menang. MD mengganti harga, toko tetap dilayani harga lama. Koreksi Harga menimpa harga pesanan yang sudah disepakati. |
| Usul pintu resmi | **Harga per PT** satu-satunya tempat mengganti harga, untuk satu PT atau semuanya sekaligus. Harga pesanan yang sudah jalan hanya lewat **Ubah pesanan**, dengan persetujuan. |
| Cara lainnya | Harga di kartu barang: hanya diisi saat barang lahir. Koreksi Harga: jalan pintas ke Harga per PT, tanpa centang pesanan. Ubah Produk di Data SKU: ditutup. |
| Dipindahkan dulu | Pilihan semua PT di Harga per PT. MD diberi menunya. |
| Yang terdampak | MD, manajer, Admin Sales, sales. |
| Temuan | 36, 7 berat |

**A14. Harga khusus satu toko** (S08)

| | |
|---|---|
| Sekarang | Harga tetap satu toko bisa lahir dari 4 tempat, lalu saling mematikan. Yang disetujui Rp17.000, yang berlaku bisa Rp15.000. |
| Usul pintu resmi | Harga seterusnya: **Harga per Pelanggan**. Harga untuk satu pesanan: **Ajukan harga khusus** di pesanannya. Memutus: **Pusat Persetujuan**. |
| Cara lainnya | Layar Pengajuan Harga Khusus: hanya untuk melihat riwayat. |
| Dipindahkan dulu | Harga langganan yang sekarang hanya ada di Harga Khusus. |
| Yang terdampak | Sales, Admin Sales, manajer. |
| Temuan | 21, 3 berat |

**A15. Melepas roll pesanan**

| | |
|---|---|
| Sekarang | 5 pintu. Sekali Lepas reservasi, pesanan menjadi draf yang tidak bisa dijalankan dari mana pun. Rollnya bisa terkunci lagi tanpa batas waktu. |
| Usul pintu resmi | **Lepas roll**, satu atau semua. Pesanannya tetap hidup sebagai Pending. |
| Cara lainnya | Tombol Lepas reservasi: ditutup. |
| Dipindahkan dulu | Pilihan melepas semua roll sekaligus. Pesanan draf yang masih mengunci roll dibereskan. |
| Yang terdampak | Sales dan Admin Sales. Kalau pesanannya memang tidak jadi, tekan Batal. |
| Temuan | 6, 1 berat |

**A16. Mengubah dan membatalkan pesanan khusus**

| | |
|---|---|
| Sekarang | Pesanan khusus dan pesanan penjualannya diubah sendiri-sendiri. Pesanannya batal, bahannya tetap dibeli. Sesudah disetujui, pesanan khusus tidak bisa dibatalkan seluruhnya. |
| Usul pintu resmi | **Ubah** dan **Batalkan** di pesanan khususnya, untuk satu barang atau semua. Pesanan penjualan, desain, sample, permintaan beli, dan PO-nya ikut diputus. |
| Cara lainnya | Ubah atau batal dari pesanan penjualannya: jalan pintas ke pesanan khususnya. |
| Dipindahkan dulu | Dua tombol itu belum ada dan harus dibuat dulu. |
| Yang terdampak | Sales, MD, R&D, pembelian. |
| Temuan | 19, 8 berat |

**A17. Layar Penjualan Saya** (S03)

| | |
|---|---|
| Sekarang | Isinya daftar pesanan, retur, dan penagihan milik sales itu, yang sudah ada di menu masing-masing. Kelompok Menunggu bayar selalu 0. |
| Usul pintu resmi | **Pesanan**, dengan saringan Keep, Pending, dan Menunggu bayar. |
| Cara lainnya | Penjualan Saya: ditutup. |
| Dipindahkan dulu | Kelompok keadaan dan ringkasannya. |
| Yang terdampak | Sales. |
| Catatan | Layar ini Anda minta 29 Nov, lalu Anda nilai buruk 22 Des. |

### Pembelian

**A18. Menyetujui PO, tagihan, dan yang lain** (K05)

| | |
|---|---|
| Sekarang | PO bisa disetujui dari 7 tempat, tagihan dari 9 tempat. Hanya layar Persetujuan Pembelian yang menolak bila isinya berubah. Lonceng menyetujui sekali tekan dengan angka yang bisa sudah lama. |
| Usul pintu resmi | **Pusat Persetujuan**. Jendelanya selalu menampilkan isi terbaru, selisih harga, dan tombol Tolak dengan alasan. |
| Cara lainnya | Persetujuan Pembelian: menjadi riwayat. Lonceng, meja, HP, dan layar dokumen: membuka jendela yang sama. Setujui langsung dari lonceng: ditutup. |
| Dipindahkan dulu | Empat pengaman yang sekarang hanya ada di Persetujuan Pembelian, dan kotak peringatan selisih dari Tagihan Pemasok. |
| Yang terdampak | Manajer, Admin, Finance. Menyetujui dari lonceng menjadi dua ketukan. |
| Temuan | 17, 4 berat |

**A19. Membuat PO** (S22)

| | |
|---|---|
| Sekarang | 10 pintu. Tiap pintu mengisi harga, satuan, gudang, dan termin sendiri: harga jual dipakai sebagai harga beli, yard menjadi roll. |
| Usul pintu resmi | **Form Buat PO**, terisi dari permintaan, kontrak, penawaran, pesanan khusus, atau Tanya KN. |
| Cara lainnya | Jadikan PO sekaligus: ditutup, diganti memilih semua baris di pemenuhan. Pintu lain: tetap, tetapi membuka form yang sama. |
| Dipindahkan dulu | Permintaan lama yang belum dijadikan PO tetap bisa diproses. |
| Yang terdampak | Pembelian dan MD. PO dari pintu mana pun diperiksa dulu di form sebelum disimpan. |
| Temuan | 30, 8 berat |

**A20. Harga beli dan kontrak pemasok** (S10)

| | |
|---|---|
| Sekarang | Harga beli satu barang tersimpan di 7 tempat. Kontrak Harga dan Kontrak Pembelian sulit dibedakan, dan yang kedua terisi harga jual. |
| Usul pintu resmi | **Satu layar kontrak**: harga saja, atau harga dan jumlah. Yang tidak berkontrak: **daftar harga pemasok**. |
| Cara lainnya | Harga di Barang Pemasok: hanya tampil, tidak diketik di sana. Harga terakhir hanya dari PO yang sah. |
| Dipindahkan dulu | Dua daftar kontrak digabung. Harga yang hanya ada di Barang Pemasok dipindah. |
| Yang terdampak | Pembelian dan MD. |
| Temuan | 11, 2 berat |

**A21. Mengembalikan barang ke pemasok**

| | |
|---|---|
| Sekarang | 5 pintu, tiga cara menghitung harga. Dari form retur, hutang langsung dipotong walau pemasok belum setuju. Kalau pemasok menolak sesudah potongannya dipakai, tidak ada jalan kembali. |
| Usul pintu resmi | **Retur ke Supplier**: pilih roll, ditahan, dikirim, pemasok menjawab, baru hutang dipotong. Harganya harga PO sesudah diskon. |
| Cara lainnya | Klaim, retur pelanggan, dan tolakan QC: tetap, tetapi masuk ke langkah yang sama. |
| Dipindahkan dulu | Langkah kirim dan jawaban pemasok di layar Retur ke Supplier. |
| Yang terdampak | Pembelian, gudang, Finance. Hutang turun lebih lambat, yaitu sesudah pemasok setuju. |
| Temuan | 14, 6 berat |

### Makloon & QC

**A22. Memutus mutu barang datang** (K12)

| | |
|---|---|
| Sekarang | 2 tempat memutus, 4 cara memeriksa. Jendela lama memutus menurut jumlah dengan satu mutu untuk semua, dan bisa menimpa hasil petugas QC. |
| Usul pintu resmi | **SPK Inspeksi**: tiap roll punya hasil dan putusan sendiri. |
| Cara lainnya | Jendela keputusan lama dan jendela 4 titik lama: ditutup. Antreannya tetap. |
| Dipindahkan dulu | Barang datang tanpa SPK otomatis dibuatkan. Kotak alasan untuk menerima BS. Putusan untuk roll yang SPK-nya sudah ditutup. |
| Yang terdampak | Petugas QC, MD Quality, Admin Gudang. Sejalan dengan keputusan lama: bila ada SPK, diputus di SPK. |
| Temuan | 14, 4 berat |

**A23. Kirim bahan dan terima hasil makloon**

| | |
|---|---|
| Sekarang | 5 pintu terima, 3 pintu kirim. Surat jalan yang sama bisa dicatat dua kali. Kirim langsung mengabaikan daftar roll yang sudah dicek muat. |
| Usul pintu resmi | Terima: **Kedatangan**, sama seperti barang pemasok. Kirim: **menurut daftar kirim**. |
| Cara lainnya | Terima Hasil di order makloon: ditutup. Kirim langsung: hanya bila belum ada daftar kirim. |
| Dipindahkan dulu | Isian yang sekarang hanya ada di order. Tombol membetulkan langkah yang terlanjur ditutup. |
| Yang terdampak | MD, petugas gudang, Admin Gudang. MD tidak lagi mencatat hasil datang dari meja. |
| Temuan | 15, 6 berat |

**A24. Celup ulang dan perbaikan**

| | |
|---|---|
| Sekarang | Tiga jalan: Perbaikan, order makloon, dan Rework di layar Lot. Rework hanya mengganti nama lot, kainnya tetap bisa dijual padahal sedang dicelup. |
| Usul pintu resmi | Barangnya tetap sama sesudah kembali: **Perbaikan**. Hasilnya menjadi barang lain: **order makloon**. |
| Cara lainnya | Rework di layar Lot: ditutup. |
| Dipindahkan dulu | Surat jalan untuk Perbaikan (belum ada, padahal K-75 mewajibkan). Isian belum kembali untuk roll yang tertinggal di mitra. |
| Yang terdampak | MD, MD Quality, gudang. Tolong pastikan pembagiannya sesuai kebiasaan di lapangan. |
| Temuan | 16, 9 berat |

### Keuangan

**A25. Mencatat biaya dan membeli aset** (S07, S18)

| | |
|---|---|
| Sekarang | 10 pintu biaya, 4 pintu aset. Biaya yang sama bisa tercatat dua kali. Layar Kampanye dan Tambah aset mengeluarkan uang berapa pun oleh satu orang. |
| Usul pintu resmi | Tunai kecil: **Kas Kecil**. Lewat bank: **Catat dari mutasi**. Ada faktur, aset, atau kampanye: **Tagihan biaya**. |
| Cara lainnya | Transaksi Kas: tetap, hanya untuk modal, prive, dan yang tidak punya layar sendiri. Catat biaya di Kampanye, Tambah aset dari kas, dan jurnal manual ke kas: ditutup. |
| Dipindahkan dulu | Isian kampanye di Tagihan biaya. Tambah aset tetap untuk saldo awal. |
| Yang terdampak | Finance, pemasaran. Meneruskan keputusan 25 Nov C6 (orang kedua di atas Rp1.000.000) dan 29 Nov F8 (kas manual dibatasi). |
| Temuan | 26, 10 berat |

**A26. Uang pelanggan yang kita pegang** (S04, S06)

| | |
|---|---|
| Sekarang | Dua buku saldo (titipan dan saldo retur) dan 6 pintu memakai. Kelebihan bayar bisa dikembalikan dua kali. Batas di Kasus Keuangan jauh lebih longgar daripada di Selisih Bayar. |
| Usul pintu resmi | Memakai: **form Terima pembayaran**. Mengembalikan dan memutus selisih: **Selisih Bayar**. Satu batas, bisa dibatalkan. |
| Cara lainnya | Kasus Keuangan: tetap untuk menyelidiki, tetapi putusannya memanggil pintu yang sama. Pakai saldo di layar lain: jalan pintas. |
| Dipindahkan dulu | Kasus yang masih terbuka diselesaikan. |
| Yang terdampak | Finance dan manajer. |
| Temuan | 10, 4 berat |

**A27. Mencatat uang masuk dari pelanggan**

| | |
|---|---|
| Sekarang | 9 pintu. Uang yang sama bisa menjadi dua kwitansi: dari laporan sales, dari mutasi bank, dan dari form. Titipan bank tidak punya kwitansi dan tidak bisa dibatalkan. |
| Usul pintu resmi | **Form Terima pembayaran**. Laporan bayar, titipan, dan mutasi bank mengisi form itu lebih dulu. |
| Cara lainnya | Laporan bayar yang menunggu harus dijawab, tidak dilompati. Kas masuk manual untuk pelanggan: ditutup. |
| Dipindahkan dulu | Tidak ada. |
| Yang terdampak | Finance dan sales. Finance tidak bisa membuat kwitansi baru selama laporan untuk uang itu belum dijawab. |
| Temuan | 17, 4 berat |

### SDM

**A28. Mencatat cuti dan izin** (S14)

| | |
|---|---|
| Sekarang | 3 pintu. Cuti yang ditulis lewat Input absen tidak memotong jatah cuti. |
| Usul pintu resmi | **Pengajuan cuti**, oleh karyawan atau HR. |
| Cara lainnya | Status Cuti di Input absen: ditutup; statusnya terisi dari pengajuan yang disetujui. |
| Dipindahkan dulu | Cuti yang terlanjur dicatat lewat absen dibuatkan pengajuannya. |
| Yang terdampak | HR. Satu langkah tambahan untuk izin mendadak. |
| Temuan | 2, 0 berat |

### Pengaturan

**A29. Tujuh layar lama yang isinya sudah ada di tempat lain** (K04, K06, K13, K14, K15, K16, N05, S16)

| | |
|---|---|
| Sekarang | Lihat tabel di bawah. Sebagian besar hanya tampilan; orang membuka dua tempat untuk hal yang sama. |
| Usul pintu resmi | Layar barunya masing-masing. |
| Cara lainnya | Semua layar lamanya: ditutup. |
| Dipindahkan dulu | Lihat tabel di bawah. |
| Yang terdampak | Admin, MD, Admin Gudang, Finance. |
| Temuan | 17, 2 berat |

| No | Ditutup | Pindah ke | Pindahkan dulu |
|---|---|---|---|
| K04 | Stok terinci: tab Per barang dan Pesanan menunggu | Status Stok & ATP, dan Keep & Pending | Perkiraan pasokan, tanggal janji, dan rincian asal angka |
| K06, S16 | Lokasi Rak: tab Antrean potong; antrean potong di Meja Sample | Menu Cutting | Tombol cetak ulang label hasil potong |
| K13 | Template Dokumen: tab Kop dan tata letak dasar | Desainer PDF di layar yang sama | Tidak ada; isian lama tidak dipakai cetakan mana pun |
| K14 | Produk & Varian: Data SKU & impor | Katalog di layar yang sama | Impor massal, konversi khusus, kategori dan tahap SKU, pembatasan sales tertentu |
| K15 | Pelanggan: Impor dan ekspor | Pelanggan | Tombol impor dengan pratinjaunya |
| K16 | Kontrabon: tab Barang belum ditagih | Hutang: Barang Belum Ditagih | Tanda tertunggak, tombol Catat tagihan, tampilan tanpa rupiah untuk yang tidak boleh melihat harga beli |
| N05 | Menu Bahan Cetak (Segera Hadir) | Tidak perlu; menunya kosong | Tidak ada |

**A30. Satu hal diatur di beberapa layar** (S19, S20, S21, S28)

| | |
|---|---|
| Sekarang | Laporan terjadwal di dua tempat. WhatsApp di tiga tempat. Satu pengingat di tiga layar. Siapa, kapan, dan berapa orang yang menyetujui di tiga layar. |
| Usul pintu resmi | Laporan: **Pusat Export**. WhatsApp: **Integrasi**. Pengingat: **Aturan Pengingat**, satu baris per pengingat. Persetujuan: **satu tabel per jenis dokumen**. |
| Cara lainnya | Layar lainnya: jalan pintas. |
| Dipindahkan dulu | Jadwal yang sudah dibuat di Tanya KN dipindah. |
| Yang terdampak | Admin dan manajer. |
| Temuan | 5, 0 berat |

## Bagian B. Tidak perlu diputuskan

### Sudah pernah Anda putuskan, tinggal dijalankan

| No | Yang dijalankan | Keputusan Anda | Syaratnya | Temuan |
|---|---|---|---|---|
| N01 | Retur alur lama satu tahap ditutup | 24 Des no. 8 (alur ringkas menjadi satu-satunya) | Semua retur lama selesai, dan retur tanpa nomor roll punya jalan di alur baru | PG-460 |
| N02 | Catatan gerbang cara lama ditutup | Arah gerbang RFID di docs/rfid | Alat genggam dan kios pindah ke jalur baru | PG-646 |
| N03 | Komisi otomatis diganti Lembar Insentif | K-22, per PT | Komisi yang belum dibayar dilunasi, dan pilihannya dibaca menurut bulan gaji. Sampai itu selesai, jangan mengalihkan PT mana pun | PG-603, 624, 626 |
| S27 | Insentif yang diketik di Masukan Bulanan ditolak bila bulan itu sudah punya lembar atau komisi | K-22 (satu sumber per PT) | Tidak ada | PG-625 |
| N04 | Alat pindah saldo (akun per rekening, uang muka pemasok) disembunyikan | 25 Nov D4, 29 Nov B2 dan B4 | Semua PT sudah pindah saldo | - |
| K18 | Sumber restock diganti rute utama | K-65 dan K-71 | Permintaan beli, pesanan khusus, dan Saran Beli membaca rute utama dulu; barang yang baru punya sumber restock dibuatkan rute awal | PG-095, 830 |

### Temuan yang bertentangan dengan keputusan Anda

Tidak ada pertanyaan di sini. Aturannya sudah Anda tetapkan, tetapi ada pintu yang melewatinya. Perbaikannya mengikuti keputusan itu.

| Keputusan | Isinya | Yang terjadi | Temuan |
|---|---|---|---|
| 24 Des no. 6 dan daftar aturan no. 2 | Perubahan nilai pesanan selalu menunggu persetujuan | Koreksi Harga melewatinya; permintaan yang menunggu mati begitu gudang memindai satu roll | PG-008, 009, 1253 |
| 24 Des no. 4 dan 6 | Boleh diubah selama barangnya belum disiapkan | Satu roll untuk truk besok mengunci kiriman lusa | PG-721 |
| 24 Des no. 5 | Ongkir pelanggan masuk faktur atau nota | Antrean ongkir retur tidak punya tombol selesai | PG-369 |
| 24 Des no. 7 | Toko satu lot: dihitung per kiriman | Celupan sama di dua truk dianggap dua lot | PG-724 |
| 24 Des no. 8 | Alur retur ringkas satu-satunya | Dua cara lama masih menerima retur | PG-460 |
| 25 Nov C6, 29 Nov B8 | Uang keluar di atas Rp1.000.000 butuh orang kedua | Kampanye, aset, dan jurnal manual melewatinya | PG-154, 507, 1128, 1138 |
| K-03 | Bulan yang ditutup mengunci dokumen | Stok dan nota jalan dulu, pembukuannya ditolak | PG-818, 1064, 1098 |
| K-12 | Anggaran mencakup PO, faktur, kas, dan LPJ | PO penawaran, kampanye, dan mutasi bank tidak diperiksa | PG-154, 233, 581, 1149 |
| K-17 | Orang kedua untuk bayar hutang bisa dinyalakan | Hanya berlaku di kontrabon | PG-510 |
| K-22 | Satu sumber insentif per PT | Pilihannya dibaca menurut hari dihitung, bukan bulan gaji | PG-603, 625, 626 |
| K-40 | Kasbon dipotong lewat gaji | Potongannya tidak mengurangi sisa uang muka | PG-632 |
| K-56 | Barang yang datanya belum lengkap tidak bisa dijual | Impor dan pesanan khusus lama melewatinya | PG-096, 098 |
| K-65, K-71 | Rute utama adalah sumber barang | Saran Beli masih membaca sumber lama | PG-095, 773, 830 |
| K-68 | Ongkos makloon bisa borongan | HP menyimpan borongan sebagai harga per satuan | PG-124 |
| K-70 | Rilis wajib punya rute utama | Dua tombol rilis tidak memeriksanya | PG-100, 101 |
| K-75 | Semua barang keluar wajib surat jalan | Perbaikan ke mitra tidak punya cetakan | PG-1025 |
| P-13 (22 Des) | Ganti mutu berarti pindah kode barang dan harga | Perbaikan, pemasok, dan makloon hanya mengganti tulisannya, atau tidak sama sekali | PG-414, 719, 1023 |
| 29 Nov, prinsip pengaturan | Angka aturan bisnis bisa diatur, tidak tertulis mati | Jatah cuti 12 hari, batas sample, dan pecahan pajak masih tertulis mati | PG-800, 1097, 1182, 1211 |

### Layarnya tetap, aturannya disatukan

Hanya yang aturannya sekarang berbeda. Kolom Ditutup menyebut pintu yang hilang; selain itu semua tetap atau menjadi jalan pintas. Rincian tiap pintu ada di `hasil/B/pintu_resmi.jsonl`.

#### Penjualan (18)

| Pekerjaan | Pintu | Pintu resmi | Aturan yang disatukan | Ditutup |
|---|---|---|---|---|
| Mengunci roll untuk pesanan | 7 | Otomatis saat checkout, dengan Ganti roll untuk memilih sendiri | Semua cara mengunci roll memeriksa mutu terendah toko, roll yang disisihkan untuk toko lain, dan aturan lot yang sama | - |
| Mengisi barang yang disorot | 3 | Sorotan Etalase | Hanya satu tempat mengatur barang yang disorot | Tanda unggulan cara lama |
| Memutuskan barang yang kurang diambil dari mana | 3 | Atur pemenuhan di Meja Admin Sales | Minta restock dari rincian pesanan ikut tercatat sebagai keputusan pemenuhan | Pintu lama keputusan (tanpa tombol) |
| Meminta barang dari PT lain | 4 | Keputusan pemenuhan di Meja Admin Sales | Setiap permintaan membawa nomor pesanannya, jadi kekurangan yang sama tidak diminta dua kali | Wizard pemenuhan cara lama |
| Memilih PT sumber dan mengesahkan permintaan | 2 | Tombol Setujui di Permintaan Internal | Keputusan pemenuhan mengikuti Aturan Persetujuan yang sama | - |
| Mengajukan pesanan untuk disetujui | 2 | Periksa & lepas ke gudang | Jadikan pesanan jalan menjalankan langkah yang sama dan berkata jujur pesanannya sampai mana | - |
| Membatalkan pesanan | 5 | Tombol Batal di rincian pesanan | Uang, roll, isi truk, permintaan beli, dan pesanan khususnya ikut diurus, dari mana pun dibatalkan | - |
| Membuat pesanan penjualan | 6 | Checkout | Jual BS, sample katalog, dan Pesanan Khusus menanyakan cara bayar, cara kirim, dan ongkir yang sama | - |
| Melepas pesanan ke gudang | 13 | Periksa & lepas ke gudang | Pelepasan otomatis melihat persetujuan, pembayaran, dan permintaan batal yang sama | Konfirmasi cara lama |
| Memeriksa kelengkapan pesanan sebelum dilepas ke gudang | 2 | Periksa & lepas ke gudang | Aturan Persetujuan untuk pemeriksaan pesanan berlaku di tombol yang dipakai orang | Pintu lama verifikasi (tanpa tombol) |
| Menyetujui atau menolak pesanan penjualan | 9 | Pusat Persetujuan, bisa dibuka dari pesanan, meja, dan HP | Larangan menyetujui buatan sendiri, alasan menolak, dan kabar ke pelanggan sama | - |
| Menutup sisa pesanan yang tidak jadi dikirim | 2 | Tutup sisa di rincian pesanan | Gudang hanya mengusulkan; alasan, persetujuan, dan kabar ke sales sama | - |

Aturannya sudah sama atau bedanya memang disengaja (6): mencatat toko setuju lot berbeda; lanjut dengan harga normal sesudah harga khusus ditolak; menolak harga khusus; memutus permintaan perubahan pesanan; menerbitkan koreksi pesanan; mencetak pesanan.

#### Pelanggan (19)

| Pekerjaan | Pintu | Pintu resmi | Aturan yang disatukan | Ditutup |
|---|---|---|---|---|
| Mengubah alamat pelanggan | 3 | Ubah alamat di kartu pelanggan | Kebersihan Data hanya mengisi yang kosong dan tidak memundurkan alamat lain | - |
| Mengubah batas kredit pelanggan | 3 | Ajukan perubahan di bagian Kredit | Usulan saat mendaftar toko menjadi pengajuan yang sama dan kegagalannya tampil | Jalan lama |
| Menghitung sisa batas kredit | 2 | Angka yang dipakai saat pesanan dibuat | Daftar pelanggan dan kartunya menampilkan angka yang sama dengan yang menahan pesanan | - |
| Meminta izin melewati batas kredit | 3 | Satu tombol Ajukan izin kredit di pesanan | Alasannya tersimpan dan permintaan yang sama tidak dibuat dua kali | - |
| Memutus izin melewati batas kredit | 5 | Meja Kredit | Pusat Persetujuan dan HP menampilkan tunggakan dan piutang toko yang sama | - |
| Membatalkan rencana kunjungan | 2 | Batalkan rencana | Rencana dan tindak lanjut ikut pindah atau batal saat toko berganti sales | - |
| Mengubah data toko | 4 | Form Ubah pelanggan | Impor dan Kebersihan Data memeriksa toko kembar yang sama | - |
| Prospek menjadi pelanggan | 2 | Tombol Jadikan pelanggan | Tahap Menang membuka form pelanggan, dan bisa disambungkan ke toko yang sudah ada | - |
| Menutup prospek yang tidak jadi | 2 | Tahap Kalah dengan alasan | Hapus hanya untuk salah ketik; prospek yang sudah menjadi pelanggan tidak bisa dihapus | - |
| Mengubah prospek dan tahapnya | 2 | Rincian prospek | Aturan pindah tahap sama di komputer dan HP | - |
| Menentukan cara dan lama bayar yang boleh dipakai satu toko | 2 | Termin yang diizinkan di bagian Kredit | Cara bayar di form pelanggan menjadi isian yang sama, dan pesanan benar-benar membacanya | - |
| Menjadwalkan kapan toko dihubungi lagi | 4 | Catat tindak lanjut | Semua tanggal janji masuk satu daftar pengingat, dari layar mana pun dicatat | - |

Aturannya sudah sama atau bedanya memang disengaja (7): menambah alamat pelanggan; memeriksa ulang kredit pesanan yang ditahan; memutus perubahan batas kredit; mencatat kunjungan sales; menonaktifkan dan mengaktifkan lagi toko; mengganti sales pemegang atau PT toko; menutup tindak lanjut.

#### Barang dan harga (26)

| Pekerjaan | Pintu | Pintu resmi | Aturan yang disatukan | Ditutup |
|---|---|---|---|---|
| Mencetak label barang (bukan label roll) | 2 | Label barang di kartu barang | Satu bentuk label, bisa dipindai, memakai harga PT-nya | - |
| Mengubah atau menambah data barang dari berkas | 3 | Impor CSV produk | Impor Data Awal memakai pemeriksaan yang sama dengan menyimpan barang dari layar (S26) | - |
| Mengubah data artikel (induk) | 4 | Ubah induk di Produk & Varian | Perubahan di induk dan SKU-nya selalu cocok, juga dari impor | - |
| Memberi foto pada barang | 6 | Galeri foto SKU | Foto dari impor dan alamat gambar ikut ditinjau dulu | - |
| Menghentikan harga antar-PT | 2 | Hentikan di Kontrak Harga | Hapus hanya untuk yang belum pernah dipakai transaksi | - |
| Menetapkan harga barang dari satu PT ke PT lain | 5 | Harga Internal Antar-PT | Hak mengubahnya sama di semua layar, dan harga lama bisa dilihat dan diganti di sana | - |
| Mengisi harga pokok barang atau roll yang masih kosong | 6 | HPP perkiraan di kartu barang | Setiap perubahan nilai roll masuk riwayat nilainya | Harga pokok di induk artikel (tanpa tombol) |
| Menghentikan pemakaian kategori | 2 | Tombol nonaktif di baris kategori | Kategori yang masih dipakai tidak bisa dimatikan dari mana pun | - |
| Melengkapi kota dan kecamatan data lama | 2 | Form pelanggan, pemasok, dan gudang | Kebersihan Data hanya jalan pintas untuk yang belum lengkap | - |
| Menambah baris daftar induk (syarat bayar, kategori beban, templat, dan lain-lain) | 3 | Master per PT | Satu tempat untuk semua daftar pilihan | Jalan lama syarat bayar (tanpa tombol); Jalan lama templat dokumen (tanpa tombol) |
| Mengubah baris daftar induk | 4 | Master per PT | Satu tempat untuk semua daftar pilihan | Jalan lama syarat bayar (tanpa tombol); Jalan lama kategori beban (tanpa tombol); Jalan lama templat dokumen (tanpa tombol) |
| Menghentikan pemakaian satuan atau aturan konversi | 3 | Satu tombol nonaktif di Satuan | Satuan yang masih dipakai tidak bisa dimatikan | Nonaktifkan satuan (tanpa tombol); Ubah satuan, status (tanpa tombol) |
| Menetapkan isi satu satuan dalam satuan lain | 4 | Satuan dan faktor untuk ukuran tetap, aturan khusus hanya untuk kemasan | Isi satuan yang sudah dipakai PO berjalan tidak mengubah PO itu | - |
| Menentukan barang diisi ulang dengan membeli atau makloon | 2 | Rute utama di Produk & Varian | Permintaan beli, pesanan khusus, dan Saran Beli membaca rute utama (K-65, K-71) | Alat data master, Sumber restock |
| Barang baru (kode SKU) lahir | 11 | Induk artikel, lalu SKU | Setiap barang baru punya kode, induk, harga, dan tanda perlu dilengkapi menurut aturan yang sama (K-56) | Pesanan khusus lama, buat SKU; Otomatis saat pesanan khusus lama disetujui atau dijadikan pesanan penjualan |
| Menghentikan penjualan satu SKU | 3 | Tombol Nonaktifkan | Pesanan dan PO yang masih terbuka diperiksa dulu di semua cara | - |
| Melengkapi tahap, jenis kain, dan lini SKU lama | 3 | Tata kelola master | Perbaikan mengikuti induknya dan bisa dibatalkan | - |
| Membuat barang R&D boleh dijual | 4 | Rilis ke produksi di R&D | Semua cara membuka penjualan memeriksa rute (K-70) dan kelengkapan yang sama | - |
| Menambah warna ke Pustaka Warna | 3 | Pustaka Warna | Kode Pantone diperiksa kembar di semua cara | - |
| Menghentikan pemakaian warna | 2 | Tombol Nonaktifkan di Pustaka Warna | Izinnya sama dari tombol maupun form | - |

Aturannya sudah sama atau bedanya memang disengaja (6): membuat artikel (induk) baru; menghentikan harga khusus satu PT; melepas atau menonaktifkan baris daftar induk; membuat rute artikel (urutan langkah dari bahan sampai barang); membatalkan satu kelompok perbaikan master; mencetak kartu warna.

#### Pesanan khusus dan R&D (27)

| Pekerjaan | Pintu | Pintu resmi | Aturan yang disatukan | Ditutup |
|---|---|---|---|---|
| Meminta labdip, handfeel, atau proofing | 7 | Buat sample di R&D | Sample bisa disambungkan ke barang di pesanan khusus; syarat kain dasar sama | - |
| Memutus sample (pemenang dan harga) | 3 | Putuskan di layar Permintaan Sample | HP menanyakan cara hitung ongkos, warna pemasok, dan alasan uji seperti komputer (K-68) | - |
| Memberikan sample ke pelanggan | 2 | Pesanan Sample | Sample R&D untuk pelanggan menjadi Pesanan Sample, jadi punya surat jalan (S15, K-75) | - |
| Membatalkan pesanan sample | 2 | Batal di rincian pesanan | Uang pelanggan diurus sama seperti pesanan biasa, tetap tanpa jenjang persetujuan | - |
| Membuat pesanan sample | 3 | Checkout | Sample katalog menanyakan cara bayar, cara ambil, dan tanggal | - |
| Menyetujui bayar sample berbayar | 3 | Setujui Bayar | Aturan Persetujuan bayar sample berlaku di ketiga tombol | - |
| Mengajukan pesanan khusus | 4 | Form pesanan khusus baru | Komputer dan HP satu form | - |
| Menentukan perkiraan selesai pesanan khusus | 4 | Perkiraan selesai di pesanan khusus | Tanggal kirim pesanan penjualannya ikut berubah | - |
| Mengunci harga final pesanan khusus | 3 | Kunci harga per barang | Satu barang atau banyak diperiksa sama: barangnya sudah lahir, sudah disetujui pelanggan, tokonya boleh | - |
| Memindahkan tahap pesanan khusus | 3 | Otomatis mengikuti dokumennya | Tahap tidak bisa ditekan tanpa dokumen nyatanya | Tombol tahap dengan tangan (pesanan lama) |
| Pesanan khusus menjadi pesanan penjualan | 2 | Otomatis saat harga dikunci | Tombol ulang tampil selama pesanan penjualannya belum jadi, dan pembelian menunggunya | - |
| Membuat spesifikasi barang R&D | 4 | Sekaligus saat membuat sample | Kecocokan dengan induk barang diperiksa seperti di form spesifikasi | - |
| Menyetujui spesifikasi sehingga barang lahir | 5 | Setujui di rincian spesifikasi | Matriks divisi dan uji wajib diperiksa di semua tombol | - |

Aturannya sudah sama atau bedanya memang disengaja (14): mengingatkan ronde sample yang terlambat; mengirim permintaan sample ke pemasok; meminta contoh kain R&D; menilai hasil ronde sample; menetapkan harga sample per artikel; meneruskan pesanan sample ke gudang; memotong sample dari roll; melihat daftar pesanan khusus; mencatat keputusan pelanggan atas sample; menyetujui atau menolak pesanan khusus; penyetuju menolak pesanan khusus; mengajukan spesifikasi ke Manajer; menolak spesifikasi; mengubah spesifikasi.

#### Desain dan pemasaran (21)

| Pekerjaan | Pintu | Pintu resmi | Aturan yang disatukan | Ditutup |
|---|---|---|---|---|
| Mengajukan karya untuk dinilai | 5 | Ajukan di halaman desain | Desain dan permintaannya berpindah bersama | Jalan lama serah hasil; Jalan lama ajukan |
| Membuat karya desain | 3 | Unggah hasil dari permintaan | Asal, pelanggan, dan kategori ikut dari permintaannya | - |
| Mengarsipkan atau membuang desain | 2 | Arsipkan | Permintaannya ikut ditutup; desain arsip tidak bisa dipilih lagi | Hapus (tanpa tombol) |
| Menautkan desain ke barang | 5 | Pilih desain per varian lewat spesifikasi R&D | Menautkan di induk tidak menimpa varian yang sudah punya desain sendiri | - |
| Membuka ronde atau versi baru | 3 | Buat versi baru | Ronde baru selalu tercatat di riwayat | Jalan lama naik versi |
| Menyetujui desain | 6 | Setujui dan beri nilai di halaman desain | Permintaan Desain, HP, dan Pusat Persetujuan membuka jendela yang sama (S24) | Isian status pada Ubah desain; Jalan lama setujui |
| Meminta revisi desain | 4 | Minta revisi di halaman desain | Permintaan dan rondenya ikut berubah dari tombol mana pun | Jalan lama kembalikan |
| Melepas desain agar boleh dijual ke semua | 3 | Lepas untuk semua | Pembatalan pesanan khusus menawarkan pelepasan motif dan barangnya sekaligus | - |
| Mengkhususkan desain untuk satu pelanggan | 4 | Klaim disetujui | Pemilik lama selalu diperiksa dan dikabari | - |
| Menilai kinerja desainer | 4 | KPI Desainer | Orang, pembagi, dan bintang dihitung sama di semua layar | - |
| Membaca kinerja konten | 2 | Dasbor & Performa | Konten batal tidak dihitung di mana pun | - |
| Menghentikan konten yang tidak jadi | 2 | Batal beralasan | Konten batal tetap tersimpan dan bisa dihidupkan; tombolnya ditambahkan di layar | Hapus |
| Menjadwalkan tayang | 3 | Jadwalkan, atau geser di tampilan Minggu | Tanggal dan penanggung jawab tidak hilang dari cara mana pun | - |
| Mengubah isi konten | 2 | Kembalikan ke draf lalu ubah | Mengikuti jawaban C25 | - |
| Meminta desain ke tim desain | 4 | Form Minta desain baru | Kategori dan tenggat diisi di semua cara | - |
| Menugaskan desainer | 4 | Tetapkan di jendela rincian permintaan | Tombol Ambil benar-benar mengambil, desainer dikabari | - |

Aturannya sudah sama atau bedanya memang disengaja (5): membatalkan biaya kampanye; mengubah keterangan desain; mengunggah berkas karya; membuat konten; mengajukan draf permintaan desain.

#### Pembelian (24)

| Pekerjaan | Pintu | Pintu resmi | Aturan yang disatukan | Ditutup |
|---|---|---|---|---|
| Mendaftarkan barang versi pemasok (kode, nama, satuan) | 5 | Form Barang Pemasok | Satuan, PT, dan warna diperiksa sama dari semua cara | - |
| Menghentikan kontrak | 2 | Tutup di layar kontrak | Tarikan yang ditutup kurang mengembalikan jatah kontrak | - |
| Memakai lagi pemasok yang pernah dinonaktifkan | 2 | Tombol Aktifkan lagi di daftar pemasok | Sama untuk pemasok barang dan jasa | - |
| Mendaftarkan pemasok | 4 | Form pemasok | Satu data perusahaan untuk pemasok, mitra makloon, dan ekspedisi; nama dan NPWP kembar diberi tahu (S11) | - |
| Berhenti memakai pemasok | 3 | Tombol Nonaktifkan | PT dalam grup dan PO terbuka diperiksa di semua cara | Ubah status lewat jalan ubah pemasok (tanpa tombol) |
| Mengubah data pemasok | 5 | Form pemasok | Ganti rekening bank butuh orang kedua dan dikabarkan | Jalan pola label (tanpa tombol) |
| Meminta barang dibelikan | 8 | Form Permintaan Beli | Kebutuhan yang sudah diminta atau di-PO-kan ditampilkan; satuan dan pemasoknya diisi sama | Wizard pemenuhan (tanpa tombol) |
| Membatalkan PO | 4 | Batalkan PO di halaman PO | Tagihan, uang muka, tugas terima, permintaan, dan pesanan khususnya diperiksa dulu | - |
| Menutup PO yang barangnya kurang | 5 | Tutup PO | Semua cara menutup sisa menuntaskan tugas terima, permintaan, dan tagihannya | - |
| Mengubah PO yang sudah dibuat | 2 | Revisi PO | Aturan harga, pemasok, dan anggaran sama dengan membuat PO; yang sudah datang atau ditagih ikut diperiksa | - |
| Menyetujui atau menolak retur ke pemasok | 4 | Layar Retur ke Supplier | Pusat Persetujuan dan HP membuka jendela yang sama | - |

Aturannya sudah sama atau bedanya memang disengaja (13): melihat dan memeriksa pemasok; menandai permintaan harga sudah dikirim; mengajukan draf permintaan; membatalkan permintaan beli; mencetak permintaan beli; menyetujui atau menolak permintaan beli; menolak permintaan beli; mencetak PO; mengabari bahwa barang PO sudah datang; melihat dan memeriksa PO; mencetak retur beli; menerima kembali barang yang ditolak pemasok; menolak retur ke pemasok.

#### Penerimaan barang (7)

| Pekerjaan | Pintu | Pintu resmi | Aturan yang disatukan | Ditutup |
|---|---|---|---|---|
| Mencetak bukti terima barang | 3 | Bukti Kedatangan Barang | Bukti terima per PO tetap sebagai rekap | Dokumen penerimaan barang di rincian PO |
| Menaruh atau memindah roll di rak | 12 | Lokasi Rak dan Rak di HP | Kapasitas, larangan rak, dan roll yang ditahan diperiksa di semua cara | - |
| Membatalkan perintah simpan | 2 | Batalkan perintah simpan | Yang sudah jalan hanya bisa ditutup sesudah barangnya tiba atau kembali | - |
| Barang tiba di gedung tujuan | 7 | Catat muatan, lalu Tutup sisa | Roll yang tidak ada ditandai satu per satu dengan alasan | - |

Aturannya sudah sama atau bedanya memang disengaja (3): mencetak perintah simpan antar gedung; memberangkatkan barang ke gedung lain; mengatur cara baca surat jalan satu pemasok.

#### Stok (28)

| Pekerjaan | Pintu | Pintu resmi | Aturan yang disatukan | Ditutup |
|---|---|---|---|---|
| Membuat gudang dan lokasi | 4 | Gudang baru | Impor menanyakan milik PT mana | - |
| Menonaktifkan gudang | 2 | Tombol Nonaktifkan | Gudang yang masih berisi stok tidak bisa dimatikan dari mana pun | - |
| Mengubah data gudang | 2 | Rincian gudang | Kemampuan memotong diatur di sana juga | - |
| Opname dengan sapuan RFID | 2 | Sesi opname gudang | Komputer dan alat pindai menghitung PT dan gudang yang sama | - |
| Menyetujui atau menolak pindah gudang | 5 | Setujui di layar Pindah Gudang | Semua jendela menyebut akibatnya dan bisa menolak | - |
| Menerima barang pindahan | 5 | Terima per roll | HP, komputer, dan alat pindai menerima keadaan yang sama, termasuk yang dibatalkan di jalan | - |
| Mencari satu roll dari kode yang dipindai | 4 | Kartu roll | Mencari roll dari kode dijawab sama di komputer, HP, dan alat pindai | - |
| Melihat stok: fisik, tersedia, dipesan, akan datang | 8 | Status Stok & ATP | Tersedia, Dipesan, Akan datang, dan Siap dijanjikan punya satu arti di semua layar (S01, K04) | - |

Aturannya sudah sama atau bedanya memang disengaja (20): memutus penghapusan barang BS; melihat barang BS; mencatat karung BS masuk; menurunkan nilai barang BS; mengeluarkan barang tanpa pesanan (Barang Keluar Manual); menyusun rak gudang; membuat lot; mengubah keterangan dan status lot; membuka sesi opname; menghitung ulang opname; mengirim hasil hitung; menolak hasil opname; memberangkatkan pindah gudang; melaporkan masalah saat menerima; mencetak pindah gudang; menolak pindah gudang; admin Cutting menerima hasil potong; menyamakan nilai persediaan di buku besar dengan roll; memakai stok; melihat tugas gudang.

#### Pengiriman (14)

| Pekerjaan | Pintu | Pintu resmi | Aturan yang disatukan | Ditutup |
|---|---|---|---|---|
| Mengambil roll di rak untuk pesanan | 5 | Layar Ambil di HP gudang | Roll yang sudah dipindai di tugas lain ditolak; salah pindai bisa dilepas | Tugas gudang (Jalan lama, tanpa layar) |
| Memulai pengambilan yang ditahan sampai tanggal ambilnya | 3 | Otomatis pada tanggal ambilnya | Tidak menunggu ada yang membuka layar komputer | - |
| Roll untuk pesanan tidak ketemu, rusak, atau ditolak: dicarikan jalan keluarnya | 5 | Ganti roll dari layar Ambil | Roll yang tidak ketemu, rusak, atau ditolak sama-sama dicarikan gantinya dulu | - |
| Memeriksa roll yang naik ke truk (cek muat) | 5 | Cek muat per kiriman | Komputer, HP, dan alat pindai mengecek muatan truk yang sama | - |
| Daftar ekspedisi yang dipakai | 3 | Tab Ekspedisi | Semua form memilih dari daftar, tidak mengetik nama (S11) | - |
| Urutan toko yang didatangi sopir | 2 | Urutan tujuan di perjalanan | Sopir boleh mengubah, dan kantor melihat urutan yang sama | - |
| Menagihkan ongkir ke pelanggan (penjualan dan retur) | 3 | Tagihkan ke pelanggan di catatan ongkir | Mengikuti keputusan 24 Des no. 5; antrean ongkir retur punya tombol selesainya | - |
| Mengubah isi atau armada truk yang belum berangkat | 4 | Ubah perjalanan | Isi truk yang surat jalannya sudah terbit hanya berubah bersama surat jalannya | - |

Aturannya sudah sama atau bedanya memang disengaja (6): lembar daftar roll yang harus diambil; mencatat posisi kiriman di jalan; barang tidak bisa diserahkan ke toko; membatalkan catatan atau tagihan ongkir; membatalkan perjalanan truk; mencetak surat jalan.

#### Mutu, makloon, produksi (12)

| Pekerjaan | Pintu | Pintu resmi | Aturan yang disatukan | Ditutup |
|---|---|---|---|---|
| Membuat atau meminta SPK periksa mutu (barang datang, pesanan, retur, cek acak) | 10 | Beberapa cara tetap ada | Semua membuat SPK yang sama; retur yang belum disetujui tidak bisa dibuatkan | - |
| Membuka klaim ke mitra makloon | 4 | Klaim di order makloon | Satu klaim per kejadian, jadi barang rusak masih bisa diklaim sesudah klaim jumlah disetujui | - |
| Menambah mitra makloon | 2 | Layar Mitra Makloon | Yang ditambah cepat diberi tanda perlu dilengkapi; data perusahaannya satu dengan pemasok (S11) | - |

Aturannya sudah sama atau bedanya memang disengaja (9): menentukan petugas SPK periksa; memutus klaim makloon; membatalkan SPK makloon; membuat SPK makloon; mencetak surat makloon; menyetujui atau menolak SPK makloon; mengubah mitra atau batas selisih satu langkah; membuat tagihan ongkos perbaikan mitra; memutus bahan yang hilang di mitra.

#### Retur pelanggan (20)

| Pekerjaan | Pintu | Pintu resmi | Aturan yang disatukan | Ditutup |
|---|---|---|---|---|
| Menjemput barang retur dari toko | 4 | Jemputan sopir di perjalanan, atau dibawa sales | Dicatat per roll di keduanya; jadwal jemput diisi sekali | - |
| Mengirim barang retur kembali ke pelanggan | 5 | Kirim lewat perjalanan truk | Barang yang masih harus diantar belum ditulis sudah di pelanggan | - |
| Memutus nasib roll retur | 7 | Nasib barang sesudah QC | BS, Perbaikan, dan Ubah data roll menolak roll retur yang belum diputus | - |
| Menerima barang retur di gudang | 4 | Pindai terima per roll | Satu tombol barang tiba di belakang kiriman, retur, dan HP (S25); retur yang diantar toko ikut tampil | - |
| Mengirim barang retur ke Rancamalang | 3 | Kiriman retur | Truk dan sopirnya dipesan lewat perjalanan yang sama | - |
| Memproses uang retur pelanggan | 3 | Selesaikan per roll | Hanya alur pemeriksaan dua tahap (keputusan 24 Des no. 8, N01) | Selesaikan per barang (alur lama) |
| Mengembalikan barang ke PT lain dalam grup | 3 | Tujuan barang retur | PT pemasoknya selalu tahu ada barang yang harus diputus | - |
| Mengajukan retur dari pelanggan | 4 | Formulir retur | Hanya satu formulir (keputusan 24 Des no. 8, N01) | Pengajuan cara lama (tanpa tombol); Cek barang peralihan (tanpa tombol) |
| Menyetujui atau menolak retur pelanggan | 5 | Rincian retur | Semua tombol membuka jendela yang sama | - |
| Menolak retur | 3 | Tolak retur | Alasan wajib dan SPK-nya ikut ditutup | - |

Aturannya sudah sama atau bedanya memang disengaja (10): melihat dan memeriksa barang retur; membuat kiriman barang retur; memasukkan roll ke kiriman retur; membatalkan uang retur; meneruskan penyelesaian yang terhenti; membatalkan retur antar-PT; mengembalikan uang retur antar-PT; memindahkan kembali barang retur antar-PT; menyetujui retur antar-PT; menerima retur antar-PT.

#### Piutang dan faktur (30)

| Pekerjaan | Pintu | Pintu resmi | Aturan yang disatukan | Ditutup |
|---|---|---|---|---|
| Membebaskan denda | 2 | Bebaskan | Ubah nominal menjadi 0 diarahkan ke Bebaskan, dengan orang kedua yang sama | - |
| Membuat usulan denda telat bayar | 4 | Hitungan otomatis tiap pagi | Satu tagihan satu denda, dari tombol mana pun | - |
| Mengubah nominal denda | 2 | Ubah Nominal | Potongan yang diputus orang tidak ditimpa hitungan pagi | - |
| Membatalkan faktur pajak | 3 | Batalkan di layar asalnya | Faktur antar-PT dibatalkan berpasangan | - |
| Mengisi nomor seri faktur (NSFP) | 3 | Isi nomor seri | Nomor di pasangan antar-PT ikut terisi | - |
| Menerbitkan faktur pajak | 3 | Terbitkan faktur | Data pajak pembeli diperiksa sama di semua cara | - |
| Mencatat hasil menagih dan janji bayar | 6 | Catat hasil penagihan | Satu form dan satu daftar pilihan di komputer, HP, dan kartu pelanggan; janji bayar masuk pengingat (S05) | - |
| Mengingatkan pelanggan soal tagihannya | 9 | Catat hasil penagihan | Toko yang baru dihubungi otomatis tidak ditagih ulang, dari cara mana pun | - |
| Mengubah jatuh tempo atau cicilan | 3 | Ubah Jadwal | Keadaan telat pelanggan langsung ikut | - |
| Menghitung lebih atau kurang bayar | 3 | Selisih dihitung dari baris tagihan | Angkanya sama dengan yang ditagihkan ke toko | - |
| Membatalkan pembayaran pelanggan | 6 | Batalkan penerimaan di Riwayat penerimaan | Alasan, peringatan, dan nasib laporan bayarnya sama dari tombol mana pun | - |

Aturannya sudah sama atau bedanya memang disengaja (19): menerbitkan nota denda; mencetak faktur penjualan; melihat dan memeriksa faktur penjualan; membuang draf faktur; mencocokkan faktur pajak; mengganti faktur pajak; melihat faktur pajak; membuat draf faktur pajak; membuka kasus keuangan; menyelesaikan kasus; finance memeriksa nota kredit batal barang; menerbitkan nota kredit; melihat dan memeriksa penagihan; mencetak laporan piutang; uang pelanggan menjadi titipan; menganulir keputusan selisih; menutup sisa piutang tanpa uang masuk; menerima atau menolak laporan bayar; menolak uang masuk.

#### Hutang dan aset (30)

| Pekerjaan | Pintu | Pintu resmi | Aturan yang disatukan | Ditutup |
|---|---|---|---|---|
| Mengingatkan penyusutan yang belum dijalankan | 2 | Daftar periksa tutup buku | Yang diingatkan hanya aset yang memang waktunya | - |
| Mengubah data atau perkiraan umur aset | 3 | Satu tombol Ubah di rincian aset | Nama, kategori, dan nomor seri bisa diubah di sana | - |
| Membatalkan pembayaran ke pemasok yang salah | 5 | Batalkan pembayaran di dokumennya | Semua dokumen yang bisa dibayar bisa dibatalkan bayarnya | - |
| Membayar hutang ke pemasok atau mitra | 7 | Form Bayar pemasok | Orang kedua (K-17), nota debit, dan uang muka ditawarkan sama di semua cara membayar | Bayar di PO (sudah ditutup) |
| Meneruskan pembayaran yang berhenti di tengah | 3 | Tombol Lanjutkan | Tombol dan penyelesai otomatis menuntaskan hal yang sama | - |
| Membatalkan faktur pajak dari pemasok | 2 | Batalkan di Faktur Masukan | Ikut batal bersama tagihannya | - |
| Mencatat faktur pajak dari pemasok | 2 | Faktur Masukan | Nilai dan tanggalnya diambil dari tagihannya, juga untuk jasa | - |
| Mengajukan tagihan supaya menjadi hutang | 3 | Tombol Ajukan | Mengikuti jawaban C12 | Jalan kembar tagihan biaya |
| Membatalkan tagihan yang salah | 4 | Batalkan di rincian Tagihan | Faktur pajak, roll, dan kontrabonnya ikut diperiksa | Jalan kembar tagihan biaya |
| Mencatat tagihan barang atau jasa dari pemasok dan mitra | 6 | Buat tagihan dari PO, atau Cocokkan faktur mitra untuk jasa | Diskon, PPN, jatuh tempo, dan nomor faktur ganda diperiksa satu cara; daftar barang belum ditagih cukup di Hutang (K16) | - |
| Mengingatkan hutang yang jatuh tempo | 5 | Jatuh tempo yang tertulis di tagihan | Lonceng, meja, dan Tanya KN membaca tanggal dan sisa yang sama | - |
| Menolak tagihan yang diajukan | 4 | Tolak di rincian Tagihan | Tolak selalu berarti kembali ke draf | Jalan kembar tagihan biaya |
| Membayar uang muka yang disetujui | 2 | Bayar di panel uang muka | Juga bisa dipilih saat mencatat mutasi bank | - |
| Mencatat uang muka ke pemasok | 3 | Beri uang muka | Kelebihan bayar masuk saldo yang sama | - |
| Memotongkan uang muka ke tagihan | 3 | Usulan potongan otomatis | Berlaku untuk tagihan, kontrabon, dan makloon | - |
| Pemasok mengembalikan uang muka | 2 | Catat pengembalian di panel uang muka | Kasus memakai catatan yang sama | - |

Aturannya sudah sama atau bedanya memang disengaja (14): menyusutkan aset bulan ini; membuat templat tagihan atau jurnal bulanan; melanjutkan templat bulanan; menjeda templat bulanan; mengakhiri templat bulanan; mengubah templat bulanan; membayar kontrabon; mengingatkan tukar faktur; memeriksa (verifikasi) kontrabon; menyetujui kontrabon; mencocokkan faktur mitra dengan ongkos jasa; melihat dan memeriksa tagihan pemasok; mengubah tagihan pemasok; menyetujui uang muka pemasok.

#### Kas dan bank (28)

| Pekerjaan | Pintu | Pintu resmi | Aturan yang disatukan | Ditutup |
|---|---|---|---|---|
| Pemilik mengambil uang perusahaan (prive) | 2 | Transaksi Kas bila tunai, Catat dari mutasi bila lewat bank | Masuk catatan prive yang sama | - |
| Membatalkan kas masuk atau keluar yang sudah tercatat | 5 | Batalkan dari dokumen asalnya | Kas dan pembukuannya batal bersamaan | Balik jurnal di Buku Besar |
| Pengaju menarik pengajuan uang keluar | 3 | Tarik pengajuan di tempat mengajukannya | Tidak ada akibat ke uang | - |
| Orang kedua menyetujui uang keluar | 4 | Pusat Persetujuan | Satu aturan orang kedua untuk semua uang keluar | - |
| Mencatat uang masuk selain pembayaran pelanggan | 4 | Catat dari mutasi untuk bank, Transaksi Kas untuk tunai | Jenis pendapatannya dipilih, tidak ditampung sementara | Jurnal manual |
| Orang kedua menolak pengajuan uang keluar | 3 | Pusat Persetujuan | Alasan menolak wajib | - |
| Mengisi ulang kas kecil dari bank | 3 | Isi ulang dana tetap | Pindah Dana yang masih menunggu ikut dilihat | - |
| Mengatur kategori biaya dan akun bebannya | 2 | Pengaturan Kategori Beban | Kategori tanpa akun ditolak di semua form | Jalan lama |
| Membatalkan klaim reimbursement | 3 | Batalkan pembayaran klaim (tombol baru) | Klaim yang salah bayar bisa dibetulkan | - |
| Membayar hutang penggantian biaya ke karyawan | 3 | Bayar penggantian ke karyawan | Kelebihan LPJ dan reimbursement memakai aturan yang sama | - |
| Memindahkan uang antar rekening sendiri | 4 | Pindah Dana | Mutasi bank dan Kasus mencari Pindah Dana yang sudah ada sebelum membuat yang baru | - |
| Memasukkan mutasi rekening koran | 2 | Unggah berkas atau tempel teks | Mutasi yang sama dari dua berkas tidak masuk dua kali | Jalan baris terstruktur (tanpa tombol) |
| Membatalkan setoran sales | 3 | Batalkan penerimaan setoran di Titipan Sales (tombol baru) | Kwitansi tunai yang salah bisa dibetulkan | - |
| Mencatat uang pelanggan yang masih di tangan karyawan | 2 | Kwitansi tunai sebagai titipan sales | Semua uang di tangan karyawan ada di satu daftar | - |
| Menerima uang yang dipegang karyawan ke kas perusahaan | 3 | Titipan Sales | Uang yang disetor lewat bank dikenali dari mutasinya | - |
| Membatalkan uang muka | 3 | Batalkan pencairan, atau kembalikan utuh (tombol baru) | Uang muka yang salah atau tidak terpakai bisa ditutup | - |

Aturannya sudah sama atau bedanya memang disengaja (12): mencetak bukti kas; membuat bukti kas keluar/masuk (BKK/BKM); memutus selisih hitung kas; membatalkan Pindah Dana; mencetak pindah dana; menerima uang yang sedang di jalan; menetapkan rekening untuk kas lama tanpa rekening; mengubah atau menonaktifkan rekening; mencocokkan mutasi bank dengan catatan kas; memutus aturan cocok yang ditawarkan sistem; mengatur bentuk berkas mutasi bank; mencetak uang muka karyawan.

#### Pembukuan, pajak, antar-PT (24)

| Pekerjaan | Pintu | Pintu resmi | Aturan yang disatukan | Ditutup |
|---|---|---|---|---|
| Memeriksa belanja terhadap pagu anggaran | 5 | Anggaran | PO, faktur, kas, LPJ, mutasi bank, dan jurnal biaya diperiksa sama (K-12) | - |
| Menerbitkan jurnal yang belum atau gagal terbit | 6 | Ulang di Posting Gagal | Satu daftar untuk semua jenis dokumen | Sinkronkan; Jalan lama ulang jurnal kwitansi |
| Membatalkan atau membalik jurnal | 4 | Balik jurnal | Yang wajib dua orang saat dibuat, wajib dua orang saat dibatalkan | - |
| Memindahkan isi akun sementara ke akun yang benar | 2 | Reklas di panel akun sementara | Tidak bisa melebihi sisanya | - |
| Menghapus transaksi antar-PT dari laporan grup | 4 | Penghapusan otomatis | Draf dari Cari saldo tidak memuat yang sudah dihapus otomatis | - |
| Menyetor pajak ke negara | 5 | Setor pajak | Mutasi bank ditautkan ke setoran yang sudah ada | Transaksi Kas (ditolak bila katanya setor pajak) |
| Membuka lagi bulan yang sudah ditutup | 2 | Usul Buka Periode | Alasan, batas waktu, dan tutup otomatis berlaku juga untuk Buka kembali (K-04) | - |
| Menutup bulan atau tahun | 2 | Tutup buku | Tutup ulang memakai pemeriksaan yang sama | - |
| Membayar utang ke PT lain | 4 | Satu jendela bayar antar-PT | Tanggal, rekening, bukti, dan batalnya sama untuk semua jenis utang | - |
| Membeli barang dari PT lain dalam grup | 4 | Keputusan pemenuhan atau Permintaan Internal | Transaksi baru tetap untuk pindah barang tanpa pesanan | Wizard pemenuhan (tanpa tombol) |
| Mengingatkan utang antar-PT | 3 | Pengingat harian menurut tanggal bayar | Dikirim ke orang yang sama | - |
| Memindahkan barang jual beli antar-PT | 4 | Buat tugas gudang, lalu gudang menyetujui | Gudang menolak membuka lagi tombolnya; sudah dibayar pun barang masih bisa dikirim | Jalan lama tandai dikirim dan diterima |

Aturannya sudah sama atau bedanya memang disengaja (12): menyusun bagan akun; mengarsipkan PT; mengubah status PKP satu PT; mengubah data PT; mencocokkan buku pembantu dengan buku besar; menghentikan proses yang mati di tengah; mencatat jurnal manual; membatalkan setor pajak; mengunci lagi bulan yang dibuka sementara; mencatat pinjaman uang antar-PT; mencetak transaksi antar-PT; mengonfirmasi transaksi antar-PT.

#### SDM (29)

| Pekerjaan | Pintu | Pintu resmi | Aturan yang disatukan | Ditutup |
|---|---|---|---|---|
| Mencatat kehadiran karyawan | 6 | Absen di HP atau mesin | Telat, shift malam, dan dua cara absen di hari yang sama dihitung satu cara | - |
| Membetulkan absen yang salah atau belum lengkap | 3 | Satu form Betulkan absen | Keputusan HR tidak ditimpa impor ulang | - |
| Membatalkan cuti | 3 | Batalkan cuti | Absen semula dan sisa cutinya kembali; masuk kerja di hari cuti ikut diurus | - |
| Menetapkan jatah cuti | 2 | Tab Saldo Cuti dengan tombol Ubah jatah | Jatah tiap orang bisa berbeda dan beralasan | - |
| Membatalkan penggajian | 2 | Batalkan sebelum diposting, Anulir sesudahnya | Setoran BPJS dan pajak bulan itu diperiksa dulu | - |
| Menetapkan gaji pokok dan tunjangan karyawan | 3 | Riwayat Kompensasi | Gaji pertama ikut bertanggal seperti kenaikannya | - |
| Memberi insentif atau komisi ke sales | 4 | Satu sumber per PT per bulan gaji | Komisi otomatis atau Lembar Insentif, tidak pernah keduanya (K-22, N03, S27) | - |
| Membukukan beban komisi bulanan | 2 | Otomatis saat gaji diposting | Tombol akrual hanya untuk bulan yang gajinya belum diposting, jadi beban selalu sama dengan yang dibayar | - |
| Menyetor BPJS dan PPh 21 | 3 | Setoran & Pajak | Kas keluar biasa menolak setoran BPJS | Kas keluar manual |
| Menetapkan hari kerja, jam kerja, dan hari libur | 4 | Kalender kerja PT ditambah shift karyawan | Gaji, cuti, dan absen membaca hari kerja yang sama | - |
| Karyawan keluar dan aksesnya dihentikan | 3 | Tandai keluar, dengan tanggal yang ditanya | Akun, gaji terakhir, dan tugasnya ikut diurus | - |
| Memindahkan karyawan ke PT, departemen, atau jabatan lain | 4 | Pindahkan di Riwayat Kompensasi | Akun, lembur, masukan gaji, dan tugasnya ikut pindah atau diselesaikan | - |
| Menyetujui atau menolak lembur sampai dibayar | 2 | Setujui lembur | Yang disetujui sesudah gaji dibayar masuk bulan berikutnya; bisa dibatalkan | - |
| Menetapkan titik lokasi absen | 2 | Tab lokasi absen | PT yang belum mengisi titik tidak diberi titik contoh | - |
| Membatalkan masukan gaji | 3 | Batalkan dari dokumen asalnya | Status dan hutangnya ikut kembali | - |
| Menambah bonus, potongan, atau pembayaran lain ke gaji bulan ini | 4 | Antrean masukan gaji | Setiap masukan menyebut asalnya, dan yang sama tidak masuk dua kali (K-40) | - |
| Mengubah aturan gaji, pajak karyawan, dan sumber insentif | 4 | Pusat Pengaturan SDM | Beralasan, beriwayat, dan bertanggal | Setelan cara lama |
| Mengatur departemen dan jabatan | 2 | Struktur Organisasi | Departemen yang masih berisi tidak bisa dimatikan | - |
| Mengubah tarif komisi | 4 | Tarif komisi | Alasan dan nilai lama tersimpan di semua cara | - |

Aturannya sudah sama atau bedanya memang disengaja (10): membayar gaji; mencetak slip gaji; menghitung slip gaji; memposting jurnal gaji; mengesahkan atau mengembalikan Lembar Insentif; menyusun Lembar Insentif; membatalkan setoran BPJS atau PPh 21; mengajukan lembur; membuat lokasi absen; menetapkan target sales.

#### RFID, alat pindai, printer (20)

| Pekerjaan | Pintu | Pintu resmi | Aturan yang disatukan | Ditutup |
|---|---|---|---|---|
| Mencatat barang lewat gerbang | 2 | Gerbang cara baru | Semua lintasan masuk satu buku (N02) | Gerbang cara lama |
| Menindaklanjuti lintasan bermasalah | 5 | Antrean periksa gerbang | Satu tempat menindaklanjuti | Akui alarm di layar gerbang (cara lama); Tab Alarm: Akui dan Selesaikan (cara lama) |
| Mencetak label roll | 3 | Satu cara cetak label | Setiap cetakan tercatat dan isinya sama | - |
| Mendaftarkan perangkat RFID | 3 | Tambah perangkat | Tiap jenis alat didaftarkan dari satu formulir yang lengkap | - |
| Mengetahui alat masih menyala atau tidak | 4 | Satu keadaan alat | Alat yang mati tertulis mati di semua layar | Kabar dari gerbang cara lama |
| Mengganti kunci perangkat | 2 | Ganti kunci di layar Perangkat | Tiap jenis alat memang berbeda caranya | - |
| Mencabut perangkat | 3 | Cabut perangkat | Satu akibat untuk semua alat | - |
| Melepas tag dari roll | 2 | Lepas tag | Label yang terlanjur dicetak ikut dibatalkan | - |
| Memberi tag RFID ke roll yang belum punya | 6 | Cetak label RFID ke printer, atau tulis dengan alat pindai | Tag baru berlaku sesudah chipnya terbukti tertulis | - |
| Mengetahui di mana tag terakhir terbaca | 3 | Lokasi terakhir tag | Gerbang dan alat pindai sama-sama memperbaruinya | Gerbang cara lama |
| Mengganti tag roll dengan tag baru | 5 | Ganti tag | Satu syarat dan satu riwayat | - |

Aturannya sudah sama atau bedanya memang disengaja (9): mencatat label sudah tercetak; mencocokkan label yang tercetak dengan rollnya; menentukan dokumen yang sedang lewat gerbang; menutup urusan satu dokumen di gerbang; mencetak ulang label roll; memastikan label roll sesudah diterima; mengaktifkan lagi perangkat; menyetel perangkat RFID; melepas tag RFID.

#### Pengaturan, akun, dokumen (10)

| Pekerjaan | Pintu | Pintu resmi | Aturan yang disatukan | Ditutup |
|---|---|---|---|---|
| Mencetak atau mengunduh dokumen | 8 | Unduh PDF di Pusat Dokumen dan rincian dokumen | Satu bentuk per dokumen, dengan kop PT-nya | Dokumen penerimaan barang di rincian PO; Mesin lama surat pesanan |
| Mengirim dokumen atau kabar ke pelanggan dan pemasok | 5 | Jendela Kirim WhatsApp | Berkasnya benar-benar terkirim, dan semua kiriman tercatat | - |
| Mengubah nilai pengaturan | 12 | Pusat Pengaturan | Semua perubahan beralasan, beriwayat, dan benar-benar dibaca | Jalan lama setelan lot; Jalan lama kebijakan makloon; Jalan lama satuan penerimaan; Jalan lama toleransi satuan; Jalan lama setelan SDM; Jalan lama setelan gaji |
| Mengubah akun dan tautannya ke karyawan | 5 | Formulir akun | Hubungan akun dan karyawan hanya diubah di sana (S29) | - |
| Mengubah hak akses peran | 5 | Simpan peran | Pengaman izinnya sama | Jalan lama matriks izin |

Aturannya sudah sama atau bedanya memang disengaja (5): melihat dan memeriksa dokumen; mengganti kata sandi; mengingatkan keputusan yang menunggu; menjalankan tugas terjadwal; membangun ulang saldo piutang tersimpan.

#### Meja kerja dan laporan (8)

| Pekerjaan | Pintu | Pintu resmi | Aturan yang disatukan | Ditutup |
|---|---|---|---|---|
| Membaca angka usaha (penjualan, hutang, piutang, stok, laba) | 5 | Layar resmi tiap angka | Beranda, ringkasan, HP, dan Tanya KN mengambil angka dari sana (S02) | - |
| Melihat apa saja yang menunggu saya | 10 | Pusat Persetujuan untuk keputusan, Kotak Kerja untuk pekerjaan | Jumlahnya sama di semua layar | - |
| Memberi tahu orang bahwa ada yang harus dikerjakan | 5 | Giliran Anda | Satu kabar per langkah, ke orang yang boleh mengerjakannya, dan padam sendiri | - |
| Membuat tugas di Kotak Kerja | 5 | Buat tugas di Kotak Kerja | Semua cara menghasilkan tugas yang sama | - |
| Menandai tugas selesai | 3 | Tandai selesai di rincian tugas | Tugas yang selesai sendiri tidak menawarkan tombol di HP | - |
| Mengunduh data ke berkas | 7 | Pusat Export | Semua unduhan memakai isi, nama kolom, dan bentuk angka yang sama | - |

Aturannya sudah sama atau bedanya memang disengaja (2): memindai peringatan usaha; menyetujui atau mengabaikan kartu tindakan Tanya KN.

## Bagian C. Pertanyaan usaha lain (41)

Urut dari yang menahan perbaikan paling banyak. Bila Anda hanya sempat menjawab delapan, jawab delapan yang pertama. Pertanyaan yang datang belakangan mendapat nomor di belakang supaya jawaban lama tidak bergeser; di antaranya C30 juga menahan temuan berat. Perbaikan yang menunggunya boleh mulai dengan saran sebagai isian awal yang bisa Anda ubah, kecuali yang menyangkut data nyata.

**C01. Satu dokumen diubah atau dibatalkan, padahal sudah ada lanjutannya (pesanan punya PO, PO punya tagihan, truk punya surat jalan). Apa yang terjadi?**

* Pilihan: Lanjutannya ikut berubah sendiri; Ditahan sampai lanjutannya dibereskan; Dibiarkan, orang diingatkan.
* Saran: Barang dan uangnya belum jalan: ikut berubah, orangnya dikabari. Sudah jalan: ditahan, dan layarnya menunjukkan apa yang harus dibereskan dulu.
* Kalau dibiarkan seperti sekarang: Setiap perbaikan harus bertanya sendiri-sendiri, dan pasangan yang belum ditanya tetap berjalan dengan isi lama.
* Menahan 26 temuan, 18 berat: PG-004, 123, 126, 129, 141, 143, 201, 210, 240, 365, 390, 580, 732, 787, 814, 815, 976, 1021, 1076, 1108, 1152, 1166, 1254, 1269, 1295, 1305

**C02. Bolehkah kami memeriksa data nyata, hanya membaca, untuk mencari uang dan barang yang terlanjur tercatat dua kali?**

* Pilihan: Boleh, sesudah cadangan dibuat; Boleh, dijalankan orang Anda sendiri; Belum.
* Saran: Boleh, sesudah cadangan. Tanpa itu, pengunci anti-ganda bisa gagal dipasang karena data kembarnya sudah ada.
* Kalau dibiarkan seperti sekarang: Perbaikannya tetap jalan di layar, tetapi penguncian terakhirnya tidak bisa dipasang.
* Keputusan lama yang berhubungan: 24 Des, menunggu pemilik: data produksi (D19).
* Menahan 12 temuan, 12 berat: PG-366, 470, 474, 514, 552, 575, 914, 1077, 1078, 1106, 1135, 1136

**C03. Mulai nilai berapa pengurangan stok harus dilihat orang kedua (BS, hilang, terbuang, salah ukur, potong lebih)?**

* Pilihan: Setiap pengurangan; Di atas satu batas rupiah; Tidak perlu, cukup tercatat.
* Saran: Satu batas untuk semua pintu: di atas Rp1.000.000 menunggu orang kedua, sama dengan kas keluar. Dihitung dari nilai sebelum turun. Bisa diatur atau dimatikan per PT untuk tim kecil. Manajer dan Finance dikabari.
* Kalau dibiarkan seperti sekarang: Satu petugas tetap bisa menghapus nilai puluhan juta sekali tekan.
* Keputusan lama yang berhubungan: Masa penyesuaian 20 Des (A-3) membolehkan Ubah data roll langsung berlaku; untuk opname, batas nilai belum pernah Anda tentukan.
* Menahan 10 temuan, 5 berat: PG-314, 315, 338, 788, 910, 921, 922, 945, 946, 1029

**C04. Pesanan yang dibeli per roll: penggantinya harus roll utuh, atau boleh potongan asal jumlah yard-nya sama?**

* Pilihan: Roll utuh, jumlah roll sama; Boleh potongan; Tanya toko setiap kali.
* Saran: Roll utuh, jumlah roll sama. Selisih panjangnya ditagih atau dikembalikan. Berlaku untuk roll yang ditolak QC, tidak ketemu, dan pengganti retur.
* Kalau dibiarkan seperti sekarang: Toko menerima potongan 4 yard sebagai pengganti roll, dan pesanan per roll tidak bisa dikurangi.
* Menahan 4 temuan, 3 berat: PG-358, 722, 972, 1063

**C05. Toko hanya menerima sebagian roll, atau barang gagal diantar. Bagaimana tagihannya?**

* Pilihan: Tagihan langsung mengikuti yang diterima; Tagihan tetap penuh sampai retur disetujui; Tagihan ditahan sebesar yang ditolak sampai diputus.
* Saran: Sopir mencatat per roll. Bagian yang ditolak atau gagal ditahan dulu dari tagihan dan jatuh tempo, sales dikabari, lalu diputus: dikirim ulang atau dibatalkan.
* Kalau dibiarkan seperti sekarang: Toko tetap ditagih barang yang tidak pernah diterimanya.
* Menahan 5 temuan, 2 berat: PG-973, 975, 992, 993, 998

**C06. Barang khusus: wajib uang muka sebelum bahannya dibeli?**

* Pilihan: Wajib, dengan persen yang diatur per PT; Hanya untuk toko yang kreditnya tertahan atau wajib bayar di muka; Tidak wajib.
* Saran: Wajib, persennya diatur per PT. Manajer boleh melepas dengan alasan.
* Kalau dibiarkan seperti sekarang: Kain khusus tetap bisa dibeli untuk toko yang kreditnya tertahan.
* Menahan 5 temuan, 2 berat: PG-005, 023, 128, 139, 1294

**C07. Kapan barang khusus yang pesanannya batal boleh dijual ke toko lain?**

* Pilihan: Langsung terbuka saat batal; Sesudah manajer melepasnya; Tidak pernah.
* Saran: Saat membatalkan, layar menawarkan melepas motif dan barangnya; manajer yang memutus. Barang yang sudah datang tidak boleh terkunci selamanya.
* Kalau dibiarkan seperti sekarang: Stok menjadi mati: di contoh Rp40.800.000 dan Rp8.640.000.
* Menahan 3 temuan, 2 berat: PG-157, 170, 785

**C08. Rekening bank pemasok atau rekening gaji karyawan diganti: perlu orang kedua?**

* Pilihan: Ya, baru berlaku sesudah disetujui; Cukup dikabarkan; Tidak.
* Saran: Ya, untuk keduanya. Rekening barunya baru dipakai sesudah disetujui, dan layar bayar serta daftar gaji menandai rekening yang baru diganti.
* Kalau dibiarkan seperti sekarang: Satu orang, atau satu pesan WA palsu, cukup untuk membelokkan pembayaran atau gaji sebulan.
* Menahan 3 temuan, 2 berat: PG-806, 1114, 1364

**C09. Adakah karyawan yang bekerja melewati tengah malam (satpam, shift malam)?**

* Pilihan: Ada; Tidak ada.
* Saran: Kalau ada, sebut bagiannya; absennya dihitung sampai pagi. Kalau tidak ada, perbaikannya diundur.
* Kalau dibiarkan seperti sekarang: Yang shift malam terbaca tidak pulang, telat, atau lembur 8 jam.
* Menahan 2 temuan, 1 berat: PG-602, 1180

**C10. Uang keluar dan uang masuk: wajib foto bukti?**

* Pilihan: Wajib semua; Wajib di atas batas rupiah; Tidak wajib.
* Saran: Wajib di atas Rp1.000.000, berlaku untuk pengembalian ke pelanggan, bayar pemasok, Pindah Dana, setoran, dan antar-PT. Batasnya bisa diatur.
* Kalau dibiarkan seperti sekarang: Transfer yang salah tidak punya bukti untuk ditelusuri.
* Menahan 5 temuan, 0 berat: PG-558, 1094, 1125, 1160, 1349

**C11. Batas hari retur dan klaim: berapa, dan dihitung dari surat jalan atau dari barang diterima?**

* Pilihan: 7 hari; 21 hari; Angka lain.
* Saran: Satu angka di Pengaturan untuk pelanggan dan satu untuk pemasok, dan angka itu yang tercetak di surat jalan.
* Kalau dibiarkan seperti sekarang: Surat jalan terus menulis 7 hari sementara sistem menerima 21 hari; pemasok memakai 30 hari.
* Keputusan lama yang berhubungan: 24 Des, daftar aturan: menunggu jawaban.
* Menahan 3 temuan, 0 berat: PG-846, 848, 1006

**C12. Tagihan pemasok yang jumlah dan harganya cocok: boleh disahkan satu orang?**

* Pilihan: Boleh, berapa pun nilainya; Di atas batas rupiah butuh orang kedua; Selalu dua orang.
* Saran: Boleh satu orang bila cocok, karena PO dan barangnya sudah diputus orang lain. Tetapi selisih harga diberi batas rupiah, bukan hanya persen, dan selisih yang diterima punya akun sendiri.
* Kalau dibiarkan seperti sekarang: Selisih harga sampai 5% terus lewat tanpa dilihat siapa pun dan menggantung di pembukuan.
* Keputusan lama yang berhubungan: K-17 mengatur orang kedua saat membayar, bukan saat mengesahkan.
* Menahan 2 temuan, 0 berat: PG-528, 1120

**C13. Barang masih di truk pada 31 Desember: penjualan Desember atau Januari?**

* Pilihan: Saat surat jalan terbit; Saat toko menerima.
* Saran: Tetap saat surat jalan terbit, seperti sekarang. Daftar periksa tutup buku menyebut barang yang masih di truk, dan antar-PT mengikuti aturan yang sama.
* Kalau dibiarkan seperti sekarang: Angka akhir tahun bisa dipertanyakan akuntan.
* Menahan 2 temuan, 0 berat: PG-1159, 1168

**C14. Barang datang kurang sedikit (98 dari 100): boleh diselesaikan petugas tanpa lapor kendala?**

* Pilihan: Boleh sampai 2%; Tidak, selalu lapor.
* Saran: Boleh sampai 2%, tetapi selalu tercatat sebagai kekurangan pemasok.
* Kalau dibiarkan seperti sekarang: Satu petugas bisa menyelesaikan, petugas lain disuruh lapor untuk barang yang sama.
* Menahan 2 temuan, 0 berat: PG-882, 887

**C15. Yang menghitung barang datang boleh juga memutus kelebihannya sendiri?**

* Pilihan: Boleh; Harus orang lain.
* Saran: Boleh sebagai bawaan (tim kecil, sesuai jawaban Anda 13 Nov), tetapi bisa dikunci per gudang.
* Kalau dibiarkan seperti sekarang: Aturannya tetap berbeda antara cara lama dan Kedatangan.
* Keputusan lama yang berhubungan: Jawaban 13 Nov: aturan dua orang bisa diatur, bawaan satu orang.
* Menahan 2 temuan, 0 berat: PG-290, 890

**C16. Harga jual di bawah harga pokok (harga PT dan harga antar-PT): ditahan?**

* Pilihan: Ditahan sampai disetujui; Diperingatkan dan minta alasan; Bebas.
* Saran: Diperingatkan dan minta alasan, supaya obral tetap bisa jalan.
* Kalau dibiarkan seperti sekarang: Salah ketik harga langsung berlaku untuk semua toko.
* Keputusan lama yang berhubungan: 29 Nov G5 dan G20: jual rugi boleh tanpa komisi per yard, dan harga jual dibandingkan dengan harga pokok sesudah sistem berjalan.
* Menahan 2 temuan, 0 berat: PG-090, 1164

**C17. Selisih opname yang dihitung 31 Desember tetapi disetujui Januari: beban tahun lama atau tahun baru?**

* Pilihan: Tahun saat dihitung; Tahun saat disetujui.
* Saran: Tahun saat dihitung, selama Desember belum ditutup. Sejalan dengan K-13.
* Kalau dibiarkan seperti sekarang: Beban dan laba kedua tahun bergeser.
* Keputusan lama yang berhubungan: K-13 (pembukuan berkala bertanggal akhir periodenya).
* Menahan 1 temuan, 0 berat: PG-934

**C18. Toko pindah ke sales lain: pesanan yang belum terkirim ikut pindah?**

* Pilihan: Ikut sales baru; Tetap di sales lama.
* Saran: Sales baru mengurus pesanannya. Omzet dan piutangnya tetap milik sales yang membuat (K-21).
* Kalau dibiarkan seperti sekarang: Pesanan berjalan tidak ada yang mengurus bila sales lamanya sudah berhenti.
* Keputusan lama yang berhubungan: K-21 hanya mengatur angkanya.
* Menahan 1 temuan, 0 berat: PG-758

**C19. Giro yang belum cair: boleh melepas pesanan bayar di muka ke gudang?**

* Pilihan: Boleh; Menunggu cair; Boleh dengan izin manajer.
* Saran: Menunggu cair; manajer boleh melepas dengan alasan. Insentif dan batas kredit sudah menganggap giro belum cair bukan uang (K-20, K-31).
* Kalau dibiarkan seperti sekarang: Barang keluar untuk giro yang bisa ditolak bank.
* Keputusan lama yang berhubungan: K-20 dan K-31.
* Menahan 1 temuan, 0 berat: PG-1090

**C20. Hasil makloon lebih banyak dari perkiraan: mulai berapa persen harus disetujui?**

* Pilihan: Sama dengan batas kelebihan PO; Angka tersendiri; Tidak perlu.
* Saran: Sama dengan batas kelebihan PO, dengan alasan.
* Kalau dibiarkan seperti sekarang: Salah timbang 33% langsung menjadi stok dan tagihan jasa.
* Menahan 1 temuan, 0 berat: PG-1030

**C21. Kas kecil boleh minus?**

* Pilihan: Tidak; Boleh, dengan peringatan.
* Saran: Tidak, di semua pintu uang keluar.
* Kalau dibiarkan seperti sekarang: Empat dari enam pintu tetap bisa membuat kas kecil minus.
* Menahan 1 temuan, 0 berat: PG-559

**C22. Sample dari R&D untuk pelanggan: perlu surat jalan?**

* Pilihan: Ya, lewat Pesanan Sample; Tidak.
* Saran: Ya. K-75 sudah mewajibkan surat jalan untuk semua barang keluar.
* Kalau dibiarkan seperti sekarang: Sample keluar tanpa alamat, pengantar, dan bukti terima.
* Keputusan lama yang berhubungan: K-75.
* Menahan 1 temuan, 0 berat: PG-134

**C23. Pindah gedung di dalam satu lokasi: perlu surat jalan?**

* Pilihan: Ya; Cukup daftar roll untuk dibawa.
* Saran: Cukup daftar roll. Beda lokasi tetap wajib surat jalan (K-75).
* Kalau dibiarkan seperti sekarang: Petugas membawa puluhan roll tanpa kertas untuk mencocokkan.
* Keputusan lama yang berhubungan: K-75.
* Menahan 1 temuan, 0 berat: PG-909

**C24. Pelanggan minta motif lewat permintaan desain biasa: motifnya khusus untuk dia?**

* Pilihan: Ya; Tidak; Ditanya di form.
* Saran: Ditanya di form; bawaannya ya bila nama pelanggannya diisi.
* Kalau dibiarkan seperti sekarang: Motif pesanan satu toko bisa ditawarkan ke toko lain.
* Menahan 1 temuan, 0 berat: PG-181

**C25. Konten yang sudah disetujui diubah isinya: harus disetujui lagi?**

* Pilihan: Ya, untuk caption dan gambar; Tidak.
* Saran: Ya untuk caption dan gambar. Mengganti jam tayang tidak perlu.
* Kalau dibiarkan seperti sekarang: Yang tayang bisa berbeda dari yang disetujui.
* Menahan 1 temuan, 0 berat: PG-178

**C26. Gaji pertama karyawan baru: perlu disahkan?**

* Pilihan: Ya, seperti kenaikan gaji; Tidak.
* Saran: Ya, bila yang mendaftarkan tidak memegang izin mengesahkan gaji.
* Kalau dibiarkan seperti sekarang: Gaji awal berapa pun langsung sah.
* Menahan 1 temuan, 0 berat: PG-623

**C27. Barang keluar manual dan retur ke pemasok yang lewat gerbang RFID: boleh hijau?**

* Pilihan: Hijau bila ada dokumennya; Tetap merah, dibuka petugas.
* Saran: Hijau bila dokumennya sah.
* Kalau dibiarkan seperti sekarang: Setiap truk retur mengunci gerbang, lama-lama alarmnya diabaikan.
* Menahan 1 temuan, 0 berat: PG-647

**C28. Pemeriksaan retur menemukan rusaknya karena toko, padahal uangnya sudah dikembalikan. Bagaimana?**

* Pilihan: Dibiarkan; Ditagih kembali ke toko; Diputus manajer satu per satu.
* Saran: Diputus manajer satu per satu; bila ditagih, menjadi tagihan baru ke toko.
* Kalau dibiarkan seperti sekarang: Kerugian yang bukan milik kita tetap kita tanggung: di contoh Rp5,49 juta dari Rp9,86 juta.
* Keputusan lama yang berhubungan: 24 Des, daftar aturan no. 1: uang diproses sebelum barang diperiksa.

**C29. Bolehkah sopir menerima uang dari toko?**

* Pilihan: Tidak boleh; Boleh, dicatat sebagai titipan sopir sampai disetor.
* Saran: Boleh, dengan cara yang sama seperti tunai di tangan sales.
* Kalau dibiarkan seperti sekarang: Uang yang dibawa sopir tidak punya tempat mencatat.
* Keputusan lama yang berhubungan: 29 Nov D1 mengatur tunai di tangan sales saja.

**C30. Plafon kredit toko diisi Rp0. Artinya tidak boleh utang, atau tanpa batas?**

* Pilihan: Tidak boleh utang; Tanpa batas, seperti sekarang.
* Saran: Tidak boleh utang. Tanpa batas dipilih lewat pilihan tersendiri, bukan dengan angka nol.
* Kalau dibiarkan seperti sekarang: Toko yang mau Anda hentikan justru bebas utang: di uji, pesanan Rp11.100.000 langsung lolos sesudah plafonnya dinolkan.
* Menahan 1 temuan, 1 berat: PG-1268

**C31. Toko menambah barang di pesanan lama sampai melewati plafonnya. Ditahan, atau cukup manajer diberi peringatan?**

* Pilihan: Ditahan seperti pesanan baru; Manajer diberi peringatan saat menyetujui; Dibiarkan.
* Saran: Ditahan seperti pesanan baru. Izin kreditnya menyebut nilai dan hanya berlaku sampai nilai itu.
* Kalau dibiarkan seperti sekarang: Pesanan kecil bisa dinaikkan melewati plafon tanpa penyetujunya tahu, sedangkan pesanan baru dengan nilai yang sama ditolak.
* Keputusan lama yang berhubungan: Pengaturan "Periksa kredit saat nilai pesanan naik" sudah ada, bawaannya mati.
* Menahan 2 temuan, 0 berat: PG-1258, 1271

**C32. Pesanan menunggu keputusan manajer lebih dari 3 hari. Barangnya tetap ditahan, atau lepas?**

* Pilihan: Tetap ditahan sampai diputus; Lepas sesudah 3 hari, seperti sekarang; Ada batas tersendiri untuk yang menunggu manajer.
* Saran: Batas tersendiri: ditahan paling lama 7 hari selama menunggu, manajer diingatkan tiap hari, dan sales dikabari sebelum barangnya lepas.
* Kalau dibiarkan seperti sekarang: Pesanan gugur dan barangnya terjual ke toko lain hanya karena manajernya libur, dan salesnya tidak dikabari.
* Menahan 2 temuan, 0 berat: PG-021, 1257

**C33. Kalau suatu saat sebuah PT berhenti menjadi PKP, pesanan yang sudah disepakati dengan PPN diapakan?**

* Pilihan: Dihitung ulang tanpa PPN; Dibatalkan dan dibuat baru; Belum akan terjadi, tunda dulu.
* Saran: Dihitung ulang tanpa PPN mulai tanggal berhentinya, dan faktur pajak tidak bisa diterbitkan sesudah tanggal itu. Tanyakan dulu ke konsultan pajak Anda.
* Kalau dibiarkan seperti sekarang: PT yang sudah bukan PKP tetap memungut PPN dan menerbitkan faktur pajak untuk pesanan lama.
* Keputusan lama yang berhubungan: K-08 hanya mengatur tempat mengisi status PKP.
* Menahan 1 temuan, 0 berat: PG-1361

**C34. Barang retur datang ke gudang, padahal salesnya belum mengajukan. Boleh diterima?**

* Pilihan: Diterima dulu, sales melengkapi pengajuannya; Ditolak dan dibawa pulang.
* Saran: Diterima dulu dan ditandai menunggu pengajuan, supaya barangnya tidak tergeletak tanpa catatan.
* Kalau dibiarkan seperti sekarang: Barangnya ada di gudang tetapi tidak tercatat di mana pun.
* Menahan 1 temuan, 0 berat: PG-1059

**C35. Retur ke pemasok ditolak manajer. Barang cacatnya diapakan?**

* Pilihan: Kembali ke pemeriksa mutu untuk diputus ulang; Dianggap rusak dan menjadi milik kita.
* Saran: Kembali ke pemeriksa mutu. Hak menagih ke pemasok tidak hilang hanya karena satu dokumen ditolak.
* Kalau dibiarkan seperti sekarang: Barang cacat pemasok tinggal di gudang dan hanya bisa dijadikan BS bernilai nol.
* Menahan 1 temuan, 0 berat: PG-854

**C36. Kain dipakai sendiri, misalnya untuk pajangan toko atau contoh di kantor. Siapa yang menyetujui?**

* Pilihan: Manajer menyetujui; Cukup dicatat, tanpa persetujuan; Tidak pernah terjadi.
* Saran: Satu tombol "Pemakaian sendiri" yang disetujui manajer, dengan nama beban tersendiri.
* Kalau dibiarkan seperti sekarang: Pemakaian sendiri tercampur dengan kain yang hilang, dan tidak ada yang menyetujui.
* Menahan 1 temuan, 0 berat: PG-1326

**C37. Adakah kain milik orang lain yang dititipkan di gudang (titipan toko atau pemasok)?**

* Pilihan: Ada; Tidak ada.
* Saran: Kalau ada, rollnya diberi tanda titipan: tidak ikut dijual dan tidak ikut dinilai. Kalau tidak ada, dilewati.
* Kalau dibiarkan seperti sekarang: Bila ada, kain titipan bisa terjual dan ikut dihitung sebagai harta PT.
* Menahan 1 temuan, 0 berat: PG-1329

**C38. Pernahkah pemasok mengirim langsung ke tempat celup, atau tempat celup mengirim langsung ke toko?**

* Pilihan: Sering; Kadang; Tidak pernah.
* Saran: Kalau sering atau kadang, dibuatkan jalannya: barang tidak dicatat lewat gudang, dan surat jalannya menyebut tempat asal yang benar.
* Kalau dibiarkan seperti sekarang: Barang harus dicatat seolah lewat gudang, jadi stok gudang memuat barang yang tidak pernah ada di sana.
* Menahan 1 temuan, 0 berat: PG-1337

**C39. Adakah toko yang juga menjadi pemasok, sehingga tagihannya bisa saling dihapus?**

* Pilihan: Ada; Tidak ada.
* Saran: Kalau ada, dibuatkan dokumen saling hapus yang disetujui dua pihak. Kalau tidak ada, dilewati.
* Kalau dibiarkan seperti sekarang: Orang keuangan harus mencatat uang masuk dan keluar yang tidak pernah terjadi.
* Menahan 1 temuan, 0 berat: PG-1355

**C40. Kartu Warna diberikan ke pelanggan, atau hanya untuk orang dalam?**

* Pilihan: Diberikan ke pelanggan; Hanya untuk orang dalam; Dua macam cetakan.
* Saran: Dua macam: yang untuk pelanggan tanpa nama pemasok.
* Kalau dibiarkan seperti sekarang: Pelanggan membaca nama pemasok tiap warna.
* Menahan 1 temuan, 0 berat: PG-777

**C41. Permintaan Pembelian yang dicetak: perlu enam tanda tangan, atau cukup dua?**

* Pilihan: Cukup dua (peminta dan penyetuju); Tetap enam.
* Saran: Cukup dua, sesuai yang benar-benar menyetujui di layar. Bentuk lama yang enam dihapus.
* Kalau dibiarkan seperti sekarang: Dua bentuk cetakan tetap beredar.
* Menahan 1 temuan, 0 berat: PG-862

Pertanyaan lama di luar audit ini yang masih menunggu Anda (PPN ongkir, data pribadi, cadangan di luar server, titik pesan bawaan, dan lain-lain) tetap di `docs/gelombang-besar/KEPUTUSAN.md`, `docs/gelombang-besar/LOG.md`, dan `docs/rfid/KEPUTUSAN_GATE_RFID.md`.
