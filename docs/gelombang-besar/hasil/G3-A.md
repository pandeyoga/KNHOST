# G3-A — Gudang bekerja per gudang, bukan per PT

Cabang `kerja/G3-A`, tiga putaran (dua yang terakhir sesudah ditinjau). Rincian akses ada di laporan kerja (di luar repo).

## Yang berubah untuk pengguna
1. **Orang gudang tidak memilih PT lagi.** Bilah atas menampilkan nama gudangnya. Semua barang, tugas, dan dokumen di gudangnya tampil
   bersama; PT hanya keterangan kecil. Aksinya berjalan untuk PT mana pun; PT diambil dari roll atau dokumennya.
2. **Opname sekali jalan** untuk semua PT di gudang itu; selisih, persetujuan, dan jurnal dibuat per PT ("Hasil per PT"). Penutupan yang
   terputus dilanjutkan dengan menutupnya lagi, tanpa mutasi atau jurnal ganda. Bila stok sisanya sudah bergerak: **Hitung ulang** (komputer
   dan HP) membuka sisanya saja. Selama hasilnya diterapkan, sesi tidak bisa dibuka, ditolak, atau ditambah hitungannya.
3. **Dokumen yang rollnya milik beberapa PT dipecah sendiri** menjadi satu per PT: pindah gudang, barang keluar manual, pemeriksaan QC, cek
   acak, retur beli. Kirim ulang tidak menggandakannya, dan yang gagal di tengah tidak meninggalkan sisa.
4. **Harga jual, harga pokok, dan nilai uang tidak tampil** bagi peran gudang (di server, "••••"), juga di lonceng, dorongan HP, cetakan, dan
   unduhan. Jumlah, pelanggan, dan tujuan tetap tampil. Nilai "••••" yang terkirim balik ditolak; angka aslinya tetap.
5. **Saringan pekerjaan** (di server, sama di komputer dan HP) untuk Mau dikirim, Mau datang, dan Roll. Di Barang Masuk ada tab **Akan datang**.
6. **Papan Manajer › Isi gudang** dihitung dari rak yang terisi, ditambah jumlah roll yang belum dirak.
7. **Kabar, giliran, Kotak Kerja, dan Meja Gudang** mengikuti gudang petugasnya: pekerjaan PT mana pun di sana, tanpa pekerjaan gudang lain.
8. **Barang hanya masuk ke gudang yang melayani PT pemiliknya**: tugas masuk, lot, stok awal, pindah gudang, retur beli, kiriman retur, opname,
   pendaftaran awal (alat pindai hanya menawarkan PT itu). Pesan penolakannya menyebut gudang dan PT-nya.

## Cara kerjanya (kontrak untuk G3-B, G3-C, G4-A)
* **Sifat peran "Lingkup kerja"** (Pengaturan › Peran): `gudang` atau `pt`. Bawaan `gudang` untuk warehouse, warehouse_admin, qc, md_quality.
  Tidak ada nama peran di kode; peran buatan sendiri bisa memakainya.
* `services/lingkup_gudang.py`: `lingkup_gudang(ctx)` = gudang tempat kerja (`None` = semua); `boleh_di_gudang(ctx, warehouse_id)`;
  `wajib_di_gudang(...)` = 403 dengan nama gudangnya; `gudang_petugas(ctx)`, `pisah_per_pt`, `pt_dari_roll`, `pt_isian`, `pt_pembaca`. Pintu
  yang berlaku didaftarkan di `PINTU_GUDANG`; pintu yang tidak terdaftar tetap per PT.
* `warehouse_scope_service.assert_melayani(gudang, pemilik)` = gudang tujuan melayani semua PT pemilik barangnya.
* `entity_scope.pastikan_akses` = pagar satu dokumen; `entity_scope.proyeksi_pagar(koleksi, …)` = kolom yang wajib ikut dibaca sebelum dipagari.
* Antrean gudang di meja kerja: `lingkup_gudang.saring_antrean(scope, koleksi)`. Cetakan yang memuat barang beberapa PT: kait `untuk_pembaca` di
  `DOC_REGISTRY`, supaya kertas sama dengan layar pencetaknya (sekarang opname; izin membukanya sama dengan layarnya).
* `services/saringan_gudang.py` dan `useSaringanKerja` dipakai lagi oleh Rencana Kirim; `services/opname_per_pt.py` = opname per PT.

## Keputusan yang diambil (bawaan, bisa diubah)
* Di meja kerja, dokumen PT penugasan yang gudangnya belum diketahui tetap tampil supaya tidak hilang dari semua orang.
* Dokumen uang, permintaan pembelian, dan dokumen antar-PT tetap menurut PT penugasan; di luar pintu gudang aturan lama berlaku.
* Penutup opname harus berwenang di semua PT yang ada di sesi itu. Batas lokasi hanya untuk peran gudang, bukan QC (aturan lama).
* Pengiriman dan perbaikan roll tetap satu PT per dokumen; satu mobil boleh mengangkut semua PT.
* Ongkos kirim dan ongkos jemput tetap tampil karena diisi orang gudang sendiri.
* Roll atau barang baru tanpa dokumen sumber: petugas memilih "Pemilik barang" bila PT-nya lebih dari satu.

## Dampak ke fitur lain
* Peran bukan gudang (sales, Admin Sales, keuangan, MD, manajer) tidak melihat data PT tambahan. `wms.location_scope_enforced` tidak berubah.
* Uji lama yang disesuaikan: `prt4SifatPeran` (sifat peran kini lima); `test_ADP5_info_roll`, `test_RFID_ABCD_perbaikan`, `test_DS5_tanda_eksplisit`,
  `test_GB_G1-E_perbaikan_tinjauan` (petugas gudang bekerja per gudang; larangan PT lain diuji dengan peran per PT); `test_G3C_FX_I1_giliran`
  (kabar bentuk lama dibuat ujinya); `test_GB_G3-A_p2_opname` (opname yang terputus kini boleh dihitung ulang).
* Penjaga `verify_scope_guard`, `verify_doc_fence`, dan `audit_warehouse_scope` mengenal pemeriksa baru di atas.

## Bukti uji
* Tiap temuan dibuktikan dengan uji yang merah di kode sebelumnya, lalu hijau.
* Putaran 3: 638 uji backend lulus (opname, cetakan, meja kerja, pagar gudang, lintas PT, niat, giliran, pendaftaran awal, antrean
  persetujuan) dan 30 uji layar; sesudah digabung dengan ujung `ca078206`, 300 uji yang tersentuh dan 30 uji layar lulus lagi.
* Penjaga status, klaim atomik, dan pagar cakupan hijau; sembilan penjaga lain dan `audit_warehouse_scope` (12) merah, sama dengan pohon dasar.
* Aplikasi sungguhan (salinan data latihan): setujui dan buka kembali ditekan bersamaan lima kali, selalu tepat satu yang jadi; gagal di tengah lalu
  stok bergerak dituntaskan lewat Hitung ulang; server dimatikan paksa di tengah lalu dilanjutkan. Roll, saldo, mutasi, dan jurnal selalu cocok.
  Alur lain (terima, QC, potong, retur, serah ke sopir, pendaftaran awal, cek muat) dicoba di putaran 1 dan 2 di tiga lokasi.

## Belum
* Angka uang masih tampil bagi peran gudang di permintaan pembelian, RFQ, antar-PT, produksi, tarif makloon, kontra bon, dan R&D, menurut izin
  dan PT penugasannya seperti sebelumnya: menutupnya perlu keputusan pemilik. Sopir belum bisa ditugaskan lintas PT (G4-A).
  Cetakan opname per roll masih hanya kepala dokumennya.
