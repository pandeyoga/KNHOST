# P1-E — Sisa temuan HP, tablet, dan tampilan

Status: selesai dikerjakan, menunggu ulasan. Cabang `kerja/P1-E`, sudah digabung dengan ujung bersama `cb96e9c0`.

## Yang berubah untuk pengguna
- **Taksiran Permintaan Internal** (X-1) memakai harga jual, sama dengan formulirnya, di semua tempat dokumen itu terbaca.
- **Tabel lebar** (T-1, T-2, T-3, T-5) menyesuaikan diri di tablet dan 1366: kolom kurang penting dilipat, namanya disebut, dan bisa
  dibuka lagi. Kolom uang tidak tertutup tombol dan angkanya tidak patah. Cara pakai: `KOMPONEN.md` bagian Tabel.
- **Barang datang atau diambil yang tidak sesuai** (G-9) masuk Meja Gudang dan Persetujuan, bisa diputus di HP oleh yang berhak, dan
  putusannya dikabarkan ke pelapor.
- **HP** (K-1, Q-2, M-1, S-8, S-15, S-16, S-17, T-4): pindah layar ditandai di satu pintu; kelompok menu membuka layar pertama yang boleh;
  kartu harga khusus menulis batas harga dan bukti; "Buat sample" membawa jenisnya sampai pesanan jadi; bukti pesanan dikirim dari kartu.
- **Sesudah uang tersimpan** (K-3) semua layar ikut segar. **Order Makloon** (M-2) menunjukkan semua syarat sekaligus. Cakupan data dan gerbang RFID memakai nama sehari-hari (R-1, butir 7).
- **Cetakan** (N1, N2): nama sangat panjang dipatahkan; jumlah lembar Daftar Kemasan sama dengan yang tercetak. Dua alarm palsu
  pemeriksa keutuhan ditutup (P1).

## Pintu bersama
`useKolomMuat` · `kendala_gudang.py` + `JendelaKendala` · `perubahanUang.js` · `pdf_lampiran.py`. Pemeriksanya uji, bukan penjaga `gate.sh`.

## Bukti
- Uji P1-E merah di kode lama: taksiran 6, barang tidak sesuai 4, selisih bayar 2, syarat makloon 2, tabel 4. Uji cetakan tidak punya
  bukti merah yang bersih (modulnya baru). Sesudah gabung terakhir: server 62 lulus, layar 85 lulus. Tetangga lain lulus sebelum itu.
- Peramban, admin, 27 layar pada 768, 1024, dan 1366: tabel tidak melewati tempatnya, kecuali `my-approvals` di 1024 (43 px, kolom Nilai
  tertutup). Sudah dibetulkan di komponen (teks turun baris), tetapi **baru dicek dengan gaya yang disuntikkan**, belum dibangun ulang.
- Peramban HP 390: manajer memutus barang kurang sampai tersimpan; "Buat sample" membuka katalog dengan penandanya.
- Penjaga hijau: `isian_angka`, `jendela_aman`, `ui_baku`, `role_label`, `error_notice`.
- **Penjaga merah**: `approval_queues` 18 (16 sama dengan pohon dasar, 2 dari pintu tagihan perbaikan P1-A); `home_kpi` 2, `line_scope` 1,
  `ui_standard` 109 sama dengan pohon dasar. Diukur sebelum gabung terakhir.
- **Belum diuji**: `gate.sh`, uji penuh, K-3 (bayar pemasok) di peramban, dan layar sesudah P1-B ikut digabung.

## Keputusan bawaan (bisa diubah pemilik)
- Barang tidak sesuai: yang memutus semua pemegang `wms.approve`; pilihan bawaannya "terima yang datang saja".
- Taksiran dokumen lama dihitung ulang saat dibaca, tanpa migrasi. Cakupan data hanya bagi pemegang `audit.view`.
- Nama toko baru paling panjang 160 huruf; nama lama tidak disentuh. Kolom uang utama, status, dan Aksi tidak pernah dilipat.

## Ditampung
- "allocated" tidak ditemukan sumber tampilannya. "Saldo kredit" masih ada di berkas unit lain (`posting_registry.py`,
  `finance_case_actions.py`), `gl_service.py`, dan `payment_method_service.py`.
- Istilah teknis Wizard Makloon (PPI, lumpsum, output) dan "Disetujui (ACC)" di permintaan desain belum diganti.
- Kabar pengambilan yang tidak sesuai masih dialamatkan per nama peran.
