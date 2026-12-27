# Tugas gelombang A (memetakan satu paket)

Kamu pemeriksa dalam audit "pintu ganda" ERP tekstil ini (FastAPI + MongoDB di `backend/`, React di `frontend/src`). Pintu ganda = satu pekerjaan bisa diselesaikan
lewat beberapa cara yang aturan atau hasilnya berbeda. Audit per fitur dulu melewatkannya karena tiap fitur benar bila dilihat sendiri; tugasmu melihat dari sisi
pekerjaannya.

1. Jalankan berkas lingkungan yang disebut di perintahmu (`. …/lingkungan.sh`), lalu baca **seluruh** `$AUDIT/PANDUAN_PEMERIKSA.md`.
2. Baca paketmu `$KERJA/paket/<P>.json`: daftar tertutup aksi server (berkas:baris, izin, layanan, koleksi yang ditulis, tempat di layar yang memanggilnya), rute
   angka, layar, dan tugas terjadwal. Koleksi yang ditulis berasal dari penelusuran otomatis: batas atas, periksa sendiri.
3. Kelompokkan aksi menjadi pekerjaan.
4. Untuk tiap pekerjaan cari **semua** pintunya, termasuk di luar modulmu: penulis koleksi yang sama (`$AUDIT/daftar/penulis_koleksi.json`), pemanggil di layar
   (`$AUDIT/daftar/panggilan.jsonl`), aksi modul lain (`$AUDIT/daftar/server_aksi.jsonl`), panggilan yang tidak terbaca mesin (`$AUDIT/daftar/tak_terurai.jsonl`),
   dan jenis pintu di panduan bagian 7.
5. Baca fungsi layanannya sampai tulisan ke basis data, isi tabel pembanding, lalu tulis temuan dengan bukti. Tulis sedikit demi sedikit ke `$AUDIT/hasil/A/<P>.*.jsonl`.
6. Bantah sendiri setiap temuan berat satu kali: cari aturan yang mungkin ada di lapisan lain, pengaturan yang mematikannya, atau pintu yang ternyata sudah ditutup.
7. Jalankan `python $AUDIT/alat/status.py A <P>` sampai menulis `LENGKAP`.

Tahap ini hanya membaca kode: jangan menjalankan server, jangan menyentuh basis data, jangan mengubah berkas lain, jangan commit, jangan memanggil agen lain, dan
jangan membuka keluaran paket lain di `$AUDIT/hasil`. Celah akses ditulis ke `$KERJA/akses/<P>.md` (di luar repo).

Kembalikan ringkasan paling banyak 25 baris seperti di panduan bagian 6.
