# Supaya pintu ganda tidak kambuh

## Untuk pemilik

**Mengapa aturan "satu pintu" sejak 25 Desember tidak cukup.** Aturannya benar, tetapi tidak ada yang memaksanya.
* Dalam dua hari sesudah aturan itu ditulis, lahir 16 jalan simpan baru. Tujuh di antaranya menambah jalan untuk
  pekerjaan yang jalannya sudah banyak dan aturannya sudah berbeda-beda.
* Sejak 30 November lahir 241 jalan simpan baru dan **tidak satu pun jalan lama ditutup**.
* Aturannya berkata "cari dulu", padahal tidak ada daftar yang bisa dicari. Setiap sesi AI mulai tanpa ingatan, mencari dengan kata yang berbeda, lalu yakin belum ada.
* Pemeriksa yang ada hanya jalan bila ada yang ingat menjalankannya. Satu pemeriksa yang jalan sendiri **tidak pernah lulus sejak 14 Oktober, lebih dari
  1.100 kali jalan**, dan semua pekerjaan tetap masuk karena merahnya tidak menahan apa pun.

**Yang diusulkan**
1. **Buku daftar pekerjaan.** Isinya 747 pekerjaan dari audit ini: usulan pintu resminya, siapa yang memakainya, dan untuk uang dan stok cara membatalkannya. AI
   wajib mencari di buku ini, dan mesin memeriksanya.
2. **Penjaga yang menahan.** Kode yang membuat pintu kedua ditahan sebelum sampai ke server. Masalah lama dicatat dan tidak menahan, tetapi jumlahnya hanya boleh turun.
3. **Kartu satu halaman sebelum membuat fitur:** pekerjaan apa, pintunya mana, siapa lagi yang memakai, cara batalnya, cara lama mana yang ditutup.
4. **Pekerjaan baru dan pintu tambahan hanya dengan jawaban Anda.** AI bertanya dengan kata sehari-hari; jawaban Anda disimpan dengan tanggalnya.

**Keadaan hari ini.** Angka inilah yang Anda pantau tiap minggu; semuanya harus turun.

| Yang dihitung | Hari ini |
|---|---|
| Pekerjaan yang pintunya lebih dari satu dan aturannya berbeda | 252 |
| Jalan lama yang masih terbuka tetapi tidak dipakai siapa pun | 117 |
| Uang atau stok yang bisa dicatat tetapi tidak bisa dibatalkan | 41 pekerjaan |
| Tempat yang mengubah stok, harga pokok, atau tagihan di luar pintunya | 109 |
| Angka yang tampil di banyak tempat tanpa ada yang membandingkan | 73 |
| Pesan yang menyuruh menekan tombol yang tidak ada | 10 |
| Sakelar pengaturan yang tidak berpengaruh apa pun | 5 |

**Yang tidak bisa dijaga mesin:** apakah aturannya sendiri benar, apakah orang gudang mengerti layarnya, dan AI yang memberi nama baru untuk pekerjaan lama. Yang
terakhir dijaga oleh Anda: setiap "pekerjaan baru" muncul di daftar yang harus Anda baca.

**Yang perlu Anda putuskan**
1. Setuju penjaganya menahan kiriman kode, bukan hanya memperingatkan? *Saran: ya, tetapi hanya untuk masalah baru.*
2. Setuju pintu lama ditutup bersamaan dengan lahirnya pintu baru, tanpa "nanti saja"? *Saran: ya.*
3. Mulai dari pekerjaan mana Anda mau menyetujui pintu resminya? *Saran: uang keluar, uang masuk, dan stok masuk; 20 pekerjaan dulu.*
4. Kode aplikasi ini **bisa dibaca siapa pun di internet**. Apakah itu disengaja? Jawabannya juga menentukan biaya pemeriksaan otomatis di GitHub (bagian 5).

---

## 0. Keadaan pemasangan (PP-01, 28 Des 2026)

Pemilik menyetujui P1 sampai P4. Kedelapan pemeriksa sudah pindah dari `alat/pemeriksa/` ke `scripts/guardrails/` dan terdaftar di `scripts/gate.sh`. Bagian 3 di bawah
mencatat angka purwarupanya; angka yang berlaku ada di `memory/INVARIANTS.md` dan keluaran `python scripts/guardrails/verify_satu_pintu.py`.

| Nama di dokumen ini | Nama terpasang (`scripts/guardrails/`) |
|---|---|
| `jalankan_semua` | `verify_satu_pintu.py` (semuanya, satu proses) |
| (a) `periksa_pekerjaan` | `verify_pintu_pekerjaan.py`, juga `--cari <kata>` |
| (b) `periksa_alamat_yatim` | `verify_pintu_alamat_yatim.py` |
| (c) `periksa_tanpa_batal` | `verify_pintu_tanpa_batal.py` |
| (d) `periksa_penulis_kolom` | `verify_pintu_penulis_kolom.py` |
| (e) `periksa_pengaturan` | `verify_pintu_pengaturan.py` |
| (f) `uji_angka_sama` | `verify_pintu_angka_sama.py` |
| (g) `periksa_pesan_penolakan` | `verify_pintu_pesan_penolakan.py` |
| (h) `periksa_penjaga` | `verify_pintu_penjaga.py` |
| `registri/` | `data/satu_pintu/` |
| `garis_dasar/` | `baselines/satu_pintu/` |
| `usulan/KARTU_PEKERJAAN.md` | `docs/kartu/TEMPLAT.md` |

**Seandainya sudah terpasang** (`python alat/putar_ulang.py`). Dari 20 commit terakhir yang menyentuh kode aplikasi, satu ditahan: `6b94c892`, permintaan QC di pesanan. Alamatnya
memang cara ke-11 untuk membuat SPK periksa; dua penahanan lainnya di commit itu hilang sendiri 25 menit kemudian saat layarnya menyusul. Ditambah 14 commit lebih lama yang
kebanyakan menambah alamat simpan, sesudah didaftarkan ada 29 penahanan: 16 pintu tambahan, 4 tulisan di luar pintu atau tanpa cara batal, dan 9 yang hanya karena server dikirim lebih dulu dari
layarnya. Empat dari 16 pintu tambahan itu langkah di dokumen yang sama, jadi cukup ditulis `langkah`. Lima jenis salah tuduh yang ditemukan sudah dibetulkan dan masing-masing punya kasus
di `--self-test`.

Belum dipasang, menunggu pemilik: bagian AGENTS.md, pengait git dan Claude Code, serta pemeriksaan di GitHub (`usulan/`, jalurnya sudah disesuaikan). Selama itu penjaganya
hanya menahan bila gate dijalankan.

## 1. Mengapa aturan tertulis tidak cukup: buktinya

| Bukti | Sumber |
|---|---|
| 25 → 27 Des: 1.318 → 1.334 alamat simpan, 16 baru, 0 ditutup. Tujuh dari 16 menempel ke pekerjaan yang dinilai audit "merusak" | membandingkan rute di `61b00818` (commit yang menulis aturannya) dengan `HEAD` |
| 30 Nov → 27 Des: 1.093 → 1.334, 241 baru, 0 ditutup | `fde6ffdc` dengan `HEAD` |
| Dalam dua hari yang sama lahir 3 penulis kolom penting baru di luar pintunya dan 2 pesan yang menunjuk tombol yang tidak ada | pemeriksa (d) dan (g) diputar ulang |
| `secret-scan` di GitHub: 1.131 jalan sejak 14 Okt 21.00 WIB, 0 berhasil. Cabang `main` tidak dilindungi | `gh api …/actions`, `…/branches/main` |
| Pemasang pengait sudah ada sejak lama (`scripts/install_hooks.sh`), tidak disebut di AGENTS.md, tidak terpasang di salinan ini, dan tidak bisa dipakai karena menjalankan pemindai yang merah tadi | `ls .git/hooks`, isi skripnya |
| Tanda terima gate terakhir di repo: 27 Sep 2026, mode cepat | `memory/GATE_RECEIPT.md` |
| INV-STATUS-01 hijau 0, tetapi daftarnya hanya 25 koleksi. Status tagihan pemasok ditulis langsung dari 18 fungsi tanpa terlihat | pemeriksa (d) |

Yang adil disebut: kebanyakan temuan memang lebih tua dari aturannya. Hanya 2 dari 717 temuan yang seluruh buktinya berada di baris yang ditulis sesudah 25 Des. Aturan
itu juga berhasil di satu tempat: jenis kas yang pembatalannya tidak lewat pintu resmi turun dari 24 menjadi 16 dalam dua hari, justru di bagian yang pintunya
punya nama (`kas_void_klaim`) dan punya pemeriksa.

Kesimpulannya: aturan bekerja bila **pintunya punya nama yang bisa dicari** dan **ada mesin yang menahan**. Dua hal itulah yang ditambahkan di sini.

## 2. Dua belas sebab dan pencegahnya

Huruf menunjuk pemeriksa di bagian 3. "Detik" diukur di mesin yang sedang sibuk; semuanya bersama-sama 79–95 detik karena kode dibaca sekali.

### 1. Aturan dipasang di tombolnya (199 temuan, 38 berat)
* **Aturan:** semua syarat dan akibat satu pekerjaan ditulis di satu tempat di server; tombol hanya memanggilnya.
* **Ditegakkan:** (a) menolak pintu tambahan; (d) menolak kode yang menulis stok, nilai, atau tagihan di luar pintunya.
* **Tertangkap:** PG-314 (Tambah stok), PG-009 (Koreksi Harga menimpa pesanan), PG-412, 413, 414 (perbaikan mengganti grade dan status), PG-154, PG-507. Dari 109 tempat yang
  ditandai (d), 48 sudah memuat temuan audit: 82 temuan, 38 berat.
* **Tidak tertangkap:** pintunya benar tetapi syaratnya kurang (PG-471), dan dua cabang di dalam satu alamat.
* **Biaya:** (a) 17 detik, (d) 9 detik. **Pemilik:** menyetujui pintu resmi tiap pekerjaan.

### 2. Yang bergantung tidak ikut berubah (116, 24 berat)
* **Aturan:** setiap perubahan dan pembatalan menyebut siapa yang bergantung padanya: ikut berubah, ikut batal, atau menahan.
* **Ditegakkan:** kartu pekerjaan bagian 5, lalu uji alur per pasangan dokumen. Belum ada pemeriksa statik yang jujur untuk ini; jangan pura-pura punya.
* **Tertangkap:** hanya sebagian lewat (d), mis. PG-516, 530 (tagihan batal) dan PG-415.
* **Tidak tertangkap:** PG-365 (truk tetap ke alamat lama), PG-126. Ini lubang terbesar yang tersisa sesudah semua pemeriksa dipasang.
* **Biaya:** satu uji per pasangan. **Pemilik:** untuk tiap pasangan, pilih ikut berubah atau menahan.

### 3. Tiap pintu mengisi sendiri (68, 22 berat)
* **Aturan:** satu dokumen dirakit satu fungsi; yang tidak diketahui dibiarkan kosong, tidak ditebak.
* **Ditegakkan:** (d) kolom "lahir": roll dari 6 tempat di luar pintunya, tagihan pemasok dari 8, PO dari 3 di luar pembuat PO.
* **Tertangkap:** PG-203, 204 (PO dari permintaan dan penawaran), PG-264, 267 (roll lahir), PG-311, PG-512.
* **Tidak tertangkap:** tebakan di dalam pintunya sendiri. **Biaya:** termasuk (d). **Pemilik:** tidak ada.

### 4. Bisa dicatat, tidak bisa dibatalkan (32, 19 berat)
* **Aturan:** ada tombol catat, ada pasangan batalnya, dibuat di hari yang sama.
* **Ditegakkan:** (c). Jenis kas dibaca langsung dari kode; pekerjaan lain lewat isian `batal` di registri; alamat baru yang menyentuh uang atau stok wajib menjawab.
* **Tertangkap:** PG-467, 472, 508, 509, 551, 553, 555, 577.
* **Tidak tertangkap:** batal yang tidak mengembalikan semuanya, dan batal yang tidak punya tombol (PG-370).
* **Biaya:** 10 detik, ditambah satu uji maju–mundur per pekerjaan. **Pemilik:** mana dari 41 yang memang tidak perlu dibatalkan.

### 5. Tombol buntu dan pesan ke jalan yang tidak ada (54, 16 berat)
* **Aturan:** pesan penolakan menyebut tombol yang ada dan bisa dibuka orang yang membacanya.
* **Ditegakkan:** (g) memeriksa namanya ada. Bahwa perannya boleh membuka: uji peran di peramban, mulai dari penolakan yang paling sering.
* **Tertangkap:** 10 pesan, mis. "Supplier tolak" (di layar: *Pemasok menolak*), "Set Grade Manual", "Perlu diverifikasi". Tidak satu pun dari sepuluh kalimat itu
  sudah tercatat di hasil audit.
* **Tidak tertangkap:** kebanyakan temuan sebab ini (PG-002, 361, 419), karena tombolnya ada tetapi syaratnya tidak terpenuhi.
* **Biaya:** 18 detik. **Pemilik:** tidak ada.

### 6. Tidak membawa nomor asalnya (33, 8 berat)
* **Aturan:** setiap catatan uang dan barang menyimpan nomor asalnya; asal yang sama tidak bisa dicatat dua kali.
* **Ditegakkan:** dua langkah berurutan. Pertama, formulir uang dan barang wajib menjawab "ini dari catatan yang mana?", termasuk jawaban "tidak ada", dengan calon yang cocok ditawarkan.
  Sesudah itu indeks unik di basis data per (jenis asal, nomor asal).
* **Tertangkap:** sesudah **kedua** langkah: PG-366, 470, 474, 575. **Tidak:** indeks unik saja tidak menangkap satu pun dari keempatnya, karena yang kedua masuk lewat pintu yang tidak
  menanyakan asalnya. Orang yang menjawab "tidak ada" padahal ada tetap lolos.
* **Biaya:** hampir nol saat jalan. Belum dibuat purwarupanya: menyentuh basis data, dan pemasangan indeksnya gagal bila data kembar sudah ada (titik henti H6). **Pemilik:** izin memeriksa
  data nyata.

### 7. Angka dihitung di banyak tempat (83, 2 berat)
* **Aturan:** satu nama angka, satu fungsi, satu kalimat penjelas.
* **Ditegakkan:** (f). Hari ini memastikan setiap angka yang tampil di lebih dari satu tempat punya uji banding; bandingnya sendiri jalan di server uji.
* **Tertangkap bila diisi:** 68 dari 78 angka yang tampil di banyak tempat sudah punya temuan. **Tidak:** angka yang dihitung peramban, dan angka yang sama-sama salah.
* **Biaya:** kurang dari sedetik untuk kelengkapan; bandingnya butuh server uji dan data yang sudah melewati batal, retur, dan bayar sebagian. **Pemilik:** arti tiap angka, mulai dari lima.

### 8. Antrean keputusan terpencar (32, 2 berat)
* **Aturan:** satu daftar tunggu di server; layar hanya menyaringnya.
* **Ditegakkan:** `verify_approval_queues` yang sudah ada, dengan 14 pintu yang dibebaskan dijadikan garis dasar yang hanya boleh turun, dan (a) untuk pintu putusan baru.
* **Tertangkap:** jenis keputusan baru tanpa antrean; tujuh jenis di PG-687 terlihat sebagai utang. **Tidak:** isi yang sudah lama saat disetujui (PG-207, 208); itu diperluas dari `verify_keputusan_sekali`: putusan wajib membawa versi yang dilihat.
* **Biaya:** nol tambahan. **Pemilik:** apakah lonceng boleh menyetujui langsung.

### 9. Pintu lama tidak ditutup (31, 2 berat)
* **Aturan:** pintu baru belum selesai sebelum pintu lamanya ditutup.
* **Ditegakkan:** (b), ditambah kartu bagian 7.
* **Tertangkap:** PG-271, 038, 042, 045, 047, 119, 226, 249, 407, 434, 460, 545, 668, 670, 673, 678.
* **Tidak tertangkap:** cara lama yang masih punya tombol (PG-285, 418, 425); itu terlihat di (a). **Biaya:** 22–30 detik. **Pemilik:** urutan penutupan 117 alamat.

### 10. HP dan alat sebagai aplikasi kedua (30, 2 berat)
* **Aturan:** isian dan pilihan satu pekerjaan dikirim server; komputer, HP, dan alat hanya menampilkannya.
* **Ditegakkan:** (a) R5: berkas layar kedua yang memanggil alamat yang sama = merah, jadi HP harus memakai komponen formulir yang ada.
* **Tertangkap:** formulir HP baru yang menyalin formulir komputer. **Tidak:** formulir yang sudah terlanjur dua (PG-124, 167) dan aplikasi alat di luar repo layar.
* **Biaya:** termasuk (a). **Pemilik:** pekerjaan mana yang memang tidak perlu ada di HP.

### 11. Isian yang tidak dibaca (17, 2 berat)
* **Aturan:** kotak yang tampil harus mengubah sesuatu.
* **Ditegakkan:** (e). Lebih ketat dari pemeriksa lama, yang hijau karena nama kuncinya tertulis di suatu tempat, walau tempat itu hanya menyimpannya atau tidak pernah dipanggil.
* **Tertangkap:** 5 sakelar: *Nama lot versi kita*, *… tak boleh kembar di*, *Buat lot otomatis saat penerimaan*, *Wajib simpan jejak konversi*, dan *Dokumen turunan wajib punya dokumen
  asal*. Empat yang pertama ditemukan terpisah oleh pemeriksa audit gelombang L; yang kelima belum.
* **Tidak tertangkap:** PG-048, 382, 456, 662: isian data induk dan nilai yang disalin lalu dilupakan. Butuh uji "ubah nilainya, hasilnya harus berubah" (standar §2.4 butir 2) untuk tiap isian.
* **Biaya:** 13 detik. **Pemilik:** sambungkan atau hapus lima sakelar itu.

### 12. Banyak nama untuk satu hal (22, 0 berat)
* **Aturan:** nama pekerjaan, status, dan angka diambil dari satu kamus.
* **Ditegakkan:** nama di registri (a) dan `kamusStatus.json` yang sudah ada; (g) memaksa pesan memakai nama yang sama dengan layar.
* **Tertangkap:** "Supplier tolak" lawan "Pemasok menolak". **Tidak:** satu kata dengan dua arti, "Lepas" dan "Batalkan retur" (PG-010, 455).
* **Biaya:** nol tambahan. **Pemilik:** memilih katanya.

## 3. Purwarupa: angka hari ini dan tingkat salah tuduhnya

Semua di `alat/pemeriksa/`, hanya Python bawaan, tanpa basis data, server, atau Node. `python jalankan_semua.py` menjalankan semuanya; `--self-test` membuktikan masing-masing bisa
memerah (60 kasus, dua arah). Rute dibaca dari kode dan cocok 2.451 dari 2.451 dengan aplikasi yang dirakit.

| Pemeriksa | Hari ini | Diperiksa dengan tangan | Salah tuduh | Yang terlewat |
|---|---|---|---|---|
| (a) `periksa_pekerjaan` | 252 pekerjaan berpintu ganda "merusak" (802 pintu lebih); 0 alamat tak terdaftar | 12 pasangan alamat–pekerjaan dan 12 pasangan alamat–layar | 0 dari 24 (versi pertama 2 dari 12, sudah diperbaiki) | cabang di dalam satu alamat; alamat layar yang langkahnya dirakit saat berjalan |
| (b) `periksa_alamat_yatim` | 117 = 58 ditemukan mesin + 59 hanya terlihat pemeriksa manusia | seluruh 58 dibandingkan dengan audit; 13 dicari dengan tangan | 0 dari 58 (versi pertama 36 dari 118) | separuh: mesin sengaja diam bila alamatnya *mungkin* dirakit layar |
| (c) `periksa_tanpa_batal` | 16 jenis kas dan 41 pekerjaan | seluruh 16 jenis kas | 1 dari 16: bayar tagihan pemasok, pembatalnya di layanan lain | batal yang tidak lengkap |
| (d) `periksa_penulis_kolom` | 109 fungsi, di 15 dari 26 kelompok kolom | 13 acak | 0 dari 13 benar menulis di luar pintunya (tiga jenis salah tuduh ditemukan dan ditutup). Belum tentu semuanya merusak: 48 sudah memuat temuan | 0–27 tulisan per kolom yang isinya datang dari pemanggil; dilaporkan, tidak dituduh |
| (e) `periksa_pengaturan` | 5 kunci | seluruh 5; empat cocok dengan pemeriksa audit yang bekerja terpisah | 0 dari 5 (satu masih disebut skrip pemeriksa data, bukan aplikasi) | isian data induk |
| (e) `--sebagian` | 60 calon "pengaturan hanya berlaku di sebagian pintu" | 14 acak | 10 dari 14. **Hanya bahan cari, jangan dijadikan penahan** | – |
| (f) `uji_angka_sama` | 73 dari 78 angka belum punya pembanding | – | – | Lima yang terisi disusun dari kode dan **belum pernah dijalankan** ke basis data |
| (g) `periksa_pesan_penolakan` | 10 dari 204 nama yang ditunjuk | seluruh 10 | 0 dari 10 (versi pertama 5 dari 15) | tombol ada tetapi tertutup untuk peran itu |
| (h) `periksa_penjaga` | 0 | – | – | orang yang menulis "disetujui pemilik" padahal tidak; yang bisa dilakukan mesin hanya menaruhnya paling atas |

**Uji nyata di salinan:** satu fitur palsu "retur kilat" (alamat baru yang mengganti grade, menghabiskan panjang roll, mengeluarkan kas, dan menunjuk menu yang tidak ada, ditambah satu
layar yang memanggil persetujuan retur) menghasilkan 7 penahanan dari (a), (c), (d), dan (g), masing-masing menyebut berkas, baris, dan pintu yang seharusnya dipakai.

**Seberapa sering ia akan mengganggu?** Diputar ulang untuk 25–27 Des (362 commit kode): sekitar 25 penahanan, 16 di antaranya alamat baru. Tujuh dari 16 memang pintu
tambahan yang perlu ditanyakan; sisanya tinggal didaftarkan. Fungsi yang berganti nama di modul yang sama tidak dituduh.

## 4. Urutan pemasangan

Dari yang paling murah dan berpengaruh. Tiap langkah berguna walau langkah berikutnya tidak jadi.

1. **Bereskan `secret-scan` yang merah.** 353 yang ditandai ada di keluaran uji `test_reports/`; periksa apakah ada yang nyata, buang, lalu hijaukan. Selama ada satu lampu merah yang
   dibiarkan, lampu lain akan ikut dibiarkan.
2. **Pindahkan `alat/pemeriksa/` ke `scripts/guardrails/satu_pintu/`,** garis dasar hari ini, tambah dua baris di `scripts/gate.sh` (`usulan/gate_sh_baris.txt`).
3. **Pengait sebelum commit dan push** (`usulan/pengait/`), menggantikan isi `scripts/install_hooks.sh`, bukan menambah pemasang kedua. Sudah diuji di repo tiruan: merah menahan,
   hijau lewat, perubahan dokumen saja tidak diperiksa.
4. **AGENTS.md dan kartu pekerjaan** (`usulan/AGENTS_bagian_baru.md`, `usulan/KARTU_PEKERJAAN.md`). Sesudah langkah 3, karena baru saat itu ada yang memeriksanya.
5. **Lindungi `main` dan pasang pemeriksaan GitHub** (`usulan/github_satu-pintu.yml`), sesudah keputusan pemilik no. 1 dan 4.
6. **Pemilik menyetujui pintu resmi 20 pekerjaan uang dan stok.** Isi `disetujui_pemilik`; sejak itu pintu resminya bukan lagi usulan audit.
7. **Tutup 117 alamat yatim** berkelompok per modul. Ini mengurangi utang paling cepat dengan risiko paling kecil. Delapan alamat alat RFID dan dua dugaan pemakai luar
   (`registri/pemakai_luar.json`) dipastikan dulu.
8. **Isi uji banding lima angka** (hutang, kas, piutang, stok, penjualan), jalankan di server uji, lalu tambah lima tiap putaran.
9. **Uji yang tidak bisa digantikan mesin statik:** maju–mundur per pekerjaan uang (sebab 4), pasangan dokumen (sebab 2), "ubah pengaturannya" (sebab 11), nomor asal unik (sebab 6).

## 5. Dengan atau tanpa GitHub Actions

| | Dengan Actions | Tanpa Actions |
|---|---|---|
| Yang menahan | GitHub: tidak bisa digabung ke `main` selama merah, bila `main` dilindungi | Pengait di tiap komputer dan sesi: push ditahan |
| Bisa dilewati? | Hanya oleh pemilik repo | Ya: `--no-verify`, atau salinan yang belum memasang pengait. Pemasangan otomatis lewat SessionStart menutup sebagian besar sesi Claude Code; alat lain dan orang tetap harus menjalankan pemasangnya sekali |
| Waktu | 1,5–2,5 menit per jalan (perkiraan, belum pernah dijalankan di sana), terhitung 2–3 menit | 90 detik di komputer pengirim, sekali per isi kode |
| Biaya | Repo ini berstatus **publik**, dan Actions standar gratis untuk repo publik. Bila dijadikan privat, kuotanya terpakai: dua pemeriksaan yang sudah ada menghabiskan kira-kira 5 menit terhitung per push, dan Desember ini sudah 369 push, ±1.850 menit. Kuota paket gratis 2.000 menit per bulan (dari ingatan, cek di halaman tagihan) | Nol |

Saran: pasang pengait sekarang (gratis), dan Actions sesudah status repo diputuskan. Bila repo dijadikan privat, ubah `frontend-lockfile` supaya jalan hanya untuk pull request dan
`main`; itu menghemat lebih banyak daripada yang ditambahkan pemeriksa ini. Pertahanan terakhir tanpa Actions adalah menolak pemasangan ke server bila isi kodenya belum
tercatat lulus; itu menyentuh `deploy/` dan termasuk titik henti H2, jadi belum dibuatkan naskahnya.

## 6. Yang sengaja tidak diusulkan

* **Merombak arsitektur dulu** (bus perintah, pecah paket). Mahal, dan menambah pintu selama masa peralihan.
* **Menambah panjang AGENTS.md.** Naskah barunya mengganti bagian lama dengan panjang yang sama; yang berubah adalah setiap butirnya kini punya yang memeriksa.
* **Peninjau AI sebagai penahan.** Berguna untuk bertanya "apakah ini pintu kedua?", tetapi ia bisa meleset seperti penulisnya. Ia melengkapi, tidak menggantikan.
* **Membekukan utang lalu lupa.** Garis dasar menghentikan pertambahan saja. Yang menyangkut uang dan stok tetap harus dijadwalkan.

## 7. Batas purwarupa ini

* Belum dipasang ke gate, CI, atau pengait mana pun. AGENTS.md, `memory/`, `scripts/`, dan `.github/` tidak diubah.
* `registri/pekerjaan.json` dibuat dari hasil audit gelombang B pada `HEAD` 27 Des. Bila gelombang C–F mengubah pintu atau penilaian, jalankan `buat_registri.py` lagi **sebelum** dipasang;
  sesudah dipasang, registrinya disunting, bukan dibuat ulang.
* `pintu_resmi` di 747 baris masih usulan audit; belum satu pun disetujui pemilik.
* Pembacaan alamat layar memakai teks, bukan pengurai JavaScript. Dibanding inventaris Babel, 1.381 dari 1.388 pasangan terbaca sama.
