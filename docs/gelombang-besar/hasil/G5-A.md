# G5-A — Dasbor penjualan dengan satu definisi angka

Status: **selesai**. Dasar `341dd628`, cabang `kerja/G5-A`.

## Yang berubah bagi pengguna
- Menu baru **Penjualan → Dasbor Penjualan** (komputer dan HP): kartu Pesanan, Terkirim, jumlah pesanan, rata-rata, pelanggan aktif, barang terlaris.
  Kartu, titik grafik, dan baris rincian bisa diklik sampai ke daftar pesanan pembentuk angkanya.
- Periode bebas (12 pilihan), pembanding (periode sebelumnya, bulan lalu pada jumlah hari sama, tahun lalu, tanpa), saringan pelanggan, barang, kategori,
  warna, kota, sales, saluran, dan PT. Grafik harian/mingguan/bulanan dengan garis pembanding putus-putus dan tabel padanannya.
- Unduh Excel (ringkasan, angka grafik, rincian, daftar dokumen) dan PDF berkop PT menurut saringan aktif, juga dari HP dan juga per daftar.
- Dua angka bernama: **Pesanan** (tanpa PPN, tanpa batal/draf/ditolak/kedaluwarsa/sample/pengganti retur) dan **Terkirim** (kiriman − retur − koreksi).
  Yang tidak dihitung ditulis jumlah dan nilainya, bisa diklik.
- Tab "Dasbor" di Pesanan dan dasbor pesanan HP dialihkan ke layar ini; tautan, kartu beranda, dan tur ikut diarahkan.

## Cara kerjanya
- Definisi satu tempat: `services/definisi_penjualan.py`. Mesin angka: `services/dasbor_penjualan.py` atas `fact_sales_lines` dan `fact_shipment_sales`.
  Rute `/api/penjualan/{ringkasan,tren,rincian,dokumen,opsi,unduh}`; izin baru `sales_dashboard.view` / `.export`; cakupan sales, lini, dan PT berlaku;
  nominal tidak dikirim bagi peran yang nominalnya disembunyikan.
- Tabel fakta kini dicocokkan dengan pesanannya (tugas 5 menit, 90 hari terakhir; semua saat bentuknya berubah) dan disusulkan saat layar dibuka.
- Penjaga INV-JUAL-01 (`scripts/guardrails/verify_definisi_penjualan.py`, masuk `gate.sh`) menolak penjumlahan penjualan baru di luar modul.

## Bukti uji
- Uji baru: `test_GB_G5-A_{definisi,fakta,dasbor}.py` 40 lulus (angka dihitung tangan; hitung langsung = tabel fakta untuk batal, koreksi, retur, porsi);
  layar `dasborPenjualan.test.js` lulus.
- Uji lama terkait, backend: 322 lulus sebelum perapian terakhir (1 dilewati), lalu 190 uji lulus pada kode akhir (insentif, atribusi, belanja toko,
  Tanya KN, peran, sapuan izin). Layar: semua berkas terkait lulus kecuali satu kasus `phase4R3` (tutup form Tolak PR), yang juga gagal pada `341dd628`.
- Uji lama disesuaikan karena aturannya berubah: `iter57` (dasar 90 hari), `review_iter86` (saringan status dan sample), `phase3P3b`, `uat26D2`, `roleReach`.
  Kasus penjualan di `iter57` dan `review_iter86` dijalankan terhadap server uji: 5 lulus; kasus lain di dua berkas itu tidak dijalankan.
- Penjaga: INV-JUAL-01, izin, menu, kontras, galat, tautan hijau. `verify_ui_standard`, `verify_ui_baku`, `verify_auth_coverage` merah sejak dasar;
  dibandingkan dengan `341dd628`, tidak ada butir pelanggaran baru.
- Server uji: Pesanan 2026 dihitung terpisah langsung dari dokumen pesanan = layar untuk tiga PT (Rp 3.933.314.330, Rp 127.998.180, Rp 76.655.960);
  daftar, Excel, PDF, dan beranda menunjukkan angka yang sama. Terkirim Okt–Des = pendapatan di jurnal untuk tiga PT (per bulan, Sukacita berbeda di
  Nov/Des karena jurnal data uji bertanggal lain dari surat jalannya).
- Data besar (40.030 pesanan): layar penuh bulan ini 0,1 detik, setahun 0,9–1,5 detik, tiga tahun 1,6 detik (mesin lebih sibuk: sampai 5 detik).
- Dilihat di peramban: komputer 1366 px (admin, sales, gudang yang tak berizin) dan HP 390 px (manajer, sales), tanpa geser samping, tanpa galat.

## Dampak ke fitur lain
- Ikut memakai definisi ini: Beranda admin/manajer, laporan penjualan & pelanggan teratas, rincian toko, analitik AI, Tanya KN, ekspor barang.
  Angkanya bisa berubah: dulu sebagian termasuk PPN atau hanya pesanan terpenuhi.
- KPI, target, komisi, dan insentif **tidak** berubah nilainya; labelnya kini "termasuk PPN". Belanja toko di Pergerakan Pelanggan tetap.
- Diperbaiki sekalian: pesanan yang dibagi dua sales tercatat terlalu kecil di perkiraan dan wawasan AI (porsi dikalikan dua kali).
- Berkas bersama tersentuh: `ExportMenu.jsx` (+`sumber`), `verify_ui_standard.py` (tombol Unduh ber-`sumber` wajib menunjuk rute yang ada), `pdf_engine.py`
  ("No." hanya bila ada nomor), `KOMPONEN.md` (+`KNMultiSelect`), `petaEndpointIzin.json`, `check_nav_map.py`, `standard.css` (+`.kn-baris-klik`), `components.css`
  (kartu angka baku kini mengikuti jumlah kolomnya di komputer; dulu selalu dua kolom di semua layar).

## Keputusan
- Retur mengurangi Terkirim, bukan Pesanan. Sample berbayar ikut di Terkirim (sama dengan pembukuan) dan disebut nilainya.
- Pesanan yang dibagi beberapa sales dihitung menurut porsinya. "Saluran" = golongan pelanggan.
- Finance dan Admin Sales ikut mendapat izin dasbor; MD dan gudang tidak. Semua bisa diubah di Peran & Akses.
- Kota dan golongan memakai data toko saat tabel fakta dibangun.

## Belum
- Instalasi lama membangun ulang tabel fakta sekali (tugas 5 menit pertama); selama itu layar memberi tahu angkanya belum lengkap.
- Kepala halaman menu HP sales menutup sekitar 14 px isi di bawahnya (`styles/mobile.css:105`, berlaku untuk semua submenu); di layar ini diberi jarak.
