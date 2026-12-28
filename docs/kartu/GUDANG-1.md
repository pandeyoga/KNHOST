# Kartu pekerjaan: menu gudang menurut gudang, dan harga pokok diisi Keuangan

> Permintaan pemilik 28 Des 2026. T-41: "ini konsep gudang kan tidak per entitas, contoh rancamalang gudang woven itu bisa saja ada barang sukacita, cst dan
> kanda". T-36 dan U08: "harga bukan di tentukan orang gudang dan ini perpt yang gudang hanya stok saja"; yang mengisi Finance, Admin sebagai cadangan.

## 1. Pekerjaannya
id: `harga_pokok_roll.tetapkan` dan `harga_pokok_roll.batal` (baru). Bagian A tidak menambah pekerjaan: layar yang sama, lingkupnya gudang.
Kejadian usahanya: (A) dua orang membuka gudang yang sama dan melihat isi yang sama. (B) Keuangan memberi harga pada kain yang sudah dicatat gudang tanpa harga.

## 2. Sudah ada?
Perintah yang dijalankan: `python scripts/guardrails/verify_pintu_pekerjaan.py --cari "harga pokok"`; pencarian `lintas_pt_gudang`, `active_entity_id`, `view_all`,
`resolve_list_scope` di rute gudang; pencarian `selectedEntity` di `features/wms`, `inventory`, `logistics`, `rfid`.
Yang ditemukan dan mengapa bukan pekerjaan yang sama:
- Lingkup gudang untuk peran gudang sudah ada (`services/lingkup_gudang.py`, aturan 21). Dipakai ulang untuk peran lain, tanpa aturan kedua.
- Pengisi harga lama `PATCH /inventory/rolls/{id}/opening-cost` mengisi satu roll sekali klik, tanpa jurnal, tanpa jejak nilai (PG-089), dan menolak Finance. Diganti.
- `harga_pokok.tetapkan` mengisi HPP perkiraan di data barang, bukan harga roll yang sudah ada di gudang.
- Daftar "Roll berbiaya 0" di Tutup Buku tetap: itu alat menemukan, termasuk roll dari dokumen lain, dan tidak mengisi apa pun.

## 3. Pintu resminya
Fungsi di server: `services/lingkup_gudang.py` (`siapkan`, `gudang_dilihat`, `cakupan_meja_campur`, `saring_antrean`, `pt_gudang_disebut`); `services/harga_pokok_roll.py`
(`isi`, `batalkan`, `ulang`); jurnalnya `gl_service.post_harga_pokok_awal`.
Layar yang mengisi formulirnya: Akuntansi & Pajak › Buku Besar › Harga Pokok Stok (`stock-cost`). Buku Besar kini empat tab.

### Cara kerja bagian A
Layar di grup menu Gudang & Logistik (dan Meja Gudang) mengirim kepala `X-Lingkup-Kerja: gudang`, atau `gudang:<id PT>` bila disaring ke satu PT pemilik. Server lalu:
1. memakai semua PT PENUGASAN akun itu (petugas gudang: semua PT, seperti sekarang), bukan PT yang sedang dipilih;
2. menyaring daftar, angka, dan unduhan menurut gudang di bilah atas;
3. mengabaikan kepala itu di alamat yang bukan pekerjaan gudang, jadi Penjualan, Pembelian, dan Keuangan tetap per PT.
Keluar dari menu gudang, PT yang dipilih sebelumnya berlaku lagi dan saringannya kosong. Kolom Pemilik dipasang di satu tempat (`hooks/useKolomMenuGudang.js`, dipakai
tabel bersama), saringannya `components/SaringanPt.jsx`.

### Tampilan menurut gudang (putaran kedua, 28 Des)
- Bilah atas menunjuk satu gudang (atau petugasnya memang satu gudang): saringan dan kolom Gudang hilang di semua layar menu gudang, ruangnya untuk SKU dan nama
  barang. Lebih dari satu gudang: nama gudang di baris pertama, lokasinya di baris kedua, tidak dipotong. Satu sumber: `gudangTunggal` di `EntityScopeContext`,
  `components/SaringanGudang.jsx`, `hooks/useKolomMenuGudang.js`.
- Keadaan stok dihitung sekali di server (`stock_figures.keadaan_stok`) untuk Saldo Stok, Stok Tersedia, dan rinciannya; lencananya `components/LencanaStok.jsx`.
  Kolom "Lainnya" di Saldo Stok ditekan untuk melihat sebabnya (karantina, ditahan, untuk makloon, rusak, dan seterusnya).
- Nama layar satu sumber: nama tab, atau nama menunya bila tidak bertab (`navigationConfig.jejakLayar`). Di HP bilah tab persis di bawah kepala layar, jadi kepalanya
  menyebut menunya. Bilah "Kembali ke …" menyebut menu dan tabnya.

### Uangnya, sesudah ditinjau (28 Des)
- **Harga yang diisi adalah harga barangnya sebelum ongkos.** Roll yang pernah diperbaiki sebelum berharga sudah bernilai sebesar ongkosnya, dan ongkos itu
  sudah ada di buku. Harga roll = isian + ongkos per satuan; yang dijurnal hanya tambahannya. Layarnya menulis "termasuk ongkos perbaikan Rp …".
- **Panjang dan harga berubah bersama.** Setiap tulisan yang memendekkan roll atau melahirkan potongannya mensyaratkan harga yang dibaca masih sama, lalu mengulang
  dengan harga terbaru (`services/harga_roll.py`). Hasil pencarian semua tempatnya:

| Tempat | Cara membaca harganya sekarang |
|---|---|
| Potong pesanan (susut, potongan), belah untuk pesanan, pindah gudang, antar-PT, pilih sebagian roll, tahan atau proses sebagian | disyaratkan di tulisannya, diulang bila berubah; potongan yang lahir sesudah server mati memakai harga saat dipotong |
| Koreksi panjang, opname per barang dan per roll, pendaftaran awal | sama; koreksi yang terhenti memakai harga saat panjangnya berubah |
| Bahan sample, potong uji MD Quality, potong sample penjualan, bahan produksi | sama |
| Kirim pesanan | disyaratkan; berubah tepat saat dikirim berarti kirimannya dibatalkan utuh dan diminta mengulang |
| Turun mutu, hapus BS, roll jadi karung, rencana buang barang retur | disyaratkan; berubah berarti diminta memuat ulang |
| Terima perbaikan, retur jual dan beli, terima makloon, antar-PT, penerimaan | memegang kunci dokumennya, harganya dibaca sesudah kunci; pengisi harga menunggu, dan menolak bila ada yang terhenti di tengah |
| Gabung potongan Barang Keluar Manual yang batal | hanya bila harganya sama; berbeda berarti tetap menjadi roll sendiri |
| Bahan di mitra makloon | tidak bisa diisi harganya selama di mitra |

- **Batal isian** ikut mengembalikan potongannya. Panjang yang sudah keluar disebut, dan tetap memakai harga itu.
- **Roll BS** dikelompokkan menurut mutu rollnya, tanpa usulan harga barang bagus.
- **Satu saringan "roll tanpa harga"** (`harga_pokok_roll.tanpa_harga`) untuk Harga Pokok Stok, pengingat di Beranda, dan Tutup Buku. Roll retur ikut sesudah
  returnya diputus. Roll dari pembelian, makloon, dan produksi mengikuti harga dokumennya.
- **Tambah stok** selalu masuk tanpa harga, walau data barangnya punya harga pokok. Draf Barang Masuk Manual lama yang barang atau satuan barisnya diganti
  kehilangan harga lamanya.

### Aksesnya, sesudah ditinjau
- Izin mengisi harga pokok tidak lagi ikut peran dasarnya dengan sendirinya. Peran kustom mendapatnya hanya bila memegang akuntansi dan sudah melihat harga pokok;
  yang terlanjur memilikinya tanpa syarat itu dicabut sekali. Rencana dan nama perannya disimpan sebelum izin pertama berubah, jadi jejak auditnya lengkap walau server
  mati di tengah. Keputusan Admin sesudahnya bertahan.
- Unduhan dari menu gudang memuat semua PT hanya untuk daftar gudang yang disebut satu per satu. Berkas besar yang dibuat di latar dinilai dengan aturan yang sama saat
  diunduh.
- Opname di gudang khusus satu PT mengikuti PT itu. Di gudang bersama tanpa pilihan PT dicatat sebagai sesi gudang bersama, dan muncul saat disaring PT mana pun yang
  barangnya ada di gudang itu.

### Yang masih menyaring PT aktif (temuan) dan pembetulannya
| Tempat | Sebelum | Sesudah |
|---|---|---|
| Papan stok, saldo, ATP, stok rendah, mutasi, lot, roll | PT yang dipilih; "PT lain" sebagai angka tambahan | gudang yang dilihat, kolom dan saringan PT pemilik |
| Barang masuk, akan datang, kedatangan, keluar, potong, penempatan, pindah gudang, opname, eskalasi | sebagian PT yang dipilih, sebagian semua PT | sama |
| Barang BS dan penghapusannya, perbaikan roll, stok di mitra, cadangan bahan | PT yang dipilih | sama; penghapusan BS mengambil PT dari rollnya, dan roll dua PT tidak bisa satu dokumen |
| Rencana kirim, perjalanan, ongkir, armada, riwayat, kendaraan | PT yang dipilih | sama; armada dan sopir dipakai bersama |
| RFID: tag, lokasi, gerbang, antrean cetak, label ulang | PT yang dipilih | sama |
| Pilihan lokasi di bilah atas (`location_scope`) | daftar gudang menurut PT | menurut area, tidak ikut PT |
| Kotak Kerja, Meja Saya, Meja Gudang (`work_desks._scope`) | antrean gudang ikut PT yang dipilih | antrean gudang menurut gudang; antrean lain tetap per PT |
| Unduhan daftar gudang (Pusat Export) | PT yang dipilih | sama dengan layarnya, juga PT pemilik dan gudangnya |
| Tanya KN (roll, stok tak bergerak, kiriman, kedatangan, jumlah stok) | PT yang dipilih | bila pertanyaannya menyebut gudang: semua PT penugasan di gudang itu, dengan kolom PT |
| Isian barang baru (stok awal, BMM, BKM, karung BS, kendaraan) | memakai PT yang dipilih | PT pemilik disebut di isiannya |
| Cetakan dan aplikasi HP petugas gudang | sudah menurut gudang (G3-A) | tetap |

## 4. Siapa lagi yang memanggil
- HP: layar gudang yang dibuka dari HP Admin, Manajer, dan MD memakai layar yang sama. Aplikasi HP petugas gudang tidak berubah.
- Impor: templat Excel Barang Masuk Manual tidak lagi berkolom HPP. Berkas lama yang masih berkolom HPP: barisnya ditolak kecuali pengunggahnya boleh menetapkan harga pokok.
- Beranda Admin, Manajer, dan Meja Keuangan: pengingat jumlah roll tanpa harga pokok, tombolnya membuka layar baru.
- Tutup Buku › Posting Gagal: isian yang jurnalnya gagal atau berhenti di tengah, tombol ulang meneruskannya.
- Tanya KN, alat pindai, lonceng: tidak mengisi harga pokok.

## 5. Yang ikut berubah
- Roll: `unit_cost`, `base_unit_cost`, `cost_missing`, tanda `hpp_isi`. Riwayat nilai roll ditulis untuk tiap roll.
- Jurnal: persediaan bertambah, lawannya saldo awal, sebesar sisa roll kali harganya. Satu jurnal per barang per isian. Sebelum saldo awal dicatat, dan selama mode
  adaptasi, tidak ada jurnal: nilainya ikut saldo awal itu.
- Saldo awal persediaan menunggu isian yang belum tuntas, supaya nilainya tidak dua kali.
- Laba-rugi, HPP kiriman yang sudah lewat, pesanan, dan tagihan: tidak berubah.
- Angka nilai persediaan per PT di Keuangan tidak ikut pilihan gudang.

### Izin
| Peran bawaan | Melihat daftar | Mengisi dan membatalkan | Dulu bisa mengisi |
|---|---|---|---|
| Admin | ya | ya | ya |
| Finance | ya | ya | **tidak** |
| Manajer | ya | tidak | tidak |
| MD | tidak | **tidak lagi** (U08) | ya |
| Sembilan peran lain | tidak | tidak | tidak |

Peran kustom yang hari ini bisa mengisi (`product.create`): diteruskan hanya bila ia juga memegang akuntansi dan melihat harga pokok. Selebihnya berhenti, sama dengan
MD. Pindahnya sekali saja, dicatat di jejak audit beserta nama perannya, dan bisa diubah Admin di layar Peran. Tidak ada peran yang mendapat izin melihat baru.

## 6. Cara membatalkannya
Lewat: `harga_pokok_roll.batal`, tombol Batalkan isian di Riwayat isian, alasan wajib.
Yang dikembalikan: harga roll kembali kosong, riwayat nilainya bertambah satu baris, jurnalnya dibalik sebesar sisa roll saat itu. Roll yang sudah habis, sudah pindah PT,
atau nilainya sudah diubah dokumen lain tetap, dan jumlahnya disebut. Bagian yang terjual dengan harga itu tetap memakai harga itu, jadi stok dan buku tetap sama.

## 7. Cara lama yang ditutup di perubahan yang sama
- `PATCH /inventory/rolls/{id}/opening-cost` dan `GET /inventory/rolls-without-cost`, beserta pengingat "Roll tanpa harga pokok" di layar stok (`OpeningCostAlert.jsx`).
- Isian HPP di Barang Masuk Manual, di formulir stok awal, di templat Excel-nya, dan kolom HPP di rincian Barang Masuk Manual.
- Riwayat nilai di jendela grade roll tidak tampil di menu gudang; unduhan dari menu gudang tidak memuat HPP.
- Ongkos perbaikan, ongkir, dan biaya kendaraan dibiarkan.

## 8. Angka yang terpengaruh
`roll_tanpa_harga` (kini `GET /finance/harga-pokok/ringkas`): layar, pengingat, dan daftarnya memakai saringan yang sama (`harga_pokok_roll.saringan`).
Stok = buku diuji sesudah tiap isian dan pembatalan (`test_GUDANG1_harga_pokok.py`). Nilai per PT tidak berubah oleh pilihan gudang (`test_GUDANG1_menu_gudang.py` U7).

## 9. Jalur tidak lancar
Uji `tests_mem/test_GUDANG1_harga_pokok.py` (HP), `tests_mem/test_GUDANG1_menu_gudang.py` (MG), dan `tests/test_bp_GUDANG1_mongo.py` di MongoDB asli (DB).
- Dibatalkan: HP U7, U7b; DB. Ditolak: HP U5, U8, U9.
- Baru sebagian: jurnal gagal lalu diulang, HP U4b. Mati di tengah banyak roll: HP U4 (empat titik), DB (server dihentikan paksa di tengah 300 roll).
- Dua orang bersamaan dan kirim ulang: HP U3; DB. Yang kedua diberi tahu siapa yang sudah mengisi, tidak menimpa.
- Diubah belakangan: panjang roll yang berubah saat disimpan dibaca ulang; barang yang sedang dikirim ditunggu sebentar, lalu 409.
- Data lama: roll berharga 0 dari benih ikut dianggap kosong. Roll terjual sebagian: HP U6, hanya sisanya dinilai.
- Bulan sudah ditutup: ditolak sebelum ada yang ditulis, HP U5.
- Harga diisi di sela pekerjaan lain: `tests_mem/test_GUDANG1_harga_bersamaan.py` (12 cara roll berubah panjang, kirim, produksi, server mati di tengah potong dan koreksi).
- Sesudah atau di tengah pekerjaan barangnya, di MongoDB asli dan lewat API: `scripts/uji_mati/harga_pokok.py` memeriksa stok = buku sesudah tiap langkah untuk kirim, retur,
  antar-PT, turun mutu, pindah gudang di jalan, perbaikan, potong dan koreksi bersamaan, dan tambah stok.
- Hak lihat: 13 peran bawaan (14 akun) dan dua akun peran kustom dibandingkan sebelum dan sesudah di 155 alamat baca gudang; tidak ada PT di luar penugasan.
- Isi yang sama: 55 alamat gudang dibandingkan untuk petugas, Admin di dua PT, dan Manajer di tiga lokasi. Yang berbeda tinggal empat, semuanya karena izin (nilai rupiah,
  tombol pengiriman, antrean persetujuan) atau angka grup yang tidak ditampilkan di menu gudang.

## 10. Yang belum pasti
Keputusan yang diambil di sini, bisa diubah pemilik:
1. Roll yang sudah terjual sebagian: laba bagian yang sudah keluar tidak dihitung ulang. Layarnya menyebut jumlahnya sebelum menyimpan.
2. Lawan jurnalnya saldo awal, bukan laba tahun berjalan.
3. Satu harga untuk satu artikel, warna, dan satuan. Grade A dan B ikut harga yang sama; BS dipisah.
4. Roll stok awal selalu masuk tanpa harga. Barang Masuk Manual (hanya selama mode adaptasi) tetap memakai HPP data barangnya bila ada, seperti sebelumnya: nilainya ikut
   saldo awal.
5. Usulan harga: kontrak atau PO terbaru di PT itu, lalu rata-rata stoknya, lalu HPP perkiraan. Potongan harga dan PPN dari paket PP-07 belum disambungkan; titiknya
   `hpp_perkiraan.usulan_harga_pokok`.
6. Manajer melihat daftarnya tetapi tidak mengisi. Beri `Isi harga pokok` di layar Peran bila perlu.
7. Perintah perbaikan, rencana kirim, dan jemput retur di daftar petugas gudang kini hanya yang menyangkut gudangnya, sama dengan yang dilihat Admin di gudang itu.
8. Nilai rupiah di persetujuan opname, Barang BS, Stok di Mitra, dan Produksi Sendiri masih tampil di menu gudang, hanya bagi yang boleh melihat harga pokok (petugas
   gudang tidak). Itu nilai dokumen untuk keputusan, bukan tempat menentukan harga.
9. Tiga "Gudang Utama" (Sukacita, Cipta Sandang, Kanda Fabric) tidak disentuh.
10. "Habis" hanya bila di gudang itu tidak ada barangnya. Ada barang tetapi tidak ada yang bisa diambil: "Untuk pesanan" bila semuanya terikat pesanan, selain itu
    "Tertahan". Batas "Stok rendah" tetap dari pengaturan.
11. Stok Tersedia di menu gudang dibuka dengan "Ada di gudang": ada fisiknya, dipesan, atau akan datang. "Semua barang" tetap bisa dipilih. Di luar menu gudang
    bawaannya tetap semua barang.
12. Pengisian harga ditolak selama ada dokumen gudang PT itu yang terhenti di tengah (server mati), sama dengan pencatatan saldo awal. Dokumennya disebut.
13. Pembatalan isian belum ditanyakan tersendiri kepada pemilik; dibuat karena setiap catatan uang harus bisa dibatalkan (INV-PINTU-03).
