# Kartu pelanggan & pemasok — Bagian 1 (E1–E4): kartu penuh, Pesanan & Surat Jalan berbarang, riwayat berhalaman — Rencana Kerja

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

## Revisi G4 terhadap HEAD (`c5c7411`, gelombang G4 jalur A — 30 Nov 2026)

Rencana ini ditulis sebelum G1–G3 dan ditahan sampai inti nominal (G3-C) ada. Bagian ini merevisinya terhadap kode di
`c5c7411`; isi tugas di bawah diperbarui di tempat (ditandai **Revisi G4**). Bila bagian ini bertentangan dengan teks
lama di bawah, bagian ini yang berlaku. Sumber revisi: brief jalur G4-A, `00_RINGKASAN_GAP.md` §(c) c1 butir 1–5,
`12_gap_meja_izin_visibilitas.md` 12-NM-07 + (b) butir 1–5, `08_gap_rencana_vs_prinsip.md` §7(a) RK1, keputusan pemilik
M2, M36, O0-4, O1-6, O13 (semua usul disetujui).

**Pelaksanaan:** satu pelaksana, tugas berurutan 1 → 7 (bukan gelombang sejajar). Tugas 7 tinggal cermin U15 + penjaga;
uji penuh, gate, sapuan peran, dan tangkapan dijalankan lead di akhir gelombang. Laporan pelaksana:
`scratchpad/g4/a-report.md`.

### Cek ulang temuan di HEAD

| Butir | Keadaan di `c5c7411` | Sikap |
|---|---|---|
| E1 wadah `lg` 896 px | Masih (`partyCards.jsx:65-71`) | Dikerjakan (T3) |
| E2 SO hanya Riwayat Lain tanpa barang, maks 100, lintas PT | Masih (`customer_service.py:256-266`) | T1, T4 |
| E2 tidak ada daftar SJ per pelanggan | Masih; G1-E menambah `shipment_load_service` (muatan) + `GET /shipments/loads?order_id` | T1 memakai modul muatan G1-E |
| E3 jadwal tagihan tanpa `status`/`page` dari layar | Masih (`CustomerBillingTab.jsx:56`) | T5 |
| E3 rekening koran bawaan awal bulan | Masih (`CustomerStatementTab.jsx:93`) | T5 |
| E4 `/suppliers/{id}/360` `bills` `to_list(None)`, kontrabon 500, PO/retur 200 tanpa saring PT | Masih (`party_card.py:132-134,174`; `supplier_service.py:311-316`) | T2, T6 |
| E4 GRN tidak ada di kartu pemasok | Masih | T2, T6 |
| 12-NM-07 kolom uang hilang (`amount_visible`/`price_visible`) | Rencana lama — belum dibangun; redaktor G3-C ada (`nominal_registry.py`, `services/nominal.py`, `redaksi_respons.py`) | **Diganti R1** |
| `strip_cost_fields` membaca nama peran (KP §2 bukan tujuan) | **Tidak berlaku** — HPP kini dari izin (`COST_SAFE_ROLES` diisi izin `costing.view` ∧ `nominal.harga_pokok`, G3-C T5) | Dicatat (c1 butir 14) |
| 08 IZ-12 risiko 8 terbalik (pagar lokasi GRN hanya kategori `gudang`) | Masih (`location_scope.py:32,73-79`) | T2 mencatat; perubahan sifat peran = W1 |
| Kunci uji sapuan `("crm", …)` | Kunci layar sebenarnya `customers-crm` (12 (b)4) | T7: tanpa baris `TERGATED_DI_KODE` baru; bukti lewat cermin U15 |

### Putusan revisi (menggantikan putusan lama yang disebut)

- **R1 — Nominal lewat redaktor G3-C (12-NM-07; c1 butir 2; menggantikan putusan 11 dan bendera `amount_visible` /
  `price_visible`).** Setiap jalur kartu baru terdaftar di `nominal_registry.JALUR` dengan jenis baru di `JENIS`:
  `kartu_pesanan` (Pesanan, Surat Jalan, jadwal tagihan; kelompok `harga_jual` + `piutang` — rantai M36 d),
  `kartu_piutang` (Denda, Kasus; `piutang`), `kartu_hutang` (tagihan, kontrabon, pembayaran pemasok, `/360` pemasok;
  `hutang` + `harga_beli`), `kartu_pembelian` (PO, retur beli, biaya masuk; `harga_beli`), `kartu_penerimaan` (GRN; tanpa
  nominal, kelompok kosong). Middleware respons menyamarkan angka menjadi `"••••"`; layar memakai `formatCurrency` →
  "Rp ••••". **Kolom tidak pernah hilang.** Kelompok `piutang`, `hutang`, `harga_beli` masih `rencana` (izinnya lahir di
  G9-A) → hari ini tidak disamarkan; terdaftar supaya G9-A tinggal menyalakan. Jadwal tagihan (`/customers/{id}/
  billing-schedule`, angka rantai pesanan) ikut didaftarkan karena dipakai kartu; `totals` amplop ikut disamarkan lewat
  bidang jenis baru `amplop_ikut` (perubahan sempit `services/nominal.py::samarkan`, perilaku jenis lama sama).
- **R2 — K-18 per kolom memakai penanda, bukan `null`.** Harga satuan pesanan di SJ hanya untuk `order.view` (pemegang
  `wms.view` saja tidak membuka harga SO hari ini), nilai tagihan SJ hanya untuk `payment_plan.view` (sumber angkanya
  jadwal tagihan). Tanpa izin itu server mengirim penanda redaktor `"••••"` (bukan `null`, bukan kolom hilang) — satu
  penanda, satu formatter. Bagian yang tertutup sama sekali tetap K-18 (`sections_allowed`, 403).
- **R3 — RK1-1 (`paid`/`outstanding` Pesanan hanya `payment_plan.view`) diganti aturan HL-02 (= G3-C).** 08 §7(a) RK1-1
  menyebut "atau aturan HL-02". Bayar & sisa per pesanan ikut rantai harga jual (M36 d): tampil bagi yang melihat
  harga jual, "Rp ••••" bila tidak. Hari ini pemegang `order.view` sudah melihat `paid` per pesanan di Riwayat Lain
  (`/360 order_history`) dan `paid_total` di `/sales-orders`; membatasi lebih jauh mengubah perilaku hari pertama (M40).
- **R4 — Surat Jalan = muatan G1-E (menggantikan putusan 6; brief butir 2).** Satu baris = satu muatan, kunci
  `shipment_load_service.load_key` (PT, `shipment_no` → `batch_id` → `id`) — kunci yang sama dengan cetak SJ, Rekap, dan
  manifest. Isi baris dari `shipment_load_service.summarize` (kepala = dokumen terawal, tahap muatan + label, roll per
  barang) + "Pengiriman ke-n" per pesanan (urutan semua nomor SJ pesanan itu, sama dengan cetakan). Tanggal = tanggal
  kepala. Cetak per muatan = jenis `shipment` dengan `source_id` kepala; Rekap Pengiriman per pesanan = jenis
  `delivery_note` (`source_id` pesanan). Keduanya lewat `DocumentActionsBar` (`docTypesAccess.js` + `assert_may_print`
  di server; brief butir 4) — tidak ada tombol cetak buatan sendiri. Jumlah kueri tetap: (1) id pesanan, (2) satu
  agregasi muatan berhalaman (`$group` kunci muatan → `$facet`), (3) dokumen muatan halaman itu, (4) kepala semua muatan
  pesanan di halaman (urutan ke-n), (5) harga baris pesanan (hanya `order.view`), (6) satu `lines_for_orders` (hanya
  `payment_plan.view`).
- **R5 — Satu aturan cakupan pesanan untuk semua daftar kartu (c1 butir 3; brief butir 3; M2, O1-6).** Pengguna
  berkakupan sendiri (`data_scope` ≠ semua) melihat pesanan yang (a) miliknya menurut `sales_ownership.owner_clause`
  (pembuat, `sales_id`, anggota tim — co-sales ikut **melihat**), atau (b) penanggung jawab tagihnya dia menurut
  `services/penanggung_tagih.Penilai` (pemilik pesanan nonaktif → sales pelanggan sekarang). Satu pembantu
  `party_card_lists.lingkup_pesanan(actor, customer)` dipakai `card/orders`, `card/shipments`, dan **jadwal tagihan**
  (`routers/customer_balances.py` — satu baris di luar wilayah, disebut di laporan) sehingga PIC baru tidak lagi melihat
  tagihan tanpa pesanannya, dan sales tidak melihat tagihan pesanan rekan yang masih aktif. Baris membawa `peran_tagih`
  (`penanggung_jawab` / `co_sales`) untuk pengguna berkakupan sendiri. Denda & kasus tetap per pelanggan (bukan per
  pesanan) — pemegang izinnya peran keuangan.
- **R6 — Kolom Sales = tim pesanan (c1 butir 4).** Baris pesanan membawa `team` `[{name, role, split_pct}]` dari
  `sales_team` (dipotret saat checkout); layar menulis "PIC · anggota n%". Lokasi ambil = kolom **Gudang** di daftar SJ
  (gudang muatan); lokasi jual belum ada di data (paket showroom G7-B) — dicatat, tidak dibangun.
- **R7 — Bukti izin kartu = pytest + cermin jest (c1 butir 5).** `test_KP1_*` menguji Tanpa Acuan, Manajer Kosong, dan
  varian `data_scope = milik_sendiri`; cermin U15 di `mnt3SatuForm.test.js` ditambah `pesanan_sj`, `penerimaan`, dan
  alamat `/customers/*/card/*`, `/suppliers/*/card/*`. Tidak menambah baris berkunci layar di `TERGATED_DI_KODE`
  (kartu dipasang global, 12 (b)4).
- **R8 — Pencarian tidak menyaring kolom harga (12 (b)2).** `q` hanya nomor, SKU, dan nama barang (pesanan, SJ),
  nomor tagihan/PO/retur/kontrabon/GRN, nomor faktur & SJ pemasok — tidak pernah angka.
- **Tetap dari rencana lama:** putusan 1–5, 7–10 dan tabel "Terbuka" (baris SJ: pesanan induk terbuka).

### Peta dampak (prinsip pemilik 3)

Status: **Ikut** = dikerjakan & diuji di jalur ini · **Verif** = cukup diuji/diperiksa · **Tidak** = tidak terdampak.

| Fitur yang membaca/menulis data yang sama | Status | Perubahan / alasan | Uji |
|---|---|---|---|
| Redaktor nominal G3-C (registri, middleware) | Ikut | Jalur & jenis kartu baru; `amplop_ikut` untuk `totals` jadwal tagihan | `test_KP1_kartu_pelanggan.py` U14–U15, `test_KP1_kartu_pemasok.py` U28; `test_G3C_T6_penjaga.py` (jalur kartu ditambah ke sapuan) |
| Kartu pelanggan `/360` (Riwayat Lain › Pesanan) | Ikut | Chip Pesanan dihapus (D8); `order_history` tetap dikirim (dipakai HP sales & statistik) | jest T4 |
| Jadwal tagihan `/customers/{id}/billing-schedule` | Ikut | Cakupan pesanan R5 untuk pengguna berkakupan sendiri; terdaftar di redaktor | `test_KP1_…_U16`; `test_CRT2_jadwal_saldo.py` tetangga |
| Meja Kredit & Plafon (halaman CRM = komponen kartu yang sama) | Verif | Varian `page` memakai bagian & tabel yang sama; barang di baris menjorok (686 px) | jest T4 (tabel ≤ 7 kolom, `td[colspan]`) |
| Kartu dibuka dari baris meja (`CustomerCardLink`/`SupplierCardLink`) | Verif | Pembuka tidak berubah; wadah `full` | jest T3 |
| Pratinjau dokumen (`DocLink` + `useDocStack`) | Verif | "+n barang lagi" membuka pratinjau pesanan yang ada; SJ belum punya jenis pratinjau → teks + Jejak | jest T4 |
| Cetak SJ per muatan, Rekap Pengiriman (G1-E) | Ikut | Tombol lewat `DocumentActionsBar` (izin `document.print` + modul, `/pdf/doc-types`) | jest T4 (tanpa izin → tanpa tombol) |
| Daftar SJ di rincian pesanan & Ambil & Kirim (`SuratJalanMuatanList`) | Verif | Kunci & ringkasan muatan dari modul yang sama | `test_KP1_…_U10` (kunci sama dengan `load_key`) |
| Penanggung jawab tagih (G2-B) — daftar tagih, Lapor Bayar, notifikasi | Verif | Kartu memakai `Penilai` yang sama; tidak mengubah aturannya | `test_KP1_…_U3b` |
| Komisi (`komisi_kb0`) | Tidak | Kartu tidak membaca atribusi komisi (komisi = potret, bukan penanggung jawab tagih) | — |
| Daftar SO `/sales-orders` (pesanan saya) | Verif | Kartu memakai `owner_clause` + `line_scope.narrow` yang sama | `test_KP1_…_U3` |
| Pusat Dokumen / cetak & WA | Verif | Tidak berubah; kartu hanya memanggil pintu cetak yang ada | — |
| Kartu pemasok `/360` (kepala hutang, Dokumen, Riwayat harga) | Ikut | Empat larik dilepas → `counts`; `payables`, `purchase_orders`, `returns`, `documents` tetap | `test_KP1_…_U26`; `test_MNT3_kartu_pintu.py` U12/U13 disesuaikan |
| `SupplierDetailPanel.jsx` | Tidak | Tidak diimpor berkas mana pun (berkas mati); larik yang dibacanya (`purchase_orders`, `returns`) tetap ada | grep |
| Hutang › Tagihan, Kontrabon, Bayar (`PaySupplierModal`) | Verif | Bayar dari baris kartu memakai form yang sama; sukses → daftar dimuat ulang | jest T6 |
| Kedatangan barang (GRN) — hitung buta, pagar lokasi | Ikut | Kartu memakai pagar daftar GRN yang sama; tanpa `goods_receipt.review` hanya `counted` | `test_KP1_…_U23–U24` |
| Pindah sales pelanggan (`reassign`) | Verif | Pesanan lama pemilik nonaktif tampil di kartu PIC baru (R5) | `test_KP1_…_U3b` |
| Co-sales | Ikut | Melihat pesanan bersama (`peran_tagih = co_sales`), tidak menagih | `test_KP1_…_U3b` |
| Amandemen / nota debit (`extra_billing_lines`) | Verif | Total pesanan kartu = `_order_grand_total` (termasuk nota debit) | `test_KP1_…_U2` |
| Batal / retur | Verif | Pesanan batal hanya di "Semua"; retur tidak mengubah daftar | `test_KP1_…_U1` |
| Showroom / lokasi jual (G7-B) | Tidak | Data lokasi jual belum ada; kolom menyusul | — |
| Kartu Bagian 2 (posisi bersih, rekening koran gabungan, Terima titipan, kartu vendor non-produk) | Tidak | G5-A | — |
| HP 390 px | Verif | Bilah daftar turun baris; barang menjorok; tangkapan oleh lead | jest (kelas) |
| Peran tanpa acuan / `data_scope` sendiri | Ikut | Fixture Tanpa Acuan, Manajer Kosong, `milik_sendiri` | `test_KP1_…_U7`, `U25` |
| Sapuan peran (`audit_sales_roles_ux.py`) | Verif (lead) | Alamat kartu berparameter tidak terlihat sapuan → cermin U15 | jest U15 |

### Pengaturan & izin baru

Tidak ada. 10 per halaman, 20 barang, 12 bulan rekening koran, 1.400 px = tampilan (08 NL-12, NL-13), bukan aturan bisnis.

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

**Putusan atas celah rancangan** (diulang di laporan §4; putusan 6 dan 11 diganti R4 dan R1–R3 di atas):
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

> **Revisi G4:** (1) `amount_visible`/`price_visible` dihapus (R1); `paid`/`outstanding` tidak lagi dipagari
> `payment_plan.view` (R3); `price` SJ tanpa `order.view` dan `billed_amount` tanpa `payment_plan.view` = penanda `"••••"`
> (R2). (2) SJ = muatan G1-E (R4): baris `{key, head_id, entity_id, shipment_no, seq, date, order_id, order_number,
> warehouse_name, status, stage, stage_label, shipment_ids, qty_rolls, billed_amount, items[{product_id, product_name,
> sku, qty, unit, rolls, price, price_note}], items_more}`. (3) Cakupan R5 lewat `lingkup_pesanan` (+ `line_scope.narrow`
> sama dengan daftar SO); jadwal tagihan memakai pembantu yang sama. (4) Baris pesanan + `team` (R6) dan `peran_tagih`.
> (5) Jalur kartu + jadwal tagihan terdaftar di `nominal_registry` (R1). Uji tambahan: `U3b_penanggung_jawab_dan_co_sales`,
> `U14_nominal_tersamar_kolom_tetap`, `U15_jalur_terdaftar`, `U16_jadwal_tagihan_satu_cakupan`, `U7c_data_scope_sendiri`.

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

- [x] **Step 1: Tulis uji gagal** `test_KP1_kartu_pelanggan.py` (fixture `klien`, `kepala_admin`, `akun`, `sesi`,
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
- [x] **Step 2:** `cd backend && python -m pytest tests_mem/test_KP1_kartu_pelanggan.py -n 0 -q` → FAIL.
- [x] **Step 3:** implementasi `terbuka_pesanan|denda|kasus`, pembangun, router tipis, indeks, bagian, harapan U8b.
- [x] **Step 4:** uji tugas + `test_MNT3_kartu_pintu.py`, `test_CRT2_jadwal_saldo.py`, `test_CRT5_meja_kredit.py` → PASS.
- [x] **Step 5: Commit** `feat(kartu): daftar kartu pelanggan berhalaman — pesanan & surat jalan berbarang, denda, kasus`.

### Task 2: Server — daftar kartu pemasok berhalaman + Penerimaan (GRN) + `/360` tanpa larik penuh

> **Revisi G4:** jalur `/suppliers/{id}/card/*` + `/360` terdaftar di `nominal_registry` (R1: `kartu_hutang`,
> `kartu_pembelian`, `kartu_penerimaan`; kelompok `hutang`/`harga_beli` masih `rencana` → hari ini tidak disamarkan).
> Retur beli "terbuka" = `pending_approval` ∨ (`approved` ∧ `supplier_status ∈ {requested_supplier, shipped_supplier}`) —
> `purchase_return_state` tidak punya himpunan `SUPPLIER_TERMINAL`; terminal = diterima, ditolak, barang kembali.
> Uji tambahan `U28_jalur_terdaftar`.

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

- [x] **Step 1: Tulis uji gagal** `test_KP1_kartu_pemasok.py` (nama `test_KP1_…`):
  - `U20_tagihan`: posted bersisa / paid / cancelled / draft → 4 vs 1; `outstanding` benar; 25 barang → 20 + 5.
  - `U21_kontrabon_po_retur_terbuka` (tabel putusan); `U22_pembayaran` (12 pembayaran, 1 `voided` → `total` 11, terbaru dulu).
  - `U23_penerimaan_pagar_lokasi` (`wms.location_scope_enforced` nyala; akun kategori `gudang` berpagar tak melihat GRN
    gudang lain, akun keuangan melihat keduanya; ringkasan = `counted`); `U24_grn_hitung_buta`.
  - `U25_izin` (Tanpa Acuan `{supplier:[view], goods_receipt:[view]}` → `penerimaan` 200, `tagihan` 403; Manajer Kosong
    403; `xyz` 404); `U26_360` (tanpa empat larik; `counts.tagihan==2`; `payables.outstanding` = Σ sisa tagihan fixture;
    admin memuat `penerimaan`); `U27_pt_sesi`.
- [x] **Step 2:** `cd backend && python -m pytest tests_mem/test_KP1_kartu_pemasok.py -n 0 -q` → FAIL.
- [x] **Step 3:** implementasi `terbuka_tagihan|kontrabon|po|retur|grn`, pembangun, router, `supplier_card`, indeks; U12/U13
  membaca `card/tagihan|pembayaran`. Catat di laporan (gap 08 IZ-12): pagar lokasi hanya berlaku untuk kategori
  `location_scope.SCOPED_CATEGORY` (`gudang`), jadi peran keuangan tidak dipagari; perilaku kartu ikut berubah saat W1.
- [x] **Step 4:** uji tugas + `test_MNT3_kartu_pintu.py`, `test_A3_nota_debit_kontrabon.py`,
  `test_review_s5_izin_kontrabon.py` → PASS.
- [x] **Step 5: Commit** `feat(kartu): daftar kartu pemasok berhalaman + Penerimaan (GRN); /360 hanya kepala & hitungan`.

### Task 3: Layar dasar — wadah penuh, saringan Tampilkan, daftar berhalaman, baris barang sebaris

> **Revisi G4:** tidak ada perubahan isi. `CardItemLines` menampilkan nilai uang lewat `formatCurrency` (penanda →
> "Rp ••••"); kolom tidak disembunyikan oleh bendera apa pun.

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

- [x] **Step 1: Tulis uji gagal:** `PartyCardDrawer: DetailModal size full (max-w-[1400px])`; `useTampilKartu: bawaan
  Semua, tersimpan per kunci`; `sessionStorage melempar → bawaan Semua` (RF5); `useCardList mengirim state, page,
  page_size=10, q`; `ganti Tampilkan/cari di halaman 3 → halaman 1` (RF4); `CardItemLines: more 5 → "+5 barang lagi"
  memanggil onMore`; `PreviewLines tanpa dense tetap text-fs-13`.
- [x] **Step 2:** `cd frontend && CI=true npx craco test --watchAll=false --maxWorkers=1 src/features/__tests__/kartuPihak1Dasar.test.js` → FAIL.
- [x] **Step 3:** implementasi sesuai Interfaces.
- [x] **Step 4:** uji tugas + `mejaG2DocPreview*.test.js`, `mnt3SatuForm.test.js` → PASS. `verify_ui_standard.py`: berkas
  baru nol, lama tidak naik. `verify_detail_modal.py` hijau.
- [x] **Step 5: Commit** `feat(kartu): wadah kartu lebar penuh + bagian daftar bersama (Tampilkan, halaman, baris barang)`.

### Task 4: Kartu pelanggan — bagian "Pesanan & Surat Jalan"

> **Revisi G4:** kolom Sisa, Nilai tagihan, Harga pesanan **selalu tampil** (R1/R2; isi "Rp ••••" bila tersamar) — uji
> "kolom hilang" diganti "kolom tetap berisi Rp ••••". Kolom Sales = tim pesanan (R6). Baris SJ: "Pengiriman ke-n",
> tahap muatan (`stage_label`), cetak per muatan (`DocumentActionsBar` jenis `shipment`, sumber = kepala); baris pesanan:
> Rekap Pengiriman (`delivery_note`) bila sudah ada kiriman (R4).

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

- [x] **Step 1: Tulis uji gagal:** `Pesanan & Surat Jalan pertama dan aktif saat kartu dibuka`; `barang tampil tanpa klik;
  "+5 barang lagi" membuka pratinjau`; `Terbuka → state=open; halaman berikutnya → page=2`; `hanya wms.view: tanpa GET
  /card/orders; SJ tanpa Harga pesanan & Nilai tagihan`; `order.view tanpa payment_plan.view: tanpa Sisa & Nilai tagihan`;
  `Riwayat Lain tanpa chip Pesanan`; `tabel dokumen ≤ 7 kolom, barang di td[colspan]` (halaman 686 px tanpa gulir
  mendatar); `galat satu blok tidak mengosongkan blok lain`.
- [x] **Step 2:** `cd frontend && CI=true npx craco test --watchAll=false --maxWorkers=1 src/features/__tests__/kartuPihak1PesananSj.test.js` → FAIL.
- [x] **Step 3:** implementasi sesuai Interfaces.
- [x] **Step 4:** uji tugas + `mnt3SatuForm`, `crt5MejaKredit`, `mejaG2PerbaikanAkhir`, `detailBackSatuBaris` → PASS. Ratchet
  `Customer360Panel.jsx` tidak naik.
- [x] **Step 5: Commit** `feat(kartu): kartu pelanggan — Pesanan & Surat Jalan berbarang langsung tampil, riwayat berhalaman`.

### Task 5: Kartu pelanggan — riwayat Tagihan & Jadwal, Denda, Kasus + Rekening koran 12 bulan

> **Revisi G4:** tanpa perubahan isi; jadwal tagihan kini memakai cakupan R5 di server dan terdaftar di redaktor (R1).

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

- [x] **Step 1: Tulis uji gagal:** `rentangRekening 2026-11-29 → 2026-11-01 · 2026-09-01 · 2025-12-01 · 2026-01-01 ·
  2000-01-01; 3 bulan dari 2026-03-31 → 2026-01-01`; `rekening koran memuat bawaan from=2025-12-01` (`todayWib` ditiru);
  `pilih rentang memuat ulang; ubah tanggal → Tanggal pilihan`; `jadwal tagihan bawaan status=all page_size=10; Terbuka →
  status=open; halaman berikutnya`; `denda & kasus lewat /card/penalties|cases dengan state + halaman`; `penalty.view tanpa
  finance_case.view → tanpa GET /card/cases`.
- [x] **Step 2:** `cd frontend && CI=true npx craco test --watchAll=false --maxWorkers=1 src/features/__tests__/kartuPihak1Riwayat.test.js` → FAIL.
- [x] **Step 3:** implementasi sesuai Interfaces.
- [x] **Step 4:** uji tugas + `mejaG2KeuanganPiutang`, `latihS5PerPihak`, `crt5MejaKredit`, `mnt3SatuForm` → PASS. Ratchet
  ketiga berkas lama tidak naik.
- [x] **Step 5: Commit** `feat(kartu): riwayat tagihan, denda, kasus (Semua | Terbuka, berhalaman); rekening koran bawaan 12 bulan`.

### Task 6: Kartu pemasok — barang di baris, faktur kontrabon, Penerimaan, daftar berhalaman

> **Revisi G4:** kolom uang selalu tampil (R1). Uji tambahan: nilai `"••••"` dari server tampil "Rp ••••".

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

- [x] **Step 1: Tulis uji gagal:** `tagihan: barang di bawah baris tanpa klik (5 kolom); nomor membuka pratinjau`;
  `kontrabon: faktur yang dipegang tampil`; `PO & retur berbarang; biaya masuk berhalaman tanpa Tampilkan`; `Penerimaan:
  enam kolom + barang`; `Terbuka → state=open; halaman 2 → page=2`; `chip memakai counts`; `Bayar dari baris → daftar
  dimuat ulang`; `tanpa goods_receipt.view & purchase_order.view → Penerimaan tak tampil, tanpa GET /card/penerimaan`.
- [x] **Step 2:** `cd frontend && CI=true npx craco test --watchAll=false --maxWorkers=1 src/features/__tests__/kartuPihak1Pemasok.test.js` → FAIL.
- [x] **Step 3:** implementasi. Tiga uji lama disunting; yang tetap diuji: lima kolom barang dan tombol Bayar kontrabon
  berstatus dijadwalkan.
- [x] **Step 4:** uji tugas + tiga uji lama + `detailBackSatuBaris` → PASS. Ratchet `Supplier360Panel.jsx` tidak naik.
- [x] **Step 5: Commit** `feat(kartu): kartu pemasok — barang di baris PO/tagihan/retur, faktur kontrabon, Penerimaan, daftar berhalaman`.

### Task 7: Uji penuh, gate, sapuan peran, tangkapan, laporan

> **Revisi G4:** pelaksana jalur hanya menjalankan uji terarah + penjaga layar (`verify_ui_standard`,
> `verify_entity_label`, `verify_custom_modals`, `verify_detail_modal`) dan memperbarui cermin U15 + sapuan
> `test_G3C_T6_penjaga.py`. Step 1–5 (uji penuh, gate, sapuan peran, tangkapan) dijalankan lead sekali di akhir
> gelombang; laporan pelaksana di `scratchpad/g4/a-report.md`; laporan hasil gelombang ditulis lead. Tidak ada baris
> `TERGATED_DI_KODE` baru (R7).
>
> **Catatan pelaksanaan (30 Nov):** Tugas 1–6 selesai (TDD, uji merah dulu). Menyimpang: rute dinamis `card/{daftar}`
> dipecah menjadi satu rute per daftar (izin literal di handler) supaya peta endpoint → izin SW-06 membaca izin daftar,
> bukan `customer.view`/`supplier.view`; peta dibangkitkan ulang (11 endpoint). Cermin U15 diperbarui (Step 4 bagian
> cermin). Step 1–3, 4 (sapuan), 5 dijalankan lead. Laporan pelaksana: `scratchpad/g4/a-report.md`.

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
