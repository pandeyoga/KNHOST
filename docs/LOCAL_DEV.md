# Development Lokal — Windows + Docker Desktop

Stack: **FastAPI** (Python 3.11) · **React** CRA/craco (Node 20, Yarn 1) · **MongoDB 7**.
Semua jalan di Docker, jadi Python/Node tidak wajib terpasang di Windows.
Produksi/VPS tetap memakai `deploy/docker-compose.yml` (lihat `docs/DEPLOY_VPS.md`).

| Layanan | Alamat | Catatan |
|---|---|---|
| Frontend (hot reload) | http://localhost:3000 | `craco start` |
| Backend API | http://localhost:8001/api/ | `uvicorn --reload` |
| MongoDB | mongodb://localhost:27017 | DB `test_database` |

Login demo (sesudah seed): `admin@kainnusantara.id` / `demo12345` — **satu sandi untuk semua akun seed**
(`manager@`, `salesadmin@`, `finance@`, `sales@`, `warehouse@`, `wh.admin@`, `qc@` … `@kainnusantara.id`),
sama dengan tombol login cepat di layar masuk (tampil hanya bila `REACT_APP_KN_DEMO_DATA=true`). Sumber: `backend/scripts/demo_api.py` `DEMO_PASSWORD`.

---

## Persiapan sekali saja

1. **Docker Desktop** menyala (engine WSL 2). Cek: `docker version`.
2. **Line ending LF.** Script `.sh` dijalankan di container Linux; CRLF membuatnya gagal
   (`$'\r': command not found`). Di repo ini:
   ```bash
   git config core.autocrlf input
   ```
   Bila file di working tree masih CRLF (cek `git ls-files --eol scripts/gate.sh` → `w/crlf`),
   pada working tree yang **bersih** jalankan `git rm --cached -r -q .` lalu `git reset --hard`.
   Di VS Code set `"files.eol": "\n"`.
3. **Berkas env** (di-.gitignore — buat manual):

   `backend/.env`
   ```
   MONGO_URL=mongodb://localhost:27017
   DB_NAME=test_database
   CORS_ORIGINS=http://localhost:3000
   SESSION_COOKIE_SECURE=false
   SESSION_COOKIE_SAMESITE=lax
   PUBLIC_APP_URL=http://localhost:3000
   REACT_APP_BACKEND_URL=http://localhost:8001
   KN_DEMO_DATA=true
   SEED_DEMO_ENABLED=true
   TZ=Asia/Jakarta
   # OPENAI_API_KEY=      (opsional: Tanya KN / OCR)
   # GEMINI_API_KEY=
   # KN_SECRETS_KEY=      (opsional: kunci Fernet untuk rahasia terenkripsi di DB — lihat catatan di bawah)
   ```
   `frontend/.env`
   ```
   REACT_APP_BACKEND_URL=http://localhost:8001
   REACT_APP_KN_DEMO_DATA=true
   WDS_SOCKET_PORT=3000
   ENABLE_HEALTH_CHECK=false
   ```
   Kenapa nilai-nilai ini penting:
   * `CORS_ORIGINS` wajib eksplisit — backend **menolak start** bila kosong atau `*`.
   * `SESSION_COOKIE_SECURE=false` — tanpa ini cookie login tidak tersimpan di `http://`.
   * `DB_NAME=test_database` — banyak script lama memakai nama ini.
   * `KN_DEMO_DATA=true` — akun awal bersandi `demo12345` (bukan sandi acak).
   * `REACT_APP_KN_DEMO_DATA=true` (layar; `docker-compose.dev.yml` sudah mengisinya) — menampilkan tombol masuk cepat. Bawaannya
     mati, dan jalur pasang (`deploy/`) tidak mengisinya. Penandanya dibaca saat layar dibangun, bukan saat dijalankan.
   * `KN_SECRETS_KEY` (KP-T8) — satu kunci untuk SEMUA rahasia yang dikirim ke pihak luar (kunci penyedia AI, token
     WhatsApp): disimpan berawalan `enc:v1:` (`backend/services/secret_box.py`). Tanpa variabel ini rahasia disimpan
     polos dan layar Integrasi menampilkan peringatan "Kunci enkripsi server belum dipasang"; dengan variabel ini rahasia
     polos lama dibungkus saat pertama dibaca. Kunci dibuat sekali, mis.
     `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`, lalu dicadangkan —
     kunci hilang = rahasia terbungkus tidak terbaca (isi ulang di layar). Token mesin absen dan kunci perangkat RFID
     tidak memakai kunci ini (disimpan sebagai hash). Untuk dev cukup dikosongkan; memasang di server produksi = pemilik.

## Menjalankan

```bash
docker compose -f docker-compose.dev.yml up -d --build
docker compose -f docker-compose.dev.yml ps
```
Build pertama ±5–15 menit (pip + yarn). Kompilasi pertama frontend ±1–3 menit — pantau:
`docker compose -f docker-compose.dev.yml logs -f frontend` sampai muncul `Compiled`.

**Isi data acuan** (dipakai sesi development & reviewer; ±5 menit; MENGHAPUS isi DB lokal):
```bash
bash scripts/dev_restore_demo.sh
```
Jalankan dari root repo lewat Git Bash. Lalu buka http://localhost:3000. Alternatif data contoh
lama yang lebih kecil: `docker compose -f docker-compose.dev.yml exec backend python /app/seed_realistic.py`
(±10 menit; data Interco & SPK printing tidak ikut).

> **Git Bash:** path `/app/...` diubah otomatis menjadi path Windows
> (`can't open file '/app/backend/C:/Program Files/Git/app/...'`). Jalankan
> `export MSYS_NO_PATHCONV=1` sekali per terminal, atau pakai PowerShell.

**Mencoba alur kirim** (sales sampai barang diterima toko): satu perintah persiapan dan panduannya ada di `docs/panduan/COBA_ALUR_KIRIM.md`.

## Perintah harian

| Tujuan | Perintah |
|---|---|
| Nyalakan | `docker compose -f docker-compose.dev.yml up -d` |
| Matikan (data tetap) | `docker compose -f docker-compose.dev.yml down` |
| Log backend / frontend | `docker compose -f docker-compose.dev.yml logs -f backend` |
| Shell di backend | `docker compose -f docker-compose.dev.yml exec backend bash` |
| Restart backend (bootstrap ulang) | `docker compose -f docker-compose.dev.yml restart backend` |
| Cek integritas data | `docker compose -f docker-compose.dev.yml exec backend python /app/scripts/verify_data_integrity.py` |
| Cek indeks unik keuangan wajib (baca-saja, PK-14) | `docker compose -f docker-compose.dev.yml exec backend python /app/scripts/check_required_indexes.py` |
| Hapus SEMUA data (DB kosong) | `docker compose -f docker-compose.dev.yml down -v` lalu `up -d` + seed |

Di dalam container backend, repo ada di **`/app`** — persis seperti lingkungan Emergent,
jadi script dan dokumen yang menyebut `/app/...` tetap berlaku. Yang **tidak** berlaku:
`supervisorctl` (ganti dengan `docker compose ... restart backend`) dan
`scripts/rebuild_frontend.sh` (dev server sudah hot reload).

## Data seketika (SSE)

Layar web dan handheld menerima sinyal perubahan lewat SSE (`GET /api/live`, handheld `GET /api/handheld/live`) lalu
memuat ulang data yang terdampak tanpa tindakan pengguna. Untuk pengembang:

* **Backend dev harus satu proses uvicorn.** Hub sinyal (`backend/services/live_bus.py`) hidup di dalam proses; bila
  dijalankan dengan `--workers` > 1, pelanggan terbelah antar proses dan sinyal tidak sampai ke semua layar. Setelan
  multi-proses butuh Redis atau koleksi Mongo ber-batas (capped) — proyek terpisah, bukan bagian fitur ini.
* **Saklar mati:** env `KN_LIVE=0` mematikan sinyal (bawaan menyala). Klien otomatis kembali ke polling.
  `KN_LIVE` dibaca dari lingkungan proses, jadi mengubahnya butuh restart kontainer backend.
* **Reload tidak melihat suntingan dari Windows** (`uvicorn --reload`): jalankan
  `docker compose -f docker-compose.dev.yml restart backend`. Aliran terbuka tidak lagi menahan restart (ada kait
  shutdown uvicorn yang menutup semua aliran dengan `event: bye`, `reason: "restart"`).
* **Memantau:** `GET /api/live/status` (butuh izin `settings.view`) menampilkan koneksi per jenis, sinyal per menit, dan antrean penuh.
  Mengintip aliran mentah:
  ```bash
  curl -N -H "Authorization: Bearer <token>" http://localhost:8001/api/live
  ```
  Lalu ubah data dari layar lain; muncul `event: change` (dan baris `: ping` tiap 20 dtk).
* Rancangan: `docs/superpowers/specs/2026-12-08-data-seketika-design.md`; rencana kerja:
  `docs/superpowers/plans/2026-12-08-data-seketika.md`.

## Dependency berubah

* `backend/requirements.txt` berubah → `docker compose -f docker-compose.dev.yml up -d --build backend`
* `frontend/package.json` berubah → salin lock terbaru ke `deploy/frontend-yarnlock.txt`, lalu
  ```bash
  docker compose -f docker-compose.dev.yml build frontend
  docker compose -f docker-compose.dev.yml rm -sf frontend
  docker volume rm kn-dev_fe_node_modules
  docker compose -f docker-compose.dev.yml up -d frontend
  ```
  (`node_modules` disimpan di volume; volume lama harus dibuang supaya terisi dari image baru.)

## Masalah umum

| Gejala | Penyebab / obat |
|---|---|
| Backend restart terus, log `CORS_ORIGINS wajib di-set` | `backend/.env` belum ada / `CORS_ORIGINS` kosong |
| Login sukses tapi langsung terlempar ke halaman login | `SESSION_COOKIE_SECURE` bukan `false` |
| `bad interpreter` / `$'\r': command not found` | file `.sh` ber-CRLF — lihat Persiapan langkah 2 |
| COA / satuan / kategori biaya kosong | backend start sebelum Mongo siap → `restart backend` |
| Perubahan kode tidak ter-reload | pastikan `WATCHFILES_FORCE_POLLING` / `WATCHPACK_POLLING` aktif (sudah di compose) |
| Backend tidak mau mulai, log `INDEKS WAJIB BELUM TERPASANG` | indeks unik keuangan wajib (PK-14) tidak bisa dibuat — biasanya ada data kembar. Jalankan `scripts/check_required_indexes.py` dan kueri pencari di log; **jangan** menghapus data sendiri, serahkan hasilnya ke pemilik data. Darurat/uji saja: `KN_REQUIRED_INDEX_MODE=warn` (galat ditulis ke log, aplikasi tetap mulai) |
| Port 3000/8001/27017 bentrok | matikan proses lain di port itu, atau ubah sisi kiri `ports:` di compose |
