# G4-B "Paket kecil sisa jawaban: D2, D3, D6, B5, B12" — Rencana Kerja

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Lima jawaban pemilik 29 Nov yang masih tertunda dibangun: Lapor Bayar bisa "Terima + kelebihan jadi titipan"
(D2) dan melarang pelapor menerima laporannya sendiri menurut aturan empat mata (D3); SO berlangkah harga khusus tampil
di satu antrean Meja Saya (D6); Finance menetapkan rekening kas lama tanpa rekening lewat layar kecil (B5); peran
ber-Akuntansi tanpa Kas & Bank sampai ke "Akun per rekening" dari menu Akuntansi (B12).

**Architecture:**
- **D2** — mekanisme titipan yang sudah ada dipakai apa adanya: kwitansi AR bernominal penuh laporan, dialokasikan
  sebesar sisa tagihan pesanan; sisa tak teralokasi masuk titipan pelanggan (`customers.deposit_balance`, jurnal kwitansi
  Cr 2-1400 di PT pesanan) dan keputusan selisih `deposit` (dokumen SLB-, alasan `customer_overtransfer`) menjadi
  jejaknya. Laporan di atas sisa boleh dibuat bila pelapor mengonfirmasi (409 `lebih_sisa` → kirim ulang
  `lebih_sisa_dikonfirmasi`). Terima biasa tetap 409 pemandu untuk laporan di atas sisa.
- **D3** — aksi kontrol baru `lapor_bayar` di `kontrol_aksi.py` (bawaan DUA orang — keputusan pemilik D3, kelompok B
  seperti `pindah_saldo_kas`; tidak masuk daftar selalu-dua-orang → izin `putus_sendiri.lapor_bayar` bawaan Admin dan
  aturan satu-satunya pemegang `payment_report.decide` berlaku, M7 a + O0-1). Potret keputusan disimpan saat laporan
  dibuat; Terima memanggil `dual_control.tolak_bila_pelaku_sama` sebelum klaim. Daftar laporan membawa penilaian
  `terima_kontrol` supaya tombol mati dengan alasan.
- **D6** — `role_desk_service`: harga khusus per pesanan yang langkahnya ada di baris "SO menunggu ACC" yang SAMA-SAMA
  terlihat pelaku tidak digandakan di antrean "Harga khusus" (kecuali pelaku hanya bisa memutusnya lewat pintu harga
  khusus). Saringan memakai predikat tampil antrean yang sama dengan `role_desk` (tata letak bawaan → `ME`, rakit →
  `KERJA_ME`).
- **B5** — `bank_service`: daftar keadaan ambigu per (PT, jenis kas) + penetapan manual ke rekening pilihan Finance (tanpa
  jurnal, aturan aman `_pembalik_tetap` yang sama dengan penetapan otomatis). Rute di `routers/bank.py`; panel kecil di
  Kas & Bank › Rekening & Saldo.
- **B12** — tab "Akun per Rekening" di Akuntansi › Buku Besar (view yang sama `kas-per-rekening`, syarat server tetap
  `accounting.manage`); `navigationConfig.hubForView` memilih hub menu yang sedang dibuka bila view ada di dua hub.

**Tech Stack:** FastAPI + Motor (`backend/tests_mem`, mongomock, `-n 0`); React 18 + Jest/RTL.

**Spec (laporan audit sumber):** `docs/audit/permintaan-pemilik-2026-11-29/10_gap_penjualan_piutang.md` BR-08 (D2), BR-09
+ DP-09 (D3), BR-10 (D6), DP-01 (titipan per PT — konteks); `09_gap_kas_bank_hutang.md` BR-04 (B5), BR-06 (B12);
`docs/superpowers/plans/2026-11-25-lapor-bayar-cbd-hasil.md` §5 butir 2 & 4; `2026-11-28-meja-gelombang-3-hasil.md` §5
butir 4; rancangan `docs/superpowers/specs/2026-11-25-lapor-bayar-cbd-design.md`,
`…/2026-11-27-kas-bank-1-rekening-pindah-dana-design.md`.

**Keputusan pemilik** (`docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md`): D2 ya · D3 ya · D6 ya, satu tempat ·
B5 Finance memilih per PT, layar penetapan kecil, sampai ditetapkan opname/isi ulang jenis itu tertahan · B12 ya ·
M7 (a) longgar untuk D3 · O0-1 aturan jumlah pemegang izin · M3 tunai belum disetor tidak membuka tahan · M1 titipan per
PT (belum dibangun: paket Kartu Bagian 2).

## Cek ulang di HEAD `c5c7411`

| Butir | Bukti | Status |
|---|---|---|
| D2 | `payment_report_service._periksa_sisa` (create & terima) 409 `PESAN_LEBIH_SISA`; tidak ada jalur titipan | berlaku |
| D3 | `terima` tidak membandingkan `created_by` dengan pemutus; `kontrol_aksi.KONTROL_AKSI` tanpa aksi Lapor Bayar | berlaku |
| D6 | `role_desk_service.manager_queues` membangun `so_acc` dan `harga_khusus` dari koleksi berbeda tanpa saringan bersama | berlaku |
| B5 | penetapan hanya otomatis (`bank_service.tetapkan_kas_tanpa_rekening` dari create/update rekening); tidak ada rute | berlaku |
| B5 (tertahan) | `bank_service.pesan_saldo_belum_pasti` dipanggil `cash_count_service.buat` dan `petty_float_service` (uji `test_KB3_5_U8`) | sudah ada — dipakai |
| B12 | `kas-per-rekening` tab tersembunyi hub `cash-bank`; `resolveDirectTarget` butuh saudara terlihat di hub itu → peran Akuntansi-saja `null` | berlaku |

## Global Constraints

- Wewenang hanya dari izin; kontrol dua orang lewat `dual_control` (tidak ada `role ==` baru; penjaga INV-ROLE-03).
- Tidak ada jurnal baru: D2 memakai jurnal kwitansi yang ada; B5 tanpa jurnal. Penetapan kas lama di PT yang sudah
  memakai akun per rekening (kas pra-penanda) butuh jurnal pindah akun yang tidak disebut keputusan → **H4, ditahan**:
  layar menampilkannya sebagai "tidak bisa ditetapkan di sini" dengan alasan.
- Isian uang baru di respons terdaftar di `nominal_registry` (D2 `sisa_tagihan`/`lebih_bayar` di jalur `/api/sales-orders`
  berpola uang = kelompok harga jual; B5 `bersih` = kelompok kas & bank `rencana`, jalur baru).
- Tidak menyentuh: kartu pihak, `vendor_bill*`, makloon, tugas/"Penjualan Saya", `cash_count_service.py`, `deploy/`,
  `middleware/`, RFID.
- Data nyata: tidak ada migrasi. Izin `putus_sendiri.lapor_bayar` lewat jalur bawaan (`sync_permission_modules`).

## Review Focus

1. **D2 angka:** kwitansi = nominal laporan; alokasi = sisa tagihan sebelum klaim (dihitung ulang dari pesanan); kelebihan
   = nominal − alokasi; pesanan lunas (sisa ≤ Rp 0,01) → 409, tidak pernah alokasi otomatis FIFO ke pesanan lain.
2. **D2 jejak:** keputusan `deposit` (SLB-) per kwitansi; gagal memutus (mis. kontrol pengurang piutang) tidak membatalkan
   uang — kwitansi masuk antrean Selisih Bayar seperti hari ini.
3. **D3 urutan:** pemeriksaan empat mata SESUDAH pemeriksaan tanpa tulisan lain dan SEBELUM klaim; Tolak tidak dijaga
   (tanpa uang, keputusan pelaksana); pelaku sistem mutasi bank (F1) bukan pelapor.
4. **D6:** baris hanya dibuang bila baris SO yang sama tampil bagi pelaku DAN pelaku bisa memutus langkah harga khusus itu
   dari baris SO (atau tidak bisa memutusnya sama sekali).
5. **B5:** hanya rekening aktif PT itu berjenis kas yang sama; tulis bersyarat `account_id` masih kosong; hasil = saldo
   rekening terpilih bertambah bersih kas lama, buku besar tidak berubah, opname/isi ulang terbuka lagi.

## Peta dampak

| Fitur / data | Status | Perubahan / uji |
|---|---|---|
| Lapor Bayar buat (`create_report`, dialog HP/desktop) | ikut berubah | > sisa → 409 `lebih_sisa` berkalimat; konfirmasi → laporan `lebih_sisa_saat_lapor`; uji |
| Lapor Bayar Terima biasa | ikut berubah | > sisa tetap 409, pesan menunjuk tombol baru; uji lama R10-b diperbarui kalimatnya |
| Lapor Bayar Tolak | cukup diverifikasi | laporan di atas sisa tetap bisa ditolak; pelapor boleh menolak laporannya sendiri |
| Kwitansi AR (`create_receipt`), titipan (`deposit_balance`), keputusan selisih | cukup diverifikasi (dipakai) | alokasi eksplisit = sisa; `unapplied` → titipan; keputusan `deposit` |
| Tahan bayar / lepas gudang (`buka_tahan_bayar`, dasar terverifikasi, M3) | cukup diverifikasi | hanya bagian teralokasi yang menutup kekurangan; titipan tidak membuka tahan pesanan mana pun |
| F1 kwitansi otomatis mutasi bank (`bank_auto_receipt_service`) | tidak diubah | laporan lebih sisa → kartu `nominal_beda` seperti hari ini; Finance memakai tombol di layar Lapor Bayar; pelaku sistem tidak terkena D3 |
| Meja Keuangan antrean `lapor_bayar` (panel `PayReportQueuePanel`) | ikut berubah (lewat `PayReportList`) | tombol titipan & tombol Terima mati beralasan empat mata; uji jest |
| Kontrol dua orang (tab Pengaturan, registry, KF-T6/KF-T1/G2-C1 hitungan) | ikut berubah | +1 aksi, +2 kunci `kontrol.lapor_bayar.*`; uji hitungan diperbarui |
| Izin `putus_sendiri.*` (editor peran, PR-T9) | ikut berubah otomatis | +1 aksi `lapor_bayar` bawaan Admin (`G2C1_DEFAULT_PAIRS` dibaca dinamis) |
| Jejak persetujuan (`approval_matrix_log`) | ikut berubah | putus sendiri Lapor Bayar tercatat (izin / satu-satunya pemegang) |
| Meja Saya `so_acc` / `harga_khusus` | ikut berubah | dedup D6; hitungan antrean; uji peran bawaan & kustom |
| Pusat Persetujuan, notifikasi giliran | tidak diubah | antrean server lain; D6 hanya Meja Saya |
| Rekening & Saldo, opname kas, isi ulang dana tetap (B5) | ikut berubah | panel penetapan; sesudah penetapan opname/isi ulang berjalan; uji |
| Pindah saldo kas per rekening (cutover) | cukup diverifikasi | kas lama yang ditetapkan sebelum pindah saldo ikut rekening tunggalnya (aturan yang ada) |
| Navigasi Akuntansi (B12), jangkauan peran, menu kustom | ikut berubah | tab Buku Besar ketiga; uji navAccess/mnt1/roleReach |

## Pengaturan & izin baru

| Kunci / izin | Tipe | Bawaan | Izin pengubah | Lingkup | Bertanggal |
|---|---|---|---|---|---|
| `kontrol.lapor_bayar.min_orang` | enum 1·2 | **2** (keputusan D3) | `settings.manage` | global, PT | tidak |
| `kontrol.lapor_bayar.batas_nominal` | money | 0 | `settings.manage` | global, PT | tidak |
| izin `putus_sendiri.lapor_bayar` | — | Admin | — | — | — |

---

### Task 1: D2 — "Terima + kelebihan jadi titipan" di Lapor Bayar

**Files:**
- Modify: `backend/services/payment_report_service.py` (`create_report`, `terima`, `isi_kwitansi`, `list_for_order`)
- Modify: `backend/routers/payment_reports.py` (`LaporBayarIn.lebih_sisa_dikonfirmasi`, body Terima, daftar)
- Modify: `frontend/src/features/orders/payReport/payReportApi.js`, `PayReportList.jsx`, `LaporBayarDialog.jsx`
- Modify (uji lama kalimat R10-b): `backend/tests_mem/test_LB4_putus.py`
- Test: `backend/tests_mem/test_G4B_T1_kelebihan_titipan.py`, `frontend/src/features/__tests__/g4bLaporBayar.test.js`

**Interfaces:**
```python
PESAN_LEBIH_SISA_LAPOR  # 409 detail {"code": "lebih_sisa", "message": …} saat buat tanpa konfirmasi
async def terima(report, order, actor, *, bank_line=None, kelebihan_titipan: bool = False) -> {
    report, receipt_number, released, waiting_bank, kelebihan_titipan: float}
POST /api/payment-reports/{id}/terima  body opsional {"kelebihan_titipan": bool}
GET /api/sales-orders/{id}/payment-reports → items[*]: sisa_tagihan, lebih_bayar, ada_kelebihan
```

- [ ] Uji (hitung tangan di berkas): U1 lapor 1.200.000 untuk CBD 1.000.000 tanpa konfirmasi → 409 `lebih_sisa`; dengan
      konfirmasi → laporan; U2 Terima biasa → 409 pemandu, tanpa klaim; U3 Terima + titipan → kwitansi 1.200.000,
      alokasi 1.000.000, titipan +200.000, keputusan `deposit` berjejak, jurnal Dr 1-1100 / Cr 2-1400 1.200.000,
      pesanan lepas; U4 multi-laporan: A 600.000 diterima biasa, B 600.000 → titipan 200.000; U5 DP50 (wajib 500.000)
      laporan 1.200.000 → lunas penuh + titipan 200.000; U6 Tolak laporan di atas sisa → 200; U7 pesanan lunas →
      409 tanpa kwitansi; U8 kirim ulang kunci sama = satu kwitansi; U9 daftar memuat `sisa_tagihan`/`lebih_bayar`.
- [ ] MERAH di kode lama.
- [ ] Implementasi layanan + router; uji lama R10-b diperbarui (kalimat, alasan di komentar).
- [ ] Layar: konfirmasi kelebihan di dialog; baris laporan di atas sisa menampilkan sisa & kelebihan + tombol
      "Terima + kelebihan jadi titipan" (Terima biasa disembunyikan untuk baris itu); uji jest.
- [ ] HIJAU (LB3/LB4/LB5 + F1 tetangga); commit `[G4-B] T1 D2 Terima + kelebihan jadi titipan`.

### Task 2: D3 — Pelapor tidak menerima laporannya sendiri (empat mata, O0-1, M7 a)

**Files:**
- Modify: `backend/kontrol_aksi.py` (+ `lapor_bayar`), `backend/config_catalog_kontrol.py` (`_TITIK`, `_IZIN`,
  `_SUB_JUDUL`, bertanggal eksplisit untuk aksi baru)
- Modify: `backend/services/payment_report_service.py` (potret saat buat; periksa sebelum klaim di `terima`; daftar
  `terima_kontrol`), `backend/routers/payment_reports.py` (pelaku ke daftar)
- Modify: `frontend/src/features/orders/payReport/PayReportList.jsx`
- Modify (hitungan): `backend/tests_mem/test_KFT6_kontrol.py`, `test_KFT1_izin_pengaturan.py`
- Test: `backend/tests_mem/test_G4B_T2_empat_mata.py`, jest `g4bLaporBayar.test.js`

- [ ] Uji: U1 Finance melapor + menerima sendiri (ada pemegang `payment_report.decide` lain di PT) → 403 kalimat baku,
      laporan tetap `menunggu`; U2 Finance lain → 200; U3 Admin pelapor-penerima → 200 + jejak "izin putus sendiri";
      U4 satu-satunya pemegang izin di PT → 200 + jejak "satu-satunya pemegang"; U5 PT diatur 1 orang → 200, PT lain
      tetap 403; U6 potret: laporan dibuat saat "2" lalu diubah "1" → tetap 403; U7 daftar `terima_kontrol`; U8 Tolak
      laporan sendiri → 200; U9 katalog: bawaan "2", tidak di daftar selalu-dua-orang, `putus_sendiri.lapor_bayar`
      Admin; U10 tambahan Terima + titipan juga dijaga.
- [ ] MERAH; implementasi; hitungan KF-T6 (47 aksi, 29 bernominal, 80 kunci) & KF-T1 (+2) dengan komentar alasan.
- [ ] Layar: tombol Terima/Terima + titipan mati + alasan dari server; uji jest.
- [ ] HIJAU (+ G2C1_T1..T3, PRT9, LB4); commit `[G4-B] T2 D3 empat mata Lapor Bayar`.

### Task 3: D6 — SO berlangkah harga khusus di satu antrean Meja Saya

**Files:**
- Modify: `backend/services/role_desk_service.py` (`manager_queues` menandai baris, `role_desk` menyaring)
- Test: `backend/tests_mem/test_G4B_T3_satu_antrean.py`

- [ ] Uji: U1 Manajer: SO menunggu ACC + harga khusus per pesanan → hanya di `so_acc` (hitungan `harga_khusus` turun);
      harga langganan & harga khusus untuk SO yang tidak menunggu ACC tetap; U2 peran kustom tanpa `order.view` (hanya
      harga khusus) → tetap di `harga_khusus`; U3 peran kustom yang hanya bisa memutus lewat pintu harga khusus →
      tetap; U4 tata letak rakit sama.
- [ ] MERAH; implementasi; HIJAU (+ MEJA_G3, G2C2_T3, G3A_T1); commit `[G4-B] T3 D6 harga khusus satu antrean`.

### Task 4: B5 — Layar penetapan kas lama tanpa rekening

**Files:**
- Modify: `backend/services/bank_service.py` (`kas_lama_ambigu`, `tetapkan_kas_lama_pilihan`)
- Modify: `backend/routers/bank.py` (`GET /bank-accounts/kas-lama`, `POST /bank-accounts/kas-lama/tetapkan`)
- Modify: `backend/nominal_registry.py` (jenis `kas_lama`, jalur)
- Create: `frontend/src/features/finance/KasLamaPanel.jsx`; Modify: `BankAccountsView.jsx`
- Test: `backend/tests_mem/test_G4B_T4_kas_lama.py`, jest `g4bKasLama.test.js`

- [ ] Uji: U1 daftar ambigu (2 rekening kas kecil + 3 kas lama bersih 7.750.000) → satu butir, dua pilihan rekening;
      U2 tetapkan ke rekening kedua → saldo rekening itu +7.750.000, buku besar sama, jejak; opname & isi ulang terbuka;
      U3 rekening PT lain / jenis lain / nonaktif → 400; U4 ulang → 409 "tidak ada kas lama"; U5 tanpa
      `cash.configure` → 403; peran Tanpa Acuan berizin → 200; U6 PT mode akun per rekening: kas pra-penanda tidak
      ditetapkan (ditahan H4) dan dilaporkan; U7 lingkup PT (403 PT lain).
- [ ] MERAH; implementasi; layar + jest; penjaga UI tanpa baris baru.
- [ ] HIJAU (+ KB3_5); commit `[G4-B] T4 B5 penetapan kas lama`.

### Task 5: B12 — Jalan ke "Akun per rekening" dari menu Akuntansi

**Files:**
- Modify: `frontend/src/config/hubTabs.js` (tab Buku Besar), `navigationConfig.js` (`hubForView` hub menu aktif),
  `App.js` (meneruskan menu aktif), `navMeta.js` (bila perlu)
- Modify (uji lama): `frontend/src/config/__tests__/navAccess.test.js`, `mnt1MenuKeuangan.test.js`
- Test: `frontend/src/config/__tests__/g4bJalanAkuntansi.test.js`

- [ ] Uji: peran kustom bermodul Akuntansi (kelola) tanpa Kas & Bank → `resolveDeepLinkTarget("kas-per-rekening")` =
      menu `ledger`; tab Buku Besar memuatnya; tanpa `accounting.manage` → tidak; Admin dari Kas & Bank tetap menyorot
      Rekening & Saldo, dari Buku Besar menyorot tab barunya; jangkauan peran bawaan tidak bertambah selain tercatat.
- [ ] MERAH; implementasi; HIJAU (config/__tests__ + kb1KasBank); commit `[G4-B] T5 B12 jalan dari menu Akuntansi`.

### Task 6: Dokumen

- [ ] `ENTITY_REGISTRY.md` (isian baru `payment_reports`), `docs/KN_13_NAVIGATION_MAP.md` (tab Buku Besar) bila ada,
      laporan scratchpad. Commit `[G4-B] T6 dokumen`.
