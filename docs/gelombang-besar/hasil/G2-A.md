# G2-A — Pelanggan: daftar cukup sampai kota, alamat boleh banyak

Dasar `3069044b`, cabang `kerja/G2-A`.

## Yang berubah untuk pengguna
1. **Mendaftar pelanggan cukup nama toko, PIC, HP, dan kota** (komputer, HP, jadikan pelanggan dari prospek, impor). Jalan dan kode
   pos tidak ditanyakan. Kota wajib karena dipakai mencari toko kembar. Toko di luar negeri tetap bisa didaftarkan.
2. **Satu pengelola alamat** di kartu pelanggan komputer dan HP: tambah, ubah, arsipkan, pulihkan. Tiap alamat punya nama (Gudang,
   Toko, …), penerima, HP, jalan, kota, kode pos, catatan untuk pengirim, tanda "utama kirim" dan "untuk faktur".
3. **Alamat lengkap diminta saat pertama kali mengirim**, di langkah kirim pesanan dan tanpa keluar layar: checkout komputer dan HP,
   jual BS, kirim katalog sample, dan Ubah Pesanan. Kota dari pendaftaran sudah terisi.
4. **Ambil sendiri tidak butuh alamat**, termasuk di verifikasi Admin Sales (dulu ditolak).
5. **Faktur memakai alamat faktur.** Bila belum lengkap, faktur mencetak kotanya dengan keterangan alamat belum lengkap, dan verifikasi
   memberi tahu tanpa menahan. Syarat faktur pajak tidak diubah.
6. Pesanan lanjutan dari toko tanpa alamat (pesanan khusus) tetap terbit; verifikasi menahannya sampai alamat diisi lewat Ubah Pesanan.
7. Kota toko tidak lagi ikut berubah saat alamat kirim diganti.

## Bukti uji
* Server: `test_GB_G2-A_alamat.py` 16 uji, merah dulu lalu lulus. Uji terarah 90 berkas lain (pelanggan, pesanan, cetakan, pajak): 1.137
  uji, 5 gagal. Empat di antaranya gagal sama persis di dasar tanpa perubahan ini (`test_G2C2_T5…SW06`, `test_G3C_FX_I4…U1`,
  `test_PMT2…token_rekening_bank`, `test_tz_dini_hari_wib…TZ17`); `test_DS4…handheld_live` lulus saat diulang.
  Sesudah dua perbaikan terakhir hanya berkas yang terkait diulang: pemilih toko (45 lulus) dan cetakan (164 lulus, 1 gagal bawaan dasar).
* Layar (jest): 29 berkas terkait lulus (233 uji), termasuk 12 uji baru `g2aAlamatPelanggan`, 2 uji Ubah Pesanan, dan 1 uji jual BS.
* Peramban, sales PT KSC, HP 390 px dan komputer: daftar sampai kota; kelola, arsip, dan pulihkan alamat; pesanan kirim terkunci sampai
  alamat diisi di tempat, lalu terbit (HP SO-00115, komputer SO-00124 dengan dua alamat); Ubah Pesanan dari ambil menjadi kirim
  (SO-00117); katalog sample dan jual BS. Tanpa galat dari layar unit ini. Isian HP 44 px dan 16 px.
* Server hidup: 39 pelanggan lama (KSC dan Kanda) terbaca; 12 pesanan lama terbaca; faktur dua pesanan lama tercetak dengan alamat lama.
* Penjaga standar layar: jumlah pelanggaran sama dengan dasar (221 dan 3), tidak ada yang baru dari unit ini.
* Uji hidup menemukan dua kesalahan yang lalu diperbaiki: kota diminta ulang di komputer, dan nomor HP di faktur bukan milik alamat faktur.

## Dampak ke fitur lain
* Rute baru di `routers/customer_addresses.py`: `…/billing`, `…/archive`, `…/restore`. Rute lama tetap ada.
* `customers.city` + wilayah = domisili (dulu disalin dari alamat utama). Alamat bertambah `notes`, `is_billing`, `archived_at`; pesanan
  bertambah `billing_address`. Tidak ada migrasi: data lama dibaca apa adanya, pesanan lama tetap mencetak alamat kirimnya.
* Pemilih toko (`customer-picker`) ikut membawa kode wilayah domisili, hanya pada baris yang boleh dipilih.
* Penjaga baru `verify_pemilih_alamat.py` (INV-ALAMAT-01), terdaftar di `gate.sh`: menolak `addresses[0]` dan pemilih buatan sendiri.
  Pada kode dasar ia menemukan 14 tempat di 10 berkas; semuanya sudah memakai `customer_identity.alamat_*` atau `utils/alamatPelanggan.js`.
  Batasnya: pemilih yang menyimpan daftar ke variabel bernama lain tidak tertangkap (`BsJualModal` diganti dengan tangan).
* **Untuk integrator:** G1-D mengubah berkas yang sama (`CheckoutDrawer`, `CheckoutStep3`, `SalesPortal`, `MobileSalesApp`, `MobileCart`,
  `useAppActions`, `SalesOrderOverrideDialog`, `so_override_service`, `sales_orders`). Baris `addresses?.[0]` dari cabang itu harus
  menjadi `alamatUtama(...)`; penjaga akan menunjukkannya. Penyeragam kota G1-D belum dipakai di sini karena belum tergabung.
* Uji lama yang disesuaikan karena aturan pemilik berubah: `test_PLG3_alamat`, `test_PLG4_pintu_tulis`, `plg3AlamatForm`, `phase3P3`,
  `phase4R1`, `pk45KreditPelanggan`, `CustomerDuplicateDialog`. `barangBsJualHapus`: toko contoh diberi PIC dan HP.

## Keputusan yang diambil
* Wajib untuk mengirim: jalan, kota, nama penerima, dan HP penerima (dua terakhir terisi dari PIC). Kecamatan dan kode pos tidak wajib.
* Alamat tidak dihapus dari layar, hanya diarsipkan. Alamat utama kirim dan alamat faktur harus diganti dulu sebelum diarsipkan.
* Pilihan alamat di checkout pindah dari langkah 1 ke langkah 3, tempat memilih kirim atau ambil. Alamat utama terpilih sendiri.
* Yang tidak punya izin ubah pelanggan melihat kalimat siapa yang bisa melengkapi alamat, bukan tombol.
* Pelanggan lama yang datanya hanya berkota: pesanan kirimnya kini diminta alamat; pesanan yang sudah ada tidak berubah.

## Yang belum
* `MobileCartSheet.jsx` dan `components/CustomerPanel.jsx` tidak dipakai layar mana pun; hanya disesuaikan, tidak dihapus.
* Kalimat kecil di kepala form pelanggan diganti sesudah layar uji dibangun; diperiksa lewat uji layar, tidak dilihat di peramban.
* Skrip data contoh masih memakai alamat pertama (di luar penjaga); aman karena datanya punya satu alamat.
