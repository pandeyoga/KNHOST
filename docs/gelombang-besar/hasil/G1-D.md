# G1-D — Stok per kota, aturan lot di semua jalur, pemenuhan jujur

Status: `implemented_pending_review` (jalur stok). Cabang `kerja/G1-D`, dasar `0f05c380`; cabang kerja utama sudah digabung
sampai `e87c7ec2`. Tinjauan pertama: 3 temuan penting dan 4 kecil, semuanya dikerjakan (tabel di bawah).

## Yang berubah untuk pengguna
* **Lokasi = kota** di komputer dan HP. Stok, saringan, dan pencadangan memakai semua lokasi di kota itu.
* **Kota lebih dulu, umur lot kedua.** Barang diambil dari kota pilihan; di dalam satu kota lot tertua dulu.
* **Dikirim**, kota pilihan tidak cukup: diambil dari kota lain menurut urutan kota (pengaturan), dan layar menyebut kotanya.
* **Ambil sendiri** hanya dari kota itu. Kurangnya disebut, begitu juga stok di kota lain, dan sisanya bisa menunggu.
* **Toko wajib satu lot**: lot yang cukup di kota pilihan, lalu di kota lain, baru pilihan bagi kiriman, campur dengan
  persetujuan toko, atau tunggu. Aturan ini berlaku di pencadangan, pengisian kekurangan, ubah pesanan, pilih roll, Ganti
  Roll, dan Barang Keluar Manual.
* **Layar pemenuhan** hanya menawarkan roll yang benar-benar bisa dicadangkan, dan sebab penolakannya sesuai keadaan.

## Tindak lanjut tinjauan
| # | Hasil |
|---|---|
| 1 Kota kalah oleh umur lot | Beres: satu perencana di `roll_service` untuk pratinjau, pencadangan, dan saran "Genapkan" |
| 2 Tahanan lot tertinggal | Beres: semua perubahan kekurangan ditulis lewat `alokasi_pesanan.simpan_pesanan`; dijaga INV-LOT-01 |
| 3 Angka layar pemenuhan | Beres: layar dan pencadangan memakai `roll_service.roll_layak` yang sama |
| 4 Nomor lot persetujuan | Beres: harus lot yang ada pada barang itu |
| 5 "Toko sudah setuju" | Beres: hanya bagi yang boleh mencatat; yang lain membaca "minta sales mencatat persetujuan toko" |
| 6 Barang Keluar Manual | Beres: draf memberi peringatan, posting ditolak untuk toko wajib satu lot |
| 7 Ragam nama kota | Beres: Kota Banjar dan Kab. Banjar terpisah; Jakbar, D.I. Yogyakarta, "Bandung, Jawa Barat" dikenali |

## Bukti uji (sesudah digabung)
* Uji baru `test_GB_G1D_*` (6 berkas) + `test_GB_G2-A_alamat` + `test_KFT1`: 165 lulus. Setiap perbaikan diuji gagal dulu.
* Uji terkait (batal/tutup sisa, ubah pesanan, alokasi, barang keluar, akses data, alamat): 562 lulus, 1 gagal,
  `test_PK19_U17`: berkas `services/putarUlang.js` dari cabang kerja utama memuat kata yang dilarang uji itu.
* Layar: 19 berkas, 188 uji lulus (checkout, POS, HP Sales, rincian pesanan, alamat, barang keluar).
* MongoDB asli: uji balapan alokasi 14 dari 14 lulus. Skrip peninjau t3, t4, t13 lulus. t6 lulus semua sebelum digabung;
  sesudahnya satu kasus (alamat kirim tanpa kota) ditolak, sesuai aturan alamat G2-A.
* `test_fix2_stock_figures`: 12 lulus, 4 gagal, nama ujinya sama dengan dasar. `test_f05_cut_child_allocation`: 1 lulus, 2
  gagal karena toko di DB uji tertahan kredit; belum dibandingkan dengan dasar.
* Penjaga hijau kecuali `atomic_claim` (dua rute kunjungan/prospek, sama di cabang kerja utama) dan tiga yang merah sejak
  dasar: `auth_coverage`, `numeric_bounds`, `to_list_bound`.
* Belum dijalankan: `tests_mem` penuh, jest penuh, `gate.sh`. Layar putaran ini belum dicoba di peramban, hanya jest.

## Keputusan yang diambil
* Kota kirim, bukan kota toko, dipakai mencari roll. Cek toko kembar memakai penyeragam kota yang sama.
* Kebersihan data sengaja tidak memakainya: untuk stok Kab. Bandung = Bandung, untuk alamat kirim kode posnya berbeda.
* Persetujuan toko dicatat siapa pun yang boleh mengubah pesanan; nama orang toko wajib.
* Uji lama yang disesuaikan karena aturannya berganti: `uat24F1`, `stockFigures`, `test_fix2_stock_figures`,
  `test_g3_phase01`, `test_fix9_makloon_lock`, `test_KFT1` (jumlah kunci), `g2aAlamatPelanggan` (tempat ambil wajib).

## Belum
* Barang Keluar Manual belum punya isian persetujuan toko; sarannya dokumen terpisah per lot.
* Mengubah pesanan dari kirim ke ambil tidak melepas roll yang sudah dipegang dari kota lain.
* Satu Surat Jalan masih bisa memuat dua lot sesudah toko setuju. Harga khusus per lokasi belum ada.
* INV-LOT-01 perlu ditambahkan ke `memory/INVARIANTS.md` oleh integrator.
