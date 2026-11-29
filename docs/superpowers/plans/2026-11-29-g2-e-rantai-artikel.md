# G2-E Rantai artikel teratur (MK-3): benang A → greige A → PFD/PFP A → jadi A — Rencana Kerja

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rute Produk dan SPK makloon menegakkan **identitas artikel** lintas tahap, bukan hanya urutan tahap: "A yang
sama" = satu keluarga lewat **kain dasar** di master (jadi ← PFD/PFP ← greige ← benang) ditambah **kain dasar pengganti
terdaftar**; SPK mengikuti rute terdaftar artikelnya; menyimpang hanya dengan **alasan wajib + izin khusus**, tercatat di
SPK dan jejak. Produk tanpa tahap/kain dasar tidak langsung diblokir: penegakan dinyalakan per PT lewat pengaturan, MD
mendapat daftar "data rantai belum lengkap", dan Wizard memberi peringatan sebelum simpan.

**Architecture:** Satu layanan baru `services/article_chain_service.py` memegang semua aturan rantai: pembaca keluarga
(`leluhur` — penutupan transitif kain dasar + kain dasar pengganti per induk, varian boleh menimpa kain dasar utama),
pemeriksa rantai produk (dipakai rute dan SPK), pencocok rute terdaftar (urutan tahap SPK = ekor urutan tahap salah satu
rute aktif), dan daftar data belum lengkap. `product_route_service.validate` memanggilnya untuk R11–R13;
`makloon_order_service.create_makloon_order` memanggilnya untuk setiap SPK baru (API, Wizard, realisasi PR, Pesanan
Khusus), lalu menerapkan pengaturan. Kain dasar pengganti = isian baru `base_fabric_alt_template_ids` di induk produk
(master), divalidasi pembantu `base_fabric` yang sama. Tidak ada koleksi baru, jurnal, atau akun.

**Tech Stack:** FastAPI + Motor, pytest `backend/tests_mem` (mongomock, `-n 0`); React 18 (Wizard Order Makloon, Master
Produk), jest.

**Spec:** `docs/audit/permintaan-pemilik-2026-11-29/15_wip_makloon_rantai.md` §4 (N11-01…N11-04, peta dampak §4.3, usulan
§4.4, kueri §4.4-3), §7 baris MK-3 — analisis di `e116d76`, dicek ulang di BASIS `1aad73c`. Keputusan pemilik:
`docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md` §O11 (O11-1…O11-4, semua usul disetujui). Riwayat rute:
`docs/reviews/2026-11-13/hasil/MP-T1.md`, `MP-T2.md`; perubahan G1-D `e0029f6..550c4c8`
(`docs/superpowers/plans/2026-11-29-g1-d-makloon-cepat.md`).

**Cek ulang di HEAD `1aad73c`:**
- N11-01 — berlaku. `product_route_service.validate` hanya membandingkan **tahap** (R4 `:139`, R6 `:143-153`, R5 `:182`);
  kain dasar tidak dibaca; hasil langkah terakhir hanya dicek tahapnya. `plan_makloon` (`:529-547`) memakai hasil langkah
  n sebagai bahan n+1 tanpa melihat isian tersimpan, sementara layar Rute (`FamilyRoutesTab.jsx` `StepEditor`) hanya
  mengisi **bahan** langkah makloon → rute dua langkah buatan layar tidak menyebut hasil langkah 1 dan rencana SPK gagal
  ("Rute belum menyebut hasil langkah 1").
- N11-02 — berlaku. `create_makloon_order` hanya memanggil `restock_source_service.check_lines` (jalur makloon vs beli)
  dan hanya bila **bukan** dari PR (`makloon_order_service.py:694`). Bahan, tahap, dan rantai SPK boleh berbeda dari rute.
- N11-03 — berlaku. `_assert_stage_chain` (`makloon_order_service.py:301-316`) `if want and have and have != want` —
  produk tanpa tahap lolos. (Rute sudah menolak produk tanpa tahap: R6 membandingkan `""` dengan tahap master.)
- N11-04 — **tidak berlaku untuk jalur ini — bukti:** `makloon.contract_mode` sudah pengaturan (`config_catalog_ops.py:447`,
  off/warn/block); menyalakannya keputusan pemilik di Pusat Pengaturan tanpa kode (usulan §4.4 butir 4). Tidak diubah.

## Keputusan rancangan (dari §O11 + `00_ATURAN_EKSEKUSI.md` §4.1)

| # | Butir | Pilihan | Dasar |
|---|---|---|---|
| D1 | "A yang sama" | Keluarga = induk hasil + **leluhur** (kain dasar utama induk/varian + kain dasar pengganti induk, transitif) | O11-1 |
| D2 | Greige → beberapa jadi; jadi → greige pengganti | Banyak induk boleh menunjuk satu kain dasar (sudah); pengganti = isian master baru **Kain dasar pengganti** di induk | O11-2 "asal terdaftar di master" |
| D3 | SPK menyimpang | Mode `block`: wajib alasan + izin baru `makloon_order.deviate_route`; dicatat `chain_check.deviation`, linimasa SPK, jejak audit | O11-3 |
| D4 | Data lama belum lengkap | Pengaturan `makloon.rantai_artikel` bawaan `off` (= hari ini); daftar "Data rantai artikel" untuk MD; Wizard memberi peringatan | O11-4, §4.1 |
| D5 | Produk tanpa tahap (N11-03) | Pengaturan terpisah `makloon.tolak_produk_tanpa_tahap` bawaan mati (= hari ini); menyala → SPK ditolak, tanpa jalan pintas (tahap cukup diisi MD) | §4.1, N11-03 |
| D6 | "Mengikuti rute" | Urutan tahap makloon SPK = ekor urutan tahap rute aktif artikel itu (SPK boleh mulai dari tengah rute, mis. dari greige di stok); bahan diperiksa lewat keluarga (D1), bukan SKU persis | O11-2 (pengganti terdaftar boleh) |
| D7 | Mitra berbeda dari rute | Dicatat sebagai keterangan di `chain_check`, **bukan** penyimpangan | §4.1 (paling tidak membatasi); O11-3 menyebut bahan |
| D8 | Mode `warn` | Pemeriksaan berjalan, temuan jadi peringatan SPK + tercatat; tidak menolak, alasan tidak diwajibkan | masa peralihan sebelum `block` |

Arti mode `makloon.rantai_artikel` (enum, global → PT):

| Nilai | Rute Produk (R11–R13) | SPK baru |
|---|---|---|
| `off` "Tidak diperiksa (cara lama)" | seperti hari ini (R11 hanya melengkapi isian kosong) | seperti hari ini |
| `warn` "Periksa dan beri peringatan" | tersimpan + `warnings` di jawaban | tersimpan + peringatan + `chain_check` |
| `block` "Menyimpang wajib alasan dan izin" | ditolak 400 | temuan → 409 tanpa alasan; 403 tanpa izin; 200 + tercatat bila keduanya ada |

## Global Constraints

- Bahasa Indonesia untuk pesan, komentar, commit; LF; tidak ada nama model di berkas.
- Wewenang hanya dari izin (`has_permission(actor, "makloon_order", "deviate_route")`), tidak dari nama peran; layar
  memakai `canCurrent`. Nilai aturan = pengaturan registri dengan bawaan perilaku hari ini.
- Tidak ada jurnal, akun, koleksi baru. Data nyata: hanya skrip mode lapor (H3).
- Wilayah: `product_route_service.py`, `routers/product_routes.py`, `makloon_order_service.py` (create + pembantu
  rantai), `routers/makloon_orders.py`, `pr_sourcing_service.realize_to_makloon` (satu argumen), `base_fabric.py`,
  `product_template_service.py`, `schemas.py` (dua isian induk), `config_catalog_ops.py` (dua kunci), izin
  (`permissions_config.py`, `access_modules.py`), layar Wizard/Master Produk/Alat data master. **Tidak** menyentuh layar
  laporan/pemantauan makloon (jalur G2-F), rumus susut (G5-D), tenggat (G4-D).
- Uji hemat: berkas uji baru + tetangga dekat (`test_MPT1`, `test_MPT2`, `test_MPT3`, `test_MK0`, `test_KFT1`,
  `test_PRT9`, registri izin/pengaturan), `-n 0`.

## Review Focus

- Bawaan `off`/mati: tidak ada uji lama yang berubah perilakunya (selain registri kunci/izin).
- Keluarga transitif: greige B untuk jadi A ditolak walau greige B dan greige A dari benang yang sama.
- Semua pembuat SPK lewat satu pemeriksaan (API, realisasi PR, Pesanan Khusus); izin dibaca dari aktor, bukan peran.
- SPK dari rencana rute (G1-D `plan_makloon`) lolos `block` tanpa penyimpangan.

## Peta dampak

| Fitur / data | Status | Perubahan | Uji |
|---|---|---|---|
| Rute Produk: `validate` (buat/ubah), tab Rute | ikut berubah | R11 lengkapi isian hasil/bahan kosong + tolak beda; R12 keluarga; R13 hasil akhir milik artikel; `warnings` di jawaban; tab menampilkan peringatan | T2-U1…U6 |
| Pembuat rute awal `backend/scripts/mpt1_rute_awal.py` | cukup diverifikasi | `RouteError` dari R11–R13 = usulan dilewati (bukan galat skrip) | T2-U7 |
| R&D → makloon `ensure_rnd_makloon_route` (MP-T3) | cukup diverifikasi | Bahan = varian kain dasar → lolos R12; bila tidak lolos, sudah ada jalur "tanpa bahan" | T2-U8 + `test_MPT3` |
| `ensure_rnd_purchase_route` | cukup diverifikasi | Langkah beli hasil = produk itu sendiri → lolos R13 | `test_MPT1` U10 |
| Wizard SPK (`MakloonWizard.jsx`) | ikut berubah | Ringkasan memanggil `POST /makloon-orders/chain-check`; kotak "Rantai artikel" + isian alasan + petunjuk izin | T5 jest |
| `create_makloon_order` (API `POST /makloon-orders`) | ikut berubah | Pemeriksaan rantai, penegakan mode, `chain_check`, linimasa `route_deviation`, audit `makloon_route_deviation`; `tolak_produk_tanpa_tahap` | T3-U1…U9 |
| Realisasi PR → SPK (`realize_to_makloon`, Wizard dari PR) | ikut berubah | Meneruskan izin aktor; alasan dari payload Wizard | T3-U10 |
| Pesanan Khusus realisasi otomatis (`special_order_fulfillment._realize_mko`) | cukup diverifikasi | Lewat `realize_to_makloon` (aktor yang sama); payload rencana rute = lolos | T3-U10 |
| Rencana dari rute (`plan_makloon`, G1-D) + prefill PR | cukup diverifikasi (+ membaik) | R11 melengkapi hasil langkah n → rencana rute buatan layar kini siap; payload membawa `route_id` (sudah) → pencocok memakai rute itu | T2-U2, T3-U4 |
| Estimasi maju/mundur (`step_forward_estimate`, `estimate_step_preview`) | tidak terdampak | — | `test_MK0` tetap |
| `check_lines` jalur makloon vs beli (MP-T1 b) | tidak terdampak | Tetap; alasan `route_reason` yang sama dipakai | `test_MPT1` U11 |
| Master Produk: induk (kain dasar pengganti), tab Informasi | ikut berubah | Isian `base_fabric_alt_template_ids` + potret nama; validasi sama dengan kain dasar | T1-U4, U5; jest |
| Varian (`product_variant_service`) | tidak terdampak | Pengganti dibaca dari induk (satu sumber); kain dasar utama varian tetap menimpa | T1-U6 |
| Alat data master › "Data rantai artikel" (baru, alat di menu yang ada) | ikut berubah | Daftar produk tanpa tahap, induk tanpa kain dasar, artikel tanpa rute, rute tidak sesuai kain dasar | T4-U2, U3; jest |
| Laporan/pemantauan makloon, Mitra 360, akan datang | tidak terdampak (jalur G2-F) | `chain_check` field baru di SPK, tidak dibaca laporan | — |
| Silsilah lot, label posisi | tidak terdampak | — | — |
| Data nyata | ikut berubah (lapor saja, H3) | Skrip `scripts/cek_data_2026_11_29_mk3_rantai_artikel.py`: hitungan per PT + SPK berjalan yang akan melanggar | T4-U4 |
| Visibilitas nominal | tidak terdampak | Tidak ada isian uang | — |

---

### Task 1: Fondasi — dua pengaturan, izin menyimpang, kain dasar pengganti, pembaca keluarga

**Files:** `backend/config_catalog_ops.py`, `backend/permissions_config.py`, `backend/access_modules.py`,
`backend/schemas.py`, `backend/services/base_fabric.py`, `backend/services/product_template_service.py`,
`backend/services/article_chain_service.py` (baru), `backend/tests_mem/test_G2E_rantai_artikel.py` (baru),
`backend/tests_mem/test_KFT1_izin_pengaturan.py` (+2 kunci), `backend/tests_mem/test_PRT9_izin_bawaan.py` (+1 izin).

**Interfaces:**
- Kunci `makloon.rantai_artikel` (enum off|warn|block, bawaan `off`, global → PT, izin `makloon.configure`, risk high,
  requires_reason) dan `makloon.tolak_produk_tanpa_tahap` (bool, bawaan `False`).
- Izin `makloon_order.deviate_route` "Menyimpang dari rute artikel (alasan wajib)" — Admin, Manajer.
- `base_fabric.alt_snapshot(ids, *, exclude_id, main_id) -> {"base_fabric_alt_template_ids": [...], "base_fabric_alts": [{template_id, name, sku_prefix}]}`.
- `article_chain_service.mode(entity_id)`, `tolak_tanpa_tahap(entity_id)`, `leluhur(template_id, product=None) -> {"ids": set, "filled": bool}`.

- [x] U1 MERAH: kunci baru terdaftar, bawaan `off`/`False`; tulis global → terbaca; lapisan PT hanya PT itu; nilai tak sah → 400.
- [x] U2 MERAH: izin `deviate_route` dikenal katalog; Tanpa Acuan dengan izin itu memegangnya; admin & manajer bawaan.
- [x] U3 MERAH: `leluhur` jadi A → {PFD A, greige A, benang} transitif; greige pengganti ikut; siklus tidak berulang.
- [x] U4 MERAH: induk menyimpan kain dasar pengganti (nama terpotret); diri sendiri / kain dasar utama / diarsip → 400.
- [x] U5: ubah induk tanpa isian pengganti tidak menghapus yang sudah ada; `[]` mengosongkan.
- [x] U6: kain dasar utama varian menimpa induk; pengganti tetap dari induk.
- [x] Implementasi → HIJAU; tetangga `test_KFT1`, `test_PRT9`, registri. Commit `[G2-e-rantai-artikel] T1 …`.

### Task 2: Rute Produk — R11 bersambung, R12 sekeluarga, R13 hasil milik artikel

**Files:** `backend/services/product_route_service.py`, `backend/services/article_chain_service.py`,
`backend/routers/product_routes.py` (jawaban `warnings`), `backend/tests_mem/test_G2E_rantai_artikel.py`.

**Interfaces:**
- `validate(...)` tetap mengembalikan langkah; tambahan `validate_with_warnings(...) -> (steps, warnings)` dipakai `create`
  /`update`; dokumen jawaban memuat `warnings` (tidak disimpan).
- `article_chain_service.periksa_rute(template, target, steps, entity_id) -> List[temuan]`.

- [x] U1 MERAH: `block` — rute jadi A (kain dasar PFD A) dengan bahan langkah 1 greige B → 400 "bukan kain dasar…".
- [x] U2 MERAH: R11 — langkah 1 tanpa hasil + langkah 2 berbahan P → hasil langkah 1 terisi P (semua mode); rencana rute siap.
- [x] U3 MERAH: R11 — hasil langkah 1 ≠ bahan langkah 2 → `block` 400; `warn` 200 + peringatan; `off` 200 tanpa peringatan.
- [x] U4 MERAH: R13 — hasil langkah terakhir dari artikel lain → `block` 400.
- [x] U5: greige pengganti terdaftar → 200 di `block`; greige B dari benang yang sama tetap 400.
- [x] U6: kain dasar belum diisi → R12 tidak menolak (data belum lengkap masuk daftar MD, Task 4).
- [x] U7: pembuat rute awal di `block` — usulan yang tidak lolos dilewati, tidak galat.
- [x] U8: R&D → mitra makloon di `block`: bahan varian kain dasar → rute lahir dengan bahan.
- [x] Implementasi → HIJAU; tetangga `test_MPT1`, `test_MPT2`, `test_MPT3`. Commit.

### Task 3: SPK — ikut rute terdaftar & keluarga; menyimpang = alasan + izin, tercatat

**Files:** `backend/services/article_chain_service.py`, `backend/services/makloon_order_service.py`,
`backend/routers/makloon_orders.py`, `backend/services/pr_sourcing_service.py` (izin aktor), `backend/schemas_makloon.py`
(`route_id`), `backend/tests_mem/test_G2E_rantai_artikel.py`.

**Interfaces:**
- `create_makloon_order(payload, *, entity_id, actor_name, can_deviate=False)`.
- `article_chain_service.periksa_spk(steps, *, final_pid, entity_id, route_id="") -> {"findings", "info", "route", ...}`.
- SPK: `chain_check = {mode, checked_at, route_id, route_name, findings[], info[], deviation: {reason, by, at} | None}`;
  linimasa `route_deviation`; audit `makloon_route_deviation`.
- Pesan 409 menyebut temuan + "tulis alasan"; 403 memakai `denied_message` (tanpa kode izin).

- [x] U1 MERAH: `block` — SPK greige B → jadi A tanpa alasan → 409 (temuan disebut).
- [x] U2 MERAH: `block` + alasan, aktor tanpa izin (Manajer Kosong + makloon_order.create) → 403.
- [x] U3 MERAH: `block` + alasan + izin (Tanpa Acuan: makloon_order.create + deviate_route) → 200; `chain_check.deviation`, linimasa, audit.
- [x] U4 MERAH: SPK dari `plan-from-route` di `block` → 200 tanpa temuan; SPK mulai dari tengah rute (PFD di stok) → 200.
- [x] U5 MERAH: `warn` → 200 + peringatan + `chain_check.findings`; `off` → tanpa `chain_check` (sama hari ini).
- [x] U6: artikel tanpa rute di PT → temuan "belum punya rute"; urutan tahap lain dari rute → "tidak sama dengan rute".
- [x] U7: pengganti terdaftar → tanpa temuan; mitra berbeda dari rute → keterangan saja, bukan penyimpangan.
- [x] U8 MERAH: `tolak_produk_tanpa_tahap` menyala → bahan tanpa tahap 400; mati → lolos (hari ini).
- [x] U9: PT lain tidak ikut (`block` hanya di PT A).
- [x] U10: realisasi PR (`realize-makloon`) meneruskan izin & alasan dari payload Wizard.
- [x] Implementasi → HIJAU; tetangga `test_MPT2`, `test_MK0`, `test_MPT4b`, `test_MPT5c`. Commit.

### Task 4: Pratinjau Wizard, daftar data belum lengkap, skrip lapor (H3)

**Files:** `backend/routers/makloon_orders.py` (`POST /makloon-orders/chain-check`), `backend/routers/product_routes.py`
(`GET /product-routes/chain-gaps`), `backend/services/article_chain_service.py` (`data_belum_lengkap`),
`backend/services/makloon_order_service.py` (normalisasi langkah payload), `scripts/cek_data_2026_11_29_mk3_rantai_artikel.py`
(baru), `backend/tests_mem/test_G2E_rantai_artikel.py`.

**Interfaces:**
- `POST /api/makloon-orders/chain-check` (izin `makloon_order.create`) — bentuk payload SPK → `{mode, findings, info,
  route, needs_reason, needs_permission, can_deviate}` tanpa menulis.
- `GET /api/product-routes/chain-gaps?kind=&q=&limit=&offset=` (izin `product.view`) — `{kinds:[{kind,label,count}],
  kind, items, total}`; kind ∈ `tanpa_tahap`, `tanpa_kain_dasar`, `tanpa_rute`, `rute_tidak_sesuai`.
- Skrip: `async def lapor(db=None, entity_id="") -> dict` (per PT: empat hitungan + SPK berjalan dengan temuan).

- [x] U1 MERAH: chain-check payload greige B → temuan + `needs_reason`; tidak menulis SPK.
- [x] U2 MERAH: chain-gaps menghitung produk tanpa tahap, induk tanpa kain dasar (dibuat lewat makloon), artikel tanpa rute, rute tidak sesuai; berhalaman + total.
- [x] U3: chain-gaps butuh `product.view` (Tanpa Acuan 200, Manajer Kosong 403).
- [x] U4: skrip lapor menghitung fixture dan SPK `draft/in_process/partially_received` yang melanggar; tidak menulis.
- [x] Implementasi → HIJAU. Commit.

### Task 5: Layar

**Files:** `frontend/src/features/purchasing/makloon/MakloonWizard.jsx`, `frontend/src/features/catalog/FamilyForm.jsx`,
`frontend/src/features/catalog/FamilyInfoTab.jsx`, `frontend/src/features/catalog/MasterDataTools.jsx`,
`frontend/src/features/catalog/ChainGapsPanel.jsx` (baru), `frontend/src/features/catalog/CatalogWorkspace.jsx` (buka
artikel dari daftar), `frontend/src/features/catalog/FamilyRoutesTab.jsx` (peringatan simpan), uji jest baru.

- [x] Wizard ringkasan: kotak "Rantai artikel" (temuan, rute yang cocok, keterangan mitra); `block` + temuan → isian alasan
  di ringkasan + petunjuk izin bila tidak punya; `warn` → peringatan. Jest MERAH → HIJAU.
- [x] Induk produk: "Kain dasar pengganti" (tambah/hapus) di bagian Kain dasar; tab Informasi menampilkan daftar.
- [x] Alat data master › "Data rantai artikel": dropdown jenis, jumlah, baris + "Buka artikel". Jest.
- [x] Tab Rute: peringatan dari jawaban simpan tampil di catatan.
- [x] Penjaga `verify_ui_standard.py`, `verify_entity_label.py`, `verify_custom_modals`: tidak ada baris baru untuk berkas ini.
- [x] Commit.

### Task 6: Dokumen, registri, laporan

- [x] `ENTITY_REGISTRY.md` (isian induk, `makloon_orders.chain_check`), `memory/PRD.md`, glosarium `KN_32` (kain dasar
  pengganti, rantai artikel), `CODEBASE_MAP.md` (layanan baru), `configKeyIndex.json` & fixture izin frontend dibangkitkan.
- [x] Penjaga: `verify_config_text.py`, `audit_config_wiring.py` (tidak menambah merah).
- [x] Uji terkait sekali lagi pada pohon akhir; laporan scratchpad `g2/e-report.md`.

## Catatan pelaksanaan (29 Nov)

- **Urutan commit menyimpang sedikit dari tugas:** izin `makloon_order.deviate_route` masuk di commit Task 3 (bukan Task 1)
  bersama pemeriksanya — penjaga INV-PERM-01 (`verify_permission_checked`, `test_PRT5_U12`) menolak izin yang belum
  diperiksa server. Uji T1-U2 (katalog izin) ikut commit Task 3.
- **Finance ikut memegang izin menyimpang** lewat blok K-FIN-01 (Finance = Manajer); blok G2-E ditaruh di atasnya.
- **R11 melengkapi isian di semua mode** (termasuk `off`): hanya mengisi hasil/bahan yang kosong bila tahapnya cocok —
  tidak membatasi siapa pun, tetapi memperbaiki rute dua langkah buatan layar yang dulu tidak terbaca rencana SPK.
- **Pratinjau Wizard menghitung temuan di semua mode**; layar mode `off` hanya menampilkan data belum lengkap sebagai
  catatan (tidak ada yang diwajibkan).
- **Daftar Data rantai artikel tanpa PaginationBar:** penjaga G-UI-07 mewajibkan `exportSpec` (set data Pusat Export
  berbasis koleksi) untuk setiap PaginationBar, sedangkan daftar ini hasil hitungan beberapa sumber. Layar memuat 500
  baris pertama (batas satu halaman server) dan menyebut terang-terangan bila lebih, dengan saran mempersempit lewat
  cari; API tetap berhalaman (`limit`/`offset` + `total`).
- **Kotak rantai artikel Wizard dipisah** ke `MakloonChainCheck.jsx` supaya `MakloonWizard.jsx` (sudah > 500 baris
  sebelum paket ini) hanya bertambah ±26 baris.
- **Uji realisasi PR (T3-U10)** mengganti tiga fungsi reservasi bahan dengan no-op: mongomock tidak mendukung array
  filters di `material_reservation_service.transfer_to_mko` (bagian yang tidak diuji). Uji lapis A (MongoDB asli) belum
  ditulis/dijalankan.
- `CODEBASE_MAP.md` tidak dibangkitkan ulang (berkas hasil generator, penjaga `verify_codebase_map` hijau; dibangkitkan
  lead sesudah penggabungan gelombang supaya tidak bertabrakan dengan jalur lain).

