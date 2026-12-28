# Kartu pekerjaan: menata menu, tab, dan kartu (gelombang tampilan 2)

> Permintaan pemilik 28 Des 2026 (catatan T-01 sampai T-43, jawaban U04, U06, U09, U10, U11). Hanya tampilan, letak menu, dan satu pengaturan.
> Tidak ada izin, stok, uang, atau hitungan yang berubah.

## 1. Pekerjaannya
id: bukan pekerjaan baru di buku daftar; layar yang sama dibuka dari menu yang lebih tepat.
Kejadian usahanya: orang mencari layar menurut pekerjaannya (membeli, menagih klaim, membayar biaya), bukan menurut sejarah pembuatan layarnya.

## 2. Sudah ada?
Perintah yang dijalankan: pencarian `view:` di `frontend/src/config/hubTabs.js` dan nama layar di `backend/services/` (antrean, tautan dokumen, matriks divisi).
Yang ditemukan: semua layarnya sudah ada. Id layarnya (`makloon-claims`, `makloon-claim-recap`, `landed-cost`, `makloon-estimate`, `production`) tidak diganti, jadi
tautan lama, notifikasi, Pusat Persetujuan, Tanya KN, panduan, dan pencarian menu tetap sampai tanpa alamat pengganti.

## 3. Pintu resminya
Fungsi di server: letak tidak punya pintu di server. Izin menu peran kustom: `backend/access_modules.py`. Pengaturan baru: `ui.menu_produksi_sendiri`.
Layar yang mengisi formulirnya: tidak ada formulir baru.

## 4. Siapa lagi yang memanggil
- Notifikasi, lonceng, Pusat Persetujuan (`approval_backlog_service.py`), tautan dokumen (`doc_refs_service.py`), matriks divisi (`config_divisions.py`): menyebut id layar,
  tidak menyebut menunya. Menu yang disorot diturunkan dari letak barunya.
- Pencarian menu (Ctrl+K): nama lamanya tetap ditemukan. Layar yang melebur ke tab lain tampil sebagai "Retur › Klaim Pemasok & Mitra › Klaim Selisih Makloon".
- HP: menu HP diturunkan dari menu komputer, jadi ikut pindah.
- Impor dan tugas otomatis: tidak ada.

## 5. Yang ikut berubah
Dokumen, stok, uang, jurnal, kabar ke orang, dan cetakan: tidak ada yang berubah.

### Letak layar, sebelum dan sesudah
| Layar | Sebelum | Sesudah |
|---|---|---|
| Klaim Selisih Makloon | Pembelian › Pesanan Pembelian | Retur › Klaim Pemasok & Mitra (pilihan "Jenis klaim" di bilahnya) |
| Klaim Pemasok | Retur › Klaim Pemasok | Retur › Klaim Pemasok & Mitra |
| Kinerja Mitra Makloon | Pembelian › Pesanan Pembelian | Satu mitra: Master Pembelian › Mitra Makloon › rincian, tab Kinerja. Semua mitra: tombol Rekap kinerja di daftar mitra |
| Biaya Masuk | Pembelian › Pesanan Pembelian | Keuangan › Hutang |
| Perkiraan Hasil Jadi | Gudang & Logistik › Stok Barang (dulu Stok & ATP) | Pembelian › Pengadaan |
| Uji Ulang | Papan, Daftar, Galeri | Daftar saja |
| Produksi sendiri | Gudang & Logistik | tidak tampil; dinyalakan di Pengaturan › Sistem ("Tampilkan menu 'Produksi Sendiri'"). Alamat, izin, dan data tetap |
| Tombol KPI Desainer (Laporan R&D), Analitik (Pesanan), Resep produksi sendiri (Resep Makloon) | ada | dihapus; ketiganya punya menunya sendiri |

### Per peran bawaan
Diperiksa dengan izin server (`GET /api/auth/me`) untuk 13 peran: tidak ada layar yang hilang dan tidak ada layar yang bertambah. ✓ = bisa membuka, sebelum dan sesudah.

| Peran | Klaim Selisih Makloon | Kinerja Mitra | Biaya Masuk | Perkiraan Hasil Jadi | Klaim Pemasok | Produksi sendiri (alamat) |
|---|---|---|---|---|---|---|
| Admin, Manajer, Finance | ✓ di dalam tab Klaim Pemasok & Mitra | ✓ di dalam tab Mitra Makloon | ✓ Hutang | ✓ Pengadaan | ✓ | ✓ |
| Gudang, Admin Gudang | ✓ tab sendiri di Retur | ✓ tab sendiri di Master Pembelian | – | ✓ Pengadaan | – | ✓ |
| MD | – | ✓ tab sendiri di Master Pembelian | – | ✓ Pengadaan | – | – |
| Sales, Admin Sales | – | – | – | ✓ Pengadaan | ✓ | – |
| Desainer, Sopir, Admin Sample, MD Quality, QC | – | – | – | – | – | – |

Menu yang baru tampak di bilah sisi, masing-masing hanya berisi layar yang dulu sudah dibukanya:
- Sales: Pembelian › Pengadaan (isi: Perkiraan Hasil Jadi).
- Gudang dan Admin Gudang: Pembelian › Master Pembelian (isi: Kinerja Mitra Makloon). Kontrak Harga, Barang Pemasok, dan Harga Internal tetap tertutup bagi Gudang: `warehouse`
  dicabut dari ketiga tab itu, karena dulu tertutup hanya lewat menu induknya.

### Per modul peran kustom
50 modul dibuka satu per satu dengan tingkat penuh: tidak ada layar yang hilang atau bertambah. Yang berubah hanya menu induknya: modul Pemasok & Makloon ikut membuka Retur dan
Pengadaan; modul Hutang tidak lagi membuka Pesanan Pembelian. Peran yang menu lamanya disembunyikan Admin tidak mendadak melihat layar yang pindah (`inheritsHiddenFrom`).

## 6. Cara membatalkannya
Lewat: mengembalikan baris tab di `hubTabs.js` dan `access_modules.py`. Tidak ada data yang dipindah, jadi tidak ada yang perlu dikembalikan.
Yang dikembalikan: tidak ada.

## 7. Cara lama yang ditutup di perubahan yang sama
Alamat, tombol, dan layar yang dihapus: tiga tombol pintas di tabel atas, serta tampilan Papan dan Galeri di Uji Ulang. Tab di lima letak lama hilang; alamatnya tetap hidup.

## 8. Angka yang terpengaruh
Tidak ada. Skor mitra di rincian memakai komponen dan alamat server yang sama dengan rekapnya (`MakloonPartnerScorePanel.jsx`).

## 9. Jalur tidak lancar
- Dibatalkan, ditolak, sebagian, bersamaan, mati di tengah, bulan ditutup: tidak berlaku, tidak ada yang ditulis ke data.
- Alamat lama dan tautan lama: `config/__tests__/pindahMenuTampilan2.test.js`, `roleReach.test.js`, `serverAccessReach.test.js`.
- Pengaturan belum termuat: menu produksi sendiri tetap tersembunyi, bukan sempat tampil lalu hilang.

## 10. Yang belum pasti
- Biaya Masuk menjadi tab ketujuh di Hutang (batas INV-UI-13). Usul semula menjadikannya jenis di dalam Tagihan; itu mengubah isi layar Tagihan, jadi belum dikerjakan.
- Perkiraan Hasil Jadi hanya pindah. Usul membuka daftar semua artikel begitu dibuka (T-37) belum dikerjakan.
- Sales mendapat grup Pembelian di bilah sisi untuk satu layar. Bila tidak diinginkan, tab itu bisa ditambahkan ke Stok Barang khusus Sales.
