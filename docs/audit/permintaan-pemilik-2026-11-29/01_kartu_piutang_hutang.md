# Telusur kartu piutang & hutang (hanya baca, HEAD working tree)

Semua path relatif terhadap /home/user/KNHOST. FE = frontend/src, BE = backend.

## 0. Ringkasan satu paragraf
Kartu pelanggan TIDAK punya daftar SO maupun daftar Surat Jalan sebagai bagian sendiri. Daftar "tagihan" adalah
jadwal tagihan (satu baris per tagihan: DP / SJ / nota debit), hanya yang masih terbuka. Rincian barang hanya muncul
setelah klik nomor pesanan (DocLink -> DocPreviewModal, `size="md"`). Kartu pemasok sudah menaruh tagihan dan
kontrabon tanpa filter status (riwayat lama ikut), tetapi tidak ada daftar penerimaan barang (GRN). Wadah kartu =
DetailModal `lg` (max-w-4xl, 896 px); ada `xl` dan `full` yang lebih besar.

## 1. Wadah / ukuran pop-up (butir 3)
* `PartyCardDrawer` memakai `DetailModal size="lg" framed`: FE/features/finance/cards/partyCards.jsx:67-73
  (komentar baris 66: "Lebar lg = 896 px (isi 864 px sesudah bantalan)").
* Pilihan ukuran di FE/components/DetailModal.jsx:48-53: `md: max-w-2xl` (672), `lg: max-w-4xl` (896),
  `xl: max-w-6xl` (1152, bawaan komponen), `full: max-w-[1400px]`.
* Tinggi: kartu bergulir sendiri `max-h-[calc(100dvh-2rem)] overflow-y-auto` (DetailModal.jsx:100); di layar <=640 px
  penuh layar (FE/styles/components.css:1136). Overlay z-[60] (DetailModal.jsx:88).
* Pratinjau dokumen (DocPreviewModal) `size="md"` (FE/features/documents/preview/DocPreviewModal.jsx:25) dan dirender
  oleh `DocPreviewHost` (AppViewRouter.jsx:477-478, sesudah `PartyCardHost`) -> muncul sebagai pop-up kedua di atas kartu.
* Dimensi tabel kartu ditulis dengan asumsi 864 px: CustomerCardSections.jsx:12, Supplier360Panel.jsx:29-30,
  CustomerStatementTab.jsx:10. Naik ke `xl`/`full` memberi ruang untuk kolom barang; halaman CRM (variant page)
  tetap ±686 px sehingga komponen berbagi tabel harus tetap muat di kedua lebar.
* Perubahan ukuran = satu prop di partyCards.jsx:69 (S). Cek `scripts/guardrails/verify_detail_modal.py` (INV-UI-08,
  DetailModal.jsx:42) bila ukuran baru dipakai.

## 2. Kartu pelanggan: bagian, daftar, endpoint, kolom (butir 1)
Penentu bagian: `CARD_SECTIONS` FE/features/crm/Customer360Panel.jsx:35-42; izin sumber BE/services/party_card.py:24-32
(`sections_allowed`). Seluruh kartu memuat `GET /customers/{id}/360` (Customer360Panel.jsx:86) dan
`GET /customers/{id}/exposure` + `/balance` untuk kepala (CustomerCardSections.jsx:32-33).

| Bagian | Daftar | Endpoint + param | Kolom |
|---|---|---|---|
| Tagihan & Jadwal | Jadwal tagihan terbuka (baris DP / SJ / nota debit; BUKAN daftar SO dan BUKAN daftar SJ) | `GET /customers/{id}/billing-schedule?entity_id=` (CustomerBillingTab.jsx:54); `status`/`page`/`page_size` TIDAK dikirim -> bawaan server `status=open`, `page_size=50` (BE/routers/customer_balances.py:42-46) | Pesanan (DocLink + tombol Jejak) · Tagihan · Jatuh tempo · Nilai · Dibayar · Sisa · Telat (CustomerBillingTab.jsx:90-92) |
| Pembayaran | Kwitansi + titipan + mutasi saldo kredit | `GET /ar-receipts?customer_id&page&page_size=10&entity_id` (CustomerCardSections.jsx:75-76); `/ar-receipts/deposit`; `/store-credit/ledger` (5 mutasi, baris 128) | Nomor · Tanggal · Cara bayar · Status · Nominal (baris 94). Nomor kwitansi bukan DocLink |
| Denda & Kasus | Nota denda; kasus keuangan | `GET /penalties?customer_id&entity_id` (CustomerBillingTab.jsx:56); `GET /finance-cases?customer_id` (CustomerCardSections.jsx:144) | PenaltyPanel; Nomor · Jenis · Status · Nilai (baris 156) |
| Tindak Lanjut | Follow-up penagihan | dari `/360` -> `collection_followups` (customer_service.py:289 dkk) | baris teks (Customer360Panel.jsx:350-357) |
| Rekening Koran | Mutasi buku besar akun piutang pelanggan satu PT | `GET /customers/{id}/statement?entity_id&from&to` (CustomerStatementTab.jsx:113; BE/routers/credit_desk.py:98) | Tanggal · Dokumen · Keterangan · Tagihan · Pembayaran/Kredit · Saldo (baris 43-46) |
| Riwayat Lain | chip Pesanan / Dokumen / Harga Khusus / Sample | semuanya dari `/360` (tanpa permintaan lain) | Pesanan: nomor · tanggal · status · pembayaran · total · bayar (Customer360Panel.jsx:311-316) |

Jawaban untuk pertanyaan "ada daftar SO dan SJ?":
* SO: ADA hanya di Riwayat Lain > Pesanan (`order_history`), isinya ringkas {id, number, status, payment_status,
  grand_total, paid, created_at, sales_name} tanpa `items` (BE/services/customer_service.py:260-266). Barisnya TIDAK
  bisa diklik (Customer360Panel.jsx:311-316, tidak ada DocLink). Tidak berhalaman server; PagedRows 10/halaman di klien.
* SJ (surat jalan): TIDAK ADA daftar SJ. SJ hanya muncul sebagai baris jadwal bertipe `shipment` dengan label
  (billing_schedule_service.py:200) di Tagihan & Jadwal dan sebagai "doc_label" di Rekening Koran. Registri
  pratinjau tidak punya jenis `shipment` (grep docPreviewRegistry.js: nol hasil), jadi SJ tidak bisa dibuka lewat DocLink.
* Faktur `invoices` (`GET /invoices`) tidak dipakai kartu.

Posisi rincian barang hari ini:
* Hanya setelah klik. Nomor pesanan di Tagihan & Jadwal -> `DocLink` -> `nav.openDocPreview` ->
  `DocPreviewModal` -> `SalesOrderPreview` (kolom Barang/SKU · Jumlah · Harga · [Diskon] · Subtotal; total di bawah)
  : FE/features/documents/preview/DocLink.jsx:15-22, bodies/SalesOrderPreview.jsx:19-31. Data dimuat per klik
  `GET /sales-orders/{id}` (docLoaders.js:25).
* Rekening Koran: DocLink hanya untuk `sales_order` dan `ar_receipt` (CustomerStatementTab.jsx:35); jenis lain
  (SJ, nota debit, retur) hanya tombol Jejak.
* Dasar yang bisa dipakai ulang: `SalesOrderPreview` adalah komponen mandiri `{doc, push, canPush, currentUser}`
  (docPreviewRegistry.js header baris 12-15 menyebut boleh dipakai mandiri); `PreviewLines` (previewParts.jsx:25-48).

## 3. Kartu pemasok: bagian, daftar, endpoint, kolom
Bagian: Supplier360Panel.jsx:33-39; izin BE/services/party_card.py:35-43. Satu permintaan: `GET /suppliers/{id}/360`
(Supplier360Panel.jsx:73; BE/routers/suppliers.py:367-380) yang memanggil `supplier_360` lalu `supplier_card`.

| Bagian | Daftar | Sumber data | Kolom |
|---|---|---|---|
| Tagihan | Semua vendor bill pemasok (SEMUA status) | `party_card.py:133-134` `find({supplier_id, entity})...to_list(None)` | Nomor (klik -> RecordDetailModal) · Tanggal · Jatuh tempo · Total · Sisa · Status · Aksi Bayar (Supplier360Panel.jsx:259-260) |
| Kontrabon | Semua kontrabon pemasok | `cbs.list_contra_bons(..., supplier_id, limit=500)` (party_card.py:177; contra_bon_service.py:1221-1237) | Nomor · Tanggal · Faktur(jumlah) · Bersih · Sisa · Status · Aksi (baris 284-285); nomor TIDAK bisa diklik (baris 289) |
| Pembayaran | Pembayaran tagihan (hasil ratakan `vendor_bills.payments[]`) | party_card.py:95-111 | Tanggal · Dokumen · Cara bayar · Kas · Nominal (baris 308) |
| Retur | Retur beli | `/360` -> `returns` (supplier_service.py:309-310, 200 terbaru) | RowList: nomor · tanggal · status · total (baris 328) |
| PO & Biaya Masuk | Pesanan pembelian; voucher biaya masuk | `/360` -> `purchase_orders` (to_list(200), supplier_service.py:309-310); landed_cost (party_card.py:181-185) | RowList: nomor · tanggal · status · total (baris 332-340); biaya masuk onClick no-op |
| Lainnya | Harga, Dokumen, Skor, Riwayat perubahan | `/360` + SupplierPriceList + SupplierScorecard | Dokumen = gabungan PO+bill+retur (supplier_service.py:393-415) |

* Daftar penerimaan barang (GRN / `goods_receipts`): TIDAK ADA di kartu pemasok (grep "goods" di Supplier360Panel.jsx
  nol; BE/routers/goods_receipts.py:62 `GET /goods-receipts` ada, belum dipakai kartu).
* Rincian barang: klik baris -> `RecordDetailModal` (`size="lg"`, FE/features/documents/RecordDetailModal.jsx:25)
  dengan `items` dari dokumen yang SUDAH ada di memori (openPO baris 116-119, openBill baris 144-148,
  openReturn baris 166-170). Jadi tidak ada permintaan tambahan per klik, tetapi tetap hanya setelah klik.
  Untuk kontrabon dan biaya masuk tidak ada pop-up rincian.

## 4. Aktif vs riwayat (butir 2) — kutipan filter persis
Pelanggan:
* Jadwal tagihan: `status: str = Query("open", pattern="^(open|all)$")` + `page_size=50 (maks 200)`, dan
  `q = {"customer_id", "entity_id": eid, "status": {"$nin": sorted(DEAD_STATUSES)}}` lalu
  `if status == "open": q["payment_status"] = {"$ne": "paid"}` dan `rows = [... if status == "all" or r["outstanding"] > 0.0049]`
  (BE/routers/customer_balances.py:42-60). DEAD_STATUSES = {cancelled, draft, expired, rejected}
  (customer_service.py:20). Judul tabel/kosong FE berbunyi "tagihan terbuka" / "Tidak ada tagihan terbuka"
  (CustomerBillingTab.jsx:80,84). FE TIDAK mengirim `status`, `page`, maupun `page_size`: kartu memperoleh maks 50 baris
  terbuka dan tidak ada tombol halaman berikutnya (`sched.total` hanya ditampilkan, baris 80).
  -> Endpoint SUDAH mendukung `status=all` dan paginasi; kerja FE saja (kirim `status=all`, tambah kontrol halaman
  atau chip "Terbuka / Semua"). Respons berisi `total` dan `totals` (bukan header `X-Total-Count`).
  Catatan: pesanan dibatal/draft tetap dikecualikan dari "all" (itu masuk akal sebagai riwayat, bisa disebut ke pemilik).
* Riwayat Pesanan (/360): `.sort("created_at", -1).to_list(100)` (customer_service.py:260) tanpa filter status, TAPI
  dipotong 100 terbaru dan lintas PT (tanpa filter `entity_id`). Dokumen, harga, follow-up: to_list(100); kwitansi
  (`payments`) 50 dan tak dipakai bagian Pembayaran. Pelanggan besar kehilangan riwayat lebih dari 100 pesanan.
* Kwitansi: `GET /ar-receipts` berhalaman, jumlah total ada; tidak ada filter status (CustomerCardSections.jsx:75).
  Kwitansi batal ikut tampil (DocPill "Dibatalkan", baris 101).
* Rekening Koran: bawaan `from = awal bulan ini` sampai hari ini (CustomerStatementTab.jsx:102-103). Riwayat lama hanya
  lewat mengganti tanggal lalu "Tampilkan"; saldo awal tetap benar (baris 49-52 "Saldo awal").
* Kasus: `GET /finance-cases?customer_id` tanpa filter status; PagedRows 10 (klien).
Pemasok:
* Tagihan (semua status, tak dibatasi jumlah): party_card.py:133-134. Kontrabon: limit 500, tanpa filter status
  (party_card.py:177). PO dan retur: 200 terbaru (supplier_service.py:309-310). Jadi "riwayat lama" SUDAH ada di kartu
  pemasok sampai batas itu; yang kurang hanya penanda aktif/lunas/batal dan filter, serta batas 200/500.
* Kepala "Saldo hutang / Jatuh tempo 7 hari" hitung dari `open_payables` (party_card.py:144-154), bukan daftar.
Header: `X-Total-Count` ada di BE/pagination.py:124 tapi tidak dipakai oleh endpoint yang dipanggil kartu; yang ada
`total` di badan respons (billing-schedule, ar-receipts) atau envelope `fetch_page` (vendor-bills, purchase-orders,
sales-orders bila `?page`).

## 5. Baris barang per dokumen: apa yang sudah inline (butir 4)
| Endpoint | Baris barang inline? | Batas / paginasi | Catatan |
|---|---|---|---|
| `GET /sales-orders?customer_id=` (BE/routers/sales_orders_extra.py:143-190) | YA, dokumen utuh `find(query,{"_id":0})` -> `items[]` (SalesOrderPreview memakai `doc.items`) | tanpa `?page`: `to_list(200)`; dengan `?page&page_size`: envelope + total (`fetch_page`) | izin `order.view`; sales dibatasi kepemilikan (`sales_ownership.apply_scope`); pesanan sample DIKECUALIKAN (baris 159); `strip_cost_fields` per peran. Lintas PT bila header "all" |
| `/customers/{id}/360` `order_history` | TIDAK (field dipilih ringkas, customer_service.py:260-266) | 100 | hanya `samples` yang menggali `items` (baris 281-286) |
| `GET /shipments?order_id=` (BE/routers/outbound_picking_extra.py:16-26) | SEBAGIAN: satu dokumen = satu baris tugas gudang: `product_name, sku, qty, unit, qty_rolls, rolls[]`, `shipment_no`, `batch_id`, `order_id`, `order_number` (shipment_service.py:102-115). Satu nomor SJ bisa banyak dokumen (digabung lewat `shipment_no`/`batch_id`) | `to_list(500)`, tanpa paginasi, tanpa filter `customer_id` (hanya `order_id`) | izin `wms.view` (bukan `order.view`/`customer.view`) -> peran keuangan/sales mungkin 403; TIDAK ADA kolom `customer_id`/nilai uang di dokumen |
| `GET /sales-orders/{id}/invoices` / `GET /invoices` (routers/invoices.py:14-27) | tidak diperiksa isi barisnya | `/invoices` 200 terbaru PT aktif; per SO 20 | jalur faktur lama, bukan sumber jadwal tagihan |
| `GET /purchase-orders` (BE/routers/purchase_orders.py:305-320) | YA (dokumen utuh, `items[]`) | tanpa `?page`: 300; paged: envelope | tidak menyaring `supplier_id`; kartu tidak perlu karena `/360` sudah membawa `purchase_orders` utuh (200) |
| `/suppliers/{id}/360` `purchase_orders` | YA (`items`: product_name, quantity, unit, price; dipakai openPO) | 200 | tanpa filter PT (`supplier_service.py:309` hanya `supplier_id`), sedangkan tagihan difilter PT |
| `/suppliers/{id}/360` `bills` | YA (`items` + `financials`; openBill memakai `r.billed_qty/quantity`) | tak terbatas (`to_list(None)`) | payload bisa besar untuk pemasok tua; tiap bill utuh |
| `GET /vendor-bills?supplier_id=` (vendor_bills.py:242-266) | YA | tanpa page: 300; paged: envelope | `supplier_id` sudah didukung |
| `/suppliers/{id}/360` `contra_bons` | TIDAK barang; hanya `bills[]` (ringkasan faktur), `totals` | 500 | barang harus diambil dari tagihan terkait (sudah di `bills`) |
| `/360` `returns` | YA (`items`, dipakai openReturn) | 200 | |
| `GET /goods-receipts` (routers/goods_receipts.py:62) | belum diperiksa isi barisnya | ? | butuh telusur khusus bila GRN ditambahkan |
Endpoint massal ("barang untuk N dokumen sekaligus"): TIDAK ditemukan. Pilihan:
(a) Pelanggan: `GET /sales-orders?customer_id=&page=&page_size=` sudah mengembalikan SO beserta `items` dalam SATU
permintaan -> tidak N+1 untuk SO. (b) SJ: `GET /shipments?order_id=` hanya per pesanan -> N+1 bila dipanggil per SO
(N pesanan = N permintaan); tidak ada filter `customer_id` maupun `order_id__in`. Perlu parameter baru di BE (M).
(c) Pemasok: tidak perlu permintaan tambahan untuk PO/tagihan/retur karena `/360` sudah memuat baris barang.

## 6. Celah terhadap permintaan pemilik (butir 5)
Permintaan: (i) daftar SO dan SJ langsung terlihat dengan barang di dalamnya (tanpa klik); (ii) riwayat lama ikut;
(iii) pop-up besar.

| Kartu | Daftar | Hari ini | Dibutuhkan | Usaha | Risiko |
|---|---|---|---|---|---|
| Pelanggan | SO | Hanya di Riwayat Lain>Pesanan, tanpa barang, tak bisa diklik, 100 terbaru lintas PT | Daftar SO (semua status hidup+lunas) dengan baris barang terbuka otomatis; pakai `GET /sales-orders?customer_id&page&page_size` atau tambahkan `items` ke `order_history` | M | payload (SO dengan banyak baris x 100); izin `order.view` + kepemilikan sales; SO sample dikecualikan; pagination |
| Pelanggan | SJ / surat jalan | Tidak ada daftar; hanya baris jadwal `shipment` dan baris Rekening Koran | Daftar SJ per pelanggan dengan barang (nama, qty, unit, roll) | L | Tidak ada endpoint per pelanggan; `/shipments` per `order_id`, izin `wms.view`, tanpa paginasi; satu SJ = banyak dokumen (grup per `shipment_no`); data nilai uang tidak ada di dokumen |
| Pelanggan | Tagihan & Jadwal | Terbuka saja, 50 baris, tanpa halaman | `status=all` + halaman; kolom status lunas | S | Kecil; `rows` dibangun semua pesanan lalu diiris (billing_schedule: tanpa batas pada `find`), berat untuk pelanggan besar |
| Pelanggan | Rekening Koran | Awal bulan sampai hari ini | Bawaan rentang lebih panjang (mis. awal tahun / semua) atau tombol rentang | S | Sudah mendukung `from/to`; data besar bila semua |
| Pelanggan | Kwitansi | Berhalaman, kwitansi tanpa DocLink | Barisnya sudah riwayat; tambahkan DocLink ar_receipt (sudah ada pratinjau, registry baris 21,58) bila ingin rinci | S | rendah |
| Pelanggan | Riwayat Pesanan | Potong 100 | Naikkan/paginasi di server | S-M | `order_history` dikirim bersama profil (bukan berhalaman) |
| Pemasok | PO | RowList ringkas (nomor/tgl/status/total), barang setelah klik (RecordDetailModal) | Tampilkan barang langsung di baris (data `items` SUDAH ada di `/360`) | S | Hanya FE; tinggi kartu; PO dipotong 200 |
| Pemasok | Tagihan | Sudah semua status, barang setelah klik | Tampilkan barang langsung; penanda aktif/lunas/batal | S | `bills` tak berbatas -> payload besar untuk pemasok lama |
| Pemasok | Kontrabon | Semua (<=500), tak ada barang, nomor tak bisa diklik | Rincian faktur/barang dari `bills` terkait; DocLink `contra_bon` ada di registri | S-M | Barang hanya lewat tagihan terkait; perlu join di FE |
| Pemasok | Penerimaan barang (GRN) | Tidak ada | Daftar GRN pemasok + barang (permintaan pemilik tidak menyebut tegas, tapi "SJ" sisi pembelian = GRN/surat jalan masuk) | L | `GET /goods-receipts` belum disaring `supplier_id` (perlu dicek), izin sendiri |
| Keduanya | Wadah pop-up | `lg` 896 px | `xl` 1152 px atau `full` 1400 px | S | Panel halaman (variant page) memakai komponen sama, tabel jangan dilebarkan paksa |

## 7. Baris kepala / ringkasan (butir 6)
* Pelanggan (`CustomerCardHead`, CustomerCardSections.jsx:24-58): empat angka Eksposur · Plafon · Lewat jatuh tempo ·
  Titipan & saldo kredit (= deposit + store credit). Sumber `/customers/{id}/exposure` dan `/customers/{id}/balance`
  (baris 32-33, 41). "Posisi bersih" (piutang dikurangi titipan) TIDAK ADA; titipan dijumlah dengan saldo kredit
  tanpa dikurangkan terhadap eksposur. Di mode Semua PT angka mengikuti PT pemilik pelanggan dengan label PT (baris 25, 54).
* Pemasok (Supplier360Panel.jsx:221-224): Saldo hutang · Jatuh tempo 7 hari · Uang muka ke pemasok (`payables`,
  party_card.py:160-166); mode Semua PT = baris per PT berlabel, tanpa dijumlah (baris 231-234). Tidak ada "posisi bersih"
  (saldo hutang dikurangi uang muka). Satu kata: angka `overdue` dihitung di server (party_card.py:153-154) tetapi
  TIDAK ditampilkan di kepala pemasok.
* Rekening koran buku besar di kartu PEMASOK: TIDAK ADA. Grep "statement|rekening" di FE/features/purchasing hanya
  memberi hasil tak terkait (CashManagementView); tidak ada route `/suppliers/{id}/statement` di BE/routers
  (hanya `/customers/{id}/statement`, credit_desk.py:98). Padanan hutang yang ada: `/vendor-bills/payables/by-supplier/{id}`
  (vendor_bills.py:149) dan pembayaran dari `bills[].payments[]` (party_card.py:95-111), bukan jurnal GL akun hutang.
  Karena itu kartu hutang tidak bisa menjawab "saldo pemasok per tanggal X" dari buku besar; sisi pelanggan bisa.

## 8. Catatan implementasi lanjutan
1. Kerja yang murah dan langsung terasa: ganti ukuran ke `xl`/`full` (partyCards.jsx:69); kirim `status=all` dan
   tambah paginasi di jadwal tagihan (CustomerBillingTab.jsx:54); naikkan bawaan rentang Rekening Koran
   (CustomerStatementTab.jsx:102); tampilkan barang di baris pemasok dari `items` yang sudah ada.
2. Pakai ulang tabel barang `PreviewLines` / `SalesOrderPreview` sebagai komponen sebaris untuk SO pelanggan. DocLink
   lama tetap berguna untuk Jejak/tindakan.
3. Titik henti yang perlu keputusan pemilik: definisi "riwayat" (termasuk SO batal/draft/sample atau tidak), batas
   jumlah (paginasi vs semua), dan bentuk "SJ" untuk pemasok (GRN vs tagihan). Izin: SJ butuh `wms.view`, yang berbeda
   dari izin kartu (`customer.view`, `payment_plan.view`, `order.view`), sehingga bagian SJ perlu masuk
   `CUSTOMER_SECTIONS` (party_card.py:24) agar disembunyikan bagi yang tak punya izin (pola K-18).
