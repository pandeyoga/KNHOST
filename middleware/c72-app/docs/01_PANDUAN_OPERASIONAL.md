# 01 — Panduan operasional KN Handheld (0.2.0-lab)

Untuk operator gudang, supervisor, dan admin gudang. Istilah layar mengikuti ERP (Putaway Order, Final Loading Check,
Stock Opname, Daftar Awal, roll, EPC). Tampilan mengikuti aplikasi HP ERP (app bar biru "Halo, nama", kartu, tab bawah).
**LAB:** sudah diuji di Chainway C5 ke ERP lokal (7 Des 2026); commissioning lengkap per unit tetap lewat dokumen 03.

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
1. Arahkan alat ke tumpukan roll, **tahan tombol picu** (atau *Mulai pindai* di kartu atas), sapu pelan; lepas = berhenti.
   Mode *toggle* (tekan sekali mulai, sekali berhenti) bisa dipilih di Diagnostik.
2. Kartu atas: cincin progres (terbaca dari diharapkan) + kalimat **Tinggal N roll lagi**. Tiap roll dokumen yang baru
   terbaca **berbunyi + bergetar** dan muncul kabar hijau "R-… terbaca".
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
| Transfer masuk | Hanya roll transfer itu yang diterima; aturan gudang tujuan dievaluasi ulang ERP (ditolak → konflik per roll). |
| Potong sampel | Pindai roll induk (tag terkuat / label), isi panjang (+ alasan bila bukan saran FIFO), *Potong sekarang* (butuh sambungan). Roll potongan lahir **tanpa tag** → aplikasi menawarkan *Tulis tag*. |
| Stock opname | Sapu seluruh gudang; *Tag lain* = salah lokasi / EPC asing. Opname tidak mengubah stok otomatis. |
| Cek label cetak | Cocokkan EPC chip label tercetak dengan print job. Teks label yang benar ≠ chip benar. |

**Nada kerja** (volume media — tetap terdengar walau mode senyap; getar menyertai): *tit* = roll dokumen terbaca ·
*tet-tet* = peringatan (roll asing, operator lain di dokumen ini) · nada naik = semua roll lengkap / dokumen bersih ·
nada panjang = galat (ERP menolak, tulis gagal, tidak bersih).

## 5. Cari roll (sinyal)
- Dari tombol *Cari* (roll tampil: nomor, kain, rak) atau tab *Cari roll* (ketik nomor roll / kode tag).
- Cincin + angka **0–100** = kekuatan sinyal **relatif**, bukan jarak. Arah: *Makin dekat, terus maju* / *Menjauh, putar
  arah* / *Sangat dekat — di sini*. Bunyi makin rapat = makin dekat.
- Tombol picu: tahan = cari, lepas = berhenti (atau tekan untuk mulai/berhenti pada mode toggle).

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
