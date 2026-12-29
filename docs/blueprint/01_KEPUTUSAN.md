# Keputusan yang dipakai blueprint

Daftar pertanyaan asalnya ada di `docs/finance/rencana-2026-11-13/10_KEPUTUSAN_PEMILIK.md` (K-01 … K-46). Dokumen ini
mencatat **jawaban yang dipakai agen pelaksana**. Unit merujuk nomor di sini.

## Jawaban pemilik, 13 Nov 2026

> "Secara garis besar saya setuju, namun untuk beberapa hal seperti aturan buka butuh dua orang itu bisa dikonfigurasi
> dengan default 1 orang karena belum tentu finance ada dua orang."

Cara jawaban itu diterjemahkan (tafsir perancang, ditandai supaya pemilik bisa mengoreksi):

1. Setiap usulan di kolom "Usulan" daftar K-01 … K-46 **dipakai**.
2. Setiap aturan "harus dua orang" atau "pembuat ≠ penyetuju" menjadi **pengaturan per PT** (`02_STANDAR.md` §2.3):
   - **Buka periode** (disebut pemilik) dan semua aturan dua-orang yang **baru diusulkan** rencana (K-04, K-11, K-17,
     K-25, K-28, K-41, K-44): bawaan **satu orang**.
   - Aturan dua-orang yang **sudah berjalan hari ini** di tempat lain (persetujuan PO, tagihan pemasok, kontrabon,
     voucher biaya masuk, dan lain-lain — 12 titik ditulis mati + 2 sakelar; daftar di
     `docs/audit/konfigurasi-peran-2026-11-13/lampiran/C_konfigurasi_perusahaan.md` Lampiran C): dijadikan **bisa
     diatur**, dengan nilai awal **sama seperti hari ini**, supaya tidak ada kontrol yang melonggar diam-diam saat
     pemasangan. Layar pengaturnya menyediakan satu tombol "Tim kecil — semua cukup satu orang" untuk mengubah
     semuanya sekaligus.
   Bila pemilik menghendaki **semua** langsung berbawaan satu orang, cukup ubah nilai awal di unit KF-T6; tidak ada
   pekerjaan lain yang berubah.
3. Setiap aturan baru yang membatasi pengguna dibuat sebagai pengaturan, supaya persetujuan "garis besar" tidak
   mengunci sesuatu yang ternyata tidak cocok di lapangan. Nilai bawaan mengikuti kolom "Bawaan" di bawah.
4. Pertanyaan yang jawabannya **fakta perusahaan** (rekening, komponen gaji, PT mana yang PKP) tidak menahan
   pembangunan: sistemnya dibangun, datanya diisi pemilik lewat layar (§C).

## A. Fondasi

| No | Dipakai | Bawaan saat dipasang | Diubah lewat |
|---|---|---|---|
| K-01 | Tetap MongoDB → replica set satu anggota → perkeras buku besar | — | Titik henti H2 sebelum dijalankan |
| K-02 | Akun kontrol (piutang, hutang, persediaan, antar-PT) menolak jurnal manual | Menolak | `gl.jurnal_manual_akun_kontrol` (tolak · izinkan) |
| K-03 | Periode tertutup mengunci dokumen, pembayaran, mutasi stok bertanggal di periode itu | Mengunci | `periode.kunci_dokumen` |
| K-04 | Buka periode, buka kembali tutup buku, jurnal manual: **bisa diatur, bawaan satu orang** | 1 orang | `kontrol.buka_periode.min_orang`, `kontrol.jurnal_manual.min_orang` |
| K-05 | Landed cost untuk barang yang sudah terjual → HPP periode berjalan | HPP | `inventory.landed_cost_porsi_terjual` (hpp · varians) |
| K-06 | True-up persediaan hanya untuk saldo awal | Hanya saldo awal | `inventory.trueup_hanya_saldo_awal` |
| K-07 | Antar-PT, roll lebih panjang dari pesanan: dokumen menyesuaikan panjang aktual | Menyesuaikan | `antar_entitas.selisih_panjang` (sesuaikan · tolak) |
| K-08 | Status PKP per PT = master badan usaha (sudah ada). Ekspor Coretax dan PPh 23: **di luar blueprint** sampai diminta | — | Unit TX-T3 `tahan` |
| K-09 | Finance: Rekonsiliasi Bank ya; Buku Besar lihat saja; Hutang mengikuti K-17 | Lihat tabel izin di unit MN-T1 | Peran & Hak Akses |
| K-10 | Konsolidasi memakai persen kepemilikan per PT | 100 % | Master badan usaha |
| K-11 | Satu batas nominal untuk semua pengurang piutang tanpa kas; pembuat ≠ penyetuju **bisa diatur** | Batas = nilai hapus-sisa yang berlaku hari ini; 1 orang | `kontrol.pengurang_piutang.batas_nominal`, `.min_orang` |
| K-12 | Anggaran memperingatkan; mencakup PO, faktur non-PO, kas, LPJ | Memperingatkan | `budget.mode` (peringatan · blokir) |
| K-13 | Jurnal periodik (penyusutan, gaji, insentif, LPJ) bertanggal akhir periodenya | Akhir periode | `gl.tanggal_jurnal_periodik` (akhir_periode · hari_posting) |
| K-14 | Kenaikan harga ditagih sebagai baris tagihan baru; ganti termin ke yang lebih longgar butuh izin setara pelepasan | Seperti usulan | Izin `order.release_unpaid` |
| K-15 | Mode "Semua PT": penjumlahan berlabel "belum dieliminasi"; beralih ke konsolidasi setelah PK-31 | Berlabel | — |
| K-16 | Jatuh tempo: per surat jalan; per baris rencana untuk cicilan; DP sebelum kirim | Seperti usulan | — |
| K-17 | Membayar hutang dan mencairkan uang muka = pemegang izin bayar (bawaan: Finance dan Manajer); orang kedua bisa diatur | 1 orang | `kontrol.bayar_hutang.min_orang`, `kontrol.cairkan_uang_muka.min_orang` |
| K-18 | Peran tanpa izin keuangan tidak melihat nominal di Jejak Dokumen | Disembunyikan | Izin modul sumber |

## B. Modul

| No | Dipakai | Bawaan saat dipasang | Diubah lewat |
|---|---|---|---|
| K-19 | Omzet insentif = barang terkirim, tanpa PPN, dikurangi retur | Terkirim | `insentif.dasar_omzet` (pesanan · terkirim · lunas) per PT |
| K-20 | Pencairan = uang yang benar-benar masuk dan sudah dialokasikan; giro saat cair | Seperti usulan | `insentif.isi_pencairan` |
| K-21 | Pemilik angka = sales pada pesanan (dengan pembagian tim) | Sales pada pesanan | `insentif.pemilik_angka` |
| K-22 | Komisi otomatis dimatikan per PT saat PT itu memakai lembar insentif; beban diakui saat lembar disahkan | Komisi otomatis **tetap hidup** sampai PT dialihkan (H5) | `hr.payroll_commission_mode` |
| K-23 | Harga acuan = harga daftar PT pada tanggal pesanan | Seperti usulan | `insentif.harga_acuan` |
| K-24 | Triwulan mengikuti tahun buku; target triwulan dan tahun angka tersendiri | Seperti usulan | — |
| K-25 | Penyiap dan pemutus lembar insentif: **bisa diatur** | 1 orang | `kontrol.lembar_insentif.min_orang` |
| K-26 | Sales multi-PT: lembar per PT; dibayar gaji PT induk; selisih lewat dokumen antar-PT | Lembar per PT; penagihan antar-PT dibangun di KM-T4 | — |
| K-27 | Hari telat yang menahan pesanan diatur per PT, bisa ditimpa per pelanggan; pesanan tunai pelanggan tertahan boleh, barang ditahan sampai lunas | 14 hari (nilai hari ini) | `ar.overdue_block_days`, profil kredit |
| K-28 | Plafon dan status blokir hanya berubah lewat pemegang izin kredit; orang kedua bisa diatur | 1 orang; Sales tidak memegang izinnya | `kontrol.ubah_profil_kredit.min_orang` |
| K-29 | Plafon per PT; kelompok kredit lintas PT opsional | Per PT | Profil kredit |
| K-30 | Denda: mode per PT; dasar = sisa baris tagihan yang telat | Usulan (nota draf) — sama dengan hari ini | `payment.penalty_mode` |
| K-31 | Eksposur memuat pesanan belum dikirim dan giro belum cair; titipan mengurangi | Seperti usulan | `ar.eksposur_*` |
| K-32 | Saat faktur pajak terbit **dijadikan pengaturan**; isinya perlu konfirmasi konsultan pajak | Per pesanan, manual (perilaku hari ini) | `tax.pemicu_faktur` (pesanan · surat_jalan · uang_muka) |
| K-33 | Data pajak pelanggan (NPWP/NIK, alamat pajak, kode transaksi) dan barang disediakan sebagai isian; pesanan non-PPN butuh izin khusus | Isian opsional sampai diisi | Master pelanggan/barang |
| K-34 | Rekening penerimaan per PT = data master (§C) | — | Master rekening |
| K-35 | Tahap 1 tanpa penyedia pembayaran; VA/QRIS di luar blueprint | — | Unit PM-T5 `tahan` |
| K-36 | Sales tetap boleh mencatat kwitansi dari HP seperti hari ini (izin itu diberikan saat server dinyalakan — temuan PR-14); alur titipan dan setoran tunai dibangun di PM-T4 supaya tunai di tangan sales tidak tercatat sebagai kas | Seperti hari ini | Peran & Hak Akses; `pembayaran.sales_terima_tunai` setelah PM-T4 |
| K-37 | Komponen gaji per PT = data (§C); THR proses terpisah; insentif ikut proses bulanan periode bayarnya | — | Layar Komponen & Masukan |
| K-38 | Prorata dan potongan = pengaturan per PT | **Mati** (perilaku hari ini: gaji penuh) | `hr.prorata_*`, `hr.potongan_*` |
| K-39 | Lembur wajib pengajuan | Wajib pengajuan | `hr.overtime.sumber` (pengajuan · absensi) |
| K-40 | Kasbon dipotong gaji lewat antrean masukan | — | — |
| K-41 | Menyiapkan, mengesahkan, membayar gaji = tiga izin terpisah; orang kedua bisa diatur | 1 orang | `kontrol.proses_gaji.min_orang` |
| K-42 | Tabel tarif PPh 21 **tidak diisi agen** | — | Titik henti H4 (PK-46 `tahan`) |
| K-43 | Lapisan penyedia yang bisa berganti; nama pihak disamarkan | Disamarkan | `ai.samarkan_nama` per PT |
| K-44 | Tindakan lewat asisten mengikuti tahap di rancangan; orang kedua untuk uang keluar dan jurnal **bisa diatur** | 1 orang (yang menyetujui kartu) | `kontrol.asisten_uang_keluar.min_orang`, `.batas_nominal` |
| K-45 | Asisten keuangan mati per akun sampai dinyalakan pemilik | Mati | Akun & Akses |
| K-46 | Susunan menu baru dipakai | — | — |

## C. Data yang diisi pemilik (tidak menahan pembangunan)

| Data | Di layar mana (setelah unitnya selesai) | Dipakai oleh |
|---|---|---|
| Rekening penerimaan tiap PT, atas nama, peruntukan, bawaan per cara bayar | Keuangan › Kas & Bank › Rekening & Saldo | PM-T1, PM-T2 |
| Cara bayar yang sah per PT | Pengaturan › Keuangan | PM-T1 |
| Termin yang diizinkan dan plafon per pelanggan | Kartu pelanggan › Kredit | CR-T1 |
| Target omzet dan pencairan per sales | Kinerja & Insentif › Target & Aturan | KM-T1 |
| Komponen gaji per PT; aturan prorata dan potongan | Penggajian › Komponen & Masukan; Pengaturan › SDM | PY-T1, PY-T3 |
| Persen kepemilikan tiap PT | Pengaturan › Perusahaan | PK-31 |
| Data pajak pelanggan | Kartu pelanggan | TX-T1 |
| Tabel tarif PPh 21 terverifikasi | Diserahkan ke pelaksana sebagai berkas | PK-46 |

## D. Keputusan tambahan dari audit konfigurasi dan peran (K-47 …)

Tidak ada yang menahan; semuanya mengikuti permintaan pemilik agar pengaturan dan peran kustom "benar-benar bekerja".

| No | Hal | Dipakai | Mengapa aman |
|---|---|---|---|
| K-47 | Wewenang ditentukan izin, bukan nama peran acuan | Ya (`02_STANDAR.md` §3) | Saat dipasang, peran bawaan dan peran kustom yang ada diberi izin baru yang setara dengan akses yang selama ini mereka dapat lewat nama peran — tidak ada yang kehilangan akses; bedanya kini terlihat dan bisa dicabut di layar peran |
| K-48 | Izin "kelola pengaturan" benar-benar berfungsi | Ya | Bawaan hanya Admin yang memegangnya — sama dengan hari ini |
| K-49 | Membaca Pusat Pengaturan butuh izin lihat pengaturan | Ya | Yang ditutup adalah akses langsung ke API oleh peran yang tidak berkepentingan. Peran kustom yang memegang modul sebuah bidang tetap melihat tab pengaturan bidang itu (mis. modul piutang → tab "Keuangan & Pajak"; terlihat di uji layar) dan hanya membaca kunci bidangnya — rinciannya di `unit/KF-T1.md`. Nilai yang dibutuhkan semua layar tetap tersedia lewat daftar putih |
| K-50 | Tidak bisa memberi atau mengubah akun/peran yang izinnya melebihi milik sendiri | Ya | Bawaan hanya Admin yang mengelola akun dan peran — tidak ada perubahan bagi Admin |
| K-51 | Persetujuan mengikuti izin setujui + batas nominal per peran | Ya | Saat dipasang, batas tiap peran diisi setara peringkatnya hari ini |

## E. Jawaban pemilik 16 Nov 2026 — master produk, makloon, R&D, retur, alokasi

Asal: telusur ujung-ke-ujung di sesi 16 Nov (makloon B-S1…B-S5 dan R&D proofing/labdip dijalankan di MongoDB asli lokal,
hasil review cabang `review`, dan percakapan pemilik dengan klien). Pemilik menjawab "ya semua saran", "sesuai
rekomendasi", lalu menyetujui urutan pengerjaan MP-T1…MP-T5 ("ya kerjakan"). Nomor dipakai unit `MP-T*` dan perbaikan
temuan review berikutnya.

| No | Hal | Dipakai | Catatan |
|---|---|---|---|
| K-52 | Retur "potong tagihan" pada PO yang sebagian sudah ditagih | Potong dulu dari bagian yang **belum** ditagih; Nota Debit hanya untuk kelebihannya | Temuan review retur beli |
| K-53 | Bayar hutang pemasok | Wajib kunci anti-ganda di semua pintu bayar | Temuan review |
| K-54 | Skrip pembersih izin gudang (`apply_pk17_role_cleanup.py --apply`) | Dijalankan saat pemasangan sesudah cadangan, dicoba di staging dulu (H3). Finance boleh melihat margin antar-PT | — |
| K-55 | Hapus piutang tanpa kas | Batasnya kumulatif per pesanan; nilai batas dari pengaturan | — |
| K-56 | Produk dari Pesanan Khusus/impor yang datanya belum lengkap | Ditandai "perlu dilengkapi"; tidak bisa dijual atau dipakai sampai dilengkapi | — |
| K-57 | Sumber transisi tahap barang | **Master Tahapan Proses** satu-satunya sumber (asal → hasil per tahap); form dan server membaca dari sana | Dipakai MP-T1, MP-T2 |
| K-58 | Tahap yang boleh dijual di POS | Pengaturan per tahap; bawaan hanya bahan jadi | — |
| K-59 | Pintu membuat SPK makloon | Satu wizard dengan dua mode (proses saja · beli + proses) | MP-T2 |
| K-60 | Alokasi pesanan berubah sesudah DP | Tagihan mengikuti alokasi terakhir; DP tetap uang muka; perlu persetujuan bila selisih melebihi batas (pengaturan) | — |
| K-61 | SPK makloon draf tanpa mitra | Boleh; kirim bahan diblokir sampai mitra diisi | MP-T2 |
| K-62 | Kain antar-mitra (A) | Kain boleh langsung dari mitra ke mitra berikutnya; ada pilihan "kembali ke gudang dulu" | MP-T4 |
| K-63 | Tagihan jasa makloon (B) | Menjadi hutang saat faktur mitra dicocokkan, bukan saat barang diterima | MP-T4 |
| K-64 | Hasil klaim makloon (C) | Pengurang biaya roll bila roll masih di stok; pendapatan bila roll sudah terjual | MP-T4 |
| K-65 | Rute Produk | Per artikel, pengecualian per varian; boleh lebih dari satu rute, satu utama; BOM produksi in-house disatukan ke rute; langkah rute memakai Resep Proses yang ada | MP-T1 |
| K-66 | Siapa mencatat perpindahan kain antar-mitra | MD; izin baru, bawaan MD | MP-T4 |
| K-67 | Mitra end-to-end | Cukup melapor hasil akhir; jumlah antara opsional | MP-T4 |
| K-68 | Tarif makloon | Keduanya: borongan atau per proses | MP-T3, MP-T4 |
| K-69 | Mitra yang mengerjakan langkah langsung mitra→mitra | Ya (sama dengan K-62) | MP-T4 |
| K-70 | Rilis produk ke produksi | **Wajib punya rute utama**. Kontrak tiap langkah boleh menyusul: SPK tetap jalan dengan peringatan dan alasan | Pengaturan `rnd.release_requires_route`, bawaan menyala (keputusan ini) — MP-T1 |
| K-71 | Produk lama tanpa rute | Tetap berjalan dengan tanda "rute belum diatur"; rute awal dibuat otomatis dari sumber restock, resep proses, dan BOM yang sudah ada; MD melengkapi bertahap. Tidak diblok | Menjalankan pembuat rute awal di data nyata = H3 — MP-T1 |
| K-72 | Gerbang kain dasar proofing | Kain dasar wajib bertahap PFP/PFD dan jenis kainnya sama dengan target; menyimpang boleh dengan alasan | MP-T3 |
| K-73 | Siapa boleh mengubah rute | Izin baru "Kelola Rute Produk", bawaan MD dan Manajer; rilis tetap mengikuti Aturan Persetujuan | MP-T1 |
| K-74 | Pengeluaran dari gudang greige/PFD/PFP | Mencatat peruntukan (pelanggan/toko atau stok) dan jumlah | Permintaan klien — MP-T5 |
| K-75 | Barang keluar gudang | Semua wajib surat jalan yang memuat packing list | Permintaan klien — MP-T5 |
| K-76 | Gudang greige, PFD, PFP | Satu gudang, satu admin gudang | Permintaan klien — MP-T5 (pengaturan gudang, bukan kode) |
| K-77 | Akses pembelian greige/PFP/PFD | Dibuka untuk semua MD dulu | Permintaan klien — MP-T5 |
| K-78 | Akun penampung jasa makloon yang sudah diterima tetapi fakturnya belum dicocokkan (K-63) | **GR/IR 2-1150** — sama dengan barang PO diterima belum ditagih; hutang 2-1100 lahir saat faktur mitra dicocokkan | Jawaban pemilik 16 Nov (di sesi) — MP-T4b |
| K-79 | Jurnal klaim potong bon (K-64) | Roll hasil masih di stok: **Dr Hutang 2-1100 / Cr Persediaan 1-1300** (nilai roll turun). Roll sudah terjual: tetap **Cr Pendapatan Klaim Makloon 4-9200** | Jawaban pemilik 16 Nov — MP-T4b |
| K-80 | Cara memasang perubahan jurnal makloon | **Sakelar per PT**, bawaan cara lama; dinyalakan per PT sesudah angkanya dicocokkan manual dengan buku hutang (H5 tetap: menyalakan untuk PT nyata = pemilik) | Jawaban pemilik 16 Nov — MP-T4b |
| K-81 | Tagihan jasa tarif borongan (K-68) | **Sekali di langkah terakhir** — satu tagihan jasa seluruh SPK saat hasil akhir diterima; langkah antara tidak ditagih sendiri | Jawaban pemilik 16 Nov — MP-T4b |
| K-82 | Menyalakan "jasa makloon menjadi hutang saat faktur" (K-80, titik henti H5) | **Semua PT** — bawaan registri `makloon.jasa_jadi_hutang` = `saat_faktur` (berlaku juga untuk PT baru); "saat terima" tetap bisa dipilih per PT dengan alasan; tagihan jasa yang sudah lahir tidak berubah (mode dipotret di tagihan). Celah sesudahnya ditutup: GR/IR per SPK makloon di Hutang › GR/IR, potong tagihan susut di mitra dari tagihan yang menunggu faktur | Pemilik 16 Nov: "ya nyalakan semua pt, sisakan celah bereskan" — MP-T4b |

## F. Jawaban pemilik 28 Des 2026: audit pintu ganda

63 jawaban, semuanya terisi: 30 usul pintu resmi disetujui (A01 sampai A30), 29 pertanyaan usaha (C01 sampai C29), dan 4 pertanyaan tentang penjaga (P1 sampai P4).
Isi lengkap dan catatan aslinya: `docs/audit/pintu-2026-12-27/KEPUTUSAN_PEMILIK.md`. Sebut dengan nomor A, C, atau P-nya. Bila bertentangan dengan keputusan di atas, jawaban 28 Des yang berlaku.

### Jawaban kedua, 28 Des 2026 (U01 sampai U23, C30 sampai C43)

Isi lengkap: bagian "Jawaban kedua" di `docs/audit/pintu-2026-12-27/KEPUTUSAN_PEMILIK.md`. Yang mengubah keputusan lama:
* **U01** mengganti "satu pemasok per artikel" (R-9, 22 Des) dan kode artikel yang memuat kode pemasok (P-1 sampai P-14): artikel tetap satu, pemasok berbeda = varian berbeda.
* **U02** melunakkan T-20: tanpa kontrak yang berlaku boleh dibeli dengan harga terakhir, asalkan pernah dibeli dari pemasok itu.
* **T-30** mengganti D-19 (grade wajib dipilih di PO): selalu mengharapkan A.
* **T-41** gudang adalah tempat, bukan milik satu PT; menu gudang berlingkup gudang.
* **U03** jalur makloon celup lalu printing ditambahkan. **U04** menu produksi sendiri disembunyikan.
* **U15** barang jadi tanpa celup dan tanpa printing ada: jalurnya dibuatkan.
Ditunda pemilik: **U05** (tiga "Gudang Utama").

### Catatan pemilik, 28 Des 2026: syarat bayar di semua jalur (C5)

Sumber: `docs/gelombang-besar/CATATAN_PEMILIK_28DES.md`. Isi dan yang bisa diubah: `docs/kartu/C5.md`. Yang mengubah keputusan lama:
* Dua titik periksa kredit yang di CR-T3 bawaannya mati (H5), "dilepas ke gudang" dan "barang dikirim", kini **bawaannya menyala** untuk tunggakan. Plafon tidak ikut menahan di
  sana kecuali `ar.periksa_plafon_di_gudang` dinyalakan (bawaan mati).
* **R6** (Lapor Bayar, 25 Nov: pesanan khusus tidak ditahan bayar sebelum gudang) **dicabut**. Yang tetap: tahannya tanpa batas waktu.

### Harga jual, Koreksi Harga, dan syarat toko (PP-08, PP-09, PP-10), 28 Des 2026

Dasar: A13, A14, C06, C16 di `docs/audit/pintu-2026-12-27/KEPUTUSAN_PEMILIK.md`. Isi dan yang bisa diubah: `docs/kartu/PP-08.md`. Yang mengubah keputusan lama:
* Harga umum tidak lagi diganti dari kartu barang, impor barang, atau editor varian: semuanya lewat Harga per PT (satu PT atau semua PT).
* Harga tetap satu toko pindah dari Pengajuan Harga ke Harga per Pelanggan. Buktinya tetap wajib bagi pengusul yang tidak berwenang menetapkan harga.
* Koreksi Harga tidak lagi menimpa pesanan (INV-CFG-07 pensiun bersama `config_impact_service`). Pesanan berubah lewat Ubah pesanan.
* Termin kartu toko dan tanda "tanpa PPN" kini dibaca semua pintu pesanan, termasuk Pesanan Khusus, Jual BS, dan contoh berbayar.

### Satu gerbang ke gudang, satu jalan kembali, 29 Des 2026 (PP-28)

Dasar: A15, C19, C32 di `docs/audit/pintu-2026-12-27/KEPUTUSAN_PEMILIK.md`. Isi dan yang bisa diubah: `docs/kartu/PP-28.md`. Yang mengubah keputusan lama:
* "Lepas reservasi" (pesanan kembali ke draf) ditutup. Lepas roll, satu atau semua, beralasan dan berizin pemenuhan; pesanannya tetap hidup sebagai Pending dan bisa dipesan ulang.
* Selama menunggu keputusan manajer barangnya ditahan paling lama 7 hari (`sales.tahan_tunggu_putusan_hari`), bukan 3 hari. Lewat itu rollnya lepas, pesanannya tidak gugur.
* Giro yang belum cair tidak lagi melepas pesanan bayar dulu; manajer bisa memberi izin kirim tanpa lunas dengan alasan. Sakelarnya satu dengan batas kredit (`ar.eksposur_giro_belum_cair`).
  Tagihan telat yang dibayar giro belum cair belum diputus pemilik: sakelar `ar.giro_belum_cair_tetap_telat`, bawaan mati (kelakuan lama).
* Pesanan khusus yang persetujuannya belum diputus atau sedang diajukan batal tidak lagi masuk gudang begitu barangnya datang (mengubah butir 9 di `docs/kartu/C5.md`).
