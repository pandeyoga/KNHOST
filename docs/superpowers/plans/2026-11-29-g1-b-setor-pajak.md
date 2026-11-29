# G1-B Setor pajak (TAX-S) — Rencana Kerja

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.
> Steps use checkbox (`- [ ]`) syntax for tracking. Jalur uang: satu tugas = satu commit `[G1-b-setor-pajak] Tn …`,
> ditinjau terpisah.

**Goal:** Setor PPN, PPh 23, dan PPh 4(2) punya dokumen sendiri per PT (draf → diposting → batal = jurnal balik) yang
menjurnal Dr hutang pajak jenis itu / Cr kas-bank dengan akun dari Pemetaan Akun per PT, dan kas manual tidak lagi
diam-diam membebankan setor pajak ke 6-4000.

**Architecture:** Pola setoran kewajiban gaji PK-22/PY-T4 (`services/hr_remittance_service.py`) dipakai ulang dengan
tahap draf di depannya. Satu setoran = satu kas keluar lewat pembuat kas satu pintu (`cash_ledger.create_cash`,
`ref_type="tax_remittance"`, `contra_account_code` = akun pemetaan jenisnya) → jurnal kas tahan-gagal
(`post_cash_durable`). Kas gagal berjurnal tampil di Posting Gagal sebagai "Transaksi Kas" (jenis yang sudah ada di
`posting_registry.KINDS`), dan ulangnya menyelesaikan dokumen setor lewat kait `_retry_cash` (persis PK-22 dan Pindah
Dana). Batal = pembalik kas lewat `post_durable(… "cash_transaction_void")` (P7). Karena kas lahir dari pembuat kas
yang sama, baris mutasi keluar rekonsiliasi bank bisa dicocokkan ke kas setoran lewat mekanisme Cocokkan yang ada.
Daftar jenis = pengaturan tabel `tax.setor_pajak_jenis` (bisa ditambah baris); tiap baris menunjuk satu kunci pemetaan
`pajak.*` yang didaftarkan tanpa bawaan (H4). Layar = tab ketiga "Setor pajak" di Pusat Pajak (`cs-pajak`).

**Tech Stack:** FastAPI + Motor, pytest `backend/tests_mem` (mongomock), React 18 + Jest/RTL.

**Spec (laporan audit sumber):**
- `docs/audit/permintaan-pemilik-2026-11-29/14_keuangan_rekon_aset_kas_gaji.md` §1.1 (kas manual → 6-4000), §1.2 baris
  "Setor PPN / PPh 23 / PPh 4(2)", §1.3 14-RB-04, §1.7 N6-Q3, tabel paket TAX-S.
- `docs/audit/permintaan-pemilik-2026-11-29/00_RINGKASAN_GAP.md` §(e) (TAX-S di langkah 1 bila O5-3 = "sekarang").
- Keputusan pemilik: `docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md` O5-3 = "Sekarang" (semua usul §O disetujui).

## Cek ulang di HEAD `e404d13`

| Temuan | Keadaan di HEAD | Bukti |
|---|---|---|
| 14-RB-04 tidak ada dokumen setor PPN/PPh 23/PPh 4(2) | **Berlaku.** Pusat Pajak hanya rekap + rekaman PPh manual (`tax_center_service.py`); tidak ada koleksi/endpoint setor | `grep -rn "remittance" backend/services` hanya `hr_remittance_service.py` (BPJS/PPh 21) |
| Kas manual setor pajak → 6-4000 | **Berlaku.** `CASH_OUT_KEYWORDS` (`gl_service.py:214`) tanpa "pajak/ppn/pph"; jatuh ke `ACC_BEBAN_OPS` (`_cash_out_contra`, `gl_service.py:3791`). Pagar kategori di `routers/cash.py:199-203` hanya Transfer/Pembelian/Gaji | uji merah T6 |
| Akun hutang PPh 23 / PPh 4(2) | **Tidak ada kebutuhan pemetaan.** Bagan akun punya `2-1300 Hutang Pajak Lainnya`, tetapi tidak ada kunci pemetaan; PPN hanya punya `penjualan.ppn_keluaran` (kebutuhan lain: faktur keluaran) | `gl_mapping_registry.py` |

## Global Constraints

- Bahasa Indonesia (UI, komentar, commit). LF. Tidak ada nama model/alat di berkas repo.
- Wewenang hanya dari izin `tax_remittance.{view,create,post,void}` (`require_permission` pernyataan pertama handler;
  layar `canCurrent`). Tidak ada `role ==`/`roleIs`.
- Akun jurnal hanya dari `gl_mapping_service.account_for(<kunci pajak.*>, PT)`. Kunci kosong → posting DITOLAK 409
  "Akun … belum diatur untuk PT ini. Isi di Pengaturan › Keuangan & Pajak › Pemetaan Akun." (H4; tidak menebak akun).
- Kontrak posting `02_STANDAR.md` §1: PERIKSA tanpa tulisan (izin, PT dokumen, status, pemetaan, akun aktif,
  rekening, periode `preflight_posting`) → NIAT (klaim bersyarat `draf → memposting`) → EFEK+JURNAL (`create_cash`,
  id kas tetap dari id setoran) → SELESAI (`diposting`). Ulang = panggil lagi / ulang dari panel → meneruskan.
- Nilai aturan = pengaturan registry (`config_catalog_tax.py`), bawaan perilaku yang diminta pemilik.
- Tidak menyentuh berkas jalur lain kecuali: satu titik pagar di `routers/cash.py` (baris pajak saja), satu entri label
  `tax_remittance` di `CashManagementView.jsx` (peta label rujukan kas), kait `_retry_cash` di `posting_registry.py`,
  label `REF_LABEL` di `cash_ledger.py`, pengecualian jurnal setor di `input_tax_service._gl_ppn_masa`.
- Uji hemat: hanya berkas uji terkait + tetangga dekat, `-n 0`.

## Review Focus

1. H4: tidak ada akun bawaan untuk kunci `pajak.*`; posting ditolak sebelum tulisan apa pun bila kosong.
2. Satu dokumen → tepat satu kas → tepat satu jurnal; kirim ulang/ulang panel tidak menggandakan.
3. Batal membalik jurnal lewat pintu tahan-gagal; kas yang sudah dicocokkan menahan batal.
4. Kewajiban "dari buku besar" tidak ikut berkurang oleh jurnal setor itu sendiri, dan rekap PPN masa tidak ikut
   tergeser bila Hutang PPN dipetakan ke akun PPN Keluaran.
5. Pagar kas manual hanya kas KELUAR; masuk (mis. restitusi) tidak berubah.

## Peta dampak

| Fitur / data | Status | Yang dikerjakan / diuji |
|---|---|---|
| Kas manual (`routers/cash.py` POST `/cash-transactions`) | ikut berubah | Pagar: kas keluar berkategori/keterangan memuat kata di `tax.setor_pajak_kata_kas_manual` → 400 "Setor pajak … pakai Pajak › Setor pajak". Uji T6 + uji tetangga `test_KB2_1_kategori.py` |
| Kartu Asisten "Catat kas manual" (`ai_cards.py`) | cukup diverifikasi | Eksekusi kartu memanggil rute yang sama (`POST /api/cash-transactions`) → pagar ikut berlaku; tidak diubah |
| Pengajuan kas keluar di atas batas (`cash_out_request_service`) | cukup diverifikasi | Pengajuan baru lahir sesudah pagar rute (ditolak lebih dulu). Pengajuan LAMA yang sudah menunggu tidak dipagari (berkas jalur A) — dicatat di laporan |
| Pemetaan Akun (layar + `gl_mapping_service.list_mappings`) | ikut berubah | Modul baru "Pajak" + 4 kunci tanpa bawaan berstatus "belum diatur". Uji T1 |
| Pusat Pengaturan | ikut berubah | Sub-judul "Setor pajak" + 2 kunci. `verify_config_text` 0 pelanggaran; putaran `t1_config` (global/PT/tak sah) |
| Posting Gagal | ikut berubah | Kait `_retry_cash` → `finish_post` setor; uji gagal → panel → ulang → satu jurnal (T3) |
| Rekonsiliasi bank (Cocokkan) | cukup diverifikasi | Kas setoran jadi kandidat & bisa dicocokkan (T3); kas tercocok menahan batal (T4) |
| Buku besar / Neraca | cukup diverifikasi | Saldo akun hutang pajak turun sebesar setoran; batal mengembalikan (T3/T4) |
| Rekap PPN Pusat Pajak (`input_tax_service._gl_ppn_masa`) | ikut berubah | Jurnal setor (dan pembaliknya) dikecualikan dari pembanding buku besar PPN keluaran/masukan; uji T3 |
| Daftar masa Pusat Pajak (`tax_center_service.list_periods`) | ikut berubah | Masa setoran ikut daftar masa |
| Arus kas (`cash_flow_service`) | cukup diverifikasi | Lawan 2-1xxx = operasi (aturan akun yang ada); tidak diubah |
| Penomoran dokumen | ikut berubah | Jenis nomor `stp` "Setor pajak" (`STP-` per PT) di `doc_number_kinds`; uji `test_KPT5a_setara.py` |
| Peran & Hak Akses, menu | ikut berubah | `tax_remittance` di modul "ar" (Uang Masuk, Piutang & Faktur Pajak; nav `cs-pajak` sudah ada); menu milik modul itu saja tidak dibuka izin setor pajak (pola PM-T4). Fixture menu frontend dibuat ulang |
| Visibilitas nominal (G3) | menyusul | Isian `nominal` setor pajak didaftarkan saat redaktor ada (G3-C) — dicatat |
| Kunci masa pajak (PK-40) | cukup diverifikasi | Setor tidak dikunci masa dilaporkan (setor sesudah lapor/pembetulan sah) |

## Pengaturan & izin baru (rencana)

| Kunci / izin | Bawaan | Catatan |
|---|---|---|
| Pemetaan `pajak.hutang_ppn`, `pajak.hutang_pph23`, `pajak.hutang_pph4_2`, `pajak.hutang_lain` | **kosong** (H4) | Jenis kewajiban; diisi Finance per PT/grup |
| `tax.setor_pajak_jenis` (tabel) | PPN → `pajak.hutang_ppn`; PPh 23 → `pajak.hutang_pph23`; PPh 4(2) → `pajak.hutang_pph4_2` | Bisa ditambah baris (jenis lain memakai `pajak.hutang_lain`) |
| `tax.setor_pajak_kata_kas_manual` (daftar teks) | frasa setoran: `setor ppn`, `setoran ppn`, `setor pph`, `setoran pph`, `setor pajak`, `setoran pajak`, `ntpn`, `kode billing`, `e-billing`, `billing pajak` (putaran 1, I-3 — semula `ppn`, `pph` lepas) | Kosong = kas manual tidak diperiksa |
| `tax_remittance.view/create/post/void` | Admin, Manajer, Finance: keempatnya | Diubah saat pelaksanaan: K-FIN-01 (Finance setara Manajer, `test_KFIN01` U1) — Finance juga memegang `payroll.void` |

### Task 1: Pemetaan akun pajak + daftar jenis setor (pengaturan)

**Files:** `backend/services/gl_mapping_registry.py`, `backend/config_registry.py` (sub-judul + format isi),
`backend/config_catalog_tax.py` (baru), `backend/services/tax_remittance_service.py` (baru: `daftar_jenis`),
`backend/tests_mem/test_G1B_1_fondasi.py` (baru).

**Interfaces:** `daftar_jenis(entity_id) -> [{kode, nama, akun_key, akun_label, aktif}]`; `jenis_aktif(entity_id, kode)`.

- [ ] Uji merah: kunci `pajak.*` ada, bawaan "", status pemetaan "unset"; `tax.setor_pajak_jenis` bawaan 3 baris;
      simpan global → terbaca, lapisan PT → hanya PT itu, kode kembar/akun tak dikenal → 400; `daftar_jenis` mengikuti.
- [ ] Implementasi; hijau; `verify_config_text` 0 pelanggaran. Commit.

### Task 2: Dokumen draf setor pajak + izin + registrasi koleksi

**Files:** service + `backend/routers/tax_remittances.py` (baru), `server.py`, `permissions_config.py`,
`access_modules.py`, `entity_scope.py`, `indexes.py`, `idempotency.py`, `doc_number_kinds.py`,
`scripts/verify_contract.py`, `scripts/guardrails/verify_money_idempotency.py`, `ENTITY_REGISTRY.md`, `CODEBASE_MAP.md`,
fixture menu frontend, `backend/tests_mem/test_G1B_2_draf.py`.

**Interfaces:** `GET /api/tax/remittances` (berhalaman, saring masa/jenis/status), `GET /api/tax/remittances/jenis`,
`GET /api/tax/remittances/{id}`, `POST /api/tax/remittances` (draf; kunci idempotensi → id tetap),
`PATCH /api/tax/remittances/{id}` (draf: semua isian; diposting: NTPN saja).

- [ ] Uji merah: buat draf (nomor `STP-`), isian tak sah → 400, kirim ulang kunci sama = satu draf, Semua PT → 400,
      ubah draf, peran Tanpa Acuan ber-izin → 200, Manajer Kosong → 403, dokumen PT lain → 403/404.
- [ ] Implementasi; hijau; fixture dibuat ulang; commit.

### Task 3: Posting (kontrak §1) + kewajiban per masa dari buku besar

**Files:** service, router, `posting_registry.py` (kait `_retry_cash`), `cash_ledger.py` (`REF_LABEL`),
`input_tax_service.py` (`_gl_ppn_masa` kecualikan jurnal setor), `tax_center_service.py` (`list_periods`),
`backend/tests_mem/test_G1B_3_posting.py`.

**Interfaces:** `POST /api/tax/remittances/{id}/post`; `GET /api/tax/remittances/outstanding?period=`.

- [ ] Uji merah: kunci kosong → 409 tanpa tulisan; dipetakan → satu kas, jurnal Dr hutang / Cr kas, `gl_status`
      posted; periode tertutup → 409 tanpa kas; akun nonaktif → 409 tanpa kas; jurnal dipaksa gagal → kas `failed`,
      dokumen `memposting`, tampil di Posting Gagal → ulang → `diposting`, satu jurnal; posting ulang = jawaban sama;
      kewajiban masa = kredit − debit akun di masa tanpa jurnal setor; rekap PPN tidak bergeser; kas bisa dicocokkan.
- [ ] Implementasi; hijau; commit.

### Task 4: Batal (P7)

**Files:** service, router, `backend/tests_mem/test_G1B_4_batal.py`.

**Interfaces:** `POST /api/tax/remittances/{id}/void` `{reason}`.

- [ ] Uji merah: draf batal tanpa jurnal; diposting batal → jurnal pembalik bertanggal setor, kas void, saldo kembali;
      alasan < 5 huruf → 400; kas tercocok → 409; periode tertutup → 409; pembalik gagal → tetap `diposting`;
      batal kedua → 409; peran tanpa `void` → 403 (Finance bawaan memegang `void`, K-FIN-01).
- [ ] Implementasi; hijau; commit.

### Task 5: Lampiran bukti setor

**Files:** service, router, `backend/tests_mem/test_G1B_5_lampiran.py`.

**Interfaces:** `POST /api/tax/remittances/{id}/attachments` (multipart), `GET …/attachments/{att}`, `DELETE …/{att}`.

- [ ] Uji merah: unggah di draf/diposting, unduh, hapus hanya draf, dokumen batal → 409, berkas tak sah → 400.
- [ ] Implementasi; hijau; commit.

### Task 6: Pagar kas manual

**Files:** `routers/cash.py` (satu titik), service (`kas_manual_setor_pajak`), `config_catalog_tax.py`,
`backend/tests_mem/test_G1B_6_kas_manual.py`.

- [ ] Uji merah: kas keluar "Setor PPN Oktober" / kategori "Pajak PPh 23" → 400 berpesan; kas masuk berkata sama tidak
      diubah; kategori Operasional biasa tetap jalan; daftar kata kosong di PT → pagar mati untuk PT itu saja.
- [ ] Implementasi; hijau; uji tetangga kas manual; commit.

### Task 7: Layar tab "Setor pajak" di Pusat Pajak

**Files:** `frontend/src/features/finance/tax/TaxRemittancePanel.jsx` (baru), `TaxCenterView.jsx` (tab ketiga),
`CashManagementView.jsx` (label rujukan), uji `frontend/src/features/__tests__/g1bSetorPajak.test.js`.

- [ ] Uji merah jest: tab tampil bagi pemegang `tax_remittance.view`; tombol buat mati + alasan saat Semua PT/tanpa izin;
      kartu kewajiban; form kirim berkunci; posting minta konfirmasi bernominal & PT; batal minta alasan; rincian pop-up.
- [ ] Implementasi; hijau; `verify_ui_standard`, `verify_entity_label`, `verify_custom_modals`, `verify_money_idempotency`
      tidak menambah baris untuk berkas jalur ini. Commit.

### Task 8: Laporan

- [ ] `docs/reviews/…`/laporan scratchpad, `memory/PRD.md` baris fitur. Commit dokumen.

### Perbaikan putaran 1 (tinjauan per tugas)

- I-1 / I-2 (T3): `masalah_akun` — akun hutang yang dialihkan pemetaan ulang otomatis atau akun kontrol (P10) ditolak di
  PERIKSA (409) dan ditulis di kartu kewajiban; pemetaan `pajak.*` ke akun kontrol ditolak saat disimpan.
- I-3 (T6): bawaan kata pagar kas manual = frasa setoran; spasi ganda dinormalkan.
- M-1: pagar yang sama saat pengajuan kas keluar (PKK) disetujui. M-3: setoran `memposting` diselesaikan dari kas yang
  sudah ada (`ensure_posted`), tidak lewat pembuat kas lagi. Uji `test_G1B_7_putaran1.py`.

