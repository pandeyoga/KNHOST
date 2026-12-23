# Greige keluar per yard — saran roll utuh, toleransi, cek muat C5 kirim makloon — Rencana Kerja

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.
> Satu tugas = satu commit `[GRG-T<n>] …` (bahasa Indonesia, diakhiri baris atribusi).

**Goal:** Saat mengirim bahan ke mitra makloon, ERP menyarankan roll utuh yang jumlahnya paling dekat dengan jumlah SPK.
Kiriman di luar toleransi ditahan sampai disetujui. Handheld C5 mengecek muatan truk terhadap daftar kirim, dan hanya roll
daftar yang terbaca yang dicatat keluar.

**Architecture:** Lima modul backend baru di sekitar `issue_step` yang sudah ada:
- `makloon_kirim_toleransi` — batas dan penjaga;
- `makloon_roll_saran` — subset-sum roll utuh;
- `makloon_daftar_kirim` — dokumen daftar kirim `makloon_issue_plans`;
- `makloon_cek_muat` — sesi `rfid_verify_sessions` kind `makloon_loading`;
- `handheld_makloon` — jenis tugas C5 `outbound_makloon`.

Berkas besar dan berkas bersama hanya mendapat baris kait bertanda `# GRG`. C5 mendapat jenis tugas baru, kelas inti
`LoadTarget`, dan kait di `ScanActivity`.

**Tech Stack:**
- backend: FastAPI + Motor (MongoDB), pytest `backend/tests_mem` (mongomock, anyio);
- web: React 19 + Jest (craco);
- C5: Android Java 8 (tanpa pustaka tambahan), uji host JDK.

**Spec:** `docs/superpowers/specs/2026-12-16-greige-keluar-per-yard-design.md`. Bab yang dirujuk: §5 saran, §6 toleransi,
§7 daftar kirim, §8 cek muat C5, §11 kompatibilitas, §12 keputusan perancang.

Keputusan pemilik:
- `.superpowers/sdd/2026-12-16-retur-greige-bs/konteks-keputusan.md` bagian B (bisnis) dan D (aturan kerja).

Wajib dibaca sebelum Task 4/5/7:
- `docs/rfid/KEPUTUSAN_GATE_RFID.md` (K-RFID-09/12/13/14);
- `docs/rfid/AUDIT_MIDDLEWARE_RFID_2026-11-08.md`;
- spec data seketika §13–§14.

Standar: `docs/blueprint/02_STANDAR.md`.

## Global Constraints

**Keputusan bisnis tidak dibuka lagi.** Rinciannya:
- per roll saja, tanpa entitas palet;
- greige tidak dipotong oleh saran;
- toleransi bawaan **3 %**;
- di luar toleransi → persetujuan pemegang izin;
- roll tanpa panjang/tag tidak disarankan dan tidak ditebak.

**Wilayah:**
- Topik retur memegang `return_*`. Topik BS memegang `receive_step`/hasil makloon.
- GRG hanya menyentuh `issue_step` (tanda tangan + dua blok kait) di `backend/services/makloon_order_service.py`
  (2.858 baris), dua argumen di `routers/makloon_orders.py` `issue_order_step`, dan satu field `MakloonIssueIn` di
  `backend/schemas_makloon.py`.
- Di berkas bersama (`permissions_config.py`, `access_modules.py`, `config_catalog_ops.py`, `config_registry.py`,
  `indexes.py`, `handheld_core.py`, `idempotency.py`, `services/live_topics.py`), tambahan ditulis sebagai **blok baru
  bertanda `# GRG`**. Baris yang ada tidak disunting.

**Pengaturan** (spec §6.1, persis):
- `E("makloon.toleransi_kirim_pct", group="pembelian", section="makloon-kirim", type="pct", default=3, min=0, max=50,
  step=0.5, unit="%", scopes=G, permission=_MAKLOON_PERM, bertanggal=False, risk="high", requires_reason=True, label="Batas selisih kirim bahan tanpa persetujuan", …)`;
- sub-judul baru `_S("makloon-kirim", "Makloon: kirim bahan")` disisipkan sesudah `makloon-hasil`.

**Izin:**
- `makloon_order.approve_issue_deviation`, label `Setujui kirim bahan di luar toleransi`;
- bawaan admin, manager, finance;
- blok `GRG_DEFAULT_PAIRS` di **akhir** `permissions_config.py`. Finance ditulis eksplisit, karena bloknya sesudah
  K-FIN-01.

**Galat:**
- Bentuknya `HTTPException(status, detail={"code": KODE, "message": teks, …})`. Layar membaca dengan `apiErrorText`.
- Kode dan teks persis seperti spec §6.2 dan §7.2–§7.3:
  - `DI_LUAR_TOLERANSI`, `JUMLAH_SPK_KOSONG`, `ROLL_TANPA_TAG`, `PANJANG_BELUM_TERVERIFIKASI`;
  - `SATUAN_ROLL_BERBEDA`, `ROLL_TIDAK_BISA_DIKIRIM`, `DAFTAR_KIRIM_BERUBAH`, `DAFTAR_KIRIM_TIDAK_ADA`;
  - `LANGKAH_SUDAH_DIKIRIM`, `CEK_MUAT_BERJALAN`, `CEK_MUAT_TIDAK_BERSIH`, `CEK_MUAT_SIMULASI`;
  - `ROLL_BERUBAH_SESUDAH_CEK`, `TIDAK_ADA_ROLL_TERBACA`, `PERSETUJUAN_TIDAK_PERLU`.

**Kompatibilitas C5:**
- `handheld_core.MIN_APP_VERSION` tetap `"0.1.0"`;
- jenis tugas lama, bentuk jawaban batch/complete jenis lama, dan `KUNCI_HASIL_LAMA` di `test_HH_radio_mode.py` tidak
  berubah;
- APK baru `versionName '0.3.0-lab'`, `versionCode 3`.

**Ukuran berkas:**
- Python 800 baris, React 500 baris. Berkas di atas batas hanya mendapat baris kait;
- `frontend/src/features/purchasing/MakloonOrderDetailPanel.jsx` (489) maks. +3 baris bersih;
- `ScanActivity.java` (1.509) hanya kait; logika di `core/` atau kelas tampilan baru.
- Cek `wc -l` sebelum mengedit.

**Data & proses:**
- Tanggal buku `services/book_date.tanggal_buku`. Tes tidak bergantung jam sungguhan.
- Line ending LF. Edit dengan Edit/Write atau skrip `.py`, tidak dengan `Set-Content` PowerShell.

**Commit:**
- `git commit -- <path…>` hanya berkas sendiri. Jangan `git add -A`, jangan `git stash`.
- Bukan milik rencana ini: `backend/scripts/latih_keuangan/f_sdm.py`, `backend/scripts/seed_demo_transaksi_kn.py`,
  `docs/reviews/**`, `docs/pelatihan/**`.
- Kerja di worktree. Rebase ke `main` sebelum merge, karena topik BS menyentuh berkas makloon yang sama.

**Produksi & uji:**
- Produksi, deploy, dan data nyata = titik henti (izin pemilik per tindakan).
- Perangkat fisik C5 tidak tersedia. Uji alat = **langkah pemilik** di dokumen hasil.
- Uji hemat (`docs/blueprint/03_LINGKUNGAN_UJI.md` §6): uji terarah per tugas. `tests_mem` penuh, jest terkait, dan
  gate masing-masing sekali di Task 8, tidak bersamaan.

### Cara menjalankan uji

```bash
export MSYS_NO_PATHCONV=1                                                   # Git Bash
# UJI_MEM <berkas…> — kontainer kn-greige-uji (backend)
tar -cf - --exclude=node_modules --exclude=.git backend scripts frontend | docker cp - kn-greige-uji:/app
docker exec -w /app kn-greige-uji python -m pytest backend/tests_mem/<berkas> -n 0 -q
# UJI_FE <pola> — kontainer kn-greige-fe (jest)
tar -cf - --exclude=node_modules --exclude=.git frontend | docker cp - kn-greige-fe:/app
docker exec -w /app/frontend kn-greige-fe yarn test --watchAll=false --maxWorkers=1 <pola>
```
```powershell
# UJI_C5 — host (tanpa perangkat), jalankan lewat powershell.exe -File (bukan redireksi *>)
powershell.exe -File middleware\c72-app\test-host.ps1 -ToolRoot C:\Users\abc\android-build
powershell.exe -File middleware\c72-app\build-debug.ps1 -ToolRoot C:\Users\abc\android-build -Offline -Lint
```

**Penamaan tes:** `test_GRG<n>_U<k>_<ringkas>`, berkas `backend/tests_mem/test_GRG<n>_<ringkas>.py`. Angka harapan ditulis
sebagai hitungan tangan di komentar (02_STANDAR §6).

**Pembantu bersama:** `backend/tests_mem/pembantu_grg.py`, dibuat di Task 1 dan dipakai semua tugas. Isinya:
- `dunia_grg` (fixture modul): gudang `wh_grg_<t>` dengan rak `A-01`, `A-02`, `B-01`; produk greige `stage="grey"`
  `base_unit="yard"`; produk hasil; mitra celup + kontrak; perangkat C5 `C5-GRG` di gudang itu; operator `warehouse`.
- `async roll(db, d, panjang, *, tag=True, length_verified=None, unit="yard", received="2026-11-01", bin_code="A-01", status="available", entity="ent_ksc") -> dict`:
  roll + tag aktif (EPC acak `E2A0…`), mengembalikan `{id, roll_no, epc, length}`.
- `async spk(klien, h, d, qty) -> dict`: SPK satu langkah celup, bahan greige, `input_qty = qty` yard, mitra terisi.

## Review Focus

1. **Roll daftar diambil dokumen lain sebelum dikirim** (dicadangkan SO atau MKO lain sesudah daftar disimpan/dicek).
   Harapan:
   - kirim 409 menyebut nomor roll itu;
   - tidak ada roll lain yang pindah;
   - daftar tetap `checked`/`draft`.

   Diuji di Task 3 (`test_GRG3_U9`).
2. **Admin mengubah daftar saat C5 sedang memindai offline.** Harapan:
   - batch tiba dengan `snapshot_stale: true`;
   - roll yang dikeluarkan dari daftar kini dihitung asing (merah);
   - roll tambahan muncul `pending` sesudah C5 memuat ulang.

   Diuji di Task 5 (`test_GRG5_U7`).
3. **Klik ganda / dua admin menyimpan daftar untuk langkah yang sama.** Harapan:
   - tetap satu daftar aktif;
   - simpan kedua tanpa `rev` yang cocok → 409 `DAFTAR_KIRIM_BERUBAH`.

   Diuji di Task 3 (`test_GRG3_U2`, `U3`).
4. **SPK dibatalkan, atau langkah dikirim lewat jalur lama, saat daftar aktif dan sesi C5 terbuka.** Harapan:
   - daftar `cancelled` saat dibaca;
   - batch C5 berikutnya = konflik `DOC_CLOSED`;
   - tidak ada stok bergerak.

   Diuji di Task 3 (`test_GRG3_U8`) dan Task 5 (`test_GRG5_U8`).
5. **Panjang roll berubah sesudah cek muat** (dipotong/dikoreksi). Harapan: kirim 409 `ROLL_BERUBAH_SESUDAH_CEK`,
   tidak ada yang pindah. Diuji di Task 4 (`test_GRG4_U6`).

---

### Task 0: Persiapan — commit spec & rencana, garis dasar

**Files:** spec dan rencana ini.

- [ ] **Step 1:** `git status`. Pastikan berkas di luar daftar milik rencana ini tidak ikut ter-commit.
- [ ] **Step 2:** Salin kode ke `kn-greige-uji`. Jalankan
  `UJI_MEM test_HH_radio_mode.py test_G2F_stok_wip_mitra.py test_MK0_makloon_cepat.py test_PK37_kunci_dokumen.py test_DS2_live_topics.py test_KFIN01_finance_setara_manajer.py test_PK14_indeks_wajib.py`.
  Catat hasilnya di ledger sebagai garis dasar (merah lama tetap ditulis merah).
- [ ] **Step 3:** `UJI_C5` (`test-host.ps1`). Catat jumlah PASS garis dasar.
- [ ] **Step 4:** Catat `wc -l` berkas yang akan disentuh (lihat Global Constraints).
- [ ] **Step 5: Commit** `[GRG-T0] Spec + rencana greige keluar per yard`
  (`git commit -- docs/superpowers/specs/2026-12-16-greige-keluar-per-yard-design.md docs/superpowers/plans/2026-12-16-greige-keluar-per-yard.md`).

---

### Task 1: Toleransi kirim — pengaturan, izin, penjaga di `issue_step`

**Files:**
- Create: `backend/services/makloon_kirim_toleransi.py`, `backend/tests_mem/pembantu_grg.py`,
  `backend/tests_mem/test_GRG1_toleransi_kirim.py`.
- Modify (blok `# GRG`):
  - `backend/config_registry.py`: sisipan sub-judul;
  - `backend/config_catalog_ops.py`: `E(...)` di akhir berkas;
  - `backend/permissions_config.py`: `GRG_DEFAULT_PAIRS` di akhir berkas;
  - `backend/access_modules.py`: `ACTION_LABEL.update`.
- Modify (kait):
  - `backend/services/makloon_order_service.py`: tanda tangan `issue_step`, satu blok sebelum
    `if picked or uom_trail:`, dua baris sesudah `apply_issue_qty`;
  - `backend/schemas_makloon.py` (`MakloonIssueIn.deviation_reason: str = Field("", max_length=300)`);
  - `backend/routers/makloon_orders.py` (`issue_order_step` meneruskan `can_approve_deviation`, `deviation_reason`).

**Interfaces — Produces:**
- `KUNCI = "makloon.toleransi_kirim_pct"`.
- `async toleransi_pct(entity_id: str) -> float`: `value_of(KUNCI, {"entity_id": …})`. Bila galat, cadangannya
  `config_registry.require(KUNCI)["default"]`.
- `batas(target: float, pct: float) -> tuple[float, float]`: dibulatkan 2 desimal.
- `dalam_batas(qty: float, bawah: float, atas: float) -> bool`: ε 0,005.
- `selisih(qty: float, target: float) -> tuple[float, float]`: `(qty−target, pct)` 2 desimal; target 0 → pct 0.
- `async periksa(order: dict, step: dict, qty: float, *, roll_ids: list[str], actor_name: str, can_approve: bool, alasan: str = "", persetujuan_daftar: dict | None = None) -> dict | None`:
  aturan persis spec §6.2.
  - Mengembalikan `None` bila `input_qty ≤ 0` atau qty di dalam batas.
  - Mengembalikan dict `persetujuan` `{sumber, oleh, alasan, pada, toleransi_pct, bawah, atas, qty, rencana,
    selisih_pct}` bila disetujui.
  - Selain itu melempar 409 `DI_LUAR_TOLERANSI`.
  - `persetujuan_daftar` = `approval` daftar kirim (spec §7.3: `by`, `alasan`, `at`, `qty`, `roll_ids`). Ia cocok bila
    `sorted(roll_ids)` sama dan `|qty − persetujuan_daftar["qty"]| ≤ 0,01`.
  - Alasan sah = `input_rules.reason_problem(alasan) is None`.
- `issue_step(..., can_approve_deviation: bool = False, deviation_reason: str = "", pre_approval: dict | None = None)`:
  - penjaga dipanggil hanya bila `sent_from` kosong, **sebelum** `apply_issue_qty` dan klaim saga;
  - `pre_approval` diteruskan sebagai `persetujuan_daftar`;
  - `roll_ids` = id `picked["rolls"]` (atau `[]` jalur jumlah);
  - bila ada persetujuan: `deviation["persetujuan"] = persetujuan` plus satu baris riwayat
    `_tl(order, "issue_deviation_approved", f"Step {seq}: selisih disetujui {oleh} — {alasan}")`.

- [ ] **Step 1: Tulis pembantu & tes gagal** `test_GRG1_toleransi_kirim.py`. SPK `input_qty` 600 yard, roll 250 / 240 /
  180 / 170 / 130 / 100, batas 3 % = 582–618. Tiap kasus membuat SPK dan roll sendiri lewat pembantu (roll terkirim
  tidak dipakai ulang).
  - `U1_di_dalam_batas`: `warehouse_admin` mengirim roll 250+180+170 = 600 lewat `/issue` `roll_ids` → 200, tanpa
    `persetujuan`. Lalu SPK baru dengan roll 250+240+100 = 590 (−1,67 %) → 200, `issue_deviation.diff_pct == -1.67`,
    tanpa `persetujuan`.
  - `U2_di_luar_ditolak`: `warehouse_admin`, roll 250+170+130 = 550 (−8,33 %). Harapan:
    - 409; `detail.code == "DI_LUAR_TOLERANSI"`;
    - `detail.bawah == 582`, `detail.atas == 618`, `detail.bisa_setujui is False`;
    - langkah tetap `pending`, ketiga roll tetap `available`, tidak ada jurnal `makloon` baru.
  - `U3_penyetuju_dengan_alasan`: admin, roll yang sama + `deviation_reason="mitra minta kurang"` → 200.
    `issue_deviation.persetujuan` berisi `sumber == "langsung"`, `oleh` = nama admin, `alasan`; ada baris riwayat
    `issue_deviation_approved`.
  - `U4_penyetuju_tanpa_alasan`: admin tanpa alasan → 409. `detail.bisa_setujui is True`, dan pesan memuat
    `isi alasan selisih`.
  - `U5_per_pt`: `PUT /api/config/values` `makloon.toleransi_kirim_pct=10` lingkup `entity` `ent_ksc` (batas 540–660).
    Harapan:
    - kirim 550 oleh `warehouse_admin` → 200;
    - SPK `ent_kanda` 600 → 550 → 409 (bawaan 3).
  - `U6_nol`: nilai 0 di `ent_ksc` → kirim 590 → 409.
  - `U7_terusan_tidak_dinilai`: panggil `issue_step(..., roll_ids=[550 yard], sent_from={"kind": "mitra", "id": "x",
    "name": "x"})` langsung → berhasil tanpa 409.
  - `U8_izin`: peran `peran_tanpa_acuan({"makloon_order": ["view", "issue", "approve_issue_deviation"]})` + alasan →
    200 untuk kiriman 550. Peran `peran_manajer_kosong()` → 403 di `/issue`.
  - `U9_registri`: `config_registry.require("makloon.toleransi_kirim_pct")["default"] == 3`; ketiga bidang
    eksplisit tertulis; `DEFAULT_PERMISSIONS` admin/manager/finance memuat `approve_issue_deviation`.
- [ ] **Step 2:** `UJI_MEM test_GRG1_toleransi_kirim.py`. Harapan: GAGAL.
- [ ] **Step 3:** Implementasi modul + kait.
  `consumers=("services/makloon_kirim_toleransi.py:toleransi_pct",)`. Help & example persis spec §6.1. Example:
  `3 % · SPK 5.000 yard → 4.850–5.150 yard langsung tercatat; 4.800 yard perlu persetujuan`.
- [ ] **Step 4:** Jalankan:
  - `UJI_MEM test_GRG1_toleransi_kirim.py test_G2F_stok_wip_mitra.py test_MK0_makloon_cepat.py test_PK37_kunci_dokumen.py test_KFIN01_finance_setara_manajer.py`;
  - `docker exec -w /app kn-greige-uji python scripts/guardrails/verify_config_text.py`;
  - `… verify_config_convention.py`;
  - `… python scripts/audit_config_wiring.py`.

  Harapan: LULUS, 0 pelanggaran baru.
- [ ] **Step 5: Commit** `[GRG-T1] Toleransi kirim bahan makloon per PT + izin setujui selisih + penjaga issue_step`.

---

### Task 2: Saran roll utuh — algoritma subset-sum + endpoint

**Files:**
- Create: `backend/services/makloon_roll_saran.py`, `backend/routers/makloon_daftar_kirim.py` (router baru; Task 3
  menambah endpoint lain), `backend/tests_mem/test_GRG2_saran_roll.py`.
- Modify: `backend/server.py` (satu impor + satu `include_router`, pola `makloon_wip`).

**Interfaces:**
- Consumes:
  - `makloon_kirim_toleransi.toleransi_pct`, `batas`, `dalam_batas`, `selisih` (Task 1);
  - `makloon_issue_rolls.block_reason`;
  - `makloon_roll_lock._fifo_key`, `roll_locks`;
  - `material_reservation_service.own_lock_ids`;
  - `handheld_tasks.epc_map`.
- Produces:
  - `MAKS_KANDIDAT = 400`, `BIT_MAKS = 200_000`.
  - `ALASAN = {"TANPA_TAG": …, "PANJANG_BELUM_TERVERIFIKASI": …, "PANJANG_KOSONG": …, "SATUAN_BERBEDA": …}`, teks
    persis spec §5.1.
  - `pilih_roll_utuh(kandidat: list[dict], target: float, toleransi_pct: float, *, maks_kandidat: int = MAKS_KANDIDAT) -> dict`.
    Murni, tanpa I/O. `kandidat` sudah urut preferensi, item `{id, length, …}`. Hasil:
    `{roll_ids, total, status, bawah, atas, selisih, selisih_pct, grid, kandidat_dipakai, kandidat_dibatasi}`, dengan
    `status ∈ {"pas", "di_luar_toleransi", "stok_kurang", "tanpa_kandidat"}`.
  - `async pilah_roll(order: dict, step: dict, warehouse_id: str, rolls: list[dict], own_ids: list[str]) -> tuple[list[dict], list[dict]]`
    → `(layak, ditolak)`:
    - `layak` item = `{id, roll_no, length, unit, epc, lot, dye_lot, grade, bin_code, cadangan_spk_ini}`;
    - `ditolak` item = `{roll_id, roll_no, length, kode, alasan, http}`.

    Aturan spec §5.1. Pemeriksaan pertama yang gagal menentukan `kode`, dengan urutan:
    1. `PANJANG_KOSONG` (≤ 0,005 atau tidak ada);
    2. `PANJANG_BELUM_TERVERIFIKASI`;
    3. `SATUAN_BERBEDA`;
    4. `TANPA_TAG`;
    5. `TERTAHAN` (`block_reason`, `http` dari sana).

    Ini satu-satunya pemilah; Task 3 memakainya untuk validasi simpan. Kueri kandidat saran = produk, gudang, PT,
    `status ∉ {consumed, delivered, returned_supplier, subcon}`, **tanpa** saringan panjang, supaya roll berpanjang kosong
    ikut diperingatkan.
  - `async saran_untuk_langkah(mko_id: str, seq: int, warehouse_id: str = "") -> dict` → bentuk jawaban
    `GET …/roll-suggestion`:
    ```
    {mko_id, seq, warehouse_id, product_id, unit, target_qty, toleransi_pct, bawah, atas, status,
     rolls[…layak terpilih, urut bin_code lalu roll_no], total_qty, roll_count, selisih_qty, selisih_pct,
     tidak_disarankan[≤ 50], tidak_disarankan_total, kandidat_total, kandidat_dipakai, kandidat_dibatasi, grid}
    ```
    Gudang kosong = gudang sumber langkah/SPK; masih kosong → 400.
  - `GET /api/makloon-orders/{mko_id}/steps/{seq}/roll-suggestion?warehouse_id=`: izin `makloon_order.view`,
    `assert_entity_access`, `warehouse_scope_service.assert_usable` bila gudang diisi.

Inti `pilih_roll_utuh` (urutan langkah ditentukan spec §5.2, ditulis di sini karena tes tidak menentukan cara
rekonstruksinya):

```python
dipakai = kandidat[:maks_kandidat]
skala = 100.0                                    # grid = 1/skala: 0,01 → 0,1 → 1 → 10
while (atas + max(r["length"] for r in dipakai)) * skala > BIT_MAKS:
    skala /= 10
w = [max(1, round(r["length"] * skala)) for r in dipakai]
cap = math.ceil(atas * skala) + max(w)
mask = (1 << (cap + 1)) - 1
reach = [1]
for wi in w:
    reach.append((reach[-1] | (reach[-1] << wi)) & mask)
t = round(target * skala)
s = next(v for d in range(cap + 1) for v in (t + d, t - d) if 0 < v <= cap and (reach[-1] >> v) & 1)
pilih = []
for i in range(len(dipakai), 0, -1):              # lewati roll paling tidak disukai bila jumlah tetap tercapai
    if not (reach[i - 1] >> s) & 1:
        pilih.append(i - 1)
        s -= w[i - 1]
```

Total dan status dihitung dari panjang asli (spec §5.2 butir 6–7). `stok_kurang` berlaku bila Σ semua `dipakai` <
`bawah` dan `kandidat_dibatasi` salah.

- [ ] **Step 1: Tulis tes gagal** `test_GRG2_saran_roll.py`.
  - `U1_kombinasi_tepat`: kandidat (FIFO) 250, 240, 180, 170, 130; T 600, p 3. Hitungan: jumlah 600 hanya
    250+180+170. Harapan: `roll_ids == [r250, r180, r170]`, `total == 600`, `status == "pas"`, `selisih == 0`,
    `bawah == 582`, `atas == 618`.
  - `U2_seri_ke_atas`: 260, 250, 245; T 500. Hitungan: 495 (250+245, −5) dan 505 (260+245, +5) seri → yang ≥
    target. Harapan: `roll_ids == [r260, r245]`, `total == 505`.
  - `U3_seri_ke_tertua`: 150 (tertua), 150, 150; T 300 → dua roll pertama.
  - `U4_tidak_bisa_masuk_batas`: 150, 160; T 100. Hitungan: |150−100| = 50 < |160−100|. Harapan: `[r150]`,
    `status == "di_luar_toleransi"`, `selisih_pct == 50.0`.
  - `U5_stok_kurang`: 150, 160; T 1.000 → keduanya, `total == 310`, `status == "stok_kurang"`.
  - `U6_besar`: 400 roll panjang 150 + (i mod 7)·0,37; T 50.000. Harapan: `grid == 1.0`, `status == "pas"`,
    48.500 ≤ `total` ≤ 51.500. Kandidat 401 → `kandidat_dibatasi is True`.
  - `U7_endpoint_pilah` (fixture `dunia_grg`, SPK 600): roll layak 250 (A-02), 180 (B-01), 170 (A-01) + roll
    tanpa tag 300 + roll `length_verified=False` 200 + roll satuan `meter` 100 + roll dipesan SO (`reserved_ref`) 240.
    Harapan:
    - `rolls` = tiga roll layak urut `bin_code` (A-01, A-02, B-01);
    - setiap baris memuat `epc` & `bin_code`; `total_qty == 600`;
    - `tidak_disarankan` memuat keempat sisanya dengan `kode` `TANPA_TAG`, `PANJANG_BELUM_TERVERIFIKASI`,
      `SATUAN_BERBEDA`, `TERTAHAN`, beserta teks spec §5.1.
  - `U8_cadangan_sendiri_dulu`: SPK dibuat dulu, lalu roll disisipkan sesudahnya, supaya cadangan otomatis tidak
    mengunci apa pun. Fixture:
    - dokumen `material_reservations` aktif `{ref_id: mko_id, product_id, status: "active"}`;
    - entri kunci `length_reservations` (pola `makloon_roll_lock`) hanya di roll B (lebih baru);
    - roll A (lebih tua) tanpa kunci;
    - keduanya 150; T 150.

    Harapan: roll B dipilih, `cadangan_spk_ini is True`.
  - `U9_jumlah_spk_kosong`: langkah `input_qty` 0 → 400 `JUMLAH_SPK_KOSONG`.
  - `U10_izin_pt`: pengguna `ent_kanda` → 403/404 untuk SPK `ent_ksc`; `peran_manajer_kosong` → 403.
- [ ] **Step 2:** `UJI_MEM test_GRG2_saran_roll.py`. Harapan: GAGAL.
- [ ] **Step 3:** Implementasi.
- [ ] **Step 4:** `UJI_MEM test_GRG2_saran_roll.py test_GRG1_toleransi_kirim.py test_PRT8_sapuan_izin.py`. Harapan:
  LULUS.
- [ ] **Step 5: Commit** `[GRG-T2] Saran roll utuh terdekat jumlah SPK (subset-sum, cadangan sendiri → FIFO) + endpoint`.

---

### Task 3: Daftar kirim bahan — koleksi, simpan, setujui, kirim, batal, sinkron

**Files:**
- Create: `backend/services/makloon_daftar_kirim.py`, `backend/tests_mem/test_GRG3_daftar_kirim.py`.
- Modify:
  - `backend/routers/makloon_daftar_kirim.py`: endpoint spec §7.4 kecuali `check/cancel`;
  - `backend/indexes.py` (blok `# GRG`): `INDEX_SPECS["makloon_issue_plans"]`,
    `ID_INDEX_COLLECTIONS_MORE.append("makloon_issue_plans")`, `REQUIRED_UNIQUE_INDEXES += [uq_mip_active]`.
    Periksa dulu bahwa daftar itu dibaca saat jalan, bukan digabung saat impor sebelum blok GRG. Bila digabung,
    letakkan blok tepat sesudah definisinya. Aturan yang sama berlaku untuk `IDEMPOTENT_PATTERNS`, `IMPACT`,
    `LOADING_KINDS`, `SESSION_KIND`, dan `KINDS` di tugas lain;
  - `backend/idempotency.py` (blok `# GRG`):
    `IDEMPOTENT_PATTERNS += (re.compile(r"^/api/makloon-orders/[^/]+/steps/\d+/issue-plan/issue/?$"),)`;
  - `scripts/verify_contract.py`: koleksi kanonik `makloon_issue_plans`;
  - `backend/tests_mem/test_PK14_indeks_wajib.py`: `GRG3_INDEKS = 1` + suku hitungan dengan komentar.

**Interfaces:**
- Consumes: `pilah_roll`, `saran_untuk_langkah` (Task 2); `periksa`, `toleransi_pct`, `batas` (Task 1);
  `issue_step(…, can_approve_deviation, deviation_reason, pre_approval)` (Task 1).
- Produces:
  - `KOLEKSI = "makloon_issue_plans"`, `AKTIF = ("draft", "loading", "checked")`.
  - `async aktif_untuk(mko_id: str, seq: int) -> dict | None`: dokumen mentah.
  - `async sinkron(plan: dict) -> dict`: SPK batal atau langkah bukan `pending` → `cancelled` + sesi terbuka
    `cancelled`, tulisan CAS status.
  - `akan_dikirim(plan: dict) -> tuple[list[str], float]`: `checked` → `check.shipped_*`; `draft` → semua roll daftar.
  - `async tampilan(plan: dict) -> dict`: plan + `target_qty`, `toleransi_pct` berlaku, `bawah`, `atas`,
    `total_qty`, `roll_count`, `selisih_qty`, `selisih_pct`, `dalam_toleransi`, `perlu_persetujuan`, `kirim`
    `{roll_count, qty}`, `cek` `{open, matched, expected}`.
  - `async ambil(mko_id: str, seq: int) -> dict | None` = sinkron + tampilan.
  - `async simpan(mko_id: str, seq: int, *, warehouse_id: str, roll_ids: list[str], rev: int | None, actor: dict) -> dict`:
    - langkah bukan `pending` → 409 `LANGKAH_SUDAH_DIKIRIM`;
    - roll divalidasi lewat `pilah_roll`. Roll pertama di `ditolak` → galat. Peta `kode` → `code`:

      | `kode` | `code` | HTTP |
      |---|---|---|
      | `TANPA_TAG` | `ROLL_TANPA_TAG` | 400 |
      | `PANJANG_BELUM_TERVERIFIKASI`, `PANJANG_KOSONG` | `PANJANG_BELUM_TERVERIFIKASI` | 400 |
      | `SATUAN_BERBEDA` | `SATUAN_ROLL_BERBEDA` | 400 |
      | `TERTAHAN` | `ROLL_TIDAK_BISA_DIKIRIM` | `http` dari `block_reason` |

      Id roll yang tidak ada → 400 `ROLL_TIDAK_BISA_DIKIRIM` `Roll {id} tidak ditemukan.`;
    - daftar aktif ada dan `rev` tidak sama → 409 `DAFTAR_KIRIM_BERUBAH`;
    - `DuplicateKeyError` → 409 yang sama;
    - status `checked` → `draft` (cek gugur); `approval = None`; `rev += 1`;
    - status `loading` → panggil `makloon_cek_muat.segarkan_harapan(plan)` (Task 4; sampai Task 4 selesai berupa
      fungsi kosong yang sudah ada di modul itu).
  - `async batal(mko_id, seq, *, alasan, actor) -> dict`.
  - `async setujui(mko_id, seq, *, alasan, actor) -> dict`: aturan spec §7.3.
  - `async kirim(mko_id, seq, *, actor, can_approve: bool, alasan_selisih: str = "") -> dict` → `{plan, order}`,
    aturan spec §7.3 termasuk lanjut aman.
  - Status dan galat persis spec §7.2–§7.3. Setiap perubahan menulis `history` (≤ 100) dan satu `audit(...)`:
    `makloon_issue_plan_saved`, `…_cancelled`, `…_approved`, `…_issued`.
  - Router (izin persis spec §7.4):
    - `GET`/`POST /api/makloon-orders/{mko_id}/steps/{seq}/issue-plan`;
    - `POST …/issue-plan/cancel`, `…/approve`, `…/issue`;
    - `can_approve = await has_permission(actor, "makloon_order", "approve_issue_deviation")`.

- [ ] **Step 1: Tulis tes gagal** `test_GRG3_daftar_kirim.py`. Gunakan `dunia_grg`, SPK 600, roll 250/240/180/170/130
  (A-01…).
  - `U1_simpan_dari_saran`: POST `roll_ids` saran (250/180/170). Harapan:
    - `status == "draft"`, `aktif is True`, `rev == 1`;
    - `nomor == f"{mko_number}/L1"`;
    - `total_qty == 600`, `dalam_toleransi is True`; GET mengembalikan yang sama.
  - `U2_ganti_dengan_rev`: POST ulang dengan `rev: 1` dan roll 250/240/130 (620) → `rev == 2`,
    `dalam_toleransi is False` (618 < 620), `perlu_persetujuan is True`. `count_documents({mko_id, aktif: True}) == 1`.
  - `U3_tanpa_rev_ditolak`: POST tanpa `rev` padahal daftar aktif → 409 `DAFTAR_KIRIM_BERUBAH`. Juga: tambalan
    `insert_one` yang melempar `DuplicateKeyError` pada SPK lain tanpa daftar → 409 yang sama.
  - `U4_validasi_roll`: roll tanpa tag → 400 `ROLL_TANPA_TAG` (pesan memuat nomor roll); roll `length_verified=False`
    → 400 `PANJANG_BELUM_TERVERIFIKASI`; roll dipesan SO → 409 `ROLL_TIDAK_BISA_DIKIRIM`.
  - `U5_kirim_draft_dalam_batas` (daftar U1): POST `…/issue` dengan header `Idempotency-Key` → 200.
    - Langkah `issued`, `issued_roll_ids` = tiga roll daftar, ketiganya `subcon`.
    - Daftar `issued`, field `aktif` tidak ada, `issued.qty == 600`.
    - Kirim ulang dengan kunci yang sama → 200 (jawaban tersimpan). Langkah tidak berubah, roll lain (240/130) tetap
      `available`.
    - **Lanjut aman** (SPK kedua): tambal penanda daftar `issued` supaya melempar sekali → 500. Panggil lagi dengan
      kunci baru → 200, daftar `issued`, satu jurnal kirim dan satu surat jalan saja.
  - `U6_di_luar_butuh_setuju`: daftar 620. `warehouse_admin` kirim → 409 `DI_LUAR_TOLERANSI`. Admin `…/approve`
    `{alasan: "mitra minta lebih"}` → `approval.qty == 620`, `approval.roll_ids` = tiga roll. Lalu `warehouse_admin`
    kirim → 200, `issue_deviation.persetujuan.sumber == "daftar_kirim"`.
  - `U7_setuju_tidak_perlu_dan_gugur`: daftar 600 → `…/approve` 409 `PERSETUJUAN_TIDAK_PERLU`. Daftar 620 disetujui,
    lalu disimpan ulang dengan roll lain → `approval is None`.
  - `U8_sinkron_basi`: daftar aktif, lalu langkah dikirim lewat `/issue` lama (roll lain). Harapan: GET →
    `status == "cancelled"`, `cancel.alasan` memuat `jalur lain`. Kasus kedua: SPK dibatalkan → sama.
  - `U9_roll_diambil_dokumen_lain` (Review Focus 1): daftar U1, lalu roll 180 diberi `reserved_ref` SO. Kirim → 409
    menyebut nomor roll 180. Roll 250/170 tetap `available`, langkah `pending`, daftar `draft`.
  - `U10_batal`: `…/cancel` tanpa alasan → galat alasan; dengan alasan → `cancelled`.
  - `U11_toleransi_dibaca_saat_ini`: daftar 620 disimpan, lalu pengaturan PT diubah ke 5 % (570–630). GET →
    `dalam_toleransi is True`.
  - `U12_izin`: `peran_tanpa_acuan({"makloon_order": ["view", "issue"]})` → `…/approve` 403; `peran_manajer_kosong` →
    GET 403.
- [ ] **Step 2:** `UJI_MEM test_GRG3_daftar_kirim.py`. Harapan: GAGAL.
- [ ] **Step 3:** Implementasi. `makloon_cek_muat.py` dibuat di tugas ini berisi
  `async def segarkan_harapan(plan): return None` saja; Task 4 mengisinya.
- [ ] **Step 4:** `UJI_MEM test_GRG3_daftar_kirim.py test_GRG2_saran_roll.py test_GRG1_toleransi_kirim.py test_PK14_indeks_wajib.py test_PRT8_sapuan_izin.py`,
  lalu `docker exec -w /app kn-greige-uji python scripts/verify_contract.py`. Harapan: LULUS, dan koleksi baru dikenal.
- [ ] **Step 5: Commit** `[GRG-T3] Daftar kirim bahan makloon (satu aktif per langkah, persetujuan selisih, kirim dari daftar)`.

---

### Task 4: Sesi cek muat makloon — mulai, hasil, batal, segarkan harapan

**Files:**
- Modify: `backend/services/makloon_cek_muat.py` (dari Task 3), `backend/routers/makloon_daftar_kirim.py`
  (`POST …/issue-plan/check/cancel`).
- Test: `backend/tests_mem/test_GRG4_cek_muat.py`.

**Interfaces:**
- Consumes:
  - `rfid_print_service.scan_session`, `_verify_progress`, `evidence_result`;
  - `atomic_claim.claim`/`finish_set`;
  - `loading_check_service._rejected_open`, `gate_out_state`;
  - `handheld_tasks.epc_map`;
  - `makloon_daftar_kirim.aktif_untuk`/`tampilan`;
  - `makloon_kirim_toleransi`.
- Produces:
  - `SESSION_KIND = "makloon_loading"`.
  - `async mulai(plan_id: str, *, actor_name: str, entity_ids: list[str]) -> dict`:
    - mengembalikan sesi terbuka bila sudah ada;
    - bila belum, membuat sesi spec §8.1 dan mengubah daftar `draft`/`checked` → `loading` (CAS);
    - dari `checked`: `check` pindah ke `checks_riwayat` (≤ 20), `approval = None`.
  - `def hitung_hasil(plan: dict, sess: dict, rolls_now: dict[str, dict], *, pct: float, target: float) -> dict`:
    murni, menghasilkan `check` spec §8.1.
    - `rolls_now` = roll daftar terkini per id.
    - Bukti = `proof_epcs` ∪ `simulated_epcs`, dikurangi EPC yang hanya `manual_epcs`.
    - `kembalikan` = (`scanned − expected − manual_only`) + `_rejected_open`.
    - `result = evidence_result(sess, clean)`.
  - `async selesai(session_id: str, *, entity_ids: list[str], actor_name: str, device_name: str = "") -> dict` →
    `{session: brief, result, makloon: {shipped_qty, shipped_count, dalam_toleransi, selisih_pct, kembalikan_count}}`.
    - harapan dihitung ulang dari roll daftar;
    - klaim sesi, lalu daftar `loading` → `checked` (CAS `session_id`), sesi `completed`.
  - `async batal_cek(mko_id: str, seq: int, *, alasan: str, actor_name: str) -> dict`: sesi `cancelled`, daftar
    `loading` → `draft`.
  - `async segarkan_harapan(plan: dict) -> None`: `$set expected/untagged` pada sesi terbuka (CAS `status: open`, tanpa
    `saga_lock`).
  - Cabang `checked` di `makloon_daftar_kirim.kirim` sudah ditulis di Task 3 (spec §7.3) dan **diuji di sini**. Bila
    hasil bukan `clean`/simulasi sah:
    - `kembalikan` tidak kosong → `CEK_MUAT_TIDAK_BERSIH`;
    - `shipped_roll_ids` kosong → `TIDAK_ADA_ROLL_TERBACA`.

- [ ] **Step 1: Tulis tes gagal** `test_GRG4_cek_muat.py`. Gunakan `dunia_grg`, daftar 4 roll: 250 / 180 / 170 / 130
  = 730. SPK 600 → batas 582–618. Pindai lewat `scan_session(..., source="device")`.
  - `U1_mulai_idempoten`: `mulai` dua kali → sesi sama. Harapan:
    - `kind == "makloon_loading"`, `expected` 4 EPC dengan `roll_no`;
    - daftar `loading`, `session_id` terisi.
  - `U2_bersih_sebagian_dimuat`: pindai EPC 250/180/170 → `selesai`. Hitungan: 250+180+170 = 600. Harapan:
    - `result == "clean"`, `shipped_count == 3`, `shipped_qty == 600`, `dalam_toleransi is True`;
    - `tidak_dimuat` = [roll 130], `kembalikan == []`; daftar `checked`.
  - `U3_asing_kotor`: sesi baru (mulai dari `checked` → riwayat 1). Pindai 3 EPC + 1 EPC roll lain gudang. Harapan:
    - `result == "with_issues"`, `kembalikan` memuat EPC itu dengan `roll_no`;
    - kirim (Task 3 endpoint) → 409 `CEK_MUAT_TIDAK_BERSIH`, pesan memuat `1 roll`.
  - `U4_manual_bukan_bukti`: pindai 250 lewat `source="manual"` dan 180 lewat `device`. Harapan:
    `shipped_roll_ids == [r180]` (Hitungan: 180 di luar batas 582–618 → `dalam_toleransi is False`).
  - `U5_simulasi`: pindai `source="simulated"` → `result == "simulated"`. Kirim → 409 `CEK_MUAT_SIMULASI`. Nyalakan
    `wms.rfid_simulation` PT → kirim lolos.
  - `U6_roll_berubah` (Review Focus 5): sesudah `U2`, panjang roll 180 di-`$set` 175. Kirim → 409
    `ROLL_BERUBAH_SESUDAH_CEK` menyebut nomornya, tidak ada roll pindah.
  - `U7_kirim_tepat_yang_terbaca`: ulang `U2`, lalu kirim → langkah `issued_roll_ids` = 3 roll terbaca; roll 130 tetap
    `available`; daftar `issued`.
  - `U8_ubah_saat_loading`: daftar `loading`, simpan ulang tanpa roll 130 + tambah roll 240. Harapan: `expected` sesi
    berisi 250/180/170/240.
  - `U9_batal_cek`: `…/check/cancel` dengan alasan. Harapan: sesi `cancelled`, daftar `draft`. Kirim saat `loading`
    (sebelum batal) → 409 `CEK_MUAT_BERJALAN`.
  - `U10_tidak_ada_terbaca`: selesai tanpa pindai → `result == "with_issues"`, `kembalikan == []`,
    `shipped_count == 0`. Kirim → 409 `TIDAK_ADA_ROLL_TERBACA`.
- [ ] **Step 2:** `UJI_MEM test_GRG4_cek_muat.py`. Harapan: GAGAL.
- [ ] **Step 3:** Implementasi.
- [ ] **Step 4:** `UJI_MEM test_GRG4_cek_muat.py test_GRG3_daftar_kirim.py test_HH_radio_mode.py`. Harapan: LULUS.
- [ ] **Step 5: Commit** `[GRG-T4] Sesi cek muat makloon: hasil per roll terbaca, kembalikan, tidak dimuat, manifest`.

---

### Task 5: Jenis tugas handheld `outbound_makloon` + kompatibilitas APK lama

**Files:**
- Create: `backend/services/handheld_makloon.py`, `backend/tests_mem/test_GRG5_handheld_makloon.py`.
- Modify (blok `# GRG`):
  - `backend/services/handheld_core.py`: `KINDS["outbound_makloon"] = {...}` spec §8.1 dan
    `DEFAULT_PROFILE["rfid"]["range"]["outbound_makloon"] = dict(_RANGE_MUAT)`, ditulis sesudah `PROFILE_LIMITS`;
  - `backend/services/live_topics.py`: `IMPACT += [("/api/handheld/", ["makloon-orders"], False)]` sesudah daftar.
- Modify (kait kecil bertanda `# GRG`):
  - `handheld_tasks.py`:
    - `list_tasks`: dispatch jenis baru ke `handheld_makloon.list_tasks`;
    - `expected`: cabang `kind == "outbound_makloon"` sebelum cabang `SESSION_KINDS` →
      `handheld_makloon.expected_snapshot`;
    - `doc_entities`: cabang jenis baru.

    `STATUS_LABEL` global **tidak** diubah, karena "draft" bisa dipakai dokumen lain. Label status ditulis
    `handheld_makloon` lewat `status_label=` di `_task(...)`.
  - `handheld_sync.py`:
    - `SESSION_KIND["outbound_makloon"] = "makloon_loading"`;
    - `_session_for`: cabang awal → `handheld_makloon.session_for`;
    - `complete.run`: cabang sebelum cabang SO → `handheld_makloon.complete`.
  - `handheld_range.py`:
    - `LOADING_KINDS += ("outbound_makloon",)`;
    - helper `_sasaran_audit(sess) -> tuple[str, str]` (`("makloon_order", mko_id)` untuk kind `makloon_loading`,
      selain itu `("sales_order", order_id)`), dipakai kedua `audit(...)`.
  - `backend/tests_mem/test_HH_radio_mode.py`: `RANGE_BAWAAN` + baris `"outbound_makloon": _MUAT`, perubahan yang
    disengaja.

**Interfaces:**
- Consumes: `makloon_cek_muat.mulai`/`selesai`/`SESSION_KIND` (Task 4); `makloon_daftar_kirim.sinkron`/`tampilan`
  (Task 3); `handheld_tasks._task`, `_row`, `label`; `loading_check_service.gate_out_state`.
- Produces:
  - `KIND = "outbound_makloon"`.
  - `async list_tasks(ctx, kind, limit) -> list[dict]`: baris spec §8.1. `doc_id` = id daftar, `order` =
    `{mko_id, step_seq}`.
  - `async expected_snapshot(ctx, doc_id: str, start: bool) -> dict`. Bentuknya sama dengan `_exp_session`:
    - `rows` (+`qty`, `unit`, `lot`, `bin_code`), `session_id`, `needs_start`, `closed`;
    - `labels_allowed: False`, `untagged`, `version_extra`;
    - blok `makloon` spec §8.1.
    - `start=True` → `makloon_cek_muat.mulai`. Daftar `cancelled`/`issued` → `closed: True`.
  - `async session_for(ctx, doc_id, session_id) -> dict`:
    - panggil `makloon_daftar_kirim.sinkron(plan)` lebih dulu, supaya SPK batal menutup sesi sebelum batch dinilai
      (`expected_snapshot` juga);
    - cakupan PT & gudang (`ctx.assert_warehouse`);
    - sesi harus kind `makloon_loading` dan `plan_id == doc_id`, selain itu 404/409 seperti `_session_for`.
  - `async complete(ctx, sess) -> dict` → `{status: "accepted", result, session, makloon}` + audit
    `makloon_issue_check_completed` (`via: handheld_c72`).
  - `async doc_entities(doc_id) -> list[str]` = `[plan.entity_id]`.

- [ ] **Step 1: Tulis tes gagal** `test_GRG5_handheld_makloon.py`. Perangkat & operator dari `dunia_grg`; daftar 4 roll
  dari Task 4.
  - `U1_konfigurasi_kompatibel`: `GET /api/handheld/device/config`. Harapan:
    - `min_app_version == "0.1.0"`;
    - `kinds` memuat `outbound_makloon`, dan delapan kode lama tetap ada dengan label & urutan sama;
    - `profile.rfid.range.outbound_makloon == {"near": 8, "normal": 10, "far": 14, "default_preset": "near", "strong_rssi_dbm": -60}`.

    `/tasks/summary` memuat jenis baru dengan `open_count == 1`.
  - `U2_daftar_tugas`: operator gudang `dunia_grg` → satu baris. Harapan:
    - `number == nomor`, `expected_count == 4`, `status_label == "Siap muat"`;
    - `subtitle` memuat `target 600 yard (±3%)`.

    Perangkat di gudang lain → 0 baris.
  - `U3_snapshot_mulai`: `GET /tasks/outbound_makloon/{id}/expected?start=true`. Harapan:
    - `session_id` terisi; 4 baris ber-`qty` & `bin_code`;
    - `makloon.batas_bawah == 582`, `makloon.batas_atas == 618`;
    - `labels_allowed is False`; daftar `loading`.
  - `U4_batch_asing_kuat_lemah`: batch 3 EPC daftar + asing RSSI −50 + asing RSSI −75. Harapan:
    - `matched` ×3, `extra` ×1 (−50);
    - −75 tercatat di `nearby_reads` sesi;
    - audit jejak ber-entitas `makloon_order`.
  - `U5_keluarkan_lalu_selesai`: batch kedua `excluded_reads=[{epc: asing −50, reason: "removed"}]` → complete.
    Harapan:
    - `result == "clean"`;
    - `makloon.shipped_qty == 600`, `makloon.kembalikan_count == 0`;
    - daftar `checked`, `check.excluded_count == 1`.
  - `U6_regresi_jenis_lama`: batch `outbound_so` (sesi `_cek_muat` gaya `test_HH_radio_mode`). Kunci jawaban ==
    `KUNCI_HASIL_LAMA` dan tanpa kunci `makloon`.
  - `U7_daftar_diubah_saat_offline` (Review Focus 2): snapshot versi A. Admin mengganti roll 130 dengan 240. Batch
    berisi EPC 130 **tanpa RSSI** (= kuat) + `snapshot_version` A. Harapan:
    - `snapshot_stale is True`; EPC 130 = `extra`;
    - snapshot baru memuat 240 `pending`.
  - `U8_spk_batal_saat_sesi` (Review Focus 4): sesi terbuka, SPK dibatalkan. Batch → `status == "conflict"`,
    `error.code == "DOC_CLOSED"`. Roll tetap `available`.
  - `U9_izin_jenis`: operator tanpa `wms.update` → 403 `PERMISSION_DENIED`.
- [ ] **Step 2:** `UJI_MEM test_GRG5_handheld_makloon.py`. Harapan: GAGAL.
- [ ] **Step 3:** Implementasi.
- [ ] **Step 4:** `UJI_MEM test_GRG5_handheld_makloon.py test_HH_radio_mode.py test_DS2_live_topics.py test_DS6_sinyal_rfid.py test_GRG4_cek_muat.py test_PRT8_sapuan_izin.py`.
  Harapan: LULUS.
- [ ] **Step 5: Commit** `[GRG-T5] Jenis tugas C5 Keluar · Makloon (cek muat daftar kirim) tanpa memutus APK lama`.

---

### Task 6: Web — daftar kirim roll utuh, panel status, alasan selisih, Radio C5

**Files:**
- Create in `frontend/src/features/purchasing/makloon/`:
  - `daftarKirim.js` (murni);
  - `MkoDaftarKirimModal.jsx`;
  - `MkoDaftarKirimPanel.jsx`;
  - `MkoDaftarKirimSlot.jsx`.
- Create test: `frontend/src/features/__tests__/mkoDaftarKirim.test.js`.
- Modify:
  - `makloonApi.js`: fungsi API;
  - `MkoStepModals.jsx`: `IssueModal` prop `canApproveDeviation` + kolom alasan, `onConfirm` argumen ke-5;
  - `MakloonOrderDetailPanel.jsx`: 1 impor + 1 baris pasang slot + `doIssue` meneruskan `deviation_reason` dan galat
    lewat `apiErrorText`;
  - `frontend/src/features/rfid/handheldRadioProfile.js`: `JOB_KINDS` + `FALLBACK_RFID.range.outbound_makloon`;
  - `frontend/src/features/rfid/__tests__/handheldRadio.test.js`: tambah asersi baris baru.

**Interfaces:**
- Consumes: endpoint Task 2–4 (bentuk jawaban di Interfaces tugas itu).
- Produces:
  - `makloonApi`:
    - `fetchRollSuggestion(mkoId, seq, warehouseId)`, `fetchIssuePlan(mkoId, seq)`,
      `saveIssuePlan(mkoId, seq, {warehouse_id, roll_ids, rev})`;
    - `cancelIssuePlan(mkoId, seq, alasan)`, `cancelIssueCheck(mkoId, seq, alasan)`,
      `approveIssuePlan(mkoId, seq, alasan)`;
    - `issueFromPlan(mkoId, seq, {alasan_selisih}, idemKey)`: header `Idempotency-Key`, lewat `useIntentKey("mkoplan")`.
  - `daftarKirim.js`:
    - `ringkasan(rolls, terpilihIds, {target, bawah, atas}) -> {n, total, selisih, selisihPct, status}`, dengan
      `status ∈ {"pas", "di_luar", "kosong"}`;
    - `LABEL_STATUS_TOLERANSI`;
    - `labelStatusDaftar(plan)` → `Siap dicek di handheld` / `Sedang dicek di handheld ({m}/{e})` / `Sudah dicek` /
      `Terkirim` / `Dibatalkan`.
  - `MkoDaftarKirimSlot({mkoId, step, warehouses, defaultWh, perms, onChanged})`: tombol + panel + modal. Tampil hanya
    untuk langkah `pending` dengan aliran kain berpindah. Tombol aksi memakai `can(perms, "makloon_order", …)`.
  - Teks layar persis spec §10.

- [ ] **Step 1: Tulis tes gagal** `mkoDaftarKirim.test.js` (pola mock `phase5MakloonRolls.test.js`).
  - `U1_ringkasan_murni`: roll 250/180/170/130, target 600, batas 582–618. Terpilih 3 pertama → `{n: 3, total: 600,
    status: "pas"}`. Tambah 130 → `total 730`, `status "di_luar"`.
  - `U2_modal_memuat_saran`:
    - mock `roll-suggestion` → tabel 3 baris berurut rak;
    - teks `Target SPK 600 yard · batas 582–618 (3%)`, cip `Di dalam toleransi`;
    - kotak `Tidak disarankan (2)` memuat `tanpa tag RFID aktif — cetak atau tulis tag dulu`.
  - `U3_centang_ubah_status`: hapus centang 170 → cip `Di luar toleransi — perlu persetujuan`, total `430`.
  - `U4_simpan`: klik `Simpan daftar (cek muat di handheld)` → `axios.post` ke `…/issue-plan` dengan `roll_ids`
    terpilih.
  - `U5_panel_hasil_cek`:
    - mock plan `checked` tidak bersih → teks `TIDAK BERSIH`, nomor roll `kembalikan`, `Tidak dimuat (1)`;
    - tombol `Kirim bahan sesuai cek muat` nonaktif;
    - plan bersih → tombol aktif. Klik mengirim header `Idempotency-Key`.
  - `U6_setujui_hanya_berizin`: tombol `Setujui selisih` hanya muncul bila `perms` memuat
    `makloon_order.approve_issue_deviation` dan `perlu_persetujuan`.
  - `U7_issue_modal_alasan`: `IssueModal` dengan `canApproveDeviation` menampilkan
    `mko-issue-deviation-reason`; tanpa prop tidak ada.
  - `handheldRadio.test.js`: baris `radio-outbound_makloon-strong` bernilai `-60`.
- [ ] **Step 2:** `UJI_FE "mkoDaftarKirim|handheldRadio|phase5MakloonRolls"`. Harapan: GAGAL.
- [ ] **Step 3:** Implementasi. `wc -l MakloonOrderDetailPanel.jsx` ≤ 492.
- [ ] **Step 4:** Jalankan:
  - `UJI_FE "mkoDaftarKirim|handheldRadio|phase5MakloonRolls|makloon"`;
  - `docker exec -w /app kn-greige-uji python scripts/audit_create_modal.py`;
  - `… python scripts/audit_i18n_id.py`.

  Harapan: LULUS, tidak ada merah baru.
- [ ] **Step 5: Commit** `[GRG-T6] Layar daftar kirim roll utuh (saran, toleransi, hasil cek muat, setujui selisih) + baris Radio C5`.

---

### Task 7: Aplikasi C5 — jenis Kirim makloon, kartu target, KEMBALIKAN

**Files (di `middleware/c72-app/`):**
- Create:
  - `app/src/main/java/id/kainnusantara/handheld/core/LoadTarget.java`;
  - `app/src/main/java/id/kainnusantara/handheld/LoadTargetCard.java` (tampilan; tanpa logika hitung).
- Modify:
  - `core/TaskKind.java`: `OUTBOUND_MAKLOON` sesudah `OUTBOUND_SAMPLE`, `liveTopic` → `"makloon-orders"`;
  - `core/RangeMode.java`: `BUILTIN` baris `outbound_makloon` = baris muat;
  - `KindLook.java`: kasus baru, teks persis spec §8.2;
  - `ScanActivity.java`, kait saja:
    - `isLoading()` memuat jenis baru;
    - pasang `LoadTargetCard` bila `LoadTarget.of(snap.raw) != null` dan perbarui di tempat penghitung diperbarui;
    - teks baris asing/kepala daftar "bukan daftar kirim · KEMBALIKAN ke rak";
    - teks banner hasil spec §8.2 (+ kalimat gerbang bila `makloon.gerbang_out`);
  - `app/build.gradle`: `versionCode 3`, `versionName '0.3.0-lab'`;
  - `README.md` (baris tabel jenis tugas), `docs/01_PANDUAN_OPERASIONAL.md` (langkah operator),
    `docs/02_ARSITEKTUR_DAN_KONTRAK.md` (jenis `outbound_makloon`, blok snapshot `makloon`, blok jawaban complete
    `makloon`).
- Test: `tests/CoreTest.java` (metode `makloonKind()` & `loadTarget()` dipanggil dari `main`).

**Interfaces:**
- Consumes: snapshot `makloon` `{target_qty, unit, toleransi_pct, batas_bawah, batas_atas, mitra, mko_number,
  step_seq, plan_status, gerbang_out, last_check}` dan baris `qty` (Task 5).
- Produces (`LoadTarget`, Java 8, tanpa Android):
  - `public enum Status { KURANG, PAS, LEBIH }`;
  - `public static LoadTarget of(JSONObject snapshotRaw)`: null bila tanpa blok `makloon`;
  - field `target, lo, hi, tolPct` (double) dan `unit` (String);
  - `public double total(Snapshot s, Set<String> seenEpcs)`: Σ `qty` baris yang EPC-nya terlihat lokal atau
    `done()`;
  - `public int count(Snapshot s, Set<String> seenEpcs)`;
  - `public Status status(double total)`: ε 0,005;
  - `public String line(double total, int count)`;
  - `public static String fmt(double v)`: ribuan titik; bilangan bulat tanpa desimal, selain itu satu desimal koma.

- [ ] **Step 1: Tulis tes host gagal** di `CoreTest`.
  - `makloonKind`:
    - `TaskKind.of("outbound_makloon") == OUTBOUND_MAKLOON`;
    - `needsComplete` benar, `mutatesOnSend` salah;
    - `TaskKind.liveTopic("outbound_makloon").equals("makloon-orders")`;
    - `RangeMode.of(null, "outbound_makloon", 5, 30)` → near 8, `defaultPreset == NEAR`, `strongRssiDbm == -60`;
    - `TaskKind.of("outbound_so")` tetap sama.
  - `loadTarget`:
    - snapshot: blok `makloon {target_qty 600, unit "yard", toleransi_pct 3, batas_bawah 582, batas_atas 618}`, baris
      E1 250, E2 180, E3 170, E4 130 (E4 `state "done"`);
    - `seen = {E1, E2}` → `total == 560` (250+180+130 done), `status == KURANG`;
    - `seen = {E1, E2, E3}` → `total == 730`, `LEBIH`;
    - `seen = {E1, E2, E3}` dengan E4 `pending` → `600`, `PAS`;
    - `line(600, 3).equals("Terpindai 600 / 600 yard · 3 roll · batas 582–618")`;
    - `fmt(4980.5).equals("4.980,5")`;
    - snapshot SO tanpa `makloon` → `LoadTarget.of(...) == null`.
- [ ] **Step 2:** `UJI_C5` (`test-host.ps1`). Harapan: GAGAL (kompilasi/asersi).
- [ ] **Step 3:** Implementasi + dokumen aplikasi.
- [ ] **Step 4:** `UJI_C5` `test-host.ps1`, lalu `build-debug.ps1 -Offline -Lint`. Harapan: semua tes host PASS (garis
  dasar Task 0 + tes baru), BUILD SUCCESSFUL, lint 0 galat. Bangun juga APK `-Deliver` untuk uji pemilik. APK **tidak
  di-commit** (konvensi sejak 0.2.0); catat SHA256 di dokumen hasil.
- [ ] **Step 5: Commit** `[GRG-T7] C5 0.3.0-lab: Kirim makloon (target vs terpindai, roll bukan daftar = KEMBALIKAN)`.

---

### Task 8: Dokumen, uji penuh sekali, gate, peta endpoint→izin, laporan hasil

**Files:**
- `ENTITY_REGISTRY.md`:
  - koleksi `makloon_issue_plans` (awalan `mip_`, field spec §7.1, indeks `uq_mip_active`);
  - `rfid_verify_sessions` kind `makloon_loading`;
  - `makloon_orders.steps[].issue_deviation.persetujuan`;
  - kode galat baru.
- `CODEBASE_MAP.md`: dibangkitkan ulang `PYTHONUTF8=1 python scripts/gen_codebase_map.py` (LF).
- `docs/KN_32_GLOSARIUM_BAHASA_ANTARMUKA.md`: subbagian baru "Kirim bahan makloon per roll (GRG)" — `daftar kirim`,
  `saran roll utuh`, `toleransi kirim`, `kembalikan (roll bukan daftar)`, `tidak dimuat`, `cek muat makloon`.
- `memory/PRD.md` (fitur baru), `SESSION_HANDOFF.md`, `memory/SESSION_HANDOFF.md`.
- `frontend/src/features/__tests__/data/petaEndpointIzin.json`: dibangkitkan ulang.
- Baru: `docs/superpowers/plans/2026-12-16-greige-keluar-per-yard-hasil.md`.

- [ ] **Step 1:** Perbarui dokumen. Laporan hasil memuat:
  - commit per tugas, angka uji, hasil gate, SHA256 APK;
  - keputusan pelaksana (bila menyimpang dari rencana, sebut alasannya);
  - daftar yang ditunda: KP-3/4/6/7 spec §12 sebagai kandidat unit lanjutan;
  - **"Perubahan perilaku sejak rilis"**: kiriman bahan dari gudang dengan selisih > 3 % dari SPK kini butuh
    persetujuan admin/manajer/finance; cara menaikkan toleransi per PT di Pusat Pengaturan › Pembelian › Makloon: kirim
    bahan;
  - **"Langkah pemilik (uji alat C5)"**:
    1. pasang APK 0.3.0-lab di satu C5; C5 lain tetap 0.2.0;
    2. di ERP › Perangkat › Radio C5 setel baris "Cek muat makloon" sama dengan hasil kalibrasi cek muat SO;
    3. buat daftar kirim ±5 roll greige; muat 4 roll + letakkan 1 roll asing ±1 m dan 1 roll ±5 m dari truk;
    4. C5 0.3.0: kartu target berubah tiap roll; asing dekat = merah KEMBALIKAN; jauh = abu-abu/tak terbaca;
       kembalikan & keluarkan beralasan; Selesaikan → BERSIH;
    5. ERP: hasil cek muat tampil; Kirim bahan sesuai cek muat; roll ke-5 tetap Tersedia;
    6. gedung bergerbang: truk lewat gerbang OUT → hijau;
    7. regresi: cek muat SO di C5 0.3.0 **dan** 0.2.0 berjalan seperti sebelumnya;
    8. hapus data uji.
- [ ] **Step 2:** Bangkitkan ulang peta endpoint → izin:
  `docker exec -w /app kn-greige-uji python scripts/audit_sales_roles_ux.py --ekspor-peta frontend/src/features/__tests__/data/petaEndpointIzin.json`,
  salin balik berkasnya ke worktree (`docker cp`), lalu `UJI_MEM test_G3A_T6_panel_403.py test_G2C2_T5_sapuan_alat.py`.
  Catat apa adanya bila masih merah karena hal lain.
- [ ] **Step 3:** `tests_mem` penuh **sekali**: `docker exec -w /app kn-greige-uji python -m pytest backend/tests_mem -n 0 -q`.
  Bandingkan dengan garis dasar Task 0 dan kegagalan lama yang tercatat di hasil rencana terakhir. Harapan: 0 kegagalan
  baru.
- [ ] **Step 4:** Jest terkait **sekali**: `UJI_FE "makloon|mkoDaftarKirim|handheldRadio|rfid|__tests__/phase5"`. Jangan
  bersamaan dengan langkah lain.
- [ ] **Step 5:** Gate **sekali**: `docker exec -w /app kn-greige-uji bash scripts/gate.sh --quick > gate_grg.log`.
  Nilai dengan `python3 scripts/blueprint/bandingkan_pelanggaran_gate.py <garis dasar terbaru di docs/blueprint/garis-dasar-gate/> gate_grg.log`.
  Harapan: tidak ada pelanggaran baru. Gate yang gagal karena ENOMEM dijalankan ulang satu per satu.
- [ ] **Step 6:** `docker exec -w /app kn-greige-uji python scripts/verify_contract.py`. Harapan: PASS.
- [ ] **Step 7: Commit** `[GRG-T8] Dokumen + hasil greige keluar per yard`.
