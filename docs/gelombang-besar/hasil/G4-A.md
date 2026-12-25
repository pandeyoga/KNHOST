# G4-A — Rencana kirim, logistik final, ongkir, surat jalan per armada, HP sopir

Status: `implemented_pending_review` (jalur uang dan stok). Cabang `kerja/G4-A`; putaran 2, cabang bersama digabung sampai `6f5a19ee`.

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
   kirim beralasan, dan jemput barang retur. Sopir melihat kiriman yang ditugaskan kepadanya, untuk PT mana pun, dan **hanya itu** (sejak putaran 2). HP Sales menampilkan keadaan tiap kiriman.

## Putaran 2 (temuan peninjau)
* **Truk tidak terkunci lagi**: surat jalan dicocokkan per kiriman, dan kiriman yang belum ada barangnya bisa dikeluarkan dari perjalanan.
* **Gagal kirim bisa ganti truk, hari, atau kurir**: surat jalannya sama, truk pertama tetap tercatat gagal, jurnal tidak bertambah. Bisa juga dibatalkan.
* **Kurang muat disebut** barang dan rollnya; berangkat sesudah dikonfirmasi, sisanya kembali ke papan sebagai kiriman yang belum berangkat.
* **Dua gudang di satu truk**: tiap gudang menerbitkan bagiannya sendiri, urutan bebas.
* **PPN ongkir** (bila dinyalakan) ikut faktur pajak pesanan yang belum terbit; sesudah terbit menjadi draf faktur sendiri. Buku = faktur.
* **Tab "Picking & Trip" dilebur ke Rencana kirim**: daftar ambil gabungan per gudang dan cetaknya, siap tidaknya tiap kiriman beserta
  sebabnya, serah terima ambil sendiri, dan pesanan sample. Alamat lamanya diarahkan.
* "Ubah kiriman" di rincian pesanan sebelumnya selalu galat; ditemukan di peramban, sudah dibetulkan. Checkout tidak meluber di 1366 dan 390 px.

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
  periodenya sudah ditutup. Ditolak juga bila harganya sudah dikoreksi lewat nota kredit yang mengurangi piutang surat itu.
* Pagar "gudang melayani PT pemilik barang" tidak dipasang saat mengirim keluar (`audit_warehouse_scope`, 3 pembebasan beralasan): stok bisa
  terkurung dan truk dua gudang tertolak. Petugasnya tetap dibatasi gudang tempatnya bekerja.
* Pesanan sample tidak dipecah. Barang yang dipilih per roll tidak dipotong untuk dibagi ke dua kiriman.
* Tiap nomor surat jalan = satu baris tagihan dengan jatuh tempo sendiri, jadi kiriman yang dipecah punya beberapa jatuh tempo.

## Bukti uji (putaran 2)
* Pohon gabungan akhir: backend 96 uji lulus (semua uji G4-A, pagar G8-B, riwayat pesanan G2-B), layar 111 uji di 11 berkas lulus. Unit tetangga (sebelum gabung) 286 dari 287; satu merah (hitungan jenis foto) sudah dibetulkan di `78b98522`.
* MongoDB asli: skenario tiap butir, balapan, dan uji mati (terbit 70 titik, batal 30, kirim ulang 11) lulus; tidak ada jurnal atau nomor ganda.
* Peramban 1366 dan 390 px, dari checkout sampai serah terima sopir, `scrollWidth` diukur: tidak ada yang meluber.
* Uji merah lebih dulu hanya ada untuk skenario peninjau; uji tetapnya ditulis bersama atau sesudah perbaikannya. Peramban sebelum gabung.

## Belum
* **Menunggu pemilik**: sopir dibatasi ke tugasnya sendiri, sedangkan keputusan 2 Sep 2026 "melihat seluas PT". Petugas gudang masih melihat
  perjalanan gudang lain bila gudang perjalanan itu tidak diisi.
* Laba per pesanan belum dikurangi ongkir: angkanya tersedia (`ongkir_service.per_pesanan`), layarnya belum ada.
* Umur piutang untuk tanggal yang sudah lewat tidak menampilkan surat jalan yang baru dibatalkan sesudah tanggal itu.
* Penerimaan barang retur yang dijemput sopir tetap lewat pindai gudang; perkiraan tiba retur dikerjakan G4-B.
