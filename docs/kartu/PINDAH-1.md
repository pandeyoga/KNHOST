# Kartu pekerjaan: pindah gudang tahan server mati

> Paket PINDAH-1 (29 Des 2026), dari temuan saat menguji PEMENUHAN-1. Pekerjaannya tidak baru; hanya satu tombol yang baru dan menunggu jawaban pemilik (bagian 10).

## 1. Pekerjaannya
id: `pindah_gudang.ajukan`, `pindah_gudang.berangkatkan`, `pindah_gudang.terima`, `pindah_gudang.putuskan`, `pindah_gudang.batal`
Kejadian usahanya: barang dipindah ke gudang lain; server mati saat pindahannya dibuat, dan rollnya "dipesan" selamanya oleh pindahan yang tidak pernah ada.

## 2. Sudah ada?
Perintah yang dijalankan: `python scripts/guardrails/verify_pintu_pekerjaan.py --cari pindah` dan pencarian `niat.mulai` di `backend/services`.
Yang ditemukan dan mengapa bukan pekerjaan yang sama: penerimaannya sudah memakai niat (`terima_pindah`, P2-B), tolak/batal/kirim memakai kunci berniat (G7-T2). Pembuatan dan pengembalian belum; keduanya kini memakai
pola yang sama, tanpa pola baru.

## 3. Pintu resminya
Fungsi di server: `services/pindah_gudang.py:buat` (dulu di dalam rutenya), `transfer_receipt_service.receive` dan `resolve`, `routers/transfers._kunci_pindahan`.
Layar yang mengisi formulirnya: Transfer di Operasi Gudang (komputer) dan Transfer di HP gudang; tidak berubah.

## 4. Siapa lagi yang memanggil
Komputer dan HP: `POST /api/transfers`, kini membawa kunci tekanannya. Alat pindai dan gerbang masuk: `transfer_receipt_service.receive`, tidak berubah. Potong sample (`cutting_service`) dan antar-PT (`interco_service`) membuat
pindahannya sendiri di bawah kuncinya masing-masing. Pusat Persetujuan dan Meja Gudang: setujui dan tolak yang sama. Tanya KN dan impor: tidak ada. Tugas otomatis: penyapu niat.

## 5. Yang ikut berubah
| Langkah | Sebelumnya | Sekarang |
|---|---|---|
| Buat (jumlah, pilih roll, roll pesanan, beberapa PT) | mati di tengah = roll tertahan tanpa pindahan; dikirim dua kali = dua pindahan | niat `buat_pindah` beserta id dan nomornya ditulis dulu; diteruskan jadi pindahan yang sama, atau semua rollnya dilepas |
| Setujui, siapkan, kirim | pesanan pemilik rollnya batal: pindahannya tetap jalan dan berakhir "Selesai" tanpa satu roll pun pindah | semua rollnya lepas: ditolak, layarnya menyuruh membatalkan. Sebagian: yang lepas keluar dari dokumen saat dikirim, tercatat di `roll_lepas` |
| Terima penuh, sebagian, rusak | sudah utuh | sama; menekan lagi sesudah semuanya masuk tidak mencatat penerimaan kosong |
| Tidak tiba | dua orang melapor bersamaan = dua laporan; ternyata tiba = laporannya terbuka selamanya | satu laporan; ternyata tiba = laporannya ditutup sebagai diterima |
| Kembalikan ke gudang asal | mati di tengah = roll bebas, saldo dan catatannya tidak; roll pesanan yang sudah dilepas ke gudang turun menjadi "dipesan" | di bawah kunci pindahannya (`transfer_return`), diteruskan penyapu; status pesanannya kembali seperti semula |
| Tolak, batal, batal di jalan, terima kembali | utuh, tetapi roll pesanan yang sudah dilepas tetap bertanda pindahan yang batal | tandanya ikut dicabut |
| Tukar roll pesanan selagi menunggu | roll lama tetap ikut dokumennya | roll lama keluar dari dokumen saat dikirim; selagi ada roll baris itu yang di jalan, tukar roll ditolak (dulu, saat sebagian sudah diterima, pesanan 60 bisa memegang 90) |
| Pesanannya batal, kedaluwarsa, atau reservasinya dilepas selagi rollnya di jalan | reservasi dilepas: rollnya tiba "dipesan" oleh pesanan draf, tanpa alokasi | rollnya diserahkan ke pindahannya saat itu juga dan tiba sebagai stok bebas |

Stok per PT dan nilainya tidak berubah di langkah mana pun; tidak ada jurnal. Kabar ke orang dan cetakan: tidak berubah.

## 6. Cara membatalkannya
Lewat: `pindah_gudang.batal`, tidak berubah. Pembuatan yang terhenti: Lanjutkan atau Batalkan proses di Posting Gagal.
Roll tertahan yang keliru dilepas: ajukan pindah gudangnya lagi (`pindah_gudang.ajukan`), rollnya ditahan kembali.
Permintaan beberapa PT yang sebagian pindahannya sudah disetujui atau berjalan saat sisanya gagal: yang berjalan dibiarkan, sisanya dilepas, dan pembuatnya dikabari untuk mengajukan sisanya. "Batalkan proses"
ditolak dan menunjuk ke Pindah Gudang.
Yang dikembalikan: roll di gudang asal, atau komitmennya ke pesanan bila memang milik pesanan.

## 7. Cara lama yang ditutup di perubahan yang sama
Pembuatan di dalam rute (`routers/transfers._buat_satu`) dihapus; pindah ke `services/pindah_gudang.py`.

## 8. Angka yang terpengaruh
Tidak ada rumus yang berubah.

## 9. Jalur tidak lancar
Mati di tengah, dua orang (jeda -250 sampai +250 ms), dan pesanan yang batal, sebagian batal, atau rollnya ditukar di tiap tahap: `scripts/uji_mati/pindah_gudang.py mati|balap|batal`. Sesudah tiap percobaan diperiksa jumlah dan
nilai stok per PT, saldo tiap gudang, mutasi, dan roll yang tertahan. Di GitHub: `tests_mem/test_PINDAH1_pindah_gudang.py`.
Data lama: tidak diubah. `scripts/cek_data_2026_12_29_roll_pindah_tertahan.py` hanya membaca dan menyebut nomor rollnya. Bulan sudah ditutup: tidak ada jurnal.

## 10. Yang belum pasti
* **Tombol "Lepaskan roll yang tertahan"** (`pindah_gudang.lepas_tertahan`) menunggu jawaban pemilik: siapa yang boleh, dan apakah memang di layar Transfer. Yang dibuat: orang yang boleh membatalkan transfer, dengan alasan, tercatat di jejak
  audit. Roll yang tercatat di jalan tidak dicentang sendiri: orangnya mencentang bila barangnya sudah terlihat di gudang itu.
* Pesanan yang batal selagi rollnya di jalan: rollnya diteruskan ke gudang tujuan dan tersedia di sana, seperti sebelumnya.

## Sisa tinjauan PEMENUHAN-1 yang ikut dibetulkan
* Lanjutkan dan Batalkan di Posting Gagal yang terbentur dokumen yang sedang dipakai orang lain tetap menunggu, tidak ditulis gagal (`niat.belum_jadi`). Keputusan yang diambil: yang tadinya diminta batal tetap dibatalkan oleh
  penyapu (`minta_batal`), tidak dijalankan; orang yang kemudian menekan Lanjutkan mengalahkannya.
* Alasan permintaan yang tidak jadi tidak lagi berbunyi ganda.

## Sambungan untuk alur transit (menunggu persetujuan pemilik, tidak dibangun)
Yang sudah siap dipakai dari picking list: `pindah_gudang.buat` bisa dipanggil layanan lain di dalam kunci pesanan, tahan mati, dan menerima roll pesanan yang sudah dilepas ke gudang. "Batal saat dibawa ke transit" = batal di jalan
lalu terima kembali. "Tiba kurang" = lapor tidak tiba lalu kembalikan. Gerbang keluar sudah mengenali pindahan yang tertaut pesanan.

Yang masih perlu, dan tempatnya:
1. **Roll yang sudah diambil.** `transfer_receipt_service.SO_TRANSFERABLE` menolak pesanan yang sudah mulai diambil. Membukanya harus bersama nomor 2, karena tanpa itu pindaiannya hilang.
2. **Tugas ambil ikut pindah beserta pindaiannya.** `_rehome_allocation` memindah alokasi lalu menyamakan tugasnya lewat `_regen_tasks`, yang membuat tugas baru di gudang tujuan tanpa pindaian. Perlu tugas yang membawa `scan_log`, dan dibelah
   bila yang dibawa baru sebagian.
3. **Persetujuan.** Pindahan sekarang selalu lahir "menunggu persetujuan". Yang lahir dari picking list tidak menunggu siapa pun; itu keputusan pemilik dan pengaturan, bukan jalan pintas di `buat`.
4. **Beberapa pesanan sekali bawa.** `buat` mengenal satu pesanan per permintaan (`kepala.pesanan`). Picking list gabungan perlu pesanan per bagian; bentuk `bagian` sudah memungkinkannya.
5. **Isi yang lepas.** `isi_berangkat` mengeluarkan roll yang lepas saat dikirim. Untuk transit, picking list susulannya harus lahir dari kejadian itu.
