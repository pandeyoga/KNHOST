# G1-D Makloon cepat (MK-0): pagar batal tagihan jasa, estimasi beruntun, "akan datang" SPK Sebagian, rumus mundur — Rencana Kerja

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Empat cacat makloon yang berjalan setiap hari ditutup tanpa keputusan baru: (1) tagihan jasa makloon tidak bisa
lagi dibatalkan dari Hutang › Tagihan sehingga GR/IR SPK tidak menggantung (jalur uang); (2) estimasi hasil langkah
sesudahnya dan `forecast` SPK ikut diperbarui beruntun; (3) SPK "Sebagian" tetap tampil di "barang akan datang" dengan
sisa belum diterima dan ETA bila datanya ada; (4) rencana SPK dari rute menghitung qty bahan dengan rumus maju yang sama
(GSM × lebar, kg ↔ yard) dan menandai jelas bila GSM/lebar kosong.

**Architecture:** Tidak ada koleksi, akun, izin, atau pengaturan baru. N9-01 = pagar di satu fungsi
`makloon_ap_service.alasan_tolak_batal(bill)` yang dipanggil `POST /vendor-bills/{id}/cancel` (bukan pembalikan: alasan
di Task 1). N10-01 = `_reestimate_next` menjadi beruntun sampai langkah terakhir yang masih `pending`, dipanggil juga saat
qty kirim ≠ rencana; `forecast` dibangun ulang di `_recompute_status_and_costing`. N10-02 = `RUNNING_MKO_STATUSES` memuat
`partially_received`; ETA dari satu pembantu di `makloon_order_service` (tenggat tersimpan > tanggal dokumen > perkiraan
lead time kontrak/mitra). N12-02 = `estimate_output` mengembalikan `factor` (hasil per 1 satuan bahan, tanpa
pembulatan); `plan_makloon` memanggil mesin maju per langkah dengan parameter yang diselesaikan oleh pembantu yang SAMA
dengan `create_makloon_order`, lalu membagi mundur.

**Tech Stack:** FastAPI + Motor, pytest `backend/tests_mem` (mongomock, `-n 0`); React 18 (satu catatan peringatan di
Wizard Order Makloon).

**Spec:** `docs/audit/permintaan-pemilik-2026-11-29/15_wip_makloon_rantai.md` §2.3 (N9-01), §3.2 (N10-01, N10-02),
§5.2 (N12-02), §7 baris MK-0 — analisis di `e116d76`, dicek ulang di BASIS `e404d13`. Keputusan pemilik:
`docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md` §O9–O12 (semua usul disetujui). Riwayat:
`docs/reviews/2026-11-13/hasil/MP-T*.md`.

**Cek ulang di HEAD `e404d13`** (semua masih berlaku):
- N9-01 — `backend/routers/vendor_bills.py:803` penjaga W2-004 hanya untuk `status == "posted"`; `awaiting_invoice` lolos ke
  `status: cancelled` tanpa jurnal pembalik (`:813` hanya bila `posted`). Jurnal `subcon_service` Dr 1-1350 / Cr 2-1150 sudah
  lahir saat terima (`gl_service.py:2381-2391`). Sesudahnya `match_invoice` menolak (`makloon_ap_service.py:113`), baris
  GR/IR SPK kehilangan "menunggu faktur" (`grir_service.py:152`) tetapi sisanya menetap. Layar tidak menampilkan tombol batal
  untuk `awaiting_invoice` (`VendorBillDetailPanel.jsx:206-236`), jadi celahnya di API.
- N10-01 — `makloon_order_service.py:945-978` hanya langkah `seq + 1`; `forecast` hanya ditulis di `:673-674`. Jalur estimasi
  ulang untuk metode `unknown` memanggil `compute_forecast` dengan yield 1 (`:970-975`) = 1:1 diam-diam lintas satuan.
  `issue_step` menskalakan estimasi langkah itu saja (`makloon_issue_rolls.apply_issue_qty`), langkah sesudahnya tidak.
- N10-02 — `stock_figures.py:346` `RUNNING_MKO_STATUSES = ["in_process"]`; ETA membaca `expected_date`/`due_date` yang tidak
  pernah diisi SPK.
- N12-02 — `product_route_service.py:444-461` `_step_factor` = yield resep × (1 − susut) atau 1, tanpa konversi satuan;
  `create_makloon_order` justru memakai GSM/lebar dan tidak memakai yield resep (PS-03), jadi rencana dan SPK tidak sepakat.

## Global Constraints

- Bahasa Indonesia untuk pesan, komentar, commit; LF; tidak ada nama model di berkas.
- Wewenang hanya dari izin (tidak ada izin baru); nilai aturan = pengaturan (tidak ada nilai aturan baru: lead time =
  data master kontrak/mitra yang sudah ada; 0,95 tetap untuk G2-D).
- Tidak ada akun/arah jurnal baru, tidak ada jurnal baru (pagar, bukan pembalikan). Data nyata: hanya skrip mode lapor.
- Wilayah: `makloon_*`, `product_route_service.py`, `stock_figures.py` (hanya cabang makloon di `incoming_rows`),
  `vendor_bills.py` (pagar batal), layar makloon (`MakloonWizard.jsx`). Tidak menyentuh fungsi nilai stok (jalur C).
- Uji hemat: berkas uji terkait + tetangga dekat (`test_MPT2`, `test_MPT4b`, `test_MPT1`, `test_PK18`), `-n 0`.
- Desain tidak menghalangi paket berikutnya: G5-D (rumus per tahap/artikel/mitra) cukup mengganti pembantu
  `resolve_shrink_yield`; G4-D/MK-4 (tenggat langkah) cukup mengisi `steps[].due_date`, yang sudah dibaca lebih dulu oleh
  ETA; G2-D (0,95 → pengaturan) tidak tersentuh.

## Review Focus

- Task 1 (uang): pagar menolak SEMUA tagihan `makloon_service` di pintu batal generik; status, jurnal, dan baris GR/IR SPK
  tidak berubah; pencocokan faktur dan ulang posting sesudahnya tetap tunggal.
- Task 2: estimasi beruntun tidak menyentuh langkah yang sudah dikirim/diterima; metode `unknown` tidak lagi 1:1.
- Task 4: SPK yang dibuat dari rencana menghasilkan estimasi akhir ≥ target (selisih ≤ pembulatan); rencana tanpa GSM tidak
  mengarang qty.

## Peta dampak

| Fitur / data | Status | Perubahan | Uji |
|---|---|---|---|
| Hutang › Tagihan, batal (`POST /vendor-bills/{id}/cancel`) | ikut berubah | Tolak `makloon_service` status apa pun (pesan menunjuk Order Makloon) | T1-U1, U2 |
| Order Makloon › cocokkan faktur (`match_invoice`) | cukup diverifikasi | Tetap jalan sesudah batal ditolak | T1-U2 |
| Hutang › GR/IR per SPK (`grir_service._makloon_rows`) | cukup diverifikasi | Sisa = buku besar sebelum/sesudah | T1-U2 |
| Posting Gagal › ulang `makloon_step` | cukup diverifikasi | Tidak menggandakan jurnal | T1-U2 |
| Klaim potong bon (`makloon_claim_service`) | cukup diverifikasi | Jalur koreksi yang ditunjuk pesan; tidak berubah | uji MP-T4b lama |
| Data lama (tagihan sudah telanjur dibatalkan) | ikut berubah (lapor saja, H3) | Skrip baca-saja daftar tagihan + sisa GR/IR SPK | T1-U3 |
| Terima / catat jasa / teruskan / kirim langkah | ikut berubah | Estimasi beruntun sampai langkah `pending` terakhir; kirim beda qty juga beruntun | T2-U1, U2 |
| `forecast` SPK: daftar Order Makloon "est. hasil", rincian "Est. output", buku bahan makloon, Pesanan Khusus, Penjualan P04 | ikut berubah (otomatis, membaca `forecast`) | Dibangun ulang tiap hitung ulang | T2-U1 |
| Selisih & klaim penerimaan langkah N+2 (`evaluate_variance`) | ikut berubah (membaik) | Dibandingkan dengan estimasi beruntun, bukan rencana awal → klaim palsu berkurang | T2-U1 (estimasi langkah 3) |
| Skor mitra (yield realisasi `makloon_service`) | cukup diverifikasi | Memakai `expected_output_qty` langkah diterima (kini beruntun) | — |
| PR → SPK (`pr_sourcing_service` `covered_qty`) | tidak terdampak | Membaca `forecast` sesaat setelah dibuat (nilai sama) | uji MP-T2 U5 |
| "Barang akan datang" / rincian stok / Ketersediaan | ikut berubah | SPK `partially_received` masuk, qty = estimasi akhir − diterima, ETA + dasar ETA | T3-U1, U2 |
| ATP (`atp_pair`) | tidak terdampak | Baris makloon `in_atp: False` | T3-U1 |
| Mitra 360 jumlah order terbuka (`makloon_service`) | ikut berubah | `partially_received` dihitung terbuka | T3-U3 |
| Meja MD antrean `makloon_jalan` | tidak terdampak | Sudah memuat `partially_received` | — |
| Rencana SPK dari rute (`plan-from-route`), prefill PR (jalur rute) | ikut berubah | Rumus maju dibalik; GSM kosong → `material_qty: null` + peringatan | T4-U1…U3, MP-T2 U1/U5 |
| Prefill PR jalur resep tunggal (`pr_sourcing_service.makloon_prefill` fallback) | di luar wilayah — dicatat | Rumus lama yield × (1 − susut) tanpa konversi satuan tetap ada | — (kekhawatiran di laporan) |
| Pratinjau langkah Wizard (`estimate_step_preview`) | di luar butir — dicatat | Tidak memakai susut resep & yield kontrak (beda dari simpan) | — (kekhawatiran di laporan) |
| Wizard Order Makloon (isi dari rute) | ikut berubah | Catatan peringatan bila qty bahan tidak terhitung | uji jest wizard tidak ada; penjaga UI |
| Visibilitas nominal (07) | tidak terdampak | Tidak ada kolom uang baru | — |

---

### Task 1: N9-01 — pagar batal tagihan jasa makloon (jalur uang)

**Pilihan:** pagar (tolak + tunjuk jalur koreksi), bukan batal-dengan-pembalikan. Alasan: nilai jasa sudah diserap ke biaya
roll hasil saat diterima (Dr 1-1300 / Cr 1-1350 sebesar bahan + jasa) dan roll bisa sudah diteruskan, dipotong, atau
terjual. Membalik GR/IR saja (Dr 2-1150 / Cr 1-1350) membuat 1-1350 tidak sejalan dengan roll; pembalikan yang benar
harus membagi nilai menurut keadaan roll — persis yang sudah dikerjakan klaim potong bon (`claim_split`). Jadi pintu
generik ditolak dan pesannya menunjuk dua jalur yang sudah ada: cocokkan faktur (nilai sama) atau klaim potong bon
(kurangi nilai), keduanya di Order Makloon.

**Files:** `backend/services/makloon_ap_service.py` (fungsi baru), `backend/routers/vendor_bills.py` (pagar memanggil
fungsi itu), `scripts/cek_data_2026_11_29_mk0_tagihan_makloon_batal.py` (baru, baca-saja),
`backend/tests_mem/test_MK0_makloon_cepat.py` (baru).

**Interfaces:**
- `makloon_ap_service.alasan_tolak_batal(bill) -> str` — "" bila boleh; pesan 409 bila `bill_type == "makloon_service"`.
- Skrip: `async def cari(db) -> list[dict]` (tagihan `makloon_service` `cancelled` yang punya jurnal `subcon_service` aktif
  tanpa pembalik dan tanpa `subcon_service_invoice`; per baris: PT, nomor, SPK, langkah, nilai, sisa GR/IR SPK).

- [x] U1 MERAH: tagihan `awaiting_invoice` (dari "Catat Jasa" lewat API) → `POST /vendor-bills/{id}/cancel` → 409 pesan
  menyebut "Order Makloon" dan "klaim potong bon"; status tetap `awaiting_invoice`; jurnal `subcon_service` 1 aktif.
- [x] U2 MERAH: sesudah U1 — GR/IR per SPK sisa = nilai jasa, Σ sisa + tak terhubung = saldo buku besar; ulang posting
  `makloon_step` → tetap 1 jurnal; cocokkan faktur → `posted`, sisa 0; batal lagi → 409; cocokkan ulang → 409.
- [x] U3: skrip lapor menemukan tagihan batal yang menggantung (fixture), tidak melaporkan yang menunggu faktur atau yang
  sudah dibalik.
- [x] Implementasi → HIJAU; uji tetangga `test_MPT4b`, `test_PK18` (U5b).
- [x] Commit `[G1-d-makloon-cepat] T1 …`.

### Task 2: N10-01 — estimasi beruntun + `forecast`

**Files:** `backend/services/makloon_order_service.py`, `backend/tests_mem/test_MK0_makloon_cepat.py`, `ENTITY_REGISTRY.md`.

**Interfaces:**
- `_reestimate_step(step, input_qty)` (isi lama `_reestimate_next` untuk satu langkah). Metode `unknown`: rumus resep yang
  tersimpan di langkah (`steps[].formula`, diisi saat dibuat) atau skala dari rencana (qty baru ÷ qty lama), tidak 1:1.
- `_reestimate_next(order, seq, actual_out)` — berulang ke langkah `seq+1, seq+2, …` selama `status == "pending"`.
- `_refresh_forecast(order)` — `expected_finished_qty` = estimasi langkah terakhir, `expected_byproduct_qty` = Σ,
  `explain`, `based_on_step` (langkah diterima terakhir, 0 = rencana); dipanggil `_recompute_status_and_costing`.
- `issue_step`: bila qty kirim ≠ rencana → beruntun dari langkah itu + `_refresh_forecast`.

- [x] U1 MERAH: SPK 3 langkah (benang kg → tenun → greige yd → PFD → celup → jadi, GSM 120 × 1,5 m), langkah 1 hasil 8 %
  di bawah estimasi → estimasi langkah 2 dan 3 turun ±8 %, `forecast.expected_finished_qty` = estimasi langkah 3, daftar SPK
  memuat angka baru.
- [x] U2 MERAH: kirim langkah 1 dengan qty dokumen lebih kecil dari rencana → estimasi langkah 2 dan 3 + `forecast` ikut.
- [x] U3 MERAH: langkah tanpa GSM (metode `unknown`) tidak menjadi 1:1 saat dihitung ulang.
- [x] Implementasi → HIJAU; tetangga `test_MPT2`, `test_MPT4b`.
- [x] Commit `[G1-d-makloon-cepat] T2 …`.

### Task 3: N10-02 — SPK "Sebagian" di "barang akan datang" + ETA

**Files:** `backend/services/stock_figures.py` (cabang makloon `incoming_rows` saja), `backend/services/makloon_order_service.py`
(pembantu ETA), `backend/services/makloon_service.py` (status terbuka), `backend/tests_mem/test_MK0_makloon_cepat.py`.

**Interfaces:**
- `RUNNING_MKO_STATUSES = ["in_process", "partially_received"]`.
- `makloon_order_service.perkiraan_tiba(order, lead_by_step, today) -> (eta, dasar)`: `steps[-1].due_date` ("tenggat",
  diisi MK-4 nanti) > `expected_date`/`due_date` SPK ("dokumen") > hari kirim langkah berjalan (atau hari ini bila belum
  dikirim) + Σ lead time langkah tersisa ("perkiraan lead time"; lead time = langkah > kontrak > mitra; satu langkah tanpa
  lead time → tanpa ETA). `lead_time_map(orders)` memuat kontrak & mitra dalam dua kueri.
- Baris "akan datang" makloon menambah `eta_basis`.

- [x] U1 MERAH: SPK yang langkah 1-nya diterima (status `partially_received`) muncul di `incoming_rows` dengan qty =
  estimasi akhir (beruntun) dan tidak masuk ATP.
- [x] U2 MERAH: ETA = tanggal kirim + Σ lead time; satu langkah tanpa lead time → ETA kosong; tenggat tersimpan menang.
- [x] U3 MERAH: Mitra 360 menghitung SPK `partially_received` sebagai order terbuka.
- [x] Implementasi → HIJAU. Commit `[G1-d-makloon-cepat] T3 …`.

### Task 4: N12-02 — rumus mundur rute = kebalikan rumus maju

**Files:** `backend/services/makloon_calc_service.py` (`factor`), `backend/services/makloon_order_service.py`
(`resolve_step_contract`, `resolve_shrink_yield`, `step_forward_estimate`; `create_makloon_order` memakai dua pembantu
pertama tanpa mengubah perilaku), `backend/services/product_route_service.py` (`plan_makloon`),
`frontend/src/features/purchasing/makloon/MakloonWizard.jsx` (catatan peringatan), `backend/tests_mem/test_MPT2_spk_dari_rute.py`
(U1/U5: harapan 100 → 95, hitungan tangan di komentar), `backend/tests_mem/test_MK0_makloon_cepat.py`.

**Interfaces:**
- `estimate_output(...)["factor"]` — hasil per 1 satuan bahan (gsm: kg/satuan bahan × (1 − susut) ÷ kg/satuan hasil;
  yield: yield × (1 − susut); satuan sama: 1 − susut; tanpa ubah kain: 1; tidak bisa: 0).
- `plan_makloon` mengembalikan tambahan `warnings[]`, `qty_ready` (bool); `payload.material_qty = None` bila ada langkah
  yang tidak bisa dihitung; `payload.steps[].estimate_method`.

- [x] U1 MERAH: rute benang (kg) → greige → PFD → jadi (GSM 120 × 1,5 m, susut kontrak 3 %/2 %/4 %), target 5.000 yd →
  bahan 901,80 kg (hitungan tangan di uji; rumus lama 5.478,93).
- [x] U2 MERAH: SPK dibuat dari payload rencana → `forecast.expected_finished_qty` ∈ [5.000; 5.000,2].
- [x] U3 MERAH: greige tanpa gramasi/lebar → `ready` tetap, `qty_ready=false`, `material_qty=null`, peringatan menyebut
  SKU dan "gramasi/lebar".
- [x] Ubah harapan MP-T2 U1/U5 (100 → 95) dengan alasan: mesin maju tidak memakai yield resep (PS-03), SPK 100 yd memberi
  estimasi 100 yd, bukan 95; rencana harus sepakat dengan SPK.
- [x] Wizard: tampilkan `warnings` di bawah catatan rute. Penjaga `verify_ui_standard.py` tidak menambah baris untuk berkas ini.
- [x] Implementasi → HIJAU; tetangga `test_MPT1`, `test_MPT2`, `test_MPT3`.
- [x] Commit `[G1-d-makloon-cepat] T4 …`.

### Task 5: Laporan

- [x] Uji terkait sekali lagi pada pohon akhir; tulis laporan scratchpad `g1/d-report.md` (commit, tabel butir, peta dampak,
  hitungan tangan jurnal T1, uji, kekhawatiran).

## Catatan pelaksanaan (29 Nov)

- Tambahan di luar rencana awal, semuanya dari peta dampak: skrip lapor `scripts/cek_data_2026_11_29_mk0_estimasi_spk_berjalan.py`
  (pembangun ulang `forecast` untuk SPK yang berjalan saat kode dipasang, baca saja — H3); `pr_sourcing_service.realize_to_makloon`
  menolak rencana rute tanpa qty bahan dengan pesan jelas (3 baris, di luar wilayah jalur); Wizard menampilkan peringatan juga
  untuk prefill baris PR; uji jest `makloonWizardPeringatanRute`.
- `receive_step` utuh tidak bisa dijalankan di database tiruan (array filters); T2/T3 memakai ekor `receive_step` pada tingkat
  fungsi + pemeriksaan urutan panggilan (T2-U4). Uji lapis A (MongoDB asli) belum ditulis/dijalankan.
