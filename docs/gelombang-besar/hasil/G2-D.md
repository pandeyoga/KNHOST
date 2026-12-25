# G2-D — Akses, uang dan stok, pagar, dan layar sisa

Status: **SELESAI, putaran 4** (perbaikan tinjauan ketiga). Cabang `kerja/G2-D`; putaran 1 di `ca92145a`, putaran 2 di `b3ae7ca8`, putaran 3 di `8f6bc09e`.

## Yang berubah bagi pengguna — putaran 4
1. **Tanggal bergaya Excel di berkas harga dibaca, bukan disimpan mentah.** `17/12/2026` = `2026-12-17` di impor harga PT dan harga pelanggan, juga di
   formulir dan pengajuan harga khusus. Yang tidak terbaca ditolak dengan nomor baris dan isinya (formulir: pesan). Satu pembaca untuk semuanya,
   `services/baca_tanggal.py`, dipindahkan dari pembaca mutasi bank. Berkas yang hanya disimpan ulang dari Excel = 0 perubahan.
2. **Harga yang dinaikkan lewat impor langsung berlaku** walau harga lamanya dibuat dari layar tanpa tanggal mulai. Dulu tersimpan tetapi kalah oleh harga
   lama pada tanggal yang sama; berkas ekspor hanya memuat tanggal, tanpa jamnya. Terbukti pada 102 harga PT di data uji.
3. **Rupiah yang bisa dibaca dua cara ditolak per baris**: `126,540` dan `1,265.40` (dulu Rp 126,54 dan Rp 1,27). Faktor seperti `0,914` tetap terbaca.
4. **Absensi:** jam tanpa detik (bentuk simpanan Excel) terbaca; baris yang tidak terbaca dihitung sebagai dilewati.
5. **Pemeriksa INV-HRG-01** di `verify_data_integrity` melaporkan harga hidup yang tanggalnya tidak terbaca; tidak membetulkan.

## Putaran 3
1. **Impor tidak lagi menimpa yang tidak disebut.** Untuk data yang sudah ada, kolom yang tidak ada di berkas atau kosong tidak diubah; 0 yang diketik tetap
   ditulis (`services/impor_master.py`). Pratinjau menyebut isi lama → baru. Ekspor lalu impor balik = tidak ada yang berubah.
2. **Draf Barang Masuk Manual ber-HPP bisa disimpan lagi oleh gudang**, HPP-nya tetap (`isian_tersembunyi.diketik`).
3. **Baris yang tidak bisa dipasangkan ditolak dengan kalimat**, tidak dikosongkan. Biaya tambahan kontrak berpengenal tetap.
4. **Formulir mengirim isian yang tidak tampil sebagai "tidak diubah"** (satu pembantu `utils/isianTertutup.js`), web dan HP.
5. **Pemenang RFQ, kontrak payung, aturan grade** memakai nilai tersimpan bila pelakunya tidak melihatnya. **SPK inspeksi retur:** izin retur atau inspeksi cukup.

## Putaran 1 dan 2 (ringkas)
Menyimpan formulir tidak merusak isian yang tertutup (satu pintu `services/isian_tersembunyi.py`); harga saran permintaan pembelian diisi server; asisten, cetakan,
Pusat Dokumen, dan layar pemenuhan mengikuti izin layarnya; "Rp ••••" atau "—", bukan "Rp 0"; batas hari WIB di jatuh tempo, umur, dan nomor lot; SPK produksi hanya
di gudang yang dipakai; uang antar-PT mengikuti izinnya; kode daftar induk terpakai tidak bisa diganti; termin nonaktif ditolak di dokumen baru.

## Pagar
* **`penjaga_isian.py` (baru, saat berjalan):** membandingkan dokumen sebelum dan sesudah ditulis bila penyimpannya tidak melihat sebagian isinya. Isian yang hilang,
  terketik, atau tertukar = uji gagal; di produksi hanya peringatan di log, tanpa nilainya. Batas: koleksi yang terdaftar (`alamat_baca`), paling banyak 20 dokumen
  sekali tulis; dokumen baru, `bulk_write`, dan tugas berkala tidak diperiksa.
* **`test_GB_G2-D_simpan`:** semua rute PUT, PATCH, dan POST ber-`{id}` yang memuat isian yang bisa tersamar harus terdaftar atau beralasan (`POST_BUKAN_TIMPA`, hasil
  membaca kodenya); tiap rute terdaftar disimpan sebagai tiap peran bawaan, dengan dan tanpa pintunya.
* Keputusan "badan ini JSON" satu tempat (`services/badan_permintaan.py`); membaca kepala atau badan sendiri = uji merah.

## Bukti uji
* **Putaran 4:** 25 uji baru gagal semua di kode lama, lalu lulus. Tiga berkas uji unit ini + berkas baru 129 lulus; 8 berkas tetangga (harga, mutasi bank, kode barang)
  134 lulus. MongoDB asli dan peramban 1366 px: unduh 102 harga PT, tanggal jadi `dd/mm/yyyy`, satu harga naik, impor: 1 diterapkan, 101 tidak berubah, harga
  barunya yang tampil dan terunduh. Harga pelanggan: sama lewat server. INV-HRG-01 di data uji: 341 harga, 0 salah; satu harga rusak buatan terlapor.
* **Putaran 3:** uji pintu, impor, dan formulir merah di kode lama; lalu 104 uji unit ini, 1.074 uji tetangga, dan 222 uji layar lulus. Di MongoDB asli ekspor lalu impor
  balik produk, benang, gudang, harga PT, dan pelanggan mengubah 0 dokumen. Peramban 1366 dan 390 px: empat layar, dua cacat ditemukan dan dibetulkan.
* Penjaga cepat (klaim atomik, hari WIB, nama modul, izin, keputusan sekali, pintu cari, samar berkas): 0 pelanggaran.

## Keputusan
* Tanggal `5/12/2026` dibaca hari/bulan (5 Desember), tidak pernah bulan/hari; tanpa tahun atau tanggal yang tidak ada di kalender = ditolak.
* Impor yang sebagian barisnya ditolak tetap menulis baris lain yang benar, seperti sebelumnya; yang ditolak disebut nomor barisnya. Pelanggan PT lain: "pilih PT itu".
* Biaya olah (overhead) SPK produksi ikut tertutup bagi peran gudang; jumlah barangnya tetap tampil. Putaran 1 masih menampilkannya.
* Yang tidak melihat harga masih boleh mengisi isian yang kosong (mis. penawaran pertama); yang sudah terisi hanya diganti oleh yang melihatnya.
* Penawaran RFQ menyimpan `quoted_by_id`; sumber harga baru `harga_daftar` di permintaan pembelian. Nomor lot memakai jam WIB; deret yang terbit tidak berubah.

## Belum
* Belum diuji: layar impor harga pelanggan dan absensi di peramban, layar 390 px, dan suite penuh (uji besar di akhir).
* Menunggu keputusan pemilik: status piutang pelanggan (dasar penahanan kirim) masih menampilkan angkanya kepada gudang, seperti sebelumnya.
* Pendaftaran stok awal hanya diuji di DB tiruan; `uji_g2d` tidak punya datanya. HP pemindai dan unduhan lampiran belum disapu.

## Untuk integrator
* `CODEBASE_MAP.md`: `penjaga_isian.py`, `services/{isian_tersembunyi,badan_permintaan,impor_master,baca_tanggal}.py`, `scripts/integrity_harga.py`.
* `memory/INVARIANTS.md`: penjaga isian saat berjalan; INV-HRG-01 (tanggal harga terbaca); satu pembaca tanggal isian dan satu pembaca rupiah (`csv_money`).
* Rute tulis baru yang memuat harga, tarif, atau pemasok didaftarkan di `isian_tersembunyi.DAFTAR`. Tulisan yang memang mengosongkan isian tersembunyi
  dibungkus `penjaga_isian.boleh("alasan")`. Daftar dokumen bernilai di `nominal_registry.CETAK_DAFTAR`.
