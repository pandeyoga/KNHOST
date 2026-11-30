# G3-B "Tanggal berlaku umum + lingkup lokasi" (`b-bertanggal-lokasi`) — Rencana Kerja

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Satu pembaca "nilai pada tanggal X" untuk semua kunci bertanggal; tarif PPN, tarif & plafon BPJS, aturan
lembur, dan aturan denda menjadi bertanggal dan dibaca pada tanggal dokumennya (4d); Pusat Pengaturan mendapat lapisan
lokasi (global → PT → lokasi) yang dipakai lebih dulu oleh jarak opname kas kasir & kas kecil, dan terlihat di layar
(4e). Tidak ada nilai tarif yang berubah (H4) — hanya mekanismenya; bawaan = nilai sekarang berlaku sejak awal.

**Architecture:**
- **Pembaca umum (4d).** `config_resolver.saat_tanggal(tanggal)` (TTTT-BB-HH → akhir hari WIB; TTTT-BB → detik
  terakhir bulan WIB; datetime/ISO → apa adanya; kosong → sekarang), `nilai_pada(key, ctx, tanggal)` dan
  `nilai_pada_banyak(keys, ctx, tanggal)`. Kunci `bertanggal` dibaca pada tanggal itu; kunci tidak bertanggal dibaca
  **sekarang** (tidak punya riwayat yang bisa dijamin) — sehingga pemakai lama yang kini memberi tanggal tidak berubah
  angkanya untuk kunci tidak bertanggal. Pemakai bertanggal yang sudah ada (PPh 21, pengali capaian, jenis uang dibayar)
  dialihkan ke pembaca ini; uji statik: setiap kunci bertanggal punya pemakai yang membaca lewat pembaca umum.
- **Kunci lama yang dijadikan bertanggal (`awal_dari_lama=True`).** PK-46 membuat kunci bertanggal tidak membaca
  penyimpanan lama (`system_settings`) sama sekali — aman untuk kunci yang lahir bertanggal, tetapi untuk kunci lama
  (PPN, BPJS, lembur, denda) itu akan membuang nilai yang tersimpan di VPS (H3). Maka: nilai penyimpanan lama dibaca
  sebagai **baris awal** lapisannya (Aturan grup / Khusus PT) yang berlaku sejak awal sampai baris bertanggal berikutnya.
  Bila lapisan itu sudah punya baris `config_values`, nilai awalnya = `prev_value` baris pertama (nilai sebelum
  perubahan tercatat pertama) — bukan nilai sekarang. Tidak ada migrasi data; nilai tidak lagi diproyeksikan ke
  penyimpanan lama; "Ikuti nilai grup" tidak menghapus nilai lama (riwayat tetap). Pembaca dokumen lama
  (`get_effective_settings`, `get_hr_settings`) menimpa jalur kunci bertanggal dengan nilai resolver (sekarang / tanggal
  periode), jadi layar & mesin lama tidak membaca nilai basi.
- **Pemakai per tanggal dokumen.** PPN: `tax_config_service.tax_settings(entity, at)` lewat `nilai_pada_banyak`;
  tagihan pemasok menghitung pada `bill_date`; pesanan/PO baru tetap pada saat dibuat; hitung ulang = potret
  `tax_snapshot` (TX-T1, tidak disentuh). BPJS & lembur: proses gaji membaca `get_hr_settings(entity, at=akhir periode)`
  dan `hr_pay_rules.rules(entity, at=akhir periode)`; absensi membaca cara hitung menit lembur pada tanggal absensi.
  Denda: `penalty_service.penalty_policy(today=…)` membaca aturan pada akhir hari hitung.
- **Lingkup lokasi (4e).** `SCOPE_LEVELS` = global → entity → **location** → customer/supplier/product/document. Nilai
  lokasi milik pasangan (PT, lokasi kerja `warehouse_sites`) — lokasi dipakai bersama beberapa PT (Soreang), jadi nilai
  "Soreang" PT A tidak mengubah PT B. Disimpan `scope_type="location"`, `scope_id="<entity_id>|<site_id>"`; konteks
  baca `{"entity_id", "location_id"}`. Kunci berlapis lokasi wajib berlapis PT. Penjaga tulis: PT dalam cakupan pelaku,
  lokasi ada (KF-T5 `config_scoped_rules`). Kunci pertama: `kas.opname_kasir_hari`, `kas.opname_kas_kecil_hari`
  (rekening kas kasir/kecil sudah ber-`location_id`; pembaca `bank_service.hari_opname`).
- **Layar.** Kartu Pusat Pengaturan: kunci bertanggal berlencana "Ikut tanggal dokumen" + keterangan umum di kotak
  "Berlaku sejak"; kunci berlapis lokasi menampilkan "Bisa dibedakan per lokasi — n lokasi diatur khusus" dan panel
  "Atur per lokasi" (pilih lokasi, simpan / kembali ikut aturan PT) saat bilah cakupan = satu PT.

**Tech Stack:** FastAPI + Motor, pytest `backend/tests_mem` (mongomock, `-n 0`); React 18 + Jest/RTL.

**Spec (laporan audit sumber):**
- `docs/audit/permintaan-pemilik-2026-11-29/00_RINGKASAN_GAP.md` §(c) c7 butir 3 dan 5;
- `docs/audit/permintaan-pemilik-2026-11-29/05_nilai_aturan_tertanam.md` §D, §E-2;
- `docs/audit/permintaan-pemilik-2026-11-29/08_gap_rencana_vs_prinsip.md` NL-06, §5 butir 4;
- `docs/audit/permintaan-pemilik-2026-11-29/10_gap_penjualan_piutang.md` NL-02;
- `docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md` M13 (c) "Pusat Pengaturan diberi lingkup lokasi";
- usulan kunci kas lokasi yang ditahan G2-D (`scratchpad/g2/d-report.md` "Titik henti / ditahan").

**Global Constraints:**
- H4: tidak ada tarif, plafon, faktor, atau pengali yang diubah nilainya; bawaan registry tetap.
- H3: tidak ada migrasi; nilai lama dibaca apa adanya sebagai nilai awal.
- Wewenang dari izin (`permission=` kunci); kunci yang disentuh menulis `permission=`, `scopes=`, `bertanggal=`
  eksplisit (nilai = perilaku hari ini) dan butirnya dicabut dari garis dasar `konvensi_kunci_lama.json`.
- Hindari berkas jalur sejajar G3-E1 (rekonsiliasi bank: `bank_reconciliation*`, `bank_statement*`, catat dari mutasi)
  dan G3-E2 (aset). `bank_service.hari_opname` dan `cash_count_service.jatuh_tempo` disentuh satu baris masing-masing.
- Jalur uang (PPN): commit per tugas, uji merah dulu.

**Review Focus:**
- Kesetaraan angka di `at = sekarang` untuk kunci yang dikonversi (lapisan lama → baris awal; urutan lapisan PT di atas
  grup tetap).
- Riwayat sebelum perubahan pertama (`prev_value` baris pertama) dan "Ikuti nilai grup" pada kunci bertanggal.
- Lapisan lokasi tidak bocor antar-PT; konteks tanpa PT tidak membaca lapisan lokasi.

## Cek ulang di HEAD (`0ab1276`)

| Butir | Keadaan di HEAD | Status |
|---|---|---|
| 05 §D — 9 kunci bertanggal (+ `insentif.jenis_uang_dibayar`) | `tax.ppn_rate`, `hr.bpjs.*`, `hr.overtime.*`, `ar.denda_rate_pct_per_month` `bertanggal=False`; `tax_settings` membaca `at=` tetapi lapisan lama tidak bertanggal | berlaku |
| 08-NL-06 — PPN pada `bill_date` | `routers/vendor_bills.py` `compute_order_pricing(...)` tanpa `at` (tarif saat input) | berlaku |
| 10-NL-02 — lingkup lokasi | `SCOPE_LEVELS` tanpa lokasi (`config_registry.py:46`) | berlaku |
| PK-46 keterangan layar | `SettingCard.jsx` menulis "Slip dengan periode …" untuk semua kunci bertanggal | berlaku (teks khusus PPh 21) |
| `PUT /api/hr/settings` menulis `bpjs`/`jkk_classes`/`ptkp_table` langsung ke `system_settings` | tanpa layar; `ptkp_table` bertanggal sejak PK-46 sehingga tulisan itu diam-diam tidak dipakai | berlaku → ditolak untuk kunci bertanggal |

## Peta dampak

| Fitur lain yang membaca/menulis data yang sama | Yang ikut diubah / diuji |
|---|---|
| Pesanan, PO, retur, amandemen, tutup sisa, potong, sample (PPN saat dibuat / potret) | tidak diubah; uji setara `compute_order_pricing` sekarang (T3) |
| Tagihan pemasok (PPN masukan) | `at=bill_date` (T3) |
| Faktur keluaran, antar-PT, profil pajak pelanggan (`tax_settings` sekarang) | tidak diubah (sekarang); uji tetangga TX-T1/TX-T2 |
| `/api/settings/effective` (POS/PO pratinjau, `utils/pricing.js`) | sudah lewat `bagian_pajak_layar` (resolver); `get_effective_settings` kini menimpa jalur bertanggal (T1) |
| Simulator "Coba dulu" pajak/denda/BPJS/lembur | membaca resolver sekarang — tidak berubah |
| Penimpa PT bukan PKP (`config_overrides`) | tetap lewat `resolve`; uji T3 |
| Proses gaji, pratinjau, rapel kompensasi, dampak lembur, kalender kerja, absensi | `at` akhir periode / tanggal absensi (T4, T5) |
| Layar SDM `GET /hr/settings`, `GET /hr/payroll/settings` | nilai resolver (bukan dokumen lama basi) (T4) |
| `PUT /hr/settings` (tanpa layar) | menolak `bpjs`, `jkk_classes`, `ptkp_table` → arahkan ke Pusat Pengaturan (T4) |
| Nota denda (akrual harian, hitung sekarang), Umur Piutang (taksiran denda) | `penalty_policy(today)` bertanggal (T6) |
| PPh 21, pengali capaian komisi, jenis uang dibayar | dialihkan ke pembaca umum, angka sama (T2) |
| Pusat Pengaturan: kartu, "Kenapa nilainya begini?", riwayat, jadwal, cakupan grup (PT menyimpang) | lapisan awal & lokasi tampil berlabel; riwayat lokasi bernama (T7, T9) |
| Pengingat "Opname kas jatuh tempo" (Meja Keuangan) | jarak per lokasi rekening (T8) |
| Penjaga INV-CFG-KONV, INV-CFG-TXT, `audit_config_wiring` | garis dasar menyusut; teks lolos; konsumen nyata |

## Pengaturan yang berubah (tidak ada kunci baru)

| Kunci | Perubahan | Izin (tetap) | Lingkup | Bertanggal |
|---|---|---|---|---|
| `tax.ppn_rate`, `tax.dpp_nilai_lain`, `tax.ppn_mode` | bertanggal, awal dari lama | `settings.manage` | grup, PT | ya |
| `tax.dpp_nilai_lain_pembilang`, `_penyebut` | bertanggal, awal dari lama | `accounting.manage` | grup, PT | ya |
| `hr.bpjs.*` (9), `hr.jkk_classes` | bertanggal, awal dari lama | `hr.manage_payroll` | grup, PT | ya |
| `hr.overtime.*` (7) | bertanggal, awal dari lama | `hr.manage_payroll` | grup, PT | ya |
| `ar.denda_rate_pct_per_month`, `ar.grace_days`, `payment.penalty_mode`, `_base`, `_cap_pct`, `_min_amount` | bertanggal, awal dari lama | sesuai kunci (lihat T6) | grup, PT | ya |
| `kas.opname_kasir_hari`, `kas.opname_kas_kecil_hari` | lingkup + lokasi | sesuai kunci | grup, PT, lokasi | tidak |

Usulan kunci showroom (tidak didaftarkan — belum ada pembaca; dipakai paket G7-B): `kas.kasir_modal_kembalian` (money,
grup/PT/lokasi, `cash.configure`, bertanggal), `kas.kasir_batas_saldo` (money, 0 = tanpa batas, grup/PT/lokasi,
bertanggal), `kas.jenis_berdana_tetap` (list options, bawaan `["kas_kecil"]`, grup) — pembacanya lahir bersama setor
harian/peringatan saldo/isi ulang kasir.

---

### Task 1: Pembaca umum + nilai awal dari penyimpanan lama (mekanisme)

**Files:** `backend/config_registry.py`, `backend/services/config_resolver.py`, `backend/services/config_service.py`
(`get_effective_settings`), `backend/services/hr_service.py` (`get_hr_settings`), uji
`backend/tests_mem/test_G3B_T1_pembaca_bertanggal.py`.

**Interfaces:**
- `saat_tanggal(tanggal: str | datetime | None) -> datetime`
- `nilai_pada(key, ctx, tanggal) -> Any`; `nilai_pada_banyak(keys, ctx, tanggal) -> {key: hasil resolve}`
- `E(..., awal_dari_lama: bool = False)` (wajib `bertanggal=True`); entri `awal_dari_lama`
- `timpa_bertanggal(doc, legacy_scope, ctx, at=None)` → menimpa jalur kunci bertanggal yang ada di dokumen lama
- `get_hr_settings(entity_id="", at=None)`

- [ ] Uji merah: `saat_tanggal` (hari, bulan, datetime, kosong); `nilai_pada_banyak` (bertanggal dibaca pada tanggal,
  tidak bertanggal dibaca sekarang); kunci contoh (monkeypatch entri `tax.ppn_rate` → bertanggal + awal dari lama):
  nilai lama grup/PT terbaca sebagai awal; jadwal 2027 tidak mengubah 2026 sesudah diterapkan; nilai awal sesudah baris
  pertama = `prev_value`; "Ikuti nilai grup" tidak menghapus nilai lama; `get_effective_settings` menimpa jalur bertanggal.
- [ ] Implementasi; hijau; tetangga `test_PK46_pph21`, `test_KFT3_*`, `test_KFT8_putaran_pengaturan`.
- [ ] Commit `[G3-B] T1 …`.

### Task 2: Pemakai bertanggal lama lewat pembaca umum

**Files:** `services/hr_payroll_service.py` (`aturan_pph21`), `services/commission_rules.py` (`aturan_capaian`),
`services/komisi_kb0.py` (`jenis_uang_dibayar`), uji statik `test_G3B_T2_satu_pembaca.py`.

- [ ] Uji merah: setiap kunci bertanggal punya ≥ 1 fungsi pemakai Python yang memanggil `nilai_pada`/`nilai_pada_banyak`.
- [ ] Alihkan tiga pemakai (angka sama); hijau + `test_PK46_pph21`, `test_KB0*`/`test_G2B*` terkait capaian & jenis uang.
- [ ] Commit `[G3-B] T2 …`.

### Task 3: PPN bertanggal (jalur uang)

**Files:** `config_catalog_core.py` (5 kunci), `services/tax_config_service.py` (`tax_settings`),
`routers/vendor_bills.py` (`at=bill_date`), garis dasar konvensi, uji `test_G3B_T3_ppn_bertanggal.py`.

- [ ] Uji merah: (U1) angka sama persis sekarang — bawaan, nilai lama grup, nilai lama PT, PT bukan PKP; (U2) tarif
  baru berlaku 2027-01-01 → `tax_settings` 2026-12-31 tarif lama, 2027-01-01 tarif baru, juga sesudah jadwal diterapkan;
  (U3) tagihan pemasok ber-`bill_date` sebelum tanggal berlaku memakai tarif lama (alur API); (U4) pesanan baru memakai
  tarif yang berlaku hari ini dan potretnya; hitung ulang pesanan lama memakai potret.
- [ ] Implementasi; hijau; tetangga TX-T1/TX-T2, KFT3 penimpa PKP, F1/PO/VB terkait.
- [ ] Commit `[G3-B] T3 …`.

### Task 4: Tarif & plafon BPJS bertanggal

**Files:** `config_catalog_ops.py` (`hr.bpjs.*`, `hr.jkk_classes`), `services/hr_payroll_service.py` (`_build_slips`),
`routers/hr.py` (`PUT /hr/settings`), uji `test_G3B_T4_bpjs_bertanggal.py`.

- [ ] Uji merah: slip sekarang sama (bawaan & nilai lama dokumen HR); BPJS Kesehatan baru berlaku 2027-01-01 → slip
  2026-12 tarif lama, 2027-01 baru, hitung ulang 2026-12 sama; `PUT /hr/settings` ber-`bpjs` → 400.
- [ ] Implementasi; hijau; tetangga PYT1/PYT3/PK46/PK22 penggajian.
- [ ] Commit `[G3-B] T4 …`.

### Task 5: Aturan lembur bertanggal

**Files:** `config_catalog_ops.py` (`hr.overtime.*`), `services/hr_pay_rules.py` (`rules(entity, at)`),
`services/hr_payroll_service.py`, `services/hr_attendance_service.py`, `services/hr_compensation_service.py`, uji
`test_G3B_T5_lembur_bertanggal.py`.

- [ ] Uji merah: `rules` sekarang sama (nilai lama `overtime.mode`); pengali baru 2027-01-01 → periode 2026-12 lama.
- [ ] Implementasi; hijau; tetangga PYT3_setara/PYT3_*.
- [ ] Commit `[G3-B] T5 …`.

### Task 6: Aturan denda bertanggal

**Files:** `config_catalog_core.py` (`ar.denda_rate_pct_per_month`, `ar.grace_days`), `config_catalog_payment.py`
(`payment.penalty_mode/_base/_cap_pct/_min_amount`), `services/penalty_service.py` (`penalty_policy`), uji
`test_G3B_T6_denda_bertanggal.py`.

- [ ] Uji merah: kebijakan sekarang sama; bunga baru 2027-01-01 → `penalty_policy(today="2026-12-31")` bunga lama,
  `today="2027-01-02"` baru; nota denda dihitung pada tanggal hitungnya.
- [ ] Implementasi; hijau; tetangga CRT4/PK08/denda.
- [ ] Commit `[G3-B] T6 …`.

### Task 7: Lingkup lokasi di registry, resolver, dan API

**Files:** `config_registry.py`, `services/config_resolver.py`, `services/config_scoped_rules.py`, `routers/config.py`,
`schemas_config.py`, uji `test_G3B_T7_lingkup_lokasi.py`.

- [ ] Uji merah: kunci contoh berlapis lokasi (monkeypatch `scopes`): lokasi menimpa PT menimpa grup; PT lain di lokasi
  yang sama tidak ikut; tanpa PT lapisan lokasi tidak dibaca; tulis lokasi: PT di luar cakupan 403, lokasi tak ada 404,
  kunci tanpa lapisan lokasi 400; `effective?scope=location`, `layers`, riwayat bernama; `E` menolak lokasi tanpa PT.
- [ ] Implementasi; hijau; tetangga KFT5, KFT4, KFT3, KFT8.
- [ ] Commit `[G3-B] T7 …`.

### Task 8: Jarak opname kas kasir & kas kecil per lokasi

**Files:** `config_catalog_bank.py`, `services/bank_service.py` (`hari_opname`), `services/cash_count_service.py`
(`jatuh_tempo`), uji `test_G3B_T8_opname_lokasi.py`.

- [ ] Uji merah: rekening kas kecil berlokasi L, nilai lokasi 3 hari (PT 7) → jatuh tempo memakai 3; rekening lokasi lain
  dan PT lain di L tetap 7.
- [ ] Implementasi; hijau; tetangga kas & bank 3 (opname).
- [ ] Commit `[G3-B] T8 …`.

### Task 9: Layar Pusat Pengaturan — bertanggal & lapisan lokasi

**Files:** `frontend/src/features/settings/config/configApi.js`, `SettingCard.jsx`, `ScopedRulesSection.jsx`, baru
`LocationRulesPanel.jsx`, uji `frontend/src/features/__tests__/g3bBertanggalLokasi.test.js`.

- [ ] Uji merah (jest): lencana & keterangan bertanggal umum; ringkasan "per lokasi" dan panel lokasi (muat, simpan
  lapisan `location` ber-`scope_id` PT|lokasi, kembali ikut aturan PT).
- [ ] Implementasi; hijau; tetangga `kft5AturanKhusus`, `kft3/kft4SettingCard`, `phase3Settings`; penjaga UI.
- [ ] Commit `[G3-B] T9 …`.

### Task 10: Dokumen

**Files:** `docs/blueprint/02_STANDAR.md` §2.1–§2.2 (lapisan lokasi, pembaca umum), `ENTITY_REGISTRY.md`
(`config_values.scope_type = location`), `CODEBASE_MAP.md` (komponen baru).

- [ ] Commit `[G3-B] T10 dokumen`.

## Catatan pelaksanaan

- T5: `hr.overtime.hitung_absensi` **tidak** dijadikan bertanggal (ditulis `bertanggal=False`): menit lembur absensi
  dihitung saat absensi DICATAT (teks registry PY-T3 "Berlaku untuk absensi yang dicatat sesudahnya"; uji
  `test_PYT3_aturan_hitung` U15). Enam kunci lembur lain bertanggal.
- T6: `test_CRT4_denda_berlapis` U3 menyimpan nilai PT uji `effective_from = TGL` (tanggal hitung beku), karena aturan
  denda kini dibaca pada tanggal hitungnya; angka harapan tidak berubah.
- T3 susulan (`70a9ed7`): `test_KFT8` U2 (mutasi "proyeksi mati") memakai kunci grup tidak bertanggal, karena
  `tax.ppn_mode` kini bertanggal.
- T8: `test_KB3_1_fondasi` U11 — harapan lingkup `kas.opname_kasir_hari`/`_kas_kecil_hari` memuat lokasi.
- Usulan kunci showroom (modal kembalian, batas saldo kasir, jenis kas berdana tetap) tidak didaftarkan: belum ada
  pembacanya (L5/INV-CFG-01); bentuknya tercatat di tabel "Pengaturan yang berubah".
