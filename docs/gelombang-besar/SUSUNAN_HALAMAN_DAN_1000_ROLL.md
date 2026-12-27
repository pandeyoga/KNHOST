# Susunan halaman, pesanan 1.000 roll, dan foto surat jalan

> **Ditampung (pemilik, 27 Des 2026).** Laporan saja; belum ada kode yang diubah. Dijalankan di data uji sampai tersimpan. Pembaca foto ditirukan karena kuncinya
> tidak ada di komputer uji, jadi ketepatan membaca tulisan belum dinilai. Laporan lengkap dengan gambarnya ada pada pemilik ("Laporan temuan KNHOST").

## Jawaban

* Susunan halaman gudang dan pengiriman **belum bagus**: isian untuk satu pekerjaan terpecah di beberapa halaman. Barang datang punya empat pintu, mengirim barang tiga cara.
* Pesanan 1.000 roll **bisa** dikirim dengan banyak mobil dan bertahap beda hari (930 roll terkirim, 9 perjalanan dan 1 ambil sendiri, sisa 70 roll ditutup; jumlah barang dan piutang cocok).
  Kelemahannya, aplikasi mengenal pesanan, belum mengenal isi tiap mobil.
* Foto surat jalan **lebih dari 5 halaman ditolak**. Tiga batas bertumpuk: jumlah halaman, panjang jawaban pembaca, dan waktu tunggu 60 detik. Permintaan pemilik: tidak dibatasi.

## Gudang di komputer (SG, 18 masalah, 7 berat)

| Nomor | Masalah | Berat | Usul |
|---|---|---|---|
| SG-01 | Jendela tahan roll tertutup kepala tabel dan tombol Unduh | Berat | Tampilkan jendela tahan dan lepas tahan di lapisan paling depan, seperti jendela lain. Sesudah itu periksa semua jendela yang dibuka dari dalam tabel. |
| SG-02 | Barang datang punya empat pintu, hanya satu yang meminta surat jalan | Berat | Pakai satu cara terima. Semua tombol Terima membuka kedatangan baru yang pemasok, pesanan, dan gudangnya sudah terisi. Tab Terima per PO cukup menjadi riwayat. |
| SG-03 | Sesudah penerimaan ditutup tidak ada jalan ke label, QC, dan rak | Berat | Sesudah ditutup, tampilkan daftar roll yang baru masuk dengan tiga tombol: Cetak semua label, Kirim ke QC, Taruh di rak. Di daftar taruh rak tambahkan kotak pindai dan taruh yang terbaru di atas. |
| SG-04 | Petugas membuat kedatangan lalu mendapat layar kosong | Sedang | Ganti layar kosong dengan kalimat jelas: menunggu Admin Gudang mengisi surat jalan, beserta tombol ingatkan. Lebih baik lagi, izinkan petugas langsung menghitung roll sambil surat jalan diisi. |
| SG-05 | Petugas melihat tulisan tidak ada selisih padahal barang kurang 30 yard | Berat | Untuk petugas ganti tulisannya menjadi: hitungan terkirim, Admin Gudang sedang mencocokkan. Jangan menulis cocok kalau angkanya tidak diperiksa di layar itu. |
| SG-06 | Isian surat jalan dan QC terpecah dan jauh dari datanya | Sedang | Buat dua kolom: foto menempel di kiri, isian di kanan. Baris diketik langsung di tabel, dan cukup satu tombol: Simpan dan mulai hitung. Pakai satu penunjuk langkah saja. |
| SG-07 | Pesanan 133 roll: tombol simpan jauh di bawah dan letak rak kosong | Berat | Kotak pindai dan jumlah terambil menempel di atas dan selalu terlihat, tombol Ambil langsung menyimpan. Daftar diurutkan menurut rak dengan kode yang terbaca. Kumpulkan semua barang satu pesanan dalam satu layar. |
| SG-08 | Pindah gudang: 161 roll tanpa kotak cari dan jendela menutup tiap langkah | Sedang | Beri kotak pindai di pemilih roll, dan roll yang dicentang langsung ikut. Saat mengirim, satu jendela tetap terbuka: daftar roll dengan rak, pindai satu per satu, lalu Berangkatkan. Tirukan jendela penerimaannya yang sudah bagus. |
| SG-09 | Gudang tujuan tidak diberi tahu ada barang yang sedang datang | Berat | Begitu barang berangkat, masukkan ke Kotak Kerja gudang tujuan sebagai Terima pindahan, lengkap dengan umur dan tombol Terima. Kirim pemberitahuan ke petugas tujuan. |
| SG-10 | Ringkasan opname di Meja Gudang menulis nol hitungan dan nol selisih | Berat | Pakai angka yang sama dengan jendela kedua. Lebih baik langsung buka jendela kedua, karena isinya sudah lengkap dan jelas. |
| SG-11 | Membuat opname meminta pilihan yang sudah diketahui dan menawarkan rak salah | Sedang | Gudang petugas langsung terisi. Nama, gudang, dan bagian rak ditanya dalam satu jendela. Isian rak ditemukan mulai dari rak yang sedang dihitung, dan rak lain ditandai sebagai salah tempat. |
| SG-12 | Penolakan baru muncul di akhir, ada yang tertutup jendela | Sedang | Tampilkan pesan di jendela yang sedang dibuka, di dekat isian yang salah. Bila orang tidak berhak, kunci dari awal dan tulis siapa yang bisa, seperti di Susunan gudang yang sudah benar. |
| SG-13 | Beranda petugas berisi daftar stok, bukan pekerjaan hari ini | Sedang | Jadikan satu halaman Kerja hari ini sebagai beranda petugas dan Admin, dikelompokkan: masuk, keluar, pindah, potong, retur, opname. Tombol di daftar langsung membuka tempat bekerja. |
| SG-14 | Lima baris menu bertumpuk dan pekerjaan berbeda dicampur di satu tab | Sedang | Beri nama menu sesuai pekerjaan: Barang Masuk, Barang Keluar, Pindah Gudang, Stok, Opname, Barang Bermasalah. Paling banyak satu baris tab di dalamnya. Susunan lengkap ada di berkas usulan. |
| SG-15 | Tiga layar stok hampir sama, angka siap dijanjikannya berbeda jauh | Sedang | Satukan menjadi satu layar Stok per barang dengan saringan gudang yang selalu terlihat. Rincian ditahan, dipesan, dan di jalan muncul saat baris ditekan. Satu rumus untuk satu nama. |
| SG-16 | Mencari satu roll gagal kalau tidak tahu layar yang benar | Sedang | Buat satu kotak cari di atas yang mengenal nomor roll, pesanan, surat jalan, rak, dan nama pekerjaan. Hasil nomor roll langsung membuka Jejak Barang, yang isinya sudah bagus. |
| SG-17 | Tempat menerima retur tersembunyi di tab Pengiriman | Sedang | Tombol Terima langsung membuka daftar roll retur dengan centang atau pindai, gudang petugas sudah terisi, dan satu tombol Terima. Sesudah itu tetap tampilkan petunjuk QC yang sekarang sudah baik. |
| SG-18 | Barang cacat ditangani di tiga menu yang tidak saling menyambung | Sedang | Satu menu Barang Bermasalah berisi ditahan, perbaikan, BS, dan penghapusan. Dari Jejak Barang cukup satu tombol: Laporkan masalah, lalu pilih tahan, perbaiki, atau jadikan BS. Tulis alasan tolak yang sebenarnya. |

## Pengiriman di komputer (SK, 18 masalah, 6 berat)

| Nomor | Masalah | Berat | Usul |
|---|---|---|---|
| SK-01 | Tidak ada satu halaman yang menceritakan pesanan dengan banyak mobil | Berat | Buat satu halaman "Kiriman pesanan" yang terbuka dari nomor pesanan di layar mana pun: angka dipesan, di jalan, diterima, gagal, dan sisa dalam roll dan yard, lalu satu baris per mobil. Isinya sudah ada di kertas Rekap Pengiriman, tinggal dibawa ke layar dan ditambah yang gagal dan yang dijadwalkan. |
| SK-02 | Ada tiga cara mengirim, dan yang paling menonjol justru cara lama | Berat | Tetapkan satu pintu: Susun perjalanan. Tombol "Buat pengiriman" dan "Kirim semua" dihapus dari layar, dan 42 surat jalan lama dibereskan sekali lewat satu daftar khusus. |
| SK-03 | Muatan mobil diisi dalam yard, padahal barang dimuat per roll | Berat | Isi muatan dengan jumlah roll atau pilih rollnya, yard dihitung sendiri. Tampilkan daya angkut di samping nama mobil. Nomor roll yang berurutan diringkas, misalnya "RL-27266 sampai RL-27279, 14 roll". |
| SK-04 | Jumlah yang sudah masuk mobil lain tidak ditampilkan saat membagi muatan | Berat | Tulis tiga angka di papan dan di isian: jumlah pesanan, sudah masuk mobil (sebut nomornya), dan sisa. Isian langsung terisi sisa itu. Baris yang seluruhnya sudah masuk mobil tidak lagi bisa dipilih. |
| SK-05 | Sesudah mobil berangkat, rincian perjalanannya tidak punya langkah lanjutan | Berat | Jadikan perjalanan satu-satunya catatan. Tombol Tiba, Gagal, Posisi, dan Bukti terima ada di setiap tujuan di dalam rincian perjalanan. |
| SK-06 | Kiriman gagal tampak selesai berwarna hijau dan hilang dari daftar kerja | Berat | Beri status merah "Gagal, perlu diurus" di semua daftar sampai barang dikirim ulang atau kembali ke gudang, dan taruh di urutan teratas halaman pertama. |
| SK-07 | Menyelesaikan kiriman gagal harus bolak-balik di dua layar | Sedang | Saat menekan Gagal, tanyakan sekaligus: kirim ulang (tanggal dan mobil) atau kembali ke gudang. Satu alasan, satu layar. |
| SK-08 | Mobil yang baru berangkat belum tampak di Daftar pengiriman | Sedang | Baca ulang daftar setiap kali tab dibuka dan sesudah ada mobil berangkat. Ingat tab terakhir ketika halaman dimuat ulang. |
| SK-09 | Cek muat ada di menu lain, jauh di bawah, dan diulang untuk setiap mobil | Sedang | Tampilkan cek muat di dalam rincian perjalanan, tepat di bawah tulisan "Belum siap", dengan tombol periksa dan tombol izinkan beserta alasannya. |
| SK-10 | Rincian perjalanan menyebut plat mobil lain dan kesiapan yang bertentangan | Sedang | Bagian kesiapan memakai mobil dan jumlah milik perjalanan ini. Satu kalimat petunjuk saja, dan bila belum siap sebutkan langkah yang kurang. |
| SK-11 | Nomor resi wajib diisi, tetapi kotaknya tersembunyi di menu titik tiga | Sedang | Tampilkan kotak Nomor resi langsung di rincian, di dekat tombol Berangkat, bila yang dipilih ekspedisi. Begitu juga sopir bila belum ditentukan. |
| SK-12 | Ongkir diketik di beberapa tempat, sebagian tidak pernah masuk daftar Ongkir | Sedang | Satu tempat saja: kotak Ongkir di rincian perjalanan, berisi biaya, siapa yang menanggung, dan nomor tagihan. Angkanya selalu tampak di sana. |
| SK-13 | Membayar dan menagihkan ongkir terhenti di tengah dan pindah tiga menu | Sedang | Mendaftarkan ekspedisi sekaligus membuat pemasoknya. Pesan "belum dinyalakan" diberi tautan ke pengaturannya. Sesudah draf jadi, tulis siapa berikutnya dan beri tautan ke tagihannya. |
| SK-14 | Sisa tagihan pesanan berbeda Rp 420.000 di dua tab yang bersebelahan | Sedang | Kedua tab memakai satu angka. Sebut dengan nama yang dipahami: "Ongkos kirim KSC/SJ-00050, Rp 420.000". |
| SK-15 | Tahap pesanan sudah "Diterima pelanggan" padahal baru satu mobil yang sampai | Sedang | Tahap kiriman ditulis sebagai bagian: "Diterima 14 dari 41 roll, 1 mobil di jalan". Baru dianggap selesai bila semua kiriman sampai. |
| SK-16 | Papan Rencana kirim menyembunyikan jumlah barang dan alasan tombol mati | Sedang | Tampilkan jumlah roll dan yard sebagai kolom sendiri. Tulis "Pilih kiriman dulu" di tombol yang mati. Pakai satu arti terlambat di semua layar. |
| SK-17 | Data mobil, sopir, dan ekspedisi diatur di empat tempat yang tidak tersambung | Sedang | Satukan menjadi satu layar Data kirim berisi Mobil, Sopir, dan Ekspedisi. Kilometer, BBM, dan tol diisi di rincian perjalanan yang sudah tahu mobil, sopir, dan tujuannya. |
| SK-18 | Hal kecil yang menambah langkah di layar pengiriman | Ringan | Pindahkan pesan ke bagian atas, gabungkan dua langkah tiba menjadi satu, dan pakai satu nama untuk satu hal. |

## Gudang, QC, dan sopir di HP (SH, 18 masalah, 6 berat)

| Nomor | Masalah | Berat | Usul |
|---|---|---|---|
| SH-01 | Layar muat menyuruh naikkan 1.006,94 yard ke truk yang hanya dijatah 503 yard | Berat | Layar muat dibuka per truk: nomor polisi, jatah truk ini (10 roll, 503 yard), dan daftar rollnya. Roll yang dipindai itulah yang masuk surat jalan. Sisa pesanan ditulis terpisah: "belum punya truk". |
| SH-02 | Barang yang sudah diambil tidak bisa dibagi ke dua truk dari HP | Berat | Di layar muat ada tombol "Bagi ke truk": pilih truk, pindai roll, lalu berangkatkan yang sudah dipindai saja. Sisanya otomatis menunggu truk berikutnya, hari ini atau hari lain. |
| SH-03 | Label roll yang belum dicetak baru ketahuan di pintu truk, lalu muatan tertahan | Berat | Sesudah selesai menghitung, tombol berikutnya adalah "Cetak label", baru "Taruh di rak". Roll yang labelnya belum keluar diberi tanda sejak layar ambil barang, bukan baru di layar muat. |
| SH-04 | Saat sinyal putus, layar berjanji menyimpan, padahal pekerjaannya tidak tersimpan | Berat | Foto dan tombol sopir, hitung roll, dan cek muat ikut disimpan di HP lalu dikirim sendiri. Selama belum bisa, pita harus berkata jujur: "Tombol di layar ini perlu sinyal". |
| SH-05 | Opname: panjang yang diukur hilang kalau rollnya sudah telanjur dipindai | Berat | Ketuk roll di daftar untuk mengisi panjangnya, kapan saja selama opname belum dikirim. Memindai ulang dengan ukuran baru mengganti ukuran lama. Bagian yang dihitung dipilih dengan memindai rak. |
| SH-06 | Satu truk datang tersebar di dua layar, empat kali pindah tangan, 46 ketukan untuk 4 roll | Berat | Tab Masuk memakai satu kartu per truk atau surat jalan. Di dalamnya semua barang, tombol langkah berikutnya, dan tulisan "menunggu Admin". Kedatangan yang menunggu Admin muncul paling atas di Meja, dan yang mendapat giliran dikabari. |
| SH-07 | Layar periksa surat jalan di HP adalah formulir komputer yang disempitkan | Sedang | Foto menempel di atas dan bisa diperbesar. Barang dipilih dari isi PO, jadi yang diketik hanya jumlah dan roll. Satu tombol saja di bawah: "Benar, mulai hitung". |
| SH-08 | Pekerjaan harian petugas tersembunyi di menu Lainnya | Sedang | Tab Masuk berisi semua yang datang: truk pemasok, pindah gudang, retur, karung. Tab Keluar berisi semua yang pergi: ambil, potong, muat, truk. Rak, cari barang, dan opname jadi satu tab. Lainnya hanya untuk yang jarang. |
| SH-09 | Ambil barang: tidak ada barang berikutnya, dan pesanan 420 roll jadi 45 layar gulir | Sedang | Satu layar per pesanan, roll dikelompokkan menurut rak. Sesudah satu barang selesai, tombolnya "Barang berikutnya: CLOVERTEA, 2 roll". Data alamat pelanggan dilipat supaya daftar roll langsung terlihat. |
| SH-10 | Penempatan rak: roll yang baru datang tenggelam di antara 4.700 roll lama | Sedang | Yang baru datang hari ini di paling atas, dikelompokkan per kiriman. Stok lama dipisah menjadi pekerjaan sendiri. Sesudah menerima apa pun, tombol berikutnya selalu "Taruh di rak". |
| SH-11 | Sopir memakai dua macam layar untuk pekerjaan yang sama, yang satu berbelit | Sedang | Semua kiriman sopir memakai layar perjalanan, walau hanya satu toko. Kartu di Hari ini punya satu tombol besar sesuai langkahnya: Foto muatan, Berangkat, Sudah tiba, Serahkan. |
| SH-12 | Truk dan sopir baru dipilih sesudah barang dinyatakan berangkat | Sedang | Truk, sopir, dan tanggal dipilih di layar muat, sebelum Berangkatkan. Surat jalan yang baru dibuat otomatis terpilih, tanggal lampau diganti hari ini, dan sopir yang sedang di jalan tidak bisa dipilih. |
| SH-13 | Admin bisa menugaskan pemeriksaan ke orang yang tidak bisa mengerjakannya | Sedang | Yang tampil hanya orang yang boleh mengisi SPK itu, dengan jabatan yang benar. Penugasan cukup dari kartu di Meja: pilih orang, selesai. |
| SH-14 | QC tidak diberi tahu letak roll, dan roll yang salah tidak ditegur | Sedang | Kartu SPK menampilkan alasan sales, tanggal kirim, dan rak tiap roll. Pindai roll di layar periksa membuka roll itu, atau menegur bila bukan bagian SPK. |
| SH-15 | Retur yang barangnya belum sampai tampil siap diperiksa QC | Sedang | Pisahkan "Sudah sampai" dan "Belum sampai". Yang belum sampai tidak bisa diperiksa dan tidak dihitung di angka tab. |
| SH-16 | Mencari "BABY CRUSH hijau" kosong, padahal barangnya ada 312 roll | Sedang | Cari per kata: semua kata ada di nama barang, urutannya bebas. Bila kosong, tampilkan yang paling mirip. |
| SH-17 | Biaya jalan tidak bisa dicatat sopir, petugas mengetik ulang isinya | Ringan | Sesudah tujuan terakhir, sopir melihat "Biaya jalan": solar, tol, parkir, foto struk, km pulang. Yang lain terisi sendiri dari perjalanan. |
| SH-18 | Pilihan rapat, isian tanpa kamera, dan nama hari yang tidak terbaca | Ringan | Baris pilihan dibuat 48 titik di HP, nama hari diberi warna terang, dan setiap isian nomor roll punya tombol Kamera. |

## Pesanan 1.000 roll dengan banyak mobil (KS, 17 masalah, 3 berat)

| Nomor | Masalah | Berat | Usul |
|---|---|---|---|
| KS-01 | Barang yang dibeli per roll tidak bisa dibagi ke dua kiriman saat memesan | Sedang | Kiriman bisa dibagi per roll: isi jumlah rollnya, atau pilih rollnya. Sistem mengambil roll utuh. |
| KS-02 | Pesanan ditolak saat disimpan karena selisih 0,01 yard dari pilihan sistem sendiri | Sedang | Pilihan yang ditawarkan sistem selalu bisa disimpan. Bila ada penolakan, sebutkan nama barangnya dan tetap simpan isian yang lain. |
| KS-03 | Mobil yang direncanakan membawa 117 roll hanya mendapat surat jalan 20 roll | Berat | Mobil membawa roll sampai jumlah rencananya terpenuhi, berapa pun banyaknya roll, dalam satu surat jalan. Tampilkan "117 dari 117 roll" sebelum surat diterbitkan. Bila kurang, tombol Terbitkan tetap ada untuk melengkapi surat yang sama. |
| KS-05 | Membagi muatan hanya dengan angka yard, tanpa jumlah roll, berat, dan sisa | Sedang | Isian per mobil memakai roll ("75 roll, 3.744,91 yard, kira-kira ... kg") dan menampilkan sisa yang belum punya mobil. Sediakan tombol "sisanya ke mobil ini". |
| KS-06 | Satu roll untuk mobil lain menahan mobil yang sudah selesai dicek | Berat | Cek muat dihitung per mobil: roll yang naik ke mobil itu saja. Mengambil roll untuk mobil lain tidak membatalkan mobil yang sudah selesai. Kalimat di layar juga dibetulkan, sekarang tertulis "1 kiriman siap" dan "Belum siap" bersamaan. |
| KS-07 | Surat pengambilan 1.000 roll memuat baris palsu dan roll yang hilang | Sedang | Cetak dari daftar roll pesanan: yang belum diambil kosong kotaknya, yang sudah diambil diberi tanda. Sediakan pilihan per kiriman atau per petugas supaya tidak 54 halaman. |
| KS-08 | Tidak ada satu layar yang menunjukkan terkirim, di jalan, gagal, dan sisa per mobil | Sedang | Satu bagian di pesanan: dipesan, diterima, di jalan, gagal, belum dikirim, dalam roll dan satuannya masing-masing, lalu satu baris per mobil per hari. Contohnya ada di bagian usul. |
| KS-09 | Surat jalan yang dibatalkan tampil sebagai pengiriman biasa dan nomornya kembar | Ringan | Yang batal dicoret atau disembunyikan. Nomor pengiriman hanya untuk yang berlaku. Jam memakai waktu Jakarta. |
| KS-10 | Ongkir satu mobil ditagih menjadi 5 nota, seluruhnya 12 nota untuk 5 mobil | Sedang | Satu mobil ke satu pelanggan menjadi satu baris ongkir. Untuk pesanan yang dikirim berkali-kali, Finance bisa menggabungkan ongkir beberapa hari menjadi satu nota. |
| KS-11 | Mobil yang gagal kirim tertulis Selesai di daftar perjalanan | Sedang | Tulis "Selesai, 1 gagal" dengan warna merah, dan hitung perjalanan gagal di bagian atas halaman. |
| KS-12 | Satu roll dipindai gudang mengunci jumlah dan kiriman seluruh pesanan | Berat | Yang dikunci hanya roll yang sudah diambil. Kiriman yang belum disentuh tetap bisa ditambah, dikurangi, dipindah tanggal, atau dibatalkan, dengan persetujuan yang sama seperti sekarang. |
| KS-13 | Pesanan tertulis Sudah Diambil padahal baru 1 dari 927 roll dipindai | Ringan | Tulis "Sedang diambil, 1 dari 927 roll". |
| KS-14 | Tugas ambil 200 roll tidak punya petugas dan tidak bisa dibagi | Sedang | Admin Gudang membagi tugas ke beberapa orang, misalnya 200 roll menjadi 4 bagian 50 roll menurut rak. Kartu menampilkan jumlah roll dan nama petugas. |
| KS-15 | Piutang dan penjualan dicatat saat surat jalan terbit, termasuk mobil yang gagal | Sedang | Ini perlu keputusan pemilik: apakah penjualan diakui saat surat jalan terbit, saat berangkat, atau saat diterima. Paling sedikit, laporan piutang menandai barang yang gagal atau belum berangkat. |
| KS-16 | Dua roll yang ditolak pelanggan tetap tercatat diterima dan ditagih | Sedang | Saat serah terima, sopir memilih roll yang ditolak dan alasannya. Roll itu langsung keluar dari tagihan dan menunggu diterima gudang. |
| KS-17 | Hal kecil pada pesanan besar | Ringan | Daftar roll dilipat per barang ("200 roll, lihat"). Pengurangan menanyakan kiriman mana. Tanggal ditulis per mobil. Cetakan panjang dibuat di belakang lalu diberi kabar. |
| KS-18 | Banyak petugas memindai pesanan yang sama tidak membuat pekerjaan lebih cepat | Sedang | Antrean cukup per tugas atau per roll, bukan per pesanan. Ukur ulang di komputer server yang sebenarnya. |

## Foto surat jalan dengan banyak halaman (FS, 23 masalah, 10 berat)

| Nomor | Masalah | Berat | Usul |
|---|---|---|---|
| FS-01 | Surat jalan lebih dari 5 halaman ditolak seluruhnya, tidak satu halaman pun dibaca | Berat | Hapus batas jumlah halaman. Baca satu per satu di latar, sehingga 60 halaman hanya berarti lebih lama, bukan gagal. |
| FS-02 | Surat jalan 5 halaman berisi 160 roll juga gagal, walau masih di dalam batas | Berat | Baca per halaman, sehingga satu jawaban hanya berisi sekitar 30 sampai 50 roll. Pesan di layar menyebut apa yang harus dilakukan, tanpa istilah token. |
| FS-03 | Pembaca hanya ditunggu 60 detik, surat jalan besar gagal sesudah 3 menit | Berat | Pindahkan pembacaan ke latar dan per halaman. Layar tidak menunggu, dan halaman yang terlambat diulang sendiri. |
| FS-04 | Halaman yang tidak terbaca hilang diam-diam dari hasil | Berat | Tiap halaman punya status sendiri: siap, gagal, atau kosong. Baris yang rollnya kurang menyebut halaman yang belum terbaca. |
| FS-05 | Halaman yang difoto dua kali menggandakan roll atau menghapus semua rinciannya | Berat | Kenali halaman ganda dari berkasnya, dari nomor halaman yang tercetak, dan dari isinya. Tanyakan mana yang dipakai sebelum rollnya dihitung. |
| FS-06 | Halaman susulan tidak bisa ditambah dan satu halaman tidak bisa dibaca ulang | Sedang | Sediakan tambah, ganti, buang, urutkan, dan baca ulang untuk tiap halaman sampai kedatangan ditutup. Halaman lain tidak ikut berubah. |
| FS-07 | Roll kiloan selalu ditandai ragu, dan 20 roll bisa hilang saat satu dibetulkan | Berat | Perlakukan kilogram setara yard: dijumlahkan, dicocokkan, ditampilkan, dan dibetulkan per roll. Daftar koreksi menampilkan satu baris per roll, bukan satu kotak teks. |
| FS-08 | Di HP, foto surat jalan diambil satu per satu tanpa nomor halaman | Sedang | Kamera tetap terbuka untuk halaman berikutnya. Tiap foto diberi nomor, jumlahnya tampak, dan galeri banyak foto serta PDF diterima. |
| FS-09 | Sinyal putus saat mengirim foto membuat kedatangan dobel | Sedang | Kirim ulang melanjutkan kedatangan yang sama dari foto yang belum terkirim. Foto dikirim di latar dan layar menulis "4 dari 12 terkirim". |
| FS-10 | HP petugas menulis surat jalan sudah dibaca padahal gagal | Sedang | Tampilkan keadaan sebenarnya kepada petugas, misalnya "halaman 4 buram, foto ulang", dengan tombol foto ulang di tempat yang sama. |
| FS-11 | Halaman 12 ke atas tidak bisa dibuka di layar periksa komputer | Sedang | Pakai tombol sebelum dan sesudah, kotak nomor halaman, serta daftar gambar kecil yang bisa digulir dengan status tiap halaman. |
| FS-12 | Truk kedua untuk barang yang sama tidak bisa dihitung selama truk pertama belum selesai | Berat | Izinkan beberapa kedatangan menghitung barang PO yang sama, dengan sisa PO dihitung dari semuanya. Selama belum bisa, sebutkan alasannya tepat di barisnya. |
| FS-13 | Layar hitung 1.000 roll sepanjang 39 layar, dan kotak isinya berjauhan | Sedang | Tampilkan satu barang pada satu waktu, dengan kotak isi yang selalu terlihat. Daftar roll bisa dicari dan disaring "belum diukur". Nama lot ikut ditulis di tombol HP. |
| FS-14 | Roll yang dihitung petugas tetap tertulis belum diukur, roll yang kurang tidak disebut | Berat | Sesudah hitungan selesai, pasangkan roll dengan surat jalan memakai lot dan ukuran terdekat. Tampilkan hanya roll yang tidak punya pasangan atau ukurannya beda. |
| FS-15 | Roll yang kurang ukurannya tidak bisa diklaim, dan roll kiloan kurang ditulis cocok | Sedang | Nilai toleransi per roll juga, bukan hanya per baris. Beri tombol klaim pada roll yang kurang, dan bandingkan kilogram seperti yard. |
| FS-16 | Roll yang belum datang dianggap selesai, lalu susulannya tidak bisa diterima | Berat | Saat menutup, tanyakan: sisanya menyusul atau dianggap selesai. Bila ada roll yang belum datang, PO tetap terbuka secara bawaan. |
| FS-17 | SPK pemeriksaan mutu hanya memuat 500 roll, 100 roll lainnya lolos tanpa tercatat | Berat | Muat semua roll ke SPK dan tampilkan per halaman. Keputusan hanya berlaku untuk roll yang ada di SPK. |
| FS-18 | Menaruh 998 roll di rak harus satu per satu, dan yang sudah ditaruh tetap tampil | Sedang | Tampilkan hanya roll yang belum punya rak, dikelompokkan per barang dan lot. Sediakan pilihan menaruh satu lot atau satu palet sekaligus. |
| FS-19 | Menghitung 1.000 roll mengirim ulang seluruh surat jalan setiap kali satu roll disimpan | Sedang | Simpan roll sebagai catatan sendiri dan jawab hanya roll yang berubah. Sediakan penyimpanan banyak roll sekaligus. |
| FS-20 | Cetak label pesanan besar berjalan 500 roll sekali, cetak ulangnya berhenti di 500 | Ringan | Beri tombol "Cetak semua 998 label" di kedatangan yang baru ditutup. Daftar cetak ulang dibagi per halaman. |
| FS-21 | PDF di atas 10 MB dan foto format iPhone ditolak saat diunggah | Ringan | Naikkan batas untuk PDF dan pecah per halaman di server. Ubah HEIC menjadi JPG secara otomatis. |
| FS-22 | Pembacaan yang gagal tetap memakan biaya, dan sebagian tidak tercatat | Sedang | Catat perkiraan biaya untuk tiap percobaan, termasuk yang habis waktu. Dengan baca per halaman, yang diulang hanya satu halaman. |
| FS-23 | Hal kecil di layar periksa surat jalan | Ringan | Nama barang dan lot selalu tampil, foto tetap terlihat di sampingnya, dan semua angka serta pesan memakai bahasa sehari-hari. |
