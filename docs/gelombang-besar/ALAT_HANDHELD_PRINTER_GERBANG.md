# Handheld RFID, printer label, dan reader gerbang

> **Ditampung, 27 Des 2026. Laporan saja, tidak ada kode yang diubah.** 211 aktivitas dicek dengan memanggil jalur yang sama persis dengan yang dipakai alatnya:
> aplikasi handheld C72, penghubung printer CP30EN, dan reader U300 disimulasikan terhadap server. **Alat fisiknya belum dicoba**; daftar uji di gudang ada di
> bagian akhir. Keputusan lama soal gerbang ada di `docs/rfid/KEPUTUSAN_GATE_RFID.md` dan tidak diubah.

## Ringkasan

| Kelompok | Aktivitas | Jalan | Ada catatan | Rusak | Belum ada |
|---|---|---|---|---|---|
| Alat pindai: muat dan kirim | 17 | 7 | 3 | 5 | 2 |
| Alat pindai: barang masuk | 15 | 7 | 0 | 1 | 7 |
| Alat pindai: stok | 16 | 4 | 7 | 2 | 3 |
| Alat pindai: sambungan dan pemakai | 15 | 9 | 5 | 1 | 0 |
| Mesin printer label | 8 | 5 | 3 | 0 | 0 |
| Cetak ulang | 8 | 7 | 1 | 0 | 0 |
| Memilih dan memindah printer | 7 | 2 | 5 | 0 | 0 |
| Macet dan putus | 5 | 4 | 1 | 0 | 0 |
| Mengecek label sesudah cetak | 1 | 1 | 0 | 0 | 0 |
| Antrean | 4 | 2 | 2 | 0 | 0 |
| Barang datang | 5 | 3 | 1 | 0 | 1 |
| Roll dianggap bertag padahal labelnya belum dicetak | 4 | 0 | 1 | 3 | 0 |
| Hasil potong | 2 | 1 | 1 | 0 | 0 |
| Barang selain barang datang | 5 | 3 | 1 | 0 | 1 |
| Isi dan ukuran label | 5 | 1 | 2 | 2 | 0 |
| Dokumen kertas | 1 | 1 | 0 | 0 | 0 |
| Roll lama (stok awal) | 3 | 2 | 1 | 0 | 0 |
| Alat pindai genggam (C5) | 2 | 1 | 1 | 0 | 0 |
| 1. Pengaturan 3 antena | 12 | 7 | 3 | 1 | 1 |
| 2. Layar tag terdeteksi | 11 | 4 | 2 | 3 | 2 |
| 3. Pengenalan barang keluar | 25 | 18 | 3 | 4 | 0 |
| 3. Pengenalan barang masuk | 9 | 5 | 3 | 1 | 0 |
| 4. Hubungan dengan stok dan dokumen | 4 | 2 | 2 | 0 | 0 |
| 5. Gangguan dan alarm | 13 | 7 | 4 | 1 | 1 |
| 6. Keputusan pemilik dibanding kode | 14 | 5 | 7 | 0 | 2 |
| **Jumlah** | **211** | **108** | **59** | **24** | **20** |

## Jawaban untuk tiga pertanyaan

### 1. Handheld: sudah sinkron dengan aktivitas gudang?

**Sebagian.** Yang ada di alat memakai data dan aturan yang sama dengan komputer dan HP, aman saat WiFi putus, dan tidak menghitung dua kali. Tetapi delapan pekerjaan
gudang belum ada di alat, dan dua yang ada masih salah pada keadaan tertentu.

| Aktivitas | Di alat | Catatan |
|---|---|---|
| Muat barang, satu kiriman | Ada, benar | |
| Muat barang, satu pesanan dua mobil | **Salah** | Alat tidak mengenal kiriman: menagih roll semua mobil, dan roll yang tertukar tetap "bersih" (HH-002, HH-003, HH-004) |
| Terima barang dari pemasok | Belum ada | Harus HP atau komputer (HH-018) |
| Tiba di gedung simpan, terima transfer | Ada, benar | Setelah "rak penuh", roll yang ditolak macet di alat itu (HH-025) |
| Kirim transfer, taruh di rak | Belum ada | HH-022, HH-021 |
| Opname | **Kurang** | Berhenti di 20.000 roll; Jakarta punya 22.775 (HH-033, HH-034). Hasil sapuan alat tidak mengisi opname resmi, jadi petugas menghitung dua kali (HH-035) |
| Ambil barang pesanan, retur, hasil mitra | Belum ada | HH-017, HH-027, HH-028, HH-029 |
| Daftar stok lama, tulis tag, info dan betulkan roll, potong sample | Ada, benar | |

Berkas pasang yang tersimpan di repo masih versi 0.1.0, sedangkan kodenya sudah 0.5.4 (HH-057). **Cek dulu versi yang terpasang di delapan alat.** Aplikasi
reader gerbang serupa: kodenya 0.5.2, berkas pasangnya 0.5.0 (RD-085).

### 2. Printer: barang datang dan cetak ulang label rusak?

**Cetak ulang sudah benar:** satu label saja bisa, kode lama dimatikan, menekan dua kali tidak mencetak dua kali, riwayatnya tercatat, printer bisa dipilih lintas
gudang, dan cetakan yang macet atau putus bisa dilanjutkan. Kertas habis di tengah cetak juga aman.

**Yang kurang ada di awal, saat barang datang:** label tidak keluar sendiri (PR-035), dan sistem menganggap roll **sudah bertag begitu nomornya dibuat**, walau labelnya
belum dicetak. Akibatnya roll yang lupa dicetak tidak terlihat di HP (PR-039), truk bisa tertahan menunggu label yang tidak pernah ada (PR-040), atau sebaliknya roll
tetap berangkat tanpa label (PR-042). Sebabnya satu, gejalanya beberapa.

Selain itu tombol "Cetak label" di beberapa layar hanya membuka jendela peramban untuk label QR biasa, padahal tulisannya "dikirim ke printer" (PR-016, PR-036). Label stok
lama baru bisa dicetak sesudah sesi daftarnya disetujui, jadi petugas harus kembali ke rak (PR-057).

### 3. Reader gerbang: sudah tidak ada celah?

**Belum.** Pengaturannya bagus, layarnya kurang, dan ada tujuh keadaan yang belum dikenali dengan benar.

| Yang Anda minta | Keadaan |
|---|---|
| 3 antena, dBm masing-masing | **Ada.** Tiap antena (atas, kiri, kanan) punya dBm sendiri, bisa dimatikan satu-satu, ada batas 16 dBm, riwayat versi, dan pembanding "diminta lawan terpasang". Contoh yang diuji: 14/12/16 dBm. Gerbang baru masih perlu berkas dari teknisi (RD-008); batas kuat sinyal belum bisa diubah dari layar (RD-010) |
| Layar yang menunjukkan barang atau tag terdeteksi | **Belum.** Hasil baru tampil sesudah rombongan selesai lewat, tanpa nama barang dan PT (RD-014, RD-015). Tab Kegiatan menulis "0 bacaan" untuk reader baru (RD-017), alarmnya terpisah (RD-018), dan sirene layar tidak berbunyi (RD-019) |
| Mengenali barang yang memang boleh keluar atau masuk | **Sebagian besar ya:** roll di luar dokumen, karantina, sudah terkirim, dokumen batal, tag asing, dan roll gudang lain semuanya ditahan; tag di rak dekat gerbang diabaikan |

Yang belum dikenali dengan benar:

1. Pelanggan mengambil sendiri: bila serah terima dicatat dulu lalu barangnya keluar pintu, gerbang menahan dan terkunci "sudah keluar" (RD-044).
2. Roll milik surat jalan B yang naik mobil surat jalan A tetap hijau, kecuali petugas memilih dokumennya dulu (RD-031).
3. Muatan yang seluruh sinyalnya lemah dianggap kosong; seharusnya kuning, minta diperiksa (RD-039).
4. Roll yang kurang ditutup hijau bila sudah dicek muat, walau gerbang tidak pernah membacanya (RD-025).
5. Retur ke pemasok dan transfer yang batal di jalan selalu merah walau dokumennya sah (RD-032, RD-053).
6. Barang Keluar Manual selalu merah; aturannya menunggu keputusan Anda (RD-033).
7. Gerbang masuk dan keluar yang berdampingan bisa saling membaca; belum ada penengahnya (RD-071).

Dan satu syarat di luar perangkat lunak: roll tanpa tag tidak terlihat gerbang sama sekali. Stok lama harus diberi tag dulu (RD-083). Sampai photo-eye terpasang, semua
muatan yang benar pun menjadi kuning dan masuk antrean periksa (RD-072).

## Rancangan layar pantau gerbang (menunggu verifikasi)

Satu layar per gerbang, terisi sambil barang lewat: kepala besar **BOLEH LEWAT / TAHAN / PERIKSA**, lalu daftar tag yang sedang terbaca (nomor roll, nama barang, PT, surat
jalan, antena mana, kuat sinyal, berapa kali), angka "terbaca 18 dari 20", dan yang belum terbaca disebut satu per satu. Tiga lampu kecil menunjukkan antena atas, kiri,
dan kanan hidup atau tidak beserta dBm-nya. Rincian teknis hanya terlihat oleh yang memegang izin mengatur gerbang.

## Pola di baliknya

1. **Bagian baru belum menggantikan bagian lama.** Layar gerbang masih membaca data reader lama; sirene, kegiatan, dan alarm ikut tertinggal.
2. **"Punya nomor tag" dianggap sama dengan "labelnya sudah tertempel".**
3. **Alat mengenal pesanan, padahal gudang bekerja per kiriman.** Kiriman per mobil sudah ada di komputer dan HP, belum di handheld dan gerbang.
4. **Batas 20.000 roll** di dua tempat opname, sudah terlampaui oleh gudang Jakarta.

## Yang harus dicoba dengan alat sungguhan

1. **Gerbang:** daya tiap antena supaya roll di rak dekat gerbang tidak terbaca; muatan padat dan kain basah; dua gerbang berdampingan; melepas satu kabel antena;
   memutus internet lalu menyambungkan lagi. Catat persen roll yang terbaca.
2. **Sepakati angka lulusnya dulu** (K-RFID-08), misalnya "minimal 99 dari 100 roll terbaca". Tanpa angka itu, "tidak ada celah" tidak bisa dibuktikan.
3. **Handheld:** jarak cek muat 2 meter, cari roll, versi aplikasi di tiap alat, dan baterai satu shift.
4. **Printer:** hasil label 70×22 mm, cip terbaca, ganti kertas, dan cabut listrik di tengah cetak.

Usul urutan: (1) handheld dan gerbang mengenal kiriman, (2) "bertag" hanya sesudah label tercetak, (3) batas 20.000 roll, (4) layar pantau gerbang dan sirenenya,
(5) dokumen yang selalu merah, (6) pekerjaan yang belum ada di handheld.

## Yang paling berat

| No | Aktivitas | Yang terjadi | Bukti | Usul |
|---|---|---|---|---|
| HH-002 | Satu pesanan dua kiriman (dua mobil): cek muat mobil pertama saja | Alat tidak mengenal kiriman: daftar tugasnya satu per pesanan per gudang, tanpa nomor kiriman, alamat, atau mobil | KSC/SO-00110, dua kiriman masing-masing 4 roll. Alat menagih 8 roll sekaligus. Muat 4 roll mobil 1 → "kurang 4", lalu mobil 1 ditolak berangkat: "TIDAK BERSIH (missing 4)". Kalau cek muatnya dibuka dulu dari komputer untuk kiriman 1, alat benar menagih 4 roll dan bersih | Satu baris tugas per kiriman di alat, dengan nomor kiriman, tujuan, dan mobilnya |
| HH-003 | Dua mobil dari satu pesanan dimuat berdampingan | Roll yang tertukar antar mobil dinyatakan bersih, jadi barang bisa sampai ke alamat yang salah | KSC/SO-00110: 8 roll dari dua kiriman dibaca sekaligus → "bersih 8 dari 8" untuk kiriman 1 dan kiriman 2, lalu kiriman 1 diterima berangkat (KSC/SJ-00047). Alat tidak tahu roll mana naik mobil mana | Cek muat di alat wajib untuk satu kiriman; roll kiriman lain ditandai merah dengan tulisan "milik kiriman 2" |
| HH-004 | Dua orang membuka cek muat dua kiriman dari komputer, lalu alat dipakai | Alat selalu mengambil cek muat yang terakhir dibuka, tanpa menyebut kiriman yang mana | Cek kiriman 1 lalu kiriman 2 dibuka dari komputer. Dua alat sama-sama masuk ke kiriman 2. Roll kiriman 1 yang dipindai dihitung 4 roll asing dan hasil kiriman 2 menjadi bermasalah | Alat menampilkan pilihan kiriman bila ada lebih dari satu cek yang terbuka |
| HH-033 | Menghitung satu gudang dengan sapuan alat | Perhitungan hanya membaca 20.000 roll pertama. Jakarta punya 22.775 roll, jadi 2.775 roll terakhir tidak pernah dihitung | Jakarta: daftar menulis 69 roll bertag, tetapi begitu dimulai alat hanya menagih 25. Hasil CC00003: 5 roll yang benar ada di Jakarta dilaporkan "Terdaftar di Jakarta — salah lokasi" | Hilangkan batas 20.000; hitung semua roll gudang itu |
| HH-034 | Opname seluruh gudang di komputer dan HP | Opname gudang dengan lebih dari 20.000 roll tidak lengkap dan tidak memberi tahu | Opname "Uji P7" untuk Jakarta: yang harus ditemukan 20.000 roll, padahal di gudang tercatat 22.775. Roll yang tidak masuk daftar tidak akan pernah dilaporkan hilang | Hilangkan batas 20.000 dan tampilkan peringatan bila daftar terpotong |
| PR-042 | Memberangkatkan roll yang nomor tagnya ada, tetapi labelnya belum pernah dicetak | Sistem menganggap roll bertag begitu nomornya dibuat, sehingga pemeriksaan saat berangkat tidak menahannya. Gerbang juga tidak akan membaca roll itu. | KSC/SO-00024 (RL-15820, RL-15821, RL-15822) dan KSC/SO-00059 berangkat walau tidak ada label tercetak untuk rollnya. | Anggap roll bertag hanya bila labelnya sudah terbukti tercetak atau cipnya pernah terbaca alat. |
| RD-014 | Melihat tag yang sedang terbaca sebelum rombongan selesai lewat | Permintaan pemilik "UI yang menunjukkan barang atau tag yang terdeteksi" belum terpenuhi untuk bacaan langsung. | Data layar baru muncul sesudah lintasan ditutup. Tidak ada layar daftar tag berjalan di komputer, layar kios, atau reader. | Layar "Tag terbaca sekarang": barang, nomor roll, PT, antena, dBm, jam, status dokumen. |
| RD-017 | Melihat bacaan dan rombongan hari ini dari reader 3 antena | Tab Kegiatan masih membaca data reader lama. Pemilik akan mengira gate tidak bekerja. | Sesudah puluhan lintasan uji: "Bacaan hari ini 0", "Ditahan hari ini 0", "Belum ada barang yang lewat gerbang", tepat di bawah spanduk MERAH. | Satukan sumber data Kegiatan, angka harian, dan unduhannya dengan reader U300. |
| RD-019 | Mendengar sirene saat merah | Sirene layar hanya bereaksi pada reader lama. | Layar kios menulis "Sirene menyala". Lintasan merah U300 dikirim saat layar dipantau, jumlah bunyi yang dibuat peramban = 0. Penyebab: penanda merah baru untuk reader U300 tidak disambungkan ke sirene. | Bunyikan sirene saat hasil U300 berubah merah. Lampu/sirene di alat dicek terpisah. |
| RD-031 | Roll surat jalan B naik ke mobil surat jalan A | Barang bisa terkirim ke pelanggan yang salah dan gate tidak menahan. | Mode otomatis: dua surat jalan dalam satu rombongan HIJAU 8 dari 8, tanpa bertanya mobil atau pelanggan mana. Bila petugas memilih surat jalan dulu, roll surat jalan lain langsung MERAH di luar dokumen. | Wajib pilih surat jalan/mobil sebelum muat, atau kuning bila satu rombongan berisi lebih dari satu mobil. |
| RD-039 | Muatan padat yang semua tag-nya terbaca lemah | Muatan nyata bisa lewat tanpa tanda apa pun di gate. Baru ketahuan saat surat jalan berangkat (roll dianggap belum lewat). Dirancang begitu untuk orang/forklift kosong, tetapi kasus ini bukan kosong. | Semua roll surat jalan dibaca lemah dengan sinar lengkap: dianggap "lintasan kosong", lampu mati, tidak masuk antrean. | Bila sinar terpotong penuh dan ada roll berdokumen yang lemah, jadikan KUNING. |
| RD-044 | Pelanggan mengambil, barang keluar lewat gate | Urutan wajar di gudang (cek kode, serahkan, lalu keluar pintu) membuat gate terkunci dan pelanggan tertahan sampai Admin Gudang membuka. | Lewat gate sebelum serah terima: HIJAU. Serah terima dengan kode dulu, baru lewat gate: MERAH "sudah keluar", gate terkunci. | Roll yang baru diserahkan lewat ambil sendiri dan belum tercatat lewat gate dianggap sah. |
| RD-071 | Gate masuk dan keluar bersebelahan saling membaca | Roll di gate keluar bisa terbaca di gate masuk sebelahnya. | Sistem hanya menulis catatan "perlu penengah". Tidak ada yang mencegah dua reader memancar atau menghitung roll yang sama. | Bangun penengah dua gate, uji di tata letak berdampingan bersekat. |

## Semua temuan

Nomor di kolom pertama tetap, dipakai saat memutuskan mana yang dikerjakan.

### Alat pindai: muat dan kirim

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| HH-002 | Satu pesanan dua kiriman (dua mobil): cek muat mobil pertama saja | Petugas Gudang | Rusak, berat | Alat tidak mengenal kiriman: daftar tugasnya satu per pesanan per gudang, tanpa nomor kiriman, alamat, atau mobil | Satu baris tugas per kiriman di alat, dengan nomor kiriman, tujuan, dan mobilnya |
| HH-003 | Dua mobil dari satu pesanan dimuat berdampingan | Petugas Gudang | Rusak, berat | Roll yang tertukar antar mobil dinyatakan bersih, jadi barang bisa sampai ke alamat yang salah | Cek muat di alat wajib untuk satu kiriman; roll kiriman lain ditandai merah dengan tulisan "milik kiriman 2" |
| HH-004 | Dua orang membuka cek muat dua kiriman dari komputer, lalu alat dipakai | Petugas Gudang | Rusak, berat | Alat selalu mengambil cek muat yang terakhir dibuka, tanpa menyebut kiriman yang mana | Alat menampilkan pilihan kiriman bila ada lebih dari satu cek yang terbuka |
| HH-009 | Roll tanpa tag diloloskan supervisor di alat yang sama | Manajer | Rusak, sedang | Roll yang pernah ditolak ditandai "bermasalah" di alat itu dan tidak pernah dikirim lagi selama cek muat yang sama | Roll yang ditolak bisa dikirim ulang sesudah sebabnya dibereskan atau orangnya berganti |
| HH-011 | Membuka pesanan yang barangnya belum diambil | Petugas Gudang | Rusak, sedang | Petugas mengira WiFi rusak padahal pesanannya belum siap, izinnya kurang, atau gudangnya lain | Alat menampilkan alasan dari server; tulisan "Offline" hanya bila memang tidak ada sambungan |
| HH-017 | Ambil barang pesanan dari rak | Petugas Gudang | Belum ada, sedang | Petugas ambil memakai HP lalu pindah ke alat pindai untuk cek muat | Bila alat dipakai harian, tambahkan tugas Ambil dengan bantuan Cari roll |
| HH-010 | Tag baru dipasang di tengah cek muat | Petugas Gudang | Jalan, ada catatan, sedang | Petugas bisa mengeluarkan roll yang benar karena alat menampilkannya sebagai roll asing | Sesudah tag ditulis, daftar cek muat yang terbuka ikut diperbarui |
| HH-016 | Membuat surat jalan sesudah cek muat | Petugas Gudang | Belum ada, ringan | Pekerjaan pindah alat di tengah jalan | Tetap di HP; cukup tampilkan kalimat "lanjutkan di HP, menu Muat" |
| HH-012 | Melihat pesanan mana yang sudah selesai dicek | Petugas Gudang | Jalan, ada catatan, ringan | Petugas bisa mengecek ulang pesanan yang sudah beres | Tambahkan tanda "Sudah dicek, bersih" di daftar |
| HH-015 | Keluarkan roll utuh tanpa pesanan | Petugas Gudang | Jalan, ada catatan, ringan | Dirancang begitu: hanya jalan di PT yang mode adaptasinya menyala. Di data contoh ketiga PT sudah punya saldo awal, jadi mode itu tidak bisa dinyalakan lagi; tombolnya tetap tampil di alat tetapi pilihan PT-nya kosong | Sembunyikan tombolnya bila tidak ada PT yang bisa memakainya |

### Alat pindai: barang masuk

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| HH-025 | Rak penuh, lalu memilih rak lain | Petugas Gudang | Rusak, sedang | Roll yang ditolak sekali tidak bisa dikirim lagi dari alat itu; penerimaannya macet sampai memakai alat lain atau komputer | Penolakan karena rak dihapus begitu rak lain dipilih |
| HH-018 | Menghitung roll yang datang dari pemasok | Petugas Gudang | Belum ada, sedang | Penerimaan pertama harus di HP atau komputer. Yang ada di alat hanya "Masuk · Putaway" (tiba di gedung simpan) | Putuskan: terima barang cukup di HP (kamera), atau dibuatkan di alat |
| HH-021 | Menaruh roll di rak sesudah tiba | Petugas Gudang | Belum ada, sedang | Penataan rak tidak tercatat di alat; roll masuk antrean rak bersama ribuan roll lama (lihat TUGAS_DAN_AKTIVITAS_GUDANG.md) | Minta rak saat tiba, sama seperti terima transfer |
| HH-022 | Mengirim transfer dari gudang asal | Petugas Gudang | Belum ada, sedang | Barang keluar gudang tanpa dibaca alat, padahal penerimaannya dibaca | Tambahkan tugas "Transfer keluar" di alat (sudah dicatat sebagai sisa pekerjaan alat) |
| HH-027 | Menerima dan memeriksa retur pelanggan | Petugas Gudang | Belum ada, sedang | Yang bisa dicatat alat di Gedung Retur hanya transfer dan PA yang menuju ke sana, bukan retur dari pelanggan | Tambahkan tugas Terima retur di alat, atau tetapkan HP sebagai caranya dan ubah catatan keputusannya |
| HH-028 | Mengeluarkan roll retur ke pemasok | Petugas Gudang | Belum ada, ringan | Keluarnya tidak dibaca alat | Digabung dengan usul transfer keluar |
| HH-029 | Menerima barang jadi dari mitra | Petugas Gudang | Belum ada, ringan | Setengah alurnya di alat, setengahnya di komputer | Digabung dengan usul terima barang |
| HH-030 | Memeriksa mutu roll | QC | Belum ada, ringan | Dirancang begitu: QC memakai HP |  |

### Alat pindai: stok

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| HH-033 | Menghitung satu gudang dengan sapuan alat | Petugas Gudang | Rusak, berat | Perhitungan hanya membaca 20.000 roll pertama. Jakarta punya 22.775 roll, jadi 2.775 roll terakhir tidak pernah dihitung | Hilangkan batas 20.000; hitung semua roll gudang itu |
| HH-034 | Opname seluruh gudang di komputer dan HP | Petugas Gudang | Rusak, berat | Opname gudang dengan lebih dari 20.000 roll tidak lengkap dan tidak memberi tahu | Hilangkan batas 20.000 dan tampilkan peringatan bila daftar terpotong |
| HH-035 | Hasil sapuan alat mengisi opname resmi | Petugas Gudang | Jalan, ada catatan, sedang | Dirancang begitu ("hasil sapuan RFID tetap laporan dan tidak mengubah stok"). Akibatnya petugas menghitung dua kali: sekali dengan alat, sekali di HP | Beri tombol di opname resmi: "ambil hasil sapuan alat" supaya roll yang terbaca langsung tertanda ketemu |
| HH-038 | Roll yang belum bertag di opname | Petugas Gudang | Jalan, ada catatan, sedang | Alat baru berguna sesudah stok lama dipasangi tag | Jadwalkan pemasangan tag per rak sebelum opname dengan alat dijadikan kebiasaan |
| HH-041 | Mencetak ulang label dari alat | Petugas Gudang | Jalan, ada catatan, sedang | Label yang sudah antre mencetak isi lama; tanda "label tidak sesuai" di alat tetap mati | Isi label diambil lagi dari data roll saat dicetak, atau antrean lamanya diganti |
| HH-042 | Melihat data dan riwayat roll | Petugas Gudang | Jalan, ada catatan, sedang | Alat membaca salinan nama rak yang di data contoh hanya terisi di 5 dari 37.106 roll; HP membaca dari daftar rak gudang. Roll yang ditaruh lewat aplikasi versi sekarang terisi benar | Alat membaca nama rak dari daftar rak gudang, sama seperti HP |
| HH-037 | Hitung ulang roll yang selisih | Petugas Gudang | Belum ada, ringan | Petugas tidak bisa mencari roll selisih langsung dari daftar hitung ulang | Dari daftar hitung ulang, buka "Cari roll" di alat |
| HH-047 | Memotong roll pesanan biasa | Petugas Gudang | Belum ada, ringan | Sebagian potongan di alat, sebagian di HP | Tampilkan semua potongan, atau hapus potong dari alat |
| HH-048 | Menimbang BS dan kirim perbaikan | Petugas Gudang | Belum ada, ringan |  |  |
| HH-036 | Opname satu gudang berisi barang beberapa PT | Petugas Gudang | Jalan, ada catatan, ringan | Belum bisa dibuktikan dengan data contoh |  |
| HH-044 | Mencari satu roll dengan penunjuk sinyal | Petugas Gudang | Jalan, ada catatan, ringan | Belum dibuktikan ulang di alat sejak diubah |  |
| HH-045 | Memindai roll yang berada di gudang lain atau sedang menuju ke sini | Petugas Gudang | Jalan, ada catatan, ringan | Lihat ALUR_DAN_LACAK_BARANG.md, Celah 1 dan 2; berlaku juga di alat |  |

### Alat pindai: sambungan dan pemakai

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| HH-057 | Memasang aplikasi alat dari berkas yang ada | Admin | Rusak, sedang | Alat yang dipasang dari berkas itu memakai aplikasi lama | Bangun dan simpan versi 0.5.4, lalu catat versi di setiap alat |
| HH-053 | Pesan di layar alat yang sudah dicabut | Petugas Gudang | Jalan, ada catatan, ringan | Petugas mencari masalah WiFi | Tulis "Alat ini sudah dicabut, hubungi admin" |
| HH-054 | Petugas memakai alat gudang lain | Petugas Gudang | Jalan, ada catatan, ringan | Tidak ada kalimat yang menjelaskan mengapa tugasnya kosong | Tulis "Alat ini milik Soreang, lokasi kerja Anda Jakarta" |
| HH-058 | Aplikasi lama menyambung ke server baru | Petugas Gudang | Jalan, ada catatan, ringan | Tidak ada yang meminta alat diperbarui; versi terendah hanya ditulis, tidak diperiksa | Alat menampilkan "Perbarui aplikasi" bila versinya di bawah yang ditetapkan |
| HH-062 | Jam di alat salah | Petugas Gudang | Jalan, ada catatan, ringan |  |  |
| HH-063 | Server sibuk menolak sementara | Petugas Gudang | Jalan, ada catatan, ringan | Jarang terjadi, tetapi kirimannya tidak diulang sendiri | Anggap sebagai "coba lagi nanti" |

### Mesin printer label

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| PR-005 | Mencetak lagi label yang gagal | Petugas gudang | Jalan, ada catatan, sedang | Tiap label gagal menunggu kepala atau admin gudang; di shift tanpa mereka roll itu tidak berlabel. Dirancang begitu dan masih jadi pertanyaan ke pemilik, lihat docs/gelombang-besar (G1-B). | Izinkan petugas mencetak lagi label yang JELAS gagal (cip kosong). Yang hasilnya tidak pasti tetap lewat kepala gudang. |
| PR-007 | Kertas habis dan baru diganti lewat dari 10 menit | Petugas gudang | Jalan, ada catatan, ringan | Label yang sedang dicetak akan ditandai "tidak pasti" dan harus diputuskan Admin Gudang. | Uji dengan printer asli. |
| PR-008 | Pita tinta (ribbon) habis di tengah cetakan | Petugas gudang | Jalan, ada catatan, ringan | Belum ada bukti label kosong atau pudar akan ketahuan sistem. | Uji dengan printer asli. |

### Cetak ulang

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| PR-016 | Menekan "Cetak label" pada roll yang sudah bertag | Petugas gudang | Jalan, ada catatan, sedang | Petugas bisa mengira label RFID sudah dicetak, dan riwayat mencatat label yang tidak pernah keluar. | Jadikan cetak ulang RFID tombol utama, dan catat label peramban hanya sesudah petugas menyatakan jadi. |

### Memilih dan memindah printer

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| PR-018 | Membatalkan cetakan milik orang lain | Petugas gudang | Jalan, ada catatan, ringan | Dirancang begitu: batal milik orang lain butuh kepala gudang. | Biarkan, atau samakan aturan pindah dan batal. |
| PR-020 | Membuka dialog cetak saat printer yang terakhir dipakai sedang mati | Admin Gudang | Jalan, ada catatan, ringan | Yang terburu-buru menekan cetak ke printer mati dan labelnya menunggu. | Bila printer terakhir mati dan ada yang siap di gudang yang sama, pilih yang siap. |
| PR-021 | Mencetak roll di gudang yang belum punya printer tanpa memilih printer tujuan | Petugas gudang Rancamalang | Jalan, ada catatan, ringan | Printer dikaitkan ke satu gudang, bukan ke satu kompleks. | Anggap printer di kompleks yang sama sebagai printer gudang sendiri. |
| PR-022 | Melihat berapa label yang menunggu sebelum memilih printer | Petugas gudang | Jalan, ada catatan, ringan | Label tanpa printer tujuan ikut dicetak printer gudang itu, tetapi tidak dihitung. | Hitung juga label gudang yang belum punya printer tujuan. |
| PR-023 | Mencetak ulang roll bertag RFID ke printer khusus label QR | Petugas gudang | Jalan, ada catatan, ringan | Roll yang label RFID-nya rusak bisa berakhir dengan label tanpa cip. Dirancang begitu: jenis label mengikuti printer. | Beri peringatan bila roll bertag akan diberi label tanpa cip. |

### Macet dan putus

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| PR-026 | Menyatakan label yang ragu-ragu ternyata sudah jadi | Admin Gudang | Jalan, ada catatan, ringan | Tanpa C5, satu-satunya jalan adalah cetak ulang dengan tag baru dan label yang sudah jadi dibuang. Dirancang begitu supaya cip kosong tidak lolos. | Pastikan tiap gudang berprinter punya alat C5. |

### Antrean

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| PR-030 | Mencetak ulang satu label rusak saat ada cetakan besar di depan | Petugas gudang | Jalan, ada catatan, sedang | Tidak ada pilihan "dahulukan". Bila ada cetakan 500 roll barang datang, satu label pengganti untuk truk yang menunggu ikut antre di belakangnya. | Dahulukan cetak ulang 1 sampai 5 label, atau beri tombol "Dahulukan". |
| PR-033 | Melihat kapan printer terakhir mengeluarkan label | Admin Gudang | Jalan, ada catatan, ringan | Nilainya hanya diingat selama program menyala, jadi bisa dikira printer tidak pernah bekerja. | Ambil dari riwayat cetak di server. |

### Barang datang

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| PR-035 | Label keluar sendiri begitu roll diterima | Petugas gudang | Belum ada, sedang | Label bisa lupa dicetak, dan tidak ada pengingat "roll baru belum berlabel" di Kotak Kerja. | Tambahkan pengaturan "cetak otomatis saat selesai terima" per gudang yang punya printer. |
| PR-036 | Menekan "Cetak Label Semua Roll" di pesanan pembelian | Manajer | Jalan, ada catatan, ringan | Tulisannya menyebut printer padahal hanya jendela peramban, dan ada 4 tombol cetak yang mirip berjajar. | Sisakan satu tombol "Cetak label" yang menanyakan jenis dan printernya. |

### Roll dianggap bertag padahal labelnya belum dicetak

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| PR-042 | Memberangkatkan roll yang nomor tagnya ada, tetapi labelnya belum pernah dicetak | Petugas gudang | Rusak, berat | Sistem menganggap roll bertag begitu nomornya dibuat, sehingga pemeriksaan saat berangkat tidak menahannya. Gerbang juga tidak akan membaca roll itu. | Anggap roll bertag hanya bila labelnya sudah terbukti tercetak atau cipnya pernah terbaca alat. |
| PR-039 | Mencari di HP roll yang baru datang dan belum dicetak labelnya | Petugas gudang | Rusak, sedang | Nomor tag dibuat saat roll diterima, jadi sistem menganggap roll sudah bertag walau labelnya belum ada. Roll yang lupa dicetak tidak terlihat dari HP. | Hitung "belum bertag" dari label yang benar-benar sudah tercetak, atau tampilkan tanda "label belum dicetak" di HP dan di daftar. |
| PR-040 | Memuat roll yang nomor tagnya sudah ada tetapi labelnya belum pernah dicetak | Petugas gudang, Admin Gudang | Rusak, sedang | Alat menunggu cip yang tidak pernah ada, dan jalan pengecualian tertutup. Truk menunggu sampai ada yang sadar labelnya belum dicetak, atau yang berizin menyetujui berangkat tanpa cek muat. | Di cek muat, perlakukan "label belum pernah dicetak" sama dengan "belum bertag": tampilkan tombol cetak dan izinkan pengecualian beralasan. |
| PR-041 | Mengetahui dari kartu roll apakah labelnya sudah dicetak | Petugas gudang | Jalan, ada catatan, ringan | Petugas tidak tahu label belum pernah ada, dan cetakan pertama tercatat sebagai "Label rusak". | Tulis "Label belum pernah dicetak" di kartu dan ganti tombolnya menjadi "Cetak label". |

### Hasil potong

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| PR-044 | Mengganti label roll induk yang ukurannya sudah berkurang | Petugas gudang | Jalan, ada catatan, sedang | Tanda itu hanya terlihat bila riwayat label roll dibuka satu per satu. Daftar label yang perlu dicetak ulang hanya ada untuk pergantian kode produk, tidak untuk jumlah. | Buat daftar roll yang isi labelnya sudah tidak cocok, dan tawarkan cetak label induk langsung sesudah potong. |

### Barang selain barang datang

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| PR-046 | Mencetak label langsung dari dokumen makloon, produksi, atau retur | Petugas gudang | Belum ada, ringan | Petugas harus pindah ke RFID, Cetak & Verifikasi, lalu mencari rollnya di sana. | Pasang tombol "Cetak label" yang sama di hasil makloon, hasil produksi, dan penerimaan retur. |
| PR-049 | Mengganti label sesudah roll berpindah PT | Admin Gudang | Jalan, ada catatan, ringan | Sesudah roll pindah PT, label lama masih menulis kode PT lama dan sistem tidak memberi tanda. | Ikutkan PT dalam pemeriksaan isi label. |

### Isi dan ukuran label

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| PR-051 | Mencetak label QR di printer 300 dpi | Petugas gudang | Rusak, ringan | Di printer 300 dpi label QR keluar mengecil di pojok kertas 58 × 40. Label RFID tidak kena karena mengikuti pengaturan printer. | Skalakan label QR mengikuti pengaturan dpi printer, seperti label RFID. |
| PR-053 | Mencetak label QR dari jendela peramban | Petugas gudang | Rusak, ringan | Kode sistem tampil di label, dan angka memakai titik sehingga bisa terbaca lima ribu. | Tulis nama gudang dan angka dengan koma. |
| PR-052 | Mencetak label roll yang belum punya lot pemasok | Petugas gudang | Jalan, ada catatan, ringan | Dua label roll yang sama bisa berbeda isi. Tulisan LOT-000000 di label printer adalah keputusan pemilik (label versi 3). | Samakan isi label peramban dengan label printer. |
| PR-054 | Membuat label harga produk dari kartu produk | Petugas gudang | Jalan, ada catatan, ringan | Tidak bisa dikirim ke printer gudang, dan ukurannya bukan 70 × 22 maupun 58 × 40. | Kirim lewat antrean printer yang sama, atau hilangkan bila tidak dipakai. |

### Roll lama (stok awal)

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| PR-057 | Mencetak label roll lama saat sedang mendaftar di rak | Petugas gudang | Jalan, ada catatan, sedang | Label tidak bisa ditempel saat orang masih berdiri di depan rak; harus kembali sesudah persetujuan. Dirancang begitu, tetapi merepotkan. | Pertimbangkan mencetak label begitu hitungan disetujui gudang. |

### Alat pindai genggam (C5)

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| PR-060 | Mencetak label langsung dari HP tanpa PC printer | Petugas gudang | Jalan, ada catatan, ringan | Roll yang labelnya dicetak dengan cara ini tetap tidak punya cip. | Tulis "tanpa cip" di tombolnya. |

### 1. Pengaturan 3 antena

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| RD-008 | Memasang gate baru dari nol lewat formulir | Admin | Rusak, sedang | Pemilik tidak bisa menyetel 3 antena gate baru sendiri; harus lewat berkas teknisi dulu. | Formulir memulai dari profil bawaan 3 antena (atas, kiri, kanan) dengan daya aman. |
| RD-010 | Mengubah batas kuat sinyal, jeda tutup, dan batas lama lintasan | Admin | Belum ada, sedang | Penyetelan di gudang (tag rak ikut terbaca, muatan lambat) tetap butuh teknisi. | Tambahkan formulir ambang dengan batas aman, alasan, dan riwayat seperti formulir antena. |
| RD-009 | Mencegah posisi antena kembar | Admin | Jalan, ada catatan, ringan | Salah isi posisi tidak ketahuan, sehingga bukti "terbaca di antena kiri" bisa menyesatkan. | Beri peringatan bila posisi kembar. |
| RD-011 | Membagi wewenang mengatur antena | Admin | Jalan, ada catatan, ringan | Di Monitor Gerbang tombolnya melihat nama peran "admin", bukan izin, padahal halaman Perangkat sudah memakai izin. Peran lain yang diberi izin tidak melihat tombol antena. | Tampilkan tombol berdasarkan izin perangkat. |
| RD-012 | Tahu bila kabel antena lepas | Petugas gudang | Jalan, ada catatan, ringan |  |  |

### 2. Layar tag terdeteksi

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| RD-017 | Melihat bacaan dan rombongan hari ini dari reader 3 antena | Petugas gudang, manajer | Rusak, berat | Tab Kegiatan masih membaca data reader lama. Pemilik akan mengira gate tidak bekerja. | Satukan sumber data Kegiatan, angka harian, dan unduhannya dengan reader U300. |
| RD-019 | Mendengar sirene saat merah | Petugas gudang | Rusak, berat | Sirene layar hanya bereaksi pada reader lama. | Bunyikan sirene saat hasil U300 berubah merah. Lampu/sirene di alat dicek terpisah. |
| RD-014 | Melihat tag yang sedang terbaca sebelum rombongan selesai lewat | Petugas gudang | Belum ada, berat | Permintaan pemilik "UI yang menunjukkan barang atau tag yang terdeteksi" belum terpenuhi untuk bacaan langsung. | Layar "Tag terbaca sekarang": barang, nomor roll, PT, antena, dBm, jam, status dokumen. |
| RD-018 | Melihat alarm dari reader 3 antena | Admin Gudang | Rusak, sedang | Dua tempat alarm yang isinya berbeda. | Arahkan alarm U300 ke tab yang sama. |
| RD-015 | Membaca nama barang, PT, antena, dan kuat sinyal di layar pantau/kios | Petugas gudang | Belum ada, sedang | Petugas harus mencari sendiri roll itu barang apa. | Tambahkan nama barang, warna/lot, PT, dan antena di tiap baris. |
| RD-021 | Melihat hasil di aplikasi reader | Teknisi | Jalan, ada catatan, sedang | Tidak ada daftar tag, nomor roll, atau nama barang. | Tampilkan daftar roll lintasan terakhir di reader. |
| RD-022 | Membaca riwayat di Kesehatan & dokumen | Petugas gudang | Jalan, ada catatan, ringan | Label itu menyesatkan. | Ganti label menjadi "Tidak ada transaksi" bila tidak ada yang berubah. |

### 3. Pengenalan barang keluar

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| RD-031 | Roll surat jalan B naik ke mobil surat jalan A | Petugas gudang | Rusak, berat | Barang bisa terkirim ke pelanggan yang salah dan gate tidak menahan. | Wajib pilih surat jalan/mobil sebelum muat, atau kuning bila satu rombongan berisi lebih dari satu mobil. |
| RD-039 | Muatan padat yang semua tag-nya terbaca lemah | Petugas gudang | Rusak, berat | Muatan nyata bisa lewat tanpa tanda apa pun di gate. Baru ketahuan saat surat jalan berangkat (roll dianggap belum lewat). Dirancang begitu untuk orang/forklift kosong, tetapi kasus ini bukan kosong. | Bila sinar terpotong penuh dan ada roll berdokumen yang lemah, jadikan KUNING. |
| RD-044 | Pelanggan mengambil, barang keluar lewat gate | Petugas gudang | Rusak, berat | Urutan wajar di gudang (cek kode, serahkan, lalu keluar pintu) membuat gate terkunci dan pelanggan tertahan sampai Admin Gudang membuka. | Roll yang baru diserahkan lewat ambil sendiri dan belum tercatat lewat gate dianggap sah. |
| RD-032 | Mengembalikan barang ke pemasok lewat gate | Admin Gudang | Rusak, sedang | Jenis dokumen retur pemasok tidak dikenal gate. Kerja berhenti sampai kunci dibuka. | Tambahkan retur pemasok sebagai dokumen keluar yang sah. Gedung Retur tanpa gate tidak terdampak. |
| RD-025 | Mobil berangkat dengan roll kurang | Petugas gudang | Jalan, ada catatan, sedang | Saat sesi ditutup, roll yang sudah dicek muat dihitung lewat walau gate tidak pernah membacanya: 4 dari 5 ditutup HIJAU. | Tulis "sisa 2 roll belum lewat" di layar gate dan bedakan "terbaca gate" dengan "cek muat". |
| RD-033 | Barang keluar manual lewat gate | Admin Gudang | Jalan, ada catatan, sedang | Menunggu keputusan pemilik. | Putuskan: dikenal gate sebagai dokumen sah, atau wajib lewat pintu lain. |
| RD-046 | Transfer antar PT | Admin Gudang | Jalan, ada catatan, ringan |  |  |

### 3. Pengenalan barang masuk

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| RD-053 | Barang kembali ke gudang asal sesudah transfer dibatalkan | Admin Gudang | Rusak, sedang | Barang yang memang harus pulang ditolak. Kerja berhenti sampai kunci dibuka. | Status "kembali" diterima di gudang asal sebagai masuk yang sah. |
| RD-055 | Sisa bahan makloon kembali lewat gate masuk | Petugas gudang | Jalan, ada catatan, ringan | Hanya dokumen makloon keluar yang dikenal. | Kenali kepulangan makloon. |
| RD-056 | Barang baru dari pemasok | Petugas gudang | Jalan, ada catatan, ringan |  |  |
| RD-057 | Barang retur dari pelanggan | Petugas gudang | Jalan, ada catatan, ringan |  |  |

### 4. Hubungan dengan stok dan dokumen

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| RD-058 | Apakah gate keluar mengubah stok atau surat jalan | Petugas gudang | Jalan, ada catatan, ringan |  |  |
| RD-060 | Roll transfer punya lokasi rak | Petugas gudang | Jalan, ada catatan, ringan | Perlu langkah handheld untuk menaruh di rak. | Buat tugas "taruh di rak" otomatis. |

### 5. Gangguan dan alarm

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| RD-071 | Gate masuk dan keluar bersebelahan saling membaca | Admin | Belum ada, berat | Roll di gate keluar bisa terbaca di gate masuk sebelahnya. | Bangun penengah dua gate, uji di tata letak berdampingan bersekat. |
| RD-072 | Gate dipakai sebelum photo-eye terpasang | Petugas gudang | Jalan, ada catatan, sedang | Antrean periksa akan penuh sampai photo-eye dipasang. | Pasang photo-eye sebelum gate dipakai harian. |
| RD-073 | Melihat gate mana yang masih terkunci | Admin Gudang | Rusak, ringan | Admin Gudang mengira gate masih terkunci. | Segarkan status kunci saat daftar dimuat. |
| RD-062 | Gate saat ERP tidak terjangkau | Petugas gudang | Jalan, ada catatan, ringan |  |  |
| RD-063 | Bacaan saat putus dikirim belakangan | Admin Gudang | Jalan, ada catatan, ringan | Gate terkunci karena kejadian lama. | Bukti susulan masuk antrean tanpa mengunci gate. |
| RD-074 | Simulasi lintasan untuk melatih petugas | Admin | Jalan, ada catatan, ringan |  |  |

### 6. Keputusan pemilik dibanding kode

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| RD-080 | Keputusan K-RFID-08 target uji: sudah sampai mana | pemilik | Belum ada, sedang | Tanpa angka, "tidak ada celah" tidak bisa dibuktikan. | Tetapkan misalnya jumlah lintasan uji dan batas roll terlewat. |
| RD-083 | Keputusan K-RFID-11 tag stok lama: sudah sampai mana | pemilik | Jalan, ada catatan, sedang | Roll tanpa tag tidak terlihat gate sama sekali. | Selesaikan penempelan tag sebelum gate dipakai menahan barang. |
| RD-085 | Aplikasi reader siap dipasang | Teknisi | Jalan, ada catatan, sedang | Reader yang dipasang dari folder itu bukan versi terbaru. | Bangun 0.5.2 lalu uji di U300 sebelum dikirim ke gudang. |
| RD-086 | Keputusan K-RFID-04 gate berdampingan: sudah sampai mana | pemilik | Belum ada, ringan |  |  |
| RD-075 | Keputusan K-RFID-01 photo-eye: sudah sampai mana | pemilik | Jalan, ada catatan, ringan | Menunggu pengadaan dan pemasangan. | Pasang 2 photo-eye per gate lalu uji. |
| RD-076 | Keputusan K-RFID-02 antena 920-923 MHz: sudah sampai mana | pemilik | Jalan, ada catatan, ringan | Data antena masih asumsi. | Cocokkan label antena yang datang. |
| RD-077 | Keputusan K-RFID-03 uji meja reader: sudah sampai mana | pemilik | Jalan, ada catatan, ringan | Menunggu alat. | Jalankan LAB_U300_LOKAL.md. |
| RD-078 | Keputusan K-RFID-05 setelan reader dan kabel: sudah sampai mana | pemilik | Jalan, ada catatan, ringan | Menunggu kalibrasi. | Ukur per antena di gudang. |
| RD-079 | Keputusan K-RFID-06 SOP gate: sudah sampai mana | pemilik | Jalan, ada catatan, ringan | Belum disahkan. | Pemilik mengesahkan SOP. |

## Yang sudah jalan

### Alat pindai: muat dan kirim

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| HH-001 | Cek muat pesanan: Mulai cek muat, pindai semua roll, selesaikan | Petugas Gudang | komputer, HP, alat pindai | dijalankan |
| HH-005 | Cek muat pesanan: Kiriman kedua dicek sesudah kiriman pertama berangkat | Petugas Gudang | komputer, HP, alat pindai | dijalankan |
| HH-006 | Cek muat pesanan: Dua alat memindai satu muatan bersama-sama | Petugas Gudang | komputer, HP, alat pindai | dijalankan |
| HH-007 | Cek muat pesanan: Roll di sekitar truk ikut terbaca (sinyal lemah) | Petugas Gudang | komputer, alat pindai | dijalankan |
| HH-008 | Cek muat pesanan: Mengeluarkan roll asing bersinyal kuat dengan alasan | Petugas Gudang | komputer, alat pindai | dijalankan |
| HH-013 | Cek muat sample: Cek muat barang sample | Petugas Gudang | komputer, HP, alat pindai | dijalankan |
| HH-014 | Kirim bahan makloon: Cek muat bahan ke mitra makloon | Petugas Gudang | komputer, alat pindai | dijalankan |

### Alat pindai: barang masuk

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| HH-019 | Cek label tercetak: Memeriksa tag yang baru dicetak bisa dibaca | Petugas Gudang | komputer, alat pindai | dijalankan |
| HH-020 | Simpan antar gedung (PA): Tiba di gedung simpan | Petugas Gudang | komputer, HP, alat pindai | dijalankan |
| HH-023 | Transfer antar gudang: Menerima transfer dengan tag dan rak tujuan | Petugas Gudang | komputer, HP, alat pindai | dijalankan |
| HH-024 | Transfer antar gudang: Menerima transfer yang rollnya belum bertag | Petugas Gudang | komputer, HP, alat pindai | dijalankan |
| HH-026 | Transfer antar gudang: Dua alat menerima roll yang sama | Petugas Gudang | komputer, HP, alat pindai | dijalankan |
| HH-031 | Daftar stok awal: Mendaftarkan roll lama, menulis tag, menandai rak selesai | Petugas Gudang | komputer, HP, alat pindai | dijalankan |
| HH-032 | Daftar stok awal: Kain yang belum dikenal: catat dengan foto | Petugas Gudang | komputer, HP, alat pindai | dijalankan |

### Alat pindai: stok

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| HH-039 | Pasang tag roll lama: Menulis tag baru pada roll tanpa tag | Petugas Gudang | komputer, alat pindai | dijalankan |
| HH-040 | Ganti tag rusak: Menulis tag pengganti atau gagal menulis | Petugas Gudang | komputer, alat pindai | dijalankan |
| HH-043 | Ubah data roll: Membetulkan panjang, lot, grade, rak | Petugas Gudang | komputer, HP, alat pindai | dijalankan |
| HH-046 | Potong: Memotong sample | Petugas Gudang | komputer, HP, alat pindai | dijalankan |

### Alat pindai: sambungan dan pemakai

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| HH-049 | Tanpa sinyal: Memindai saat WiFi putus lalu tersambung lagi | Petugas Gudang | HP, alat pindai | dijalankan |
| HH-050 | Tanpa sinyal: Kiriman yang sama dikirim dua kali | Petugas Gudang | HP, alat pindai | dijalankan |
| HH-051 | Ganti petugas: Petugas berganti saat masih ada kiriman tertunda | Petugas Gudang | alat pindai | dijalankan |
| HH-052 | Alat hilang: Alat dicabut izinnya dari komputer | Admin Gudang | komputer, alat pindai | dijalankan |
| HH-055 | Jarak baca: Mengatur daya Dekat, Normal, Jauh per jenis tugas | Admin | komputer, alat pindai | dijalankan |
| HH-056 | Daftar alat: Melihat alat, pemakai, dan pekerjaan terakhir | Admin | komputer | dijalankan |
| HH-059 | Kecocokan aplikasi dan server: Semua panggilan aplikasi alat ke server versi sekarang | Admin | alat pindai | dijalankan |
| HH-060 | Kabar langsung: Daftar di alat berubah sendiri saat ada pekerjaan baru | Petugas Gudang | komputer, HP, alat pindai | dijalankan |
| HH-061 | Kabar langsung: Melihat siapa yang sedang mengerjakan dokumen yang sama | Petugas Gudang | alat pindai | dijalankan |

### Mesin printer label

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| PR-001 | Program penghubung printer: Kirim label dari aplikasi ke printer sampai tercatat "tercetak" | Petugas gudang | komputer, HP | dijalankan |
| PR-002 | Antrean lama: Label yang sudah menunggu sejak hari lain ikut keluar saat printer dinyalakan | Petugas gudang | komputer, HP | dijalankan |
| PR-003 | Kertas habis: Kertas habis di tengah cetak 8 label, lalu kertas diganti | Petugas gudang | komputer, HP | dijalankan |
| PR-004 | Label gagal ditulis: Satu label gagal ditulis cipnya di tengah cetakan | Petugas gudang | komputer, HP | dijalankan |
| PR-006 | Izin mencetak: Siapa yang boleh mencetak, memutuskan label ragu, dan mengatur printer | Semua peran | komputer, HP | dijalankan |

### Cetak ulang

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| PR-009 | Label rusak: Cetak ulang SATU label yang sobek | Petugas gudang | komputer, HP | dijalankan |
| PR-010 | Label lama: Memindai label lama yang sudah diganti | Petugas gudang | komputer, HP | dijalankan |
| PR-011 | Riwayat label: Melihat berapa kali label satu roll dicetak dan oleh siapa | Petugas gudang | komputer, HP | dijalankan |
| PR-012 | Cetak dobel: Menekan tombol cetak dua kali | Petugas gudang | komputer, HP | dijalankan |
| PR-013 | Dua orang bersamaan: Tiga orang mencetak roll yang sama pada saat yang sama | Petugas gudang, Admin gudang, Manajer | komputer, HP | dijalankan |
| PR-014 | Cetak ulang dari HP: Memindai roll di HP lalu mencetak ulang labelnya | Petugas gudang | HP | dijalankan |
| PR-015 | Cetak ulang satu barang atau lot: Mencetak ulang semua roll satu PO, lot, atau penerimaan | Petugas gudang | komputer, HP | dibaca kodenya |

### Memilih dan memindah printer

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| PR-017 | Pindah printer: Memindahkan label yang masih menunggu ke printer lain | Petugas gudang | komputer, HP | dijalankan |
| PR-019 | Printer gudang lain: Petugas Rancamalang mencetak di printer Jakarta | Petugas gudang Rancamalang | komputer, HP | dijalankan |

### Macet dan putus

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| PR-024 | Label macet: Satu label macet di tengah cetakan 6 label | Petugas gudang | komputer, HP, alat pindai | dijalankan |
| PR-025 | PC printer mati: PC penghubung mati mendadak di tengah cetak lalu dinyalakan lagi | Petugas gudang | komputer, HP | dijalankan |
| PR-027 | Kabel atau jaringan printer putus: Sambungan putus di tengah cetakan, balasan printer dobel, dan cip terbaca salah | Petugas gudang | komputer, HP | dijalankan |
| PR-028 | Dua PC untuk satu printer: Program penghubung dinyalakan di dua PC untuk printer yang sama | Admin IT | komputer | dijalankan |

### Mengecek label sesudah cetak

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| PR-029 | Verifikasi cetak di komputer: Mengetik atau menempel kode tag untuk mencocokkan label | Petugas gudang | komputer | dijalankan |

### Antrean

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| PR-031 | Layar antrean di komputer: Melihat keadaan printer dan label yang perlu diputuskan | Admin Gudang | komputer | dijalankan |
| PR-032 | Antrean di HP: Melihat label yang menunggu dari HP | Petugas gudang | HP | dijalankan |

### Barang datang

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| PR-034 | Selesai terima di HP: Menerima 2 roll di HP lalu mencetak labelnya | Petugas gudang | HP | dijalankan |
| PR-037 | Cetakan besar: Mengirim 501 label sekaligus lalu membatalkannya | Petugas gudang | komputer, HP | dijalankan |
| PR-038 | Barang masuk manual: Mencetak label sesudah mencatat barang masuk manual | Petugas gudang | komputer, HP | dibaca kodenya |

### Hasil potong

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| PR-043 | Label potongan: Memotong roll lalu mencetak label potongannya | Petugas gudang | komputer, HP | dijalankan |

### Barang selain barang datang

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| PR-045 | Makloon, retur, dan hasil produksi: Mencetak label roll hasil makloon, roll retur, dan roll hasil produksi | Admin Gudang | komputer, HP | dijalankan |
| PR-047 | Beberapa gudang sekali cetak: Mencetak ulang roll dari dua gudang dalam satu kali tekan | Admin Gudang | komputer, HP | dijalankan |
| PR-048 | Karung sisa (BS): Mencetak label karung BS | Admin Gudang | komputer, HP | dijalankan |

### Isi dan ukuran label

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| PR-050 | Label RFID 70 × 22 mm: Isi label roll dari printer RFID | Petugas gudang | komputer, HP, alat pindai | dijalankan |

### Dokumen kertas

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| PR-055 | Dokumen A4: Mencetak surat jalan, surat pengambilan, bukti kedatangan, dan daftar put-away | Petugas gudang | komputer, HP | dijalankan |

### Roll lama (stok awal)

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| PR-056 | Pendaftaran stok awal: Mendaftarkan 2 roll lama lalu mencetak labelnya | Admin Gudang | komputer, HP | dijalankan |
| PR-058 | Roll temuan opname: Mencetak label roll yang ditemukan saat opname | Admin Gudang | komputer, HP | dijalankan |

### Alat pindai genggam (C5)

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| PR-059 | Cetak ulang dari alat: Mencetak ulang dan mencocokkan label memakai alat pindai C5 | Petugas gudang | alat pindai | dibaca kodenya |

### 1. Pengaturan 3 antena

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| RD-001 | Daya per antena: Mengatur dBm berbeda untuk antena atas, kiri, kanan | Admin | komputer, alat pindai | dijalankan |
| RD-002 | Hidup/mati per antena: Mematikan satu antena | Admin | komputer, alat pindai | dijalankan |
| RD-003 | Batas daya aman: Menaikkan daya di atas batas 16 dBm | Admin | komputer | dijalankan |
| RD-004 | Wilayah frekuensi: Memilih region Indonesia 920-923 MHz | Admin | komputer, alat pindai | dijalankan |
| RD-005 | Sesi baca: Mengatur sesi baca Gen2 (S0-S3), target, dan Q | Admin | komputer, alat pindai | dijalankan |
| RD-006 | Bukti terpasang di alat: Membandingkan daya yang diminta dengan yang benar-benar terpasang | Admin, petugas gudang | komputer, alat pindai | dijalankan |
| RD-007 | Riwayat dan pulihkan: Melihat versi lama dan mengembalikan | Admin | komputer, alat pindai | dijalankan |

### 2. Layar tag terdeteksi

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| RD-013 | Hasil di komputer: Melihat hasil rombongan terakhir (hijau, kuning, merah) | Petugas gudang, Admin Gudang | komputer, alat pindai | dijalankan |
| RD-016 | Rincian antrean periksa: Melihat antena, dBm, jumlah baca, dan jam per roll | Admin Gudang | komputer, alat pindai | dijalankan |
| RD-020 | Layar kios: Layar besar di samping gate | Petugas gudang | komputer, alat pindai | dijalankan |
| RD-023 | Layar gate di HP: Membuka Monitor Gerbang di HP | Petugas gudang | HP, alat pindai | dijalankan |

### 3. Pengenalan barang keluar

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| RD-024 | Sesuai surat jalan: Semua roll surat jalan lewat | Petugas gudang | komputer, alat pindai | dijalankan |
| RD-026 | Roll asing ikut: Roll di luar surat jalan terbawa | Petugas gudang | komputer, alat pindai | dijalankan |
| RD-027 | Roll karantina: Roll karantina dibawa keluar | Petugas gudang | komputer, alat pindai | dijalankan |
| RD-028 | Sudah pernah keluar: Roll yang sudah terkirim lewat lagi | Petugas gudang | komputer, alat pindai | dijalankan |
| RD-029 | Dokumen batal: Surat jalan atau pesanan dibatalkan | Petugas gudang | komputer, alat pindai | dijalankan |
| RD-030 | Beberapa surat jalan satu mobil: Dua surat jalan dimuat bersama | Petugas gudang | komputer, alat pindai | dijalankan |
| RD-034 | Transfer keluar: Transfer antar gudang keluar | Petugas gudang | komputer, alat pindai | dijalankan |
| RD-035 | Makloon keluar: Bahan ke makloon | Petugas gudang | komputer, alat pindai | dijalankan |
| RD-036 | Perbaikan keluar: Barang keluar untuk perbaikan | Petugas gudang | komputer, alat pindai | dijalankan |
| RD-037 | Tag tak dikenal: Tag asing bersinyal kuat | Petugas gudang | komputer, alat pindai | dijalankan |
| RD-038 | Tag rak terbaca: Tag di rak dekat gate ikut terbaca | Petugas gudang | komputer, alat pindai | dijalankan |
| RD-040 | Maju mundur: Forklift mundur lalu maju lagi | Petugas gudang | komputer, alat pindai | dijalankan |
| RD-041 | Dua muatan beriringan: Muatan kedua lewat saat tag muatan pertama masih terbaca | Petugas gudang | komputer, alat pindai | dijalankan |
| RD-042 | Orang lewat: Orang tanpa barang memotong sinar | Petugas gudang | komputer, alat pindai | dijalankan |
| RD-043 | Pesanan dipecah: Satu pesanan menjadi dua surat jalan | Petugas gudang | komputer, alat pindai | dijalankan |
| RD-045 | Sampel: Kirim sampel lewat gate | Petugas gudang | komputer, alat pindai | dibaca kodenya |
| RD-047 | Mode kerja pilih dokumen: Memilih surat jalan yang sedang dimuat | Petugas gudang | komputer, alat pindai | dijalankan |
| RD-048 | Mengeluarkan roll asing: Lintasan merah: menerima roll yang benar, menolak roll asing | Admin Gudang | komputer, alat pindai | dijalankan |

### 3. Pengenalan barang masuk

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| RD-049 | Transfer masuk: Terima transfer di gudang tujuan | Petugas gudang | komputer, alat pindai | dijalankan |
| RD-050 | Putaway masuk: Barang masuk dengan dokumen putaway | Petugas gudang | komputer, alat pindai | dijalankan |
| RD-051 | Roll gudang sendiri: Roll milik gudang ini terbaca di gate masuk | Petugas gudang | komputer, alat pindai | dijalankan |
| RD-052 | Roll gudang lain: Roll gudang lain masuk tanpa dokumen | Petugas gudang | komputer, alat pindai | dijalankan |
| RD-054 | Perbaikan masuk: Barang kembali dari perbaikan | Petugas gudang | komputer, alat pindai | dijalankan |

### 4. Hubungan dengan stok dan dokumen

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| RD-059 | Gate masuk: Apakah gate masuk mengubah stok | Petugas gudang | komputer, alat pindai | dijalankan |
| RD-061 | Cek muat saat reader mati: Cek muat handheld wajib bila gate tidak sehat | Petugas gudang | komputer, HP, alat pindai | dijalankan |

### 5. Gangguan dan alarm

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| RD-064 | Jam reader salah: Jam alat maju 1 jam, mundur 10 menit, atau belum cocok | Admin Gudang | komputer, alat pindai | dijalankan |
| RD-065 | Bacaan ganda: Kiriman yang sama dikirim ulang | sistem | alat pindai | dijalankan |
| RD-066 | Photo-eye rusak: Sensor sinar mati | Petugas gudang | komputer, alat pindai | dijalankan |
| RD-067 | Reader mati: Tahu bila reader berhenti | Petugas gudang | komputer, alat pindai | dijalankan |
| RD-068 | Alarm merah terkunci: Lintasan bersih sesudah merah | Petugas gudang | komputer, alat pindai | dijalankan |
| RD-069 | Siapa yang membuka: Membuka kunci merah | Admin Gudang | komputer, alat pindai | dijalankan |
| RD-070 | Antrean periksa: Mendapat daftar lintasan yang perlu diperiksa | Admin Gudang | komputer, alat pindai | dijalankan |

### 6. Keputusan pemilik dibanding kode

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| RD-081 | K-RFID-09 satu kunci merah: Keputusan K-RFID-09 satu kunci merah: sudah sampai mana | pemilik | alat pindai | dijalankan |
| RD-082 | K-RFID-10 dokumen bertahap: Keputusan K-RFID-10 dokumen bertahap: sudah sampai mana | pemilik | alat pindai | dijalankan |
| RD-084 | K-GDG-01 gate di gedung simpan: Keputusan K-GDG-01 gate di gedung simpan: sudah sampai mana | pemilik | alat pindai | dijalankan |
| RD-087 | K-RFID-07 penggabungan: Keputusan K-RFID-07 penggabungan: sudah sampai mana | pemilik | alat pindai | dijalankan |
| RD-088 | K-GDG-02 peran gate: Keputusan K-GDG-02 peran gate: sudah sampai mana | pemilik | alat pindai | dijalankan |
