# Hasil — Pelanggan = toko jelas, Tahap 2 (fitur klien T1–T5)

Rencana: `docs/superpowers/plans/2026-12-13-pelanggan-toko-tahap2.md` · Spec: `docs/superpowers/specs/2026-12-11-pelanggan-toko-design.md`
(disetujui pemilik 11 Des 2026; Tahap 2 = §8 T1–T5, perilaku §6.1–§6.8, kriteria terima §9) · Dasar: Tahap 1
(`docs/superpowers/plans/2026-12-11-pelanggan-toko-tahap1-hasil.md`) · Dikerjakan 13 Des 2026 langsung di `main`
(`e31a05d4..e4e92304`, dokumen `b23f549c`, gelombang perbaikan review akhir `312c50fd..1ca716ef` + commit dokumen
gelombang itu), atas persetujuan eksplisit pemilik, **belum di-push, belum di produksi**. Yang merah ditulis merah.

## 1. Ringkasan untuk pemilik

* Delapan permintaan klien terpenuhi di kode:
  1. sales mencari toko dan langsung melihat pemegang serta belanja terakhirnya (pemilih toko di server, di POS, checkout, pesanan khusus, sampel, dan HP);
  2. toko tanpa belanja ditangani menurut pengaturan per PT (laporan, antrean keputusan manajer, atau lepas otomatis) lewat tugas harian 06.30 WIB;
  3. toko dipindah sales/PT dari layar (detail toko dan meja Admin Sales) dengan riwayat pemegang;
  4. toko lepas bisa diajukan pegang oleh sales dan diputus Admin Sales/manajer (pemegang izin `sales_force.assign`);
  5. toko baru bisa diverifikasi dengan foto depan toko + lokasi HP (diputus orang lain);
  6. pemilik melihat pergerakan toko per sales (tab baru di hub CRM, bisa diunduh CSV);
  7. Tanya KN memakai hitungan yang sama dengan layar;
  8. umur piutang per sales tidak lagi mencampur status kredit toko.
* **Semua pengaturan baru bawaannya mati / "Hanya laporan"**: tanpa tindakan pemilik, perilaku sehari-hari sama dengan Tahap 1. Langkah menyalakan ada di §7.
* Uji penuh `tests_mem` pada pohon akhir `1ca716ef` (sesudah gelombang perbaikan review akhir): **5708 lulus, 25 gagal**,
  3 dilewati, 3 xfail. Ke-25 kegagalan itu **lama** (persis daftar yang juga gagal sebelum Tahap 2, §3); **tidak ada merah
  dari Tahap 2**. Enam merah Tahap 2 dari Task 13 kini hijau.
* Jest (`crm|config|sales/mobile|pos|sales_admin|approvals|__tests__`, 387 suite): **378 lulus, 9 gagal karena kehabisan
  waktu di bawah beban; kesembilannya lulus saat diulang sendiri**. Tidak ada merah nyata.
* Gate `--quick`: **tidak ada pelanggaran baru** menurut `bandingkan_pelanggaran_gate.py`; 14 gate merah, semuanya lama atau bukan dari Tahap 2 (§4).
* Uji lingkungan A (dari Task 13, tidak diulang): 13 berkas pembuat pesanan: 103 lulus, 22 gagal, 3 galat — **tidak ada
  kegagalan dari `NAMA_TOKO_BELUM_SAH` maupun `TOKO_BELUM_TERVERIFIKASI`** (§5).
* Sebelum deploy: pemilik membaca §7 (izin `customer.verify` yang diberikan otomatis, bagian "nama toko tidak sah" di
  `pelanggan_rapikan.py --cek`, cara kerja pengunci verifikasi, dan notifikasi ringkas).

## 2. Commit per tugas

| Tugas | Isi | Commit |
|---|---|---|
| T0 | Rencana Tahap 2 + garis dasar (pengendali) | `e31a05d4` |
| T1 | Umur piutang per sales: status kredit tidak ditampilkan (posisi toko ada di kartu) | `8533a8c4` |
| T2 | Pemilih toko di server (`GET /api/customer-picker`: pemegang + belanja terakhir, baris terkunci) + nama toko wajib sah saat pesan (`NAMA_TOKO_BELUM_SAH`) | `7217ef21`, perbaikan `61a7a573`, `6c6ceb52` |
| T3 | Pemilih toko di POS, checkout, pesanan khusus, sampel + label "Nama toko / brand" | `ea4913b8`, perbaikan `d945a53f` |
| T4 | Pemilih toko di HP sales (keranjang, katalog, pesanan khusus, daftar harga) | `6498b0cd` |
| T5 | Toko tanpa belanja: pengaturan per PT, hitungan tunggal `customer_dormancy`, kasus, tugas harian 06.30 | `74596eda`, perbaikan `949e5af2` |
| T6 | Keputusan toko tanpa belanja (pertahankan/pindah/lepas) di meja Admin Sales + Pusat Persetujuan | `7de7efdb`, perbaikan `98e5b548` |
| T7 | Pindah sales/PT dari detail toko & meja Admin Sales + riwayat pemegang di kartu | `a1a35552` |
| T8 | Permintaan pegang toko lepas (ajukan dari pemilih, putus di meja Admin Sales) | `0adeabdb`, perbaikan `58de4eec` |
| T9 | Verifikasi toko: foto + lokasi, keputusan Admin Sales (izin `customer.verify`), pengunci pesanan opsional | `f64bf70b`, perbaikan `1b0f7e0b`, `f6de598f` |
| T10 | Verifikasi toko di layar (foto + lokasi dari HP, keputusan di meja, lencana, petunjuk kembar lintas PT) | `ceab20b8`, perbaikan `f8b5aed0` |
| T11 | Laporan pergerakan pelanggan (`/api/customer-movement/*`) + Tanya KN diselaraskan | `f4c80e9f`, perbaikan `41696df2` |
| T12 | Tab "Pergerakan Pelanggan" di hub CRM | `e4e92304` |
| T13 | Dokumen + hasil (berkas ini) + peta endpoint dibangkitkan ulang | `b23f549c` |
| Review akhir | Gelombang perbaikan I1–I7, M1–M7, M9, T12 (§6 "Perbaikan review akhir") | `312c50fd`, `28d81fc6`, `7b0e7cd4`, `e784cf36`, `ac28e080`, `1ca716ef` + commit dokumen |

Modul baru: `customer_picker`, `customer_dormancy`, `customer_dormancy_cases`, `customer_dormancy_job`, `customer_claims`,
`customer_verification`, `customer_movement`, `customer_desk_queues`; komponen layar `TokoPicker`, `MobileTokoPicker`,
`SalesTujuanFields`, `AssignSalesDialog`, `DormancyDecisionDialog`, `ClaimRequestDialog`/`ClaimDecisionDialog`, `VerificationCapture`/`VerificationDecisionDialog`,
`CustomerMovementView`. Koleksi baru: `customer_dormancy_cases`, `customer_claim_requests`; field baru `customers.verification` (dan `keep_until` kini dibaca).
Pintu `customer_ownership.pindah_pengelola` mendapat parameter opsional `harap_sales_id` (penjaga atomik; 409 `GANTI_BERSAING`).

## 3. Hasil uji (pohon akhir `1ca716ef`)

Gelombang perbaikan review akhir menjalankan ulang `tests_mem` penuh dan jest, masing-masing sekali, sendirian, pada pohon
akhir (kode `1ca716ef`; commit dokumen sesudahnya tidak mengubah kode). Log di `.superpowers/sdd/2026-12-13-pelanggan-toko-tahap2/`
(tidak di-commit). Angka Task 13 (pohon `e4e92304`) dicatat di bawah sebagai pembanding.

### 3.1 `tests_mem` penuh

* Perintah: `python -m pytest backend/tests_mem -n 0` di kontainer `kn-plg-uji` (salinan `backend`, `scripts`, dan `frontend`
  tanpa `node_modules`). Log `fixwave_tests_mem_full.log`, JUnit `fixwave_tests_mem_full.xml`.
* Hasil: **5708 lulus, 25 gagal**, 3 dilewati, 3 xfail, 2291 dtk (38 mnt 11 dtk). Jumlah tes 5739 = 5730 di Task 13 + 9 tes
  baru gelombang perbaikan.
* **25 gagal = lama** (juga gagal di dasar `e31a05d4`, sama dengan Tahap 1 §12 dan Task 13): `G3C_FX_I4` U1 (1), `G4E_T6`
  lewat tenggat (1), `G6A_T8` (11), `G6A_T9` (4), `G6C_T8` U4 (1), `KB3_1` U13 (1), `PYT3_aturan_hitung` (3), `PYT3_setara`
  (2), `TZ17` (1). Perbandingan per tes dengan JUnit Task 13: tidak ada kegagalan baru.
* **Merah Tahap 2 dari Task 13, kini hijau** (6): `test_G3C_T4_meja::test_G3C_T4_U4_setiap_antrean_meja_terdaftar`,
  `test_KFT6_pengalihan::test_U15_statik`, `test_PRT9_izin_bawaan::test_U01_izin_efektif_sama_dengan_sebelum`,
  `test_KFIN01_finance_setara_manajer` U1 dan U3, dan `test_KPT9_hub_pengaturan::U01` (artefak `frontend` basi di kontainer;
  lulus dengan `frontend` disalin).
* Pembanding Task 13 (`e4e92304`): 5693 lulus, 31 gagal (25 lama + 5 Tahap 2 + 1 artefak), 3 dilewati, 3 xfail.

### 3.2 Jest

* Perintah: `yarn test --watchAll=false --maxWorkers=2 "crm|config|sales/mobile|pos|sales_admin|approvals|__tests__"` di
  kontainer frontend dev, sendirian. Log `fixwave_jest_full.log`.
* Hasil: **378 dari 387 suite lulus; 9 suite gagal (21 tes), semuanya karena beban** — kehabisan waktu 5 dtk, kecuali `kft2KunciPengaturan` (`ENOMEM` saat `scandir`) dan `fix6Decisions` (TypeError lanjutan dari kehabisan waktu sebelumnya) (`fix6Decisions`,
  `kft2KunciPengaturan`, `kft5AturanKhusus`, `phase4R4`, `pk17NominalBerizin`, `uatV3ReturnsOps`, `useLive`,
  `ret01DisposeResume`, `latihS3BatalUangMuka`); 3053 dari 3074 tes lulus; 839 dtk.
* Sembilan suite itu diulang sendiri (`--maxWorkers=1`, log `fixwave_jest_rerun.log`): **semuanya lulus** (11 suite cocok
  pola, 85 tes). Tidak ada merah nyata.
* `kfin01FinanceSetaraManajer` dan `roleReach` (merah Tahap 2 di Task 13) kini lulus; begitu juga `pergerakanPelanggan`
  (termasuk tes penjaga urutan ringkasan), `tokoPicker`, `verifikasiToko`, `permintaanPegang`, `serverAccessReach`.

### 3.3 Pemeriksaan lain (Task 13 pada `e4e92304`, kecuali yang disebut diulang)

* Peta endpoint → izin: dibangkitkan ulang lagi di gelombang perbaikan (803 endpoint, kini dengan `/customer-movement/*`);
  `test_G3A_T6_panel_403` + `test_G2C2_T5_sapuan_alat` + `test_PLB11` = 27 lulus.
* `verify_data_integrity --only INV-PLG,INV-BAL` (DB dev, baca saja): INV-PLG-01 PASS, INV-PLG-02 PASS (20 pelanggan),
  INV-BAL-01 PASS (30 saldo) + WARN (1 saldo basi, pelanggan uji `TEST_D4_c_…`). **INV-BAL-02 FAIL: `ent_ksc` Δ 3.996.000**
  (piutang terkirim ≠ saldo akun piutang; PASS di Tahap 1). Tahap 2 tidak menulis jurnal atau saldo piutang. **Dugaan** (tidak
  ditelusuri): selisih berasal dari data dev, karena tes lingkungan A dan fixture `TEST_D4_*` dijalankan berulang kali di DB
  yang sama. Perlu dicek pemilik/pengendali sebelum dianggap selesai.
* INV-APPR: `verify_data_integrity.py` tidak mengenal kunci `INV-APPR`; penjaganya `scripts/guardrails/verify_approval_queues.py`,
  dijalankan ulang di gelombang perbaikan (QUEUES `customer_verification` berubah; log `fixwave_approval_queues.log`):
  11 pelanggaran, semuanya pintu lama (`cash_holdings`, `hr_compensation`, `hr_payroll`, `initial_registration`,
  `makloon_orders`), 0 pintu Tahap 2 — sama dengan Task 13.
* `verify_contract.py --all`: CONTRACT OK; `customer_dormancy_cases` dan `customer_claim_requests` tidak muncul sebagai
  koleksi tidak dikenal.

## 4. Gate statik `bash scripts/gate.sh --quick`

Dijalankan sekali di gelombang perbaikan, sendirian, di kontainer backend dev (`-w /app`), pohon `1ca716ef` + dokumen:
exit 1, 777 dtk. Log `fixwave_gate_quick.log`; `memory/GATE_RECEIPT.*` dikembalikan (tidak di-commit).

* **Pembanding pelanggaran** (`bandingkan_pelanggaran_gate.py`, garis dasar `docs/blueprint/garis-dasar-gate/2026-11-15_gate_ci.log`,
  log `fixwave_gate_banding.log`): **HASIL: tidak ada pelanggaran baru.** Sisa lebih baik dari garis dasar (mis.
  `auth_coverage` 26 → 7, `entity_label` 2 → 1).
* Gate merah (14), sama dengan Task 13:
  * juga merah di garis dasar: `audit_i18n_id` (105 temuan vs 101; pembanding: tidak ada temuan baru), `guard:auth_coverage`,
    `guard:create_modal`, `guard:entity_label`, `guard:numeric_bounds`, `guard:ref_unlink`, `guard:to_list_bound` + SELF-TEST,
    `guard:warehouse_scope SELF-TEST`, `ux_audit --strict`, `validate_compliance` (satu kegagalan: ukuran
    `kb3Opname.test.js` 819 baris, bukan berkas Tahap 2);
  * tidak ada di garis dasar, bukan dari Tahap 2: `config_wiring` + SELF-TEST (kunci `kode:aset.piutang_pelepasan` dari G6-C,
    bukan kunci `pelanggan.*`) dan `guard:codebase_map SELF-TEST` (artefak lingkungan: `gen_codebase_map.py --stdout` butuh
    `git`, yang tidak terpasang di kontainer).
* `guard:codebase_map` (INV-DOC-01) sendiri **lulus** — `CODEBASE_MAP.md` dibangkitkan ulang sesudah commit kode terakhir
  (cap `1ca716ef`).

## 5. Uji lingkungan A (HTTP ke dev) yang membuat pesanan

Backend dev di-restart; 13 berkas `backend/tests` yang membuat pesanan (daftar yang sama dengan Tahap 1 §6a/§10: `f05`, `f06`, `f09_resubmit`, `f09_baris_dihapus`, `f10`, `l06`, `iter23`, `iter_so_override`, `iter275_g1`, `iter320`, `decisions_d4_http`, `fb02_logistics`, `iter270`) dijalankan langsung di `/app/backend` (3 mnt 40 dtk): **103 lulus, 22 gagal, 3 galat, 10 dilewati.**
Dijalankan Task 13 pada `e4e92304`; **tidak diulang** di gelombang perbaikan review akhir (perubahan gelombang itu tidak
menyentuh jalur pembuatan pesanan selain teks `TOKO_LEPAS` dan pengunci verifikasi yang bawaannya mati).
* **Tidak ada kegagalan dari `NAMA_TOKO_BELUM_SAH` atau `TOKO_BELUM_TERVERIFIKASI`** (kode itu tidak muncul di log; pengaturan baru mati) maupun `TOKO_SALES_LAIN`/`TOKO_LEPAS`. `test_decisions_d4_http` lulus semua (K-01 hijau seperti §11 Tahap 1).
* Sisa merah, sejenis yang dicatat Tahap 1 (data dev, bukan aturan pesanan): `iter275` AlurB (konversi `yard→kg` tidak ada untuk produk terpilih; turunan `KeyError so_b`/`pr_ref`) dan AlurA/C/F turunannya, `TestOrientasi` 8/5 antrean (angka tes basi: antrean kini 14 dan 16, sudah >8/5 sebelum Tahap 2), `f06` (scan-pick wajib pindai roll), `f10` dp50 (stok/kredit data), `fb02_logistics` (6; sopir/galeri/404 data). **Tidak dibandingkan per tes dengan dasar Tahap 1 (`e31a05d4`)** — tidak ada backend dasar sementara kali ini, jadi ini
celah bukti; klasifikasi "data dev" di atas hanya berdasar pesan galatnya.

## 6. Ruling yang diambil selama pelaksanaan

* R-P0 kerja langsung di `main` (persetujuan eksplisit pemilik) · R-P1 komponen bersama `SalesTujuanFields` (satu logika pilih PT + sales) ·
  R-P2 permintaan pegang yang sudah diputus memakai kode `KASUS_SUDAH_DIPUTUS`.
* T2: field ringkas checkout rata di tingkat baris pemilih; toko lepas bisa dipilih pengguna PT (kasir/admin: `bisa_pilih=True`, pemilih tidak boleh lebih ketat dari server);
  sales tetap terkunci (403 `TOKO_LEPAS`) dan jalannya "Ajukan pegang".
* T3: kartu pelanggan checkout membawa PIC dari pemilih; pemilih pesanan khusus mengikuti PT pesanan (KP-5).
* T5: pintu `pindah_pengelola` menerima `harap_sales_id` (lepas otomatis atomik: dua kali jalan di hari yang sama tidak melepas ganda); mode `laporan` tanpa pengingat tidak memindai toko.
* T6: `pertahankan` ditulis terakhir dan dibalik utuh bila gagal; dialog memuat ulang meja sesudah 409; antrean meja butuh `order.confirm` + `sales_force.assign` + `customer.view`.
* T8: permintaan pegang disetujui dengan `harap_sales_id=""`; toko sudah dipegang lewat jalur lain → `TOKO_SUDAH_DIPEGANG` + permintaan `dibatalkan`; `Exception` bukan `BaseException`.
* T9: izin `customer.verify` bawaan untuk admin, manajer, dan Admin Sales (spec §6.7; rencana yang menyebut hanya pemegang `sales_force.assign` keliru) — **dikoreksi di review akhir: Finance juga (K-FIN-01)**; aksi kontrol dua orang `customer_verify`
  (pemutus ≠ pengirim foto); toko tanpa `created_at` = toko lama (tidak terkunci); lat/lng divalidasi (`LOKASI_TIDAK_SAH`); foto kosong/hilang = `FOTO_LOKASI_WAJIB`.
* T10: metadata verifikasi membawa `pengambil_adalah_anda` (peringatan di muka bagi pengirim foto); pesan geolokasi per kode galat.
* T11: periode inklusif WIB (bawaan bulan berjalan); penagihan per sales = definisi capaian insentif (`JenisUangPerSales`), bukan hanya `kas`; galat tanggal 400 `TANGGAL_TIDAK_SAH`.
* Keputusan perancang Tahap 2 (rencana §"Keputusan perancang", bisa dikoreksi pemilik): pemilih mencari toko PT pesanan; alamat `GET /api/customer-picker`; "Pertahankan" tidak memutar
  kepemilikan; lepas otomatis tetap meninggalkan kasus `dilepas` oleh Sistem; Pusat Persetujuan menampilkan tiga antrean lalu membuka meja Admin Sales; ekspor laporan = CSV daftar;
  `wajib_foto_lokasi` dijaga di form + endpoint unggah (bukan pembuatan toko); pemutus verifikasi ≠ pengambil foto; tugas harian 06.30 WIB.

* **Perbaikan review akhir** (`final-review-report.md`; satu gelombang, 15 Des 2026):
  * I1 — penjaga merah akibat Tahap 2 hijau: antrean `verifikasi_toko` di `nominal_registry.ANTREAN`, literal
    `tolak_bila_pelaku_sama("customer_verify"`, `customer.verify` dicatat di `test_PRT9`, tab `customers-movement` dicatat di
    `roleReach.test.js` (`312c50fd`, literal `7b0e7cd4`);
  * I2 — Finance mendapat `customer.verify` (K-FIN-01), pengecualian Finance di `test_G2C2_T1` dibuang, fixture izin bawaan
    dibangkitkan ulang (`312c50fd`);
  * I3 — gabung toko menutup kasus tanpa belanja terbuka (`batal`) dan membatalkan permintaan pegang terbuka milik toko
    sumber ("Toko digabung") sebelum rujukan dipindah, jadi indeks unik sebagian target tidak memutus gabung di tengah
    (`28d81fc6`);
  * I4 — pengunci verifikasi mengunci hanya bila pengaturan menyala pada saat toko didaftarkan DAN hari ini (`7b0e7cd4`);
  * I5 — pencarian nama di pemilih toko dan laporan pergerakan menemukan toko tanpa `name_key` (`e784cf36`);
  * I6 — laporan pergerakan: "dipegang"/"tanpa belanja" milik pemegang pada akhir periode, "belanja di periode" milik sales
    pesanan; daftar toko memakai pemegang yang sama (`e784cf36`, `1ca716ef`);
  * I7 — notifikasi toko tanpa belanja ringkas per jalan per PT (`ac28e080`);
  * M1 — teks "Admin Sales/manajer" (`PERMINTAAN_PEGANG_ADA`, `TOKO_LEPAS`, dialog ajukan pegang) (`28d81fc6`, `7b0e7cd4`);
  * M2 — placeholder pemilih "Cari nama toko, kode, kota, atau HP" (`e784cf36`);
  * M3 — pemegang berganti tepat saat kasus diputus → kasus `batal` + 409 `KASUS_TIDAK_BERLAKU` (`28d81fc6`);
  * M4 — permintaan pegang pada toko digabung/nonaktif ditutup (`dibatalkan`), tidak kembali `diajukan` (`28d81fc6`);
  * M5 — antrean verifikasi (meja + Pusat Persetujuan) tanpa toko digabung/nonaktif; pembangun meja memproyeksikan field
    yang dipakai (`7b0e7cd4`);
  * M6 — jawaban kedua POST verifikasi = bentuk metadata GET, tanpa `photo.path` (`7b0e7cd4`);
  * M7 — baris meja "n hari tanpa belanja" dihitung saat dibaca (`7b0e7cd4`);
  * M9 — **tidak diubah**: data kartu 360 tidak membawa hak ubah per toko, jadi tombol "Kirim foto toko" tetap mengikuti
    izin `customer.update`; server menolak dengan 403 berpesan jelas ("Anda tidak berhak mengirim bukti verifikasi toko
    ini."), yang tampil di pop-up;
  * T12 — ringkasan pergerakan mengabaikan jawaban permintaan lama (`e784cf36`);
  * peta endpoint → izin kini memuat `/customer-movement/*` (router memanggil `require_permission` di tiap rute) (`e784cf36`).

## 7. Langkah pemilik

Semua pengaturan di **Pengaturan › Penjualan › Pelanggan** (per PT; izin `settings.manage`). **Bawaan semuanya mati / "Hanya laporan"** — tidak ada yang berubah sampai pemilik menyalakannya.

| Pengaturan | Bawaan | Cara menyalakan dan dampaknya |
|---|---|---|
| Batas hari toko tanpa belanja (`pelanggan.hari_tanpa_belanja`, 7–365) | 60 hari | Ubah angkanya bila 60 tidak cocok. Hanya menentukan kapan toko dihitung "tanpa belanja" (laporan pergerakan, Tanya KN, dan tindakan di bawah). Bertanggal: berlaku mulai tanggal yang dipilih. |
| Tindakan untuk toko tanpa belanja (`pelanggan.tindakan_tanpa_belanja`) | Hanya laporan | **Masuk antrean keputusan manajer**: tiap pagi 06.30 WIB toko yang lewat batas menjadi kasus di meja Admin Sales (Pertahankan N hari / Pindah sales-PT / Lepas); pemegang tidak berubah sampai ada keputusan. Notifikasinya **ringkas**: per jalan per PT satu pesan ke tiap pemegang izin penetapan sales ("N toko masuk antrean toko tanpa belanja") dan satu ke tiap sales pemegang ("N toko Anda masuk antrean …"), bukan satu per toko. **Lepas dari sales otomatis**: toko langsung tanpa pemegang, tercatat di riwayat pemilik oleh "Sistem", sales lama diberi tahu — nyalakan hanya sesudah mencoba mode antrean dan setuju dengan batas harinya. Angka bulan lalu tidak berubah (atribusi bertanggal). |
| Pengingat ke sales sebelum batas (`pelanggan.hari_pengingat_sebelum`, 0–60) | 0 (mati) | Isi N bila sales perlu diberi tahu N hari sebelum batas (satu notifikasi per masa tanpa belanja). Tidak mengubah pemegang dan tidak membuat kasus. |
| Wajib foto toko + lokasi saat daftar (`pelanggan.wajib_foto_lokasi`) | Mati | Bila menyala, form daftar toko (web dan HP) menunggu foto depan toko + lokasi HP sebelum tombol simpan aktif, dan bukti tanpa lokasi ditolak (400 `FOTO_LOKASI_WAJIB`). Tidak mengubah toko yang sudah terdaftar; server tidak menolak pembuatan toko itu sendiri (buat dan unggah dua permintaan). |
| Toko baru wajib terverifikasi sebelum order (`pelanggan.verifikasi_sebelum_order`) | Mati | Mengunci hanya bila pengaturan **menyala pada saat toko didaftarkan DAN menyala hari ini**: toko yang belum terverifikasi ditolak saat dipesan (409 `TOKO_BELUM_TERVERIFIKASI`) sampai Admin Sales/manajer menyetujui foto + lokasinya. Toko yang didaftarkan sebelum tanggal berlaku (dihitung sampai detik pendaftaran), pesanan lanjutan (pengganti retur, konversi pesanan khusus), dan walk-in tidak pernah terkunci; pesanan yang sedang berjalan tidak terpengaruh. **Mematikannya melepas semua toko** (juga yang didaftarkan selama menyala). Jangan memilih tanggal berlaku mundur bila toko lama tidak boleh terkunci. |

Catatan operasional:
1. **Izin `customer.verify` diberikan otomatis** saat backend pertama kali start sesudah deploy (`bootstrap.sync_permission_modules`, sekali per pasangan): peran **Admin, Manajer, Admin Sales, dan Finance** (Finance setara Manajer, K-FIN-01). Peran kustom turunan keempat peran itu (`base_role`) ikut mendapatkannya bila izin modul pelanggannya masih sama dengan peran dasarnya; yang sudah diubah mendapat tawaran "Ikuti peran dasar" (`pending_defaults`) dan tidak berubah sampai Admin menerimanya. Peran kustom lain tidak berubah. Cabut di Pusat Pengaturan bila ada peran yang tidak boleh memutus verifikasi; pencabutan bertahan.
   **Peran Admin Sales bawaan** melihat antrean "Verifikasi toko" tetapi **tidak** antrean "Toko tanpa belanja" dan "Permintaan pegang" — dua antrean itu butuh `sales_force.assign` (bawaan Admin, Manajer, dan Finance lewat K-FIN-01). Beri izin itu ke peran Admin Sales di Pusat Pengaturan bila meja itu yang memutus (pertanyaan pemilik dari review akhir M1; teks layar kini menyebut "Admin Sales/manajer").
2. **Pemutus verifikasi harus orang lain dari pengirim foto** (kontrol dua orang `customer_verify`, bawaan 2 orang). Pengecualian yang diterapkan kode (`dual_control.tolak_bila_pelaku_sama`, `kontrol_aksi.py`): pengirim foto boleh memutus fotonya sendiri hanya bila (a) ia memegang izin putus-sendiri `putus_sendiri.customer_verify` (bawaan hanya peran Admin) dan pengaturan `kontrol.admin_boleh_sendiri` = ya, atau (b) ia satu-satunya pemegang `customer.verify` di PT itu dan `kontrol.satu_pemegang_boleh_sendiri` = ya — keduanya bawaan "ya" — dan aksi ini tidak ada di daftar `kontrol.admin_tetap_dua_orang`. Keputusan sendiri itu tercatat di jejak persetujuan. Atur di Pengaturan › Persetujuan › Kontrol dua orang (kunci `kontrol.customer_verify.min_orang` dan tiga kunci tadi).
3. **Tanya KN "penagihan per sales" kini mengikuti definisi capaian insentif** (jenis uang masuk per sales dari `JenisUangPerSales`), jadi angkanya sama dengan layar insentif; keterbatasan dicatat di peringatan hasil: `isi_pencairan=semua_baris` dan `pemilik_angka=pemilik_pelanggan` hanya komentar kode, rekonsiliasi `incentive_facts` tetap `kas` (lama).
4. **Skrip pelatihan di luar rencana ini ikut basi:** `docs/pelatihan/.../A1_order_to_cash.js` dan `S3_situasi_penjualan.js` masih memperlakukan `pos-customer-select` sebagai `<select>`, padahal pemilih POS kini pencarian di server (`TokoPicker`). Pemilik/pelatih perlu memperbarui skrip itu (bukan bagian rencana; `docs/pelatihan/**` tidak disentuh).
5. Pelatihan: klien perlu tahu kata di layar — "Dipegang: {sales}", "Ajukan pegang", "Tanpa belanja {n} hari", "Kirim foto toko" (glosarium `KN_32` §9.42).
6. **Sebelum deploy, baca bagian "nama toko tidak sah" di keluaran `pelanggan_rapikan.py --cek` produksi**: pesanan untuk toko bernama kosong / terlalu pendek / sama dengan PIC ditolak 409 `NAMA_TOKO_BELUM_SAH` tanpa pengaturan untuk mematikannya (profil 11 Des: 0 toko). Rapikan nama toko itu dulu di CRM & Pelanggan.
7. **Pencarian nama toko** di pemilih dan laporan pergerakan kini juga menemukan toko tanpa `name_key` (data lama), jadi tidak bergantung pada `--terapkan`; langkah `kunci` dari `pelanggan_rapikan.py --terapkan` tetap dianjurkan (pencarian kunci baku lebih tepat dan memakai indeks).
8. **Laporan pergerakan**: "Toko dipegang" dan "Tanpa belanja" = pemegang pada akhir periode (periode berjalan = hari ini), dari riwayat pemilik; "Belanja di periode" = sales yang membuat pesanannya (KP-2: angka lalu milik sales saat itu). Pendekatan untuk periode lampau: status toko (aktif/nonaktif) dan penundaan "Pertahankan" dibaca keadaan sekarang.
9. Seperti Tahap 1: deploy hanya atas perintah pemilik; `pelanggan_rapikan.py --cek` produksi (Tahap 1 §7) tetap prasyarat. Indeks baru ditulis lewat `indexes.py` (kasus tanpa belanja, permintaan pegang, `verification.status`, `valid_from` riwayat) — dibuat otomatis saat backend start.

## 8. Yang ditunda (ringkas; daftar lengkap per tugas di dokumen keputusan)

* **Data & atomisitas:** kasus + notifikasi tak atomik (notifikasi gagal tak diulang); lepas sukses tetapi sisip kasus gagal → toko lepas tanpa kasus; crash antara klaim dan aksi kasus meninggalkan kasus tertutup tanpa aksi (perlu transaksi);
  foto verifikasi lama yatim saat kirim ulang; lat terisi tanpa lng (atau sebaliknya) tersimpan sebagian saat pengaturan mati; indeks `verification` tidak parsial (utang `INDEX_SPECS`).
* **Kinerja:** `daftar_toko_pt` & `tutup_kasus_basi` memuat semua toko PT di memori; pembangun antrean meja selalu kueri ≤ 200 dan hitungan terpotong 200; `_baca_toko` dan `_peralihan` laporan pergerakan menumpuk di memori; tanpa kompresi/batas ukuran foto di klien.
* **Layar:** `credit_note` belum tampil di umur piutang per sales (pil "—"); `MobileTokoPicker` memakai penyeleksi anak yang rapuh (usul prop `inline`) dan kehilangan `autoFocus`; sakelar "Pindah ke PT lain" tampil walau tak ada PT lain;
  `inboxTabs` tak diubah (tiga antrean baru di kelompok "lainnya"); `teksGalat` tab pergerakan tanpa `apiErrorText`; "Minta Harga Khusus" HP tetap daftar `for_order`;
  pemilih belum menandai toko yang akan ditolak `NAMA_TOKO_BELUM_SAH`/`TOKO_BELUM_TERVERIFIKASI` (review akhir M2); tombol "Kirim foto toko" tampil bagi pemegang `customer.update` yang tak berhak atas toko itu (403 berpesan jelas, review akhir M9);
  saringan "hari tanpa belanja" dan kolom "Kasus" di layar pergerakan (review akhir M10).
* **Keterbatasan produk:** `days` eksplisit di laporan pergerakan memakai ≥ dan mengabaikan `keep_until` tanpa penjelasan ke pengguna; antrean tanpa belanja/permintaan pegang tak terlihat Admin Sales bawaan (lihat §7); dokumentasi masih menyebut `UANG_MASUK_KINDS` di beberapa tempat;
  alasan kasus basi karena batas PT dinaikkan tertulis "Toko belanja lagi" dan kasus PT yang dinonaktifkan tidak ditutup (review akhir M8).
* **Peta endpoint → izin (pemindai statis `scripts/sapuan_peran_lib.peta_endpoint_izin`):** `GET /customer-claims` tercatat butuh `customer.view` DAN `sales_force.assign`, padahal kode butuh `customer.view` untuk `mine=1` dan `sales_force.assign` untuk daftar semua — pemindai membaca semua `require_permission` dalam satu rute sebagai "semua wajib" (lebih ketat dari kode; tidak membuat tes gagal). Hanya rute GET yang dipetakan.
* **Tes yang belum ada:** tes integrasi relasi `tim` pemilih dan kebocoran lewat HTTP; `CheckoutDrawer`/`SalesPortal`/`MobileCartSheet`/`MobilePricelist` tanpa jest pemasangan; jalur gagal unggah & `VerificationCardSlot`; kalah-CAS dua pemutus verifikasi;
  periode lintas bulan dan pindah PT di tengah periode pada laporan; kegagalan notifikasi/tulis akhir `pertahankan`; galat per toko mode lepas dan kelompok > 1000 pada tugas harian.
* **Dari Tahap 1 (tetap):** `incentive_facts.py:634` rekonsiliasi `kas`; `fact_ar_daily` lama tidak diisi ulang.
* **Berkas di atas panduan ukuran** hanya mendapat baris pemasangan sesuai batasan (`work_desk_service` 1631+, `approval_backlog_service`, `scheduler_service`, `permissions_config` +11 baris pola G1B, `analytics_engine` 771).

## 9. Dokumen yang diperbarui di Tahap 2

`ENTITY_REGISTRY.md` (blok `customers`: `keep_until`, `verification`, kode galat baru; koleksi baru `customer_dormancy_cases`, `customer_claim_requests`),
`docs/KN_17_SALES_FORCE_CRM.md` §3b, `docs/KN_13_NAVIGATION_MAP.md` (bagian PLB Tahap 2 + izin `customer.verify`), `docs/KN_32_GLOSARIUM_BAHASA_ANTARMUKA.md` §9.42,
`CODEBASE_MAP.md` (dibangkitkan ulang), `memory/PRD.md`, `SESSION_HANDOFF.md`, `memory/SESSION_HANDOFF.md`, peta endpoint → izin `frontend/src/features/__tests__/data/petaEndpointIzin.json`.
Gelombang perbaikan review akhir: berkas ini, `ENTITY_REGISTRY.md` (pengunci verifikasi, jawaban metadata, kasus/permintaan basi & gabung),
`docs/KN_17_SALES_FORCE_CRM.md` §3b, `docs/KN_13_NAVIGATION_MAP.md` (penerima `customer.verify`), `docs/KN_32_GLOSARIUM_BAHASA_ANTARMUKA.md` §9.42,
peta endpoint dan `CODEBASE_MAP.md` (dibangkitkan ulang, cap `1ca716ef`).
`docs/reviews/**` dan `docs/pelatihan/**` tidak disentuh.
