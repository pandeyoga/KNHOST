# Rancangan — Data seketika tanpa muat ulang (ERP web + handheld C5)

Tanggal: 8 Des 2026 · HEAD saat recon: `c2eded21` (+ perubahan keputusan 1–4 handheld 7 Des yang belum di-commit).
Keputusan pemilik di percakapan 8 Des 2026: cakupan **B (bertahap)** dan **cara 1 (sinyal "data berubah" lalu layar memuat
ulang sendiri)**. Aturan: `docs/blueprint/02_STANDAR.md`, `03_LINGKUNGAN_UJI.md` §6, `00_ATURAN_EKSEKUSI.md` §6 (titik henti).
Dokumen ini rancangan saja: belum ada kode atau perubahan data.

## 1. Maksud

Kata pemilik (8 Des): *"saya butuh benar benar seketika ... termasuk update data di erp sepertinya sekarang harus refresh saya
tidak ingin refresh tapi data benar benar terupdate jika orang lain update list data muncul seketika"*.

Jadi: bila satu orang mengubah data (membuat SO, menyelesaikan cek muat di handheld, menyetujui dokumen), layar orang lain yang
sedang menampilkan data itu ikut berubah dalam hitungan detik. Tidak perlu menekan muat ulang atau F5. Ini berlaku di ERP web
(desktop dan aplikasi HP) dan di handheld C5. Pemicunya: keputusan 7 Des (tugas per lokasi bisa dilihat semua orang, dengan
label "sedang dikerjakan") baru berguna kalau label dan daftar itu benar-benar terkini. Kalau tidak, dua orang tetap bisa
mengerjakan tugas yang sama.

**Tahap 1** mencakup layar yang dipakai beberapa orang sekaligus. **Tahap 2** menyusul per modul (§5.9).

## 2. Tujuan, bukan tujuan, anti-tujuan

**Tujuan.**
- Perubahan yang dibuat orang lain tampil di layar tahap 1 dalam **≤ 2 detik (p95)**, dihitung dari jawaban simpan sampai
  layar lain berubah, di jaringan kantor atau VPS. Pengguna tidak melakukan apa pun.
- Lonceng notifikasi (desktop dan HP) bertambah seketika saat notifikasi baru dibuat. Sekarang desktop hanya memuat saat
  aplikasi dibuka atau setelah aksi; HP memuat tiap 60 detik.
- Handheld C5: daftar tugas, ringkasan beranda, dan label "sedang dikerjakan" ikut berubah seketika selama layarnya terbuka.
- Isi layar tetap mengikuti izin, entitas (PT), dan penyamaran nominal yang sudah ada. Datanya selalu diambil lewat API biasa.
- Kalau saluran seketika putus, layar tetap berfungsi seperti sekarang (polling lama) dan pulih sendiri.
- Di tahap 1 juga dipasang fondasi supaya tahap 2 hanya perlu "menyalakan" layar per modul, tanpa membangun ulang.

**Bukan tujuan.**
- Mengirim isi data lewat saluran seketika (lihat §4, pendekatan B).
- Kolaborasi mengetik bersama, kunci dokumen, atau penggabungan suntingan.
- Lebih dari satu proses backend. Produksi memakai satu proses uvicorn (`deploy/Dockerfile.backend`, tanpa `--workers`).
  Kalau kelak ditambah, hub perlu perantara (Redis, atau koleksi Mongo *capped*). Itu proyek lain (§10).
- Sinyal dari penulisan di luar HTTP: skrip dan penjadwal, kecuali yang disebut di §5.2. Layar itu tetap terkejar oleh polling
  cadangan.
- Notifikasi push saat aplikasi ditutup. Web Push untuk HP sudah ada dan tidak diubah.
- Aplikasi Android di luar C5, dan mengubah gate RFID.

**Anti-tujuan** (gagal walaupun secara teknis jalan).
- Pengguna PT A menerima data, id dokumen, atau nama pelaku dari PT B yang tidak diizinkan untuknya. Yang boleh hanya
  "sinyal umum" tanpa id dan tanpa pelaku (§5.4a, aturan 4). Sinyal itu cuma membuat layar memuat ulang lewat API yang
  tetap tersaring, jadi tidak ada hal baru yang terlihat.
- Satu simpanan memicu badai permintaan: puluhan layar × puluhan baris memuat ulang bersamaan sampai server melambat.
- Isian form yang sedang diketik tertimpa, atau layar meloncat ke halaman 1, atau saringan/gulir hilang saat muat ulang.
- Layar berkedip (spinner atau kosong sesaat) tiap ada sinyal.
- Layar lama rusak, atau perlu konfigurasi proxy produksi yang belum disetujui pemilik.
- Baterai handheld boros karena koneksi terus menyala saat aplikasi di latar.

## 3. Keadaan sekarang (recon 8 Des di `c2eded21`)

### 3.1 Yang sudah ada
- **WebSocket `/api/ws/track`** (`backend/server.py:450`, `services/tracking_service.py`). Hub dalam proses (`TrackManager`):
  pelanggan disaring per entitas (GN-02), autentikasi token lewat query (`auth_ws_token`), sesi dicek ulang tiap pesan.
  Pola autentikasi dan penyaringannya dipakai ulang di sini.
- **SSE sudah jalan di produksi** untuk Tanya KN: `routers/ai_analytics.py:200` dan `ai_finance_packs.py:83` memakai
  `StreamingResponse(media_type="text/event-stream", headers={"X-Accel-Buffering": "no"})`. `deploy/nginx-web.conf` punya
  lokasi khusus `/api/ai/chat` tanpa buffer.
- **Satu pintu notifikasi**: `services/notification_service.py:create_notification` (sudah memicu WA dan Web Push).
- **Konteks permintaan**: `request_context.py` (`_active_entity`, `_actor`) diisi dependensi autentikasi.
- **Middleware** murni di `server.py:159–188` (pagar entitas, idempotensi, kartu AI, redaksi, CORS).
- **Web**: `usePagedList` dipakai 23 layar (daftar halaman dari server). `usePagedRows` hanya membagi halaman di sisi klien
  dan tidak memuat data. Banyak data desktop dimuat sekali di `useAppActions.loadAll` (dashboard, `wms/tasks`,
  `inventory/movements`, notifikasi). Muat ulang yang ada: MobileShell lonceng 60 dtk, Live Map 12 dtk, beberapa layar RFID
  memakai `usePolling`, `useSessionSync` peran 60 dtk.
- **Handheld C5**: `TaskListActivity` memuat ulang diam-diam tiap 30 dtk, `HomeActivity` tiap 60 dtk, `ScanActivity` tiap
  60 dtk. Kehadiran "sedang dikerjakan" (`handheld_presence`, TTL 180 dtk) diperbarui saat layar pindai dibuka/ditutup.
  Autentikasi: `X-Device-Key` + `Authorization: Bearer` (`handheld_core.context`).

### 3.2 Temuan yang mengubah rancangan
- **WebSocket kemungkinan tidak lolos proxy produksi.** Lokasi `/api/` di `deploy/nginx-web.conf` tidak meneruskan header
  `Upgrade`/`Connection`, padahal itu syarat WebSocket di nginx. Live Map di produksi hampir pasti hanya hidup dari polling
  12 dtk. (Bukti H-POC dulu memakai ingress Emergent, bukan nginx VPS.) Memakai WebSocket berarti mengubah konfigurasi
  proxy produksi, dan mungkin juga proxy tepi bersama DAHost.
- **SSE lolos tanpa ubah proxy.** Header `X-Accel-Buffering: no` dari backend mematikan buffer nginx per jawaban.
  `gzip_types` nginx tidak memuat `text/event-stream`. `proxy_read_timeout 300s` aman dengan detak 20 dtk. Caddy meneruskan
  `text/event-stream` tanpa buffer. Satu yang perlu diuji: `encode zstd gzip` di Caddyfile (§6).
- **Android tidak punya klien WebSocket bawaan**, dan aplikasi C5 sengaja tanpa pustaka luar. SSE cukup dengan
  `HttpURLConnection`.
- **Ada 1.183 endpoint yang mengubah data** (`@router.post|put|patch|delete`). Memasang publish di tiap service tidak masuk
  akal. Sumber sinyal utamanya harus satu titik pusat (§5.2).

## 4. Pendekatan

Yang dipertimbangkan (dipilih pemilik 8 Des: **A**):

| | Cara | Untung | Rugi |
|---|---|---|---|
| **A** ✔ | **Sinyal "data berubah"** (tanpa isi) → layar memuat ulang datanya lewat API biasa | Izin, entitas, dan penyamaran nominal (`RedaksiResponsMiddleware`) otomatis benar karena datanya lewat jalur yang sama. Satu titik pusat bisa mencakup semua endpoint. Layar cukup "muat ulang diam-diam". | Ada satu permintaan tambahan per layar per perubahan. Diredam dengan penggabungan sinyal (§5.4) dan hanya untuk layar yang terlihat. |
| B | Kirim **isi data yang berubah** lalu layar menambal barisnya | Paling hemat permintaan | Tiap layar butuh logika tambal. Izin, penyamaran nominal, dan saringan per pengguna harus diulang di jalur kedua, jadi rawan bocor (anti-tujuan 1). Ditolak. |
| C | Polling dipercepat (3–5 dtk) | Paling sederhana | Tidak seketika, dan beban server naik × jumlah layar terbuka sepanjang hari. Ditolak. |

**Salurannya: SSE, bukan WebSocket** (keputusan builder, §11-1). Alasannya §3.2: tanpa ubah proxy produksi, bisa dipakai
handheld tanpa pustaka, dan satu arah sudah cukup karena klien tidak mengirim apa pun lewat saluran ini.

## 5. Rancangan

### 5.1 Bentuk sinyal

Satu event SSE `change`, isinya JSON tanpa data bisnis:

```json
{"seq": 1234, "topics": ["sales-orders", "approvals"], "entity_ids": ["ent_kn"], "exact": true, "ids": ["so_abc"],
 "actor": {"id": "usr_1", "name": "Hendra"}, "origin": "tab_9f2c", "kind": "", "at": "2026-12-08T10:15:02+07:00"}
```

- `entity_ids` dan `exact`: PT pemilik (lebih dari satu untuk antar-PT); `exact=false` = sinyal umum (§5.4a aturan 4),
  `entity_ids` kosong, dan `ids`/`actor`/`origin` dikosongkan. `kind`: jenis tugas handheld (untuk `presence`).

- `topics`: segmen pertama path API yang diubah (otomatis), ditambah topik dampak dari tabel §5.3.
- `ids`: id dokumen yang dikenali dari path (`/api/sales-orders/{id}/confirm` → `so_abc`). Kosong bila tidak ada.
  Dipakai layar detail untuk menentukan "dokumen saya berubah atau tidak".
- `actor` dan `origin` (id tab dari header `X-Live-Client`): supaya banner detail bisa menulis "diubah oleh Hendra",
  dan tab pengubah tahu sinyal itu dari dirinya sendiri.
- Event lain: `hello` (saat tersambung, membawa `seq` terakhir), `ping` (detak tiap 20 dtk, komentar SSE `: ping`), dan
  `bye` (`reason`: `auth` | `disabled` | `restart`).

### 5.2 Sumber sinyal

1. **Middleware `LiveSignalMiddleware`** (ASGI murni, baru). Untuk permintaan `POST/PUT/PATCH/DELETE` di bawah `/api/` yang
   jawabannya **2xx**, setelah jawaban selesai dikirim:
   - publish sinyal dengan `topics` dari path dan tabel §5.3, `ids` dari path, dan PT pemilik menurut urutan §5.4a.
   - Pengecualian (tidak memicu sinyal): `/api/auth/*`, `/api/live*`, `/api/ai/*` (obrolan), `/api/telemetry*`, dan
     endpoint "hanya-baca" yang memakai POST (pencarian, pratinjau, `.../identify`, `.../preview`, ekspor). Daftar
     lengkapnya ada di `live_topics.py` (§5.3).
   - Pelaku, entitas aktif, dan tanda eksplisit dibaca dari **wadah bersama**: middleware memasang `dict` kosong di
     ContextVar sebelum memanggil aplikasi. `request_context.set_active_entity` dan `set_actor`, konteks handheld, dan
     `live.mark(...)` ikut mengisi wadah itu. Cara ini tidak bergantung pada perambatan ContextVar antar-task (keputusan
     builder §11-3).
2. **Publish eksplisit** (`live.publish(...)`) hanya di titik yang tidak lewat HTTP atau yang hasilnya ditulis di latar:
   - `create_notification` → topik `notifications`. Bila `recipient_user` terisi, hanya ke pengguna itu. Selain itu ke
     semua pelanggan entitasnya, dan klien memuat ulang jumlah belum-dibaca yang murah (§11-6).
   - `handheld_presence.touch` → topik `presence` dengan `ids=[doc_id]` dan `kind`. Kehadiran dihapus saat TTL habis secara
     malas, jadi pembacanya cukup memuat ulang saat menerima sinyal atau detak.
   - Job penjadwal yang mengubah data tahap 1 (mis. kedaluwarsa reservasi, pengingat persetujuan) bila ada. Builder
     menelusuri `scheduler_service` dan mencatat temuannya.
   - Endpoint yang menulis lewat `asyncio.create_task` setelah menjawab: publish ulang di ujung task-nya.
3. Hub **menggabungkan** sinyal: topik+entitas yang sama dalam jendela **250 ms** dikirim sekali, dengan `ids` digabung
   (maks. 50, lebih dari itu `ids` dikosongkan = "banyak").

### 5.3 Peta dampak topik (`backend/services/live_topics.py`)

Satu tabel: awalan path → topik tambahan. Topik dasar selalu segmen path itu sendiri, jadi endpoint baru otomatis
bersinyal. Tabel ini hanya menambah dampak silang. Contoh awal; **builder memastikan tiap baris dengan membaca servicenya**:

| Awalan path yang diubah | Topik tambahan |
|---|---|
| `/api/handheld/` | `wms`, `outbound`, `inbound`, `transfers`, `putaway-orders`, `cycle-count`, `inventory`, `sales-orders`, `deliveries`, `presence` |
| `/api/outbound/`, `/api/inbound/`, `/api/wms/` | `wms`, `inventory`, `sales-orders` |
| `/api/transfers`, `/api/putaway-orders`, `/api/cycle-count` | `wms`, `inventory` |
| `/api/sales-orders` | `approvals`, `wms`, `deliveries` |
| `/api/deliveries` | `sales-orders`, `wms` |
| `/api/price-approvals`, `/api/purchase-orders`, `/api/purchase-requisitions`, endpoint persetujuan lain (`.../approve`, `.../reject`) | `approvals` |
| `/api/notifications` | — (hanya pelaku, untuk sinkron tab lain miliknya) |
| `/api/rfid/` (gate, cetak) | `wms`, `inventory` |

Layar berlangganan **topik**, bukan endpoint. Kelompok `wms` dan `approvals` sengaja lebar: lebih baik satu muat ulang
yang tidak perlu daripada satu perubahan yang terlewat.

### 5.4 Hub dan penyaringan (`backend/services/live_bus.py`)

- Hub dalam proses, satu antrean `asyncio.Queue` (maks. 100) per koneksi. Antrean penuh → koneksi diputus dengan
  `bye restart`, dan klien menyambung ulang lalu memuat ulang semuanya. Satu klien lambat tidak menahan yang lain.
- **Cakupan pelanggan** dihitung saat tersambung dan **dihitung ulang tiap 60 dtk**: sesi masih sah, pengguna aktif,
  dan daftar entitas yang diizinkan (`entity_scope.allowed_entities_for`, sama dengan Live Map GN-02). Sesi dicabut atau
  kedaluwarsa → `bye auth` lalu tutup.
- Sinyal **tepat** (punya PT pemilik) hanya dikirim bila PT itu ada di cakupan pelanggan. Sinyal **umum** dikirim menurut
  aturan 4 di §5.4a.
- Sinyal tidak disaring per izin modul. Isinya hanya nama topik dan id acak di PT yang sama, dan datanya sendiri tetap
  dijaga API (§11-4).
- `seq` naik monoton per proses. Penyangga cincin 500 sinyal terakhir: klien yang tersambung ulang dengan
  `Last-Event-ID` masih dalam penyangga menerima sisanya. Kalau tidak (atau backend baru restart), klien menerima `hello`
  dengan `resync: true` lalu memuat ulang semua yang dilangganinya.
- Saklar mati: env `KN_LIVE=0` → endpoint menjawab `bye disabled`, dan klien kembali ke polling lama (§11-8).
- Diagnostik: `GET /api/live/status` (izin `admin.view` atau setara) → jumlah koneksi, sinyal per menit, dan antrean
  penuh. Dipakai saat uji produksi.

### 5.4a Menentukan PT pemilik sinyal

Entitas aktif permintaan **tidak bisa** dipakai begitu saja (temuan pemeriksa, dicek di HEAD). Ada empat kasus:
- **Handheld** tidak mengirim `X-Entity-Id`. `handheld_core.context` bekerja di semua PT operator (`ctx.entity_ids`),
  gudang dipakai bersama, dan perangkat tidak punya PT. Jadi entitas konteksnya selalu PT rumah operator, bukan PT pemilik
  SO, transfer, atau opname.
- **Mode "Semua"**: `entity_write_guard` membolehkan aksi pada dokumen yang sudah ada (mis. `.../approve`), dan
  `entity_ctx` mengubah `all` menjadi PT rumah. Ini yang dipakai penyetuju lintas-PT.
- **Endpoint mesin** (`/api/rfid/v2/events`, heartbeat pembaca) tidak punya pelaku dan tidak punya PT.
- **Antar-PT** (`/api/interco/`) mengubah dua PT sekaligus.

Urutan penentuan (berhenti di aturan pertama yang menghasilkan PT):
1. **Tanda eksplisit** `live.mark(entity_ids=[...], ids=[...])` dari handler. **Wajib** dipasang di semua penulisan
   handheld (`handheld_sync` batch/selesai, `handheld_presence.touch`: memakai `owner_entity_id` dokumen yang sudah
   dimuat handler), di antar-PT (kedua PT), dan di endpoint persetujuan tahap 1 yang tidak lolos aturan 2.
2. **Badan jawaban**: JSON 2xx yang punya `entity_id` atau `owner_entity_id` di tingkat atas (atau di `item`/`data`).
   Dibaca hanya untuk metode tulis, hanya `application/json`, dan hanya bila ≤ 256 KB.
3. **Entitas aktif permintaan**, hanya bila pengguna tidak sedang di mode "Semua" dan permintaannya bukan dari handheld.
4. **Sinyal umum**: `ids` dan `actor` **dibuang**. Dikirim ke pelanggan yang cakupannya beririsan dengan PT yang diizinkan
   si pelaku. Untuk endpoint mesin tanpa pelaku: ke semua pelanggan topik itu. Layar yang menerima sinyal umum hanya
   memuat ulang daftar; detail dan form tidak bereaksi karena tidak ada `ids`.

Alur tahap 1 (cek muat dan transfer di handheld, buat/ubah SO, persetujuan, pengiriman) harus terbukti jatuh di aturan
1–3, bukan 4. Ini diuji per alur (§8-2). Middleware mencatat hitungan per aturan di `/api/live/status`, jadi sinyal umum
yang ternyata sering bisa ditelusuri lalu diberi tanda eksplisit.

### 5.5 Saluran

**Web — `GET /api/live`** (SSE). Autentikasi sama dengan API biasa (Bearer atau cookie sesi). Klien memakai `fetch` dengan
pembaca stream supaya header `Authorization`, `X-Entity-Id`, dan `X-Live-Client` sama dengan axios. `EventSource` tidak
bisa mengirim header (§11-2). Jawaban: `Content-Type: text/event-stream`, `Cache-Control: no-cache`,
`X-Accel-Buffering: no`.

**Handheld — `GET /api/handheld/live`** (SSE). Autentikasi `handheld_core.context` (kunci perangkat + operator). Cakupan =
**PT operator** (`ctx.entity_ids`), karena perangkat sendiri tidak punya PT. Kalau kunci dicabut atau operator keluar →
`bye auth`.

**Waktu**: detak 20 dtk. Klien menganggap putus bila 45 dtk tanpa apa pun. Sambung ulang dengan jeda 1, 2, 5, 10, lalu
30 dtk (+ acak ±20 %). Setelah tersambung ulang: muat ulang semua langganan aktif.

### 5.6 Web

1. **Klien tunggal** `frontend/src/services/liveClient.js`: satu koneksi **per peramban**, bukan per tab. Tab pemimpin
   dipilih lewat `navigator.locks`, dan sinyal dibagikan ke tab lain lewat `BroadcastChannel` (§11-5). Klien menyaring
   sinyal ke entitas aktif tab (bila bukan "Semua").
2. **Hook `useLive(topics, onChange, {ids, debounceMs = 600})`**:
   - menggabungkan sinyal dalam 600 ms, dan paling banyak satu muat ulang berjalan (sinyal saat masih memuat → satu muat
     ulang susulan);
   - **tab tersembunyi** tidak memuat; layar ditandai basi lalu dimuat sekali saat terlihat lagi;
   - cocok bila irisan `topics` tidak kosong dan (bila `ids` diberikan) `ids` sinyal beririsan atau kosong.
3. **`usePagedList`** mendapat opsi `live: [...]`. Muat ulangnya **diam**: tanpa spinner, halaman, saringan, pencarian, dan
   gulir tetap, dan respons basi diabaikan (sudah ada `reqSeq`). Baris yang baru muncul diberi sorot lembut 3 dtk (§11-7).
   Tahap 1 hanya menyalakan opsi ini di layar tahap 1. Tahap 2 menyalakan per modul.
4. **Data global App** (`useAppActions.loadAll`) **tidak** dimuat ulang utuh. Builder memecahnya menjadi pemuat per irisan
   (`reloadSlice("notifications" | "wmsTasks" | "movements" | "orders")`) dan memasang `useLive` per irisan.
5. **Form dan detail**:
   - detail baca-saja: dimuat ulang diam bila `ids` cocok;
   - **form atau dialog sunting yang terbuka tidak pernah ditimpa**; yang muncul banner *"Dokumen ini baru diubah oleh
     {nama}. Muat ulang untuk melihat versi terbaru."* dengan tombol **Muat ulang**. Tidak muncul bila `origin` = tab sendiri.
6. **Penanda koneksi**: titik kecil di bilah atas, *"Langsung"* (hijau) atau *"Menyambung ulang…"* (abu-abu, polling
   cadangan aktif). Tidak berbunyi dan tidak menghalangi (§11-7).

### 5.7 Handheld C5

- `core/LiveClient.java`: utas latar, `HttpURLConnection` ke `/api/handheld/live`, pembaca baris SSE yang murni Java
  (diuji di host), jeda sambung ulang §5.5. Menyala hanya selama ada Activity yang `onResume` (hitung acuan), dan mati di
  `onPause` terakhir. Tidak ada koneksi saat aplikasi di latar.
- Sinyal diteruskan ke Activity aktif di utas UI:
  - `HomeActivity`: topik gudang apa pun → muat ulang ringkasan (diam);
  - `TaskListActivity`: topik jenis tugasnya (`outbound`, `transfers`, `putaway-orders`, `cycle-count`, `inbound`) atau
    `presence` → `load(quiet)`;
  - `ScanActivity`: `ids` memuat dokumen yang dibuka, atau `presence` dengan dokumen itu → muat ulang `expected()` dan
    label "sedang dikerjakan". Pindaian yang belum terkirim dan draf tidak disentuh, mengikuti logika `rollSession` yang
    ada.
- Polling 30/60 dtk tetap ada sebagai cadangan, tetapi selama saluran tersambung jarangnya naik ke **5 menit**.
- Tanpa izin Android baru. Versi aplikasi naik, dan APK lama tetap jalan dengan polling.

### 5.8 Layar tahap 1 (daftar kerja; builder melengkapi nama berkas saat merencanakan)

| Kelompok | Web desktop | Web HP | Topik |
|---|---|---|---|
| Lonceng | `NotificationCenter` + jumlah belum-dibaca (App) | `MobileShell` / `MobileNotifSheet` | `notifications` |
| Tugas gudang | `OperationsView` (tugas, mutasi), `TransferManagement`, `PutawayOrdersPanel`, `OutboundView` / `LoadingCheckPanel` / `PickListPanel`, `StockOpnameTab` | `MobileWarehouseApp`, `MobileOpsApp` | `wms` (+ topik jenisnya) |
| Status SO & kirim | `OrdersView`, `OrderDashboard`, `SoApprovalsPanel`, layar pengiriman | `MobileOrders`, `MobileOrderDashboard`, `MobileOrderJourney`, `MobileDriverApp` | `sales-orders`, `deliveries` |
| Antrean persetujuan | `ApprovalInbox`, `MyApprovalsView`/`Panel`, `HomeWaitingBoards`, `PurchaseApprovalView`, `PriceApprovals` | `MobileApprovalInbox` | `approvals` |
| Handheld C5 | — | — | §5.7 |

### 5.9 Tahap 2 (tidak dikerjakan sekarang)

Per modul, nyalakan `live` di `usePagedList` dan `useLive` di layar yang memuat sendiri. Fondasi tahap 1 sudah cukup; tiap
modul hanya perlu daftar topik + uji layar. Urutan diusulkan saat tahap 1 selesai.

### 5.10 Cadangan

Polling yang ada **tidak dihapus**. Saat saluran tersambung, polling lonceng HP 60 dtk → 5 menit, dan polling Live Map dan
RFID tidak diubah di tahap 1. Saat terputus, kembali ke irama lama. Layar yang belum punya polling tidak diberi polling baru.

## 6. Jalur produksi dan proxy

- **Tanpa perubahan** `deploy/docker-compose.yml`, `Dockerfile.*`, atau `nginx-web.conf` bila uji §8-5 lolos.
- Yang harus dibuktikan di jalur produksi (bagian 4, **titik henti: izin pemilik per tindakan**):
  1. mode tepi VPS (`EDGE_MODE` di `.env` VPS: caddy, attach, atau nginx host);
  2. sinyal tiba ≤ 2 dtk lewat jalur penuh (tepi → kn-web → backend). Kalau `encode` Caddy atau nginx host menahan
     stream, perbaikannya satu blok konfigurasi (kecualikan `text/event-stream` dari `encode`, atau `proxy_buffering off`
     untuk `/api/live`). Perubahan itu diajukan ke pemilik dulu, tidak dikerjakan diam-diam;
  3. koneksi tidak terputus pada 300 dtk (detak menjaga `proxy_read_timeout`).
- Bila HTTP/1.1 di tepi: tetap aman karena satu koneksi per peramban (§5.6-1).

## 7. Bagian kirim

Prasyarat: perubahan handheld keputusan 1–4 (7 Des) sudah di-commit. Rancangan ini memakai `handheld_presence`.
Perubahan itu dibuat oleh sesi yang sama dengan rancangan ini, bukan oleh agen lain, dan isinya sudah final (lolos uji
backend dan uji host). Sesi ini meng-commit-nya sebelum bagian 1 dimulai: setelah uji di C5, atau langsung bila pemilik
memintanya. Bagian 1 dan 3 dimulai dari commit itu.

1. **Backend**: `live_bus.py`, `live_topics.py`, `LiveSignalMiddleware`, wadah konteks, `/api/live`, `/api/handheld/live`,
   `/api/live/status`, publish di `create_notification` dan `handheld_presence`, dan uji.
2. **Web fondasi + tahap 1**: `liveClient`, `useLive`, opsi `live` di `usePagedList`, pemuat per irisan App, banner form,
   penanda koneksi, layar §5.8, dan uji jest.
3. **Handheld**: `LiveClient`, pemasangan di tiga Activity, uji host, APK, dan uji di C5.
4. **Bukti menyeluruh + produksi** (titik henti): uji dua sesi, uji beban kecil, dan langkah §6.

Bagian 2 dan 3 sama-sama bergantung pada 1, tapi tidak saling bergantung.

## 8. Uji

1. **Backend (pytest, `backend/tests/test_live_*.py`)**:
   - hub menyaring entitas (PT A tidak menerima sinyal PT B, termasuk mode `all`);
   - penggabungan 250 ms;
   - antrean penuh → `bye`;
   - hitung ulang cakupan → sesi dicabut ditutup;
   - `Last-Event-ID` dalam/luar penyangga.
2. **Middleware**: hanya 2xx dan hanya metode tulis; pengecualian; peta topik dan ids; GET tidak memicu.
   Uji meja yang mencocokkan **setiap** awalan di §5.3 dengan endpoint nyata yang terdaftar di `app.routes`.
   **Penentuan PT (§5.4a)**, satu kasus per aturan:
   - operator handheld berizin PT A+B menyelesaikan cek muat SO milik B → sinyal tepat ke B, pengguna yang hanya
     berizin A tidak menerimanya;
   - penyetuju di mode "Semua" menyetujui dokumen PT B → tepat ke B;
   - antar-PT → kedua PT;
   - event pembaca RFID → sinyal umum tanpa `ids`/`actor`;
   - tiap alur tahap 1 jatuh di aturan 1–3.
3. **SSE endpoint**: autentikasi (tanpa token → 401), header jawaban, `hello`, detak, dan `bye disabled` saat `KN_LIVE=0`.
4. **Web (jest)**:
   - `useLive` menggabungkan dan menahan tab tersembunyi;
   - muat ulang `usePagedList` tidak mengubah halaman atau saringan dan tanpa spinner;
   - form terbuka tidak ditimpa;
   - pemilihan tab pemimpin.
5. **Dua sesi (runner Playwright `kn-uji-pw:1`)**: A membuat SO / menyetujui / menyelesaikan cek muat lewat API handheld →
   layar B berubah ≤ 2 dtk tanpa muat ulang. Ulangi setelah backend restart (sambung ulang + muat ulang). Ulangi dengan dua
   PT (B tidak berubah).
6. **Handheld**: uji host pembaca SSE (baris terpotong, komentar, `bye`, sambung ulang). Di C5: operator lain membuka tugas
   yang sama → label "sedang dikerjakan" muncul ≤ 2 dtk; transfer diterima di web → hilang dari daftar C5 ≤ 2 dtk.
7. **Beban kecil**: 50 koneksi + 20 simpanan/detik selama 1 menit di dev. Catat jumlah GET tambahan dan waktu jawab p95
   API (dibandingkan tanpa fitur).
8. Gate sekali pada pohon akhir (`03_LINGKUNGAN_UJI.md` §6).

## 9. Peluncuran

- Dev → bukti §8 → commit per bagian (ID unit blueprint dibuat saat rencana) → deploy produksi **hanya atas perintah
  pemilik** → langkah §6 → amati `/api/live/status` satu hari kerja.
- Mundur: `KN_LIVE=0` di `.env` backend lalu restart. Klien otomatis kembali ke polling.
- Handheld: APK baru dibagikan seperti biasa. Perangkat lama tetap jalan.

## 10. Risiko

| Risiko | Peredam |
|---|---|
| Badai muat ulang saat impor massal / banyak simpanan | Penggabungan 250 ms di server + 600 ms di klien, satu muat ulang berjalan, tab tersembunyi diam, uji beban §8-7 |
| Topik dampak silang terlewat → layar tidak berubah | Kelompok `wms` dan `approvals` lebar; uji dua sesi per alur tahap 1; polling cadangan tetap |
| Proxy tepi menahan stream | Uji §6 sebelum dinyatakan selesai; saklar `KN_LIVE=0` |
| Sinyal tiba sebelum tulisan latar selesai | Publish ulang di ujung task latar (§5.2-2); muat ulang susulan dari sinyal berikutnya atau polling cadangan |
| Kelak backend dijalankan beberapa proses | Hub hanya melihat proses sendiri. Dicatat di `docs/LOCAL_DEV.md` dan di docstring `services/live_bus.py` (`deploy/Dockerfile.backend` tidak diubah). Penggantinya Redis atau Mongo *capped*, sebagai proyek terpisah |
| Sinyal membocorkan nama pelaku ke rekan se-PT | Hanya ke pengguna yang berhak atas PT yang sama; nama pelaku sudah terlihat di jejak dokumen. Bila pemilik keberatan, cukup hapus `actor.name` |

## 11. Keputusan builder (periksa)

1. **SSE, bukan WebSocket.** Lolos proxy produksi tanpa diubah, bisa dipakai C5 tanpa pustaka, satu arah cukup.
   `/api/ws/track` (Live Map) tidak disentuh.
2. **`fetch` + pembaca stream**, bukan `EventSource`, supaya header autentikasi dan entitas sama dengan axios.
3. **Wadah konteks bersama** untuk entitas dan pelaku, bukan bergantung pada perambatan ContextVar.
4. **Sinyal disaring per entitas, tidak per izin modul.** Sinyal tidak membawa data; API tetap penjaga.
5. **Satu koneksi per peramban** (tab pemimpin), bukan per tab. Ini menghindari batas 6 koneksi HTTP/1.1 (dev
   `localhost:8001`, dan tepi yang mungkin HTTP/1.1).
6. Notifikasi tanpa `recipient_user` dikirim ke semua pelanggan entitasnya; klien hanya memuat ulang jumlah belum-dibaca.
7. Muat ulang diam + sorot baris baru 3 dtk + penanda "Langsung" kecil. Tanpa bunyi di web.
8. Saklar mati lewat env (`KN_LIVE`), bukan Pusat Pengaturan. Ini saklar teknis, bukan aturan bisnis (`02_STANDAR` §3).
9. Angka teknis (250 ms, 600 ms, 20/45 dtk, 5 menit) adalah konstanta bernama di satu tempat per sisi, bukan pengaturan.
10. Tahap 1 tidak menyentuh Live Map, layar RFID, atau gate.
11. **PT pemilik sinyal** ditentukan berlapis (§5.4a). Kalau PT tidak diketahui, yang dikirim sinyal umum tanpa id dan
    pelaku, tidak dibuang. Alasannya: dibuang berarti layar itu jatuh ke polling dan tidak seketika, sedangkan sinyal umum
    tidak menampilkan apa pun yang baru. Kalau pemilik ingin pemisahan PT yang mutlak, aturan 4 cukup diganti "buang"
    (satu baris). Akibatnya layar yang terkena kembali ke polling.

## 12. Untuk pemilik

Tidak ada keputusan bisnis yang terbuka di luar §11. Yang butuh izin Anda nanti adalah deploy produksi dan, bila perlu,
satu blok konfigurasi proxy (§6).

## 13. Perluasan 9 Des 2026 — semua alur RFID seketika

**Permintaan pemilik (9 Des):** "intinya untuk flow rfid ini minimal semua flow untuk rfid ini seketika". Ini
**menggantikan** §11-10 untuk layar RFID: layar RFID (web desktop, web HP, C5) ikut seketika sebelum produksi tahap 1a.
Dasar: inventaris 40 layar / 32 penulis / 16 celah (koordinator, HEAD `20ae3a4c`).

**Pendekatan sama** (§4–§5): sinyal tanpa isi → layar memuat ulang datanya sendiri. Yang baru hanya *dari mana* sinyal
terbit dan *siapa* yang mendengar.

**Batas gerbang.** Logika keputusan gerbang **tidak** diubah: `policy`/`gate_evaluator`, latch, aturan transaksi gerbang,
jalur `close` tetap sama (`docs/rfid/KEPUTUSAN_GATE_RFID.md` — butir terbuka K-RFID-03/04/05/08 menyangkut perangkat dan
kalibrasi, tidak menyangkut sinyal ke layar). Yang ditambah hanya `bus.publish(...)` sinkron (murah, tanpa `await`) pada
**kejadian**, tidak pernah per bacaan tag atau per detak perangkat.

**Sumber sinyal baru (server):**

| Kejadian | Tempat | Frekuensi |
|---|---|---|
| Lintasan gerbang **dibuka** (dokumen lintasan baru) | pembuat lintasan V2 (`rfid_v2_core`) | 1 per lintasan |
| Transaksi gerbang **selesai diproses** (tiba putaway, terima transfer, bukti keluar SJ, kasus periksa, `gate_txn_state`) | akhir pekerja `gate_txn_service._process` — termasuk ulangan sapuan | 1 per lintasan diproses; membawa `ids` dokumen sumber dan PT pemilik dokumen bila diketahui (agar layar pindai C5 yang membuka dokumen itu ikut) |
| Kasus periksa **"roll kurang"** baru saat dokumen ditutup | `gate_review_service.open_rolls_missing` | 1 per kasus |
| **Insiden** gerbang baru (jalur reader lama) dan perubahan putusan lintasan lama | `rfid_incident_service`, `rfid_ingest_service` | per insiden (sudah dedupe) |
| **Transisi** kesehatan reader (aktif/sembuh) | `rfid_v2_health.check_device` | jarang |
| Perangkat **kembali online** (detak pertama setelah basi) | penulis detak reader/printer | hanya saat transisi |
| Job cetak **diklaim printer** (klaim baru, bukan poll kosong atau perpanjangan) | `rfid_printer_protocol` klaim | 1 per job |

**Perbaikan klasifikasi:** `POST /rfid/printers/label-preview` (baca-saja) tidak bersinyal; `POST /rfid/roll-scans` (satu
per pindai HP) diberi topik sempit sendiri `roll-scans`, bukan `rfid`/`wms`/`inventory`; tulis handheld
`/api/handheld/tag-writes` dan `/api/handheld/devices` ikut topik `rfid`.

**Pendengar baru:** semua layar RFID yang menampilkan data server (tag & cetak, cetak-verifikasi, antrean printer + rincian
job, monitor/kios/lampu gerbang, riwayat lintasan, antrean periksa + rincian, keamanan/insiden, operasi U300, perangkat,
lokasi, sapu RFID, widget status printer, dasbor kesehatan WMS, potong tertunda) memasang `useLive` dengan topik `rfid`
(+`handheld` bila datanya bisa diubah C5) dan `anyEntity` (data gerbang/perangkat per gudang, gudang dipakai semua PT).
Tugas keluar web juga mendengar `rfid` (gate OUT). C5: Tulis Tag dan Pendaftaran memuat ulang diam saat ada sinyal,
kecuali sedang menulis tag.

**Yang tetap polling (sengaja):** kios/lampu putusan gerbang dan umur detak perangkat tetap polling sebagai pemeriksa
"masih tersambung" (sinyal hanya mempercepat perubahan); daftar 25 bacaan terakhir di monitor tetap polling 4 dtk (bacaan
tidak bersinyal); perangkat **jatuh offline** tidak berkejadian — terdeteksi dari umur detak di layar dan aturan kesehatan
5 menit; printer mengambil job tetap tiap 5 dtk (sisi mesin, bukan layar). Polling yang ada tidak dihapus atau
dikendurkan; sinyal menambah, tidak mengganti.

**Target & bukti:** sama dengan §8 — perubahan tampil ≤ 2 dtk di layar orang lain; uji dua sesi diperluas: lintasan
simulasi gerbang → monitor/U300/antrean periksa sesi lain berubah; job cetak dibuat → antrean printer sesi lain berubah.

## 14. Revisi radio C5 9 Des 2026 — jarak per mode, roll asing kuat/lemah (K-RFID-12/13/14)

**Asal:** uji alat C5 9 Des. Cek muat membaca sampai ±6–7 m (daya 20 dBm), sehingga roll yang hanya berdekatan ikut
terbaca dan langsung memblokir pengiriman; cari roll terasa baru mendeteksi ±4 m. Kalibrasi 9 Des (20 dBm, dalam
ruangan): RSSI −56 dBm @1 m, −63…−68 dBm @3–7 m (tidak monoton karena pantulan) → **jarak dikendalikan daya pancar**;
batas RSSI hanya penyaring tambahan. Keputusan pemilik: `docs/rfid/KEPUTUSAN_GATE_RFID.md` K-RFID-12, -13, -14.

**Perilaku:**
1. **Daya per mode + preset jangkauan.** Profil alat di ERP menyimpan, per jenis tugas, daya (dBm) untuk preset
   **Dekat / Normal / Jauh** + preset bawaan. C5 memasang daya preset aktif saat layar pindai dibuka dan saat operator
   mengganti preset; keluar layar → daya normal profil. Operator boleh memilih preset (K-RFID-14). Preset & daya yang
   dipakai ikut terkirim di setiap batch dan tercatat di ERP.
2. **Cek muat — roll asing kuat vs lemah (K-RFID-12).** Bacaan roll asing dengan RSSI ≥ `strong_rssi_dbm` = merah,
   memblokir (seperti sekarang). Di bawah ambang = abu-abu **"roll di sekitar"**: tidak dihitung asing, tidak memblokir,
   dikirim terpisah sebagai bukti (`nearby_reads`). Server menerapkan ambang yang sama sebagai pengaman (aplikasi lama).
3. **Keluarkan bacaan merah dengan alasan (K-RFID-12).** Sebelum kirim, operator boleh mengeluarkan satu bacaan asing
   merah dengan alasan: *Sudah dikeluarkan dari truk* / *Bacaan nyasar — roll di sekitar, tidak dimuat* / *Lainnya (isi
   catatan)*. (Pemilik 9 Des: deteksi roll asing tetap dipakai sebagai cek silang; pemegang C5 boleh mengecualikannya bila
   rollnya memang sudah dikeluarkan atau bacaannya nyasar.) Bacaan itu tidak
   dikirim sebagai bacaan; dikirim sebagai `excluded_reads` dan tampil di hasil cek muat di ERP (siapa, kapan, alasan).
4. **Cari roll sepeka mungkin (K-RFID-13).** Daya cari roll bawaan 30 dBm (maksimum C5); penunjuk tidak jatuh ke "Tidak
   terbaca" sebelum tag hilang `locate_hold_ms` (bawaan 3000 ms; sekarang 1500 ms).
5. **Penghitung sesudah hasil cek muat.** Sesudah dokumen selesai, angka Belum/Sudah/Roll asing tetap menunjukkan hasil
   pindaian terakhir (mis. 2 cocok · 1 kurang · 1 asing), bukan "0 dari 0 · Roll asing 3".
6. **Layar ERP "Radio C5"** (izin `rfid_device.configure`, lewat `PUT /api/handheld/devices/{id}/profile` yang sudah ada):
   tabel jenis tugas × preset (dBm), preset bawaan, ambang sinyal kuat cek muat, daya cari roll, jeda tahan cari roll,
   daya tulis. Perubahan tercatat (audit yang sudah ada). Nilai sampai ke C5 lewat pengambilan profil yang sudah ada.

**Antarmuka (mengikat Task 20–22):**
- Profil `rfid` ditambah (nilai = titik awal, disetel ulang lewat layar ERP setelah kalibrasi):
  `"range": {"default": {"near": 14, "normal": 20, "far": 30, "default_preset": "normal"},
  "outbound_so": {"near": 8, "normal": 10, "far": 14, "default_preset": "near", "strong_rssi_dbm": -60},
  "outbound_sample": {"near": 8, "normal": 10, "far": 14, "default_preset": "near", "strong_rssi_dbm": -60},
  "cycle_count": {"near": 14, "normal": 20, "far": 30, "default_preset": "far"}}`,
  (pemilik 9 Des: bawaan per mode — muat = rendah/Dekat, opname = Jauh, cari roll = jauh/maksimum, lainnya = Normal),
  `"locate_power_dbm": 30`, `"locate_hold_ms": 3000`. Jenis tugas tanpa baris sendiri memakai `default`. Batas: dBm
  `min_power_dbm..max_power_dbm` (5..30), `strong_rssi_dbm` −90..−30, `locate_hold_ms` 500..10000, preset ∈
  {near, normal, far}.
- Batch `POST /api/handheld/batches` ditambah (semua opsional, aplikasi lama tetap jalan): `range_preset`
  ("near"|"normal"|"far"), `power_dbm` (int), `excluded_reads` ≤ 50 × `{epc, rssi, reason: "removed"|"nearby"|"other",
  note ≤ 200}`, `nearby_reads` ≤ 200 × `{epc, rssi}`. Tidak masuk `_digest_body` (bukan efek bisnis), tetapi disimpan.
- Sesi cek muat (`rfid_verify_sessions`, dibaca `GET /api/outbound/so/{id}/loading-check`) ditambah: `scan_ranges[]`
  `{preset, power_dbm, at, by}`, `excluded_reads[]` `{epc, roll_no, rssi, reason, note, by, at}`, `nearby_reads[]`
  `{epc, rssi, at}` (unik per EPC, maks. 200).

**Bukan cakupan:** gerbang U300 (aturan K-RFID-09 sudah ada), registrasi, tulis tag (daya tulis tetap terpisah).
