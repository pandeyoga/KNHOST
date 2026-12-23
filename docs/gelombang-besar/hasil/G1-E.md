# G1-E — Cakupan data ditegakkan di satu pintu

Dasar `0f05c380`, cabang `kerja/G1-E`. Rincian temuan ada di laporan kerja (di luar repo).

## Aturan yang ditegakkan
1. **Milik sendiri (E8.10).** Peran bercakupan "milik sendiri" (bawaan Sales) membuka, mendaftar, dan mengubah dokumen toko dan pesanannya
   sendiri. Dokumen terlihat bila tokonya ia pegang, pesanannya miliknya atau ia tagih, atau ia yang membuatnya. Pesanan lama tetap milik
   pembuatnya walau tokonya sudah pindah sales.
2. **Badan usaha.** Dokumen PT yang tidak ditugaskan ke akun tidak bisa dibuka atau diubah lewat id, juga tidak bisa dibuat atas nama PT itu.
   Data induk yang dipakai bersama dan transaksi antar-PT tidak berubah.
3. **Mencatat uang atas nama toko** hanya untuk toko atau pesanan sendiri. Finance, Admin Sales, dan Manajer tidak berubah.
4. **Pengajuan dana dan pertanggungjawaban**: pembuatnya atau pemegang uangnya.
5. **Harga modal (O3-4)** hanya dikirim ke pemegang izin nominal "harga pokok", di semua layar, termasuk layar yang dibuat nanti,
   kecuali jalur yang belum diputuskan (di bawah). Yang disembunyikan angkanya, bukan keputusannya: sales tetap tahu harga butuh persetujuan.
6. **Nominal kontrabon di papan beranda keuangan** mengikuti aturan layar Kontrabon: tanpa izin tampil "••••", juga jumlahnya.
7. **Data pribadi karyawan**: jawaban sesudah mengubah karyawan mengikuti aturan rinciannya (`hr.view_pii`).

## Cara kerjanya
* `entity_scope.OWNER_SCOPE` — satu daftar "field mana pemiliknya" per koleksi. `services/owner_scope.py` — satu pengambil dokumen
  (`ambil_dokumen`), satu penyaring daftar (`saring_daftar`). Dibaca dari `data_scope` peran, bukan nama peran.
* Harga modal dibuang di satu tempat (`services/redaksi_respons.py`); jalur yang belum diputuskan tertulis di `HPP_BELUM_DISARING`.
* **Penjaga baru INV-SCOPE-02** (`scripts/guardrails/verify_doc_fence.py`, masuk `gate.sh`): pintu baru yang mengambil dokumen terdaftar tanpa
  pagar = merah. Garis dasar 248 hanya boleh menyusut; sebagian besar dipagari di layanannya atau berisi konfigurasi.

## Bukti uji
Uji penuh, jest penuh, dan `gate.sh` tidak dijalankan di unit ini (bagian integrator).
* **Uji baru** (5 berkas `test_GB_G1-E_*.py`): matriks peran × pintu (sales sendiri, rekan, manajer, PT lain), uang, dokumen PT, harga modal,
  penjaga. Terhadap kode dasar 114 gagal dan 43 lulus; sekarang lulus semua. Layar: `g1eNominalTersembunyi` 3 lulus.
* **Uji lama yang tersentuh**, ±120 berkas: matriks PR-T8 & PR-T4 130 lulus; kredit, kas, kwitansi, denda, pembayaran, retur, harga,
  amendemen, jejak dokumen, HR lulus. Tiga merah, ketiganya **juga merah di kode dasar** dan tidak disentuh: `test_PMT2_instruksi_bayar`
  (token rekening), `test_tz_dini_hari_wib` (TZ17), `test_G3C_FX_I4_override` U1 (tanggal kirim di uji sudah lewat).
* `test_PK25_U12` (5.001 kwitansi) dihentikan sesudah 25 menit: **tidak terbukti**. PK25 lainnya lulus.
* **Layar**: 180 uji di 17 berkas lulus. Sebagian (mis. `TransferDetailModal`, `latihA3Karantina`, `mejaG2KeuanganAksi`,
  `f11LayarOperatorView`) hanya bisa dimuat dengan peta modul Radix tambahan di baris perintah; tanpa itu gagal dimuat, juga di kode dasar.
* **MongoDB asli**: 13 akun, sebelum vs sesudah, daftar, rincian, dan tulis. Baris berkurang hanya untuk sales; peran lain tetap.
* **Penjaga**: `verify_doc_fence` 0 pelanggaran, uji diri 19/19; `verify_scope_guard`, `verify_permission_checked`, `verify_role_gate_api` lolos.

## Dampak ke fitur lain
* `customer_service.can_view_credit`, `cash_advance_service.cash_advance_query` dan `settlement_query` sekarang `async` (semua pemanggil disesuaikan).
* `guard_doc` ikut memeriksa pemilik untuk koleksi di `OWNER_SCOPE`.
* Kasus keuangan baru menyimpan `created_by_id`; data lama tetap terbaca lewat nama pembuat.
* Jejak Dokumen: dokumen sales lain yang bertaut tampil terkunci (jenis, nomor, status), tanpa nama, nilai, atau tautan.
* Pencocokan PPN keluaran memuat angka satu PT, jadi tidak dibuka untuk cakupan "milik sendiri".
* Layar yang disesuaikan supaya tidak menulis "Rp 0": Meja Keuangan, riwayat nilai roll, opname, registrasi awal, karantina retur, transfer,
  harga pelanggan.
* Uji lama yang disesuaikan karena aturan 1 dan 3 (toko/pesanan ujinya kini milik sales ujinya): `test_LB4_putus.py`,
  `test_PMT4_titipan_sales.py`, `tests/test_sales_collection_rule_dashboard.py` (dijalankan ke server uji: 5 lulus, 2 dilewati).

## Keputusan yang diambil
* Aturan dibuat longgar: satu jejak kepemilikan sudah cukup untuk membuka.
* Pintu gudang, stok, kiriman, dan opname tidak diberi pagar PT baru (keputusan staf gudang melihat semua PT di gudangnya; G3-A).

## Yang belum
* Beberapa aturan belum pernah diputuskan pemilik dan sengaja tidak diubah; pertanyaannya di laporan kerja.
* Daftar layar dan unduhan (G1-C) kini berisi baris yang sama, tetapi aturannya masih tertulis di dua berkas (`owner_scope.py`,
  `pemilik_dokumen.py`). Disatukan saat penggabungan.
