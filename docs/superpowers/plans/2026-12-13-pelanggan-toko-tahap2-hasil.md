# Hasil — Pelanggan = toko jelas, Tahap 2 (fitur klien T1–T5)

Rencana: `docs/superpowers/plans/2026-12-13-pelanggan-toko-tahap2.md` · Spec: `docs/superpowers/specs/2026-12-11-pelanggan-toko-design.md`
(disetujui pemilik 11 Des 2026; Tahap 2 = §8 T1–T5, perilaku §6.1–§6.8, kriteria terima §9) · Dasar: Tahap 1
(`docs/superpowers/plans/2026-12-11-pelanggan-toko-tahap1-hasil.md`) · Dikerjakan 13 Des 2026 langsung di `main`
(`e31a05d4..e4e92304` + commit dokumen ini), atas persetujuan eksplisit pemilik, **belum di-push, belum di produksi**.
Yang merah ditulis merah.

## 1. Ringkasan untuk pemilik

* Delapan permintaan klien terpenuhi di kode:
  1. sales mencari toko dan langsung melihat pemegang serta belanja terakhirnya (pemilih toko di server, di POS, checkout, pesanan khusus, sampel, dan HP);
  2. toko tanpa belanja ditangani menurut pengaturan per PT (laporan, antrean keputusan manajer, atau lepas otomatis) lewat tugas harian 06.30 WIB;
  3. toko dipindah sales/PT dari layar (detail toko dan meja Admin Sales) dengan riwayat pemegang;
  4. toko lepas bisa diajukan pegang oleh sales dan diputus Admin Sales;
  5. toko baru bisa diverifikasi dengan foto depan toko + lokasi HP (diputus orang lain);
  6. pemilik melihat pergerakan toko per sales (tab baru di hub CRM, bisa diunduh CSV);
  7. Tanya KN memakai hitungan yang sama dengan layar;
  8. umur piutang per sales tidak lagi mencampur status kredit toko.
* **Semua pengaturan baru bawaannya mati / "Hanya laporan"**: tanpa tindakan pemilik, perilaku sehari-hari sama dengan Tahap 1. Langkah menyalakan ada di §7.
* **Uji penuh `tests_mem`: **5693 lulus, 31 gagal**, 3 dilewati, 3 xfail. 25 kegagalan = daftar lama (juga gagal sebelum rencana); **6 butir BARU dari Tahap 2** (5 nyata + 1 artefak lingkungan, §3) — **merah akibat Tahap 2, diperbaiki di gelombang perbaikan review akhir**. Jangan dibaca "0 kegagalan baru".**
* **Gate `--quick`: **tidak ada pelanggaran baru** menurut `bandingkan_pelanggaran_gate.py`; 14 gate merah (semua merah juga di garis dasar, kecuali `config_wiring` dan `codebase_map SELF-TEST` yang bukan dari Tahap 2, §4).**
* Uji lingkungan A terarah: 13 berkas pembuat pesanan: 103 lulus, 22 gagal, 3 galat — **tidak ada kegagalan dari `NAMA_TOKO_BELUM_SAH` maupun `TOKO_BELUM_TERVERIFIKASI`** (§5).
* Sebelum deploy: pemilik membaca §7 (khususnya peringatan bahwa `pelanggan.verifikasi_sebelum_order` hanya mengunci toko yang didaftarkan sesudah tanggal berlaku).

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
| T13 | Dokumen + hasil (berkas ini) + peta endpoint dibangkitkan ulang | `[PLB-T13] Dokumen + hasil Tahap 2 pelanggan/toko` |

Modul baru: `customer_picker`, `customer_dormancy`, `customer_dormancy_cases`, `customer_dormancy_job`, `customer_claims`,
`customer_verification`, `customer_movement`, `customer_desk_queues`; komponen layar `TokoPicker`, `MobileTokoPicker`,
`SalesTujuanFields`, `AssignSalesDialog`, `DormancyDecisionDialog`, `ClaimRequestDialog`/`ClaimDecisionDialog`, `VerificationCapture`/`VerificationDecisionDialog`,
`CustomerMovementView`. Koleksi baru: `customer_dormancy_cases`, `customer_claim_requests`; field baru `customers.verification` (dan `keep_until` kini dibaca).
Pintu `customer_ownership.pindah_pengelola` mendapat parameter opsional `harap_sales_id` (penjaga atomik; 409 `GANTI_BERSAING`).

## 3. Hasil uji (pohon ``e4e92304` (kode; commit dokumen ini hanya menambah dokumen dan peta endpoint)`)

| Uji | Hasil |
|---|---|
| Peta endpoint → izin (Step 1b) | dibangkitkan ulang (800 endpoint); `test_G3A_T6_panel_403` + `test_G2C2_T5_sapuan_alat`: **15 lulus** (dua tes peta yang merah sejak sebelum Tahap 1 kini hijau) |
| `tests_mem` penuh (`-n 0`, kontainer `kn-plg-uji`) | **5693 lulus, 31 gagal**, 3 dilewati, 3 xfail (2421 dtk = 40 mnt 21 dtk), salinan kode `e4e92304` (plus salinan `frontend/src` segar untuk tes yang membaca layar).
Dibandingkan dengan 30 kegagalan lama Tahap 1 §12:
* **25 kegagalan lama, sama** (juga gagal di `e31a05d4`): `G3C_FX_I4` U1 (1), `G4E_T6` lewat tenggat (1), `G6A_T8` (11), `G6A_T9` (4), `G6C_T8` U4 (1), `KB3_1` U13 (1), `PYT3_aturan_hitung` (3), `PYT3_setara` (2), `TZ17` (1).
* **Sembuh / tidak merah lagi:** `G2C2_T5` SW06 dan `G3A_T6` peta izin (peta dibangkitkan ulang, Step 1b: 15 lulus), `G3D` inventaris, `PK33` U6, dan `G4C_T8_U8` (tergantung jam; dijalankan di luar 00.00–07.00 WIB).
* **BARU, disebabkan Tahap 2 — merah akibat Tahap 2, diperbaiki di gelombang perbaikan review akhir** (5 tes; semua lulus di `e31a05d4`, diverifikasi dengan salinan `git archive` di kontainer):
  * `test_G3C_T4_meja::test_G3C_T4_U4_setiap_antrean_meja_terdaftar` — antrean `verifikasi_toko` belum masuk `nominal_registry.ANTREAN`;
  * `test_KFT6_pengalihan::test_U15_statik` — `customer_verification` memberi konstanta `AKSI_KONTROL`, bukan literal `"customer_verify"`;
  * `test_PRT9_izin_bawaan::test_U01_izin_efektif_sama_dengan_sebelum` — izin `customer.verify` belum dicatat sebagai penambahan;
  * `test_KFIN01_finance_setara_manajer` U1 dan U3 — peran Finance belum memegang `customer.verify` sedangkan manajer sudah (melanggar K-FIN-01).
* Artefak lingkungan: `test_KPT9_hub_pengaturan::U01` gagal dengan "ID menu tidak dikenal frontend: customers-movement" karena `frontend/src` di kontainer basi; **lulus** setelah `frontend/src` disalin (KPT9 + KFT6 lainnya 22 lulus).
Tidak ada kegagalan lain di luar daftar di atas. |
| Jest `crm\|sales/mobile\|pos\|sales_admin\|approvals\|__tests__` | **385 dari 387 suite lulus; 2 suite gagal (5 tes) — merah akibat Tahap 2, diperbaiki di gelombang perbaikan review akhir:** `config/__tests__/kfin01FinanceSetaraManajer.test.js` (1 tes; Finance belum memegang `customer.verify`) dan `config/__tests__/roleReach.test.js` (4 tes, satu per peran admin/manager/sales/sales_admin: "tidak ada layar tujuan BARU selain penambahan tercatat" — `customers-movement` belum dicatat).
Jalannya: Docker Desktop macet dua kali (API 500), jadi dijalankan dalam dua kelompok `--maxWorkers=2` ke log di host (pola `__tests__` = 387 suite): kelompok 1 = 211 suite (7 gagal, semuanya kehabisan waktu 5 dtk karena beban — `g3e2Penyusutan`, `kartuPihak1Pemasok`, `lb7RincianPesanan`, `mejaG3Gudang`, `pk13MoneyConfirm` — ditambah kedua suite nyata di atas); kelompok 2 = 176 suite sisanya (174 lulus, 2 gagal beban: `mejaKonfirmasiPajak`, `pk40MasaPajak`; 1314 tes lulus). Sembilan suite gagal diulang sendirian (`--maxWorkers=1`): **7 lulus** (waktu habis karena beban), 2 tetap merah (yang nyata). Kelompok 1 terpotong sebelum ringkasan, jadi jumlah tes kelompok itu tidak tercatat. |
| `verify_data_integrity --only INV-PLG,INV-BAL,INV-APPR` (DB dev, baca-saja) | INV-PLG-01 PASS, INV-PLG-02 PASS (20 pelanggan), INV-BAL-01 PASS (30 saldo = hitung ulang) + WARN (1 saldo basi: pelanggan uji `TEST_D4_c_…`). **INV-BAL-02 FAIL: `ent_ksc` Δ 3.996.000** (piutang terkirim ≠ saldo akun piutang) — PASS di Tahap 1. Tahap 2 tidak menulis jurnal/saldo piutang; selisih berasal dari data dev (tes lingkungan A dan fixture `TEST_D4_*` dijalankan berulang kali di DB yang sama), tidak ditelusuri lebih jauh (dev, bukan kode). **INV-APPR:** `verify_data_integrity.py` tidak mengenal kunci `INV-APPR` (kunci sah tidak memuatnya); penjaga INV-APPR-01 sebenarnya `scripts/guardrails/verify_approval_queues.py`: 11 pelanggaran, semuanya pintu lama (`initial_registration` dan `makloon_orders`), **0 menyangkut pintu Tahap 2**; jumlah sama dengan yang dicatat T6/T8 di garis dasar `949e5af2`. |
| `verify_contract.py` | **CONTRACT OK** (`verify_contract.py --all`; tanpa `--all` skrip hanya mencetak bantuan). `customer_dormancy_cases` dan `customer_claim_requests` tidak muncul di daftar "Koleksi tidak dikenal" (terdaftar di ENTITY_REGISTRY; indeks unik sebagian `uq_dormancy_open`, `uq_claim_open` di `REQUIRED_UNIQUE_INDEXES`). |

## 4. Gate statik `bash scripts/gate.sh --quick`

Log mentah dan kuitansi tidak di-commit (`memory/GATE_RECEIPT.md` dikembalikan). Dijalankan sendirian di kontainer backend (`-w /app`), exit 1. Durasi yang tercatat (49002 dtk) tidak bermakna karena Docker/jam macet di tengah jalan.
* **Pembanding pelanggaran (`bandingkan_pelanggaran_gate.py`, garis dasar `2026-11-15_gate_ci.log`): HASIL: tidak ada pelanggaran baru.** Sisa lebih baik dari garis dasar (mis. `auth_coverage` 26 → 7, `entity_label` 2 → 1).
* Gate merah (14): `audit_i18n_id` (105 temuan vs 101 garis dasar; pembanding: tidak ada temuan baru), `guard:auth_coverage`, `guard:create_modal`, `guard:entity_label`, `guard:numeric_bounds`, `guard:ref_unlink`, `guard:to_list_bound` + SELF-TEST, `guard:warehouse_scope SELF-TEST`, `ux_audit --strict`, `validate_compliance` — semuanya juga merah di garis dasar. Dua merah yang **tidak ada di garis dasar** tetapi bukan dari Tahap 2:
  * `config_wiring` + SELF-TEST: satu kunci `kode:aset.piutang_pelepasan` "dibaca kode tanpa UI" — dari G6-C (commit sebelum `e31a05d4`), bukan dari kunci `pelanggan.*`;
  * `guard:codebase_map SELF-TEST`: artefak lingkungan (`gen_codebase_map.py --stdout` di kontainer butuh `git`, yang tidak terpasang); penjaga `guard:codebase_map` sendiri tidak merah.
* `guard:approval_queues` di dalam gate tidak melaporkan pelanggaran (terhenti `Cannot allocate memory` di kontainer); dijalankan ulang sendiri: lihat §3 INV-APPR (11 lama, 0 baru).

## 5. Uji lingkungan A (HTTP ke dev) yang membuat pesanan

Backend dev di-restart; 13 berkas `backend/tests` yang membuat pesanan (daftar yang sama dengan Tahap 1 §6a/§10: `f05`, `f06`, `f09_resubmit`, `f09_baris_dihapus`, `f10`, `l06`, `iter23`, `iter_so_override`, `iter275_g1`, `iter320`, `decisions_d4_http`, `fb02_logistics`, `iter270`) dijalankan langsung di `/app/backend` (3 mnt 40 dtk): **103 lulus, 22 gagal, 3 galat, 10 dilewati.**
* **Tidak ada kegagalan dari `NAMA_TOKO_BELUM_SAH` atau `TOKO_BELUM_TERVERIFIKASI`** (kode itu tidak muncul di log; pengaturan baru mati) maupun `TOKO_SALES_LAIN`/`TOKO_LEPAS`. `test_decisions_d4_http` lulus semua (K-01 hijau seperti §11 Tahap 1).
* Sisa merah, sejenis yang dicatat Tahap 1 (data dev, bukan aturan pesanan): `iter275` AlurB (konversi `yard→kg` tidak ada untuk produk terpilih; turunan `KeyError so_b`/`pr_ref`) dan AlurA/C/F turunannya, `TestOrientasi` 8/5 antrean (angka tes basi: antrean kini 14 dan 16, sudah >8/5 sebelum Tahap 2), `f06` (scan-pick wajib pindai roll), `f10` dp50 (stok/kredit data), `fb02_logistics` (6; sopir/galeri/404 data). **Tidak dibandingkan per tes dengan kode `e31a05d4`** (tidak ada backend dasar sementara kali ini); klasifikasi berdasar pesan galatnya.

## 6. Ruling yang diambil selama pelaksanaan

* R-P0 kerja langsung di `main` (persetujuan eksplisit pemilik) · R-P1 komponen bersama `SalesTujuanFields` (satu logika pilih PT + sales) ·
  R-P2 permintaan pegang yang sudah diputus memakai kode `KASUS_SUDAH_DIPUTUS`.
* T2: field ringkas checkout rata di tingkat baris pemilih; toko lepas bisa dipilih pengguna PT (kasir/admin: `bisa_pilih=True`, pemilih tidak boleh lebih ketat dari server);
  sales tetap terkunci (403 `TOKO_LEPAS`) dan jalannya "Ajukan pegang".
* T3: kartu pelanggan checkout membawa PIC dari pemilih; pemilih pesanan khusus mengikuti PT pesanan (KP-5).
* T5: pintu `pindah_pengelola` menerima `harap_sales_id` (lepas otomatis atomik: dua kali jalan di hari yang sama tidak melepas ganda); mode `laporan` tanpa pengingat tidak memindai toko.
* T6: `pertahankan` ditulis terakhir dan dibalik utuh bila gagal; dialog memuat ulang meja sesudah 409; antrean meja butuh `order.confirm` + `sales_force.assign` + `customer.view`.
* T8: permintaan pegang disetujui dengan `harap_sales_id=""`; toko sudah dipegang lewat jalur lain → `TOKO_SUDAH_DIPEGANG` + permintaan `dibatalkan`; `Exception` bukan `BaseException`.
* T9: izin `customer.verify` bawaan untuk admin, manajer, dan Admin Sales (spec §6.7; rencana yang menyebut hanya pemegang `sales_force.assign` keliru); aksi kontrol dua orang `customer_verify`
  (pemutus ≠ pengirim foto); toko tanpa `created_at` = toko lama (tidak terkunci); lat/lng divalidasi (`LOKASI_TIDAK_SAH`); foto kosong/hilang = `FOTO_LOKASI_WAJIB`.
* T10: metadata verifikasi membawa `pengambil_adalah_anda` (peringatan di muka bagi pengirim foto); pesan geolokasi per kode galat.
* T11: periode inklusif WIB (bawaan bulan berjalan); penagihan per sales = definisi capaian insentif (`JenisUangPerSales`), bukan hanya `kas`; galat tanggal 400 `TANGGAL_TIDAK_SAH`.
* Keputusan perancang Tahap 2 (rencana §"Keputusan perancang", bisa dikoreksi pemilik): pemilih mencari toko PT pesanan; alamat `GET /api/customer-picker`; "Pertahankan" tidak memutar
  kepemilikan; lepas otomatis tetap meninggalkan kasus `dilepas` oleh Sistem; Pusat Persetujuan menampilkan tiga antrean lalu membuka meja Admin Sales; ekspor laporan = CSV daftar;
  `wajib_foto_lokasi` dijaga di form + endpoint unggah (bukan pembuatan toko); pemutus verifikasi ≠ pengambil foto; tugas harian 06.30 WIB.

## 7. Langkah pemilik

Semua pengaturan di **Pengaturan › Penjualan › Pelanggan** (per PT; izin `settings.manage`). **Bawaan semuanya mati / "Hanya laporan"** — tidak ada yang berubah sampai pemilik menyalakannya.

| Pengaturan | Bawaan | Cara menyalakan dan dampaknya |
|---|---|---|
| Batas hari toko tanpa belanja (`pelanggan.hari_tanpa_belanja`, 7–365) | 60 hari | Ubah angkanya bila 60 tidak cocok. Hanya menentukan kapan toko dihitung "tanpa belanja" (laporan pergerakan, Tanya KN, dan tindakan di bawah). Bertanggal: berlaku mulai tanggal yang dipilih. |
| Tindakan untuk toko tanpa belanja (`pelanggan.tindakan_tanpa_belanja`) | Hanya laporan | **Masuk antrean keputusan manajer**: tiap pagi 06.30 WIB toko yang lewat batas menjadi kasus di meja Admin Sales (Pertahankan N hari / Pindah sales-PT / Lepas); pemegang tidak berubah sampai ada keputusan. **Lepas dari sales otomatis**: toko langsung tanpa pemegang, tercatat di riwayat pemilik oleh "Sistem", sales lama diberi tahu — nyalakan hanya sesudah mencoba mode antrean dan setuju dengan batas harinya. Angka bulan lalu tidak berubah (atribusi bertanggal). |
| Pengingat ke sales sebelum batas (`pelanggan.hari_pengingat_sebelum`, 0–60) | 0 (mati) | Isi N bila sales perlu diberi tahu N hari sebelum batas (satu notifikasi per masa tanpa belanja). Tidak mengubah pemegang dan tidak membuat kasus. |
| Wajib foto toko + lokasi saat daftar (`pelanggan.wajib_foto_lokasi`) | Mati | Bila menyala, form daftar toko (web dan HP) menunggu foto depan toko + lokasi HP sebelum tombol simpan aktif, dan bukti tanpa lokasi ditolak (400 `FOTO_LOKASI_WAJIB`). Tidak mengubah toko yang sudah terdaftar; server tidak menolak pembuatan toko itu sendiri (buat dan unggah dua permintaan). |
| Toko baru wajib terverifikasi sebelum order (`pelanggan.verifikasi_sebelum_order`) | Mati | Bila menyala sejak tanggal T, **hanya toko yang didaftarkan SESUDAH T** dan belum terverifikasi ditolak saat dipesan (409 `TOKO_BELUM_TERVERIFIKASI`) sampai Admin Sales/manajer menyetujui foto + lokasinya. **Toko lama (didaftarkan sebelum T), pesanan lanjutan (pengganti retur, konversi pesanan khusus), dan walk-in tidak pernah terkunci**, dan pesanan yang sedang berjalan tidak terpengaruh. Tanggal berlaku dipilih pemilik; jangan memilih tanggal mundur bila toko lama tidak boleh terkunci. |

Catatan operasional:
1. **Peran Admin Sales bawaan** melihat antrean "Verifikasi toko" (izin `customer.verify`) tetapi **tidak** antrean "Toko tanpa belanja" dan "Permintaan pegang" — dua antrean itu butuh `sales_force.assign` (bawaan admin dan manajer). Beri izin itu ke peran Admin Sales di Pusat Pengaturan bila meja itu yang memutus.
2. **Pemutus verifikasi harus orang lain dari pengirim foto** (kontrol dua orang `customer_verify`, bawaan 2 orang; admin boleh dikecualikan oleh aturan kontrol bawaan). Atur di Pengaturan › Persetujuan › Kontrol dua orang (kunci `kontrol.customer_verify.min_orang`).
3. **Tanya KN "penagihan per sales" kini mengikuti definisi capaian insentif** (jenis uang masuk per sales dari `JenisUangPerSales`), jadi angkanya sama dengan layar insentif; keterbatasan dicatat di peringatan hasil: `isi_pencairan=semua_baris` dan `pemilik_angka=pemilik_pelanggan` hanya komentar kode, rekonsiliasi `incentive_facts` tetap `kas` (lama).
4. **Skrip pelatihan di luar rencana ini ikut basi:** `docs/pelatihan/.../A1_order_to_cash.js` dan `S3_situasi_penjualan.js` masih memperlakukan `pos-customer-select` sebagai `<select>`, padahal pemilih POS kini pencarian di server (`TokoPicker`). Pemilik/pelatih perlu memperbarui skrip itu (bukan bagian rencana; `docs/pelatihan/**` tidak disentuh).
5. Pelatihan: klien perlu tahu kata di layar — "Dipegang: {sales}", "Ajukan pegang", "Tanpa belanja {n} hari", "Kirim foto toko" (glosarium `KN_32` §9.42).
6. Seperti Tahap 1: deploy hanya atas perintah pemilik; `pelanggan_rapikan.py --cek` produksi (Tahap 1 §7) tetap prasyarat. Indeks baru ditulis lewat `indexes.py` (kasus tanpa belanja, permintaan pegang, `verification.status`, `valid_from` riwayat) — dibuat otomatis saat backend start.

## 8. Yang ditunda (ringkas; daftar lengkap per tugas di dokumen keputusan)

* **Data & atomisitas:** kasus + notifikasi tak atomik (notifikasi gagal tak diulang); lepas sukses tetapi sisip kasus gagal → toko lepas tanpa kasus; crash antara klaim dan aksi kasus meninggalkan kasus tertutup tanpa aksi (perlu transaksi);
  foto verifikasi lama yatim saat kirim ulang; lat terisi tanpa lng (atau sebaliknya) tersimpan sebagian saat pengaturan mati; indeks `verification` tidak parsial (utang `INDEX_SPECS`).
* **Kinerja:** `daftar_toko_pt` & `tutup_kasus_basi` memuat semua toko PT di memori; pembangun antrean meja selalu kueri ≤ 200 dan hitungan terpotong 200; `_baca_toko` dan `_peralihan` laporan pergerakan menumpuk di memori; tanpa kompresi/batas ukuran foto di klien.
* **Layar:** `credit_note` belum tampil di umur piutang per sales (pil "—"); `MobileTokoPicker` memakai penyeleksi anak yang rapuh (usul prop `inline`) dan kehilangan `autoFocus`; sakelar "Pindah ke PT lain" tampil walau tak ada PT lain;
  `inboxTabs` tak diubah (tiga antrean baru di kelompok "lainnya"); `teksGalat` tab pergerakan tanpa `apiErrorText`; `loadSummary` tanpa penjaga urutan respons; "Minta Harga Khusus" HP tetap daftar `for_order`.
* **Keterbatasan produk:** `days` eksplisit di laporan pergerakan memakai ≥ dan mengabaikan `keep_until` tanpa penjelasan ke pengguna; antrean tanpa belanja/permintaan pegang tak terlihat Admin Sales bawaan (lihat §7); dokumentasi masih menyebut `UANG_MASUK_KINDS` di beberapa tempat.
* **Tes yang belum ada:** tes integrasi relasi `tim` pemilih dan kebocoran lewat HTTP; `CheckoutDrawer`/`SalesPortal`/`MobileCartSheet`/`MobilePricelist` tanpa jest pemasangan; jalur gagal unggah & `VerificationCardSlot`; kalah-CAS dua pemutus verifikasi;
  periode lintas bulan dan pindah PT di tengah periode pada laporan; kegagalan notifikasi/tulis akhir `pertahankan`; galat per toko mode lepas dan kelompok > 1000 pada tugas harian.
* **Dari Tahap 1 (tetap):** `incentive_facts.py:634` rekonsiliasi `kas`; `fact_ar_daily` lama tidak diisi ulang.
* **Berkas di atas panduan ukuran** hanya mendapat baris pemasangan sesuai batasan (`work_desk_service` 1631+, `approval_backlog_service`, `scheduler_service`, `permissions_config` +11 baris pola G1B, `analytics_engine` 771).

## 9. Dokumen yang diperbarui di Tahap 2

`ENTITY_REGISTRY.md` (blok `customers`: `keep_until`, `verification`, kode galat baru; koleksi baru `customer_dormancy_cases`, `customer_claim_requests`),
`docs/KN_17_SALES_FORCE_CRM.md` §3b, `docs/KN_13_NAVIGATION_MAP.md` (bagian PLB Tahap 2 + izin `customer.verify`), `docs/KN_32_GLOSARIUM_BAHASA_ANTARMUKA.md` §9.42,
`CODEBASE_MAP.md` (dibangkitkan ulang), `memory/PRD.md`, `SESSION_HANDOFF.md`, `memory/SESSION_HANDOFF.md`, peta endpoint → izin `frontend/src/features/__tests__/data/petaEndpointIzin.json`.
`docs/reviews/**` dan `docs/pelatihan/**` tidak disentuh.
