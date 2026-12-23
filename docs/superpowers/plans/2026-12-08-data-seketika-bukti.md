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

Verifikasi akhir pada pohon `86f2a713` (suite penuh sekali, gate `--quick` + `--ci`, pembanding per pelanggaran, uji dua
sesi ulang dengan skrip baru): **§7**. Uji beban tidak diulang.

Perluasan RFID seketika (spec §13, Task 16–18) pada pohon `05e64d53` (uji dua sesi RFID, uji beban 20 lintasan, uji pekerja
gerbang, `tests_mem` terarah, jest `rfid wms live`, tes host C5, gate `--quick` terisolasi): **§8**.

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

## 7. Verifikasi akhir (pohon 86f2a713)

Dijalankan 8 Des 22.40 – 9 Des 00.40 WIB. HEAD `86f2a713` di awal dan di akhir (tidak bergeser). Kode produk tidak
diubah. Pembanding "sebelum DS" = `d2ae06ff` (induk commit DS pertama `4b0f6723`). Hasil ditulis apa adanya.

**Ringkasan: ada 4 temuan merah yang berasal dari DS** (semuanya karena `GET /api/live` adalah aliran tanpa akhir atau
rute baru belum tercatat): 2 di `tests_mem` (satu uji macet dan dua uji gagal karena peta yang basi) dan 2 di gate (satu
penyapu macet dan satu baris `[EXC]` baru). Pembanding per pelanggaran tidak melihat keduanya (lihat §7.3). Sisanya
lingkungan atau sudah merah sebelum DS. Uji dua sesi **LULUS 5/5**.

### 7.1 `tests_mem` penuh (sekali)

Lingkungan: kontainer `kn-ds-uji`. `/app` dikosongkan lalu diisi `git archive 86f2a713` (`backend scripts frontend
middleware CODEBASE_MAP.md docs/audit/konfigurasi-peran-2026-11-13/bukti`) + `backend/.env`, sehingga sama persis dengan
HEAD dan tanpa sisa salinan lama. Perintah: `python -m pytest tests_mem -q -p no:cacheprovider -rfE` (`-n 2` dari
`pytest.ini`).

| | Nilai |
|---|---|
| Dikumpulkan | 5449 uji |
| Putaran penuh | **30 gagal · 5397 lulus · 3 skip · 3 xfail**, 3071 dtk. **16 tidak jalan**, lihat baris berikut |
| Macet | Kemajuan berhenti di 99 % pukul 23.17. Pekerja `gw0` terjebak di `test_PRT6_U2` (event loop menunggu tanpa akhir, CPU 0 %). Pekerja itu dihentikan (SIGKILL) pukul ±23.26 dan dicatat `F`. Pekerja pengganti dan `gw1` sesudahnya diam (`gw1` dihentikan ±23.29), dan pengendali xdist tidak berlanjut, jadi pengendali dihentikan dengan SIGINT pukul ±23.31 supaya ringkasan tercetak |
| 16 uji yang tidak jalan | Sisa modul `test_PRT6_layar_peran.py` sesudah U2 (5449 − 5433 tercetak = 16, sama persis dengan isi modul sesudah U2). Dijalankan terpisah tanpa U2: **17 passed** (U1 + 16) |
| Total efektif | 5413 lulus · 30 gagal · 3 skip · 3 xfail |

Setiap kegagalan dijalankan ulang sendiri sekali (`-n 0`) di HEAD dan di `d2ae06ff`:

| Kelas | Uji | Alasan singkat | Sendiri HEAD | Sendiri `d2ae06ff` |
|---|---|---|---|---|
| **DS** | `test_PRT6_layar_peran.py::test_PRT6_U2_sapuan_sopir_tanpa_kode_di_pesan_403` | Uji ini menyapu semua rute GET `/api/` dengan sesi Sopir, termasuk `GET /api/live`. Aliran SSE tidak pernah selesai di `ASGITransport`. Pengecualian SSE dari DS-T4 hanya dipasang di `sapuan_izin.py` (`LEWATI_PERSIS`), tidak di sapuan uji ini | **macet**: dihentikan `timeout 300` (291 dtk, rc 124) | lulus 12 dtk |
| **DS** | `test_G2C2_T5_sapuan_alat.py::test_SW06_peta_endpoint_izin_tidak_basi` | "peta basi": `GET /live/status` (`semua: settings.view`) belum ada di `frontend/src/features/__tests__/data/petaEndpointIzin.json`. Peta perlu dibangkitkan ulang (`scripts/audit_sales_roles_ux.py --ekspor-peta`); itu satu-satunya selisih | gagal | lulus |
| **DS** | `test_G3A_T6_panel_403.py::test_peta_endpoint_izin_tidak_basi` | Peta yang sama, selisihnya juga hanya `GET /live/status` | gagal | lulus |
| lingkungan | `test_PK33_atomisitas.py::test_PK33_U6_unit_selesai_merah`, `test_G3D_inventaris_penjaga.py::test_berkas_inventaris_sama_dengan_bangkitan` | `docs/blueprint/INDEKS_UNIT.md` dan `docs/dokumen/INVENTARIS_JENIS_DOKUMEN.md` belum disalin ke kontainer. Sesudah disalin (isi HEAD), lulus | lulus | — |
| sudah merah sebelum DS (25) | `test_PYT3_aturan_hitung.py` U9a/U10/U12, `test_PYT3_setara.py` ×2, `test_tz_dini_hari_wib.py::test_TZ17…`, `test_KB3_1_fondasi.py::test_KB3_1_U13…`, `test_G6A_T8_tagihan_berulang.py` ×11, `test_G6A_T9_jurnal_berulang.py` ×4, `test_G3C_FX_I4_override.py::…U1…`, `test_G6C_T8_lokasi_aset.py::…U4…`, `test_G4E_T6_berulang.py::test_lewat_tenggat_diberitahukan_ke_pemberi_sekali` | Pesan gagal yang sama di kedua pohon, mis. periode `2026-11` vs `2026-12`, "Tanggal kirim tidak boleh di masa lalu", `105000.0 == 210000`, `4321.0 == 1`, `409 == 200`. Banyak di antaranya menyebut bulan atau tanggal kalender, jadi kemungkinan bergantung pada tanggal hari ini; tidak diselidiki lebih jauh. G4E_T6 lulus bila dijalankan sendiri, tetapi gagal (`29 == 1`) bila satu modulnya dijalankan, dan perilaku ini sama di HEAD dan `d2ae06ff` | gagal (G4E_T6 sendiri: lulus) | gagal (sama) |

Uji DS (`test_DS1`–`test_DS5`) dan `test_KFT8_putaran_pengaturan.py` lulus di putaran penuh.

### 7.2 jest penuh (sekali)

`docker exec -e CI=true -w /app/frontend kn-uji-frontend yarn test --watchAll=false --maxWorkers=3`. Kontainer itu
me-mount `frontend/` pohon kerja, yang tidak berbeda dari HEAD.

- Putaran pertama dengan `--maxWorkers=6` **dihentikan** sesudah 439 dtk. Enam pekerja jest (±0,5–0,7 GB masing-masing)
  bersama dev server menghabiskan memori VM Docker (swap habis, load ±180, suite 60–240 dtk, `ENOMEM`). Bawaan perintah
  (19 pekerja) tidak dicoba karena alasan yang sama.
- Putaran dinilai (`--maxWorkers=3`, 456 dtk): **Test Suites 6 failed, 362 passed, 368 total · Tests 20 failed, 2935
  passed, 2955 total**.
- Kendala muat 35 suite (`cmdk`/`@radix-ui`) **tidak muncul**: 368 suite termuat semuanya.
- Keenam suite merah semuanya lingkungan. Pesannya `ENOMEM: not enough memory, scandir` (`kft2KunciPengaturan`,
  `mejaKonfirmasiPajak`, `mejaNamaTunggal`) atau `Exceeded timeout of 5000 ms` (`kft6JurnalDuaOrang`,
  `pk19SimulasiBayar`, `trial22Okt`). Masing-masing dijalankan ulang sendiri (`--maxWorkers=1`) dan **lulus semua**:
  5 + 4 + 6 + 8 + 1 + 17 = 41 uji.
- Suite DS lulus di putaran penuh: `liveWms`, `liveWmsLintasPt`, `useLive`, `useLiveAppSlices`, `useLiveList`,
  `usePagedListLive`, `liveClient`, `liveFetch`, `liveParse`, `liveTabs`.

### 7.3 Gate

`gate.sh` default/`--ci` menjalankan `seed_realistic`, sehingga gate **tidak** dijalankan pada DB dev. Kedua gate dijalankan
di tumpukan sementara yang terisolasi:
- `mongo:7` `kn-ds-gate-mongo` (`--memory 1g`, alias `mongo`) dan `kn-ds-gate-be` (image `kn-dev-backend`, `--memory 2500m`),
  keduanya di jaringan privat `kn-ds-gate-net`;
- kode = `git archive 86f2a713` (bukan bind mount), ditambah `backend/.env` dan `frontend/.env` dengan
  `MONGO_URL=mongodb://mongo:27017` dan `DB_NAME=kn_ds_gate_test`;
- DB diisi salinan `test_database` dev lewat `mongodump` baca-saja (205 koleksi, 139 591 dokumen);
- uvicorn tanpa `--reload` di 8001.

Kedua kontainer dan jaringannya sudah dihapus. Log: `docs/blueprint/garis-dasar-gate/2026-12-08_DS1a_gate_{quick,ci}.log`
(+ `_receipt.md`).

| Gate | Hasil | Pembanding status (`bandingkan_gate.py`, garis dasar PK-01) | Pembanding per pelanggaran (`bandingkan_pelanggaran_gate.py`, 15 Nov) |
|---|---|---|---|
| `--quick` | rc 1, 184 dtk · 14 FAIL / 72 PASS / 5 SKIP (PK-01: 16 FAIL; 15 Nov: 12 FAIL) | **1 lebih merah**: `guard:codebase_map SELF-TEST`. Hijau baru: `guard:atomic_claim` | **tidak ada pelanggaran baru**; hilang: `guard:auth_coverage` 26 → 7, `guard:entity_label` 2 → 1, `guard:page_tabs` 1 → 0 |
| `--ci` | rc 1, 745 dtk (termasuk 386 dtk macet, lihat bawah) · 43 FAIL / 112 PASS / 0 SKIP (PK-01: 43; 15 Nov: 39) | **5 lebih merah** (rincian di bawah). Hijau baru: `POC FASE E-4`, `audit_doc_refs`, `guard:atomic_claim` | **2 pelanggaran baru**, keduanya `guard:approval_queues` (bukan DS); hilang: lihat catatan |

Pelanggaran atau gate lebih merah, dipisah menurut asal:

| Asal | Temuan | Bukti |
|---|---|---|
| **DS** | `audit_entity_isolation` **macet** di `GET /api/live`. Sapuannya (`requests.get(..., timeout=30)`) tidak melewatkan `/api/live` (`SKIP_PAT`), sedangkan detak SSE tiap 20 dtk selalu lebih cepat dari batas baca 30 dtk. Proses dihentikan (SIGTERM) sesudah 386 dtk; gate mencatat FAIL rc 143 lalu berlanjut. Tanpa campur tangan, `gate.sh --ci` tidak akan selesai | Log uvicorn: `GET /api/live 200` tanpa akhir; proses berjalan 386 dtk, sedangkan di garis dasar 23 dtk. Dengan backend HEAD `KN_LIVE=0` (data sama), `audit_entity_isolation` **HIJAU, 0 kebocoran**, sama dengan `d2ae06ff`. Jadi satu-satunya akibat DS di sini adalah macet itu |
| **DS** | `audit_endpoint_sweep` mencatat baris baru `[EXC] /api/live` (*incomplete chunked read*). Baris `[EXC]` bukan baris `✗`, jadi tidak terlihat oleh pembanding per pelanggaran | Sapuan sendiri: HEAD 15 `[EXC]` (termasuk `/api/live`), `d2ae06ff` 17 `[EXC]` (tanpa `/api/live`); garis dasar 15 Nov 6. Baris "Server disconnected" lainnya muncul juga sebelum DS, jadi lingkungan/data |
| lingkungan | `guard:codebase_map SELF-TEST` (quick & ci): `gen_codebase_map.py` memanggil `git log`, sedangkan image `kn-dev-backend` tidak punya `git` (panggilan itu sudah ada sejak Oktober) | Dengan pengganti `git` sementara di PATH (hanya untuk satu perintah), uji-diri **HIJAU 6/6** |
| lingkungan | `config_roundtrip`: `mongomock-motor` tidak terpasang di image `kn-dev-backend` ("pasang mongomock-motor") | Uji yang sama (`test_KFT8_putaran_pengaturan.py`) lulus di `tests_mem` penuh §7.1 |
| bukan DS (data salinan dev) | `POC Cek Kenyataan Peran` (R2/R5: "Dewi Rahayu → kuasa_berlebih"), `POC FASE E-4 master berlapis` (kop surat Kanda Fabric), `POC FASE N` ("kotak FINANCE menerima 0 pesan stok kain") | Urutan yang sama (pulihkan DB → backend → `seed_realistic` → POC) di `d2ae06ff` gagal dengan pesan yang sama (bahkan R1/R9 ikut gagal) |
| bukan DS (`0c3142c1` [G6-B], 30 Nov) | `guard:approval_queues` +2: `makloon_orders.py::/api/makloon-orders/{mko_id}/steps/{seq}/service-invoice/approve` dan `/reject` tanpa antrean | `git log -S` rute itu → `0c3142c1`, leluhur `d2ae06ff` |

Catatan "hilang" di pembanding `--ci`: hanya `guard:auth_coverage` (26 → 7), `guard:entity_label` dan `guard:page_tabs`
yang betul-betul berkurang. Yang lain hilang karena penyapunya tidak sempat mencetak:
- `audit_entity_isolation` (2): dihentikan;
- `designer`/`finance`/`manager`/`sales`/`sales_admin`/`warehouse` (`audit_sales_roles_ux`): berhenti di awal karena akun
  sementara `md_quality` ditolak `401 Session tidak valid`. Hal yang sama terjadi di `d2ae06ff`, jadi lingkungan/data.

Jadi angka "hilang" pada kedua penyapu itu **bukan** perbaikan. `audit_doc_refs` (1) hilang karena gate itu hijau pada data
salinan dev; itu pemeriksaan data, bukan bukti perbaikan kode.

### 7.4 Uji dua sesi ulang (skrip baru)

`bash scripts/uji_seketika/jalankan_dua_sesi_docker.sh`, 9 Des 00.37–00.39 WIB. Backend dev di-restart sekali sebelumnya
(menjawab lagi sesudah 46 dtk) dan sekali lagi oleh langkah 3. Bundel `kn-uji-frontend` sehat (tanpa galat kompilasi; memuat
`live-status`, `kn-live-fresh`, `useStockBalances`), jadi tidak perlu di-*touch*. Satu putaran, tanpa ulangan:
**LULUS — 5/5 langkah OK**.

| Langkah | Hasil | Batas |
|---|---|---|
| 1 notifikasi (lonceng B 36 → 37) | **OK 913 ms** (simpan A 97 ms; susulan `GET /notifications` + `/unread-count`) | ≤ 2000 |
| 2 transfer (`KSC/TRF-00007` muncul di B, disorot) | **OK 963 ms** (simpan 274 ms; susulan satu `GET /transfers`) | ≤ 2000 |
| 3 restart: "Langsung" − backend menjawab (putusan 15) | **OK 18 062 ms**. "Menyambung ulang…" 2 249 ms; backend turun 3 469 ms; kontainer berhenti 4 269 / mulai 6 039 ms; menjawab lagi 40 744 ms; "Langsung" 58 806 ms sejak restart diminta (informasi) | ≤ 38 000 |
| 3b transfer sesudah restart (`KSC/TRF-00008`, disorot) | **OK 923 ms**. GET resync terlihat 604 ms sesudah "Langsung"; A baru menulis sesudah B tenang, jadi baris baru datang **dari sinyal** (≥ jendela gabung 250 + 600 ms). Susulan satu `GET /transfers` | ≤ 2000 |
| 4 PT lain (C hanya `ent_kanda`) | **OK, 0 permintaan** `GET /api/transfers` (dan 0 `/api/` lain) dari C dalam 3 dtk. Kontrol diam 0; kontrol B berubah 933 ms | 0 |

Navigasi bingkai utama di dalam langkah 0. Galat halaman B dan C 0.

Bersih-bersih: transfer `trn_b95017e1aada` dan `trn_eda63569719c` dibatalkan (`cancelled`), roll `roll_f41e37f8b533` dan
`roll_d8556f792713` kembali `available`, To-do `tdo_604c4508b7dd` → `batal`, notifikasi `ntf_dbe3e174627d` dihapus per id,
lonceng B kembali 36 (awal 36), sesi A/B/C dikeluarkan. Jejak yang tersisa sama polanya dengan §5: deret `KSC/TRF-` maju
sampai 00008 dan dua transfer `cancelled` bertanda `UJI DS-T14`.

### 7.5 Yang tidak bisa dijalankan apa adanya

- `tests_mem` penuh tidak selesai sendiri karena macet di `test_PRT6_U2` (DS). Dua pekerja dan pengendali dihentikan, lalu
  16 uji sisanya dijalankan terpisah (§7.1).
- Gate `--ci` hanya selesai karena `audit_entity_isolation` dihentikan setelah macet di `/api/live` (DS, §7.3).
- jest tidak bisa memakai jumlah pekerja bawaan karena memori VM Docker tidak cukup; `--maxWorkers=3` (§7.2).
- Gate dijalankan pada salinan data dev, bukan data acuan yang dipulihkan (`dev_restore_demo.sh` dilarang di tugas ini).
  Selisih POC di §7.3 berasal dari data itu dan sama di `d2ae06ff`.
- Uji beban §3 tidak diulang (bukan bagian tugas ini).

### 7.6 Perbaikan sapuan (aliran `/api/live` dikecualikan)

Sapuan rute yang menembak semua GET macet di aliran SSE tanpa ujung (`/api/live`, `/api/handheld/live`; detak 20 dtk).
Skrip uji/gate dikecualikan lewat jalur **persis** (`ALIRAN_SSE`), jadi `/api/live/status` tetap tersapu. Kode produk tidak
diubah. Berkas: `test_PRT6_layar_peran.py`, `scripts/audit_entity_isolation.py`, `scripts/entity_audit/audit_entity_isolation.py`,
`scripts/audit_endpoint_sweep.py`, `scripts/l01_field_leak_scan.py`; peta izin dibangkitkan ulang (hanya tambahan `GET /live/status`).

| Pemeriksaan | Hasil |
| --- | --- |
| RED: `test_PRT6_U2` sebelum perbaikan (`timeout 120`) | macet, rc 124 |
| GREEN: `test_PRT6_U2` sesudah | 1 lulus (15 dtk) |
| `test_PRT6_layar_peran` + `test_G2C2_T5_sapuan_alat` + `test_G3A_T6_panel_403` (`-n 0`) | 33 lulus |
| `audit_endpoint_sweep.py` terhadap backend dev | selesai 65 dtk, 982 rute GET, 0 5xx, tanpa macet |
| `audit_entity_isolation.get_paths()` | 620 jalur; `/api/live` dan `/api/handheld/live` tidak ada, `/api/live/status` ada |
| `audit_entity_isolation.py` penuh di dev | berhenti di awal: "Login demo gagal" (data dev tanpa akun seed); sapuan runtime tidak terjangkau. Bukan akibat perubahan ini |

## 8. Bukti perluasan RFID seketika (DS-T19, pohon 05e64d53)

Rencana: Task 19 (Bagian 5); spec §13. Dijalankan 9 Des 2026, 02.50–03.35 WIB. HEAD `05e64d53` di awal dan di akhir.
Kode produk **tidak** diubah; yang ditambah hanya skrip uji di `scripts/uji_seketika/`. Hasil ditulis apa adanya.

**Ringkasan.**

| Pemeriksaan | Hasil |
|---|---|
| Uji dua sesi RFID (`rfid_dua_sesi.js`), putaran dinilai | **LULUS 8/8**. Perubahan di layar lain 933–1255 ms (≤ 2000), semuanya lewat muat sinyal, bukan polling |
| Uji beban 20 lintasan (`rfid_beban.py`) | **LULUS**. Seri rapat 18 sinyal (0,9/lintasan); seri berjeda 60 sinyal (3,0/lintasan = batas, termasuk lintasan OUT ber-SJ); `overflow` +0 |
| `backend/tests/test_prep_h_gate_worker.py` (tumpukan terisolasi) | **7 lulus**, 0 "Task was destroyed but it is pending" (keluaran pytest dan log uvicorn). Putaran pertama 5 gagal karena prasyarat data, lihat §8.4 |
| `tests_mem` terarah (15 berkas) | **249 lulus**, 0 gagal (61,6 dtk) |
| jest `rfid wms live` (`--maxWorkers=3`) | **14 suite, 153 uji lulus** |
| Tes host C5 (`test-host.ps1`) | **207 PASS, 0 FAIL** |
| Gate `--quick` (tumpukan terisolasi) | rc 1, 177 dtk · 14 FAIL / 72 PASS / 5 SKIP. Status per gate **identik** dengan DS1a; pembanding per pelanggaran: **tidak ada pelanggaran baru** |

### 8.1 Lingkungan

| Hal | Nilai |
|---|---|
| Backend | `kn-dev-backend-1` (DB `test_database`), di-restart sekali sebelum uji (03.13 WIB; menjawab lagi sesudah 43 dtk). Tidak di-restart lagi |
| Frontend | `kn-uji-frontend` (me-mount `frontend/` pohon kerja; `frontend/` sama dengan HEAD). Kompilasi tanpa galat (`webpack compiled with 1 warning`); potongan muat-tunda (lazy) `U300Operations` memuat `aksiError`, `LIVE_HEAVY_MIN_MS`, komentar "Ulasan akhir M5" (commit web terakhir `eb09acfa`), potongan `RfidGateMonitorView`/`RfidTagsView` memuat `useRfidLive` |
| Runner | image `kn-uji-pw:1` di jaringan `kn-dev_default`; port 3000/8063/8001 diteruskan seperti §1. Pembantu lintasan Python (`rfid_lintasan.py`) berjalan di kontainer yang sama dengan peramban, jadi jam epoch-nya sama |
| Akun | A `admin@` (API, `X-Entity-Id: ent_ksc`) + perangkat uji (jalur reader, `X-Device-Key`); B `manager@` (PT aktif `ent_ksc`, tiga halaman: Monitor Gerbang › Operasional Gate, Monitor Gerbang › Antrean periksa, Tag RFID › Antrean Printer); C `warehouse.rancamalang@` (situs Rancamalang, PT diizinkan ksc/kanda/CST, PT aktif = PT bawaan **`ent_917dd5f845cf`**, bukan `ent_ksc`). Tidak ada akun baru |
| Data uji | `rfid_data_uji.py siapkan`: gudang uji bersama `wh_UJI_DS_RFID_<t>` (situs Rancamalang, `sharing_mode: shared`, mode konfirmasi handheld), perangkat gerbang OUT `rdev_UJI_DS_RFID_<t>_out` (`test_device: true`, profil V2 `uji-ds-rfid-v1` dari fixture kontrak, kunci perangkat acak), roll uji `roll_UJI_DS_RFID_<t>_cetak` (ent_ksc). Untuk uji beban: SO `so_UJI_DS_RFID_<t>`, SJ `shp_UJI_DS_RFID_<t>` (dispatched), 2 roll bertag uji. Tidak ada dokumen nyata yang diikat ke lintasan |

Pilihan C: seluruh akun benih yang hanya ber-PT satu (`warehouse@`, `warehouse.soreang@`, akun sales) dibatasi lokasi ke situs
lain atau tidak punya layar Monitor Gerbang, sehingga tidak ada akun satu-PT yang bisa membuka gudang bersama Rancamalang.
Karena itu "pengguna PT lain" = akun gudang Rancamalang yang sedang bekerja di PT lain (PT aktif CST). Ini juga menguji
risiko yang dibawa Task 17: layar RFID memakai `anyEntity`, sedangkan lonceng di tab yang sama tidak boleh ikut.

Cara mengulang:

```bash
export MSYS_NO_PATHCONV=1
bash scripts/uji_seketika/jalankan_rfid_docker.sh            # semua | dua-sesi | beban; hasil .work/uji_seketika/rfid_*.json
```

### 8.2 Uji dua sesi RFID (`scripts/uji_seketika/rfid_dua_sesi.js`)

Waktu diukur dari jawaban A diterima (untuk lintasan reader: jawaban `close`) sampai layar berubah. Penunggu dipasang di
semua halaman sebelum aksi dan memeriksa DOM tiap 25 ms. Tidak ada `page.reload` di dalam langkah, dan navigasi bingkai
utama di dalam langkah 0 di semua langkah. Sebelum R1/R2, polling U300 (10 dtk) dan antrean periksa (30 dtk) disinkronkan
supaya polling berikutnya ≥ 4 dtk lagi, dan ditunggu 6 dtk tanpa sinyal `rfid` (lebih dari jarak pemuat berat 5 dtk).

Langkah:
- **R1** A menjalankan simulator ERP `POST /rfid/v2/ops/devices/{id}/simulate` skenario `empty` → baris lintasan baru di
  Operasi U300 B (**R1a**) dan C (**R1b**, PT lain, gudang bersama).
- **R2** Perangkat uji mengirim lintasan lewat jalur reader (`/rfid/v2/events` + `/close`), skenario `reversed_with_rolls`
  + satu EPC asing → KUNING (`REVERSED_WITH_ROLLS, UNKNOWN_EPC, NO_MANIFEST`), tanpa kunci gate → kasus baru di Antrean
  periksa B (**R2a**), baris lintasan baru di U300 B (**R2b**) dan C (**R2c**). Simulator ERP tidak dipakai di sini: kasus
  butuh skenario berdokumen, dan simulator menolaknya karena Mode simulasi RFID mati di semua PT dev.
- **R3** A membuat job cetak `POST /rfid/print-jobs` (label QR roll uji, `source: UJI_DS_RFID`) → baris job baru di Antrean
  Printer B.
- **R4** Lonceng C (PT aktif CST). **R4a** kontrol: To-do ber-PT CST untuk C → angka lonceng C naik. **R4b** To-do ber-PT
  `ent_ksc` untuk C → selama 3 dtk C tidak meminta `/api/notifications*` dan angka lonceng tetap.

| Langkah | Putaran 1 | Putaran 2 | **Putaran 3 (dinilai)** | Batas |
|---|---|---|---|---|
| R1a simulasi ERP → U300 B | OK 1603 | OK 1018 | **OK 1255** | ≤ 2000 ms |
| R1b simulasi ERP → U300 C (PT lain) | OK 1590 | OK 1018 | **OK 1147** | ≤ 2000 ms |
| R2a lintasan reader → Antrean periksa B | OK 970 | GAGAL penilai (1182 ms, lihat bawah) | **OK 956** | ≤ 2000 ms |
| R2b lintasan reader → U300 B | OK 1072 | OK 753 | **OK 933** | ≤ 2000 ms |
| R2c lintasan reader → U300 C (PT lain) | OK 1088 | OK 1117 | **OK 942** | ≤ 2000 ms |
| R3 job cetak → Antrean Printer B | OK 1266 (`PJ00002`) | OK 1195 (`PJ00003`) | **OK 1241** (`PJ00004`) | ≤ 2000 ms |
| R4a kontrol lonceng C (PT CST) | OK 995 (6 → 7) | OK 925 | **OK 976** (6 → 7) | ≤ 2000 ms |
| R4b notifikasi PT ksc → lonceng C (PT CST) | OK: 0 permintaan, lonceng 7 → 7 | OK: 0, 7 → 7 | **OK: 0 permintaan, lonceng 7 → 7** | 0 permintaan |
| Status skrip | LULUS 8/8 | TIDAK LULUS 7/8 | **LULUS 8/8** | |

Putaran 1 memakai skrip tanpa pencatat sumber muat. Putaran 2 dan 3 menilai juga **GET yang membawa perubahan** (GET
berpola terakhir yang berangkat sebelum layar berubah): bila tidak ada sinyal `rfid` dalam 2,5 dtk sebelumnya, GET itu
dianggap polling dan langkah GAGAL.
- Putaran 2 memakai aturan lama: "muat sinyal = disertai `GET /api/rfid/reads` dalam 100 ms". R2a dinilai polling karena GET
  antrean berangkat +947 ms, sedangkan GET `/rfid/reads` +1187 ms. Kedua pemuat itu punya jendela gabung sendiri-sendiri,
  jadi bisa bergeser. +947 ms sama dengan sinyal `close` (+259 ms) + jeda gabung 600 ms (+ penjadwalan), dan antrean periksa
  hanya mem-polling tiap 30 dtk. Jadi ini cacat penilai skrip, bukan produk. Aturannya diganti (sinyal terpantau ≤ 2,5 dtk
  sebelum GET; sinkron polling juga mengabaikan GET yang didahului sinyal), lalu diulang sekali (putaran 3).
- Putaran 3: semua GET pembawa perubahan berangkat **609–618 ms sesudah sinyal `rfid` pertama** (jeda gabung klien 600 ms):

| Langkah (putaran 3) | GET pembawa | Berangkat | Sinyal yang diterima pemantau (ms sesudah jawaban) |
|---|---|---|---|
| R1a / R1b | `GET /rfid/v2/ops/devices/{id}` (+ `/rfid/reads`, `/rfid/summary` pemuat ringan monitor) | +800 ms | `rfid_passage_open` +186 (umum) · `rfid_gate_txn` +247 (umum) · permintaan simulate +253 (tepat `ent_ksc`) |
| R2a | `GET /rfid/v2/ops/reviews` + `/summary` | +623 ms | `rfid_passage_open` +14 (dari batch event, sebelum close selesai) · permintaan close +255 (umum, rute perangkat) · `notifications` +304 (umum) · `rfid_gate_txn` +317 (umum) |
| R2b / R2c | `GET /rfid/v2/ops/devices/{id}` | +623 ms | sama dengan R2a |
| R3 | `GET /rfid/printers/queue` + `/follow-up` + `/printer-status` | +868 ms | permintaan print-jobs +250 (tepat `ent_ksc`, aturan 2 dari badan jawaban) |
| R4a | `GET /notifications` + `/unread-count` | +856 ms | (sinyal lonceng milik C, tidak terlihat pemantau admin) |

Rincian lain:
- R1/R2 C ikut berubah walau PT aktifnya CST: sinyal lintasan, transaksi tanpa dokumen, dan close perangkat bersifat
  **umum**; layar memakai `anyEntity`. Data lintasan tanpa dokumen terlihat oleh semua pemakai gudang.
- R4b: notifikasi `ntf_…` (PT `ent_ksc`, untuk C) benar-benar terbentuk. API dengan akun C menghitungnya bila diminta di PT
  ksc (14 belum dibaca), tetapi tidak di PT CST (7). Kontrol diam 3 dtk sebelum tulisan juga 0 permintaan. Di tab yang sama,
  layar U300 C (`anyEntity`) berubah di R1/R2, sedangkan lonceng tidak bereaksi pada notifikasi PT lain.
- Lonceng B naik 36 → 37 sesudah R2. Penyebabnya notifikasi kasus gerbang `rfid_gate_review` (peran `warehouse_admin` dan
  `manager`, **tanpa PT**, perilaku lama `gate_review_service.notify_case` untuk lintasan non-simulasi). Lonceng C tetap 6,
  karena peran C `warehouse` bukan penerima. Notifikasi itu dihapus per ref saat bersih-bersih.
- Waktu simpan A: simulate 155 ms, print job 59 ms, To-do 144/206 ms. Untuk lintasan reader, 828 ms dihitung dari
  `execFile` pembantu Python (start Python + batch event + close).
- R1 paling lambat (1147–1603 ms di tiga putaran). GET Operasi U300 makan 350–800 ms, karena ikut menjalankan
  `rfid_v2_health.check_device` dan menyusun riwayat, sesi, dan konfigurasi. Cadangan terkecil ke batas 2 dtk = 397 ms (putaran 1).
- Galat halaman B dan C 0 di ketiga putaran.

### 8.3 Uji beban lintasan (`scripts/uji_seketika/rfid_beban.py`)

Dijalankan sekali (03.17 WIB) di kontainer backend dev, lewat jalur reader sungguhan dengan perangkat uji. Ada dua seri ×
20 lintasan berturut-turut:
- **rapat**: tanpa jeda, sehingga penggabungan 250 ms hub ikut bekerja;
- **berjeda**: jeda 300 ms, lebih besar dari jendela gabung, sehingga tiap kejadian jadi event sendiri (batas atas). Lintasan
  ke-10 seri ini = **lintasan gerbang OUT ber-SJ** (`full_load`, 2 roll bertag uji SJ `shp_UJI_DS_RFID_45773966`).

`/api/live/status` tidak memecah sinyal per jenis event (`by_kind` = jenis koneksi `web`/`handheld`). Karena itu jenis
dihitung dari aliran SSE admin `GET /api/live?topics=rfid`. Status dicatat sebelum dan sesudah untuk `overflow`,
`signals_per_min`, dan hitungan aturan PT.

| Seri | Lintasan (durasi) | Putusan | Sinyal total | dibuka (`rfid_passage_open`) | ditutup (permintaan close) | transaksi (`rfid_gate_txn`) | Dokumen sumber (tambahan) | Batas | Per lintasan |
|---|---|---|---|---|---|---|---|---|---|
| rapat | 20 (1,51 dtk; 44–118 ms/lintasan) | 20 CANCELLED | **18** | 6 | 6 | 6 | 0 (0) | 60 | **0,9** |
| berjeda | 20 (7,36 dtk; 42–128 ms/lintasan) | 19 CANCELLED, 1 GREEN (SJ) | **60** | 20 | 20 | 20 | 1 (0) | 60 | **3,0** |

- Lintasan SJ: GREEN, `MANIFEST_MATCH, HANDHELD_MODE` (gudang uji bermode handheld → bukti saja, tanpa mutasi stok),
  sumber `shp_UJI_DS_RFID_45773966`. Sinyal transaksinya **tepat**: topik `deliveries, inventory, outbound, rfid, wms`,
  `entity_ids [ent_ksc]`, `ids [shp_UJI_DS_RFID_45773966]` (pemetaan shipment §13 → layar pindai C5 yang membuka SJ itu ikut).
  Sinyal transaksi lintasan tanpa dokumen bersifat umum.
- Hitungan aturan PT (panggilan `publish`) naik `{1: +1, 2: 0, 3: 0, 4: +119}` = 120 = 3 × 40 lintasan: tidak ada sinyal
  lain di proses selama uji. Event terkirim 78 (18 + 60): seri rapat menggabungkan 60 panggilan menjadi 18 event.
- `overflow` 0 → 0 (+0); aliran SSE tanpa `bye`; `signals_per_min` 14 → 92; koneksi 1 (hanya aliran uji).
- Tidak ada galat lintasan (semua batch dan close 200).

### 8.4 `backend/tests/test_prep_h_gate_worker.py`

Tidak dijalankan terhadap DB dev. Teardown perlengkapan uji (`_prep_h_bed.Bed.teardown`) memulihkan **seluruh**
`inventory_balances` dan `number_sequences` dari potret (`delete_many({})` + sisip ulang). Teardown itu juga menghapus
**semua** `_id` baru di 17+ koleksi (audit, notifikasi, roll, transfer, SJ, …), termasuk tulisan agen lain di DB bersama.
Karena itu uji dijalankan di tumpukan terisolasi §8.7, dengan backend uvicorn HEAD di kontainer yang sama
(`python -X dev -m pytest -q -p no:cacheprovider -n0 -rA tests/test_prep_h_gate_worker.py`).

| Putaran | Hasil |
|---|---|
| 1 | 5 gagal, 2 lulus (9 dtk). Kelima kegagalan terjadi di penyiapan: `AssertionError: data acuan tanpa produk meter`. Salinan data dev hanya punya produk `yard`/`kg`; perlengkapan uji butuh satu produk `meter` dari data acuan |
| 2 (sesudah satu produk `meter` uji disisipkan **hanya di DB terisolasi**) | **7 lulus** (10,9 dtk). "close 60 roll (transfer IN, transaksi di latar): 56 ms" |

"Task was destroyed but it is pending": **0** di keluaran pytest (stdout + stderr, termasuk saat interpreter keluar) dan
**0** di log uvicorn backend selama uji (12 baris, semua 200). Peringatan yang ada hanya log `asyncio` mode dev
("Executing … took 0.135 seconds") dan dua `[gate_txn] … gagal` yang memang disengaja di uji jeda bertahap.

### 8.5 `tests_mem` terarah

Kontainer `kn-ds-uji`; `/app` diisi ulang dari `git archive HEAD` (`backend scripts frontend middleware CODEBASE_MAP.md
docs/audit/konfigurasi-peran-2026-11-13/bukti docs/blueprint docs/dokumen`) + `backend/.env`, tanpa berkas belum-commit agen
lain. Berkas `/app` lama dipindah ke `/app_lama_ds19`. Perintah: `python -m pytest <berkas> -q -p no:cacheprovider -rfE`
(`-n 2` dari `pytest.ini`).

Pemilihan berkas: `git diff --name-only 27ffed4b HEAD -- backend/services backend/routers` menghasilkan 11 modul
(`routers/rfid.py`, `gate_review_service`, `gate_txn_service`, `live_topics`, `rfid_incident_service`,
`rfid_ingest_service`, `rfid_live`, `rfid_printer_protocol`, `rfid_v2_core`, `rfid_v2_health`, `rfid_v2_service`). Berkas
`tests_mem` yang mengimpornya langsung: DS2, DS6, KPT8. Ditambah berkas RFID/gerbang yang menembak rute `/api/rfid` atau
rute yang diubah gelombang perbaikan (sama dengan pilihan Task 16 dan gelombang perbaikan), dan sapuan rute PRT6.

| Berkas | Uji | Hasil |
|---|---|---|
| `test_DS1_live_bus` · `DS2_live_topics` · `DS3_live_signal` · `DS4_live_stream` · `DS5_tanda_eksplisit` · `DS6_sinyal_rfid` | 13 · 12 · 20 · 28 · 15 · 15 | lulus |
| `test_KPT8_rahasia_perangkat` (impor `rfid_ingest_service`) | 16 | lulus |
| `test_KPT7_pengingat` · `PRT2_gerbang` · `PRT2_sapuan` · `PRT3_login_saja` | 18 · 15 · 1 · 13 | lulus |
| `test_PK18_penanda_gagal` · `PK26_landed_cost` · `PK37_kunci_dokumen` (rute M2) | 17 · 23 · 25 | lulus |
| `test_PRT6_layar_peran` (sapuan semua GET, termasuk pengecualian `/api/live`) | 18 | lulus |
| **Total** | **249** | **249 lulus, 0 gagal** (61,6 dtk) |

### 8.6 jest dan tes host C5

- `docker exec -e CI=true -w /app/frontend kn-uji-frontend yarn test --watchAll=false --maxWorkers=3 rfid wms live`:
  **Test Suites 14 passed · Tests 153 passed** (12,5 dtk). Suite: `liveRfid`, `liveRfidUlasanAkhir`, `useLiveAppSlices`,
  `liveWmsLintasPt`, `fix5PerformaWms`, `liveTabs`, `TransferDetailModal`, `liveClient`, `useLiveList`, `usePagedListLive`,
  `useLive`, `liveParse`, `liveFetch`, `liveWms`.
- `powershell -ExecutionPolicy Bypass -File middleware\c72-app\test-host.ps1 -ToolRoot C:\Users\abc\android-build`:
  **TES HOST C72: 207 PASS, 0 FAIL** (19 dtk). Jumlahnya sama dengan gelombang perbaikan.

### 8.7 Gate `--quick` (tumpukan terisolasi, putusan 21)

Tumpukan dibuat dengan cara yang sama seperti §7.3, dalam 79 dtk:
- jaringan privat `kn-ds-gate-net`;
- `mongo:7` `kn-ds-gate-mongo` (`--memory 1g`, alias `mongo`);
- DB `kn_ds_gate_test` diisi `mongodump` baca-saja dari `test_database` dev (208 koleksi, 140 006 dokumen);
- backend `kn-ds-gate-be` (image `kn-dev-backend`, `--memory 2500m`), kode `git archive HEAD` tanpa bind mount;
- `.env` disalin dengan `MONGO_URL=mongodb://mongo:27017`, `DB_NAME=kn_ds_gate_test`; uvicorn tanpa `--reload`.

Cek isolasi: `mongo` → kontainer sementara; `kn-dev-mongo-1` tidak terjangkau. Sesudah gate dan uji §8.4, kedua kontainer
dan jaringannya dihapus (0 tersisa).

`bash scripts/gate.sh --quick` (dari `/app` di `kn-ds-gate-be`): **rc 1, 177 dtk · 14 FAIL / 72 PASS / 5 SKIP**. Log:
`docs/blueprint/garis-dasar-gate/2026-12-09_DS_RFID_gate_quick.log` (+ `_receipt.md`).

| Pembanding | Hasil |
|---|---|
| Status per gate vs DS1a (`2026-12-08_DS1a_gate_quick_receipt.md`) | **identik**: 14 gate FAIL yang sama, PASS 72, SKIP 5 |
| `python scripts/blueprint/bandingkan_pelanggaran_gate.py docs/blueprint/garis-dasar-gate/2026-12-08_DS1a_gate_quick.log <log baru>` | rc 0 · **`HASIL: tidak ada pelanggaran baru`**, tanpa baris selisih per gate |
| `bandingkan_gate.py` (garis dasar PK-01) | sama persis dengan keluaran DS1a: FAIL 14 vs 16; lebih merah `guard:codebase_map SELF-TEST` (lingkungan: image tanpa `git`, §7.3); hijau baru `guard:atomic_claim` |

### 8.8 Data uji yang dibuat dan dibersihkan

Semua dibuat dan dihapus per id oleh `rfid_data_uji.py` (`siapkan`/`sj`/`bersihkan`). Sesudah itu
`rfid_data_uji.py jejak` menyapu baca-saja **semua** koleksi, dokumen utuh, mencari penanda `UJI_DS_RFID`, id perangkat, id
lintasan, id kasus, dan id job. Tidak ada hapus massal, `dev_restore_demo.sh`/gate tidak dijalankan pada DB dev, dan
pengaturan (termasuk Mode simulasi RFID) tidak diubah.

| Putaran | Dibuat | Dihapus per id |
|---|---|---|
| Uji asap (03.14) | `wh_/rdev_/roll_…_78e6960f` + SJ/SO/2 roll bertag; 4 lintasan, 1 kasus, job `rpj_b01ab2d5b6f8` (PJ00001) | 43 dokumen (lintasan 4, ringkasan 5, tepi 16, klaim 2, buku transaksi 1, sesi dokumen 1, kasus 1, konfigurasi 1, notifikasi kasus 2, job 1, tag 2, roll 3, SJ 1, SO 1, perangkat 1, gudang 1) |
| 1 (03.16–03.18, dua sesi + beban) | `…_45773966` + SJ/SO/2 roll bertag; 42 lintasan, 1 kasus, job `rpj_7b2df77887dd`; To-do `tdo_c028391e8477`, `tdo_f98a79a8f1da` | 233 dokumen (lintasan 42, tepi 168, ringkasan 5, klaim 2, buku 1, sesi dokumen 1, kasus 1, konfigurasi 1, notifikasi kasus 2, job 1, tag 2, roll 3, SJ 1, SO 1, perangkat 1, gudang 1); notifikasi To-do `ntf_6edbd231570e`, `ntf_f8f173962440` |
| 2 (03.19–03.21) | `…_6e0e9bed`; 2 lintasan, 1 kasus, job `rpj_12c32a84fbd9`; To-do `tdo_dc48fdf02644`, `tdo_6fdf0e9903fb` | 19 dokumen + 2 notifikasi To-do |
| 3 (03.22–03.24) | `…_bac265c0`; 2 lintasan, 1 kasus, job `rpj_57fa7c9ef2be`; To-do `tdo_97ff4066b22b`, `tdo_802ce0926007` | 19 dokumen + notifikasi To-do `ntf_e45d1d34402e`, `ntf_e6610867e78f` |

Sisa yang sengaja dibiarkan sebagai jejak (pola §5), menurut sapuan akhir:
- `audit_logs` 20: buat/batal To-do 6 + 6, `rfid_print_job_created` 4, `rfid_v2_simulation` 4;
- 6 To-do berstatus `batal` bertanda `UJI_DS_RFID DS-T19 — abaikan`;
- deret nomor job cetak maju sampai `PJ00004` (koleksi `rfid_print_jobs` kembali kosong);
- koleksi kosong `rfid_v2_configs` (sebelumnya belum ada; dibuat saat profil perangkat uji disisipkan, dokumennya sudah
  dihapus).

Pemeriksaan akhir:
- `rfid_devices` 1 (hanya perangkat C5 lama), `rfid_tags` 14, `rfid_v2_*` 0 dokumen;
- lonceng lewat API: B ksc 36 / CST 28, C ksc 13 / CST 6 (sama dengan awal);
- sesi A/B/C dikeluarkan.

### 8.9 Catatan

1. **Tidak ada cacat produk yang ditemukan.** Satu-satunya GAGAL (putaran 2, R2a) berasal dari aturan penilai di skrip uji
   (§8.2). Aturannya diganti, lalu putaran 3 lulus 8/8 dengan bukti sumber muat.
2. **Batas "≤ 3 sinyal per lintasan" tercapai tepat di seri berjeda** (60/60). Sinyal ke-3 adalah "lintasan dibuka" dari
   spec §13 (ulasan akhir I4). Bila lintasan datang rapat, penggabungan 250 ms menurunkannya ke 0,9 per lintasan.
3. **`/api/live/status` tidak punya hitungan per jenis event.** Rencana meminta "lihat `/api/live/status` per jenis", jadi
   jenis dihitung dari aliran SSE. Status dipakai untuk `overflow` dan hitungan aturan, dan totalnya cocok
   (120 panggilan publish = 3 × 40).
4. **Notifikasi kasus gerbang V2 tidak ber-PT** (`notify_case`: peran `warehouse_admin`/`manager`, `entity_id` kosong).
   Notifikasi ini sampai ke lonceng manajer semua PT. Ini perilaku lama, bukan dari DS. Karena itu uji "lonceng PT lain"
   memakai notifikasi ber-PT (To-do). Catat untuk pemilik bila kasus gerbang perlu ber-PT.
5. **Uji pekerja gerbang butuh produk `meter` di data acuan.** Data dev tidak punya produk itu, jadi prasyaratnya dipenuhi
   hanya di DB terisolasi.
6. **GET Operasi U300 relatif berat** (350–800 ms, karena ikut cek kesehatan). R1 masih ≤ 2 dtk di ketiga putaran, dengan
   cadangan terkecil 397 ms.

## 9. Uji alat C5 (Task 13 langkah 3, 9 Des 2026, pohon b842ec76)

Alat HC500DA261000114 (C5-RCM-01 · Rancamalang), APK `0.2.0-lab` / versionCode 2 dipasang ulang dari 0.1.0 (memuat
perubahan C5 tahap 1a + perluasan RFID). ERP lokal lewat `adb reverse tcp:8001 tcp:8001` (`server.url` alat =
`http://127.0.0.1:8001`, bukan produksi). Operator `wh.admin@`; operator kedua `warehouse.rancamalang@` lewat kunci alat
yang sama (skrip API, tanpa alat kedua). Waktu diukur dari log backend bercap waktu: tulisan pemicu selesai → C5
selesai memuat ulang datanya. Tangkapan layar: `middleware/c72-app/docs/bukti-2026-12-09/`.

| Uji | Hasil |
|---|---|
| Operator lain membuka transfer yang sama → label "Sedang dikerjakan …" di layar pindai | 419 / 528 ms muncul, 413 / 393 ms hilang |
| Sama, di daftar tugas Transfer masuk | 408 ms muncul, 380 ms hilang |
| Tulis Tag: sinyal `rfid` → daftar "belum bertag" dimuat ulang | 731 ms; 2 sinyal dalam 3 dtk → 1 muat ulang (jeda 3 dtk) |
| Aplikasi ke latar (HOME) | koneksi `handheld` 1 → 0 dalam ≤ 6 dtk; kembali → 1 dalam 3 dtk |
| Operator KELUAR / masuk lagi | 1 → 0 → 1 |
| Memindai saat sinyal datang | daftar dimuat ulang, bacaan belum terkirim tetap utuh (2 cocok + 1 asing) |
| Cek muat SO-UJI-HH-01 (alur 7 Des, dipindai pemilik) | roll asing merah + pesan "Roll asing terbaca — bukan milik SO-UJI-HH-01…"; Ulangi pindai menghapus bacaan; kirim → selesai → "Cek muat TIDAK BERSIH (9 Des 11.25 WIB): 1 roll kurang, 1 roll asing. Pengiriman diblokir…" + tombol **Ulang cek muat** (berfungsi) |
| Terima transfer | kartu "Rak tujuan: A1-01 … Ganti" tampil |

**Temuan tampilan (bukan dari data seketika, lihat urutan log):** sesudah hasil TIDAK BERSIH, penghitung di atas
menampilkan "0 dari 0 · Roll asing 3 · Belum terbaca (0) — Semua roll sudah terbaca", bertentangan dengan pesan "1 roll
kurang, 1 roll asing". Penyebab: sesudah `complete`, aplikasi memuat ulang daftar yang diharapkan (150 ms sesudahnya,
muatan bawaan layar) dan ERP mengembalikan daftar kosong untuk cek muat yang sudah selesai, sehingga semua bacaan
dianggap asing. Sinyal seketika hanya mengulang muat yang sama 400 ms kemudian.

**Tidak diuji di alat:** `KN_LIVE=0` (butuh restart backend; dicakup uji server `bye disabled`); Pendaftaran (tidak ada sesi
pendaftaran terbuka di data dev); sinyal transaksi gerbang ber-`ids` ke layar pindai (tidak ada gerbang di dev; dicakup
uji host Task 18 dan uji server DS6). Catatan: aliran C5 sempat berakhir lalu tersambung ulang seketika 6 dtk sesudah
operator kedua (kunci alat yang sama) keluar — artefak uji dua operator di satu alat, pulih sendiri dengan resync.
