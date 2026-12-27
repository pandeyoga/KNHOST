# Cara kerja sementara sampai diperbaiki

> Untuk tim yang memakai aplikasi sekarang. Semua butir di bawah terbukti saat dijalankan di data contoh.

## Gudang: stok yang sudah asli
- Terima satu barang dengan **satu alat saja**, komputer atau HP. Jangan dicampur; yang diketik bisa hilang.
- Pastikan semua orang selesai memindai **sebelum** ada yang menekan Selesai. Sesudahnya cocokkan jumlah roll di stok dengan hitungan fisik.
- Terima barang ber-PO lewat **Kedatangan baru**. Jangan memakai Barang Masuk Manual atau tombol Tambah stok untuk barang yang punya PO.
- Sebelum menyimpan kedatangan, pastikan **gudangnya sama dengan gudang di PO**; stok bisa lahir di gudang PO, bukan gudang yang Anda pilih.
- Opname pakai cara **per roll**. Jangan menyetujui selisih opname **per barang**: yang dikurangi bukan roll yang hilang.
- Hitung **per rak atau per bagian**, jangan satu gudang besar sekaligus: di atas 20.000 roll sisanya tidak ikut tanpa pemberitahuan, dan persetujuannya bisa gagal.
- Satu rak satu regu, dan jangan mengirim roll dari rak yang sedang dihitung sampai opnamenya disetujui.
- Jangan mengopname roll yang sudah dipesan atau sedang di perbaikan tanpa memberi tahu sales; pesanannya tidak ikut berubah.
- Jangan menekan **Selesai** di Stok terinci, tab Diproses, untuk kain yang masih di tempat celup atau perbaikan.
- Saat mengubah data roll, baca lagi angkanya sebelum menyimpan: 2510 yang seharusnya 25,10 langsung menjadi stok. Jangan mengubah panjang roll menjadi 0 lewat Ubah data roll. Laporkan ke Admin Gudang.
- HP gudang dan sopir dipakai **saat ada sinyal**. Tanpa sinyal, serah terima, foto, berangkat, cek muat, dan potong roll **tidak tersimpan** walau layarnya menulis akan dikirim nanti.
- Kalau terpaksa, catat di kertas lalu isi ulang sesudah tersambung.
- Batalkan pindah gudang **hanya** bila truknya belum jalan.

## Pembelian
- Buat PO lewat **formulir PO**, lalu periksa harga dan satuannya. Hindari Saran Beli dan Draf PO dari Tanya KN: yard bisa menjadi roll.
- Jangan mengganti satuan di formulir PO tanpa mengisi ulang harganya.
- Isi harga di Kontrak Pembelian sendiri; yang terisi otomatis adalah harga jual. Kontrak lama yang terlanjur memakai harga jual: saat menarik barang, ketik harga yang benar dan isi alasannya.
- Cetakan PO tidak memuat **gudang tujuan**; tulis sendiri di pesan ke pemasok.
- Jangan menerima barang untuk PO yang perubahan harganya **masih menunggu persetujuan**.
- Jangan mengganti pemasok di PO yang sebagian barangnya sudah datang; tutup sisanya, lalu buat PO baru.
- Sebelum membayar, cocokkan nilai tagihan dengan PO **terbaru**.
- Rekening bank pemasok yang baru diganti dikonfirmasi orang kedua ke pemasok lewat nomor yang sudah dikenal.

## Makloon dan grade
- Hasil makloon datang bertahap: **centang "Terima sebagian" di setiap truk kecuali yang terakhir**. Kalau lupa, sisanya tidak bisa dicatat dari mana pun.
- Roll **grade B** (dari makloon, atau dari pemasok untuk artikel berkode lama) bisa tercatat atau terkirim sebagai grade A. Pisahkan di rak dan cek label sebelum dikirim.
- Mitra makloon berhenti di tengah: jangan memindahkan sisa bahannya sendiri di aplikasi. Hubungi Admin dulu.
- Retur ke pemasok: jangan memotong nota debitnya di Kontrabon sebelum **pemasok setuju**, dan selesaikan sebelum bulannya ditutup.

## Penjualan
- Harga jual diganti lewat **Harga per PT**, bukan di kartu barang: harga PT selalu menang. Sesudah mengganti, cek harganya di POS.
- Jangan memakai **Koreksi Harga** untuk pesanan yang sudah terkirim atau berfaktur: totalnya berubah tanpa nota dan tanpa kabar ke sales.
- Jangan mengganti **isi per roll** atau aturan satuan barang selama PO barang itu masih berjalan.
- **Plafon kredit Rp0 berarti TANPA BATAS**, bukan "tidak boleh utang". Untuk toko yang tidak boleh utang, pilih cara bayar di muka di setiap pesanannya; jangan mengisi plafon 0.
- Pesanan yang menunggu persetujuan manajer gugur sesudah **3 hari** tanpa kabar. Ingatkan manajernya sendiri.
- Minta ubah pesanan yang sudah di gudang: **telepon gudangnya juga**. Gudang tidak ditahan dan tidak diberi tahu selama permintaannya menunggu.
- Bila pesanan batal atau dikurangi, kabari MD; permintaan belinya tetap jalan.
- Jangan menekan **Lepas reservasi**: pesanannya tidak bisa dijalankan lagi, hanya bisa dibatalkan.
- Batalkan sample yang sudah dibayar dari **rincian pesanan**, bukan dari layar Pesanan Sample.
- Kirim pesanan dari HP **saat ada sinyal**; pesanan yang tertunda memakai harga saat terkirim.

## Pesanan khusus dan desain
- Membatalkan pesanan penjualan **tidak** membatalkan pesanan khusus, permintaan beli, atau PO-nya. Beri tahu MD dan Pembelian langsung, lalu cek PO-nya sendiri.
- Bila **jumlah atau warnanya berubah**, cek PO dan surat ke pencelup; keduanya tetap memakai jumlah dan warna lama.
- Jangan mengunci harga sebelum kode barangnya sudah ada.
- Pesanan khusus satu barang tidak bisa dibatalkan dari menu mana pun; jangan membatalkan sample-nya di R&D sebagai jalan pintas.
- **Motif direvisi:** surat perintah ke pemasok masih bisa membawa gambar versi lama. Cek gambarnya sebelum dikirim, dan kirim gambar terbaru sendiri.
- Pemenang penawaran yang harganya **per kg**: ubah dulu ke harga per yard. Aplikasi menyimpannya sebagai per yard walau layarnya menulis per kg.
- Batalkan barang dan Realisasi pengadaan jangan ditekan bersamaan oleh dua orang; barang yang batal ikut terbeli.
- Ongkos borongan per lot diisi dari **komputer**, bukan HP; di HP tersimpan per yard.
- Toko yang **tidak dikenai PPN**: Pesanan Khusus tetap menagih PPN dan tidak bisa dibetulkan. Cek PPN-nya sebelum harga dikunci.
- Untuk toko yang wajib bayar di muka atau kreditnya tertahan: pastikan pesanannya benar-benar terbentuk sebelum bahannya dibeli.

## Pengiriman
- Kirim lewat **Rencana kirim → Susun perjalanan**. Satu pengiriman untuk satu toko.
- Sebelum menekan Berangkatkan di HP, cek jumlah roll di layar, lalu cocokkan dengan surat jalan yang terbit; roll yang baru diambil rekan bisa ikut tertulis.
- Pesanan yang dibagi ke beberapa truk: terbitkan surat jalan lewat komputer, satu truk satu kali, dan hitung rollnya. Satu tekan di HP menerbitkan surat jalan semua truk, termasuk truk besok.
- Jangan mengubah isi truk sesudah surat jalannya terbit.
- Bila toko hanya menerima sebagian, minta sopir menelepon Admin Gudang sebelum menekan Serahkan; aplikasi hanya mengenal "semua" atau "gagal".
- Sebelum menerbitkan surat jalan, pastikan semua **potongan sudah dicek labelnya** di HP. Kalau penerbitannya gagal, jangan diulang atau dibatalkan sendiri: sebagian roll bisa sudah keluar dari stok. Laporkan ke Admin.
- Faktur Komersial: cocokkan jumlah roll di dalamnya dengan surat jalan sebelum diberikan ke toko.
- Bila jumlah nyata **lebih sedikit** dari daftar (roll tidak ikut dimuat, tidak ikut pulang, atau tidak kembali dari perbaikan), jangan menekan Selesai atau Diterima. Aplikasi menganggap semuanya lengkap. Hubungi Admin Gudang dulu.
- Roll yang **gagal QC sesudah surat jalannya terbit** tidak tertahan oleh aplikasi. Turunkan dari truk dan beri tahu Admin Gudang; jangan mengandalkan tanda merahnya.
- **Alarm gerbang** dan tugas gudang yang macet tidak dikabarkan ke Admin Gudang; buka layarnya sendiri beberapa kali sehari.
- **Antar-PT dan pindah gudang** tidak mengirim kabar ke gudang. Kabari gudang asal dan tujuan lewat WhatsApp atau telepon.
- Kiriman yang dibagi **dua truk**: HP gudang bisa menyebut truk pertama untuk semua barang. Pakai isi truk di Rencana kirim sebagai patokan muat.
- Jangan menekan **Tandai Diterima** sebelum barang benar-benar diterima, dan jangan membatalkan surat jalan sesudahnya.
- Bila alamat, tanggal, atau cara kirim berubah sesudah barang disusun ke truk, ubah lewat **Kiriman**, bukan Ubah pesanan, lalu cek isi truknya.

## Retur pelanggan
- Sebelum mengajukan retur, pastikan rollnya memang **sudah sampai di toko**. Roll yang masih di gudang atau di truk juga bisa diretur, padahal barangnya tetap diantar.
- Barang retur yang **dikirim sendiri oleh toko** tidak muncul di layar gudang. Saat barangnya tiba, gudang memberi tahu sales, dan sales yang mencatatnya. Taruh terpisah dan tempel nomor returnya.
- Roll retur yang **sudah dipotong toko** mendapat nomor baru tanpa label. Cetak dan tempel labelnya sebelum ditaruh di rak; kalau tidak, opname menganggapnya hilang.
- Periksa barang salah kirim **sebelum** toko dibayar atau dipotong tagihannya; sesudah itu QC tidak bisa menolaknya.

## Stok yang berkurang
- **Turunkan ke BS** bisa dilakukan satu orang tanpa kabar. Admin Gudang mengecek daftar roll BS baru setiap minggu.
- **Contoh gratis**: ketik panjang potongnya dan cek sebelum menyimpan; sistem tidak menolak bila satu roll penuh yang dipotong.

## Keuangan dan SDM
- Sebelum membayar ekspedisi, cek apakah fakturnya sudah tercatat di Biaya Masuk **dan** Tagihan Biaya.
- Catat biaya lewat satu cara saja, dan jangan memakai Jurnal manual untuk kas dan bank. Sebelum mencatat dari mutasi bank, cek apakah uangnya sudah tercatat di menu lain.
- Bila ada laporan bayar dari sales, tekan **Terima** di laporan itu; jangan membuat kwitansi sendiri. Kelebihan bayar dikembalikan lewat **Selisih Bayar** saja.
- Tagihan dari PO yang punya **diskon** atau harga termasuk PPN: ketik ulang nilainya sesuai faktur pemasok. Diskonnya hilang saat PO menjadi tagihan, tetapi layarnya menulis "cocok bersih".
- Pemasok yang punya **nota debit** (barangnya sudah diretur): bayar lewat **Kontrabon** dan centang potongannya. Lewat bayar langsung, tagihannya dibayar penuh.
- Pemasok yang punya **uang muka**: di Kontrabon, centang uang mukanya sendiri; tidak ada peringatan bila lupa.
- Tagihan bulanan (listrik, sewa): cek apakah draf otomatisnya sudah ada sebelum mencatat fakturnya.
- Antar-PT: jangan melunasi sebelum barang dikirim, periksa jumlahnya sebelum membayar (tidak bisa dibatalkan), dan batalkan faktur dari transaksinya, bukan dari layar Faktur Pajak.
- Untuk antar-PT pilih **roll-nya satu per satu**, bukan menurut jumlah; roll yang sudah disisihkan untuk pelanggan bisa ikut terbawa.
- Di Rekonsiliasi, bila baris mutasi sudah **mengusulkan** kwitansi atau transaksi yang ada, pakai usulan itu. Jangan menekan "Catat sebagai kwitansi" atau "Titipkan"; uangnya tercatat dua kali.
- **Pindah Dana** dicatat satu orang, dari satu sisi saja. Jangan mencatat sisi masuknya lagi dari mutasi bank.
- Tunai yang diterima sales di HP: kirim saat ada sinyal, dan Finance tidak mencatatnya sendiri. **Setoran lewat ATM** dicatat sebagai setoran saja, bukan kwitansi baru.
- Jangan **menghapus sisa tagihan** sebelum barangnya dikirim.
- Baca lagi **tahun** di kotak tanggal; tanggal tahun depan masih diterima.
- Target sales: isi target **bulanan** saja, baca capaian dari layar Capaian.

## Pengaturan
- Jangan memilih "Langsung tersedia" untuk *Status lot saat baru diterima*: penerimaan lewat QC akan gagal.

## Gaji dan absensi (penting untuk gaji Desember dan pergantian tahun)
- **Jangan beralih ke Lembar Insentif** sebelum komisi Desember selesai dihitung dan dibayar; komisinya bisa hilang.
- Setujui **semua** lembur, reimbursement, dan komisi **sebelum** gaji diposting. Yang disetujui sesudahnya tidak terbayar walau layarnya berkata masuk perhitungan.
- Hitung gaji Desember **sebelum** menandai karyawan keluar di bulan Januari. Yang keluar bulan lalu: periksa tanggalnya, karena sistem memakai tanggal hari ini.
- Kenaikan gaji atau pindah PT "mulai bulan depan": simpan **sesudah** gaji bulan ini diposting. Untuk karyawan tanpa riwayat gaji, perubahannya langsung berlaku hari ini.
- Setor BPJS lewat menunya, jangan lewat kas keluar biasa.
- Karyawan baru yang tanggal masuknya **mundur**: rapelnya tidak dihitung. Tambahkan sendiri di Masukan Bulanan.
- Rekening gaji yang baru diganti dicocokkan langsung dengan karyawannya sebelum gaji dibayar.
- Periksa lembur dua kali sebelum menyetujui; tidak bisa dibatalkan.
- Satu orang satu cara absen, HP atau sidik jari. Dipakai dua-duanya di pagi yang sama, sistem membacanya sebagai masuk dan pulang.

## Tutup bulan Desember dan akhir tahun
- **Susutkan semua aset sebelum** bulannya ditutup; sesudah itu tidak bisa lagi.
- Selisih opname 31 Desember disetujui **paling lambat 31 Desember**; kalau disetujui Januari, bebannya masuk Januari.
- Kas Desember yang salah dibetulkan **sebelum** ganti bulan. Kalau dianulir di Januari, saldo Desembernya berbeda dari neraca.
- Daftar periksa tutup bulan tidak menyebut hal berikut, jadi cek sendiri: roll yang masih di truk, roll yang menunggu QC, titipan bank yang belum jelas, surat jalan yang belum difakturkan, dan selisih kas.
- Penjualan antar-PT: selesaikan kirim dan terimanya di bulan yang sama.

## Alat gerbang, label, dan tag
- Gerbang **masuk** harus sudah terhubung ke gudangnya di Data gudang. Kalau belum, lampunya hijau tetapi rollnya **tidak masuk stok**. Cocokkan jumlah roll di stok sesudah truk pertama.
- Sesudah memotong roll, cek panjang di label dengan yang di layar. Label yang sudah antre di printer mencetak panjang lama.

## Untuk yang menyetujui (Manajer, Finance, Admin)
- Jangan menyetujui dari **lonceng**. Buka dokumennya, muat ulang layarnya, baca jumlah dan harganya, baru tekan Setujui. Isinya bisa sudah diubah sejak kabarnya dikirim.
- Tagihan pemasok disetujui dari layar **Tagihan Pemasok**; hanya di sana ada peringatan bila harganya di atas PO.
- Harga khusus: bandingkan dengan harga pokok sebelum menyetujui; batasnya tidak dihitung ulang bila angkanya diubah.
- Cara bayar "Tunai saja" di kartu pelanggan **tidak dipakai** saat pesanan dibuat. Pilih cara bayarnya di pesanan.
- "Kirim lewat WhatsApp" tidak mengirim berkasnya. Unduh PDF-nya, lalu kirim sendiri.
- Karyawan pindah gudang atau berhenti: selesaikan dulu tugas, opname, dan pindah gudang atas namanya. Sesudah pindah, orang lain tidak bisa melanjutkannya.
- Toko pindah sales: sales baru tidak bisa membuka pesanan yang sedang berjalan. Selesaikan dulu atau minta Admin Sales yang memegang.

## Angka: layar mana yang dipakai bila berbeda
- **Hutang jatuh tempo**: pakai layar Hutang, bukan Meja Keuangan; di Meja Keuangan ikut terhitung PO yang belum ditagih atau belum datang.
- **PPN keluaran dan nilai pembelian**: pakai layar Pajak dan Pembelian, jangan dari jawaban Tanya KN.
- **Total hutang dan piutang**: jangan dari Tanya KN. Jawabannya bisa hanya menjumlah 30 baris pertama, dan tagihan yang masih lama jatuh temponya tidak disebut.
- **Tanya KN dengan tanggal**: cek lagi di layarnya. Sebagian pertanyaan mengabaikan tanggal yang Anda sebut.
- **Pesanan tunai yang sudah terkirim tetapi belum dibayar** tidak muncul di Umur Piutang dan Penagihan; periksa dari kartu pelanggannya.
- **Stok yang dipesan**: pakai layar Status Stok, bukan berkas unduhan Saldo Stok.
