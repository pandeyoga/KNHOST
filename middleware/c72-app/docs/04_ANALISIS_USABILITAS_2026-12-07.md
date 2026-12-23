# 04 — Analisis usabilitas & cacat handheld (7 Des 2026)

Pertanyaan uji: **apakah operator langsung tahu (1) tugasnya apa, (2) mana yang harus didahulukan, (3) di mana
mengerjakannya, (4) kapan selesai, dan (5) apa yang harus dilakukan bila ada masalah** — terutama kasus tidak ideal
(roll yang tidak seharusnya ikut naik truk saat cek muat).

Dasar: kode ERP (`backend/services/handheld_tasks.py`, `handheld_sync.py`, `loading_check_service.py`,
`transfer_receipt_service.py`, `putaway_order_service.py`, `shipment_service.py`) dan aplikasi (`middleware/c72-app`,
commit `c2eded21`), uji di Chainway C5 ke ERP lokal. Tingkat: **Kritis** (data salah / pengiriman terhambat tanpa
sebab jelas) · **Tinggi** · **Sedang** · **Rendah**. "Bukti" = berkas:baris saat analisis.

## Ringkasan
| # | Tingkat | Temuan | Pihak |
|---|---|---|---|
| U-12 | Kritis | Ulang cek muat/opname: roll yang dulu terkirim dianggap "Diterima ERP" & tidak dikirim ke sesi baru | Handheld |
| U-13 | Kritis | Roll asing saat cek muat: 1 tag asing → TIDAK BERSIH & kirim diblokir; di alat hanya oranye, tanpa bunyi & identitas | Handheld + keputusan |
| U-01 | Kritis | Nomor & asal transfer tampil kode internal (`trn_…`, `wh_…`) — juga di produksi | ERP |
| U-14 | Tinggi | Tidak bisa mengulang pindai / membuang bacaan nyasar sebelum kirim | Handheld + keputusan |
| U-15 | Tinggi | Hasil Selesaikan tampil kode mentah (`with_issues`) tanpa langkah berikut | Handheld |
| U-02 | Tinggi | Progres kartu selalu 0 untuk transfer, cek muat, opname, cek label | ERP |
| U-03 | Tinggi | "Stock opname 5" = jumlah gedung, bukan tugas — angka Beranda menggelembung | ERP |
| U-05 | Tinggi | Cek muat muncul walau SO masih diambil — tidak ada tanda "siap muat" | ERP + Handheld |
| U-08 | Tinggi | Terima barang (putaway): tidak ada tujuan rak; roll tiba tanpa rak | Keputusan |
| U-09 | Tinggi | Transfer masuk: ERP mendukung rak tujuan, aplikasi selalu mengirim kosong | Handheld |
| U-21 | Tinggi | Tidak ada bunyi untuk roll asing / dokumen lengkap; bunyi mati di mode senyap | Handheld |
| U-07 | Sedang | Tombol "pindai surat jalan" salah — SJ baru dibuat saat dispatch | Handheld (kesalahan saya) |
| U-04, U-06, U-10, U-11, U-16–U-20, U-22, U-24 | Sedang | Status membingungkan, urutan, lokasi cek muat/opname, penugasan, notifikasi, istilah, cache | Campuran |

## A. Referensi & data tugas (ERP → handheld)
**U-01 · Kritis · ERP — nomor & asal transfer salah field.** Daftar & dokumen transfer membaca `transfer_number`/`number`
dan `source_warehouse_name` (`handheld_tasks.py:106-107`, `:273-274`), padahal nomor tersimpan di `code` (TRF-…,
`routers/transfers.py:232`) dan nama gudang asal tidak pernah disimpan di dokumen (sudah dicatat INV-AGING-01,
`approval_backlog_service.py:361-365`). Akibat: operator melihat `trn_9c20fb114d6b` & "Dari wh_5adb7c2bc5c2" — tidak bisa
mencocokkan dengan surat transfer fisik. **Perbaikan:** `code` lalu nama gudang dari koleksi `warehouses`.

**U-02 · Tinggi · ERP — progres kartu selalu 0.** `done` dikirim 0 tetap untuk transfer (`:108`), cek muat (`:137`),
opname (`:155`), cek label (`:167`). Kartu "0 / 25 roll" walau separuh sudah dipindai — operator lain mengira belum
disentuh. **Perbaikan:** hitung dari sesi terbuka (`matched_count`) / penerimaan per roll.

**U-03 · Tinggi · ERP — opname per gedung selalu tampil.** `_list_cycle` membuat satu "dokumen" untuk SETIAP gedung
cakupan (`:142-158`) walau tidak ada jadwal opname; status `open` berlabel **"Terbit"** (`:27`). Beranda menampilkan
"Stock opname 5" dan badge Tugas ikut naik — operator mengira ada 5 tugas. **Perbaikan:** tampilkan hanya sesi berjalan /
opname yang dijadwalkan; label "Belum dimulai".

**U-04 · Sedang · ERP — label status membingungkan.** Cek muat berlabel "Pengambilan" (`picking`) — artinya *belum siap
muat*; status campuran baris dipaksa "picking" (`:137`). "Terbit" untuk opname belum mulai. **Perbaikan:** kosakata
operator: *Belum siap muat · Siap muat · Sedang dicek · Selesai*.

**U-05 · Tinggi · ERP+Handheld — kesiapan muat tidak terlihat.** Daftar cek muat hanya membuang status selesai &
`scheduled` (`:115`); SO yang masih diambil ikut tampil tanpa pembeda. Operator bisa mulai cek muat sebelum barang
lengkap di area muat → hasil "kurang". **Perbaikan:** kirim `ready` (semua baris staging/packed) + urutkan siap muat dulu.

**U-06 · Sedang · ERP — urutan & waktu.** Putaway, transfer, cek muat diurutkan **terbaru dulu** (`:85,102,123`); tidak
ada tanggal kirim/jadwal muat di kartu. Dokumen lama/mendesak tenggelam. (Catatan: "jadwal muat 14.00" di mockup kanvas
adalah contoh — datanya belum dikirim ERP.) **Perbaikan:** urut menurut tanggal kirim/umur, tampilkan "Kirim hari ini".

**U-07 · Sedang · Handheld — referensi cek muat = SO, bukan SJ.** Nomor Surat Jalan (SJ-####) baru dibuat saat
**dispatch** (`shipment_service.py:6`, `routers/outbound_picking.py:579`), dan dispatch mensyaratkan cek muat bersih.
Tombol "Pindai barcode surat jalan / SO" (TaskListActivity) & panduan §3 menyesatkan. **Perbaikan:** "Pindai barcode SO
/ dokumen". Referensi per jenis: Cek muat = **SO × gedung**; Transfer = **TRF**; Terima barang = **PA**; Opname = gedung;
Cek label = nomor print job; Daftar Awal = **REG**; Potong sampel = SO sampel.

**U-20 · Sedang · ERP — batas daftar.** Ringkasan menghitung s.d. 300 dokumen, daftar default 100
(`handheld_tasks.py:70`, `routers/handheld.py tasks_summary`) — angka chip bisa lebih besar dari isi daftar.

## B. Di mana mengerjakan (lokasi)
**U-08 · Tinggi · Keputusan — Terima barang tanpa tujuan rak.** Baris PA tidak membawa rak (`:243-245`); saat tiba roll
ditaruh dengan `bin_id: None` (`putaway_order_service.py:455`). Handheld hanya "konfirmasi tiba" — tidak ada langkah
"taruh di rak X". Operator tidak tahu ke mana roll dibawa, dan ERP tidak tahu posisi roll sampai ada penataan terpisah.
**Perlu keputusan:** apakah handheld ikut langkah taruh-ke-rak (pindai label rak → konfirmasi), atau tetap di web?

**U-09 · Tinggi · Handheld — rak tujuan transfer tidak dipakai.** ERP menerima `bin_id` saat penerimaan transfer
(`transfer_receipt_service.py:431`) dan dokumen handheld sudah membawa daftar `bins` tujuan (`handheld_tasks.py:277`),
tetapi aplikasi selalu mengirim rak kosong (ScanActivity `doEnqueue` → `Outbox.batch(…, "", …)`). **Perbaikan:**
langkah "Taruh di rak" (pindai label rak / pilih) sebelum konfirmasi terima.

**U-10 · Sedang · ERP — cek muat tanpa lokasi.** Baris cek muat hanya `sku, product_name` (`_session_rows`, `:348-351`):
tanpa rak/area muat, tanpa panjang. Operator yang mencari roll kurang tidak tahu harus ke mana (selain Cari sinyal).

**U-11 · Sedang · ERP+Handheld — opname tanpa pembagian area.** Satu sesi per gedung, tanpa zona/rak & tanpa tanda rak
yang sudah disapu — operator tidak tahu area mana yang belum (Daftar Awal sudah punya "rak selesai", opname belum).

## C. Kasus tidak ideal — roll yang tidak seharusnya naik truk
Alur nyata hari ini, langkah demi langkah:
1. Roll asing ikut terbaca → di alat masuk **"Tag lain"** (oranye), **tanpa bunyi**, hanya kode chip `E280-…`.
2. Operator menekan *Kirim* → tag asing ikut terkirim sebagai bukti. ERP membalas `extra` tanpa identitas roll
   (`handheld_sync.py:328`); sesi ERP hanya bisa bertambah (`scanned_epcs`).
3. *Selesaikan* → hasil **`with_issues` (TIDAK BERSIH)** (`loading_check_service.py:142`) → dispatch ditolak:
   "Final Loading Check TIDAK BERSIH (missing …, extra …) — ulangi check atau perbaiki muatan" (`:358-361`).
4. Alat menampilkan "Dokumen selesai. Hasil ERP: with_issues" (kode mentah) — tanpa arahan.
5. Operator mengeluarkan roll asing lalu *Mulai sesi* lagi → **U-12**: roll yang dulu sudah terkirim tampil "Diterima
   ERP" dan **tidak dikirim** ke sesi baru → ERP menganggapnya kurang → TIDAK BERSIH lagi. Jalan keluar satu-satunya:
   override supervisor di web.

**U-12 · Kritis · Handheld — status lokal tidak per sesi.** Catatan "sudah terkirim" disimpan per (jenis, dokumen,
kode) — `doc_codes` (`SqliteStore.java:40,137`) — tidak menyertakan sesi dan tidak pernah dihapus. `DocMatcher` memakai
catatan itu untuk menandai baris **DONE** dan mengeluarkan EPC dari kiriman (`DocMatcher.java:85,95`,
`SyncEngine.localState:148-157`). Berlaku juga untuk **stock opname** (dokumen = gedung yang sama tiap bulan) dan
verifikasi cetak ulang. Dibuktikan dari kode; belum direproduksi di alat (ERP lokal tidak punya SO cek muat RCM).
**Perbaikan:** kunci per sesi (`session_id`) / bersihkan saat sesi berganti; uji host untuk skenario "ulang sesi".

**U-13 · Kritis · Handheld + keputusan — roll asing tidak menonjol.** Satu bacaan asing — termasuk **bacaan nyasar**
dari roll tetangga di area muat — memblokir pengiriman, tetapi alat tidak memperingatkan. **Perbaikan handheld:** khusus
cek muat, "Tag lain" → **"Roll asing"** merah + bunyi peringatan + getar; tampilkan nomor roll/kain/rak (lookup ERP per
EPC; perlu tambahan field SO pemilik roll di `lookup`); dialog Kirim/Selesaikan menyebut "hasil TIDAK BERSIH, kirim
diblokir". **Keputusan pemilik (aturan bacaan nyasar):** bolehkah operator mengecualikan bacaan nyasar (bukti Cari +
alasan + tercatat, ditinjau supervisor), atau tetap ketat?

**U-14 · Tinggi · Handheld — tidak ada "Ulangi pindai".** Pembaca hanya bertambah selama dokumen dibuka; tidak ada
tombol membuang bacaan sebelum kirim. Setelah roll asing dikeluarkan dari truk, bacaannya tetap ikut terkirim.
**Perbaikan:** "Ulangi pindai (hapus bacaan di alat)" untuk bacaan yang belum terkirim.

**U-15 · Tinggi · Handheld — hasil akhir mentah & tanpa langkah berikut.** `ScanActivity.onSynced` menampilkan
`"Hasil ERP: " + result` (clean / with_issues / manual_unverified / simulated). **Perbaikan:** BERSIH → "boleh dikirim,
serahkan ke admin untuk buat SJ"; TIDAK BERSIH → "N kurang, M asing — keluarkan roll asing / cari roll kurang, lalu ulang
cek muat" + tombol *Ulang cek muat*.

**U-16 · Sedang · Handheld — roll kurang yang memang tidak ada.** Tidak ada arahan bila roll yang diharapkan tidak ada
di area muat (salah ambil / belum dipindah): "Cari" saja, tanpa "lapor supervisor" atau keterangan.

## D. Menemukan tugas & bekerja bersama
**U-17 · Sedang** — Tidak ada pemberitahuan tugas baru; angka Beranda hanya diperbarui saat layar dibuka.
**U-18 · Sedang** — Tidak ada penugasan per operator: semua operator gedung melihat semua dokumen; tidak ada tanda
"sedang dikerjakan Budi" (sesi cek muat dipakai bersama).
**U-19 · Rendah** — Istilah handheld vs web berbeda (Terima barang ↔ Putaway Order; Cek muat SO ↔ Final Loading Check;
Tag lain ↔ extra/Lebih). Perlu glosarium satu halaman supaya supervisor & operator memakai kata yang sama.
**U-24 · Sedang** — Cache daftar tugas, ringkasan, dan pilihan gedung disimpan per alat, bukan per operator, dan tidak
dihapus saat keluar — operator berikutnya (offline) melihat daftar & angka operator sebelumnya.

## E. Sinyal & pemahaman
**U-21 · Tinggi** — Bunyi yang ada: roll dokumen terbaca, label cocok, tulis berhasil (pendek); ERP menolak, tulis gagal,
label tidak cocok, isian kurang (galat); Cari roll (makin rapat). **Tidak ada:** roll asing, "semua roll lengkap",
sesi/koneksi. Nada memakai volume notifikasi (`BaseActivity`, `STREAM_NOTIFICATION`) → **mati di mode senyap** (getar
tetap). **Perbaikan:** 4 nada khas (tit · tet-tet peringatan · nada selesai · galat panjang) di volume yang tidak ikut
senyap, bisa diatur di Diagnostik.
**U-22 · Sedang** — Tidak ada panduan di aplikasi (kartu "cara pakai" per jenis tugas) dan mode latihan tersembunyi di
Diagnostik ber-PIN. Usul: kartu 3 langkah saat pertama membuka jenis tugas + kartu laminasi + uji coba 1–2 operator.
**U-23 · Rendah (perangkat)** — Jam & zona C5 salah saat datang → waktu antrean & bukti salah (setel WIB otomatis).

## G. Keputusan pemilik (7 Des 2026) & status perbaikan
**Keputusan:**
1. **Bacaan nyasar saat cek muat: KETAT** — setiap tag asing = hasil tidak bersih; operator tidak boleh mengecualikan.
   Jalan keluar hanya mengeluarkan roll asing lalu mengulang (atau override supervisor di web).
2. **Terima barang (putaway): penataan ke rak tetap di web.** Handheld hanya konfirmasi tiba + pesan "penataan rak oleh
   admin di web".
3. **Terima transfer: rak tujuan WAJIB**, bisa otomatis (saran ERP) atau manual (pindai label rak / pilih), dan operator
   harus tahu rak penuh atau tidak (kapasitas = jumlah roll).
4. **Tugas per lokasi, semua boleh melihat semua dokumen**, status harus jelas: dokumen yang sedang dibuka operator lain
   diberi label supaya tidak dikerjakan dobel (penanda, bukan kunci).

**Pertanyaan pemilik — apakah tugas realtime?** Sebelum perbaikan: kiriman alat → ERP otomatis ±15 dtk, tetapi daftar
tugas/Beranda/dokumen hanya diperbarui saat layar dibuka atau muat ulang manual. Sesudah: daftar tugas menyegar sendiri
tiap 30 dtk, Beranda tiap 60 dtk, dokumen terbuka tiap 60 dtk saat tidak memindai, penanda "sedang dikerjakan" dikirim saat
dokumen dibuka + tiap 60 dtk (kedaluwarsa 3 menit tanpa sinyal). Ini **mendekati realtime (≤1 menit), bukan push**.

**Status (belum di-commit saat ditulis):**
| Temuan | Perbaikan |
|---|---|
| U-01 | ERP: nomor = `code` TRF, asal = nama gudang (`handheld_tasks.transfer_no`, `wh_names`) |
| U-02 | ERP: progres kartu dari penerimaan per roll / sesi terbuka (transfer, cek muat, opname, cek label) |
| U-03/U-04 | ERP: opname tanpa sesi berlabel "Belum dimulai" & tidak dihitung tugas (`counts_as_task`) |
| U-05/U-06 | ERP: `ready` + label "Siap muat / Belum siap muat · masih diambil / Di area muat", `ship_date`, urut siap & tanggal kirim |
| U-07 | Handheld: "Pindai barcode SO / dokumen"; panduan diperbaiki |
| U-09 + keputusan 3 | ERP: daftar rak + isi/kapasitas/penuh + saran `placement_rules.recommend`; tolak rak kosong/penuh di jalur handheld (`handheld_sync._receive_bin_block`). Handheld: kartu Rak tujuan (otomatis/pilih/pindai label), tombol terima dikunci bila rak belum dipilih / penuh / tidak cukup |
| U-10 | ERP: baris cek muat/opname membawa rak, panjang, satuan, lot |
| U-12 | Handheld: `SyncEngine.rollSession` + `Store.clearDocCodes` — status lokal per sesi; sesi baru → bacaan & status lama dibuang (uji host 6 butir) |
| U-13 + keputusan 1 | Handheld: "Roll asing" merah + nada peringatan + getar; identitas via `POST /api/handheld/identify` (nomor roll, kain, SO pemilik, rak); dialog Kirim/Selesaikan menyebut "TIDAK BERSIH, kirim diblokir" |
| U-14 | Handheld: tautan "Ulangi pindai" (hapus bacaan yang belum terkirim) |
| U-15 | Handheld: hasil akhir dalam bahasa operator + langkah berikut; tombol "Ulang cek muat" |
| U-17/U-18 + keputusan 4 | ERP: `POST /api/handheld/presence` + `working` di daftar & dokumen; Handheld: label "Sedang dikerjakan …", konfirmasi sebelum membuka, muat ulang otomatis |
| U-21 | Handheld: 4 nada (OK · peringatan · selesai · galat) + pola getar, volume media (tidak mati di mode senyap) |
| U-22 | Handheld: kartu "Cara …" 3 langkah per jenis tugas (+ nama di web) |
| U-24 | Handheld: cache daftar, ringkasan, pilihan gedung dihapus saat keluar |
| U-08, U-11, U-16, U-19, U-20 | Belum: putaway rak tetap web (keputusan 2); opname per zona, arahan roll kurang, glosarium, batas 100 vs 300 |

## F. Usulan urutan kerja
1. **Handheld, tanpa keputusan baru:** U-12 (kunci per sesi + uji host), U-15, U-14 (bacaan belum terkirim), U-07,
   U-21, U-13 bagian tampilan & bunyi, U-09 (rak tujuan transfer), U-24, kartu cara pakai (U-22).
2. **ERP (perbaikan kecil di `handheld_tasks.py`):** U-01, U-02, U-03/U-04, U-05/U-06 (field siap muat & tanggal kirim),
   U-10 (rak/panjang di baris cek muat), lookup EPC + SO pemilik untuk U-13.
3. **Perlu keputusan pemilik:** aturan bacaan nyasar di cek muat (U-13/U-14); putaway ke rak lewat handheld (U-08);
   rak wajib saat terima transfer (U-09); penugasan per operator (U-18); opname per zona/rak (U-11).
