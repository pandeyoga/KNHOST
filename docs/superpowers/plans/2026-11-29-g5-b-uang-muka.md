# G5-B Uang muka satu paket — E7 + VB-4 + F8 + uang muka mitra makloon — Rencana Kerja

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.
> Steps use checkbox (`- [ ]`) syntax for tracking. JALUR UANG: satu tugas = satu siklus uji = commit `[G5-B] Tn …`,
> ditinjau lead per tugas.

**Goal:** Satu dokumen uang muka (UMP) dan satu buku pembantu untuk semua uang muka ke pihak pemasok: (a) uang muka ke
pemasok produk **tanpa PO/tagihan** dengan persetujuan (E7), dipotong otomatis saat membayar tagihan berikutnya pemasok
itu di PT yang sama; (b) uang muka & **jaminan** ke pemasok non-produk di akun **1-1420** (VB-4), jaminan selesai dengan
**kembali** atau **hangus**, lebih bayar tagihan biaya menjadi uang muka 1-1420; (c) uang muka ke **mitra makloon**
(O9-3) dengan dokumen yang sama, dipotong saat faktur jasa dicocokkan; (d) batas biaya kas manual (F8) di PT yang sudah
memakai tagihan biaya; (e) skrip F10 (lapor + terapkan, tidak dijalankan).

**Architecture:**
* **Kunci kolam (pool) = (PT, pihak, jenis hutang).** Jenis hutang (`ledger`) sama dengan potret `ap_ledger` tagihan:
  `usaha` (pemasok produk & mitra makloon; akun `akun_uang_muka_pemasok(PT)` = 1-1400 sampai PT pindah saldo, sesudahnya
  1-1410) atau `biaya` (pemasok non-produk; akun pemetaan `hutang.uang_muka_vendor_biaya`, bawaan **1-1420**). SATU
  pembantu `gl_service.akun_uang_muka_vendor(PT, ledger)`; jenis hutang dipotret di setiap dokumen uang muka (UMP,
  kas lebih bayar), jadi ubah jenis vendor tidak memindah dokumen lama.
* **Dokumen `supplier_prepayments` (UMP-).** draf → diajukan → disetujui → dibayar (sisa > 0 = "terbuka", 0 = "habis");
  samping: ditolak (kembali bisa diubah & diajukan), dibatalkan (sebelum bayar). Bidang `jenis` `uang_muka` | `jaminan`
  (jaminan hanya pemasok non-produk; tidak pernah dipotong otomatis). Pihak `pemasok` (`suppliers`) atau `makloon`
  (`makloons`). Persetujuan: Aturan Persetujuan `supplier_prepayment` / `supplier_prepayment.biaya` + kontrol dua orang
  `kontrol.uang_muka_pemasok_langsung` (kelompok B, bawaan 2 orang, TIDAK di daftar selalu-dua-orang — M7 a; izin putus
  sendiri & satu-satunya pemegang izin O0-1 berlaku), potret keputusan saat diajukan.
* **Pemakaian (`uang_muka_pemakaian`).** Satu catatan per pemakaian baru (potong bayar tagihan, potong faktur makloon,
  kembali, hangus): `sumber[]` (atribusi FIFO ke dokumen uang muka), `status` `dipesan` → `diterapkan` | `batal`,
  `gl_status`. Potongan kontrabon tetap di `contra_bons.deductions` (rujukan dokumen sumber).
* **Kunci kolam `uang_muka_kunci`** (versi per kolam): setiap penulis yang MENGURANGI kolam (potong bayar tagihan, potong
  faktur makloon, potongan kontrabon uang muka, kembali, hangus) menulis catatannya lebih dulu lalu menaikkan versi
  dengan tulisan bersyarat versi yang dibaca saat menilai; kalah → catatan dibatalkan, 409, tanpa uang bergerak.
* **Pembaca tunggal** `supplier_advance_service`: `_baca(PT, ledger)` (buku pembantu terjurnal + penahan, kini per
  jenis hutang dan memuat UMP, potongan tagihan, kembali, hangus), `uang_muka_tersedia(PT, pihak, ledger)` (sumber
  terjurnal FIFO − pemakaian bernama − pengembalian kasus; tanpa jaminan) dan `sisa_jaminan`.
* **Potong otomatis** di `ap_payment_service._plan_vendor_bill`: `amount` tetap NOMINAL KAS (pemanggil lama — mutasi
  bank, asisten, bayar banyak — tidak berubah kasnya); potongan bawaan = `min(tersedia, sisa − kas)` bila
  `finance.potong_uang_muka_pemasok` (bawaan ya = E7); pembayar boleh mengirim potongan lebih kecil dengan alasan wajib.
  Jurnal potongan `post_bill_advance_deduction` Dr akun hutang tagihan / Cr akun uang muka kolam, `source_id` = id
  pemakaian (unik per potongan, P4), lewat `post_durable` (Posting Gagal jenis `uang_muka_pemakaian`).

**Tech Stack:** FastAPI + Motor, pytest `backend/tests_mem` (mongomock, `-n 0`); React 18 (FormModal, KNSelect), jest.

## Spec (laporan audit sumber)

* Rancangan `docs/superpowers/specs/2026-11-29-vendor-biaya-design.md` §5.2 (akun 1-1420), §5.3 (baris lebih bayar,
  UMP non-produk, potong, kembali, hangus), §5.6, §5.8 (F8), §6 (F10), §7 baris VB-4, §8 VB-4 U1–U4.
* Rancangan `docs/superpowers/specs/2026-11-29-kartu-pihak-design.md` Bagian 3 (E7) + §8 izin, §9, §10, §13 butir 13–14.
* Gap `docs/audit/permintaan-pemilik-2026-11-29/00_RINGKASAN_GAP.md` §(c) c0 konflik 2, c1 butir 10–12, c2 butir 6, 10,
  11, 12; `08_gap_rencana_vs_prinsip.md` KF-04, DP-K7, DP-K8, DP-K9; `09_gap_kas_bank_hutang.md` DP-02, DP-07, DP-08,
  IZ-05, §4.1-4/12, §4.2; telusur `15_wip_makloon_rantai.md` N9-07 + §2.5-7.
* Keputusan pemilik (`docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md`, semua usul disetujui): **E7** ya;
  **F5** akun terpisah; **F8** ya; **F10** ya (data nyata = H3); **M7 a** longgar untuk E7; **M8** F10 dulu lalu pindah
  saldo per jenis; **M10** pemasok menagih penuh, potong saat bayar; **M20** satu akun 1-1420 untuk uang muka & jaminan;
  **M25 a** izin per jenis hutang; **O0-1** satu-satunya pemegang izin; **O5-2** batas F8 mutasi = kas manual;
  **O9-3** mitra dibayar di muka → uang muka, dipotong saat faktur.

### Cek ulang di BASIS `9fe465d`

| Butir | Keadaan di BASIS | Putusan |
|---|---|---|
| E7 dokumen UMP | tidak ada (`grep supplier_prepayment` nihil) | **berlaku** → T2, T3 |
| Akun 1-1420 / `hutang.uang_muka_vendor_biaya` | tidak ada (`gl_mapping_registry.py`, `DEFAULT_COA`) | **berlaku** → T1 |
| Lebih bayar tagihan biaya | ditolak 400 (`ap_payment_service.py:150-156`, `payment_variance_service.py:1340`) | **berlaku** → T1 |
| Kontrabon biaya potong uang muka | ditolak (`contra_bon_service.POTONGAN_BUKAN_BIAYA`) | **berlaku** → T6 |
| Potong otomatis bayar tagihan | tidak ada; hanya potongan kontrabon dari kas `ap_advance` | **berlaku** → T5 |
| Uang muka mitra makloon (N9-07) | tidak ada; tagihan jasa ber-`supplier_id` = id mitra (`makloon_order_service.py:1519`) | **berlaku** → T8 |
| Buku pembantu per jenis hutang | `_baca` hanya kolam pemasok produk, tanpa UMP (`supplier_advance_service.py:83`) | **berlaku** → T4 |
| F8 kas manual | tidak ada; mutasi bank sudah punya `kas.batas_biaya_tanpa_tagihan` (G3-E1, O5-2) | **berlaku** → T9 (satu kunci) |
| Penahan ubah jenis "sisa uang muka" | ada, dari `available_credits` + `advance_balance` (`expense_vendor_service.py:174`) — tanpa UMP, lintas PT tidak per kolam | **berlaku sebagian** → T10 |
| Refund kasus per PT (B7, 09-CC-01) | sudah (G1-A `sisa_pemasok`) | **tidak berlaku — bukti** `test_G1A_T2_refund_uang_muka_per_pt.py` (tetangga; T4 menambah pemakaian tertunda) |
| F10 skrip | tidak ada `scripts/vendor_biaya/` | **berlaku** → T10 |

## Global Constraints

* Bahasa Indonesia; LF; tanpa nama model/alat di berkas repo. Commit `[G5-B] Tn …` + trailer sesi.
* Wewenang hanya izin (`02_STANDAR.md` §3). Izin baru (empat tempat, satu commit — T2):

  | Sumber daya | Aksi | Dipakai | Bawaan |
  |---|---|---|---|
  | `supplier_prepayment` | view · create · approve · reject · pay | UMP jenis hutang **usaha** (pemasok produk & mitra makloon): daftar/rincian, buat/ubah/ajukan/batal, setujui, tolak, bayar & kembali | admin, manager (finance lewat K-FIN-01) |
  | `expense_bill` (ada) | view · create · approve · reject · pay | UMP jenis hutang **biaya** (pemasok non-produk) — M25 a: izin per jenis hutang | (ada) |
  | `putus_sendiri.uang_muka_pemasok_langsung` | — | otomatis dari aksi kontrol baru (G2-C1) | admin |

  Router: `require_any_permission` atas pasangan kedua jenis sebagai pernyataan pertama (Z1); layanan menegakkan pasangan
  jenis hutang dokumen (403 berkalimat, pola G4-C T7).
* Pengaturan baru (registry; `permission=("settings","manage")`, `scopes`, `bertanggal` ditulis):

  | Kunci | Tipe | Bawaan | Lingkup | Bertanggal |
  |---|---|---|---|---|
  | `finance.potong_uang_muka_pemasok` | bool | ya (keputusan E7) | global, entity | tidak |
  | `kontrol.uang_muka_pemasok_langsung.min_orang` | enum 1·2 | 2 (rancangan E7 "dengan persetujuan"; longgar M7 a lewat izin putus sendiri/O0-1) | global, entity | tidak |
  | `kontrol.uang_muka_pemasok_langsung.batas_nominal` | money | 0 | global, entity | tidak |

  F8 memakai kunci yang ADA `kas.batas_biaya_tanpa_tagihan` (G3-E1; O5-2 "sama dengan kas manual"; D1 satu angka satu
  pemilik); teks bantuan & `consumers` diperbarui, bawaan tetap 0 = tanpa batas.
* Akun (H4): `hutang.uang_muka_vendor_biaya` bawaan **1-1420 Uang Muka & Jaminan Vendor Biaya** (disebut rancangan §5.2,
  disetujui M20), akun kontrol `uang_muka_vendor_biaya`. Akun beban hangus = PILIHAN pengguna (akun beban aktif PT, sama
  dengan baris tagihan biaya) — tidak ada akun yang ditebak. Mitra makloon = jenis hutang usaha (hutang jasanya 2-1100),
  jadi uang mukanya di akun uang muka pemasok yang sudah ada.
* UMP ke pemasok non-produk hanya di PT yang menyalakan `tagihan_biaya.aktif` (akun 1-1420 hidup bersama Hutang Biaya;
  H5 — tidak ada sakelar yang dinyalakan). E7 produk/makloon tidak bersakelar baru (keputusan E7 ya; potong otomatis
  bawaan ya).
* Kontrak posting `02` §1 di setiap aksi uang: PERIKSA (izin, PT dokumen, status, periode tanggal dokumen, rekening PT,
  akun aktif, sisa) tanpa tulisan → NIAT → EFEK bersyarat → JURNAL `post_durable`/`post_cash_durable` → SELESAI.
  Pelajaran jalur uang: menilai-lalu-menulis ATAS dokumen yang diklaim (saga) atau satu tulisan bersyarat berversi; ubah
  draf/lampiran menolak dokumen yang sedang diklaim; batal memakai klaim + PERIKSA pembalik sebelum klaim; pintu "bayar
  lalu tautkan" mengklaim baris mutasi (`bank_recon_service.klaim_bayar_dari_mutasi`) sebelum uang bergerak.
* Isian uang baru di `nominal_registry` kelompok `hutang` (JALUR, PAPAN_SETUJU).
* Uji hemat: berkas uji baru + tetangga, `-n 0`, tanpa suite penuh, tanpa gate.

## Peta dampak

| Fitur / data | Status | Perubahan | Uji |
|---|---|---|---|
| Bayar tagihan (`ap_payment_service`) | ikut berubah | potongan uang muka otomatis + alasan; potongan saja (kas 0); lebih bayar tagihan biaya → 1-1420 | T5 U1–U7, T1 U3 |
| Bayar banyak tagihan, bayar dari mutasi, kartu asisten bayar | ikut (tanpa ubah) | kas tetap = `amount`; potongan hanya mengisi sisa ruang | T5 U5 |
| Kontrabon (`contra_bon_service`) | ikut berubah | `available_credits` memuat UMP & kasus per jenis hutang; kontrabon biaya boleh potong uang muka (1-1420); kunci kolam | T6 |
| Selisih bayar (`payment_variance_service.decide_bill`) | ikut berubah | "jadi uang muka" untuk tagihan biaya → 1-1420 | T1 U4 |
| Kasus refund pemasok (`finance_case_actions`) | ikut (pembaca) | `sisa_pemasok` dikurangi pemakaian & potongan kontrabon tertunda; non-produk tetap pagar (pakai "Kembalikan" di UMP) | T4 U5 |
| Pindah saldo uang muka pemasok KB-4 (`supplier_advance_cutover_service`) | ikut berubah | kolam usaha saja; sumber UMP/potongan tagihan/kembali dihitung; penahan UMP & pemakaian gagal; jurnal UMP dikenali `jurnal_uang_muka_pemasok` | T4 U1–U3 |
| Uang muka terbuka + butir tutup buku `uang_muka_cocok` | ikut berubah | baris akun 1-1420 vs buku pembantu biaya; butir tutup buku memuatnya | T4 U4 |
| Posting Gagal (`posting_registry.KINDS`) | ikut berubah | jenis baru `uang_muka_pemakaian`; kas UMP = Transaksi Kas | T5 U6 |
| Pusat Persetujuan (`approval_backlog_service`, `approval_kinds`, INV-APPR-01) | ikut berubah | antrean `supplier_prepayment` (dua jenis aturan) | T2 U5 |
| Makloon faktur jasa (`makloon_ap_service.match_invoice`) | ikut berubah | potong uang muka mitra sesudah faktur cocok | T8 |
| Kas manual (`routers/cash.py`, `cash_out_request_service`, `ai_cards`) | ikut berubah | batas F8 di PT tagihan biaya aktif | T9 |
| Ubah jenis vendor (`expense_vendor_service.penahan_ubah_jenis`) + F10 | ikut berubah | penahan sisa uang muka per kolam semua PT (termasuk UMP & jaminan) | T10 |
| Kartu pemasok G4-A/G5-A (`party_card`, `supplier_card_lists`) | tidak disentuh (G5-A) | pembayaran potongan tampil "non-kas" lewat metode `uang_muka:deduction` (sudah dikenali); daftar UMP di kartu → catatan untuk lead | — |
| Tanya KN | tidak berubah | tidak ada metrik uang muka pemasok di katalog | — |
| Nominal (G3-C) | ikut berubah | `/api/supplier-prepayments*` + antrean → `hutang` | T2 U6 |

## Task 1: Akun 1-1420 + pembantu akun uang muka per jenis hutang + lebih bayar tagihan biaya

**Files:** `backend/services/gl_mapping_registry.py`, `backend/services/gl_service.py`, `backend/services/ap_payment_service.py`,
`backend/services/payment_variance_service.py`, uji `backend/tests_mem/test_G5B_T1_akun_uang_muka.py`.

**Interfaces:** `gl_service.ledger_uang_muka(pihak_doc) -> "usaha"|"biaya"`; `async akun_uang_muka_vendor(entity_id,
ledger) -> str`; `_lawan_kas_keluar` untuk `ap_advance` membaca jenis hutang kas (`uang_muka_ledger`) / tagihan.

- [ ] Uji merah: pemetaan `hutang.uang_muka_vendor_biaya` = 1-1420 (kontrol), `AKUN_TERPISAH` tiga pasangan; pembantu
  usaha = 1-1400/1-1410 (sebelum/sesudah pindah), biaya = 1-1420 / pemetaan PT; bayar tagihan biaya Rp 777.000 dengan
  Rp 800.000 + keputusan "jadi uang muka" → kas lebih 23.000 Dr 1-1420; selisih bayar `ap_advance` tagihan biaya diterima.
- [ ] Implementasi; hijau; tetangga `test_G4C_T7_bayar_kontrabon.py` (uji lebih bayar 400 diganti sesuai keputusan),
  `test_KB4_1_fondasi.py`, `test_PK05_*`.
- [ ] Commit `[G5-B] T1 …`.

## Task 2: Dokumen UMP — draf, ajukan, setujui, tolak, batal + izin + kontrol + antrean

**Files:** `backend/services/supplier_prepayment_service.py` (baru), `backend/routers/supplier_prepayments.py` (baru),
`backend/server.py`/registrasi router, `backend/kontrol_aksi.py`, `backend/config_catalog_kontrol.py`,
`backend/config_catalog_finance.py`, `backend/permissions_config.py`, `backend/access_modules.py`, `backend/approval_kinds.py`,
`backend/services/approval_backlog_service.py`, `backend/idempotency.py`, `backend/nominal_registry.py`, indeks,
uji `test_G5B_T2_dokumen_ump.py` (+ hitungan `test_KFT1_izin_pengaturan.py`, `test_PRT9_izin_bawaan.py`).

- [ ] Uji merah: buat draf (PT sesi, pihak pemasok/makloon/non-produk; alasan wajib; nominal > 0; jaminan hanya
  non-produk; non-produk di PT tagihan biaya mati → 409); ubah draf; ajukan memotret kontrol; setujui oleh pengaju → 403
  (bawaan 2 orang) kecuali izin putus sendiri; orang lain → disetujui; tolak beralasan; batal sebelum bayar; izin per jenis
  hutang (Tanpa Acuan + izin → 200, Manajer Kosong → 403; `supplier_prepayment` tidak membuka UMP biaya); antrean Pusat
  Persetujuan; nominal disamarkan tanpa `nominal.hutang`.
- [ ] Implementasi; hijau; `verify_approval_queues`, `verify_config_text`, `verify_config_convention`.
- [ ] Commit `[G5-B] T2 …`.

## Task 3: Bayar UMP (kas keluar + jurnal Dr akun uang muka / Cr kas)

**Files:** `supplier_prepayment_service.py`, router, `gl_service._lawan_kas_keluar`/`_cash_out_contra`, `cash_ledger.REF_LABEL`,
uji `test_G5B_T3_bayar_ump.py`.

- [ ] Uji merah: bayar disetujui Rp 2.000.000 → kas keluar ber-id tetap, jurnal Dr 1-1420 (biaya) / Dr 1-1400 (usaha
  PT belum pindah) / Cr kas; status dibayar, sisa = nominal; periode tertutup → 409 tanpa tulisan; rekening PT lain → 409;
  jurnal dipaksa gagal → kas `failed` + UMP `gl_status failed`, ulang → satu kas satu jurnal; bayar ulang kunci sama =
  satu kas; bayar dari mutasi mengklaim baris lebih dulu; pemasok produk `advance_balance` +.
- [ ] Implementasi; hijau. Commit `[G5-B] T3 …`.

## Task 4: Buku pembantu per jenis hutang + pembaca tersedia + penahan + uang muka terbuka

**Files:** `backend/services/supplier_advance_service.py`, `gl_service.jurnal_uang_muka_pemasok`,
`backend/services/closing_checklist.py`, `frontend/src/features/finance/cutover/uangMukaPemasokShared.js`,
uji `test_G5B_T4_buku_pembantu.py`.

- [ ] Uji merah: buku pembantu usaha memuat UMP dibayar (+), potongan tagihan (−), kembali (−); kolam biaya terpisah;
  UMP terbayar jurnal gagal = penahan pindah saldo; `uang_muka_tersedia` FIFO tanpa jaminan, dikurangi potongan kontrabon
  & pemakaian dipesan & refund kasus; uang muka terbuka memuat baris 1-1420; `sisa_pemasok` mengurangi pemakaian dipesan.
- [ ] Implementasi; hijau; tetangga `test_KB4_3_*`, `test_KB4_4*_layar_server.py`, `test_G1A_T2_*`. Commit `[G5-B] T4 …`.

## Task 5: Potong otomatis saat bayar tagihan

**Files:** `ap_payment_service.py`, `routers/vendor_bills.py` (isian bayar + pratinjau), `gl_service.post_bill_advance_deduction`,
`posting_registry.KINDS`, `supplier_advance_service` (kunci kolam & pemakaian), `config_catalog_finance.py`,
`frontend/src/features/finance/payments/PaySupplierModal.jsx`, uji `test_G5B_T5_potong_bayar.py` + jest.

- [ ] Uji merah (hitungan tangan): UMP Rp 2.000.000 dibayar; tagihan Rp 1.500.000; bayar kas 0 + potongan 1.500.000 →
  Dr 2-1100 / Cr 1-1400 1.500.000, tagihan lunas, sisa UMP 500.000; tagihan berikut Rp 1.000.000 dibayar kas 500.000 tanpa
  isian potongan → potongan otomatis 500.000; potongan diturunkan tanpa alasan → 400; pengaturan mati → tanpa potongan;
  PT lain / pihak lain tidak terpotong; jaminan tidak terpotong; kunci kolam berubah → 409 tanpa kas; jurnal potongan
  gagal → Posting Gagal `uang_muka_pemakaian` → ulang = satu jurnal; kirim ulang kunci sama = satu pemakaian.
- [ ] Implementasi + layar (baris "Dipotong uang muka", alasan saat diturunkan, konfirmasi menyebut nominal & PT).
- [ ] Commit `[G5-B] T5 …`.

## Task 6: Kontrabon memakai uang muka per jenis hutang

**Files:** `contra_bon_service.py` (`available_credits`, `add_deduction`), `gl_service.post_contra_bon_deduction`,
uji `test_G5B_T6_kontrabon.py`; tetangga `test_G4C_T7_*`, `test_G4C_R2_kontrabon_per_jenis.py`.

- [ ] Uji merah: kontrabon usaha menawarkan UMP terbayar; kontrabon biaya menawarkan UMP biaya (bukan jaminan); potongan
  kontrabon biaya → Dr 2-1120 / Cr 1-1420; UMP yang sudah dipotong tagihan tidak ditawarkan lagi; kunci kolam.
- [ ] Implementasi; hijau. Commit `[G5-B] T6 …`.

## Task 7: Kembali (kas masuk) dan hangus (jaminan) dari UMP

**Files:** `supplier_prepayment_service.py`, router, uji `test_G5B_T7_kembali_hangus.py`.

- [ ] Uji merah: jaminan Rp 3.000.000 dibayar; kembali 1.000.000 → Dr kas / Cr 1-1420; hangus 2.000.000 ke akun beban
  pilihan → Dr beban / Cr 1-1420; sisa jaminan 0; melebihi sisa → 400; periode tertutup → 409 tanpa tulisan; akun beban
  bukan beban → 400; kontrol `tagihan_biaya` di atas batas → pembuat jaminan ditolak; uang muka biasa juga bisa kembali.
- [ ] Implementasi; hijau. Commit `[G5-B] T7 …`.

## Task 8: Uang muka mitra makloon, dipotong saat faktur jasa

**Files:** `makloon_ap_service.match_invoice`, `supplier_prepayment_service.py` (pihak makloon), uji
`test_G5B_T8_makloon.py`; tetangga uji `match_invoice` (MP-T4b).

- [ ] Uji merah: UMP ke mitra makloon Rp 1.000.000 dibayar; faktur jasa Rp 600.000 + PPN 66.000 dicocokkan → tagihan
  terposting, potongan 666.000 otomatis (Dr 2-1100 / Cr uang muka pemasok), sisa UMP 334.000, tagihan lunas; pengaturan
  mati → tanpa potongan; mitra lain tidak terpotong.
- [ ] Implementasi; hijau. Commit `[G5-B] T8 …`.

## Task 9: F8 batas biaya kas manual

**Files:** `cash_ledger.py` (`batas_biaya_kas_manual`), `routers/cash.py`, `cash_out_request_service.py`, `ai_cards.py`,
`config_catalog_bank.py` (teks kunci), layar kas manual (catatan batas), uji `test_G5B_T9_f8.py`.

- [ ] Uji merah: batas Rp 500.000 di PT tagihan biaya aktif: kas keluar Operasional 499.000 lolos, 600.000 → 409
  berkalimat; kartu Asisten sama; PT tagihan biaya mati tidak terpengaruh; kategori bukan beban (Prive, setoran) & kas
  masuk tidak terpengaruh; pengajuan PKK yang disetujui sesudah batas diturunkan ikut ditolak.
- [ ] Implementasi; hijau. Commit `[G5-B] T9 …`.

## Task 10: F10 skrip lapor + terapkan, penahan ubah jenis

**Files:** `scripts/vendor_biaya/usulan_jenis_vendor.py`, `scripts/vendor_biaya/terapkan_jenis_vendor.py`,
`scripts/vendor_biaya/cek_vendor_nonproduk_vps.js`, `expense_vendor_service.penahan_ubah_jenis`, uji
`test_G5B_T10_f10.py`.

- [ ] Uji merah: lapor tidak menulis apa pun (jumlah dokumen semua koleksi sama); usulan non_produk/periksa/tetap;
  penahan (PO terbuka, kontrabon, nota debit, sisa uang muka/UMP/jaminan, voucher landed cost terbuka); terapkan
  uji-kering bawaan; `--apply` menolak baris berpenahan dan menulis `vendor_kind`, `entity_id="all"`, jejak.
- [ ] Implementasi; hijau. Commit `[G5-B] T10 …`.

## Task 11: Layar UMP + dokumen

**Files:** `frontend/src/features/finance/ap/` (daftar & form UMP di Hutang per Pemasok, aksi), `apPartyApi.js`,
`ENTITY_REGISTRY.md`, `memory/PRD.md`, `docs/KN_32_GLOSARIUM_BAHASA_ANTARMUKA.md`, uji jest.

- [ ] Uji jest merah: tombol "Beri uang muka" hanya dengan izin; form menolak tanpa alasan; daftar UMP & aksi
  ajukan/setujui/bayar mengikuti izin per jenis hutang; konfirmasi menyebut nominal & PT.
- [ ] Implementasi; `verify_ui_standard` tanpa baris baru untuk berkas saya; `verify_custom_modals`.
- [ ] Commit `[G5-B] T11 …`.

## Review Focus

* Kunci kolam + tulisan bersyarat: tidak ada pemakaian yang melebihi tersedia (mongomock tidak membuktikan bersamaan —
  ditulis "belum teruji di MongoDB asli").
* Akun selalu dari pembantu (INV-UMP-01 / INV-HB-01 tidak bertambah pelanggaran).
* Pemanggil lama bayar tagihan: kas tidak berubah.
* Buku pembantu = saldo akun per kolam sesudah semua langkah (hitungan tangan di laporan).
