# G3-C — Aplikasi HP untuk QC, inspeksi, dan MD Quality

Dasar `a02c6cf1`, putaran 2 dari `f2df0cfc`, putaran 3 dari `b12abaa3`, putaran 4 dari `0a50fcdf`, putaran 5 dari `63bea84d`, cabang `kerja/G3-C`. Status: `implemented_pending_review`. Pemeriksa mutu tidak lagi memakai layar komputer yang disempitkan: masuk dari HP langsung ke aplikasinya.

## Yang berubah untuk pengguna
1. **Tab bawah menurut izin**: Kedatangan, SPK, Pindai, Retur, Lainnya. Tab MD Quality mulai dari SPK.
2. **Kedatangan**: satu kartu per kedatangan dengan dua tahapnya (cacat 4 poin, lalu warna dan handfeel). "Periksa" langsung membuka roll pertama.
3. **Periksa roll**: tombol tambah dan kurang 56 px per poin, foto cacat dari kamera, grade usulan server diketuk petugas, disimpan per roll.
4. **Sinyal putus**: hasil dan foto tersimpan di HP dan terkirim sendiri; kiriman ulang dikenali. Isian yang terputus dibuka lagi.
5. **Warna dan handfeel** (MD Quality): foto contoh yang disetujui berdampingan dengan kain yang datang; bila akan ditahan, diberi tahu sebelum disimpan.
6. **Keputusan SPK**: hasil per roll, lalu Terima atau Tahan. Semua roll tidak lolos = hanya Tahan. Tahanan dilepas atau ditolak dari HP oleh yang berizin.
7. **Periksa acak stok**: pindai roll di tangan, langsung mulai; bila belum bisa, sebabnya disebut. **Retur**: usulan nasib barang diisi per roll.
8. **SPK**: "Tugas saya" lebih dulu; belum ditugaskan, ditahan, dan selesai lewat saringan. **Lainnya**: Tugas saya, lalu Absen dan profil, paling atas.
9. **Komputer**: foto cacat dan foto kain tampil di baris SPK; jumlah roll wajib tidak lagi tertulis "••••".

## Keputusan yang diambil
* **Untuk pemilik**: pengaturan baru `qc.petugas_ambil_sendiri` ("Petugas boleh mengambil SPK sendiri"), bawaan **hidup** sejak
  digabung (integrator, sejalan dengan aturan yang lebih longgar dulu); bisa dimatikan per PT. Alasannya: di data latihan 19 SPK terbuka belum ditugaskan, dan petugas di HP tidak bisa memulainya sebelum ada yang menugaskan.
* Izin tidak dilonggarkan. QC menahan lewat hasil periksa, keputusan SPK, atau periksa acak; tombol Tahan dan Lepas di kartu roll tetap izin gudang.
* Grade tetap hanya lewat `grade_service`; dua tahap QC lalu MD Quality tidak digabung. Jumlah roll wajib dikirim juga sebagai `required_rolls`.

## Dampak ke fitur lain
* Bagian aplikasi HP gudang pindah ke `mobile/bersama/` (ekspor lama tetap ada); `MobileWarehouseApp.jsx` tinggal rancangannya. Layar gudang tidak berubah.
* `utils/offlineQueue.js`: foto dititip terpisah (`titip`), dan butir yang masuk antrean dicoba lagi sendiri sesudah 5 detik. Berlaku untuk semua pemakai antrean.
* `public/sw.js` naik ke v4. Foto SPK memakai pintu simpan yang ada, awalan path baru `kn7/inspections/`. Tidak ada kolom dihapus atau data diubah.

## Putaran 2 dan 3: satu simpan = satu hasil utuh
* Satu kedatangan satu SPK 4 poin. Yang dilihat di pembanding = yang tersimpan, di HP, isian satu roll, dan lembar; satu daftar isian
  (`hasil_baris.ISIAN` = `isianHasil.js`, diuji). Yang kosong berarti kosong; hasil yang diganti masuk `hasil_lama`. Lebar di luar 30 cm sampai 5 meter ditolak.
* Kode cacat di Pusat Pengaturan (`qc.defect_codes`, bisa per PT). Artinya kosong sampai pemilik mengisi.
* Dicatat, tidak diubah: kiriman hitungan opname yang lama bisa mengisi baris yang sedang diminta hitung ulang. Pagar gudang untuk akun QC dan MD Quality perlu keputusan pemilik.

## Putaran 4: tahanan punya pemilik
* Tahanan roll lewat satu pintu (`roll_hold_service`): MD Quality, QC, periksa acak, gudang, dan transfer masing-masing memasang dan melepas miliknya.
  Status dihitung dari semua tahanan yang masih berlaku dalam satu tulisan. Putusan satu roll hanya menulis barisnya.
* Satu bentuk kode cacat (`kode_cacat.py` = `kodeCacat.js`). Layar versi lama yang tidak menyebut hasil yang dilihatnya ditolak pada roll yang sudah terisi.
* Keputusan: roll yang selesai diperbaiki lepas dari tahanan QC dan gudang, tahanan MD Quality tetap.
* Bukti, MongoDB asli: tolakan MD Quality yang hilang 18 dari 24 menjadi 0 dari 24; hasil roll lain yang terhapus 7 dari 20 menjadi 0 dari 24.

## Putaran 5: roll yang ditolak tidak sampai ke pelanggan diam-diam
1. **Roll yang ditahan siapa pun tidak masuk pesanan**, termasuk yang disisihkan. Satu syarat bersama (`roll_state.TIDAK_DITAHAN`, `ditahan`) dipakai semua pengambil:
   pesanan, Pending, pilih roll, potong, transfer gudang dan antar-PT, makloon, produksi, sample, barang keluar lain. Pemilik sisihan dikabari; sisihannya tetap tercatat.
2. **Roll yang sudah dipesan lalu ditolak** (`roll_ditolak_pesanan.py`). Belum disiapkan: bagiannya dipindah ke roll lain, sisanya Pending, sales dan gudang dikabari sekali.
   Sudah disiapkan: bertanda "Ditolak MD Quality" di siapkan, muat, dan surat jalan; surat jalan tertahan sampai "Ganti roll" atau "Kirim dengan alasan"
   (izin yang sama dengan melepas tahanan MD Quality). Sudah berangkat: hanya kabar ke sales dan MD Quality. Tolakannya sendiri tidak pernah gagal karena pesanannya.
3. **Salinan roll ikut tahanannya**: celup ulang ke barang lain dan potongan. Pindah PT memakai dokumen roll yang sama; makloon dan belah lot lewat pintu potong yang sama.
4. **Roll Ditahan apa pun punya pelepas**: data lama tanpa catatan tahanan dianggap tahanan gudang. 5. **Kirim perbaikan batal di tengah**: saldo dibangun ulang.
* Keputusan: surat jalan yang sudah terbit dihitung "sudah berangkat"; bila truknya belum tercatat jalan, gudang ikut dikabari nomornya. Izin kirim gugur bila ada
  tahanan baru. Potongan yang lahir sebelum roll asalnya ditolak ikut tolakan warna MD Quality (kainnya sama), tidak ikut cacat QC. Lepasnya juga bersama.
* Daftar ambil kini hanya menyebut roll milik tugas itu; dulu dua tugas pesanan yang sama menyebut roll yang sama.
* **Bukti, MongoDB asli** (kode lama → kode baru, jeda acak): roll ditahan masuk pesanan 10/20 → 0/24; ditolak sesudah dipesan 10/20 → 0/24; surat jalan bersamaan tolakan
  20/20 → 0/24; celup ulang 2/20 → 0/24; potongan 20/20 → 0/24; saldo 17/20 → 0/24.
* **Bukti, uji**: uji baru 34 merah dari 34 di kode lama, lulus semua di kode akhir. Uji terkait 597 lulus, uji layar 62 lulus; tidak ada uji lama yang disesuaikan. Penjaga yang merah sama
  dengan putaran 4 dan tidak menunjuk berkas unit ini: `approval_queues`, `entity_label`, `no_secrets`, `numeric_bounds`, `qty_dual`, `ref_unlink`, `ui_standard`. INV-QC-03 di pemeriksa data kini membaca tahanan menurut pemiliknya.
* **Bukti, peramban** 1366 dan 390 px, dari bangunan baru: tanda di siapkan dan muat (komputer dan HP), ganti roll, izin kirim, kabar sales, lebar kotak lembar mengikuti isinya
  (44 sampai 161 px), catatan Poin terlipat di 105 px. Foto `r5_*`.

## Belum
* Kamera HP sungguhan dan iPhone belum dicoba. Arti kode cacat menunggu pemilik. Tab halaman dokumen setinggi 39 px (layar bersama, di luar unit ini).
