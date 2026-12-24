# G1-H — Pesanan khusus jalur makloon benar dari sample sampai laba

Dasar temuan: X1-01 s.d. X1-07 dan tinjauan putaran 1. Status: menunggu tinjauan ulang.

## Yang berubah untuk pengguna
- **Realisasi (X1-01).** Realisasi dari pesanan khusus maupun Permintaan Pembelian melahirkan order makloon yang tertaut ke pesanannya.
  Rute dari R&D tidak lagi menagih alasan jumlah bahan. Realisasi ulang menemukan order yang sama; order batal membuka lagi permintaannya.
- **Kontrak (X1-02).** Tiap barang memakai kontrak dan mitra pemenangnya sendiri; kontrak barang/mitra lain ditolak dan dicarikan gantinya.
- **Satuan (X1-03).** 100 meter untuk barang bersatuan yard = 109,36 yard di rencana bahan, sisa, peringatan, dan saran beli ulang.
- **Laba (X1-04).** Biaya jalur makloon = bahan + jasa; tarif borongan dibagi jumlah pesanan. Harga pokok bahan belum ada → laba
  dikosongkan beserta alasannya. Harga di HP, riwayat, dan Meja Admin Sales ditulis per satuan pesanan.
- **ACC pemenang (X1-05).** Spesifikasi diperiksa dulu; bila ditolak: tidak ada kontrak, sample tidak terkunci, bisa langsung diputus ulang.
- **Pantone (X1-06).** Kode Pantone warna Pustaka hanya diubah di Pustaka Warna; perubahan di permintaan ditolak dengan petunjuk.
- **Status kirim (X1-07).** "Dikirim" hanya bila semua barang terkirim; sebagian → lencana "Dikirim sebagian" + sisa (komputer & HP).

### Putaran 2 (hasil tinjauan)
- **Biaya mengikuti jalurnya.** Tanpa pilihan, realisasi mengikuti jenis pemenang sample (pemasok → beli, makloon → makloon). Memilih
  selain pemenang butuh alasan dan izin; biaya & laba dihitung ulang, dan harga jual yang sudah dikunci tidak berubah.
- **"Dikirim sebagian"** ada di saringan (komputer & HP), unduhan, dan cetakan; angka tiap tahap = isi daftarnya.
- **Tutup sisa** boleh untuk barang yang sudah terkirim sebagian, dengan persetujuan yang sama seperti pesanan biasa. Ditolak bila ada
  order makloon, perintah produksi, atau PO terbuka untuk barang itu (nomornya disebut). Pesanan khusus menjadi "Dikirim"/"Selesai" dengan
  keterangan "Ditutup, kurang x". Barang yang belum terkirim lewat Batal item; pesan keduanya tidak lagi saling menunjuk.
- **Batal item** memperbarui angka sisa; berlaku juga untuk pesanan lama yang telanjur "Dikirim". Eskalasi gudang "tutup sisa" memakai
  aturan dan pencatatan yang sama dengan Tutup sisa.
- **Kode SKU milik produk lain** menolak ACC pemenang sebelum kontrak lahir.

## Bukti
Server nyata (salinan data audit), dari sample sampai kirim:

| Kasus | Dulu | Sekarang |
|---|---|---|
| Rp9.000/meter, 100 meter, jual Rp25.000/yard | untung 177,78 % | rugi 9,59 % (biaya Rp27.652/yard; HPP nyata laporan Rp28.706) |
| Kontrak Rp12.000/yard, 100 yard | jasa Rp822.960 | jasa Rp1.200.060 |
| Borongan Rp2.000.000/lot, 100 yard | jasa Rp822.960; permintaan Rp200.000.000 | jasa Rp2.000.000; permintaan Rp3.942.256 (bahan + jasa) |
| Hasil 88,64 dari 100 yard dikirim | "Dikirim" | "Dikirim sebagian", sisa 11,36 yard |

Selisih Rp60 jasa = pembulatan dua desimal. Tutup sisa di server nyata, sebelum G1-D digabung (88,64 dari 100 yard): ditolak selama order makloonnya
terbuka; dua permintaan bersamaan → satu jalan, satu ditolak; nilai pesanan Rp2.775.000 → Rp2.459.760, sama dengan nilai jurnalnya.
Uji sesudah digabung dengan cabang kerja (G1-D, G1-E, G1-F, layar): 100 uji `tests_mem/test_GB_G1H_*.py` (perbaikannya merah dulu) dan 694 uji
terkait lulus; 80 uji layar terkait lulus; penjaga doc_fence, ui_baku, pemilih_alamat, atomic_claim, alokasi_pesanan lolos. Satu uji lama
diubah karena aturannya berubah: `test_BTP4_tutup_sisa` (baris pesanan khusus yang terkirim sebagian kini boleh ditutup).
Belum dijalankan: seluruh `tests_mem`, seluruh jest, gate (bagian integrator). Butir putaran 2 selain tutup sisa/batal item, dan layarnya, hanya diperiksa lewat uji.

## Dampak ke fitur lain
- Nilai Permintaan Pembelian jalur makloon kini bahan + jasa: bisa melewati batas persetujuan yang dulu tidak terlewati.
- Pesanan khusus memakai field tambahan `shipping_progress` dan `closed_short`; status tidak bertambah nilai baru. Data lama tidak diubah.
- Nilai total di pesanan khusus tidak ikut turun saat sisa ditutup; yang turun nilai pesanan penjualannya.
- Berkas layanan baru, perlu masuk peta modul: `od_biaya_service.py`, `special_order_status.py`, `special_order_tutup_sisa.py`.

## Keputusan yang diambil
1. Kontrak umum mitra pada rute tetap menang atas kontrak barang itu di mitra lain, kecuali mitra lain itu pemenang sample pesanannya.
2. Biaya belum lengkap → harga jual diisi petugas; harga pokok barang tidak ditulis. Spesifikasi yang datanya belum lengkap tetap
   tidak membatalkan pemenang (perilaku lama).

## Belum / temuan di luar unit
- Barang yang sudah diambil gudang tetapi belum dikirim tidak punya cara "kembalikan": harus dikirim dulu, lalu tutup sisa atau retur.
- Batal item belum melepas cadangan potong (bagian roll yang belum dipotong) milik barang itu.
- Order makloon dengan klaim kekurangan yang belum diputus masih terbuka, jadi ikut menahan tutup sisa sampai klaimnya diputus.
- Saran beli ulang (`purchase_requisition_service.py`) bisa dobel; dua jalur PR → PO di `pr_sourcing_service.py` tidak mencatat balik
  ke pesanan khusus.
