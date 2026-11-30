# G7-A — Komisi KB-1 + KB-2 + N1-b (langkah §(d) 13 + §(e) N1-b; JALUR UANG — angka komisi, ditinjau per tugas)

Sumber: `docs/audit/permintaan-pemilik-2026-11-29/11_peta_dampak_komisi.md` §2 (butir D-xx), §3 tabel, §5 paket KB-1 dan KB-2; `docs/audit/permintaan-pemilik-2026-11-29/03_komisi_final.md` (cara mesin
menghitung hari ini, §6 P1); `docs/audit/permintaan-pemilik-2026-11-29/13_sales_bi_dokumen_todo.md` §7 (N1-b kartu "Capaian & Estimasi Saya"); rancangan
`docs/superpowers/specs/2026-11-23-komisi-per-artikel-design.md` (mesin KA yang sudah ada); keputusan pemilik di `docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md` (M27, M30, M34
dan semua jawaban §M/§O — "semuanya setuju").
Dasar kode: mesin komisi per artikel KA-1…KA-10 (skema & tarif, pengali harga, pengali capaian, pembekuan bulan, mode keduanya
dibayar), G2-B KB-0 (satu sumber kebenaran atribusi, `services/penanggung_tagih.py`), G3-B nilai bertanggal (`config_resolver.nilai_pada`).
Isi:
- **KB-1 jenjang selisih & harga beli:** D-21…D-25, D-10 (potret baris amandemen), D-02, D-35 (baris jenjang tanpa harga beli),
  D-40 (pita bertanggal). Perhitungan sebelum PPN; potret pada pesanan; harga beli tidak tampil ke sales (izin nominal).
- **KB-2 lapisan bulanan + co-sales + beku:** D-03, D-04, D-30, D-33, D-34, D-32, D-36, D-37, D-38, D-13/D-14 (omzet beku), D-40
  (ambang bertanggal), D-43, D-45 (butir tutup bulan); slip berkomponen sebagai antarmuka untuk PY-6a (G8-A) — siapkan, jangan
  ubah slip gaji di jalur ini.
- **N1-b:** kartu "Capaian & Estimasi Saya" (meter per kelompok, revenue, penalti, porsi co-sales) — satu angka capaian yang sama
  dengan mesin/HP/beranda/peringkat.
- **Banding mesin:** `scripts/banding_mesin_komisi.py` (atau padanannya) sekali di akhir paket di data acuan — angka bulan lalu
  yang sudah beku TIDAK berubah; aturan baru bawaan = perilaku hari ini (pengaturan mati/netral sampai pemilik menyalakan).
Peta dampak wajib (§3 tabel peta dampak komisi: HP sales, beranda, peringkat, slip, BTP-5 koreksi, retur, laporan).
Isian uang baru di `nominal_registry` (kelompok `komisi_gaji`, `harga_beli`).

Wilayah: mesin komisi (`commission_*`, `incentive_*`, KA), layar Skema & Tarif / Capaian, `penanggung_tagih` (baca), HP sales kartu capaian.
Hindari: slip gaji/penggajian (`hr_payroll_service` — G8-A), showroom (G7-B), berkas G6.
Rencana rinci: `docs/superpowers/plans/2026-11-29-g7-a-komisi-kb1-kb2.md`.
Laporan: `/tmp/claude-0/-home-user-KNHOST/eae71b8b-a870-5a6b-a6d8-0d7c84ba5037/scratchpad/g7/a-report.md`.
