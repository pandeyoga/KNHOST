# G1-H — Pesanan khusus jalur makloon benar dari sample sampai laba

Dasar temuan: X1-01 s.d. X1-07 (pemeriksaan alur pesanan khusus). Status: menunggu tinjauan.

## Yang berubah untuk pengguna
- **Realisasi (X1-01).** Tombol realisasi di pesanan khusus dan di Permintaan Pembelian sama-sama melahirkan order makloon yang
  tertaut ke pesanannya (status pesanan, pemeriksaan mutu, pengiriman ikut bergerak). Rute dari R&D tidak lagi menagih alasan jumlah
  bahan: alasannya terisi "dihitung otomatis dari rute …". Realisasi ulang menemukan order yang sama; order yang dibatalkan membuka
  lagi baris permintaannya dan tautan utama pindah ke order pengganti.
- **Kontrak (X1-02).** Tiap barang memakai kontrak dan mitra pemenangnya sendiri. Kontrak barang/mitra lain ditolak dan dicarikan
  gantinya, dengan peringatan.
- **Satuan (X1-03).** 100 meter untuk barang bersatuan yard = 109,36 yard di rencana bahan, sisa, peringatan, dan saran beli ulang.
- **Laba (X1-04).** Biaya jalur makloon = bahan + jasa; tarif borongan dibagi jumlah pesanan. Layar harga menampilkan rinciannya. Harga
  pokok bahan belum ada → laba dikosongkan beserta alasannya, bukan ditampilkan untung. Harga di HP, riwayat, dan Meja Admin Sales
  ditulis per satuan pesanan; biaya di panel harga menyebut satuan dasar barangnya.
- **ACC pemenang (X1-05).** Spesifikasi diperiksa dulu; bila ditolak, tidak ada kontrak, sample tidak terkunci, dan induk tidak bertambah
  nilai warna. Setelah dibetulkan bisa langsung diputus ulang.
- **Pantone (X1-06).** Kode Pantone warna Pustaka hanya diubah di Pustaka Warna; perubahan di permintaan sample/spesifikasi ditolak dengan
  petunjuk. Warna baru tetap diisi di permintaan.
- **Status kirim (X1-07).** "Dikirim" hanya bila semua barang pesanan terkirim. Sebagian → lencana "Dikirim sebagian" + sisa (komputer & HP)
  dan satu baris riwayat per kiriman. Pesanan khusus tidak menjadi "Selesai" selama masih ada sisa.

## Bukti
Server nyata (salinan data audit), alur sample → ACC → harga → realisasi → terima → kirim:

| Kasus | Dulu | Sekarang |
|---|---|---|
| Rp9.000/meter, 100 meter, jual Rp25.000/yard | untung 177,78 % | rugi 9,59 % (biaya Rp27.652/yard; HPP nyata laporan Rp28.706) |
| Kontrak Rp12.000/yard, 100 yard | jasa Rp822.960 | jasa Rp1.200.060 |
| Borongan Rp2.000.000/lot, 100 yard | jasa Rp822.960; permintaan Rp200.000.000 | jasa Rp2.000.000; permintaan Rp3.942.256 (bahan + jasa) |
| 100 meter barang yard | rencana hasil 100 yard | rencana hasil 109,37 yard |
| Mitra pemenang lain, Rp11.000/yard | belum dijalankan | order ke mitra pemenang, jasa Rp1.100.055 |
| Satuan spesifikasi beda dari induk | 400, kontrak aktif, sample terkunci | 400, 0 kontrak, sample bebas; dibetulkan → 200 |
| Hasil 88,64 dari 100 yard dikirim | "Dikirim" | "Dikirim sebagian", sisa 11,36 yard |

Selisih Rp60/Rp55 jasa berasal dari pembulatan jumlah bahan dua desimal (rencana hasil 100,005 yard).

Uji: 45 uji baru di `tests_mem/test_GB_G1H_*.py` (tiap butir merah dulu; sebagian menjaga perilaku lama) dan uji layar `pesananKhususSebagian`, `uat24F3`, `uat24F4`,
`makloonWizardPeringatanRute`. Uji terdekat (makloon, kontrak, rute, R&D, pesanan khusus, tutup sisa, idempotensi, keuangan PK-25) hijau
kecuali satu: `test_G3C_FX_I4_override.py::…U1_override_non_harga_boleh` merah karena tanggal kirim di ujinya (2026-12-05) sudah lewat;
berkas dan aturannya tidak disentuh unit ini. Layar dilihat di komputer dan HP 390 px (panel harga, pengiriman, rincian HP).
Belum dijalankan: seluruh `tests_mem`, seluruh jest, dan gate (bagian integrator).

## Dampak ke fitur lain
- Nilai Permintaan Pembelian jalur makloon kini bahan + jasa: bisa melewati batas persetujuan yang dulu tidak terlewati.
- `approve_spec`: nilai sumbu baru ditulis ke induk sesudah semua pemeriksaan lolos (dulu sebelum). Kalimat penolakan identitas varian
  kini menyebut "Satuan / Jenis kain / Tahap", bukan nama kolom.
- Tutup sisa pesanan ikut menandai pesanan khususnya "Dikirim".
- Pesanan khusus memakai field tambahan `shipping_progress`; status tidak bertambah nilai baru. Data lama tidak diubah.
- Berkas layanan baru: `services/od_biaya_service.py` (biaya barang pesanan khusus); perlu masuk peta modul.

## Keputusan yang diambil
1. Kontrak umum mitra pada rute tetap menang atas kontrak barang itu di mitra lain, kecuali mitra lain itu pemenang sample pesanannya.
2. Biaya belum lengkap → harga jual diisi petugas; harga pokok barang tidak ditulis.
3. Kekurangan data spesifikasi tetap tidak membatalkan pemenang (perilaku lama); yang ditolak di muka hanya yang dulu berhenti di tengah.
4. "Dikirim sebagian" = penanda di atas status Siap/Dalam Produksi, bukan status baru.

## Belum / perlu keputusan
- Sisa pesanan khusus yang hasil makloonnya kurang belum bisa ditutup: "Tutup sisa" menolak baris pesanan khusus dan "Batal item" menolak
  barang yang sudah dikirim. Jalannya sekarang hanya mengirim sisanya. Aturan ini sengaja (BTP-4); perlu keputusan pemilik.
