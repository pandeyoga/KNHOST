# G3-B — Aplikasi HP gudang lengkap

Dasar `f8baa63c`, digabung dengan ujung integrasi `537b8522`, cabang `kerja/G3-B`. Semua pekerjaan gudang sehari-hari sekarang selesai dari HP.

## Yang berubah untuk pengguna
1. **Tab bawah mengikuti izin**: Masuk, Keluar, Pindai, Stok, Lainnya. Yang boleh memutuskan mendapat **Meja** di depan; Stok pindah ke Lainnya.
2. **Pindai** dengan kamera di semua HP termasuk iPhone (pembaca kodenya ada di aplikasi, tanpa layanan luar), dengan pembaca sinar, atau diketik.
   Hasilnya satu kartu roll: barang, tempat, status, dan semua yang boleh dilakukan. Yang belum bisa tampil dengan sebabnya.
3. **Barang masuk**: "0 dari 240 yard" bertambah tiap roll; roll tanpa label pemasok cukup diukur, penandanya dibuat sendiri. **Kedatangan**: foto surat jalan
   langsung dari kamera, hasil bacaannya dicek dan dihitung di HP.
4. **Barang keluar**: ambil dengan satu ketukan atau pindai, lalu cek muat dan berangkat. "Potong" (pesanan dan sample) jadi saringan di sini.
5. **Transfer, opname semua PT sekali jalan, penempatan rak, terima retur, kiriman retur, perbaikan, pengiriman, barang BS, kendaraan, tugas,
   absen dan profil** punya layar HP sendiri. "Harus diterima" hanya berisi barang yang menuju gudangnya sendiri.
6. **Meja Gudang**: transfer, opname, dan barang ditahan disetujui atau ditolak di kartunya; kartunya menyebut asal, tujuan, dan jumlah roll.
7. **Tanpa sinyal**: pindaian tersimpan di HP dan terkirim sendiri. Roll yang dipindai dua kali dihitung sekali. Yang belum terkirim diberi tanda.
8. **Lainnya**: cari menu di atas, jumlah pekerjaan di kanan, akun paling bawah. Notifikasi membuka dokumennya. "Tampilan lengkap" tetap ada.
9. Titipan: profil baca surat jalan mengikuti PT dokumennya; pemilih printer ada di label BS, label QR, ubah data roll, dan barang keluar manual.
10. Semua layar: formulir yang belum diisi tidak lagi bertanya "Buang isian?" hanya karena pilihan bawaannya terisi sendiri.

## Untuk G3-C: kotak pindai dan kartu roll (`frontend/src/features/mobile/pindai/`)
* Kotak: `<KotakPindai onKode={(kode) => …} hasil={hasil} sibuk={sibuk} terus testId="…" />`. `terus` = kamera tetap terbuka.
* Kartu: `const { kartu, hasil, sibuk, cari, segarkan, tutup } = useKartuRoll();` lalu `<KartuRoll kartu={kartu} onTindakan={jalankan} />`.
* Tindakan: `const { jalankan, dialog } = useTindakanRoll({ selesai: segarkan, buka, khusus })`. `khusus={{ periksa: (t, kartu) => … }}` mengganti satu
  tindakan, misalnya membuka SPK periksa. Daftar tindakan datang dari server: `services/hp_gudang.tindakan_roll` (izin dan keadaan roll).
* Pindai yang langsung mencatat, dengan atau tanpa sinyal: `usePindai({ kirim, berhasil, sudah, cocokAntre, gagal, nama })`; contoh `gudang/Ambil.jsx`,
  dan `gudang/Rak.jsx` bila yang dikirim id: `nama` mengembalikan nomor roll untuk layar.
* Layar baru = satu baris di `mobile/layarHp.js` (`app`, menu komputernya, judul, kelompok) dan isinya di aplikasinya. Bagian siap pakai
  (kartu, saringan, kemajuan, tombol bawah, muat dan galat) ada di `mobile/gudang/bagian.jsx`.

## Keputusan yang diambil
* Roll yang menunggu periksa mutu tidak ditawari rak biasa; sesudah lolos baru muncul "Taruh di rak".
* Roll bertag tetap wajib dibuktikan alat pembaca saat muat; HP hanya bisa melewatinya dengan alasan oleh yang berizin (aturan lama).
* Barang retur lama tanpa nomor roll diterima sekaligus: "Barang sudah sampai", dengan izin yang sama seperti pindai terima retur (`wms.scan`).
  Tanggal kirim baliknya ikut dicatat bila masih kosong. Retur yang punya roll bernomor, walau sebagian, tetap dipindai.
* Roll tanpa label pemasok memakai penanda unik, bukan nomor urut, supaya PO berisi beberapa barang tidak bentrok. Di layar komputer tampil sebagai label.
* Pembaca sinar yang tersendat sampai satu detik tetap terbaca utuh; batas 90 milidetik yang semula dipasang memotong kode saat HP sibuk.
* Gudang bawaan di isian mengikuti lokasi kerja akunnya; tujuan transfer boleh semua gudang.

## Dampak ke fitur lain
* Alamat baru `GET /wms/hp/kartu-roll` dan `/wms/hp/ringkas`, izin `wms.view`. Papan transfer mendapat `rute` dan `jumlah_roll`; antrean keluar
  mendapat nama pelanggan; antrean potong mendapat nama barang. Tidak ada kolom yang dihapus dan tidak ada data yang diubah.
* Riwayat absen (HP dan komputer) hanya sampai hari ini; cuti yang akan datang tidak ikut.

## Bukti uji
* Peramban 390 px, data latihan, kode sesudah digabung. Staf gudang: terima PO 0 sampai 80 yard (2 roll) → lolos periksa lewat API (layarnya G3-C) →
  rak A1-01 → ambil; ditahan bila muatan belum dicek. Admin gudang: cek muat, berangkat, surat jalan terbit (10 dari 10 cek).
* **Opname Gudang Woven satu kali untuk 3 PT** oleh staf Rancamalang: 10 dari 10 roll, hasil terpisah per PT (14 dari 14 cek), opname sebelumnya
  disetujui di Meja Gudang. Transfer Soreang ke Woven diajukan, disetujui, dikirim, dan diterima lewat HP (kode sebelum gabung terakhir).
* Semua layar menu dibuka sebagai staf (23 cek) dan admin (25 cek), kode sebelum gabung terakhir: tidak ada geser ke samping, tombol minimal 44 px,
  huruf minimal 12 px, tanpa galat.
* Tanpa sinyal: dua roll tersimpan, dipindai ulang tidak dihitung lagi, terkirim sekali saat sinyal kembali. Kamera membaca kode QR di peramban
  yang tidak punya pembaca bawaan (keadaan iPhone); **iPhone sungguhan belum dicoba**.
* Layar dibangun dua kali (jatah unit). Penanda roll, batas pembaca sinar, dan ukuran tombol dicoba di peramban dengan menempelkan baris yang sama
  ke hasil bangunan. Izin "Barang sudah sampai" dan sebutan roll saat tanpa sinyal hanya dibuktikan uji otomatis; perlu dilihat di bangunan berikutnya.
* Uji layar terarah 206 lulus, 0 gagal (17 berkas). Uji server terarah 99 lulus, 0 gagal (8 berkas). 22 penjaga layar dan akses lulus.
* `verify_ui_standard` (207) dan `verify_entity_label` (2) sudah merah di ujung integrasi; dibandingkan per butir, unit ini tidak menambah.
  Tidak dijalankan: `gate.sh`, `tests_mem` penuh, jest penuh.

## Belum
* Cek muat dan opname per jumlah barang (cara lama, tanpa roll) masih lewat Tampilan lengkap.
* "Buat pengiriman" dari HP masih memakai jendela layar komputer. Istilah "job" dan "EPC" masih ada di layar komputer RFID (di luar unit ini).
