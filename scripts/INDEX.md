# 🛠️ INDEX ALAT / GUARDRAIL — Kain Nusantara

> Dibuat **2026-07-26** pada sesi *efisiensi guardrail*.
> Tujuan berkas ini: **setiap skrip harus bisa menjawab satu pertanyaan** —
> *“kalau pemeriksaan ini hilang, apakah UANG, DATA, KEAMANAN, atau ALUR PRODUK
> bisa rusak tanpa ada yang tahu?”* Kalau tidak bisa, skrip itu tidak layak jadi gate.

---

## 1. Perintah yang perlu diingat (hanya 3)

| Kebutuhan | Perintah | Waktu |
|---|---|---|
| Iterasi cepat (statik saja — tanpa DB/backend/seed) | `bash scripts/gate.sh --quick` | **~1 s** |
| Verifikasi penuh sebelum klaim selesai | `bash scripts/gate.sh` | **~16 s** |
| Verifikasi penuh + POC fase kunci (G-0, F-1, D) | `bash scripts/gate.sh --full` | ~60 s |

Hasil selalu ditulis ke `memory/GATE_RECEIPT.md`. **Klaim “selesai” tanpa receipt hijau = void.**

---

## 2. Anggaran waktu gate (terukur, bukan perkiraan)

| Gate | Waktu | Nilai | Kalau dihapus? |
|---|---:|---|---|
| `verify_data_integrity` (183 invarian) | 1 s | **TERTINGGI** | stok/GL/nomor dokumen bisa salah tanpa jejak |
| `seed_realistic` | 4 s | perlu | baseline invarian hilang |
| `guardrails/verify_auth_coverage` | 0 s | tinggi | endpoint tanpa auth lolos |
| `guardrails/verify_cross_entity` | 1 s | tinggi | IDOR lintas-PT (data PT lain terbaca) |
| `guardrails/verify_nonfinancial_sweep` | 1 s | tinggi | IDOR non-finansial |
| `guardrails/verify_concurrency` | 1 s | tinggi | race/TOCTOU jalur uang |
| `guardrails/verify_state_machine` | 1 s | tinggi | cancel tak melepas stok, task “hidup lagi” |
| `audit_endpoint_sweep` (338 GET, paralel) | 2 s | sedang | 5xx diam-diam di endpoint jarang dipakai |
| `health_check` | 2 s | sedang | endpoint kritis kosong tak terdeteksi |
| `gate_residue` (**INV-GATE-01**) | 1 s | tinggi | gate sendiri merusak data demo (pernah terjadi) |
| `validate_compliance` | 1 s | sedang | koleksi tak terdaftar, import mati, /api hilang |
| `check_nav_map` | 0 s | sedang | menu mati / role tak bisa akses landing |
| `guardrails/verify_numeric_bounds` | 0 s | sedang | qty/harga di luar batas |
| `guardrails/verify_modal_dismiss` | 0 s | rendah | modal tak menutup otomatis |
| `guardrails/verify_error_notice` (**INV-UI-03**) | 0 s | **tinggi** | penolakan backend HILANG dari layar (tombol terasa mati) — bug KN-G9-ERR-SILENT |

**Sebelum → sesudah sesi efisiensi:** total **34 s → 16 s**; `audit_endpoint_sweep`
**24.5 s → 2.4 s** (RSS 122 MB → 41 MB); warning `validate_compliance` **19 → 0**.

---

## 3. Apa yang diperbaiki 2026-07-26 (dan buktinya)

| # | Masalah | Bukti | Perbaikan |
|---|---|---|---|
| 1 | **Guardrail-nya sendiri bug** — `check_imports` memakai `imp_line.split(' as ')[-1]` tanpa membuang komentar, jadi alias = `"_dr  # Fase A · R7 …"` → selalu “unused” | 3 warning hantu di `admin.py`, `inbound_receiving.py`, `inventory.py`, padahal `_dr` dipakai 2× | Ganti ke **AST**. Hasil: hantu hilang, lalu ketemu **39 import mati NYATA** (divalidasi silang `ruff --select F401` = 39) → dibersihkan |
| 2 | **Check duplikat** — `check_monster_files()` = fotokopi `check_file_sizes()` (limit, glob, ambang sama) | 10 dari 19 warning adalah fakta yang sama dilaporkan 2× | `check_monster_files` **dihapus**; deteksi monster jadi tingkat FAIL di `_judge_size()` |
| 3 | **Batas panjang file mengunci desain** — `> limit` = FAIL keras; `PurchaseReturns.jsx` 498/500 ⇒ tambah 3 baris = gate MERAH | 6 warning “mendekati batas” + paksaan split artifisial | 2 tingkat: **WARN di limit, FAIL di limit × 2** |
| 4 | **Invarian nav memaksa palsukan RBAC** — “admin lihat semua” mutlak; `SESSION_HANDOFF §5` menyuruh *“longgarkan `roles` item yang sudah ada”* agar hijau | Menambah menu khusus 1 role selalu MERAH | Opt-out eksplisit **`adminExempt: true`** di `navStructure.js`; gate lulus **dan melaporkannya**. Bukti-merah: tanpa flag → MERAH, dengan flag → HIJAU |
| 5 | **`check_entity_registry_sync` tak pernah membaca `ENTITY_REGISTRY.md`** — pesannya bilang begitu, tapi datanya allowlist hardcode 79 entri ⇒ 2 sumber kebenaran, drift dijamin | 4 koleksi sudah dipakai kode tapi tetap dilaporkan merah | Kini **membaca `ENTITY_REGISTRY.md` langsung** (203 nama) + tokenize anti-komentar. Bukti-merah: koleksi palsu tetap terdeteksi |
| 6 | **Gate MERUSAK data demo tiap dijalankan** (nol `finally`/cleanup di 4 guardrail runtime) | Terukur dari seed bersih, 1× gate: `SO-0006` `reserved`→`cancelled` · 2 balance bergeser (songket reserved 20→10, lurik 40→0) · `inventory_movements` 38→40 · `audit_logs` 6→16 · `vendor_bills` +1 · `ar_receipts` +1 | **`DbSnapshot` + `run_with_restore`** di 6 gate runtime; dibuktikan **nol residu** pada 3 putaran (jumlah **dan** nilai) |
| 7 | **Tak ada yang menjaga penjaganya** | 183 invarian semuanya memeriksa konsistensi internal, tak satu pun bertanya “apakah gate merusak data?” | Gate baru **`INV-GATE-01`** (`scripts/gate_residue.py`). Langsung membuktikan diri: menemukan residu `vendor_bills`/`ar_receipts` yang belum ketemu manual |
| 8 | **Ledger mutasi stok tak terjaga** | Kebocoran no.6 lolos karena semua invarian stok memeriksa `inventory_balances` | Lapisan baru **`INV-MOV-01..04`** (179 → **183** invarian) |
| 9 | Gate selalu jalan penuh walau hanya mengedit dokumen | 34 s untuk perubahan 1 baris teks | Gate **bertingkat** `--quick` / default / `--full` |
| 10 | 151 skrip uji (62 ribu baris) tanpa daftar isi | agen baru tak tahu skrip mana relevan | **`tests/INDEX.md`** (dikelompokkan per fase) |

### Yang SENGAJA TIDAK dilakukan (kejujuran teknik)
- **Invarian `Σ inventory_movements == on_hand_qty` DIUJI dan DITOLAK.** Pada seed
  bersih **14 dari 22** pasangan (produk, gudang) tidak rekonsiliasi, bahkan ada
  balance dengan **nol** mutasi (`prod_ulos_batak/wh_jakarta` on_hand 95).
  Ledger mutasi di repo ini **ilustratif, bukan otoritatif**. Menambahkannya =
  gate palsu yang selalu merah. Karena itu dipasang invarian lain yang benar
  (`INV-MOV-01..04`) dan tetap menangkap kebocoran nyata.
- **Tidak memangkas gate keamanan/uang.** Berbeda dari repo lain yang gate-nya
  >20 menit, gate di sini 34 s — memangkas `verify_data_integrity` (1 s untuk 183
  invarian) akan membuang nilai, bukan menghemat.

---

## 4. Daftar skrip

### 4.1 Dipakai `gate.sh` (14 gate)

| Skrip | Baris | Invarian | Fungsi |
|---|---:|---|---|
| `gate.sh` | ~200 | — | Orkestrator; menulis `memory/GATE_RECEIPT.md`. Tingkat `--quick`/default/`--full` |
| `verify_data_integrity.py` | ~2.560 | 183 invarian | Rekonsiliasi koleksi, konservasi stok, GL balance, nomor seri, ledger mutasi, alert, lot, UoM, makloon, sourcing, receiving |
| `gate_residue.py` | ~210 | **INV-GATE-01** | Membuktikan gate tidak mengubah data (sidik jari sebelum/sesudah). **2026-08-21:** daftar pantauan +11 koleksi (`internal_requests` · kas · jurnal · pinjaman & aset antar-PT · eliminasi · PR · `system_settings` · `store_credit_ledger` · `approval_matrix_log` · `credit_overrides`) **dan** pemeriksaan **tautan menggantung** (INV-REF-04) yang TIDAK pernah diabaikan `--ignore-trails` |
| `guardrails/verify_ref_unlink.py` | ~330 | **INV-REF-04** | **BARU 2026-08-21** — penghapus dokumen WAJIB menyapu tautan baliknya. `link()` menulis dua arah, jadi `delete_*` pada 34 koleksi ber-`refs` tanpa `unlink_all()` meninggalkan dokumen hidup yang menunjuk **404**. Statik lewat `ast` (resolusi konstanta lintas-modul `db[cs.COLL]`); `--self-test` 8 kasus dua arah. Bukti-merah pada kode sebelum perbaikan: **5 pelanggaran produksi** |
| `ukur_residu_poc.py` | ~100 | — (alat diagnosis) | **BARU 2026-08-21** — jalankan tiap POC `gate.sh` satu per satu dan hitung SELISIH SELURUH koleksi. Dibuat karena `gate_residue --check` benar tetapi hanya bisa berkata "blok POC meninggalkan residu" tanpa menunjuk POC MANA; menebak dari nama koleksi memakan waktu dan sering salah. Hasil pertama: **14 dari 33 POC** meninggalkan residu |
| `validate_compliance.py` | ~700 | — | 14 check: ukuran file, console.log, endpoint duplikat, koleksi terlarang, sinkron ENTITY_REGISTRY, docs wajib, prefix `/api`, env, naming, tech-debt, import (AST) |
| `check_nav_map.py` | ~320 | — | Navigasi vs SSOT: integritas config, tab, matriks role (+`adminExempt`), kedalaman IA |
| `audit_endpoint_sweep.py` | ~185 | — | Semua 338 GET `/api` → cari 5xx (paralel ×12) |
| `health_check.py` | ~175 | — | Endpoint kritis berisi data |
| `guardrails/verify_auth_coverage.py` | ~250 | INV-AUTH-01 | Setiap endpoint punya penjaga auth. **2026-08-15:** mengenal `require_any_permission` + pencocokan batas kata (dulu menuduh palsu `GET /sales-return-policies/{id}`) + `--self-test` 8 kasus |
| `guardrails/verify_home_kpi.py` | ~265 | **INV-HOME-01** | **BARU 2026-08-15** — KPI beranda WAJIB = kenyataan. Menutup `KN-F3-KPI-LIES`: KPI "Persetujuan Menunggu" selalu 0 (menghitung `approval_requests` yang nol pemanggil) padahal 17 dokumen menunggu. 6 invarian: KPI==rincian · ==hitung-ulang mandiri dari MongoDB · anti "angka mati" · anti layar hantu · koleksi antrean harus ADA (kelas `amendments` vs `doc_amendments`) · antrean baru wajib punya opini kedua. `--self-test` bukti-merah |
| `audit_sales_roles_ux.py` | ~800 | — | **AUDIT PERAN** (G2-C2: SEMUA 13 peran bawaan matriks + admin kontrol; akun seed atau SEMENTARA; `--sintetis --seed N` = peran kustom sintetis, hanya data acuan dev): menu yang TERLIHAT (dihitung dari `/auth/me` + `/api/roles`, tiruan layar) vs data yang BOLEH DIBACA. `layar mati` & `panel mati` = MERAH (impor ≤ 2 tingkat), impor lebih dalam = indikasi; path berparameter diketuk dengan id contoh; `izin yatim` = indikasi. Pembebasan = DATA per izin pagar (`sapuan_peran_pagar.py`); `--periksa-pagar` (baris basi), `--ekspor-peta` (peta endpoint→izin untuk jest), `--statik`, `--self-test` 18 kasus; `run_with_restore` (nol residu). Logika murni: `sapuan_peran_lib.py` |
| `guardrails/verify_cross_entity.py` | ~165 | INV-ENTITY-01 | IDOR lintas-PT (finansial) |
| `guardrails/verify_nonfinancial_sweep.py` | ~260 | INV-ENTITY-01+ | IDOR lintas-PT (non-finansial) |
| `guardrails/verify_concurrency.py` | ~175 | INV-CONC-01 | Race/TOCTOU pada jalur uang |
| `guardrails/verify_state_machine.py` | ~210 | INV-STATE-01 | Transisi SO/PO/WMS task |
| `guardrails/verify_numeric_bounds.py` | ~320 | INV-NUM-01 | Batas numerik qty/harga |
| `guardrails/verify_modal_dismiss.py` | ~100 | INV-UI-01 | Modal menutup otomatis setelah sukses |
| `guardrails/verify_blocking_dialogs.py` | ~250 | INV-UI-06 | `alert`/`confirm`/`prompt` bawaan peramban dilarang + `<ConfirmHost/>` wajib ter-mount (self-test 17 kasus, termasuk anti tuduh-palsu) |
| `guardrails/verify_error_notice.py` | ~180 | **INV-UI-03** | `<ErrorNotice>` wajib prop `message`; modal penulis API wajib punya bilah error sendiri |
| `guardrails/verify_posting_coverage.py` | ~345 | **INV-POST-01** | **BARU (PK-18)** — jurnal dokumen lewat pintu tahan-gagal `gl_service.post_durable` dan jenisnya terdaftar di `services/posting_registry.py` (panel Posting Gagal). Statik (`ast`): fungsi `post_*`/`reverse_*` tanpa jenis, pemanggilan telanjang, `_insert_entry` dari luar `gl_service`, koleksi/`retry` registri. Ratchet ber-pemilik `baselines/posting_coverage.json`; `--self-test` 13 kasus dua arah; `--lapor` |
| `guardrails/verify_cash_single_door.py` | ~240 | **INV-CASH-01** | **BARU (PK-20)** — kas hanya lahir dari `services/cash_ledger.create_cash`. Statik (`ast`): sisipan/upsert `cash_transactions` di luar pembuat, pintu jurnal kas lama `post_cash_transaction`, `post_cash_durable` di luar pembuat/registri, salinan `_next_cash_number`. Garis dasar opsional `baselines/cash_single_door.json` (hanya serah-terima (a)); `--self-test` 15 kasus dua arah; `--lapor` |
| `guardrails/_common.py` | ~190 | — | `Guard`, **`DbSnapshot`**, **`run_with_restore`** |

### 4.2 Alat ad-hoc (TIDAK di gate — jalankan bila perlu)

| Skrip | Kapan dipakai |
|---|---|
| `audit_config_wiring.py` | Audit Pusat Pengaturan: setiap setting benar-benar dibaca kode & punya UI (OK/HIDDEN/ORPHAN_UI/DEAD) |
| `verify_contract.py` · `verify_api_contract.py` | Cek kontrak koleksi kanonik & bentuk API saat curiga ada drift |
| `ui_smoke.py` · `ux_audit.py` | Smoke UI & audit UX berbasis Playwright | **Sejak P5 `ux_audit.py` = GATE** (`--strict`) dan punya `--self-test` 16 kasus dua arah; aturan E1/E2 sadar-rujukan (menelusuri komponen anak) supaya tidak menuduh komponen penampil.
| `audit_collection_drift.py` · `find_dead_services.py` | Cari koleksi/service yatim |
| `poc_hrd.py` · `poc_hrd_h1.py` · `poc_document_platform.py` · `poc_sales_revamp.py` | POC modul (arsip bukti fase) |
| `migrasi_pk31_eliminasi_per_periode.py` | **PK-31** — entri eliminasi antar-PT LAMA (satu per pasangan, tanpa `period_key`) → entri per bulan dari data bertanggal. Bawaan baca-saja: per pasangan entri lama, bulan pengganti, dan selisih dampak laba-rugi per tahun (wajib dilihat pemilik); `--apply` menghapus entri lama + `sync_period` (aman diulang). Data nyata = H3 |
| `pk29_trueup_persediaan.py` | **PK-29** — rekonsiliasi persediaan per PT (angka = layar) + daftar true-up lama yang terbit sesudah PT bertransaksi (kandidat menutupi selisih operasional; tidak dibalik). Bawaan baca-saja; `--apply --pt <id> --alasan "…"` true-up satu PT lewat `post_inventory_opening_balance(entity_ids=[PT])` sesudah periksa periode (PT bertransaksi butuh `--abaikan-aturan-saldo-awal`). Data nyata = H3 |
| `migrasi_pyt1_proses_gaji.py` | **PY-T1** — proses gaji LAMA tanpa jenis proses / kunci reguler hidup. Bawaan baca-saja: proses tanpa `run_type`, yang akan diberi `active_key`, PT+periode berproses reguler hidup KEMBAR (H6, tidak diberi kunci), jumlah slip tanpa komponen (tidak diubah); `--apply` mengisi `run_type="regular"`, `seq`, `active_key` (aman diulang). Data nyata = H3 |
| `migrate_hr_compensation_py_t2.py` | **PY-T2** — karyawan tanpa riwayat kompensasi/penugasan PT. Bawaan baca-saja: jumlah karyawan tanpa riwayat per PT, Σ gaji pokok + tunjangan master = Σ nilai baris yang akan dibuat ("SAMA"/"BEDA"), daftar karyawan bertanggal masuk kosong (memakai tanggal dibuat); `--apply` membuat baris pertama `approved` `source: "migrasi"` berlaku sejak tanggal masuk + pratinjau gaji bulan berjalan per PT sebelum = sesudah (aman diulang). Data nyata = H3 |
| `migrasi_pyt3_aturan_gaji.py` | **PY-T3** — data lama untuk aturan hitung gaji per PT. Bawaan baca-saja: komponen bawaan GAJI_POKOK/TUNJANGAN yang belum bertanda Diprorata, potongan absensi bawaan yang belum ada, daftar libur lama tersembunyi `system_settings.hr.overtime.holidays` (tidak dibaca lagi; isi ulang di Kalender Libur), komponen buatan pengguna bertanda Dasar BPJS/lembur, dampak K-39 tiga periode terakhir per PT (menit lembur absensi tanpa pengajuan + nilai), slip draf karyawan yang masuk sesudah periode; `--apply` hanya menandai Diprorata (aman diulang; `--tanpa-dampak` cepat). Data nyata = H3 |
| `lapor_pesanan_terjebak.py` | **PP-28** — pesanan lama yang berhenti di keadaan yang dulu tidak punya jalan keluar: draf dari "Lepas reservasi" (berapa kain yang masih dikuncinya, berapa uang yang sudah masuk), sudah di gudang tanpa tugas ambil, dan persetujuan yang menggantung; masing-masing dengan tombol penyelesaiannya. Hanya membaca (`--pt`, `--csv`). Pada data nyata = keputusan pemilik |
| `lapor_pesanan_akan_tertahan.py` | **C5** — sebelum versi "syarat bayar di semua jalur" dipasang: pesanan berjalan yang akan tertahan, beserta sebab, lama telat, dan posisinya (sudah di gudang atau belum), supaya Finance menagih atau menyiapkan izinnya. PP-28 — tiga bagian terpisah: dibayar giro belum cair, menunggak atau belum bayar, dan yang akan ikut tertahan bila sakelar tagihan bergiro dinyalakan. Selalu baca-saja: tulisan ditolak skripnya. `--pt`, `--semua`, `--csv`. Data nyata = keputusan pemilik. |
| `crt3_beda_gerbang_kredit.py` | **CR-T3** — daftar pelanggan yang hasil gerbang kreditnya BERBEDA antara aturan lama (piutang lintas PT, plafon PT pemilik data, tanpa titipan/giro — salinan beku) dan mesin baru `credit_gate.evaluate` (per PT pesanan, eksposur K-31), untuk pesanan baru bernilai 0. Selalu baca-saja (saldo dihitung dari dokumen tanpa menulis `customer_balances`); `--entity`, `--json`. Data nyata = H3 |
| `migrasi_pk27_biaya_roll_scrap.py` | **PK-27** — roll scrap retur LAMA (`damaged`, jurnal hapus-buku belum dibalik) yang masih bernilai. Bawaan baca-saja: nomor roll, PT, nilai; `--apply` menyimpan biaya ke `writeoff_unit_cost`/`writeoff_base_unit_cost`, menolkan biaya roll, dan mencatat riwayat biaya `scrap_writeoff` (aman diulang). Data nyata = H3 |
| `migrasi_pk32_nota_debit_menunggu.py` | **PK-32** — nota debit amandemen LAMA yang berhenti di `awaiting_billing_rule` (tanpa jurnal, tanpa tagihan). Bawaan baca-saja: nomor nota, pesanan, PT, `open_amount`; `--apply` menagihkannya lewat `credit_note_service.bill_legacy_debit_note` (baris `sales_orders.extra_billing_lines[]`, jurnal `amendment_debit_note` untuk bagian yang sudah terkirim, status `posted`; aman diulang). Data nyata = H3 |
| `migrate_penalty_customer_layer.py` | **CR-T4** — nilai lapisan PELANGGAN lima kunci denda (`payment.penalty_mode`/`_base`/`_cap_pct`, `ar.denda_rate_pct_per_month`, `ar.grace_days`) yang dulu diisi lewat kartu pelanggan › Aturan khusus (KF-T5) → `customer_credit_profiles.penalty_rule` (pelanggan, PT = `customers.entity_id`) bermode `khusus` (unsur profil yang sudah terisi tidak ditimpa), lalu lapisan dikosongkan (`clear_layer`, nisan). Mode `off` per pelanggan → `bebas` hanya dengan `--bebas-sampai TTTT-BB-HH` (tanpa tanggal: dilaporkan "menunggu", tidak disentuh); `draft`/`auto` per pelanggan → dilepas (ikut PT). Bawaan `--dry-run` baca-saja; `--apply`; aman diulang. Data nyata = H3 |
| `pelanggan_rapikan.py` | **PLG-T13** — rapikan data pelanggan (toko) lama untuk aturan "pelanggan = toko jelas". Bawaan `--cek` baca-saja; `--terapkan` menulis, idempoten (putaran kedua 0 diubah); `--langkah a,b` (atribusi, riwayat, gabung_beku, aktivitas, kunci, segmen, pembuat, usang, laporan); `--json <berkas>`. Laporan saja: calon kembar (nama/HP/NPWP), toko tanpa pemegang, nama tidak sah, pesanan lintas PT 90 hari (KP-5). **`--terapkan` pada data nyata = H3, hanya pemilik** |
| `migrate_tax_invoice_status.py` | **TX-T2** — faktur pajak keluaran LAMA ke kosakata baru: isi `doc_kind: faktur` + `trigger: pesanan`, faktur ber-`replaced_by_id` berstatus `normal`/`pengganti` → `diganti` (+ `status_before_replaced`, kunci aktif dicabut). Faktur antar-PT tidak disentuh. `--dry-run` laporan saja; `--undo` mengembalikan persis yang dicatat (`tx_t2_migrasi`); aman diulang. Data nyata = H3 |
| `komisi/banding_mesin_komisi.py` | **Komisi per artikel (tinjauan akhir, 23 Nov 2026)** — bukti anti-tujuan 1: `hitung` menjalankan `compute_commission` dari satu pohon kode backend (`--backend`, mis. worktree lama) untuk semua PT × sales daftar PT × 12 bulan terakhir (+ triwulan & tahun) → JSON lines; `banding lama.jsonl baru.jsonl` keluar 1 bila ada beda `total_incentive`/`projection_full`. Hanya membaca. Urutan pakai di laporan hasil `docs/superpowers/plans/2026-11-23-komisi-per-artikel-hasil.md` (pemeriksaan sebelum rilis) |
| `komisi/prarilis_tarif.js` | **Komisi per artikel — sebelum rilis** (`mongosh <db> scripts/komisi/prarilis_tarif.js`, hanya membaca): calon kembar indeks unik `uq_incentive_rate_key` (kunci yang akan diisi isi awal), tarif berisian bukan angka / di luar batas / status atau pilihan tak dikenal, jumlah pesanan yang akan dipotret isi awal dan baris berkategori kosong |
| `vendor_biaya/usulan_jenis_vendor.py` · `vendor_biaya/cek_vendor_nonproduk_vps.js` | **G5-B (F10)** — daftar usulan pemasok lama yang sebenarnya vendor biaya (non-produk): tanda produk (PO, GRN, barang pemasok, kontrak, tagihan ber-PO), tanda biaya (tagihan kampanye, kata kunci), sisa hutang, penahan ubah jenis; usulan `non_produk`/`periksa`/`tetap_produk`; `--csv` untuk diperiksa pemilik. Hanya membaca (JS: mongosh baca saja). Data nyata = H3 |
| `vendor_biaya/terapkan_jenis_vendor.py` | **G5-B (F10)** — terapkan CSV usulan yang DIPERIKSA pemilik (`jenis_baru = non_produk`): bawaan uji-kering; `--apply --alasan` menulis `vendor_kind`, `entity_id="all"`, jejak audit; menolak baris berpenahan (sama dengan layar ubah jenis); tagihan/kas/jurnal tidak disentuh. Data nyata = H3 (cadangan dulu) |
| `blueprint/bandingkan_pelanggaran_gate.py` | **Kebijakan uji hemat (15 Nov 2026)** — bandingkan dua log gate per PELANGGARAN (baris `✗`), bukan per status; uji-diri dikecualikan, nomor baris & angka dinormalkan. Keluar 1 bila ada pelanggaran baru. Garis dasar: `docs/blueprint/garis-dasar-gate/2026-11-15_gate_ci.log` (`docs/blueprint/03_LINGKUNGAN_UJI.md` §6) |
| `blueprint/peta_cakupan_audit.py` | Peta cakupan audit: berkas backend/frontend yang belum disebut dokumen audit/spesifikasi blueprint dan tidak diubah sejak basis blueprint (`docs/blueprint/EVALUASI_EKSEKUSI_2026-11-15.md` §6). Hanya membaca repo |
| `review/periksa_selesai.py` | **Definisi selesai review & audit domain (15 Nov 2026)** — `daftar <batch>`, `review <batch>` (B0–B8: bagian wajib per butir, ≥30 baris kode dibaca, pintu lain, uji + hasil, ≥2 upaya membantah, putusan cocok tracker), `audit <folder>` (47 skenario & 30 form wajib dari `docs/reviews/PERINTAH_AUDIT_DOMAIN_2026-11-15.md` §8, inventaris ≥ jumlah komponen pilihan per form), `progres` (menulis `docs/reviews/PROGRES_REVIEW.md` dari berkas hasil — bukan klaim), `--uji-diri` |
| `seed_ar_due_soon_demo.py` · `seed_escalation_demo.py` | Menyiapkan kondisi berbasis waktu agar fitur terlihat di UI tanpa menunggu |
| `seed_reset.sh` · `reset_db.sh` · `rebuild_frontend.sh` · `dev_setup.sh` · `load_context.sh` · `run_forensics.sh` | Operasional harian |
| `_codemod_rupiah.py` | **Sekali-pakai (arsip bukti FASE G-9)** — menyeragamkan 91 pola format uang gaya Inggris `Rp {x:,}` → `core_utils.rupiah()` di 30 berkas. Punya `--dry-run`. Penjaga permanennya: `audit_i18n_id.py` aturan [7] |
| `entity_audit/` (5 skrip + README) | **Audit isolasi multi-entitas (sesi verifikasi 2026-08-10)** — `audit_entity_isolation.py` menyapu ±300 endpoint GET × 4 identitas (sales 2 entitas + admin) dan melaporkan kebocoran lintas-entitas, endpoint "sama antar-PT", IDOR per dokumen, serta sebaran `entity_id` di seluruh koleksi. `verify_leaks*.py` = bukti baris-demi-baris + endpoint agregat. `probe_entity_flow*.py` = siklus hidup entitas & cacat pengelolaan akun (**menulis data uji**). Rencana: `audit_entity_isolation.py` dipromosikan jadi gate (lihat `plan.md` E0.9) |

### 4.3 `_legacy/` — diarsipkan 2026-07-26 (nol rujukan di seluruh repo)

Bukan dihapus: dipindahkan agar tidak muncul di pencarian & tidak menyesatkan agen baru.

| Skrip | Baris | Alasan |
|---|---:|---|
| `poc_traceability.py` | 196 | POC fase lama, sudah digantikan invarian lot Fase C |
| `poc_wa_esign_pdf.py` | 151 | POC platform dokumen, sudah live |
| `poc_document_gaps.py` | 138 | audit celah dokumen, sudah ditutup |
| `seed_r5_4b_scenarios.py` | 104 | seed skenario R5.4b (fase selesai) |
| `seed_r5_5_scenario.py` | 97 | seed skenario R5.5 (fase selesai) |
| `poc_wa_autosend.py` | 91 | POC auto-kirim WA, sudah live |
| `patch_overlay_dismiss.py` | 60 | patcher sekali-pakai |
| `audit_create_buttons.py` | 55 | audit sekali-pakai |
| `audit_create_buttons2.py` | 52 | duplikat iterasi kedua dari di atas |
| `fe_syntax_check.js` | 18 | digantikan `yarn build` + oxlint platform |

**Total diarsipkan: 10 berkas / 962 baris.**

---

## 5. Aturan menulis guardrail baru (supaya tidak jadi beban)

1. **Jawab pertanyaan uang/data/keamanan/alur.** Kalau tidak, jadikan alat ad-hoc — bukan gate.
2. **Jangan grep teks mentah** untuk menilai kode. Pakai **AST** (Python) — komentar & docstring
   BUKAN kode. Dua bug guardrail di repo ini lahir dari pelanggaran aturan ini.
3. **Satu fakta = satu laporan.** Jangan dua check melaporkan hal yang sama.
4. **Gate runtime WAJIB memulihkan data**: `run_with_restore(main)` dari `_common.py`.
   `INV-GATE-01` akan memerahkan gate bila lupa.
5. **Satu sumber kebenaran.** Jangan menyalin daftar dari dokumen ke dalam skrip — **baca dokumennya**.
6. **Sertakan bukti-merah.** Buktikan gate MEMERAH saat pelanggaran disuntik, lalu HIJAU setelah dipulihkan.
   Gate yang belum pernah merah belum terbukti hidup (contoh nyata: helper `_py_code_only` versi
   pertama membuat deteksi selalu lulus — hanya ketemu karena diuji-negatif).
7. **Batas gaya (panjang file, naming) = WARN**, bukan FAIL. FAIL hanya untuk kerusakan nyata.

---

**Terakhir diperbarui:** 2026-07-26 · **Receipt terakhir:** `memory/GATE_RECEIPT.md`
