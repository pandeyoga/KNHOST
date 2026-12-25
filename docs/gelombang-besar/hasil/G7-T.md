# G7-T — Tahan mati di tengah transaksi
Status: **SELESAI DENGAN CATATAN**, putaran 2 (hasil tinjauan). Dasar `e87c7ec2`, cabang `kerja/G7-T`, memuat cabang utama `bfe41588`. Jalur uang dan stok; menunggu tinjauan.
## Yang berubah bagi pengguna
1. **Server mati di tengah simpan tidak lagi meninggalkan uang/stok separuh** di alur yang disebut di Bukti. Niat ditulis dulu; sesudah 10 menit
   prosesnya diteruskan sendiri (saat server menyala, lalu tiap 10 menit) atau lewat tombol **Lanjutkan**. Hasilnya satu.
2. **Proses yang beku lalu bangun tidak lagi merusak yang sudah diteruskan** (putaran 2). Selama hidup, prosesnya memperpanjang pegangannya; yang
   sudah kehilangan pegangan berhenti menulis dan tidak membatalkan apa pun: "Proses ini sempat terhenti terlalu lama, jadi sudah diteruskan …".
3. **Uang yang dicatat ulang selagi prosesnya terhenti tidak dicatat dua kali** (putaran 2). Titipan, kas manual, kas kecil, pindah dana, uang muka pemasok
   dan karyawan: bila uang yang sama sudah tercatat, pelanjut menunggu orang di **Posting Gagal** / **Kunci Saga** dengan sebab dan nomornya.
   **Lanjutkan** = memang dua uang; **Batalkan** (kwitansi) = uang yang sama.
4. **Terima Hasil makloon ditekan dua kali** tidak lagi galat 500. **Batal order makloon** yang mati di tengah diteruskan: cadangan bahan lepas dan baris
   permintaannya terbuka lagi. **Saldo gudang** yang belum sempat dihitung ulang saat prosesnya putus ikut dibetulkan (putaran 2).
5. **Posting Gagal** menampilkan proses yang *terhenti* (GJ-05), juga di tutup buku; nota kredit yang batal sebelum terbit tidak. **Kunci Saga** menampilkan
   langkah yang sudah jalan (KB-09, UANG-05). **Pembalik jurnal** yang macet dilanjutkan (GJ-01, KB-07).
6. Pindai terima memakai kunci kirim ulang dan roll pemasok yang sama ditolak di pindai kedua (UANG-03). Belah roll tidak menghilangkan kain. Barang yang
   sedang dikirim menolak batal (SKM-01); tagihan yang baru disetujui tidak bisa ditolak (SKM-02). Juga selesai: KB-13, SSOT-21, GJ-08.
## Bukti (`scripts/uji_mati/`, MongoDB asli)
* **Putaran 1:** 924 titik di 42 alur, `kill -9` sebelum tiap tulisan, nyala lagi, pelanjut, tombol ditekan lagi: semua utuh ("utuh" = sama dengan yang tidak mati, atau
  belum terjadi lalu berhasil diulang). Kirim, terima, tutup kedatangan, makloon, QC retur, kwitansi, titipan, pesanan, kas, uang muka, gaji, antar-PT, PR, koreksi roll.
* **Putaran 2, beku lebih dari 10 menit lalu bangun, di tiap tulisan:** kirim 3 roll 31 titik, makloon kirim 31, PR ke PO 10, PR ke makloon 21, pesanan baru 11, batal order
  makloon 19, batal pesanan 20, persetujuan perubahan pesanan 31 dan 26. Semua utuh. Sebelumnya kirim rusak di 7 titik, makloon kirim di 3.
* **Batal order makloon** (`kill -9`): 19 dari 19 utuh; sebelumnya 15 dari 16 menyisakan cadangan. Saldo gudang sesudah batal pesanan dulu berbeda di 5 dari 20 titik, kini cocok.
* **Titipan dobel:** pelanjut berhenti dan menyebut nomor kwitansinya. **Terima Hasil dua kali:** 200 dan 409, empat dari empat; tidak ada galat 500.
  `kill -9` lain: kirim 29, PR ke PO 10, uang muka 9 dan 12; contoh kwitansi 11, PR ke makloon 8, makloon kirim 9 dan terima 9.
* **Diulang selama gabungan bertahap** (beku, semua titik): surat jalan armada terbit 70, QC retur 35 dan rusak 23, koreksi roll 19, perubahan pesanan 31, PR ke PO 10; titik contoh:
  batal surat jalan 6, kirim 9, terima langsung 8, makloon kirim 9 dan terima 12, PR ke makloon 9, batal order makloon 10, batal pesanan 9, uang retur 9 dan pembalikannya 6.
  Pada gabungan `3dd6250b`: batal pesanan 3, batal order makloon asal PR 3, kirim 2, barang kurang 1. Pada **gabungan terakhir**: batal order makloon 6, kirim 1. Semua utuh, saldo cocok.
## Uji
* Baru: `test_GB_G7T_pegangan.py`, `..._uang_dobel.py`, `..._impor_lokal.py`, `..._saldo_tertinggal.py`; `..._titik_mati.py` mengulang tiap titik dengan cara mati dan beku.
  Terhadap kode sebelum putaran 2, 14 di antaranya merah; tanpa pencocok saldo, 8 merah. Sebelum gabungan: 362 berkas yang menyentuh kunci, uang, atau stok, 4.141 lulus. Selama gabungan: 2.607 lulus, 1 merah
  (`test_GRG2_U10_izin_pt`, uji lama, dibetulkan unit gudang) dan 3 merah karena kunci tiruan uji G5-B terbawa ke uji berikutnya (alat ujinya dibetulkan).
* **Pohon akhir: 170 lulus, 0 gagal** (uji unit ini kecuali tiga berkas, dan tujuh berkas tetangga G1-H, G5-B, G6-B, G7-T3; sesudahnya hanya layar dari G7-L8 dan G7-L9 yang masuk). Penjaga `doc_fence`, `atomic_claim`, `pintu_status`,
  `posting_coverage`, `alokasi_pesanan` hijau. Merah hanya bila bersama berkas lain, bukan dari unit ini: `test_DS4_live_stream`, `test_DS5_tanda_eksplisit`, `test_RFID_ABCD`.
## Cara kerja pagar (`backend/services/pegangan.py`, dipasang `server.py` dan `db.py` sebelum `penjaga_isian`, supaya diperiksa tepat sebelum tulisan)
* Detak tiap 30 detik memperpanjang `saga_lock.started_at` atau `niat_transaksi.updated_at` (`saga_lock.sejak` = permintaan pertama). Tiap tulisan selama memegang
  kunci membandingkan jam sejak detak terakhir. Kurang dari 40 detik: jalan tanpa kueri tambahan. Lebih: tanya dulu; bukan miliknya lagi → 409 `PROSES_DITERUSKAN`.
* `release`, `mark_failed`, dan tulisan akhir selalu bersyarat token. **Tidak tertutup:** beku lebih dari 9 menit tepat di antara pemeriksaan jam dan tulisannya.
## Data yang terlanjur salah (tidak ada yang jalan otomatis)
* Pemeriksa (hanya membaca): lapisan `terhenti` di `scripts/verify_data_integrity.py`, INV-HENTI-01…08 (UANG-12). Perbaikannya:
  `scripts/fix_data_2026_12_24_putus_di_tengah.py` hanya melihat; `--apply` menulis, `--undo` mengembalikan. Saldo kredit minus dan antar-PT batal sebelah hanya dilaporkan.
## Dampak ke fitur lain
* Aksi berniat baru mendaftar di `services/niat.py`; uang tanpa dokumen induk di `services/uang_dobel.py`. Kunci yang dipasang di luar `claim` wajib
  memanggil `pegangan.pegang_kunci`, atau dikerjakan lewat `niat.akibat` yang mendaftarkannya. Koleksi baru `niat_transaksi`; kolom baru `belah_tertunda` di roll. `services/saldo_tertinggal.py` berjalan
  tiap pengambilalihan dan pelepasan kunci oleh Admin, hanya untuk barang yang tersentuh sejak proses itu mulai dan benar berbeda.
* `release`/`mark_failed` tanpa token hanya mengenai kunci yang dipegang permintaan itu sendiri; kunci orang lain dibiarkan. Kunci yang dipasang
  sendiri oleh G6-B (persetujuan perubahan, putusan barang kurang) dan G6-C (uang retur, saldo kredit) didaftarkan di sini. Yang barang kurang sebelumnya
  gagal tanpa sebab di Kunci Saga. `test_GB_G7T_impor_lokal.py` menolak kunci yang lupa didaftarkan dan impor lokal yang membayangi impor atas.
* Batal order makloon memakai pintu G7-T3 (`mko_batal`); versi unit ini dibuang supaya satu pintu. Mati sebelum statusnya tertulis: kuncinya lepas dan orangnya menekan Batal lagi.
* Surat jalan (G4-A) yang diulang sesudah prosesnya mati: 409 sampai 3 menit tanpa detak, baru diteruskan. Kwitansi yang menunggu orang tetap terlihat di daftar.
## Keputusan (bawaan aman, boleh diubah pemilik)
* Terhenti = 10 menit; otomatis hanya sampai 7 hari. Kunci lama tanpa niat tidak dilanjutkan otomatis. Pelanjut memakai pelaku, alasan, dan isian pertama.
  Permintaan batal yang mati ditutup sebagai disetujui. Bahan makloon yang tidak bisa dituntaskan: semua roll kembali.
* "Uang yang sama" = tercatat sesudah proses pertama mulai, dengan pelanggan, rekening, nomor referensi (kosong = sama), dan jumlah yang sama (kwitansi); PT, rekening,
  arah, jumlah, jenis, kategori, dan akun lawan (kas); penerima dan jumlah (uang muka).
## Belum diuji (masuk uji besar)
* Di pohon akhir: `test_GB_G7T_data_putus`, `..._terima_kirim`, `..._pembalik_basi` (hijau satu gabungan sebelumnya), tetangga lain, suite penuh, `gate.sh`, dan layar di peramban.
  MongoDB asli pada pohon akhir: PR ke PO, kwitansi, uang retur, armada, terima, dan alur G7-T3. Cara beku untuk alur G6-C belum pernah diuji di `tests_mem`.
## Ditampung
* **Aksi berkunci yang belum punya pelanjut** (retur beli, putaway, opname, katalog, dan lain-lain; daftarnya `TANPA_PELANJUT` di `verify_atomic_claim.py`): bila mati menunggu orang di
  Kunci Saga. Pagar proses beku berlaku juga untuk mereka. Pecah roll retur belum tahan mati. `kunci_pesanan` sendiri belum berpagar. GJ-14 tidak dikerjakan.
