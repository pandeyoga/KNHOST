# Telusur: vendor non-produk (ATK, sewa, listrik, jasa, ekspedisi) dikelola Finance, hutang terpisah dari pemasok produk

Penelusuran baca-saja di HEAD (tanpa mengubah berkas). Semua rujukan `path:baris` relatif ke `/home/user/KNHOST`.
Keputusan terkait: F4 `docs/keputusan/2026-11-25_DAFTAR_KEPUTUSAN_TERBUKA.md:83` (disetujui "Ya"; urutan F5 di `:84` menaruh F4 paling akhir).

## 1. Model pemasok hari ini

### 1.1 Koleksi `suppliers`
* Satu koleksi, prefix `sup_`, kode `SUP-`: `backend/routers/suppliers.py:1-5, 27-29`.
* Dokumen baru berisi: `code, name, npwp, pic_name, phone, email, address, city, goods_type (teks bebas), payment_term_code,
  lead_time_days, entity_id, notes, status, origin_type (local|import), country, lokasi, return_policy, bank, label_pattern`
  (`backend/routers/suppliers.py:87-111`; skema `backend/schemas_purchasing.py:173-203`).
* **Tidak ada** kolom jenis/kategori pemasok (`supplier_type`, `kind`, `category`): pencarian `supplier_type` di `backend/` nihil
  untuk koleksi ini. `goods_type` hanya teks yang ikut dicari (`suppliers.py:43`).
* Satu-satunya pembeda jenis: `partner_kind` ("entity" untuk PT grup, "supplier") dan `group_entity_id`, ditulis otomatis oleh
  `backend/services/group_partner_service.py:51-53, 138, 170, 185`. Baris "Entitas grup" tidak boleh dibuat manual (`suppliers.py:72-79`)
  dan tidak boleh ditagih sebagai pemasok biasa (`group_partner_service.py:256`).
* Cakupan PT: `suppliers` termasuk koleksi scoped, baris global `entity_id="all"` tetap terlihat (`backend/entity_scope.py:142, 342`;
  `resolve_list_scope_inherit` di `entity_scope.py:711-736`). Jadi vendor bisa per-PT atau bersama (`all`) tanpa kode baru.
* Daftar `GET /suppliers` hanya menyaring `status` dan PT (`suppliers.py:32-48`); tidak ada saringan jenis.

### 1.2 Siapa yang mengelola (izin `supplier.*`)
* Izin: `view/create/update/delete` (`backend/permissions_config.py:80, 226`).
* Pemegang bawaan penuh: **admin** (`:80`) dan **manager** (`:226`).
* **Finance hanya `view`** (`:418`), dengan alasan tertulis: sisi hutang tertutup, master hanya baca (`:408-417`).
* **MD hanya `view`** (`:524`) untuk `supplier`, `supplier_item`, `supplier_contract`; MD membeli bahan lewat `purchase_order.create_bahan` (`:526`).
  Catatan: ucapan pemilik "dikelola MD" belum cocok dengan izin bawaan; menu Supplier tampil di Meja MD
  (`frontend/src/features/sales/mobile/MobileMdApp.jsx:53`, nav MD `frontend/src/config/roles.js:315-338`) tetapi tulisnya admin/manager atau peran kustom.
* Menu Supplier ada di modul akses "Pemasok & Makloon" bersama master makloon, kontrak, barang pemasok, PO
  (`backend/access_modules.py:54-62`). Finance tidak punya menu `suppliers` di nav-nya (`frontend/src/config/roles.js:266-314`).
* Sakelar "hak tidak bisa dinaikkan sendiri" memasukkan `supplier.delete` ke daftar izin berisiko (`access_modules.py:570`).

### 1.3 Layar
* Daftar & form master: `frontend/src/features/purchasing/SuppliersView.jsx` (izin `supplier.create/update/delete` di `:77-79`,
  daftar berhalaman `/suppliers` di `:85`; rute `AppViewRouter.jsx:357`).
* Kartu 360: `frontend/src/features/purchasing/Supplier360Panel.jsx`, dibuka dari kartu pihak `frontend/src/features/finance/cards/partyCards.jsx:25, 78, 103`;
  datanya `GET /suppliers/{id}/360` → `backend/services/supplier_service.py:303-` (profil + PO + tagihan + retur + scorecard + hutang).
* Layar lain yang memuat `/suppliers` (semua akan ikut "melihat" vendor non-produk bila tidak disaring): PO (`features/admin/PurchaseOrderManagement.jsx`),
  RFQ, PR, retur beli, kontrabon, kontrak, harga & barang pemasok, blanket PO, makloon wizard, Kasus Keuangan (`features/finance/cases/FinanceCasesView.jsx`),
  sampel R&D (`rnd/SampleSendModal.jsx`). Hasil `grep`: 47 berkas backend non-uji membaca `db.suppliers`, mis. `purchase_requisition_service.py:475`,
  `product_route_service.py:342`, `rnd_sample_service.py:235`, `alert_service.py:126`, `contra_bon_reminder.py:143`.

### 1.4 Apakah sudah ada vendor non-produk?
Ya, tapi **tersebar dan tanpa master/penanda jenis**:
| Perwujudan | Bukti |
|---|---|
| Vendor kampanye: tagihan tanpa PO, pemasoknya dipilih dari `suppliers` yang sama, `bill_type="campaign_expense"` | `backend/services/marketing_cost_service.py:155, 196-200`; daftar pilihan `backend/routers/marketing.py:211-219` (hanya menyaring PT, status, `group_entity_id`; bukan jenis) |
| Mitra makloon: master terpisah `makloons`, tapi tagihan jasa disimpan di `vendor_bills` dengan `supplier_id=makloon_id`, `bill_type="makloon_service"` | `backend/routers/makloons.py:1-4`; `backend/services/makloon_order_service.py:1118-1125` |
| Penyedia jasa landed cost (forwarder/bea cukai/asuransi): hanya **teks** `provider_name`, bukan master; hutangnya dokumen `landed_cost_vouchers`, dikapitalisasi ke persediaan | `backend/schemas_purchasing.py:303-306`; `backend/routers/landed_cost.py:64, 143, 163`; `gl_service.py:3518, 3786` |
| Ekspedisi/kurir, sewa, listrik, ATK: **tidak ada master**; hanya akun beban di COA (6-2000, 6-3000, 6-4100 ATK, 6-4300 cetak, 6-4400, 6-4500 ekspedisi, 6-4600) | `backend/services/gl_service.py:136-146` |

## 2. Alur hutang (payables)

### 2.1 Tagihan wajib PO?
* **Ya untuk tagihan umum**: `VendorBillCreate.po_id: str` tanpa nilai bawaan, komentar "wajib — 3-way match" (`backend/schemas_purchasing.py:263-264`);
  `POST /vendor-bills` langsung `find_one` PO dan 404 bila tidak ada (`backend/routers/vendor_bills.py:291-299`).
  Baris tagihan butuh `product_id` dan `billed_qty` (`schemas_purchasing.py:254-260`); 3-way match di `vendor_bill_service.py:104-`.
* **Pengecualian terbukti**: dua jalur sudah menulis `vendor_bills` dengan `po_id=""`: kampanye (`marketing_cost_service.py:196-218`, diselesaikan lewat
  `approve_vendor_bill` cabang khusus `vendor_bills.py:610-612, 651-653`) dan jasa makloon (`makloon_order_service.py:1118-1125`).
  Kode sudah mengantisipasi "tagihan tanpa PO berakun beban": periksa anggaran saat setuju (`vendor_bills.py:625-638`; `budget_service.py:839-`,
  `docs/blueprint/unit/PK-39.md:35, 183`) dan GR/IR dilewati (`vendor_bill_service.py:430`).
* Jadi **F4 bukan memulai dari nol**: pola `campaign_expense` (baris satu jasa, `expense_account_code`, status `pending_approval`, persetujuan Finance, SoD) adalah cetakan terdekat.

### 2.2 Akun hutang: satu akun kontrol
* Semua tagihan terposting: Dr GR/IR (atau akun beban untuk kampanye) + PPN Masukan / **Cr `ACC_HUTANG` = 2-1100 "Hutang Usaha"**
  (`gl_service.py:173`, `post_vendor_bill` `:2648-2706`, baris kredit `:2701`; debit kampanye `:2674-2676`).
* Kunci registri `pembelian.hutang` default 2-1100, `control="hutang"` (akun kontrol buku pembantu) (`backend/services/gl_mapping_registry.py:119-120`).
* Pembayaran juga dikunci ke 2-1100 menurut `ref_type`: `vendor_bill`, `contra_bon`, `landed_cost` semuanya `contra = ACC_HUTANG`
  (`gl_service.py:3772-3786`). Nota debit retur basis hutang `:3453`. Ringkasan buku besar membaca `code == ACC_HUTANG` (`:5226`).
  14 pemakaian literal `ACC_HUTANG` di `gl_service.py` + `finance_case_actions.py:580, 1069`, `makloon_loss_service.py:138`,
  `posting_registry.py:493`, `repair_order_service.py:377`.
* Akun hutang terpisah lain yang sudah ada sebagai preseden: 2-1250 IC-AP (`gl_service.py:175`), 2-1650 Hutang Reimburse Karyawan (`:178`),
  2-1500/1600/1700/1800 insentif/gaji/BPJS/PPh21 (`:194-199`). Tidak ada akun "Hutang Biaya/Lain-lain" (pencarian `Hutang Biaya`, `2-1120` nihil).
* Pemisahan akun yang sudah dijaga mesin: `AKUN_TERPISAH` (uang muka karyawan vs uang muka pemasok) ditegakkan `gl_mapping_service.set_mapping`
  (`gl_mapping_registry.py:215-223`), pola yang bisa ditiru untuk "hutang usaha vs hutang biaya".

### 2.3 Kontrabon, bayar, uang muka
* Kontrabon: satu dokumen per pemasok per siklus (`backend/services/contra_bon_service.py:14, 394-`); `billable_bills(supplier_id, ...)` hanya menyaring `status="posted"`,
  tidak memeriksa PO (`:394-398`). Potongan: retur beli `ap_credit` dan uang muka pemasok (`:421-473`). Pengingat per pemasok `contra_bon_reminder.py:143`.
* Bayar: satu pintu `ap_payment_service` (niat bayar `ap_payment_intents`, `:1-20`) untuk `vendor_bill` dan `contra_bon` (`:24-27`); layar `PaySupplierModal`/`PayManyBillsModal`
  (`frontend/src/features/finance/ap/PayManyBillsModal.jsx`). Idempotensi dan periode dijaga di sana.
* Uang muka pemasok KB-4: akun 1-1410 lewat pembantu `akun_uang_muka_pemasok`, aktif per PT sesudah `supplier_advance_cutover`
  (`gl_service.py:304-317`; `gl_mapping_registry.py:124-127`). Dipakai kelebihan bayar `ap_advance` (`gl_service.py:3778`).
* Hutang per pemasok: `ap_party_service` (`:1-30`), `GET /vendor-bills/payables/by-supplier` (`vendor_bills.py:134-149`), layar
  `frontend/src/features/finance/ap/APBySupplierView.jsx:13, 66`. Umur hutang `vendor_bill_service.py:244-258`; pembaca tunggal `open_payables :259-278`.
* Izin tagihan: `vendor_bill` view/create/update/approve/reject/pay dipegang admin dan manager (`permissions_config.py:88, 234`). **Finance hanya `approve, reject`
  (`:424`) + `view, pay` (blok MN-T1, `:833`); Finance tidak punya `vendor_bill.create`**. Persetujuan memakai Aturan Persetujuan + `kontrol.tagihan_pemasok`
  (pembuat ≠ penyetuju) (`vendor_bills.py:603-624`; `config_catalog_kontrol.py:50`; kampanye `:53`; bayar `:82`).

### 2.4 Bisa membawa baris beban?
* Skema `VendorBillCreate` tidak: hanya `items` berproduk (`schemas_purchasing.py:254-270`). Di data, tagihan kampanye menyimpan satu baris `unit="jasa"` dan
  satu `expense_account_code` (`marketing_cost_service.py:196-205`); akun divalidasi harus `expense`, postable, aktif (`:28-34`).
  Tidak ada tagihan multi-baris beban, lampiran, atau jadwal berulang.

## 3. Jalur biaya hari ini

| Biaya | Jalur sekarang | Bukti | Lawan-transaksi? | Saldo hutang? |
|---|---|---|---|---|
| ATK, listrik, sewa, kurir, jasa | **Kas keluar manual** (`POST /cash-transactions`): kategori Operasional/Lain; kata kunci menentukan akun (sewa → 6-2000, listrik/air/internet → 6-3000, operasional → 6-4000, lainnya 6-4000) | `gl_service.py:214-224, 3795-3799`; kategori terbuka `frontend/.../cashCategories.js:14-18`; skema `schemas_purchasing.py:220-231` | **Tidak**: tidak ada field vendor/payee, hanya `description` teks | **Tidak**: langsung Dr beban / Cr kas, tidak melewati hutang |
| Kas keluar > batas | Pengajuan dua orang `PKK-` (`kontrol.kas_keluar_manual`, bawaan batas Rp 1 juta) | `cash_out_request_service.py:1-30` | Tidak | Tidak |
| Pembelian/Gaji lewat kas manual | **Ditutup** untuk kas manual baru; belanja kecil kantor disuruh pakai Operasional | `cash_ledger.py:60-77`; `cashCategories.js:8-10` | – | – |
| Kas kecil / LPJ | Uang muka (PD) → LPJ baris: `description, qty, unit_price`; **tanpa vendor, PPN, lampiran** | `schemas_cash_advance.py:11-20`; audit FY-14 `docs/finance/AUDIT_KEUANGAN_2026-11-13.md:250`; `cash_advance_service.py` | Tidak | Hanya kelebihan LPJ → 2-1650 (`gl_service.py:178, 3790-3791`) |
| Jurnal manual | Diketik ulang tiap bulan; belum ada templat/jadwal | `docs/audit/kas-bank-otomasi-2026-11-25/ANALISIS_TUNAI_BANK_OCR_OTOMASI.md:328` (F2) | Tidak | Hanya bila diketik manual ke 2-1100 (risiko akun kontrol) |
| Tagihan biaya rutin | **Tidak ada jalur**: "Akibatnya biaya rutin lewat kas manual atau PO pura-pura" | `ANALISIS...md:335, 353` | – | – |
| Ekspedisi pembelian | Landed cost (kapitalisasi ke persediaan), penyedia hanya teks | `routers/landed_cost.py:64, 163` | Teks saja | Ya, tapi di dokumen voucher + 2-1100 (`gl_service.py:3786`) |

Kesimpulan: untuk vendor non-produk tidak ada satu pun jalur yang menyimpan **siapa** vendornya sekaligus **berapa hutangnya**; hanya kampanye yang mendekati.

## 4. Persyaratan pemisahan

### 4.1 Pilihan rancangan (fakta pendukung, bukan keputusan)
| Pilihan | Untung | Rugi / bukti risiko |
|---|---|---|
| A. Satu master `suppliers` + bendera jenis (`vendor_kind`/`party_class` = produk \| biaya) | Murah: tagihan, kontrabon, bayar, kartu 360, umur sudah berbasis `supplier_id`; preseden `partner_kind` (`group_partner_service.py:51-53`) | **47 pembaca `db.suppliers`** dan puluhan layar harus disaring agar vendor ATK tak muncul di PO/RFQ/PR/scorecard/retur (§4.3); izin `supplier.*` sama → MD yang mengelola master bisa melihat/mengubah vendor biaya |
| B. Master baru `expense_vendors` (prefix `ven_`) seperti `makloons` yang dipisah dari `suppliers` | Pemisahan izin dan layar bersih (`makloon` punya izin sendiri `permissions_config.py:8-10`); tak menyentuh 47 pembaca | `vendor_bills.supplier_id` dan `ap_party_service`, `contra_bon`, `open_payables` mengira pemasok; makloon sudah membuktikan biayanya (id makloon dipakai sebagai `supplier_id`, `makloon_order_service.py:1118-1125`); perlu kartu & daftar baru |
| C. Akun kontrol terpisah "Hutang Biaya" (mis. 2-1120, kunci `hutang.biaya_vendor`, `control` baru) | Saldo buku besar terpisah nyata: neraca dan rekonsiliasi buku pembantu ↔ GL tak bercampur; tegas "tidak disatukan" | Wajib mengubah tiga hal yang kini literal 2-1100: kredit tagihan (`gl_service.py:2701`), lawan kas bayar per `ref_type` (`:3772-3786`), pembaca saldo (`:5226`) + `CONTROL_LEDGERS`/rekonsiliasi PK-36 (`gl_mapping_registry.py:43`); akun harus dipetakan per PT (`remap`) |
| D. Satu akun 2-1100 + jenis di sub-buku saja | Perubahan GL nol | Neraca tetap satu angka "Hutang Usaha"; pemisahan hanya di laporan sub-buku; tidak sesuai "jangan disatukan" bila yang dimaksud pemilik juga di buku besar |

### 4.2 Izin: Finance mengelola, MD tidak (berbasis izin, bukan nama peran)
* Standar: wewenang hanya dari izin; dilarang `role_in`/`roleIs` (`docs/blueprint/02_STANDAR.md:117-127`, Z1-Z2). Menambah izin = empat tempat: `DEFAULT_PERMISSIONS`,
  `MODULE_CATALOG`, endpoint + `can(...)`, uji peran kustom (`:131-141`).
* Izin baru yang akan perlu, mis. sumber daya `vendor_biaya` (`view/create/update/delete`) dan `expense_bill` atau memakai `vendor_bill.create` yang sudah ada.
  Bawaan: admin + manager + **finance**; MD dan peran lain TIDAK. Bawaan Finance sekarang tak punya `vendor_bill.create` (§2.3) sehingga perlu penambahan
  eksplisit lewat pola blok `MNT1_DEFAULT_PAIRS` (`permissions_config.py:825-840`, instalasi lama tersinkron `bootstrap.sync_permission_modules`).
* Preseden "Finance tidak boleh sisi hutang" harus dibalik dengan sadar: `permissions_config.py:408-417` ("sisi hutang tetap tertutup keputusan E8.1b"), dan
  `frontend/src/config/roles.js:226-231` mencabut menu Hutang dari peran lain. Perlu persetujuan pemilik karena itu keputusan tertulis lama.
* Pemisahan tugas: pembuat ≠ penyetuju lewat `dual_control` (`config_catalog_kontrol.py:50-53`); kunci kontrol baru `tagihan_biaya` mengikuti `_a(...)` (`:50`) dan peta rute (`:131-134`).
* Modul akses: modul baru di `access_modules.py` (mis. "Biaya & Vendor") agar bisa diberikan per peran kustom tanpa menyertakan "Pemasok & Makloon" (`:54-62`).

### 4.3 Daftar/laporan yang menampilkan "supplier" dan perlu saringan (bila opsi A)
* `GET /suppliers` (`suppliers.py:32-48`) dan `SuppliersView` (`:85`); `marketing/vendor-options` (`marketing.py:211-219`).
* Pemilih pemasok di PO/RFQ/PR/blanket PO/kontrak/harga/barang pemasok/retur beli (daftar di §1.3); `purchase_requisition_service.py:475`,
  `product_route_service.py:342`, `rnd_sample_service.py:235`, `ai_forecast.py:31`, `ai_actions.py:87`.
* Scorecard (`supplier_service.py` `compute_scorecard`) dan 360 (`supplier_360 :303`) mengukur on-time/lead-time/reject: tak bermakna untuk vendor biaya.
* Hutang: `payables/summary`, `by-supplier` (`vendor_bills.py:78-149`), `open_payables`, `ap_party_service`, `cashflow_forecast_service.py:105`,
  kontrabon & pengingat (`contra_bon_service.py:394`; `contra_bon_reminder.py:143, 187`), `GR/IR` (`vendor_bill_service.py:426-`), Kasus Keuangan
  (`FinanceCasesView.jsx`), kartu pihak (`partyCards.jsx`).
* Laporan GL: neraca/ringkasan memakai `ACC_HUTANG` (`gl_service.py:5226`), konsolidasi `consolidation_service.py:101`, audit RP-01/RP-07
  (`docs/finance/AUDIT_KEUANGAN_2026-11-13.md:299, 304`: daftar hutang dipotong 2.000 faktur, umur berlabel salah) ikut mempengaruhi bila dua kelompok hutang dipisah.

## 5. Pakai ulang vs baru

| Komponen | Status | Ukuran | Catatan |
|---|---|---|---|
| Tagihan tanpa PO (F4) | Pakai ulang pola `campaign_expense` (`marketing_cost_service.py:196-218`) + akun beban tervalidasi + periksa anggaran (`vendor_bills.py:625-638`) | M | Perlu skema `VendorBillCreate` baru (`bill_type="expense"`, multi-baris beban, lampiran) |
| Master vendor non-produk | **Baru** (opsi A: bendera + saringan; opsi B: koleksi baru) | A: M-L (saringan di banyak layar); B: L | Kartu vendor, daftar, rekening bank (`_clean_bank` `suppliers.py:51-60` bisa dipakai), NPWP, termin |
| Akun hutang terpisah (2-1120) | **Baru** | M-L | Registri + 3 titik `ACC_HUTANG` + rekonsiliasi buku pembantu + seed COA + migrasi pemetaan per PT |
| Kontrabon | Pakai ulang | S-M | Per pemasok; perlu terima vendor biaya + akun hutang yang benar |
| Bayar (PayManyBills, `ap_payment_service`) | Pakai ulang | S-M | Lawan kas per `ref_type` harus memilih akun hutang yang benar (§2.2) |
| Hutang per pemasok & umur | Pakai ulang | S-M | Tambah kelompok/saringan jenis; kartu 360 versi ringkas tanpa scorecard |
| Persetujuan dua orang & anggaran | Pakai ulang (`dual_control`, `approval_policy_service`, `budget_service`) | S | Kunci kontrol + jenis Aturan Persetujuan baru (`vendor_bill.biaya`) |
| Tagihan berulang | **Baru** | M | Jadwal bulanan, draf dibuat sistem lalu disetujui (selaras F2 jurnal berulang); pakai `scheduler_service` |
| Izin & modul akses | Pakai pola yang ada | S | Empat tempat §3.2 `02_STANDAR.md:131-141` + peta menu Finance |
| Kas manual biaya ditutup/dialihkan | Perubahan kebijakan (preseden: kategori Pembelian/Gaji ditutup `cash_ledger.py:60-77`) | S | Hanya bila pemilik setuju; sisakan petty cash kecil |
| Piutang vendor (refund/deposit) | **Baru** atau pakai uang muka | M | Uang muka pemasok 1-1410 khusus pemasok produk (`gl_mapping_registry.py:124`); vendor biaya butuh akun sendiri bila dipisah |

## 6. Pertanyaan untuk pemilik

1. **Pemisahan di buku besar atau hanya di sub-buku?** Akun kontrol terpisah ("Hutang Biaya", sisi neraca terpisah) atau tetap 2-1100 dengan jenis vendor? (§4.1 C vs D)
2. **Satu master atau master terpisah?** Vendor biaya di daftar Supplier yang sama (diberi jenis) atau layar/izin sendiri di bawah Keuangan? Finance saat ini tak punya menu Supplier (`roles.js:266-314`).
3. **Siapa mengelola?** Setuju Finance mendapat `create/update` vendor biaya dan `vendor_bill.create`, sedangkan MD tidak? Ini membalik catatan E8.1b (`permissions_config.py:408-417`).
4. **Milik PT mana?** Vendor biaya per PT (mis. sewa gedung PT tertentu) atau bersama grup (`entity_id="all"`)? Hutang antar-PT tetap lewat 2-1250.
5. **Piutang ke vendor biaya** (deposit sewa, refund, uang muka jasa): perlu dicatat? Bila ya, akun aset terpisah (bukan 1-1410 pemasok).
6. **Ambang persetujuan** F4: batas nominal "dua orang" untuk tagihan biaya berbeda dari tagihan pemasok produk (`kontrol.tagihan_pemasok`)? Penyetuju siapa (Finance membuat, Manajer menyetujui)?
7. **Tagihan berulang**: sistem membuat draf tiap bulan lalu disetujui, atau terposting otomatis? Berhenti di tanggal akhir kontrak? Nominal tetap atau diubah tiap bulan (listrik)?
8. **Kas manual untuk biaya**: setelah ada tagihan biaya, kategori Operasional/Lain di kas manual dibatasi (nominal kecil saja) agar biaya besar wajib lewat tagihan?
9. **Landed cost / ekspedisi pembelian** (jasa angkut barang masuk): tetap dokumen landed cost (kapitalisasi), atau penyedianya jadi vendor biaya juga? Dan vendor kampanye (kini campur di `suppliers`, `marketing.py:219`) dipindah ke jenis vendor biaya?
10. **Data lama**: ada pemasok sekarang yang sebenarnya vendor biaya (kampanye, jasa)? Perlu skrip migrasi jenis; STOP & ASK untuk data nyata (`docs/blueprint/00_ATURAN_EKSEKUSI.md` §6).

## 7. Risiko dan hal yang perlu dicek ulang sebelum membangun
* Daftar hutang dipotong diam-diam dan umur salah label (RP-01, RP-07) harus dibereskan atau dimasukkan karena kelompok baru akan memakai pembaca yang sama (`AUDIT_KEUANGAN...:299, 304`).
* Jurnal tagihan gagal tanpa penanda (GL-02) dan bayar faktur tanpa kunci idempotensi (SL-02) di jalur `vendor_bills.py` yang sama (`AUDIT_KEUANGAN...:137, 145`); tinjau status di HEAD (sebagian sudah ✔, `ap_payment_service` kini satu pintu).
* Analisis kode audit dibuat di `cd6963a` (`AGENTS.md`, bagian Keuangan); cek ulang di HEAD sebelum memperbaiki.
* Lampiran bukti tagihan wajib (F4 / analisis `:353`: "lampiran wajib") belum ada pada skema tagihan; LPJ juga belum (FY-14).
