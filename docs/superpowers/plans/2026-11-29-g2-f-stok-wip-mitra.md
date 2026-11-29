# G2-F Stok WIP di mitra terlacak & terpantau (MK-4 dimajukan) — Rencana Kerja

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Barang yang sedang di mitra makloon bisa dilacak dan dipantau: berapa yard/kg/roll ada di mitra mana, sejak
kapan, untuk SPK dan tahap apa, kapan seharusnya kembali (tenggat dari lead time kontrak/mitra), progres terakhir dari
mitra, dan nilainya (bahan + jasa yang sudah diterima, akrual) — termasuk rantai lintas SPK (benang → greige → PFD/PFP →
jadi) dengan posisi saat ini, dan peringatan H-n / lewat tenggat ke pemegang izin kelola makloon.

**Architecture:** Tidak ada koleksi baru dan tidak ada jurnal. Tenggat = field langkah SPK (`steps[].due_date`,
`due_lead_days`, `due_basis`) yang dipasang `issue_step` (juga jalur teruskan, karena `forward_step` memanggil
`issue_step`) dari lead time langkah > kontrak > mitra — pembantu G1-D `_lead_days`. Catatan progres = `steps[].
progress_notes[]` + ringkasan (`progress_pct`, `promised_date`, `progress_at`) + baris `timeline` SPK. ETA hasil akhir
tetap dari satu pembantu G1-D `perkiraan_tiba` (dibaca "barang akan datang"), diperluas: janji mitra > tenggat langkah
berjalan, lalu + Σ lead time langkah sesudahnya. Posisi di mitra, rantai, dan pengingat ada di layanan baru
`services/makloon_wip_service.py` + router baru `routers/makloon_wip.py` (`/api/makloon-wip…`) — sengaja terpisah dari
`routers/makloon_orders.py` dan wizard yang sedang disentuh jalur G2-E. Sisa di mitra = roll `status: subcon` per
`bucket_ref.id` langkah (sumber yang sama dengan jurnal kirim 1-1350); nilai per roll dari `roll_service.
roll_value_cents`. Rantai lintas SPK diturunkan dari data yang sudah ada (tanpa tulisan baru): roll hasil SPK A
(`acquired.via = subcon_receipt`, `acquired.ref_id = A`) yang dikirim ke langkah SPK B (`bucket_ref.type = subcon`,
`bucket_ref.mko_id = B`) — kedua field ber-indeks (`ROLL_REF_FIELDS`). Pengingat = job penjadwal harian
`makloon_tenggat_reminder` → `reminder_policy.notify("makloon_tenggat", …)` (penerima bisa diatur di tabel pengingat;
bawaan "semua pemegang izin `makloon_order.update`").

**Tech Stack:** FastAPI + Motor, pytest `backend/tests_mem` (mongomock, `-n 0`); React 18 (tab baru di hub Stok & ATP,
`FormModal`, `DetailPopup`), jest.

**Spec:** `docs/audit/permintaan-pemilik-2026-11-29/15_wip_makloon_rantai.md` §3 (N10-03, N10-05, N10-06; peta dampak §3.3;
usulan §3.4) dan §2 (nilai WIP akrual: nilai di mitra = nilai bahan dikirim + jasa yang sudah DITERIMA), §7 baris MK-4.
Keputusan: `docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md` O10-1 (tenggat dari lead time kontrak/mitra; peringatan
H-2 lewat pengaturan ke pemegang izin kelola makloon), O10-2 (catatan progres oleh MD/admin gudang), O10-3 terbuka (bila
SPK terpisah per tahap → satu tampilan rantai; dibangun untuk keduanya), tambahan pemilik 4 ("berapa yard/kg/roll di mitra
mana, sejak kapan, untuk SPK apa, dan nilainya"). Dasar G1-D: `e0029f6..550c4c8` (`perkiraan_tiba`, `eta_basis`, SPK
"Sebagian" di barang akan datang).

**Cek ulang di BASIS `1aad73c`** (semua masih berlaku):
- N10-03 — tidak ada `due_date` langkah yang ditulis di `makloon_order_service.py` (`grep due_date` hanya membaca, di
  `perkiraan_tiba`); lead time ada di kontrak (`supplier_contracts.lead_time_days`) dan mitra (`makloons.lead_time_days`);
  notifikasi makloon hanya klaim (`makloon_claim_service.py`).
- N10-05 — tidak ada penghubung SPK (`chain`/`parent_mko` nihil); silsilah lot ada (`lot_source_ref`, `parent_lot_ids`),
  roll hasil menyimpan `acquired.ref_id = mko_id`, roll kirim menyimpan `bucket_ref {type: subcon, id: "<mko>:<seq>",
  mko_id, step}` yang tetap ada sesudah dikonsumsi (`stock_bucket_service.consume_subcon_by_ref`).
- N10-06 — tidak ada isian progres; hanya kiriman sebagian yang ditahan (`steps[].partial_receipts`).
- Tambahan 4 — tidak ada daftar "di mitra" per mitra × SPK × tahap: rincian SPK hanya `subcon_qty` per langkah;
  "Stok Multi-Bucket" hanya total per produk.
- N10-04 (antrean `makloon_jalan`: umur dari `issued_at` SPK yang tidak ada, nilai = jasa rencana) — **ditahan**: berkas
  `work_desk_service.py` sedang disentuh G2-C2 (izin antrean) dan perakitan meja milik G3-A; dicatat di laporan.

## Global Constraints

- Bahasa Indonesia untuk pesan, komentar, commit; LF; tidak ada nama model di berkas.
- Wewenang hanya dari izin: lihat posisi = `makloon_order.view`; kolom nilai = `costing.view` (izin "lihat HPP" yang sudah
  ada — tidak ada mekanisme penyamaran baru); catat progres = izin baru `makloon_order.update` (bawaan: Admin, Manajer,
  MD, Admin Gudang — O10-2). Penerima pengingat = pemegang izin (bawaan `makloon_order.update`), bisa diatur per PT di
  tabel penerima pengingat (`notif.reminder_recipients`).
- Nilai aturan = pengaturan: `makloon.peringatan_sebelum_tenggat_hari` (duration, bawaan 2, 0 = hanya saat lewat
  tenggat). Lead time = data master kontrak/mitra (bukan pengaturan baru): langkah tanpa lead time = tanpa tenggat
  (perilaku hari ini).
- Tidak ada jurnal, akun, atau koleksi baru. Data lama: SPK yang sudah di mitra sebelum paket ini tanpa tenggat sampai
  langkah berikutnya dikirim — tidak dihitung ulang (H3; tidak ada skrip `--apply`).
- Wilayah: `services/makloon_wip_service.py` (baru), `routers/makloon_wip.py` (baru), `makloon_order_service.py`
  (`issue_step` satu kait + `perkiraan_tiba`), `makloon_service.py` (skor tepat waktu), `scheduler_service.py` +
  `reminder_policy.py` (satu job + satu pengingat), `config_catalog_ops.py` (satu kunci), izin (`permissions_config.py`,
  `access_modules.py`), layar baru `features/purchasing/makloon/MakloonWipView.jsx` + komponen kecil, satu baris di
  `MakloonOrderDetailPanel.jsx`, registrasi menu. **Tidak** menyentuh `routers/makloon_orders.py`, wizard, rute,
  validasi SPK (G2-E), `work_desk_service.py`/`role_desk_service.py` (G2-C2/G3-A), `stock_figures.py` (hanya dibaca).
- Uji hemat: `test_G2F_stok_wip_mitra.py` + tetangga (`test_MK0_makloon_cepat.py`, `test_MPT4a*`, `test_KPT7_pengingat`,
  `test_KFT8_putaran_pengaturan -k makloon`), `-n 0`. Jest: pola berkas layar baru.

## Review Focus

- T1: tenggat lahir di semua jalur kirim (kirim biasa, pilih roll, teruskan mitra → mitra); ETA "akan datang" G1-D tetap
  lulus dan kini memakai tenggat langkah berjalan / janji mitra.
- T3: angka posisi = buku pembantu (Σ nilai roll `subcon` + jasa murni tertunda = saldo 1-1350 per PT) — hitung tangan di
  uji; kolom nilai benar-benar tidak dikirim server tanpa `costing.view`.
- T4: rantai diturunkan dari roll, tidak dari tebakan nama/produk; tidak mengikutkan SPK yang sama (teruskan di dalam SPK).
- T5: peringatan sekali per jenis per tenggat per orang; hanya pemegang izin; PT lain tidak ikut pengaturan PT.

## Peta dampak

| Fitur / data | Status | Perubahan | Uji |
|---|---|---|---|
| Kirim bahan (`issue_step`), pilih roll, teruskan mitra → mitra (`forward_step` → `issue_step`) | ikut berubah | Pasang `due_date`/`due_lead_days`/`due_basis` di langkah yang dikirim | T1-U1, U2 |
| "Barang akan datang" / rincian stok / Ketersediaan (`stock_figures.incoming_rows` → `perkiraan_tiba`) | ikut berubah (otomatis lewat pembantu) | ETA: janji mitra langkah akhir > tenggat langkah akhir > dokumen > (janji/tenggat langkah berjalan + Σ lead sisa) > lead time | T1-U3, uji G1-D T3-U2 tetap lulus |
| ATP (`atp_pair`) | tidak terdampak | baris makloon tetap `in_atp: False` | G1-D T3-U1 |
| Rincian SPK (`makloon_order_detail`, layar rincian langkah) | ikut berubah | Baris tenggat · progres · janji kirim per langkah; catatan progres masuk Riwayat (`timeline`) | T2-U1, jest |
| Daftar Order Makloon, Pesanan Khusus, PR → SPK, Tanya KN `makloon_status` | cukup diverifikasi | Membaca `forecast`/status — tidak berubah | uji MK0 T2 tetap lulus |
| Skor mitra (`makloon_service.compute_makloon_scorecard`, Kinerja Mitra Makloon) | ikut berubah | `on_time_steps`/`due_steps`/`on_time_rate` dari langkah diterima bertenggat (docstring "on-time" yang dulu tidak dihitung) | T6-U1 |
| Meja MD antrean `makloon_jalan` (umur/nilai, N10-04) | ditahan | G2-C2/G3-A; dicatat di laporan | — |
| Notifikasi & penjadwal (`scheduler_service.JOBS`, `reminder_policy.PENGINGAT`) | ikut berubah | Job `makloon_tenggat_reminder` harian; pengingat "Makloon mendekati/lewat tenggat" (penerima bisa diatur) | T5-U2…U4 |
| Pusat Pengaturan (Pembelian › Makloon) | ikut berubah | Kunci `makloon.peringatan_sebelum_tenggat_hari` | T5-U1 + KF-T8 |
| Izin (`permissions_config`, katalog modul, editor peran) | ikut berubah | `makloon_order.update` + label | T2-U2 |
| Menu (hub Stok & ATP, katalog modul `supplier`, MD) | ikut berubah | Tab "Stok di Mitra" (`makloon-wip`), sumber izin `makloon_order` | jest + `verify_access_catalog_nav` |
| Saldo WIP 1-1350 (buku besar) | cukup diverifikasi (informasi) | Ditampilkan berdampingan Σ nilai di mitra per PT; rekonsiliasi penuh = MK-1 (G6) | T3-U3 |
| Visibilitas nominal (G3-C, belum ada) | dicatat | Kolom nilai memakai `costing.view`; daftarkan ke redaktor nominal saat G3-C lahir | — |
| Gate RFID (`gate_doc_movements`) | tidak terdampak | Tidak mengubah status langkah | — |

---

### Task 1: Tenggat langkah saat kirim + ETA dari tenggat/janji

**Files:** `backend/services/makloon_wip_service.py` (baru), `backend/services/makloon_order_service.py` (`issue_step`,
`perkiraan_tiba`), `backend/tests_mem/test_G2F_stok_wip_mitra.py` (baru), `ENTITY_REGISTRY.md`.

**Interfaces:**
- `makloon_wip_service.tenggat_untuk(step, contracts, partners, issued_at) -> dict` — `{due_date, due_lead_days,
  due_basis}`; `due_basis` ∈ `langkah | kontrak | mitra | ""` (tanpa lead time → semua kosong).
- `makloon_wip_service.pasang_tenggat(step) -> None` (async; memuat lead time kontrak/mitra langkah itu, menulis ke dict
  langkah sebelum tulisan CAS `issue_step`).
- `perkiraan_tiba(order, contracts, partners, today)` — basis baru `janji_mitra`; tenggat/janji langkah berjalan + Σ lead time sisa tetap `perkiraan_lead_time` (uji G1-D tidak berubah).

- [x] U1 MERAH: SPK 3 langkah, kirim langkah 1 hari ini → `due_date` = hari ini + 5 (kontrak), `due_basis` "kontrak";
  langkah 2 (kontrak 0, mitra 3) setelah langkah 1 diterima lalu dikirim → +3 "mitra"; kontrak & mitra 0 → tanpa tenggat.
- [x] U2 MERAH: teruskan langkah 1 → 2 (`/steps/1/forward`) → langkah 2 bertenggat (+3, "mitra").
- [x] U3 MERAH: ETA "akan datang": langkah 1 bertenggat fixture +2 → ETA = +2 + 3 + 7 (`perkiraan_lead_time`); janji mitra
  langkah 1 +4 → ETA +4 + 10 (`janji_mitra`); janji di langkah terakhir menang atas tenggatnya.
- [x] Implementasi → HIJAU; tetangga `test_MK0_makloon_cepat.py` (T3-U2 tetap lulus), `test_MPT4a*`.
- [x] Commit `[G2-f-stok-wip-mitra] T1 …`.

### Task 2: Catat progres mitra (izin baru `makloon_order.update`)

**Files:** `backend/routers/makloon_wip.py` (baru), `backend/server.py` (include), `makloon_wip_service.py`,
`backend/permissions_config.py`, `backend/access_modules.py`, uji.

**Interfaces:**
- `POST /api/makloon-wip/{mko_id}/steps/{seq}/progress` body `{progress_pct?: 0–100, qty_done?: ≥0,
  promised_date?: YYYY-MM-DD, note: str ≤300}` → SPK (rincian). Izin `makloon_order.update`; entitas dokumen
  (`assert_entity_access`). Langkah wajib `issued` (kain di mitra); minimal satu isian; janji kirim ≥ tanggal kirim.
- `makloon_wip_service.catat_progres(mko_id, seq, data, actor) -> dict` — tulisan bersyarat (`steps` `$elemMatch` seq +
  `issued`, tanpa `saga_lock`), `$push steps.$.progress_notes`, `$set` ringkasan, `$push timeline` (kalimat Indonesia).

- [x] U1 MERAH: peran kustom Tanpa Acuan `{makloon_order: [view, update]}` → 200; langkah menyimpan catatan (pelaku,
  60 %, 1.200 yd, janji), Riwayat SPK memuat "progres 60%" dan "janji kirim"; ETA akan datang mengikuti janji.
- [x] U2 MERAH: Manajer Kosong → 403; Tanpa Acuan `{makloon_order: [view]}` → 403 berpesan manusia; Sopir → 403.
- [x] U3 MERAH: langkah belum dikirim → 409; persen 120 → 422; janji sebelum tanggal kirim → 400; isian kosong → 400.
- [x] Implementasi (izin di 4 tempat: `DEFAULT_PERMISSIONS` admin/manager/md/warehouse_admin, label `ACTION_LABEL`,
  endpoint, tombol) → HIJAU.
- [x] Commit `[G2-f-stok-wip-mitra] T2 …`.

### Task 3: Posisi WIP di mitra (server)

**Files:** `makloon_wip_service.py`, `routers/makloon_wip.py`, uji.

**Interfaces:**
- `GET /api/makloon-wip?entity_id&line&q&makloon_id&tenggat=(aman|mendekati|lewat|tanpa)&sort=(umur|tenggat|nilai|mitra)`
  → `{items[], total, per_mitra[], ringkasan{baris, lewat, mendekati, tanpa_tenggat}, buku_besar[]|None,
  nilai_terlihat: bool, peringatan_hari}`. Izin `makloon_order.view`; nilai hanya bila `costing.view`.
- Baris: `mko_id, mko_number, entity_id, seq, step_count, stage_label, makloon_id, makloon_name, input_name/unit,
  dikirim_qty, dikirim_roll, sisa_qty, sisa_roll, kembali_qty, kembali_roll, output_unit, retur_qty, susut_qty,
  kirim_tanggal, umur_hari, due_date, due_basis, sisa_hari, status_tenggat, promised_date, progress_pct, progress_at,
  progress_note, eta, eta_basis, estimasi_hasil, estimasi_akhir, final_output_name, posisi, rantai{induk[], anak[]},
  nilai_di_mitra, nilai_bahan_dikirim, jasa_diterima`.
- `buku_besar` (hanya pemegang `costing.view`): per PT `{entity_id, nilai_di_mitra, jasa_murni_tertunda, saldo_akun,
  selisih}` — informasi; rekonsiliasi penuh MK-1.

- [x] U1 MERAH: kirim 1.000 kg benang @ Rp 40.000 (satu roll) → satu baris: dikirim 1.000 kg/1 roll, sisa 1.000 kg/1 roll,
  umur 0, tenggat +5, nilai Rp 40.000.000; kiriman sebagian ditahan 2.000 yd/2 roll (fixture) → kembali 2.000 yd/2 roll.
- [x] U2 MERAH: langkah 1 diterima 5.421,89 yd, jasa tenun 1.000/yd = Rp 5.421.890 → langkah 2 dikirim: nilai di mitra
  Rp 45.421.890 = bahan Rp 40.000.000 + jasa diterima Rp 5.421.890 (hitung tangan di uji).
- [x] U3 MERAH: Σ nilai di mitra + jasa murni tertunda PT KSC = saldo 1-1350 KSC (selisih 0); peran tanpa `costing.view`
  → nilai `None`, `buku_besar` `None`, `nilai_terlihat` false.
- [x] U4 MERAH: saringan & urut: `tenggat=lewat` (fixture tenggat kemarin), `q` nama mitra, `makloon_id`, urut umur; PT
  lain tidak terlihat (cakupan PT); `per_mitra` menjumlah qty per satuan + roll + nilai.
- [x] Implementasi → HIJAU. Commit `[G2-f-stok-wip-mitra] T3 …`.

### Task 4: Rantai lintas SPK

**Files:** `makloon_wip_service.py`, `routers/makloon_wip.py`, uji.

**Interfaces:**
- `GET /api/makloon-wip/rantai/{mko_id}` → `{mko_id, nodes[{mko_id, mko_number, tingkat, status, material_name,
  final_output_name, langkah[{seq, stage_label, makloon_name, status}], posisi, induk[], anak[]}], tersambung: bool}`.
  Izin `makloon_order.view`; node di luar cakupan PT pelaku tidak dikirim.
- `posisi_label(order, today)` — satu fungsi untuk daftar dan rantai ("Di <mitra> · langkah 2/3 · 6 hari · tenggat
  12 Des 2026", "Di gudang, menunggu dikirim ke <mitra> (langkah 2/3)", "Selesai", "Dibatalkan — bahan masih di mitra").

- [x] U1 MERAH: SPK A (benang → greige) diterima → roll greige; SPK B (greige → jadi) mengirim roll itu → rantai A dan B
  sama: [A tingkat 0, B tingkat 1]; posisi B "Di Pencelup … langkah 1/1"; daftar posisi baris B `rantai.induk` = [A].
- [x] U2 MERAH: teruskan di dalam satu SPK tidak membuat SPK itu induk dirinya; SPK tanpa hubungan → satu node.
- [x] Implementasi → HIJAU. Commit `[G2-f-stok-wip-mitra] T4 …`.

### Task 5: Peringatan mendekati / lewat tenggat

**Files:** `config_catalog_ops.py`, `services/reminder_policy.py` (pengingat `makloon_tenggat`), `services/scheduler_service.py`
(job), `makloon_wip_service.py` (`job_tenggat_reminder`), uji.

**Interfaces:**
- Kunci `makloon.peringatan_sebelum_tenggat_hari` (`duration`, 0–60 hari, bawaan 2, PT; izin `makloon.configure`).
- `makloon_wip_service.job_tenggat_reminder() -> {created, scanned, detail}`; notifikasi `makloon_tenggat`, ref
  `mko_tenggat:<mko>:<seq>:<dekat|lewat>:<due_date>`, `dedupe_scope="ever"`, tautan `makloon-wip`.

- [x] U1: putaran pengaturan (tulis grup → terbaca; PT → hanya PT itu; 61 → 400) — lewat `test_KFT8 -k makloon.peringatan`.
- [x] U2 MERAH: tenggat +2 → "mendekati" ke pemegang `makloon_order.update` (peran kustom) dan tidak ke pemegang `view`
  saja; tenggat kemarin → "lewat"; dijalankan dua kali → tetap satu per orang per jenis.
- [x] U3 MERAH: KSC 0 hari → tenggat +2 di KSC tidak diperingatkan; PT KANDA (bawaan 2) tetap; KSC 5 → tenggat +4
  diperingatkan.
- [x] U4 MERAH: tabel penerima diubah ke mode peran `warehouse` → penerima mengikuti; job terdaftar harian di
  `JOB_MAP` + `JOB_REMINDERS` + `JOB_THRESHOLDS`.
- [x] Implementasi → HIJAU; tetangga `test_KPT7_pengingat.py`. Commit `[G2-f-stok-wip-mitra] T5 …`.

### Task 6: Skor mitra tepat waktu (peta dampak)

**Files:** `backend/services/makloon_service.py`, uji.

- [x] U1 MERAH: mitra dengan dua langkah diterima bertenggat (satu tepat, satu terlambat) + satu tanpa tenggat →
  `due_steps` 2, `on_time_steps` 1, `on_time_rate` 0,5; tanpa tenggat sama sekali → `None`.
- [x] Implementasi → HIJAU. Commit `[G2-f-stok-wip-mitra] T6 …`.

### Task 7: Layar "Stok di Mitra" + catat progres + rantai + rincian langkah

**Files:** `frontend/src/features/purchasing/makloon/MakloonWipView.jsx` (baru), `MkoProgressModal.jsx` (baru),
`MkoChainPopup.jsx` (baru), `MkoStepDeadline.jsx` (baru), `makloonApi.js`, `MakloonOrderDetailPanel.jsx` (satu baris),
`config/hubTabs.js`, `config/navMeta.js`, `config/navStructure.js` (MD melihat hub Stok & ATP), `AppViewRouter.jsx`,
`appViewImports.js`, `backend/access_modules.py` (nav + `VIEW_RESOURCE_OVERRIDES`), uji jest
`makloon/__tests__/makloonWipView.test.js`.

- [x] Jest MERAH: baris tampil (mitra, SPK, sisa qty/roll, umur, tenggat berlencana); kolom nilai tidak dirender tanpa
  `nilai_terlihat`; kartu angka "Lewat tenggat" menyaring; tombol "Catat progres" hanya untuk `makloon_order.update` dan
  mengirim POST; "Rantai" membuka pop-up.
- [x] Implementasi (pola 04 §2.A: `PageHeader` + ?, `MetricRow` bisa diklik, `ListToolbar` cari · lini · mitra · tenggat ·
  urut · jumlah, `PagedRows`, `DocLink` nomor SPK, `FormModal`, `DetailPopup`) → HIJAU.
- [x] Penjaga: `verify_ui_standard`, `verify_entity_label`, `verify_custom_modals`, `verify_access_catalog_nav`,
  `verify_page_tabs`, `verify_config_text`, `verify_notification_audience` — tidak ada baris baru untuk berkas jalur ini.
- [x] Commit `[G2-f-stok-wip-mitra] T7 …`.

### Task 8: Dokumen

- [x] `ENTITY_REGISTRY.md` (field langkah baru), `memory/PRD.md` (fitur), `docs/KN_13_NAVIGATION_MAP.md` (tab baru),
  centang rencana + catatan pelaksanaan. Commit `docs(…)`.

## Catatan pelaksanaan (29 Nov)

- **T1** — dasar ETA untuk tenggat/janji langkah berjalan + Σ lead time sisa tetap `perkiraan_lead_time` (bukan nilai
  baru) supaya uji G1-D T3-U2 tidak berubah; `janji_mitra` hanya bila janji kirim dipakai. Tidak ada pengaturan
  `makloon.lead_time_bawaan_hari` (usul audit §3.4): O10-1 meminta tenggat dari lead time kontrak/mitra; langkah tanpa
  lead time = tanpa tenggat (perilaku hari ini), tampil "Tanpa tenggat" + petunjuk mengisi lead time.
- **T2** — izin `makloon_order.update` lewat `G2F_DEFAULT_PAIRS` (pola blok pasangan bawaan) di atas blok K-FIN-01, jadi
  Finance ikut setara Manajer; `test_PRT9_izin_bawaan.py` mencatat pasangan baru (berkas tetangga, satu blok).
- **T3** — kunci `makloon.peringatan_sebelum_tenggat_hari` didaftarkan di T3 (status "mendekati" membacanya); pemakai
  kedua (job) ditambahkan di T5. Uji T3 ditulis sesudah kode: merahnya dibuktikan dengan menjalankan uji terhadap berkas
  layanan/router/katalog versi commit T2 (404), lalu kode dipulihkan. Nilai roll memakai biaya per satuan roll 4 desimal
  (Rp 45.421.889,98, bukan 45.421.890) — angka sama dengan jurnal kirim.
- **T4** — rantai tidak menulis field baru (`chain_ref` usulan audit tidak dibuat): diturunkan dari roll ber-indeks.
  Teruskan di dalam SPK yang sama bukan rantai.
- **T5** — penerima lewat `reminder_policy` (pengingat baru `makloon_tenggat`, bawaan mode izin `makloon_order.update`)
  sehingga bisa diatur per PT di tabel penerima pengingat yang sudah ada.
- **T7** — tab di hub Stok & ATP (4 tab) karena hub Pesanan Pembelian (tempat Order Makloon) sudah 7 tab (baseline
  INV-UI-13) dan tab tingkat ketiga dilarang (04 §L3). Lencana memakai `StatusBadge` (penjaga `chip_custom`). Uji jest
  ditulis sesudah komponen (komponen baru; merah = berkas belum ada).
- **Ditahan:** kartu Meja MD "lewat/mendekati tenggat" dan perbaikan umur/nilai antrean `makloon_jalan` (N10-04) —
  `work_desk_service.py`/`QUEUE_PERMISSIONS` sedang disentuh G2-C2 dan perakitan meja milik G3-A; jalur ini tidak menambah
  antrean meja.
