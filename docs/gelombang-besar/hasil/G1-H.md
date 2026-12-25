# G1-H — Pesanan khusus jalur makloon benar dari sample sampai laba
Dasar temuan: X1-01 s.d. X1-07 dan tinjauan putaran 1 s.d. 5. Status: menunggu tinjauan ulang putaran 6.

## Yang berubah untuk pengguna
- **Realisasi (X1-01).** Realisasi dari pesanan khusus maupun Permintaan Pembelian (PR) melahirkan order makloon atau PO yang tertaut ke barangnya.
  Realisasi ulang menemukan dokumen yang sama; order batal membuka lagi permintaannya.
- **Kontrak, satuan, Pantone (X1-02, 03, 06).** Tiap barang memakai kontrak pemenangnya; 100 meter = 109,36 yard di semua hitungan; Pantone satu sumber.
- **Laba (X1-04).** Biaya makloon = bahan + jasa; borongan dibagi jumlah pesanan. Harga pokok bahan belum ada → laba kosong beserta alasannya.
- **ACC pemenang (X1-05).** Spesifikasi dan kode SKU diperiksa dulu; bila ditolak tidak ada kontrak yang lahir.
- **Status kirim, jalur, sisa (X1-07, putaran 2).** "Dikirim" hanya bila semua barang terkirim. Jalur selain pemenang sample butuh alasan dan izin. Tutup
  sisa ditolak selama order makloon, perintah produksi, atau PO barang itu masih terbuka.

### Putaran 3 sampai 5
- **Satu nilai** (`special_order_nilai`) dan satu sumber jumlah terbeli. Makloon ke beli tidak buntu; beli berlebih ditahan sampai alasannya ditulis; PR/PO
  campur hanya memisah baris barang pesanan itu; barang yang ditolak QC punya tombol pengganti; server mati di tengah tetap menghasilkan satu dokumen.
- **PO dinilai dari isi finalnya** (`po_persetujuan`), **PR disetujui lewat satu pintu** (`pr_persetujuan`) dengan semua tingkatnya, dan Realisasi makloon tidak
  melahirkan apa pun sebelum datanya cukup. Rute yang belum ada dibuat dari panel pesanan ("Buat rute makloon").
- Biaya yang belum lengkap saat dikunci dihitung ulang begitu datanya ada; "Laba nyata" membaca akun HPP menurut Pemetaan Akun PT-nya.

### Putaran 6
- **Order makloon dinilai lengkap (jasa + bahan) sebelum lahir** (`pr_nilai_makloon`), di satu-satunya tempat order makloon dari PR dibuat: Realisasi pesanan
  khusus, tombol di PR, dan pengadaan otomatis. Dihitung bersama order lain dari PR itu, PR pecahannya, dan jumlah yang dinaikkan. Butuh jenjang yang belum
  diberikan → PR kembali menunggu persetujuan dengan nilai sebenarnya, Realisasi berhenti dan menyebut siapa yang ditunggu.
- **"Buat PR" ditahan** selama rute atau harga pokok bahannya belum ada; "Buat rute makloon" jadi tombol utamanya. Harga pokok kosong = data kurang, bukan nol.
- **PO yang masih menunggu persetujuan tetap menunggu sesudah diubah lagi** (temuan G2-B): dibandingkan dengan isi terakhir yang berlaku, bukan versi terakhir.
  Berlaku untuk sisa yang ditutup, nilai, harga di atas daftar harga, pemasok diganti, dan call-off berlebih. Mengembalikan isinya ke yang berlaku
  menggugurkannya; sisa yang ditutup kini bisa diurungkan dari layar. Barang yang datang selagi PO menunggu tercatat, tetapi statusnya tidak berpindah.
- **Kecil:** Setujui/Tolak PR hanya untuk yang sedang gilirannya, yang lain membaca "Menunggu …"; galat Realisasi menyebut nomor PR dan penyetujunya, tampil di
  barangnya, dan hilang sesudah dimuat ulang; nilai PR di kalimatnya disamarkan bagi yang tidak boleh melihat biaya.

## Bukti
| Kasus (server nyata, salinan data audit) | Dulu | Sekarang |
|---|---|---|
| Rp9.000/meter, 100 meter, jual Rp25.000/yard | untung 177,78 % | rugi 9,59 % (biaya Rp27.652/yard; HPP nyata Rp28.706) |
| Kontrak pemenang Rp48.000 berakhir, kontrak lain Rp10.000 aktif, 1.500 yard | PO Rp72 jt tanpa persetujuan | PO menunggu persetujuan, dinilai Rp72 jt; dua barang satu PO Rp144 jt juga |
| PR Rp72 jt, aturan Manajer lalu Keuangan | disetujui sesudah Manajer | Manajer → menunggu Keuangan; Realisasi ditolak sampai Keuangan menyetujui |
| Artikel hanya punya rute "beli", pemenang sample pencelup | SKU dan PR lahir, order tidak | ditolak, PR 0, SKU tetap; rute dibuat → PR dan order makloon lahir, rute utama tetap "beli" |
| PR manual makloon taksiran Rp100/kg (Rp300.000), order pertama Rp39 jt, kedua di atas batas | kedua order lahir tanpa persetujuan | order kedua ditolak, PR kembali menunggu dengan nilai Rp267,8 jt; sesudah disetujui order lahir |
| Rute makloon belum ada, "Buat PR" | PR dinilai jasanya saja dan langsung disetujui | ditolak, PR 0; sesudah rutenya ada PR menunggu persetujuan dengan nilai penuh |
| PO 100, diterima 60, sisa ditutup, lalu catatannya diubah | langsung "Selesai" tanpa persetujuan | tetap menunggu; sisanya dibuka lagi → "Diterima sebagian"; disetujui orang lain → "Selesai" |

Uji putaran 6: 31 uji backend baru, 27 merah tanpa perbaikannya (empat lainnya penjaga keadaan yang tidak boleh berubah), dan 5 uji layar.
Regresi terarah: 63 berkas `tests_mem` dan 10 berkas jest (89 uji) lulus. Diulang di pohon akhir: 10 berkas `tests_mem`, jest,
`test_l03_*`, dan alur server nyata.
Dua berkas `tests/test_l03_ln033_fulfillment*.py` di server uji sendiri: 20 lulus. Pemilihan datanya dibetulkan (pemasok pertama ternyata pemasok biaya,
resepnya memakai tahap yang salah); arti ujinya tetap, kecuali galat tombol yang kini tidak tampil lagi sesudah dimuat ulang.
Uji lama yang diubah: bahan di `test_GB_G1A_isi_pesanan_khusus`, `test_G2E_rantai_artikel`, dan uji G1-H kini berharga pokok (tanpa itu Realisasi ditolak);
`test_GB_G2B_status_pindah` memakai alur nyata tutup sisa lalu dibuka lagi.
Penjaga: 27 lulus. Merah di berkas yang tidak disentuh unit ini: `ui_standard`, `qty_dual`, `ref_unlink`, `no_secrets`; `approval_queues` merah karena data HR dan
pemasaran di salinan data audit. Layar dilihat di 1366 dan 390 px.
Belum: `tests_mem` penuh, jest penuh, gate.

## Dampak ke fitur lain
- Nilai PR makloon = bahan + jasa, bisa melewati batas persetujuan. Data lama tidak diubah. PR berjenjang kini menunggu semua tingkatnya; PR lama yang masih menunggu mengikuti aturan yang berlaku sekarang.
- PO yang belum pernah disetujui tetap menunggu walau nilainya diturunkan di bawah batas. Jenjangnya dihitung dari nilai barunya, paling sedikit satu.
- Peta modul perlu ditambah: `od_biaya_service`, `pr_{pisah_service,persetujuan,nilai_makloon}`, `po_persetujuan`, `special_order_{status,tutup_sisa,nilai,beli,permintaan,makloon}.py`,
  `purchasing/{PemasokPesananKhusus,AlasanLebih}.jsx`. Rute makloon barang kini dipakai walau rute utamanya "beli" (`product_route_service.rantai_rute`).

## Keputusan yang diambil
1. Kontrak umum mitra pada rute menang atas kontrak barang itu di mitra lain, kecuali mitra lain itu pemenang sample pesanannya.
2. Biaya belum lengkap → harga jual diisi petugas; harga pokok barang tidak ditulis.
3. Akses "Realisasi" mencakup membuat PR, PO, dan order makloon barang pesanan khusus; menyetujui PR-nya tetap butuh akses menyetujui PR.
4. Membeli lebih boleh dengan alasan, tanpa izin tambahan. PR hasil pemisahan tetap atas nama pembuat asalnya (kendali dua orang tidak berubah).
5. Nilai order makloon boleh melewati PR yang disetujui sampai persen "Kenaikan harga beli yang wajib disetujui", selama jenjangnya sama: biaya rata-rata
   stok bergeser tiap hari dan tidak perlu meminta persetujuan berulang.

## Belum / temuan di luar unit
- **Perlu keputusan:** order makloon yang diketik langsung di Wizard tanpa PR tidak pernah punya persetujuan; tarif yang diisi sesudah order lahir belum
  dinilai ulang. PO yang ditolak saat mengubah isinya menjadi "Ditolak" seluruhnya walau sebagian barangnya sudah diterima (perilaku lama).
- PO yang sudah disetujui dan bernilai di atas batas meminta persetujuan lagi walau hanya catatannya yang diubah (perilaku lama).
- Barang diambil belum dikirim tidak bisa "dikembalikan"; batal barang belum melepas cadangan potong roll; MKO berklaim terbuka menahan tutup sisa.
- PO yang diketik langsung tanpa PR belum tertaut; PO yang dinaikkan di atas PR-nya, dan RFQ untuk PR lama tanpa alasan, belum ditahan (panel memperingatkan
  bila PR-nya berlebih). PR manual jalur makloon ikut dihitung, tetapi ordernya belum tertaut. "Laba nyata" belum memperhitungkan retur.
- Belum punya pelanjut bila server mati: `rfq_service.award_rfq`, "Siap" sesudah terima makloon tanpa QC.
