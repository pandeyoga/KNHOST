# Kartu pekerjaan: jumlah di tugas terima mengikuti rollnya sesudah roll dibatalkan

> Paket BATAL-ROLL (29 Des 2026). Membetulkan pintu yang sudah ada. Tidak ada tombol, alamat, atau layar baru.

## 1. Pekerjaannya
id: `barang_datang.hitung`
Kejadian usahanya: petugas membatalkan satu roll yang salah dicatat, lalu servernya mati di tengah.

| Dulu | Sekarang |
|---|---|
| Rollnya terhapus, tetapi jumlah di tugas terimanya tidak berkurang (116, seharusnya 58), dan tetap begitu | Jumlahnya dihitung ulang dari roll yang ada, sesudah tiap batal |
| Di Terima per PO roll berikutnya ditolak sebagai kelebihan pesanan | Sebelum menolak, jumlahnya dihitung ulang dulu |
| Di Terima per PO penerimaan yang kurang bisa diselesaikan seolah lengkap | Ditolak, dan kalimatnya menyebut baru berapa yang diterima |
| Membatalkan roll itu sekali lagi dijawab "tidak ditemukan" | Diterima, dan jumlahnya ikut benar |

## 2. Sudah ada?
Perintah yang dijalankan: `python scripts/guardrails/verify_pintu_pekerjaan.py --cari roll`, dan pencarian penulis `received_qty` tugas terima.
Yang ditemukan dan mengapa bukan pekerjaan yang sama: `refresh_counted` menghitung ulang ringkasan kedatangan, bukan tugasnya. Untuk tugasnya belum ada; yang ada tambah dan kurang di tiga tempat. Cara titipan selisih ukuran
(`ukur_tertunda`) dari BM-1 dibuang, karena menghitung ulang menggantikannya.

## 3. Pintu resminya
Fungsi di server: `services/receiving_roll_service.py:hitung_ulang_tugas`. Layar yang mengisi formulirnya: tidak ada; tombol batalkan yang sudah ada.
Jumlahnya = roll yang sudah masuk ke tugasnya, ditambah yang diterima sebagai jumlah saja (pindai lama, tanpa roll).

## 4. Siapa lagi yang memanggil
Tombol batalkan di Kedatangan dan Terima per PO, Satukan, tolak baris saat mencocokkan, batal PO, PO ditutup kurang, dan ukur ulang: semuanya lewat fungsi yang sama. Juga Selesai hitung,
penyelesaian Terima per PO, dan penolakan kelebihan pesanan.
Mencatat roll baru tetap menambah: roll dan jumlahnya masuk ke tugas dalam satu tulisan, jadi tidak bisa terpisah.

## 5. Yang ikut berubah
Jumlah diterima, jumlah roll, dan status tugas terima. Stok, PO, dan jurnal tidak: sejak dulu dihitung dari rollnya.
Tugas yang jumlahnya masih dalam kelonggaran penerimaan (bawaan 2%) tetap "siap diperiksa", sama dengan saat mencatat. Dulu satu pembatalan selalu mengembalikannya ke "sedang diterima".

Nilai: roll yang sedang diterima belum dihitung sebagai persediaan. Harga per satuannya bisa sudah terisi saat server menyala; harga itu tidak ikut berubah saat diukur, dan diganti harga PO saat
penerimaannya diposting (`test_harga_yang_terisi_selama_diterima`: stok dan jurnalnya sama).

## 6. Cara membatalkannya
Tidak ada yang perlu dibatalkan; angkanya selalu bisa dihitung ulang.

## 7. Cara lama yang ditutup di perubahan yang sama
Pengurangan jumlah di `undo_receiving_roll` dan penambahan selisih ukuran di `terapkan_ukur`.

## 8. Angka yang terpengaruh
`wms_tasks.received_qty`, `qty_rolls_scanned`.

## 9. Jalur tidak lancar
Server mati di tiap titik, MongoDB asli: `scripts/uji_mati/terima.py batal` (Kedatangan, Terima per PO, batal PO; ditekan lagi dan tidak ditekan lagi) dan `terima.py satukan`.
Dua orang bersamaan (membatalkan dan membatalkan, membatalkan dan mencatat): di skrip yang sama. Hitungan yang kalah cepat diulang.
Data lama: tugas yang jumlahnya terlanjur salah menjadi benar begitu ada roll dibatalkan, diukur, atau penerimaannya diselesaikan. Yang sudah selesai tidak diubah. Tugas yang tidak pernah punya roll
tidak disentuh.

## 10. Yang belum pasti
Keputusan yang diambil dan bisa diubah: sesudah satu roll dibatalkan, tugasnya kembali "sedang diterima" hanya bila jumlahnya di luar kelonggaran penerimaan.
