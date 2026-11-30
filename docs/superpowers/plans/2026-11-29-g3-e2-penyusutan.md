# G3-E2 Penyusutan aset lengkap (AT-1) — Rencana Kerja

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.
> Steps use checkbox (`- [ ]`) syntax for tracking. Jalur uang: satu tugas = satu commit `[G3-e2-penyusutan] Tn …`,
> ditinjau terpisah.

**Goal:** Aset tetap bisa disusutkan dengan lima metode (garis lurus, saldo menurun, saldo menurun ganda, jumlah angka
tahun, unit produksi) yang dipilih per kategori dan bisa ditimpa per aset; kategori dan akunnya menjadi pengaturan per
PT dari Pemetaan Akun; estimasi bisa diubah ke depan; penyusutan bulan lalu bisa berjalan otomatis per PT (bawaan mati)
lewat pintu jurnal tahan-gagal yang sama dengan tombol "Jalankan Penyusutan".

**Architecture:** Satu modul hitung murni `services/depreciation_methods.py` (tanpa database) menggantikan rumus garis
lurus yang tersalin di `run_depreciation`, `depreciation_schedule`, dan `_period_amount`. Aset menyimpan potret
kebijakannya saat dibuat (metode, tarif, kapasitas, bulan mulai, akun kategori) dan daftar **ruas** estimasi:
ruas pertama = data perolehan; tiap "Ubah estimasi" menambah ruas baru yang mulai di periode berikutnya dengan basis =
nilai buku saat itu (prospektif, periode lalu tidak disentuh). `run_depreciation` (yang sudah idempoten per aset ×
periode, bertanggal akhir periode, berklaim, dan tercatat di Posting Gagal) memanggil mesin itu; job penjadwal baru
`depreciation_auto` memanggil `run_depreciation` yang sama per PT yang sakelarnya menyala. Kategori = pengaturan tabel
`aset.kategori` (global → PT) yang menunjuk **kelompok akun**; akun aset/akumulasi/beban per kelompok = kunci Pemetaan
Akun `aset.akun.<kelompok>`, `aset.akumulasi.<kelompok>`, `aset.beban.<kelompok>` (akumulasi/beban kosong = ikut akun
umum yang berlaku hari ini). Layar: menu Aset Tetap yang ada (form Tambah Aset, pop-up Jadwal, kartu Jalankan
Penyusutan).

**Tech Stack:** FastAPI + Motor, pytest `backend/tests_mem` (mongomock), React 18 + Jest.

**Spec (laporan audit sumber):** `docs/audit/permintaan-pemilik-2026-11-29/14_keuangan_rekon_aset_kas_gaji.md` §2
(2.1 keadaan, 2.2 gap 14-AT-01…16, 2.3 peta dampak, 2.4 usulan AT-1, 2.5 catatan jalur uang). Keputusan pemilik §O6
(`docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md`, semua usul disetujui): O6-1 lima metode per kategori,
timpa per aset; O6-2 fiskal di konsultan (bukan lingkup); O6-3 bulan pertama = pengaturan per PT, bawaan sekarang;
O6-4 otomatis tiap tanggal 1 untuk bulan lalu, bawaan mati, per PT; O6-5 aset berhutang lewat tagihan pemasok (AT-2,
bukan lingkup — jalur `aset.sumber_hutang` G1-A tidak diubah).

## Cek ulang di HEAD `429edbc`

| Temuan | Keadaan di HEAD | Bukti |
|---|---|---|
| 14-AT-01 garis lurus | **Ada.** `_monthly_amount` + `_period_amount` (bulan terakhir = seluruh sisa) | `fixed_asset_service.py:217-231`; uji `test_PK23_U7` |
| 14-AT-02/03/04 saldo menurun, SMG, JAT, unit produksi | **Berlaku.** `"method": "straight_line"` tetap | `fixed_asset_service.py:332` |
| 14-AT-06 bulan pertama | **Berlaku.** Mulai bulan perolehan penuh (`_period_of(acquisition_date)`) | `:615`, `:506`, `closing_checklist.py:304` |
| 14-AT-07 kategori & akun tertanam | **Berlaku.** `CATEGORY_ACCOUNT` 4 baris; akun beban/akumulasi konstanta untuk semua kategori | `:37-44`, `:335-336` |
| 14-AT-08 ubah estimasi | **Berlaku.** Umur/residu ditolak sesudah ada penyusutan | `:482-484` |
| 14-AT-14 otomatis | **Berlaku.** Penjadwal hanya mengingatkan | `scheduler_service.py:113-116`, `alert_service.py:179-204` |
| Kontrak posting penyusutan | **Sudah ada** (dipakai ulang): entri lahir `pending`, `post_durable`, register sesudah `posted`, idempoten per (aset, periode), tanggal akhir periode, periode tertutup ditolak sebelum klaim, Posting Gagal jenis `asset_depreciation` | `:578-703`, `posting_registry.py:841` |
| Akun kategori per PT | Kunci `aset.akumulasi_penyusutan` / `aset.beban_penyusutan` (`remap=True`) memetakan semua aset per PT | `gl_mapping_registry.py:202-205` |

## Global Constraints

- Bahasa Indonesia; LF; tanpa nama model/alat di berkas repo.
- Wewenang hanya izin `fixed_asset.{view,create,update,run}` yang sudah ada (tidak ada izin baru). Ubah estimasi dan
  catat pemakaian = `fixed_asset.update`; pratinjau jadwal = `fixed_asset.view`.
- Nilai aturan = pengaturan registry (`backend/config_catalog_aset.py`), pengubah `accounting.manage` (pola
  `gl.tanggal_jurnal_periodik`); bawaan = perilaku hari ini:

  | Kunci | Tipe | Bawaan | Arti bawaan |
  |---|---|---|---|
  | `aset.kategori` | tabel | 4 kategori sekarang, garis lurus, 60 bln, residu 0 % | sama dengan form hari ini |
  | `aset.bulan_pertama` | pilihan | `bulan_perolehan` | penuh di bulan perolehan (hari ini) |
  | `aset.batas_tanggal_bulan_pertama` | angka (tanggal) | 15 | hanya dipakai pilihan "batas tanggal" |
  | `aset.penyusutan_otomatis` | ya/tidak | tidak | penyusutan manual (hari ini) |
  | `aset.tanggal_penyusutan_otomatis` | angka (tanggal) | 1 | O6-4 "tiap tanggal 1" |

- Akun hanya dari Pemetaan Akun. Kunci baru: `aset.akun.<k>` (bawaan = kode `CATEGORY_ACCOUNT` hari ini),
  `aset.akumulasi.<k>` / `aset.beban.<k>` (tanpa pemetaan = ikut `aset.akumulasi_penyusutan` / `aset.beban_penyusutan`,
  persis hari ini). Tidak ada akun baru yang ditebak (H4).
- Kontrak posting `02` §1 tidak diubah bentuknya: penyusutan otomatis = `run_depreciation` yang sama (PERIKSA periode
  per PT sebelum klaim, klaim per aset × periode, entri `pending`, `post_durable`, register sesudah terbit).
- Uang dibulatkan 2 desimal per periode; Σ seluruh periode = nilai yang disusutkan (bulan terakhir mengambil sisa).
- Hemat uji: berkas uji baru + tetangga (`test_PK23_aset_tetap.py`, `test_PK22_penggajian.py`, `test_KPT7_setara.py`,
  `test_tz_dini_hari_wib.py`, `test_KFT8` untuk kunci baru saja), `-n 0`.

## Review Focus

1. Garis lurus lama identik per sen (aset lama tanpa field baru, U7 48 bulan).
2. Angka tiap metode = hitungan tangan di docstring uji; Σ = perolehan − residu.
3. Ubah estimasi tidak mengubah entri/jurnal lalu; konkurensi dengan klaim penyusutan.
4. Job otomatis: bawaan mati; PT lain tidak ikut; periode tertutup ditolak sebelum klaim; gagal → Posting Gagal →
   ulang → tepat satu jurnal.
5. Kunci pemetaan per kelompok tidak mengubah jurnal PT yang tidak memetakannya.

## Peta dampak

| Fitur / data | Membaca/menulis | Yang ikut diubah / diuji |
|---|---|---|
| `run_depreciation`, `depreciation_schedule`, `_period_amount`, `_expected_period` | rumus & bulan mulai | Satu mesin (`depreciation_methods`); uji garis lurus lama identik (T1, T3) |
| `_apply_dep_to_register` / `_post_dep_entry` | register aset | entri nol (unit produksi tanpa pemakaian) diterapkan tanpa jurnal (`not_required`) (T4) |
| `update_asset` (PATCH) | umur/residu/metode | sebelum ada penyusutan: field metode ikut boleh diubah; sesudahnya diarahkan ke Ubah estimasi (T5) |
| Pindah antar-PT (`fixed_asset_transfer_service`) | metode, residu, umur sisa, akun | aset pengganti membawa metode/tarif/sisa kapasitas; akun akumulasi/beban dari kelompok PT penerima. Uji Σ dua PT = nilai disusutkan (T6) |
| Pelepasan | akun akumulasi aset | memakai akun yang dipotret aset (tidak berubah); akun kelompok yang dipetakan tidak dialihkan pemetaan umum (T2) |
| Tutup buku butir `penyusutan` (`closing_checklist.py`) | bulan mulai, sisa | bulan mulai dari aset (T3) |
| Pengingat `depreciation_due` (`alert_service`) | perkiraan nominal | perkiraan dari mesin (`next_depreciation`) (T6) |
| Penjadwal | job baru `depreciation_auto` | sakelar per PT bawaan mati; ambang = tanggal jalan (T7) |
| Pemetaan Akun (`gl_mapping_registry/service`) | 12 kunci `aset.*.<kelompok>` | `resolve` mengenal "ikut kunci umum" supaya layar Pemetaan menampilkan akun yang benar-benar dipakai (T2) |
| Pusat Pengaturan | 5 kunci `aset.*` | putaran KF-T8 untuk kunci baru (T2, T3, T7) |
| `verify_data_integrity.py` FA-1/FA-2 | Σ entri = akumulasi | entri nol `not_required` ikut terhitung (nol) — tetap benar; FA-3 hanya 1-2900 (sudah begitu sejak pemetaan umum) → dicatat |
| Buku fiskal, revaluasi, penurunan nilai, pelepasan berpembeli/PPN, aset dari tagihan, lokasi | — | **bukan lingkup** (AT-2, AT-3) |
| Visibilitas nominal (G3-C) | nilai buku | dicatat untuk G3-C (redaktor), tidak disentuh di sini |

## Rumus (dipakai semua tugas)

Notasi satu ruas: basis `B` (perolehan, atau nilai buku saat estimasi diubah), residu `S`, umur ruas `L` bulan,
`D = B − S`. Bulan ke-`j` ruas (0 = pertama), tahun ruas `k = j // 12`, panjang tahun `n_k = min(12, L − 12k)`.

- **Garis lurus:** `round(D / L, 2)`.
- **Saldo menurun (tarif tetap `r` %/tahun)** dan **saldo menurun ganda** (`r = 2 × 12 / L`): tiap awal tahun ruas,
  `nb = B − Σ sebelumnya`; `smn = nb × r / 12`; `gl = (nb − S) / (L − 12k)`; bila `gl ≥ smn` → pindah garis lurus dan
  tetap garis lurus; nominal bulan tahun itu = `round(max, 2)`.
- **Jumlah angka tahun:** bobot tahun `w_k = (L − 12k) / 12`; `Σ = Σ_k w_k × n_k / 12`; nominal tahun
  `D × w_k × (n_k/12) / Σ`; per bulan `round(tahun / n_k, 2)` (umur kelipatan 12 = rumus buku teks).
- **Unit produksi:** tarif per satuan `D / U_ruas`; nominal = `round(tarif × pemakaian, 2)`; pemakaian yang membuat
  kumulatif ≥ kapasitas → seluruh sisa; pemakaian periode belum dicatat → periode dilewati beralasan; dicatat 0 → entri 0
  tanpa jurnal (periode tetap maju).
- Semua metode: nominal ≤ sisa (`nilai buku − S`); bulan terakhir umur aset = seluruh sisa.
- **Bulan pertama:** `bulan_perolehan` → bulan perolehan; `bulan_berikutnya` → bulan sesudahnya; `batas_tanggal` →
  bulan perolehan bila tanggal ≤ batas, selain itu bulan sesudahnya. Dipotret ke aset (`depreciation_start_period`).

### Task 1: Mesin hitung murni lima metode

**Files:** Create `backend/services/depreciation_methods.py`; Test `backend/tests_mem/test_G3E2_T1_mesin_penyusutan.py`.

**Interfaces:** `METHODS`, `METHOD_LABEL`, `start_period(acq_date, rule, cutoff) -> "YYYY-MM"`,
`segment_plan(seg) -> List[float]` (metode tanpa pemakaian), `period_amount(seg, j, remaining, *, last, usage, used)`,
`segments(asset) -> List[seg]`, `next_amount(asset) -> {period, amount, needs_usage}`, `project(asset, entries)`.

- [x] Uji merah (impor modul gagal): garis lurus 1.000.000/48 = 20.833,33 ×47 + 20.833,49 identik dengan
  `_period_amount` lama untuk sampel umur/residu; SMG 12 jt/48; SM 25 % 10 jt/96; SMG residu 10 jt/1 jt/60 berhenti di
  bulan 55; JAT 10 jt/1 jt/48; unit produksi; tiga aturan bulan pertama.
- [x] Implementasi; uji hijau; commit `[G3-e2-penyusutan] T1 mesin hitung lima metode penyusutan`.

### Task 2: Kategori & akun per PT dari pengaturan + Pemetaan Akun

**Files:** Create `backend/config_catalog_aset.py`; Modify `backend/config_registry.py` (sub-judul `aset-tetap`, format
`kategori_aset`), `backend/server.py`/pemuat katalog, `backend/services/gl_mapping_registry.py` (12 kunci, `ikut`),
`backend/services/gl_mapping_service.py` (`resolve` ikut kunci umum), `backend/services/fixed_asset_service.py`
(`categories`, `category_accounts`, create memakai kategori), `backend/services/gl_service.py` (`post_depreciation` /
`post_asset_disposal` menerima akun tetap), `backend/routers/fixed_assets.py` (meta); Test
`backend/tests_mem/test_G3E2_T2_kategori_akun.py`.

- [x] Uji merah: putaran t1_config `aset.kategori`; kategori tak dikenal / nonaktif → 400 tanpa tulisan; PT KSC menambah
  kategori "Komputer" (kelompok inventaris, 36 bln) → hanya KSC yang melihatnya; tanpa pemetaan jurnal perolehan
  Dr 1-2100 dan penyusutan Dr 6-6000/Cr 1-2900 (sama dengan hari ini); `aset.akumulasi.kendaraan` → 1-2910 untuk KSC
  → penyusutan Cr 1-2910 walau pemetaan umum 1-2900 dialihkan; PT lain tetap 1-2900; layar Pemetaan menampilkan akun
  yang dipakai.
- [x] Implementasi; hijau + `test_PK23_aset_tetap.py`, `test_G1A_T3_akun_kontrol_pilihan.py`; commit `T2`.

### Task 3: Metode per aset di perolehan, jadwal, dan penyusutan + bulan pertama

**Files:** Modify `fixed_asset_service.py` (`create_asset`, `run_depreciation`, `depreciation_schedule`,
`_expected_period`, `list_assets`, `get_asset`), `closing_checklist.py`, `config_catalog_aset.py`
(`aset.bulan_pertama`, `aset.batas_tanggal_bulan_pertama`), router (isian metode + pratinjau
`GET /fixed-assets/schedule-preview`); Test `backend/tests_mem/test_G3E2_T3_metode_aset.py`.

- [x] Uji merah: aset SMG lewat API → jurnal bulan 1 = 500.000, bulan 13 = 250.000; aset JAT → 300.000; timpa metode
  per aset dari bawaan kategori (potret `category_policy`); SM tanpa tarif → 400; bulan pertama `bulan_berikutnya`
  untuk KSC → perolehan 20 Sep mulai Okt, KANDA tetap Sep; `batas_tanggal` 15 → 15 Sep = Sep, 16 Sep = Okt; aset lama
  tanpa field baru = garis lurus dari bulan perolehan; pratinjau = jadwal aset yang dibuat.
- [x] Implementasi; hijau + tetangga; commit `T3`.

### Task 4: Unit produksi — catat pemakaian per periode

**Files:** Modify `fixed_asset_service.py` (`record_usage`, `_post_dep_entry` entri nol), router
`POST /fixed-assets/{id}/usage`; Test `backend/tests_mem/test_G3E2_T4_unit_produksi.py`.

- [x] Uji merah: tanpa pemakaian → dilewati beralasan, tanpa entri/klaim; 1.500 jam × 100 = 150.000; 0 jam → entri 0
  `not_required` tanpa jurnal, periode maju; ubah pemakaian periode yang sudah disusutkan → 409; kapasitas habis →
  sisa; jurnal gagal → Posting Gagal → ulang → satu jurnal.
- [x] Implementasi; hijau; commit `T4`.

### Task 5: Ubah estimasi prospektif

**Files:** Modify `fixed_asset_service.py` (`change_estimate`, klaim penyusutan bersyarat `estimate_rev`,
`update_asset`), router `POST /fixed-assets/{id}/estimate`; Test `backend/tests_mem/test_G3E2_T5_ubah_estimasi.py`.

- [x] Uji merah: garis lurus 12 jt/48 sesudah 12 bulan → umur 60, residu 600.000 → 175.000/bulan, 12 entri lama tetap
  250.000, jurnal lama tidak berubah, Σ akhir = 11.400.000; SMG ruas baru; belum pernah disusutkan → 409 (ubah data
  aset); penyusutan belum berjurnal → 409; residu ≥ nilai buku → 400; alasan wajib; kirim ulang isi sama = tidak ada
  ruas kedua; klaim periode berikutnya sedang berjalan → 409.
- [x] Implementasi; hijau + PK23; commit `T5`.

### Task 6: Pindah antar-PT, pengingat, dan tutup buku membaca mesin

**Files:** Modify `fixed_asset_transfer_service.py`, `alert_service.py`; Test
`backend/tests_mem/test_G3E2_T6_pindah_pengingat.py`.

- [x] Uji merah: aset SMG dipindah sesudah 12 bulan → pengganti SMG umur sisa 36, Σ penyusutan dua PT = perolehan −
  residu; unit produksi membawa sisa kapasitas; pengingat menyebut perkiraan dari mesin.
- [x] Implementasi; hijau + PK23, KPT7; commit `T6`.

### Task 7: Penyusutan otomatis per PT

**Files:** Modify `scheduler_service.py` (job `depreciation_auto`, ambang), `fixed_asset_service.py`
(`job_depreciation_auto`), `config_catalog_aset.py` (`aset.penyusutan_otomatis`, `aset.tanggal_penyusutan_otomatis`);
Test `backend/tests_mem/test_G3E2_T7_penyusutan_otomatis.py`.

- [x] Uji merah: bawaan mati → tidak ada entri; KSC menyala, hari ini 1 Nov → entri Okt bertanggal 31 Okt, KANDA tidak;
  dijalankan lagi → tidak ada jurnal kedua; tanggal jalan 5 dan hari ini 3 → tidak jalan; periode KSC tertutup →
  dilaporkan, PT lain tetap jalan, tidak ada klaim; jurnal dipaksa gagal → Posting Gagal → ulang → satu jurnal.
- [x] Implementasi; hijau; commit `T7`.

### Task 8: Layar Aset Tetap

**Files:** Create `frontend/src/features/finance/FixedAssetMethodParts.jsx` (isian metode, pop-up Ubah estimasi, pop-up
Catat pemakaian), Modify `FixedAssetsParts.jsx` (form & jadwal; dipecah supaya < 500 baris), `FixedAssetsView.jsx`
(kartu jalankan: perkiraan dari server, status otomatis); Test
`frontend/src/features/__tests__/g3e2Penyusutan.test.js`.

- [x] Uji merah: pilih kategori mengisi metode/umur/residu bawaan dan label "bawaan kategori"; ganti metode → "khusus
  aset ini" dan isian tarif/kapasitas muncul; simpan mengirim metode; jadwal menampilkan metode, ruas estimasi, baris
  perkiraan; tombol Ubah estimasi/Catat pemakaian hanya dengan izin `fixed_asset.update`.
- [x] Implementasi; jest hijau (+ `pk23AsetTetap`, `phase3P4Popups`, `pk13MoneyConfirm`); penjaga UI tanpa baris baru;
  commit `T8`.

### Task 9: Dokumen

- [x] `ENTITY_REGISTRY.md` (field aset & entri baru), `CODEBASE_MAP.md` (modul baru), `memory/PRD.md` (fitur);
  commit `T9`.

## Berikutnya (bukan lingkup, dicatat)

AT-2 (aset dari tagihan pemasok; tutup pilihan "Dibeli secara hutang"; lokasi & pemegang; pelepasan berpembeli, PPN,
kas berekening; penyusutan bulan lepas otomatis), AT-3 (buku fiskal & kelompok harta PMK, koreksi fiskal, penurunan
nilai, revaluasi), kategori tanpa penyusutan (tanah), kelompok akun tambahan di luar empat kelompok sekarang, penyusutan
otomatis yang mengejar periode tertinggal.
