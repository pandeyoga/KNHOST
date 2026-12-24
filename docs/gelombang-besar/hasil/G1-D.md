# G1-D — Stok per kota, aturan lot di semua jalur, pemenuhan jujur

Status: `implemented_pending_review` (jalur stok). Cabang `kerja/G1-D`, dasar `0f05c380`; cabang kerja utama sudah digabung
sampai `97690a29`. Tiga putaran tinjauan; semua temuannya dikerjakan.

## Yang berubah untuk pengguna
* **Lokasi = kota** di komputer dan HP. Stok, saringan, dan pencadangan memakai semua lokasi di kota itu.
* **Kota lebih dulu, umur lot kedua.** Di dalam satu kota lot tertua dulu. **Dikirim**, kota pilihan tidak cukup: diambil dari
  kota lain menurut urutan kota (pengaturan), dan layar menyebut kotanya.
* **Ambil sendiri** hanya dari kota itu, termasuk roll yang dipilih orang (layar pemenuhan, Ganti Roll, beli per roll).
* **Pesanan dikirim yang diubah jadi ambil sendiri**: roll di kota lain dilepas dan dicarikan gantinya di kota tempat ambil.
  Dialog menyebutnya sebelum disimpan: "60 yard dari Jakarta akan dilepas, 40 tersedia di Bandung, 20 menunggu barang."
* **Dua orang mengubah pesanan yang sama**: yang kedua diminta memuat ulang, tidak lagi menimpa perubahan orang pertama.
* **Toko wajib satu lot**: lot yang cukup di kota pilihan, lalu di kota lain, baru pilihan bagi kiriman, campur dengan
  persetujuan toko, atau tunggu. Berlaku di semua jalur pencadangan dan Barang Keluar Manual.
* **Layar pemenuhan** hanya menawarkan roll yang benar-benar bisa dicadangkan, dan sebab penolakannya sesuai keadaan.

## Tindak lanjut tinjauan ketiga (tujuh temuan pertama sudah ditutup peninjau)
| # | Hasil |
|---|---|
| 1 Pengganti retur ambil sendiri | Beres: kota dan tempat ambil pesanan asal ikut. Pembuat pesanan lain dengan cacat serupa: Jual BS "Diambil", kini memakai lokasi roll yang dipilih |
| 2a Kirim jadi ambil | Beres: `services/pesanan_ganti_kota.py` (baru); dampak di dialog, di jawaban, dan di catatan perubahan |
| 2b Konteks dari kepala lama | Beres |
| 2c Roll pilihan kota lain | Beres: satu aturan `alokasi_pesanan.gudang_luar`; dijaga INV-LOT-01 |
| 3 Perubahan bersamaan | Beres: isi yang sudah berbeda dari yang dibaca ditolak. Juga dibetulkan: lepas roll, lepas pencadangan, batal baris, batal pesanan, persetujuan kredit dan harga khusus, koreksi harga. Pola ini diperiksa INV-LOT-01 |
| 4 Isi otomatis bertemu pesanan terkunci | Beres: dicoba lagi ±2 detik, lalu diulang job "Barang Pendingan Siap" (tiap 2 jam) |

## Bukti uji putaran ketiga
* Uji baru `test_GB_G1D_ambil_sendiri` (13) dan `test_GB_G1D_bersamaan` (11): lulus. Di kode lama 13 dan 9 gagal; dua uji
  pesanan terkunci (butir 4) tidak dijalankan di kode lama.
* Uji terkait di kode akhir (ubah pesanan, tutup sisa, Pesanan BS, retur, antar-PT, alamat, izin): 508 lulus. 1 gagal,
  `test_PRT9_izin_bawaan` (izin `ekatalog` dan `sales_dashboard`): gagal dengan sebab yang sama di dasar `97690a29`.
* Layar: 5 berkas, 40 uji lulus. Layar putaran ini belum dicoba di peramban.
* MongoDB asli (skrip peninjau): n2 60 percobaan 0 rusak (dulu 6), n3 100 percobaan 0 rusak, n4, n5, n7, p2, t3, t4, t13
  sesuai harapan; n6 tidak ada lagi tugas gudang Jakarta (skripnya lalu berhenti karena alokasinya kosong); t6 satu kasus ditolak karena alamat tanpa kota (aturan G2-A, sama seperti putaran kedua). Balapan alokasi
  lulus semua. Pesanan terkonfirmasi: tugas gudang Jakarta dibatalkan, tugas baru lahir di Rancamalang.
* Penjaga: `alokasi_pesanan` dan `atomic_claim` hijau. Enam penjaga merah (`ui_standard`, `qty_dual`, `auth_coverage`,
  `to_list_bound`, `numeric_bounds`, `list_export`) berisi pelanggaran yang sama persis dengan dasar `97690a29`.
* Belum dijalankan: `tests_mem` penuh, jest penuh, `gate.sh`.

## Keputusan yang diambil
* Kota kirim, bukan kota toko, dipakai mencari roll. Cek toko kembar memakai penyeragam kota yang sama; kebersihan data
  sengaja tidak: untuk stok Kab. Bandung = Bandung, untuk alamat kirim kode posnya berbeda.
* Persetujuan toko dicatat siapa pun yang boleh mengubah pesanan; nama orang toko wajib.
* Baris "beli per roll" yang rollnya di kota lain tidak dilepas otomatis: perubahan jadi ambil sendiri ditolak dan orang
  diminta mengganti rollnya dulu, karena roll itu dipilih orang.
* Barang antar-PT yang tiba di luar kota tempat ambil tidak dicadangkan dan tidak ditahan untuk pesanan itu.
* Uji lama yang disesuaikan karena aturannya berganti: `uat24F1`, `stockFigures`, `test_fix2_stock_figures`,
  `test_g3_phase01` (pengisian kedua menunggu kunci, tidak lagi "sibuk"), `test_fix9_makloon_lock`, `test_KFT1`,
  `g2aAlamatPelanggan`.

## Belum
* Pesanan yang sudah punya tugas gudang lalu hanya diganti cara kirimnya: tugas lamanya tetap bertanda "dikirim".
* Pemilih roll "beli per roll" belum menyaring kota; roll kota lain ditolak saat pesanan disimpan.
* Barang Keluar Manual belum punya isian persetujuan toko; sarannya dokumen terpisah per lot.
* Satu Surat Jalan masih bisa memuat dua lot sesudah toko setuju. Harga khusus per lokasi belum ada.
* INV-LOT-01 perlu ditambahkan ke `memory/INVARIANTS.md` oleh integrator.
