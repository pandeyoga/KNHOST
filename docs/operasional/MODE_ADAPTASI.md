# Mode Adaptasi Inventory — runbook

> Kerangka. Bagian lain runbook (urutan P6 → aktifkan mode per PT, BMM untuk barang baru dan stok rak lewat Pendaftaran
> awal, koreksi & cetak ulang, catatan gerbang keluar, catatan go-live keuangan §9) dilengkapi Task 10 rencana
> `docs/superpowers/plans/2026-12-20-mode-adaptasi-inventory.md`. Spesifikasi: `docs/superpowers/specs/2026-12-20-mode-adaptasi-inventory-design.md`.

## BKL macet

Barang Keluar Manual (BKL, `manual_issues`) yang berhenti di tengah posting tetap berstatus **Sedang diposting**. Bila
sebagian roll sudah tercatat keluar (`delivered` / `consumed`), dokumen **tidak bisa dibatalkan** (status keluar roll
tidak dibalik) dan hanya bisa **diselesaikan dengan Posting**. Layar rincian menampilkan keadaannya di
`petunjuk_posting`; jawaban API posting yang gagal = **409 `POSTING_TERHENTI`** dengan sebab di pesannya.

Periksa dulu keadaannya di rincian dokumen:

| Yang tampil | Arti | Yang dilakukan |
|---|---|---|
| "Posting sedang berjalan (aktivitas terakhir …)" | Prosesnya masih jalan, atau terputus tanpa sempat membereskan diri | Tunggu 10 menit tanpa aktivitas, lalu tekan **Posting** lagi (atau **Batal** bila belum ada roll yang keluar). |
| "Posting terhenti di tengah … tekan Posting lagi" | Sebagian roll sudah keluar; sisanya bisa diselesaikan | Tekan **Posting**. Bila ditolak, lihat tiga kasus di bawah. |
| "Posting terhenti: roll … tidak lagi dipegang dokumen ini … hubungi admin gudang" | Kasus 1 (dokumen terblokir, `posting_blocked`) | Admin: kasus 1. Posting ulang tidak menyelesaikannya. |

### Kasus 1 — roll baris dilepas proses lain sesudah sebagian roll keluar

Tanda: petunjuk menyebut nomor roll yang "tidak lagi dipegang dokumen ini"; dokumen punya `posting_blocked`
`{code: "BARIS_TIDAK_DIPEGANG", rolls: [...]}`. Sistem sengaja **tidak** memosting dokumen sebagian (roll baris itu
tidak tercatat keluar), dan mutasi keluar roll itu dari percobaan yang terputus sudah dihapus — stok roll itu tetap
benar.

1. Catat nomor dokumen dan nomor roll dari petunjuk.
2. Cek fisik roll itu: masih di rak, atau ikut keluar bersama roll lain dokumen ini?
3. Belum ada layar untuk memperbaikinya. **Jangan ubah data langsung di database.** Eskalasi ke admin sistem dengan
   hasil cek fisik:
   - roll **ikut keluar** → perbaikan data yang ditinjau: roll dipasang kembali ke dokumen (dicadangkan dokumen itu),
     lalu dokumen diposting;
   - roll **masih di rak** → keputusan pemilik: dokumen diselesaikan tanpa baris itu atau ditutup dengan catatan. Ini
     butir terbuka (STOP & ASK), belum ada jalur baku.

### Kasus 2 — mode adaptasi PT dimatikan sesudah roll keluar

Tanda: Posting ditolak 403 `MODE_ADAPTASI_MATI` ("Mode adaptasi tidak aktif untuk PT ini").

1. Admin pengaturan menyalakan lagi `inventory.mode_adaptasi` untuk PT dokumen itu (Pusat Pengaturan), dengan alasan
   "selesaikan BKL <nomor>".
2. Pengguna berizin `inventory.manual_out` menekan **Posting** pada dokumen itu.
3. Bila memang harus mati, matikan lagi mode adaptasi sesudah semua BKL yang macet selesai.

### Kasus 3 — periode buku ditutup sesudah roll keluar

Tanda: Posting ditolak 409 dengan pesan periode tertutup untuk tanggal dokumen. Mutasi keluar BKL bertanggal tanggal
dokumen, jadi periodenya harus terbuka saat posting diselesaikan.

1. Pemegang izin `period.unlock` membuka sementara periode tanggal dokumen untuk PT itu (Buka Kunci Periode).
2. Tekan **Posting** pada dokumen.
3. Tutup lagi periodenya.

### Juga

- Kontrol dua orang `kontrol.barang_keluar_manual` = "2": posting (termasuk penyelesaian) harus oleh orang lain
  dari pembuat/pengubah draf.
- Dokumen yang belum mengeluarkan roll apa pun bisa **Batal** biasa: reservasi dilepas, potongan roll digabung kembali
  ke induknya (potongan yang induknya sudah terpakai menjadi roll tersendiri berstatus Tersedia dan disebut di
  keterangan galat dokumen).
