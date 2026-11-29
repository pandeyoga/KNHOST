# Ringkasan analisis gap — 29 Nov 2026

Gabungan laporan `01`–`12` di folder ini. Berkas ini hanya merangkum. Tidak ada klaim baru, dan tidak ada yang
diverifikasi ulang. Setiap butir membawa ID sumbernya dengan bentuk `<nomor laporan>-<ID>`; contohnya `10-CC-01` berarti
laporan 10, temuan CC-01. Bukti dan baris kode ada di laporan sumber. Kode dianalisis di `main` (`0591943`…`ad01b07`), jadi
setiap butir dicek ulang di `HEAD` sebelum diperbaiki (aturan `AGENTS.md`).

Pertanyaan yang menunggu jawaban Bapak dikumpulkan di `docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md` §M, dengan
nomor M1…M47. Sepuluh di antaranya bertanda **(penting)**.

Singkatan yang dipakai:
- **KP**: rancangan kartu pihak (`docs/superpowers/specs/2026-11-29-kartu-pihak-design.md`).
- **RK1**: rencana kartu Bagian 1 (`docs/superpowers/plans/2026-11-29-kartu-pihak-bagian-1.md`, final `619f00c`).
- **VB**: rancangan vendor biaya (`docs/superpowers/specs/2026-11-29-vendor-biaya-design.md`).
- **DPT**: daftar pertanyaan 29 Nov.
- **UMP**: uang muka pemasok tanpa PO (E7).
- **CBD**: bayar sebelum kirim.
- **PD**: panjar; **LPJ**: laporan pertanggungjawaban panjar.
- **PKK**: pengajuan kas keluar.

## (a) Ringkasan

| Laporan | Isi | Total | Izin | Nilai | Dampak | Baru | Cacat | Lain | Tinggi |
|---|---|---|---|---|---|---|---|---|---|
| 01 | Riset kartu piutang & hutang | 11 celah | – | – | – | 11 | – | – | – |
| 02 | Riset showroom & kas per lokasi | 7 celah | – | – | – | 7 | – | – | – |
| 03 | Riset komisi final | 15 aturan dipetakan: 3 sudah ada, 5 disesuaikan, 5 baru, 2 data/keputusan | – | – | – | 15 | – | – | – |
| 04 | Riset vendor non-produk | 10 pertanyaan, semua dijawab (F1–F10) | – | – | – | 10 | – | – | – |
| 05 | Audit nilai tertanam | 31 | – | 31 | – | – | – | – | tidak dinilai |
| 06 | Audit asumsi nama peran | 50 | 50 | – | – | – | – | – | 2 |
| 07 | Peta visibilitas nominal | 16 | – | – | 12 | – | 4 | – | tidak dinilai |
| 08 | Gap rencana vs prinsip | 110 | 18 | 22 | 35 | 15 | – | 20 | tidak dinilai |
| 09 | Gap kas, bank & hutang | 38 | 7 | 7 | 12 | 6 | 6 | – | 7 |
| 10 | Gap penjualan & piutang | 33 | 4 | 4 | 11 | 11 | 3 | – | 9 |
| 11 | Peta dampak komisi | 45 | – | – | 45 | – | – | – | 19 |
| 12 | Gap meja, izin & visibilitas | 42 | 16 | – | 8 | 12 | 6 | – | 14 |
| **05–12** | **temuan analisis** | **365** | **95** | **64** | **123** | **44** | **19** | **20** | **51** |

Cara membaca:
- **05**: 26 nilai tertanam (bagian A) dan 5 kelompok kunci yang belum bertanggal (bagian D). Laporan ini tidak memberi tingkat
  keparahan. Tiga butir berisiko tinggi **bila diubah**: A2-6 (dasar denda 30 hari), A3-4 (PPN 11→12), dan A4-1 (batas
  sisa makloon 95%).
- **06**: 33 gerbang keras, 12 bawaan, 5 tampilan. "Tinggi" di sini berarti risiko regresi: D2 (menu) dan H1 (komisi
  di gaji).
- **07**: cacat = kebocoran G1–G4; dampak = 12 jalur bocor di §3.2.
- **08**: kolom "Lain" berisi 14 konflik dan 6 urutan. Laporan ini tidak memberi tingkat; ia hanya menyebut yang paling
  berat per kategori.
- **11**: nomor D-01…D-47, dengan 45 yang dipakai (D-29 dan D-44 tidak dipakai). Rinciannya 31 "ikut berubah" dan 14
  "cukup diverifikasi". Laporan ini juga menyebut tiga cacat yang sudah berjalan (D-26 yang memicu D-15/D-16, D-09,
  D-05); ketiganya dihitung di kolom dampak dan dicantumkan di bagian (b).
- **12**: kolom izin = IZ (8) + sapuan peran SW (8); kolom baru = BR (4) + titik nominal NM (8).
- **Tinggi (51)**: jumlah dari laporan yang memberi tingkat, yaitu 06, 09, 10, 11, dan 12. Laporan 05, 07, dan 08 tidak
  menilai.
- **Duplikat belum dikurangi.** Satu masalah bisa muncul di beberapa laporan:
  - "longgar dulu": 08-KF-01, 09-IZ-01, 10-DP-09;
  - tiga jalur uang muka: 08-KF-04, 09-DP-02;
  - lokasi jual: 09-DP-03, 10-DP-11.

  Bagian (b)–(d) sudah menggabungkannya.

Hal yang perlu Bapak ketahui:
1. **Belum ada jawaban 29 Nov yang dibangun.** Sejak jawaban itu, yang masuk hanya commit dokumen (10 §0).
2. **Beberapa angka uang salah setiap hari**, dan beberapa angka tersembunyi ikut bocor:
   - komisi dibayar dua kali untuk barang retur (11-D-15/D-16);
   - nota kredit dan hapus sisa dihitung sebagai uang masuk (11-D-26);
   - tunai di tangan sales dianggap sudah terverifikasi (10-CC-01);
   - refund uang muka bisa keluar dari PT yang salah (09-CC-01);
   - HPP dan nilai stok terlihat oleh yang tidak berhak (12-CC-01, 07-G1).

   Ada **28 baris (37 ID)** cacat dan kebocoran yang sedang berjalan (bagian b).
3. **Rancangan kartu pihak dan vendor biaya belum memuat "Peta dampak"**, padahal itu wajib menurut prinsip ketiga
   (08 P-DAMPAK, 09 §0, 10 §8b, 12-BR-04).
4. **Tiga rancangan belum ditulis**: showroom, komisi, dan visibilitas nominal (08-HL-01…03, 10-BR-01, 12-BR-01).
5. **Rancangan yang ada saling bertabrakan di 9 titik** (bagian c).

## (b) Cacat & kebocoran yang sudah berjalan sekarang

Urutan tabel: uang yang salah dulu, lalu kebocoran, wewenang, dan sisanya. Kolom Kep. dan ukuran diambil dari laporan
sumber; tanda \* berarti perkiraan ringkasan ini karena sumbernya tidak menyebut. Nomor M merujuk pertanyaan di DPT §M.
Baris 1, 2, dan 13–17 termasuk paket komisi KB-0. Perbaikannya mengubah angka komisi hari ini, jadi mesin lama dan baru
dibandingkan dulu di data acuan, lalu STOP & ASK (11 §5).

| No | ID | Apa yang salah bagi usaha | Kep. | Perbaikan yang dianjurkan | Ukuran |
|---|---|---|---|---|---|
| 1 | 11-D-15, 11-D-16 | Barang yang diretur tetap berkomisi, dan pesanan pengganti retur tukar berkomisi lagi, jadi komisinya dibayar dua kali. | Tinggi | Qty retur menjadi baris koreksi lewat saldo potongan; pesanan pengganti tidak berkomisi (M29). | L + M |
| 2 | 11-D-26 | Mesin komisi dan KPI menghitung nota kredit, hapus sisa, saldo kredit, dan kasus sebagai uang dari pelanggan, sehingga komisi naik tanpa uang masuk. | Tinggi | Satu daftar jenis "uang dibayar klien" sebagai pengaturan, dibaca mesin, KPI, dan Capaian (M28). | M |
| 3 | 10-CC-01 | Tunai yang masih di tangan sales dihitung terverifikasi. Di PT berdasar "terverifikasi", barang CBD bisa lepas sebelum uangnya sampai di kasir. Bila bawaan D1 dinyalakan, ini berlaku di semua PT. | Tinggi | Hitung terverifikasi hanya sesudah titipan disetor penuh, dan buka tahan saat setoran diterima. Sesudah itu baru bawaan "titipan sampai disetor" dinyalakan (10-NL-01, M3). | S |
| 4 | 09-CC-01 | Refund uang muka pemasok lewat kasus memeriksa saldo gabungan semua PT, jadi PT B bisa membayar refund atas uang muka PT A. B7 sudah disetujui, tetapi belum dipasang. | Tinggi | Periksa sisa per (pemasok, PT) dari buku pembantu; tolak bila PT bukan asal uang muka. | S–M\* |
| 5 | 12-CC-01 | Harga kontrak (HPP) pesanan khusus tertulis di subjudul Meja Admin Sales, dan terlihat oleh siapa pun yang boleh mengonfirmasi pesanan, termasuk preset Sample Admin. | Tinggi | Sebut biaya hanya untuk pemegang izin lihat biaya OD; tambah uji regresi. | S |
| 6 | 07-G1 | Nilai persediaan, yang dihitung dari harga pokok, terkirim ke siapa pun yang boleh melihat produk, termasuk preset Sales. | Tinggi\* | Pagari dengan izin lihat harga pokok; nilai stok ikut disaring seperti HPP. | S\* |
| 7 | 07-G2 | Daftar pesanan di dasbor tidak disaring biaya, sehingga biaya baris pesanan khusus bisa lolos (perlu cek data). | Sedang\* | Dasbor memakai penyaring biaya yang sama. | S\* |
| 8 | 07-G3 | Cetak PDF hanya memeriksa izin cetak. Preset Gudang bisa mencetak tagihan pemasok dan PO berharga bila tahu nomornya. | Sedang\* | Periksa izin modul dokumen sebelum mencetak. | S\* |
| 9 | 07-G4 | Kirim dokumen lewat WA merender PDF tanpa penyamaran. Admin Sales bisa mengirim PDF berharga ke nomornya sendiri. | Sedang\* | Pakai jalur cetak yang sama: penyamaran ditambah cek izin modul. | S\* |
| 10 | 12-IZ-02 | Meja Admin Sales dan Meja Keuangan mengirim seluruh antrean ke setiap pemegang pintu. Bagian yang tidak berhak hanya disembunyikan di layar, jadi tetap terbaca lewat alat pengembang. | Tinggi | Saring antrean menurut izin di server, dengan satu tabel antrean → izin. | M |
| 11 | 12-IZ-01 | Meja Keuangan hanya terbuka untuk pemegang izin "putus selisih bayar". Peran kustom Kasir, Pajak, atau Penagih tidak punya meja. | Tinggi | Pintu meja = salah satu izin antrean di dalamnya (M43). | M |
| 12 | 12-NM-03 | Antrean yang tampil sebagai "jumlah" tetap membawa nilai pesanan di data yang dikirim. | Tinggi | Antrean jenis jumlah atau qty tidak mengirim nilai uang. | S |
| 13 | 11-D-31 | Bila mesin komisi galat saat penggajian, komisinya diam-diam menjadi 0. Hanya akun berkategori sales yang dibayar, jadi co-sales berperan lain diakru tetapi tidak pernah dibayar. | Tinggi | Galat menghentikan proses gaji dengan pesan. Penerima komisi ditentukan satu aturan berupa izin atau pengaturan. | M |
| 14 | 11-D-01 | Saat checkout, siapa pun bisa memasukkan dirinya sebagai co-sales 50% di pesanan pelanggan orang lain. Anggota tim tidak dicek sebagai sales aktif di PT itu. | Tinggi | Izin "atur tim pesanan"; tanpa izin, tim = tim pelanggan; anggota wajib terdaftar sebagai sales PT (M31). | M |
| 15 | 11-D-09 | Penjualan walk-in atau showroom tidak berkomisi di mesin, tetapi masuk omzet di Capaian. | Tinggi | Satu aturan walk-in untuk mesin dan Capaian (M33). | M |
| 16 | 11-D-05 | Papan peringkat dan KPI memakai pemegang pelanggan saat ini tanpa porsi co-sales, sehingga angkanya berbeda dari slip. | Tinggi | Satu pemilik angka (potret atribusi pesanan) untuk mesin, KPI, dan peringkat. | L |
| 17 | 11-D-08 | Komisi sales yang sudah keluar diakru tetapi tidak pernah dibayar, dan pesanan baru mewarisi PIC yang sudah nonaktif. | Tinggi | Antrean "pelanggan milik sales nonaktif"; checkout menolak anggota nonaktif; akrual hanya untuk penerima yang bisa dibayar (M32). | M |
| 18 | 10-CC-02 | Nominal kode bayar tidak ikut berubah sesudah amandemen atau tutup sisa. Pelanggan diminta membayar angka lama, dan mutasinya menjadi kartu "nominal beda". | Sedang | Satu pembetul nominal kode, dipanggil sesudah amandemen, tutup sisa, dan ubah jadwal; sekaligus tulis status lunas atau batal (M4). | M\* |
| 19 | 10-DP-06 | Pesanan yang sedang diajukan batal tetap menerima uang, dan barangnya bisa dilepas otomatis. | Sedang | Kartu Finance "sedang diajukan batal"; pelepasan otomatis ditunda (M4). | S–M\* |
| 20 | 10-DP-02 | Sesudah pelanggan pindah sales, PIC baru menagih, tetapi ditolak saat membuka dan melapor bayar pesanan lama. Notifikasi bayar tetap ke sales lama. | Tinggi | Satu aturan "penanggung jawab tagih" untuk daftar tagih, umur piutang, notifikasi, Lapor Bayar, dan kartu (M2). | M\* |
| 21 | 09-CC-02 | Ongkir retur dan aset "dibeli secara hutang" bisa dicatat langsung ke akun Hutang Usaha tanpa tagihan. Hutang itu tidak bisa dibayar lewat pintu baku, dan rekonsiliasi hutang menjadi selisih. | Sedang | Keluarkan akun kontrol dari pilihan akun ongkir; hutang aset dan ekspedisi lewat tagihan vendor (M22). | S (+VB) |
| 22 | 09-CC-03 | Penjualan tunai tanpa SJ masuk Kas Besar tanpa dokumen kas, sehingga tidak terlihat di opname kasir. | Sedang | Di PT yang punya kasir, wajib kwitansi ke kasir. | M\* |
| 23 | 09-IZ-04 | Pemegang izin "buat PD", termasuk preset Sales dan Admin Sales, bisa membuat PD atas nama karyawan lain. | Sedang | Izin terpisah "buat PD untuk orang lain" (M9). | S\* |
| 24 | 12-IZ-03 | Tombol verifikasi, pemenuhan, dan lepas di Meja Admin Sales tampil tanpa cek izin, lalu berakhir "ditolak" (403). | Sedang | Aksi baris ditukar menurut izin (pola Meja gelombang 2). | S |
| 25 | 12-SW-01, SW-02, SW-03 | Pemeriksa otomatis "semua peran" hanya menyapu 7 dari 13 peran bawaan dan tidak menyapu peran kustom. Ia juga memaafkan alamat dengan alasan yang sudah usang, sehingga hasil hijau bisa palsu. | Tinggi | Daftar akun diambil dari registri peran, menu dari server, dan daftar maaf berupa data yang bisa diperiksa. | M |
| 26 | 12-CC-02, CC-03 | Total antrean menjumlah angka yang tidak sebanding, yaitu harga satuan lintas produk dan retur jual + beli; ubin "Nilai antrean" di HP dobel. Nilai kosong tampil "Rp 0". | Sedang | Tanpa total untuk harga satuan; ubin HP dibuang; nilai kosong tidak ditampilkan sebagai Rp 0. | S |
| 27 | 08-DP-C5 | Perhitungan komisi memotong daftar pada 2.000 pelanggan dan 8.000 pesanan per sales tanpa pemberitahuan. | Sedang\* | Baca berhalaman (aturan D4). | S\* |
| 28 | Rendah (6) | Enam butir rendah, dikerjakan bersama paket terkait: | Rendah | Lihat laporan sumber. | S |
| | | – 09-CC-04: jejak "putus sendiri" selalu tercatat "setuju"; | | | |
| | | – 09-CC-05: Meja "Hutang jatuh tempo" melewatkan tagihan tanpa PO; | | | |
| | | – 09-CC-06: butir tutup buku "Uang muka cocok" menilai hari ini, bukan akhir periode; | | | |
| | | – 10-CC-03: alasan minimal 3 huruf di satu tempat, 5 huruf di tempat lain; | | | |
| | | – 10-IZ-03: pembulatan otomatis tercatat sebagai Admin; | | | |
| | | – 12-IZ-08: "Pesanan saya" dan "Kiriman" dicocokkan lewat nama tampilan. | | | |

## (c) Gap pada rencana

### c0. Konflik lintas rancangan

| No | Konflik | Sumber | Usul penyelesaian | Paket |
|---|---|---|---|---|
| 1 | **Ada dua kartu pemasok.** VB membangun kartu vendor non-produk dengan posisi bersih dan rekening koran sendiri, sementara KP Bagian 2 membangun keduanya untuk semua pemasok. Akibatnya ada dua rumus. | 08-KF-03 | Satu kartu pemasok; bagian yang tampil dipilih menurut jenis vendor. VB memakai KP Bagian 2. | KP B2, VB-1 |
| 2 | **Aturan uang muka terbagi tiga.** KB-4 (1-1410), UMP E7, dan VB-4 (1-1420) berbeda dalam akun, jurnal potong, potong otomatis (jaminan), dan persetujuan. Vendor yang direklasifikasi bisa membuat 1-1420 negatif. | 08-KF-04, 08-DP-K7, 09-DP-02 | Satu pembantu akun per (PT, vendor) sejak E7. Akun dipotret di tiap dokumen uang muka, ada bidang jenis (uang muka / jaminan), pindah saldo KB-4 dipisah per jenis vendor, dan ubah jenis ditolak bila uang muka masih bersisa. E7 dan VB-4 dikerjakan sebagai satu paket. | KP B3, VB-4 |
| 3 | **Bawaan "Admin pun dua orang" bertentangan dengan "longgar dulu".** Kode sudah memasang 8 aksi di daftar "admin tetap dua orang", jawaban lama B8/B11 sejalan dengan itu, dan KP serta VB menambah aksi baru ke daftar yang sama. | 08-KF-01, 08-IZ-04/05, 09-IZ-01, 09-BR-03, 10-DP-09 | Paket "longgar": izin "putus sendiri" per aksi menggantikan cek nama Admin (06-P5), dengan bawaan dari jawaban M7. VB dan KP tidak menulis bawaan sendiri. Mengubah isian di VPS = STOP & ASK. | fondasi izin, KP B3, VB-2, D3 |
| 4 | **Kata "titipan" punya dua arti.** Artinya bisa uang pelanggan yang disimpan (deposit, 2-1400) atau tunai yang masih di tangan sales. Satu kwitansi "Terima titipan" tunai bisa melahirkan keduanya. | 08-KF-02, 08-DP-K2 | Satu glosarium dengan dua nama (M6), ditambah uji gabungan E6 + D1. | KP B2, D1 |
| 5 | **Tagihan biaya masuk antrean persetujuan tagihan pemasok.** Pemegang izin setujui tagihan pemasok (pembelian/MD) melihat tagihan biaya dan tombol yang berujung 403, sedangkan pemegang izin tagihan biaya tidak mendapat tombol. | 12-DP-01 | Antrean "tagihan biaya" sendiri; antrean tagihan pemasok menyaring keluar tagihan biaya; kelompok baru di Meja Keuangan; pratinjau dengan dua izin. | VB-2 |
| 6 | **Kasir showroom tidak punya meja.** Meja Saya hanya ada untuk 5 kategori, Meja Keuangan butuh izin putus selisih, dan antrean kas tidak mengenal lokasi. | 12-DP-02, 06-D1, 12-IZ-01 | Meja dirakit dari antrean berizin, dan sifat "lokasi kerja" berlaku untuk semua peran (M43). | fondasi izin, showroom |
| 7 | **Lokasi jual tidak sama dengan lokasi ambil.** Usulan 02 memilih kasir menurut lokasi pesanan, yaitu gudang tempat barang diambil, padahal C2 membolehkan barang diambil dari mana saja. | 09-DP-03, 10-DP-11 | Bidang lokasi jual terpisah, dipotret di pesanan, kwitansi, kas, opname, dan setoran (M12). | showroom, kartu |
| 8 | **Pengaturan tidak punya lingkup lokasi.** Angka C6, jarak opname, dan wajib validasi SO tidak bisa dibedakan per showroom dalam satu PT. | 10-NL-02 | Pilih antara lingkup lokasi baru di Pusat Pengaturan, atau angka disimpan sebagai bidang rekening kasir yang bertanggal (M13). | fondasi nilai, showroom |
| 9 | **Jalur atribusi komisi tidak sepakat.** Lima jalur (mesin, KPI/peringkat, Capaian, ekspor, Tanya KN) memakai pemilik dan jenis uang yang berbeda. Di sisi piutang masih ada empat aturan kepemilikan lagi: tagih, umur piutang, notifikasi, dan kartu. | 11 §1, 11-D-05, 10-DP-02/DP-03, 08-DP-C1/C2 | Satu pemilik angka (potret atribusi pesanan) dan satu aturan penanggung jawab tagih, dipakai oleh komisi, piutang, dan kartu (M2). | komisi KB-0, kartu B1 |

Konflik lain dicatat di tabel paket di bawah: 08-KF-05 (E8 vs Hutang Biaya), KF-06 (teks `strip_cost_fields`), KF-08 (premis
F3 basi), KF-09/KF-10 (riset 02/03 vs jawaban C/G), KF-11 (tiga mekanisme "berlaku sejak"), KF-12 (urutan VB↔KP), KF-13
(penomoran fase izin), KF-14 (H belum tuntas), 09-IZ-06 (aturan sebar izin), dan 09-DP-08 (dua ambang kas manual).
Untuk 08-KF-07, DPT §L tertinggal dan diganti urutan (d).

### c1. Kartu pihak (KP + RK1)

RK1 `619f00c` sudah menyerap 08 §7(a) butir RK1-1 (sisa dan bayar hanya dengan izin jadwal tagihan), catatan pagar GRN, dan
ringkasan peta dampak di laporan hasil. Yang masih harus disunting:

| No | Suntingan wajib | Sumber |
|---|---|---|
| 1 | Peta dampak lengkap per bagian, berisi status, perubahan, dan uji per fitur. Cakupannya: DP-K1…K13, Lapor Bayar, F1, D1, BTP, amandemen, pindah sales, co-sales, showroom, nominal, komisi, retur, antar-PT, cek harian, sapuan, HP 390 px, dan kartu yang dibuka dari baris meja. | 08-DP-K1…K13, 10 §8b-1, 12 (b)1 |
| 2 | B1: kolom uang tetap tampil dan berisi "Rp ••••" lewat redaktor nominal, bukan kolom yang hilang; bendera kolom RK1 hanya sementara. Pencarian tidak boleh menyaring kolom harga. | 12-NM-07, 12 (b)2–3 |
| 3 | B1: satu aturan cakupan untuk semua daftar kartu. Sekarang Pesanan dibatasi milik sales, tetapi Tagihan dibatasi pelanggan, sehingga PIC baru melihat tagihan tanpa pesanannya. Menunggu M2. | 10-DP-02/DP-03, 10 §8b-2 |
| 4 | B1: kolom Sales menampilkan tim (PIC, co-sales, porsi); kolom lokasi ambil ditambah, lokasi jual menyusul. | 10 §8b-6/7 |
| 5 | B1: bukti izin kartu lewat pytest ditambah cermin jest, karena sapuan tidak melihat alamat berparameter. Kunci contoh diperbaiki menjadi `customers-crm`; varian peran `data_scope=sendiri` ditambah. | 12-DP-04, 12 (b)4–5 |
| 6 | B2: P1 diputus dulu (M1). Bila ya, ditambah buku titipan per PT; kepala posisi bersih dan cek harian titipan menunggu keputusan itu. | 10-DP-01, 08-DP-K6 |
| 7 | B2: "Terima titipan" mengikuti B3 dan D1. Non-tunai yang dicatat oleh bukan pemutus menjadi laporan bayar yang dicek Finance; tunai menjadi titipan sampai disetor. Benderanya sama dengan D2, dan ada uji gabungan. | 10-DP-08, 08-DP-K2/K5 |
| 8 | B2: angka kepala disamarkan per komponen (titipan dan saldo kredit butuh izin kwitansi); kwitansi titipan ditandai "belum/sudah disetor". | 08-DP-K1, 10 §8b-5 |
| 9 | B2: satu kartu pemasok untuk produk dan non-produk (konflik 1). | 08-KF-03 |
| 10 | B3 (E7): satu pembantu akun per (PT, vendor), akun dipotret, ada bidang jenis; "uang muka tersedia" menyaring jaminan dan jenis hutang; reklas kasus lewat pembantu (konflik 2). | 08-KF-04, 09-DP-02, 09 §4.2 |
| 11 | B3: bawaan dua orang mengikuti paket "longgar", bukan otomatis masuk "admin tetap dua orang". Aturan sebar izin disamakan dengan VB, dan izin bercakupan jenis hutang. | 08-IZ-05/06/07, 09-IZ-05/06, 10 §8b-8 |
| 12 | B3: refund kasus memakai cek sisa per PT. Ditambah butir tutup buku untuk UMP yang belum dibayar dan potongan yang jurnalnya gagal, uji lintas tanggal pindah saldo B4, dan jenis UMP di pratinjau. | 09 §4.2-4, 08-DP-K8/K9, 12-DP-05 |
| 13 | B4 (E8): akun pihak ditambah Hutang Biaya dan uang muka vendor biaya; cek hutang dipisah per jenis hutang; antar-PT dinyatakan di luar cakupan. `--apply` menunggu cadangan K2 dan izin tertulis (M11, M46). Tiap pengaturan baru diberi lingkup, izin, dan ambang warna. | 08-DP-K10/K11/K12, 08-KF-05, 08-NL-09…11 |
| 14 | Teks: koreksi KP §2, karena `strip_cost_fields` sudah diturunkan dari izin. P1–P3 dipindah ke DPT §M (sudah). | 08-KF-06, 10 §8b-9 |

### c2. Vendor biaya (VB)

| No | Suntingan wajib | Sumber |
|---|---|---|
| 1 | Tambah Peta dampak yang mencakup: Meja Keuangan, Menara, tutup buku, konsolidasi, kontrabon & pengingat, kasus, ongkir retur, aset, landed cost, kampanye, anggaran, E7, pindah saldo KB-4, kas manual/PKK, Asisten, belanja kecil showroom, pelatihan, dan biaya bersama lintas PT. | 08-DP-V1…V9, 09 §4.1-1, 12-BR-04 |
| 2 | Hapus "Admin pun tidak boleh" dan uji "Admin pembuat → 403"; ikuti paket "longgar". Keputusan "butuh orang kedua" dipotret saat diajukan. | 08-IZ-04, 08-KF-01, 09 §4.1-2, 09-NL-04 |
| 3 | Antrean "tagihan biaya" sendiri; antrean tagihan pemasok menyaring keluar tagihan biaya; kelompok "Tagihan biaya menunggu" di Meja Keuangan; pratinjau dengan dua izin dan isi bercabang (tanpa PO/GRN); "Buka layar penuh" dicek (konflik 5). | 12-DP-01, 12 (b)VB 1–3 |
| 4 | Saringan "MD tidak melihat vendor biaya" diperluas ke beranda Finance, antrean persetujuan, Meja Keuangan, dan bagian tagihan kartu pemasok. | 12 (b)VB 4 |
| 5 | Satu kartu pemasok memakai KP Bagian 2 (konflik 1). VB menyambung ke Bagian 2, bukan Bagian 1, dan VB-4 tidak membangun E7 sendiri. | 08-KF-03, 08-KF-12 |
| 6 | Uang muka satu paket dengan E7 (konflik 2). Karena vendor non-produk berlaku untuk semua PT, semua pembaca uang muka membaca per (vendor, PT). | 09-DP-02, 09 §4.1-4/12 |
| 7 | Pembaca hutang lain dibuat per jenis hutang: Meja "Hutang jatuh tempo" dari pembaca tagihan terbuka, butir tutup buku "Hutang usaha cocok" dan "Hutang biaya cocok", Menara, dan konsolidasi. | 09-DP-05, 09-CC-05 |
| 8 | Umur hutang dibaca dari pengaturan; angka 30/60/90 masih tertanam di pembaca hutang. | 08-NL-07, 09-NL-01 |
| 9 | Templat berulang dan periode tutup: draf untuk periode tertutup diberi tanda dan pilihan tanggal (M23); butir tutup buku untuk draf berulang; hari pengingat akhir kontrak menjadi pengaturan. | 08-DP-V3, 09-DP-06, 09-NL-07, 08-NL-04 |
| 10 | Penahan ubah jenis vendor dan skrip F10 ditambah: nota debit terbuka, sisa uang muka, voucher landed cost terbuka, dan kontrabon usaha. | 09-DP-07 |
| 11 | Satu panel "kas keluar manual" untuk batas PKK dan batas biaya F8, dengan urutan berlaku dan validasi antarnilai. | 09-DP-08 |
| 12 | Izin dan pengaturan: uji izin dulu, uji preset sesudahnya; tab baru tanpa daftar nama peran; setiap pengaturan baru menyebut izin dan lingkup; jenjang lewat Aturan Persetujuan; bayar dan uang muka per jenis hutang (M25); kalimat "Finance atau Admin" diganti "pemegang izin". | 08-IZ-01…03/08/10/11, 09-IZ-05/07 |
| 13 | Cek PPN tagihan memakai tarif pada tanggal tagihan, sesudah PPN bertanggal. Nominal tagihan biaya masuk kelompok "hutang". | 08-NL-06, 12 (b)VB 6 |
| 14 | Hutang tanpa dokumen (ongkir retur, aset dibeli secara hutang, forwarder) mengikuti keputusan M22. Bila jaminan dicatat sebagai aset tidak lancar, akunnya dikeluarkan dari pilihan aset tetap dan dari arus kas investasi (M20). | 09-CC-02, 09-DP-10, 09-DP-12 |

### c3. Komisi (rancangan belum ada)

| No | Isi wajib rancangan | Sumber |
|---|---|---|
| 1 | Ikuti jawaban G, bukan rekomendasi arsip di laporan 03: 10 toko baru dilewati, harga khusus tanpa perubahan, penalti tidak dibawa ke bulan berikutnya, omzet = nilai SO saat dibuat, sales luar ditunda. | 08-KF-09 |
| 2 | Peta dampak = tabel 11 §3 (45 butir). Ke-31 butir "ikut berubah" dikerjakan di paket yang sama. | 11 §3, 08-HL-03 |
| 3 | Fondasi dulu (KB-0): jenis uang "dibayar", satu pembaca tanggal bayar, satu atribusi, walk-in, retur tanpa komisi ganda, izin tim, satu penentu penerima, dan galat yang tidak ditelan. | 11-D-26/27/05/09/19/15/16/01/31 |
| 4 | Satu mekanisme "berlaku sejak" per jenis nilai: nilai per baris dipotret di pesanan; nilai bulanan memakai kunci bertanggal lalu dibekukan; tarif toko berversi dengan tanggal mulai dan sampai. | 08-KF-11, 11-D-40, 05 §D, 08-NL-15…20 |
| 5 | Pembekuan bulan membekukan hasilnya, yaitu omzet per kelompok, qty, revenue, jenjang, tambahan, insentif, penalti, dan versi aturan; bukan hanya jenjangnya. | 11-D-30, 11-D-13/14 |
| 6 | Urutan hitung: mentah + saldo koreksi → hangus/potong → insentif. Penalti tidak dibawa ke bulan berikutnya. | 11-D-33, 08-DP-C3 |
| 7 | Slip memuat komponen terpisah. Lembar Insentif tidak boleh memuat komponen otomatis, supaya tidak dibayar ganda. | 11-D-32 |
| 8 | Penerima komisi ditentukan lewat izin atau pengaturan, bukan kategori sales. Jenis sales dalam/luar disiapkan sebagai atribut karyawan. | 11-D-31/41, 06-H1/H2, 08-IZ-17 |
| 9 | Harga beli komisi: potret menang, dan cadangan "hitung saat ini" dilarang untuk jenjang. Harga jual dibaca sebelum PPN, batas margin dilewati, pembulatan dilakukan sekali, dan uang dihitung dalam sen. | 11-D-21/22/24, 03 §3 |
| 10 | Baris tambahan dari amandemen memotret aturan pada waktu pesanan dibuat. | 11-D-10 |
| 11 | Kelompok omzet (woven/knitting/printing) menjadi pengaturan, sesudah master satuan dicek (bawaan "meter"). | 11-D-25, 08-DP-C7, 08-HL-14 |
| 12 | Rincian untuk sales tidak menampilkan angka harga beli. API, HP, dan beranda memakai satu angka capaian; peringkat memakai atribusi yang sama. | 11-D-35/36/37 |
| 13 | Jenjang dihitung per PT; "Semua PT" menjumlahkan hasil per PT. Data dibaca berhalaman. | 11-D-34, 08-DP-C5 |
| 14 | Paket tarif toko (KB-3) menunggu daftar bersih G17 (M35). | 08 §5.5, 11 §5 |

### c4. Showroom (rancangan belum ada)

| No | Isi wajib rancangan | Sumber |
|---|---|---|
| 1 | Showroom = tanda "menjual" pada lokasi yang ada, bertuan satu PT. Rekening Kas Kasir dan Kas Kecil dibuat otomatis atau ditautkan; satu kas kecil per lokasi. | 10 §8b-1, 08-KF-10, 09-BR-01 |
| 2 | Lokasi jual terpisah dari lokasi ambil, dipotret di pesanan, kwitansi, kas, opname, dan setoran (konflik 7). | 09-DP-03, 10-DP-11, 10-BR-04 |
| 3 | Urutan per PT: rekonsiliasi bersih → pindah ke akun per rekening (B2) → rekening kasir (B3) → layar penetapan kas lama (B5) → pindah saldo uang muka (B4) → aktivasi showroom. Pemeriksaan aktivasi menolak PT yang belum melewati urutan ini. | 09-DP-01, 09-BR-04 |
| 4 | Kwitansi tunai masuk kasir di lokasi jual; setoran titipan sales diterima kasir lokasi itu. | 10 §8b-3, 10-BR-07 |
| 5 | Jual langsung dalam satu layar: pesanan, kwitansi, dan serah terima (M14). Jalur lama "tunai tanpa SJ ke Kas Besar" ditutup. | 10-BR-02, 09-CC-03, 08-DP-S1 |
| 6 | C6 lengkap dengan opsi A/B/C (M15): modal kembalian sebagai bidang kasir yang bertanggal, batas saldo, tenggat setor, opname sebelum setor, dan toleransi selisih. | 09-BR-02, 10-BR-03, 09-NL-02/03, 10-NL-03/04 |
| 7 | Izin tanpa nama peran: terima tunai langsung dan alokasi ke pesanan tertahan masing-masing jadi izin sendiri, izin kas dipecah, dan pagar lokasi menjadi sifat/izin untuk rekening, kas, opname, Pindah Dana, kwitansi tunai, dan kartu Meja. | 10-IZ-01/02, 09-IZ-02, 09-DP-09, 10-BR-05, 08-IZ-15/16 |
| 8 | Antrean kasir yang berizin: setor, opname, saldo lewat batas, kwitansi tunai, kas kecil, LPJ (konflik 6). Kasir hanya mengeluarkan uang untuk setor dan refund. | 12-DP-02, 09-DP-04 |
| 9 | Non-tunai di kasir (M14) dan belanja kecil dua opsi (M16), beserta kaitannya dengan batas F8 dan LPJ. | 10-BR-11, 10-BR-06, 08-DP-V1 |
| 10 | Rekap tahap 1 dari potret lokasi. Hub Kas & Bank sudah 6 tab, jadi layar baru berupa chip. | 10 §8b-9, 09-BR-01 |
| 11 | Peta dampak: komisi walk-in, plafon kredit walk-in, retur tunai di showroom, Lapor Bayar, titipan per PT, nominal kas & bank, HP sales, Meja Keuangan per lokasi, tutup buku, opname per lokasi. | 10 §8b-10, 08-DP-S3/S4, 11-D-19 |

### c5. Visibilitas nominal (rancangan belum ada)

| No | Isi wajib rancangan | Sumber |
|---|---|---|
| 1 | Izin "nominal" dengan tujuh kelompok (jual, pokok, beli, piutang, hutang, komisi/gaji, laporan), ditambah kelompok kas & bank (M41). Preset = siapa yang hari ini sudah melihat angka itu, jadi hari pertama tidak ada yang berubah. Admin memegang semua kelompok secara eksplisit. | 07 §4, 12-NM-02, 12-DP-07 |
| 2 | Penyamaran di server: angka diganti penanda "••••" dan respons diberi tanda. Satu redaktor menggantikan tiga mekanisme lama; agregator (dasbor, meja, pelacak, kartu, Tanya KN) memakai pembantu yang sama; redaktor dipasang di luar lapisan replay. | 07 §3.2-1/12, 07 §5.2 |
| 3 | Angka dalam satu rantai disamarkan bersama: qty × harga, DPP, PPN, sisa, terbilang, nilai persetujuan. Aturan dasarnya menunggu M36. | 07 §3.2-2, 12-DP-08 |
| 4 | Meja: setiap baris menyebut kelompok nominalnya. Total hanya dikirim bila semua baris terlihat, urut menurut nilai dimatikan, subjudul disusun dari potongan berkelompok, dan pencarian hanya membaca potongan yang terlihat. | 12-NM-01/03/04, 07 §3.2-3/4 |
| 5 | Layar: formatter menghasilkan "Rp ••••". Satu komponen nilai dan total meja dipakai desktop dan HP; pratinjau memakai bagian bersama; nilai kosong tidak tampil sebagai "Rp 0". | 07 §5.4, 12-NM-05/06, 12-CC-03 |
| 6 | Kartu: satu redaktor. K-18 hanya untuk bagian yang tertutup sama sekali. | 12-NM-07 |
| 7 | PDF, ekspor, WA, notifikasi, ringkasan harian, Tanya KN: angka disamarkan sebelum diformat; teks Rupiah disusun per penerima; server menolak penanda yang dikirim balik sebagai nilai. | 07 §5.5–7, 07 §3.2-11, 10 §7 |
| 8 | Editor peran memperingatkan bila izin setujui dipasang tanpa izin lihat nominal (M39). Pratinjau peran menyebut kelompok yang tersamar dan meja yang tampil. | 12-NM-08, 12-SW-07, 12-DP-07 |
| 9 | Penjaga: setiap kolom uang di ekspor dan setiap metrik Rupiah wajib menyebut kelompoknya. Uji peran tersamar dibuat sintetis. | 07 §5.8–9, 12-SW-08 |
| 10 | Komisi: rincian dan HP memakai izin per jenis nominal (harga beli, margin, komisi rekan). | 11-D-39, 11-D-35 |
| 11 | Peta dampak (belum ada). | 08-HL-02, 12-BR-01 |

### c6. Izin

| No | Suntingan / isi paket | Sumber |
|---|---|---|
| 1 | Fase 0: gerbang layar yang memakai nama peran diganti cek izin; ditambah penjaga backend untuk cek nama/kategori peran. Penomoran fase diselaraskan. | 06 §6, 08-KF-13 |
| 2 | Izin "putus sendiri" per aksi menggantikan cek nama Admin, sebagai bagian paket "longgar" (M7). Izin "setujui semua jenjang" menggantikan pengecualian Admin di PO. | 06-P5, 06-P4, 09-IZ-01, 09-BR-03 |
| 3 | Antrean meja disaring di server; pintu meja = salah satu izin antrean di dalamnya; server menulis "boleh putus" dan "boleh pratinjau" per baris; "Buka layar penuh" dicek. | 12-IZ-01/02/04/06, 12-DP-03 |
| 4 | Meja dirakit dari antrean berizin, bukan dari 5 kategori. Notifikasi giliran tidak lagi membuang kategori pengawas. | 06-D1, 12-IZ-05, 12-DP-02 |
| 5 | Alat uji: daftar akun dari registri, menu dari server, daftar maaf berupa data. Alat ini dipindah ke menu server **sebelum** Fase 3. | 12-SW-01…06, 12-DP-06 |
| 6 | Delapan pilihan penyetuju berupa nama peran dipindah ke Aturan Persetujuan; kasus, selisih, dan denda memakai jalur "boleh putus"; Kas & Bank mendapat wadah jenjang dengan bawaan satu jenjang (M44). | 06-P3, 06-F1…F3, 09-IZ-03 |
| 7 | Pecah izin kas dan pembebasnya: kas manual, Pindah Dana, opname, isi ulang, terima tunai langsung, alokasi ke pesanan tertahan, PD untuk orang lain (M44, M9). | 09-IZ-02/04, 10-IZ-01/02 |
| 8 | Satu aturan penyebaran izin baru ke peran kustom, ditulis di `02_STANDAR` §3 (M45). | 09-IZ-06, 08-IZ-07 |
| 9 | Sisa nama peran: notifikasi dikirim ke pemegang izin, label validasi SO berbawaan "manager", pembulatan yang tercatat sebagai Admin, teks "Bukan wewenang meja ini", kalimat "minta admin". | 06-P6/F8, 10-IZ-03/04, 12-IZ-07, 09-IZ-07 |
| 10 | H dianggap tuntas sesudah F1, F3, dan P4 selesai. Aturan "Finance setara Manajer" di kode dihapus di Fase 4. Premis F3 dicatat basi, karena Finance sudah memegang izin pemasok. | 08-KF-14, 06-F5, 08-KF-08 |
| 11 | Butir Fase 2 lain ditarik ke paket yang dibatasinya: H1/H2 ke komisi, W1 (pagar lokasi) ke showroom, S2 ke komisi. | 08 §5.3 |

### c7. Nilai (pengaturan)

| No | Isi paket | Sumber |
|---|---|---|
| 1 | Batch nilai tertanam kecil: pita umur hutang, uang muka, GR/IR, dan stok; ambang kritis 30 hari; cadangan `or N`; jendela meja dan warna umur; jatuh tempo 7 hari di kartu pemasok; masa tenang penagihan; toleransi Rp1 kwitansi otomatis. | 05-A2-1…A2-10, 05-A5-3, 08-NL-07, 09-NL-01, 12-CC-05 |
| 2 | Satu sumber nilai bawaan; sekarang bawaan global dan HR ditulis di dua tempat. | 05-A5-1/A5-2 |
| 3 | Tanggal berlaku: pembaca "nilai pada tanggal X" untuk umum; PPN, BPJS, lembur, dan denda menjadi bertanggal. Saat ini baru 9 dari 490 kunci yang bertanggal. | 05 §D, 05 §E-2, 08-NL-06 |
| 4 | Konvensi kunci baru: setiap kunci menyebut izin, lingkup (global/PT/lokasi), dan bertanggal atau tidak. Keputusan "butuh orang kedua" dipotret di dokumen. | 08-IZ-08, 08 §5.4, 09-NL-04 |
| 5 | Lingkup lokasi (konflik 8, M13). | 10-NL-02 |
| 6 | Nilai kas: toleransi selisih opname, modal kembalian dan batas saldo, batas harian opsional (bawaan mati), satu cara hitung batas PD terbuka, dan jenis kas berdana tetap sebagai pengaturan. | 09-NL-02/03/05/06, 10-NL-03/04 |
| 7 | Nilai komisi: tarif berversi; kunci bertanggal untuk pita, ambang, insentif, penalti, dan jenis uang; tarif seed 2.500 diganti contoh 150/600. | 05 §E-3, 11-D-40, 05-A1-2, 11-D-46 |
| 8 | Dicatat untuk keputusan pelaksana bersama Bapak: batas sisa makloon 95% (bawaan), dasar denda 30 hari (bila diubah, seluruh denda bergeser), strategi komisi arsip dihapus atau dijadikan tabel. | 05-A4-1, 05-A2-6, 05-A1-1, 11-D-47 |

## (d) Urutan paket yang diperbaiki (sisipan paket N1–N16 di bagian (e))

Syarat untuk setiap paket mulai langkah 3:
- memuat Peta dampak;
- wewenang dari izin, tanpa nama peran;
- kunci baru mengikuti konvensi langkah 4;
- sesudah langkah 5, setiap isian uang baru terdaftar di redaktor nominal.

| # | Langkah | Isi | Bergantung | Alasan |
|---|---|---|---|---|
| 0 | **Tindakan pemilik tanpa kode** | (1) Jawab §M, mulai dari 10 yang **(penting)**. (2) Konfirmasi tafsiran "longgar" (M7) dan arti "K: ya" (M46). (3) Jadwal cadangan + uji pulih (K2) dan kueri PK-03 (K1). (4) Angka batas & tenggat titipan D1 per PT. (5) Tanggal B2–B4 per PT sesudah rekonsiliasi bersih. (6) Cek satuan dan kategori master (woven = yard, printing yard/kg). (7) Daftar tarif toko G17. (8) Bila mau, isi tarif kategori 150/600 sekarang (hanya berlaku untuk pesanan baru). | — | Prasyarat setiap `--apply` dan beberapa paket (08 §5.6, 08 (b)0, 03 P0). |
| 1 | **Perbaikan cepat cacat berjalan** | 12-CC-01, 07-G1…G4, 12-NM-03, 09-CC-01, 10-CC-01, 09-CC-02 (pilihan akun), 12-IZ-03, 12-CC-02/03, dan butir rendah. Sesudah itu baru bawaan titipan D1 (10-NL-01), memakai angka dari langkah 0 + kueri VPS. | 0 (angka D1) | Kebocoran dan uang salah terjadi setiap hari, dan perbaikannya kecil. G1–G4 ditutup dulu dengan izin yang sudah ada, lalu dipindah ke redaktor di langkah 16. 10-CC-01 wajib mendahului 10-NL-01. |
| 2 | **Perbaikan yang butuh keputusan** | 2a "pesanan berubah ↔ instruksi bayar": 10-CC-02, DP-05, DP-06 (M4). 2b komisi KB-0 + penanggung jawab tagih: 11-D-26/27/05/09/19/15/16/01/31/08, 08-DP-C5, 10-DP-02/03 (M2, M26, M28, M29, M31–M33), dengan banding mesin + STOP & ASK. | 0, jawaban M | Uang salah yang sedang berjalan, tetapi perbaikannya mengubah angka hari ini. Satu aturan pemilik pesanan dipakai komisi dan piutang (konflik 9). |
| 3 | **Fondasi izin** | 3a Fase 0. 3b izin "putus sendiri" + paket "longgar" (isian VPS = STOP & ASK). 3c antrean meja disaring server, pintu meja dari izin, "boleh putus/pratinjau" per baris, cek "Buka layar penuh". 3d alat uji peran (SW-01…06), lalu uji peran sintetis (SW-08). 3e meja dirakit dari izin (06-D1). | 0 (M7, M43) | Aturan empat mata dan pintu meja menahan VB, UMP, D3, dan showroom. Alat uji diperbaiki dulu supaya paket berikutnya tidak "hijau palsu". |
| 4 | **Fondasi pengaturan** | 4a batch nilai tertanam (c7-1). 4b satu sumber nilai bawaan. 4c konvensi kunci + potret keputusan. 4d tanggal berlaku umum: PPN, BPJS, denda. 4e lingkup lokasi sesudah M13. | — (4e: M13) | VB-2 butuh umur hutang dan PPN per tanggal; komisi butuh nilai bertanggal; showroom butuh lingkup lokasi (08 §5.4, 10-NL-02). |
| 5 | **Inti visibilitas nominal** | Izin, katalog, dan pemberian awal (tanpa perubahan perilaku); redaktor server; formatter "Rp ••••"; kelompok per baris meja; Admin eksplisit. Lalu gelombang harga jual SO untuk Admin Sales (07 §5.1 gelombang 0–1). | 3c, M36 | Permintaan langsung Bapak. Paket berikutnya langsung memakai redaktor, tidak menambah mekanisme keempat (12-NM-07). |
| 6 | **Kartu Bagian 1** | RK1 final + c1 butir 1–5. | 5, M2 | Hanya membaca, dan rencananya siap. Menunggu langkah 5 supaya kolom uang langsung tampil "Rp ••••". |
| 7 | **Kartu Bagian 2** | Posisi bersih, rekening koran gabungan, pemeta pihak, Terima titipan, satu kartu pemasok, dan buku titipan per PT bila M1 = ya. | 6, M1 | Kartu pemasok ini dipakai VB (konflik 1); P1 menentukan buku titipan (10-DP-01). |
| 8 | **Paket kecil sisa jawaban** | D2 (kelebihan jadi titipan, bendera sama dengan E6), D3 (empat mata Lapor Bayar, ikut 3b), D6 (satu antrean harga khusus), B5 (layar penetapan kas lama), B12 (jalan menu dari Akuntansi). | 3b, 7 | Kecil. B5 prasyarat showroom (09-DP-01); D2 memakai bendera E6. |
| 9 | **Vendor biaya VB-1 + VB-2** | Jenis vendor, tagihan biaya, Hutang Biaya, antrean tagihan biaya, dan suntingan c2. | 3, 4a, 4d, 7, M17 | Akun dan jenis hutang harus ada sebelum UMP dan E8. |
| 10 | **Uang muka satu paket** | E7 + VB-4 + F8. | 9 | Satu dokumen dan satu pembantu akun (konflik 2). |
| 11 | **VB-3 templat berulang + tutup buku** | Templat tagihan & jurnal, ditambah butir tutup buku: B10 (PKK menunggu), opname menunggu, titipan belum disetor, hutang cocok (09-BR-05). | 9, M23 | Masalah periode tutup (08-DP-V3, 09-DP-06). |
| 12 | **Kartu Bagian 4 (E8)** | ID pihak pada jurnal baru dan cek harian. `--apply` untuk jurnal lama hanya sesudah K2 dan izin tertulis. | 9, 10, 0 (M11, M46) | Kunci pihak sudah lengkap sejak awal (08-KF-05). |
| 13 | **Komisi KB-1 + KB-2** | KB-1: jenjang selisih & harga beli, sebelum PPN, pita bertanggal. KB-2: lapisan bulanan, co-sales, pembekuan hasil, slip berkomponen. | 2b, 4d, M27, M30, M34 | Aturan baru dibangun di atas sumber kebenaran yang sudah benar. |
| 14 | **Showroom** | Rancangan c4, pagar lokasi (W1), izin kas yang dipecah, antrean kasir, lokasi jual, C6, jual langsung. | 3e, 4e, 5, 7, 8 (B5), 2b, pindah saldo per PT (0) | Jawaban C sudah lengkap, tetapi bertumpu pada banyak fondasi. Boleh berjalan sejajar dengan langkah 13 (08 §5.5). |
| 15 | **Komisi KB-3, KB-4, KB-5** | Tarif toko bertanggal (+sales) sesudah G17; atribusi lanjutan (ubah tim, sales keluar, OD, sample, antar-PT); penyelesaian. | 13, M35 | KB-3 tertahan oleh daftar G17. |
| 16 | **Visibilitas nominal lanjutan** | Harga pokok dipindah ke registri (menggantikan tambalan G1–G2), harga beli + G3, piutang/hutang, komisi/gaji dan laporan, notifikasi/WA terstruktur, penjaga penuh. | 5 | Hanya untuk layar lama; layar baru sudah terdaftar sejak langkah 5. |
| 17 | **Izin sisa** | Fase 1 (penyetuju, "boleh putus" untuk kasus/selisih/denda, notifikasi ke pemegang izin), sisa Fase 2, Fase 3 (menu penuh berbasis izin, sesudah alat uji pindah ke menu server), Fase 4 (hapus "Finance setara Manajer"). | 3 | Paketnya besar dan tidak menahan paket uang (08 #12). |

Perbedaan dengan urutan yang diusulkan laporan, dan yang dipilih:

| Titik | Usulan laporan | Dipilih | Alasan |
|---|---|---|---|
| Kartu Bagian 1 | 08: paling awal, karena hanya membaca | Langkah 6, sesudah inti nominal | Bila lebih dulu, kartu menambah mekanisme penyembunyian keempat dan kolomnya hilang, bukan "••••", sehingga harus dikerjakan ulang (12-NM-07). Bukti izinnya juga tidak tertangkap sapuan (12-DP-04). Bila Bapak ingin kartu lebih cepat, Bagian 1 boleh rilis dengan bendera sementara RK1 lalu dipindah ke redaktor di langkah 16. Biayanya satu tambalan kecil. |
| Cacat berjalan | 08 tidak menempatkannya, karena ditulis sebelum 09–12. 09, 10, dan 12 menaruhnya di depan. | Langkah 1 (cepat) dan 2 (butuh keputusan) | Uang salah dan kebocoran terjadi setiap hari. |
| Komisi | 08: sesudah VB dan E8 (#9–10). 11: KB-0 pertama di paket komisi. | KB-0 di langkah 2b; KB-1/KB-2 di langkah 13 | KB-0 adalah perbaikan cacat (komisi ganda, uang yang bukan bayaran). Aturan baru menunggu fondasi bertanggal. |
| Penanggung jawab tagih | 10: paket sendiri bersama titipan per PT. 11: atribusi di KB-0. | Masuk KB-0 (2b); titipan per PT di Kartu Bagian 2 | Satu aturan pemilik pesanan untuk komisi dan piutang (konflik 9). Titipan per PT memang bagian buku pembantu kartu. |
| Instruksi bayar | 10: urutan kedua. 08: tidak ada. | Langkah 2a | Cacat 10-CC-02 sedang berjalan; jawaban M4 dibutuhkan dulu. |
| D2, D3, D6 | 08: #8, sesudah E8. 10: sebelum showroom. | Langkah 8, sesudah Kartu Bagian 2 | D2 memakai bendera E6, D3 ikut 3b, dan B5 prasyarat showroom. |
| Fondasi izin | 08: #2 (Fase 0, P5, nominal, konvensi). 12 menambah saring antrean dan alat uji. | Langkah 3 (3a–3e); Fase 1–4 sisa di langkah 17 | Sesuai 08 §5.3: yang didahulukan hanya fondasi yang menahan paket uang. |
| Showroom | 08: boleh sejajar atau lebih dulu dari komisi. 10: sesudah paket kecil. 09: menuntut urutan per PT. | Langkah 14, sejajar dengan 13 | Jawaban sudah lengkap, tetapi showroom butuh 3e, 4e, 5, 7, dan 8, serta pindah saldo per PT. |
| Butir tutup buku | 08: B10 di VB-3. 09: lima butir (BR-05). | Semua butir di langkah 11 | Satu kali menyentuh daftar periksa tutup buku. |
| DPT §L | Tertinggal (08-KF-07) | Diganti tabel ini | §L belum memuat E8, izin, nilai, D1–D6, maupun B5/B10/B12. |

## (e) Sisipan paket N1–N16 (laporan 13–16, 29 Nov)

Kebutuhan baru pemilik N1–N16 (`docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md` §N) ditelusuri di laporan 13–16.
Pertanyaannya digabung di daftar keputusan §O. Syarat §(d) berlaku untuk semua paket di bawah.

**Cacat berjalan baru (masuk langkah 1, tanpa keputusan baru):**

| Kode | Cacat | Sumber |
|---|---|---|
| FIX-14 | Kas manual keluar kategori "Setoran Modal" dibukukan sebagai beban 6-4000, bukan prive | 14-KK-03 |
| MK-0 | Tagihan jasa makloon "menunggu faktur" bisa dibatalkan tanpa membalik GR/IR (saldo GR/IR SPK macet, hutang tidak pernah lahir) | 15 N9-01 |
| MK-0 | Estimasi hasil akhir makloon tidak diteruskan ke langkah sesudahnya; SPK "Sebagian" hilang dari "barang akan datang" | 15 N10-01, N10-02 |
| MK-0 | Rumus mundur rute tanpa konversi satuan (1 kg benang dihitung 1 yard) | 15 N12-02 |
| N2-a | Meja Saya sales memakai definisi pemilik yang lain (co-sales hilang); parameter urut diabaikan di daftar retur & pesanan | 13 §2.2–2.3 |
| PY-07a | Galat mesin komisi saat membuat slip ditelan → komisi slip jadi 0 tanpa tanda (`hr_payroll_service.py:360-361`). Perbaikan: slip ditandai dan tidak bisa difinalkan. Bagian "hanya kategori peran sales" tetap di 2b/13 | 14-PY-07 |

Butir 14-RB-04 (setor PPN/PPh lewat kas manual jatuh ke beban 6-4000) juga uang salah, tetapi perbaikannya dokumen baru
(TAX-S); tempatnya bergantung pada jawaban O5-3.

**Tempat paket N di urutan §(d):**

| Langkah §(d) | Paket N yang disisipkan | Laporan |
|---|---|---|
| 0 | Jawaban §O; kueri data makloon (tahap, kain dasar); pembuat rute awal `--dry-run`; MD cek GSM/lebar (O12-3) | 15 §7 |
| 1 | FIX-14, MK-0, N2-a, PY-07a; TAX-S bila O5-3 = "sekarang" | 13, 14, 15 |
| 2b (KB-0) | N1-a: satu angka capaian untuk HP, beranda, dan kartu; kartu tahunan | 13 §7 |
| 4a / 4d | 0,95 makloon → pengaturan; BPJS bertanggal + satu sumber bawaan HR | 14 §6, 15 §7 |
| 6 sesudahnya | N2-b: layar "Penjualan Saya" (status, retur, outstanding SO/pelanggan) | 13 §7 |
| 8 | N3-a (inventaris jenis dokumen + uji penjaga registri); **SJ-1** cetakan per muatan dan **SJ-2** muatan sebagai satuan (boleh dimajukan begitu O13-1…O13-4 dijawab, tidak bergantung fondasi); RB-1 (catat dari mutasi) dan AT-1 (metode penyusutan) sejajar | 13, 14, 16 |
| 8b (baru, sejajar 9) | MK-3 rantai artikel teratur (kain dasar, SPK ikut rute, izin menyimpang) | 15 |
| 9 sesudahnya + 4e | AT-2 aset dari tagihan pemasok, lokasi aset | 14 |
| 10 sesudahnya | KK-1 pengeluaran kas kecil + reimbursement → BK-1 Bukti Kas Keluar/Masuk (N3-b) → RB-2; uang muka mitra makloon masuk paket uang muka 10 | 14, 15 |
| 11 | MK-1 rekonsiliasi WIP makloon + akun kontrol 1-1350/2-1150; butir tutup buku dari 14 | 14, 15 |
| 11b (baru) | MK-2 selisih faktur jasa, susut abnormal, kiriman sebagian (jalur uang; akun baru = STOP & ASK) | 15 |
| 7 sesudahnya + SJ-1 | SJ-5 faktur memuat daftar SJ, SJ dibuka dari kartu pelanggan | 16 |
| 13 | N1-b kartu "Capaian & Estimasi Saya" (meter per kelompok, revenue, penalti, porsi co-sales) | 13 |
| 13 sesudahnya | PY-6a slip berkomponen komisi → PY-6b aturan gaji bersyarat, THR, kasbon; SJ-4 terima/tolak per roll + nota kredit (koreksi komisi memakai KB-2) | 14, 16 |
| sejajar 13/14 | MK-4 pemantauan makloon (tenggat, peringatan, catatan progres, tampilan rantai) | 15 |
| sebelum 14 | KK-1 dan BK-1 wajib selesai (showroom butuh belanja kecil dan bukti kas kasir) | 14 |
| 3e sesudahnya, sejajar 9–12 | N5-1 tugas manual + berulang; N5-2 pemicu terbatas sesudah 14 | 13 |
| 14 sesudahnya, sejajar 15 | MK-5 perkiraan hasil jadi dari stok + WIP | 15 |
| 16 sesudahnya | N4 laporan margin bertelusur (pelanggan → kategori → SKU) dengan definisi biaya seragam | 13 |
| 17 | N3-c pensiun mesin `document_templates`, slip gaji & rekening koran ke Desainer | 13 |
| ditahan | SJ-3 cek muat RFID per truk (STOP & ASK gate RFID); AT-3 buku fiskal bersama TX-T3 | 14, 16 |

Keputusan pelaksana: SJ-1/SJ-2 diletakkan di langkah 8 karena tidak menyentuh uang maupun nominal (SJ baru tidak memuat
harga); bila pemilik ingin lebih cepat, keduanya bisa dikerjakan segera sesudah langkah 1. PY-07a dipisah dari 14-PY-07
karena komisi yang diam-diam menjadi 0 adalah uang salah yang berjalan, sedangkan penerima komisi dari izin butuh 2b.
