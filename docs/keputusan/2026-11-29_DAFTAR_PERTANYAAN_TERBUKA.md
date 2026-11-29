# Daftar pertanyaan & pembahasan terbuka — 29 Nov 2026

Semua yang masih menunggu jawaban pemilik, per domain. Gabungan dari:
- laporan paket yang sudah selesai: Lapor Bayar, Kwitansi otomatis (F1), Kas & Bank 1–4, Meja gelombang 2–3;
- daftar keputusan 25 Nov (`2026-11-25_DAFTAR_KEPUTUSAN_TERBUKA.md`);
- penelusuran 29 Nov (`docs/audit/permintaan-pemilik-2026-11-29/`).

Jawab per nomor: "setuju", "tidak", atau nilai lain. Contoh: "semua setuju kecuali K3 = per PT". Rekomendasi = usul
pelaksana; pemilik yang memutuskan.

## Jawaban pemilik — 29 Nov 2026

- **A:** ya. A1 dijalankan: `main` = `5496688` (Kas & Bank 3, Kas & Bank 4, Meja gelombang 3).
- **B:** pemilik minta dijelaskan dulu use case-nya. Penjelasannya ada di percakapan; jawaban menyusul.
- **C1:** showroom milik **satu PT saja**. Rekening kas kasir dan kas kecil showroom dibuat otomatis, atau bisa ditautkan ke
  showroom saat rekening ditambah.
- **C2:** barang bisa diambil langsung di showroom, dari gudang di lokasi lain, lewat pesanan tertunda, atau lewat
  transfer antar-PT. Semuanya sama, tanpa perbedaan aturan.
- **C3:** uang dipegang kasir.
- **C4:** satu kas kecil.
- **C5:** belanja kecil yang barangnya bisa diambil langsung di showroom. Tafsirannya masih dikonfirmasi.
- **C6:** setuju; pelaksana diminta menyusun solusi lengkap dengan beberapa opsi.
- **C7:** rekap saja dulu.
- **C8:** ya.
- **D1:** semua PT bisa menerima tunai di lapangan. Tidak ada PT yang dilarang; semua memakai "titipan sampai disetor".
- **D2–D7:** ya.
- **E:** ya semua. **F:** ya semua.
- **G1:** harga beli awal = daftar harga beli rata-rata. Sesudah ada pembelian nyata atau produksi, dipakai HPP rata-rata
  nyata.
- **G2:** harga beli pasti ada. Transaksi nyata akan memunculkan harga beli.
- **G3, G4, G7, G8, G11, G17:** perlu diklarifikasi dulu.
- **G5:** jual rugi tidak mendapat komisi per yard/kg, tetapi tetap mendapat komisi omzet dan pencairan.
- **G6:** ya. **G9:** ya.
- **G10:** omzet = total penjualan, yaitu nilai SO saat pesanan dibuat. Revenue = bagian omzet yang sudah dibayar klien.
- **G12:** ya. "Hangus" = seluruh komisi bulan itu. Potongan **tidak** dibawa ke bulan berikutnya. 800 jt–1,2 M normal.
- **G13:** aturan 10 toko baru **dilewati** (tidak dipakai).
- **G14:** dihitung per sales per PT.
- **G15:** ya. **G16:** ya. **G18:** ya. **G21:** ya.
- **G19:** harga khusus memakai mekanisme special price yang sudah ada, termasuk penyetujunya. Tidak ada perubahan.
- **G20:** tidak perlu. Sesudah berjalan, harga jual dibandingkan dengan HPP.
- **H:** pemilik minta dijelaskan konteksnya.
- **I:** ya. **J:** ya. **K:** ya.

### Jawaban pemilik — lanjutan 29 Nov

- **B:** setuju semua, dengan catatan **aturan keamanan dibuat lebih longgar dulu**. Peran dan izin semuanya bisa
  dikonfigurasi. Tafsiran pelaksana:
  - empat mata (orang kedua) tetap ada, tetapi Admin boleh menyetujui buatannya sendiri secara bawaan;
  - batas dan daftar aksi bisa diatur di Pusat Pengaturan;
  - B2–B4 dijalankan awal bulan.
- **H:** tidak ada perubahan bawaan. Peran (siapa yang boleh menyetujui pembatalan, siapa yang boleh menetapkan sales)
  diatur sendiri lewat Pusat Pengaturan › Peran.
- **C5:** betul. Ada dua sisi:
  - (1) penjualan kecil di showroom, dibayar tunai, barang langsung dibawa;
  - (2) pembelian/pengeluaran kecil showroom dari kas kecil.
- **C6:** sesuai saran: setor harian + peringatan batas saldo + modal kembalian tetap. Opsi kirim ke pusat tetap tersedia.
  Angkanya dijadikan pengaturan.
- **G3/G4:** ya, tetapi jenjangnya **bisa dikonfigurasi**.
- **G7/G8:** sales luar **dilewati dulu**; fokus sales dalam.
- **G11 (contoh pemilik):**
  - Penjualan sebulan:
    - woven 100.000 yard × Rp20.000 = 2 M;
    - knitting 20.000 kg × Rp50.000 = 1 M;
    - total omzet 3 M.
  - Pembayaran bulan itu: DP 50% (1,5 M) + pelunasan piutang bulan lalu (1,5 M) = revenue 3 M.
  - Hitungan komisi:
    - (1) komisi omzet: 100.000 × 150 = 15 jt, ditambah 20.000 × 600 = 12 jt, total 27 jt;
    - (2) komisi tambahan: woven 2 M → 50 × 100.000 = 5 jt; knitting 1 M < 1,5 M → 0;
    - (3) insentif bulanan: revenue 3 M (≥ 2,2 M) → 3 jt.
- **Printing:** bisa yard dan bisa kg. Master data perlu dicek.

### Prinsip pemilik — akses & izin sepenuhnya bisa diatur (29 Nov)

> "Soal akses dan izin itu saya ingin sepenuhnya bisa benar-benar dikontrol dan dicustom, jadi sudah stop asumsi ini role
> siapa dan ini autoritas siapa, karena semuanya saya ingin bisa benar-benar di custom role."

Akibat untuk semua pekerjaan berikutnya:

1. **Wewenang hanya dari izin.** Tidak ada kode yang memeriksa nama atau kategori peran (admin, manager, finance, sales,
   MD, sopir, desainer) untuk mengizinkan, melarang, atau membebaskan sesuatu.
2. **Pembebasan dan pengecualian juga berupa izin atau pengaturan, bukan nama peran.** Contohnya: boleh menyetujui
   buatan sendiri, bebas batas nominal, melihat harga pokok, jenjang persetujuan.
3. **Peran bawaan hanyalah titik awal yang bisa diubah.** Isinya hanya paket izin awal, dan semuanya bisa diubah dari
   Pusat Pengaturan.
4. **Rancangan yang menyebut "Finance mengelola / MD tidak", "Admin otomatis", dan sejenisnya dibaca sebagai izin
   bawaan peran itu, bukan aturan kode.** Ini berlaku untuk rancangan kartu pihak, vendor biaya, dan paket berikutnya.
5. **Sisa kode lama yang masih bergantung pada nama peran diaudit, lalu dipindah ke izin atau pengaturan.** Hasil
   auditnya menyusul.

### Prinsip pemilik — aturan bisnis sepenuhnya bisa dikonfigurasi (29 Nov)

> "Konfigurasi rule bisnis juga saya ingin benar-benar bisa dikonfigurasi karena ini bisa berubah-ubah, jadi seperti
> contoh komisi ini nilainya jangan ada yang di hardcode."

Akibat untuk semua pekerjaan berikutnya:

1. **Setiap nilai aturan bisnis adalah pengaturan, bukan angka di kode.** Termasuk:
   - tarif;
   - jenjang (selisih/margin yard & kg);
   - ambang omzet/revenue;
   - komisi tambahan;
   - insentif;
   - penalti;
   - batas nominal persetujuan;
   - modal kembalian & batas saldo kasir;
   - tenggat;
   - persentase.
2. **Aturan yang berubah dari waktu ke waktu memakai tanggal berlaku**, misalnya komisi atau tarif khusus toko.
   Perubahan hanya berlaku sejak tanggal itu; bulan yang sudah final tidak berubah.
3. **Nilai bawaan hanyalah isian awal** yang bisa diubah dari Pusat Pengaturan, per PT bila relevan.
4. **Sisa angka yang masih tertanam di kode lama diaudit, lalu dipindah ke pengaturan.** Hasil auditnya menyusul.

### Prinsip pemilik — setiap perubahan wajib menelusuri dampak lintas fitur (29 Nov)

> "Banyak yang harus anda telusuri. Contoh soal komisi dengan rules baru seperti ini, bagaimana jika ini adalah co-sales
> dalam SO ini? Ini kan gap jika pekerjaan soal sales selesai namun fitur ini tidak ikut di-update, jadi cacat fitur."

Akibat untuk semua pekerjaan berikutnya:

1. **Setiap rancangan memuat "Peta dampak" sebelum dibangun.** Isinya: semua fitur dan data yang menyentuh domain yang
   diubah, status tiap fitur (ikut berubah / cukup diverifikasi / tidak terdampak), perubahan yang diperlukan, dan uji
   yang membuktikannya. Contoh untuk komisi: co-sales, pindah sales, batal/retur, harga khusus, pembayaran, pembekuan
   bulan, gaji, laporan, HP, visibilitas nominal.
2. **Fitur yang "ikut berubah" dikerjakan dalam paket yang sama**, atau paket itu tidak dinyatakan selesai.
3. **Tinjauan akhir paket memeriksa peta dampak**, bukan hanya diff kode.

## A. Penggabungan & VPS

| No | Pertanyaan | Rekomendasi | Catatan |
|---|---|---|---|
| A1 | Gabung ke `main`: Kas & Bank 3, Kas & Bank 4, Meja gelombang 3? | **Ya** | Uji penuh lulus; gate 0 pelanggaran baru. Perintah VPS sudah dikirim (2 kueri baca-saja + `deploy/update.sh`). |
| A2 | Sesudah pembaruan, pemegang PD yang masih punya PD terbuka tidak bisa mengajukan PD baru sampai LPJ selesai? | **Ya** (keputusan C7) | Kueri `cek_kas4_vps.js` butir 3 menyebut siapa saja. |

## B. Kas & Bank

| No | Pertanyaan | Rekomendasi | Catatan |
|---|---|---|---|
| B1 | Kode akun baru: `1-1100-01` dst. (akun per rekening), `1-1105` Kas Kasir, `1-1290` Piutang Karyawan – Kekurangan Kas, `6-9200` Selisih Kas, `1-1410` Uang Muka Pemasok? | **Setuju** | Bisa diganti ke penomoran akuntan lewat Pemetaan Akun per PT. |
| B2 | Kapan tiap PT pindah ke akun per rekening? | **Awal bulan**, sesudah rekonsiliasi bulan lalu bersih | Dijalankan Finance di layar sesudah Bapak menyebut tanggal per PT. |
| B3 | Kapan rekening kasir dibuat di PT nyata, lalu saldo tunai pelanggan dipindah? | **Bersamaan dengan B2** | |
| B4 | Kapan pindah saldo uang muka pemasok per PT? | **Bersamaan dengan B2** | Penahan per PT terlihat di kueri `cek_kas4_vps.js` butir 5–6. |
| B5 | Kas lama tanpa rekening di PT yang sudah punya dua rekening sejenis: ditetapkan ke rekening mana? | Finance memilih per PT. **Saya buatkan layar penetapan kecil** | Sampai ditetapkan, opname/isi ulang jenis itu di PT tersebut tertahan. |
| B6 | Refund retur tunai dari rekening kasir di PT yang belum pindah (mode lama) tetap ditolak? | **Ya**, sampai PT itu pindah (B2) | Agar PT lain tidak melihat pilihan baru. |
| B7 | Refund uang muka pemasok lewat kasus dibatasi ke PT asal uang muka? | **Ya** | |
| B8 | Kas keluar di atas batas dan selisih opname selalu butuh orang kedua, **termasuk Admin**? | **Ya** | PT dengan satu pemegang izin: naikkan batas per PT atau tambah orang kedua. |
| B9 | Batas Rp1.000.000 sama untuk semua PT (bisa diubah per PT)? | **Ya** | |
| B10 | Pengajuan kas keluar yang masih menunggu ditampilkan di daftar periksa tutup buku? | **Ya**, saya tambahkan | |
| B11 | Daftar "admin tetap dua orang" yang sudah tersimpan di VPS ditambah aksi "Pindah saldo uang muka pemasok"? | **Ya** | Kueri `cek_kas4_vps.js` butir 7. |
| B12 | Peran kustom ber-Akuntansi tanpa Kas & Bank tidak sampai ke tab "Akun per rekening" — beri jalan dari menu Akuntansi? | **Ya** | |
| B13 | Biaya transfer bank dicatat di kolom biaya Pindah Dana / Rekonsiliasi, bukan kategori kas manual? | **Ya** (informasi) | |

## C. Showroom & kas per lokasi (permintaan 29 Nov)

Kondisi sekarang:
- Lokasi (Rancamalang, Soreang, Jakarta) sudah ada, dan gudang menempel ke lokasi.
- Rekening Kas Kasir dan Kas Kecil sudah bisa diberi lokasi. Tetapi transaksi kas, kwitansi, opname, dan PD belum mencatat
  lokasi, dan kasir dipilih per PT, bukan menurut lokasi penjualan.
- Belum ada jenis "showroom", jalur beli tunai, maupun laporan per lokasi.

| No | Pertanyaan | Rekomendasi | Catatan |
|---|---|---|---|
| C1 | Showroom (Soreang, Jakarta) milik satu PT atau dipakai beberapa PT? | **Bisa beberapa PT**; kas dan stok tetap per PT, seperti gudang sekarang | |
| C2 | Barang yang dijual di showroom diambil dari gudang di lokasi yang sama? Atau ada stok pajangan terpisah? | **Dari gudang lokasi yang sama** (showroom = zona di gudang itu) | Apakah showroom juga memotong kain di tempat? |
| C3 | Siapa memegang uang di showroom: kasir tetap atau sales yang menjual? | **Kasir tetap**, satu rekening Kas Kasir per showroom per PT | Kwitansi tunai otomatis masuk ke kasir di lokasi penjualan. |
| C4 | Di Soreang, kas kecil showroom dan kas kecil gudang satu atau dua? | **Satu** (aturan sekarang: satu kas kecil per lokasi per PT) | Bila harus dua, lokasi Soreang dipecah: "Showroom Soreang" dan "Gudang Soreang". |
| C5 | "Beli cash" maksudnya yang mana? (a) belanja kecil operasional; (b) beli bahan/barang dagangan tunai di tempat pemasok, stok langsung masuk lokasi; (c) pelunasan PO dengan tunai | (a) sudah ada (kas kecil/LPJ). **(b) dibuat sebagai "Beli tunai"** = PO cepat + terima + bayar tunai dari kas lokasi dalam satu layar | |
| C6 | Setor tunai showroom ke bank: kapan, ke rekening mana, siapa yang menghitung? | **Setor harian** ke rekening bank PT lewat Pindah Dana; opname kasir harian; selisih disetujui orang kedua | |
| C7 | Laporan per lokasi sampai laba-rugi, atau cukup rekap kas & penjualan? | **Tahap 1: rekap kas & penjualan per lokasi**; laba-rugi per lokasi nanti | Laba-rugi per lokasi butuh dimensi lokasi di jurnal. |
| C8 | Kasir hanya melihat kas lokasinya sendiri? Pimpinan melihat semua lokasi? | **Ya**, lewat izin lokasi kerja | |

## D. Piutang & penerimaan

| No | Pertanyaan | Rekomendasi | Catatan |
|---|---|---|---|
| D1 | **C4** (25 Nov): PT mana yang memang menerima tunai di lapangan? | — sebutkan PT-nya | Sebelum dijawab, larangan sales mencatat tunai belum dipasang. |
| D2 | Tombol "Terima + kelebihan jadi titipan" di Lapor Bayar? | **Ya** | Sekarang laporan yang melebihi sisa ditolak, dan kelebihan dicatat manual. |
| D3 | Larang satu orang melapor bayar sekaligus menerima laporannya sendiri (empat mata)? | **Ya** | Finance sekarang memegang keduanya. |
| D4 | Kasus sempit NET30 + bayar penuh sebelum kirim: dua instruksi bayar untuk satu pesanan — ditunda? | **Tunda** ke paket aturan status kode bayar (PM-T3) | Jarang terjadi. |
| D5 | Kamera HP untuk bukti Lapor Bayar perlu dicoba di HP sungguhan | — tim mencoba | |
| D6 | SO dengan langkah harga khusus muncul di dua antrean Meja Saya ("SO menunggu ACC" & "Harga khusus") — disatukan? | **Ya**, tampil di satu tempat | |
| D7 | Transfer kembar hari yang sama (pelanggan sungguh bayar dua kali) jadi kartu "Mungkin impor ganda" dan dicatat manual? | **Ya** (informasi) | |

## E. Kartu pelanggan & pemasok (permintaan 25 & 29 Nov)

Kondisi sekarang:
- **Kartu pelanggan:**
  - belum punya daftar SJ;
  - SO hanya ada di "Riwayat Lain", tanpa barang, maksimal 100;
  - tagihan hanya yang terbuka (50);
  - rekening koran bawaannya bulan ini.
- **Kartu pemasok:** sudah memuat riwayat (tagihan, PO, retur, kontrabon) dan datanya sudah membawa barang; tinggal
  ditampilkan.
- **Pop-up:** 896 px.

| No | Pertanyaan | Rekomendasi | Catatan |
|---|---|---|---|
| E1 | Pop-up kartu dibuat lebar penuh (±1.400 px)? | **Ya** | |
| E2 | Daftar SO & SJ di kartu pelanggan, barang (nama, qty, harga) langsung tampil di baris tanpa klik? | **Ya** | SJ per pelanggan butuh tambahan di server. |
| E3 | Riwayat: semua status (lunas/selesai) ikut, dengan saring "Semua / Terbuka" dan halaman berikutnya? SO dibatalkan/draf ikut? | **Ya**; dibatalkan/draf hanya bila saring "Semua" | |
| E4 | Kartu pemasok: barang tampil di baris PO/tagihan/retur + daftar penerimaan barang (GRN)? | **Ya** | |
| E5 | Ringkasan **posisi bersih** di kepala kartu (piutang − titipan; hutang − uang muka) + rekening koran gabungan (pelanggan: piutang+titipan; pemasok: hutang+uang muka)? | **Ya** | Bagian I keputusan 25 Nov. |
| E6 | Tombol "Terima deposit" di kartu pelanggan? | **Ya** | Deposit tanpa SO sudah bisa lewat kwitansi; tombolnya belum ada. |
| E7 | Uang muka ke pemasok **tanpa** PO/tagihan, dengan persetujuan, dipotong otomatis saat bayar tagihan berikutnya? | **Ya** | |
| E8 | ID pihak wajib di setiap baris jurnal akun kontrol + cek harian Σ buku pembantu = saldo akun; isi ID pihak di jurnal **lama** (data nyata) — izin menjalankan? | **Ya**, sesudah kueri cek baca-saja Bapak lihat | Nominal tidak berubah. |

## F. Vendor non-produk, tagihan biaya tanpa PO (F4), jurnal berulang (F2)

Kondisi sekarang:
- Master pemasok tanpa jenis; pabrik, makloon, dan vendor kampanye bercampur.
- Tagihan wajib PO; hanya tagihan kampanye yang boleh tanpa PO.
- Hutang hanya satu akun (2-1100).
- Biaya ATK/listrik/sewa lewat kas keluar/LPJ, tanpa nama vendor dan tanpa saldo hutang.
- Finance hanya bisa melihat pemasok.

| No | Pertanyaan | Rekomendasi | Catatan |
|---|---|---|---|
| F1 | Hutang vendor non-produk dipisah di **buku besar** (akun baru "Hutang Biaya") atau cukup di daftar/kartu? | **Akun terpisah** | Neraca menunjukkan hutang pabrik vs hutang biaya. |
| F2 | Satu master pemasok dengan jenis "Produk / Non-produk", atau master terpisah? | **Satu master berjenis**; menu vendor non-produk di Keuangan | Lebih sedikit layar berubah. |
| F3 | Finance membuat & mengubah vendor non-produk dan membuat tagihan biaya; MD tidak? | **Ya** | Membalik catatan izin lama E8.1b. |
| F4 | Vendor non-produk dipakai bersama semua PT, atau per PT? | **Bersama grup**; tagihannya per PT | |
| F5 | Perlu "piutang/deposit ke vendor" (jaminan sewa, refund, uang muka jasa)? | **Ya**, akun terpisah dari uang muka pemasok produk | |
| F6 | Batas persetujuan orang kedua untuk tagihan biaya? | **Rp1.000.000**; pembuat ≠ penyetuju | Sama dengan kas keluar manual. |
| F7 | Tagihan/jurnal berulang (sewa, listrik, akrual): lahir **draf** tiap bulan lalu disetujui (keputusan F2)? Berhenti di akhir kontrak; nominal bisa diubah sebelum disetujui? | **Ya** | |
| F8 | Sesudah tagihan biaya ada, kas manual kategori Operasional/Lain dibatasi nominal kecil (di atas batas wajib lewat tagihan)? | **Ya** | |
| F9 | Vendor kampanye & ekspedisi yang sekarang tercampur di daftar pemasok dipindah ke jenis non-produk? Landed cost (ongkos barang masuk) tetap dikapitalisasi? | **Ya / Ya** | |
| F10 | Pemasok lama yang sebenarnya vendor biaya: saya buat daftar usulan, Bapak cek, lalu jenisnya diubah (data nyata)? | **Ya** | |

## G. Komisi (aturan final 29 Nov)

Kesimpulan penelusuran: **bisa dengan menyesuaikan sistem komisi yang ada** (tanpa membangun ulang).
- **Sudah ada:**
  - komisi normal 150/yard & 600/kg = tarif kategori;
  - harga beli per baris sudah tercatat;
  - saldo potongan bisa dipakai ulang.
- **Disesuaikan:** tabel margin.
- **Baru:**
  - tarif per toko;
  - lapisan bulanan (tambahan omzet, insentif, penalti);
  - sales dalam/luar.

| No | Pertanyaan | Rekomendasi / usul tafsiran | Catatan |
|---|---|---|---|
| G1 | "Harga beli" untuk selisih/margin: HPP rata-rata sistem, harga PO terakhir, atau daftar harga beli per bahan dari Bapak? | **Daftar harga beli per bahan dari Bapak** (lembar "HARGA BAHAN"), cadangan HPP | HPP sistem memuat ongkos & harga internal antar-PT. |
| G2 | Bila harga beli tidak diketahui (stok kosong/indent), komisi pakai tarif berapa? | **Tarif normal** 150/600 | |
| G3 | Yard: 0–1.499 → 75 · 1.500–1.999 → 100 · ≥2.000 → 150? | **Ya** | Selisih 1–999 ikut 75. |
| G4 | Kg: ≤2.500 → 300 · 2.501–3.000 → 400 · >3.000 → 600? | **Ya** | Angka 3.000 tertulis dua kali di tabel. |
| G5 | Jual rugi (harga jual < harga beli): komisi berapa? | — Bapak tentukan (0 / 75 / per kasus) | Sistem sekarang memberi 0. |
| G6 | Harga jual dibandingkan **sebelum PPN**? | **Ya** | |
| G7 | Tabel margin hanya untuk **sales dalam**? Sales luar pakai apa? Siapa saja sales luar (agen/freelance, luar kota)? | Tabel margin = sales dalam; sales luar = tarif sendiri | |
| G8 | "Rayon/ceruty/jaguard sales luar harganya 750" = komisi Rp750/yard? Untuk kg berapa? | — Bapak konfirmasi | |
| G9 | "M" = miliar rupiah, "JT" = juta? Omzet dalam rupiah (bukan yard/kg)? | **Ya** | |
| G10 | Omzet & revenue dihitung saat pesanan, kirim, atau bayar? | **Saat bayar** (sama dengan komisi sekarang) | |
| G11 | Komisi tambahan (+25/+50 woven, +150/+200 knitting): untuk **seluruh** yard/kg bulan itu begitu ambang tercapai, ditambahkan ke tarif sesudah tabel margin? Printing masuk woven? | Seluruh bulan itu, ditambahkan ke tarif per baris | |
| G12 | Penalti "hangus" = seluruh komisi bulan itu? Potongan Rp500 rb melebihi komisi → 0 atau dibawa ke bulan berikutnya? 800 jt–1,2 M = normal? | Hangus = seluruh komisi; potongan dibawa ke bulan berikutnya; 800 jt–1,2 M normal | |
| G13 | 10 toko baru membebaskan "hangus" juga, atau hanya potongan Rp500 rb? "Toko baru" harus sudah belanja di bulan itu? | Hanya potongan Rp500 rb; toko baru = sudah belanja & bayar | Sistem sekarang menghitung dari tanggal pelanggan dibuat. |
| G14 | Ambang omzet/revenue, insentif, penalti dihitung **per sales per PT** atau gabungan lintas PT? | — Bapak tentukan | Mesin & gaji sekarang per PT. |
| G15 | Trip tahunan: hanya laporan pencapaian, atau dicatat sebagai biaya/natura di gaji? | **Laporan pencapaian** | |
| G16 | Tarif khusus toko (mis. 75/400) **menggantikan** tabel margin, atau jadi batas atas? | Menggantikan | |
| G17 | Mohon **satu daftar bersih** tarif toko × sales × yard/kg berlaku mulai tanggal X; arti baris merah (FAVORI/FAVOR); nama kembar (LEIA, MASCOT, BETTINA) mana yang berlaku? | — Bapak kirim | Catatan "Per Nov 2025 semua 75/400" bertabrakan dengan catatan lain. |
| G18 | Perubahan "per omset Maret 2026" berlaku untuk pesanan yang dibuat sejak tanggal itu, atau untuk omzet/bayar bulan itu? | Pesanan dibuat sejak tanggal itu | Cara sistem sekarang. |
| G19 | Harga khusus ber-ACC ("ACC Ko Stefan"): wajib persetujuan di sistem? Siapa penyetuju? Per artikel atau per varian? Batas waktu? | Ya, lewat persetujuan harga; per artikel | |
| G20 | Kirim isi lembar "BAHAN YG JUAL RUGI" dan "HARGA BAHAN YG JUAL RUGI 2026" | — Bapak kirim | Tidak terlihat di gambar. |
| G21 | Aturan baru berlaku untuk pesanan yang dibuat sesudah rilis saja, atau pesanan terbuka lama ikut? | Sesudah rilis saja | Bulan yang sudah final tidak diubah. |

## H. Izin & peran

| No | Pertanyaan | Rekomendasi | Catatan |
|---|---|---|---|
| H1 | **H5** (25 Nov): peran kustom mana yang boleh menyetujui pembatalan pesanan? | — sebutkan perannya | Admin/manager/finance sudah otomatis. |
| H2 | Admin Sales bawaan diberi izin `sales_force.assign` ("Tetapkan sales" di tempat)? | **Ya** | Sekarang antrean "Pelanggan tanpa sales" pindah layar. |

## I. Tampilan

| No | Pertanyaan | Rekomendasi | Catatan |
|---|---|---|---|
| I1 | Rincian pengiriman di HP sopir dibuat versi HP (huruf ≥ 14 px)? | **Ya** | Sekarang 12 px. |
| I2 | Sisa huruf < 12 px di komponen bersama (label form, dialog alasan, isi panel) dijadikan paket tersendiri? | **Ya**, sesudah paket keuangan | |
| I3 | Teks abu di dialog "Persetujuan Saya" kini sedikit lebih gelap (token) — dibiarkan? | **Ya** | |

## J. Pelatihan

| No | Pertanyaan | Rekomendasi | Catatan |
|---|---|---|---|
| J1 | Seed pelatihan membuat akun login sales latihan per peserta (dinonaktifkan sesudahnya)? | **Setuju** | |
| J2 | Contoh "salah kategori Pembelian" di materi Keuangan (S4, V2) diganti, karena kategori itu sudah ditutup? | **Ya**, di pembaruan materi berikutnya | |

## K. Ditahan — menunggu tindakan/berkas pemilik

| No | Butir | Yang dibutuhkan |
|---|---|---|
| K1 | PK-03 — cek data nyata | Bapak menjalankan kueri cek di VPS |
| K2 | PK-04 — cadangan lebih sering & uji pulih | Jadwal / izin |
| K3 | PK-34, PK-35 — replica set + transaksi di jalur uang; uang bilangan bulat | Validasi reviewer gelombang 3 + jendela waktu |
| K4 | PK-46 — tabel tarif PPh 21 | Berkas `pph21_terverifikasi.json` |
| K5 | KP-T3 — migrasi Aturan Persetujuan (`--apply`) | Izin menjalankan |
| K6 | TX-T3 — ekspor Coretax, PPh 23, bukti potong | Ditahan (H8) |
| K7 | PM-T5 — virtual account / QRIS | Ditunda (G3) |
| K8 | 348 temuan menunggu validasi reviewer (Codex) | Reviewer |

## L. Antrean pekerjaan yang belum dimulai (usul urutan)

1. **Kartu pelanggan & pemasok** (E1–E7). Sebagian besar tidak menunggu jawaban.
2. **Vendor non-produk + tagihan biaya tanpa PO (F4)** — sesudah F1–F10.
3. **Jurnal berulang (F2)** — memakai tagihan berulang F7.
4. **Showroom & kas per lokasi** — sesudah C1–C8.
5. **Komisi** — sesudah G1–G21 dan daftar tarif toko.
6. **OCR nota (E)**, **aturan bank (F3)**, lalu: bayar hutang massal, tutup bulan satu tombol, pengingat tagihan otomatis.
7. **Perombakan notifikasi (G2)**; **paket huruf komponen bersama (I2)**.
