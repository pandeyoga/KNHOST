# Audit B — Rujukan pelanggan & sales di seluruh ERP (11 Des 2026)

Sifat: **read-only** (tanpa ubahan kode). Dasar: kode di `HEAD deb145de` + pemindaian bentuk dokumen pada empat basis
data dev (`test_database`, `kn_test_trial`, `kn_uat_23okt`, `kn_verify_owner3`) memakai `mongosh` baca-saja (contoh
≤ 4.000 dokumen per koleksi, jalur field yang namanya mengandung customer/cust_/buyer/party/pihak/pelanggan/toko/earmark).
Melanjutkan `temuan-awal.md` — butir yang sudah ada di sana tidak diulang, hanya dirujuk "(TA)".

Singkatan: **SO** = `sales_orders`; **PT** = `entity_id`; **potret** = nilai disalin saat dokumen dibuat; **hidup** =
dibaca dari `customers` saat dipakai; **merge** = `services/customer_merge_service.py`.

---

## 1. Koleksi yang menyimpan rujukan ke pelanggan

**54 koleksi** (di luar `customers` sendiri) menyimpan rujukan ke pelanggan: id, id bernama lain, id bersarang, atau
hanya nama. Ditambah dua catatan: `audit_logs` (`entity_id` = id pelanggan untuk aksi pelanggan; sengaja dilewati merge,
`customer_merge_service.py:12`) dan `generated_documents` (dibaca per `customer_id` di `customer_service.py:271` tetapi
field itu **tidak pernah ditulis**, `routers/documents.py:291-299`).

Aturan merge (`customer_merge_service.py:76-86`): hanya `update_many({"customer_id": sumber})` **tingkat atas** di semua
koleksi + `inventory_rolls.earmarked_for.id`. Field bernama lain, field di dalam array, dan saldo yang disimpan di dokumen
pelanggan **tidak** dipindah. Kolom "Merge": Ya = dipindah; **Tidak** = tetap menunjuk pelanggan sumber yang sudah
`merged`.

Kolom "Ganti nama / pindah PT": apa yang tidak ikut berubah bila nama toko diganti atau PT pemilik data dipindah.
Potret nama memang benar untuk dokumen cetak; masalahnya ada di **pencarian, pengelompokan, dan penggabungan per nama**
(lihat §1.3).

### 1.1 Tabel

| # | Koleksi | Field rujukan (id) | Field potret | Sifat | Indeks rujukan | PT | Merge | Ganti nama / pindah PT · risiko yatim |
|---|---|---|---|---|---|---|---|---|
| 1 | `sales_orders` | `customer_id`; **`payments[].customer_id`** (data lama) | `customer_name`, `customer_city`, `shipping_city`, `shipping_address{recipient_name…}`, `shipping_address_id`, `backorders[].customer_city`; sales: `sales_name`, `sales_team[]`, `sales_attribution[]` | potret saat buat (`routers/sales_orders.py:700-706`, `807-816`) | (`customer_id`,`created_at`) | ya | Ya (tingkat atas); **Tidak** `payments[]` | Cari daftar pakai `customer_name` (`sales_orders_extra.py:191-192`) → nama baru tidak menemukan pesanan lama. `shipping_address_id` bisa yatim bila alamat pelanggan diganti utuh lewat PATCH `addresses` atau dibuang dedupe merge (`merge:87-88`) |
| 2 | `shipments` (surat jalan) | `customer_id` **hanya** pada SJ dari retur (`return_cutloss_split_service.py:268`, `return_roll_settlement_service.py:622`) | `customer_name` (idem) | potret | tidak ada; SJ biasa dicari lewat (`order_id`,`created_at`) | ya | Ya | SJ biasa (`shipment_service.py:96-112`) **tanpa** `customer_id` → "kirim terakhir per toko" wajib join `order_id` |
| 3 | `ar_receipts` | `customer_id` | `customer_name` (nama hidup saat kwitansi, `ar_receipt_service.py:926-927`) | potret | `customer_id` | ya | Ya | — |
| 4 | `payment_plans` | `customer_id` | `customer_name` = potret **SO** (`payment_plan_service.py:422`) | potret berantai | (`customer_id`,`status`) | ya | Ya | dicari per nama (`payment_plan_service.py:782`) |
| 5 | `payment_codes` | `customer_id` | — | — | tidak | ya | Ya | — |
| 6 | `payment_reports` | `customer_id` | `customer_name` (dari SO / hidup untuk titipan) | potret | tidak (per `order_id`) | ya | Ya | — |
| 7 | `customer_balances` | `customer_id` | — | turunan | unik (`customer_id`,`entity_id`) | ya | Ya → bentrok unik (TA) | merge tidak memanggil `refresh` → saldo target basi |
| 8 | `customer_credit_profiles` | `customer_id` | — | aturan | unik pasangan | ya | Ya → bentrok (TA) | pindah PT: profil di PT lama tertinggal, PT baru bawaan |
| 9 | `credit_profile_requests` | `customer_id` | `customer_name` | potret | (`customer_id`,`entity_id`,`status`,`decided_at`) + **unik terbuka** (`indexes.py:1081-1085`) | ya | Ya → **bentrok bila kedua pelanggan punya pengajuan `diajukan` di PT sama** (baru) | — |
| 10 | `credit_overrides` | `customer_id` | `customer_name` | potret | tidak | ya | Ya | — |
| 11 | `credit_gate_rejections` | `customer_id` | — | potret | tidak (per PT/status) | ya | Ya | — |
| 12 | `collection_followups` | `customer_id` | `customer_name` | potret | tidak (kartu 360 membaca per `customer_id`, `customer_service.py:283`) | ya | Ya | — |
| 13 | `penalties` | `customer_id` | `customer_name` = potret rencana ← potret SO (`penalty_service.py:347`) | potret berantai | tidak | ya | Ya | nota denda hari ini membawa nama saat pesanan; dicari per nama (`penalty_service.py:774`) |
| 14 | `store_credit_ledger` | `customer_id` | `customer_name` | potret | tidak | ya | Ya | daftar saldo memakai `$last customer_name` (`store_credit_service.py:87`) |
| 15 | `store_credit_redemptions` | `customer_id` | `customer_name` | potret | tidak | ya | Ya | — |
| 16 | `credit_notes` | `customer_id` | `customer_name` (dari SO) | potret | tidak | ya | Ya | — |
| 17 | `sales_returns` | `customer_id` | `customer_name` | potret | `customer_id` | ya | Ya | — |
| 18 | `tax_invoices` | `customer_id` | `customer_name` (potret **SO**), `customer_npwp` (hidup **saat terbit**), `customer_address` (`tax_invoice_service.py:218-221`, `851`) | campuran | `customer_id` | ya | Ya | nama dari waktu pesanan, NPWP dari waktu terbit — dua waktu berbeda di satu faktur |
| 19 | `invoices` | `customer_id` | `customer_name` | potret | tidak | — | Ya | hanya data seed lama (`seed_realistic.py`); tidak ada penulis di aplikasi |
| 20 | `price_approvals` | `customer_id` | `customer_name` | potret | tidak | ya | Ya | — |
| 21 | `customer_prices` | `customer_id` | `customer_name` | potret | tidak | ya | Ya (cek bentrok harga aktif, `merge:55-62`) | dibuat hanya bila `customer.entity_id == PT` (`customer_price_service.py:185-193`) → **pindah PT = harga langganan hilang diam-diam** |
| 22 | `customer_grade_rules` | `customer_id` | `customer_name` | potret | **tidak; satu per pelanggan tanpa indeks unik** (`sales_p04_service.py:229-235`) | **tidak** | Ya → **dua aturan untuk target**, `get_rule` = `find_one` acak (baru) | — |
| 23 | `customer_feedbacks` | `customer_id` | `customer_name`, `sales_name` (dari SO, `customer_feedback_service.py:70`) | potret | tidak | ya | Ya | — |
| 24 | `special_orders` | `customer_id` | `customer_name`, `customer_email`, `customer_phone`, `shipping_address` (`routers/special_orders.py:274-280`) | potret | `customer_id` | ya | Ya | `created_by` = **email** (`routers/special_orders.py:310`) |
| 25 | `design_requests` | `customer_id`, **`exclusive_customer_id`** | `customer_name`, `exclusive_customer_name` | potret | tidak | ya | Ya / **Tidak** (`exclusive_*`) | — |
| 26 | `design_gallery` | **`owner_customer_id`**, **`ownership_allow_customer_ids[]`**, **`ownership_history[].customer_id`** | `owner_customer_name` | potret | tidak (hanya skrip uat, `scripts/uat24_f3_data.py:82`) | global | **Tidak** | desain milik pelanggan sumber tetap milik sumber |
| 27 | `products` | **`exclusive_customer_id`**, **`exclusive_allow_customer_ids[]`** (`special_order_link.py:29-32`, `design_ownership_service.py:70`) | `exclusive_customer_name`; segmen SKU `variant_attrs.customer`/`variant_options.customer`/`customer_code` (teks, **bukan** id pelanggan) | potret | tidak | global | **Tidak** | **sesudah merge, target ditolak membeli produk eksklusifnya sendiri** (`special_order_phase2.py:905-920`) |
| 28 | `color_library` | **`exclusive_customer_id`**, **`use_requests[].target_customer_id`** (`color_lock_service.py:89`) | `exclusive_customer_name`, `target_customer_name` | potret | tidak | global | **Tidak** | warna eksklusif tertinggal di sumber |
| 29 | `md_samples` | `customer_id`, `exclusive_customer_id` | `customer_name` | potret | tidak | ya | Ya / **Tidak** | — |
| 30 | `md_specs` | `customer_id`, `exclusive_customer_id` | — | potret | tidak | ya | Ya / **Tidak** | — |
| 31 | `purchase_orders` | **`exclusive_customer_id`** (`special_order_fulfillment.py:517-519`); sales: `sales_user_id`, `sales_name` | `exclusive_customer_name` | potret | tidak | ya | **Tidak** | — |
| 32 | `makloon_orders` | **`purpose.customer_id`** (jenis `pelanggan`) atau **`purpose.store_name`** teks bebas (jenis `toko`) (`makloon_order_service.py:239-250`) | `purpose.customer_name` | potret | tidak | ya | **Tidak** | pelanggan tidak dicek PT-nya; "toko" di sini = teks bebas, bukan pelanggan |
| 33 | `makloon_shipments` | `purpose.*` (salinan, `makloon_order_service.py:300`) | idem | potret | tidak | ya | **Tidak** | — |
| 34 | `inventory_rolls` | `earmarked_for.id`; **`returned_from_customer_ids[]`** (`return_identity_service.py:109-119`) | — | potret | parsial `earmarked_for.id` (`indexes.py:739`) | `owner_entity_id` | Ya / **Tidak** | aturan "jangan kirim ulang ke pelanggan asal" (`return_identity_service.py:24`) lolos untuk target |
| 35 | `inspections` | `customer_id` | `customer_name` | potret | tidak | ya | Ya | dicari per nama (`inspection_service.py:1845`) |
| 36 | `wms_tasks` | — | `customer_name` | potret (nama saja) | — | ya | — | — |
| 37 | `warehouse_transfers` | — | **`sales_order_customer`** (nama, `routers/transfers.py:300`, `cutting_service.py:165`) | potret (nama saja) | — | ya | — | — |
| 38 | `logistics_deliveries` | `customer_id` (pesanan pertama); **`orders[].customer_id`** | `customer_name` = **gabungan "A; B"** bila multi-pesanan (`logistics_service.py:230-231`); `orders[].customer_name` | potret | tidak | ya | Ya / **Tidak** (`orders[]`) | — |
| 39 | `hr_visits` | `customer_id` (**tidak dicek ada**; id asing tetap disimpan) | `customer_name` teks bebas atau `"(tanpa customer)"`; sales = **`employee_id`** (`routers/hr_tracking.py:204-216`) | potret | **tidak ada indeks sama sekali** | PT **karyawan**, bukan pelanggan | Ya | yatim sejak lahir bila id salah |
| 40 | `crm_leads` | `customer_id` (`None` sampai won); sales = `owner_id`, `owner_name` | — | potret | tidak | ya | Ya | `None` vs `""` bercampur (`crm_omnichannel_service.py:94`, `160`) |
| 41 | `crm_interactions` | `customer_id` (`None` bila kosong; id tak dikenal tetap disimpan) | `customer_name` (`""` bila tak ketemu) | potret | tidak | PT aktif pelaku | Ya | — |
| 42 | `finance_cases` | `customer_id` | — | — | tidak | ya | Ya | — |
| 43 | `payment_variance_decisions` | `customer_id` | `customer_name` | potret | tidak | ya | Ya | dicari per nama (`payment_variance_service.py:1456`) |
| 44 | `bank_statement_lines` | `customer_id`; **`holding_allocated[].customer_id`**, **`pay_code_hits[].customer_id`** | `counterparty` (nama di mutasi) | potret | tidak | ya | Ya / **Tidak** (array) | — |
| 45 | `bank_match_rules` | `customer_id` (aturan belajar pengirim → pelanggan) | `counterparty` | aturan | tidak | ya | Ya | — |
| 46 | `cash_holdings` | `customer_id` | `customer_name` (dari kwitansi, `cash_holding_service.py:211`) | potret | tidak | ya | Ya | — |
| 47 | `cash_transactions` | — | `counterparty_name` / `customer_name` | nama saja | — | ya | — | — |
| 48 | `journal_entries` | **`lines[].party_type="pelanggan"` + `lines[].party_id`** (`gl_service.py:749`, `4260`) | — | potret | (`entity_id`,`lines.party_id`,`date`) | ya | **Tidak** | cek harian per pihak (`subledger_check_service.py:155`) membandingkan jurnal (id **sumber**) dengan saldo (id **target**) → selisih per pihak permanen |
| 49 | `subledger_checks` | `buku[].per_pihak[].party_id` | `nama` | turunan harian | (`entity_id`,`tanggal`) | ya | **Tidak** | — |
| 50 | `fact_sales_lines` | `customer_id` | `customer_name` (potret SO), `customer_city` (dari `shipping_city`), **`customer_segment` (hidup saat dibangun)** (`analytics_facts.py:126-129`) | turunan campuran | (`entity_id`,`customer_id`,`date_wib`) | ya | Ya (dan dibangun ulang dari SO) | satu baris memadukan nama potret dengan segmen hidup |
| 51 | `fact_shipment_sales` | `customer_id` | `customer_name` | turunan | tidak (per sales) | ya | Ya | — |
| 52 | `fact_collections` | `customer_id` | — | turunan | tidak | ya | Ya | — |
| 53 | `fact_ar_daily` | `customer_id`; `sales_id` = pemilik pelanggan **pada hari potret** (`analytics_snapshots.py:43-44`) | — | potret harian | (`date`,`entity_id`) | ya | Ya | satu-satunya jejak "sales pemilik per tanggal" yang ada, tetapi hanya untuk pelanggan berpiutang |
| 54 | `ai_action_proposals` | **`payload.reminders[].customer_id`** | `payload.reminders[].customer` (nama) | potret | — | ya | **Tidak** | — |

Rujukan dalam `customers` sendiri: `merged_into`, `merged_customers[].id`, `source_lead_id`, dan saldo titipan
(`deposit_balance`, `titipan_per_pt.{PT}`, `titipan_menunggu.{PT}.{kwitansi}`, `titipan_rev`,
`customer_deposit_service.py:56-58`).

Tujuh koleksi berujukan pelanggan **tidak tercatat di `ENTITY_REGISTRY.md`** (melanggar `02_STANDAR.md` §5 D9):
`crm_leads`, `crm_interactions`, `customer_feedbacks`, `customer_grade_rules`, `store_credit_redemptions`,
`fact_ar_daily`, `logistics_deliveries`. Entri `sales_orders` (`ENTITY_REGISTRY.md:2010-2098`) tidak menyebut
`sales_id`, `sales_team`, `created_by`, `customer_city`, `shipping_city`, `shipping_address`, `approved_at`,
`confirmed_at`, `delivered_at`. (`sales_attribution` hanya ada di bagian KM-T1, `:5386`.)

### 1.2 Merge: yang belum ada di temuan awal

| Masalah | Bukti | Akibat |
|---|---|---|
| **Titipan pelanggan tidak ikut dipindah** | target hanya diberi `addresses`, `contacts`, `merged_customers` (`merge:90-94`); titipan disimpan di dokumen pelanggan (`customer_deposit_service.py:56-58`) | uang titipan pelanggan sumber terdampar di pelanggan berstatus `merged`. Kwitansi asalnya sudah menunjuk target, tetapi target tidak bisa memakai titipan itu. Saldo per pihak di buku titipan terbelah |
| **Eksklusivitas produk, warna, dan desain tertinggal** | `products.exclusive_customer_id`, `color_library.exclusive_customer_id`, `design_gallery.owner_customer_id` tidak dipindah; pemeriksaan di `special_order_phase2.py:908-920` | pesanan target untuk produk eksklusifnya sendiri ditolak "EKSKLUSIF untuk pelanggan …", padahal sumber tidak bisa lagi memesan |
| **Baris jurnal per pihak tidak dipindah** | `journal_entries.lines[].party_id` | cek harian buku pembantu kuning permanen per pihak (`subledger_check_service.py:155` vs `:197-199`) |
| Id bersarang lain tertinggal | tabel §1.1: `sales_orders.payments[]`, `logistics_deliveries.orders[]`, `bank_statement_lines.*[]`, `inventory_rolls.returned_from_customer_ids`, `makloon_*.purpose`, `ai_action_proposals` | riwayat terbelah. Aturan "jangan kirim ulang ke pelanggan asal" tidak mengenali target |
| Bentrok selain dua yang sudah diketahui | `credit_profile_requests` unik terbuka per (pelanggan, PT); `customer_grade_rules` satu per pelanggan tanpa indeks unik | merge gagal di tengah, atau target punya dua aturan grade |
| Saldo tidak disegarkan | merge tidak memanggil `customer_balance_service.refresh` | kartu dan gerbang kredit target memakai angka lama sampai job harian |
| `merged_from_customer_id` tertimpa | `merge:80` `$set` | pada merge berantai A→B→C, asal A hilang |
| Pelanggan `merged` masih bisa dipilih | pihak jurnal manual hanya menolak `inactive` (`gl_service.py:822-824`, `894-895`); antrean "Pelanggan tanpa sales aktif" menyaring `$nin ["inactive","nonaktif"]` (`work_desk_service.py:423`) | jurnal baru bisa ditujukan ke pelanggan yang sudah digabung. Status `nonaktif` sendiri tidak pernah ada di `customers` |

### 1.3 Potret nama yang dipakai sebagai kunci (rawan saat ganti nama toko)

- **Gabung data per NAMA**: kartu tindakan "tagih" di Tanya KN memetakan pesanan ke pelanggan lewat
  `by_name[c["name"]]` ↔ `o["customer"]` (= `sales_orders.customer_name`), di `ai_actions.py:112-119`. Setelah toko
  ganti nama, pesanan lamanya tidak ketemu. Dua toko yang namanya sama saling tertukar.
- Pengelompokan dengan label acak: `reporting.py:196` (`$first customer_name`) dan `store_credit_service.py:87`
  (`$last`). Setelah ganti nama, label laporan bisa berupa nama lama atau nama baru.
- Pencarian per potret: daftar SO (`sales_orders_extra.py:191-192`), Jejak Dokumen (`doc_refs_service.py:903`),
  inspeksi, rencana bayar, denda, dan selisih bayar (lihat tabel). Mencari nama baru tidak menemukan dokumen lama.
  Perlu pencarian per `customer_id` dari pemilih pelanggan, bukan teks.
- Field yang dibaca tetapi tidak pernah ditulis: `sales_orders.customer_phone` (`pdf_resolvers.py:1022`),
  `sales_orders.assigned_sales_id` (`profitability_service.py:184`, `penanggung_tagih.py:103-104`), dan
  `generated_documents.customer_id` (`customer_service.py:271`). Ketiganya selalu kosong. Di basis dev: 0 dari 49 dan
  0 dari 445 SO punya `assigned_sales_id`.

---

## 2. Konsistensi penamaan

### 2.1 Satu konsep, banyak nama

| Konsep | Nama field yang dipakai | Catatan |
|---|---|---|
| Rujukan pelanggan | `customer_id` · `owner_customer_id` (design_gallery) · `exclusive_customer_id` (products, color_library, design_requests, md_*, purchase_orders) · `target_customer_id` (color_library.use_requests) · `purpose.customer_id` (makloon) · `earmarked_for.id` (roll) · `party_id`+`party_type:"pelanggan"` (jurnal) | **7 nama**. Merge hanya mengenal satu |
| Daftar pelanggan | `exclusive_allow_customer_ids` (products) ≡ `ownership_allow_customer_ids` (design_gallery) · `returned_from_customer_ids` · `customer_ids` (argumen) | dua nama untuk satu daftar "pembeli lama boleh repeat" |
| Potret nama pelanggan | `customer_name` · `exclusive_customer_name` · `owner_customer_name` · `target_customer_name` · `sales_order_customer` (transfer) · `customer` (kartu AI, baris AI) · `counterparty_name` (kas) · `cust_name` (baris profitabilitas) · `purpose.store_name` (makloon "toko", teks bebas) | `store_name`/"toko" di makloon berbeda arti dari "nama toko" yang diminta pemilik |
| Kota/alamat pelanggan di SO | `customer_city` (= `customer.city` lalu alamat) vs `shipping_city` (= alamat lalu `customer.city`), `routers/sales_orders.py:704-706` | urutan cadangannya terbalik; fakta memakai `shipping_city` dan menamainya `customer_city` |
| Segmen "customer" di SKU | `variant_attrs.customer`, `variant_options.customer`, `customer_code` (products) | teks/kode varian (contoh `"Tidak ada"`/`"XX"`), **bukan** id pelanggan, tetapi namanya sama |
| PIC toko | `pic_name`, `contacts[].name`, `addresses[].recipient_name`, `shipping_address.recipient_name` (SO) | (TA) — SJ mencetak `recipient_name` lebih dulu, nama toko hanya cadangan (`pdf_resolvers.py:303`) |

### 2.2 Rujukan sales: tiga ruang identitas dan tipe yang bercampur

| Ruang | Field | Koleksi |
|---|---|---|
| `users.id` | `sales_id` (SO, fact_*, sales_targets, sales_incentives, incentive_sheets, commission_carry_balances) · `assigned_sales_id` (customers) · `sales_team[].sales_id` (customers, SO) · `sales_attribution[].sales_id` (SO) · `owner_id` (crm_leads) · `holder_user_id` (cash_holdings) · `sales_user_id` (purchase_orders) · `requested_by_id` · `created_by_id` (crm, customer_prices) · **`created_by`** (hanya SO `routers/sales_orders.py:798`, ar_receipts `ar_receipt_service.py:958`, payment_reports `:293`) | — |
| `hr_employees.id` | `employee_id` (hr_visits, hr_field_tracks, penggajian) | kunjungan sales tidak bisa langsung digabung ke `customers.assigned_sales_id`; harus lewat `hr_employees.user_id` (pola di `incentive_payroll.py:118`) |
| Nama / email | `sales_name` (SO, PO, customer_feedbacks, incentive_*), `assigned_sales_name`, `sales_pic` (teks bebas), `sales_team[].name`, `owner_name`, `employee_name`; **`created_by` = nama** di `customers` (`routers/customers.py:186`), crm (`crm_omnichannel_service.py:96`), dan ±120 penulis lain; **email** di `special_orders` (`routers/special_orders.py:310`, `587`) | arti `created_by` berbeda per koleksi: id, nama, atau email |

Tipe yang bercampur:
- `sales_orders.sales_id = None` untuk pembuat bukan penerima komisi (`routers/sales_orders.py:798`): 323 dari 445 SO
  di `kn_test_trial`. Di koleksi lain kosong ditulis `""`. Kueri harus menulis `{$in:[null,""]}`.
- `crm_leads.customer_id`: `None` saat dibuat, `""` di prasyarat klaim. `crm_interactions.customer_id`: `None`.
  `hr_visits.customer_id`: `""`.
- Porsi tim memakai dua skala: `sales_team[].split_pct` 0–100 dan `sales_attribution[].split` / `fact_*.split` 0–1.
- `enrich_customer` membaca `sales_team[].user_id/user_name` yang tidak pernah ditulis (TA).

### 2.3 Rujukan PT

`entity_id` (hampir semua dokumen; di `customers` artinya "PT pemilik data") · `owner_entity_id` (roll, saldo stok,
`fact_stock_daily`, rfid_print_jobs) · `from_entity_id`/`to_entity_id` (antar-PT) · `buyer_entity_id` (interco) ·
`home_entity_id`/`allowed_entity_ids` (users) · `profile_entity_id` (keluaran kredit) · `group_entity_id` (suppliers) ·
kunci peta `titipan_per_pt.{PT}` dan `titipan_menunggu.{PT}` di dokumen pelanggan · nilai penjaga `"all"` di keluaran
laporan. Nama `entity_id` di `customers` (pemilik data) dan di dokumen (PT transaksi) sama, padahal artinya berbeda.
Ini akar masalah §5.

---

## 3. Identitas sales: potret atau ikut pemilik toko sekarang

| Area | Field sales | Potret saat dokumen dibuat? | Ikut `customers.assigned_sales_id` sekarang? | Berubah mundur bila toko dipindah sales? |
|---|---|---|---|---|
| Pesanan | `sales_team[]` (warisan tim pelanggan atau isian berizin, `sales_order_helpers.py:66-110`), `sales_id` (pembuat penerima komisi), `sales_name`, `sales_attribution[]` (`routers/sales_orders.py:798-816`) | ya | tidak | tidak, **kecuali** pesanan lama tanpa `sales_attribution` |
| "Pesanan Saya" (daftar/ringkasan) | `created_by` / `sales_id` / `sales_team.sales_id` (`sales_ownership.py` `owner_clause`) | ya | tidak | tidak. Sales baru tidak melihat pesanan lama toko di daftar, hanya di kartu 360 |
| Komisi KB-0 | `sales_attribution`; pesanan tanpa potret → tim → `sales_id` → pembuat → **pemilik pelanggan sekarang** (`komisi_kb0.py:345-360`, `analytics_facts.py:41-60`) | sebagian | ya, untuk pesanan lama | **ya**. Di `kn_test_trial` 445/445 SO tanpa potret, 275 tanpa tim dan tanpa `sales_id`. Tidak ada skrip isi-awal `sales_attribution` (hanya `commission_rule` yang punya `bootstrap.backfill_so_line_commission_rule`) |
| Komisi bulan beraturan lama (`VERSI_LAMA`) | tanpa tim → 1,0 bila pelanggannya **kini** milik sales (`komisi_kb0.py:338-343`) | tidak | ya | **ya**, bila bulan itu dihitung ulang |
| Fakta insentif (`fact_shipment_sales`, `fact_collections`) | `incentive_facts.attribution` (`incentive_facts.py:78-82`) | ya (potret) | untuk pesanan tanpa potret | ya, saat dibangun ulang (malam, 90 hari) |
| Capaian (KM-T2) | `insentif.pemilik_angka`: `sales_pesanan` (fakta) atau `pemilik_pelanggan` = **pemilik sekarang** (`incentive_achievement.py:317-328`, `config_catalog_insentif.py:37`) | tergantung pengaturan | ya bila `pemilik_pelanggan` | **ya** |
| Capaian: piutang & lewat tempo per sales | `aging_report` → `assigned_sales_id` sekarang (`incentive_achievement.py:467-478`) | tidak | ya | **ya** |
| Capaian & KPI: pelanggan baru | `customers.created_at` di periode × pemilik **sekarang** × PT pelanggan **sekarang** (`incentive_achievement.py:482-500`, `sales_force_service.py:160`) | tidak | ya | **ya**, dan **uang**: `bonus_new_customer × new_customers` (`sales_force_service.py:343`) |
| KPI sales: AR/overdue/kredit | pelanggan `assigned_sales_id` (`sales_force_service.py:105-158`) | tidak | ya | ya |
| Analitik Tanya KN (`fact_sales_lines`) | `ai.sales_attribution` = `team_split` (potret) atau `customer_owner` = **pemilik sekarang untuk SEMUA pesanan** (`analytics_facts.py:46-47`, `config_catalog_ai.py:15-17`) | tergantung pengaturan | ya bila `customer_owner` | **ya** |
| Profitabilitas per sales | kunci = `o.assigned_sales_id` (tidak pernah ada) → **pemilik sekarang**; label = `o.sales_name` (**potret**) (`profitability_service.py:180-184`) | label potret, kunci hidup | ya | **ya**. Baris pesanan lama pindah ke sales baru tetapi berlabel nama sales lama |
| Umur piutang / beranda per sales | `aging_report.assigned_sales_id` (`ar_aging_service.py:374-375`, `home_service.py:429-432`) | tidak | ya | ya (wajar untuk posisi hari ini) |
| Penanggung jawab tagih | PIC tim pesanan → `sales_id` → bila pemilik **nonaktif** atau kosong: pemilik pelanggan sekarang (`penanggung_tagih.py:23-29`, `63-70`) | ya | hanya cadangan | tidak, selama sales lama aktif. **Pindah sales tidak memindah tagihan lama** |
| Target | `sales_targets` (`entity_id`,`sales_id`,`period_type`,`period`) | — | — | tidak |
| Rencana insentif lama | `sales_incentives` satu per (`sales_id`,`period`) dengan PT = PT **rumah** sales (`routers/crm.py:595-616`) | — | — | tidak; sales di dua PT hanya punya satu rencana |
| Kunjungan | `hr_visits.employee_id`, PT = PT karyawan; tidak menyimpan pemilik toko saat kunjungan | ya (karyawan) | — | — (tetapi tidak bisa menjawab "kunjungan ke toko milik siapa") |
| Lead | `crm_leads.owner_id`; konversi ke pelanggan baru → `assigned_sales_id = owner_id`; ke pelanggan **lama** → pemilik tidak diubah (`crm_omnichannel_service.py:147-177`) | ya | — | lead pemilik A bisa "menang" ke toko milik B |
| Kepemilikan toko | `assigned_sales_id` (+3 salinan, TA). Diganti lewat reassign (`routers/crm.py:100-139`), impor (TA), PATCH `sales_team` | — | — | **tidak ada riwayat bertanggal**. Jejaknya hanya `audit_logs` `customer_reassigned` / `customer_updated` |

Kesimpulan §3: angka "per sales" saat ini memakai dua dasar sekaligus. Omzet dan komisi baru memakai potret.
Piutang, pelanggan baru, KPI kredit, profitabilitas, dan dua pengaturan opsional memakai pemilik sekarang. Akibatnya,
memindah sales **mengubah angka masa lalu**, termasuk uang (`bonus_new_customer`, `VERSI_LAMA`, pesanan tanpa potret).
"Laporan pergerakan per sales" tidak bisa dibuat tanpa riwayat kepemilikan bertanggal.

---

## 4. Aktivitas belanja: definisi "belanja terakhir"

### 4.1 Status & tanggal di `sales_orders`

- Status: `reserved`, `draft`, `waiting_approval`, `waiting_stock`, `approved`, `confirmed`, `partially_picked`,
  `picked`, `partially_shipped`, `shipped`, `dispatched` (warisan), `delivered`, `done`, `cancelled`, `expired`,
  `rejected` (`so_status.py:80-128`). Data uji juga punya `in_progress` (fixture C5).
- Tanggal: `created_at` (UTC ISO, selalu ada). `approved_at`/`confirmed_at`/`delivered_at` hanya ditulis lewat
  `so_transition` (`sales_order_helpers.py:278-280`, `320`), jadi tidak andal untuk data lama: di `kn_test_trial`
  hanya 99 dari 445 SO punya `confirmed_at`. Lainnya: `reservation_expires_at`, `pickup_date`, `delivery_date`
  (permintaan), `payments[].date`. **Tidak ada `order_date`.**
- Kejadian lain: surat jalan `shipments.created_at` per `order_id` (pengakuan pendapatan,
  `fact_shipment_sales.date_wib`), kwitansi, dan `customer_balances.last_payment_at` (sudah ada per pelanggan per PT).

### 4.2 Perhitungan "pesanan terakhir / terjual" yang sudah ada

| Tempat | Sumber | Status yang disaring | Sampel | PT | Tanggal |
|---|---|---|---|---|---|
| `reporting.top_customers` (`reporting.py:177-213`) | SO | `NOT_SOLD` = draft, reserved, waiting_approval, rejected, cancelled, expired (`:264`). `waiting_stock` ikut | **ikut** | PT pesanan | `$max created_at` (UTC, bukan tanggal WIB) |
| Tanya KN "pelanggan tidak aktif" (`ai_tools.py:142-155`) | `fact_sales_lines` | `is_live` (= di luar `DEAD_STATUSES`) | dikecualikan | fakta per PT pesanan, tetapi pelanggan per **PT pelanggan**. Status pelanggan **tidak disaring** (merged/inactive ikut) | `date_wib` |
| Kartu tindakan "follow-up" (`ai_actions.py:127-140`) | `fact_sales_lines` | `is_live` | dikecualikan | **tanpa** saringan PT fakta | `$max date_wib` |
| Risiko berhenti (`ai_forecast.py:96-121`) | `fact_sales_lines`, 12 bulan | `is_live` | dikecualikan | PT fakta | per SO |
| Kartu 360 / LTV (`customer_service.py:252-323`) | SO | `DEAD_ORDER_STATUSES` = cancelled, expired saja (`:249`). **Draft dan ditolak dihitung** | **ikut** | semua PT | — (tidak ada "terakhir") |
| Profitabilitas "dipesan" (`profitability_service.py:28`, `362`) | SO | **daftar masuk** confirmed, reserved, partially_shipped, shipped, done. **Tidak memuat** approved, picked, partially_picked, dispatched, delivered, waiting_stock | ikut | — | `created_at` |
| Daftar lain | `cashflow_forecast_service.DEAD_SO`, `design_ownership_service.LIVE_SO`, `export_registry_more._LIVE_SO`, `gate_evaluator.SO_DEAD`, `alert_ops_service.SO_CLOSED_STATUSES`, `config_impact_service.CLOSED_SO_STATUSES` | 7 versi lagi | — | — | — |

Ada **≥10 definisi** "pesanan hidup/terjual". Yang paling dekat satu sumber adalah `customer_service.DEAD_STATUSES`
(`:20`), yang dipakai piutang, saldo tersimpan, dan fakta. Tetapi berkas yang sama juga punya `DEAD_ORDER_STATUSES`
yang lebih longgar (`:249`).

### 4.3 Rekomendasi

1. **Definisi peristiwa "belanja"**: SO yang **hidup** (status di luar `DEAD_STATUSES` = cancelled, draft, expired,
   rejected), `order_type ≠ "sample"`, bukan pesanan pengganti retur (`replacement_for_return`), dan pelanggannya bukan
   `shared_walk_in`. **Tanggal = tanggal buku WIB dari `created_at`** (`book_date.tanggal_buku`).
   Alasannya:
   - ada untuk semua pesanan lama, sedangkan `confirmed_at` tidak;
   - sama dengan `fact_sales_lines.is_live` dan `customer_balance_service._semua_pasangan`;
   - itu yang dikendalikan sales;
   - reservasi yang kedaluwarsa otomatis gugur dari definisi ini.

   Tampilkan juga **"kirim terakhir"** (SJ terakhir pesanan hidup, lewat `shipments.order_id`) sebagai kolom kedua.
   SJ terakhir = pendapatan diakui = dasar omzet insentif bawaan.
2. **Tempat simpan**: `customer_balances` (sudah per (pelanggan, PT), turunan, punya sidik basi, dan sudah memuat
   `last_payment_at`). Tambah `last_order_at`, `last_order_id`, `last_order_number`, `last_shipped_at`. Nilai tingkat
   toko (pemilih pelanggan saat order) = maksimum antar-PT. Penyegaran wajib juga dipicu saat SO dibuat, dibatalkan,
   atau kedaluwarsa. Tambah invarian (D2): isi tersimpan = hitung ulang.
3. **Kueri penyegar per pasangan**: `sales_orders.find_one({customer_id, entity_id, status: {$nin: DEAD},
   order_type: {$ne: "sample"}, replacement_for_return: {$ne: true}}, sort: {created_at: -1})`.
   **Indeks**: `sales_orders (customer_id, entity_id, created_at desc)`. Indeks (`customer_id`,`created_at`) yang ada
   sudah cukup untuk per pelanggan, tetapi indeks berpasangan menghindari memindai pesanan PT lain.
   Untuk laporan "toko tanpa belanja per sales": `customer_balances (entity_id, last_order_at)` dan
   `customers (entity_id, assigned_sales_id, status)`. Toko yang **belum pernah** belanja tidak punya baris saldo, jadi
   laporan harus memasukkan pelanggan tanpa baris (patokan `created_at`).
4. **Satukan pembaca**: `top_customers`, kartu 360 (stats/LTV), Tanya KN pelanggan tidak aktif, kartu tindakan, dan
   profitabilitas "dipesan" memakai satu fungsi status hidup dan satu tanggal WIB. Tanya KN harus menyaring
   `status ∈ {active}` dan memakai PT yang sama untuk pelanggan dan fakta.
5. **STOP & ASK pemilik**: apakah jam "2 bulan tanpa belanja" dihitung **per toko lintas PT** atau **per (toko, PT)**?
   Bila per PT, memindah toko ke PT lain otomatis "mereset" jam, karena PT baru tidak punya riwayat.

---

## 5. Konsistensi PT (`customers.entity_id` vs PT dokumen)

### 5.1 Tempat yang menganggap PT pelanggan = PT dokumen (rusak bila toko pindah PT atau berbelanja di PT lain)

| Tempat | Bukti | Akibat bila toko pindah A → B |
|---|---|---|
| **Umur piutang** | `_load_scope` menyaring **pelanggan** per PT (`ar_aging_service.py:149-153`), lalu `_open_orders` mengambil **semua** pesanan pelanggan itu tanpa saring PT (`:175-187`) | piutang pesanan PT A pindah ke laporan PT B dan hilang dari PT A. Rekonsiliasi dengan akun piutang PT jadi selisih. Ikut rusak: Capaian piutang per sales, beranda piutang per sales (`home_service.py:424`), `fact_ar_daily` (`analytics_snapshots.py:37-44`), `customer_aging_detail` (`:513-515`, PT-A dapat 404) |
| Daftar tagih (Meja Admin Sales) | `cust_filter["entity_id"]` = PT pelanggan (`customer_service.py:420-424`) | pesanan PT A milik toko yang sudah di B tidak muncul di daftar tagih PT A (kecuali lewat klausa sales) |
| Akses kartu, rekening koran, penagihan | `_entity_allowed` membaca `customer.entity_id` (`customer_service.py:369-374`); dipakai rekening koran (`routers/credit_desk.py:91-93`) dan `can_collect_customer` (`:377-384`) | Finance atau sales yang hanya berhak di PT A kehilangan akses ke piutang PT A toko itu (403) |
| Status kredit di daftar & kartu pelanggan | `compute_customer_credit` tanpa PT: plafon = profil PT pemilik data, piutang = `get_many(None)` = **jumlah semua PT** (`customer_service.py:186-196`; `customer_balance_service.py:248-260`) | status "blokir/peringatan" salah untuk toko multi-PT. Sesudah pindah, plafon PT B (bawaan) dibanding piutang A+B |
| Harga langganan | `customer_price_service.py:185-193` | harga PT A tidak bisa diperbarui; PT B kosong. Pesanan di B kembali ke harga PT |
| Pelanggan baru (KPI, Capaian, bonus) | `customers.entity_id == PT` (`incentive_achievement.py:488`, `sales_force_service.py:105-107`) | pelanggan baru pindah PT di periode berjalan |
| Tanya KN | pelanggan per `customer.entity_id`, fakta/pesanan per PT dokumen (`ai_tools.py:62-68`, `145-150`) | "belum pernah pesan" untuk toko yang bulan lalu belanja di PT A; `_ar_orders` memuat pesanan semua PT |
| Merge dan konversi lead | wajib PT sama (`merge:51-52`; `crm_omnichannel_service.py:149-151`) | duplikat lintas PT tidak bisa digabung. `customer_group_id` tidak pernah dibaca (TA) |
| Pihak jurnal manual | boleh bila PT pemilik data = PT, **atau** punya baris `customer_balances` di PT itu (`gl_service.py:825-828`) | sudah benar (contoh pola yang patut diikuti) |
| Titipan lama | `sisa_lama` dibaca milik PT pemilik data; PATCH `entity_id` memindah ke buku PT lama (`customer_deposit_service.py:221-235`) | sudah ditangani, tetapi hanya di PATCH. Jalur ganti PT lain (rancangan baru) harus memakai pintu yang sama |
| Termin jatuh tempo pesanan lama | cadangan ke `customers.payment_profile.term_days` **hidup**, satu per pelanggan dan bukan per PT (`report_basis.py:92-116`) | mengubah profil bayar saat pindah sales/PT menggeser jatuh tempo dan denda pesanan lama tanpa potret termin |

### 5.2 Uang yang sudah dikunci per (pelanggan, PT), sudah benar

`customer_balances` (unik), `customer_credit_profiles` (unik), `credit_profile_requests` (unik terbuka),
`titipan_per_pt.{PT}` dan `titipan_menunggu.{PT}` (di dokumen pelanggan), `store_credit_ledger` (`entity_id` +
`customer_id`), `penalties`, `payment_plans`, `cash_holdings`, buku pembantu per pihak per PT
(`subledger_check_service.py:197-210`), dan rekening koran per PT (`party_statement_service.py:83-129`).
**Pola yang patut ditiru**: semua uang per (pelanggan, PT dokumen); `customers.entity_id` hanya pemilik data master.

---

## 6. Daftar masalah berprioritas

### Kritis
1. **Merge meninggalkan titipan pelanggan di pelanggan sumber** (`customer_merge_service.py:87-97`;
   `customer_deposit_service.py:56-58`). Arah perbaikan: merge memindah `titipan_per_pt`/`titipan_menunggu`/
   `deposit_balance` lewat `customer_deposit_service.ubah` di kedua sisi, lalu `refresh` saldo kedua pelanggan.
2. **Merge hanya memindah `customer_id` tingkat atas**. Eksklusivitas produk, warna, dan desain, baris jurnal
   `party_id`, serta ±10 id bersarang tertinggal (§1.2). Target bahkan ditolak membeli produk eksklusifnya
   (`special_order_phase2.py:908-920`). Arah perbaikan: daftar rujukan eksplisit (pola `master_cleanup_refs`) yang
   memuat semua nama field dan jalur array, dengan pratinjau yang menghitung semuanya.
3. **Umur piutang memilih pesanan lewat PT pelanggan, bukan PT pesanan** (`ar_aging_service.py:149-187`), begitu juga
   semua turunannya (Capaian piutang, beranda, `fact_ar_daily`, detail). Pindah PT memindah piutang lama ke PT lain di
   laporan. Arah perbaikan: saring pesanan per `entity_id` pesanan dan pelanggan per keberadaan pesanan/saldo di PT itu
   (pola `pihak_milik_pt`).
4. **Tidak ada riwayat kepemilikan toko bertanggal**, padahal ±10 hitungan membaca pemilik sekarang (§3). Memindah
   sales mengubah angka lampau, termasuk uang (`bonus_new_customer`, komisi `VERSI_LAMA`, pesanan tanpa
   `sales_attribution`). Arah perbaikan: koleksi/riwayat kepemilikan (dari–sampai, alasan, pelaku) yang ditulis satu
   pintu reassign/impor/PATCH, dan hitungan bertanggal membaca pemilik **pada tanggal peristiwa**.
5. **Pesanan lama tanpa potret `sales_attribution`, tanpa skrip isi-awal** (445/445 di `kn_test_trial`).
   Komisi KB-0 dan fakta jatuh ke pemilik pelanggan sekarang (`komisi_kb0.py:345-360`). Arah perbaikan: skrip
   `--cek/--terapkan` (H3) yang memotret atribusi pesanan lama **sebelum** pindah sales massal pertama.

### Penting
6. **≥10 definisi "pesanan hidup/terjual"** (§4.2). LTV kartu 360 menghitung draf/ditolak/sampel; `top_customers`
   menghitung sampel; profitabilitas kehilangan status approved/picked/delivered. Arah perbaikan: satu fungsi status
   hidup + satu tanggal WIB (`last_order_at` di `customer_balances`, §4.3), semua pembaca memakainya.
7. **Status kredit di daftar/kartu pelanggan membandingkan plafon satu PT dengan piutang semua PT**
   (`customer_service.py:186-196`). Arah perbaikan: tampilkan status per PT, atau beri tanda "gabungan PT" tanpa status
   blokir.
8. **Akses dan harga langganan terkunci ke `customers.entity_id`** (`customer_service.py:369-374`;
   `customer_price_service.py:185-193`). Pindah PT memutus akses piutang PT lama dan harga langganan. Arah perbaikan:
   izin baca per PT dokumen (punya pesanan/saldo di PT itu); harga langganan per (pelanggan, PT) tanpa syarat PT
   pemilik data.
9. **Gabung pesanan ke pelanggan lewat NAMA potret** (`ai_actions.py:112-119`), dan Tanya KN mencampur saringan PT
   pelanggan dengan PT fakta serta memuat pelanggan merged (`ai_tools.py:62-68`, `142-150`). Arah perbaikan: join per
   `customer_id`, saring `status: active`, satu sumber PT.
10. **Identitas sales di tiga ruang** (users.id / hr_employees.id / nama-email) **dan tipe bercampur** (`None` vs `""`,
    skala 0–100 vs 0–1, `created_by` = id/nama/email). Arah perbaikan: kunci sales selalu `users.id` dengan nama
    `*_user_id`/`sales_id`; `hr_visits` menyimpan juga `sales_user_id` dan pemilik toko saat kunjungan; kosong = `""`.
11. **"Pelanggan baru" = dibuat dalam periode × pemilik sekarang, tanpa syarat belanja**, dibayar lewat
    `bonus_new_customer` (`sales_force_service.py:160`, `343`; `customers.created_by` = nama). Toko fiktif atau
    tanpa belanja tetap memberi bonus. Arah perbaikan: simpan `created_by_id` + `first_order_at`; "pelanggan baru" =
    belanja pertama di periode (bersama verifikasi toko).
12. **Indeks rujukan pelanggan hilang di ±20 koleksi** (denda, nota kredit, saldo kredit, janji bayar, persetujuan
    harga, harga langganan, laporan bayar, kunjungan, CRM, desain), dan SJ biasa tanpa `customer_id`. Arah perbaikan:
    indeks (`customer_id`, `entity_id`, tanggal) untuk yang dibaca kartu pelanggan; "kirim terakhir" lewat
    `shipments.order_id`.
13. **Bentrok merge lain**: `credit_profile_requests` unik terbuka dan `customer_grade_rules` satu per pelanggan tanpa
    indeks unik (`sales_p04_service.py:229-235`); pelanggan merged masih bisa dipilih sebagai pihak jurnal
    (`gl_service.py:822-824`). Arah perbaikan: aturan gabung per koleksi (pilih, gabung, atau tolak) di pratinjau;
    tolak `merged` di semua pemilih.
14. **Jatuh tempo pesanan lama membaca `payment_profile` hidup** (`report_basis.py:92-116`). Arah perbaikan: isi-awal
    `payment_term_days` pada pesanan lama (H3) sebelum profil bayar boleh diubah saat pindah sales/PT.
15. **Registri basi**: 7 koleksi berujukan pelanggan tidak tercatat, dan entri `sales_orders` tanpa field sales/
    alamat/cap waktu (§1.1). Arah perbaikan: perbarui `ENTITY_REGISTRY.md` dalam unit rancangan toko (D9).

### Kecil
16. Field dibaca tapi tak pernah ditulis: `sales_orders.customer_phone`, `sales_orders.assigned_sales_id`,
    `generated_documents.customer_id`. Arah perbaikan: hapus pembacanya, atau tulis potretnya.
17. Profitabilitas per sales berkunci pemilik sekarang tetapi berlabel `sales_name` potret
    (`profitability_service.py:180-184`). Arah perbaikan: pakai `sales_attribution` untuk kunci dan label.
18. `customer_city` vs `shipping_city` dengan urutan cadangan terbalik; fakta menamai `shipping_city` sebagai
    `customer_city`. Arah perbaikan: satu field kota kirim.
19. `logistics_deliveries.customer_name` berisi gabungan "A; B", sementara `customer_id` = pesanan pertama. Arah
    perbaikan: pakai `orders[]` saja.
20. `merged_from_customer_id` tertimpa pada merge berantai. Arah perbaikan: `$addToSet` riwayat asal.
21. `shipping_address_id` bisa yatim (PATCH `addresses` utuh; dedupe merge per teks). Arah perbaikan: alamat
    nonaktif, bukan dihapus.
22. Nama "customer"/"toko" dipakai untuk hal lain: segmen SKU `variant_attrs.customer`/`customer_code`; makloon
    `purpose.kind="toko"` + `store_name` teks bebas. Arah perbaikan: ganti label/kunci sebelum istilah "nama toko"
    masuk master pelanggan (glosarium KN_32).
23. `top_customers.last_order_date` = UTC ISO, bukan tanggal WIB; label `$first customer_name` acak. Arah perbaikan:
    tanggal WIB + nama pelanggan hidup.
24. Antrean "Pelanggan tanpa sales aktif" memuat merged, menyaring status `nonaktif` yang tidak pernah ada, dan
    memotong di 200 (`work_desk_service.py:423-431`, D4). Arah perbaikan: saring `status: active` + halaman.
25. `sales_incentives` satu per (sales, periode) dengan PT = PT rumah sales (`routers/crm.py:595-616`). Arah perbaikan:
    per (PT, sales, periode) seperti `sales_targets`, atau pensiunkan bila sudah digantikan lembar insentif.
26. `hr_visits` menyimpan `"(tanpa customer)"` sebagai data dan menerima `customer_id` tak dikenal; prefiks di
    registri `visit_` vs `vis_`. Arah perbaikan: validasi id, simpan kosong, rapikan registri.
