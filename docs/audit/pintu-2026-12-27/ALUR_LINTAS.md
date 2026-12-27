# Alur lintas modul (gelombang E)

Setiap alur dijalankan utuh oleh peran sebenarnya di komputer, HP, dan alat, lalu diulang lewat pintu lain yang tersedia. Kolom terakhir adalah keadaan yang wajib
dicoba, bukan hanya jalan lancar. Nomor paket mengikuti `alat/paket.py`.

| No | Alur | Paket | Keadaan lapangan yang wajib dicoba |
|---|---|---|---|
| A1 | Beli stok: saran beli → PR → PO → kedatangan → QC → label → rak → tagihan → kontrabon → bayar | P06 P07 P08 P10 P13 P14 P15 P17 | datang sebagian, dua truk sekaligus, tanpa PO, surat jalan 60 halaman, tolak sebagian, harga berubah sesudah terima |
| A2 | Jual stok: POS atau HP → alokasi → periksa → lepas → ambil → muat → surat jalan → perjalanan → terima → piutang → kwitansi → komisi | P02 P09 P12 P16 | batal di tiap tahap, roll ditahan sesudah diambil, ambil sendiri, bayar dulu |
| A3 | Satu pesanan 1.000 roll dengan banyak mobil dan beberapa hari | P02 P09 P17 | gagal kirim, ganti mobil, tambah dan kurang sesudah sebagian diambil, sisa ditutup |
| A4 | Barang kurang: Pending → PR atau antar-PT → datang → dibagi → susulan | P02 P06 P09 P15 | barang datang untuk dua pesanan, toko satu lot, pesanan batal saat barang tiba |
| A5 | Pesanan khusus: form → desain → sample → spesifikasi → SKU → beli atau makloon → QC → kirim | P03 P04 P05 P06 P10 | revisi di tengah, pelanggan menolak, SKU belum lengkap, tenggat mundur |
| A6 | Makloon: PR → order → kirim bahan → hasil → QC → klaim → tagihan jasa → biaya pokok | P06 P10 P13 P14 P15 | hasil kurang, langsung ke mitra lain, bahan kembali, faktur beda, order diubah saat menunggu |
| A7 | Retur jual: ajukan → jemput atau dikirim toko → terima → QC → Rancamalang → nasib roll → uang atau pengganti | P02 P09 P10 P11 P12 | datang sebelum diajukan, sebagian ditolak, sudah dibayar, dua retur dari satu pesanan |
| A8 | Retur beli: tolak QC atau klaim → kirim ke pemasok → nota debit atau ganti barang | P09 P10 P11 P13 P14 | belum ditagih, sudah dibayar, pemasok menolak, barang kembali |
| A9 | Ubah pesanan sesudah uang muka, sesudah dikirim, sesudah retur | P02 P09 P12 P15 | harga turun, tambah barang, ganti cara kirim, dua orang mengubah |
| A10 | Batal, tutup sisa, lepas barang, kedaluwarsa otomatis | P02 P09 P12 P18 P19 | tombol, jadwal, dan pelanjut sesudah server mati menghasilkan hal yang sama |
| A11 | Uang masuk: lapor bayar, mutasi bank, kwitansi tangan, titipan sales, saldo pelanggan, kartu Tanya KN | P12 P13 P14 P18 P19 | uang yang sama masuk dari dua pintu, lebih bayar, salah PT, giro |
| A12 | Uang keluar: tagihan, kontrabon, mutasi bank, kas manual, uang muka lalu pertanggungjawaban, reimbursement, gaji, setor pajak | P13 P14 P15 P16 P18 P19 | dibayar dua kali, batal sesudah cocok bank, bulan sudah ditutup |
| A13 | Antar-PT: kebutuhan → jual beli → kirim → terima → lunasi → eliminasi → retur | P08 P11 P13 P14 P15 | gudang berbeda, sebagian, retur, tutup bulan di satu PT |
| A14 | Barang berpindah tempat: transfer, putaway antar gedung, kiriman retur, bahan makloon | P08 P09 P10 P17 | batal di jalan, roll hilang, rusak saat tiba, gerbang menolak |
| A15 | Stok berkurang bukan karena dijual: opname, ubah data roll, turun BS, hapus, susut potong, contoh uji | P08 P09 P10 P15 | nilai besar, dua orang, bulan ditutup, siapa menyetujui di tiap pintu |
| A16 | Tahan dan lepas roll: QC, MD Quality, gudang, patok pelanggan, janji pesanan | P02 P08 P09 P10 | dua tahanan sekaligus, roll sudah dijanjikan, sudah di truk |
| A17 | Persetujuan: ajukan → kabar → daftar kerja → putus → akibat | P17 dan semua paket | diputus dari lonceng, meja, Pusat Persetujuan, HP, dan layar modul; dua orang; pengaju sama dengan pemutus |
| A18 | Tutup bulan: periksa → tutup → buka lagi → laporan | P08 P12 P13 P14 P15 | dokumen bertanggal mundur dari tiap pintu, selisih stok, pajak |
| A19 | Toko pindah sales, pindah PT, atau digabung | P01 P02 P05 P12 P16 | piutang berjalan, komisi lama, pesanan terbuka, akses sales lama |
| A20 | Data induk berubah saat dokumen berjalan: harga, kode produk, satuan, alamat, rekening | P01 P03 P05 P18 P19 | layar terbuka lama, impor, cetakan, e-katalog, Tanya KN |
| A21 | Identitas roll: lahir → label → tag → potong → cetak ulang → gerbang | P07 P09 P10 P17 | label QR dan RFID, printer mati, roll tanpa tag, retur |
| A22 | Angka yang sama di semua tempat: stok, penjualan, piutang, hutang, pembelian, ongkir, margin | P02 P08 P12 P13 P14 P18 P19 | beranda, layar, unduhan, cetakan, Tanya KN pada jam yang sama |
| A23 | Karyawan berganti peran, gudang, atau berhenti | P09 P16 P18 P19 | tugas, persetujuan, alat, dan kiriman yang masih atas namanya |
