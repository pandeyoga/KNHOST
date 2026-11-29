# G1-C Visibilitas & meja cepat — Rencana Rinci

> **For agentic workers:** kerjakan tugas demi tugas, TDD (uji merah di kode lama → implementasi → hijau). Commit per tugas
> dengan awalan `[G1-c-visibilitas-meja] Tn …`. Tanpa subagen, tanpa push.

**Goal:** Menutup sepuluh kebocoran dan cacat meja yang sedang berjalan memakai izin yang SUDAH ADA
(`od_pricing.view_cost`, `costing.view`, izin modul dokumen, izin aksi `order.*`/`internal_request.convert`/`document.print`)
dan satu pintu kepemilikan `sales_ownership`. Tidak membangun mekanisme penyamaran baru (redaktor nominal umum = G3-C).

**Architecture:** Server menyaring di titik pembentuk data (subjudul baris meja, respons stok, respons dasbor, jalur cetak
PDF/WA), layar hanya menukar aksi baris menurut izin (`deskRowActions`, pola Meja gelombang 2) dan berhenti menulis
"Rp 0" untuk nilai kosong / total yang tidak sebanding. Satu kata kunci: sumber kebenaran per hal tetap satu
(`strip_cost_fields`/`COST_SAFE_ROLES`, `has_permission`, `sales_ownership.owner_clause`).

**Basis:** `e404d13`. **Wilayah:** `desk_*`/`work_desk_service`/`role_desk_service`, `routers/work_desks.py`,
`features/desks`, `features/sales_admin`, `features/sales/mobile/MobileSalesAdminDesk.jsx`, jalur cetak/WA
(`routers/pdf.py`, `services/delivery_service.py`, `services/pdf_service.py`), `stock_analytics_service`, dasbor,
daftar pesanan/retur. `pdf_resolvers.py` dan `stock_figures.py` TIDAK disentuh (jalur E dan D).

## Spec (sumber)

`docs/audit/permintaan-pemilik-2026-11-29/12_gap_meja_izin_visibilitas.md` (CC-01/02/03, NM-03, IZ-03, IZ-08),
`07_visibilitas_nominal.md` §3.1 (G1–G4), `13_sales_bi_dokumen_todo.md` §2.2–2.3 (N2-a), `00_RINGKASAN_GAP.md` §(b)/(e).
Keputusan: M2 (pesanan & komisi mengikuti keadaan saat pesanan dibuat).

## Global Constraints

- Wewenang hanya dari izin (`02_STANDAR.md` §3, Z2): tidak ada `role ==`/`role_in` baru untuk memutuskan boleh/tidak.
  Satu-satunya pemakai himpunan peran adalah `COST_SAFE_ROLES` yang SUDAH ada (diisi ulang dari izin `costing.view`).
- Tidak ada angka bisnis baru → tidak ada kunci pengaturan baru. Tidak ada izin baru.
- Uji hemat: `backend/tests_mem` berkas terkait; jest terarah. Penjaga UI untuk berkas yang disentuh.
- Impor statis `RoleDesk` → `roleDeskActions` dikunci `mejaG3SapuanPagar.test.js` dan `TERGATED_DI_KODE`
  (`scripts/audit_sales_roles_ux.py`): TIDAK menambah impor ke `roleDeskActions.js`/`RoleDesk.jsx`. Perubahan layar ada di
  `deskRowActions.js` (sudah mengimpor `can`), `DeskQueueCard.jsx`, `MobileSalesAdminDesk.jsx`, `StockAnalyticsView.jsx`.

## Review Focus

1. Tidak ada angka biaya (kontrak/HPP/nilai stok) di respons untuk peran tanpa izinnya — periksa semua kunci, bukan hanya yang disebut audit.
2. Cetak/WA: peran tanpa izin modul dokumen ditolak SEBELUM render; WA memakai `hidden` yang sama dengan cetak.
3. `sales_queues` memakai `owner_clause` (id saja); tidak ada pencocokan nama tersisa di `role_desk_service`.
4. Total antrean: `None` berarti "tanpa total" dan tidak jatuh ke "Rp 0" di layar mana pun.

## Cek ulang di HEAD (`e404d13`)

| Butir | Status di HEAD | Bukti |
|---|---|---|
| 12-CC-01 | berlaku | `work_desk_service.py:425` menulis `cost_price`; `COST_FIELDS` tak memuatnya; middleware OD hanya `/api/special-orders` & `/api/sales-orders` |
| 07-G1 | berlaku | `routers/inventory.py:161` hanya `product.view`; `stock_analytics_service.py:306-404` memuat `value*` |
| 07-G2 | berlaku | `routers/dashboard.py` `orders = [safe_doc(o) …]` tanpa `strip_cost_fields` |
| 07-G3 | berlaku | `routers/pdf.py:render_document` hanya `document.print` |
| 07-G4 | berlaku | `services/delivery_service.py:95` `render_document` tanpa `hidden`; router hanya `document_delivery.send` |
| 12-NM-03 | berlaku | `sampel_saya` `value_kind="count"` tetapi `value=grand_total` |
| 12-IZ-03 | berlaku, dengan koreksi | dialog Periksa memanggil `review-release` (`order.confirm`) + pratinjau (`order.view`); dialog Pemenuhan memanggil `fulfillment-plan` (`order.confirm` + `internal_request.convert`); `release` = `order.confirm`; cetak = `document.print`. Rute `/verify` (`order.verify` + pintu `so_verify`) tidak dipanggil dialog |
| 12-CC-02/03 | berlaku | `harga_khusus` menjumlah harga satuan; `retur_acc` menjumlah retur jual+beli; ubin HP "Nilai antrean"; `Number(row.value)\|\|0` |
| 12-IZ-08 | berlaku | `created_by == name`, `driver_name == name` |
| N2-a | berlaku | `sales_queues` memakai `$or` sendiri (id/email/nama); `sort` dibuang (`_sort`) di daftar pesanan & retur; retur tanpa `mine` |

## Peta dampak

| Fitur lain yang membaca/menulis data yang sama | Ikut berubah / diuji |
|---|---|
| Subjudul baris Meja Admin Sales → pencarian kartu (`DeskQueueCard` mencari `subtitle`), pop-up `DeskRowDetail`, HP | Subjudul tanpa biaya untuk non-pemegang; uji pencarian tidak bisa menemukan angka biaya (isi tidak ada) |
| `StockAnalyticsView` (layar Analitik Stok), kartu ringkasan nilai & kolom nilai | Layar membaca `summary.value_hidden` → sembunyikan kartu/kolom nilai, bukan menulis Rp 0 |
| Dasbor (`/api/dashboard`): HP Sales, POS, beranda | `orders[]` disaring biaya; field lain (`products`) sudah disaring; uji bahwa admin tetap menerima |
| Pusat Dokumen/Cetak, Template Designer, OrderPrintModal, lembar cetak per layar | Peran tanpa izin modul mendapat 403 berbahasa manusia; uji peran bawaan yang memang mencetak (warehouse: SJ/picking; sales_admin: SO/faktur) tetap lolos |
| Kirim WA manual (Pusat Dokumen) vs aturan auto-kirim WA (`dispatch_event`) | Hanya jalur manual (ada pelaku) diberi cek izin + penyamaran; auto-kirim tak punya pelaku → tidak berubah (dicatat di laporan) |
| Antrean ber-`value_kind=count` di semua meja (Meja Saya, MD, Gudang, Sample) | `_queue` tidak lagi membawa nilai uang untuk `count`; konsumen yang menjumlah (ubin HP) dibuang |
| `harga_khusus`, `retur_acc` (Meja Saya manajer/admin) + `deskQueueOrder`/`MobileRoleSummary` yang membaca `total_value` | `total_value=None` = tanpa total; `compareFilledQueues` memakai `num(null)=0` (aman); layar tidak menulis total |
| Daftar pesanan, ringkasan, retur, laporan (`sales_ownership`) | `sort` & `mine` ditambah di daftar pesanan/retur tanpa mengubah urutan bawaan; status-counts retur memakai `mine` yang sama |
| Meja Saya sales: pesanan tim (cakupan `tim`), co-sales | `owner_clause` memuat `sales_team.sales_id` + id tim; pencocokan email/nama dihapus |
| Meja Saya pengemudi (`kiriman`) | Hanya `driver_id`/penugasan pengiriman by id |
| Jalur sejajar E (`pdf_resolvers.py`) & D (`stock_figures.py`) | Tidak disentuh |

## File map

- `backend/services/work_desk_service.py` — `_row` (nilai boleh `None`), `_queue` (count tanpa uang; `total=False`), subjudul OD, `sales_admin_desk`.
- `backend/services/role_desk_service.py` — `sales_queues`, `driver_queues`, `manager_queues` (tanpa total harga satuan/retur campur).
- `backend/services/stock_analytics_service.py` — `redact_values`; `backend/routers/inventory.py`.
- `backend/routers/dashboard.py`; `backend/routers/pdf.py`; `backend/services/pdf_service.py` (pembantu izin modul);
  `backend/services/delivery_service.py`; `backend/routers/deliveries.py`.
- `backend/pagination.py` (`parse_sort`); `backend/routers/sales_orders_extra.py`; `backend/routers/sales_returns.py`.
- `frontend/src/features/sales_admin/deskRowActions.js`, `DeskQueueCard.jsx`; `features/sales/mobile/MobileSalesAdminDesk.jsx`;
  `features/inventory/StockAnalyticsView.jsx`.
- Uji: `backend/tests_mem/test_G1C_*.py`, `frontend/src/features/__tests__/mejaG1C*.test.js`.

---

### Task 1: 12-CC-01 — biaya kontrak OD hanya untuk pemegang `od_pricing.view_cost`

**Files:** `backend/services/work_desk_service.py`; Test: `backend/tests_mem/test_G1C_T1_biaya_od_meja.py`.
**Interfaces:** `sales_admin_desk(actor, scope, ids)` — `actor` dipakai; `has_permission(actor, "od_pricing", "view_cost")`.

- [ ] Tulis uji: OD berstatus kunci-harga dengan `pricing_preview.cost_price=48000`; peran kustom tanpa acuan berizin
  `order.confirm` (tanpa `view_cost`) → subjudul baris `od_kunci_harga` tidak memuat "48.000"/"kontrak"; admin → memuat.
- [ ] Jalankan: merah (subjudul memuat kontrak).
- [ ] Implementasi: hitung `boleh_biaya` sekali di `sales_admin_desk`; subjudul kontrak hanya bila `boleh_biaya`, selain itu
  `"{n} item · harga per item di rincian OD"`.
- [ ] Hijau; commit `[G1-c-visibilitas-meja] T1 …`.

### Task 2: 07-G1 — nilai persediaan hanya untuk pemegang izin harga pokok

**Files:** `backend/services/stock_analytics_service.py`, `backend/routers/inventory.py`, `frontend/src/features/inventory/StockAnalyticsView.jsx`;
Test: `backend/tests_mem/test_G1C_T2_nilai_stok.py`.
**Interfaces:** `redact_values(result) -> result` (hapus `value`, `value_base`, `value_landed`, `total_*_value`, `dead_value`,
`by_class[].value`, `aging_buckets[].value`; set `summary.value_hidden=True`). Router: peran ∉ `COST_SAFE_ROLES` → `redact_values`.

- [ ] Uji: roll bernilai di gudang; `sales` (product.view, tanpa costing.view) → tidak ada kunci nilai di mana pun di JSON,
  `value_hidden` true, kolom klasifikasi/qty tetap ada; `admin` → nilai ada; peran kustom diberi `costing.view` → nilai ada.
- [ ] Merah → implementasi → hijau; layar: kartu & kolom nilai disembunyikan bila `value_hidden`; jest tipis.
- [ ] Commit.

### Task 3: 07-G2 — `orders[]` dasbor disaring biaya

**Files:** `backend/routers/dashboard.py`; Test: `backend/tests_mem/test_G1C_T3_dasbor_pesanan.py`.
- [ ] Uji: SO dengan baris `unit_cost`, `margin_pct`, `special_order_price` + `cost_price`; `sales` → tak ada kunci biaya di
  `orders[].items[]`; admin → ada.
- [ ] Implementasi: `strip_cost_fields(orders, role)` + `redact_so` (OD) bila tanpa `od_pricing.view_cost`.
- [ ] Commit.

### Task 4: 07-G3 + 07-G4 — izin modul dokumen + penyamaran pada cetak dan WA

**Files:** `backend/services/pdf_service.py` (pembantu `assert_may_print`), `backend/routers/pdf.py`, `backend/services/delivery_service.py`,
`backend/routers/deliveries.py`; Test: `backend/tests_mem/test_G1C_T4_cetak_wa.py`.
**Interfaces:** `await pdfsvc.assert_may_print(user, doc_type)` → 403 bila `has_permission(user, DOC_REGISTRY[doc_type]["module"], "view")` salah;
`send_whatsapp(..., user=None)` → bila `user`: `assert_may_print` + `hidden_for_user(user)` diteruskan ke `render_document`.
- [ ] Uji: `warehouse` mencetak `vendor_bill` → 403 (modul `vendor_bill.view` tak dipegang) sedangkan `delivery_note` lolos;
  WA manual oleh peran tanpa izin modul → 403 sebelum render; WA oleh peran ber-`hidden` memanggil `render_document` dengan `hidden`
  yang sama (periksa lewat spy); aturan auto-kirim tak berubah.
- [ ] Implementasi; commit.

### Task 5: 12-NM-03 + 12-CC-02/03 (server) — antrean tanpa uang bila bukan uang; total hanya bila sebanding

**Files:** `backend/services/work_desk_service.py`, `backend/services/role_desk_service.py`; Test: `backend/tests_mem/test_G1C_T5_antrean_nilai.py`.
**Interfaces:** `_row(value=None)` → `value: None`; `_queue(..., total=True)`; `total=False` → `total_value: None`; `value_kind="count"` → tiap baris `value=0.0`, `total_value=0.0`.
- [ ] Uji: `sampel_saya` baris `value == 0` walau `grand_total` ≠ 0; `harga_khusus`.`total_value is None`; `retur_acc`.`total_value is None`;
  `so_acc` tetap menjumlah.
- [ ] Implementasi; commit.

### Task 6: 12-IZ-08 + N2-a (server) — satu pintu kepemilikan, `sort`, `mine` retur

**Files:** `backend/services/role_desk_service.py`, `backend/pagination.py`, `backend/routers/sales_orders_extra.py`,
`backend/routers/sales_returns.py`; Test: `backend/tests_mem/test_G1C_T6_kepemilikan_meja.py`.
**Interfaces:** `parse_sort(raw, allowed, default=("created_at", -1)) -> (field, dir)` ("-field" = menurun; di luar daftar putih → bawaan);
`_own_returns(q, user, mine=None)`; `GET /sales-returns?mine=true`.
- [ ] Uji: dua sales bernama sama — Meja Saya hanya milik id-nya; co-sales (`sales_team`) melihat pesanan bersama; pesanan lama
  dengan `sales_id` lama tidak ikut PIC baru (pelanggan pindah); sopir bernama sama tidak melihat kiriman rekan; `?sort=number` mengurutkan
  daftar pesanan dan retur; `mine=true` pada retur untuk peran bercakupan semua.
- [ ] Implementasi; commit.

### Task 7: 12-IZ-03 (layar) — aksi baris Meja Admin Sales menurut izin

**Files:** `frontend/src/features/sales_admin/deskRowActions.js`; Test: `frontend/src/features/__tests__/mejaG1CAksiIzin.test.js`.
- [ ] Uji: tanpa izin → `verify`/`fulfill`/`release`/`print` ditukar `open` (navigasi lama); dengan izin → tetap.
  `verify` butuh `order.confirm` + `order.view` + `order.verify`; `fulfill` butuh `order.confirm` + `internal_request.convert`;
  `release` butuh `order.confirm`; `print` butuh `document.print` + `order.view` + `wms.view` (pop-up cetak memuat surat pengambilan/daftar kemasan/surat jalan = modul `wms`, faktur = `order`; sejalan dengan Task 4).
- [ ] Implementasi; commit.

### Task 8: 12-CC-02/03 (layar) — total tanpa Rp 0, ubin HP dobel dibuang

**Files:** `frontend/src/features/sales_admin/DeskQueueCard.jsx`, `frontend/src/features/sales/mobile/MobileSalesAdminDesk.jsx`;
Test: `frontend/src/features/__tests__/mejaG1CNilaiKosong.test.js` (+ perbarui `mejaHp.test.js` bila mengunci ubin).
- [ ] Uji: `total_value: null` → kepala kartu tanpa total; baris `value: null` → tanpa teks "Rp"; HP tanpa ubin "Nilai antrean" (dua ubin).
- [ ] Implementasi; commit.

### Task 9: Dokumen & penutup

- [ ] Perbarui `docs/reviews/TRACKER.md`? — TIDAK (butir ini dari audit 29 Nov, bukan paket review; dicatat di laporan jalur).
- [ ] Catatan di laporan jalur; jalankan uji terarah + penjaga UI; commit.
