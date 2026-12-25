# G4-B — Barang retur sekarang di mana, dan sudah sampai mana
Status: `implemented_pending_review` (putaran 2, menjawab lima temuan peninjau dan catatan kecilnya).

## Yang berubah untuk pengguna
- **Posisi barang retur** di daftar, rincian, dan HP: di mana, siapa pemegangnya, sejak kapan, kira-kira tiba, langkah berikutnya dan siapa yang
  mengerjakannya. Kalimatnya sama di layar sales, gudang, dan sopir. Satu linimasa untuk retur jual dan retur beli.
- **Ongkir retur tidak bisa tercatat dobel** walau server mati di tengah atau dua orang menyimpan bersamaan. Yang terputus diteruskan sendiri.
- **Tujuan truk selalu benar**: posisi mengikuti perjalanan yang benar-benar menjemput, juga sesudah dijadwalkan ulang.
- **HP sopir menampilkan persis yang masih di truknya**: "Bawa ke gudang", "tinggal 1 dari 2 roll", lalu hilang tepat sesudah roll terakhir dipindai
  gudang. Tidak muncul lagi saat barangnya dikirim lewat ekspedisi.
- **Retur ditolak di tengah jalan punya jalan pulang.** Masih terjadwal: hilang dari tugas sopir dan sopirnya dikabari. Sudah di truk: "Dibawa sopir
  Dadang Uji, harus kembali ke pelanggan", sopir memotret lalu menyerahkan, atau gudang menerimanya dulu. Surat jalan kembalinya terbit sendiri.
- **Ongkir retur yang ditolak**: belum ada truk yang jalan, ongkirnya dibatalkan. Truknya sudah jalan, ongkirnya tetap dan Finance diminta memeriksa,
  dengan tombol "Batalkan ongkir".
- **Kabar**: "tiba" menyebut jumlah akhir ("2 roll sudah diterima gudang"), "dibawa sopir" tidak dikirim bila gudang sudah memindai lebih dulu.
- **Excel mengikuti saringan Posisi**, isinya sama dengan daftar dan CSV.

## Isi teknis
- `services/ongkir_retur_niat.py`: ubah, pindah PT, dan pembatalan ongkir adalah niat (`services/niat.py`, pola G4-A): balik jurnal lama, jurnal baru,
  tulis retur. Bulan buku kedua PT diperiksa sebelum ada yang dibalik.
- `services/jemput_niat.py`: hasil jemputan, penolakan, dan pengembalian juga niat, sehingga perjalanan dan kendaraannya tidak menggantung.
  Surat jalan kembali (`kind: return_back`) dibuat lewat `shipment_service.catat_kirim_balik`.
- `posisi_retur.di_truk` menghitung per roll dari pemegangnya. Lokasi roll tetap hanya ditulis `return_journey_service.scan`.
- `posisi_retur_saring.py`: tiap tahap dibaca lewat indeks, dan "tuntas" dihitung sebagai sisanya. Tiga indeks baru di retur jual dan retur beli
  (tidak unik, tanpa isian baru pada data lama).
- Akses: kabar retur beli tidak menyebut nama pemasok; hanya sopir perjalanan itu yang bisa menyerahkan lewat HP; gudang mengikuti wilayahnya.

## Bukti
| Yang dibuktikan | Kode sebelumnya | Sekarang |
|---|---|---|
| Server mati saat ongkir diubah, MongoDB asli | 8 dari 10 titik berakhir salah, penyapu tidak menemukannya | 13 dari 13 titik pulih |
| Pindah PT, dan ditolak, dimatikan di tiap tulisan | — | 12 dan 10 titik pulih |
| Sopir menekan "dibawa", dimatikan di tiap tulisan | 4 titik menggantung | 8 dari 8 pulih |
| Tidak terambil, ditolak (terjadwal dan di truk), dikembalikan | — | semua titik pulih |
| Uji baru unit ini (ongkir 27, truk 16, posisi 10) | ongkir 18 merah, truk 16 merah, posisi 4 merah (2 di antaranya karena fungsinya belum ada) | 53 lulus |
| Bersamaan, MongoDB asli, 6 ulangan per kasus: tiga simpan ongkir; ubah dan tolak; sopir dan gudang mengembalikan; dibawa dan tolak | — | 24 dari 24 benar |
| Dokumen dibaca untuk daftar "tuntas" jual, PT dengan 24.000 retur | 24.000 | 25 per halaman, 2.179 untuk jumlahnya |
| Sama, "di gudang" beli | 23.610 | 25 per halaman |

- Di pohon gabungan `987cfcd2`: uji unit ini, akun kontrol, sopir G4-A, unduhan, pemegang retur (118 uji), dan uji mati ongkir,
  dibawa, dikembalikan, ditolak terjadwal lulus.
- Sebelum digabung: RQC2 sampai RQC10, isi retur G6-C, bagian gudang G4-A, nama pemasok, cakupan pemilik, G8-B lulus. Uji layar: 9 berkas, 59 lulus.
- `test_GB_G4-A_p3_sopir.py` pernah 4 merah sekali: uji itu mencari tulisan "12.345" di seluruh jawaban server. Diulang di kode yang sama 15 lulus, dan
  15 lulus juga di kode lama. Dugaan saya angkanya kebetulan muncul di jam pembuatan; belum dipastikan.
- Peramban: HP 390 px dengan dua akun sopir (bawa ke gudang, tinggal 1 dari 2 roll, harus dikembalikan, difoto dan diserahkan, lalu hilang), sales, dan
  gudang; rincian retur di 1366 px sampai tab ongkir. Tidak ada galat dan tidak ada yang meluber.

## Keputusan yang diambil
- Ongkir truk yang sudah jalan tidak dibatalkan sendiri saat returnya ditolak, karena mungkin memang harus dibayar. Finance yang memutuskan.
- Retur tidak bisa ditolak selama bulan buku PT penanggung ongkirnya terkunci. Pesannya menyebut sebabnya.
- Surat jalan kembali terbit saat barangnya diserahkan, satu per penyerahan. Barang retur ditolak yang mampir ke gudang tidak masuk stok kita.
- Perjalanan yang jadi kosong karena returnya ditolak ikut dibatalkan, atau selesai bila truknya sudah jalan.
- Retur beli: kabarnya sama untuk semua penerima, jadi nama pemasok tidak ditulis sama sekali.
- Tidak ada isian "tahap" baru yang disimpan: data lama langsung tersaring benar tanpa migrasi.

## Belum diuji (untuk uji besar)
- Uji server tetangga di pohon gabungan, selain yang disebut di atas. Layar gabungan belum dibangun; peramban dilihat sebelum digabung.
- Uji mati "tidak terambil", "ditolak di truk", pindah PT ongkir, dan ongkir retur ditolak tidak diulang sesudah digabung.

## Ditampung
- Saringan "Harus dikembalikan" (jual) masih membaca ±3.500 dari 24.000 dokumen per halaman, karena syaratnya melihat lokasi tiap roll.
- Retur alur lama tetap tidak bisa dipindah antar gudang lewat kiriman retur (aturan lama).
