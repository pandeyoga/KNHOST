# G7-B — Showroom (rancangan c4; langkah §(d) 14; JALUR UANG — kas, kwitansi, jual langsung)

Sumber: `docs/audit/permintaan-pemilik-2026-11-29/00_RINGKASAN_GAP.md` §(c) c4 (11 isi wajib rancangan) dan §(d) langkah 14; `docs/audit/permintaan-pemilik-2026-11-29/02_showroom_kas_lokasi.md` (keadaan
hari ini & celah); `docs/audit/permintaan-pemilik-2026-11-29/09_gap_kas_bank_hutang.md`, `docs/audit/permintaan-pemilik-2026-11-29/10_gap_penjualan_piutang.md` §8b (butir showroom), `docs/audit/permintaan-pemilik-2026-11-29/14_keuangan_rekon_aset_kas_gaji.md`
(KK-1/BK-1 sebelum showroom); keputusan pemilik `docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md` §C (C1…C6), M14, M15, M16 (semua usul disetujui).
Dasar kode: lokasi & lingkup lokasi (G3-B 4e), meja dari izin (G3-A), nominal (G3-C), kartu pelanggan + titipan per PT (G5-A), Lapor
Bayar D2/D3 (G4-B), kas kasir + dana tetap + opname (Kas & Bank 3), kas kecil + BKK/BKM (G5-C), pindah saldo per PT, POS/Portal Sales/HP.
**Fase A ditambah:** tulis dulu rancangan `docs/superpowers/specs/2026-11-30-showroom-design.md` yang menjawab ke-11 isi wajib c4 dari
keputusan pemilik (tafsiran yang belum pasti — mis. C5 — dicatat sebagai keputusan pelaksana, bukan ditanyakan), lalu rencana rinci.
Isi (ringkas, rinci di rancangan): showroom = tanda "menjual" pada lokasi, milik satu PT; rekening Kas Kasir & Kas Kecil per lokasi
(otomatis/ditautkan); lokasi jual terpisah dari lokasi ambil, dipotret di pesanan/kwitansi/kas/opname/setoran; pemeriksaan aktivasi
per PT (urutan B2→B3→B5→B4); jual langsung satu layar (pesanan + kwitansi + serah terima) dan jalur lama "tunai tanpa SJ ke Kas Besar"
ditutup; C6 modal kembalian/batas saldo/tenggat setor/opname sebelum setor/toleransi (pengaturan); izin dipecah tanpa nama peran +
pagar lokasi sebagai izin/sifat; antrean kasir berizin; non-tunai di kasir & belanja kecil (M16) dengan batas F8/LPJ; rekap per lokasi.
Titik henti: aktivasi showroom di PT nyata = sakelar tulis (H5) — bawaan mati; data nyata hanya skrip mode lapor.
Peta dampak wajib (c4 butir 11: komisi walk-in, plafon kredit walk-in, retur tunai, Lapor Bayar, titipan per PT, nominal kas & bank,
HP sales, Meja Keuangan per lokasi, tutup buku, opname per lokasi).

Wilayah: lokasi/showroom baru, POS/jual langsung, kasir (antrean, setoran), kwitansi tunai di lokasi, layar Kas & Bank chip showroom.
Hindari: mesin komisi (G7-A — komisi walk-in cukup lewat atribusi yang ada, sebut di laporan), berkas G6 (lihat brief bersama).
Rencana rinci: `docs/superpowers/plans/2026-11-29-g7-b-showroom.md`.
Laporan: `/tmp/claude-0/-home-user-KNHOST/eae71b8b-a870-5a6b-a6d8-0d7c84ba5037/scratchpad/g7/b-report.md`.
