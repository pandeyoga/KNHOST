# G4-A — Rencana kirim, logistik final, ongkir, surat jalan per armada, HP sopir

Status: `implemented_pending_review` (jalur uang dan stok). Cabang `kerja/G4-A`; cabang kerja utama digabung sampai `5401e744`.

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
   kirim beralasan, dan jemput barang retur. **Sopir melihat semua kiriman yang ditugaskan kepadanya, untuk PT mana pun** (titipan G3-A); kiriman
   orang lain di PT itu tetap tertutup.
8. **HP Sales**: keadaan tiap kiriman di rincian pesanan.

## Cara kerjanya (kontrak untuk unit lain)
* `sales_orders.rencana_kirim[]` = rencana; keadaannya diturunkan dari tugas gudang dan surat jalan (`services/rencana_keadaan.py`), tidak disimpan.
* Mengubah rencana hanya lewat `rencana_ubah` (sales: `ubah`, logistik: `tetapkan`); menerbitkan lewat `terbit_sj`; membatalkan lewat `batal_sj`.
* `perjalanan_kirim` milik bersama beberapa PT (`entity_ids`): dibuka bila salah satu PT-nya terjangkau, diubah bila semuanya terjangkau.
* Surat jalan batal (`status: cancelled`) tidak lagi dihitung di piutang, umur stok, lacak lot, laporan penjualan, dan daftar "belum diangkut".
* `services/tugas_sopir.py` = kiriman milik sopir lintas PT, dipakai `pastikan_akses` dan daftar pengiriman.
* Semuanya memegang kunci pesanan yang sama dengan koreksi pesanan (G6-B); koreksi yang terhenti dituntaskan dulu sebelum kirim atau batal.

## Keputusan yang diambil (bawaan, bisa diubah)
* Tarif PPN ongkir hanya dari pengaturan, bawaan tanpa PPN. Sakelar penagihan ongkir per PT bawaan **mati**.
* "Faktur sudah terbit" = faktur pajak terbit, faktur ditandatangani, atau pesanan sudah dibayar; ongkir sesudahnya menjadi nota tersendiri.
* Batal surat jalan ditolak bila sudah berangkat atau diterima, ada retur, faktur pajaknya terbit, pembayarannya menunjuk surat itu, atau
  periodenya sudah ditutup. Ditolak juga bila harganya sudah dikoreksi lewat nota kredit yang mengurangi piutang surat itu.
* Pesanan sample tidak dipecah. Barang yang dipilih per roll tidak dipotong untuk dibagi ke dua kiriman.
* Tiap nomor surat jalan = satu baris tagihan dengan jatuh tempo sendiri, jadi kiriman yang dipecah punya beberapa jatuh tempo.

## Bukti uji
* **Backend**: 288 uji di pohon gabungan (5 berkas unit ini dan uji lama yang terdampak), 286 lulus. Dua yang merah, `test_KFT1`
  U02 dan U04, juga merah di cabang kerja tanpa unit ini: jumlah kunci pengaturan yang diharapkan kurang satu. Ditambah uji
  koreksi pesanan, nota, dan titik mati bersama uji unit ini: 249 uji, 0 gagal.
* **Uji layar**: 34 berkas terkait, 336 lulus.
* **Dua orang bersamaan, MongoDB asli** (diulang sesudah penggabungan terakhir), 22 dari 22: dua logistik menetapkan kiriman yang
  sama, sales mengubah saat gudang mulai mengambil, dua truk memuat kiriman yang sama, klik ganda terbit/batal/ongkir, truk berangkat
  lawan batal surat jalan. Uji ini menemukan satu cacat: truk bisa berangkat tanpa surat jalan; sudah diperbaiki.
* **Server dimatikan paksa di tiap titik tulis** untuk dua armada: 70 titik saat terbit dan 30 titik saat batal, 0 rusak.
* **Jumlah cocok**: jumlah di semua surat jalan = barang keluar dari stok = surat rekap, juga sesudah batal dan terbit ulang. Harga
  dikoreksi lalu surat jalan dibatalkan dan diterbitkan lagi: piutang di buku = sisa jadwal tagihan di tiap langkah.
* **Peramban**: checkout dipecah (komputer dan HP) sampai pesanan tersimpan, lima layar logistik, tiga jendelanya, HP sopir, dan HP
  sales. Tanpa galat server, tanpa geser halaman. Dilihat sebelum penggabungan terakhir; sesudahnya hanya diuji lewat uji layar.
* **Penjaga**: merah hanya `auth_coverage`, `numeric_bounds`, `ref_unlink`, `entity_label`, dan `qty_dual`, sama seperti di cabang kerja;
  tidak ada temuan dari unit ini. `party_journal` dan `approval_queues` tidak selesai tanpa database, jadi belum dinilai.

## Belum
* Laba per pesanan belum dikurangi ongkir: angkanya tersedia (`ongkir_service.per_pesanan`), layarnya belum ada.
* Tab lama "Picking & Trip" dibiarkan; isinya sudah tercakup Rencana kirim dan Perjalanan. Menghapusnya menunggu keputusan.
* Umur piutang untuk tanggal yang sudah lewat tidak menampilkan surat jalan yang baru dibatalkan sesudah tanggal itu.
* Penerimaan barang retur yang dijemput sopir tetap lewat pindai gudang; perkiraan tiba retur dikerjakan G4-B.
