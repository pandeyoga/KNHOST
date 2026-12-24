# G3-A — Gudang bekerja per gudang, bukan per PT

Dasar `07dcba58`, cabang `kerja/G3-A`. Rincian akses ada di laporan kerja (di luar repo).

## Yang berubah untuk pengguna
1. **Orang gudang tidak memilih PT lagi.** Bilah atas di komputer dan HP menampilkan nama gudangnya. Semua barang, tugas, dan dokumen di
   gudangnya tampil bersama; PT hanya keterangan kecil. Aksinya berjalan untuk PT mana pun; PT diambil dari roll atau dokumennya.
2. **Opname sekali jalan** untuk semua PT di gudang itu. Selisih, persetujuan, dan jurnal dibuat per PT di belakang layar; rinciannya ada
   di tabel "Hasil per PT". Penyelesaian opname per roll sekarang mengikuti aturan persetujuan yang sama.
3. **Dokumen yang rollnya milik beberapa PT dipecah sendiri** menjadi satu per PT: pindah gudang, barang keluar manual, pemeriksaan QC, cek
   acak, retur beli. Petugas mengisi satu kali; layar menyebut nomor-nomornya.
4. **Harga jual, harga pokok, dan nilai uang tidak tampil** bagi peran gudang (di server, "••••"): pintu gudang, pesanan jual dan beli, data
   barang, data pemasok. Jumlah, pelanggan, dan tujuan tetap tampil.
5. **Saringan pekerjaan** (di server, sama di komputer dan HP). Mau dikirim: tanggal kirim, terlambat, pengantar atau ambil sendiri, kota
   tujuan, tahap. Mau datang: tanggal, terlambat, pemasok. Roll: warna, lot, grade, status, rak. Tugas keluar membawa tanggal kirimnya.
   Di Barang Masuk ada tab baru **Akan datang**.
6. **Papan Manajer › Isi gudang** dihitung dari rak yang terisi, ditambah jumlah roll yang belum dirak.
7. **Kabar gudang** sampai ke petugas gudang tempat barangnya berada, juga untuk PT lain.

## Cara kerjanya (kontrak untuk G3-B, G3-C, G4-A)
* **Sifat peran "Lingkup kerja"** (Pengaturan › Peran): `gudang` atau `pt`. Bawaan `gudang` untuk warehouse, warehouse_admin, qc, md_quality.
  Tidak ada nama peran di kode; peran buatan sendiri bisa memakainya.
* `services/lingkup_gudang.py`: `lingkup_gudang(ctx)` = gudang tempat kerja (`None` = semua); `boleh_di_gudang(ctx, warehouse_id)`;
  `wajib_di_gudang(...)` = 403 dengan nama gudangnya; `pisah_per_pt`, `pt_dari_roll`, `pt_isian`. Pintu yang berlaku didaftarkan di
  `PINTU_GUDANG`; pintu yang tidak terdaftar tetap per PT.
* `entity_scope.pastikan_akses` = pagar satu dokumen untuk pintu yang dipakai orang gudang dan bukan gudang sekaligus.
* `services/saringan_gudang.py` (`SaringKirim`, `saring_kirim`) dipakai lagi oleh Rencana Kirim; di layar `useSaringanKerja`.
* `services/opname_per_pt.py` = ringkasan dan wewenang opname per PT.

## Keputusan yang diambil (bawaan, bisa diubah)
* Dokumen uang, permintaan pembelian, dan dokumen antar-PT tetap menurut PT penugasan; di luar pintu gudang aturan lama berlaku.
* Persetujuan opname dinilai per PT: penyetuju harus berwenang di semua PT yang ada di sesi itu.
* Pengiriman dan perbaikan roll tetap satu PT per dokumen. Satu mobil boleh mengangkut barang semua PT; sopir masih harus ditugaskan di PT
  pengirimannya (untuk G4-A).
* Ongkos kirim dan ongkos jemput tetap tampil karena diisi orang gudang sendiri.
* Roll atau barang baru tanpa dokumen sumber: petugas memilih "Pemilik barang" bila PT-nya lebih dari satu.

## Dampak ke fitur lain
* Aturan lokasi kerja (`wms.location_scope_enforced`) tidak berubah; yang hilang hanya pagar PT di pintu gudang.
* Peran bukan gudang (sales, Admin Sales, keuangan, MD, manajer) tidak melihat data PT tambahan.
* `prt4SifatPeran.test.js` disesuaikan: sifat peran kini lima, bukan empat.
* Penjaga `verify_scope_guard` dan `verify_doc_fence` mengenal `pastikan_akses`; `audit_warehouse_scope` mencatat cek acak sebagai
  pengecualian beralasan (memilih roll yang sudah di gudang, tidak menaruh stok).

## Bukti uji
* Uji baru: `test_GB_G3-A_{lingkup_gudang,opname,saringan,lintas_pt}.py` dan `gbG3aGudang.test.js`, semuanya lulus.
* Uji lama yang bersinggungan (gudang, opname, retur, retur beli, makloon, nominal, izin; ±80 berkas backend, ±35 berkas layar) lulus, kecuali
  satu: `test_PRT9_izin_bawaan::test_U01` merah, sama merahnya di dasar `07dcba58` (dua izin baru dari unit lain belum dicatat di uji itu).
* Data tiruan di Mongo asli: opname Gudang Retur, 87 roll dari 3 PT, satu sesi; enam jurnal (dua per PT) seimbang; petugas tidak bisa
  menutup sesinya sendiri. Layar komputer dan HP dibuka lewat peramban: tanpa galat, tanpa angka rupiah bagi peran gudang.
* Belum dijalankan: `gate.sh`, `tests_mem` penuh, dan jest penuh (dijalankan saat penggabungan).

## Belum
* Angka uang masih tampil bagi peran gudang di permintaan pembelian, RFQ, antar-PT, produksi, tarif makloon, kontra bon, dan R&D, menurut izin
  dan PT penugasannya seperti sebelumnya: sebagian diisi di sana. Menutupnya perlu keputusan pemilik.
* Sopir belum bisa ditugaskan lintas PT (G4-A). Profil baca surat jalan pemasok masih memakai PT aktif.
