# Catatan keputusan dan temuan selama pemilik pergi

Keputusan baru yang diambil pelaksana, pertanyaan yang menunggu pemilik, dan temuan di luar unit. Terbaru di bawah tiap bagian.

## Perlu jawaban pemilik
Lihat juga `KEPUTUSAN.md` bagian "Menunggu pemilik".

| Hal | Pertanyaan | Yang dipakai sementara |
|---|---|---|
| Titik pesan bawaan | Setiap produk baru otomatis diberi titik pesan 300 dan jumlah pesan 500. Masih diinginkan? | Dijadikan pengaturan per PT, bawaan tetap 300/500 |
| Dokumen bertanda tangan elektronik | Cetakan yang isinya salah kini benar, jadi tanda tangan elektronik pada dokumen lama itu akan terbaca "tidak berlaku untuk versi ini". Tanda tangan ulang, atau dibiarkan? | Dibiarkan. Hitung dulu berapa dokumennya di data nyata sebelum masuk produksi |
| Rekaman sesi di pihak luar | Halaman dulu memuat perekam sesi pihak luar untuk semua pengguna. Minta rekaman lama dihapus? | Perekam sudah dicabut dari kode, rekaman lama belum disentuh |
| Batas klaim di surat jalan | Surat jalan mencetak "maksimal 7 hari", aturan retur di sistem 21 hari. Mana yang benar? | Tidak diubah |
| Pesanan khusus dan Kirim Barang antar-sales | Semua sales di satu PT bisa melihat pesanan khusus dan kiriman rekan. Tetap terbuka, atau hanya milik sendiri? | Tetap terbuka, dan unduhannya disamakan dengan layar |
| Label gagal cetak | Label yang gagal harus diputuskan kepala gudang dulu sebelum roll itu dicetak ulang. Bolehkah petugas langsung mencetak ulang kalau chip-nya pasti belum ditulis? Saran: boleh | Tetap lewat kepala gudang |
| Harga per lokasi | Belum ada di mesin harga. Urutan sekarang: khusus disetujui, pelanggan, PT, umum. Perlu harga per kota, dan di urutan mana? | Belum dibuat |
| Lama tiap tahap pesanan khusus | Bawaan (hari): desain, sample, dan labdip 7, ACC dan harga 3, bahan 21, makloon 14, QC 2, kirim 2. Sudah pas? | Dipakai, bisa diubah di pengaturan |
| Angka uang bagi orang gudang di luar pintu gudang | Permintaan pembelian, RFQ, antar-PT (termasuk margin), produksi, tarif makloon, kontrabon, dan R&D masih menampilkan angka uang menurut izin perannya. Ditutup juga? | Margin dan harga modal ditutup, sisanya tetap menurut izin (G2-C) |
| Opname saat mode adaptasi | Selisih opname per roll ikut tanpa jurnal? | Ya, mengikuti keputusan "tanpa jurnal dulu" |

## Diputuskan pelaksana

- 24 Des: unit dibagi per bidang, bukan per gelombang murni, supaya satu layar tidak dibuka dua kali. Printer (gudang 3 dan 4) serta
  stok per kota (sales 8) dan aturan lot dikerjakan bersama perbaikannya di gelombang 1.

- 24 Des: pesanan berharga Rp 0 ditolak kecuali sample. Ada sakelar per PT, bawaannya tidak boleh.
- 24 Des: catatan pesanan khusus dianggap internal: tampil di layar, tidak tercetak di surat kerja ke pemasok.
- 24 Des: labdip ke pemasok wajib punya acuan warna (Pantone, Pustaka, warna pilihan, atau foto), tidak harus Pantone. Dikerjakan di G6-A.
- 24 Des: batas nominal retur jual sekarang benar-benar berlaku (dulu nilainya selalu terbaca nol). PT yang mengisi batas itu akan mulai
  diminta persetujuan orang kedua. PT tanpa batas tidak berubah.
- 24 Des: data uang yang terlanjur salah (uang muka macet, saldo kredit minus) tidak diperbaiki otomatis. Skrip pemeriksanya dibuat di G7-T
  dan hanya melihat dulu, tidak menulis tanpa perintah.
- 24 Des: rincian pesanan, retur, dan kartu stok sekarang dibuka sebagai jendela, bukan panel di samping. Form panjang di HP tetap layar
  penuh. Tanya KN dan tombol muat ulang keluar dari bilah atas; pilihan gudang masuk ke tombol PT. Tab HP disusun dari izin.
- 24 Des: daftar retur menampilkan perkiraan nilai bertanda ± sebelum nota kredit terbit.
- 24 Des: pemilihan roll otomatis mendahulukan kota pilihan, baru umur lot. Kalau diambil sendiri, barang tidak pernah diam-diam diambil
  dari kota lain. Kalau dikirim ke toko yang wajib satu lot dan kotanya tidak punya lot yang cukup, lot utuh dari kota lain dipakai
  menurut urutan kota, dan sales diberi tahu.
- 24 Des: e-katalog hanya menawarkan mutu A. Barang BS, pesanan khusus, barang yang sudah diganti, dan barang eksklusif toko lain tidak
  ikut. Katalog berharga wajib memilih pelanggan. Bila stok kosong dan belum ada perkiraan datang, tertulis "Tanya ketersediaan".
  "Perbarui isi" memakai tautan yang sama dan memulai lagi masa berlakunya. Yang boleh membuat: Admin, Manajer, Finance, Admin Sales, Sales.
- 24 Des: Dasbor Penjualan memakai dua angka. Pesanan = nilai pesanan tanpa PPN, tanpa batal dan sample. Terkirim = kiriman dikurangi
  retur dan koreksi. Pesanan yang dibagi beberapa sales dihitung menurut bagiannya. Beranda, laporan penjualan, rincian toko, analitik,
  dan Tanya KN ikut definisi ini, jadi angkanya bisa berbeda dari sebelumnya. KPI, komisi, dan insentif nilainya tidak berubah.
  Finance dan Admin Sales ikut mendapat izin dasbor.
- 24 Des: syarat mengirim barang = jalan, kota, nama penerima, dan HP penerima. Kecamatan dan kode pos tidak wajib. Alamat tidak dihapus
  dari layar, hanya diarsipkan. Kota toko tidak ikut berubah saat alamat kirim diganti. Faktur memakai alamat faktur; bila belum lengkap,
  Admin Sales diberi tahu tetapi tidak ditahan.
- 24 Des: pesanan khusus yang hasil makloonnya kurang boleh ditutup sisanya lewat "Tutup sisa" dengan persetujuan yang sama, asal tidak
  ada lagi order makloon, produksi, atau pembelian yang masih terbuka untuk barang itu. Sebelumnya tidak ada jalan menutupnya.
- 24 Des: laba pesanan khusus jalur makloon = harga jual dikurangi bahan dan jasa. Bila harga pokok bahan belum ada, laba dikosongkan beserta
  alasannya. Nilai permintaan pembeliannya jadi bahan + jasa, sehingga bisa butuh persetujuan yang lebih tinggi.
- 24 Des: penghapusan BS di mode adaptasi juga tanpa jurnal, sama dengan pendaftaran awal, turun mutu, dan opname.
- 24 Des: tagihan pemasok yang belum dibukukan tidak bisa dibayar. Uang yang keluar lebih dulu dicatat sebagai Uang Muka Pemasok.
- 24 Des: barang pengganti retur dikecualikan dari aturan harga nol. Barang bertanda titik pesan lama 300/500 mengikuti bawaan PT.
- 24 Des: kunjungan sales. Bawaan: masuk lebih dari 300 m dari toko diberi tanda jauh, prospek diam 14 hari, toko lama tidak dikunjungi
  30 hari, belanja turun 30% dalam 60 hari, target kunjungan per minggu belum diatur. Semua bisa diubah di Pengaturan.
- 24 Des: menu Kunjungan Sales dibuka lagi untuk Admin Sales, karena layar barunya cukup izin pelanggan.
- 24 Des: pembayaran yang dikirim ulang dari formulir baru dengan isian yang sama tidak lagi ditulis berhasil diam-diam. Layar bertanya: buka
  yang sudah ada, atau ini pembayaran lain. Kalau dokumen lamanya sudah batal, kiriman itu dicatat sebagai dokumen baru.
- 24 Des: batal transaksi antar-PT ditolak bila bulannya sudah dikunci di salah satu PT, supaya jurnalnya tidak terbit di satu buku saja.
- 24 Des: koreksi nilai atas barang yang belum terkirim baru masuk angka Terkirim bersama kirimannya, sama dengan pembukuan. Koreksi naik
  masuk Terkirim tetapi tidak menambah dasar insentif.
- 24 Des: dasbor penjualan dibuka juga untuk Finance dan Admin Sales. MD dan gudang tidak. Bisa diubah di Peran & Akses.

- 24 Des, kerja harian: menghapus lampiran harga khusus dan template ekspor kini bertanya dulu. Lencana Persetujuan di HP menghitung
  semua jenis, sama dengan komputer; jenis yang tidak bisa diputus dari HP membuka dokumennya. Pusat Dokumen menampilkan 150 terbaru,
  atau sampai 1.000 bila ada kata cari. Istilah di Analitik Stok memakai bahasa sehari-hari, cara hitungnya sama.

- 24 Des, pengaturan: Persetujuan R&D dilebur ke Aturan Persetujuan. Pengingat dan dokumen punya kelompok sendiri. "Global" ditulis
  "Semua PT". Penomoran menampilkan dulu yang berbeda dari bawaan.

- 24 Des, angka di beranda: "Pesanan hari ini" dan "Pesanan bulan ini" milik admin serta nilai 30 hari di Papan Manajer memakai angka
  dasbor (tanpa PPN, tanpa pesanan batal). Angka tim dan angka sales masih memakai hitungan target (termasuk PPN), dan tertulis begitu.

- 24 Des, ekspor prospek: nilai perkiraan prospek digolongkan sebagai angka harga jual, jadi peran tanpa izin harga jual tidak melihatnya.

- 24 Des, stok per kota: roll dicari dari kota kirim, bukan kota toko. Dalam satu kota lot tertua dulu. Persetujuan toko untuk lot
  campur dicatat siapa pun yang boleh mengubah pesanan, dan nama orang tokonya wajib diisi. Barang Keluar Manual untuk toko wajib
  satu lot ditolak bila lotnya campur; dibuat dokumen terpisah per lot.

- 24 Des, nama kota di dasbor penjualan dan Tanya KN diseragamkan ("Kota Bandung" dan "Bandung" satu baris). Jakarta Pusat, Barat,
  dan seterusnya terbaca Jakarta, sama dengan pilihan kota saat memilih stok.

- 24 Des, layar akuntansi, pajak, dan SDM: Konsolidasi tidak menulis "Total Beban" karena HPP dan beban operasional sudah tampil;
  setoran gaji diurutkan belum disetor, siap dibayar, setoran per masa, rekap setahun; KPI bisa diberi arah "makin kecil makin baik"
  tanpa mengubah skor lama. Faktur Keluaran dan Masukan sementara diunduh sebagai CSV.

- 24 Des, formulir karyawan: isian yang tersembunyi bagi penggunanya tidak ikut disimpan kosong. NIK mengikuti izin data pribadi yang
  sama dengan NPWP dan rekening.

- 24 Des, tinjauan kedua stok per kota: pesanan yang diubah menjadi ambil sendiri melepas roll dari kota lain, mencari gantinya di kota
  ambil, dan menyebut dampaknya sebelum disimpan. Orang kedua yang menyimpan pesanan yang sudah berubah diminta memuat ulang, supaya
  perubahan orang pertama tidak hilang.

- 24 Des, mode adaptasi: satu penentu "tanpa jurnal" untuk semua penyesuaian. Biaya celup ulang, perbaikan, makloon, dan biaya angkut
  pembelian tetap berjurnal karena menyangkut pihak luar.

- 24 Des, ringkasan WhatsApp: "Gagal" hanya bila tidak satu pun terkirim; bila sebagian, statusnya "Sebagian gagal" dan ulangannya hanya
  mengirim yang gagal.

- 24 Des, pesanan khusus: jalur mengikuti jenis pemenang sample; memilih yang bukan pemenang butuh alasan dan izin. Sisa pesanan tidak
  bisa ditutup selama order makloon, produksi, atau PO-nya masih terbuka. Biaya yang belum lengkap: harga jual diisi petugas.

- 24 Des, mode adaptasi dimatikan sebelum saldo awal persediaan dicatat: tidak ditahan, tetapi diperingatkan. Saldo awal pertama tetap
  boleh dicatat walaupun sudah ada penyesuaian; nilainya nilai stok dikurangi saldo buku saat itu, rinciannya tampil sebelum disimpan.

- 24 Des, retur: satu form untuk komputer dan HP, dan pemeriksaan dua tahap menjadi bawaan (keputusan 8 dan RQ-1 sampai RQ-6). Artinya
  uang retur baru diproses Finance sesudah disetujui, sebelum QC, di PT yang belum mengatur sendiri. Bisa dimatikan per PT, dan retur
  yang sudah berjalan tidak berpindah alur. Satu retur untuk satu pesanan; lewat batas hari retur hanya diberi tahu.

- 24 Des, pesanan khusus: laba di layar diberi label "Perkiraan laba"; "Laba nyata" muncul di sebelahnya sesudah semua barang terkirim,
  hanya untuk yang berizin melihat HPP. Nilai pesanan sesudah barang batal atau sisa ditutup mengikuti SO dan tagihannya, juga di cetakan.

- 24 Des, cadangan server: pemilik mengizinkan perbaikan. `deploy/backup.sh` kini memulihkan data beserta foto, berhenti sebelum
  mengubah apa pun bila salah satu arsip rusak, dan cadangan foto yang gagal bersuara tanpa membuang arsip lama. Terbukti dengan
  `scripts/uji_cadangan_pulih.sh` (22 pemeriksaan) di wadah sekali pakai. Server produksi belum disentuh.

- 24 Des, retur sesudah ditinjau: pilihan "Perbaikan" disembunyikan sampai ada alurnya; retur yang lewat batas hari disetujui sekaligus
  dengan pengecualiannya dalam satu langkah (alasan wajib); barang yang belum kembali diingatkan ke Admin Sales dan sales, terlambat
  sesudah 7 hari (pengaturan per PT); barang lama tanpa nomor roll tetap bisa diretur dengan mengisi jumlah, uangnya sesudah QC.
- 24 Des, perbaikan cadangan masuk ke `main` atas izin pemilik (`1c123ad6`), tanpa pekerjaan gelombang.

- 24 Des, pesanan diganti jadi ambil sendiri: roll dari kota lain dilepas dan dicari ulang di kota ambil, dengan peringatan sebelum disimpan.
  Baris yang rollnya dipilih orang satu per satu tidak dilepas otomatis; rollnya harus diganti dulu. Bila dua orang mengubah pesanan yang
  sama, yang menyimpan belakangan diminta memuat ulang.
- 24 Des, daftar kerja: pesanan yang pelanggannya tidak meminta faktur tidak lagi menggantung di Finance. Pemegang pesanan khusus, sample,
  dan SPK makloon baru adalah pembuatnya bila belum ditunjuk.
- 24 Des, pesanan khusus: perkiraan selesai PO terpisah dari tanggal resminya. Target sample adalah lama tahapnya, bukan lagi tanggal
  kebutuhan pelanggan.
- 24 Des, etalase: Sorotan Etalase menjadi menu sendiri di Penjualan, disusun per PT; Finance mendapat izin yang sama dengan Manajer. Stok
  PT lain ditulis terpisah dan tidak dijumlahkan ke "Tersedia".
- 24 Des, **angka berubah**: tren, marjin, dan rasio di layar Posisi keuangan dihitung sampai hari ini, sama dengan labanya. Dulu setahun
  penuh, termasuk jurnal bertanggal mendatang.

- 24 Des, gudang: orang gudang bekerja menurut gudangnya, melihat barang semua PT di gudang itu tanpa angka harga. Satu opname untuk semua
  PT; selisih, persetujuan, dan jurnalnya tetap per PT, dan penyetujunya harus berwenang di semua PT yang ada di sesi itu. Pindah gudang,
  barang keluar manual, SPK QC, cek acak, dan retur beli dipecah otomatis per PT. Satu surat jalan tetap untuk satu PT.

- 24 Des, etalase sesudah ditinjau: memesan melebihi barang yang akan datang tidak ditolak, tetapi yang dijanjikan dari kedatangan diikat
  ke PO-nya, dan sisanya ditulis "belum ada pasokannya" sebelum pesanan disimpan. Barang yang sama tidak dijanjikan dua kali.
- 24 Des, pesanan khusus sesudah ditinjau: kotak "Arahan untuk pembuat" tercetak di surat pemasok; catatan internal dipisah dan tidak
  pernah tercetak. Sales menerima tanggal baru dan sebab umum bila PO mundur, bukan catatan pembeliannya.

- 24 Des, retur satu alur: bawaan dua tahap berarti uang retur keluar sebelum barangnya diperiksa QC, di semua PT (keputusan pemilik
  tentang retur; bisa dikembalikan per PT di pengaturan `returns.alur_dua_tahap`). Barang yang tidak kembali dalam 7 hari sesudah
  tanggal rencana atau tanggal disetujui (mana yang lebih akhir) ditandai terlambat; harinya diatur per PT. Retur yang memuat barang
  tanpa nomor roll memakai alur lama. Retur lewat batas waktu butuh minimal satu foto.
- 24 Des, saldo awal saat mode adaptasi: saldo awal pertama hanya sekali, dan sesudah itu terkunci juga bila mode adaptasi dinyalakan
  lagi. Boleh dicatat walau sudah ada jurnal opname atau perbaikan, dan rinciannya tampil sebelum disimpan.
- 24 Des, koreksi pesanan: perubahan yang mengubah nilai selalu menunggu persetujuan (pengaturan baru, bawaan menyala, keputusan 6),
  juga lewat rute lama. Hanya harga atau diskon: cukup izin menyetujui harga. Satu permintaan bernilai yang menunggu per pesanan.
  Sesudah faktur, nota debit atau kredit terbit sendiri sebagai dokumen selisih. Faktur Pajak yang sudah dibuat tidak diganti otomatis;
  Finance diberi tahu.

- 24 Des, riwayat dokumen: dokumen lama yang perjalanannya tidak pernah tercatat ditulis apa adanya ("tidak tercatat"), tidak dikarang.
  Kejadian yang hilang diberi tanda di riwayatnya. Dua orang memutus satu permintaan pembelian bersamaan: putusan pertama yang berlaku.
- 24 Des · Pola dari tiga tinjauan: satu pesanan dijaga tiga kunci yang tidak saling melihat, sedangkan faktur, uang masuk, dan pindai roll tidak
  melihat satu pun. Dibuat satu kunci bersama per pesanan (`services/kunci_pesanan.py`); koreksi, faktur, uang masuk, kirim, dan pindai dipasangi G6-B,
  uang retur oleh G6-C. Orang kedua menunggu paling lama 8 detik, lalu diberi tahu pesanan sedang dikerjakan siapa/apa.
- 24 Des · Saldo awal: hanya satu orang yang bisa membukukan per PT pada satu waktu, dan mode adaptasi tidak bisa dinyalakan lagi sesudah saldo awal dibukukan.
- 24 Des · Stok datang yang sudah terikat ke satu pesanan tidak direbut pesanan lain, walau pesanan lain itu lebih tua.
- 24 Des · G7-L2: PO "telat" = perkiraan datang sudah lewat dan barangnya belum lengkap; harga kontrak terbuka pada mitra dan pemasok, harga antar-PT lewat
  saringan; HP Pantau PO bawaannya PO dari permintaan sendiri; papan sample memuat paling banyak 300 permintaan.
- 24 Des · Retur beli yang lahir dari penolakan QC kini ikut lini produknya (dulu kosong, jadi hilang dari saringan lini).
- 24 Des · G7-T: proses dianggap terhenti sesudah 10 menit dan diteruskan sendiri; yang lebih tua dari 7 hari menunggu orang. Kunci lama tanpa catatan
  niat tidak diteruskan otomatis. Pelanjut memakai pelaku, alasan, dan isian dari permintaan pertama. Barang yang sedang dikirim menolak pembatalan pesanan.
- 24 Des · Urutan kunci: kunci bersama pesanan diambil lebih dulu, baru klaim proses.

- 24 Des · **Pemilik:** semua foto ikut pindah ke Cloudflare, termasuk foto toko, kunjungan, absensi, dan bukti uang (G9-A).- 24 Des · G6-A: sales hanya membaca tanggal dan pilihan sebab mundur; alasan bebas (bisa memuat harga atau nama pemasok) tetap di riwayat dokumennya.
  Revisi PO pesanan khusus yang memundurkan tanggal wajib memilih sebabnya. Catatan internal tidak tercetak; yang tercetak "Arahan untuk pembuat".
- 24 Des · G8-B: Meja Saya dan Tugas Saya dilebur menjadi Kotak Kerja. Tugas dari dokumen selesai atau batal bersama dokumennya; yang ditutup orang tidak
  dibuat ulang. Saat pertama jalan, hanya pekerjaan berumur paling lama 1 hari yang dikabarkan. Tugas menagih satu per toko tanpa nominal. Kanal hanya
  terlihat anggotanya; yang membuat dan mengubahnya pemegang izin tugas berulang. Kabar obrolan tidak menyalin isi pesan.
- 24 Des · G5-C: pesanan yang sebagian barangnya ada dan sebagian ditunggu tampil sekali di Pending pada daftar per pesanan; pada daftar per barang tiap jumlah
  di tempatnya. "Pesan lagi" membuka kasir untuk toko itu; jumlahnya tetap diisi sales. Lepas barang tidak meminta alasan, sama seperti hari ini.
- 24 Des · G3-B: retur yang semua barangnya tanpa nomor roll boleh dicatat "sudah sampai" oleh petugas gudang (izin pindai), sekali saja; retur campuran tetap dipindai
  per roll. Roll yang menunggu periksa mutu tidak ditawari rak biasa. Roll belum bertag hanya bisa dilewati saat muat dengan alasan, oleh yang berizin.
  Riwayat absen hanya sampai hari ini. iPhone sungguhan belum dicoba.
- 24 Des · G2-B: riwayat dokumen hanya menyebut nama orang bila ada buktinya; selain itu tertulis "tidak tercatat siapa". Pekerjaan terhenti yang diteruskan
  dicatat atas nama yang memulainya. Semua penulisan status kini lewat satu pintu (garis dasar 40 → 0), jadi tulisan status di luar pintu langsung ketahuan.
- 24 Des · G1-H: barang pesanan khusus baru "Siap" sesudah lulus periksa mutu. Tombol beli di pesanan khusus hanya membeli barang pesanan itu, bukan seluruh permintaan
  belinya. Kontrak umum mitra pada rute menang atas kontrak barang itu di mitra lain, kecuali mitra lain itu pemenang sample. PO yang diketik tanpa permintaan beli
  belum tertaut ke pesanan khusus.
- 24 Des · Pemilik: nama pelanggan disembunyikan di surat ke pemasok. Dipasang di satu titik cetak (`services/cetak_pemasok.py`) untuk enam jenis surat, karena namanya masuk lewat judul sample, kepala catatan pesanan khusus, dan baris peruntukan surat jalan makloon. Yang dikenali nama lengkap; singkatan yang diketik sendiri di catatan masih tercetak.
- 24 Des · G1-I: PT yang saldo awal persediaannya sudah dicatat tidak bisa menyalakan mode adaptasi lagi, kecuali jurnal saldo awalnya dibatalkan. Barang masuk/keluar manual yang masih "Sedang diposting" harus diselesaikan sebelum saldo awal dicatat.
- 24 Des · G3-A: opname yang memuat barang beberapa PT hanya bisa ditutup orang yang berwenang di semua PT itu. Petugas gudang hanya bisa mengecek muatan dari gudangnya; Kepala Gudang dan Admin tetap boleh memeriksa seluruh pesanan.
- 24 Des · G5-D: saat aplikasi menyala, jurnal otomatis hanya memeriksa dokumen sejak pemeriksaan terakhir mundur 7 hari; tombol Sinkron tetap memeriksa semuanya. Hitungan tab papan stok dan ringkasan margin disimpan 60 detik. Tidak ada indeks unik baru dan tidak ada data nyata yang diubah.
- 24 Des · G9-A: penyimpanan foto di Cloudflare mati sampai kuncinya diisi pemilik. Bukti uang, laporan bayar, dan persetujuan yang dihapus tidak dibuang otomatis; foto lain dibuang sesudah 30 hari. Sesudah salinan di server dikosongkan, cadangan harian server tidak lagi memuat foto itu. Belum diuji ke Cloudflare sungguhan.

* **24 Des, G6-B (koreksi pesanan):** pesanan dengan cicilan yang disusun orang tidak bisa dikoreksi nilainya sebelum rencana cicilannya dibatalkan
  (jumlah dan tanggalnya sudah disepakati toko). Koreksi harga di bawah batas jenjang kedua cukup izin menyetujui harga; sejak batas itu jenjangnya
  sama dengan ubah jumlah.

* **24 Des, G6-A (pesanan khusus):** orang gudang tidak membaca catatan divisi pada sample; catatan hasil ronde dan alasan batal tetap terbaca semua
  pembaca sample. Kontrak pemasok lama yang sudah memuat salinan catatan pemutus tidak dibersihkan (mengubah data nyata, menunggu pemilik); kontrak
  baru tidak menyalinnya lagi.

* **24 Des, G3-C (HP QC):** petugas QC boleh mengambil sendiri SPK yang belum ditugaskan (bawaan hidup, bisa dimatikan per PT). Sebelumnya SPK tanpa
  petugas tidak bisa dimulai dari HP.
* **24 Des, integrator:** lebar kain satu satuan. Master menyimpan meter, layar dan rumus inspeksi memakai cm (`uom_service.lebar_meter/lebar_cm`). Dulu
  lebar standar meter dipakai seolah cm, sehingga poin per 100 yard persegi keliru sekitar 100 kali bila lebar tidak diukur; dan barang yang dibuat dengan
  memilih lebar "150 cm" di master tersimpan 150 meter. Nilai poin yang sudah tersimpan di SPK lama tidak diubah.
- 24 Des malam: G5-B, G8-B, G2-B digabung sesudah diperbaiki; menunggu tinjauan ulang. Daftar Pesanan Pembelian dengan saringan tahap sempat gagal terbuka di cabang kerja akibat penggabungan (nama yang sudah dihapus masih dipakai); dibetulkan, dan pemeriksa nama yang tidak ada kini jalan di setiap penggabungan.
- Janji barang dari makloon, antar-PT, dan pindah gudang disegarkan oleh tugas dua jam sekali "Barang Pending Siap", bukan saat dokumennya berubah.
- G4-A digabung: satu pesanan bisa dipecah ke beberapa kiriman; tiap surat jalan punya baris tagihan dan jatuh tempo sendiri; batal surat jalan ditolak bila truk sudah berangkat, barang sudah diterima atau diretur, faktur pajak terbit, sudah dibayar, ada nota kredit koreksi, atau periode ditutup; pesanan sample tidak dipecah; penagihan ongkir per PT bawaan mati.
- Tab lama "Picking & Trip" akan dilebur ke Rencana kirim dan Perjalanan (keputusan integrator), sesudah peninjau memastikan tidak ada kemampuan yang hilang.
- G1-H putaran 4: membeli melebihi kebutuhan pesanan cukup dengan alasan tertulis, tanpa izin tambahan. Permintaan beli hasil pemisahan tetap atas nama pembuat asalnya.
- G3-A putaran 3: opname yang sebagian sudah diterapkan boleh dibuka lagi lewat Hitung ulang, hanya untuk sisanya. Dokumen yang gudangnya belum diketahui tetap tampil di meja petugas PT-nya supaya tidak hilang dari semua orang.
- 25 Des: koreksi harga atau diskon hanya berlaku untuk barang yang masih di tangan pelanggan atau belum dikirim; barang yang sudah diretur tetap memakai harga saat diretur (G6-B putaran 4). Harga pesanan pengganti = harga berlaku yang dipakai menghitung nilai returnya (G6-C putaran 4).
- 25 Des: kirim bahan makloon, perbaikan, dan tahan stok per jumlah tidak memakai barang yang sudah dijanjikan ke pesanan; menahan atau meretur roll cacat tetap boleh dengan kabar ke sales (G5-B putaran 5).
- 25 Des: kode opname yang ditutup "Bukan roll" tampil bagi penyetuju, tidak menahan persetujuan (G3-A putaran 5).
- 25 Des: order makloon dinilai lengkap (jasa + bahan) sebelum lahir, dengan aturan persetujuan yang sama seperti PO; "Buat PR" ditahan selama rute atau bahannya belum ada (G1-H putaran 6).
- 25 Des: sopir tetap melihat pengiriman seluas PT (keputusan pemilik 2 Sep 2026) dan hanya mengubah tugasnya; pembatasan "hanya tugasnya" menjadi pengaturan, bawaan mati (G4-A putaran 3).
- 25 Des: laba per pesanan dikurangi ongkir yang ditanggung KN dikerjakan G4-A putaran 3, bukan G4-B.
- 25 Des: pembuatan PDF dipindah dari jalur permintaan, satu PDF sekaligus, untuk semua cetakan (G3-A putaran 6).
- 25 Des: menutup kode opname yang sempat diukur butuh alasan satu kalimat (minimal 3 kata dan 20 huruf); persetujuan tidak ditahan.
- 25 Des: PO yang masih menunggu persetujuan dinilai terhadap versi terakhir yang disetujui, jadi perubahan susulan tidak menghapus persetujuan yang belum diberikan (G1-H putaran 6).
- 25 Des: roll yang sudah dijanjikan ke pesanan tidak bisa diambil untuk makloon, WIP, perbaikan, atau produksi; menahan roll cacat dan retur ke pemasok tetap boleh, janjinya langsung pindah ke barang lain dan salesnya dikabari (G5-B putaran 5).
- 25 Des: tahanan roll punya pemilik: QC hanya melepas tahanannya sendiri, tahanan MD Quality lepas lewat MD Quality atau orang berizin; SPK yang ditutup tidak membuat roll tersedia selama masih ada tahanan (G3-C putaran 4).
- 25 Des: uji lama `test_GRG2_U10_izin_pt` mengikuti aturan "petugas gudang bekerja per gudang"; peran yang disetel per PT tetap tertutup untuk PT lain.
- 25 Des: biaya olah SPK produksi tertutup bagi peran gudang (jumlah barangnya tetap tampil); yang tidak melihat harga masih boleh mengisi isian yang kosong, yang sudah terisi hanya diganti oleh yang melihatnya (G2-D putaran 2).
- 25 Des: satu pintu PDF `services/cetak_pdf.py` dengan proses pekerja terpisah; batas 180 detik per PDF dan 240 detik termasuk antre lewat env, bukan Pusat Pengaturan, karena ini batas teknis (G3-A putaran 6).
- 25 Des: sisa tahan mati dipecah menjadi G7-T2 (stok, gudang, pesanan) dan G7-T3 (uang, pembelian).
- 25 Des: persetujuan makloon boleh terlewati sampai persen "Kenaikan harga beli yang wajib disetujui" (bawaan 10%) selama jenjang penyetujunya sama (G1-H putaran 6).
- 25 Des: order makloon yang dibuat langsung dari Wizard tanpa PR, dan tarif yang diisi sesudah ordernya lahir, mengikuti batas persetujuan yang sama; dikerjakan di putaran lanjutan G1-H.
- 25 Des: perubahan PO yang ditolak seharusnya mengembalikan PO ke isi terakhir yang disetujui, bukan menolak seluruh PO yang barangnya sudah datang (bawaan saya; dikerjakan di putaran lanjutan G1-H).
- 25 Des: roll yang selesai diperbaiki lepas dari tahanan QC dan gudang, tahanan MD Quality tetap; roll yang disisihkan untuk pelanggan tetap Tersedia sampai sisihannya lepas (G3-C putaran 4).
- 25 Des: jadwal jemput retur hanya tampil di posisi, tidak dikabarkan ke sales; perkiraan tiba memakai pengaturan ekspedisi 3 hari dan antar gudang 1 hari (G4-B).
- 25 Des: izin kredit dan bayar sample diputus lewat satu pintu, dan aturan "satu keputusan sekali jadi" ditegakkan di `pintu_status` saat berjalan (G2-C putaran 3).
- 25 Des: roll yang ditolak MD Quality atau QC sesudah dipesan diganti roll lain bila belum disiapkan; bila sudah disiapkan, surat jalannya ditahan sampai rollnya diganti atau dikirim dengan alasan oleh orang berizin (G3-C putaran 5).
- 25 Des: melepas reservasi sebagian bisa menunjuk pesanan tujuan (dengan alasan); tanpa pilihan, barangnya ke pesanan yang menunggu paling lama (G5-B putaran 6).
- 25 Des: isian "HPP perkiraan" untuk barang yang belum punya harga pokok, hanya untuk penilaian persetujuan dan perkiraan laba; harga pokok nyata tetap tidak diisi tangan (G1-H putaran 7).
- 25 Des: impor ke data yang sudah ada: kolom kosong atau tidak ada = tidak diubah, dan pratinjaunya menyebut nilai lama ke baru (G2-D putaran 3).
- 25 Des: koreksi harga sesudah retur hanya mengenai barang yang masih ditagih. Retur yang uangnya belum diproses ikut memakai harga baru; retur yang dibatalkan sesudah koreksi membuat koreksinya menyusul sendiri (G6-B putaran 4).
- 25 Des: papan stok sales hanya menampilkan barang yang juga bisa dibuka sales di katalog (G5-D putaran 2).
- 25 Des: kenaikan harga sesudah barang dikirim: faktur pajak yang belum terbit memakai nilai sesudah koreksi; yang sudah terbit ditandai "Perlu diganti" dan Ganti Faktur memuat nilai barunya (G6-B putaran 5). Bentuk dokumennya perlu dipastikan ke konsultan pajak.
- 25 Des: impor harga membaca tanggal hari/bulan/tahun (17/12/2026) seperti impor mutasi bank; tanggal yang tidak terbaca ditolak per baris, tidak disimpan apa adanya. Rupiah dengan tepat tiga angka di belakang koma (126,540) ditolak dengan pesan (G2-D putaran 4).
- 25 Des (pemilik: "ya ubah"): cara kerja diubah. Semua bagian diselesaikan dan digabung dulu dengan uji pendeknya sendiri; uji penuh, tinjauan bebas, dan jalan per peran dilakukan sekali di versi gabungan, lalu paling banyak dua putaran perbaikan.
- 25 Des: roll yang ditolak sesudah surat jalannya terbit dianggap sudah berangkat (sales, MD Quality, dan gudang dikabari). Izin "Kirim dengan alasan" gugur bila ada tahanan baru. Potongan ikut tolakan warna MD Quality, tidak ikut cacat QC (G3-C putaran 5).
- 25 Des: membatalkan pesanan ikut membatalkan tagihan ongkir truk gagalnya; ongkir ke ekspedisi tetap biaya perusahaan. Bila tagihannya sudah dibayar atau faktur pajaknya terbit, pembatalan ditahan dengan langkahnya. Uang yang masuk sesudah ongkir ditagih dianggap membayar ongkir; uang muka sebelumnya kembali menjadi titipan pelanggan (G4-A putaran 4).
- 25 Des: retur tidak bisa ditolak selama bulan perusahaan yang menanggung ongkirnya terkunci. Barang retur yang ditolak saat sudah di truk dikembalikan sopir ke pelanggan (dengan foto) atau diterima gudang dulu; barang itu tidak masuk stok. Ongkir truk yang sudah jalan tetap tercatat dan ditandai untuk Finance (G4-B putaran 2).
- 25 Des: order makloon dari Wizard yang nilainya di atas batas permintaan pembelian (bawaan Rp50 juta) menunggu persetujuan; selama menunggu semua kirim dan terima order itu ditahan. Order lama yang sudah berjalan tidak ditahan, kecuali mitra, ongkos, atau jumlah bahannya diubah (G1-H putaran 7).
- 25 Des: perubahan PO yang ditolak kembali ke isi terakhir yang disetujui. PO yang belum pernah disetujui tetapi barangnya sudah datang ditutup sebatas yang diterima; yang diterima tetap bisa ditagih atau diretur. Barang tanpa harga dari sumber mana pun membuat order makloon baru ditolak sampai HPP perkiraannya diisi (G1-H putaran 7).
- 25 Des: izin kredit diputuskan sekali, dari Meja Kredit atau dari pesanan, dengan aturan jenjang dan dua orang yang sama. Pembayaran sample yang ditolak bisa diajukan lagi (G2-C putaran 3).
- 25 Des: aksi uang yang terputus karena server mati dilanjutkan sendiri sesudah 10 menit; bila ditolak aturan, menunggu orang. Bila saldo rekening dan buku besar berbeda, buku besar yang dianggap benar; selisih lama tidak ditebak dan dicek Finance (G7-T3).
- 25 Des: stok yang bebas selalu untuk pesanan Pending tertua. Memberikannya ke pesanan lain lewat "Lepas Reservasi Sebagian" dengan menyebut pesanan tujuannya; sales yang terlewati dikabari (G5-B putaran 6).
- 25 Des: harga pesanan pengganti retur = yang terendah antara nilai yang dikreditkan dan harga yang berlaku; pajaknya ikut pesanan asal. Retur yang sudah punya pesanan pengganti tidak bisa dibalik sebelum penggantinya dibatalkan. Nasib roll retur yang ditahan menunggu tahanannya lepas (G6-C putaran 4).
- 25 Des: harga yang dikoreksi sesudah faktur pajak terbit menandai fakturnya "Perlu diganti" beserta selisihnya; Ganti Faktur memuat angka baru. Usulan untuk konsultan pajak: harga naik = faktur pengganti, harga turun atas barang terkirim = dokumen retur (G6-B putaran 5).
- 25 Des: menyalakan ulang server tidak lagi mengubah cara hitung PPN perusahaan yang hanya menyimpan setelan pajak lain. Data yang telanjur tidak dibetulkan otomatis; diputuskan Finance (G6-B putaran 5).
- 25 Des: dasbor pengiriman tidak lagi memuat grafik cara kirim dan alur status; jumlah per status ada di saringan. Jumlah per cara kirim tidak ditampilkan (G7-L3).
- 25 Des: berat, dye lot, pemilik, dan patokan roll tersembunyi di tampilan standar daftar roll; dinyalakan lewat "Tampilan" (G7-L3).
- 25 Des: "Lepas Reservasi" menuntaskan dulu koreksi pesanan yang menggantung, sama seperti pintu lain (ditemukan uji gabungan G5-B dan G6-B).
- 25 Des: hitungan opname yang dibuat sebelum barangnya diminta dihitung lagi ditolak, termasuk yang baru terkirim dari HP yang tadinya tanpa sinyal (G7-T2 bagian pertama).
- 25 Des: hasil potong tidak bisa dikirim ke gudang nonaktif (G7-T2 bagian pertama).
- 25 Des: tiga kartu angka di atas POS dan lima kartu angka di Koreksi dihapus; jumlahnya ada di saringan. Pembatalan Permintaan Internal meminta alasan (G7-L1).
- 25 Des: Kunjungan Sales masuk menu Admin Sales; datanya tetap disaring server menurut cakupan sales dan PT (G7-L1, aksesnya ditinjau integrator).
- 25 Des: pemilih roll mendahulukan kota jualan; kota lain tetap bisa dipilih (G7-L1).
- 25 Des: PO yang perubahannya ditolak tidak bisa diubah selagi akibat penolakannya belum tuntas. Akibat yang tertahan karena dokumen lain sedang dipakai disusulkan sendiri, bukan jadi galat. Klaim ke makloon dari tolak QC dibuka sebelum keputusan QC ditutup.

- 25 Des · G7-T: proses yang diam lebih dari 10 menit diteruskan otomatis (paling lama 7 hari); sesudah itu menunggu orang di Kunci Saga. Proses yang
  ternyata hanya beku lalu bangun berhenti menulis (409 "sudah diteruskan pihak lain"). Kunci yang dipasang di luar `atomic_claim.claim` wajib didaftarkan ke `services/pegangan.py`.
- 25 Des · Uang yang sama = tercatat sesudah proses pertama mulai, dengan pelanggan, rekening, nomor referensi, dan jumlah yang sama; uji lama disesuaikan.
- 25 Des · Order makloon lama tanpa bahan (jasa saja) dinilai dari jasanya; order baru tetap wajib berbahan.

- 25 Des · Putaran perbaikan 1 dimulai sebelum G7-T2 tergabung, hanya di berkas yang tidak disentuh G7-T2: P1-A (retur antar-PT, urutan tutup buku, ongkos perbaikan
  di mitra), P1-B (muat dan kirim per kiriman, logistik), P1-C (simpanan orang lain tidak tertimpa diam-diam), P1-D (isian layar yang hilang atau salah baca).
  Tinjauan bebas berjalan bersamaan: R1 alur uang, R2 alur stok dan pembelian; alur retur ditinjau sesudah G7-T2 masuk.
- 25 Des · Tutup buku: bulan ditutup berurutan (bulan tanpa jurnal dilewati), bisa dimatikan di pengaturan. Boleh diubah pemilik.

- 25 Des · Pemilik: rilis dilakukan SEBELUM uji besar (langkah 4), sesudah semua bagian tergabung, alur retur ditinjau, dan putaran perbaikan 1 masuk.
  Di aplikasi yang dipakai, yang penting hanya data stok seminggu terakhir; sisanya data uji.
- 25 Des · Latihan rilis di salinan data uji: stok yang dicatat versi lama sama persis di versi baru, draf lama bisa diselesaikan, dan versi lama tetap
  bisa membuka data sesudah versi baru dipakai. Alat banding sebelum/sesudah: `scripts/rilis/potret_stok.py` (hanya membaca). Diulang di versi rilis akhir.

- 25 Des · P1-A tergabung. Bawaan: tutup buku berurutan menyala, termasuk tahunan (`periode.tutup_berurutan`); membatalkan retur antar-PT yang disetujui
  butuh izin membuat dan menyetujui; tagihan perbaikan di mitra mengikuti pengaturan jasa makloon; roll rusak total dari perbaikan menjadi kerugian (5-9500);
  tab Perbaikan tampil untuk Finance. Selisih nilai stok terhadap buku: hitungan roll tolakan QC, sudah dibetulkan, selisih ketiga PT di data uji 0.

- 25 Des · P1-D tergabung. Bawaan: titik di antara tiga angka = ribuan ("1.400" = seribu empat ratus), hasil bacanya tampil, dan ada tombol "Maksudnya
  1,4"; daftar panjang roll dan berkas unggahan menolak tulisan yang bisa dua arti, termasuk Excel Barang Masuk Manual. Pesanan khusus lama yang sudah
  menunggu persetujuan tidak diperiksa ulang warnanya. Sebelum rilis: periksa aturan konversi khusus yang tersimpan dua desimal (hanya dibaca).

- 25 Des · P1-B tergabung. Bawaan: armada dengan tanggal sama atau kosong dianggap bentrok, dan berangkat menunggu armadanya pulang; roll yang diambil
  sesudah cek muat perlu cek atau izin baru; laporan selisih RFID paling lama 366 hari; perjalanan yang hanya menjemput retur diurus petugas lokasi
  yang menyusunnya (`gudang_pembuat`). Pelajaran uji: database tiruan menerima kolom bernama kosong, MongoDB asli menolak.

- 25 Des · P1-E tergabung. Bawaan: barang kurang atau tidak sesuai diputus pemegang `wms.approve`, pilihan bawaannya "terima yang datang saja"; taksiran
  permintaan internal memakai harga jual dan dokumen lama dihitung saat dibaca; Cakupan data di Pusat Export butuh `audit.view`; nama toko baru paling
  panjang 160 huruf.
- 25 Des · P1-C tergabung. Bawaan: harga, rekening, dan termin tanpa nilai yang dilihat ditolak; isian lain dari layar lama tetap diterima. 21 layar
  sejenis yang jarang dipakai (anggaran, aset tetap, setelan gaji, BOM, dan lain-lain) belum dipasangi, terdaftar di `verify_simpan_usang.py`.

- 25 Des · P1-F tergabung. Bawaan: kelebihan bayar karena nilai pesanan turun menjadi titipan pelanggan otomatis saat disetujui (pesanan bernota
  koreksi tidak ikut); kasus uang muka pemasok hanya dari tagihan yang dibayar melebihi nilainya; kasus salah PT hanya dari Dana Titipan PT
  penerima; kas yang sudah cocok dengan mutasi bank tidak bisa dibatalkan; kas lama tanpa tanda dibiarkan, tanpa migrasi.

- 25 Des · Uji uang dan stok per berkas menemukan satu bug: server yang macet saat membuat PO lalu bangun lagi menulis tugas terima barang kedua.
  Tulisannya kini bersyarat "belum ada tugas terbuka". Uji ongkir G4-A disesuaikan: tombol yang ditekan lagi baru mengambil alih sesudah 3 menit.

- 25 Des · P1-F lanjutan tergabung: kelebihan bayar pemasok yang sudah jadi uang muka ikut ditarik saat pembayaran asalnya dibatalkan. Bawaan: uang muka
  satu kasus ditarik utuh dan kelebihan tagihan lain di kasus itu kembali "belum dicatat"; sudah dipakai = pembatalan ditolak dengan nama dokumen
  pemakainya; izinnya izin batal bayar; kasus lama yang tidak menunjuk tagihan tidak ikut mundur.

- 25 Des · G7-T2 bagian kedua tergabung: semua unit gelombang sudah masuk cabang bersama. Bawaan: retur beli yang ditolak pemasok dan barangnya kembali
  menunggu QC, kecuali gudang mengisi mutunya saat itu; tutup sisa yang notanya sudah terbit hanya bisa dilanjutkan, tidak dilepas; hitungan opname
  yang rollnya berubah sesudah dihitung ditolak, bukan ditebak.
- 25 Des · P1-G tergabung. Bawaan: pesanan lama tanpa tanda baris diisi dari baris pertama; koreksi, tutup sisa, dan batal satu barang menolak barang
  yang ada di dua baris; data induk bersama tetap bisa diubah dari mode satu PT.
- 25 Des · Roll yang sudah ditulis di draf perbaikan tidak lagi dibagi otomatis ke pesanan; orang tetap boleh memilihnya sendiri (P1-B S-10).

- 25 Des · P1-F putaran ketiga tergabung. Bawaan: kelebihan uang dari barang yang dibatalkan langsung menjadi titipan pelanggan, tidak menunggu nota
  kreditnya terbit; pesanan yang sudah punya nota koreksi harga tidak ikut.
- 25 Des · Tinjauan bebas alur retur selesai (R3): retur beli dan gudang 8 salah uang atau stok, retur penjualan 5 salah uang atau pajak dan 1 buntu.
  Dikerjakan sebagai P2-A (retur beli), P2-B (pesanan ke gudang, pindah gudang, saldo), P2-C (retur penjualan). Ini putaran kedua dan terakhir.
- 25 Des · Baris saldo stok dobel dicegah tanpa indeks unik baru: tandanya dibuat tetap dari barang, gudang, dan PT; baris dobel lama digabung saat
  saldonya dihitung ulang.
- 25 Des · P2-A digabung. Roll retur lewat pemasok ditahan sejak disetujui; retur sebelum barang ditagih tidak bisa menjadi potongan kontrabon;
  retur yang disetujui tetapi belum dikirim bisa dibatalkan supaya rollnya lepas. Potong contoh MD Quality ikut menghormati tahanannya.
- 25 Des · Perubahan PO dan PO yang ditolak kini memakai toleransi satuan PT dokumennya (dulu nilai grup), ditemukan uji server penuh.
- 25 Des · P2-C digabung. Pembatalan uang bulan yang sudah ditutup: pembaliknya bertanggal hari ini di semua pintu kas (sudah begitu sejak dulu);
  daftar kas bulan lama ikut berubah, buku besarnya tidak. Dibiarkan sama di semua pintu sampai pemilik memutuskan lain.
- 25 Des · Diskon pengganti retur dibatasi nilai barang yang diretur sebelum PPN.
- 25 Des · P2-B digabung; semua unit gelombang besar dan dua putaran perbaikan selesai. Fitur dibekukan sampai rilis: sesudah ini hanya salah uang, salah
  stok, akses bocor, atau pekerjaan buntu yang dibetulkan; sisanya masuk daftar.
- 25 Des · Saldo lama tanpa satu roll pun tidak dinolkan, dan dua baris saldo yang angkanya berbeda tanpa roll dibiarkan (dicatat di log).
- 25 Des · Papan stok tetap menghitung roll di draf perbaikan sebagai Tersedia; jawaban "cukup atau tidak" untuk pesanan yang menguranginya.

- 25 Des (latihan rilis) — penjadwal versi rilis tidak menyala (`datetime.now` dengan zona berupa teks); dibetulkan 686b40b4, ujinya menyalakan penjadwal sungguhan.
- 25 Des (latihan rilis) — pesanan yang sisanya ditutup tidak menunggu tugas yang tidak pernah lahir; "Buat tugas ambil" menuntaskan koreksi pesanan yang terhenti lebih dulu; terima pindah gudang tidak (satu pesanan yang terhenti tidak boleh menahan satu truk).
- 25 Des (gambar produksi) — `deploy/Dockerfile.backend` tidak memasang Pango, jadi WeasyPrint tidak jalan di VPS dan setiap PDF menjadi satu halaman "PDF fallback". Kode: halaman palsu itu dihapus, sekarang galat yang menyebut sebabnya. Berkas produksinya **menunggu izin pemilik**: tambah `libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 fonts-dejavu-core fonts-liberation` (sudah dicoba di salinan, PDF pesanan jadi).
- 25 Des — migrasi bentuk riwayat lot (`scripts/migrate_lot_status_history_keys.py`) selalu dilewati di VPS karena folder `scripts/` tidak ikut ke gambar. Dibiarkan: penulis riwayat di versi lama sudah memakai bentuk baru.
- 26 Des (pemeriksaan versi rilis, `6d47c484`) — server 10.755 lulus dan 4 merah yang sudah dibetulkan sesudah suite mulai; layar 4.399 lulus; uji mati di tengah, balapan, dan urutan acak 22 berkas lulus, satu uji lagi (Ganti Roll saat server membeku) macet karena alat ujinya: "server kedua" menunggu antrean di memori `pembagian._giliran` milik server yang beku. Alatnya dibetulkan (`_bekukan_jam` mengosongkannya), ujinya lulus; di VPS hanya ada satu proses, jadi aplikasinya tidak kena; 33 berkas uji yang memakai alat itu diulang di `71a1681b`: 499 lulus; 225 layar komputer dan 874 tampilan HP untuk 13 peran tanpa galat; perintah potret stok berhasil dari dalam gambar server.
- 26 Des (gate statik) — merah yang tersisa bukan uang, stok, atau akses: istilah campuran 96, pola tampilan memuat/kosong, enam salah alarm `verify_create_modal`, batas angka 5 (lama), ukuran berkas 2. Dikerjakan sesudah rilis.
- 26 Des (rilis) — pemilik mengizinkan pustaka huruf PDF di `deploy/Dockerfile.backend` dan versi baru masuk ke `main`. Gambar server dibangun dari berkas itu, dinyalakan di atas salinan data versi lama: siap 14 detik, stok sama persis, masuk per peran jalan, 35 jenis dokumen tercetak utuh (dua lagi tidak punya contoh data).

- **27 Des 2026, izin pemilik ("Masukkan ke main"):** tampilan Arah A masuk ke `main`: kepala tabel biru tua, satu bentuk untuk semua layar, jendela, dan HP, satu perangkat grafik, serta pemeriksa INV-UI-18. Dua angka ikut dibetulkan: lewat jatuh tempo per cicilan dan umur hutang di Posisi Keuangan. Izin ini hanya untuk isi itu.
  Uji: 4.412 uji layar lulus di pohon akhir. Gate cepat harus dijalankan dengan `MONGO_URL`; tanpanya 11 pemeriksaan pengaturan gagal tanpa pernah
  berjalan. Dijalankan dengan benar: 11 itu lulus. Tujuh tetap merah dan isinya sama dengan `main` `9a7d1125`: `validate_compliance`, `check_nav_map`,
  `create_modal`, `ux_audit`, `ref_unlink`, `audit_i18n_id`, `numeric_bounds`.
  Latihan pemasangan `ee5ec103` (gambar backend dan web dibangun dari `main`, di atas salinan data versi lama): menyala 15 detik, `STOK SAMA
  PERSIS`, tujuh peran bisa masuk, PDF rekening pelanggan tercetak, layar komputer dan HP terbuka tanpa galat.

- **27 Des, QC yang diminta sales (GQ-1).** Pemilik: "ya perbaiki, dan kembangkan dan pikirkan bagaimana ux yang baiknya". Petugas QC memutus per roll
  dan mengirim hasilnya sendiri; roll yang tidak lolos langsung diganti; contoh yang gagal naik menjadi seluruh roll. Rinciannya `hasil/GQ-1.md`.
  Ada di cabang kerja saja.
- **27 Des, pemeriksaan semua fitur.** Pemilik: "semua temuan tampung jangan langsung mulai ... karena saya ingin verifikasi dulu semuanya". Gudang,
  logistik, Tanya KN, WorkHub, handheld, printer, dan reader diperiksa dan ditulis sebagai laporan. Tidak ada yang diperbaiki sebelum pemilik memilih.
- `tests/test_l05_l06_t1_iter199.py::test_receive_shared_warehouse_ok` gagal juga di kode sebelum GQ-1: persiapan datanya usang.
- **27 Des, semua pemeriksaan selesai.** 1.173 aktivitas dicek: gudang 528, logistik 187, Tanya KN 164, WorkHub 83, handheld 63, printer 60, reader 88. Laporan:
  `DAFTAR_FITUR_GUDANG.md`, `DAFTAR_FITUR_LOGISTIK.md`, `TANYA_KN_KEMAMPUAN.md`, `WORKHUB_KEKURANGAN.md`, `ALAT_HANDHELD_PRINTER_GERBANG.md`. Nomor temuan
  (GD, LG, AI, WH, HH, PR, RD) tetap. **Belum ada yang boleh dikerjakan sebelum pemilik memutus per nomor.**
- **27 Des, permintaan baru pemilik.** (1) Foto surat jalan "bisa sampai lebih dari 5 halaman jangan batasi". (2) "pengiriman bisa lebih dari 1 kali, bayangkan
  pesanan 1000 roll ini bisa di hari itu dengan banyak armada dan bisa partial hari berbeda". (3) Ragu soal susunan halaman gudang dan pengiriman: "tempat inputnya
  apakah terpecah pecah atau saling berjauhan". (4) "saya ingin deploy dulu yang terkini", lalu laporan lengkap semua yang ditampung, bergambar. Butir 1 sampai 3 diuji
  dan ditampung; belum ada yang diperbaiki.
- **27 Des, tinjauan GQ-1 oleh yang bukan pembuatnya.** Tiga hal menahan rilis dan sudah dibetulkan: rincian SPK pesanan yang selesai merusak layar, pesanan lama yang
  sudah lulus QC contoh tertahan sesudah pemasangan, dan roll cacat yang belum dikirim hasilnya ikut berangkat bila QC dibatalkan. Pemeriksa baru: INV-NAMA-01.
  Rincian dan yang masih ditampung: `hasil/GQ-1.md`.

## Temuan di luar unit

Pemeriksaan X1 (bagian yang belum pernah diaudit). Yang tinggi, semuanya sedang diperbaiki:
- Realisasi pesanan khusus lewat makloon selalu ditolak, dan SPK yang dibuat lewat permintaan beli tidak tertaut ke pesanannya.
- SPK makloon memakai ongkos kontrak warna pertama, bukan kontrak pemenang tiap warna.
- Pesanan dalam meter dihitung sebagai yard, sehingga barang yang dipesan kurang sekitar 8,6 persen.
- Laba pesanan makloon belum memasukkan biaya kain, sehingga pesanan rugi terlihat untung.
- Pesanan biasa berharga Rp 0 lolos sampai terkirim.
- 24 Des · Dari G1-I: jurnal ongkir retur (`return_logistics_service.sync_journals`) dan reklas saldo gantung (`gl_service.reclass_suspense`) belum tahan dua orang bersamaan; reklas juga belum memeriksa sisa saldonya. Masuk unit lanjutan G7-T2.
- 24 Des · Dari G3-A: menutup opname aman diulang sesudah gagal di tengah, tetapi belum didaftarkan untuk dilanjutkan otomatis (`services/niat.py`); masuk G7-T2. Nama PT hasil baca surat jalan (`goods_receipt_ocr_service.py:260`) dibaca dari koleksi yang salah; masuk G2-C.
- 24 Des · Dari G5-D, masih berat: Profitabilitas, tabel Capaian Insentif, arus kas tanpa periode, kesehatan pengaturan (pemuatan pertama), dan laporan mutasi. Syarat layar awal di bawah 3 detik belum terbukti; diukur lagi saat mesin uji tenang.
- 24 Des · Dari tinjauan G1-I (perilaku lama): membalik jurnal koreksi saldo awal rekening tidak mengembalikan saldo rekeningnya, dan menyimpan nilai yang sama lagi tidak membuat jurnal (`bank_service.py:873`). Masuk G7-T2.
* G6-B: persetujuan harga khusus lama yang disetujui sesudah koreksi harga masih menimpa harga koreksi (putaran 3 G6-B). Tutup sisa dan lepas
  sebagian roll belum diteruskan sendiri bila server mati di tengah (G7-T2).
* 27 Des · GQ-1 ditinjau ulang oleh yang bukan pembuatnya: tidak ada yang menahan rilis. Tiga celah tersisa dibetulkan (QC diubah ke contoh, tanda petugas saat
  pembatalan, satu pesanan bermasalah menghentikan yang lain); empat hal ditampung di `hasil/GQ-1.md`.
* 27 Des · Susunan halaman gudang dan pengiriman, pesanan 1.000 roll, dan foto surat jalan banyak halaman ditelusuri: 94 masalah ditampung di
  `SUSUNAN_HALAMAN_DAN_1000_ROLL.md`. Belum ada yang diperbaiki; menunggu pilihan pemilik per nomor.
* 28 Des · Pembetulan tampilan nomor 1 sampai 4 dari `POLA_TAMPILAN_KOSONG.md` dikerjakan di komponen bersama: kalender dan palet, satu bentuk kosong, yang kecil-kecil,
  dan halaman otomatis. Pemeriksa barunya INV-UI-19 (`scripts/ui/ukur_keadaan.js`: data kosong, contoh, banyak pada tiga ukuran layar). Nomor 5 sampai 8 belum dikerjakan;
  aturan tab (T-42) menunggu pemilik.
