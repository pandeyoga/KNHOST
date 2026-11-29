# Penelusuran permintaan pemilik — 29 Nov 2026

Riset saja (kode tidak diubah), terhadap cabang `claude/nifty-carson-jjx3c8` di `9430461`. Setiap klaim memakai path:baris.

| Berkas | Permintaan pemilik |
|---|---|
| `00_RINGKASAN_GAP.md` | **Mulai di sini** — ringkasan gabungan semua analisis: cacat berjalan, gap rencana, urutan paket |
| `01_kartu_piutang_hutang.md` | Kartu piutang/hutang: barang langsung tampil di daftar SO & SJ pada pop-up awal; riwayat transaksi lama ikut; pop-up boleh besar |
| `02_showroom_kas_lokasi.md` | Kas kecil & beli tunai per lokasi outlet/showroom (Soreang = gudang + showroom; satu di Jakarta) |
| `03_komisi_final.md` | Aturan komisi final (tabel margin sales dalam, komisi dasar & tambahan omzet, insentif/denda bulanan, trip tahunan, tarif khusus per toko) dipetakan ke sistem komisi KA yang ada |
| `04_vendor_non_produk.md` | Vendor non-produk (ATK, dll.) dikelola Finance, tanpa persediaan, hutang jelas & terpisah dari pabrik/vendor produk |
| `05_nilai_aturan_tertanam.md` | Prinsip pemilik 29 Nov: nilai aturan bisnis tidak boleh tertanam di kode — audit sisa angka tertanam & dukungan tanggal berlaku |
| `06_asumsi_nama_peran.md` | Prinsip pemilik 29 Nov: akses & izin sepenuhnya lewat peran kustom — audit kode yang masih bergantung nama/kategori peran + rencana 4 fase |
| `07_visibilitas_nominal.md` | Permintaan pemilik 29 Nov: nominal (harga, dsb.) disembunyikan per izin peran kustom (dibintangi, kolom tetap) — peta isian, jalur bocor, model izin, urutan |
| `08_gap_rencana_vs_prinsip.md` | Analisis gap: rancangan/rencana (kartu pihak, Bagian 1, vendor biaya, audit 01–06) vs prinsip & jawaban pemilik — izin, nilai, dampak, konflik, urutan, yang hilang |
| `09_gap_kas_bank_hutang.md` | Analisis gap domain kas, bank & hutang (terimplementasi + rencana) vs prinsip & kebutuhan 29 Nov |
| `10_gap_penjualan_piutang.md` | Analisis gap domain penjualan & piutang (terimplementasi + rencana) vs prinsip & kebutuhan 29 Nov |
| `11_peta_dampak_komisi.md` | Peta dampak aturan komisi baru lintas fitur (co-sales, atribusi, pembayaran, retur/tukar, pembekuan, gaji, harga & tanggal berlaku) — 47 butir |
| `12_gap_meja_izin_visibilitas.md` | Analisis gap meja, menu, alat izin, pratinjau, sapuan peran & titik visibilitas nominal (42 temuan) |
| `13_sales_bi_dokumen_todo.md` | N1–N5: capaian & estimasi komisi, tampilan milik sales, cakupan editor dokumen, margin BI, to-do per pengguna |
| `14_keuangan_rekon_aset_kas_gaji.md` | N6–N8, N13–N15: jurnal di tempat dari rekonsiliasi, penyusutan aset, pengeluaran kas kecil & reimbursement, Bukti Kas Keluar/Masuk, penggajian berbasis aturan |
| `15_wip_makloon_rantai.md` | N9–N12: nilai WIP makloon (tempo vs tunai), pemantauan WIP & makloon berantai, rantai benang→greige→PFD/PFP→jadi, estimasi hasil jadi dari stok |
| `16_dokumen_pengiriman_sj_packing.md` | N16: logika SJ, packing list & muatan per pengiriman — model sekarang, usulan logika, paket SJ-1…SJ-5 |

Gambar sumber aturan komisi dari pemilik (29 Nov): tabel "PENENTUAN HARGA KOMISI SALES DALAM", tabel omzet/insentif/denda/trip,
dan lembar Excel "TOKO YG KOMISI BEDA" — ditranskripsikan di `03_komisi_final.md`.
