# G4-B — Barang retur sekarang di mana, dan sudah sampai mana
Status: selesai dikerjakan, menunggu tinjauan.

## Yang berubah untuk pengguna
- **Kolom dan saringan "Posisi"** di daftar retur pelanggan dan retur ke pemasok, di komputer dan di HP sales. Contoh: "Dibawa sopir
  Kurniawan ke Jakarta · Gudang Sukacita, kira-kira tiba 25 Des 2026", "Menuju UD Grey Kain Cimahi, terlambat 35 hari".
- **Kartu posisi di rincian retur**: barangnya di mana, siapa pemegangnya, sejak kapan, kira-kira tiba, langkah berikutnya, dan siapa yang
  mengerjakannya. Kalimatnya sama di layar sales, gudang, dan sopir.
- **Satu linimasa** (`ReturnTimeline`) untuk retur jual dan beli: diajukan, disetujui, dijemput atau dikirim, tiba di gudang mana, diperiksa,
  keputusan, lalu nota kredit, barang pengganti, atau jawaban pemasok. Linimasa kedua di tab Logistik dan di retur beli dihapus.
- **HP sopir**: retur yang masih di truk tetap tampil sebagai "Bawa ke gudang" sesudah semua tujuan didatangi, dan hilang sesudah dipindai gudang.
- **Kabar** hanya saat barangnya berpindah: sales pemilik pesanan, petugas gudang tujuan, pengatur pengiriman (harus menjadwalkan), dan
  pemutus barang (sesudah diperiksa). Satu tahap satu kabar walau rollnya dipindai satu per satu; pelakunya tidak dikabari.
- **Obrolan dokumen** terpasang di pengiriman, perjalanan (juga HP sopir), dan ongkir.
- **Papan Rencana kirim** muat di 1366 px: kolom Barang tidak lagi tertutup tombol, dan yang panjang berakhir dengan "…".
- **Ongkir retur tidak bisa berjurnal ganda** bila tombol Simpan tertekan dua kali atau disimpan dua orang.

## Isi teknis
- `services/posisi_retur.py` membaca kejadian yang sudah ada (`roll_locations`, `journey_events`, `jemput`, `return_shipment`, perjalanan, kiriman
  retur); tidak ada isian posisi baru. Saringan `?posisi=` dikerjakan server (`posisi_retur_saring.py`), tahapnya di `tahap_retur.py`.
- "Dibawa sopir" pada retur dua tahap sekaligus memindahkan pemegang resminya lewat `return_journey_service.scan`, satu-satunya penulis lokasi.
- Perkiraan tiba: tanggal perjalanan atau rencana, lama kirim di daftar Ekspedisi, lalu pengaturan `returns.perkiraan_hari_ekspedisi` (3) dan
  `returns.perkiraan_hari_antar_gudang` (1). Tidak menahan langkah apa pun.
- Akses: linimasa dan posisi memakai izin dan pagar rincian returnya; gudang, QC, dan sopir tidak menerima langkah uang; nama pemasok
  mengikuti izinnya. Kabar retur ke pemasok tidak menyebut nama pemasok.
- `return_logistics_service.pegang`: simpan ongkir, balik jurnal, dan tolak retur memakai kunci pesanan yang sama.

## Bukti
| Yang dibuktikan | Sebelum | Sesudah |
|---|---|---|
| Dua simpan ongkir bersamaan, MongoDB asli, 13 retur | 3 retur berakhir dengan 2 jurnal berlaku | 0; yang telanjur ganda ikut dirapikan (dibalik, tidak dihapus) |
| Retur berposisi di daftar | 0 dari 31 jual, 0 dari 16 beli | 31 dari 31 dan 16 dari 16; jumlah per saringan pas |
| Linimasa retur beli | tidak ada di server | ada, komponen yang sama |

- Alur nyata di server uji (SRET-00033, SRET-00034): ajukan, setujui, jadwalkan, sopir berangkat, dibawa berfoto, diterima Jakarta, dikirim ke
  Rancamalang, tiba, uang diproses, diperiksa, diputus, selesai. Di peramban SRET-00034 dilihat sales (1366 dan 390 px) dan sopir (390 px) per
  tahap; gudang melihatnya di daftar HP. Rincian gudang dan QC di HP dilihat pada SRET-00027 dan SRET-00032. Tidak ada galat atau lebar meluber.
- Alur itu membuka satu kekeliruan yang ikut dibetulkan: sesudah barang dipindah, langkah "Tiba di Jakarta" memakai jam dan petugas Rancamalang.
- Uji server, pohon gabungan `b259679d`: berkas unit ini + `G2-D_simpan` + nama pemasok 74 lulus; QC, kirim retur beli, sopir, ongkir kiriman 32
  lulus. Sebelum penggabungan 270 uji retur, gudang, Finance, dan unit ini lulus. Uji ongkir pada kode lama: 4 dari 4 merah.
- Uji layar: 77 lulus (6 berkas, kode akhir). Uji HP sopir dan urutan linimasa ditulis dulu dan merah; sebagian uji layar lain ditulis sesudah layarnya.
- Penjaga pada pohon gabungan lulus: komponen baku, hak roll, hari WIB, keputusan sekali, nama modul, izin server dan layar, teks pengaturan, posting.
- Masih merah, bukan dari unit ini: `sopirHp.test.js` (1 uji, mengharap isi permintaan berangkat sebelum G4-A) dan batas panjang
  `special_orders.py` serta `kb3Opname.test.js`.

## Keputusan yang diambil
- Kabar "penjemputan dijadwalkan" tidak dikirim ke sales, hanya tampil di posisi.
- Retur dua tahap yang uangnya selesai lebih dulu tetap bisa dijadwalkan jemput selama barangnya masih di pelanggan.
- Kabar untuk gudang dikirim ke petugas gudangnya; pemegang izin memindai yang tidak bekerja per gudang hanya bila gudang itu tanpa petugas.
- Data uji: `returns.alur_dua_tahap` dinyalakan untuk Sukacita di database uji unit ini.

## Belum
- Saringan posisi belum diikuti unduhan Excel; layar mengatakannya dan CSV bisa dipakai.
- Retur alur lama tidak bisa dipindah antar gudang lewat kiriman retur (aturan lama, tidak diubah).
- Dua perubahan kecil terakhir hanya teruji lewat uji layar, belum dilihat di peramban (jatah bangunan habis): kalimat Posisi di daftar tidak lagi
  dipotong dua baris, dan di linimasa ringkas waktu ditulis sebelum "Lalu tiba di …".
- Gudang tidak lagi melihat retur sesudah selesai (aturan lama untuk petugas gudang, tidak diubah).
- Ongkir: obrolannya diuji lewat uji layar saja, karena database uji belum punya catatan ongkir perjalanan.
