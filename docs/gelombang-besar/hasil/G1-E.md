# G1-E — Cakupan data ditegakkan di satu pintu

Dasar `0f05c380`, cabang `kerja/G1-E`, sudah digabung dengan U1, G1-A, G1-B, G1-C, G1-G. Rincian temuan ada di laporan kerja (di luar repo).

## Aturan yang ditegakkan
1. **Milik sendiri (E8.10).** Peran bercakupan "milik sendiri" (bawaan Sales) membuka, mendaftar, dan mengubah dokumen toko dan pesanannya
   sendiri. Dokumen terlihat bila tokonya ia pegang, pesanannya miliknya atau ia tagih, atau ia yang membuatnya. Pesanan lama tetap milik
   pembuatnya walau tokonya sudah pindah sales. Berlaku juga di Beranda Sales, papan antrean persetujuan, dan Meja Sample.
   Co-sales membaca tagihan pesanannya, tetapi tidak menagih (O1-6). Sopir membuka surat jalan tugasnya.
2. **Badan usaha.** Dokumen PT yang tidak ditugaskan ke akun tidak bisa dibuka atau diubah lewat id, juga tidak bisa dibuat atas nama PT itu.
   Data induk yang dipakai bersama dan transaksi antar-PT tidak berubah. Riwayat satu dokumen (koreksi, faktur, nota, umpan balik, denda,
   selisih PO, rantai retur) dibaca di semua PT yang ditugaskan, jadi tidak kosong ketika PT aktif berbeda dari PT dokumennya.
3. **Mencatat uang atas nama toko** hanya untuk toko atau pesanan sendiri. Finance, Admin Sales, dan Manajer tidak berubah.
4. **Pengajuan dana dan pertanggungjawaban**: pembuatnya atau pemegang uangnya.
5. **Harga modal (O3-4)** hanya dikirim ke pemegang izin nominal "harga pokok", di semua layar, termasuk layar yang dibuat nanti,
   kecuali jalur yang belum diputuskan (di bawah). Yang disembunyikan angkanya, bukan keputusannya: sales tetap tahu harga butuh persetujuan.
6. **Nominal kontrabon di papan beranda keuangan** mengikuti aturan layar Kontrabon: tanpa izin tampil "••••", juga jumlahnya.
7. **Data pribadi karyawan**: jawaban sesudah mengubah karyawan mengikuti aturan rinciannya (`hr.view_pii`).

## Cara kerjanya
* `entity_scope.OWNER_SCOPE` — satu daftar "field mana pemiliknya" per koleksi. `services/owner_scope.py` — satu pengambil dokumen
  (`ambil_dokumen`), satu penyaring daftar (`saring_daftar`). Dibaca dari `data_scope` peran, bukan nama peran.
* Unduhan Pusat Export (G1-C, `services/pemilik_dokumen.py`) memakai aturan yang sama. Yang ditulis di sana hanya lima koleksi yang belum
  punya pagar per dokumen. Papan antrean persetujuan juga membaca aturan itu; angka di judulnya sama dengan isinya.
* `entity_scope.pt_dokumen` menentukan PT untuk riwayat satu dokumen. `data_scope.sekali_hitung` membaca pesanan dan toko milik pengguna
  sekali untuk pencarian yang menelusuri banyak jenis dokumen.
* Harga modal dibuang di satu tempat (`services/redaksi_respons.py`); jalur yang belum diputuskan tertulis di `HPP_BELUM_DISARING`.
* **Penjaga baru INV-SCOPE-02** (`scripts/guardrails/verify_doc_fence.py`, masuk `gate.sh`): pintu baru yang mengambil dokumen terdaftar tanpa
  pagar = merah. Garis dasar 245 (semula 248) hanya boleh menyusut; sebagian besar dipagari di layanannya atau berisi konfigurasi.

## Bukti uji
Uji penuh, jest penuh, dan `gate.sh` tidak dijalankan di unit ini (bagian integrator).
* **Uji baru** (6 berkas `test_GB_G1-E_*.py`): matriks peran × pintu (sales sendiri, rekan, manajer, PT lain), uang, dokumen PT, harga modal,
  penjaga. Terhadap kode dasar 114 gagal dan 43 lulus; sekarang lulus semua. Layar: `g1eNominalTersembunyi`, `gbG1ETagihanSalesLain`.
* **Perbaikan sesudah tinjauan** (`test_GB_G1-E_perbaikan_tinjauan`): 25 gagal sebelum diperbaiki, sekarang lulus semua. Termasuk uji dua PT dan
  uji "daftar layar dan unduhan berisi id yang sama" untuk dua akun sales di 9 koleksi.
* **Uji lama yang tersentuh**, ±120 berkas: matriks PR-T8 & PR-T4 130 lulus; kredit, kas, kwitansi, denda, pembayaran, retur, harga,
  amendemen, jejak dokumen, HR lulus. Tiga merah, ketiganya **juga merah di kode dasar** dan tidak disentuh: `test_PMT2_instruksi_bayar`
  (token rekening), `test_tz_dini_hari_wib` (TZ17), `test_G3C_FX_I4_override` U1 (tanggal kirim di uji sudah lewat).
* `test_PK25_U12` (5.001 kwitansi) dihentikan sesudah 25 menit di unit ini; pemeriksa menjalankannya sampai selesai dan **lulus** (±6 menit).
* **Layar**: 180 uji di 17 berkas lulus, lalu 18 berkas terkait lulus lagi sesudah perbaikan. Sebagian (mis. `TransferDetailModal`, `latihA3Karantina`, `mejaG2KeuanganAksi`,
  `f11LayarOperatorView`) hanya bisa dimuat dengan peta modul Radix tambahan di baris perintah; tanpa itu gagal dimuat, juga di kode dasar.
* **MongoDB asli**: 13 akun, sebelum vs sesudah, daftar, rincian, dan tulis. Baris berkurang hanya untuk sales; peran lain tetap. Perbaikan
  sesudah tinjauan juga dijalankan di sana, sebelum vs sesudah: jejak koreksi dari PT lain 0/5 → 5/5, daftar dan unduhan tanpa selisih.
* **Waktu cari jejak** untuk sales, data besar, dua putaran di mesin yang sibuk: 6–22 detik → 1–5 detik; akun bercakupan penuh 1–3 detik. Yang
  dapat dibaca hanya perbandingannya; ukuran di mesin tenang belum diulang.
* **Penjaga**: `verify_doc_fence` 0 pelanggaran, uji diri 19/19; `verify_scope_guard`, `verify_permission_checked`, `verify_role_gate_api` lolos.
  `verify_line_scope` merah 1 di `sales_order_helpers.py`; berkas itu sama dengan yang di cabang kerja utama, bukan dari unit ini.

## Dampak ke fitur lain
* `customer_service.can_view_credit`, `cash_advance_service.cash_advance_query` dan `settlement_query` sekarang `async` (semua pemanggil disesuaikan).
* `guard_doc` ikut memeriksa pemilik untuk koleksi di `OWNER_SCOPE`.
* Kasus keuangan baru menyimpan `created_by_id`; data lama tetap terbaca lewat nama pembuat.
* `GET /ar-receipts/open-orders` mengirim header `X-Held-By-Others`: jumlah tagihan toko sendiri yang masih dipegang sales sebelumnya. Form Terima
  Pembayaran memakainya untuk memberi keterangan; isi jawabannya tidak berubah.
* `approval_backlog_service.backlog` dan `oldest` menerima `actor`. Tanpa `actor` (pengingat harian) isinya lengkap seperti sebelumnya.
* Membuat atau mengimpor harga pelanggan oleh peran bercakupan "milik sendiri" kini hanya untuk toko yang ia pegang. Peran bawaan tidak terkena.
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
* Beberapa rincian di layar gudang masih menjawab "tidak ditemukan" bila PT aktif berbeda dari PT dokumennya. Dibiarkan untuk G3-A.
