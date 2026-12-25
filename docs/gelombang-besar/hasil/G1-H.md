# G1-H — Pesanan khusus jalur makloon benar dari sample sampai laba
Dasar temuan: X1-01 s.d. X1-07 dan tinjauan putaran 1 s.d. 6. Status: menunggu tinjauan ulang putaran 7.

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

### Putaran 7
- **PO yang ditolak tidak lagi buntu** (`po_penolakan`). Menolak perubahan mengembalikan PO ke isi yang terakhir disetujui, disimpan utuh saat perubahannya mulai
  menunggu; statusnya dihitung lagi dari barang yang sudah diterima dan alasannya tercatat. PO yang belum pernah disetujui tetapi barangnya telanjur datang
  ditutup sebatas yang diterima: bisa ditagih atau diretur, sisanya tidak diterima lagi. PO lama yang telanjur "Ditolak" punya tombol "Lanjutkan PO ini" dengan
  akibat yang sama; pesan di Tagihan Pemasok menunjuk ke sana.
- **Toleransi harga makloon dihitung dari barisnya sendiri**, bukan dari total PR: baris bertaksiran asal di PR besar tidak lagi tertutup baris lain.
- **HPP perkiraan** (`hpp_perkiraan`), kolom terpisah di Master Produk untuk barang yang belum punya harga pokok. Urutan sumber penilaian: HPP nyata, harga PO atau
  kontrak terakhir, HPP perkiraan, data kurang. Tidak dijurnal, tidak menjadi harga pokok, diberi tanda "perkiraan" di layar. Bisa diisi dari Master Produk, panel
  pesanan khusus, dan Wizard oleh yang boleh mengubah produk dan melihat harga pokok; yang lain membaca siapa yang bisa mengisinya.
- **Ubah produk (`PATCH /products`) menolak isian yang tidak disimpannya**, dengan sebabnya; tidak ada yang tersimpan sebagian.
- **Batas persetujuan mengikuti order makloon** (`makloon_persetujuan`), dengan aturan, jenjang, dan aturan dua orang yang sama dengan PR: order Wizard tanpa PR
  saat lahir, mitra atau tarif yang diisi belakangan, ongkos yang diketik saat terima, bahan yang dikirim melebihi rencana, dan ongkos menurut kontrak yang ternyata
  lebih besar. Melewati batas = order menunggu; bahan tidak bisa dikirim dan hasil tidak bisa diterima, yang sudah berjalan tidak dimundurkan. Ditolak = order baru
  dibatalkan, perubahan dikembalikan. Muncul di Pusat Persetujuan, Persetujuan Saya, dan HP.
- **Kecil:** call-off yang dinaikkan melewati sisa kontrak menunggu persetujuan; rute makloon bukan utama dikenali saat PR direalisasikan; pesan PO, PR, dan tagihan
  tidak lagi memuat kode status mentah.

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
| Sisa PO ditutup lalu ditolak, 60 dari 100 sudah datang | "Ditolak"; tidak bisa ditagih, sisanya tidak bisa diterima | isi 100 kembali, "Diterima sebagian"; 60 ditagih, 40 datang dan ditagih |
| PO baru Rp28 jt ditolak, 60 telanjur diterima | buntu | "Ditutup-kurang"; 60 bisa ditagih, lebih dari itu ditolak |
| PO lama "Ditolak" dengan barang, "Lanjutkan" ditekan 3 kali bersamaan | tidak ada jalan | satu berhasil, dua 409; PO "Diterima sebagian" dan bisa ditagih |
| PR beli Rp700 jt + makloon tertulis Rp400 ribu | order makloon lahir tanpa persetujuan | order ditahan, PR menunggu dengan nilai Rp830,5 jt |
| Order Wizard Rp130,5 jt tanpa PR; dua penyetuju dan pengirim menekan bersamaan | langsung jalan | menunggu; satu persetujuan, bahan baru dicadangkan sesudahnya; pembuat tidak bisa menyetujui sendiri |
| Call-off 90 dari kontrak 100 dinaikkan ke 200 | berlaku | menunggu; ditolak → kembali ke 100 |

**Uji putaran 7.** 64 kasus uji backend baru (5 berkas `test_GB_G1H_{po_ditolak,toleransi_baris,hpp_perkiraan,order_menunggu,calloff_rute}`), semua lulus.
Di kode sebelum putaran ini 58 merah; 4 lainnya menjaga keadaan yang tidak boleh berubah, dan 2 (order lama yang bahannya tanpa harga) lahir dari regresi yang
ditemukan di putaran ini. Butir 1, 2, 4, dan call-off dijalankan di server uji dengan MongoDB asli, termasuk putusan dan kirim yang ditekan bersamaan. Proses yang dimatikan di empat titik saat
menyetujui order Beli + Proses (enam ulangan) selalu diteruskan: satu PO bahan, tanpa kunci tersisa.
Regresi terarah: 64 berkas `tests_mem` dan 36 suite jest lulus; semua uji G1-H diulang di pohon gabungan. `tests_mem` penuh, jest penuh, dan gate belum dijalankan.
Uji lama yang diubah: delapan berkas uji aliran makloon memakai order di atas Rp50 jt, jadi batasnya dinaikkan lebih dulu (`pembantu_batas`), dan bahannya diberi
harga; `test_KPT4a_setara` menghitung satu antrean baru; peta izin layar ditambah satu pintu. Penjaga isian tersembunyi (G2-D) menemukan kalimat galat Realisasi yang dibersihkan
oleh yang tidak melihat nilainya; itu memang ditulis server dan kini dinyatakan di kodenya.
Penjaga terkait hijau. Merah dan bukan dari unit ini: `approval_queues` (pintu HR, registrasi awal, kas), `numeric_bounds`, `qty_dual`, `ui_standard`,
`entity_label`, `ref_unlink`, `no_secrets`, dan `line_scope` (satu dokumen data audit).
Layar dilihat di 1366 dan 390 px: PO ditolak (ditutup, PO lama; yang kembali ke isi lama hanya 1366), kotak HPP di Master Produk, Wizard tanpa HPP, dan order menunggu.

## Dampak ke fitur lain
- Nilai PR makloon = bahan + jasa, bisa melewati batas persetujuan. Data lama tidak diubah. PR berjenjang kini menunggu semua tingkatnya; PR lama yang masih menunggu mengikuti aturan yang berlaku sekarang.
- Order makloon dari Wizard di atas batas PR (bawaan Rp50 jt) kini menunggu persetujuan. Order lama yang sudah berjalan tidak ditahan; nilainya baru diperiksa bila
  mitra, ongkos, atau jumlah bahannya berubah, dan bila bahannya tanpa harga yang dinilai ongkosnya saja. Bahan tanpa harga dari sumber mana pun membuat order
  baru ditolak sampai HPP perkiraannya diisi.
- PO yang belum pernah disetujui tetap menunggu walau nilainya diturunkan di bawah batas. Jenjangnya dihitung dari nilai barunya, paling sedikit satu.
- Peta modul perlu ditambah: `od_biaya_service`, `pr_{pisah_service,persetujuan,nilai_makloon}`, `po_{persetujuan,penolakan}`, `hpp_perkiraan`, `makloon_persetujuan`, `special_order_{status,tutup_sisa,nilai,beli,permintaan,makloon}.py`,
  `purchasing/{PemasokPesananKhusus,AlasanLebih}.jsx`, `purchasing/makloon/MkoPersetujuan.jsx`, `admin/po/POPenolakan.jsx`, `catalog/HargaPokok.jsx`. Rute makloon barang kini dipakai walau rute utamanya "beli" (`product_route_service.rantai_rute`).

## Keputusan yang diambil
1. Kontrak umum mitra pada rute menang atas kontrak barang itu di mitra lain, kecuali mitra lain itu pemenang sample pesanannya.
2. Biaya belum lengkap → harga jual diisi petugas; harga pokok barang tidak ditulis.
3. Akses "Realisasi" mencakup membuat PR, PO, dan order makloon barang pesanan khusus; menyetujui PR-nya tetap butuh akses menyetujui PR.
4. Membeli lebih boleh dengan alasan, tanpa izin tambahan. PR hasil pemisahan tetap atas nama pembuat asalnya (kendali dua orang tidak berubah).
5. Nilai order makloon boleh melewati yang disetujui sampai persen "Kenaikan harga beli yang wajib disetujui" dari nilai barisnya: biaya rata-rata stok bergeser
   tiap hari dan tidak perlu meminta persetujuan berulang.
6. (Integrator, dilaporkan ke pemilik) Menolak perubahan PO = kembali ke isi terakhir yang disetujui.
7. PO lama yang "Ditolak" tetapi sisanya sudah dibeli lewat dokumen lain ditutup sebatas yang diterima, supaya tidak terbeli dua kali. PO lama yang isi lamanya tidak
   bisa disusun persis (nilainya berbeda dari yang dulu disetujui) juga ditutup, bukan ditebak.
8. Selama order makloon menunggu, semua kirim dan terima di order itu ditahan, termasuk langkah yang bahannya sudah di mitra. Salah ketik tidak perlu ditolak dulu:
   langkahnya diulang dengan nilai yang benar dan pengajuannya ditarik sendiri.
9. PO bahan otomatis (mode Beli + Proses) lahir sesudah ordernya disetujui, memakai grade master barang. Sebelumnya PO ini tidak pernah lahir karena gradenya kosong.

## Belum diuji (masuk uji besar)
- `tests_mem` dan jest penuh, gate, dan jalan per peran.
- Proses mati sesudah PO ditolak tersimpan tetapi sebelum jumlah di PR dan janji ke pesanan ikut dihitung ulang (di luar perubahan ini, ketahanan mati pembelian).
- Order lama yang bahannya tanpa harga dan pembersihan kalimat galat Realisasi baru dibuktikan di uji `tests_mem`, belum di server nyata.
- Simpan produk yang punya foto galeri di layar (data audit tidak punya contohnya).

## Belum / temuan di luar unit
- Penerimaan per kiriman hanya ditahan bila ordernya sedang menunggu; ongkos kontrak yang naik sesudah bahan dikirim baru dinilai saat penerimaan akhir.
- Mengubah artikel induk (`PATCH /product-templates`) masih menerima `harga_pokok` lewat API; layar tidak mengirimnya.
- PO yang sudah disetujui dan bernilai di atas batas meminta persetujuan lagi walau hanya catatannya yang diubah (perilaku lama).
- Barang diambil belum dikirim tidak bisa "dikembalikan"; batal barang belum melepas cadangan potong roll; MKO berklaim terbuka menahan tutup sisa.
- PO yang diketik langsung tanpa PR belum tertaut; PO yang dinaikkan di atas PR-nya, dan RFQ untuk PR lama tanpa alasan, belum ditahan (panel memperingatkan
  bila PR-nya berlebih). PR manual jalur makloon ikut dihitung, tetapi ordernya belum tertaut. "Laba nyata" belum memperhitungkan retur.
- Belum punya pelanjut bila server mati: `rfq_service.award_rfq`, "Siap" sesudah terima makloon tanpa QC.
