# Kartu pekerjaan: lot pemasok, kamus pemasok, dan roll surat jalan yang dicatat dua kali

> Paket BM-1 (29 Des 2026). Membetulkan empat kesalahan di pintu yang sudah ada. Tidak ada alamat, layar, atau catatan baru. Yang baru dua pertanyaan lewat pintu yang sama: "roll yang tadi, atau roll lain?" dan "ada berapa roll di lantai?".

## 1. Pekerjaannya
id: `barang_datang.hitung`, `barang_datang.terima`, `surat_jalan_pemasok.catat`
Kejadian usahanya: satu truk pemasok membawa beberapa lot dan beberapa warna, dan bisa dihitung dua petugas sekaligus.

| Dulu | Sekarang |
|---|---|
| Semua kartu lot satu kedatangan memakai nomor lot pemasok yang pertama | Tiap kartu lot memakai nomor lot rollnya sendiri |
| Roll yang lotnya tidak diketik diberi lot baris pertama saat ditutup | Memakai lot di daftar rollnya, lalu lot baris surat jalannya. Nomor yang diketik orang untuk seluruh penerimaan selalu dipakai; hanya tebakan yang boleh dikosongkan |
| Kamus hasil belajar mengingat kode pemasok saja, jadi RED dikenali sebagai barang biru dan dianggap pasti | Kode atau nama diingat beserta warnanya. Yang ragu ditandai perlu dicek, dan barisnya menyebut sebabnya |
| Kode di Barang Pemasok dianggap pasti walau warnanya beda | Warnanya dibandingkan utuh: BLUE bukan LIGHT BLUE, 12 bukan 112. Yang belum dicatat: perlu dicek |
| Dua petugas mencatat roll surat jalan yang sama: tercatat dua roll | Yang kedua ditolak dan diberi tahu nomor roll yang sudah ada |
| Label pemasok yang dipindai selalu menambah roll di luar daftar surat jalan | Mengisi nomor di daftar yang ukuran dan lotnya cocok; yang tidak cocok tetap di luar daftar |
| Roll diukur di komputer, lalu labelnya dipindai di HP: tercatat dua roll | Belum dicatat; layarnya bertanya "Ini roll yang tadi, atau roll lain?". "Roll yang tadi" melekatkan nomor labelnya ke roll itu, "Roll lain" mencatat seperti biasa |
| Labelnya dipindai dulu, lalu roll itu diukur tanpa memilih nomornya (atau surat jalannya tidak punya daftar roll): tercatat dua roll | Pertanyaan yang sama. "Roll yang tadi" memakai hasil ukurnya untuk roll itu; selisih dari labelnya tersimpan. "Roll lain" mencatat seperti biasa |
| Roll yang tercatat dua kali tanpa ditanya (memilih nomor berikutnya di daftar, ukurannya beda lebih dari 2%, atau sesudah dua kali "Roll lain") ikut ditutup sebagai barang datang | Bila sebagian roll dicatat dari labelnya dan sebagian dari ukurannya, atau yang mencatat lebih dari satu orang, Selesai hitung bertanya "Ada berapa roll di lantai?". Angkanya beda: belum bisa selesai, dan pasangan yang mungkin roll yang sama ditunjukkan dengan pilihan Satukan (label tetap, ukuran dari hasil ukur) dan tombol batalkan. Sama: selesai, angka dan namanya tersimpan. Berlaku di Kedatangan (komputer, HP) dan Terima per PO |
| Kain kilo: "Roll yang tadi" selalu ditolak; di Terima per PO stoknya memakai berat label, PO-nya memakai hasil timbang | Stok, tugas, dan PO memakai hasil timbang yang sama |
| Label yang dipindai di HP saat sinyal mati ditolak dan harus dipindai lagi | Tersimpan di antrean HP. Bila perlu dijawab, pertanyaannya muncul sesudah terkirim: di layar hitungnya, atau di kartu antreannya. Selesai hitung menunggu antreannya kosong |
| Nomor roll pemasok yang mulai dari 1 lagi di lot lain ditolak kembar | Lotnya ikut dibandingkan. Label tanpa lot tidak bisa dibedakan, jadi tetap ditolak |
| Roll yang tertinggal karena server mati terlihat sudah dihitung dan bisa ikut masuk stok | Tidak terhitung, tidak tampil, bisa dicatat ulang, dan dibuang saat menekan Selesai hitung (Kedatangan) atau Selesai (Terima per PO) |
| Penolakan lot wajib menyebut nama kolom | Menyebut rollnya dan tombol yang harus ditekan |

## 2. Sudah ada?
Perintah yang dijalankan: `python scripts/guardrails/verify_pintu_pekerjaan.py --cari lot`
Yang ditemukan dan mengapa bukan pekerjaan yang sama: pintunya sudah ada dan dipakai. Kunci rollnya memakai `services/kunci_pesanan.py`, pembuangan roll yang belum sempat tercatat memakai cara yang sama
dengan `attach_roll_to_task`. Tidak ada kunci, kamus, atau koleksi baru; pegangan nomor label (`supplier_roll_claims`) hanya berubah isinya: lotnya ikut.

## 3. Pintu resminya
Fungsi di server: `services/goods_receipt_service.py:add_counted_roll`, `services/inbound_complete_service.py:complete_task`, `services/dn_rules.py:match_line`
Layar yang mengisi formulirnya: Kedatangan di komputer dan HP; Terima per PO ikut benar karena penutupnya sama.

## 4. Siapa lagi yang memanggil
Komputer, HP, dan alat pindai: lewat pintu yang sama. Tanya KN, impor, tugas otomatis, Pusat Persetujuan: tidak ada.
Jalan lain yang mencatat lot: hasil makloon, Barang Masuk Manual, dan Pendaftaran awal memakai satu pintu (`create_inbound_roll`). Yang diuji pintunya, bukan layarnya masing-masing: satu
kartu per nomor lot, tidak tertukar. Stok awal hanya dibaca kodenya. Nomornya disimpan sebagai dye lot; kolom lot pemasoknya kosong.

## 5. Yang ikut berubah
Kartu lot, telusur lot, dan klaim ke pemasok menyebut nomor yang benar. Jumlah stok, uang, jurnal, dan cetakan: tidak berubah.
Bila nomor lot pemasok diwajibkan (`lot.enforcement_mode` = tolak), roll tanpa nomor sekarang ditolak sebelum kedatangannya ditutup. Dulu lolos karena diberi nomor lot lain.

## 6. Cara membatalkannya
Lewat: batalkan roll saat menghitung, atau Ubah identitas di rincian lot. Keduanya tetap.
Yang dikembalikan: sama seperti sebelumnya.

## 7. Cara lama yang ditutup di perubahan yang sama
Alamat, tombol, dan layar yang dihapus: tidak ada; tidak ada pintu baru. Yang hilang adalah tebakan nomor lot dari baris pertama.

## 8. Angka yang terpengaruh
Tidak ada.

## 9. Jalur tidak lancar
Dua orang bersamaan dan server mati di tengah (MongoDB asli, barang PO): `scripts/uji_mati/terima.py sama`. Sebelum diperbaiki 7 dari 9 percobaan melahirkan dua roll, dan 3 dari 6 titik mati juga.
Sesudah servernya mati, roll itu terkunci paling lama 60 detik, lalu bisa ditekan lagi, juga bila roll lain sudah dicatat di antaranya.
Baru sebagian, lot kosong, lot wajib, warna baru, label dan daftar, roll tertinggal: `tests_mem/test_BM1_barang_masuk.py`.
Data lama: kartu lot yang terlanjur salah hanya didaftar (`scripts/cek_data_2026_12_29_lot_pemasok.py`), tidak ditulis. Bulan sudah ditutup: tidak berhubungan.

Sudah diukur lalu labelnya dipindai: uji yang sama, `terima.py sama` (dua orang menjawab bersamaan, server mati di tengah), dan `features/__tests__/bm1RollTadi.test.js` (dua tombol di komputer dan HP, antrean HP).

Kebalikannya, label dan ukuran yang ditekan dua orang pada saat yang sama, dan server mati sesudah hasil ukurnya tercatat tetapi jumlah tugasnya belum: di uji yang sama. Yang tertunda diselesaikan
tepat sekali oleh Selesai hitung. Memindai label dan mengukur tanpa nomor di satu baris bergantian; bila servernya mati, baris itu terkunci paling lama 60 detik.

Satukan: ukurannya dipindah lebih dulu, lalu roll hasil ukurnya dibatalkan. Server mati di tiap titik (`terima.py satukan`): stok, kedatangan, dan PO benar di semua titik. Di dua titik di dalam
"Batalkan roll" jumlah di tugas terimanya tertinggal; kelemahan tombol Batalkan yang sudah ada sebelumnya, belum dibetulkan di sini.

Berapa kali orangnya ditanya, 20 roll 50 yard dikerjakan satu orang (`test_dua_puluh_roll_sama_satu_orang`, dengan dan tanpa daftar roll sama hasilnya):

| Urutan | Ditanya | Tanpa aturan nomor 8 di bawah |
|---|---|---|
| Pindai dan ketik selang-seling | 2 | 19 |
| Tiap tiga pindai, satu diketik (label rusak) | 2 | 9 |
| Sepuluh diketik, lalu sepuluh dipindai | 2 | 10 |
| Sepuluh dipindai, lalu sepuluh diketik | 1 | 1 |

## 10. Yang belum pasti
Keputusan yang diambil dan bisa diubah pemilik:
1. Kamus lama yang tidak menyimpan warna, atau surat jalan yang warnanya tidak terbaca, hanya dianggap pasti bila di PO itu tidak ada warna lain dari artikel yang sama.
2. Kode atau nama yang berganti barang menjadi pasti lagi sesudah dipastikan dua kali.
3. Label yang ukurannya sama persis dengan daftar (beda paling banyak 0,05) dianggap roll itu. Yang ukurannya beda dicatat di luar daftar dan tampil sebagai selisih.
4. Kartu lot lama dibetulkan orang lewat Ubah identitas, atau sekaligus lewat skrip bila pemilik menyetujui sesudah melihat daftarnya.
5. Yang ditanyakan hanya roll tanpa label yang ukurannya sama (beda paling banyak 0,05 dari hasil ukurnya atau dari daftar surat jalan) dan lotnya sama atau salah satunya kosong. Bila ada beberapa, yang
   disebut nomor terkecil. Pada "Roll yang tadi" ukurannya tetap yang diukur orang; lot yang kosong diisi dari labelnya.
6. Pertanyaannya ditutup tanpa dijawab: tidak ada yang tercatat, dan labelnya bisa dipindai lagi.
7. Saat mengukur, yang ditanyakan hanya roll berlabel yang belum diukur dan dicatat orang lain, atau roll terakhir yang dicatat orang itu sendiri di baris yang sama. "Sama ukuran" antara label dan hasil
   ukur memakai toleransi yang sudah ada (`receiving.label_variance_tolerance_percent`, bawaan 2%).
8. Satu roll ditanyakan paling banyak sekali ke orang yang sama. Sesudah dua kali berturut-turut menjawab "Roll lain" tentang roll miliknya sendiri, orang itu tidak ditanya lagi tentang rollnya sendiri di
   baris itu. Keduanya batal begitu yang tercatat melebihi jumlah roll atau jumlah kain di surat jalan. Surat jalan tanpa jumlah tidak punya pengaman itu, jadi pertanyaannya tetap muncul.
   Yang lolos dari pertanyaan ini tertangkap di hitungan lantai (nomor 10).
9. Dua orang yang memakai satu akun dianggap satu orang.
10. Hitungan lantai diminta bila di satu kedatangan ada roll berlabel dan ada roll tanpa label, atau rollnya dicatat lebih dari satu orang. Satu orang dengan satu cara tidak ditanya. Jumlah yang tercatat baru disebut sesudah orangnya menjawab. Roll di lantai lebih sedikit:
    paling sedikit tiga pasangan ditunjukkan, urut dari yang ukurannya paling dekat, lalu yang dicatat paling berdekatan. Roll di lantai lebih banyak: ada roll yang belum dicatat.
11. Yang dibandingkan hanya lot yang tertulis di label atau diketik. Lot yang diisi dari surat jalan tidak membedakan roll, dan diganti begitu lot yang tertulis diketahui.
12. Yang tidak tertangkap: roll tercatat dua kali dan pada saat yang sama satu roll lain terlewat, sehingga jumlahnya kebetulan sama dan orangnya tidak menghitung ukurannya.
13. Dua roll yang sama-sama diketik dua orang tidak bisa disatukan, hanya dibatalkan salah satu: keduanya hasil ukur, jadi orangnya yang memilih ukuran yang benar.
14. Aplikasi HP yang masih versi lama hanya menampilkan kalimatnya, dan kalimat itu menyuruh menutup lalu membuka lagi aplikasinya. Aplikasi yang baru tidak menampilkan kalimat itu.
