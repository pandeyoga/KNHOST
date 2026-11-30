# G6-D "Kartu pihak Bagian 4 (E8)" — Rencana Kerja

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Setiap jurnal BARU yang menyentuh akun piutang, hutang, uang muka, atau titipan membawa ID pihak per baris
(ditentukan di satu tempat, pemeta pihak G5-A), tiap hari dicek bahwa saldo akun = Σ buku pembantu per pihak, dan jurnal
lama punya skrip pengisi yang hanya disiapkan (mode lapor; `--apply` = titik henti H3).

**Architecture:**
- **Akun pihak** — atribut registri `party=` (jenis pihak) + `party_wajib` di `services/gl_mapping_registry.py`; pembaca
  `gl_mapping_service.party_accounts(entity_id)` (bawaan ∪ pemetaan efektif ∪ riwayat, pola `control_accounts`).
  Wajib: `penjualan.piutang`, `penjualan.piutang_denda`, `penjualan.uang_muka_pelanggan`, `retur.store_credit` (pelanggan);
  `pembelian.hutang`, `hutang.uang_muka_pemasok`, `hutang.biaya`, `hutang.uang_muka_vendor_biaya` (pemasok — termasuk
  mitra makloon: id dari `makloons`, sama dengan `vendor_bills.supplier_id` tagihan jasa makloon). Opsional (dicap bila
  terpetakan, tidak dihitung "tanpa pihak"): `kas_bank.uang_muka_karyawan` (pemasok | karyawan),
  `kas_bank.hutang_reimburse`, `kas_bank.piutang_kurang_kas` (karyawan).
- **Satu pemeta** — `services/party_resolver.py` (G5-A) dilengkapi: sumber G5-B/G4-C/makloon/store credit/retur ongkir,
  aturan "pihak di baris dulu" (baris berpihak dipakai rekening koran tanpa menebak ulang), klasifikasi tiap jenis jurnal
  (`KLASIFIKASI`), dan `cap_baris(...)` yang dipakai pintu posting, skrip jurnal lama, dan cek harian.
- **Tulis baru di satu pintu** — `gl_service._insert_entry` mencap baris akun pihak sesudah `remap_lines`:
  `party_type`, `party_id`, `party_src` (`pemanggil` | `dokumen`), `party_status` (`ada` | `belum` | `campuran` |
  `tak_terdaftar`). Pemeta tidak pernah melempar galat (gagal = `belum`). Pengaturan `gl.pihak_wajib_akun_kontrol`
  (`laporkan` bawaan | `tolak`) — `tolak`: baris wajib `belum` → `JournalValidationError` → dokumen `gl_status=failed` →
  Posting Gagal (jalur ulang yang ada). Pembalik (P7) menyalin pihak baris asal. Jurnal manual: baris akun pihak wajib
  memilih pihak milik PT itu.
- **Akun kontrol bertambah** — `titipan_pelanggan` (2-1400), `saldo_kredit` (2-1450), `piutang_denda` (1-1270) di
  `CONTROL_LEDGERS` (PK-36): jurnal manual, reklas suspense, pembalikan manual ke sana ditolak bila pengaturan PK-36 = tolak.
- **Cek harian** — `services/subledger_check_service.py`: satu rumus per PT per buku (piutang, piutang denda, titipan,
  saldo kredit, hutang usaha, hutang biaya, uang muka pemasok, uang muka & jaminan vendor biaya): saldo akun vs Σ buku
  pembantu, sebab terjelaskan, baris akun pihak tanpa ID (jumlah, nilai, contoh), 20 selisih per pihak terbesar, status
  hijau/kuning/merah (toleransi `gl.cek_buku_pembantu_toleransi`). Disimpan `subledger_checks` (per PT per hari). Job
  `cek_buku_pembantu` 00.40 WIB + pemberitahuan berizin (`accounting.view`) bila kuning/merah. Layar: panel di Posting
  Gagal (lihat `accounting.view`, "Periksa sekarang" `accounting.manage`). INV-SUB-01…03 (WARN) di
  `scripts/verify_data_integrity.py`.
- **Jurnal lama** — `backend/scripts/isi_pihak_jurnal.py` `--cek` (bawaan, baca-saja, sidik) / `--apply --sidik` /
  `--batalkan` memakai pagar `data_fix_guard` (DB uji vs produksi + bukti cadangan); kueri mongosh
  `scripts/vps/cek_pihak_jurnal_vps.js` (hitungan saja). TIDAK dijalankan terhadap data nyata (H3: menunggu K2 + izin
  tertulis, M11/M46).

**Tech Stack:** FastAPI + Motor (`backend/tests_mem`, mongomock, `-n 0`); React 18 + Jest/RTL.

**Spec (laporan audit sumber):** `docs/superpowers/specs/2026-11-29-kartu-pihak-design.md` Bagian 4 (§5, §6 "Bagian 4",
§7, §8, §9, §10, §11, §13 butir 15–19, §14 P3); `docs/audit/permintaan-pemilik-2026-11-29/01_kartu_piutang_hutang.md`;
`00_RINGKASAN_GAP.md` §(c) c1 butir 13 dan §(d) langkah 12; `08_gap_rencana_vs_prinsip.md` DP-K10, DP-K11, DP-K12, KF-05,
NL-10, NL-11. Keputusan pemilik (`docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md`): **E8 ya**, **M11 ya**
(jurnal lama di periode tertutup ikut diisi — saat izin `--apply`), **M46 ya** (cadangan K2 prasyarat `--apply`),
§O "semua setuju".

## Cek ulang di HEAD `6aa2adb`

| Butir | Bukti di HEAD | Status |
|---|---|---|
| Baris jurnal tanpa ID pihak | `gl_service._norm_lines` (:723-741) hanya akun/debit/kredit/keterangan + `job/memo/tax_code/mapping_key` | berlaku → T3 |
| Pintu posting satu | `_insert_entry` (:991) dipanggil 76× (gl_service + 8 modul); jurnal manual menyisip sendiri (`create_manual_entry` :1071) | berlaku → T3, T6 |
| Pemeta pemasok belum kenal G5-B | `party_resolver._KAS_PEMASOK`/`_LEWAT_DOKUMEN_PEMASOK` tanpa `supplier_prepayment`, `supplier_prepayment_return`, `uang_muka_pemakaian` | berlaku → T2 (sisa G5-B) |
| Pemeta pemasok belum kenal makloon | `subcon_service`, `subcon_service_invoice`, `makloon_claim`, `makloon_material_loss` menulis 2-1100 tanpa pemetaan | berlaku → T2 |
| Jurnal sebelum dokumen | `store_credit_service.redeem` (:306 jurnal, :339 dokumen) dan `adjust` (:374, ledger sesudahnya) | berlaku → T3 (pihak dari pemanggil) |
| Biaya masuk tanpa pemasok terdaftar | `landed_cost_vouchers.provider_name` teks bebas (routers/landed_cost.py:163); jurnal Cr 2-1100 | berlaku → T2 (`tak_terdaftar`) + T7 (sebab) |
| Reklas pindah saldo uang muka satu baris | `post_pindah_uang_muka_pemasok` (:3277) Dr 1-1410 / Cr 1-1400 total PT | berlaku → T2 (`campuran`, lihat Menyimpang) |
| 2-1400, 2-1450, 1-1270 bukan akun kontrol | `gl_mapping_registry.CONTROL_LEDGERS` (:30-48) | berlaku → T5 |
| Hutang biaya & uang muka vendor biaya tidak di akun pihak spec (DP-K10/KF-05) | spec §6 enam kunci | berlaku → T1 (delapan kunci) |
| Cek harian | tidak ada; hanya INV-BAL-02 (`customer_balance_service.reconcile_gl` :344), INV-PEN-03, butir `uang_muka_cocok` | berlaku → T7 |
| Indeks pihak | `indexes.py` journal_entries (:225-232) tanpa `lines.party_id` | berlaku → T3 |

## Global Constraints

- Wewenang hanya dari izin (`require_permission`, `can(...)`): lihat cek `accounting.view`, Periksa sekarang
  `accounting.manage`, pilihan pihak jurnal manual `accounting.create`. INV-ROLE-03 tidak bertambah.
- **Izin baru: tidak ada.** **Migrasi izin: tidak ada.**
- **Pengaturan baru (2)**, `config_catalog_pihak.py`, kelompok `pajak-pembukuan`, sub-judul baru `buku-pembantu`
  ("Buku pembantu & pihak jurnal"), `permission=("settings", "manage")`, `scopes=("global", "entity")`,
  `bertanggal=False`:
  - `gl.pihak_wajib_akun_kontrol` enum `laporkan` | `tolak`, bawaan **`laporkan`** (perilaku hari ini: posting jalan).
  - `gl.cek_buku_pembantu_toleransi` money, bawaan **1** (Rp 1; samakan dengan INV-PEN-03 `> 1.0`), min 0, max
    100.000.000, satuan rupiah; 0 = harus sama persis sampai sen.
- **Akun tidak ditebak (H4):** tidak ada akun baru; tidak ada arah/akun jurnal baru. T5 hanya menandai akun yang sudah ada
  sebagai akun kontrol (keputusan rancangan §13 butir 16, pemilik "E: ya semua").
- **Tidak ada jurnal baru dan nominal jurnal tidak berubah** — hanya bidang metadata baris pada jurnal yang lahir sesudah
  pembaruan.
- Data nyata: skrip jurnal lama hanya disiapkan; `--apply` tidak dijalankan (H3; M11, M46).
- Isian uang baru terdaftar di `nominal_registry` (jenis `cek_buku_pembantu`, kelompok `laporan_keuangan`).
- Pemberitahuan tanpa angka rupiah (angka hanya di layar yang berpenyamaran).
- Jangan sentuh: `closing_checklist.py`/templat (G6-A), aset (G6-C), berkas G5 kecuali pemeta pihak
  (`party_resolver.py`) dan dua titik sambung kecil yang disebut di laporan (`store_credit_service` memberi id pelanggan),
  `deploy/`, `middleware/`.

## Review Focus

1. **Pintu posting tidak boleh gagal karena pemeta** — pemeta melempar/dokumen hilang → baris `belum`, jurnal tetap
   terbit (mode `laporkan`). Uji T3 U5 (pemeta dipaksa melempar).
2. **`tolak` hanya menolak baris akun WAJIB berstatus `belum`** — `campuran` (reklas pindah saldo) dan `tak_terdaftar`
   (biaya masuk) tidak ditolak; jurnal penutup tidak dicap. Uji T3 U6.
3. **Pembalik menyalin pihak asal walau akunnya dialihkan** (1-1400 → 1-1410, `baris_uang_muka_pemasok`). Uji T3 U4.
4. **Rekening koran identik sebelum/sesudah cap & isi jurnal lama** (uji emas) — pihak di baris dipakai hanya bila semua
   baris akun pihak jurnal itu sepakat. Uji T2 U5, T9 U5.
5. **Cek harian tidak merah palsu** pada alur bersih (kwitansi → titipan → SJ → reklas; tagihan → bayar lebih → uang
   muka → pindah saldo) dan merah dengan sebab pada sisipan jurnal manual (fixture). Uji T7 U1–U3.

## Peta dampak

Status: **Ikut** = diubah & diuji di paket ini · **Verif** = cukup diuji/diperiksa · **Luar** = paket lain (disebut).

| # | Fitur / data | Status | Perubahan | Uji |
|---|---|---|---|---|
| 1 | Rekening koran pelanggan (`customer_statement_service`, pemeta G5-A) | Ikut | pemeta memakai pihak di baris bila sepakat; hasil sama | T2 U5, T9 U5 |
| 2 | Rekening koran gabungan & pemasok (`party_statement_service`) | Verif | tidak diubah (memakai pemeta) | T9 U5 (emas) |
| 3 | Kepala kartu / posisi bersih (buku pembantu) | Verif | tidak berubah; selisih dengan buku besar kini terlihat lewat cek harian | T7 U1 |
| 4 | Laporan umur piutang & hutang (dokumen, `ar_aging_service`, `ap_party_service`) | Verif | tidak membaca baris jurnal → tidak terdampak | baca kode |
| 5 | Tanya KN (`analytics_engine` mengelompokkan `journal_entries`) | Verif | bidang baris tambahan, agregasi tidak berubah | baca kode |
| 6 | Tutup buku (G6-A): butir `buku_pembantu_cocok` | Luar | titik sambung `subledger_check_service.butir_tutup_buku(entity_id, tanggal)` disediakan; dipasang G6-A/lead | T7 U6 |
| 7 | Posting Gagal | Ikut | `tolak` → dokumen sumber `gl_status=failed` (jenis yang ada); panel cek buku pembantu di layar yang sama | T3 U6, T8 jest |
| 8 | Pemetaan Akun (`gl_mapping_service`) | Ikut | akun pihak dari pemetaan + riwayat (ganti pemetaan → akun baru otomatis berpihak) | T1 U2 |
| 9 | Pindah saldo uang muka pemasok (Kas & Bank 4) | Verif | jurnal reklas `campuran` (tidak dipecah; lihat Menyimpang); rekening koran & cek per pemasok membaca 1-1400 uang muka pemasok | T3 U6, T7 U2 |
| 10 | Jurnal manual + usulan dua orang (KF-T6) | Ikut | baris akun pihak wajib pihak milik PT; usulan menyimpan baris berpihak | T6 U1–U4 + jest |
| 11 | Reklas suspense, pembalikan manual (PK-36) | Ikut | 2-1400/2-1450/1-1270 akun kontrol → ditolak bila PK-36 tolak | T5 U1–U3 |
| 12 | Daftar akun (`list_accounts`) & form jurnal manual | Ikut | `party_types`, `party_required`; akun kontrol baru tersembunyi bila tolak | T5 U4, T6 jest |
| 13 | Vendor biaya / Hutang Biaya 2-1120 + 1-1420 (DP-K10, KF-05) | Ikut | akun pihak wajib; cek hutang dipisah per jenis hutang | T1 U1, T7 U4 |
| 14 | Uang Muka Pemasok G5-B (UMP, pemakaian, kembali, hangus) | Ikut | pemeta mengenal kas UMP, kas kembali, jurnal pemakaian (+ pembalik) — sisa G5-B | T2 U1, T3 U2 |
| 15 | Makloon (tagihan jasa, faktur jasa, klaim potong bon, susut potong tagihan) | Ikut | pemeta: id mitra makloon dari tagihan/langkah SPK | T2 U2 |
| 16 | Saldo kredit pelanggan (tebus, sesuaikan) | Ikut | jurnal terbit sebelum dokumennya → pihak dari pemanggil (`customer_id`) | T3 U3 |
| 17 | Ongkir retur ditagih ke pelanggan (`return_logistics`, 1-1200) | Ikut | pemeta: `ref.return_id` → retur → pelanggan | T2 U3 |
| 18 | Biaya masuk (landed cost) Cr 2-1100 tanpa pemasok terdaftar | Ikut | `tak_terdaftar`; cek hutang menyebut sisa voucher sebagai sebab terjelaskan | T2 U4, T7 U4 |
| 19 | Antar-PT (`antar_pt`, DP-K11) | Luar | di luar cakupan (pihak = PT lawan, sudah dicek `antar_pt_cocok`) | — |
| 20 | Titipan per PT (G5-A) | Verif | buku pembantu titipan = laporan Uang Muka Pelanggan (`advance_report`) per PT | T7 U1 |
| 21 | Konsolidasi, ekspor jurnal CSV | Verif | kolom & angka tidak berubah | baca kode |
| 22 | Visibilitas nominal (G3-C) | Ikut | jalur `/api/finance/subledger-check` → jenis `cek_buku_pembantu` (`laporan_keuangan`) | penjaga G3C T6 |
| 23 | Penjadwal (`scheduler_service.JOBS`) | Ikut | job `cek_buku_pembantu` 00.40 WIB, bisa dimatikan | T7 U5 |
| 24 | Skrip latihan / seed (`seed_realistic`, `latih_keuangan`) | Verif | jurnal seed lewat `_insert_entry` ikut dicap; tidak ada yang membaca bidang baru | — |
| 25 | Pihak karyawan (PD, LPJ, reimbursement, kurang kas) | Ikut (opsional) | pemeta karyawan, cap opsional | T10 |

## Menyimpang dari rancangan (dicatat juga di laporan)

1. **Reklas pindah saldo tidak dipecah per pemasok** (rancangan §6 "dipecah per pihak di sumbernya"): jurnal reklas sekali
   per PT, mungkin sudah jalan di VPS, dan berkas usulannya milik Kas & Bank 4; barisnya dicap `campuran`, tidak ditolak
   `tolak`, dan rekening koran/cek per pemasok membacanya seperti hari ini (dilewati; 1-1400 uang muka pemasok dihitung).
2. **Kartu Meja Keuangan "Buku pembantu tidak cocok" diganti panel di Posting Gagal + pemberitahuan berizin** — antrean meja
   baru butuh pasangan `verify_home_kpi.py` (wilayah tinjauan G5 yang sedang diperbaiki) dan brief jalur menyebut "baris
   Posting Gagal/alert".
3. **Butir tutup buku `buku_pembantu_cocok`** tidak dipasang di `closing_checklist.py` (wilayah G6-A); fungsinya disediakan.
4. ~~`journal_party_backfills` diganti jejak baku `data_fix_guard`~~ — saat dikerjakan: `journal_party_backfills` DIPAKAI
   sesuai rancangan (catatan per jurnal = sumber `--batalkan` yang memulihkan baris persis); dari `data_fix_guard` hanya
   pagar DB uji/produksi + bukti cadangan; jejak audit satu baris per putaran (bukan per jurnal). Kueri mongosh di
   `scripts/kartu_pihak/` (pola `scripts/vendor_biaya/`), bukan `scripts/vps/`.

---

### Task 1: Akun pihak di registri + pembaca

**Files:**
- Modify: `backend/services/gl_mapping_registry.py` (`_e(..., party=(), party_wajib=False)`; delapan kunci wajib, tiga opsional)
- Modify: `backend/services/gl_mapping_service.py` (`party_accounts`)
- Test: `backend/tests_mem/test_G6D_T1_akun_pihak.py`

**Interfaces:**
- Produces: `gl_mapping_registry.PARTY_TYPES = ("pelanggan", "pemasok", "karyawan")`; entri registri ber-`party: Tuple[str,
  ...]`, `party_wajib: bool`.
- Produces: `await gl_mapping_service.party_accounts(entity_id: Optional[str]) -> Dict[str, Dict[str, Any]]` —
  `{kode: {"types": ("pelanggan",), "wajib": True, "key": "penjualan.piutang"}}`; wajib menang bila satu kode dipakai kunci
  wajib dan opsional.

- [ ] **Step 1: Tulis uji merah** — `test_G6D_T1_U1_akun_pihak_bawaan` (PT tanpa pemetaan: 1-1200/1-1270/2-1400/2-1450 →
  pelanggan wajib; 2-1100/1-1410/2-1120/1-1420 → pemasok wajib; 1-1400 → (pemasok, karyawan) opsional; 2-1650, 1-1290 →
  karyawan opsional; 4-1000 tidak ada); `test_G6D_T1_U2_pemetaan_dan_riwayat` (pemetaan PT `pembelian.hutang` → 2-1101 baru
  (fixture akun) → 2-1101 dan 2-1100 sama-sama pemasok wajib; PT lain tidak); `test_G6D_T1_U3_wajib_menang`.
- [ ] **Step 2: Jalankan** `$S/venv311/bin/python -m pytest backend/tests_mem/test_G6D_T1_akun_pihak.py -n 0 -q -p no:cacheprovider` → FAIL (`party_accounts` tidak ada).
- [ ] **Step 3: Implementasi** atribut registri + `party_accounts` (pola `control_accounts`: bawaan ∪ `resolve` ∪ riwayat).
- [ ] **Step 4: Jalankan** uji T1 + tetangga `test_G5B_T1_akun_uang_muka.py` → PASS.
- [ ] **Step 5: Commit** `[G6-D] T1 akun pihak di registri pemetaan + pembaca per PT`.

### Task 2: Pemeta pihak lengkap + klasifikasi jenis jurnal

**Files:**
- Modify: `backend/services/party_resolver.py`
- Test: `backend/tests_mem/test_G6D_T2_pemeta_lengkap.py`

**Interfaces:**
- Consumes: T1 `party_accounts`.
- Produces: `KLASIFIKASI: Dict[str, str]` — tiap `source_type` jurnal otomatis → `"pelanggan"` | `"pemasok"` |
  `"pelanggan_pemasok"` | `"karyawan"` | `"campuran"` | `"tak_terdaftar"` | `"tanpa"` (tidak menyentuh akun pihak) |
  `"manual"`; `kelas(source_type) -> str` (jenis pembalik `_reversal`/`_void` → kelas asal; tak dikenal → `"tak_dikenal"`).
- Produces: `async def pihak_jurnal(je: dict, cache: dict) -> Dict[str, str]` — `{"pelanggan": id|"", "pemasok": id|"",
  "karyawan": id|""}` dari dokumen (tanpa melihat baris).
- Produces: `async def cap_baris(je: dict, akun: Dict[str, dict], cache: dict) -> List[dict]` — baris baru (salinan) dengan
  bidang pihak pada baris akun pihak (aturan Architecture); tidak pernah melempar.
- Produces: `sumber_pelanggan` / `sumber_pemasok` memakai `party_id` baris bila semua baris akun pihak berjenis itu sepakat.
- Sumber baru: pemasok — kas `supplier_prepayment` (`supplier_prepayments.pihak_id`), kas `supplier_prepayment_return` &
  jurnal `uang_muka_pemakaian`(+`_reversal`) (`uang_muka_pemakaian.pihak_id`), `subcon_service`,
  `subcon_service_invoice` (`vendor_bills`), `makloon_claim`, `makloon_material_loss` (`makloon_orders.steps[seq].makloon_id`),
  `ref.vendor_bill_id`; pelanggan — `return_logistics` (`ref.return_id` → `sales_returns`), `store_credit_adjust`
  (`ref.customer_id`); `landed_cost` → `tak_terdaftar`; `pindah_uang_muka_pemasok` → `campuran`.

- [ ] **Step 1: Tulis uji merah** — `U1_sumber_uang_muka_g5b` (kas UMP, kas kembali, pemakaian + pembaliknya → pemasok P;
  fixture dokumen), `U2_makloon` (tagihan jasa, faktur jasa, klaim `mko:2`, susut `mko:2:bahan` → mitra M),
  `U3_pelanggan_baru` (retur ongkir, penyesuaian saldo kredit `ref.customer_id`), `U4_klasifikasi` (setiap kunci
  `gl_service.JOURNAL_SOURCE_LABEL` + 70 jenis literal punya kelas; `kelas("vendor_bill_reversal") == "pemasok"`;
  `kelas("landed_cost") == "tak_terdaftar"`), `U5_baris_dulu` (jurnal kas kwitansi dengan baris 1-1200 `party_id=C2` → C2;
  dua baris berbeda pihak → pemeta dokumen), `U6_cap_baris` (akun pihak wajib terpetakan → `ada/dokumen`; baris
  `party_id` pemanggil → `pemanggil`; tak terpetakan → `belum`; reklas → `campuran`; biaya masuk → `tak_terdaftar`; akun
  bukan pihak tidak berubah; pemeta melempar → `belum`).
- [ ] **Step 2: Jalankan** uji T2 → FAIL.
- [ ] **Step 3: Implementasi** di `party_resolver.py` (tanpa impor `gl_service` di tingkat modul).
- [ ] **Step 4: Jalankan** uji T2 + `test_G5A_T3_pemeta_pihak.py` + `test_G5A_T4_rk_gabungan.py` + `test_G5A_T5_rk_pemasok.py` → PASS.
- [ ] **Step 5: Commit** `[G6-D] T2 pemeta pihak lengkap (UMP, pemakaian, makloon, saldo kredit) + klasifikasi jenis jurnal`.

### Task 3: Cap pihak di pintu posting + pengaturan laporkan/tolak

**Files:**
- Create: `backend/config_catalog_pihak.py` (kunci `gl.pihak_wajib_akun_kontrol`; kunci toleransi lahir di T7)
- Modify: `backend/config_registry.py` (sub-judul `buku-pembantu`, impor katalog)
- Modify: `backend/services/gl_service.py` (`_norm_lines` meneruskan `party_*`; `_insert_entry` mencap & menolak;
  `_reverse_once_ex` menyalin; `post_store_credit_redemption`/`post_store_credit_adjust` + `customer_id`)
- Modify: `backend/services/store_credit_service.py` (memberi `customer_id`, dua baris)
- Modify: `backend/indexes.py` (`journal_entries (entity_id, lines.party_id, date)`)
- Modify: `backend/tests_mem/test_KFT1_izin_pengaturan.py` (`G6D_KUNCI`), `ENTITY_REGISTRY.md` (bidang baris jurnal)
- Test: `backend/tests_mem/test_G6D_T3_cap_posting.py`

**Interfaces:**
- Consumes: T1 `party_accounts`; T2 `cap_baris`, `kelas`.
- Produces: bidang baris `party_type`, `party_id`, `party_src`, `party_status` (hanya baris akun pihak).
- Produces: `gl_service.PESAN_TANPA_PIHAK` (kalimat tolak: "Baris akun {kode} ({jenis}) belum punya pihak …").

- [ ] **Step 1: Tulis uji merah** — `U1_kwitansi_titipan_berpihak` (alur `POST /ar-receipts` titipan → jurnal baris 2-1400
  `party_type=pelanggan`, `party_id=C`, `party_src=dokumen`), `U2_tagihan_bayar_ump_berpihak` (tagihan, bayar lebih →
  kas `ap_advance`, UMP dibayar → baris 2-1100/1-1400|1-1410 berpihak P), `U3_saldo_kredit_pemanggil` (tebus & sesuaikan →
  baris 2-1450 `party_src=pemanggil`), `U4_pembalik_menyalin` (batal kas uang muka sesudah pindah saldo → baris 1-1410
  pembalik membawa P), `U5_pemeta_melempar_tetap_terbit` (monkeypatch `cap_baris` melempar → jurnal terbit, baris
  `belum`), `U6_tolak` (pengaturan PT `tolak`: jurnal `cash_transaction` tanpa dokumen di 1-1200 → `post_durable` →
  `gl_status=failed`, pesan menyebut akun; reklas pindah saldo `campuran` tetap terbit; PT lain `laporkan` tetap terbit),
  `U7_putaran_t1_config` (`02` §2.4: grup → terbaca; PT → hanya PT itu; "abc" → 400).
- [ ] **Step 2: Jalankan** → FAIL.
- [ ] **Step 3: Implementasi.**
- [ ] **Step 4: Jalankan** uji T3 + tetangga (`test_G5A_T5_rk_pemasok.py`, `test_G5B_T3_bayar_ump.py`,
  `test_G5B_T5_potong_bayar.py`, `test_KFT1_izin_pengaturan.py`) + `python scripts/guardrails/verify_config_text.py` +
  `verify_config_convention.py` → PASS / 0 pelanggaran.
- [ ] **Step 5: Commit** `[G6-D] T3 pintu posting mencap ID pihak per baris + pengaturan laporkan/tolak`.

### Task 4: Penjaga statik INV-PIHAK-01

**Files:**
- Create: `scripts/guardrails/verify_party_journal.py`
- Test: `backend/tests_mem/test_G6D_T4_penjaga_pihak.py`

**Interfaces:**
- Consumes: T2 `KLASIFIKASI`, `kelas`.
- Produces: penjaga — memindai `backend/**/*.py` (bukan uji) untuk `source_type=` literal & konstanta `SOURCE*` di
  pemanggil `_insert_entry`/`post_paired_entry`/`post_twin`/`_reverse_once`; setiap jenis wajib terklasifikasi; setiap kelas
  `pelanggan`/`pemasok` wajib punya pemetaan di tabel pemeta. Keluar 1 + daftar pelanggaran; `--self-test` satu kasus merah.

- [ ] **Step 1: Tulis uji merah** — `U1_penjaga_hijau_di_HEAD` (keluar 0), `U2_jenis_baru_merah` (folder sementara berisi
  `_insert_entry(source_type="jenis_baru_uji")` → keluar 1 menyebut jenis itu), `U3_self_test`.
- [ ] **Step 2–4:** FAIL → implementasi → PASS.
- [ ] **Step 5: Commit** `[G6-D] T4 penjaga INV-PIHAK-01: jenis jurnal baru wajib terklasifikasi di pemeta pihak`.

### Task 5: Akun kontrol bertambah (titipan, saldo kredit, piutang denda)

**Files:**
- Modify: `backend/services/gl_mapping_registry.py` (`CONTROL_LEDGERS` + 3; `control=` pada tiga kunci)
- Test: `backend/tests_mem/test_G6D_T5_akun_kontrol.py`

**Interfaces:**
- Produces: buku pembantu kontrol `titipan_pelanggan` ("titipan pelanggan"; dokumen "Kwitansi, Keputusan Selisih Bayar,
  atau Kasus Keuangan"), `saldo_kredit` ("saldo kredit pelanggan"; "Retur Penjualan, Nota Kredit, atau Penyesuaian Saldo
  Kredit"), `piutang_denda` ("piutang denda"; "Nota Denda").

- [ ] **Step 1: Uji merah** — `U1_jurnal_manual_2_1400_422` (pesan menyebut "titipan pelanggan" dan dokumennya),
  `U2_reklas_suspense_ke_2_1450_ditolak`, `U3_pembalikan_manual_jurnal_denda_ditolak`, `U4_daftar_akun_menandai`
  (`is_control`, `manual_allowed=False`), `U5_izinkan_membuka` (PK-36 izinkan → jurnal manual ke 2-1400 lolos pagar
  kontrol; pihak wajib = T6).
- [ ] **Step 2–4:** FAIL → implementasi → PASS (+ tetangga `test_PK36_*.py`, `test_G1B_*` pemetaan `tolak_kontrol`).
- [ ] **Step 5: Commit** `[G6-D] T5 titipan, saldo kredit, dan piutang denda jadi akun kontrol (PK-36)`.

### Task 6: Jurnal manual berpihak

**Files:**
- Modify: `backend/schemas_finance.py` (`JournalLineIn.party_type`, `party_id`)
- Modify: `backend/services/gl_service.py` (`create_manual_entry`: periksa & cap pihak; `list_accounts`: `party_types`,
  `party_required`; `pilihan_pihak`)
- Modify: `backend/routers/gl.py` (`GET /gl/party-options`)
- Modify: `frontend/src/features/finance/JournalEntryModal.jsx` (pilihan pihak per baris akun pihak)
- Test: `backend/tests_mem/test_G6D_T6_jurnal_manual.py`, `frontend/src/features/finance/__tests__/journalEntryParty.test.jsx`

**Interfaces:**
- Produces: `GET /api/gl/party-options?party_type=pelanggan|pemasok|karyawan&q=` (`accounting.create`) →
  `{"items": [{"id", "name", "code"}]}` ≤ 30, PT aktif (pelanggan: `customers.entity_id` = PT atau punya saldo piutang di
  PT; pemasok: pemasok aktif bukan PT grup + mitra makloon aktif).
- Produces: `create_manual_entry` 400 "Baris akun {kode} wajib memilih {pelanggan|pemasok} …" / "… bukan milik PT ini".

- [ ] **Step 1: Uji merah** — `U1_tanpa_pihak_400`, `U2_pihak_PT_lain_400`, `U3_berpihak_tercap_pemanggil`,
  `U4_usulan_dua_orang_membawa_pihak`, `U5_pilihan_pihak_izin` (Tanpa Acuan `accounting.create` → 200, Manajer Kosong →
  403); jest: memilih akun berpihak memunculkan pilihan pihak dan mengirim `party_id`.
- [ ] **Step 2–4:** FAIL → implementasi → PASS (+ `verify_ui_standard.py`, `verify_custom_modals` tanpa baris baru).
- [ ] **Step 5: Commit** `[G6-D] T6 jurnal manual: baris akun pihak wajib memilih pihak milik PT`.

### Task 7: Cek harian buku pembantu

**Files:**
- Create: `backend/services/subledger_check_service.py`, `backend/routers/subledger_check.py`
- Modify: `backend/config_catalog_pihak.py` (+ `gl.cek_buku_pembantu_toleransi`), `backend/server.py` (router),
  `backend/services/scheduler_service.py` (job), `backend/nominal_registry.py`, `backend/indexes.py`,
  `scripts/verify_contract.py`, `scripts/verify_data_integrity.py` (INV-SUB-01…03 WARN), `ENTITY_REGISTRY.md`,
  `backend/tests_mem/test_KFT1_izin_pengaturan.py`
- Test: `backend/tests_mem/test_G6D_T7_cek_harian.py`

**Interfaces:**
- Produces: `BUKU` (urutan tetap): `piutang`, `piutang_denda`, `titipan`, `saldo_kredit`, `hutang_usaha`,
  `hutang_biaya`, `uang_muka_pemasok`, `uang_muka_vendor_biaya`.
- Produces: `await periksa(entity_id: str, tanggal: str = "", *, simpan: bool = True) -> dict` →
  `{id, entity_id, tanggal, status, buku: [{buku, label, akun, saldo_akun, saldo_pembantu, selisih, terjelaskan:
  [{sebab, nilai}], tak_terjelaskan, tanpa_pihak: {jumlah, nilai, contoh[]}, per_pihak: [{party_id, nama, buku_besar,
  pembantu, selisih}] (≤ 20), status, catatan}], dibuat_pada}`; status `hijau` | `kuning` | `merah` | `lewat`.
- Produces: `await job_cek_buku_pembantu() -> dict`; `await butir_tutup_buku(entity_id, tanggal) -> {"status", "detail"}`.
- Produces: `GET /api/finance/subledger-check?entity_id=` (`accounting.view`) → `{"items": [hasil terakhir per PT]}`;
  `POST /api/finance/subledger-check/run` (`accounting.manage`) → hasil PT aktif.
- Aturan status per buku: `lewat` bila tidak dibandingkan (uang muka pemasok sebelum pindah saldo: 1-1400 campur PD &
  biaya dibayar dimuka); `merah` bila |tak terjelaskan| > toleransi; `kuning` bila |selisih| > toleransi tetapi terjelaskan,
  atau ada baris tanpa pihak, atau ada selisih per pihak > toleransi; selain itu `hijau`. Status PT = terburuk.

- [ ] **Step 1: Uji merah** — `U1_alur_bersih_hijau` (kwitansi titipan, SO DP, SJ + reklas, tagihan, bayar lebih,
  penyesuaian saldo kredit, denda terbit; hitung tangan di komentar), `U2_pindah_saldo_hijau_per_pemasok`,
  `U3_sisipan_manual_merah_dengan_sebab` (fixture jurnal manual Dr 1-1200 / Cr 4-9000 → piutang merah, sebab "jurnal tanpa
  pesanan" terjelaskan → kuning; sisipan tanpa sumber `uji_tanpa_sumber` → merah, `tanpa_pihak.jumlah = 1`),
  `U4_hutang_per_jenis_hutang` (tagihan biaya di 2-1120 tidak membuat hutang usaha merah; biaya masuk tersisa = sebab),
  `U5_job_simpan_dan_beri_tahu` (job → `subledger_checks` satu per PT per hari, ulang = upsert; merah → pemberitahuan
  ber-`accounting.view` tanpa "Rp"), `U6_endpoint_izin` (GET Tanpa Acuan `accounting.view` → 200; Manajer Kosong → 403;
  POST tanpa `accounting.manage` → 403; Semua PT → GET daftar per PT, POST 400) + `butir_tutup_buku`,
  `U7_putaran_t1_config_toleransi` (toleransi 1.000.000 di PT → selisih kecil jadi hijau; PT lain tidak).
- [ ] **Step 2–4:** FAIL → implementasi → PASS (+ `test_G3C_T6_penjaga.py`, `test_KFT1_izin_pengaturan.py`,
  `verify_config_text.py`, `verify_config_convention.py`, `python -m py_compile scripts/verify_data_integrity.py`).
- [ ] **Step 5: Commit** `[G6-D] T7 cek harian buku pembantu per PT per buku (job, simpan, pemberitahuan, endpoint)`.

### Task 8: Layar cek buku pembantu di Posting Gagal

**Files:**
- Create: `frontend/src/features/finance/SubledgerCheckPanel.jsx`
- Modify: `frontend/src/features/finance/PostingFailuresView.jsx`
- Test: `frontend/src/features/finance/__tests__/subledgerCheckPanel.test.jsx`

**Interfaces:**
- Consumes: T7 endpoint.
- Produces: panel ringkas — status per PT (pil hijau/kuning/merah), baris buku tidak hijau (saldo akun, buku pembantu,
  selisih, tanpa pihak, sebab), rincian per pihak dilipat; tombol "Periksa sekarang" hanya bila `can(perms,
  "accounting", "manage")` dan satu PT; angka lewat `formatCurrency`/penanda "Rp ••••" yang ada.

- [ ] **Step 1: Uji jest merah** — tampil "Buku pembantu cocok" bila semua hijau; baris merah menampilkan buku & selisih;
  tombol tersembunyi tanpa izin; klik → POST lalu muat ulang.
- [ ] **Step 2–4:** FAIL → implementasi → PASS (+ `verify_ui_standard.py`, `verify_entity_label.py` tanpa baris baru).
- [ ] **Step 5: Commit** `[G6-D] T8 panel cek buku pembantu di Posting Gagal`.

### Task 9: Skrip ID pihak jurnal lama (disiapkan, H3)

**Files:**
- Create: `backend/scripts/isi_pihak_jurnal.py`, `scripts/vps/cek_pihak_jurnal_vps.js`
- Test: `backend/tests_mem/test_G6D_T9_isi_jurnal_lama.py`

**Interfaces:**
- Consumes: T2 `cap_baris`; T1 `party_accounts`; `data_fix_guard`.
- Produces: `await lapor() -> {"per_pt": [{entity_id, akun: [{kode, baris, terpetakan, tak_terpetakan: {source_type:
  {jumlah, contoh[]}}, campuran, periode_tutup, nilai}]}], "rencana": n, "sidik": str, "ringkas": str}` (baca-saja);
  `await terapkan(sidik, oleh) -> {"diubah", "dilewati"}` (ValueError bila sidik beda; tulis bersyarat `{"id", "lines":
  baris_lama}`; akun/debit/kredit identik diperiksa sebelum tulis); `await batalkan(run_id="") -> {"dipulihkan",
  "dilewati"}`.

- [ ] **Step 1: Uji merah** — `U1_cek_tidak_menulis` (potret `journal_entries` sebelum = sesudah), `U2_apply_mengisi_dan
  _idempoten` (jurnal lama tanpa bidang → berpihak `party_src=isi_lama`; ulang = 0 diubah), `U3_akun_debit_kredit_identik`,
  `U4_sidik_beda_ditolak`, `U5_rekening_koran_emas` (rekening koran pelanggan & pemasok identik sebelum/sesudah apply),
  `U6_batalkan_memulihkan_persis`, `U7_bantuan_bawaan_mode_lapor` (`--help` memuat `--cek`, `--apply`, `--batalkan`).
- [ ] **Step 2–4:** FAIL → implementasi → PASS.
- [ ] **Step 5: Commit** `[G6-D] T9 skrip ID pihak jurnal lama: mode lapor, apply bersidik, batalkan (tidak dijalankan, H3)`.

### Task 10: Pihak karyawan (opsional)

**Files:**
- Modify: `backend/services/party_resolver.py` (karyawan: kas `cash_advance`/LPJ `petty_cash_settlement` → pemegang PD,
  `reimbursement_claim` + kas bayarnya → karyawan klaim, kekurangan opname → karyawan)
- Test: `backend/tests_mem/test_G6D_T10_pihak_karyawan.py`

- [ ] **Step 1: Uji merah** — PD dicairkan → baris 1-1400 `party_type=karyawan`; klaim reimbursement → baris 2-1650
  karyawan; kas uang muka pemasok di 1-1400 → pemasok (bukan karyawan).
- [ ] **Step 2–4:** FAIL → implementasi → PASS.
- [ ] **Step 5: Commit** `[G6-D] T10 pihak karyawan pada akun opsional (PD, LPJ, reimbursement, kekurangan kas)`.
