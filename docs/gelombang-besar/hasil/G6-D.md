# G6-D — Kunjungan dan prospek yang berguna

Dasar `a9cec1f7`, cabang `kerja/G6-D`. Layar: Penjualan › Pelanggan › Kunjungan Sales dan CRM › Prospek; HP: Lainnya › Kunjungan
Sales dan Prospek. Komputer dan HP memakai komponen yang sama (`features/kunjungan`, `features/crm/Prospek*`).

## Yang berubah untuk pengguna
1. **Rencana mingguan**: pilih hari, toko atau prospek, tujuan, catatan, dan urutannya. Usulan toko menulis alasannya: tagihan lewat
   tempo, janji yang jatuh, tagihan segera jatuh tempo, belanja turun, lama tidak dikunjungi. Beranda HP menampilkan sisa kunjungan hari ini.
2. **Masuk dan keluar**: mulai dari rencana atau langsung. Jarak ke toko dihitung; lewat batas hanya diberi tanda. Toko yang belum
   punya lokasi ditawari kirim foto dan lokasinya. Foto bisa ditambahkan selama hari itu.
3. **Hasil dan tindak lanjut**: dokumen toko hari itu (pesanan, sample, pesanan khusus, laporan bayar, kwitansi) ditautkan. Tindak lanjut
   punya tanggal dan isi, daftar sendiri (terlambat, hari ini, akan datang), bisa diselesaikan atau diundur, dan diingatkan pukul 07.10.
4. **Tim**: penyelia melihat rencana, selesai/target, yang berbuah pesanan, tindak lanjut terlambat, dan prospek diam per sales.
5. **Prospek**: daftar per tahap, prospek diam ditandai, rincian berisi riwayat tahap, kunjungan, tindak lanjut, dan catatan. Pindah ke
   Kalah menanyakan alasan. Menjadi pelanggan membawa semua catatan, kunjungan, rencana, dan tindak lanjutnya.
6. **Pengaturan** (enam kunci): target per minggu (0 = belum diatur), batas jarak (300 m), lama tidak dikunjungi (30 hari), belanja turun
   (30% dalam 60 hari), prospek diam (14 hari).

## Aturan yang ditegakkan
* Sales hanya miliknya; penyelia menurut cakupan datanya. Daftar, rincian, dan unduhan memakai penyaring yang sama.
* Jarak = titik HP ke lokasi foto toko yang tersimpan, dikurangi ketelitian HP. Tanpa salah satunya: jarak kosong, tidak ditebak.
* Tindak lanjut disimpan di satu tempat (`crm_interactions`), termasuk yang lama. Rencana di koleksi baru `visit_plans`.

## Bukti uji
* Backend: empat berkas baru `test_GB_G6-D_*` ditulis lebih dulu (27 gagal), lalu lulus bersama uji G1-C dan izin pengaturan (53 uji pada pohon
  akhir). Uji terkait (login-saja, sifat peran, gerbang, registri pengaturan, impor prospek, unduhan, kartu sales) lulus. Dua hitungan
  lama ditambah karena jumlahnya memang berubah: enam kunci pengaturan dan dua alamat login-saja.
* Layar (jest): 15 uji baru lulus, delapan berkas terkait lulus (79 uji), tiga berkas aplikasi HP lulus. Uji layar ditulis
  bersamaan dengan komponennya, bukan sebelum.
* MongoDB asli dan peramban (1366 dan 390 px): usulan, simpan rencana, selesai dengan tindak lanjut, masuk 1,3 km dari toko (tanda jauh),
  foto, prospek diam, rincian prospek, dan unduh Excel berjalan tanpa galat.
* Cacat yang ditemukan di peramban lalu diperbaiki: dialog bergeser 12 px, isian kebesaran di komputer, dan tagihan yang jatuh tempo
  29 hari lagi ikut diusulkan. Perbaikan letak dialog sesudah bangun terakhir dibuktikan dengan uji layar, belum dilihat di peramban.
* Penjaga: tidak ada pelanggaran baru dibanding dasar. Tujuh yang merah juga merah di dasar dengan jumlah yang sama:
  `auth_coverage`, `entity_label`, `line_scope`, `numeric_bounds`, `qty_dual`, `to_list_bound`, `ui_standard`. `gate.sh` dan uji penuh tidak dijalankan (bagian penggabung).

## Dampak ke fitur lain
* `entity_scope.py` bertambah satu nama koleksi (`visit_plans`); `customer_service.py` dan form pelanggan tidak diubah.
* Pusat Export: dataset baru `visit_plans`, `sales_visits`, `crm_leads`; `hr_visits` bertambah kolom.
* `hr/MyVisitsPanel.jsx` dan `hr/MyVisitsHistory.jsx` dihapus; alamat API lamanya (`/hr/visits/mine`, `/summary`) tetap ada.
* `styles/standard.css`: kelas `kn-row-button` untuk baris daftar yang seluruhnya bisa ditekan.

## Keputusan yang diambil
* Layar mewajibkan alasan gagal dan tanggal untuk hasil "Perlu ditindaklanjuti". Server tetap menerima kosong, karena antrean HP versi
  lama masih bisa mengirimnya.
* Prospek diam = tidak berubah melewati batas dan tidak punya tindak lanjut yang menunggu.
* Usulan "segera jatuh tempo" hanya sampai 7 hari lagi atau akhir minggu yang direncanakan.
* Target satu angka per PT untuk tiap sales. Tidak memengaruhi komisi atau KPI.
* Pindah pemilik prospek memindahkan tindak lanjutnya dan membatalkan rencana kunjungan pemilik lama.

## Belum dikerjakan
* Target berbeda per sales dan rute di peta.
* Admin Sales belum punya menu Kunjungan Sales (dulu dicabut karena layar lamanya menuntut izin SDM); sekarang bisa dibuka kembali.
