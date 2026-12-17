# Flow Krusial Sales — bahan pelatihan (17 Des 2026)

Deck `Presentasi_Flow_Krusial_Sales.pptx` (90 slide) menuntun Sales dan Admin Sales melalui
tujuh alur penjualan. Setiap langkah di deck sudah dijalankan di layar aplikasi `main` `db0c7fd7`
(15 Des 2026) dengan data acuan demo, dan **71 dari 71 langkah lulus**. Polanya sama dengan deck
keuangan `../2026-11-18_keuangan/Presentasi_Flow_Krusial_Keuangan.pptx`.

| Kode | Alur | Layar kunci | Langkah uji |
|---|---|---|---|
| S1 | Toko dulu, baru pesan | 10 | 12/12 |
| S2 | Buat pesanan di POS & gerbang kredit | 7 | 8/8 |
| S3 | Harga khusus untuk satu pesanan | 9 | 11/11 |
| S4 | Bayar dulu (CBD / DP): instruksi bayar → Lapor bayar → Finance terima | 6 | 9/9 |
| S5 | Periksa & lepas ke gudang → kirim per muatan → diterima | 6 | 11/11 |
| S6 | Menagih: pengingat, janji bayar, uang masuk, capaian | 9 | 10/10 |
| S7 | Kalau berubah pikiran: batal, tutup sisa, retur | 6 | 10/10 |

## Isi folder

| Path | Isi |
|---|---|
| `src/krusial.json` | Isi umum deck: tabel izin, rutinitas harian, perubahan Desember, navigasi. |
| `src/skenario/S*.json` | Satu berkas per alur (format: `src/FORMAT_SKENARIO.md`). |
| `src/ppt/` | Pembangun deck: `siapkan_data.py` → `render_alur.js` → `buat_ppt_krusial.js`. |
| `uji/S*.js` | Skrip uji jalan Playwright per alur; `uji/siapkan_*.js` menyiapkan datanya. |
| `uji/hasil/S*/hasil.json` | Hasil uji per langkah (tangkapan PNG tidak di-commit). |
| `gambar/S*/` | Salinan JPEG tangkapan layar yang dipakai deck. |
| `uji/temuan_{a,b,c}.md` | Temuan selama uji jalan (ringkasan di bawah). |
| `uji/laporan_{a,b,c}.md` | Laporan kerja tiap agen uji. |

## Membangun ulang deck

Butuh aplikasi berjalan (backend :8001, frontend :3000) dengan data acuan (`bash scripts/dev_restore_demo.sh`).

```bash
node uji/siapkan_a.js && node uji/S1_toko.js     # ulangi untuk alur lain sesuai kebutuhan
python3 src/ppt/siapkan_data.py                 # data.json, gambar/, alur/*.html
node src/ppt/render_alur.js                     # diagram alur → PNG
node src/ppt/buat_ppt_krusial.js                # Presentasi_Flow_Krusial_Sales.pptx
```

`buat_ppt_krusial.js` memakai `pptxgenjs@3.12.0`. Bila tersedia, `PPTX_SKILL` dipakai untuk
menerapkan tema.

## Temuan yang perlu keputusan pemilik

Daftar lengkap ada di **`docs/audit/uji-jalan-sales-2026-12-17/README.md`**: 34 butir bernomor IZ/TX/UI/RT/CF/DT/DK/LG,
letak kode, bukti, dan pertanyaan untuk pemilik P1–P7. Rincian per agen uji ada di `uji/temuan_*.md`.

| Kode | Bobot | Ringkas |
|---|---|---|
| C-1 | Sedang–tinggi | Sales melihat kwitansi (Riwayat Pembayaran AR) toko milik sales lain; `GET /ar-receipts` hanya dibatasi per PT, belum per sales. |
| A-1 | Tinggi | "Permintaan pegang toko lepas" tidak bisa diputus di layar oleh peran bawaan selain Admin. Admin Sales tidak punya izin `sales_force.assign`; di Pusat Persetujuan Manajer, [Buka layarnya] abu-abu. Jalan sementara di deck: [Pindah Sales] di kartu toko oleh Manajer. |
| A-2 | Tinggi | [Tetapkan sales] di Meja Admin Sales buntu (403) untuk Admin Sales bawaan. |
| A-3 | Sedang | Pindah Sales tidak menutup permintaan pegang yang masih terbuka. |
| B-2 | Sedang | Teks checkout CBD ("gudang boleh menyiapkan barang") bertentangan dengan perilaku sebenarnya: pesanan ditahan sebelum gudang sampai Finance menerima pembayaran. |
| B-11 | Sedang | Jalur QC retur lama (`inspect/start` + `inspect/complete`) tidak menulis hasil per roll, sehingga retur macet. Sisa uji **SRET-00001** macet "Diinspeksi" di DB lokal sesi uji (bukan VPS). |
| B-1 | Data | Rekening "BCA Operasional KSC" belum berisi Atas nama dan belum ditandai Tampil di dokumen pelanggan, sehingga instruksi bayar kosong. Finance perlu mengisinya sebelum kelas. |
| A-8 | Data | Toko demo CUST-0001…0003 berstatus "Lepas", sehingga seed `penjualan_sukacita` gagal `TOKO_LEPAS`. |
| C-2…C-9, A-4…A-7, B-3…B-10 | Rendah / info | Teks dan tata letak: label "DIBATALKAN — BARIS DIHAPUS", setengah rupiah, "Reminded" mentah, format persen, lencana tahap, toast bertumpuk, dan lain-lain. |

Tidak ada pengaturan global yang diubah selama uji. Rekening BCA Operasional KSC sempat ditandai
sementara untuk peragaan S4, lalu dikembalikan; pengembaliannya sudah dicek di DB.
