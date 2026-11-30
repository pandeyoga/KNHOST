# G3-A Meja dirakit dari izin (langkah 3e) — Rencana Rinci

> **For agentic workers:** kerjakan tugas demi tugas, TDD (uji merah di kode lama → implementasi → hijau). Commit per tugas
> dengan awalan `[G3-a-meja-izin] Tn …`. Tanpa subagen, tanpa push, tanpa merge. Sapuan penuh
> (`scripts/audit_sales_roles_ux.py` terhadap server) dan gate dijalankan lead; jalur ini menjalankan uji `tests_mem`
> terarah (termasuk pengemudi sapuan di aplikasi tiruan) dan jest terarah.

**Goal:** (06-D1, 3e) Meja Saya dirakit dari antrean berizin: kategori kerja peran hanya memilih **tata letak bawaan**;
peran tanpa kategori (peran kustom tanpa acuan nama) mendapat meja berisi antrean yang **izin kerjanya** ia pegang, termasuk
antrean kasir (M43 a) dan antrean makloon; tidak lagi 404 karena tidak berkategori. Meja MD & Meja Gudang ikut disaring
per antrean di server (gagal-tertutup), dan antrean makloon di Meja MD diperbaiki (N10-04: umur dari langkah berjalan,
nilai = bahan di mitra, kartu mendekati/lewat tenggat). Sisa temuan G2-C2 ditutup: tab Posisi yang mati untuk modul Piutang
tanpa `accounting.view`, panel yang 403 (sample R&D, manifest sopir, alasan selisih bayar), dan bar dokumen lama tanpa
`currentUser`.

**Architecture:** Tabel `services/desk_queue_access.py` (G2-C2) mendapat dua bagian baru:
* `KERJA_ME[antrean]` — izin KERJA tiap antrean Meja Saya (alternatif → pasangan yang semuanya wajib). `ME[antrean]` (izin
  lihat, G2-C2) tetap saringan isi; `KERJA_ME` menentukan antrean mana yang **dirakit** untuk peran tanpa tata letak.
* `QUEUE_PERMISSIONS["md"]`, `["warehouse_admin"]` — saringan antrean Meja MD/Gudang, pola Meja Admin Sales (pasangan
  pertama = pintu meja yang sudah ada: `design_request.view` / `wms.view`).

`role_desk_service` memecah meja menjadi **sumber** antrean (`eskalasi`, `persetujuan`, `pesanan_saya`, `gudang`, `desain`,
`kiriman`, `kas`, `makloon`) dan **tata letak** = urutan sumber. Kategori kerja (dan peran Admin terkunci) memilih tata letak
bawaan (= meja hari ini, isi disaring izin lihat seperti dulu); tanpa kategori → tata letak `rakit`: sumber yang memuat
antrean ber-izin kerja dipegang, antrean disaring izin kerja + izin lihat. Router `/desks/me`, menu `my-desk`
(`role_registry.apply_traits`) dan halaman awal (`HOME_CHOICES`) membaca predikat yang SAMA (`desk_queue_access.boleh_rakit`).
Pembangun antrean makloon & opname kas dipisah menjadi fungsi bersama (`work_desk_service.makloon_queues`,
`opname_kas_queue`) yang dipakai Meja MD/Keuangan dan Meja Saya.

**Basis:** `429edbc`. **Wilayah:** `backend/services/{desk_queue_access,role_desk_service,work_desk_service}.py`,
`backend/routers/work_desks.py`, `backend/role_registry.py` (`HOME_CHOICES`, `apply_traits`), `backend/access_modules.py`
(satu kunci `VIEW_ACTION_REQUIREMENTS`), `backend/routers/payment_variance.py` (dua pintu baca), `frontend/src/config/
{hubTabs,navigationConfig}.js`, `features/settings/entities/RoleTraitsPanel.jsx` (teks & pilihan halaman awal),
`features/sales_admin/workDeskApi.js` (ikon/lencana/tujuan), `features/rnd/{rndApi,PicQueuePanel,ExistingSkuSection,
RndSamplesView}`, `features/logistics/ManifestPanel.jsx`, pemanggil bar dokumen lama (`OrderJourneyPanel`, `OrdersView`,
`wms/PickListPanel`, `OutboundScanInterface`, `mobile/MobileTaskActions`, `MobileWarehouseApp`, `purchasing/
ReturnDetailPanel`, `PurchaseReturns`), `scripts/sapuan_peran_{lib,pagar}.py`, uji `backend/tests_mem/test_G3A_*`,
`frontend/src/features/__tests__/mejaG3A*`.
**Tidak disentuh:** `DocumentActionsBar.jsx`, `docTypesAccess.js` (G3-D), isi nilai baris meja selain antrean makloon yang
memang butir N10-04 (G3-C), `deploy/`, `middleware/`, gate RFID.

## Spec (sumber)

* `docs/audit/permintaan-pemilik-2026-11-29/06_asumsi_nama_peran.md` §1.5 D1, §6 Fase 2 butir D1.
* `docs/audit/permintaan-pemilik-2026-11-29/12_gap_meja_izin_visibilitas.md` IZ-02 (meja lain), DP-02 (kasir tanpa meja).
* `docs/audit/permintaan-pemilik-2026-11-29/15_wip_makloon_rantai.md` N10-04 + §3.3/§3.4 butir 6.
* Laporan G2-C2 (`…/scratchpad/g2/c2-report.md`) "Temuan baru" 1–4 dan menyimpang 5; laporan G2-F butir ditahan N10-04.
* Keputusan pemilik: M43 (a) antrean kasir = antrean berizin di Meja Saya, (b) ya, (c) disembunyikan; prinsip pemilik
  29 Nov "akses & izin sepenuhnya bisa diatur" (wewenang hanya dari izin; kategori hanya preset).

## Global Constraints

- Wewenang hanya dari izin (`02_STANDAR.md` §3 Z1/Z2). Kategori kerja / peran Admin terkunci hanya memilih **tata letak**
  (baris bertanda `# tata-letak:` sesuai `verify_role_gate_api.py`), tidak pernah membuka antrean yang izinnya tidak dipegang.
- Bawaan = perilaku hari ini: setiap peran bawaan **berkategori** (admin, manager, finance, sales, warehouse, designer,
  driver) mendapat himpunan & urutan antrean Meja Saya yang sama (uji). Perubahan yang disengaja: peran tanpa kategori yang
  memegang izin kerja antrean tidak lagi 404 (peran bawaan `sales_admin`, `warehouse_admin`, `md`: hanya lewat API — menu
  tertulis peran bawaan tidak diubah, itu Fase 3/D2).
- Tidak ada izin baru, tidak ada kunci pengaturan baru (tabel antrean → izin = pemetaan wewenang; H-n peringatan makloon
  memakai kunci G2-F `makloon.peringatan_sebelum_tenggat_hari`).
- Nilai makloon (bahan di mitra) mengikuti aturan sumber yang sama dengan layar Stok di Mitra: hanya pemegang `costing.view`
  (G2-F); selain itu `value = None` (bukan Rp 0).
- Uji hemat: `tests_mem` berkas terkait (`-n 0`), jest terarah. `mejaG3SapuanPagar`, `mejaG2C2*`, `test_G2C2_*` tetap hijau;
  tabel pagar sapuan 0 basi.

## Review Focus

1. Tata letak vs rakit: peran berkategori = meja hari ini (uji himpunan + urutan per peran bawaan); peran tanpa kategori =
   hanya antrean ber-izin kerja; tidak ada jalan pintas nama peran selain tata letak Admin terkunci (bertanda).
2. Satu predikat untuk router, menu, dan halaman awal (`boleh_rakit`).
3. Saringan Meja MD/Gudang gagal-tertutup: setiap `_queue("<id>")` pembangun punya baris tabel dan sebaliknya.
4. N10-04: umur dari `steps[].issued_at` langkah di mitra, nilai bahan di mitra (bukan biaya jasa rencana), kartu tenggat
   memakai `status_tenggat` + pengaturan H-n per PT yang sama dengan pengingat G2-F.
5. Tab Posisi: syarat akses tab terpisah dari hub (id hub tetap), dibaca layar & sapuan dari sumber yang sama.

## Cek ulang di HEAD (`429edbc`)

| Butir | Status | Bukti |
|---|---|---|
| 06-D1 | berlaku | `routers/work_desks.py:270-277` 404 tanpa kategori; `role_desk_service.desk_of` `role == "admin"` + `category_of`; `role_registry.py:356` `needs_category`, `:467` menu `my-desk` = kategori |
| M43 a (kasir di Meja Saya) | berlaku | antrean opname hanya di `finance_desk`; Meja Saya tanpa sumber kas |
| Meja MD/Gudang tanpa saringan | berlaku | `md_desk`/`warehouse_admin_desk` tanpa `saring`; `/md/desk` = `design_request.view` mengirim PR/PO/makloon/HPP |
| N10-04 | berlaku | `work_desk_service.py:1175-1184`: umur `issued_at` SPK (tidak ada → `created_at`), nilai `planned_service_cost`; tanpa kartu tenggat |
| Tab Posisi mati | berlaku | id tab `finance-tower` = id hub; `test_G2C2_T10…::test_SW08_peran_pajak_kustom…` mengunci `layar_mati` |
| `SampleDetailPanel` revalidasi | berlaku (statis) | `rndApi.js:58-59` (`picQueue`, `revalPartners`) masuk penutupan impor setiap layar pengimpor `rndApi`; panel tak memanggilnya; baris pagar `("my-desk", …)` berpagar `rnd.view` → pemegang `rnd.view` merah |
| Sopir `/pdf/doc-types` | berlaku | `routers/pdf.py:117` tetap `document.view` sesudah G1-fix; `ManifestPanel` menggambar bar untuk sopir (`logistics.view`) |
| Alasan selisih bayar | berlaku | `routers/payment_variance.py:58,73` `payment_variance.view`; `ReceivePaymentModal` memanggil keduanya; jest `TEMUAN_DIKETAHUI` |
| Bar dokumen tanpa `currentUser` | berlaku | `OrderJourneyPanel.jsx:180`, `wms/PickListPanel.jsx:36`, `purchasing/ReturnDetailPanel.jsx:186` |

## Peta dampak

| Fitur / data | Status | Perubahan | Uji |
|---|---|---|---|
| Meja Saya (`/desks/me`, `RoleDesk desk="me"`) | ikut berubah | tata letak / rakit; sumber kas & makloon | T1, T2, T4 |
| Peran bawaan berkategori (7 peran) | cukup diverifikasi | himpunan & urutan antrean sama | T1-U4 (+ `test_PRT4_sapuan` U13) |
| Peran bawaan tanpa kategori (`sales_admin`, `warehouse_admin`, `md`) | ikut berubah (API saja) | `/desks/me` 200 berisi antrean ber-izin kerja; menu tertulis tetap | T1-U5 + `test_PRT4_sapuan` daftar beda disengaja |
| Menu `my-desk` peran kustom (`apply_traits` → `nav.add/remove`) | ikut berubah | kategori ATAU memegang izin kerja antrean | T1-U6, `test_PRT5_katalog` U13b tetap |
| Halaman awal (`HOME_CHOICES`, editor Sifat peran) | ikut berubah | `my-desk`: kategori ATAU izin kerja (`or_category` + `requires_any`); layar menghitung sama | T1-U6, jest `mejaG3ARakit` |
| Teks kategori kerja (editor, glosarium KN_32) | ikut berubah | "Tidak ada" = Meja Saya dirakit dari izin | jest `prt4SifatPeran` |
| Giliran saya (notifikasi giliran) | tidak terdampak | selalu tampil | U1 |
| Pratinjau peran (`preview_role`) | tidak terdampak | SW-07 di luar jalur | — |
| Meja Keuangan antrean opname | cukup diverifikasi | pembangun dipindah ke fungsi bersama; isi sama | `test_KB3_3_opname` U15 |
| Meja MD / Meja Gudang | ikut berubah | saringan per antrean; Desainer & Admin Sales via API kehilangan antrean tak berizin | T3 |
| Antrean makloon Meja MD (`makloon_jalan`, baru `makloon_tenggat`) | ikut berubah | umur/nilai/kalimat posisi; kartu tenggat | T4 |
| Stok di Mitra, pengingat tenggat (G2-F) | cukup diverifikasi | memakai fungsi yang sama (`status_tenggat`, `posisi_label`, H-n per PT) | `test_G2F_*` |
| HP (`MobileMdViews` → `RoleDesk`) | cukup diverifikasi | jawaban sama | jest meja |
| Tab hub Beranda Keuangan (Posisi) | ikut berubah | syarat akses tab `accessId` | T5 |
| Sapuan peran (`sapuan_peran_lib`, pagar) | ikut berubah | membaca `accessId`; baris pagar disesuaikan | T5, T6, `test_G2C2_T5/T10` |
| Form Terima pembayaran (`ReceivePaymentModal`) | ikut berubah | meta/takar selisih terbuka bagi pencatat kwitansi | T6 |
| Bar dokumen (`DocumentActionsBar`) | tidak diubah | pemanggil meneruskan `currentUser` | T7 |
| Visibilitas nominal (G3-C) | dicatat | kolom nilai makloon memakai `costing.view`; G3-C mendaftarkannya ke redaktor | — |

---

### Task 1: Meja Saya dirakit dari izin kerja; kategori = tata letak bawaan (06-D1)

**Files:** `backend/services/desk_queue_access.py`, `backend/services/role_desk_service.py`, `backend/routers/work_desks.py`,
`backend/role_registry.py`, `frontend/src/features/settings/entities/RoleTraitsPanel.jsx`,
`backend/tests_mem/test_G3A_T1_meja_rakit.py`, `backend/tests_mem/test_PRT4_sapuan.py` (daftar beda disengaja),
`frontend/src/features/__tests__/mejaG3ARakit.test.js`.

**Interfaces:** `KERJA_ME: Dict[str, List[Alternatif]]`; `pegang_kerja(qid, perms) -> bool`; `pintu_rakit() -> List[Pasangan]`;
`boleh_rakit(perms) -> bool`. `role_desk_service.SUMBER`, `TATA_LETAK`, `rencana_meja(actor, perms) -> (jenis, sumber)`;
`role_desk(jenis, actor, scope, ids, perms)`. `HOME_CHOICES["my-desk"]`: `requires_any` + `or_category`.

- [ ] Uji merah: Tanpa Acuan {purchase_order.view, .approve} → 200, antrean = `giliran_saya` + `po_acc`; Tanpa Acuan
  {design_request.view, .deliver} → `desain_saya`, `desain_bebas`; Tanpa Acuan {order.view, .create} → empat antrean pesanan
  saya, hanya miliknya; {customer.view} → 404 kalimat lama; tujuh peran bawaan berkategori → daftar id & urutan sama (tabel
  harapan ditulis tangan dari kode lama); `sales_admin`/`warehouse_admin` → 200 rakit; menu `my-desk` & pilihan halaman
  awal Meja Saya untuk peran kustom ber-izin kerja; jest `homeAllowed` `or_category`.
- [ ] Implementasi: tabel `KERJA_ME`; sumber + tata letak; `desk_of` tanpa gerbang nama (tata letak bertanda); router;
  `apply_traits`; `HOME_CHOICES`; teks kategori "Tidak ada".
- [ ] Hijau + `test_PRT4_*`, `test_KFIN01_*`, `test_G1C_T5/T6`, `test_MEJA*`, `test_G2C2_*`, `test_PRT5_katalog` hijau. Commit.

### Task 2: Antrean kasir di Meja Saya (M43 a)

**Files:** `backend/services/work_desk_service.py` (`opname_kas_queue`), `role_desk_service.py` (sumber `kas`),
`desk_queue_access.py` (`ME`/`KERJA_ME` `opname_kas_jatuh_tempo`), `frontend/src/features/sales_admin/workDeskApi.js`
(tujuan baris Meja Saya), `backend/tests_mem/test_G3A_T2_kasir_meja_saya.py`, `test_G2C2_T1` (daftar pembangun),
jest `mejaG3ARakit`.

- [ ] Uji merah: Tanpa Acuan {cash.create, cash.view} (Kasir) → Meja Saya memuat `opname_kas_jatuh_tempo` (fixture
  `jatuh_tempo` satu rekening) dengan baris sama dengan Meja Keuangan; {cash.view} saja → 404; peran bawaan berkategori tidak
  berubah; `rowLink(…, "opname_kas_jatuh_tempo", "me")` → Opname Kas tersaring rekening.
- [ ] Implementasi (pembangun dipindah utuh; Meja Keuangan memanggil fungsi yang sama). Hijau + `test_KB3_3_opname` U15. Commit.

### Task 3: Meja MD & Meja Gudang disaring per antrean di server

**Files:** `desk_queue_access.py` (`MD`, `WAREHOUSE_ADMIN`), `work_desk_service.py` (`md_desk`, `warehouse_admin_desk`
terima `perms`), `routers/work_desks.py`, `backend/tests_mem/test_G3A_T3_saring_md_gudang.py`.

- [ ] Uji merah: setiap `_queue` pembangun ada di tabel & sebaliknya; Desainer bawaan → `/md/desk` hanya `desain` & `sample`;
  MD bawaan & Admin/Manajer → semua antrean sama dengan sebelum; Admin Sales → tanpa `po_bahan`; Tanpa Acuan {wms.view} →
  Meja Gudang hanya antrean tanpa izin tambahan; Petugas gudang bawaan → tanpa `persetujuan_gudang`; tiap antrean `izin`.
- [ ] Implementasi. Hijau + uji meja lama (`test_MEJA_G3_*`, `test_G1fix_Z_sj_meja`, `test_masukan16Nov_fungsi`). Commit.

### Task 4: Antrean makloon Meja MD — umur, nilai, kartu tenggat (N10-04)

**Files:** `work_desk_service.py` (`makloon_queues`), `role_desk_service.py` (sumber `makloon`), `desk_queue_access.py`,
`frontend/src/features/sales_admin/workDeskApi.js` (ikon & lencana), `backend/tests_mem/test_G3A_T4_makloon_meja.py`.

- [ ] Uji merah (fixture sisip; hitungan tangan di docstring): SPK dibuat 30 hari lalu, langkah 1 dikirim 5 hari lalu,
  tenggat 2 hari lalu, satu roll 100 kg @ 40.000 di mitra → `makloon_jalan` umur 5 (bukan 30), nilai Rp 4.000.000 bagi
  pemegang `costing.view`, `None` bagi MD bawaan; kalimat posisi server; `makloon_tenggat` memuat langkah itu "lewat
  tenggat" (umur telat 2) dan SPK lain bertenggat besok "mendekati tenggat" (H-2 bawaan), tenggat 10 hari lagi tidak; PT
  dengan H-n = 0 → yang besok tidak masuk; Tanpa Acuan {design_request.view} → tanpa antrean makloon; Tanpa Acuan
  {makloon_order.view, .update} → Meja Saya memuat kedua kartu.
- [ ] Implementasi. Hijau + `test_G2F_*`, `test_masukan16Nov_fungsi`. Commit.

### Task 5: Tab Posisi mengikuti izin layarnya sendiri

**Files:** `frontend/src/config/{hubTabs,navigationConfig}.js`, `backend/access_modules.py`, `scripts/sapuan_peran_lib.py`,
`backend/tests_mem/test_G2C2_T10_sapuan_sintetis.py`, jest `mejaG3APosisi.test.js`.

- [ ] Uji merah: peran kustom Pajak (modul Piutang lewat `tax_invoice.create`) → menu dari server TIDAK memuat
  `finance-tower` (tab Posisi), sapuan tanpa layar mati; Akuntan (`accounting.view`) → tetap; jest `hubTabsForRole` dengan
  konteks akses tanpa `accounting.view` → tanpa Posisi, dengan → ada; admin & finance bawaan tetap.
- [ ] Implementasi (`accessId: "finance-posisi"`; `VIEW_ACTION_REQUIREMENTS["finance-posisi"] = accounting.view`). Hijau.
  Commit.

### Task 6: Panel yang 403 di meja/rincian

**Files:** `frontend/src/features/rnd/{rndApi.js,rndRevalidationApi.js(baru),PicQueuePanel.jsx,ExistingSkuSection.jsx,
RndSamplesView.jsx}`, `features/logistics/ManifestPanel.jsx`, `backend/routers/payment_variance.py`,
`scripts/sapuan_peran_pagar.py`, `frontend/src/features/__tests__/{mejaG2C2SapuanSifat.test.js,data/petaEndpointIzin.json}`,
`backend/tests_mem/test_G3A_T6_panel_403.py`, jest `mejaG3APanel.test.js`.

- [ ] Uji merah: penutupan impor `SampleDetailPanel` tidak memuat `/rnd/revalidation/*`; `ManifestPanel` tanpa
  `document.view` tidak memanggil `/pdf/doc-types`; Tanpa Acuan {ar_receipt.create, .view} → `GET /payment-variances/meta`
  200 (alasan), `POST /payment-variances/assess` 200; tanpa keduanya → 403; peta endpoint → izin segar; tabel pagar 0 basi.
- [ ] Implementasi. Hijau + `mejaG2C2SapuanSifat` tanpa `TEMUAN_DIKETAHUI` meta. Commit.

### Task 7: Pemanggil bar dokumen lama meneruskan `currentUser`

**Files:** `features/orders/{OrderJourneyPanel,OrdersView}.jsx`, `features/wms/{PickListPanel,OutboundScanInterface}.jsx`,
`features/mobile/{MobileTaskActions,MobileWarehouseApp}.jsx`, `features/purchasing/{ReturnDetailPanel,PurchaseReturns}.jsx`,
jest `mejaG3ADokumen.test.js`.

- [ ] Uji merah: ketiga panel dengan `currentUser` tanpa `document.print` → tidak ada tombol Pratinjau/Unduh/WA; dengan
  izin → ada. Implementasi. Hijau. Commit.

### Task 8: Dokumen

- [ ] `CODEBASE_MAP.md` (tabel antrean, sumber/tata letak), `docs/KN_32_GLOSARIUM_BAHASA_ANTARMUKA.md` (kategori kerja),
  centang rencana, laporan jalur di scratchpad. Commit.
