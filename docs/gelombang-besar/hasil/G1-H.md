# G1-H — Pesanan khusus jalur makloon benar dari sample sampai laba
Dasar temuan: X1-01 s.d. X1-07 dan tinjauan putaran 1 dan 2. Status: menunggu tinjauan ulang (tergabung dengan cabang bersama).

## Yang berubah untuk pengguna
- **Realisasi (X1-01).** Realisasi dari pesanan khusus maupun Permintaan Pembelian (PR) melahirkan order makloon atau PO yang tertaut ke barangnya.
  Realisasi ulang menemukan dokumen yang sama; order batal membuka lagi permintaannya.
- **Kontrak, satuan, Pantone (X1-02, 03, 06).** Tiap barang memakai kontrak pemenangnya sendiri; 100 meter = 109,36 yard di semua hitungan; kode Pantone
  warna Pustaka hanya diubah di Pustaka Warna.
- **Laba (X1-04).** Biaya jalur makloon = bahan + jasa; tarif borongan dibagi jumlah pesanan. Harga pokok bahan belum ada → laba kosong beserta alasannya.
- **ACC pemenang (X1-05).** Spesifikasi dan kode SKU diperiksa dulu; bila ditolak tidak ada kontrak yang lahir dan sample bisa langsung diputus ulang.
- **Status kirim (X1-07).** "Dikirim" hanya bila semua barang terkirim; sebagian → "Dikirim sebagian" + sisa (layar, HP, saringan, unduhan, cetakan).
- **Jalur dan sisa (putaran 2).** Jalur mengikuti pemenang sample; memilih yang lain butuh alasan dan izin, dan biayanya dihitung ulang. Tutup sisa boleh
  untuk barang yang terkirim sebagian, ditolak selama masih ada order makloon/perintah produksi/PO terbuka untuk barang itu.

### Putaran 3
- **Satu nilai di semua tempat.** Daftar, rincian, pratinjau, cetakan + terbilang, unduhan, meja kerja, dan HP membaca satu hitungan server
  (`special_order_nilai`), sama dengan pesanan penjualan dan tagihannya. Barang batal tercetak bertanda "Batal", tidak dijumlah; nilai awal = "Semula …".
- **Dari makloon ke beli tidak buntu.** Tombol Buat PR per barang, tidak menunggu rilis R&D; PR/PO dari pintu mana pun tercatat di barangnya. Biaya, tanda
  rugi, dan HPP baris pesanan penjualan mengikuti harga belinya; harga jual yang sudah dikunci tetap.
- **"Siap"** hanya bila semua barang yang tidak batal/ditutup tersedia cukup, termasuk yang belum punya dokumen dan yang masih ditahan QC.
- **Pemasok bukan pemenang** lewat halaman PR wajib beralasan. Nama pemasok/mitra di alasan dan riwayat disamarkan dengan izin yang sama dengan kolomnya.
- **Laba** berlabel "Perkiraan laba"; bila seluruhnya terkirim, "Laba nyata" dari HPP yang sudah dijurnal tampil di sebelahnya (hanya yang berizin melihat HPP).

### Penggabungan dengan unit lain (G7-L2, G7-T, G6-A putaran 2, G3-B, G5-C, G8-B, G2-B putaran 3)
- **Jumlah terbeli satu sumber:** catatan realisasi di PR (G6-A). `tautkan_po` hanya menaut, mencatat pemasok lain per PO, dan memperingatkan. PR manual
  ikut: PO-nya dikurangi, ditutup, batal, atau lahir dari RFQ → jumlah, "Beli sisa …", dan biaya di pesanannya ikut, dalam satuan pesanannya.
- **Server mati di tengah:** PO dari PR tetap tertaut tepat sekali dengan harga dan alasannya; pesanan yang barangnya lulus QC tetap menjadi "Siap".
  Barang yang ditolak QC tidak terhitung tersedia.
- **Pending (titipan G5-C):** barang yang ditunggu pesanan penjualannya langsung terikat ke PO-nya, dan ikut bila PO itu dikurangi atau batal.
- **Lain-lain:** tombol di pesanan hanya membeli barang pesanan itu, bukan seluruh isi PR manualnya; PR bisa dicentang untuk digabung di HP; tahap Kirim
  selesai saat pesanan "Dikirim" (tidak lagi terlambat atau "mundur"); saran beli ulang hanya menghitung sisa permintaan yang belum menjadi PO.

## Bukti
| Kasus (server nyata, salinan data audit) | Dulu | Sekarang |
|---|---|---|
| Rp9.000/meter, 100 meter, jual Rp25.000/yard | untung 177,78 % | rugi 9,59 % (biaya Rp27.652/yard; HPP nyata Rp28.706) |
| Borongan Rp2.000.000/lot, 100 yard | jasa Rp822.960; permintaan Rp200.000.000 | jasa Rp2.000.000; permintaan Rp3.942.256 |
| Sisa ditutup, 88,64 dari 100 yard | cetakan Rp2.500.000 | Rp2.459.760 di semua tempat, sama dengan tagihannya |
| Makloon dialihkan ke beli Rp65.000/yard | biaya lama, tidak bisa membuat PR | biaya Rp65.000 di harga, SKU, dan pesanan penjualan; laba nyata −Rp4.900.000 |

Server nyata: pesanan utuh sampai "Siap" dan neraca seimbang; PR manual 54,86 m → PO → dikurangi → beli sisa → batal → RFQ → batal, jumlah & biaya benar.
Pohon gabungan terakhir, semua lulus: uji server 106 + 149 + 87 + 74 + 128 (semua `test_GB_{G1H,G6-A,G7T}_*` dan yang terkait; tiga berkas terhitung dua
kali), uji layar 159, 8 penjaga (pintu_status, doc_fence, atomic_claim, ui_baku, posting_coverage, …). 8 dari 10 uji baru merah tanpa perbaikannya.
Layar di 1366 dan 390 px: daftar, rincian, harga, cetakan, Meja MD, Meja Admin Sales, dan halaman PR (daftar, gabung, rincian, kedua dialog PO); tidak ada
galat, tidak melebar. Belum dibangun ulang: tombol saran gabung PR (ukurannya diuji di peramban) dan panel pemenuhan. Uji lama yang diubah karena aturannya
berubah: `mejaG2DocPreviewPenjualan` (barang batal tampil bertanda "Batal"). Belum dijalankan: `tests_mem` penuh, jest penuh, gate (bagian integrator).

## Dampak ke fitur lain
- Nilai PR jalur makloon = bahan + jasa: bisa melewati batas persetujuan. Data lama tidak diubah; nilai berlaku dihitung saat dibaca.
- Peta modul perlu ditambah: `od_biaya_service`, `special_order_{status,tutup_sisa,nilai,beli}.py`, `purchasing/PemasokPesananKhusus.jsx`.

## Keputusan yang diambil
1. Kontrak umum mitra pada rute menang atas kontrak barang itu di mitra lain, kecuali mitra lain itu pemenang sample pesanannya.
2. Biaya belum lengkap → harga jual diisi petugas; harga pokok barang tidak ditulis.

## Belum / temuan di luar unit
- Barang yang sudah diambil gudang tetapi belum dikirim tidak punya cara "kembalikan"; batal barang belum melepas cadangan potong pada roll; order
  makloon dengan klaim kekurangan yang belum diputus menahan tutup sisa.
- PO yang diketik langsung tanpa PR belum tertaut ke pesanan khusus. "Laba nyata" belum memperhitungkan retur.
- Keputusan RFQ dan "Siap" sesudah terima makloon tanpa QC belum punya pelanjut bila server mati di tengah (`rfq_service.award_rfq`).
