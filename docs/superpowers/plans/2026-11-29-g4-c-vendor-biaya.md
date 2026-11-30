# G4-C Vendor biaya VB-1 + VB-2 — Rencana Kerja

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.
> Steps use checkbox (`- [ ]`) syntax for tracking. Jalur uang: satu tugas = satu commit `[G4-C] Tn …`, ditinjau per
> tugas oleh lead.

**Goal:** Finance bisa mengelola vendor non-produk (ATK, sewa, listrik, jasa, kurir) di satu master pemasok berjenis,
mencatat tagihan biaya tanpa PO (multi-baris beban, PPN, lampiran, orang kedua di atas batas), dan hutangnya dibukukan
ke akun kontrol **Hutang Biaya** yang terpisah dari Hutang Usaha — dibayar, dikontrabonkan, dibatalkan, dan dilaporkan
lewat pintu yang sudah ada, tanpa mengubah apa pun bagi PT yang belum menyalakan sakelarnya.

**Architecture:** Satu koleksi `suppliers` + `vendor_kind` (`produk` bawaan | `non_produk`); vendor non-produk selalu
`entity_id="all"`. Tagihan biaya = `vendor_bills` `bill_type="expense"` (pola tagihan kampanye) dengan potret
`ap_ledger="biaya"` saat dibuat. SATU pembantu akun `gl_service.akun_hutang_dokumen(doc)` memilih 2-1100 / 2-1120 dari
potret dokumen; jurnal tagihan, lawan kas bayar (tagihan & kontrabon), potongan kontrabon, hapus sisa dan pembaliknya
memakainya. Kode 2-1120 dialihkan per PT lewat Pemetaan Akun (`hutang.biaya`, akun kontrol `hutang_biaya`). Pintu bayar
tetap `ap_payment_service`; antrean persetujuan tagihan biaya terpisah dari tagihan pemasok (Pusat Persetujuan + Meja
Keuangan). Visibilitas: tagihan/vendor biaya hanya untuk pemegang izin `expense_bill.*` / `vendor_biaya.*`.

**Tech Stack:** FastAPI + Motor, pytest `backend/tests_mem` (mongomock), React 18 + Jest.

**Spec (laporan audit sumber):** rancangan `docs/superpowers/specs/2026-11-29-vendor-biaya-design.md` §7 baris VB-1,
VB-2 (VB-3 templat berulang → G6-A; VB-4 uang muka/jaminan, F8, F10 → G5-B); telusur
`docs/audit/permintaan-pemilik-2026-11-29/04_vendor_non_produk.md`; gap `00_RINGKASAN_GAP.md` §(c) c0 konflik 1/3/5 dan
c2; `08_gap_rencana_vs_prinsip.md` (IZ-01…11, NL-01…07, DP-V1…V9, KF-01/03/05); `09_gap_kas_bank_hutang.md` (IZ-05/07,
NL-01, DP-05/07/10, CC-02/05); `12_gap_meja_izin_visibilitas.md` DP-01, (b) VB 1–7. Keputusan: §F (F1–F10 ya),
§M semua usul (M17 dua kartu, M20 satu akun 1-1420 — VB-4, M21 tagihan lama tetap di Hutang Usaha, M22, M23 — VB-3,
M25 izin bayar per jenis hutang, M45), M7(a) "longgar" mencakup tagihan biaya, O0-1 aturan jumlah pemegang izin.

## Cek ulang di HEAD `c5c7411`

| Butir | Keadaan di HEAD | Bukti |
|---|---|---|
| `suppliers` tanpa jenis | **Berlaku.** Hanya `partner_kind`/`group_entity_id`; `POST /suppliers` mengambil PT dari isi permintaan | `routers/suppliers.py:100`; `group_partner_service.py:256` |
| Tagihan wajib PO | **Berlaku.** `VendorBillCreate.po_id` wajib; tagihan tanpa PO hanya kampanye & jasa makloon | `schemas_purchasing.py:265`; `marketing_cost_service.py:180-230` |
| Akun hutang harfiah | **Berlaku.** `ACC_HUTANG` di kredit tagihan `gl_service.py:2717`, lawan kas `_cash_out_contra` `:3800-3814`, potongan kontrabon `:2586`, hapus sisa `:2971`, pembalik `posting_registry.py:501`, kasus `finance_case_actions.py:580,1077` | grep |
| Kontrol `tagihan_biaya` lewat `kontrol_aksi` (G2-C1) | **Ada fondasinya.** `kontrol_aksi.KONTROL_AKSI` + `_TITIK`/`_IZIN`/`_BATAS_KHUSUS`; aksi baru otomatis mendapat izin `putus_sendiri.<aksi>`; **jangan** masuk `ADMIN_TETAP_DUA_ORANG_AWAL` (M7 a) | `kontrol_aksi.py`, `config_catalog_kontrol.py:230-245`, `permissions_config.py:1195-1206` |
| Potret keputusan dua orang (G2-D) | **Ada.** `dual_control.potret_keputusan` / `dua_orang_dari` | `dual_control.py:99-122` |
| Umur hutang dari pengaturan | **Sudah — tidak berlaku sebagai temuan (G2-D).** `ap.aging_buckets` dibaca `batas_umur_hutang`; uji pembukti `test_G2D_T4_umur_hutang.py` (tetap hijau, dipakai ulang per jenis) | `vendor_bill_service.py:251-277` |
| PPN bertanggal (G3-B) | **Ada.** `tax.ppn_rate` bertanggal, `tax_config_service.tax_settings(PT, at)` | `config_catalog_core.py:20`, `tax_config_service.py:77` |
| Meja "Hutang jatuh tempo" dari `open_payables` (CC-05) | **Sudah — tidak berlaku (G1-A).** Tagihan tanpa PO ikut; tagihan biaya akan ikut otomatis → perlu saringan izin (T8) | `work_desk_service.py:876-905` |
| Antrean persetujuan tagihan | **Berlaku (DP-01).** `QUEUES["vendor_bill"]` menghitung semua `pending_approval`; tombol `vendor_bill.approve` | `approval_backlog_service.py:139,638` |
| Saringan nominal (G3-C) | **Ada.** Kelompok `hutang` berstatus `rencana`; isian baru wajib terdaftar (`ANTREAN`, `PAPAN_SETUJU`) | `nominal_registry.py:65,82,330` |
| Hub Keuangan › Hutang | 4 tab ber-`roles`; tab baru tanpa `roles` (IZ-10) disaring `view_resources` | `hubTabs.js:87-99`, `roles.js:416-424` |
| Lebih bayar tagihan → uang muka 1-1400/1-1410 | **Berlaku.** Untuk tagihan biaya wajib ditolak sampai VB-4 (§11.9) | `ap_payment_service.py:150-170` |

## Global Constraints

- Bahasa Indonesia; LF; tanpa nama model/alat di berkas repo.
- Wewenang hanya izin (`02_STANDAR.md` §3). Izin baru — empat tempat dalam commit yang sama:

  | Sumber daya | Aksi | Pintu | Bawaan |
  |---|---|---|---|
  | `vendor_biaya` | view · create · update · delete | `/expense-vendors*`, ubah jenis (+ `supplier.update`), baris non-produk di `/suppliers` | admin, manager (finance lewat K-FIN-01) |
  | `expense_bill` | view · create · update · approve · reject · pay | `/expense-bills*`, cabang tagihan biaya di `/vendor-bills/{id}/*`, kontrabon jenis biaya | admin, manager (finance lewat K-FIN-01); `pay` juga untuk setiap peran tersimpan yang memegang `vendor_bill.pay` (M25 a, migrasi sekali jalan) |
  | `putus_sendiri.tagihan_biaya` | — | otomatis dari aksi kontrol baru (G2-C1) | admin |

  MD, gudang, sales tidak mendapat apa-apa. Uji utama memakai peran **Tanpa Acuan** + izin → 200 dan **Manajer Kosong**
  → 403; uji preset (Finance/MD) diberi label "uji preset" (IZ-03).
- Pengaturan baru (registry, `permission=("settings","manage")`, `scopes`, `bertanggal` ditulis):

  | Kunci | Tipe | Bawaan | Lingkup | Bertanggal |
  |---|---|---|---|---|
  | `tagihan_biaya.aktif` | bool | tidak (perilaku hari ini; H5 — tidak dinyalakan untuk PT nyata) | global, entity | tidak |
  | `tagihan_biaya.wajib_lampiran` | bool | tidak | global, entity | tidak |
  | `kontrol.tagihan_biaya.min_orang` | enum 1·2 | 1 | global, entity | tidak |
  | `kontrol.tagihan_biaya.batas_nominal` | money | 1.000.000 (F6; "di atas" = lebih dari) | global, entity | tidak |
- Akun: `hutang.biaya` bawaan **2-1120 Hutang Biaya** (F1 memutus akun terpisah bernama Hutang Biaya; kode templat
  mengikuti pola 1-1410, dipetakan per PT lewat Pemetaan Akun; `remap=True`, `control="hutang_biaya"`). Akun beban baris =
  pilihan pengguna (akun beban aktif postable di PT). PPN masukan = kunci yang ada. Tidak ada akun lain yang ditebak (H4):
  uang muka/jaminan vendor biaya (1-1420) TIDAK dibuat — lebih bayar dan potongan uang muka tagihan biaya ditolak dengan
  kalimat sampai VB-4.
- Kontrak posting `02_STANDAR.md` §1: tagihan biaya memakai `_post_bill` → `post_durable` (gl_status, Posting Gagal
  `vendor_bills` yang sudah terdaftar); PERIKSA (izin, PT, sakelar, vendor, akun, periode tanggal tagihan, invoice ganda,
  lampiran, anggaran) sebelum tulisan apa pun; pembatalan = `reverse_vendor_bill` (P7).
- Sakelar `tagihan_biaya.aktif` bawaan mati: PT yang belum menyala tidak berubah sama sekali (tagihan kampanye tetap
  Cr 2-1100). Data nyata tidak disentuh; tidak ada skrip `--apply`.
- Hemat uji: berkas uji baru + tetangga (`test_PK05_bayar_hutang.py`, `test_G2D_T4_umur_hutang.py`,
  `test_KB4_1_fondasi.py`, `test_PRT9_izin_bawaan.py`, `test_KFT1_izin_pengaturan.py`, `test_KFIN01_*`, `test_G3C_T4/T6`,
  `test_MNT3_*`, uji kampanye), selalu `-n 0`.

## Review Focus

1. Akun hutang: tagihan biaya Cr 2-1120 (atau pemetaan PT), bayar Dr akun yang sama, kontrabon/potongan/hapus sisa
   mengikuti potret dokumen; tagihan lama & tagihan pemasok produk persis seperti sebelum (2-1100).
2. PT yang sakelarnya mati: tidak ada perubahan perilaku (kampanye tetap 2-1100, tidak ada tagihan biaya baru).
3. Dua orang: ≤ batas diposting pengaju; di atas batas menunggu; pembuat/pengubah/pengaju ditolak kecuali izin putus
   sendiri / satu-satunya pemegang (O0-1); keputusan dipotret saat diajukan.
4. Visibilitas: pemegang `vendor_bill.*` saja tidak melihat vendor/tagihan biaya (daftar, ringkasan, meja, antrean,
   kartu pemasok); pemegang `expense_bill.*` saja hanya melihat tagihan biaya.
5. Saringan pemasok produk: setiap pintu tulis pembelian menolak vendor non-produk dengan kalimat.

## Peta dampak

| Fitur / data | Membaca/menulis | Status · perubahan · uji |
|---|---|---|
| Pintu tulis pembelian: PO (`routers/purchase_orders.py`), amandemen PO, PR (`purchase_requisition_service`), sourcing PR, blanket PO, RFQ (dua titik), tagihan ber-PO, kontrak pemasok, barang pemasok, daftar harga pemasok, retur beli, kirim sampel R&D | `suppliers` | **Ikut berubah** — `assert_pemasok_produk` (entitas grup + non-produk) · T1 U1 |
| Picker pembelian: `GET /suppliers`, kandidat PR (`purchase_requisition_service:475`), opsi rute (`product_route_service:391`), picker sampel R&D (`rnd_sample_service:236`) | `suppliers` | **Ikut berubah** — non-produk disaring (baris non-produk hanya untuk `vendor_biaya.view` di `GET /suppliers`; picker pembelian selalu tanpa) · T2 U4 |
| Scorecard (`supplier_service.compute_scorecard`), peringatan pemasok (`alert_service:128`) | `suppliers` | **Ikut berubah** — lewati non-produk · T2 U4 |
| Kartu 360 / rincian pemasok (`/suppliers/{id}`, `/360`) | `suppliers`, `vendor_bills` | **Ikut berubah** — vendor non-produk 404 tanpa `vendor_biaya.view`; bagian tagihan kartu menyaring tagihan biaya tanpa `expense_bill.view` · T2, T8 |
| Opsi vendor kampanye (`marketing/vendor-options`, F9) | `suppliers`, `vendor_bills` | **Ikut berubah** — non-produk + vendor produk yang pernah ditagih kampanye · T2 U5 |
| Tagihan kampanye (`marketing_cost_service.create_campaign_bill`) | `vendor_bills.ap_ledger` | **Ikut berubah** — potret `ap_ledger`: biaya bila vendor non-produk DAN PT menyala, selain itu usaha (tanpa field = usaha) · T5 U9 |
| 47 pembaca `db.suppliers` lain (nama/termin/label/pdf/seed/AI/dataset/lapor) | nama, termin | **Cukup diverifikasi** — hanya membaca nama/termin pemasok yang dokumennya sudah ada; tidak menawarkan pemasok baru (daftar lengkap di laporan) |
| Jurnal tagihan `post_vendor_bill` | `journal_entries` | **Ikut berubah** — kredit `akun_hutang_dokumen`; cabang `expense` Dr beban per akun + PPN, tanggal = `bill_date` · T4 U1–U3 |
| Bayar tagihan/kontrabon (`ap_payment_service`, `_cash_out_contra`) | kas, jurnal | **Ikut berubah** — lawan kas dari potret dokumen; lebih bayar biaya ditolak; izin `expense_bill.pay` untuk ledger biaya (M25) · T4 U4, T7 |
| Kontrabon (`contra_bon_service`) | `contra_bons.ap_ledger` | **Ikut berubah** — potret dari tagihan pertama; campur jenis ditolak; potongan retur beli / uang muka / selisih 3-way tidak untuk jenis biaya · T7 U2–U4 |
| Selisih bayar pemasok (`payment_variance_service.decide_bill`), pembalik (`posting_registry`) | jurnal | **Ikut berubah** — hapus sisa memakai pembantu; uang muka ditolak untuk biaya · T7 U5 |
| Kasus keuangan "uang muka / refund pemasok" (`finance_case_actions`) | uang muka pemasok | **Ikut berubah (pagar)** — vendor non-produk ditolak berkalimat sampai VB-4 · T7 U6 |
| Batal tagihan (`/vendor-bills/{id}/cancel`) | jurnal pembalik | **Cukup diverifikasi** — pembalik membalik baris asal (2-1120 ikut) · T6 U6 |
| Ringkasan hutang, rekonsiliasi (`payables/summary`, `_ap_reconciliation`) | `vendor_bills`, GL | **Ikut berubah** — `by_ledger` + `?ledger=`; rekonsiliasi usaha tanpa tagihan biaya; rekonsiliasi biaya terhadap `hutang.biaya` · T8 U1–U2 |
| Hutang per Pemasok (`ap_party_service`) | `vendor_bills` | **Ikut berubah** — `?ledger=`, kolom jenis, saringan izin · T8 U3 |
| Meja "Hutang jatuh tempo", papan `/home/finance` | `vendor_bills` | **Ikut berubah** — tagihan biaya hanya untuk pemegang `expense_bill.view` · T8 U4 |
| Pusat Persetujuan (`approval_backlog_service.QUEUES`), Aturan Persetujuan (`approval_kinds`) | `vendor_bills` | **Ikut berubah** — antrean `expense_bill` sendiri, `vendor_bill` tanpa tagihan biaya, jenis `vendor_bill.biaya` · T9 U1–U2 |
| Meja Keuangan (`work_desk_service.finance_desk`, `desk_queue_access.FINANCE`) | antrean | **Ikut berubah** — antrean `tagihan_biaya` (pintu `expense_bill.approve`) · T9 U3 |
| Visibilitas nominal (`nominal_registry`) | — | **Ikut berubah** — `ANTREAN[(finance, tagihan_biaya)]`, `PAPAN_SETUJU[expense_bill]` kelompok `hutang` · T9 U4 |
| Pratinjau dokumen (`docPreviewRegistry`) | — | **Ikut berubah** — izin dua (`vendor_bill.view` / `expense_bill.view`), isi bercabang tanpa PO · T9 |
| Anggaran (`budget_service.bill_budget_targets`) | sasaran per akun | **Ikut berubah** — multi-baris: satu sasaran per akun baris · T6 U8 |
| `_entity_financials` (ringkasan PT, konsolidasi) | GL | **Ikut berubah** — `ap_biaya` · T4 U5 |
| Neraca, konsolidasi, laporan GL | GL | **Cukup diverifikasi** — 2-1120 tampil sebagai baris akun sendiri (tidak ada daftar akun tertulis di laporan) |
| Menara Keuangan (`finance_tower_service`) | `vendor_bills` | **Cukup diverifikasi** — total hutang tetap Σ semua tagihan (angka benar); pemisahan per jenis menyusul paket Menara |
| Tutup buku (`closing_checklist`) | — | **Tidak terdampak di G4-C** — belum ada butir hutang; butir "Hutang usaha/biaya cocok" dan draf berulang = VB-3 (G6-A) |
| Jurnal manual / reklas | akun kontrol | **Ikut otomatis** — `hutang.biaya` ber-`control` → jurnal manual ke 2-1120 ditolak (`assert_no_control_accounts`) · T4 U6 |
| Ongkir retur (`return_logistics_service.pay_accounts`), aset dibeli secara hutang | pilihan akun kewajiban | **Cukup diverifikasi** — kedua pemilih sudah menolak akun kontrol (G1-A `tolak_kontrol`/`FUNDING_CONTROL`); 2-1120 ber-`control` ikut tertolak · T4 U6 |
| Landed cost / forwarder (M22) | `landed_cost_vouchers` | **Tidak di G4-C** — voucher hanya menyimpan nama penyedia (teks); hutang forwarder ke Hutang Biaya butuh vendor di voucher → dicatat untuk paket landed cost/AT-2 (pertanyaan di laporan) |
| E7 uang muka pemasok, KB-4 pindah saldo, F8 batas kas manual, F10 reklasifikasi | — | **Bukan lingkup** (G5-B) — pagar: lebih bayar/uang muka biaya ditolak |
| Templat berulang, M23 | — | **Bukan lingkup** (G6-A) |
| Kartu pemasok gabungan (konflik 1) | — | VB-1 hanya rincian vendor (tanpa rekening koran); kartu gabungan = G5-A |
| Kas kecil showroom / LPJ (DP-V1, DP-V2) | — | **Tidak terdampak** — tagihan biaya dibayar lewat pintu bayar baku dari rekening PT |
| Biaya bersama lintas PT (DP-V9) | — | **Pertanyaan** — tagihan per PT; beban ulang lintas PT di luar lingkup |

### Task 1: Jenis vendor + penjaga tulis pemasok produk

**Files:** Create `backend/services/vendor_kind.py`; Modify `routers/purchase_orders.py`, `services/po_amendment_service.py`,
`services/pr_sourcing_service.py`, `services/purchase_requisition_service.py`, `services/blanket_po_service.py`,
`services/rfq_service.py`, `routers/vendor_bills.py` (tagihan ber-PO), `services/contract_service.py`,
`services/supplier_item_service.py`, `routers/suppliers.py` (daftar harga), `services/purchase_return_service.py`,
`services/rnd_sample_service.py`; Test `backend/tests_mem/test_G4C_T1_jenis_vendor.py`.

**Interfaces:** `PRODUK = "produk"`, `NON_PRODUK = "non_produk"`, `jenis(sup) -> str`, `non_produk(sup) -> bool`,
`Q_PRODUK` (saringan Mongo), `assert_pemasok_produk(sup, *, doc_label)` (memanggil penjaga entitas grup lalu menolak
non-produk 409 berkalimat).

- [x] Uji merah: pemasok `vendor_kind=non_produk` → PO, RFQ, PR, blanket PO, kontrak, barang pemasok, daftar harga,
  retur beli, sampel R&D masing-masing 409 dengan kalimat "vendor non-produk … tidak dipakai di <dokumen>"; pemasok tanpa
  field tetap lolos (uji PO tetangga hijau).
- [x] Implementasi; hijau + tetangga PO/RFQ; commit `[G4-C] T1 jenis vendor + penjaga tulis pemasok produk`.

### Task 2: Master vendor non-produk + izin `vendor_biaya` + saringan baca

**Files:** Create `backend/routers/expense_vendors.py`, `backend/services/expense_vendor_service.py`; Modify
`permissions_config.py` (blok `G4C_VB1_DEFAULT_PAIRS` di atas K-FIN-01), `access_modules.py` (modul "Vendor & Tagihan
Biaya", label, aksi berisiko `vendor_biaya.delete`), `routers/suppliers.py` (`?jenis=`, saringan baris, rincian/360,
ubah jenis), `services/supplier_service.py`, `services/alert_service.py`, `services/purchase_requisition_service.py`,
`services/product_route_service.py`, `services/rnd_sample_service.py`, `routers/marketing.py` (`vendor-options`),
`server.py` (router), `tests_mem/test_PRT9_izin_bawaan.py`; Test `backend/tests_mem/test_G4C_T2_master_vendor_biaya.py`.

**Interfaces:** `GET/POST /api/expense-vendors`, `GET/PATCH/DELETE /api/expense-vendors/{id}`,
`GET /api/suppliers/{id}/vendor-kind/preview`, `POST /api/suppliers/{id}/vendor-kind` `{vendor_kind, reason}`.

- [x] Uji merah: U1 vendor tersimpan `entity_id="all"`, `vendor_kind=non_produk` walau isi permintaan menyebut PT lain;
  akun beban bawaan bukan beban → 400. U3 `/suppliers` untuk peran Tanpa Acuan `supplier.view` saja tanpa baris
  non-produk; + `vendor_biaya.view` → ada; `?jenis=produk` tanpa non-produk; rincian non-produk tanpa izin → 404. U4
  tiga peran baku × rute tulis (`Tanpa Acuan` + izin → 200; `Manajer Kosong` → 403; uji preset MD → 403). U5 ubah jenis
  ditolak bila PO terbuka / kontrabon terbuka / nota debit terbuka / sisa uang muka; tagihan lama tetap tanpa
  `ap_ledger`; ubah jenis butuh `supplier.update` DAN `vendor_biaya.update`. U6 `vendor-options` kampanye = non-produk +
  produk yang pernah ditagih kampanye. U7 scorecard/kandidat PR melewati non-produk. PRT9: blok `TAMBAHAN_SESUDAH`.
- [x] Implementasi; hijau + PRT9, KFIN01, MNT3; commit `[G4-C] T2 master vendor non-produk + izin vendor_biaya`.

### Task 3: Layar Keuangan › Hutang › Vendor Non-produk

**Files:** Create `frontend/src/features/finance/ap/ExpenseVendorsView.jsx`, `ExpenseVendorModal.jsx`,
`ExpenseVendorDetail.jsx`, `__tests__/ExpenseVendorsView.test.jsx`; Modify `config/hubTabs.js` (tab tanpa `roles`),
`AppViewRouter.jsx`, `config/navMeta.js` (judul), `features/purchasing/SuppliersView.jsx` (`jenis=produk`).

- [x] Uji merah (jest): daftar berhalaman memanggil `/expense-vendors`; tombol "Tambah vendor" hanya dengan
  `vendor_biaya.create`; banner "Dipakai semua PT; tagihannya per PT"; SuppliersView meminta `jenis=produk`.
- [x] Implementasi (pop-up baku, `PageTabs`, status memuat/galat/kosong, rupiah berpemisah); hijau; penjaga
  `verify_ui_standard` tanpa baris baru; commit `[G4-C] T3 layar vendor non-produk`.

### Task 4: Akun Hutang Biaya + satu pembantu akun hutang + penjaga INV-HB-01

**Files:** Modify `services/gl_service.py` (`DEFAULT_COA` 2-1120, `ACC_HUTANG_BIAYA`, `LEDGER_*`,
`akun_hutang_dokumen`, `post_vendor_bill`, `_cash_out_contra`/`_lawan_kas_keluar`, `post_contra_bon_deduction`,
`post_ap_variance_writeoff`, `_entity_financials`), `services/gl_mapping_registry.py` (`hutang.biaya`, `CONTROL_LEDGERS`,
`AKUN_TERPISAH`), `services/posting_registry.py`, `services/payment_variance_service.py`; Create
`scripts/guardrails/verify_akun_hutang_satu_pintu.py`; Test `backend/tests_mem/test_G4C_T4_hutang_biaya.py`.

- [x] Uji merah: U1 tagihan biaya fixture 2 baris (6-4100 400.000; 6-4500 300.000) + PPN 77.000 → Dr 6-4100 400.000,
  Dr 6-4500 300.000, Dr 1-1500 77.000 / Cr 2-1120 777.000 bertanggal `bill_date`. U2 tagihan tanpa `ap_ledger` tetap
  Cr 2-1100. U3 pemetaan `hutang.biaya` KSC = 2-1125 → Cr 2-1125; KANDA tetap 2-1120. U4 kas bayar `vendor_bill` /
  `contra_bon` biaya → Dr 2-1120. U5 `_entity_financials` memuat `ap_biaya`. U6 jurnal manual ke 2-1120 ditolak (akun
  kontrol); pemetaan `pembelian.hutang` = kode `hutang.biaya` ditolak (`AKUN_TERPISAH`). U7 potongan kontrabon & hapus
  sisa biaya → Dr 2-1120; pembalik hapus sisa → Cr 2-1120. U12 penjaga INV-HB-01 `--self-test` merah atas literal
  sisipan, hijau di pohon.
- [x] Implementasi; hijau + PK05, KB4_1, G2D_T4; commit `[G4-C] T4 akun Hutang Biaya + satu pembantu akun hutang`.

### Task 5: Tagihan biaya — izin `expense_bill`, pengaturan, buat/ubah/lampiran

**Files:** Create `backend/services/expense_bill_service.py`, `backend/routers/expense_bills.py`,
`backend/config_catalog_vendor_biaya.py`; Modify `schemas_purchasing.py` (`ExpenseBillLine`, `ExpenseBillCreate`),
`config_registry.py` (impor katalog, sub-judul), `permissions_config.py`, `access_modules.py`, `idempotency.py`
(`/api/expense-bills`), `services/marketing_cost_service.py` (potret `ap_ledger`), `server.py`,
`tests_mem/test_KFT1_izin_pengaturan.py`, `tests_mem/test_PRT9_izin_bawaan.py`; Test
`backend/tests_mem/test_G4C_T5_tagihan_biaya_buat.py`.

- [x] Uji merah: PT mati → `POST /expense-bills` 409 berkalimat (U11), tanpa tulisan; PT menyala → draf dua baris,
  `items`/`total`/`dpp`/`grand_total` dari server, `ap_ledger=biaya`, `po_id=""`; akun bukan beban / nonaktif → 400;
  vendor produk → 400; invoice ganda per vendor → 409; PPN > ⌈DPP × tarif PT pada tanggal tagihan⌉ → 400 (tarif 11 %
  sebelum dan 12 % sesudah tanggal berlaku); PT non-PKP + PPN → 400; ubah draf → `editors` bertambah; lampiran unggah /
  unduh / hapus hanya saat draf; t1_config untuk `tagihan_biaya.aktif` (PT lain tidak ikut). Tiga peran baku. U9
  kampanye vendor non-produk di PT menyala → `ap_ledger=biaya`, PT mati → usaha.
- [x] Implementasi; hijau + KFT1, PRT9, uji kampanye; commit `[G4-C] T5 tagihan biaya: buat, ubah, lampiran`.

### Task 6: Tagihan biaya — ajukan, setujui, tolak, batal (kontrol dua orang)

**Files:** Modify `expense_bill_service.py`, `routers/expense_bills.py`, `routers/vendor_bills.py` (cabang
`bill_type="expense"` di submit/approve/reject/cancel; `_post_bill` tanggal tagihan), `kontrol_aksi.py`,
`config_catalog_kontrol.py` (`tagihan_biaya`: titik, izin, batas khusus, sub-judul), `approval_kinds.py`
(`vendor_bill.biaya`), `services/budget_service.py` (multi-baris); Test `backend/tests_mem/test_G4C_T6_tagihan_biaya_putus.py`.

- [x] Uji merah: U1 Rp777.000 → diposting pengaju, Cr 2-1120. U2 Rp1.000.001 → `pending_approval` + `kontrol_potret`;
  pembuat / pengubah draf menyetujui → 403; orang lain → terposting; pemegang `putus_sendiri.tagihan_biaya` (Admin)
  pembuat → lolos tercatat (M7 a); satu-satunya pemegang `expense_bill.approve` di PT → lolos (O0-1). Batas dinaikkan
  sesudah diajukan → potret tetap. U6 batal terposting belum dibayar → jurnal pembalik; sesudah dibayar → 400; tolak →
  kembali draf beralasan. U7 periode tanggal tagihan tertutup → 409 tanpa tulisan; akun 2-1120 nonaktif / jurnal
  dipaksa gagal → `gl_status=failed` → ulang dari Posting Gagal → satu jurnal. U8 lampiran wajib (PT itu) → ajukan
  tanpa lampiran 409. U10 anggaran per akun baris (mode blok → 400 menyebut akun). Rute umum `/vendor-bills/{id}/approve`
  untuk tagihan biaya memakai aturan yang sama.
- [x] Implementasi; hijau + KFT6, kontrol G2-C1, PK05; commit `[G4-C] T6 tagihan biaya: ajukan, setujui, tolak, batal`.

### Task 7: Bayar, kontrabon, selisih untuk jenis hutang biaya (M25)

**Files:** Modify `routers/vendor_bills.py` (pay/void: izin per jenis), `services/ap_payment_service.py`,
`services/contra_bon_service.py`, `services/payment_variance_service.py`, `services/finance_case_actions.py`,
`services/custom_role_service.py` + `bootstrap.py` (migrasi `g4c:izin-bayar-tagihan-biaya`), `tests_mem/test_PRT9_izin_bawaan.py`
(`JUMLAH_MIGRASI` +1); Create `scripts/blueprint/lapor_izin_bayar_tagihan_biaya.py` (mode lapor); Test
`backend/tests_mem/test_G4C_T7_bayar_kontrabon.py`.

- [x] Uji merah: U4 bayar tagihan biaya dengan `vendor_bill.pay` saja → 403; dengan `expense_bill.pay` → Dr 2-1120 /
  Cr kas; kunci sama dua kali → satu kas; lebih bayar → 400 (tanpa kas). U5 kontrabon campur tagihan usaha & biaya →
  400; kontrabon biaya: potongan retur beli / uang muka / selisih 3-way → 400, denda & potongan lain → Dr 2-1120;
  bayar kontrabon biaya tanpa `expense_bill.pay` → 403. Selisih bayar: hapus sisa biaya → Dr 2-1120 / Cr pendapatan
  lain; jadi uang muka → ditolak. Kasus keuangan uang muka/refund untuk vendor non-produk → ditolak berkalimat. Migrasi:
  peran kustom berizin `vendor_bill.pay` mendapat `expense_bill.pay` sekali; pencabutan sesudahnya bertahan.
- [x] Implementasi; hijau + PK05, uji kontrabon, PRT9; commit `[G4-C] T7 bayar & kontrabon tagihan biaya`.

### Task 8: Pembaca hutang per jenis + saringan izin tagihan biaya

**Files:** Modify `routers/vendor_bills.py` (daftar, rincian, status-counts, summary `by_ledger`/`?ledger=`, rekonsiliasi
per jenis, by-supplier), `services/vendor_kind.py` (`saring_tagihan`), `services/ap_party_service.py`,
`services/party_card.py` (bagian tagihan), `services/work_desk_service.py` (hutang jatuh tempo), `services/home_service.py`
(papan), `scripts/verify_data_integrity.py` (invarian biaya); Test `backend/tests_mem/test_G4C_T8_pembaca_hutang.py`.

- [x] Uji merah: U8 rekonsiliasi usaha tidak berubah oleh tagihan biaya (angka sama sebelum/sesudah satu tagihan biaya
  terposting); rekonsiliasi biaya selisih 0; `by_ledger` usaha/biaya dengan kolom umur `ap.aging_buckets`; `?ledger=biaya`
  hanya tagihan biaya. Peran Tanpa Acuan `vendor_bill.view` saja: daftar, rincian (404), ringkasan, by-supplier, meja
  jatuh tempo tanpa tagihan biaya; `expense_bill.view` saja: hanya tagihan biaya. Invarian integritas biaya hijau.
- [x] Implementasi; hijau + G2D_T4, MNT3, uji meja; commit `[G4-C] T8 pembaca hutang per jenis + saringan izin`.

### Task 9: Antrean tagihan biaya (Pusat Persetujuan + Meja Keuangan + pratinjau)

**Files:** Modify `services/approval_backlog_service.py`, `services/desk_queue_access.py`, `nominal_registry.py`,
`services/work_desk_service.py` (antrean `tagihan_biaya`), `scripts/guardrails/verify_approval_queues.py` (`DOOR_QUEUE`),
`frontend/src/features/finance/FinanceDesk.jsx`, `features/sales_admin/workDeskApi.js`,
`features/documents/preview/docPreviewRegistry.js` + `bodies/VendorBillPreview.jsx`; Test
`backend/tests_mem/test_G4C_T9_antrean.py`, jest `VendorBillPreview` cabang biaya.

- [x] Uji merah: U1 antrean `vendor_bill` tidak menghitung tagihan biaya; `expense_bill` menghitungnya; tombol baris
  `expense_bill.approve` → `/expense-bills/{id}/approve`. U2 jenis `vendor_bill.biaya` ber-`queue_key` `expense_bill`.
  U3 Meja Keuangan: Tanpa Acuan `expense_bill.approve`+`view` → meja terbuka berisi `tagihan_biaya`; `vendor_bill.view`
  saja → tanpa antrean itu. U4 penjaga nominal G3-C (T4 U4, T6 U4b) hijau. Penjaga `verify_approval_queues` (statik) hijau.
- [x] Implementasi; hijau + G3C_T4/T6, G2C2/G3A meja; commit `[G4-C] T9 antrean tagihan biaya`.

### Task 10: Layar tagihan biaya

**Files:** Create `frontend/src/features/purchasing/ExpenseBillModal.jsx`, `__tests__/ExpenseBillModal.test.jsx`; Modify
`features/purchasing/VendorBillsView.jsx` (saring Jenis, tombol "Buat tagihan biaya"), `VendorBillDetailPanel.jsx`
(cabang biaya: baris akun, lampiran, Ajukan/Setujui/Tolak/Batalkan), `features/finance/ap/ExpenseVendorDetail.jsx`
(tombol Buat tagihan).

- [x] Uji merah (jest): modal menjumlah baris, PPN, mengirim `Idempotency-Key`, konfirmasi menyebut nominal dan PT
  (N5), tombol mati saat "Semua PT", catatan batas dari `/expense-bills/meta`; detail tagihan biaya menampilkan uraian &
  akun tanpa kolom PO.
- [x] Implementasi; hijau; penjaga UI tanpa baris baru; commit `[G4-C] T10 layar tagihan biaya`.

### Task 11: Dokumen + catatan rencana

**Files:** `ENTITY_REGISTRY.md`, `memory/PRD.md`, `docs/KN_32_GLOSARIUM_BAHASA_ANTARMUKA.md`, rencana ini (centang +
catatan pelaksanaan). `CODEBASE_MAP.md`, `configKeyIndex.json`, `petaEndpointIzin.json` dibangkitkan lead saat gabung.

- [x] Perbarui dokumen; commit `[G4-C] T11 dokumen vendor biaya`.

## Catatan pelaksanaan (29–30 Nov)

Commit per tugas (basis `c5c7411`, rencana `fc39d99`): T1 `514831d` · T2 `557a28d` · T3 `5b8b960` · T4 `93ac824` ·
T5 `fcba6ea` · T6 `9819bd0` · T7 `4121629` · T8 `4da0acf` · T9 `caeaf24` · T10 `ab838e8` · T11 (commit dokumen ini).
Laporan lengkap pelaksana (tabel butir, peta dampak, pengaturan & izin baru, penyimpangan, titik henti, uji) diserahkan ke
lead; ringkasan keputusan pelaksana yang menyimpang dari teks rencana:

* **Pilihan pemasok kampanye** (`/marketing/vendor-options`) tetap memuat semua pemasok (non-produk di atas) sampai F10;
  menyempitkannya sekarang memutus kampanye berjalan (anti-tujuan §2).
* **Tab menu** "Pemasok Non-produk" memakai daftar peran (`admin`, `manager`, `finance`) — tab tanpa peran tampil di semua
  peran bawaan pada model statik menu; jangkauan dicatat di `roleReach`.
* **Dokumen kas** tidak menyimpan `ap_ledger`; akun hutang kas keluar dibaca dari dokumen rujukannya
  (`gl_service.akun_hutang_rujukan`) — satu sumber, dijaga INV-HB-01.
* **Glosarium**: teks pengguna memakai "pemasok" (INV-CFG-TXT melarang "vendor"); nama teknis (`vendor_kind`,
  `/expense-vendors`) tetap.
* **Visibilitas tagihan biaya** (T8) juga di kartu pemasok bagian Tagihan (`services/party_card.py`, wilayah G4-A —
  dua baris saringan, sebutkan saat gabung) dan unduhan (`vendor_bills` = Hutang Usaha, dataset baru `expense_bills`).
* **`/expense-bills/meta`** membawa pilihan pemasok aktif supaya pembuat tagihan biaya tidak butuh `vendor_biaya.view`.
* **Belum dikerjakan** (di luar VB-1/VB-2 atau menunggu): voucher biaya masuk/forwarder ke pemasok non-produk (M22),
  pembaca hutang Tanya KN/analitik (`ai_tools.vendor_bills_due`, `analytics_catalog.AP_PERMS`, `doc_refs`) yang masih
  memakai `vendor_bill.view` tanpa saringan jenis, jenis cetak khusus tagihan biaya (memakai cetak `vendor_bill`).
* **Berkas bangkitan** `frontend/src/features/__tests__/data/petaEndpointIzin.json` basi untuk rute G4-C (uji SW06 dan
  G3A_T6 `test_peta_endpoint_izin_tidak_basi` merah sejak T2) — dibangkitkan lead saat gabung bersama `CODEBASE_MAP.md`
  dan `configKeyIndex.json`.
