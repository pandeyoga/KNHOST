# G7-T — Tahan mati di tengah transaksi
Status: **SELESAI DENGAN CATATAN**. Dasar `e87c7ec2`, cabang `kerja/G7-T`, sudah memuat cabang utama `6905862f`. Jalur uang dan stok; menunggu tinjauan.
## Yang berubah bagi pengguna
1. **Server mati di tengah simpan tidak lagi meninggalkan uang/stok separuh** di alur pada tabel di bawah. Niat ditulis dulu; sesudah 10 menit
   prosesnya diteruskan sendiri (sekali saat server menyala, lalu tiap 10 menit) atau lewat tombol **Lanjutkan**. Hasilnya satu.
2. **Posting Gagal** menampilkan juga proses yang *terhenti*, bukan hanya yang sempat ditandai gagal (GJ-05). Tutup buku ikut melihatnya.
3. **Kunci Saga** menampilkan langkah yang sudah jalan (dulu "0 efek" padahal roll/jurnal sudah lahir) dan tombol Lanjutkan (KB-09, UANG-05).
   **Pembalik jurnal** yang macet dilanjutkan, bukan dianggap sudah terbit (GJ-01, KB-07).
4. **Gudang:** pindai terima memakai kunci kirim ulang; nomor roll pemasok yang sama ditolak di pindai kedua (UANG-03). Belah roll tidak
   menghilangkan kain. Kunci hitung cadangan bahan makloon lepas sendiri; dulu satu kematian menolak semua SPK bahan itu selamanya.
5. **Batal pesanan vs gudang:** status berganti dulu, baru tugas dan roll dilepas; barang yang sedang dikirim menolak batal (SKM-01).
   Tagihan yang baru disetujui tidak bisa ditolak (SKM-02); keputusan potong kontrabon memeriksa potongannya (KB-13).
6. **Akrual komisi** bawaannya bulan terakhir yang selesai (SSOT-21). **Penyusutan** pertama tidak macet (GJ-08).
## Bukti: 924 titik di 42 alur. `kill -9` sebelum tiap tulisan di MongoDB asli, nyala lagi, pelanjut, tombol ditekan lagi (`scripts/uji_mati/`)
| Alur (temuan) | Sebelum: rusak dari titik yang diuji audit | Sesudah: utuh dari semua titik |
|---|---|---|
| Kirim barang, 1 dan 3 roll (UANG-06) | 15 dari 15 buntu | 29 dari 29, 31 dari 31 |
| Tutup kedatangan; terima langsung; dua roll (KB-04, UANG-05) | 68 dari 74; 27 dari 27 jadi stok dua kali | 39; 29; 36, semua utuh |
| Makloon: kirim, kirim roll terpilih, terima, terima sampai selesai (KB-06) | 6 dari 6 mencatat 50 kg untuk 25 kg | 31; 25; 73; 74, semua utuh |
| Keputusan QC retur; rusak (KB-12) | dua retur beli untuk satu barang | 29; 22, semua utuh |
| Kwitansi lebih bayar; pakai titipan; batal (UANG-07) | 13 dari 17 | 34; 26; 26, semua utuh |
| Pesanan baru (UANG-08); batal pesanan (SKM-01) | 16 dari 18 menahan roll | 11; 20, semua utuh |
| Gaji: hitung, posting, bayar, anulir, batal (GJ-02/03/09) | macet di posting, bayar, anulir | 5; 9; 10; 12; 6, semua utuh |
| Setoran BPJS/PPh dan batalnya (GJ-10) | macet | 12; 11, semua utuh |
| Batal kas (GJ-04); anulir kas kecil (KB-10) | 8 dari 9 | 9; 11, semua utuh |
| Uang muka karyawan: cair, LPJ, sisa, kelebihan (GJ-07) | uang keluar, LPJ terkunci | 12; 9; 10; 10, semua utuh |
| Uang muka pemasok: bayar, kembali, hangus (KB-08) | 7 dari 9; 10 dari 12 | 9; 14; 11, semua utuh |
| Antar-PT: konfirmasi, batal, lunas, retur, refund, gudang (KB-05/09) | 8/15, 5/11, 17/32, 10/16, 15/30 | 15; 18; 33; 19; 32; 44, semua utuh |
| PR menjadi PO, menjadi order makloon (KB-11); koreksi panjang roll, roll habis (KB-15) | PO kedua; panjang berubah tanpa jurnal | 10; 21; 18; 19, semua utuh |
"Utuh" = sama dengan yang tidak mati, atau belum terjadi lalu berhasil diulang. **Diulang sesudah gabung:** kirim, batal pesanan (dengan roll tahanan
lot), semua antar-PT, PR ke PO dan ke makloon, makloon kirim dan terima, keputusan QC retur. Yang lain dari sebelum gabung.
## Uji
* Baru: 38 uji backend (6 berkas `test_GB_G7T_*.py`) lulus; `..._titik_mati.py` mengulang titik mati 7 alur di tiap suite. Tujuh uji balapan status
  gagal pada kode dasar. Tujuh uji lama disesuaikan karena fungsi yang ditiru pindah atau bertambah isian, bukan aturannya.
* Sesudah gabung: uji terkait lulus kecuali empat uji di bagian penggabungan (G1-D, G1-H, G1-I, G2-B, G3-A, G6-B, G6-C, PK-19, batal pesanan, antar-PT, makloon);
  layar 31 lulus. Penjaga `doc_fence`, `pintu_status`, `atomic_claim`, `alokasi_pesanan`, `posting_coverage`, `scope_guard` hijau.
## Data yang terlanjur salah (tidak ada yang jalan otomatis)
* Pemeriksa (hanya membaca): lapisan `terhenti` di `scripts/verify_data_integrity.py`, INV-HENTI-01…08 (UANG-12).
* `scripts/fix_data_2026_12_24_putus_di_tengah.py` hanya melihat; `--apply` menulis, `--undo` mengembalikan. Uang muka macet, tarif/termin putus
  (pasangan lama=sekarang diisi orang). Saldo kredit minus dan antar-PT batal sebelah **hanya dilaporkan**.
## Dampak ke fitur lain dan penggabungan
* Aksi baru mendaftar di `services/niat.py`. Koleksi baru `niat_transaksi`; kolom baru `belah_tertunda` di roll.
* **Delapan bentrok dengan cabang utama disatukan.** Status pesanan ditulis lewat `pintu_status`, menolak bila pesanan sedang dibatalkan.
  Pindah kepemilikan: id mutasi tetap + lot; lot asal disimpan di `acquired.lot_asal`, supaya mutasi keluar yang disusulkan tidak memakai lot
  penerima. Simpan pesanan lewat `ap.simpan_pesanan`; kuncinya hanya dilepas bila diminta. Status yang dilanjutkan ikut tercatat di `doc_events`.
* Kunci baru dari utama yang ikut diteruskan: realisasi permintaan ke order makloon. Catatan di pesanan khusus (`catat_po_dari_pr`,
  `catat_mko_dari_pr`) ditulis sebelum kunci dilepas. `so_lot_approval` dan `backorder_fill` belum menyimpan niat.
* Lubang di hasil sebelumnya, ketemu saat diulang: terima makloon yang mati sesudah kuncinya lepas kehilangan SPK inspeksi dan menahan sisa cadangan
  bahan. Keduanya kini ditulis sebelum kunci dilepas. Yang masih tidak diteruskan: tag RFID otomatis (antrean tag manual) dan isi pesanan tertunda.
* **Empat uji merah, berkasnya sama persis dengan cabang utama, tidak disentuh di sini.** Tiga di `test_GB_G1-I_harga_nol.py`: sesudah gabung G6-B,
  `/sales-orders/{id}/override` tidak menolak diskon 100 % (harga akhir Rp0). Satu di `test_GB_G6-C_biaya_retur.py`: nama field belum didaftar.
## Keputusan (bawaan aman, boleh diubah pemilik)
* Terhenti = 10 menit; otomatis hanya sampai 7 hari, lebih tua menunggu orang. Kunci lama tanpa niat tidak dilanjutkan otomatis. Pelanjut memakai
  pelaku, alasan, dan isian permintaan pertama. Mati sebelum status berubah = dianggap tidak pernah terjadi.
* Permintaan batal yang mati ditutup sebagai disetujui. Retur tolak-QC tanpa barang keluar tidak bisa disetujui. Bahan makloon yang tidak bisa
  dituntaskan: semua roll kembali. Koreksi roll: panjangnya dituntaskan, isian lain yang belum berlaku diulang staf.
## Belum / di luar unit
* **±120 titik berkunci lain belum menyimpan niat** (retur jual/beli, putaway, pindah dana, opname, dan lain-lain): bila mati tetap menunggu orang
  lewat Kunci Saga. Pecah roll retur (`return_cutloss_split_service`) belum tahan mati. GJ-14 tidak dikerjakan (tidak wajib).
* Belum diperiksa di peramban; suite penuh dan `gate.sh` tidak dijalankan.
