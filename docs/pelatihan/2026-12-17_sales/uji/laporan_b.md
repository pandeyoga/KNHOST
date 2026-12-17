# Laporan agen B — uji jalan Flow Krusial Sales S4 · S5 · S7

Tanggal: 17 Des 2026 · aplikasi `main` db0c7fd7 (build produksi :3000, API :8001) · data acuan demo, PT Sukacita (`ent_ksc`).
Sales semua alur: **sales2@ (Bima Saputra)**. Peran lain: salesadmin@ (Rina Kartika), finance@ (Sri Mulyani),
manager@ (Dewi Manager), warehouse@ (Eko Warehouse), admin@ (persiapan toko saja). Kode aplikasi tidak diubah; tidak ada
commit/push.

## Hasil per alur

| Alur | Skrip | Langkah lulus | Layar kunci di skenario | Skenario |
|---|---|---|---|---|
| S4 Bayar dulu (CBD/DP) | `uji/S4_bayar_dulu.js` | **9/9** (LULUS, 0 galat 5xx) | 6 | `src/skenario/S4.json` |
| S5 Periksa & lepas → kirim per muatan → diterima | `uji/S5_lepas_kirim.js` | **11/11** (LULUS, 0 galat 5xx) | 6 | `src/skenario/S5.json` |
| S7 Batal · tutup sisa · retur | `uji/S7_batal_retur.js` | **10/10** (LULUS, 0 galat 5xx) | 6 | `src/skenario/S7.json` |

Bukti: `uji/hasil/S4|S5|S7/hasil.json` + PNG. Semua PNG layar kunci dibuka dan diperiksa (bukan layar kosong/galat).

## Berkas

- `uji/siapkan_b.js` — persiapan data (API resmi, aman diulang): toko **Latihan B · Toko Kain Cahaya** (CUST-0009, PIC Ibu
  Ratna Dewi, profil kredit termin CBD/DP50 bawaan CBD — diajukan finance@, disetujui manager@) dan **Latihan B · Toko
  Tekstil Mawar** (CUST-0010, PIC Pak Hadi Susanto, NET 30), pemegang sales2@; produk DENIM TENCEL TAUPE A (gudang Jakarta).
- `uji/lib_b.js` — pembantu agen B (POS, meja, gudang, API persiapan, rekening sementara). `lib.js` bersama tidak diubah.
- `uji/S4_bayar_dulu.js`, `uji/S5_lepas_kirim.js`, `uji/S7_batal_retur.js` — skrip uji (Run dari `lib.js`).
- `src/skenario/S4.json`, `S5.json`, `S7.json` — skenario sesuai `src/FORMAT_SKENARIO.md`.
- `uji/temuan_b.md` — temuan.

## Pengaturan / data bersama yang sempat diubah

- **Rekening "BCA Operasional KSC"** (Kas & Bank, bukan Pusat Pengaturan): di data acuan *Atas nama* kosong dan *Tampil di
  dokumen pelanggan* mati, sehingga kartu Instruksi Pembayaran tidak menampilkan kode bayar (temuan B-1). S4 mengubahnya
  SEMENTARA lewat `PATCH /bank-accounts/{id}` (Atas nama "PT Sukacita", Tampil = ya) tepat sebelum langkah 4 dan
  **mengembalikannya** (Atas nama "", Tampil = tidak) sesudah tangkapan langkah 5 — ±1 menit per jalan; tercatat di
  `hasil/S4/hasil.json` › notes ("Rekening dikembalikan: {"holder_name":"","show_on_documents":false}").
- Pengaturan global (Pusat Pengaturan) tidak diubah. `sales.cancel_approval_when`, batas bayar, jendela retur = bawaan.

## Sisa data uji

Jalan LULUS terakhir: S4 = KSC/SO-00012 (LB-00003, AR-00003); S5 = KSC/SO-00004 (SJ-00001 + SJ-00002, Selesai);
S7 = SO-A KSC/SO-00021 (tutup sisa, retur SRET-00002 → CN-00001), SO-B KSC/SO-00022 (dibatalkan).
Sisa jalan uji yang gagal di tengah (tidak dihapus): KSC/SO-00001 (dibatalkan), KSC/SO-00002 & SO-00003 (CBD sudah
dibayar, Terkonfirmasi, belum dikirim — muncul di antrean Faktur pajak/Siap cetak), KSC/SO-00016 (Dikirim, sisa ditutup)
dengan retur **SRET-00001 berstatus Diinspeksi yang hanya bisa "Tolak klaim"** (temuan B-11), KSC/SO-00018 (dibatalkan).
Toko latihan B dan SO tidak dihapus.

## Catatan skrip

- Produk DENIM TENCEL TAUPE A juga dipakai agen lain; satu jalan S4 gagal 409 karena roll yang sama — pemilih roll kini
  mulai dari urutan acak (`lib_b.js` › `tambahRoll`).
- S4 dan S7 punya mode lanjut khusus penyusunan (`KN_LANJUT_SO`/`KN_LANJUT_DARI`, `KN_S7_SOA`/`KN_S7_SOB`); hasil yang
  dilaporkan berasal dari jalan PENUH tanpa mode itu.
- Langkah gudang & QC retur S7 (scan terima, SPK QC ditugaskan ke qc@/Mulyadi, periksa, tutup) lewat API resmi, bukan
  layar; persiapan SO S7 (lepas, ambil roll, pengecualian muat, kirim muatan 1) juga lewat API.
- Teks langkah 8 S5 (muatan kedua) di `hasil.json` mengutip toast lama "KSC/SJ-00001" (dua toast bertumpuk); data &
  layar benar (SJ-00002). Pembantu `kirim` sudah diperbaiki untuk jalan berikutnya; S5 tidak dijalankan ulang.

## Temuan (ringkas — rinci di `temuan_b.md`)

B-1 rekening demo belum tampil di dokumen → kode bayar tak tampil · B-2 teks checkout CBD "gudang boleh menyiapkan barang"
bertentangan dengan tahan-sebelum-gudang · B-3 setengah rupiah di pemberitahuan SO & nominal Lapor bayar · B-4 tombol
Terima tunai di samping Lapor bayar · B-6 "TAHAP SEKARANG Diterima pelanggan" saat masih Dikirim · B-7/B-8 kosmetik
pemberitahuan · B-9 bentrok roll (409) tanpa pesan yang tersisa · B-10 lencana "Sudah diperiksa · siap dilepas" pada
pesanan yang menunggu bayar · B-11 jalur QC retur lama membuat retur per roll tak bisa diselesaikan.
