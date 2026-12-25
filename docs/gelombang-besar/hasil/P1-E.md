# P1-E — Sisa temuan HP, tablet, dan tampilan

Status: selesai dikerjakan, menunggu ulasan. Cabang `kerja/P1-E`, sudah digabung dengan ujung bersama `0327cc6f`.

## Yang berubah untuk pengguna
- **Taksiran Permintaan Internal** (X-1) memakai harga jual, sama dengan formulirnya, di semua tempat dokumen itu terbaca.
- **Tabel lebar** (T-1, T-2, T-3, T-5) menyesuaikan diri di tablet dan 1366: kolom kurang penting dilipat, namanya disebut, dan bisa
  dibuka lagi. Kolom uang tidak tertutup tombol dan angkanya tidak patah. Cara pakai: `KOMPONEN.md` bagian Tabel.
- **Barang datang atau diambil yang tidak sesuai** (G-9) masuk Meja Gudang dan Persetujuan, bisa diputus di HP oleh yang berhak, dan
  putusannya dikabarkan ke pelapor.
- **HP** (K-1, Q-2, M-1, S-8, S-15, S-16, S-17, T-4): pindah layar ditandai di satu pintu; kelompok menu membuka layar pertama yang boleh;
  kartu harga khusus menulis batas harga dan bukti; "Buat sample" membawa jenisnya sampai pesanan jadi; bukti pesanan dikirim dari kartu.
- **Sesudah uang tersimpan** (K-3) semua layar yang memuatnya ikut segar lewat satu sinyal.
- **Order Makloon** (M-2) menunjukkan semua syarat sekaligus. Cakupan data dan gerbang RFID memakai nama sehari-hari (R-1, butir 7).
- **Cetakan** (N1, N2): nama sangat panjang dipatahkan; jumlah lembar Daftar Kemasan sama dengan yang tercetak. Dua alarm palsu
  pemeriksa keutuhan ditutup (P1).

## Pintu bersama
`useKolomMuat` (lipat kolom) · `kendala_gudang.py` + `JendelaKendala` (putusan barang tidak sesuai) · `perubahanUang.js` (sinyal segar) ·
`pdf_lampiran.py` (bagi lembar sesudah sidik isi). Tidak ada penjaga baru di `gate.sh`; pemeriksanya uji `test_GB_P1-E_*` dan uji layar.

## Bukti
- Uji gagal dulu untuk X-1 (6 merah di kode lama), tabel (5 merah), dan G-9. Server sesudah digabung: 72 lulus (5 berkas P1-E dan 4
  tetangga). Sebelum digabung 127 tetangga lain lulus; tidak diulang. Layar sesudah digabung: 343 lulus, lalu 94 lulus.
- Peramban, admin, 28 layar pada 768, 1024, dan 1366: tidak ada tabel yang melewati tempatnya, kecuali `my-approvals` di 1024 (43 px,
  kolom Nilai tertutup). Sudah dibetulkan di komponen (teks turun baris) dan **baru dicek dengan gaya yang disuntikkan**.
- Peramban HP 390: manajer memutus barang kurang sampai tersimpan; "Buat sample" membuka katalog dengan penandanya.
- Penjaga hijau: `isian_angka`, `jendela_aman`, `ui_baku`, `role_label`, `entity_label`, `error_notice`, `ui_contrast`.
- **Penjaga merah**: `approval_queues` 18 (16 sudah ada di pohon dasar, 2 dari pintu tagihan perbaikan P1-A), `home_kpi` 2, `line_scope`
  1, `ui_standard` 109 (diukur sebelum digabung). Tiga yang terakhir sama dengan pohon dasar.
- **Belum diuji**: `gate.sh`, uji penuh, dan K-3 (bayar pemasok) di peramban.

## Keputusan bawaan (bisa diubah pemilik)
- Barang tidak sesuai: yang memutus semua pemegang `wms.approve`; pilihan bawaannya "terima yang datang saja".
- Taksiran dokumen lama dihitung ulang saat dibaca, tanpa migrasi. Cakupan data hanya bagi pemegang `audit.view`.
- Nama toko baru paling panjang 160 huruf; nama lama tidak disentuh. Kolom uang utama, status, dan Aksi tidak pernah dilipat.

## Ditampung
- "allocated" tidak ditemukan sumber tampilannya. "Saldo kredit" masih ada di berkas unit lain (`posting_registry.py`,
  `finance_case_actions.py`), `gl_service.py`, dan `payment_method_service.py`.
- Istilah teknis Wizard Makloon (PPI, lumpsum, output) dan "Disetujui (ACC)" di permintaan desain belum diganti.
- Kabar pengambilan yang tidak sesuai masih dialamatkan per nama peran.
