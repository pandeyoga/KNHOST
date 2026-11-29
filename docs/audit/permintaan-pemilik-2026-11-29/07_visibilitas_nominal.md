# Peta visibilitas nominal (harga & angka uang): riset tanpa implementasi

* HEAD `6f8393c`, 29 Nov 2026. Hanya baca: tidak ada berkas repo yang diubah. Jalur relatif ke `/home/user/KNHOST`.
* Permintaan pemilik (29 Nov): "ada adminsales yang tidak boleh melihat berapa nominal harga dari SO … pengaturan
  visibilitas … yang tidak bisa dilihat hanya nominalnya saja; list atau kolom di fiturnya tidak perlu dihapus, misal
  hanya dibintang-bintangi … masuk dalam custom hak akses dan role."
* Prinsip pemilik yang mengikat (`docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md:72-89`): wewenang hanya dari
  izin, pengecualian juga berupa izin ("melihat harga pokok" disebut eksplisit di :81), peran bawaan hanya preset.
  Karena itu visibilitas nominal = **izin di peran (kustom)**, tidak boleh berupa cek nama peran.
* Akibat penting: satu akun hanya punya satu peran (`backend/dependencies.py:123-126` membaca `user["role"]`). "Sebagian
  Admin Sales" = buat peran kustom "Admin Sales tanpa harga" beracuan `sales_admin`
  (`frontend/src/features/settings/entities/RoleEditorDrawer.jsx:190`, `base_role`), lalu pasang ke akun-akun itu.

## 0. Ringkasan

1. Sudah ada **empat** mekanisme penyembunyian yang terpisah, dan semuanya **membuang** angka, bukan membintangi:
   `strip_cost_fields` (HPP/margin), middleware `field_visibility` (grade/LOT/asal), middleware biaya Pesanan Khusus,
   dan pengosongan angka kartu pelanggan (K-18). Tidak ada satu pun untuk **harga jual**.
2. Semuanya sudah diturunkan dari izin, bukan nama peran (audit `06_asumsi_nama_peran.md:110`, baris R1). Pola terbaik
   untuk ditiru: `field_visibility` (izin positif per atribut, satu titik saring server, PDF & ekspor ikut).
3. Frontend belum punya komponen/format penyamaran. `formatCurrency(null)` menghasilkan "Rp 0"
   (`frontend/src/utils/formatters.js:1`), jadi menyamarkan dengan `null` justru menampilkan angka palsu.
4. Kunci API yang sama dipakai lintas domain (`price`, `grand_total`, `amount` ada di SO, PO, dan tagihan pemasok), jadi
   penyaring berbasis nama kunci global (gaya `COST_FIELDS`) tidak cukup: perlu **registri per jenis dokumen**.
5. Usulan: sumber daya izin `nominal` dengan tujuh aksi kelompok (§4), penyamaran di server (nilai diganti penanda
   `"••••"` + header/flag), dan satu formatter/komponen `Nominal` di layar.
6. Ditemukan juga empat kebocoran yang **sudah ada hari ini** (§3.1). Tiga di antaranya terjadi karena penyembunyian
   hanya di layar atau gerbangnya terlalu longgar.

## 1. Mekanisme yang sudah ada

### 1.1 `strip_cost_fields` + `COST_SAFE_ROLES` (HPP & margin)
* Daftar kunci global: `COST_FIELDS` = `unit_cost, base_unit_cost, harga_pokok, hpp, hpp_source, landed_cost_total,
  landed_cost_refs, cogs_amount, cogs, wac, margin, margin_pct, cogs_base, cogs_landed, cogs_returned`
  (`backend/core_utils.py:411-416`).
* `COST_SAFE_ROLES` = himpunan **id peran** yang memegang `costing.view` (`backend/core_utils.py:420`), diisi ulang dari
  matriks izin saat peran berubah (`backend/core_utils.py:423-426`; dipanggil `backend/services/custom_role_service.py:38-39`).
* `strip_cost_fields(data, role)` membuang kunci itu secara rekursif bila peran tidak termasuk himpunan
  (`backend/core_utils.py:429-437`).
* Dipanggil manual per endpoint: SO (`backend/routers/sales_orders.py:844,858,891,917`,
  `backend/routers/sales_orders_extra.py:183,187,534,579,753,860,895,922,972`), sample order
  (`backend/routers/sample_orders.py:115,291`), retur (`backend/routers/sales_returns.py:138,151`), roll & mutasi
  (`backend/routers/inventory.py:426,450,585,621,626,823`), produk (`backend/routers/products.py:434`,
  `backend/services/catalog_access.py:22`), dasbor produk (`backend/routers/dashboard.py:110-111`), profitabilitas
  (`backend/routers/finance_analytics.py:42`), Tanya KN (`backend/services/ai_tools.py:263,464`).
* Variasi langsung memakai himpunan: `backend/routers/sales_returns.py:733-740,886`, `backend/routers/dashboard.py:83-85`,
  `backend/routers/finance_analytics.py:61-66`, ekspor `backend/services/export_engine.py:49`.
* Penilaian: **berbasis izin** (bukan pelanggaran nama peran), tetapi (a) kunci dibuang sehingga layar tidak bisa
  membedakan "disembunyikan" dari "tidak ada data"; (b) harus diingat di tiap endpoint; (c) kunci global, sehingga
  `margin` di konteks lain ikut terbuang. Teks pesan masih menyebut nama peran: "Kolom biaya (HPP) hanya untuk
  admin/manajer" (`backend/services/export_engine.py:50`) dan "hanya terlihat oleh Manajer/Admin"
  (`frontend/src/features/sales/ReturnSettleModal.jsx:73`). Ini hanya tampilan, tetapi isinya salah bila preset diubah.

### 1.2 Middleware `field_visibility` (grade · LOT · asal) — pola acuan
* Izin positif `field_visibility.grade|lot|origin` (`backend/services/field_visibility.py:1-6`,
  `backend/permissions_config.py:3,620`), modul sakelar di editor peran (`backend/access_modules.py:218-221`).
* Kunci per atribut (`backend/services/field_visibility.py:19-27`), parameter penyaring yang bisa membocorkan lewat
  jumlah hasil ikut dibuang (`:28-30`), kosakata & layar hak akses dikecualikan (`:32-33`).
* Satu titik saring: middleware JSON (`:216-245`), cache per token 15 dtk (`:36,55-69`), dibatalkan saat peran berubah
  (`backend/services/custom_role_service.py:59`, `backend/routers/admin.py:485`), header `x-kn-fields-hidden` (`:243-244`).
* `redact(..., placeholder="—")` untuk PDF (`:173-212`; `backend/services/pdf_service.py:720-727`;
  `backend/routers/pdf.py:130-146`), ekspor (`backend/services/export_engine.py:47-48`).
* Dipasang di `backend/server.py:172-173`.

### 1.3 Middleware biaya Pesanan Khusus (`od_pricing.view_cost`)
* Kunci biaya OD (`backend/services/od_pricing_service.py:288-292`), redaksi OD & baris SO hasil OD (`:299-322`),
  cache token (`:325-339`), middleware hanya untuk awalan `/api/special-orders` & `/api/sales-orders` (`:293-294,342-363`),
  dipasang `backend/server.py:174-176`. Layar memakai `can(perms,"od_pricing","view_cost")`
  (`frontend/src/features/sales/SpecialOrderPricingPanel.jsx:32,142,204`).

### 1.4 Kartu pelanggan/pemasok (K-18, MN-T3)
* `backend/services/party_card.py:24-31` (bagian kartu → izin), `:45-46` (`_NOMINAL_PELANGGAN`: `credit_limit,
  deposit_balance, ar_outstanding, outstanding, overdue_amount, available_credit, store_credit_balance, credit`),
  `:63-80` (angka diisi `None` bila izin bagian tidak dipegang). Dipakai `backend/routers/crm.py:79-81`.
* Catatan: berkas rencana kartu pihak sedang dikerjakan agent lain (`docs/superpowers/plans/2026-11-29-kartu-pihak-bagian-1.md`,
  belum di-commit). Kelompok `piutang`/`hutang` harus diselaraskan dengannya, jangan diedit bersamaan.

### 1.5 Izin margin/nilai per modul
* `ai.view_margin`, `ai.view_stock_value` (`backend/permissions_config.py:747-750`; diperiksa
  `backend/services/analytics_catalog.py:58-59`, `backend/services/ai_chat_service.py:112-113,124`).
* `incentive.view_margin` (`backend/routers/incentive.py:258,403,434`), `od_pricing.view_cost` (§1.3).
* Kelompok sensitif "melihat HPP dan margin" (`backend/access_modules.py:576-577`).

### 1.6 Frontend
* Tidak ada komponen penyamaran nominal. Penanda `••••` hanya dipakai untuk rahasia integrasi (mis.
  `frontend/src/features/admin/IntegrationsPanel.jsx`, `frontend/src/features/documents/WhatsAppSettings.jsx`).
* Pemeriksa izin: `can()` (`frontend/src/config/roles.js:556`), `canCurrent()` (`:563-568`), `canSeeGrade()` (`:570-574`).
* Layar menebak dari ada/tidaknya kunci: `"hpp" in summary.totals` (`frontend/src/features/catalog/FamilyInfoTab.jsx:32`);
  satu-satunya flag eksplisit `cost_hidden` (`frontend/src/features/sales/ReturnSettleModal.jsx:73`).
* Format uang tersebar: `formatCurrency` dipakai 1.476 kali di 394 berkas; formatter lain `money()`
  (`frontend/src/features/crm/crmUtils.jsx:78`, `frontend/src/features/finance/payments/paymentApi.js:41`), `fmtRp`
  (`frontend/src/features/settings/approvalRulesConstants.js:11`), `rupiahText` (`frontend/src/utils/moneyConfirm.js:17`),
  `moneyText` (`frontend/src/utils/parseMoney.js:66`), `fmtNum` (`frontend/src/features/sales/SpecialOrderShared.jsx:5`,
  `frontend/src/features/sales/ReturnShared.jsx:31`), dan `toLocaleString("id-ID")` langsung di 110 berkas.

## 2. Inventaris field nominal per kelompok usulan

Kolom "Muncul di": L = daftar, D = detail/pratinjau, M = meja/kartu, HP = layar HP, C = cetak/PDF, E = ekspor,
N = notifikasi/WA, AI = Tanya KN.

### 2.1 `harga_jual` — harga jual & nilai dokumen penjualan
| Dokumen / koleksi | Kunci API | Endpoint · bukti | Muncul di |
|---|---|---|---|
| SO baris (`sales_orders.items[]`) | `price`, `subtotal`, `discount_amount`, `line_total`, `normal_price`, `list_price`, `global_price`, `floor_price`, `requested_price` | dibentuk `backend/routers/sales_orders.py:124-140,286,340-349`, `backend/services/config_service.py:731-733` | D, M, C, E, AI |
| SO kepala | `total_amount`, `items_discount_total`, `order_discount_amount`, `discount_total`, `net_subtotal`, `dpp`, `ppn_amount`, `grand_total`, `approval_amount`, `credit_override_used.amount`, `pending_approvals[].amount` + teks `reason` ber-Rupiah, `paid_total` | `backend/routers/sales_orders.py:667,673,694-713,734,746`; `GET /sales-orders` `backend/routers/sales_orders_extra.py:143-187`; detail `backend/routers/sales_orders.py:847` | L, D, M, HP, C, E, N, AI |
| Ringkasan status SO | `status_counts.*.total_amount/grand_total` | `backend/routers/sales_orders_extra.py:190,217-221`; chip `frontend/src/features/orders/OrdersView.jsx:143,191` | L |
| Dasbor (`orders[]` penuh) | seluruh kunci SO | `backend/routers/dashboard.py:97,112,207` (layar Pesanan memakainya, komentar `:56-60`) | L, HP |
| Meja Admin Sales | `rows[].value`, `total_value`, `subtitle` ber-Rupiah | `backend/routers/work_desks.py:97`; `backend/services/work_desk_service.py:52-58,115,133,568,802`; layar `frontend/src/features/sales_admin/DeskQueueCard.jsx:57,70-71,191`, `frontend/src/features/desks/GenericDeskPanel.jsx:14-17`, `frontend/src/features/sales_admin/KeepPendingPanel.jsx:125` | M |
| Pratinjau verifikasi SO | baris `price`, `line_total`, total | `backend/routers/work_desks.py:105`; `frontend/src/features/sales_admin/OrderPreviewCard.jsx:97-99,126-147` | M |
| Pelacak SO | `grand_total`, sisa tagihan | `backend/routers/work_desks.py:201-212`; `backend/services/so_tracker_service.py:36,139`; `frontend/src/features/sales_admin/SoTrackerCard.jsx:26,141,153` | M |
| Pratinjau dokumen SO | `price`, `subtotal`, `discount_*`, `ppn_amount`, `grand_total`, `paid_total` | loader `frontend/src/features/documents/preview/docLoaders.js:26`; isi `frontend/src/features/documents/preview/bodies/SalesOrderPreview.jsx:15-16,26-31,47-52` | D |
| Daftar & panel SO | `grand_total`, `dpp` | `frontend/src/features/orders/orderListParts.jsx:106-108`, `OrderDetailPanel.jsx` (15 pemanggilan format), `SOCompactPanel.jsx` | L, D |
| Cetak SO / Penawaran / Faktur / Faktur Pajak | `price`, `total`, `totals[]`, `terbilang`, `_amount` (sudah berupa teks Rupiah) | `backend/services/pdf_resolvers.py:288-321,339-362,1465-1466`; jenis `invoice`, `tax_invoice` di registri `:1464-1497` | C, N (WA) |
| Ekspor SO & baris SO | `net_subtotal, discount_total, dpp, ppn_amount, grand_total, paid_total`; `items.price, items.line_total` | `backend/services/export_registry.py:64-66,81-83` | E |
| Harga khusus | `requested_price`, `normal_price`, `target_price` | `backend/routers/price_approvals.py:43,169,191`; pratinjau `frontend/src/features/documents/preview/bodies/PriceApprovalPreview.jsx`; HP `frontend/src/features/mobile/MobileApprovalInbox.jsx:81,92`; notifikasi `backend/services/price_approval_service.py:150-151` | L, D, HP, N |
| Daftar harga & harga pelanggan | harga per produk/pelanggan, `quote`, `floor` | `backend/routers/pricelist.py:28,41,51`; `backend/routers/customer_prices.py:44,58,70,103,134,156`; `frontend/src/hooks/useEffectivePrices.js:9` | L, E, HP (katalog, keranjang) |
| Produk (harga umum) | `price` | `GET /products`, dasbor `products[]` `backend/routers/dashboard.py:111`; keranjang `frontend/src/components/CartPanel.jsx`, POS `frontend/src/features/pos/CheckoutDrawer.jsx`, HP `frontend/src/features/sales/mobile/MobileCatalog.jsx`, `MobileCart.jsx` | L, HP |
| Sample order, retur jual, nota kredit | `grand_total`, `net_amount`, refund | `backend/routers/sample_orders.py:115,291`; `backend/routers/sales_returns.py:138` (`total_amount`) | L, D, C |
| Harga antar-PT pada pemenuhan | `unit_price` internal | `frontend/src/features/sales_admin/FulfillmentLineCard.jsx:62` | M |
| Notifikasi giliran SO | `body` = pihak · Rupiah · tahap | `backend/services/turn_notification_service.py:161-169`; pembatalan `backend/services/so_cancel_service.py:523,531` | N |
| Tanya KN | metrik `net_sales, gross_sales, discount_total, ppn_amount` (`unit: idr`); daftar `value`; dokumen `grand_total, ppn_amount, paid_total` | `backend/services/analytics_catalog.py:75-79`; `backend/services/ai_tools.py:127-129,240-241,444-460` | AI |

### 2.2 `harga_pokok` — HPP, biaya, nilai persediaan, margin
| Dokumen | Kunci | Bukti | Muncul di |
|---|---|---|---|
| Roll & mutasi | `unit_cost`, `base_unit_cost`, `landed_cost_total`, riwayat biaya | `backend/routers/inventory.py:45,371,426-450,588-626`; ekspor `backend/services/export_registry.py:128` | L, D, E |
| HPP produk / WAC | `hpp`, `hpp_source`, `wac`, `margin` | `backend/routers/costing.py:16-27` (dijaga `costing.view`); `backend/routers/dashboard.py:78-85` | L |
| Analitik stok | `value`, `value_base`, `value_landed`, `aging[].value`, `by_class[].value` | `backend/routers/inventory.py:152-163`; `backend/services/stock_analytics_service.py:306-352,389-405` | L (lihat §3.1 G1) |
| Profitabilitas | `cogs*`, margin | `backend/routers/finance_analytics.py:30-66`, ekspor `:49` | L, E |
| Baris SO hasil OD, retur | `cost_price`, `margin_pct`, `cogs_amount`, jurnal biaya | §1.3; `backend/routers/sales_returns.py:733-740` | D |
| Templat produk | biaya | `backend/routers/product_templates.py:42-43` | D |
| Komisi berbasis margin | `margin_pct` | `backend/routers/incentive.py:258`; `backend/services/incentive_sheet_service.py:378` | L, E |
| Tanya KN | metrik margin & nilai stok | `backend/services/analytics_catalog.py:58-59` | AI |

### 2.3 `harga_beli` — harga & nilai pembelian
* PO: `items[].price`, `discount_percent`, `grand_total`, `dpp`, `ppn_amount`, `amount_paid`, `outstanding`
  (`backend/schemas_purchasing.py:46-47`; `backend/routers/purchase_orders.py:283,305,1067`;
  `backend/routers/purchase_orders_extra.py:203`). Cetak `backend/services/pdf_resolvers.py:1467` (+ `po_receipt`, `rfq`).
  Antrean persetujuan/terima PO bernilai `backend/services/role_desk_service.py:158,232`. Tanya KN `backend/services/ai_tools.py:160-168`.
* Harga pemasok: `GET /supplier-items` dan `/supplier-contracts` (`backend/routers/supplier_items.py:42-150`,
  `backend/routers/supplier_contracts.py:35-121,238`), harga kontrak OD (§1.3).
* GR/IR & biaya masuk: `backend/routers/gr_ir.py:26`, `backend/services/pdf_resolvers.py` jenis `landed_cost`.

### 2.4 `piutang` — tagihan & pembayaran pelanggan
* Kwitansi `amount`, alokasi, deposit (`backend/routers/ar_receipts.py:54,63,71`; `backend/services/ar_receipt_service.py:537,678`).
* Umur piutang (`backend/routers/ar_aging.py:43,82,95`), meja kredit & rekening koran (`backend/routers/credit_desk.py:64,75,98,106,127,137`),
  saldo & jadwal tagihan (`backend/routers/customer_balances.py:42,73`), kartu pelanggan (§1.4).
* Teks pengingat WA ke pelanggan (`backend/routers/credit_desk.py:127`) dan PDF rekening koran (`:106`) bukan JSON.
* Status bayar SO (`payment_status`) bisa tetap tampil; nominalnya ikut kelompok ini atau `harga_jual` (pertanyaan P4).

### 2.5 `hutang` — tagihan & pembayaran pemasok
* Tagihan pemasok, ringkasan hutang (`backend/routers/vendor_bills.py:59,78,134`), pembayaran (`backend/routers/ap_payments.py:63,70`),
  kontrabon (`backend/routers/contra_bons.py:94,109,118`), kartu pemasok (`backend/services/party_card.py:34-42`).

### 2.6 `komisi_gaji`
* Insentif/komisi (`backend/routers/incentive.py:85,98,156`; lembar `backend/services/incentive_sheet_service.py`; tarif
  `backend/services/commission_rate_service.py`), penggajian (`backend/routers/hr_payroll.py:49,116,155`; slip PDF
  `backend/services/hr_payroll_pdf.py`). Layar ini sudah dijaga izin layar (`hr.manage_payroll`, `payroll.*`, `incentive.view`).

### 2.7 `laporan_keuangan` — laporan & angka KPI
* Laba rugi, neraca, arus kas + CSV (`backend/routers/financial_statements.py:59,73,89`), buku besar (`backend/routers/gl.py:45,59,150`),
  proyeksi kas (`backend/routers/finance_analytics.py:117`), KPI sales (`backend/routers/crm.py:416`, izin
  `order.view_sales_kpi` `backend/permissions_config.py:791-794`), beranda manajer (`manager_home.view`), metrik Tanya KN `idr`
  (16 metrik di `backend/services/analytics_catalog.py`).

## 3. Jalur bocor

### 3.1 Kebocoran yang sudah ada di HEAD (perlu dicek ulang sebelum diperbaiki)
* **G1 · Nilai persediaan untuk pemegang `product.view`.** `GET /inventory/stock-analytics` hanya memeriksa `product.view`
  (`backend/routers/inventory.py:161`) dan mengirim `value/value_base/value_landed` berbasis `unit_cost`
  (`backend/services/stock_analytics_service.py:306,338,351-352,402-404`). Kunci ini tidak ada di `COST_FIELDS`
  (`backend/core_utils.py:411-416`) dan tidak disaring. Menu hanya disembunyikan dari peran tertentu
  (`frontend/src/config/hubTabs.js:264`), padahal preset `sales` memegang `product.view` (`backend/permissions_config.py:109`).
* **G2 · `orders[]` di `/api/dashboard` tidak disaring biaya.** `backend/routers/dashboard.py:112` hanya `safe_doc`, tanpa
  `strip_cost_fields`. Middleware biaya OD hanya untuk awalan `/api/sales-orders` (`backend/services/od_pricing_service.py:294,345`),
  jadi kunci biaya baris SO hasil OD (bila tersimpan) lewat dari jalur dasbor. Perlu verifikasi data.
* **G3 · PDF hanya dijaga `document.print`.** `backend/routers/pdf.py:125` tidak memeriksa izin modul dokumen, padahal
  registri punya `module` (`backend/services/pdf_resolvers.py:1465-1468`). Preset `warehouse` memegang `document.print`
  (`backend/permissions_config.py:449`), sehingga bisa mencetak `vendor_bill`/`purchase_order` berharga bila tahu id-nya.
* **G4 · Kirim dokumen WA tanpa redaksi.** `backend/services/delivery_service.py:95-96` merender PDF tanpa `hidden`,
  berbeda dengan `backend/routers/pdf.py:130-146`. Gerbangnya hanya `document_delivery.send` (`backend/routers/deliveries.py:45`),
  yang dipegang `sales_admin` (`backend/permissions_config.py:318`). PDF berharga bisa dikirim ke nomor sendiri.

### 3.2 Jalur yang membuat penyamaran hanya di layar tidak cukup
1. **Respons API dibaca layar lain.** Satu SO terbaca dari `/sales-orders/{id}`, `/dashboard` (`backend/routers/dashboard.py:207`),
   `/sales-admin/desk`, `/desks/so-tracker`, `/sales-orders/{id}/verification` (`backend/routers/work_desks.py:97,105,201`),
   kartu pelanggan (`backend/services/party_card.py:77-79` `order_history`), antrean persetujuan
   (`backend/services/approval_backlog_service.py:533,543,548`), dan Tanya KN. Middleware berawalan path saja
   (gaya `od_pricing_service.py:345`) melewatkan agregator ini.
2. **Total yang membuka harga.** `line_total = qty × price` dan `qty` tetap terlihat. Ini terjadi di layar
   (`frontend/src/features/sales_admin/OrderPreviewCard.jsx:97-99`) dan di pratinjau yang menghitung ulang
   `price × quantity` (`frontend/src/features/documents/preview/bodies/SalesOrderPreview.jsx:31`). Rantai lain:
   `dpp`, `ppn_amount` ÷ tarif, `discount_amount` ÷ `discount_percent`, `paid_total` + status "Lunas", `terbilang`
   (`backend/services/pdf_resolvers.py:316`), `approval_amount`, `credit_override_used.amount`
   (`backend/routers/sales_orders.py:734,746`), serta komisi ÷ tarif. Aturannya: semua angka dalam satu rantai disamarkan
   bersama. Persentase (diskon %, tarif PPN, DP %) aman dibiarkan.
3. **Teks yang sudah berisi Rupiah.** `pending_approvals[].reason` (`backend/routers/sales_orders.py:667,673`), subtitle
   meja (`backend/services/work_desk_service.py:568,802`), pesan galat (`backend/services/ar_receipt_service.py:678`;
   ada 6 `detail=f"...{rupiah(...)}"`), riwayat/jejak audit. Teks ini tidak bisa disamarkan per kunci.
4. **Urut, saring, cari berdasarkan nilai.** Urut "Nilai terbesar" di layar membocorkan peringkat
   (`frontend/src/features/sales_admin/DeskQueueCard.jsx:57`, `SoTrackerCard.jsx:26`). Ekspor sudah menolak saring/urut
   pada kolom yang ditolak (`backend/services/export_engine.py:255-261,278-282`), jadi nominal harus masuk `_col_denied`.
   Daftar SO berurut tetap `created_at` (`backend/routers/sales_orders_extra.py:181-182`). Endpoint lain yang menerima
   `sort`/rentang nilai belum disapu.
5. **Ekspor.** Mesin ekspor memakai tipe `money` (36 kolom, `backend/services/export_registry.py:16-23`) dan bendera
   `cost=True` yang hanya mencakup HPP (`:84,128,311`). Ekspor lama di luar mesin ini (openpyxl/CSV) juga ada:
   `pricelist.py:51`, `customer_prices.py:156`, `financial_statements.py`, `finance_analytics.py:49`,
   `supplier_contracts.py:238`, `incentive.py:319`, `hr_payroll.py`. Ekspor bukan JSON, jadi tidak bisa disaring middleware.
6. **PDF/cetak.** Resolver mengubah angka menjadi teks lebih dulu (`fmt_rp`, `terbilang`, `backend/services/pdf_resolvers.py:295-321`),
   sehingga penyamaran harus dilakukan sebelum format. Kait `redact(placeholder)` sudah ada (`backend/services/pdf_service.py:720-727`).
   Templat dokumen bisa diubah Admin (`backend/routers/pdf.py:264,295`).
7. **Notifikasi & WhatsApp.** Isi notifikasi dirender sekali saat dibuat untuk semua penerima satu peran
   (`backend/services/notification_service.py:69-75`; contoh `backend/services/turn_notification_service.py:161-169`,
   `backend/services/price_approval_service.py:150-151`). WA meneruskan `title/body` apa adanya
   (`backend/services/wa_alert_service.py:150-154`), ringkasan harian ikut memuat contoh isi
   (`backend/services/digest_service.py:163-164`). Pesan WA yang sudah terkirim tidak bisa ditarik.
8. **Pratinjau dokumen.** Pratinjau memanggil endpoint yang sama (`frontend/src/features/documents/preview/docLoaders.js:26-53`).
   Itu aman bila server menyamarkan, tetapi akan menampilkan "Rp 0" bila nilainya `null` (`frontend/src/utils/formatters.js:1`).
9. **HP.** Layar HP memakai API yang sama dan format sendiri (mis. `frontend/src/features/sales/mobile/MobileCart.jsx`,
   `MobileCollectionTargets.jsx` 13 pemanggilan, `frontend/src/features/mobile/MobileApprovalInbox.jsx:81`).
10. **Tanya KN.** Ada alat daftar/dokumen (`backend/services/ai_tools.py:240-263,444-464`) dan metrik `idr`
    (`backend/services/analytics_catalog.py:66-79`). Model bisa menjumlah atau menyebut angka dari hasil alat, jadi
    penyaringan harus terjadi sebelum hasil alat masuk ke model. Riwayat percakapan lama juga sudah memuat angka.
11. **Tulis-balik.** Editor yang mengisi ulang harga lama (`frontend/src/features/orders/OverrideLinesEditor.jsx:29-30`)
    dan PATCH yang mengirim balik objek bisa mengirim penanda samaran sebagai nilai. Server harus menolaknya.
12. **Cache/replay.** `IdempotencyMiddleware` (`backend/server.py:167`) menyimpan respons di lapisan dalam. Middleware
    penyamaran harus berada di luar lapisan itu (dipasang sesudahnya, seperti `server.py:172-176`) supaya hasil replay
    juga tersamarkan.

### 3.3 Rekomendasi
Samarkan di server sebelum respons dikirim, per jenis dokumen (registri jalur field). Nilai angka diganti penanda tetap
`"••••"`, objek diberi `"_nominal_hidden": ["harga_jual", …]`, dan respons diberi header `X-KN-Nominal-Hidden`. Di layar,
penanda dirender "Rp ••••". Penyamaran hanya di layar tidak memadai karena butir 1, 5, 6, 7, dan 10.

## 4. Model izin usulan

### 4.1 Bentuk
* **Sumber daya `nominal`** (label "Visibilitas Nominal"). Aksinya izin positif "boleh melihat", mengikuti preseden
  `field_visibility.grade|lot|origin` (`backend/permissions_config.py:3`; `backend/services/field_visibility.py:45-51`).
  Aksi non-baku diizinkan bila tidak ada yang cocok, asalkan diberi label Indonesia (`docs/blueprint/02_STANDAR.md:141-142`).

| Aksi | Label usulan | Isi (lihat §2) |
|---|---|---|
| `nominal.harga_jual` | Lihat harga jual & nilai penjualan | SO, penawaran, faktur, faktur pajak, sample, retur jual, harga khusus, daftar harga, harga produk |
| `nominal.harga_pokok` | Lihat HPP, biaya, nilai stok & margin | pengganti dasar `COST_SAFE_ROLES` |
| `nominal.harga_beli` | Lihat harga & nilai pembelian | PO, harga/kontrak pemasok, GR/IR, biaya masuk |
| `nominal.piutang` | Lihat piutang & uang masuk pelanggan | kwitansi, umur piutang, rekening koran, plafon |
| `nominal.hutang` | Lihat hutang & pembayaran pemasok | tagihan pemasok, kontrabon, pembayaran |
| `nominal.komisi_gaji` | Lihat komisi, insentif & gaji | insentif, tarif komisi, penggajian |
| `nominal.laporan_keuangan` | Lihat angka laporan & KPI | laporan keuangan, buku besar, KPI, beranda manajer |

* Katalog: satu modul baru `nominal` (grup "Organisasi"), `sensitive: True`, ditambahkan ke `_SENSITIVE_GROUPS`
  (analog `backend/access_modules.py:576-577`), label di `RESOURCE_LABEL`/`ACTION_LABEL` (`backend/access_modules.py:598,635`).
  Karena tidak punya aksi `view`, modul ini otomatis menjadi **modul sakelar** Mati/Nyala (`backend/access_modules.py:478-487`;
  `frontend/src/features/settings/entities/RoleModuleRow.jsx:18-21`). Pilihan per kelompok tersedia di "Konfigurasi
  lanjutan" (`frontend/src/features/settings/entities/RoleAdvancedPanel.jsx:1-30`, dipasang `RoleEditorDrawer.jsx:370`).
* Alternatif yang **tidak** disarankan: aksi `view_price` di tiap sumber daya (`order`, `sample_order`, `price_approval`,
  `pricelist`, `tax_invoice`, `sales_return`, `ar_receipt`, `customer`). Harga jual muncul di ≥8 sumber daya, sehingga
  kombinasi setengah-nyala mudah bocor.
* Hubungan dengan izin lama:
  * `costing.view` tetap membuka layar HPP (nav `backend/access_modules.py:232`). Angka HPP di layar lain mengikuti
    `nominal.harga_pokok`.
  * `ai.view_margin`, `od_pricing.view_cost`, `incentive.view_margin` berlaku sebagai "izin sendiri **dan**
    `nominal.harga_pokok`" (pertanyaan P12).
* Batas kenaikan hak (E1–E3, `docs/blueprint/02_STANDAR.md:147-154`) otomatis berlaku karena izin ini berupa pasangan
  (sumber daya, aksi).

### 4.2 Preset bawaan (bisa diubah, kecuali `admin` yang terkunci `backend/services/custom_role_service.py:22`)
Prinsip: hari pertama tidak ada perubahan yang terlihat. Pemberian awal = siapa yang hari ini sudah melihat angka itu.
| Preset | jual | pokok | beli | piutang | hutang | komisi/gaji | laporan | Dasar hari ini |
|---|---|---|---|---|---|---|---|---|
| admin | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | terkunci |
| manager | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | `costing.view` `permissions_config.py:743` |
| finance | ✓ | – | ✓ | ✓ | ✓ | ✓ | ✓ | `order.view` `:382`, AP/AR |
| sales_admin | ✓ | – | – | ✓ | – | – | ✓ (KPI) | `order` `:291`, `ar_receipt.view` `:349`, KPI `:791` |
| sales | ✓ | – | – | ✓ (milik) | – | ✓ (milik) | – | `order` `:122` |
| warehouse | ✓? | – | ✓? | – | – | – | – | `order.view` `:447`, `purchase_order.view` `:453` (P9) |
| warehouse_admin | ✓? | – | ✓? | – | – | – | – | `:550,556` (P9) |
| md | ✓ | – | ✓ | – | – | – | – | `pricelist` `:516`, `order` `:520`, PO `:526` |
| sample_admin | ✓ | – | – | – | – | – | – | `:582-584` |
| designer, driver, qc, md_quality | – | – | – | – | – | – | – | tanpa izin dokumen uang |

* Migrasi sekali jalan (pola `prt4:izin-kpi-sales`, `backend/services/custom_role_service.py:317-321`): beri tiap
  kelompok ke **setiap peran di matriks, termasuk peran kustom**, yang hari ini memegang izin sumbernya. Untuk
  `harga_pokok`, sumbernya adalah anggota `COST_SAFE_ROLES`. Sesudah itu pemilik mematikan `harga_jual` di peran
  kustom "Admin Sales tanpa harga".

### 4.3 Interaksi dengan aksi tulis
* **Buat SO tanpa melihat harga: boleh.** Harga diambil otomatis dari rantai harga (`backend/routers/sales_orders.py:286`,
  `_price_refs` `:124-140`). Pengguna hanya mengisi produk & qty (`backend/schemas.py:497-506`). Respons dan keranjang
  disamarkan.
* **Mengetik harga** (harga khusus `requested_price` `backend/schemas.py:506`, `sample_price` `:528`, ubah harga
  `order.override`/`OverrideLinesEditor.jsx:29-30`, harga PO `backend/schemas_purchasing.py:46`): usulan ditolak server
  tanpa izin kelompoknya, karena orang tidak bisa menawar tanpa melihat harga pembanding (P6).
* **Menyetujui nilai** (`order.approve`, aturan persetujuan per rentang nominal): usulan wajib melihat nominal (P7).
* **Mengisi uang masuk** (kwitansi): nominal yang diketik sendiri tetap terlihat di formulir sebelum disimpan. Sisa
  tagihan dan pesan galat yang menyebut saldo (`backend/services/ar_receipt_service.py:678`) disamarkan.
* **Penanda kembali ke server.** Semua jalur tulis menolak `"••••"`. Model Pydantic `float` sudah menolak string
  (422). Untuk body berupa `dict`, perlu satu pemeriksa bersama.

## 5. Pendekatan implementasi (garis besar, tanpa kode)

1. **Registri server** `nominal_registry`: jenis dokumen → awalan path API + jalur field per kelompok (mis. `sales_order`:
   `items[].price|subtotal|discount_amount|line_total|normal_price|list_price|global_price|floor_price`, kepala
   `total_amount…grand_total|paid_total|approval_amount|credit_override_used.amount|pending_approvals[].amount`). Jalur
   per dokumen dipakai, bukan nama kunci global, karena `price`/`grand_total` juga milik PO (`backend/routers/purchase_orders.py`)
   dan tagihan pemasok (`backend/routers/vendor_bills.py`). Baris campuran (meja, antrean persetujuan) dipetakan lewat
   `ref_type` (`backend/services/work_desk_service.py:114`).
2. **Satu titik saring.** Gabungkan tiga middleware JSON (`field_visibility`, biaya OD, nominal) menjadi satu redaktor
   respons dengan satu kali parse, dan dengan cache/invalidasi yang sama (`backend/services/field_visibility.py:36-69`).
   Agregator lintas dokumen (dasbor, meja, pelacak, kartu pihak, Tanya KN) memanggil helper yang sama di service, karena
   strukturnya tidak mengikuti path. `strip_cost_fields` dipensiunkan menjadi kelompok `harga_pokok` di registri, dan
   `COST_SAFE_ROLES` diganti pemeriksaan izin.
3. **Teks ber-Rupiah.** Simpan angka terstruktur (`amounts: [{group, value}]`) di samping teks, lalu render per penerima
   saat dibaca. Untuk data lama, samarkan pola `Rp …` di `title/body/reason/subtitle` bila penerima tidak memegang
   kelompok dokumen itu. WA dan ringkasan harian dirender per penerima sebelum dikirim.
4. **Frontend.** Konstanta `NOMINAL_MASK = "••••"`. `formatCurrency` dan formatter lain di §1.6 mengembalikan "Rp ••••"
   bila nilainya penanda, sehingga 394 berkas langsung ikut tanpa disentuh satu per satu. Komponen `<Nominal value
   group>` dipakai untuk aritmetika, yaitu tempat yang memaksa `Number(x) || 0`
   (`frontend/src/features/desks/GenericDeskPanel.jsx:17`, `frontend/src/features/sales_admin/DeskQueueCard.jsx:71,187-191`,
   `SalesOrderPreview.jsx:31`). Urut "Nilai terbesar" dimatikan bila tersamar. Antrean meja diberi `value_kind:"hidden"`
   (kait sudah ada, `backend/services/work_desk_service.py:121-123`). Interceptor axios (`frontend/src/services/apiClient.js:37`)
   mencatat header untuk uji/peringatan. Penanda dipilih ketimbang `null` karena `null` tampil "Rp 0"
   (`frontend/src/utils/formatters.js:1`).
5. **PDF.** Resolver menerima himpunan kelompok tersembunyi dan menyamarkan angka mentah **sebelum** `fmt_rp`/`terbilang`
   (`backend/services/pdf_resolvers.py:295-321`). `terbilang` diganti "—". `delivery_service` dan `/pdf/render` memakai
   jalur yang sama, ditambah pemeriksaan izin modul dokumen (G3, G4).
6. **Ekspor.** Tambah atribut `nominal="harga_jual"` pada `C()` (`backend/services/export_registry.py:16-23`) dan
   tangani di `_col_denied` (`backend/services/export_engine.py:46-53`), sehingga saring/urut otomatis ikut tertolak.
   Ekspor lama openpyxl/CSV (§3.2 butir 5) diberi helper yang sama: kolom tetap ada, isi "••••" (P8).
7. **Tanya KN.** Metrik `unit: idr` mendapat `requires=(("nominal", <kelompok>),)` (`backend/services/analytics_catalog.py:66-68`),
   hasil alat daftar/dokumen lewat helper registri sebelum dikembalikan ke model (`backend/services/ai_tools.py:263,464`),
   dan prompt diberi tahu kelompok yang tersembunyi (pola `backend/services/ai_chat_service.py:112-124`).
8. **Uji.**
   * Sapuan peran per kelompok: peran kustom tanpa peran acuan dengan izin layar penuh tetapi tanpa `nominal.<kelompok>`
     memanggil setiap endpoint di registri. Hasilnya tidak boleh ada angka di jalur terdaftar dan harus ada penanda;
     dengan izin, angka utuh. Ini pola uji `docs/blueprint/02_STANDAR.md` §3.2 butir 4.
   * PDF HTML tanpa digit pada kolom harga dan `terbilang`; ekspor; isi notifikasi.
   * Jest: `formatCurrency(MASK)`, `SalesOrderPreview` dan `OrderPreviewCard` tanpa "Rp 0", urutan dimatikan.
9. **Penjaga (ratchet, pola `scripts/guardrails/_ratchet.py`).** (a) setiap `C(..., "money")` wajib punya `nominal=`;
   (b) setiap metrik `idr` wajib `requires` nominal; (c) uji dinamis: dalam mode uji, redaktor memeriksa respons untuk
   peran tersamar dan menggagalkan uji bila ada kunci bernama uang (`price|amount|total|cost|value|dpp|ppn|…`) berisi
   angka yang tidak ada di registri atau daftar-boleh; (d) `rupiah(` baru di teks notifikasi atau galat wajib lewat
   pembungkus nominal.

### 5.1 Ukuran & urutan
| Gelombang | Isi | Ukuran |
|---|---|---|
| 0 | Keputusan P1–P16, izin + katalog + migrasi pemberian awal (tanpa perubahan perilaku) | S |
| 1 | **`harga_jual` SO** untuk kasus Admin Sales: registri SO/sample/harga khusus/daftar harga/produk, redaktor, dasbor & meja & pelacak & verifikasi, formatter & `Nominal`, pratinjau, PDF SO/penawaran/faktur/faktur pajak, ekspor SO, notifikasi giliran SO, metrik Tanya KN penjualan, tolak tulis harga | L (BE M, FE M) |
| 2 | `harga_pokok`: pindahkan `strip_cost_fields`/`COST_SAFE_ROLES` ke registri, tutup G1–G2 | M |
| 3 | `harga_beli` (PO, pemasok, GR/IR, biaya masuk) + G3 | M |
| 4 | `piutang` & `hutang`, selaras kartu pihak (§1.4) | M |
| 5 | `komisi_gaji`, `laporan_keuangan` (layar sudah dijaga izin layar; terutama ubin KPI & Tanya KN) | S–M |
| 6 | Teks notifikasi/WA/ringkasan terstruktur + penjaga ratchet penuh | M |

## 6. Pertanyaan untuk pemilik (jawabannya mengubah yang dibangun)
* **P1.** Pengguna tersamar tetap melihat qty, satuan, produk, pelanggan, dan status? (usulan: ya)
* **P2.** Cetak/PDF: boleh mencetak dengan harga "••••", tidak boleh mencetak dokumen berharga, atau tetap boleh
  mencetak salinan pelanggan berharga penuh (misalnya Admin Sales mengirim faktur ke pelanggan)? Sama untuk kirim WA.
* **P3.** Total di meja, chip status, beranda/KPI, dan pelacak ikut disamarkan? (usulan: ya, karena total membuka harga)
* **P4.** Status bayar ("Lunas/Sebagian") tetap terlihat tanpa nominal? Bila `piutang` nyala tetapi `harga_jual` mati,
  nominal kwitansi SO lunas membuka total SO. Apakah `piutang` sebaiknya otomatis menyalakan `harga_jual`?
* **P5.** "Harga jual" mencakup juga katalog, daftar harga, harga pelanggan, keranjang, dan POS, atau hanya dokumen SO
  (Admin Sales mungkin perlu harga katalog saat melayani)?
* **P6.** Pengguna tersamar boleh mengajukan harga khusus atau mengubah harga baris? (usulan: tidak)
* **P7.** Pengguna tersamar boleh menyetujui dokumen bernilai? (usulan: tidak; persetujuan memerlukan izin melihat)
* **P8.** Ekspor: kolom tetap ada berisi "••••", atau kolom ditolak seperti HPP hari ini?
* **P9.** Preset gudang (`warehouse`, `warehouse_admin`) tetap melihat harga SO dan PO secara bawaan seperti hari ini?
* **P10.** Sales boleh melihat komisinya sendiri? Komisi ÷ tarif membuka omzet.
* **P11.** Tanya KN untuk pengguna tersamar: menolak pertanyaan nilai, atau menjawab dengan "nominal disembunyikan"?
  Riwayat percakapan lama yang sudah berisi angka dibiarkan?
* **P12.** Izin margin lama (`costing.view`, `ai.view_margin`, `od_pricing.view_cost`, `incentive.view_margin`) dilebur
  ke `harga_pokok`, atau tetap terpisah ditambah syarat `harga_pokok`?
* **P13.** Harga antar-PT (transfer price) masuk `harga_pokok` atau kelompok sendiri?
* **P14.** Notifikasi lama yang sudah berisi Rupiah disamarkan saat dibaca? (WA yang sudah terkirim tidak bisa ditarik)
* **P15.** Jejak audit sebelum/sesudah nilai ikut disamarkan menurut kelompok?
* **P16.** Diskon %, tarif PPN, dan DP % tetap terlihat? (usulan: ya)
