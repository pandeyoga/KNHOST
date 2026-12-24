# G1-H — Pesanan khusus jalur makloon benar dari sample sampai laba
Dasar temuan: X1-01 s.d. X1-07 dan tinjauan putaran 1, 2, dan 3. Status: menunggu tinjauan ulang putaran 4.

## Yang berubah untuk pengguna
- **Realisasi (X1-01).** Realisasi dari pesanan khusus maupun Permintaan Pembelian (PR) melahirkan order makloon atau PO yang tertaut ke barangnya.
  Realisasi ulang menemukan dokumen yang sama; order batal membuka lagi permintaannya.
- **Kontrak, satuan, Pantone (X1-02, 03, 06).** Tiap barang memakai kontrak pemenangnya; 100 meter = 109,36 yard di semua hitungan; Pantone satu sumber.
- **Laba (X1-04).** Biaya makloon = bahan + jasa; borongan dibagi jumlah pesanan. Harga pokok bahan belum ada → laba kosong beserta alasannya.
- **ACC pemenang (X1-05).** Spesifikasi dan kode SKU diperiksa dulu; bila ditolak tidak ada kontrak yang lahir.
- **Status kirim, jalur, sisa (X1-07, putaran 2).** "Dikirim" hanya bila semua barang terkirim. Jalur selain pemenang sample butuh alasan dan izin. Tutup
  sisa ditolak selama order makloon, perintah produksi, atau PO barang itu masih terbuka.

### Putaran 3 dan penggabungan (G7-L2, G7-T, G6-A, G3-B, G5-C, G8-B, G2-B)
- **Satu nilai** (`special_order_nilai`) di layar, cetakan, unduhan, meja kerja, dan HP. **Jumlah terbeli satu sumber:** catatan realisasi di PR.
- **Dari makloon ke beli tidak buntu;** biaya, tanda rugi, dan HPP mengikuti harga belinya. **"Siap"** hanya bila semua barang tersedia dan lulus QC.
- **Pemasok bukan pemenang** wajib beralasan. **"Laba nyata"** dari HPP terjurnal tampil bila seluruhnya terkirim.
- **Server mati di tengah:** PO dari PR tetap tertaut tepat sekali. Barang yang ditunggu pesanan penjualannya langsung terikat ke PO-nya (G5-C).

### Putaran 4
- **Beli berlebih ketahuan.** Semua PR untuk barang yang sama, dari pintu mana pun, dihitung di panel dan di sisa beli. PR atau PO yang melebihi kebutuhan
  ditahan dengan kalimat jelas sampai alasannya ditulis (di dialog buat PR, jadikan PO, gabung PR, dan saran beli ulang); alasannya tampil di panel, PR, dan
  riwayat pesanan. Alasan di satu PR tidak berlaku untuk PR lain. Tombol di pesanan tidak pernah membeli lebih. Yang bersamaan bergiliran di satu kunci.
- **Barang lain tidak ikut hilang.** Ganti jalur, "Batalkan dokumen aktif", dan Realisasi hanya mengenai baris barang pesanan itu: barisnya dipisah ke PR
  sendiri (`pr_pisah_service`), barang lain tetap di PR semula dengan status semula. PO campur: hanya barisnya yang dikeluarkan.
- **Jalur makloon tidak buntu** bila rute utama artikel "beli": isian alasan ada di samping tombolnya dan tersimpan; order makloon memakai rute makloon
  barang itu. Bolak-balik jalur tidak meninggalkan PR yatim.
- **Ditolak QC:** panel "Butuh pengganti" dan tombol "Beli pengganti … yard" membuat pembelian penggantinya.

## Bukti
| Kasus (server nyata, salinan data audit) | Dulu | Sekarang |
|---|---|---|
| Rp9.000/meter, 100 meter, jual Rp25.000/yard | untung 177,78 % | rugi 9,59 % (biaya Rp27.652/yard; HPP nyata Rp28.706) |
| Borongan Rp2.000.000/lot, 100 yard | jasa Rp822.960; permintaan Rp200.000.000 | jasa Rp2.000.000; permintaan Rp3.942.256 |
| Sisa ditutup, 88,64 dari 100 yard | cetakan Rp2.500.000 | Rp2.459.760 di semua tempat, sama dengan tagihannya |
| Makloon dialihkan ke beli Rp65.000/yard | biaya lama, tidak bisa membuat PR | biaya Rp65.000 di harga, SKU, dan pesanan penjualan; laba nyata −Rp4.900.000 |

Server nyata putaran 4 (SORD-261224-0010): PR kedua sesudah terbeli penuh → ditahan; beralasan → panel "lebih 60 yard". "Buat PR", PR manual, dan Realisasi
ditekan bersamaan oleh empat orang, 7 putaran → tepat satu berhasil, lebih 0. Dua PR lama dijadikan PO bersamaan → satu PO. PR/PO campur dibatalkan,
diganti jalurnya, atau direalisasikan → barang lain (20, 10, 7, dan 5 yard) tetap hidup. 60 yard ditolak QC → PO pengganti lahir. PR 60 + PR 40 digabung satu
PO → tercatat 100 (dulu hanya jumlah PR pertama). Rantai makloon 100 yard dari sample sampai "Siap" diulang: utuh, jurnal seimbang.
Uji: 22 uji baru dijalankan tanpa perbaikannya → 21 merah. Sesudahnya lulus, sedikit berkas sekali jalan: seluruh `test_GB_{G1H,G6-A}_*`, G7-T (titik mati,
posting terhenti), G7-L2, G1-A, G5-B, G5-C, G8-B, rute makloon, PR; termasuk server mati di tiap tulisan saat PR dipisah. Uji layar 141 lulus, 9 penjaga lulus.
Layar dilihat di 1366 dan 390 px (jadikan PO, gabung, rincian PR, panel): tidak melebar, tombol HP ≥ 44 px. Pembantu uji G7-T kini juga menuakan kunci
barang pesanan khusus. Belum: `tests_mem` penuh, jest penuh, gate (integrator).

## Dampak ke fitur lain
- Nilai PR jalur makloon = bahan + jasa: bisa melewati batas persetujuan. Data lama tidak diubah; nilai berlaku dihitung saat dibaca.
- Peta modul perlu ditambah: `od_biaya_service`, `pr_pisah_service`, `special_order_{status,tutup_sisa,nilai,beli,permintaan}.py`,
  `purchasing/{PemasokPesananKhusus,AlasanLebih}.jsx`. Rute makloon barang kini dipakai walau rute utamanya "beli" (`product_route_service.rantai_rute`).

## Keputusan yang diambil
1. Kontrak umum mitra pada rute menang atas kontrak barang itu di mitra lain, kecuali mitra lain itu pemenang sample pesanannya.
2. Biaya belum lengkap → harga jual diisi petugas; harga pokok barang tidak ditulis.
3. Membeli lebih boleh dengan alasan, tanpa izin tambahan. PR hasil pemisahan tetap atas nama pembuat asalnya (kendali dua orang tidak berubah).

## Belum / temuan di luar unit
- Barang diambil belum dikirim tidak bisa "dikembalikan"; batal barang belum melepas cadangan potong roll; MKO berklaim terbuka menahan tutup sisa.
- PO yang diketik langsung tanpa PR belum tertaut; PO yang dinaikkan di atas PR-nya, dan RFQ untuk PR lama tanpa alasan, belum ditahan (panel memperingatkan
  bila PR-nya berlebih). PR manual jalur makloon ikut dihitung, tetapi ordernya belum tertaut. "Laba nyata" belum memperhitungkan retur.
- Belum punya pelanjut bila server mati: `rfq_service.award_rfq`, "Siap" sesudah terima makloon tanpa QC, penyamaan PR dengan PO (fungsinya milik G6-A).
