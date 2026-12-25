# G2-D — Akses, uang dan stok, pagar, dan layar sisa

Status: **SELESAI, putaran 2** (perbaikan tinjauan). Cabang `kerja/G2-D`, satu commit per pokok; putaran 1 tergabung di `ca92145a`.

## Yang berubah bagi pengguna — putaran 2
1. **Menyimpan formulir tidak merusak isian yang tertutup.** Isian yang disamarkan bagi penyimpannya kembali ke nilai tersimpan bila dikirim kosong,
   0, atau tidak dikirim; mengetik nilai baru di atasnya ditolak dengan kalimat yang jelas. Satu pintu untuk semua formulir:
   `services/isian_tersembunyi.py`, dipanggil `redaksi_respons` sebelum rute berjalan. Penawaran RFQ yang harganya tertutup tidak punya tombol "Ubah".
2. **Harga saran permintaan pembelian** diisi server dari daftar harga pemasok bila pembuatnya tidak melihat harga. Tingkat persetujuannya sama siapa
   pun pembuatnya (2.000 x 33.333 → manajer).
3. **Asisten, cetakan, daftar Pusat Dokumen, layar pemenuhan pesanan, pencarian mutasi, tujuan kirim surat, kontrabon, selisih PO, SPK produksi, dan resep**
   mengikuti izin yang sama dengan layarnya. Hasil asisten yang dibuka lagi atau diunduh juga. Pemilik retur tetap bisa mengirim SPK inspeksi returnya.
4. **Layar tidak menghitung dari angka tertutup.** Jurnal antar-PT tanpa lencana seimbang bila nilainya tersamar; kartu, jumlah, dan rentang harga menulis
   "Rp ••••" atau "—", bukan "Rp 0".
5. **Batas hari WIB** juga di harga pemasok, tagihan lewat tempo pemasok dan makloon, umur PO, saldo dan pengingat antar-PT, nomor lot, daftar harga jual,
   horizon stok, umur kwitansi, dan tahun anggaran. Hari jatuh tempo belum lewat; besoknya lewat 1 hari.
6. **Termin nonaktif** tetap memberi jangka waktu pada kontrabon dan pengingat hutang lama. Kontrak pemasok baru, atau kontrak yang terminnya diganti, menolaknya.
7. **SPK produksi** hanya dibuat, dirilis, dan diselesaikan di gudang yang masih dipakai; stok gudang nonaktif terhitung 0.
8. **Nilai PO** di pemberitahuan dan di Persetujuan HP = yang dibayar, termasuk PPN bila ada.
9. **Menghapus halaman surat jalan** tidak menghapus foto yang dipakai sample uji baca.

## Putaran 1 (ringkas)
Uang antar-PT mengikuti izin keuangan antar-PT; nama pemasok disamarkan dari satu tempat (`services/nama_pemasok.py`); Tersedia dari pintu stok bersama; nomor pemasok
melewati kode terpakai; kode daftar induk terpakai tidak bisa diganti; termin nonaktif ditolak di pesanan, PO, dan kontrak payung baru; batas retur sampai
akhir hari; riwayat mencatat tiap tingkat persetujuan; foto acuan, foto penerimaan, dan salinan awan. Putusan permintaan pembelian bersamaan, saran beli
ulang, dan celup ulang sudah benar sebelumnya (dibuktikan di MongoDB asli).

## Pagar
* `verify_hari_wib`: 26 kasus uji diri. Kini mengikuti pembantu impor, variabel, f-string, `.replace(day=…)`, dan tanggal polos lawan jam UTC;
  berkas bergalat sintaks = pelanggaran. 36 temuan di kode dasar putaran 2, 0 sekarang; tiga pengecualian beralasan (`STEMPEL`).
* `verify_nama_modul`: 15 kasus; impor bertitik, modul yang tidak ada, dan galat sintaks ikut dinilai.
* `verify_auth_coverage`: dinilai per jalan kode. Pemeriksaan di cabang mati, di satu cabang saja, atau sesudah `return` tidak dihitung. Satu temuan dibetulkan.
* `test_GB_G2-D_simpan`: rute yang menimpa isian tersamar tanpa terdaftar di pintu tulis-balik = merah.

## Bukti uji
@@BUKTI@@

## Keputusan
* Biaya olah (overhead) SPK produksi ikut tertutup bagi peran gudang; jumlah barangnya tetap tampil. Putaran 1 masih menampilkannya.
* Koreksi pesanan penjualan memakai penolakan harganya sendiri, karena kalimatnya menyebut izin yang kurang.
* Yang tidak melihat harga masih boleh mengisi isian yang kosong (mis. penawaran pertama); yang sudah terisi hanya diganti oleh yang melihatnya.
* Penawaran RFQ menyimpan `quoted_by_id`; RFQ lama tanpa isian itu tertutup bagi peran gudang.
* Sumber harga baru `harga_daftar` di baris permintaan pembelian menandai harga dari daftar harga pemasok. Data lama tidak diubah.
* Nomor lot memakai jam WIB. Deret yang sudah terbit tidak berubah; hanya lot pukul 00.00–07.00 tanggal 1 yang kini bernomor bulan yang benar.
* Pilihan vendor kampanye tetap menampilkan nama vendor kepada pengurus kampanye (keputusan G4-C).

## Untuk integrator
* `CODEBASE_MAP.md`: layanan baru `isian_tersembunyi.py`. `memory/INVARIANTS.md`: jumlah kasus uji diri INV-HARI-WIB-01 = 26, INV-NAMA-MODUL-01 = 15.
* `redaksi_respons.py` digabung dengan G6-A: penyaji sample kini satu langkah di `samaran()`/`terapkan()`, jadi ikut dipakai pintu tulis-balik.
* Daftar dokumen yang cetakannya tanpa harga tetapi memuat nilai pesanannya terdaftar di `nominal_registry.CETAK_DAFTAR`.
* Rute PUT/PATCH baru yang memuat harga, tarif, atau pemasok didaftarkan di `isian_tersembunyi.DAFTAR`.
