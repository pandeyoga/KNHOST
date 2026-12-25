# G7-T — Tahan mati di tengah transaksi
Status: **SELESAI DENGAN CATATAN**, putaran 2 (hasil tinjauan). Dasar `e87c7ec2`, cabang `kerja/G7-T`, memuat cabang utama `55fbe42f`. Jalur uang dan stok; menunggu tinjauan.
## Yang berubah bagi pengguna
1. **Server mati di tengah simpan tidak lagi meninggalkan uang/stok separuh** di alur pada tabel di bawah. Niat ditulis dulu; sesudah 10 menit
   prosesnya diteruskan sendiri (saat server menyala, lalu tiap 10 menit) atau lewat tombol **Lanjutkan**. Hasilnya satu.
2. **Proses yang beku lalu bangun tidak lagi merusak yang sudah diteruskan** (putaran 2). Selama hidup, prosesnya memperpanjang pegangannya; yang
   sudah kehilangan pegangan berhenti menulis dan tidak membatalkan apa pun: "Proses ini sempat terhenti terlalu lama, jadi sudah diteruskan …".
3. **Uang yang dicatat ulang selagi prosesnya terhenti tidak dicatat dua kali** (putaran 2). Titipan, kas manual, kas kecil, pindah dana, uang muka pemasok
   dan karyawan: bila uang yang sama sudah tercatat, pelanjut menunggu orang di **Posting Gagal** / **Kunci Saga** dengan sebab dan nomornya.
   **Lanjutkan** = memang dua uang; **Batalkan** (kwitansi) = uang yang sama.
4. **Terima Hasil makloon ditekan dua kali** tidak lagi menjawab galat 500. **Batal order makloon** asal permintaan yang mati di tengah diteruskan:
   cadangan bahan lepas dan baris permintaannya terbuka lagi. **Saldo gudang** yang belum sempat dihitung ulang saat prosesnya putus ikut dibetulkan:
   dulu pesanan sudah batal dan rollnya bebas, tetapi kainnya tetap terbaca dipesan (putaran 2).
5. **Posting Gagal** menampilkan proses yang *terhenti* (GJ-05), juga di tutup buku; nota kredit yang batal sebelum terbit tidak. **Kunci Saga** menampilkan
   langkah yang sudah jalan (KB-09, UANG-05). **Pembalik jurnal** yang macet dilanjutkan (GJ-01, KB-07).
6. Pindai terima memakai kunci kirim ulang dan roll pemasok yang sama ditolak di pindai kedua (UANG-03). Belah roll tidak menghilangkan kain. Barang yang
   sedang dikirim menolak batal (SKM-01); tagihan yang baru disetujui tidak bisa ditolak (SKM-02). Juga selesai: KB-13, SSOT-21, GJ-08.
## Bukti (`scripts/uji_mati/`, MongoDB asli)
* **Putaran 1:** 924 titik di 42 alur, `kill -9` sebelum tiap tulisan, nyala lagi, pelanjut, tombol ditekan lagi: semua utuh ("utuh" = sama dengan yang tidak mati, atau
  belum terjadi lalu berhasil diulang). Kirim, terima, tutup kedatangan, makloon, QC retur, kwitansi, titipan, pesanan, kas, uang muka, gaji, antar-PT, PR, koreksi roll.
* **Putaran 2, beku lebih dari 10 menit lalu bangun, di tiap tulisan:** kirim 3 roll 31 titik, makloon kirim 31, PR ke PO 10, PR ke makloon 21, pesanan baru 11, batal order
  makloon 19, batal pesanan 20, persetujuan perubahan pesanan 31 dan 26. Semua utuh. Sebelumnya kirim rusak di 7 titik, makloon kirim di 3.
* **Batal order makloon** (`kill -9`): 19 dari 19 utuh; sebelumnya 15 dari 16 menyisakan cadangan atau baris permintaan. **Saldo stok** dicocokkan dengan roll sesudah
  tiap titik: batal pesanan dulu berbeda di 5 dari 20 titik, sekarang tidak ada.
* **Titipan dobel:** pelanjut berhenti dan menyebut nomor kwitansinya. **Terima Hasil dua kali:** 200 dan 409, empat dari empat; tidak ada galat 500.
  `kill -9` lain: kirim 29, PR ke PO 10, uang muka pemasok 9 dan karyawan 12; contoh kwitansi 11, PR ke makloon 8, makloon kirim 9 dan terima 9.
* **Diulang selama gabungan bertahap** (beku, semua titik): surat jalan armada terbit 70, QC retur 35 dan rusak 23, koreksi roll 19, perubahan pesanan 31, PR ke PO 10; titik contoh:
  batal surat jalan 6, kirim 9, terima langsung 8, makloon kirim 9 dan terima 12, PR ke makloon 9, batal order makloon 10, batal pesanan 9, uang retur 9 dan pembalikannya 6.
  Pohon akhir, titik contoh: kirim 3, makloon kirim 2, PR ke PO 2, PR ke makloon 3, pesanan 2, batal order makloon 2, barang kurang 6; titipan dobel, Terima Hasil dua kali.
## Uji
* Baru: `test_GB_G7T_pegangan.py`, `..._uang_dobel.py`, `..._impor_lokal.py`, `..._saldo_tertinggal.py`; `..._titik_mati.py` mengulang tiap titik dengan cara mati dan beku.
  Terhadap kode sebelum putaran 2, 14 di antaranya merah; tanpa pencocok saldo, 8 merah.
* Sebelum gabungan: 362 berkas yang menyentuh kunci, uang, atau stok, 4.141 lulus. Selama gabungan: 2.607 lulus (sebagian terulang) dan 1 merah yang sudah dibetulkan unit gudang.
  Pohon akhir: @@AKHIR@@
* Merah hanya bila bersama berkas lain, bukan dari unit ini: `test_DS4_live_stream`, `test_DS5_tanda_eksplisit`, `test_RFID_ABCD`. Suite penuh belum dijalankan. Penjaga hijau:
  `doc_fence`, `pintu_status`, `atomic_claim`, `posting_coverage`, `hari_wib`, `nama_modul`, `scope_guard`, `alokasi_pesanan`.
## Cara kerja pagar (satu tempat: `backend/services/pegangan.py`, dipasang `db.py` dan `server.py`)
* Detak tiap 30 detik memperpanjang `saga_lock.started_at` atau `niat_transaksi.updated_at` (`saga_lock.sejak` = permintaan pertama). Tiap tulisan selama memegang
  kunci membandingkan jam sejak detak terakhir. Kurang dari 40 detik: jalan tanpa kueri tambahan. Lebih: tanya dulu; bukan miliknya lagi → 409 `PROSES_DITERUSKAN`.
* `release`, `mark_failed`, catatan langkah, dan tulisan akhir selalu bersyarat token; tidak ada lagi kunci hantu tanpa pemilik.
* **Yang tidak tertutup:** beku tepat di antara pemeriksaan jam dan sampainya tulisan itu di basis data, lebih dari 9 menit. Satu tulisan bisa lolos.
## Data yang terlanjur salah (tidak ada yang jalan otomatis)
* Pemeriksa (hanya membaca): lapisan `terhenti` di `scripts/verify_data_integrity.py`, INV-HENTI-01…08 (UANG-12). Perbaikannya:
  `scripts/fix_data_2026_12_24_putus_di_tengah.py` hanya melihat; `--apply` menulis, `--undo` mengembalikan. Saldo kredit minus dan antar-PT batal sebelah hanya dilaporkan.
## Dampak ke fitur lain
* Aksi berniat baru mendaftar di `services/niat.py`; uang tanpa dokumen induk di `services/uang_dobel.py`. Kunci yang dipasang di luar `claim` wajib
  memanggil `pegangan.pegang_kunci`. Koleksi baru `niat_transaksi`; kolom baru `belah_tertunda` di roll. `services/saldo_tertinggal.py` berjalan
  tiap pengambilalihan dan pelepasan kunci oleh Admin, hanya untuk barang yang tersentuh sejak proses itu mulai dan benar berbeda.
* `release`/`mark_failed` tanpa token hanya mengenai kunci yang dipegang permintaan itu sendiri; kunci orang lain dibiarkan. Kunci yang dipasang
  sendiri oleh G6-B (persetujuan perubahan, putusan barang kurang) dan G6-C (uang retur, saldo kredit) didaftarkan di sini. Yang barang kurang sebelumnya
  gagal tanpa sebab di Kunci Saga. `test_GB_G7T_impor_lokal.py` menolak kunci yang lupa didaftarkan dan impor lokal yang membayangi impor atas.
* Surat jalan (G4-A) yang diterbitkan/dibatalkan lagi sesudah prosesnya mati: 409 sampai 3 menit tanpa detak, baru diteruskan. Kwitansi yang menunggu orang
  dilanjutkan dari kwitansinya; sampai diputuskan, kwitansi pertamanya tetap terlihat di daftar.
## Keputusan (bawaan aman, boleh diubah pemilik)
* Terhenti = 10 menit; otomatis hanya sampai 7 hari. Kunci lama tanpa niat tidak dilanjutkan otomatis. Pelanjut memakai pelaku, alasan, dan isian pertama.
  Permintaan batal yang mati ditutup sebagai disetujui. Bahan makloon yang tidak bisa dituntaskan: semua roll kembali.
* "Uang yang sama": kwitansi = pelanggan, rekening, nomor referensi, jumlah; kas = PT, rekening, arah, jumlah, jenis, kategori, akun lawan; uang muka = penerima, jumlah.
  Hanya yang tercatat sesudah proses pertama mulai; nomor referensi yang sama-sama kosong dihitung sama.
## Belum / di luar unit
* **±120 titik berkunci lain belum menyimpan niat** (retur jual/beli, putaway, opname, catat kas kecil, dan lain-lain): bila mati tetap menunggu orang
  lewat Kunci Saga. Pagar proses beku berlaku juga untuk mereka. Pecah roll retur belum tahan mati. GJ-14 tidak dikerjakan (tidak wajib).
* Harga disetujui bersamaan dengan batal (butir 10) dikerjakan G6-B. Kunci pendek pesanan (`kunci_pesanan`) sendiri belum berpagar. Layar belum diperiksa di peramban; `gate.sh` tidak dijalankan.
