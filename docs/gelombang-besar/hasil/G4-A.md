# G4-A — Rencana kirim, logistik final, ongkir, surat jalan per armada, HP sopir

Status: `implemented_pending_review` (jalur uang dan stok). Cabang `kerja/G4-A`; putaran 4 di atas cabang bersama `a91f3ca8`.

## Yang berubah untuk pengguna
1. **Satu pesanan bisa dipecah menjadi beberapa kiriman sejak checkout** (komputer dan HP): tiap kiriman punya barang, cara (kirim/ambil), alamat,
   tanggal, dan kurir sendiri. Sales bisa mengubahnya dari rincian pesanan sampai gudang mulai menyiapkan.
2. **Logistik › Rencana kirim**: semua kiriman per tanggal, kota, dan kurir. Logistik menetapkan alamat, tanggal, dan kurir akhir, termasuk
   mengganti kirim ↔ ambil, sampai truk berangkat; alasan wajib diisi dan sales diberi tahu.
3. **Logistik › Perjalanan**: satu truk memuat beberapa pesanan dan PT; satu kiriman bisa dibagi ke beberapa armada. Surat jalan terbit per
   armada per PT sesuai barang yang dibawa, dengan surat rekap per perjalanan dan per pesanan.
4. **Batal surat jalan** sebelum berangkat: barang kembali ke pesanan yang sama, jurnal dibalik, surat penggantinya bernomor baru yang tertaut.
5. **Logistik › Ongkir**: satu catatan per perjalanan per PT, dengan bukti; dibayar lewat draf tagihan ekspedisi atau draf kas kecil. Yang
   ditanggung pelanggan masuk ke tagihan pesanan, atau menjadi nota tersendiri bila fakturnya sudah terbit.
6. **Logistik › Ekspedisi**: master ekspedisi dan layanannya. Kendaraan dari Armada dan dari Aset dibaca lewat satu daftar.
7. **HP Sopir**: perjalanan berurutan, isi truk, foto muatan, serah terima berfoto, gagal kirim beralasan, dan jemput retur. HP Sales: keadaan tiap kiriman.

## Putaran 2 dan 3 (temuan peninjau)
* **Truk tidak terkunci lagi**: surat jalan dicocokkan per kiriman, dan kiriman yang belum ada barangnya bisa dikeluarkan dari perjalanan.
* **Gagal kirim bisa ganti truk, hari, atau kurir** dengan surat jalan yang sama; truk pertama tetap tercatat gagal dan tetap berongkir, juga bila
  surat jalannya dibatalkan atau barangnya jadi diambil sendiri. **Kurang muat disebut** barang dan rollnya; sisanya kembali ke papan.
* **Dua gudang di satu truk** menerbitkan bagiannya masing-masing. **Tab "Picking & Trip" dilebur ke Rencana kirim**.
* **Sopir melihat seluas PT** (keputusan pemilik 2 Sep 2026); `logistik.sopir_hanya_tugasnya` (bawaan mati) mempersempitnya. Di kedua keadaan sopir
  hanya mengubah kirimannya sendiri dan tidak melihat harga atau biaya ekspedisi.
* **Menagih ongkir dan membatalkannya tahan mati** sampai draf faktur pajaknya; yang terhenti diteruskan penyapu atau tombol Selesaikan.

## Putaran 4
* **Membatalkan pesanan ikut menarik tagihan ongkir truk yang gagal** dalam satu langkah; ongkirnya tetap biaya kita dan uang muka kembali utuh
  menjadi titipan. Bila ongkirnya sudah dibayar atau faktur pajaknya terbit, pembatalan ditolak dan layar menyebut nota, kwitansi, dan langkahnya.
* **Uang muka tidak lagi dibalik dua kali** saat pesanan dibatalkan sesudah surat jalannya dibatalkan (`gl_service.reverse_order_journals`).
* **Rincian pesanan dan kiriman** menyebut yang sudah diterima, di jalan, gagal, dan belum berangkat; jumlahnya sama dengan pesanan. Papan "Dalam
  perjalanan" hanya menghitung truk yang sedang jalan.
* **Kiriman tanpa perjalanan** (biasa, gagal, gagal lalu diambil sendiri) dicatat ongkirnya dari rincian pengirimannya, komputer dan HP Gudang.
* **Laba nyata** juga dikurangi ongkir pelanggan yang belum ditagih, dengan keterangannya. **Baris ongkir** menyebut nomor dan tanggal truknya.
* **Balasan pintu tulis pengiriman** memakai penyaring pintu bacanya; dijaga `verify_scope_guard`.

## Cara kerjanya (kontrak untuk unit lain)
* `sales_orders.rencana_kirim[]` = rencana; keadaannya diturunkan dari tugas gudang dan surat jalan (`services/rencana_keadaan.py`), tidak disimpan.
* Mengubah rencana hanya lewat `rencana_ubah` (sales: `ubah`, logistik: `tetapkan`); menerbitkan lewat `terbit_sj`; membatalkan lewat `batal_sj`.
* `perjalanan_kirim` milik bersama beberapa PT (`entity_ids`): dibuka bila salah satu PT-nya terjangkau, diubah bila semuanya terjangkau.
* Surat jalan batal (`status: cancelled`) tidak lagi dihitung di piutang, umur stok, lacak lot, laporan penjualan, dan daftar "belum diangkut".
* `services/tugas_sopir.py` = lingkup baca petugas antar (dari izin dan cakupan data); `muat_truk.py` = barang yang belum naik; `kirim_ulang.py` =
  surat jalan gagal pindah truk. `POST …/berangkat` menjawab 409 `KURANG_MUAT` sampai `setuju_kurang` dikirim.
* Semuanya memegang kunci pesanan yang sama dengan koreksi pesanan (G6-B); koreksi yang terhenti dituntaskan dulu sebelum kirim atau batal.

## Keputusan yang diambil (bawaan, bisa diubah)
* Tarif PPN ongkir hanya dari pengaturan, bawaan tanpa PPN. Sakelar penagihan ongkir per PT bawaan **mati**.
* "Faktur sudah terbit" = faktur pajak terbit, faktur ditandatangani, atau pesanan sudah dibayar; ongkir sesudahnya menjadi nota tersendiri.
* Batal surat jalan ditolak bila sedang di jalan atau diterima, ada retur, faktur pajaknya terbit, pembayarannya menunjuk surat itu, atau
  periodenya sudah ditutup, atau harganya sudah dikoreksi lewat nota kredit yang mengurangi piutang surat itu.
* Pembatalan pesanan: uang yang masuk sesudah ongkirnya ditagih dianggap membayarnya; uang muka yang masuk sebelumnya tidak menghalangi.
* Baris gagal kirim di papan tetap satu baris: truk berikutnya membawa yang gagal (surat jalan sama) dan sisanya (surat jalan baru).
* Pesanan sample tidak dipecah; roll yang dipilih tidak dipotong. Tiap nomor surat jalan = satu baris tagihan dengan jatuh tempo sendiri.

## Bukti uji
* Putaran 3, uji ditulis dulu: 42 dari 47 merah di salinan kode lama (41 karena sebab yang dituju), semuanya hijau di kode baru. Pohon gabungan: 153 uji server dan
  48 uji layar lulus. Proses dimatikan di tiap tulisan (MongoDB asli, sebelum penggabungan terakhir): tagih 27, batal tagih 17, terbit 1–18 dan 60–73, batal 20–31, kirim ulang 12.
* Peramban 1366 dan 390 px sampai berhasil: ubah kiriman, kirim ulang sampai berangkat, kode serah terima, ongkir truk gagal, Selesaikan tagihan.

## Belum
* Perjalanan tanpa surat jalan terlihat semua petugas gudang (sengaja longgar). Laporan Profitabilitas tetap marjin kotor: tidak ada baris per pesanan.
* Umur piutang tanggal lampau tidak menampilkan surat jalan yang dibatalkan sesudah tanggal itu.
* Sesudah semua barang pesanan ber-surat jalan, tanggal perjalanan dan cara kirimnya baru bisa diganti bila surat jalannya dibatalkan dulu.
