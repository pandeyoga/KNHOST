# Menyimpan foto di Cloudflare R2

Bawaannya mati: semua foto tetap di server sampai kunci di bawah diisi dan sakelarnya dihidupkan.

## 1. Menyiapkan di Cloudflare
1. Masuk ke dash.cloudflare.com, buka **R2 Object Storage**, aktifkan bila belum (perlu kartu pembayaran).
2. **Create bucket**. Nama misalnya `foto-kn`, Location: **Asia-Pacific (APAC)**. Biarkan tertutup: jangan nyalakan *Public access*
   dan jangan pasang domain. Cloudflare tidak punya pilihan lokasi Indonesia.
3. Kembali ke R2 Object Storage, buka **Manage API Tokens**, **Create API token**. Permission **Object Read & Write**, lalu
   **Apply to specific buckets only** dan pilih bucket tadi saja.
4. Salin **Access Key ID** dan **Secret Access Key** (yang kedua hanya tampil sekali), serta **Account ID** di halaman R2.

## 2. Menghidupkan di aplikasi
Buka Pengaturan › Sistem › Integrasi & Audit › **Penyimpanan foto**. Kunci diisi di sini saja, jangan dikirim lewat chat.
1. Isi empat kolomnya, **Simpan**, lalu **Uji sambungan**.
2. Periksa daftar jenis foto, lalu **Hidupkan**. Mulai saat ini foto baru dari jenis itu disimpan di Cloudflare.
3. **Pindahkan foto lama**. Boleh ditinggal; bila terputus, dilanjutkan sendiri. Tidak ada yang dihapus dari server.
4. Pakai aplikasi beberapa hari. Bila semua foto terbuka seperti biasa, tekan **Kosongkan salinan di server**. Setiap foto dicocokkan
   lagi satu per satu sebelum salinannya dihapus.

Bila Cloudflare tidak bisa dihubungi, unggahan tetap berhasil: fotonya disimpan di server dan dikirim belakangan.

## 3. Cadangan harian berubah
Cadangan harian (`deploy/backup.sh`) hanya menyalin foto yang ada di **server**. Foto yang sudah dikosongkan dari server hanya ada
di Cloudflare. R2 tidak menyimpan versi lama, jadi pengamannya: foto yang dihapus dari aplikasi disimpan dulu 30 hari (bisa diubah,
paling sedikit 14 hari). Foto yang dihapus langsung dari layar Cloudflare **tidak bisa dikembalikan**. Bila ingin salinan kedua, tunda
langkah 4 atau minta salinan bucket berkala.

Memulihkan basis data dari cadangan tidak merusak foto: foto di Cloudflare tetap ketemu. Bila cadangannya lebih tua dari saat
Cloudflare dihidupkan, isi ulang kuncinya lalu hidupkan lagi.

## 4. Mundur
**Matikan** membuat foto baru kembali disimpan di server. Foto yang sudah di Cloudflare tetap dibaca dari sana, jadi bucket dan token
jangan dihapus. Aplikasi menolak menghapus kunci selama masih ada foto di bucket. Belum ada tombol untuk membawa foto kembali ke server.

Ganti kunci: isi yang baru lalu Simpan; kunci lama dipakai sampai yang baru lulus uji. Ganti bucket: matikan, tunggu satu menit, salin
seluruh isi bucket lama ke yang baru, baru ubah namanya di aplikasi.

## 5. Belum diuji
Semua di atas diuji dengan server tiruan yang memakai aturan yang sama dengan R2. Yang belum: akun Cloudflare sungguhan, kunci milik
pemilik, kecepatan dari server produksi, dan biayanya.
