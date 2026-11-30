# G4-E Penjualan Saya (N2-b) + Tugas manual & berulang (N5-1) — Rencana Rinci

> **For agentic workers:** kerjakan tugas demi tugas, TDD (uji merah di kode lama -> implementasi -> hijau). Commit per tugas
> dengan awalan `[G4-E] Tn ...`. Tanpa subagen, tanpa push, tanpa merge. Gate, server :8001/:3000, docker, dan sapuan
> `scripts/audit_sales_roles_ux.py` dijalankan lead; jalur ini hanya uji terarah (`tests_mem`, jest).

**Goal:** (1) Sales melihat satu layar "Penjualan Saya" di hub Penjualan: pesanan miliknya menurut status kerja
(Keep, Menunggu ACC, Menunggu bayar, Tahan kredit, Pending stok, Dikirim sebagian, Selesai, Ditolak), retur miliknya, dan
outstanding per SO dan per pelanggan (pemilik pesanan + penanggung jawab tagih + co-sales), disaring, diurut, dan
dipaginasi di server; angka uang lewat redaktor nominal. (2) Semua pengguna punya daftar tugas: tugas manual (buat,
tugaskan, tenggat, selesai, batal, komentar) dan tugas berulang (templat jadwal sederhana; job membuat draf tugas dengan
kunci idempoten per periode) yang muncul di Meja Saya sebagai antrean `tugas_saya`.

**Architecture:**
* N2-b: `services/penjualan_saya_service.py` + `routers/penjualan_saya.py` (`/api/penjualan-saya/{ringkasan,pesanan,retur,
  outstanding}`). Kepemilikan SELALU `sales_ownership.owner_clause` (definisi N2-a/G1-C; tidak ada definisi ketiga) untuk
  pesanan & retur (`sales_ownership.return_clause`); outstanding = `customer_service.collection_worklist` (penanggung
  jawab tagih G2-B, co-sales ikut melihat) untuk pelaku, apa pun cakupan datanya ("Saya" = milik pelaku). Pintu `order.view`
  (retur: tambah `sales_return.view`). Jalur didaftarkan ke redaktor nominal (`JENIS["penjualan_saya"]`: harga_jual + piutang).
* N5-1: koleksi `todo_tasks` (tugas) dan `todo_templates` (templat berulang), per PT (SCOPED). Izin sumber daya baru `task`:
  `view` (lihat tugas yang ditugaskan ke / dibuat oleh saya), `create` (buat untuk diri sendiri), `assign` (tugaskan ke orang
  lain di PT yang sama), `view_team` (lihat tugas orang lain di cakupan data tim/semua), `template_manage` (kelola templat
  berulang). Selesai dicentang pelaksana (O4-3 usul: lewat tenggat diberitahukan ke pemberi tugas, pengaturan). Job `todo_recurring`
  membuat draf tugas dari templat jatuh tempo (`id` tugas turunan `template_id + periode` = idempoten). Antrean `tugas_saya`
  (sumber `tugas`) didaftarkan di `desk_queue_access.ME` (lihat: `task.view`) dan `KERJA_ME` (`task.view`) sehingga peran
  kustom pemegang `task.view` mendapat Meja Saya berisi tugasnya.
* Layar: tab "Penjualan Saya" di hub `sales-orders` (view `my-sales`); menu "Tugas Saya" (view `todo-tasks`, standalone).

**Basis:** `c5c7411`. **Jalur:** `G4-E`.

## Spec (sumber)

`docs/audit/permintaan-pemilik-2026-11-29/13_sales_bi_dokumen_todo.md` §2 (N2) dan §5 (N5); keputusan
`docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md` O1-1 (arti Keep/Pending = arti sistem), O1-6/O1-7, O4-1...O4-4
(semua usul disetujui; O4-1 "Bapak isi" tetap terbuka: contoh tugas diisi pemilik lewat templat).

Temuan dicek ulang di HEAD `c5c7411`:
* N2 urut/mine pada daftar pesanan & retur: sudah diperbaiki G1-C (N2-a) -> TIDAK BERLAKU, dipakai ulang; pembukti:
  `test_G1C_T6_kepemilikan_meja.py`. Meja Saya sales memakai `owner_clause` (sudah).
* "Tidak ada tampilan outstanding SO saya / pelanggan saya": BERLAKU (tidak ada endpoint). Bahan ada: `collection_worklist`.
* "Tidak ada koleksi tugas": BERLAKU (`grep -r "todo_tasks\|user_tasks" backend` nihil).
* Antrean sistem tidak bisa disembunyikan/diurut/disematkan pengguna (N5 §5.5 butir 3): tidak dikerjakan (bukan N5-1; usul
  bertahap tahap 1 = manual + berulang). Dicatat di laporan.

## Peta dampak

| Fitur / data | Status | Yang diubah / diuji |
|---|---|---|
| `sales_ownership.owner_clause` / `return_clause` | dipakai | satu definisi; uji: co-sales terlihat, PIC pelanggan baru tidak melihat SO lama miliknya |
| `penanggung_tagih` + `collection_worklist` | dipakai | outstanding saya = hasil `collection_worklist`; uji: pemilik nonaktif -> sales pelanggan sekarang, co-sales `peran_tagih="co_sales"` |
| Daftar pesanan `/sales-orders`, retur | tidak berubah | `Penjualan Saya` memakai rute baru; saringan status kerja dibuat server (tidak menyalin daftar status di FE) |
| Redaktor nominal (`nominal_registry`, `redaksi_respons`) | ikut berubah | `JALUR` + `JENIS["penjualan_saya"]`; uji: peran tanpa `nominal.harga_jual` melihat "••••" di semua rute baru |
| Meja Saya (`role_desk_service`, `desk_queue_access`) | ikut berubah | sumber `tugas`, antrean `tugas_saya` di `ME` + `KERJA_ME`; `nominal_registry.ANTREAN[("me","tugas_saya")] = None`; uji tabel G2-C2/G3-A (setiap id antrean ada di tabel) |
| Notifikasi | ikut berubah | tugas ditugaskan (ke penerima), lewat tenggat (ke pemberi tugas, pengaturan); `create_addressed` |
| Penjadwal | ikut berubah | job `todo_recurring`; uji registri job |
| Izin / menu | ikut berubah | `permissions_config` (bawaan: semua peran bawaan `view`+`create`; Admin/Manajer/Finance `assign`, `view_team`, `template_manage`), `access_modules` (modul + label), `PRT9` `TAMBAHAN_SESUDAH`, fixture menu FE, `roleReach` |
| Pengaturan | ikut berubah | tiga kunci `tugas.*`; hitungan `test_KFT1_izin_pengaturan` (`G4E_KUNCI`) |
| Indeks / registri koleksi | ikut berubah | `entity_scope.SCOPED_COLLECTIONS`, `indexes`, `verify_contract`, `ENTITY_REGISTRY.md`; id turunan idempoten |
| Audit | ikut berubah | `audit()` buat/tugaskan/selesai/batal |
| Komisi, GL, stok | tidak terdampak | jalur tidak menyentuh uang |

## Global Constraints

* Wewenang hanya dari izin (`has_permission` / `require_permission`); tidak ada `role ==` baru. Bawaan izin diberikan lewat
  `permissions_config`, bukan nama peran di kode layanan.
* Nilai aturan bisnis = pengaturan (`tugas.*`, `permission=("settings","manage")`, `bertanggal=False`).
* Setiap isian uang baru terdaftar di `nominal_registry` dan disamarkan; layar memakai formatter "Rp ••••".
* Tidak menyentuh `deploy/`, `middleware/`, RFID, `.env`, `yarn.lock`, `GATE_RECEIPT`.
* Tugas otomatis (templat) tidak memuat Rupiah mentah di judul (M42 b); templat dibuat orang, jadi judul diisi orang.

## Review Focus

1. Pagar IDOR tugas: pengguna tanpa `task.view_team` hanya membuka tugas yang ditugaskan ke / dibuat oleh dirinya;
   penugasan ke orang lain dengan `task.assign` dan hanya ke akun aktif PT yang sama.
2. Idempotensi job berulang (dua kali jalan di periode yang sama = satu tugas).
3. `Penjualan Saya` konsisten dengan `collection_worklist` (angka kartu = isi daftar).
4. Redaksi nominal pada rute baru.

## Tugas

### Task 1: Layanan & rute Penjualan Saya (pesanan, ringkasan, retur)
Files: `backend/services/penjualan_saya_service.py` (baru), `backend/routers/penjualan_saya.py` (baru), `backend/server.py`,
`backend/tests_mem/test_G4E_T1_penjualan_saya.py`.
Interfaces: `KELOMPOK_STATUS` (kunci -> label + query Mongo), `GET /api/penjualan-saya/ringkasan` -> `{kelompok:{k:{label,count}},retur,
outstanding:{so,pelanggan,total}}`, `GET /api/penjualan-saya/pesanan?kelompok=&q=&sort=&page=&page_size=`, `GET /api/penjualan-saya/retur?status=&q=&sort=&page=`.
- [ ] Uji merah: Bima (sales) dan co-sales melihat SO bersama; PIC baru pelanggan tidak melihat SO lama Ani; kelompok keep/menunggu_bayar/
  tahan_kredit/pending/kirim_sebagian memilah benar; `sort=-grand_total` dibaca; admin (cakupan semua) tetap hanya miliknya; 403 tanpa `order.view`.
- [ ] Implementasi + hijau + commit.

### Task 2: Outstanding per SO dan per pelanggan
Files: `penjualan_saya_service.py`, router, `backend/nominal_registry.py`, `backend/tests_mem/test_G4E_T2_outstanding.py`,
`test_G3C_T6_penjaga` tidak berubah (diuji ulang).
Interfaces: `GET /api/penjualan-saya/outstanding?by=so|pelanggan&q=&sort=&page=`; baris SO: `order_id, order_number, customer_name, outstanding,
exposure, due_date, days_late, peran_tagih`; baris pelanggan: `customer_id, customer_name, so_count, outstanding, max_days_late, nearest_due`.
- [ ] Uji merah: pemilik nonaktif -> sales pelanggan sekarang; co-sales `co_sales`; agregasi per pelanggan = jumlah per SO; urut `-outstanding`/`-days_late`;
  peran tanpa `harga_jual` menerima "••••" (rute terdaftar JALUR).
- [ ] Implementasi (`JALUR`, `JENIS["penjualan_saya"]`) + hijau + commit.

### Task 3: Layar Penjualan Saya (FE)
Files: `frontend/src/features/sales/PenjualanSayaView.jsx` (+ `penjualanSayaApi.js`), `frontend/src/config/{hubTabs,navMeta}.js`,
`frontend/src/appViewImports.js`, `frontend/src/AppViewRouter.jsx`, `backend/access_modules.py` (nav modul penjualan),
`frontend/src/config/__tests__/roleReach.test.js`, `frontend/src/features/sales/__tests__/penjualanSaya.test.js`.
- [ ] Uji jest merah (render empat tab, kartu = saringan, urut dikirim ke server, "Rp ••••" tidak dihitung ulang) -> implementasi -> hijau -> commit.

### Task 4: Izin `task.*` + modul akses + pengaturan
Files: `backend/permissions_config.py`, `backend/access_modules.py`, `backend/config_catalog_nilai.py` (atau berkas katalog baru),
`backend/tests_mem/test_G4E_T4_izin.py`, `test_KFT1_izin_pengaturan.py` (`G4E_KUNCI`), `test_PRT9_izin_bawaan.py` (`TAMBAHAN_SESUDAH`, `JUMLAH_MIGRASI` bila migrasi).
- [ ] Uji merah: peran bawaan menerima `task.view/create`; hanya Admin/Manajer/Finance `assign`; instalasi lama menerima pasangan lewat `sync_permission_modules`; kunci
  `tugas.*` terdaftar dengan `permission=("settings","manage")`.
- [ ] Implementasi + hijau + commit.

### Task 5: Layanan & rute tugas manual
Files: `backend/services/todo_service.py`, `backend/routers/todo.py`, `backend/server.py`, `backend/entity_scope.py`, `backend/indexes.py`,
`scripts/verify_contract.py`, `ENTITY_REGISTRY.md`, `backend/tests_mem/test_G4E_T5_tugas.py`.
Interfaces: `POST /api/todo/tasks`, `GET /api/todo/tasks?tampil=saya|dibuat|tim&status=&q=&sort=&page=`, `GET /api/todo/tasks/{id}`,
`POST /api/todo/tasks/{id}/{selesai|buka-lagi|batal|komentar|tugaskan}`.
- [ ] Uji merah: buat untuk diri sendiri (`task.create`); menugaskan ke orang lain butuh `task.assign` (403 bila tidak); penerima dari PT lain/nonaktif ditolak (422);
  pelaksana menyelesaikan, orang lain 403 (kecuali pemberi tugas membatalkan); komentar; tenggat default dari pengaturan; IDOR; `tampil=tim` butuh `task.view_team`; idempoten per kunci.
- [ ] Implementasi + hijau + commit.

### Task 6: Tugas berulang (templat + job) + pemberitahuan
Files: `todo_service.py` (templat, `lahirkan_berulang`, `pindai_lewat_tenggat`), router templat, `backend/services/scheduler_service.py`, `backend/tests_mem/test_G4E_T6_berulang.py`.
Jadwal sederhana: `harian`, `mingguan` (hari 0-6), `bulanan` (tanggal 1-28 atau `akhir_bulan`). Target: akun tertentu ATAU semua pemegang izin X (resource.aksi) di PT.
- [ ] Uji merah: templat harian lahir satu tugas per hari per penerima dan jalan ganda = satu; mingguan hanya pada harinya; bulanan akhir bulan; target pemegang izin;
  templat nonaktif tidak lahir; tugas lewat tenggat memberi notifikasi ke pemberi satu kali (pengaturan `tugas.lewat_tenggat_beri_tahu`); notifikasi penugasan.
- [ ] Implementasi + hijau + commit.

### Task 7: Antrean "Tugas saya" di Meja Saya
Files: `backend/services/desk_queue_access.py`, `backend/services/role_desk_service.py`, `backend/nominal_registry.py`, `backend/tests_mem/test_G4E_T7_meja_tugas.py`; tetangga: `test_G2C2_T1`, `test_G3A_T1`.
- [ ] Uji merah: pemegang `task.view` melihat antrean berisi tugas terbukanya (lewat tenggat berlencana), pemegang tanpa izin tidak; peran kustom hanya `task.view` mendapat Meja Saya; baris `ref_type=todo_task`.
- [ ] Implementasi + hijau + commit.

### Task 8: Layar Tugas Saya (FE) + tautan dari Meja
Files: `frontend/src/features/todo/TodoView.jsx` (+ api, modal buat), `frontend/src/features/sales_admin/workDeskApi.js` (target baris), `frontend/src/config/{navStructure,navMeta}.js`, `AppViewRouter.jsx`, `appViewImports.js`, `access_modules.py`, jest.
- [ ] Uji jest merah -> implementasi -> hijau -> penjaga UI (`verify_ui_standard` tanpa baris baru) -> commit.

### Task 9: Registrasi bangkitan, laporan
Files: `ENTITY_REGISTRY.md`, `CODEBASE_MAP.md` (bangkitan, opsional), laporan di scratchpad.
- [ ] Jalankan tetangga dekat (`test_G2C2_*`, `test_G3A_*`, `test_G3C_T4/T6`, `test_KFT1`, `test_PRT9`, `test_KPT5a`), jest `config/__tests__`, penjaga; tulis laporan.
