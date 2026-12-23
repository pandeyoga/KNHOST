# Retur QC dua tahap (pemeriksaan awal → putusan → Finance → kiriman → QC Rancamalang → klaim) — Rencana Kerja

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.
> Satu tugas = satu commit `[RQC-T<n>] …` (bahasa Indonesia, diakhiri baris atribusi).

**Goal:** Retur baru diperiksa sales di HP, diputus pemegang izin, uang pelanggannya diproses Finance sebelum QC, barangnya
dilacak pemegang & kirimannya sampai Rancamalang, lalu QC menentukan nasib barang dan draf klaim pemasok — tanpa mengubah
angka pelanggan dan tanpa merusak retur lama.

**Architecture:** Penanda `sales_returns.flow = "qc2"` (dipotret saat dibuat bila sakelar `returns.alur_dua_tahap` nyala).
Status dokumen tetap kosakata lama untuk sisi pelanggan; urusan barang di `goods_stage` + `roll_locations`. Mesin yang ada
dipakai ulang dengan cabang qc2: penyelesaian per roll (`return_roll_settlement_service`), karantina retur
(`return_intake_service`), perjalanan (`return_journey_service`), SPK QC retur (`inspection_service`), impairment
(`return_grade_impairment`), cutloss (`return_cutloss_split_service`), retur beli (`purchase_return_service`). Modul baru
kecil per tanggung jawab: `return_qc2_flow`, `return_qc2_precheck`, `return_qc2_approval`, `return_custody_service`,
`return_qc2_stock`, `return_manifest_service`, `return_qc2_ongkir`, `return_qc2_bandung`, `return_supplier_claim_service`,
`return_qc2_desk`, `return_qc2_migrasi`. Router baru: `routers/sales_returns_qc2.py`, `routers/return_manifests.py`,
`routers/return_claims.py`.

**Tech Stack:** FastAPI + Motor (MongoDB), pytest `backend/tests_mem` (mongomock, anyio), React 19 + Jest (craco).

**Spec:** `docs/superpowers/specs/2026-12-16-retur-qc-dua-tahap-design.md` (keputusan pemilik 16 Des 2026, konteks
`.superpowers/sdd/2026-12-16-retur-greige-bs/konteks-keputusan.md` bagian A + D). Rencana berdalil dari spec: kode galat,
label, tabel transisi, jurnal, dan contoh angka diambil persis dari spec §5–§12. Standar: `docs/blueprint/02_STANDAR.md`.
Sebelum Task 4, 5, 6, 8: baca `docs/finance/AUDIT_KEUANGAN_2026-11-13.md` (IV-02, IV-08, FX-12, IA-12, GL-02, P10).

## Global Constraints

- Keputusan pemilik RQ-1…RQ-6, RQ-3a…RQ-3g (spec §2) dan anti-sasaran spec §3 mengikat. Gagal bila: QC mengubah uang
  pelanggan; buku besar persediaan ≠ nilai roll; retur lama berubah perilaku; sales memutus/memproses uang; ongkir
  dipotong dua kali; satu roll di dua kiriman terbuka; nama pelanggan lain bocor saat pindai.
- **Setiap cabang baru dijaga `return_qc2_flow.is_qc2(ret)`.** Retur tanpa `flow` tidak boleh menyentuh kode qc2.
- Kode galat dan teksnya PERSIS spec §12, bentuk `HTTPException(status, detail={"code": KODE, "message": pesan, …})`;
  layar membaca dengan `apiErrorText` (`frontend/src/utils/apiError.js`).
- Pengaturan (spec §8) di `backend/config_catalog_ops.py`, `group="retur-koreksi"`, `section="retur-qc"`, menulis
  `permission=("sales_return","policy")`, `scopes=("global","entity")`, `bertanggal=False`; label ≤ 45 huruf lulus
  `scripts/guardrails/verify_config_text.py` dan `verify_config_convention.py`; kunci disebut utuh di fungsi pembacanya
  (`consumers=`). Satu baris sub-judul `_S("retur-qc", "Retur: pemeriksaan & kiriman")` di `backend/config_registry.py`.
- Izin baru hanya `sales_return.post` (spec §9). Empat tempat dalam commit yang sama (`02_STANDAR` §3.2): blok `# RQC`
  di akhir `permissions_config.py` (Admin, Manajer, **Finance eksplisit**, pola PLB-T9), `access_modules.ACTION_LABEL`
  (`"sales_return.post"`), endpoint, layar `can(...)`.
- Berkas bersama mendapat **blok baru bertanda `# RQC`** di akhir bagian yang relevan; menyunting baris yang ada hanya di
  titik yang disebut tugas. Berkas besar (≥ panduan) hanya mendapat baris pemasangan — cek `wc -l` sebelum mengedit:
  `services/return_service.py` (2230), `routers/sales_returns.py` (1332), `services/inspection_service.py` (1916),
  `services/work_desk_service.py` (1631), `permissions_config.py` (1431), `bootstrap.py` (2389), `indexes.py` (1480),
  `services/gl_service.py`, `frontend/src/features/sales/ReturnDetail.jsx` (456), `SalesReturns.jsx` (446),
  `features/approvals/ApprovalDecisionModal.jsx` (445), `Customer360Panel.jsx` (491). Berkas baru: Python ≤ 400 baris,
  React ≤ 300 baris.
- Jurnal baru = fungsi `post_*` baru di `gl_service.py` (blok `# RQC`), terdaftar di `posting_registry.KINDS` (posters +
  `retry`), dipanggil HANYA di dalam `gl_service.post_durable(...)` (INV-POST-01, `verify_posting_coverage.py`). Tidak ada
  `_insert_entry` dari berkas baru. Akun lewat `account_key` pemetaan (`gl_mapping_registry`), bukan kode tertanam; tidak
  ada string `"1-1100"`/`"1-1110"`/`"1-1105"` (INV-CASH-02). Periode diperiksa sebelum tulisan pertama
  (`book_date.periksa_periode_dokumen_409`, P2).
- Status roll hanya lewat `services/roll_state.transition` (INV-ROLL-02). Status retur lewat
  `sales_return_transition.transition(..., flow=...)` atau `atomic_claim.finish_set` + `status_history`.
- Endpoint tulis baru yang menyentuh ≥ 2 koleksi: klaim `atomic_claim.claim` pada dokumen induk (pola `settle_return`) dan
  entri `REVIEWED` di `scripts/guardrails/verify_atomic_claim.py` (garis dasar 0).
- Endpoint koleksi baru berawalan `/api/sales-returns-precheck`, `/api/sales-returns-manifests`,
  `/api/sales-returns-claims`, `/api/sales-returns-findings`; aksi per retur `/api/sales-returns/{id}/qc2/...`. Semua ikut
  `IDEMPOTENT_PREFIXES` (`/api/sales-returns`); layar uang mengirim kunci (`useIntentKey`) dan menahan klik ganda (N4).
- Koleksi baru dicatat di `scripts/verify_contract.py` (`CANONICAL_COLLECTIONS`) dan `ENTITY_REGISTRY.md` (Task 14).
  Indeks di `backend/indexes.py`; indeks unik wajib baru (4) di `REQUIRED_UNIQUE_INDEXES` + suku hitungan di
  `backend/tests_mem/test_PK14_indeks_wajib.py` (komentar per tugas).
- Topik paralel: jangan sentuh `makloon_issue_rolls`, `handheld_core`, `loading_check_service`, `middleware/`, karung BS,
  regrading gudang, akun Penjualan BS. `makloon_orders` hanya dibaca.
- Tanggal/waktu: fungsi baru yang mencatat waktu menerima `sekarang: str | None = None` (ISO; `None` = `now_iso()`); uji
  selalu menyuntik nilai tetap dan tidak membandingkan dengan jam sungguhan.
- LF; berkas sumber diedit dengan Edit/Write atau skrip `.py`. Commit hanya berkas sendiri `git commit -- <path…>`; jangan
  `git add -A`/`git stash`. Bukan milik rencana ini: `backend/scripts/latih_keuangan/f_sdm.py`,
  `backend/scripts/seed_demo_transaksi_kn.py`, `docs/reviews/**`, `docs/pelatihan/**`, dan berkas topik greige/BS.
- Uji hemat (`docs/blueprint/03_LINGKUNGAN_UJI.md` §6): uji terarah per tugas; `tests_mem` penuh, jest terkait, dan gate
  `--quick` masing-masing **sekali** di Task 14; jangan bersamaan (ENOMEM). Produksi/deploy = titik henti (izin per tindakan).

### Cara menjalankan uji

```bash
export MSYS_NO_PATHCONV=1                                                                    # Git Bash
tar -cf - --exclude=node_modules --exclude=.git backend scripts frontend | docker cp - kn-retur-uji:/app   # sebelum uji
docker exec -w /app kn-retur-uji python -m pytest backend/tests_mem/<berkas> -n 0 -q        # = "UJI_MEM <berkas>"
docker exec -w /app kn-retur-uji python scripts/guardrails/<penjaga>.py                    # = "GUARD <penjaga>"
tar -cf - -C frontend src | docker cp - kn-retur-fe:/app/frontend                          # sebelum jest
docker exec -w /app/frontend kn-retur-fe yarn test --watchAll=false --maxWorkers=1 <pola>  # = "UJI_FE <pola>"
```

Berkas uji `backend/tests_mem/test_RQC<n>_<ringkas>.py`, nama `test_RQC<n>_U<k>_<ringkas>`; angka harapan = hitungan
tangan di komentar (spec §7). Pembantu bersama di **`backend/tests_mem/pembantu_rqc.py`** (dibuat Task 1, ditambah tugas
lain, tanpa salinan):
- `async def dunia_rqc(db) -> dict` — PT `ent_ksc`; produk "Kain Uji RQC" (`base_unit` yard, `price` 50.000); toko
  "Toko Sari" milik sales uji (+ HP `62812…`) dan "Toko Lain"; gudang `GDJ` (roles `["storage"]`) dan `RCM`
  (roles `["inspection","return"]`); SO lunas PPN 11 % (harga 50.000/yd) dengan Surat Jalan berpotret `unit_cost`
  30.000 untuk roll `R1` 100 yd dan `R2` 80 yd (status `delivered`; R1 berasal PO pemasok "Pemasok Uji" harga baris
  32.000/yd — `supplier_id`, `po_id` di roll); SO Toko Lain dengan roll `RX`; SO Toko Sari kedua (retur B) roll `B1`, `B2`
  10 yd; satu lot `source="makloon"` (order makloon bermitra "Mitra Uji") untuk uji klaim makloon. Mengembalikan id/nomor.
- `async def nyalakan_qc2(entity_id="ent_ksc")` — `config_resolver.set_value("returns.alur_dua_tahap", True,
  scope_type="entity", scope_id=entity_id, reason="uji RQC")`.
- `async def buat_qc2(klien, h_sales, dunia, rolls) -> list[dict]` — lewat `POST /api/sales-returns-precheck` + unggah foto
  per roll + ajukan; `rolls` = daftar `{kode, cut=False, est=None, hangtag_ok=True, label_ok=True}`.
- `async def setujui(klien, h, ret_id, **kw)`, `async def proses_uang(klien, h, ret_id, keputusan, payout="")`,
  `async def pindai(klien, h, ret_id, stage, kode, gudang, **kw)`.
Token per peran dari fixture conftest (`sesi`, `kepala_admin`, `peran_tanpa_acuan`, `peran_manajer_kosong`).

## Review Focus

1. **Retur lama yang sedang berjalan saat rilis** (tanpa `flow`, status `approved`/`inspecting`, sebagian roll sudah
   dipindai). Harapan: `/settle` tetap menuntut `inspected`, `/roll-settlement` tetap izin `approve`, karantina tetap
   nol sampai settle, tidak ada kode qc2 yang tersentuh. Diuji di Task 2 (`test_RQC2_U6`, `U7`) dan Task 4 (`test_RQC4_U8`).
2. **Finance memproses roll yang lokasinya berubah di tengah jalan** (roll R1 sudah di gudang, R2 masih di sales; atau roll
   dipindai diterima sesaat sebelum langkah stok). Harapan: akun HPP terbagi menurut lokasi saat stok ditulis,
   `inventory_reconciliation` sinkron, Σ transit `open` = saldo 1-1320, tidak ada roll bernilai ganda. Diuji di Task 4
   (`test_RQC4_U3`, `U4`) dan Task 5 (`test_RQC5_U2`, `U3`).
3. **Barang tidak pernah datang sesudah nota kredit** (hilang di ekspedisi). Harapan: "Tandai hilang" menghapus nilai
   transit ke beban sekali, SPK tidak menunggu roll itu, `goods_stage` bisa `done`. Diuji di Task 5 (`test_RQC5_U5`, `U6`)
   dan Task 7 (`test_RQC7_U5`).
4. **Ongkir pelanggan melebihi pengembalian, atau tercatat sesudah Finance selesai.** Harapan: dipotong sampai habis dari
   tunai → saldo → potong piutang, sisa masuk antrean "perlu ditagih"; biaya yang datang sesudah uang diproses tidak
   memotong apa pun (langsung antre); mengubah biaya kiriman tidak memotong dua kali. Diuji di Task 6 (`test_RQC6_U5`,
   `U6`, `U7`).
5. **Dua orang memasukkan roll yang sama ke dua kiriman / memindai bersamaan.** Harapan: yang kalah 409
   `ROLL_SUDAH_DI_KIRIMAN` / konflik pindai, roll tetap di satu kiriman. Diuji di Task 6 (`test_RQC6_U3`) dan Task 3
   (`test_RQC3_U6`).

## Keputusan perancang yang mengikat rencana

Spec §14 P1–P18 berlaku. Tambahan pelaksanaan:
1. `returns.alur_dua_tahap` bawaan mati; menyalakan global = langkah rilis (Task 14 hasil), bukan migrasi otomatis —
   supaya 64 berkas uji alur lama tetap sah.
2. Pembagian akun HPP (persediaan vs transit) ditetapkan **di langkah stok `_apply`**, bukan di pratinjau, dan disimpan ke
   rencana penyelesaian sebelum nota kredit dijurnal (menutup balapan lokasi).
3. Penilaian roll yang sudah di gudang memakai `return_service._restock_returned_items(..., cost_override=(biaya, dasar))`
   (parameter baru) supaya biaya = biaya nota kredit, bukan dihitung ulang (WAC bisa bergeser).
4. Pendaratan transit dicek dua arah: sesudah baris transit disisip (cari karantina retur terbuka) dan sesudah pindai
   terima (cari baris transit `open`); CAS status transit `open→landed` dan CAS karantina `received→valued` menjamin sekali.
5. Hasil QC dibaca dari baris SPK roll itu (bukan menunggu SPK ditutup), sehingga nasib bisa diterapkan per roll saat
   kiriman datang bertahap.

---

### Task 1: Penanda alur, tabel transisi qc2, pemeriksaan awal (lookup, buat, ajukan)

**Files:**
- Create: `backend/services/return_qc2_flow.py`, `backend/services/return_qc2_precheck.py`,
  `backend/routers/sales_returns_qc2.py`, `backend/tests_mem/pembantu_rqc.py`, `backend/tests_mem/test_RQC1_pemeriksaan_awal.py`.
- Modify: `backend/services/return_state.py` (tabel qc2), `backend/services/sales_return_transition.py` (`flow`),
  `backend/services/return_service.py` (`create_return` + pemasangan gerbang ajukan — baris pemasangan saja),
  `backend/services/return_rolls_service.py` (`normalize_roll_details` mempertahankan field pemeriksaan),
  `backend/routers/sales_returns.py` (`submit_return` memanggil gerbang qc2 — satu baris), `backend/config_catalog_ops.py`
  + `backend/config_registry.py` (blok `# RQC`: `returns.alur_dua_tahap`, `returns.pemeriksaan_foto_min_per_roll`),
  `backend/server.py` (pasang router), `scripts/guardrails/verify_atomic_claim.py` (REVIEWED).

**Interfaces:**
- Produces:
  - `return_state.TRANSITIONS_QC2: Dict[str, Set[str]]` (spec §5.2), `transitions_for(flow: str = "") -> Dict[str, Set[str]]`,
    `can_transition(current, target, flow: str = "") -> bool`, `assert_transition(current, target, flow: str = "") -> None`
    (tanpa `flow` = perilaku lama persis).
  - `sales_return_transition.transition(..., flow: str = "")` meneruskan `flow` ke `assert_transition`.
  - `return_qc2_flow.QC2 = "qc2"`, `is_qc2(ret: dict) -> bool`, `async flow_for_new(entity_id: str) -> str`
    (membaca `returns.alur_dua_tahap`; `"qc2"` atau `""`), `def wajib_qc2(ret: dict) -> None` (retur lama → 409
    `BUKAN_ALUR_QC2`, dipakai semua endpoint `/qc2/...` dan kiriman).
  - `return_service.create_return(..., extra: Optional[Dict[str, Any]] = None)` — `flow` diisi `flow_for_new(entity_id)`;
    `extra` digabung ke dokumen (pemeriksaan awal: `precheck`; Task 6 menambah `ongkir_bearer`). qc2 + baris tanpa `roll_ids` →
    `QC2_BUTUH_ROLL`. Retur qc2 yang dibuat lewat `POST /sales-returns` (form web, tanpa data pemeriksaan) mendapat
    `roll_details[rid].scan_method = "pilih"`, `label_missing = True`, `shipped_qty` = panjang SJ (pemutus melihat tandanya).
  - `normalize_roll_details` mempertahankan `scan_method`, `label_missing`, `est_length`, `shipped_qty`; retur lama tanpa
    field itu tidak berubah bentuk.
  - `return_qc2_precheck`:
    - `def parse_kode(code: str) -> str` — buang awalan "Roll" (tanpa beda huruf besar), spasi; huruf besar.
    - `async def foto_minimal(entity_id: str) -> int` — `returns.pemeriksaan_foto_min_per_roll`.
    - `async def lookup_roll(code: str, customer_id: str, actor: dict) -> dict` →
      `{roll_id, roll_no, product_id, product_name, unit, order_id, order_number, shipment_no, shipped_qty, remaining, grade}`;
      galat `ROLL_TIDAK_DIKENAL`, `ROLL_BUKAN_PELANGGAN_INI` (pesan menyebut toko pilihan, bukan pemilik roll),
      `ROLL_SUDAH_DIKLAIM`.
    - `async def create_from_precheck(payload: dict, actor: dict, *, sekarang: str | None = None) -> List[dict]` —
      kelompok per `order_id`; per roll `roll_qtys[rid]` = `shipped_qty` (utuh) atau `est_length`; `roll_details[rid]`
      (`scan_method`, `hangtag_missing = not hangtag_ok`, `label_missing = not label_ok or scan_method == "pilih"`,
      `cut_by_customer = cut`, `est_length`, `shipped_qty`, `reason`, `note`); `precheck = {session_id, place,
      warehouse_id, by_id, by_name, at}`; memanggil `create_return(..., submit_now=False, extra=…)` di bawah
      `return_rolls_service.order_lock`.
    - `async def assert_precheck_complete(ret: dict) -> None` — 400 `PERIKSA_AWAL_BELUM_LENGKAP` (urutan pemeriksaan per
      roll: dipindai/dipilih → foto per roll (`attachments[].roll_id`, tidak terhapus) ≥ minimal → perkiraan bila dipotong).
  - Router `sales_returns_qc2`:
    - `GET /api/sales-returns-precheck/meta` (`sales_return.create`) → `{aktif, foto_min, alasan: [{value, label}]}`;
    - `GET /api/sales-returns-precheck/lookup?code=&customer_id=` (`sales_return.create` + akses toko
      `customer_service.can_access_customer`);
    - `POST /api/sales-returns-precheck` (`sales_return.create`) body `PrecheckIn{customer_id, place: "toko"|"gudang",
      warehouse_id="", complaint_code, notes="", rolls: List[PrecheckRollIn]}` (1–200 roll),
      `PrecheckRollIn{roll_id, scan_method: "qr"|"ketik"|"pilih", hangtag_ok: bool, label_ok: bool, cut: bool,
      est_length: float | None, reason="", note=""}` → `{"returns": [{id, number, order_number, roll_nos}]}`. Sakelar mati
      → 409 `ALUR_QC2_MATI`.
  - `POST /sales-returns/{id}/submit` (yang ada) untuk retur qc2 memanggil `assert_precheck_complete` sebelum transisi.

- [ ] **Step 1: Tulis tes gagal** `test_RQC1_pemeriksaan_awal.py` (fixture `dunia_rqc`, `nyalakan_qc2`):
  - `U1_transisi_qc2_terpisah`: `assert_transition("approved","credit_settled", flow="qc2")` lolos;
    `pytest.raises(ValueError)` untuk `assert_transition("approved","credit_settled")` (tabel lama);
    `assert_transition("credit_settled","approved", flow="qc2")` lolos; `("inspected","settled", flow="qc2")` ditolak.
  - `U2_lookup_roll_toko_benar`: `GET …/lookup?code=Roll R1&customer_id=<sari>` → 200, `shipped_qty == 100`,
    `order_number` = SO Toko Sari.
  - `U3_lookup_roll_toko_lain_tanpa_bocor`: kode `RX` untuk Toko Sari → 409 `ROLL_BUKAN_PELANGGAN_INI`; `"Toko Lain"`
    tidak ada di `json.dumps(r.json())`.
  - `U4_buat_kelompok_per_so`: roll R1 (utuh) + B1 (SO kedua) → dua retur, `flow == "qc2"`, status `draft`,
    `precheck.session_id` sama; R1 `roll_qtys == 100`, `roll_details[R1].scan_method == "qr"`.
  - `U5_dipotong_butuh_perkiraan_dalam_batas`: R2 `cut=True, est_length=90` → 400 `PERKIRAAN_DI_LUAR_BATAS` (maks 80);
    `est_length=50` → `roll_qtys[R2] == 50`, `roll_details[R2].est_length == 50`.
  - `U6_ajukan_tanpa_foto_ditolak`: ajukan retur R1 tanpa foto → 400 `PERIKSA_AWAL_BELUM_LENGKAP`, `"foto kurang (ada 0,
    minimal 1)"` di pesan; sesudah unggah satu foto `roll_id=R1` → 200 `pending_approval`.
  - `U7_dipilih_manual_bertanda_label_hilang`: `scan_method="pilih"` → `roll_details[R].label_missing is True`.
  - `U8_sakelar_mati_alur_lama`: tanpa `nyalakan_qc2` di PT lain → `POST /sales-returns` menghasilkan dokumen tanpa `flow`
    dan `POST /sales-returns-precheck` → 409 `ALUR_QC2_MATI`.
  - `U9_pengaturan_foto_nol`: `set_value("returns.pemeriksaan_foto_min_per_roll", 0)` → ajukan tanpa foto lulus.
  - `U10_sales_tanpa_create_403`: peran Tanpa Acuan tanpa `sales_return.create` → 403 di lookup & buat.
  - `U11_form_web_qc2_bertanda`: sakelar nyala, `POST /sales-returns` (form web) roll R1 → `flow == "qc2"`,
    `roll_details[R1].scan_method == "pilih"`, `label_missing is True`.
- [ ] **Step 2:** `UJI_MEM test_RQC1_pemeriksaan_awal.py`. Harapan: GAGAL.
- [ ] **Step 3:** Implementasi sesuai Interfaces. `lookup_roll`: roll dicari dengan `id`/`roll_no`/`rfid_tag_id` =
  `parse_kode`; Surat Jalan tidak batal berisi roll (`shipments.rolls.roll_id`) yang `order_id`-nya milik `customer_id`;
  sisa klaim dari `return_rolls_service.returnable(order_id)`.
- [ ] **Step 4:** `UJI_MEM test_RQC1_pemeriksaan_awal.py test_R0_integrasi_fix6.py`; `GUARD verify_config_text.py`;
  `GUARD verify_config_convention.py`; `GUARD verify_atomic_claim.py`. Harapan: LULUS, 0 pelanggaran baru.
- [ ] **Step 5: Commit** `[RQC-T1] Alur qc2: penanda, tabel transisi, pemeriksaan awal (pindai, foto, perkiraan)`.

---

### Task 2: Putusan boleh retur (tanda hangtag/label, perkiraan) + jalur lama ditutup untuk qc2

**Files:**
- Create: `backend/services/return_qc2_approval.py`, `backend/tests_mem/test_RQC2_putusan.py`.
- Modify: `backend/schemas.py` (`SalesReturnDecision` + 3 field opsional, `# RQC`), `backend/routers/sales_returns.py`
  (baris pemasangan: `approve_return` memanggil `before_approve`; guard `tolak_jalur_lama` di `/settle`, `/settle-preview`,
  `/inspect/start`, `/inspect/complete`, `/quarantine/release`, `/return-shipment`, `/milestone`),
  `backend/services/return_qc2_flow.py` (`tolak_jalur_lama`), `backend/services/return_logistics_service.py` (qc2 menolak
  jenis `customer_return`/`qc_trip`).

**Interfaces:**
- Consumes: Task 1 (`is_qc2`, `roll_details` pemeriksaan, `flow`).
- Produces:
  - `SalesReturnDecision` + `ack_flags: bool = False`, `ack_note: str = ""`, `roll_qty_overrides: Dict[str, float] = {}`.
  - `return_qc2_approval.flagged_rolls(ret) -> List[dict]` `[{roll_id, roll_no, hangtag_missing, label_missing}]`;
    `cut_rolls(ret) -> List[dict]` `[{roll_id, roll_no, est_length, shipped_qty, unit}]`.
  - `async def before_approve(ret: dict, *, ack_flags: bool, ack_note: str, roll_qty_overrides: Dict[str, float],
    actor: dict, sekarang: str | None = None) -> dict` — dipanggil SESUDAH `decide_rolls` (bila ada) dan SEBELUM
    `return_service.approve_return`. Ada tanda dan (`not ack_flags` atau catatan < 5 huruf) → 400 `TANDA_BELUM_DIPERIKSA`.
    Override hanya untuk roll dipotong; 0 < x ≤ `shipped_qty` (selain itu `PERKIRAAN_DI_LUAR_BATAS`); menulis
    `roll_qtys`, `quantity_returned` baris (Σ), `estimate_history[]`, `approval_ack`, `ongkir_bearer_locked=True`, lalu
    `return_service.assert_return_within_limits(..., exclude_id=ret["id"])`. CAS pada `status == pending_approval`.
  - `return_qc2_flow.tolak_jalur_lama(ret: dict, petunjuk: str) -> None` — qc2 → 409 `ALUR_QC2_JALUR_LAIN` dengan
    `{petunjuk}` (mis. "uang diproses di Penyelesaian per roll (Finance)", "QC diisi di SPK QC retur Rancamalang",
    "pengiriman lewat Kiriman ke Rancamalang"); retur lama → tidak berbuat apa-apa.

- [ ] **Step 1: Tulis tes gagal** `test_RQC2_putusan.py`:
  - `U1_tanda_wajib_diperiksa`: retur qc2 dengan R1 `hangtag_ok=False` → `POST /approve` tanpa `ack_flags` → 400
    `TANDA_BELUM_DIPERIKSA` (pesan memuat nomor roll R1); dengan `ack_flags=True, ack_note="hangtag lepas, kain baik"` →
    200 `approved`, `approval_ack.flags[0].hangtag_missing is True`.
  - `U2_perkiraan_diubah_pemutus`: R2 dipotong `est 50` → approve dengan `roll_qty_overrides={R2: 45}` →
    `roll_qtys[R2] == 45`, `quantity_returned` baris == 45, `estimate_history == [{"roll_id": R2, "from": 50, "to": 45, …}]`.
  - `U3_override_roll_utuh_ditolak`: `roll_qty_overrides={R1: 90}` (R1 utuh) → 400 `PERKIRAAN_DI_LUAR_BATAS`.
  - `U4_sales_tidak_bisa_memutus`: token sales → 403; peran Tanpa Acuan + `sales_return.approve` → 200.
  - `U5_penanggung_ongkir_terkunci`: sesudah approve → `ongkir_bearer_locked is True` (Task 6 memakai penanda ini:
    `set_complaint` tidak memotret ulang penanggung pada retur terkunci).
  - `U6_jalur_lama_tertutup_untuk_qc2`: retur qc2 `approved` → `POST /settle` dan `/inspect/start` → 409
    `ALUR_QC2_JALUR_LAIN`.
  - `U7_retur_lama_tidak_berubah`: retur tanpa `flow` `approved` → `POST /settle` tetap 400 dengan teks lama "Keputusan
    akhir (refund / store credit / nego) baru bisa diambil sesudah QC selesai."; `/inspect/start` tetap jalan menurut
    gerbang lama (galat "Scan terima barang retur dulu").
  - `U8_logistik_per_retur_qc2`: `return_logistics_service.save` jenis `qc_trip` untuk qc2 → `ValueError` berisi
    "Kiriman ke Rancamalang"; jenis `replacement_shipping` tetap boleh.
- [ ] **Step 2:** `UJI_MEM test_RQC2_putusan.py`. Harapan: GAGAL.
- [ ] **Step 3:** Implementasi.
- [ ] **Step 4:** `UJI_MEM test_RQC2_putusan.py test_RQC1_pemeriksaan_awal.py`, lalu uji retur lama yang ada:
  `UJI_MEM test_R0_integrasi_fix6.py test_G3C_FX2_retur_sub.py`. Harapan: LULUS.
- [ ] **Step 5: Commit** `[RQC-T2] Putusan retur qc2: tanda hangtag/label, perkiraan disetujui; jalur lama ditutup untuk qc2`.

---

### Task 3: Pemegang barang, perjalanan qc2, tahap barang, tanda terima

**Files:**
- Create: `backend/services/return_custody_service.py`, `backend/tests_mem/test_RQC3_pemegang.py`.
- Modify: `backend/services/return_journey_service.py` (tahap `picked_up`, `handover`, `returned`; `received` dari
  pemegang; gerbang buka qc2; panggil `refresh_goods_stage`), `backend/services/return_qc2_flow.py` (tahap barang),
  `backend/routers/sales_returns_qc2.py` (endpoint), `backend/indexes.py` (`sales_returns (flow, goods_stage, entity_id)`,
  `# RQC`), `scripts/verify_data_integrity.py` (invarian `INV-RQC-01`, `# RQC`), `scripts/guardrails/verify_derived_fields.py`
  bila `goods_stage` dibaca layar daftar (daftarkan endpoint detailnya), `scripts/guardrails/verify_atomic_claim.py`.

**Interfaces:**
- Consumes: Task 1.
- Produces:
  - `return_journey_service.STAGE_LABEL` + `picked_up` "Diambil dari pelanggan", `handover` "Pindah pemegang",
    `returned` "Dikembalikan ke pelanggan"; `DOC_PREFIX` `AMB`, `SRH`, `KMB`.
  - `scan(return_id, stage, codes, warehouse_id, actor, to_warehouse_id="", carrier="", note="", *, holder: dict | None = None,
    doc_ref: str = "")`. Aturan tambahan (qc2 saja): `picked_up` dari lokasi kosong → `{"stage": "with_holder", "holder":
    holder, …}` (tanpa gudang); `handover` dari `with_holder`/kosong → `with_holder` pemegang baru; `received` boleh dari
    kosong atau `with_holder`; `returned` dari `with_holder`/`received`/`arrived` hanya bila retur `rejected`/`cancelled`
    atau roll ada di `items[].rejected_rolls` (kode roll tertolak ikut dikenali). Gerbang buka:
    `ret.status in OPEN_STATES or (is_qc2(ret) and goods_open(ret))`. `holder = {type: "sales"|"armada"|"ekspedisi", name,
    user_id, manifest_id}`.
  - `return_qc2_flow`: `GOODS_ORDER = ("at_customer","with_holder","at_warehouse","in_transit","at_qc","qc_done","done")`,
    `GOODS_TERMINAL = ("done","lost","returned_to_customer","not_returning")`, `def expected_rolls(ret) -> List[str]`,
    `def roll_goods_stage(ret, roll_id, fates: Dict[str, dict]) -> str`, `def compute_goods_stage(ret, fates) ->
    Tuple[str, Dict[str, int]]` (spec §5.3), `def goods_open(ret) -> bool`, `async def refresh_goods_stage(return_id: str)
    -> str` (satu-satunya penulis `goods_stage`/`goods_counts`; `fates` dari `return_roll_fates`, kosong sebelum Task 8).
  - `return_custody_service`: `HOLDER_TYPES = {"sales": "Sales", "armada": "Armada KN", "ekspedisi": "Ekspedisi"}`;
    `async def pickup(return_id, codes, holder: dict, actor: dict, *, sekarang=None) -> dict` (status ≠ `draft`; tipe
    `sales` → nama/id = pelaku); `async def return_to_customer(return_id, codes, note, actor) -> dict` (catatan ≥ 5 huruf);
    `async def receipt(return_id: str) -> dict` → `{receipt_no, return_number, customer_name, customer_phone, holder_label,
    taken_at, sales_name, rolls: [{roll_no, product_name, qty, unit, cut, est_length, hangtag_missing, label_missing}]}`
    (dari kejadian AMB terakhir; `receipt_no` = `doc_no` kejadian itu); `async def log_receipt(return_id, channel:
    "cetak"|"wa", actor) -> None` (push `receipt_log`).
  - Endpoint (`sales_return.update` atau `wms.scan`): `POST /api/sales-returns/{id}/qc2/pickup` `{codes, holder_type,
    holder_name="", note=""}`; `POST /api/sales-returns/{id}/qc2/return-to-customer` `{codes, note}`;
    `GET /api/sales-returns/{id}/qc2/receipt`; `POST /api/sales-returns/{id}/qc2/receipt-log` `{channel}`.
  - Invarian `INV-RQC-01`: untuk tiap retur qc2, `goods_stage` tersimpan == `compute_goods_stage(...)`.

- [ ] **Step 1: Tulis tes gagal** `test_RQC3_pemegang.py`:
  - `U1_ambil_dari_pelanggan`: retur qc2 `pending_approval` → pickup R1 holder sales → `roll_locations[R1].stage ==
    "with_holder"`, `holder.type == "sales"`, kejadian `doc_no` berakhiran `/AMB-1`, `goods_stage == "with_holder"`;
    roll R1 `status` tetap `delivered` (belum masuk stok).
  - `U2_draft_tidak_bisa_diambil`: retur `draft` → 400.
  - `U3_dari_pemegang_ke_gudang`: pickup lalu `journey/scan received` di `GDJ` → stage `received`, roll R1 `status ==
    "quarantine"`, `return_intake.state == "received"`, `unit_cost == 0`; `goods_stage == "at_warehouse"`.
  - `U4_tanda_terima`: `GET …/qc2/receipt` → `customer_name == "Toko Sari"`, rolls berisi R1 qty 100 dan R2 `cut is True,
    est_length == 50`, `receipt_no` sama dengan `doc_no` AMB; `POST receipt-log {"channel":"wa"}` → `receipt_log[-1].channel
    == "wa"`.
  - `U5_ditolak_kembalikan`: retur ditolak sesudah R1 diterima di GDJ → roll R1 kembali `delivered` (jalur lama);
    `goods_open` True; `return-to-customer` → stage `returned_to_customer`, `goods_stage == "returned_to_customer"`,
    `goods_open` False.
  - `U6_pindai_ganda_bersamaan`: dua `pickup` serentak (`asyncio.gather`) untuk R1 → satu 200, satu 409 (konflik pindai /
    "sudah"), satu kejadian AMB saja.
  - `U7_retur_lama_tidak_boleh_ambil`: retur tanpa `flow` → `POST …/qc2/pickup` → 409 `BUKAN_ALUR_QC2`; scan lama
    `received` tetap jalan seperti sebelumnya.
  - `U8_invarian_tahap_barang`: fungsi invarian `INV-RQC-01` (dipanggil langsung) → 0 pelanggaran sesudah U1–U5; ubah
    `goods_stage` manual di DB → 1 pelanggaran.
- [ ] **Step 2:** `UJI_MEM test_RQC3_pemegang.py`. Harapan: GAGAL.
- [ ] **Step 3:** Implementasi. `refresh_goods_stage` dipanggil di akhir `scan`, `pickup`, `return_to_customer`,
  `reject_return`/`decide_rolls` (baris pemasangan), dan oleh tugas-tugas berikut.
- [ ] **Step 4:** `UJI_MEM test_RQC3_pemegang.py test_RQC1_pemeriksaan_awal.py test_RQC2_putusan.py`;
  `GUARD verify_atomic_claim.py`; `GUARD verify_derived_fields.py`. Harapan: LULUS.
- [ ] **Step 5: Commit** `[RQC-T3] Pemegang barang retur, tahap barang, tanda terima (cetak/WA)`.

---

### Task 4: Finance memproses uang pelanggan sebelum QC (izin `post`, nilai sejak nota kredit, akun transit)

**Files:**
- Create: `backend/services/return_qc2_stock.py` (bagian penilaian), `backend/services/return_qc2_migrasi.py` (izin),
  `backend/tests_mem/test_RQC4_finance.py`.
- Modify: `backend/services/return_roll_settlement_service.py` (cabang qc2 di `roll_rows`, `plan_event`, `_apply`,
  `post_settlement_gl`), `backend/services/return_service.py` (`_restock_returned_items(..., cost_override=None)` — baris
  pemasangan), `backend/services/gl_service.py` (`DEFAULT_COA` + `("1-1320", "Persediaan Retur Dalam Perjalanan", "asset",
  "1-1000", True)`; `sales_return_settlement_lines`/`post_sales_return_settlement` + `cogs_transit`, `transit_account`),
  `backend/services/gl_mapping_registry.py` (`CONTROL_LEDGERS["persediaan_retur_perjalanan"]` + entri
  `retur.persediaan_perjalanan`, `# RQC`), `backend/permissions_config.py` + `backend/access_modules.py` (izin `post`),
  `backend/routers/sales_returns.py` (baris pemasangan: endpoint `/roll-settlement*` memilih izin menurut alur),
  `backend/bootstrap.py` (panggil migrasi izin sebelum `sync_permission_modules`), `backend/indexes.py`
  (`return_transit_values`), `backend/services/posting_registry.py` (jenis `return_transit_value`),
  `scripts/verify_contract.py`, `backend/tests_mem/test_PK14_indeks_wajib.py`.

**Interfaces:**
- Consumes: Task 1–3; `return_service.return_unit_cost`, `_cn_figures`; `return_intake_service.find_open`.
- Produces:
  - Izin `sales_return.post` (spec §9). `return_qc2_migrasi.migrate_rqc_post_permission() -> dict` — pola
    `custom_role_service.migrate_g5c_kas_kecil_permission`, penanda `rqc:izin-proses-uang-retur`, sumber
    `("sales_return","approve")` → tujuan `("sales_return","post")`, mencatat `defaults_applied`.
  - Endpoint `/sales-returns/{id}/roll-settlement` (GET tetap `view`), `/preview`, POST, `/{sid}/complete`:
    `require_any_permission([("sales_return","approve"),("sales_return","post")])` lalu retur qc2 wajib `post`, retur lama
    wajib `approve` (403 dengan pesan Z6). `rex.condition_decision` dilewati untuk qc2 (salinan `approval_ack` ditulis ke
    `decision.condition_decision`).
  - `roll_rows(ret)` qc2: `actual_qty` = klaim; opsi stok `ok` saat `approved` tanpa syarat terima/QC; `cutloss` why =
    "Tidak dipakai di alur pemeriksaan dua tahap — potongan cacat ditentukan QC Rancamalang."; `reject` why =
    "Penolakan roll diputus sebelum persetujuan (Terima/tolak per roll)."; diskon = aturan lama.
  - `plan_event(...)` qc2: tiap baris `rolls[]` membawa `unit_cost`, `base_unit_cost` (dari `return_unit_cost` roll itu),
    `cogs`; rencana membawa `cogs_amount` (total), `cogs_stock`, `cogs_transit` (perkiraan menurut lokasi sekarang, hanya
    pratinjau).
  - `return_qc2_stock`: `TRANSIT_KEY = "retur.persediaan_perjalanan"`;
    `async def value_at_credit(ret: dict, settlement_id: str, rows: List[dict], actor: dict, *, sekarang=None) ->
    Dict[str, float]` — per roll `qty_stock > 0`: karantina retur terbuka (`_intake.find_open`) →
    `_restock_returned_items(ret, [item], now, owner_entity_id=ret.entity_id, cost_override=(uc, base))` (masuk
    `cogs_stock`); selain itu sisip `return_transit_values` (`id = f"rtv_{return_id}_{roll_id}_{settlement_id}"`, status
    `open`, `amount = round(qty × uc, 2)`) (masuk `cogs_transit`) lalu cek ulang karantina terbuka → bila ada,
    `land_transit` (keputusan pelaksanaan 4). Idempoten per roll lewat `settlements.$.restocked`.
    → `{"cogs_stock", "cogs_transit"}`.
  - `async def land_transit(ret: dict, transit: dict, actor: str) -> Optional[dict]` — CAS `open → landed`; nilai roll lewat
    `_restock_returned_items(..., cost_override=(transit.unit_cost, transit.base_unit_cost))`; jurnal lewat
    `post_durable("return_transit_values", transit.id, lambda: gl_service.post_return_transit_landing(transit=…),
    source_type="return_transit_landing", source_id=transit.id)`.
  - `gl_service.post_return_transit_landing(*, transit: dict) -> Optional[dict]` — Dr `persediaan.persediaan` / Cr
    `retur.persediaan_perjalanan` sebesar `transit.amount` (baris `account_key`), idempoten per `source_id`; jenis
    `posting_registry.KINDS["return_transit_value"]` (`collection="return_transit_values"`, `failed_query={"gl_status":
    "failed"}`, `number_field="return_number"`, retry = `land_transit` ulang).
  - `_apply` qc2: memanggil `value_at_credit`, menulis `settlements.$[ev].plan.cogs_stock/cogs_transit` dari hasilnya
    sebelum `issue_settlement_note`; `post_settlement_gl` meneruskan `cogs=cogs_stock`, `cogs_transit`,
    `transit_account=await gl_service.account_for(TRANSIT_KEY, entity)`.
  - `gl_service.sales_return_settlement_lines(..., cogs_transit: float = 0.0, transit_account: str = "")` — tambah pasangan
    Dr `transit_account` / Cr HPP; tanpa argumen = baris lama persis.

- [ ] **Step 1: Tulis tes gagal** `test_RQC4_finance.py` (contoh spec §7; R1 diterima di GDJ sebelum Finance, R2 di sales):
  - `U1_izin_post`: Manajer Kosong + hanya `sales_return.approve` → `POST /roll-settlement` retur qc2 → 403; Tanpa Acuan +
    `sales_return.post` + `view` → 200. `DEFAULT_PERMISSIONS["finance"]["sales_return"]` memuat `"post"`.
  - `U2_migrasi_izin_sekali`: peran kustom tersimpan dengan `sales_return.approve` → `migrate_rqc_post_permission()` memberi
    `post`; cabut `post`, jalankan lagi → tetap tercabut (penanda).
  - `U3_angka_nota_kredit`: store credit R1 + R2 (est 50) → nota kredit `net_amount == 7_500_000`, `ppn_amount ==
    825_000`, `gross_amount == 8_325_000`; saldo kredit pelanggan +8_325_000; status `credit_settled`; `goods_stage`
    tidak berubah oleh Finance.
  - `U4_hpp_terbagi_menurut_lokasi`: jurnal `sales_return`/`<retur>:<penyelesaian>` berbaris `1-1300` debit 3_000_000,
    `1-1320` debit 1_500_000, `5-1000` kredit 4_500_000; roll R1 `unit_cost == 30_000`, `return_intake.state == "valued"`;
    `return_transit_values` satu baris R2 `amount == 1_500_000`, `status == "open"`; `gl_service.inventory_reconciliation
    (["ent_ksc"])["reconciled"] is True`.
  - `U5_pratinjau_tanpa_tulis`: `/roll-settlement/preview` → `cogs_transit == 1_500_000`, tidak ada dokumen baru di
    `return_transit_values`/`credit_notes`.
  - `U6_opsi_qc2`: `GET /roll-settlement` rows: opsi `refund`/`store_credit` `ok` saat `approved` tanpa QC; `cutloss.ok
    is False` dengan why spec; `reject.ok is False`.
  - `U7_kontrak_posting`: (a) `pembantu.tutup_periode` bulan berjalan → POST 409 tanpa tulisan (`return_transit_values`
    0, `credit_notes` 0); (b) fixture `paksa_jurnal_gagal` → nota kredit `gl_status == "failed"`, ulang
    `/{sid}/complete` → satu jurnal, satu baris transit.
  - `U8_retur_lama_izin_approve`: retur lama `inspected` → `POST /roll-settlement` dengan peran ber-`approve` tanpa `post`
    → 200 (perilaku lama); dengan `post` tanpa `approve` → 403.
- [ ] **Step 2:** `UJI_MEM test_RQC4_finance.py`. Harapan: GAGAL.
- [ ] **Step 3:** Implementasi.
- [ ] **Step 4:** `UJI_MEM test_RQC4_finance.py test_KFIN01_finance_setara_manajer.py test_PK14_indeks_wajib.py`;
  `GUARD verify_posting_coverage.py`; `GUARD verify_permission_checked.py`; `GUARD verify_akun_kas_satu_pintu.py`;
  `GUARD verify_atomic_claim.py`. Harapan: LULUS.
- [ ] **Step 5: Commit** `[RQC-T4] Finance qc2: izin proses uang retur, nilai barang sejak nota kredit, akun persediaan retur dalam perjalanan`.

---

### Task 5: Pendaratan nilai transit, pindah gudang roll bernilai, tandai hilang, pembalikan qc2

**Files:**
- Modify: `backend/services/return_qc2_stock.py`, `backend/services/return_intake_service.py` (`move(..., include_valued=False)`
  + transisi `move` dari `valued`), `backend/services/return_journey_service.py` (pemasangan: sesudah `receive` qc2 →
  `land_after_receive`; `move` qc2 dengan `include_valued=True`; tahap `lost` HLG), `backend/services/
  return_roll_settlement_service.py` (`reverse_all` cabang qc2), `backend/services/gl_service.py`
  (`post_return_transit_loss`, `# RQC`), `backend/services/posting_registry.py` (jenis `return_transit_loss`),
  `backend/services/stock_figures.py` (baris "akan datang" qc2),
  `backend/routers/sales_returns_qc2.py` (`POST /api/sales-returns/{id}/qc2/rolls/{roll_id}/lost`),
  `scripts/verify_data_integrity.py` (`INV-RQC-02`), `scripts/guardrails/verify_atomic_claim.py`.
- Test: `backend/tests_mem/test_RQC5_transit.py`.

**Interfaces:**
- Consumes: Task 4 (`return_transit_values`, `TRANSIT_KEY`, `land_transit`, `post_return_transit_landing`).
- Produces:
  - `async def land_after_receive(ret: dict, received: List[dict], actor: str) -> List[dict]` — untuk tiap roll yang
    baru masuk karantina retur, cari transit `open` (`return_id`, `roll_id` = roll klaim) → `land_transit`.
  - `async def mark_lost(return_id, roll_id, reason, actor: dict, *, sekarang=None) -> dict` — izin `sales_return.post`;
    hanya transit `open` (selain itu 409 `HILANG_BELUM_BISA`); alasan ≥ 5; CAS `open → lost`; jurnal
    `post_return_transit_loss` (Dr `persediaan.penghapusan` / Cr transit) lewat `post_durable(..., field="loss_gl_status")`;
    `roll_locations[rid].stage = "lost"` lewat `journey.scan(stage="lost")` (HLG); `refresh_goods_stage`.
  - `async def reverse_settlement_stock(ret: dict, settlement_id: str, actor: str, reason: str) -> dict` — transit `open`
    → `reversed`; `landed` → `reverse_document("return_transit_landing", id)` + status `reversed`; dipanggil `reverse_all`.
  - `reverse_all` qc2: tolak 409 `PEMBALIKAN_SUDAH_ADA_NASIB` bila ada `return_roll_fates` `done` untuk retur itu; roll
    `valued` → `_intake.unvalue`; status kembali `approved` (`TRANSITIONS_QC2`) dengan `status_history`.
  - `stock_figures.incoming_rows` sumber `return`: tambah retur qc2 ber-status selesai uang dengan roll lokasi kosong /
    `with_holder` (label "Retur sudah dinota-kredit, belum diterima").
  - Invarian `INV-RQC-02`: per PT, Σ `amount` transit `open` (+ `landed`/`lost` yang jurnalnya `failed`) = saldo akun
    pemetaan `retur.persediaan_perjalanan`.

- [ ] **Step 1: Tulis tes gagal** `test_RQC5_transit.py` (lanjut keadaan U4 Task 4):
  - `U1_r2_tiba_dinilai`: pickup R2 lalu `received` di `RCM` → roll anak R2 (50 yd) `unit_cost == 30_000`,
    `return_intake.state == "valued"`; transit `status == "landed"`; jurnal `return_transit_landing` Dr 1-1300 1_500_000 /
    Cr 1-1320 1_500_000; saldo 1-1320 PT == 0; `inventory_reconciliation` sinkron.
  - `U2_balapan_terima_sebelum_baris_transit`: panggil `value_at_credit` dan `journey.scan received` R2 bersamaan
    (`asyncio.gather`) → tepat satu penilaian roll, satu jurnal (persediaan **atau** transit+pendaratan), saldo 1-1320 == 0.
  - `U3_pindah_gudang_roll_bernilai`: R1 bernilai di GDJ → `dispatched` ke RCM → `arrived` → roll R1 `warehouse_id ==
    RCM`, `unit_cost == 30_000`, mutasi `return_quarantine_out` + `return_quarantine_in`; tanpa jurnal baru.
  - `U4_retur_lama_pindah_tetap`: retur lama dengan roll `valued` (penyelesaian per roll sebagian) → `arrived` di gudang
    lain tidak memindah roll bernilai (perilaku lama).
  - `U5_tandai_hilang`: retur lain (R2 belum tiba, transit 1_500_000) → `POST …/rolls/R2/lost {"reason":"hilang di
    ekspedisi JNE"}` → transit `lost`, jurnal Dr 5-9500 1_500_000 / Cr 1-1320 1_500_000, `goods_stage` bukan lagi
    `with_holder`; panggilan kedua → 409 `HILANG_BELUM_BISA`.
  - `U6_hilang_sebelum_nota_ditolak`: roll belum diproses Finance → 409 `HILANG_BELUM_BISA`.
  - `U7_pembalikan_qc2`: penyelesaian U4 Task 4 dibalik → status `approved`, R1 `unit_cost == 0` (`received`), transit R2
    `reversed`, jurnal nota kredit dibalik, saldo 1-1320 == 0, saldo pelanggan kembali.
  - `U8_invarian_transit`: `INV-RQC-02` 0 pelanggaran di akhir U1–U7; ubah `amount` satu baris transit `open` → 1.
  - `U9_stok_akan_datang`: sesudah Task 4 U4 (R2 transit) `incoming_rows([pid])` memuat baris retur qc2 qty 50.
- [ ] **Step 2:** `UJI_MEM test_RQC5_transit.py`. Harapan: GAGAL.
- [ ] **Step 3:** Implementasi.
- [ ] **Step 4:** `UJI_MEM test_RQC5_transit.py test_RQC4_finance.py test_RQC3_pemegang.py`; `GUARD verify_posting_coverage.py`;
  `GUARD verify_roll_status_writer.py`; `GUARD verify_atomic_claim.py`. Harapan: LULUS.
- [ ] **Step 5: Commit** `[RQC-T5] Nilai transit mendarat saat barang tiba, tandai hilang, pembalikan qc2, invarian transit`.

---

### Task 6: Kiriman ke Rancamalang (manifes), biaya dibagi per roll, penanggung ongkir, potong dari pengembalian

**Files:**
- Create: `backend/services/return_manifest_service.py`, `backend/services/return_qc2_ongkir.py`,
  `backend/routers/return_manifests.py`, `backend/tests_mem/test_RQC6_kiriman_ongkir.py`.
- Modify: `backend/domain_registry.py` (`COMPLAINT_REASONS`: field `ongkir_ditanggung` + kode `salah_pesan` lewat blok
  `# RQC` sesudah daftar), `backend/services/entity_master_service.py` (field `ongkir_ditanggung` di MasterSpec
  `complaint-reasons` — satu baris), `backend/services/master_registry.py` (`complaint_reason_meta`/`options` membawa
  `ongkir_ditanggung`, bawaan `kn`), `backend/services/return_qc2_migrasi.py` (sisip `salah_pesan` global bila belum ada),
  `backend/services/return_qc2_precheck.py` (potret `ongkir_bearer`), `backend/services/return_service.py` (baris
  pemasangan: `create_return` qc2 dan `set_complaint` memotret `ongkir_bearer` bila belum `ongkir_bearer_locked`),
  `backend/services/return_roll_settlement_service.py`
  (qc2: potongan ongkir di `plan_event` + tandai `dipotong` di `_apply`), `backend/services/gl_service.py`
  (`post_return_manifest_cost`), `backend/services/posting_registry.py` (jenis `return_manifest`),
  `backend/services/doc_number_kinds.py` (`krt`), `backend/indexes.py`, `scripts/verify_contract.py`,
  `backend/config_catalog_ops.py` (`returns.ongkir_pelanggan_potong_retur`), `backend/server.py`, `backend/bootstrap.py`,
  `scripts/guardrails/verify_atomic_claim.py`.

**Interfaces:**
- Consumes: Task 3 (`journey.scan` tahap `handover`/`dispatched`/`received`/`arrived`), Task 4–5.
- Produces:
  - `return_qc2_ongkir`: `async def bearer_for(complaint_code: str, entity_id: str) -> str` (`kn`/`pelanggan`; tanpa field
    = `kn`); `def open_amount(ret) -> float` (Σ `ongkir_pelanggan` `terbuka`); `def deduct(cash: float, saldo: float,
    bill: float, ongkir: float) -> dict` (murni: potong tunai → saldo → piutang; → `{cash, saldo, bill, potong, sisa}`);
    `async def potong_aktif(entity_id) -> bool` (`returns.ongkir_pelanggan_potong_retur`).
  - `return_manifest_service`:
    - `def split_by_rolls(total: float, rolls_per_return: Dict[str, int]) -> Dict[str, float]` — bagian = total × n/N
      dibulatkan 2 desimal; sisa sen ke retur dengan roll terbanyak (seri → id terkecil); Σ = total persis.
    - `async def create(payload: dict, actor: dict, entity_id: str) -> dict` — nomor `KRT-` (`next_doc_number(...,
      kind="krt")`), `origin.kind` `toko`/`gudang`, tujuan wajib area QC (`QC_AREA_ROLES`, selain itu 400
      `TUJUAN_BUKAN_AREA_QC`), `mode` `own_fleet`/`third_party`.
    - `async def add_rolls(manifest_id, codes, actor) -> dict` — roll harus milik retur qc2 PT sama dengan `goods_open`,
      lokasinya cocok asal (gudang: `received`/`arrived` di gudang itu; toko: kosong atau `with_holder`) selain itu 409
      `BARANG_TIDAK_DI_TEMPAT`; kunci CAS `sales_returns.manifest_rolls.<rid>` tidak ada (selain itu 409
      `ROLL_SUDAH_DI_KIRIMAN`); hanya status `draft` (selain itu `KIRIMAN_TIDAK_BISA_DIUBAH`).
    - `async def remove_roll(manifest_id, roll_id, actor) -> dict`; `async def cancel(manifest_id, reason, actor) -> dict`
      (hanya `draft`; lepas kunci).
    - `async def dispatch(manifest_id, actor, *, sekarang=None) -> dict` — per retur: roll di gudang → `scan(dispatched,
      to=tujuan, carrier, doc_ref=nomor)`; roll kosong/`with_holder` → `scan(handover, holder={type: ekspedisi|armada, name:
      carrier|driver, manifest_id})`; status `dispatched`.
    - `async def receive(manifest_id, codes, warehouse_id, actor) -> dict` — di gudang tujuan: roll `in_transit` →
      `arrived`, roll `with_holder` → `received` (Task 5 mendaratkan transit); status `partially_arrived`/`arrived`; kunci
      `manifest_rolls` dilepas per roll yang tiba.
    - `async def set_cost(manifest_id, amount, vat_amount, pay_account_code, actor) -> dict` — izin `post_logistics`;
      validasi akun bayar = `return_logistics_service.pay_accounts` + `_pesan_akun_bayar`; PPN hanya bila
      `returns.logistics_vat_enabled`; jurnal `post_return_manifest_cost(manifest, rev)` lewat `post_durable`
      (`source_id=f"{id}:{rev}"`; ubah = `reverse_document` jurnal lama + rev baru); `allocations` dari `split_by_rolls`
      (roll per retur di kiriman); per retur `ongkir_bearer == "pelanggan"`: entri `ongkir_pelanggan` (id tetap
      `f"{manifest_id}:{return_id}"`, nominal diperbarui bila biaya diubah dan masih `terbuka`) berstatus `terbuka` bila uang
      pelanggan belum diproses penuh dan `potong_aktif`, selain itu `perlu_ditagih`.
    - `async def mark_billed(return_id, entry_id, reference, actor) -> dict` — Finance (`post`) menandai `ditagih`
      (rujukan nota debit wajib).
  - `plan_event` qc2: `ongkir = open_amount(ret)` bila `potong_aktif`; `deduct(cash_total, saldo_total, bill_total, ongkir)`
    mengganti ketiga angka; `credits` + `(account_for("retur.ongkir_pendapatan"), potong, "Dipotong ongkir retur")`;
    `split` + `{"kind": "ongkir", "label": "Dipotong ongkir retur (ditanggung pelanggan)", "amount": potong}`;
    `excess_amount` nota = `gross − bill − potong`. `_apply`: entri `terbuka` → `dipotong` (`settlement_id`); `sisa > 0`
    → entri dipecah: bagian sisa `perlu_ditagih`. Pembalikan (Task 5 `reverse_all`) mengembalikan `dipotong` → `terbuka`.
  - Router `/api/sales-returns-manifests` (izin `sales_return.update` atau `wms.scan`, biaya `post_logistics`): `GET` daftar
    berhalaman (amplop `pagination.envelope`), `GET /{id}`, `POST`, `POST /{id}/rolls`, `DELETE /{id}/rolls/{roll_id}`,
    `POST /{id}/dispatch`, `POST /{id}/receive`, `PUT /{id}/cost`, `POST /{id}/cancel`.
    `POST /api/sales-returns/{id}/qc2/ongkir/{entry_id}/billed` (`sales_return.post`).

- [ ] **Step 1: Tulis tes gagal** `test_RQC6_kiriman_ongkir.py` (contoh spec §7: R1 + B1 + B2 dari GDJ, biaya 300.000):
  - `U1_bagi_per_roll`: `split_by_rolls(300_000, {A: 1, B: 2}) == {A: 100_000, B: 200_000}`;
    `split_by_rolls(100_000, {A: 1, B: 1, C: 1})` → Σ == 100_000, nilai `{33_333.34, 33_333.33, 33_333.33}` dengan sisa
    sen pada id terkecil.
  - `U2_penanggung_dari_alasan`: retur B alasan `salah_pesan` → `ongkir_bearer == "pelanggan"`; R1 `warna_beda` → `kn`;
    master tanpa field → `kn`; retur terkunci (sudah disetujui) lalu `set_complaint("salah_pesan")` → penanggung tetap `kn`.
  - `U3_satu_roll_satu_kiriman`: dua kiriman draf, `add_rolls` R1 serentak ke keduanya → satu 200, satu 409
    `ROLL_SUDAH_DI_KIRIMAN`.
  - `U4_berangkat_dan_tiba`: kiriman GDJ→RCM berangkat → R1 `in_transit`; `receive` di RCM → R1 `arrived`,
    `is_qc_area is True`, `goods_stage == "at_qc"`, kunci `manifest_rolls` hilang, status kiriman `partially_arrived`
    sampai B1, B2 tiba lalu `arrived`.
  - `U5_biaya_dan_potong`: `set_cost(300_000, 0, <kas kecil>)` → jurnal Dr 6-4500 300_000 / Cr akun bayar 300_000;
    retur B `ongkir_pelanggan[0] == {amount: 200_000, status: "terbuka"}`; Finance retur B store credit → jurnal nota
    Cr 2-1450 910_000 + Cr 4-9000 200_000 (Dr 4-1000 1_000_000, Dr 2-1200 110_000); saldo pelanggan +910_000; entri
    `dipotong`.
  - `U6_ongkir_sesudah_uang_diproses`: retur B diproses Finance dulu, baru `set_cost` → entri `perlu_ditagih`, saldo
    pelanggan tetap 1_110_000 (tidak dipotong); `…/ongkir/{id}/billed {"reference":"ND-00012"}` → `ditagih`.
  - `U7_ubah_biaya_tidak_dobel`: `set_cost` 300_000 lalu 360_000 → jurnal pertama dibalik, satu jurnal aktif 360_000;
    entri B `terbuka` 240_000 (satu entri, bukan dua).
  - `U8_ongkir_melebihi_pengembalian`: retur pelanggan bernilai 110_000 dengan ongkir 200_000 → potong 110_000 (tunai 0),
    sisa 90_000 `perlu_ditagih`; Σ kredit jurnal = Σ debit.
  - `U9_tujuan_bukan_area_qc`: tujuan GDJ → 400 `TUJUAN_BUKAN_AREA_QC`.
  - `U10_retur_lama_tidak_bisa_masuk`: roll retur tanpa `flow` → `add_rolls` 409 `BUKAN_ALUR_QC2`.
- [ ] **Step 2:** `UJI_MEM test_RQC6_kiriman_ongkir.py`. Harapan: GAGAL.
- [ ] **Step 3:** Implementasi.
- [ ] **Step 4:** `UJI_MEM test_RQC6_kiriman_ongkir.py test_RQC4_finance.py test_RQC5_transit.py test_PK14_indeks_wajib.py`;
  `GUARD verify_posting_coverage.py`; `GUARD verify_akun_kas_satu_pintu.py`; `GUARD verify_money_idempotency.py`;
  `GUARD verify_config_text.py`; `GUARD verify_atomic_claim.py`. Harapan: LULUS.
- [ ] **Step 5: Commit** `[RQC-T6] Kiriman retur ke Rancamalang: manifes, biaya per roll, ongkir pelanggan dipotong dari pengembalian`.

---

### Task 7: QC Rancamalang lewat SPK QC retur (gerbang area QC, isian nasib/penyebab, tutup tanpa ubah status)

**Files:**
- Create: `backend/services/return_qc2_bandung.py` (bagian SPK), `backend/tests_mem/test_RQC7_qc_rancamalang.py`.
- Modify: `backend/services/inspection_service.py` (baris pemasangan: `_inspect_return_roll` — gerbang status & siap QC
  qc2, tanpa `mark_inspecting` untuk qc2, simpan `qc2` baris dari `validate_line_extras`; `finish` — daftar roll wajib
  diperiksa qc2 = `expected_rolls`, tulis balik qc2 lewat `after_spk_finish`, bukan `complete_inspection_from_spk`).

**Interfaces:**
- Consumes: Task 3 (`expected_rolls`, `refresh_goods_stage`), Task 4 (`roll_outcomes`).
- Produces:
  - `FATES = {"stok": "Masuk stok", "potong": "Potong bagian cacat", "buang": "Dibuang"}`, `CAUSES = {"pemasok": "Cacat
    dari pemasok", "makloon": "Cacat dari makloon", "pelanggan": "Kesalahan pelanggan", "pengiriman": "Rusak di
    pengiriman", "tidak_cacat": "Tidak cacat", "tidak_diketahui": "Belum diketahui"}`,
    `CUT_TREATMENTS = {"bs": "Potongan jadi BS", "dispose": "Potongan dibuang"}`.
  - `def roll_not_ready(ret: dict, roll_id: str) -> str` — `BELUM_TIBA_DI_QC` bila lokasi bukan `received`/`arrived`
    ber-`is_qc_area`; `ROLL_TIDAK_KEMBALI` bila roll diputus Diskon.
  - `def validate_line_extras(payload: dict, actual_qty: float) -> dict` → `{"fate", "grade", "cut_from", "cut_to",
    "cut_treatment", "cause", "finding"}`; `potong` wajib 0 ≤ dari < sampai ≤ `actual_qty` dan perlakuan; penyebab wajib;
    `pelanggan` → `finding` ≥ 5 huruf. Galat sebagai `InspectionError` (pesan Indonesia).
  - `async def after_spk_finish(ret: dict, spk: dict, actor: dict) -> dict` — `qc2_summary = {inspection_number,
    rolls_done, at}`; `refresh_goods_stage`; status retur TIDAK berubah.
  - `return_qc2_flow.roll_goods_stage` mengenali `qc_done` = baris SPK roll ber-`grade_after` dan belum ada nasib.

- [ ] **Step 1: Tulis tes gagal** `test_RQC7_qc_rancamalang.py`:
  - `U1_belum_tiba_ditolak`: R1 masih `with_holder` → isi baris SPK → 400 berisi "belum tiba di area QC Rancamalang".
  - `U2_di_gudang_terdekat_ditolak`: R1 `received` di GDJ (bukan area QC) → ditolak teks yang sama.
  - `U3_isi_baris_qc2`: R1 tiba RCM, retur `credit_settled` → baris diisi `grade="B"`, `actual_qty=100`, `fate="stok"`,
    `cause="pemasok"` → baris `qc2.fate == "stok"`, status retur tetap `credit_settled`, `goods_stage == "qc_done"`.
  - `U4_potong_butuh_rentang`: R2 `fate="potong"` tanpa rentang → galat; `cut_from=40, cut_to=48, cut_treatment="bs"`,
    `actual_qty=48` → tersimpan.
  - `U5_tutup_spk_tanpa_roll_hilang`: R2 ditandai hilang (Task 5) → `finish` SPK hanya menuntut R1; status retur tetap;
    `qc2_summary.rolls_done == 1`.
  - `U6_roll_diskon_dikecualikan`: roll diputus Diskon → isi baris → `ROLL_TIDAK_KEMBALI`; `finish` tidak menuntutnya.
  - `U7_pelanggan_butuh_temuan`: `cause="pelanggan"` tanpa `finding` → galat.
  - `U8_retur_lama_tetap`: SPK retur lama → `finish` tetap memanggil `complete_inspection_from_spk` (status `inspected`).
- [ ] **Step 2:** `UJI_MEM test_RQC7_qc_rancamalang.py`. Harapan: GAGAL.
- [ ] **Step 3:** Implementasi.
- [ ] **Step 4:** `UJI_MEM test_RQC7_qc_rancamalang.py test_RQC5_transit.py`; uji SPK retur yang ada (cari dengan
  `grep -l "return_customer" backend/tests_mem/*.py`). Harapan: LULUS.
- [ ] **Step 5: Commit** `[RQC-T7] QC Rancamalang lewat SPK QC retur: gerbang area QC, usulan nasib & penyebab`.

---

### Task 8: Terapkan nasib barang (koreksi panjang, stok + impairment, potong, buang) + temuan pelanggan

**Files:**
- Modify: `backend/services/return_qc2_bandung.py` (nasib), `backend/services/return_cutloss_split_service.py`
  (`execute(..., good_to_stock: bool = False)` + `SPLIT_STATUSES` qc2 + impairment potongan BS qc2),
  `backend/services/gl_service.py` (`post_return_qc_qty_adjust`), `backend/services/posting_registry.py`
  (`return_roll_fate_adjust`, `return_roll_fate_writeoff`), `backend/routers/sales_returns_qc2.py`, `backend/indexes.py`
  (`return_roll_fates`, `customer_return_findings`), `scripts/verify_contract.py`, `backend/tests_mem/test_PK14_indeks_wajib.py`,
  `scripts/guardrails/verify_atomic_claim.py`.
- Test: `backend/tests_mem/test_RQC8_nasib_barang.py`.

**Interfaces:**
- Consumes: Task 7 (baris SPK `qc2`), Task 4–5 (roll `valued`), `return_grade_impairment.record`,
  `return_service.route_released_return_rolls`, `gl_service.post_inventory_writeoff`, `return_cutloss_split_service`.
- Produces:
  - `async def apply_fate(return_id: str, roll_id: str, actor: dict, *, override: dict | None = None, sekarang=None) ->
    dict` — izin `sales_return.treat_cutloss`; syarat: roll klaim punya roll karantina retur `valued` (selain itu 409
    `UANG_PELANGGAN_BELUM_DIPROSES`), baris SPK roll ber-`grade_after` (selain itu `HASIL_QC_BELUM_ADA`), belum ada nasib
    `done` (selain itu `NASIB_SUDAH_DITERAPKAN`); `override` (Admin/QC mengoreksi usulan) melewati `validate_line_extras`.
    Klaim `atomic_claim` pada retur; dokumen `return_roll_fates` (`id = f"{return_id}:{roll_id}"`) ditulis lebih dulu
    berstatus `pending` lalu langkah idempoten:
    1. `adjust`: selisih `actual_qty − qty dinilai`; ≠ 0 → panjang roll + mutasi `return_qc_adjust` + jurnal
       `post_return_qc_qty_adjust` (kurang Dr `persediaan.penghapusan` / Cr `persediaan.persediaan`; lebih sebaliknya;
       nominal = |selisih| × `unit_cost` roll) lewat `post_durable(..., field="adjust_gl_status")`.
    2. `stok`: lepas karantina roll ini saja (`roll_state.transition quarantine→available`, grade QC, `grade_history`),
       impairment `return_grade_impairment.record(ret, roll, sold_grade, grade, actor)` (grade saat dijual dari
       `return_history[-1].grade_before`), mutasi `quarantine_release`, `route_released_return_rolls`.
       `potong`: entri `cutloss` sintetis `{id: f"qc2_{roll_id}", roll_id, defect_from, defect_to, treatment, source: "qc2"}`
       lalu `return_cutloss_split_service.execute(ret, ctl_id, actor, good_to_stock=True)`: potongan baik `available` grade
       QC (bukan `hold`/kirim balik), potongan BS `available` grade BS + `return_grade_impairment.record` (sold → BS),
       potongan dibuang = jalur lama. `buang`: transisi `quarantine→damaged` + nol biaya (pola `release_quarantine` scrap)
       + `post_inventory_writeoff` di dalam `post_durable(..., field="writeoff_gl_status")`.
    3. `cause == "pelanggan"` → sisip `customer_return_findings` (unik per retur×roll).
    4. `cause in ("pemasok","makloon")` → `return_supplier_claim_service.upsert_from_fate` (Task 9; sebelum Task 9 tidak
       dipanggil — ditanam di Task 9).
    5. `status = "done"`, `refresh_goods_stage`.
  - Endpoint: `GET /api/sales-returns/{id}/qc2/fates` (`sales_return.view` atau operator) → per roll hasil SPK + usulan +
    status nasib; `POST /api/sales-returns/{id}/qc2/rolls/{roll_id}/fate` `{override?}`;
    `GET /api/sales-returns-findings?customer_id=` (`customer.view` + `can_access_customer`).

- [ ] **Step 1: Tulis tes gagal** `test_RQC8_nasib_barang.py` (angka spec §7):
  - `U1_stok_grade_b_impairment`: R1 `stok` grade B → roll `available` grade B; `return_grade_impairments` amount
    1_500_000; jurnal Dr 5-9500 / Cr 1-1300 1_500_000; roll `unit_cost == 15_000`; nota kredit & saldo pelanggan tidak
    berubah (8_325_000).
  - `U2_koreksi_panjang_kurang`: R2 dinilai 50 yd, QC 48 → jurnal `return_qc_qty_adjust` Dr 5-9500 60_000 / Cr 1-1300
    60_000; roll panjang 48.
  - `U3_potong_bs`: R2 `potong` 40–48 BS → dua roll: baik 40 yd `available` grade A nilai 1_200_000; BS 8 yd grade BS,
    impairment 240_000 → nilai 0; tidak ada Surat Jalan kirim balik; `inventory_reconciliation` sinkron.
  - `U4_buang`: roll lain `buang` → `damaged`, biaya 0, jurnal `inventory_writeoff` sebesar nilai buku.
  - `U5_belum_dinilai_ditolak`: roll tiba tetapi uang belum diproses → 409 `UANG_PELANGGAN_BELUM_DIPROSES`.
  - `U6_dua_kali_ditolak`: `apply_fate` R1 kedua → 409 `NASIB_SUDAH_DITERAPKAN`, tanpa jurnal baru.
  - `U7_temuan_pelanggan`: `cause="pelanggan"` → satu `customer_return_findings` (note, qty_claim 50, qty_qc 48);
    `GET /api/sales-returns-findings?customer_id=<sari>` memuatnya; sales lain (toko bukan miliknya) → 403.
  - `U8_jurnal_gagal_diulang`: `paksa_jurnal_gagal` saat langkah `adjust` → `adjust_gl_status == "failed"`, ulang dari
    panel posting (`posting_registry` retry) → satu jurnal.
  - `U9_goods_stage_tuntas`: semua roll ditunggu sudah `done`/`lost` → `goods_stage == "done"`.
- [ ] **Step 2:** `UJI_MEM test_RQC8_nasib_barang.py`. Harapan: GAGAL.
- [ ] **Step 3:** Implementasi.
- [ ] **Step 4:** `UJI_MEM test_RQC8_nasib_barang.py test_RQC7_qc_rancamalang.py test_PK14_indeks_wajib.py`; uji cutloss yang
  ada (`grep -l "cutloss" backend/tests_mem/*.py`); `GUARD verify_posting_coverage.py`; `GUARD verify_roll_status_writer.py`;
  `GUARD verify_atomic_claim.py`. Harapan: LULUS.
- [ ] **Step 5: Commit** `[RQC-T8] Nasib barang retur qc2: koreksi panjang, stok + penurunan nilai, potong, buang; temuan pelanggan`.

---

### Task 9: Draf klaim pemasok / makloon (dengan bagian ongkir KN)

**Files:**
- Create: `backend/services/return_supplier_claim_service.py`, `backend/routers/return_claims.py`,
  `backend/tests_mem/test_RQC9_klaim.py`.
- Modify: `backend/services/return_qc2_bandung.py` (langkah 4 `apply_fate`), `backend/services/doc_number_kinds.py`
  (`krp`), `backend/indexes.py` (`return_supplier_claims`), `scripts/verify_contract.py`,
  `backend/tests_mem/test_PK14_indeks_wajib.py`, `backend/server.py`, `scripts/guardrails/verify_atomic_claim.py`.

**Interfaces:**
- Consumes: Task 6 (`allocations` kiriman, `ongkir_bearer`), Task 8 (`return_roll_fates`),
  `purchase_return_service.create_from_sales_return`, `inspection_service.makloon_vendor`.
- Produces:
  - `async def resolve_party(roll: dict) -> Dict[str, str]` → `{party_type: "pemasok"|"makloon"|"belum_diketahui",
    party_id, party_name, po_id, po_number, makloon_order_id}`: urutan `roll.supplier_id`/`po_id` (warisan
    `_source_roll_provenance`) → lot `source == "makloon"` (`source_ref.id` → `makloon_orders` → `makloon_vendor`) →
    `belum_diketahui`. Penyebab `makloon` tetapi asal pemasok (atau sebaliknya) → pakai penyebab, pihak kosong.
  - `async def upsert_from_fate(ret: dict, fate: dict, actor: dict) -> Optional[dict]` — satu draf `aktif` per
    (retur, `party_type`, `party_id`); baris roll: qty QC, `unit_price` = harga baris PO roll asal bila ada (basis
    `harga_po`) selain itu nilai buku sebelum penurunan (basis `nilai_buku`), `defect_summary`; `ongkir_amount` += bagian
    per roll kiriman roll itu bila `ongkir_bearer == "kn"` (0 bila tanpa kiriman berbiaya). Nomor `KRP-`.
  - `async def check(claim_id, lines: List[dict], note, actor) -> dict` — `draf → diperiksa`; boleh ubah `unit_price` &
    `ongkir_amount`; total dihitung ulang.
  - `async def forward(claim_id, actor, *, mode: "retur_beli"|"manual", reference="", warehouse_id="") -> dict` —
    `diperiksa → diteruskan`; `retur_beli` hanya `party_type == "pemasok"` dan roll masih `available`/`quarantine`
    (memanggil `create_from_sales_return(return_id, actor, roll_ids, supplier_id=party_id, warehouse_id, reason="cacat")`,
    simpan `purchase_return_id`); `manual` wajib `reference` ≥ 3 huruf.
  - `async def cancel(claim_id, reason, actor) -> dict` — `aktif=False`, alasan ≥ 5.
  - Router `/api/sales-returns-claims` (lihat `sales_return.view`, ubah `sales_return.post`; teruskan retur beli juga
    `purchase_return.create`): `GET` (berhalaman, saring status), `GET /{id}`, `POST /{id}/check`, `POST /{id}/forward`,
    `POST /{id}/cancel`. Putusan atas klaim bukan `draf`/`diperiksa` sesuai langkah → 409 `KLAIM_SUDAH_DIPUTUS`.

- [ ] **Step 1: Tulis tes gagal** `test_RQC9_klaim.py`:
  - `U1_draf_dari_nasib_pemasok`: R1 (asal PO pemasok "Pemasok Uji", harga PO 32.000/yd) nasib `stok` penyebab `pemasok`
    → satu draf `KRP-…`, `party_type == "pemasok"`, baris qty 100 × 32_000 = 3_200_000, `ongkir_amount == 100_000`
    (bagian R1 di kiriman U5 Task 6), `total == 3_300_000`.
  - `U2_draf_digabung_per_pihak`: roll kedua retur sama, pemasok sama → draf yang sama, dua baris.
  - `U3_makloon_pihak_dari_lot`: roll dari lot `source="makloon"` → `party_type == "makloon"`, `party_name` = mitra tahap
    terakhir.
  - `U4_ongkir_pelanggan_tidak_diklaim`: retur ber-`ongkir_bearer == "pelanggan"` → `ongkir_amount == 0`.
  - `U5_periksa_lalu_retur_beli`: `check` (ubah harga 31.000) → `forward(mode="retur_beli")` → `purchase_returns` terbit
    untuk R1, klaim `diteruskan` dengan `purchase_return_id`; `forward` kedua → 409 `KLAIM_SUDAH_DIPUTUS`.
  - `U6_makloon_manual`: `forward(mode="retur_beli")` untuk makloon → 400; `mode="manual", reference="surat 12/XII"` → 200.
  - `U7_izin`: Tanpa Acuan dengan `sales_return.view` saja → `check` 403.
- [ ] **Step 2:** `UJI_MEM test_RQC9_klaim.py`. Harapan: GAGAL.
- [ ] **Step 3:** Implementasi.
- [ ] **Step 4:** `UJI_MEM test_RQC9_klaim.py test_RQC8_nasib_barang.py test_PK14_indeks_wajib.py`; `GUARD verify_atomic_claim.py`;
  `GUARD verify_permission_checked.py`. Harapan: LULUS.
- [ ] **Step 5: Commit** `[RQC-T9] Draf klaim retur ke pemasok/makloon dari hasil QC, termasuk bagian ongkir KN`.

---

### Task 10: Meja kerja, notifikasi giliran, tampilan operator Gudang/QC untuk qc2

**Files:**
- Create: `backend/services/return_qc2_desk.py`, `backend/tests_mem/test_RQC10_meja.py`.
- Modify: `backend/services/work_desk_service.py` (baris `_queue(...)` di `finance_desk` dan `warehouse_admin_desk`),
  `backend/services/desk_queue_access.py` (id antrean, `# RQC`), `backend/services/turn_notification_service.py` (peta qc2),
  `backend/services/return_operator_view.py` (`list_filter`, `detail_allowed` qc2), `backend/routers/sales_returns.py`
  (baris pemasangan: daftar/hitungan/detail operator memakai `list_filter`).

**Interfaces:**
- Consumes: Task 1–9.
- Produces:
  - Antrean Meja Keuangan: `retur_qc2_proses_uang` "Retur disetujui — proses uang pelanggan" (qc2 `approved`; izin
    `semua(("sales_return","post"),("sales_return","view"))`; aksi buka retur), `retur_ongkir_tagih` "Ongkir retur
    perlu ditagih" (`ongkir_pelanggan.status == "perlu_ditagih"`; izin `post`), `retur_klaim_periksa` "Draf klaim
    pemasok menunggu diperiksa" (`return_supplier_claims` `draf`; izin `post`). Antrean Meja Admin Gudang:
    `retur_qc2_menunggu_kiriman` "Barang retur menunggu dikirim ke Rancamalang" (qc2 `goods_stage` `with_holder`/`at_warehouse`
    tanpa `manifest_rolls`; izin `salah_satu(("wms","scan"),("sales_return","update"))`), `retur_qc2_kembalikan`
    "Retur ditolak — kembalikan barang ke pelanggan".
  - Builder di `return_qc2_desk`: `async def finance_rows(entity_ids) -> List[dict]`, `ongkir_rows`, `claim_rows`,
    `shipment_wait_rows`, `return_back_rows` — bentuk `work_desk_service._row`.
  - `turn_notification_service`: peta `sales_returns_qc2` dipilih bila `doc.flow == "qc2"`: `pending_approval` → izin
    `sales_return.approve` "Putuskan boleh retur"; `approved` → izin `sales_return.post` "Proses uang pelanggan retur";
    `refund_settled`/`credit_settled`/`nego_settled`/`settled` → pemilik "Uang retur pelanggan selesai"; `rejected` →
    pemilik "Retur ditolak — kembalikan barang ke pelanggan".
  - `return_operator_view.list_filter(status: str) -> dict` — retur lama: perilaku lama; qc2: `goods_stage` ∈
    (`with_holder`,`at_warehouse`,`in_transit`,`at_qc`,`qc_done`) apa pun statusnya; `assert_open_for_operator` qc2
    memakai tahap yang sama; uang tetap dibuang.

- [ ] **Step 1: Tulis tes gagal** `test_RQC10_meja.py`:
  - `U1_meja_finance`: retur qc2 `approved` muncul di `retur_qc2_proses_uang` Finance; hilang sesudah Finance memproses.
  - `U2_meja_gudang_menunggu_kiriman`: R1 diterima GDJ → muncul; sesudah masuk kiriman → hilang.
  - `U3_antrean_tagih_dan_klaim`: keadaan U6 Task 6 → `retur_ongkir_tagih` memuat retur B nominal 200_000; draf klaim
    U1 Task 9 di `retur_klaim_periksa`.
  - `U4_notifikasi_qc2`: retur qc2 menjadi `approved` → notifikasi ke pemegang `sales_return.post` (bukan gudang); retur
    lama `approved` → tetap ke gudang (peta lama).
  - `U5_operator_lihat_qc2_tanpa_uang`: peran Gudang tanpa `sales_return.view` → daftar memuat retur qc2 `credit_settled`
    ber-`goods_stage == "at_qc"`; detail tanpa field uang (`credit_note_amount` tidak ada).
  - `U6_izin_antrean`: Tanpa Acuan tanpa `post` → antrean Finance qc2 tidak tampil (`verify_desk_targets`).
- [ ] **Step 2:** `UJI_MEM test_RQC10_meja.py`. Harapan: GAGAL.
- [ ] **Step 3:** Implementasi.
- [ ] **Step 4:** `UJI_MEM test_RQC10_meja.py`; uji meja yang ada yang membaca retur (`grep -l "retur_putus_nilai\|desk" backend/tests_mem/*.py | head`);
  `GUARD verify_desk_targets.py`; `GUARD verify_notification_audience.py`. Harapan: LULUS.
- [ ] **Step 5: Commit** `[RQC-T10] Meja Keuangan & Gudang, notifikasi giliran, dan tampilan operator untuk retur qc2`.

---

### Task 11: Layar HP sales — pemeriksaan awal, ambil barang, tanda terima

**Files:**
- Create: `frontend/src/features/sales/mobile/returns/QrCameraScan.jsx`,
  `frontend/src/features/sales/mobile/returns/MobileReturnPrecheck.jsx`,
  `frontend/src/features/sales/mobile/returns/MobileReturnPickup.jsx`,
  `frontend/src/features/sales/mobile/returns/ReturnReceiptSlip.jsx`, `frontend/src/features/sales/mobile/returns/qc2Text.js`,
  `frontend/src/features/__tests__/rqcHpPemeriksaan.test.js`, `frontend/src/features/__tests__/rqcHpTandaTerima.test.js`.
- Modify: `frontend/src/features/sales/mobile/MobileSalesNative.jsx` (baris pemasangan: "Buat retur" → pemeriksaan awal
  bila `meta.aktif`; detail retur qc2 → pil tahap barang + "Ambil barang" / "Kembalikan ke pelanggan").

**Interfaces:**
- Consumes: endpoint Task 1 (`meta`, `lookup`, buat), lampiran yang ada (`POST /sales-returns/{id}/attachments` + `roll_id`),
  `submit`, Task 3 (`pickup`, `receipt`, `receipt-log`, `return-to-customer`).
- Produces:
  - `qc2Text.js`: `export function rollIssues(roll, minFoto) -> string[]` (teks sama dengan `kurang` spec §12),
    `export function receiptText(r) -> string` (baris: "Tanda terima retur {receipt_no}", "{customer_name}", tiap roll
    "Roll {roll_no} · {product_name} · {qty} {unit}" + " (perkiraan, sudah dipotong)" bila `cut`, "Diambil {holder_label}
    · {tanggal WIB}"), `export function waLink(phone, text) -> string` (`https://wa.me/<62…>?text=<encodeURIComponent>`).
  - `QrCameraScan({onCode, testId})` — `BarcodeDetector` (`qr_code`), tanpa dukungan → isian "Ketik nomor roll" + tombol
    "Cari"; mengirim kode mentah (server mem-parsing "Roll …").
  - `MobileReturnPrecheck` — langkah toko/tempat/alasan → pindai → kartu roll (sakelar Hangtag ada, Label baik, Dipotong
    pelanggan + perkiraan, foto kamera `capture="environment"` disimpan lokal sampai dibuat) → "Ajukan" (mati + daftar
    `rollIssues` sampai kosong) → buat → unggah foto per roll → `submit` tiap retur → layar hasil dengan "Bawa barang
    sekarang" / "Barang tetap di toko"; bila tempat = gudang terdekat, tombolnya "Catat diterima di gudang ini"
    (`POST /sales-returns/{id}/journey/scan` tahap `received` di gudang terpilih). Kode galat lewat `apiErrorText`.
  - `MobileReturnPickup` — pilih pemegang, pindai roll retur, "Catat diambil" → `ReturnReceiptSlip` (tampilan cetak +
    `window.print`) dan tombol "Kirim WA" (`waLink`) — keduanya memanggil `receipt-log`.

- [ ] **Step 1: Tulis tes jest gagal**:
  - `rqcHpPemeriksaan.test.js`: (a) pindai kode tiruan → kartu roll "Roll R1" tampil dengan panjang SJ; pindai sama lagi →
    teks "sudah dipindai"; (b) sakelar "Dipotong pelanggan" → isian perkiraan; nilai 90 (> 80) → pesan batas, tombol
    Ajukan mati; (c) foto 0 dengan `foto_min` 1 → daftar memuat "foto kurang (ada 0, minimal 1)"; (d) API tiruan 409
    `ROLL_BUKAN_PELANGGAN_INI` → teks pesan server tampil; (e) `meta.aktif=false` → tombol "Buat retur" membuka form lama.
  - `rqcHpTandaTerima.test.js`: `receiptText` memuat nomor, "Toko Sari", "Roll R1 · Kain Uji RQC · 100 yard",
    "(perkiraan, sudah dipotong)" untuk R2; `waLink("0812-345", "a b")` → `https://wa.me/62812345?text=a%20b`; klik "Kirim
    WA" memanggil `POST …/receipt-log` dengan `{channel: "wa"}`.
- [ ] **Step 2:** `UJI_FE rqcHp`. Harapan: GAGAL.
- [ ] **Step 3:** Implementasi (gaya aplikasi HP sales: kartu, app bar, bahasa sehari-hari; `data-testid` `m-rqc-*`).
- [ ] **Step 4:** `UJI_FE rqcHp`; `UJI_FE "sales/mobile"`; `GUARD verify_blocking_dialogs.py`. Harapan: LULUS.
- [ ] **Step 5: Commit** `[RQC-T11] HP sales: pemeriksaan awal retur (pindai QR, foto, hangtag, perkiraan), ambil barang, tanda terima`.

---

### Task 12: Layar web — persetujuan, Finance qc2, tahap barang, temuan pelanggan

**Files:**
- Create: `frontend/src/features/sales/returns/Qc2ApprovalFields.jsx`, `frontend/src/features/sales/returns/Qc2GoodsStage.jsx`,
  `frontend/src/features/sales/returns/qc2Labels.js`, `frontend/src/features/crm/CustomerReturnFindings.jsx`,
  `frontend/src/features/__tests__/rqcWebPutusan.test.js`.
- Modify (baris pemasangan): `features/approvals/ApprovalDecisionModal.jsx` (cabang `sales_return` qc2 + payload),
  `features/sales/ReturnDetail.jsx` (pil tahap + `Qc2ApprovalFields` di aksi setujui), `features/sales/SalesReturns.jsx`
  (kolom "Barang"), `features/sales/ReturnShared.jsx` (label status qc2 "Uang pelanggan selesai"),
  `features/sales/ReturnRollSettleModal.jsx` (izin `post` untuk qc2; baris pembagian `kind === "ongkir"`; keterangan
  dasar), Customer360Panel (pasang `CustomerReturnFindings`).

**Interfaces:**
- Consumes: Task 2 (payload `ack_flags`, `ack_note`, `roll_qty_overrides`), Task 3 (`goods_stage`, `roll_locations`),
  Task 4/6 (`split` berjenis `ongkir`), Task 8 (`/api/sales-returns-findings`).
- Produces:
  - `qc2Labels.js`: `GOODS_STAGE_LABEL` (teks spec §5.3), `goodsStageText(ret, warehouses) -> string`,
    `isQc2(ret) -> boolean`.
  - `Qc2ApprovalFields({ret, value, onChange})` → `value = {ack_flags, ack_note, roll_qty_overrides}`; centang wajib bila
    ada tanda; isian perkiraan per roll dipotong dengan batas panjang SJ.
  - `CustomerReturnFindings({customerId})` — daftar kecil (tanggal WIB, nomor retur, roll, catatan); kosong → tidak tampil.

- [ ] **Step 1: Tulis tes jest gagal** `rqcWebPutusan.test.js`:
  - dialog persetujuan retur qc2 bertanda: tombol Setujui mati sampai centang + catatan ≥ 5 huruf; payload POST memuat
    `ack_flags: true` dan `roll_qty_overrides: {R2: 45}` sesudah perkiraan diubah; nilai > panjang SJ → pesan batas;
  - retur lama di dialog yang sama → tanpa isian qc2 (payload lama);
  - `goodsStageText` untuk `with_holder` sales "Rina" → "Dibawa Rina"; status `credit_settled` qc2 → pil "Uang pelanggan
    selesai";
  - dialog penyelesaian per roll retur qc2 tanpa `sales_return.post` → tombol Selesaikan tersembunyi; pratinjau dengan
    `split` `ongkir` 200.000 → baris "Dipotong ongkir retur (ditanggung pelanggan)" "Rp 200.000";
  - `CustomerReturnFindings` menampilkan satu temuan dari API tiruan.
- [ ] **Step 2:** `UJI_FE rqcWebPutusan`. Harapan: GAGAL.
- [ ] **Step 3:** Implementasi.
- [ ] **Step 4:** `UJI_FE rqcWebPutusan`; `UJI_FE "approvals|returnPerRoll|fe0809ReturnForm|deskReturnQueue"`;
  `GUARD verify_role_gate_ui.py`; `GUARD verify_error_notice.py`. Harapan: LULUS.
- [ ] **Step 5: Commit** `[RQC-T12] Web: persetujuan retur qc2 (tanda & perkiraan), Finance qc2, tahap barang, temuan QC di kartu pelanggan`.

---

### Task 13: Layar web — tab Kiriman ke Rancamalang, nasib barang (SPK + detail), tab Klaim pemasok

**Files:**
- Create: `frontend/src/features/sales/returns/ReturnManifestsTab.jsx`, `frontend/src/features/sales/returns/ReturnManifestModal.jsx`,
  `frontend/src/features/sales/returns/Qc2FatePanel.jsx`, `frontend/src/features/inspections/Qc2FateFields.jsx`,
  `frontend/src/features/sales/returns/ReturnClaimsTab.jsx`, `frontend/src/features/sales/returns/ReturnClaimModal.jsx`,
  `frontend/src/features/__tests__/rqcWebKirimanNasibKlaim.test.js`.
- Modify (baris pemasangan): `features/sales/SalesReturns.jsx` (`PageTabs`: "Retur" · "Kiriman ke Rancamalang" ·
  "Klaim pemasok", tab menurut izin), `features/sales/ReturnDetail.jsx` (`Qc2FatePanel` untuk qc2),
  `features/inspections/InspectLineModal.jsx` (`Qc2FateFields` untuk baris SPK `return_customer` qc2).

**Interfaces:**
- Consumes: Task 5 (`lost`), Task 6 (router kiriman, `PUT cost` dengan `pay_accounts` yang ada di endpoint logistik retur),
  Task 7 (isian baris `fate/grade/cut_from/cut_to/cut_treatment/cause/finding`), Task 8 (`fates`, `fate`), Task 9 (router klaim).
- Produces:
  - `ReturnManifestsTab` — `usePagedList("/sales-returns-manifests")` + `PaginationBar` ber-`exportConfig` (CSV: Nomor,
    Asal, Tujuan, Cara kirim, Ekspedisi, Resi, Jumlah roll, Status, Biaya, Berangkat, Tiba; berkas
    `kiriman-retur-{tanggal}.csv`).
  - `ReturnManifestModal` — buat (asal toko/gudang, tujuan area QC, cara kirim, ekspedisi/resi/sopir), pindai roll
    (`QrCameraScan` dari Task 11 atau ketik), Berangkatkan, Terima di Rancamalang (pindai), Biaya (izin `post_logistics`;
    konfirmasi "Catat biaya kiriman {nomor} Rp {nominal} untuk PT {pt}?", `useIntentKey`).
  - `Qc2FateFields({value, onChange, actualQty})` — usulan nasib, grade, rentang potong, perlakuan, penyebab, temuan.
  - `Qc2FatePanel({ret, currentUser})` — tabel per roll (lokasi/pemegang, hasil QC, usulan, status nasib) + "Terapkan nasib"
    (`treat_cutloss`, konfirmasi menyebut nasib & roll) + "Tandai hilang" (`post`, alasan wajib).
  - `ReturnClaimsTab` + `ReturnClaimModal` — daftar berhalaman ber-`exportConfig`; Periksa (ubah harga/ongkir), Teruskan
    (Buat retur beli / Tandai diteruskan manual + rujukan), Batalkan (alasan).

- [ ] **Step 1: Tulis tes jest gagal** `rqcWebKirimanNasibKlaim.test.js`:
  - tab "Kiriman ke Rancamalang" tampil bagi pemegang `wms.scan`; "Klaim pemasok" hanya bagi pemegang `sales_return.view`;
    hub ≤ 6 tab;
  - modal kiriman: pindai roll tiruan → baris roll; API 409 `ROLL_SUDAH_DI_KIRIMAN` → pesan server; tombol Biaya
    tersembunyi tanpa `post_logistics`; konfirmasi biaya menyebut nominal dan PT;
  - `Qc2FateFields`: nasib "Potong bagian cacat" tanpa rentang → pesan; penyebab "Kesalahan pelanggan" tanpa temuan → pesan;
  - `Qc2FatePanel`: roll `qc_done` + izin `treat_cutloss` → tombol Terapkan; tanpa izin → tidak ada; roll transit `open`
    belum tiba + izin `post` → tombol Tandai hilang meminta alasan;
  - tab Klaim: draf `KRP-00001` total Rp 3.300.000; Teruskan untuk makloon hanya menawarkan "Tandai diteruskan manual".
- [ ] **Step 2:** `UJI_FE rqcWebKirimanNasibKlaim`. Harapan: GAGAL.
- [ ] **Step 3:** Implementasi.
- [ ] **Step 4:** `UJI_FE rqcWebKirimanNasibKlaim`; `UJI_FE "inspections|f11LayarOperatorView|uatV3ReturnsOps"`;
  `GUARD verify_page_tabs.py`; `GUARD verify_list_export.py`; `GUARD verify_money_idempotency.py`; `GUARD audit_create_modal.py`
  bila ada di `scripts/`. Harapan: LULUS, 0 pelanggaran baru.
- [ ] **Step 5: Commit** `[RQC-T13] Web: tab Kiriman ke Rancamalang, nasib barang dari SPK QC, tab Klaim pemasok`.

---

### Task 14: Dokumen, peta izin, uji penuh sekali, gate, berkas hasil

**Files:**
- `docs/KN_32_GLOSARIUM_BAHASA_ANTARMUKA.md`: pemeriksaan awal, pemegang barang, tanda terima retur, kiriman retur
  (manifes), persediaan retur dalam perjalanan, nasib barang, temuan QC retur, draf klaim pemasok, "uang pelanggan selesai".
- `ENTITY_REGISTRY.md`: `sales_returns` field baru (spec §6.1); koleksi `return_transit_values`, `return_manifests`,
  `return_roll_fates`, `return_supplier_claims`, `customer_return_findings`; master `complaint_reasons.ongkir_ditanggung`;
  kode galat spec §12.
- `CODEBASE_MAP.md` dibangkitkan ulang (`PYTHONUTF8=1 python scripts/gen_codebase_map.py`, LF).
- `docs/KN_13_NAVIGATION_MAP.md` (tab hub Retur, izin `sales_return.post`), `memory/PRD.md`, `SESSION_HANDOFF.md`,
  `memory/SESSION_HANDOFF.md`.
- `frontend/src/features/__tests__/data/petaEndpointIzin.json` dibangkitkan ulang.
- Baru: `docs/superpowers/plans/2026-12-16-retur-qc-dua-tahap-hasil.md`.

- [ ] **Step 1:** Perbarui dokumen. Berkas hasil memuat: commit per tugas; angka uji; hasil gate; **langkah rilis wajib**:
  (1) deploy (izin per tindakan); (2) Pusat Pengaturan → `returns.alur_dua_tahap` = nyala (global) — tanpa langkah ini retur
  baru tetap alur lama; (3) periksa Pemetaan Akun `retur.persediaan_perjalanan` (bawaan 1-1320) dan `retur.ongkir_pendapatan`;
  (4) periksa master alasan keluhan: kode `salah_pesan` dan kolom "Ongkir ditanggung"; (5) daftar periksa pasca-deploy:
  `INV-RQC-01`, `INV-RQC-02`, rekonsiliasi persediaan hijau. Juga: daftar retur lama yang masih terbuka saat rilis
  (kueri `{flow: {$ne: "qc2"}, status: {$nin: [akhir]}}`) dan tanggal mati jalur lama (M2); hal yang ditunda (spec §3
  bukan sasaran); keputusan perancang yang dipakai.
- [ ] **Step 2:** Bangkitkan ulang peta endpoint → izin:
  `python scripts/audit_sales_roles_ux.py --ekspor-peta frontend/src/features/__tests__/data/petaEndpointIzin.json`, lalu
  `UJI_MEM test_G3A_T6_panel_403.py test_G2C2_T5_sapuan_alat.py`. Bila gagal karena hal lain, catat di hasil.
- [ ] **Step 3:** `tests_mem` penuh **sekali** (`docker exec -w /app kn-retur-uji python -m pytest backend/tests_mem -q`).
  Bandingkan dengan kegagalan lama di `docs/superpowers/plans/2026-12-13-pelanggan-toko-tahap2-hasil.md`. Harapan: 0 kegagalan baru.
- [ ] **Step 4:** Jest terkait **sekali**: `UJI_FE "rqc|sales/mobile|approvals|inspections|crm|returnPerRoll|deskReturnQueue|f11LayarOperatorView|uatV3ReturnsOps|fe0809ReturnForm|mejaG2C2SapuanSifat"`.
- [ ] **Step 5:** Gate `bash scripts/gate.sh --quick` **sekali** di kontainer uji (`-w /app`); nilai dengan
  `python3 scripts/blueprint/bandingkan_pelanggaran_gate.py docs/blueprint/garis-dasar-gate/2026-11-15_gate_ci.log <log>`.
  Harapan: tidak ada pelanggaran baru (ENOMEM → ulang satu-satu).
- [ ] **Step 6:** `python scripts/verify_data_integrity.py --only INV-RQC,INV-GL,INV-BAL` dan `python scripts/verify_contract.py`.
  Harapan: PASS; lima koleksi baru dikenal.
- [ ] **Step 7: Commit** `[RQC-T14] Dokumen + hasil retur QC dua tahap`.
