# Rancangan — Vendor non-produk, tagihan biaya tanpa PO (F4), tagihan & jurnal berulang (F2)

Tanggal: 29 Nov 2026 · HEAD saat recon: `1fa51f2`. Keputusan pemilik: `docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md`
§F (**F1–F10 "ya semua"**, 29 Nov) dan `docs/keputusan/2026-11-25_DAFTAR_KEPUTUSAN_TERBUKA.md:81` (F2 jurnal berulang = draf +
setuju) & `:83` (F4 tagihan biaya tanpa PO). Dasar fakta: `docs/audit/permintaan-pemilik-2026-11-29/04_vendor_non_produk.md`
(dicek ulang di HEAD; dua koreksi di §3.2). Aturan: `docs/blueprint/02_STANDAR.md` §1–§6; `docs/finance/AUDIT_KEUANGAN_2026-11-13.md`
GL-02, SL-02, RP-01, RP-07. Format & ketelitian jalur uang mengikuti `2026-11-28-kas-bank-4-uang-muka-design.md`.
Dokumen ini rancangan saja: belum ada kode, commit, atau perubahan data.

## 1. Maksud

Kata pemilik (29 Nov): *"butuh juga management vendor lain selain supplier namun ini di manage oleh finance bukan MD, misal
vendor ATK, tapi tidak perlu ada inventory nya hanya butuh transaksinya saja yang di track, tapi hutang piutangnya harus jelas
dan jangan disatukan dengan pabrik/vendor untuk produk."*

Jadi ada empat hal. (1) Ada daftar vendor biaya (ATK, sewa, listrik, jasa, kurir, kampanye) yang diurus Finance.
(2) Setiap biaya dari vendor itu tercatat sebagai tagihan dengan nama vendornya, tanpa PO dan tanpa stok. (3) Hutang dan uang
muka ke vendor itu punya saldo sendiri di neraca, terpisah dari hutang pabrik. (4) Biaya rutin tidak diketik ulang tiap bulan.

## 2. Tujuan, bukan tujuan, anti-tujuan

**Tujuan.**
- Satu master pemasok dengan **jenis Produk / Non-produk** (F2). Vendor non-produk dipakai bersama semua PT; tagihannya per
  PT (F4). Menu vendor non-produk ada di Keuangan; daftar Pemasok di Pembelian hanya memuat jenis Produk.
- **Tagihan biaya tanpa PO**: multi-baris, satu akun beban per baris, PPN Masukan, lampiran. Dibuat Finance; MD tidak (F3).
  Di atas Rp1.000.000 disetujui orang kedua; pembuat ≠ penyetuju (F6).
- Akun kontrol **Hutang Biaya** terpisah dari Hutang Usaha (F1). Akun **Uang Muka & Jaminan Vendor Biaya** terpisah dari
  1-1410 Uang Muka Pemasok (F5).
- Bayar, kontrabon, batal, kartu, dan umur hutang memakai pintu yang sudah ada. Umur hutang dan rekonsiliasi ke buku besar
  dipisah per jenis.
- **Templat berulang** untuk tagihan dan jurnal. Tiap bulan lahir sebagai **draf**, lalu disetujui. Nominal boleh diubah
  sebelum disetujui. Templat berhenti di tanggal akhir kontrak (F7, F2).
- Kas manual untuk biaya dibatasi nominal kecil; di atas batas, biaya wajib dicatat sebagai tagihan (F8).
- Daftar usulan reklasifikasi pemasok lama, baca-saja, untuk dicek pemilik (F10). Vendor kampanye dan kurir pindah ke jenis
  non-produk lewat daftar itu; landed cost tetap dikapitalisasi (F9).

**Bukan tujuan:** potong PPh 23/4(2) di tagihan (TX-T3 masih `tahan`); OCR nota (paket E); bayar massal lintas pemasok;
kartu pelanggan/pemasok E1–E7 itu sendiri (paket terpisah; paket ini menyambung ke sana); aset tetap dari vendor non-produk
(tetap lewat form aset, `aset.sumber_hutang`); master penyedia landed cost (tetap teks); kontrak, harga, atau barang pemasok
untuk vendor non-produk; persetujuan berjenjang per peran.

**Anti-tujuan:**
- Pembaruan VPS mengubah pemasok, tagihan, kas, atau jurnal lama.
- Tagihan terbuka berpindah akun hutang setelah dibuat. Bila itu terjadi, tagihan dibukukan di satu akun dan dibayar dari
  akun lain, sehingga saldo satu akun negatif.
- Vendor ATK muncul dan bisa dipakai di PO, RFQ, PR, retur, atau scorecard.
- Finance kehilangan akses yang sudah dipegangnya, atau MD mendapat akses baru.
- Hutang biaya dibukukan lewat jurnal manual.
- Templat berulang melahirkan draf ganda, atau memposting tanpa manusia.
- PT yang belum dinyalakan berperilaku berbeda dari sekarang.

## 3. Keadaan sekarang (recon 29 Nov di `1fa51f2`)

### 3.1 Yang sudah ada dan dipakai ulang
- **Master.** `suppliers` satu koleksi tanpa kolom jenis. Pembeda yang ada hanya `partner_kind`/`group_entity_id`.
  Penjaga tulis `group_partner_service.assert_supplier_not_group_entity` (`:256`) sudah dipanggil di
  `purchase_orders.py:435`, `po_amendment_service.py:71`, `pr_sourcing_service.py:508`, dan `vendor_bills.py:317`. Itu titik
  pasang saringan jenis.
- **Cakupan PT.** Baris `entity_id="all"` terlihat di semua PT (`resolve_list_scope_inherit`). Catatan: `POST /suppliers`
  mengambil PT dari isi permintaan (`suppliers.py:100`).
- **Tagihan wajib PO.** `VendorBillCreate.po_id` wajib (`schemas_purchasing.py:263`). `POST /vendor-bills` langsung mencari
  PO dan menjawab 404 bila tidak ada (`vendor_bills.py:296-299`).
- **Cetakan tagihan tanpa PO.** Tagihan kampanye (`marketing_cost_service.py:180-230`) berisi satu baris `unit="jasa"`,
  `expense_account_code` yang divalidasi sebagai akun beban aktif (`:28-34`), dan status `pending_approval`. Tagihan ini
  disetujui lewat `approve_campaign_bill` (`:232-262`): Aturan Persetujuan `vendor_bill.kampanye`, `dual_control`,
  `preflight_posting`, anggaran, lalu `_post_bill`. Rute umum mencabangkannya di `vendor_bills.py:610-612`.
- **Jurnal tagihan.** `post_vendor_bill` (`gl_service.py:2648-2706`): Dr GR/IR atau beban kampanye (`:2674-2676`) + PPN
  Masukan / **Cr `ACC_HUTANG`** (`:2701`). Tanggalnya `posted_at` lalu `bill_date`. Akun bawaan dialihkan per PT lewat
  `REMAP_BY_DEFAULT` (`gl_mapping_registry.py:224`).
- **Akun hutang ditulis harfiah.** `ACC_HUTANG = "2-1100"` (`gl_service.py:173`) muncul di tiga titik inti yang disebut
  audit. (a) Kredit tagihan `:2701`. (b) Lawan kas bayar per `ref_type` di `_cash_out_contra` `:3772-3786` (`vendor_bill`,
  `contra_bon`, `landed_cost`). (c) Pembaca ringkasan `_entity_financials` `:5226`.
  Jalur lain yang bisa membawa tagihan biaya: potongan kontrabon `post_contra_bon_deduction` (`:2541`), hapus sisa hutang
  `post_ap_variance_writeoff` (`:2955`, pembaliknya `posting_registry.py:493`), dan kasus keuangan
  (`finance_case_actions.py:580, 1069`).
- **Registri.** `pembelian.hutang` bawaan 2-1100 `control="hutang"` (`gl_mapping_registry.py:119-120`). `CONTROL_LEDGERS`
  (`:30`). `AKUN_TERPISAH` ditegakkan `set_mapping` (`:223`). Pembantu `akun_uang_muka_pemasok` (`gl_service.py:304`) adalah
  pola "satu pembantu akun".
- **Bayar dan laporan.** Bayar satu pintu `ap_payment_service`: niat, idempoten, `KINDS` vendor_bill/contra_bon `:24-27`,
  kas `ref_type="vendor_bill"` `:174`, lebih bayar `ap_advance` `:181`. Kontrabon per pemasok (`contra_bon_service.py:394`).
  Pembaca tunggal hutang terbuka `open_payables` (`vendor_bill_service.py:259`), dipakai ringkasan
  `/vendor-bills/payables/summary` (`vendor_bills.py:79`), rekonsiliasi `_ap_reconciliation` (`:181`, membaca
  `pembelian.hutang`), dan kartu 360. Hutang per pemasok ada di `ap_party_service.supplier_rows` (`:98`).
- **Kontrol dua orang.** `config_catalog_kontrol.py`: `tagihan_pemasok` `:50` dan `tagihan_kampanye` `:53`. Batas khusus
  `_BATAS_KHUSUS` `:250` memakai pola `kas_keluar_manual` `:110` (bawaan 1 orang, batas Rp1.000.000, "di atas" berarti lebih
  dari). Daftar `ADMIN_TETAP_DUA_ORANG_AWAL` ada di `:230`. Pembantu: `dual_control.butuh_orang_kedua` (`:52`).
- **Jurnal manual.** Usulan jurnal `journal_proposals` (`journal_proposal_service.py:1-10`): pending → posting → posted |
  rejected. Jurnal manual menolak akun kontrol (`gl_service.py:1018`, `assert_no_control_accounts` `:736`). Tanggal jurnal
  periodik dari `periodic_posting.journal_date` (`:58`, K-13).
- **Penjadwal.** `scheduler_service.JOBS` (`:104`) dengan kunci satu-instans; contoh job berpengaturan
  `lpj_tenggat_reminder` (`:187`).
- **Kas manual.** Kategori ditutup lewat `cash_ledger.kategori_kas_manual_ditutup` (`:68`), dijaga di rute
  (`routers/cash.py:202`) dan kartu Asisten (`ai_cards.py:818`). Pengajuan dua orang di atas batas: `routers/cash.py:228-243`.
- **Lampiran.** Pola LPJ PK-24: `routers/cash_advances.py:193-213` + `storage_service`. Anggaran untuk tagihan tanpa PO:
  `budget_service.bill_budget_targets` (`:839`), satu akun saja.
- **Layar.** Hub Keuangan › Hutang punya 4 tab (`frontend/src/config/hubTabs.js:87-99`). Hub Buku Besar punya 2 tab
  (`:201-204`). Finance mewarisi menu Manajer (`roles.js:266-311`).

### 3.2 Koreksi atas berkas telusur 04 (diverifikasi di HEAD)
1. **Finance sudah memegang `supplier.view/create/update/delete` dan `vendor_bill.create/update`.** Blok K-FIN-01
   (`permissions_config.py:1120-1139`) menyamakan izin bawaan Finance dengan Manajer. Hasil evaluasi `DEFAULT_PERMISSIONS`:
   finance `supplier` = view·create·update·delete, `vendor_bill` = view·approve·reject·pay·create·update, md `supplier` =
   view, tanpa `vendor_bill`. Catatan "sisi hutang tetap tertutup E8.1b" (`:408-417`) dan baris `:418`, `:424` sudah basi.
   Akibatnya, untuk F3 yang kurang bukan izin Finance, tetapi **sumber daya terpisah**. Tanpa itu, siapa pun yang memegang
   `supplier.*` (mis. peran kustom pembelian) ikut mengelola vendor biaya, dan vendor biaya ikut terlihat oleh MD.
2. **GL-02, SL-02, RP-01, dan RP-07 sudah tertutup di jalur hutang.**
   - GL-02: `_post_bill` menjurnal lewat `post_durable` (`gl_status`, PK-18).
   - SL-02: bayar lewat niat idempoten (PK-05), dengan awalan `/api/vendor-bills` dan `/api/ap-payments/` di
     `IDEMPOTENT_PREFIXES`.
   - RP-01 dan RP-07: kueri tanpa batas yang menyaring "belum lunas", kelompok `not_due`, dan rekonsiliasi (PK-41).

   Paket ini wajib memakai pintu-pintu itu. Bahaya regresi barunya: rekonsiliasi `pembelian.hutang` akan menghitung tagihan
   biaya sebagai selisih bila tidak dipisah (§5.12).

## 4. Pendekatan

**Master dan akun.**
- **Dipilih (A):** satu `suppliers` + kolom `vendor_kind`, akun kontrol baru Hutang Biaya, dan tagihan biaya sebagai
  `vendor_bills` `bill_type="expense"`. Bayar, kontrabon, kartu, umur, panel Posting Gagal, dan kunci idempoten sudah
  berbasis `supplier_id` dan `vendor_bills`, jadi semuanya dipakai ulang. Ini sesuai F1 dan F2.
- Ditolak (B), master dan tagihan terpisah (`expense_vendors`, `expense_bills`): bayar, kontrabon, kartu, dan umur
  terduplikasi. Preseden makloon (`makloon_order_service.py:1118-1125`, id makloon dipakai sebagai `supplier_id`)
  menunjukkan bahwa pemisahan seperti ini akhirnya bocor juga. Pendekatan ini juga bertentangan dengan F2.
- Ditolak (C), satu akun 2-1100 dengan pemisahan di buku pembantu saja: bertentangan dengan F1 (neraca tetap satu angka).

**Penentu akun hutang.**
- **Dipilih: dipotret per dokumen saat dibuat** (`ap_ledger` = `usaha` | `biaya`). Bayar, potongan, hapus sisa, dan batal
  memakai potret dokumennya.
- Ditolak: membaca jenis vendor saat bayar. Bila vendor direklasifikasi (F10), tagihan lama yang dibukukan di 2-1100 akan
  dibayar dari 2-1120, dan saldo kedua akun menjadi salah.

**Berulang.**
- **Dipilih: penjadwal melahirkan draf dokumen asli**, yaitu tagihan `draft` atau usulan jurnal `draft`, dengan kunci
  `(templat, periode)` yang unik.
- Ditolak: tombol "buat dari templat" saja (tidak memenuhi F7 "lahir tiap bulan").
- Ditolak: posting otomatis (bertentangan dengan F2 dan F7).

## 5. Rancangan

### 5.1 Model data: jenis vendor
- `suppliers.vendor_kind`: `produk` (bawaan; kosong dibaca sebagai produk) | `non_produk`. Label layar: "Produk" /
  "Non-produk".
- Vendor non-produk:
  - `entity_id="all"` dipaksa server (F4; bukan dari isi permintaan, N1);
  - `default_expense_account_code` (akun beban bawaan baris tagihan);
  - `goods_type` dipakai sebagai "Jenis jasa";
  - `bank`, `payment_term_code`, NPWP, dan PIC memakai field yang sama;
  - kode tetap dari urutan `SUP-` bersama.
- Indeks `(vendor_kind, status)`. Jejak perubahan jenis: `kind_changed_at`, `kind_changed_by`, dan audit.
- **Ubah jenis** satu vendor memerlukan `supplier.update` **dan** `vendor_biaya.update`. Pratinjau menyebut dokumen
  terbuka. Ubah jenis ditolak bila vendor masih punya PO terbuka, kontrabon draf/menunggu, atau templat berulang aktif.
  Tagihan terbuka tetap di akun potretnya. Ubah jenis massal hanya lewat skrip F10 (§6).

### 5.2 Akun dan pembantu
| Kunci pemetaan | Bawaan | Nama | Kontrol (PK-36) |
|---|---|---|---|
| `hutang.biaya` | **2-1120** (liability, induk 2-1000) | Hutang Biaya | `hutang_biaya` — dokumen: "Tagihan Biaya atau Kontrabon" |
| `hutang.uang_muka_vendor_biaya` | **1-1420** (asset, induk 1-1000) | Uang Muka & Jaminan Vendor Biaya | `uang_muka_vendor_biaya` — dokumen: "Uang Muka Pemasok (UMP) atau Tagihan Biaya" |

- Kedua akun ditambah ke `DEFAULT_COA` (`seed_default_coa` hanya menambah, `gl_service.py:343`).
- `AKUN_TERPISAH` mendapat tiga pasangan: (`pembelian.hutang`, `hutang.biaya`), (`hutang.uang_muka_pemasok`,
  `hutang.uang_muka_vendor_biaya`), dan (`kas_bank.uang_muka_karyawan`, `hutang.uang_muka_vendor_biaya`).
- **Satu pembantu.** `gl_service.akun_hutang_dokumen(doc)` mengembalikan `ACC_HUTANG_BIAYA` ("2-1120", dialihkan per PT
  lewat `REMAP_BY_DEFAULT`) bila `doc.ap_ledger == "biaya"`; selain itu `ACC_HUTANG`. Fungsi ini murni, sehingga bisa
  dipakai `_cash_out_contra`.
- Pemakai pembantu: kredit tagihan `:2701`, lawan kas `vendor_bill`/`contra_bon` `:3772-3778`, potongan kontrabon `:2541`,
  hapus sisa `:2955` beserta pembaliknya `posting_registry.py:493`, dan kasus keuangan yang menyebut tagihan biaya.
  `_entity_financials` (`:5226`) menambah `ap_biaya`.
- Penjaga statik baru `verify_akun_hutang_satu_pintu` (INV-HB-01, pola INV-UMP-01): menolak `ACC_HUTANG`/"2-1100" harfiah
  di modul jalur tagihan, bayar, dan kontrabon, kecuali di pembantu.
- `cash_transactions.ap_ledger` dan `contra_bons.ap_ledger` disalin dari dokumen sasaran dan masuk `_PROTECTED`
  (`cash_ledger.py`), supaya `extra` tidak bisa menimpanya.

### 5.3 Aturan posting (kontrak §1: PERIKSA → NIAT → EFEK → JURNAL → SELESAI)
| Kejadian | Jurnal | Sumber | Catatan |
|---|---|---|---|
| Tagihan biaya terposting | Dr beban tiap baris (dijumlah per akun) + Dr PPN Masukan / **Cr 2-1120** sebesar total | `vendor_bill`/id | Tanggal = `bill_date`. Cabang `bill_type="expense"`; tagihan lain tetap `posted_at` |
| Tagihan kampanye, vendor non-produk, PT aktif | Dr 6-4700 (atau akun pilihan) / Cr 2-1120 | sama | `ap_ledger` dipotret saat dibuat |
| Bayar tagihan biaya | Dr 2-1120 / Cr kas rekening | kas `ref_type="vendor_bill"` | `ap_payment_service`, tidak berubah selain `ap_ledger` |
| Bayar kontrabon vendor non-produk | Dr 2-1120 / Cr kas | kas `contra_bon` | Satu kontrabon hanya memuat satu `ap_ledger` |
| Batal tagihan terposting yang belum dibayar | Pembalik jurnal asal (`reverse_vendor_bill`, P7) | — | Periode diperiksa; alasan wajib |
| Hapus sisa kecil | Dr 2-1120 / Cr pendapatan lain (akun yang sama dengan hutang usaha) | `ap_variance_writeoff` | Lewat pembantu |
| Lebih bayar tagihan biaya | Bagian 2: **ditolak** (bayar maks. sisa). Bagian 4: Dr 1-1420 / Cr kas | kas `ap_advance` | Akun dari `akun_uang_muka_vendor`; tidak pernah ke 1-1400/1-1410 |
| UMP/jaminan vendor non-produk dibayar (bagian 4) | Dr 1-1420 / Cr kas | kas `supplier_prepayment` (E7) | Setelah disetujui |
| Uang muka dipotong ke tagihan biaya | Dr 2-1120 / Cr 1-1420 | `post_bill_advance_deduction` (E7) | Non-kas, `source_id` unik per potongan (P4) |
| Jaminan kembali | Dr kas / Cr 1-1420 | kas masuk, refund UMP | — |
| Jaminan hangus/dipakai | Dr beban pilihan / Cr 1-1420 | `prepayment_writeoff`/id | Persetujuan seperti tagihan biaya |
| Jurnal berulang disetujui | Baris templat | `journal_proposals` → `create_manual_entry` | Akun kontrol & akun rekening ditolak; tanggal K-13 |

Uji wajib tiap baris tabel: gagal di tiap langkah (periode tertutup, akun 2-1120 nonaktif di PT, jurnal dipaksa gagal),
lalu diulang, dan hasilnya tunggal.

### 5.4 Tagihan biaya: status dan persetujuan (F3, F6)
- **Skema `ExpenseBillCreate`** (bukan `VendorBillCreate`):
  - `vendor_id`, `supplier_invoice_no`, `bill_date`, `due_date` (bawaan dari termin vendor);
  - `lines[]` berisi `description` (≥3 huruf), `expense_account_code` (akun beban aktif postable di PT, dicek seperti
    `marketing_cost_service._expense_account`), dan `amount` (> 0);
  - `tax_mode` `non_ppn` | `ppn` + `ppn_amount` sesuai faktur (≤ DPP × tarif PT + toleransi pembulatan);
  - `notes`.

  Server menurunkan `items` (`product_id=""`, `unit="jasa"`, akun per baris), `total_amount` = Σ baris, `dpp`,
  `grand_total`, `match_status="not_applicable"`, `po_id=""`, dan `ap_ledger`.
- **Alur.** draf → **Ajukan** → (≤ batas) terposting oleh pengaju, atau (> batas) `pending_approval` → **Setujui**
  (terposting) / **Tolak** (kembali ke draf beralasan). **Batalkan** berlaku untuk draf, menunggu, atau terposting yang
  belum dibayar.
- **PERIKSA saat ajukan dan setujui** (tidak ada tulisan bila gagal):
  - izin dan `guard_doc`;
  - `tagihan_biaya.aktif` di PT;
  - vendor non-produk aktif;
  - akun aktif;
  - `preflight_posting(entity, bill_date)`;
  - no. invoice ganda per vendor (status aktif);
  - lampiran bila `tagihan_biaya.wajib_lampiran`;
  - anggaran `enforce_budget` dengan sasaran **per akun baris** (`bill_budget_targets` diperluas ke multi-baris; K-12
    tetap "memperingatkan").
- **Dua orang.** Aksi baru `kontrol.tagihan_biaya` (kelompok C, `min_orang` bawaan 1, `batas_nominal` lewat
  `_BATAS_KHUSUS` bawaan **Rp1.000.000**, "di atas" berarti lebih dari). ~~Aksi ini masuk bawaan
  `kontrol.admin_tetap_dua_orang`, jadi Admin pun tidak boleh menyetujui sendiri di atas batas.~~ Pembanding: pembuat, setiap
  pengubah draf, dan pengaju. Titik pasang: `expense_bill_service.submit` dan `.approve` (masuk `_TITIK`).

  > **Revisi G2-C1 (keputusan pemilik M7, 29 Nov):** keamanan "longgar dulu" — aksi baru ini **tidak** masuk `kontrol.admin_tetap_dua_orang` (kini berlabel "Aksi yang selalu dua orang"). Pemegang izin `putus_sendiri.<aksi>` (bawaan Admin, bisa diberikan ke peran lain) boleh memutus dokumennya sendiri, dan bila di PT itu hanya ada satu pemegang izin memutus, ia boleh memutus sendiri (O0-1) — keduanya tercatat di jejak. Rancangan: `docs/superpowers/plans/2026-11-29-g2-c1-putus-sendiri.md`.
- **Aturan Persetujuan.** Jenis baru `vendor_bill.biaya`, mekanisme G (siapa pun pemegang `expense_bill.approve`).
- Rute umum `/vendor-bills/{id}/approve|reject|cancel|submit` mencabangkan `bill_type="expense"` ke layanan baru,
  seperti cabang kampanye. `POST /vendor-bills` tetap wajib PO.
- **Lampiran.** Mengikuti pola PK-24: unggah dan hapus hanya saat draf atau ditolak, unduh dengan `expense_bill.view`.
- **Faktur pajak masukan.** Tagihan ber-PPN masuk alur pajak masukan yang sama (`input_faktur_status`).

### 5.5 Bayar, kontrabon, koreksi
- Bayar lewat `PaySupplierModal`/`PayManyBillsModal` → `ap_payment_service` (izin `vendor_bill.pay`, K-17,
  `kontrol.bayar_hutang`). Tidak ada pintu bayar baru. Rekening pembayar wajib dan PT kas = PT tagihan.
- Kontrabon untuk vendor non-produk diperbolehkan. `billable_bills` menyaring `ap_ledger` kontrabon, yang dipotret dari
  tagihan pertama; tagihan dengan ledger berbeda ditolak dengan kalimat. Potongan "retur beli" tidak berlaku untuk ledger
  biaya. Potongan uang muka memakai 1-1420 (bagian 4).
- Selisih bayar (`payment_variance_service.decide_bill`) dan kasus keuangan memakai `akun_hutang_dokumen`.

### 5.6 Uang muka dan jaminan vendor biaya (F5, bagian 4)
- **Memakai dokumen E7**, bukan dokumen baru: `supplier_prepayments` (`UMP-`), dengan persetujuan
  `kontrol.uang_muka_pemasok_langsung`, bayar `supplier_prepayment.pay`, pembaca `uang_muka_tersedia(pemasok, PT)`, dan
  jurnal potong `post_bill_advance_deduction` (rancangan paralel `2026-11-29-kartu-pihak-design.md` bagian 3).
- **Akun mengikuti jenis vendor.** Pembantu baru `akun_uang_muka_vendor(PT, vendor)`: produk →
  `akun_uang_muka_pemasok` (1-1410/1-1400), non-produk → `hutang.uang_muka_vendor_biaya` (1-1420). Akun dipotret di UMP
  saat dibuat. Pembantu ini dipakai untuk bayar UMP, potong di tagihan/kontrabon, lebih bayar (`ap_advance`), dan refund.
  Bila VB-4 dikerjakan sebelum E7, VB-4 membangun dokumen itu menurut rancangan E7.
- **Tambahan untuk non-produk:** `jenis` `uang_muka` (dipotong otomatis di tagihan berikutnya vendor itu di PT yang
  sama) | `jaminan` (tidak dipotong otomatis). Jaminan selesai dengan **kembali** (kas masuk) atau **hangus** (beban
  pilihan, persetujuan seperti tagihan biaya). Lebih bayar tagihan biaya menjadi uang muka 1-1420.

### 5.7 Templat berulang dan penjadwal (F7, F2)
- **Koleksi `recurring_templates`:**
  - `kind` `tagihan` | `jurnal`, `entity_id`, `name`, `vendor_id` (khusus tagihan), `lines[]`, `tax_mode`/`ppn_amount`;
  - `nominal_mode` `tetap` | `perkiraan` (mis. listrik, draf diberi tanda "sesuaikan dengan tagihan");
  - `hari_terbit` 1–28, `mulai` (YYYY-MM, tidak boleh sebelum bulan ini), `berakhir` (tanggal akhir kontrak, wajib untuk
    tagihan);
  - `status` aktif | jeda | selesai, `next_period`, `versi`, `riwayat[]`.
- Templat divalidasi saat disimpan dengan aturan dokumennya. Untuk jurnal: `create_manual_entry(hanya_periksa=True)`, yang
  menolak akun kontrol dan akun rekening; 2-1120 ditolak dengan kalimat "hutang ke vendor dicatat lewat Tagihan Berulang".
- **Job `recurring_drafts`** (harian 06:40 WIB, `JOBS`, tautan `recurring-bills`) memproses setiap templat aktif dengan
  `next_period` P dan tanggal lahir (`hari_terbit` bulan P) ≤ hari ini, selama P ≤ bulan `berakhir`:
  1. klaim CAS `next_period == P`;
  2. sisip draf ber-id tetap dengan `recurring_key = "{templat}:{P}"`;
  3. majukan `next_period`.

  Indeks unik parsial `recurring_key` di `vendor_bills` dan `journal_proposals` (D7, wajib-ada). Kunci ganda dianggap
  sudah lahir, lalu periode dimajukan, sehingga job yang diulang, macet di tengah, atau dijalankan bersamaan tetap
  menghasilkan satu draf. Periode yang terlewat karena server mati dilahirkan semua, satu per periode, mulai dari yang
  tertua. P > `berakhir` → templat `selesai` + pemberitahuan ke pembuat. Ada pengingat H-30 sebelum `berakhir`.
- **Draf tagihan.** Status `draft`, `bill_date` = tanggal lahir, `period`, `recurring_template_id`. Draf boleh diubah
  (nominal, PPN, tanggal, lampiran), lalu diajukan dengan aturan §5.4. Setiap perubahan tercatat di jejak (nilai templat
  vs nilai draf). Pengaju dianggap pembuat untuk SoD, bersama pembuat templat.
- **Draf jurnal.** Usulan berstatus baru `draft`, yang bisa diubah oleh pemegang `accounting.create`. Draf disetujui
  dengan `journal_proposal_service.setujui` (kontrol `jurnal_manual` yang ada; pembanding: pembuat templat dan pengubah
  draf). Tanggal jurnal mengikuti `periodic_posting.journal_date(entity, P)` (K-13).
- Mengubah templat hanya berlaku untuk draf yang belum lahir. Jeda lalu lanjut → `next_period` = bulan berjalan; periode
  yang dilewati dicatat di riwayat. Draf yang dibatalkan tidak dilahirkan ulang.

### 5.8 Batas kas manual untuk biaya (F8, bagian 4)
- Pengaturan `kas.batas_biaya_kas_manual` (money, per PT, bawaan **0** = tanpa batas = perilaku hari ini). Batas hanya
  berlaku di PT dengan `tagihan_biaya.aktif`.
- Aturan: kas **keluar manual** yang lawan akunnya berjenis beban (`gl_service.cash_contra_account`, satu sumber dengan
  jurnalnya) dan nominalnya > batas ditolak 409 dengan kalimat: "Biaya di atas Rp … dicatat sebagai tagihan biaya
  (Keuangan › Hutang › Tagihan), lalu dibayar dari sana."
- Satu fungsi `cash_ledger.batas_biaya_kas_manual(...)` dipanggil di rute `routers/cash.py` sebelum aturan pengajuan
  dua orang dan di kartu Asisten (`ai_cards.py`). Kas yang dibuat sistem (`create_cash`: bayar tagihan, biaya bank,
  LPJ/PD) tidak dijaga; pola penutupan kategori Pembelian/Gaji (`cash_ledger.py:60-77`). Kas lama tetap utuh.

### 5.9 Izin (empat tempat, §3.2) dan bawaan instalasi lama
| Sumber daya | Aksi | Dipakai di | Bawaan |
|---|---|---|---|
| `vendor_biaya` | view · create · update · delete | `/expense-vendors` (daftar, buat, ubah, nonaktif/hapus), kartu vendor non-produk, ubah jenis (+`supplier.update`) | admin, manager, finance |
| `expense_bill` | view · create · update · approve · reject | `/expense-bills` (buat/ubah/ajukan/lampiran/batal, setujui/tolak), templat berulang tagihan, hangus jaminan | admin, manager, finance |

1. `permissions_config.py`: blok baru `VBX_DEFAULT_PAIRS`, ditaruh **di atas** K-FIN-01 (aturan blok itu). Catatan E8.1b
   `:408-417` diperbarui. MD, gudang, dan sales tidak mendapat apa-apa.
2. `access_modules.py`: modul baru **"Vendor & Tagihan Biaya"** (grup Keuangan, `resources` [`vendor_biaya`,
   `expense_bill`], `nav` [`keuangan`, `accounts-payable`, `expense-vendors`, `recurring-bills`]). `vendor_biaya.delete`
   masuk daftar izin berisiko (`:570`).
3. Endpoint memanggil `require_permission` sebagai pernyataan pertama. Baca tagihan biaya memakai
   `require_any_permission(vendor_bill.view, expense_bill.view)`. Bayar tetap `vendor_bill.pay`. Jurnal berulang memakai
   `accounting.create`. Tombol layar memakai `can(...)`.
4. Uji tiga peran baku §6: Tanpa Acuan + izin → 200; Manajer Kosong → 403; MD → 403 pada semua rute tulis.

Instalasi lama menerima pasangan baru sekali lewat `bootstrap.sync_permission_modules` (`defaults_applied`, PR-T9).
Pencabutan Admin sesudahnya bertahan. Peran kustom ber-dasar Finance/Manajer ikut bila modulnya belum diubah; bila sudah
diubah, pasangan masuk `pending_defaults`. Uji K-FIN-01 U1 tetap hijau.

### 5.10 Pengaturan baru (§2; label ≤45 huruf; lolos `verify_config_text`)
| Kunci | Tipe | Bawaan | Catatan |
|---|---|---|---|
| `tagihan_biaya.aktif` | bool, per PT | tidak | "Tagihan biaya & Hutang Biaya dipakai di PT ini"; `risk=high`, alasan wajib; preflight: akun `hutang.biaya` aktif di PT |
| `tagihan_biaya.wajib_lampiran` | bool | tidak | Pola `finance.lpj_wajib_lampiran` |
| `kontrol.tagihan_biaya.min_orang` / `.batas_nominal` | enum / money | 1 / 1.000.000 | F6 |
| `kas.batas_biaya_kas_manual` | money | 0 (tanpa batas) | F8; nilai PT diisi sesudah pemilik menyebut angka |

### 5.11 Layar (L3: tab di hub yang ada; L4 banner PT; L7 pop-up baku)
- **Keuangan › Hutang › Vendor Non-produk** (tab ke-5, view `expense-vendors`):
  - daftar berhalaman berisi nama, kode, NPWP, jenis jasa, akun beban bawaan, termin, sisa hutang (PT aktif atau semua),
    dan status; cari dan saring status;
  - tombol "Tambah vendor" (`vendor_biaya.create`) membuka pop-up baku: identitas, akun beban bawaan (daftar akun beban),
    termin, rekening (`SupplierBankFields`), catatan;
  - keterangan "Dipakai semua PT; tagihannya per PT".
- **Kartu vendor non-produk** (pop-up lebar penuh, selaras E1):
  - kepala: posisi bersih per PT (hutang biaya − uang muka/jaminan);
  - tab: Tagihan (baris uraian · akun · nominal tampil tanpa klik), Pembayaran, Uang muka & jaminan, Berulang, dan
    Rekening koran (rentang tanggal, saldo awal/akhir);
  - aksi: Buat tagihan, Bayar, Buat templat, Ubah, Nonaktifkan;
  - tanpa PO, GRN, retur, atau scorecard. Kartu ini dibuka juga dari `partyCards.jsx` bila vendornya non-produk.
- **Form tagihan biaya** (`ExpenseBillModal`):
  - isi: PT (tombol mati saat "Semua PT"), vendor, no. invoice, tanggal, jatuh tempo; baris tambah/hapus (uraian, akun
    beban berbawaan vendor, nominal) dengan total; PPN; lampiran; catatan;
  - catatan batas dari `dual_control.nilai_aksi` ("Di atas Rp1.000.000 perlu disetujui orang lain") dan peringatan
    anggaran;
  - tombol "Simpan draf" dan "Ajukan", dengan konfirmasi yang menyebut nominal dan PT (N5).
- **Panel detail tagihan biaya:** status, baris, lampiran, tautan jurnal (L8), jejak, dan aksi Setujui/Tolak/Batalkan/
  Bayar.
- **Keuangan › Hutang › Tagihan Berulang** (tab ke-6, view `recurring-bills`; hub menjadi 6 tab, batas L3):
  - daftar templat berisi vendor, PT, nominal (tetap/perkiraan), hari terbit, berlaku s.d., draf bulan ini, berikutnya;
  - aksi buat, ubah, jeda, lanjut, akhiri; riwayat draf per templat.
- **Akuntansi › Buku Besar › Jurnal Berulang** (tab ke-3, view `recurring-journals`): daftar yang sama untuk jurnal. Draf
  tampil di Jurnal › Menunggu persetujuan dengan status "Draf".
- **Hutang › Tagihan:** saring Jenis (Semua / Produk / Non-produk), dua kartu ringkasan, dan tombol "Buat tagihan biaya".
  Draf berulang berlabel "Berulang · Des 2026".
- **Hutang per Pemasok:** kolom dan saring Jenis.
- **Pembelian › Supplier:** hanya produk.
- **Form kas manual:** catatan batas F8 sebelum dikirim, dengan tautan "Buat tagihan biaya".
- Draf dan tagihan yang menunggu masuk `approval_backlog_service` ("Persetujuan Saya"); tidak ada antrean baru.

### 5.12 Laporan
- `/vendor-bills/payables/summary` menambah `by_ledger`. Isinya untuk `usaha` dan `biaya`: total, kelompok umur
  (`AP_AGING_KEYS` yang sama), dan **rekonsiliasi sendiri**:
  - `_ap_reconciliation` usaha mengecualikan ledger biaya;
  - rekonsiliasi biaya = Σ sisa tagihan biaya dibanding saldo `hutang.biaya` (`known_codes`).

  Saring `?ledger=` untuk ringkasan dan `ap_party_service.supplier_rows`. Semua tetap lewat `open_payables` (D1, D4).
- Neraca otomatis menampilkan 2-1120 dan 1-1420 sebagai baris sendiri. `_entity_financials` menambah `ap_biaya`.
  `cashflow_forecast` memberi label jenis.
- Kartu vendor: rekening koran per PT, ditambah rekap biaya per akun per bulan. Ekspor "Tagihan Biaya" ditambah di Pusat
  Export.
- `CONTROL_LEDGERS` menerima `hutang_biaya` dan `uang_muka_vendor_biaya`, sehingga cek harian buku pembantu ↔ akun (E8)
  ikut mencakupnya. Invarian baru di `verify_data_integrity.py`: per PT, Σ sisa tagihan ledger biaya = saldo 2-1120, dan
  Σ sisa uang muka/jaminan = saldo 1-1420.

### 5.13 Saringan pemasok produk (risiko 47 pembaca `db.suppliers`)
- **Penjaga tulis (wajib).** `assert_supplier_not_group_entity` diperluas menjadi `assert_pemasok_produk`, yang menolak
  entitas grup **dan** vendor non-produk. Penjaga ini dipasang di titik yang sudah memanggilnya (§3.1) dan ditambah di
  RFQ, blanket PO, kontrak pemasok, barang/harga pemasok, retur beli, dan sampel R&D. Picker yang terlewat paling banyak
  hanya menampilkan nama; simpan tetap ditolak dengan kalimat.
- **Baca.** `GET /suppliers?jenis=produk|non_produk|semua` (bawaan `semua`). Baris non-produk hanya dikirim ke pemegang
  `vendor_biaya.view`; yang lain hanya melihat produk, termasuk MD. Layar pembelian mengirim `jenis=produk`.
  `compute_scorecard`, `alert_service`, dan `ai_forecast` melewati non-produk.
- **`marketing/vendor-options`** (F9): menampilkan non-produk, ditambah vendor produk yang sudah punya tagihan kampanye
  (masa transisi sampai daftar F10 diterapkan). Akun hutangnya mengikuti potret `ap_ledger`.

## 6. Migrasi data dan aktivasi per PT

- **Tidak ada migrasi saat pembaruan.** Pemasok lama tanpa `vendor_kind` dibaca sebagai produk. Tagihan lama tanpa
  `ap_ledger` dibaca sebagai usaha, dan tetap dibayar dari 2-1100 sampai lunas. Tidak ada reklas saldo 2-1100.
- **Daftar usulan F10 (baca saja).** Skrip `scripts/vendor_biaya/usulan_jenis_vendor.py` (container) dan
  `cek_vendor_nonproduk_vps.js` (mongosh, baca saja; pola `cek_kas4_vps.js`). Keluarannya CSV per pemasok:
  - kode, nama, `entity_id`, `goods_type`;
  - jumlah PO, GRN, barang pemasok, kontrak, tagihan ber-PO, tagihan kampanye;
  - sisa hutang terbuka (yang tetap di 2-1100);
  - kata kunci yang cocok (ATK, sewa, listrik, kurir, ekspedisi, iklan, cetak, jasa);
  - **usulan** `non_produk` / `periksa` / `tetap produk`, beserta alasan dan penahan (PO terbuka, kontrabon draf).

  Usulan `non_produk` diberikan bila ada tanda biaya dan tidak ada tanda produk sama sekali; tanda campuran diberi usulan
  `periksa`. Uji memastikan jumlah dokumen semua koleksi sama sebelum dan sesudah skrip dijalankan.
- **Terapkan.** `--apply --file usulan_disetujui.csv` dijalankan pemilik (H3); bawaannya uji-kering. Skrip menulis
  `vendor_kind`, `entity_id="all"` (F4), dan jejak. Skrip menolak baris dengan penahan dan tidak menyentuh tagihan, kas,
  atau jurnal.
- **Aktivasi per PT (H5).** Finance atau Admin menyalakan `tagihan_biaya.aktif` per PT dengan alasan, sesudah pemilik
  menyebut PT dan tanggalnya. Preflight: akun 2-1120 dan 1-1420 aktif. Bila PT memakai penomoran sendiri, Pemetaan Akun
  diisi lebih dulu. Mematikan sakelar hanya menghentikan tagihan biaya baru; tagihan yang ada tetap bisa dibayar.

## 7. Bagian kirim (tiap bagian satu cabang, uji sendiri, bisa digabung terpisah)

| Bagian | Isi | Bergantung | Ukuran |
|---|---|---|---|
| **VB-1** Jenis vendor + izin + layar | `vendor_kind`, `/expense-vendors`, `vendor_biaya.*`/`expense_bill.*` di empat tempat + bawaan, `assert_pemasok_produk` + saringan baca, tab Vendor Non-produk + kartu (tanpa tagihan), ubah jenis satuan | — | M |
| **VB-2** Tagihan biaya + Hutang Biaya | Akun 2-1120 + kontrol `hutang_biaya`, `akun_hutang_dokumen` + INV-HB-01, `ap_ledger` di tagihan/kas/kontrabon, `ExpenseBillModal` multi-baris + lampiran, `kontrol.tagihan_biaya`, cabang rute, bayar/kontrabon/batal/selisih memakai ulang, umur & rekonsiliasi per ledger, `tagihan_biaya.aktif` | VB-1 | L |
| **VB-3** Templat berulang | `recurring_templates`, job `recurring_drafts`, indeks unik `recurring_key`, draf tagihan + draf usulan jurnal, tab Tagihan Berulang & Jurnal Berulang | VB-2 (tagihan); jurnal bisa lebih dulu | M |
| **VB-4** Uang muka/jaminan + F8 + F10 | 1-1420 + buku pembantu `uang_muka_vendor_biaya`, `akun_uang_muka_vendor` di dokumen UMP E7 (+ `jenis` jaminan, kembali/hangus), lebih bayar → 1-1420, `kas.batas_biaya_kas_manual`, skrip usulan F10 + skrip terapkan | VB-2, E7 (atau membangunnya) | M |

## 8. Uji (`tests_mem/test_VB<n>_U<k>_*.py`; angka harapan dihitung tangan di komentar)
- **VB-1** — U1: vendor non-produk tersimpan `entity_id="all"` walau isi permintaan menyebut PT lain. U2: PO/RFQ/PR/
  kontrak/retur dengan vendor non-produk → 400 berkalimat. U3: `/suppliers` untuk MD tanpa non-produk, untuk Finance
  dengan. U4: tiga peran baku × semua rute tulis. U5: ubah jenis ditolak bila PO terbuka; tagihan lama tetap usaha.
  U6: `sync_permission_modules` menambah pasangan sekali; pencabutan Admin bertahan.
- **VB-2**
  - U1: tagihan 2 baris (6-4100 Rp400.000; 6-4500 Rp300.000) + PPN Rp77.000 → Dr 6-4100 400.000, Dr 6-4500 300.000,
    Dr 1-1500 77.000 / Cr 2-1120 777.000. Pengaju yang sama memposting (≤ batas).
  - U2: Rp1.000.001 → `pending_approval`; pembuat atau pengubah menyetujui → 403; orang lain → terposting; Admin
    pembuat → 403.
  - U3: PT dengan pemetaan `hutang.biaya` = 2-1125 → jurnal memakai 2-1125.
  - U4: bayar → Dr 2-1120 / Cr kas; bayar ganda dengan kunci sama → satu kas; lebih bayar → 409.
  - U5: kontrabon campur ledger → 400.
  - U6: batal terposting → jurnal pembalik; sesudah dibayar → 400.
  - U7: periode tertutup, akun 2-1120 nonaktif, atau jurnal dipaksa gagal → ulang → satu jurnal.
  - U8: rekonsiliasi usaha tidak berubah oleh tagihan biaya; rekonsiliasi biaya = 0 selisih.
  - U9: tagihan kampanye vendor non-produk di PT aktif → Cr 2-1120; di PT nonaktif → 2-1100.
  - U10: anggaran per akun baris.
  - U11: PT nonaktif → tombol mati dan 409.
  - U12: penjaga INV-HB-01 menolak literal yang disisipkan.
- **VB-3**
  - U1: job dijalankan dua kali pada hari yang sama → satu draf.
  - U2: server "mati" 2 bulan → dua draf, periode berurutan.
  - U3: bulan sesudah `berakhir` → tidak ada draf dan templat `selesai`.
  - U4: nominal draf diubah sebelum ajukan → jurnal memakai nilai baru, jejak memuat dua nilai.
  - U5: draf jurnal bertanggal akhir periode (K-13) dan akun kontrol di templat → 400.
  - U6: draf dibatalkan tidak dilahirkan ulang.
  - U7: dua pemanggil bersamaan (CAS) → satu draf.
- **VB-4** — U1: uang muka Rp2.000.000 disetujui dan dibayar → Dr 1-1420; dipotong ke tagihan Rp1.500.000 → Dr 2-1120 /
  Cr 1-1420 1.500.000, sisa 500.000. U2: jaminan kembali dan hangus. U3: batas F8 Rp500.000: kas manual Operasional
  Rp499.000 lolos, Rp600.000 → 409; kartu Asisten sama; PT nonaktif dan kategori Transfer tidak terpengaruh. U4: skrip F10
  tidak menulis apa pun; `--apply` menolak baris berpenahan.
- **Gerbang:**
  - `t1_config` untuk setiap kunci baru;
  - `audit_config_wiring`, `verify_config_text`, `audit_i18n_id`, `audit_create_modal`, `verify_page_tabs`,
    `verify_contract` (koleksi baru);
  - suite penuh sekali pada pohon akhir tiap bagian;
  - gate sekali per bagian, dinilai per pelanggaran (`bandingkan_pelanggaran_gate.py`).

## 9. Peluncuran dan VPS
1. Gabung per bagian. VPS diperbarui lewat `deploy/update.sh`; berkas `deploy/` tidak diubah.
2. Saat boot terjadi tiga hal. `seed_default_coa` menambah 2-1120 dan 1-1420. `sync_permission_modules` menambah izin.
   Indeks unik dibuat (koleksi baru, jadi tidak mungkin ada kembar).
3. Sesudah pembaruan tidak ada yang berubah (semua PT `tagihan_biaya.aktif = tidak`, batas F8 = 0). Kueri baca-saja
   sebelum/sesudah: neraca per PT sama, 2-1120 dan 1-1420 bersaldo 0, rekonsiliasi hutang usaha sama.
4. Pemilik menjalankan daftar F10 → memeriksa → menjalankan `--apply` → menyebut PT dan tanggal aktif → Finance menyalakan
   sakelar dan mengisi batas F8.
5. Balik versi sesudah ada tagihan biaya **tidak aman**, karena kode lama akan membayar 2-1120 dari 2-1100. Cara mundurnya
   mematikan `tagihan_biaya.aktif`, bukan mengembalikan commit.

## 10. Risiko
- **Akun hutang ditulis harfiah di jalur yang terlewat.** Akibatnya pembayaran salah akun. Penangkal: satu pembantu,
  penjaga INV-HB-01, invarian harian, dan U7.
- **Picker pemasok yang terlewat.** Penjaga tulis membuat akibatnya hanya kosmetik.
- **Tagihan biaya lama tetap di 2-1100 sampai lunas.** Selama itu neraca "Hutang Usaha" masih memuat sebagian hutang biaya.
  Hal ini tertulis di daftar F10, dan pertanyaan 5 menanyakan reklasnya.
- **Draf berulang menumpuk, atau draf `perkiraan` disetujui tanpa disesuaikan.** Penangkal: Persetujuan Saya + pengingat;
  tanda "perkiraan" dan pengaju mengetik ulang nominal saat ajukan.
- **Batas F8 terlalu rendah mendorong pengeluaran ke PD/LPJ** (tidak dijaga batas ini); dipantau lewat laporan PD.
- **Hub Hutang menjadi 6 tab (batas L3).** Fitur berikutnya di hub ini harus berupa chip.
- **Paket E7 dirancang paralel** (`2026-11-29-kartu-pihak-design.md`). VB-4 hanya menambah pembantu akun dan `jenis`;
  bila E7 berubah sebelum dibangun, §5.6 ikut disesuaikan. Paket kartu juga memakai `partyCards`/kartu 360 yang dipakai
  §5.11, jadi urutannya: kartu lebih dulu, VB-1 menyambung.

## 11. Keputusan builder (periksa)
1. Jenis disimpan di `suppliers.vendor_kind`, bukan di `partner_kind` (yang dipakai kontrak untuk makloon/entitas).
2. Vendor non-produk selalu `entity_id="all"`; tagihan, uang muka, dan templat per PT.
3. Akun hutang dipotret per dokumen (`ap_ledger`) saat dibuat; ubah jenis vendor tidak memindah dokumen lama.
4. Kode 2-1120 dan 1-1420; satu akun untuk uang muka dan jaminan (pertanyaan 4).
5. Sumber daya izin `vendor_biaya` dan `expense_bill`; bayar tetap `vendor_bill.pay`; jurnal berulang `accounting.create`.
   Bawaan admin, manager, finance; MD tidak mendapat apa-apa.
6. Tagihan ≤ Rp1.000.000 diposting oleh pengajunya. Di atas itu dibutuhkan orang kedua, kecuali pemegang izin putus
   sendiri (bawaan Admin) atau satu-satunya pemegang izin di PT itu (revisi G2-C1, M7 + O0-1; ~~Admin termasuk, lewat
   `admin_tetap_dua_orang`~~).
7. Tolak mengembalikan tagihan ke draf beralasan (bukan batal), supaya draf berulang bisa diperbaiki.
8. Tanggal jurnal tagihan biaya = `bill_date`; jurnal berulang mengikuti K-13.
9. Lebih bayar tagihan biaya ditolak sampai VB-4.
10. Templat tidak bisa dimulai di bulan lampau; job menyusul periode yang terlewat; jeda tidak menyusul.
11. `vendor-options` kampanye masa transisi = non-produk + vendor produk yang pernah ditagih kampanye.
12. Lampiran dan batas F8 bawaan mati, sesuai §2.1 (perilaku hari ini); pemilik menyalakannya per PT.
13. Satu kontrabon memuat satu `ap_ledger`.

## 12. Untuk pemilik
- Setelah pembaruan tidak ada yang berubah sampai Bapak (a) memeriksa daftar usulan vendor (F10) dan (b) menyebut PT dan
  tanggal mulai tagihan biaya.
- Kode akun usulan: **2-1120 Hutang Biaya** dan **1-1420 Uang Muka & Jaminan Vendor Biaya**. Setuju, atau ikut
  penomoran akuntan lewat Pemetaan Akun?
- Batas kas manual untuk biaya (F8) per PT: usul **Rp1.000.000**, sama dengan batas persetujuan.
- Lampiran bukti wajib di tagihan biaya: usul **dinyalakan** di semua PT.
- Pertanyaan yang mengubah apa yang dibangun:
  1. **PPh 23 / PPh 4(2)** atas jasa dan sewa: dicatat potongannya di tagihan sekarang (bayar neto, Cr hutang pajak), atau
     menunggu paket pajak TX-T3? Usul: menunggu.
  2. **Sewa atau asuransi dibayar di muka (tahunan):** dicatat sebagai biaya dibayar dimuka (akun sendiri, karena 1-1400
     bercampur uang muka karyawan), lalu dibebankan bulanan lewat jurnal berulang? Usul: ya, ditambahkan di VB-3.
  3. **Satu vendor satu jenis:** vendor yang memasok barang sekaligus jasa dibuat dua kartu (usul), atau jenis ditentukan
     per tagihan?
  4. **Jaminan sewa** di akun sendiri (aset tidak lancar), terpisah dari uang muka jasa, atau cukup satu akun 1-1420? Usul:
     satu akun dulu.
  5. **Tagihan lama yang masih terbuka** milik vendor yang dipindah ke non-produk: dibiarkan di Hutang Usaha sampai lunas
     (usul), atau dipindah dengan jurnal reklasifikasi per PT (pratinjau + orang kedua, pola Kas & Bank 4)?
