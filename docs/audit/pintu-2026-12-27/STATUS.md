# Papan kemajuan audit pintu ganda

> Dibuat skrip (`python alat/status.py`); jangan diubah dengan tangan.

## Gelombang A: memetakan setiap aksi ke pekerjaan

| Paket | Modul | Aksi | Angka | Layar | Pekerjaan | Pintu ganda | Temuan (berat) | Keadaan |
|---|---|---|---|---|---|---|---|---|
| P01 | Pelanggan, prospek, kunjungan | 64/64 | 41/41 | 9/9 | 40 | 22 | 31 (1) | lengkap |
| P02 | Pesanan penjualan, koreksi, POS, etalase | 67/67 | 45/45 | 13/13 | 41 | 26 | 48 (7) | lengkap |
| P03 | Barang, harga, dan data induk | 81/81 | 35/35 | 16/16 | 54 | 33 | 57 (6) | lengkap |
| P04 | Pesanan khusus, sample, R&D | 58/58 | 19/19 | 11/11 | 45 | 35 | 36 (9) | lengkap |
| P05 | Desain dan pemasaran | 76/76 | 16/16 | 8/8 | 50 | 27 | 48 (6) | lengkap |
| P06 | Pembelian dan pemasok | 68/68 | 26/26 | 12/12 | 50 | 28 | 49 (14) | lengkap |
| P07 | Penerimaan barang | 62/62 | 13/13 | 9/9 | 24 | 23 | 46 (8) | lengkap |
| P08 | Stok, lokasi, opname, pindah gudang, potong | 65/65 | 34/34 | 15/15 | 51 | 38 | 39 (7) | lengkap |
| P09 | Barang keluar dan pengiriman | 59/59 | 22/22 | 12/12 | 30 | 29 | 43 (11) | lengkap |
| P10 | Mutu, perbaikan, makloon, produksi | 75/75 | 25/25 | 25/25 | 47 | 24 | 32 (11) | lengkap |
| P11 | Retur penjualan | 68/68 | 19/19 | 8/8 | 36 | 21 | 32 (5) | lengkap |
| P12 | Piutang, uang masuk, faktur | 59/59 | 22/22 | 7/7 | 58 | 37 | 33 (8) | lengkap |
| P13 | Hutang, uang keluar, aset | 63/63 | 18/18 | 8/8 | 42 | 30 | 42 (14) | lengkap |
| P14 | Kas dan bank | 93/93 | 26/26 | 14/14 | 60 | 30 | 36 (12) | lengkap |
| P15 | Buku besar, pajak, tutup buku, antar-PT | 76/76 | 41/41 | 19/19 | 40 | 28 | 30 (7) | lengkap |
| P16 | SDM, gaji, insentif | 92/92 | 25/25 | 26/26 | 41 | 30 | 46 (8) | lengkap |
| P17 | RFID, handheld, printer | 96/96 | 23/23 | 8/8 | 32 | 28 | 29 (2) | lengkap |
| P18 | Pengaturan, akses, persetujuan, dokumen | 96/96 | 29/29 | 39/39 | 98 | 39 | 40 (5) | lengkap |
| P19 | Meja kerja, Kotak Kerja, Tanya KN, laporan | 75/75 | 34/34 | 59/59 | 38 | 16 | 37 (1) | lengkap |
| **Jumlah** | | **1393/1393** | **513/513** | **318/318** | **877** | **544** | **754 (142)** | |

## Gelombang B dan C: menjalankan lewat tiap pintu

917 catatan. terbukti: 716, sama: 108, beda: 80, tidak_bisa: 7, terbantah: 6

## Gelombang D: jalur tidak lancar

2868 catatan. aman: 1569, temuan: 845, belum: 272, tidak_berlaku: 182

## Gelombang E: lintas modul

538 catatan. lancar: 218, temuan: 130, -: 76, cocok: 56, buntu: 28, selisih: 28, belum: 2

## Gelombang F: dibantah pemeriksa lain

355 catatan. ketemu: 174, sebagian: 143, terlewat: 23, sudah_tidak_ada: 15
