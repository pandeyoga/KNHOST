# G1-A "Uang cepat" — cacat uang yang sedang berjalan — Rencana Kerja

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Menutup sepuluh cacat uang yang sudah berjalan di kode `e404d13`: tunai yang masih di tangan sales membuka tahan
CBD/DP, refund uang muka pemasok lintas PT, hutang ke akun kontrol tanpa tagihan, prive tercatat sebagai beban, galat mesin
komisi yang diam-diam menjadi 0 di slip gaji, dan lima butir rendah.

**Architecture:** Semua perbaikan memakai jalur yang sudah ada:
- satu hitungan gerbang bayar (`dispatch_payment_gate.evaluate`);
- buku pembantu uang muka pemasok per PT (`supplier_advance_service.subledger`);
- peta akun kontrol (`gl_mapping_service.control_accounts`);
- pemetaan akun per PT (`gl_mapping_service.resolve`);
- pembuat kas satu pintu (`cash_ledger.create_cash`);
- alur proses gaji (`hr_payroll_service`).

Tidak ada koleksi baru, endpoint baru, atau menu baru. Nilai aturan baru menjadi pengaturan di registri Pusat Pengaturan.
Akun yang tidak disebut keputusan pemilik (prive) didaftarkan sebagai kunci pemetaan **tanpa bawaan** (H4).

**Tech Stack:** FastAPI + Motor, pytest `backend/tests_mem` (mongomock, `-n 0`); React 18 + Jest/RTL.

**Spec (laporan audit sumber):**
- `docs/audit/permintaan-pemilik-2026-11-29/10_gap_penjualan_piutang.md` — CC-01, CC-03, IZ-03 (dan DP-04 untuk konteks);
- `docs/audit/permintaan-pemilik-2026-11-29/09_gap_kas_bank_hutang.md` — CC-01, CC-02, CC-04, CC-05, CC-06;
- `docs/audit/permintaan-pemilik-2026-11-29/14_keuangan_rekon_aset_kas_gaji.md` — KK-03 (FIX-14), PY-07;
- `docs/audit/permintaan-pemilik-2026-11-29/11_peta_dampak_komisi.md` — D-31 (bagian galat saja);
- `docs/audit/permintaan-pemilik-2026-11-29/00_RINGKASAN_GAP.md` §(b) baris 3, 4, 13, 21, 28.

**Keputusan pemilik yang dipakai** (`docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md`):
- **M3 "Kamis":** tunai yang belum disetor tidak membuka tahan CBD/DP; barang dilepas sesudah uang disetor.
- **M22:** hutang ongkir/ekspedisi dan aset yang dibeli secara hutang lewat tagihan vendor, bukan akun kontrol langsung.
- **B7:** refund uang muka per PT asal.
- **K-14:** alasan minimum seragam 5 huruf.
- **§O, "semua usul disetujui":** usul FIX-14, PY-07a, dan butir rendah.

## Cek ulang di HEAD `e404d13`

Semua temuan masih berlaku; tidak ada yang sudah diperbaiki.

| Butir | Bukti di HEAD |
|---|---|
| 10-CC-01 | `dispatch_payment_gate.py:79-103`: kwitansi tunai selalu dihitung terverifikasi; dasar `tercatat` memakai `paid_total` yang memuat kwitansi titipan. `cash_holding_service.terima_setoran` tidak membuka tahan. |
| 09-CC-01 | `finance_case_actions.py:584-595`: memeriksa `suppliers.advance_balance` (semua PT). |
| 09-CC-02 | `return_logistics_service.py:34-46`: pilihan akun memuat semua `2-1…`, termasuk 2-1100. `fixed_asset_service.py:111-143`: `aset.sumber_hutang` boleh menunjuk akun kontrol. |
| FIX-14 | `cashCategories.js`: "Setoran Modal" ditawarkan untuk arah keluar. `gl_service.py:214-227`: "modal" hanya di tabel MASUK, jadi keluar jatuh ke 6-4000. |
| PY-07a | `hr_payroll_service.py:350-361`: `except Exception: return {}`. |
| 09-CC-04 | `dual_control.py:155-161`: `action="approve"` untuk semua aksi. |
| 09-CC-05 | `work_desk_service.py:714-751`: hanya PO ber-`payment_due_date`. |
| 09-CC-06 | `closing_checklist.py:204-242`: butir "Uang muka cocok" bertuliskan "(keadaan hari ini)" tanpa batas periode. |
| 10-CC-03 | `cash_holding_service.py:59` `ALASAN_MIN = 3`, sedangkan `payment_report_service.py:63` dan `bank_auto_receipt_service.py:922` memakai 5. |
| 10-IZ-03 | `payment_variance_service.py:1153` `{**actor, "role": "admin"}`. |

## Global Constraints

- Wewenang hanya dari izin. Tidak ada `role ==` baru. Di 10-IZ-03, perbandingan `role != "admin"` yang lama tidak diubah;
  aktor pembulatan menjadi pelaku sistem.
- Nilai aturan bisnis = pengaturan berlapis global → PT. Bawaannya mengikuti perilaku hari ini, kecuali ada keputusan
  pemilik (M3, K-14). Penyimpangan dari "bawaan = perilaku hari ini" ditulis di komentar katalog.
- Akun dari pemetaan. Prive tidak punya akun di keputusan pemilik, jadi kunci `ekuitas.prive` lahir **tanpa bawaan**.
  Kas keluar Prive ditolak dengan pesan jelas sampai Finance memetakannya (H4).
- **Bukan lingkup:**
  - menyalakan bawaan titipan D1 (10-NL-01, butuh angka pemilik);
  - penerima komisi menurut izin/kategori (G2-B);
  - plafon kredit atas tunai titipan (10-DP-10);
  - tagihan vendor untuk ongkir/aset (VB, G4-C/G6-C).
- Wilayah berkas jalur lain:
  - `work_desk_service.py` (09-CC-05) bersinggungan dengan jalur C (meja). Perubahan dibatasi pada blok antrean
    `hutang_jatuh_tempo` saja.
  - `routers/cash.py` dan `cash_out_request_service` bersinggungan dengan jalur B (pagar setor pajak). Baris pagar
    kategori yang ada tidak diubah. Pemeriksaan FIX-14 dipasang sebagai blok baru di tempat terpisah, dan di
    `cash_ledger.create_cash`.
- Uji hemat: hanya berkas uji terkait + tetangga dekat; tidak menjalankan suite penuh, gate, atau server.

## Review Focus

1. **10-CC-01, dasar `tercatat`:** M3 berlaku juga di sini. Pengaturan baru `finance.tunai_belum_disetor_dihitung`
   bawaannya "tidak" (keputusan M3), bukan perilaku hari ini. Pada dasar `terverifikasi`, tunai belum disetor tidak
   pernah dihitung, apa pun pengaturannya (CC-01 = cacat, bukan pilihan).
2. **10-CC-01, penyapu batas bayar:** pesanan yang kurangnya hanya tunai titipan **tidak** dikedaluwarsakan (pola
   `cek_bank`). Penerima setoran diberi tahu.
3. **09-CC-01:** pemeriksaan sisa per (pemasok, PT) memakai buku pembantu yang hanya menghitung dokumen berjurnal, lalu
   dikurangi niat refund lain yang masih `pending` di PT yang sama. Penjaga atomik global `_inc_uang_muka` tetap ada.
4. **FIX-14:** kas lama berkategori "modal" keluar tidak diubah (data), dan jurnalnya tidak diposting ulang. Pembalik
   kas lama tetap jalan.
5. **PY-07a:** slip dengan galat komisi tetap dibuat (HR melihat penyebabnya). Proses tidak bisa diajukan, disahkan,
   atau diposting sampai hitung ulang tanpa galat.

## Peta dampak

| Fitur yang membaca/menulis data yang sama | Butir | Status | Perubahan / uji |
|---|---|---|---|
| Pagar surat jalan (`dispatch_payment_gate.guard`), daftar Barang Keluar, meja Gudang, pelacak & detail SO (`evaluate`) | CC-01 | ikut berubah | `paid` tanpa tunai belum disetor; kalimat tahan menyebut tunai di tangan sales. Uji T1-U1/U2/U3 |
| Tahan sebelum gudang (`pay_hold_service.start/blocked/clear_if_paid`) | CC-01 | ikut berubah (lewat `evaluate`) | T1-U1/U4 |
| Harapan bayar `sisa_wajib_sebelum_gudang` (penilaian selisih bayar, isian form kwitansi) | CC-01 | cukup diverifikasi | tetap memakai `paid_recorded`, supaya pelanggan tidak ditagih dua kali. T1-U6 |
| Penyapu batas bayar (`inventory_service.expire_old_reservations`), pengingat H-1 (`notification_service._notify_pay_due_soon`) | CC-01 | ikut berubah | nasib baru `tunggu_setor` → tidak kedaluwarsa, notifikasi `sebab="tunggu_setor"`. T1-U5 |
| Terima setoran (`cash_holding_service.terima_setoran`) | CC-01 | ikut berubah | `buka_tahan_bayar` untuk pesanan kwitansi titipan yang disetor. T1-U4 |
| Batal kwitansi titipan, tolak/batal setoran | CC-01 | cukup diverifikasi | tidak membuka tahan. T1-U4 (tolak) |
| Plafon kredit (eksposur) | CC-01 | tidak terdampak | DP-10 di luar lingkup |
| Kasus "lebih bayar pemasok" refund (`_cek_terima_refund_supplier`, `act_terima_refund_supplier`) | CC-01(09) | ikut berubah | T2-U1…U4 |
| Buku pembantu / pindah saldo uang muka / butir tutup buku `uang_muka_cocok` | CC-01(09) | cukup diverifikasi | dibaca saja, tidak diubah. `test_KB4_3_*` tetap hijau |
| Ongkir retur: form, simpan, jurnal (`return_logistics_service.pay_accounts/save`) | CC-02 | ikut berubah | T3-U1/U2 |
| Aset tetap: pilihan sumber dana & perolehan (`fixed_asset_service.funding_options/_resolve_funding`) | CC-02 | ikut berubah | T3-U3/U4 |
| Pemetaan akun (layar) | CC-02, FIX-14 | ikut berubah | kebutuhan baru `ekuitas.prive` (modul baru "Ekuitas") |
| Kas manual: rute, pengajuan kas keluar (setujui), kartu Asisten | FIX-14 | ikut berubah | pemeriksaan di `create_cash` (rute + pengajuan) dan di rute sebelum pengajuan. T4 |
| Anggaran kas keluar (`budget_service.cash_budget_targets`) | FIX-14 | cukup diverifikasi | prive bukan beban → tidak dihitung anggaran. T4-U5 |
| Kategori kas manual ditutup (`kategori_kas_manual_ditutup`) | FIX-14 | cukup diverifikasi | prive tidak ditutup. T4-U1 |
| Layar Transaksi Kas (form kategori per arah) | FIX-14 | ikut berubah | jest `g1aKasPrive.test.js`, ditambah dua uji lama yang menyebut isi daftar |
| Proses gaji: buat, hitung ulang, ajukan, sahkan, posting; pratinjau | PY-07a | ikut berubah | T5-U1…U5 |
| Layar Penggajian (tombol Ajukan + petunjuk) | PY-07a | ikut berubah | jest `g1aGalatKomisi.test.js` |
| Akrual komisi di jurnal gaji, penerima komisi | PY-07a | tidak terdampak | G2-B |
| Jejak persetujuan putus sendiri (`approval_matrix_service.record`) | 09-CC-04 | ikut berubah | pemanggil tolak/putus meneruskan aksi. T6-U1 |
| Meja Keuangan antrean "Hutang supplier jatuh tempo" | 09-CC-05 | ikut berubah | tagihan dari `open_payables` + PO tanpa tagihan. T6-U2; `test_MEJA1` tetap hijau |
| Butir tutup buku "Uang muka cocok" | 09-CC-06 | ikut berubah | kalimat menyebut tanggal penilaian bila periode sudah lewat. T6-U3 |
| Titipan/setoran, tolak laporan bayar, batal kwitansi mutasi (alasan minimal) | 10-CC-03 | ikut berubah | satu pengaturan `payment.alasan_min_huruf` (bawaan 5, K-14). T6-U4 |
| Pembulatan selisih otomatis (`auto_resolve_receipt`) | 10-IZ-03 | ikut berubah | pelaku sistem. T6-U5 |

## Pengaturan & pemetaan baru

| Kunci | Tipe | Bawaan | Alasan bawaan |
|---|---|---|---|
| `finance.tunai_belum_disetor_dihitung` | bool, global → PT, izin `cash.configure` | `False` | Keputusan M3 ("Kamis"). Hanya berlaku pada dasar `tercatat` |
| `payment.alasan_min_huruf` | int (huruf), global → PT, izin `cash.configure` | `5` | K-14 (seragam 5 huruf). Titipan berubah dari 3 ke 5 |
| pemetaan `ekuitas.prive` | akun ekuitas | kosong (H4) | Akun prive tidak disebut keputusan pemilik |

---

### Task 1: 10-CC-01 — tunai belum disetor tidak membuka tahan CBD/DP

**Files:**
- Modify: `backend/services/dispatch_payment_gate.py`, `backend/services/pay_hold_service.py`,
  `backend/services/cash_holding_service.py`, `backend/services/inventory_service.py`,
  `backend/services/notification_service.py`, `backend/config_catalog_payment.py`
- Test: `backend/tests_mem/test_G1A_T1_tunai_belum_disetor.py`

**Interfaces:**
- `dispatch_payment_gate._tunai_belum_disetor(order, cache) -> float`: Σ baris `kas` pesanan dari kwitansi
  ber-`cash_holding_id` yang titipannya masih `dipegang`/`sebagian_disetor`.
- `evaluate()` → field baru `paid_titipan_pending`.
- `pay_hold_service.NASIB_TUNGGU_SETOR = "tunggu_setor"`.
- `cash_holding_service.terima_setoran` → sesudah SELESAI memanggil `ar_receipt_service.buka_tahan_bayar(order_ids,
  actor, "setoran STT-…")`.

- [ ] U1 (merah): PT titipan, dasar `terverifikasi`, CBD Rp1.000.000. Sales mencatat tunai Rp1.000.000 → pesanan tetap
  `approved` + `pay_hold`, `evaluate.blocked`, `paid` = 0.
- [ ] U2 (merah): dasar `tercatat`, bawaan pengaturan → tetap tertahan. Pengaturan `True` untuk PT itu → dilepas (PT lain
  tidak berubah).
- [ ] U3: pesan tahan menyebut "masih di tangan sales".
- [ ] U4 (merah): setoran diajukan → ditolak → tetap tertahan. Diajukan lagi → diterima kasir → tahan dibuka (audit
  `pay_hold_cleared`). Tanpa "Periksa & lepas", pesanan tidak lepas otomatis.
- [ ] U5 (merah): batas bayar lewat + kurangnya hanya tunai titipan → nasib `tunggu_setor`, tidak dikedaluwarsakan.
- [ ] U6: `sisa_wajib_sebelum_gudang` tetap 0 sesudah tunai titipan penuh.
- [ ] Implementasi → hijau. Tetangga: `test_PMT4_titipan_sales.py`, `test_LB2_tahan_gudang.py`, `test_LB4_putus.py`,
  `test_LB5_batas.py`, `test_KFT8_putaran_pengaturan.py`. Lalu `verify_config_text`, `audit_config_wiring`.
- [ ] Commit `[G1-a-uang-cepat] T1 …`.

### Task 2: 09-CC-01 — refund uang muka pemasok per (pemasok, PT)

**Files:**
- Modify: `backend/services/finance_case_actions.py`, `backend/services/supplier_advance_service.py`
- Test: `backend/tests_mem/test_G1A_T2_refund_uang_muka_per_pt.py`

**Interfaces:** `supplier_advance_service.sisa_pemasok(entity_id, supplier_id) -> float` (buku pembantu PT itu −
niat refund kasus lain yang `pending`) dan `pt_bersisa(supplier_id, nominal) -> [nama PT]` (hanya untuk pesan tolak).

- [ ] U1 (merah): uang muka 500.000 di PT A, refund 300.000 lewat kasus di PT B → 400. Pesan menyebut sisa di PT B
  (Rp 0) dan PT A sebagai asal. Tanpa kas, tanpa jurnal, `advance_balance` tetap.
- [ ] U2: refund 300.000 di PT A → selesai (kas + jurnal satu kali).
- [ ] U3 (merah): refund melebihi sisa PT A walau `advance_balance` semua PT cukup → 400.
- [ ] U4: ulang dari niat `pending` (lanjutan) tidak diperiksa ulang → hasil tunggal (satu kas, satu jurnal).
- [ ] Hijau. Tetangga: `test_KB4_3_pindah_uang_muka_pemasok.py`, `test_KB4_1_fondasi.py`, `test_PK25_kasus_keuangan.py`.
- [ ] Commit `[G1-a-uang-cepat] T2 …`.

### Task 3: 09-CC-02 — akun kontrol keluar dari pilihan ongkir retur & sumber dana aset

**Files:**
- Modify: `backend/services/return_logistics_service.py`, `backend/services/fixed_asset_service.py`
- Test: `backend/tests_mem/test_G1A_T3_akun_kontrol_pilihan.py`

- [ ] U1 (merah): `pay_accounts(PT)` tidak memuat akun kontrol PT itu (2-1100, akun antar-PT, dan akun pemetaan
  `pembelian.hutang` PT itu).
- [ ] U2 (merah): simpan ongkir dengan `pay_account_code` 2-1100 → ditolak, pesan "akun kontrol … catat sebagai
  tagihan pemasok". Tanpa jurnal.
- [ ] U3 (merah): `aset.sumber_hutang` dipetakan ke 2-1100 → pilihan "Dibeli secara hutang" mati dengan alasan.
  Dipetakan ke akun kewajiban bukan kontrol → hidup.
- [ ] U4 (merah): buat aset bersumber hutang dengan pemetaan akun kontrol → 409, tanpa aset, tanpa jurnal.
- [ ] Hijau. Tetangga: `test_PK23_aset_tetap.py`, uji retur yang memakai ongkir.
- [ ] Commit `[G1-a-uang-cepat] T3 …`.

### Task 4: FIX-14 (14-KK-03) — Setoran Modal hanya masuk; Prive keluar lewat pemetaan

**Files:**
- Modify: `backend/services/gl_mapping_registry.py`, `backend/services/gl_service.py`, `backend/services/cash_ledger.py`,
  `backend/routers/cash.py` (blok baru, bukan baris pagar lama),
  `frontend/src/features/purchasing/cashCategories.js`, `frontend/src/features/purchasing/CashManagementView.jsx`
- Test: `backend/tests_mem/test_G1A_T4_prive_modal.py`, `frontend/src/features/__tests__/g1aKasPrive.test.js`; isi
  daftar di `kb1KasBank.test.js` dan `kb2KasManual.test.js` diperbarui

**Interfaces:**
- `cash_ledger.periksa_kategori_arah(category, direction, entity_id) -> str` (kode akun prive, atau "") → `CashRejected`.
- Kategori `prive` (arah keluar) dan `modal` (arah masuk).
- `cashCategories.kategoriUntukArah(arah)`.

- [ ] U1 (merah): kas manual KELUAR "modal" → 400 "Setoran Modal hanya untuk uang masuk …". Tanpa kas, tanpa jurnal.
- [ ] U2 (merah): kas keluar "prive", pemetaan kosong → 409 "Akun Prive belum ditetapkan di Pemetaan Akun …". Tanpa kas.
- [ ] U3 (merah): pemetaan PT → 3-xxxx → kas keluar prive Rp 250.000 → jurnal Dr akun prive / Cr kas. Potret
  `contra_account_code` di kas. PT lain tetap ditolak.
- [ ] U4: periode tertutup → 409 tanpa kas. Jurnal dipaksa gagal → kas `failed` → ulang → satu kas, satu jurnal (§1).
- [ ] U5: pengajuan kas keluar di atas batas berkategori modal → ditolak sebelum pengajuan. Anggaran tidak menghitung
  prive.
- [ ] U6: kas masuk "modal" tetap Cr 3-1000 (perilaku lama).
- [ ] Jest (merah lalu hijau): arah keluar → pilihan tanpa Setoran Modal, ada Prive; arah masuk sebaliknya; ganti arah
  me-reset kategori yang tidak berlaku.
- [ ] Hijau. Tetangga: `test_KB2_*`, `test_PK20_satu_pembuat_kas.py`, `test_PK39_*`, jest `kb1KasBank`, `kb2KasManual`.
  Penjaga UI untuk berkas yang disentuh.
- [ ] Commit `[G1-a-uang-cepat] T4 …`.

### Task 5: PY-07a / 11-D-31 — galat mesin komisi menahan slip & proses

**Files:**
- Modify: `backend/services/hr_payroll_service.py`, `frontend/src/features/hr/PayrollRunsView.jsx`
- Test: `backend/tests_mem/test_G1A_T5_galat_komisi.py`, `frontend/src/features/__tests__/g1aGalatKomisi.test.js`

**Interfaces:**
- slip: `commission_error: "<pesan>"`.
- proses: `commission_errors: [{employee_id, employee_name, message}]` (dikosongkan saat hitung ulang berhasil).
- `PESAN_GALAT_KOMISI`.

- [ ] U1 (merah): mesin komisi dipaksa galat saat buat proses → slip ber-`commission_error`, proses
  ber-`commission_errors`, komisi 0, galat tercatat di log.
- [ ] U2 (merah): ajukan → 409 berisi nama karyawan.
- [ ] U3 (merah): sahkan/posting proses (data lama bertanda galat) → ditolak, tanpa jurnal.
- [ ] U4: mesin pulih → hitung ulang → tanda hilang → ajukan → sahkan → posting satu jurnal. Posting ulang tidak
  menggandakan.
- [ ] U5: pratinjau proses memuat `commission_error` per slip.
- [ ] Jest: tombol Ajukan mati + petunjuk menyebut karyawan.
- [ ] Hijau. Tetangga: `test_PYT1_komponen_gaji.py`, `test_PK22_penggajian.py`, `test_KMT4_insentif_gaji.py`,
  `test_BTP5_komisi_koreksi.py`, jest `pyt1ProsesGaji`.
- [ ] Commit `[G1-a-uang-cepat] T5 …`.

### Task 6: butir rendah (satu commit per butir, T6a–T6e)

**Files:**
- `dual_control.py` + pemanggil tolak/putus (6 titik);
- `work_desk_service.py` (blok `hutang_jatuh_tempo`);
- `closing_checklist.py`;
- `config_catalog_payment.py`, `cash_holding_service.py`, `payment_report_service.py`, `bank_auto_receipt_service.py`;
- `payment_variance_service.py`.
- Test: `backend/tests_mem/test_G1A_T6_butir_rendah.py`

- [ ] T6a 09-CC-04: `tolak_bila_pelaku_sama(..., tindakan=)` → jejak `action` sebenarnya. Uji: Admin menolak opname
  buatannya sendiri → jejak `reject`.
- [ ] T6b 09-CC-05: tagihan pemasok tanpa PO yang jatuh tempo ≤ 7 hari tampil. PO bertagihan tidak ganda; PO tanpa
  tagihan tetap tampil.
- [ ] T6c 09-CC-06: periode yang akhirnya sebelum hari ini → kalimat "dinilai dengan keadaan {hari ini}, bukan per
  {akhir periode}" + `rincian.dinilai_per`. Periode berjalan → kalimat lama.
- [ ] T6d 10-CC-03: `payment.alasan_min_huruf` (bawaan 5) dibaca titipan/setoran, tolak laporan bayar, dan batal kwitansi
  mutasi. Uji: alasan 4 huruf ditolak di titipan (dulu lolos). PT diatur 3 → lolos; PT lain tetap 5.
- [ ] T6e 10-IZ-03: pembulatan otomatis tercatat `decided_by` "Sistem (pembulatan selisih)", `decided_by_role`
  "system", pemicu = pencatat kwitansi.
- [ ] Tetangga: `test_KFT6_kontrol.py`, `test_KB3_3_opname.py`, `test_MEJA1_baris_meja.py`, `test_KB4_3_*`,
  `test_PMT4_titipan_sales.py`, `test_LB4_putus.py`, `test_F1_*`.

### Task 7: laporan

- [ ] Laporan di scratchpad `g1/a-report.md`: commit per tugas, tabel butir, peta dampak, pengaturan & izin, penyimpangan,
  uji apa adanya.
