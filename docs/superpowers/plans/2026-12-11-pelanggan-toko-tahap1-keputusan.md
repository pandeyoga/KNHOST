# Tahap 1 pelanggan/toko — keputusan pelaksana & temuan kecil yang ditunda

Rencana: `docs/superpowers/plans/2026-12-11-pelanggan-toko-tahap1.md` · Hasil: `…-tahap1-hasil.md` ·
Rancangan: `docs/superpowers/specs/2026-12-11-pelanggan-toko-design.md`.

Dokumen ini menyalin **utuh** buku catatan pelaksanaan (dihapus sesudah Tahap 1 selesai) untuk dua hal yang diputuskan
pelaksana atas nama pemilik selama Tahap 1 (14 tugas + gelombang perbaikan akhir, `e3b31752..79fe20e5`):

1. **Keputusan pelaksana** — setiap butir: apa yang diputuskan, alasannya, dan biayanya bila keputusan itu salah.
   Pemilik membaca dan membatalkan yang keliru; tiap keputusan bisa dikerjakan ulang.
2. **Temuan kecil yang ditunda** — temuan pemeriksa yang tidak wajib diperbaiki sebelum dipakai. Penilaian akhir per
   butir (wajib/ditunda) ada di tabel triase hasil §11 dan dicatat juga di bawah.

Penanda: `Task N` = tugas rencana; `I`/`M` = temuan Penting/Kecil pemeriksa; `R-…` = keputusan pengendali.

## 1. Keputusan pelaksana

- R0: Task 0 (commit spec+rencana, kontainer uji, garis dasar) dikerjakan pengendali sendiri — hanya pembukuan, tanpa
  kode produk — biaya bila salah: nihil.
- R1: Di `test_PLG1_identitas.py` tanda anyio dipasang per tes async (`@pytest.mark.anyio`), bukan `pytestmark` modul —
  agar tes sinkron tidak ikut ditandai — biaya bila salah: satu baris.
- R2: `pindah_pengelola`, bila pelanggan belum punya baris riwayat sama sekali, lebih dulu menulis baris `isi_awal`
  untuk pemegang lama (`valid_from = customer.created_at`, ditutup pada saat pindah) lalu baris baru — riwayat
  sebelum pindah pertama tidak hilang (spec §5.2 "riwayat utuh") — biaya bila salah: satu baris riwayat ekstra.
- R3: `pemilik_pada` untuk tanggal sebelum baris riwayat paling awal mengembalikan baris paling awal (bukan None) —
  pesanan yang `created_at`-nya mendahului `created_at` pelanggan (impor/seed) tetap punya pemilik — biaya bila salah:
  atribusi cadangan pesanan sangat lama.
- R4: Task 4 wajib membuang `pickLoc(f)`/`city` dari body PATCH di `CustomerFormModal` (alamat & lokasi sudah lewat
  endpoint alamat sejak Task 3) — biaya bila salah: form sunting gagal 400 `LEWAT_ALAMAT`.
- R5: `CustomerAddressPatch` ditaruh di `backend/schemas_crm.py` (116 baris), bukan `schemas.py` (1158 baris, di atas
  panduan) — biaya bila salah: impor di router alamat.
- Task 2 Ruling (I2 plan-mandated): urutan enam langkah tetap, tetapi tutup baris hanya baris yang diharapkan
  (sales_lama+pt_lama), rekonsiliasi saat baris hilang/DuplicateKeyError menurut valid_from, filter CAS + owner_since;
  tes env A balapan menerima [200,409] atau [200,200] asalkan akhir konsisten (tepat satu baris terbuka = pemilik+PT
  customers; bila dua-duanya 200, riwayat memuat kedua pindah urut valid_from) — spec §5.2 menuntut riwayat konsisten
  dengan pemilik; biaya bila salah: tes balapan lebih longgar.
- Task 4 Ruling: M1 (batas 20 cocokan sebelum kebijakan → "tolak" HP bisa lolos dengan alasan) dan M3 (update tanpa CAS →
  PIC tim ≠ assigned_sales_id bila pindah_pengelola menyela) dinaikkan ke Important — melanggar pengaturan Tolak (§6.7) dan
  invarian §5.1 (INV-PLG-02); biaya bila salah: sedikit kerja tambahan.
- Task 5 Ruling (I2): dry-run memeriksa baca-saja aturan yang bisa dicek tanpa tulis (nama/PIC, HP, akses, kembar DB +
  dalam berkas) untuk baris baru & ubah; pemeriksaan lokasi/pajak yang hanya terjadi saat tulis dicatat di jawaban sebagai
  catatan "perkiraan" — biaya bila salah: pratinjau sedikit lebih lambat.
- Temuan lintas tugas: tests_mem test_PK14_indeks_wajib::test_U12 hitungan indeks wajib (49 vs 47) — sudah merah 1 angka
  sebelum rencana (48 vs 47), Task 2 menambah uq_owner_history_open. Ruling: tambahkan suku `PLG2_INDEKS = 1` (+komentar)
  di tes itu pada Task 7 agar rencana ini tidak menambah merah; selisih lama dicatat, tidak diperbaiki — biaya bila salah:
  tes tetap merah karena selisih lama.
- Task 6 Ruling: M4 (U7 membuang indeks unik customer_owner_history tanpa memulihkan) dinaikkan ke Important — merusak
  isolasi tes lain dalam sesi; biaya bila salah: satu perbaikan kecil.
- Task 8 Ruling (M4, plan-level): mode `insentif.pemilik_angka = pemilik_pelanggan` — baris fakta yang punya pesanan
  memakai pemilik toko pada TANGGAL PESANAN (created_at WIB), bukan tanggal baris (kirim/bayar); baris tanpa pesanan tetap
  tanggal baris — KP-6 (penagihan pesanan lama milik sales pembuat pesanan) mengikat lebih dari teks rencana; dibawa ke
  Task 9 (berkas sama); biaya bila salah: satu fungsi pemilik di capaian.
- Task 9 Ruling (I1): daftar/papan tagih beranda = O1-6 (penanggung_jawab == sales) dengan SISA PENUH per pesanan (+ baris
  co-sales boleh tampil sebagai lihat-saja); angka piutang/lewat tempo KPI & capaian tetap porsi atribusi — spec §6.6/KP-6
  "sejalan aturan tagih O1-6" mengikat lebih dari teks brief; biaya bila salah: papan beranda beda arti dari angka KPI
  (diterangkan di laporan).
- Task 10: implementer DONE_WITH_CONCERNS (69808bce, 11/11 baru, 1009 lulus di 85 berkas). Ruling atas keprihatinan:
  - Diterima (anti-sasaran "jangan tolak yang berjalan"): konversi pesanan khusus yang sudah disetujui & pengajuan harga
    atas so_id yang ada = lanjutan (cek status saja); sales lama tetap menagih pesanan lama sesudah pindah PT (KP-6/O1-6);
    pengganti retur mengambil tim & atribusi pesanan asal (RF-2); bendera ContextVar `pengganti_retur` = "pesanan lanjutan"
    (nama kurang tepat → minor).
  - Ruling R-T10a (sebelum review): akses PT lama dari baris customer_balances hanya untuk BACA (kartu, rekening koran,
    umur piutang, daftar tagih); jalur UBAH (PATCH pelanggan, alamat, pengajuan profil kredit, konversi lead ke pelanggan
    ada) tetap hanya PT pengelola untuk pengguna non-own-scoped — spec F5 "akses baca PT lama" — biaya bila salah: satu
    parameter tambahan di pemanggil.
  - Risiko dicatat → Task 14: tes lingkungan A (±89 berkas membuat pesanan) yang memakai sales seed untuk toko bukan
    miliknya akan 403 TOKO_SALES_LAIN (perilaku spec §6.3) — ukur di Task 14, perbaiki tes, bukan aturan.
- Task 10 Rulings: (C1) kartu 360 untuk pengguna non-own-scoped butuh akses PT PENGELOLA; akses dokumen PT lama hanya untuk
  titik akhir yang sudah tersaring PT (rekening koran, umur piutang detail, daftar tagih) — biaya: keuangan PT lama tidak
  membuka kartu 360 toko yang sudah pindah. (I1) aturan akses dokumen = ada pesanan hidup pelanggan di PT pengguna ATAU baris
  saldo dengan angka bukan nol (piutang/titipan/saldo kredit), sama dengan cakupan umur piutang — biaya: satu kueri.
  (I2) lanjutan harga hanya bila scope akhir = order DAN aktor boleh membuka pesanan itu (sales_ownership.assert_may_open).
  (I3) redesign = pesanan baru → penjaga penuh (status + PT pengelola + pemegang) dengan PT = od.entity_id.
- Task 11 Ruling (I1): umpan dasbor tetap tersaring untuk pemilih; tab pelanggan Master Data memuat daftarnya sendiri dari
  `GET /api/customers` (bawaan: aktif + nonaktif, tanpa merged) — biaya bila salah: satu permintaan tambahan di layar admin.
- Task 12: implementer DONE_WITH_CONCERNS (e0b01430; 10/10 baru; 1847 lulus, 1 gagal TZ17 lama). Rulings:
  - Diterima: pindah_titipan_gabung 3 langkah CAS + penanda tertunda (idempoten, lebih aman dari 2× ubah()); alias di
    party_resolver.sumber_pelanggan (rekening koran membaca party_id dulu); rute posisi kini butuh akses ke target; UI gabung
    menampilkan penghalang baru; keamanan indeks unik hanya rancangan (mongomock) — dicatat untuk Task 14/akhir.
  - R-T12a (sebelum review): pesanan yang dipindah gabung & tanpa potret atribusi memakai riwayat pemilik TOKO ASAL
    (`merged_from_customer_id`) untuk pemilik-pada-tanggal, bukan riwayat target — anti-sasaran KP-2; biaya: satu cabang
    di atribusi_sales.
- Task 12 Rulings: (I1) belanja pertama dihitung per TOKO ASAL (pelanggan_asal pesanan): angka bulan lalu S1 & T1 tetap;
  sesudah gabung, pesanan baru di T tidak melahirkan pelanggan baru — gabung adalah koreksi data, angka lama tidak
  dihitung ulang (KP-2) — biaya: field beku/kelompok asal tambahan. (M2+M3 dinaikkan ke Important — uang) _masuk_target
  wajib memastikan kredit masuk (atau sudah ada) sebelum menghapus penanda & menyelesaikan `ke` lewat alias; gabung yang
  gagal di tengah menyimpan tujuan tertunda di sumber dan percobaan ulang wajib ke tujuan yang sama (409 bila beda).
- Task 14 Rulings (sebelum review):
  - R-T14a: toko tanpa pemegang tetap TIDAK bisa dipesan sales (spec §6.3: sales hanya toko miliknya; toko lepas =
    "Ajukan pegang" Tahap 2) — pesan "dipegang -" diganti kode/pesan sendiri untuk toko lepas — biaya bila salah: satu
    cabang pesan + kode.
  - R-T14b: 3 pelanggaran gate baru WAJIB diperbaiki (rencana Task 14 Step 3: "tidak ada pelanggaran baru"); perbaiki kode,
    bukan aturan gate — biaya: sedikit kode FE/BE.
  - R-T14c: fixture env A yang memesan sebagai sales bukan pemegang diperbarui agar mematuhi aturan baru (pesan sebagai
    pemegang / tetapkan pemegang lewat pintu di setup / admin); aturan tidak dilemahkan — biaya: suntingan ~10 berkas tes.
- Task 14 Rulings:
  - R-T14d: pelemahan test_decisions_d4_http::test_k01 (lewati sales dengan selisih kepemilikan) DITOLAK — spec KP-6
    menyebut "piutang jatuh tempo per sales" ikut potret pesanan dan §3 anti-sasaran "umur piutang bulan lalu";
    `aging_report(sales_id=)` masih menyaring `customers.assigned_sales_id` (ar_aging_service.py:166) = celah spec. Perbaikan
    (aging per sales = porsi atribusi, K-01 setara lagi tanpa pengecualian) masuk gelombang perbaikan review akhir — biaya
    bila salah: layar umur piutang per sales beda arti dari sebelumnya untuk toko pindah tangan.
  - R-T14e: 8 butir iter275 TestAlurB = keadaan DB dev (stok habis), bukan aturan baru; tidak diperbaiki; restore data
    acuan hanya oleh pemilik — biaya: env A merah 8 butir sampai restore.
- Task 14 Rulings (review): I2 diselesaikan lewat R-T14d — pelemahan test_k01 DIKEMBALIKAN ke aslinya (bukan ditambal
  penghitung); K-01 boleh merah sampai gelombang perbaikan akhir menyamakan aging per sales dengan porsi atribusi — biaya
  bila salah: satu tes env A merah sementara. M1 (TOKO_LEPAS tak tercatat di ENTITY_REGISTRY/KN_17), M2 (JSDoc
  useMasterCustomers salah tempat), M3 (CODEBASE_MAP tak dibangkitkan ulang) dinaikkan ikut putaran ini — berkas sama,
  biaya ~0.
- Final review (opus): With fixes — 0 Critical; I1 R-T14d + saudara (aging/alert/snapshot/Tanya KN); I2 denda lintas PT
  (ar_aging router → penalty accrue_customer semua PT); I3 janji bayar/diingatkan dicap PT pengelola (crm.py:350,378);
  I4 merge_lock basi tanpa ambil-alih (titipan tersangkut); I5 Tanya KN _ar_orders tanpa saring PT. Minor 1–9.
  Rulings di rencana: tidak ada yang bertentangan dengan spec (T9 pemisahan angka/tagih dinilai benar).
- Final review Rulings:
  - Gelombang perbaikan = I1–I5 + M1 (top_customers KeyError) + M2 (label batal 360) + M3 (pt_ringkas bocor plafon) +
    M4 (ekspor `type`→`segment`; siklus ekspor-impor kehilangan segmen sesudah skrip) + M5 (blocked tak bisa nonaktif,
    bertentangan batasan global) + M8 (docstring) + M9 (hasil.md §7 toko tanpa pemegang) — semuanya murah; uang/akses.
  - M6 TOCTOU reassign, M7 laporan titipan PT lama (UBAH) — tetap ditunda (jarang; admin lintas PT bisa) — biaya: balapan
    milidetik admin; satu jalur keuangan PT lama via admin.
  - `_src_collections` per sales (analytics_engine:243) → Tahap 2 T5 — biaya: Tanya KN penagihan per sales memakai
    pemegang kini untuk toko pindah sampai T5.
  - Declined-to-judge: gabung lintas PT ditolak (tetap; F7 tak meminta); profitabilitas memuat walk-in (tetap, dibawa ke
    pemilik sebagai pertanyaan); termin pesanan lama tanpa kode (tetap, di luar F11); customers_count posisi kini (tetap,
    disengaja); `_pilih` granularitas tanggal (tetap, dibekukan skrip atribusi); kinerja volume besar (tetap, produksi
    14 toko); NOT_SOLD laporan lain & top_customers last_order_date (tetap) — biaya: masing-masing tercatat di hasil.md.
  - aktivitas_gabung beku di luar D2, uji indeks unik env A gabung — tetap ditunda (penilaian reviewer akhir).
- Final Ruling: janji bayar yang dicatat pengguna PT pengelola atas pesanan PT lama dicap PT lama (resep I3) tanpa cek
  PT pesanan ∈ izin pengguna & tak muncul di antrean penulisnya — dibiarkan, dibawa ke pemilik sebagai pertanyaan (bukan
  jalur uang) — biaya bila salah: janji "hilang" dari antrean penulis sampai Tahap 2.

## 2. Temuan kecil yang ditunda

- Task 2: minor (deferred): M1 TOCTOU router default tujuan=asal bisa memindah balik PT diam-diam + door tidak cek kind vs
  pt_berubah; M2 buka_riwayat tidak menangkap DuplicateKeyError bersamaan (bawa ke Task 4); M3 valid_from string tidak
  dinormalkan ke UTC; M4 pesan balapan menyebut titipan pada pindah sales (plan-mandated teks); M6 U6 tidak cek detail 403;
  M7 404 string polos, _tim_baru buang porsi anggota tanpa sales_id, label alasan AssignSalesDialog tanpa *, 
  pemilik_pada_banyak menghilangkan pelanggan tak dikenal.
- Task 2: minor (deferred): M8 seri urut isi_awal vs pindah pertama bila created_at kosong/lebih baru → _rapikan bisa
  membuat pindah A nol panjang (customer_ownership.py:311, _urut 68-70); M9 baris pembuka bertanggal sesudah `now` (jam
  miring/ISO tanpa zona) tidak tertutup; M10 cap PT "all" pada notifikasi sales lama; tidak ada tes balapan persis
  (A tutup, B tutup, A insert, B DuplicateKey) di suite.
- Task 3: minor (deferred): M1 POST menerima `id` dari klien (id kembar → dua utama); M2 PATCH alamat menormalkan ulang HP
  tersimpan (HP lama tak sah → 400 pada edit kota); M3 data lama nol/banyak utama tidak diperbaiki; M4 Customer360Panel
  menyembunyikan contacts[] bila PIC terisi (spec: kontak tambahan tetap tampil); M5 form dua langkah tidak atomik;
  M6 cek shipping_address_id tanpa indeks & hanya sales_orders; M7 tes: fallback id tak dikenal, id tersimpan, nol utama.
- Task 3: minor (deferred): M8 _salin_lokasi_utama baca-lalu-set di luar CAS (kota tingkat atas bisa dari utama yang
  kalah); M9 ALAMAT_SIBUK tanpa tes; M10 data_hygiene_service.py:199 menulis larik alamat utuh tanpa addresses_rev.
  Dibawa ke tugas lain: PATCH customers masih menerima `addresses` → Task 4 (LEWAT_ALAMAT); gabung $push alamat sumber
  ber-is_primary tanpa naikkan addresses_rev → Task 12.
- Task 4: minor (deferred): M2 indeks [entity_id,name_key] tak melayani cabang nama+kota lintas PT; M4 tes NPWP kembar,
  biarkan, transisi status; M5 blocked→inactive tanpa tes & pesan kurang jelas; M6 form pilih pemegang per kategori peran,
  server per own_scoped; M7 _galat salinan ke-3, ALASAN_MIN_HURUF ganda, _nama_pt_banyak ganda; M8 huruf besar segmen beda
  create vs PATCH; M9 buat bersamaan bisa lolos cek kembar; M10 batch luas belum diulang sesudah _sisip (Task 14).
  ⚠️ POC runtime lain yang POST pelanggan (test_core_e1e2_poc E1.10b/E1.6i2, e7_interco:115, e8_roles:474,
  scripts/poc_sales_revamp.py) kini kena roster & cek kembar — dicek di gate penuh Task 14.
- Task 4: minor (deferred): pembersihan riwayat POC E-3 hanya untuk id di CLEANUP.
- Task 5: minor (deferred): naikkan deret sesudah loop (kode berkas bisa bentrok, tanpa finally); selisih_pemilik ditambah
  sebelum update (bisa ganda dengan errors); _cocok ambigu A+B lolos diam; pelepasan kunci lead hanya untuk HTTPException;
  tes tanpa: ambigu A/B, sales impor toko sales lain, lead ke pelanggan ada (sukses/403), pelanggan nonaktif.
- Task 5: minor (deferred): dry-run tidak melihat baris ubah lebih awal di berkas yang mengubah HP/nama; test_review_iter86
  `or True` di test_dry_run_validation_errors (lama); fixture db iter86 memakai MONGO_URL localhost (10 tes lain gagal di
  kontainer — alat, bukan Task 5).
- Task 6: minor (deferred): adalah_belanja vs kueri Mongo beda untuk replacement_for_return ""/{}; compute() +3 kueri per
  pasangan (bisa pakai ulang _orders); urutan str(created_at) campur format; U5 tulis tangan last_order_id (dipulihkan).
- Task 6: minor (deferred): docstring customer_balance_service.py:25 basi ("last_shipped_at tidak masuk sidik"); dispatch
  SJ kini refresh dua kali (redundan); U8 tidak menjalankan return_replacement_service.create ujung-ke-ujung.
- Task 7: minor (deferred, KANDIDAT WAJIB di review akhir): M1 reporting.top_customers `akt[r["_id"]]` KeyError → 500 bila
  customer_id kosong; M2 customer_360 `cancelled_orders` kini menghitung draft/ditolak/sampel/pengganti → teks kartu
  "N batal tidak dihitung" keliru. Lain: M3 LTV kartu walk-in tetap tampil; M4 pengecualian walk-in top_customers ditulis
  ulang (bukan modul bersama) + NOT_SOLD lama masih di reporting.py:160,170,274,311; M5 tes U3 monkeypatch _ar_orders,
  U5 tidak menjalankan profitability().
- Task 8: minor (deferred): M1 capaian owner(r) tak terselesaikan → "" (lain-lain → pemilik kini) — laten, hidup bila gabung
  (Task 12) menutup riwayat tanpa baris baru → bawa ke Task 12: gabung tidak boleh meninggalkan celah riwayat; M2 muat()
  tidak dipaksa (konvensi); M3 U6 tidak membandingkan komisi sebelum/sesudah pindah, nota kredit profitabilitas tanpa tes;
  M5 profitabilitas tim 100% ke sales_utama (sesuai rencana); M6 _owner_map proyeksi assigned_sales_id tak terpakai.
- Task 9: minor (deferred): M1 sales_kpi menghitung pelanggan_baru se-PT di tiap panggilan (loop leaderboard/akrual
  GL/gaji; periode kosong = seluruh rentang) → kandidat kinerja; M2 tes: jalur `ganti` _piutang, bagi_porsi sen ganjil,
  total ar_all_customers = aging; M3 by_sales membuang slot ≤0 (jumlah bisa ≠ total); M4 seri hari pertama lintas PT tak
  deterministik; M5 teks FE "Pelanggan saya · sub-buku" basi; M6 pelanggan_baru abaikan mode pemilik_angka.
- Task 9: minor (deferred): collection_worklist masih menampilkan pesanan ke eks-PIC nonaktif sebagai co_sales lihat-saja
  (perilaku lama); papan cakupan PT aging vs worklist entity_ids → Task 10.
- Task 10: minor (deferred): M1 pesan TOKO_SALES_LAIN untuk pengguna non-sales tanpa akses PT pengelola (spec: "butuh akses PT
  pengelola"); M2 tes kebocoran ContextVar/body palsu; M3 (lama) pengingat jatuh tempo & fact_ar_daily.sales_id ke pemegang
  kini (alert_ops_service.py:322, analytics_snapshots.py:44) bertentangan O1-6 → Task 14/akhir; M4 _load_scope distinct
  semua pesanan PT tiap panggilan.
- Task 10: minor (deferred): perbandingan scope harga mentah vs huruf kecil (lebih ketat saja); redesign kini menolak anggota
  tim pesanan khusus yg bukan tim pelanggan & pelanggan nonaktif (sesuai ruling, tanpa tes); tindak lanjut/tanda diingatkan
  PT lama dicap PT pengelola (crm.py:350,378) → tampil di kartu 360 PT baru; customer_aging_detail multi-PT mengambil
  credit_limit PT pengelola walau di luar cakupan (ar_aging_service.py:646,740) — KANDIDAT di review akhir (bocor 1 angka).
- Task 11: minor (deferred): queue memperlakukan `nonaktif` lama sbg nonaktif tapi for_order/dasbor tidak; tidak ada tes
  pelanggan lama tanpa field status; label "Semua Status" menyembunyikan merged; baris panjang + komentar canggung
  gl_service.py:159.
- Task 11: minor (deferred): refresh sesudah Nonaktifkan mengosongkan daftar sejenak (hilang posisi gulir); kilasan "Belum ada
  pelanggan" satu frame; baris kueri lama selama debounce; stub scrollIntoView hanya di satu berkas tes.
- Task 12: minor (deferred): saldo_dihapus pratinjau vs eksekusi bisa beda (refresh_safe di langkah titipan); pratinjau
  tak menyebut alamat/kontak/baris riwayat; tes: saldo Kanda baris nol, titipan satu PT saja, U4 tak membuat pesanan, U6
  bandingkan pratinjau pertama, ketergantungan urutan U3–U5/U10; derau kata sandi seed di keluaran probe.
- Task 12: minor (deferred / dibawa): gabung lama tanpa aktivitas_gabung tidak pernah dihitung pelanggan baru → BACKFILL
  beku_gabung dibawa ke Task 13 (langkah skrip); nilai beku di luar D2 (tak dibangun ulang, tak diinvarian; basi bila
  pesanan sumber dibatalkan) → review akhir; tampilan gabung berantai satu tingkat (A→B→C tampil 10 Okt); penanda lama
  tanpa tujuan tersimpan bisa deadlock (hanya bila e0b01430/9098100b ter-deploy); pesan "sebagian data sudah pindah"
  walau belum ada yang pindah; refresh_safe membuat baris saldo nol untuk T yang sudah merged; beku_gabung kueri
  merged_from_customer_id tanpa indeks; saat gabung setengah jalan belanja pertama S hilang sementara.
- Task 12: minor (deferred): merge_lock basi tanpa TTL ("sedang digabung" sampai dilepas manual); livelock aman dua arah.
- Task 13: minor (deferred): pembuat cocok nama ganda → find_one acak (lebih baik dilaporkan); usang drop indeks per kunci
  (cetak nama dulu); tanpa_sales dilaporkan ulang tiap run; tes: tanpa_sales, --langkah sebagian, pembuat ambigu; hitungan
  rebuild per pasangan.
- Task 13: minor (deferred): langkah agregat (rebuild_all, usang, KP-5 laporan) tanpa isolasi per dokumen (tercatat "(langkah)").
- Task 14: minor (deferred): tak ada tes jest untuk exportConfig daftar pelanggan Master Data; _plg_pegang._login
  menduplikasi helper login & mengubah DB dev permanen (docstring tak menyebut).
- Task 14: minor (deferred): SESSION_HANDOFF dua kalimat "Tahap 2 …" berurutan (kosmetik).
- Final: minor (deferred): status kredit & sisa plafon di umur piutang per sales dihitung dari sebagian pesanan untuk toko
  yang tak pernah dipegang sales itu (laten — layar tidak mengirim sales_id; hanya API langsung) → Tahap 2; bagi_porsi
  tim ≥4 orang bisa meleset (k−1)/2 sen per kolom umur (kosmetik); hasil.md §1 belum menyebut merah lama
  test_d4::test_k01_overdue (baru di §11); ai_tools._ar_orders parameter `limit` tak dipakai (lama).
