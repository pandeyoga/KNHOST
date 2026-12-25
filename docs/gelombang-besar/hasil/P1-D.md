# P1-D — Isian layar yang hilang atau salah baca

Status: selesai dikerjakan, menunggu ulasan. Cabang `kerja/P1-D`, dasar `a96a887f`.

## Yang berubah untuk pengguna
- **Jendela tertutup hanya bila berhasil** (S-1, W-1). Checkout dan jendela lain tetap terbuka beserta isinya bila server menolak; galatnya
  tampil di dalam, tombolnya mati selama menyimpan. Jendela tidak lagi mengosongkan diri saat layar di belakangnya segar.
- **Angka punya satu arti** (S-4, S-4b, S-4c) di layar, server, dan berkas unggahan: titik = ribuan, koma = pecahan. "1.400,5" = 1.400,5;
  "60.5" dari papan angka HP = 60,5; "1.400" = 1.400 dengan hasil baca di bawah kotak dan tombol "Maksudnya 1,4". Dulu "1.400,5" menjadi
  1,4005. Unggahan CSV menolak tulisan yang meragukan. Faktor satuan 0,9144 tidak lagi disimpan 0,91.
- **Sales HP** (S-2, S-3, S-5, S-6, S-7, S-9, S-11, S-14, A-2): jumlah baris per roll terkunci di semua langkah; hasil cari katalog langsung
  terlihat; angka memakai koma; nama barang utuh; alasan tombol mati terbaca; alasan selisih bayar dipilih orangnya; satu kata
  "Terkonfirmasi"; perjalanan pesanan ikut segar; menu yang punya layar HP tidak tampil dua kali.
- **Pesanan khusus** (S-12): aturan pemakaian warna sama dengan R&D dan master barang, diperiksa server saat dibuat, diajukan, dan diubah.

## Pintu bersama dan penjaga (terdaftar di `gate.sh`, uji diri dua arah)
- `DecimalInput`, `MoneyInput`, `utils/decimalInput.js` ↔ `core_utils.parse_decimal`, `csv_money.py`: satu tabel contoh
  (`contohAngka.json`) dipakai uji layar dan server. Angka tampil: `utils/formatters.js` dan `core_utils.qty_num_id`.
- `verify_isian_angka.py` (usul INV-UI-16): isian angka, pembaca ketikan, dan angka tampil hanya lewat pembantu bersama.
- `verify_jendela_aman.py` (usul INV-UI-17): jendela tidak menutup sebelum hasilnya diketahui.

## Bukti
- Uji gagal dulu, kecuali: angka pada pesan server (S-5) dan sisi layar S-12 ditulis bersama atau sesudah kodenya; S-9 dan S-14 tidak
  punya bukti merah yang bersih.
- Layar: 191 lulus (semua uji P1-D, `mobileShell`, `audit2G2`, `f15SamplePayment`); tetangga 5 berkas 54 lulus sesudah satu uji
  disesuaikan: `latihS2TagihanAmbang` "1000" → "1.000", akibat S-4c.
- Server: arti angka 57, pesan jumlah roll 4, pesan angka 11, warna pesanan khusus 7 (6 merah di kode lama); tetangga arti angka 103.
- Tetangga server S-12 dan S-5 (`G6-A_acuan_warna`, `CRT3_gerbang`, `G1H_pantone`): 39 lulus.
- Peramban, HP 390 dan komputer, akun sales: cari "denim", isi 1.400,5 lalu 233,37, keranjang sampai langkah 3 (Rp 9.568.170 cocok),
  penagihan, janji bayar, pesanan khusus. Tanpa galat konsol. Dari sini ditemukan dan dibetulkan: tombol "Maksudnya 1,4" tidak bisa
  ditekan dan kotak jumlah terdesak di HP (dicek ulang di peramban, HP dan komputer).
- Sesudah menggabung cabang bersama: 23 uji layar dan 3 pemeriksa hijau; uji server tidak diulang.
- **Belum diuji**: ±120 uji layar tetangga lain, `gate.sh`, tombol "Buat pesanan" sampai tersimpan, layar gudang dan keuangan di peramban.

## Keputusan bawaan (bisa diubah pemilik)
- "1.400" dibaca seribu empat ratus. Daftar panjang roll menolak "45.125" karena bisa dua arti.
- Layar versi komputer yang punya layar HP hanya muncul di "Cari menu", bertulis "Tampilan lengkap".
- Pesanan khusus lama yang sudah menunggu persetujuan tidak diperiksa ulang warnanya.
- Unggah foto bukti bayar (S-13) tidak dikerjakan sesuai tugas.
