# P2-B — Pesanan ke gudang, terima pindah gudang, saldo

Status: selesai dengan catatan, menunggu ulasan. Cabang `kerja/P2-B`; menutup temuan R3b butir 2, 3, 7, 9, 12.

## Yang berubah untuk pengguna
- **Pesanan dilepas ke gudang beserta semua tugas ambilnya (2),** juga pesanan contoh, walau server mati di tengah. "Terkirim penuh" dihitung dari
  barang pesanannya, bukan dari tugas yang kebetulan ada: dulu 1 tugas dari 3 cukup untuk menagih penuh.
- **Terima pindah gudang (3)** tuntas per penerimaan, juga saat dua petugas menerima roll pesanan yang sama. Menekan Terima lagi melengkapi
  penerimaan lama yang terputus. Tugas di gudang asal yang sudah mulai diambil turun sebanyak roll yang pindah.
- **Saldo (7):** satu baris per barang, gudang, dan PT. Baris dobel lama disatukan saat dihitung ulang dan saat aplikasi menyala.
- **"Cukup atau tidak" (9)** di pratinjau pesanan, verifikasi, isi ulang, pengingat barang sudah ada, dan sumber PT lain tidak lagi menghitung roll di
  draf perbaikan. Pratinjau dan tolakannya menyebut jumlah dan nomor drafnya.
- **Mutasi lepas sebagian roll (12)** tidak hilang dan tidak dobel.
- Ikut dibetulkan: pesanan yang menunggu stok kini benar-benar dilepas otomatis saat barangnya tiba (dulu ditolak kuncinya sendiri).

## Keputusan (bawaan, bisa diubah pemilik)
- Saldo lama tanpa satu roll pun tidak dinolkan. Dua baris dengan angka berbeda tanpa roll dibiarkan dan dicatat di log, tidak ditebak.
- Papan stok tetap menampilkan roll di draf perbaikan sebagai Tersedia (aturan lama); hanya jawaban untuk pesanan yang menguranginya. Saran beli
  ikut kekurangan itu selama drafnya belum dibatalkan.
- Pesanan lama yang terlanjur selesai dengan tugas kurang tidak dibuka lagi otomatis.

## Satu pintu
`so_lifecycle_service.lepas_ke_gudang` (kunci `order_confirm`), `transfer_receipt_service._jalankan_terima` (niat `terima_pindah`), `baris_saldo.tiket`,
`stock_figures.tidak_dibagikan`. Keduanya diteruskan `niat.py`. Pemeriksa: `scripts/guardrails/verify_pesanan_ke_gudang.py`.

## Uji
- 49 uji unit baru lulus (33 merah di kode sebelum unit ini), 8 berkas uji tetangga lulus (132 uji), 13 pemeriksa statis terkait hijau. Tidak ada uji lama
  yang diubah.
- MongoDB asli, server mati lalu menyala lagi, tiap titik tulis satu kali: lepas ke gudang 18, pesanan contoh 12, terima pindah gudang 32, ubah kiriman 20,
  barang kurang 12; semua utuh sesudah diteruskan. Dua petugas menerima pesanan yang sama 40 kali: 0 salah (dulu 17). Dua proses menghitung
  saldo barang baru 20 kali: 0 dobel. Skrip baru: `scripts/uji_mati/saldo_dobel.py`.
- Skrip R3b `e9`, `e9b`, `e10`, `e11`, `e13`, `e19`, `e20`, `e21`, `e23` dijalankan ulang di pohon gabungan: temuannya tertutup.
- **Belum diuji:** suite penuh, `gate.sh`, klik di peramban dan HP, penjaga yang butuh server menyala.

## Ditampung
- **Tidak ada tombol di layar** untuk "Buat tugas dari pesanan"; melengkapi pesanan lama baru bisa lewat rute `outbound-from-order`.
- Ganti Roll (`reallocate_line_rolls`) masih menulis mutasi ber-id acak dan tidak punya pelanjut; tercatat sebagai pengecualian di pemeriksa.
- Barang pesanan khusus yang tiba (`on_goods_received`) menulis statusnya sesudah tugasnya, tanpa niat; totalnya benar dan bisa dilengkapi.
- **Integrator:** INV-KE-GUDANG-01 di `memory/INVARIANTS.md`; `services/baris_saldo.py` di peta kode.
