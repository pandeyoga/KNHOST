# Laporan agen A — uji jalan Flow Krusial Sales S1 & S2

Tanggal 17 Des 2026 · aplikasi `main` db0c7fd7 (build produksi :3000, API :8001) · PT Sukacita (`ent_ksc`) · Sales = `sales@` (Ayu Marketing).
Lingkup dipersempit koordinator: **hanya S1 dan S2**; S3 & S6 dipindah ke agen C (file `S3_*`, `S6_*`, `lib_c.js`, `siapkan_c.js` tidak disentuh).

## Hasil per alur

| Alur | Skrip | Langkah lulus | Layar kunci di skenario | Catatan |
|---|---|---|---|---|
| S1 — Toko dulu, baru pesan | `uji/S1_toko.js` | **12/12** (0 persiapan + 10 layar + 1 rapikan) · 0 galat 5xx | 8 (`langkah` 1,3,4,5,6,8,9,10) | Keputusan permintaan pegang tidak bisa dilakukan Manajer/Admin Sales di layar (temuan A-1/A-2) → skenario memakai jalan Manajer **Kartu pelanggan › Pindah Sales** |
| S2 — POS & gerbang kredit | `uji/S2_pos_kredit.js` | **8/8** (0 persiapan + 7 layar) · 0 galat 5xx | 7 (`langkah` 1–7) | Lewat plafon → izin kredit Manajer → SO `KSC/SO-00011` Dipesan |

Semua PNG layar kunci sudah dibuka dan diperiksa (bukan layar kosong/spinner/galat; teks `hasil` di skenario dikutip dari layar/`hasil.json`).
Daftar Pesanan sales@ juga memuat pesanan "Latihan C" — tangkapan S2 langkah 7 disaring ke nomor SO sendiri.

## Berkas

- `uji/lib_a.js` — pembantu agen A (sorot/potret, menu, tunggu teks/toast, jendela peran kedua, POS: mulai jualan / pilih roll / checkout; juga `buatSoApi`/`kirimSoApi` untuk persiapan SO terkirim — tidak dipakai lagi oleh S1/S2, boleh dibaca agen C).
- `uji/siapkan_a.js` — persiapan lewat API resmi, aman diulang; ringkasan ke `uji/hasil/siapkan_a.json`; menulis `uji/bahan/foto_toko_michi.jpg` (foto contoh untuk [Kirim foto toko]).
- `uji/S1_toko.js`, `uji/S2_pos_kredit.js` → `uji/hasil/S1/`, `uji/hasil/S2/` (`hasil.json` + PNG).
- `src/skenario/S1.json`, `src/skenario/S2.json` — sesuai `src/FORMAT_SKENARIO.md`.
- `uji/temuan_a.md` — 8 temuan (2 tinggi, 1 sedang, 3 rendah, 2 info).

Urutan jalan: `node docs/pelatihan/2026-12-17_sales/uji/siapkan_a.js` → `…/S1_toko.js` → `…/S2_pos_kredit.js` (keduanya bisa diulang; langkah 0 masing-masing merapikan sisa jalan sebelumnya).

## Data latihan yang dibuat (semua berawalan `Latihan A · `, PT Sukacita, pemegang sales@)

| Kode | Toko | PIC | Dipakai | Keadaan akhir |
|---|---|---|---|---|
| CUST-0011 | Toko Kain Sinar | Bu Ratna Dewi | S2 | plafon **khusus Rp 5.000.000** (Finance mengajukan, Manajer menyetujui — sifat toko, bukan pengaturan global) |
| CUST-0014 | Toko Lepas Cempaka | Pak Hasan Basri | S1 | dibuat lalu dilepas; sesudah S1 dipegang Ayu (langkah 0 S1 melepasnya lagi saat diulang) |
| CUST-0019 | Toko Michi | Christine | S1 (dibuat di layar) | aktif, Terverifikasi |
| CUST-0015…0018 | "Arsip … Toko Michi" | Christine | jalan S1 sebelumnya | diarsipkan (nama arsip + Nonaktif) |
| CUST-0012, CUST-0013 | Butik Melati, Toko Tagih Makmur | Pak Joko Susilo, Ibu Sari Wulandari | (semula S3/S6) | tidak dipakai — lingkup pindah ke agen C |

Pesanan: `KSC/SO-00005`, `KSC/SO-00008` (jalan uji sebelumnya) **dibatalkan** oleh langkah 0 S2; `KSC/SO-00011` (2 roll DENIM TENCEL TAUPE A, Rp 6.694.410, memakai izin kredit) dibiarkan **Dipesan** — roll tercadang sampai dibatalkan/kedaluwarsa. Izin kredit disetujui untuk CUST-0011 (sisa 0). Permintaan pegang uji dibatalkan (tidak ada yang terbuka).

## Pengaturan yang diubah

**Tidak ada.** Pengaturan global dan izin peran tidak disentuh. Satu-satunya sifat toko yang diatur: plafon khusus CUST-0011 lewat alur pengajuan kredit resmi.

## Temuan utama (rinci di `uji/temuan_a.md`)

1. **A-1 (tinggi)** — Permintaan pegang toko lepas hanya bisa diputus di Meja Admin Sales; Admin Sales bawaan tanpa izin `sales_force.assign`, Manajer/Finance punya izin tetapi tanpa layar ([Buka layarnya] mati di Pusat Persetujuan). Di akun demo hanya Admin yang bisa memutus di layar.
2. **A-2 (tinggi)** — [Tetapkan sales] di "Pelanggan tanpa sales aktif" buntu bagi Admin Sales (kartu toko tanpa [Pindah Sales]; API 403).
3. **A-3 (sedang)** — Pindah Sales tidak menutup permintaan pegang terbuka (basi di Pusat Persetujuan).
4. A-4…A-6 (rendah) — pesan foto toko tanpa nama toko; kotak kredit "Kredit Aman" + baris merah "melewati plafon" sesudah izin; 403 `config/effective` di konsol untuk sales/salesadmin.
5. A-7/A-8 (info) — nama akun demo dan label status di layar berbeda dari riset; toko demo CUST-0001…0003 lepas.
