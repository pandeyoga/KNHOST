# 02 — Arsitektur & kontrak API handheld (`/api/handheld`, versi 1.0)

## 1. Lapisan aplikasi
```
UI (Activity, programatik)  ──►  core (Java murni, diuji di host)  ──►  ApiClient ──► ERP /api/handheld/*
        │                         ScanController ─► C72HardwareAdapter ◄── ChainwayC72Adapter (SDK) | SimulatedHardware
        │                         DocMatcher · Snapshot · RegistrationForm · WriteFlow · LocateMeter · BenchRunner
        └── App: utas io (HTTP/SQLite) · radio (SDK) · sync (antrean berkala)   Store ◄── SqliteStore | MemoryStore
```
- **C72HardwareAdapter** (spesifikasi Kubus 02 §2.2) memisahkan SDK dari logika: `initialize(profile)`, `beginInventory`,
  `stopInventory`, `capabilities`, `writeEpc`, `readSingle`, `startLocate/stopLocate`, `openBarcode/startBarcode`,
  `battery`, `release`. Hanya `ChainwayC72Adapter` yang mengimpor `com.rscja.*`. Callback SDK hanya menyalin ke
  `ReadAggregator` (tanpa I/O, tanpa kunci kontrol → tidak deadlock saat `stopInventory`).
- **Satu pemilik radio** (`ScanController`): pemicu ganda tidak membuka sesi kedua; tulis/cari/diagnostik memegang radio
  eksklusif (`acquire`). Panggilan SDK di utas `radio`, HTTP di `io`/`sync` — UI thread tidak memblok.
- **Lapisan tugas = adaptor API** (`ApiClient`, `TaskKind`, `Snapshot`): aplikasi hanya mengenal kode jenis tugas dan
  bentuk snapshot. Bila model tugas ERP berubah (audit UI paralel), cukup server `handheld_tasks.py` + `ApiClient`.

## 2. State & penyimpanan
UNPROVISIONED → READY (device key) → AUTHENTICATED (sesi ERP + sesi operator) → per dokumen: snapshot → SCANNING →
draf tahan-mati → antrean → ACK/konflik → (selesaikan). Tabel SQLite `kn-c72-v1.db` (WAL):

| Tabel | Isi |
|---|---|
| `outbox` | kiriman persist-before-send: `id` = ID idempotensi klien, `body` tidak pernah diubah, status `pending/done/conflict/rejected/blocked/archived`, `attempts`, `next_due`, `user_id` + `op_session` pemilik |
| `snapshots` | daftar yang diharapkan per dokumen (cache baca, semua halaman digabung) |
| `doc_codes` | status lokal per EPC/label per dokumen: `queued`, `acked`, `conflict` (+ pesan), `extra` |
| `epc_pool` | cadangan EPC Daftar Awal per sesi: `free → taken → used` (EPC yang gagal ditulis tidak dipakai ulang) |
| `reg_lines` | baris Daftar Awal yang ditangkap di HP (form + foto) + hasil ERP |
| `kv`, `audit`, `bench` | setelan/sesi/draf pindai, jejak lokal (≤ 5000), hasil uji meja |

Kredensial (device key, token sesi) terenkripsi AES-GCM (Android Keystore); sandi tidak disimpan; backup dimatikan.
Logout/ganti operator/update/reboot **tidak** menghapus antrean (HH-08). Migrasi skema berikutnya wajib menyalin.

## 3. Sinkron (`SyncEngine`)
- Hanya item milik operator yang login (`user_id`) yang dikirim; server juga menolak `OPERATOR_MISMATCH`.
- Urutan per dokumen dijaga (Selesaikan tidak menyalip batch dokumen yang sama); dokumen lain tidak tertahan.
- **HTTP 200 = hasil final** (`status: accepted | conflict | rejected`) → tidak diulang. Galat sementara (jaringan, 5xx,
  429/`Retry-After`, `REQUEST_IN_PROGRESS`, `SAGA_IN_PROGRESS`) → ulang dengan **ID & isi sama**, backoff 2 dtk ×2 …
  maks profil (5 mnt) ±20 %. 401 → login ulang (antrean utuh). `DEVICE_*` → provisioning. `IDEMPOTENCY_CONFLICT` →
  ditahan untuk peninjauan ber-PIN.

## 4. Kontrak HTTP
Identitas: **`X-Device-Key`** (perangkat; hash SHA-256 di `rfid_devices`, `type=handheld`) dan **`Authorization: Bearer`**
(sesi ERP operator). Endpoint kerja WAJIB keduanya. Galat: `{"detail": {"code","message","retryable","details"}}`.
Mutasi idempoten: `client_batch_id` / `client_request_id` di badan (atau header `Idempotency-Key`), 8–80 karakter.

| Method & path | Identitas | Fungsi |
|---|---|---|
| `GET /device/config?app_version=` | perangkat | binding (gudang, site, cakupan), `profile` + `profile_version`, `kinds`, `limits`, `server_time` |
| `POST /session/start` `{app_version}` | keduanya | ikat operator↔perangkat; menutup sesi operator lama perangkat (ganti operator) |
| `POST /session/end` `{operator_session_id, reason}` | keduanya | tutup sesi operator |
| `GET /me` | keduanya | pengguna, gudang efektif (perangkat ∩ lokasi kerja), jenis tugas + izin |
| `GET /tasks/summary` | keduanya | jumlah dokumen terbuka per jenis |
| `GET /tasks?kind=&q=&limit=` | keduanya + izin jenis | daftar dokumen |
| `GET /tasks/{kind}/{doc_id}/expected?offset=&limit=&start=` | keduanya + izin | yang diharapkan (≤ 5000 baris/halaman); `start=true` membuka sesi cek muat/opname/verifikasi |
| `POST /batches` | keduanya + izin | satu pindai massal satu dokumen (lihat §5) |
| `POST /tasks/{kind}/{doc_id}/complete` `{client_request_id, session_id}` | keduanya + izin | selesaikan sesi (cek muat, opname, verifikasi cetak) |
| `POST /tasks/cutting/{task_id}/cut` `{client_request_id, epc\|roll_id, actual_length, reason}` | keduanya + `wms.scan` | potong sampel |
| `GET /lookup?code=` · `GET /untagged?warehouse_id=` | keduanya + `wms.view` | cari roll (EPC/no. roll/ID) · roll belum bertag |
| `POST /tag-writes` `{client_request_id, code}` | keduanya + `wms.scan` | niat tulis + EPC baru (tag lama tetap berlaku) |
| `POST /tag-writes/{id}/confirm` `{client_request_id, verified_epc, tid, rssi, attempts}` | keduanya + `wms.scan` | baca ulang cocok → retire tag lama, aktifkan tag baru |
| `POST /tag-writes/{id}/fail` `{reason}` | keduanya + `wms.scan` | tutup niat (EPC tidak dipakai) |
| `GET /registration/catalog` | keduanya + `inventory.cycle_count` | katalog produk aktif bersatuan dasar (cache offline) |
| `POST /registration/{sid}/epc-pool` `{count≤200}` | keduanya + idem | cadangan EPC sistem untuk perangkat ini (diisi sampai `count`) |
| `POST /registration/{sid}/label-decode` · `/racks/{rack_id}` · `/lines/mark-written` | keduanya + idem | urai label supplier · rak selesai · tandai tertulis |
| `GET/POST /devices`, `POST /devices/{id}/rotate-key\|revoke\|enable`, `PUT /devices/{id}/profile`, `GET /devices/{id}/activity` | pengguna (admin; cabut: admin/admin gudang; baca: `wms.view`) | registri perangkat & jejak siapa-perangkat-apa |

Izin jenis tugas = izin endpoint web asal: `putaway_in`/`outbound_*` → `wms.update`; `transfer_in` → `transfer.update`;
`cutting`/`cycle_count`/`print_verify` → `wms.scan`; `registration` → `inventory.cycle_count`.

`doc_id`: PA id · transfer id · `<order_id>~<warehouse_id>` (cek muat) · warehouse id (opname) · print job id · task id
(potong) · sesi pendaftaran id · id daftar kirim `mip_…` (kirim makloon, §4a).

**Snapshot** (`expected`): `version` = sidik STRUKTUR (anggota + dokumen terbuka/tertutup + sesi), bukan progres;
`rows[] {roll_id, roll_no, epc, state: pending|done|exception|returned, sku, product_name, qty, unit, lot, bin_code}`,
`untagged[]`, `counts`, `qty_by_unit`, `closed`, `needs_start`, `session_id`, `labels_allowed`, `registration{}`/`task{}`.

## 4a. Jenis `outbound_makloon` — Kirim makloon (APK 0.3.0-lab, GRG)
Cek muat daftar kirim roll utuh ke mitra makloon (spec `docs/superpowers/specs/2026-12-16-greige-keluar-per-yard-design.md`
§8). Tugas ini **hanya merekam bukti**; kirim bahan tetap dari web (`makloon_order.issue`).
- **Jenis** (`kinds[]`): `{"code": "outbound_makloon", "label": "Keluar · Makloon", "hint": "Cek muat kirim bahan ke mitra
  makloon", "complete": true}`, urutan 9, izin `wms.update` (sama dengan cek muat SO). Di aplikasi: `TaskKind.OUTBOUND_MAKLOON`
  (alur BULK, butuh Selesaikan, tidak memutasi saat kirim), ubin **Kirim makloon** (ikon truk).
- **Kompatibilitas:** server **tidak mengirim** jenis ini (`/device/config`, `/session/start`, `/me`, `/tasks/summary`)
  bila versi APK yang dilaporkan **di bawah 0.3.0** (APK 0.2.0-lab tidak pernah melihatnya). Versi = `app_version`
  permintaan itu → laporan terakhir alat → sesi operator; tanpa versi (web, uji) = tampil. Aplikasi melaporkan
  `BuildConfig.VERSION_NAME` (`0.3.0-lab`) lewat `/device/config?app_version=` dan `/session/start`, jadi sesudah APK
  dipasang cukup membuka aplikasi (tidak perlu login ulang). `MIN_APP_VERSION` server tetap `0.1.0`; jenis lama dan
  bentuk jawaban batch/complete jenis lama tidak berubah.
- **Dokumen** = daftar kirim (`doc_id` = `mip_…`). Baris daftar tugas menambah `subtitle` (`{n} roll · target {T} {unit}
  (±{p}%)`), `status` `draft | loading | checked` (`Siap muat` / `Sedang dicek` / `Sudah dicek · tunggu kirim di ERP`),
  `counts_as_task` (hanya `draft`/`loading`), `order {mko_id, step_seq}`, `mko_number`, `target_qty`, `unit`, `toleransi_pct`.
- **Snapshot** (`expected`): bentuk umum §4 + `labels_allowed: false` dan blok **`makloon`**:
  ```json
  "makloon": {"target_qty": 600.0, "unit": "yard", "toleransi_pct": 3.0, "batas_bawah": 582.0, "batas_atas": 618.0,
              "mitra": "…", "mko_number": "KSC/MKO-00001", "step_seq": 1, "plan_status": "loading",
              "gerbang_out": false, "last_check": null}
  ```
  `rows[].qty` = panjang TERKINI roll (float), `unit`, `lot`, `bin_code`. Tanpa sesi (`draft`/`checked`) → `needs_start`,
  baris = roll daftar ber-tag aktif `pending`; sesi terbuka → `open` + `pending`/`done`; `issued`/`cancelled` → `closed`,
  tanpa baris. `last_check` (hasil cek yang berlaku) = `{session_id, result, shipped_qty, shipped_count, kembalikan_count,
  tidak_dimuat_count, dalam_toleransi, selisih_pct, checked_at}` → banner hasil, angka kartu target (selama sesi belum
  dibuka lagi; juga di alat lain), dan tombol *Ulang cek muat* saat dibuka ulang.
  `gerbang_out` = gudang punya gerbang OUT terkonfigurasi → hasil bersih menambah kalimat urutan gerbang.
- **Batch:** bentuk sama dengan cek muat SO (bacaan + `excluded_reads`/`nearby_reads` + preset/daya, K-RFID-12/14). Label
  ditolak (`labels_allowed: false`). Alasan Keluarkan `removed` tampil **"Sudah dikembalikan / dikeluarkan dari truk"** di
  jenis ini (kode server sama dengan SO). Daftar/SPK dibatalkan atau langkah sudah dikirim → `DOC_CLOSED`.
- **Selesaikan** → `{"status": "accepted", "result": "clean|with_issues|simulated", "session": {…, "matched", "missing",
  "extra"}, "makloon": {"shipped_qty", "shipped_count", "dalam_toleransi", "selisih_pct", "kembalikan_count"}}`.
  `matched` = roll daftar terbaca (dicatat keluar), `missing` = tidak dimuat (**tidak** membuat hasil kotor), `extra` =
  kembalikan (asing kuat yang tidak dikeluarkan + pengecualian yang ditolak ERP). Sesi yang sudah dibatalkan di web →
  `conflict` `DOC_CLOSED`.
- **Radio:** baris profil `rfid.range.outbound_makloon` = baris muat (Dekat 8 · Normal 10 · Jauh 14 dBm, preset Dekat,
  `strong_rssi_dbm` −60); bawaan yang sama di `RangeMode.BUILTIN` bila profil ERP lama tanpa `range`.
- **Seketika:** topik `makloon-orders` (`TaskKind.liveTopic`), ikut di `LiveClient.HANDHELD_TOPICS`. Layar pindai jenis
  ini memuat ulang saat ada tulisan web Order Makloon (topik `makloon-orders` tanpa `handheld`, mis. daftar diubah/dibatalkan,
  cek dibatalkan, bahan dikirim); tulisan C5 dicocokkan per id dokumen/sesi seperti jenis lain.
- **Logika layar** (`core/LoadTarget`, diuji host): total kartu target = Σ `qty` baris daftar yang terbaca / antre /
  diterima ERP di alat atau `done` di server; status `KURANG` (abu-abu) / `PAS` (hijau) / `LEBIH` (merah) terhadap
  `batas_bawah`–`batas_atas` dengan ε 0,005 (sama dengan server); angka tanpa locale (ribuan titik, satu desimal koma).
  Teks: kartu `Terpindai {total} / {T} {unit} · {n} roll · batas {bawah}–{atas}`; baris asing kuat `Bukan daftar kirim ·
  KEMBALIKAN ke rak` (yang lemah tetap abu-abu "Roll di sekitar"); hasil spec §8.2. `LoadTargetCard` hanya tampilan;
  `ScanActivity` hanya kait (bertanda `GRG`, semuanya dijaga `target != null` / jenis ini).

## 4b. Info roll, Ubah data roll, Cetak ulang label (ADAPTASI P3/P4, untuk APK 0.5.0-lab)
Spec `docs/superpowers/specs/2026-12-20-mode-adaptasi-inventory-design.md` §6.4–§6.5, §7, §8. Satu sumber dengan popup ERP
(`roll_timeline_service.roll_info`, `roll_correction_service.correct_roll`). Cakupan semua rute = PT operator ∩ gudang
perangkat ∩ lokasi kerja; roll di luar cakupan / tidak ada → **404 `ROLL_NOT_FOUND`** (tanpa isi, tidak disimpan).
Cari roll dari tag tetap lewat `GET /lookup?code=` → `roll.id`.

| Method & path | Izin | Fungsi |
|---|---|---|
| `GET /rolls/{roll_id}/info` | `wms.view` | kartu + Riwayat + Dokumen + izin tombol. HANYA membaca: tidak mencatat pindai (`roll_scans`/`rfid_reads`/`last_scan`) |
| `POST /rolls/{roll_id}/correct` | `inventory.correct_roll` | Ubah data roll — hanya online (tanpa antrean offline); `Idempotency-Key` WAJIB |
| `POST /rolls/{roll_id}/reprint-label` | `wms.print` | cetak ulang label (printer RFID gudang roll), alasan `data_changed`; `Idempotency-Key` opsional. **Sejak KODE Task 8 (22 Des, ruling R-T8a) server mengganti tag**: EPC BARU ditulis ke chip, tag lama dipensiunkan (label teks saja di stok berchip = chip kosong → bacaan nyasar) |

**`GET /rolls/{id}/info` → 200**
```
{ roll: {id, roll_no, product_name, sku, lot, dye_lot, grade, length_remaining, unit, status, status_label,
         warehouse_name, bin_code, owner_name, epc_tail, label_outdated, warehouse_id, bin_id, note, …tambahan ERP},
  documents: [{type, id, number, label, status, status_label, link}],
  events: [{at, kind, title, doc_number, qty_delta, from, to, actor, note}],
  expected: {length_remaining, lot, grade, bin_id},
  aturan_koreksi: {alasan_min, status_boleh: [..]},
  can_correct, can_reprint }
```
- `roll.lot` = nomor lot ERP (jangan dipakai sebagai isian "Lot"); "Lot" yang dilihat & diubah staf = **`expected.lot`**
  (teks lot persis di kain = `dye_lot`). `epc_tail` = 8 huruf terakhir EPC (layar: "Tag …ABCD1234", tanpa EPC penuh).
- `label_outdated` = qty, lot, atau grade berubah sejak label terakhir dicetak → tawarkan Cetak ulang label.
- `documents[].type` ∈ `po, grn, manual_receipt, registration, cycle_count, so, delivery_note, manual_issue, transfer,
  putaway_order, interco, return, subcon, roll_correction, print_job, parent_roll, child_roll`; tampilkan `status_label`
  (Indonesia, dari server — aplikasi tidak butuh kosakata status sendiri); `status` = kode mentah.
- `events[]` berurut waktu naik; `kind` ∈ `acquired, cut, status, movement, correction, qc, hold, tag, print, verify,
  putaway, gate, scan, loading`; `qty_delta` bertanda (masuk +, keluar −; `null` = tanpa perubahan qty). Nomor yang
  tidak bisa dibaca / milik PT lain tampil "dokumen lain" / "dokumen PT lain" (bukan kode teknis).
- `expected` = **persis** isi `expected` untuk `correct` (salin apa adanya). `aturan_koreksi.alasan_min` = panjang alasan
  minimal; tombol Ubah data aktif bila `can_correct` dan `roll.status ∈ aturan_koreksi.status_boleh` (server tetap
  memeriksa). Tombol Cetak ulang label: `can_reprint` dan `epc_tail` terisi (roll bertag aktif).

**`POST /rolls/{id}/correct`** — header `Idempotency-Key` (atau `client_request_id` di badan), 8–80 huruf; badan:
```
{ changes: {qty?, unit?, lot?, grade?, bin_id?, note?},   // hanya yang berubah; kunci lain → 400
  reason: "…",                                           // ≥ aturan_koreksi.alasan_min huruf
  expected: <info.expected apa adanya>,
  operator_session_id?, user_id? }
```
`qty` angka atau teks ("52,5") dalam satuan roll (`unit` = satuan input lain, dikonversi server); `qty` 0 = roll habis
(tidak boleh bersama perubahan lain); `bin_id` = rak di gudang roll. Produk/SKU tidak bisa diubah.
→ **200** `{status: "applied", roll: {id, roll_no, length_remaining, unit, lot, grade, bin_id, bin_code, status,
status_label, note}, applied: [field], label_outdated, label_outdated_fields, movement_ids, id, number ("KOR-<roll>-<n>"),
journal_id, gl_status, adaptasi, client_request_id, server_time, replay}`. `roll` sesudah koreksi = `expected` koreksi
berikutnya (`lot` = lot tampil).

Galat `{"detail": {code, message, …}}` (selalu ada `code` & `message`; hasil yang diputar ulang juga membawa
`retryable: false`, `details`, `replay`). Kolom "Disimpan" = jawaban yang sama diputar ulang untuk kunci yang sama:

| Kode | HTTP | Disimpan & diputar ulang untuk kunci yang sama? | Tindakan aplikasi |
|---|---|---|---|
| `ROLL_CHANGED` + `detail.roll` (data terbaru) | 409 | ya | tampilkan data terbaru, staf isi ulang → kirim dengan **kunci BARU** dan `expected` = `detail.roll` |
| `ROLL_BUSY` + `detail.roll` | 409 | **tidak** (sementara) | koreksi lain sedang berjalan — ulang dengan **kunci sama** sebentar lagi |
| `ROLL_RESERVED` (pesan menyebut nomor dokumen), `ROLL_MOVING`, `ROLL_NOT_PHYSICAL`, `REGISTRATION_FREEZE`, `BIN_CAPACITY_FULL`, periode tertutup | 409 | ya | tampilkan pesan; tidak diulang |
| validasi: `FIELD_NOT_EDITABLE`, `REASON_REQUIRED`, `EXPECTED_REQUIRED`, `NO_CHANGE`, `QTY_INVALID`, `UNIT_WITHOUT_QTY`, `QTY_ZERO_WITH_OTHERS`, `LOT_REQUIRED`, `GRADE_INVALID`, `BIN_REQUIRED`, `BIN_INVALID`, aturan rak (400 berpesan) | 400 | ya | perbaiki isian (kunci baru) |
| `MODE_ADAPTASI_TAK_TERBACA` | 503 | **tidak** | ulang dengan kunci sama nanti |
| `CORRECTION_FAILED` (galat sistem) | 500 | **tidak** | bila `detail.status == "partial"` sebagian sudah berlaku → muat ulang `info` (expected baru) sebelum mengulang |
| `ROLL_NOT_FOUND` / `PERMISSION_DENIED` | 404/403 | tidak (sebelum idempotensi) | tampilkan |
| `IDEMPOTENCY_KEY_REQUIRED` / `IDEMPOTENCY_CONFLICT` / `REQUEST_IN_PROGRESS` | 400/409/409 | — | lihat §6 |

Galat yang terjadi SESUDAH perubahan pertama membawa jejak koreksi: `detail.correction_id`, `detail.number`,
`detail.applied` (field yang sudah berlaku), `detail.status` (`partial` / `failed`), `detail.label_outdated`,
`detail.roll` (data sekarang). Pemeriksaan aturan (status roll, pencadang, zona beku, periode, rak/kapasitas, mode adaptasi)
dijalankan SEBELUM perubahan pertama, jadi `partial` hanya terjadi bila roll berubah bersamaan atau galat sistem.
Kirim ulang badan SAMA dengan kunci sama → hasil tersimpan (`replay: true`); badan berbeda → `IDEMPOTENCY_CONFLICT`.

**`POST /rolls/{id}/reprint-label`** `{note?, client_request_id?}` (+ `Idempotency-Key` opsional — dengan kunci, kirim
ulang tidak membuat job ganda) → **200** `{status: "applied", job_id, job_number, printer_state, printer_warning}`;
`printer_state` ∈ `ready, not_ready, offline, no_printer` (`printer_warning` = kalimat untuk layar). Roll tanpa tag aktif
→ 400 berpesan (cetak tag lewat Cetak & Verifikasi). **KODE Task 8 (server, kontrak sama):** job = ganti tag (`rfid_tag`,
source `retag`, EPC baru; tag lama pensiun saat job dibuat) → muncul sebagai tugas "Cek label cetak"; roll yang tagnya
masih di antrean/tinjauan cetak atau sedang dipindah → 409 berpesan. Teks konfirmasi APK 0.5.0-lab "Tag di roll tetap
sama" tidak tepat lagi — **diperbaiki di 0.5.1-lab** ("Label baru dengan tag (EPC) baru dicetak — cabut label lama dari roll,
lalu tempel label baru."; `core/RollInfo.reprint*Text`, uji host `RollInfoTest`).

**Klien C5 0.5.0-lab** (`RollInfoActivity`, `RollEditActivity`; logika host-teruji `core/RollInfo`, `core/RollEditForm`,
`core/NearestTag`, `core/ReprintKeys`, `ErrorPolicy.staffText`): Info dibuka dari ubin Beranda *Info roll* (tahan picu → tag
terkuat dengan daya preset Dekat baris `rfid.range.roll_info`/`default` — daya yang gagal dipasang = tidak membaca; selisih ≥
`write.min_rssi_gap_db` → `/lookup` → `/info`), ketuk baris layar pindai (`roll_id` snapshot; tag lain lewat `/lookup`), dan
tombol *Info* di Cari roll.
- **Ubah data:** hanya field berubah + `expected` info apa adanya; lot > 80 / catatan > 500 / alasan > 500 huruf DITOLAK di alat
  dengan pesan (tidak dipotong). Kunci `kor-<uuid>` dipakai ulang HANYA untuk badan identik sesudah galat sementara (jaringan,
  `ROLL_BUSY`, `REQUEST_IN_PROGRESS`, 503, 5xx tanpa `partial`). `ROLL_CHANGED` → isian & `expected` = `detail.roll`, kunci baru;
  `detail.status == "partial"` → muat ulang `/info`, kunci baru; **`IDEMPOTENCY_CONFLICT` → muat ulang `/info` + kunci baru**
  (tidak ditahan seperti antrean §6: kiriman online tidak disimpan di alat, dan CAS `expected` mencegah perubahan dobel bila kunci
  lama ternyata sudah berlaku). Tombol kembali ditahan selama menyimpan.
- **Rak** dikirim sebagai **kode rak** (ketik/pindai label — API handheld tidak punya daftar id rak). Server mengurai id ATAU kode
  (`placement_rules.resolve_bin`) **di awal, SEBELUM semua pemeriksaan** (zona beku, aturan/kapasitas rak) dan tulisan pertama;
  kode yang tidak dikenal → 400 `BIN_INVALID` tanpa perubahan apa pun (perbaikan `e51d2139`, cabang `adaptasi-p34`).
- Qty 0 (roll habis) tidak dibuka di C5 (dari ERP). Alasan tombol Ubah data mati disusun dari `aturan_koreksi.status_boleh`
  (status roll tidak termasuk) + label status server; kode status tidak ditampilkan.
- **Cetak ulang:** kunci `rpl-<uuid>` PER ROLL, dipertahankan selama percobaan terakhir roll itu berakhir sementara (juga sesudah
  layar memuat ulang / membaca roll yang sama lagi); kunci baru hanya sesudah hasil final (sukses / ditolak) atau untuk roll
  lain. Jawaban `replay: true` → "sudah terkirim tadi — tidak dicetak dua kali".
- **Pesan galat:** pesan KNHOST (berkode/teks Indonesia) apa adanya; 5xx tanpa JSON (proxy 502/504, HTML), "Not Found", daftar
  validasi JSON → kalimat sehari-hari ("Server sedang bermasalah, coba lagi sebentar."); field `applied` tak dikenal → "data lain".

## 4c. Barang Keluar dari C5 (C5-BKL, APK 0.5.2-lab)
Kontrak lengkap: `.superpowers/sdd/2026-12-22-kode-produk-baru/c5-bkl-kontrak.md` (backend `c6316f26`:
`backend/services/handheld_manual_issue.py` → `manual_issue_service` create + post — jalur BKL ERP yang sama).
Izin `inventory.manual_out` + `wms.scan`; cakupan PT penugasan bermode adaptasi ∩ gudang perangkat ∩ lokasi kerja. Galat =
HTTP 4xx/5xx + `detail` (→ `ApiException.detail`). Ubin Beranda: `features.manual_issue` di `/me` atau `/tasks/summary`
(tidak ada = ERP lama → ubin tersembunyi).

| Method & path | Fungsi (C5) |
|---|---|
| `GET /manual-issues/options` | PT (`dua_orang`, `warehouse_ids`, `tujuan[]` + `keterangan_wajib`, `tujuan_error`) + `warehouses` + batas |
| `POST /manual-issues/preview` | `{entity_id, warehouse_id, epcs}` — SEMUA EPC terkumpul tiap kali; hanya membaca, tanpa kunci |
| `POST /manual-issues` | `{client_request_id, operator_session_id, user_id, entity_id, warehouse_id, tujuan, note, recipient_name, roll_ids}`; `Idempotency-Key` WAJIB |

- Logika layar di `core/ManualIssue` (teruji host `tests/ManualIssueTest`): kelompok per produk (urut nama, tanpa beda huruf
  besar) + total per satuan dihitung C5 dari `accepted` − roll dihapus staf − roll berubah (409); `groups`/`totals` pratinjau
  server tidak dipakai (penghapusan = urusan C5). Hanya EPC 24 hex KNHOST dikirim; bacaan lain dihitung "diabaikan".
- **Kunci:** `bkl-<uuid>` per **sidik badan** (`Json.canonical` badan tanpa `client_request_id`) lewat `ReprintKeys`; kunci
  dipertahankan selama percobaan terakhir badan itu `ErrorPolicy.classify == RETRY`, dan **daftar dikunci** (tanpa hapus/pindai)
  sampai kiriman ulang berhasil/final — kiriman ulang selalu badan sama. Kunci di header + `client_request_id`.
- **Galat Keluarkan** (`ManualIssue.classify`): RETRY → *Kirim ulang*; 409 `ROLL_BERUBAH` + `detail.rolls` → roll ditandai
  "Tidak ikut" (alasan ERP); `detail.cancelled: true` / `ROLL_BERUBAH` tanpa daftar / `ROLL_TIDAK_TERSEDIA` → periksa ulang;
  `cancelled: false` → pesan "Selesaikan BKL-… di ERP"; `KETERANGAN_WAJIB`/`TUJUAN_TIDAK_DIKENAL`/`PT_WAJIB`/`GUDANG_WAJIB` →
  kembali ke isian; lainnya → pesan ERP.
- Radio: `ScanController.Mode.COLLECTING` (eksklusif), daya `range("manual_issue").near`, gagal pasang daya Dekat → tidak
  membaca; daya normal profil dipulihkan di `finally`. Mode simulasi → Keluarkan ditahan di C5 (server tidak punya penanda simulasi).

## 5. Batch pindai (`POST /batches`)
```json
{"client_batch_id":"b-2f0…","kind":"putaway_in","doc_id":"pa_…","session_id":null,"snapshot_version":"9c1…",
 "operator_session_id":"hos_…","user_id":"usr_…","device_time":"2026-11-09T01:00:00Z","clock_offset_ms":1200,
 "clock_synced":true,"captured_from":"…","captured_to":"…","simulated":false,
 "reads":[{"epc":"E2…","rssi":-55.5,"count":3,"first_seen":"…","last_seen":"…","tid":null}],
 "labels":["ROLLNO"],"label_reason":"","bin_id":"","lines":[]}
```
Respons (disimpan; kiriman ulang badan sama → `replay: true`; ID sama isi beda → 409 `IDEMPOTENCY_CONFLICT`):
```json
{"status":"accepted","kind":"putaway_in","doc_id":"pa_…","snapshot_stale":false,"current_version":"9c1…",
 "items":[{"ref":"E2…","result":"arrived","conflict":false,"message":"…","roll_id":"…","roll_no":"…"}],
 "summary":{"total":3,"arrived":2,"extra":1,"conflict":0},"doc":{"status":"partially_received","done":2,"pending":2},
 "client_request_id":"b-2f0…","server_time":"…","replay":false}
```
`result` per item: `arrived`/`received`/`matched` · `already` · `extra` (bukan dokumen — diabaikan, tidak jadi
exception "salah kirim") · `conflict` (roll berubah saat offline / aturan gudang menolak) · `needs_rfid` ·
`needs_override` · `exception_recorded` · `saved`/`invalid` (Daftar Awal). Dokumen tertutup → `status: conflict`,
`error.code: DOC_CLOSED`. `simulated: true` hanya untuk sesi bukti (server mencatat `simulated`); tiba/terima/daftar →
`SIMULATION_NOT_ALLOWED`. Server menyimpan bacaan mentah (≤ 2000), `device_time`, `clock_skew_ms`, operator & perangkat.

Daftar Awal: `lines[] {client_line_id, epc, written, captured_at, bin_id, owner_entity_id, product_id | unrecognized+note,
qty, unit, length_from_label, lot, dye_lot, grade, old_roll_no, label_raw}`. Mode sistem: EPC wajib cadangan perangkat
ini untuk sesi ini; `written=true` → `mark_written`. Kirim ulang baris yang sama → `saved` "sudah tersimpan sebelumnya".

## 6. Kode galat utama
| Kode | HTTP | Tindakan aplikasi |
|---|---|---|
| `DEVICE_KEY_REQUIRED` / `DEVICE_KEY_INVALID` / `DEVICE_DISABLED` / `DEVICE_NOT_HANDHELD` | 401/403 | berhenti; provisioning ulang (PIN) |
| (401 tanpa kode) | 401 | login ulang operator; antrean utuh |
| `PERMISSION_DENIED`, `SCOPE_DENIED`, `KIND_UNKNOWN`, `DOC_NOT_FOUND` | 403/404 | tampilkan; tidak diulang |
| `OPERATOR_MISMATCH` | 409 | item milik operator lain — tunggu operator itu |
| `IDEMPOTENCY_CONFLICT` | 409 | tahan, tinjau (PIN) — jangan ganti ID |
| `REQUEST_IN_PROGRESS`, `SAGA_IN_PROGRESS`, `EPC_GENERATION_FAILED` | 409/503 | ulang dengan ID sama |
| `SESSION_REQUIRED`/`SESSION_NOT_FOUND`/`SESSION_MISMATCH`, `COMPLETE_NOT_SUPPORTED`, `PROFILE_INVALID` | 400/404/409 | kontrak — perbaiki aplikasi/konfigurasi |
| Info / Ubah data / Cetak ulang label (`ROLL_CHANGED`, `ROLL_BUSY`, `CORRECTION_FAILED`, …) | 400/409/500/503 | lihat §4b |

## 7. Pemetaan kriteria modul Kubus (02 §2.12)
| ID | Status 0.1.0-lab |
|---|---|
| HH-01 provisioning & login terikat device/user/site | dibangun + diuji pytest (binding, ganti operator, cakupan) |
| HH-02 trigger/lifecycle SDK stabil, layar tidak freeze | logika diuji host; **unit nyata belum** (uji meja §3 dok 03) |
| HH-03 context/version/expected scope | snapshot ber-versi + sesi eksplisit; diuji |
| HH-04 print verify EPC & tag-roll | dibangun + diuji pytest |
| HH-05 loading matched/missing/extra | dibangun + diuji; "manifest berubah" → `snapshot_stale` + `SESSION_MISMATCH` |
| HH-06 opname tanpa auto-post | memakai `cycle_count_service` (laporan saja) |
| HH-07 putaway rules server + idempoten | trip `client_trip_id`; aturan/BTG di layanan asal; pemilihan bin per roll **belum** (lihat laporan) |
| HH-08 offline/logout/reboot/update | antrean SQLite + pemilik per item; diuji host (MemoryStore) — SQLite di unit belum |
| HH-09 retry/partial ACK tidak menggandakan | idempotensi server + ID tetap; diuji pytest & host |
| HH-10 completion pakai server | `complete` lewat sesi server; tombol aktif hanya bila antrean dokumen kosong |
| HH-11 cari tag relatif | dibangun (SDK `startLocation` + cadangan RSSI) — belum terbukti |
| HH-12 APK, source, mapping SDK, runbook, hasil hardware | APK debug + source + dokumen ini; hasil hardware **menunggu unit** |
