# Daftar semua fitur dan aktivitas gudang

> **Ditampung, 27 Des 2026.** Hasil pemeriksaan 528 aktivitas gudang di komputer, HP, dan alat pindai, dijalankan di salinan data contoh dengan
> akun petugas gudang, Admin Gudang, QC, MD Quality, dan sopir (56 di antaranya hanya dibaca kodenya). **Belum ada temuan di sini yang
> diperbaiki**; menunggu verifikasi pemilik. Kamera sungguhan, alat pindai fisik, dan printer fisik tidak dicoba.

## Ringkasan

| Kelompok | Aktivitas | Jalan | Ada catatan | Rusak | Belum ada |
|---|---|---|---|---|---|
| Barang masuk | 67 | 49 | 12 | 4 | 2 |
| Mutu dan QC | 37 | 25 | 9 | 2 | 1 |
| Label | 10 | 5 | 2 | 0 | 3 |
| Rak | 13 | 9 | 3 | 0 | 1 |
| Stok | 42 | 27 | 7 | 6 | 2 |
| Opname | 24 | 11 | 8 | 2 | 3 |
| Pindah gudang | 24 | 16 | 5 | 2 | 1 |
| Barang keluar | 33 | 15 | 14 | 1 | 3 |
| Potong | 15 | 6 | 6 | 1 | 2 |
| Cek muat dan surat jalan | 13 | 10 | 3 | 0 | 0 |
| Pengiriman dan sopir | 33 | 23 | 8 | 1 | 1 |
| Keluar bukan penjualan | 13 | 4 | 8 | 0 | 1 |
| Retur | 38 | 21 | 12 | 4 | 1 |
| Makloon, perbaikan, produksi | 30 | 16 | 9 | 2 | 3 |
| Barang BS dan rusak | 5 | 3 | 1 | 1 | 0 |
| Pindai dan RFID | 34 | 21 | 9 | 3 | 1 |
| HP dan sinyal | 14 | 11 | 2 | 1 | 0 |
| Tugas, kabar, absen | 22 | 12 | 7 | 1 | 2 |
| Data gudang dan laporan | 27 | 15 | 10 | 0 | 2 |
| Izin dan pengaturan | 34 | 23 | 8 | 3 | 0 |
| **Jumlah** | **528** | **322** | **143** | **34** | **29** |

## Pola di baliknya

1. **Serah terima tidak sampai ke orangnya.** Kabar dan tugas tidak lahir, atau lahir untuk orang yang tidak berizin mengerjakannya (GD-352, GD-334,
   GD-332, GD-450, GD-392). Ini pola terbanyak.
2. **Pintu samping tanpa persetujuan.** Selisih lewat opname wajib disetujui, tetapi angka yang sama bisa diubah petugas lewat kartu roll, turun ke BS,
   potong sampel, atau hasil makloon (GD-135, GD-091, GD-263, GD-371).
3. **Tidak ada jalan mundur.** Pindaian, potongan, SPK, sesi opname, hitungan kedatangan, dan produksi yang salah tidak bisa dibatalkan petugas
   (GD-223, GD-022, GD-263).
4. **Daftar terpotong tanpa bilang.** Opname satu gudang berhenti di 20.000 roll, HP berhenti di 200, 300, atau 500 (GD-177, GD-397, GD-404, GD-412).
5. **Dua cara untuk satu pekerjaan.** Terima per PO lama dan kedatangan baru; ambil darurat dan pindai. Bercampur keduanya membuat kerja macet.
6. **Roll tanpa tag.** Aturan muat menuntut tag, padahal di data contoh baru 70 dari 46.080 roll bertag (GD-267).

## Yang paling berat

| No | Aktivitas | Yang terjadi | Bukti | Usul |
|---|---|---|---|---|
| GD-004 | Mencegah barang untuk gudang lain dicatat di kedatangan gudang ini | Barang yang secara fisik ada di Jakarta tercatat sebagai stok gudang Rancamalang. Pilihan PO di layar juga tidak menyebut gudang tujuannya. | 27 Des: KSC/GRN-00011 dibuat di gudang Jakarta, tetapi PO KSC/PO-00051 yang tujuannya Rancamalang ikut ditawarkan dan bisa dipilih. 300 yard dihitung di Jakarta, namun 5 roll (RL-46568 s.d. 46572) tercatat berada di gudang Rancamalang Transit. Tidak ada peringatan apa pun. | Tampilkan nama gudang tujuan pada pilihan PO, dan minta keputusan bila berbeda: 'barang memang turun di sini' (gudang PO dialihkan) atau batal. |
| GD-038 | Terima sebagian, sisanya menyusul | Sisa barang yang datang menyusul tidak bisa diterima lewat jalan mana pun. Layar Kedatangan membuat tugas sisa sendiri, cara lama tidak. | 27 Des, dua kali diuji: KSC/PO-00053 (pesan 100, terima 80 yard) dan KSC/PO-00054 (pesan 100, terima 60 yard). PO tertulis 'sebagian', tetapi sisa 20 dan 40 yard tidak punya tugas terima, tidak muncul di Akan datang, dan membuat kedatangan baru untuk PO itu ditolak 'bukan PO terbuka'. Tidak ada kabar ke pembelian. | Sesudah terima sebagian lewat cara lama, buat tugas sisa dan kabari pembeli, sama seperti layar Kedatangan. |
| GD-086 | Mengirim barang retur kembali ke pemasok | Tidak ada yang tahu kain retur sudah berangkat atau masih di gudang; posisinya di layar salah. | 27 Des, layar difoto: begitu disetujui, PRET-00017 tertulis 'Diterima PT Kain Jadi Nusantara' padahal kainnya masih di gudang. Petugas dikabari 'Giliran Anda, kirim barang retur', tetapi tidak ada tombol kirim dan tidak ada tugas di Kotak Kerja. | Retur dari QC mengikuti tahap yang sama dengan retur lain: siap dikirim, dikirim, diterima pemasok. |
| GD-091 | Menurunkan roll ke BS (tetap roll) | Mengubah grade A ke B perlu manajer, tetapi menjadikan BS dan menghapus nilainya cukup petugas gudang. Salah tekan langsung merugikan. | 27 Des: petugas menurunkan RL-15095 (grade A, 49,26 yard, siap jual) ke BS. Nilainya langsung nol dan beban Rp638.410 tercatat di buku tanpa persetujuan siapa pun. Dirancang begitu (petugas punya hak ini). | Minta persetujuan Admin Gudang atau manajer untuk roll siap jual, atau di atas nilai tertentu. |
| GD-135 | Mengubah panjang roll dengan alasan; satuan boleh yard atau meter | Petugas biasa bisa mengubah stok senilai puluhan juta tanpa persetujuan, tanpa batas nilai, dan tanpa kabar ke siapa pun. Padahal selisih yang sama lewat opname wajib disetujui Admin Gudang. Dirancang begitu untuk masa penyesuaian (docs/operasional/MODE_ADAPTASI.md), tetapi tetap berlaku saat masa itu mati | RL-46540 diubah petugas dari 2.550 ke 48,5 yard, lalu ke 900. Keduanya langsung berlaku dan membuat jurnal Rp33,77 juta dan Rp11,5 juta. 44 meter dihitung benar menjadi 48,119 yard | Pasang batas (misalnya di atas 5% atau Rp1 juta) yang menunggu Admin Gudang, dan kabari Admin Gudang tiap ada perubahan. Nilainya jadi pengaturan |
| GD-148 | Menahan misalnya 100 yard suatu barang, lalu melepasnya | Kainnya tidak pernah dipotong, tetapi di sistem jadi dua roll dan yang satu tidak punya label. Tidak ada fitur menggabungkannya lagi, jadi opname pasti selisih | Menahan 100 yard memecah RL-28676 menjadi RL-28676-1 (48,39 yard) dan sisa 2,42 yard. Setelah dilepas tetap dua roll | Tahan roll utuh, atau simpan sebagai pesanan panjang tanpa memecah roll; saat dilepas kembalikan ke roll asal |
| GD-177 | Menghitung gudang besar sekaligus | 2.825 roll terlewat tanpa pemberitahuan. Roll itu tidak akan pernah dinyatakan hilang, dan saat dipindai malah disebut "dari rak lain" (contoh RL-46526) | Sesi "UJI P3 seluruh gudang": gudang Jakarta punya 22.825 roll, yang ikut dihitung hanya 20.000 | Ambil semua roll tanpa batas, atau tolak dan minta opname per area bila terlalu besar; tulis jumlah roll yang ikut |
| GD-187 | Menyetujui selisih barang yang punya nomor roll | Roll yang dikurangi di sistem bukan roll yang hilang di rak; roll yang masih ada bisa tercatat habis | Selisih -3.000 yard disetujui, lalu sistem memilih sendiri 62 roll untuk dikurangi, berurutan dari nomor kecil (RL-28675 dan seterusnya); 61 di antaranya langsung tercatat habis | Untuk barang bernomor roll, arahkan ke opname per roll; opname per barang hanya untuk yang tidak bernomor |
| GD-209 | Gudang asal menerima lagi roll dari transfer yang dibatalkan di jalan | Truk sudah balik tetapi petugas asal tidak bisa menerima, dan orang yang tidak memegang barangnya yang bisa. Hanya Admin Gudang yang bisa menolong | KSC/TRF-00008: petugas Jakarta (asal) ditolak karena lokasi tujuannya Rancamalang; petugas Rancamalang (tujuan) malah bisa menerimanya masuk stok Jakarta | Saat statusnya "kembali", periksa lokasi gudang asal, bukan gudang tujuan |
| GD-225 | Satu tugas: sebagian diambil darurat, sisanya dipindai, lalu dikirim sekaligus | Hanya terjadi bila darurat dan pindai bercampur dalam satu tugas. Pengiriman berhenti di tengah dan petugas tidak bisa memperbaikinya sendiri. Baru lepas sesudah Admin Gudang menutup sisa lalu mengirim bertahap (SJ-00049, SJ-00050). | SO-00062 CLOVERTEA: 123,83 darurat dan RL-33856 dipindai. Kirim ditolak 409 "Roll yang dipindai saat pick tidak cukup", tetapi surat jalan KSC/SJ-00047 telanjur terbit sebagian. Selama penerbitan itu belum tuntas, semua batal surat jalan pesanan ini ditolak. Tidak muncul di layar Posting Gagal. | Periksa kecukupan roll sebelum surat jalan pertama terbit; samakan ambil darurat dengan ambil pindai; tampilkan penerbitan yang macet. |
| GD-263 | Memotong sample dengan panjang jauh melebihi permintaan | Tidak ada peringatan, konfirmasi, atau batas. Batas sample 5 yard hanya diperiksa saat pesanan dibuat, tidak saat dipotong. Salah ketik satu angka langsung mengubah stok dan pesanan, dan potongan tidak bisa dibatalkan. | KSC/SOS-00009 minta 1 yard gratis: petugas mengisi 20 yard dan diterima. Roll RL-30091-1 lahir 20 yard, pesanan berubah jadi 20 yard, tetap gratis. SOS-00007 minta 2 yard, dipotong 5 yard, juga diterima. | Tolak panjang di atas batas sample, dan minta konfirmasi serta alasan bila berbeda dari permintaan. |
| GD-332 | Tahu bahwa ada barang retur yang akan datang dan membuka returnya (alur dua tahap, barang masih di toko) | Alur dua tahap menyala bawaan. Selama barang masih di toko, gudang tidak bisa melihat returnya sama sekali, jadi tidak tahu apa yang akan datang | SRET-00034 dan SRET-00033 disetujui: membuka = 403 "Gudang/QC hanya membuka retur yang barangnya sedang dibawa...", cari di daftar = 0, tidak ada di Kotak Kerja | Tampilkan retur yang sudah disetujui kepada gudang sejak barangnya belum tiba, sebagai "Akan datang" |
| GD-333 | Menerima retur yang dikirim toko langsung ke gudang (paket ekspedisi), alur dua tahap | Barang yang datang di pintu tidak bisa diterima dari layar, kecuali sales lebih dulu mencatat "barang sudah diambil" | Pencatatan "diterima" untuk SRET-00034 berhasil lewat API (SRET-00034/TRM-1), tetapi layar penerima di komputer dan HP harus membuka retur itu dulu dan ditolak 403 | Layar terima retur mencari dari nomor retur atau nomor roll tanpa syarat barang sudah dibawa |
| GD-352 | Mengirim barang retur ke pemasok sesuai kabar "Giliran Anda" | Tugas diberikan kepada orang yang tidak boleh mengerjakannya; berulang di setiap retur ke pemasok | PRET-00011 dan PRET-00017 tampil di Kotak Kerja sebagai "Giliran Anda - Kirim barang retur ke pemasok"; menekan kirim ditolak 403 untuk petugas maupun Admin Gudang (butuh izin menyetujui retur pembelian). Rinciannya sendiri menulis langkah itu milik Pembelian | Pisahkan izin "kirim barang retur" dari "setujui retur" dan berikan ke gudang |
| GD-364 | Mencatat hasil dan bahan yang sebenarnya | Hasil kurang, susut, dan jumlah roll jadi tidak bisa dicatat. Bahan diambil dari roll pilihan sistem, bukan yang benar-benar dipakai, dan tidak bisa dibatalkan | Tombol Selesaikan hanya bertanya ya atau tidak. Hasil selalu sama dengan rencana, selalu satu roll, tanpa rak | Saat selesai, minta roll bahan yang dipindai, panjang tiap roll jadi, susut, grade, dan rak |
| GD-371 | Dicegah saat jumlah hasil jauh lebih besar daripada bahan yang dikirim (salah ketik) | Salah ketik satu angka menambah 252 yard stok dan menutup pesanan | MKO-00009: bahan 148 yard, diketik hasil 400 yard; langsung diterima 200, pesanan makloon menjadi selesai, RL-46561 400 yard masuk karantina. Kelebihan 161,82% hanya tertulis di riwayat; layar terima tidak memperingatkan dan penerimaan ini tidak bisa dibatalkan dari layar gudang | Tahan dan minta konfirmasi beralasan bila hasil melewati bahan + toleransi, sama seperti sisi kirim |
| GD-390 | Hasil perbaikan diperiksa QC lagi sebelum dijual | Roll cacat bisa kembali dijual sebagai grade A tanpa dilihat QC (dirancang begitu: perbaikan dianggap menyelesaikan tahanan QC) | RL-11603 sedang ditahan pemeriksaan acak QC (KSC/INS-00026 berjalan); dikirim lewat KSC/RPR-00010 lalu petugas gudang mengetik grade A: langsung Tersedia, tahanannya dilepas atas nama petugas, SPK QC tetap berjalan | Roll yang asalnya ditahan QC kembali ke tahanan dan SPK periksa ulang terbit sendiri |

## Semua temuan

Nomor di kolom pertama tetap, dipakai saat memutuskan mana yang dikerjakan.

### Barang masuk

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| GD-004 | Mencegah barang untuk gudang lain dicatat di kedatangan gudang ini | Admin Gudang | Rusak, berat | Barang yang secara fisik ada di Jakarta tercatat sebagai stok gudang Rancamalang. Pilihan PO di layar juga tidak menyebut gudang tujuannya. | Tampilkan nama gudang tujuan pada pilihan PO, dan minta keputusan bila berbeda: 'barang memang turun di sini' (gudang PO dialihkan) atau batal. |
| GD-038 | Terima sebagian, sisanya menyusul | Petugas Gudang, Admin Gudang | Rusak, berat | Sisa barang yang datang menyusul tidak bisa diterima lewat jalan mana pun. Layar Kedatangan membuat tugas sisa sendiri, cara lama tidak. | Sesudah terima sebagian lewat cara lama, buat tugas sisa dan kabari pembeli, sama seperti layar Kedatangan. |
| GD-006 | Petugas gudang melanjutkan kedatangan yang masih draf atau sedang diperiksa | Petugas Gudang | Rusak, sedang | Petugas mengira aplikasinya rusak dan kedatangan berhenti sampai Admin Gudang membukanya. | Tampilkan foto dan tombol tambah foto/isi manual untuk petugas, dan tulisan 'Menunggu Admin Gudang memeriksa surat jalan'. |
| GD-063 | Barang kurang pada penerimaan yang dimulai dengan jumlah saja (tanpa roll) | Petugas gudang | Rusak, sedang | Tidak ada tombol "Barang kurang, minta keputusan" pada bentuk ini, jadi petugas tidak bisa menutup atau melaporkan kekurangannya dari HP. Harus lewat komputer. | Tampilkan tombol "Barang kurang, minta keputusan" juga pada penerimaan jumlah saja. |
| GD-022 | Kembali dari menghitung ke pemeriksaan surat jalan (salah nomor SJ atau salah PO) | Admin Gudang | Belum ada, sedang | Salah pasang PO yang baru ketahuan di tengah hitungan 50 roll berarti menghitung ulang 50 roll. | Izinkan Admin Gudang membetulkan nomor SJ dan pasangan PO saat menghitung, tanpa menghapus roll, dengan alasan tercatat. |
| GD-067 | Mencatat barang datang dari pemasok tanpa PO terbuka | Petugas gudang | Belum ada, sedang | Barang datang yang PO-nya sudah ditutup atau belum dibuat tidak bisa dicatat dari HP; petugas harus menghubungi kantor. | Tambah pilihan "pengirim lain" yang masuk ke Meja Gudang untuk diputuskan. |
| GD-005 | Tambah, ganti, atau buang halaman foto sesudah kedatangan dibuat | Petugas Gudang, Admin Gudang | Jalan, ada catatan, sedang | Layar pembuatan menulis 'foto boleh menyusul', padahal sesudah itu tidak ada tombol tambah foto di komputer. Sesudah penghitungan dimulai, foto tambahan ditolak sama sekali (termasuk di HP). | Beri tombol 'Tambah halaman' dan 'Buang halaman ini' di panel foto; izinkan melampirkan foto tambahan sampai kedatangan ditutup. |
| GD-018 | Hitung buta (angka surat jalan tidak terlihat petugas) | Petugas Gudang | Jalan, ada catatan, sedang | Belum menyeluruh; rinciannya disampaikan terpisah. | Tutup sampai tuntas. |
| GD-034 | Klaim ke pemasok karena barang kurang dari surat jalan | Admin Gudang, Manajer | Jalan, ada catatan, sedang | Klaim hanya berupa tanda. Pembelian harus menulis sendiri surat klaim atau memotong tagihannya. | Buatkan draf surat klaim atau nota debit dari pilihan 'klaim', berisi nomor surat jalan, foto, dan selisihnya. |
| GD-045 | Mencatat barang masuk tanpa PO, mengubah draf, dan membatalkan draf | Petugas Gudang, Admin Gudang | Jalan, ada catatan, sedang | Sesudah masa adaptasi selesai tidak ada cara mencatat barang yang datang tanpa PO (sampel, titipan, bonus pemasok) selain membuat PO atau opname. | Putuskan: barang tanpa PO selalu lewat PO susulan, atau sediakan pintu dengan persetujuan manajer. |
| GD-047 | Surat jalan yang sama dipakai dua kali di barang masuk manual | Petugas Gudang, Admin Gudang | Jalan, ada catatan, sedang | Barang yang sama bisa tercatat dua kali sebagai stok. | Ingatkan bila nomor surat jalan dan pemasoknya sudah pernah dicatat. |
| GD-012 | Hitung roll satu per satu (panjang, berat, lot, grade, satuan yard atau meter) | Petugas Gudang, Admin Gudang | Jalan, ada catatan, ringan | Salah ketik jauh (kelebihan angka) tidak diingatkan saat mengetik, baru ketahuan di akhir sebagai 'lebih dari PO'. Roll yang salah tidak bisa diperbaiki, harus dihapus lalu diisi ulang. | Ingatkan bila panjang satu roll jauh di luar kebiasaan barang itu; beri tombol ubah pada roll yang sudah dihitung. |
| GD-019 | Selesai hitung lalu melihat selisih (kurang, lebih, jumlah roll beda, packing list beda, barang tidak ada di surat jalan) | Petugas Gudang, Admin Gudang | Jalan, ada catatan, ringan | Pesan galat masih memuat kata program berbahasa Inggris yang tidak dimengerti petugas. | Ganti kode dengan kata biasa ('baris 2 kurang dari surat jalan'). |
| GD-041 | Pesan galat saat menerima | Petugas Gudang, Admin Gudang | Jalan, ada catatan, ringan | Petugas tidak mengerti pesannya dan tidak tahu harus berbuat apa. | Ganti dengan kalimat biasa, misalnya 'Isi panjang roll dulu'. |
| GD-042 | Tag RFID pada roll yang baru diterima | Petugas Gudang, Admin Gudang | Jalan, ada catatan, ringan | Dua cara terima menghasilkan roll dengan keadaan tag berbeda, sehingga ada roll yang terlewat saat memakai pindai RFID. | Samakan: setiap roll baru langsung diberi kode tag. |
| GD-052 | Setujui nilai dan jurnal pendaftaran | Keuangan | Jalan, ada catatan, ringan | Penyetuju melihat pesan 'tidak ditemukan' untuk dokumen yang jelas ada di daftarnya. | Pakai PT dokumen secara otomatis saat dibuka dari daftar semua PT, atau tulis 'Pilih PT Cipta Sandang dulu'. |
| GD-055 | Menutup laporan roll salah dan roll rusak | Admin Gudang | Jalan, ada catatan, ringan | Pesannya memakai kata exception dan tidak mengarahkan ke pilihan yang benar. | Tulis: Roll ini sudah diterima, tutup laporannya dengan catatan. |
| GD-061 | Mengubah grade atau membatalkan satu roll yang salah | Petugas gudang | Jalan, ada catatan, ringan | Di HP panjang roll yang salah ketik tidak bisa diperbaiki, hanya "Batalkan roll ini" lalu diketik ulang. Di komputer panjangnya bisa langsung dibetulkan. | Tambah "Ubah panjang" di daftar roll penerimaan HP. |

### Mutu dan QC

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| GD-086 | Mengirim barang retur kembali ke pemasok | Petugas Gudang, Admin Gudang | Rusak, berat | Tidak ada yang tahu kain retur sudah berangkat atau masih di gudang; posisinya di layar salah. | Retur dari QC mengikuti tahap yang sama dengan retur lain: siap dikirim, dikirim, diterima pemasok. |
| GD-091 | Menurunkan roll ke BS (tetap roll) | Petugas Gudang, Admin Gudang | Jalan, ada catatan, berat | Mengubah grade A ke B perlu manajer, tetapi menjadikan BS dan menghapus nilainya cukup petugas gudang. Salah tekan langsung merugikan. | Minta persetujuan Admin Gudang atau manajer untuk roll siap jual, atau di atas nilai tertentu. |
| GD-069 | QC memutuskan barang tertahan yang tidak punya SPK terbuka | QC | Rusak, sedang | Pemeriksa mutu tidak bisa menyelesaikan pekerjaan utamanya di layar ini, harus meminta orang gudang atau membuat SPK 4 titik. Terkena juga: roll yang dilepas MD Quality sesudah SPK-nya selesai. | Beri QC hak membaca cara periksa dan daftar roll tugas QC. |
| GD-079 | Membatalkan SPK yang salah dibuat | QC, Admin Gudang | Belum ada, sedang | Satu salah pindai menahan kain siap jual sampai seseorang memeriksanya sungguhan. | Tambah 'Batalkan SPK' dengan alasan untuk SPK yang belum diisi, dan lepaskan rollnya. |
| GD-070 | Mengatur cara periksa: semua roll, sampling, atau tanpa wajib periksa | Petugas Gudang, Admin Gudang | Jalan, ada catatan, sedang | Yang mengatur ketatnya pemeriksaan orang gudang, bukan bagian mutu. | Pindahkan hak ini ke QC dan Admin Gudang. |
| GD-074 | Melepas roll yang ditahan | MD Quality | Jalan, ada catatan, sedang | Roll yang sudah dinyatakan boleh dipakai tetap tertahan sampai ada keputusan kedua di antrean QC, dan QC sendiri tidak bisa memutuskannya di sana. | Saat dilepas, tawarkan 'langsung jadi stok' atau buka lagi SPK-nya. |
| GD-087 | Melihat roll mana yang harus dikembalikan | Petugas Gudang, Admin Gudang | Jalan, ada catatan, sedang | Petugas tidak tahu roll mana yang diambil untuk retur, dan kondisinya tertulis baik. | Tulis nomor roll dan kondisi 'ditolak QC' di retur yang dibuat otomatis. |
| GD-101 | Handfeel "tidak bisa diterima" | MD Quality | Jalan, ada catatan, sedang | Dirancang begitu: pengaturan "Bila handfeel beda dari sample disetujui" bawaannya hanya memperingatkan, dan itu berlaku juga untuk pilihan "tidak bisa diterima". | Pilihan "tidak bisa diterima" sebaiknya selalu menahan roll; "beda" boleh hanya memperingatkan. |
| GD-081 | Membuat SPK inspeksi sendiri untuk retur, barang pengganti, atau pesanan | Admin Gudang | Jalan, ada catatan, ringan | Peran QC tidak bisa membuat SPK jenis ini sendiri; lihat PENERIMAAN_OCR_DAN_QC.md. | Lihat catatan di berkas itu. |
| GD-083 | Menahan dan melepas roll stok yang dicurigai cacat | Petugas Gudang menahan, Admin Gudang melepas | Jalan, ada catatan, ringan | QC yang melihat noda pada kain di rak tidak bisa langsung menahannya; harus lewat cek acak. | Beri QC hak menahan roll. |
| GD-088 | Layar Retur ke Supplier untuk petugas gudang | Petugas Gudang, Admin Gudang | Jalan, ada catatan, ringan | Pilihan grade di layar itu bisa kosong untuk petugas. | Izinkan petugas membaca daftar grade. |
| GD-096 | MD Quality menemukan barang datang yang menunggu warna dan handfeel | MD Quality | Jalan, ada catatan, ringan | Lihat PENERIMAAN_OCR_DAN_QC.md (Q3): SPK baru lahir tanpa petugas dan tanpa kabar. | Lihat berkas tersebut. |

### Label

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| GD-106 | Cetak label langsung sesudah selesai menghitung kedatangan | Petugas Gudang, Admin Gudang | Belum ada, sedang | Langkah tambahan di setiap kedatangan; label mudah lupa dicetak. | Tambah tombol 'Cetak label roll ini' di kedatangan yang sudah dihitung. |
| GD-112 | Menukar kembali label dua roll yang terbalik | Petugas Gudang | Belum ada, sedang | Bila dua roll beda barang tertukar labelnya, tidak ada cara membetulkannya selain mencetak ulang satu per satu | Tambah "Label tertukar": pindai kedua roll, lalu cetak ulang keduanya sekaligus |
| GD-113 | Mencetak label atau kode pindai untuk rak | Admin Gudang | Belum ada, sedang | Rak baru tidak bisa diberi label dari aplikasi | Tambah cetak label rak dari Susunan gudang, per rak atau per zona |
| GD-110 | Melihat roll yang sudah dan belum bertag | Petugas Gudang, Admin Gudang | Jalan, ada catatan, ringan | Jumlah sesungguhnya tidak terlihat; petugas tidak tahu berapa roll lagi yang harus ditempeli tag. | Tampilkan jumlah sesungguhnya dari server. |
| GD-114 | Mendaftarkan roll yang tidak bernomor atau labelnya hilang | Petugas Gudang | Jalan, ada catatan, ringan | Di luar opname tidak ada jalan untuk petugas; "Tambah stok" hanya untuk yang boleh membuat barang | Tambah "Roll tanpa nomor" yang membuat usulan dan disetujui Admin Gudang |

### Rak

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| GD-121 | Perintah simpan lahir sendiri sesudah lolos pemeriksaan | Petugas Gudang, Admin Gudang | Jalan, ada catatan, sedang | Kain bisa dikirim ke gedung yang salah bila petugas tidak memeriksa tujuannya. | Isi aturan simpan tiap gudang (Woven, Knitting, Printing), lalu jangan pilih gudang yang jenis kainnya berbeda. |
| GD-118 | Mengunci satu rak sementara (rusak, dibersihkan, dipakai proyek) | Admin Gudang | Belum ada, ringan | Sistem masih menyarankan rak yang sedang tidak bisa dipakai. | Tambah tanda 'jangan dipakai' per rak dengan alasan dan tanggal selesai. |
| GD-117 | Rak khusus karantina | Petugas Gudang, Admin Gudang | Jalan, ada catatan, ringan | Kain siap jual tercampur dengan kain yang sedang ditahan. | Ingatkan bila roll bagus ditaruh di rak karantina. |
| GD-120 | Isi rak, kepadatan, dan batas isi rak | Petugas Gudang, Admin Gudang | Jalan, ada catatan, ringan | Rak tanpa kapasitas dianggap tidak ada batasnya, jadi peringatan rak penuh tidak pernah muncul di gudang itu. | Isi kapasitas rak Rancamalang; layar bisa menawarkan pengisian sekaligus. |

### Stok

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| GD-148 | Menahan misalnya 100 yard suatu barang, lalu melepasnya | Petugas Gudang | Rusak, berat | Kainnya tidak pernah dipotong, tetapi di sistem jadi dua roll dan yang satu tidak punya label. Tidak ada fitur menggabungkannya lagi, jadi opname pasti selisih | Tahan roll utuh, atau simpan sebagai pesanan panjang tanpa memecah roll; saat dilepas kembalikan ke roll asal |
| GD-135 | Mengubah panjang roll dengan alasan; satuan boleh yard atau meter | Petugas Gudang | Jalan, ada catatan, berat | Petugas biasa bisa mengubah stok senilai puluhan juta tanpa persetujuan, tanpa batas nilai, dan tanpa kabar ke siapa pun. Padahal selisih yang sama lewat opname wajib disetujui Admin Gudang. Dirancang begitu untuk masa penyesuaian (docs/operasional/MODE_ADAPTASI.md), tetapi tetap berlaku saat masa itu mati | Pasang batas (misalnya di atas 5% atau Rp1 juta) yang menunggu Admin Gudang, dan kabari Admin Gudang tiap ada perubahan. Nilainya jadi pengaturan |
| GD-136 | Berat kg ikut berubah saat panjang diubah, atau diisi sendiri | Petugas Gudang | Rusak, sedang | Berat roll jadi salah setelah panjang dikoreksi, dan berat yang salah timbang tidak bisa dibetulkan dari mana pun | Tambah isian berat, dan tawarkan hitungan berat baru menurut perbandingan panjangnya |
| GD-141 | Mengunduh saldo stok ke Excel atau CSV dari layar | Petugas Gudang, Admin Gudang | Rusak, sedang | Nama barang, SKU, gudang, dan satuan tidak ada di berkas, jadi angkanya tidak bisa dibaca. Harus membuat ulang lewat Pusat Export dan memilih kolomnya sendiri | Masukkan SKU, nama barang, gudang, satuan, dan nama PT ke kolom bawaan |
| GD-142 | Mengunduh daftar roll ke Excel | Petugas Gudang, Admin Gudang | Rusak, sedang | Daftar roll tanpa nama barang dan letaknya. CSV memakai kolom tersendiri dari layar (dibaca, belum dibuka). Excel juga tidak mengikuti saringan warna, grade, status, dan rak; layar memberi tahu hal ini | Tambah SKU, nama barang, gudang, dan rak ke kolom bawaan |
| GD-147 | Melihat stok per keadaan: tersedia, dipesan, ditahan, diproses, di makloon, di jalan, karantina | Petugas Gudang, Admin Gudang | Rusak, sedang | Barang yang akan datang dari PO tidak dihitung bila PT dan gudang tujuannya belum pernah punya stok barang itu. Dua layar bersebelahan memberi jawaban berbeda untuk janji ke pelanggan | Pakai satu hitungan barang akan datang untuk kedua layar |
| GD-153 | Menyimpan roll untuk pelanggan tertentu | Petugas Gudang | Rusak, sedang | Tombolnya ada tetapi tidak pernah bisa dipakai oleh petugas maupun Admin Gudang | Beri daftar pelanggan ringkas khusus untuk mematok, atau sembunyikan tombolnya |
| GD-152 | Menahan semua roll dalam satu lot sekaligus | Admin Gudang | Belum ada, sedang | Status lot hanya keterangan, tidak menahan penjualan (tertulis di layar; dirancang begitu). Namun petunjuk pengaturannya berkata "Karantina: stok belum bisa dijual". Kalau satu lot bermasalah, rollnya harus ditahan satu per satu | Tambah pilihan "tahan juga semua rollnya" dan betulkan petunjuk pengaturan |
| GD-167 | Petugas mengubah ukuran roll atau menurunkan ke BS tanpa persetujuan | Petugas gudang | Jalan, ada catatan, sedang | Sama dengan GD-135. Pada opname, selisih sekecil apa pun menunggu Admin Gudang, tetapi lewat kartu roll petugas yang sama bisa mengubah stok sendirian. Hanya tercatat di riwayat. | Putuskan batasnya: misalnya selisih di atas angka tertentu dan penurunan ke BS menunggu Admin Gudang. |
| GD-144 | Mengurutkan daftar menurut panjang, umur, atau rak dengan menekan judul kolom | Petugas Gudang, Admin Gudang | Belum ada, ringan | Tidak bisa mencari roll terpendek atau terlama dari layar | Aktifkan urut per kolom untuk panjang, tanggal masuk, dan rak |
| GD-129 | Mencari lewat kotak "Cari SKU, produk, lot, atau nomor roll" | Petugas Gudang, Admin Gudang | Jalan, ada catatan, ringan | Petunjuk di kotak cari menjanjikan lot dan nomor roll, tetapi mengetik nomor roll di tab ini selalu kosong | Cari juga ke lot dan nomor roll, atau ubah tulisan petunjuknya dan arahkan ke tab Roll |
| GD-143 | Mengunduh empat daftar itu ke Excel atau CSV | Petugas Gudang, Admin Gudang | Jalan, ada catatan, ringan | Unduhan transfer tidak berisi gudang asal, gudang tujuan, dan barangnya | Tambah gudang asal, gudang tujuan, dan jumlah roll |
| GD-154 | Membedakan "Tahan" dan "Patok" | Petugas Gudang, Admin Gudang | Jalan, ada catatan, ringan | Dua hal berbeda memakai kata yang sama | Judulnya "Patok roll untuk pelanggan" |
| GD-157 | Melihat dan mencetak label semua roll dalam lot besar | Petugas Gudang, Admin Gudang | Jalan, ada catatan, ringan | 128 roll tidak tampil dan tidak ikut "Label ... roll"; tombol itu mencetak 500, bukan 628 | Bagi per halaman dan sebut jumlah sebenarnya |
| GD-162 | Melihat barang yang hampir habis | Petugas Gudang, Admin Gudang | Jalan, ada catatan, ringan | Barang yang sudah habis (0) tidak ikut terhitung, dan batasnya tidak mengikuti titik pesan barang. Dirancang begitu (K-04) | Tampilkan "habis" di sebelah "rendah", dan pakai titik pesan barang bila ada |

### Opname

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| GD-177 | Menghitung gudang besar sekaligus | Petugas Gudang, Admin Gudang | Rusak, berat | 2.825 roll terlewat tanpa pemberitahuan. Roll itu tidak akan pernah dinyatakan hilang, dan saat dipindai malah disebut "dari rak lain" (contoh RL-46526) | Ambil semua roll tanpa batas, atau tolak dan minta opname per area bila terlalu besar; tulis jumlah roll yang ikut |
| GD-186 | Memindai di layar saat gudang berisi puluhan ribu roll | Petugas Gudang | Rusak, berat | Sama dengan GD-177. Tidak mungkin dipakai menghitung ribuan roll | Muat per halaman, simpan pindaian di belakang layar, dan jangan muat ulang seluruh daftar tiap pindaian |
| GD-187 | Menyetujui selisih barang yang punya nomor roll | Admin Gudang | Jalan, ada catatan, berat | Roll yang dikurangi di sistem bukan roll yang hilang di rak; roll yang masih ada bisa tercatat habis | Untuk barang bernomor roll, arahkan ke opname per roll; opname per barang hanya untuk yang tidak bernomor |
| GD-178 | Membatalkan opname yang salah buat, atau mengeluarkan barang yang salah masuk | Petugas Gudang, Admin Gudang | Belum ada, sedang | Sesi salah buat menggantung selamanya; barang yang salah ditambah harus tetap dihitung | Tambah "Batalkan opname" (dengan alasan) dan "Keluarkan barang ini" selama belum dikirim |
| GD-180 | Menghitung tanpa melihat angka sistem | Petugas Gudang | Belum ada, sedang | Penghitung bisa menyalin angka sistem tanpa benar-benar menghitung | Tambah pengaturan "sembunyikan angka sistem saat opname" untuk layar, HP, dan lembar cetak |
| GD-183 | Menjadwalkan opname, menunjuk petugas, dan memberi tenggat | Admin Gudang | Belum ada, sedang | Opname rutin bergantung ingatan orang | Tambah jadwal berulang per area dengan petugas dan tenggat |
| GD-179 | Membetulkan salah ketik panjang atau salah pindai | Petugas Gudang | Jalan, ada catatan, sedang | Penghitung tidak bisa membetulkan sendiri. Hasilnya harus dikirim dulu lalu dibuka ulang Admin Gudang, atau salahnya ikut masuk stok | Beri tombol "Ubah" dan "Hapus pindaian" pada roll yang sudah dipindai selama sesi masih terbuka |
| GD-181 | Mencatat roll yang ditemukan di lantai atau tanpa rak | Petugas Gudang | Jalan, ada catatan, sedang | Rak wajib dipilih, lalu rollnya tercatat pindah ke rak itu walau sebenarnya di lantai. Ribuan roll memang belum punya rak | Tambah pilihan "Di lantai / tanpa rak" |
| GD-188 | Orang yang sama membuat, menghitung, mengirim, dan menyetujui | Admin Gudang | Jalan, ada catatan, sedang | Dirancang begitu: aturan dua orang bawaannya mati (KF-T6) dan bisa dinyalakan per PT | Sarankan pemilik menyalakan aturan dua orang untuk opname, minimal di atas nilai tertentu |
| GD-182 | Mengisi alasan saat menyetujui | Admin Gudang | Jalan, ada catatan, ringan | Tulisan di layar tidak sama dengan aturannya | Tulis "wajib" untuk opname per roll |
| GD-184 | Mencetak laporan opname per barang dan per roll | Petugas Gudang, Admin Gudang | Jalan, ada catatan, ringan | Pada tabel "Hasil per PT" nama PT terpotong huruf demi huruf dan tabelnya sedikit melewati tepi kertas | Lebarkan kolom PT dan ringkas judul kolom lain |
| GD-185 | Mencetak lembar hitung kosong untuk gudang besar | Petugas Gudang, Admin Gudang | Jalan, ada catatan, ringan | Tidak ada kolom rak pada lembar, jadi tidak bisa dipakai berkeliling; lembarnya juga menampilkan angka sistem | Buat lembar hitung tersendiri, urut per rak, tanpa angka sistem |
| GD-193 | Mengisi opname per barang (jumlah saja) | Petugas gudang | Jalan, ada catatan, ringan | Sesi per barang tidak punya layar HP. | Buat isian jumlah sederhana di HP, atau tulis di kartunya "isi di komputer". |

### Pindah gudang

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| GD-209 | Gudang asal menerima lagi roll dari transfer yang dibatalkan di jalan | Petugas Gudang | Rusak, berat | Truk sudah balik tetapi petugas asal tidak bisa menerima, dan orang yang tidak memegang barangnya yang bisa. Hanya Admin Gudang yang bisa menolong | Saat statusnya "kembali", periksa lokasi gudang asal, bukan gudang tujuan |
| GD-216 | Mencatat roll yang tidak tiba atau salah pindai | Petugas gudang | Rusak, sedang | Catatan tidak tiba tidak tertutup saat rollnya akhirnya diterima. Setiap salah pindai menjadi masalah permanen di dokumen dan ditulis sebagai "tidak tiba". Di HP tidak ada tombol menyelesaikannya. | Tutup otomatis catatan "tidak tiba" saat rollnya diterima, beri tulisan berbeda untuk salah pindai, dan sediakan tombol Selesaikan di HP. |
| GD-197 | Memindahkan roll QC gagal atau ditahan ke gudang retur di lokasi lain | Petugas Gudang, Admin Gudang | Belum ada, sedang | Roll bermasalah tidak punya jalan resmi untuk pindah lokasi, padahal gudang retur ada di lokasi lain. Orang akan memindahkannya tanpa catatan | Izinkan transfer roll bermasalah ke gudang retur dengan statusnya tetap |
| GD-201 | Memindai tiap roll yang diambil sebelum diberangkatkan | Petugas Gudang | Jalan, ada catatan, sedang | Hasil pindaian di HP tidak disimpan, jadi tidak ada bukti roll mana yang benar-benar dimuat. Roll keliru baru ketahuan di gudang tujuan | Simpan pindaian muat, dan keluarkan roll yang tidak dipindai dari kiriman |
| GD-204 | Roll benar-benar hilang di jalan | Admin Gudang | Jalan, ada catatan, sedang | Roll yang hilang harus dicatat kembali di gudang asal dulu, baru dikeluarkan lewat opname. Dirancang begitu (menunggu keputusan keuangan, DEC-13), tetapi langkahnya tidak dijelaskan di layar | Tambah pilihan "Hilang di jalan" yang membuat usulan penghapusan |
| GD-208 | Memindahkan stok biasa antar gedung di satu lokasi | Petugas Gudang | Jalan, ada catatan, sedang | Menu ini hanya menerima roll yang baru lewat pemeriksaan penerimaan. Pesannya memakai istilah dalam dan tidak menunjukkan bahwa stok biasa dipindah lewat Transfer | Tulis: "Roll ini sudah jadi stok; pindahkan lewat Transfer", dengan tombol ke sana |
| GD-212 | Nomor surat berurutan | Petugas Gudang, Admin Gudang | Jalan, ada catatan, ringan | Percobaan yang gagal ikut memakan nomor, sehingga ada nomor bolong yang harus dijelaskan saat diperiksa | Ambil nomor setelah semua pemeriksaan lolos |
| GD-217 | Membatalkan transfer, mencetak surat jalan transfer, mencatat roll rusak saat tiba | Petugas gudang | Jalan, ada catatan, ringan | Ketiganya tidak ada di layar HP. Petugas di dermaga harus ke komputer. | Tambah pilihan "Rusak" saat menerima roll di HP; cetak dan batal boleh tetap di komputer. |

### Barang keluar

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| GD-225 | Satu tugas: sebagian diambil darurat, sisanya dipindai, lalu dikirim sekaligus | Petugas gudang, Admin Gudang | Rusak, berat | Hanya terjadi bila darurat dan pindai bercampur dalam satu tugas. Pengiriman berhenti di tengah dan petugas tidak bisa memperbaikinya sendiri. Baru lepas sesudah Admin Gudang menutup sisa lalu mengirim bertahap (SJ-00049, SJ-00050). | Periksa kecukupan roll sebelum surat jalan pertama terbit; samakan ambil darurat dengan ambil pindai; tampilkan penerbitan yang macet. |
| GD-223 | Membatalkan pindaian karena salah ambil | Petugas gudang | Belum ada, sedang | Roll yang terlanjur dicatat diambil tidak bisa dilepas satu per satu. | Tombol "Batalkan pindaian" per roll sebelum surat jalan terbit, dengan alasan. |
| GD-235 | Mengganti roll yang tertimbun atau tidak ketemu dengan roll lain yang sama | Petugas gudang, Admin Gudang | Belum ada, sedang | Petugas harus melapor kendala walaupun ada roll setara di sebelahnya. | Izinkan tukar ke roll barang, lot, dan panjang setara, dengan alasan dan jejak. |
| GD-241 | Membatalkan roll yang terlanjur ditandai diambil | Petugas gudang | Belum ada, sedang | Sama dengan GD-223. Salah ketuk atau salah ambil tidak bisa dikembalikan sendiri. Jalan yang ada hanya melapor kendala dan menunggu Admin Gudang, atau mengganti rollnya. | Tambah "Batal ambil" pada tab Sudah selama barang belum dicek muat. |
| GD-224 | Mencatat jumlah tanpa memindai roll | Admin Gudang | Jalan, ada catatan, sedang | Pada SO-00062, daftar ambil tetap menulis "belum diambil" dan cek muat tidak memuat rollnya. | Wajib pilih nomor roll juga pada ambil darurat. |
| GD-230 | Admin Gudang memutuskan: cukup yang ada, ambil lagi, atau jumlah lain | Admin Gudang | Jalan, ada catatan, sedang | Sales tidak diberi tahu bahwa jumlah dan nilai pesanan pelanggannya berubah. | Kirim pemberitahuan ke sales pemilik pesanan setiap putusan mengubah jumlah. |
| GD-231 | Mengurangi jumlah saat roll cadangan tidak pas dengan angka barunya | Admin Gudang | Jalan, ada catatan, sedang | Satu masalah perlu dua kali laporan dan putusan. | Tawarkan angka yang pas dengan roll yang tersisa saat memutuskan. |
| GD-232 | Menutup tugas yang barangnya tidak ada sama sekali (0 diambil) | Admin Gudang | Jalan, ada catatan, sedang | Tidak ada petunjuk bahwa pesanan harus dibatalkan atau diubah oleh sales. | Tambah pilihan "Barang tidak ada, teruskan ke sales". |
| GD-236 | Menahan roll yang sudah dipesan atau diambil karena cacat | Admin Gudang | Jalan, ada catatan, sedang | Aturan tombol Tahan memang begitu. Ganti roll dan izin kirim sesudah penolakan QC/MD Quality ada di kode, tetapi tidak sempat dijalankan. | Izinkan menahan roll yang sudah dipesan, lalu langsung tawarkan roll pengganti. |
| GD-243 | Cek muat untuk roll yang belum bertag RFID | Petugas gudang | Jalan, ada catatan, sedang | Sama dengan GD-267. Dirancang begitu: roll tanpa tag hanya boleh diloloskan Admin Gudang. Tetapi bila printer label mati (di data contoh mati sejak awal), setiap muatan berhenti sampai Admin Gudang menandai rollnya satu per satu. | Beri kabar otomatis ke Admin Gudang saat petugas menekan roll tanpa tag, atau izinkan petugas dengan foto roll. |
| GD-244 | Cek muat untuk roll yang sudah bertag RFID lewat kamera HP | Petugas gudang | Jalan, ada catatan, sedang | Dirancang begitu: buktinya harus dari alat RFID. Gudang tanpa alat genggam atau gerbang tidak bisa menyelesaikan cek muat dari HP dan selalu butuh persetujuan Admin Gudang. | Sediakan pengaturan per gudang: pindai kamera diterima sebagai bukti bila gudang belum punya alat RFID. |
| GD-249 | Mencatat perjalanan kendaraan (km, bensin, tol, parkir) | Petugas gudang | Jalan, ada catatan, sedang | Km pulang yang lebih kecil tidak ditolak, jadi salah ketik tidak ketahuan dan jaraknya 0. Di HP catatan tidak bisa diubah, dihapus, atau dicari. | Tolak km pulang lebih kecil dari km berangkat, dan tambah ubah/cari di HP. |
| GD-220 | Mencetak, mengunduh, atau mengirim surat pengambilan | Petugas gudang, Admin Gudang | Jalan, ada catatan, ringan | Roll yang diambil tanpa pindai tercetak dengan nomor "-", jadi kertasnya tidak menyebut roll mana. | Cetak nomor roll yang dicatat saat ambil darurat. |
| GD-222 | Memindai kode salah: tak dikenal, barang lain, roll bukan untuk pesanan ini, rak salah, atau dipindai dua kali | Petugas gudang | Jalan, ada catatan, ringan | Pesannya memakai istilah teknis (ter-alokasi, bin, izin wms.approve). | Ganti dengan kalimat sederhana dan sebutkan roll mana yang benar. |
| GD-229 | Melaporkan barang kurang, rusak, atau tidak ketemu | Petugas gudang | Jalan, ada catatan, ringan | Laporan kedua untuk tugas yang sama tidak memberi pemberitahuan baru selama yang lama belum dibaca. | Perbarui waktu dan isi pemberitahuan lama. |
| GD-234 | Menahan tugas sampai waktunya, lalu melepas lebih awal | Petugas gudang, Admin Gudang | Jalan, ada catatan, ringan | Pesannya campuran Inggris ("hold", "rilis"). | Tulis "Belum waktunya disiapkan. Tekan Siapkan sekarang". |
| GD-248 | Memilih surat jalan di jendela "Buat pengiriman" di HP | Petugas gudang | Jalan, ada catatan, ringan | Di layar HP nomor terpecah dua baris, nama toko terpotong, dan tulisan kecil sehingga rawan salah centang. | Pakai kartu HP seperti layar lain. |
| GD-250 | Memilih kendaraan dari daftar armada | Petugas gudang | Jalan, ada catatan, ringan | Ada dua daftar kendaraan yang terpisah: satu untuk pengiriman, satu untuk catatan perjalanan. Nomor polisi mudah berbeda tulisannya. | Pakai satu daftar kendaraan. |

### Potong

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| GD-263 | Memotong sample dengan panjang jauh melebihi permintaan | Petugas gudang | Rusak, berat | Tidak ada peringatan, konfirmasi, atau batas. Batas sample 5 yard hanya diperiksa saat pesanan dibuat, tidak saat dipotong. Salah ketik satu angka langsung mengubah stok dan pesanan, dan potongan tidak bisa dibatalkan. | Tolak panjang di atas batas sample, dan minta konfirmasi serta alasan bila berbeda dari permintaan. |
| GD-260 | Membagi satu roll menjadi dua, misalnya karena ada cacat di tengah | Petugas Gudang | Belum ada, sedang | Roll yang dipotong untuk membuang cacat harus dicatat dengan mengubah panjang lama dan membuat roll baru di tempat lain | Tambah "Pecah roll" di Jejak Barang: isi panjang tiap bagian dan grade, lalu cetak label |
| GD-261 | Menyatukan dua roll atau sisa potongan menjadi satu | Petugas Gudang | Belum ada, sedang | Sisa potongan menumpuk sebagai roll sendiri-sendiri, dan roll yang terpecah di sistem tidak bisa dibetulkan | Tambah "Gabung roll" untuk barang, lot, dan grade yang sama |
| GD-252 | Memotong roll sesuai pesanan, mencatat panjang sebenarnya dan susut | Petugas gudang | Jalan, ada catatan, sedang | Lebih 0,2 yard saja ditolak "tambah reservasi dulu", tanpa jalan di layar itu. | Beri batas lebih kecil yang bisa diatur, atau tombol minta tambah. |
| GD-255 | Memotong sample untuk satu tugas | Petugas gudang | Jalan, ada catatan, sedang | Sama dengan GD-263. Panjang tidak dibatasi. SOS-00007 dipesan 2 yard, dipotong 5 yard, diterima tanpa alasan. | Minta alasan bila lebih dari batas yang diatur, dan izin bila jauh lebih. |
| GD-256 | Salah ketik panjang saat memotong sample berbayar | Petugas gudang | Jalan, ada catatan, sedang | Sama dengan GD-263. Uang tertahan dengan benar, tetapi roll sudah tercatat terpotong 25 yard dan tidak ditemukan tombol membatalkan potongan. | Peringatan saat panjang jauh dari pesanan, dan "batalkan potongan" sebelum diserahkan. |
| GD-253 | Hasil potong lebih pendek dari pesanan | Petugas gudang | Jalan, ada catatan, ringan | Selisih kecil perlu laporan dan putusan terpisah. | Tutup otomatis bila selisih di dalam batas yang diatur. |
| GD-262 | Menandai sisa pendek dan menurunkan gradenya otomatis | Petugas Gudang, Admin Gudang | Jalan, ada catatan, ringan | Tidak ada saringan "sisa potongan" di daftar roll, jadi sisa sulit dikumpulkan untuk dijual | Tambah saringan sisa potongan dan panjang di bawah sekian |
| GD-265 | Memotong sebagian roll untuk pesanan | Petugas gudang | Jalan, ada catatan, ringan | HP hanya bertanya "potong?" tanpa memberi tahu bahwa hasilnya kurang 1 kg dari pesanan. Kekurangannya baru ketahuan saat pengambilan macet di 44,55 dari 45,55 kg dan harus diputuskan Admin Gudang. | Saat panjang kurang dari yang dipesan, tulis selisihnya di jendela konfirmasi dan tanya apakah diganti roll lain. |

### Cek muat dan surat jalan

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| GD-267 | Memuat roll tanpa tag RFID | Admin Gudang | Jalan, ada catatan, sedang | Dirancang begitu (W2-REQ-08), tetapi hanya 70 dari 46.080 roll bertag, jadi di data ini hampir setiap kiriman menunggu Admin Gudang. Sesudah batal surat jalan, izinnya diminta lagi. | Keputusan pemilik: selama tag belum merata, terima pindai label sebagai cek muat. |
| GD-275 | Sopir melihat atau mencetak surat jalan yang dibawanya | Sopir | Jalan, ada catatan, ringan | Bila kertasnya hilang di jalan, sopir harus meminta gudang mengirim ulang. | Izinkan sopir melihat surat jalan pada pengiriman yang ditugaskan kepadanya. |
| GD-278 | Melihat surat jalan yang belum dibuatkan pengiriman | Admin Gudang | Jalan, ada catatan, ringan | Label hijau "Dikirim" dipakai untuk barang yang belum punya kendaraan. | Ganti menjadi "Belum diangkut". |

### Pengiriman dan sopir

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| GD-308 | Bekerja tanpa sinyal | Sopir | Rusak, sedang | Pita menjanjikan sesuatu yang tidak terjadi untuk sopir. Sopir di daerah tanpa sinyal bisa mengira penyerahannya sudah tercatat. | Simpan aksi sopir di HP seperti pekerjaan gudang, atau ganti kalimat pita di layar sopir. |
| GD-298 | Memakai kendaraan Armada di catatan BBM dan km | Petugas gudang, Admin Gudang | Jalan, ada catatan, sedang | Ada dua daftar kendaraan terpisah. Pilihan kendaraan di catatan BBM kosong, plat harus diketik. | Pakai satu daftar kendaraan untuk keduanya. |
| GD-293 | Mencatat barang yang tidak lewat gudang | Pembelian, Sales | Belum ada, ringan | Bila dipakai, barang harus dicatat masuk dan keluar gudang walau tidak pernah mampir. | Tanyakan pemilik apakah cara ini dipakai. |
| GD-282 | Memakai truk dan sopir yang sama dua kali di hari yang sama | Admin Gudang | Jalan, ada catatan, ringan | Dirancang begitu (rencana boleh, berangkat dicegah), tetapi tidak ada pemberitahuan. | Tampilkan "truk ini sudah punya perjalanan hari itu". |
| GD-285 | Mengirim lewat ekspedisi dan mengisi nomor resi | Petugas gudang, Admin Gudang | Jalan, ada catatan, ringan | KSC/LG-00012 tersimpan tanpa nama ekspedisi. | Wajibkan nama ekspedisi saat dibuat. |
| GD-296 | Menagih ongkir ke pelanggan | Finance | Jalan, ada catatan, ringan | Dirancang begitu: menunggu konsultan pajak. | Tetapkan setelah jawaban konsultan pajak. |
| GD-297 | Menambah kendaraan dan menandai perawatan | Petugas gudang, Admin Gudang | Jalan, ada catatan, ringan | Plat yang sama ditulis tanpa spasi (B1234UJI) diterima sebagai kendaraan kedua. | Bandingkan plat tanpa spasi. |
| GD-299 | Mencatat km, BBM, tol, dan parkir | Petugas gudang, Admin Gudang | Jalan, ada catatan, ringan | Lewat server, km akhir di bawah km awal diterima (VHL-00014, jarak 0) dan km mundur dari catatan terakhir juga (VHL-00015). HP sudah menolak yang pertama; formulir komputer tidak. | Tolak di server juga; peringatkan bila mundur dari catatan terakhir. |
| GD-300 | Sopir mencatat km dan BBM sendiri | Sopir | Jalan, ada catatan, ringan | Petugas menyalin dari sopir. | Keputusan pemilik: buka izin mencatat untuk sopir. |
| GD-309 | Mengubah kiriman yang bukan tugasnya | Sopir | Jalan, ada catatan, ringan | Tab "Semua" memuat kiriman yang bukan tugas sopir dan memakai layar komputer. | Batasi ke kiriman sopir itu dan pakai kartu HP. |

### Keluar bukan penjualan

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| GD-315 | Mencatat barang keluar untuk keperluan sendiri sesudah masa adaptasi | Petugas gudang, Admin Gudang | Belum ada, sedang | Tidak ada jalan resmi, sehingga stok bisa baru cocok saat opname. | Buat pengeluaran internal permanen dengan alasan dan persetujuan. |
| GD-318 | Menyerahkan barang retur ke pemasok | Manajer, Finance | Jalan, ada catatan, sedang | Sama dengan GD-352. Yang menyerahkan barang (gudang) tidak bisa mencatatnya. Pada retur tanpa alur pemasok, roll keluar buku saat disetujui, tanpa tugas atau pindai gudang. | Buat tugas gudang untuk serah retur; roll keluar buku saat dipindai keluar. |
| GD-319 | Mengirim barang ke gudang lain | Petugas gudang | Jalan, ada catatan, sedang | Sama dengan GD-201. Roll yang salah bisa ikut berangkat tanpa ketahuan sampai diterima. | Wajib pindai roll saat berangkat. |
| GD-321 | Mengirim barang ke PT lain dari sisi gudang | Petugas gudang | Jalan, ada catatan, sedang | Status antar-PT mendahului barangnya: belum bergerak tetapi tertulis terkirim. | Status terkirim hanya berubah saat tugas gudangnya berangkat. |
| GD-317 | Menyusun daftar kirim roll sebelum dimuat | Admin Gudang | Jalan, ada catatan, ringan | Hampir semua roll belum bertag, jadi daftar kirim praktis tidak terpakai; kirim langsung masih bisa. | Izinkan roll tanpa tag dengan pindai label. |
| GD-320 | Menekan tahap yang belum waktunya | Petugas gudang | Jalan, ada catatan, ringan | Pesannya bahasa Inggris: "Invalid status transition: approved → dispatched". | Tulis tahap berikutnya dalam bahasa Indonesia. |
| GD-322 | Melihat permintaan barang dari PT lain | Petugas gudang, Admin Gudang | Jalan, ada catatan, ringan | Gudang baru tahu sesudah tugas pindahnya dibuat. | Tampilkan permintaan yang memakai stok gudangnya, hanya baca. |
| GD-323 | Mengirim barang retur ke Gudang Retur | Petugas gudang, Admin Gudang | Jalan, ada catatan, ringan | Cetak daftar isi hanya ada di HP, tidak di komputer. | Tambah tombol cetak di komputer. |
| GD-324 | Mengajukan, menyetujui, atau menolak penghapusan BS | Petugas gudang, Manajer | Jalan, ada catatan, ringan | Tidak ada cetakan berita acara. Dirancang begitu: dianggap catatan internal. | Tanyakan pemilik apakah perlu kertas bertanda tangan. |

### Retur

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| GD-332 | Tahu bahwa ada barang retur yang akan datang dan membuka returnya (alur dua tahap, barang masih di toko) | Petugas gudang, Admin Gudang | Rusak, berat | Alur dua tahap menyala bawaan. Selama barang masih di toko, gudang tidak bisa melihat returnya sama sekali, jadi tidak tahu apa yang akan datang | Tampilkan retur yang sudah disetujui kepada gudang sejak barangnya belum tiba, sebagai "Akan datang" |
| GD-333 | Menerima retur yang dikirim toko langsung ke gudang (paket ekspedisi), alur dua tahap | Petugas gudang | Rusak, berat | Barang yang datang di pintu tidak bisa diterima dari layar, kecuali sales lebih dulu mencatat "barang sudah diambil" | Layar terima retur mencari dari nomor retur atau nomor roll tanpa syarat barang sudah dibawa |
| GD-352 | Mengirim barang retur ke pemasok sesuai kabar "Giliran Anda" | Petugas gudang, Admin Gudang | Rusak, berat | Tugas diberikan kepada orang yang tidak boleh mengerjakannya; berulang di setiap retur ke pemasok | Pisahkan izin "kirim barang retur" dari "setujui retur" dan berikan ke gudang |
| GD-334 | Mendapat kabar "Jadwalkan jemput barang retur" lalu membukanya | Petugas gudang, Admin Gudang | Rusak, sedang | Kabar menyuruh mengerjakan sesuatu yang tidak bisa dibuka | Tautan kabar membuka rencana kirim dengan jemputannya terpilih, atau izinkan gudang membuka retur itu |
| GD-354 | Barang retur tiba di gudang tetapi pelanggan belum mengajukan retur | Petugas gudang, Admin Gudang | Belum ada, sedang | Barang yang sudah di depan pintu tidak bisa dicatat; harus menunggu sales membuat retur, sementara itu rollnya tidak terlihat di sistem | Beri gudang tombol "Barang retur tanpa surat": pindai roll, foto, simpan sebagai draf, lalu sales melengkapi |
| GD-326 | Menerima kembali sebagian roll dari perbaikan | Petugas gudang | Jalan, ada catatan, sedang | Bila tukang mengembalikan bertahap, roll yang sudah tiba tidak bisa dicatat sampai semuanya datang. | Terima per roll; dokumen selesai setelah roll terakhir. |
| GD-341 | Tahu bahwa ada retur di gudangnya yang harus dikirim ke Rancamalang | Petugas gudang | Jalan, ada catatan, sedang | Petugas yang memegang barang tidak diberi tahu; lihat TUGAS_DAN_AKTIVITAS_GUDANG.md (Jemput/kiriman retur) | Masukkan antrean kiriman retur ke Kotak Kerja petugas |
| GD-346 | Melepas karantina retur alur lama | Admin Gudang | Jalan, ada catatan, sedang | Barang di rak gudang menunggu orang yang tidak ada di gudang | Beri Admin Gudang izin melepas karantina sesuai keputusan QC, atau tampilkan retur itu tetap terbuka bagi gudang |
| GD-353 | Menerima kembali barang yang ditolak pemasok dan menentukan gradenya | Petugas gudang, Admin Gudang | Jalan, ada catatan, sedang | Barang datang di gudang tetapi hanya manager/admin yang bisa mencatatnya | Izin "terima kembali" untuk gudang; grade ditentukan QC |
| GD-356 | Menyerahkan kembali barang ke pelanggan dan surat jalannya | Petugas gudang | Jalan, ada catatan, sedang | Sesudahnya retur itu tidak bisa dibuka gudang lagi (403), posisinya sudah tertulis "Dikembalikan ke pelanggan" padahal suratnya baru menunggu diangkut, dan kolom Gudang Asal di surat kosong | Posisi berubah sesudah barang diterima pelanggan; isi Gudang Asal; biarkan gudang tetap bisa melihat |
| GD-357 | Memberi label baru untuk roll retur yang dipotong menjadi beberapa bagian | Petugas gudang | Jalan, ada catatan, sedang | Potongan berada di rak tanpa label. Label lama RL-23216 di Rancamalang menjawab "Data di luar lokasi tugas Anda"; di Jakarta masih menampilkan 52,13 yard grade A | Sesudah nasib diterapkan, tampilkan "Cetak 3 label"; memindai label lama menunjukkan potongannya |
| GD-361 | Barang cacat yang dikembalikan antar-PT diperiksa sebelum dijual lagi | QC | Jalan, ada catatan, sedang | Kain cacat bisa langsung terjual sebagai grade A oleh PT penerima | Roll yang diretur karena cacat masuk karantina atau ditanya gradenya saat diterima |
| GD-330 | Saringan "Sudah tiba" | Petugas gudang | Jalan, ada catatan, ringan | Kiriman batal tercampur dengan yang sudah tiba. | Pisahkan saringan "Dibatalkan". |
| GD-349 | Melihat klaim ke pemasok yang lahir dari retur pelanggan | Admin Gudang | Jalan, ada catatan, ringan | Gudang yang harus menyiapkan bukti atau barangnya tidak melihat klaim itu | Tampilkan status klaim di rincian retur bagi Admin Gudang |
| GD-351 | Mencegah roll yang sama diretur dua kali | Petugas gudang | Jalan, ada catatan, ringan | Dobel baru ketahuan di meja penyetuju | Peringatkan sejak membuat bila roll sudah ada di pengajuan lain |
| GD-358 | Membuka retur dari kabar di HP | Petugas gudang | Jalan, ada catatan, ringan | Petugas mendarat di daftar panjang dan harus mencari lagi nomor yang tadi diketuk | Kabar langsung membuka kartu retur itu di layar HP |
| GD-362 | Petugas Jakarta menerbitkan tugas pindah untuk barang yang ada di Rancamalang | Petugas gudang | Jalan, ada catatan, ringan | Pembuat tidak bisa memantau pekerjaannya | Tolak sejak awal dengan pesan jelas, atau tetap boleh dilihat pembuatnya |

### Makloon, perbaikan, produksi

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| GD-371 | Dicegah saat jumlah hasil jauh lebih besar daripada bahan yang dikirim (salah ketik) | Petugas gudang | Rusak, berat | Salah ketik satu angka menambah 252 yard stok dan menutup pesanan | Tahan dan minta konfirmasi beralasan bila hasil melewati bahan + toleransi, sama seperti sisi kirim |
| GD-364 | Mencatat hasil dan bahan yang sebenarnya | Petugas Gudang | Belum ada, berat | Hasil kurang, susut, dan jumlah roll jadi tidak bisa dicatat. Bahan diambil dari roll pilihan sistem, bukan yang benar-benar dipakai, dan tidak bisa dibatalkan | Saat selesai, minta roll bahan yang dipindai, panjang tiap roll jadi, susut, grade, dan rak |
| GD-390 | Hasil perbaikan diperiksa QC lagi sebelum dijual | QC | Jalan, ada catatan, berat | Roll cacat bisa kembali dijual sebagai grade A tanpa dilihat QC (dirancang begitu: perbaikan dianggap menyelesaikan tahanan QC) | Roll yang asalnya ditahan QC kembali ke tahanan dan SPK periksa ulang terbit sendiri |
| GD-372 | Memilih grade B atau A1 untuk roll hasil | Petugas gudang | Rusak, sedang | Pilihan grade di jendela "Terima hasil" diabaikan diam-diam. Tertolong hanya bila QC memeriksa ulang | Simpan grade yang dipilih, atau hilangkan pilihannya dan tulis "grade ditentukan QC" |
| GD-387 | Mencetak surat jalan atau perintah kerja untuk roll yang dibawa ke mitra | Petugas gudang | Belum ada, sedang | Kain keluar gudang ke mitra celup tanpa surat, padahal makloon biasa punya | Pakai cetakan surat jalan makloon untuk perbaikan di mitra |
| GD-392 | Pemberitahuan saat perbaikan dibuat, dikirim, selesai | Petugas gudang, QC, Admin Gudang | Belum ada, sedang | Petugas tidak tahu ada roll yang harus dikirim ke bengkel; lihat TUGAS_DAN_AKTIVITAS_GUDANG.md | Kabar dan antrean Kotak Kerja untuk draf (kirim) dan yang di luar (terima) |
| GD-373 | Mencatat sisa bahan yang dikembalikan mitra bersama hasil | Petugas gudang | Jalan, ada catatan, sedang | Stok barang jadi bertambah dengan kain mentah yang belum diproses (dirancang begitu sebagai perilaku lama bila resep tak punya kode sisa) | Bila resep tidak punya kode barang sisa, kembalikan sebagai kode bahan asalnya |
| GD-376 | Memilih cara terima: tombol "Terima hasil" atau "Terima lewat Kedatangan Barang" | Petugas gudang | Jalan, ada catatan, sedang | Petugas yang menekan "Terima hasil" untuk kiriman pertama langsung menutup langkah itu dan membuka klaim kekurangan | Tanyakan "masih ada kiriman berikutnya?" di jendela Terima hasil |
| GD-382 | Menerima kembali bahan dari mitra karena pesanan makloon dibatalkan | Petugas gudang | Jalan, ada catatan, sedang | Barangnya datang ke gudang, tetapi gudang tidak bisa mencatatnya | Izin tersendiri "terima bahan kembali" untuk gudang |
| GD-389 | Menerima sebagian roll dulu bila mitra belum selesai semua | Petugas gudang | Jalan, ada catatan, sedang | Roll yang sudah kembali tidak bisa masuk stok sampai semuanya kembali; petugas terpaksa menunggu atau mengarang angka | Terima per roll, dokumennya selesai saat roll terakhir kembali |
| GD-369 | Menyimpan daftar kirim lalu mencocokkan saat muat dengan alat pindai | Petugas gudang | Jalan, ada catatan, ringan | Roll tanpa tag tidak bisa memakai daftar kirim, sehingga pengecekan muat dilewati tepat untuk roll yang paling perlu dicek (dirancang begitu untuk alat pindai RFID) | Izinkan daftar kirim dengan pindai nomor roll/QR bila tagnya belum ada |
| GD-378 | Petugas mengajukan klaim yang butuh nilai rupiah | Petugas gudang | Jalan, ada catatan, ringan | Petugas diminta menulis angka yang tidak boleh ia lihat | Pakai nilai saran sistem bila pengaju tidak boleh melihat nominal |
| GD-379 | Melihat rekap klaim makloon | Petugas gudang | Jalan, ada catatan, ringan | Tab tampil tetapi isinya kosong untuk gudang | Sembunyikan bagian rekap bagi yang tak berizin |
| GD-385 | Mencegah satu roll ditulis di dua dokumen perbaikan | Admin Gudang, QC | Jalan, ada catatan, ringan | Draf kedua menggantung dan bisa mengirim roll yang baru saja selesai diperbaiki | Tolak atau peringatkan saat membuat, sebut nomor draf yang memegangnya |

### Barang BS dan rusak

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| GD-397 | Mencari dan menghitung barang BS | Petugas gudang | Rusak, sedang | HP hanya mengambil 200 barang pertama, lalu jumlah dan pencariannya memakai 200 itu saja. 336 barang tidak terlihat dan jumlahnya salah. | Pakai pencarian dan jumlah dari server serta tombol "Tampilkan lagi". |
| GD-396 | Melaporkan roll biasa yang rusak total atau hilang | Petugas Gudang | Jalan, ada catatan, sedang | Sama dengan GD-135. Mengubah panjang menjadi 0 menghabiskan roll tanpa persetujuan; tidak ada tombol "Lapor hilang" | Tambah "Lapor hilang" yang menahan roll dan menunggu keputusan Admin Gudang |

### Pindai dan RFID

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| GD-399 | Mengetik nomor roll dengan huruf kecil atau hanya angkanya | Petugas gudang | Rusak, sedang | Pencarian nomor roll membedakan huruf besar dan kecil. Kotak HP sudah memaksa huruf besar di papan ketik layar, jadi terutama terjadi di papan ketik kabel, alat pembaca, dan komputer. Pada opname bisa membuat roll kembar. | Samakan huruf besar/kecil di satu pintu pencarian roll, dan terima angka saja bila hanya satu roll yang cocok. |
| GD-404 | Mencari roll yang belum punya tag dan mencetak labelnya | Petugas gudang | Rusak, sedang | HP hanya memuat 500 roll pertama dan mencari di antara yang 500 itu saja. Pita di atas menyuruh "Persempit dengan pencarian", padahal pencarian tidak menambah data. Petugas bisa mengira rollnya sudah bertag. Cetak juga hanya satu per satu. | Cari di server, bukan di 500 roll yang sudah dimuat. |
| GD-412 | Daftar "roll belum bertag" di alat | Petugas gudang | Rusak, sedang | Sama dengan GD-404. Server mengambil 300 roll pertama dari semua gudang PT baru kemudian menyaring gudang alat, jadi petugas melihat daftar kosong seolah semua roll sudah bertag. | Saring gudang alat dulu, baru batasi jumlahnya. |
| GD-401 | Memindai roll yang ada di gudang lain | Petugas gudang | Jalan, ada catatan, sedang | Lihat ALUR_DAN_LACAK_BARANG.md (celah 1). | Pakai kalimat yang sama dengan alat pindai. |
| GD-428 | Gudang tanpa printer label | Petugas gudang | Jalan, ada catatan, sedang | Label untuk Rancamalang dan Soreang hanya bisa dikirim ke printer Jakarta. | Daftarkan printer di tiap lokasi sebelum dipakai (urusan pemasangan, bukan program). |
| GD-430 | Menandai dan menyelesaikan peringatan | Petugas gudang | Jalan, ada catatan, sedang | Peringatan barang yang lewat tanpa dokumen bisa ditutup petugas tanpa penjelasan apa pun. | Wajibkan catatan saat menyelesaikan peringatan. |
| GD-400 | Mencari roll memakai nomor roll dari pemasok | Petugas gudang | Belum ada, ringan | Bila label kita rusak tetapi label pemasok masih ada, roll tidak bisa ditemukan lewat pindai. | Cocokkan juga nomor roll pemasok; bila lebih dari satu, tampilkan pilihan. |
| GD-403 | Tombol "Terima dari transfer" di gudang asal | Petugas gudang | Jalan, ada catatan, ringan | Tombol tampil padahal pasti ditolak. | Matikan tombol dan tulis "Diterima oleh gudang tujuan". |
| GD-405 | Mendaftarkan stok lama (sesi pendaftaran awal) dari HP | Petugas gudang | Jalan, ada catatan, ringan | Memulai sesi hanya di komputer; istilah "desktop" dan "bin" dipakai di layar petugas. | Izinkan Admin Gudang memulai sesi dari HP dan ganti istilahnya. |
| GD-410 | Pesanan yang belum bisa dimuat ikut tampil | Petugas gudang | Jalan, ada catatan, ringan | Daftar tugas alat berisi pekerjaan yang belum bisa dikerjakan. Keterangan "Belum siap muat · masih diambil" ada, tetapi tercampur. | Pisahkan "siap dimuat" dan "masih diambil". |
| GD-415 | Menyapu seluruh gudang | Petugas gudang | Jalan, ada catatan, ringan | Ketepatan hasil opname ditulis 0,1% karena roll tanpa tag dihitung sebagai tidak ditemukan, padahal semua roll bertag terbaca. Angka ini belum berguna selama stok lama belum bertag. | Tampilkan ketepatan hanya untuk roll bertag, dan sebut berapa yang belum bertag. |
| GD-420 | Menerima barang pemasok, mengambil barang pesanan, menaruh di rak, kirim transfer, retur, perbaikan, BS, pengiriman | Petugas gudang | Jalan, ada catatan, ringan | Petugas yang memegang alat pindai tetap butuh HP untuk mengambil barang dan menerima dari pemasok. | Dirancang begitu untuk tahap ini. Bila alat dipakai harian, dahulukan "Ambil barang". |
| GD-423 | Melepas tag dari roll | Petugas gudang | Jalan, ada catatan, ringan | Mengganti tag butuh Admin Gudang dan alasan, tetapi melepas tag tidak. Roll tanpa tag tidak dikenali gerbang. | Minta alasan saat melepas tag, atau samakan izinnya dengan ganti tag. |

### HP dan sinyal

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| GD-437 | Mengetuk notifikasi "Giliran Anda" membuka pekerjaannya | Petugas gudang | Rusak, sedang | Server tidak menyertakan rujukan dokumen pada notifikasi gudang, padahal HP sudah siap membukanya. Petugas harus mencari sendiri nomor pesanannya. | Lengkapi rujukan dokumen (pesanan, PO, transfer, opname, retur) pada notifikasi. |
| GD-434 | Pekerjaan yang tidak bisa tanpa sinyal | Petugas gudang | Jalan, ada catatan, sedang | Pita tetap menulis "Aksi tetap bisa dilakukan; dikirim otomatis", padahal hanya terima, ambil, muat, rak, opname, dan pindai yang disimpan. | Tulis di pita pekerjaan mana yang tersimpan, dan jangan tutup jendela bila gagal. |
| GD-445 | Pekerjaan gudang yang tidak punya layar HP | Admin Gudang | Jalan, ada catatan, ringan | Admin Gudang yang sedang di lapangan harus kembali ke komputer untuk pekerjaan ini. | Dahulukan menyusun perjalanan dan barang keluar manual bila sering dikerjakan di lantai. |

### Tugas, kabar, absen

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| GD-450 | Tahu bahwa barang di gudangnya harus dikembalikan ke pelanggan karena returnya ditolak | Petugas gudang | Rusak, sedang | Barang milik pelanggan bisa diam di gudang karena pemegangnya tidak diberi tahu | Kirim kabar dan antrean Kotak Kerja ke gudang yang memegang barang |
| GD-456 | Sopir diberi tahu ada kiriman baru atau perubahan rute | Sopir | Belum ada, sedang | Sopir harus membuka aplikasi untuk tahu | Kabar saat kiriman ditugaskan, diubah, atau dibatalkan |
| GD-453 | Admin Gudang membagi tugas ke petugasnya | Admin Gudang | Jalan, ada catatan, sedang | Kepala gudang tidak bisa menyuruh anak buahnya lewat aplikasi; lihat TUGAS_DAN_AKTIVITAS_GUDANG.md usul 2 | Beri izin "tugaskan" ke Admin Gudang, terbatas pada petugas gudang |
| GD-455 | Menerima kabar pekerjaan: PO disetujui, siapkan barang, retur, alarm gerbang, tugas | Petugas gudang, Admin Gudang | Jalan, ada catatan, sedang | Kabar retur ke pemasok tidak padam walau barangnya sudah diterima pemasok (PRET-00005 sampai PRET-00016), jadi lencana kehilangan arti | Kabar giliran ditandai selesai otomatis saat dokumennya bergerak |
| GD-459 | Pulang lewat tengah malam (bongkar malam) | Petugas gudang | Jalan, ada catatan, sedang | Lembur malam tidak bisa absen pulang sendiri | Pulang menutup absen masuk terakhir yang masih terbuka dalam 24 jam |
| GD-458 | Melihat siapa petugas gudang yang masuk hari ini | Admin Gudang | Belum ada, ringan | Kepala gudang tidak tahu siapa yang hadir saat membagi pekerjaan | Daftar hadir hari ini untuk petugas di gudangnya, tanpa data gaji |
| GD-461 | Mencari dengan nomor roll di kotak cari yang sama | Petugas gudang | Jalan, ada catatan, ringan | Nomor yang paling sering dipegang gudang tidak dikenali kotak cari umum; Ctrl K hanya mencari menu | Nomor roll membuka kartu roll dari kotak cari mana pun |
| GD-463 | Membuka SPK inspeksi dari kabar "SPK Inspeksi untuk Anda" | QC | Jalan, ada catatan, ringan | QC harus mencari lagi di 8 SPK miliknya | Tautkan ke SPK yang disebut |
| GD-464 | Kolom Nilai di daftar pekerjaan gudang | Petugas gudang | Jalan, ada catatan, ringan | Kolom kosong arti memakan tempat jumlah yard/roll | Untuk gudang ganti dengan jumlah roll dan yard |
| GD-465 | Tugas muncul sendiri: ambil barang sesudah pesanan disahkan, periksa barang retur yang sudah di gudang | Petugas gudang, QC | Jalan, ada catatan, ringan | Terima barang, taruh rak, muat, opname tidak punya tugas otomatis; lihat TUGAS_DAN_AKTIVITAS_GUDANG.md | Lihat TUGAS_DAN_AKTIVITAS_GUDANG.md |

### Data gudang dan laporan

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| GD-486 | Mencetak berita acara barang rusak/kurang untuk ditandatangani sopir atau pemasok | Petugas gudang | Belum ada, sedang | Bukti ke pemasok dan ekspedisi masih dibuat di luar sistem | Cetakan "Berita acara selisih/rusak" dari kendala dan kedatangan, lengkap foto |
| GD-494 | Melihat siapa mengerjakan berapa roll per hari | Admin Gudang, pemilik | Belum ada, sedang | Lihat TUGAS_DAN_AKTIVITAS_GUDANG.md | Lihat TUGAS_DAN_AKTIVITAS_GUDANG.md |
| GD-470 | Membuat lokasi atau gudang baru | Petugas Gudang | Jalan, ada catatan, sedang | Gudang baru sebaiknya bukan wewenang petugas; salah buat akan muncul di semua pilihan gudang | Pindahkan izin membuat gudang ke Admin Gudang |
| GD-471 | Mematikan gudang yang masih berisi | Admin | Jalan, ada catatan, sedang | Gudang hilang dari semua pilihan sementara rollnya tetap tercatat di sana | Tolak bila masih berisi, dan arahkan memindahkan stok dulu |
| GD-482 | Laporan Stock Opname | Petugas gudang | Jalan, ada catatan, sedang | Opname yang belum dihitung tercetak dengan angka sistem (13.650,07 yard) per barang, tanpa daftar roll dan tanpa kolom kosong untuk ditulis. Penghitung sudah tahu jawabannya | Tambah "Lembar hitung kosong": per rak dan roll, tanpa angka sistem |
| GD-468 | Melihat kejadian, antrean, alat, dan opname terakhir per gudang | Petugas Gudang, Admin Gudang | Jalan, ada catatan, ringan | Kolom itu hanya membaca sapu RFID, bukan opname biasa | Ambil tanggal opname terakhir dari semua cara |
| GD-472 | Admin Gudang melihat dan mengaktifkan kembali gudang yang mati | Admin Gudang | Jalan, ada catatan, ringan | Admin Gudang tidak melihat gudang nonaktif, jadi tidak bisa mengaktifkannya | Izinkan Admin Gudang melihat semua gudang |
| GD-479 | Bukti Kedatangan (GRN), Bukti Terima per PO, Daftar Put-Away | Petugas gudang | Jalan, ada catatan, ringan | Status di kertas masih bahasa sistem: GRN "RECONCILE", surat jalan makloon "KIRIM" | Pakai nama status yang sama dengan layar |
| GD-481 | SPK Inspeksi (PDF) dan daftar SPK (CSV) | Petugas gudang, QC, MD Quality | Jalan, ada catatan, ringan | PDF SPK retur tidak memuat usulan nasib barang dan kode cacat | Tambahkan dua kolom itu |
| GD-485 | Mencetak nota atau tanda terima retur pelanggan | Petugas gudang | Jalan, ada catatan, ringan | Saat menjemput atau menerima retur tidak ada kertas tanda terima untuk pelanggan | Buat "Tanda terima barang retur" tanpa harga |
| GD-488 | Mencetak label barang dari lihat cepat produk | Petugas gudang | Jalan, ada catatan, ringan | Titik-titik itu ikut tercetak di label | Hilangkan baris harga bila tidak boleh dilihat |
| GD-490 | QC, MD Quality, atau sopir mengunduh data | QC, MD Quality, sopir | Jalan, ada catatan, ringan | QC tidak bisa mengunduh data mutu untuk laporan bulanan selain daftar SPK | Beri QC data Inspeksi dan Perbaikan |

### Izin dan pengaturan

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| GD-497 | Membuat gudang baru di Data Gudang | Petugas gudang | Jalan, ada catatan, sedang | Satu salah pencet memunculkan gudang baru di semua pilihan tiga PT, dan hanya admin yang bisa menghapus | Tombol "Gudang baru" hanya untuk Admin Gudang ke atas |
| GD-501 | Yang wajar tetapi ditolak: membagi tugas, melihat kehadiran, mengirim retur beli, mengubah aturan gudang dan cara terima barang | Admin Gudang | Jalan, ada catatan, sedang | Kepala gudang harus meminta orang kantor untuk hal harian | Beri akses bagi tugas dan kehadiran tim gudangnya; aturan gudang cukup bisa dilihat |
| GD-504 | Membuka surat jalan atau daftar muat yang ia bawa | Sopir | Jalan, ada catatan, sedang | Bila kertas hilang atau pelanggan minta salinan, sopir harus menelepon gudang | Beri sopir hak lihat PDF untuk kiriman yang ditugaskan kepadanya |
| GD-513 | Mengatur nama lot versi kita: boleh/mati dan tidak boleh kembar | Admin, manager | Rusak, ringan | Pengaturan tampil aktif tetapi tidak berbuat apa-apa; dua lot bisa bernama sama dan tertukar. Penamaan bebas memang keputusan pemilik (KLX-01), jadi pengaturannya yang tertinggal | Hapus kedua pengaturan, atau beri peringatan bila nama kembar |
| GD-514 | Menyalakan/mematikan "Buat lot otomatis saat penerimaan" | Admin, manager | Rusak, ringan | Dimatikan pun lot tetap dibuat | Hapus atau tandai "tidak dipakai" seperti pengaturan lain |
| GD-516 | Menyalakan/mematikan "Wajib simpan jejak konversi" | Admin, manager | Rusak, ringan | Saklar tanpa guna | Hapus saklarnya |
| GD-498 | Membuat permintaan pembelian dan RFQ | Petugas gudang | Jalan, ada catatan, ringan | Terbalik: bawahan lebih luas dari kepala gudang | Samakan, atau pindahkan RFQ ke pembelian |
| GD-499 | Tabel kecil yang gagal dimuat di layar Retur ke Pemasok | Petugas gudang | Jalan, ada catatan, ringan | Lihat baris "Barang ditolak pemasok" | Buka izin lihat daftar grade untuk petugas |
| GD-502 | Tombol tampil tetapi ditolak: "Kinerja Mitra Makloon" | Admin Gudang, petugas gudang | Jalan, ada catatan, ringan | Sebagian layar kosong tanpa penjelasan | Sembunyikan bagian yang tidak boleh |
| GD-505 | Hanya melihat kirimannya sendiri | Sopir | Jalan, ada catatan, ringan | Dirancang begitu; bila sopir lebih dari satu, daftarnya bercampur | Nyalakan bila sudah ada lebih dari satu sopir |
| GD-520 | Petugas hanya lihat lokasinya, siapkan perintah simpan otomatis (nyala), stok awal dua langkah (nyala), mode tanpa PO/SO (mati), tujuan barang keluar manual, roll terpanjang 150 saat dipecah | Admin, manager | Jalan, ada catatan, ringan | Bila lupa dinyalakan di PT baru, semua petugas melihat semua gudang | Nyalakan sebagai bawaan sesudah lokasi tiap akun diisi |

## Yang sudah jalan

### Barang masuk

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| GD-001 | Kedatangan barang: Buat kedatangan dari foto surat jalan (foto kamera, foto HP, PDF) | Petugas Gudang, Admin Gudang | komputer, HP | dijalankan |
| GD-002 | Kedatangan barang: Buat kedatangan tanpa foto, isi manual | Petugas Gudang, Admin Gudang | komputer, HP | dijalankan |
| GD-003 | Kedatangan barang: Pilih mitra yang punya PO atau pesanan makloon terbuka, dengan atau tanpa memilih PO | Petugas Gudang, Admin Gudang | komputer, HP | dijalankan |
| GD-007 | Kedatangan barang: Ubah kepala surat jalan (nomor, tanggal, kendaraan, catatan) | Admin Gudang | komputer, HP | dijalankan |
| GD-008 | Kedatangan barang: Tambah, ubah, tolak, dan hapus baris barang | Admin Gudang | komputer, HP | dijalankan |
| GD-009 | Kedatangan barang: Pasangkan baris ke PO atau tahap makloon | Admin Gudang | komputer, HP | dijalankan |
| GD-010 | Kedatangan barang: Tandai baris bukan stok (kemasan, sampel, jasa) | Admin Gudang | komputer, HP | dijalankan |
| GD-011 | Kedatangan barang: Isi daftar roll dari packing list lalu mencentang saat dihitung | Petugas Gudang, Admin Gudang | komputer, HP | dijalankan |
| GD-013 | Kedatangan barang: Pindai label pemasok saat menghitung roll | Petugas Gudang, Admin Gudang | komputer, HP | dijalankan |
| GD-014 | Kedatangan barang: Hitung roll hasil makloon | Petugas Gudang, Admin Gudang | komputer, HP | dijalankan |
| GD-015 | Kedatangan barang: Terima sebagian hasil makloon, sisanya menyusul | Admin Gudang | komputer | dijalankan |
| GD-016 | Kedatangan barang: Hapus roll yang salah hitung | Petugas Gudang, Admin Gudang | komputer, HP | dijalankan |
| GD-017 | Kedatangan barang: Dua petugas menghitung kedatangan yang sama bersamaan | Petugas Gudang | komputer, HP | dijalankan |
| GD-020 | Kedatangan barang: Putuskan selisih: terima dengan catatan, klaim ke pemasok, atau tolak barangnya | Admin Gudang | komputer, HP | dijalankan |
| GD-021 | Kedatangan barang: Buka hitungan lagi sesudah selesai hitung | Admin Gudang | komputer, HP | dijalankan |
| GD-023 | Kedatangan barang: Tutup kedatangan: roll masuk karantina/stok, sisa PO dibuat, inspeksi lahir | Admin Gudang | komputer, HP | dijalankan |
| GD-024 | Kedatangan barang: Tolak seluruh kedatangan di pintu | Admin Gudang | komputer, HP | dijalankan |
| GD-025 | Kedatangan barang: Batalkan kedatangan (juga saat sedang menghitung) | Petugas Gudang, Admin Gudang | komputer, HP | dijalankan |
| GD-026 | Kedatangan barang: Satu surat jalan untuk beberapa PT | Petugas Gudang, Admin Gudang | komputer, HP | dijalankan |
| GD-027 | Kedatangan barang: Surat jalan yang sama dicatat dua kali | Petugas Gudang, Admin Gudang | komputer, HP | dijalankan |
| GD-028 | Kedatangan barang: Simpan kode barang pemasok ke katalog dari baris surat jalan | Admin Gudang | komputer | dijalankan |
| GD-029 | Kedatangan barang: Cari, saring (status, mitra, gudang), dan unduh daftar kedatangan | Petugas Gudang, Admin Gudang | komputer, HP | dijalankan |
| GD-030 | Kedatangan barang: Batas gudang dan peran | Petugas Gudang, Admin Gudang | komputer, HP | dijalankan |
| GD-031 | Kabar kedatangan: Pemberitahuan ke pembelian/manajer saat ada selisih | Manajer | komputer, HP | dijalankan |
| GD-032 | Akan datang: Melihat barang yang akan datang: terlambat, hari ini, besok, 7 hari, tanpa tanggal | Petugas Gudang, Admin Gudang | komputer, HP | dijalankan |
| GD-033 | Selisih pemasok: Laporan selisih per pemasok dan perbandingan dokumen per PO | Admin Gudang | komputer | dijalankan |
| GD-035 | Selisih pemasok: Profil bentuk surat jalan tiap pemasok | Admin Gudang | komputer | dijalankan |
| GD-036 | Terima per PO (cara lama): Terima barang dari satu PO dengan mengetik panjang (yard atau meter) | Petugas Gudang, Admin Gudang | komputer, HP | dijalankan |
| GD-037 | Terima per PO (cara lama): Pindai label pemasok, roll tanpa label terbaca, dan ukur ulang | Petugas Gudang, Admin Gudang | komputer, HP | dijalankan |
| GD-039 | Terima per PO (cara lama): Terima lebih dari jumlah PO | Petugas Gudang, Admin Gudang | komputer, HP | dijalankan |
| GD-040 | Terima per PO (cara lama): Lapor kendala penerimaan dan memutuskannya | Petugas Gudang melapor, Admin Gudang atau Manajer memutuskan | komputer, HP | dijalankan |
| GD-043 | Terima per PO (cara lama): Cetak dokumen penerimaan | Petugas Gudang, Admin Gudang | komputer | dijalankan |
| GD-044 | Barang ditolak di pintu: Menolak sebagian barang (salah kirim, tidak ada di surat jalan) | Admin Gudang | komputer, HP | dijalankan |
| GD-046 | Barang masuk manual (tanpa PO): Memasukkan barang manual ke stok | Petugas Gudang, Admin Gudang | komputer | dijalankan |
| GD-048 | Barang masuk manual (tanpa PO): Impor barang masuk dari Excel: unduh templat, pratinjau, konfirmasi | Petugas Gudang, Admin Gudang | komputer | dijalankan |
| GD-049 | Pendaftaran stok awal gudang: Buka sesi per rak atau satu gudang penuh, dan rak dibekukan selama didaftar | Petugas Gudang, Admin Gudang | komputer, HP, alat pindai | dijalankan |
| GD-050 | Pendaftaran stok awal gudang: Mendaftar roll: barang, panjang, lot, grade, pemilik PT, foto, dan barang yang belum dikenali | Petugas Gudang, Admin Gudang | komputer, HP, alat pindai | dijalankan |
| GD-051 | Pendaftaran stok awal gudang: Ajukan, kembalikan untuk dihitung ulang, dan setujui hitungan | Petugas Gudang mengajukan, Admin Gudang memutuskan | komputer | dijalankan |
| GD-053 | Barang antar gudang dan antar PT: Menerima pindahan dari gudang lain, roll demi roll | Petugas Gudang, Admin Gudang | komputer, HP, alat pindai | dijalankan |
| GD-054 | Barang antar gudang dan antar PT: Roll rusak atau hilang di jalan | Petugas Gudang, Admin Gudang | komputer, HP | dijalankan |
| GD-056 | Barang antar gudang dan antar PT: Barang beli antar PT berpindah pemilik | Admin Gudang, Manajer | komputer, HP | dijalankan |
| GD-057 | Tab Masuk: Melihat daftar barang yang harus diterima, sedang diterima, dan menunggu keputusan | Petugas gudang | komputer, HP | dijalankan |
| GD-058 | Terima: Menambah roll dengan ukuran diketik (tanpa label pemasok) | Petugas gudang | komputer, HP | dijalankan |
| GD-059 | Terima: Label pemasok yang sama dipindai dua kali | Petugas gudang | komputer, HP | dijalankan |
| GD-060 | Terima: Label pemasok yang tidak bisa dibaca | Petugas gudang | komputer, HP | dijalankan |
| GD-062 | Terima: Barang datang kurang, minta keputusan Admin Gudang | Petugas gudang | komputer, HP | dijalankan |
| GD-064 | Terima: Menyelesaikan penerimaan, dua orang menekan bersamaan | Petugas gudang | komputer, HP | dijalankan |
| GD-065 | Kedatangan (surat jalan pemasok): Melihat kedatangan belum selesai dan sudah selesai | Petugas gudang | komputer, HP | dijalankan |
| GD-066 | Foto surat jalan: Memotret, memilih pengirim dan PO | Petugas gudang | komputer, HP | dijalankan |

### Mutu dan QC

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| GD-068 | Karantina dan antrean QC: Melihat antrean barang yang ditahan menunggu pemeriksaan | QC, Petugas Gudang, Admin Gudang | komputer, HP | dijalankan |
| GD-071 | Karantina dan antrean QC: Memutus karantina saat SPK masih terbuka | QC | komputer | dijalankan |
| GD-072 | SPK inspeksi: SPK penerimaan lahir sendiri saat barang masuk, ditugaskan atau diambil sendiri | MD Quality, Admin Gudang | komputer, HP | dijalankan |
| GD-073 | SPK inspeksi: Memeriksa warna dan handfeel tiap roll, dengan foto dan contoh acuan | MD Quality | komputer, HP | dijalankan |
| GD-075 | SPK inspeksi: Potong kain kecil untuk uji | MD Quality | komputer | dijalankan |
| GD-076 | SPK inspeksi: Menutup SPK: terima, tolak sebagian, pilih retur atau rusak, ganti barang atau potong tagihan | MD Quality | komputer, HP | dijalankan |
| GD-077 | SPK inspeksi: Pemeriksaan cacat 4 poin per roll | QC | komputer, HP | dijalankan |
| GD-078 | SPK inspeksi: Cek acak stok: pilih gudang dan barang, atau pindai roll di tangan | QC | komputer, HP | dijalankan |
| GD-080 | SPK inspeksi: Membuka lagi SPK yang sudah selesai | Admin Gudang, QC | komputer | dijalankan |
| GD-082 | SPK inspeksi: Cetak, unduh, dan cari SPK inspeksi | QC, MD Quality, Admin Gudang | komputer | dijalankan |
| GD-084 | Tahan dan grade: Mengubah grade tanpa pemeriksaan | Manajer | komputer | dijalankan |
| GD-085 | Barang ditolak dan retur ke pemasok: Barang ditolak QC menjadi retur ke pemasok, lalu disetujui | QC, Manajer | komputer | dijalankan |
| GD-089 | Barang ditolak dan retur ke pemasok: Menolak barang sebagai rusak (tidak diretur) | QC, Admin Gudang | komputer | dijalankan |
| GD-090 | Barang BS: Melihat stok BS, jenis BS, saringan, dan unduhan | Petugas Gudang, Admin Gudang | komputer, HP | dijalankan |
| GD-092 | Barang BS: Mengubah roll cacat menjadi karung BS kiloan | Petugas Gudang, Admin Gudang | komputer, HP | dijalankan |
| GD-093 | Barang BS: Menerima karung BS dari mitra makloon | Petugas Gudang, Admin Gudang | komputer, HP | dijalankan |
| GD-094 | Barang BS: Mengajukan dan memutuskan penghapusan barang BS | Petugas Gudang mengajukan, Manajer memutuskan | komputer | dijalankan |
| GD-095 | Kedatangan: Melihat barang datang yang menunggu pemeriksaan | QC | komputer, HP | dijalankan |
| GD-097 | SPK: Mengambil SPK yang belum ditugaskan | MD Quality | komputer, HP | dijalankan |
| GD-098 | Periksa roll: Pemeriksaan cacat 4 poin, ukuran, dan grade | QC | komputer, HP | dijalankan |
| GD-099 | Periksa roll: Memeriksa tanpa sinyal | QC | HP | dijalankan |
| GD-100 | Warna dan handfeel: Menilai warna, skor handfeel, dan lepas tahanan | MD Quality | komputer, HP | dijalankan |
| GD-102 | Warna dan handfeel: Potong uji MD Quality | MD Quality | komputer, HP | dijalankan |
| GD-103 | Periksa acak stok: Memindai atau meminta sistem memilih roll untuk diperiksa | QC | komputer, HP | dijalankan |
| GD-104 | Retur: Memeriksa retur pelanggan per roll | QC | komputer, HP | dijalankan |

### Label

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| GD-105 | Label roll: Cetak label untuk roll yang dipilih, per dokumen atau per roll | Petugas Gudang, Admin Gudang | komputer, HP | dijalankan |
| GD-107 | Label roll: Cetak ulang label rusak atau hilang dengan alasan | Petugas Gudang, Admin Gudang | komputer, HP, alat pindai | dijalankan |
| GD-108 | Label roll: Printer mati atau tidak tersambung | Petugas Gudang, Admin Gudang | komputer | dijalankan |
| GD-109 | Label roll: Cetak QR lewat peramban, label produk, dan batas lokasi | Petugas Gudang, Admin Gudang | komputer | dijalankan |
| GD-111 | Cetak ulang label: Mencetak ulang label yang rusak atau pudar | Petugas Gudang | komputer, HP, alat pindai | dijalankan |

### Rak

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| GD-115 | Taruh dan pindah rak: Daftar roll yang belum punya rak, dan saran raknya | Petugas Gudang, Admin Gudang | komputer, HP | dijalankan |
| GD-116 | Taruh dan pindah rak: Menaruh atau memindah roll ke rak | Petugas Gudang, Admin Gudang | komputer, HP | dijalankan |
| GD-119 | Taruh dan pindah rak: Membetulkan alamat rak yang tidak terdaftar | Petugas Gudang, Admin Gudang | komputer | dijalankan |
| GD-122 | Simpan antar gedung: Ganti tujuan, pindai label roll, terbitkan, kirim, dan terima di gedung tujuan | Petugas Gudang, Admin Gudang | komputer, alat pindai | dijalankan |
| GD-123 | Simpan antar gedung: Roll kurang saat tiba | Admin Gudang | komputer | dijalankan |
| GD-124 | Simpan ke rak: Menaruh banyak roll sekaligus ke satu rak | Petugas Gudang | komputer, HP, alat pindai | dijalankan |
| GD-125 | Penempatan rak: Menaruh atau memindahkan roll ke rak, dengan saran rak | Petugas gudang | komputer, HP | dijalankan |
| GD-126 | Penempatan rak: Roll sudah dipindah orang lain sesudah layar dibuka | Petugas gudang | komputer, HP | dijalankan |
| GD-127 | Penempatan rak: Rak penuh | Petugas gudang | komputer, HP | dibaca kodenya |

### Stok

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| GD-128 | Saldo Stok: Melihat stok fisik, tersedia, dan dipesan per barang, gudang, dan PT; satuan kg dan yard dipisah | Petugas Gudang, Admin Gudang, QC, Sales | komputer, HP | dijalankan |
| GD-130 | Roll: Melihat semua roll satu per satu, dibagi halaman, dengan saringan warna, status, grade, rak, gudang, barang | Petugas Gudang, Admin Gudang | komputer, HP | dijalankan |
| GD-131 | Roll: Mengelompokkan roll menurut barang, lalu lot, lalu lokasi | Petugas Gudang, Admin Gudang | komputer | dijalankan |
| GD-132 | Roll: Memilih kolom yang tampil dan menyimpan susunan tampilan | Petugas Gudang, Admin Gudang | komputer | dibaca kodenya |
| GD-133 | Jejak Barang: Membuka satu roll dan melihat semua kejadiannya beserta dokumen terkait | Petugas Gudang, Admin Gudang | komputer, HP, alat pindai | dijalankan |
| GD-134 | Laporan Mutasi: Melihat barang masuk dan keluar per periode, barang, lot, arah, dan jenis; kartu stok; unduh ringkasan | Petugas Gudang, Admin Gudang | komputer | dijalankan |
| GD-137 | Ubah data: Mengubah grade, lot, dan rak roll | Petugas Gudang | komputer, HP, alat pindai | dijalankan |
| GD-138 | Ubah data: Dua orang mengubah roll yang sama bersamaan | Petugas Gudang | komputer, HP | dijalankan |
| GD-139 | Ubah data: Mengisi alasan asal atau angka minus | Petugas Gudang | komputer, HP | dijalankan |
| GD-140 | Ubah data: Mengubah roll yang sudah dipesan atau sedang di jalan | Petugas Gudang | komputer, HP | dibaca kodenya |
| GD-145 | Lihat barang gudang lain: Petugas membuka, mengubah, menahan, mematok, atau mencetak label roll di lokasi yang bukan tugasnya | Petugas Gudang | komputer, HP | dijalankan |
| GD-146 | Status Stok & ATP: Melihat tersedia, dipesan, akan datang, dan yang masih bisa dijanjikan per barang; saringan barang kurang | Petugas Gudang, Admin Gudang, Sales | komputer | dijalankan |
| GD-149 | Stok diproses (WIP): Memindahkan stok ke proses dan menyelesaikannya | Petugas Gudang | komputer | dibaca kodenya |
| GD-150 | Pesanan menunggu stok: Melihat pesanan yang menunggu barang beserta perkiraan datangnya | Petugas Gudang, Admin Gudang | komputer | dibaca kodenya |
| GD-151 | Tahan roll: Menahan satu roll dengan alasan, lalu melepasnya | Petugas Gudang, Admin Gudang | komputer | dijalankan |
| GD-155 | Konversi satuan: Menghitung yard, meter, dan kg | Petugas Gudang | komputer | dijalankan |
| GD-156 | Lot & Silsilah: Mencari lot, melihat isi, silsilah, dan siapa saja yang menerima lot itu | Petugas Gudang, Admin Gudang | komputer | dijalankan |
| GD-158 | Pecah, gabung, ubah lot: Memisahkan sebagian roll ke lot baru, menggabung lot, dan mengubah dye lot | Petugas Gudang | komputer | dijalankan |
| GD-159 | Stok di Mitra: Melihat kain yang sedang dikerjakan mitra dan yang lewat tenggat, serta mencatat kemajuan | Petugas Gudang, Admin Gudang | komputer | dijalankan |
| GD-160 | Perkiraan Hasil Jadi: Memperkirakan hasil jadi dari bahan yang ada | Petugas Gudang, Admin Gudang | komputer | dijalankan |
| GD-161 | Analitik Stok: Melihat barang laris, lambat, dan tidak bergerak | Admin Gudang, Manajer | komputer | dijalankan |
| GD-163 | Saran Beli: Melihat barang di bawah titik pesan dan membuat permintaan beli | Manajer | komputer | dijalankan |
| GD-164 | Tahan roll: Menahan roll dan melepasnya | Petugas gudang | komputer, HP | dijalankan |
| GD-165 | Stok: Melihat stok per barang dan rollnya | Petugas gudang | komputer, HP | dijalankan |
| GD-166 | Kartu roll: Membetulkan data roll (ukuran, grade, lot, rak, catatan) | Petugas gudang | komputer, HP, alat pindai | dijalankan |
| GD-168 | Barang BS: Menurunkan roll ke BS (tetap roll atau menjadi karung) | Petugas gudang | komputer, HP | dijalankan |
| GD-169 | Barang BS: Mencatat karung BS stok lama | Petugas gudang | komputer, HP | dijalankan |

### Opname

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| GD-170 | Opname per barang: Membuat sesi, menambah barang, menghitung, mengirim, dan menyetujui | Petugas Gudang, Admin Gudang | komputer, HP | dijalankan |
| GD-171 | Opname per barang: Stok bergerak setelah barang dihitung | Petugas Gudang, Admin Gudang | komputer | dijalankan |
| GD-172 | Opname per roll: Memindai roll; sistem mengenali cocok, dobel, beda panjang, label rusak, salah rak, kode asing, dan roll gudang lain | Petugas Gudang | komputer, HP, alat pindai | dijalankan |
| GD-173 | Opname per roll: Menyetujui hasil: roll temuan, roll hilang, roll salah rak, dan roll belum ketemu | Admin Gudang | komputer | dijalankan |
| GD-174 | Opname per roll: Menolak hasil lalu membukanya lagi | Admin Gudang | komputer | dijalankan |
| GD-175 | Opname satu gudang beberapa PT: Menghitung satu gudang yang berisi barang beberapa PT | Petugas Gudang, Admin Gudang | komputer | dijalankan |
| GD-176 | Opname gudang lain: Petugas membuka atau melihat opname di lokasi yang bukan tugasnya | Petugas Gudang | komputer | dijalankan |
| GD-189 | Sapu RFID dan pendaftaran awal gudang: Memilih cara opname selain hitung fisik | Petugas Gudang, Admin Gudang | komputer, alat pindai | dibaca kodenya |
| GD-190 | Stock opname: Menghitung satu rak dengan memindai semua roll | Petugas gudang | komputer, HP, alat pindai | dijalankan |
| GD-191 | Stock opname: Menyetujui hasil hitung dan menyesuaikan stok | Admin Gudang | komputer, HP | dijalankan |
| GD-192 | Stock opname: Hitung ulang untuk yang belum jelas | Admin Gudang | komputer, HP | dijalankan |

### Pindah gudang

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| GD-194 | Buat transfer: Memilih gudang asal, gudang tujuan, dan roll yang dipindah | Petugas Gudang | komputer, HP | dijalankan |
| GD-195 | Buat transfer: Memilih tujuan yang salah: gudang sama, gudang khusus PT lain, atau gudang retur untuk grade A | Petugas Gudang | komputer, HP | dijalankan |
| GD-196 | Buat transfer: Memasukkan roll yang sama ke dua transfer | Petugas Gudang | komputer, HP | dijalankan |
| GD-198 | Setujui atau tolak: Admin Gudang memutuskan transfer; petugas mencoba sendiri | Admin Gudang | komputer, HP | dijalankan |
| GD-199 | Tolak transfer: Menolak transfer dengan alasan | Admin Gudang | komputer, HP | dijalankan |
| GD-200 | Ambil, siapkan, berangkatkan: Menjalankan transfer tahap demi tahap | Petugas Gudang | komputer, HP | dijalankan |
| GD-202 | Terima: Menerima sebagian roll, menerima dua kali, dan memindai roll yang bukan bagian kiriman | Petugas Gudang | komputer, HP, alat pindai | dijalankan |
| GD-203 | Terima: Melaporkan roll tidak tiba lalu Admin Gudang mengembalikannya ke gudang asal | Petugas Gudang, Admin Gudang | komputer, HP | dijalankan |
| GD-205 | Batalkan: Membatalkan transfer yang sudah di jalan | Admin Gudang | komputer, HP | dijalankan |
| GD-206 | Cetak surat jalan transfer: Mencetak surat jalan berisi roll, lot, jumlah, dan tanda tangan | Petugas Gudang, Admin Gudang | komputer | dijalankan |
| GD-207 | Transfer antar PT: Memindahkan barang dari satu PT ke PT lain lewat transfer | Petugas Gudang, Admin Gudang | komputer | dibaca kodenya |
| GD-210 | Terima: Menerima roll dalam keadaan rusak | Petugas Gudang | komputer, HP | dijalankan |
| GD-211 | Dua orang bersamaan: Membuat, menyetujui, dan menerima transfer yang sama pada saat bersamaan | Petugas Gudang, Admin Gudang | komputer, HP | dijalankan |
| GD-213 | Barang di jalan: Melihat transfer yang masih di perjalanan | Petugas Gudang, Admin Gudang | komputer, HP | dijalankan |
| GD-214 | Transfer gudang: Mengajukan transfer dengan memindai roll | Petugas gudang | komputer, HP | dijalankan |
| GD-215 | Transfer gudang: Mengirim transfer dan menerimanya per roll di gudang tujuan | Petugas gudang | komputer, HP, alat pindai | dijalankan |

### Barang keluar

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| GD-218 | Daftar barang keluar: Melihat tugas ambil; mencari; menyaring status, jenis, gudang, tanggal kirim, kota, pengantar; menyimpan tampilan; mengunduh | Petugas gudang, Admin Gudang | komputer, HP | dijalankan |
| GD-219 | Rincian tugas ambil: Melihat pelanggan, alamat, penerima, tanggal kirim, dan daftar roll yang harus diambil beserta raknya | Petugas gudang, Admin Gudang | komputer, HP | dijalankan |
| GD-221 | Ambil barang: Memindai atau mengetik nomor roll untuk mengambil barang | Petugas gudang | komputer, HP, alat pindai | dijalankan |
| GD-226 | Batas lokasi: Petugas gudang lain mencoba melihat, mengambil, memotong, mencetak, atau mengirim barang gudang ini | Petugas gudang | komputer, HP, alat pindai | dijalankan |
| GD-227 | Barang PT lain di gudang yang sama: Mengambil dan mengirim barang milik PT lain yang disimpan di gudangnya | Petugas gudang, Admin Gudang | komputer, HP, alat pindai | dijalankan |
| GD-228 | Ambil sebagian: Mengambil sebagian roll dulu, sisanya belakangan | Petugas gudang | komputer, HP, alat pindai | dijalankan |
| GD-233 | Ambil alih tugas: Supervisor mengambil alih tugas orang lain dengan alasan | Admin Gudang | komputer, HP | dijalankan |
| GD-237 | Pembatalan pesanan: Sales membatalkan pesanan yang barangnya sudah diambil | Sales, Manajer | komputer | dijalankan |
| GD-238 | Tab Keluar: Melihat pekerjaan ambil, muat, potong, dan yang menunggu keputusan | Petugas gudang | komputer, HP | dijalankan |
| GD-239 | Ambil: Mengambil roll pesanan dengan pindai atau ketuk baris | Petugas gudang | komputer, HP | dijalankan |
| GD-240 | Ambil: Memindai roll yang bukan untuk pesanan itu | Petugas gudang | komputer, HP | dijalankan |
| GD-242 | Ambil: Roll tidak ketemu atau jumlah kurang, lapor ke Admin Gudang | Petugas gudang | komputer, HP | dijalankan |
| GD-245 | Muat ke truk: Memberangkatkan muatan dan membuat surat jalan | Petugas gudang | komputer, HP | dijalankan |
| GD-246 | Pengiriman: Membuat pengiriman ekspedisi untuk beberapa surat jalan | Petugas gudang | komputer, HP | dijalankan |
| GD-247 | Pengiriman: Barang diambil sendiri oleh pelanggan memakai kode | Petugas gudang | komputer, HP | dijalankan |

### Potong

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| GD-251 | Antrean potong: Melihat yang belum dipotong; menyaring jenis dan gudang; mengunduh | Petugas gudang, Admin Gudang | komputer, HP | dijalankan |
| GD-254 | Label hasil potong: Memindai label roll hasil potong sebelum dimuat | Petugas gudang | komputer, HP | dijalankan |
| GD-257 | Potong semua sample: Memotong semua sample satu pesanan sekaligus | Petugas gudang | komputer, HP | dijalankan |
| GD-258 | Serah hasil potong: Menyerahkan hasil potong ke Admin Sample | Admin Sample | komputer, HP | dijalankan |
| GD-259 | Potong untuk pesanan: Memotong roll sesuai pesanan, mencatat susut, dan mencocokkan label potongan | Petugas Gudang | komputer, HP, alat pindai | dijalankan |
| GD-264 | Potong sample: Memotong dari roll lain yang bukan saran | Petugas gudang | komputer, HP, alat pindai | dibaca kodenya |

### Cek muat dan surat jalan

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| GD-266 | Cek muat: Memulai, memindai, membatalkan dengan alasan, dan menyelesaikan cek muat | Petugas gudang | komputer, HP, alat pindai | dijalankan |
| GD-268 | Kirim: Menerbitkan surat jalan untuk satu muatan sekaligus | Petugas gudang | komputer, HP | dijalankan |
| GD-269 | Kirim: Dua petugas menekan Kirim bersamaan | Petugas gudang | komputer, HP | dijalankan |
| GD-270 | Kirim sebagian: Melepas centang roll yang tidak naik truk ini, sisanya ikut truk berikutnya | Petugas gudang | komputer, HP | dijalankan |
| GD-271 | Kirim bertahap ke beberapa alamat: Memecah pesanan ke beberapa alamat atau tanggal | Admin Sales | komputer | dijalankan |
| GD-272 | Belum bayar: Menahan kiriman pesanan bayar di muka sampai lunas | Gudang, Manajer | komputer, HP | dijalankan |
| GD-273 | Kredit pelanggan ditahan: Menahan pesanan pelanggan yang melewati batas kredit | Sales, Manajer | komputer | dibaca kodenya |
| GD-274 | Surat jalan: Mencetak dan mencetak ulang surat jalan | Petugas gudang, Admin Gudang | komputer, HP | dijalankan |
| GD-276 | Rekap kiriman: Mencetak rekap surat jalan satu kendaraan | Petugas gudang, Admin Gudang | komputer, HP | dijalankan |
| GD-277 | Batal surat jalan: Membatalkan surat jalan sebelum diangkut atau sesudah gagal kirim | Admin Gudang | komputer, HP | dijalankan |

### Pengiriman dan sopir

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| GD-279 | Rencana kirim: Melihat semua kiriman menurut tanggal, kota, kurir, dan keadaan | Petugas gudang, Admin Gudang | komputer | dijalankan |
| GD-280 | Daftar ambil gabungan: Mencetak satu daftar ambil untuk beberapa pesanan | Petugas gudang, Admin Gudang | komputer | dijalankan |
| GD-281 | Susun perjalanan: Satu truk untuk beberapa pesanan dan beberapa PT | Admin Gudang | komputer | dijalankan |
| GD-283 | Buat pengiriman: Membuat pengiriman dengan armada sendiri | Petugas gudang, Admin Gudang | komputer, HP | dijalankan |
| GD-284 | Buat pengiriman: Menggabungkan beberapa pesanan dalam satu pengiriman | Petugas gudang | komputer, HP | dijalankan |
| GD-286 | Data ekspedisi: Menambah dan mencari perusahaan ekspedisi | Admin Gudang | komputer | dijalankan |
| GD-287 | Tahap kiriman: Mencatat dimuat, berangkat, posisi, terkirim, dan bongkar muatan | Petugas gudang, Sopir | komputer, HP | dijalankan |
| GD-288 | Bukti terima: Mengunggah foto terima dan nama penerima | Sopir, Petugas gudang | komputer, HP | dijalankan |
| GD-289 | Batas sopir: Sopir hanya mengubah kiriman tugasnya | Sopir | komputer, HP | dijalankan |
| GD-290 | Gagal kirim: Mencatat gagal kirim, lalu mengirim ulang | Sopir, Admin Gudang | komputer, HP | dijalankan |
| GD-291 | Barang kembali: Barang gagal kirim kembali ke gudang | Admin Gudang | komputer, HP | dijalankan |
| GD-292 | Ambil sendiri: Pelanggan mengambil barang dengan kode pengambilan | Petugas gudang, Admin Gudang | komputer, HP | dijalankan |
| GD-294 | Ongkir: Mencatat ongkir perjalanan dan membaginya per PT | Admin Gudang | komputer | dijalankan |
| GD-295 | Ongkir: Membayar ongkir dari kas kecil atau tagihan ekspedisi | Finance | komputer | dibaca kodenya |
| GD-301 | Rekap kendaraan: Melihat jarak dan biaya per kendaraan, menyaring bulan | Petugas gudang, Admin Gudang | komputer | dijalankan |
| GD-302 | Jemput retur: Menyusun penjemputan retur pelanggan | Admin Gudang, Sopir | komputer, HP | dibaca kodenya |
| GD-303 | Hari ini: Melihat tugas hari ini dan menyusun urutan tujuan | Sopir | komputer, HP | dijalankan |
| GD-304 | Perjalanan saya: Satu truk dengan beberapa tujuan | Sopir | komputer, HP | dijalankan |
| GD-305 | Perjalanan saya: Foto muatan lalu berangkat | Sopir | komputer, HP | dijalankan |
| GD-306 | Tujuan: Sudah tiba, foto serah terima, nama penerima, serahkan | Sopir | komputer, HP | dijalankan |
| GD-307 | Tujuan: Tidak bisa diserahkan (toko tutup) | Sopir | komputer, HP | dijalankan |
| GD-310 | Perjalanan saya: Menjemput retur dari toko | Sopir | komputer, HP | dibaca kodenya |
| GD-311 | Obrolan: Mengirim pesan di perjalanan dan kiriman | Sopir | komputer, HP | dibaca kodenya |

### Keluar bukan penjualan

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| GD-312 | Sample gratis: Memotong dan mengirim sample gratis | Petugas gudang | komputer, HP | dijalankan |
| GD-313 | Sample berbayar: Menyetujui pembayaran sample sebelum dipotong | Admin Sample | komputer | dijalankan |
| GD-314 | Barang Keluar Manual: Mengeluarkan barang tanpa pesanan selama masa adaptasi | Petugas gudang, Admin Gudang | komputer, HP, alat pindai | dijalankan |
| GD-316 | Kirim bahan ke makloon: Mengirim roll bahan ke mitra dengan surat jalan makloon | Petugas gudang, Admin Gudang | komputer, HP, alat pindai | dijalankan |

### Retur

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| GD-325 | Perbaikan: Mengirim barang ke tempat perbaikan | Petugas gudang | komputer, HP | dijalankan |
| GD-327 | Terima retur: Menerima roll retur toko di Gudang Retur | Petugas gudang | komputer, HP | dijalankan |
| GD-328 | Kiriman retur: Membuat dan membatalkan kiriman retur antar gudang | Petugas gudang | komputer, HP | dijalankan |
| GD-329 | Kiriman retur: Menerima kiriman retur di gudang tujuan | Petugas gudang | komputer, HP | dijalankan |
| GD-331 | Daftar retur: Melihat daftar retur yang barangnya harus diurus gudang (cari, saring lini/status/posisi/tipe, unduh) | Petugas gudang, Admin Gudang, QC | komputer, HP | dijalankan |
| GD-335 | Terima barang: Menerima retur alur lama per roll dengan memindai atau mengetik nomor roll | Petugas gudang | komputer, HP, alat pindai | dijalankan |
| GD-336 | Terima di mana saja: Menerima retur di gudang lain yang melayani PT itu | Petugas gudang | komputer, HP | dijalankan |
| GD-337 | Roll tidak cocok: Memindai roll yang bukan bagian retur | Petugas gudang | komputer, HP, alat pindai | dijalankan |
| GD-338 | Pindah ke gudang lain: Mengirim retur alur lama ke gudang lain dan menandainya tiba | Petugas gudang | komputer, HP | dijalankan |
| GD-339 | Kiriman ke Rancamalang: Mengumpulkan roll retur menjadi satu kiriman (KRT), menambah dan menghapus roll | Petugas gudang | komputer, HP | dijalankan |
| GD-340 | Kiriman ke Rancamalang: Memberangkatkan, menerima, dan membatalkan kiriman | Petugas gudang | komputer, HP | dijalankan |
| GD-342 | Periksa: Memeriksa retur di SPK: ambil, mulai, isi per roll, tutup | QC | komputer, HP | dijalankan |
| GD-343 | Periksa: Mengusulkan nasib roll: masuk stok, potong bagian cacat, atau dibuang | QC | komputer, HP | dijalankan |
| GD-344 | Keputusan barang: Menerapkan nasib roll sesudah uang pelanggan diproses | MD Quality | komputer | dijalankan |
| GD-345 | Keputusan barang: Turun grade lalu masuk stok lagi (alur lama) | QC, lalu manager | komputer | dijalankan |
| GD-347 | Kembali ke pelanggan: Roll bekas retur tidak dikirim lagi ke pelanggan yang mengembalikannya | Gudang | komputer | dibaca kodenya |
| GD-348 | Barang pengganti: Menyiapkan barang pengganti untuk retur "tukar barang" | Admin Sales lalu petugas gudang | komputer | dijalankan |
| GD-350 | Buat retur: Membuat retur ke pemasok dari roll yang dipilih | Petugas gudang | komputer | dijalankan |
| GD-355 | Terima barang: Menerima barang retur sebelum returnya disetujui | Petugas gudang | komputer, HP, alat pindai | dijalankan |
| GD-359 | Daftar dan rincian: Melihat retur barang antar-PT dan rollnya | Petugas gudang, Admin Gudang | komputer | dijalankan |
| GD-360 | Pindahkan barang: Menerbitkan tugas pindah barang untuk retur antar-PT yang sudah disetujui, lalu Admin Gudang menyetujui | Petugas gudang, Admin Gudang | komputer | dijalankan |

### Makloon, perbaikan, produksi

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| GD-363 | BOM dan perintah kerja: Membuat BOM, perintah kerja, merilis, dan menyelesaikan; bahan berkurang dan barang jadi bertambah | Petugas Gudang, Manajer | komputer | dijalankan |
| GD-365 | Kirim bahan: Memilih roll bahan untuk mitra: yang boleh dan yang tertahan beserta alasannya | Petugas gudang | komputer | dijalankan |
| GD-366 | Kirim bahan: Saran roll yang jumlahnya paling dekat dengan pesanan makloon | Petugas gudang | komputer | dijalankan |
| GD-367 | Kirim bahan: Mengirim bahan di luar toleransi 3% | Petugas gudang, Admin Gudang | komputer | dijalankan |
| GD-368 | Kirim bahan: Mengirim bahan, surat jalan makloon terbit | Petugas gudang | komputer | dijalankan |
| GD-370 | Terima hasil: Menerima hasil per roll dengan nomor lot, surat jalan mitra, grade | Petugas gudang | komputer | dijalankan |
| GD-374 | Terima hasil: Mencatat kiriman sebagian dari mitra lewat Kedatangan Barang | Petugas gudang menghitung, Admin Gudang menutup | komputer | dijalankan |
| GD-375 | Terima hasil: Membatalkan kiriman sebagian | Petugas gudang | komputer | dijalankan |
| GD-377 | Klaim selisih: Klaim terbuka sendiri saat hasil kurang dari perkiraan di luar toleransi | Petugas gudang mengajukan, manager menyetujui | komputer | dijalankan |
| GD-380 | Stok di mitra: Melihat kain yang sedang di mitra beserta rollnya | Petugas gudang, Admin Gudang | komputer | dijalankan |
| GD-381 | Stok di mitra: Mencatat kemajuan pekerjaan mitra (dengan foto) | Admin Gudang | komputer | dijalankan |
| GD-383 | Cetak: Mencetak surat perintah dan surat jalan makloon | Petugas gudang | komputer | dijalankan |
| GD-384 | Buat: Membuat dokumen perbaikan, celup ulang, atau finishing ulang (di dalam atau di mitra) | Admin Gudang, QC, MD Quality | komputer, HP | dijalankan |
| GD-386 | Kirim: Mengirim roll ke bengkel atau mitra | Petugas gudang, Admin Gudang | komputer, HP | dijalankan |
| GD-388 | Terima: Menerima hasil perbaikan: panjang sesudah susut, grade baru, lot celup baru | Petugas gudang | komputer, HP | dijalankan |
| GD-391 | Batal: Membatalkan sesudah barang dikirim lalu menerima kembali per roll | Admin Gudang, petugas gudang | komputer, HP | dijalankan |

### Barang BS dan rusak

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| GD-393 | Barang BS: Melihat, mencari, dan menyaring barang BS berbentuk roll atau karung | Petugas Gudang, Admin Gudang, Sales | komputer, HP | dijalankan |
| GD-394 | Barang BS: Menerima karung kiloan, menurunkan roll ke BS, dan mengubah roll menjadi karung | Petugas Gudang | komputer | dijalankan |
| GD-395 | Penghapusan BS: Mengajukan hapus barang BS dan memutuskannya | Petugas Gudang, Manajer | komputer | dijalankan |

### Pindai dan RFID

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| GD-398 | Pindai: Membuka kartu roll dengan kamera, pembaca label, atau mengetik nomornya | Petugas gudang | komputer, HP, alat pindai | dijalankan |
| GD-402 | Kartu roll: Tombol tindakan sesuai jabatan | Petugas gudang | komputer, HP | dijalankan |
| GD-406 | Printer label gudang: Melihat label yang tertahan karena printer mati | Petugas gudang | komputer, HP | dijalankan |
| GD-407 | Mendaftarkan alat: Admin mendaftarkan, mencabut, dan mengaktifkan alat | Admin | komputer | dijalankan |
| GD-408 | Mulai kerja: Masuk memakai alat dan daftar jenis tugas | Petugas gudang | alat pindai | dijalankan |
| GD-409 | Keluar SO: Cek muat pesanan memakai tag dan label | Petugas gudang | komputer, HP, alat pindai | dijalankan |
| GD-411 | Tulis tag: Menulis tag baru ke roll, gagal tulis, tulis ulang | Petugas gudang | komputer, alat pindai | dijalankan |
| GD-413 | Transfer masuk: Menerima transfer dan memilih rak | Petugas gudang | komputer, HP, alat pindai | dijalankan |
| GD-414 | Masuk antar gedung (PA): Mencatat roll tiba di gedung simpan | Petugas gudang | komputer, alat pindai | dijalankan |
| GD-416 | Cek label cetak: Mencocokkan label yang baru dicetak | Petugas gudang | komputer, alat pindai | dijalankan |
| GD-417 | Potong sampel: Memotong sampel dari alat | Petugas gudang | komputer, HP, alat pindai | dibaca kodenya |
| GD-418 | Barang keluar manual: Mengeluarkan roll tanpa pesanan (BKL) dari alat | Petugas gudang | komputer, alat pindai | dibaca kodenya |
| GD-419 | Kartu roll: Ubah data roll dan cetak ulang label | Petugas gudang | komputer, HP, alat pindai | dijalankan |
| GD-421 | Lokasi RFID: Melihat rak tercatat dan tempat terakhir terbaca | Admin Gudang | komputer | dijalankan |
| GD-422 | Tag RFID: Mendaftarkan tag ke roll | Petugas gudang | komputer, HP, alat pindai | dijalankan |
| GD-424 | Ganti Tag: Mengganti tag yang rusak | Admin Gudang | komputer, alat pindai | dijalankan |
| GD-425 | Antrean Printer: Melihat antrean, membatalkan cetakan | Admin Gudang | komputer | dijalankan |
| GD-426 | Antrean Printer: Label gagal cetak dan cetak ulang | Admin Gudang | komputer | dijalankan |
| GD-427 | Antrean Printer: Memindahkan cetakan ke printer lain | Admin Gudang | komputer | dibaca kodenya |
| GD-429 | Monitor Gerbang: Kegiatan, antrean periksa, alarm, kesehatan | Admin Gudang | komputer | dijalankan |
| GD-431 | Perangkat RFID: Mendaftar dan mengatur pembaca, gerbang, printer | Admin | komputer | dijalankan |

### HP dan sinyal

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| GD-432 | Antrean kirim: Bekerja tanpa sinyal lalu tersambung lagi (ambil barang) | Petugas gudang | HP | dijalankan |
| GD-433 | Antrean kirim: Aksi tersimpan yang ternyata ditolak server | Petugas gudang | HP | dijalankan |
| GD-435 | Sinyal lemah: Jawaban server hilang di jalan sesudah roll tersimpan | Petugas gudang | HP | dijalankan |
| GD-436 | Tombol Kembali: Tombol Kembali HP dan panah kembali di layar | Petugas gudang | HP | dijalankan |
| GD-438 | Notifikasi: Daftar notifikasi, saring, tandai dibaca | Petugas gudang | komputer, HP | dijalankan |
| GD-439 | Cari dan layar kosong: Mencari pekerjaan dan menu; tidak ada hasil | Petugas gudang | komputer, HP | dijalankan |
| GD-440 | Ketuk dua kali: Tombol Tambah di Terima terketuk dua kali tanpa sengaja | Petugas gudang | HP | dijalankan |
| GD-441 | Tugas saya: Membuat, menyelesaikan, membuka lagi, membatalkan tugas | Petugas gudang | komputer, HP | dijalankan |
| GD-442 | Absen: Absen masuk dan keluar, cuti, lembur, slip gaji | Semua petugas | komputer, HP | dijalankan |
| GD-443 | Pilih gudang: Mengganti lokasi kerja di kepala layar | Admin Gudang | komputer, HP | dijalankan |
| GD-444 | Meja Gudang: Admin Gudang memutuskan barang tidak sesuai, transfer, opname, dan tahanan dari HP | Admin Gudang | komputer, HP | dijalankan |

### Tugas, kabar, absen

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| GD-446 | Kotak Kerja: Melihat pekerjaan yang menunggu saya, mencari, menyaring jenis, membuka lewat tombolnya | Petugas gudang | komputer, HP | dijalankan |
| GD-447 | Kotak Kerja: Melihat yang sudah saya selesaikan dan yang saya minta ke orang lain | Semua peran gudang | komputer, HP | dijalankan |
| GD-448 | Meja Gudang: Melihat semua antrean gudang dalam satu layar dan langsung bertindak | Admin Gudang | komputer, HP | dijalankan |
| GD-449 | Meja Gudang: Memutus kendala, transfer, opname, dan barang ditahan langsung dari HP | Admin Gudang | HP | dijalankan |
| GD-451 | Tugas pribadi: Membuat tugas sendiri dengan tenggat dan daftar periksa, mencentang, mengomentari, selesai, buka lagi, batal | Semua peran gudang | komputer, HP | dijalankan |
| GD-452 | Tugas dari atasan: Menerima tugas dari manager, menyelesaikan, dikembalikan untuk diperbaiki | Petugas gudang | komputer, HP | dijalankan |
| GD-454 | Obrolan: Menulis pesan di dokumen (misalnya "roll belum ketemu") dan dibaca orang kantor | Petugas gudang | komputer, HP | dijalankan |
| GD-457 | Absen: Absen masuk dan pulang dari HP dengan lokasi | Semua peran gudang | komputer, HP | dijalankan |
| GD-460 | Pencarian: Mencari dokumen lewat nomor atau nama mitra (Jejak Dokumen) | Petugas gudang | komputer | dijalankan |
| GD-462 | Tanya KN: Menjalankan pertanyaan siap pakai: barang masuk hari ini, kiriman hari ini, stok menipis, stok lambat, PO terlambat, kedatangan minggu ini, stok per dye lot | Admin Gudang | komputer | dijalankan |
| GD-466 | Beranda: Melihat ringkasan gudang hari ini | Petugas gudang, Admin Gudang | komputer | dijalankan |
| GD-467 | Tanda tangan digital: Menandatangani surat dan mengirim dokumen ke mitra | Petugas gudang | komputer | dibaca kodenya |

### Data gudang dan laporan

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| GD-469 | Data Gudang: Melihat gudang, fungsi, isi per PT, dan siapa yang boleh memakai | Petugas Gudang, Admin Gudang | komputer | dijalankan |
| GD-473 | Susunan rak: Menambah, mengubah, dan menghapus rak; mengatur kapasitas | Admin Gudang | komputer | dijalankan |
| GD-474 | Rak penuh: Menaruh roll ke rak yang sudah penuh | Petugas Gudang | komputer, HP, alat pindai | dijalankan |
| GD-475 | Saran rak: Mendapat saran rak saat menaruh roll | Petugas Gudang | komputer, HP | dijalankan |
| GD-476 | Alamat tak terdaftar: Membetulkan roll yang tercatat di rak yang sudah tidak ada | Petugas Gudang | komputer | dijalankan |
| GD-477 | Aturan gudang tujuan: Gudang hanya menerima grade, barang, atau PT tertentu | Petugas Gudang, Admin Gudang | komputer, HP | dijalankan |
| GD-478 | Pengiriman: Surat Jalan dan daftar kemasan, Surat Pengambilan, Rekap Pengiriman, Manifest Kendaraan | Petugas gudang | komputer | dijalankan |
| GD-480 | Pindah gudang, retur, makloon: Surat Jalan Transfer, Nota Retur Beli, Nota Retur Antar-PT, SPK Makloon, Surat Jalan Bahan Makloon | Petugas gudang | komputer | dijalankan |
| GD-483 | Dokumen lain: Pesanan, penawaran, PO, permintaan pembelian, RFQ, faktur, kontrabon, pesanan khusus, biaya masuk, SPK sample | Petugas gudang | komputer | dijalankan |
| GD-484 | Dokumen lain: Surat Jalan Barang Keluar Manual dan Surat Rekap Perjalanan | Petugas gudang | komputer | dibaca kodenya |
| GD-487 | Label roll: Mencetak ulang label satu atau banyak roll, pindah printer | Petugas gudang, Admin Gudang | komputer, HP, alat pindai | dijalankan |
| GD-489 | Pusat Export: Mengunduh data gudang ke Excel/CSV: roll, mutasi, lot, saldo, surat jalan, kedatangan, tugas, transfer, opname, inspeksi, rak, RFID, kiriman, perbaikan | Petugas gudang, Admin Gudang | komputer | dijalankan |
| GD-491 | Mutasi dan kartu stok: Melihat barang masuk/keluar per periode dan kartu per barang | Petugas gudang, Admin Gudang, QC | komputer | dijalankan |
| GD-492 | Analitik stok: Melihat barang cepat, lambat, mati, umur stok, unduh CSV | Admin Gudang | komputer | dijalankan |
| GD-493 | Mitra dan pemasok: Skor mitra makloon, skor pemasok (tepat waktu, ditolak), selisih pemasok | Admin Gudang | komputer | dijalankan |

### Izin dan pengaturan

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| GD-495 | Petugas gudang: Yang boleh: terima dan hitung barang, taruh rak, ambil, muat, kirim, potong, opname, transfer, bahan makloon, perbaikan, barang BS, cetak, unduh | Petugas gudang | komputer | dijalankan |
| GD-496 | Petugas gudang: Yang tidak boleh: menyetujui transfer/opname/retur beli, melepas barang ditahan, melihat harga | Petugas gudang | komputer | dijalankan |
| GD-500 | Admin Gudang: Yang boleh lebih: memutus kendala, menyetujui transfer dan opname, melepas karantina, membuat SPK inspeksi, mencetak ulang label, mengubah struktur gudang | Admin Gudang | komputer | dijalankan |
| GD-503 | Sopir: Yang boleh: melihat kiriman, mengurutkan tujuan, telepon, WhatsApp, navigasi, mencatat tiba, tugas pribadi, absen | Sopir | komputer, HP | dijalankan |
| GD-506 | QC: Yang boleh: antrean kedatangan, SPK, cek acak stok, lepas tahanan, foto cacat, cetak SPK, unduh CSV SPK, buat perbaikan | QC | komputer, HP, alat pindai | dijalankan |
| GD-507 | MD Quality: Yang boleh: warna dan handfeel, keputusan mutu, potongan cacat retur, buat perbaikan, cetak nota retur | MD Quality | komputer, HP | dijalankan |
| GD-508 | Lingkup gudang: Petugas hanya melihat dan mengerjakan gudang tempat ia ditugaskan | Petugas gudang | komputer, HP | dijalankan |
| GD-509 | Lingkup PT: Petugas hanya mengerjakan PT tempat ia ditugaskan | Petugas gudang | komputer | dijalankan |
| GD-510 | Penerimaan barang: Kelebihan yang diterima 2%, tolak melebihi sisa PO, toleransi total roll 2%, toleransi label 2%, hitung tanpa melihat angka surat jalan (nyala), surat jalan pemasok wajib (peringatan), cara mencatat (cara lama), tag RFID saat scan (nyala), satuan pemasok | Admin, manager | komputer | dibaca kodenya |
| GD-511 | Baca surat jalan: Baca otomatis (bawaan MATI), model, ukuran foto, anggaran 75 USD/bulan, pola nomor PO, rincian roll (nyala) | Admin, manager | komputer | dibaca kodenya |
| GD-512 | Nomor lot: Wajib nomor lot pemasok dan nomor celup (peringatan), status lot baru (karantina) | Admin, manager | komputer | dibaca kodenya |
| GD-515 | Konversi satuan: Peringatan 2%, tolak 5%, boleh lewat dengan alasan, desimal 2 | Admin, manager | komputer | dibaca kodenya |
| GD-517 | Mutu: 4-point (nyala), batas poin A 20 dan B 40, grade otomatis dari poin (mati), jarak titik 15 yard, minimal 10 titik, kode cacat, petugas ambil SPK sendiri (nyala), alasan minimal 15 huruf | Admin, manager | komputer | dibaca kodenya |
| GD-518 | Mutu: Persen roll wajib dicek: QC 100%, MD Quality 0% (minimal 1 roll); beda warna = tahan, beda handfeel = peringatan, tutup SPK dengan roll ditahan = peringatan | Admin, manager | komputer | dibaca kodenya |
| GD-519 | Memilih stok dan potong: Urutan lot (terlama dulu), campur lot, satu gudang dulu, potong minimal 0,5; susut potong tanpa alasan 3%, roll sisa di bawah 2, tanda kuning 120 menit dan merah 240 menit | Admin, manager | komputer | dibaca kodenya |
| GD-521 | Retur: Batas retur 21 hari (pelanggan dan pemasok), foto wajib saat ajukan/setuju/periksa/selesai (semua mati), pemeriksaan dua tahap (nyala), foto minimal 1, terlambat kembali 7 hari, harga per grade | Admin, manager | komputer | dijalankan |
| GD-522 | Makloon: Toleransi hasil 3%, toleransi kirim 3%, klaim otomatis (nyala), kontrak (peringatan), ingatkan 2 hari sebelum tenggat, roll BS bernilai nol, kiriman sebagian ditahan dari pembukuan | Admin, manager | komputer | dijalankan |
| GD-523 | Dua orang: Berapa orang untuk menyetujui transfer, opname, klaim makloon, hapus BS, barang keluar manual, stok awal | Admin, manager | komputer | dibaca kodenya |
| GD-524 | Laris dan lambat: Jendela hitung 90 hari, 20% terlaris, 20% lambat, titik pesan ulang 300, kelompok umur 30/60/90/180 | Admin, manager | komputer | dibaca kodenya |
| GD-525 | Data Gudang: Membuat, mengubah, menonaktifkan gudang; kapasitas rak; dipakai bersama atau khusus PT | Admin Gudang | komputer | dijalankan |
| GD-526 | Grade Mutu: Melihat daftar grade | Admin Gudang | komputer | dijalankan |
| GD-527 | Printer: Melihat printer hidup/mati dan label yang tertahan | Petugas gudang, Admin Gudang | komputer, HP | dijalankan |
| GD-528 | Kendaraan: Data kendaraan, catat perjalanan dan biaya, rekap per kendaraan | Petugas gudang, Admin Gudang | komputer, HP | dibaca kodenya |
