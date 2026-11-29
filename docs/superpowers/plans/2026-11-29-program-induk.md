# Program induk — semua paket sesudah jawaban pemilik 29 Nov 2026

**Dasar:**
- Urutan: `docs/audit/permintaan-pemilik-2026-11-29/00_RINGKASAN_GAP.md` §(d) dan §(e).
- Keputusan: `docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md`. Pemilik 29 Nov: "untuk pertanyaan semuanya setuju",
  ditambah empat butir tambahan (BKK/BKM di rekonsiliasi; jurnal & akun otomatis dari mutasi; rumus makloon per
  artikel & mitra; stok WIP di mitra terlacak).
- Perintah: "buat planya semua lalu … dikerjakan oleh multi sub agent".

## Cara kerja

1. Program dijalankan per **gelombang**. Satu gelombang berisi beberapa **jalur** yang bekerja sejajar di worktree
   terpisah dan menyentuh wilayah berkas yang berbeda.
2. Setiap jalur menulis **rencana rincinya sendiri** lebih dulu (`docs/superpowers/plans/2026-11-29-<gel>-<jalur>.md`,
   format writing-plans, judul `### Task N:`), lalu mengerjakannya tugas demi tugas dengan TDD. Rencana rinci ditulis
   pada saat gelombangnya mulai, terhadap kode `HEAD` saat itu, supaya tidak basi. Dokumen ini adalah rencana tingkat
   paket: isi, sumber, ketergantungan, dan tempat.
3. **Jalur uang** (mengubah jurnal, buku pembantu, angka komisi atau gaji) ditinjau per tugas. Jalur lain hanya ikut
   tinjauan seluruh gelombang (pemilik 27 Nov).
4. Akhir gelombang: gabung ke `claude/nifty-carson-jjx3c8` → uji penuh sekali (`tests_mem`, jest) → gate sekali
   (dinilai per pelanggaran terhadap garis dasar) → tinjauan akhir → satu gelombang perbaikan → push → laporan hasil
   `docs/superpowers/plans/2026-11-29-<gel>-hasil.md`. Tangkapan layar hanya di akhir paket.
5. Tidak ada merge ke `main` tanpa izin pemilik. Perintah VPS diberikan di percakapan.

## Aturan tetap untuk setiap jalur

- Wewenang **hanya dari izin**, tidak pernah dari nama/kategori peran (prinsip pemilik 1; `02_STANDAR.md` §3).
- Nilai aturan bisnis = **pengaturan** dengan bawaan perilaku hari ini (prinsip pemilik 2; `02_STANDAR.md` §2;
  `00_ATURAN_EKSEKUSI.md` §4.1). Kontrol dua orang bawaannya satu orang; aturan jumlah pemegang izin (O0-1) berlaku.
- Setiap paket memuat **peta dampak**: fitur lain yang membaca data yang sama ikut disesuaikan (prinsip pemilik 3).
- Posting mengikuti kontrak `02_STANDAR.md` §1. **Akun yang tidak disebut keputusan** (H4) tidak ditebak: paket
  mendaftarkan kunci pemetaan akun tanpa bawaan, dan fiturnya menolak dengan pesan jelas sampai Finance memetakan.
- Titik henti H1–H8 (`00_ATURAN_EKSEKUSI.md` §6): skrip data nyata hanya disiapkan (mode lapor), tidak dijalankan;
  sakelar tulis PT nyata tidak dinyalakan; `middleware/` dan gate RFID tidak disentuh; `deploy/` tidak diubah.
- Sesudah inti visibilitas nominal (G3) ada, setiap isian uang baru wajib terdaftar di redaktor nominal.

## Gelombang

| Gel | Jalur (paket) | Langkah §(d)/(e) | Uang? | Bergantung |
|---|---|---|---|---|
| **G1** | **A** Uang cepat: 10-CC-01, 09-CC-01, 09-CC-02, FIX-14 (14-KK-03), PY-07a / 11-D-31 (galat komisi menahan slip), butir rendah 09-CC-04/05/06, 10-CC-03, 10-IZ-03 | 1 | Ya | — |
| | **B** Setor pajak TAX-S: dokumen setor PPN/PPh 23/PPh 4(2) (menutup 14-RB-04), kas manual tidak lagi menerima setor pajak sebagai beban | 1 (O5-3) | Ya | — |
| | **C** Visibilitas & meja cepat: 12-CC-01, 07-G1…G4, 12-NM-03, 12-IZ-03, 12-CC-02/03, 12-IZ-08, N2-a | 1 | Tidak | — |
| | **D** Makloon cepat MK-0: N9-01, N10-01, N10-02, N12-02 | 1 | Ya (N9-01) | — |
| | **E** SJ per muatan SJ-1 + SJ-2 (O13: satu SJ = SO × truk, nomor mandiri + "pengiriman ke-n", packing list lampiran, Rekap Pengiriman, manifest resmi) | 8 (dimajukan) | Tidak | — |
| **G2** | **A** Instruksi bayar ↔ pesanan berubah: 10-CC-02, 10-DP-05, 10-DP-06 (M4 = tidak bisa) | 2a | Ya | G1 |
| | **B** Komisi KB-0 + penanggung jawab tagih: 11-D-26/27/05/09/19/15/16/01/31/08, 08-DP-C5, 10-DP-02/03, N1-a; banding mesin lama vs baru di data acuan | 2b | Ya | G1-A |
| | **C** Fondasi izin 3a–3d: Fase 0, izin "putus sendiri" + paket "longgar" (M7), antrean meja disaring server (12-IZ-01/02), alat uji peran SW-01…06/08 | 3a–3d | Tidak | G1-C |
| | **D** Fondasi pengaturan 4a–4c: batch nilai tertanam (05 c7-1, termasuk 0,95 makloon), satu sumber bawaan (HR 14-PY-08), konvensi kunci + potret keputusan | 4a–4c | Tidak | — |
| | **E** Rantai artikel MK-3 (kain dasar = "A", SPK ikut rute, izin menyimpang, produk tanpa tahap ditolak) | 8b | Tidak | G1-D |
| | **F** Stok WIP di mitra (bagian MK-4 dimajukan, tambahan pemilik 4): posisi per mitra × SPK × tahap, umur, ETA, nilai, rantai lintas SPK, tenggat & peringatan, catatan progres | sejajar 13/14 (dimajukan) | Tidak | G1-D |
| **G3** | **A** Meja dirakit dari izin 3e (06-D1) | 3e | Tidak | G2-C |
| | **B** Tanggal berlaku umum 4d (PPN, BPJS, denda) + lingkup lokasi 4e | 4d–4e | Ya (PPN) | G2-D |
| | **C** Inti visibilitas nominal 5 (izin + katalog + redaktor server + "Rp ••••" + harga jual SO untuk Admin Sales; M36) | 5 | Tidak | G2-C |
| | **D** N3-a inventaris jenis dokumen + uji penjaga registri; jenis cetak baru terdaftar sejak lahir | 8 | Tidak | G1-E |
| | **E** RB-1 "Catat dari mutasi" (jenis → akun dari pemetaan → jurnal otomatis → baris tercocokkan; tambahan pemilik 2) + AT-1 metode penyusutan lengkap & penyusutan otomatis per PT | 8 | Ya | G2-D |
| **G4** | **A** Kartu Bagian 1 (rencana `2026-11-29-kartu-pihak-bagian-1.md`, dilepas dari tahan) | 6 | Tidak | G3-C |
| | **B** Paket kecil: D2, D3, D6, B5, B12 | 8 | Ya (D2) | G2-C |
| | **C** Vendor biaya VB-1 + VB-2 | 9 | Ya | G3-B |
| | **D** MK-4 pemantauan makloon + **stok WIP di mitra** (tambahan pemilik 4): posisi per mitra/SPK/tahap, umur, nilai, tenggat & peringatan, catatan progres, tampilan rantai | sejajar 13/14 (dimajukan) | Tidak | G2-E, G3-A |
| | **E** N2-b layar "Penjualan Saya" + N5-1 tugas manual & berulang | 6, 3e | Tidak | G3-A |
| **G5** | **A** Kartu Bagian 2 | 7 | Tidak | G4-A |
| | **B** Uang muka satu paket (E7 + VB-4 + F8) + uang muka mitra makloon | 10 | Ya | G4-C |
| | **C** KK-1 pengeluaran kas kecil + reimbursement → **BK-1 BKK/BKM** (Transaksi Kas **dan rekonsiliasi**, tambahan pemilik 1; per transaksi atau gabungan) | 10 | Ya | G3-E |
| | **D** MK-5 rumus hasil/susut bisa diatur per tahap, **per artikel, per mitra** (tambahan pemilik 3), bertanggal; perkiraan hasil jadi dari stok + di mitra + PO | 15 (dimajukan; mesin aturannya dulu) | Tidak | G2-E, G4-D |
| **G6** | **A** VB-3 templat berulang + tutup buku + MK-1 rekonsiliasi WIP & akun kontrol | 11 | Ya | G5-B |
| | **B** MK-2 selisih faktur jasa (O9-2 b + toleransi), susut abnormal ke beban (O9-5), kiriman sebagian jadi stok (O9-4) | 11b | Ya | G6-A |
| | **C** RB-2 + AT-2 (aset dari tagihan pemasok, lokasi aset) | 10–11 | Ya | G4-C |
| | **D** Kartu Bagian 4 (E8) — `--apply` jurnal lama tetap H3 | 12 | Ya | G5-B |
| **G7** | **A** Komisi KB-1 + KB-2 + N1-b | 13 | Ya | G2-B, G3-B |
| | **B** Showroom (rancangan c4) | 14 | Ya | G3-A, G3-B, G3-C, G5-A, G4-B, G5-C |
| **G8** | **A** PY-6a slip berkomponen komisi → PY-6b aturan gaji bersyarat, THR, kasbon | 13+ | Ya | G7-A |
| | **B** SJ-4 terima/tolak per roll + nota kredit; SJ-5 faktur memuat daftar SJ | 13+ | Ya | G7-A, G1-E |
| | **C** Komisi KB-3…KB-5 (KB-3 menunggu daftar tarif toko G17) | 15 | Ya | G7-A |
| | **D** N5-2 pemicu tugas terbatas | 14+ | Tidak | G4-E |
| **G9** | **A** Visibilitas nominal lanjutan + N4 laporan margin bertelusur | 16 | Tidak | G3-C |
| | **B** Izin sisa (Fase 1–4) + N3-c pensiun `document_templates` | 17 | Tidak | G3-A |

**Ditahan (titik henti):**
- SJ-3 cek muat RFID per truk (H7).
- AT-3 buku fiskal bersama TX-T3 (paket pajak yang ditahan H8).
- Semua `--apply` data nyata (H3).
- Sakelar tulis PT nyata (H5).
- Isian yang menunggu pemilik: O4-1, O5-4, O7-7, O8-1, O8-3, O10-3, O12-3, G17, angka D1 per PT.

## Pembagian wilayah berkas G1 (supaya jalur sejajar tidak bertabrakan)

| Jalur | Wilayah utama | Hindari |
|---|---|---|
| A | `backend/services/` kas/bayar/titipan/refund/gaji (`cash_*`, `payment_*`, `customer_deposit*`, `supplier_advance*`, `hr_payroll_service.py`), layar Kas Manual | `pdf_resolvers.py`, `desk_*`, makloon, `shipment_*` |
| B | modul pajak baru `tax_remittance*` (layanan, router, layar di menu Pajak yang ada), registri posting | berkas jalur A kecuali satu titik pagar di kas manual (koordinasi: B menambah, A tidak mengubah baris itu) |
| C | `desk_*`, `routers/desks*`, `features/desks`, `pdf` (cek izin cetak/WA), `stock_figures` (nilai stok), dasbor | `shipment_*`, makloon |
| D | `makloon_*`, `product_route_service.py`, `stock_figures.py` (hanya `partially_received`), `vendor_bills.py` (pagar batal) | berkas lain |
| E | `shipment_service.py`, `trip_service.py`, `pdf_resolvers.py` (resolver SJ/packing baru), `features/logistics`, registri dokumen | `desk_*` |

`stock_figures.py` disentuh C (nilai stok) dan D (`partially_received`) di fungsi berbeda; `pdf_resolvers.py`
disentuh C (cek izin) dan E (resolver baru). Penggabungan memakai union; konflik diselesaikan lead.
