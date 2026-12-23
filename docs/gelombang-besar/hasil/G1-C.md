# G1-C — Aplikasi HP sales dan unduhan: angka dan aturan yang sama dengan layarnya

Dasar `0f05c380`, cabang `kerja/G1-C`.

## Yang berubah untuk pengguna
1. **Prospek di HP.** Tahap prospek satu daftar dari server untuk komputer dan HP; tahap yang dulu ditolak tidak lagi muncul.
   Prospek bertahap lama tetap terlihat. Prospek yang selesai disembunyikan sampai diminta.
2. **Jadi pelanggan dari HP** menanyakan nama toko, PIC, nomor HP, dan kota lewat dialog yang sama dengan komputer.
   Alamat jalan boleh menyusul (S2).
3. **"Belum lunas" di HP** = sisa piutang resmi. Contoh Toko Kain Sinar: dulu Rp 20.083.230, sekarang Rp 6.694.410 (sama dengan
   kartu pelanggan). Pesanan tunai yang belum dibayar dan piutang di PT lain ditulis terpisah, tidak dijumlahkan.
4. **Selesai kunjungan di HP** menanyakan hasil, catatan, dan pesanan yang dihasilkan (dulu selalu "Lainnya"). Daftarnya sama
   dengan komputer; pesanan harus milik sales itu dan pelanggan yang dikunjungi.
5. **Unduhan = daftar.** Aturan "milik saya", barang eksklusif, dan batas lini ditulis satu kali dan dipakai daftar serta berkas.
   Sales yang dulu mendapat berkas kosong (retur, pesanan khusus) kini mendapat isi yang sama dengan layarnya.
6. **Unduhan mengikuti saringan yang sedang dilihat**: Penjualan Saya (kelompok status, urutan, kata cari), kwitansi yang belum
   dicocokkan dengan bank, usulan jurnal (termasuk draf), eskalasi (jenis tugas). Nama saringan tertulis di lembar Ringkasan.
7. **Ekspor PO**: "Sisa hutang" dihitung dari tagihan pemasok, bukan nilai PO; ada kolom "Sudah ditagih". Sisa tagihan
   penjualan tidak lagi memuat pesanan batal.
8. Kolom "Hasil" ekspor kunjungan memakai nama, bukan kode; ada kolom No. pesanan dan Catatan.

## Bukti uji
* Backend: 21 uji baru (40 kasus) di lima berkas `test_GB_G1-C_*`, semuanya lulus. Uji terarah 29 berkas:
  276 lulus, 1 dilewati. Sesudah perubahan terakhir, 18 berkas yang memakai ekspor/enum/kunjungan: 157 lulus, 3 gagal di
  `test_G4C_T8_pembaca_hutang.py`; tiga uji yang sama juga gagal di dasar `0f05c380` tanpa perubahan unit ini.
* Layar (jest): 232 uji lulus di 29 berkas, ditambah uji unduhan Penjualan Saya. `phase4R2` tidak bisa dimulai (batas tumpukan
  saat membaca `FilterBuilder.jsx`), sama di dasar. Beberapa berkas uji butuh peta modul tambahan untuk paket `@radix-ui/utils`
  yang belum ada di `craco.config.js`; dijalankan dengan peta itu lewat baris perintah.
* Aplikasi utuh (sales, PT KSC): Penjualan Saya, unduhan = layar di sembilan kelompok dan retur (tiga akun); "belum lunas" HP =
  piutang resmi untuk 43 pelanggan dua PT; sisa hutang PO KSC Rp 1.170.528.830 = jumlah tagihannya.
* Peramban HP 390 px dan komputer: catat prospek, geser tahap, jadi pelanggan, mulai/selesai kunjungan dengan pesanan, belum
  lunas, unduh Excel (9 baris = 9 di layar). Tanpa galat jaringan maupun konsol. Isian HP 16 px, tinggi 48 px;
  tombol di kaki dialog bersama masih 40 px (`FormModal`, wilayah U1).
* Penjaga standar layar: tidak ada pelanggaran baru dari berkas unit ini.

## Dampak ke fitur lain
* `GET /api/enums` bertambah `lead_stage`, `lead_source`, `visit_outcome`. Butir enum boleh punya `lama` (ejaan lama yang tersimpan).
* `LocationFields` punya prop `sampaiKota` (kecamatan & kode pos tidak wajib) — bisa dipakai G2-C.
* Spesifikasi ekspor punya `screen_filter`; menambah saringan layar = satu fungsi di `services/saringan_layar.py`. Saringan yang
  tidak dikenal ditolak, tidak diam-diam mengunduh semua.
* Dataset ekspor baru yang memuat pelanggan/sales wajib memilih aturan pemilik atau menulis alasan terbukanya (dijaga uji).
* Uji lama yang disesuaikan karena S2 (alamat jalan tidak wajib): `test_PLG5_impor_lead.py` U6, `LeadsPipeline.test.jsx`.

## Keputusan yang diambil
* Hasil kunjungan kosong (kiriman antrean HP versi lama) dicatat "Lainnya", tidak ditolak.
* Berkas dari layar "Saya" tetap hanya milik orang itu, walau perannya boleh melihat semua.

## Yang belum
* Penyeragaman aturan pemilik untuk daftar layar lain dikerjakan G1-E; fungsinya sudah tersedia di `services/pemilik_dokumen.py`.
* Ekspor "Pesanan penjualan" dari Pusat Export memuat pesanan sampel (ada kolom Jenis); layar Pesanan tidak.
* Satu pertanyaan cakupan data untuk pemilik ditulis di laporan kerja (di luar repo).
