# G7-T — Tahan mati di tengah transaksi
Status: **SELESAI DENGAN CATATAN**, putaran 2 (hasil tinjauan). Dasar `e87c7ec2`, cabang `kerja/G7-T`, memuat cabang utama `85c76dc7`. Jalur uang dan stok; menunggu tinjauan.
## Yang berubah bagi pengguna
1. **Server mati di tengah simpan tidak lagi meninggalkan uang/stok separuh** di alur pada tabel di bawah. Niat ditulis dulu; sesudah 10 menit
   prosesnya diteruskan sendiri (saat server menyala, lalu tiap 10 menit) atau lewat tombol **Lanjutkan**. Hasilnya satu.
2. **Proses yang beku lalu bangun tidak lagi merusak yang sudah diteruskan** (putaran 2). Selama hidup, prosesnya memperpanjang pegangannya; yang
   sudah kehilangan pegangan berhenti menulis dan tidak membatalkan apa pun: "Proses ini sempat terhenti terlalu lama, jadi sudah diteruskan …".
3. **Uang yang dicatat ulang selagi prosesnya terhenti tidak dicatat dua kali** (putaran 2). Titipan, kas manual, kas kecil, pindah dana, uang muka pemasok
   dan karyawan: bila uang yang sama sudah tercatat, pelanjut menunggu orang di **Posting Gagal** / **Kunci Saga** dengan sebab dan nomornya.
   **Lanjutkan** = memang dua uang; **Batalkan** (kwitansi) = uang yang sama.
4. **Terima Hasil makloon ditekan dua kali** tidak lagi menjawab galat 500. **Batal order makloon** asal permintaan yang mati di tengah diteruskan:
   cadangan bahan lepas dan baris permintaannya terbuka lagi (putaran 2).
5. **Posting Gagal** menampilkan proses yang *terhenti* (GJ-05); tutup buku ikut melihatnya. **Kunci Saga** menampilkan langkah yang sudah jalan (KB-09,
   UANG-05). **Pembalik jurnal** yang macet dilanjutkan (GJ-01, KB-07).
6. **Gudang:** pindai terima memakai kunci kirim ulang; nomor roll pemasok yang sama ditolak di pindai kedua (UANG-03). Belah roll tidak menghilangkan kain.
7. **Batal pesanan vs gudang:** barang yang sedang dikirim menolak batal (SKM-01). Tagihan yang baru disetujui tidak bisa ditolak (SKM-02); keputusan potong
   kontrabon memeriksa potongannya (KB-13). **Akrual komisi** bawaannya bulan terakhir yang selesai (SSOT-21). **Penyusutan** pertama tidak macet (GJ-08).
## Bukti putaran 1: 924 titik di 42 alur, `kill -9` sebelum tiap tulisan di MongoDB asli, nyala lagi, pelanjut, tombol ditekan lagi (`scripts/uji_mati/`)
Kirim 29+31; tutup kedatangan 39, terima langsung 29, dua roll 36; makloon kirim 31+25, terima 73+74; QC retur 29+22; kwitansi 34, titipan 26, batal 26; pesanan
baru 11, batal 20; gaji 5+9+10+12+6, setoran 12+11; batal kas 9, kas kecil 11; uang muka karyawan 12+9+10+10, pemasok 9+14+11; antar-PT 15+18+33+19+32+44; PR ke PO 10, ke
makloon 21; koreksi roll 18+19. Semua utuh ("utuh" = sama dengan yang tidak mati, atau belum terjadi lalu berhasil diulang). Sebelum perbaikan hampir semuanya rusak.
## Bukti putaran 2: skenario peninjau diulang di MongoDB asli
* **Beku lebih dari 10 menit lalu bangun, di tiap tulisan** (`balap.py beku`): kirim 3 roll 31 titik, makloon kirim 31, PR ke PO 10, PR ke makloon 21, pesanan baru 11,
  batal order makloon 19, persetujuan perubahan pesanan (G6-B) 31 dan 26. Semua utuh, saldo stok sama dengan jalan tanpa beku. Sebelumnya kirim rusak di 7 titik, makloon kirim di 3.
* **Batal order makloon** (`mko_batal.py`, `kill -9`): 19 dari 19 utuh; sebelumnya 15 dari 16 menyisakan cadangan atau baris permintaan.
* **Titipan dobel** (`titip_ulang.py`): di tiga titik sesudah niat tertulis, pelanjut berhenti dan menyebut nomor kwitansi yang sudah ada. **Terima Hasil dua kali**
  (`sebagian.py`): 200 dan 409, empat dari empat. `galat.py`: tidak ada lagi galat 500.
* Contoh `kill -9` alur yang disentuh: kirim 29, PR ke PO 10, uang muka pemasok 9, uang muka karyawan 12 (semua titik); kwitansi 11, PR ke makloon 8, makloon kirim 9,
  makloon terima 9 (titik contoh). Semua utuh.
## Uji
* Baru: `test_GB_G7T_pegangan.py`, `..._uang_dobel.py`, `..._impor_lokal.py`; `..._titik_mati.py` mengulang tiap titik dengan cara mati dan beku. Terhadap kode
  sebelum putaran 2, 14 di antaranya merah; sekarang semua lulus.
* 362 berkas uji yang menyentuh kunci, uang, atau stok, enam bagian (dua yang pertama dari sebelum gabung `b4c29e77`): 4.141 lulus; yang merah sudah diperbaiki
  dan diulang hijau, kecuali yang di bawah. Lima pemanggilan di uji lama yang meniru "admin melepas kunci" kini memberi tokennya. Layar 34 lulus.
* **Merah yang sudah ada di cabang utama `ce7522f4`, tidak disentuh:** `test_KODE8_ganti_tag_massal` (calon ganti tag, lokasi tugas) dan `test_GRG2_saran_roll` (izin PT).
  Merah hanya bersama berkas lain, lulus sendirian: `test_DS4_live_stream`, `test_DS5_tanda_eksplisit`, `test_RFID_ABCD` (M2/M3).
* Penjaga `doc_fence`, `pintu_status`, `atomic_claim`, `posting_coverage`, `scope_guard`, `alokasi_pesanan` hijau. Suite penuh belum dijalankan.
## Cara kerja pagar (satu tempat: `backend/services/pegangan.py`, dipasang `db.py` dan `server.py`)
* Detak tiap 30 detik memperpanjang `saga_lock.started_at` atau `niat_transaksi.updated_at`; `saga_lock.sejak` = saat permintaan pertama.
* Tiap tulisan basis data selama memegang kunci membandingkan jam sejak detak terakhir. Kurang dari 90 detik: jalan tanpa kueri tambahan. Lebih: tanya dulu;
  bukan miliknya lagi, atau sudah dinyatakan gagal → 409 `PROSES_DITERUSKAN`, dan semua tulisan sesudahnya ditolak juga.
* `release`, `mark_failed`, catatan langkah, dan tulisan akhir selalu bersyarat token; tidak ada lagi kunci hantu tanpa pemilik.
* **Yang tidak tertutup:** beku tepat di antara pemeriksaan jam dan sampainya tulisan itu di basis data, lebih dari 8,5 menit. Satu tulisan bisa lolos.
## Data yang terlanjur salah (tidak ada yang jalan otomatis)
* Pemeriksa (hanya membaca): lapisan `terhenti` di `scripts/verify_data_integrity.py`, INV-HENTI-01…08 (UANG-12).
* `scripts/fix_data_2026_12_24_putus_di_tengah.py` hanya melihat; `--apply` menulis, `--undo` mengembalikan. Saldo kredit minus dan antar-PT batal sebelah hanya dilaporkan.
## Dampak ke fitur lain
* Aksi berniat baru mendaftar di `services/niat.py`; uang tanpa dokumen induk di `services/uang_dobel.py`. Kunci yang dipasang di luar `claim` wajib
  memanggil `pegangan.pegang_kunci`. Koleksi baru `niat_transaksi`; kolom baru `belah_tertunda` di roll.
* `release`/`mark_failed` tanpa token hanya mengenai kunci yang dipegang permintaan itu sendiri; kunci orang lain dibiarkan. Kunci persetujuan perubahan pesanan (G6-B)
  dipasang sendiri dan belum terdaftar, jadi gagalnya tidak akan tercatat: didaftarkan di sini, dan `test_GB_G7T_impor_lokal.py` kini menolak pola itu.
* Menerbitkan atau membatalkan surat jalan (G4-A) lagi sesudah prosesnya mati: diteruskan bila sudah 3 menit tanpa detak, tidak seketika; sebelum itu 409.
* Uji yang sama menolak impor di dalam fungsi yang membayangi impor di atas berkas (penyebab galat 500) di seluruh `services/` dan `routers/`.
* Kwitansi yang menunggu orang menahan kas dan titipan tunainya: dilanjutkan dari kwitansinya. Sampai diputuskan, kwitansi pertamanya tetap terlihat di daftar.
## Keputusan (bawaan aman, boleh diubah pemilik)
* Terhenti = 10 menit; otomatis hanya sampai 7 hari. Kunci lama tanpa niat tidak dilanjutkan otomatis. Pelanjut memakai pelaku, alasan, dan isian pertama.
  Permintaan batal yang mati ditutup sebagai disetujui. Bahan makloon yang tidak bisa dituntaskan: semua roll kembali.
* "Uang yang sama": kwitansi = pelanggan, rekening, nomor referensi, jumlah; kas = PT, rekening, arah, jumlah, jenis, kategori, akun lawan; uang muka = penerima, jumlah.
  Hanya yang tercatat sesudah proses pertama mulai. Nomor referensi yang sama-sama kosong dihitung sama.
## Belum / di luar unit
* **±120 titik berkunci lain belum menyimpan niat** (retur jual/beli, putaway, opname, catat kas kecil, dan lain-lain): bila mati tetap menunggu orang
  lewat Kunci Saga. Pagar proses beku berlaku juga untuk mereka. Pecah roll retur belum tahan mati. GJ-14 tidak dikerjakan (tidak wajib).
* Harga disetujui bersamaan dengan batal (butir 10 tinjauan) dikerjakan G6-B. Layar belum diperiksa di peramban; `gate.sh` tidak dijalankan.
