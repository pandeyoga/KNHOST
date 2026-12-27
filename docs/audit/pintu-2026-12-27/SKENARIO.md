# Kata pandu dan skenario lapangan

Dipakai gelombang D dan E. Kalimat sesudah tanda panah = perilaku yang diusulkan, bukan aturan resmi. LP-001 sampai LP-168 disusun dari dokumentasi ERP lain,
forum, dan pengetahuan umum gudang dan tekstil; LP-169 dan seterusnya dari cerita pemilik. Orang lapangan belum ditanya langsung.

## B. Kata pandu variasi (tempelkan ke pekerjaan apa pun)

| Kata pandu | Tanyakan |
|---|---|
| SEBAGIAN | Baru separuh? Sisanya statusnya apa, bisa ditutup tanpa dipenuhi? |
| BERTAHAP | Datang/kirim/bayar berkali-kali, tiap kali nomor dokumen luar berbeda? |
| LEBIH / KURANG | Melebihi pesanan, atau kurang dari surat jalan? Toleransi siapa yang menentukan? |
| SALAH BARANG | Barang/warna/lot/lebar/grade lain yang datang atau terambil? |
| TERLAMBAT | Diinput H+3, H+30? Tanggal mana yang dipakai stok, jurnal, pajak? |
| URUTAN TERBALIK | Faktur sebelum barang, bayar sebelum faktur, kirim sebelum setuju? |
| ORANG LAIN | Pengganti, lembur, orang sudah resign, pembuat menyetujui sendiri? |
| ALAT LAIN | Web vs HP vs handheld vs gerbang vs impor vs API: sama hasilnya? |
| TANPA SINYAL / MATI LISTRIK | Putus di tengah simpan; diulang; antre lalu sinkron dengan data sudah berubah? |
| DOBEL | Klik dua kali, pindai dua kali, unggah file sama dua kali, webhook datang dua kali? |
| BERSAMAAN | Dua orang/alat pada dokumen, roll, atau sisa kredit yang sama? |
| SALAH KONTEKS | Salah PT, gudang, pelanggan, pemasok, periode, mata uang, harga? |
| BERUBAH PIKIRAN | Alamat, qty, harga, cara kirim, pembayar berubah di tahap mana? |
| BATAL | Batal di tiap tahap: draf, setuju, dipesan, dipick, di truk, diterima, ditagih, dibayar? |
| DITOLAK | Ditolak penyetuju/QC/pelanggan/Coretax: kembali ke status apa, barangnya di mana? |
| BEDA SATUAN | yard↔meter↔kg↔roll; pembulatan; konversi per roll vs rata-rata? |
| FISIK BERUBAH | Dipotong, digabung, susut, rusak, label lepas, ganti label? |
| SESUDAHNYA DIUBAH | Master (nama, NPWP, harga, konversi) diubah: dokumen lama ikut berubah? |
| DATA LAMA | Dokumen hasil migrasi/versi lama tanpa field baru? |
| VOLUME | 1.000 roll satu dokumen; timeout; halaman kedua tidak ikut terproses? |
| LEWAT TUTUP BUKU | Sesudah periode/SPT ditutup atau dilaporkan? |
| BUKTI HILANG | Tanpa tanda tangan, kertas hilang, foto gagal unggah? |
| CURANG | Siapa bisa memanfaatkan jalan pintas ini tanpa terlihat? |

## C. Katalog skenario (format: kejadian → yang seharusnya)

### C1. Penerimaan
- LP-001 Surat jalan pemasok 50 roll, datang 47, 3 menyusul besok dengan truk dan nomor surat jalan lain. → Terima 47 per roll; PO tetap terbuka 3; penerimaan kedua menyimpan nomor SJ kedua; tagihan dicocokkan ke dua penerimaan.
- LP-002 Datang 53 padahal PO 50. → Kelebihan di atas toleransi ditahan sampai ada persetujuan/ubah PO, atau ditolak dengan bukti.
- LP-003 Pemasok bilang sisa tidak akan dikirim. → Tutup sisa PO dengan alasan, qty asli tetap terlihat.
- LP-004 Penutup sisa sudah dipasang, ternyata sisanya datang. → Buka lagi lewat aksi berizin, bukan PO bayangan.
- LP-005 Barang datang tanpa PO (pesan lewat telepon). → Penerimaan "tanpa PO" masuk status tahan; tidak bisa dipakai/dibayar sebelum PO susulan disetujui.
- LP-006 Barang datang tanpa surat jalan, hanya foto WA. → Terima sementara dengan penanda dokumen menyusul; tagihan diblokir sampai lengkap.
- LP-007 Panjang di label 100 yard, ukur ulang 97. → Simpan panjang pemasok dan panjang ukur; stok pakai ukur; selisih jadi klaim/nota debit.
- LP-008 Pemasok menagih kg, gudang mencatat yard. → Dua satuan per roll disimpan; konversi per roll, bukan konstanta global.
- LP-009 Satu truk berisi barang untuk dua PT. → Pemilik PT ditentukan per roll dari PO; satu kedatangan boleh pecah dua penerimaan.
- LP-010 Terlanjur diterima di PT yang salah, sebagian sudah dijual. → Koreksi lewat balik penerimaan bila utuh; bila sudah terpakai, jual-beli antar PT, bukan ubah kolom PT.
- LP-011 Salah pilih gudang saat terima. → Dokumen pindah gudang, atau balik-terima bila belum ada gerakan.
- LP-012 Dua petugas memindai penerimaan yang sama dari dua alat. → Roll yang sama tidak masuk dua kali; yang kedua diberi tahu siapa sudah memproses.
- LP-013 Sinyal putus saat tekan "Simpan", petugas tekan lagi. → Kunci unik permintaan; hanya satu penerimaan.
- LP-014 Nomor roll pemasok dobel (dua roll bernomor sama). → ID internal unik; nomor pemasok hanya atribut; diberi peringatan.
- LP-015 Barang datang Sabtu, baru diinput Senin bulan berikutnya. → Tanggal fisik dan tanggal buku terpisah; periode tertutup menolak atau menggeser dengan jejak.
- LP-016 Roll basah/sobek terlihat saat bongkar. → Terima ke karantina dengan foto, atau tolak di tempat dan tidak masuk stok; keduanya tercatat.
- LP-017 Lot/warna campur padahal PO satu lot. → Lot dicatat per roll; campuran ditandai untuk keputusan beli/QC.
- LP-018 Printer label mati saat bongkar 300 roll. → Penerimaan tetap bisa disimpan "belum berlabel"; roll tanpa label tidak bisa dikirim; cetak ulang tidak membuat roll baru.
- LP-019 Label/tag tertukar antar dua roll. → Aksi tukar/ganti tag berjejak; riwayat menempel pada roll, bukan pada tag.
- LP-020 Hasil impor Excel packing list berbeda dari pindaian fisik. → Impor hanya "daftar harapan"; stok masuk dari konfirmasi fisik; selisih tampil.

### C2. Gudang (simpan, ambil, pindah, opname)
- LP-021 Roll ada di rak tetapi sistem bilang sudah terkirim. → Temuan stok lewat dokumen koreksi ber-alasan, dengan telusur pengiriman asal.
- LP-022 Sistem bilang ada, fisik tidak ketemu saat picking. → Lapor "short pick" beralasan, alokasi ganti roll lain, roll hilang masuk antrean periksa.
- LP-023 Picker mengambil roll lain karena yang dialokasikan tertimbun. → Pindai menolak atau menawarkan ganti resmi; lot/shade dan harga dicek ulang.
- LP-024 Sales A dan B menjual roll terakhir yang sama. → Alokasi atomik; yang kalah langsung tahu, bukan saat picking.
- LP-025 Pesanan yang sudah dialokasikan dibatalkan. → Alokasi lepas otomatis dari pintu batal mana pun.
- LP-026 Alokasi menggantung berminggu-minggu. → Ada umur alokasi dan daftar kedaluwarsa; pelepasan berjejak.
- LP-027 Pindah gudang dikirim 40 roll, tiba 39. → 39 diterima, 1 tetap "dalam perjalanan/selisih" sampai diputuskan; tidak hilang diam-diam.
- LP-028 Roll dipindah fisik tanpa dokumen (dipinjam gudang sebelah). → Terdeteksi saat pindai; dibuat transfer susulan, bukan edit lokasi langsung.
- LP-029 Pindah gudang dibatalkan saat truk sudah jalan. → Tidak dibatalkan; diterima di tujuan atau dibuat transfer balik.
- LP-030 Opname berjalan, pengiriman tetap harus keluar. → Saldo buku dibekukan per waktu hitung atau lokasi diblok; gerakan sesudah potret tidak jadi selisih palsu.
- LP-031 Hitungan pertama selisih, dihitung ulang orang lain. → Recount tersimpan sebagai putaran baru; hitungan lama tidak ditimpa.
- LP-032 Dua regu menghitung rak yang sama. → Satu baris hitung per lokasi/roll; tabrakan ditampilkan.
- LP-033 Lokasi belum dihitung saat opname diposting. → "Belum dihitung" beda dari "dihitung nol"; tidak otomatis dihapus stoknya.
- LP-034 Roll yang sudah dianggap hilang muncul lagi bulan depan. → Dipulihkan dengan merujuk koreksi lama; nilai dibalik di periode terbuka.
- LP-035 Roll sisa potong tidak diberi label. → Potong selalu menghasilkan roll anak berlabel + sisa/limbah tercatat.
- LP-036 Dua roll pendek digabung jadi satu. → Dokumen gabung dengan asal-usul; lot beda ditolak atau ditandai.
- LP-037 Barang titipan pelanggan/pemasok tercampur stok sendiri. → Status kepemilikan terpisah; tidak bisa dijual, tidak masuk nilai persediaan.
- LP-038 Stok jadi minus karena kirim diinput sebelum terima. → Ditolak di semua pintu, termasuk impor dan API.
- LP-039 Banjir/kebakaran merusak satu blok rak. → Koreksi massal ber-persetujuan dengan daftar roll, bukan edit satu-satu.

### C3. QC, grade, potong
- LP-040 QC memotong sampel 0,5 meter. → Panjang berkurang lewat transaksi potong ber-alasan; alokasi pesanan dicek ulang.
- LP-041 Roll terpotong jadi dua saat QC karena cacat tengah. → Dua roll anak, induk nonaktif, biaya terbagi, label baru.
- LP-042 4-point melewati batas. → Grade turun/tahan; roll keluar dari alokasi grade A.
- LP-043 QC ditolak padahal pemasok sudah ditagih dan dibayar. → Retur beli + debit note; bukan ubah penerimaan lama.
- LP-044 QC belum selesai, sales minta kirim sekarang. → Ditolak, atau pelepasan bersyarat ber-wewenang yang tampil di dokumen.
- LP-045 Hasil QC salah input (A padahal B) sesudah roll terjual. → Koreksi berjejak; daftar pelanggan penerima muncul.
- LP-046 Susut ketahuan setelah roll disimpan lama atau direlaksasi. → Ukur ulang = transaksi penyesuaian, nilai per meter dihitung ulang.
- LP-047 Belang/shade antar roll satu lot baru terlihat di terang. → Band shade per roll; alokasi satu pesanan satu band.
- LP-048 Lebar kurang dari spesifikasi. → Atribut lebar aktual; harga/grade diputuskan, bukan diam-diam dijual normal.
- LP-049 Inspeksi ulang oleh inspektor lain menghasilkan nilai beda. → Keduanya disimpan; satu keputusan berlaku dengan nama pemutus.

### C4. Pengiriman (armada, ekspedisi, ambil sendiri, gerbang)
- LP-050 Pelanggan minta ganti alamat saat truk sudah jalan. → Perubahan alamat berjejak pada pengiriman (bukan pada master), SJ revisi, SJ lama ditandai tak berlaku; cek dampak pajak/tempat terutang.
- LP-051 Toko tutup, barang dibawa pulang. → Status "gagal kirim"; stok tetap "di kendaraan" sampai diterima kembali; belum ada faktur dari pengiriman ini atau dikoreksi.
- LP-052 Toko hanya menerima 30 dari 40 roll. → Bukti terima per roll; 10 kembali lewat penerimaan balik; faktur ikut qty diterima.
- LP-053 Sopir kehabisan baterai; tanda tangan hanya di kertas. → Kantor bisa mencatat terima dengan foto SJ; ditandai pintu cadangan, hasil sama dengan aplikasi.
- LP-054 Aplikasi sopir sinkron terlambat sesudah kantor sudah menutup pengiriman manual. → Kiriman kedua tidak menimpa; konflik ditampilkan.
- LP-055 Gerbang RFID tidak membaca 2 roll yang jelas dimuat. → Verifikasi manual handheld; tercatat "manual" beserta orangnya.
- LP-056 Gerbang membaca tag dari forklift/pintu sebelah/rak dekat pintu. → Bacaan mentah tidak langsung menggerakkan stok; disaring terhadap muatan yang diharapkan.
- LP-057 Roll lewat gerbang tanpa dokumen kirim. → Alarm dan antrean kejadian; tidak diam-diam dianggap keluar.
- LP-058 Roll dibaca keluar lalu masuk lagi (tidak jadi dimuat). → Arah dan urutan diperhitungkan; status kembali tanpa dokumen ganda.
- LP-059 Ambil sendiri: yang datang bukan orang yang biasa. → Identitas pengambil + otorisasi dicatat sebelum barang keluar.
- LP-060 Pelanggan ambil sendiri hanya sebagian, sisanya lusa. → Dua serah-terima, sisa tetap dialokasikan.
- LP-061 Ekspedisi kehilangan 1 koli. → Klaim ekspedisi terpisah dari klaim pelanggan; faktur/pengganti diputuskan.
- LP-062 Barang dititip ke ekspedisi, resi baru keluar besok. → Pengiriman boleh jalan; resi diisi susulan tanpa membuka ulang dokumen.
- LP-063 Truk kelebihan muatan, sebagian dipindah ke truk kedua. → Satu pengiriman dipecah jadi dua SJ sebelum berangkat; daftar roll ikut.
- LP-064 Truk mogok, muatan dipindah ke ekspedisi di jalan. → Ganti pengangkut berjejak; biaya angkut tambahan dicatat.
- LP-065 SJ sudah dicetak lalu isi muatan diubah. → Nomor revisi; cetakan lama tidak boleh lolos gerbang.
- LP-066 SJ tidak kembali bertanda tangan 2 minggu. → Daftar "belum ada bukti terima"; penagihan tahu risikonya.
- LP-067 Roll milik toko B ikut terbawa ke toko A. → Bukti terima menolak roll asing; koreksi lewat jemput balik, bukan ubah faktur.
- LP-068 Pengiriman dibatalkan sesudah stok dipotong tetapi barang masih di gudang. → Pembalikan urut: faktur dulu lalu pengeluaran barang.

### C5. Penjualan (grosir, sales lapangan)
- LP-069 Harga naik sesudah pesanan sebagian dikirim. → Sisa pakai harga pesanan kecuali diubah resmi dan disetujui; yang terkirim tidak berubah.
- LP-070 Pelanggan membatalkan sisa pesanan. → Tutup sisa baris, bukan batalkan seluruh pesanan atau ubah qty asli.
- LP-071 Pelanggan menambah 5 roll lewat WA ke sales sesudah pesanan disetujui. → Baris tambahan memicu cek kredit dan persetujuan ulang.
- LP-072 Sales lapangan tanpa sinyal membuat pesanan memakai harga/stok kemarin. → Saat sinkron divalidasi ulang; selisih ditampilkan, bukan diterima diam-diam.
- LP-073 Pesanan offline terkirim dua kali. → Satu pesanan.
- LP-074 Plafon kredit cukup untuk satu dari dua pesanan yang dibuat bersamaan. → Cek kredit atomik; yang kedua tertahan.
- LP-075 Pelanggan punya piutang lewat jatuh tempo tetapi minta kirim. → Tahan di semua pintu (web, HP, impor); pelepasan ber-wewenang dan beralasan.
- LP-076 Salah pilih PT di pesanan, sudah dikirim dan difakturkan. → Batal/balik seluruh rantai lalu buat ulang di PT benar, atau transaksi antar PT; tidak mengganti kolom PT.
- LP-077 Salah pelanggan (dua toko bernama mirip). → Identitas pembeli salah: batal faktur dan faktur pajak lalu buat baru.
- LP-078 Sales memberi diskon di luar batas lalu pesanan diubah agar lolos. → Persetujuan dihitung ulang atas nilai akhir; riwayat perubahan tampil.
- LP-079 Penjualan per meter dari roll utuh (eceran potong). → Potong sebagai transaksi; sisa roll tetap dengan ID; faktur per panjang aktual.
- LP-080 Panjang aktual roll yang dikirim beda dari pesanan (pesan 1.000 yd, terkirim 1.013). → Faktur ikut aktual dalam toleransi; di luar toleransi minta persetujuan.
- LP-081 Toko minta faktur digabung per bulan. → Satu faktur merujuk banyak pengiriman; batal satu pengiriman tidak merusak yang lain.
- LP-082 Toko minta dibuatkan faktur atas nama pihak lain. → Ditolak atau lewat data pembeli resmi; tidak diketik bebas di cetakan.
- LP-083 Uang muka diterima, pesanan batal. → Uang muka jadi saldo pelanggan atau refund berjejak; faktur pajak uang muka dikoreksi.
- LP-084 Sales resign dengan pesanan terbuka dan komisi belum dibayar. → Alih pemilik tanpa mengubah penjual historis.
- LP-085 Sampel/barang contoh dibawa sales lalu dibeli toko. → Keluar sebagai sampel/titipan; dijadikan penjualan lewat konversi, stok tidak keluar dua kali.
- LP-086 Konsinyasi: toko lapor terjual sebagian. → Stok di toko tetap milik sendiri; faktur hanya yang terjual.

### C6. Pembelian
- LP-087 PR yang sama dijadikan PO oleh dua pembeli. → Sisa PR berkurang atomik.
- LP-088 Pemasok konfirmasi harga lebih tinggi sesudah PO disetujui. → Ubah PO lewat persetujuan ulang.
- LP-089 Ganti pemasok sesudah sebagian diterima. → Tutup sisa PO lama, PO baru; PO lama tidak diganti pemasoknya.
- LP-090 Tagihan datang sebelum barang. → Boleh dicatat tertahan; tidak bisa dibayar sampai cocok.
- LP-091 Satu tagihan untuk banyak penerimaan dari beberapa PO. → Pencocokan per baris; sisa belum ditagih terlihat.
- LP-092 Tagihan yang sama diinput dua kali (nomor ditulis beda spasi/garis). → Deteksi dobel pemasok+nomor ternormalisasi+nilai.
- LP-093 Harga tagihan beda Rp kecil karena pembulatan. → Toleransi diatur; selisih ke akun yang jelas, bukan ubah harga PO.
- LP-094 Uang muka ke pemasok, barang datang bertahap. → Uang muka dipotong proporsional di tiap tagihan; sisa terlihat.
- LP-095 Pemasok minta bayar ke rekening baru lewat WA. → Ubah rekening master butuh persetujuan orang kedua.
- LP-096 PO dibatalkan sesudah pemasok sudah mengirim. → Ditolak/diterima sebagai kejadian nyata; batal hanya untuk sisa.
- LP-097 Ongkos angkut/bea datang sebulan sesudah barang, sebagian sudah terjual. → Biaya tambahan dibagi: persediaan yang tersisa dan HPP yang sudah keluar.
- LP-098 Pembelian mata uang asing, kurs beda saat terima, tagih, bayar. → Selisih kurs otomatis; dokumen lama tidak dihitung ulang.

### C7. Produksi dan maklun (celup, print)
- LP-099 Kirim greige 1.000 m ke celup, kembali 950 m. → Susut dalam norma masuk biaya; di luar norma jadi klaim ke maklun.
- LP-100 Hasil kembali bertahap 3 kali dengan SJ berbeda. → Tiap penerimaan mengurangi sisa bahan di maklun secara proporsional; order tetap terbuka.
- LP-101 Maklun mengirim hasil warna salah, diminta celup ulang. → Status rework; bahan tidak "kembali lalu keluar" dua kali; biaya ulang diputuskan penanggungnya.
- LP-102 Hasil belang sebagian: A, B, dan cacat. → Terima per grade, biaya dialokasikan; bukan satu qty.
- LP-103 Jumlah roll kembali beda (20 roll greige jadi 23 roll jadi). → Asal-usul per lot dijaga, tidak dipaksa satu-ke-satu.
- LP-104 Satuan keluar kg, kembali yard. → Konversi per lot dicatat; rekonsiliasi dalam dua satuan.
- LP-105 Pemasok greige mengirim langsung ke maklun. → Penerimaan "di lokasi maklun" dari PO beli; tanpa lewat gudang fiktif.
- LP-106 Maklun mengirim hasil langsung ke pelanggan. → Terima dan kirim berantai dalam sistem, dua dokumen, tanpa stok gudang palsu.
- LP-107 Bahan dipindah dari maklun A ke B. → Transfer antar lokasi vendor berjejak.
- LP-108 Order celup dibatalkan sesudah bahan dikirim. → Bahan tetap tercatat di maklun sampai dokumen kembali.
- LP-109 Tagihan maklun per kg masuk berbeda dari qty terima. → Cocokkan ke penerimaan hasil; selisih ditahan.
- LP-110 Maklun tutup/bangkrut dengan bahan kita di sana. → Daftar stok per maklun selalu bisa dicetak; penghapusan lewat persetujuan.
- LP-111 Produksi sendiri memakai roll yang tidak sesuai rencana. → Catat roll aktual yang dipakai, bukan teoritis.
- LP-112 Mesin berhenti, order baru separuh jadi saat tutup bulan. → Barang dalam proses tampil bernilai; tidak dipaksa selesai.

### C8. Retur (jual dan beli)
- LP-113 Toko retur 3 roll dari faktur 6 bulan lalu. → Merujuk roll dan faktur asal; harga asal; potong piutang atau saldo kredit.
- LP-114 Retur datang tanpa pemberitahuan, dibawa sopir. → Terima ke karantina retur; nota kredit menunggu keputusan.
- LP-115 Retur roll yang sudah dipotong toko. → Panjang kembali diukur; nilai retur sesuai panjang layak.
- LP-116 Retur barang yang bukan dari kita. → Pindai tag/lot menolak; tidak bisa masuk sebagai retur.
- LP-117 Retur tukar warna sejenis dengan jumlah dan harga sama. → Dua gerakan stok; perlakuan pajak mengikuti aturan tukar sejenis, bukan otomatis nota retur.
- LP-118 Barang retur sudah diterima gudang, nota kredit belum dibuat sebulan. → Daftar "retur belum dikreditkan".
- LP-119 Nota kredit dibuat tetapi barang tidak pernah datang. → Potongan harga tanpa barang harus jenis terpisah, ber-persetujuan.
- LP-120 Stok bertambah dua kali karena retur dicatat di gudang dan di nota kredit. → Hanya satu dokumen menggerakkan stok.
- LP-121 Faktur asal sudah lunas. → Retur jadi saldo kredit/refund; faktur lunas tidak dibuka untuk diedit.
- LP-122 Retur sesudah bulan faktur ditutup. → Nota retur dan jurnal di masa barang kembali.
- LP-123 Retur ke pemasok ditolak pemasok, barang dikirim balik. → Balik retur beli yang merujuk dokumen retur, bukan penerimaan baru.

### C9. Keuangan (piutang, hutang, kas, pajak, tutup buku)
- LP-124 Satu transfer membayar 7 faktur dan kurang Rp 50 ribu. → Alokasi per faktur; sisa tetap terbuka atau dihapus dengan wewenang.
- LP-125 Transfer masuk tanpa nama/keterangan. → Masuk "belum teridentifikasi"; bukan ditebak ke pelanggan.
- LP-126 Pembayaran dialokasikan ke pelanggan salah. → Lepas alokasi lalu alokasikan ulang; kas tidak dibalik.
- LP-127 Giro mundur diterima, lalu ditolak bank. → Piutang tidak dianggap lunas sebelum cair; penolakan membuka lagi faktur.
- LP-128 Toko membayar lebih. → Saldo kredit pelanggan, terlihat saat penagihan berikutnya.
- LP-129 Sales menerima tunai di toko, setor 3 hari kemudian. → Penerimaan "di tangan sales" tercatat saat terima, pindah ke kas saat setor.
- LP-130 Satu toko berutang ke dua PT, transfer ke rekening PT yang salah. → Titipan antar PT berjejak, bukan melunasi faktur PT lain langsung.
- LP-131 Faktur dibatalkan padahal sudah ada pembayaran. → Lepas pembayaran jadi uang muka, baru batal.
- LP-132 Tanggal mundur sesudah tutup buku. → Ditolak di semua pintu (termasuk impor, API, tugas otomatis) atau digeser dengan tanggal asal tersimpan.
- LP-133 Periode dibuka sementara untuk satu koreksi. → Pembukaan punya alasan, batas waktu, pelaku, dan jejak.
- LP-134 Salah harga di faktur yang sudah ada faktur pajaknya. → Koreksi komersial + faktur pajak pengganti, tertaut.
- LP-135 NPWP/identitas pembeli salah. → Pembatalan lalu faktur pajak baru, bukan pengganti.
- LP-136 Faktur pajak gagal/tertunda di Coretax (gangguan). → Status pajak terpisah dari status faktur; antre ulang tanpa membuat nomor ganda.
- LP-137 Koreksi faktur pajak diminta sesudah SPT tidak bisa dibetulkan atau ada pemeriksaan. → Sistem memperingatkan; keputusan manual tercatat.
- LP-138 Nomor faktur/SJ bolong karena transaksi batal. → Nomor batal tetap tampil di register dengan alasan.
- LP-139 Pembayaran pemasok sudah dikirim bank lalu ditolak (rekening salah). → Balik pembayaran, hutang terbuka lagi.
- LP-140 Kas kecil dipakai dulu, bon menyusul. → Kas bon punya umur; bukan langsung beban.
- LP-141 Saling hapus hutang-piutang dengan toko yang juga pemasok (kontra). → Dokumen kompensasi dua sisi, tertaut.
- LP-142 Piutang macet dihapus lalu toko membayar. → Penerimaan pemulihan merujuk penghapusan.
- LP-143 Dua admin membayar tagihan yang sama. → Sisa tagihan dikunci; pembayaran kedua ditolak.

### C10. SDM dan penggajian (ringkas)
- LP-144 Karyawan lupa absen pulang. → Koreksi diajukan dan disetujui; data mesin asli tidak diubah.
- LP-145 Absen dobel dari dua mesin/HP. → Digabung dengan aturan jelas; tidak dobel lembur.
- LP-146 Lembur disetujui sesudah gaji diproses. → Masuk periode berikut sebagai rapel, bukan ubah slip terbit.
- LP-147 Karyawan pindah PT di tengah bulan. → Gaji dan beban dibagi per tanggal efektif.
- LP-148 Keluar di tengah bulan dengan kasbon. → Potongan akhir dihitung; sisa jadi piutang.
- LP-149 Gaji salah transfer. → Penyesuaian terpisah dengan jejak.
- LP-150 Sopir/sales insentif dari pengiriman yang kemudian diretur. → Insentif dikoreksi di periode berikut.

### C11. Desain, R&D, sampel
- LP-151 Desain direvisi sesudah order print berjalan. → Order memegang versi yang disetujui; versi baru tidak menimpa.
- LP-152 Strike-off disetujui lewat WA. → Persetujuan dicatat di dokumen dengan bukti; produksi massal tanpa itu tertahan.
- LP-153 Sampel memakai roll stok jual. → Potong keluar sebagai biaya sampel; panjang roll berkurang.
- LP-154 Sampel diminta kembali tetapi hilang di pelanggan. → Daftar pinjaman sampel berumur; penghapusan beralasan.
- LP-155 Kode warna/desain sama dipakai dua artikel. → Master menolak kode dobel; alias dicatat.
- LP-156 Desain khusus pelanggan dipesan pelanggan lain. → Pembatasan per pelanggan berlaku di semua pintu pesanan.

### C12. Master data, akses, sistem
- LP-157 Pelanggan dibuat dobel oleh sales di lapangan. → Cek NPWP/telepon/alamat; gabung dengan jejak, riwayat tidak hilang.
- LP-158 Konversi kg↔yard barang diubah. → Berlaku ke depan; roll dan dokumen lama tidak berubah.
- LP-159 Nama/alamat/NPWP pelanggan diubah. → Cetak ulang dokumen lama tetap memakai potret lama.
- LP-160 Barang dinonaktifkan padahal masih ada stok dan pesanan. → Tidak bisa dipesan baru; yang berjalan bisa diselesaikan.
- LP-161 Daftar harga diimpor massal dengan kolom tergeser. → Pratinjau, batas perubahan, dan bisa dibalik satu kali.
- LP-162 Penyetuju cuti, dokumen menumpuk. → Delegasi resmi berbatas waktu; bukan pinjam akun.
- LP-163 Pembuat dan penyetuju orang yang sama. → Ditolak di semua pintu.
- LP-164 Akun karyawan resign masih aktif di handheld. → Cabut akses memutus semua sesi dan alat.
- LP-165 Server mati di tengah posting (stok sudah, jurnal belum). → Semua-atau-tidak, atau ada pemulih yang menyelesaikan; pemeriksa mendeteksi setengah jadi.
- LP-166 Layar lama (tab terbuka sejak pagi) disimpan sesudah orang lain mengubah. → Ditolak karena versi usang, tidak menimpa.
- LP-167 Jam HP/handheld salah. → Waktu server yang berlaku; waktu alat hanya catatan.
- LP-168 Aksi massal 500 dokumen gagal di nomor 213. → Hasil per baris; ulangi hanya yang gagal tanpa menggandakan.

### C13. Dari cerita pemilik (yang wajib dijalankan)
- LP-169 Pesanan 1.000 roll dikirim hari itu dengan banyak armada, sebagian lagi beda hari. → Isi tiap mobil diketahui; terkirim, di jalan, gagal, dan sisa terlihat di satu tempat; tagihan sama dengan yang diterima.
- LP-170 Artikel A 50 unit ke alamat A tanggal A kurir A; artikel B ke alamat B kurir B tanggal B; artikel C diambil sendiri. → Satu pesanan, tiga rencana; sales mengusulkan, logistik yang menetapkan akhirnya.
- LP-171 Satu gudang menyimpan barang tiga PT, diopname sekali jalan oleh orang yang sama. → Satu hitungan, hasilnya terbagi ke PT pemiliknya.
- LP-172 Gudang tanpa printer meminta label ke printer gudang lain; satu label rusak dicetak ulang. → Cetak ulang satu barang tidak membuat roll baru.
- LP-173 Foto surat jalan puluhan halaman, sebagian buram, ada selisih yang harus diperbaiki petugas. → Koreksi tersimpan, jumlah akhir sama dengan hitungan fisik.
- LP-174 Sales meminta QC untuk pesanannya; sebagian tidak lolos dan diganti. → Roll pengganti ikut diperiksa; yang gagal tidak bisa berangkat lewat pintu mana pun.
- LP-175 Barang yang sudah dikirim berbulan-bulan lalu kembali sebagai retur. → Roll asalnya ditemukan dan dikenali.
- LP-176 Retur sedang dalam perjalanan. → Orang kantor tahu dikirim ke gudang mana, sudah sampai mana, dan siapa yang menerima.
- LP-177 Ongkir ditanggung pelanggan di satu kiriman dan ditanggung perusahaan di kiriman lain dari pesanan yang sama. → Nota dan tagihannya benar per kiriman.
- LP-178 Toko tertentu hanya mau satu lot, toko lain boleh campur. → Aturannya sama di semua cara memilih roll.
- LP-179 Pelanggan baru didaftarkan hanya dengan kota, alamat lengkap menyusul dan lebih dari satu. → Pesanan pertama tidak terkirim ke alamat kosong.
- LP-180 Reader gerbang tiga antena membaca roll yang bukan muatan truk itu. → Alarm menyebut roll dan truknya, dan stok tidak bergerak.
