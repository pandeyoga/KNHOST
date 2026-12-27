# Alur barang dan pelacakannya (dibahas dengan pemilik, 27 Des 2026)

> **Ditampung (pemilik, 27 Des 2026: "tampung dulu semua").** Belum dikerjakan; angka 90/180 hari dan aturan pindai masih usul.

Status: **rancangan arah, belum dikerjakan.** Angka diukur di kode `ee5ec103`.

## Keputusan pemilik (27 Des)
| No | Hal | Jawaban |
|---|---|---|
| 1 | Mutasi mencatat siapa, dari mana, ke mana | Ditanyakan: kekurangan fitur atau datanya? Jawab: programnya tidak mengisi (lihat di bawah). |
| 2 | Nomor roll bisa diklik ke riwayatnya dari semua layar | Ya, harus bisa |
| 3 | Satu tempat mencari barang | Ya, harus dipermudah |
| 4 | Barang di luar gudang: jelas pemegangnya | Ya, harus jelas |
| 5 | Tahap "sudah diambil" dan "sudah dikemas" | Ya, harus diperjelas |
| 6 | Batas waktu tampil barang terkirim | "Perpanjang, jangan 30 hari, tetap di batas yang aman" → usul angka di bagian Batas waktu |
| 7 | Barang yang sudah dipesan dan sudah diterima pelanggan tetap bisa dikenali (retur), tanpa menjadi beban saat data menumpuk | Diminta; rancangan di bawah menunggu persetujuan |

## Butir 1: sebabnya
Laporan Mutasi sudah punya kolom Pelaku, Dari, Ke. Dari 545 mutasi fisik di data contoh, 8 terisi pelakunya dan 0 terisi asal/tujuannya.
Penulis lama (`roll_service`: `outbound_ship`, `transfer_out`, `transfer_in`, dan lain-lain) menulis langsung ke `inventory_movements` tanpa
kolom itu; `movement_service.record_movement` yang lengkap baru dipakai 8 tempat. `status_history` pengiriman berisi "Sistem", padahal surat
jalannya menyimpan pembuatnya.

## Butir 7: hasil ukur
Data tiruan: 504 ribu roll terkirim (+46 ribu di gudang), 1,09 juta mutasi, 49 ribu surat jalan, 504 ribu pindaian HP, 1 juta bacaan RFID.
Semuanya ±0,7 GB di disk.

| Pekerjaan | Data sekarang | Data tiruan besar | Sebab |
|---|---|---|---|
| Retur: pindai nomor roll → pesanannya | 0,04 dtk | 0,04 dtk | berindeks (`rolls.roll_id`) |
| Cari roll terkirim | 0,08 dtk | 0,28 dtk | |
| Riwayat satu roll | 0,05 dtk | 0,19 dtk; 0,06 dtk sesudah indeks | `roll_scans.roll_id` dan `rfid_reads.tag_id` tanpa indeks: seluruh isi dibaca |
| Retur: daftar pesanan | 0,04 dtk | 0,8 dtk | `eligible-orders` menjumlah semua surat jalan yang pernah ada |
| Laporan Mutasi, layar | 0,3 dtk | 2,5 dtk (pemeriksaan 5,3 dtk) | saldo dihitung ulang dari mutasi pertama |
| Laporan Mutasi, unduh Excel | 1 dtk | 32 dtk | sama |

Daftar roll di Stok (komputer) memuat semua keadaan, termasuk yang sudah terkirim (`InventoryStockView` tidak mengirim `scope=physical`;
layar HP sudah).

## Rancangan yang diusulkan
1. **Roll, surat jalan, dan retur tidak pernah dihapus.** Yang dibatasi hanya yang tampil di layar kerja.
2. **Tiga keadaan tampil:** di gudang (layar Stok) · di luar gudang dan masih bisa diretur (selama batas retur di pengaturan) · selesai (hanya
   lewat pencarian).
3. **Mengenali barang retur:** pindai/ketik nomor roll (sudah ada) · label hilang → toko, barang, lot, panjang · label hilang dan tidak
   ketemu → pilih dari surat jalan dengan tanda "label hilang" (sudah ada).
4. **Saldo penutup bulanan** untuk Laporan Mutasi: hitungan mulai dari penutup terakhir, bukan dari awal. Penutup dihitung ulang bila ada
   mutasi bertanggal mundur.
5. **Bacaan mentah gerbang RFID dan pindaian HP** diringkas ke riwayat roll lalu dihapus sesudah masa simpan (pengaturan; usul 6 bulan).
   Tidak mengubah logika gerbang (`docs/rfid/KEPUTUSAN_GATE_RFID.md` tetap berlaku).
6. Dua indeks yang kurang, dan `eligible-orders` hanya membaca pesanan yang masih dalam batas retur atau yang dicari.
7. Pemeriksa otomatis: mutasi tanpa pelaku/asal/tujuan ditolak; penulis langsung di luar pintu ditolak.

## Batas waktu (usul, menunggu persetujuan)
Pembetulan: batas retur pelanggan yang berlaku **21 hari** (`returns.customer_window_days`, bisa diubah 1–365), bukan 30. Lewat batas masih bisa
diajukan, tetapi butuh foto, alasan, dan persetujuan khusus. Batas klaim ke pemasok terpisah, juga 21 hari (`returns.supplier_window_days`).

| Umur sejak surat jalan | Tampil di daftar "masih bisa diretur" | Retur |
|---|---|---|
| s.d. 90 hari | ya | biasa |
| 91–180 hari | ya | foto, alasan, persetujuan khusus (mekanisme yang sudah ada) |
| lebih dari 180 hari | tidak; ketemu lewat pindai atau cari | sama dengan 91–180 hari |

Ukuran daftar di data tiruan (±420 roll terkirim sehari): 30 hari 13 ribu roll/23 ms · 90 hari 38 ribu/43 ms · 180 hari 77 ribu/81 ms · 365 hari
154 ribu/159 ms · semuanya 504 ribu/473 ms (waktu menjumlah di basis data; membuka satu halaman tetap 5 ms).

## Yang dilihat petugas gudang (dicoba dengan akun contoh)
* Petugas gudang: semua PT, hanya gudang di lokasinya. Rancamalang melihat 20.414 roll fisik milik tiga PT. Pelanggan tampil, harga "••••".
* Admin Gudang dan QC: semua lokasi, semua PT. Sopir: tidak bisa membuka stok.
* **Celah 1:** roll yang sedang MENUJU gudangnya ditolak saat dipindai ("Data di luar lokasi tugas Anda"), karena roll masih tercatat di gudang
  asal. Terbukti: RL-15837 (retur SRET-00027 menuju Rancamalang) dan RL-10125 (KANDA/TRF-00001 dari Soreang). Dokumen returnya sendiri terbuka.
* **Celah 2:** roll yang sudah pindah ke gudang lain tidak bisa lagi dibuka riwayatnya oleh gudang lamanya (pagar `roll_info` dan `cari_roll`).
* **Celah 3:** roll terkirim tercampur di daftar roll komputer (Jakarta: 311 roll).

Usul: **pindai dan daftar memakai aturan berbeda.** Daftar tetap per lokasi. Pindai/ketik nomor lengkap oleh orang gudang membuka kartu dan
riwayat roll mana pun (tanpa harga), menyebut posisi dan tujuannya, dan menawarkan tombol terima bila memang menuju gudangnya. Mengubah data
tetap hanya di gudangnya sendiri.
