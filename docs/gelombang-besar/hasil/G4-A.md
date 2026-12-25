# G4-A — Rencana kirim, logistik final, ongkir, surat jalan per armada, HP sopir

Status: `implemented_pending_review` (jalur uang dan stok). Cabang `kerja/G4-A`; putaran 3, cabang bersama digabung sampai `8bb9423d`.

## Yang berubah untuk pengguna
1. **Satu pesanan bisa dipecah menjadi beberapa kiriman sejak checkout** (komputer dan HP): tiap kiriman punya barang, cara (kirim/ambil), alamat,
   tanggal, dan kurir sendiri. Sales bisa mengubahnya dari rincian pesanan sampai gudang mulai menyiapkan.
2. **Logistik › Rencana kirim**: semua kiriman per tanggal, kota, dan kurir. Logistik menetapkan alamat, tanggal, dan kurir akhir, termasuk
   mengganti kirim ↔ ambil, sampai truk berangkat; alasan wajib diisi dan sales diberi tahu.
3. **Logistik › Perjalanan**: satu truk memuat kiriman beberapa pesanan dan beberapa PT; satu kiriman bisa dibagi ke beberapa armada. Surat jalan
   terbit per armada per PT sesuai barang yang dibawa. Ada surat rekap satu perjalanan, dan "Rekap Pengiriman" untuk satu pesanan.
4. **Batal surat jalan** sebelum berangkat: barang kembali ke status sebelum dimuat untuk pesanan yang sama, jurnal dibalik, dan surat
   penggantinya bernomor baru yang tertaut ke yang lama.
5. **Logistik › Ongkir**: satu catatan per perjalanan per PT, dengan bukti. Dibayar lewat draf tagihan ekspedisi atau draf kas kecil. Yang
   ditanggung pelanggan masuk ke tagihan pesanan, atau menjadi nota tersendiri bila fakturnya sudah terbit.
6. **Logistik › Ekspedisi**: master ekspedisi dan layanannya. Kendaraan dari Armada dan dari Aset dibaca lewat satu daftar; datanya tidak dipindah.
7. **HP Sopir**: perjalanan berurutan, isi truk per surat jalan, foto muatan, berangkat, tiba, serah terima dengan foto dan nama penerima, gagal
   kirim beralasan, dan jemput barang retur. Sopir melihat pengiriman seluas PT-nya dan mengurus hanya tugasnya. HP Sales menampilkan keadaan tiap kiriman.

## Putaran 2 (temuan peninjau)
* **Truk tidak terkunci lagi**: surat jalan dicocokkan per kiriman, dan kiriman yang belum ada barangnya bisa dikeluarkan dari perjalanan.
* **Gagal kirim bisa ganti truk, hari, atau kurir**: surat jalannya sama, truk pertama tetap tercatat gagal, jurnal tidak bertambah. Bisa juga dibatalkan.
* **Kurang muat disebut** barang dan rollnya; berangkat sesudah dikonfirmasi, sisanya kembali ke papan sebagai kiriman yang belum berangkat.
* **Dua gudang di satu truk** menerbitkan bagiannya masing-masing, urutan bebas. **PPN ongkir** (bila dinyalakan) ikut faktur pajak pesanan.
* **Tab "Picking & Trip" dilebur ke Rencana kirim** beserta daftar ambil gabungan, serah terima ambil sendiri, dan pesanan sample.

## Putaran 3
* **Sopir kembali melihat seluas PT** (keputusan pemilik 2 Sep 2026). Pilihan `logistik.sopir_hanya_tugasnya` di Pusat Pengaturan, bawaan mati,
  mempersempitnya ke tugasnya. Di kedua keadaan sopir hanya mengubah kirimannya sendiri dan tidak melihat harga atau biaya ekspedisi.
* **Gudang asal perjalanan** terisi dari surat jalan pertamanya; yang lama dibaca dari surat jalannya, datanya tidak diubah.
* **Laba nyata per pesanan dikurangi ongkir yang ditanggung KN** (`od_biaya_service.laba_nyata`). Ongkir yang ditagih ke pelanggan tidak ikut.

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
* Batal surat jalan ditolak bila sudah berangkat atau diterima, ada retur, faktur pajaknya terbit, pembayarannya menunjuk surat itu, atau
  periodenya sudah ditutup, atau harganya sudah dikoreksi lewat nota kredit yang mengurangi piutang surat itu.
* Pagar "gudang melayani PT pemilik barang" tidak dipasang saat mengirim keluar (`audit_warehouse_scope`, 3 pembebasan beralasan): stok bisa
  terkurung dan truk dua gudang tertolak. Petugasnya tetap dibatasi gudang tempatnya bekerja.
* Pesanan sample tidak dipecah; roll yang dipilih tidak dipotong. Tiap nomor surat jalan = satu baris tagihan dengan jatuh tempo sendiri.

## Bukti uji
* Putaran 3: 3 berkas uji baru, 20 dari 22 merah di salinan kode lama (19 karena sebab yang dituju) dan 22 dari 22 hijau di kode baru. Uji G4-A
  lain dan tetangganya 103 lulus; layar 164 lulus. Uji mati: terbit titik 1–18 dan 60–73, batal 20–31, kirim ulang 12. Peramban 1366 dan 390 px sebagai sopir.
* Putaran 2: backend 96 uji lulus (semua uji G4-A, pagar G8-B, riwayat pesanan G2-B), layar 111 uji di 11 berkas lulus.
* Putaran 2 di MongoDB asli: skenario tiap butir, balapan, dan uji mati (terbit 70 titik, batal 30, kirim ulang 11) lulus; tidak ada jurnal atau nomor ganda.

## Belum
* Perjalanan tanpa surat jalan terlihat semua petugas gudang (sengaja longgar). Laporan Profitabilitas tetap marjin kotor: tidak ada baris per pesanan.
* Umur piutang untuk tanggal yang sudah lewat tidak menampilkan surat jalan yang baru dibatalkan sesudah tanggal itu.
* Tanggal perjalanan tidak bisa digeser bila semua barang pesanannya sudah ber-surat jalan; batalkan dulu surat jalannya.
