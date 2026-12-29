# Jawaban pemilik atas audit pintu ganda

> Diisi pemilik di halaman laporan pada 28 Desember 2026, 00.40 sampai 01.02 WIB. Semua 63 nomor terjawab. Versi mesin: `hasil/B/jawaban_pemilik.json`.
> Jawaban ini menetapkan arah. Perbaikan mulai sesudah pemilik memintanya.

## Yang berbeda dari saran, atau diberi catatan

| No | Pertanyaan | Jawaban | Artinya di aplikasi | Catatan pemilik (apa adanya) |
|---|---|---|---|---|
| C06 | Barang khusus: wajib uang muka sebelum bahannya dibeli? | lihat catatan | Pengaturan uang muka pesanan khusus: bawaan per PT, bisa ditetapkan lain per pelanggan (wajib dengan persen, atau tidak wajib). | barang khusus ini special order kah ? dari pesanan khusus kah ? jika iya maka ada dua treatment berbeda ada yang harus dp ada pula yang tidak tergantung customer jadi saya ingin ini bisa di konfigurasi |
| C08 | Rekening bank pemasok diganti: perlu orang kedua? | Cukup dikabarkan | Rekening langsung berlaku. Manajer dan Finance dikabari, dan form bayar menandai rekening yang baru diganti. |  |
| C09 | Adakah karyawan yang bekerja melewati tengah malam (satpam, shift malam)? | Ada | Lembur melewati tengah malam dan shift malam dihitung sampai pagi. Pengaturannya siap walau belum ada yang memakai. | ada yang lembur namun shift langsung belum ada karena security itu dari outsourcing, namun saya ingin system sudah ready jika nanti ada |
| C10 | Uang keluar dan uang masuk: wajib foto bukti? | lihat catatan | Pengaturan bukti: tidak wajib (bawaan), wajib semua, atau wajib di atas nominal. | bisa di konfigurasi beserta nominal, bisa wajib semua atau dengan batas. default tidak wajib. |
| C11 | Batas hari retur dan klaim: berapa? | lihat catatan | Pengaturan batas hari, terpisah untuk pelanggan dan pemasok, dan angka itu yang tercetak. Yang lewat batas tetap bisa diretur dan hanya diberi tanda. | bisa di konfigurasi harinya semua default sesuaikan namun untuk di retur tetap bisa di override jika pun saya set hari tersebut dan sudah lewat, diberikan penanda saja |
| C12 | Tagihan pemasok yang jumlah dan harganya cocok: boleh disahkan satu orang? | Boleh, berapa pun nilainya | Satu orang boleh mengesahkan tagihan yang cocok, tanpa batas nilai. |  |
| C14 | Barang datang kurang sedikit (98 dari 100): boleh diselesaikan petugas tanpa lapor kendala? | Tidak, selalu lapor | Berapa pun kurangnya, petugas melapor kendala. |  |
| C28 | Pemeriksaan retur menemukan rusaknya karena toko, padahal uangnya sudah dikembalikan. Bagaimana? | Diputus manajer satu per satu | Manajer memutus dan keputusannya tercatat: ditagih kembali ke toko, atau dibukukan sebagai kerugian. | ya ini diputuskan oleh manager dan dicatat keputusanya bisa bayar kembali customernya atau menjadi kerugian. |
| C29 | Bolehkah sopir menerima uang dari toko? | Tidak boleh | Tidak ada pencatatan uang di HP sopir. |  |

## Pertanyaan lain

| No | Pertanyaan | Jawaban | Isinya |
|---|---|---|---|
| C01 | Satu dokumen diubah atau dibatalkan, padahal sudah ada lanjutannya (pesanan punya PO, PO punya tagihan, truk punya surat jalan). Apa yang terjadi? | ikut saran | Barang dan uangnya belum jalan: ikut berubah, orangnya dikabari. Sudah jalan: ditahan, dan layarnya menunjukkan apa yang harus dibereskan dulu. |
| C02 | Bolehkah kami memeriksa data nyata, hanya membaca, untuk mencari uang dan barang yang terlanjur tercatat dua kali? | ikut saran | Boleh, sesudah cadangan. Tanpa itu, pengunci anti-ganda bisa gagal dipasang karena data kembarnya sudah ada. |
| C03 | Mulai nilai berapa pengurangan stok harus dilihat orang kedua (BS, hilang, terbuang, salah ukur, potong lebih)? | ikut saran | Satu batas untuk semua pintu: di atas Rp1.000.000 menunggu orang kedua, sama dengan kas keluar. Dihitung dari nilai sebelum turun. Bisa diatur atau dimatikan per PT untuk tim kecil. Manajer dan Finance dikabari. |
| C04 | Pesanan yang dibeli per roll: penggantinya harus roll utuh, atau boleh potongan asal jumlah yard-nya sama? | ikut saran | Roll utuh, jumlah roll sama. Selisih panjangnya ditagih atau dikembalikan. Berlaku untuk roll yang ditolak QC, tidak ketemu, dan pengganti retur. |
| C05 | Toko hanya menerima sebagian roll, atau barang gagal diantar. Bagaimana tagihannya? | ikut saran | Sopir mencatat per roll. Bagian yang ditolak atau gagal ditahan dulu dari tagihan dan jatuh tempo, sales dikabari, lalu diputus: dikirim ulang atau dibatalkan. |
| C07 | Kapan barang khusus yang pesanannya batal boleh dijual ke toko lain? | ikut saran | Saat membatalkan, layar menawarkan melepas motif dan barangnya; manajer yang memutus. Barang yang sudah datang tidak boleh terkunci selamanya. |
| C13 | Barang masih di truk pada 31 Desember: penjualan Desember atau Januari? | ikut saran | Tetap saat surat jalan terbit, seperti sekarang. Daftar periksa tutup buku menyebut barang yang masih di truk, dan antar-PT mengikuti aturan yang sama. |
| C15 | Yang menghitung barang datang boleh juga memutus kelebihannya sendiri? | ikut saran | Boleh sebagai bawaan (tim kecil, sesuai jawaban Anda 13 Nov), tetapi bisa dikunci per gudang. |
| C16 | Harga jual di bawah harga pokok (harga PT dan harga antar-PT): ditahan? | Diperingatkan dan minta alasan | Diperingatkan dan minta alasan |
| C17 | Selisih opname yang dihitung 31 Desember tetapi disetujui Januari: beban tahun lama atau tahun baru? | ikut saran | Tahun saat dihitung, selama Desember belum ditutup. Sejalan dengan K-13. |
| C18 | Toko pindah ke sales lain: pesanan yang belum terkirim ikut pindah? | ikut saran | Sales baru mengurus pesanannya. Omzet dan piutangnya tetap milik sales yang membuat (K-21). |
| C19 | Giro yang belum cair: boleh melepas pesanan bayar di muka ke gudang? | ikut saran | Menunggu cair; manajer boleh melepas dengan alasan. Insentif dan batas kredit sudah menganggap giro belum cair bukan uang (K-20, K-31). |
| C20 | Hasil makloon lebih banyak dari perkiraan: mulai berapa persen harus disetujui? | ikut saran | Sama dengan batas kelebihan PO, dengan alasan. |
| C21 | Kas kecil boleh minus? | Tidak | Tidak |
| C22 | Sample dari R&D untuk pelanggan: perlu surat jalan? | ikut saran | Ya. K-75 sudah mewajibkan surat jalan untuk semua barang keluar. |
| C23 | Pindah gedung di dalam satu lokasi: perlu surat jalan? | Cukup daftar roll untuk dibawa | Cukup daftar roll untuk dibawa |
| C24 | Pelanggan minta motif lewat permintaan desain biasa: motifnya khusus untuk dia? | ikut saran | Ditanya di form; bawaannya ya bila nama pelanggannya diisi. |
| C25 | Konten yang sudah disetujui diubah isinya: harus disetujui lagi? | ikut saran | Ya untuk caption dan gambar. Mengganti jam tayang tidak perlu. |
| C26 | Gaji pertama karyawan baru: perlu disahkan? | ikut saran | Ya, bila yang mendaftarkan tidak memegang izin mengesahkan gaji. |
| C27 | Barang keluar manual dan retur ke pemasok yang lewat gerbang RFID: boleh hijau? | ikut saran | Hijau bila dokumennya sah. |
| P1 | Pemeriksa otomatis menahan kode yang membuat pintu kedua, atau cukup memperingatkan? | ikut saran | Menahan, tetapi hanya untuk masalah baru. Masalah lama dicatat dan jumlahnya hanya boleh turun. |
| P2 | Pintu lama wajib ditutup bersamaan dengan lahirnya pintu baru? | ikut saran | Ya. Fitur pengganti belum dianggap selesai sebelum yang lama ditutup. |
| P3 | Mulai menyetujui pintu resmi dari pekerjaan mana? | ikut saran | Uang keluar, uang masuk, dan stok masuk; sekitar 20 pekerjaan dulu. |
| P4 | Kode aplikasi masih bisa dibaca siapa pun di internet. Dijadikan privat? | ikut saran | Ya, sesudah versi baru terpasang. Setelah privat, server perlu kunci baca; langkahnya saya pandu. |

## Usul cara kerja: semua 30 disetujui

| No | Pekerjaan | Pintu resminya |
|---|---|---|
| A01 | Barang dari pemasok datang | **Kedatangan** saja: foto surat jalan, hitung per roll, putuskan selisihnya, tutup. |
| A02 | Menambah stok tanpa PO | **Barang Masuk Manual** untuk barang datang tanpa PO. **Pendaftaran awal** untuk stok lama di rak. Yang ditemukan lebih saat dihitung: **Opname**. |
| A03 | Opname | **Hitung per roll**, dipindai di HP atau komputer. |
| A04 | Menahan kain dan menandai sedang dikerjakan | **Tahan per roll** dari kartu roll atau SPK. Kain yang dikerjakan lewat **Perbaikan** atau perintah kerja produksi. |
| A05 | Memindahkan kain ke gedung lain | **Pindah Gudang** untuk beda lokasi. **Perintah simpan** hanya di dalam satu lokasi. |
| A06 | Kain hilang, rusak, atau salah ukur | Hilang: **Opname**. Rusak: **Turunkan ke BS**. Dipakai sendiri: **Barang Keluar Manual**. Salah ukur: **Ubah data roll**. Batas nilai dan orang keduanya satu. |
| A07 | Siapa yang membawa barangnya | **Susun perjalanan** di Rencana kirim, juga untuk satu toko. Sopir melihat satu layar **Perjalanan**. |
| A08 | Menerbitkan surat jalan | **Terbitkan dari perjalanan**. Isinya roll yang dicek muat untuk truk itu. **Kirim satu muatan** hanya untuk ambil sendiri. |
| A09 | Mengganti alamat, tanggal, atau cara kirim | Sales: **Atur kiriman**. Logistik: **Tetapkan pengiriman**. |
| A10 | Menyatakan barang sudah diterima toko | **Bukti terima di pengirimannya**, per roll: diterima, ditolak, tidak ada. Pesanan selesai sendiri sesudah semua kiriman berbukti. Ambil sendiri: **Serahkan dengan kode**. |
| A11 | Data mobil dan catatan pemakaiannya | **Armada** di Pengiriman. Kilometer dan biaya truk antar terisi dari perjalanannya; menu Kendaraan untuk pemakaian lain. |
| A12 | Mencatat dan membayar ongkir | **Satu catatan ongkir**: pilih kirim ke pelanggan, barang masuk, atau retur. Dibayar dari catatan itu. |
| A13 | Harga jual | **Harga per PT** satu-satunya tempat mengganti harga, untuk satu PT atau semuanya sekaligus. Harga pesanan yang sudah jalan hanya lewat **Ubah pesanan**, dengan persetujuan. |
| A14 | Harga khusus satu toko | Harga seterusnya: **Harga per Pelanggan**. Harga untuk satu pesanan: **Ajukan harga khusus** di pesanannya. Memutus: **Pusat Persetujuan**. |
| A15 | Melepas roll pesanan | **Lepas roll**, satu atau semua. Pesanannya tetap hidup sebagai Pending. |
| A16 | Mengubah dan membatalkan pesanan khusus | **Ubah** dan **Batalkan** di pesanan khususnya, untuk satu barang atau semua. Pesanan penjualan, desain, sample, permintaan beli, dan PO-nya ikut diputus. |
| A17 | Layar Penjualan Saya | **Pesanan**, dengan saringan Keep, Pending, dan Menunggu bayar. |
| A18 | Menyetujui PO, tagihan, dan yang lain | **Pusat Persetujuan**. Jendelanya selalu menampilkan isi terbaru, selisih harga, dan tombol Tolak dengan alasan. |
| A19 | Membuat PO | **Form Buat PO**, terisi dari permintaan, kontrak, penawaran, pesanan khusus, atau Tanya KN. |
| A20 | Harga beli dan kontrak pemasok | **Satu layar kontrak**: harga saja, atau harga dan jumlah. Yang tidak berkontrak: **daftar harga pemasok**. |
| A21 | Mengembalikan barang ke pemasok | **Retur ke Supplier**: pilih roll, ditahan, dikirim, pemasok menjawab, baru hutang dipotong. Harganya harga PO sesudah diskon. |
| A22 | Memutus mutu barang datang | **SPK Inspeksi**: tiap roll punya hasil dan putusan sendiri. |
| A23 | Kirim bahan dan terima hasil makloon | Terima: **Kedatangan**, sama seperti barang pemasok. Kirim: **menurut daftar kirim**. |
| A24 | Celup ulang dan perbaikan | Barangnya tetap sama sesudah kembali: **Perbaikan**. Hasilnya menjadi barang lain: **order makloon**. |
| A25 | Mencatat biaya dan membeli aset | Tunai kecil: **Kas Kecil**. Lewat bank: **Catat dari mutasi**. Ada faktur, aset, atau kampanye: **Tagihan biaya**. |
| A26 | Uang pelanggan yang kita pegang | Memakai: **form Terima pembayaran**. Mengembalikan dan memutus selisih: **Selisih Bayar**. Satu batas, bisa dibatalkan. |
| A27 | Mencatat uang masuk dari pelanggan | **Form Terima pembayaran**. Laporan bayar, titipan, dan mutasi bank mengisi form itu lebih dulu. |
| A28 | Mencatat cuti dan izin | **Pengajuan cuti**, oleh karyawan atau HR. |
| A29 | Tujuh layar lama yang isinya sudah ada di tempat lain | Layar barunya masing-masing. |
| A30 | Satu hal diatur di beberapa layar | Laporan: **Pusat Export**. WhatsApp: **Integrasi**. Pengingat: **Aturan Pengingat**, satu baris per pengingat. Persetujuan: **satu tabel per jenis dokumen**. |

## Jawaban kedua, 28 Desember 2026: putaran lihat tampilan dan sisa audit

> U01 sampai U04 dijawab lewat obrolan dan menggantikan "ikut saran" yang tercatat lebih dulu di halaman. Versi mesin: `hasil/B/jawaban_tampilan.json`.

| No | Pertanyaan | Jawaban | Artinya di aplikasi |
|---|---|---|---|
| U01 | Kain yang sama dibeli dari pemasok kedua yang juga punya kontrak. Jadi artikel baru, atau tetap satu artikel? | lihat artinya | Artikelnya tetap satu. Pemasok berbeda menjadi varian berbeda di artikel yang sama. |
| U02 | Barang pernah dibeli dari pemasok itu, tetapi kontraknya tidak ada atau sudah habis. Boleh dibeli? | Boleh dengan harga terakhir | Boleh dibeli dengan harga terakhir, ditandai "tanpa kontrak". Barang yang belum pernah dibeli dari pemasok itu dan tidak punya kontrak tetap ditolak (T-20). |
| U03 | Ada kain yang dicelup dulu, lalu dicetak (printing)? | Ada | Jalur celup lalu printing dibuatkan, dengan satu tahap di antaranya: sudah dicelup, belum dicetak. |
| U04 | Ada PT yang memproduksi sendiri, tidak lewat mitra makloon? | Tidak ada | Menu produksi sendiri disembunyikan lewat pengaturan, tidak dihapus. |
| U05 | Gudang Utama Sukacita, Gudang Utama Cipta Sandang, dan Gudang Utama Kanda Fabric: gudang sungguhan? | **Ditunda pemilik** | Belum diputus. Ketiga gudang dibiarkan. |
| U06 | Tiga tab di Pesanan Pembelian dipindah ke mana? | Ikut saran | Klaim Selisih Makloon ke Retur, Kinerja Mitra ke data mitranya, Biaya Masuk ke Keuangan, bagian Hutang. Pesanan Pembelian tinggal PO, Kontrak, dan Order Makloon. |
| U07 | Susut makloon sekarang bisa diisi di lima tempat. Dijadikan satu? | Ikut saran | Satu BOM Makloon per barang. Angka susut khusus mitra ditulis di kontraknya. Menu Aturan Hasil Makloon ditutup sesudah isinya dipindahkan. |
| U08 | Siapa yang mengisi harga pokok per PT? | Ikut saran | Finance, dan Admin sebagai cadangan. Gudang tidak lagi melihat isiannya. |
| U09 | Satu aturan tab untuk semua layar? | Ikut saran | Pindah isi halaman selalu lewat tab di bilah putih paling atas. Tab kedua menempel di kartunya. Kartu angka di bawah tab. Pil bulat tidak dipakai sebagai tab. |
| U10 | Galeri di Uji Ulang dihapus, cukup Daftar? | Ikut saran | Hapus. Fotonya dilihat saat barisnya dibuka. Galeri tetap ada di Sample R&D. |
| U11 | Perkiraan Hasil Jadi dipindah dari Gudang ke Pembelian, bagian Pengadaan? | Ikut saran | Pindahkan, di sebelah Saran Beli. Yang memakainya bagian pembelian dan MD sebelum memesan bahan. |
| U12 | Contoh rancangan Produk & Varian, Meja Admin Sales, dan Permintaan Pembelian: dilanjutkan? | Ikut saran | Lanjutkan. Susunannya juga dipakai untuk layar lain yang sejenis. |
| U13 | Di Meja Admin Sales, pekerjaan mana yang tampil paling atas? | Ikut saran | Yang menahan barang keluar, lalu yang menahan uang masuk, lalu sisanya. Di dalam tiap kelompok, yang paling lama menunggu di atas. |
| U14 | Saat membeli, yard terisi sendiri dari jumlah roll dikali rata-rata panjang roll? | Ikut saran | Ya, dan masih bisa diubah. |
| U15 | Ada barang jadi yang tidak dicelup dan tidak dicetak, misalnya kain putih atau kain dari benang berwarna? | Ada | Jalur tanpa celup dan tanpa printing dibuatkan: kain putih (greige atau kain siap celup langsung menjadi barang jadi) dan kain dari benang berwarna (benang ditenun atau dirajut langsung menjadi barang jadi). |
| U16 | Satu order makloon boleh untuk beberapa warna? | Ikut saran | Boleh. Tenunnya jadi satu, dibagi per warna saat celup, dan hasilnya diterima per warna. |
| U17 | Mitra makloon yang belum punya kontrak, ordernya boleh jalan? | Ikut saran | Jasa mitra boleh jalan dengan tarif sementara dan alasan. Bahan yang dibeli mengikuti U02: berkontrak, atau pernah dibeli dengan harga terakhir. |
| U18 | Benang boleh dikirim pemasok langsung ke penenun, tanpa lewat gudang? | Ikut saran | Boleh. Penerimaannya dicatat dari surat jalan pemasok dan konfirmasi penenun. |
| U19 | Contoh rancangan Buat order makloon: dilanjutkan? | Ikut saran | Lanjutkan. |
| U20 | Artikel baru yang baru lolos handfeel, warnanya belum: artikelnya langsung dibuat? | Ikut saran | Tunggu warna pertama ACC. Kalau labdipnya gagal, tidak ada artikel kosong di katalog. |
| U21 | Warna baru untuk CERUTY milik Gistex ternyata dimenangkan pemasok lain. Bagaimana? | Ikut saran | Mengikuti U01: menjadi varian baru di artikel yang sama, berkode pemasok pemenang. Teks sarannya masih menyebut "artikel baru", ditulis sebelum U01 dijawab. |
| U22 | Beberapa warna diuji sekaligus: satu pemenang untuk semua warna, atau boleh beda per warna? | Ikut saran | Satu pemenang untuk semua. Warna yang belum lolos lanjut ke ronde berikutnya. |
| U23 | Contoh rancangan Buat sample dan Putuskan hasil: dilanjutkan? | Ikut saran | Lanjutkan. |
| C30 | Plafon kredit toko diisi Rp0. Artinya tidak boleh utang, atau tanpa batas? | Ikut saran | Tidak boleh utang. Tanpa batas dipilih lewat pilihan tersendiri, bukan dengan angka nol. |
| C31 | Toko menambah barang di pesanan lama sampai melewati plafonnya. Ditahan, atau cukup manajer diberi peringatan? | Ikut saran | Ditahan seperti pesanan baru. Izin kreditnya menyebut nilai dan hanya berlaku sampai nilai itu. |
| C32 | Pesanan menunggu keputusan manajer lebih dari 3 hari. Barangnya tetap ditahan, atau lepas? | Ikut saran | Batas tersendiri: ditahan paling lama 7 hari selama menunggu, manajer diingatkan tiap hari, dan sales dikabari sebelum barangnya lepas. |
| C33 | Kalau suatu saat sebuah PT berhenti menjadi PKP, pesanan yang sudah disepakati dengan PPN diapakan? | Ikut saran | Dihitung ulang tanpa PPN mulai tanggal berhentinya, dan faktur pajak tidak bisa diterbitkan sesudah tanggal itu. Tanyakan dulu ke konsultan pajak Anda. |
| C34 | Barang retur datang ke gudang, padahal salesnya belum mengajukan. Boleh diterima? | Ikut saran | Diterima dulu dan ditandai menunggu pengajuan, supaya barangnya tidak tergeletak tanpa catatan. |
| C35 | Retur ke pemasok ditolak manajer. Barang cacatnya diapakan? | Ikut saran | Kembali ke pemeriksa mutu. Hak menagih ke pemasok tidak hilang hanya karena satu dokumen ditolak. |
| C36 | Kain dipakai sendiri, misalnya untuk pajangan toko atau contoh di kantor. Siapa yang menyetujui? | Ikut saran | Satu tombol "Pemakaian sendiri" yang disetujui manajer, dengan nama beban tersendiri. |
| C37 | Adakah kain milik orang lain yang dititipkan di gudang (titipan toko atau pemasok)? | Ikut saran | Kalau ada, rollnya diberi tanda titipan: tidak ikut dijual dan tidak ikut dinilai. Kalau tidak ada, dilewati. |
| C38 | Pernahkah pemasok mengirim langsung ke tempat celup, atau tempat celup mengirim langsung ke toko? | Ikut saran | Kalau sering atau kadang, dibuatkan jalannya: barang tidak dicatat lewat gudang, dan surat jalannya menyebut tempat asal yang benar. |
| C39 | Adakah toko yang juga menjadi pemasok, sehingga tagihannya bisa saling dihapus? | Ikut saran | Kalau ada, dibuatkan dokumen saling hapus yang disetujui dua pihak. Kalau tidak ada, dilewati. |
| C40 | Kartu Warna diberikan ke pelanggan, atau hanya untuk orang dalam? | Ikut saran | Dua macam: yang untuk pelanggan tanpa nama pemasok. |
| C41 | Permintaan Pembelian yang dicetak: perlu enam tanda tangan, atau cukup dua? | Ikut saran | Cukup dua, sesuai yang benar-benar menyetujui di layar. Bentuk lama yang enam dihapus. |
| C42 | Rekening gaji karyawan diganti: perlu orang kedua, atau cukup dikabarkan seperti rekening pemasok? | Ikut saran | Cukup dikabarkan, supaya aturannya sama dengan rekening pemasok: karyawannya, Manajer, dan Finance dikabari, dan daftar transfer gaji menandai rekening yang baru diganti sebelum disahkan. |
| C43 | Batas hari retur dihitung sejak surat jalan terbit atau sejak barang diterima toko? | Ikut saran | Sejak barang diterima toko, sesuai tulisan di surat jalan yang ditandatangani toko. Bila tanggal terimanya belum dicatat, dipakai tanggal surat jalan. |
| V1 | Warna yang sama dari dua pemasok: bagaimana sales melihatnya? | Ikut saran ("Setuju ketiganya", obrolan 28 Des) | Satu warna tampil sekali dengan tulisan "2 versi warna". Pesanan diambil dari satu versi; dicampur hanya bila tokonya setuju, dan nama orang tokonya dicatat. Pemasoknya tidak terlihat oleh sales. |
| V2 | Barang yang masuk tanpa PO (Barang Masuk Manual, opname): dianggap pernah dibeli dari pemasok itu? | Ikut saran ("Setuju ketiganya", obrolan 28 Des) | Ya. Pembelian pertama harganya diketik dan disetujui Manajer; sesudah itu memakai harga terakhir. |
| V3 | Kain yang mirip tetapi tercatat sebagai beberapa artikel (CERUTY, CERUTY ULTRAFINE L, CERUTY UL)? | Ikut saran ("Setuju ketiganya", obrolan 28 Des) | Sistem menyiapkan daftarnya, MD memutuskan satu per satu. Tidak ada yang digabung otomatis. |

## Jawaban lewat obrolan, 29 Desember 2026

| No | Pertanyaan | Jawaban pemilik (apa adanya) | Artinya di aplikasi |
|---|---|---|---|
| W1 | Denah rak digabung seperti gambarnya? | "Gabungkan denah rak" | GUDANG-2 masuk. Lokasi Rak satu-satunya tempat menyusun rak. |
| W2 | Barang pesanan keluar lewat mana? | "ya lewat gudang transit hanya yang di rancamalang" · "ya itu benar" (atas gambarnya) | Rancamalang: tiap gudang penyimpanan membawa barangnya ke Transit, dicek per gudang asal, surat jalan dibuat di sana, lalu berangkat. Soreang dan Jakarta: satu tugas, langsung disiapkan kirim. |
| W3 | Soreang memakai gerbang RFID? | "ya soreang pakai gerbang dan hanya ada satu gudang untuk semua jenis" | Surat jalan Soreang terbit di dalam gudang, sebelum barang lewat gerbang. Cara kerja gerbang tidak diubah. |
| W4 | Fungsi gudang | "gudang transit [...] barang PO masuk di cek dan di label, lalu barang keluar di cek [...] gudang inspeksi dan retur ini saat ini di ranccamalang satu gudang tidak ada staging" | Staging dihapus. Satu gedung boleh Inspeksi dan Retur sekaligus. |
| W5 | Tugas gudang | "harus dipisah tidak menyatu terfilter sesuai gudang jika yang munya multi role user banyak gudang" | Staf hanya melihat tugas gudangnya. Pemegang beberapa gudang melihatnya terpisah per gudang. |
| W6 | Aturan barang per gudang | "gudang harus punya rulesnya masing masing [...] akan menolak jika dimasukan barang lain" · "untuk sekarang ini defaultnya semua barang dulu saja" | Diatur di profil gudang dan ditolak di semua jalan masuk. Bawaannya semua barang; pemilik mengisi aturannya nanti. |
| W7 | Tombol Batalkan di dokumen asalnya untuk uang yang salah catat (`kas.batal`)? | "Pasang tombol Batalkan" | Satu tombol untuk semua jenis uang, dengan alasan. Saldo kas per tanggal lama ikut dibetulkan supaya sama dengan buku besar. |
| W8 | Roll yang tertahan oleh pindahan yang batal atau tidak pernah jadi boleh dilepas dari layar Pindah Gudang (`pindah_gudang.lepas_tertahan`)? | "Boleh dilepas" | Hanya pemegang izin membatalkan pindah gudang, dengan alasan yang tercatat. |
| W9 | Toko yang telat bayar lebih dari 14 hari ditahan? | "Pakai batas lain" · "bisa dikonfigurasi" | Batas harinya pengaturan: untuk semua PT, per PT, dan boleh berbeda per toko lewat profil kreditnya. Bawaannya tetap 14 hari sampai diubah. |
| W10 | Rancangan stok satu layar (lima gambar) dibangun? | "Setuju keduanya" (atas dua rancangan bergambar beserta usulnya) | Satu layar Stok di komputer dan HP, empat layar lama ditutup di penggabungan yang sama. |
| W11 | Siap dijanjikan ikut menghitung barang dari PT lain yang sudah disetujui dan barang yang sedang pindah gudang? | "Setuju keduanya" (usul: ya) | Satu rumus di semua layar, unduhan, dan HP: Tersedia + di jalan yang belum dipesan + akan datang dalam 14 hari − pesanan yang menunggu. |
| W12 | Arti Disisihkan dan Keep | "Setuju keduanya" (usul: ya) | Disisihkan = untuk satu toko, belum ada pesanan. Keep = sudah ada pesanan, belum jalan. |
| W13 | Staf gudang boleh melihat stok gudang lain? | "Setuju keduanya" (usul: jumlahnya saja) | Ditulis "Gudang lain 12 roll", tanpa rincian rollnya. |
| W14 | Rancangan barang masuk (enam gambar) dibangun? | "Setuju keduanya" (atas dua rancangan bergambar beserta usulnya) | Isi per roll dari surat jalan, petugas menekan Sesuai atau membetulkan; satu kamus pemasok; MD Quality mengecek tiap kedatangan tanpa SPK (mengganti Q-06b, 21 Okt); satu jendela Cetak label; packing list impor. Terima per PO, dua jendela mutu lama, dan tombol cetak yang berlebih ditutup di penggabungan yang sama. |
| W15 | Tetap ada roll yang wajib diukur? | "Setuju keduanya" (usul: ya) | Satu roll per lot, dipilih aplikasi. Jumlahnya pengaturan. |
| W16 | Semua roll sesuai, langsung masuk stok tanpa ditutup Admin Gudang? | "Setuju keduanya" (usul: ya) | Hanya bila tidak ada satu pun yang beda, dan bisa dimatikan per gudang. Melonggarkan jawaban A01. |
| W17 | Nomor lot pemasok yang sama datang lagi di kiriman lain? | "Setuju keduanya" (usul: lot baru) | Lot baru, dan layar menyebut kapan nomor itu pernah datang. |
| W18 | Hitungan impor beda dengan packing list, siapa yang memutus? | "Setuju keduanya" (usul: MD) | MD yang memutus; Admin Gudang mencatat yang ada. |
| W19 | Packing list PDF boleh dibaca layanan AI di luar server? | "Setuju keduanya" (usul: boleh tanpa harga) | PDF hanya untuk packing list tanpa harga. Excel dibaca di server sendiri. |
| W20 | Roll tanpa tag tetap tidak boleh berangkat? | "Setuju ketiganya" (usul: tetap, sama seperti versi terpasang) | Ditolak saat Berangkat dan disebut sejak Siap dimuat. Jalan keluarnya cetak label, atau izin beralasan. |
| W21 | Kiriman ekspedisi ditandai sampai oleh siapa? | "Setuju ketiganya" (usul: admin logistik) | Pemegang izin atur pengiriman menekan Tandai sampai, tanpa foto. Lewat perkiraan harinya, ia diingatkan. |
| W22 | Mengetik nomor roll dihitung sah saat cek muat? | "Setuju ketiganya" (usul: ya) | Nomor yang diketik, QR, dan alat RFID dihitung sama, dan caranya tercatat. Mengganti K-B3b-02 (keputusan koordinator 9 Nov) untuk cek per roll. |
