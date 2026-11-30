# G5-A "Kartu pelanggan & pemasok Bagian 2" — Rencana Kerja

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Kartu pelanggan dan kartu pemasok menjawab "posisi bersih kita dengan pihak ini berapa" (E5) dan memuat rekening
koran gabungan per PT (pelanggan: piutang + titipan & saldo kredit; pemasok: hutang + uang muka). Titipan pelanggan
menjadi **buku per PT** (M1): titipan hanya bisa dipakai di PT tempat uangnya diterima, titipan lama dipetakan ke PT
pemilik data. Kartu pelanggan punya tombol **Terima titipan** (E6) yang mengikuti B3 dan D1. Satu kartu pemasok untuk
produk dan non-produk (konflik 1).

**Architecture:**
- **Buku titipan per PT** — `services/customer_deposit_service.py` (baru): titipan per (pelanggan, PT) di
  `customers.titipan_per_pt.{PT}`; `customers.deposit_balance` tetap jumlah semua PT (cermin, diubah di tulisan yang
  sama). Titipan lama = `deposit_balance − Σ titipan_per_pt` dan dibaca sebagai milik **PT pemilik data**
  (`customers.entity_id`) — aturan baca, tanpa tulisan data (H3). Tulisan lewat satu pintu `ubah(pelanggan, PT, delta)`:
  baca → periksa saldo PT → tulis bersyarat `titipan_rev` (CAS optimis, ulang ≤ 8 kali) → 409 bila saldo PT kurang.
  Semua penulis titipan lama (`ar_receipt_service._adjust_deposit` dan pemanggilnya) wajib menyebut PT. Skrip
  `backend/scripts/titipan_per_pt.py` mode lapor (bawaan) + `--apply` (H3, tidak dijalankan) memindahkan titipan lama ke
  buku PT pemilik secara eksplisit tanpa mengubah saldo.
- **Terima titipan** — `POST /ar-receipts` + `jadikan_titipan: true`: tanpa alokasi FIFO, tanpa pakai titipan lama,
  tanpa keputusan selisih; semua aturan kwitansi tetap (rekening PT, cara bayar, tunai D1 → titipan di tangan pencatat,
  kunci idempotensi). B3: non-tunai oleh pelaku tanpa `payment_report.decide` → 409 berkode `lapor_titipan`; jalannya
  **Lapor titipan** = laporan bayar tanpa pesanan (`payment_reports.jenis = "titipan"`) yang diterima Finance lewat pintu
  Terima yang sama (kwitansi `jadikan_titipan`).
- **Pemeta pihak** — `services/party_resolver.py` (baru): `_sumber`/`customer_of_journal` pindah dari
  `customer_statement_service` (pembungkus tetap), ditambah `supplier_of_journal`. Tidak menebak: tak terpetakan = "".
- **Rekening koran gabungan & posisi bersih** — `services/party_statement_service.py` (baru): rekening koran gabungan
  pelanggan (akun `penjualan.piutang` | `penjualan.uang_muka_pelanggan` + `retur.store_credit`), rekening koran pemasok
  (`pembelian.hutang` | `hutang.uang_muka_pemasok` + baris 1-1400 jurnal uang muka pemasok sebelum pindah saldo; jurnal
  reklas pindah saldo dilewati), posisi bersih per PT kedua pihak (angka buku pembantu), PDF ber-`document.print`.
- **Satu kartu pemasok** — `party_card.supplier_card` membaca `vendor_kind` (bawaan `produk`); bagian khusus produk
  (retur, PO & biaya masuk, penerimaan) tidak tampil untuk `non_produk`. Bagian baru `rekening_koran` (`vendor_bill.view`).

**Tech Stack:** FastAPI + Motor (`backend/tests_mem`, mongomock, `-n 0`); React 18 + Jest/RTL.

**Spec (laporan audit sumber):** rancangan `docs/superpowers/specs/2026-11-29-kartu-pihak-design.md` Bagian 2 (§6 E5–E6,
§7, §8, §10); `docs/audit/permintaan-pemilik-2026-11-29/01_kartu_piutang_hutang.md` §7; `00_RINGKASAN_GAP.md` §(c) c0
konflik 1 & 4, c1 butir 6–9; `10_gap_penjualan_piutang.md` DP-01, DP-08, §8b butir 3–5; `08_gap_rencana_vs_prinsip.md`
DP-K1…K6.

**Keputusan pemilik** (`docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md`): E5, E6 ya · **M1 ya** (titipan per PT,
titipan lama ke PT pemilik data, form kwitansi hanya titipan PT itu) · M3 (tunai belum disetor tidak membuka tahan) ·
M6 (nama "titipan pelanggan" vs "tunai belum disetor") · D1 (semua PT boleh tunai di lapangan, "titipan sampai disetor")
· D2 (kelebihan lapor bayar → titipan) · O0-4/M36 (angka satu rantai disamarkan bersama) · §O "semua setuju".

## Cek ulang di HEAD `4b17b80`

| Butir | Bukti di HEAD | Status |
|---|---|---|
| Titipan satu angka per pelanggan | `ar_receipt_service.get_deposit_balance` / `_adjust_deposit` (:360-378) hanya `customers.deposit_balance`; dipakai di PT mana pun (:705) | berlaku → T1 |
| Cermin titipan ke PT pemilik data | `customer_balance_service.compute` (:98) | berlaku → T1 |
| Form kwitansi membaca titipan tanpa PT | `ReceivePaymentModal.jsx:174`, `CustomerCardSections.jsx:77` | berlaku → T1 |
| Kwitansi titipan murni hanya bila tak ada pesanan terbuka | FIFO `_create_receipt_after_reserve` (ar_receipt_service :850-862) | berlaku → T2 |
| B3 menilai hanya pesanan yang dialokasi | `_pagar_lapor_bayar` (:646-666) | berlaku → T2 (titipan) |
| Laporan bayar selalu berpesanan | `create_report(order, …)`, router `_laporan_berpagar` | berlaku → T2 |
| Kwitansi titipan tunai tanpa tanda setor di kartu | `CustomerPaymentsSection` hanya Status kwitansi | berlaku → T2/T7 |
| Pemeta jurnal → pelanggan di rekening koran | `customer_statement_service._sumber` (:84-163) | ada; dipindah T3 |
| Pemeta jurnal → pemasok | tidak ada | berlaku → T3 |
| Rekening koran gabungan pelanggan | tidak ada (`statement` hanya piutang; `CATATAN_TITIPAN`) | berlaku → T4 |
| Rekening koran pemasok | tidak ada rute `/suppliers/{id}/statement` | berlaku → T5 |
| Posisi bersih kepala kartu | pelanggan: titipan dijumlah dengan saldo kredit, tidak dikurangkan (`CustomerCardSections.jsx:41`); pemasok: tanpa posisi bersih, `overdue` tidak tampil | berlaku → T6/T7 |
| Jenis vendor | `vendor_kind` tidak ada di kode (VB-1/G4-C belum di BASIS) | berlaku → T6 (baca bila ada, bawaan produk) |

## Global Constraints

- Wewenang hanya dari izin (`has_permission`/`require_permission`/`can(...)`), tidak pernah dari nama peran (INV-ROLE-03
  tidak bertambah).
- **Tidak ada jurnal baru dan tidak ada akun baru.** Titipan per PT tidak menjurnal (jurnal kwitansi/pindah uang muka
  yang ada tetap Cr/Dr 2-1400 di PT dokumen). Reklas titipan lama antar-PT **tidak** dibuat (H4: akun/arah antar-PT tidak
  disebut keputusan) — mode lapor skrip menyebut pelanggan yang titipan lamanya berasal dari PT lain.
- Data nyata: hanya skrip mode lapor (`--apply` disiapkan, tidak dijalankan; H3).
- Isian uang baru terdaftar di `nominal_registry` (JALUR/JENIS) — posisi bersih & rekening koran per pihak: `piutang` /
  `hutang` (rencana); rekening koran gabungan pelanggan = rantai `PIUTANG_PESANAN` (sama dengan rekening koran lama).
- Pengaturan baru: **tidak ada** (aturan baru berupa keputusan pemilik M1 yang tidak bisa diatur, dan E6 memakai
  pengaturan D1 yang sudah ada `pembayaran.sales_terima_tunai`). Izin baru: **tidak ada** (E6 = `ar_receipt.create`,
  lapor titipan = `payment_report.create`/`decide`).
- Jangan sentuh: `vendor_bill*`, `expense_*` (G4-C), kas kecil/BKK (G5-C), makloon (G5-D), `cash_count_service.py`,
  `deploy/`, `middleware/`.

## Review Focus

1. T1: setiap jalur yang menambah/mengurangi titipan menyebut PT dokumennya; pemakaian titipan di PT lain → 409/400
   sebelum tulisan apa pun; `deposit_balance` = Σ per PT + titipan lama sesudah setiap tulisan.
2. T2: `jadikan_titipan` tidak pernah mengalokasikan ke pesanan; non-tunai oleh bukan pemutus tidak berjurnal sebelum
   Finance menerima; tunai D1 tetap "titipan sampai disetor".
3. T4/T5/T6: angka kepala = saldo akhir rekening koran pada data bersih (uji invarian); PT terpisah; Semua PT → 400
   (rekening koran) / baris per PT tanpa dijumlah (kepala).

## Peta dampak

Status: **Ikut** = diubah & diuji di paket ini · **Verif** = cukup diuji/diperiksa · **Luar** = paket lain (disebut).

| # | Fitur / data | Status | Perubahan | Uji |
|---|---|---|---|---|
| 1 | Kwitansi buat/batal/rollback (`ar_receipt_service`) — pakai titipan, kelebihan jadi titipan, batal menarik/mengembalikan titipan | Ikut | PT kwitansi di setiap `_adjust_deposit`; saldo dibaca per PT | T1 U1–U5 |
| 2 | Kwitansi dari mutasi bank F1 (`bank_auto_receipt_service`, `use_deposit_amount`) | Verif | lewat `create_receipt` (PT baris mutasi) | T1 U6 |
| 3 | Lapor Bayar D2 "kelebihan jadi titipan" | Verif | lewat `create_receipt` (PT laporan) | T1 U7 |
| 4 | Pesanan batal/kedaluwarsa → titipan (`pindah_uang_muka_ke_titipan`) | Ikut | PT pesanan | T1 U8 |
| 5 | Tutup sisa BTP-4 → titipan | Ikut | jalur sama dengan #4 | T1 U8 (jalur bersama) |
| 6 | Keputusan selisih bayar (titipan, alokasikan, kembalikan, pembalik) | Ikut | PT keputusan | T1 U9 |
| 7 | Kasus keuangan: alokasi uang muka, pengembalian dana pelanggan | Ikut | PT kasus (cek + kurang) | T1 U10 |
| 8 | Saldo piutang tersimpan `customer_balances.deposit_balance` | Ikut | per PT (bukan cermin PT pemilik) | T1 U11 |
| 9 | Gerbang kredit & Meja Kredit (`credit_gate`, `credit_desk_service`) | Verif | membaca #8 → otomatis per PT | T1 U11 |
| 10 | Umur piutang per pelanggan (`ar_aging_service`) | Ikut | titipan PT cakupan | T1 U12 |
| 11 | Laporan Uang Muka Pelanggan + layar Titipan & Saldo Kredit | Ikut | titipan per PT (baris per PT) | T1 U12 |
| 12 | Kartu asisten "titipan" (`ai_cards`) | Ikut | titipan PT kartu | T1 (baca kode) |
| 13 | Form kwitansi — pemilih "Pakai titipan" | Ikut | `GET /ar-receipts/deposit?entity_id` per PT; layar mengirim PT aktif | T1 U13 + jest T7 |
| 14 | Komisi/insentif uang masuk (`insentif.isi_pencairan`, DP-K4) | Verif | titipan murni tanpa alokasi tidak menyentuh `payments[]` pesanan; terhitung saat dipakai | T2 U9 (alokasi kosong) |
| 15 | Rekening koran pelanggan lama (`/customers/{id}/statement`) | Verif | bentuk jawaban sama sesudah pemeta pindah | T3 U4 |
| 16 | Titipan di tangan sales D1 (cash holding) + E6 tunai ("dua titipan") | Ikut | E6 tunai = titipan pelanggan + titipan tunai sales; kartu menandai belum/sudah disetor | T2 U4, U10 |
| 17 | Lapor Bayar (antrean Meja Keuangan `lapor_bayar`, panel putus) | Ikut | laporan `jenis=titipan` tanpa pesanan tampil & bisa diputus | T2 U6–U8 + jest T7 |
| 18 | Pindah saldo uang muka pemasok B4 (1-1400 → 1-1410) | Verif | rekening koran pemasok sama sebelum/sesudah | T5 U3 |
| 19 | Hutang per Pemasok (`ap_party_service`) | Verif | posisi bersih pemasok memakai pembaca yang sama (`open_payables`, `_credits`) | T6 U4 |
| 20 | Visibilitas nominal (G3-C) | Ikut | JALUR baru terdaftar; rekening koran gabungan = rantai pesanan; komponen titipan/saldo kredit tanpa `ar_receipt.view` = "••••" (K-18 per komponen) | T6 U3, penjaga G3C T4/T6 |
| 21 | Inventaris cetak (G3-D) | Ikut | `party_statement_service.py` di `OTHER_ENGINES` | penjaga G3D |
| 22 | Kartu pemasok produk/non-produk (VB, konflik 1) | Ikut | `vendor_kind` dibaca bila ada, bawaan produk | T6 U5 |
| 23 | Cek harian buku pembantu & ID pihak jurnal (Bagian 4) | Luar | bendera "angka buku besar berbeda" menunggu cek harian (G6-D) | — |
| 24 | Showroom kasir per lokasi (DP-K3) | Luar | paket showroom G7-B | — |
| 25 | Antar-PT (`antar_pt`, DP-K11) | Luar | di luar cakupan kartu pihak | — |
| 26 | `scripts/latih_keuangan/b_piutang.py` (skrip latihan) membaca jumlah titipan | Verif | jumlah semua PT tetap benar (cermin) | — |
| 27 | Glosarium M6 | Ikut | "titipan pelanggan", "tunai belum disetor", "posisi bersih" di KN_32 | — |

## Task 1: Buku titipan per PT (JALUR UANG — M1)

**Files:**
- Create: `backend/services/customer_deposit_service.py`, `backend/scripts/titipan_per_pt.py`,
  `backend/tests_mem/test_G5A_T1_titipan_per_pt.py`
- Modify: `backend/services/ar_receipt_service.py` (pembaca/penulis titipan), `backend/services/finance_case_actions.py`,
  `backend/services/payment_variance_service.py`, `backend/services/customer_balance_service.py`,
  `backend/services/advance_report_service.py`, `backend/services/ar_aging_service.py`, `backend/services/ai_cards.py`,
  `backend/routers/ar_receipts.py`, `frontend/src/features/finance/payments/ReceivePaymentModal.jsx`,
  `frontend/src/features/crm/CustomerCardSections.jsx`

**Interfaces:**
- `customer_deposit_service.saldo_dari(customer: dict, entity_id: str) -> float` — titipan PT itu (buku PT + titipan
  lama bila PT = PT pemilik data).
- `per_pt_dari(customer) -> Dict[str, float]`, `sisa_lama(customer) -> float`.
- `await saldo(customer_id, entity_id) -> float`; `await ubah(customer_id, entity_id, delta) -> None` (409 bila kurang).
- `ar_receipt_service.get_deposit_balance(customer_id, entity_id=None)`; `_adjust_deposit(customer_id, delta, entity_id)`
  dan `adjust_deposit(customer_id, delta, entity_id)` — PT wajib (TypeError bila lupa).
- `GET /ar-receipts/deposit?customer_id&entity_id` → `{customer_id, entity_id, deposit_balance, by_entity: [{entity_id,
  label, deposit_balance}]}` (Semua PT: `entity_id: "all"`, `deposit_balance` = null, baris per PT).

**Hitung tangan (uji):** PT A = `ent_ksc` (pemilik data pelanggan), PT B = `pt_uji("G5B")`.
- U1 kwitansi Rp 500.000 di B tanpa pesanan terbuka → titipan B 500.000, A 0; `deposit_balance` 500.000.
- U2 kwitansi di A memakai titipan 100.000 → 400 "Titipan pelanggan di PT ini tidak cukup (tersedia Rp 0)"; tidak ada
  kwitansi, titipan B tetap 500.000.
- U3 pelanggan lama: `deposit_balance` 300.000 tanpa buku PT → A 300.000 (titipan lama), B 0; pakai 100.000 di A → A
  200.000, `deposit_balance` 200.000 (buku PT A tetap kosong — yang berkurang titipan lama).
- U4 batal kwitansi U1 → titipan B 0, `deposit_balance` 0 (lama: 300.000 → tetap; lihat urutan uji).
- U5 kwitansi di A memakai titipan A 50.000 lalu batal → titipan A kembali.

- [ ] **Step 1:** Tulis uji U1–U13 (MERAH: U2 lolos hari ini karena titipan tidak per PT; U11 cermin PT pemilik).
- [ ] **Step 2:** Jalankan `pytest backend/tests_mem/test_G5A_T1_titipan_per_pt.py -n 0` → merah karena sebab itu.
- [ ] **Step 3:** Buat `customer_deposit_service.py`; alihkan `_adjust_deposit`/`get_deposit_balance` + semua pemanggil
  (#1, #4–#8, #10–#13 peta dampak) ke PT dokumen.
- [ ] **Step 4:** Skrip `titipan_per_pt.py` (`--cek` bawaan: per pelanggan titipan lama, PT pemilik, perkiraan asal per PT
  dari kwitansi/pesanan, pelanggan tanpa PT pemilik, tanda "asal ≠ pemilik"; `--apply --sidik` materialisasi; `--batalkan`).
  Uji: `--cek` tidak menulis (sidik koleksi sama), `--apply` idempoten, saldo per PT identik sebelum/sesudah.
- [ ] **Step 5:** Hijau + tetangga dekat (`test_G4B_T1_kelebihan_titipan`, `test_PMT4_titipan_sales`,
  `test_batal_titipan_beri_tahu_finance`, `test_PK15_titipan_biaya_bank`, uji selisih bayar/kasus yang memakai titipan).
- [ ] **Step 6:** Commit `[G5-A] T1 Buku titipan per PT (M1) …`.

## Task 2: Terima titipan + Lapor titipan (JALUR UANG — E6, B3, D1)

**Files:**
- Modify: `backend/services/ar_receipt_service.py`, `backend/routers/ar_receipts.py`,
  `backend/services/payment_report_service.py`, `backend/routers/payment_reports.py`,
  `backend/services/work_desk_service.py` (baris antrean `lapor_bayar` untuk laporan titipan), `backend/idempotency.py`
- Create: `backend/tests_mem/test_G5A_T2_terima_titipan.py`

**Interfaces:**
- `POST /ar-receipts` isian `jadikan_titipan: bool` (bawaan false). Ditolak 400 bila bersama `allocations`,
  `use_deposit_amount > 0`, atau `variance`. Kwitansi: `jadikan_titipan: true`, `allocations: []`, `unapplied_amount =
  amount`, keputusan selisih tidak dibuat.
- B3 titipan: cara bayar bukan tunai + pelaku tanpa `payment_report.decide` (bukan pelaku sistem mutasi) → 409
  `{code: "lapor_titipan", message: …}` sebelum tulisan apa pun.
- `POST /customers/{id}/payment-reports` (`payment_report.create`, pelanggan dalam cakupan, PT aktif) → laporan
  `jenis: "titipan"`, `order_id: ""`; `GET /customers/{id}/payment-reports` (`ar_receipt.view` ∨ `payment_report.decide`
  ∨ `payment_report.create`) → `{items, bisa_lapor, bisa_putuskan}`; Terima/Tolak/lampiran lewat pintu lama
  (`/payment-reports/{id}/…`) dengan pagar pelanggan untuk laporan titipan.
- Daftar kwitansi (`GET /ar-receipts?page…`) baris + `titipan_murni` dan `setor` (`belum_disetor` | `sebagian_disetor` |
  `sudah_disetor` | "" — dari `cash_holdings`, satu kueri per halaman).

- [ ] **Step 1:** Uji MERAH: U1 pelanggan berpesanan terbuka + `jadikan_titipan` → kwitansi tanpa alokasi, titipan +nominal
  (hari ini: FIFO ke pesanan); U2 bersama `allocations`/`use_deposit_amount` → 400; U3 kunci idempotensi sama → satu
  kwitansi; U4 tunai oleh bukan pemegang kas, mode `titipan` → titipan tunai sales (TTP) + titipan pelanggan, kas tidak ada;
  U5 transfer oleh pelaku tanpa `payment_report.decide` → 409 `lapor_titipan`, tanpa kwitansi; U6 Lapor titipan →
  laporan `menunggu` tanpa pesanan, tampil di antrean `lapor_bayar`; U7 Finance Terima → kwitansi `jadikan_titipan`,
  titipan PT laporan +nominal; U8 Tolak → tanpa uang; U9 batal kwitansi titipan → titipan kembali 0; U10 daftar kwitansi
  menandai `belum_disetor` lalu `sudah_disetor` sesudah setoran diterima; U11 Semua PT → 400 (PT wajib).
- [ ] **Step 2:** Implementasi (bendera + B3 titipan + laporan titipan + tanda setor).
- [ ] **Step 3:** Hijau + tetangga (`test_LB3_lapor`, `test_LB4_putus`, `test_G4B_T1_*`, `test_G4B_T2_empat_mata`,
  `test_PMT4_titipan_sales`).
- [ ] **Step 4:** Commit `[G5-A] T2 Terima titipan …`.

## Task 3: Pemeta pihak `party_resolver`

**Files:** Create `backend/services/party_resolver.py`, `backend/tests_mem/test_G5A_T3_pemeta_pihak.py`; Modify
`backend/services/customer_statement_service.py` (memakai pemeta, pembungkus tetap).

**Interfaces:** `await sumber_pelanggan(je, cache) -> dict` (= `_sumber` lama), `await customer_of_journal(je, cache) ->
str`, `await sumber_pemasok(je, cache) -> {supplier_id, doc_type, doc_number, doc_id, trace_type, reversal?}`, `await
supplier_of_journal(je, cache) -> str`, `await siapkan(journals, cache, pihak)`.
Pemetaan pemasok: `vendor_bill`(+pembalik) → tagihan; kas `ref_type` `vendor_bill`/`ap_advance` → tagihan;
`contra_bon` → kontrabon; `finance_case` (kas & jurnal) → kasus; `contra_bon_deduction` → kontrabon; `purchase_return`
→ retur beli; `landed_cost`/kas `landed_cost_voucher` → voucher (pemasok voucher); `ap_variance_writeoff` → tagihan;
pembalik mengikuti jurnal asal; jurnal reklas `pindah_uang_muka_pemasok` → "" (campuran, bukan satu pemasok).

- [ ] **Step 1:** Uji MERAH (modul belum ada): per jenis jurnal pelanggan & pemasok, pembalik ikut asal, manual → "".
- [ ] **Step 2:** Pindahkan + tambah pemetaan pemasok. Rekening koran lama identik (uji U4: jawaban sebelum = sesudah).
- [ ] **Step 3:** Commit `[G5-A] T3 Pemeta pihak …`.

## Task 4: Rekening koran gabungan pelanggan (E5)

**Files:** Create `backend/services/party_statement_service.py` (bagian pelanggan), `backend/tests_mem/test_G5A_T4_rk_gabungan.py`;
Modify `backend/routers/credit_desk.py` (rute), `backend/nominal_registry.py`, `backend/services/doc_print_inventory.py`,
`docs/dokumen/INVENTARIS_JENIS_DOKUMEN.md` (bangkitan).

**Interfaces:** `GET /customers/{id}/statement/combined?entity_id&from&to` (`IZIN_RK` + `can_access_customer`; Semua PT
→ 400) → `{customer, entity, from, to, opening: {piutang, titipan, bersih}, rows: [{date, doc_label, doc_number, doc_id,
trace_type, description, piutang, titipan, bersih, je_id, je_number}], closing: {…}, penalties: {…}}`; `piutang` = debit −
kredit akun piutang; `titipan` = kredit − debit akun titipan & saldo kredit; `bersih` = saldo piutang − saldo titipan.
`GET …/statement/combined.pdf` (+ `document.print`).

**Hitung tangan (uji U1):** SO 1.000.000 (tanpa PPN). DP 300.000 sebelum kirim (Dr kas / Cr 2-1400) → piutang 0, titipan
+300.000, bersih −300.000. Kirim (Dr 1-1200 1.000.000 / Cr pendapatan) → piutang +1.000.000, bersih 700.000. Reklas uang
muka (Dr 2-1400 300.000 / Cr 1-1200 300.000) → piutang −300.000, titipan −300.000, bersih 700.000. Kwitansi 400.000 →
piutang −400.000, bersih 300.000. Titipan tanpa SO 200.000 (E6) → titipan +200.000, bersih 100.000. Pakai titipan 100.000
untuk sisa pesanan (Dr 2-1400 / Cr 1-1200) → piutang −100.000, titipan −100.000, bersih 100.000. Akhir: piutang 200.000,
titipan 100.000, bersih 100.000.

- [ ] **Step 1:** Uji MERAH (rute 404): U1 hitung tangan, U2 saldo awal melintasi batas tanggal, U3 PT terpisah, U4 Semua
  PT → 400, U5 PDF/`format=html` + `document.print`, U6 tanpa izin → 403.
- [ ] **Step 2:** Implementasi; registri nominal (`piutang_pesanan`); inventaris cetak.
- [ ] **Step 3:** Commit `[G5-A] T4 Rekening koran gabungan pelanggan …`.

## Task 5: Rekening koran pemasok (E5)

**Files:** Modify `backend/services/party_statement_service.py` (bagian pemasok), `backend/routers/suppliers.py` atau
router kartu pemasok (`backend/routers/supplier_card_lists.py`), `backend/nominal_registry.py`; Create
`backend/tests_mem/test_G5A_T5_rk_pemasok.py`.

**Interfaces:** `GET /suppliers/{id}/statement?entity_id&from&to` (`vendor_bill.view`; Semua PT → 400) → `{supplier,
entity, from, to, opening: {hutang, uang_muka, bersih}, rows: [{…, hutang, uang_muka, bersih}], closing}`; `hutang` =
kredit − debit akun hutang; `uang_muka` = debit − kredit akun uang muka pemasok; `bersih` = hutang − uang muka.
`GET …/statement.pdf`.

**Hitung tangan (U1):** tagihan 1.000.000 → hutang 1.000.000, bersih 1.000.000; bayar 1.200.000 (lebih 200.000 → uang
muka `ap_advance` Dr 1-1400) → hutang 0, uang muka 200.000, bersih −200.000.

- [ ] **Step 1:** Uji MERAH: U1 hitung tangan, U2 PT lain tidak ikut, U3 sesudah pindah saldo B4 (reklas 1-1400 →
  1-1410) saldo akhir sama, U4 Semua PT → 400, U5 PDF.
- [ ] **Step 2:** Implementasi + registri nominal (`kartu_hutang`).
- [ ] **Step 3:** Commit `[G5-A] T5 Rekening koran pemasok …`.

## Task 6: Posisi bersih kepala kartu + satu kartu pemasok

**Files:** Modify `backend/services/party_statement_service.py`, `backend/routers/credit_desk.py`,
`backend/routers/supplier_card_lists.py`, `backend/services/party_card.py`, `backend/nominal_registry.py`; Create
`backend/tests_mem/test_G5A_T6_posisi_bersih.py`.

**Interfaces:**
- `GET /customers/{id}/net-position` (`payment_plan.view` ∨ `credit_profile.view` + cakupan) → `{single_entity,
  entity_id, by_entity: [{entity_id, label, piutang, uang_muka_pesanan, titipan, saldo_kredit, titipan_total, bersih,
  kalimat}]}`; tanpa `ar_receipt.view` → `uang_muka_pesanan`/`titipan`/`saldo_kredit`/`titipan_total`/`bersih` = "••••".
- `GET /suppliers/{id}/net-position` (`vendor_bill.view`) → per PT `{hutang, nota_debit, uang_muka, potongan, bersih,
  overdue, kalimat}`.
- `/suppliers/{id}/360` + `vendor_kind` (bawaan `produk`); `sections_allowed` tanpa `retur`, `po_biaya`, `penerimaan` bila
  `non_produk`; + `rekening_koran` (`vendor_bill.view`).

- [ ] **Step 1:** Uji MERAH: U1 posisi bersih pelanggan = saldo akhir rekening koran gabungan (data bersih, satu PT);
  U2 Semua PT = baris per PT tanpa jumlah; U3 tanpa `ar_receipt.view` → komponen "••••"; U4 pemasok bersih = hutang −
  nota debit − uang muka = saldo akhir rekening koran pemasok; U5 `vendor_kind` non_produk menyaring bagian.
- [ ] **Step 2:** Implementasi.
- [ ] **Step 3:** Commit `[G5-A] T6 Posisi bersih …`.

## Task 7: Layar kartu

**Files:** Modify `frontend/src/features/crm/CustomerCardSections.jsx`, `Customer360Panel.jsx`, `CustomerStatementTab.jsx`,
`frontend/src/features/finance/payments/ReceivePaymentModal.jsx`, `frontend/src/features/orders/payReport/*`,
`frontend/src/features/desks/PayReportQueuePanel.jsx`, `frontend/src/features/purchasing/Supplier360Panel.jsx`; Create
`frontend/src/features/purchasing/SupplierStatementTab.jsx`, uji jest `frontend/src/features/__tests__/g5aKartuBagian2.test.js`.

- [ ] **Step 1:** Jest MERAH: kepala pelanggan menampilkan "Posisi bersih" + kalimat, Semua PT baris per PT; tombol
  "Terima titipan" (mati di Semua PT dengan `TEKS_PILIH_PT`); modal mode titipan mengirim `jadikan_titipan` tanpa alokasi;
  transfer oleh bukan pemutus membuka Lapor titipan; daftar kwitansi menulis "Belum disetor"; titipan per PT dibaca dengan
  `entity_id`; rekening koran gabungan berkolom Piutang · Titipan & kredit · Posisi bersih; kartu pemasok kepala posisi
  bersih + bagian Rekening koran; bagian non-produk.
- [ ] **Step 2:** Implementasi; penjaga `verify_ui_standard`, `verify_custom_modals`, `verify_entity_label` tanpa baris baru.
- [ ] **Step 3:** Commit `[G5-A] T7 Layar kartu …`.

## Task 8: Dokumen & penjaga

**Files:** `ENTITY_REGISTRY.md` (`customers.titipan_per_pt`, `titipan_rev`, `ar_receipts.jadikan_titipan`,
`payment_reports.jenis`), `docs/KN_32_GLOSARIUM_BAHASA_ANTARMUKA.md` (M6), `memory/PRD.md`, penjaga terkait
(`verify_role_gate_api`, `verify_config_convention`, G3-C T4/T6, G3-D).

- [ ] **Step 1:** Perbarui dokumen; jalankan penjaga; commit `[G5-A] T8 Dokumen …`.

## Putaran perbaikan 2 — dua ember titipan terlacak (keputusan lead, 30 Nov)

Masalah R1: `menunggu` dihitung ulang dari kwitansi ber-`unapplied_amount` dengan aturan HARI INI — tidak melacak konsumsi
dan menilai ulang kwitansi lama saat pengaturan berubah ("kunci hantu", probe Q1a/Q1b); cek siap → pakai tidak satu tulisan
(Q3); uang muka pesanan yang dipindah ke titipan kehilangan asal (Q2).

**Data (dokumen pelanggan, satu versi `titipan_rev`):**
* `titipan_per_pt.{PT}` (+ titipan lama di PT pemilik) = jumlah kedua ember PT itu (tetap).
* `titipan_menunggu.{PT}.{id kwitansi asal}` = `{nominal, sebab, sejak, nomor, sumber}` — ember MENUNGGU per kwitansi asal.
* `siap` PT = jumlah PT − Σ menunggu efektif PT (angka, dibaca dari dokumen yang sama → dicek di tulisan bersyarat yang
  sama). Data lama tanpa entri = seluruhnya siap (perilaku hari ini, tanpa menulis).

**Masuk ember (penulis satu pintu `customer_deposit_service.ubah(..., menunggu=entri)`):** sisa kwitansi uang baru
(`amount − applied_total`, uang baru dialokasikan lebih dulu) menjadi entri bila kwitansinya DINILAI SAAT DIBUAT belum pasti:
tunai titipan sales (`cash_holding_id`) kecuali PT `tercatat` + `finance.tunai_belum_disetor_dihitung`; giro/cek belum
terverifikasi (semua dasar); non-tunai belum terverifikasi di PT `terverifikasi`. Kwitansi dari mutasi bank (`bank_line_id`)
= pasti. Uang muka pesanan yang dipindah ke titipan (batal/kedaluwarsa, tutup sisa) membawa kepastian baris `kas` pesanan
per kwitansi asal (rumus `dispatch_payment_gate._kwitansi_kas` + giro): bagian belum pasti = min(nominal dipindah, Σ baris
kas kwitansi belum pasti), dibebankan per kwitansi asal URUT BARIS kas pesanan (R3 M3 — dipilih urutan, bukan
proporsional; disimpan per entri di `uang_muka.{pesanan}`). Bila kwitansi asal yang dibebani DIBATALKAN, bagian uang
mukanya dialihkan (`alihkan_uang_muka`, langkah pembatalan sebelum titipannya ditarik, tulisan bersyarat yang sama) ke
kwitansi belum pasti lain pesanan yang sama sebatas kas kwitansi itu di pesanan dikurangi yang sudah dibebankan
kepadanya; sisa yang tidak bersandar kwitansi belum pasti mana pun dilepas (sandarannya uang pasti). Jadi membatalkan
satu kwitansi tidak membuat bagian kwitansi belum pasti lain menjadi siap.

**Nilai efektif entri (dibaca saat menghitung, idempoten):** kwitansi batal / tidak ada → 0; titipan tunai `disetor` → 0,
`dipegang`/`sebagian` → min(nominal, sisa belum disetor), titipan `batal` atau dokumen titipan hilang → NOMINAL
(gagal-tertutup — R3 M4: titipan menjadi `batal` di langkah pertama pembatalan kwitansi, sebelum entrinya dicabut di
tulisan penarikan titipan, jadi tidak ada jendela siap palsu; sesudah kwitansi berstatus batal nilainya 0); non-tunai
`bank_verified` → 0, selain itu nominal. Pengaturan dasar bayar TIDAK dibaca ulang (kepastian dinilai saat uang masuk).

**Peristiwa kepastian (idempoten, `customer_deposit_service.rapikan`):** setoran tunai diterima (`terima_setoran`) dan
kwitansi cocok mutasi bank / giro cair (`bank_recon_service.sinkron_verifikasi_kwitansi`) → entri bernilai efektif 0
dihapus, yang menyusut diperkecil; nominal yang dilepas dicatat di kwitansi (`titipan_dilepas`).
**Kebalikan:** tautan mutasi dilepas (`bank_verified` kembali false) → entri dipasang lagi sebesar min(nominal yang dulu
dilepas, siap sekarang) (`kunci_ulang`); bagian yang sudah terpakai tidak bisa ditarik — dicatat di kwitansi
(`titipan_kunci_ulang.kurang`), jejak audit, dan Finance diberi tahu (R3 M1: pemberitahuan `titipan_kunci_ulang_kurang` ke
pemegang izin Meja Finance di PT itu, alamat per orang; teks menyebut pelanggan, PT, kwitansi, nominal kurang). R3 I-1 —
`kunci_ulang` juga menangani entri yang belum dirapikan (diminta = dilepas + efektif sekarang; dikunci = min(diminta,
titipan PT − Σ efektif entri lain)), dan tarik lewat `cabut` dilantai titipan PT. Giro ditolak = kwitansi dibatalkan → entri dicabut di tulisan yang
sama dengan penarikan titipannya (`ubah(..., cabut=id)`). Setoran yang sudah diterima tidak bisa dibatalkan di sistem (tidak
ada kebalikan).

**Pemakaian** (kwitansi pakai titipan + F1, keputusan selisih alokasikan/kembalikan, kasus, pembatalan kwitansi yang
menarik kelebihannya) = `ubah(−)` bersyarat `titipan_rev` dengan batas `siap` (+ entri yang dicabut) — dua pemakaian
bersamaan tidak bisa memakan ember menunggu (Q3). Eksposur kredit & tampilan siap/menunggu membaca kedua ember.

**Data lama:** skrip `titipan_per_pt.py --cek` melaporkan titipan lama yang asalnya belum pasti menurut keadaan kwitansi
hari ini (perkiraan, baca-saja, H3); tidak ada `--apply` untuk ini.

**Pagar catat ganda diperluas (Q4/Q6):** setiap kwitansi non-tunai yang bukan dari laporan (manual, Terima titipan, dari
mutasi) untuk pelanggan dengan Lapor titipan menunggu yang cocok → 409 "… Terima laporan itu dulu bila uangnya sah …";
Terima Lapor titipan (tanpa mutasi) saat sudah ada kwitansi dari mutasi bank yang cocok → 409 berarah (jalan keluar: Terima
bersama mutasinya sendiri, atau Tolak). Cocok = pelanggan & PT sama, nominal < `bank.kwitansi_otomatis_selisih_rp`, tanggal
dalam `bank.date_window_days`; layar memakai daftar cocok dari server (aturan yang sama).
