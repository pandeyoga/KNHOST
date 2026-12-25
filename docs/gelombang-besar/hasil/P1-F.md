# P1-F — Uang: saldo berkurang dulu, uang muka bertanda, batal kas satu pintu

Status: selesai dengan catatan, menunggu ulasan. Cabang `kerja/P1-F`; putaran ketiga (sisa yang menunggu G7-T2) di atas `8b1e7a51`.

## Yang berubah untuk pengguna
- **Kasus keuangan (R1-7, 8, 9).** Saldonya berkurang dulu, baru kas atau pelunasannya ditulis; dua orang bersamaan: yang kalah ditolak.
- **Uang di pesanan yang belum dikirim (R1-1, R1-5)** selalu uang muka; pesanannya batal atau turun nilai → titipan, Finance dikabari.
- **Batal kas (R1-3, 4, 15).** Kas yang sudah cocok dengan mutasi bank tidak bisa dibatalkan, juga dari Pindah Dana, opname, dan
  (putaran ketiga) pembatalan retur jual dan retur beli: returnya ditolak utuh sebelum ada yang tertulis.
- **Server mati di tengah (R1-11, 12).** Titipan berkurang atau bertambah tepat sekali per keputusan.
- **Kasus tanpa uang nyata (R1-2, 6)** ditolak dan pesannya menunjuk jalan yang benar.
- **Buntu yang dibuka.** Rekening untuk "Kembalikan uang" ikut terkirim (R1-13). Kwitansi giro bisa dibatalkan sesudah pesanannya batal selama
  titipannya belum dipakai (R1-14). Kontrabon menolak tagihan yang sisa hutangnya sudah berkurang (R1-16). Pembayaran terhenti yang akhirnya
  batal dikabarkan ke Finance (R1-17). Faktur yang sudah diganti hanya batal lewat penggantinya.
- **Uang muka dari kelebihan bayar ikut mundur (putaran kedua).** Pembayaran tagihan dibatalkan → uang muka dari kelebihannya
  ikut ditarik dan hutang di buku sama dengan tagihannya; sudah dipakai → ditolak dengan nama dokumennya. Berlaku di batal bayar tagihan,
  potongan uang muka, dan kontrabon.
- **Tutup sisa dan batal satu barang (R1-10, putaran ketiga).** Kelebihan uangnya ditulis bersama perubahan status, uang lama tanpa tanda ikut
  terhitung (juga di pratinjau dan perlu tidaknya persetujuan), dan pemindahan yang putus tampil di Posting Gagal lalu diteruskan sendiri.
  Batal satu barang pesanan khusus yang sudah dibayar: kelebihannya jadi titipan, sekali per barang.
- Saldo toko disebut **Saldo pelanggan** di layar, juga di peta akun; nama akun buku besar tetap.

## Keputusan (bawaan, bisa diubah pemilik)
- Kelebihan karena nilai pesanan turun pindah ke titipan otomatis saat disetujui. Pesanan bernota koreksi tidak ikut.
- Uang lama tanpa tanda dihitung dari keadaan pesanannya saat hendak dipindah, tanpa migrasi. Kas lama tanpa tanda dibiarkan.
- Titipan pelanggan ke pesanan yang belum dikirim dijurnal 2-1400 ke 2-1400, supaya kasusnya tetap punya jurnal.
- Kasus uang muka lama yang tidak menunjuk tagihan ikut mengurangi kelebihan yang tersisa, tetapi tidak ikut mundur (asalnya tidak diketahui).
- Kelebihan dari barang yang dibatalkan langsung pindah ke titipan, tidak menunggu nota kreditnya diterbitkan Finance (nilai pesanannya sudah turun).
- Uang muka satu kasus ditarik utuh; kelebihan tagihan lain di kasus itu kembali "belum dicatat". Izinnya cukup izin batal bayar.

## Uji
**Putaran pertama dan kedua:** 86 uji unit, 91 uji lama disesuaikan, tetangga lulus; MongoDB asli 12 alur mati di tengah dan 176
balapan putaran kedua, utuh. Sudah aman, tidak diubah: kelebihan bayar pelanggan dan uang muka pemasok yang dibayar di depan.
**Putaran ketiga:** 20 uji baru lulus (17 merah di kode lama; 3 sisanya menjaga kas dilepas lagi bila jurnalnya ditolak). Uji lama yang disesuaikan:
galat langkah titipan di `test_BTP4_tutup_sisa` (nominalnya kini sudah diketahui), dan hitungan buku di `test_GB_G6-B_retur_koreksi`: uji acaknya
merah sejak putaran pertama karena belum mengenal titipan, terlewat waktu itu. MongoDB asli, tiap titik sekali: batal retur jual per roll dan gaya
lama, batal retur beli, tutup sisa lunas, batal satu barang lunas, semuanya utuh. Dua orang, 6 kali per pasangan: batal retur lawan pencocokan
bank (di retur per roll pencocokan selalu menang duluan, urutan sebaliknya hanya teruji di dua pintu lain), dan batal retur, tutup sisa, batal
barang yang ditekan dua kali, utuh. `verify_uang_mundur` merah di ketiga berkas retur versi lama.
- **Belum diuji:** suite penuh, `gate.sh`, klik di peramban, dan skrip R1 `e11`. Merah sejak pohon dasar, bukan dari unit ini: `test_GB_G6-B_menggantung::test_G5_…`.
- **Integrator:** `services/uang_muka_mundur.py` di peta kode, aturan 3 dan 4 INV-CASH-03 di daftar invarian (daftar `TERTINGGAL` kini kosong).
