# G3-A — Gudang bekerja per gudang, bukan per PT

Cabang `kerja/G3-A`, enam putaran (lima yang terakhir sesudah ditinjau). Rincian akses ada di laporan kerja (di luar repo).

## Yang berubah untuk pengguna
1. **Orang gudang tidak memilih PT lagi.** Bilah atas menampilkan nama gudangnya. Semua barang, tugas, dan dokumen di gudangnya tampil
   bersama; PT hanya keterangan kecil. Aksinya berjalan untuk PT mana pun; PT diambil dari roll atau dokumennya.
2. **Opname sekali jalan** untuk semua PT di gudang itu; selisih, persetujuan, dan jurnal dibuat per PT ("Hasil per PT"). Penutupan yang
   terputus dilanjutkan dengan menutupnya lagi, tanpa mutasi atau jurnal ganda, atau **Hitung ulang** sisanya (komputer dan HP) bila stoknya
   sudah bergerak. Kode yang tidak dikenal diisi produk dan PT-nya di komputer atau HP; yang belum diisi pindah ke opname hitung ulang.
   Yang ditutup sebagai bukan roll selalu tertulis (kode, panjang yang sempat diukur, alasan, penutupnya); yang sempat diukur bertanda
   kuning. Angka di Pusat Persetujuan, layar opname, dan cetakan (dengan daftar rollnya) sama; sesudah disetujui = yang diterapkan.
3. **Dokumen yang rollnya milik beberapa PT dipecah sendiri** menjadi satu per PT: pindah gudang, barang keluar manual, pemeriksaan QC, cek
   acak, retur beli. Kirim ulang tidak menggandakannya, dan yang gagal di tengah tidak meninggalkan sisa.
4. **Harga jual, harga pokok, dan nilai uang tidak tampil** bagi peran gudang (di server, "••••"), juga di lonceng, dorongan HP, cetakan, dan
   unduhan. Jumlah, pelanggan, dan tujuan tetap tampil. Nilai "••••" yang terkirim balik ditolak; angka aslinya tetap.
5. **Saringan pekerjaan** (di server, sama di komputer dan HP) untuk Mau dikirim, Mau datang, dan Roll. Di Barang Masuk ada tab **Akan datang**.
6. **Papan Manajer › Isi gudang** dihitung dari rak yang terisi, ditambah jumlah roll yang belum dirak.
7. **Lonceng, dorongan HP, ringkasan harian, pesan WA, giliran, Kotak Kerja, Meja Gudang** memuat pekerjaan semua PT di gudang petugasnya saja.
8. **Barang hanya masuk ke gudang yang melayani PT pemiliknya**: tugas masuk, lot, stok awal, pindah gudang, retur beli, kiriman retur, opname,
   pendaftaran awal (alat pindai hanya menawarkan PT itu). Pesan penolakannya menyebut gudang dan PT-nya.
9. **PDF besar tidak lagi membuat semua orang menunggu**; lebih dari 3 menit (4 dengan antre) berhenti dengan pesan, juga di riwayat kiriman WA.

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
* `services/saringan_gudang.py` dan `useSaringanKerja` dipakai lagi oleh Rencana Kirim; `services/opname_per_pt.py` = opname per PT;
  `baris_hasil` = sumber angkanya, `ditutup` = kode yang ditutup. Saringan kabar: `lingkup_gudang.kabar_gudang_lain(user, query)`.
* **Semua PDF lewat `services/cetak_pdf.py`**: `buat(html)`, atau `buat_kecil(fungsi, …)` untuk reportlab; jalan lain membuat ujinya merah.

## Keputusan yang diambil (bawaan, bisa diubah)
* Di meja kerja, dokumen PT penugasan yang gudangnya belum diketahui tetap tampil supaya tidak hilang dari semua orang.
* Dokumen uang, permintaan pembelian, dan antar-PT tetap menurut PT penugasan; di luar pintu gudang aturan lama berlaku. Penutup opname
  berwenang di semua PT di sesi itu. Batas lokasi hanya untuk peran gudang, bukan QC (aturan lama).
* Pengiriman dan perbaikan roll tetap satu PT per dokumen; satu mobil boleh semua PT. Ongkos kirim dan jemput tetap tampil.
* Roll atau barang baru tanpa dokumen sumber: petugas memilih "Pemilik barang" bila PT-nya lebih dari satu.
* Kode opname yang belum diisi atau ditutup tidak menahan persetujuan. Menutup yang sempat diukur minta alasan minimal 3 kata dan 20 huruf.
* Kertas opname merinci paling banyak 1.000 roll: yang selisih, hilang, atau temuan didahulukan, sisanya disebut jumlahnya.

## Dampak ke fitur lain
* Peran bukan gudang (sales, Admin Sales, keuangan, MD, manajer) tidak melihat data PT tambahan. `wms.location_scope_enforced` tidak berubah.
* Uji lama yang disesuaikan: `prt4SifatPeran`, `ADP5_info_roll`, `RFID_ABCD_perbaikan`, `DS5_tanda_eksplisit`, `G1-E_perbaikan_tinjauan`,
  `G3C_FX_I1_giliran`, `G3-A_p2_opname`, `G5-A_dasbor`, `G6-A_pintu_sample`, `G8A_katalog`, `G9-A_cetakan` (empat yang akhir: pintu PDF).

## Bukti uji
* Uji merah dulu tiap putaran. Lulus: putaran 3 638 backend + 30 layar; putaran 4 520 + 46; putaran 5 139 + 79; putaran 6 127 + 101.
* Penjaga status, klaim atomik, dan pagar cakupan hijau; sembilan penjaga lain dan `audit_warehouse_scope` (12) merah, sama dengan pohon dasar.
* Aplikasi sungguhan, 1366 dan 390 px: opname tiga PT dari HP sampai kertas, gagal di tengah, setujui bersamaan; roll, saldo, dan jurnal cocok.
* Selama PDF 1.000 baris, permintaan akun lain dulu tertahan 15–21 detik; kini p95 0,4–1,2 (mesin uji penuh). Isi 50 jenis cetakan tetap sama.

## Belum
* Angka uang masih tampil bagi peran gudang di permintaan pembelian, RFQ, antar-PT, produksi, tarif makloon, kontra bon, dan R&D, menurut izin
  dan PT penugasannya seperti sebelumnya: menutupnya perlu keputusan pemilik. Sopir belum bisa ditugaskan lintas PT (G4-A).
