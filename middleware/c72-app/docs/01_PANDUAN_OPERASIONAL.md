# 01 — Panduan operasional KN Handheld (0.5.4-lab)

Untuk operator gudang, supervisor, dan admin gudang. Istilah layar mengikuti ERP (Putaway Order, Final Loading Check,
Stock Opname, Daftar Awal, roll, EPC). Tampilan mengikuti aplikasi HP ERP (app bar biru "Halo, nama", kartu, tab bawah).
**LAB:** versi **0.2.0-lab** sudah diuji di Chainway C5 ke ERP lokal (7 Des 2026); **0.3.0-lab** (Kirim makloon, §4a)
**belum diuji di alat** — uji alat = langkah pemilik (`docs/superpowers/plans/2026-12-16-greige-keluar-per-yard-hasil.md`).
**0.4.0-lab** (radar Cari roll §5, daftar roll ringkas di layar pindai) **belum diuji di alat**
(`docs/superpowers/plans/2026-12-19-c5-radar-cari-roll.md`). **0.5.0-lab** (Info roll · Ubah data · Cetak ulang label,
§5a) **belum diuji di alat** (`docs/superpowers/plans/2026-12-20-mode-adaptasi-inventory.md` Task 7). **0.5.1-lab** (22 Des
2026) = 0.5.0-lab + teks Cetak ulang label yang benar: ERP kini mengganti tag (EPC baru) saat cetak ulang — cabut label lama
(ERP KODE Task 8, ruling R-T8a); kontrak API sama. **0.5.2-lab** (22 Des 2026) = + ubin **Barang Keluar** (§5b, roll
utuh dari C5, pemilik 22 Des) — **belum diuji di alat**.
**0.5.3-lab** (23 Des 2026) = + cetak ulang = ganti tag. **0.5.4-lab** (23 Des 2026) = perbaikan: saat operator yang
masuk berbeda dari operator terakhir di alat, cache baca lokal (snapshot + daftar sesi terakhir) dibuang agar daftar
opname operator lain tidak tampil; antrean & draf pindai tetap.
Commissioning lengkap per unit tetap lewat dokumen 03.

## 1. Sekali per unit — admin ERP (provisioning)
1. ERP → perangkat handheld: buat perangkat (`POST /api/handheld/devices`, admin) — nama, **gudang induk**, cakupan:
   `site` (bawaan: semua gedung di site gudang itu, mis. seluruh Rancamalang) atau `warehouse` (gedung itu saja).
   Alternatif: menu RFID › perangkat yang sudah ada (tipe *handheld*) lalu terbitkan key.
2. Key tampil **sekali** bersama teks QR provisioning `{"kn":"c72","url":…,"key":…}` — tampilkan sebagai QR di layar,
   jangan dicetak/disimpan. Periksa `url` = alamat ERP yang dipakai alat.
3. Di alat: buka aplikasi → **Sambungkan alat ke ERP** → *Pindai QR dari ERP* (atau ketik alamat & key) → *Uji & simpan*.
   Saat pertama, buat **PIN pemeliharaan** 6–12 angka (untuk diagnostik, setelan lokal, peninjauan antrean). PIN tidak
   dikirim ke ERP; jangan tulis di dokumen.
4. Unit hilang/rusak: ERP → *Cabut* (`/revoke`, admin/admin gudang, alasan) — key langsung tidak berlaku, sesi operator
   ditutup. Unit kembali: *Aktifkan* lalu *Rotasi key* dan provisioning ulang (antrean di alat tidak hilang).
5. Setel jam alat otomatis dan zona waktu **WIB (Asia/Jakarta)** — waktu antrean & bukti memakai jam alat.

## 2. Login, Beranda & ganti operator
- **Masuk operator** dengan akun ERP biasa. Aplikasi mengikat **operator ↔ perangkat** (jejak siapa memakai unit mana).
- **Beranda:** "Halo, nama" + lokasi + kode alat; tiga kotak status (**Koneksi**, **Antrean kirim**, **Alat RFID**);
  kartu *Lanjutkan pekerjaan* (dokumen terakhir); ubin **Tugas Saya** per jenis tugas dengan jumlah dokumen terbuka.
- Hanya tugas di **lokasi kerja operator** (penugasan site/gudang di ERP) **dan** gedung cakupan perangkat yang muncul —
  disaring ERP, bukan oleh alat.
- **Tab bawah:** Beranda · Tugas · Cari roll · Lainnya. *Lainnya* berisi Antrean kirim, Tulis / ganti tag, Diagnostik
  (PIN), Ganti operator / keluar.
- **Ganti operator:** Lainnya › *Ganti operator / keluar*. Kiriman yang belum terkirim **tetap tersimpan** dan hanya
  dikirim saat **pemiliknya** masuk lagi (bukti tidak pindah pemilik). Layar masuk menampilkan kiriman milik siapa saja.
- Sesi login habis → alat langsung membuka layar masuk; kiriman tertunda tetap aman.

## 3. Daftar tugas
- Chip di atas = jenis tugas yang punya dokumen (mis. *Cek muat SO · 5*). Ketuk untuk berganti jenis.
- **Pilihan gedung:** *Semua gedung Rancamalang* atau satu gedung (mis. hanya Woven) — mempersempit tampilan di alat.
- Kolom cari langsung menyaring saat mengetik (nomor, pelanggan, gedung). Tombol barcode biru = **pindai surat jalan /
  SO** → bila cocok satu dokumen, dokumen langsung terbuka.
- Kartu: nomor + label status, judul, gedung, tanggal kirim (cek muat), progres roll, "Tersimpan di alat · bisa
  dikerjakan offline". Cek muat: label hijau **Siap muat / Di area muat**, oranye **Belum siap muat · masih diambil**
  (jangan mulai cek muat sebelum barang lengkap); yang siap & paling mendesak di atas.
- **Sedang dikerjakan …**: label oranye bila operator lain sedang membuka dokumen itu (biru = Anda sendiri). Membuka
  dokumen yang sedang dikerjakan orang lain meminta konfirmasi — koordinasikan supaya tidak dobel. Penanda hilang sendiri
  3 menit setelah alat itu menutup dokumen / kehilangan sinyal.
- **Pembaruan:** daftar menyegar sendiri tiap 30 detik, Beranda tiap 60 detik, dokumen terbuka tiap 60 detik saat tidak
  memindai (mendekati realtime, bukan seketika). Tombol ⟳ untuk segera.
- Kartu **Cara …** (3 langkah + nama menu di web) tampil sampai ditekan *Mengerti*.

## 4. Alur kerja per dokumen (inti)
**Buka dokumen → baca massal → "Tinggal N roll lagi" → kirim sekali.**
1. Arahkan alat ke tumpukan roll, **tahan tombol picu** (atau *Mulai pindai* di bawah kartu atas), sapu pelan; lepas =
   berhenti. Mode *toggle* (tekan sekali mulai, sekali berhenti) bisa dipilih di Diagnostik.
   Di samping *Mulai pindai* ada baris **jangkauan** (mis. *Normal · 20 dBm*): ketuk untuk memilih Dekat/Normal/Jauh.
2. Kartu atas (ringkas sejak 0.4.0-lab): cincin progres kecil (terbaca dari diharapkan) + kalimat **Tinggal N roll lagi**
   + satu baris petunjuk; bila ada kiriman menunggu/bermasalah, baris itu berganti status antrean (biru/merah).
   **Ketuk kartu atas** untuk membaca petunjuk utuh. Tiap roll dokumen yang baru terbaca **berbunyi + bergetar** dan
   muncul kabar hijau "R-… terbaca". Kabar dibatasi 2 baris (1 baris di Kirim makloon & Transfer masuk) — **ketuk kabar**
   untuk teks utuh; kartu target Kirim makloon juga bisa diketuk.
   Baris roll ringkas: **nomor roll** · panjang · Lot, di bawahnya kain · rak; status kecil di kanan (Terbaca / Menunggu
   kirim / Diterima ERP / Bermasalah). Di C5 (bilah navigasi 3 tombol) **minimal 5 roll** terlihat tanpa menggulir,
   juga saat kabar tampil, di Kirim makloon (kartu target) dan Transfer masuk (kartu rak) — perlu dicek dengan
   tangkapan layar di alat.
3. Saringan: **Belum** (bawaan) · **Sudah** · **Tag lain** (EPC bukan dokumen ini — rak tetangga/roll lain; dicatat sebagai
   bukti, tidak dihitung roll diterima) · **Bermasalah** (konflik dari ERP). Roll belum bertag diberi tanda
   "Belum bertag — pindai label barcodenya" (tombol barcode kiri bawah).
4. Roll belum terbaca: tombol **Cari** di barisnya → layar *Cari roll* (lihat §5).
5. Satu tombol utama di bawah menyesuaikan keadaan: *Mulai sesi* (cek muat; tidak pernah otomatis) → *Kirim N roll baru*
   / *Konfirmasi N roll tiba* (Putaway) / *Konfirmasi N roll diterima* (Transfer) → *Selesaikan dokumen* (cek muat,
   opname, verifikasi cetak; hasil final bersih/bermasalah ditentukan ERP). Boleh bertahap: roll yang belum terbaca tetap
   menunggu trip berikutnya. Hanya tag lain (tanpa roll dokumen) tidak bisa dikonfirmasi tiba/terima.
6. Hasil pindai yang belum dikirim tersimpan sebagai draf: bila alat mati/aplikasi ditutup, draf pulih saat dokumen dibuka.
   *Ulangi pindai* (kanan atas daftar) menghapus bacaan yang **belum terkirim** lalu mulai memindai dari nol.
7. **Cek muat — aturan KETAT (keputusan pemilik 7 Des 2026):** satu roll asing yang terkirim = hasil **TIDAK BERSIH**
   dan pengiriman diblokir. Roll asing tampil **merah** dengan nada peringatan "tet-tet" + getar, lengkap dengan nomor
   roll, kain, dan SO pemiliknya (atau raknya). Langkah: keluarkan roll asing dari truk → *Ulangi pindai* → pindai ulang →
   Kirim → Selesaikan. Bila sudah terlanjur terkirim: Selesaikan (hasil tidak bersih) → *Ulang cek muat* → pindai ulang
   semua roll (sesi baru; alat otomatis membuang status sesi lama). Override hanya oleh supervisor di web.
8. Hasil akhir tampil dalam bahasa operator: **BERSIH** (boleh kirim — surat jalan dibuat di web), **TIDAK BERSIH**
   (N kurang, M asing — kirim diblokir), hasil ketik manual / simulasi (bukan bukti fisik).
9. **Terima transfer:** kartu **Rak tujuan** wajib — otomatis memakai saran ERP pertama, atau *Ganti* / pindai label rak.
   Tampil isi & kapasitas ("isi 3/20 roll · sisa 17", "PENUH", "tanpa batas"). Rak penuh tidak bisa dipilih; tombol
   terima terkunci bila rak belum dipilih atau sisa kapasitas kurang dari jumlah roll yang diterima (ERP juga menolak).
10. **Terima barang (putaway):** handheld hanya mengonfirmasi roll tiba; taruh roll di area terima — penataan ke rak
    dilakukan admin di web (keputusan pemilik 7 Des 2026).

| Jenis (nama di layar) | Catatan khusus |
|---|---|
| Terima barang (Putaway) | Roll tanpa tag (label QR) boleh dipindai labelnya. Sisa yang tak pernah terbaca diputuskan supervisor di ERP (kembali ke transit / pengecualian). |
| Cek muat SO / Kirim sampel | Sesi cek muat dibuka dengan **Mulai sesi**. Roll tanpa tag hanya lolos lewat pengecualian supervisor (izin `wms.untagged_override` + alasan). |
| Kirim makloon (sejak 0.3.0-lab) | Cek muat **daftar kirim** roll utuh ke mitra makloon — lihat §4a. Roll daftar yang tidak terbaca = tidak dimuat (tidak membuat hasil kotor); roll bukan daftar = merah, KEMBALIKAN ke rak. |
| Transfer masuk | Hanya roll transfer itu yang diterima; aturan gudang tujuan dievaluasi ulang ERP (ditolak → konflik per roll). |
| Potong sampel | Pindai roll induk (tag terkuat / label), isi panjang (+ alasan bila bukan saran FIFO), *Potong sekarang* (butuh sambungan). Roll potongan lahir **tanpa tag** → aplikasi menawarkan *Tulis tag*. |
| Stock opname | Sapu seluruh gudang; *Tag lain* = salah lokasi / EPC asing. Opname tidak mengubah stok otomatis. |
| Cek label cetak | Cocokkan EPC chip label tercetak dengan print job. Teks label yang benar ≠ chip benar. |

## 4a. Kirim makloon (sejak 0.3.0-lab)
Bahan (greige) dikirim ke mitra makloon per **roll utuh**. Admin menyusun **daftar kirim** di web (Order Makloon › langkah ›
*Daftar kirim roll utuh* › *Simpan daftar (cek muat di handheld)*); handheld mengecek muatan truk terhadap daftar itu.
Handheld **tidak** mengirim bahan — sesudah cek muat, admin menekan *Kirim bahan* di ERP.
1. Beranda › ubin **Kirim makloon** (atau tab Tugas › chip *Kirim makloon*). Kartu daftar: nomor daftar, mitra · produk,
   `N roll · target T yard (±3%)`, label **Siap muat** / **Sedang dicek** / **Sudah dicek · tunggu kirim di ERP**.
   Ubin tidak muncul di APK lama (0.2.0-lab) — pasang 0.3.0-lab lalu buka aplikasi (tidak perlu login ulang).
2. Buka daftar → **Mulai sesi** (perlu sinyal). Jangkauan bawaan **Dekat** (cek muat ±2 m, K-RFID-13).
3. **Kartu target** di atas penghitung: `Terpindai 4.980 / 5.000 yard · 32 roll · batas 4.850–5.150`.
   Abu-abu = belum mencapai batas bawah · **hijau** = di dalam toleransi · **merah** = melebihi batas atas. Total = jumlah
   panjang roll daftar yang sudah terbaca alat (atau sudah tercatat di ERP). Daftar yang *Sudah dicek* menampilkan angka
   hasil cek terakhir dari ERP sampai *Ulang cek muat* ditekan.
4. Tahan tombol picu, pindai **semua roll di truk**.
5. Roll **MERAH** = sinyal kuat tetapi **bukan daftar kirim** → baris bertuliskan **"Bukan daftar kirim · KEMBALIKAN ke
   rak"** (rak asalnya tampil di baris). Turunkan dari truk, kembalikan ke rak, lalu tekan **Keluarkan** di barisnya dengan
   alasan **"Sudah dikembalikan / dikeluarkan dari truk"** (atau "Bacaan nyasar" bila roll itu memang tidak dimuat).
   Keluarkan hanya bisa sebelum bacaan itu terkirim; bila sudah terkirim, hasil akan TIDAK BERSIH → *Ulang cek muat*.
   Roll **abu-abu "Roll di sekitar"** = sinyal lemah — tidak dihitung, tidak memblokir.
6. Roll daftar yang **tidak terbaca** = dianggap **tidak dimuat**: tidak membuat hasil kotor, tetapi **tidak ikut dicatat
   keluar** (total turun). Bila roll itu sebenarnya ada di truk, pindai lagi sebelum Selesaikan.
7. **Kirim** → **Selesaikan dokumen**. Dialog Selesaikan menyebut total terpindai vs batas, roll daftar yang belum terbaca,
   dan roll bukan daftar.
8. Hasil:
   - **BERSIH** — `Cek muat BERSIH — {n} roll · {qty} yard. Admin menekan Kirim bahan di ERP.` Di gedung bergerbang OUT
     ditambah `Truk lewat gerbang SESUDAH kiriman tercatat di ERP.` (truk yang lewat sebelum kiriman tercatat = merah di
     gerbang).
   - **TIDAK BERSIH** — `Cek muat TIDAK BERSIH: kembalikan roll merah ke rak, keluarkan dengan alasan, lalu Ulang cek muat.`
   - Total di luar batas toleransi tidak membuat hasil kotor, tetapi *Kirim bahan* di web butuh **persetujuan selisih**
     oleh pemegang izin (admin / manajer / finance).
9. Daftar diubah / dibatalkan atau cek muat dibatalkan di web saat dokumen terbuka → layar menyegar sendiri; pindaian yang
   sudah dikirim ke sesi lama ditolak ERP ("dokumen ditutup") — muat ulang dan *Ulang cek muat*.

**Nada kerja** (volume media — tetap terdengar walau mode senyap; getar menyertai): *tit* = roll dokumen terbaca ·
*tet-tet* = peringatan (roll asing, operator lain di dokumen ini) · nada naik = semua roll lengkap / dokumen bersih ·
nada panjang = galat (ERP menolak, tulis gagal, tidak bersih).

## 5. Cari roll (radar, sejak 0.4.0-lab)
- Dari tombol *Cari* (roll tampil: nomor, kain, rak) atau tab *Cari roll* (ketik nomor roll / kode tag).
- **Radar:** garis biru di atas = **depan C5**. Titik = arah alat saat roll terakhir terbaca, relatif terhadap depan alat
  (radar SDK Chainway); makin kuat sinyal makin ke tengah, makin besar dan terang; titik kecil memudar = jejak sebelumnya.
  **Arahnya kasar:** selama roll terus terbaca, SDK membuat titik ikut arah alat (tampak "di depan"); arah baru terlihat
  begitu roll lepas dari pancaran — titik tertinggal di arah bacaan terakhir. Sapu pelan kiri-kanan, lihat di mana titik
  tertinggal dan di mana angka paling tinggi.
  Putar C5 pelan-pelan, ikuti titik. Petunjuk: *Putar C5 pelan-pelan* (belum ada arah) · *Belum ada bacaan — dekatkan
  ke rak / putar C5 pelan-pelan* (kompas jalan, roll belum terjangkau: radar tetap mencari) · *Roll di depan, terus maju* ·
  *Roll di kiri/kanan/belakang, putar ke sana*.
- **Sangat dekat** (kekuatan di atas 60, kira-kira 1–3 m pada daya penuh): SDK tidak lagi memberi arah (sudut tag =
  arah hadap alat saat itu), jadi titik pindah ke **tengah** dan petunjuk menjadi *Sangat dekat — sapu pelan di sekitar
  sini*; ikuti **angka & bunyi** (*makin kuat, terus ke arah ini* / *melemah, sapu balik pelan*). Mode ini bertahan sampai
  kekuatan turun di bawah **35** atau roll tidak terbaca **1 detik** (berbalik menjauh tidak memunculkan "Roll di depan"
  palsu). Di bawah 60 angka dari SDK hanya naik (puncak tertahan) — angka tidak turun saat menjauh kecuali kembali ke arah
  yang sama.
- Angka kecil **0–100** di bawah radar = kekuatan sinyal **relatif**, bukan jarak. Bunyi makin rapat = makin dekat.
  Akhir kode tag yang dicari (*Tag …ABCDEF*) tampil di kartu roll (atau di bawah petunjuk bila diketik).
- **Cara lama** (cincin kekuatan saja, tanpa titik arah; petunjuk *Makin dekat, terus maju* / *Menjauh, putar arah*):
  hanya bila **alat tidak mendukung radar** — SDK menolak radar, atau tidak ada arah hadap (kompas) sama sekali dalam
  **4 detik** — dengan pesan *Radar arah tidak tersedia di alat ini — memakai kekuatan sinyal saja*; berlaku untuk layar itu.
  Bila radar gagal mulai karena hal sementara (SDK lambat menjawab), pesan *Radar belum bisa dimulai…* dan tahan picu
  berikutnya mencoba radar lagi.
- **Tautan di bawah petunjuk:** *Pakai kekuatan sinyal saja* — beralih manual ke cara lama (mis. radar terus "Belum ada
  bacaan" padahal roll di depan alat); *Coba radar lagi* — kembali ke radar (juga sesudah pesan "tidak tersedia"). Saat
  sedang mencari, pencarian langsung dimulai ulang dengan cara yang dipilih.
- Tombol picu: tahan = cari, lepas = berhenti (atau tekan untuk mulai/berhenti pada mode toggle). Daya/jarak cari
  mengikuti profil mode Cari (K-RFID-14), tidak berubah.

## 5a. Info roll · Ubah data · Cetak ulang label (sejak 0.5.0-lab)
Data roll sama dengan popup "perjalanan roll" di ERP (satu sumber). Membuka info **tidak** mencatat pindai.
- **Membuka:** ubin **Info roll** di Beranda → tahan picu di dekat tag roll lalu lepas (atau ketik / pindai nomor roll di
  label); ketuk baris roll di layar pindai dokumen (tahan lama tetap = Cari roll); tombol **Info** di kepala Cari roll.
  Di layar Info, tombol picu selalu membaca **roll terdekat** — dekatkan alat ke roll lain untuk melihat roll itu.
  Daya baca = preset **Dekat** profil (baris `rfid.range.roll_info`, tanpa baris sendiri = baris `default`); tag terkuat
  dipilih hanya bila jelas lebih kuat (selisih `write.min_rssi_gap_db`, sama dengan tulis tag) — sinyal mirip →
  *Terbaca N roll dengan sinyal mirip…*: dekatkan alat ke satu roll saja.
- **Kartu:** nomor roll, kain, **qty besar** (sisa panjang), status, *Label perlu dicetak ulang* (bila qty/lot/grade
  berubah sejak label dicetak), Lot (teks lot persis di kain), Grade, gudang · rak, pemilik, *Tag …ABCD1234*, catatan.
- **Tab Riwayat** (terbaru di atas: masuk, potong, status, pindah, koreksi, QC, cetak/tag, gate & pindai, cek muat) dan
  **tab Dokumen** (PO/GRN, BMM, SO, surat jalan, BKM, transfer, antar-PT, retur, makloon, koreksi, job cetak, induk/anak
  potong) dengan status dari ERP.
- **Ubah data** (izin `inventory.correct_roll`; hanya roll di gudang yang tidak dipesan — selain itu tombol mati beserta
  alasannya): ubah qty (satuan roll, koma boleh: *52,5*), lot, grade, rak (ketik kode / pindai label rak), catatan, lalu
  **alasan wajib** (panjang minimal dari ERP). *Periksa & simpan* → konfirmasi **sebelum → sesudah** → *Simpan*.
  **Hanya online** (tidak masuk antrean). Qty 0 (roll habis) dicatat dari ERP, tidak dari C5.
  - *Data roll sudah berubah…* = orang lain mengubah roll ini lebih dulu: isian otomatis memakai data terbaru — isi ulang
    perubahan Anda lalu simpan lagi (tidak ada perubahan yang hilang).
  - *Roll ini sedang diubah staf lain* / *Tidak tersambung ke ERP* → tunggu sebentar lalu tekan Simpan lagi; perubahan
    yang sama **tidak tercatat dua kali**.
  - *Sudah tersimpan: …* (sebagian berlaku) → data terbaru dimuat ulang; periksa lalu simpan sisanya bila masih perlu.
- **Cetak ulang label** (izin `wms.print`, roll bertag aktif): label RFID **baru dengan tag (EPC) baru** dicetak di printer
  RFID gudang roll; ERP memensiunkan tag lama (sejak 22 Des 2026 — label teks saja di stok berchip membuat chip kosong →
  bacaan nyasar). **Cabut label lama dari roll, lalu tempel label baru**, lalu cek lewat *Verifikasi cetak* / *Cek label
  cetak* (job "Ganti tag"). Sesudah Ubah data tersimpan dan label tidak lagi sesuai, alat langsung menawarkan *Cetak ulang
  label?*. Kabar menyebut nomor job; printer belum siap/offline → peringatan dari ERP (job tetap tercatat).

## 5b. Barang Keluar — roll utuh (sejak 0.5.2-lab)
Mencatat roll yang keluar di luar dokumen jual/transfer (dijual di luar sistem, sampel, pemakaian internal, rusak, …) langsung
dari C5. ERP membuat **BKL** (Barang Keluar Manual) lewat jalur yang sama dengan form web — bukan jalur kedua. Roll selalu
keluar **utuh**; tidak ada cetak. **Hanya online.**
- **Ubin Beranda "Barang Keluar"** tampil bila akun punya izin BKL (`inventory.manual_out`) **dan** pindai (`wms.scan`).
- **Langkah 1 — isian:** pilih **PT** (hanya PT penugasan yang mode adaptasinya aktif; tidak ada → *Mode adaptasi belum aktif
  untuk PT Anda*), **gudang** (gudang alat ∩ lokasi kerja Anda yang boleh dipakai PT itu; satu-satunya pilihan terpilih
  otomatis), **tujuan** (daftar & urutan = pengaturan ERP, sama dengan form web). Tujuan bertanda *Wajib diberi keterangan*
  (mis. *Lainnya*) → isi **Keterangan**. **Penerima** boleh kosong. PT berkontrol dua orang ditandai di layar.
- **Langkah 2 — pindai & periksa:** pisahkan dulu roll yang keluar dari roll lain. **Tahan picu** di dekat tumpukan lalu lepas
  (mode tekan-tekan: tekan, tekan lagi untuk berhenti). Daya = preset **Dekat** (baris `rfid.range.manual_issue`, tanpa baris
  sendiri = baris `default`); daya selalu kembali normal sesudahnya. Sesudah lepas, ERP **memeriksa semua tag terkumpul**:
  - **Akan keluar** — per artikel/varian: jumlah roll + total (mis. *2 roll · 100,5 yd*); ketuk kelompok untuk melihat roll;
    **×** = hapus roll dari daftar (pindah ke *Dihapus dari daftar*, bisa **+** dikembalikan; pindai lagi tidak memunculkannya
    diam-diam).
  - **Tidak ikut keluar** — tag tak dikenal, roll PT/gudang lain, dipesan/dipegang dokumen lain, area dibekukan Daftar Awal,
    lebih dari 500 roll — dengan **alasan dari ERP**; tidak pernah ikut dikeluarkan.
  - Pindai lagi menambah roll (tag lama tidak dihitung dua kali). Tag bukan label KN diabaikan (disebut jumlahnya).
  - Pemeriksaan gagal (sinyal) → **Periksa ulang**.
- **Keluarkan N roll** → dialog konfirmasi (jumlah roll, total, gudang, tujuan, penerima/keterangan) → **Keluarkan**.
  - **Hasil:** nomor **BKL-…** + status: *Sudah diposting — stok sudah berkurang*, atau (kontrol dua orang aktif di PT itu)
    *Draf — harus diposting orang lain di ERP* (Operasi Gudang › Stok, Transfer & Opname › Barang Keluar Manual; stok belum berkurang).
    *Barang keluar lagi* = dokumen baru dengan PT, gudang & tujuan yang sama.
  - *Belum pasti terkirim* (sinyal putus / ERP sibuk) → daftar dikunci; tekan **Kirim ulang** — dokumen **tidak tercatat dua
    kali**. Keluar dari layar saat itu → periksa di ERP apakah BKL sudah dibuat sebelum mengulang.
  - *N roll tidak bisa keluar lagi* (roll berubah sejak diperiksa) → roll itu pindah ke *Tidak ikut keluar* dengan alasannya;
    tinjau daftar lalu Keluarkan lagi. Tidak ada dokumen yang dibuat.
  - *Draf BKL-… dibatalkan otomatis* (posting ditolak) → stok tidak berubah; **Periksa ulang** lalu tinjau.
  - Izin, periode buku tertutup, mode adaptasi mati → pesan ERP apa adanya.
- Mode simulasi (bacaan bukan dari radio) → barang keluar **tidak** dikirim.

## 6. Tulis / ganti tag (EPC dibuat sistem)
1. Lainnya › *Tulis / ganti tag roll* → pindai label roll, ketik nomor roll, *Baca tag* (tag lama terdekat), atau
   *Pilih dari daftar roll belum bertag* → *Cari roll*. Kartu roll menampilkan kain, gedung/rak, panjang, tag sekarang.
2. *Tulis tag baru* / *Ganti tag (kode baru)* → ERP membuat kode (butuh sambungan saat langkah ini).
3. **Tempel tag di roll dulu**, dekatkan alat (±5–10 cm), jauhkan tag lain → *Tulis sekarang*. Aplikasi menurunkan daya,
   memilih tag **RSSI terkuat** (menolak bila dua tag sinyalnya mirip), menulis, lalu **membaca ulang**.
4. Berhasil → konfirmasi masuk antrean (boleh offline). Tag lama tetap berlaku sampai ERP menerima konfirmasi.
   Gagal → *Coba tulis lagi (kode sama)* atau *Batalkan & catat gagal* (kode tidak dipakai).
5. Tombol picu: belum ada roll → baca tag terdekat; roll tampil → mulai tulis (tetap lewat konfirmasi).

## 7. Daftar Awal (pendaftaran ulang stok lama) — 4 langkah
Isian lengkap sama dengan HP/desktop, dipecah per langkah (penunjuk langkah di atas; langkah yang sudah lewat bisa
diketuk untuk diubah):
1. **Rak** — *Pindai label rak* atau pilih rak/bin. *Rak ini selesai didaftarkan* menandai progres rak (online).
2. **Produk** — *Pindai label pabrik* (produk, panjang, lot, nomor roll lama ikut terisi bila terbaca) atau cari SKU/nama
   di katalog yang tersimpan di alat. *Produk belum dikenali* → isi ciri kain + *Foto kain*.
3. **Panjang** — angka besar + satuan (dari ERP), *Sesuai label pabrik*, lot, dye lot, kualitas (A bawaan · B · BS · C);
   *+ Lainnya*: PT pemilik, nomor roll lama.
4. **Tag** —
   - **Mode EPC sistem** (bawaan K-OPN-05): alat menyimpan **cadangan kode tag** dari ERP (diisi ulang otomatis saat
     tersambung, ±50). Tempel tag → *Tulis tag & simpan* (atau pemicu) → tulis + baca ulang → roll masuk antrean sebagai
     "tag sudah ditulis". Bisa offline selama cadangan ada; layar memperingatkan bila hampir habis.
   - **Mode EPC bawaan**: *Baca tag* (tag terkuat; ditolak bila beberapa tag berdekatan) → *Simpan roll*.
- Tombol picu: langkah 1–3 = *Lanjut*, langkah 4 = tulis/baca tag (jeda anti-dobel ±0,8 dtk).
- Setelah simpan, roll berikutnya mulai di langkah **Panjang** (rak, produk, satuan, PT, lot tetap terisi).
- Kartu *Roll terakhir di alat ini* menampilkan status per roll (Menunggu / Diterima / Bermasalah + pesan ERP).

## 8. Offline & antrean kirim
- Status koneksi & antrean selalu tampil di Beranda; layar pindai menampilkan pil *Online / Offline*.
- Semua kiriman disimpan di alat **sebelum** dikirim, lalu dikirim otomatis (coba ulang bertahap 2 dtk → 5 mnt) dengan
  **ID yang sama** — kirim ulang tidak menggandakan efek di ERP.
- **Antrean kirim** (Lainnya): label *Menunggu · Terkirim · Bermasalah · Ditolak · Tertahan · Diarsipkan*, jenis
  kiriman, waktu **WIB**, operator; *Kirim sekarang*; *Tinjau (perlu PIN)* untuk item tertahan/bermasalah — kirim ulang
  dengan ID sama atau arsipkan (bukti tidak dihapus); ekspor JSON untuk teknisi.
- **Bermasalah** = ERP menolak karena keadaan berubah saat offline (dokumen sudah ditutup, roll sudah pindah/status
  berubah). Tidak diulang otomatis; tindak lanjut lewat supervisor/ERP.
- Daftar yang diharapkan di alat adalah **salinan baca** (bukan stok). Muat ulang saat tersambung; layar memperingatkan
  bila sudah lebih tua dari profil (bawaan 12 jam).

## 8a. Pembaruan seketika
Sejak versi 0.2.0-lab, layar ikut berubah **dalam 1–2 detik** saat ada perubahan di ERP, tanpa menekan *Muat ulang*:
- **Beranda** — jumlah dokumen per jenis tugas.
- **Daftar tugas** — dokumen baru, dokumen yang selesai/ditutup di web (hilang dari daftar), dan label
  *Sedang dikerjakan …* saat operator lain membuka dokumen yang sama.
- **Layar pindai** — daftar roll yang diharapkan dan label *Sedang dikerjakan*. Bacaan yang belum terkirim dan draf
  pindaian **tidak disentuh**; bila sedang memindai, pembaruan menunggu sampai pemindaian berhenti.
- **Kirim makloon** (0.3.0-lab) — alat juga mendengar perubahan Order Makloon di web (topik `makloon-orders`): daftar
  kirim baru/diubah/dibatalkan muncul di Beranda, daftar tugas, dan layar pindai.

Yang perlu diketahui:
- Sambungan seketika **hanya berjalan selama aplikasi tampil di layar**. Layar dimatikan atau aplikasi di latar =
  sambungan ditutup; saat dibuka lagi, sambungan menyala dan daftar langsung disegarkan.
- Bila sambungan putus atau ERP mematikannya, alat otomatis kembali ke pembaruan berkala seperti sebelumnya
  (Beranda 60 dtk, daftar tugas 30 dtk, layar pindai 60 dtk). Saat sambungan seketika aktif, pembaruan berkala ini
  hanya cadangan setiap **5 menit**.
- Tidak ada pengaturan atau izin Android baru yang perlu diberikan; tidak ada yang perlu dilakukan operator.
- Mode offline tidak berubah: tanpa sinyal, alat memakai daftar terakhir dan antrean kirim seperti biasa.

## 9. Diagnostik (PIN)
Uji meja (init SDK, baca, tulis, barcode, daya, session, cari tag, baterai, kode tombol), ekspor JSON, mode simulasi,
penimpaan daya/session/mode pemicu lokal, ambil ulang profil ERP, provisioning ulang. **Mode simulasi**: tanpa radio;
bukti berlabel simulasi; ERP menolak simulasi untuk tiba/terima/daftar (mutasi stok).
