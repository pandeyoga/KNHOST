# Tugas gelombang B (menggabungkan per pekerjaan)

Sembilan belas paket gelombang A menulis pekerjaan, pintu, angka, isian, dan temuan sendiri-sendiri. Tugasmu menjadikannya **satu** daftar per pekerjaan, tanpa menghilangkan
rincian. Kamu satu-satunya penormal nama, jadi konsisten. Kerjakan yang bisa dikerjakan skrip dengan skrip (`$KERJA/bukti/B/`), dan pakai penilaianmu untuk arti.

1. **Nama.** Satukan nama pekerjaan yang artinya sama (`pesanan.lepas` di P02, P04, dan P12; `saldo_kredit` dan `saldo_titipan`; dan seterusnya) dan pisahkan nama sama yang
   artinya berbeda. Keluaran `$AUDIT/hasil/B/nama.json`: `{"nama_lama@P12": "nama_baku", …}` untuk setiap pasangan nama@paket, juga yang tidak berubah.
2. **Pekerjaan.** `$AUDIT/hasil/B/pekerjaan.jsonl`, satu baris per nama baku: `id`, `nama`, `bidang` (salah satu: penjualan, pelanggan, barang_harga, pesanan_khusus_rnd, desain_pemasaran,
   pembelian, penerimaan, stok, pengiriman, mutu_makloon, retur, piutang, hutang, kas_bank, akuntansi_antar_pt, sdm, perangkat, pengaturan_akses, meja_laporan), `paket` (asal), `pintu` (gabungan tanpa
   kembar; pintu yang sama disebut beda paket = satu), `jumlah_pintu`, `nilai` (yang terburuk di antara paket: merusak > tanya_pemilik > laten > disengaja > wajar > satu_pintu; tetapi baca
   isinya: bila satu paket hanya melihat sebagian pintu, nilai dari yang melihat lebih lengkap), `pintu_usulan`, `alasan`, `beda` (gabungan), `jalur_gagal` (isi yang paling pasti menang atas "belum tahu").
3. **Temuan.** `$AUDIT/hasil/B/temuan.jsonl`: setiap temuan semua paket (gelombang A, ditambah `hasil/C/*.temuan.jsonl` dan `hasil/D/*.temuan.jsonl` yang sudah ada) muncul tepat sekali, baik sebagai induk
   maupun sebagai anggota. Baris induk: `no` (`PG-001` dan seterusnya, urut bidang lalu berat), `pekerjaan` (nama baku), `jenis`, `berat`, `judul`, `pintu`, `seharusnya`, `terjadi`, `akibat`, `bukti`
   (gabungan), `yakin`, `asal` (daftar `P07:kunci…`, termasuk dirinya). Gabungkan hanya bila **sebabnya** sama dan satu perbaikan akan menutup semuanya; bila ragu, pisah dan isi `mirip:["PG-0xx"]`.
4. **Angka.** `$AUDIT/hasil/B/angka.jsonl`: kelompokkan angka yang namanya atau maksudnya sama lintas paket: `nama`, `anggota` (id), `rumus_berbeda` (daftar beda yang nyata), `sumber_usulan`, `temuan` (no PG bila ada).
   Kelompok yang rumusnya berbeda tetapi belum punya temuan → buat temuan baru `asal:["B:angka"]` sesudah kamu buka kodenya sendiri.
5. **Penyebab.** `$AUDIT/hasil/B/pola.md`: kelompokkan temuan berdasarkan sebab yang sama (paling banyak 12 pola), tiap pola: satu kalimat sebab, jumlah temuan dan nomornya, contoh terkuat, dan perbaikan di sumbernya.
   Tulis dengan bahasa sehari-hari untuk pemilik usaha.

Periksa dengan skripmu sendiri: jumlah asal di temuan = jumlah temuan semua paket; setiap nama@paket terpetakan; tidak ada nomor dobel. Jangan mengubah keluaran gelombang lain, kode aplikasi, atau git.
Kembalikan ringkasan paling banyak 25 baris: jumlah pekerjaan baku, yang pintunya ganda, jumlah temuan sesudah digabung per berat, sepuluh pekerjaan dengan pintu terbanyak, pola terbesar, dan hal yang kamu ragukan.
