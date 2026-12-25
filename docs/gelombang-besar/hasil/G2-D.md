# G2-D — Akses, uang dan stok, pagar, dan layar sisa

Status: **SELESAI**. Dasar `057939d5`, cabang `kerja/G2-D`, satu commit per pokok.

## Yang berubah bagi pengguna
1. **Pinjaman dan tagihan antar-PT** mengikuti izin keuangan antar-PT, sama dengan saldo dan pelunasannya. Transaksi barang antar-PT tetap
   dibuka peran gudang seperti biasa.
2. **Nama pemasok** bagi akun yang tidak boleh melihatnya disamarkan dari satu tempat (`services/nama_pemasok.py`).
3. **Harga modal dan margin** disamarkan bagi peran gudang di permintaan pembelian, RFQ, antar-PT, produksi, makloon, dan R&D. Harga yang
   mereka ketik sendiri tetap tampil.
4. **Etalase kasir** memakai PT yang boleh dibuka akunnya. Formulir barang membaca aturan hanya bila akunnya berizin.
5. **Tersedia** di harga antar-PT, bahan produksi, asisten, dan ramalan sama dengan layar stok: gudang nonaktif dan cadangan makloon tidak
   ikut dihitung.
6. **Nomor pemasok** melewati kode yang sudah terpakai (dulu galat saat bentrok). **Kode** termin, lini, jenis sample, kategori biaya, dan cara bayar
   yang sudah dipakai tidak bisa diganti. **Termin nonaktif** tidak bisa dipilih untuk pesanan, PO, atau kontrak baru; lanjutan dokumen
   lama tetap memakai termin yang disepakati.
7. **Nilai PO di Pusat Persetujuan** termasuk PPN dan ditulis begitu, sama dengan Persetujuan Pembelian.
8. **Batas hari WIB.** Batas retur berlaku sampai akhir hari terakhir. Jatuh tempo, umur, KPI, kebijakan retur, tanggal cetak, dan tahun
   berjalan pemasok tidak lagi mundur sehari antara pukul 00.00 dan 07.00.
9. **Riwayat pesanan** mencatat setiap tingkat persetujuan, bukan hanya yang terakhir.
10. **Foto.** Memutus gambar acuan desain tidak merusak rujukan lain, halaman penerimaan yang fotonya sudah hilang tetap bisa dihapus, isi
    folder terhapus ikut disalin ke penyimpanan awan, dan nama PT di pembaca surat jalan diambil dari daftar PT.
11. **Pengaturan** `allocation.allow_partial` dan `allow_intercompany` tidak dibaca mesin pembagi stok: ditandai tidak dipakai.
12. **Layar.** Latar jendela tidak bergeser 12 px. Judul pemberitahuan retur mengikuti alur sekarang ("Proses uang pelanggan retur").

## Sudah beres sebelumnya (dibuktikan, kode tidak diubah)
* Dua orang memutus permintaan pembelian bersamaan: 12 putaran x 4 putusan di MongoDB asli, selalu tepat satu berhasil.
* Saran beli ulang: 1.000 yd yang jadi PO pindah dari "diminta" ke "dipesan", kekurangan tidak berubah, tidak dobel.
* Celup ulang ganti barang: 2 roll 150 yd dengan 3 penerimaan bersamaan (satu berhasil, dua ditolak 409). Asal: roll -300 = saldo -300 = mutasi -300
  (keluar 297, susut 3). Tujuan: +297 di ketiganya.

## Pagar
* `verify_auth_coverage`: mengikuti fungsi pembantu satu tingkat. Tujuh salah tuduh hilang tanpa daftar pengecualian; uji diri 20 kasus.
* `verify_hari_wib` (baru, INV-HARI-WIB-01): 28 pelanggaran di kode dasar, 0 sekarang; uji diri 16 kasus. Menemukan 3 tempat di luar daftar tugas.
* `verify_nama_modul` (baru, INV-NAMA-MODUL-01): 0 pelanggaran; uji diri 9 kasus.
* `verify_detail_modal`: jalur impor kini terbaca sehingga berkas anak diperiksa; tiga pengecualian dihapus; uji diri 28 kasus.
* Kedua pagar baru terdaftar di `scripts/gate.sh` bersama uji dirinya.

## Bukti uji
* **Merah dulu.** Uji akses pada kode dasar 40 gagal dari 41; uji uang, stok, dan foto 16 gagal dari 17 (yang lulus: putusan ganda, sudah beres).
* **Sesudahnya** semua lulus (41 dan 17). Uji lama yang memakai jalurnya: 259 + 778 + 64 lulus, satu merah bawaan dasar:
  `GB_G9-A_pengaturan::test_bawaan` (hitungan jenis foto; sudah dibetulkan di cabang kerja, `78b98522`).
* **Uji lama yang disesuaikan:** `KFT8` (`allow_intercompany` dicabut dari daftar temuan, sesuai permintaan ujinya).
* **Uji layar** 92 lulus (11 berkas). Di peramban: Pusat Persetujuan, Permintaan Pembelian sebagai gudang, dan letak latar jendela (atas = 0).
* **MongoDB asli:** izin dan penyamaran dibandingkan sebelum dan sesudah untuk peran gudang dan sales, putusan bersamaan, celup ulang, saran beli,
  saldo bersama, serta termin nonaktif di PO, kontrak, dan penarikan kontrak.
* **Penjaga** (28) lolos, kecuali `approval_queues` (2 pintu) dan `entity_label` (1) pada berkas yang tidak disentuh unit ini.

## Keputusan
* Penawaran RFQ menyimpan `quoted_by_id` supaya harga isian sendiri dikenali. RFQ lama tanpa isian itu tersamar bagi peran gudang.
* Termin nonaktif bawaan data pemasok masih diterima; yang ditolak hanya yang dipilih sendiri.
* `PosSubstitutesSheet.jsx` ikut dihapus: pemakai satu-satunya adalah `MobilePOS.jsx`.

## Untuk integrator
* `CODEBASE_MAP.md` perlu dibangun ulang (satu layanan baru, empat komponen dihapus). `memory/INVARIANTS.md` perlu dua baris baru
  (INV-HARI-WIB-01, INV-NAMA-MODUL-01) dan jumlah uji diri INV-UI-08 menjadi 28.
* Dicoba digabung dengan `b22f650c` di pohon sementara: bentrok hanya di `baselines/custom_modals.json` dan `ui_chip_custom.json` (ambil
  penghapusan barisnya). Keempat pagar di atas hijau pada pohon gabungan itu. G2-C menyentuh 14 berkas yang sama, periksa saat digabung.
* Cabang lain yang menambah `now_iso()[:10]`, `date.today()`, atau sejenisnya akan memerah di `verify_hari_wib`: pakai `book_date`.
