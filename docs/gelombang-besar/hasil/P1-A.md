# P1-A — Uang: retur antar-PT, tutup buku, insentif, tagihan perbaikan

Status: selesai dikerjakan, menunggu ulasan. Cabang `kerja/P1-A`, dasar `a96a887f`. Rincian uji: `gel/laporan/P1-A.md` (di luar repo).

## Yang berubah untuk pengguna
- **Retur antar-PT (IC1).** Begitu disetujui, rollnya langsung ditahan: tidak bisa dijual, dipindah, atau dibagi ke pesanan Pending. Roll yang
  sudah terpakai menggagalkan persetujuan sebelum jurnal dibuat. Selama barang belum berangkat, rincian retur punya **Ganti roll** dan
  **Batalkan** (jurnal pembalik di dua buku, roll dilepas, tugas gudang ditutup). Retur lama yang buntu selesai lewat dua tombol itu.
- **Tutup buku (C1).** Bulan ditolak ditutup bila ada bulan sebelumnya yang berjurnal dan masih terbuka; bulannya disebut dan tampil di daftar
  periksa. Bulan tanpa jurnal dilewati, penutupan tahunan ikut dihitung. Jurnal yang masuk ke bulan terbuka menandai semua penutupan
  sesudahnya "Perlu tutup ulang". **C2:** pesan periode tertutup menyebut jumlah penyetuju menurut pengaturannya.
- **Insentif (KM1).** Omzet dikurangi pembalik dari semua sumber pendapatan, termasuk surat jalan yang dibatalkan.
- **Perbaikan di mitra (RP1).** Ongkosnya selalu melahirkan tagihan "Menunggu faktur" yang dicocokkan dan dibayar seperti jasa makloon.
  Nomor faktur yang sudah dicatat sebagai tagihan lain ditolak. Dokumen lama tanpa tagihan tampil di saringan **Perlu tagihan** (Gudang ›
  Perbaikan) dan di daftar periksa tutup buku; tombol **Buat tagihan** memindah hutangnya. Tidak ada data lama yang diubah sendiri.
- **Roll rusak total di perbaikan** kini dihapus dari nilai stok (jurnal yang sama). Dulu nilainya tertinggal di akun persediaan.

## Selisih persediaan di data uji (butir 5)
Bukan data rusak. Rp7,9 jt (Kanda) dan Rp14 jt (Sukacita) hanya cara ukur: skrip tinjauan melewatkan roll dalam perjalanan dan roll di mitra.
Sisanya Rp39.375.000 = roll RL-46497 yang ditolak QC: rollnya langsung keluar dari hitungan, jurnalnya baru terbit saat retur beli disahkan.
Dibetulkan di `gl_service._q_roll_di_buku`; sesudahnya ketiga PT di data uji cocok, selisih 0.

## Pintu dan pemeriksa
`interco_return_roll_service` (tahan, ganti, batal), `closing_service.periksa_urutan`, `repair_tagihan_service` (rencana, tagihan, susulan).
Pemeriksanya uji `test_GB_P1-A_*` (6 berkas), `ReturAntarPtRoll`, `RepairBillSection`, `scripts/uji_mati/balapan_retur.py`, dan skenario baru di
`antar_pt.py` dan `pembelian.py`. Kunci baru punya pelanjut di `niat.py`; jurnalnya terdaftar di Posting Gagal.

## Keputusan (bawaan, bisa diubah pemilik)
- `periode.tutup_berurutan` menyala, per PT, berlaku juga untuk tutup tahunan. Tutup Ulang bulan yang sudah tertutup tidak dihalangi.
- Membatalkan retur yang disetujui butuh izin membuat dan menyetujui retur; ganti roll cukup izin membuat. PT penjual tidak bisa membatalkan
  retur yang wajib diterimanya. Retur selesai tidak bisa dibatalkan. Sesudah ditolak gudang, roll yang sama ditahan lagi.
- Tagihan perbaikan mengikuti pengaturan makloon `makloon.jasa_jadi_hutang`. Satu faktur untuk beberapa perbaikan: beri akhiran -1, -2.
- Kerugian roll rusak total masuk 5-9500, kecuali PT sedang mode adaptasi. Tab Perbaikan kini tampil juga untuk Finance (izinnya sudah ada).

## Belum selesai atau belum diuji
- Proses mati saat gudang **menolak** tugas retur (`routers/transfers.py`): baru pulih sesudah pelanjut `transfer_reject` milik G7-T2 digabung.
- Perbaikan lama yang rollnya rusak total tetap menyimpan nilai lamanya di akun persediaan (tidak dimigrasi).
