# G1-B — Printer bebas gudang dan cetak ulang yang berhasil

## Yang berubah bagi pengguna
* **Printer tujuan dipilih, tidak lagi mengikuti gudang roll.** Semua printer aktif bisa dipakai semua akun gudang. Yang siap dan yang di gudang sendiri di atas; pilihan terakhir diingat per pengguna.
* **Printer mati tidak menolak lagi.** Label menunggu ("Menunggu printer … menyala") dan keluar sendiri begitu printer hidup. Selama belum mulai dicetak, label bisa dipindah ke printer lain atau dibatalkan, juga oleh pembuatnya.
* **Cetak ulang satu atau beberapa roll** dengan centang: penerimaan, potong, opname, lot, PO, barang masuk manual, dan rincian roll. Alasan singkat: rusak, hilang, salah tempel, lainnya.
* **Roll tanpa tag tidak ditolak.** Roll yang punya tag memakai tag lamanya sampai label baru tercetak; gagal atau batal di tengah tidak mematikan tag lama. Kode tag yang sama tidak dicetak dua kali.
* **HP gudang sama dengan komputer**: cetak ulang di hasil pindai dan tugas penerimaan, serta tombol "Antrean cetak".

## Bukti uji
* Uji baru `test_GB_G1B_cetak_ulang.py` dan `test_GB_G1B_printer_tujuan.py`. Di kode lama 26 gagal, 1 lulus. Inti backend ditulis lebih dulu daripada ujinya, jadi "gagal dulu" dibuktikan pada salinan kode lama; perbaikan sesudahnya uji dulu.
* 23 berkas uji backend terkait cetak pada pohon akhir: 433 lulus, 0 gagal.
* Uji layar: 12 uji baru untuk layar cetak dan 25 suite lama yang memakai berkas ini, semuanya lulus.
* Server MongoDB asli, 21 pemeriksaan lulus: gudang tanpa printer; printer mati lalu menyala; roll tanpa tag; satu dari banyak; gagal di tengah; 12 permintaan serentak × 6 putaran = satu job tiap putaran; pindah printer beradu dengan mulai cetak × 12 = tiap label keluar sekali; 22 kode tag semuanya berbeda.
* Peramban, komputer dan HP: pilih printer, kirim, pindah, batalkan; tanpa galat, tidak melebar, tombol HP ≥ 44 px.
* Penjaga layar dan klaim atomik lulus. `verify_ui_standard` merah pada dasar cabang (angka lama); berkas unit ini tidak menambah pelanggaran.
* Tidak dijalankan: `tests_mem` penuh, jest penuh, `gate.sh` (bagian integrator); printer fisik.

## Uji lama yang disesuaikan (aturannya berubah oleh keputusan pemilik)
* KODE8, KODE9, KODE4, ADP6, PRN_kesiapan_printer, `tests/test_prep_f_printer.py`, `prepFPrinter`, `gantiTagMassal`, `RollJourneyPopup`: dulu "printer tidak siap = ditolak" dan "tag lama dipensiunkan saat job dibuat"; kini menunggu, dan tag lama berlaku sampai label baru tercetak.

## Dampak ke fitur lain
* Protokol agen printer tidak berubah (`middleware/` tidak disentuh); penanda ganti tag connector 0.2.2 dicek cocok. Logika gate dan bacaan RFID tidak disentuh.
* Ikut memakai jalur baru: ganti tag massal, koreksi data roll, alat pindai genggam (gudang tanpa printer → printer siap lain), pengingat printer macet, papan antrean.
* `styles/components.css`: di HP, tombol tutup dan tombol kaki semua pop-up menjadi 44 px. `standard.css`: pengubah `btn-hp`.
* Job ganti tag yang dibuat sebelum perubahan ini tetap dipulihkan dengan cara lama bila dibatalkan. Tanpa migrasi data.

## Keputusan yang diambil
* Cetak ulang cukup izin mencetak label gudang; memutuskan label gagal tetap izin persetujuan.
* Pagar lokasi tugas berlaku untuk roll, bukan untuk printer.
* Printer yang hanya mencetak label QR mencetak QR dan tidak menyentuh tag RFID.
* Roll yang sedang berpindah atau bukan stok dilewati dengan sebabnya; roll lain tetap dicetak.
* Label pengganti batal sendiri bila roll sudah berganti tag atau sedang berpindah saat printer mulai.
* Label yang ditandai tercetak secara manual baru mengganti tag sesudah kode barunya terbaca di verifikasi.

## Untuk pemilik
* Label yang **gagal** cetak masih harus diputuskan kepala gudang lewat Tinjau sebelum roll itu bisa dicetak ulang. Bolehkah petugas langsung mencetak ulang bila chip pasti belum ditulis? Bawaan sekarang: tetap lewat Tinjau.

## Belum
* Tombol cetak BS, "Cetak label QR" di layar Cetak & Verifikasi, serta cetak ulang dari koreksi roll dan barang keluar manual masih memakai printer yang dipilih sistem, belum ada pemilihnya.
