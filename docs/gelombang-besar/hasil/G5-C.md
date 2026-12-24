# G5-C — Keep dan Pending yang jelas; rincian pelanggan lengkap

Status: **selesai dengan catatan** (menunggu tinjauan). Dasar `f8060689`, cabang `kerja/G5-C`.
## Yang berubah bagi pengguna
- **Satu kosakata** di semua layar, pemberitahuan, dan galat: **Keep** = barangnya ada dan ditahan; **Pending** = barangnya belum ada; **Belum diverifikasi
  Admin Sales** = status pesanan tersendiri. "Backorder", "pendingan", "booking", "ter-reservasi" tidak dipakai lagi.
  Pelacak SO dan cetakan memakai kata yang sama (dulu "Dicadangkan" dan "Menunggu stok").
- **Kartu Keep & Pending** (beranda sales, Meja Admin Sales, tab Pesanan; komputer dan HP) bisa dilihat **per barang** atau **per pesanan**. Barang dibuka → siapa
  yang menahan, berapa, sejak dan sampai kapan; pada Pending → menunggu kedatangan mana, tanggalnya, dan berapa yang belum ada kedatangan.
- **Batas waktu terlihat**: lama tahan dan batas umur dari pengaturan PT ditulis di kartu; tiap baris menulis sisa waktunya ("5 jam lagi", "Lewat batas").
- **Unduh** Excel/CSV dari kartu itu berisi pesanan yang sama dengan yang tampil.
- **Aksi di tempat**: Perpanjang, Jadikan pesanan jalan (sales: diajukan; Admin Sales: diperiksa lalu dilepas ke gudang), Lepas barang.
- Pending terisi atau stoknya datang → pemberitahuan ke **sales pesanan** (dulu hanya pemegang toko), dengan jumlah yang datang dan yang masih ditunggu.
- **Rincian pelanggan** di HP kini sama isinya dengan komputer: surat jalan, isi pesanan, harga khusus, rekening koran, titipan, dan lainnya. Tambahan di
  keduanya: belanja 12 bulan, terakhir beli, rata-rata, jatuh tempo berikutnya, dan barang yang sering dibeli dengan tombol **Pesan lagi**.
- Bagiannya terlipat dan dibuka satu per satu. Bagian baru: Barang yang Sering Dibeli, Faktur, Harga Khusus, Retur, Kunjungan, Alamat & Kontak.
- Tabel pesanan dan tagihan di kartu pelanggan muat di layar 1366 tanpa digeser; di HP menjadi kartu.

## Cara kerjanya
- `services/keep_pending.py` = satu hitungan untuk layar dan ringkasan: ditahan dari roll nyata, ditunggu dari kekurangan pesanan, kedatangannya dari
  `pasokan_bebas` (sama dengan tiga angka stok). Pesanan lama yang tidak mencatat roll dibaca dari pembagiannya; tidak ada data yang ditulis ulang.
- `POST /sales-orders/{id}/extend-reservation` baru: hanya bila batas yang dilihat penekan masih sama. `sales.keep_max_age_days` membatasi perpanjangan
  oleh sales; pemegang izin verifikasi boleh lewat.
- Mengajukan pesanan kini memegang kunci yang sama dengan Lepas (`so_lifecycle_service.submit_core`). Dulu keduanya bisa dijawab berhasil bersamaan.
- `services/rincian_pelanggan.py` + `GET /customers/{id}/card/{summary,products,invoices,prices,returns,visits}`; izin tiap bagian di `party_card`. Angka belanja
  dari `definisi_penjualan` (tanpa PPN, tanpa batal/sampel/pengganti); jatuh tempo dari jadwal tagihan. Layar bersama: `features/crm/rincian/`.

## Bukti uji
- Uji baru: `test_GB_G5-C_keep_pending.py` 13 lulus, `test_GB_G5-C_rincian_pelanggan.py` 9 lulus, `g5cKeepPending.test.js`, `g5cRincianPelanggan.test.js`.
- Uji lama terkait: @@
- Uji lama yang disesuaikan karena istilah atau susunan berubah: `phase4R1/R5/R8`, `trial22Okt`, `uatV3SpecialOrder`, `mnt3SatuForm`, `kartuPihak1PesananSj`,
  `test_MNT3_kartu_pintu` (bagian baru), acuan `test_KPT7_setara` (dua kunci pemberitahuan kini per penerima), `test_G4E_T1`, dan empat uji `tests/` lama.
- Server uji, empat penekan bersamaan pada pesanan yang sama: perpanjang, lepas, dan ajukan masing-masing satu berhasil, tiga ditolak dengan kalimat jelas.
- Peramban: @@
- Penjaga: @@

## Dampak ke fitur lain
- `sections_allowed` kartu pelanggan bertambah enam kunci; yang lama tetap. Akun yang hanya boleh melihat pelanggan kini mendapat Kunjungan dan Alamat & Kontak.
- Nomor dokumen di aplikasi HP sekarang membuka ringkasannya (`MobileAppSwitch` memasang pratinjau dokumen); dulu tidak bereaksi.
- Titipan: akun tanpa izin pengaturan tidak lagi memanggil aturan khusus pelanggan saat kartu dibuka (dulu selalu ditolak).
- `keep-pending` tetap mengirim kolom lama (`in_transit`, `keep_limit_days`).
## Keputusan
- Pesanan yang sebagian barangnya ada dan sebagian ditunggu tampil sekali di **Pending** pada daftar per pesanan; per barang tiap jumlah di tempatnya.
- "Pesan lagi" membuka kasir untuk toko itu dengan barangnya sudah dicari; jumlahnya tetap diisi sales.
- Jumlah belum lunas hanya ditulis di kepala kartu, supaya tidak ada dua angka berbeda (jadwal tagihan belum memuat pesanan yang belum disetujui).
## Belum
- Lepas tidak meminta alasan, sama dengan pintu yang ada.
- `ProductMasterForm.jsx` memanggil aturan pengaturan yang sama tanpa memeriksa izin; di luar unit ini.
