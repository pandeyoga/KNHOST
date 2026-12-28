# Kartu pekerjaan: penjualan mengenal versi warna

> Paket VP-3 dari `docs/gelombang-besar/SPEK_VARIAN_PEMASOK.md` §2 dan §4.2 (keputusan pemilik 28 Des 2026: pemasok berbeda = varian berbeda; sales melihat satu warna dengan
> "2 versi warna"; satu pesanan tidak mencampur versi kecuali tokonya setuju, dan persetujuannya tercatat). Sakelar `katalog.pemasok_kedua` tetap terkunci.

## 1. Pekerjaannya
id: `versi_warna.setujui` dan `versi_warna.cabut`
Kejadian usahanya: toko memesan satu warna yang di gudang datang dari dua pemasok, dan sales tahu berapa tiap versinya, versi mana yang dipakai, dan apa kata toko bila harus dicampur.

## 2. Sudah ada?
Perintah yang dijalankan: `python scripts/guardrails/verify_pintu_pekerjaan.py --cari versi` dan `--cari campur`
Yang ditemukan dan mengapa bukan pekerjaan yang sama: `cadangan_roll.setujui` (toko setuju lot berbeda, G1-D) mirip bentuknya, tetapi dihitung per barang; dua versi adalah dua barang, jadi aturan lot tidak
pernah melihatnya. Cara bertanya, nama penyetuju, dan komponen pilihannya dipakai bersama (`alokasi_pesanan.periksa_penyetuju`, `pos/PilihanLot.jsx`). Pengelompokan sewarna memakai `kelompok_jual` dari VP-1.

## 3. Pintu resminya
Fungsi di server: `services/versi_warna.py` (`gerbang`, `periksa_perubahan`, `tawarkan`, `cabut`, `pastikan_kirim`). Barang dan stoknya tetap berubah lewat pintu lama: `routers/sales_orders.create_order` dan
`permintaan_perubahan_service.ajukan`.
Layar yang mengisi formulirnya: checkout (komputer dan HP), detail pesanan (`orders/OrderVersiWarna.jsx`, dipakai komputer dan HP), Ubah pesanan, dan antrean HP bila pesanannya ditolak saat terkirim.

## 4. Siapa lagi yang memanggil
Semua pembaca dan penulis pesanan yang diperiksa:

| Tempat | Hasil |
|---|---|
| Pesanan baru (komputer, HP, kiriman HP tanpa sinyal, Jual BS, sample, pesanan khusus, pengganti retur) | satu pintu `create_order`, bertanya sebelum harga dihitung dan sebelum roll dipegang, dan sekali lagi sesudah roll dipegang. BS dan sample tidak ditanya. Pengganti retur memakai versi yang diretur beserta persetujuan pesanan asalnya. Pesanan khusus yang memuat dua versi ditahan sampai sales mencatat kata tokonya |
| Alokasi roll, isi Pending otomatis, Keputusan pemenuhan, titip dari PT lain, Ganti Roll, roll ditolak, lepas cadangan, ganti kota | semuanya per barang, jadi versi lain tidak pernah terpilih. Pending "tunggu satu versi" memakai penanda `versi_wait` |
| Ubah pesanan, putusan Admin Sales, persetujuan manajer | dinilai dari isi akhir pesanan dibanding awalnya, bukan dari nama tombolnya: ganti, hapus lalu tambah, dua kali ubah, atau lewat warna lain sama-sama minta nama orang toko. Pindah versi yang harganya sama tidak dihitung perubahan nilai |
| Harga PT, harga khusus toko, persetujuan harga | dibaca per warna: versi tanpa isian sendiri memakai harga versi lain warnanya (`pricelist_service`, `customer_price_service`, `price_approval_service`, `harga_pesanan`); layar harga menulis "ikut versi 1" |
| Pindai ambil gudang (`outbound_picking`, `wms.advance_task`) | roll versi yang ditahan ditolak saat dipindai, bukan baru di surat jalan |
| Retur, tukar barang, koreksi roll, turun mutu | per barang; saudara mutu sudah satu pemasok sejak VP-1. Tidak diubah |
| Tugas ambil dan daftarnya (komputer dan HP), kartu Kiriman dan Pecah kiriman, daftar barang keluar, surat jalan | menyebut versinya dan kata toko; versi yang ditahan ditolak di `roll_ditolak_pesanan.periksa_kirim` dan `shipment_service._kirim` |
| Cetakan: konfirmasi pesanan, penawaran, faktur komersial, surat pengambilan, rekap, surat jalan | "(versi 1)" hanya bila pesanannya tercampur, dan persetujuannya di catatan. Faktur Pajak tidak diubah |
| Katalog kasir dan HP, sorotan, terlaris, rekomendasi, "Sering dibeli", barang pelengkap, barang pengganti, pemilih barang | satu kartu per warna; yang menambah tanpa memilih versi ditentukan server |
| E-katalog, katalog sample | satu warna; e-katalog tidak menyebut versi, katalog sample memotong satu versi |
| Barang keluar manual ke pelanggan | diingatkan di layarnya, tidak ditolak: dokumen itu tidak punya pesanan |
| Lonceng | sales dikabari sekali sehari bila versi lain datang untuk pesanan yang menunggu |
| Tanya KN, impor, tugas otomatis, alat pindai | tidak ada yang membuat atau mengubah barang pesanan. Alat pindai menolak roll barang lain sejak dulu |

## 5. Yang ikut berubah
Pesanan: `versi_approvals` (siapa di toko, siapa yang mencatat, kapan, dicabut), `items[].versi_warna`, `backorders[].versi_wait`. Hanya terisi untuk warna yang benar-benar punya dua versi.
Stok: ikut lewat pencadangan yang ada. Uang dan jurnal: tidak ada yang baru; harga tiap baris harga barangnya. Kabar, tugas gudang, dan cetakan: bagian 4.
Selama satu artikel hanya punya satu pemasok, layar sales tidak berubah: 1.028 jawaban server (admin, sales CST, sales KSC) dan satu alur pesanan dibandingkan sebelum dan sesudah, sama kecuali jam. Satu
isian baru di daftar ambil gudang (`tugas.product_id`) tidak ditampilkan.

## 6. Cara membatalkannya
Lewat: tombol "Toko batal setuju" di detail pesanan (`versi_warna.cabut`), selama belum dikirim. Pesanannya sendiri dibatalkan lewat pintu biasa.
Yang dikembalikan: baris versi yang dilepas dan rollnya; jumlahnya pindah ke versi yang dipertahankan dan menunggu versi itu. Barangnya sudah disiapkan gudang: versi itu ditahan di surat jalan, layar menyebut
urutannya (kirim versi yang satu, Tutup sisa, pesanan baru untuk sisanya); urutan itu dijalani lewat API sebagai sales, gudang, dan penyetujunya sampai rollnya bebas lagi. Kedua versi sudah dikirim: ditolak, diarahkan ke retur.

## 7. Cara lama yang ditutup di perubahan yang sama
Kartu yang menjumlah stok dua pemasok lalu memecahnya diam-diam di keranjang (`utils/variants.js`, `hooks/useAppActions.js`): untuk pemasok berbeda tidak terjadi lagi. Pemecahan mutu yang disembunyikan di
dalam satu versi tetap seperti sebelumnya.

## 8. Angka yang terpengaruh
Tidak ada nama angka baru. Jumlah tiap versi = `alokasi_pesanan.stok_layak`, sama dengan "Tersedia" di kartu stok sales. Angka di kepala kartu katalog tetap angka seluruh artikel.

## 9. Jalur tidak lancar
Dibatalkan: pesanan batal melepas versinya lewat pintu biasa. Ditolak: tekanan kedua dan ketiga, dan dua orang, menjawab hal yang sama (`test_campur_tanpa_persetujuan_ditolak_setiap_kali`).
Baru sebagian: sesudah satu versi dikirim, versi lain hanya lewat pesanan baru; layarnya mengatakannya. Diubah belakangan: menambah versi lewat Ubah pesanan bertanya lagi; setuju diganti bukan setuju dicampur.
Dua orang bersamaan: dua sales, versi 1 hampir habis, jeda -250 sampai +250 ms: satu mendapatkannya, yang lain ditanya lagi, tidak ada Pending diam-diam (`tests/test_bp_VP3_versi_serentak.py`, MongoDB asli).
Persetujuan dicabut berpapasan dengan pesanan dilepas, barang diambil, dan barang dikirim: tidak ada surat jalan versi yang dilepas sesudah dicabut.
Roll yang ditunjuk diambil orang lain: pesan aslinya ("Roll … sudah tidak tersedia") tampil bersama yang harus dilakukan; jawaban versi apa pun tidak mengulang pertanyaan yang sama. Di antrean HP, yang tidak punya keranjang, jawabannya "Pakai roll lain, jumlahnya sama". Stok tidak
cukup untuk campur: sisanya Pending, seperti yang dijanjikan. "Bagi kiriman" yang kalah cepat ditanya lagi dan menyebut versi yang masih ada. Toko setuju lagi sesudah batal: permintaan penyatuan yang menunggu
manajer ditutup, dan yang terlanjur dibuka manajer ditolak saat diputus. Keempatnya diuji dua orang bersamaan pada jeda yang sama.
Mati di tengah: `scripts/uji_mati/versi_warna.py buat|bagi|roll|tawar|akal|cabut|lagi`, server dimatikan sebelum tiap tulisan, dan `versi_warna_utuh.py retur mati` di 12 titik: semuanya utuh.
`versi_warna_utuh.py titip mati` semula merah di 6 dari 12 titik: transaksi antar-PT kembar, cacat lama yang mengenai semua barang. Dibetulkan di `docs/kartu/PEMENUHAN-1.md`; kini 12 titik utuh.
Sampai selesai lewat API: `versi_warna_utuh.py retur` (pesanan campur dikirim, diretur, ditukar, penggantinya dikirim dengan versi dan penyetuju yang sama) dan `titip` (versi 1 yang kurang diambil dari PT lain,
pindah milik, lalu berangkat; versi 2 yang stoknya banyak tidak terpakai). Sakelar dimatikan sesudah versi kedua ada: barangnya tetap dua
versi, jadi tetap ditanya; yang berhenti hanya penambahan pemasok baru. Data lama: pesanan tanpa versi tidak disentuh. Bulan sudah ditutup: tidak ada jurnal.
Tanpa izin: yang tidak boleh mengubah pesanan tidak ditawari "toko sudah setuju" dan ditolak 403. Isi terbaca lewat pintu samping: nama pemasok dan mutu dicari di 964 jawaban, cetakan, dan kabar untuk sales;
kalimat versi memakai nama warnanya saja (`field_visibility.nama_warna`), dan akhiran "(versi 1)" tidak menggagalkan penyaringan nama di layar maupun di berkas.

## 10. Yang belum pasti
Keputusan yang diambil dan bisa diubah pemilik:
1. **Versi yang disarankan**: yang terakhir dikirim ke toko itu (sample ikut dihitung, surat jalan batal tidak); tidak ada atau tidak cukup: yang cukup sendirian dengan stok tertua. Sales boleh memilih yang lain.
2. **Versi lain yang cukup sendirian ditawarkan sebagai pilihan pertama** ("Pakai versi 2 saja"), di atas tiga pilihan yang diminta. Tidak perlu persetujuan toko, karena pesanannya tetap satu versi.
3. **Setuju diganti tidak berarti setuju dicampur.** Mengganti versi sesudah pesanan jadi juga minta nama orang toko.
4. **Sample dan Pesanan BS tidak ditanya**: toko memang sering meminta contoh dua-duanya, dan BS dijual apa adanya.
5. **"Versi 1" tertulis di layar pesanan walau pesanannya satu versi**, supaya sales bisa menjawab pertanyaan toko. Di cetakan untuk toko hanya bila tercampur.
6. **Semua orang di layar jual melihat "Versi 1"**, juga yang boleh melihat nama pemasok. Nama pemasoknya tetap ada di Produk & Varian.
7. **Toko yang sudah menolak tidak ditanya lagi lewat lonceng.** Tombol Tawarkan tetap ada di pesanannya.
8. **Dua versi satu warna dihitung satu varian** di "4 barang, 36 varian", sama dengan kartunya.
9. **Mencatat dan mencabut = izin yang sudah ada** (ubah pesanan dan mengajukan perubahan). Tidak ada izin baru.
10. **Harga dibaca per warna** (pemilik belum menjawab): harga PT, harga khusus toko, dan persetujuan harga satu versi berlaku untuk semua versi warna itu, kecuali versinya diisi sendiri. Harga daftar barang
    (`products.price`) disalin sekali saat versinya lahir. Bila pemilik memilih harga terpisah, cukup matikan pembacaan versi lain di empat layanan harga di bagian 4; tidak ada data yang perlu diubah.
    Perlu diputuskan pemilik sebelum sakelarnya dibuka: harga umum yang diisi di versi 2 **tidak menang** atas harga PT versi 1. Selama versi 2 belum punya harga PT sendiri, yang dipakai harga PT versi 1, walau
    harga umum versi 2 lebih baru. Pilihannya: tetap begini, atau harga umum yang diisi sesudah versinya lahir dianggap harga khusus versi itu.
11. **Persetujuan campur berlaku untuk warna itu di pesanan itu sampai dicabut**, termasuk bila jumlahnya diubah belakangan.
12. **Versi yang pernah dilepas toko dan versi yang semula dipesan diingat**: kembali ke versi yang semula tidak ditanya, masuk ke versi lain ditanya.
13. **Barang yang hanya dijual dari stok** (tidak menerima Pending) tidak ditawari pilihan yang meninggalkan Pending.

Titik sambung untuk paket lain:
* **PP-03 (surat jalan, `terbit_sj.py`, `TrukKirim.jsx`)**: tidak disentuh. Pagarnya sudah ikut karena `terbitkan` memanggil `periksa_kirim`. Yang perlu ditambahkan di sana: `daftar_muat` memakai
  `versi_warna.tandai_tugas` supaya versi yang ditahan tidak bisa dicentang, bukan baru ditolak saat Kirim; dan sesudah "Batal pindai" ada, roll yang ditahan cukup dikembalikan ke rak lalu sales menekan Satukan versi. Pindaian ambil untuk versi yang ditahan sudah ditolak di `outbound_picking`. Layar pindai cek muat
  belum menandainya: roll yang terlanjur diambil sebelum toko batal setuju tetap bisa dipindai di sana, dan penolakannya terjadi di `pastikan_muat` saat surat jalan terbit.
* **PP-07 dan PP-12 (PO dan tagihan)**: tidak disentuh. "Beli lagi" untuk warna yang menunggu versi 1 harus memilih pemasok versi itu: barangnya sudah menunjuk ke sana, jadi cukup tidak menggantinya diam-diam.
* **PP-24 (cetakan)**: nama "(versi 1)" dan kalimat persetujuan ditambahkan di satu tempat (`versi_warna.cetak`, dipanggil `pdf_service` sesudah `pdf_resolvers`).
* **PP-27 (Ubah pesanan)**: layarnya memakai `VERSI_PERLU_SETUJU` dari server; jangan memeriksa versi di layar.

Untuk paket berikutnya:
* **Harga per warna** sudah berjalan (keputusan 10). Yang tersisa: jawaban pemilik sebelum sakelarnya dibuka.
* Kiriman WhatsApp ke toko memakai cetakan yang sama (`pdf_service`), jadi "(versi 1)" dan persetujuannya ikut tanpa perubahan lain.
