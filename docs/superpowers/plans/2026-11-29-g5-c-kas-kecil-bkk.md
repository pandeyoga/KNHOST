# G5-C KK-1 Pengeluaran kas kecil + reimbursement → BK-1 Bukti Kas Keluar/Masuk (BKK/BKM) — Rencana Kerja

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** (1) Di tab **Kas Kecil** yang ada, dua bagian baru: **Pengeluaran** (belanja langsung dari kas kecil,
berkategori master LPJ, langsung terjurnal; di atas batas per lokasi → orang kedua) dan **Reimbursement** (klaim
karyawan tanpa uang muka → disetujui → hutang reimburse → dibayar Finance atau lewat slip gaji, dipilih per klaim).
(2) Dokumen **Bukti Kas Keluar/Masuk (BKK/BKM)** bernomor sendiri yang menunjuk 1…n transaksi kas (bawaan per
transaksi, Finance boleh menggabung), dicetak lewat registri PDF (naskah, TTD, tanda air per PT), dibuat/dibuka/dicetak
dari **Transaksi Kas**, dari **Rekonsiliasi Bank** (tambahan pemilik 1), dan dari rincian jurnal kas.

**Architecture:**
- Tiga layanan baru, masing-masing pemilik koleksinya: `services/petty_expense_service.py` (`petty_expenses`, `EXP-`),
  `services/reimbursement_service.py` (`reimbursement_claims`, `RMB-`), `services/cash_voucher_service.py`
  (`cash_vouchers`, `BKK-`/`BKM-`). Tiga router: `/api/kas-kecil/pengeluaran`, `/api/kas-kecil/reimbursement` (di bawah
  awalan idempotensi `/api/kas-kecil/` yang sudah ada), `/api/bukti-kas` (awalan baru).
- **Pengeluaran** = satu transaksi kas keluar satu kategori (belanja harian banyak nota = beberapa pengeluaran yang
  digabung ke satu BKK). Kas lewat pintu tunggal `cash_ledger.create_cash(ref_type="petty_expense",
  contra_account_code=<akun beban kategori PT>)` → jurnal kas tahan-gagal yang sudah ada (Dr beban / Cr kas kecil).
  Tidak ada jurnal baru di `gl_service`. Pola orang kedua = PKK (`cash_out_request_service`): potret saat diajukan,
  kas terbit saat disetujui atas nama pengaju.
- **Reimbursement**: pengakuan Dr beban per kategori / Cr hutang reimburse lewat fungsi jurnal baru
  `gl_service.post_reimbursement_claim` di pintu `post_durable` (P1, P3: sumber baru di `posting_registry.SOURCES`);
  bayar Finance = kas `create_cash(ref_type="reimbursement_claim", contra_account_code=<hutang reimburse PT>)`;
  lewat slip = masukan gaji `hr_pay_inputs.enqueue_input` ke komponen gaji PT yang akunnya hutang reimburse (jurnal
  gaji mendebit 2-1650 — tidak terbeban dua kali).
- **BKK/BKM** tidak menjurnal (dokumen pengelompok + cetak). Keunikan "satu kas = satu bukti aktif" lewat klaim
  bersyarat `cash_transactions.bukti_kas_id` (update tanpa upsert, di luar aturan INV-CASH-01). Jenis cetak
  `cash_voucher_out` / `cash_voucher_in` di `pdf_resolvers.DOC_REGISTRY`.
- Layar: bagian baru di `PettyCashView` (chip bagian yang sudah ada), bagian "Bukti kas" + tombol per baris di
  `CashManagementView`, tombol "Bukti kas" di baris tercocok `ReconLinesTable`, tombol cetak bukti kas di
  `JournalDetailModal`.

**Tech Stack:** FastAPI + Motor, pytest `backend/tests_mem` (mongomock, `-n 0`); React 18 + Jest/RTL.

**Spec (laporan audit sumber):** `docs/audit/permintaan-pemilik-2026-11-29/14_keuangan_rekon_aset_kas_gaji.md` §3
(3.1–3.4 keadaan, 3.5 gap 14-KK-01…06 & 14-BK-01/02, 3.6 peta dampak, 3.7 usulan KK-1/BK-1, 3.8 catatan jalur uang),
§5–§6.

**Keputusan pemilik** (`docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md` §O7, "semua usul disetujui" + tambahan 1):
- **O7-1** kategori sama dengan LPJ (`expense_categories`, akun per PT); tanpa menu baru — di tab Kas Kecil.
- **O7-2** batas per transaksi pengeluaran = angka sendiri per LOKASI (lingkup lokasi G3-B), bawaan Rp 1.000.000.
- **O7-3** BKK/BKM bawaan satu nomor per transaksi; Finance boleh menggabung; format di Penomoran Dokumen.
- **O7-4** tunai DAN bank, termasuk baris yang dicatat/dicocokkan di Rekonsiliasi Bank (+ tambahan pemilik 1).
- **O7-5** reimbursement dibayar Finance, lewat slip gaji, atau keduanya — dipilih per klaim.
- **O7-6** kasir showroom hanya membayar belanja kecil dari kas kecil (rekening jenis kas kecil saja).
- **O7-7** potong gaji kekurangan kas / PD lewat tenggat — MENUNGGU pemilik: **tidak dibangun**.
- Kas kecil ber-PPN (E6, 25 Nov): dibebankan penuh + ditandai (`ppn_termasuk` dicatat, tidak dikreditkan).
- O0-1 / M7 a (longgar): kontrol dua orang bawaan satu orang, izin putus sendiri & satu-satunya pemegang berlaku.

## Cek ulang di HEAD `4b17b80`

| Butir | Keadaan di HEAD | Status |
|---|---|---|
| 14-KK-01 kas kecil hanya ke 6-4000 | kas manual tetap 3 kategori kata kunci (`cashCategories.js`, `gl_service._cash_out_contra`) | berlaku → T2 (pintu baru berkategori master; kas manual tidak diubah) |
| 14-KK-02 reimbursement tanpa PD tidak ada | `create_settlement` wajib PD cair (`cash_advance_service.py:1106-1113`) | berlaku → T4/T5 |
| 14-KK-03 Setoran Modal keluar | ditutup G1-A (`cash_ledger.periksa_kategori_arah`) | tidak berlaku — bukti `test_G1A_T4_prive_modal.py` |
| 14-KK-04 vendor/PPN/lampiran per baris | LPJ tanpa vendor/PPN; lampiran di tingkat LPJ | sebagian → pengeluaran punya pihak, PPN termasuk (ditandai) & lampiran (T2); LPJ tidak diubah |
| 14-KK-05 potong gaji kekurangan kas / PD | O7-7 menunggu pemilik | ditahan (H4/keputusan) |
| 14-KK-06 belanja kecil showroom | pintu = Pengeluaran kas kecil dengan rekening kas kecil lokasi (T2); "Beli tunai" stok = paket showroom G7-B | sebagian |
| 14-BK-01 BKK/BKM bukan dokumen | `docPrint.js:216-258` cetak browser bernomor jurnal; registri tanpa kas | berlaku → T6/T8 |
| 14-BK-02 satu bukti banyak transaksi | tidak ada | berlaku → T6 |
| Inventaris `cash`/`pkk` tunda "BK-1 (G5-C)" | `doc_print_inventory.NOT_PRINTED` | diperbarui T6 |

## Global Constraints

- Wewenang hanya dari izin (`require_permission`/`has_permission`), tidak dari nama peran (`02` §3, Prinsip 1).
- Nilai aturan = pengaturan registry (`02` §2) dengan `permission=("settings","manage")`, `scopes=`, `bertanggal=`
  eksplisit (INV-CFG-KONV); bawaan = keputusan pemilik bila ada, selain itu paling tidak membatasi (`00` §4.1).
- Akun: beban = akun kategori `expense_categories` PT (O7-1, sama dengan LPJ); hutang reimburse = pemetaan
  `kas_bank.hutang_reimburse` (kunci LPJ yang sudah ada). Tidak ada akun baru ditebak (H4). Akun kategori kosong,
  nonaktif, header, atau akun kontrol → ditolak berpesan (P9, P10).
- Kontrak posting `02` §1: PERIKSA tanpa tulisan → NIAT berstatus → EFEK lewat `create_cash` / `post_durable` →
  SELESAI; ulang dengan id yang sama meneruskan, tidak menggandakan. Uji tiap aksi: periode tertutup, akun nonaktif,
  jurnal dipaksa gagal → ulang → satu dokumen, satu kas, satu jurnal.
- Isian uang baru terdaftar di `nominal_registry` (kelompok `kas_bank`, status `rencana`); jenis cetak baru di
  `CETAK` dan inventaris dokumen sejak lahir (G3-D).
- Tidak menyentuh: kas manual (`routers/cash.py`), inti `bank_line_booking_service.py`, `cash_count_service.py`, kartu
  pihak, makloon, `vendor_bill*`/`expense_*`, `deploy/`, `middleware/`, `.env`.

## Review Focus

- Pengeluaran ≤ batas: satu kas `petty_expense`, jurnal Dr akun kategori PT / Cr akun kas rekening kas kecil; > batas:
  tidak ada kas sebelum disetujui orang kedua; potret dibekukan.
- Reimbursement: jurnal pengakuan Dr beban / Cr hutang reimburse sekali; bayar Finance Dr hutang / Cr kas sekali; lewat
  slip: masukan gaji ke komponen berakun hutang reimburse — tidak ada beban ganda.
- BKK/BKM: satu kas hanya di satu bukti aktif (klaim bersyarat, dua klik / dua orang → satu bukti); bukti tidak
  menjurnal; dari baris mutasi tercocok membuat bukti untuk kas baris itu.
- Izin per aksi; peran kustom tanpa acuan berizin → 200, Manajer-kosong → 403; migrasi M44 memberi izin baru ke
  pemegang izin lama.

## Peta dampak

| Fitur / data | Status | Perubahan / uji |
|---|---|---|
| Kas manual (`routers/cash.py`) + PKK | tidak diubah | Pengeluaran kas kecil = pintu terpisah; kas manual tetap 3 kategori (14-KK-01 ditutup lewat pintu baru, bukan merombak kas manual) |
| Pembuat kas `cash_ledger` | ikut berubah (label) | `REF_LABEL` + `petty_expense`, `reimbursement_claim`; uji pesan kas ganda menyebut label (T2) |
| Transaksi Kas — anulir baris | ikut berubah (layar) | Kas turunan pengeluaran/reimbursement: "Anulir lewat Pengeluaran kas kecil / Reimbursement" (`REF_LABEL` layar), server menolak void langsung (aturan lama `ref_type` ≠ manual) — uji T2 |
| Dana tetap kas kecil (`petty_float_service`) | ikut berubah | Rincian isi ulang memberi label baris pengeluaran & reimburse dibayar; rumus `dana tetap − saldo − panjar` tetap: uji usulan naik sebesar pengeluaran (T2) |
| Anggaran (`budget_service`) | ikut berubah | Pengeluaran & reimbursement diperiksa terhadap anggaran akun dan kategori; realisasi kategori ikut menghitung pengeluaran & reimbursement (dulu hanya LPJ) — uji T2/T4 |
| Kategori pengeluaran (`expense_categories`) | cukup diverifikasi | Dipakai apa adanya per PT (`list_expense_categories(entity_id=…)`); kategori nonaktif ditolak |
| Kontrol dua orang (`kontrol_aksi`, tab Kontrol dua orang) | ikut berubah | Aksi baru `pengeluaran_kas_kecil` (batas per lokasi Rp 1.000.000) dan `reimbursement` (batas 0); izin `putus_sendiri.*` lahir otomatis (T1) |
| Pusat Persetujuan (`approval_backlog_service.QUEUES`, `approval_kinds`) | ikut berubah | Dua antrean + dua jenis; pintu approve/reject `guard_door`; penjaga INV-APPR-01 (T3/T4) |
| Posting Gagal | ikut berubah | Kas pengeluaran/bayar reimburse gagal jurnal → "Transaksi Kas" (yang ada); jurnal klaim gagal → sumber baru "Klaim reimbursement" (T4) |
| Laporan hutang reimburse (`reimburse_payables`) + bayar per baris | ikut berubah | Klaim disetujui jalur Finance ikut terhitung (karyawan, umur) — uji T4 |
| Penggajian (komponen & masukan) | ikut berubah | `hr_pay_inputs.SOURCE_TYPES` + `reimbursement`; masukan disahkan otomatis; jurnal gaji Dr 2-1650 (komponen berakun) — uji T5 |
| O7-7 potong gaji kekurangan kas / PD | ditahan | Tidak dibangun (menunggu pemilik) |
| Penomoran Dokumen (`doc_number_kinds`) | ikut berubah | Jenis `exp`, `rmb`, `bkk`, `bkm` (per PT; BKK/BKM bersisipan YYMM, ulang bulanan) — uji nomor (T2/T4/T6) |
| Registri PDF + naskah (N3) + inventaris dokumen (G3-D) | ikut berubah | `cash_voucher_out`/`cash_voucher_in`; `KIND_PRINT` bkk/bkm; `NOT_PRINTED` exp/rmb; `cash`/`pkk` diperbarui; `INVENTARIS_JENIS_DOKUMEN.md` dibangkitkan ulang (T6) |
| Visibilitas nominal (G3-C) | ikut berubah | `JALUR` tiga awalan baru, `JENIS`, `CETAK` dua jenis, `PAPAN_SETUJU` dua antrean (kelompok `kas_bank`, rencana) — uji penjaga T6/G3C |
| Rekonsiliasi Bank (`ReconLinesTable`) | ikut berubah (layar) | Tombol "Bukti kas" di baris tercocok; server `GET/POST /api/bukti-kas/mutasi/{line_id}` (T6/T8). Inti pencatatan mutasi tidak disentuh |
| Rincian jurnal (`JournalDetailModal`) | ikut berubah | Jurnal kas yang sudah punya bukti → cetak lewat registri; tanpa bukti → tombol lama tetap (T8) |
| Jejak Dokumen (IA-10) | belum | BKK/BKM ↔ kas belum menjadi simpul jejak (catatan lanjut; kas tetap simpul) |
| Showroom (G7-B) | catatan | Rekening kas kecil lokasi dipotret (`location_id`) di pengeluaran & bukti; batas per lokasi siap dipakai |
| Tutup buku (butir reimbursement belum dibayar) | belum | Ditempatkan audit di langkah 11 (satu kali menyentuh daftar periksa) |
| Meja Saya (antrean berizin) | belum | Persetujuan lewat Pusat Persetujuan (+ KPI beranda); antrean meja terpisah = catatan lanjut |
| Asisten (AG-T5) | tidak terdampak | Kartu kas manual tidak berubah |
| Arus kas | cukup diverifikasi | Klasifikasi dari jenis akun lawan (beban → operasi) |

## Pengaturan & izin baru

| Kunci / izin | Tipe · lingkup · bertanggal | Bawaan | Arti |
|---|---|---|---|
| `kontrol.pengeluaran_kas_kecil.min_orang` | enum 1·2 · global/PT · tidak | "1" | Pola `kontrol.*` |
| `kontrol.pengeluaran_kas_kecil.batas_nominal` | money · global/PT/**lokasi** · tidak | 1.000.000 | O7-2; "di atas" = lebih dari; lokasi = lokasi rekening kas kecil |
| `kontrol.reimbursement.min_orang` | enum 1·2 · global/PT · tidak | "1" | Pengaju ≠ penyetuju bila 2 |
| `kontrol.reimbursement.batas_nominal` | money · global/PT · tidak | 0 | 0 = tidak dipakai |
| `kas.pengeluaran_lampiran` | enum `tidak`·`di_atas_batas`·`selalu` · global/PT · tidak | `tidak` | §4.1 (belum ada keputusan; paling longgar) |
| `kas.reimbursement_lampiran` | enum `tidak`·`selalu` · global/PT · tidak | `tidak` | §4.1 |
| `kas.reimbursement_cara_bayar` | enum `keduanya`·`finance`·`slip_gaji` · global/PT · tidak | `keduanya` | O7-5 |
| `kas.batas_biaya_tanpa_tagihan` (G3-E1, ada) | — | 0 | Dipakai juga pengeluaran (F8, satu fungsi batas) |
| `petty_expense.view/create/approve/void` | izin · modul Kas Kecil | Admin, Manajer, Finance (+ migrasi dari `cash.view/create/approve/delete`) | |
| `reimbursement.view/create/approve/pay/void` | izin · modul Kas Kecil | Admin, Manajer, Finance semua; pemegang bawaan `cash_settlement.create` → view+create (+ migrasi dari `cash_settlement.*`) | |
| `cash_voucher.view/create/void` | izin · modul Kas, Bank & Kasus (tanpa menu sendiri) | Admin, Manajer, Finance (+ migrasi dari `cash.view/create/delete`) | |

---

### Task 1: Fondasi — izin, kontrol dua orang, pengaturan

**Files:** `backend/permissions_config.py`, `backend/access_modules.py`, `backend/services/custom_role_service.py`,
`backend/bootstrap.py`, `backend/kontrol_aksi.py`, `backend/config_catalog_kontrol.py`, `backend/config_catalog_finance.py`,
`backend/config_registry.py` (sub-judul), `backend/services/petty_expense_service.py` (baru: `batas_lokasi`,
`aturan_lampiran`), `backend/services/reimbursement_service.py` (baru: `aturan_lampiran`, `cara_bayar_boleh`),
`backend/tests_mem/test_G5C_T1_fondasi.py`, `test_KFT1_izin_pengaturan.py`, `test_PRT9_izin_bawaan.py`.

**Interfaces:** `petty_expense_service.batas_lokasi(entity_id, location_id) -> float`;
`aturan_lampiran(entity_id) -> str`; `reimbursement_service.cara_bayar_boleh(entity_id) -> list[str]`.

- [ ] Uji MERAH: kunci terdaftar dengan bawaan & lingkup (batas pengeluaran berlapis lokasi: nilai lokasi menang atas
  PT, PT lain tidak ikut); dua aksi kontrol muncul di `/settings/dual-control`; izin baru di DEFAULT_PERMISSIONS
  Admin/Manajer/Finance; izin `putus_sendiri.<aksi>` ada; migrasi memberi izin ke peran kustom pemegang izin lama
  (sekali, idempoten); `verify_config_text`/`verify_config_convention` 0 pelanggaran untuk kunci baru.
- [ ] Implementasi → HIJAU (+ KFT1/PRT9 disesuaikan, KFIN01 hijau).
- [ ] Commit `[G5-C] T1 …`.

### Task 2: Pengeluaran kas kecil — draf, lampiran, catat langsung, anulir

**Files:** `petty_expense_service.py`, `backend/routers/petty_expenses.py` (baru), `backend/server.py`,
`backend/doc_number_kinds.py` (`exp`), `services/doc_print_inventory.py` (`exp`), `services/cash_ledger.py`
(`REF_LABEL`), `services/petty_float_service.py` (label rincian), `services/budget_service.py` (realisasi kategori),
`backend/nominal_registry.py`, `docs/dokumen/INVENTARIS_JENIS_DOKUMEN.md`, `backend/tests_mem/test_G5C_T2_pengeluaran.py`.

**Interfaces:** `GET/POST /api/kas-kecil/pengeluaran`, `GET/PATCH /{id}`, `POST /{id}/lampiran` (multipart),
`GET|DELETE /{id}/lampiran/{att}`, `POST /{id}/catat`, `POST /{id}/batal`, `POST /{id}/anulir`, `GET /aturan?account_id=`.

- [ ] Uji MERAH: draf → catat ≤ batas → satu kas `petty_expense` + jurnal Dr akun kategori PT / Cr kas kecil, status
  `dicatat`, nomor `KODE/EXP-…`; dua kirim catat → satu kas; rekening bukan kas kecil / PT lain → 409; kategori
  nonaktif / akun kategori nonaktif / akun kontrol → 4xx tanpa kas; periode tertutup → 409 tanpa kas; jurnal dipaksa
  gagal → kas `failed` + dokumen `dicatat` → ulang Posting Gagal → satu jurnal; anggaran mode tolak → 400; F8 di atas
  batas → 409; lampiran `selalu` tanpa lampiran → 400; PPN termasuk ditandai, jurnal tetap penuh ke beban; anulir →
  jurnal balik, kas void, status `dianulir`; void kas langsung dari Transaksi Kas ditolak; dana tetap: usulan isi ulang
  naik sebesar pengeluaran + label rincian; peran tanpa acuan `petty_expense.create` → 200, Manajer-kosong → 403.
- [ ] Implementasi → HIJAU. Commit T2.

### Task 3: Pengeluaran di atas batas — orang kedua

**Files:** `petty_expense_service.py` (`setujui`, `tolak`, potret), router (`/approve`, `/reject`),
`services/approval_backlog_service.py`, `backend/approval_kinds.py`, `nominal_registry.PAPAN_SETUJU`,
`scripts/guardrails/verify_approval_queues.py`, `backend/tests_mem/test_G5C_T3_pengeluaran_orang_kedua.py`.

- [ ] Uji MERAH: > batas lokasi → `menunggu_persetujuan`, tanpa kas, potret {batas lokasi, sebab}; batas lokasi lain /
  PT lain tidak ikut; pengaju menyetujui sendiri (tanpa izin putus sendiri, ada pemegang lain) → 403; orang lain →
  kas atas nama pengaju + `disetujui_oleh`; satu-satunya pemegang izin → boleh, tercatat; batas diturunkan sesudah
  diajukan tidak menggeser potret; tolak (alasan ≥ 5) → `ditolak`; batal pengaju → `dibatalkan`; antrean Pusat
  Persetujuan menghitung; lampiran `di_atas_batas` wajib saat diajukan.
- [ ] Implementasi → HIJAU. Commit T3.

### Task 4: Reimbursement karyawan — klaim, persetujuan berjurnal, bayar Finance

**Files:** `reimbursement_service.py`, `backend/routers/reimbursements.py` (baru), `backend/server.py`,
`services/gl_service.py` (`post_reimbursement_claim`), `services/posting_registry.py` (sumber `reimbursement_claim`),
`services/cash_advance_service.py` (`reimburse_payables` + klaim), `services/budget_service.py`, `doc_number_kinds`
(`rmb`), inventaris, `approval_backlog_service`, `approval_kinds`, `nominal_registry`, `cash_ledger.REF_LABEL`,
`backend/tests_mem/test_G5C_T4_reimbursement.py`.

- [ ] Uji MERAH: draf berbaris kategori → ajukan → setujui → jurnal Dr beban per kategori / Cr hutang reimburse
  (pemetaan PT), hutang `open`; bayar Finance → kas `reimbursement_claim` Dr hutang / Cr kas, hutang `paid`, dua bayar
  → satu kas; periode tertutup / akun kategori nonaktif → 409 tanpa tulisan; jurnal dipaksa gagal → `gl_status`
  failed + Posting Gagal → ulang → satu jurnal, hutang open; pengaju menyetujui sendiri (min_orang 2) → 403; tolak /
  batal; anulir sebelum dibayar → jurnal balik; sesudah dibayar → 409; laporan hutang reimburse memuat klaim; peran
  tanpa acuan → 200, Manajer-kosong → 403; karyawan tanpa izin approve hanya melihat klaimnya sendiri.
- [ ] Implementasi → HIJAU. Commit T4.

### Task 5: Reimbursement lewat slip gaji

**Files:** `reimbursement_service.py` (`_komponen_gaji`, kirim masukan, status turunan, anulir), `services/hr_pay_inputs.py`
(`SOURCE_TYPES`), `backend/tests_mem/test_G5C_T5_reimbursement_gaji.py`.

- [ ] Uji MERAH: cara `slip_gaji` tanpa komponen PT berakun hutang reimburse → 409 berpesan; karyawan tanpa data HR →
  400; dengan komponen → disetujui = jurnal pengakuan + satu masukan gaji disahkan (kunci sumber per klaim, tidak
  ganda); jurnal gaji dari masukan itu Dr 2-1650 (bukan beban gaji); `kas.reimbursement_cara_bayar=finance` → slip
  ditolak; bayar Finance untuk klaim slip → 409; anulir sebelum masukan terpakai → masukan dibatalkan + jurnal balik.
- [ ] Implementasi → HIJAU. Commit T5.

### Task 6: BKK/BKM — dokumen bukti kas, gabung, cetak registri, dari mutasi

**Files:** `cash_voucher_service.py`, `backend/routers/cash_vouchers.py` (baru), `backend/server.py`, `backend/idempotency.py`,
`doc_number_kinds` (`bkk`, `bkm`), `services/pdf_resolvers.py` (`resolve_cash_voucher` + dua jenis), `nominal_registry`
(`CETAK`, `JALUR`, `JENIS`), `services/doc_print_inventory.py`, `docs/dokumen/INVENTARIS_JENIS_DOKUMEN.md`,
`backend/tests_mem/test_G5C_T6_bukti_kas.py`.

**Interfaces:** `GET/POST /api/bukti-kas`, `GET /api/bukti-kas/{id}`, `GET /api/bukti-kas/kas/{cash_id}`,
`GET /api/bukti-kas/calon?account_id&direction&dari&sampai`, `POST /api/bukti-kas/{id}/batal`,
`GET|POST /api/bukti-kas/mutasi/{line_id}`.

- [ ] Uji MERAH: satu kas → BKK `KODE/BKK-YYMM-0001` (arah keluar) / BKM (masuk); dua klik → satu bukti; gabung tiga
  kas rekening & arah sama → satu bukti bertotal Σ; beda rekening / arah / PT / kas batal / kas sudah berbukti → 409;
  batal (alasan) → kas bebas lagi, bukti baru bernomor berikutnya; bukti tidak menulis jurnal; cetak
  `/api/pdf/render?doc_type=cash_voucher_out` → judul, nomor, baris, terbilang; izin cetak = `document.print` +
  `cash_voucher.view`; baris mutasi tercocok (catat biaya bank / cocokkan) → bukti untuk kas baris itu, kedua kali →
  bukti yang sama; baris belum cocok → 409; kas di bukti dianulir → rincian bukti menandai; penjaga inventaris & nominal
  hijau.
- [ ] Implementasi → HIJAU. Commit T6.

### Task 7: Layar Kas Kecil — Pengeluaran & Reimbursement

**Files:** `frontend/src/features/pettycash/PettyCashView.jsx`, `PengeluaranKasKecilView.jsx` (baru),
`ReimbursementView.jsx` (baru), `kasKecilDokumenParts.jsx` (baru), `frontend/src/features/pettycash/__tests__/g5cKasKecil.test.js`.

- [ ] Uji MERAH (jest): chip Pengeluaran/Reimbursement tampil menurut izin; daftar memuat dari server; form kirim
  kategori + rekening + kunci idempotensi; > batas → tombol "Ajukan"; rincian: Setujui/Tolak menurut izin, Anulir
  beralasan, Bayar (reimbursement Finance), bukti kas.
- [ ] Implementasi → HIJAU; `verify_ui_standard`, `verify_entity_label`, `verify_custom_modals` tanpa baris baru.
  Commit T7.

### Task 8: Layar Bukti kas — Transaksi Kas, Rekonsiliasi, rincian jurnal

**Files:** `frontend/src/features/finance/buktikas/BuktiKasModal.jsx`, `BuktiKasView.jsx`, `buktiKasApi.js` (baru),
`frontend/src/features/purchasing/CashManagementView.jsx`, `frontend/src/features/finance/bank/ReconLinesTable.jsx`,
`frontend/src/features/finance/JournalDetailModal.jsx`, `frontend/src/features/finance/buktikas/__tests__/g5cBuktiKas.test.js`.

- [ ] Uji MERAH (jest): Transaksi Kas punya bagian "Bukti kas" (daftar, gabung, cetak) dan tombol per baris; baris
  rekonsiliasi tercocok punya "Bukti kas" (buat/buka/cetak); rincian jurnal kas berbukti mencetak lewat registri.
- [ ] Implementasi → HIJAU; penjaga layar tanpa baris baru. Commit T8.

### Task 9: Dokumen ikut berubah

**Files:** `ENTITY_REGISTRY.md`, `memory/PRD.md`, `docs/KN_32_GLOSARIUM_BAHASA_ANTARMUKA.md` (istilah BKK/BKM,
reimbursement), rencana ini (centang).

- [ ] Catat koleksi & field baru; fitur di PRD; istilah. Commit T9.
