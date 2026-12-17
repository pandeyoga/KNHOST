# Laporan agen C — S3 Harga khusus · S6 Menagih (uji jalan 17 Des 2026)

Aplikasi: build produksi `main` db0c7fd7 (http://localhost:3000, API :8001), data acuan demo. Akun: `sales@` (Ayu
Marketing), `manager@` (Dewi Manager), `finance@` (Sri Mulyani), persiapan `admin@`, `salesadmin@`, `warehouse@`.
Semua tombol diklik lewat layar; langkah persiapan lewat API resmi (tidak dipotret).

## Hasil per alur
| Alur | Skrip | Langkah lulus | Layar kunci | Hasil |
|---|---|---|---|---|
| S3 Harga khusus untuk satu pesanan | `uji/S3_harga_khusus.js` | **11/11** (termasuk 2 persiapan API) | 7 | `uji/hasil/S3/hasil.json` — LULUS, 0 galat 5xx |
| S6 Menagih: pengingat, janji bayar, uang masuk, capaian | `uji/S6_menagih.js` | **10/10** (termasuk 1 persiapan API) | 7 | `uji/hasil/S6/hasil.json` — LULUS, 0 galat 5xx |

Setiap PNG layar kunci sudah dibuka dan dicek isinya (bukan kosong/spinner/galat).

**S3** — sales@ minta Rp 18.500/yard (normal Rp 20.000) di Checkout → `KSC/SO-00019` lahir "Dipesan · Menunggu approval
harga khusus" (harga normal) → Sales tidak punya Setujui/Tolak (API putus oleh sales@ → 403) → manager@ [Tinjau & Putuskan]
→ [Setujui] → harga baris Rp 18.500, total Rp 1.110.666 → Rp 1.027.366. Jalur tolak: `KSC/SO-00020` minta Rp 16.000 →
manager@ [Tolak] dengan catatan → Sales melihat tiga pilihan → [Lanjut harga normal (Rp 20.000)] → harga tetap normal.

**S6** — `KSC/SO-00017` (NET 14, Surat Jalan `KSC/SJ-00004`) → sales@ Penagihan & Penerimaan (14h lagi, Perlu Diingatkan 1)
→ [Tandai sudah diingatkan] → [Catat tindak lanjut] janji Rp 1.157.286 · 18 Des 2026 → finance@ [Terima pembayaran] →
kwitansi `KSC/AR-00005` → sales@ melihat SO "Lunas", janji "Ditepati" di kartu toko, dan kartu Beranda "Capaian & Insentif
Saya" (Omzet Rp 2.060.800 · Uang masuk Rp 2.287.488 · Komisi berjalan Rp 0).

## Berkas
- `uji/siapkan_c.js` — toko latihan (aman diulang): `Latihan C · Toko Kain Permata` (CUST-0020, PIC Ibu Lestari Handayani,
  tempo 30 hari) dan `Latihan C · Toko Tekstil Berkah` (CUST-0021, PIC Pak Rudi Hartono, tempo 14 hari), pemegang sales@,
  PT Sukacita; produk HANAMI 12986 COKSU A (Rp 20.000/yard). Ringkasan: `uji/hasil/siapkan_c.json`.
- `uji/lib_c.js` — pembantu agen C (disalin dari pola `lib_a.js`/`lib_b.js`; POS, potret bersorot, pilih tanggal, kirim SO
  lewat API, pembatal SO latihan lama, `percepat` = batas tunggu jaringan 3 dtk).
- `uji/S3_harga_khusus.js`, `uji/S6_menagih.js` — skrip uji (`Run` dari `lib.js`).
- `src/skenario/S3.json`, `src/skenario/S6.json` — skenario sesuai FORMAT (langkah = langkah uji yang lulus; 7 bergambar
  per alur, plus 2 langkah tanpa gambar per alur: Setujui/Tolak Manajer di S3, Simpan janji & simpan kwitansi di S6).
- `uji/hasil/S3/*.png`, `uji/hasil/S6/*.png` + `hasil.json`.
- `uji/temuan_c.md` — temuan.

## Data yang ditinggalkan di DB bersama
- Toko CUST-0020, CUST-0021 (baru). S3: `KSC/SO-00019` (Disetujui, harga khusus) dan `KSC/SO-00020` (Dipesan, harga normal)
  masih membooking 1 roll masing-masing; SO S3 jalan sebelumnya (`00006/00007/00010/00013/00014`) sudah dibatalkan oleh skrip.
  Jalan ulang S3 membatalkan SO terbuka toko CUST-0020 lebih dulu.
- S6: `KSC/SO-00015` & `KSC/SO-00017` terkirim dan lunas (kwitansi `KSC/AR-00004`, `KSC/AR-00005`); catatan tindak lanjut
  & janji di CUST-0021.

## Pengaturan yang diubah
Tidak ada. Tidak ada pengaturan global/Pusat Pengaturan yang disentuh; plafon & termin hanya pada toko latihan sendiri
(lewat profil pembayaran saat toko dibuat).

## Temuan (rinci di `uji/temuan_c.md`)
- **C-1 (sedang–tinggi):** Sales melihat kwitansi toko milik sales lain di Riwayat Pembayaran (AR) — `GET /ar-receipts`
  tanpa saringan pemilik.
- **C-2 (sedang):** sesudah [Lanjut harga normal] entri berlencana "DIBATALKAN — BARIS DIHAPUS" padahal baris tidak dihapus.
- C-3 pemberitahuan SO + harga khusus terpotong di bilah atas · C-4 persen bertitik desimal ("-7.5%", "0.7%") ·
  C-5 "Reminded" mentah di kartu toko · C-6 janji bayar tak terlihat di daftar Penagihan · C-7 tahap SO beda untuk posisi
  yang sama · C-8 komisi Rp 0 karena tarif artikel demo kosong · C-9 koreksi riset (status `reserved` + sub-status).

## Catatan untuk pembangun deck
- Kartu Penagihan Sales ikut memperlihatkan kwitansi toko Latihan B (C-1) di `S6/01` dan `S6/02` bagian bawah.
- Angka Omzet/Uang masuk di `S6/07` memuat dua SO latihan S6 (jalan uji pertama `KSC/SO-00015` dan final `KSC/SO-00017`).
