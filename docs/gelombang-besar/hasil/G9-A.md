# G9-A — Foto disimpan di Cloudflare R2
Status: selesai dengan catatan (belum diuji ke akun Cloudflare sungguhan). Bawaannya mati: tanpa kunci, letak dan cara simpan foto tidak berubah.

## Yang berubah untuk pengguna
- Pengaturan › Sistem › Integrasi & Audit punya bagian **Penyimpanan foto**: isi kunci, uji sambungan, hidupkan, pindahkan foto lama,
  kosongkan salinan di server. Izin `integration.manage`. Panduan pemilik: `docs/PENYIMPANAN_FOTO_CLOUDFLARE.md`.
- Semua jenis ikut pindah (keputusan pemilik 24 Des), termasuk foto toko, kunjungan, berkas obrolan, dan bukti uang. Satu jenis bisa dikeluarkan kapan saja.
- Cloudflare putus: unggahan tetap berhasil (disimpan di server, dikirim belakangan), cetakan tetap terbit tanpa foto, dan foto yang hanya
  ada di Cloudflare menampilkan "Penyimpanan foto sedang tidak bisa dihubungi", bukan "tidak ditemukan".
- Foto yang dihapus disimpan dulu 30 hari (`ops.deleted_photo_retention_days`). Bukti uang, laporan bayar, dan persetujuan tidak dibuang otomatis.
- Foto barang disimpan peramban 5 menit. Lampiran uang, foto toko, foto kunjungan, dan berkas obrolan tidak disimpan peramban sama sekali.

## Cara kerjanya
- `storage_service` tetap satu pintu, bentuk fungsinya sama. Aturan letak berkas `berkas_awan.py`, sambungan `penyimpanan_awan.py`,
  daftar jenis `penyimpanan_jenis.py`, pengaturan `penyimpanan_foto.py`. Catatan per berkas di `sys_berkas_awan`.
- Berkas server hanya dihapus sesudah ukuran dan MD5-nya terbukti sama di Cloudflare. Berkas Cloudflare disalin ke `terhapus/` dulu baru dibuang.
- Penjadwal: `foto_awan_kirim` (10 menit), `foto_terhapus_buang` (03.50).

## Bukti
- Dijalankan ke tiruan S3 (bukan R2 asli) dengan 2.012 berkas salinan, pada kode yang sudah digabung: tanpa kunci, unggahan ke server dan 0 baris
  antrean. Sambungan diputus dan proses dimatikan paksa di tengah pemindahan, lalu dimatikan paksa di tengah pengosongan: hilang dari
  kedua tempat 0. Sesudah selesai: di server 0, isi hilang atau berubah 0, terbaca lewat aplikasi 2.012.
- Unggah saat putus 200 (0,3 detik). Hapus saat putus 200, diteruskan pada giliran sesudah jeda 60 detik.
- Kunci rahasia tidak ada di jawaban, audit, maupun log server; di basis data terbungkus. Peran tanpa izin 403 di keenam rute.
- Uji backend unit ini hijau (`test_GB_G9-A_{berkas,pengaturan,penjaga,cetakan,akses}`), begitu juga uji lampiran, penjadwal, dan obrolan terkait.
  Merah: `test_KFT1` U02 dan U04. Keduanya merah juga di cabang bersama `ce7522f4` tanpa unit ini (satu kunci lain belum masuk hitungannya).
- jest `g9aPenyimpananFoto`, `g7l6Sistem`, `phase3Settings`: 30 lulus. Penjaga `verify_auth_coverage` dan `verify_no_secrets` merah, di dasar
  juga merah; tidak ada baris dari berkas unit ini.
- Layar dilihat di komputer dan HP 390 px. Panel versi akhir dilihat lewat bundel panelnya saja, bukan bangun aplikasi penuh.

## Dampak ke fitur lain
- Tiga rute lampiran persetujuan dan laporan bayar kini menjawab 404, 502, atau 503 berkalimat; dulu selalu 502 dengan isi galat mentah.
- Awalan path baru wajib didaftarkan di `penyimpanan_jenis.py`; penjaganya `test_GB_G9-A_penjaga.py`.
- Pusat Export, antrean kejadian, dan arsip RFID tidak tersentuh. `deploy/` tidak diubah.

## Keputusan yang diambil
1. Berkas yang dihapus selagi masih di server juga diarsipkan ke `terhapus/` dulu, supaya aturan bukti uang berlaku untuk berkas lama.
2. Daftar yang gagal ditampilkan per jenis dan sebab, tanpa nama berkas, karena nama berkas bisa memuat nama orang.
3. Isi `terhapus/` yang tidak punya catatan tidak pernah dibuang.
4. Bucket atau akun tidak bisa diganti sebelum isi bucket lama terbukti ada di bucket baru.

## Yang belum
- R2 sungguhan, kunci pemilik, kecepatan dari server produksi, dan biaya.
- Aplikasi tidak bisa memeriksa apakah bucket terbuka untuk umum: kunci yang dibatasi satu bucket tidak bisa membacanya. Ada di panduan langkah 1.3.
- Cadangan harian tidak memuat foto yang hanya ada di Cloudflare; salinan kedua belum dibuat (menyentuh `deploy/`).
- Belum ada tombol membawa foto kembali ke server.
- Foto absensi: aplikasi hanya menyimpan tautan yang dikirim (`photo_url`), tidak ada layar atau rute yang mengunggah fotonya. Tidak ada yang didaftarkan.
