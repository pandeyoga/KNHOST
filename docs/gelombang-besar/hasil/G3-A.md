# G3-A — Gudang bekerja per gudang, bukan per PT

Cabang `kerja/G3-A`, dua putaran (yang kedua sesudah ditinjau). Rincian akses ada di laporan kerja (di luar repo).

## Yang berubah untuk pengguna
1. **Orang gudang tidak memilih PT lagi.** Bilah atas menampilkan nama gudangnya. Semua barang, tugas, dan dokumen di gudangnya tampil
   bersama; PT hanya keterangan kecil. Aksinya berjalan untuk PT mana pun; PT diambil dari roll atau dokumennya.
2. **Opname sekali jalan** untuk semua PT di gudang itu; selisih, persetujuan, dan jurnal dibuat per PT ("Hasil per PT"). Penutupan yang
   terputus dilanjutkan dengan menutupnya lagi: mutasi dan jurnal yang sudah ada tidak berulang.
3. **Dokumen yang rollnya milik beberapa PT dipecah sendiri** menjadi satu per PT: pindah gudang, barang keluar manual, pemeriksaan QC, cek
   acak, retur beli. Kirim ulang tidak menggandakannya, dan yang gagal di tengah tidak meninggalkan sisa.
4. **Harga jual, harga pokok, dan nilai uang tidak tampil** bagi peran gudang (di server, "••••"), juga di lonceng, dorongan HP, cetakan, dan
   unduhan. Jumlah, pelanggan, dan tujuan tetap tampil. Nilai "••••" yang terkirim balik ditolak; angka aslinya tetap.
5. **Saringan pekerjaan** (di server, sama di komputer dan HP) untuk Mau dikirim, Mau datang, dan Roll. Di Barang Masuk ada tab **Akan datang**.
6. **Papan Manajer › Isi gudang** dihitung dari rak yang terisi, ditambah jumlah roll yang belum dirak.
7. **Kabar dan giliran gudang** sampai ke petugas gudang tempat barangnya berada, untuk PT mana pun.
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
* `services/saringan_gudang.py` dan `useSaringanKerja` dipakai lagi oleh Rencana Kirim; `services/opname_per_pt.py` = opname per PT.

## Keputusan yang diambil (bawaan, bisa diubah)
* Dokumen uang, permintaan pembelian, dan dokumen antar-PT tetap menurut PT penugasan; di luar pintu gudang aturan lama berlaku.
* Penutup opname harus berwenang di semua PT yang ada di sesi itu. Batas lokasi hanya untuk peran gudang, bukan QC (aturan lama).
* Pengiriman dan perbaikan roll tetap satu PT per dokumen; satu mobil boleh mengangkut semua PT.
* Ongkos kirim dan ongkos jemput tetap tampil karena diisi orang gudang sendiri.
* Roll atau barang baru tanpa dokumen sumber: petugas memilih "Pemilik barang" bila PT-nya lebih dari satu.

## Dampak ke fitur lain
* Peran bukan gudang (sales, Admin Sales, keuangan, MD, manajer) tidak melihat data PT tambahan. `wms.location_scope_enforced` tidak berubah.
* Uji lama yang disesuaikan: `prt4SifatPeran` (sifat peran kini lima); `test_ADP5_info_roll`, `test_RFID_ABCD_perbaikan`, `test_DS5_tanda_eksplisit`,
  `test_GB_G1-E_perbaikan_tinjauan` (petugas gudang bekerja per gudang; larangan PT lain diuji dengan peran per PT); `test_G3C_FX_I1_giliran`
  (kabar disamarkan sebelum disimpan, jadi kabar bentuk lama dibuat ujinya).
* Penjaga `verify_scope_guard`, `verify_doc_fence`, dan `audit_warehouse_scope` mengenal pemeriksa baru di atas.

## Bukti uji
* Tiap temuan dibuktikan dengan uji yang merah di kode sebelumnya, lalu hijau.
* Pohon gabungan dengan ujung `16af0992`: pagar gudang, opname, data HP, kartu roll, riwayat dokumen, terima dan kirim 108 lulus. Satu gabungan
  sebelumnya (`980e1fdf`): 274 lulus (lintas PT, opname, saringan, alat pindai, giliran, sifat peran, tugas dan obrolan, info roll).
* Layar: 64 lulus sesudah gabungan `980e1fdf`, 123 lulus sesudah `1a980395`. Tidak ada layar yang diubah unit ini sesudahnya.
* Penjaga `verify_pintu_status` 0 pelanggaran. `scripts/guardrails/` lainnya: enam merah, isinya sama persis dengan dasarnya; tiga (antrean
  persetujuan, jurnal pihak, lepas rujukan) habis waktu tanpa database di pohon akhir, terakhir dibandingkan sebelum gabung.
  `audit_warehouse_scope` 12 pelanggaran, sama dengan dasarnya.
* Aplikasi sungguhan (salinan data latihan): tiga akun gudang di tiga lokasi, kepala gudang, dan MD; terima, QC, potong, retur, serah ke
  sopir, opname, pendaftaran awal, label, cek muat, dan cek berangkat.

## Belum
* Angka uang masih tampil bagi peran gudang di permintaan pembelian, RFQ, antar-PT, produksi, tarif makloon, kontra bon, dan R&D, menurut izin
  dan PT penugasannya seperti sebelumnya: menutupnya perlu keputusan pemilik. Sopir belum bisa ditugaskan lintas PT (G4-A).
* Penutupan opname yang terputus kini dilanjutkan dengan menutupnya lagi; belum didaftarkan ke pelanjut otomatis `services/niat.py` (aksi
  `cycle_count_approve` dan `cycle_count_roll_finalize`).
