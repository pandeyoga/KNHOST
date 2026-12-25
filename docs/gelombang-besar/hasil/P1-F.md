# P1-F — Uang: saldo berkurang dulu, uang muka bertanda, batal kas satu pintu

Status: selesai dengan catatan, menunggu ulasan. Cabang `kerja/P1-F`; putaran kedua (uang muka ikut mundur) di atas `05f4c3e9`.

## Yang berubah untuk pengguna
- **Kasus keuangan (R1-7, 8, 9).** Saldonya berkurang dulu, baru kas atau pelunasannya ditulis; dua orang bersamaan: yang kalah ditolak.
- **Uang di pesanan yang belum dikirim (R1-1, R1-5)** selalu uang muka; pesanannya batal atau turun nilai → titipan, Finance dikabari.
- **Batal kas (R1-3, 4, 15).** Kas yang sudah cocok dengan mutasi bank tidak bisa dibatalkan, juga dari Pindah Dana dan opname (retur belum).
- **Server mati di tengah (R1-11, 12).** Titipan berkurang atau bertambah tepat sekali per keputusan.
- **Kasus tanpa uang nyata (R1-2, 6)** ditolak dan pesannya menunjuk jalan yang benar.
- **Buntu yang dibuka.** Rekening untuk "Kembalikan uang" ikut terkirim (R1-13). Kwitansi giro bisa dibatalkan sesudah pesanannya batal selama
  titipannya belum dipakai (R1-14). Kontrabon menolak tagihan yang sisa hutangnya sudah berkurang (R1-16). Pembayaran terhenti yang akhirnya
  batal dikabarkan ke Finance (R1-17). Faktur yang sudah diganti hanya batal lewat penggantinya.
- **Uang muka dari kelebihan bayar ikut mundur (putaran kedua).** Tagihan 600 rb dibayar, nilainya turun ke 500 rb, 100 rb menjadi uang muka,
  lalu pembayarannya dibatalkan. Dulu uang muka 100 rb tertinggal dan hutang di buku 600 rb; kini uang muka 0 dan hutang 500 rb. Sudah
  dipakai → ditolak dengan nama dokumennya. Berlaku di batal bayar tagihan, potongan uang muka, dan kontrabon; juga kelebihan yang dipilih
  saat membayar, yang dulu buntu.
- Saldo toko disebut **Saldo pelanggan** di layar, juga di peta akun; nama akun buku besar tetap.

## Keputusan (bawaan, bisa diubah pemilik)
- Kelebihan karena nilai pesanan turun pindah ke titipan otomatis saat disetujui. Pesanan bernota koreksi tidak ikut.
- Uang lama tanpa tanda dihitung dari keadaan pesanannya saat hendak dipindah, tanpa migrasi. Kas lama tanpa tanda dibiarkan.
- Titipan pelanggan ke pesanan yang belum dikirim dijurnal 2-1400 ke 2-1400, supaya kasusnya tetap punya jurnal.
- Kasus uang muka lama yang tidak menunjuk tagihan ikut mengurangi kelebihan yang tersisa, tetapi tidak ikut mundur (asalnya tidak diketahui).
- Uang muka satu kasus ditarik utuh; kelebihan tagihan lain di kasus itu kembali "belum dicatat". Izinnya cukup izin batal bayar.

## Menunggu G7-T2 (potongan yang diminta)
- R1-10: `so_close_remaining_service._pindah_kelebihan` memakai `ar_receipt_service.kelebihan_uang_muka(order_id)`, dan penandanya ditulis
  bersama perubahan status supaya proses yang mati diteruskan. `so_line_cancel_service` memanggil `kelebihan_harga_turun_ke_titipan`.
- Batal kas lewat `kas_void_klaim`: `purchase_return_service.py:1343`, `return_service.py:2235`, `return_roll_settlement_service.py:793`.

## Uji
**Putaran pertama:** uji unit ini 61 lulus, uji lama yang disesuaikan 91 (tujuh berkas mendapat tagihan lebih bayar, harapannya tetap), tetangga
174, uji layar 64. MongoDB asli: delapan alur dimatikan di tengah dan tiga alur balapan, utuh. Skrip R1 hijau sebelum penggabungan.
**Putaran kedua:** 25 uji baru lulus (13 dari 15 uji awalnya merah di kode lama), 8 berkas tetangga 94 lulus. MongoDB asli: 4 alur × 6 titik
mati, 152 balapan batal lawan pakai dan 24 batal ganda, utuh. `verify_uang_mundur` (INV-CASH-03) kini merah untuk ketiga pintu di kode lama.
Sudah aman, tidak diubah: kelebihan bayar pelanggan (bayar 700 rb untuk 600 rb lalu batal → kas dan titipan 0; terpakai → ditolak) dan uang
muka yang dibayar di depan (tidak bisa dibatalkan, hanya dikembalikan).
- **Belum diuji:** suite penuh, `gate.sh`, klik di peramban, dan skrip R1 `e11`. `verify_numeric_bounds` merah 5, bukan dari unit ini.
- **Integrator:** `services/uang_muka_mundur.py` di peta kode, aturan 3 INV-CASH-03 di daftar invarian.
