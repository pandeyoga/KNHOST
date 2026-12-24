# G6-B — Koreksi pesanan satu pintu

Status: `implemented_pending_review` (jalur uang). Cabang `kerja/G6-B`, dasar `07dcba58`; cabang kerja utama digabung sampai
`5b5e9db7` (G1-D putaran 3, G2-B, G3-A, G5-B, G6-A).

## Yang berubah untuk pengguna
* **Satu tombol "Ubah pesanan"** di rincian pesanan, komputer dan HP. Bisa mengganti barang atau warna, menambah, menghapus,
  mengubah jumlah, harga, diskon, alamat, tanggal, cara kirim, termin, dan cara bayar dalam satu permintaan.
* **Dampaknya terlihat sebelum dikirim**: nilai sekarang, sesudah, dan selisihnya; stok yang dicadangkan, dilepas, atau
  menunggu; sisa tagihan; nota yang akan terbit; siapa yang menyetujui.
* **Mengubah nilai = menunggu persetujuan. Tidak mengubah nilai = langsung berlaku** (alamat, tanggal, cara kirim, catatan,
  ganti warna seharga).
* **Faktur sudah terbit**: Nota Debit atau Nota Kredit sebesar selisihnya terbit sendiri, dan Finance diberi tahu.
* **Barang sudah disiapkan**: ditolak dengan saran retur atau kiriman susulan. Koreksi harga saja tetap bisa, lewat nota.
* **Barang di kota lain**: jadi ambil sendiri → roll kota lain pasti dilepas, dan peringatannya tampil sebelum disimpan
  (berapa dilepas, berapa ada gantinya, berapa menunggu). Dikirim ke kota lain → pengguna memilih dilepas atau tetap dipegang.
* **Bukti diunggah** (foto atau berkas), bukan alamat internet. Riwayat perubahan dibuka sebagai jendela.
* **Dua orang bersamaan**: yang kedua mendapat "Pesanan ini baru saja diubah orang lain. Muat ulang lalu coba lagi." Isiannya
  tetap ada sesudah dimuat ulang. Permintaan lama tidak bisa disetujui bila isi pesanannya sudah berubah.

## Bukti uji
* `test_GB_G6-B_permintaan.py` 76 lulus: tiap jenis × belum bayar, sesudah DP, sesudah faktur; dua persetujuan serentak; gagal
  di tengah; izin; bukti. Bersama uji tetangga sesudah digabung: 28 berkas, 499 uji, 496 lulus, **3 gagal di luar unit ini**
  (lihat Belum).
* Uji layar sesudah digabung: 11 berkas, 109 lulus, 0 gagal.
* MongoDB asli, panjang sebagian: delapan jenis × tiga keadaan bayar (sebelum penggabungan terakhir). Sesudahnya diulang: ambil
  sendiri, tambah jumlah, dan barang sudah disiapkan. Stok, alokasi, dan tugas gudang selalu sama.
* Dua orang bersamaan di MongoDB asli, 18 kali, diulang sesudah digabung: tidak ada yang hilang atau berlaku dua kali.
* Peramban: sales di HP dan Admin Sales di komputer mengirim permintaan beserta foto, manajer menyetujui. Sesudah digabung,
  peringatan kota lain dilihat di HP dan komputer; kalimat stok kota lainnya lalu dipendekkan dan hanya diuji otomatis.
* 49 penjaga: tidak ada pelanggaran baru dari unit ini, sembilan merah berasal dari luar unit. Dua peringatan lunak baru di
  `numeric_bounds` (jumlah nol ditolak di layanan). `approval_queues` dan `party_journal` tidak dijalankan (butuh MongoDB).

## Dampak ke fitur lain
* Layar koreksi dan layar ubah pesanan yang lama dihapus. Rute lama `/override` tetap ada dan mengikuti aturan yang sama:
  perubahan bernilai kini menunggu persetujuan, dulu langsung berlaku.
* Nota otomatis hanya dokumen selisih. Nilainya sudah ada di pesanan, jadi tidak menambah tagihan, bayaran, atau jurnal, dan
  tidak ikut dijumlah di laporan laba dan analitik.
* Uang muka yang sudah dibayar tetap tercatat. Bila nilai baru lebih kecil, kelebihannya tetap uang muka toko.
* Tulisan status di dua layanan nota dan koreksi dipindah ke pintu status G2-B; garis dasarnya turun 49 → 40.

## Keputusan yang diambil
* Pengaturan baru "Perubahan nilai pesanan wajib disetujui" (bawaan menyala, sesuai keputusan 6). Dimatikan = kembali ke batas
  rupiah dan persen yang sudah ada.
* Hanya harga atau diskon: cukup izin menyetujui harga. Harga bersama perubahan lain: pemutusnya butuh kedua izin.
* Satu permintaan bernilai yang menunggu per pesanan. Pesanan dengan nota koreksi lama tidak bisa diubah nilainya di sini.
* Ambil sendiri tidak punya pilihan "tetap dipegang", mengikuti aturan G1-D. Pelepas roll kota lain tinggal satu mesin
  (`pesanan_ganti_kota`). Rute `/override-preview` tetap ada, tetapi layar memakai pratinjau permintaan.
* Ganti warna dengan harga daftar yang sama membawa harga dan diskon baris lama, kecuali harga khusus.
* Uji lama yang memeriksa stok, jadwal bayar, kredit, dan pajak memakai aturan "langsung berlaku" (`pembantu_ubah.py`), karena
  keputusan 6 membuat perubahan bernilai menunggu. Yang diuji tidak dilonggarkan.

## Belum
* Faktur Pajak yang sudah dibuat tidak diganti otomatis; Finance hanya diberi tahu.
* Uji hidup lama yang memakai `/override`: `test_f09_baris_dihapus` lulus. Enam berkas lain 7 lulus, 16 gagal (yang terbaca:
  data demo tertahan kredit atau rekening belum dipilih), `test_g1_amendment_poc.py` berhenti di sebab yang sama, enam berkas
  tidak berjalan. Semuanya mungkin masih mengharapkan aturan lama.
* Merah dari cabang kerja, tidak diubah di sini: `backend/routers/documents.py:200` memakai nama yang tidak diimpor (riwayat
  prospek, kunjungan, dan kiriman tidak bisa dibuka); delapan kunci `sales.special_order_lama_*` belum dihitung di `test_KFT1` (dua uji)
  dan belum menyebut `bertanggal`; `uom_vocab` di `masukan16NovOD.test.js:66`.
