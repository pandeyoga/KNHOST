# Hasil — Retur QC dua tahap (pemeriksaan awal → putusan → Finance → kiriman → QC Rancamalang → klaim)

Rencana: `docs/superpowers/plans/2026-12-16-retur-qc-dua-tahap.md` · Spec: `docs/superpowers/specs/2026-12-16-retur-qc-dua-tahap-design.md`
(keputusan bisnis pemilik 16 Des 2026 RQ-1…RQ-6, RQ-3a…RQ-3g; rancangan teknis = keputusan perancang §14) · Dikerjakan 16–17 Des
2026 di cabang `worktree-agent-a81b8354cd2254eb9` (dasar `0fca9768` = `main` saat mulai), commit `d3fb09c5..` `[RQC-T1…T14]`.
**Belum digabung ke `main`, belum di-push, belum di produksi.** Review lintas topik sesudah gabung (review akhir satu cabang
dilewati atas instruksi pengendali). Yang merah ditulis merah.

## 1. Ringkasan untuk pemilik

* Alur baru retur sesuai keputusan 16 Des sudah ada di kode, **tetapi mati sampai pemilik menyalakannya**
  (`returns.alur_dua_tahap`, bawaan mati — §7 langkah 2). Selama mati, semua retur baru tetap alur lama.
  1. Sales memeriksa retur di HP di toko atau gudang terdekat: pindai QR roll (atau ketik), foto wajib, cek hangtag/label,
     perkiraan sisa panjang bila dipotong pelanggan. Roll yang tidak pernah dikirim ke toko itu ditolak **tanpa menyebut toko lain**.
  2. Yang memutus boleh retur = pemegang izin (bawaan Admin, Manajer, Finance), bukan sales. Roll bertanda (hangtag/label hilang)
     butuh centang "Sudah saya periksa" + catatan. Perkiraan panjang bisa diubah pemutus (ada riwayat).
  3. Finance memproses uang pelanggan **langsung sesudah disetujui**, tanpa menunggu QC Bandung (izin baru `sales_return.post`).
     Angka = panjang Surat Jalan / perkiraan disetujui; **hasil QC tidak mengubah angka pelanggan**.
  4. Barang retur **bernilai sejak nota kredit**: roll yang sudah di gudang KN masuk Persediaan; roll yang masih di jalan masuk
     akun baru **1-1320 Persediaan Retur Dalam Perjalanan**, pindah ke Persediaan saat roll dipindai tiba, atau dibebankan bila
     "Tandai hilang".
  5. Pemegang barang tercatat sejak "diambil dari pelanggan" (sales / armada KN / ekspedisi) + **tanda terima** cetak/WA.
  6. **Kiriman ke Rancamalang** (`KRT-`): satu kiriman banyak retur, biaya dibagi per roll; ongkir retur beralasan pelanggan
     (kode baru `salah_pesan`) dipotong dari pengembalian, sisanya antre "Ongkir retur perlu ditagih".
  7. QC Rancamalang lewat SPK QC retur yang ada (hanya roll yang sudah di area QC), lalu **Terapkan nasib** per roll: koreksi
     panjang, masuk stok + penurunan nilai grade B/BS, potong, atau buang. Kesalahan pelanggan dicatat di kartu pelanggan.
  8. Cacat dari pemasok/makloon → **draf klaim** `KRP-` (+ bagian ongkir KN) yang diperiksa Finance lalu diteruskan lewat retur beli
     yang ada atau manual.
* Retur lama (dibuat sebelum sakelar menyala) **tetap alur lama sampai selesai** (M1/M6, diuji); endpoint lama menolak retur qc2
  dengan `ALUR_QC2_JALUR_LAIN` dan menunjuk langkah penggantinya.
* Uji: lihat §3 (`tests_mem` penuh sekali, jest terkait sekali) dan §4 (gate sekali). Ringkas: `tests_mem` penuh dijalankan **sekali,
  sebelum** commit perbaikan `39c5c6c5`: 5830 lulus / 31 gagal = 25 lama + 5 suku hitungan uji akibat RQC + 1 uji bergantung tanggal
  yang juga gagal di dasar; RQC 123/123. Kelima suku hitungan diperbaiki di `39c5c6c5` dan **hanya berkasnya** (`test_KPT5b`,
  `test_PRT9`) serta berkas RQC terdampak (`test_RQC1/3/6/9`) yang diulang — lulus; `tests_mem` penuh **tidak diulang** sesudah
  perbaikan, jadi "0 merah baru dari cabang" belum dibuktikan oleh satu jalan penuh (lihat §13). Jest terkait 194/194; gate: 5
  pelanggaran baru dari cabang (1 terdeteksi pembanding + 4 dari pemeriksaan manual) **diperbaiki**, sisa merah lama/lingkungan.
* **Sebelum deploy, baca §7 (langkah rilis wajib) dan §10 (titik keputusan pemilik).**

## 2. Commit per tugas

| Tugas | Isi | Commit |
|---|---|---|
| T1 | Penanda `flow="qc2"`, tabel transisi qc2, pemeriksaan awal (lookup roll, buat per pesanan, foto, ajukan) | `d3fb09c5`, perbaikan `879c4e3b` |
| T2 | Putusan boleh retur (tanda hangtag/label, perkiraan disetujui, `approval_ack`) + jalur lama ditutup untuk qc2 (`ALUR_QC2_JALUR_LAIN`) | `33256bd1` |
| T3 | Pemegang barang, perjalanan qc2, tahap barang (`goods_stage`, INV-RQC-01), tanda terima | `d69d5e77`, perbaikan `8aa3c17e` |
| T4 | Finance qc2: izin `sales_return.post` + migrasi, nilai barang sejak nota kredit, akun transit 1-1320 | `183ab6b1`, perbaikan `323f2f2f` |
| T5 | Pendaratan nilai transit saat tiba, pindah gudang roll bernilai, Tandai hilang, pembalikan qc2, INV-RQC-02 | `6842730d`, perbaikan `8bb57c18` |
| T6 | Kiriman ke Rancamalang (`return_manifests`, `KRT-`), biaya dibagi per roll, penanggung ongkir, potong dari pengembalian, `salah_pesan` | `67043bc9`, perbaikan `4d429c3c` |
| T7 | QC Rancamalang lewat SPK QC retur: gerbang area QC, usulan nasib & penyebab, tutup tanpa ubah status | `0e23baf3`, perbaikan `d28aa3c5` |
| T8 | Terapkan nasib (koreksi panjang, stok + impairment, potong, buang) + temuan pelanggan | `cf329029`, perbaikan `b841fc69` |
| T9 | Draf klaim pemasok/makloon (`return_supplier_claims`, `KRP-`) + bagian ongkir KN | `891ee376` |
| T10 | Meja Keuangan & Gudang, notifikasi giliran, tampilan operator untuk qc2 | `eb19c015`, perbaikan `3b930a6a` |
| T11 | HP sales: pemeriksaan awal, ambil barang, tanda terima | `17b39088`, perbaikan `f4b46216` |
| T12 | Web: persetujuan qc2, Finance qc2, tahap barang, temuan di kartu pelanggan | `a529509b`, perbaikan `690e2dd5` |
| T13 | Web: tab Kiriman ke Rancamalang, nasib barang dari SPK QC, tab Klaim Pemasok | `cd4a6bc2`, perbaikan `ca68d38e`, `d1b9ee62` |
| T14 | Dokumen, peta izin & fixture dibangkitkan ulang, uji penuh, gate, berkas ini | `39c5c6c5` (perbaikan merah baru), dokumen + berkas ini: commit `[RQC-T14] Dokumen + hasil retur QC dua tahap` |

Modul baru (backend): `return_qc2_flow`, `return_qc2_precheck`, `return_qc2_approval`, `return_custody_service`,
`return_qc2_stock`, `return_qc2_transit`, `return_manifest_service`, `return_manifest_trip`, `return_manifest_cost`,
`return_qc2_ongkir`, `return_qc2_bandung`, `return_qc2_nasib`, `return_qc2_nasib_baca`, `return_supplier_claim_service`,
`return_qc2_desk`, `return_qc2_migrasi`; router `sales_returns_qc2`, `return_manifests`, `return_claims`. Koleksi baru:
`return_transit_values`, `return_manifests`, `return_roll_fates`, `return_supplier_claims`, `customer_return_findings`
(ENTITY_REGISTRY, `verify_contract.CANONICAL_COLLECTIONS`). Layar baru: `features/sales/mobile/returns/*` (HP),
`features/sales/returns/*` (persetujuan, tahap barang, nasib, kiriman, klaim), `CustomerReturnFindings`, `Qc2FateFields`.

## 3. Hasil uji

Log dan JUnit di folder kerja pelaksana (tidak di-commit). Semua di kontainer topik ini (`kn-retur-uji`, `kn-retur-fe`), sendirian,
berurutan (tidak bersamaan).

### 3.1 `tests_mem` penuh (sekali)

* Perintah: `docker exec -w /app kn-retur-uji python -m pytest backend/tests_mem -n 0 -q --junitxml=/tmp/rqc_full.xml -p no:cacheprovider`
  sesudah menyalin `backend`, `scripts`, `frontend` (tanpa `node_modules`) dari pohon `d1b9ee62` + perubahan T14 yang belum di-commit
  (suku `RQC_KUNCI` KFT1, peta & fixture dibangkitkan ulang).
* Hasil: **5830 lulus, 31 gagal**, 3 dilewati, 3 xfail, 2393,7 dtk (39 mnt 53 dtk); 5867 tes (garis dasar `main` 15 Des: 5739).
  Tes RQC: **123 lulus, 0 gagal** (17 berkas `test_RQC1…10_*`).
* Dibandingkan per tes dengan JUnit garis dasar (`.superpowers/sdd/2026-12-13-pelanggan-toko-tahap2/fixwave_tests_mem_full.xml`,
  `main` 15 Des, 25 gagal):
  * **25 gagal lama** — persis daftar garis dasar, semuanya masih gagal: `G3C_FX_I4` U1 (1), `G4E_T6` lewat tenggat (1), `G6A_T8` (11),
    `G6A_T9` (4), `G6C_T8` U4 (1), `KB3_1` U13 (1), `PYT3_aturan_hitung` (3), `PYT3_setara` (2), `TZ17` (1). Tidak ada yang sembuh.
  * **6 gagal baru** (tidak di garis dasar):
    * **5 akibat cabang ini — diperbaiki di T14** (suku hitungan uji yang belum mengenal tambahan RQC; tidak ada perubahan kode
      produksi), lalu hanya berkas itu yang diulang: `test_KPT5b_pengaturan` (U14 izin, daftar lengkap) — jenis nomor `krt` + `krp`
      → `RQC_JENIS = 2`; `test_PRT9_izin_bawaan` U01 (izin efektif bawaan: `sales_return.post` Admin/Manajer/Finance →
      blok `RQC_DEFAULT_PAIRS`), U06 & U15 (butir migrasi ke-28 `rqc:izin-proses-uang-retur` → `JUMLAH_MIGRASI += 1`).
      Ulang: `test_KPT5b_pengaturan` + `test_PRT9_izin_bawaan` **lulus semua** (bersama `test_PMT2` sekali jalan: 53 lulus, 1 gagal = PMT2 di bawah).
    * **1 bukan dari cabang ini**: `test_PMT2_instruksi_bayar::test_PMT2_token_rekening_bank_dari_rekening_tujuan` — **gagal juga pada
      dasar `0fca9768`** (salinan `git archive 0fca9768` di `/tmp/base` kontainer: 1 gagal, 22 lulus). Sebab: pesanan uji ditolak 409
      `CREDIT_BLOCKED` "Ada tagihan telat 15 hari (batas 14 hari)" — data uji bertanggal jam sungguhan sehingga kini lewat batas
      telat (uji bergantung tanggal). Tidak disentuh (bukan wilayah rencana ini); dicatat untuk pemilik uji PM-T2.
  * Merah baru yang diketahui sebelum uji penuh dan sudah diperbaiki di T14 sebelum uji penuh: `test_KFT1_izin_pengaturan::test_U04`
    (+3 kunci pengaturan RQC, `RQC_KUNCI`), `test_G2C2_T5_sapuan_alat::test_SW06…` dan `test_G3A_T6_panel_403::test_peta_endpoint_izin_tidak_basi`
    (peta endpoint dibangkitkan ulang) — ketiganya **lulus** di uji penuh.
* Kesimpulan: uji penuh (sebelum `39c5c6c5`) menemukan 5 merah dari cabang, semuanya suku hitungan uji; sesudah perbaikan di
  `39c5c6c5` hanya berkas itu yang diulang dan lulus, ditambah berkas uji yang tersentuh perbaikan gate (§4): `test_RQC1` +
  `test_RQC3` + `test_RQC6_*` + `test_RQC9` **52 lulus**. Satu kegagalan baru bergantung tanggal (bukan dari cabang). `tests_mem`
  penuh **tidak** diulang sesudah perbaikan (aturan uji hemat: sekali); satu jalan penuh dijadwalkan sesudah penggabungan (§13).

### 3.2 Jest terkait (sekali)

* Perintah: `yarn test --watchAll=false --maxWorkers=1 "rqc|sales/mobile|approvals|inspections|crm|returnPerRoll|deskReturnQueue|f11LayarOperatorView|uatV3ReturnsOps|fe0809ReturnForm|mejaG2C2SapuanSifat|navAccess|serverAccessReach|roleReach|viewAliases"`
  di `kn-retur-fe` sesudah menyalin `frontend`.
* Hasil: **19 suite lulus dari 19, 194 tes lulus dari 194**, 14,9 dtk. Suite: `rqcHpPemeriksaan`, `rqcHpTandaTerima`, `rqcWebPutusan`,
  `rqcWebKirimanNasibKlaim`, `returnPerRoll`, `deskReturnQueue`, `f11LayarOperatorView`, `uatV3ReturnsOps`, `fe0809ReturnForm`,
  `mejaG2C2SapuanSifat`, `navAccess`, `serverAccessReach` (dengan fixture izin baru), `roleReach`, `viewAliases`, dan lima suite `crm`.
  Pola `sales/mobile`, `approvals`, `inspections` tidak mencocokkan berkas uji mana pun (tidak ada folder `__tests__` di sana; layar
  itu diuji lewat `rqcHp*`/`rqcWeb*`).

### 3.3 Uji terarah per tugas (dari laporan tugas; angka akhir sesudah putaran perbaikan)

| Tugas | Uji tugas (akhir) | Regresi terarah yang dicatat |
|---|---|---|
| T1 | `test_RQC1_pemeriksaan_awal` 13 lulus (+ R0 7) | `test_R0_*` |
| T2 | `test_RQC2_putusan` 8 lulus | RQC1+RQC2+KP/KF terkait 27 lulus |
| T3 | `test_RQC3_pemegang` 13 lulus; RQC1–3 34 lulus | perjalanan/meja/indeks 80 lulus; PK33/PK32/PK14 84 lulus |
| T4 | `test_RQC4_finance` + `_transit_sekali` 13 lulus | 146 lulus (PK32/PK33/PK37 dll.); `KB3_1_U13` merah = garis dasar |
| T5 | `test_RQC5_*` 15 lulus | 41 + 99 + 181 lulus |
| T6 | `test_RQC6_kiriman_ongkir{,_b,_c}` 18 lulus | 247 lulus, 1 gagal = `KB3_1_U13` (garis dasar, dibuktikan di HEAD) |
| T7 | `test_RQC7_qc_rancamalang` 12 lulus | 107 lulus (uji SPK/inspeksi) |
| T8 | `test_RQC8_nasib_barang{,_b,_c}` 14 lulus | 106 lulus (cutloss/impairment/karantina) |
| T9 | `test_RQC9_klaim` 8 lulus | 49 + 67 lulus |
| T10 | `test_RQC10_meja` 9 lulus; RQC1–10 123 lulus | 69 berkas meja: 672 lulus, 3 gagal (juga gagal di HEAD tanpa perubahan) |
| T11 | jest `rqcHp` 2 suite / 16 tes | `mobile|Mobile|uatV3MobileSales` 4 suite / 27 tes |
| T12 | jest `rqcWebPutusan` 11/11 | 42 suite / 425 tes (pengimpor layar yang diubah) |
| T13 | jest `rqcWebKirimanNasibKlaim` 8/8 | 16 suite / 244 tes; penjaga `verify_page_tabs`, `verify_list_export`, `verify_money_idempotency`, `verify_role_gate_ui`, `verify_view_aliases`, `verify_access_catalog_nav`, `verify_role_gate_api` PASS |

Penjaga statik yang dijalankan per tugas (laporan tugas): `verify_atomic_claim` (s.d. 193 cek, 0 pelanggaran; entri `REVIEWED` RQC),
`verify_posting_coverage`, `verify_akun_kas_satu_pintu` (896 cek), `verify_permission_checked` (810 cek), `verify_config_text`
(4242 cek), `verify_config_convention` (1815 cek), `verify_party_journal` (172 cek), `verify_money_idempotency`, `verify_derived_fields`,
`verify_desk_targets` (43 target), `verify_error_notice`, `verify_blocking_dialogs`, `verify_contract --all` — semua PASS pada
tugasnya. Hasil akhir seluruh penjaga = gate §4.

## 4. Gate statik `bash scripts/gate.sh --quick`

Dijalankan **sekali**, sendirian, di `kn-retur-uji` (`-w /app`; seluruh pohon kerja disalin tanpa `node_modules`/`.git`), pohon
`d1b9ee62` + perubahan T14 yang belum di-commit saat itu (dokumen, peta, fixture, suku `RQC_KUNCI`/`RQC_JENIS`/`RQC_DEFAULT_PAIRS`):
**exit 1, 188 dtk**, 16 gate merah, 69 butir lulus. Kontainer ini **tanpa MongoDB dan tanpa `git`** (berbeda dengan kontainer
backend dev yang dipakai PLB) — dua merah di bawah murni artefak lingkungan itu.

* **Pembanding pelanggaran** (`python3 scripts/blueprint/bandingkan_pelanggaran_gate.py docs/blueprint/garis-dasar-gate/2026-11-15_gate_ci.log <log>`):
  **HASIL: ADA PELANGGARAN BARU — 1**: `guard:config_fallback` `return_qc2_precheck.py` `returns.pemeriksaan_foto_min_per_roll`
  (cadangan `or 0` ≠ bawaan registry 1). Sisanya lebih baik dari garis dasar (mis. `auth_coverage` 26 → 7, `entity_label` 2 → 1,
  `approval_queues` 10 → 0, `page_tabs` 1 → 0).
* **Titik buta pembanding** (bagian SELF-TEST dilewati; `ux_audit` memakai butir "●", bukan "✗") — diperiksa manual dengan mencari
  berkas RQC di log: **4 pelanggaran baru lagi dari cabang ini**: `guard:warehouse_scope` — `return_manifests.py::receive_manifest`
  memakai gudang kiriman tanpa `assert_usable` (garis dasar 8 endpoint, kini 9); `ux_audit --strict` — `CustomerReturnFindings.jsx`
  (E1 tabel tanpa keadaan memuat), `ReturnManifestCost.jsx` (E2 tanpa penanganan kosong), `MobileReturnPrecheck.jsx` (E4 `<select>`
  bawaan).
* **Kelima pelanggaran baru diperbaiki** di commit `39c5c6c5` (lihat §3.1) dan **penjaganya saja** dijalankan ulang (gate tidak
  diulang): `verify_config_fallback.py` **PASS** (209 cek, 0 pelanggaran); `audit_warehouse_scope.py` **8** endpoint tanpa pagar
  (= garis dasar; `receive_manifest` kini berpagar, 25 endpoint berpagar); `ux_audit.py --strict` **ERROR 24** (27 − 3; tidak ada
  berkas RQC). Uji ulang berkas terdampak: `test_RQC1` + `test_RQC3` + `test_RQC6_*` + `test_RQC9` **52 lulus**; jest
  `rqc|Customer360|uatV3MobileSales` **5 suite / 40 tes lulus**.
* Gate merah sisanya — **lama / bukan dari cabang ini** (pembanding: tidak ada pelanggaran baru di dalamnya; berkas RQC tidak
  disebut):
  * juga merah di garis dasar / di hasil PLB Tahap 2: `audit_i18n_id` (104 temuan di 59 berkas; yang menyebut berkas retur =
    `return_roll_settlement_service` "Refund tunai ke pelanggan" dan `return_timeline_service`, keduanya sudah ada di garis dasar),
    `guard:auth_coverage` (7), `guard:create_modal` (5, berkas lama), `guard:entity_label` (1), `guard:numeric_bounds` (5 HARD, skema
    lama; field RQC `ack_*`/`roll_qty_overrides`/`cut_from`/`cut_to` tidak disebut), `guard:ref_unlink` (`ar_receipt_service`),
    `guard:to_list_bound` + SELF-TEST, `guard:warehouse_scope SELF-TEST` (8 endpoint lama), `ux_audit --strict` (24 berkas lama),
    `validate_compliance` (satu kegagalan: `kb3Opname.test.js` 819 baris), `config_wiring` + SELF-TEST (`kode:aset.piutang_pelepasan`
    dari G6-C; ketiga kunci RQC `OK`);
  * artefak lingkungan kontainer: `guard:codebase_map SELF-TEST` (`gen_codebase_map.py --stdout` butuh `git`) dan
    `audit_entity_isolation SELF-TEST` (menulis ke MongoDB `localhost` yang tidak ada di `kn-retur-uji` — traceback di `insert_one`).
* `guard:codebase_map` (INV-DOC-01) sendiri **lulus**; `CODEBASE_MAP.md` lalu dibangkitkan ulang sesudah commit perbaikan (cap `39c5c6c5`).
* Penjaga yang relevan dengan spec §13 **lulus**: `guard:atomic_claim` (+ SELF-TEST), `guard:posting_coverage`, `guard:akun_kas_satu_pintu`,
  `guard:cash_single_door`, `guard:permission_checked`, `guard:role_gate_api`, `guard:config_convention`, `guard:config_text`,
  `guard:config_entity`, `guard:money_idempotency`, `guard:page_tabs` (INV-UI-12/13/14), `guard:list_export`, `guard:party_journal`,
  `guard:desk_targets`, `guard:error_notice`, `config_key_index`, `check_nav_map`.

## 5. Integritas data & kontrak

* `python scripts/verify_contract.py --all` (statik): **CONTRACT OK**, tidak ada koleksi terlarang. Lima koleksi baru
  (`return_transit_values`, `return_manifests`, `return_roll_fates`, `return_supplier_claims`, `customer_return_findings`) ada di
  `CANONICAL_COLLECTIONS` dan **tidak** muncul di daftar INFO "koleksi tidak dikenal" (41 butir INFO lama, tidak ada yang RQC).
* `python scripts/verify_data_integrity.py --only INV-RQC,INV-GL,INV-BAL` — butuh DB hidup; dijalankan baca-saja dari `kn-retur-uji`
  ke **DB dev** `test_database` (`MONGO_URL=mongodb://host.docker.internal:27017`). DB dev diisi kode `main` (tanpa sakelar qc2,
  jadi tanpa retur qc2) — INV-RQC di sini hanya membuktikan pemeriksanya berjalan dan hijau pada data tanpa qc2; perilaku qc2 dibuktikan
  uji `tests_mem` (INV-RQC-01/02 dipanggil di uji RQC3–RQC8 dan RQC10, semuanya lulus).
  * **PASS 13 · FAIL 1 · WARN 4.** INV-RQC-01 PASS, INV-RQC-02 PASS, GL seimbang (270 jurnal, trial balance 3 buku), INV-GL-DUP-01,
    INV-CASH-02, INV-AR-02, INV-GL-REV-01/02 PASS, INV-BAL-01 PASS (31 saldo).
  * **FAIL INV-BAL-02: `ent_ksc` Δ 3.996.000** (piutang terkirim ≠ saldo akun piutang) — **angka yang sama persis** dengan hasil
    PLB Tahap 2 (13 Des) pada DB dev yang sama, sebelum cabang ini; cabang ini tidak pernah menulis ke DB dev. Bukan dari RQC.
  * WARN (lama, data dev): selisih persediaan `ent_ksc` Δ 376.200 (INV-GL-DRIFT), 8 pesanan tanpa jurnal HPP, INV-AR-03 Δ 3.996.000,
    1 saldo basi pelanggan uji `TEST_D4_c_…`.
* Pemeriksaan pasca-deploy sesungguhnya (INV-RQC-01/02 pada data qc2 nyata) = §7 langkah 5.

## 6. Peta & fixture yang dibangkitkan ulang di T14

* `frontend/src/features/__tests__/data/petaEndpointIzin.json` — `python scripts/audit_sales_roles_ux.py --ekspor-peta …` di
  kontainer `kn-retur-uji` (808 endpoint). `test_G3A_T6_panel_403` + `test_G2C2_T5_sapuan_alat` + `test_KFT1_izin_pengaturan`: **29 lulus**.
* `frontend/src/config/__tests__/fixtures/access_builtin_fixture.json` dan `access_nav_fixture.json` — generator repo
  `backend/tests/fe03_access_fixture.py` (tanpa DB; membaca `access_modules` + `permissions_config`) dijalankan di kontainer:
  `sales_return.post` untuk Admin/Manajer/Finance, `finance-desk*` menerima `sales_return.post`, menu `return-manifests`
  (`wms.scan` | `sales_return.update`) dan `return-claims` (`sales_return.view`). `backend/tests/test_fe03_access_catalog.py --noconftest`: **6 lulus**.
* `CODEBASE_MAP.md` — `PYTHONUTF8=1 python scripts/gen_codebase_map.py` (diubah ke LF; cap `39c5c6c5`): 209 router, 2185 endpoint,
  550 service, 241 koleksi.
* Merah baru dari cabang yang diperbaiki di T14 sebelum uji penuh: `test_KFT1_izin_pengaturan::test_U04` — suku hitungan `RQC_KUNCI = 3`
  (`returns.alur_dua_tahap`, `returns.pemeriksaan_foto_min_per_roll`, `returns.ongkir_pelanggan_potong_retur`; berizin
  `sales_return.policy`, jadi U02 `settings.manage` tetap).

## 7. LANGKAH RILIS WAJIB

Urutan; masing-masing **atas izin pemilik per tindakan** (produksi = titik henti).

1. **Deploy** cabang ini (sesudah digabung ke `main` dan direview lintas topik) — izin per tindakan (`backup.sh` → `update.sh`).
   Saat backend pertama start, bootstrap menjalankan otomatis dan idempoten (M4): bagan akun **1-1320** "Persediaan Retur Dalam
   Perjalanan" (`seed_default_coa`, hanya tambah), alasan keluhan `salah_pesan` ke master global yang sudah berisi
   (`rqc:alasan-salah-pesan`), izin `sales_return.post` ke setiap peran tersimpan pemegang `sales_return.approve`
   (`rqc:izin-proses-uang-retur`, penanda di `permission_settings.migrations_applied`), dan indeks baru (empat indeks unik wajib
   di koleksi baru + nomor `KRT-`/`KRP-` + `sales_returns (flow, goods_stage, entity_id)`; perbaikan review akhir `[RQC-FIX]`
   menambah empat indeks biasa `sales_returns (flow, ongkir_pelanggan.status | goods_return_pending | goods_counts.with_holder |
   goods_counts.at_warehouse, entity_id)` — bukan indeks unik wajib).
2. **Pusat Pengaturan → `returns.alur_dua_tahap` = nyala (lingkup global)** — Pengaturan › Penjualan › Retur & koreksi dokumen ›
   "Retur: pemeriksaan & kiriman", label "Retur baru memakai pemeriksaan dua tahap" (izin `sales_return.policy`). **Tanpa langkah
   ini retur baru tetap alur lama.** Bisa juga per PT (lingkup PT) bila ingin bertahap. Dua pengaturan lain sudah berbawaan
   keputusan pemilik: foto minimal per roll = 1, ongkir pelanggan dipotong dari nilai retur = nyala.
3. **Periksa Pemetaan Akun** (Pengaturan › Keuangan & Pajak › Pemetaan Akun): `retur.persediaan_perjalanan` (bawaan **1-1320**,
   jenis aset, terpisah dari `persediaan.persediaan`; jurnal manual ke akun ini ditolak) dan `retur.ongkir_pendapatan`
   (bawaan 4-9000 "Pendapatan penggantian ongkir" — tujuan potongan ongkir pelanggan). Sekalian lihat `retur.ongkir_perusahaan`
   (6-4500) dan `retur.ongkir_pembayaran` (lawan biaya kiriman bila Finance tidak memilih akun bayar).
4. **Periksa master alasan keluhan** (Master Data › Alasan keluhan retur): kode **`salah_pesan`** "Salah pesan (alasan pelanggan)"
   ada dan kolom **"Ongkir ditanggung"** = Pelanggan untuk kode itu; kode lain (cacat, salah kirim, kurang yard, …) = KN. Baris tanpa
   kolom dibaca KN. Sesuaikan bila ada alasan pelanggan lain.
5. **Daftar periksa pasca-deploy** (`python scripts/verify_data_integrity.py --only INV-RQC,INV-GL,INV-BAL` di kontainer
   produksi, baca-saja).
   * **Kosongkan Posting Gagal dulu** (Keuangan › Posting Gagal) sebelum membaca INV-RQC-02: ulang baris jenis Nota Kredit retur,
     "Retur Tiba di Gudang (Persediaan Dalam Perjalanan)", "Retur Hilang di Perjalanan", "Pembalik Retur Dalam Perjalanan",
     "Biaya Kiriman Retur ke Rancamalang", "Koreksi Panjang Hasil QC Retur" dan "Hapus-Buku Roll Retur Dibuang" sampai panel
     kosong. Selama jurnal nota kredit / pendaratan / penghapusan masih menunggu di panel, INV-RQC-02 **wajar merah** (saldo
     akun belum bergerak, buku pembantunya sudah) — itu bukan temuan rilis.
   * INV-RQC-02 juga menandai **setiap** baris transit `landed` ber-`value_state = valuing` (sedang dinilai). Sesaat sesudah
     pindai diterima itu normal; **baca ulang ±10 menit kemudian** — baris `valuing` yang masih ada = proses mati di tengah
     penilaian (tidak tampil di panel Posting Gagal): catat nomor retur/roll dan laporkan ke pengembang, jangan diubah tangan.
   * Sesudah dua butir di atas: **INV-RQC-01** (tahap barang tersimpan = hitungan) dan **INV-RQC-02** (Σ nilai dalam perjalanan
     `open` = saldo akun 1-1320 per PT) hijau; **rekonsiliasi persediaan** (Tutup Buku › Persediaan vs buku besar) hijau; lalu
     satu retur uji qc2 ujung ke ujung di PT percobaan bila pemilik setuju.
   * Roll qc2 yang tercatat **diterima tetapi gagal masuk stok karantina** (panel Nasib barang: "Tercatat diterima tetapi belum
     masuk stok karantina") diperbaiki dengan **pindai terima ulang roll itu di gudang yang sama** (`[RQC-FIX]` T4) — nilai dalam
     perjalanannya mendarat saat itu juga.

Catatan izin: `sales_return.post` bawaan Admin, Manajer, **Finance** (K-FIN-01); migrasi memberi juga ke peran tersimpan pemegang
`approve` (hari pertama sama). Bila pemilik ingin "boleh retur" dan "Finance" benar-benar terpisah, cabut `post` dari Manajer /
peran lain di Peran & Hak Akses (P5).

## 8. Retur lama yang masih terbuka saat rilis & tanggal mati jalur lama (M2)

* Retur yang ada saat rilis (tanpa `flow`) diselesaikan di alur lama (ACC → SPK → QC → settle, izin `approve`, karantina bernilai
  nol sampai settle). Daftar yang masih terbuka, per PT (mongosh, baca-saja):

  ```js
  db.sales_returns.find(
    {flow: {$ne: "qc2"},
     status: {$nin: ["refund_settled", "credit_settled", "nego_settled", "settled", "rejected", "cancelled"]}},
    {_id: 0, number: 1, entity_id: 1, status: 1, customer_name: 1, created_at: 1}
  ).sort({entity_id: 1, created_at: 1})
  ```
  (status akhir = `return_state.TERMINAL_STATES`.) Jalankan sebelum dan sesudah sakelar menyala; simpan hasilnya bersama catatan deploy.
* **Tanggal mati jalur lama** = saat `returns.alur_dua_tahap` nyala di **semua** PT **dan** kueri di atas menghitung **0**. Sejak
  itu unit pembersih boleh menghapus cabang alur lama (dan memindah 64 berkas uji alur lama ke alur qc2). Sampai saat itu dua alur
  hidup berdampingan (P1/P2).

## 9. Keputusan perancang yang dipakai

**Spec §14 (bisa dikoreksi pemilik):** P1 penanda `flow="qc2"` di dokumen yang sama, status = sisi pelanggan, barang di
`goods_stage` · P2 semua retur baru qc2 begitu sakelar nyala; sakelar bawaan mati, dinyalakan sebagai langkah rilis · P3 akun
1-1320 · P4 nilai roll = potret biaya SJ × qty klaim; selisih QC ke 5-9500 · P5 izin `sales_return.post` + migrasi ke pemegang
`approve` · P6 pilihan Finance qc2 = refund / store credit / tukar / diskon (tanpa cutloss & tolak) · P7 QC boleh sebelum Finance,
nasib hanya sesudah roll bernilai · P8 Tandai hilang hanya sesudah nota kredit · P9 ongkir sesudah uang diproses → antre ditagih
(nota debit manual), bukan jurnal piutang otomatis · P10 bagian ongkir KN di klaim hanya untuk roll yang diklaim · P11 sen sisa ke
retur roll terbanyak · P12 satu alasan per sesi pemeriksaan · P13 pemasok kedua / roll dibuang / makloon → teruskan manual · P14
pembalikan qc2 → `approved`, diblokir sesudah ada nasib · P15 awalan `/api/sales-returns-…` · P16 bawaan pengaturan = keputusan
pemilik · P17 roll dipotong: klaim = perkiraan, roll fisik = anak bernomor induk · P18 pihak klaim dari asal roll, tanpa asal →
`belum_diketahui`.

**Keputusan pelaksanaan (rencana):** sakelar bawaan mati (64 berkas uji lama tetap sah); pembagian akun HPP persediaan vs transit
ditetapkan di langkah stok `_apply` dan disimpan ke rencana sebelum nota dijurnal; roll di gudang dinilai pada biaya nota kredit
(`cost_override`); pendaratan dicek dua arah dengan CAS `open→landed` dan karantina `received→valued`; hasil QC dibaca per baris SPK.

**Ruling pengendali selama pelaksanaan** (ledger `.superpowers/sdd/2026-12-16-retur-qc-dua-tahap/progress.md`):
* R1–R3: suku hitungan `test_PK14` ikut tugas yang mengubah indeks unik; dunia uji T4/T5 roll R2 di pelanggan/pemegang; jenis
  nomor di `backend/doc_number_kinds.py`. R4: tulisan grade nasib `stok`/`potong` memakai semantik pelepasan karantina
  (`quarantine_release`), impairment hanya `return_grade_impairment.record` — supaya kait turun mutu topik BS tidak menurunkan dua kali.
  R5/R6: `tests_mem` penuh `-n 0` sekali di latar dengan garis dasar JUnit 15 Des (25 gagal); gate `--quick` sekali.
* T1: pesan 403 tidak menyebut nama toko yang tidak boleh diakses (anti-sasaran "nama pelanggan lain bocor").
* T4: U4 menilai rekonsiliasi dengan selisih (dunia seed `ent_ksc` sudah tidak seimbang 750.000 sebelum dunia RQC); teks 403 retur
  lama di `/roll-settlement` dikembalikan; roll Diskon yang sudah dipegang KN boleh `returned`; `sekarang` diteruskan; pemetaan
  transit bertipe aset & terpisah dari persediaan.
* T5: pindai terima fisik di **periode tertutup** tetap dicatat; roll karantina bernilai 0, baris transit tetap `open` + Posting Gagal,
  ulang memeriksa periode lalu menilai + menjurnal sekali (gerakan fisik tidak diblokir periode). `/reverse` untuk qc2 butuh
  **`sales_return.post`** (retur lama tetap `approve`).
* T6: sisa ongkir sesudah potongan tetap `terbuka` sampai penyelesaian terakhir retur, baru `perlu_ditagih`; biaya turun sesudah
  potongan → kelebihan dilaporkan `allocations[].kelebihan`, pengembalian manual; `salah_pesan` disisip ke master global hanya
  bila master sudah berisi (master kosong memakai benih yang sudah memuatnya); ulang jurnal biaya tanpa revisi basi.
* T7: `BELUM_TIBA_DI_QC`/`ROLL_TIDAK_KEMBALI` = 409 berkode (spec §12 mengalahkan "400" di rencana); isian MD Quality ikut gerbang
  qc2; SPK kedua menyegarkan tahap barang.
* T8: kunci write-off tetap `roll` (spec §7) — tabrakan dengan write-off lama yang dibalik ditunda (rantai jarang).
* T9: "Buat retur beli" menilai barang pada **nilai buku roll** lewat `create_from_sales_return` yang ada (bukan harga klaim);
  nomor/total klaim di catatan retur beli. Klaim `belum_diketahui` tanpa pemilih pihak di cabang ini (teruskan manual).
* T10: antrean ongkir & klaim butuh `post` + `view`; retur qc2 `approved` tidak masuk antrean Admin Sales "Retur menunggu proses
  dokumen" (menunggu Finance; tampil di Perlu Tindakan Finance).
* T11: kamera mengikuti kunci (kartu tanpa foto tidak bisa macet); ketikan "Roll R1" dibersihkan menjadi nomor roll.
* T12: foto per roll di dialog persetujuan; teks lokasi per roll; label meja keuangan tanpa kata internal "qc2"; uji tombol izin `post`.
* T13: "Kiriman ke Rancamalang" dan "Klaim Pemasok" menjadi **tab hub `returns-hub`** (bukan tab tingkat ketiga di dalam Retur
  Pelanggan seperti tulisan spec §10.2) — `02_STANDAR` L3 maksimum dua tingkat tab + INV-UI-14; layar HP qc2 dirapikan tanpa pola
  pil/sakelar terlarang (INV-UI-12); peringatan ESLint exhaustive-deps dihapus (build CI memperlakukan peringatan sebagai galat).

## 10. Titik keputusan pemilik (dari pelaksanaan)

1. **Roll yang retur-nya ditolak tetapi barangnya sudah ikut kiriman sampai Rancamalang** ditutup tanpa pindai terima dan tetap
   tercatat dipegang pengangkut (`with_holder`); tidak ada penerimaan stok di RCM untuk retur yang sudah berakhir. Barang fisiknya
   perlu dikembalikan ke pelanggan di luar sistem (atau putuskan alur resminya).
2. **Klaim pihak `belum_diketahui`** (roll tanpa asal PO/makloon): belum ada pemilih pihak; Finance meneruskan manual. Perlu
   keputusan apakah pemilih pihak dibuat.
3. **Retur beli dari klaim dinilai pada nilai buku roll**, bukan harga klaim (harga PO); selisih nilai nota debit disesuaikan Finance
   manual. Perlu keputusan bila nota debit harus memakai harga klaim.
4. **Sisa ongkir pelanggan** sesudah dipotong sebagian baru masuk antrean "perlu ditagih" pada penyelesaian **terakhir** retur itu
   (selama masih ada pengembalian yang bisa dipotong). Biaya kiriman yang turun sesudah dipotong → kelebihan dikembalikan manual.
5. **Pemisahan "boleh retur" vs "Finance"**: hari pertama Manajer (dan peran tersimpan pemegang `approve`) juga memegang `post` (P5).
6. **Pindai terima saat periode tertutup**: barang dicatat tiba tetapi nilainya baru pindah dari 1-1320 ke Persediaan sesudah periode
   dibuka / diulang dari Posting Gagal.
7. **Retur qc2 semua roll "Diskon" / hilang**: SPK QC retur bisa ditutup tanpa roll; `/spk` tidak bisa menerbitkan SPK baru
   sesudah retur qc2 diselesaikan (perilaku lama).
8. Spec §10.2 menulis tiga tab "PageTabs" di dalam Retur; dilaksanakan sebagai tab hub (lihat T13) — layar sama, satu tingkat lebih atas.

## 11. Yang ditunda

**Bukan sasaran spec §3** (dikerjakan terpisah bila diminta): impor file mesin QC per yard; posting otomatis klaim makloon; nota
debit/retur beli tanpa barang untuk roll dibuang; tagihan ongkir otomatis ke piutang pelanggan (Finance memakai nota debit yang
ada, ERP mengantre); pemisahan izin penyelesaian retur **alur lama** (IA-12); karung BS kiloan, regrading gudang, akun Penjualan BS,
BS dari PO/makloon (topik BS); kirim makloon, `makloon_issue_rolls`, tugas handheld C5 (topik greige).

**Minor yang ditunda dari review per tugas** (ringkas; rincian di ledger):
* **T1:** pembuatan sebagian bila SO kedua kalah `order_lock` sesudah validasi; cache `_cari` per SO tidak pernah mengena (N+2
  panggilan); `create_return(**extra)` bisa menimpa field inti; balapan sakelar antara cek dan potret `flow`; `complaint_code` ""
  diterima; cabang kelengkapan "belum dipindai"/"perkiraan belum diisi"/foto terhapus tanpa uji; docstring basi
  `sales_return_transition.py:4`; peringatan `.dict()` lama.
* **T2:** `decide_rolls` menulis sebelum `before_approve` bisa 400 (kirim ulang ditolak); kunci/ack ongkir ditulis sebelum
  `approve_return` (T6 memperlakukan kunci sah hanya bila status bukan draft/pending); pembulatan sesudah validasi (0,004 → 0);
  `flagged_rolls` tanpa nomor mengisi id; `estimate_history[].note` = catatan ack; celah uji (label_missing, banyak tanda, CAS 409).
* **T3:** penyegar tahap barang no-op tidak menaikkan `goods_rev`; kembalikan-ke-pelanggan memakai `service_cas` (bukan
  `atomic_claim`); `BarangTidakDiTempat` = ValueError (rute lama jadi 400 polos); pesan & aturan catatan 5 huruf terduplikasi;
  dokumen balikan create/reject/decide membawa `goods_counts` basi; `inv_rqc_01` menambah `sys.path` tiap panggilan.
* **T4:** GET `/roll-settlement` (view) membawa `unit_cost` di rencana (memperlebar S-10); roll dipindai tiba tetapi karantina gagal
  dibuat dianggap transit dan tak bisa mendarat; `complete()` qc2 menulis lewat `credit_note_service.settle` tanpa saga; `_hide_cost`
  di router besar; tanpa sewa `value_state=valuing` (proses mati → baris tertahan); `_value_intake` menerima "dinilai siapa pun";
  `_apply` tidak meneruskan `now` ke `apply_valuation`.
* **T5:** ulang `post_loss` dari panel tanpa kunci saga; INV-RQC-02 menandai semua baris `valuing` (bukan hanya basi) dan merah selama
  jurnal nota kredit menunggu di Posting Gagal; Diskon(dipegang) → balik → proses ulang membuat baris transit yang tak bisa mendarat
  maupun hilang; `reverse_settlement_stock` tanpa `sekarang`; roll hilang retur qc2 `approved` masih terhitung "akan datang"; pesan
  pindai `lost` alur lama menyebut "Tandai hilang"; kompensasi pendaratan bisa membatalkan nilai yang ditulis penyelesaian ulang;
  `balik_jurnal` bersamaan; ulang pembalik transit tanpa cek periode; `saga.release` tanpa token.
* **T6:** biaya turun sesudah potongan + pembalikan; jalur `gl_service.sales_return_settlement_lines` baris lama disunting (kompatibel);
  entri REVIEWED T5 terformat ulang; uji `_b` bergantung urutan; `prev_status` tak dibaca; `pembantu_rqc.py` tepat 400 baris;
  `resync_bearer` gagal sesudah tulis penanggung; sapuan akhir memindah sisa `terbuka` tanpa cek penanggung; `resync_bearer` tanpa
  klaim manifes; status akhir `receive` bisa tertahan; Diskon dibalik sesudah baris manifes ditutup; `set_cost` gagal di tengah →
  biaya tanpa jurnal aktif.
* **T7:** balapan cek nasib vs kunci baris (dengan T8); buka ulang SPK meninggalkan `qc2_summary` lama; `_claimed` terduplikasi; uji
  U6/U9 data sintetis, pengecualian `returned_to_customer` & gerbang draft/pending tanpa uji.
* **T8:** `return_grade_impairment.record` mengubah `unit_cost` sebelum menyisip dokumennya (lama); `sekarang` hanya ke cap dokumen
  nasib; `_release_fields` mencap `quarantine_release` walau grade sama; GET `/sales-returns-findings` tanpa saringan PT; tanpa uji
  koreksi "lebih"; `/cutloss` tidak ditolak untuk qc2 `approved`; potongan tersedia sebelum `post_split_values`; penolakan pasti sesudah
  `split=started` mengunci nasib; docstring `_start` basi; `PESAN_TERKUNCI` 409 tanpa kode; loop potongan cutloss gagal DB tak bisa
  dipulihkan; tabrakan kunci write-off (ruling).
* **T9:** teruskan sebagian gagal (dua kelompok PO); tidak ada cek retur beli memuat semua roll klaim; `_harga_po` memakai harga
  bruto baris PO; forward pada `draf` → 409 tanpa kode; pesan `saga_lock` basi; nomor `KRP-` terpakai per ulang DuplicateKey;
  `ongkir_amount` vs `ongkir_share` bisa bergeser; `_rp` duplikat `core_utils.rupiah`; sales berizin lihat melihat `party_name`/`po_number`.
* **T10:** konstanta terduplikasi; "qc2" tertulis di `role_desk_service`; urutan baris `updated_at` vs umur; `TURN_MAP_QC2` tidak di
  `turn_map_public`/`_turn_alerts`; indeks `sales_returns (flow, goods_stage, entity_id)` ada (RQC-T3), tetapi field yang disaring
  antrean meja `ongkir_pelanggan.status` (ongkir perlu ditagih), `goods_return_pending` (kembalikan ke pelanggan) dan
  `goods_counts.<tahap>` (cabang `$or` antrean gudang) tidak berindeks — kueri itu hanya memakai awalan `flow`; uji U5/U9 rapuh;
  pesan 403 qc2 tanpa kasus dipegang KN; `operator_timeline` tanpa penanda qc2; Meja Saya (gudang) tanpa pekerjaan qc2.
* **T11:** meta tidak termuat → form lama diam-diam; `initialOrder` selalu form lama; layar hasil menawarkan "Bawa barang sekarang"
  sesudah ambil (409); galat daftar gudang ditelan; teks foto "Foto roll (n)" vs "1/1 foto"; nomor SJ tak tampil; PhotoPicker menerima
  berkas; Ekspedisi tanpa resi; pindai ganda closure basi; kamera terbuka tetap tampil sesudah terkunci.
* **T12:** cip "Selesai: …" di samping "Uang pelanggan selesai"; `ReturnShared` menulis `flow==="qc2"` langsung; sel Barang kosong untuk
  draf; dialog penyelesaian hanya-baca memanggil pratinjau (403); panel Kompensasi/Karantina/Disposisi masih `approve` untuk qc2
  (server menutup jalur lama); celah uji (payload `handleApprove` qc2, kelompok FinanceDesk).
* **T13:** tanpa uji `view_actions` menyembunyikan tab baru; dialog klaim memuat ulang gudang tiap buka; tombol Tandai hilang untuk
  roll bernilai yang sudah berangkat (server 409); konfirmasi biaya memakai nama PT cadangan; harga klaim kosong → 0, Teruskan
  mengabaikan suntingan belum disimpan; "Kiriman baru" tidak mati di mode Semua PT; tanpa pemilih toko pelanggan / koreksi nasib di layar.

## 12. Dokumen yang diperbarui di T14

`docs/KN_32_GLOSARIUM_BAHASA_ANTARMUKA.md` §9.45 (pemeriksaan awal, Sudah saya periksa, pemegang barang, tanda terima retur,
kiriman ke Rancamalang, ongkir pelanggan, persediaan retur dalam perjalanan, uang pelanggan selesai, tahap barang, nasib barang,
temuan QC retur, draf klaim pemasok) · `ENTITY_REGISTRY.md` (field baru `sales_returns` §6.1, lima koleksi baru, master
`complaint_reasons.ongkir_ditanggung` + `salah_pesan`, kode galat §12) · `docs/KN_13_NAVIGATION_MAP.md` (tab hub Retur "Kiriman ke
Rancamalang", "Klaim Pemasok", izin `sales_return.post`) · `memory/PRD.md` · `SESSION_HANDOFF.md` · `memory/SESSION_HANDOFF.md` ·
`CODEBASE_MAP.md`, `petaEndpointIzin.json`, `access_builtin_fixture.json`, `access_nav_fixture.json` (dibangkitkan ulang) · berkas ini.
`docs/reviews/**` dan `docs/pelatihan/**` tidak disentuh.

## 13. Catatan penggabungan ke `main`

`main` sudah maju sejak dasar cabang ini (`0fca9768`): kini `5cf0cdd4` (GRG + BSK, sudah ter-deploy). Sesudah cabang ini digabung,
**ulangi / periksa ulang** di pohon gabungan (berkas turunan dibangkitkan ulang, bukan diselesaikan konflik dengan tangan):
1. `CODEBASE_MAP.md` — `PYTHONUTF8=1 python scripts/gen_codebase_map.py` (pastikan LF).
2. `frontend/src/features/settings/config/configKeyIndex.json` — `python scripts/gen_config_key_index.py` (RQC-T1 menambah tiga
   kunci `returns.*`; GRG/BSK menambah kuncinya sendiri).
3. `frontend/src/features/__tests__/data/petaEndpointIzin.json` — `python scripts/audit_sales_roles_ux.py --ekspor-peta …`, lalu
   `test_G3A_T6_panel_403` + `test_G2C2_T5_sapuan_alat`.
4. `frontend/src/config/__tests__/fixtures/access_builtin_fixture.json` + `access_nav_fixture.json` —
   `cd backend && python tests/fe03_access_fixture.py`, lalu jest `serverAccessReach` + `navAccess`.
5. Suku hitungan uji per topik (jumlahkan suku tiap topik, jangan timpa): `test_KFT1_izin_pengaturan` U04 (`RQC_KUNCI = 3`),
   `test_KPT5b_pengaturan` (`RQC_JENIS = 2`: `krt`, `krp`), `test_PRT9_izin_bawaan` (`RQC_DEFAULT_PAIRS`, `JUMLAH_MIGRASI += 1`
   untuk `rqc:izin-proses-uang-retur`), `test_PK14_indeks_wajib` (`RQC4_INDEKS` 1 + `RQC8_INDEKS` 2 + `RQC9_INDEKS` 1 = empat indeks unik wajib RQC: transit, nasib,
   temuan, klaim).
6. Interaksi dengan BS (ruling R4): tulisan grade nasib `stok`/`potong` memakai sumber `quarantine_release` (semantik pelepasan
   karantina, tanpa `grade_service.set_roll_grade`) supaya kait turun mutu topik BS di `set_roll_grade` tidak menurunkan nilai dua
   kali; impairment hanya lewat `return_grade_impairment.record`. Periksa kait BS di `main` masih melewati sumber
   `quarantine_release` dan uji `test_RQC8_nasib_barang*` tetap lulus.
7. **Satu jalan `tests_mem` penuh** di pohon gabungan (ini juga menutup celah §3.1: uji penuh cabang ini dijalankan sebelum
   perbaikan `39c5c6c5`), dibandingkan per tes dengan garis dasar `main` terbaru.
