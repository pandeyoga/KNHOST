# P1-F — Uang: saldo berkurang dulu, uang muka bertanda, batal kas satu pintu

Status: selesai dengan catatan, menunggu ulasan. Cabang `kerja/P1-F`, sudah digabung dengan `5c29e8f2`. Yang menunggu G7-T2 ada di bawah.

## Yang berubah untuk pengguna
- **Kasus keuangan (R1-7, 8, 9).** Titipan pelanggan, titipan bank, atau uang muka pemasok berkurang dulu, baru kas atau pelunasannya ditulis.
  Dua orang yang memakai saldo yang sama: yang kalah ditolak tanpa kas dan tanpa pelunasan.
- **Uang di pesanan yang belum dikirim (R1-1, R1-5)** selalu tercatat uang muka, dari pintu mana pun, dan ikut pindah antar pesanan. Bila
  pesanannya batal atau nilainya turun, uangnya menjadi titipan pelanggan dan Finance dikabari.
- **Batal kas (R1-3, 4, 15).** Kas yang sudah cocok dengan mutasi bank tidak bisa dibatalkan, juga bila dicocokkan di sela pembatalan. Pindah
  Dana dan opname tidak lagi berstatus batal bila kasnya ternyata sudah cocok. Berkas retur belum ikut (lihat bawah).
- **Server mati di tengah (R1-11, 12).** Titipan berkurang atau bertambah tepat sekali per keputusan.
- **Kasus tanpa uang nyata (R1-2, 6)** ditolak, dan pesannya menunjuk jalan yang benar. Uang muka pemasok hanya dari tagihan yang dibayar
  melebihi nilainya dan belum dipakai. Kasus salah PT hanya dari Dana Titipan PT penerima.
- **Buntu yang dibuka.** Rekening untuk "Kembalikan uang" ikut terkirim (R1-13). Kwitansi giro bisa dibatalkan sesudah pesanannya batal selama
  titipannya belum dipakai (R1-14). Kontrabon menolak tagihan yang sisa hutangnya sudah berkurang (R1-16). Pembayaran terhenti yang akhirnya
  batal dikabarkan ke Finance (R1-17). Faktur yang sudah diganti hanya batal lewat penggantinya.
- Saldo toko disebut **Saldo pelanggan** di layar; nama akun buku besar tetap.

## Keputusan (bawaan, bisa diubah pemilik)
- Kelebihan karena nilai pesanan turun pindah ke titipan otomatis saat disetujui. Pesanan bernota koreksi tidak ikut.
- Uang lama tanpa tanda dihitung dari keadaan pesanannya saat hendak dipindah, tanpa migrasi. Kas lama tanpa tanda dibiarkan.
- Titipan pelanggan ke pesanan yang belum dikirim dijurnal 2-1400 ke 2-1400, supaya kasusnya tetap punya jurnal.
- Kasus uang muka pemasok lama yang tidak menunjuk tagihan ikut mengurangi kelebihan yang tersisa.
- Tujuh berkas uji lama kini menyisipkan tagihan yang lebih bayar karena aturannya berubah; harapan ujinya tetap.

## Menunggu G7-T2 (potongan yang diminta)
- R1-10: `so_close_remaining_service._pindah_kelebihan` memakai `ar_receipt_service.kelebihan_uang_muka(order_id)`, dan penandanya ditulis
  bersama perubahan status supaya proses yang mati diteruskan. `so_line_cancel_service` memanggil `kelebihan_harga_turun_ke_titipan`.
- Batal kas lewat `kas_void_klaim`: `purchase_return_service.py:1343`, `return_service.py:2235`, `return_roll_settlement_service.py:793`.

## Uji
Pada pohon gabungan: uji unit ini 61 lulus (6 berkas), uji lama yang disesuaikan 91, tetangga 174, uji layar 64. Di MongoDB asli: delapan
alur dimatikan di tengah (2–4 titik) dan tiga alur dijalankan dua orang bersamaan, semua utuh. Skrip temuan R1 merah dulu lalu hijau, tetapi
dijalankan sebelum penggabungan. Penjaga baru: `verify_uang_mundur` (INV-CASH-03). Penjaga yang tersentuh hijau.
- **Belum diuji:** suite penuh, `gate.sh`, klik di peramban, dan skrip R1 `e11` (varian silang R1-16).
- **Ditampung:** pembayaran tagihan yang dibatalkan sesudah kelebihannya menjadi uang muka tidak diperiksa (`vendor_bill_service`). Peta akun
  (`gl_mapping_registry.py:60, 211`) masih menulis "saldo kredit". `verify_numeric_bounds` merah 5, bukan dari unit ini.
