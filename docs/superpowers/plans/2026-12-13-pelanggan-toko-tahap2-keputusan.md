# Tahap 2 pelanggan/toko — keputusan pelaksana & temuan kecil yang ditunda

Rencana: `docs/superpowers/plans/2026-12-13-pelanggan-toko-tahap2.md` · Hasil: `…-tahap2-hasil.md` ·
Rancangan: `docs/superpowers/specs/2026-12-11-pelanggan-toko-design.md` · Tahap 1: `…-tahap1-keputusan.md`.

Dokumen ini menyalin **utuh** buku catatan pelaksanaan (dihapus sesudah Tahap 2 selesai) untuk dua hal yang diputuskan
pelaksana atas nama pemilik selama Tahap 2 (Task 0–13 + gelombang perbaikan review akhir, `e31a05d4..4718b155`):

1. **Keputusan pelaksana** — setiap butir: apa yang diputuskan, alasannya, dan biayanya bila keputusan itu salah.
   Pemilik membaca dan membatalkan yang keliru; tiap keputusan bisa dikerjakan ulang.
2. **Temuan kecil yang ditunda** — temuan pemeriksa yang tidak wajib diperbaiki sebelum dipakai. Penilaian ulang
   per butir oleh pemeriksa akhir dicatat di §2.2.

Penanda: `Task N` = tugas rencana; `I`/`M` = temuan Penting/Kecil pemeriksa; `R-P…` = keputusan pengendali sebelum mulai.
Butir §1.1 disalin apa adanya; §1.2 diterjemahkan dari catatan berbahasa Inggris.

## 1. Keputusan pelaksana

### 1.1 Selama tugas (Task 0–13)

- R-P0: kerja langsung di `main` — pemilik menyetujui eksplisit; biaya bila salah: commit di main (belum di-push, bisa
  dipindah ke cabang).
- R-P1: Task 6 membuat `SalesTujuanFields.jsx` bersama, Task 7 memakainya — rubrik melarang duplikasi blok logika;
  biaya bila salah: satu komponen kecil tambahan.
- R-P2: permintaan pegang yang sudah diputus = `KASUS_SUDAH_DIPUTUS` (teks "Kasus ini …") — satu arti "sudah diputus";
  biaya bila salah: kata "kasus" untuk permintaan.
- Task 2 Ruling (sebelum review): field ringkas checkout DIRATAKAN ke tingkat baris (rencana: "Baris dengan bisa_pilih juga
  membawa field ringkas … phone, addresses, …"; Task 3 menyerahkan `row` langsung ke checkout yang membaca `addresses` di
  tingkat atas) — biaya bila salah: satu tingkat objek.
- Task 2 Ruling (review M3 dinaikkan): toko `lepas` untuk pengguna yang `can_access_customer(UBAH)` (admin/kasir/PT) =
  `bisa_pilih=True`, `kunci=""` (relasi tetap `lepas` sebagai label) — pemilih tidak boleh lebih ketat dari server; kasir
  menjual ke toko lepas tidak boleh terkunci (anti-sasaran §3 "mengunci operasional"); cacat rencana (urutan relasi) —
  biaya bila salah: admin bisa memilih toko lepas (server memang mengizinkan). + M1 komentar server.py dipindah (sepele).
- Task 3 Ruling: M1 (`CreateSpecialOrderForm` tanpa `entityId` → pemilih tak mengikuti PT pesanan, KP-5) dinaikkan ikut
  putaran ini — biaya ~0.
- Task 5 Ruling (I1): pintu `pindah_pengelola` mendapat parameter opsional `harap_sales_id: str | None = None`; bila diisi dan
  pemegang yang dibaca ≠ harapan → 409 `GANTI_BERSAING` (pesan yang ada); CAS tetap pada nilai baca → atomik. Tugas harian
  memanggil dengan `harap_sales_id=row["sales_id"]`, menangkap GANTI_BERSAING sebagai "sudah berubah" (lewati, tanpa kasus,
  dicatat di detail). Dipakai juga Task 6 (owner_sales_id kasus) & Task 8 (harapan "") — satu penjaga atomik di pintu —
  biaya bila salah: satu parameter opsional di pintu Tahap 1 (pemanggil lama tak berubah).
- Task 5 Ruling (M3 dinaikkan): mode `laporan` tanpa pengingat tidak memindai toko (hanya `tutup_kasus_basi`) — bawaan
  pemilik = laporan, jadi pemindaian harian sia-sia di semua PT — biaya ~0.
- Task 6 Rulings:
  - M1 dinaikkan: `pertahankan` menulis `keep_until` sebelum audit/notifikasi → gagal di tengah membalik kasus tetapi
    `keep_until` tertinggal → percobaan ulang 409 menyesatkan. Perbaiki: kembalikan `keep_until` lama di jalur revert
    (atau tulis terakhir) — biaya ~0.
  - M6 dinaikkan: dialog sesudah 409 tidak memuat ulang meja → panggil penyegar — biaya ~0. M8 baris pemasangan panjang
    dipecah (sepele).
  - M3 diterima: antrean meja `toko_tanpa_belanja` butuh order.confirm + sales_force.assign + customer.view (konvensi
    meja); peran sales_admin bawaan tak melihat — yang memutus memang pemegang assign (manajer/admin) — biaya bila salah:
    Admin Sales tanpa assign tidak melihat daftar kasus (bisa diberi izin lewat Pusat Pengaturan).
  - M4 diterima: inboxTabs tak diubah; antrean di Pusat Persetujuan membuka `sales-admin-desk` (keputusan perancang 5) —
    biaya: antrean tampil di kelompok "lainnya".
- Task 8 Ruling (M1, M2, M4, M6 dinaikkan; murah, kebenaran): `_kembalikan` menangani DuplicateKeyError (permintaan baru
  di sela) → tandai `dibatalkan` dengan alasan jelas; `ajukan` tidak mengembalikan dokumen yang tak tersimpan (coba sisip
  sekali lagi atau 409 PERMINTAAN_PEGANG_ADA); `except BaseException` → `except Exception` di customer_claims DAN di
  customer_dormancy_cases (pola sama Task 6); baris 230 karakter dipecah — biaya ~0.
- Task 9 Ruling (sebelum review): spec §6.7 "Persetujuan Admin Sales / manajer" mengikat → izin bawaan `customer.verify`
  juga untuk peran bawaan Admin Sales (`sales_admin`), bukan hanya pemegang `sales_force.assign` (cacat rencana Global
  Constraints) — pengecualian `verifikasi_toko` untuk sales_admin di test_G2C2_T1 dibuang; teks TOKO_BELUM_TERVERIFIKASI
  sudah menyebut Admin Sales — biaya bila salah: satu baris data izin.
- Task 9 Ruling (dinaikkan): M3 toko tanpa `created_at` = toko lama (tidak terkunci; anti-sasaran §3); M4 lat/lng wajib
  terbatas (`isfinite`, ±90/±180) → 400 bila salah; M1 foto tidak ada/kosong → 400 `FOTO_LOKASI_WAJIB` (seragam);
  M6 ekstensi diturunkan dari content-type tervalidasi; M7 baris `_queue` dipecah — biaya ~0.
- Task 10 Ruling (I1): metadata GET verification menambah `pengambil_adalah_anda` (bool, dihitung server); dialog menampilkan
  di muka `Foto ini Anda kirim sendiri. Verifikasi perlu diputus orang lain.` (tombol tetap — server yang memutus, admin
  bisa dikecualikan aturan kontrol dua orang) + jest bahwa galat dual control tampil jelas. Ikut dinaikkan (murah): M1
  blob URL dibuat hanya bila dialog masih hidup; M2 pesan geolokasi per kode (timeout/tidak tersedia ≠ izin ditolak);
  M4 tutup form lewat X/backdrop sesudah toko tersimpan memanggil onSaved.
- Task 11 Ruling (dinaikkan, murah): galat tanggal 400 router dalam bentuk `{code:"TANGGAL_TIDAK_SAH", message:"Tanggal
  harus berformat TTTT-BB-HH."}` (batasan global bentuk galat); + satu tes 403 tanpa customer.view.

### 1.2 Review akhir dan gelombang perbaikan

- Review menyeluruh (kode Task 0–12, `83deb6c0..e4e92304`) dijalankan **bersamaan** dengan penutupan Task 13, bukan
  sesudahnya — Task 13 hanya dokumen dan hasil uji, dan diperiksa sendiri oleh review tugas; pemilik menjanjikan klien
  Kamis 17 Des — biaya bila salah: pemeriksa akhir tidak melihat perubahan dokumen Task 13 (ditutup oleh review Task 13).
- Gelombang perbaikan mencakup I1–I7 + M1 (teks "Admin Sales/manajer") + M2 (hanya teks placeholder) + M3 + M4 (permintaan
  pegang basi ditutup, tidak berputar) + M5 + M6 + M7 + M9 (hanya bila kartu sudah tahu hak ubah) + T12 (penjaga urutan
  `loadSummary`); M2 bagian penandaan, M8, M10 tetap ditunda; M11 masuk dokumen hasil sebagai bacaan wajib sebelum
  deploy — perbaikan kebenaran/keamanan yang murah sebelum deploy Kamis; sisanya kosmetik atau butuh keputusan
  rancangan — biaya bila salah: butir yang ditunda muncul sebagai gangguan kecil di layar.
- I6 diperbaiki tuntas (pemegang pada akhir periode dari riwayat pemegang, belanja periode menurut sales di pesanan,
  "tanpa belanja" dihitung per min(akhir periode, hari ini)) alih-alih mengganti nama kolom — KP-2 (angka lama milik
  sales saat itu) dan spec §6.6 sudah memutuskannya, jadi tidak perlu bertanya ke pemilik — biaya bila salah: lebih
  banyak kode di gelombang terakhir (diperiksa oleh review ulang).
- I4: pengunci verifikasi berlaku bila pengaturan menyala pada saat toko didaftarkan **dan** menyala hari ini — pemilik
  wajar mengharapkan "dimatikan = tidak ada yang terkunci" — biaya bila salah: mematikan pengaturan juga melepas toko
  yang didaftarkan selama pengaturan menyala (memang dirancang begitu).
- Keputusan Task 9 tentang izin verifikasi dikoreksi: Finance juga mendapat `customer.verify` (K-FIN-01, keputusan
  pemilik 17 Nov: Finance setara Manajer) — biaya bila salah: Finance bisa memverifikasi toko, sama seperti Manajer.
- Review ulang gelombang perbaikan: semua temuan beres (M9 tidak dikerjakan, sesuai syarat brief). Satu temuan Penting
  baru — `test_PLB9_U10` membaca jam sungguhan sehingga merah mulai 10 Jan 2027 WIB — dan dua kalimat keliru di dokumen
  hasil (§7 catatan 1 peran kustom, §3.2 jest) diperbaiki pengendali dalam satu commit kecil uji + dokumen (`4718b155`),
  bukan gelombang perbaikan kedua; PLB9 15 lulus di kontainer uji — biaya bila salah: perubahan kecil uji/dokumen tanpa
  review terpisah.
- Celah balapan beberapa milidetik saat gabung toko (I3), dua tepi notifikasi ringkas (I7), dan biaya laporan periode
  lampau (I6) diparkir sebagai temuan kecil (§2.2) — jarang, pulih dengan mengulang, 14 toko produksi — biaya bila
  salah: sesekali 500 saat gabung yang pulih bila diulang; ringkasan ganda; laporan periode lampau lambat bila toko banyak.
- Temuan di luar cakupan review ulang (hitungan hari beku di lencana 360/Pusat Persetujuan; kalimat KN_32/KN_17 yang
  hanya menyebut Admin Sales; permintaan pegang terbuka pada toko yang sudah dipegang tetap di antrean sampai diputus)
  diparkir sebagai temuan kecil — kosmetik/dokumen; memutusnya menutup dengan benar — biaya bila salah: satu kasus
  tampil dengan dua hitungan hari; kalimat dokumen kurang tepat.


## 2. Temuan kecil yang ditunda

### 2.1 Selama tugas (disalin apa adanya)

- Task 1: minor (deferred): `credit_note` belum ditampilkan layar (ARAgingView menampilkan pil "—"; layar tidak mengirim
  sales_id); dua `row.update` terpisah; `_credit_status` tetap dihitung lalu ditimpa pada mode sales.
- Task 2: minor (deferred): `_bentuk_hp` privat diimpor dari customer_write_service; tes relasi `tim` & kebocoran lewat
  HTTP belum ada; urutan `name` peka huruf besar; urutan docstring "2a".
- Task 3: minor (deferred): CatalogueCreateModal state `form.customer_id` mati & galat GET toko awal ditelan; tes picker tanpa
  "Muat lagi"/jawaban basi/entity_id; tanpa tes pemasangan CheckoutDrawer/SalesPortal; nama fixture "Toko Toko Michi".
- Task 3: minor (deferred): tak ada tes FE yang mengunci `entityId` di CreateSpecialOrderForm; PT pesanan khusus ditentukan
  server (pemilih memakai selectedEntity).
- Task 4: minor (deferred): penyeleksi anak `[&>div>div]` di MobileTokoPicker rapuh (lebih baik prop `inline` di
  TokoPicker); gulir bersarang di MobileCustomerBar; `autoFocus` kolom cari hilang di HP; tes MobileCartSheet/MobilePricelist
  belum ada; Daftar Harga HP kini mengunci toko sales lain (sales sebelumnya juga hanya melihat tokonya lewat scope_query);
  "Minta Harga Khusus" (MobileFieldViews) tetap daftar for_order.
- Task 5: minor (deferred): kasus & notifikasi tak atomik (notifikasi gagal tak diulang); lepas sukses tapi sisip kasus gagal
  → toko lepas tanpa kasus (ref riwayat menggantung); daftar_toko_pt & tutup_kasus_basi memuat semua di memori; pergantian
  antrean→laporan membiarkan kasus terbuka (disengaja, perlu docstring); jendela pengingat di job (sebaiknya fungsi di
  customer_dormancy); impor `dorm._PROYEKSI` privat; tes: galat per toko mode lepas, toko blocked, kelompok >1000,
  antrean→laporan.
- Task 6: minor (deferred): crash proses antara klaim & aksi meninggalkan kasus tertutup tanpa aksi (perlu transaksi);
  `SalesTujuanFields` cabang `params` tak terjangkau bila PT asal kosong → **bawa ke Task 7** (AssignSalesDialog toko tanpa
  PT); teks dampak pertahankan memakai `batas` baris antrean (bisa beda dari batas saat putus); pembangun antrean meja
  selalu kueri ≤200 & count terpotong 200; radio memanggil `pilih` dua kali; tes `_kembalikan` fallback, pindah_pt tanpa
  sales, kontrak baris antrean.
- Task 6: minor (deferred): bila tulis `keep_until` terakhir gagal, notifikasi & audit "dipertahankan" sudah ada padahal
  dibalik (langka); audit dobel pada percobaan ulang; tes kegagalan notifikasi/tulis akhir belum ada.
- Task 7: minor (deferred): OwnerHistoryList docstring "terbaru di atas" tetapi urutan menaik (lebih berguna menurun);
  sakelar "Pindah ke PT lain" tampil walau tak ada PT lain (tombol mati tanpa penjelasan); tanpa tes integrasi 360 →
  dialog; komentar customerReassign.js:3 menyebut ReassignModal; test-id modal kartu berubah (reassign-* → assign-sales-*).
- Task 8: minor (deferred): tes cabang revert galat pintu non-bersaing & decide/ajukan lintas PT lewat HTTP; dialog klaim
  mirip DormancyDecisionDialog (ekstrak bila Task 10 menambah serupa).
- Task 9: minor (deferred): foto lama yatim saat kirim ulang; indeks verifikasi tidak parsial (utang INDEX_SPECS);
  permissions_config +11 baris (loop pola G1B); tes: 409 lewat endpoint pesanan, 403 pengirim bukan pemegang, kalah-CAS
  dua pemutus, catatan spasi saja.
- Task 9: minor (deferred): lat terisi lng kosong (atau sebaliknya) disimpan sebagian saat pengaturan mati.
- Task 10: minor (deferred): tanpa kompresi/batas ukuran foto di klien; simpan sempat aktif sebelum bendera tiba + panggilan
  settings/effective ganda; tanpa jest jalur gagal unggah & VerificationCardSlot; VerificationSendDialog sebiji berkas
  dengan VerificationCapture; inboxTabs tak diubah (sama Task 6/8).
- Task 10: minor (deferred): M4 tanpa jest langsung; bukti uji backend di laporan kurang rinci (PLB9 13 lulus menurut balasan).
- Task 11: minor (deferred): `_baca_toko` menumpuk semua toko cakupan di memori & hitung ulang per halaman; `_peralihan`
  memuat semua peralihan periode lintas PT sebelum saring; `days` eksplisit ≥ & abaikan keep_until tanpa penjelasan ke
  pengguna; tes: periode lintas bulan, pindah PT di tengah periode, toko merged/blocked, filter not_in sales_person.
- Task 11: minor (deferred): peringatan hasil Tanya KN tidak menyebut keterbatasan `isi_pencairan=semua_baris` & `pemilik_angka=pemilik_pelanggan` (hanya komentar kode); dokumentasi masih menyebut UANG_MASUK_KINDS; incentive_facts.py:634 rekonsiliasi `kas` tetap (lama).
- Task 12: minor (deferred): `teksGalat` string mentah tanpa apiErrorText (403 teknis); `loadSummary` tanpa penjaga urutan
  respons (ringkasan basi bila filter cepat berganti); tes tipis (parameter, galat, fetchAll); `bulanBerjalan()` tiap
  render; header layar ≠ header CSV (disengaja).

### 2.2 Penilaian ulang pemeriksa akhir dan butir yang ditunda di review akhir

Pemeriksa akhir menilai ulang semua butir §2.1: **semua tetap ditunda**, kecuali `loadSummary` tanpa penjaga urutan
(Task 12) yang **sudah diperbaiki** (T12, `e784cf36`). Catatan tambahan pemeriksa:

- Task 11 (`_baca_toko` memuat semua toko lalu menghitung ulang per halaman; `_peralihan` memuat semua peralihan): aman
  di 14 toko produksi, tetapi **harus diperbaiki sebelum satu PT mencapai ±2.000 toko** — ekspor CSV (`fetchAll` per 200)
  membuat biayanya O(n²/200).
- Task 6: hitungan antrean meja terpotong 200 pada hari pertama mode antrean, sementara Pusat Persetujuan menampilkan
  jumlah sebenarnya.
- Task 7: urutan `OwnerHistoryList` dibalik (terbaru di atas) cukup satu baris kapan saja.

Ditunda dari review akhir:

- M2 (bagian penandaan): pemilih toko belum menandai toko yang akan ditolak penjaga pesanan (`NAMA_TOKO_BELUM_SAH`,
  atau `TOKO_BELUM_TERVERIFIKASI` bila pengaturan menyala) — sales baru tahu saat kirim pesanan. Teks placeholder sudah
  diperbaiki.
- M8: kasus yang ditutup basi karena PT menaikkan batas hari diberi alasan "Toko belanja lagi"; kasus terbuka milik PT
  yang dinonaktifkan tidak pernah ditutup.
- M9: tombol "Kirim foto toko" tampil bagi pemegang `customer.update` walau server mensyaratkan hak ubah atas toko itu —
  data kartu 360 tidak membawa hak ubah per toko; server menolak dengan 403 berpesan jelas yang tampil di pop-up.
- M10: layar pergerakan belum punya saringan "hari tanpa belanja" (spec §6.8); kolom "Kasus" hanya ada di CSV.
- M11: cek nama toko di pesanan (`NAMA_TOKO_BELUM_SAH`) tanpa pengaturan/jalan keluar — produksi 11 Des: 0 nama tidak
  sah. **Sebelum deploy:** baca bagian "nama toko tidak sah" dari `pelanggan_rapikan.py --cek` (hasil §7).
- I6 (batas yang diterima): untuk periode lampau, status toko dan tanggal "Pertahankan" dibaca keadaan hari ini (belum
  ada riwayatnya); "nilai belanja periode" di daftar toko tetap total toko, hanya hitungan ringkasan yang mengikuti sales
  di pesanan.
- Peta endpoint → izin: `GET /customer-claims` masih tercatat butuh dua izin (batas pemindai statik; hasil §8).
- I3 (review ulang): tugas harian dan `ajukan` permintaan pegang tidak memeriksa `merge_lock`; kasus/permintaan yang
  dibuka pada toko sumber di sela penutupan dan pemindahan rujukan masih bisa memicu E11000 → 500 `PESAN_BERHENTI`.
  Jendela milidetik; mengulang gabung memulihkan (kedua pembantu idempoten). Penguatan: lewati toko ber-`merge_lock`.
- I7 (review ulang): sales pemegang yang juga memegang `sales_force.assign` menerima dua ringkasan; proses mati di antara
  sisip kasus dan pengiriman ringkasan kini menghilangkan notifikasi satu PT (bukan satu toko) — perluasan butir Task 5
  "kasus & notifikasi tak atomik".
- I6 (review ulang, menambah catatan Task 11 "perbaiki sebelum ±2.000 toko"): periode lampau mengagregasi seluruh
  riwayat pesanan sebelum akhir periode per kelompok 1.000 toko, diulang tiap halaman; `_calon_pindahan` memakai
  `distinct` pada `customer_owner_history` tanpa indeks `(entity_id, terbuka, valid_to)`; `_belanja_per_sales` memuat
  semua pesanan periode di memori.
- Di luar cakupan: `GET /customers/{id}/dormancy-case` masih mengembalikan `days_without_order` beku (lencana 360 dan
  baris Pusat Persetujuan), sementara baris meja menghitung saat dibaca (M7) — satu kasus bisa tampil dengan dua angka.
- Di luar cakupan: KN_32 §9.42 dan KN_17 §3b masih menyebut "Admin Sales" saja sebagai pemutus permintaan pegang
  (teks layar sudah "Admin Sales/manajer").
- Di luar cakupan: permintaan pegang terbuka pada toko yang sudah mendapat pemegang lewat Pindah Sales tetap di antrean
  sampai diputus (memutusnya menutup dengan benar; tanpa penyapuan otomatis).
