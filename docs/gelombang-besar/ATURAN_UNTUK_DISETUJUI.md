# Aturan yang dipilih pelaksana, untuk disetujui pemilik sebelum rilis

Semua aturan di bawah sudah terpasang di versi baru. Tulis nomornya bila ada yang mau diubah; yang tidak disebut dianggap setuju.
Kolom terakhir menyebut layar dan nama pengaturannya; sudah dicocokkan dengan aplikasi versi rilis, 25 Des 2026. "Kode" berarti perlu saya ubah.
Catatan lengkap: `LOG.md` dan `KEPUTUSAN.md`.

## Uang

| No | Aturan | Akibatnya | Ubah lewat |
|---|---|---|---|
| 1 | Uang retur diproses sesudah retur disetujui, **sebelum** barang diperiksa QC | Pelanggan lebih cepat menerima uang; kalau QC menemukan masalah, uangnya sudah keluar | Aturan Penjualan › Retur baru memakai pemeriksaan dua tahap |
| 2 | Koreksi pesanan yang mengubah nilai selalu menunggu persetujuan | Sales tidak bisa menurunkan nilai sendiri | Aturan Penjualan › Perubahan nilai pesanan wajib disetujui |
| 3 | Nilai pesanan turun sesudah dibayar: kelebihannya otomatis menjadi titipan pelanggan | Uang tidak langsung dikembalikan; Finance dikabari | Kode |
| 4 | Harga barang pengganti retur memakai yang terendah antara nilai retur dan harga yang berlaku | Pelanggan tidak dirugikan kenaikan harga | Kode |
| 5 | Pesanan berharga Rp 0 ditolak, kecuali sample dan barang pengganti retur | Salah ketik harga nol tertahan | Aturan Penjualan › Boleh menjual dengan harga nol |
| 6 | Order makloon di atas Rp 50 juta menunggu persetujuan, dan kirim serta terimanya ditahan selama menunggu | Barang tidak jalan sebelum disetujui | Aturan Persetujuan › Permintaan Pembelian (PR) |
| 7 | Membeli melebihi kebutuhan pesanan cukup dengan alasan tertulis | Tidak perlu izin tambahan | Kode |
| 8 | Tagihan pemasok yang belum dibukukan tidak bisa dibayar | Bayar di depan dicatat sebagai Uang Muka Pemasok | Kode |
| 9 | Bulan ditutup berurutan, termasuk tutup tahunan | Bulan Maret tidak bisa ditutup sebelum Februari | Aturan Keuangan & Pajak › Tutup buku harus berurutan |
| 10 | Kas yang sudah cocok dengan mutasi bank tidak bisa dibatalkan | Pencocokannya dibuka dulu | Kode |
| 11 | Ongkir belum ditagihkan ke pelanggan | Menunggu jawaban PPN ongkir dari konsultan pajak | Aturan Penjualan › Tagih ongkir ke pelanggan |
| 27 | Pembayaran ke pemasok tidak bisa dibatalkan bila kelebihannya sudah dipakai sebagai uang muka | Pemakaiannya dibatalkan dulu; layar menyebut dokumennya | Kode |
| 28 | Retur sebelum barangnya ditagih pemasok tidak bisa dipakai sebagai potongan kontrabon | Jumlahnya sudah dikurangkan dari tagihan, jadi potongannya akan dobel | Kode |
| 30 | Pembalikan retur ditolak bila saldo pelanggan dari retur itu sudah dipakai | Pemakaiannya dibatalkan dulu, supaya saldo pelanggan tidak minus | Kode |
| 31 | Diskon sebagai ganti retur paling banyak senilai barang yang diretur, sebelum PPN | Diskon yang lebih besar ditolak | Kode |

## Stok dan pengiriman

| No | Aturan | Akibatnya | Ubah lewat |
|---|---|---|---|
| 12 | Stok yang bebas selalu masuk ke pesanan Pending tertua | Memberi ke pesanan lain harus menyebut pesanan tujuannya, dan sales yang terlewati dikabari | Kode |
| 13 | Roll otomatis diambil dari kota kirim dulu, lalu lot tertua | Toko wajib satu lot boleh mendapat lot utuh dari kota lain bila kotanya tidak cukup | Aturan Gudang & Mutu › Urutan kota pengambilan stok dan Urutan pengambilan lot; sisanya kode |
| 14 | Roll yang sudah dijanjikan ke pesanan tidak bisa dipakai untuk makloon, produksi, atau perbaikan | Menahan roll cacat dan retur ke pemasok tetap boleh; sales dikabari | Kode |
| 15 | Barang pesanan khusus baru "Siap" sesudah lulus QC | Tidak bisa dikirim langsung saat datang | Kode |
| 16 | Izin berangkat tanpa cek muat berlaku untuk satu kiriman | Kiriman kedua pesanan yang sama diperiksa lagi | Kode |
| 17 | Satu truk atau sopir hanya di satu kiriman yang berjalan; tanggal kosong dianggap bentrok | Berangkat lagi menunggu truknya pulang | Kode |
| 18 | Opname berisi barang beberapa PT hanya bisa ditutup orang yang berwenang di semua PT itu | Biasanya Kepala Gudang atau Admin | Peran & Hak Akses |
| 19 | Barang datang kurang atau tidak sesuai diputus pemegang izin setuju gudang; bawaannya "terima yang datang saja" | Bisa diputus dari HP | Peran & Hak Akses |
| 20 | Petugas QC boleh mengambil sendiri tugas periksa yang belum ditunjuk | Tidak menunggu dibagi | Aturan Gudang & Mutu › Petugas boleh mengambil SPK sendiri |
| 29 | Roll yang returnya ke pemasok sudah disetujui langsung ditahan | Tidak bisa dipesan, diretur lagi, atau dipotong; lepasnya dengan membatalkan retur itu | Kode |

## Yang tampil di layar

| No | Aturan | Akibatnya | Ubah lewat |
|---|---|---|---|
| 21 | Orang gudang melihat barang semua PT di gudangnya, tanpa harga | Satu opname untuk satu gudang | Kode |
| 22 | Dasbor penjualan memakai nilai tanpa PPN, tanpa pesanan batal dan sample | **Angkanya berbeda dari versi lama** | Kode |
| 23 | Finance dan Admin Sales ikut melihat dasbor penjualan; Admin Sales ikut melihat Kunjungan Sales | Gudang dan MD tidak | Peran & Hak Akses |
| 24 | E-katalog hanya menawarkan mutu A | Barang BS dan barang eksklusif toko lain tidak ikut | Kode |
| 25 | Ketikan "1.400" dibaca seribu empat ratus | Hasil bacanya tampil di bawah isian, dengan tombol "Maksudnya 1,4" | Kode |
| 26 | Dua orang mengubah harga, rekening, atau termin yang sama: simpanan kedua ditolak | Yang kedua melihat angka terbaru dulu | Kode |

## Menunggu jawaban pemilik, sementara memakai bawaan

| Hal | Bawaan sekarang |
|---|---|
| Batas klaim yang tercetak di surat jalan 7 hari, aturan retur di sistem 21 hari | Dua-duanya dibiarkan |
| Titik pesan setiap barang baru | 300, jumlah pesan 500 |
| Alasan saat melepas barang Keep | Tidak wajib |
| Pesanan khusus dan kiriman milik sales lain di PT yang sama | Terlihat |
| PPN atas ongkir, faktur pajak sesudah harga dikoreksi | Menunggu konsultan pajak |
| Ongkir pelanggan bila returnya ditolak sesudah barang dikirim | Dibiarkan terbuka, tidak ditagih otomatis |
| Uang bulan yang sudah ditutup lalu dibatalkan | Pembaliknya bertanggal hari ini; laporan bulan lama tidak berubah, tetapi daftar kas bulan lama ikut berubah |
