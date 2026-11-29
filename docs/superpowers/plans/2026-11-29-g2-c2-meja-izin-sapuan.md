# G2-C2 Antrean meja dari izin + alat uji peran — Rencana Rinci

> **For agentic workers:** kerjakan tugas demi tugas, TDD (uji merah di kode lama → implementasi → hijau). Commit per tugas
> dengan awalan `[G2-c2-meja-izin-sapuan] Tn …`. Tanpa subagen, tanpa push, tanpa merge. Sapuan penuh (`audit_sales_roles_ux.py`
> terhadap server) dan gate dijalankan lead; jalur ini hanya menjalankan bagian statis sapuan dan uji unit/`tests_mem`/jest.

**Goal:** (3c) antrean Meja Keuangan dan Meja Admin Sales disaring **di server** memakai satu tabel antrean → izin; pintu
meja = memegang salah satu izin antrean di dalamnya (M43 b); "boleh putus / boleh pratinjau" per baris ditulis server dari
izin dan Aturan Persetujuan; "Buka layar penuh" disembunyikan bila layar tujuan tidak bisa dibuka (M43 c). (3d) alat uji
peran tidak lagi "hijau palsu": semua peran bawaan tersapu, menu dihitung dari server, daftar maaf berupa data per izin
pagar yang bisa diperiksa mesin, path berparameter diketuk, penutupan impor transitif penuh, uji pengunci jest memakai
himpunan izin acak, lalu sapuan peran kustom sintetis (M47: hanya data acuan dev, dibersihkan sesudahnya).

**Architecture:** Satu modul `backend/services/desk_queue_access.py` memegang tabel `QUEUE_PERMISSIONS[meja][antrean]` =
daftar alternatif, tiap alternatif = pasangan izin yang SEMUANYA wajib (bentuk "salah satu dari … / semua dari …").
Pasangan PERTAMA tiap alternatif = izin pekerjaan antrean itu; himpunan pasangan pertama = **pintu meja** (dipakai router,
`access_modules.VIEW_ACTION_REQUIREMENTS`, dan `role_registry.HOME_CHOICES`). Pembangun meja (`work_desk_service`,
`role_desk_service`) menyaring antrean di akhir (gagal-tertutup: antrean tanpa baris tabel tidak dikirim) dan menulis
`izin` tiap antrean ke respons; layar Meja Keuangan membaca `izin` itu (tidak menulis ulang syaratnya) dan pintu dari
`view_actions` server. Sapuan peran dipecah: logika murni di `scripts/sapuan_peran_lib.py` (menu dari server, penutupan
impor, pagar sebagai data, isi path berparameter, pembangkit peran sintetis, penilaian), pengemudi tetap
`scripts/audit_sales_roles_ux.py`.

**Basis:** `55d70ba`. **Wilayah:** `backend/services/desk_queue_access.py` (baru), `work_desk_service.py`,
`role_desk_service.py`, `routers/work_desks.py`, `access_modules.py` (hanya baris meja), `role_registry.py`
(`HOME_CHOICES`/`home_allowed`), `features/finance/FinanceDesk.jsx`, `features/desks/{DeskRowDetail,deskPanels,
roleDeskActions,RoleDesk}`, `features/sales_admin/{DeskQueueCard,SalesAdminDesk}`, `features/documents/preview/
DocPreviewModal.jsx`, `config/roles.js` (satu pembaca `view_actions`), `scripts/audit_sales_roles_ux.py`,
`scripts/sapuan_peran_lib.py` (baru), uji baru `backend/tests_mem/test_G2C2_*`, `frontend/src/features/__tests__/mejaG2C2*`.
Tidak disentuh: izin "putus sendiri" / jumlah pemegang izin (G2-C1), redaktor nominal (G3-C), meja dirakit dari izin
(G3-A), `deploy/`, `middleware/`, gate RFID.

## Spec (sumber)

`docs/audit/permintaan-pemilik-2026-11-29/12_gap_meja_izin_visibilitas.md` — IZ-01, IZ-02 (inti), IZ-04 & IZ-06 (bagian
"boleh putus/pratinjau per baris"), DP-03 ("Buka layar penuh"), SW-01…SW-06, SW-08; `06_asumsi_nama_peran.md` §6 Fase 2
butir D1 (hanya penyaringan server + pintu; perakitan meja penuh = G3-A); `00_RINGKASAN_GAP.md` §(d) langkah 3c–3d.
Keputusan: M43 (a antrean kasir di Meja Saya = G3-A; b ya; c disembunyikan), M47 (pemeriksaan sintetis hanya dev,
dibersihkan), M7 (konteks: izin per aksi — tidak dikerjakan di sini).

## Global Constraints

- Wewenang hanya dari izin (`02_STANDAR.md` §3 Z1/Z2). Tidak ada `role ==`, `role_in`, kategori peran baru untuk
  memutuskan boleh/tidak. Tabel antrean berisi pasangan izin, bukan nama peran.
- Tidak ada izin baru dan tidak ada kunci pengaturan baru (tabel antrean → izin adalah pemetaan wewenang, bukan nilai
  bisnis; Admin mengaturnya lewat izin peran).
- Bawaan = perilaku hari ini untuk peran yang memegang pintu lama, **kecuali** antrean yang memang tidak boleh terlihat
  (itulah IZ-02). Perbedaan per peran bawaan ditulis di uji dan laporan.
- Impor statis `RoleDesk.jsx`/`roleDeskActions.js` tidak bertambah (dikunci `mejaG3SapuanPagar.test.js` + sapuan).
- Uji hemat: `tests_mem` berkas terkait (`-n 0`), jest terarah. `mejaG3SapuanPagar.test.js` tetap hijau.
- Sapuan sintetis (SW-08) hanya pada data acuan dev, dibungkus `run_with_restore`; tidak pernah VPS (M47).

## Review Focus

1. Saringan server gagal-tertutup: setiap antrean Meja Keuangan/Admin Sales punya baris tabel; antrean tanpa baris tidak
   dikirim; uji pagar memeriksa id antrean nyata dari pembangun meja.
2. Pintu meja: router, menu (`view_actions`), halaman awal, dan layar membaca himpunan yang SAMA dari tabel.
3. Pintu yang melebar (Sales bawaan kini lolos `GET /finance/desk` dengan antrean kwitansinya) tidak membuka data milik
   orang lain: baris tunai & CBD ikut cakupan pemilik untuk peran bercakupan terbatas.
4. Total antrean (`ap_overdue`, `advance_liability`) hanya bila antrean sumbernya terlihat.
5. Sapuan: penilaian memaafkan 403 hanya bila pagar tertutup bagi peran itu; baris maaf usang memerah.

## Cek ulang di HEAD (`55d70ba`)

| Butir | Status | Bukti |
|---|---|---|
| IZ-01 | berlaku | `routers/work_desks.py:248` `payment_variance.decide`; `access_modules.py:887-889`; `FinanceDesk.jsx:198` |
| IZ-02 | berlaku | `work_desk_service.finance_desk` hanya `lapor_bayar` & `mutasi_berkode` disaring; `sales_admin_desk` tanpa saringan |
| IZ-04 | berlaku | `po_acc`/`retur_acc`/`harga_khusus` tanpa pemeriksa jenjang; layar `can(CAN_DECIDE)` saja |
| IZ-06 | berlaku | hanya `queue:desain_bebas` dikecualikan tangan (`deskPanels.js`) |
| DP-03 | berlaku | `DeskRowDetail` menggambar "Buka layar penuh" tanpa `canOpen`; `DocPreviewModal` idem |
| SW-01 | berlaku | `AKUN` 7 peran (`audit_sales_roles_ux.py:86-95`); matriks 13 |
| SW-02 | berlaku | `visible_views` statis dari `roles:` + `ROLE_NAV` |
| SW-03 | berlaku | `TERGATED_DI_KODE` kunci (layar, path); 10 baris `purchasing` beralasan `user.role === 'finance'` |
| SW-04 | berlaku | path `${` dilewati (`paths_for_files`) |
| SW-05 | berlaku | `closure(files, depth=2)` |
| SW-06 | berlaku | empat himpunan izin tulisan tangan (`mejaG3SapuanPagar.test.js:64-74`) |
| G1-C | sudah | `owner_clause`, antrean `count` tanpa uang, aksi baris menurut izin (`42d4556..903b3f1`) — dipertahankan |

## Peta dampak

| Fitur lain yang membaca/menulis data yang sama | Ikut berubah / diuji |
|---|---|
| Meja Saya (`/desks/me`, `role_desk_service.QUEUE_PERMISSIONS`) | tabel dipindah ke modul bersama; perilaku sama (uji lama `test_G1C_T5/T6` + uji baru per antrean) |
| Menu & tab hub (`view_actions` → `roles.accessBlocks`; `nav_allowed_for_perms`) | `finance-desk(-pantau)` dari pintu; modul Akuntansi ikut membuka tab Meja Keuangan (hub `finance-tower` sudah di modulnya) |
| Halaman awal (`role_registry.HOME_CHOICES`, editor Sifat peran) | `requires` boleh daftar (salah satu); pilihan Meja Keuangan dari pintu |
| Pratinjau peran / `nav_added_for` (PR-T6) | uji PR-T6 terkait dijalankan |
| HP (`MobileSalesAdminDesk`, `lb8MejaHp`) | memakai respons yang sama; uji jest HP dijalankan |
| Pusat Persetujuan (pemeriksa `can_decide`) | dipakai ulang, tidak diubah |
| Pratinjau dokumen (`DeskDocPanel`, `docPreviewRegistry`) | `can_preview=false` → panel umum |
| Sapuan `audit_sales_roles_ux.py`, `gate.sh`, `03_LINGKUNGAN_UJI.md` | skrip diperluas; `--self-test` bertambah kasus; lead menjalankan sapuan penuh |
| Uji pengunci `mejaG3SapuanPagar.test.js` | tidak diubah; uji sifat baru di sampingnya |

## Task 1: Satu tabel antrean → izin + saringan server Meja Keuangan & Meja Admin Sales (IZ-02)

**Files:** `backend/services/desk_queue_access.py` (baru), `backend/services/work_desk_service.py`,
`backend/services/role_desk_service.py`, `backend/routers/work_desks.py`, `backend/tests_mem/test_G2C2_T1_saring_antrean.py`.

**Interfaces:** `QUEUE_PERMISSIONS: Dict[str, Dict[str, List[Tuple[Tuple[str,str],...]]]]`;
`boleh_antrean(meja, qid, perms) -> bool` (gagal-tertutup; `[]` = selalu); `saring(meja, queues, perms) -> queues` (+ `izin`);
`pintu(meja) -> List[Tuple[str,str]]`. `finance_desk(actor, scope, ids, perms=None)`, `sales_admin_desk(…, perms=None)`.

- [ ] Uji merah: peran kustom Tanpa Acuan `tax_invoice.create` + `payment_variance.decide` → `/finance/desk` hanya antrean
  berizin (tidak ada `uang_masuk`, `retur_putus_nilai`, `opname_kas_jatuh_tempo`, `lpj…`); `totals` tanpa `ap_overdue`/
  `advance_liability`; Admin Sales kustom `order.confirm` tanpa `sales_return.view` → tidak ada `retur`; setiap id antrean
  yang dibangun ada di tabel; peran bawaan finance/manager/admin/sales_admin: himpunan antrean sama dengan sebelum.
- [ ] Implementasi tabel + saringan di akhir pembangun meja; `izin` per antrean; totals bersyarat.
- [ ] Meja Saya memakai tabel bersama (`"me"`), `giliran_saya` = selalu.
- [ ] Hijau + `test_G1C_T1/T5/T6` tetap hijau. Commit.

## Task 2: Pintu meja dari tabel (IZ-01, M43 b)

**Files:** `routers/work_desks.py`, `access_modules.py`, `role_registry.py`, `services/work_desk_service.py` (cakupan
pemilik baris tunai/CBD), `frontend/src/config/roles.js`, `frontend/src/features/finance/FinanceDesk.jsx`,
`backend/tests_mem/test_G2C2_T2_pintu_meja.py`, `frontend/src/features/__tests__/mejaG2C2Pintu.test.js`.

- [ ] Uji merah: Tanpa Acuan `tax_invoice.create` saja → `GET /finance/desk` 200 dengan `siap_faktur_pajak`; `/auth/me`
  `view_actions["finance-desk"]` memuat pasangan itu; menu peran memuat `finance-desk`; `home_allowed("finance-desk")` benar;
  tanpa satu pun izin antrean → 403 pesan manusia. Sales bawaan → 200 hanya antrean kwitansi/LPJ, baris tunai/CBD hanya
  pesanan miliknya. Jest: `pakaiDesk` dari `view_actions`; antrean ber-`izin` server dipercaya (tanpa `queueIzin`).
- [ ] Implementasi. Hijau. Commit.

## Task 3: "Boleh putus / boleh pratinjau" per baris (IZ-04, IZ-06)

**Files:** `services/role_desk_service.py`, `frontend/src/features/desks/{roleDeskActions.js,deskPanels.js}`,
`backend/tests_mem/test_G2C2_T3_baris_boleh.py`, `frontend/src/features/__tests__/mejaG2C2Baris.test.js`.

- [ ] Uji merah: `po_acc`/`retur_acc`/`harga_khusus`/`so_acc` membawa `can_decide` dari pemeriksa Pusat Persetujuan
  (`approval_policy_service.can_decide`, jenjang PO `_po_policy_level`); pemegang `purchase_order.approve` di luar baris
  jenjang → `can_decide=false`; baris SO/permintaan desain bukan milik pelaku bercakupan terbatas → `can_preview=false`.
  Jest: `can_decide=false` → tidak ada dialog putus; `can_preview=false` → panel umum (tanpa panggilan pratinjau).
- [ ] Implementasi (tanpa impor baru di `roleDeskActions.js`). Hijau + `mejaG3SapuanPagar` hijau. Commit.

## Task 4: "Buka layar penuh" hanya ke layar yang bisa dibuka (DP-03, M43 c)

**Files:** `features/desks/DeskRowDetail.jsx`, `features/sales_admin/{DeskQueueCard,SalesAdminDesk}.jsx`,
`features/finance/FinanceDesk.jsx`, `features/desks/RoleDesk.jsx`, `features/documents/preview/DocPreviewModal.jsx`,
`frontend/src/features/__tests__/mejaG2C2BukaPenuh.test.js`.

- [ ] Uji merah: di dalam `AppNavProvider` peran yang tidak bisa membuka layar tujuan → tombol tidak ada; yang bisa → ada;
  di luar penyedia perilaku lama. Implementasi (`canOpenFull`). Hijau. Commit.

## Task 5: SW-01 semua peran bawaan tersapu

**Files:** `scripts/sapuan_peran_lib.py` (baru), `scripts/audit_sales_roles_ux.py`, `backend/tests_mem/test_G2C2_T5_sapuan_akun.py`.

- [ ] Uji merah: `rencana_akun(peran_bawaan, akun_seed)` memuat 13 peran matriks; peran tanpa akun seed → ditandai
  "akun sementara" (M47); peran tak dikenal di `AKUN` lama tidak hilang. Implementasi: `AKUN` diturunkan dari
  `DEFAULT_PERMISSIONS` + akun seed (`GET /api/users`), akun sementara via `POST /api/users` di dalam `run_with_restore`,
  gagal → merah. Hijau. Commit.

## Task 6: SW-02 menu dari server

- [ ] Uji merah: `menu_dari_server(...)` meniru `roleCanSee` + `accessBlocks` (hidden_views, view_resources, view_actions)
  + menu modul peran kustom; Sales bawaan dengan `view_actions` meja → `finance-desk` tidak terlihat; peran kustom Tanpa
  Acuan berizin `tax_invoice.create` → `finance-desk` terlihat. Implementasi + pengemudi memakai `/auth/me` & `/api/roles`.
  Hijau. Commit.

## Task 7: SW-03 pagar sebagai data per izin + pemeriksa baris usang

- [ ] Uji merah: baris maaf `{pagar, alamat, cari, alasan}`; maaf hanya bila peran TIDAK memegang semua `pagar`; baris
  yang `alamat`-nya hilang atau tidak lagi memuat `cari` → usang (merah); baris `purchasing` beralasan nama peran diganti
  pagar izin nyata; `--periksa-pagar` (statis) dijalankan dan hasilnya dicatat. Hijau. Commit.

## Task 8: SW-04 path berparameter + SW-05 penutupan transitif

- [ ] Uji merah: `closure` transitif penuh dengan daftar infrastruktur dikecualikan (rantai `RoleDesk → … → bodies/*`
  tercakup); `isi_contoh(templat, contoh)` mengganti `*` dengan id contoh dari jawaban daftar peran itu sendiri; path
  tanpa contoh dilaporkan "tak teruji", bukan hijau. Hitung statis per layar sebelum/sesudah dicatat. Hijau. Commit.

## Task 9: SW-06 uji jest berbasis sifat + peta endpoint → izin

- [ ] `--ekspor-peta` menulis `frontend/src/features/__tests__/data/petaEndpointIzin.json` dari `perm_to_endpoints`;
  pytest memeriksa berkas itu tidak basi. Jest: generator izin acak bernih (seed tercatat) merender `RoleDesk`,
  `SalesAdminDesk`, `FinanceDesk`; mock menjawab 403 menurut peta; lulus bila nol panggilan berjawab 403 dan nol
  `ErrorNotice`. `mejaG3SapuanPagar` tidak diubah. Commit.

## Task 10: SW-08 sapuan peran kustom sintetis

- [ ] Uji merah: `bangkitkan_peran(modul, seed, n)` deterministik, memuat (a) satu modul per tingkat, (b) semua kecuali
  satu, (c) subset acak 3–8, (d) sifat acak, (e) Tanpa Acuan/Manajer Kosong; penilaian: 403 pada layar terlihat = merah
  kecuali pagar tertutup. Pengemudi `--sintetis --seed N` (dev saja, `run_with_restore`, akun/peran sementara). Uji
  `tests_mem` menjalankan pembangkit + menu server di aplikasi tiruan untuk dua peran. Commit.

## Task 11: Dokumen

- [ ] `CODEBASE_MAP.md` (modul baru), `scripts/INDEX.md` (sapuan), laporan jalur di scratchpad. Commit.
