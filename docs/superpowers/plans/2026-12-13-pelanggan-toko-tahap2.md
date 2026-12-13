# Pelanggan = toko jelas — Tahap 2 (fitur klien T1–T5) — Rencana Kerja

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.
> Satu tugas = satu commit `[PLB-T<n>] …` (bahasa Indonesia, diakhiri baris atribusi).

**Goal:** Delapan permintaan klien terpenuhi di atas fondasi Tahap 1:
- sales mencari toko dan langsung melihat pemegang serta belanja terakhirnya;
- toko tanpa belanja ditangani menurut pengaturan;
- toko bisa dipindah sales/PT dari layar, dan toko lepas bisa diajukan pegang;
- toko baru bisa diverifikasi dengan foto + lokasi;
- pemilik melihat pergerakan toko per sales.

**Architecture:** Modul baru kecil di atas pintu Tahap 1. Router dan layar lama hanya mendapat baris pemasangan.

Modul backend baru:
- `customer_picker` — pemilih toko berhalaman di server;
- `customer_dormancy` — hitungan tanpa belanja;
- `customer_dormancy_cases` dan `customer_dormancy_job` — kasus + tugas harian;
- `customer_claims` — permintaan pegang;
- `customer_verification` — foto, lokasi, keputusan;
- `customer_movement` — laporan pergerakan;
- `customer_desk_queues` — antrean meja Admin Sales.

Semua perubahan pemilik toko tetap lewat `customer_ownership.pindah_pengelola`.

**Tech Stack:** FastAPI + Motor (MongoDB), pytest `backend/tests_mem` (mongomock) + `backend/tests` (HTTP ke dev), React 19 +
Jest (craco).

**Spec:** `docs/superpowers/specs/2026-12-11-pelanggan-toko-design.md` (disetujui pemilik 11 Des 2026). Tahap 2 = §8 T1–T5, dengan
perilaku di §6.1–§6.8 dan kriteria terima §9. Fondasi dan keputusan Tahap 1:
- `docs/superpowers/plans/2026-12-11-pelanggan-toko-tahap1-hasil.md`;
- `docs/superpowers/plans/2026-12-11-pelanggan-toko-tahap1-keputusan.md`.

Standar wajib ada di `docs/blueprint/02_STANDAR.md`. Untuk Task 1 dan Task 11, baca dulu `docs/finance/AUDIT_KEUANGAN_2026-11-13.md`
(RP-01, peta sumber-kebenaran §2.2).

## Global Constraints

- Keputusan pemilik KP-1…KP-6 (spec §2) dan anti-sasaran spec §3 tetap mengikat. Kegagalan berikut berarti tugas gagal:
  - pindah toko mengubah angka bulan lalu;
  - ada data kembar per PT;
  - sales bisa mengambil toko sales lain;
  - aturan baru menolak pesanan yang sedang berjalan;
  - data lama mengunci operasional.
- Keputusan pemilik 13 Des 2026:
  - toko tanpa pemegang tetap tidak bisa dipesan sales (403 `TOKO_LEPAS`); jalannya "Ajukan pegang" (Task 8);
  - profitabilitas tetap memuat walk-in;
  - janji bayar ikut PT pesanan.
  Dua keputusan terakhir tidak mengubah kode.
- Semua perubahan pemegang/PT toko lewat `customer_ownership.pindah_pengelola(customer_id, *, to_sales_id, to_entity_id="",
  reason, kind, actor, ref="")`:
  - jenis yang dipakai di Tahap 2: `pindah_sales`, `pindah_pt`, `lepas`, `ambil`;
  - `ref` = id kasus atau permintaan;
  - aktor sistem = `{"id": "system", "name": "Sistem"}`.
- Definisi belanja = `customer_activity.saring_belanja` / `adalah_belanja`. Belanja terakhir lintas PT =
  `customer_activity.aktivitas_toko`. Tanggal = `book_date.tanggal_buku` (WIB, `YYYY-MM-DD`).
- Hari tanpa belanja (spec §6.5) = hari sejak `max(last_order_at lintas PT, tanggal_buku(owner_since or created_at))`.
  Toko dihitung "tanpa belanja" bila hari itu ≥ batas **dan** (`keep_until` kosong atau hari ini ≥ `keep_until`). Hanya
  `customer_dormancy` yang menghitung ini; semua pembaca (tugas harian, keputusan, laporan, Tanya KN) memanggilnya.
- Kode galat Tahap 1 tetap berlaku, dengan bentuk galat
  `HTTPException(status_code, detail={"code": KODE, "message": pesan, …data})`. Layar membaca dengan `apiErrorText`
  (`frontend/src/utils/apiError.js`). Kode baru, teks persis (`{…}` diisi):
  - `NAMA_TOKO_BELUM_SAH` (409): `Nama toko {nama} belum lengkap (kosong, terlalu pendek, atau sama dengan PIC). Lengkapi nama toko di CRM & Pelanggan dulu.`
  - `TOKO_BELUM_TERVERIFIKASI` (409): `Toko {nama} belum terverifikasi. Kirim foto depan toko dan lokasinya, lalu tunggu persetujuan Admin Sales.`
  - `KASUS_SUDAH_DIPUTUS` (409): `Kasus ini sudah diputus oleh {nama}. Muat ulang daftar.`
  - `KASUS_TIDAK_BERLAKU` (409): `Toko ini sudah belanja lagi atau pemegangnya sudah berubah, jadi kasus ditutup.`
  - `PERMINTAAN_PEGANG_ADA` (409): `Toko ini sudah diajukan pegang oleh {nama}. Tunggu keputusan Admin Sales.`
  - `TOKO_SUDAH_DIPEGANG` (409): `Toko {nama} sudah dipegang {sales}. Permintaan pegang ditutup.`
  - `SUDAH_TERVERIFIKASI` (409): `Toko ini sudah terverifikasi.`
  - `VERIFIKASI_TIDAK_MENUNGGU` (409): `Verifikasi toko ini tidak sedang menunggu keputusan.`
  - `FOTO_LOKASI_WAJIB` (400): `Ambil foto depan toko dan izinkan lokasi HP dulu.`
  - `ALASAN_WAJIB` (400): teks Tahap 1, dipakai juga untuk alasan keputusan kasus, permintaan pegang, dan tolak verifikasi.
- Pengaturan baru: grup `penjualan`, sub-judul `pelanggan` di `backend/config_catalog_pelanggan.py`. Semuanya
  `scopes=("global","entity")` dan `permission=("settings","manage")`.

  | Kunci | Jenis | Bawaan | `bertanggal` | Label |
  |---|---|---|---|---|
  | `pelanggan.hari_tanpa_belanja` | number, `min=7`, `max=365`, `unit="hari"` | 60 | True | `Batas hari toko tanpa belanja` |
  | `pelanggan.tindakan_tanpa_belanja` | enum `laporan` / `antrean` / `lepas` | `laporan` | True | `Tindakan untuk toko tanpa belanja` |
  | `pelanggan.hari_pengingat_sebelum` | number, `min=0`, `max=60`, `unit="hari"` | 0 (mati) | True | `Pengingat ke sales sebelum batas (hari)` |
  | `pelanggan.wajib_foto_lokasi` | bool | False | False | `Wajib foto toko + lokasi saat daftar` |
  | `pelanggan.verifikasi_sebelum_order` | bool | False | True | `Toko baru wajib terverifikasi sebelum order` |

  Label opsi `pelanggan.tindakan_tanpa_belanja`: `laporan` = `Hanya laporan`, `antrean` = `Masuk antrean keputusan manajer`,
  `lepas` = `Lepas dari sales otomatis`.

  Kunci disebut eksplisit di fungsi pembacanya, karena pemeriksa kesehatan pengaturan mencocokkan nama kunci. `consumers=`
  menunjuk fungsi itu. Label ≤ 45 huruf dan lulus `verify_config_text`.
- Izin:
  - keputusan kasus dan permintaan pegang memakai `sales_force.assign`;
  - keputusan verifikasi memakai izin baru `customer.verify` (aksi `verify` sudah ada di `ACTION_LABEL`), diberikan bawaan ke
    setiap peran yang memegang `sales_force.assign` di `DEFAULT_PERMISSIONS`;
  - pemilih, permintaan pegang, kirim bukti verifikasi, dan laporan pergerakan memakai `customer.view` atau `customer.update`
    (dirinci per tugas);
  - akses PT selalu dicek dengan `ctx.can_access(pt)` / `resolve_scope_ids`, sedangkan akses toko dengan
    `customer_service.can_access_customer(user, customer, untuk=…)`.
- Antrean:
  - setiap antrean Pusat Persetujuan baru = satu baris `QUEUES` + satu jenis di `backend/approval_kinds.py`, sehingga INV-APPR-01
    (`scripts/guardrails/verify_approval_queues.py`) tetap lulus;
  - antrean meja Admin Sales baru = id di `desk_queue_access.SALES_ADMIN`, pembangun baris di `customer_desk_queues.py`, dan satu
    baris `_queue(...)` di `work_desk_service.sales_admin_desk`.
- Layar:
  - hub paling banyak 6 tab (02_STANDAR L3, INV-UI-13 `verify_page_tabs.py`);
  - setiap `<PaginationBar>` wajib membawa `exportConfig` (INV-UI-07 `verify_list_export.py`);
  - `to_list(n)` hanya dengan halaman atau saringan (02_STANDAR D4);
  - halaman server memakai amplop `pagination.envelope` `{items,total,page,page_size,has_more}`, `page_size` maks 200.
- Ukuran berkas: Python panduan 800 baris, React 500. Berkas di atas panduan hanya boleh mendapat baris pemasangan:
  - `services/scheduler_service.py` (866), `services/approval_backlog_service.py` (1067), `services/work_desk_service.py` (1631);
  - `permissions_config.py` (1420), `services/ar_aging_service.py` (799), `services/customer_deposit_service.py` (800);
  - `frontend/src/features/pos/CheckoutDrawer.jsx` (581).

  `Customer360Panel.jsx` (491) hanya boleh mendapat komponen kecil yang dipasang. Cek `wc -l` sebelum mengedit.
- Indeks baru ditulis di `backend/indexes.py`. Bila jumlah indeks wajib berubah, perbarui suku hitungan di
  `backend/tests_mem/test_PK14_indeks_wajib.py` (pola `PLG2_INDEKS`), dengan komentar per tugas.
- Line ending LF. Berkas sumber diedit dengan Edit/Write atau skrip `.py`, tidak dengan `Set-Content` PowerShell.
- Commit:
  - hanya berkas sendiri lewat `git commit -- <path…>`; jangan `git add -A`, jangan `git stash`;
  - bukan milik rencana ini: `backend/scripts/latih_keuangan/f_sdm.py`, `backend/scripts/seed_demo_transaksi_kn.py`,
    `docs/reviews/**`, `docs/pelatihan/**`.
- Data nyata dan produksi adalah titik henti; deploy hanya atas izin per tindakan. Jangan menjalankan `verify_state_machine`,
  `verify_concurrency`, `dev_restore_demo.sh`, `seed_realistic`, atau `pelanggan_rapikan.py --terapkan` pada DB dev.
- Uji hemat (`docs/blueprint/03_LINGKUNGAN_UJI.md` §6): uji terarah per tugas. `tests_mem` penuh, jest terkait, dan gate
  `--quick` masing-masing sekali di Task 13. Jangan menjalankan gate, tests_mem, dan jest bersamaan (ENOMEM).
- Hari ini dalam tes selalu disuntik lewat parameter `hari_ini: str | None = None` (`None` = `tanggal_buku()`), supaya tes tidak
  bergantung jam. Tes Tahap 1 `test_G4C_T8_U8` gagal antara 00.00–07.00 WIB karena memakai tanggal UTC.

### Cara menjalankan uji

```bash
export MSYS_NO_PATHCONV=1   # Git Bash
# tests_mem — kontainer kn-plg-uji (dibuat Tahap 1; buat ulang dengan pola rencana Tahap 1 bila hilang)
tar -cf - --exclude=node_modules --exclude=.git backend scripts | docker cp - kn-plg-uji:/app   # tiap kali sebelum menguji
docker exec -w /app kn-plg-uji python -m pytest backend/tests_mem/<berkas> -n 0 -q              # = "UJI_MEM <berkas>"
# backend/tests (lingkungan A) — restart dulu
docker compose -f docker-compose.dev.yml restart backend
docker compose -f docker-compose.dev.yml exec backend python -m pytest tests/<berkas> -n 0 -q  # = "UJI_A <berkas>"
# jest
docker compose -f docker-compose.dev.yml exec frontend yarn test --watchAll=false <pola>       # = "UJI_FE <pola>"
```

Nama tes `test_PLB<n>_U<k>_<ringkas>`, berkas `backend/tests_mem/test_PLB<n>_<ringkas>.py`. Angka harapan ditulis sebagai
hitungan tangan di komentar tes (02_STANDAR §6). Pembantu fixture Tahap 1 ada di `backend/tests_mem/pembantu_plg.py`
(`pelanggan`, `pesanan`, `riwayat`). Tambahkan pembantu bersama Tahap 2 ke berkas itu, jangan membuat salinan.

## Review Focus

1. **Sales mencari toko yang dipegang sales lain.** Harapan: baris tampil dengan nama, kota, pemegang, belanja terakhir, dan
   lencana verifikasi saja. Tidak ada HP, alamat, tim, segmen, piutang, atau harga, baik di jawaban API maupun di layar. Diuji
   di Task 2 (`test_PLB2_U2`).
2. **Tugas harian tanpa belanja berjalan dua kali di hari yang sama** (restart server, jalankan manual dari layar jadwal).
   Harapan: tidak ada kasus kembar, notifikasi kembar, atau lepas ganda. Diuji di Task 5 (`test_PLB5_U4`, `U5`).
3. **Manajer memutus kasus yang sudah basi** (toko sudah belanja lagi atau sudah dipindah lewat jalur lain sesudah kasus
   dibuka). Harapan: 409 `KASUS_TIDAK_BERLAKU`, kasus ditutup `batal`, pemegang tidak berubah. Diuji di Task 6 (`test_PLB6_U6`).
4. **Permintaan pegang disetujui sesudah toko diberi pemegang lewat Pindah Sales.** Harapan: 409 `TOKO_SUDAH_DIPEGANG`,
   permintaan `dibatalkan`, pemegang yang sudah ada tidak tertimpa. Diuji di Task 8 (`test_PLB8_U5`).
5. **Pemilik menyalakan `pelanggan.verifikasi_sebelum_order`.** Harapan:
   - toko lama (didaftarkan sebelum tanggal berlaku) dan pesanan lanjutan tidak terkunci;
   - hanya toko yang didaftarkan sesudah tanggal berlaku dan belum terverifikasi yang ditolak 409 `TOKO_BELUM_TERVERIFIKASI`.

   Diuji di Task 9 (`test_PLB9_U5`).

## Keputusan perancang Tahap 2 (bisa dikoreksi pemilik)

1. Pemilih toko mencari toko yang dikelola PT dalam cakupan pengguna saat ini (PT pesanan). Toko di PT lain muncul di cek
   kembar saat mendaftar (Tahap 1, lintas PT), bukan di pemilih pesanan, karena pesanan hanya boleh di PT pengelola (KP-5).
2. Pemilih memakai alamat `GET /api/customer-picker`, bukan `/api/customers/pick`, agar tidak bentrok dengan rute
   `/customers/{customer_id}`.
3. "Pertahankan" tidak memutar kepemilikan (tidak ada baris riwayat). Ia hanya mengisi `keep_until` dan dicatat di kasus + jejak
   audit. Riwayat pemilik khusus untuk masa kepemilikan, dan tanggal munculnya kembali sama persis dengan spec.
4. Lepas otomatis tetap meninggalkan kasus berstatus `dilepas` oleh Sistem, sebagai jejak dan untuk kolom "status kasus" di
   laporan.
5. Pusat Persetujuan menampilkan jumlah dan daftar tiga antrean baru, lalu membuka meja Admin Sales. Keputusan dibuat di
   dialog meja, karena pindah sales/PT butuh pilihan tujuan.
6. Ekspor laporan pergerakan memakai CSV daftar (`exportConfig` + `fetchAll`) dari endpoint yang sudah tersaring baris sales.
   Registry ekspor hanya mengekspor koleksi tersimpan, sedangkan laporan ini dihitung.
7. `pelanggan.wajib_foto_lokasi` dijaga di form daftar (tombol simpan menunggu foto + lokasi) dan di endpoint unggah bukti (lat/lng
   wajib). Server tidak menolak pembuatan toko, karena buat dan unggah adalah dua permintaan. Pengunci pesanan tetap
   `pelanggan.verifikasi_sebelum_order`.
8. Yang memutus verifikasi harus orang lain dari pengambil foto (`dual_control.tolak_bila_pelaku_sama`).
9. Tugas harian berjalan pukul 06.30 WIB, supaya kasus sudah ada saat manajer mulai kerja.
10. Pindah masuk/keluar dihitung dari peralihan riwayat pemilik yang sales-nya berbeda. Pindah PT dengan sales yang sama tidak
    dihitung sebagai pindah sales.

---

### Task 0: Persiapan — commit rencana, kontainer uji, garis dasar

**Files:** rencana ini.

- [ ] **Step 1:** Jalankan `git status`. Pastikan berkas di luar daftar milik rencana ini tidak ikut ter-commit.
- [ ] **Step 2:** Pastikan kontainer `kn-plg-uji` hidup, lalu salin kode. Jalankan
  `UJI_MEM test_PLG10_pt_pengelola.py test_PLG2_pintu_kepemilikan.py`. Harapan: lulus (garis dasar).
- [ ] **Step 3:** Catat `wc -l` berkas yang akan disentuh di ledger.
- [ ] **Step 4: Commit** `[PLB-T0] Rencana Tahap 2 pelanggan/toko` (`git commit -- docs/superpowers/plans/2026-12-13-pelanggan-toko-tahap2.md`).

---

### Task 1: Sisa Tahap 1 — umur piutang per sales tanpa status kredit menyesatkan

Temuan akhir Tahap 1 (ditunda ke sini): pada `aging_report(sales_id=…)`, `credit_status` dan `available_credit` dihitung dari
sebagian pesanan untuk toko yang tidak pernah dipegang sales itu.

**Files:**
- Modify: `backend/services/ar_aging_service.py` (799 baris — ubah baris yang ada, jumlah baris tidak boleh naik).
- Test: `backend/tests_mem/test_PLB1_umur_per_sales.py`.

**Interfaces — Produces:** bila `sales_id` diisi, baris pelanggan membawa `credit_status = ""`, `available_credit = None`, dan
`credit_note = "Lihat kartu pelanggan"`. Tanpa `sales_id`, perilaku tetap sama.

- [ ] **Step 1: Tulis tes gagal.**
  - `test_PLB1_U1_tanpa_status_kredit_per_sales`: toko T (plafon 1.000.000, piutang toko 1.200.000 = lewat plafon) dengan
    pesanan S1 300.000 dan S2 900.000. Saat ini T dipegang S2. Panggil `aging_report(sales_id=S1)`. Harapan: baris T dengan
    `total` = 300.000 (porsi S1), `credit_status == ""`, `available_credit is None`.
  - `test_PLB1_U2_tanpa_saringan_tetap`: `aging_report()` tanpa sales. Harapan: baris T dengan `credit_status` sama seperti
    sebelum perubahan (lewat plafon).
- [ ] **Step 2:** `UJI_MEM test_PLB1_umur_per_sales.py`. Harapan: GAGAL.
- [ ] **Step 3:** Implementasi di cabang `sales_id` yang sudah ada (tanpa menambah baris bersih).
- [ ] **Step 4:** `UJI_MEM test_PLB1_umur_per_sales.py test_PLG9_piutang_per_pesanan.py`. Juga jalankan
  `UJI_A test_decisions_d4_http.py` (K-01 tetap lulus). Harapan: LULUS.
- [ ] **Step 5: Commit** `[PLB-T1] Umur piutang per sales: status kredit tidak ditampilkan (posisi toko ada di kartu)`.

---

### Task 2: Penjaga nama toko di pesanan + endpoint pemilih toko (T1, spec §6.3–§6.4)

**Files:**
- Create: `backend/services/customer_picker.py`, `backend/routers/customer_picker.py`.
- Modify: `backend/services/customer_order_guard.py` (langkah nama), `backend/server.py` (pasang router).
- Test: `backend/tests_mem/test_PLB2_pemilih_toko.py`.

**Interfaces:**
- Consumes:
  - `customer_identity.periksa_nama_toko(name, pic_name)` (melempar 400 `NAMA_TOKO_KOSONG` / `NAMA_SAMA_PIC`) dan
    `customer_identity.kunci_nama`;
  - `customer_service.can_access_customer(user, customer, untuk=UBAH)`;
  - `customer_activity.aktivitas_toko`;
  - `reminder_policy.active_entity_ids()`;
  - `entity_scope.resolve_scope_ids`.
- Produces:
  - `periksa_pelanggan_pesanan` mendapat langkah baru sesudah `assert_customer_usable` dan sebelum cek PT, khusus pesanan
    bukan lanjutan dan bukan `shared_walk_in`. Bila `periksa_nama_toko` melempar, jawabannya 409 `NAMA_TOKO_BELUM_SAH`.
  - `async cari_toko(actor: dict, entity_ids: list[str], *, q: str = "", page: int = 1, page_size: int = 30,
    hari_ini: str | None = None) -> dict` menghasilkan amplop halaman. Saringannya:
    - toko dengan `entity_id` ∈ `entity_ids` ∩ `active_entity_ids()`;
    - `status` ∉ {`inactive`, `merged`} (`blocked` lama ikut);
    - `shared_walk_in` ikut.
  - Bentuk baris:
    ```
    {id, name, code, city, entity_id, entity_name, assigned_sales_id, assigned_sales_name,
     relasi: "milik"|"tim"|"akses"|"umum"|"lepas"|"lain", bisa_pilih: bool, kunci: ""|"TOKO_LEPAS"|"TOKO_SALES_LAIN",
     last_order_at: "YYYY-MM-DD"|"", hari_sejak_belanja: int|None, verification_status: "belum"|"menunggu"|"terverifikasi"|"ditolak"}
    ```
  - `verification_status` = `(c.get("verification") or {}).get("status") or "belum"`. Task 9 menggantinya dengan
    `customer_identity.status_verifikasi`.
  - Baris dengan `bisa_pilih` juga membawa field ringkas `for_order` yang sekarang dipakai checkout: `phone`, `addresses`,
    `sales_team`, `segment`, `status`, `shared_walk_in`, dan `tax_profile.always_tax_invoice`.
  - Baris `lain` dan `lepas` TIDAK membawa field itu, dan tidak pernah membawa piutang atau harga.
  - Penentuan `relasi`, diperiksa berurutan:
    1. `shared_walk_in` → `umum`.
    2. Aktor = `assigned_sales_id` → `milik`.
    3. Aktor ada di `sales_team` → `tim`.
    4. Tanpa pemegang → `lepas`.
    5. `can_access_customer(…, untuk=UBAH)` → `akses` (pengguna PT, mis. admin/kasir).
    6. Selain itu → `lain`.

    `bisa_pilih` = relasi ∈ {milik, tim, akses, umum}.
  - Pencarian `q`, digabung OR:
    - `name_key` memuat `kunci_nama(q)`;
    - `code` diawali `q` (abaikan huruf besar);
    - `city` diawali `q`;
    - bila `q` memuat ≥ 6 angka: `phone` ∈ bentuk HP baku dari `q`.

    Regex selalu di-escape.
  - Urutan: relasi `milik` < `tim` < `akses` < `umum` < `lepas` < `lain`, lalu `name`. Halaman dihitung di server (agregasi,
    bukan muat semua lalu potong).
  - `GET /api/customer-picker?q=&entity_id=&page=&page_size=` memerlukan izin `customer.view`. `entity_id` kosong = PT aktif
    pengguna. Ia memanggil `cari_toko` dan TIDAK memakai `scope_query` (sales boleh melihat toko lain sebagai baris terkunci,
    spec §6.4).

- [ ] **Step 1: Tulis tes gagal** `test_PLB2_pemilih_toko.py`. Data: PT `ent_ksc`, sales S1 dan S2, admin A, hari ini
  `2026-12-11`. Toko:
  - Michi: S1, kota Bandung, belanja terakhir 2026-10-12;
  - Sari: S2;
  - Abadi: tanpa pemegang;
  - Umum: `shared_walk_in`;
  - Nonaktif: `inactive`;
  - Kanda: di `ent_kanda`.

  Tes:
  - `U1_nama_toko_di_pesanan`:
    - pelanggan `name="Christine"`, `pic_name="Christine"` → `POST /api/sales-orders` = 409 `NAMA_TOKO_BELUM_SAH`, teks persis;
    - pesanan pengganti retur untuk pelanggan itu tetap lolos;
    - pelanggan umum dengan nama apa pun lolos.
  - `U2_baris_terkunci_tanpa_detail`, untuk S1:
    - Michi `milik`/`bisa_pilih`, membawa `addresses`;
    - Sari `lain`/`kunci == "TOKO_SALES_LAIN"`, dengan kunci `phone`, `addresses`, `sales_team`, `segment` tidak ada di baris;
    - Abadi `lepas`/`TOKO_LEPAS`;
    - Umum `umum`.

    Untuk admin A: Sari `akses`/`bisa_pilih`.
  - `U3_cari`: `q="michi"` → Michi. `q="0812-3456-7890"` → toko ber-HP `6281234567890`. `q` kode awalan → toko itu.
    `q="(.*"` tidak galat.
  - `U4_urutan_halaman`: 35 toko milik S1 + 5 milik S2. `page_size=30` → halaman 1 berisi 30 milik S1 dan `has_more=True`;
    halaman 2 berisi 5 milik S1 lalu 5 `lain`.
  - `U5_belanja_terakhir`: Michi `last_order_at == "2026-10-12"`, `hari_sejak_belanja == 60` (11 Des − 12 Okt = 60).
  - `U6_cakupan`: Kanda, Nonaktif, dan toko `merged` tidak muncul; toko `blocked` muncul.
- [ ] **Step 2:** `UJI_MEM test_PLB2_pemilih_toko.py`. Harapan: GAGAL.
- [ ] **Step 3:** Implementasi. Router dipasang di `server.py` dengan satu baris impor dan satu baris `include_router`.
- [ ] **Step 4:** `UJI_MEM test_PLB2_pemilih_toko.py test_PLG10_pt_pengelola.py test_PLG1_identitas.py`. Harapan: LULUS.
- [ ] **Step 5: Commit** `[PLB-T2] Pemilih toko di server (pemegang + belanja terakhir, baris terkunci) + nama toko wajib sah saat pesan`.

---

### Task 3: Komponen pemilih toko + pemilih desktop + label "Nama toko / brand" (T1, spec §6.1, §6.4)

**Files:**
- Create: `frontend/src/features/crm/picker/TokoPicker.jsx`, `frontend/src/features/crm/picker/useTokoPicker.js`,
  `frontend/src/features/__tests__/tokoPicker.test.js`.
- Modify (pemilih):
  - `frontend/src/features/pos/PosStartGate.jsx`;
  - `frontend/src/features/sales/SalesPortal.jsx` (bar pelanggan);
  - `frontend/src/features/pos/CheckoutDrawer.jsx` (hanya baris pemasangan);
  - `frontend/src/features/sales/CreateSpecialOrderForm.jsx` (juga ganti `setErr(e.response?.data?.detail || e.message)` dengan
    `apiErrorText`);
  - `frontend/src/features/samples/CatalogueCreateModal.jsx`.
- Modify (label):
  - `frontend/src/features/crm/CustomerFormModal.jsx:336` → `Nama toko / brand`;
  - `frontend/src/features/crm/CustomerList.jsx` → judul kolom dan header CSV `Nama toko / brand`;
  - `frontend/src/features/admin/useMasterCustomers.js` → header CSV `Nama toko / brand`;
  - `backend/services/export_registry.py` → dataset `customers`: `C("name", "Nama toko / brand")`;
  - `frontend/src/features/admin/AdminView.jsx` → petunjuk impor: kolom `name` = Nama toko / brand (wajib). Header CSV ekspor
    `routers/admin.py` tetap `name`, karena berkas itu juga format impor; labelnya dijelaskan di petunjuk ini;
  - `frontend/src/features/purchasing/makloon/MakloonWizard.jsx:497` → `Untuk toko sendiri`;
  - `docs/KN_32` → glosarium: "nama toko" boleh dipakai sebagai label nama dagang pelanggan.

**Interfaces:**
- Consumes: `GET /api/customer-picker` (Task 2).
- Produces: `<TokoPicker entityId value onPick onClear onAjukanPegang compact testId />`.
  - `onPick(row)` hanya dipanggil untuk baris `bisa_pilih`. `row` membawa field ringkas checkout, jadi pemanggil tidak perlu
    `data.customers` dasbor untuk pemilihan.
  - `onAjukanPegang(row)` bersifat opsional. Bila tidak ada, baris lepas menampilkan teks `Lepas` tanpa tombol. Task 8
    mengisinya.
- Tampilan baris mengikuti spec §6.4. Contoh:
  - `Toko Michi · Bandung   Dipegang: Rina · Belanja terakhir 12 Okt 2026 (60 hr)   [terkunci]`
  - `Toko Sari · Bandung   Milik Anda · Belanja terakhir 2 Des 2026 (9 hr)   [Pilih]`
  - `Toko Abadi · Cimahi   Lepas · Belanja terakhir 1 Agu 2026 (132 hr)   [Ajukan pegang]`

  Aturan teks:
  - tanpa belanja: `Belum pernah belanja`;
  - relasi `tim`: `Tim Anda`;
  - relasi `akses`: `Dipegang: {sales}` dengan tombol `[Pilih]`;
  - lencana verifikasi: `Terverifikasi`, `Menunggu verifikasi`, atau `Ditolak`. Status `belum` tidak diberi lencana.

  Tombol `[terkunci]` nonaktif, dan tooltip-nya berisi pesan `TOKO_SALES_LAIN` Tahap 1.
- Cari dengan jeda 300 ms. Daftar memakai tombol `Muat lagi` (bukan `PaginationBar`).

- [ ] **Step 1: Tulis tes jest gagal** `tokoPicker.test.js` (API ditiru):
  - ketiga baris contoh tampil dengan teks di atas;
  - tombol baris `lain` nonaktif dan tidak memanggil `onPick`;
  - baris `milik` memanggil `onPick` dengan `addresses`;
  - mengetik memicu satu permintaan sesudah 300 ms.
- [ ] **Step 2:** `UJI_FE tokoPicker`. Harapan: GAGAL.
- [ ] **Step 3:** Implementasi komponen, lalu pasang di kelima pemilih dan ganti label. `PosStartGate` tetap punya tombol
  `Pelanggan baru` dan `Pakai pelanggan umum`.
- [ ] **Step 4:** `UJI_FE "tokoPicker|PosStartGate|CheckoutDrawer|CustomerFormModal|CustomerList|CreateSpecialOrder"`. Jalankan
  juga `python scripts/guardrails/verify_list_export.py`. Harapan: LULUS, 0 pelanggaran baru.
- [ ] **Step 5: Commit** `[PLB-T3] Pemilih toko (pemegang + belanja terakhir) di POS, checkout, pesanan khusus, sampel + label Nama toko / brand`.

---

### Task 4: Pemilih toko di HP sales (T1, spec §6.4)

**Files — Modify:**
- `frontend/src/features/sales/mobile/MobileCustomerBar.jsx` (dipakai `MobileCart`, `MobileCatalog`);
- `frontend/src/features/pos/mobile/MobileCartSheet.jsx`;
- `frontend/src/features/sales/mobile/MobileSalesNative.jsx` (pesanan khusus);
- `frontend/src/features/sales/mobile/MobileFieldViews.jsx` (pemilih Daftar Harga saja; pemilih Kunjungan tidak diubah karena
  kunjungan bukan pesanan).
- Test: `frontend/src/features/__tests__/mobileTokoPicker.test.js`.

**Interfaces — Consumes:** `<TokoPicker compact … />` (Task 3).

- [ ] **Step 1: Tulis tes jest gagal.** `MobileCustomerBar` memakai `TokoPicker`, tidak menyaring `data.customers` di klien,
  dan baris terkunci tampil `[terkunci]`.
- [ ] **Step 2:** `UJI_FE mobileTokoPicker`. Harapan: GAGAL.
- [ ] **Step 3:** Implementasi. Hapus penyaringan klien `.slice(0,80)` yang lama.
- [ ] **Step 4:** `UJI_FE "mobileTokoPicker|MobileCart|MobileCatalog|MobileSales"`. Harapan: LULUS.
- [ ] **Step 5: Commit** `[PLB-T4] Pemilih toko di HP sales (keranjang, katalog, pesanan khusus, daftar harga)`.

---

### Task 5: Toko tanpa belanja — pengaturan, hitungan, kasus, tugas harian (T2, spec §5.5, §6.5)

**Files:**
- Create: `backend/services/customer_dormancy.py`, `backend/services/customer_dormancy_cases.py`,
  `backend/services/customer_dormancy_job.py`.
- Modify:
  - `backend/config_catalog_pelanggan.py` (+3 kunci tanpa belanja);
  - `backend/services/scheduler_service.py` (satu entri `JOBS`);
  - `backend/indexes.py`:
    - `customer_dormancy_cases`: unik sebagian `uq_dormancy_open` (`customer_id`, filter `{status: "terbuka"}`);
    - `customer_dormancy_cases`: `[entity_id, status, created_at]`;
  - `backend/tests_mem/test_PK14_indeks_wajib.py` (suku hitungan).
- Test: `backend/tests_mem/test_PLB5_tanpa_belanja.py`.

**Interfaces — Produces:**
- `customer_dormancy`:
  - `async batas_hari(entity_id: str) -> int`: `nilai("pelanggan.hari_tanpa_belanja", entity_id)`.
  - `def hari_tanpa_belanja(customer: dict, last_order_at: str, hari_ini: str) -> int`: rumus Global Constraints. Tanpa
    patokan apa pun hasilnya 0.
  - `def tanpa_belanja(customer: dict, last_order_at: str, hari_ini: str, batas: int) -> bool`.
  - `async daftar_toko_pt(entity_id: str, hari_ini: str) -> list[dict]` menghasilkan
    `{customer_id, name, code, entity_id, sales_id, sales_name, last_order_at, reference_date, hari, batas, keep_until}`.
    Isinya toko `status` ∈ {`active`, `blocked`}, bukan walk-in, dengan pemegang. Dibaca per kelompok 1000 lewat kursor (tanpa
    `to_list` terbatas).
- `customer_dormancy_cases`:
  - Koleksi `customer_dormancy_cases`: `{id "cdc_…", customer_id, customer_name, customer_code, entity_id, owner_sales_id,
    owner_sales_name, reference_date, days_without_order, batas, status: terbuka|dipertahankan|dipindah|dilepas|batal,
    decision: {aksi, by_id, by_name, at, reason, to_sales_id, to_entity_id} | None, created_at, closed_at}`.
  - `async buka_kasus(row: dict, *, status: str = "terbuka", decision: dict | None = None) -> dict | None`: `None` bila
    sudah ada kasus terbuka (`DuplicateKeyError` ditelan).
  - `async tutup_kasus_basi(entity_id: str, hari_ini: str) -> int`: kasus `terbuka` ditutup `batal` bila tokonya sudah
    belanja / tidak lagi tanpa belanja (alasan `Toko belanja lagi`), pemegangnya ≠ `owner_sales_id` (`Pemegang berubah`), atau
    statusnya bukan aktif (`Toko nonaktif`). `decision.by_id = "system"`.
- `customer_dormancy_job`:
  - `async job_customer_dormancy_scan(hari_ini: str | None = None) -> dict` → `{created, scanned, detail}`. Per PT di
    `active_entity_ids()`, baca `pelanggan.tindakan_tanpa_belanja` dan `pelanggan.hari_pengingat_sebelum` PT itu:
    - selalu `tutup_kasus_basi` lebih dulu;
    - `laporan`: tidak berbuat apa-apa lagi;
    - `antrean`: `buka_kasus` per toko tanpa belanja. Untuk kasus baru, kirim notifikasi ke pemegang (`create_notification`,
      `recipient_user`, `notif_type="customer_dormancy_case"`, `dedupe_scope="ever"`, `ref=f"dormancy:{case_id}"`) dan ke
      pemegang `sales_force.assign` di PT itu (`create_addressed(permission=("sales_force","assign"), entity_id=pt, …)`);
    - `lepas`: per toko tanpa belanja, panggil `pindah_pengelola(cid, to_sales_id="", kind="lepas",
      reason=f"Otomatis: {hari} hari tanpa belanja (batas {batas} hari).", actor=SISTEM)`, lalu
      `buka_kasus(row, status="dilepas", decision={aksi:"lepas", by_id:"system", by_name:"Sistem", …})`. `ref` riwayat = id
      kasus (buat id kasus lebih dulu). Galat per toko dicatat di `detail` dan pemindaian berlanjut;
    - pengingat `n > 0`: toko dengan `batas - n <= hari < batas` mendapat notifikasi ke pemegang
      (`notif_type="customer_dormancy_reminder"`, `dedupe_scope="ever"`, `ref=f"dormancy-remind:{cid}:{reference_date}"`).
- Entri `JOBS`:
  ```
  {"id": "customer_dormancy_scan", "label": "Toko tanpa belanja",
   "description": "Hitung toko yang melewati batas hari tanpa belanja dan jalankan tindakan sesuai pengaturan PT",
   "kind": "daily", "hour": 6, "minute": 30, "fn": job_customer_dormancy_scan, "link": "sales-admin-desk"}
  ```
- Teks notifikasi:
  - kasus: judul `Toko tanpa belanja: {nama}`, isi
    `{nama} belum belanja {hari} hari (batas {batas}). Manajer akan memutuskan: pertahankan, pindah sales/PT, atau lepas.`;
  - pengingat: judul `Toko hampir tanpa belanja: {nama}`, isi
    `{nama} belum belanja {hari} hari. Dalam {batas-hari} hari toko masuk daftar tanpa belanja.`

- [ ] **Step 1: Tulis tes gagal** `test_PLB5_tanpa_belanja.py`. Batas 60, kecuali disebut lain.
  - `U1_hitung`:
    - `owner_since` 2026-09-01, belanja terakhir 2026-10-12, hari ini 2026-12-11 → 60;
    - `owner_since` 2026-11-01 → 40 (patokan = tanggal pindah);
    - tanpa belanja, `created_at` 2026-12-01 → 10.
  - `U2_keep_until`: hari 70, `keep_until` 2026-12-20. Hari ini 2026-12-11 → tidak tanpa belanja. Hari ini 2026-12-20 →
    tanpa belanja.
  - `U3_laporan`: tindakan `laporan` → 0 kasus, 0 notifikasi, pemegang tetap.
  - `U4_antrean_idempoten`: tindakan `antrean` → 1 kasus `terbuka`, notifikasi ke pemegang dan ke pemegang izin assign.
    Dijalankan kedua kali di hari yang sama → tetap 1 kasus dan jumlah notifikasi tidak bertambah (Review Focus 2).
  - `U5_lepas_idempoten`: tindakan `lepas` →
    - `assigned_sales_id == ""`;
    - satu baris riwayat `kind="lepas"`, `ref` = id kasus;
    - kasus `dilepas` dengan `by_id="system"`.

    Dijalankan kedua kali → tidak ada perubahan.
  - `U6_pt_lain`: PT A `antrean` dan PT B `laporan`, keduanya punya toko 70 hari → kasus hanya untuk toko PT A.
  - `U7_pengingat`: `n=7`, hari 55 → 1 notifikasi pengingat. Dijalankan ulang → tidak bertambah. Sesudah belanja baru
    (`reference_date` berubah) dan hari 55 lagi → pengingat baru boleh terbit.
  - `U8_tutup_basi`: ada kasus terbuka, lalu toko belanja 2026-12-10 → pemindaian berikut menutup kasus `batal` dengan alasan
    `Toko belanja lagi`.
  - `U9_tidak_dihitung`: toko lepas, walk-in, `inactive`, dan `merged` tidak pernah masuk daftar.
- [ ] **Step 2:** `UJI_MEM test_PLB5_tanpa_belanja.py`. Harapan: GAGAL.
- [ ] **Step 3:** Implementasi.
- [ ] **Step 4:** `UJI_MEM test_PLB5_tanpa_belanja.py test_PK14_indeks_wajib.py test_PLG2_pintu_kepemilikan.py`. Jalankan
  juga pemeriksa teks pengaturan (`verify_config_text`) dan kesehatan registry pengaturan yang dipakai Tahap 1 untuk
  `pelanggan.hp_kembar`. Harapan: LULUS.
- [ ] **Step 5: Commit** `[PLB-T5] Toko tanpa belanja: pengaturan per PT, hitungan tunggal, kasus, tugas harian 06.30`.

---

### Task 6: Keputusan kasus tanpa belanja + antrean + dialog (T2, spec §6.5)

**Files:**
- Create:
  - `backend/routers/customer_dormancy.py`;
  - `backend/services/customer_desk_queues.py` (pembangun baris antrean meja untuk Task 6, 8, 9);
  - `frontend/src/features/crm/dormancy/DormancyDecisionDialog.jsx`;
  - `frontend/src/features/crm/dormancy/DormancyBadge.jsx`.
- Modify:
  - `backend/services/customer_dormancy_cases.py` (+ `putuskan`);
  - `backend/schemas_crm.py` (`DormancyDecision`);
  - `backend/server.py`;
  - `backend/services/approval_backlog_service.py` (satu baris `QUEUES` + metadata `AGING_META`/`DETAIL_META` sebaris);
  - `backend/approval_kinds.py`;
  - `backend/services/desk_queue_access.py`;
  - `backend/services/work_desk_service.py` (satu baris `_queue`);
  - `frontend/src/features/sales_admin/deskRowActions.js`;
  - `frontend/src/features/sales_admin/SalesAdminDesk.jsx`;
  - `frontend/src/features/approvals/inboxTabs.js`;
  - `frontend/src/features/crm/Customer360Panel.jsx` (pasang `DormancyBadge`).
- Test: `backend/tests_mem/test_PLB6_keputusan_kasus.py`, `frontend/src/features/__tests__/dormancyDecision.test.js`.

**Interfaces:**
- Consumes: Task 5 (`customer_dormancy.*`, koleksi kasus), `pindah_pengelola`, `customer_reassign` di FE
  (`alasanCukup`, `ALASAN_MIN_HURUF`).
- Produces:
  - `async putuskan(case_id: str, *, aksi: str, reason: str, to_sales_id: str = "", to_entity_id: str = "", actor: dict,
    hari_ini: str | None = None) -> dict`. Aksi: `pertahankan` | `pindah_sales` | `pindah_pt` | `lepas`. Langkahnya
    berurutan:
    1. Alasan < 5 huruf → 400 `ALASAN_WAJIB`.
    2. Kasus bukan `terbuka` → 409 `KASUS_SUDAH_DIPUTUS` (`{nama}` = `decision.by_name`).
    3. Periksa ulang toko. Bila toko bukan aktif, pemegang ≠ `owner_sales_id`, atau `tanpa_belanja(...)` salah, tutup kasus
       `batal` lalu jawab 409 `KASUS_TIDAK_BERLAKU`.
    4. Klaim kasus dengan CAS `{id, status:"terbuka"}` → status akhir (`dipertahankan` | `dipindah` | `dilepas`) + `decision`.
       Bila CAS kalah → 409 `KASUS_SUDAH_DIPUTUS`.
    5. Kerjakan aksinya:
       - `pertahankan`: `customers.keep_until = hari_ini + batas` (`YYYY-MM-DD`), jejak audit `customer_dipertahankan`, dan
         notifikasi ke pemegang: `Toko {nama} dipertahankan sampai {keep_until}.`;
       - aksi lain: `pindah_pengelola(kind=aksi, ref=case_id, …)`. `lepas` memakai `to_sales_id=""`.
    6. Bila langkah 5 galat, kembalikan kasus ke `terbuka` (CAS pada `decision.at`) dan lempar ulang galatnya.
  - `GET /api/customer-dormancy-cases?status=&entity_id=&page=&page_size=` (izin `sales_force.assign`, amplop halaman).
  - `POST /api/customer-dormancy-cases/{id}/decide` dengan body `DormancyDecision{aksi, reason, to_sales_id="", to_entity_id=""}`.
    Memerlukan izin `sales_force.assign`, `ctx.can_access(case.entity_id)`, dan akses PT tujuan untuk `pindah_pt`.
  - `QUEUES`: `("customer_dormancy", "Toko tanpa belanja menunggu keputusan", "sales-admin-desk", "customer_dormancy_cases",
    {"status": "terbuka"})`. Jenis di `approval_kinds`: label `Keputusan toko tanpa belanja`, izin `sales_force.assign`.
  - Antrean meja `toko_tanpa_belanja`, dengan izin `sales_force.assign` + `customer.view`. Baris:
    - `ref_type="customer_dormancy_case"`;
    - `title` = nama toko;
    - `subtitle` = `Dipegang {sales} · {hari} hari tanpa belanja`;
    - `action` = `Putuskan`;
    - `action_kind` = `dormancy_decide`.
  - `DormancyDecisionDialog`:
    - pilihan `Pertahankan`, `Pindah sales`, `Pindah PT`, `Lepas`;
    - `Pindah sales` memuat daftar dari `/sales-users?entity_id={pt kasus}`. `Pindah PT` menampilkan pilihan PT (PT yang bisa
      diakses pengguna, selain PT asal) lalu daftar sales PT itu;
    - alasan ≥ 5 huruf dengan penghitung.
  - Teks dampak per pilihan:
    - Pertahankan: `Toko tetap dipegang {sales}. Toko muncul lagi bila sampai {keep_until} belum belanja.`
    - Pindah sales / Pindah PT: `Angka lama (komisi, capaian, piutang pesanan lama) tetap milik {sales}.`
    - Lepas: `Toko masuk antrean Pelanggan tanpa sales.`
  - `DormancyBadge` di kartu 360: `Tanpa belanja {hari} hari — menunggu keputusan` bila ada kasus terbuka.

- [ ] **Step 1: Tulis tes gagal.** `test_PLB6_keputusan_kasus.py`, hari ini 2026-12-11, batas 60:
  - `U1_pertahankan`:
    - `keep_until == "2027-02-09"` (11 Des + 60 hari);
    - kasus `dipertahankan`;
    - tidak ada baris riwayat baru;
    - pemindaian 2027-02-08 tidak membuka kasus, sedangkan pemindaian 2027-02-09 membuka kasus baru.
  - `U2_pindah_sales`: pemegang = S2, riwayat `kind="pindah_sales"`, `ref` = id kasus, kasus `dipindah`.
  - `U3_pindah_pt_sales_salah`: sales tujuan bukan daftar PT tujuan → 400 `SALES_BUKAN_DAFTAR`, kasus kembali `terbuka`,
    pemegang tetap.
  - `U4_lepas`: tanpa pemegang. Antrean meja `pelanggan_tanpa_sales` memuat toko itu.
  - `U5_dua_keputusan`: keputusan kedua → 409 `KASUS_SUDAH_DIPUTUS`.
  - `U6_kasus_basi` (Review Focus 3): toko belanja 2026-12-10 sesudah kasus dibuka → `decide` `lepas` = 409
    `KASUS_TIDAK_BERLAKU`, kasus `batal`, pemegang tetap.
  - `U7_izin`: sales tanpa `sales_force.assign` → 403. Manajer PT lain → 403.
  - `U8_antrean`: `queue_detail("customer_dormancy")` memuat 1 baris, dan
    `python scripts/guardrails/verify_approval_queues.py` lulus.

  Jest `dormancyDecision.test.js`: alasan 4 huruf menonaktifkan tombol simpan; memilih `Pindah PT` memuat daftar sales PT
  tujuan; teks dampak tampil per pilihan.
- [ ] **Step 2:** `UJI_MEM test_PLB6_keputusan_kasus.py` dan `UJI_FE dormancyDecision`. Harapan: GAGAL.
- [ ] **Step 3:** Implementasi.
- [ ] **Step 4:** `UJI_MEM test_PLB6_keputusan_kasus.py test_PLB5_tanpa_belanja.py`, `UJI_FE "dormancyDecision|SalesAdminDesk"`,
  `verify_approval_queues.py`. Harapan: LULUS.
- [ ] **Step 5: Commit** `[PLB-T6] Keputusan toko tanpa belanja (pertahankan/pindah/lepas) di meja Admin Sales + Pusat Persetujuan`.

---

### Task 7: Pindah sales/PT dari detail toko & meja Admin Sales + riwayat pemegang (T3, spec §6.6)

**Files:**
- Create: `frontend/src/features/crm/OwnerHistoryList.jsx`, `frontend/src/features/__tests__/pindahPengelola.test.js`.
- Modify:
  - `frontend/src/features/sales_admin/AssignSalesDialog.jsx` (pilihan `Pindah ke PT lain`);
  - `frontend/src/features/crm/Customer360Panel.jsx` (pakai `AssignSalesDialog`, hapus `ReassignModal`, pasang
    `OwnerHistoryList`);
  - `frontend/src/features/crm/customerReassign.js` (label jenis riwayat).

**Interfaces:**
- Consumes:
  - `POST /api/customers/{id}/reassign` (Tahap 1; body `assigned_sales_id`, `reason`, `to_entity_id`);
  - `GET /api/customers/{id}/owner-history`;
  - `GET /sales-users?entity_id=`;
  - daftar PT pengguna = sumber yang sama dengan pemilih PT di kepala aplikasi.
- Produces:
  - `AssignSalesDialog` dengan sakelar `Pindah ke PT lain`. Bila menyala, dialog menampilkan pilihan PT tujuan (selain PT
    asal), memuat ulang daftar sales PT itu, mengirim `to_entity_id`, dan menampilkan teks dampak (KP-5):
    `Pesanan baru hanya bisa dibuat di {PT tujuan}. Plafon kredit dan harga khusus mulai dari bawaan {PT tujuan} (ajukan baru). Piutang dan pesanan lama tetap tercatat di {PT asal}.`
    Teks dampak pindah sales (selalu tampil): `Angka lama (komisi, capaian, piutang pesanan lama) tetap milik {sales lama}.`
  - `OwnerHistoryList` menampilkan tabel `Periode` (`valid_from`–`valid_to` atau `sekarang`), `Sales`, `PT`, `Jenis`, `Alasan`,
    `Oleh`. Label jenis:
    - `buat` = `Dibuat`;
    - `pindah_sales` = `Pindah sales`;
    - `pindah_pt` = `Pindah PT`;
    - `lepas` = `Dilepas`;
    - `ambil` = `Diambil (permintaan pegang)`;
    - `impor` = `Impor`;
    - `lead` = `Dari prospek`;
    - `isi_awal` = `Data awal`.

- [ ] **Step 1: Tulis tes jest gagal** `pindahPengelola.test.js`:
  - sakelar PT menyala → memilih PT memuat `/sales-users?entity_id=<PT>`;
  - simpan mengirim `to_entity_id`;
  - teks dampak KP-5 tampil dengan nama PT;
  - `OwnerHistoryList` menampilkan dua baris dengan label `Data awal` dan `Pindah PT`.
- [ ] **Step 2:** `UJI_FE pindahPengelola`. Harapan: GAGAL.
- [ ] **Step 3:** Implementasi. Pastikan `Customer360Panel.jsx` tidak bertambah panjang bersih (penghapusan `ReassignModal`
  mengimbangi).
- [ ] **Step 4:** `UJI_FE "pindahPengelola|customerReassign|mejaG2AdminSalesAksi|Customer360"`. Harapan: LULUS.
- [ ] **Step 5: Commit** `[PLB-T7] Pindah sales/PT dari detail toko & meja Admin Sales + riwayat pemegang di kartu`.

---

### Task 8: Permintaan pegang toko lepas (T3, spec §5.6)

**Files:**
- Create:
  - `backend/services/customer_claims.py`, `backend/routers/customer_claims.py`;
  - `frontend/src/features/crm/claims/ClaimRequestDialog.jsx`, `frontend/src/features/crm/claims/ClaimDecisionDialog.jsx`;
  - `frontend/src/features/__tests__/permintaanPegang.test.js`.
- Modify:
  - `backend/server.py`;
  - `backend/indexes.py`:
    - `customer_claim_requests` unik sebagian `uq_claim_open` (`customer_id`, filter `{status: "diajukan"}`);
    - `customer_claim_requests` `[entity_id, status, created_at]`;
    - `customer_claim_requests` `[requested_by_id, status]`;
  - `backend/tests_mem/test_PK14_indeks_wajib.py`;
  - `backend/services/customer_picker.py` (baris lepas membawa `permintaan_pegang`);
  - `backend/services/approval_backlog_service.py` (satu baris `QUEUES`);
  - `backend/approval_kinds.py`;
  - `backend/services/desk_queue_access.py`;
  - `backend/services/customer_desk_queues.py`;
  - `backend/services/work_desk_service.py` (satu baris);
  - `frontend/src/features/crm/picker/TokoPicker.jsx` (tombol `Ajukan pegang` / `Menunggu keputusan`);
  - `frontend/src/features/sales_admin/deskRowActions.js`, `SalesAdminDesk.jsx`;
  - `frontend/src/features/approvals/inboxTabs.js`.
- Test: `backend/tests_mem/test_PLB8_permintaan_pegang.py`.

**Interfaces — Produces:**
- Koleksi `customer_claim_requests`: `{id "ccr_…", customer_id, customer_name, entity_id, requested_by_id,
  requested_by_name, reason, status: diajukan|disetujui|ditolak|dibatalkan, decided_by_id, decided_by_name, decided_at,
  decision_reason, created_at}`.
- `async ajukan(customer_id: str, reason: str, actor: dict) -> dict`:
  - alasan < 5 huruf → 400 `ALASAN_WAJIB`;
  - toko bukan aktif → galat `assert_customer_usable`;
  - toko punya pemegang → 409 `TOKO_SUDAH_DIPEGANG`;
  - aktor bukan sales sah di PT pengelola (`customer_ownership.periksa_daftar_sales`) → 400 `SALES_BUKAN_DAFTAR`;
  - sisip; bila `DuplicateKeyError` → 409 `PERMINTAAN_PEGANG_ADA` (`{nama}` = pengaju yang ada);
  - notifikasi `create_addressed(permission=("sales_force","assign"), entity_id=pt, notif_type="customer_claim_request")`,
    judul `Permintaan pegang toko: {nama toko}`, isi `{sales} ingin memegang {nama toko}. Alasan: {alasan}`.
- `async putuskan(req_id: str, *, aksi: "setujui"|"tolak", reason: str, actor: dict) -> dict`:
  1. Alasan < 5 huruf → 400 `ALASAN_WAJIB`.
  2. CAS `{id, status:"diajukan"}` → status akhir. Bila kalah → 409 `KASUS_SUDAH_DIPUTUS`.
  3. `setujui`:
     - bila toko sudah punya pemegang, ubah permintaan menjadi `dibatalkan` dengan `decision_reason` = pesan
       `TOKO_SUDAH_DIPEGANG`, lalu jawab 409 `TOKO_SUDAH_DIPEGANG` (Review Focus 4);
     - selain itu `pindah_pengelola(to_sales_id=requested_by_id, kind="ambil", reason, ref=req_id, actor)`;
     - galat pintu → kembalikan permintaan ke `diajukan` dan lempar ulang.
  4. Notifikasi ke pengaju: `Permintaan pegang {nama toko} {disetujui|ditolak}: {alasan}`.
- `async batalkan(req_id: str, actor: dict) -> dict`: hanya pengaju (selain itu 403), status `diajukan` → `dibatalkan`.
- Rute:
  - `POST /api/customers/{id}/claim-requests` (izin `customer.view`);
  - `GET /api/customer-claims?status=&mine=` (`mine=1` = milik pengaju; selain itu izin `sales_force.assign`);
  - `POST /api/customer-claims/{id}/decide` (izin `sales_force.assign` + akses PT);
  - `POST /api/customer-claims/{id}/cancel`.
- Baris pemilih `lepas` mendapat `permintaan_pegang: {id, requested_by_id, requested_by_name} | None`. Tombolnya:
  - `Ajukan pegang` bila `None`;
  - `Menunggu keputusan` (nonaktif) bila ada;
  - `Batalkan permintaan` bila milik aktor.
- `QUEUES`: `("customer_claim", "Permintaan pegang toko lepas", "sales-admin-desk", "customer_claim_requests",
  {"status": "diajukan"})`. Antrean meja: `permintaan_pegang` dengan `action_kind="claim_decide"`.

- [ ] **Step 1: Tulis tes gagal** `test_PLB8_permintaan_pegang.py`:
  - `U1_ajukan`: S1 mengajukan toko lepas L → `diajukan`, ada notifikasi untuk pemegang `sales_force.assign`.
  - `U2_satu_terbuka`: S2 mengajukan L → 409 `PERMINTAAN_PEGANG_ADA` dengan nama S1.
  - `U3_syarat`: toko berpemegang → 409 `TOKO_SUDAH_DIPEGANG`. Pengaju bukan sales PT → 400 `SALES_BUKAN_DAFTAR`. Alasan
    "ok" → 400 `ALASAN_WAJIB`.
  - `U4_setujui`:
    - pemegang = S1;
    - riwayat `kind="ambil"`, `ref` = id permintaan;
    - S1 mendapat notifikasi;
    - `cari_toko(S1)` menampilkan L sebagai `milik`.
  - `U5_sudah_dipegang` (Review Focus 4): sesudah S1 mengajukan, admin memindahkan L ke S2 lewat `reassign`. Lalu `setujui`
    → 409 `TOKO_SUDAH_DIPEGANG`, permintaan `dibatalkan`, pemegang tetap S2.
  - `U6_tolak_batal`: `tolak` tanpa alasan → 400. `cancel` oleh bukan pengaju → 403. `cancel` oleh pengaju → `dibatalkan`.
  - `U7_antrean`: `queue_detail("customer_claim")` memuat 1 baris, dan `verify_approval_queues.py` lulus.

  Jest `permintaanPegang.test.js`: baris lepas tampil `Ajukan pegang` lalu membuka dialog alasan; baris dengan permintaan tampil
  `Menunggu keputusan` nonaktif.
- [ ] **Step 2:** `UJI_MEM test_PLB8_permintaan_pegang.py`, `UJI_FE permintaanPegang`. Harapan: GAGAL.
- [ ] **Step 3:** Implementasi.
- [ ] **Step 4:** `UJI_MEM test_PLB8_permintaan_pegang.py test_PLB2_pemilih_toko.py test_PK14_indeks_wajib.py`,
  `UJI_FE "permintaanPegang|tokoPicker|SalesAdminDesk"`, `verify_approval_queues.py`. Harapan: LULUS.
- [ ] **Step 5: Commit** `[PLB-T8] Permintaan pegang toko lepas (ajukan dari pemilih, putus di meja Admin Sales)`.

---

### Task 9: Verifikasi toko — layanan, izin, endpoint, penjaga pesanan (T4, spec §6.7)

**Files:**
- Create: `backend/services/customer_verification.py`, `backend/routers/customer_verification.py`.
- Modify:
  - `backend/config_catalog_pelanggan.py` (+`pelanggan.wajib_foto_lokasi`, `pelanggan.verifikasi_sebelum_order`);
  - `backend/services/customer_identity.py`: `VERIFIKASI_STATUS = ("belum", "menunggu", "terverifikasi", "ditolak")` dan
    `def status_verifikasi(customer) -> str` (tanpa field = `belum`);
  - `backend/permissions_config.py` (aksi `verify` pada `customer` untuk peran pemegang `sales_force.assign`; hanya baris data);
  - `backend/services/customer_order_guard.py` (langkah verifikasi);
  - `backend/server.py`;
  - `backend/indexes.py` (`customers [verification.status]` sebagian);
  - `backend/tests_mem/test_PK14_indeks_wajib.py`;
  - `backend/services/approval_backlog_service.py` (satu baris `QUEUES`);
  - `backend/approval_kinds.py`;
  - `backend/services/desk_queue_access.py`, `customer_desk_queues.py`, `work_desk_service.py` (satu baris);
  - `backend/services/customer_picker.py` (`verification_status` dari `status_verifikasi`).
- Test: `backend/tests_mem/test_PLB9_verifikasi.py`.

**Interfaces — Produces:**
- `customers.verification`: `{status, photo: {id "cvp_…", path, content_type, size}, lat, lng, accuracy_m, captured_at,
  captured_by_id, captured_by_name, submitted_at, decided_by_id, decided_by_name, decided_at, note}`.
- `async kirim_bukti(customer_id, *, data: bytes, filename: str, content_type: str, lat: float | None, lng: float | None,
  accuracy_m: float | None, captured_at: str, actor: dict) -> dict`:
  1. Akses: `can_access_customer(actor, c, untuk=UBAH)`, selain itu 403.
  2. Status `terverifikasi` → 409 `SUDAH_TERVERIFIKASI`.
  3. `pelanggan.wajib_foto_lokasi` PT pengelola menyala dan `lat`/`lng` kosong → 400 `FOTO_LOKASI_WAJIB`.
  4. `storage_service.validate_upload`, lalu `build_path("customer-verification", ext)` dan `put_object`.
  5. `verification` ditulis dengan `status="menunggu"`; isian keputusan lama dikosongkan.
  6. Notifikasi `create_addressed(permission=("customer","verify"), entity_id=pt,
     notif_type="customer_verification_request")`, judul `Verifikasi toko: {nama}`.
- `async putuskan(customer_id, *, hasil: "terverifikasi"|"ditolak", note: str, actor: dict) -> dict`:
  1. `ditolak` dengan catatan < 5 huruf → 400 `ALASAN_WAJIB`.
  2. `dual_control.tolak_bila_pelaku_sama("customer_verify", customer, actor, pt, pengaju=[captured_by_id])`.
  3. CAS `verification.status == "menunggu"`. Bila kalah → 409 `VERIFIKASI_TIDAK_MENUNGGU`.
  4. Jejak audit `customer_verification_{hasil}`, lalu notifikasi ke pengambil foto.
- `async wajib_terverifikasi(customer: dict) -> bool`: walk-in → False; selain itu
  `bool(await config_resolver.nilai_pada("pelanggan.verifikasi_sebelum_order", {"entity_id": pt},
  tanggal_buku(customer["created_at"])))`. Nilai yang berlaku pada tanggal toko didaftarkan menentukan, jadi toko lama tidak
  terkunci.
- `periksa_pelanggan_pesanan`: sesudah cek pemegang, khusus bukan lanjutan. Bila `await wajib_terverifikasi(c)` dan
  `status_verifikasi(c) != "terverifikasi"` → 409 `TOKO_BELUM_TERVERIFIKASI`.
- Rute:
  - `POST /api/customers/{id}/verification` (multipart: `file`, `lat`, `lng`, `accuracy_m`, `captured_at`; izin
    `customer.update`);
  - `GET /api/customers/{id}/verification/photo` (izin `customer.view` + `can_access_customer(untuk=PENGELOLA)`, atau izin
    `customer.verify` + akses PT);
  - `POST /api/customers/{id}/verification/decide` (body `{hasil, note}`; izin `customer.verify` + akses PT).
- `QUEUES`: `("customer_verification", "Verifikasi toko menunggu keputusan", "sales-admin-desk", "customers",
  {"verification.status": "menunggu"})`. Antrean meja `verifikasi_toko` dengan izin `customer.verify` dan
  `action_kind="verify_decide"`.

- [ ] **Step 1: Tulis tes gagal** `test_PLB9_verifikasi.py`:
  - `U1_kirim`: S1 (pemegang) mengirim JPG + lat/lng →
    - `verification.status == "menunggu"`;
    - `get_object(path)` mengembalikan byte yang sama;
    - notifikasi ke pemegang `customer.verify`.
  - `U2_wajib_foto_lokasi`: pengaturan menyala dan tanpa lat → 400 `FOTO_LOKASI_WAJIB`. Pengaturan mati dan tanpa lat →
    diterima.
  - `U3_pelaku_beda`: S1 yang juga punya `customer.verify` memutus fotonya sendiri → ditolak dual control. Admin A memutus →
    `terverifikasi`.
  - `U4_tolak_alasan`: `ditolak` dengan catatan "x" → 400 `ALASAN_WAJIB`.
  - `U5_verifikasi_sebelum_order` (Review Focus 5): pengaturan menyala berlaku 2026-12-15. Lalu:
    - toko dibuat 2026-12-10, belum terverifikasi → pesanan lolos;
    - toko dibuat 2026-12-16, belum terverifikasi → 409 `TOKO_BELUM_TERVERIFIKASI`;
    - sesudah `terverifikasi` → lolos;
    - pesanan pengganti retur untuk toko 2026-12-16 yang belum terverifikasi → lolos.
  - `U6_izin`: pengguna tanpa `customer.verify` → `decide` 403.
  - `U7_foto_akses`: sales lain (bukan pemegang, tanpa `customer.verify`) → foto 403.
  - `U8_antrean`: `queue_detail("customer_verification")` memuat 1 baris, dan `verify_approval_queues.py` lulus.
- [ ] **Step 2:** `UJI_MEM test_PLB9_verifikasi.py`. Harapan: GAGAL.
- [ ] **Step 3:** Implementasi.
- [ ] **Step 4:** `UJI_MEM test_PLB9_verifikasi.py test_PLG10_pt_pengelola.py test_PLB2_pemilih_toko.py test_PK14_indeks_wajib.py`.
  Jalankan juga `verify_approval_queues.py`. Peta endpoint → izin dibangkitkan ulang sekali di Task 13. Harapan: LULUS.
- [ ] **Step 5: Commit** `[PLB-T9] Verifikasi toko: foto + lokasi, keputusan Admin Sales (izin customer.verify), pengunci pesanan opsional`.

---

### Task 10: Verifikasi toko di layar + petunjuk kembar lintas PT (T4, spec §6.7, §6.4)

**Files:**
- Create:
  - `frontend/src/features/crm/verification/VerificationCapture.jsx`;
  - `frontend/src/features/crm/verification/VerificationBadge.jsx`;
  - `frontend/src/features/crm/verification/VerificationDecisionDialog.jsx`;
  - `frontend/src/features/__tests__/verifikasiToko.test.js`.
- Modify:
  - `frontend/src/features/crm/CustomerFormModal.jsx` (mode buat: bagian `Foto depan toko & lokasi`, lalu unggah sesudah
    simpan);
  - `frontend/src/features/crm/Customer360Panel.jsx` (pasang lencana + tombol `Kirim foto toko`);
  - `frontend/src/features/crm/picker/TokoPicker.jsx` (pakai `VerificationBadge`);
  - `frontend/src/features/sales_admin/deskRowActions.js`, `SalesAdminDesk.jsx`;
  - `frontend/src/features/approvals/inboxTabs.js`;
  - `frontend/src/features/crm/CustomerDuplicateDialog.jsx` (prop `entityId`; petunjuk lintas PT).

**Interfaces:**
- Consumes: rute Task 9; `GET /api/settings/effective` untuk `pelanggan.wajib_foto_lokasi`.
- Produces:
  - `VerificationCapture`:
    - memakai `<input type="file" accept="image/*" capture="environment">` dan
      `navigator.geolocation.getCurrentPosition` (`enableHighAccuracy: true`, `timeout: 10000`);
    - menampilkan pratinjau foto dan `Lokasi: akurasi ±{n} m`;
    - bila izin lokasi ditolak: `Lokasi tidak bisa dibaca. Izinkan lokasi untuk browser di pengaturan HP, lalu coba lagi.`;
    - bila `pelanggan.wajib_foto_lokasi` menyala, tombol simpan form nonaktif sampai foto + lokasi ada, dengan petunjuk
      `Wajib: foto depan toko dan lokasi.`
  - `VerificationDecisionDialog`:
    - menampilkan foto, `Diambil {nama} · {tanggal}`, tautan `Buka peta` ke `https://www.google.com/maps?q={lat},{lng}`, dan
      akurasi;
    - tombol `Terverifikasi` dan `Tolak`. `Tolak` mewajibkan catatan ≥ 5 huruf.
  - `VerificationBadge` di kartu 360 dan pemilih: `Terverifikasi` (hijau), `Menunggu verifikasi` (kuning), `Ditolak` (merah),
    atau tanpa lencana untuk `belum`.
  - `CustomerDuplicateDialog`: untuk baris dengan `entity_id` ≠ PT form, tambahkan
    `Toko ini sudah ada di {PT}. Bila toko yang sama, minta Admin Sales memindahkan PT-nya — jangan buat catatan baru.`

- [ ] **Step 1: Tulis tes jest gagal** `verifikasiToko.test.js`:
  - pengaturan menyala → simpan nonaktif tanpa lokasi;
  - geolokasi ditolak → pesan izin lokasi tampil;
  - dialog keputusan: `Tolak` dengan catatan 3 huruf nonaktif; tautan peta memuat `q=-6.9,107.6`;
  - dialog kembar menampilkan petunjuk lintas PT hanya untuk baris PT lain.
- [ ] **Step 2:** `UJI_FE verifikasiToko`. Harapan: GAGAL.
- [ ] **Step 3:** Implementasi. `CustomerFormModal.jsx` (437 baris) harus tetap ≤ 500; bila tidak muat, pindahkan bagian foto ke
  komponen.
- [ ] **Step 4:** `UJI_FE "verifikasiToko|CustomerFormModal|CustomerDuplicate|Customer360|tokoPicker|SalesAdminDesk"`. Harapan:
  LULUS.
- [ ] **Step 5: Commit** `[PLB-T10] Verifikasi toko di layar: foto + lokasi dari HP, keputusan di meja, lencana, petunjuk kembar lintas PT`.

---

### Task 11: Laporan pergerakan pelanggan (backend) + Tanya KN diselaraskan (T5, spec §6.8)

**Files:**
- Create: `backend/services/customer_movement.py`, `backend/routers/customer_movement.py`.
- Modify:
  - `backend/server.py`;
  - `backend/indexes.py` (`customer_owner_history [valid_from]`);
  - `backend/tests_mem/test_PK14_indeks_wajib.py`;
  - `backend/services/ai_tools.py` (`inactive_customers` dan saringan `sales`);
  - `backend/services/ai_actions.py` (`customer_followup` memakai fungsi yang sama, bukan angka 60 tetap);
  - `backend/services/analytics_engine.py` (`_src_collections` per sales menurut atribusi lewat `fact_collections`);
  - `backend/data/ai/tools_kn_analitik_v1.json` dan `backend/data/ai/templates_laporan_v1.json` (kolom & saringan baru).
- Test: `backend/tests_mem/test_PLB11_pergerakan.py`.

**Interfaces:**
- Consumes:
  - `customer_dormancy.hari_tanpa_belanja`, `tanpa_belanja`, `batas_hari` (Task 5);
  - kasus terbuka (Task 5);
  - `customer_activity.aktivitas_toko`, `pelanggan_baru`, `saring_belanja`;
  - `customer_ownership` (baris riwayat);
  - total pesanan dari field yang sama dengan `reporting.top_customers`.
- Produces:
  - `async ringkasan(entity_ids, *, date_from, date_to, sales_id="", hari_ini=None) -> list[dict]`, satu baris per sales:
    `{sales_id, sales_name, dipegang, belanja_periode, tanpa_belanja, baru, pindah_masuk, pindah_keluar}`, ditambah baris
    `sales_id=""` `sales_name="Lepas"` yang hanya mengisi `dipegang` (jumlah toko tanpa pemegang). Arti kolom:
    - `dipegang` = toko aktif yang kini dipegang;
    - `belanja_periode` = toko yang punya belanja di periode;
    - `tanpa_belanja` = menurut `tanpa_belanja` per batas PT;
    - `baru` = `pelanggan_baru` (dikreditkan ke sales potret pesanan pertama, KP-3).
  - `async daftar_toko(entity_ids, *, date_from, date_to, sales_id="", status="", q="", page=1, page_size=50, hari_ini=None)
    -> dict` menghasilkan amplop halaman dengan baris:
    ```
    {customer_id, name, code, city, entity_id, entity_name, sales_id, sales_name, last_order_at, hari_tanpa_belanja, batas,
     nilai_belanja_periode, status, kasus_status}
    ```
    `status` dipilih menurut urutan prioritas:
    1. `lepas` — tanpa pemegang;
    2. `baru` — belanja pertama lintas PT di periode;
    3. `aktif` — belanja di periode;
    4. `tanpa_belanja`;
    5. `diam` — belum belanja di periode, belum lewat batas.

    Urutan bawaan: `hari_tanpa_belanja` menurun.
  - `async riwayat_pindah(entity_ids, *, date_from, date_to, sales_id="", page=1, page_size=50) -> dict` menghasilkan
    peralihan riwayat yang `valid_from` baris barunya ada di periode, dan sales atau PT-nya berbeda dari baris sebelumnya:
    `{tanggal, customer_id, name, dari_sales, ke_sales, dari_pt, ke_pt, kind, reason, by_name}`. Baris pertama toko (`buat`,
    `isi_awal`, `impor`, `lead`) tidak dihitung. Peralihan dengan sales berbeda menambah `pindah_keluar[dari]` dan
    `pindah_masuk[ke]` (lepas: hanya keluar).
  - Rute `GET /api/customer-movement/summary`, `/stores`, `/moves` dengan parameter `entity_id`, `date_from`, `date_to`,
    `sales_id`, `status`, `q`, `page`, `page_size`. Izin `customer.view`. Pengguna `own_scoped` dipaksa `sales_id` = dirinya,
    dan ringkasannya hanya barisnya sendiri.
  - Tanya KN `inactive_customers`:
    - `days` kosong = `batas_hari` PT;
    - kolom `Pelanggan`, `Kota`, `Sales`, `Belanja terakhir`, `Hari tanpa belanja`;
    - saringan `sales` (nama pemegang);
    - memakai `hari_tanpa_belanja`.

    `ai_actions.customer_followup` memakai fungsi yang sama.
  - `_src_collections` per sales membaca `fact_collections` (sudah per sales menurut atribusi). Bila koleksi itu tidak memuat
    yang dibutuhkan, laporkan NEEDS_CONTEXT.

- [ ] **Step 1: Tulis tes gagal** `test_PLB11_pergerakan.py`.

  Data (PT `ent_ksc`, batas 60, periode 2026-11-01..2026-11-30, hari ini 2026-12-11):

  | Toko | Pemegang & riwayat | Belanja | Hitungan |
  |---|---|---|---|
  | A | S1 | 2026-09-01; 2026-11-05 Rp1.000.000 | aktif |
  | B | S1, `owner_since` 2026-01-01 | terakhir 2026-09-15 | 87 hari → `tanpa_belanja` |
  | C | S2 | pertama 2026-11-20 Rp500.000 | `baru`, dikreditkan ke S2 |
  | D | S2 lalu lepas 2026-11-10 | — | `lepas` |
  | E | S1 lalu S2 2026-11-15 | terakhir 2026-10-20 oleh S1 | hari = 11 Des − 15 Nov = 26 → `diam` |

  Tes:
  - `U1_ringkasan`:
    - S1 = {dipegang 2, belanja 1, tanpa 1, baru 0, masuk 0, keluar 1};
    - S2 = {dipegang 2, belanja 1, tanpa 0, baru 1, masuk 1, keluar 1};
    - Lepas = {dipegang 1}.
  - `U2_daftar`: status A `aktif` (nilai 1.000.000), B `tanpa_belanja` (87), C `baru` (500.000), D `lepas`, E `diam`. Saringan
    `status=tanpa_belanja` → [B]. `last_order_at` B (`2026-09-15`) sama di `daftar_toko`, `cari_toko` (Task 2), kartu
    `customer_360`, dan `inactive_customers` (spec §9: "belanja terakhir" sama di semua pembaca).
  - `U3_riwayat`: dua peralihan berurutan tanggal: D 2026-11-10 (S2 → Lepas) dan E 2026-11-15 (S1 → S2).
  - `U4_cakupan_sales`: S1 hanya melihat A dan B, ringkasannya hanya S1, dan `sales_id=S2` dari S1 diabaikan.
  - `U5_tanya_kn`: `inactive_customers` tanpa `days` → [B] dengan kolom Sales `S1` dan Hari `87`. Saringan sales S2 → kosong.
  - `U6_kasus`: B dengan kasus terbuka → `kasus_status == "terbuka"`.
  - `U7_penagihan_per_sales`: penerimaan untuk pesanan yang dibuat S1 di toko yang kini dipegang S2 masuk angka penagihan S1.
- [ ] **Step 2:** `UJI_MEM test_PLB11_pergerakan.py`. Harapan: GAGAL.
- [ ] **Step 3:** Implementasi. Pembacaan toko per kelompok 1000 lewat kursor, tanpa `to_list` terbatas diam-diam.
- [ ] **Step 4:** `UJI_MEM test_PLB11_pergerakan.py test_PLG7_pembaca_belanja.py test_PLB5_tanpa_belanja.py test_PK14_indeks_wajib.py`.
  Juga uji Tanya KN yang menyentuh `inactive_customers` / `customer_followup` (cari dengan grep). Harapan: LULUS.
- [ ] **Step 5: Commit** `[PLB-T11] Laporan pergerakan pelanggan (ringkasan per sales, daftar toko, riwayat pindah) + Tanya KN diselaraskan`.

---

### Task 12: Tab "Pergerakan Pelanggan" di hub CRM + ekspor (T5, spec §6.8)

**Files:**
- Create:
  - `frontend/src/features/crm/movement/CustomerMovementView.jsx`;
  - `frontend/src/features/crm/movement/useCustomerMovement.js`;
  - `frontend/src/features/__tests__/pergerakanPelanggan.test.js`.
- Modify:
  - `frontend/src/config/hubTabs.js`: tab `{view: "customers-movement", label: "Pergerakan Pelanggan", roles: ["admin", "sales", "manager"]}`
    di hub `customers-crm`, sehingga hub berisi 4 tab;
  - `frontend/src/AppViewRouter.jsx` (satu rute);
  - `frontend/src/config/navMeta.js` (judul);
  - `frontend/src/config/roles.js`;
  - `backend/access_modules.py` (nav modul `customer` + `customers-movement`).

**Interfaces:**
- Consumes: rute Task 11.
- Produces:
  - Saringan:
    - PT (cakupan pengguna);
    - Sales, disembunyikan untuk pengguna `own_scoped`;
    - Periode, bawaan bulan berjalan;
    - Status (`Semua`, `Baru`, `Aktif belanja`, `Tanpa belanja`, `Diam`, `Lepas`).
  - Tabel ringkasan, dengan kolom `Sales`, `Toko dipegang`, `Belanja di periode`, `Tanpa belanja`, `Baru`, `Pindah masuk`,
    `Pindah keluar`.
  - Daftar toko (`usePagedList` + `PaginationBar` + `exportConfig`):
    - kolom CSV `Nama toko / brand`, `Kode`, `Kota`, `Sales`, `PT`, `Belanja terakhir`, `Hari tanpa belanja`,
      `Nilai belanja periode`, `Status`, `Kasus`;
    - nama berkas `pergerakan-pelanggan-{periode}.csv`.
  - Daftar riwayat pindah (`PaginationBar` + `exportConfig`):
    - kolom `Tanggal`, `Nama toko / brand`, `Dari sales`, `Ke sales`, `Dari PT`, `Ke PT`, `Jenis`, `Alasan`, `Oleh`;
    - nama berkas `riwayat-pindah-toko-{periode}.csv`.

- [ ] **Step 1: Tulis tes jest gagal** `pergerakanPelanggan.test.js`:
  - ringkasan tampil dengan angka dari API tiruan;
  - pengguna sales tidak melihat saringan Sales;
  - kolom ekspor memuat `Nama toko / brand` dan `Hari tanpa belanja`.
- [ ] **Step 2:** `UJI_FE pergerakanPelanggan`. Harapan: GAGAL.
- [ ] **Step 3:** Implementasi.
- [ ] **Step 4:** `UJI_FE pergerakanPelanggan`, `python scripts/guardrails/verify_page_tabs.py`,
  `python scripts/guardrails/verify_list_export.py`. Harapan: LULUS, 0 pelanggaran baru.
- [ ] **Step 5: Commit** `[PLB-T12] Tab Pergerakan Pelanggan di hub CRM (ringkasan per sales, daftar toko, riwayat pindah, CSV)`.

---

### Task 13: Dokumen, uji penuh sekali, gate, laporan hasil

**Files:**
- `ENTITY_REGISTRY.md`:
  - `customer_dormancy_cases`, `customer_claim_requests`;
  - `customers.verification`, `keep_until` (kini dibaca);
  - kode galat baru.
- `docs/KN_17_SALES_FORCE_CRM.md`: pemilih toko, tanpa belanja, pindah, permintaan pegang, verifikasi, pergerakan.
- `docs/KN_13`: izin `customer.verify`.
- `docs/KN_32`: glosarium.
- `CODEBASE_MAP.md`: dibangkitkan ulang (`PYTHONUTF8=1 python scripts/gen_codebase_map.py`, LF).
- `memory/PRD.md`, `SESSION_HANDOFF.md`, `memory/SESSION_HANDOFF.md`.
- Baru: `docs/superpowers/plans/2026-12-13-pelanggan-toko-tahap2-hasil.md`.

- [ ] **Step 1:** Perbarui dokumen. Laporan hasil memuat:
  - commit per tugas;
  - angka uji;
  - hasil gate;
  - "Langkah pemilik": semua pengaturan baru bawaannya mati / `Hanya laporan`; cara menyalakan tiap pengaturan dan dampaknya;
    peringatan bahwa `pelanggan.verifikasi_sebelum_order` hanya mengunci toko yang didaftarkan sesudah tanggal berlaku;
  - daftar yang ditunda.
- [ ] **Step 1b:** Bangkitkan ulang peta endpoint → izin (endpoint baru Task 2, 6, 8, 9, 11):
  `python scripts/audit_sales_roles_ux.py --ekspor-peta frontend/src/features/__tests__/data/petaEndpointIzin.json`. Lalu
  `UJI_MEM test_G3A_T6_panel_403.py test_G2C2_T5_sapuan_alat.py`. Kedua tes peta sudah merah sebelum Tahap 1 karena peta basi;
  sesudah dibangkitkan harapannya lulus. Bila masih gagal karena hal lain, catat di laporan.
- [ ] **Step 2:** `tests_mem` penuh **sekali**. Bandingkan dengan 30 kegagalan lama di hasil Tahap 1 §12, termasuk
  `test_G4C_T8_U8` yang tergantung jam. Harapan: 0 kegagalan baru.
- [ ] **Step 3:** Jest terkait sekali: `UJI_FE "crm|sales/mobile|pos|sales_admin|approvals|__tests__"`. Jangan bersamaan
  dengan langkah lain.
- [ ] **Step 4:** Gate `bash scripts/gate.sh --quick` **sekali** di kontainer backend (`-w /app`). Nilai dengan
  `python3 scripts/blueprint/bandingkan_pelanggaran_gate.py docs/blueprint/garis-dasar-gate/2026-11-15_gate_ci.log <log>`.
  Harapan: tidak ada pelanggaran baru. Gate yang gagal karena ENOMEM dijalankan ulang satu-satu.
- [ ] **Step 5:** `python scripts/verify_data_integrity.py --only INV-PLG,INV-BAL,INV-APPR` dan `python scripts/verify_contract.py`.
  Harapan: PASS, dan koleksi baru dikenal.
- [ ] **Step 6:** Lingkungan A terarah: berkas `backend/tests` yang membuat pesanan, dibandingkan dengan hasil Tahap 1 §6/§10.
  Harapan: tidak ada kegagalan baru dari `NAMA_TOKO_BELUM_SAH`, atau dari `TOKO_BELUM_TERVERIFIKASI` (pengaturan mati).
- [ ] **Step 7: Commit** `[PLB-T13] Dokumen + hasil Tahap 2 pelanggan/toko`.
