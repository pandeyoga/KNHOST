# Kartu pekerjaan: satu susunan untuk Meja Admin Sales, Meja MD, Meja Gudang, dan Meja Sample

> Dasar: T-08 (`docs/gelombang-besar/CATATAN_TAMPILAN_28DES.md`), pola 10 (`POLA_TAMPILAN_KOSONG.md`), jawaban pemilik U12 dan U13. Pemeriksa: INV-MEJA-01.

## 1. Pekerjaannya
id: `meja.periksa` (tampilan), memanggil pintu yang sudah ada: `pesanan.lepas`, pemenuhan, permintaan internal, pengingat, sample, transfer, persetujuan.
Kejadian usahanya: orang membuka mejanya, melihat pekerjaan yang paling menahan barang dan uang, lalu menyelesaikannya satu per satu di layar yang sama.

## 2. Sudah ada?
Perintah yang dijalankan: `python scripts/guardrails/verify_pintu_pekerjaan.py --cari "meja"` dan `--cari "periksa lepas pesanan"`.
Yang ditemukan dan mengapa bukan pekerjaan yang sama: mejanya sudah ada (jalan pintas ke Pusat Persetujuan dan Kotak Kerja). Yang diganti susunannya, bukan pintunya.

## 3. Pintu resminya
Fungsi di server: tidak ada yang baru. Antrean `work_desk_service.sales_admin_desk|md_desk|warehouse_admin_desk`, `sample_orders.sample_desk`; kelompok dan urutan `services/kelompok_antrean.py:susun`.
Layar yang mengisi formulirnya: dialog yang sama dengan layar lain (Periksa & lepas, Rencana pemenuhan, Lepas, Permintaan internal, Tetapkan sales, dan lainnya) digambar di panel kanan lewat `FormModal`.
Satu keputusan satu transaksi: pemenuhan (`fulfillment_plan_service.decide_plan`, `fulfillment_decision_service.decide`) dikerjakan satu per satu per pesanan (`kunci_pesanan`), berkunci `Idempotency-Key`, dan menolak angka kekurangan yang sudah berubah sejak layarnya dibuka (`simpan_usang`).

## 4. Siapa lagi yang memanggil
HP Sales (Meja Admin Sales), HP MD, HP gudang (di bawah "Menunggu keputusan Anda"), dan HP Admin Sample memakai layar yang sama dengan tiga langkah. Kotak Kerja dan Beranda membaca antrean yang sama. Pusat Persetujuan, Beranda, dan pengingat lonceng memakai saringan "perlu diperiksa" yang sama (`so_release_service.PERLU_DIPERIKSA`). Tanya KN dan impor: tidak ada.
Pemilih lokasi (T-41): satu gudang atau lokasi dipilih = Meja Gudang, dan jumlahnya di Kotak Kerja, hanya memuat pekerjaan di sana untuk semua PT penugasannya (`lingkup_gudang.cakupan_meja_gudang`). Dokumen yang gudangnya belum diketahui tampil di "Semua gudang".

## 5. Yang ikut berubah
Dokumen, stok, uang, jurnal: tidak ada. Angka "Pesanan perlu diperiksa" di Pusat Persetujuan, Beranda, dan pengingat ikut angka meja. Cetakan: tidak ada. Pengaturan baru: dua daftar kelompok antrean.

## 6. Cara membatalkannya
Lewat: tidak perlu; susunan layar tidak menulis data. Setiap pekerjaan tetap dibatalkan lewat pintunya sendiri.
Yang dikembalikan: tidak ada.

## 7. Cara lama yang ditutup di perubahan yang sama
Alamat: tidak ada. Layar: kartu antrean berjajar di keempat meja, jendela rincian baris meja, dan dua layar HP yang disalin (Meja Admin Sales dan Meja MD) diganti layar yang sama. Kartu antrean tetap dipakai Meja Keuangan, Meja Cutting, dan tab Pantau.

## 8. Angka yang terpengaruh
Jumlah pesanan yang perlu diperiksa: meja = Pusat Persetujuan = Beranda = pengingat (`tests_mem/test_MEJA_PERAN_susunan.py`). Jumlah di tab, di kelompok, dan di Kotak Kerja dibaca dari antrean yang sama.

## 9. Jalur tidak lancar
Sesudah berhasil: formnya dilepas sampai antrean terbarunya tiba, jadi tidak bisa ditekan dua kali. Meja pindah ke pekerjaan berikutnya satu kali, hanya karena tombol yang baru ditekan orang itu. Sesudah pindah sendiri tombol kerjanya diam sampai 1 detik tanpa ketukan (`PanelPekerjaan`), jadi tetikus yang terus ditekan tidak mengerjakan pekerjaan kedua.
Server tidak menjawab: sesudah 30 detik (`utils/batasTunggu.js`) panel menulis bahwa jawabannya belum datang dan apa yang harus diperiksa, lalu semua jalan keluar dilepas. Jawaban yang telat tetap diterima.
Dibatalkan atau ditolak: barisnya hilang dari antrean saat dimuat ulang. Baru sebagian (pemenuhan sebagian, persetujuan bertingkat): barisnya tetap; bila itu satu-satunya, dibuka lagi dengan data baru dan isian kosong.
Isian yang belum disimpan: berpindah antrean, tab, layar penuh, menu, PT, lokasi, atau kembali bertanya "Buang isian?" (`utils/penjagaIsian.js`). Di HP, Kembali saat pertanyaannya tampil menutup pertanyaannya.
Diubah belakangan: simpannya diperiksa ulang server. Dua orang bersamaan: yang kedua ditolak server, dan penolakannya tetap terbaca walau formnya berganti. Baris yang hilang tanpa dikerjakan di sini ditulis "Pekerjaan ini sudah tidak ada di antrean"; nama orang lain hanya disebut bila server menyebutnya.
Mati di tengah: tidak ada tulisan baru di sini; tiap pintu melanjutkan sendiri. Data lama: pesanan yang sudah diperiksa sebelum tombolnya disatukan tetap tampil sampai dilepas. Bulan sudah ditutup: tidak berpengaruh.

## 10. Yang belum pasti
Tebakan yang bisa diubah pemilik di Pengaturan › Persetujuan › Meja kerja (kelompok) atau diminta diubah:
* MD, menahan barang: permintaan pembelian, pilih jalur pesanan khusus, bahan makloon belum dipesan, makloon lewat tenggat, inspeksi tanpa acuan. Menahan uang: menunggu faktur mitra. Lainnya: desain, sample, makloon berjalan, PO bahan berjalan.
* Gudang, menahan barang: barang keluar, surat jalan belum diangkut, QC pesanan, SPK belum ditugaskan, PO menunggu diterima, opname dan pindah gudang. Menahan uang: kiriman belum ditutup (tagihan menunggu bukti terima), retur yang menunggu diterima atau diperiksa (uang pelanggan menunggu). Lainnya: retur ditolak yang harus dikembalikan.
* Sample, menahan barang: teruskan ke gudang. Menahan uang: setujui pembayaran.
* "Paling lama menunggu di atas" berlaku untuk pekerjaan di dalam antrean dan untuk antrean di dalam kelompoknya. Di gambar contoh, "Periksa & lepas" ada di paling atas kelompoknya; menurut kalimat U13 yang lebih dulu adalah yang tertua.
* Enter pertama menuju tombol kerja, Enter kedua menekannya, supaya pesanan tidak lepas karena satu tekan yang tidak sengaja.
* Pesanan yang menunggu keputusan manajer sekaligus belum diperiksa Admin Sales dihitung di kedua antrean: dua orang, dua pekerjaan.
