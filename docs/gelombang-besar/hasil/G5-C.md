# G5-C — Keep dan Pending yang jelas; rincian pelanggan lengkap

Status: **selesai dengan catatan** (menunggu tinjauan). Dasar `f8060689`, cabang `kerja/G5-C`, sudah digabung dengan `1a980395`.
## Yang berubah bagi pengguna
- **Satu kosakata** di semua layar, pemberitahuan, dan galat: **Keep** = barangnya ada dan ditahan; **Pending** = barangnya belum ada; **Belum diverifikasi
  Admin Sales** = status pesanan tersendiri. "Backorder", "pendingan", "booking", "ter-reservasi" tidak dipakai lagi.
  Pelacak SO dan cetakan memakai kata yang sama (dulu "Dicadangkan" dan "Menunggu stok").
- **Kartu Keep & Pending** (beranda sales, Meja Admin Sales, tab Pesanan; komputer dan HP) bisa dilihat **per barang** atau **per pesanan**. Barang dibuka → siapa
  yang menahan, berapa, sejak dan sampai kapan.
- **Pending dibagi menurut asal barangnya**: "300 yard terikat ke PO KSC/PO-00037, 09 Des" (sudah milik pesanan itu), "perkiraan" (kebagian menurut antrean,
  belum terikat), "di lot lain, menunggu persetujuan toko", dan **"belum ada pasokannya"** berwarna merah. Jumlah keempatnya selalu sama dengan yang ditunggu.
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
  `pasokan_bebas.pasokan_pesanan` (sama dengan tiga angka stok dan rincian pesanan). "Terikat" = `backorders[].kedatangan` yang dokumennya masih berjalan. Pesanan lama yang tidak mencatat roll dibaca dari pembagiannya; tidak ada data yang ditulis ulang.
- `POST /sales-orders/{id}/extend-reservation` baru: hanya bila batas yang dilihat penekan masih sama. `sales.keep_max_age_days` membatasi perpanjangan
  oleh sales; pemegang izin verifikasi boleh lewat.
- Mengajukan pesanan kini memegang kunci yang sama dengan Lepas (`so_lifecycle_service.submit_core`). Dulu keduanya bisa dijawab berhasil bersamaan.
- `services/rincian_pelanggan.py` + `GET /customers/{id}/card/{summary,products,invoices,prices,returns,visits}`; izin tiap bagian di `party_card`. Angka belanja
  dari `definisi_penjualan` (tanpa PPN, tanpa batal/sampel/pengganti); jatuh tempo dari jadwal tagihan. Layar bersama: `features/crm/rincian/`.

## Bukti uji
- Uji baru: `test_GB_G5-C_keep_pending.py` 16 dan `test_GB_G5-C_rincian_pelanggan.py` 9; `g5cKeepPending.test.js` 9 dan `g5cRincianPelanggan.test.js` 11.
  Bagian terikat/belum ada pasokan ditulis ujinya dulu dan gagal di kode lama (2 uji server, 2 uji layar).
- Uji terkait pada pohon gabungan: 623 uji server lulus, 2 merah, dan keduanya merah juga di `1a980395` tanpa perubahan unit ini:
  `test_ADP5_info_roll::test_handheld_info_luar_cakupan_404` dan `test_G3C_FX4_terakhir::…U5_sapuan_hitungan_total_ratchet`; layar 220 lulus (18 pola berkas).
- Uji lama yang disesuaikan karena istilah, arti, atau susunan berubah: `phase4R1/R5/R8`, `trial22Okt`, `uatV3SpecialOrder`, `mnt3SatuForm`, `kartuPihak1PesananSj`,
  `test_MNT3_kartu_pintu` (bagian baru), acuan `test_KPT7_setara` (dua kunci pemberitahuan kini per penerima), `test_G4E_T1`, `test_ADP5_info_roll` (satu
  label), `test_GB_G1-C_unduh_saringan_layar` (Keep 3 → 2: yang masih menunggu barang pindah ke Pending), dan tiga uji `tests/` lama.
- Server uji, empat penekan bersamaan pada pesanan yang sama: perpanjang, lepas, ajukan, dan lepas lawan ajukan masing-masing satu berhasil, tiga ditolak
  dengan kalimat jelas. Dua pesanan 300 yard bersamaan atas kedatangan 400: terikat 300 dan 100, dan kartu menulis 400 terikat + 200 belum ada pasokannya = 600.
- Peramban 1366 dan HP 390, sales dan Admin Sales: Keep, Pending, aksi, dan semua bagian rincian pelanggan, tanpa galat dan tanpa geser samping.
  Perubahan sesudah bangunan ke-2 (pembagian Pending, tabel tagihan dan retur, kepala bagian) diperiksa dengan memasang hasil gambar komponennya ke halaman
  bangunan ke-2, jadi klik di bagian itu hanya diuji lewat uji layar. Perlu dilihat sekali di bangunan gabungan.
- Penjaga: sepuluh merah di cabang ini dan juga di `1a980395`, tanpa pelanggaran baru (`verify_approval_queues`, `verify_auth_coverage`, `verify_entity_label`,
  `verify_line_scope`, `verify_no_secrets`, `verify_numeric_bounds`, `verify_qty_dual`, `verify_ref_unlink`, `verify_to_list_bound`, `verify_ui_standard`); selebihnya hijau.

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
- Kedatangan yang dibuat **sesudah** pesanan disimpan (misalnya PO dari permintaan beli pesanan itu) baru terikat bila pesanannya disimpan lagi; sampai saat itu
  tertulis "perkiraan". Pengikatannya ada di G5-B (`alokasi_pesanan.ikat_kedatangan`).
- `ProductMasterForm.jsx` memanggil aturan pengaturan yang sama tanpa memeriksa izin; di luar unit ini.
