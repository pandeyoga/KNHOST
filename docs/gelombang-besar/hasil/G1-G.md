# G1-G — Cetakan benar, retur beli lengkap, umpan balik desain, tanpa skrip pihak luar

Status: **SELESAI DENGAN CATATAN**. Dasar `0f05c380`, cabang `kerja/G1-G`.

## Yang berubah bagi pengguna
1. **Cetakan beralamat dan bernilai benar.** Alamat cetak lewat satu pintu (`services/alamat_cetak.py`): alamat yang disimpan
   saat barang berangkat, lalu alamat pesanan, lalu alamat utama pelanggan. Surat jalan yang sudah keluar tidak ikut berubah
   saat pelanggan pindah alamat. Voucher biaya masuk mencetak nilainya (dulu Rp 0). Ikut dibetulkan: pesanan khusus
   (semua barang), surat pengambilan (roll cadangan, tanpa tugas batal), simpan ke rak, bukti terima barang, stock opname
   (belum dihitung = "-", bukan selisih minus), surat jalan kirim balik retur, dokumen pajak retur, rencana bayar.
2. **Kirim retur ke pemasok** menanyakan cara kirim (armada sendiri, ekspedisi, diambil pemasok), kurir, nomor resi, tanggal,
   catatan. Tampil di rincian, riwayat, pratinjau, cetakan, dan unduhan daftar; komputer dan HP memakai layar yang sama.
3. **Umpan balik desain** tersimpan lagi, dan pemberitahuannya sampai ke pemilik desain.
4. **Halaman aplikasi tidak memuat skrip atau huruf dari pihak luar.** Perekam sesi dicabut; Manrope dan Outfit ada di
   `frontend/public/fonts` (lisensi OFL). Penjaga baru `verify_tanpa_skrip_luar.py` masuk `scripts/gate.sh`.
5. **Pengiriman** memakai alamat dan telepon di surat jalannya. Dulu pesanan terkirim sebagian yang alamatnya diganti membuat
   lembar pengiriman berbeda dengan surat jalan. Pesanan ambil sendiri tidak menampilkan alamat.
6. Laporan, pencarian, dan meja kerja yang membaca nama kolom lama (SKM-05 s.d. 14, kode karyawan) kini membaca kolom tersimpan.

## Bukti uji
* Uji baru: 79 uji backend dalam 5 berkas `test_GB_G1-G_*.py`, semua lulus. Pada kode dasar: cetakan 29 gagal dari 52,
  kirim retur 8 dari 9, kolom tersimpan 10 dari 10. Setiap jenis cetakan (36) wajib punya kasus; jenis baru tanpa kasus = merah.
* Layar: `gbG1GKirimReturBeli` 4 lulus. `polaUiPembelian` dan `formModalMobile` lulus.
* Uji lama terkait, empat kelompok (sebagian berkasnya sama): 149, 456, 420, dan 178 lulus, 2 gagal. Keduanya gagal sama
  pada kode dasar: `test_KB3_1_fondasi` U13 dan `test_PMT2_instruksi_bayar` token rekening bank.
* 7 berkas uji layar makloon gagal, sama persis pada kode dasar: `cmdk` meminta `@radix-ui/utils/dom`, sedangkan versi yang
  terpasang di mesin uji (0.0.5) tidak memuatnya. Perlu pemasangan ulang paket; bukan dari perubahan unit ini.
* Build + peramban (1366 px dan 390 px): tidak ada permintaan ke luar, huruf termuat dari server sendiri, pop-up Kirim
  tersimpan dan tampil di rincian. Penjaga skrip luar: dasar 6 pelanggaran, sekarang 0, juga pada hasil build. Tinggi 44 px
  tombol kaki pop-up diubah sesudah build itu, jadi belum dilihat di peramban.
* 37 penjaga statik dibandingkan dengan dasar: tidak ada pelanggaran baru (yang sudah merah di dasar tetap merah: `ui_standard`,
  `entity_label`, `qty_dual`, `to_list_bound`, `numeric_bounds`, `no_secrets`). `gate.sh` tidak dijalankan (aturan unit).

## Dampak ke fitur lain
* Tanda tangan elektronik terikat isi cetakan. Dokumen lama yang isi cetakannya kini dibetulkan akan terbaca "tidak berlaku
  untuk versi ini" dan perlu ditandatangani ulang. Di database uji tidak ada tanda tangan; data nyata belum diperiksa.
* `shipments` dan barang keluar manual bertambah kolom `ship_to`. Dokumen lama tanpa kolom itu tetap terbaca.
* `purchase_returns` bertambah `ship_method`, `ship_date`; pemanggil lama tanpa isian tetap diterima.
* Tombol kaki semua pop-up baku di HP menjadi 44 px (dulu 40), satu baris di `styles/components.css`.

## Keputusan
* Ekspedisi wajib bernama; nomor resi boleh kosong dan hanya untuk ekspedisi; tanggal kirim tidak boleh sesudah hari ini.
* Permintaan harga ke beberapa pemasok tidak menyebut nama pemasok lain ("3 pemasok yang diundang").
* Perekam sesi sempat aktif bagi semua pengguna; **pemilik memutuskan** apakah rekaman lama di pihak luar diminta dihapus.
* Tidak ada daftar pengecualian pada penjaga skrip luar. Gambar peta OpenStreetMap tetap dipakai (gambar, bukan skrip).

## Belum / di luar unit
* **Perlu keputusan pemilik:** surat jalan mencetak "Klaim/retur maksimal 7 hari" sedangkan kebijakan retur bawaan 21 hari.
* SKM-04 dikerjakan G1-C. SKM-13 di `stock_figures.py` dan `return_qc2_transit.py` tidak punya kolom sumber (wilayah G1-D).
* Diubah tanpa uji khusus: SKM-11, SKM-14, `routers/rnd.py`, `ai_tools.py`.
* Tanpa alamat karena dokumennya tidak menyimpan: nota retur jual, nota kredit, denda, kwitansi, rencana bayar, dan barang
  keluar manual dengan penerima ketikan bebas.
* Untuk integrator: catat INV-UI-LUAR-01 di `memory/INVARIANTS.md`, dan `alamat_cetak.py` di `CODEBASE_MAP.md`.
