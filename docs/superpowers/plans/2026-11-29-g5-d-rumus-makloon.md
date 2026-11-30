# G5-D Rumus hasil/susut makloon per tahap, per artikel, per mitra (bertanggal) + perkiraan hasil jadi (MK-5) — Rencana Kerja

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Permintaan pemilik 29 Nov (tambahan 3): "soal maklon produksi pastikan rumus itu bisa di set dan bisa saja beda
per artikel dan supplier juga bisa beda". Hasil paket: (1) satu **tabel Aturan Hasil** bertanggal per PT × tahap, boleh
dipersempit per **artikel** dan/atau per **mitra**; (2) **satu penyelesai** susut/yield/sisa yang dipakai SPK baru,
rencana mundur rute, pratinjau Wizard, dan perkiraan — urutan sumbernya pengaturan, kontrak mitra menimpa; (3) isian
opsional **yard per kg** per artikel untuk benang (kg) → kain (yard) bila gramasi/lebar belum benar (O12-3, menunggu MD);
(4) **hasil nyata** rata-rata N bulan (bawaan 6) sebagai pembanding, sekaligus skor mitra per satuan (N10-07);
(5) **Perkiraan Hasil Jadi**: dari stok, kain di mitra, dan PO bahan yang belum datang — ditampilkan terpisah — plus
HPP per satuan jadi hanya bagi pemegang `nominal.harga_pokok`; (6) Tanya KN memakai fungsi perkiraan yang sama.

**Architecture:**
* Koleksi baru `makloon_yield_rules` (dokumen = SATU versi aturan; tidak pernah diubah sesudah berlaku). Kunci aturan =
  (PT, tahap, artikel atau kosong, mitra atau kosong). Versi berlaku pada tanggal D = versi tak-batal dengan
  `berlaku_dari` ≤ D terbaru; versi `aktif: false` = aturan diakhiri sejak tanggalnya. Tanggal mulai tidak boleh mundur
  (≥ hari ini, WIB) — perubahan hanya berlaku sejak tanggalnya, SPK lama tidak bergeser. Pola sama dengan nilai
  bertanggal Pusat Pengaturan (`config_resolver.nilai_pada`), tetapi di koleksi sendiri karena lapisan registri tidak
  mengenal mitra × artikel dan tabelnya bisa ratusan baris.
* `services/makloon_hasil_service.py` (baru) — CRUD versi, pembaca `aturan_berlaku(...)`, realisasi (hasil nyata).
* `makloon_order_service.resolve_hasil(...)` (async, baru) menggantikan isi `resolve_shrink_yield` (G1-D menyiapkan titik
  ganti ini): tingkat-tingkat sumber dibaca sekali, lalu susut, yield, dan sisa dipilih menurut urutan pengaturan
  `makloon.urutan_sumber_hasil`. Dipakai `create_makloon_order`, `step_forward_estimate` (→ `plan_makloon`, PR prefill),
  `estimate_step_preview` (Wizard), dan perkiraan. Langkah SPK memotret sumbernya (`hasil_sumber`); estimasi ulang
  beruntun (`_reestimate_step`) tetap memakai potret.
* `services/makloon_perkiraan_service.py` (baru) — rantai dari rute utama artikel jadi (pembangun rantai `plan_makloon`
  dipecah menjadi `rantai_rute`, dipakai bersama), faktor maju per langkah dari mesin yang sama dengan SPK, sumber angka
  dari fungsi yang sudah ada: stok = `stock_figures.available_by_owner`, PO & SPK berjalan = `stock_figures.incoming_rows`
  (sumber `po`, `makloon`), posisi di mitra = `makloon_wip_service.langkah_di_mitra` + `agregat_posisi`.
* Router baru `routers/makloon_hasil.py` (`/api/makloon-hasil/*`, `/api/makloon-perkiraan*`).

**Tech Stack:** FastAPI + Motor, pytest `backend/tests_mem` (mongomock, `-n 0`); React 18 (`ListPageParts`, `FormModal`,
`KNSelect`), jest.

## Spec (laporan audit sumber)

`docs/audit/permintaan-pemilik-2026-11-29/15_wip_makloon_rantai.md` §5 (N12: §5.1 keadaan, §5.2 cacat, §5.3 data &
pengaturan, §5.4 usul), §6 (tabel gabungan baris MK-5: N12-01, N12-03, N12-04, N12-05, N10-07), §7 baris MK-5.
Keputusan `docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md` §O12 + "Jawaban pemilik atas bagian O" (semua usul
disetujui; tambahan 3 = rumus per artikel & per mitra):
* **O12-1** dasar = tabel per tahap; kontrak mitra menimpa; hasil nyata (6 bulan) pembanding. Tambahan pemilik: beda per
  artikel dan per mitra.
* **O12-2** perkiraan dari stok, kain di mitra, dan PO bahan yang belum datang — ditampilkan terpisah.
* **O12-3** GSM/lebar vs "yard per kg" — **menunggu MD**: dibangun dengan bawaan perilaku hari ini (GSM × lebar dulu),
  isian yard per kg opsional, urutan bisa diubah di pengaturan (`00_ATURAN_EKSEKUSI.md` §4.1).
* **O12-4** HPP per yard jadi hanya untuk pemegang izin nominal "harga pokok".

### Cek ulang tiap butir di BASIS `4b17b80`

| Butir | Keadaan di BASIS | Putusan |
|---|---|---|
| N12-01 tidak ada "dari stok saya → berapa jadi" | hanya rencana mundur `plan-from-route` di balik `makloon_order.create` (`routers/makloon_orders.py:153-159`) | **berlaku** → T5, T6, T7 |
| N12-02 rumus mundur tanpa konversi satuan | G1-D T4: `plan_makloon` membalik mesin maju `step_forward_estimate` (`product_route_service.py:548-648`) | **tidak berlaku — bukti** `test_MK0_makloon_cepat.py` T4 (dijalankan ulang sebagai tetangga) |
| N12-03 angka hasil tanpa satu tempat bertanggal; prioritas tertanam | `resolve_shrink_yield` = langkah > kontrak > resep > kebijakan, tertulis di kode (`makloon_order_service.py:389-408`); resep tanpa tanggal; tidak ada aturan per tahap / artikel tanpa kontrak | **berlaku** → T1, T2 |
| Tambahan 3: beda per artikel & per mitra | kontrak = mitra × proses (× produk hasil); tidak ada aturan per artikel lintas mitra, per mitra lintas artikel, atau per tahap | **berlaku** → T1, T2 |
| N12-04 proyeksi stok + WIP tidak lengkap | "akan datang" sudah memuat SPK `partially_received` (G1-D T3) tetapi bahan di mitra & PO bahan tidak diterjemahkan ke "jadi A" | **berlaku sebagian** → T5 |
| N12-05 / N10-07 realisasi & skor mitra campur satuan | `makloon_service.compute_makloon_scorecard` menjumlah qty kg + yard dalam satu rasio (`makloon_service.py:35-43`) | **berlaku** → T4 |
| Pratinjau Wizard beda dengan simpan (kekhawatiran laporan G1-D) | `estimate_step_preview` tidak memakai susut resep dan yield kontrak (`makloon_order_service.py:2459-2470`) | **berlaku** (peta dampak) → T2 |

## Presedensi sumber angka (dicatat sesuai brief; bisa diubah di pengaturan)

Tingkat, dari yang paling spesifik (bawaan `makloon.urutan_sumber_hasil`):

| # | Tingkat (`value`) | Arti | Sumber |
|---|---|---|---|
| 0 | — (selalu pertama) | Isian di langkah SPK itu sendiri (susut/yield/sisa diketik, yield wajib alasan) | payload langkah |
| 1 | `kontrak_artikel` | Kontrak mitra yang menyebut barang hasil (mitra × artikel) | `supplier_contracts` (`resolve_active`) |
| 2 | `mitra_artikel` | Aturan hasil tahap × mitra × artikel | `makloon_yield_rules` |
| 3 | `kontrak` | Kontrak mitra tanpa barang (mitra × proses) | `supplier_contracts` |
| 4 | `mitra_tahap` | Aturan hasil tahap × mitra (semua artikel) | `makloon_yield_rules` |
| 5 | `artikel_tahap` | Aturan hasil tahap × artikel (semua mitra) | `makloon_yield_rules` |
| 6 | `tahap` | Aturan hasil tahap (semua artikel, semua mitra) — dasar O12-1 | `makloon_yield_rules` |
| 7 | `resep` | Resep proses yang dipilih di langkah | `process_recipes` |
| 8 | — (selalu terakhir) | Susut standar PT (`makloon.default_shrinkage_pct`) | Pusat Pengaturan |

Aturan pilih: untuk tiap angka (susut, yield, sisa) dipakai tingkat PERTAMA di urutan yang mengisinya. Kontrak mengisi
susut bila `shrinkage_pct > 0`, yield bila `yield_factor > 0`, sisa bila `byproduct_pct > 0` (perilaku lama: 0 = "kosong").
Resep mengisi susut bila `waste_pct` diisi, sisa bila `byproduct_pct > 0`, tidak pernah yield (PS-03). Sisa: resep tetap
didahulukan dari kontrak dan tabel (perilaku lama `langkah > resep > kontrak`, supaya bawaan = perilaku hari ini).
Kebijakan PT hanya untuk susut. "Artikel" = artikel (template) **barang hasil langkah**. Dengan tabel kosong, urutan bawaan
menghasilkan angka yang sama persis dengan hari ini (dibuktikan T2-U1 dan uji lama MK0/MPT2).

## Global Constraints

- Bahasa Indonesia; LF; tidak ada nama model di berkas. Commit `[G5-D] Tn …` + trailer.
- Wewenang hanya izin: baca aturan `makloon.view` ATAU `makloon_order.view`; tulis aturan `makloon.configure` (izin yang
  sudah mengubah pengaturan makloon); perkiraan = izin baru `makloon_estimate.view` (usul audit §5.3, terpisah dari
  `makloon_order.create`); HPP perkiraan = redaktor nominal kelompok `harga_pokok`.
- Kunci baru menulis `permission=("makloon","configure")`, `scopes=`, `bertanggal=` (INV-CFG-KONV); label ≤ 45 huruf.
- Tidak ada jurnal, akun, atau perubahan nilai persediaan. Batas nilai sisa 95 % (`makloon.batas_nilai_sisa_pct`) tidak
  disentuh (valuasi, bukan rumus hasil) — angka qty sisa perkiraan datang dari penyelesai yang sama.
- Tidak menyentuh kartu pihak (G5-A), kas kecil/BKK (G5-C), `vendor_bill*`, `deploy/`, `middleware/`, gate RFID.
- Berkas bersama di luar wilayah yang perlu satu baris: `server.py` (sertakan router), `permissions_config.py`,
  `access_modules.py`, `nominal_registry.py`, `schemas.py` (isian yard per kg artikel), `ai_tools.py` + skema alat
  Tanya KN, frontend `hubTabs.js`/`navMeta.js`/`navStructure.js`/`AppViewRouter.jsx`/`appViewImports.js`.
- Uji hemat: berkas uji G5-D + tetangga (`test_MK0_makloon_cepat`, `test_MPT2_spk_dari_rute`, `test_MPT1_rute_produk`,
  `test_G4D_pemantauan_makloon`, `test_G2F_stok_wip_mitra`, `test_KFT1_izin_pengaturan`, `test_PRT9_izin_bawaan`,
  `test_G3C_T6_penjaga`, `test_AGT1_kartu`), `-n 0`.

## Review Focus

- T2: tabel kosong = angka lama persis (susut, yield, sisa, sumber); kontrak tetap menimpa tabel pada tingkat setara;
  SPK memotret aturan pada tanggal SPK dan estimasi ulang tidak membaca tabel lagi.
- T1: versi tidak pernah diubah sesudah berlaku; tidak bisa berlaku mundur; PT dari sesi (N1).
- T5: tidak ada rumus kedua — faktor dari `step_forward_estimate`, qty dari fungsi stok/akan datang/posisi yang ada;
  angka uang hanya lewat redaktor nominal.

## Peta dampak

| Fitur / data | Status | Perubahan | Uji |
|---|---|---|---|
| Buat SPK (`create_makloon_order`: API, Wizard, realisasi PR, Pesanan Khusus, seed) | ikut berubah | Susut/yield/sisa dari `resolve_hasil`; potret `hasil_sumber` + `shrinkage_source` bertingkat | T2-U1…U4 |
| Estimasi SPK beruntun (`_reestimate_step` / `_reestimate_next`, N10-01) | cukup diverifikasi | Memakai susut/yield/sisa tersimpan di langkah (potret), tidak membaca tabel | T2-U4 + MK0 T2 |
| `forecast` SPK (daftar "est. hasil", rincian, buku bahan, Pesanan Khusus) | cukup diverifikasi | Dibangun dari langkah (sama) | MK0 T2 |
| Barang akan datang / Ketersediaan (`stock_figures.incoming_rows` makloon) | cukup diverifikasi | Membaca `expected_output_qty` langkah akhir (sumber sama) | MK0 T3; T5-U1 memakai fungsi ini |
| Rencana mundur rute (`plan_makloon`, `plan-from-route`, prefill PR jalur rute) | ikut berubah | Faktor dari `step_forward_estimate` → `resolve_hasil` (satu fungsi); rantai dipecah ke `rantai_rute` | T2-U5 + MK0 T4, MPT2 |
| Pratinjau Wizard (`estimate_step_preview`) | ikut berubah | Penyelesai sama (+ resep bila dikirim) — pratinjau = tersimpan | T2-U5 |
| Klaim selisih (`evaluate_variance` vs estimasi) | ikut berubah (otomatis) | SPK baru dibandingkan dengan estimasi dari aturan; SPK lama tidak | T2-U4 |
| Batas nilai sisa 95 % (`receive_step`) | cukup diverifikasi | Tidak berubah (valuasi); qty sisa estimasi dari penyelesai yang sama | G2D T10 tetap |
| Kontrak mitra (layar & `resolve_active`) | tidak terdampak | Susut/yield/sisa kontrak tetap dibaca, sekarang sebagai tingkat 1/3 | T2-U2 |
| Resep proses | tidak terdampak | Tingkat `resep` | T2-U1 |
| Master artikel (template) | ikut berubah | Isian opsional "Yard per kg" | T3 |
| Mesin estimasi (`makloon_calc_service.estimate_output`) | ikut berubah | Konversi kg ↔ panjang memakai yard per kg sesuai pengaturan | T3-U1…U3 |
| Skor mitra (`compute_makloon_scorecard`, panel skor, Kinerja Mitra Makloon) | ikut berubah | Yield per pasangan satuan; rasio campur satuan tidak dihitung | T4-U2 |
| Stok di Mitra (posisi, rantai) | tidak terdampak | Fungsinya dipakai perkiraan (bukan diubah) | G4-D tetap |
| Tanya KN (`makloon_status`, daftar baru `makloon_perkiraan`) | ikut berubah | Daftar perkiraan memanggil fungsi perkiraan yang sama; tanpa Rupiah | T6 |
| Visibilitas nominal | ikut berubah | Jenis `perkiraan_hasil` (kelompok `harga_pokok`) + jalur `/api/makloon-perkiraan` | T5-U2 + G3C T6 |
| Simulator pengaturan (`makloon.default_shrinkage_pct`) | cukup diverifikasi | Tetap tingkat terakhir | — |
| Izin & menu | ikut berubah | Izin `makloon_estimate.view`; tab Aturan Hasil (Master Pembelian, 6 tab) dan Perkiraan Hasil Jadi (Stok & ATP, 5 tab) | T1-U4, T5-U3, T7 |
| Data lama (SPK berjalan) | tidak terdampak | Tidak dihitung ulang; tabel kosong saat dipasang | — |

---

### Task 1: Tabel Aturan Hasil bertanggal + API

**Files:** `backend/services/makloon_hasil_service.py` (baru), `backend/routers/makloon_hasil.py` (baru), `backend/server.py`
(sertakan router), `backend/tests_mem/test_G5D_rumus_makloon.py` (baru).

**Interfaces:**
- Koleksi `makloon_yield_rules`: `{id, entity_id, stage_code, stage_label, artikel_id, artikel_nama, makloon_id,
  makloon_name, susut_pct, sisa_pct|None, yield_factor|None, alasan, aktif, berlaku_dari, status: active|cancelled,
  created_by, created_at, cancelled_by, cancelled_at, cancel_reason}`.
- `TINGKAT_TABEL = ("mitra_artikel", "mitra_tahap", "artikel_tahap", "tahap")`; `tingkat_dari(row)`.
- `async simpan_versi(payload, *, entity_id, actor) -> row` (400 pesan Indonesia: tahap tidak ada / tidak mengubah kain;
  artikel tidak ada / tahap artikel ≠ hasil tahap; mitra tidak ada di PT / tidak mengerjakan prosesnya; susut 0–100; sisa
  0–100; yield > 0 wajib alasan; `berlaku_dari` < hari ini).
- `async batalkan(rule_id, *, entity_id, actor, alasan)` — hanya versi yang belum berlaku (409 bila sudah berlaku).
- `async aturan_berlaku(entity_id, stage_code, artikel_id, makloon_id, tanggal) -> {tingkat: row}` (versi `aktif: false`
  = tingkat itu kosong).
- `async daftar(entity_id, *, tanggal, stage_code, artikel_id, makloon_id, q, semua_versi) -> {items, total}`.
- API: `GET /api/makloon-hasil/aturan`, `POST /api/makloon-hasil/aturan`, `POST /api/makloon-hasil/aturan/{id}/batal`,
  `GET /api/makloon-hasil/aturan/riwayat` (versi satu kunci).

- [x] U1 MERAH: dua versi "Celup" (susut 4 % sejak hari ini, 5 % sejak +10 hari) → `aturan_berlaku` hari ini = 4, pada
  +10 = 5; daftar berlaku hari ini menampilkan 4 dan versi mendatang.
- [x] U2 MERAH: `berlaku_dari` kemarin → 400 "tidak bisa berlaku mundur".
- [x] U3 MERAH: batal versi mendatang → status batal, tidak terbaca; batal versi yang sudah berlaku → 409.
- [x] U4 MERAH: izin — peran Tanpa Acuan `makloon.configure` → 200 tulis; `makloon_order.view` saja → baca 200, tulis 403;
  Manajer Kosong → 403 baca & tulis.
- [x] U5 MERAH: validasi tahap/artikel/mitra/angka/alasan yield (pesan per kasus); PT dari sesi.
- [x] U6 MERAH: versi "akhiri aturan" (`aktif: false`) → tingkat itu tidak terbaca sejak tanggalnya.
- [x] Implementasi → HIJAU. Commit `[G5-D] T1 …`.

### Task 2: Satu penyelesai susut/yield/sisa (urutan = pengaturan) dipakai SPK, rencana, pratinjau

**Files:** `backend/services/makloon_order_service.py` (`resolve_hasil`, `resolve_shrink_yield` → pemilih murni,
`step_forward_estimate`, `create_makloon_order`, `estimate_step_preview`), `backend/schemas_makloon.py`
(`MakloonEstimateIn.recipe_id`), `backend/config_catalog_ops.py` (`makloon.urutan_sumber_hasil`),
`backend/tests_mem/test_G5D_rumus_makloon.py`, `backend/tests_mem/test_KFT1_izin_pengaturan.py` (hitungan kunci).

**Interfaces:**
- Pengaturan `makloon.urutan_sumber_hasil` — `list`, `items="options"`, `ordered=True`, bawaan
  `["kontrak_artikel","mitra_artikel","kontrak","mitra_tahap","artikel_tahap","tahap","resep"]`, `scopes=("global",
  "entity")`, `bertanggal=True` (dibaca `nilai_pada` pada tanggal SPK), izin `makloon.configure`.
- `async resolve_hasil(s, rcp, contract, settings, *, entity_id, stage_code, out_pid, makloon_id, tanggal) -> {shrink,
  shrink_src, yield_factor, yield_src, byproduct_pct, byproduct_src, sumber}`; `sumber` = `{susut|yield|sisa: {tingkat,
  label, rule_id, berlaku_dari}}` disimpan di langkah sebagai `hasil_sumber`.
- `resolve_shrink_yield(s, rcp, contract, settings, aturan=None, urutan=None)` — pemilih murni (tanpa I/O).

- [x] U1 MERAH→HIJAU: tabel kosong → susut/yield/sisa & `shrinkage_source` sama dengan sebelum paket (kontrak > resep >
  kebijakan; yield langkah > kontrak; sisa langkah > resep > kontrak) — dibandingkan dengan pemilih lama sebagai tabel kasus.
- [x] U2 MERAH: presedensi bawaan — SPK lewat API (mitra X, artikel greige A): hanya `tahap` 2 % → 2 %; + `artikel_tahap`
  3 % → 3 %; + `mitra_tahap` 4 % → 4 %; + kontrak umum 5 % → 5 %; + `mitra_artikel` 6 % → 6 %; + kontrak ber-artikel 7 % →
  7 %. Mitra lain → `artikel_tahap` 3 %. Sumber tertulis di langkah.
- [x] U3 MERAH: urutan diubah di PT (tabel di atas kontrak) → SPK baru PT itu memakai tabel; PT lain tetap kontrak.
- [x] U4 MERAH: bertanggal — SPK dibuat; versi baru berlaku besok tidak mengubah SPK; estimasi ulang beruntun sesudah
  terima langkah 1 tetap memakai potret.
- [x] U5 MERAH: rencana mundur rute dan pratinjau Wizard memakai aturan yang sama (estimasi SPK dari rencana ≥ target;
  pratinjau susut = tersimpan, juga dengan resep).
- [x] Implementasi → HIJAU; tetangga MK0, MPT2, MPT1. Commit `[G5-D] T2 …`.

### Task 3: Konversi berat ↔ panjang: "yard per kg" artikel opsional (O12-3)

**Files:** `backend/schemas.py` (`ProductTemplateCreate/Patch.yard_per_kg`), `backend/services/product_template_service.py`
(simpan), `backend/services/makloon_calc_service.py` (`kg_per_satuan`), `backend/services/makloon_order_service.py`
(produk estimasi membawa yard per kg artikel + mode), `backend/config_catalog_ops.py` (`makloon.konversi_berat_utama`),
uji.

**Interfaces:**
- Pengaturan `makloon.konversi_berat_utama` — `enum` `gsm_lebar` (bawaan, perilaku hari ini: GSM × lebar, yard per kg
  hanya bila GSM/lebar kosong) | `yard_per_kg` (yard per kg artikel didahulukan); `scopes=("global","entity")`,
  `bertanggal=False`.
- `estimate_output(..., konversi="gsm_lebar")`; produk boleh membawa `yard_per_kg` (dari artikelnya).

- [x] U1 MERAH: greige tanpa GSM/lebar, artikel yard per kg 6 → 100 kg benang susut 3 % → 582 yd (metode `yard_per_kg`).
- [x] U2 MERAH: GSM ada + yard per kg ada → bawaan GSM; mode `yard_per_kg` → yard per kg; PT lain tetap GSM.
- [x] U3: tanpa keduanya → tetap "tidak bisa dihitung" (bukan 1:1); simpan/ubah artikel menyimpan `yard_per_kg`.
- [x] Implementasi → HIJAU. Commit `[G5-D] T3 …`.

### Task 4: Hasil nyata N bulan (pembanding) + skor mitra per satuan (N10-07, N12-05)

**Files:** `backend/services/makloon_hasil_service.py` (`realisasi`, `pembanding`), `backend/services/makloon_service.py`
(skor per satuan), `backend/routers/makloon_hasil.py` (`GET /api/makloon-hasil/realisasi`), `backend/config_catalog_ops.py`
(`makloon.realisasi_jendela_bulan`), uji.

**Interfaces:**
- Pengaturan `makloon.realisasi_jendela_bulan` — `int` 1–36, bawaan 6, `scopes=("global","entity")`, `bertanggal=False`.
- Susut nyata satu langkah diterima = 1 − hasil ÷ (estimasi ÷ (1 − susut rencana)); dikelompokkan per (tahap, artikel
  hasil, mitra, satuan hasil); gabungan berbobot. Hanya metode `gsm`/`same_unit`/`yield_override`/`yard_per_kg`.
- `compute_makloon_scorecard`: `per_satuan[]` + `realized_yield` hanya bila satu pasangan satuan.

- [x] U1 MERAH: dua langkah Celup mitra X diterima (fixture) → susut nyata berbobot; langkah di luar jendela tidak ikut;
  satuan berbeda terpisah; daftar aturan menampilkan pembanding yang cocok.
- [x] U2 MERAH: skor mitra kg + yard → `realized_yield` kosong + dua baris `per_satuan`; satu satuan = angka lama.
- [x] U3 MERAH: jendela 1 bulan → langkah 3 bulan lalu tidak ikut.
- [x] Implementasi → HIJAU. Commit `[G5-D] T4 …`.

### Task 5: Perkiraan Hasil Jadi (stok · di mitra · PO, terpisah) + HPP bagi pemegang harga pokok

**Files:** `backend/services/makloon_perkiraan_service.py` (baru), `backend/services/product_route_service.py`
(`rantai_rute` dipecah dari `plan_makloon`), `backend/routers/makloon_hasil.py`, `backend/permissions_config.py`
(`G5D_DEFAULT_PAIRS`), `backend/access_modules.py` (sumber daya + label + menu), `backend/nominal_registry.py` (jenis +
jalur), `backend/tests_mem/test_PRT9_izin_bawaan.py` (blok tambahan), uji.

**Interfaces:**
- `async perkiraan_jadi(product_id, *, entity_id) -> {ready, reason, produk, rute, langkah[], sumber: {stok, di_mitra, po},
  total: {stok, di_mitra, po, semua}, satuan, hpp: {...}}` — baris: produk, tahap, qty, satuan, faktor ke jadi, estimasi
  jadi, dokumen/mitra/ETA; HPP per satuan jadi per baris + rata-rata tertimbang (redaktor menyamarkan).
- `async dari_bahan(product_id, *, entity_id, qty=None) -> {items: [{jadi, rute, faktor, estimasi}]}`.
- API `GET /api/makloon-perkiraan?product_id=`, `GET /api/makloon-perkiraan/dari-bahan?product_id=&qty=` — izin
  `makloon_estimate.view`.
- Izin `makloon_estimate.view` bawaan = peran yang hari ini memegang `makloon_order.view` (admin, manager, finance,
  sales, sales_admin, warehouse, warehouse_admin, md).

- [x] U1 MERAH: rute benang → greige → PFD → jadi (GSM 120 × 1,5, susut 3/2/4 %): stok benang 1.000 kg, stok greige
  500 yd, PO greige 300 yd terbuka, SPK berjalan → tiga bagian terpisah dengan faktor dan estimasi jadi (hitungan tangan).
- [x] U2 MERAH: HPP per satuan jadi terisi untuk pemegang `nominal.harga_pokok`; peran tanpa → "••••".
- [x] U3 MERAH: izin — Tanpa Acuan `makloon_estimate.view` → 200; tanpa → 403; Manajer Kosong → 403.
- [x] U4 MERAH: dari bahan greige A → jadi A (rute utamanya memakai greige A) dengan faktor yang sama.
- [x] U5: artikel tanpa rute utama → `ready: false` + alasan.
- [x] Implementasi → HIJAU; tetangga PRT9, G3C T6, MK0 T4. Commit `[G5-D] T5 …`.

### Task 6: Tanya KN memakai fungsi perkiraan yang sama

**Files:** `backend/services/ai_tools.py` (`list_records` `makloon_perkiraan`), `backend/data/ai/tools_kn_analitik_v1.json`
(enum `record_type`), uji.

- [x] U1 MERAH: `list_records(record_type="makloon_perkiraan", filters=[product])` = baris layanan perkiraan (qty, tanpa
  Rupiah); tanpa saringan produk → pesan jelas; tanpa izin `makloon_estimate.view` → ditolak.
- [x] Implementasi → HIJAU; tetangga `test_AGT1_kartu`. Commit `[G5-D] T6 …`.

### Task 7: Layar

**Files:** `frontend/src/features/purchasing/makloon/MakloonYieldRulesView.jsx` (baru), `MakloonEstimateView.jsx` (baru),
`makloonApi.js`, isian "Yard per kg" di form artikel, menu (`hubTabs.js`, `navMeta.js`, `navStructure.js`,
`AppViewRouter.jsx`, `appViewImports.js`), uji jest.

- [x] Aturan Hasil: daftar (cari · tahap · mitra · artikel · "tampilkan versi mendatang/riwayat"), kolom tahap · artikel ·
  mitra · susut · sisa · yield · berlaku sejak · hasil nyata N bulan; "+ Aturan" = FormModal (izin `makloon.configure`);
  batal versi mendatang (askConfirm + alasan).
- [x] Perkiraan: pilih artikel jadi (atau "dari bahan"), tiga bagian terpisah + total; HPP "Rp ••••" bila disamarkan.
- [x] Artikel: isian "Yard per kg (opsional)".
- [x] Jest + penjaga UI (`verify_ui_standard` tanpa baris baru, `verify_custom_modals`, `verify_page_tabs`,
  `verify_access_catalog_nav`). Commit `[G5-D] T7 …`.

### Task 8: Dokumen & laporan

- [x] `ENTITY_REGISTRY.md` (koleksi `makloon_yield_rules`, `steps[].hasil_sumber`, `product_templates.yard_per_kg`),
  `memory/PRD.md`, glosarium KN_32 (Aturan hasil, Perkiraan hasil jadi, Hasil nyata), `docs/KN_13_NAVIGATION_MAP.md`.
- [x] Uji terkait sekali lagi pada pohon akhir; laporan scratchpad `g5/d-report.md`. Commit `docs(G5-D): …`.

## Catatan pelaksanaan (30 Nov)

- Berkas uji dipecah per tugas (`test_G5D_T1…T5_*.py`) karena tiap modul uji mulai dari database kosong; pembantu bersama
  di `backend/tests_mem/g5d_bantu.py` (bukan berkas uji). T6 (Tanya KN) ada di berkas T5 karena memakai fixture yang sama.
- `pytest.mark.parametrize` tidak berjalan bersama penanda anyio di `tests_mem` → kasus validasi T1-U5 diulang dalam satu uji.
- Master Produk mewajibkan gramasi + lebar untuk greige/PFD/PFP/jadi woven (`domain_registry.validate_product`), jadi
  "yard per kg bila gramasi kosong" hanya untuk data lama; pemakaian nyata = pengaturan `makloon.konversi_berat_utama =
  yard_per_kg` bila MD memutuskan (O12-3). Validasi master tidak dilonggarkan (di luar wilayah; perlu keputusan MD).
- `makloon_estimate.view` bawaan ke tujuh peran pemegang `makloon_order.view` (+ Finance lewat K-FIN-01); tidak ada
  migrasi peran tersimpan (fitur baru, tidak ada yang hilang) → `JUMLAH_MIGRASI` PRT9 tetap.
- Penyelesai lama `resolve_shrink_yield` tetap ada sebagai pemilih murni; pratinjau Wizard kini memakai penyelesai yang
  sama (menutup kekhawatiran laporan G1-D) — termasuk resep bila Wizard mengirim `recipe_id`.
