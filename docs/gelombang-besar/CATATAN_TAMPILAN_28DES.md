# Catatan tampilan dari pemilik, 28 Desember 2026

> Ditampung dulu, belum ada yang diubah. Versi yang dilihat pemilik: versi terpasang di server (tampilan Arah A), data hampir kosong. Pemilik masih mengirim catatan.

| No | Layar | Kata pemilik | Yang terlihat | Dugaan sumber |
|---|---|---|---|---|
| T-01 | Beranda, kotak "Sales teratas bulan ini" dan "Tagihan lewat tempo per sales" | "jika sales ada banyak apakah komposisinya akan berubah dan menjadi tidak rapih?" | Dua kotak berdampingan tingginya berbeda; kepala kotaknya juga beda tinggi karena satu punya tanda tanya | Kisi dua kolom memakai `items-start`; tinggi mengikuti isi masing-masing (`AdminHome.jsx`). Diuji 28 Des: server membatasi keduanya 5 baris, jadi tidak memanjang; tetapi 5 sales dengan 2 yang telat meninggalkan lubang 145 piksel, dan pada jumlah sama pun tabelnya tidak sejajar 7 piksel |
| T-02 | Pusat Persetujuan, daftar jenis di kiri | "tidak ada stylenya flat kosong, jelek" | Daftar menempel di latar abu-abu tanpa kartu, semua angka 0 sama rata | `ApprovalTypeList` tidak punya bingkai |
| T-03 | Kotak Kerja, semua tab | "tidak konsisten" | Kosongnya empat bentuk: melayang di latar tanpa kartu (Giliran saya, Saya minta), tabel berbaris (Tim saya), melayang dengan tombol (Kanal), tabel dengan teks abu kecil (Pantau pesanan). Batang alat kosong yang hanya berisi satu tombol | `EmptyState` dipakai di luar kartu; `ResponsiveTable` punya bentuk kosong sendiri |
| T-04 | Tanya KN, kotak pertanyaan | "terpotong" | Kotak isian terpotong di bawah pada layar setinggi kira-kira 900 piksel; halamannya ikut bergulir | Hanya terjadi di tab Laporan, yang daftar kirinya panjang; di tab Peringatan kotaknya utuh. Jadi daftar kiri yang mendorong tinggi `tanya-layout` melewati batasnya |
| T-05 | Tanya KN, daftar laporan di kiri | "flat dengan latar" | Warna panelnya hampir sama dengan latar halaman | Panel kiri memakai warna latar, bukan warna kartu |
| T-06 | Tanya KN, tab Tindakan | "tidak ada style" | Satu kalimat abu kecil di kotak putih yang besar | Kosongnya teks biasa, bukan bentuk kosong bersama |
| T-07 | Tanya KN, tab Peringatan | "buruk" | Panel kiri setinggi layar hampir kosong; judul huruf besar biru, tombol kecil bulat, dan teks abu yang menjorok sendiri; tidak satu pun sama dengan panel lain | Panel kiri digambar tersendiri di tiap tab |

Ditemukan sendiri di foto yang sama: judul berulang ("Kotak Kerja > Kotak Kerja", "Tanya KN > Tanya KN"), dan letak tab berbeda (menempel di kepala putih di Pusat Persetujuan, di latar abu-abu di Kotak Kerja dan Tanya KN).

## T-08. Meja Admin Sales (berlaku untuk semua Meja Peran)
Kata pemilik: "masih sangat flat dan jika ada antrean apa yang terjadi di halaman ini ?, bisa diklik ? muncul pop up ? lalu bisa membantu navigasi ? ini harus dijadikan UX yang baik mempermudah user".

Diperiksa di data contoh, 28 Des:
* Ada isinya: tiap antrean menjadi kartu berisi 5 baris, dengan cari, saring, urut, dan halaman sendiri. Klik baris membuka rincian di jendela; klik tombolnya membuka jendela tindakannya. Orangnya tetap di Meja.
* Kosong: 16 kotak seragam yang bentuknya seperti tombol tetapi tidak bisa diklik. Empat namanya terpotong.
* Belum membantu: tidak ada ringkasan di atas, jadi 9 antrean harus digulir; urutannya menurut umur tertua, sehingga "Perlu diperiksa & dilepas ke gudang" (27 pesanan, Rp1,27 miliar) ada di urutan ketujuh di bawah cetak dokumen lama.

## T-09. Dasbor Penjualan, bagian bawah
Kata pemilik: "sama dengan latar seperti tidak ada element ui, flat". Yang terlihat: "Keadaan pesanan sekarang", "Perlu tindakan", dan keterangan rumusnya langsung di latar halaman tanpa kartu; nama dan angkanya terpisah jauh; "Perlu tindakan" tidak punya tanda bisa diklik, sedangkan di sebelahnya ada. Sepola dengan T-02, T-03, dan T-05: bagian halaman tanpa kartu.

## T-10. Pesanan Sample, tab Meja Cutting
Kata pemilik: "buruk dan tidak konsisten". Foto: `t10_pesanan_sample.png`.
* Empat kotak antrean dengan dua gaya. Kotak pertama digambar sendiri: kepalanya tanpa warna, ikonnya di kotak biru, kosongnya satu kata "Kosong.", dan di dalamnya ada kartu lagi. Tiga lainnya memakai kartu antrean bersama.
* Kotak pertama sebenarnya sisa: isinya hanya penunjuk ke Gudang › Cutting. Antrean potong sample sekarang tampil di tiga tempat (tab ini, Meja Sample, Cutting). Audit pintu ganda baru mencatat dua (S16, dijawab lewat A29: antrean potong hanya di Cutting). Tab ini perlu ikut.
* Tiap kotak kosong setinggi kira-kira 550 piksel, jadi empat antrean kosong memakan dua layar.
* Tombol bantuan dan muat ulang melayang sendiri di kanan atas, di luar batang alat. Judul berulang: "Pesanan Sample > Pesanan Sample (SOS)".

## T-11. Produk & Varian, rincian artikel (CERUTY, 29 varian)
Kata pemilik: "sangat berantakan panjang kebawah tidak ada paginasi". Foto: `t11_produk_varian.webp`.
* 29 kartu varian berderet ke bawah di kolom kiri, tanpa kotak cari, halaman, atau gulir sendiri. Rincian di kanan berhenti di atas, jadi memilih varian ke-20 membuat orang harus menggulir naik untuk melihat hasilnya, dan sisa layarnya kosong.
* Tiap kartu mengulang hal yang sama (Rp 0, Produksi, tanpa foto) dan memakan sekitar 90 piksel, padahal yang membedakan hanya warna, stok, dan harga.
* Sisi kanan tanpa kartu: judul, tersedia, warna, galeri, dan dua tombol melayang di latar.
* Keterangan artikel memuat catatan kerja internal dari berkas persiapan (nomor batch, "PERKIRAAN", kode BARANG-BARU).

## T-12. Produk & Varian, kepala rincian artikel
Kata pemilik: "flat". Foto: `t12_kepala_artikel.png`. Yang terlihat: nama artikel, kode, status, dan dua tombolnya melayang di latar, sedangkan ringkasannya baru mulai di kartu di bawahnya; seharusnya satu kesatuan. Warna ditulis dua kali: 29 keping di kartu ringkasan, lalu 29 kartu varian di bawah. Judul varian ("Warna 39 · Grade A") sama besar dengan judul artikelnya, jadi tidak jelas mana yang utama. Kode dan harga Rp 0 tampil lebih menonjol daripada stoknya.

## T-13. Produk & Varian, kartu ringkasan artikel
Kata pemilik: "tidak rapih". Foto: `t13_kartu_artikel.png`. Yang terlihat: lima jenis isi ditumpuk tanpa garis bantu yang sama (tiga angka, paragraf, warna, grade, desain); paragraf catatan kerja memakan tempat paling besar; 29 keping warna tidak diurutkan dan membungkus ke baris kedua; satu keping grade "A" berdiri sendiri; angka lebar ditulis "1.48 m" (titik), seharusnya "1,48 m"; sisa kartu di kanan kosong.

## T-14. Produk & Varian, tab dalam dan rincian varian
Kata pemilik: "flat". Foto: `t14_tab_dan_rincian_varian.png`. Yang terlihat: tab dalam (Varian & galeri, Informasi produk, dan lainnya) hanya tulisan di latar; seluruh rincian varian di kanan tanpa kartu; tiga kotak Warna internal, supplier, customer warnanya sama dengan latar dan isinya hampir kosong; galeri kosong menjadi kotak abu besar dan keterangannya terpisah di sebelahnya; stok ditulis tiga kali (di kartu kiri, di bawah judul, di kotak Tersedia); "Cakupan saya 0 roll" berwarna merah padahal barangnya ada, milik PT lain (pemilik sedang melihat sebagai Sukacita, barangnya milik Cipta Sandang).

## T-15. Produk & Varian, tab Informasi produk
Kata pemilik: "flat tidak rapih". Foto: `t15_informasi_produk.png`. Yang terlihat: empat kartu dua kolom dengan tinggi berbeda, meninggalkan dua lubang abu besar di kiri (sepola dengan T-01); judul bagian huruf besar biru tanpa kepala kartu, beda dari kotak di layar lain; warna ditulis untuk ketiga kalinya dan tiap keping menulis namanya dua kali ("42C 42C", grade "A XA"); satu kalimat "Tidak ada" memakai kartu sendiri dengan huruf lebih besar dari isi lain; istilah campur ("Finished (Jadi — dyed/printed)", "woven", "umum", "Kain dasar (master data)"); catatan kerja tampil lagi; tombol "Kebijakan produk baru" melayang di bawah.

## T-16. Pustaka Warna, Riwayat labdip di atas rincian warna
Kata pemilik: "ui ux yang buruk tidak rapih". Foto: `t16_popup_bertumpuk.png`. Yang terlihat: jendela kedua muncul di atas jendela pertama, lebih lebar dari yang di bawahnya, menutupi isi yang baru dibuka, dan isinya hanya satu kalimat "Belum pernah ada labdip"; keduanya menggelap dua kali. Seharusnya riwayatnya tampil di jendela yang sama (sebagai bagian), dan bila kosong cukup satu baris.
Ditemukan bersamanya: banyak warna di pustaka memakai warna pengganti abu yang sama (#B8B2A7), sehingga Basil, Cappuccino, dan Asphal tampil abu seolah itu warna aslinya. Yang belum diisi harus terlihat "belum diisi".

## T-17. Harga per Pelanggan
Dikirim tanpa keterangan. Foto: `t17_harga_pelanggan.png`. Yang terlihat: layar kosong seluruhnya dengan perintah "Pilih pelanggan dulu" yang melayang di latar; batang alat hanya berisi satu kotak; kotak carinya beda gaya dari kotak cari lain (tanpa kotak biru di ikonnya); tab yang sedang ditunjuk tetikus ("Kategori") tampil hampir sama dengan tab yang aktif, jadi seperti dua tab aktif (juga terlihat di foto Pusat Persetujuan dan Produk & Varian). Dari sisi pemakaian: layar tidak memberi tahu pelanggan mana yang sudah punya harga khusus.

## T-18. Buat permintaan pembelian, memilih barang
Kata pemilik: "beli sudah pasti grade a lalu kalau bisa ui uxnya pilih artikel, ini artikel dan varianya juga muncul". Foto: `t18_pilih_barang.png`.
* **Keputusan pemilik:** pembelian selalu grade A. Grade tidak ditanyakan dan tidak ditulis di pemilih pembelian; barang BS dan grade lain tidak tampil di sana.
* **Permintaan:** pilih artikel, lalu variannya langsung muncul.
* Yang terlihat: kotak berlabel "Artikel" membuka daftar **SKU**, jadi CERUTY muncul 29 kali; sesudah memilih satu, kotak "Warna" masih harus dipilih lagi, lalu "Tambah barang", diulang untuk tiap warna. Barisnya mengulang "Woven, Finished, yard". "BS Kiloan Campur" ada di urutan pertama. Jendelanya juga di atas jendela lain (sepola dengan T-16), dan daftarnya tanpa halaman (sepola dengan T-11).
* Usul: satu pemilih bersama untuk semua pembelian (permintaan, PO, penawaran, kontrak): artikel di kiri, seluruh warnanya di kanan dengan stok, sedang dipesan, dan kotak jumlah per warna; satu kali Tambah untuk banyak warna.

## T-19. Buat permintaan pembelian, warna dipilih dua kali
Kata pemilik: "dimana ini ada redudansi, dan grade tidak perlu ada". Foto: `t19_warna_dua_kali.png`. Yang terlihat: warna sudah dipilih di jendela "Pilih barang" (16C), lalu kotak "Warna" meminta hal yang sama lagi; tiap pilihan mengulang "grade A" dan kode panjang yang sudah memuat huruf A-nya; tidak ada titik warna, stok, atau yang sedang dipesan; daftarnya menutupi tombol Batal. "Alasan memilih beli atau makloon" selalu tampil padahal hanya wajib dalam keadaan tertentu. "Langsung ajukan persetujuan. Nilai kecil disetujui sendiri." tidak menyebut nilainya.

## T-20. Pembelian dimulai dari pemasok (keputusan alur)
Kata pemilik: "sebenarnya dari sini sudah benar pilih artikel dulu namun muncul varian juga, namun sebaiknya yang pertama adalah pilih supplier dulu karena berdasarkan supplier baru anda bisa memilih pembelian artikel apa karena begini, barang bisa di beli berdasarkan histori kontrak dari produk yang dibuat dengan supplier, beli product a kontrak dengan supplier a tidak mungkin beli ke supplier b jika tidak ada kontrak dan sekarangkan nama barang ada kode suppliernya juga".
* **Keputusan pemilik:** urutannya pemasok, lalu artikel, lalu warna. Artikel yang tampil hanya yang boleh dibeli dari pemasok itu. Tanpa kontrak dengan pemasok itu, barangnya tidak bisa dibeli darinya.
* Sekarang: permintaan pembelian dimulai dari barang, pemasoknya boleh kosong, dan ada tombol "Tampilkan semua" yang melewati saringan kontrak. Form PO sudah dimulai dari pemasok tetapi daftar barangnya tidak disaring. Di server hanya ada peringatan di PO bila pemasoknya beda dari pemasok artikel (R-9, 22 Des: "peringatan, bukan blokir; blokir bisa menyusul"). Keputusan ini mengubah R-9 menjadi menolak. Aturannya harus dipasang di server untuk semua pintu pembelian (permintaan, PO, penawaran, kontrak, Saran Beli, pemenuhan, pesanan khusus, kartu Tanya KN), bukan hanya di layar.
* Belum diputuskan: kain yang sama dari pemasok kedua yang juga berkontrak, menjadi artikel baru berkode pemasok itu (sejalan dengan R-9 "satu pemasok per artikel"), atau tetap satu artikel.

## T-21. Kalender: nama hari tidak terbaca (kerusakan)
Kata pemilik: "hari jadi tidak terlihat seperti ini". Foto: `t21_kalender.png`. Yang terlihat: baris Sen sampai Min berlatar biru tua dengan huruf gelap, dan kolomnya bergeser dari angkanya; hari ini berwarna hijau, bukan biru seperti gaya lain.
Sebab: aturan kepala tabel biru tua Arah A (`styles/components.css`, `:where(:is(#root, [role="dialog"]) table thead) th`) mengenai semua tabel, termasuk tabel di dalam kalender. Kena di semua isian tanggal. Pembetulan kecil: kalender dikecualikan dari aturan itu. Pemeriksa: kontras huruf di semua komponen bersama, bukan hanya di layar.

## T-22. Buat Order Makloon (rancangan ulang alur)
Kata pemilik: "disini pastikan product finishedgood lalu sama dengan po tapi makloon berati bisa menambah supplier (pembelian langsung juga sama bisa ada navigasi cepatnya juga menuju ke pembuatan kontrak), untuk bahan saya lihat juga langsung muncul semua product tampa filter seharusnya adalah bahan (bukan finished) dan sesuai BOM, dan jika belum ada bom bisa dibuatkan jadi bahanya juga harus jelas jangan bisa pilih asal acak ( ada greige ada benang) dan disini dimana memilih proses makloonya karena makloon sendiri juga multi proses dari bisa dari benang bisa dari greige, bisa ada celup bisa tidak ada yang melewati printing juga". Foto: `t22_order_makloon.png`.
* **Permintaan pemilik:** (1) hasil akhir hanya barang jadi; (2) pemasok atau mitra baru bisa ditambah dari form ini, begitu juga di pembelian langsung, dengan jalan cepat ke pembuatan kontrak; (3) bahan hanya bahan (benang, greige, PFD, PFP), bukan barang jadi, dan mengikuti BOM; (4) BOM yang belum ada bisa dibuat dari sini; (5) prosesnya dipilih dengan jelas: mulai dari benang atau greige, dengan atau tanpa celup, dengan atau tanpa printing.
* Sekarang (dibaca di kode): kedua pemilih barang tidak disaring sama sekali; kesalahannya baru ditolak di langkah berikutnya karena tahapnya tidak cocok. Proses dipilih di langkah 2 "Rantai Proses", sesudah bahannya diisi, jadi urutannya terbalik. "Isi dari rute utama" hanya berguna bila rutenya sudah ada; di data contoh belum ada satu pun. Mitra, pemasok, dan kontrak tidak bisa dibuat dari form.
* Master Tahapan Proses sudah mengenal jalurnya: benang, tenun atau rajut, greige, PFD, celup, jadi; atau greige, PFP, printing, jadi. **Belum ada jalur kain yang dicelup lalu dicetak**; perlu ditanyakan.
* Barang bertahap benang dan greige di master sangat sedikit (data contoh: 2 benang, 2 greige, 2 PFD, 1 PFP dari 285), jadi sesudah disaring daftarnya hampir kosong. Form perlu jalan untuk menambah bahan baru dengan tahapnya.

## T-23. Buat Order Makloon, harga beli bahan
Kata pemilik: "lalu ini harga beli bahan jadi rancu". Yang terlihat: harganya diketik bebas tanpa asal; satuannya hanya "unit"; dan harga bahan, tarif jasa, serta biaya pokok hasil tidak dibedakan. Angka yang diketik itu langsung menjadi harga di PO bahannya (`makloon_order_service.py`), dan bila dikosongkan dikirim sebagai 0.
Usul: harga bahan tidak diketik di sini; diambil dari kontrak pemasok bahannya (T-20), dengan satuan yang jelas (per kg untuk benang, per yard untuk greige), dan kontraknya ditulis di sebelahnya. Belum ada kontrak: jalan cepat membuatnya. Bahan dari stok sendiri tidak punya harga beli. Di ringkasan, biayanya dirinci: bahan, tiap jasa, susut, lalu perkiraan biaya per yard hasil.

## T-24. Order makloon: kebutuhan bahan dihitung dari hasil
Kata pemilik: "selanjutnya harus ada konversi dari benang jadinya berapa misalkan saya input mau membuat 1000 yard butuh benang berapa atau butuh greige berapa dan itu ada rumusnya".
* Rumusnya SUDAH ada di server: berat = panjang (meter) x lebar x gramasi, lalu susut tiap proses, dan bisa dihitung mundur dari hasil ke bahan (`makloon_calc_service.estimate_output`, `product_route_service.plan_makloon`; juga layar Perkiraan Hasil Jadi). Tetapi hitungan mundurnya hanya jalan lewat "Isi dari rute utama", jadi tanpa rute petugas mengetik "Qty Bahan" sendiri.
* Usul: begitu jumlah hasil dan jalur prosesnya diisi, kebutuhan greige dan benang langsung tampil beserta langkah hitungnya, dan bisa dibulatkan ke roll atau bal. Susut diambil dari aturan susut per mitra dan proses; bila belum ada, diminta sekali lalu disimpan.
* Perlu ditanyakan: rumus yang dipakai tim, gramasi x lebar + susut, atau nomor benang dan konstruksi kain.

## T-25. Order makloon: jumlah hasil tanpa satuan
Kata pemilik: "selain itu hasil kok tidak ada satuanya ?". Kotak "Jumlah hasil" memang tidak menulis satuan apa pun, dan "Qty Bahan (unit)" serta "Rp/unit" memakai kata "unit". Semua isian jumlah dan harga wajib menulis satuannya dari barang yang dipilih, dan bisa diganti dengan konversi (yard, meter, kg, roll). Cari isian jumlah tanpa satuan di layar lain.

## T-26. Satuan bahan mengikuti master barangnya (keputusan)
Kata pemilik: "greige bisa jadi kg dimana hasilnya adalah yard untuk finished goodsnya tergantung master dari greigenya. benang juga satuan kg ke greige bisa jadi yard".
* **Keputusan pemilik:** satuan tiap tahap diambil dari master barangnya. Benang kg; greige kg atau yard; barang jadi yard. Konversinya antara berat dan panjang, jadi pertanyaan rumus di T-24 dianggap terjawab: lewat berat (gramasi x lebar, atau angka "yard per kg" barang), bukan nomor benang.
* Diuji langsung ke mesin hitung (`makloon_calc_service.estimate_output`; barang jadi 160 g/m2 x 1,48 m; susut celup 5%, tenun 3%, angka contoh). Untuk 1.000 yard jadi: greige bersatuan kg butuh 227,9 kg; greige bersatuan yard (150 g/m2 x 1,6 m) butuh 1.038,6 yard; benangnya sama, 235,0 kg. Mesin sudah mengikuti satuan master.
* **Celah:** greige bersatuan yard tanpa gramasi dan lebar tetap diberi angka, memakai 1 yard greige = 1 yard jadi dikurangi susut (1.052,6 yard pada contoh ini), hanya dengan peringatan; benangnya tidak bisa dihitung. Usul: gramasi dan lebar (atau yard per kg) wajib untuk greige bersatuan yard, diminta di tempat, tidak ditebak.

## T-27. Tiga tab yang bukan pekerjaan membeli di Pesanan Pembelian
Kata pemilik: "ketiga tab ini sepertinya tidak seharusnya ada di menu pembelian ini jadinya rancu". Yang ditandai: Kinerja Mitra Makloon, Klaim Selisih Makloon, Biaya Masuk. Foto: `t27_tab_pembelian.png`.
* Sebab: menu ini mencampur tiga jenis hal: membuat pesanan (PO, Kontrak, Order Makloon), menyelesaikan masalah sesudah barang datang (klaim), dan melihat nilai mitra atau membebankan biaya. Biaya Masuk dulu ada di Hutang lalu dipindah ke sini (MN-T1) karena dianggap pembebanan biaya, bukan hutang. Kinerja dan Klaim hanya ditaruh di dekat Order Makloon.
* **Usul tempat baru (belum disetujui):**
  1. Klaim Selisih Makloon ke Retur, digabung dengan tab Klaim Pemasok menjadi "Klaim Pemasok & Mitra", dengan saringan jenis. Klaim retur ke mitra makloon memang sudah ada di tab itu. Admin Gudang harus tetap bisa membukanya (sekarang punya tab klaim makloon, tetapi tidak punya tab Klaim Pemasok).
  2. Kinerja Mitra Makloon ke rincian mitranya, di Master Pembelian, Mitra Makloon; daftar mitra mendapat kolom nilai. Rekap semua mitra dibuka dari daftar itu. Finance dan MD yang sekarang melihat rekap ini tidak punya menu Master Pembelian, jadi jalannya harus disiapkan.
  3. Biaya Masuk ke Keuangan, Hutang, sebagai jenis tagihan, sejalan dengan A12 yang sudah disetujui (bayarnya dipindah ke Hutang). Membuatnya tetap bisa dari rincian PO atau penerimaan lewat tombol. Hub Hutang sudah 6 tab (batas), jadi berupa jenis di dalam Tagihan, bukan tab baru.
* Hasilnya Pesanan Pembelian tinggal tiga tab: PO, Kontrak Pembelian, Order Makloon.
* Alamat lama, tautan (LinkCard, notifikasi, Pusat Persetujuan), izin peran, dan panduan harus ikut diarahkan.
* Terlihat juga di foto: tab yang hanya dilewati kursor (Kontrak Pembelian) tampak seperti tab yang sedang dibuka; sama dengan T-17.

## T-28. Resep Makloon: kosong dan flat
Kata pemilik: "masih sama flat". Foto: `t28_resep_makloon.png`. Yang terlihat: satu kotak putih polos dengan tulisan di tengah, tanpa judul, tanpa kepala tabel, tanpa kotak cari; tombol "Resep produksi sendiri" melayang sendirian di atas latar; dua pertiga layar kosong.
* Sebab: `ProcessRecipesView.jsx` membuat kotak kosongnya sendiri (tidak memakai `EmptyState` atau tabel kosong) dan menyembunyikan bilah serta tabelnya selama belum ada resep. Tab sebelahnya, Biaya Masuk (T-27), saat kosong tetap menampilkan bilah, kepala tabel biru tua, dan baris samar. Dua layar bertetangga, dua gaya.
* Usul: satu bentuk kosong untuk semua daftar, mengikuti Biaya Masuk: bilah dan kepala tabel tetap ada, pesan dan tombol buat di tengah tabel. Tombol "Resep produksi sendiri" masuk ke bilah.
* Terkait T-22: "BOM" yang dimaksud pemilik untuk makloon sekarang terbagi di Resep Makloon (bahan dan hasil satu proses), Rute Produk (urutan prosesnya), dan Aturan Hasil Makloon (susut per mitra). Audit menilai ketiganya tidak menyalin data yang sama, tetapi orang tetap harus mengisi tiga tempat untuk satu barang. Usul: diisi dari satu tempat, yaitu dari form order makloon atau dari rincian barangnya.

## T-29. Aturan Hasil Makloon: pemilih artikel muncul di belakang form (kerusakan)
Kata pemilik: "ketika saaya klik artikel hasil malah muncul tabnya dibelakang, lalu apa bedanya dengan resep maklon". Foto: `t29_jendela_di_belakang.png`.
* **Diulang di salinan uji:** sama. Lapisan form 1002, lapisan pemilih 245, jadi pemilihnya tertutup form. Selama pemilih terbuka, form di depannya juga tidak bisa diklik.
* **Sebab:** ada dua pengatur lapisan yang berjalan bersamaan. `utils/lapisan.js` (23 Des, mulai dari 60) dan `utils/overlayStack.js` (lebih lama, mulai dari 1000, menimpa semua `.modal-overlay`). `BaseFabricPicker.jsx` memakai jendela bawaan pustaka dengan angka tetap 245, jadi selalu kalah dari form mana pun. Pola pintu ganda yang sama, kali ini di tampilan.
* **Tempat lain yang memakai pemilih itu di dalam form:** Tambah atau ubah produk (`FamilyForm`), permintaan sample R&D (`SampleSpecFields`), dan spesifikasi R&D (`SpecFormModal`).
* **Pembetulan:** satu pengatur lapisan saja, dan pemilih ini memakai jendela bersama. Pemeriksa: buka setiap pemilih dari dalam form dan pastikan ada di atas.
* Pemilih ini juga salah nama: di isian "Artikel hasil" judulnya "Pilih kain dasar", dan nilai kosongnya "Tidak ada" padahal artinya "semua artikel".

### Beda Resep Makloon dan Aturan Hasil Makloon
* Resep: bahan apa menjadi barang apa lewat proses apa, mitra yang biasa, ongkosnya, DAN susut serta barang sisanya.
* Aturan Hasil: susut dan barang sisa per tahap, artikel, dan mitra, dengan tanggal berlaku.
* **Tumpang tindihnya nyata.** Persen susut bisa diisi di lima tempat: langkah di order, kontrak, aturan hasil, resep, dan susut standar PT. Urutan pemenang bawaan: langkah, kontrak khusus artikel, aturan mitra+artikel, kontrak mitra, aturan mitra, aturan artikel, aturan tahap, resep, susut standar (`makloon_order_service.SUMBER_HASIL`). Di data contoh, tenun di mitra yang sama tertulis 3% di resep dan 2% di aturan; yang dipakai 2%.
* Isian "hasil per bahan" di resep tidak pernah dipakai order (`resolve_shrink_yield`: resep "tidak pernah yield"), tetapi tetap diminta.
* Koreksi audit: L9 butir B04 menilai keduanya "tidak menyalin". Itu keliru untuk susut dan barang sisa.
* **Usul:** Resep Makloon dan Rute Produk menjadi satu "BOM Makloon" per barang (bahan, urutan proses, mitra). Susut dan barang sisa hanya ditulis di satu tempat; angka khusus mitra ditulis di kontraknya. Menu Aturan Hasil Makloon ditutup sesudah isinya dipindahkan.

## T-30. Grade tidak diminta sebelum barang datang (keputusan)
Kata pemilik: "rnd tidak perlu ada grade, definisi grade adalah barang yang dibeli hasilnya bagaimana. tetap mengharapkan a, grading itu ketika barangnya datang buat kita request grade apa". Foto: `t30_sample_grade.png` (Buat sample R&D: grade wajib dipilih, "Pilih seluruh atribut varian", tombol simpan mati).
* **Keputusan pemilik:** grade adalah hasil pemeriksaan barang yang datang, bukan permintaan. Semua yang dibuat sebelum barang datang selalu mengharapkan A dan tidak menampilkan isian grade.
* **Menggantikan D-19** (25 Jul 2026: "Tidak ada grade default saat PO, user WAJIB memilih grade per item"). Server menolak PO tanpa grade di jalur manusia, jadi aturannya harus diubah di sana, bukan hanya disembunyikan di layar.
* **Isian grade lain sebelum barang datang (dibaca di kode):** form PO (`POCreateForm.jsx`, wajib), Barang Pemasok (`SupplierItemFormModal.jsx`, "grade yang dijanjikan"), spesifikasi R&D (`SpecFormModal.jsx`), sample R&D (`SpecVariantFields.jsx`), dan form produk (`ProductMasterForm.jsx`).
* Barang BS dan grade lain tetap lahir sebagai varian saat hasil pemeriksaan menetapkannya (P-13), bukan dibuat di depan.
* Perbandingan "dipesan A, datang B" tetap ada; dasarnya selalu A.
* Di foto juga: peringatan "Semua kombinasi induk ini sudah menjadi SKU" menyuruh ke "Master Katalog", nama menu yang tidak ada lagi; sekarang Produk & Varian.

## Contoh rancangan putaran 1
Tiga layar (T-08, T-11 s.d. T-15, T-18 s.d. T-21) sudah bisa dicoba: https://claude.ai/artifact/3dk1T8GNDr6JRPE2TzKZEE. Menunggu penilaian pemilik. Yang belum diputuskan: artikel yang pernah dibeli tetapi tanpa kontrak yang berlaku, ditolak atau boleh dengan harga terakhir (di contoh masih boleh).

## T-31. Buat sample: warna baru buntu (kerusakan alur)
Kata pemilik: "saya klik warna baru namun tidak bisa dan button ini tidak ada respon apapun. harusnya bisa dipilih warna baru lalu pilih warna berdasarkan pantone atau kode (dimana belum final nanti finalnya ketika acc hasil)". Foto: `t31_warna_baru.png`.
* **Tombolnya memang tidak berefek:** "Warna baru dari labdip" hanya membuka kotak yang sudah terbuka (`setShowLabdip(true)`), jadi klik kedua tidak mengubah apa pun (`SpecVariantFields.jsx`).
* **Alurnya berputar:** warna baru hanya boleh dari labdip yang sudah disetujui, padahal form ini justru dipakai untuk memulai labdipnya.
* **Isian warna baru sebenarnya sudah ada** (`ColorTargetsEditor.jsx`: nama, warna, kode Pantone, atau dari Pustaka; sampai 10 warna sekaligus), tetapi baru muncul di bagian bawah sesudah "Labdip" dicentang. Jadi warna ditanyakan di dua tempat yang tidak saling tahu.
* Server sudah mendukung yang diminta pemilik: warna sample bersifat sementara, dan saat labdip disetujui baru menjadi warna di Pustaka Warna (`rnd_flow_service.color_from_labdip`).
* **Keputusan pemilik:** di Buat sample orang memilih "Warna baru", lalu menentukannya lewat Pantone atau kode. Statusnya sementara; final saat hasilnya di-ACC.
* **Usul:** satu isian warna saja, di bawah artikel: pilih warna yang ada, atau "Warna baru" (nama, kode Pantone, kode warna, atau foto contoh), bertanda "sementara". Saat ACC: nama dan nomor warna final ditetapkan, lalu varian lahir. Kotak kuning dan isian grade dihapus (T-30).
* Aplikasi tidak punya daftar warna Pantone; kodenya diketik dan contoh warnanya dipilih sendiri. Daftar resmi Pantone berlisensi.
* Pesan bertentangan di layar yang sama: "Pilih seluruh atribut varian" (merah) dan "Boleh dipilih nanti".

## T-32. R&D untuk artikel yang belum ada
Kata pemilik: "lalu bisa rnd yang dilakukan yang belum ada artikelnya, artikel baru".
* Sekarang (dibaca di kode): permintaan sample boleh disimpan tanpa memilih artikel, tetapi form tidak menawarkan "Artikel baru". Saat hasilnya di-ACC, server menolak (`INDUK_WAJIB`): artikelnya harus dibuat dulu di Produk & Harga, lalu dipilih di spesifikasinya.
* Membuat artikel butuh pemasok karena kodenya memuat kode pemasok, padahal pemasok baru diketahui sesudah pemenang sample dipilih. Jadi artikel memang tidak bisa dibuat dengan benar di awal.
* **Permintaan pemilik:** R&D bisa dimulai untuk artikel yang belum ada.
* **Usul:** di Buat sample ada pilihan "Artikel yang ada" atau "Artikel baru". Artikel baru cukup diisi nama sementara, kategori, jenis kain, gramasi, lebar, dan susunannya; belum punya kode. Saat ACC, pemenangnya menentukan pemasok, lalu artikel, kode, dan warna pertamanya dibuat sekaligus lewat pintu pembuat artikel yang sudah ada (bukan pintu baru). Sample yang gagal tidak meninggalkan artikel kosong di katalog.
* Urutan yang sudah berlaku tetap: handfeel dulu, lalu labdip; keduanya boleh dalam satu permintaan.
* Harus dicek saat dikerjakan: nama artikel kembar dengan yang sudah ada, dan satu permintaan dengan beberapa warna tidak boleh melahirkan beberapa artikel.

## T-33. Sample R&D, tampilan Galeri: flat
Kata pemilik: "masih flat". Foto: `t33_galeri_rnd.png`. Yang terlihat: di bawah bilah cari tidak ada kartu sama sekali. Tombol "Saring hasil & bukti", hitungan, dan kalimat kosongnya menempel di latar; tab Papan, Daftar, Galeri juga melayang di latar.
* Sebab: `SampleGalleryPanel.jsx` tidak dibungkus kartu. Tampilan Daftar di layar yang sama memakai tabel bersama, jadi punya kartu dan kepala biru; Galeri dibuat terpisah dan tidak ikut.
* Isinya juga dobel: jumlahnya ditulis dua kali ("0 permintaan" dan "0 dari 0 sample"), dan saringannya terbagi di dua baris (lima di bilah, empat lagi di balik tombol).
* Usul: satu kartu berisi bilah (pilihan Papan, Daftar, Galeri di dalamnya; satu tombol Saringan; satu hitungan) dan isinya. Bentuk kosongnya sama dengan layar lain (T-28), dengan tombol Buat permintaan.

## T-34. Uji Ulang, tampilan Galeri: tidak jelas gunanya
Kata pemilik: "apa maksudnya galeri uji ulang ?". Foto: `t34_uji_ulang.png`.
* Uji ulang = memeriksa lagi barang yang sudah dijual, ke pemasok yang berkontrak atau pernah menerima PO. Tidak membuat barang baru; hasil gagal menunggu keputusan penanggung jawab dan tidak menghentikan penjualan.
* Galeri = sample yang sama, ditampilkan sebagai kartu berfoto bukti hasilnya.
* Uji Ulang memakai layar Sample R&D yang sama (`RndSamplesView` dengan tujuan `revalidation`), jadi tiga tampilannya ikut terbawa tanpa ditimbang gunanya.
* Kesalahan isi: di Galeri, saringan tujuan bawaannya "Semua tujuan" (`galleryPurpose` = `all`), jadi Galeri di Uji Ulang menampilkan sample produk baru juga; isinya sama dengan Galeri di Sample R&D. Kalimat kosongnya pun memakai kalimat sample baru.
* Usul: Uji Ulang cukup Daftar (barang, pemasok, alasan uji, hasil, keputusan); fotonya dilihat di rincian. Galeri hanya di Sample R&D.

## T-35. Laporan R&D: tombol KPI Desainer salah tempat
Kata pemilik: "di rnd kenapa ada KPI designer ?". Foto: `t35_kpi_desainer.png`.
* Sebab: sisa susunan lama. Dulu desain bagian dari R&D dan laporan ini memuat tabel "Desainer Teratas". Desain lalu mendapat menu sendiri (Desainer, KPI Desainer); tabelnya dihapus dan diganti tombol pintas ke sana (`RndReportsView.jsx`), padahal cukup dihapus.
* Usul: tombolnya dihapus. KPI Desainer tetap di menu Desainer. "Atur target hari" tetap, karena mengatur batas hari ronde R&D, tetapi masuk ke bilah tabelnya supaya tidak melayang.
* Pola: tombol pintas di kepala halaman yang membawa ke menu lain (juga "Resep produksi sendiri", T-28). Semua tombol sejenis diperiksa dengan satu pertanyaan: apakah orang di layar ini memang butuh ke sana untuk menyelesaikan pekerjaannya.

## T-36. Harga pokok diisi dari layar gudang
Kata pemilik: "harga bukan di tentukan orang gudang dan ini perpt yang gudang hanya stok saja". Foto: `t36_harga_pokok_gudang.png` (Operasi Gudang, Stok, "485 roll belum punya harga pokok", Lengkapi).
* **Keputusan pemilik:** harga pokok bukan urusan gudang, ditetapkan per PT; gudang hanya mengurus stok.
* Sekarang (dibaca di kode, `OpeningCostAlert.jsx`, `inventory.py` `rolls-without-cost` dan `opening-cost`):
  * Peran gudang bawaan tidak bisa menyimpannya, dan pengingatnya disembunyikan dari petugas yang dibatasi ke gudangnya. Tetapi tempatnya tetap di menu gudang.
  * Yang bisa menyimpan hanya pemegang izin membuat produk (bawaan: Admin dan MD). **Finance tidak bisa**, padahal pesan di aplikasi menyuruh Finance melengkapinya.
  * Daftarnya memuat roll semua PT yang boleh dilihat orang itu, bukan PT yang sedang dibuka, dan PT-nya tidak ditulis. Di foto: Sukacita stoknya 0, tetapi 485 roll tampil.
  * Diisi satu per satu per roll, dan server hanya mengirim 50 roll pertama. 485 roll = 485 kali isi dan simpan.
* **Usul:** pindah ke Keuangan, per PT. Dikelompokkan per artikel dan warna, satu harga untuk semua roll-nya, disimpan sekaligus. Harga usulan diambil dari kontrak atau PO terakhir. Izin tersendiri untuk mengisi harga pokok (bawaan Finance dan Admin). Pengingat di layar gudang dihapus.
* Isian harga lain di layar gudang: HPP per satuan di Barang Masuk Manual (tampil bagi pemegang izin harga pokok) ikut dihapus dari sana. Ongkos perbaikan, ongkir, dan biaya kendaraan adalah uang jasa yang memang terjadi di lapangan; dibiarkan kecuali pemilik memutuskan lain.

## T-37. Perkiraan Hasil Jadi: tampak belum selesai
Kata pemilik: "ini seperti belum selesai". Foto: `t37_perkiraan_hasil.png`. Yang terlihat: dua isian melayang di latar, tanpa kartu, dan sisa layar kosong sampai satu artikel dipilih.
* Hitungannya sudah ada (permintaan pemilik 29 Nov, N12-01: "punya benang atau greige A, jadi berapa A"), dari stok, kain di mitra, dan PO bahan yang belum datang. Yang belum selesai adalah layarnya.
* Tidak akan memberi angka selama artikelnya belum punya BOM atau rute (`makloon_perkiraan_service.py`); di data contoh belum ada satu pun. Orang memilih artikel lalu hanya mendapat kalimat penolakan.
* Pada arah "Dari bahan", pemilih bahannya juga tidak disaring: barang jadi ikut muncul (sama dengan T-22).
* **Usul:** begitu dibuka langsung berisi daftar semua artikel ber-BOM dengan jumlah yang masih bisa dibuat dan bahan yang kurang; klik untuk rinciannya. Artikel tanpa BOM ditampilkan terpisah dengan tombol membuatnya. Pindah dari Gudang ke Pembelian, Pengadaan, di sebelah Saran Beli, karena yang memakainya bagian pembelian dan MD. Hitungan yang sama tampil di form order makloon (T-24).
* Nama tab di menu ini memakai istilah dalam: "ATP", "Multi-Bucket", "Silsilah". Diganti kata sehari-hari saat menu gudang dirapikan.

## T-38. Barang BS: bagian atasnya tidak rapi
Kata pemilik: "tidak rapih". Foto: `t38_barang_bs.png`. Yang terlihat: enam baris bertumpuk di latar sebelum tabel (pilihan Stok BS/Penghapusan, keterangan PT, tombol, kotak cari, saringan bentuk, saringan keadaan), semuanya rata kiri dan sisi kanannya kosong; tabelnya baru mulai di tengah layar. Kalimat kosongnya tertimpa garis baris tabel.
* Sebab: `BarangBsView.jsx` dan `BsStokList.jsx` menyusun bagian atasnya sendiri, tidak memakai bilah bersama (`ListToolbar`) seperti Biaya Masuk atau Laporan R&D.
* "Angka untuk Sukacita Textile" mengulang PT yang sudah tertulis di kanan atas. Komponen itu (`EntityScopeBanner`) dipakai di 35 berkas.
* Usul: satu bilah menempel di tabel: kotak cari, satu saringan Bentuk, satu saringan Keadaan, jumlah barang, lalu tombol Turunkan ke BS dan Terima karung di kanan. Stok BS dan Penghapusan menjadi tab dalam. Keterangan PT hanya tampil bila datanya mencakup lebih dari satu PT.
* Layar lain yang menaruh deretan saringan lepas di atas tabel tanpa bilah bersama (9, dari pencarian kode, belum dilihat satu per satu): `inventory/bs/BsStokList.jsx`, `tanya/TanyaActions.jsx`, `sales/ReturnRollsPanel.jsx`, `purchasing/Supplier360Panel.jsx`, `purchasing/Makloon360Panel.jsx`, `pdf/PdfEditorTabs.jsx`, `inventory/bs/BsPenghapusanView.jsx`, `hr/MyPayslipCard.jsx`, `crm/rincian/DaftarBagian.jsx`.

## T-39. BOM Produksi In-House: apa bedanya dengan makloon
Kata pemilik: "ini apa bedanya dengan di makloon ?". Foto: `t39_bom_inhouse.png`.
* Beda artinya: in-house = PT mengerjakan sendiri (perintah kerja, bahan dari gudang sendiri, biaya overhead; `mfg_boms`, `mfg_work_orders`). Makloon = dikerjakan mitra (SPK, surat jalan, ongkos jasa, tagihan).
* Bahan dan hasilnya sama-sama "BOM", tetapi dicatat terpisah: `mfg_boms` untuk in-house, `process_recipes` untuk makloon. Keputusan K-65 ("BOM produksi in-house disatukan ke rute") baru jalan sebagian: rute bisa menunjuk BOM in-house, tetapi BOM-nya tetap dibuat di menu ini.
* Judul menu juga tidak cocok dengan isinya: namanya BOM, yang pertama terbuka Perintah kerja; letaknya di Gudang; ada tautan "Resep makloon" ke menu lain (pola T-35).
* **Usul:** satu BOM per barang (T-29), dan tiap langkahnya memilih dikerjakan mitra atau dikerjakan sendiri. Menu ini tinggal Perintah kerja, bernama "Produksi Sendiri". Bila tidak ada PT yang memproduksi sendiri, menunya disembunyikan lewat pengaturan, bukan dihapus.
* **Perlu dijawab pemilik:** apakah ada PT yang memproduksi sendiri.

## T-40. Lokasi Rak, tab Susunan gudang: tampilan buruk
Kata pemilik: "uinya masih buruk". Foto: `t40_susunan_gudang.png`. Yang terlihat: semua bagian gudang berupa kotak isian yang menjorok tidak lurus, tombolnya jauh di ujung kanan, "Aturan isi" diulang di tiap baris, tidak tampak mana yang terisi; pemilih gudang melayang di kanan atas; tujuh tab dalam.
* Sebab: layar ini selalu dalam keadaan mengubah (`StructureEditor.jsx`), padahal sehari-hari orang hanya mau melihat susunan dan isinya. Susunannya digambar sebagai deretan isian, bukan sebagai gudang.
* Zona, lemari, rak, dan bin ditambah dan dinamai satu per satu; tidak ada cara membuat banyak sekaligus. Di data contoh satu gudang punya 285 bin, jadi 285 kali tambah dan ketik.
* Istilahnya campur: "Lemari" berisi "Rack A1", "Rak" berisi "Tingkat 1", "Zone A", dan "bin".
* **Usul:** kiri daftar zona dan lemari; kanan gambar lemari yang dipilih, baris = tingkat, kolom = bin, warnanya menurut isi (kosong, terisi, penuh). Klik bin untuk melihat roll di dalamnya. Mengubah susunan lewat tombol "Ubah susunan", dengan "Buat banyak sekaligus" (misalnya 1 lemari, 4 tingkat, 6 bin; kodenya terisi sendiri) dan kapasitas untuk banyak bin sekali isi. Aturan isi cukup di zona, diikuti bagian di bawahnya, dan hanya ditandai bila berbeda.
* Cetak label rak dari layar yang sama (GD-113). Tab "Antrean potong" keluar dari sini ke menu Cutting (A29 dan K06, sudah disetujui); "Stok per alamat" dan "Isi bin" menyatu dengan gambar lemarinya.

## T-41. Gudang tidak per PT (keputusan konsep)
Kata pemilik: "ini konsep gudang kan tidak per entitas, contoh rancamalang gudang woven itu bisa saja ada barang sukacita, cst dan kanda". Foto: `t41_stok_per_alamat.png` (Lokasi Rak, Stok per alamat: PT aktif Sukacita, saringan "Cipta Sandang", gudang "Gudang Utama Sukacita").
* **Keputusan pemilik:** gudang adalah tempat, bukan milik satu PT. Satu gudang bisa berisi barang beberapa PT.
* Datanya sudah begitu: tiap roll mencatat gudangnya dan PT pemiliknya; gudang Rancamalang melayani semua PT dan di data contoh berisi roll tiga PT. Orang gudang (peran gudang) juga sudah melihat semua PT di gudangnya (aturan nomor 21, G3-A).
* **Yang salah:** untuk Admin dan Manajer, menu Gudang & Logistik ikut PT yang dipilih di kanan atas. Dari 12 layar yang diperiksa di kode, 8 menerima PT itu. Akibatnya gudang tampak kosong (Sukacita 0) padahal berisi barang PT lain, dan dua orang melihat isi gudang yang sama dengan angka berbeda.
* **Usul:** di menu Gudang & Logistik lingkupnya gudang, untuk semua orang. Bilah kanan atas menampilkan gudang (misalnya "Rancamalang, Gudang Woven"), isinya barang semua PT, dan PT pemilik menjadi kolom serta saringan dengan bawaan "Semua PT". Menu Keuangan, Pembelian, dan Penjualan tetap per PT.
* Tetap wajib menyebut PT saat barang baru dicatat (Barang Masuk Manual, stok awal), karena pemiliknya harus jelas.
* Hak lihat tetap berlaku: orang yang hanya boleh melihat satu PT tidak menjadi bisa melihat PT lain lewat menu gudang, kecuali pemegang peran gudang seperti sekarang.
* **Perlu dijawab pemilik:** "Gudang Utama Sukacita", "Gudang Utama Cipta Sandang", dan "Gudang Utama Kanda Fabric" gudang sungguhan atau hanya bawaan saat PT dibuat. Sekarang ketiganya khusus satu PT dan terpilih lebih dulu di form (misalnya order makloon, foto T-22).

## T-42. Aturan tab belum konsisten
Kata pemilik: "aturan tab juga sepertinya belum konsisten". Foto: `t42a_tab_pengiriman.png` (Pengiriman: tab melayang di latar), `t42b_tab_stok.png` (Stok & ATP: tab menempel di bilah putih).
* Sebab: ada dua bentuk tab resmi, ditentukan cara layarnya dibuat, bukan gunanya. Menu yang terdiri dari beberapa layar memakai tab di bilah putih (38 menu). Layar yang punya bagian di dalamnya memakai tab garis di latar (`PageTabs`, 57 berkas). Bagi pengguna keduanya sama: pindah isi halaman.
* Ada bentuk ketiga: pil bulat dipakai sebagai tab (Barang BS, Kas Kecil, Pustaka Warna, Operasi Gudang, rincian mitra makloon).
* Letaknya juga berbeda: di Pengiriman tab di atas kartu angka; di Sample R&D, Produksi, dan Lokasi Rak di bawahnya.
* **Usul satu aturan:** (1) pindah isi halaman = tab di bilah putih paling atas, bentuk dan letaknya selalu sama, entah layarnya satu atau banyak; (2) bila sudah ada tab itu dan masih perlu pembagian lagi, tab kedua menempel di kepala kartu isinya, tidak pernah melayang; (3) saringan bukan tab dan selalu di bilah tabel; (4) pil bulat tidak dipakai sebagai tab; (5) kartu angka selalu di bawah tab. Paling banyak dua tingkat dan tujuh tab.
* Pemeriksa otomatis ikut diubah supaya layar baru tidak bisa membuat bentuk lain.

## T-43. "Ada di PT lain" menulis 0 padahal ada (kerusakan)
Terlihat di foto `t42b_tab_stok.png`, bukan keluhan pemilik: CERUTY 15 A Sukacita 0, semua PT 108, tetapi "Ada di PT lain" 0 dan kolom "PT lain" kosong.
* Sebab: `fulfillment_service.py` (`has_intercompany_opportunity`) baru menyala bila lebih dari satu PT punya stok. Kalau yang punya hanya satu PT lain dan PT yang dibuka kosong, tandanya mati, padahal itulah saat paling dibutuhkan. Saringan "Ada di PT lain" memakai aturan yang sama (`papan_stok.py`).
* Pembetulan kecil: menyala bila stok tersedia di PT lain lebih dari nol. Tidak mengubah stok.

## Putaran lihat tampilan ditutup sementara (28 Des 2026)
Kata pemilik: "ya saya cukup sampai sini dulu, mungkin masih banyak. jadi kenapa masih terjadi masalah ui ini ? lalu keputusan apa yang perlu saya jawab". Dibaca sebagai izin memulai perbaikan dari sumbernya di cabang kerja (pertanyaan sebelumnya: "Boleh saya mulai di cabang kerja?"), tidak termasuk masuk ke versi yang dipasang.
* Dikerjakan sekarang: nomor 1 sampai 4 di `POLA_TAMPILAN_KOSONG.md`, layar masuk, pengatur lapisan jendela (T-29), tombol buntu (T-31, yang kecil), tanda stok PT lain (T-43).
* Menunggu jawaban: 23 pertanyaan `docs/audit/pintu-2026-12-27/hasil/B/pertanyaan_tampilan.json` (U01 sampai U23) dan C30 sampai C43, semuanya di halaman audit bagian Pertanyaan.
* Contoh rancangan order makloon (T-22 sampai T-28): https://claude.ai/artifact/LQqFrvB4tbE5cAVj4cdr7B. Hitungan bahan dan ongkosnya dibandingkan dengan mesin server pada 20 rangkaian, sama. Yang belum ada di server: satu order beberapa warna, lebih dari satu jenis benang, dan kiriman pemasok langsung ke mitra.
* Contoh rancangan Buat sample dan Putuskan hasil (T-30 sampai T-32): https://claude.ai/artifact/BeES6bvCDbYSViaG6KpPvv. Yang berbeda dari server sekarang: labdip warna baru di artikel yang ada tidak meminta handfeel lagi; nama warna boleh kosong sampai ACC; nomor warna bisa diubah saat ACC; satu keputusan untuk semua warna; memilih warna yang sudah ada dicatat sebagai uji ulang.
