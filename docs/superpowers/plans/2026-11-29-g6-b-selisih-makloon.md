# G6-B — MK-2 selisih faktur jasa makloon, susut abnormal, kiriman sebagian — rencana rinci

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Faktur mitra makloon yang nilainya berbeda dari nilai jasa yang diterima tidak lagi macet: selisih dalam toleransi
PT dicocokkan otomatis, di atasnya diajukan dan diputus pemegang izin; selisih menambah/mengurangi nilai kain yang masih ada
dan bagian yang sudah keluar ke akun selisih (O9-2 b). Susut di atas toleransi yang diterima tanpa klaim bisa dibebankan
(O9-5). Kiriman hasil sebagian bisa langsung menjadi stok bernilai dan bertagihan per kiriman (O9-4). Rekonsiliasi MK-1
(WIP 1-1350, GR/IR 2-1150) tetap cocok.

**Architecture:** Semua jurnal baru masuk resep satu langkah `posting_registry.post_makloon_step` (pintu tahan-gagal
`durable_makloon_step`, jenis Posting Gagal `makloon_step`), jadi ulang dari panel menerbitkan yang kurang tepat sekali.
Pembagian nilai ke roll hasil memakai SATU fungsi `makloon_ap_service.bagi_nilai` (generalisasi `claim_split`: arah naik
untuk selisih faktur, turun untuk klaim & susut). Keputusan dan pembagian dipotret di dokumen (tagihan / klaim / kiriman)
sebelum efek; jurnal dan ubahan biaya roll diturunkan dari potret itu (idempoten per rujukan). Kiriman sebagian per
kiriman = layanan baru `makloon_kiriman_service` (konsumsi bahan proporsional, roll hasil, tagihan jasa per kiriman);
penerimaan akhir menyelesaikan sisa.

**Tech Stack:** FastAPI + Motor (uji mongomock `backend/tests_mem`), React (CRA/craco, jest).

**Spec:** `docs/audit/permintaan-pemilik-2026-11-29/15_wip_makloon_rantai.md` §2 (N9-02, N9-05, N9-06, N9-10, usulan §2.5-2/5/6,
peta dampak §2.4, catatan §2.6); `…/00_RINGKASAN_GAP.md` §(e) baris 11b; keputusan
`docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md` §O9 (O9-2 "(b), dengan toleransi otomatis per PT (mis. 0,5 %); di
atasnya perlu persetujuan", O9-4 "Ya", O9-5 "Beban kerugian (bisa diubah per PT)", O9-7 "Tetap seperti sekarang"); jawaban
pemilik §O "semua usul disetujui".

## Cek ulang di HEAD (`f493d9e`)

| Butir | Di HEAD | Sikap |
|---|---|---|
| N9-02 faktur ≠ nilai diterima | `makloon_ap_service.match_invoice` menolak selisih > Rp 1 (400) | dikerjakan T2–T3 |
| N9-05 susut abnormal | `approve_claim` `terima_catatan` tanpa jurnal; susut terserap ke biaya roll | dikerjakan T4 |
| N9-06 kiriman sebagian | `goods_receipt_close_service._post_mko` menahan kiriman (`partial_receipts`, tanpa roll/nilai/tagihan) | dikerjakan T5 |
| N9-10 selisih harga benang di faktur PO | ke `pembelian.selisih_harga` (PK-28), nilai benang di mitra tidak berubah | **tidak berlaku — O9-7 "tetap seperti sekarang"**; uji pembukti T1 U6 |

## Global Constraints

- Wewenang hanya dari izin. Cocokkan/ajukan selisih = `vendor_bill.create` (pintu lama); memutus selisih di atas toleransi =
  `vendor_bill.approve` + kontrol dua orang aksi **`tagihan_pemasok`** yang sudah ada (bawaan 2 orang, kelompok B; pola
  longgar M7 a & O0-1 lewat `dual_control.tolak_bila_pelaku_sama`) dengan potret saat diajukan (`kontrol_potret`). Klaim
  tetap `makloon_order.claim` / `claim_approve`. Kiriman = `makloon_order.receive` (pintu GRN). **Tidak ada izin baru**
  (PRT9 tidak berubah).
- Akun (H4): akun yang sudah dipetakan dipakai (`persediaan.persediaan` 1-1300, `makloon.wip_subcon` 1-1350,
  `pembelian.gr_ir` 2-1150, `pembelian.hutang` 2-1100). Dua kunci pemetaan BARU tanpa bawaan, `remap=False`,
  `required=False` (PT tanpa makloon tidak "belum siap"): `makloon.selisih_harga_jasa` (jenis beban/pendapatan) dan
  `makloon.beban_susut_abnormal` (jenis beban). Tidak ada akun COA baru. Selama kosong: aksi yang membutuhkannya ditolak
  SEBELUM tulisan apa pun dengan kalimat "Akun "<label>" belum dipetakan untuk PT ini. Minta Finance memetakannya di
  Pengaturan › Pemetaan Akun." (409).
- Pengaturan baru (3, semua `permission=("settings","manage")`, `scopes=("global","entity")`, grup `pembelian`) →
  `G6B_KUNCI = 3` di `test_KFT1_izin_pengaturan.py` (U02 dan U04):

  | Kunci | Tipe | Bawaan | Bertanggal | Sub-judul |
  |---|---|---|---|---|
  | `makloon.toleransi_selisih_faktur_pct` | `pct` 0–20, langkah 0,1 | 0 (perilaku hari ini: hanya pembulatan Rp 1) | `True` (dibaca pada tanggal faktur) | `makloon` (13 → 14) |
  | `makloon.susut_di_atas_toleransi` | `enum` `ke_hpp` · `ke_beban` | `ke_hpp` (perilaku hari ini) | `True` (dibaca pada tanggal terima langkah) | `makloon-hasil` |
  | `makloon.posting_kiriman_sebagian` | `enum` `ditahan` · `per_kiriman` | `ditahan` (perilaku hari ini) | `False` (mode dipotret per kiriman) | `makloon-hasil` |

  Bawaan = perilaku hari ini (brief bersama; `00` §4.1). Keputusan pemilik O9-4 (`per_kiriman`) dan O9-5 (`ke_beban`)
  diberlakukan dengan mengubah nilai global di Pusat Pengaturan — **bukan oleh agen**: `ke_beban` butuh akun yang belum
  dipetakan (H4) dan `per_kiriman` adalah sakelar tulis per PT (H5). Dicatat di laporan sebagai langkah lead/pemilik.
- Kontrak posting `02` §1: PERIKSA (periode tanggal dokumen, pemetaan akun, `preflight_entry` baris jurnal) tanpa tulisan
  → NIAT/EFEK bersyarat (CAS status) dengan potret → JURNAL lewat `durable_makloon_step` → ulang dari Posting Gagal.
  `source_type`/`source_id` unik per kejadian: `subcon_invoice_variance:<bill_id>`, `makloon_susut_abnormal:<mko>:<seq>`,
  `subcon_receipt:<mko>:<seq>:k<n>`.
- Uang baru terdaftar di `backend/nominal_registry.py`: respons faktur jasa makloon (`/api/makloon-orders/{id}/steps/{seq}/
  service-invoice*`) → kelompok `hutang`; isian langkah/tagihan baru di dokumen SPK & tagihan sudah berada di koleksi
  `makloon_orders` (`harga_beli`) dan `vendor_bills` (`hutang`). Layar memakai `formatCurrency` (penanda "Rp ••••").
- Tidak ada antrean meja baru, menu baru, atau tab baru (L3): persetujuan selisih tampil di rincian SPK (Tagihan jasa) dan
  antrean meja yang ada `makloon_faktur` (tagihan tetap `awaiting_invoice`).
- Wilayah: `makloon_*`, fungsi makloon di `gl_service.py` & `posting_registry.py`, layar makloon. Titik sambung kecil di luar
  wilayah (disebut di laporan): `goods_receipt_close_service._post_mko` (cabang mode), `stock_figures.py` (satu baris
  qty akan datang), `config_catalog_kontrol.py` (`_TITIK["tagihan_pemasok"]`), `idempotency.py` (pola jalur faktur jasa).
- Uji: `$S/venv311/bin/python -m pytest backend/tests_mem/<berkas> -n 0 -q -p no:cacheprovider`; jest per pola.

## Review Focus

1. Faktur diajukan dua kali / dicocokkan bersamaan dengan pengajuan selisih → satu pemenang (CAS `awaiting_invoice` +
   tanpa permintaan menunggu), yang lain 409 tanpa tulisan (uji T3 U3, T2 U7).
2. Roll hasil sudah terpotong/terkirim/diteruskan ke mitra berikut saat selisih/susut diputus → bagian dibagi menurut keadaan
   roll SAAT diputus dan dipotret; ulang jurnal memakai potret, bukan keadaan baru (uji T2 U4, T4 U4).
3. Kiriman sebagian datang melebihi sisa perkiraan, perkiraan hasil kosong, kontrak borongan/lot → tidak membagi nol / tidak
   menagih ganda (uji T5 U8, U9, U10).
4. Server mati di antara klaim saga kiriman dan jurnal → ulang GRN close / Posting Gagal meneruskan, roll & tagihan tidak
   kembar (uji T5 U7).
5. Pengaturan diubah sesudah dokumen lahir (toleransi naik sesudah faktur, susut ke beban sesudah terima, mode kiriman di
   antara dua kiriman) → dokumen memakai potret/tanggalnya (uji T2 U6, T4 U5, T5 U11).

---

## Peta dampak

| Fitur / data | Status | Perubahan / uji |
|---|---|---|
| Cocokkan faktur jasa makloon (`match_invoice`, layar `MkoInvoiceMatchModal`) | ikut berubah | Toleransi, jalur selisih, pilih tagihan per kiriman (T2, T3, T6) |
| Tagihan jasa (`vendor_bills` `makloon_service`): `grand_total`, sisa hutang, bayar, kontrabon | ikut berubah | `grand_total` = nilai diterima + selisih + PPN; `net_amount` tetap = nilai GR/IR (T2 U1) |
| Nilai persediaan & biaya roll (`inventory_rolls.unit_cost`, `roll_cost_history`) | ikut berubah | Naik/turun sebesar porsi selisih/susut (T2, T4); rekonsiliasi persediaan cocok (T7) |
| HPP penjualan sesudah koreksi | cukup diverifikasi | Roll terjual sesudah selisih memakai biaya baru (T7 U3) |
| GR/IR per SPK (Hutang › GR/IR, `grir_service._makloon_rows`) | cukup diverifikasi | Selisih tidak menyentuh 2-1150; tagihan per kiriman tampil per SPK (T2 U8, T5 U3) |
| Rekonsiliasi MK-1 (`makloon_rekon_service`), butir tutup buku `wip_makloon_cocok` | cukup diverifikasi | Selisih rekon WIP & GR/IR tidak bergeser oleh T2/T4/T5 (T2 U4, T4 U4, T5 U3, T7 U1) |
| Uang muka mitra makloon (G5-B `potong_saat_faktur`) | cukup diverifikasi | Potongan memakai sisa tagihan baru (T2 U9) |
| Klaim selisih makloon (`makloon_claim_service`, `MakloonClaimPanel`) | ikut berubah | `terima_catatan` + `ke_beban` → jurnal beban susut abnormal (T4, T6) |
| Kiriman sebagian (GRN close `_post_mko`, `cancel_partial_receipt`, `MakloonPartialReceipts`) | ikut berubah | Mode per kiriman (T5, T6); batal kiriman per kiriman ditolak (T5 U6) |
| Terima akhir (`receive_step`) | ikut berubah | Menyelesaikan sisa bahan, jasa sisa, total langkah (T5 U3) |
| Barang akan datang (`stock_figures` sumber makloon) | ikut berubah | Dikurangi qty kiriman yang sudah jadi stok (T5 U4) |
| Stok di Mitra / laporan WIP (`makloon_wip_service` `_baris`, `buku_besar_wip`) | ikut berubah | Sisa bahan di mitra turun proporsional; "kembali" memuat kiriman per kiriman (T5 U5) |
| Perkiraan Hasil Jadi (G5-D) | cukup diverifikasi | Membaca stok + di mitra + akan datang yang sudah disesuaikan; tidak terhitung ganda (T7 U2) |
| Posting Gagal (jenis `makloon_step`) | ikut berubah | Poster baru `post_subcon_invoice_variance`, `post_makloon_susut_abnormal`; ulang meneruskan (T2 U7, T4 U6, T5 U7) |
| Tanya KN (hutang, nilai stok) | cukup diverifikasi | Pembaca `open_payables`/nilai stok mengikuti `grand_total` & biaya roll (T7 U3) |
| Visibilitas nominal | ikut berubah | Jalur faktur jasa makloon → `hutang` (T3) |
| Selisih harga benang di faktur PO (N9-10) | tidak berubah | O9-7; uji pembukti T1 U6 |

---

### Task 1: Fondasi — dua kunci pemetaan akun tanpa bawaan, tiga pengaturan, bukti N9-10

**Files:**
- Modify: `backend/services/gl_mapping_registry.py` (dua `_e(...)` di blok makloon)
- Modify: `backend/config_catalog_ops.py` (tiga `E(...)` sesudah `makloon.jasa_jadi_hutang`)
- Modify: `backend/tests_mem/test_KFT1_izin_pengaturan.py` (`G6B_KUNCI = 3`, U02 & U04)
- Test: `backend/tests_mem/test_G6B_T1_fondasi.py`

**Interfaces:**
- Produces: kunci pemetaan `makloon.selisih_harga_jasa` (types `["expense","income"]`), `makloon.beban_susut_abnormal`
  (types `["expense"]`), keduanya `default=""`, `remap=False`, `required=False`.
- Produces: `async def akun_wajib(key: str, entity_id: str) -> str` di `backend/services/makloon_ap_service.py` — kode akun
  pemetaan; kosong → `HTTPException(409, 'Akun "<label registri>" belum dipetakan untuk PT ini. Minta Finance
  memetakannya di Pengaturan › Pemetaan Akun.')`.
- Produces: konstanta `K_TOL_FAKTUR = "makloon.toleransi_selisih_faktur_pct"`, `K_SUSUT = "makloon.susut_di_atas_toleransi"`,
  `K_KIRIMAN = "makloon.posting_kiriman_sebagian"` di `makloon_ap_service.py`.

- [x] **Step 1: Uji merah** — `test_G6B_T1_U1_kunci_pemetaan_tanpa_bawaan` (`account_for` kedua kunci = "" untuk `ent_ksc`;
  `akun_wajib` → 409 berkalimat "belum dipetakan"; sesudah `set_mapping` ke `6-4000` → "6-4000"); `U2_tiga_pengaturan_bawaan`
  (`value_of` = 0.0 / `"ke_hpp"` / `"ditahan"`; registri: `bertanggal` True/True/False, `permission == ("settings","manage")`,
  `scopes == ("global","entity")`); `U3_lapisan_pt` (set PT `ent_ksc` → hanya PT itu; nilai tak sah `"x"` → 400 lewat
  `PUT /api/config/values`); `U4_pemetaan_ditolak_akun_kontrol` (`set_mapping("makloon.selisih_harga_jasa", …, "1-1300")`
  ditolak jenis/kontrol); `U6_N9_10_selisih_harga_benang_tetap` (bukti: tagihan PO ber-`price_variance_amount` → jurnal
  memuat akun `pembelian.selisih_harga` bila terpetakan; biaya roll benang `subcon` tidak berubah).
- [x] **Step 2:** jalankan → U1–U4 merah (U6 hijau = bukti tidak berlaku).
- [x] **Step 3:** registri akun + tiga `E(...)` (label ≤ 45 huruf, help menyebut arti 0, `requires_reason=True`, `risk="high"`,
  `consumers` = fungsi yang dibuat T2/T4/T5: `services/makloon_ap_service.py:toleransi_selisih`,
  `services/makloon_ap_service.py:susut_ke_beban`, `services/makloon_kiriman_service.py:mode_kiriman`) + `akun_wajib` +
  tiga pembaca tipis (`toleransi_selisih(entity_id, tanggal) -> float`, `susut_ke_beban(entity_id, tanggal) -> bool`,
  `mode_kiriman(entity_id) -> str` — yang terakhir di berkas baru `makloon_kiriman_service.py`) + KFT1.
- [x] **Step 4:** jalankan T1 + `test_KFT1_izin_pengaturan.py` + `python scripts/guardrails/verify_config_text.py` +
  `verify_config_convention.py` → hijau, tanpa baris baru.
- [x] **Step 5:** commit `[G6-B] T1 fondasi: kunci akun selisih jasa & beban susut tanpa bawaan, tiga pengaturan makloon`.

### Task 2: Selisih faktur jasa dalam toleransi — otomatis, nilai kain ikut (O9-2 b)

**Files:**
- Modify: `backend/services/makloon_ap_service.py` (`bagi_nilai`, `claim_split` → pembungkus, `match_invoice`)
- Modify: `backend/services/gl_service.py` (`post_subcon_invoice_variance`)
- Modify: `backend/services/posting_registry.py` (resep `post_makloon_step`, `posters` jenis `makloon_step`)
- Test: `backend/tests_mem/test_G6B_T2_selisih_otomatis.py`

**Interfaces:**
- Produces: `async def bagi_nilai(lots: List[dict], amount: float, *, naik: bool) -> dict` →
  `{rate, inventory_amount, wip_amount, out_amount, per_roll: [{roll_id, treatment, per_unit, value}]}` (sen bulat per roll;
  `naik=False` = rumus `claim_split` persis, `out_amount` = `income_amount` lama). `claim_split(step, amount)` memanggilnya
  dan tetap mengembalikan kunci `income_amount`.
- Produces: `async def terapkan_ke_roll(ref: str, per_roll: List[dict], *, naik: bool, actor: str, alasan: str) -> int`
  (idempoten per `ref` lewat `claim_refs`; `apply_claim_to_rolls` = `naik=False, alasan="makloon_claim"`).
- Produces: tagihan berpotret `invoice_variance = {amount, pct, tolerance_pct, path: "otomatis"|"disetujui", split,
  ref: "<bill_id>:selisih_faktur", invoice_net_amount, approved_by?, approved_at?}`; `grand_total = net_amount + amount + ppn`.
- Produces: `gl_service.post_subcon_invoice_variance(*, bill_id, entity_id, split, amount, label, invoice_no, date) ->
  Optional[dict]` — amount > 0: Dr 1-1300 `inventory_amount` + Dr 1-1350 `wip_amount` + Dr `makloon.selisih_harga_jasa`
  `out_amount` / Cr 2-1100 `amount`; amount < 0: sisi dibalik. `source_type="subcon_invoice_variance"`, `source_id=bill_id`.
- Consumes: `akun_wajib`, `toleransi_selisih` (T1).

- [x] **Step 1: Uji merah** — fixture `_spk_klaim` pola MP-T4b (roll A 100 yd stok, roll B 100 yd terjual, biaya 30.000,
  tagihan menunggu 2.000.000), PT tol 1 %, `makloon.selisih_harga_jasa` → `6-4000`:
  `U1_lebih_mahal_dalam_toleransi`: faktur 2.010.000 + PPN 221.100 → 200; tagihan `posted`, `grand_total` 2.231.100,
  `net_amount` 2.000.000; jurnal faktur Dr 2-1150 2.000.000 + Dr 1-1500 221.100 / Cr 2-1100 2.221.100; jurnal selisih
  Dr 1-1300 5.000 + Dr 6-4000 5.000 / Cr 2-1100 10.000; roll A 30.050, roll B 30.000.
  `U2_akun_kosong_bagian_terjual_ditolak` (tanpa pemetaan → 409 "belum dipetakan"; tagihan tetap `awaiting_invoice`, biaya roll
  tetap, tanpa jurnal). `U3_akun_kosong_semua_di_stok_boleh` (roll B di stok → Dr 1-1300 10.000 / Cr 2-1100 10.000).
  `U4_roll_diteruskan_ke_mitra` (roll A `subcon` → Dr 1-1350; selisih rekon WIP sebelum = sesudah).
  `U5_lebih_murah` (faktur 1.990.000 → Dr 2-1100 10.000 / Cr 1-1300 5.000 / Cr 6-4000 5.000; roll A 29.950).
  `U6_toleransi_bertanggal` (toleransi 1 % berlaku mulai besok → faktur bertanggal hari ini memakai 0 % → ditolak 400 berkalimat
  "di atas toleransi"). `U7_ulang_jurnal_gagal` (`paksa_jurnal_gagal` pada `subcon_invoice_variance` → langkah `gl_status`
  `failed`, tagihan `posted`; ulang `_retry_makloon_step` → satu jurnal selisih, roll A 30.050 sekali).
  `U8_grir_spk_tidak_bergeser` (`/api/finance/gr-ir` sisa SPK 0; `makloon_rekon_service` `selisih_makloon` 0).
  `U9_uang_muka_potong_sisa_baru` (uang muka mitra 3.000.000 tersedia → potongan = 2.231.100).
- [x] **Step 2:** jalankan → merah.
- [x] **Step 3:** `bagi_nilai`/`terapkan_ke_roll`; `match_invoice`: PERIKSA selisih vs `max(1, tol% × nilai diterima)` (tanggal =
  `invoice_date` atau hari ini) → di atas = 400 "Selisih Rp … (… %) di atas toleransi … % — ajukan dengan alasan" (diganti
  pengajuan di T3); bagian keluar ≠ 0 → `akun_wajib`; `preflight_entry` baris selisih; CAS tagihan dengan potret; resep:
  `terapkan_ke_roll` lalu `post_subcon_invoice_variance` sesudah jurnal faktur.
- [x] **Step 4:** jalankan T2 + `test_MPT4b_jurnal_makloon.py` + `test_MPT4a_klaim_makloon.py` + `test_G5B_T8_makloon.py` +
  `test_G6A_T6_rekon_wip.py` → hijau; `python scripts/guardrails/verify_posting_coverage.py` → 0 pelanggaran.
- [x] **Step 5:** commit `[G6-B] T2 selisih faktur jasa makloon dalam toleransi: dicocokkan otomatis, nilai kain ikut (O9-2 b)`.

### Task 3: Selisih di atas toleransi — ajukan, setujui, tolak

**Files:**
- Modify: `backend/services/makloon_ap_service.py` (`match_invoice` cabang ajukan, `putus_selisih`)
- Modify: `backend/routers/makloon_orders.py` (`ServiceInvoiceIn.bill_id/alasan`, dua endpoint)
- Modify: `backend/config_catalog_kontrol.py` (`_TITIK["tagihan_pemasok"]` + titik baru), `backend/idempotency.py`
  (pola `^/api/makloon-orders/[^/]+/steps/\d+/service-invoice`), `backend/nominal_registry.py` (jalur → jenis `hutang`)
- Test: `backend/tests_mem/test_G6B_T3_persetujuan_selisih.py`

**Interfaces:**
- Produces: tagihan `invoice_variance_request = {status: "menunggu", supplier_invoice_no, invoice_date, net_amount,
  ppn_amount, amount, pct, tolerance_pct, alasan, requested_by, requested_by_id, requested_at, kontrol_potret}`; langkah
  `service_invoice_status = "menunggu_persetujuan"`; riwayat putusan di `invoice_variance_history[]`.
- Produces: `async def putus_selisih(mko_id: str, seq: int, bill_id: str, *, setuju: bool, actor: dict, catatan: str) -> dict`.
- Produces: `POST /api/makloon-orders/{mko_id}/steps/{seq}/service-invoice/approve` dan `/reject` (body `{bill_id, catatan}`;
  tolak = catatan wajib ≥ 5 huruf); izin `vendor_bill.approve`; `tolak_bila_pelaku_sama("tagihan_pemasok", …, nominal=|selisih|,
  pengaju=[requested_by_id, requested_by], dua_orang=dua_orang_dari(kontrol_potret))`.
- Consumes: jalur eksekusi selisih T2 (dipakai ulang dengan `path="disetujui"`).

- [x] **Step 1: Uji merah** — `U1_tanpa_alasan_400`; `U2_ajukan` (tol 0 %, faktur 2.100.000, alasan "obat celup naik" → 200
  `{"status": "menunggu_persetujuan"}`; tagihan `awaiting_invoice` + permintaan; tanpa jurnal; biaya roll tetap);
  `U3_ajukan_lagi_409` (dan cocokkan nilai sama saat permintaan menunggu → 409); `U4_setujui_orang_lain` (peran tanpa acuan
  `vendor_bill.create` mengajukan, peran `vendor_bill.approve` menyetujui → jurnal seperti T2, `invoice_variance.path`
  `"disetujui"`); `U5_pengaju_sama_403` (pengaju yang juga punya `vendor_bill.approve` → 403 kalimat kontrol dua orang);
  `U6_tolak` (catatan → permintaan pindah ke riwayat, status langkah `menunggu_faktur`, ajukan ulang boleh);
  `U7_tanpa_izin_403`; `U8_periode_tertutup_409_tanpa_tulisan` (tanggal faktur di periode tertutup saat disetujui);
  `U9_nominal_tersamar` (peran tanpa `nominal.hutang` — kelompok `rencana`: tidak tersamar; jalur terdaftar
  salah satu regex `nominal_registry.JALUR` cocok dengan jalur faktur jasa dan jenisnya berkelompok `hutang`).
- [x] **Step 2:** jalankan → merah.
- [x] **Step 3:** cabang ajukan (CAS `awaiting_invoice` + permintaan tidak `menunggu`; `potret_keputusan("tagihan_pemasok",
  PT, |selisih|)`), `putus_selisih`, endpoint, pendaftaran titik/idempotensi/nominal.
- [x] **Step 4:** jalankan T3 + T2 + `test_KFT6_*` yang memeriksa titik kontrol (`test_KFT6_kontrol_dua_orang.py` bila ada) +
  `test_G3C_T6_penjaga.py` → hijau; `verify_role_gate_api.py`, `verify_money_idempotency.py` tanpa pelanggaran baru.
- [x] **Step 5:** commit `[G6-B] T3 selisih faktur di atas toleransi diajukan dan diputus pemegang izin setujui tagihan`.

### Task 4: Susut di atas toleransi yang tidak diklaim → beban (O9-5)

**Files:**
- Modify: `backend/services/makloon_claim_service.py` (`propose_claim`, `approve_claim` cabang `terima_catatan`)
- Modify: `backend/services/gl_service.py` (`post_makloon_susut_abnormal`), `backend/services/posting_registry.py` (resep +
  `posters`)
- Test: `backend/tests_mem/test_G6B_T4_susut_abnormal.py`

**Interfaces:**
- Produces: `def nilai_susut_abnormal(step: dict, claim: dict) -> dict` di `makloon_ap_service.py` →
  `{expected_qty, actual_qty, tolerance_pct, allowed_qty, abnormal_qty, value}` dengan
  `allowed = E × (1 − tol/100)`, `abnormal = max(allowed − A, 0)`, `value = output_value × abnormal / allowed` (sen).
- Produces: `claim.effect.susut_abnormal = {perlakuan: "ke_beban"|"ke_hpp", value, inventory_amount, wip_amount,
  out_amount, per_roll, ref: "<mko>:<seq>:susut"}`.
- Produces: `gl_service.post_makloon_susut_abnormal(*, mko_id, step_seq, entity_id, split, label, date)` — Dr
  `makloon.beban_susut_abnormal` (inventory + wip) / Cr 1-1300 inventory / Cr 1-1350 wip; bagian keluar tidak dijurnal
  (sudah di HPP). `source_type="makloon_susut_abnormal"`, `source_id="<mko>:<seq>"`.

- [x] **Step 1: Uji merah** — fixture langkah diterima E 1.000 yd, tol 3 %, A 800 yd, `output_value` 9.700.000 (biaya roll
  12.125), roll A 400 yd stok, roll B 400 yd terjual; klaim `terima_catatan` menunggu. Hitungan: allowed 970, abnormal 170,
  nilai 1.700.000, tarif 2.125/yd → roll A 10.000, porsi A 850.000, porsi B 850.000 tetap di HPP.
  `U1_bawaan_ke_hpp_tanpa_jurnal` (perilaku lama, biaya roll tetap 12.125); `U2_ke_beban_akun_kosong` (ajukan → 400 berkalimat
  "belum dipetakan"; pengaturan diubah sesudah diajukan → setujui 409/400 tanpa tulisan, klaim tetap menunggu);
  `U3_ke_beban` (Dr 6-4000 850.000 / Cr 1-1300 850.000; roll A 10.000; `effect.susut_abnormal.out_amount` 850.000);
  `U4_roll_di_mitra` (roll A `subcon` → Cr 1-1350; selisih rekon WIP tidak bergeser); `U5_bertanggal` (`ke_beban` berlaku mulai
  besok → langkah diterima hari ini tetap `ke_hpp`); `U6_ulang_jurnal_gagal` (gagal → langkah `gl_status` failed, klaim
  `approved`; ulang → satu jurnal, roll A turun sekali); `U7_klaim_potong_bon_tidak_berubah` (MP-T4b U3 tetap).
- [x] **Step 2:** jalankan → merah.
- [x] **Step 3:** `nilai_susut_abnormal`; `propose_claim` menolak dini bila `ke_beban` & akun kosong; `approve_claim`
  `terima_catatan`: baca `susut_ke_beban(PT, received_at)`, PERIKSA (akun, periode, `preflight_entry`), potret split di
  efek, simpan klaim, lalu `durable_makloon_step`; resep: `terapkan_ke_roll(naik=False)` + jurnal.
- [x] **Step 4:** jalankan T4 + `test_MPT4a_klaim_makloon.py` + `test_MPT4b_jurnal_makloon.py` → hijau;
  `verify_posting_coverage.py` 0.
- [x] **Step 5:** commit `[G6-B] T4 susut makloon di atas toleransi tanpa klaim bisa dibebankan per PT (O9-5)`.

### Task 5: Kiriman sebagian menjadi stok bernilai dan bertagihan per kiriman (O9-4)

**Files:**
- Create: `backend/services/makloon_kiriman_service.py`
- Modify: `backend/services/goods_receipt_close_service.py` (`_post_mko` cabang mode), `backend/services/makloon_order_service.py`
  (`receive_step` penyelesaian akhir, `cancel_partial_receipt`), `backend/services/posting_registry.py` (resep kiriman,
  `makloon_step_amount`), `backend/services/gl_service.py` (`post_subcon_receipt(part="")`),
  `backend/services/makloon_receipt_qc.py` (`after_receipt(simpan=True)`), `backend/services/makloon_wip_service.py`
  (`_baris` kembali), `backend/services/stock_figures.py` (qty akan datang − `kiriman_qty`),
  `backend/services/makloon_ap_service.py` (`match_invoice` pilih `bill_id`, lot kiriman)
- Test: `backend/tests_mem/test_G6B_T5_kiriman_sebagian.py`

**Interfaces:**
- Produces: `async def terima_per_kiriman(grn: dict, mko_id: str, seq: int, entry: dict, actor: dict) -> dict` — dipanggil
  `_post_mko` bila `mode_kiriman(PT) == "per_kiriman"`; entri `partial_receipts[]` berisi `{…isian lama, mode:
  "per_kiriman", posted: True, n, fraction, consumed_qty, material_value, service_value, value, bill_id, lots, gl_part:
  "k<n>", receipt_qc}`; langkah: `kiriman_qty`, `kiriman_value`, `kiriman_service` (Σ).
- Rumus: `R = expected_output_qty − kiriman_qty`; `f = min(q / R, 1)`; perkiraan ≤ 0 → kiriman DITAHAN (perilaku lama) dengan
  catatan riwayat. Bahan: tiap roll `subcon` berujukan langkah dikurangi `f × sisa` (nilai sen = round(lama×biaya) −
  round(baru×biaya)); `f == 1` → `consume_subcon_by_ref`. Jasa kiriman = `compute_tariff(qty kumulatif) − Σ jasa kiriman`
  untuk basis per satuan; basis `lot`/`lumpsum`/`custom` → 0 (ditagih di akhir). Roll hasil id
  `roll_mko_<mko>_<seq>_k<n>_<i>`, biaya = (bahan + jasa) ÷ panjang, residu di roll terakhir. Tagihan jasa per kiriman
  (`receive_op_id = "kiriman:<grn_id>"`, mode `ap_mode` PT). Jurnal: jasa per tagihan (lama) + `subcon_receipt`
  `<mko>:<seq>:k<n>` sebesar `value`.
- Penerimaan akhir: bahan = sisa di mitra; jasa = `tarif(total) − Σ jasa kiriman`; nilai hasil akhir = bahan + jasa + jasa
  murni tertunda − sisa; langkah menyimpan TOTAL (`actual_output_qty`, `output_value`, `service_value`, `lots`) dan
  `makloon_step_amount` = output + sisa − `kiriman_value`.

- [x] **Step 1: Uji merah** — SPK satu langkah tenun (fixture `rantai` MK-0), benang 1.000 kg @ 40.000, kontrak 1.000/yd,
  `expected_output_qty` difixture 5.000 yd, PT `per_kiriman`:
  `U1_bawaan_ditahan` (perilaku lama: tanpa roll, tanpa tagihan); `U2_kiriman_2000` (f 0,4 → bahan 16.000.000, sisa di mitra
  600 kg = 24.000.000; jasa 2.000.000; roll 2.000 yd @ 9.000; jurnal Dr 1-1350 2.000.000 / Cr 2-1150; Dr 1-1300 18.000.000 /
  Cr 1-1350 18.000.000); `U3_akhir_2900` (bahan 24.000.000, jasa 2.900.000, nilai akhir 26.900.000; WIP SPK 0; langkah total
  4.900 yd / 44.900.000 / jasa 4.900.000; GR/IR SPK 4.900.000 = Σ tagihan menunggu; rekon MK-1 selisih tidak bergeser);
  `U4_akan_datang` (5.000 → 3.000 sesudah kiriman); `U5_stok_di_mitra` (sisa 600 kg, nilai 24.000.000, kembali 2.000);
  `U6_batal_kiriman_per_kiriman_409`; `U7_ulang` (jurnal kiriman dipaksa gagal → langkah failed → ulang panel = satu jurnal;
  `_post_mko` diulang dengan GRN sama → satu roll set, satu tagihan); `U8_melebihi_sisa` (kiriman 6.000 > perkiraan → f 1,
  bahan habis; akhir tanpa bahan); `U9_borongan_lot` (jasa kiriman 0, akhir menagih penuh); `U10_tanpa_perkiraan` (expected 0
  → ditahan + catatan); `U11_campuran` (kiriman pertama ditahan, mode diubah, kiriman kedua per kiriman, akhir menggabung yang
  ditahan dan menyelesaikan sisanya); `U12_cocokkan_faktur_tagihan_kiriman` (`bill_id` kiriman → posted).
- [x] **Step 2:** jalankan → merah.
- [x] **Step 3:** layanan kiriman (saga `atomic_claim` per SPK, kemajuan di entri `kiriman_progress` seperti
  `receive_progress`), cabang `_post_mko`, penyelesaian akhir di `receive_step`, resep posting, pembaca dampak.
- [x] **Step 4:** jalankan T5 + `test_MK0_makloon_cepat.py` + `test_G2D_T10_makloon_sisa.py` + `test_G2F_stok_wip_mitra.py` +
  `test_G4D_pemantauan_makloon.py` + `test_G5D_T5_perkiraan.py` + `test_G6A_T6_rekon_wip.py` → hijau;
  `verify_posting_coverage.py`, `verify_roll_status_writer.py`, `verify_atomic_claim.py` tanpa pelanggaran baru.
- [x] **Step 5:** commit `[G6-B] T5 kiriman makloon sebagian jadi stok dan tagihan per kiriman (O9-4)`.

### Task 6: Layar — faktur berselisih, persetujuan, susut ke beban, kiriman per kiriman

**Files:**
- Modify: `frontend/src/features/purchasing/makloon/MkoInvoiceMatchModal.jsx` (isian alasan saat nilai ≠ diterima, `bill_id`,
  `moneyPost` + `useIntentKey`, hasil "menunggu persetujuan")
- Create: `frontend/src/features/purchasing/makloon/MkoSelisihFakturPutus.jsx` (ringkasan permintaan + Setujui/Tolak bagi
  `can(perms,"vendor_bill","approve")`, konfirmasi menyebut nominal & PT, tolak beralasan)
- Modify: `frontend/src/features/purchasing/MakloonOrderDetailPanel.jsx` (panel Tagihan jasa: badge selisih/menunggu,
  komponen putus), `MakloonPartialReceipts.jsx` (kiriman per kiriman: "Sudah jadi stok · tagihan …"), 
  `MakloonClaimPanel.jsx` (keterangan perlakuan susut bila efek `susut_abnormal`)
- Test: `frontend/src/features/purchasing/makloon/__tests__/g6bSelisihMakloon.test.js`

- [x] **Step 1: Uji merah (jest)** — modal: nilai sama → tanpa isian alasan; nilai beda → isian alasan wajib; kirim memuat
  `bill_id` & `alasan`; jawaban `menunggu_persetujuan` → pesan "Menunggu persetujuan"; putus: tombol hanya dengan izin
  `vendor_bill.approve`, tolak tanpa catatan dinonaktifkan; kiriman per kiriman tampil "Sudah jadi stok".
- [x] **Step 2:** jalankan `CI=true npx craco test --watchAll=false --maxWorkers=1 g6bSelisihMakloon` → merah.
- [x] **Step 3:** implementasi (bahasa sehari-hari, `formatCurrency`, pop-up baku `FormModal`).
- [x] **Step 4:** jest pola `g6bSelisihMakloon|pk38Wewenang|makloon` → hijau; `python scripts/guardrails/verify_ui_standard.py`,
  `verify_entity_label.py`, `verify_custom_modals.py`, `verify_money_idempotency.py` tanpa baris baru untuk berkas ini.
- [x] **Step 5:** commit `[G6-B] T6 layar faktur jasa berselisih, persetujuan selisih, kiriman per kiriman`.

### Task 7: Uji lintas fitur + dokumen

**Files:**
- Test: `backend/tests_mem/test_G6B_T7_peta_dampak.py`
- Modify: `ENTITY_REGISTRY.md` (isian baru `vendor_bills.invoice_variance*`, `makloon_orders.steps[].kiriman_*`, efek
  `susut_abnormal`), `memory/PRD.md` (satu butir MK-2)

- [x] **Step 1: Uji** — `U1_satu_spk_semua_jalan` (PT `per_kiriman` + `ke_beban` + tol 1 %, akun dipetakan: kiriman, akhir,
  faktur dalam toleransi per tagihan, klaim terima catatan → `makloon_rekon_service` WIP & GR/IR selisih tidak bergeser;
  rekonsiliasi persediaan buku besar = Σ roll); `U2_perkiraan_hasil_tidak_ganda` (Perkiraan Hasil Jadi: stok 2.000 + di
  mitra/akan datang 3.000); `U3_hpp_dan_tanya_kn` (roll sesudah selisih terjual memakai biaya baru; metrik `ap_outstanding` =
  Σ sisa tagihan).
- [x] **Step 2:** jalankan → bila merah, perbaiki di tugas pemiliknya (commit terpisah berawalan tugas itu).
- [x] **Step 3:** dokumen.
- [x] **Step 4:** jalankan semua uji G6-B + tetangga sekali.
- [x] **Step 5:** commit `[G6-B] T7 uji lintas fitur MK-2 dan catatan entitas`.

---

## Pelaksanaan (30 Nov) — menyimpang dari rencana

- T3: pengajuan selisih TIDAK memeriksa pembagian/akun selisih saat diajukan (rencana: "PERIKSA dini"); hanya periode
  tanggal faktur. Pembagian & akun diperiksa saat DIPUTUS — penyetuju (Finance) yang bisa memetakan akunnya, dan keadaan
  roll saat diputus yang dipakai. Uji T3 U2/U4 mengikuti.
- T4: penolakan akun beban susut kosong = 409 (`akun_wajib`, sama dengan T2), bukan 400 seperti tertulis di Step 1.
- T4: pengaturan susut dibaca pada TANGGAL (bukan jam) terima langkah — tanggal dokumen, pola `nilai_pada`.
- T5: jasa kiriman untuk kontrak per satuan = tarif kumulatif − jasa kiriman sebelumnya; mode QC per kiriman memakai id
  tugas QC sendiri (`<seq>-k<n>`). Penyaring tulisan langkah memakai `steps: {$elemMatch: {seq}}` (database tiruan salah
  menerapkan operator posisi `$push` dengan saringan `steps.seq`).
- Susulan: catatan INV-ATOMIC-01 menunjuk `_jalankan_cocok` (CAS dipindah dari `match_invoice`, T2); cetak SPK (riwayat
  kiriman) menyebut kiriman per kiriman (T5); hitungan tema "toleransi" KF-T4 +2 (T1); `configKeyIndex.json` dibangkitkan.

## Putaran perbaikan 2 — putusan lead dan keputusan sadar

- **Putusan lead (a), pilihan (ii) — nilai penutup langkah per kiriman, bagian roll yang sudah terjual → HPP.** Saat
  langkah yang seluruh hasilnya datang per kiriman ditutup, nilai penutup (sisa bahan di mitra + jasa lot/borongan yang
  ditagih di akhir + jasa murni tertunda − barang sisa) dibagi ke roll kiriman: yang masih di gudang → 1-1300, yang di
  mitra berikut → 1-1350, yang sudah keluar → **HPP lewat pemetaan HPP yang ada** (`persediaan.hpp`, akun yang sama
  dengan jurnal pengiriman; dihormati per PT). Tidak memakai `makloon.selisih_harga_jasa`, jadi pemeriksaan dini H4
  saat tutup langkah dihapus (menutup langkah tidak butuh pemetaan tambahan). `makloon.selisih_harga_jasa` tetap HANYA
  untuk bagian yang sudah keluar dari selisih FAKTUR jasa (T2/T3). Jurnal `subcon_tutup_kiriman`: Dr 1-1300 / Dr 1-1350 /
  Dr HPP — Cr 1-1350.
- **Keputusan sadar (c) — menolak selisih faktur memakai izin dan aturan yang sama dengan menyetujui.** Tombol "Tolak"
  pada selisih di atas toleransi butuh `vendor_bill.approve` dan lolos Aturan Persetujuan `vendor_bill`
  (`approval_policy_service.assert_can_decide` dengan nominal selisih) serta kontrol dua orang "Tagihan pemasok", sama
  dengan "Setujui". Alasan: penolakan juga keputusan atas tagihan (tagihan kembali menunggu faktur yang benar), jadi
  wewenangnya tidak dibuat lebih longgar; tidak ada izin "tolak" terpisah.
