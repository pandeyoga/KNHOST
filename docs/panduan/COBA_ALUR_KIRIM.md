# Mencoba: barang pesanan dari rak sampai toko

Untuk mencoba sendiri di data contoh, mulai dari sales sampai barang diterima toko.

## Persiapan, satu perintah

Aplikasinya harus sudah menyala dan berisi data contoh (`docs/LOCAL_DEV.md`). Dari folder repo:

```bash
docker compose -f docker-compose.dev.yml exec backend python /app/scripts/siapkan_coba_alur_kirim.py --jalankan
```

Tanpa `--jalankan`, perintah itu hanya menampilkan apa yang akan disiapkan. Di Git Bash, jalankan `export MSYS_NO_PATHCONV=1` dulu. Boleh diulang kapan saja; yang sudah ada dilewati.

Yang disiapkan:
* tiga staf gudang Rancamalang (`staf.woven`, `staf.knitting`, `staf.transit`) dan satu sopir (`sopir.coba`)
* Mode latihan RFID, supaya bisa dicoba tanpa alat pembaca
* gerbang Soreang beserta alatnya
* satu ekspedisi bernama Ekspedisi Contoh
* tag latihan untuk roll barang yang dipakai di bawah

Selesai mencoba, kembalikan seperti semula:

```bash
docker compose -f docker-compose.dev.yml exec backend python /app/scripts/siapkan_coba_alur_kirim.py --bereskan --jalankan
```

Akunnya dinonaktifkan dan pengaturannya kembali. Pesanan dan surat jalan yang Anda buat tetap ada. Untuk memulai dari nol, pulihkan data contohnya (`bash scripts/dev_restore_demo.sh`), lalu siapkan lagi.

## Sebelum mulai

* Buka http://localhost:3000. Semua nama akun di bawah diikuti `@kainnusantara.id`. Sandinya sama dengan akun contoh lain (`docs/LOCAL_DEV.md`).
* **HP** berarti dibuka di HP, atau di jendela peramban yang disempitkan sampai selebar HP.
* Satu peramban hanya menyimpan satu akun. Supaya tidak keluar masuk terus, buka akun kedua di jendela penyamaran atau peramban lain.
* Catat nomor pesanannya, misalnya `CST/SO-00009`. Pesanan dan pengiriman contoh lain juga tampil di layar; abaikan saja. Kalau mencari, ketik nomor lengkap beserta awalannya, karena nomor yang sama bisa dimiliki PT lain.

## A. Rancamalang: satu pesanan dari dua gudang

| | Siapa | Yang ditekan | Yang terlihat |
|---|---|---|---|
| 1 | Sales `sales.cst` | **Buat pesanan**. Lokasi Bandung, pelanggan CV Kaos Polos Bandung Juara, **Pilih** > **Buka katalog**. Cari `BANGKOK TWILL 13` > **Lihat dan tambah** > **Per roll** > centang 2 roll > **Tambah 2 roll ke keranjang**. Ulangi untuk `CLARYN KNIT 07`. Lalu **Keranjang** > **Lanjut** > **Lanjut** > **Buat pesanan** | Pesanan baru di baris teratas, "Siap disahkan" |
| 2 | Admin Sales `salesadmin.cst` | Cari nomor pesanannya, klik, lalu **Periksa & lepas ke gudang** | "Tugas ambil sudah lahir" |
| 3 | `staf.woven`, HP | **Keluar** > pesanannya. Ketik atau pindai nomor tiap roll. Lalu **Bawa 2 roll ke Transit** | Hanya barang Woven. Sesudah Bawa: nomor TRF dan "Barangnya boleh lewat gerbang" |
| 4 | `staf.knitting`, HP | Sama seperti nomor 3 | Hanya barang Knitting |
| 5 | `staf.transit`, HP | **Pengiriman** > Barang tiba > **2 roll sudah tiba**, dua kali. Lalu buka Siap dimuat | "Lengkap": Woven 2 dari 2, Knitting 2 dari 2 |
| 6 | Admin Gudang `whadmin` | Gudang & Logistik > **Pengiriman**. Cari nomor pesanannya, centang. Pilih kendaraan `D 8451 XY` dan sopir `Sopir Coba` > **Buat pengiriman** > **Cetak surat jalan** | Nomor surat jalan sudah ada, "Berlaku saat berangkat". Stok belum keluar |
| 7 | `staf.transit`, HP | **Pengiriman** > Muat > truknya > **Cek roll saat naik truk**, tekan sekali lagi untuk mulai. Ketik atau pindai nomor tiap roll > **Selesai cek 4 roll** | Hitungannya naik per roll. Terakhir "Cek muat cocok: 4 roll" |
| 8 | `staf.transit`, HP | Kembali > **Foto muatan** > **Berangkat** > **Berangkat** | "Dalam perjalanan", "Surat berlaku" |
| 9 | `sopir.coba`, HP | Perjalanannya > **Buka tujuan ini** > **Sudah tiba** > **Foto serah terima** > isi nama penerima > **Serahkan barang** | "Terkirim", 1 dari 1 tujuan |

Yang menarik dicoba di nomor 7:
* Ketik nomor roll lain, misalnya roll yang tidak Anda pilih. Ditolak dengan sebabnya, dan hitungannya tidak berubah.
* Tekan kembali sebelum selesai. Berangkat tertahan, dan pilihannya **Lanjutkan cek** atau **Batalkan cek**.

Cek roll di Transit boleh dilewati, karena gudang contoh tidak mewajibkannya. Fotonya wajib.

## B. Soreang: satu gudang untuk semua jenis

Di sini barang tidak lewat Transit. Surat jalan terbit dulu, baru barangnya lewat gerbang dan naik truk.

1. `sales.kanda`: buat pesanan untuk PT Sprei Nyaman Lestari, lokasi Bandung. `MICROFLEX HITAM` 1 roll dan `PFP Woven Katun Poplin` 1 roll, dua-duanya **Per roll**. Pilih roll yang tertulis Soreang; kalau belum terlihat, tekan **Berikutnya**.
2. `salesadmin.kanda`: cari nomor pesanannya, lalu **Periksa & lepas ke gudang**.
3. `warehouse.soreang`, HP: **Keluar** > pesanannya > ketik atau pindai kedua roll. Woven dan knitting ada di satu daftar, dan tidak ada tombol Bawa.
4. `whadmin`: buat pengirimannya, sama seperti A nomor 6.
5. `whadmin`: Gudang & Logistik > **RFID** > **Monitor Gerbang**. Pilih Gate Keluar Soreang, pilih salah satu rollnya di bagian Simulasi pembacaan, **Coba baca**. Hasilnya **Ditahan**, karena surat jalannya belum terbit.
6. `warehouse.soreang`, HP: **Pengiriman** > Muat > truknya > **Terbitkan surat jalan** > **Terbitkan**.
7. `whadmin`: ulangi nomor 5. Sekarang **Lolos**, dan nomor surat jalannya disebut.
8. `warehouse.soreang`, HP: cek rollnya, foto muatan, lalu **Berangkat**, sama seperti A nomor 7 dan 8.
9. `sopir.coba`, HP: serahkan, sama seperti A nomor 9.

Pakai **Coba baca**, bukan Pantau langsung. Tanpa alat sungguhan, Pantau langsung selalu menulis gerbangnya mati.

## C. Lewat ekspedisi

1. `sales.cst`: buat pesanan untuk Toko Kain Sari Bumi, lokasi Bandung, `BANGKOK TWILL 13` 1 roll. Di langkah terakhir, isi Kurir **Ekspedisi**, nama ekspedisi **Ekspedisi Contoh**, layanan **Reguler**, lalu **Buat pesanan**.
2. `salesadmin.cst` melepas, `staf.woven` mengambil dan membawa, `staf.transit` menerima. Sama seperti A nomor 2, 3, dan 5.
3. `whadmin`: di Siap dimuat, centang pesanannya. Ekspedisi dan layanannya sudah terisi dari pilihan sales. **Buat pengiriman**.
4. `staf.transit`, HP: **Pengiriman** > Muat > Ekspedisi Contoh > **Diserahkan ke kurir** > **Sudah diserahkan**. Tidak perlu sopir atau foto. Sejak itu suratnya berlaku dan stoknya keluar.
5. `whadmin`: **Pengiriman** > Pengiriman berjalan > pengirimannya. Resinya boleh menyusul: isi **Nomor resi** > **Simpan resi**.
6. Kalau barangnya sudah sampai: **Tandai sampai** > isi nama penerima > **Tandai sampai**. Ketiga langkahnya hijau dan pengirimannya Selesai.

## D. Satu orang memegang banyak gudang

Buat satu pesanan lagi seperti A nomor 1 dan 2, tetapi belum diambil siapa pun. Masuk sebagai `warehouse.rancamalang`, buka Barang Keluar. Tugasnya terpisah: satu kelompok Gudang Knitting, satu kelompok Gudang Woven.

Untuk melihat satu gudang saja: di komputer lewat **Semua gudang** di atas daftar, di HP lewat nama lokasi di atas layar.

## E. Mencocokkan angkanya

Masuk sebagai `finance`, pilih PT-nya di atas layar (Cipta Sandang untuk bagian A dan C, Kanda Fabric untuk B).

* Akuntansi & Pajak > **Buku Besar**, cari nomor surat jalannya. Bagian A punya 4 jurnal: penjualan dan harga pokok untuk tiap barang.
* Keuangan > **Piutang** > nama tokonya. Piutang yang baru sama dengan total pesanannya, jatuh tempo 30 hari sesudah surat jalannya berlaku.
* Stok Barang (`whadmin`): berkurang tepat sebanyak roll yang dikirim.

## Kalau tidak seperti di atas

* **Gerbang ini sedang mati** saat Coba baca: jalankan lagi perintah persiapannya.
* **Roll belum bertag** saat Berangkat: rollnya bukan dari barang di panduan ini. Tekan **Cek roll saat naik truk** > **Buat label latihan**.
* **Akun tidak bisa masuk**: jalankan lagi perintah persiapannya.
* **"Tidak dijalankan, ini bukan data contoh"**: skripnya memang menolak berjalan di luar data contoh.
