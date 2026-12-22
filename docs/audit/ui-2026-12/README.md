# Audit UI Desember 2026 — analisis ulang (acuan yang berlaku)

Ditulis 22 Des 2026 terhadap `origin/main` `b4e0d43b`. Berkas ini **menggantikan kesimpulan** `00_POLA_KESALAHAN.md` dan
`01_INVENTARIS_VARIAN.md`. Masukan pemilik UI-P01…P13 tetap di `../metodologi/KONTEKS_AUDIT_KNHOST.md`.

## Cara mengukur
- Sebelumnya: menghitung teks kelas dan nama komponen di kode. Itu bukan rupa di layar.
- Sekarang: aplikasi dijalankan, 217 view dan tab di dalamnya dibuka (185 layar unik, 346 keadaan), lalu gaya yang
  **benar-benar tampil** dibaca dari peramban dan dikelompokkan.
- Batas: akun Admin, PT Sukacita, lebar 1366 px, data uji lokal. HP, tablet, peran lain, jendela pop-up, dan layar rincian
  dokumen **belum** diukur. 10 keadaan belum selesai memuat saat diukur. Daftar berbentuk tabel yang bukan elemen `<table>`
  (sekitar 46 berkas) belum ikut hitungan kepala tabel.

## Pola akar: perbaikan ditaruh di layar, bukan di sumber rupanya

Pada 16 Nov pemilik sudah memberi 43 masukan dengan permintaan yang sama. Analisisnya (P1–P10) benar, standarnya ditulis
(`docs/blueprint/04_POLA_UI.md`), dan semua gelombang layar ditandai selesai. Hasilnya tidak terasa karena:

| # | Sebab | Bukti |
|---|---|---|
| A1 | **Gaya dasar bertentangan dengan standar.** Standar §3: label kolom tanpa huruf besar. CSS dasar memaksa huruf besar. | 122 dari 122 kepala tabel yang tampil berhuruf besar (`components.css:763`, `:897`); label kartu `:219` |
| A2 | **Satu variabel warna rusak.** `--text-muted` dipakai tanpa pernah dibuat, sehingga warnanya jatuh ke hitam. | Separuh kepala tabel hitam (59), separuh abu (58); 728 tab dalam layar hitam, tab hub abu |
| A3 | **Standar sendiri melahirkan keluhan.** §2.A menaruh tab hub di atas judul dan menulis judul lagi di isi, padahal bilah atas sudah berjudul. | 45 layar menulis judul dua kali, 27 di antaranya dengan nama berbeda; 69 judul bilah atas terpotong |
| A4 | **Komponen baru ditambah, yang lama tidak dipensiunkan.** | `StatusBadge` hidup bersama `.status-pill` dan 24 definisi `Pill`/`StatusPill`; 19 definisi kartu angka |
| A5 | **"Selesai" dinilai dari teks kode, bukan dari layar.** Penjaga `verify_ui_standard.py` ada dan bekerja untuk sebagian hal, tetapi tidak memeriksa rupa tabel, kartu, tab, atau judul; tidak dijalankan di CI; dan sekarang merah. | Warna 16.667→14.903 dan huruf kecil 6.865→6.130 turun; lencana buatan 560→627 dan kosong palsu 308→325 naik |
| A6 | **Standar masih berstatus "USULAN — menunggu validasi pemilik"** ketika disebarkan ke semua layar. Catatan persetujuan pemilik tidak ditemukan. | kepala `04_POLA_UI.md`; `PILOT_POLA.md` §4 |

## Berapa rupa yang sebenarnya ada

| Jenis | Rupa yang tampil | Sebaran | Keputusan |
|---|---|---|---|
| Kepala tabel | 5 (praktis **2**) | 117 dari 122 berasal dari dua aturan dasar | abu, huruf biasa, 12 px |
| Isi tabel | 15 | `.data-table` 12,5 px, jarak 9×12, di 33 dari 64 layar | pakai itu |
| Tab | 4 (praktis **2**) | 1.825 dari 1.857 dari satu kelas `.tab-button` | tebal abu (UI-P02, sudah dipilih) |
| Kartu angka | 41 (praktis **4 keluarga**) | `.metric-card` 257 dari 669 kartu; gaya pilihan baru di 8 layar | gaya RFID/Beranda (UI-P01, sudah dipilih) |
| Lencana | **37 bentuk, 62 pasangan warna** | paling kacau | `StatusBadge`: 12 px, bulat; berikon untuk status, tanpa ikon untuk keterangan |
| Tombol | **55 bentuk**, 21 tinggi; tombol utama 19 bentuk | utama terbanyak 36 px, tebal | 36 px di halaman, 28 px di dalam baris |
| Isian & pilihan | **36**; kotak cari saja 15 | putih berbingkai abu 36 px di 89 layar | pakai itu, termasuk kotak cari |
| Ukuran huruf | 21 | 9–26 px | 12/13/14/16/20 (sudah ada di standar) |

Contoh gambar: `bukti/lembar_kartu.jpg`, `lembar_tabel.jpg`, `lembar_lencana.jpg`. Angka lengkap: `bukti/hasil_rupa.txt`,
`bukti/hasil_pola.txt`.

Di luar rupa: 551 dari 669 kartu angka tidak bisa diklik (standar mewajibkan bisa); 62 dari 159 keadaan berkartu isinya nol
semua (data uji lokal, jadi ini batas atas); pita "Angka untuk PT" tampil di 29 layar, 11 di antaranya tanpa nominal rupiah;
18 layar isinya berhenti sebelum 45% tinggi layar.

## Rencana perbaikan total, dari yang paling banyak dampaknya

1. **Lapis sumber.** Betulkan aturan dasar: `--text-muted`, kepala tabel, tab, kartu `.metric-card`. Simulasi di peramban
   (`bukti/simulasi.jpg`) memakai 13 baris CSS dan menyentuh ±96% kepala tabel, ±98% tab, dan 257 kartu.
2. **Kerangka halaman.** Judul satu kali, urutan judul → tab tetap, bilah atas dirampingkan. Standar §2.A diubah dulu.
3. **Lencana, tombol, isian, kartu lokal.** Arahkan definisi lokal ke komponen baku, lalu **hapus** yang lama.
4. **Cacat khusus** per layar dan fitur yang belum lengkap (UI-P07, P08, P11, P12).
5. **Penjaga berbasis layar.** Alat di `alat/` dijalankan tiap gelombang; jumlah rupa hanya boleh turun. Penjaga lama
   dihijaukan dan dimasukkan ke CI.

Tiap lapis: ukur → perbaiki → ukur ulang → foto sebelum/sesudah dilihat pemilik → baru lanjut.

## Koreksi atas catatan sebelumnya

| Catatan lama | Yang benar |
|---|---|
| PL-0 "tidak ada gerbang mutu, standar tidak ditegakkan otomatis" | Penjaga ada; lihat A5 |
| "Tabel 49 gaya kepala kolom", "tab 7 cara" | Hitungan teks kelas. Yang tampil: 2 utama dan 2 utama |
| "Tombol sudah relatif seragam" | Salah: 55 bentuk |
| "±12 token tak terdefinisi, 96 pemakaian" | 2 token (`--text-muted`, `--text`), 12 pemakaian; sisanya terdefinisi atau punya cadangan |
| "Pita PT di 16 layar non-keuangan" | 29 layar menampilkan pita, 11 tanpa nominal rupiah |
| UI-P01 "tidak ada komponen kartu bersama" | Ada (`MetricRow`, `MetricCard`), tetapi tidak dipakai menyeluruh |
| UI-P07 "tidak ada penugasan kendaraan atau sopir" | Ada, di jendela **Buat Pengiriman**. Yang benar: tab Picking & Trip tidak menyimpan hasil dan tidak menyambung ke sana |
| UI-P11 "empat ukuran huruf"; UI-P12 "delapan tab berangka 0" | Tiga ukuran; tujuh tab |

## Belum dikerjakan
- Audit data (metodologi dua putaran) belum dimulai.
- Sapuan HP/tablet, peran lain, pop-up, dan rincian dokumen.
- Belum ada kode aplikasi yang diubah.

## Mengulang pengukuran
Aplikasi hidup di :3000 dan :8001 dengan data acuan, lalu dari `alat/`: `node buat_views.mjs`,
`KN_SANDI_DEMO=… node masuk.js admin=<akun>`, dan `node ukur_rupa.js <bagian> <jumlah bagian> 1366 admin h_<bagian>.json 1`.
Jalankan backend beberapa proses (`--workers 4`, `KN_DISABLE_SCHEDULER=1`); satu proses membuat layar terukur saat masih memuat.
