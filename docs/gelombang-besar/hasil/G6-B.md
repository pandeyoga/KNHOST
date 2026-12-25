# G6-B — Koreksi pesanan satu pintu

Status: `implemented_pending_review` (jalur uang). Cabang `kerja/G6-B`, cabang kerja utama digabung sampai `cb53f258`.

## Yang berubah untuk pengguna
* **Satu tombol "Ubah pesanan"** di rincian pesanan, komputer dan HP: barang, warna, jumlah, harga, diskon, alamat, tanggal, cara
  kirim, termin, dan cara bayar dalam satu permintaan. Dampaknya (nilai, stok, tagihan, nota, penyetuju) terlihat dulu.
* **Mengubah nilai = menunggu persetujuan**, dari layar mana pun, dan dinilai ulang saat disetujui. Tidak mengubah nilai =
  langsung berlaku. Barang tidak bisa berakhir Rp0 lewat harga atau diskon.
* **Satu pesanan dikerjakan satu orang pada satu waktu**: koreksi, faktur, uang masuk, kirim, pindai, batal, tutup sisa, dan
  putusan harga khusus saling menunggu; yang kalah diberi tahu pekerjaan apa yang sedang berjalan.
* **Rencana cicilan yang disusun orang**: koreksi nilai ditolak dengan jalan keluarnya.
* **Server mati di tengah koreksi**: diteruskan sendiri dalam 10 menit, atau lewat Pengaturan › Kunci Saga.

## Putaran 4
* **Koreksi harga dan diskon hanya mengenai barang yang masih dipegang pelanggan atau belum dikirim.** Barang yang uang returnya sudah
  dihitung tetap memakai harga saat diretur. Contoh tinjauan (non-PKP): 4 roll lunas, 2 diretur, harga −50% → saldo pelanggan Rp 500.000
  (dulu 1 jt); 1 dari 4 roll diretur, harga +10% → tagihan naik Rp 150.000 (dulu 200 rb). Pajak, jurnal, komisi, dan jadwal ikut.
* **Pratinjau dan layar persetujuan** menyebut "2 dari 4 roll sudah diretur dan tidak ikut dikoreksi", di komputer dan HP.
* **Retur yang uangnya belum diproses tetap ikut dikoreksi**, dan uang returnya nanti memakai harga baru: barang itu masih ditagih penuh,
  jadi mengeluarkannya sekarang akan menghitungnya dua kali. Kedua urutan berakhir sama. Kalimatnya tampil di pratinjau.
* **Retur dibatalkan sesudah koreksi**: barangnya dipegang pelanggan lagi, jadi koreksi yang dulu dilewati terbit menyusul sendiri.
* **Angka berubah selagi menunggu** (mis. sebagian diretur): persetujuan ditolak dengan angka baru, layar memuatnya, lalu disetujui lagi.
* **Uang yang berubah selagi nota kredit terputus** (pelanggan membayar, uang masuk dibatalkan) kini ikut dihitung saat diteruskan. Dulu
  uangnya tertinggal di pesanan yang sudah selesai, atau potongannya kurang. Ditemukan sendiri selagi menguji titik mati.
* **Barang kurang di gudang tahan mati server.** Putusannya diteruskan sendiri dalam 10 menit, lewat Kunci Saga, atau saat ditekan
  lagi, termasuk nota kreditnya. Harga yang sudah dikoreksi lewat nota ikut dihitung untuk jumlah yang kurang.

## Putaran 3
* **Harga khusus lama tidak menimpa koreksi**: pengajuan yang harganya sudah berubah atau berfaktur hanya bisa ditolak; pengajunya dikabari.
* **Nota kredit memberi potongan tepat sekali.** Kelebihannya menjadi uang muka pesanan itu selama belum terkirim semua; kredit toko
  hanya bila semua sudah terkirim. Kelebihan itu juga menutup kenaikan harga, ongkir, atau uang masuk yang dibatalkan.
* **Uang masuk hanya menunggu pesanan yang menerima uangnya**; dua gudang yang mengirim satu pesanan bersamaan saling menunggu.

## Bukti uji
* Gagal dulu: putaran 2 = 40 uji merah, putaran 3 = 34, putaran 4 = 67 (64 backend, 3 layar), ditambah 16 dari 19 titik mati MongoDB asli.
* Putaran 4: 67 berkas backend, 1.057 uji lulus (61 di antaranya baru); layar 13 berkas, 144 uji lulus. Belum ada foto layar putaran ini.
* Pemeriksa mandiri baru di uji acak: nilai yang ditanggung pelanggan = Σ (roll yang dipegangnya × harga berlaku) + PPN, dari roll.
  57 rangkaian lewat server (PKP dan non-PKP) dan 14 rangkaian skrip peninjau: 0 meleset; dua contoh tinjauan cocok.
* Dimatikan paksa di MongoDB asli: barang kurang 101 titik (roll utuh, terpotong, terkirim sebagian, harga dikoreksi) dan 96 titik skrip
  peninjau; satu titik sempat meleset (uang masuk di sela nota), sudah dibetulkan dan diulang, 0 tersisa.
* Balapan koreksi lawan retur dan lawan pembatalan retur: 20 putaran, 0 meleset; yang angkanya berubah ditolak dengan angka baru.
* Penjaga: 70 dibandingkan dengan cabang utama, tidak ada pelanggaran baru.

## Dampak ke fitur lain
* Rute lama `/override` dan `POST /amendments` tetap ada dan melewati pintu yang sama.
* Pendapatan surat jalan dihitung dari harga barangnya bila pesanannya punya nota koreksi putaran ini; pesanan lain tetap cara lama.
* Berkas unit lain yang tersentuh putaran 4: `kunci_uang_retur` (memanggil koreksi susulan), `posting_registry` dan `niat` (satu jenis baru
  masing-masing), `gl_service`, `roll_service`, `special_order_tutup_sisa`, `verify_atomic_claim`, `verify_data_integrity`.

## Keputusan yang diambil
* Koreksi tidak mengenai barang yang sudah diretur (bawaan dari koordinator, dicatat untuk pemilik).
* Koreksi untuk pesanan yang semua barangnya sudah diretur ditolak sejak diajukan.
* PK-32 baris "sisanya ke saldo kredit" hanya untuk pesanan yang sudah terkirim semua. Batas Admin harga khusus tidak diubah.
* Pengaturan "Perubahan nilai pesanan wajib disetujui" bawaan menyala (keputusan 6). Cicilan manual ditolak, bukan disebar sebanding.

## Belum
* Faktur Pajak yang sudah dibuat tidak diganti otomatis; Finance hanya diberi tahu.
* Koreksi lama yang terlanjur menghitung barang diretur, dan nota lama yang terbit dua kali, tidak dibetulkan otomatis.
* Tutup sisa pesanan dan lepas sebagian roll masih dilanjutkan orang lewat Kunci Saga.
