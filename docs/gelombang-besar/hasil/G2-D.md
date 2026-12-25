# G2-D — Akses, uang dan stok, pagar, dan layar sisa

Status: **SELESAI, putaran 3** (perbaikan tinjauan kedua). Cabang `kerja/G2-D`, satu commit per pokok; putaran 1 di `ca92145a`, putaran 2 di `b3ae7ca8`.

## Yang berubah bagi pengguna — putaran 3
1. **Impor tidak lagi menimpa yang tidak disebut.** Untuk data yang sudah ada, kolom yang tidak ada di berkas atau kosong tidak diubah; 0 yang diketik tetap
   ditulis; nilai bawaan hanya untuk data baru. Berlaku di impor produk, pelanggan, gudang, barang pemasok, harga jual PT, harga khusus pelanggan, dan absensi.
   Pratinjau menyebut per baris isi lama → baru, jumlah barang yang harganya berubah, dan kolom yang tidak ikut ditulis (`services/impor_master.py`).
   Ekspor lalu impor balik tanpa ubahan = tidak ada yang berubah. Status produk tidak bisa diganti lewat impor.
2. **Draf Barang Masuk Manual ber-HPP bisa disimpan lagi oleh gudang**, HPP-nya tetap. Pemeriksaan "siapa yang mengetik" menilai isi yang benar-benar dikirim
   orangnya (`isian_tersembunyi.diketik`), bukan nilai yang dilengkapi server.
3. **Baris yang tidak bisa dipasangkan ditolak dengan kalimat**, tidak dikosongkan. Biaya tambahan kontrak berpengenal sejak lahir; kontrak lama mendapat pengenal
   tetap saat pertama dibaca, di rincian maupun di daftar.
4. **Formulir mengirim isian yang tidak tampil sebagai "tidak diubah"** (satu pembantu `utils/isianTertutup.js`): Kontrak Harga, RFQ, daftar harga dan barang
   pemasok, makloon, resep, produksi, induk artikel, varian, ubah PO, uang muka, klaim retur, terima perbaikan (web dan HP), aturan grade, dan penerimaan.
5. **Pemenang RFQ, tarikan kontrak payung, dan aturan grade pelanggan** memakai nilai tersimpan bila pelakunya tidak melihatnya; mengetik nilai baru ditolak.
6. **SPK inspeksi retur:** izin retur atau izin inspeksi cukup, sama untuk saran penerima, riwayat, dan kirim.

## Putaran 1 dan 2 (ringkas)
Menyimpan formulir tidak merusak isian yang tertutup (satu pintu `services/isian_tersembunyi.py`); harga saran permintaan pembelian diisi server sehingga tingkat
persetujuannya sama siapa pun pembuatnya; asisten, cetakan, Pusat Dokumen, dan layar pemenuhan mengikuti izin layarnya; layar menulis "Rp ••••" atau "—", bukan
"Rp 0"; batas hari WIB di jatuh tempo, umur, dan nomor lot; termin nonaktif tetap memberi jangka waktu pada dokumen lama; SPK produksi hanya di gudang yang masih
dipakai; nilai PO di pemberitahuan = yang dibayar; foto yang dipakai sample uji baca tidak ikut terhapus.
Uang antar-PT mengikuti izinnya; nama pemasok disamarkan dari satu tempat; Tersedia dari pintu stok bersama; kode daftar induk terpakai tidak bisa diganti; termin
nonaktif ditolak di dokumen baru; batas retur sampai akhir hari; riwayat mencatat tiap tingkat persetujuan.

## Pagar
* **`penjaga_isian.py` (baru, saat berjalan):** membandingkan dokumen sebelum dan sesudah ditulis bila penyimpannya tidak melihat sebagian isinya. Isian yang hilang,
  terketik, atau tertukar = uji gagal; di produksi hanya peringatan di log, tanpa nilainya. Batas: koleksi yang terdaftar (`alamat_baca`), paling banyak 20 dokumen
  sekali tulis; dokumen baru, `bulk_write`, dan tugas berkala tidak diperiksa.
* **`test_GB_G2-D_simpan`:** semua rute PUT, PATCH, dan POST ber-`{id}` yang memuat isian yang bisa tersamar harus terdaftar atau beralasan (`POST_BUKAN_TIMPA`, hasil
  membaca kodenya); tiap rute terdaftar disimpan sebagai tiap peran bawaan, dengan dan tanpa pintunya, dan hasilnya harus sama-sama diterima.
* Keputusan "badan ini JSON" satu tempat (`services/badan_permintaan.py`), diuji sama dengan kerangka webnya; membaca kepala atau badan sendiri = uji merah.

## Bukti uji
* **Merah dulu (kode putaran 2):** uji pintu 34 dari 35 gagal, uji impor 19 gagal, uji formulir dan panel impor 7 dari 14 gagal.
* **Hijau di pohon gabungan:** uji unit ini 104 lulus; 60 berkas uji di sekitarnya (impor, penerimaan, klaim, pesanan, kiriman, permintaan perubahan, pencarian,
  absensi) 1.074 lulus dan 1 dilewati, tanpa catatan dari penjaga baru. Layar: 28 suite, 222 uji lulus. Suite penuh belum dijalankan (bagian integrator).
* **MongoDB asli (`uji_g2d`):** ekspor lalu impor balik produk (285), katalog benang (2), gudang (12), harga PT (102), dan pelanggan (39): 0 dokumen berubah; lembar
  perbaikan master 0 tindakan. Draf Barang Masuk Manual oleh gudang dan admin gudang: HPP tetap.
* **Peramban, 1366 dan 390 px:** draf Barang Masuk Manual, Kontrak Harga oleh peran tanpa harga, terima perbaikan oleh peran tanpa grade (juga aplikasi HP), dan impor
  produk. Draf itu di 390 px dibuka admin gudang, karena aplikasi HP peran gudang tidak punya layarnya. Dua cacat yang lolos dari uji unit
  ditemukan di sini dan dibetulkan: pengenal biaya tambahan di daftar berhalaman, dan hasil impor di luar layar HP.
* Penjaga cepat (klaim atomik, hari WIB, nama modul, izin, keputusan sekali, pintu cari, samar berkas): 0 pelanggaran.

## Keputusan
* Impor yang sebagian barisnya ditolak tetap menulis baris lain yang benar, seperti sebelumnya; yang ditolak disebut nomor barisnya. Pelanggan PT lain: "pilih PT itu".
* Biaya olah (overhead) SPK produksi ikut tertutup bagi peran gudang; jumlah barangnya tetap tampil. Putaran 1 masih menampilkannya.
* Yang tidak melihat harga masih boleh mengisi isian yang kosong (mis. penawaran pertama); yang sudah terisi hanya diganti oleh yang melihatnya.
* Penawaran RFQ menyimpan `quoted_by_id`; sumber harga baru `harga_daftar` di baris permintaan pembelian. Data lama tidak diubah.
* Nomor lot memakai jam WIB. Deret yang sudah terbit tidak berubah; hanya lot pukul 00.00–07.00 tanggal 1 yang kini bernomor bulan yang benar.

## Belum
* Menunggu keputusan pemilik: status piutang pelanggan (dasar penahanan kirim) masih menampilkan angkanya kepada gudang, seperti sebelumnya.
* Pendaftaran stok awal hanya diuji di DB tiruan; `uji_g2d` tidak punya datanya. HP pemindai dan unduhan lampiran belum disapu.

## Untuk integrator
* `CODEBASE_MAP.md`: `penjaga_isian.py`, `services/{isian_tersembunyi,badan_permintaan,impor_master}.py`. `memory/INVARIANTS.md`: penjaga isian saat berjalan.
* Rute tulis baru yang memuat harga, tarif, atau pemasok didaftarkan di `isian_tersembunyi.DAFTAR`. Tulisan yang memang mengosongkan isian tersembunyi
  dibungkus `penjaga_isian.boleh("alasan")`. Daftar dokumen bernilai di `nominal_registry.CETAK_DAFTAR`.
