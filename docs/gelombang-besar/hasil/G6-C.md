# G6-C — Retur ringkas satu alur, komputer dan HP

Dasar `274c1ef3`, cabang `kerja/G6-C`. Form yang sama (`features/sales/retur/AjukanRetur.jsx`) dipakai di Retur › Retur Pelanggan,
jendela pesanan, HP › Lainnya › Retur Penjualan, dan kartu pesanan HP. Form lama dan layar pemeriksaan awal HP dihapus.

## Yang berubah untuk pengguna
1. **Satu form, satu kali kirim**: alasan, foto, cara barang kembali, tanggal, dan alamat jemput ditanya satu kali saat mengajukan.
2. **HP tanpa sinyal**: retur berikut fotonya tersimpan di HP, terkirim sendiri saat sinyal kembali, dan langsung muncul di daftar.

## Putaran 2 dan 3 (sesudah tinjauan)
1. **Rincian retur** menuntun menurut keadaan barang. **Komisi** dipotong menurut putusan per roll. **Barang belum kembali** punya antrean di
   Meja Admin Sales, Meja Saya, dan beranda HP sales (`returns.barang_kembali_terlambat_hari`, 7 hari, per PT).
2. **Pesanan pengganti** hanya untuk roll Tukar Barang yang masih menunggu. **Barang tanpa nomor roll** diajukan dengan mengisi jumlah.
   **Lewat batas**: alasan ditulis di dialog Setujui. **Hangtag dan label** wajib dicentang sudah diperiksa saat menyetujui.
3. **Dua retur dari satu pesanan** diproses bergiliran (`kunci_uang_retur.py`). Kelebihan nota masuk ke tunai atau saldo sesuai putusan.
4. **Membatalkan pesanan pengganti** (juga kedaluwarsa) mengembalikan saldo retur lebih dulu; bila gagal, pesanannya tidak jadi batal.
5. **Server mati di tengah** proses uang, pembalikan, dan penerimaan roll diteruskan sendiri sesudah 10 menit.

## Putaran 4 (sisa jalur uang retur)
1. **Satu harga** (`services/harga_berlaku.py`): nilai retur, perkiraan di layar, dan harga pesanan pengganti membaca harga yang berlaku sesudah
   koreksi. Barang yang sama tidak pernah ditagih lagi; bila harganya turun, selisihnya tetap saldo pelanggan. Pajak pengganti ikut pesanan asal.
2. **Satu aturan uang muka dan piutang** (`gl_service.seimbangkan_uang_muka`): uang muka menutup piutang barang yang sudah dikirim, dua arah,
   dihitung ulang sesudah kirim, retur, pembalikan, batal pakai saldo, dan tutup sisa. Nota retur hanya memotong tagihan barang terkirim.
3. **Membuat pesanan pengganti** menyimpan niat; bila servernya mati, pesanan yang sudah lahir dipakai lagi, tidak dibuat dua kali.
   Retur yang sudah punya pesanan pengganti tidak bisa dibalik sebelum penggantinya dibatalkan.
4. **Pindai dan penolakan retur** yang terputus diteruskan sampai rollnya pindah, ongkirnya diputus (pintu G4-B), dan kabarnya terkirim satu kali.
   Barang retur yang sudah ditolak lalu dititip di gudang tidak masuk stok, juga saat diteruskan sesudah server mati.
5. **Layar**: "Lengkapi" tampil di layar utama retur; selama belum tuntas, "Selesaikan" dan "Pembalikan" tidak ditawarkan. Istilah
   "Saldo pelanggan" kini juga di Finance (Titipan & Saldo Pelanggan), Kebijakan Retur, pesan galat, dan keterangan jurnal.
6. **Roll retur yang ditahan** (gudang atau MD Quality) tetap ikut alur returnya: pindah gudang, dinilai, atau kembali ke pelanggan. Dulu
   terlewat, dan bisa lahir roll kedua. Nasibnya menunggu tahanannya lepas; roll pengganti yang batal selagi ditahan tetap Ditahan.
7. **Koreksi harga dan tukar barang** (aturan G6-B) cocok dalam urutan mana pun: harga turun ikut turun, harga naik tidak menagih barang yang
   sama, dan retur yang dibalik membuat rollnya menyusul dikoreksi.

## Aturan yang ditegakkan
* Satu kiriman = satu retur utuh yang langsung menunggu persetujuan. Isian salah tidak menyimpan apa pun; kiriman ulang tidak menggandakan.
* Retur baru memakai alur ringkas (`returns.alur_dua_tahap` bawaan nyala, tetap bisa dimatikan per PT). Retur yang sudah ada tidak pindah alur.

## Bukti uji
* Uji milik unit ini di pohon gabungan akhir (memuat G2-C r3, G3-C r5, G4-A r4, G4-B r2): 125 lulus. Pada kode sebelumnya: uang muka 5 dari 5
  gagal, harga pengganti 7 dari 7, mati di tengah 5 dari 5, urutan acak 21 dari 24, tahanan dan kabar 5 dari 8.
* Tetangga di pohon yang sama, 8 berkas (ongkir dan truk retur, batal pesanan, koreksi sesudah retur, retur dua tahap): 126 lulus. Layar 20
  berkas: 136 lulus. Sepuluh penjaga statis yang tersentuh: 0 pelanggaran.
* MongoDB asli di pohon akhir: 15 pasangan bersamaan (tolak dan uang, koreksi dan retur, dua retur), 0 salah; server mati saat tolak, tolak
  berongkir, kembali, tiba: lulus. Sebelum gabungan terakhir: 50 rangkaian acak, 65 pasangan, mati saat gudang, ganti, balik, dan peramban 1366/390 px: lulus.
* **Belum diuji** sesudah gabungan terakhir: rangkaian acak dan mati saat gudang, ganti, balik di MongoDB asli; tutup sisa, uang muka PT,
  posting terhenti, dan uji retur lama lainnya; peramban. Roll ditahan dan barang titipan retur ditolak baru diuji di DB tiruan.

## Dampak ke fitur lain
* `POST /sales-returns` dan `/sales-returns-precheck*` tetap ada untuk aplikasi HP versi lama.
* Tersentuh: batal dan kedaluwarsa pesanan, nota kredit, saldo pelanggan, `niat`, pembuatan pesanan (hanya pesanan pengganti), dan satu
  aturan uang muka di `batal_sj`, `ongkir_nota`, `posting_registry`, `so_close_remaining_service`. Gudang: `return_qc2_nasib` (roll ditahan).

## Keputusan yang diambil
* **Perlu diketahui pemilik**: dengan alur ringkas sebagai bawaan, uang retur baru di semua PT diproses Finance sebelum QC Rancamalang.
* Satu retur untuk satu pesanan; bila memuat barang tanpa nomor roll, seluruhnya memakai alur lama.
* Diskon "kurangi tagihan" yang tidak lagi muat di tagihan menjadi saldo pelanggan.

## Belum dikerjakan
* Angka retur dan titipan yang terlanjur salah tidak dibetulkan otomatis; perlu diperiksa Finance. Kartu kredit pelanggan masih menulis "Titipan & saldo kredit" (unit lain). Materi pelatihan retur masih bergambar form lama.
