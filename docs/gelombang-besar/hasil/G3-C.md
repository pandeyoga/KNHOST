# G3-C — Aplikasi HP untuk QC, inspeksi, dan MD Quality

Dasar `a02c6cf1`, putaran 2 dari `f2df0cfc`, putaran 3 dari `b12abaa3`, cabang `kerja/G3-C`. Status: `implemented_pending_review`. Pemeriksa mutu tidak lagi memakai layar komputer yang disempitkan: masuk dari HP langsung ke aplikasinya.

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
1. **Dua petugas, roll yang sama**: kiriman membawa tanda hasil yang sudah dilihat pengisinya; bila sementara itu petugas lain menyimpan, layar menulis
   "Perlu diperiksa ulang" dengan kedua hasil berdampingan. Taruh rak dari antrean juga dicek. Pagar yang sama di lembar dan isian komputer.
2. **Satu kedatangan satu SPK 4 poin** (kunci, bukan indeks unik). 3. **Lebar** dibaca lewat `uom_service` di semua pintu isian.
4. **HP**: Ambil oleh pemegangnya sendiri, pita antrean, data simpanan dimuat ulang begitu tersambung. 5. **Jenis dan letak cacat**, boleh kosong.
* Dicatat, tidak diubah: kiriman hitungan opname yang lama bisa mengisi baris yang sedang diminta hitung ulang.
* Belum: pagar gudang untuk akun QC dan MD Quality yang ditugaskan ke satu gudang masih mengikuti aturan lama; perlu keputusan pemilik.

## Putaran 3: satu simpan = satu hasil utuh
1. **Yang dilihat di pembanding = yang tersimpan.** Semua isian hasil selalu dikirim; yang kosong berarti kosong dan tidak mewarisi hasil sebelumnya. Satu
   daftar isian (`hasil_baris.ISIAN` = `isianHasil.js`, kesamaannya diuji) dipakai pengirim, penyimpan, arsip, dan pembanding, termasuk nasib barang,
   penyebab, keadaan, dan jumlah pada retur. Seluruh hasil yang diganti masuk `hasil_lama`, juga hasil sendiri yang isinya berubah.
2. **Pembanding dipakai HP, isian satu roll, dan lembar.** Layar menggulir ke sana sendiri; tombol simpan terkunci (HP: hanya membawa ke pembanding) dan
   pilihannya baru bisa ditekan 0,6 detik sesudah muncul. Bentrok dengan hasil sendiri tidak menyebut nama petugas itu sebagai orang lain.
3. **Isian tanpa kotak di layar itu** disebut "Ikut tersimpan" dan bisa dikosongkan; isian satu roll kini punya pilihan Lolos/Tidak lolos dan fotonya.
4. **Roll yang ditahan**: mengganti hasil tidak melepas tahanan; layar menulisnya dan menyebut peran yang bisa melepas, dihitung dari izin.
5. **Rak**: pindahan dari layar yang sama tidak dianggap milik orang lain; bila memang tercatat di rak lain, ada "Tetap taruh".
6. **Lebar**: kolom CSV kosong tidak menghapus lebar (gramasi sama); "5 cm" dibaca 5 cm; di luar 30 cm sampai 5 meter ditolak, termasuk pesanan khusus.
7. **Kode cacat** di Pusat Pengaturan (`qc.defect_codes`, bisa per PT). Artinya kosong sampai pemilik mengisi; tampil di HP, lembar, dan cetakan bila diisi.
8. **Lembar dan cetakan** menyebut jumlah cacat dan poin yang belum berletak, dan yard persis dari HP. Urutan rincian cacat tetap saat dibuka lagi.
* Uji lama yang disesuaikan: kirim ulang tanpa daftar foto kini berarti tanpa foto (aturan 1), dan jumlah kunci pengaturan unit ini menjadi dua.
* **Bukti, MongoDB asli lewat API sampai SPK ditutup**: kode lama 4 merah (roll lolos ikut ditahan, saldo ditahan 145,75 padahal seharusnya 47,67), kode
  baru 0 merah dari HP, komputer satuan, dan komputer lembar (saldo ditahan 49,88, sama dengan seharusnya).
* **Bukti, peramban**: ketiga pintu sampai SPK ditutup, pembanding retur, MD Quality, rak, kode cacat, dan cetakan. Perbaikan gulir pembanding dibuat
  sesudah satu-satunya bangunan, jadi dilihat dengan menempelkan baris yang setara ke bangunan itu, bukan dari bangunan baru.
* **Bukti, uji**: berkas uji baru terhadap kode lama 35 gagal 1 lulus, di kode akhir uji unit 68 lulus. Uji terkait 1.025 dan 411 lulus; 3 gagal pada hitungan
  dan status daftar pengaturan (`KFT1` U02 dan U04, `KFT4` U2), asalnya kunci unit lain: daftar kunci dasar dan cabang ini hanya beda `qc.defect_codes`,
  yang sudah dihitung. Uji layar 145 lulus. Penjaga: `entity_label`, `no_secrets`, `numeric_bounds`, `ui_standard`, `qty_dual` merah, sama dengan dasar.

## Bukti uji putaran 1
* Peramban 390 px: kedatangan sampai keputusan 23 dari 23 cek (termasuk sinyal putus), retur dan periksa acak 18 dari 18, MD Quality 8 dari 8.

## Belum
* Kamera HP sungguhan dan iPhone belum dicoba. Arti kode cacat menunggu pemilik. Tab halaman dokumen setinggi 39 px (layar bersama, di luar unit ini).
