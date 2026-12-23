# Hasil — Greige keluar per yard: saran roll utuh, toleransi kirim, cek muat C5 kirim makloon (GRG)

Rencana: `docs/superpowers/plans/2026-12-16-greige-keluar-per-yard.md` · Spec:
`docs/superpowers/specs/2026-12-16-greige-keluar-per-yard-design.md` · Keputusan pemilik:
`.superpowers/sdd/2026-12-16-retur-greige-bs/konteks-keputusan.md` bagian B dan D. Dikerjakan 16–17 Des 2026 di worktree
cabang `worktree-agent-a164b18bd27aa68d3`, basis `main` `99eaa924` (GRG-T0 spec + rencana), **belum di-rebase, belum
di-merge, belum di-push, belum di produksi**. Yang merah ditulis merah.

## 1. Ringkasan untuk pemilik

* Saat mengirim bahan ke mitra makloon, ERP kini **menyarankan roll utuh** yang jumlahnya paling dekat dengan jumlah SPK
  (greige tidak dipotong; roll cadangan SPK ini dulu, lalu yang tertua). Roll tanpa tag aktif, panjang belum
  terverifikasi/kosong, atau satuan berbeda tidak disarankan dan tidak ditebak.
* Kiriman di luar **toleransi kirim** (bawaan **3 %**, per PT) **ditahan** sampai disetujui pemegang izin baru "Setujui
  kirim bahan di luar toleransi" (bawaan Admin, Manajer, Finance) dengan alasan. Berlaku untuk **semua** kiriman dari
  gudang sendiri, termasuk jalur lama "Issue ke Makloon" (lihat §7 "Perubahan perilaku sejak rilis").
* Admin menyimpan **daftar kirim** di kartu langkah Order Makloon. Handheld C5 (APK **0.3.0-lab**) mengecek muatan truk
  terhadap daftar itu: roll bukan daftar = KEMBALIKAN (merah), roll daftar yang tidak terbaca = tidak dimuat. Saat admin
  menekan "Kirim bahan sesuai cek muat", **hanya roll daftar yang terbaca alat yang dicatat keluar**. Cek muat opsional;
  bila dijalankan, hasilnya mengikat.
* Uji: `tests_mem` penuh **5772 lulus / 30 gagal** — 25 lama (persis garis dasar `main` 15 Des), 3 akibat GRG (hitungan
  kunci pengaturan; diperbaiki `86b83568`, lulus ulang), 2 karena jam/tanggal uji di luar GRG (§3.2); jest terkait **15
  suite / 127 tes lulus**; gate `--quick` **0 pelanggaran baru** sesudah satu perbaikan pagar gudang (`156161d7`; §3.4);
  `verify_contract --all` **CONTRACT OK**; tes host C5 343 lulus / 0 gagal, build + lint 0 galat.
* **Belum diuji di alat C5 fisik dan belum dilihat di peramban** — langkah pemilik di §8.

## 2. Commit per tugas

| Tugas | Isi | Commit |
|---|---|---|
| T0 | Spec + rencana (pengendali, di `main`) | `99eaa924` |
| T1 | Toleransi kirim per PT (`makloon.toleransi_kirim_pct`), izin `makloon_order.approve_issue_deviation`, penjaga di `issue_step` (409 `DI_LUAR_TOLERANSI`), field `MakloonIssueIn.deviation_reason` | `c4b65a5d` |
| T2 | Saran roll utuh (subset-sum, cadangan sendiri → FIFO) + `GET …/roll-suggestion` | `0056bccb` |
| T3 | Daftar kirim `makloon_issue_plans` (satu aktif per langkah, `rev`, setujui selisih, kirim dari daftar, sinkron saat dibaca) | `163b5639`, perbaikan review `d0a34f35` |
| T4 | Sesi cek muat makloon (`rfid_verify_sessions` kind `makloon_loading`): hasil per roll terbaca, kembalikan, tidak dimuat, manifest | `fa840af0` |
| T5 | Jenis tugas C5 `outbound_makloon` "Keluar · Makloon" tanpa memutus APK lama | `cd53f29c`, perbaikan review `e085db3f` |
| T6 | Layar web daftar kirim (saran, toleransi, hasil cek muat, setujui selisih) + baris Radio C5 "Cek muat makloon" | `0c77d935`, perbaikan review `618014b6` |
| T7 | APK C5 0.3.0-lab: Kirim makloon (kartu target vs terpindai, roll bukan daftar = KEMBALIKAN) | `aab367a5`, `025fb8d0` |
| T8 | Perbaikan uji penuh (hitungan kunci pengaturan, `configKeyIndex.json`) · perbaikan gate (pagar gudang E4.1) · dokumen + peta + hasil (berkas ini) + tes lama `backend/tests` | `86b83568`, `156161d7`, commit dokumen `[GRG-T8] Dokumen + hasil greige keluar per yard` |

Modul baru: `services/makloon_kirim_toleransi.py`, `makloon_roll_saran.py`, `makloon_daftar_kirim.py`, `makloon_cek_muat.py`,
`handheld_makloon.py`, `routers/makloon_daftar_kirim.py`; layar `MkoDaftarKirimSlot`/`Panel`/`Modal` + `makloon/daftarKirim.js`;
C5 `core/LoadTarget.java`, `LoadTargetCard.java`. Koleksi baru `makloon_issue_plans` (indeks unik wajib `uq_mip_active`);
kind sesi baru `makloon_loading`; field baru `makloon_orders.steps[].issue_deviation.persetujuan` (rincian di
`ENTITY_REGISTRY.md` bagian GRG). Berkas besar dan bersama hanya mendapat kait bertanda `# GRG`
(`makloon_order_service.py` +16 baris, `MakloonOrderDetailPanel.jsx` 489 → 492, `ScanActivity.java` 1.509 → 1.532).

## 3. Hasil uji

### 3.1 Uji terarah per tugas (dari laporan tugas, pohon tugas itu)

| Tugas | Uji | Hasil |
|---|---|---|
| T0 | garis dasar terarah (HH_radio_mode, G2F, MK0, PK37, DS2, KFIN01, PK14) · host C5 | 127 lulus · 304 lulus / 0 gagal |
| T1 | GRG1 + G2F + MK0 + PK37 + KFIN01 + PRT9 + G2fix · PRT8 | 91 lulus · 10 lulus |
| T2 | GRG2 + GRG1 + PRT8 | 32 lulus |
| T3 | GRG3 + GRG2 + GRG1 + PK14 + PRT8 · sesudah perbaikan: GRG3 15 + GRG1 14 + GRG2 12 + PRT8 10 | 55 lulus · 51 lulus |
| T4 | GRG4 + GRG3 + HH_radio_mode + GRG1 + GRG2 + PRT8 + PK33 · `verify_atomic_claim` | 132 lulus · PASS 181 cek |
| T5 | GRG5 + HH_radio_mode + DS2/4/5/6 + GRG3/4 + PRT2 + PRT8 + PK33 · sesudah perbaikan (8 berkas) | 203 lulus · 140 lulus |
| T6 | jest `mkoDaftarKirim\|handheldRadio\|phase5MakloonRolls\|makloon` · sesudah perbaikan | 12 suite / 82 · 12 suite / 83 lulus |
| T7 | host C5 `test-host.ps1` · `build-debug.ps1 -Offline -Lint` | 343 lulus / 0 gagal · BUILD SUCCESSFUL, lint 0 galat / 103 peringatan (dasar 104) |

`verify_contract.py --all` CONTRACT OK di T3, T4, T5. Audit layar T6 (`audit_create_modal` 5 lama, `audit_i18n_id` 105 lama,
`verify_ui_standard` 138) — tidak ada merah baru.

### 3.2 `tests_mem` penuh (sekali)

* Perintah: `python -m pytest backend/tests_mem -n 0 -q -p no:cacheprovider --junitxml=…` di kontainer `kn-greige-uji`
  (salinan `backend`, `scripts`, `frontend` tanpa `node_modules`), pohon kode `025fb8d0` + perbaikan tes `backend/tests` T8
  (tidak dibaca `tests_mem`) + `petaEndpointIzin.json` baru. Dijalankan 17 Des 03.51–04.33 WIB, sendirian.
* Hasil: **5772 lulus, 30 gagal, 0 galat**, 3 dilewati, 3 xfail, 2490 dtk (41 mnt 30 dtk); 5808 tes.
* Dibandingkan per id tes dengan JUnit garis dasar `main` 15 Des (`fixwave_tests_mem_full.xml` Tahap 2 pelanggan, 25 gagal):
  * **25 gagal = lama (25/25)**, persis daftar garis dasar: `G3C_FX_I4` U1, `G4E_T6` lewat tenggat, `G6A_T8` (11), `G6A_T9`
    (4), `G6C_T8` U4, `KB3_1` U13, `PYT3_aturan_hitung` (3), `PYT3_setara` (2), `TZ17`;
  * **5 gagal baru**:

    | Tes | Sebab | Tindakan |
    |---|---|---|
    | `test_KFT1_izin_pengaturan::test_U04_lihat_saja_tidak_bisa_ubah` | GRG — kunci registri ke-603 `makloon.toleransi_kirim_pct` | `GRG1_KUNCI = 1` di rumus (`86b83568`) |
    | `test_KFT4_registry::test_KFT4_U3b_aliases_dan_penempatan_kunci_baru` | GRG — kunci itu bertema "toleransi" (19 → 20) | `+ 1` + komentar (`86b83568`) |
    | `test_KFT4_registry::test_KFT4_indeks_kunci_layar_sama_dengan_skrip` | GRG — `configKeyIndex.json` belum memuat sub-judul `makloon-kirim` dan kunci baru | dibangkitkan ulang `scripts/gen_config_key_index.py` (`86b83568`) |
    | `test_G4C_T8_pembaca_hutang::test_G4C_T8_U8_rekonsiliasi_per_jenis` | **jam, bukan GRG**: fixture memakai `now_iso()[:10]` (tanggal **UTC**) sebagai jatuh tempo, umur hutang dihitung per tanggal **WIB**; uji berjalan 03.51–04.33 WIB (= 16 Des UTC) → tagihan "lewat 1 hari" (kolom 1–30), bukan "belum jatuh tempo". Garis dasar berjalan 12.22 WIB | tidak diubah (bukan wilayah GRG; sejenis `TZ17` lama) — lulus bila dijalankan 07.00–24.00 WIB |
    | `test_PMT2_instruksi_bayar::test_PMT2_token_rekening_bank_dari_rekening_tujuan` | **tanggal, bukan GRG**: fixture surat jalan bertanggal tetap `2026-11-02` (jatuh tempo `2026-12-02`); per 17 Des tagihan itu telat 15 hari > batas 14 hari → gerbang kredit 409 `CREDIT_BLOCKED` saat membuat pesanan (dilihat dengan menyisipkan sementara `assert r.status_code == 200, r.text` di salinan kontainer). 15 Des = 13 hari (lulus); mulai 17 Des selalu merah | tidak diubah (bukan wilayah GRG: pesanan/kredit) — perlu tanggal relatif di fixture (pemilik topik PM-T2) |
* Sesudah perbaikan `86b83568`, empat berkas dijalankan ulang (`test_KFT1_izin_pengaturan`, `test_KFT4_registry`,
  `test_G4C_T8_pembaca_hutang`, `test_PMT2_instruksi_bayar`): **51 lulus, 2 gagal** (dua tes jam/tanggal di atas, sebab
  sama). Jadi pada pohon akhir: **0 merah dari GRG**; 25 lama + 2 merah jam/tanggal di luar GRG.
* **Dibuktikan di kode basis:** pengendali menjalankan kedua tes jam/tanggal itu pada kode `main` `99eaa924` (`git archive
  99eaa924 backend scripts` → `/tmp/grgbase` di `kn-greige-uji`, 17 Des 2026 05.03 WIB, `-n 0`): **2 gagal** — jadi keduanya
  terbukti bukan akibat GRG (sejalan dengan kodenya: GRG tidak menyentuh `vendor_bill_service`, `ap_*`, gerbang kredit,
  maupun pesanan). Tidak diperbaiki di cabang ini (ruling R8, §4.1).

### 3.3 Jest terkait (sekali)

* Perintah: `yarn test --watchAll=false --maxWorkers=1 "makloon|mkoDaftarKirim|handheldRadio|rfid|__tests__/phase5"` di
  kontainer `kn-greige-fe` (salinan `frontend` pohon `86b83568`), sendirian, 17 Des 04.42 WIB.
* Hasil: **15 suite / 127 tes lulus, 0 gagal**, 12 dtk; tanpa `console.error`/peringatan `act`. Suite: `mkoDaftarKirim`,
  `handheldRadio`, `phase5MakloonRolls`, `fix9KunciMakloon`, `uatV3NavWarehouseMakloon`, tujuh suite `purchasing/makloon`,
  `liveRfid`, `liveRfidUlasanAkhir`, `gateMonitorPerangkat`.
* Jest penuh tidak dijalankan (uji hemat; rencana meminta jest terkait).

### 3.4 Gate `--quick` (sekali)

* Perintah: `bash scripts/gate.sh --quick` di kontainer `kn-greige-uji` (`-w /app`), sendirian, sesudah jest; salinan
  worktree utuh tanpa `node_modules`, `.git`, `.superpowers`, keluaran build C5 (pohon `86b83568` + dokumen T8 belum
  di-commit). Kontainer **tanpa MongoDB, `git`, dan `node`**. 200 dtk, exit 1. Log `gate_grg.log` di folder kerja (tidak
  di-commit); `memory/GATE_RECEIPT.*` hanya tertulis di kontainer.
* **Pembanding pelanggaran** `scripts/blueprint/bandingkan_pelanggaran_gate.py` (dijalankan di host, Python 3.13):
  terhadap garis dasar terbaru `docs/blueprint/garis-dasar-gate/2026-12-09_DS_RFID_gate_quick.log` → **"HASIL: tidak ada
  pelanggaran baru"**; juga terhadap `2026-11-15_gate_ci.log` (03 §6) dan gate `main` 15 Des (`fixwave_gate_quick.log`) →
  tidak ada pelanggaran baru.
* **Celah pembanding:** skrip itu melewati seluruh bagian berjudul `SELF-TEST`, padahal `guard:warehouse_scope SELF-TEST`
  juga menjalankan pemeriksaan kode nyata. Semua baris "✗" (termasuk SELF-TEST) dibandingkan dengan skrip kecil di folder
  kerja: satu **pelanggaran baru dari GRG** — `makloon_daftar_kirim.py::issue_plan_save_ep memakai payload gudang tetapi
  tidak memanggil assert_usable` (endpoint memanggil `assert_usable` lewat pembantu `_gudang_boleh`, penjaga statik hanya
  membaca badan endpoint). **Diperbaiki** `156161d7` (panggilan langsung, perilaku sama); `audit_warehouse_scope.py`
  dijalankan ulang sendiri → 8 endpoint (= garis dasar); GRG2 + GRG3 + GRG4 + PRT8 → **52 lulus**. Gate tidak diulang utuh.
* Gate merah (15): `guard:numeric_bounds`, `guard:auth_coverage` (7, sama), `validate_compliance` (satu: `kb3Opname.test.js`
  819 baris, lama), `guard:create_modal`, `guard:to_list_bound` + SELF-TEST, `guard:codebase_map SELF-TEST` (butuh `git`),
  `ux_audit --strict`, `config_wiring` + SELF-TEST, `guard:ref_unlink`, `audit_i18n_id` (105 temuan, sama), `guard:entity_label`,
  `guard:warehouse_scope SELF-TEST` (kode nyata 8 lama), dan `audit_entity_isolation SELF-TEST` — yang terakhir **tidak
  merah di garis dasar 9 Des; sebabnya lingkungan** (`ServerSelectionTimeoutError localhost:27017`: kontainer uji tanpa
  MongoDB; garis dasar dijalankan di kontainer dev bermongo). 14 lainnya juga merah di garis dasar 9 Des. Tidak ada gagal
  `ENOMEM`.
* `guard:codebase_map` (INV-DOC-01) lulus; sesudah perbaikan `156161d7` peta dibangkitkan ulang dan
  `verify_codebase_map.py` → PASS 5 cek.

### 3.5 Pemeriksaan lain

* `verify_contract.py --all` (kontainer, pohon `156161d7`): **CONTRACT OK**; `makloon_issue_plans` tidak muncul di "Koleksi
  tidak dikenal".
* Peta endpoint → izin: `audit_sales_roles_ux.py --ekspor-peta` → 805 endpoint GET (+2: `…/issue-plan`, `…/roll-suggestion`;
  rute POST memang tidak masuk peta GET). `test_G3A_T6_panel_403.py` + `test_G2C2_T5_sapuan_alat.py` → **15 lulus**.
* `validate_compliance.py` CHECK 8 (koleksi ⊆ `ENTITY_REGISTRY.md`): `makloon_issue_plans` tidak lagi dilaporkan; 17 PASS /
  1 FAIL (lama, di atas) / 160 WARN.
* C5 (dari T7, tidak diulang — kode C5 tidak berubah di T8): host 343 lulus / 0 gagal; build OK; lint 0 galat / 103
  peringatan.

### 3.6 Tes `backend/tests` (MongoDB/server nyata) — disesuaikan, **tidak dijalankan (butuh Mongo nyata)**

Kontainer uji tidak punya MongoDB di `localhost:27017` dan tidak ada server dev untuk worktree ini. Perubahan mekanis
mengikuti perilaku baru:

| Berkas | Perubahan | Alasan |
|---|---|---|
| `test_makloon_celup_rolls.py` (`test_issue_by_picked_rolls_qty_is_sum_and_estimate_scaled`) | `issue_step(..., can_approve_deviation=True, deviation_reason="Uji kiriman parsial")` | 75,5 dari 100 = −24,5 % (batas 97–103) → kini 409. Panggilan `issue_step` lain di berkas ini tepat rencana (40/40, 30/30, 60/60, 50/50, …) |
| `test_fix9_makloon_lock.py` (2 panggilan) | idem | 50 dari 60 (−16,67 %) dan 40 dari 60 (−33,33 %), batas 58,2–61,8. Panggilan MKO B (roll terkunci MKO A) tetap 409 dari `pick_rolls` sebelum penjaga |
| `test_p05_acceptance_acc31_33_34.py` (`test_reserve_then_partial_issue`) | body `/issue` + `"deviation_reason"` (Admin = pemegang izin) | 60 dari 100 (−40 %); di luar daftar brief, ditemukan saat menyisir |
| `test_l04_ln043_material_ledger.py` (T01) | idem | 300 dari 600 (−50 %); di luar daftar brief |
| `test_bp_PK14_indeks_wajib.py` | 46 → **52** + komentar | angka 46 sudah tertinggal 5 sebelum GRG (G6-A +2, PLG-T2, PLB-T5, PLB-T8 = 51 di `99eaa924`); GRG-T3 `uq_mip_active` +1 = 52 (dicek `len(indexes.REQUIRED_UNIQUE_INDEXES)`) |
| `test_prep_g_handheld.py` | `len(kinds) == 8` → 9 + komentar | jenis ke-9 `outbound_makloon`; alat baru belum melaporkan versi APK → jenis tampil |

Penyisiran `backend/tests` lain yang memanggil `/issue`/`issue_step`: kiriman sama dengan rencana (MPT4a/4b/MPT5 200/200,
`session3_*` 60/60, `t1_*` 60/60, `iter276`/`iter280`/`l00`/`l01` jalur jumlah = rencana) — tidak terdampak.

## 4. Keputusan pelaksana

### 4.1 Ruling pengendali (ledger)

| # | Ruling | Alasan | Biaya bila salah |
|---|---|---|---|
| R1 | `kirim` mendeteksi "lanjut aman" SEBELUM `sinkron` membatalkan: langkah bukan `pending` dan set `issued_roll_ids` = set roll yang akan dikirim → daftar `issued` tanpa kirim ulang; juga bila `issue_step` 409 karena balapan (baca ulang, bandingkan) | spec §7.3 butir 3 hanya terpenuhi bila sinkron tidak lebih dulu membatalkan | daftar yang dikirim lewat `/issue` lama dengan roll IDENTIK terbaca `issued`, bukan `cancelled` (tanpa stok bergerak) |
| R2 | cabang `checked` di `kirim` (T3) ditulis terhadap field `check` spec §8.1 | spec mengikat | rework kecil di T4 |
| R3 | `pilih_roll_utuh.roll_ids` urut kandidat (preferensi), bukan urut rekonstruksi | tes U1–U3 | tidak ada (tampilan diurut rak) |
| R4 | T8 tetap membangkitkan `CODEBASE_MAP.md` & `petaEndpointIzin.json` dan menambah blok di dokumen bersama | rencana | konflik merge dengan topik paralel (RQC/BSK) → bangkitkan ulang sesudah merge |
| R5 | tidak me-rebase ke `main` di worktree; pengendali yang merge | review gabungan sesudah merge | pengendali me-rebase sendiri |
| T1 | `periksa` sumber `daftar_kirim` memakai toleransi/bawah/atas dari potret `approval` daftar (cadangan nilai kini) | spec §6.1 "persetujuan menyimpan potret angkanya" | audit SPK memuat batas saat kirim, bukan saat setuju |
| T3 | `rev` OPSIONAL di body `…/approve` dan `…/issue`; dikirim & ≠ rev daftar → 409 `DAFTAR_KIRIM_BERUBAH`; layar selalu mengirim | KP-9 (tidak saling menimpa diam-diam), spec §7.4 tetap kompatibel | satu field opsional ekstra |
| R6 (T4) | `kembalikan` tidak kosong → `CEK_MUAT_TIDAK_BERSIH` selalu (juga simulasi); hasil tidak sah dengan `kembalikan` kosong & ada roll terbaca (luap) → teks "pindaian tidak lengkap/meluap — ulangi cek muat." | spec hanya menutup dua kasus; teks "0 roll …" menyesatkan | satu teks galat |
| T5 | U5 menyimpang dari brief: EPC asing −50 dikeluarkan SEBELUM terkirim (bukan sesudah) | spec §8.1 "aturan DS-FR4 yang sama": pengecualian atas bacaan yang sudah diterima = ditolak → with_issues, sama dengan SO | alur "keluarkan sesudah terkirim" di C5 = TIDAK BERSIH (perilaku SO yang ada) |
| T5 | `outbound_makloon` disembunyikan dari `kinds` (`/device/config`, `/me`, `/session/start`, `/tasks/summary`) bila versi APK klien DIKETAHUI < 0.3.0 (`MAKLOON_MIN_APP`) | APK 0.2.0 `preferredKind()` bisa memilih jenis tak dikenal → tab Tugas diam (spec §11 "APK lama tetap jalan") | C5 0.2.0 tidak melihat ubin makloon (memang tidak didukung) |
| T5 | urutan sumber versi: versi di permintaan → `device.handheld_app_version` → sesi operator | APK yang di-upgrade tanpa login ulang langsung melihat jenis baru | tidak ada |
| R7 (T7) | JANGAN `build-debug.ps1 -Deliver` (menimpa berkas terlacak `delivery/KN-C72-Handheld-0.1.0-lab-debug.apk`); APK disalin ke folder pengendali, tidak di-commit | rencana: APK tidak di-commit | pemilik mengambil APK dari folder pengendali (§8) |
| T8 | `test_bp_PK14_indeks_wajib.py` diisi **52** (bukan 47 seperti arahan) | angka 46 sudah tertinggal 5 indeks sebelum GRG; 47 tetap merah | konflik baris dengan topik lain yang juga menambah indeks |
| T8 | dua tes `backend/tests` lain (`test_p05_acceptance_acc31_33_34`, `test_l04_ln043_material_ledger`) ikut disesuaikan | kiriman parsial > 3 % oleh Admin tanpa alasan → kini 409 | tidak dijalankan (butuh server dev + Mongo nyata) |
| R8 | Dua merah non-GRG (`test_PMT2_instruksi_bayar::test_PMT2_token_rekening_bank_dari_rekening_tujuan`, `test_G4C_T8_pembaca_hutang::test_G4C_T8_U8_rekonsiliasi_per_jenis`) TIDAK diperbaiki di cabang GRG | keduanya gagal juga di kode `main` `99eaa924` saat ini (jam/kalender; dijalankan pengendali di basis, 2 gagal), milik topik lain; menyuntingnya di cabang paralel menambah konflik; dilaporkan ke pengendali | dua tes merah tetap sampai pemiliknya memperbaiki |

### 4.2 Keputusan pelaksana yang menyimpang dari rencana

* **T1** — SPK pembantu uji memakai tahap master `pfd` (grey → pfd), bukan `celup`: `celup` menerima kain PFD dan
  `_assert_stage_chain` menolak bahan greige. Sub-judul `makloon-kirim` disisipkan langsung sesudah `makloon-hasil` (bukan
  blok di akhir berkas) karena `SECTION_IDS` dibentuk saat impor. Kait `issue_step` 4 baris + docstring 3 baris (brief:
  "dua baris") karena baris `_tl` dibungkus. Tiga tes lama disesuaikan (`test_PRT9_izin_bawaan`, `test_MK0_T2_U2`,
  `test_G2fix_M_I3a`) karena aturan baru sengaja mengubah perilakunya.
* **T3** — deteksi "lanjut aman" (R1) juga di `sinkron`, supaya GET/batch C5 di antara `issue_step` dan penanda daftar
  tidak membatalkan daftar yang sungguh terkirim. Kode di luar spec `SPK_DIBATALKAN` (409). `setujui` tidak menaikkan `rev`
  (tulisan CAS `rev` + `status`). `issued.qty/roll_ids` dari langkah sesudah `issue_step`. Menyentuh
  `scripts/verify_contract.py` (koleksi kanonik) dan `test_PK14_indeks_wajib.py` (+1 indeks).
* **T4** — `selesai` meng-CAS `rev` juga (simpan saat `loading` di sela hitung–tulis → dihitung ulang, maks. 3 putaran).
  `mulai` tidak menaikkan `rev`. `approval` dihapus hanya bila mulai dari `checked`. Kode baru di luar spec:
  `CEK_MUAT_TIDAK_BERLAKU`, `CEK_MUAT_TIDAK_BERJALAN`, `CEK_MUAT_SEDANG_DISELESAIKAN`, `SESI_CEK_TIDAK_ADA`, `DI_LUAR_ENTITAS`.
  `scripts/guardrails/verify_atomic_claim.py` +2 baris (`REVIEWED` endpoint `check/cancel`) supaya INV-ATOMIC-01 tidak merah.
* **T5** — Selesaikan atas sesi `cancelled` = konflik `DOC_CLOSED` (SO: `already_completed`). Audit memakai kunci
  `check_id` (kunci `session*` disamarkan GN-14). Dua baris lama `handheld_tasks.py` disunting minimal (penutup dict,
  `if` → `elif`), ditandai `# GRG`. Kait di `routers/handheld.py` (perbaikan review, di luar daftar berkas). Perbaikan
  `batal_cek` T4 dikerjakan di T5.
* **T6** — kirim dari panel juga lewat `ConfirmModal`; "Kirim sekarang tanpa cek muat" hanya untuk daftar baru/`draft`;
  cip tambahan "Belum ada roll dicentang"; `rev` dan angka dialog dibekukan saat dialog dibuka (perbaikan review).
  Hasil `simulated` tidak dimatikan di layar (hanya server tahu mode simulasi PT).
* **T7** — `LiveClient.HANDHELD_TOPICS` + `makloon-orders`; layar pindai memuat ulang pada tulisan web Order Makloon mana pun
  (snapshot tanpa id SPK); dialog Selesaikan khusus makloon (tidak dimuat ≠ kotor, KP-10); teks tambahan di luar spec (kata
  status kartu, banner peringatan roll bukan daftar, sebab "0 roll terbaca"); label alasan `removed` per jenis lewat
  pembantu `reasonLabel`.
* **T8** — selain dokumen, dua perbaikan kode/tes dari uji sekali-jalan: `test_KFT1_izin_pengaturan` (`GRG1_KUNCI`),
  `test_KFT4_registry` (+1 tema toleransi) dan `configKeyIndex.json` dibangkitkan ulang (`86b83568`); endpoint simpan daftar
  kirim memanggil `assert_usable` langsung supaya penjaga E4.1 tidak mencatat pelanggaran baru (`156161d7`). Pembanding gate
  per pelanggaran dilengkapi pembandingan semua baris "✗" karena skrip resmi melewati bagian SELF-TEST (§3.4).

## 5. Yang ditunda

### 5.1 Kandidat unit lanjutan (keputusan perancang spec §12)

| KP | Yang ditunda | Kapan perlu | Perbaikan yang diusulkan |
|---|---|---|---|
| KP-3 | Daftar kirim **tidak mengunci** roll | roll daftar sering diambil SO/MKO lain sebelum kirim (kirim 409 sesudah truk dimuat) | pindahkan kunci cadangan SPK ke roll daftar (perluasan `makloon_roll_lock`) |
| KP-4 | Cek muat makloon **opsional**; `loading_check_policy` gudang tidak diterapkan | gedung tanpa gerbang mencatat roll yang tidak dimuat lewat "kirim tanpa cek muat" | satu penjaga yang membaca `loading_check_policy` di `issue_step` |
| KP-6 | Jalur "jumlah" (membelah roll) tidak ditutup untuk greige | greige masih terbelah di data bila admin memilih jalur jumlah | pengaturan `makloon.kirim_roll_utuh_tahap` (daftar tahap) |
| KP-7 | Persetujuan selisih satu orang, tanpa kontrol dua orang | penyetuju menyetujui daftar buatannya sendiri | `kontrol.makloon_selisih_kirim.*` + `potret_keputusan` |

### 5.2 Temuan kecil dari review per tugas (tidak diperbaiki)

* **Riwayat & audit:** baris `issue_deviation_approved` tampil sebelum `issued` (T1); audit router `makloon_order_issued`
  tanpa `deviation_reason`/persetujuan (tersimpan di SPK, T1); audit lanjut aman dari batal/setujui atas nama pelaku, bukan
  SISTEM (T3); audit T4 (`makloon_issue_plan_check_*`) menyimpan `session_id` sebagai `[REDACTED]` (GN-14; ganti kunci
  `check_id`, T5).
* **Celah balapan sempit:** cek `rev` di kirim ↔ `issue_step` (simpan di celah → roll lama terkirim, tercatat di riwayat/audit,
  T3); kirim tanpa `rev` → 200 untuk daftar yang disinkron jadi `issued` (T3); `batal_cek` sesi sendiri ditutup lalu mulai
  baru → 409 tanpa audit (T5); galat tak terduga sesudah klaim meninggalkan kunci saga (sama dengan cek muat SO, T4).
* **Simulasi:** cek simulasi yang meluap (`rejected_exclusions_overflow`) dengan `kembalikan` kosong lolos kirim bila mode
  simulasi PT menyala — celah sama dengan cek muat SO (T4).
* **Tampilan web:** total daftar `draft` = potret panjang saat simpan (roll dipotong sesudahnya → angka lama; kirim tetap
  409 aman, T3/T6); modal "Kirim sekarang" tidak punya kolom alasan bila server 409 `DI_LUAR_TOLERANSI` (jalan keluar: panel
  daftar tersimpan); draf yang sudah disetujui masih meminta alasan di modal; pemilih roll 300 baris vs saran 5.000 (centang
  hilang diam-diam, roll tambahan tanpa rak); alasan `IssueModal` tanpa minimum 5 huruf di klien; `issue-rolls` diambil dua
  kali saat "Tambah roll lain" (T6).
* **C5:** layar "Kirim makloon" dan Beranda memuat ulang pada setiap tulisan web Order Makloon SPK mana pun dan setiap
  tulisan `/api/handheld/` (sinyal `makloon-orders` untuk semua rute handheld, T5/T7); dialog Selesaikan memprediksi BERSIH
  saat 0 roll daftar terbaca; cincin/hero tidak beralih "selesai" sesudah `checked`; kartu tetap tampil di dokumen tertutup;
  teks "Belum mencapai batas bawah" pada hasil final; kasus luap menyebut "roll merah"; kartu cara pakai (teks spec) tidak
  menyebut "Kirim" sebelum "Selesaikan" (T7). Pesan batch `DOC_CLOSED` memakai teks umum "selesai (sesi ditutup)" juga
  untuk sesi batal (T5). `batch`/`complete`/`kind_context` tidak memeriksa versi APK (APK lama tak bisa mencapai jenis ini).
* **Uji & kebersihan kode:** celah tes (MAKS_TIDAK_DISARANKAN, seq ≠ 1, gudang kosong 400, cabang 409 balapan, ganti
  gudang, loop `rev` di `selesai`, `SESSION_NOT_FOUND/MISMATCH`, `doIssue deviation_reason`, batal daftar/cek di layar);
  banyak pembantu privat lintas modul (`dk._*`), `_galat` duplikat; `_kosong` argumen tak terpakai; `pembantu_grg.roll()`
  selalu `stage="grey"`; docstring U12 GRG5 123 kolom; `safe_lock` cadangan sendiri berjalan sebelum penjaga (perilaku lama,
  idempoten).

### 5.3 Di luar GRG, ditemukan di T8 (tidak diubah, R8)

Kedua tes pertama juga gagal di kode basis `main` `99eaa924` (dijalankan pengendali 17 Des 05.03 WIB, §3.2).

* `test_PMT2_instruksi_bayar::test_PMT2_token_rekening_bank_dari_rekening_tujuan` merah **sejak 17 Des 2026** untuk semua
  cabang: fixture bertanggal tetap (`2026-11-02`, jatuh tempo `2026-12-02`) → gerbang kredit "telat 15 hari (batas 14)".
  Perlu tanggal relatif di fixture (topik PM-T2).
* `test_G4C_T8_pembaca_hutang::U8` merah bila dijalankan 00.00–07.00 WIB (jatuh tempo memakai tanggal UTC, umur hutang
  memakai tanggal WIB) — keluarga yang sama dengan `TZ17`.
* `scripts/blueprint/bandingkan_pelanggaran_gate.py` melewati seluruh bagian `SELF-TEST`, sehingga pelanggaran baru pada
  pemeriksaan kode nyata di `guard:warehouse_scope SELF-TEST` (satu-satunya tempat daftar E4.1 dicetak) tidak terlihat.
  Usul: jangan lewati baris "✗ <berkas>::<fungsi>" di bagian SELF-TEST (perubahan alat blueprint, butuh persetujuan).
* `backend/tests/test_bp_PK14_indeks_wajib.py` tertinggal dari `tests_mem` (indeks topik G6-A/PLG/PLB tidak dihitung) —
  diisi angka sebenarnya 52 di T8.

## 6. Yang perlu diketahui sebelum deploy

1. **Urutan rilis:** server dulu, baru APK 0.3.0-lab. APK 0.2.0-lab tetap jalan tanpa perubahan (jenis baru disembunyikan
   bila alat melaporkan versi < 0.3.0); `MIN_APP_VERSION` tetap `0.1.0`.
2. **Indeks unik wajib `uq_mip_active`** dibuat saat start di koleksi baru yang kosong — mode `enforce` aman, tidak ada data
   kembar yang bisa menggagalkan start.
3. **Izin baru** `makloon_order.approve_issue_deviation` masuk sekali ke peran Admin, Manajer, Finance lewat
   `bootstrap.sync_permission_modules` (`defaults_applied`). Peran kustom tidak otomatis mendapatkannya kecuali mengikuti
   peran dasarnya.
4. **Pengaturan** `makloon.toleransi_kirim_pct` dibaca dari registri (bawaan 3) tanpa tulisan DB.
5. Topik paralel (retur `[RQC]`, BS `[BSK]`) menyunting berkas makloon dan berkas bersama yang sama: rebase sebelum merge,
   lalu bangkitkan ulang `CODEBASE_MAP.md` dan `petaEndpointIzin.json` (R4).

## 7. Perubahan perilaku sejak rilis

* **Kiriman bahan dari gudang dengan selisih > 3 % dari SPK kini butuh persetujuan Admin/Manajer/Finance** (pemegang izin
  "Setujui kirim bahan di luar toleransi"). Berlaku untuk ketiga jalur dari gudang sendiri: "Issue ke Makloon" lama (jumlah
  dengan satuan dokumen maupun pilih roll) dan daftar kirim. Kiriman parsial (ACC-34) yang kemarin lolos kini ditolak 409
  "Kiriman {qty} {satuan} selisih {±p}% dari SPK … — di luar toleransi 3% ({bawah}–{atas} …)" bagi petugas tanpa izin.
  Pemegang izin mengisi "Alasan selisih (wajib bila kiriman di luar toleransi)" (≥ 5 huruf) lalu kirim lagi; persetujuan
  tercatat di penyimpangan langkah dan Riwayat SPK. Terusan dari mitra ke mitra tidak dinilai.
* **Cara menaikkan toleransi per PT:** Pusat Pengaturan › Pembelian › **Makloon: kirim bahan** › "Batas selisih kirim bahan
  tanpa persetujuan" (0–50 %, step 0,5; izin `makloon.configure`; alasan wajib). 0 = setiap selisih perlu persetujuan.
  Angka 3 % menyimpang dari standar §2.1 (bawaan = perilaku hari ini) atas keputusan pemilik 16 Des 2026.
* **APK C5 < 0.3.0 tidak melihat jenis tugas baru** "Keluar · Makloon" (ubin "Kirim makloon"); cek muat makloon hanya dari
  APK 0.3.0-lab. Jenis tugas lama di APK lama tidak berubah. Sesudah APK 0.3.0-lab dipasang, cukup buka aplikasi (tidak
  perlu login ulang) — alat melaporkan versinya di `/device/config`.
* Kartu langkah `pending` Order Makloon mendapat tombol **"Daftar kirim roll utuh"** dan panel daftar kirim; tombol "Issue
  ke Makloon" lama tetap ada (KP-6). Galat kirim kini dibaca lewat `apiErrorText` (detail bisa berupa objek).
* Layar **Radio C5** mendapat baris "Cek muat makloon" (bawaan = baris cek muat SO: Dekat 8 / Normal 10 / Jauh 14 dBm,
  preset Dekat, asing kuat ≥ −60 dBm).
* Semua tulisan `/api/handheld/` kini juga bertopik seketika `makloon-orders` (layar web yang mendengar topik itu bisa
  memuat ulang lebih sering).

## 8. Langkah pemilik

### 8.1 Layar web di peramban (belum pernah dilihat — hanya jest + penjaga statik)

Di ERP lab/lokal dengan cabang ini terpasang, sebagai Admin lalu sebagai Admin Gudang (tanpa izin setujui):
1. Order Makloon › SPK bahan greige (yard) › kartu langkah `pending` › **Daftar kirim roll utuh**: ringkasan target & batas,
   cip status, tabel roll urut rak, kotak "Tidak disarankan ({n})", centang/lepas menghitung ulang, "Tambah roll lain".
   Periksa lebar tabel di HP dan posisi dialog konfirmasi di atas pop-up.
2. **Simpan daftar** → panel "Siap dicek di handheld"; Admin Gudang dengan daftar di luar toleransi: tombol kirim mati +
   petunjuk; Admin: **Setujui selisih** (alasan ≥ 5 huruf) → persetujuan tampil.
3. **Kirim sekarang tanpa cek muat** pada daftar lain → konfirmasi menyebut roll, qty, bahan, mitra; langkah `issued`.
4. "Issue ke Makloon" lama dengan jumlah parsial > 3 %: Admin Gudang → pesan 409 terbaca; Admin → kolom "Alasan selisih".
5. Pusat Pengaturan › Pembelian › Makloon: kirim bahan — ubah toleransi satu PT, lihat batas di pop-up ikut berubah.
6. Perangkat › **Radio C5**: baris "Cek muat makloon" tampil dengan nilai bawaan.

### 8.2 Uji alat C5

APK: `C:/Users/abc/Documents/Codex/KNHOST/.superpowers/sdd/2026-12-16-retur-greige-bs/KN-C72-Handheld-0.3.0-lab-debug.apk`
(tidak di-commit), **SHA256 `A66A67999C0C979B5427BD1B4071F630FA36423994A74D33E8EDDB5140762406`** (7.304.811 byte; build bersih
pohon `025fb8d0`; `versionCode 3`, `versionName 0.3.0-lab`; tanda tangan debug sama dengan 0.2.0-lab — bila pemasangan di
atas 0.2.0 ditolak, kosongkan antrean kirim lalu uninstall dulu).

Prasyarat: server ERP lab/lokal dengan cabang GRG; SPK celup bahan greige (yard) dengan daftar kirim ±5 roll greige
ber-tag aktif di gudang perangkat; roll ber-tag lain (bukan daftar) untuk uji asing; akun operator ber-`wms.update`.

1. **Pasang.** Kosongkan antrean kirim C5 → pasang APK 0.3.0-lab di **satu** C5; C5 lain **tetap 0.2.0-lab**. Buka aplikasi
   (tanpa login ulang). Lainnya › Diagnostik: *Aplikasi 0.3.0-lab*. Beranda: ubin **Kirim makloon** (ikon truk) dengan jumlah
   daftar terbuka. C5 0.2.0-lab: ubin itu **tidak** ada, tab Tugas tetap jalan.
2. **Radio.** ERP › Perangkat › **Radio C5**: setel baris **"Cek muat makloon"** sama dengan hasil kalibrasi cek muat SO.
3. **Siapkan.** Buat daftar kirim ±5 roll greige di web (Simpan daftar). Muat **4** roll ke truk; letakkan 1 roll asing ±1 m
   dan 1 roll asing ±5 m dari truk. Biarkan roll daftar ke-5 di rak.
4. **Daftar tugas.** Ketuk ubin: kartu nomor daftar, `Mitra · Produk`, `5 roll · target T yard (±3%)`, label **Siap muat**;
   kartu *Cara Kirim makloon* berteks spec. Ubah/simpan ulang daftar di web → daftar di C5 menyegar sendiri (1–2 dtk).
5. **Mulai & pindai.** Buka daftar → kartu target di atas cincin `Terpindai 0 / T yard · 0 roll · batas B–A` abu-abu,
   jangkauan **Dekat · 8 dBm** → **Mulai sesi**. Pindai roll truk: kartu target **berubah tiap roll** (abu-abu di bawah batas
   bawah, **hijau** "Di dalam toleransi (±3%)", **merah** di atas batas atas).
6. **Asing.** Roll asing ±1 m = baris **merah** `Bukan daftar kirim · KEMBALIKAN ke rak`, bunyi tet-tet, banner peringatan;
   roll ±5 m = abu-abu "Roll di sekitar" / tak terbaca, tanpa bunyi. Kembalikan roll merah ke rak → **Keluarkan** dengan
   alasan pertama **"Sudah dikembalikan / dikeluarkan dari truk"** → baris abu-abu "… · dikeluarkan".
7. **Selesaikan.** Kirim → Selesaikan dokumen: dialog menyebut "1 roll daftar belum terbaca → dianggap tidak dimuat" dan
   BERSIH (bukan TIDAK BERSIH) → banner hijau `Cek muat BERSIH — 4 roll · {qty} yard. Admin menekan Kirim bahan di ERP.`
   (gedung bergerbang OUT: + `Truk lewat gerbang SESUDAH kiriman tercatat di ERP.`). Label daftar **Sudah dicek · tunggu
   kirim di ERP**, tombol **Ulang cek muat**. Buka daftar yang sama di C5 0.3.0 kedua (bila ada) → angka sama, bukan 0.
8. **Tidak bersih (opsional).** Ulang cek muat → pindai roll asing kuat lalu Kirim tanpa Keluarkan → Selesaikan → banner
   merah `Cek muat TIDAK BERSIH: kembalikan roll merah ke rak, keluarkan dengan alasan, lalu Ulang cek muat.`; di web tombol
   kirim mati. Ulangi cek bersih (langkah 5–7).
9. **ERP.** Panel daftar kirim: hasil cek (BERSIH, oleh/jam/alat, "Tidak dimuat (1)"); **Kirim bahan sesuai cek muat** →
   4 roll keluar ke mitra; roll ke-5 tetap **Tersedia** di rak.
10. **Batal di web & offline (opsional).** Saat sesi C5 terbuka: *Batalkan cek muat* di web → C5 menyegar sesudah berhenti
    memindai, kiriman ke sesi lama ditolak "ERP menolak kiriman …". Matikan WiFi di tengah pindai → kartu tetap menghitung
    dari bacaan alat; nyalakan → antrean terkirim.
11. **Gedung bergerbang:** truk lewat gerbang OUT **sesudah** Kirim bahan dicatat → hijau `MOVEMENT_OUT`. (Roll yang
    dikembalikan/tidak dimuat bila ikut lewat = merah `NO_DOCUMENT`, K-RFID-09.)
12. **Regresi cek muat SO — wajib di C5 0.3.0-lab DAN 0.2.0-lab:** *Cek muat SO* biasa: TIDAK ada kartu target; kepala daftar
    asing `Roll asing (N)`; banner "Roll asing terbaca — bukan milik SO-…"; alasan Keluarkan pertama **"Sudah dikeluarkan dari
    truk"**; dialog Selesaikan dengan roll kurang "Hasil akan TIDAK BERSIH …"; hasil "Cek muat BERSIH (jam). Roll boleh
    dikirim — lanjutkan pembuatan surat jalan di ERP." Ulangi singkat *Kirim sampel*, *Terima barang*, *Stock opname*.
13. **Hapus data uji:** batalkan daftar kirim dan SPK uji, kembalikan roll uji ke rak, hapus roll/tag asing yang dibuat
    untuk uji ini. GRG tidak punya skrip pembersih khusus — hanya di ERP lab/lokal, jangan di data nyata/produksi.

## 9. Dokumen yang diperbarui di T8

* `ENTITY_REGISTRY.md` — baris tabel ringkas + bagian GRG (`makloon_issue_plans`, kind `makloon_loading`,
  `issue_deviation.persetujuan`, kode galat).
* `CODEBASE_MAP.md` — dibangkitkan ulang (`gen_codebase_map.py`, LF).
* `docs/KN_32_GLOSARIUM_BAHASA_ANTARMUKA.md` — §9.43 "Kirim bahan makloon per roll (GRG)".
* `memory/PRD.md`, `SESSION_HANDOFF.md`, `memory/SESSION_HANDOFF.md` — entri 17 Des.
* `frontend/src/features/__tests__/data/petaEndpointIzin.json` — dibangkitkan ulang (GET `…/issue-plan`, `…/roll-suggestion`).
* `middleware/c72-app/docs/01_PANDUAN_OPERASIONAL.md` — keterangan uji alat: 0.2.0-lab sudah diuji, 0.3.0-lab belum.
* `backend/tests/*` — enam berkas (§3.6).
