# Kartu pelanggan & pemasok — Bagian 1 (E1–E4): kartu penuh, Pesanan & Surat Jalan berbarang, riwayat berhalaman — Rencana Kerja

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Kartu pelanggan dan pemasok dibuka lebar penuh. Kartu pelanggan langsung menampilkan Pesanan dan Surat Jalan
beserta barangnya. Semua daftar kartu memuat riwayat lama (**Semua | Terbuka**, bawaan Semua) dan berhalaman di server.
Rekening koran bawaan 12 bulan. Kartu pemasok: barang di baris PO/tagihan/retur, faktur di bawah kontrabon, daftar
Penerimaan (GRN).

**Architecture:** Pendekatan B rancangan — pintu baca per daftar `GET /customers|suppliers/{id}/card/{daftar}` yang
memanggil layanan sumber (`02` D1). Izin daftar ada di satu tabel per modul; izin bagian tetap di `services/party_card.py`
(K-18). "Terbuka" = satu fungsi per daftar; amplop `pagination.envelope` + `get_page_params` (bawaan 10). Layar memakai
bagian bersama `cardListParts.jsx` (di atas `usePagedList` dan `PreviewLines`). Barang di baris menjorok di bawah dokumen
(`<td colSpan>`), sehingga muat di pop-up (±1.370 px) dan halaman CRM (±686 px).

**Tech Stack:** React 18 + Tailwind, axios, Jest + RTL; FastAPI + Motor, pytest `backend/tests_mem` (mongomock 4.3.0: `$facet` ok).

**Spec:** `docs/superpowers/specs/2026-11-29-kartu-pihak-design.md` Bagian 1 (§6–§8, §10, §11, §13 butir 2–9); pemilik "E:
ya semua" (29 Nov). Fakta: `docs/audit/permintaan-pemilik-2026-11-29/01_kartu_piutang_hutang.md`, dicek di HEAD `8dd6557`
(sesudahnya hanya commit dokumen s.d. `8ced36c`). Tambalan RK1 dari `…/08_gap_rencana_vs_prinsip.md` §7 sudah dimasukkan.

**Putusan atas celah rancangan** (diulang di laporan §4):
1. **Modul per pihak:** `services/party_card_lists.py` (pelanggan) dan `services/supplier_card_lists.py` — worktree sejajar.
2. **Denda & Kasus lewat pintu kartu** (`card/penalties`, `card/cases`): sumbernya tidak berhalaman.
3. **Pembayaran & Biaya Masuk pemasok jadi daftar kartu**, agar `/360` melepas `bills` (`to_list(None)`), `payments`,
   `contra_bons`, `landed_costs`. Larik dasar `supplier_360` (200) tetap: Riwayat harga, Dokumen, `SupplierDetailPanel.jsx`.
4. **Tagihan & Jadwal "Semua"** = lunas + bersisa; pesanan batal/draf memang tak punya baris tagihan.
5. **Harga SJ** per (pesanan, `product_id`); lebih dari satu harga → `price: null`, `price_note: "beberapa harga"`.
6. **Kelompok SJ:** kunci (PT, `shipment_no` → `batch_id` → `id`); tanggal terawal; status dokumen terbaru.
7. **Lencana** = `DocPill`; label baru di `utils/docStatus.js`.
8. **"Sejak awal"** = `from=2000-01-01` (teknis); tanggal diubah manual → "Tanggal pilihan".
9. **GRN:** pagar daftar GRN (`resolve_work_scope` + `location_scope.narrow`) + PT kartu; barang = `target.product_name`;
   indeks tambahan `goods_receipts (partner_id, created_at)`.
10. **> 20 barang:** server 20 + `items_more`; "+n barang lagi" membuka pratinjau (SJ: Jejak).
11. **Nominal pesanan (gap 08 RK1-1, K-18):** `paid`/`outstanding` baris Pesanan hanya dengan `payment_plan.view`; total dan
    harga barang tetap `order.view` (sama dengan daftar SO).

| Daftar | "Terbuka" (`state=open`); `state=all` = semua status termasuk batal & draf |
|---|---|
| Pesanan | `status ∉ DEAD_STATUSES` ∧ (`payment_status ≠ paid` ∨ `status ∉ {shipped, dispatched, delivered, done}`); sample tidak pernah |
| SJ · Tagihan & Jadwal | pesanan induk terbuka · `status=open` endpoint yang ada (`customer_balances.py:42`) |
| Denda · Kasus | `status ∈ {issued, adjusted}` · `∈ finance_case_service.OPEN_STATUSES` |
| Tagihan pemasok | `status ∈ PAYABLE_BILL_STATUSES` ∧ `payment_status ≠ paid` (= `open_payables`) |
| Kontrabon · PO | `∉ {paid, cancelled, draft}` · `∉ supplier_service._PO_CLOSED ∪ {draft}` |
| Retur beli · GRN | `pending_approval` ∨ (`approved` ∧ `supplier_status ∉ SUPPLIER_TERMINAL ∪ {""}`) · `∈ {review, counting, reconcile, closing}` |
| Pembayaran · Biaya masuk · Kwitansi | tanpa saringan (riwayat berhalaman); dropdown tidak tampil |

## Global Constraints

- **Bahasa:** UI, komentar, dan commit dalam Bahasa Indonesia; line ending LF.
- **Pop-up:** hanya `DetailModal` / `FormModal` / `ConfirmModal`, tanpa modal baru; rincian lewat `DocLink` + Jejak.
- **Izin:** wewenang dari izin, bukan nama peran. Setiap alamat yang dipanggil layar dipagari `can(...)` yang sama dengan
  pemeriksaan server (alamat ditulis di komentar); daftar tanpa izin tidak dimuat.
- **Huruf:** hanya `text-fs-12/13/14/16/20`; baris barang 12, nomor & nilai 13/600, label kolom 12/600.
- **Berkas BARU:** nol `text-[Npx]`, nol hex mentah, nol `<button>` bergaya sendiri, nol `|| x.id` sebagai label.
- **Berkas lama yang disentuh:** ratchet `python scripts/guardrails/verify_ui_standard.py` tidak naik.
- **Data & kueri:** baca saja, tanpa migrasi; indeks baru hanya lewat `backend/indexes.py::INDEX_SPECS`; tanpa N+1, jumlah
  kueri tetap, tidak ada daftar dipotong diam-diam (`02` D4).
- **Uji hemat** (`03_LINGKUNGAN_UJI.md` §6): uji terarah per tugas; suite penuh dan gate sekali di Tugas 7.
- **Larangan:** jangan sentuh `deploy/`, `.env`, `memory/GATE_RECEIPT.*`, `frontend/yarn.lock`, `docs/reviews/*/`; jangan
  commit `.superpowers/` atau `node_modules`; jangan push; `git status` sebelum mulai dan sebelum commit.

## Review Focus

1. **Barang sama, harga beda dalam satu pesanan.** Harga SJ = `null` + "beberapa harga", tidak ditebak. Uji: Tugas 1
   `test_KP1_U9_harga_ganda_tidak_ditebak`.
2. **Kunci kelompok SJ.** `SJ-0001` di dua PT (Semua PT) → dua baris berlabel PT. SJ lama tanpa `shipment_no` → baris
   sendiri. Uji: Tugas 1 `test_KP1_U10_kunci_kelompok_sj`.
3. **Hitung buta GRN bocor lewat kartu.** Tanpa `goods_receipt.review`: tidak ada `declared`, `read`, atau bacaan SJ; hanya
   `counted`. Uji: Tugas 2 `test_KP1_U24_grn_hitung_buta`.
4. **Ganti saringan/cari di halaman > 1; halaman di luar jangkauan.** Layar kembali ke halaman 1; `page=99` → `items: []`,
   `total` benar; `state` asing → 422. Uji: Tugas 3 `ganti Tampilkan/cari di halaman 3 → halaman 1`; Tugas 1
   `test_KP1_U12_halaman_di_luar_jangkauan`.
5. **`sessionStorage` tidak tersedia** (jendela privat, situs diblokir). Bawaan tetap Semua, tanpa galat. Uji: Tugas 3
   `sessionStorage melempar → bawaan Semua`.

## Urutan & kesejajaran

- **Gelombang A (sejajar):** Tugas 1 ∥ 2 ∥ 3. Tugas 1 dan 2 hanya menambah blok berbeda di `party_card.py`, `server.py`,
  `indexes.py`, `test_MNT3_kartu_pintu.py`; pengendali menyatukan saat gabung.
- **Gelombang B (sejajar, sesudah A):** Tugas 4 ∥ 5 ∥ 6. Hanya Tugas 4 menyunting `Customer360Panel.jsx`; Tugas 5 dan 6
  menambah kunci berbeda di `docStatus.js`; tabel izin U15 hanya disunting Tugas 7.
- **Tugas 7:** pohon akhir. Tidak ada jalur uang (rancangan §9) — cukup tinjauan cabang di akhir.

---

### Task 1: Server — daftar kartu pelanggan (Pesanan, Surat Jalan, Denda, Kasus) + bagian `pesanan_sj` + indeks SJ

**Files:**
- Create: `backend/services/party_card_lists.py`, `backend/routers/customer_card_lists.py`
- Modify: `backend/server.py` (pola `from routers import … as _x  # noqa: E402`), `backend/services/party_card.py`
  (`CUSTOMER_SECTIONS`), `backend/indexes.py` (`INDEX_SPECS["shipments"]` + `[("order_id", A), ("created_at", D)]`)
- Test: Create `backend/tests_mem/test_KP1_kartu_pelanggan.py`; Modify `backend/tests_mem/test_MNT3_kartu_pintu.py` (U8b)

**Interfaces (Produces, dipakai Tugas 4–5):**
- **Bagian baru:** `CUSTOMER_SECTIONS` + `("pesanan_sj", (("order","view"), ("wms","view")))` sesudah `ringkasan`.
- **Rute:** `GET /api/customers/{customer_id}/card/{daftar}?state&page&page_size&q&entity_id` —
  `state = Query("all", pattern="^(all|open)$")`, `get_page_params(request, default_size=10)`. Urutan periksa: izin 403 →
  pelanggan 404 → `can_access_customer` 403 "Pelanggan ini di luar cakupan Anda." → daftar asing 404.

| `CUSTOMER_LISTS` | Izin (salah satu) | Cakupan |
|---|---|---|
| `orders` | `order.view` | `resolve_list_scope("sales_orders", …, entity_id)` + `sales_ownership.apply_scope(q, actor, None)` + `order_type ≠ sample` |
| `shipments` | `order.view`, `wms.view` | id pesanan dari kueri `orders` yang sama |
| `penalties` · `cases` | `penalty.view` · `finance_case.view` | `scope_value(ctx, entity_id or None)` · `resolve_scope_ids(ctx, entity_id)` |

- **`orders`** — jawaban + `{amount_visible}`; baris `{id, number, entity_id, created_at, sales_name, status, payment_status,
  grand_total, paid, outstanding, is_open, items, items_more}` (nilai dari `customer_service._order_grand_total`/`_order_paid`;
  `paid`/`outstanding` = `null` tanpa `payment_plan.view`, putusan 11); `items` ≤ 20
  `{product_id, product_name, sku, quantity, unit, price, discount_percent, discount_amount, subtotal, shipped_qty}`,
  `shipped_qty` dari satu agregasi `shipments` per halaman; `strip_cost_fields`; `q` lewat `build_search` (`number`,
  `items.sku`, `items.product_name`).
- **`shipments`** — jawaban + `{price_visible, amount_visible}`; baris `{key, entity_id, shipment_no, date, order_id,
  order_number, warehouse_name, status, shipment_ids, billed_amount, items[{product_id, product_name, sku, qty, unit,
  qty_rolls, price, price_note}], items_more}`.
  - Kueri: (1) `sales_orders.find` id + PT (saringan Terbuka di sini); (2) satu `shipments.aggregate` (`$match order_id
    $in` + `q` → `$group` → `$facet`); (3) bila `order.view` ∨ `payment_plan.view`: satu `sales_orders.find` pesanan
    halaman; (4) bila `payment_plan.view`: satu `billing_schedule_service.lines_for_orders`.
  - `billed_amount` = Σ baris `kind=="shipment"` yang `shipment_ids`-nya beririsan (cadangan `source_id == shipment_no`).
    `price` hanya `order.view`, `billed_amount` hanya `payment_plan.view`, selain itu `null`.
- **`penalties` / `cases`** — baris sumber (`safe_doc` / `finance_case_service._enrich`), urut `created_at −1`.

- [ ] **Step 1: Tulis uji gagal** `test_KP1_kartu_pelanggan.py` (fixture `klien`, `kepala_admin`, `akun`, `sesi`,
  `peran_tanpa_acuan`, `peran_manajer_kosong`; nama `test_KP1_…`):
  - `U1_semua_vs_terbuka` (lunas+terkirim, bersisa, lunas `partially_shipped`, batal, draf, sample → Semua 5, Terbuka 2);
    `U2_halaman_dan_barang` (12 SO → halaman 2 berisi 2, `total` 12; 25 barang → 20 + 5; `shipped_qty` = Σ dua SJ).
  - `U3_sales_hanya_miliknya` (sales lain 403); `U4_pt_sesi`; `U5_sj_per_nomor` (dua dokumen → satu baris dua barang).
  - `U6_jumlah_kueri_tetap`: pembungkus `find`/`aggregate`/`count_documents` di kelas koleksi tiruan mencatat `self.name`;
    1 vs 200 pesanan → hitungan sama dan ≤ 4, `lines_for_orders` ≤ 1; 5.000 id → 200.
  - `U7_izin_sj`: `order.view` → harga ada, nilai null; `wms.view` → keduanya null; tanpa keduanya → 403; Tanpa Acuan
    `{customer:[view], wms:[view]}` → 200; Manajer Kosong → 403. `U7b_izin_pesanan`: `order.view` saja → `paid`/`outstanding`
    null, `grand_total` & harga ada; + `payment_plan.view` → terisi. `U8_bagian`: `sections_allowed[1]=="pesanan_sj"`.
  - `U11_denda_kasus_terbuka` (`issued`/`adjusted` vs `paid`/`waived`/`draft`; kasus terbuka vs selesai);
    `U9_harga_ganda_tidak_ditebak` (RF1); `U10_kunci_kelompok_sj` (RF2); `U12_halaman_di_luar_jangkauan` (RF4);
    `U13_indeks_shipments_order_id`.
- [ ] **Step 2:** `cd backend && python -m pytest tests_mem/test_KP1_kartu_pelanggan.py -n 0 -q` → FAIL.
- [ ] **Step 3:** implementasi `terbuka_pesanan|denda|kasus`, pembangun, router tipis, indeks, bagian, harapan U8b.
- [ ] **Step 4:** uji tugas + `test_MNT3_kartu_pintu.py`, `test_CRT2_jadwal_saldo.py`, `test_CRT5_meja_kredit.py` → PASS.
- [ ] **Step 5: Commit** `feat(kartu): daftar kartu pelanggan berhalaman — pesanan & surat jalan berbarang, denda, kasus`.

### Task 2: Server — daftar kartu pemasok berhalaman + Penerimaan (GRN) + `/360` tanpa larik penuh

**Files:**
- Create: `backend/services/supplier_card_lists.py`, `backend/routers/supplier_card_lists.py`
- Modify: `backend/server.py`, `backend/services/party_card.py` (`SUPPLIER_SECTIONS`, `supplier_card`), `backend/indexes.py`
  (`INDEX_SPECS["goods_receipts"]` + `[("partner_id", A), ("created_at", D)]`)
- Test: Create `backend/tests_mem/test_KP1_kartu_pemasok.py`; Modify `test_MNT3_kartu_pintu.py` U12/U13

**Interfaces (Produces, dipakai Tugas 6):**
- **Bagian baru:** `SUPPLIER_SECTIONS` + `("penerimaan", (("goods_receipt","view"), ("purchase_order","view")))` sebelum
  `lainnya`.
- **Rute:** `GET /api/suppliers/{supplier_id}/card/{daftar}?state&page&page_size&q` — izin → pemasok 404 →
  `assert_entity_access(sup, "suppliers", ctx)`; PT = `resolve_scope_ids(ctx, None)`.

| `SUPPLIER_LISTS` | Izin (salah satu) | Baris |
|---|---|---|
| `tagihan` | `vendor_bill.view` | dokumen + `financials` (`bill_financials`) + `items` ≤ 20 + `items_more` |
| `kontrabon` | `contra_bon.view` | `contra_bon_service.decorate(cb)`; `bills[]` `{bill_id, bill_number, bill_date, applied_amount}` |
| `pembayaran` | `vendor_bill.view` | satu `vendor_bills.aggregate` (`$unwind payments`, buang `voided`, `paid_at −1`, `$facet`) → bentuk `_payment_rows` |
| `po` · `retur` | `purchase_order.view` · `purchase_return.view` | dokumen + `items` ≤ 20 + `items_more` |
| `biaya_masuk` | `landed_cost.view` | voucher dengan `po_ids ∈` id PO pemasok + `voucher_financials` |
| `penerimaan` | `goods_receipt.view`, `purchase_order.view` | `{id, number, entity_id, created_at, status, dn_number, warehouse_name, po_numbers, lines[{product_name, sku, qty, unit, rolls}], lines_more}` |

- **`penerimaan`** — saringan `resolve_work_scope("goods_receipts", {"partner_id": sid}, ctx, None)` →
  `location_scope.narrow(…, await warehouse_ids_for(actor))` → `entity_id ∈ scope_ids`; barang dari `target.*` +
  `counted.qty|rolls` (tanpa `target` → "Barang belum dicocokkan"); `declared`/`read`/`converted`/`recon` tidak dikirim.
- **`supplier_card`** — buang `bills`, `payments`, `contra_bons`, `landed_costs`; tambah `counts: {tagihan, kontrabon,
  pembayaran, retur}` (`None` tanpa izin); `payables` tetap.

- [ ] **Step 1: Tulis uji gagal** `test_KP1_kartu_pemasok.py` (nama `test_KP1_…`):
  - `U20_tagihan`: posted bersisa / paid / cancelled / draft → 4 vs 1; `outstanding` benar; 25 barang → 20 + 5.
  - `U21_kontrabon_po_retur_terbuka` (tabel putusan); `U22_pembayaran` (12 pembayaran, 1 `voided` → `total` 11, terbaru dulu).
  - `U23_penerimaan_pagar_lokasi` (`wms.location_scope_enforced` nyala; akun kategori `gudang` berpagar tak melihat GRN
    gudang lain, akun keuangan melihat keduanya; ringkasan = `counted`); `U24_grn_hitung_buta`.
  - `U25_izin` (Tanpa Acuan `{supplier:[view], goods_receipt:[view]}` → `penerimaan` 200, `tagihan` 403; Manajer Kosong
    403; `xyz` 404); `U26_360` (tanpa empat larik; `counts.tagihan==2`; `payables.outstanding` = Σ sisa tagihan fixture;
    admin memuat `penerimaan`); `U27_pt_sesi`.
- [ ] **Step 2:** `cd backend && python -m pytest tests_mem/test_KP1_kartu_pemasok.py -n 0 -q` → FAIL.
- [ ] **Step 3:** implementasi `terbuka_tagihan|kontrabon|po|retur|grn`, pembangun, router, `supplier_card`, indeks; U12/U13
  membaca `card/tagihan|pembayaran`. Catat di laporan (gap 08 IZ-12): pagar lokasi hanya berlaku untuk kategori
  `location_scope.SCOPED_CATEGORY` (`gudang`), jadi peran keuangan tidak dipagari; perilaku kartu ikut berubah saat W1.
- [ ] **Step 4:** uji tugas + `test_MNT3_kartu_pintu.py`, `test_A3_nota_debit_kontrabon.py`,
  `test_review_s5_izin_kontrabon.py` → PASS.
- [ ] **Step 5: Commit** `feat(kartu): daftar kartu pemasok berhalaman + Penerimaan (GRN); /360 hanya kepala & hitungan`.

### Task 3: Layar dasar — wadah penuh, saringan Tampilkan, daftar berhalaman, baris barang sebaris

**Files:**
- Create: `frontend/src/features/finance/cards/cardListParts.jsx`
- Modify: `frontend/src/features/finance/cards/partyCards.jsx` (`PartyCardDrawer` `size="full"`);
  `frontend/src/features/documents/preview/previewParts.jsx` (`PreviewLines` + `dense`).
- Test: `frontend/src/features/__tests__/kartuPihak1Dasar.test.js`

**Interfaces (Produces, untuk Tugas 4–6):**
- `PreviewLines({ …, dense=false })` — `dense` → `text-fs-12`, sel rapat.
- `TAMPIL_OPSI = [{value:"all",label:"Semua"},{value:"open",label:"Terbuka"}]`; `TampilSelect({ value, onChange, testId })`
  = `KNSelect` "Tampilkan"; `useTampilKartu(kunci) → [tampil, setTampil]` — `sessionStorage` `kn_kartu_tampil:<kunci>`,
  bawaan `"all"`, baca/tulis dalam `try/catch`.
- `useCardList(endpoint, { tampilKey=null, stateParam="state", params={}, enabled=true }) → { …usePagedList, raw, tampil,
  setTampil, q, setQ }` — membungkus `hooks/usePagedList.js` (10 per halaman); `params[stateParam]=tampil` hanya bila
  `tampilKey`; ganti `tampil`/`q`/`params` → halaman 1; `raw` = badan jawaban (tambahkan di `usePagedList` sesempit mungkin);
  `hasMore` = `has_more` bila ada, selain itu `page*10 < total` (jadwal tagihan tidak mengirim `has_more`).
- `CardListBar({ testId, label, total, q, onQ, tampil, onTampil })` = `SearchBox` + `TampilSelect` (bila `onTampil`) +
  "N <label>"; `CardListFoot({ list, testId, label })` = `PaginationBar`.
- `CardItemLines({ columns, rows, more=0, onMore, testId })` = `PreviewLines dense` + `link-button` "+{more} barang lagi";
  `ItemRow({ colSpan, testId, children })` = `<tr><td colSpan className="pl-6 …">`.

- [ ] **Step 1: Tulis uji gagal:** `PartyCardDrawer: DetailModal size full (max-w-[1400px])`; `useTampilKartu: bawaan
  Semua, tersimpan per kunci`; `sessionStorage melempar → bawaan Semua` (RF5); `useCardList mengirim state, page,
  page_size=10, q`; `ganti Tampilkan/cari di halaman 3 → halaman 1` (RF4); `CardItemLines: more 5 → "+5 barang lagi"
  memanggil onMore`; `PreviewLines tanpa dense tetap text-fs-13`.
- [ ] **Step 2:** `cd frontend && CI=true npx craco test --watchAll=false --maxWorkers=1 src/features/__tests__/kartuPihak1Dasar.test.js` → FAIL.
- [ ] **Step 3:** implementasi sesuai Interfaces.
- [ ] **Step 4:** uji tugas + `mejaG2DocPreview*.test.js`, `mnt3SatuForm.test.js` → PASS. `verify_ui_standard.py`: berkas
  baru nol, lama tidak naik. `verify_detail_modal.py` hijau.
- [ ] **Step 5: Commit** `feat(kartu): wadah kartu lebar penuh + bagian daftar bersama (Tampilkan, halaman, baris barang)`.

### Task 4: Kartu pelanggan — bagian "Pesanan & Surat Jalan"

**Files:**
- Create: `frontend/src/features/crm/CustomerOrdersShipments.jsx`
- Modify: `frontend/src/features/crm/Customer360Panel.jsx` — `CARD_SECTIONS` diawali `pesanan_sj` "Pesanan & Surat Jalan";
  `HIST_TABS` tanpa `orders` (`02` D8); bawaan `hist="documents"`.
- Test: `frontend/src/features/__tests__/kartuPihak1PesananSj.test.js`

**Interfaces:**
- **Consumes:** Tugas 1 `card/orders`, `card/shipments`; bagian Tugas 3.
- **`CustomerOrdersShipments({ customer, currentUser, selectedEntity })`** — `entity_id` = PT aktif (tanpa param bila
  Semua PT); pagar `canOrders = can(perms,"order","view")` → `card/orders`, `canShip = canOrders || can(perms,"wms","view")`
  → `card/shipments`.
- **Kolom** persis rancangan §6 E2. Pesanan (`customer-card-orders`, `tampilKey "pesanan"`): Nomor = `DocLink sales_order` +
  Jejak, Status = `DocPill`, kolom Sisa hanya bila `raw.amount_visible`, barang di `ItemRow`
  `customer-card-order-items-<id>`. SJ (`customer-card-shipments`,
  `tampilKey "sj"`): Nomor = teks + Jejak `shipment`, Pesanan = `DocLink`, label PT di Semua PT; Nilai tagihan hanya bila
  `raw.amount_visible`, Harga pesanan hanya bila `raw.price_visible`.
- **Kosong:** "Belum ada pesanan." / "Belum ada surat jalan."; Terbuka: "Tidak ada … terbuka.".

- [ ] **Step 1: Tulis uji gagal:** `Pesanan & Surat Jalan pertama dan aktif saat kartu dibuka`; `barang tampil tanpa klik;
  "+5 barang lagi" membuka pratinjau`; `Terbuka → state=open; halaman berikutnya → page=2`; `hanya wms.view: tanpa GET
  /card/orders; SJ tanpa Harga pesanan & Nilai tagihan`; `order.view tanpa payment_plan.view: tanpa Sisa & Nilai tagihan`;
  `Riwayat Lain tanpa chip Pesanan`; `tabel dokumen ≤ 7 kolom, barang di td[colspan]` (halaman 686 px tanpa gulir
  mendatar); `galat satu blok tidak mengosongkan blok lain`.
- [ ] **Step 2:** `cd frontend && CI=true npx craco test --watchAll=false --maxWorkers=1 src/features/__tests__/kartuPihak1PesananSj.test.js` → FAIL.
- [ ] **Step 3:** implementasi sesuai Interfaces.
- [ ] **Step 4:** uji tugas + `mnt3SatuForm`, `crt5MejaKredit`, `mejaG2PerbaikanAkhir`, `detailBackSatuBaris` → PASS. Ratchet
  `Customer360Panel.jsx` tidak naik.
- [ ] **Step 5: Commit** `feat(kartu): kartu pelanggan — Pesanan & Surat Jalan berbarang langsung tampil, riwayat berhalaman`.

### Task 5: Kartu pelanggan — riwayat Tagihan & Jadwal, Denda, Kasus + Rekening koran 12 bulan

**Files:**
- Create: `frontend/src/features/crm/statementRange.js`
- Modify: `frontend/src/features/crm/CustomerBillingTab.jsx`, `frontend/src/features/crm/CustomerCardSections.jsx`
  (`CustomerCasesSection`), `frontend/src/features/crm/CustomerStatementTab.jsx`, `frontend/src/utils/docStatus.js`
  (label denda yang belum ada)
- Test: `frontend/src/features/__tests__/kartuPihak1Riwayat.test.js`

**Interfaces:**
- **Consumes:** Tugas 1 `card/penalties`, `card/cases`; endpoint jadwal tagihan yang ada (`status`, `page`, `page_size`);
  bagian Tugas 3.
- **Jadwal tagihan** — `useCardList("/customers/{id}/billing-schedule", {tampilKey:"tagihan", stateParam:"status",
  params:{entity_id}})`; judul "{total} tagihan · sisa {totals.outstanding}"; kosong "Tidak ada tagihan terbuka." /
  "Belum ada tagihan."; `testId` lama tetap.
- **Denda** — `card/penalties` (`tampilKey:"denda"`) → `PenaltyPanel rows`, aksi panel → `refresh`. **Kasus** —
  `card/cases` (`tampilKey:"kasus"`). Pagar tetap `can(penalty,view)` / `can(finance_case,view)`.
- **`rentangRekening(kunci, hariIni) → {from, to}`** — kunci `bulan_ini|3_bulan|12_bulan|tahun_ini|sejak_awal`; `to` = hari
  ini; `from` = tanggal 1 bulan ini / 2 bulan lalu / 11 bulan lalu, 1 Januari, `2000-01-01`.
- **`CustomerStatementTab`** — `KNSelect` "Rentang" (`customer-statement-range`) bawaan `12_bulan`, pilih → muat; tanggal
  diubah manual → `custom` "Tanggal pilihan" + "Tampilkan"; PDF memakai `from`/`to` yang sama.

- [ ] **Step 1: Tulis uji gagal:** `rentangRekening 2026-11-29 → 2026-11-01 · 2026-09-01 · 2025-12-01 · 2026-01-01 ·
  2000-01-01; 3 bulan dari 2026-03-31 → 2026-01-01`; `rekening koran memuat bawaan from=2025-12-01` (`todayWib` ditiru);
  `pilih rentang memuat ulang; ubah tanggal → Tanggal pilihan`; `jadwal tagihan bawaan status=all page_size=10; Terbuka →
  status=open; halaman berikutnya`; `denda & kasus lewat /card/penalties|cases dengan state + halaman`; `penalty.view tanpa
  finance_case.view → tanpa GET /card/cases`.
- [ ] **Step 2:** `cd frontend && CI=true npx craco test --watchAll=false --maxWorkers=1 src/features/__tests__/kartuPihak1Riwayat.test.js` → FAIL.
- [ ] **Step 3:** implementasi sesuai Interfaces.
- [ ] **Step 4:** uji tugas + `mejaG2KeuanganPiutang`, `latihS5PerPihak`, `crt5MejaKredit`, `mnt3SatuForm` → PASS. Ratchet
  ketiga berkas lama tidak naik.
- [ ] **Step 5: Commit** `feat(kartu): riwayat tagihan, denda, kasus (Semua | Terbuka, berhalaman); rekening koran bawaan 12 bulan`.

### Task 6: Kartu pemasok — barang di baris, faktur kontrabon, Penerimaan, daftar berhalaman

**Files:**
- Create: `frontend/src/features/purchasing/SupplierCardLists.jsx`
- Modify: `frontend/src/features/purchasing/Supplier360Panel.jsx`; `frontend/src/utils/docStatus.js` (label GRN
  `review|counting|reconcile|closing|closed` yang belum ada).
- Test: Create `frontend/src/features/__tests__/kartuPihak1Pemasok.test.js`; Modify `latihS5PerPihak.test.js` (kontrabon
  "Dijadwalkan bayar"), `mejaG2KeuanganHutangKas.test.js` (pop-up 5 kolom → tabel sebaris 5 kolom), `mnt3SatuForm.test.js`
  (tiruan `/360` pemasok + `card/*`; tabel U15 tidak disentuh)

**Interfaces:**
- **Consumes:** tujuh daftar `card/*` Tugas 2 + `/360.counts`; bagian Tugas 3.
- **`SupplierCardLists.jsx`** mengekspor `SupplierBills`, `SupplierContraBons`, `SupplierPayments`, `SupplierPos`,
  `SupplierLanded`, `SupplierReturns`, `SupplierReceipts`. Kolom kepala seperti tabel sekarang; kolom barang = kolom
  `RecordDetailModal` lama; nomor = `DocLink` jenisnya; kontrabon: di bawah baris faktur (`DocLink vendor_bill`) ·
  `bill_date` · `applied_amount`; Penerimaan: kolom persis rancangan §6 E4; Pembayaran & Biaya Masuk tanpa Tampilkan;
  `PayBtn` sebagai prop.
- **`Supplier360Panel`** — `SECTIONS` + `penerimaan` "Penerimaan" sebelum Lainnya; chip dari `data.counts`; pagar PO
  `can(purchase_order,view)`, Biaya Masuk `can(landed_cost,view)`, Penerimaan `can(goods_receipt,view) ||
  can(purchase_order,view)`; `openPO/openBill/openReturn` dihapus (`RecordDetailModal` hanya untuk Dokumen); bayar sukses →
  `refresh` daftar + `load()`.

- [ ] **Step 1: Tulis uji gagal:** `tagihan: barang di bawah baris tanpa klik (5 kolom); nomor membuka pratinjau`;
  `kontrabon: faktur yang dipegang tampil`; `PO & retur berbarang; biaya masuk berhalaman tanpa Tampilkan`; `Penerimaan:
  enam kolom + barang`; `Terbuka → state=open; halaman 2 → page=2`; `chip memakai counts`; `Bayar dari baris → daftar
  dimuat ulang`; `tanpa goods_receipt.view & purchase_order.view → Penerimaan tak tampil, tanpa GET /card/penerimaan`.
- [ ] **Step 2:** `cd frontend && CI=true npx craco test --watchAll=false --maxWorkers=1 src/features/__tests__/kartuPihak1Pemasok.test.js` → FAIL.
- [ ] **Step 3:** implementasi. Tiga uji lama disunting; yang tetap diuji: lima kolom barang dan tombol Bayar kontrabon
  berstatus dijadwalkan.
- [ ] **Step 4:** uji tugas + tiga uji lama + `detailBackSatuBaris` → PASS. Ratchet `Supplier360Panel.jsx` tidak naik.
- [ ] **Step 5: Commit** `feat(kartu): kartu pemasok — barang di baris PO/tagihan/retur, faktur kontrabon, Penerimaan, daftar berhalaman`.

### Task 7: Uji penuh, gate, sapuan peran, tangkapan, laporan

**Files:**
- Modify: `scripts/audit_sales_roles_ux.py` (`TERGATED_DI_KODE`, hanya pasangan yang dilaporkan sapuan);
  `frontend/src/features/__tests__/mnt3SatuForm.test.js` (cermin U15: `C_SEC` + `pesanan_sj`, `S_SEC` + `penerimaan`,
  `GET_IZIN` + `/customers/*/card/*` dan `/suppliers/*/card/*` sesuai tabel Tugas 1–2, `LABEL_C`/`LABEL_S`); `CODEBASE_MAP.md`;
  `memory/PRD.md`; entri teratas `SESSION_HANDOFF.md` + `memory/SESSION_HANDOFF.md`
- Create: `docs/superpowers/plans/2026-11-29-kartu-pihak-bagian-1-hasil.md` (pola `2026-11-28-meja-gelombang-3-hasil.md`;
  §4 = putusan 1–11 + temuan + ringkasan peta dampak Bagian 1) dan folder `…-hasil/` (skrip tangkapan pola `tangkap_mg3.js`, tangkapan, log)

**Interfaces:** Consumes pohon akhir Tugas 1–6 (tabel izin daftar Tugas 1–2 = sumber cermin U15). Produces laporan hasil,
pasangan `TERGATED_DI_KODE` beralamat pagar, dan cermin U15 yang terkunci.

- [ ] **Step 1:** `cd backend && python -m pytest tests_mem -n 0 -q` → catat apa adanya.
- [ ] **Step 2:** `cd frontend && CI=true npx craco test --watchAll=false --maxWorkers=2` (sendirian) → catat; kegagalan garis
  dasar disebut namanya.
- [ ] **Step 3: Gate.** `bash scripts/gate.sh --quick` sekali, lalu `python3 scripts/blueprint/bandingkan_pelanggaran_gate.py
  docs/blueprint/garis-dasar-gate/2026-11-15_gate_quick.log <log>` → 0 pelanggaran baru; `verify_config_text`,
  `audit_config_wiring`, `verify_detail_modal`, `audit_i18n_id` tanpa merah baru.
- [ ] **Step 4: Sapuan peran.** `bash scripts/dev_restore_demo.sh`, lalu `python scripts/audit_sales_roles_ux.py` (container
  backend); bandingkan per pelanggaran dengan `…/2026-11-15_gate_ci.log`, target 0 baru.
  Panel yang dilaporkan sudah berpagar `can(...)` → daftarkan di `TERGATED_DI_KODE`, mis. `("crm", "/customers/*/card/orders")`
  → `"features/crm/CustomerOrdersShipments.jsx — blok Pesanan hanya bila can(order,'view'); dikunci mnt3SatuForm U15"`.
  Perbarui cermin U15; bukti merah: sisipkan sementara satu GET tanpa pagar → U15 gagal, lalu cabut.
- [ ] **Step 5: Tangkapan** data acuan (Playwright) di 1440, 1280 (pop-up + halaman CRM), 390 px: pelanggan Pesanan & SJ
  (Semua/Terbuka, halaman 2), Tagihan Semua, Rekening koran 12 bulan; pemasok Tagihan berbarang, Kontrabon + faktur,
  Penerimaan; peran gudang (SJ tanpa harga) dan keuangan (pagar lokasi GRN). Catat waktu muat rekening koran 12 bulan di PT
  terbesar (> 2 detik → §5); periksa gulir mendatar di 686 px.
- [ ] **Step 6: Commit** `docs(kartu): hasil bagian 1 — uji, gate, sapuan peran, tangkapan, peta kode, serah-terima`. Bila
  Step 4 mengubah kode/uji, pakai commit terpisah `test(kartu): kunci pagar sapuan kartu pihak`.
