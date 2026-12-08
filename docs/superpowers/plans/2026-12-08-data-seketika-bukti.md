# Bukti data seketika — tahap 1a: uji dua sesi & beban kecil (DS-T14)

Rencana: `docs/superpowers/plans/2026-12-08-data-seketika.md` Task 14, Step 1 dan Step 2 (putusan pengendali 14, tahap 1a).
Spec (otoritas): `docs/superpowers/specs/2026-12-08-data-seketika-design.md` §2 (≤ 2 dtk p95), §8-5, §8-7.
Suite penuh, gate (Step 3), dan dokumentasi (Step 4) **belum** dijalankan di sini; itu tahap berikutnya pada pohon akhir.
Layar SO dan Pusat Persetujuan (langkah 1–2 rencana) belum menyala di tahap ini, jadi diganti langkah notifikasi & transfer.

Hasil ditulis apa adanya. Yang merah tetap merah.

Gelombang perbaikan ulasan akhir (DS-FR, 8 Des): penilaian langkah 3 dan 3b ditinjau ulang (§2a), batasan uji beban
dinyatakan (§3), dan penelusuran penulisan di luar HTTP disalin ke berkas ini (§6). Skrip dua sesi diubah sesuai
putusan, tetapi uji dua sesi dan uji beban **tidak** dijalankan ulang di gelombang ini; keduanya dijalankan lagi bersama
suite penuh pada pohon akhir. Angka di §2–§3 tetap angka putaran 8 Des (skrip lama).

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
| 3 restart: `docker compose -f docker-compose.dev.yml restart backend` → B "Menyambung ulang…" lalu "Langsung" — ukuran lama: sejak restart diminta (kini informasi) | **GAGAL 49449** | **GAGAL 46074** | **GAGAL 49133** | ≤ 40000 ms (keliru, putusan 15) |
| 3 restart — ukuran putusan 15: "Langsung" − backend menjawab lagi (§2a) | **OK 3214** | **OK 9920** | **OK 16965** | ≤ 38000 ms |
| 3b transfer diulang sesudah restart — **dari muat ulang resync, bukan sinyal** (§2a) | 288 (resync) | 354 (resync) | 474 (resync) | ≤ 2000 ms |
| 4 PT lain: C (hanya ent_kanda) di layar Transfer; A membatalkan transfer ent_ksc → permintaan `GET /api/transfers` dari C dalam 3 dtk | **OK 0 permintaan** (kontrol B 968 ms) | **OK 0** (kontrol B 952 ms) | **OK 0** (kontrol B 966 ms) | 0 permintaan |

Status skrip per putaran: `TIDAK LULUS — 4/5 langkah OK` (langkah 3 merah dengan ukuran lama). Dengan ukuran putusan 15
langkah 3 hijau di ketiga putaran; langkah 3b yang tercatat tidak membuktikan jalur sinyal sesudah restart (§2a).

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

### 2a. Penilaian ulang langkah 3 dan 3b (ulasan akhir B4)

- **Langkah 3 — batas restart (putusan 15).** Batas 40 dtk sejak restart diminta keliru: spec §5.5 menetapkan jeda
  sambung ulang 1, 2, 5, 10, 30 dtk (±20 %), jadi "Langsung" pulih paling lambat satu jeda terpanjang (30 dtk × 1,2 =
  36 dtk) sesudah backend siap, ditambah ±2 dtk resolusi probe skrip. Ukuran baru = `live.t − tNaik` (sejak backend
  menjawab `GET /api/` lagi) terhadap **38000 ms**; waktu total sejak restart tetap dicetak sebagai informasi (lama start
  backend dev 30–45 dtk tidak dinilai). Ketiga putaran lama **lulus** dengan ukuran ini: **3,2 / 9,9 / 17,0 dtk** (baris
  "Langsung − backend menjawab" di tabel rincian langkah 3).
- **Langkah 3b — berasal dari resync, bukan sinyal.** Angka 288–474 ms lebih cepat dari jendela gabung (250 + 600 ms).
  Sesudah "Langsung", klien memuat ulang layar karena `hello` resync (digabung 600 ms). Skrip lama hanya menunggu B
  `tenang` (tidak ada permintaan selama 2 dtk), yang bisa selesai sebelum GET resync itu berangkat; A lalu menulis, dan
  jawaban GET resync yang menyusul sudah memuat baris baru. Jadi hasil 3b yang tercatat **berasal dari muat ulang
  resync**; jalur sinyal sesudah restart belum terbukti oleh putaran ini (jalur sinyal sebelum restart terbukti di
  langkah 2).
- **Perubahan skrip** (`scripts/uji_seketika/dua_sesi.js`): `BATAS_SAMBUNG_MS = 38000` dinilai terhadap `live.t − tNaik`
  (`rinci.total_ms` = informasi); `tungguResync` menunggu `GET /api/transfers` resync sesudah "Langsung" terlihat lalu B
  tenang, baru A menulis untuk 3b (bila GET resync tidak terlihat dalam 10 dtk: dicatat, lalu ±1,5 dtk + `tenang`).
  Belum dijalankan ulang — lihat kepala berkas.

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

Batasan uji beban (ulasan akhir B4), dinyatakan terang:
- **Tulisan sebagian besar no-op.** `read-all` pertama menandai semua notifikasi admin terbaca; ±1199 tulisan berikutnya
  tidak mengubah apa pun di DB. Semuanya tetap 2xx, jadi jalur sinyal (middleware → hub → 50 aliran) memang dibebani,
  tetapi beban tulis DB tidak.
- **Satu pengguna, satu topik milik-sendiri.** Ke-50 aliran memakai token admin yang sama, dan `notifications` adalah
  topik milik pelaku (`own_only`). Penyaringan cakupan lintas pengguna/PT dan topik lain tidak dibebani.
- **Tanpa layar.** Tidak ada layar yang terbuka, jadi angka "GET tambahan" spec §8-7 **belum terukur**. Permintaan susulan
  layar hanya dicatat per langkah di §2, tidak di bawah beban.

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

   **Keputusan pengendali (putusan 15):** diukur dari saat backend siap, batas 38 dtk; ketiga putaran lulus (3,2 / 9,9 /
   17,0 dtk). Kode tidak diubah; skrip disesuaikan (§2a).

   Reproduksi: `bash scripts/uji_seketika/jalankan_dua_sesi_docker.sh`, lihat langkah `[3]`.
2. Langkah 1, 2, 3b, dan 4 hijau di ketiga putaran. Waktu langkah 1, 2, dan kontrol langkah 4 stabil 938–971 ms. Angka
   ini sesuai susunan rancangan: gabung server 250 ms + jeda gabung klien 600 ms + satu GET. Cadangan terhadap batas
   2 dtk ±1 dtk.
3. Langkah 3b konsisten lebih cepat (288–474 ms) daripada jumlah jendela gabung (250 + 600 ms). Barisnya tersorot (muat
   ulang diam lewat `useLive`), tetapi muat ulang itu adalah **resync** sesudah "Langsung", bukan sinyal tulisan A (§2a).
   Skrip kini menunggu GET resync dulu; 3b dinilai ulang pada putaran berikutnya.
4. Beban kecil: overflow 0, semua tulisan 200, tidak ada koneksi putus. Selisih p95 seperti di §3: +44,2 ms terhadap
   proses berbeda jenis, +1,3 ms terhadap proses sejenis. Batasannya (tulisan no-op, satu pengguna/topik milik-sendiri,
   tanpa layar → "GET tambahan" §8-7 belum terukur) ada di §3.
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

## 6. Penelusuran penulisan di luar HTTP (spec §5.2-2)

Disalin dari laporan DS-T5 (Step 4b, area gudang tahap 1; laporan itu tidak di-commit). Spec §5.2-2 meminta builder
menelusuri job penjadwal dan tulisan latar lalu mencatat temuannya.

| Job / tulisan latar | Mengubah data gudang tahap 1? | Perlu publish? |
|---|---|---|
| `reservation_expiry` → `inventory_service.expire_old_reservations` → `_kedaluwarsakan` | Ya: `release_order_rolls` mengembalikan roll ke `available` (stok, roll, reservasi panjang, `inventory_movements`). Pesanan jadi `expired`, persetujuan menunggu ditutup | **Ya, DITAMBAHKAN** (spec §5.2-2 menyebut kedaluwarsa reservasi): `_sinyal_kedaluwarsa(order)` → topik `sales-orders`, `approvals`, `wms`, `inventory`, PT pesanan. Uji `test_job_kedaluwarsa_reservasi_bersinyal_pt_pesanan` |
| `rfid_gate_txn_retry` + pekerja latar `gate_txn_service` (`kick`→`_spawn`→`loop.create_task(_drain)`, sapuan awal `schedule_startup_sweep`) | Ya: gate IN mencatat tiba Putaway (`confirm_arrival_trip`) dan terima transfer (`transfer_receipt_service.receive`) di latar. `/api/rfid/v2/events` dikecualikan middleware | **Perlu, TIDAK ditambahkan** (putusan 6): spec §11-10 dan §2 ("Tahap 1 tidak menyentuh … gate"); layar terkejar polling cadangan. Pekerja terpisah (`KN_GATE_TXN_INPROCESS=0`, `scripts/gate_txn_worker.py`) berjalan di proses lain dan tidak bisa memakai hub dalam proses |
| `ops_stalled` (`alert_service.job_ops_stalled`) | Tidak (hanya membaca `wms_tasks`; notifikasi lewat `reminder_policy.notify` → `create_notification`) | Tidak; lonceng sudah bersinyal dari `create_notification` |
| `event_scan` (`generate_system_notifications`) | Tidak (hanya notifikasi, termasuk "reservasi mendekati kedaluwarsa") | Tidak (lewat `create_notification`) |
| `po_arrival`, `backorder_ready` (`alert_ops_service`) | Tidak (hanya notifikasi) | Tidak (lewat `create_notification`) |
| `printer_stuck_watch` | Tidak (docstring: "TIDAK mengubah antrean"; notifikasi) | Tidak |
| `rfid_reader_health_watch` | Tidak (status kesehatan reader `rfid_v2_health`, bukan layar tahap 1; notifikasi) | Tidak |
| `rfid_evidence_retention` | Tidak (arsip/hapus bukti mentah gate) | Tidak |
| `inventory_drift_watch` | Tidak (membandingkan GL vs fisik, tanpa jurnal; notifikasi) | Tidak |
| `ai_snapshot_daily` (`analytics_snapshots`) | Tidak (tabel fakta analitik `fact_stock_daily`, bukan layar tahap 1) | Tidak |
| `server.py` `_gm.refresh_forever()` (create_task) | Tidak (hanya memuat ulang master grade ke memori) | Tidak |
| `turn_notification_service` `loop.create_task(_safe_check)` / `turn_scan` | Tidak ada data gudang (`turn_marks` + notifikasi) | Tidak untuk gudang. Catatan untuk 1b/lonceng: penutupan notifikasi (`resolve_action`, `escalation_service` update_many) tidak lewat `create_notification`, jadi jumlah belum-dibaca yang turun tidak bersinyal |
| `export_center`, `ocr_sample_service`, `web_push_service` (create_task) | Tidak (ekspor, OCR, push) | Tidak |

Bukti pencarian (DS-T5):
- `grep create_task|ensure_future|BackgroundTasks|add_task(|run_in_executor|to_thread` di `routers/`, `services/`, akar
  backend;
- `grep threading.|Thread(`: kosong;
- `grep def job_` di layanan transfer/putaway/opname/cek muat/wms/outbound/roll: kosong;
- semua notifikasi lewat satu `db.notifications.insert_one`, yaitu di `create_notification`.

Di luar cakupan Step 4b gudang (dicatat untuk tahap 1b): alur SO/pengiriman/persetujuan/antar-PT, dan penutupan
notifikasi oleh job (lihat baris `turn_notification_service`).
