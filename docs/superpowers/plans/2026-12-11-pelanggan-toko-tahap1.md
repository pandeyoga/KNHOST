# Pelanggan = toko jelas — Tahap 1 (fondasi skema) — Rencana Kerja

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.
> Satu tugas = satu commit `[PLG-T<n>] …` (bahasa Indonesia, diakhiri baris atribusi).

**Goal:** Satu catatan per toko dengan identitas yang bisa dicek, satu pintu tulis dan satu pintu kepemilikan bertanggal,
satu definisi "belanja", angka per sales memakai potret pesanan, dan PT pengelola yang konsisten. Fitur klien (Tahap 2)
dibangun di atas fondasi ini.

**Architecture:** Modul baru yang kecil dan berbatas jelas:
- `customer_identity` — aturan murni nama, kunci, status, alamat utama, kontak.
- `customer_write_service` — buat/ubah dan cek kembar.
- `customer_ownership` — pindah pengelola dan riwayat pemilik.
- `customer_activity` — definisi belanja dan turunan aktivitas.
- `atribusi_sales` — porsi dan pemilik pada tanggal.
- `customer_order_guard` — penjaga pesanan.

Router dan layanan lama memanggil modul itu. Berkas yang sudah melewati batas ukuran hanya mendapat baris pemasangan.

**Tech Stack:** FastAPI + Motor (MongoDB), pytest `backend/tests_mem` (mongomock) + `backend/tests` (HTTP ke dev, MongoDB
asli), React 19 + Jest (craco).

**Spec:** `docs/superpowers/specs/2026-12-11-pelanggan-toko-design.md` (disetujui pemilik 11 Des 2026). Bacaan pendukung:
- audit `docs/audit/skema-pelanggan-2026-12-11/` — A = kolom, B = rujukan, C/D = profil data;
- standar `docs/blueprint/02_STANDAR.md`;
- area uang `docs/finance/AUDIT_KEUANGAN_2026-11-13.md`: wajib dibaca sebelum Task 9, 10, 12. Fokus pada RP-01, RP-03,
  RP-05, peta sumber-kebenaran §2.2.

Tahap 2 (T1–T5, fitur klien) direncanakan di berkas terpisah sesudah Tahap 1 selesai, karena antarmukanya bergantung pada
kode Tahap 1 yang sudah jadi.

## Global Constraints

- Keputusan pemilik KP-1…KP-6 (spec §2) mengikat:
  - angka lama tetap milik sales pada waktu itu;
  - "pelanggan baru" = belanja pertama;
  - toko hanya belanja di PT pengelolanya;
  - piutang pesanan lama tetap di angka sales pembuat pesanan (potret `sales_attribution`).
- Anti-sasaran (spec §3) adalah kriteria gagal:
  - pindah toko tidak boleh mengubah angka bulan lalu;
  - tidak boleh ada data kembar per PT;
  - sales tidak bisa mengambil toko sales lain;
  - aturan baru tidak menolak pesanan yang sedang berjalan;
  - data lama yang belum dirapikan tidak boleh mengunci operasional.
- Definisi belanja (spec §5.4), persis: status ∉ {`cancelled`, `draft`, `expired`, `rejected`} (= `customer_service.DEAD_STATUSES`),
  `order_type != "sample"`, `replacement_for_return` kosong, pelanggan bukan `shared_walk_in`. Tanggal = `book_date.tanggal_buku(created_at)`.
- Teks pesan persis (kode → pesan); `{…}` diisi:
  - `NAMA_TOKO_KOSONG` (400): `Isi nama toko / brand (minimal 2 huruf).`
  - `NAMA_SAMA_PIC` (400): `Nama toko tidak boleh sama dengan nama PIC — isi nama toko/brand, misalnya Toko Michi, PIC Christine.`
  - `KEMUNGKINAN_KEMBAR` (409): `Mungkin toko ini sudah terdaftar. Periksa daftar di bawah; bila memang toko berbeda, tulis alasannya lalu simpan lagi.`
  - `KEMBAR_DITOLAK` (409): `HP atau NPWP ini sudah dipakai pelanggan lain, dan pengaturan menolak pelanggan kembar.`
  - `PELANGGAN_DIGABUNG` (409): `Pelanggan ini sudah digabung ke {nama} ({kode}). Pakai pelanggan itu.`
  - `PELANGGAN_NONAKTIF` (409): `Pelanggan {nama} nonaktif. Aktifkan dulu di CRM & Pelanggan.`
  - `BUKAN_PT_PENGELOLA` (409): `Toko {nama} dikelola {pt}. Pesanan hanya bisa dibuat di PT pengelolanya.`
  - `TOKO_SALES_LAIN` (403): `Toko {nama} dipegang {sales}. Pesanan hanya bisa dibuat oleh sales pemegangnya.`
  - `LEWAT_PINDAH_SALES` (400): `Ubah PT atau sales lewat tombol Pindah Sales.`
  - `LEWAT_ALAMAT` (400): `Ubah alamat lewat daftar alamat pelanggan.`
  - `ALASAN_WAJIB` (400): `Tulis alasan pindah (minimal 5 huruf).`
  - `SALES_BUKAN_DAFTAR` (400): `{nama} bukan sales aktif di {pt}.`
  - `PEMBUAT_PEMEGANG` (400): `Sales pembuat menjadi pemegang toko; pemegang lain diatur lewat Pindah Sales.`
  - `ALAMAT_DIPAKAI` (409): `Alamat ini dipakai pesanan, jadi tidak bisa dihapus.`
  - `ALAMAT_UTAMA` (409): `Jadikan alamat lain sebagai alamat utama dulu.`
- Bentuk galat: `HTTPException(status_code=…, detail={"code": KODE, "message": pesan, …data})`. Pola ini sudah dipakai di
  `routers/export_center.py:160`. Layar membaca dengan `apiErrorText` (`frontend/src/utils/apiError.js:130`).
- Status pelanggan: `active | inactive | merged`. Nilai lama `blocked` diperlakukan seperti `active` (migrasi kredit yang
  ada mengubahnya). Segmen tertutup: `Retail, Wholesale, Distributor, VIP, Umum`.
- Jenis riwayat pemilik: `buat, pindah_sales, pindah_pt, lepas, ambil, impor, lead, isi_awal, pertahankan`.
- Pengaturan baru: kunci, izin, lingkup, dan bertanggal ditulis eksplisit (02_STANDAR §2.1). Bawaan = perilaku yang paling
  tidak membatasi. Label ≤ 45 huruf dan lulus `verify_config_text`.
- Ukuran berkas: Python panduan 800 baris, React 500. Berkas yang sudah di atas panduan hanya boleh mendapat baris
  pemasangan; logikanya ditaruh di berkas baru. Termasuk:
  - `routers/sales_orders.py`, `scripts/verify_data_integrity.py`, `services/scheduler_service.py`,
    `services/approval_backlog_service.py`;
  - berkas lain yang ternyata > 800 baris (cek dengan `wc -l` sebelum mengedit).
- Line ending LF. Berkas sumber diedit dengan Edit/Write atau skrip `.py`, tidak dengan `Set-Content` PowerShell.
- Commit hanya berkas sendiri lewat `git commit -- <path…>`; jangan `git add -A`, jangan `git stash`. Berkas yang bukan
  milik rencana ini:
  - `backend/scripts/latih_keuangan/f_sdm.py`, `backend/scripts/seed_demo_transaksi_kn.py`;
  - `docs/reviews/**`, `docs/pelatihan/**` (salah satunya berisi sandi).
- Data nyata dan produksi = titik henti. Skrip Task 13 hanya dijalankan pemilik (H3); deploy hanya atas izin per tindakan.
- Jangan menjalankan `verify_state_machine`, `verify_concurrency`, `dev_restore_demo.sh`, atau `seed_realistic` pada DB dev.
- Uji hemat (`docs/blueprint/03_LINGKUNGAN_UJI.md` §6): uji terarah per tugas; `tests_mem` penuh, jest terkait, dan gate
  `--quick` masing-masing sekali di Task 14.

### Cara menjalankan uji

```bash
# tests_mem — kontainer uji sementara (jangan bind-mount kode Windows; lihat memory docker-bindmount-slow-tests)
docker create --name kn-plg-uji --memory 3g --entrypoint sleep kn-dev-backend infinity && docker start kn-plg-uji
tar -cf - --exclude=node_modules --exclude=.git backend | docker cp - kn-plg-uji:/app     # tiap kali sebelum menguji
docker exec kn-plg-uji pip install -q -r /app/backend/tests_mem/requirements.txt          # sekali, sesudah salin pertama
docker exec -w /app kn-plg-uji python -m pytest backend/tests_mem/<berkas> -n 0 -q          # = "UJI_MEM <berkas>"
# backend/tests (lingkungan A) — restart dulu, karena --reload tidak menangkap perubahan dari Windows
docker compose -f docker-compose.dev.yml restart backend
docker compose -f docker-compose.dev.yml exec backend python -m pytest tests/<berkas> -n 0 -q   # = "UJI_A <berkas>"
# jest
docker compose -f docker-compose.dev.yml exec frontend yarn test --watchAll=false <pola>        # = "UJI_FE <pola>"
```

Nama tes: `test_PLG<n>_U<k>_<ringkas>`. Angka harapan ditulis sebagai hitungan tangan di komentar tes (02_STANDAR §6).
Pembantu fixture bersama ada di `backend/tests_mem/pembantu_plg.py` (dibuat Task 2):
- `pelanggan(db, **kw) -> dict`;
- `pesanan(db, cus, **kw) -> dict`;
- `riwayat(db, cid) -> list`.

## Review Focus

1. **Akun sales seed (peran `sales`, PT `ent_ksc`) membuat toko lewat form.** Pemeriksaan daftar sales PT
   (`sales_roster`) tidak boleh mengunci sales keluar. Harapan: 200, pemegang = sales itu, satu baris riwayat `buat`.
   Bila akun seed tidak termasuk `sales_roster`, laporkan NEEDS_CONTEXT; jangan melonggarkan aturan diam-diam. Diuji di
   Task 4 (`test_PLG4_U1`).
2. **Pesanan pengganti retur untuk toko yang sudah pindah PT/sales.** Harapan: pengganti tetap terbit di PT pesanan asal
   (pengecualian penjaga), dan atribusinya tetap mengikuti pesanan asal. Diuji di Task 10 (`test_PLG10_U5`).
3. **Sales lama sesudah toko dipindah ke sales lain.** Harapan:
   - sales lama tetap melihat dan menagih pesanan lamanya di daftar tagih (O1-6);
   - piutang pesanan itu tetap di angka Capaian dan KPI sales lama;
   - sales baru tidak mewarisi angka lama.

   Diuji di Task 9 (`test_PLG9_U3`).
4. **Menyunting pelanggan lama yang datanya belum rapi**, misalnya HP `08…`, tanpa `name_key`, tanpa riwayat, `type`
   terisi, dan hanya `tags` yang diubah. Harapan: 200 tanpa memaksa perapian, karena aturan hanya diperiksa pada field
   yang berubah. Diuji di Task 4 (`test_PLG4_U6`).
5. **Gabung pelanggan yang gagal di tengah** (galat dipaksa sesudah separuh koleksi dipindah). Harapan:
   - `merge_lock` dilepas;
   - sumber belum `merged`;
   - gabung diulang sampai tuntas;
   - jumlah pratinjau = jumlah yang dipindah.

   Diuji di Task 12 (`test_PLG12_U6`).

---

### Task 0: Persiapan — commit spec, rencana, kontainer uji

**Files:** `docs/superpowers/specs/2026-12-11-pelanggan-toko-design.md` (status disetujui), rencana ini.

- [ ] **Step 1:** Jalankan `git status`. Pastikan berkas di luar daftar milik rencana ini tidak ikut ter-commit.
- [ ] **Step 2:** Buat kontainer uji `kn-plg-uji` (lihat "Cara menjalankan uji"). Salin backend, pasang requirements, lalu
  jalankan `UJI_MEM test_KP1_kartu_pelanggan.py`. Harapan: lulus (garis dasar).
- [ ] **Step 3:** Catat garis dasar jumlah baris berkas yang akan disentuh (`wc -l`) di ledger.
- [ ] **Step 4: Commit**

```bash
git commit -m "[PLG-T0] Rancangan pelanggan/toko disetujui pemilik + rencana Tahap 1" -- docs/superpowers/specs/2026-12-11-pelanggan-toko-design.md docs/superpowers/plans/2026-12-11-pelanggan-toko-tahap1.md
```

---

### Task 1: Aturan identitas & status pelanggan (modul murni)

**Files:**
- Create: `backend/services/customer_identity.py`
- Test: `backend/tests_mem/test_PLG1_identitas.py`

**Interfaces — Produces:**
- `CUSTOMER_STATUSES = ("active", "inactive", "merged")`
- `SEGMENTS = ("Retail", "Wholesale", "Distributor", "VIP", "Umum")`
- `OWNER_KINDS = ("buat", "pindah_sales", "pindah_pt", "lepas", "ambil", "impor", "lead", "isi_awal", "pertahankan")`
- `kunci_nama(nama: str) -> str`: huruf kecil, tanpa tanda baca, spasi tunggal, dan kata {toko, pt, cv, ud, bapak, ibu,
  bu, pak} dibuang. Dipakai untuk `name_key` dan perbandingan dengan PIC.
- `periksa_nama_toko(name: str, pic_name: str) -> str`: mengembalikan `nama_usaha(name)`. Melempar
  `HTTPException(400, NAMA_TOKO_KOSONG)` bila kurang dari 2 huruf/angka atau `kunci_nama` kosong. Melempar
  `HTTPException(400, NAMA_SAMA_PIC)` bila `kunci_nama(name) == kunci_nama(pic_name)` dan PIC tidak kosong.
- `npwp_digits(npwp: str) -> str`: hanya angka.
- `phone_baku(raw: str) -> str`: `text_normalize.phone_id`; `""` tetap `""`.
- `email_baku(raw: str) -> str`: `strip().lower()`.
- `async assert_customer_usable(customer: dict) -> None` (async karena membaca pelanggan tujuan gabung):
  - `merged` → 409 `PELANGGAN_DIGABUNG`, dengan nama dan kode tujuan dari `merged_into`.
  - `inactive` → 409 `PELANGGAN_NONAKTIF`.
  - `active` dan `blocked` → lolos.
- `alamat_utama(customer: dict) -> dict | None`: alamat ber-`is_primary`. Bila tidak ada, alamat pertama; bila kosong,
  `None`.
- `kontak_penerima(customer: dict) -> dict`: `{"name", "phone"}`. Urutan: `pic_name`/`phone`, lalu kontak `is_primary`,
  lalu kontak pertama.

- [ ] **Step 1: Tulis tes gagal** `test_PLG1_identitas.py` (pytest biasa, tanpa fixture aplikasi):

```python
def test_PLG1_U1_kunci_nama():
    assert kunci_nama("TOKO  Michi!") == "michi"
    assert kunci_nama("PT. Abadi Jaya") == "abadi jaya"
    assert kunci_nama("Ibu Christine") == "christine"

def test_PLG1_U2_nama_toko_ditolak():
    for name, pic in [("", "Christine"), ("A", "Christine"), ("Toko", "Christine"),
                      ("Christine", "christine"), ("Ibu Christine", "Christine")]:
        with pytest.raises(HTTPException) as e:
            periksa_nama_toko(name, pic)
        assert e.value.detail["code"] in ("NAMA_TOKO_KOSONG", "NAMA_SAMA_PIC")

def test_PLG1_U3_nama_toko_sah():
    assert periksa_nama_toko("toko michi", "Christine") == nama_usaha("toko michi")

def test_PLG1_U4_kunci_turunan():
    assert npwp_digits("01.234.567.8-901.000") == "012345678901000"
    assert phone_baku("0812-3456-789") == "628123456789" and phone_baku("") == ""
    assert email_baku(" Ani@Toko.ID ") == "ani@toko.id"

def test_PLG1_U5_alamat_utama_dan_kontak():
    c = {"pic_name": "", "phone": "", "addresses": [{"id": "a1"}, {"id": "a2", "is_primary": True}],
         "contacts": [{"name": "X", "phone": "62811"}, {"name": "Y", "phone": "62822", "is_primary": True}]}
    assert alamat_utama(c)["id"] == "a2" and alamat_utama({"addresses": []}) is None
    assert kontak_penerima(c) == {"name": "Y", "phone": "62822"}
    assert kontak_penerima({**c, "pic_name": "Ani", "phone": "62833"}) == {"name": "Ani", "phone": "62833"}
```

  Tambahkan tes async `test_PLG1_U6_status` (`pytestmark` anyio, fixture `db`):
  - `merged` → 409 `PELANGGAN_DIGABUNG`, pesan memuat nama tujuan;
  - `inactive` → 409 `PELANGGAN_NONAKTIF`;
  - `active` dan `blocked` → tanpa galat.

- [ ] **Step 2:** Jalankan `UJI_MEM test_PLG1_identitas.py`. Harapan: GAGAL (modul belum ada).
- [ ] **Step 3:** Tulis `customer_identity.py`. `nama_usaha` diimpor dari `services/text_normalize.py:40`.
- [ ] **Step 4:** Jalankan `UJI_MEM test_PLG1_identitas.py`. Harapan: LULUS.
- [ ] **Step 5: Commit** `[PLG-T1] Aturan identitas & status pelanggan (nama toko ≠ PIC, kunci baku, alamat utama)`.

---

### Task 2: Pintu kepemilikan tunggal + riwayat pemilik bertanggal

**Files:**
- Create: `backend/services/customer_ownership.py`
- Create: `backend/tests_mem/pembantu_plg.py`
- Modify:
  - `backend/routers/crm.py:99-137` (reassign memakai pintu);
  - `backend/schemas_crm.py:30` (`CustomerReassign` + `to_entity_id: str = ""`, alasan wajib);
  - `backend/indexes.py` (`INDEX_SPECS`, `ID_INDEX_COLLECTIONS`, `REQUIRED_UNIQUE_INDEXES`);
  - `scripts/verify_contract.py:38` (`CANONICAL_COLLECTIONS` + `customer_owner_history`);
  - `frontend/src/features/crm/customerReassign.js`, `frontend/src/features/sales_admin/AssignSalesDialog.jsx`,
    `frontend/src/features/crm/Customer360Panel.jsx` (alasan wajib di layar).
- Test:
  - `backend/tests_mem/test_PLG2_pintu_kepemilikan.py`;
  - `backend/tests/test_bp_PLG2_riwayat_unik.py` (lingkungan A).

**Interfaces — Consumes:** Task 1 (`assert_customer_usable`, `OWNER_KINDS`);
`incentive_targets.sales_roster(entity_id)` (`services/incentive_targets.py:73`);
`customer_service.normalize_sales_team` (`:45`);
`customer_deposit_service.ganti_pemilik(existing, entity_baru, oleh)` (`:221`);
`customer_balance_service.refresh_safe`;
`notification_service.create_notification`;
`dependencies.audit`.

**Interfaces — Produces:**
- Koleksi `customer_owner_history`: `{id "coh_…", customer_id, entity_id, sales_id, sales_name, valid_from (ISO UTC),
  valid_to (ISO|None), terbuka: bool, kind, reason, by_id, by_name, ref, created_at}`. Indeks unik wajib
  `uq_owner_history_open` = `customer_id`, parsial `{terbuka: True}`.
- `async buka_riwayat(customer: dict, *, kind: str, actor: dict, reason: str = "", ref: str = "") -> dict`: dipakai jalur
  buat. Baris terbuka dengan `valid_from = customer["created_at"]`, lalu `owner_since` ditulis bila kosong.
- `async pindah_pengelola(customer_id: str, *, to_sales_id: str, to_entity_id: str = "", reason: str, kind: str, actor:
  dict, ref: str = "") -> dict`, mengembalikan `{"customer", "riwayat"}`. Aturan bisnis di dalam pintu:
  - alasan ≥ 5 huruf → `ALASAN_WAJIB`;
  - status `active` (lewat `assert_customer_usable`);
  - `to_sales_id` aktif di `sales_roster(PT tujuan)`, atau `""` hanya untuk `kind="lepas"` → `SALES_BUKAN_DAFTAR`;
  - `kind` ∈ `OWNER_KINDS`.

  Efek berurutan:
  1. Satu `find_one_and_update` CAS pada `{id, assigned_sales_id: lama, entity_id: lama, **saring_titipan}`, yang menulis
     `assigned_sales_id`, `assigned_sales_name`, `sales_team`, `owner_since = now`, `entity_id`, `updated_at`, dan
     `$unset sales_pic`. Ops titipan dari `ganti_pemilik` ikut bila PT berubah. Hasil `None` → 409 `PESAN_GANTI_BERSAING`.
  2. Tutup baris terbuka (`terbuka=False`, `valid_to=now`).
  3. Sisipkan baris baru.
  4. `refresh_safe` bila PT berubah.
  5. Jejak `customer_owner_changed` (before/after).
  6. Notifikasi ke sales lama dan baru: `recipient_role=""`, `recipient_user=<id>`, `dedupe=False`,
     `notif_type="customer_owner_changed"`.

  Tim sesudah pindah: PIC = pemegang baru dengan porsi PIC lama. Anggota pendamping tetap bila aktif di daftar sales PT
  tujuan dan ≠ pemegang baru; porsi anggota yang gugur masuk ke PIC. `lepas` → `sales_team=[]`.
- `async pemilik_pada(customer_id: str, tanggal: str) -> dict | None`, dengan `tanggal` = `YYYY-MM-DD` WIB. Baris yang
  memenuhi `tanggal_buku(valid_from) <= tanggal` dan (`valid_to` None atau `tanggal_buku(valid_to) > tanggal`). Bila ada
  dua, pilih `valid_from` terbaru. Bila pelanggan belum punya baris riwayat sama sekali, kembalikan pemilik kini dengan
  `kind="kini"` (cadangan sampai skrip Task 13 dijalankan).
- `async pemilik_pada_banyak(pasangan: Iterable[tuple[str, str]]) -> dict[tuple[str, str], str]`: (customer_id,
  tanggal) → sales_id. Paling banyak satu kueri riwayat per 1.000 pelanggan.
- `async riwayat_pemilik(customer_id: str) -> list[dict]`: urut `valid_from`.
- Rute `GET /api/customers/{customer_id}/owner-history` (izin `customer.view` + `can_access_customer`).
- Rute `POST /api/customers/{customer_id}/reassign`, body `{assigned_sales_id, reason, to_entity_id}`:
  - izin `sales_force.assign`;
  - `entity_ctx(request).can_access` untuk PT asal dan PT tujuan;
  - `kind = "pindah_pt"` bila PT berubah, selain itu `"pindah_sales"`;
  - `""` + alasan → `lepas`.

- [ ] **Step 1: Tulis `pembantu_plg.py`.**
  - `pelanggan(db, *, nama="Toko Uji", ent="ent_ksc", sales_id="", team=None, created_at=None, **kw)`: sisip langsung,
    status `active`, alamat utama satu.
  - `pesanan(db, cus, *, status="confirmed", ent=None, total=100_000, created_at=None, attribution=None,
    order_type="regular", **kw)`.
  - `riwayat(db, cid)`.
- [ ] **Step 2: Tulis tes gagal** `test_PLG2_pintu_kepemilikan.py` (fixture `klien`, `db`, `akun`, `kepala_admin`). Hitungan
  tangan ditulis di komentar.
  - `U1_pindah_sales_menulis_riwayat`: toko milik S1 (dibuat 2026-10-01), pindah ke S2 pada "hari ini".
    - 2 baris; baris lama `terbuka=False`, `valid_to` terisi;
    - `customers.assigned_sales_id == S2`, PIC tim = S2, `owner_since` terisi, `sales_pic` hilang;
    - `pemilik_pada(cid, "2026-10-15")["sales_id"] == S1`, `pemilik_pada(cid, hari_ini)["sales_id"] == S2`.
  - `U2_alasan_wajib`: alasan `"ok"` → 400 `ALASAN_WAJIB`; tidak ada baris riwayat baru.
  - `U3_sales_bukan_daftar_pt`: tujuan sales PT lain → 400 `SALES_BUKAN_DAFTAR`.
  - `U4_pelanggan_digabung_ditolak`: status `merged` → 409 `PELANGGAN_DIGABUNG`.
  - `U5_pindah_pt_titipan_ikut`: toko di `ent_ksc` bertitipan 50.000 dipindah ke `ent_kanda` + sales Kanda.
    - `entity_id == ent_kanda`; baris riwayat `kind="pindah_pt"`, `entity_id=ent_kanda`;
    - titipan lama tercatat di buku PT lama (`titipan_per_pt.ent_ksc == 50000`, perilaku `ganti_pemilik`).
  - `U6_izin_dan_pt`: peran tanpa `sales_force.assign` → 403. Pemegang izin yang tidak punya akses PT tujuan → 403.
  - `U7_pemilik_pada_tanpa_riwayat`: toko lama tanpa baris riwayat → `kind == "kini"`, `sales_id` = pemilik kini.
  - `U8_notifikasi`: S1 dan S2 masing-masing menerima satu notifikasi `customer_owner_changed`.
  - `U9_lepas`: `assigned_sales_id=""` + alasan → `kind="lepas"`, `sales_team == []`.
- [ ] **Step 3:** Jalankan `UJI_MEM test_PLG2_pintu_kepemilikan.py`. Harapan: GAGAL.
- [ ] **Step 4:** Tulis `customer_ownership.py`, lalu ganti isi `reassign_customer` (`routers/crm.py:99-137`) menjadi
  pemanggil pintu: periksa izin dan PT, lalu panggil `pindah_pengelola`. Daftarkan indeks berikut:
  - `INDEX_SPECS`: `customer_owner_history` `[customer_id, valid_from]` dan `[sales_id, terbuka]`;
  - `ID_INDEX_COLLECTIONS`: `customer_owner_history`;
  - `REQUIRED_UNIQUE_INDEXES`: entri `uq_owner_history_open`, berbentuk `{"collection", "name", "label", "keys",
    "partial", "finder"}` (pola `indexes.py:1002`).
- [ ] **Step 5: Layar.**
  - `customerReassign.js`, `AssignSalesDialog.jsx`, `Customer360Panel.jsx`: alasan wajib ≥ 5 huruf. Tombol simpan mati
    dengan petunjuk `Tulis alasan pindah (minimal 5 huruf).`
  - Tambah tes jest kecil di `frontend/src/features/crm/__tests__/customerReassign.test.js`.
- [ ] **Step 6: Tulis tes lingkungan A** `test_bp_PLG2_riwayat_unik.py`. Dua `POST …/reassign` bersamaan (thread) untuk
  toko yang sama ke dua sales berbeda. Harapan:
  - satu 200 dan satu 409;
  - tepat satu baris `terbuka=True`;
  - `customers.assigned_sales_id` = sales di baris terbuka.
- [ ] **Step 7:** Jalankan `UJI_MEM test_PLG2_pintu_kepemilikan.py`, `UJI_A test_bp_PLG2_riwayat_unik.py`, dan
  `UJI_FE customerReassign`. Harapan: semua LULUS.
- [ ] **Step 8: Commit** `[PLG-T2] Pintu kepemilikan tunggal + riwayat pemilik bertanggal (customer_owner_history)`.

---

### Task 3: Alamat per alamat (tepat satu utama) + kontak penerima satu fungsi

**Files:**
- Create: `backend/routers/customer_addresses.py`. Didaftarkan di `backend/server.py` di samping `customers`.
- Modify:
  - `backend/routers/customers.py:325-339` (hapus handler tambah-alamat lama; rute pindah ke router baru);
  - `backend/schemas.py:70` (`CustomerAddressPatch`, extra forbid);
  - `backend/routers/sales_orders.py:166-169` dan `backend/routers/sales_orders_extra.py:127`: alamat bawaan =
    `alamat_utama(customer)`, dan alamat kosong → 409 `{"code": "ALAMAT_KOSONG", "message": "Lengkapi alamat pelanggan
    dulu."}`. Di `sales_orders.py` hanya baris panggilan;
  - `backend/services/tax_config_service.py:258-262` (alamat utama lewat `alamat_utama`);
  - `backend/services/logistics_service.py:110-121`, `backend/services/delivery_service.py:166-178`,
    `backend/services/lot_trace_service.py:185-191` (`kontak_penerima`; buang baca `whatsapp` dan `contact_person`);
  - `frontend/src/features/crm/CustomerFormModal.jsx:162-185` (alamat utama lewat endpoint alamat, bukan `addresses`
    di PATCH);
  - `frontend/src/features/crm/Customer360Panel.jsx:287-291` (PIC dulu).
- Test: `backend/tests_mem/test_PLG3_alamat.py`.

**Interfaces — Produces:**
- `POST /api/customers/{customer_id}/addresses` (`CustomerAddress`): `is_primary=True` melepas utama lama.
- `PATCH /api/customers/{customer_id}/addresses/{address_id}` (`CustomerAddressPatch`: label, recipient_name, phone, city,
  address, `LOCATION_KEYS`).
- `POST /api/customers/{customer_id}/addresses/{address_id}/primary`.
- `DELETE /api/customers/{customer_id}/addresses/{address_id}`:
  - 409 `ALAMAT_DIPAKAI` bila ada `sales_orders.shipping_address_id` yang menunjuk alamat itu;
  - 409 `ALAMAT_UTAMA` untuk alamat utama.
- Semua rute alamat:
  - izin `customer.update` + `can_access_customer` + `assert_customer_usable`;
  - `recipient_name` lewat `nama_orang`, `phone` lewat `phone_baku`, lokasi lewat `normalize_location`;
  - satu pembantu `async _salin_lokasi_utama(customer_id)` menyalin `city` + `LOCATION_KEYS` dari alamat utama ke tingkat
    atas, sehingga tingkat atas menjadi turunan;
  - jejak `customer_address_changed`.

- [ ] **Step 1: Tulis tes gagal** `test_PLG3_alamat.py`:
  - `U1_tambah_utama_melepas_lama`: setelah tambah alamat utama kedua, tepat satu `is_primary`, dan `city` tingkat atas =
    kota alamat baru.
  - `U2_jadikan_utama`: tepat satu utama.
  - `U3_hapus_dipakai_pesanan`: 409 `ALAMAT_DIPAKAI`. Alamat utama → 409 `ALAMAT_UTAMA`.
  - `U4_tanpa_akses`: sales lain → 403.
  - `U5_pelanggan_nonaktif`: 409 `PELANGGAN_NONAKTIF`.
  - `U6_pesanan_pakai_alamat_utama`: alamat utama = alamat kedua → SO tanpa `shipping_address_id` memakai alamat kedua.
    Pelanggan tanpa alamat → 409 `ALAMAT_KOSONG` (bukan 500).
  - `U7_kontak_penerima`: `logistics_service` dan `delivery_service` memakai PIC sesudah PIC diubah.
- [ ] **Step 2:** Jalankan `UJI_MEM test_PLG3_alamat.py`. Harapan: GAGAL.
- [ ] **Step 3:** Tulis router alamat dan pembantunya, ganti pembaca, lalu ubah `patchCustomer` di layar. Bila alamat atau
  lokasi berubah, panggil `PATCH …/addresses/{primary_id}`, lalu `PATCH /customers/{id}` tanpa `addresses`.
- [ ] **Step 4:** Cari pemanggil lain dengan `grep -rn "addresses" frontend/src --include=*.js* | grep -i "patch"`. Pemanggil
  yang mengirim `addresses` lewat PATCH diubah ke endpoint alamat; daftar hasilnya dicatat di laporan.
- [ ] **Step 5:** Jalankan `UJI_MEM test_PLG3_alamat.py test_KP1_kartu_pelanggan.py` dan `UJI_FE CustomerFormModal`.
  Harapan: LULUS.
- [ ] **Step 6: Commit** `[PLG-T3] Alamat per alamat dengan tepat satu utama; kontak penerima satu fungsi`.

---

### Task 4: Pintu buat/ubah pelanggan + cek kembar + PATCH bertipe

**Files:**
- Create: `backend/services/customer_write_service.py`, `backend/config_catalog_pelanggan.py`,
  `frontend/src/features/crm/CustomerDuplicateDialog.jsx`.
- Modify:
  - `backend/routers/customers.py:101-202, 221-309` (handler menjadi pemanggil pintu);
  - `backend/schemas.py:89-122` (`CustomerCreate`: buang `created_by`, `type`, `sales_pic`, `credit_limit` tetap 0;
    tambah `alasan_kembar: str = ""`);
  - `backend/schemas_crm.py` (`CustomerPatch`);
  - `backend/config_registry.py` (section `pelanggan` di grup `penjualan`; baris impor katalog);
  - `backend/indexes.py:401-407` (`INDEX_SPECS` customers);
  - `frontend/src/features/crm/CustomerFormModal.jsx` (body POST/PATCH; dialog kembar).
- Test: `backend/tests_mem/test_PLG4_pintu_tulis.py`, `frontend/src/features/crm/__tests__/CustomerDuplicateDialog.test.jsx`.

**Interfaces — Consumes:** Task 1; Task 2 `buka_riwayat`; `group_partner_service.assert_new_customer_allowed`;
`tax_config_service.periksa_npwp/periksa_profil_pajak`; `normalize_location`; `core_utils.next_doc_number`;
`data_scope.own_scoped(actor)` (`services/data_scope.py:33`).

**Interfaces — Produces:**
- `async create_customer(data: dict, actor: dict, *, entity_id: str, sumber: str, alasan_kembar: str = "") -> dict`
  - `sumber` ∈ `form | impor | lead | skrip`.
  - Menulis `name` (`periksa_nama_toko`), `name_key`, `pic_name` (`nama_orang`), `phone` (`phone_baku`, wajib kecuali
    `shared_walk_in`), `email` (`email_baku`), `npwp` + `npwp_digits`, `tax_profile`, `segment` ∈ `SEGMENTS` (bawaan
    `Retail`), `tags`, `payment_profile`, `lot_policy`, `enforce_single_dye_lot`, `contacts` (hanya kontak tambahan dari
    data, **tanpa** salinan PIC), `addresses` (satu utama, lokasi dinormalkan), lokasi tingkat atas dari alamat utama,
    `status="active"`, `created_by_id`, `created_by_name`, `created_at`, `updated_at` = `created_at`, `owner_since`.
  - Tidak lagi menulis `type`, `sales_pic`, `customer_group_id`, `created_by`, `allocation_policy`. `credit_limit=0`; usulan
    plafon tetap lewat `_usulan_plafon`.
  - Pemegang:
    - `own_scoped(actor)` → aktor. Bila `assigned_sales_id` atau PIC tim di data ≠ aktor → 400 `PEMBUAT_PEMEGANG`.
    - Selain itu → `assigned_sales_id` atau PIC `sales_team`.
    - Pemegang dan semua anggota tim wajib aktif di `sales_roster(entity_id)` → `SALES_BUKAN_DAFTAR`.
  - Kode lewat `next_doc_number`. `DuplicateKeyError` pada `uq_code` → ambil nomor lagi, paling banyak 3 kali.
  - Sesudah sisip: `buka_riwayat(kind = {"form": "buat", "impor": "impor", "lead": "lead", "skrip": "buat"}[sumber])`.
  - Jejak `customer_created`. Bila ada kembar yang diakui, `alasan_kembar` dicatat di jejak dan di field
    `kembar_diakui: {alasan, ids, oleh_id, pada}`.
  - Ruling: skrip data acuan (`bootstrap.py:200-226`, `seed_realistic.py`, `backend/scripts/uat24_f0_data.py`) tidak
    diubah ke pintu ini, karena sebagian bukan milik rencana ini dan tidak boleh dijalankan di DB dev. Datanya dirapikan
    skrip Task 13.
- `async update_customer(customer_id: str, patch: CustomerPatch, actor: dict) -> dict`
  - Aturan hanya diperiksa untuk field yang **berubah**:
    - nama atau PIC berubah → `periksa_nama_toko`;
    - HP, NPWP, atau nama berubah → cek kembar dengan `kecuali_id`.
  - `name_key` dan `npwp_digits` diturunkan ulang. Status `active ↔ inactive` saja.
  - `sales_team` hanya bila aktor = pemegang atau punya `sales_force.assign`. PIC tetap = `assigned_sales_id`; mengganti
    PIC → 400 `LEWAT_PINDAH_SALES`. Anggota diperiksa ke daftar sales PT.
  - Cek badan usaha grup bila nama/NPWP berubah. Jejak `customer_updated` dengan `before`.
- `CustomerPatch` (pydantic, `extra="forbid"`):
  - field: `name, pic_name, phone, email, npwp, tax_profile, segment (Literal SEGMENTS), tags, contacts
    (List[ContactInfo]), payment_profile (PaymentProfile), lot_policy (Literal "", prefer_single, strict_single,
    allow_mixed), enforce_single_dye_lot: bool, sales_team (List[SalesTeamMember]), status (Literal active, inactive),
    alasan_kembar: str`; semua opsional.
  - Router memetakan kunci terlarang ke galat yang jelas sebelum validasi pydantic:
    - `entity_id`, `assigned_sales_id`, `assigned_sales_name`, `sales_pic` → `LEWAT_PINDAH_SALES`;
    - `addresses`, `city`, `LOCATION_KEYS` → `LEWAT_ALAMAT`;
    - `type`, `customer_group_id`, `allocation_policy`, `credit_limit` → 400
      `{"code": "FIELD_USANG", "message": "Isian {field} tidak dipakai lagi."}`.
- `async cari_kembar(*, name_key: str, city: str, phone: str, npwp_digits: str, kecuali_id: str = "") -> list[dict]`
  - Mencari di **semua PT**, `status != "merged"`. Cocok bila `phone` sama, `npwp_digits` sama (tidak kosong), atau
    `name_key` sama dan kota sama (abaikan huruf besar).
  - Baris: `{id, code, name, city, entity_id, entity_name, assigned_sales_name, sebab: [hp|npwp|nama_kota]}`, tanpa
    angka uang.
- `async periksa_kembar(cocok: list[dict], *, entity_id: str, alasan_kembar: str) -> list[dict]`
  - Kebijakan per sebab: `hp` → `pelanggan.hp_kembar`, `npwp` → `pelanggan.npwp_kembar`, `nama_kota` → selalu
    peringatan.
  - Ada `tolak` → 409 `KEMBAR_DITOLAK`.
  - Ada peringatan dan alasan < 5 huruf → 409 `KEMUNGKINAN_KEMBAR` dengan `kembar: cocok`.
  - Selain itu cocokan dikembalikan.
- Pengaturan (`config_catalog_pelanggan.py`, `group="penjualan"`, `section="pelanggan"`, `type="enum"`,
  `default="peringatan"`):
  - opsi `biarkan` "Biarkan", `peringatan` "Beri peringatan", `tolak` "Tolak";
  - `scopes=("global", "entity")`, `permission=("settings", "manage")`, `bertanggal=False`;
  - consumers `services/customer_write_service.py:periksa_kembar`.

  | Kunci | Label |
  |---|---|
  | `pelanggan.hp_kembar` | `Bila HP sama dengan pelanggan lain` |
  | `pelanggan.npwp_kembar` | `Bila NPWP sama dengan pelanggan lain` |

  `help` menyebut bahwa cabang satu usaha biasanya berbagi NPWP. `impact` dan `example` ditulis dengan angka.
- Indeks `INDEX_SPECS` customers:
  - tambah `[entity_id, name_key]`, `[phone]`, `[npwp_digits]`, `[entity_id, assigned_sales_id, status]`,
    `[sales_team.sales_id]`;
  - buang `[customer_group_id]` dan `[code]` (yang unik tetap `uq_code`).
- Layar:
  - POST tidak mengirim `type` dan `sales_team` berisi PIC lain bila aktor sales. PATCH hanya field `CustomerPatch`.
  - Galat 409 `KEMUNGKINAN_KEMBAR` membuka `CustomerDuplicateDialog` (pop-up baku). Dialog menampilkan nama, kota,
    "Terdaftar di {PT}, dipegang {sales}", dan kotak alasan (≥ 5 huruf). Simpan ulang mengirim `alasan_kembar`.
  - Galat `KEMBAR_DITOLAK` tampil sebagai galat biasa.

- [ ] **Step 1: Tulis tes gagal** `test_PLG4_pintu_tulis.py`:
  - `U1_sales_seed_membuat_toko`:
    - akun `sales` (`ent_ksc`) `POST /api/customers` `{name:"Toko Michi", pic_name:"Christine", phone:"0812 3456 789",
      address:"Jl. Braga 1", city:"Bandung", …lokasi sah}` → 200;
    - `assigned_sales_id == sales.id`, `phone == "628123456789"`, `name_key == "michi"`, `contacts == []`;
    - tidak ada `type`/`sales_pic`; satu baris riwayat `kind="buat"`.
  - `U2_nama_sama_pic`: `{name:"Christine", pic_name:"christine"}` → 400 `NAMA_SAMA_PIC`.
  - `U3_kembar_peringatan`:
    - toko kedua dengan HP sama di `ent_kanda` → 409 `KEMUNGKINAN_KEMBAR`; `kembar[0].entity_id == "ent_ksc"` dan
      `assigned_sales_name` terisi;
    - ulang dengan `alasan_kembar:"cabang lain, beda pemilik"` → 200, `kembar_diakui.alasan` tersimpan.
  - `U4_kembar_tolak`: setel `pelanggan.hp_kembar=tolak` untuk `ent_kanda` → 409 `KEMBAR_DITOLAK`. Pengaturan
    `ent_ksc` tetap `peringatan`; buat di `ent_ksc` dengan HP sama → 409 `KEMUNGKINAN_KEMBAR` (PT lain tak terpengaruh).
  - `U5_pembuat_pemegang`: sales mengirim `sales_team` ber-PIC sales lain → 400 `PEMBUAT_PEMEGANG`.
  - `U6_patch_data_lama_tanpa_paksa`: sisip toko lama (`phone:"0812…"`, tanpa `name_key`, `type:"Retailer"`, tanpa
    riwayat), PATCH `{tags:["vip"]}` → 200, dan `phone` tidak diubah.
  - `U7_patch_field_terlarang`:
    - `{entity_id}` dan `{assigned_sales_id}` → 400 `LEWAT_PINDAH_SALES`;
    - `{addresses:[]}` dan `{city:"X"}` → 400 `LEWAT_ALAMAT`;
    - `{type:"Retail"}` → 400 `FIELD_USANG`.
  - `U8_patch_tim`:
    - sales pendamping (bukan pemegang) mengubah porsi → 403;
    - pemegang menambah anggota yang tidak ada di daftar sales PT → 400 `SALES_BUKAN_DAFTAR`;
    - mengganti PIC → 400 `LEWAT_PINDAH_SALES`.
  - `U9_pengaturan`: kedua kunci terdaftar, bawaan `peringatan`, nilai tak sah → 400 (pola `test_KFT2_kunci_pengaturan.py`).
- [ ] **Step 2:** Jalankan `UJI_MEM test_PLG4_pintu_tulis.py`. Harapan: GAGAL.
- [ ] **Step 3:** Tulis layanan, model, katalog, section, dan indeks; handler router menjadi tipis. Lalu tulis dialog dan
  ubah form.
- [ ] **Step 4:** Jalankan:
  - `UJI_MEM test_PLG4_pintu_tulis.py test_CRT1_profil_kredit.py test_G2D_T1_konvensi_kunci.py`;
  - `UJI_FE "CustomerDuplicateDialog|CustomerFormModal"`;
  - di kontainer backend: `python /app/scripts/guardrails/verify_config_text.py` dan
    `python /app/scripts/guardrails/verify_config_convention.py`.

  Harapan: LULUS, 0 pelanggaran.
- [ ] **Step 5: Commit** `[PLG-T4] Satu pintu buat/ubah pelanggan, cek kembar lintas PT, PATCH bertipe`.

---

### Task 5: Impor & konversi lead lewat pintu yang sama

**Files:**
- Modify:
  - `backend/routers/admin.py:203-326` (impor);
  - `backend/services/crm_omnichannel_service.py:140-195` dan `backend/routers/crm_omnichannel.py:151-159` (konversi lead);
  - `backend/schemas_crm.py` (`LeadConvert` + `name`, `address`, `city`, `LOCATION_KEYS`, `alasan_kembar`);
  - `frontend/src/features/crm/LeadsPipeline.jsx` (dialog konversi meminta nama toko, alamat, dan kota bila lead tidak
    punya).
- Test: `backend/tests_mem/test_PLG5_impor_lead.py`.

**Interfaces — Consumes:** Task 4 `create_customer/update_customer/cari_kembar`, Task 1 `assert_customer_usable`,
`kunci_nama`.

**Perilaku:**
- **Impor — cocok.** Baris CSV dicocokkan:
  - menurut `code` persis di PT;
  - bila tidak ketemu, menurut `name_key` di PT;
  - selalu dengan `status != "merged"`;
  - dua kandidat berbeda (kode → A, nama → B) → baris galat `Kode dan nama menunjuk dua pelanggan berbeda`.
- **Impor — ubah.** Lewat `update_customer` dan hanya kolom yang **berisi**: tidak ada bawaan `pic_name = name` dan
  tidak menimpa dengan `""`. Pemegang **tidak pernah** diganti. Baris dengan sales berbeda dilaporkan di
  `selisih_pemilik[]` (`{baris, code, name, pemegang_kini, di_berkas}`).
- **Impor — baru.** Lewat `create_customer(sumber="impor")`:
  - cek kembar memakai kebijakan pengaturan; peringatan tanpa alasan → baris `perlu_ditinjau[]`, tidak dibuat;
  - kode dari berkas diterima hanya bila berpola `^CUST-\d+$`;
  - sesudah impor, deret `number_sequences` untuk `CUST-` dinaikkan ke kode tertinggi. Pakai fungsi deret di
    `services/doc_numbering_service.py`; bila belum ada fungsi "naikkan ke minimal N", tambahkan di sana.
- **Impor — jawaban.** Tetap `{created, updated, errors}` + `selisih_pemilik`, `perlu_ditinjau`.
- **Konversi lead.**
  - Ke pelanggan baru: `create_customer(sumber="lead")` dengan `name = payload.name or lead.company`. Bila keduanya
    kosong → 400 `NAMA_TOKO_KOSONG`, tanpa cadangan `"Pelanggan Baru"`. Alamat wajib: payload atau lead, ≥ 3 huruf.
    Pemegang = `lead.owner_id` bila aktif di daftar sales PT; selain itu → 400 `SALES_BUKAN_DAFTAR`.
  - Ke pelanggan yang ada: `assert_customer_usable` + `can_access_customer`; pemegang tidak diubah.

- [ ] **Step 1: Tulis tes gagal** `test_PLG5_impor_lead.py`:
  - `U1_impor_tidak_menimpa_pemilik_pic_hp`: toko A (pemegang S1, PIC "Ani", HP 62811…); CSV baris `code` A, nama
    sama, kolom PIC/HP kosong, `sales_email` S2.
    - `updated=1`; PIC tetap "Ani", HP tetap, pemegang tetap S1;
    - `selisih_pemilik[0].di_berkas` = S2.
  - `U2_impor_ulang_nama_dirapikan_tidak_kembar`: toko "Toko ABC" sudah ada; CSV nama "TOKO ABC" → `updated=1`,
    `created=0`.
  - `U3_impor_kembar_hp_ditinjau`: baris baru ber-HP sama dengan toko PT lain → `perlu_ditinjau` 1, `created=0`.
  - `U4_impor_kode_menggeser_deret`: CSV kode `CUST-0950` (baru); sesudahnya `POST /api/customers` menghasilkan kode >
    `CUST-0950`.
  - `U5_impor_tidak_menyentuh_merged`: toko merged bernama sama → tidak dicocokkan; baris baru dibuat atau ditinjau.
  - `U6_lead_tanpa_nama_alamat`: lead tanpa `company` dan payload tanpa `name` → 400 `NAMA_TOKO_KOSONG`. Lead bernama,
    tanpa alamat → 400. Lengkap → 200; pelanggan punya `addresses[0]` utama; satu baris riwayat `kind="lead"`.
  - `U7_lead_ke_pelanggan_merged`: → 409 `PELANGGAN_DIGABUNG`.
- [ ] **Step 2:** Jalankan `UJI_MEM test_PLG5_impor_lead.py`. Harapan: GAGAL.
- [ ] **Step 3:** Implementasi backend, lalu dialog konversi lead. `LeadsPipeline.jsx` (274 baris): dialog ditaruh di
  berkas baru bila lebih dari 40 baris.
- [ ] **Step 4:** Jalankan `UJI_MEM test_PLG5_impor_lead.py test_PLG4_pintu_tulis.py` dan `UJI_FE LeadsPipeline`. Harapan:
  LULUS.
- [ ] **Step 5: Commit** `[PLG-T5] Impor & konversi lead lewat pintu pelanggan; impor tidak menimpa pemilik/PIC/HP`.

---

### Task 6: Satu definisi "belanja" + turunan aktivitas di `customer_balances`

**Files:**
- Create: `backend/services/customer_activity.py`, `scripts/integrity_pelanggan.py`.
- Modify:
  - `backend/services/customer_balance_service.py` (`compute` memuat aktivitas; `FIELDS` bertambah; perbandingan
    INV-BAL-01 menerima teks);
  - `backend/routers/sales_orders.py` (satu baris `refresh_safe` sesudah sisip pesanan);
  - `backend/services/inventory_service.py:44-90` (`_kedaluwarsakan` → `refresh_safe`);
  - `backend/indexes.py` (`sales_orders [customer_id, entity_id, created_at]`);
  - `scripts/verify_data_integrity.py` (dua baris pemasangan lapisan `pelanggan` di `_layer_registry`).
- Test: `backend/tests_mem/test_PLG6_aktivitas.py`.

**Interfaces — Produces:**
- `saring_belanja(extra: dict | None = None) -> dict`: kueri Mongo
  `{"status": {"$nin": [...DEAD_STATUSES]}, "order_type": {"$ne": "sample"}, "replacement_for_return": None, **extra}`.
- `adalah_belanja(order: dict) -> bool`: padanan Python dari kueri di atas.
- `tanggal_belanja(order: dict) -> str`: `tanggal_buku(order["created_at"])`.
- `async hitung_aktivitas(customer_id: str, entity_id: str) -> dict`: mengembalikan `{first_order_at, first_order_id,
  last_order_at, last_order_id, last_order_number, last_shipped_at}`.
  - Tanggal berformat `YYYY-MM-DD` WIB; kosong = `""`. Pelanggan `shared_walk_in` → semua kosong.
  - `last_shipped_at` = `tanggal_buku` dari `shipments.created_at` terakhir milik pesanan belanja pasangan itu (lewat
    `order_id`).
  - Spec §5.3 tidak menyebut `first_order_id`. Field itu ditambahkan karena Task 9 butuh atribusi pesanan pertama.
- `customer_balance_service.compute` memanggil `hitung_aktivitas` dan memasukkan keenam field. `FIELDS` + 6, sehingga
  INV-BAL-01 ikut menjaga.
- `async aktivitas_toko(customer_ids: list[str]) -> dict[str, dict]`: tingkat toko, lintas PT, dari baris tersimpan tanpa
  hitung ulang. Isinya `first_order_at` (min), `first_order_id`, `first_entity_id`, `last_order_at` (maks),
  `last_order_id`, `last_order_number`, `last_entity_id`, `last_shipped_at` (maks).
- `scripts/integrity_pelanggan.py` → `async def layer_pelanggan_invariants(db)`:
  - INV-PLG-01: maksimal satu baris riwayat terbuka per pelanggan; baris terbuka = `assigned_sales_id` + `entity_id`
    pelanggan.
  - INV-PLG-02: PIC `sales_team` = `assigned_sales_id` bila tim tidak kosong.

  Didaftarkan sebagai `("pelanggan", layer_pelanggan_invariants, True, ("INV-PLG",))`.

- [ ] **Step 1: Tulis tes gagal** `test_PLG6_aktivitas.py`. Set pesanan uji pelanggan P di `ent_ksc`; tanggal = tanggal
  buku WIB:
  - SO1 `confirmed` 2026-10-01;
  - SO2 `draft` 2026-11-20;
  - SO3 `cancelled` 2026-11-25;
  - SO4 `expired` 2026-11-26;
  - SO5 `order_type=sample` 2026-11-27;
  - SO6 pengganti retur 2026-11-28;
  - SO7 `reserved` 2026-11-10, `created_at` = `2026-11-09T18:30:00Z` (= 10 Nov WIB).

  Tes:
  - `U1_definisi`: `adalah_belanja` benar hanya untuk SO1 dan SO7.
  - `U2_hitung`: `first_order_at == "2026-10-01"`, `last_order_at == "2026-11-10"`, `last_order_id == SO7`.
  - `U3_tersimpan_saat_pesanan_dibuat`: buat SO lewat `POST /api/sales-orders` → baris `customer_balances` pasangan
    langsung memuat `last_order_id` = SO baru.
  - `U4_kedaluwarsa_menyegarkan`: reservasi terakhir kedaluwarsa lewat `_kedaluwarsakan` → `last_order_at` mundur ke
    belanja sebelumnya.
  - `U5_toko_lintas_pt`: baris `ent_ksc` (last 2026-11-10) + `ent_kanda` (last 2026-12-01) →
    `aktivitas_toko[P].last_order_at == "2026-12-01"`, `last_entity_id == "ent_kanda"`.
  - `U6_walk_in_kosong`: pelanggan `shared_walk_in` → semua kosong.
  - `U7_invarian`: INV-BAL-01 (`verify_stored`) bersih; INV-PLG-01 menangkap dua baris terbuka yang disisip paksa.
- [ ] **Step 2:** Jalankan `UJI_MEM test_PLG6_aktivitas.py`. Harapan: GAGAL.
- [ ] **Step 3:** Implementasi. Di `sales_orders.py` hanya ada satu baris impor dan satu panggilan
  `await customer_balance_service.refresh_safe(order["customer_id"], order["entity_id"])` sesudah `insert_one`.
- [ ] **Step 4:** Jalankan `UJI_MEM test_PLG6_aktivitas.py test_CRT2_jadwal_saldo.py test_KP1_kartu_pelanggan.py`.
  Harapan: LULUS.
- [ ] **Step 5: Commit** `[PLG-T6] Satu definisi belanja + belanja/kirim terakhir di customer_balances (+invarian)`.

---

### Task 7: Pembaca "belanja" disatukan

**Files — Modify:**
- `backend/routers/reporting.py:177-213` (`top_customers`): `saring_belanja`, tanggal WIB, nama pelanggan hidup. Label
  cakupan tidak lagi "termasuk sample".
- `backend/services/customer_service.py:249, 252-324` (`customer_360`): jumlah pesanan dan LTV memakai `adalah_belanja`;
  `DEAD_ORDER_STATUSES` dihapus.
- `backend/services/ai_tools.py:142-155` (`inactive_customers`): baca `aktivitas_toko`; pelanggan disaring
  `status: "active"`; PT = PT pengelola pelanggan.
- `backend/services/ai_actions.py:104-140`: tindak lanjut digabung per `customer_id` lewat `aktivitas_toko`, bukan nama.
- `backend/services/profitability_service.py:28, 362`: "dipesan" = `saring_belanja()`; `SOLD_STATUSES` dihapus bila tak
  ada pembaca lain.
- Test: `backend/tests_mem/test_PLG7_pembaca_belanja.py`.

- [ ] **Step 1: Tulis tes gagal.** Set pesanan Task 6 (fixture yang sama, disalin lewat `pembantu_plg`).
  - `U1_belanja_terakhir_sama_di_semua_pembaca`: `top_customers.last_order_date`, `customer_360`, Tanya KN
    `inactive_customers` (ambang 1 hari), dan kartu tindak lanjut semuanya menunjuk tanggal `2026-11-10` untuk P.
  - `U2_ltv_tanpa_draf_sampel`: LTV P = total SO1 + SO7 saja.
  - `U3_ganti_nama_tetap_tergabung`: ganti nama toko, lalu kartu tindak lanjut tetap memuat pesanan lama (gabung per id).
  - `U4_merged_tidak_ikut`: pelanggan `merged` tidak muncul di `inactive_customers`.
- [ ] **Step 2:** Jalankan `UJI_MEM test_PLG7_pembaca_belanja.py`. Harapan: GAGAL.
- [ ] **Step 3:** Implementasi.
- [ ] **Step 4:** Jalankan `UJI_MEM test_PLG7_pembaca_belanja.py`, lalu berkas tes yang sudah ada untuk `top_customers`,
  profitabilitas, dan Tanya KN (`grep -l "top_customers\|profitability\|inactive_customers" backend/tests_mem`).
  Harapan: LULUS. Selisih angka profitabilitas yang memang berubah karena definisi dicatat di laporan.
- [ ] **Step 5: Commit** `[PLG-T7] Kartu, top pelanggan, Tanya KN, tindak lanjut, profitabilitas memakai definisi belanja yang sama`.

---

### Task 8: Atribusi bertanggal (komisi, fakta, capaian, profitabilitas)

**Files:**
- Create: `backend/services/atribusi_sales.py`.
- Modify:
  - `backend/services/analytics_facts.py:41-60, 94-129, 203-205`;
  - `backend/services/incentive_facts.py:78-82`;
  - `backend/services/komisi_kb0.py:322-371`;
  - `backend/services/incentive_achievement.py:280-328`;
  - `backend/services/profitability_service.py:150-188`.
- Test: `backend/tests_mem/test_PLG8_atribusi_bertanggal.py`.

**Interfaces — Consumes:** Task 2 `pemilik_pada_banyak`.

**Interfaces — Produces:**
- `sales_utama(atr: list[tuple[str, float]]) -> str`: porsi terbesar; bila seri, yang pertama.
- `bagi_porsi(jumlah: int, atr: list[tuple[str, float]]) -> dict[str, int]`: `round` per anggota; selisih pembulatan
  ditaruh di anggota terakhir sehingga Σ = `jumlah`.
- `async pemilik_tanggal_pesanan(orders: list[dict]) -> dict[str, str]`: `order_id` → sales pemilik toko pada
  `tanggal_buku(created_at)`.
- `analytics_facts.attribute_sales(so, customer, users, mode="team_split", owner_at: str | None = None)`. Bila
  `owner_at` bukan None, nilainya menggantikan `customer.assigned_sales_id` di mode `customer_owner` dan di cadangan
  terakhir. Pemanggil (`build_rows`, `incentive_facts.attribution`, `komisi_kb0`) memuat `owner_at` sekaligus lewat
  `pemilik_tanggal_pesanan`.
- `komisi_kb0.Atribusi` + `async muat(orders)`: mengisi peta pemilik-pada-tanggal. `lama(o)` memakai peta itu
  (pemilik pada tanggal pesanan == sales), bukan `customer_id in cust_ids`. Semua pemanggil `Atribusi` memanggil
  `await atr.muat(orders)` sebelum menilai.
- `incentive_achievement` mode `pemilik_pelanggan`: `owner(r)` = pemilik pada `r.date_wib`, bukan pemilik kini.
- Profitabilitas: `sales_key` dan label = `sales_utama` dari potret (`snapshot_attribution`), atau cadangan berantai
  dengan `owner_at`. Nama dari peta `users`, bukan `o.sales_name`. Field `o.assigned_sales_id` tidak dibaca lagi.

- [ ] **Step 1: Tulis tes gagal.** Toko P milik S1 sampai 2026-11-15, lalu pindah ke S2 lewat `pindah_pengelola`.
  - SO-A 2026-11-05 tanpa `sales_attribution` dan tanpa tim/`sales_id`;
  - SO-B 2026-11-20 tanpa `sales_attribution`.

  Tes:
  - `U1_fakta_mode_pemilik`: `ai.sales_attribution = customer_owner` → `fact_sales_lines` SO-A ke S1, SO-B ke S2.
  - `U2_komisi_lama_tidak_pindah`: `Atribusi(S1)` pada SO-A → 1.0; `Atribusi(S2)` pada SO-A → 0.0.
  - `U3_capaian_pemilik_pelanggan`: `insentif.pemilik_angka = pemilik_pelanggan`, periode Nov → omzet SO-A di S1, SO-B
    di S2.
  - `U4_profitabilitas_kunci_potret`: SO dengan potret `[(S1, 0.6), (S3, 0.4)]` → `sales_key == S1`, label nama S1,
    meski toko kini milik S2.
  - `U5_bagi_porsi`: `bagi_porsi(100_001, [("a", 0.5), ("b", 0.5)]) == {"a": 50_000, "b": 50_001}`. Hitungan tangan:
    round(50000.5) = 50000 (pembulatan ke genap), sisa 50001.
  - `U6_angka_bulan_lalu_tetap`: hitung Capaian Okt sebelum dan sesudah pindah sales → identik (anti-sasaran).
- [ ] **Step 2:** Jalankan `UJI_MEM test_PLG8_atribusi_bertanggal.py`. Harapan: GAGAL.
- [ ] **Step 3:** Implementasi.
- [ ] **Step 4:** Jalankan `UJI_MEM test_PLG8_atribusi_bertanggal.py`, lalu tes komisi, fakta, dan capaian yang ada
  (`grep -l "komisi_kb0\|analytics_facts\|incentive_achievement" backend/tests_mem`). Harapan: LULUS.
- [ ] **Step 5: Commit** `[PLG-T8] Atribusi bertanggal: pesanan tanpa potret memakai pemilik pada tanggal pesanan`.

---

### Task 9: Piutang per sales per pesanan (KP-6) + pelanggan baru = belanja pertama (KP-3)

**Baca dulu:** `docs/finance/AUDIT_KEUANGAN_2026-11-13.md` RP-01, RP-03, RP-05.

**Files:**
- Modify:
  - `backend/services/ar_aging_service.py` (fungsi per pesanan + bagi pakai hitungan yang ada);
  - `backend/services/incentive_achievement.py:461-500`;
  - `backend/services/sales_force_service.py:103-179` (+ `:343` lewat `new_customers`);
  - `backend/services/home_service.py:51-90, 415-457`;
  - `backend/services/customer_activity.py` (`pelanggan_baru`).
- Test: `backend/tests_mem/test_PLG9_piutang_pelanggan_baru.py`.

**Interfaces — Produces:**
- `async ar_aging_service.piutang_per_pesanan(entity_id: str, as_of: str | None = None) -> list[dict]`: baris
  `{order_id, customer_id, entity_id, outstanding: int, overdue: int, atribusi: list[tuple[str, float]]}`.
  - Dihitung dengan **fungsi per-pesanan yang sama** dengan `aging_report`. Bagian dalam loop direfaktor menjadi satu
    fungsi bersama; rumus tidak boleh diduplikasi.
  - Atribusi = potret, atau cadangan berantai Task 8.
  - Σ `outstanding` pesanan satu pelanggan = `outstanding` pelanggan itu di `aging_report` PT yang sama.
- `incentive_achievement._piutang`: Σ `bagi_porsi(outstanding)` dan `bagi_porsi(overdue)` per sales dari
  `piutang_per_pesanan(entity_id, piutang_per(per))`.
- `async customer_activity.pelanggan_baru(entity_id: str, date_from: str, date_to: str) -> dict[str, int]`: toko dengan
  `first_order_at` tingkat toko di [from, to] **dan** `first_entity_id == entity_id`, dihitung 1 untuk
  `sales_utama(atribusi pesanan pertama)`. Pelanggan `merged` tidak dihitung.
  - Ruling: kredit bulat ke sales utama, bukan dibagi porsi, agar KPI tetap bilangan bulat dan
    `bonus_new_customer × new_customers` tetap bermakna.
- `sales_force_service.sales_kpi`: piutang dan lewat tempo dari `piutang_per_pesanan` (porsi sales). `new_customers` dari
  `pelanggan_baru`. KPI kredit posisi hari ini tetap memakai toko yang kini dipegang.
- `home_service.sales_home`: angka piutang dan lewat tempo dari `piutang_per_pesanan`. Daftar toko untuk ditagih = toko
  dengan pesanan yang diatribusikan ke sales dan masih bersisa. `ar_all_customers`: pengelompokan per sales lewat
  atribusi pesanan.

- [ ] **Step 1: Tulis tes gagal.**
  - `U1_rekonsiliasi`: tiga pelanggan, lima pesanan terkirim sebagian → Σ per pesanan = per pelanggan di `aging_report`
    (sama persis, rupiah bulat).
  - `U2_porsi_tim`: pesanan 1.000.000 sisa penuh, potret `[(S1, 0.7), (S2, 0.3)]` → `_piutang` S1 = 700.000,
    S2 = 300.000.
  - `U3_sales_lama_tetap`: toko P (pesanan Okt S1, sisa 500.000, lewat tempo) dipindah ke S2 pada 1 Des.
    - Capaian Des: piutang S1 = 500.000, S2 = 0;
    - `sales_kpi(S2).ar_outstanding == 0`;
    - beranda S1 memuat P di daftar tagih.
  - `U4_pelanggan_baru_belanja_pertama`:
    - toko T1 dibuat Okt, belanja pertama 3 Nov (S1);
    - toko T2 dibuat Nov tanpa belanja;
    - toko T3 dibuat Sep, belanja pertama Sep.

    Nov → `{S1: 1}`; T2 dan T3 tidak dihitung. `sales_kpi(S1, "2026-11").new_customers == 1`.
  - `U5_pelanggan_baru_tidak_pindah`: T1 dipindah ke S2 pada Des → hitung Nov tetap `{S1: 1}`.
- [ ] **Step 2:** Jalankan `UJI_MEM test_PLG9_piutang_pelanggan_baru.py`. Harapan: GAGAL.
- [ ] **Step 3:** Implementasi. Refaktor loop pesanan di `aging_report` terlebih dulu tanpa mengubah angka, lalu jalankan
  tes aging yang ada (`grep -l "aging_report" backend/tests_mem`). Sesudah itu tambahkan `piutang_per_pesanan`.
- [ ] **Step 4:** Jalankan `UJI_MEM test_PLG9_piutang_pelanggan_baru.py`, tes aging, `test_KMT5_kartu_sales.py`, dan tes
  capaian/insentif yang ada. Harapan: LULUS.
- [ ] **Step 5: Commit** `[PLG-T9] Piutang per sales per pesanan (KP-6); pelanggan baru = belanja pertama (KP-3)`.

---

### Task 10: PT pengelola konsisten + penjaga pesanan

**Baca dulu:** audit B §5.1 dan finance RP-01.

**Files:**
- Create: `backend/services/customer_order_guard.py`.
- Modify:
  - `backend/routers/sales_orders.py` (satu baris panggilan penjaga sesudah pelanggan dimuat, `:152`);
  - `backend/routers/special_orders.py:216`, `backend/routers/price_approvals.py:239`;
  - `backend/services/return_replacement_service.py` (penanda pengganti diteruskan ke penjaga);
  - `backend/services/ar_aging_service.py:140-187, 505-530` (pesanan per PT pesanan);
  - `backend/services/customer_service.py:177-224, 350-400, 404-430` (status kredit, akses, daftar tagih);
  - `backend/routers/admin.py:425-444` (ekspor dengan cakupan baris);
  - `backend/services/design_request_service.py:274` (`assert_customer_usable`).
- Test: `backend/tests_mem/test_PLG10_pt_pengelola.py`.

**Interfaces — Produces:**
- `async periksa_pelanggan_pesanan(customer: dict, actor: dict, entity_id: str, *, pengganti_retur: bool = False) -> None`:
  1. `assert_customer_usable`.
  2. Bila bukan `pengganti_retur`: `entity_id != customer.entity_id` → 409 `BUKAN_PT_PENGELOLA` (nama PT dari
     `entities`).
  3. Bila bukan `pengganti_retur`: `not await can_access_customer(actor, customer)` → 403 `TOKO_SALES_LAIN` (nama
     pemegang).
- Semua jalur buat pesanan dari pelanggan memanggil penjaga ini. Daftarnya dikumpulkan dengan
  `grep -rn "sales_orders.insert_one\|special_orders.insert_one" backend/routers backend/services` lalu dicatat di
  laporan.
  - Jalur pengganti retur meneruskan `pengganti_retur=True`, lewat argumen pemanggil `create_order` atau penanda di
    body. Pilih yang tidak mengubah API publik; catat pilihan itu.
- `ar_aging_service`:
  - `_load_scope(entity_id, sales_id)`: pelanggan dengan `entity_id` = PT **atau** yang punya pesanan hidup di PT itu.
  - `_open_orders(cust_ids, *, include_paid, projection=None, entity_id=None)`: menyaring `entity_id` pesanan.
  - `customer_aging_detail` menyaring pesanan per `entity_ids`, sehingga PT lama tetap melihat piutang lamanya (bukan
    404).
- `customer_service`:
  - `can_access_customer` dan `can_collect_customer` untuk pengguna non-own-scoped: boleh bila `customer.entity_id` ∈ PT
    pengguna **atau** ada baris `customer_balances` pelanggan itu di PT pengguna (pola `gl_service.pihak_milik_pt:813`).
  - `compute_customer_credit(customer, entity_id=None)`: tanpa `entity_id` → PT pengelola untuk plafon **dan** saldo
    (`get_many(customer_id, [eid])`), tidak lagi Σ semua PT.
  - `collection_worklist`: pesanan disaring per `entity_id` pesanan; pelanggan dipilih lewat keberadaan pesanan di PT.
- Ekspor `admin.py`: `scope_query(actor, {"entity_id": {"$in": allowed}, "status": {"$ne": "merged"}})`.
- Harga langganan: tidak diubah. Ruling: KP-5 berarti PT baru mulai dari bawaan, jadi syarat
  `customers.entity_id == PT` di `customer_price_service._customer` sudah sesuai. Catat di laporan.

- [ ] **Step 1: Tulis tes gagal.**
  - `U1_pesanan_di_pt_lain_ditolak`: toko `ent_ksc`, pesanan dengan `X-Entity-Id: ent_kanda` → 409
    `BUKAN_PT_PENGELOLA`, pesan memuat nama PT KSC.
  - `U2_sales_lain_ditolak`: sales S2 memesan untuk toko S1 → 403 `TOKO_SALES_LAIN`. Anggota tim pendamping → boleh.
    Pelanggan umum (`shared_walk_in`) → boleh.
  - `U3_pindah_pt_umur_piutang_tetap`: toko punya piutang 400.000 di `ent_ksc`, lalu dipindah ke `ent_kanda`.
    - `aging_report("ent_ksc")` tetap memuat 400.000 untuk toko itu; `aging_report("ent_kanda")` = 0;
    - `customer_aging_detail(..., entity_ids=["ent_ksc"])` bukan `None`.
  - `U4_akses_pt_lama`: pengguna keuangan yang hanya berhak `ent_ksc` tetap bisa membuka rekening koran toko yang sudah
    pindah ke Kanda (200).
  - `U5_pengganti_retur`: retur pesanan lama toko yang sudah pindah PT/sales → pesanan pengganti terbit di `ent_ksc`
    (penjaga dilewati untuk PT dan kepemilikan).
  - `U6_status_kredit_satu_pt`: plafon KSC 1.000.000, piutang KSC 600.000, piutang Kanda (lama) 900.000 → status daftar =
    hitungan KSC saja (bukan blokir).
  - `U7_daftar_tagih_per_pt_pesanan`: pesanan KSC toko yang kini di Kanda muncul di daftar tagih KSC.
  - `U8_ekspor_cakupan`: sales hanya mengekspor tokonya; toko `merged` tidak ikut.
- [ ] **Step 2:** Jalankan `UJI_MEM test_PLG10_pt_pengelola.py`. Harapan: GAGAL.
- [ ] **Step 3:** Implementasi.
- [ ] **Step 4:** Jalankan `UJI_MEM test_PLG10_pt_pengelola.py` dan tes yang menyentuh berkas yang diubah: aging,
  `test_CRT3_*`, `test_CRT5_meja_kredit.py`, `test_MEJA_G2_admin_sales_aksi.py`, `test_G5A_R1_T1_ganti_pemilik.py`, retur.
  Harapan: LULUS.
- [ ] **Step 5: Commit** `[PLG-T10] Pesanan hanya di PT pengelola & oleh pemegang; piutang/akses/daftar tagih per PT pesanan`.

---

### Task 11: Status pelanggan konsisten di semua jalur

**Files — Modify:**
- `backend/routers/customers.py:43-98`: parameter `status`; daftar bawaan menyembunyikan `merged`; `for_order` hanya
  `status ∉ {inactive, merged}` dan memproyeksi `status`. Proyeksi `default_payment_term` dibuang (spec §5.1).
- `backend/services/customer_service.py:225-241` (`enrich_customer`): baca `sales_team[].user_id/user_name` yang tidak
  pernah ditulis dibuang.
- `backend/routers/dashboard.py:105-108`: saringan yang sama untuk pemilih.
- `backend/services/work_desk_service.py:416-431`: antrean "pelanggan tanpa sales" = `{"status": "active",
  "shared_walk_in": {"$ne": True}, …}`.
- `backend/services/gl_service.py:813-853`: `pihak_milik_pt` menolak `merged` juga.
- `frontend/src/hooks/useAppActions.js:575-596`: untuk resource `customers`, "Nonaktifkan" =
  `PATCH /customers/{id} {data:{status:"inactive"}}`.
- `frontend/src/features/crm/CustomerList.jsx`: lencana status + saringan status.
- `frontend/src/features/sales/mobile/MobileCustomers.jsx:46`: tampilkan `assigned_sales_name`, bukan `sales_name` yang
  tidak pernah ada (F9).
- Test: `backend/tests_mem/test_PLG11_status.py`, jest `CustomerList`.

- [ ] **Step 1: Tulis tes gagal.**
  - `U1_pemilih_tanpa_nonaktif_merged`: `GET /api/customers?for_order=true` tidak memuat `inactive` dan `merged`, dan
    tiap baris punya `status`.
  - `U2_daftar_bawaan_tanpa_merged`: `?status=merged` memuat yang `merged`.
  - `U3_antrean_tanpa_sales`: toko `merged` tanpa sales tidak masuk antrean.
  - `U4_pihak_jurnal_merged_ditolak`: `pihak_milik_pt("pelanggan", merged_id, "ent_ksc")` → None.
  - `U5_nonaktifkan_admin`: jest memastikan tombol memanggil PATCH, bukan DELETE.
- [ ] **Step 2:** Jalankan `UJI_MEM test_PLG11_status.py`. Harapan: GAGAL.
- [ ] **Step 3:** Implementasi.
- [ ] **Step 4:** Jalankan `UJI_MEM test_PLG11_status.py test_MEJA_G2_admin_sales_aksi.py` dan
  `UJI_FE "CustomerList|useAppActions|MobileCustomers"`. Harapan: LULUS.
- [ ] **Step 5: Commit** `[PLG-T11] Status pelanggan konsisten: pemilih, daftar, antrean, pihak jurnal, tombol Nonaktifkan`.

---

### Task 12: Gabung pelanggan menyeluruh

**Baca dulu:** audit A §2 baris "Gabung", audit B §1.1–1.2, finance §2.2 (titipan dan buku pembantu).

**Files:**
- Create: `backend/services/customer_merge_refs.py`.
- Modify:
  - `backend/services/customer_merge_service.py`;
  - `backend/services/customer_deposit_service.py` (`pindah_titipan_gabung`);
  - `backend/services/subledger_check_service.py:118-173`;
  - `backend/services/party_statement_service.py:243` (`posisi_pelanggan`).
- Test: `backend/tests_mem/test_PLG12_gabung.py`.

**Interfaces — Produces:**
- `CUSTOMER_REFS: list[tuple[str, str, str]]` berisi (koleksi, jalur, jenis), dengan jenis ∈ `scalar | array_scalar |
  array_field`. Isinya semua baris audit B §1.1 dengan "Merge = Tidak" yang harus ikut:
  - `sales_orders` `payments.customer_id`;
  - `design_requests` `exclusive_customer_id`;
  - `design_gallery` `owner_customer_id`, `ownership_allow_customer_ids`;
  - `products` `exclusive_customer_id`, `exclusive_allow_customer_ids`;
  - `color_library` `exclusive_customer_id`, `use_requests.target_customer_id`;
  - `md_samples`, `md_specs`, `purchase_orders` `exclusive_customer_id`;
  - `makloon_orders`, `makloon_shipments` `purpose.customer_id`;
  - `inventory_rolls` `returned_from_customer_ids`;
  - `logistics_deliveries` `orders.customer_id`;
  - `bank_statement_lines` `holding_allocated.customer_id`, `pay_code_hits.customer_id`;
  - `ai_action_proposals` `payload.reminders.customer_id`;
  - `config_values` `scope_id` (lapisan pelanggan).

  Sengaja **tidak** ditulis ulang (dicatat di modul dengan alasannya):
  - `journal_entries.lines.party_id` (alias);
  - `design_gallery.ownership_history`;
  - `subledger_checks`;
  - `audit_logs`.

  Sapuan `customer_id` tingkat atas yang ada tetap dipakai.
- `async alias_pelanggan(ids: Iterable[str]) -> dict[str, str]`: sumber → tujuan akhir (rantai `merged_into`). Dipakai
  `subledger_check_service._proses` (pid jurnal dipetakan sebelum dijumlah) dan `party_statement_service.posisi_pelanggan`.
- Aturan bentrok di pratinjau (`preview` menghitung semuanya, termasuk per `CUSTOMER_REFS`):
  - `customer_balances`: baris sumber dihapus sesudah dokumen pindah, lalu `refresh(target)` untuk semua PT.
  - `customer_credit_profiles`: bila hanya sumber yang punya profil di PT itu → dipindah. Bila keduanya punya → profil
    target dipakai, profil sumber tetap di sumber, dan pratinjau menyebutnya.
  - `credit_profile_requests` terbuka di PT yang sama pada keduanya → `MergeError(409, "Selesaikan pengajuan kredit
    terbuka di {pt} dulu.")`.
  - `customer_grade_rules` keduanya ada → milik target dipakai.
  - Titipan sumber per PT dipindah lewat `customer_deposit_service.pindah_titipan_gabung(src_id, tgt_id, oleh)`, yang
    memanggil `ubah(src, pt, -x)` lalu `ubah(tgt, pt, +x)`. Bila `titipan_menunggu` sumber tidak kosong atau
    `sisa_lama(src) != 0` → `MergeError(409, "Rapikan titipan sumber dulu (kwitansi menunggu / titipan lama).")`.
- `merge`:
  - Kunci dilepas di `finally`. Langkahnya idempoten sehingga mengulang setelah gagal meneruskan sisanya.
  - Alamat sumber masuk dengan `is_primary=False`. Kontak didedup per HP baku.
  - Baris riwayat pemilik sumber ditutup.

- [ ] **Step 1: Tulis tes gagal.** Fixture: sumber S dan target T di `ent_ksc`.
  - S punya: pesanan + `payments[].customer_id`, kwitansi, titipan KSC 75.000, saldo di KSC dan Kanda, profil kredit Kanda
    (T tidak punya), produk eksklusif S, warna eksklusif S, jurnal piutang ber-`party_id` S.

  Tes:
  - `U1_pratinjau_lengkap`: pratinjau memuat hitungan tiap `CUSTOMER_REFS` dan aturan bentrok.
  - `U2_rujukan_tuntas`: sesudah gabung, `count` setiap `CUSTOMER_REFS` dan `customer_id` tingkat atas yang menunjuk S
    = 0 (kecuali daftar dikecualikan).
  - `U3_titipan_pindah`: `customer_deposit_service.saldo(T, ent_ksc)` naik 75.000; S = 0.
  - `U4_produk_eksklusif`: T bisa membuat pesanan produk eksklusif yang dulu milik S.
  - `U5_rekening_koran_dan_buku_pembantu`: rekening koran T memuat jurnal lama S. Cek buku pembantu `periksa(ent_ksc)`
    tanpa selisih per pihak.
  - `U6_gagal_di_tengah`: monkeypatch koleksi ke-n melempar galat → `merge_lock` hilang, S masih `active`. Gabung diulang
    → tuntas; hitungan pratinjau = yang dipindah.
  - `U7_pengajuan_kredit_terbuka`: keduanya punya pengajuan `diajukan` di KSC → 409.
- [ ] **Step 2:** Jalankan `UJI_MEM test_PLG12_gabung.py`. Harapan: GAGAL.
- [ ] **Step 3:** Implementasi.
- [ ] **Step 4:** Jalankan `UJI_MEM test_PLG12_gabung.py`, lalu tes gabung, buku pembantu, dan rekening koran yang ada
  (`grep -l "merge\|subledger\|statement" backend/tests_mem`). Harapan: LULUS.
- [ ] **Step 5: Commit** `[PLG-T12] Gabung pelanggan menyeluruh: rujukan bersarang, titipan, saldo, alias jurnal, kunci aman`.

---

### Task 13: Skrip perapian data (H3 — dijalankan pemilik)

**Files:**
- Create: `scripts/pelanggan_rapikan.py`.
- Modify: `scripts/INDEX.md`.
- Test: `backend/tests_mem/test_PLG13_skrip_rapikan.py`.

**Interfaces:** `async jalankan(argv=None, db=None) -> int`. Pola: `scripts/migrate_credit_profiles.py` untuk argparse,
`scripts/blueprint/pk40_kunci_faktur.py` untuk `db=None` agar bisa diuji.
- Bendera: `--cek` (bawaan, tidak menulis), `--terapkan`, `--langkah a,b,…` (bawaan semua).
- Keluaran: ringkasan per langkah (diperiksa / diubah / dilaporkan), plus `--json <berkas>` opsional.

**Langkah tulis** (semuanya idempoten: hanya menulis dokumen yang belum sesuai):

| Langkah | Isi |
|---|---|
| `atribusi` | Pesanan tanpa `sales_attribution` diisi lewat rantai `attribute_sales` (tim → `sales_id` → pembuat sales → pemilik kini) + `sales_attribution_sumber: "isi_awal"`. Wajib sebelum pindah sales massal pertama. |
| `riwayat` | Pelanggan tanpa baris riwayat mendapat baris `isi_awal` (pemegang kini, PT kini, `valid_from = created_at`, terbuka). `owner_since` diisi bila kosong. |
| `aktivitas` | `customer_balance_service.rebuild_all()`. |
| `kunci` | `name_key`, `npwp_digits`, `phone` baku (gagal → dilaporkan, tidak ditulis), `email` huruf kecil. |
| `segmen` | `segment` kosong atau di luar `SEGMENTS` dipetakan dari `type`. Tabel: Retail/Retailer/Boutique/umum → Retail; Wholesale/Wholesaler → Wholesale; Walk-in/Umum → Umum; Distributor → Distributor; VIP → VIP. Nilai tak dikenal dilaporkan, tidak ditulis. Lalu `$unset type`. |
| `pembuat` | `created_by` → `created_by_id` (bila cocok `users.id`), atau `created_by_id` + `created_by_name` (bila cocok `users.name`), atau `created_by_name` saja. |
| `usang` | `$unset sales_pic, customer_group_id`. Buang indeks `customer_group_id_1` dan `code_1` bila ada. |

**Laporan saja (tidak menulis):**
- calon kembar: `name_key` sama (dalam PT dan lintas PT), HP sama, `npwp_digits` sama;
- toko tanpa pemegang (bukan `shared_walk_in`);
- nama tidak sah (kosong, < 2 huruf, = PIC);
- toko dengan pesanan hidup 90 hari terakhir di PT ≠ PT pengelola (dampak KP-5).

- [ ] **Step 1: Tulis tes gagal.**
  - `U1_cek_tidak_menulis`: `--cek` → `db` identik sebelum dan sesudah (bandingkan isi koleksi).
  - `U2_terapkan_idempoten`: `--terapkan` dua kali → putaran kedua "diubah = 0" di semua langkah.
  - `U3_atribusi_isi_awal`: SO tanpa potret milik toko S1 → `sales_attribution == [{"sales_id": S1, "split": 1.0}]`.
  - `U4_segmen`: `type:"Wholesaler"`, segmen kosong → `segment:"Wholesale"`, `type` hilang. `type:"Aneh"` → dilaporkan,
    tidak ditulis.
  - `U5_laporan_kp5`: toko KSC ber-SO Kanda 30 hari lalu muncul di laporan.
- [ ] **Step 2:** Jalankan `UJI_MEM test_PLG13_skrip_rapikan.py`. Harapan: GAGAL.
- [ ] **Step 3:** Implementasi + baris di `scripts/INDEX.md`.
- [ ] **Step 4:** Jalankan `UJI_MEM test_PLG13_skrip_rapikan.py`. Harapan: LULUS. Lalu jalankan **`--cek` saja** di DB dev
  (`docker compose -f docker-compose.dev.yml exec backend python /app/scripts/pelanggan_rapikan.py --cek`) dan lampirkan
  ringkasannya di laporan. `--terapkan` di DB mana pun yang bukan DB uji = **STOP & ASK**.
- [ ] **Step 5: Commit** `[PLG-T13] Skrip perapian data pelanggan (--cek/--terapkan, idempoten, H3)`.

---

### Task 14: Dokumen, uji penuh sekali, gate, laporan hasil

**Files:**
- Modify:
  - `ENTITY_REGISTRY.md:1918-1962` (blok customers sesuai spec §5.1; koleksi `customer_owner_history`; tujuh koleksi
    perujuk yang belum tercatat menurut audit B §1.1; field sales/alamat/cap waktu di entri `sales_orders`; field aktivitas
    `customer_balances`);
  - `docs/KN_17_SALES_FORCE_CRM.md` §2–§5;
  - `docs/KN_13_NAVIGATION_MAP.md` (alamat, pindah sales);
  - `docs/KN_32_GLOSARIUM_BAHASA_ANTARMUKA.md:275` ("nama toko" boleh sebagai label nama dagang pelanggan);
  - `CODEBASE_MAP.md` (modul baru);
  - `memory/PRD.md`;
  - `SESSION_HANDOFF.md`, `memory/SESSION_HANDOFF.md` (catatan teratas).
- Create: `docs/superpowers/plans/2026-12-11-pelanggan-toko-tahap1-hasil.md`.

- [ ] **Step 1:** Perbarui dokumen. Jalankan `python scripts/verify_contract.py` (di kontainer backend). Harapan: tidak ada
  `[INFO] Koleksi tidak dikenal` untuk koleksi baru.
- [ ] **Step 2:** Uji penuh **sekali** pada pohon akhir. Jalankan keduanya di latar:
  - `docker exec -w /app kn-plg-uji python -m pytest backend/tests_mem -n 0 -q` (salin backend dulu);
  - `UJI_FE "crm|sales/mobile|pos"`.

  Bandingkan dengan garis dasar Task 0. Kegagalan baru diperbaiki dulu.
- [ ] **Step 3:** Jalankan gate **sekali**: `bash scripts/gate.sh --quick` di kontainer backend, log ke berkas. Nilai
  dengan `python3 scripts/blueprint/bandingkan_pelanggaran_gate.py docs/blueprint/garis-dasar-gate/2026-11-15_gate_ci.log
  <log>`. Harapan: tidak ada pelanggaran baru. Jalankan juga `python scripts/verify_data_integrity.py --only INV-PLG,INV-BAL`
  di DB dev. Merah ditulis merah.
- [ ] **Step 4:** Tulis `…-tahap1-hasil.md`, berisi:
  - commit per tugas, hasil uji (angka), dan hasil gate;
  - ruling yang diambil;
  - langkah pemilik sebelum deploy: jalankan `pelanggan_rapikan.py --cek` lalu `--terapkan` di produksi atas izin, dengan
    urutan `atribusi` → `riwayat` → `aktivitas` → sisanya, **sebelum** ada pindah sales massal;
  - dampak KP-5 dari laporan skrip.

  Perbarui catatan serah-terima.
- [ ] **Step 5: Commit** `[PLG-T14] Dokumen + hasil Tahap 1 pelanggan/toko`.
