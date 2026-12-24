# G1-I — Harga nol, laporan mutasi, tugas terjadwal, mode adaptasi

Status: **SELESAI DENGAN CATATAN**. Dasar `a06f55d7`, cabang `kerja/G1-I`, satu commit per butir. Putaran 2 (tinjauan: 5 penting,
4 kecil) selesai dan sudah digabung dengan G1-D.

## Yang berubah bagi pengguna
1. **Pesanan berharga nol ditolak** (X1-18) di semua pintu pembuat pesanan, dengan kalimat "Harga <barang> belum ditetapkan. Minta MD
   mengisi harganya dulu." Sample tetap boleh. Sakelar per PT "Boleh menjual dengan harga nol", bawaan tidak.
2. **Koreksi pesanan** memeriksa semua barang tambahan sebelum stok disentuh. Koreksi yang gagal di tengah mengembalikan roll yang
   sama. Dulu koreksi yang ditolak tetap melepas atau memesan stok.
3. **Bayar hutang tidak bisa mundur** ke sebelum tagihan dibukukan atau uang muka dibayar (X1-08).
4. **Laporan mutasi.** Retur beli yang dikembalikan pemasok tercatat sekali (X1-10). Tiap mutasi menyebut lot (X1-11). Celup ulang jadi
   barang lain tercatat keluar di barang asal dan masuk di barang tujuan; susutnya tetap terlihat sebagai susut.
5. **Saran beli.** BS kiloan tidak lagi disarankan. Titik dan jumlah pesan bawaan jadi pengaturan per PT, tetap 300/500, 0 = tidak
   dipantau (X1-12). Pengaturannya menyebut berapa barang yang ikut bawaan PT dan berapa yang diisi 0.
6. **Tugas terjadwal.** "Hari ini" mulai 00.00 WIB (X1-13). Tugas yang sebagian butirnya gagal berstatus "Sebagian gagal" beserta
   jumlahnya (X1-15). Jadwal dipegang tepat satu proses.
7. **Ringkasan WhatsApp** memuat semua pemberitahuan sejak ringkasan terakhir (X1-14). Kiriman yang gagal dihitung gagal, dan yang
   diulang hari itu hanya yang gagal.
8. **Mode adaptasi.** Semua penyesuaian nilai persediaan tanpa jurnal: turun mutu, opname, hapus BS, susut potong, potong MDQ, scrap
   dan turun mutu retur, bahan sample (X1-17). Mutasinya tetap tercatat dan bertanda; saldo awal tetap bisa dicatat.
9. **Lainnya.** Anulir penggajian menunjuk jalan koreksi yang memang ada (X1-09). Impor barang masuk memberi tahu bila kolom Kemasan
   bukan yard (X1-19). Roll PO yang turun grade tetap bisa diretur beli (X1-20).

## Bukti uji
* **Putaran 1.** Uji baru merah pada kode lama (56 gagal), hijau pada kode akhir (788 uji, layar 64). Merah bawaan di kode dasar:
  `PMT2`, `KB3_1` U13, `G4E_T6`, `PYT3` U9a/U10/U12, `PRN` M10.
* **Putaran 2.** Uji baru pada kode sebelumnya 38 gagal; sesudah gabung G1-D uji unit ini dan uji pemakai jalurnya 721 lulus, 0 gagal.
  Batas 1.000 notifikasi tidak bisa ditiru basis data uji; dibuktikan di MongoDB asli (3.500 terhitung semua).
* **MongoDB asli.** SO 300 yd diturunkan ke 60 sambil menambah barang Rp0 → 400, tetap memegang 300; barang berharga lalu Rp0 → 400,
  tidak ada stok terpesan. Sembilan jenis penyesuaian di Kanda 0 jurnal dan saldo awal tetap boleh, di KSC tetap berjurnal. Celup ulang
  ganti barang selisih 0 di kedua barang. Ringkasan WhatsApp (pengirim tiruan) 14 terkirim 1 gagal, ulangannya hanya mengirim 1.
  Rebutan kunci penjadwal 60 putaran × 4 proses selalu satu pemegang (kode lama sampai empat).
* **Uji lama yang disesuaikan** karena aturannya berubah: `AGT5`, `G5B_R1_6`, `G5B_T8`, `G6A_T2` U4, `G6fix`, `KMT4`, `KFT1`, `ADP0`, dan
  `tests/test_uat24_f5.py`.
* **66 penjaga statik**: 56 lolos, 9 merah dengan pelanggaran yang sama seperti cabang kerja, 1 menunggu database
  (`verify_approval_queues`).

## Keputusan
* `adaptasi_service.penyesuaian_tanpa_jurnal` satu-satunya penentu "tanpa jurnal"; bila pengaturan tak terbaca, ditolak 503.
* Tetap berjurnal di mode adaptasi: biaya celup ulang dan perbaikan, makloon, biaya angkut pembelian, pembalikan nilai retur, karena
  melibatkan tagihan atau transaksi pihak luar.
* Barang pengganti retur dikecualikan dari aturan harga nol. Tagihan yang belum dibukukan tidak bisa dibayar (pakai Uang Muka Pemasok).
* Ringkasan WhatsApp berstatus "Gagal" hanya bila tidak satu pun kiriman pada jalan itu berhasil; kiriman ulang memperbarui baris kotak
  keluar yang sama. Ringkasan pertama memuat 24 jam terakhir, paling lama 7 hari ke belakang.
* Barang bercap lama 300/500 mengikuti bawaan PT; angka yang disimpan pengguna bertanda sendiri.

## Belum / di luar unit
* **X1-16 (titik henti `deploy/`)**: perintah pulihkan tidak mengembalikan arsip unggahan (`deploy/backup.sh:13`). Perlu keputusan.
* Data lama tidak dimigrasi: 13 baris pindah kepemilikan/perbaikan dan 1 barang celup ulang (240 yd) tetap tampil selisih.
* Pengiriman WhatsApp sungguhan dan layar putaran 2 di peramban belum dilihat; layarnya diperiksa lewat uji komponen.
* Batas hari yang masih UTC: `customer_feedback_service`, `inspection_service`, `rnd_kpi_export`, `work_desk_service`,
  `purchase_requisition_service`, `internal_request_service`, `po_board_service`, `pos_recommendation_service`, `master_governance`.
* `purchase_return_service.py` membaca master barang paling banyak 2.000. Nomor pemasok otomatis bisa berbenturan dan berakhir 500.
