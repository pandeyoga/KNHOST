# Menyimpan foto di Cloudflare R2

Bawaannya mati: semua foto disimpan di server sampai kunci di bawah diisi dan sakelarnya dihidupkan. Sesudah dihidupkan, semua jenis
ikut: foto barang, desain, sample, retur, surat jalan, dan juga foto toko, foto kunjungan, berkas obrolan, bukti uang, serta lampiran persetujuan.
Satu jenis bisa dikeluarkan kapan saja dengan menghapus centangnya. Hasil Pusat Export dan arsip RFID selalu di server.

## 1. Menyiapkan di Cloudflare
1. Masuk ke dash.cloudflare.com, buka **R2 Object Storage**, aktifkan bila belum (perlu kartu pembayaran).
2. **Create bucket**. Nama misalnya `foto-kn`, Location: **Asia-Pacific (APAC)**. Cloudflare tidak punya pilihan lokasi Indonesia.
3. **Pastikan bucket tertutup**: buka bucketnya, **Settings**. **Public Development URL** harus Disabled dan **Custom Domains**
   kosong. Aplikasi tidak bisa memeriksa ini dengan kunci yang dibatasi satu bucket, jadi cek sendiri, dan ulangi bila ada orang
   lain yang memegang akun Cloudflare.
4. Kembali ke R2 Object Storage, buka **Manage API Tokens**, **Create API token**. Permission **Object Read & Write**, lalu
   **Apply to specific buckets only** dan pilih bucket tadi saja.
5. Salin **Access Key ID** dan **Secret Access Key** (yang kedua hanya tampil sekali), serta **Account ID** di halaman R2.

## 2. Menghidupkan di aplikasi
Buka Pengaturan › Sistem › Integrasi & Audit › **Penyimpanan foto**. Kunci diisi di sini saja, jangan dikirim lewat chat.
1. Isi empat kolomnya, **Simpan**, lalu **Uji sambungan**.
2. Periksa daftar jenis foto, lalu **Hidupkan**. Mulai saat ini foto baru disimpan di Cloudflare.
3. **Pindahkan foto lama**. Boleh ditinggal; bila terputus, dilanjutkan sendiri. Tidak ada yang dihapus dari server.
4. Pakai aplikasi beberapa hari. Bila semua foto terbuka seperti biasa, tekan **Kosongkan salinan di server**. Setiap foto dicocokkan
   lagi satu per satu sebelum salinannya dihapus.

Bila Cloudflare tidak bisa dihubungi, unggahan tetap berhasil: fotonya disimpan di server dan dikirim belakangan.

## 3. Cadangan harian berubah
**Sesudah "Kosongkan salinan di server", cadangan harian tidak lagi memuat foto-foto itu**, termasuk bukti uang. Cadangan harian
(`deploy/backup.sh`) hanya menyalin foto yang ada di server; foto yang sudah dikosongkan, dan foto baru sejak dihidupkan, hanya ada
di Cloudflare. Bila ingin salinan kedua, tunda langkah 4 atau minta salinan bucket berkala.

R2 tidak menyimpan versi lama, jadi pengamannya: foto yang dihapus dari aplikasi disimpan dulu 30 hari (bisa diubah, paling sedikit
14 hari). Bukti uang dan persetujuan yang dihapus tidak pernah dibuang otomatis. Foto yang dihapus langsung dari layar Cloudflare
**tidak bisa dikembalikan**. Memulihkan basis data dari cadangan tidak merusak foto. Bila cadangannya lebih tua dari saat Cloudflare
dihidupkan, isi ulang kuncinya lalu hidupkan lagi.

## 4. Mundur
**Matikan** membuat foto baru kembali disimpan di server. Foto yang sudah di Cloudflare tetap dibaca dari sana, jadi bucket dan token
jangan dihapus. Aplikasi menolak menghapus kunci selama masih ada foto di bucket. Belum ada tombol untuk membawa foto kembali ke server.

Ganti kunci: isi yang baru lalu Simpan; kunci lama dipakai sampai yang baru lulus uji. Ganti bucket: matikan, tunggu satu menit, salin
seluruh isi bucket lama ke yang baru, baru ubah namanya di aplikasi.

## 5. Belum diuji
Semua di atas diuji dengan server tiruan yang memakai aturan yang sama dengan R2. Yang belum: akun Cloudflare sungguhan, kunci milik
pemilik, kecepatan dari server produksi, dan biayanya.
