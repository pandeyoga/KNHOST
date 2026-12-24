# G1-H — Pesanan khusus jalur makloon benar dari sample sampai laba

Dasar temuan: X1-01 s.d. X1-07 dan tinjauan putaran 1 dan 2. Status: menunggu tinjauan ulang.

## Yang berubah untuk pengguna
- **Realisasi (X1-01).** Realisasi dari pesanan khusus maupun Permintaan Pembelian (PR) melahirkan order makloon atau PO yang tertaut ke barangnya.
  Realisasi ulang menemukan dokumen yang sama; order batal membuka lagi permintaannya.
- **Kontrak (X1-02), satuan (X1-03), Pantone (X1-06).** Tiap barang memakai kontrak pemenangnya sendiri; 100 meter untuk barang bersatuan yard =
  109,36 yard di semua hitungan; kode Pantone warna Pustaka hanya diubah di Pustaka Warna.
- **Laba (X1-04).** Biaya jalur makloon = bahan + jasa; tarif borongan dibagi jumlah pesanan. Harga pokok bahan belum ada → laba kosong beserta alasannya.
- **ACC pemenang (X1-05).** Spesifikasi dan kode SKU diperiksa dulu; bila ditolak tidak ada kontrak yang lahir dan sample bisa langsung diputus ulang.
- **Status kirim (X1-07).** "Dikirim" hanya bila semua barang terkirim; sebagian → "Dikirim sebagian" + sisa (layar, HP, saringan, unduhan, cetakan).
- **Jalur dan sisa (putaran 2).** Jalur mengikuti pemenang sample; memilih yang lain butuh alasan dan izin, dan biayanya dihitung ulang. Tutup sisa boleh
  untuk barang yang terkirim sebagian, ditolak selama masih ada order makloon/perintah produksi/PO terbuka untuk barang itu.

### Putaran 3
- **Satu nilai di semua tempat.** Daftar, rincian, pratinjau, cetakan + terbilang, unduhan, meja kerja, dan HP membaca satu hitungan server
  (`special_order_nilai`): sesudah menjadi pesanan penjualan angkanya sama dengan pesanan itu dan tagihannya. Barang batal tetap tercetak, bertanda "Batal",
  tidak dijumlah; barang yang sisanya ditutup menulis jumlah berlaku; nilai awal disebut "Semula …" bila berbeda.
- **Dari makloon ke beli tidak buntu.** Tombol Buat PR dinilai per barang; barang yang jalurnya diputus beli tidak menunggu rilis R&D; PR/PO dari pintu mana pun
  (pesanan, halaman PR, gabungan, RFQ, PR manual) tercatat di barangnya. Sesudah barang diterima, biaya, tanda rugi, dan HPP baris pesanan penjualan
  mengikuti harga belinya; harga jual yang sudah dikunci tetap.
- **"Siap"** hanya bila semua barang yang tidak batal/ditutup tersedia cukup, termasuk yang belum punya dokumen dan yang masih ditahan QC.
- **Nama pemasok/mitra** di kalimat alasan, penghalang, dan riwayat ikut disamarkan dengan izin yang sama dengan kolomnya.
- **Pemasok bukan pemenang** lewat halaman PR: wajib beralasan, peringatannya sama dengan pintu realisasi.
- **Eskalasi gudang** tanpa kiriman tidak lagi menulis "Ditutup"; **batal barang** saat pesanan "Terkonfirmasi" menyegarkan jumlah dan sisanya.
- **Laba** berlabel "Perkiraan laba"; bila seluruhnya terkirim, "Laba nyata" dari HPP yang sudah dijurnal tampil di sebelahnya (hanya yang berizin melihat HPP).

## Bukti
Server nyata (salinan data audit):

| Kasus | Dulu | Sekarang |
|---|---|---|
| Rp9.000/meter, 100 meter, jual Rp25.000/yard | untung 177,78 % | rugi 9,59 % (biaya Rp27.652/yard; HPP nyata Rp28.706) |
| Borongan Rp2.000.000/lot, 100 yard | jasa Rp822.960; permintaan Rp200.000.000 | jasa Rp2.000.000; permintaan Rp3.942.256 |
| Sisa ditutup, 88,64 dari 100 yard | cetakan Rp2.500.000 | Rp2.459.760 di semua tempat, sama dengan tagihannya |
| Makloon dialihkan ke beli Rp65.000/yard | biaya lama, tidak bisa membuat PR | biaya Rp65.000 di harga, SKU, dan pesanan penjualan; laba nyata −Rp4.900.000 |

Pesanan baru dijalankan utuh di server sesudah digabung dengan G6-A: makloon dialihkan ke beli, PR per barang, PO tertaut, biaya mengikuti PO,
"Siap" baru muncul sesudah barang terakhir lulus QC, neraca seimbang. Uji: 150 `test_GB_G1H_*`/`test_GB_G6-A_*` dan 422 uji terkait lulus (perbaikannya merah
dulu); 178 uji layar terkait lulus; 16 penjaga lolos (nilai, pintu status, lingkup gudang, unduhan, klaim atomik, dan lain-lain). Layar dibuka di 1366 dan
390 px: daftar, rincian, harga, pratinjau cetakan, Meja MD, Meja Admin Sales, halaman PR; tidak ada galat dan tidak ada yang melebar. Sesudah itu
keterangan di kolom Nilai daftar dipendekkan menjadi "Semula …" saja (diuji lewat uji layar, belum dibangun ulang).
Satu uji lama diubah karena aturannya berubah: `mejaG2DocPreviewPenjualan` (barang batal kini tetap tampil bertanda "Batal").
Belum dijalankan: seluruh `tests_mem`, seluruh jest, gate (bagian integrator).

## Dampak ke fitur lain
- "Siap" kini menunggu lulus QC: pesanan yang dulu langsung "Siap" saat barang tiba menunggu keputusan QC.
- Nilai Permintaan Pembelian jalur makloon = bahan + jasa: bisa melewati batas persetujuan yang dulu tidak terlewati.
- Data lama tidak diubah; `total_amount` pesanan khusus tetap nilai awalnya, nilai berlaku dihitung saat dibaca.
- Peta modul perlu ditambah: `od_biaya_service`, `special_order_{status,tutup_sisa,nilai,beli}.py`, `purchasing/PemasokPesananKhusus.jsx`.

## Keputusan yang diambil
1. Kontrak umum mitra pada rute menang atas kontrak barang itu di mitra lain, kecuali mitra lain itu pemenang sample pesanannya.
2. Biaya belum lengkap → harga jual diisi petugas; harga pokok barang tidak ditulis.
3. Pelanggan eksklusif di PO gabungan hanya ditulis bila semua barangnya milik satu pelanggan (aturan G6-A dipertahankan).

## Belum / temuan di luar unit
- Barang yang sudah diambil gudang tetapi belum dikirim tidak punya cara "kembalikan"; batal barang belum melepas cadangan potong pada roll.
- Order makloon dengan klaim kekurangan yang belum diputus masih terbuka, jadi menahan tutup sisa.
- Saran beli ulang (`purchase_requisition_service.py`) bisa dobel; PO yang diketik langsung tanpa PR belum tertaut ke pesanan khusus.
- "Laba nyata" belum memperhitungkan retur. Tahap "Kirim" di layar lacak baru selesai saat pesanan "Selesai", jadi pesanan "Dikirim" masih
  tertulis "Sekarang: Kirim di Gudang" (`special_order_perkiraan.py:205-207`).
