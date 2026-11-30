# G6-C — RB-2 tagihan biaya dari mutasi + AT-2 siklus aset — Rencana Implementasi

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Dari baris mutasi keluar di Rekonsiliasi Bank, tagihan biaya bisa dibuat DAN dibayar dalam satu alur (RB-2);
aset tetap lahir dari baris tagihan biaya (langsung atau lewat aset dalam penyelesaian), punya lokasi/pemegang/nomor seri
yang bisa dipindah, dan dilepas dengan dokumen (pembeli, kas berekening atau piutang, PPN, sebagian), dengan penyusutan
bulan lepas dijalankan otomatis sebelum lepas (AT-2).

**Architecture:** RB-2 = jenis baru `tagihan_biaya_baru` golongan **dokumen** di `bank_line_booking_service` (pola Setor
pajak: PERIKSA → klaim baris → dokumen ber-id tetap dari baris → posting → bayar lewat `ap_payment_service.pay_payable`
berkunci `bank_line:<baris>` → tautan 1:1). Jenis lama `tagihan_biaya` (arahan "pilih yang sudah ada") tetap. Kontrol dua
orang memakai `expense_bill_service.ajukan/setujui` apa adanya; sesudah tagihan terposting, kait `lanjut_bayar_dari_mutasi`
membayar dari baris yang ditahan. AT-2 = baris tagihan biaya berjenis `aset` / `aset_dp`; sesudah tagihan terposting
`fixed_asset_service.lahirkan_dari_tagihan(bill)` membuat aset (jurnal milik tagihan) atau menambah aset dalam penyelesaian
(ADP), yang diselesaikan lewat `post_acquisition_gl` (Dr aset / Cr ADP). Pelepasan memperluas `dispose_asset` +
`gl_service.post_asset_disposal` (kas lewat `create_cash` berekening, piutang pelepasan, PPN keluaran, porsi sebagian).

**Batas lingkup (menyimpang dari teks sumber, alasan):** "aset dari tagihan pemasok" dikerjakan lewat **tagihan biaya**
(pemasok non-produk; M17: pemasok barang+jasa = dua kartu). Tagihan ber-PO tetap untuk persediaan (baris PO = produk, GR/IR);
menjadikan baris PO aset butuh jenis produk "aset" di PO/GRN — di luar wilayah jalur ini, dicatat sebagai pertanyaan.

**Tech Stack:** FastAPI + Motor (uji: mongomock, `backend/tests_mem`), React (CRA/craco, jest).

**Spec:** `docs/audit/permintaan-pemilik-2026-11-29/14_keuangan_rekon_aset_kas_gaji.md` (§1.2 baris "Beban ke vendor
biaya", §1.5 butir 5, §1.6, §2.2 14-AT-11…16, §2.4 AT-2, §5 RB-2/AT-2); keputusan
`docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md` O5-1, O5-2 (= N6-Q2), O5-5, O6-5 (= N7-Q5), M22, F6, O0-1, §O
"semua setuju"; rancangan vendor biaya `docs/superpowers/specs/2026-11-29-vendor-biaya-design.md`.

## Global Constraints

- Wewenang hanya dari izin (`has_permission`/`require_permission`), tidak dari nama/kategori peran (`02` §3).
- Nilai aturan bisnis = pengaturan (`02` §2): kunci baru menulis `permission=`, `scopes=`, `bertanggal=`; bawaan = perilaku
  hari ini, atau keputusan pemilik bila ada.
- Kontrak posting `02` §1: PERIKSA tanpa tulisan → NIAT (id tetap) → EFEK → JURNAL tahan-gagal → SELESAI; ulang meneruskan.
- Akun yang tidak disebut keputusan = kunci pemetaan TANPA bawaan; fitur menolak dengan pesan "belum ditetapkan di Pemetaan
  Akun" sampai Finance memetakan (H4). Laba/rugi pelepasan dari pemetaan (`aset.laba_pelepasan`/`aset.rugi_pelepasan`).
- Satu mutasi = paling banyak satu gerak kas: kunci niat bayar `bank_line:<id baris>:tagihan_biaya_baru:<generasi>`.
- Isian uang baru terdaftar di `backend/nominal_registry.py` (respons `/api/fixed-assets/*` → `aset_tetap`; tagihan dari
  mutasi → kelompok `kas_bank` + `hutang`).
- Bahasa antarmuka Indonesia sehari-hari; tanpa id teknis di pesan; LF; tidak menyebut nama model.
- Tidak menyentuh berkas G5 (kas kecil, uang muka, titipan), tutup buku/templat (G6-A), inti posting pihak `gl_service`
  (G6-D). Sentuhan `gl_service` hanya `post_asset_disposal` (fungsi aset; disebut di laporan).

## Review Focus

1. **Total tagihan ≠ nominal mutasi** — ditolak 400 tanpa tagihan, tanpa kas (Tugas 1 U1).
2. **Kirim ulang / dua klik / ulang sesudah jurnal bayar gagal** — tetap satu tagihan, satu kas, satu tautan (Tugas 1 U3, U6).
3. **Tagihan menunggu orang kedua lalu ditolak / dibatalkan di layarnya sendiri** — baris mutasi tidak terkunci selamanya
   (Tugas 2 U4, U5).
4. **Membatalkan tagihan yang asetnya sudah disusutkan / ADP sudah diselesaikan** — ditolak 409 tanpa jurnal balik (Tugas 6 U5).
5. **Lepas di bulan yang periode sebelumnya belum disusutkan / periode tertutup** — ditolak sebelum tulisan apa pun
   (Tugas 10 U3, U4).

---

## Peta dampak

| Fitur / data | Status | Perubahan / uji |
|---|---|---|
| Rekonsiliasi Bank — "Catat dari mutasi" (`bank_line_booking_service`, `CatatMutasiModal.jsx`) | ikut berubah | Jenis `tagihan_biaya_baru`; arahan lama tetap (uji I-3 G4 tetap hijau). T1–T4 |
| Bayar pemasok dari mutasi (`vendor_bills.pay` + `klaim_bayar_dari_mutasi`) | cukup diverifikasi | RB-2 tidak memakai rute itu; baris yang ditahan RB-2 ditolak `tolak_bila_tertahan` (U-I2). T2 U6 |
| Tagihan biaya (`expense_bill_service`) ajukan/setujui/tolak/batalkan | ikut berubah | Kait sesudah posting (bayar dari mutasi, lahirkan aset); batal melepas penanda baris & menolak bila aset sudah dipakai. T2, T6 |
| Kontrol dua orang `kontrol.tagihan_biaya` + potret | cukup diverifikasi | Dipakai apa adanya; uji pelaku sama ditolak. T2 U3 |
| F8 `kas.batas_biaya_tanpa_tagihan` | ikut berubah (teks) | Pesan F8 juga menunjuk "Buat tagihan biaya dari mutasi ini". T1 U8 |
| Posting Gagal | cukup diverifikasi | Kas bayar = `ap_payment` niat (sudah terdaftar); jurnal tagihan = `vendor_bills`; pelepasan berkas = `fixed_asset_disposal`; kas pelepasan & terima piutang = Transaksi Kas. T1 U6, T9 U6 |
| BKK/BKM G5-C (`cash_voucher_service`) | cukup diverifikasi | Kas bayar tagihan & kas pelepasan/pelunasan lahir lewat `create_cash` → bisa dikelompokkan BKK/BKM tanpa perubahan. T9 U7 |
| Laporan aset (`fixed_asset_service.summary`, daftar) | ikut berubah | ADP dihitung terpisah (`in_progress_cost`), aset batal tidak dihitung; saring lokasi. T6, T7, T8 |
| Penyusutan manual & otomatis (`run_depreciation`, `job_depreciation_auto`) | cukup diverifikasi | Hanya `active` disusutkan → ADP & batal terlewati; aset dari tagihan disusutkan hanya bila jurnal tagihan terbit. T6 U3, T7 U4 |
| Pelepasan (`dispose_asset`, `post_asset_disposal`, Posting Gagal) | ikut berubah | Dokumen kas/piutang/PPN/sebagian + susut bulan lepas. T9–T11 |
| Pindah antar-PT (`fixed_asset_transfer_service`) | cukup diverifikasi | Aset berpiutang pelepasan / ADP / batal tidak bisa dipindah (`_assert_usable`). T8 U5 |
| Form aset — sumber "Dibeli secara hutang" | ikut berubah | Ditutup untuk aset baru (O6-5/N7-Q5) dengan arahan ke tagihan biaya baris aset. T6 U6 |
| Pemetaan Akun (`gl_mapping_registry`) | ikut berubah | `aset.dalam_penyelesaian`, `aset.piutang_pelepasan` tanpa bawaan (H4), tolak akun kontrol. T5 |
| Pusat Pengaturan | ikut berubah | `aset.susutkan_bulan_pelepasan` (bool, bawaan ya = keputusan AT-2). T11 |
| Visibilitas nominal (`nominal_registry`) | ikut berubah | Kunci aset baru + jalur tagihan dari mutasi. T4, T12 |
| Pusat Pajak — rekap PPN keluaran | belum (ditahan) | PPN pelepasan masuk akun PPN keluaran; faktur pajak keluaran pelepasan aset = paket pajak TX-T3 (H8). Dicatat di laporan |
| Anggaran (`budget_service.bill_budget_targets`) | cukup diverifikasi | Baris aset berakun aset (bukan beban) — tidak memakai anggaran beban. T6 U7 |
| Tanya KN / Asisten | cukup diverifikasi | Tidak ada pembaca aset di `ai_*`; kartu kas manual tidak berubah. T12 (grep + catatan) |
| Arus kas (`cash_flow_service`) | cukup diverifikasi | Kas pelepasan ber-`ref_type` aset tetap → investasi (RP-06). Dicatat |

---

### Task 1: RB-2 — buat tagihan biaya dari mutasi dan bayar (di bawah batas dua orang)

**Files:**
- Modify: `backend/services/bank_line_booking_service.py` (JENIS, URUTAN, IZIN, IZIN_BATAL, `catat`, `_dokumen_hidup`, `pesan_f8`, `_satu_pilihan`)
- Modify: `backend/services/expense_bill_service.py` (fungsi id tetap, `buat(..., bill_id=, dari_mutasi=)`)
- Modify: `backend/routers/bank_reconciliation.py` (`/catat` gerbang any-of + `("expense_bill","create")`; unggah lampiran baris any-of + `("expense_bill","update")`)
- Test: `backend/tests_mem/test_G6C_T1_tagihan_dari_mutasi.py`

**Interfaces:**
- Produces: `expense_bill_service.bill_id_dari_mutasi(entity_id: str, kunci: str) -> str` ("vbill_" + sha1[:20]);
  `expense_bill_service.buat(data, actor, entity_id, *, bill_id: str = "", dari_mutasi: Optional[dict] = None)`;
  `bank_line_booking_service._catat_tagihan_biaya(ln, isi, actor, ent) -> dict` (hasil `_hasil_dokumen`, `hasil` ∈
  {"dicatat","diajukan"}); `_info_tb(ln, bill) -> dict` (`doc_type="vendor_bill"`, `jenis="tagihan_biaya_baru"`);
  `async lanjut_bayar_dari_mutasi(bill: dict, pembayar: dict) -> Optional[dict]` (Tugas 2 memakainya).
- Isi permintaan `POST /bank-reconciliation/lines/{id}/catat`: `{"jenis": "tagihan_biaya_baru", "vendor_id", "lines":[{description, expense_account_code, amount}], "tax_mode", "ppn_amount", "supplier_invoice_no", "bill_date" (≤ tanggal mutasi; kosong = tanggal mutasi), "note", "lampiran_ids": [id lampiran baris]}`.

- [ ] **Step 1: Tulis uji merah** — `test_G6C_T1_U1_total_beda_ditolak_tanpa_tulisan` (Rp 3.000.000 mutasi, baris Rp 2.900.000 → 400 "harus sama dengan nominal mutasi", tidak ada `vendor_bills`/kas baru, baris tanpa `saga_lock`/`dari_mutasi`); `U2_di_bawah_batas_diposting_dibayar_tertaut` (batas dua orang PT dinaikkan 5 jt; mutasi Rp 3.000.000 → tagihan `paid`, jurnal tagihan {(6-4100, 3.000.000, 0), (2-1120, 0, 3.000.000)}, jurnal kas {(2-1120, 3.000.000, 0), (1-1100, 0, 3.000.000)}, baris `matched`/`dokumen`, `dari_mutasi.doc_type=="vendor_bill"`, tepat 1 kas `ref_id==bill`); `U3_kirim_ulang` (400 baris tertaut, tetap 1 tagihan & 1 kas); `U4_izin` (peran {cash: view, expense_bill: view, create, update} tanpa `pay` → 403; peran {cash: view, expense_bill: view, create, update, pay} → 200); `U5_tagihan_biaya_mati_409_tanpa_tulisan`; `U6_bayar_gagal_ulang_dari_baris` (paksa jurnal kas gagal → 409 "jurnalnya gagal", tagihan `posted`, baris `dari_mutasi.status=="proses"`; catat ulang isi sama → 200, satu kas); `U7_lampiran_wajib` (`tagihan_biaya.wajib_lampiran` ya, tanpa `lampiran_ids` → 409 tanpa tulisan; dengan lampiran baris → tagihan punya lampiran yang sama); `U8_pilihan_dan_f8` (pilihan memuat `tagihan_biaya_baru` golongan `dokumen` tersedia + `tagihan_biaya` arahan tetap; pesan F8 memuat "Buat tagihan biaya dari mutasi ini").
- [ ] **Step 2: Jalankan, pastikan merah** — `$S/venv311/bin/python -m pytest backend/tests_mem/test_G6C_T1_tagihan_dari_mutasi.py -n 0 -q -p no:cacheprovider` → gagal (jenis tidak dikenal).
- [ ] **Step 3: Implementasi** — PERIKSA (`ebs.periksa_aktif`, status/arah baris, `ebs._isi` dengan `bill_date` ≤ `stmt_date`, Σ = nominal mutasi dalam sen, lampiran baris wajib bila `tagihan_biaya.wajib_lampiran`, periode tanggal tagihan & mutasi, `gl.preflight_tagihan_biaya`, `gl.preflight_cash` Dr akun hutang biaya / Cr rekening) → `_klaim` → `_generasi_bebas(vendor_bills, mati=("cancelled",))` → `ebs.buat(bill_id=…, dari_mutasi={line_id, bank_account_id, generasi})` (lampiran baris disalin) → tandai `DM_PROSES` → `ebs.ajukan` → bila `posted`: `aps.pay_payable(kind="vendor_bill", idempotency_key=kunci_dokumen(ln,"tagihan_biaya_baru"), amount=nominal, paid_at=stmt_date, bank_account_id=rekening baris, bank_line_id=id)` → `_tautkan_dokumen`; bila `pending_approval`: tandai `DM_MENUNGGU`, lepas klaim, `hasil="diajukan"`. Lanjutan (tagihan ada): lewati pembuatan; `posted` belum bayar → bayar; sudah bayar → tautkan.
- [ ] **Step 4: Jalankan uji T1 + tetangga** (`test_G4fix_U_I3_catat_mutasi_tagihan_biaya.py`, `test_G3E1_5_setor_pajak.py`) → hijau.
- [ ] **Step 5: Commit** `[G6-C] T1 tagihan biaya dibuat dan dibayar dari mutasi bank (RB-2)`.

### Task 2: RB-2 — kontrol dua orang dan lanjutan sesudah disetujui

**Files:**
- Modify: `backend/services/expense_bill_service.py` (`ajukan`, `setujui`, `batalkan` memanggil kait)
- Modify: `backend/services/bank_line_booking_service.py` (`lanjut_bayar_dari_mutasi`, `lepas_tanda_dokumen` untuk `vendor_bill`)
- Test: `backend/tests_mem/test_G6C_T2_tagihan_mutasi_dua_orang.py`

**Interfaces:**
- Consumes: `_catat_tagihan_biaya`, `_info_tb` (T1).
- Produces: kait `ebs._sesudah_posting(bill, actor)` — memanggil `bank_line_booking_service.lanjut_bayar_dari_mutasi(bill, pembayar)` bila `bill.dari_mutasi`; pembayar = pengaju (`submitted_by_id/submitted_by`), catatan "lanjutan sesudah disetujui <penyetuju>".

- [ ] **Step 1: Uji merah** — `U1_di_atas_batas_diajukan_tanpa_kas` (Rp 3.000.000 > batas 1.000.000 → 200 `hasil=="diajukan"`, tagihan `pending_approval`, 0 kas, baris `unmatched` + `dari_mutasi.status=="menunggu_persetujuan"`, tanpa `saga_lock`); `U2_disetujui_orang_lain_dibayar_dan_tertaut` (akun C `POST /expense-bills/{id}/approve` → tagihan `paid`, 1 kas `bank_line_id==baris`, baris `matched`); `U3_pengaju_tidak_bisa_menyetujui` (403); `U4_ditolak_lalu_diajukan_ulang_dari_layar_tagihan` (tolak → draf, baris tetap ditahan; pengaju ubah di bawah batas → ajukan → `paid` + tertaut); `U5_dibatalkan_di_layar_tagihan_baris_bebas` (batalkan tagihan menunggu → baris `dari_mutasi` kosong, `catat_generasi` naik, catat lagi membuat tagihan BARU); `U6_baris_ditahan_tidak_bisa_dibayar_lewat_bayar_pemasok` (`POST /vendor-bills/{lain}/pay` dengan `bank_line_id` baris → 409).
- [ ] **Step 2: Jalankan → merah.**
- [ ] **Step 3: Implementasi** kait di `ajukan` (jalur langsung) dan `setujui` sesudah `_post_bill`; kait melompati baris yang sedang `saga_lock` (alur mutasi sedang berjalan) dan menelan galat (dicatat di linimasa tagihan + `dari_mutasi.pesan`). `batalkan` memanggil `lepas_tanda_dokumen("vendor_bill", id)`; `_dokumen_hidup("tagihan_biaya_baru")` = status ∈ {draft, pending_approval, posted, partial, paid}.
- [ ] **Step 4: Uji T1+T2 + `test_G4C_T6_tagihan_biaya_putus.py` → hijau.**
- [ ] **Step 5: Commit** `[G6-C] T2 tagihan dari mutasi menghormati orang kedua; disetujui → dibayar dari mutasi`.

### Task 3: RB-2 — batalkan pencatatan tagihan dari mutasi

**Files:**
- Modify: `backend/services/bank_line_booking_service.py` (`IZIN_BATAL`, `_batal_dokumen_asal`)
- Modify: `backend/services/expense_bill_service.py` (`batal_bayar_dari_mutasi(bill, alasan, actor)`)
- Test: `backend/tests_mem/test_G6C_T3_batal_tagihan_mutasi.py`

**Interfaces:**
- Produces: `expense_bill_service.batal_bayar_dari_mutasi(bill, alasan, actor) -> dict` — pembayaran ber-`bank_line_id`
  baris dibatalkan (kas void + `post_cash_void` bertanggal aturan V5, `amount_paid` turun, status `posted`), lalu
  `batalkan` (jurnal balik tagihan). PERIKSA dulu: tidak dipegang kontrabon, tanpa keputusan selisih/uang muka, periode.

- [ ] **Step 1: Uji merah** — `U1_lunas_dibatalkan_semua_dibalik` (sesudah T1 U2: `POST …/catat/batal` alasan → tagihan `cancelled`, kas bayar `void`, jurnal balik kas & tagihan ada, baris `unmatched` tanpa `dari_mutasi`, `catat_riwayat[-1].doc_id==bill`; saldo 2-1120 PT kembali 0); `U2_menunggu_dibatalkan`; `U3_izin_batal` (tanpa `expense_bill.pay` → 403); `U4_periode_tertutup_409_tautan_tetap`.
- [ ] **Step 2: Jalankan → merah.**
- [ ] **Step 3: Implementasi** cabang `tagihan_biaya_baru` di `_batal_dokumen_asal`: bayar ada → `batal_bayar_dari_mutasi`; lalu `batalkan`. Gagal → tautan dipulihkan (pola yang ada).
- [ ] **Step 4: Uji T1–T3 → hijau.**
- [ ] **Step 5: Commit** `[G6-C] T3 batalkan tagihan biaya dari mutasi: bayar & tagihan dibalik, mutasi bebas`.

### Task 4: RB-2 — layar Catat dari mutasi + nominal

**Files:**
- Modify: `frontend/src/features/finance/bank/CatatMutasiModal.jsx`
- Create: `frontend/src/features/finance/bank/TagihanDariMutasiForm.jsx`
- Modify: `backend/nominal_registry.py` (jalur `…/catat` tetap `catat_mutasi`; jenis `catat_mutasi` kelompok `("kas_bank","hutang")`)
- Test: `frontend/src/features/finance/bank/__tests__/TagihanDariMutasiForm.test.js`; `backend/tests_mem/test_G3C_T6_penjaga.py` (tetangga)

**Interfaces:**
- Consumes: pilihan baris `jenis[id="tagihan_biaya_baru"]` dengan `pemasok`, `akun_beban`, `wajib_lampiran`, `ppn_efektif`, `kontrol` (dari `ebs.meta(ent)`).
- Produces: `TagihanDariMutasiForm({line, meta, onChange})` mengembalikan isian `{vendor_id, lines, tax_mode, ppn_amount, supplier_invoice_no, bill_date, note}`; total ≠ nominal → tombol mati + pesan.

- [ ] **Step 1: Uji merah** — "form tagihan dari mutasi: total harus sama nominal; kirim POST catat berjenis tagihan_biaya_baru dengan lampiran_ids"; "hasil diajukan menampilkan 'menunggu persetujuan'".
- [ ] **Step 2: `CI=true npx craco test --watchAll=false --maxWorkers=1 TagihanDariMutasi` → merah.**
- [ ] **Step 3: Implementasi** form (pemasok non-produk, baris uraian/akun/nominal, PPN, no. invoice, tanggal tagihan), konfirmasi nominal & PT (N5), kunci niat `useIntentKey`.
- [ ] **Step 4: Uji jest + `python scripts/guardrails/verify_ui_standard.py` (tanpa baris baru) → hijau.**
- [ ] **Step 5: Commit** `[G6-C] T4 layar Rekonsiliasi: buat tagihan biaya dari mutasi`.

### Task 5: AT-2 — kunci pemetaan aset dalam penyelesaian & piutang pelepasan

**Files:**
- Modify: `backend/services/gl_mapping_registry.py`
- Test: `backend/tests_mem/test_G6C_T5_pemetaan_aset.py`

**Interfaces:**
- Produces: kunci `aset.dalam_penyelesaian` (asset, bawaan "", `remap=False`, `required=False`, `tolak_kontrol=True`) dan
  `aset.piutang_pelepasan` (asset, sama). Pembaca: `glm.resolve(key, eid)["source"] in ("entity","global")`.

- [ ] **Step 1: Uji merah** — kunci ada, bawaan kosong, memetakan ke akun kontrol piutang 1-1200 ditolak, memetakan ke 1-2500 diterima.
- [ ] **Step 2–4:** merah → tambah dua `_e(...)` → hijau (+ uji registri pemetaan yang ada).
- [ ] **Step 5: Commit** `[G6-C] T5 pemetaan akun aset dalam penyelesaian & piutang pelepasan (tanpa bawaan, H4)`.

### Task 6: AT-2 — aset dari baris tagihan biaya

**Files:**
- Modify: `backend/services/expense_bill_service.py` (`_baris`: `jenis` biaya|aset|aset_dp; `_sesudah_posting` lahirkan aset; `batalkan` PERIKSA aset)
- Modify: `backend/services/fixed_asset_service.py` (`lahirkan_dari_tagihan`, `periksa_batal_tagihan`, `batalkan_dari_tagihan`, `acquisition_posted` untuk sumber `tagihan`, `_resolve_funding` menutup `hutang`)
- Modify: `frontend/src/features/purchasing/ExpenseBillParts.jsx` (+ `ExpenseBillModal.jsx`) — jenis baris
- Test: `backend/tests_mem/test_G6C_T6_aset_dari_tagihan.py`

**Interfaces:**
- Baris tagihan: `{"jenis": "aset", "description", "amount", "category", "asset_name", "location_id"?, "serial_number"?}` →
  `expense_account_code` = akun aset kelompok kategori (`group_accounts(...)["asset"]`), `asset` = {category, name, …}.
  `{"jenis": "aset_dp", "description", "amount", "adp_id"?: id aset `in_progress`, "category", "asset_name"}` →
  `expense_account_code` = akun `aset.dalam_penyelesaian` (kosong → 409 "belum ditetapkan di Pemetaan Akun").
- `fixed_asset_service.lahirkan_dari_tagihan(bill: dict, actor: dict) -> List[str]` idempoten: id aset =
  `asset_id_for(ent, f"tagihan:{bill_id}:{line_no}")`; aset `funding_source="tagihan"`, `gl_status="not_required"`,
  `acquisition_bill={bill_id, bill_number, line_no}`; ADP: `status="in_progress"`, `funding_source="aset_dalam_penyelesaian"`,
  `adp_contributions=[{bill_id, bill_number, line_no, amount, date}]`, `acquisition_cost` = Σ kontribusi.
- `periksa_batal_tagihan(bill) -> None` (AssetError 409 bila aset sudah disusutkan/dilepas/dipindah atau ADP sudah selesai);
  `batalkan_dari_tagihan(bill, actor) -> None` (aset → `status="cancelled"`; kontribusi ADP dicabut).

- [ ] **Step 1: Uji merah** — `U1_baris_aset_diposting_aset_lahir` (Rp 12.000.000 kategori Kendaraan → jurnal tagihan {(1-2200, 12 jt, 0), (2-1120, 0, 12 jt)}; satu aset `active` `funding_source=="tagihan"`, `acquisition_date==bill_date`, nomor FA); `U2_ajukan_ulang_tidak_menggandakan`; `U3_jurnal_tagihan_gagal_aset_tidak_disusutkan` (run_depreciation melewati dengan alasan); `U4_baris_adp_tanpa_pemetaan_409_tanpa_tulisan`; `U5_batal_tagihan_aset_sudah_disusutkan_409`; `U6_sumber_hutang_ditutup` (`POST /fixed-assets` `funding_source="hutang"` → 409 menyebut "tagihan biaya"); `U7_batal_tagihan_aset_batal` (aset `cancelled`, tidak masuk ringkasan).
- [ ] **Step 2: merah.** **Step 3:** implementasi. **Step 4:** uji T6 + `test_G4C_T5*`, `test_G4C_T6*`, `test_G3E2_T2*`, `test_G1A*` sumber dana → hijau (uji lama yang menguji sumber `hutang` diselaraskan dengan O6-5: dicatat di laporan).
- [ ] **Step 5: Commit** `[G6-C] T6 aset tetap lahir dari baris tagihan biaya; sumber hutang ditutup (O6-5)`.

### Task 7: AT-2 — aset dalam penyelesaian → aset

**Files:**
- Modify: `backend/services/fixed_asset_service.py` (`selesaikan_adp`), `backend/routers/fixed_assets.py` (`POST /fixed-assets/{id}/selesaikan`, izin `fixed_asset.update`)
- Test: `backend/tests_mem/test_G6C_T7_adp_selesai.py`

**Interfaces:**
- `selesaikan_adp(asset_id, payload{date, useful_life_months?, salvage_value?, method?}, actor) -> dict`: PERIKSA status
  `in_progress`, biaya > 0, akun kelompok kategori, akun ADP = `funding_account`, periode → set `acquisition_date`, bulan mulai,
  kebijakan, status `active`, `gl_status="pending"` → `post_acquisition_gl` (Dr aset kelompok / Cr ADP, `funding_fixed=True`).
- `summary()` menambah `in_progress` (jumlah) dan `in_progress_cost`; ADP & `cancelled` tidak masuk `gross_cost`.

- [ ] **Step 1: Uji merah** — dua tagihan baris ADP (Rp 30 jt + Rp 20 jt) satu `adp_id` → biaya 50 jt; selesaikan 2026-11-20 → jurnal {(1-2400, 50 jt, 0), (1-2950, 0, 50 jt)}; status `active`; run_depreciation 2026-11 menyusutkannya; ADP tidak disusutkan sebelum selesai; periode tertutup → 409 tanpa perubahan; selesai dua kali → 409.
- [ ] **Step 2–4:** merah → implementasi → hijau.
- [ ] **Step 5: Commit** `[G6-C] T7 aset dalam penyelesaian diselesaikan jadi aset (Dr aset / Cr ADP)`.

### Task 8: AT-2 — lokasi, pemegang, nomor seri, pindah lokasi

**Files:**
- Modify: `backend/services/fixed_asset_service.py` (`create_asset`, `update_asset`, `pindah_lokasi`, `list_assets` saring `location_id`), `backend/routers/fixed_assets.py` (`POST /fixed-assets/{id}/pindah-lokasi`, meta `lokasi`)
- Test: `backend/tests_mem/test_G6C_T8_lokasi_aset.py`

**Interfaces:**
- Isian aset: `location_id` (id `warehouse_sites` aktif; tidak dikenal → 400), `holder_name` (≤ 80), `serial_number` (≤ 60).
- `pindah_lokasi(asset_id, {location_id, holder_name?, date?, note}, actor) -> dict` — tanpa jurnal; riwayat
  `location_history[{from, to, holder_from, holder_to, date, note, by, at}]`; aset `cancelled/disposed/transferred/in-proses` → 409.

- [ ] **Step 1: Uji merah** — buat dengan lokasi; PATCH pemegang & seri; pindah lokasi → riwayat 1 baris; lokasi tak dikenal 400; aset dilepas 409; daftar `?location_id=` hanya aset itu; izin `fixed_asset.update` (Tanpa Acuan 200, Manajer Kosong 403).
- [ ] **Step 2–4:** merah → implementasi → hijau.
- [ ] **Step 5: Commit** `[G6-C] T8 lokasi, pemegang, nomor seri aset + pindah lokasi berriwayat`.

### Task 9: AT-2 — pelepasan berdokumen (pembeli, kas berekening, piutang, PPN)

**Files:**
- Modify: `backend/services/fixed_asset_service.py` (`dispose_asset(asset_id, payload, actor)`, `terima_pelunasan`), `backend/services/gl_service.py` (`post_asset_disposal`: `receivable_acc`, `ppn_amount`, `ppn_acc`, `source_id`, porsi), `backend/routers/fixed_assets.py` (`DisposeIn` + `POST /fixed-assets/{id}/disposal/terima`)
- Test: `backend/tests_mem/test_G6C_T9_pelepasan_berdokumen.py`

**Interfaces:**
- `DisposeIn`: `proceeds` (DPP), `date`, `note`, `buyer_name`, `customer_id`?, `payment` ∈ {"kas","piutang","tanpa"} (bawaan:
  `kas` bila proceeds > 0, else `tanpa`), `bank_account_id` (wajib untuk `kas` & proceeds > 0), `tax_mode` ∈ {non_ppn, ppn},
  `portion_pct` (Tugas 10).
- Jurnal (penuh, PPN): Dr Akumulasi + Dr Kas rekening / Piutang pelepasan (DPP + PPN) + Dr Rugi / Cr Aset + Cr PPN Keluaran
  (`ACC_PPN_OUT` dialihkan pemetaan) + Cr Laba. Kas: `cash_ledger.create_cash(ref_type="fixed_asset_disposal",
  journal_by_parent="fixed_asset_disposal:<source_id>")`. Piutang: `aset.piutang_pelepasan` belum dipetakan → 409.
- `terima_pelunasan(asset_id, {amount, bank_account_id, date}, actor) -> dict`: kas masuk lawan piutang pelepasan, sebagian
  boleh, ≤ sisa; `disposal.receivable` / `received` / `receivable_outstanding`.

- [ ] **Step 1: Uji merah** — `U1_jual_tunai_berekening_ppn` (biaya 10 jt, akumulasi 4 jt, DPP 7 jt, PPN 11% → 770.000: jurnal {(1-2900,4 jt,0),(1-1100,7,77 jt,0),(1-2100,0,10 jt),(2-1200,0,770.000),(4-9100,0,1 jt)}; satu kas `in` 7.770.000 rekening BA; `disposal.buyer_name`); `U2_tanpa_rekening_400_tanpa_tulisan`; `U3_piutang_belum_dipetakan_409`; `U4_piutang_lalu_dilunasi_sebagian` (Dr 1-2500 7 jt; terima 3 jt → kas masuk {(1-1100,3 jt,0),(1-2500,0,3 jt)}; sisa 4 jt; lebih dari sisa → 400); `U5_tanpa_ppn_rumus_lama_identik` (jurnal sama dengan sebelum G6-C untuk proceeds tanpa rekening & `payment="tanpa"` + proceeds 0); `U6_jurnal_gagal_kas_tidak_yatim` (kas ada → `disposing` + `disposal_gl_status=failed` → Ulang dari Posting Gagal menyelesaikan); `U7_kas_bisa_dibukti_kas` (kas pelepasan ber-`ref_type` terdaftar dibaca `cash_voucher_service`).
- [ ] **Step 2–4:** merah → implementasi → hijau (+ `test_G3E2_*`, uji pelepasan lama).
- [ ] **Step 5: Commit** `[G6-C] T9 pelepasan aset berdokumen: pembeli, kas berekening, piutang, PPN keluaran`.

### Task 10: AT-2 — pelepasan sebagian

**Files:** `backend/services/fixed_asset_service.py`, `backend/services/gl_service.py` (`post_asset_disposal` `source_id`), Test `backend/tests_mem/test_G6C_T10_lepas_sebagian.py`

**Interfaces:** `portion_pct` (0 < p ≤ 100; bawaan 100). p < 100 → porsi biaya/akumulasi/residu = round(× p/100), aset tetap
`active` dengan nilai sisa, ruas estimasi baru (`estimate_changes` entri `{effective_period, months_done, book_value, before,
after, sebab:"lepas_sebagian"}`), riwayat `disposals[]`; jurnal `source_id=f"{asset_id}:lepas:{n}"`.

- [ ] **Step 1: Uji merah** — biaya 12 jt, umur 12, garis lurus, 3 bulan tersusut (akumulasi 3 jt); lepas 50% tunai 4 jt → jurnal {(1-2900,1,5 jt,0),(1-1100,4 jt,0),(1-2100,0,6 jt)} + laba 0 → (4 − 4,5 = −0,5 jt rugi) {(6-9500,0,5 jt,0)}; aset: biaya 6 jt, akumulasi 1,5 jt; penyusutan bulan berikut = 500.000 (4,5 jt / 9); lepas sisa 100% → `disposed`.
- [ ] **Step 2–4:** merah → implementasi → hijau.
- [ ] **Step 5: Commit** `[G6-C] T10 pelepasan aset sebagian (porsi biaya & akumulasi, penyusutan berlanjut)`.

### Task 11: AT-2 — penyusutan bulan lepas otomatis sebelum lepas

**Files:** `backend/config_catalog_aset.py` (`aset.susutkan_bulan_pelepasan`), `backend/services/fixed_asset_service.py` (`_susutkan_sampai(a, period, actor)` dipanggil di `dispose_asset` sebelum klaim), `backend/tests_mem/test_KFT1_izin_pengaturan.py` (`G6C_KUNCI = 1`, U04), Test `backend/tests_mem/test_G6C_T11_susut_bulan_lepas.py`

**Interfaces:** kunci bool, bawaan `True`, `scopes=("global","entity")`, `bertanggal=False`, `permission=("accounting","manage")`,
consumer `services/fixed_asset_service.py:_susutkan_sampai`. Periode yang dijalankan = periode harapan aset s.d. periode tanggal
lepas, hanya bila periode harapan = periode lepas; tertinggal lebih dari itu → 409 "jalankan penyusutan <periode> dulu"
(tanpa tulisan); periode tertutup → 409 tanpa tulisan; unit produksi tanpa pemakaian → 409.

- [ ] **Step 1: Uji merah** — `U1_bulan_lepas_disusutkan_dulu` (tersusut s.d. Okt, lepas 15 Nov → entri Nov ada, akumulasi termasuk Nov, laba/rugi dari nilai buku sesudahnya); `U2_sakelar_mati_perilaku_lama`; `U3_periode_tertinggal_409_tanpa_tulisan`; `U4_periode_tertutup_409`; `U5_registri_konvensi` (`verify_config_convention` lolos).
- [ ] **Step 2–4:** merah → implementasi → hijau (+ KFT1, `t1_config` putaran kunci).
- [ ] **Step 5: Commit** `[G6-C] T11 penyusutan bulan pelepasan dijalankan otomatis sebelum aset dilepas`.

### Task 12: AT-2 — layar Aset + nominal + penjaga

**Files:** `frontend/src/features/finance/FixedAssetsParts.jsx`, `FixedAssetAddDialog.jsx`, `FixedAssetsView.jsx`, Create
`frontend/src/features/finance/FixedAssetDisposeDialog.jsx`, `FixedAssetLocationDialog.jsx`; `backend/nominal_registry.py`
(`KUNCI_ASET_TETAP` + proceeds, ppn_amount, gain_loss, receivable, received, receivable_outstanding, in_progress_cost);
`ENTITY_REGISTRY.md` (isian aset baru); Test `frontend/src/features/finance/__tests__/FixedAssetAt2.test.js`.

- [ ] **Step 1: Uji jest merah** — dialog lepas mengirim `payment`, `bank_account_id`, `tax_mode`, `portion_pct`; tombol Selesaikan hanya untuk `in_progress`; form tambah tanpa pilihan "Dibeli secara hutang" aktif.
- [ ] **Step 2–4:** merah → implementasi → hijau; `verify_ui_standard.py`, `verify_custom_modals`, `test_G3C_T6_penjaga.py`, `test_G3C_T4_meja.py` hijau/tanpa baris baru.
- [ ] **Step 5: Commit** `[G6-C] T12 layar Aset: lokasi, pindah lokasi, pelepasan berdokumen, selesaikan ADP`.
