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

## M. Pertanyaan baru dari analisis gap (29 Nov)

Bagian ini mengumpulkan pertanyaan yang masih terbuka dan yang jawabannya mengubah apa yang dibangun. Sumbernya:
- laporan 07–12 di `docs/audit/permintaan-pemilik-2026-11-29/`;
- rancangan kartu pihak §14 (P1–P3);
- rancangan vendor biaya §12 (V1–V5 = butir 1–5 "Pertanyaan yang mengubah apa yang dibangun");
- sisa pertanyaan komisi: dasar komisi, PPN, dan kelompok printing.

Pertanyaan yang sama dari beberapa laporan sudah digabung. Yang sudah Bapak jawab di A–K tidak diulang. Contohnya 07-P8
(isi kolom ekspor): sudah terjawab oleh permintaan Bapak sendiri, "kolom tetap ada, nominalnya dibintangi".

Sepuluh pertanyaan bertanda **(penting)**, karena menahan paket berikutnya atau menyangkut cacat yang sedang berjalan.
Ringkasan temuan dan urutan paket ada di `docs/audit/permintaan-pemilik-2026-11-29/00_RINGKASAN_GAP.md`.

Cara membaca kolom Sumber: `10-Q-A1` berarti laporan 10, pertanyaan Q-A1; "kartu P1" berarti rancangan kartu pihak §14 P1.
Rekomendasi bertanda *(usul ringkasan)* berarti laporan sumbernya tidak memberi usul.

### Penjualan & piutang

| No | Pertanyaan | Rekomendasi | Sumber |
|---|---|---|---|
| M1 | **(penting)** Titipan pelanggan dibatasi ke PT tempat uang itu diterima? Contoh: titipan Rp5 jt diterima di PT A lalu dipakai membayar pesanan PT B. Akibatnya buku PT B minus Rp5 jt dan buku PT A lebih Rp5 jt. | **Ya.** Kartu Bagian 2 memuat buku titipan per PT, dan titipan lama dipetakan ke PT pemilik data. Form kwitansi hanya menawarkan titipan milik PT itu. | kartu P1; 10-DP-01; 08-DP-K6 |
| M2 | **(penting)** Sesudah pelanggan pindah sales, siapa menagih pesanan lama, dan apakah co-sales ikut menagih? Contoh: pelanggan pindah dari Ani ke Budi, dan pesanan Ani bulan lalu belum lunas. Siapa yang menagih, boleh membuka pesanan, dan melapor bayar? Komisinya untuk siapa? | Budi (PIC baru) menagih, boleh membuka pesanan, dan boleh melapor bayar. Komisi tetap milik Ani sesuai potret pesanan. Co-sales tidak menagih, tetapi diberi tahu saat ada bayaran. Satu aturan ini dipakai daftar tagih, umur piutang, notifikasi, Lapor Bayar, kartu, dan komisi. | 10-Q-A1, 10-Q-A2, 11-Q-05; 10-DP-02/DP-03; 11-D-06 |
| M3 | **(penting)** Tunai yang masih dipegang sales (belum disetor) boleh membuka tahan bayar CBD/DP dan membebaskan plafon kredit? Contoh: sales menerima Rp20 jt tunai hari Senin dan baru menyetor hari Kamis. Barangnya dilepas Senin atau Kamis? | Untuk PT yang memilih dasar "terverifikasi": barang menunggu setoran. Untuk PT berdasar "tercatat": boleh. Cacat 10-CC-01 diperbaiki dulu, baru bawaan "titipan sampai disetor" (D1) dinyalakan. | 10-Q-A3; 10-CC-01, 10-DP-04, 10-DP-10 |
| M4 | **(penting)** Pesanan berubah sesudah instruksi bayar dikirim. (a) Harga atau jumlah boleh diubah bila instruksi bayar sudah terkirim atau laporan bayar masih menunggu? (b) Uang yang masuk untuk pesanan yang sedang diajukan batal diterima biasa, atau ditahan? | (a) Boleh dengan alasan; instruksi dan kode bayar yang baru dikirim ulang otomatis. (b) Ditahan sebagai kartu Finance; barang tidak dilepas sampai pembatalan diputus. | 10-Q-A8, 10-Q-A9; 10-CC-02, 10-DP-05, 10-DP-06 |
| M5 | DP untuk pesanan dari Pesanan Khusus (OD) juga wajib Lapor Bayar, sehingga sales tidak mencatat transfer DP sendiri? | Ya, tanpa tahan gudang. | 10-Q-A7; 10-DP-07 |
| M6 | Nama untuk dua jenis "titipan": (1) uang pelanggan yang disimpan untuk pesanan berikutnya, dan (2) uang tunai yang masih di tangan sales. | "Titipan pelanggan" dan "tunai belum disetor", dicatat di glosarium *(usul ringkasan)*. | 08-KF-02, 08-DP-K2 |

### Kas & bank & hutang

| No | Pertanyaan | Rekomendasi | Sumber |
|---|---|---|---|
| M7 | **(penting)** Konfirmasi tafsiran "keamanan lebih longgar dulu".<br>(a) Aksi mana yang boleh disetujui Admin untuk buatannya sendiri: kas keluar di atas batas, selisih opname, pengecualian retur, pindah saldo kas, pindah saldo uang muka, uang muka pemasok tanpa PO (E7), tagihan biaya, Lapor Bayar (D3)? Apakah jawaban lama B8 ("termasuk Admin") dan B11 dibatalkan?<br>(b) Hak "boleh menyetujui buatan sendiri" hanya untuk Admin, atau bisa diberikan ke peran lain, misalnya Finance di PT yang hanya punya satu orang Finance?<br>(c) Selisih opname kecil boleh dibukukan kasir tanpa orang kedua? | (a) Longgar untuk kas keluar, pengecualian retur, E7, tagihan biaya, dan D3. Pindah saldo (sekali per PT) tetap dua orang. B8/B11 diganti jawaban ini.<br>(b) Berupa izin per aksi, dengan bawaan di peran Admin, dan bisa ditambahkan ke peran lain.<br>(c) Ya. Selisih sampai toleransi (mis. Rp5.000; angkanya per PT) dibukukan sendiri; di atas itu tetap orang kedua. Usul (c) menggabungkan usul 09 dan 10 yang semula berbeda. | 08-KF-01, 08-(c)6; 09-Q1, 09-Q2, 09-Q7; 10-Q-A10; 08-IZ-04/05; 09-IZ-01, 09-NL-02 |
| M8 | Urutan per PT: reklasifikasi vendor biaya (F10) lebih dulu, lalu pindah saldo uang muka pemasok (B4) dipisah per jenis vendor? Tujuannya supaya uang muka ke vendor sewa tidak tercatat di akun uang muka pemasok produk. | Ya. F10 dulu, lalu B4 dipisah per jenis vendor. | 09-Q3; 09-DP-02 |
| M9 | Panjar (PD).<br>(a) Siapa boleh membuat PD atas nama karyawan lain? Sekarang semua pemegang izin buat PD bisa, termasuk sales.<br>(b) Batas jumlah PD terbuka per orang dihitung gabungan semua PT, atau per PT? | (a) Izin khusus, dengan bawaan Finance, Manajer, dan Admin. Tanpa izin itu, pemegang PD adalah pembuatnya.<br>(b) Per orang, gabungan semua PT, dengan satu angka untuk grup. | 09-Q11; 09-IZ-04, 09-NL-05 |
| M10 | Faktur pemasok sesudah uang muka: pemasok biasanya menagih penuh lalu kita potong saat membayar, atau fakturnya sudah dikurangi DP? | Menagih penuh, seperti rancangan sekarang. Bila banyak yang sudah dikurangi DP, potongan dipindah ke saat tagihan dicatat. | kartu P2; 08-KF-04 |
| M11 | ID pihak di jurnal lama juga diisi untuk periode yang sudah ditutup? Nominalnya tidak berubah. Tanpa itu, rekening koran lama tetap bergantung pada pemeta. | Ya. Dijalankan saat Bapak memberi izin `--apply`, sesudah melihat hasil cek baca-saja dan sesudah ada cadangan (M46). | kartu P3; 08-DP-K12 |

### Showroom

| No | Pertanyaan | Rekomendasi | Sumber |
|---|---|---|---|
| M12 | Kasir dan rekap penjualan ditentukan oleh **lokasi jual**, bukan lokasi asal barang? Contoh: pembeli datang ke showroom Soreang, tetapi kainnya diambil dari gudang Rancamalang. Uangnya masuk kasir Soreang, dan penjualannya tercatat di Soreang. | Ya. Lokasi jual disimpan terpisah dari lokasi ambil, dan dipotret di pesanan, kwitansi, kas, opname, dan setoran. | 09-Q4, 10-Q-A6; 09-DP-03, 10-DP-11 |
| M13 | Bentuk showroom.<br>(a) Showroom berupa tanda "menjual" pada lokasi yang sudah ada (Soreang, Jakarta), atau lokasi baru?<br>(b) PT lain yang punya gudang di Soreang tetap punya kas kecil sendiri?<br>(c) Aturan seperti modal kembalian, jarak opname, dan wajib validasi SO perlu berbeda antar-showroom dalam satu PT? | (a) Tanda pada lokasi yang ada, bertuan satu PT.<br>(b) Ya.<br>(c) Ya. Pusat Pengaturan diberi lingkup lokasi; ini juga dibutuhkan M14. | 08-(c)8; 10-NL-02; 10 §8b-1 |
| M14 | Jual langsung di kasir showroom (barang langsung dibawa).<br>(a) Masih perlu validasi Admin/Manajer dan "Periksa & lepas" Admin Sales?<br>(b) Bebas dari tahan CBD dan kedaluwarsa 3 hari, karena tunainya sudah diterima kasir?<br>(c) Pembayaran EDC, QRIS, atau transfer di tempat boleh langsung diterima kasir, atau tetap Lapor Bayar ke Finance? | (a) Tidak perlu keduanya di bawah batas nominal per showroom.<br>(b) Ya; uang yang diterima kasir dianggap terbayar.<br>(c) Boleh, oleh kasir yang berizin; dicocokkan dengan mutasi bank kemudian. | 10-Q-A5, 10-Q-A4, 08-(c)9; 10-BR-02, 10-BR-11, 08-DP-S1 |
| M15 | Uang di kasir showroom.<br>(a) Cara setor bawaan: A = setor harian ke bank PT; B = kirim ke kas pusat; C = campuran (A, atau B bila bank tutup). Ke rekening tetap per showroom atau dipilih saat setor? Tenggat jam setor? Besar modal kembalian?<br>(b) Kasir boleh membayar biaya atau pemasok dari uang pelanggan, atau hanya menyetor dan membayar refund retur? | (a) A bawaan, ke rekening tetap, disetor hari yang sama. Modal kembalian dan batas saldo per showroom menjadi pengaturan.<br>(b) Hanya setor dan refund retur. | 09-Q5, 09-Q6; 09-BR-02, 09-DP-04, 10-BR-03 |
| M16 | Belanja kecil showroom (C5 sisi 2): hanya biaya dan perlengkapan, atau juga barang yang masuk stok? Lewat LPJ/PD, atau lewat kas manual (sehingga kena batas biaya F8)? | Keduanya. Biaya lewat kas kecil/LPJ. Barang stok lewat "Beli tunai" cepat, yaitu PO, terima, dan bayar dalam satu layar. | 08-(c)10, 09-Q8, 10-Q-A11; 08-DP-V1, 10-BR-06 |

### Vendor biaya

| No | Pertanyaan | Rekomendasi | Sumber |
|---|---|---|---|
| M17 | Vendor yang memasok barang sekaligus jasa dibuat dua kartu (produk dan non-produk), atau jenisnya ditentukan per tagihan? Jawaban ini menentukan model data VB-1. | Dua kartu. | vendor V3; 08-(c)14 |
| M18 | PPh 23 / PPh 4(2) atas jasa dan sewa: potongannya dicatat di tagihan sekarang, atau menunggu paket pajak TX-T3? | Menunggu TX-T3. | vendor V1 |
| M19 | Sewa atau asuransi tahunan yang dibayar di muka dicatat sebagai biaya dibayar di muka (akun sendiri), lalu dibebankan bulanan lewat jurnal berulang? | Ya, ditambahkan di VB-3. | vendor V2 |
| M20 | Jaminan sewa dicatat di akun sendiri (aset tidak lancar), atau cukup satu akun "Uang Muka & Jaminan Vendor Biaya" (1-1420)? | Satu akun dulu. Bila nanti dipakai akun aset tidak lancar, akun itu dikeluarkan dari pilihan aset tetap dan dari arus kas investasi. | vendor V4; 09-DP-12 |
| M21 | Tagihan lama yang masih terbuka milik vendor yang dipindah ke non-produk: dibiarkan di Hutang Usaha sampai lunas, atau dipindah dengan jurnal reklasifikasi per PT (dengan pratinjau dan orang kedua)? | Dibiarkan sampai lunas. | vendor V5 |
| M22 | Hutang yang sekarang dicatat tanpa tagihan pemasok: forwarder/ekspedisi barang masuk, ongkir retur, dan aset yang dibeli secara hutang. Semuanya dicatat sebagai tagihan vendor, supaya bisa dibayar lewat pintu baku dan tampil di kartu vendor? Hutang forwarder masuk Hutang Biaya? | Ya. Semuanya lewat tagihan vendor, dan hutang forwarder/ekspedisi masuk Hutang Biaya. Biaya barang masuk tetap dikapitalisasi ke persediaan. | 09-Q9, 09-Q10; 09-CC-02, 09-DP-10 |
| M23 | Templat berulang melahirkan draf untuk periode yang sudah ditutup (misalnya server mati dua bulan). Draf itu dipindah ke periode terbuka pertama, atau ditahan sampai periode dibuka? | Dipindah ke periode terbuka pertama dengan jejak, dan muncul sebagai butir di daftar periksa tutup buku. | 08-(c)11; 08-DP-V3, 09-DP-06 |
| M24 | Biaya bersama lintas PT, misalnya sewa atau listrik satu kantor untuk beberapa PT: satu PT membayar lalu membebankan ulang lewat antar-PT, atau tagihannya dipecah per PT? | Satu PT membayar, lalu dibebankan ulang lewat jalur antar-PT yang sudah ada *(usul ringkasan)*. | 08-(c)12; 08-DP-V9 |
| M25 | Pembagian wewenang vendor biaya.<br>(a) Membayar tagihan biaya dan memberi uang muka vendor biaya memakai izin yang terpisah dari tagihan pemasok produk?<br>(b) Finance tetap boleh mengelola pemasok produk seperti sekarang (izinnya sudah ada lewat "Finance setara Manajer")? | (a) Ya, izin terpisah per jenis hutang; pemegang izin bayar hari ini otomatis mendapat keduanya.<br>(b) Ya, tetap. Bisa dicabut lewat Peran. | 09-IZ-05; 08-KF-08 |

### Komisi

| No | Pertanyaan | Rekomendasi | Sumber |
|---|---|---|---|
| M26 | **(penting)** Dasar komisi per yard/kg.<br>(a) Dihitung dari yard/kg pesanan yang dibuat bulan itu, atau yang sudah dibayar (cara mesin sekarang)? Contoh: SO 10.000 yd dibuat Oktober, dibayar 50% Oktober dan 50% November. Komisi per yard Oktober atas 10.000 yd, atau 5.000 yd di Oktober dan 5.000 yd di November? Contoh G11 tidak bisa membedakannya karena omzet sama dengan revenue.<br>(b) Pembayaran yang bertanggal di bulan yang sudah final dihitung di bulan berjalan?<br>(c) Baris jual rugi tidak mendapat komisi per satuan, tetapi nilainya tetap dihitung untuk ambang omzet dan revenue? | (a) Yang sudah dibayar, seperti sekarang; omzet SO dipakai untuk ambang komisi tambahan *(usul ringkasan)*.<br>(b) Ya.<br>(c) Ya, sesuai G5. | 08-(c)1, 08-(c)2; 11-Q-10; 11-D-21, 11-D-27 |
| M27 | Cara menghitung ambang omzet & revenue.<br>(a) Dari nilai sebelum PPN atau termasuk PPN? Contoh: SO Rp2,2 M termasuk PPN, atau sekitar Rp1,98 M sebelum PPN. Sudah melewati ambang 2 M atau belum?<br>(b) Printing per yard ikut kelompok woven dan printing per kg ikut knitting, atau printing kelompok sendiri? | (a) Sebelum PPN, selaras dengan G6.<br>(b) Ikut satuannya: yard → woven, kg → knitting. Diatur sebagai pengaturan sesudah master satuan dicek. | sisa G6 & "Printing: bisa yard dan bisa kg"; 08-(c)5; 11-Q-13; 11-D-21, 11-D-25 |
| M28 | **(penting)** Uang apa saja yang dihitung "dibayar klien" untuk komisi dan revenue? Usulnya hanya kas/transfer, titipan yang dipakai, dan titipan bank. Nota kredit (retur/amandemen), hapus sisa, saldo kredit retur, dan kasus tidak dihitung. Contoh: pesanan Rp10 jt dibayar Rp9 jt dan sisanya Rp1 jt dihapus → revenue Rp9 jt, bukan Rp10 jt. | Ya. Daftarnya menjadi satu pengaturan yang dipakai mesin komisi, KPI, dan Capaian. Sekarang mesin menghitung semua jenis uang (cacat 11-D-26). | 11-Q-12; 11-D-26 |
| M29 | **(penting)** Pesanan yang berubah sesudah dibayar.<br>(a) Untuk batal, retur, retur tukar, dan tutup sisa: komisi per satuan dipotong di bulan kejadian lewat saldo potongan; omzet bulan asal yang sudah final tidak dibuka lagi; pesanan pengganti retur tukar tidak berkomisi? Contoh: SO 1.000 yd lunas di Oktober, lalu 200 yd diretur di November → November −200 × tarif, Oktober tetap.<br>(b) "Nilai SO saat dibuat" untuk omzet: nilai awal, atau nilai sesudah amandemen?<br>(c) Bila bulan itu hangus (revenue < 300 jt), saldo potongan koreksi (BTP) tetap dibawa ke bulan berikutnya? | (a) Ya, ketiganya. Ini sekaligus menutup komisi ganda retur/tukar yang terjadi sekarang.<br>(b) Nilai awal.<br>(c) — Bapak tentukan. | 11-Q-08, 11-Q-09, 11-Q-11; 08-(c)4; 11-D-13…D-16, 11-D-33 |
| M30 | Co-sales pada aturan bulanan.<br>(a) Omzet dan revenue pesanan bersama dihitung per porsi split, penuh untuk tiap anggota, atau hanya untuk PIC? Contoh: SO 2 M dibagi 50/50. Masing-masing dihitung 1 M (tidak mencapai ambang 2 M), atau masing-masing 2 M?<br>(b) Penalti dan insentif dihitung per orang atas porsinya? Co-sales berporsi kecil yang jatuh di bawah 300 jt ikut hangus, atau perlu pembebas?<br>(c) Bila toko punya tarif khusus PIC, co-sales memakai tarif PIC, tarifnya sendiri, atau tarif normal? | (a) Per porsi.<br>(b) Per orang atas porsinya; soal pembebas — Bapak tentukan.<br>(c) — Bapak tentukan. | 08-(c)3; 11-Q-01, 11-Q-02, 11-Q-03; 11-D-02…D-04 |
| M31 | Siapa boleh menambah co-sales dan mengubah porsi saat pesanan dibuat, dan bolehkah tim diubah sesudahnya? Sekarang siapa pun bisa memasukkan dirinya 50% ke pesanan pelanggan orang lain. | Izin baru "atur tim pesanan". Tanpa izin itu, tim = tim pelanggan, dan anggota wajib sales aktif di PT itu. Perubahan sesudahnya lewat aksi berizin dengan alasan, dan ditolak bila bulan bayarnya sudah final. | 11-Q-04; 11-D-01, 11-D-07 |
| M32 | Komisi atas pembayaran yang masuk sesudah sales keluar: hangus, diberikan ke penerus, atau dibayar di slip terakhir? Sekarang komisi itu diakru tetapi tidak pernah dibayar. | — Bapak tentukan. | 11-Q-05; 11-D-08 |
| M33 | Pesanan dengan kepemilikan khusus.<br>(a) Pesanan tanpa sales (house account): tidak berkomisi, dan tidak masuk omzet siapa pun?<br>(b) Walk-in showroom: komisi untuk sales pembuat, untuk kasir, atau tidak ada?<br>(c) Sample berbayar dan Pesanan Khusus (OD) masuk komisi dan omzet? Bila OD dibuat sales X untuk pelanggan milik Y, komisinya untuk siapa? | (a) Ya.<br>(b) Untuk sales pembuat bila pembuatnya sales; selain itu tidak ada.<br>(c) Masuk, dan tim OD dibawa ke SO (komisi untuk X). | 11-Q-06, 11-Q-07, 11-Q-14; 08-DP-C8; 11-D-09, 11-D-17, 11-D-18 |
| M34 | Bulan peralihan: lapisan bulanan (tambahan, insentif, penalti) mulai bulan X untuk seluruh revenue bulan itu, termasuk pembayaran atas pesanan lama? | Ya. | 11-Q-15; 11-D-43 |
| M35 | Tarif per toko.<br>(a) Mohon satu daftar bersih toko × sales × yard/kg yang berlaku mulai tanggal X. Mohon juga dijelaskan arti baris merah (FAVORI/FAVOR) dan nama kembar (LEIA, MASCOT, BETTINA) mana yang berlaku.<br>(b) Perubahan tarif komisi perlu disetujui orang kedua? | (a) — Bapak kirim. Paket tarif toko menunggu daftar ini.<br>(b) Tidak dulu (longgar); wadahnya tersedia lewat Aturan Persetujuan. | G17; 11-D-42 |

### Visibilitas nominal

| No | Pertanyaan | Rekomendasi | Sumber |
|---|---|---|---|
| M36 | **(penting)** Aturan dasar penyamaran nominal.<br>(a) Pengguna tersamar tetap melihat qty, satuan, produk, pelanggan, dan status?<br>(b) Total di meja, chip status, beranda/KPI, dan pelacak ikut disamarkan, karena total bisa membuka harga?<br>(c) Diskon %, tarif PPN, dan DP % tetap terlihat?<br>(d) Status bayar "Lunas/Sebagian" tetap terlihat, tetapi sisa tagihan dan nominal kwitansi per pesanan ikut disamarkan bila harga jual disamarkan? Contoh: Admin Sales melihat "10 roll · Lunas" tanpa angka Rupiah. | (a) Ya.<br>(b) Ya.<br>(c) Ya.<br>(d) Ya, karena angka dalam satu rantai disamarkan bersama. | 07-P1, 07-P3, 07-P16, 07-P4; 12-DP-08 |
| M37 | Cetak/PDF dan kirim WA oleh pengguna tersamar. Pilihannya: (a) boleh mencetak, dengan harga tampil "••••"; (b) tidak boleh mencetak dokumen berharga; (c) boleh mencetak salinan pelanggan berharga penuh (misalnya Admin Sales mengirim faktur ke pelanggan). | — Bapak tentukan. Usul: (a) untuk cetak biasa; salinan berharga untuk pelanggan dikirim oleh pemegang izin harga jual *(usul ringkasan)*. | 07-P2; 07-G3, 07-G4 |
| M38 | "Harga jual" mencakup juga katalog, daftar harga, harga pelanggan, keranjang, dan POS, atau hanya dokumen pesanan? Admin Sales mungkin perlu melihat harga katalog saat melayani. | — Bapak tentukan. | 07-P5 |
| M39 | Pengguna tersamar.<br>(a) Boleh mengajukan harga khusus atau mengubah harga baris?<br>(b) Boleh menyetujui dokumen bernilai? | (a) Tidak.<br>(b) Tidak. Editor peran memperingatkan bila izin setujui dipasang tanpa izin lihat nominal. | 07-P6, 07-P7; 12-NM-08 |
| M40 | Bawaan preset.<br>(a) Gudang dan Admin Gudang tetap melihat harga SO dan PO seperti sekarang?<br>(b) Sales melihat komisinya sendiri (komisi ÷ tarif membuka omzet), total dan sisa SO miliknya, dan piutang pelanggannya sendiri? | (a) Ya. Hari pertama tidak ada yang berubah; Bapak mengubahnya per peran.<br>(b) Ya, sama dengan hari ini. | 07-P9, 07-P10; 08-(c)7 |
| M41 | Pembagian kelompok nominal.<br>(a) Angka kas & bank (saldo kasir dan kas kecil, opname, Pindah Dana, PD) dijadikan kelompok sendiri? Contoh: kasir melihat saldo kas, tetapi tidak melihat harga SO.<br>(b) Izin margin yang sudah ada (lihat HPP, margin di asisten AI, biaya OD, margin insentif) dilebur ke "harga pokok", atau tetap terpisah dengan syarat tambahan "harga pokok"?<br>(c) Harga antar-PT masuk "harga pokok" atau kelompok sendiri? | (a) Kelompok sendiri.<br>(b) Tetap terpisah, ditambah syarat "harga pokok".<br>(c) — Bapak tentukan. | 12-Q2, 07-P12, 07-P13; 12-NM-02 |
| M42 | Data lama dan asisten.<br>(a) Tanya KN untuk pengguna tersamar menolak pertanyaan tentang nilai, atau menjawab "nominal disembunyikan"? Riwayat percakapan lama dibiarkan?<br>(b) Notifikasi lama yang sudah berisi Rupiah, serta jejak audit sebelum/sesudah nilai, ikut disamarkan saat dibaca? Pesan WA yang sudah terkirim tidak bisa ditarik. | (a) Menjawab "nominal disembunyikan"; riwayat lama dibiarkan *(usul ringkasan)*.<br>(b) Ya. | 07-P11, 07-P14, 07-P15 |

### Izin & meja

| No | Pertanyaan | Rekomendasi | Sumber |
|---|---|---|---|
| M43 | Meja kerja dirakit dari izin.<br>(a) Kasir showroom mendapat meja sendiri per lokasi ("Meja Kasir"), atau antreannya (setor, opname, saldo lewat batas, belanja kecil) muncul di Meja Saya siapa pun yang memegang izin kas?<br>(b) Peran yang tidak memutus selisih bayar, tetapi berizin kwitansi, pajak, atau denda, boleh membuka Meja Keuangan dengan antreannya sendiri saja?<br>(c) Tombol "Buka layar penuh" ke layar yang tidak boleh dibuka: disembunyikan, atau tampil mati? | (a) Antrean berizin di Meja Saya.<br>(b) Ya.<br>(c) Disembunyikan. | 12-Q1, 12-Q3, 12-Q4; 12-DP-02, 12-IZ-01, 12-DP-03 |
| M44 | Izin kas dipecah menjadi kas manual, Pindah Dana, opname, isi ulang dana tetap, terima tunai langsung, dan alokasi uang ke pesanan tertahan. Pemegang izin lama otomatis mendapat semuanya? Wadah jenjang persetujuan per nominal untuk kas keluar, selisih opname, dan Pindah Dana disediakan sekarang? | Ya untuk keduanya, sehingga perilaku hari pertama sama. Wadah jenjang bawaannya satu jenjang. | 09-Q13, 09-Q12; 09-IZ-02/03, 10-IZ-01/02 |
| M45 | Izin baru dari paket berikutnya (misalnya uang muka pemasok atau tagihan biaya) otomatis ikut ke peran kustom yang dibuat dari Finance/Manajer bila modulnya belum diubah, atau selalu ditambahkan sendiri oleh pengelola peran? | Ikut otomatis bila modulnya belum diubah; selain itu masuk daftar "bawaan menunggu". Satu aturan untuk semua paket *(usul ringkasan)*. | 09-IZ-06; 08-IZ-07 |
| M46 | **(penting)** Apakah jawaban "K: ya" berarti Bapak mengizinkan migrasi Aturan Persetujuan (K5 `--apply`), dan menyetujui jadwal cadangan + uji pulih (K2)? Cadangan adalah prasyarat setiap `--apply` berikutnya, misalnya ID pihak jurnal lama dan jenis vendor F10. | Ya untuk K2; mohon jadwalnya. K5 dijalankan sesudah Bapak melihat hasil kueri cek. | 08-(c)13; 08-DP-K12 |
| M47 | Pemeriksaan peran kustom otomatis membuat peran dan akun sementara. Pemeriksaan ini hanya dijalankan di data acuan dev, datanya dihapus sesudahnya, dan tidak pernah dijalankan di VPS? | Ya. | 12-Q5 |

### Jawaban pemilik atas bagian M (29 Nov)

- **M1:** ya. Titipan dibatasi ke PT yang menerimanya.
- **M2:** pesanan dan komisinya tetap mengikuti keadaan **saat pesanan dibuat**: sales, tim, dan pembagiannya dipotret.
- **M3:** **Kamis.** Tunai yang belum disetor tidak membuka tahan CBD/DP; barang dilepas setelah uang disetor.
- **M4:** **tidak bisa.** Pesanan tidak boleh diubah sesudah instruksi bayar dikirim atau saat laporan bayar menunggu.
  Uang tidak diterima biasa untuk pesanan yang sedang diajukan batal.
- **"m5":** pemilik menulis "terhadap izin 2 atau lebih karena mungkin m7 saja hanya ada 1 orang". Tafsiran pelaksana,
  dikonfirmasi ke pemilik: aturan empat mata bergantung pada **jumlah pemegang izin**. Bila ada ≥ 2 orang pemegang izin
  setuju di PT itu, wajib orang kedua. Bila hanya 1 orang, ia boleh menyetujui sendiri, dan hal itu tercatat.
- **M26:**
  - komisi per yard/kg = penjualan **periode berjalan** (SO yang dibuat bulan itu);
  - **revenue/pencairan** = pembayaran yang masuk bulan itu, termasuk pembayaran pesanan bulan-bulan lalu.
  Keduanya memang dihitung terpisah: komisi penjualan dan komisi/insentif pencairan.
- **M28:** pemilik: "maksudnya pembayaran SO". Klarifikasi pelaksana: apakah nota kredit retur, hapus sisa, dan saldo
  kredit ikut dihitung sebagai "pembayaran SO". Menunggu jawaban.
- **M29:** ya.
- **M36:** pemilik bertanya tujuannya. Penjelasan dikirim di percakapan.
- **M46:** ya. Izin K5 `--apply` dan jadwal cadangan + uji pulih K2.

## N. Kebutuhan baru pemilik (29 Nov, sesudah analisis gap)

Pemilik mengingatkan: setiap fitur baru butuh **fitur pembantu**, dan logikanya harus dipahami dengan benar.

| No | Kebutuhan | Catatan pemilik |
|---|---|---|
| N1 | Capaian sales bulanan & tahunan, meter terhadap target, estimasi komisi yang didapat | Pembantu untuk komisi baru |
| N2 | Tampilan khusus sales atas miliknya sendiri: pesanan, status keep/pending SO, retur & statusnya, outstanding SO & pelanggannya; dengan saring & urut yang baik | UI/UX |
| N3 | Semua dokumen bisa diedit lewat menu edit dokumen (konfigurasi naskah) yang sudah ada? | Cek cakupan |
| N4 | Laporan margin rata-rata per pelanggan, per kategori, per SKU, bisa dirinci per pelanggan | Di BI & Analytics |
| N5 | To-do list per staf/pengguna yang bisa dikonfigurasi | Pernah dibahas sebelumnya |
| N6 | Rekonsiliasi bank: pintasan menjurnal pengeluaran langsung dari halaman rekonsiliasi bila belum ada jurnalnya | Mirip membuat kwitansi dari mutasi |
| N7 | Aset: penyusutan dengan opsi metode lengkap (garis lurus/masa pakai, dll.), terjurnal otomatis | |
| N8 | Pengeluaran kas kecil dicatat dan langsung terjurnal | |
| N9 | Nilai WIP makloon: tahap benang → greige; nilai tambah jasa dan kaitannya dengan pembayaran pemasok (tempo vs langsung) harus sinkron | Perlu dibahas dari sisi akuntansi |
| N10 | Pemantauan & pembaruan status WIP makloon, termasuk makloon berantai (benang → … → finished) | |
| N11 | Logika rantai benang A → greige A → PFD/PFP A → finished A harus teratur, tidak bisa asal | |
| N12 | Estimasi: berapa finished A yang bisa dihasilkan dari benang A atau greige A yang dimiliki | |
| N13 | Bukti Kas Pengeluaran (BKK) & Bukti Kas Penerimaan (BKM), di menu/sub-menu yang ada (bukan halaman baru); nomornya bisa menggabung banyak transaksi atau per transaksi | |
| N14 | Pengeluaran kas kecil: perlu menu khusus? Disatukan dengan uang masuk (outlet/showroom)? Kasus lain seperti reimbursement karyawan | |
| N15 | Penggajian: komponen gaji, tunjangan, aturan potongan & tambahan (THR, lembur) yang bisa dikonfigurasi | |
| N16 | Logika cetak surat jalan, packing list, dan muatan per pengiriman: satu SO (mis. 1.000 roll) dikirim beberapa kali/mobil/hari; tiap pengiriman punya dokumen muatannya sendiri (beberapa lampiran), bukan satu SJ total | "Pahami, jangan sampai keliru" |
