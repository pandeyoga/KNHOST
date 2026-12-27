# Tugas gelombang L (lensa kedua, melintasi semua modul)

Gelombang A membaca per modul dan paling teliti pada **aturan saat menyimpan**. Pengukuran menunjukkan yang sering lolos adalah hal lain: isi cetakan, angka yang hanya dilihat, isian yang
sudah diketahui sistem, kabar ke orang berikutnya, HP dibanding komputer, dan aturan yang tertulis sebagai teks atau angka tetap di kode. Setiap pemeriksa gelombang L memegang **satu lensa untuk seluruh
aplikasi**, bukan satu modul.

1. Jalankan berkas lingkungan di perintahmu dan baca `$AUDIT/PANDUAN_PEMERIKSA.md` (format temuan, cara membedakan wajar dari merusak, larangan).
2. **Buat dulu penyebutmu sendiri**: daftar tertutup semua hal yang harus dilihat lensa ini, dibuat dengan skrip dari kode (contoh: semua cetakan; semua layar HP; semua isian formulir). Simpan ke
   `$AUDIT/hasil/L/<L>.daftar.json` beserta cara membuatnya. Tanpa penyebut, hasilmu tidak bisa disebut lengkap.
3. Periksa setiap baris penyebut. Tulis `$AUDIT/hasil/L/<L>.jsonl`, satu baris per item: `{"id":"…","item":"…","pekerjaan":"objek.kerja","dibandingkan_dengan":["…"],"hasil":"sama|beda|tidak_relevan|belum","ket":"…","kunci":"…","bukti":["berkas:baris"]}`.
4. Temuan baru ditulis dengan format temuan biasa ke `$AUDIT/hasil/L/<L>.temuan.jsonl`. Sebelum menulis, cari di `$AUDIT/hasil/A/*.temuan.jsonl` dan `$AUDIT/hasil/{C,D}/*.temuan.jsonl`: bila sebabnya sudah tercatat, jangan
   ditulis ulang, cukup pakai `kunci`nya di baris item. Bila pekerjaannya tercatat tetapi bedanya belum, itu temuan baru.
5. Bukti `berkas:baris` yang kamu buka sendiri. Temuan berat dibantah sekali. Celah akses ke `$KERJA/akses/<L>.md`.

Hanya membaca kode (kecuali perintahmu memberi jalur uji). Jangan mengubah berkas lain, jangan commit, jangan memanggil agen lain. Kembalikan ringkasan paling banyak 25 baris: ukuran penyebut dan cakupannya, temuan berat dan
sedang yang terpenting, dan yang tidak bisa dipastikan.
