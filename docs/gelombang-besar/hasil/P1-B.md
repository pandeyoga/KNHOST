# P1-B — Muat, kirim, armada, label

Status: selesai dengan catatan, menunggu ulasan. Cabang `kerja/P1-B`, dasar `a96a887f`. Rincian: `gel/laporan/P1-B.md` (di luar repo).

## Yang berubah untuk pengguna
- **Cek muat per kiriman (G-1, G-3).** Cek muat, label, dan izin berangkat dihitung dari roll yang sudah diambil untuk kiriman itu. Kiriman 2 tidak lagi menahan kiriman 1. Roll yang diambil sesudah cek atau izin perlu dicek atau disetujui lagi.
- **Tujuan disebut (G-2, A-1).** Ambil, Muat, Daftar Ambil, surat pengambilan, dan "Periksa & lepas ke gudang" menyebut kiriman ke berapa, alamat, penerima, tanggal, dan kurirnya.
- **Armada (G-4, G-5, D4).** Sopir berakun dan kendaraan bisa dipilih atau diganti sesudah pengiriman dibuat; yang sedang di jalan boleh direncanakan untuk tanggal sesudah ia pulang. Simpan hanya mengirim isian yang berubah. Tombol yang tidak pernah muncul karena nama haknya salah kini muncul.
- **WhatsApp surat jalan (W-2).** Nomor penerimanya terisi; lampiran dan unduhan bernama jenis dan nomor suratnya.
- **RFID (RF1).** Riwayat baca, laporan selisih, dan kesehatan alat mengikuti lokasi kerja; rentang laporan 1–366 hari.
- **Roll di draf perbaikan (S-10).** Bertanda di setiap pemilih roll dan tidak disarankan sendiri untuk sample.
- **Perjalanan tanpa gudang asal** diurus gudang barang di dalamnya; tanpa gudang sama sekali, oleh pemegang semua lokasi.

## Pintu dan pemeriksa
`loading_check_service` (`verify_cek_muat`), `kendaraan_service` (`di_jalan`, `pastikan_kosong`, `pegang_armada`), `verify_izin_layar` (hak yang ditanyakan layar harus ada di katalog), `perjalanan_service.pagari`, uji `test_GB_P1-B_*` (7 berkas) dan 4 berkas uji layar.

## Bukti uji
- Uji unit merah dulu di kode lama, lalu lulus. Sesudah gabung cabang bersama (P1-A): 81 lulus, 1 merah (kegagalan lama, lihat bawah). Sesudah gabung P1-D: 37 lulus untuk muat, armada, WhatsApp, draf perbaikan. Layar: 134 lulus (13 berkas).
- MongoDB asli, dua orang bersamaan: izin dan berangkat dua kiriman 4/4, izin beradu roll susulan 5/5, klik ganda berangkat 3/3, ganti sopir saat berangkat 5/5, isian berbeda 3/3, satu truk dua keberangkatan 4/4 (sebelum diperbaiki 2/4).
- MongoDB asli menemukan satu kesalahan yang tidak tertangkap database tiruan (izin pesanan satu kiriman gagal disimpan); dibetulkan beserta ujinya.
- Peramban, sebelum gabung P1-A dan P1-D: Ambil, Muat, Pengiriman di HP; Daftar Ambil, Periksa & lepas, rincian pengiriman, Ganti roll di komputer.
- Pemeriksa statis lulus: cek muat, izin layar, isian angka, jendela aman, komponen baku, klaim atomik, pintu status.

## Dampak ke fitur lain
- Nama lampiran WhatsApp dan unduhan PDF berubah untuk semua jenis dokumen. Saran nomor penerima terisi juga untuk faktur, nota kredit, kontrabon, dan makloon; kirim otomatis tidak berubah.
- `delivery_service` bersinggungan dengan P1-D, `logistics_service.update_delivery` dengan P1-C, `repair_order_service` dengan P1-A.

## Keputusan (bawaan, bisa diubah pemilik)
- Pemeriksaan mutu "seluruh roll" dan syarat bayar tetap per pesanan. Barang yang diambil tanpa pindai: semua roll barang itu wajib dicek.
- Kendaraan dan sopir: tanggal sama atau kosong = bentrok, berangkat selalu menunggu ia pulang. Status "Dimuat" belum dihitung di jalan.
- Nama sopir yang diketik tetap boleh, dengan catatan bahwa kiriman itu tidak muncul di HP sopir.
- Roll di draf perbaikan tetap Tersedia dan boleh dipilih orang.

## Belum selesai atau belum diuji
- **S-10, pembagian otomatis:** masih bisa mengambil roll di draf perbaikan sampai potongan untuk `roll_service.py` dipasang integrator.
- Perjalanan yang hanya menjemput retur tidak punya gudang, jadi petugas satu lokasi yang menyusunnya tidak bisa mengubahnya lagi. Sopirnya tetap bisa memberangkatkan.
- Tidak dijalankan: `tests_mem` dan jest penuh, `gate.sh`, alat RFID dan printer fisik, WhatsApp sungguhan, uji langsung `backend/tests/test_prep_g_handheld.py` (tugas contohnya tanpa jumlah diambil, perlu disesuaikan).
- `test_GB_G4B_truk.py` "ditekan lagi" merah, juga di dasar `a96a887f`: proses yang mati kini baru boleh diteruskan sesudah 3 menit.
