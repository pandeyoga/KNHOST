# G7-T — Tahan mati di tengah transaksi
Status: **SELESAI DENGAN CATATAN**. Dasar `e87c7ec2`, cabang `kerja/G7-T`. Jalur uang dan stok; menunggu tinjauan.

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

## Bukti: 876 titik di 40 alur. `kill -9` sebelum tiap tulisan di MongoDB asli, nyala lagi, pelanjut, tombol ditekan lagi (`scripts/uji_mati/`)
| Alur (temuan) | Sebelum: rusak dari titik yang diuji audit | Sesudah: utuh dari semua titik |
|---|---|---|
| Kirim barang, 1 dan 3 roll (UANG-06) | 15 dari 15 buntu | 29 dari 29, 33 dari 33 |
| Tutup kedatangan; terima langsung; dua roll (KB-04, UANG-05) | 68 dari 74; 27 dari 27 jadi stok dua kali | 39; 29; 36, semua utuh |
| Makloon: kirim, kirim roll terpilih, terima (KB-06) | 6 dari 6 mencatat 50 kg untuk 25 kg | 31; 25; 69, semua utuh |
| Keputusan QC retur; rusak (KB-12) | dua retur beli untuk satu barang | 77; 22, semua utuh |
| Kwitansi lebih bayar; pakai titipan; batal (UANG-07) | 13 dari 17 | 34; 26; 26, semua utuh |
| Pesanan baru (UANG-08); batal pesanan (SKM-01) | 16 dari 18 menahan roll | 11; 17, semua utuh |
| Gaji: hitung, posting, bayar, anulir, batal (GJ-02/03/09) | macet di posting, bayar, anulir | 5; 9; 10; 12; 6, semua utuh |
| Setoran BPJS/PPh dan batalnya (GJ-10) | macet | 12; 11, semua utuh |
| Batal kas (GJ-04); anulir kas kecil (KB-10) | 8 dari 9 | 9; 11, semua utuh |
| Uang muka karyawan: cair, LPJ, sisa, kelebihan (GJ-07) | uang keluar, LPJ terkunci | 12; 9; 10; 10, semua utuh |
| Uang muka pemasok: bayar, kembali, hangus (KB-08) | 7 dari 9; 10 dari 12 | 9; 14; 11, semua utuh |
| Antar-PT: konfirmasi, batal, lunas, retur, refund, gudang (KB-05/09) | 8/15, 5/11, 17/32, 10/16, 15/30 | 15; 18; 34; 19; 33; 46, semua utuh |
| PR menjadi PO (KB-11); koreksi panjang roll, roll habis (KB-15) | PO kedua; panjang berubah tanpa jurnal | 10; 18; 19, semua utuh |
"Utuh" = sama dengan yang tidak mati, atau belum terjadi lalu berhasil diulang. Alur yang kodenya tidak berubah lagi tidak diulang di pohon akhir.
## Uji
* Baru: 36 uji backend (6 berkas `test_GB_G7T_*.py`) lulus; `..._titik_mati.py` mengulang titik mati 6 alur di tiap suite. Tujuh uji balapan status
  gagal pada kode dasar. Uji lama terkait lulus bertahap; enam disesuaikan karena fungsi yang ditiru pindah atau bertambah isian, bukan aturannya.
* Layar: 21 uji lulus. Penjaga statis dibandingkan dengan dasar: tidak ada pelanggaran baru.

## Data yang terlanjur salah (tidak ada yang jalan otomatis)
* Pemeriksa (hanya membaca): lapisan `terhenti` di `scripts/verify_data_integrity.py`, INV-HENTI-01…08 (UANG-12).
* `scripts/fix_data_2026_12_24_putus_di_tengah.py` hanya melihat; `--apply` menulis, `--undo` mengembalikan. Uang muka macet, tarif/termin putus
  (pasangan lama=sekarang diisi orang). Saldo kredit minus dan antar-PT batal sebelah **hanya dilaporkan**.

## Dampak ke fitur lain dan penggabungan
* Aksi baru mendaftar di `services/niat.py`. Koleksi baru `niat_transaksi`; kolom baru `belah_tertunda` di roll. Berkas unit lain yang tersentuh
  sedikit: `roll_service`, `sales_orders`, `interco_service`, `makloon_order_service`, `makloon_kiriman_service`, `special_order_fulfillment`.
* **Bentrok dengan cabang utama di 4 berkas.** `roll_service.py` pindah kepemilikan: pakai id mutasi tetap dari sini + `lot`/`lot_id` dari utama.
  `sales_order_helpers.py`: pakai `ap.simpan_pesanan`, tetapi `saga_lock` hanya dilepas bila `lepas_kunci`. `PostingFailuresView.jsx`: tata
  letak utama + label "Lanjutkan" untuk baris `terhenti`. `KartuAkrual.jsx`: `onStatus` dari utama + bulan bawaan dari sini.

## Keputusan (bawaan aman, boleh diubah pemilik)
* Terhenti = 10 menit; otomatis hanya sampai 7 hari, lebih tua menunggu orang. Kunci lama tanpa niat tidak dilanjutkan otomatis. Pelanjut memakai
  pelaku, alasan, dan isian permintaan pertama. Mati sebelum status berubah = dianggap tidak pernah terjadi.
* Permintaan batal yang mati ditutup sebagai disetujui. Retur tolak-QC tanpa barang keluar tidak bisa disetujui. Bahan makloon yang tidak bisa
  dituntaskan: semua roll kembali. Koreksi roll: panjangnya dituntaskan, isian lain yang belum berlaku diulang staf.

## Belum / di luar unit
* **±120 titik berkunci lain belum menyimpan niat** (retur jual/beli, putaway, pindah dana, opname, dan lain-lain): bila mati tetap menunggu orang
  lewat Kunci Saga. Pecah roll retur (`return_cutloss_split_service`) belum tahan mati. GJ-14 tidak dikerjakan (tidak wajib).
* Belum diperiksa di peramban, belum digabung dengan cabang utama; suite penuh dan `gate.sh` tidak dijalankan (aturan unit). Sudah merah di dasar:
  `test_PK19_U17` (kata `simulate-payment` di `putarUlang.js`) dan `verify_atomic_claim` (`/crm/leads/{id}`, `/hr/visits/{id}/check-out`).
