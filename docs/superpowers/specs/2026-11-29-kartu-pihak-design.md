# Rancangan — Kartu pelanggan & pemasok (E1–E8): barang langsung tampil, riwayat lengkap, posisi bersih, uang muka pemasok tanpa PO, ID pihak di baris jurnal

Tanggal: 29 Nov 2026 · Keputusan pemilik: `docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md` §E — **"E: ya semua"**
(29 Nov), sesuai rekomendasi E1–E8. Konteks: `docs/keputusan/2026-11-25_DAFTAR_KEPUTUSAN_TERBUKA.md` §I (buku pembantu per
pihak, dikonfirmasi 25 Nov). Dasar fakta: `docs/audit/permintaan-pemilik-2026-11-29/01_kartu_piutang_hutang.md`, dicek ulang
di HEAD `1fa51f2`; nomor baris di bawah = HEAD. Keuangan: `docs/finance/AUDIT_KEUANGAN_2026-11-13.md` §2.2 (pemegang angka),
§8 (akun kontrol tertutup, rekonsiliasi buku pembantu ↔ buku besar), §12 (cek data baca-saja). Pola yang dipakai ulang:
Kas & Bank 4 (`2026-11-28-kas-bank-4-uang-muka-design.md`, hasil `docs/superpowers/plans/2026-11-28-kas-bank-4-hasil.md`).

Kata pemilik (29 Nov): *"detail barang ada di detail, jika klik maka baru muncul; sekarang tidak perlu muncul dari di klik
namun dari pop up awal list SO dan SJ langsung muncul; kartu hutang piutang jangan transaksi yang masih aktif saja, history
transaksi lama juga ada; popup dibuat besar tidak apa apa agar muat dengan banyak konten."*

## 1. Maksud

Kartu pelanggan dan kartu pemasok menjadi **buku pembantu per pihak** yang bisa dibaca tanpa pindah layar: dokumen beserta
barangnya langsung terlihat, riwayat lama ikut, kepala kartu menjawab "posisi bersih kita dengan pihak ini berapa", rekening
koran menggabungkan piutang+titipan (pelanggan) dan hutang+uang muka (pemasok). Di belakangnya, setiap baris jurnal di akun
kontrol membawa ID pihak dan tiap hari dicek bahwa Σ buku pembantu = saldo akun kontrol.

## 2. Tujuan, bukan tujuan, anti-tujuan

**Tujuan.** (E1) kartu lebar penuh ±1.400 px. (E2) kartu pelanggan punya daftar Pesanan dan Surat Jalan yang tampil saat
kartu dibuka, barang (nama, qty, harga) langsung di baris. (E3) semua daftar kartu memuat riwayat (lunas/selesai) dengan
saringan Terbuka/Semua dan halaman berikutnya; batal/draf hanya di "Semua". (E4) kartu pemasok: barang di baris PO, tagihan,
retur + daftar penerimaan barang (GRN). (E5) posisi bersih di kepala kedua kartu + rekening koran gabungan per PT. (E6)
tombol "Terima titipan" di kartu pelanggan. (E7) uang muka ke pemasok tanpa PO/tagihan, dengan persetujuan, dipotong otomatis
saat membayar tagihan berikutnya. (E8) ID pihak di setiap baris jurnal akun kontrol, cek harian, dan pengisi ID pihak untuk
jurnal lama (jalan hanya sesudah pemilik melihat hasil cek baca-saja).

**Bukan tujuan.** Titipan pelanggan per PT sebagai buku pembantu baru (lihat §14 P1); Lapor Bayar untuk titipan tanpa pesanan;
faktur pajak/PPN atas uang muka pemasok; uang muka pemasok lintas PT; kartu untuk mitra makloon; perombakan `FilterChips`
penukar bagian kartu; mengubah `strip_cost_fields` yang masih membaca nama peran (pelanggaran Z2 lama, dicatat saja).

**Anti-tujuan.** Pembaruan VPS yang mengubah nominal, akun, atau baris jurnal lama; pengisi ID pihak yang jalan sendiri saat
pembaruan; angka kepala kartu yang berbeda dari rekening koran tanpa penjelasan; daftar yang dipotong diam-diam (`02` D4);
N+1 permintaan per dokumen; uang muka pemasok yang terpotong dua kali atau terpakai melebihi sisanya; jalur uang baru tanpa
kontrak posting `02` §1.

## 3. Keadaan sekarang (HEAD `1fa51f2`)

- **Wadah:** `PartyCardDrawer` = `DetailModal size="lg"` (896 px) — FE `features/finance/cards/partyCards.jsx:60`; ukuran
  `md|lg|xl|full` (`components/DetailModal.jsx:48-53`). Pratinjau dokumen (`DocPreviewModal size="md"`) bertumpuk di atas kartu.
- **Bagian kartu pelanggan:** `CARD_SECTIONS` (`features/crm/Customer360Panel.jsx:35-42`), dipilih lewat `FilterChips` (:122);
  izin per bagian `CUSTOMER_SECTIONS` / `SUPPLIER_SECTIONS` (`backend/services/party_card.py:24-43`, pola K-18).
- **SO:** hanya Riwayat Lain › Pesanan dari `/360` `order_history` — tanpa `items`, 100 terbaru, lintas PT
  (`services/customer_service.py:263`), baris tidak bisa diklik.
- **SJ:** tidak ada daftar. `GET /shipments` hanya `order_id`, izin `wms.view`, `to_list(500)` tanpa halaman
  (`routers/outbound_picking_extra.py:16-26`). Dokumen SJ tanpa `customer_id`; satu nomor SJ = beberapa dokumen per barang
  (`services/shipment_service.py:102-106`). Indeks `shipments` hanya `(entity_id, created_at)` (`indexes.py:133-135`).
- **Tagihan & Jadwal:** server sudah `status=open|all` + halaman (`routers/customer_balances.py:42-71`); layar tidak
  mengirimnya → maks. 50 baris terbuka.
- **Rekening koran pelanggan:** bawaan awal bulan (`CustomerStatementTab.jsx:103`); disusun dari baris jurnal akun piutang PT,
  tiap jurnal dipetakan ke pelanggan oleh satu fungsi `customer_of_journal` (`services/customer_statement_service.py:157`) —
  memuat **semua** jurnal piutang PT s.d. tanggal akhir lalu menyaring di Python (:219-235). 2-1400 tidak ikut.
- **Kepala pelanggan:** Eksposur · Plafon · Lewat tempo · "Titipan & saldo kredit" (dijumlah, tidak dikurangkan)
  (`features/crm/CustomerCardSections.jsx:24-58`). `customers.deposit_balance` satu angka per pelanggan, **belum per PT**,
  dicerminkan ke PT pemilik data (`services/customer_balance_service.py:20, 98`); pemakaiannya tidak dibatasi PT.
- **Deposit tanpa SO:** kwitansi tanpa alokasi eksplisit dialokasikan FIFO ke pesanan terbuka
  (`services/ar_receipt_service.py:80-97`) — titipan murni hanya terjadi bila pelanggan tak punya pesanan terbuka.
- **Kartu pemasok:** `/suppliers/{id}/360` memuat tagihan semua status **tanpa batas** (`party_card.py:133-134`), kontrabon ≤ 500
  (:177), PO & retur 200 terbaru tanpa saring PT (`services/supplier_service.py:312-316`). Barang sudah ada di data, tampil
  setelah klik (`RecordDetailModal`). GRN tidak ada (`GET /goods-receipts` punya `partner_id`, hanya jumlah baris, dipagari
  lokasi gudang — `routers/goods_receipts.py:62-100`). Tidak ada rekening koran pemasok; kepala tanpa posisi bersih.
- **Uang muka pemasok:** lahir dari lebih bayar tagihan (kas `ap_advance`, `services/ap_payment_service.py:177-186`) dan kasus
  "lebih bayar pemasok"; turun hanya lewat potongan kontrabon (`contra_bon_service.available_credits` :421) dan refund kasus.
  Bayar tagihan langsung **tidak** memotong uang muka (`_plan_vendor_bill`, `deductions: []` :193). Buku pembantu
  `supplier_advance_service._baca` (:83); akun lewat `gl_service.akun_uang_muka_pemasok` (:304), 1-1400 sampai PT pindah saldo.
- **Jurnal:** satu pintu `_insert_entry` (`services/gl_service.py:908`); baris hanya membawa akun, debit, kredit, keterangan +
  `job/memo/tax_code/mapping_key` (`_norm_lines` :640-658) — **tanpa ID pihak**. Akun kontrol PK-36: piutang, hutang,
  persediaan, antar-PT, uang muka pemasok (`services/gl_mapping_registry.py:30-39`); 2-1400 (:89), 2-1450 (:142), 1-1270 bukan
  akun kontrol. Pencocokan hanya INV-BAL-02 piutang di skrip luring (`customer_balance_service.reconcile_gl` :338) dan butir
  tutup buku `uang_muka_cocok` (`services/closing_checklist.py:204`); tidak ada cek harian (audit §2.2, §12.1).

## 4. Pendekatan

- **A. Pakai endpoint daftar yang ada + tambal.** `/sales-orders?customer_id&page`, `/shipments` + `customer_id`,
  `/vendor-bills?supplier_id&page`, `/purchase-orders` + `supplier_id`, `/goods-receipts` + baris; rekening koran pemasok
  menyalin pola pelanggan. *Murah*, tetapi arti "terbuka", izin (`wms.view` vs `order.view`), pagar lokasi GRN, dan bentuk
  halaman berbeda di tiap endpoint; layar kartu menebak semuanya; rekening koran tetap memindai semua jurnal PT.
- **B. Pintu baca kartu per bagian + satu pemeta pihak (DIPILIH).** Endpoint baca khusus kartu per bagian
  (`/customers/{id}/card/<bagian>`, `/suppliers/{id}/card/<bagian>`) yang memakai ulang layanan sumber (D1: tanpa angka baru),
  satu tabel izin bagian (`party_card.py`), satu definisi "terbuka" per daftar, amplop halaman seragam, barang terlampir.
  Pemetaan jurnal → pihak dipindah ke satu modul `party_resolver` yang dipakai rekening koran gabungan (bagian 2), pengisi ID
  pihak saat posting & pengisi jurnal lama (bagian 4), dan cek harian. Hasilnya: satu aturan, tiga pemakai.
- **C. Buku pihak tersendiri** (koleksi `party_ledger_lines` yang ditulis bersama jurnal). Bacaan tercepat, tetapi salinan kedua
  buku besar (melanggar `02` D1, butuh pembangun ulang + invarian), dan pemilik meminta ID pihak **di baris jurnal** itu sendiri.
  Ditolak.

## 5. Pembagian bagian (masing-masing bisa digabung sendiri)

| Bagian | Isi | Jalur uang | Bergantung |
|---|---|---|---|
| **1** | E1, E2, E3, E4 — kartu penuh, Pesanan & SJ berbarang, riwayat + saringan + halaman, kartu pemasok berbarang + GRN | Tidak | — |
| **2** | E5, E6 — posisi bersih, rekening koran gabungan (pelanggan & pemasok), `party_resolver`, tombol Terima titipan | Kecil (bendera kwitansi) | 1 (wadah) |
| **3** | E7 — dokumen Uang Muka Pemasok, persetujuan, bayar, potong otomatis di bayar tagihan & kontrabon | **Ya** | 2 (pemeta pemasok) |
| **4** | E8 — ID pihak di baris jurnal (tulis baru), akun pihak, perluasan akun kontrol, cek harian, skrip isi jurnal lama | Metadata jurnal; **`--apply` = STOP & ASK** | 2, 3 |

## 6. Rancangan per butir

### Bagian 1

**E1 — wadah.** `PartyCardDrawer` memakai `size="full"` (1.400 px). Kartu tetap bergulir sendiri (`framed`), layar ≤ 640 px
tetap penuh. Tabel kartu ditulis untuk dua lebar: pop-up (±1.370 px isi) dan varian halaman CRM (±686 px) — baris barang
diletakkan **di bawah** baris dokumen (tabel kecil menjorok), bukan sebagai kolom tambahan, sehingga muat di keduanya tanpa
gulir mendatar. Pratinjau dokumen (DocLink) tetap untuk rincian lengkap dan Jejak; tidak ada modal baru.

**E2 — Pesanan & Surat Jalan.** Bagian baru `pesanan_sj` "Pesanan & Surat Jalan", **pertama dan bawaan** saat kartu dibuka.
Dua blok bertumpuk, masing-masing dengan bilah daftar (cari nomor/barang · saringan · jumlah) dan `PaginationBar` 10 per halaman:
- *Pesanan:* Nomor (DocLink `sales_order`) · Tanggal · Sales · Status (`StatusBadge`) · Pembayaran · Total · Sisa. Di bawahnya
  selalu tampil barangnya: Barang · SKU · Jumlah + satuan · Harga · Diskon · Subtotal · Terkirim. Komponen sebaris dari
  `PreviewLines` (`features/documents/preview/previewParts.jsx:25-48`), huruf `text-fs-12`. Lebih dari 20 baris barang → 20
  pertama + "+n barang lagi" (membuka pratinjau).
- *Surat Jalan:* satu baris per (PT, nomor SJ): Nomor SJ · Tanggal · Pesanan (DocLink) · Gudang · Status · Nilai tagihan SJ
  (dari baris jadwal tagihan `shipment`; hanya bila `payment_plan.view`). Barang: Barang · SKU · Jumlah + satuan · Roll · Harga
  satuan pesanan (hanya bila `order.view`). Nomor SJ belum punya jenis pratinjau → teks + tombol Jejak (dibolehkan
  `04_POLA_UI` §4).
- Chip "Pesanan" di Riwayat Lain dihapus (`02` D8); Sample, Dokumen, Harga Khusus tetap.

**E3 — riwayat.** Setiap daftar kartu yang punya keadaan buka/tutup diberi dropdown **Tampilkan: Semua | Terbuka** (`KNSelect`,
bukan chip — `04` §1.2), bawaan **Semua** (pemilik: riwayat lama harus ada), pilihan tersimpan per sesi. "Semua" memuat lunas,
selesai, batal, dan draf (batal/draf dengan `StatusBadge`); "Terbuka" tanpa ketiganya. Definisi "terbuka" di server, satu fungsi
per daftar (`services/party_card_lists.py`):
pesanan = status hidup (∉ `DEAD_STATUSES`) **dan** (belum lunas **atau** masih ada sisa kirim); SJ = pesanan induknya terbuka;
tagihan & jadwal = `status=open` yang sudah ada; denda & kasus = belum selesai; tagihan pemasok = `posted` bersisa; kontrabon ∉
{paid, cancelled}; PO ∉ status akhir PO; retur beli belum selesai; GRN belum selesai. Semua daftar berhalaman di server dengan
jumlah total (`02` D4). Kwitansi tetap riwayat penuh berhalaman (sudah). **Rekening koran:** bawaan **12 bulan terakhir** +
dropdown rentang (Bulan ini · 3 bulan · 12 bulan · Tahun ini · Sejak awal); saldo awal tetap dihitung.

**E4 — kartu pemasok.** Baris PO, Tagihan, Retur menampilkan barang di bawahnya (data `items` sudah ada; tidak ada klik). Kontrabon:
di bawah baris tampil faktur yang dipegangnya (nomor · tanggal · nilai) — barang lewat pratinjau tagihan. Bagian baru
**Penerimaan** (GRN): Nomor · Tanggal · Surat jalan pemasok · Gudang · PO · Status; barang: Barang · Jumlah diterima · Satuan ·
Roll. Semua daftar pemasok pindah ke endpoint kartu berhalaman (§7); `/360` hanya memuat kepala dan hitungan (beban tagihan
`to_list(None)` hilang).

### Bagian 2

**E5 — posisi bersih (kepala kartu).** Per PT (Semua PT = baris per PT berlabel, tanpa dijumlah lintas PT — N3):
- *Pelanggan:* **Piutang** (`customer_balances.ar_delivered`, sama dengan akun piutang menurut INV-BAL-02) − **Titipan & uang
  muka** (uang muka pesanan PT itu + `deposit_balance` di PT pemilik data) − **Saldo kredit** (buku saldo kredit PT) =
  **Posisi bersih**. Kalimat: "Pelanggan masih harus membayar Rp …" atau "Titipan pelanggan lebih besar Rp …".
- *Pemasok:* **Hutang** (tagihan bersisa, `open_payables`) − **Potongan belum dipakai** (nota debit retur yang belum dipotong +
  uang muka pemasok terjurnal, `supplier_advance_service.subledger`) = **Posisi bersih**; "uang muka siap dipotong" sebagai
  keterangan. Angka `overdue` yang sudah dihitung server ikut tampil.
- Angka kepala = buku pembantu (cepat, tersimpan); rekening koran = buku besar. Selisih keduanya dilaporkan cek harian
  (bagian 4) dan kartu menulis "Angka buku besar berbeda — lihat Rekening koran" hanya untuk pihak yang ditandai cek.
  Kartu angka bisa diklik (`04` §1.5): Posisi bersih membuka Rekening koran gabungan.

**E5 — rekening koran gabungan.** Satu PT wajib (seperti sekarang). Kolom: Tanggal · Dokumen · Keterangan · **Piutang (±)** ·
**Titipan & kredit (±)** · **Posisi bersih** (pemasok: Hutang · Uang muka · Posisi bersih). Baris yang menggerakkan dua akun
(mis. pakai titipan: piutang −X, titipan −X) tampil satu baris dengan dua angka. Akun dibaca dari pemetaan termasuk riwayat
(`known_codes`): pelanggan `penjualan.piutang`, `penjualan.uang_muka_pelanggan`, `retur.store_credit`; denda tetap tabel
terpisah. Pemasok `pembelian.hutang`, `hutang.uang_muka_pemasok`, dan — untuk PT yang belum pindah saldo — baris 1-1400 yang
sumbernya uang muka pemasok. PDF ikut (`document.print`). Endpoint pelanggan lama tetap dengan bentuk jawaban yang sama.
- **`services/party_resolver.py`**: `_sumber`/`customer_of_journal` pindah ke sini (pemanggil lama memakai pembungkus), ditambah
  pemetaan pemasok (tagihan, kas `vendor_bill`/`ap_advance`, potongan & bayar kontrabon, retur beli, voucher biaya masuk →
  pemasok voucher, selisih bayar & kasus sisi hutang, reklas pindah saldo per baris). Pembalik mengikuti jurnal asal. Tidak
  pernah menebak: tak terpetakan = "" ; baris yang memuat beberapa pihak = `campuran`.

**E6 — Terima titipan.** Tombol "Terima titipan" di kepala kartu pelanggan, di samping "Terima pembayaran" (izin
`ar_receipt.create`; Semua PT → mati dengan petunjuk `TEKS_PILIH_PT`). Membuka `ReceivePaymentModal` mode `titipan`: tanpa
daftar pesanan, tanpa pakai titipan lama, keterangan "Seluruh uang menjadi titipan pelanggan di PT …". Server: `POST
/ar-receipts` menerima `jadikan_titipan: true` → tidak ada alokasi FIFO; ditolak bila dikirim bersama `allocations` atau
`use_deposit_amount`. Semua aturan kwitansi tetap berlaku (rekening PT, cara bayar, tunai "titipan sampai disetor" D1, kunci
idempotensi). Jurnal yang sudah ada: Dr kas / Cr 2-1400. Kwitansi berlabel "Titipan (tanpa pesanan)"; batal lewat jalur lama.

### Bagian 3 — E7 uang muka pemasok tanpa PO

- **Dokumen** `supplier_prepayments` (nomor `UMP-`, per PT): pemasok, nominal, alasan (wajib), rencana tanggal & rekening,
  lampiran (penawaran/pro-forma), status **draf → diajukan → disetujui → dibayar (terbuka) → habis**; samping: ditolak
  (alasan), dibatalkan (sebelum bayar, alasan). `pemakaian[]` {pintu, dokumen, nominal, niat, jurnal}, `sisa`, `gl_status`,
  `version`.
- **Persetujuan:** jenis baru `supplier_prepayment` di `approval_kinds` (ambang nominal lewat Aturan Persetujuan) + kontrol dua
  orang `kontrol.uang_muka_pemasok_langsung.min_orang` (bawaan **2**: pengaju ≠ penyetuju; ~~masuk `kontrol.admin_tetap_dua_orang`~~).
  Antrean di Pusat Persetujuan.

  > **Revisi G2-C1 (keputusan pemilik M7, 29 Nov):** keamanan "longgar dulu" — aksi baru ini **tidak** masuk `kontrol.admin_tetap_dua_orang` (kini berlabel "Aksi yang selalu dua orang"). Pemegang izin `putus_sendiri.<aksi>` (bawaan Admin, bisa diberikan ke peran lain) boleh memutus dokumennya sendiri, dan bila di PT itu hanya ada satu pemegang izin memutus, ia boleh memutus sendiri (O0-1) — keduanya tercatat di jejak. Rancangan: `docs/superpowers/plans/2026-11-29-g2-c1-putus-sendiri.md`.
- **Bayar** (izin `supplier_prepayment.pay`) mengikuti `02` §1: PERIKSA (izin, PT dokumen, status disetujui, periode tanggal
  bayar, rekening milik PT, akun aktif) → NIAT (id dari kunci idempotensi) → EFEK (kas lewat `create_cash`, `ref_type
  supplier_prepayment`) → JURNAL `post_cash_durable` Dr `akun_uang_muka_pemasok(PT)` / Cr kas → SELESAI. Terdaftar di
  `posting_failures.SOURCES` dengan jalur ulang. PT belum pindah saldo → 1-1400, persis seperti uang muka pemasok lain.
- **Potong otomatis.** Satu pembaca `uang_muka_tersedia(pemasok, PT)` = uang muka lebih bayar (`ap_advance`) + kasus + UMP,
  dikurangi pemakaian (selesai atau sedang dipesan), urut tertua dulu. Pengaturan `finance.potong_uang_muka_pemasok` (bool,
  bawaan **ya** = keputusan E7).
  - *Bayar tagihan langsung:* `_plan_vendor_bill` mengusulkan potongan FIFO s.d. sisa tagihan; kas = sisa − potongan; bayar
    dengan potongan saja (kas 0) diperbolehkan. Konfirmasi menyebut nomor UMP, nominal potongan, kas keluar, dan PT. Pembayar
    boleh menurunkan potongan (sampai 0) dengan **alasan wajib**, tercatat di tagihan. EFEK: pemakaian dipesan dengan tulis
    bersyarat `version` + kunci per (pemasok, PT) (pola `cash_advance_locks`); `vendor_bills.payments[]` cara
    `uang_muka:deduction` (sudah dikenali `_payment_rows` sebagai nonkas). JURNAL baru `post_bill_advance_deduction` Dr hutang
    / Cr uang muka pemasok, `source_id` unik per potongan (P4).
  - *Kontrabon:* `available_credits` ikut memuat UMP; form kontrabon memilih potongan uang muka otomatis (pengaturan sama),
    bisa dilepas dengan alasan. Pemakaian dipesan saat kontrabon dibuat, dilepas bila kontrabon batal.
- **Buku pembantu:** `supplier_advance_service._baca` mendapat dua sumber: UMP dibayar & terjurnal (+), potongan bayar tagihan
  terjurnal (−). Penahan pindah saldo (Kas & Bank 4) ikut: UMP yang kasnya keluar tetapi jurnalnya gagal, potongan tagihan
  yang jurnalnya gagal. "Uang muka terbuka" dan butir `uang_muka_cocok` otomatis memuatnya.
- **Pengembalian** dari pemasok: lewat Kasus Keuangan `terima_refund_supplier` yang sudah ada, merujuk UMP (pemakaian jenis
  refund). Tidak ada pembatalan sesudah dibayar.
- **Layar:** tombol "Beri uang muka" di kepala kartu pemasok dan baris Hutang per Pemasok (FormModal); daftar di kartu pemasok
  bagian Pembayaran + preset di Hutang per Pemasok (tanpa tab hub baru, L3); jenis pratinjau `supplier_prepayment` di
  `docPreviewRegistry.js`; form bayar tagihan & kontrabon menampilkan baris "Dipotong uang muka …".

### Bagian 4 — E8 ID pihak di baris jurnal + cek harian + isi jurnal lama

- **Akun pihak.** Atribut registri baru `party=` pada `penjualan.piutang`, `penjualan.piutang_denda`,
  `penjualan.uang_muka_pelanggan`, `retur.store_credit` (pelanggan) dan `pembelian.hutang`, `hutang.uang_muka_pemasok` (pemasok);
  kode dibaca seperti `control_accounts` (bawaan ∪ pemetaan ∪ riwayat). Baris 1-1400 bersumber uang muka pemasok dicap bila
  terpetakan, tidak diwajibkan.
- **Tulis baru (satu pintu).** Di `_insert_entry` sesudah `remap_lines`: baris akun pihak memakai pihak dari pemanggil
  (`party_type`, `party_id`) bila ada, selain itu `party_resolver`; hasil `party_src: pemanggil|dokumen`; tak terpetakan →
  `party_status: belum` (posting tetap jalan). Pengaturan `gl.pihak_wajib_akun_kontrol` enum `laporkan` (bawaan) | `tolak`
  (`tolak` = jurnal gagal ke Posting Gagal). Pemeta tidak boleh melempar galat. `_norm_lines` meneruskan bidang pihak;
  pembalik (P7) menyalinnya. Baris gabungan banyak pihak dipecah per pihak di sumbernya (mis. reklas pindah saldo Kas & Bank 4
  satu baris per pemasok); pemeta tidak pernah membagi nominal.
- **Jurnal manual** (bila `gl.jurnal_manual_akun_kontrol` = izinkan): baris akun pihak wajib memilih pihak milik PT itu.
- **Akun kontrol PK-36 bertambah:** `titipan_pelanggan` (2-1400), `saldo_kredit` (2-1450), `piutang_denda` (1-1270), dokumen
  pengganti Kwitansi / Retur Penjualan / Nota Denda / Kasus Keuangan.
- **Bacaan:** indeks `journal_entries (entity_id, lines.party_id, date)`; rekening koran membaca `lines.party_id`, dan hanya untuk
  jurnal tanpa bidang pihak memakai pemeta (hasil sama sebelum/sesudah isi jurnal lama).
- **Cek harian** `services/subledger_check_service.py`, satu rumus untuk job, layar, dan INV: per PT per buku — saldo akun
  (`report_basis`) vs Σ buku pembantu (piutang Σ `ar_delivered`; denda Σ nota terbuka; titipan uang muka pesanan + titipan;
  saldo kredit; hutang = tagihan bersisa − nota debit belum dipotong; uang muka pemasok `subledger`), sebab terjelaskan (daftar
  INV-BAL-02 + "titipan belum per PT"), baris akun pihak tanpa ID (jumlah, nilai, contoh), dan 20 selisih per pihak terbesar.
  Disimpan `subledger_checks` (per PT per hari: hijau/kuning/merah). Job `cek_buku_pembantu` harian 00.40 WIB (bisa dimatikan
  di Penjadwal) + "Periksa sekarang". Tampil: kartu Meja Keuangan **"Buku pembantu tidak cocok"** (hanya kuning/merah), butir
  tutup buku **`buku_pembantu_cocok`** (peringatan, tidak menahan), INV-SUB-01…03 di `scripts/verify_data_integrity.py`.
- **Isi jurnal lama** `scripts/isi_pihak_jurnal.py` (di container backend): `--cek` bawaan, **baca-saja** → laporan per PT per akun
  (baris total, terpetakan, tak terpetakan per `source_type` + contoh nomor, campuran, di periode tertutup, Σ nilai) dan
  **sidik** rencana. `--apply --sidik <x>` hanya sesudah pemilik setuju: per jurnal tulis bersyarat (sidik baris tanpa bidang
  pihak tidak berubah) → set bidang pihak + `party_backfill_id`; catatan per jurnal di `journal_party_backfills`; memeriksa
  akun, debit, kredit identik sebelum/sesudah; `--batalkan <id>` mencabut bidang. Kueri pendamping `cek_pihak_jurnal_vps.js`
  (mongosh, hitungan saja) dijalankan pemilik lebih dulu.

## 7. Data & API

| Bagian | Perubahan |
|---|---|
| 1 | `GET /customers/{id}/card/orders?state=all\|open&page&page_size&entity_id` — SO + barang (proyeksi baris), tanpa sample, `strip_cost_fields`, cakupan sales (`sales_ownership.apply_scope`). |
| 1 | `GET /customers/{id}/card/shipments?…` — **tanpa N+1, tanpa migrasi data:** (1) id pesanan pelanggan di PT (indeks `sales_orders (customer_id, created_at)`, cakupan sales berlaku); (2) **satu** agregasi `shipments` `$match {order_id: {$in}}` → `$group` per (entity_id, shipment_no) dengan baris barang → urut tanggal → `$facet` halaman + jumlah; (3) satu kueri harga baris SO (hanya `order.view`); (4) satu panggilan `billing_schedule_service.lines_for_orders` untuk nilai SJ (hanya `payment_plan.view`). Jumlah kueri tetap (≤ 4) berapa pun banyak pesanannya. Indeks baru `shipments (order_id, created_at)`. `customer_id` tidak ditulis ke SJ lama. |
| 1 | `GET /suppliers/{id}/card/{tagihan\|kontrabon\|po\|retur\|penerimaan}?state&page&page_size` — memanggil layanan sumber; GRN memakai pagar yang sama dengan daftar GRN (`resolve_work_scope` + `location_scope.narrow`) dan ringkasan baris `counted`. `/suppliers/{id}/360` dilepas dari larik daftar penuh (builder cek pemakai lain dulu). `sections_allowed` + `pesanan_sj`, `penerimaan`. |
| 2 | `GET /customers/{id}/net-position`, `GET /suppliers/{id}/net-position` (per PT). `GET /customers/{id}/statement/combined` (+`.pdf`), `GET /suppliers/{id}/statement` (+`.pdf`). `POST /ar-receipts` + `jadikan_titipan`. Modul `party_resolver`, `party_statement_service`. |
| 3 | `supplier_prepayments` (CRUD draf, `/submit`, `/approve`, `/reject`, `/cancel`, `/pay`; awalan masuk `IDEMPOTENT_PREFIXES`); `POST /vendor-bills/{id}/pay` + `deductions[]`, `alasan_potongan`; pratinjau bayar mengembalikan usulan potongan. Koleksi `supplier_prepayments`, kunci per (pemasok, PT). |
| 4 | `journal_entries.lines[].party_type/party_id/party_src/party_status`; indeks pihak; `subledger_checks`, `journal_party_backfills`; `GET /finance/subledger-check`, `POST /finance/subledger-check/run`; registri `party=`; tiga buku kontrol baru. |

Ikut diperbarui di commit yang sama (`02` §7): `ENTITY_REGISTRY.md` (koleksi & bidang), `CODEBASE_MAP.md`, `memory/PRD.md`,
`KN_32` bila istilah baru ("posisi bersih", "titipan", "uang muka pemasok").

## 8. Izin (`02` §3 — wewenang dari izin, tanpa nama peran)

- **Bagian 1.** Pesanan: `order.view` + cakupan data peran. SJ: `order.view` **atau** `wms.view` (`require_any_permission`);
  harga satuan hanya `order.view`, nilai tagihan hanya `payment_plan.view`; pelanggan tetap lewat `can_access_customer`.
  Daftar pemasok: tabel `SUPPLIER_SECTIONS` yang sudah ada; Penerimaan: `goods_receipt.view` atau `purchase_order.view` +
  pagar lokasi GRN. Bagian tanpa izin tidak masuk `sections_allowed` dan endpoint-nya 403 (pola K-18). Setiap alamat yang
  dipanggil layar dipagari `can(...)` dan didaftarkan untuk sapuan peran (pelajaran gate `--ci` Kas & Bank 4).
- **Bagian 2.** Posisi bersih = izin kepala (`payment_plan.view` ∨ `credit_profile.view`; pemasok `vendor_bill.view`); rekening
  koran gabungan = `IZIN_RK` (pelanggan) / `vendor_bill.view` (pemasok), PDF + `document.print`; Terima titipan `ar_receipt.create`.
- **Bagian 3.** Sumber daya baru `supplier_prepayment`: `view`, `create`, `approve`, `reject`, `pay` — empat tempat (`02` §3.2):
  `permissions_config.DEFAULT_PERMISSIONS` (admin semua; peran keuangan bawaan: view/create/pay; penyetuju bawaan: view/
  approve/reject — builder mengikuti pola `vendor_bill`), `access_modules.MODULE_CATALOG` (modul Hutang), endpoint, uji peran
  Tanpa Acuan / Manajer Kosong. Potongan saat bayar tagihan memakai izin bayar yang sudah ada (`vendor_bill.pay`, `contra_bon.pay`).
- **Bagian 4.** Lihat hasil cek `accounting.view`; Periksa sekarang `accounting.manage`; skrip isi jurnal lama di luar API.

## 9. Pertimbangan jalur uang

- **Bagian 1:** baca saja. **Bagian 2:** satu bendera di kwitansi (`jadikan_titipan`) — jalur, jurnal, dan pembatalan kwitansi
  tidak berubah; uji membuktikan tidak ada FIFO dan kunci idempotensi sama dengan kwitansi biasa.
- **Bagian 3 (aliran uang baru):** kontrak `02` §1 penuh (periksa periode untuk tanggal bayar, niat, efek bersyarat, satu pintu
  kas & jurnal, `gl_status` + Posting Gagal, ulang = hasil tunggal); persetujuan + dua orang; konfirmasi menyebut nominal & PT
  (N5); PT dari dokumen (N1); tidak lintas PT; pemakaian uang muka tidak pernah melebihi sisa (tulis bersyarat + kunci); pembayar
  tidak bisa memotong UMP pemasok lain atau PT lain (N2); kompatibel dengan pindah saldo Kas & Bank 4 (satu pembantu akun,
  penahan diperluas). Bayar dengan potongan saja tetap membuat niat dan jurnal potongan, tanpa kas.
- **Bagian 4 (data nyata):** tulis baru hanya menambah bidang pada jurnal yang lahir sesudah pembaruan. Jurnal lama: **tidak
  disentuh saat pembaruan**. Urutan wajib: (1) pemilik menjalankan `cek_pihak_jurnal_vps.js` dan `isi_pihak_jurnal.py --cek`
  (baca-saja) di VPS; (2) pemilik melihat laporannya; (3) **STOP & ASK** — izin tertulis; (4) cadangan (`mongodump`); (5)
  `--apply --sidik`; (6) cek ulang + cek harian. Nominal, akun, nomor, tanggal tidak berubah; tiap jurnal yang diubah tercatat
  dan bisa dicabut. Ini satu-satunya pengecualian prinsip "baris jurnal tidak diubah aplikasi" (audit §8), dan dicatat demikian.

## 10. Uji

ID uji `KP<bagian>_U<n>`; database tiruan `backend/tests_mem/test_KP<n>_*.py`, MongoDB asli `backend/tests/test_bp_KP*_*.py`.
- **Bagian 1 (HTTP tiruan):** orders Semua vs Terbuka (batal/draf hanya Semua), total & halaman, barang terlampir, sample tidak
  ikut, sales hanya miliknya, PT sesi; shipments dikelompokkan per nomor SJ (dua dokumen satu nomor → satu baris dua barang),
  jumlah kueri tetap untuk 1 vs 200 pesanan (penghitung pemanggilan `find/aggregate`), `order.view` saja → ada harga,
  `wms.view` saja → tanpa harga & nilai, tanpa keduanya → 403, Tanpa Acuan + izin → 200, Manajer Kosong → 403; daftar pemasok
  per bagian berhalaman + Terbuka/Semua; GRN mengikuti pagar lokasi; `sections_allowed` memuat kunci baru. **Jest:** bagian
  Pesanan & SJ tampil pertama, barang tampil tanpa klik, dropdown + halaman, `DetailModal size="full"`, varian halaman tanpa
  gulir mendatar. Tangkapan layar data acuan 1440 px, 1280 px, 390 px.
- **Bagian 2:** pemeta per `source_type` (pelanggan & pemasok, pembalik ikut asal, campuran tidak ditebak); rekening koran
  gabungan dengan hitungan tangan (SO terkirim 1.000.000; DP 300.000 sebelum kirim; reklas; kwitansi 400.000; titipan tanpa
  SO 200.000; pakai titipan 100.000 → per baris piutang/titipan/bersih), saldo awal melintasi batas tanggal, PT terpisah,
  Semua PT → 400; pemasok sebelum & sesudah pindah saldo (1-1400 vs 1-1410) → posisi bersih sama; posisi bersih kepala =
  saldo akhir rekening koran pada data bersih (invarian uji); Terima titipan: tidak FIFO walau ada pesanan terbuka, idempoten,
  aturan tunai/Lapor Bayar sama, batal membalik titipan, Semua PT → tombol mati.
- **Bagian 3:** alur draf → ajukan → setujui (pengaju = penyetuju ditolak bila 2 orang) → bayar; gagal di tiap langkah (periode
  tertutup, akun nonaktif, jurnal dipaksa gagal) → ulang → satu kas, satu jurnal; potong FIFO penuh/sebagian/banyak UMP, bayar
  potongan saja, potongan diturunkan dengan alasan, tanpa alasan → 400; kontrabon memilih UMP; batal kontrabon melepas
  pemakaian; buku pembantu = saldo akun sesudah semua langkah (PT sudah & belum pindah); penahan pindah saldo; refund kasus;
  pengaturan lewat `t1_config` (`02` §2.4); **MongoDB asli:** dua bayar tagihan bersamaan memakai UMP sama ×5 → tidak pernah
  melebihi sisa; dua `/pay` UMP bersamaan → satu kas.
- **Bagian 4:** tiap jalur posting yang menyentuh akun pihak menghasilkan baris berpihak (uji berparameter per `source_type`
  dari `journal_source_label`); tak terpetakan → `belum` dan muncul di cek; `tolak` → Posting Gagal + ulang; pembalik menyalin
  pihak; jurnal manual tanpa pihak → 400; tiga akun kontrol baru menolak jurnal manual; cek harian hijau pada data bersih,
  merah dengan sebab pada penyimpangan sisipan (fixture dicatat sebagai fixture); skrip `--cek` tidak menulis apa pun (sidik
  database sebelum = sesudah), `--apply` idempoten, akun/debit/kredit identik, `--batalkan` memulihkan persis, sidik berbeda →
  ditolak; rekening koran identik sebelum/sesudah isi jurnal lama (uji emas).
- **Gate (uji hemat, `03_LINGKUNGAN_UJI.md` §6):** uji terarah selama kerja; `tests_mem` + jest penuh sekali di pohon akhir;
  `--quick` per bagian, `--ci` sekali per gelombang, dinilai per pelanggaran (`bandingkan_pelanggaran_gate.py`);
  `verify_config_text`, `audit_config_wiring`, `verify_detail_modal`, `audit_i18n_id` tanpa merah baru.

## 11. Peluncuran & catatan VPS

- **Bagian 1:** tanpa tulisan data. Indeks `shipments (order_id, created_at)` dibangun saat start (`indexes.py`). Pengguna melihat
  kartu lebih lebar dan riwayat bawaan "Semua".
- **Bagian 2:** tanpa tulisan data, tanpa pengaturan baru. Rekening koran bawaan 12 bulan bisa lebih lambat untuk PT besar sampai
  bagian 4 (indeks pihak) — dicatat di laporan bila waktu baca > 2 detik di data acuan.
- **Bagian 3:** koleksi `supplier_prepayments`, nomor `UMP-`, jenis persetujuan, sumber izin baru (peran kustom **tidak**
  otomatis mendapatnya — Admin menambahkan), pengaturan `finance.potong_uang_muka_pemasok` (ya) dan
  `kontrol.uang_muka_pemasok_langsung.min_orang` (2). ~~Daftar "Admin tetap dua orang" yang sudah tersimpan di VPS tidak otomatis
  memuat aksi baru (pelajaran Kas & Bank 4 butir 6) — kueri cek menyebutnya.~~ Revisi G2-C1 (M7 a): aksi E7 tidak masuk
  daftar "Aksi yang selalu dua orang", jadi isian VPS tidak perlu ditambah.
- **Bagian 4:** saat pembaruan: jurnal baru mulai berpihak; 2-1400, 2-1450, 1-1270 menjadi akun kontrol (jurnal manual ditolak
  bila pengaturan PK-36 = tolak) — Finance diberi tahu dalam catatan rilis; job `cek_buku_pembantu` aktif; indeks pihak
  dibangun (koleksi jurnal besar → di luar jam kerja). **Isi jurnal lama tidak jalan** — urutan §9 bagian 4. Kueri baca-saja
  dikirim bersama perintah pembaruan: `cek_kp_vps.js` (pengaturan PK-36 per PT, jurnal manual ke tiga akun baru 90 hari
  terakhir, pindah saldo uang muka pemasok yang sudah jalan, daftar dua orang tersimpan) + `cek_pihak_jurnal_vps.js`.
- Jalur produksi (`deploy/…`) tidak diubah; perintah VPS = `deploy/update.sh` seperti biasa.

## 12. Risiko

1. **Beban data:** pelanggan dengan ribuan SO / pemasok tua — dijawab halaman server + proyeksi baris; `$in` ribuan id pesanan
   masih wajar, diuji 5.000 id.
2. **Titipan belum per PT:** posisi bersih per PT memakai `deposit_balance` di PT pemilik data; pemakaian titipan lintas PT
   membuat buku besar dan kepala berbeda — terlihat di cek harian, perbaikan tuntas = §14 P1.
3. **Potong dua kali:** pemasok yang fakturnya sudah dikurangi DP + potong otomatis = kurang bayar. Dijawab konfirmasi yang
   menyebut UMP, alasan untuk melepas potongan, dan pertanyaan §14 P2.
4. **PPN uang muka:** pemasok PKP yang menerbitkan faktur pajak DP — tidak ditangani (bukan tujuan); dicatat sebagai kasus manual.
5. **Pemeta tak lengkap:** jurnal lama tanpa dokumen sumber (impor, manual) tetap `belum`; cek tetap kuning sampai dibereskan
   lewat Kasus Keuangan — bukan disembunyikan.
6. **Mengubah jurnal terposting (metadata):** bertentangan dengan prinsip buku tak berubah; dibatasi bidang pihak, tercatat per
   jurnal, bisa dicabut, sesudah cadangan, dan atas izin pemilik.
7. **Akun kontrol bertambah:** Finance kehilangan jurnal manual ke titipan/saldo kredit/denda — koreksi lewat dokumen; pengaturan
   PK-36 tetap ada.
8. **Pagar lokasi GRN:** peran keuangan tanpa lokasi gudang mungkin melihat daftar kosong — builder cek `warehouse_ids_for`
   untuk peran tanpa lokasi dan menulis hasilnya di laporan, bukan membuka pagar.
9. **Bersamaan:** potongan dari dua pintu (bayar tagihan & kontrabon) pada UMP sama — satu pembaca pemakaian + kunci per
   (pemasok, PT); diuji di MongoDB asli.
10. Lebih dari satu agent di repo: `git status` sebelum mulai dan sebelum commit; berkas besar (`gl_service.py`,
    `ap_payment_service.py`) disentuh sesempit mungkin.

## 13. Keputusan builder (dikerjakan tanpa menunggu, dilaporkan)

1. Pendekatan B: pintu baca kartu per bagian + satu `party_resolver` untuk rekening koran, posting, isi jurnal lama, dan cek.
2. Wadah `full` (1.400 px); barang di bawah baris dokumen agar varian halaman 686 px tetap muat.
3. Bagian `pesanan_sj` pertama dan bawaan; chip Pesanan di Riwayat Lain dihapus.
4. Dropdown Semua | Terbuka, bawaan **Semua**, tersimpan per sesi; batal/draf hanya di Semua; definisi "terbuka" di server.
5. Maks. 20 baris barang per dokumen di baris kartu, sisanya lewat pratinjau.
6. SJ dikelompokkan per (PT, nomor SJ); "terbuka" = pesanan induk terbuka; harga = harga satuan pesanan (label "harga pesanan"),
   nilai = baris jadwal tagihan SJ.
7. SJ per pelanggan dari id pesanan + satu agregasi; tanpa `customer_id` baru di SJ, tanpa migrasi; indeks `order_id`.
8. Daftar pemasok pindah ke endpoint kartu berhalaman; `/360` tinggal kepala.
9. Rekening koran bawaan 12 bulan + dropdown rentang.
10. Kepala = buku pembantu; rekening koran = buku besar; selisihnya hanya lewat cek harian.
11. Posisi bersih pemasok mengurangkan nota debit belum dipotong agar sama dengan buku besar hutang.
12. Label tombol "Terima titipan"; bendera `jadikan_titipan` menolak alokasi & pakai titipan.
13. UMP: dokumen sendiri, persetujuan + dua orang (bawaan 2), refund lewat kasus, tidak lintas PT, tidak batal sesudah bayar.
14. Potong otomatis mencakup **semua** uang muka pemasok PT itu (lebih bayar, kasus, UMP), tertua dulu, di dua pintu bayar;
    turunkan potongan = alasan wajib.
15. ID pihak di baris jurnal (bukan koleksi terpisah); bawaan `laporkan`, `tolak` tersedia untuk Finance sesudah cek bersih.
16. Akun pihak = enam kunci pemetaan; 2-1400, 2-1450, 1-1270 menjadi akun kontrol PK-36.
17. Baris banyak pihak dipecah di sumber; pemeta tidak membagi nominal; jurnal lama campuran dibiarkan dan dilaporkan.
18. Cek harian 00.40 WIB, simpan per PT per hari, kartu Meja hanya bila kuning/merah, butir tutup buku peringatan.
19. Skrip isi jurnal lama: `--cek` bawaan, `--apply` bersidik, `--batalkan`; kueri mongosh pendamping.

## 14. Untuk pemilik

- **P1 — Titipan lintas PT.** Titipan yang diterima di PT A sekarang bisa dipakai membayar pesanan PT B, sehingga buku PT B
  minus dan buku PT A lebih. Dibatasi ke PT tempat titipan diterima? *Saran: ya.* Bila ya, bagian 2 ditambah buku titipan per
  PT (titipan lama dipetakan ke PT pemilik data) dan form kwitansi hanya menawarkan titipan PT itu.
- **P2 — Faktur pemasok sesudah uang muka.** Pemasok biasanya menagih **penuh** lalu kita potong saat bayar, atau fakturnya
  **sudah dikurangi DP**? Rancangan ini mengikuti "menagih penuh". Bila banyak yang sudah dikurangi, potongan dipindah ke saat
  tagihan dicatat (UMP dikaitkan ke tagihan), bukan saat bayar.
- **P3 — Isi ID pihak jurnal lama di periode yang sudah ditutup juga?** Nominal tidak berubah; tanpa itu rekening koran lama
  tetap bergantung pemeta. *Saran: ya.* Jawaban ini dipakai saat Bapak memberi izin `--apply` sesudah melihat hasil `--cek`.
