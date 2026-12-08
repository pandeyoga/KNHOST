# Bukti data seketika — tahap 1a: uji dua sesi & beban kecil (DS-T14)

Rencana: `docs/superpowers/plans/2026-12-08-data-seketika.md` Task 14, Step 1 dan Step 2 (putusan pengendali 14, tahap 1a).
Spec (otoritas): `docs/superpowers/specs/2026-12-08-data-seketika-design.md` §2 (≤ 2 dtk p95), §8-5, §8-7.
Suite penuh, gate (Step 3), dan dokumentasi (Step 4) **belum** dijalankan di sini; itu tahap berikutnya pada pohon akhir.
Layar SO dan Pusat Persetujuan (langkah 1–2 rencana) belum menyala di tahap ini, jadi diganti langkah notifikasi & transfer.

Hasil ditulis apa adanya. Yang merah tetap merah.

## 1. Lingkungan & HEAD

| Hal | Nilai |
|---|---|
| Tanggal | 8 Des 2026, ±21.08–21.25 WIB |
| HEAD | `59a0eef0`. Kode produk sama dengan `e0c718ff` (DS-T9); dua commit sesudahnya hanya dokumentasi |
| Backend | `kn-dev-backend-1` (uvicorn `--reload`, satu proses kerja, DB `test_database`). Di-restart sekali sebelum uji supaya menjalankan HEAD |
| Frontend | `kn-uji-frontend` (dev server CRA, me-mount `frontend/` repo). Bundelnya memanggil `http://localhost:8063` (REACT_APP_BACKEND_URL kontainer itu). Di kontainer uji, port 8063 **diteruskan ke `kn-dev-backend-1`**, jadi peramban B/C, API pelaku A, dan restart memakai backend yang sama (bukan `kn-uji-backend`) |
| Runner | image `kn-uji-pw:1` (Node 22, Playwright 1.49.1, mongosh) di jaringan `kn-dev_default`; Chromium headless, `visibilityState=visible` |
| Akun | A `admin@` (menulis lewat API web), B `manager@` (peramban 1), C `warehouse.soreang@` (peramban 2). C adalah akun benih yang **hanya** ditugaskan di `ent_kanda` (dicek dari DB setiap putaran), jadi tidak ada akun baru yang dibuat |
| Data tulis | PT `ent_ksc`. Roll tersedia di `wh_jakarta`, gudang tujuan `wh_0045169e8151` (Rancamalang · Transit, bersama, tanpa aturan) |

Catatan lingkungan: di awal sesi, kompilasi dev server `kn-uji-frontend` sedang galat. `index.css` gagal dibangun karena
Tailwind memindai berkas uji `zzProbeQuiet.test.js` yang sudah dihapus, sehingga bundel melempar galat saat dimuat.
Kompilasi ulang dipicu dengan `touch frontend/src/index.css` (hanya waktu ubah, isi tidak berubah). Sesudah itu bundel
bersih dan memuat kode seketika HEAD (`live-status`, `useFreshIds`).

Cara mengulang:

```bash
export MSYS_NO_PATHCONV=1
bash scripts/uji_seketika/jalankan_dua_sesi_docker.sh          # hasil: .work/uji_seketika/dua_sesi.json
docker exec kn-dev-backend-1 python /app/scripts/uji_seketika/beban.py --api http://127.0.0.1:8001/api \
  --label nyala --out /app/.work/uji_seketika/beban_nyala.json
# tanpa sinyal: backend kedua di port 8011 (tanpa penjadwal supaya job tidak jalan dua kali)
docker exec -d -w /app/backend kn-dev-backend-1 sh -c 'echo $$ > /tmp/kn_beban.pid; export KN_LIVE=0 KN_DISABLE_SCHEDULER=1; exec uvicorn server:app --host 127.0.0.1 --port 8011 > /tmp/kn_beban_8011.log 2>&1'
docker exec kn-dev-backend-1 python /app/scripts/uji_seketika/beban.py --api http://127.0.0.1:8011/api \
  --label mati --out /app/.work/uji_seketika/beban_mati.json
docker exec kn-dev-backend-1 sh -c 'kill $(cat /tmp/kn_beban.pid)'
```

## 2. Hasil dua sesi (`scripts/uji_seketika/dua_sesi.js`)

Waktu diukur dari jawaban simpan A diterima sampai layar B berubah. Penunggu di halaman dipasang sebelum A menyimpan dan
memeriksa DOM tiap 25 ms. Tidak ada `page.reload` di dalam langkah. Setiap langkah juga mengecek navigasi bingkai utama
selama langkah, dan hasilnya 0 di semua langkah.

Uji dijalankan tiga putaran berurutan. Putaran 3 memakai skrip final (yang di-commit). Putaran 1–2 memakai versi sebelum
tiga tambahan kecil: ulang GET sekali bila soket keep-alive basi sesudah restart, jam kontainer dari `docker inspect`,
dan daftar permintaan susulan layar. Logika langkah dan cara ukurnya sama.

| Langkah | Putaran 1 | Putaran 2 | Putaran 3 | Batas |
|---|---|---|---|---|
| 1 notifikasi: A menugaskan To-do ke B → lonceng B 36 → 37 | **OK 971** | **OK 951** | **OK 966** | ≤ 2000 ms |
| 2 transfer: B di Operasi Gudang › Transfer; A `POST /api/transfers` (ent_ksc) → baris baru di B (tersorot `kn-live-fresh`) | **OK 965** | **OK 938** | **OK 942** | ≤ 2000 ms |
| 3 restart: `docker compose -f docker-compose.dev.yml restart backend` → B "Menyambung ulang…" lalu "Langsung" | **GAGAL 49449** | **GAGAL 46074** | **GAGAL 49133** | ≤ 40000 ms |
| 3b transfer diulang sesudah restart | **OK 288** | **OK 354** | **OK 474** | ≤ 2000 ms |
| 4 PT lain: C (hanya ent_kanda) di layar Transfer; A membatalkan transfer ent_ksc → permintaan `GET /api/transfers` dari C dalam 3 dtk | **OK 0 permintaan** (kontrol B 968 ms) | **OK 0** (kontrol B 952 ms) | **OK 0** (kontrol B 966 ms) | 0 permintaan |

Status skrip per putaran: `TIDAK LULUS — 4/5 langkah OK` (langkah 3 merah).

Rincian langkah 3 (ms sejak runner diminta restart):

| | Putaran 1 | Putaran 2 | Putaran 3 |
|---|---|---|---|
| B "Menyambung ulang…" | 1158 | 1225 | 1070 |
| backend berhenti menjawab | 2368 | 2370 | 2349 |
| kontainer lama berhenti / baru mulai (`docker inspect`) | — (belum dicatat) | 3157 / 3524 | 2818 / 3262 |
| backend menjawab lagi (`GET /api/`) | 46235 | 36154 | 32168 |
| B "Langsung" | **49449** | **46074** | **49133** |
| "Langsung" − backend menjawab | 3214 | 9920 | 16965 |

Rincian lain:
- Langkah 4. C tidak membuat permintaan `/api/` apa pun dalam jendela itu, bukan hanya `/api/transfers`. Kontrol diam
  3 dtk sebelum tulisan juga 0 permintaan, jadi hitungannya tidak tertutup polling. Penanda C "Langsung" dicek sebelum
  langkah, dan B menerima sinyal tulisan yang sama (baris berubah ±960 ms).
- Permintaan susulan di layar B (putaran 3, jendela 1,5 dtk sesudah deteksi):
  - langkah 1: `GET /api/notifications` + `GET /api/notifications/unread-count`;
  - langkah 2: satu `GET /api/transfers`;
  - langkah 3b: `GET /api/transfers` + lima GET lain (`/auth/me`, `/roles`, `/finance/posting-failures/count`,
    `/notifications`, `/notifications/unread-count`). Tiga yang pertama adalah polling 60 dtk yang sudah ada
    (`useSessionSync`, `CoreWidgets`). Asal muat ulang lonceng di jendela itu tidak dipastikan.
- Waktu simpan A (jawaban API): 93–223 ms.

## 3. Hasil beban (`scripts/uji_seketika/beban.py`)

Beban: 50 aliran `GET /api/live` (httpx, token admin) + 20 tulisan/dtk `POST /api/notifications/read-all` selama 60 dtk.
Tulisan dijadwalkan terbuka (satu tiap 50 ms). Pembangkit beban berjalan di kontainer yang sama dengan backend, dan
kondisi ini sama di semua putaran.

Rencana menyebut `POST /api/notifications/mark-all-read`, tetapi rute itu tidak ada. Rute sebenarnya
`POST /api/notifications/read-all` (`backend/routers/notifications.py`), dan itu yang dipakai.

| Putaran | Proses | Tulisan 200 | p50 | **p95** | p99 | maks | `signals_per_min` (akhir) | `overflow` | event `change`/aliran |
|---|---|---|---|---|---|---|---|---|---|
| nyala | 8001, backend dev normal (`--reload`, penjadwal aktif) | 1200/1200 | 28,8 | **70,2** | 142,7 | 414,6 | 207 | 0 (tetap 0) | 208 |
| nyala ulang (sudah hangat) | 8001, sama | 1200/1200 | 36,3 | **72,9** | 169,9 | 417,2 | 206 | 0 | 207 |
| mati | 8011, `KN_LIVE=0`, tanpa `--reload`, `KN_DISABLE_SCHEDULER=1` | 1200/1200 | 20,3 | **26,0** | 39,2 | 282,6 | 0 | 0 | 0 (50 aliran menerima `bye disabled`) |
| kontrol nyala | 8011, `KN_LIVE=1`, proses sama dengan "mati" | 1200/1200 | 21,0 | **27,3** | 49,5 | 350,2 | 207 | 0 | 208 |

(semua waktu dalam ms; laju tercapai 20,02 tulisan/dtk di semua putaran)

Selisih p95, dicatat apa adanya:
- nyala (8001) − mati (8011) = **+44,2 ms** (70,2 vs 26,0). Pembandingan ini yang diminta rencana. Kedua proses berbeda
  jenis: 8001 memakai `--reload` (proses kerja anak dan pemantau berkas WatchFiles yang mem-polling folder bind mount
  Windows) dan penjadwal aktif, sedangkan 8011 tidak.
- kontrol nyala (8011) − mati (8011) = **+1,3 ms** (27,3 vs 26,0). Jenis proses sama, yang berbeda hanya `KN_LIVE`.
- Tiap angka berasal dari satu putaran 60 dtk; derau antarputaran belum diukur (dua putaran 8001 berbeda 2,7 ms).

Lain-lain:
- Koneksi tetap 50 sepanjang uji. Tidak ada aliran yang ditutup server, dan tidak ada `bye` saat menyala.
- Gabung 250 ms bekerja: 1200 tulisan menjadi ±207 sinyal per menit.
- Semua sinyal tulisan jatuh di aturan 3 (entitas aktif), sesuai §5.4a.
- `ping` 0 karena aliran tidak pernah diam 20 dtk.
- Uji beban tidak membuka layar, jadi tidak ada "GET tambahan" dari layar di sini (§8-7). Permintaan susulan layar dicatat
  di §2.

## 4. Temuan

1. **Langkah restart merah di dev (3/3 putaran): "Langsung" pada 46–49 dtk, sedangkan batasnya 40 dtk.** Ini bukan cacat
   kode klien. Klien bekerja sesuai spec §5.5, tetapi angka batas rencana tidak cocok dengan jadwal jeda sambung ulang
   bila backend mati lebih dari ±22 dtk:
   - "Menyambung ulang…" muncul ±1,1 dtk sesudah restart diminta (`bye restart` diterima, berhenti bersih: kontainer keluar
     kode 0 dalam ±3 dtk).
   - Backend dev baru menjawab lagi 32–46 dtk sesudahnya (start proses ±29–43 dtk: `--reload`, impor dari bind mount
     Windows, benih awal).
   - Jeda sambung ulang 1, 2, 5, 10, lalu 30 dtk (±20 %) membuat percobaan ke-4 jatuh di ±14–22 dtk dan percobaan ke-5
     baru di ±38–58 dtk sesudah putus. Backend selalu belum siap di percobaan ke-4, jadi "Langsung" selalu jatuh di
     percobaan ke-5. Hasilnya 3,2 / 9,9 / 17,0 dtk sesudah backend menjawab.
   - Batas 40 dtk praktis hanya tercapai bila backend kembali sebelum percobaan ke-4 (±15–22 dtk sesudah restart
     diminta). Kalau kembali sesudahnya, percobaan ke-5 jatuh di ±39,5–58,7 dtk, sehingga lolos atau tidaknya bergantung
     pada acakan jeda. Waktu start backend produksi (tanpa `--reload`, kode di image) belum diukur.

   Keputusan untuk pengendali atau pemilik (tidak diubah di sini): batasnya dilonggarkan atau diukur dari saat backend
   siap, atau jeda percobaan ke-5 ditinjau.

   Reproduksi: `bash scripts/uji_seketika/jalankan_dua_sesi_docker.sh`, lihat langkah `[3]`.
2. Langkah 1, 2, 3b, dan 4 hijau di ketiga putaran. Waktu langkah 1, 2, dan kontrol langkah 4 stabil 938–971 ms. Angka
   ini sesuai susunan rancangan: gabung server 250 ms + jeda gabung klien 600 ms + satu GET. Cadangan terhadap batas
   2 dtk ±1 dtk.
3. Langkah 3b konsisten lebih cepat (288–474 ms) daripada jumlah jendela gabung (250 + 600 ms). Barisnya tetap tersorot,
   jadi yang terjadi memang muat ulang diam lewat `useLive`. Dari data yang dicatat, sebabnya tidak bisa dipastikan.
   Penilaian langkah tidak terpengaruh.
4. Beban kecil: overflow 0, semua tulisan 200, tidak ada koneksi putus. Selisih p95 seperti di §3: +44,2 ms terhadap
   proses berbeda jenis, +1,3 ms terhadap proses sejenis.
5. Rencana menyebut rute `POST /api/notifications/mark-all-read`, tetapi rute itu tidak ada. Yang dipakai
   `POST /api/notifications/read-all`.
6. Lingkungan: kompilasi `kn-uji-frontend` sempat rusak karena berkas uji yang terhapus (lihat §1). Bundel frontend dev
   itu menunjuk `localhost:8063`, jadi uji lain yang memakai kontainer ini perlu meneruskan port yang sama.

## 5. Data uji yang dibuat & dibersihkan

Semua per id; tidak ada hapus massal, dan `dev_restore_demo.sh` tidak dijalankan.

| Putaran | Dibuat | Dibersihkan |
|---|---|---|
| 1 | To-do `tdo_0d04eee2028a` (untuk B) → notifikasi `ntf_1ee390e3f6c9`; transfer `KSC/TRF-00001` `trn_ea8d5303068f` (roll `roll_f41e37f8b533`), `KSC/TRF-00002` `trn_5aa47161fb66` (roll `roll_d8556f792713`) | To-do dibatalkan lewat API (`batal`); notifikasi dihapus per id (tidak ada API hapus); kedua transfer dibatalkan lewat `DELETE /api/transfers/{id}` → `cancelled`, roll kembali `available` |
| 2 | To-do `tdo_62dc5fef3413` → `ntf_48992da36006`; `KSC/TRF-00003` `trn_7c735e60e51b`, `KSC/TRF-00004` `trn_9729d5e366e5` (roll yang sama) | sama; roll `available` |
| 3 | To-do `tdo_d396d4901b7c` → `ntf_9adef3108dbb`; `KSC/TRF-00005` `trn_a4cd1a8a5bed`, `KSC/TRF-00006` `trn_89fe3926a326` (roll yang sama) | sama; roll `available` |
| beban ×4 | status baca admin (`read_by`/`read`) berubah oleh `read-all` | dikembalikan per id oleh skrip (16 notifikasi pribadi + 48 siaran, tiap putaran) |

Yang sengaja tetap ada sebagai jejak, dengan alasan `UJI DS-T14 data seketika — abaikan`:
- 6 transfer berstatus `cancelled`, deret nomor `KSC/TRF-` maju sampai 00006;
- 3 To-do berstatus `batal`;
- riwayat status 2 roll (dipesan lalu dilepas) dan log audit.

Pemeriksaan akhir:
- lonceng B lewat API kembali 36, sama dengan awal (dicek di akhir putaran 2 & 3; putaran 1 dicek manual);
- sesi login B/C/A dari uji dua sesi dikeluarkan (`/auth/logout`);
- backend kedua di port 8011 sudah dihentikan (port menolak koneksi).

Backend `kn-dev-backend-1` di-restart 4× selama tugas ini: 1× awal + 1× per putaran.
