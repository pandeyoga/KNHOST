# G2-D "Fondasi pengaturan 4a–4c" — Rencana Kerja

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Nilai aturan bisnis kecil yang masih tertulis di kode (pita umur, jendela meja, warna umur, masa tenang
penagihan, toleransi kwitansi otomatis, batas nilai sisa makloon, batas harian kas keluar) menjadi kunci Pusat
Pengaturan dengan bawaan = perilaku hari ini (4a); bawaan pengaturan grup dan HR hanya ditulis di registry (4b); setiap
kunci baru wajib menyebut izin pengubah, lingkup, dan bertanggal-tidaknya, dijaga penjaga, dan keputusan "butuh orang
kedua" punya satu bentuk potret di dokumen (4c).

**Architecture:**
- Kunci baru didaftarkan di katalog domainnya (`config_catalog_<domain>.py`) lewat `E(...)` dengan `permission=`,
  `scopes=`, dan `bertanggal=` **eksplisit**. `E()` mencatat bidang mana yang ditulis eksplisit (`eksplisit(key)`);
  penjaga baru `scripts/guardrails/verify_config_convention.py` (INV-CFG-KONV) menolak kunci yang tidak ada di garis
  dasar (`scripts/guardrails/data/konvensi_kunci_lama.json`, kunci di BASIS) tanpa ketiganya. Garis dasar hanya boleh
  menyusut.
- Pembaca memakai `config_resolver.value_of(key, {"entity_id": PT dokumen})`; cadangan galat = `default_of(key)`
  (`02` §2.2). Pita umur memakai pola `ar.aging_buckets` yang sudah ada: kunci kolom tetap (supaya layar & ekspor
  lama tidak patah), batasnya dari pengaturan, judul kolom dikirim server.
- 4b: `DEFAULT_GLOBAL_SETTINGS` dan `DEFAULT_HR_SETTINGS` tidak lagi literal — dibangun dari daftar JALUR kunci
  (tanpa nilai) + `default_of`. Uji pembukti membandingkan hasil bangunan dengan potret literal lama (JSON di
  `backend/tests_mem/data/`). Dua bawaan registry yang berbeda dari literal (`tax.pph_items`,
  `approval.extra_levels`) diselaraskan ke nilai literal (= perilaku hari ini, karena literal itulah yang disemai dan
  digabung oleh `get_effective_settings`).
- 4c potret: `dual_control.potret_keputusan(aksi, entity_id, nominal, *, sebab)` → `{aksi, dua_orang, min_orang,
  batas_nominal, nominal, sebab, dinilai_pada}`; dokumen menyimpannya saat diajukan dan pemutus memakai
  `periksa/tolak_bila_pelaku_sama(..., dua_orang=potret["dua_orang"])` — logika `dual_control` tidak berubah. Dipasang di
  pengajuan kas keluar manual (PKK) yang sudah membekukan keputusan; standar `02` §2.3 ditambah aturan baku.

**Tech Stack:** FastAPI + Motor, pytest `backend/tests_mem` (mongomock, `-n 0`); React 18 + Jest/RTL; penjaga statik Python.

**Spec (laporan audit sumber):**
- `docs/audit/permintaan-pemilik-2026-11-29/00_RINGKASAN_GAP.md` §(c) c7 butir 1, 2, 4, 6, 8;
- `docs/audit/permintaan-pemilik-2026-11-29/05_nilai_aturan_tertanam.md` A2-1…A2-10, A4-1, A5-1…A5-3;
- `docs/audit/permintaan-pemilik-2026-11-29/08_gap_rencana_vs_prinsip.md` NL-07, IZ-08, §5 butir 4;
- `docs/audit/permintaan-pemilik-2026-11-29/09_gap_kas_bank_hutang.md` NL-01, NL-03…NL-06;
- `docs/audit/permintaan-pemilik-2026-11-29/10_gap_penjualan_piutang.md` NL-03, NL-04;
- `docs/audit/permintaan-pemilik-2026-11-29/12_gap_meja_izin_visibilitas.md` CC-05;
- `docs/audit/permintaan-pemilik-2026-11-29/14_keuangan_rekon_aset_kas_gaji.md` PY-08.

**Keputusan pemilik yang dipakai** (`docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md`):
- Prinsip 29 Nov "aturan bisnis sepenuhnya bisa dikonfigurasi"; `00_ATURAN_EKSEKUSI.md` §4.1 (bawaan = perilaku hari ini).
- **M9 (b)** (usul diterima "semua setuju"): batas PD terbuka per orang, gabungan semua PT, **satu angka untuk grup**.
- **M13 (c)**: modal kembalian, jarak opname, wajib validasi SO perlu berbeda antar-showroom → lingkup lokasi (4e, G3-B).
- **O9-6**: batas nilai barang sisa makloon 95 % menjadi pengaturan, bawaan 95.
- **D-12 B** (`docs/uat/2026-10-21/hasil/audit-ui-2/fase3/P4.md`, util `frontend/src/features/finance/agingBuckets.js`): kelompok umur Uang Muka Pelanggan = kelompok umur
  Piutang.

## Cek ulang di HEAD `99bf0e7`

| Butir | Bukti di HEAD | Status |
|---|---|---|
| 05-A2-1 umur hutang Menara | `services/finance_tower_service.py:56` literal 30/60/90 (`d0_30`…`d90_plus`) | berlaku |
| 08-NL-07 = 09-NL-01 umur hutang | `services/vendor_bill_service.py:247-256` `AP_AGING_KEYS` + `ap_aging_bucket` 30/60/90; dibaca `routers/vendor_bills.py:93-125`, `services/ap_party_service.py:83-225` | berlaku |
| 05-A2-3 umur GR/IR | `services/grir_service.py:40-46` `bucket_of`; layar `GrIrView.jsx:46` judul ditulis mati | berlaku |
| 05-A2-2 umur uang muka | `services/advance_report_service.py:31-38` (uang muka **pelanggan**, bukan karyawan/pemasok); layar `CustomerCreditView.jsx` menghitung ulang kelompok di layar (`agingBuckets.bucketForDays`) | berlaku |
| 05-A2-4 umur stok | `services/stock_analytics_service.py:186-189` `AGING_BUCKETS` 0-30…>180 | berlaku |
| 05-A2-5 kritis 30 hari | `services/alert_service.py:78` `days > 30` | berlaku |
| 05-A2-6 dasar denda 30 hari | `services/penalty_service.py` | **bukan lingkup** (c7-8: dicatat untuk pemilik) |
| 05-A2-7 toleransi Rp1 | `services/bank_auto_receipt_service.py:118` `SELISIH_COCOK = 1.0` (8 pemakaian) | berlaku |
| 05-A2-8 masa tenang | `services/customer_service.py:475` `timedelta(days=7)` | berlaku |
| 05-A2-9 jendela Meja Kredit | `services/credit_desk_service.py:44-47` 3/14/90/90 | berlaku |
| 05-A2-10 jendela Meja Kerja | `services/work_desk_service.py:364,565` `days_ahead=30`; `:781` horizon 7 hari | berlaku (baris bergeser) |
| 12-CC-05 | `services/role_desk_service.py:212,219` 7 hari ditolak; `DeskQueueCard.jsx:77-82` ≥7 merah ≥3 jingga; `services/party_card.py:49` `JATUH_TEMPO_HARI = 7` | berlaku |
| 05-A5-3 cadangan `or N` | `rnd_sample_service.py:913,994`, `special_order_routing.py:190`, `rnd_kpi_service.py:214-215`, `period_unlock_service.py:147`, `interco_service.py:1073`, `bank_recon_service.py:94` (+`:93` learn_after), `finance_case_service.py:85`, `ai_insights.py:116-117` | berlaku |
| 05-A4-1 / O9-6 makloon 0,95 | `services/makloon_order_service.py:1635` (dulu `:1393`) | berlaku |
| 05-A5-1 bawaan grup ganda | `services/config_service.py:27-157` `DEFAULT_GLOBAL_SETTINGS` (70 daun; 68 sama dengan registry, `tax.pph_items` dan `approval.extra_levels` berbeda) | berlaku |
| 05-A5-2 / 14-PY-08 bawaan HR ganda | `services/hr_service.py:23-48` `DEFAULT_HR_SETTINGS` (semua daun sama dengan registry) | berlaku |
| 08-IZ-08 izin per kunci | `config_registry.E` — `permission` opsional (bawaan `settings.manage` diam-diam), `scopes` bawaan `(global, entity)`, `bertanggal` bawaan False; tidak ada penjaga kunci baru | berlaku |
| 09-NL-04 potret keputusan | `dual_control.periksa(dua_orang=…)` ada; hanya PKK yang membekukan (`cash_out_request_service.py:164,437`); tidak ada bentuk potret baku | berlaku |
| 09-NL-02 toleransi opname | `kontrol.selisih_kas.batas_nominal` (G2-C1) | **tidak berlaku — sudah G2-C1** |
| 09-NL-05 batas PD | `cash_advance_service.py:667-673` nilai PT dokumen, hitungan lintas PT | berlaku |
| 09-NL-06 batas harian | `dual_control.butuh_orang_kedua` satu nominal; `routers/cash.py:251-253` | berlaku |
| 09-NL-03 / 10-NL-03 / 10-NL-04 modal kembalian, batas saldo, jenis kas berdana tetap | tidak ada kunci; `bank_service.py:477-478` dana tetap hanya kas kecil; isi ulang (`petty_float_service.py:122-129`) dan layar (`jenisKas.js:50`, `BankAccountForm.jsx:68,142`) hanya kas kecil | **ditahan** (lihat Review Focus 4) |

## Global Constraints

- Bawaan setiap kunci baru = perilaku hari ini, dibuktikan uji "angka sama" (bawaan → hasil persis sama dengan kode lama).
- Setiap kunci baru: `permission=` izin domain (tidak pernah nama peran), `scopes=` eksplisit, `bertanggal=False`
  eksplisit (tanggal berlaku umum = 4d, G3-B), `section` terdaftar ≤ 14 kunci, teks lolos `verify_config_text.py`.
- Wewenang hanya dari izin. Tidak ada `role ==`/`role_in` baru.
- **Tidak menyentuh:** `commission_*`, `sales_force_service`, `komisi_kb0`, `config_catalog_insentif` (G2-B);
  `payment_code_service`, `ar_receipt_service` (G2-A); `middleware/`, RFID, `deploy/`; logika `dual_control` /
  `kontrol_aksi` (hanya menambah pembantu potret).
- Tidak mengubah tarif atau isi tabel peraturan (H4). Tidak menulis data nyata (H3): perubahan lingkup
  `kas.pd_terbuka_maks` membuat isian lapisan PT yang mungkin tersimpan di VPS tidak dibaca — dicatat untuk pemilik.
- Uji hemat: berkas uji terkait + tetangga dekat (`-n 0`); `test_KFT8` hanya `-k` kunci baru; tanpa suite penuh, gate,
  server, docker.

## Review Focus

1. **Kunci kolom tetap, batas berubah.** Pita umur hutang/GR-IR/stok mempertahankan id kolom lama (`1-30`, `d0_30`,
   `0-30`, …) supaya layar, ekspor, dan uji lama tidak patah; dengan batas bukan 30/60/90 judul kolom diambil dari
   jawaban server (`aging_labels` / `ap_aging_labels` / nama kelompok). Ini pola yang sama dengan `ar.aging_buckets`
   (PK-41 RP-12).
2. **Uang muka pelanggan ikut `ar.aging_buckets`** (D-12 B: dua layar disamakan), bukan kunci baru.
3. **Selaras bawaan 4b.** `tax.pph_items` (registry `[]`, literal 3 butir) dan `approval.extra_levels` (registry `{}`,
   literal PO ≥ Rp500 jt) → registry mengambil literal. Tarif PPh 23 2 % dan PP 23 0,5 % tidak berubah (hanya
   dipindah); daftar ini sudah tersimpan di dokumen grup semua instalasi yang disemai.
4. **Ditahan: modal kembalian, batas saldo kasir, jenis kas berdana tetap (c7-6).** M13 (c) memutus angka ini berbeda
   per showroom → butuh lingkup lokasi (4e, G3-B, di luar jalur ini). Pembacanya (setor harian, peringatan saldo, isi
   ulang kasir) lahir di paket showroom (G7-B); `dana_tetap` saat ini hanya bermakna untuk isi ulang kas kecil (layanan +
   tiga layar). Mendaftarkan kunci tanpa pembaca melanggar `02` §4 L5 dan INV-CFG-01. Rancangan kunci untuk G3-B/G7-B
   ditulis di laporan.
5. **Batas harian kas keluar** dihitung per PT per tanggal buku (kas keluar manual langsung yang tidak dibatalkan +
   nominal baru); kas tidak menyimpan id pembuat (hanya nama), jadi "per orang" tidak bisa dihitung andal.
6. **Batas PD satu angka grup** (M9 b): `kas.pd_terbuka_maks` menjadi lingkup grup saja; pembaca membaca nilai grup.

## Peta dampak

| Fitur / data | Status | Perubahan / uji |
|---|---|---|
| Hutang › Tagihan (`GET /vendor-bills/payables/summary`, `VendorBillsView`) | ikut berubah | kolom dari `ap.aging_buckets` PT; judul server (`aging_labels`); uji 30/60/90 sama + batas lain |
| Hutang per Pemasok (`ap_party_service`, `APBySupplierView`) | ikut berubah | judul server; KPI "Lewat lebih dari 60 hari" memakai judul kolom server; uji |
| Kartu pemasok `…/360` › hutang (`ap_party_service`) | ikut berubah | sama |
| Menara Keuangan umur hutang (`finance_tower_service._ap_snapshot`, `FinanceTowerParts`) | ikut berubah | batas dari `ap.aging_buckets` PT (Semua PT = grup); `ap_aging_labels`; jest |
| GR/IR (`grir_service`, `GrIrView`) | ikut berubah | batas `ap.aging_buckets`; judul server; jest |
| Meja Keuangan "Hutang jatuh tempo" (`work_desk_service.finance_desk`) + kartu pemasok "Jatuh tempo n hari" (`party_card`) | ikut berubah | satu kunci `ap.due_soon_days` (7) |
| Uang Muka Pelanggan (`advance_report_service`, `CustomerCreditView`) | ikut berubah | batas `ar.aging_buckets`; layar memakai kelompok server per baris; jest |
| Umur stok (`stock_analytics_service`, `StockAnalyticsView`) | ikut berubah | batas `inventory.stock_analytics.age_buckets`; nama kelompok server (layar sudah membaca `b.bucket`) |
| Peringatan piutang jatuh tempo (`alert_service.job_ar_overdue`) | ikut berubah | `notif.ar_overdue_critical_days` (PT pelanggan → grup) |
| Pengingat tagih (`customer_service.collection_reminders`) → Meja Admin Sales, Meja Keuangan, Asisten | ikut berubah | `ar.followup_cooldown_days`; `ar.collection_horizon_days` untuk dua meja |
| Meja Kredit (`credit_desk_service`) | ikut berubah | tiga kunci jendela |
| Meja Sales "Ditolak / dibatalkan (n hari)" (`role_desk_service.sales_queues`) | ikut berubah | `sales.meja_ditolak_hari`; label ikut angka |
| Kartu antrean semua meja (`DeskQueueCard`) | ikut berubah | warna umur dari `age_tone` baris yang dicap server (`desk.umur_jingga_hari`, `desk.umur_merah_hari`); meja tanpa cap (Potong, Admin Sample) tetap pakai bawaan yang sama |
| Kwitansi otomatis dari mutasi (`bank_auto_receipt_service`) | ikut berubah | `bank.kwitansi_otomatis_selisih_rp` (1) per PT mutasi; uji |
| Rekonsiliasi bank skor (`bank.amount_tolerance`) | tidak terdampak | kunci lain, makna lain |
| Makloon terima hasil (`makloon_order_service`) → nilai sisa, HPP output, jurnal | ikut berubah | `makloon.batas_nilai_sisa_pct` (95) dipotret di langkah; uji angka sama |
| Kas keluar manual (`routers/cash.py`), catatan kartu asisten (`ai_cards._catatan_kas_diajukan`), pengajuan PKK | ikut berubah | `kontrol.kas_keluar_manual.batas_harian` (0 = mati) + potret keputusan |
| Uang muka karyawan PD (`cash_advance_service.batas_pd_terbuka`) | ikut berubah | nilai grup; uji PT berbeda |
| Semua pembaca `get_effective_settings` / `get_hr_settings` / semai bootstrap | cukup diverifikasi | uji potret literal = hasil bangun; `test_uat26_d2_decisions` tetap |
| `scripts/audit_config_wiring.py` (membaca `DEFAULT_GLOBAL_SETTINGS`) | cukup diverifikasi | nama tetap tersedia lewat `__getattr__` modul |
| Pusat Pengaturan (registry, `configKeyIndex.json`, `verify_config_text`, `test_KFT1/KFT4/KFT6/KFT8`) | ikut berubah | hitungan + komentar; indeks dibangkitkan ulang |
| Penjaga `verify_config_fallback` (INV-CFG-09/10) | cukup diverifikasi | dijalankan |

## Pengaturan baru (rancangan)

| Kunci | Tipe | Bawaan | Lingkup | Izin | Konsumen |
|---|---|---|---|---|---|
| `ap.aging_buckets` | list int_asc | [30, 60, 90] | global, PT | `accounting.manage` | `vendor_bill_service.ap_aging_bucket`, `grir_service.bucket_of`, `finance_tower_service._ap_snapshot` |
| `ap.due_soon_days` | duration | 7 | global, PT | `accounting.manage` | `work_desk_service.finance_desk`, `party_card` |
| `inventory.stock_analytics.age_buckets` | list int_asc | [30, 60, 90, 180] | global, PT | `inventory.configure` | `stock_analytics_service` |
| `notif.ar_overdue_critical_days` | duration | 30 | global, PT | `scheduler.configure` | `alert_service.job_ar_overdue` |
| `ar.followup_cooldown_days` | duration | 7 | global, PT | `settings.manage` | `customer_service.collection_reminders` |
| `ar.collection_horizon_days` | duration | 30 | global, PT | `settings.manage` | `work_desk_service.sales_admin_desk`, `.finance_desk` |
| `ar.meja_kredit_jatuh_tempo_hari` · `_kaji_ulang_hari` · `_riwayat_hari` | duration | 3 · 14 · 90 | global, PT | `credit_profile.approve` | `credit_desk_service` |
| `sales.meja_ditolak_hari` | duration | 7 | global | `settings.manage` | `role_desk_service.sales_queues` |
| `desk.umur_jingga_hari` · `desk.umur_merah_hari` | duration | 3 · 7 | global | `settings.manage` | `work_desk_service.cap_warna_umur` |
| `bank.kwitansi_otomatis_selisih_rp` | money | 1 | global, PT | `settings.manage` | `bank_auto_receipt_service` |
| `makloon.batas_nilai_sisa_pct` | pct | 95 | global, PT | izin makloon | `makloon_order_service` |
| `kontrol.kas_keluar_manual.batas_harian` | money | 0 | global, PT | `settings.manage` | `routers/cash.py`, `cash_out_request_service.lewat_batas_harian` |

(Nama, izin, dan sub-judul akhir ditulis di laporan; perubahan dari rancangan ini dicatat sebagai menyimpang.)

---

### Task 1: Konvensi kunci (4c) — metadata eksplisit + penjaga INV-CFG-KONV

**Files:**
- Modify: `backend/config_registry.py` (`E()` mencatat `permission`/`scopes`/`bertanggal` eksplisit; `eksplisit(key)`)
- Create: `scripts/guardrails/verify_config_convention.py`, `scripts/guardrails/data/konvensi_kunci_lama.json`
- Modify: `scripts/gate.sh` (dua baris statik, pola INV-CFG-TXT), `docs/blueprint/02_STANDAR.md` §2.1
- Test: `backend/tests_mem/test_G2D_T1_konvensi_kunci.py`

**Interfaces:**
```python
def eksplisit(key: str) -> frozenset  # bidang yang ditulis eksplisit saat E(): subset {"permission","scopes","bertanggal"}
KONVENSI = ("permission", "scopes", "bertanggal")
```
- [x] Uji MERAH: `eksplisit` belum ada; penjaga belum ada; kunci buatan uji tanpa `permission` tidak ditolak.
- [x] Implementasi; garis dasar dibangkitkan dari registry BASIS (`--bangun`); self-test merah per kasus.
- [x] HIJAU; commit `[G2-d-pengaturan] T1 konvensi kunci baru: izin, lingkup, bertanggal + penjaga`.

### Task 2: Satu sumber nilai bawaan grup & HR (4b)

**Files:** `backend/services/config_service.py`, `backend/services/hr_service.py`, `backend/config_catalog_tax.py` /
katalog pemilik `tax.pph_items`, katalog pemilik `approval.extra_levels`; data `backend/tests_mem/data/potret_bawaan_*.json`;
Test `backend/tests_mem/test_G2D_T2_satu_sumber_bawaan.py`; `test_KFT4_registry.py` (`BERUBAH_SESUDAH`).
- [x] Uji MERAH: bawaan registry `tax.pph_items`/`approval.extra_levels` ≠ literal; berkas sumber masih memuat angka
      BPJS/PTKP/lembur.
- [x] `JALUR_BAWAAN_GLOBAL`/`JALUR_BAWAAN_HR` + `bawaan_global()`/`bawaan_hr()`; `DEFAULT_*` lewat `__getattr__` modul.
- [x] Uji "angka sama": hasil bangun == potret literal lama (JSON); semai bootstrap; `get_effective_settings` dokumen kosong.
- [x] HIJAU; commit `[G2-d-pengaturan] T2 satu sumber bawaan grup & HR`.

### Task 3: Potret keputusan "butuh orang kedua" (4c)

**Files:** `backend/services/dual_control.py` (pembantu saja), `backend/services/cash_out_request_service.py`,
`docs/blueprint/02_STANDAR.md` §2.3; Test `backend/tests_mem/test_G2D_T3_potret_keputusan.py`.
- [x] Uji MERAH: `potret_keputusan` tidak ada; PKK tidak menyimpan potret; batas diubah sesudah diajukan → pemutus memakai
      potret (dua orang tetap).
- [x] Implementasi; HIJAU; commit `[G2-d-pengaturan] T3 potret keputusan orang kedua`.

### Task 4: Umur hutang & GR/IR `ap.aging_buckets` (A2-1, A2-3, NL-07, 09-NL-01)

**Files:** `backend/config_catalog_finance.py` (atau katalog hutang), `services/vendor_bill_service.py`,
`routers/vendor_bills.py`, `services/ap_party_service.py`, `services/finance_tower_service.py`, `services/grir_service.py`,
`frontend/src/features/finance/FinanceTowerParts.jsx`, `frontend/src/features/purchasing/GrIrView.jsx`,
`frontend/src/features/finance/ap/APBySupplierView.jsx`; Test `backend/tests_mem/test_G2D_T4_umur_hutang.py` + jest.
- [x] MERAH: batas PT [15, 45, 75] tidak mengubah kolom; bawaan memberi angka sama.
- [x] Implementasi; HIJAU; commit `[G2-d-pengaturan] T4 umur hutang & GR/IR dari pengaturan`.

### Task 5: Umur uang muka pelanggan ikut `ar.aging_buckets` (A2-2, D-12 B)

**Files:** `services/advance_report_service.py`, `frontend/src/features/finance/CustomerCreditView.jsx`; Test
`test_G2D_T5_umur_uang_muka.py` + jest.
- [x] MERAH → implementasi → HIJAU; commit `[G2-d-pengaturan] T5 umur uang muka pelanggan = umur piutang`.

### Task 6: Umur stok `inventory.stock_analytics.age_buckets` (A2-4)

**Files:** `config_catalog_ops.py`, `services/stock_analytics_service.py`; Test `test_G2D_T6_umur_stok.py`.
- [x] MERAH → implementasi → HIJAU; commit `[G2-d-pengaturan] T6 umur stok dari pengaturan`.

### Task 7: Penagihan, meja, warna umur (A2-5, A2-8, A2-9, A2-10, 12-CC-05)

**Files:** katalog `core`/`kredit`/baru sub-judul "Meja kerja"; `services/alert_service.py`, `services/customer_service.py`,
`services/credit_desk_service.py`, `services/work_desk_service.py`, `services/role_desk_service.py`,
`services/party_card.py`, `routers/work_desks.py`, `frontend/src/features/sales_admin/DeskQueueCard.jsx`; Test
`test_G2D_T7_meja_penagihan.py` + jest DeskQueueCard.
- [x] MERAH (per kunci: nilai lain → perilaku lain; bawaan → sama) → implementasi → HIJAU; commit
      `[G2-d-pengaturan] T7 jendela meja, masa tenang tagih, kritis piutang, warna umur`.

### Task 8: Toleransi kwitansi otomatis (A2-7)

**Files:** `config_catalog_bank.py`, `services/bank_auto_receipt_service.py`; Test `test_G2D_T8_toleransi_kwitansi.py`.
- [x] MERAH → implementasi → HIJAU; commit `[G2-d-pengaturan] T8 toleransi kwitansi otomatis`.

### Task 9: Cadangan `or N` → bawaan registry (A5-3)

**Files:** sembilan pembaca di Cek ulang; Test `test_G2D_T9_cadangan.py` (nilai 0 sah tidak berubah jadi N; None → bawaan).
- [x] MERAH → implementasi → HIJAU; commit `[G2-d-pengaturan] T9 cadangan or N mengikuti registry`.

### Task 10: Batas nilai sisa makloon (A4-1, O9-6)

**Files:** `config_catalog_ops.py`, `services/makloon_order_service.py`; Test `test_G2D_T10_makloon_sisa.py`.
- [x] MERAH → implementasi → HIJAU; commit `[G2-d-pengaturan] T10 batas nilai sisa makloon`.

### Task 11: Nilai kas — PD satu angka grup (M9 b) + batas harian kas keluar (09-NL-06)

**Files:** `config_catalog_finance.py`, `config_catalog_kontrol.py`, `services/cash_advance_service.py`,
`services/cash_out_request_service.py`, `routers/cash.py`, `services/ai_cards.py`; Test `test_G2D_T11_nilai_kas.py`.
- [x] MERAH → implementasi → HIJAU; commit `[G2-d-pengaturan] T11 batas PD grup + batas harian kas keluar`.

### Task 12: Dokumen + laporan

**Files:** `docs/blueprint/02_STANDAR.md`, `CODEBASE_MAP.md`, `memory/PRD.md`, `docs/KN_32_GLOSARIUM_BAHASA_ANTARMUKA.md`
(bila istilah baru), rencana ini (centang + catatan pelaksanaan).
- [x] commit `[G2-d-pengaturan] T12 dokumen`.

## Catatan pelaksanaan (29–30 Nov)

Menyimpang dari rancangan di atas (alasan):
- **`ap.due_soon_days` tidak dibuat.** Kunci yang sudah ada `notif.ap_due_soon_days` ("Ingatkan hutang jatuh tempo dalam
  (hari)", bawaan 7, per PT) bermakna sama; antrean "Hutang jatuh tempo" Meja Keuangan dan "Jatuh tempo n hari" kartu
  pemasok kini membacanya **per PT dokumen** (satu angka satu pemilik, `02` §5 D1). Konsumennya ditambahkan di katalog.
- **`ar.collection_horizon_days` lingkup grup saja** (meja lintas PT memakai satu jendela); tiga jendela Meja Kredit
  berlapis PT dibaca per PT baris.
- **Uang muka pelanggan** memakai `ar.aging_buckets` (D-12 B), bukan kunci baru (rencana sudah menyebut).
- **Umur stok**: salinan kedua batas 30/60/90/180 di `analytics_engine._age_bucket_expr` (analitik/Tanya KN) ikut
  dialihkan — tidak tercatat di audit 05.
- **Sub-judul** `dua-orang-kas` berganti judul "Dua orang: kas (opname & batas harian)" (id tetap).
- **T11 (M9 b)** mengubah perilaku yang tertulis di uji lama: isian lapisan PT `kas.pd_terbuka_maks` tidak dibaca lagi;
  uji KB4 U3/U16 ditulis ulang dengan komentar keputusan; skrip lapor `scripts/blueprint/lapor_pd_terbuka_grup.py` (H3).
- **`CODEBASE_MAP.md`** dihasilkan generator (penjaga INV-DOC-01 hijau) — tidak disunting tangan; glosarium tanpa
  istilah baru.
- Ditahan (Review Focus 4): modal kembalian, batas saldo kasir, jenis kas berdana tetap.
