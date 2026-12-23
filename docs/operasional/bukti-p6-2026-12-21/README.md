# Bukti pembersihan stok latihan di produksi (P6) — 21 Des 2026

Atas persetujuan pemilik ("ya tiga keputusan setuju", 21 Des 2026).

- Backup sebelum: `deploy/backups/kainnusantara-2026-12-21_0950.archive.gz` (8,9 MB).
- `laporan-cek-prod.md` — hasil `bersihkan_stok_latihan.py --cek` di produksi (hanya baca).
- `terapkan-prod.log` — hasil `--terapkan --daftar … --backup-ok`: 46.502 roll latihan dihapus, 46.488 mutasi
  `initial_stock`, 359 lot kosong, 369 segmen saldo dihitung ulang, 0 ditolak / berubah saat hapus.
- Sisa 132 roll: 47 roll latihan yang dirujuk dokumen latihan (ditahan sampai transaksi latihan dibersihkan
  sebelum keuangan dipakai) + 85 roll dijaga (48 LILYSA pendaftaran, 25 penerimaan, 10 makloon, 2 transfer).
- Skrip dihapus lagi dari kontainer sesudah dijalankan.
