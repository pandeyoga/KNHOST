# G3-C — Aplikasi HP untuk QC, inspeksi, dan MD Quality

Dasar `a02c6cf1`, putaran 2 dari `f2df0cfc`, putaran 3 dari `b12abaa3`, putaran 4 dari `0a50fcdf`, cabang `kerja/G3-C`. Status: `implemented_pending_review`. Pemeriksa mutu tidak lagi memakai layar komputer yang disempitkan: masuk dari HP langsung ke aplikasinya.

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

## Putaran 2 (perbaikan sesudah tinjauan)
Dua petugas di roll yang sama dibandingkan dulu; satu kedatangan satu SPK 4 poin (kunci); lebar dibaca lewat `uom_service`; jenis dan letak cacat boleh kosong.
* Dicatat, tidak diubah: kiriman hitungan opname yang lama bisa mengisi baris yang sedang diminta hitung ulang.
* Belum: pagar gudang untuk akun QC dan MD Quality yang ditugaskan ke satu gudang masih mengikuti aturan lama; perlu keputusan pemilik.

## Putaran 3: satu simpan = satu hasil utuh
1. **Yang dilihat di pembanding = yang tersimpan**, di HP, isian satu roll, dan lembar. Satu daftar isian (`hasil_baris.ISIAN` = `isianHasil.js`, diuji) dipakai
   pengirim, penyimpan, arsip, dan pembanding. Yang kosong berarti kosong. Seluruh hasil yang diganti masuk `hasil_lama`.
2. **Isian tanpa kotak di layar itu** disebut "Ikut tersimpan". **Rak**: bila tercatat di rak lain, ada "Tetap taruh". Lebar di luar 30 cm sampai 5 meter ditolak.
3. **Kode cacat** di Pusat Pengaturan (`qc.defect_codes`, bisa per PT). Artinya kosong sampai pemilik mengisi. Cetakan menyebut poin yang belum berletak.
* Bukti: SPK sampai ditutup di MongoDB asli, kode lama 4 merah, kode baru 0; peramban untuk ketiga pintu, retur, MD Quality, rak, dan cetakan.

## Putaran 4: tahanan punya pemilik
1. **Tahanan roll lewat satu pintu** (`roll_hold_service`): MD Quality, QC, periksa acak, gudang, dan transfer masing-masing memasang dan melepas tahanannya sendiri
   (`tahanan`, `tahanan_aktif`, `tahanan_rev` di roll; bentuk lama tetap terbaca). Status dihitung dari semua tahanan yang masih berlaku, dalam satu tulisan
   yang ditolak bila rollnya keburu berubah. `roll_state.transition` mendaratkan roll di Ditahan selama masih ada tahanan, dari jalur mana pun.
2. **Putusan satu roll hanya menulis barisnya**: lepas, tolak, dan isi tidak lagi menulis ulang seluruh `lines`.
3. **Satu bentuk kode cacat** (`kode_cacat.py` = `kodeCacat.js`, diuji): huruf dan angka, diawali huruf, paling panjang 10. Kode kosong, ganda, `X`, dan pasangan
   seperti C dan C1 ditolak dengan sebabnya. Kode lama di hasil tersimpan tetap terbaca. Isian lembar yang tidak dikenal disebut di samping totalnya.
4. **Layar versi lama** yang tidak menyebut hasil yang dilihatnya ditolak pada roll yang sudah terisi; isian antrean dan draf HP lama tampil di pembanding.
5. **Lebar lama di luar batas** tidak menghalangi simpan bila tidak diubah (produk, induk, varian, impor CSV). Impor BMM memakai batas yang sama. Induk menerima "1,5 m".
6. **Isian wajib yang kosong** dibawa ke layar dengan pesan di isian itu (HP, isian satu roll, lembar). Catatan QC di isian gabungan tidak disalin ke catatan MD Quality.
* Keputusan: roll yang selesai diperbaiki lepas dari tahanan QC dan gudang, tahanan MD Quality tetap. Pelepas tahanan gudang tanpa izin MD Quality hanya melepas
  tahanan lain. Roll yang disisihkan untuk pelanggan tetap Tersedia sampai sisihannya lepas, lalu Ditahan bila tahanannya masih berlaku.
* Uji lama yang disesuaikan: mengisi ulang roll kini menyebut hasil yang dilihat (aturan 4); kode cacat kosong kini ditolak (aturan 3).
* **Bukti, MongoDB asli, dua orang bersamaan**: tolakan MD Quality yang hilang sesudah kedua SPK ditutup 18 dari 24, sekarang 0 dari 24; hasil roll B yang
  hilang saat roll A dilepas 7 dari 20, sekarang 0 dari 24 di empat kali jalan. Simpan utuh putaran 3 tetap 0 merah, saldo ditahan cocok.
* **Bukti, uji**: uji kode dan lebar 25 merah dari 30 di kode lama. Kode akhir: uji unit 101 lulus, uji terkait 1.035 lulus, uji layar 105 lulus.
  Penjaga yang merah tidak menunjuk baris yang diubah putaran ini: `approval_queues`, `config_fallback`, `entity_label`, `no_secrets`, `numeric_bounds`, `qty_dual`, `ref_unlink`, `ui_standard`.
* **Bukti, peramban**: HP 390 px, isian satu roll, dan lembar 12 dari 12 cek; "KOTOR4 C12" dan "KOTOR2" tetap 8 poin sesudah disimpan dan di cetakan. Lebar kotak
  lembar yang mengikuti isinya dibuat sesudah bangunan, dilihat dengan menempelkan gaya yang setara, bukan dari bangunan baru.

## Belum
* Kamera HP sungguhan dan iPhone belum dicoba. Arti kode cacat menunggu pemilik. Tab halaman dokumen setinggi 39 px (layar bersama, di luar unit ini).
