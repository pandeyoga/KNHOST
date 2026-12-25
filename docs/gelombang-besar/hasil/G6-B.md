# G6-B — Koreksi pesanan satu pintu

Status: `implemented_pending_review` (jalur uang). Cabang `kerja/G6-B`, cabang kerja utama digabung sampai `41b7aefc`.

## Yang berubah untuk pengguna
* **Satu tombol "Ubah pesanan"** di rincian pesanan, komputer dan HP: barang, warna, jumlah, harga, diskon, alamat, tanggal, cara
  kirim, termin, dan cara bayar dalam satu permintaan. Dampaknya (nilai, stok, tagihan, nota, penyetuju) terlihat dulu.
* **Mengubah nilai = menunggu persetujuan**, dari layar mana pun, dan dinilai ulang saat disetujui. Tidak mengubah nilai =
  langsung berlaku. Barang tidak bisa berakhir Rp0 lewat harga atau diskon.
* **Satu pesanan dikerjakan satu orang pada satu waktu**: koreksi, faktur, uang masuk, kirim, pindai, batal, tutup sisa, dan
  putusan harga khusus saling menunggu; yang kalah diberi tahu pekerjaan apa yang sedang berjalan.
* **Rencana cicilan yang disusun orang**: koreksi nilai ditolak dengan jalan keluarnya.
* **Server mati di tengah koreksi**: diteruskan sendiri dalam 10 menit, atau lewat Pengaturan › Kunci Saga.

## Putaran 5
* **PPN di faktur = PPN di buku sesudah harga dikoreksi.** Faktur yang belum terbit dibangun dari harga sesudah koreksi, per pesanan
  maupun per surat jalan. Faktur yang sudah terbit bertanda **"Perlu diganti"** dengan selisih PPN-nya di daftar (komputer dan HP),
  rincian, dan rincian pesanan; Terbitkan pengganti memuat angka barunya. Retur yang diproses sebelum fakturnya terbit mendapat dokumen
  pajaknya bersama fakturnya, tidak menunggu job harian.
* **Naik satu barang dan turun barang lain dalam satu permintaan** saat baru terkirim sebagian: dihitung per barang, terbit dua nota.
  Contoh tinjauan: buku 2.400.000 (dulu 2.000.000). Dasbor penjualan memakai pembagian per barang yang sama dengan buku.
* **Tutup sisa jalan lagi sesudah harga dikoreksi.** Barang kurang dan Batalkan tidak lagi menganggap potongan nota kredit sebagai uang.
* **Koreksi yang terhenti karena server mati dituntaskan oleh siapa pun yang berikutnya menyentuh pesanannya** (kirim, pindai, uang
  retur, tagih, batal, faktur, koreksi lain), tidak menunggu 10 menit. Dulu uang retur di sela itu mengoreksi roll yang sama dua kali.
* **Tarif PPN satu PT tidak lagi berubah sendiri.** Dulu PT yang mengatur setelan pajak apa pun mendapat PPN 12% penuh (bukan 11%) sesudah
  server dinyalakan ulang. Kesalahan lama, ditemukan selagi menguji. Data yang terlanjur perlu diperiksa Finance.

## Putaran 3 dan 4
* **Koreksi hanya mengenai barang yang masih dipegang pelanggan atau belum dikirim.** Yang uang returnya sudah dihitung tetap pada harga
  saat diretur; yang uangnya belum diproses ikut dikoreksi. Retur yang dibatalkan sesudahnya mendapat koreksi susulan sendiri.
* **Pratinjau dan layar persetujuan** menyebut berapa roll yang tidak ikut. Angkanya berubah selagi menunggu → ditolak dengan angka baru.
* **Barang kurang di gudang tahan mati server**, termasuk nota kreditnya.
* **Harga khusus lama tidak menimpa koreksi. Nota kredit memberi potongan tepat sekali**: kelebihannya uang muka pesanan selama belum
  terkirim semua, kredit toko sesudahnya, dan ikut menutup kenaikan harga, ongkir, atau uang masuk yang dibatalkan.
* **Uang masuk hanya menunggu pesanan yang menerima uangnya**; dua gudang yang mengirim satu pesanan bersamaan saling menunggu.

## Bukti uji
* Gagal dulu: putaran 2 = 40 uji merah, putaran 3 = 34, putaran 4 = 67, putaran 5 = lima contoh tinjauan di MongoDB asli dan uji barunya.
* Putaran 5: uji unit sendiri (10 berkas) dan 14 berkas tetangga hijau; layar 8 berkas, 97 uji. Belum ada foto layar putaran ini.
* MongoDB asli: koreksi lalu mati lalu uang retur, bayar, atau batal retur di sela; barang kurang lalu mati lalu bayar, kirim ulang
  putusan, atau penyapu; dua orang bersamaan sesudah mati (6 titik): 0 meleset. Tujuh rangkaian acak cocok per roll. Tutup sisa: lima
  dari enam rangkaian cocok, satu berpiutang minus (lihat "Belum"). Faktur per surat jalan: enam dari tujuh cocok; yang ketujuh
  (retur diproses sebelum fakturnya terbit) sudah dibetulkan dan diuji di DB tiruan saja.
* Penjaga: 72 dijalankan sebelum gabungan terakhir; yang merah tidak menyebut baris unit ini. Sesudahnya hanya empat yang terkait.

## Dampak ke fitur lain
* Rute lama `/override` dan `POST /amendments` tetap ada dan melewati pintu yang sama.
* `services/pesanan_tuntas.py` = kunci pesanan untuk semua pintu yang membaca harga atau jumlah pesanan (23 berkas); ujinya memindai
  kode dan gagal bila ada pintu yang memakai kunci lama. `services/faktur_koreksi.py` = satu rumus nilai faktur, tanda, dan pemeriksanya.
* Berkas G6-C yang tersentuh, satu baris impor masing-masing: `kunci_uang_retur`, `return_logistics_service`, `credit_note_service`.
* Penjaga data baru `INV-TAX-OUT-02`: PPN faktur tiap pesanan = PPN bukunya, atau selisihnya persis yang tertulis di tandanya.

## Keputusan yang diambil
* **Untuk konsultan pajak:** harga naik sesudah faktur terbit memakai faktur pengganti (bukan faktur tambahan). Harga turun atas barang
  yang sudah dikirim tetap memakai dokumen retur dari nota kreditnya; bila draf itu dibuang, fakturnya yang ditandai.
* Koreksi tidak mengenai barang yang sudah diretur, dan ditolak bila semuanya sudah diretur (bawaan dari koordinator).
* Batas Admin harga khusus tidak diubah. Perubahan nilai pesanan wajib disetujui (keputusan 6). Cicilan manual ditolak, bukan disebar.

## Belum
* Piutang buku minus pada pesanan yang baru terkirim sebagian, sudah dibayar, lalu diretur: diperbaiki cabang G6-C, tanpa akun baru.
* Faktur tidak diganti otomatis: Finance yang menekan, karena masa pajaknya bisa sudah dilaporkan.
* Koreksi lama yang terlanjur menghitung barang diretur, dan nota lama yang terbit dua kali, tidak dibetulkan otomatis.
