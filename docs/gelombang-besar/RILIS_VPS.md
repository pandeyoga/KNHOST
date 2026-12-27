# Langkah rilis di VPS

Pemilik mengizinkan versi baru masuk ke `main` pada 26 Des 2026, dan latihan terakhir lulus.
Pada 27 Des 2026 pemilik mengizinkan tampilan baru (Arah A) masuk juga. Langkahnya sama, baik versi 26 Des sudah terpasang maupun belum.
Pada malam yang sama pemilik meminta versi terkini dipasang juga; tambahannya QC permintaan sales. Langkahnya tetap sama.
Semua perintah dijalankan pemilik di VPS, satu per satu. Selama langkah 2 sampai 5, jangan ada yang memasukkan stok:
kalau stok berubah di tengah jalan, perbandingannya tidak lagi berarti.

## 1. Cadangan dan catatan versi lama

Kolom `Avail` harus sedikitnya 10G, karena server dibangun ulang di mesin yang sama.

```bash
df -h /
```

```bash
cd /opt/kainnusantara && bash deploy/backup.sh
```

```bash
cd /opt/kainnusantara && git rev-parse HEAD | tee deploy/backups/commit_sebelum.txt
```

Cadangan harus selesai tanpa tulisan `GAGAL`. Kalau ada, berhenti di sini.

**Amankan akun contoh sebelum memasang.** Sandi akun contoh pernah ikut tertulis di halaman masuk versi lama, jadi anggap sudah diketahui
orang. Di aplikasi: Pengaturan, Pengguna & Hak Akses, Akun. Untuk setiap akun contoh (`…@kainnusantara.id`), pilih "Setel ulang sandi" bila
masih dipakai, atau nonaktifkan bila tidak. Pastikan tiap orang tahu email dan sandinya sendiri, karena sesudah dipasang keduanya harus diketik.

## 2. Potret stok sebelum rilis (hanya membaca)

```bash
cd /opt/kainnusantara && git fetch origin main && git show origin/main:scripts/rilis/potret_stok.py > /tmp/potret_stok.py
```

```bash
docker exec -i kn-backend python - < /tmp/potret_stok.py > /opt/kainnusantara/deploy/backups/stok_sebelum.json
```

## 3. Pasang versi baru

```bash
cd /opt/kainnusantara && bash deploy/update.sh
```

Tunggu sampai muncul `menunggu backend ... OK`. Data lama disesuaikan sendiri saat aplikasi pertama kali menyala.

## 4. Potret stok sesudah rilis, lalu bandingkan

```bash
docker exec -i kn-backend python - < /tmp/potret_stok.py > /opt/kainnusantara/deploy/backups/stok_sesudah.json
```

```bash
cd /opt/kainnusantara/deploy/backups && python3 /tmp/potret_stok.py banding stok_sebelum.json stok_sesudah.json
```

Baris `Baris saldo kembar digabung` boleh muncul dan bukan masalah: dua catatan saldo untuk barang yang sama disatukan, jumlahnya tetap.
Baris terakhir harus `STOK SAMA PERSIS`. Kalau tertulis `ADA … PERBEDAAN`, kirim hasilnya dan jangan lanjut memakai aplikasi.

## 5. Coba masuk

Tombol masuk cepat per peran sudah tidak ada, dan isian email serta sandinya kosong. Semua orang mengetik email dan sandinya sendiri;
besar kecil huruf email tidak berpengaruh, dan salah sandi lima kali mengunci sementara. Kalau sandi akun contoh belum diganti atau akunnya
belum dinonaktifkan (langkah 1), kerjakan sekarang.

Masuk sebagai Admin, Sales, Gudang, dan Finance, di komputer dan di HP. Buka daftar stok Gudang Woven dan cocokkan beberapa roll.
Unduh satu PDF, misalnya konfirmasi pesanan, dan pastikan isinya lengkap.
Di HP yang masih menampilkan versi lama: tutup aplikasinya, lalu buka lagi.

## Kembali ke versi lama

Dipakai kalau langkah 3 sampai 5 bermasalah. Data tidak ikut dikembalikan.

```bash
cd /opt/kainnusantara && git reset --hard "$(cat deploy/backups/commit_sebelum.txt)" && docker compose --env-file deploy/.env -f deploy/docker-compose.yml up -d --build mongo backend web
```

Memulihkan data dari cadangan hanya bila stoknya juga berubah, karena yang diketik sesudah cadangan ikut hilang:

```bash
cd /opt/kainnusantara && ls -t deploy/backups/*.archive.gz | head -1
```

```bash
cd /opt/kainnusantara && bash deploy/backup.sh restore "$(ls -t deploy/backups/*.archive.gz | head -1)"
```

## Bila repo dijadikan privat

VPS tidak lagi bisa mengambil kode sampai diberi kunci baca. Kerjakan sekali, sebelum rilis berikutnya.

```bash
ssh-keygen -t ed25519 -N "" -C "vps-kn" -f ~/.ssh/kn_deploy && cat ~/.ssh/kn_deploy.pub
```

Tempel baris yang tampil di GitHub: repo → Settings → Deploy keys → Add deploy key. **Jangan** centang "Allow write access".

```bash
cd /opt/kainnusantara && git config core.sshCommand "ssh -i ~/.ssh/kn_deploy -o IdentitiesOnly=yes" && git remote set-url origin git@github.com:pandeyoga/KNHOST.git
```

```bash
cd /opt/kainnusantara && git fetch origin main && echo berhasil
```

Saat ditanya apakah percaya pada `github.com`, cocokkan sidik jarinya dengan daftar resmi GitHub, lalu ketik `yes`.
