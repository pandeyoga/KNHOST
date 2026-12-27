# WorkHub: tugas, kanal, papan pantau

> **Ditampung, 27 Des 2026. Laporan saja, tidak ada kode yang diubah.** 83 aktivitas diperiksa di komputer dan HP dengan akun admin, manajer, Finance, Admin
> Gudang, petugas gudang, QC, MD Quality, sales, dan sopir. Bahasa asisten yang sebenarnya tidak dinilai karena kunci AI tidak ada di sini.

## Ringkasan

| Kelompok | Aktivitas | Jalan | Ada catatan | Rusak | Belum ada |
|---|---|---|---|---|---|
| 1. Daftar tugas | 10 | 5 | 3 | 0 | 2 |
| 2. Tugas otomatis | 15 | 7 | 5 | 1 | 2 |
| 3. Tugas manual, berulang, penugasan | 10 | 6 | 3 | 0 | 1 |
| 4. Kanal dan obrolan | 11 | 3 | 4 | 1 | 3 |
| 5. Kabar langsung, orang, dan PT | 5 | 2 | 2 | 1 | 0 |
| 6. Papan pantau atasan | 4 | 1 | 1 | 0 | 2 |
| 7. Asisten AI | 5 | 2 | 2 | 0 | 1 |
| 8. Modul: apakah pindah tangan jadi tugas? | 23 | 4 | 14 | 0 | 5 |
| **Jumlah** | **83** | **30** | **34** | **3** | **16** |

## Jawaban singkat

WorkHub **sudah bisa dipakai** untuk tugas perorangan, tugas berulang, kanal, obrolan di dokumen, dan lima tugas otomatis bawaan (ambil barang, labdip ditolak, perkiraan
mundur, periksa retur, tagih yang lewat tempo), ditambah pemicu lain yang bisa dinyalakan di Pengaturan. Tugas otomatis selesai sendiri saat dokumennya selesai.

**Belum memenuhi permintaan awal** (seperti Slack, pemantauan, pembagian kerja, pelacak):

| Yang diminta | Keadaan |
|---|---|
| Pembagian kerja | Hanya Admin, Manajer, Finance yang bisa membagi. Kepala gudang belum, sampai izinnya dinyalakan (WH-004) |
| Pemantauan | Atasan hanya melihat daftar datar; tidak ada jumlah dan yang telat per orang atau per divisi (WH-052, WH-006) |
| Pelacak | Hasil dikirim, dikembalikan, dan disetujui berjalan, tetapi tidak satu pun mengabari orangnya (WH-030) |
| Pengingat | Pelaksana tidak pernah diingatkan; yang dikabari hanya pemberi tugas, sekali (WH-032). Tugas otomatis yang telat tidak mengingatkan siapa pun (WH-025) |
| Tersambung ke seluruh ERP | 26 jenis dokumen bisa menjadi tugas; transfer, tagihan pemasok, kontrabon, uang muka, cuti, gaji, dan lainnya belum (WH-022) |
| Obrolan seperti Slack | Kanal dan obrolan dokumen ada; obrolan berdua dan kanal seluruh grup belum (WH-044, WH-038) |
| Asisten AI | Merangkum obrolan dan mengusulkan tugas; Tanya KN belum bisa membuat atau membaca tugas (AI-069, AI-154) |

## Pola di baliknya

1. **Kabar hanya dipasang di langkah pertama.** Tugas baru dikabarkan; langkah sesudahnya (dikembalikan, diubah, batal, selesai, telat) tidak.
2. **Pindah orang tidak ikut memindahkan pekerjaannya.** Hanya akun nonaktif yang tugasnya dicarikan penerima baru; pindah PT atau ganti peran tidak
   (WH-049, WH-050).
3. **Penerima ditentukan izin, dan izinnya kadang salah orang.** Tugas memeriksa retur jatuh ke gudang, padahal QC yang mengerjakan (WH-016).
4. **Dua daftar pekerjaan.** Antrean di layar masing-masing dan Kotak Kerja tidak saling mewakili (WH-001, WH-054).
5. **Pindah tangan antar bagian belum menjadi tugas**: transfer datang, siap kirim, PR disetujui, tagihan harus dibayar (WH-062 sampai WH-083).

Usul urutan: kabar di setiap langkah dan pengingat ke pelaksana; pindah orang memindahkan tugas; papan per orang dan per divisi; baru menambah pemicu.

## Yang paling berat

| No | Aktivitas | Yang terjadi | Bukti | Usul |
|---|---|---|---|---|
| WH-049 | Sales pindah ke PT lain | Penagihan toko menggantung tanpa ada yang tahu. | Dimas Prakoso dipindah dari Cipta Sandang ke Kanda: 2 tugas menagih (Konveksi Tanah Abang Makmur, PT Fashion Ibukota) tetap atas namanya, tetapi Dimas tidak bisa melihatnya. Pemindaian tidak memindahkan apa pun. | Perlakukan orang yang tidak lagi bertugas di PT itu seperti akun nonaktif. |

## Semua temuan

Nomor di kolom pertama tetap, dipakai saat memutuskan mana yang dikerjakan.

### 1. Daftar tugas

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| WH-005 | Menyaring menurut orang, yang telat, prioritas, atau status | Manajer | Belum ada, sedang | Atasan harus menggulir 72 baris untuk mencari yang telat milik satu orang. | Pasang saringan orang, telat, prioritas, status di Tim saya. |
| WH-006 | Melihat tugas satu divisi (gudang, sales, keuangan) | Manajer | Belum ada, sedang | Permintaan "daftar tugas divisi" belum terpenuhi. | Tambahkan saringan peran/lokasi di Tim saya. |
| WH-001 | Membuka satu daftar pekerjaan sendiri | Semua peran | Jalan, ada catatan, sedang | Petugas QC melihat Kotak Kerja kosong walau pekerjaannya ada. | Nyalakan aturan otomatis "SPK ditugaskan" sejak awal dan arahkan "Periksa barang retur" ke izin QC. |
| WH-004 | Melihat pekerjaan tim sebagai kepala bagian | Admin Gudang, Admin Sales, MD | Jalan, ada catatan, sedang | Dirancang begitu: izin bawaan hanya untuk Admin, Manajer, Finance. Kepala gudang tidak bisa membagi kerja sebelum izinnya dinyalakan di Peran & Hak Akses. | Beri izin "Tugas: tugaskan" dan "lihat tim" ke Admin Gudang, Admin Sales, dan MD. |
| WH-010 | Membuka daftar tugas dari aplikasi HP gudang | Petugas gudang | Jalan, ada catatan, sedang | Angka di menu tidak cocok dengan isi, dan Kanal hanya bisa dicapai lewat notifikasi atau tampilan lengkap. | Hitung juga tugas tim, dan tambahkan pintu Kanal di menu Lainnya. |

### 2. Tugas otomatis

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| WH-016 | Barang retur sampai, QC mendapat tugas | QC | Rusak, sedang | Aturan bawaan memakai izin inspeksi yang tidak dimiliki peran QC. Gudang yang melihat tugasnya, QC tidak. | Ganti izin aturan bawaan menjadi izin QC (qc.inspect). |
| WH-022 | Membuat pemicu dari dokumen apa saja | Admin | Belum ada, sedang | Transfer, tagihan supplier, kontrabon, uang muka, pindah dana, kas, penawaran, kontrak, perbaikan, koreksi rol, antar-PT, cuti, gaji, aset, dan denda tidak bisa jadi tugas walau lewat Pengaturan. | Daftarkan dokumen-dokumen itu ke daftar status, mulai dari transfer, tagihan supplier, dan perbaikan. |
| WH-025 | Mengingatkan tugas otomatis yang lewat tenggat | Penerima dan atasannya | Belum ada, sedang | Tugas dari sistem yang telat tidak pernah mengingatkan siapa pun; hanya warnanya berubah merah di daftar. | Ingatkan penerima sebelum dan sesudah tenggat, lalu atasannya. |
| WH-012 | Tugas selesai sendiri setelah barang diambil | Petugas gudang | Jalan, ada catatan, sedang | Tidak ada peringatan "sedang dikerjakan Eko" saat orang lain memindai, dan pelaku sebenarnya tidak tercatat di tugas. | Tampilkan peringatan saat memindai pesanan yang sudah diambil orang lain, dan catat siapa yang benar-benar memindai. |
| WH-013 | Tugas dibatalkan sendiri saat dokumennya batal | Petugas gudang | Jalan, ada catatan, sedang | Petugas yang sudah mulai mengambil barang tidak diberi tahu. | Kirim notifikasi ke orang yang memegang tugas begitu dokumennya batal. |
| WH-023 | Pesanan dikirim menjadi tugas Finance | Finance | Jalan, ada catatan, sedang | Finance dianggap pengawas, sehingga tugas untuk tim keuangan tidak masuk daftar pribadinya dan bisa terlewat. | Tampilkan tugas tim yang izinnya dipegang Finance di Giliran saya. |
| WH-017 | Mengganti penerima tugas di Pengaturan | Admin | Jalan, ada catatan, ringan | Perubahan aturan hanya berlaku untuk tugas baru. | Pindahkan juga tugas yang masih terbuka saat aturannya diubah. |
| WH-021 | Mengubah aturan tugas otomatis | Manajer | Jalan, ada catatan, ringan | Dirancang begitu: butuh akses Pusat Pengaturan. | Beri akses pengaturan bila manajer harus mengatur alur kerja. |

### 3. Tugas manual, berulang, penugasan

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| WH-032 | Pengingat sebelum jatuh tempo | Penerima | Belum ada, sedang | Orang yang harus mengerjakan tidak diingatkan. | Ingatkan penerima H-1 dan saat lewat; ulangi ke atasan bila masih terbuka. |
| WH-030 | Kirim hasil, dikembalikan, disetujui, dibuka lagi | Penerima dan pemberi | Jalan, ada catatan, sedang | Penerima tidak tahu tugasnya dikembalikan, dan pemberi tidak tahu tugasnya selesai, kecuali membuka Kotak Kerja. | Kirim notifikasi saat dikembalikan, dikirim untuk diperiksa, disetujui, dan dibuka lagi. |
| WH-031 | Mengubah tenggat/prioritas atau membatalkan | Pemberi tugas | Jalan, ada catatan, sedang | Penerima bisa bekerja dengan tenggat lama atau pada tugas yang sudah batal. | Beri tahu penerima saat tenggat, prioritas, atau status berubah. |
| WH-035 | Dua orang mengambil tugas yang sama | Petugas gudang | Jalan, ada catatan, ringan | Pesan penolakannya membingungkan. | Tulis "Sudah dikerjakan Eko Warehouse". |

### 4. Kanal dan obrolan

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| WH-040 | Mengarsipkan kanal | Pembuat kanal | Rusak, sedang | Riwayat percakapan yang diarsipkan tidak bisa dicapai. | Tambahkan "Tampilkan arsip" dan "Aktifkan lagi". |
| WH-038 | Kanal lintas PT atau seluruh perusahaan | Manajer | Belum ada, sedang | Tidak ada tempat bicara untuk seluruh grup atau gudang bersama. | Sediakan kanal grup yang anggotanya boleh dari beberapa PT. |
| WH-046 | Sales dan Desainer membahas satu pesanan khusus | Sales, Desainer | Belum ada, sedang | Tidak ada satu dokumen pun tempat keduanya bisa berbicara; hanya lewat kanal. | Bolehkan Sales membaca dan menulis di permintaan desain dari pesanannya sendiri. |
| WH-042 | Tahu ada balasan tanpa disebut namanya | Semua | Jalan, ada catatan, sedang | Balasan mudah terlewat: Sales bertanya, gudang menjawab, Sales tidak tahu. | Beri tahu orang yang sudah ikut menulis, dan tampilkan angka belum dibaca di tab Kanal. |
| WH-043 | Orang yang disebut di obrolan tugas ikut memantau | Yang disebut | Jalan, ada catatan, sedang | Keputusan "yang disebut ikut memantau" baru setengah jalan. | Tambahkan bagian "Saya pantau" dan kabar pesan baru. |
| WH-045 | Membicarakan satu dokumen di dokumennya | Semua yang boleh membuka dokumen | Jalan, ada catatan, sedang | Obrolan tidak terlihat langsung di dokumen yang paling sering dipakai. | Pasang tombol obrolan di rincian pesanan, PO, retur, dan SPK. |
| WH-044 | Mengobrol berdua langsung | Semua | Belum ada, ringan | Bagian "seperti Slack" ini belum dibuat. | Mulai dari pencarian pesan dan pesan pribadi. |
| WH-037 | Membuat kanal sendiri | Sales, Admin Gudang | Jalan, ada catatan, ringan | Dirancang begitu, tetapi kepala bagian tidak bisa membuat kanal timnya. | Beri izin bila perlu. |

### 5. Kabar langsung, orang, dan PT

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| WH-049 | Sales pindah ke PT lain | Admin, Manajer | Rusak, berat | Penagihan toko menggantung tanpa ada yang tahu. | Perlakukan orang yang tidak lagi bertugas di PT itu seperti akun nonaktif. |
| WH-050 | Petugas gudang menjadi sopir | Admin | Jalan, ada catatan, sedang | Tugas tertinggal pada orang yang sudah pindah kerja sampai manajer memindahkannya. | Kembalikan tugas ke tim begitu penerimanya kehilangan izinnya. |
| WH-051 | Mendapat kabar saat aplikasi ditutup | Petugas | Jalan, ada catatan, ringan |  |  |

### 6. Papan pantau atasan

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| WH-052 | Melihat jumlah tugas dan yang telat per orang | Manajer, pemilik | Belum ada, sedang | Permintaan "monitoring" belum terpenuhi: atasan tidak bisa menjawab "siapa paling terbebani" tanpa menghitung sendiri. | Buat papan: per orang jumlah terbuka, telat, selesai minggu ini, dan rata-rata lama pengerjaan. |
| WH-055 | Melihat siapa mengubah apa pada satu tugas | Manajer | Belum ada, sedang | Tidak bisa melihat kapan diterima, dikembalikan, atau dipindahkan. | Tampilkan garis waktu di jendela tugas. |
| WH-054 | Semua yang menunggu keputusan ada di Kotak Kerja | Manajer | Jalan, ada catatan, sedang | Atasan harus membuka dua tempat. Transfer, kontrabon, tagihan supplier, uang muka, cuti, dan lembur tidak tampil di Kotak Kerja. | Tampilkan jumlah Pusat Persetujuan di Kotak Kerja, atau gabungkan keduanya. |

### 7. Asisten AI

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| WH-060 | Bertanya "apa tugas saya hari ini" atau menyuruh membuat tugas | Semua | Belum ada, sedang | Sama dengan AI-154. Tanya KN dan WorkHub belum tersambung. | Tambahkan alat baca tugas dan kartu "Buat tugas". |
| WH-058 | Memakai asisten | Petugas gudang, Desainer, Sopir, QC | Jalan, ada catatan, ringan | Dirancang begitu: butuh izin Tanya KN. | Beri izin bila ingin dipakai. |
| WH-059 | Kualitas bahasa asisten sungguhan | Semua | Jalan, ada catatan, ringan |  |  |

### 8. Modul: apakah pindah tangan jadi tugas?

| No | Aktivitas | Siapa | Keadaan | Celah | Usul |
|---|---|---|---|---|---|
| WH-063 | Biaya kirim perlu diisi atau dicocokkan | Admin Gudang, Finance | Belum ada, sedang | Biaya yang belum diisi tidak mengingatkan siapa pun. | Buat pemicu "sudah terkirim, biaya belum diisi". |
| WH-066 | Membandingkan penawaran, kontrak akan habis | Pembelian | Belum ada, sedang | Kontrak yang akan habis baru diketahui bila halamannya dibuka. | Tambahkan tugas "perpanjang kontrak" 30 hari sebelumnya. |
| WH-068 | Barang dikirim ke gudang lain, gudang tujuan diberi tahu | Gudang tujuan | Belum ada, sedang | Gudang tujuan tidak diberi tahu barang sedang datang. | Tugas "Terima transfer" untuk gudang tujuan begitu dikirim. |
| WH-081 | Cuti, lembur, penggajian | Manajer, Finance | Belum ada, sedang | Karyawan dan atasan tidak dikabari lewat WorkHub. | Tugas "siapkan gaji" bulanan (sementara lewat tugas berulang) dan kabar keputusan cuti. |
| WH-082 | Rol perlu diperbaiki atau diputuskan | Gudang | Belum ada, sedang | lihat TUGAS_DAN_AKTIVITAS_GUDANG.md | Daftarkan sebagai pemicu. |
| WH-062 | Barang selesai dikemas, lalu diangkut | Admin Gudang, Sopir | Jalan, ada catatan, sedang | 42 surat jalan tidak punya penanggung jawab atau tenggat, dan judul di sopir keliru. | Nyalakan aturan status pengiriman, dan ganti judul menjadi "Kiriman belum selesai". |
| WH-065 | PR disetujui menjadi tugas buat PO | Pembelian | Jalan, ada catatan, sedang | Tanpa penanggung jawab dan tenggat selama aturannya mati. | Nyalakan sebagai bawaan. |
| WH-067 | Barang datang perlu dihitung dan dicek | Gudang | Jalan, ada catatan, sedang | lihat TUGAS_DAN_AKTIVITAS_GUDANG.md | Lihat berkas itu. |
| WH-069 | Jadwal hitung, selisih menunggu keputusan | Gudang, Manajer | Jalan, ada catatan, sedang | lihat TUGAS_DAN_AKTIVITAS_GUDANG.md | Nyalakan aturan status opname. |
| WH-070 | SPK ditugaskan ke petugas | QC, Admin Gudang | Jalan, ada catatan, sedang | Mati bawaan. | Nyalakan sebagai bawaan. |
| WH-072 | Barang dikembalikan ke pemasok, klaim dijawab | Gudang, Pembelian, Finance | Jalan, ada catatan, sedang | Klaim yang belum dijawab tidak punya penagih. | Tugas "tagih jawaban klaim" dengan tenggat. |
| WH-076 | Tindak lanjut prospek, rencana kunjungan | Sales | Jalan, ada catatan, sedang | Prospek yang tidak ditindaklanjuti tidak mengingatkan. | Nyalakan "prospek baru: hubungi dalam 2 hari". |
| WH-077 | Bayar, verifikasi, pertanggungjawaban | Finance | Jalan, ada catatan, sedang | Rangkuman tanpa nama orang; tidak bisa dijadikan tugas otomatis. | Daftarkan tagihan supplier, kontrabon, dan uang muka sebagai pemicu. |
| WH-079 | Faktur keluaran dan masukan | Finance | Jalan, ada catatan, sedang | Faktur masukan yang belum diterima dari pemasok tidak menjadi tugas. | Tugas "minta faktur pajak ke pemasok" saat tagihan tanpa faktur. |
| WH-074 | ACC, proofing, produksi, siap kirim, kabari pelanggan | Sales, Admin Sales, MD | Jalan, ada catatan, ringan | Tahap di antaranya tidak punya penanggung jawab dan tenggat. | Nyalakan aturan "pesanan khusus dalam produksi" dan "siap". |
| WH-075 | Permintaan desain ditugaskan, sample dinilai | Desainer, MD | Jalan, ada catatan, ringan | Antrean dan tugas otomatis untuk permintaan desain yang sama tidak digabung. | Gabungkan antrean desain dengan tugasnya. |
| WH-078 | Uang masuk, opname kas, kas keluar | Finance, kasir | Jalan, ada catatan, ringan | Tidak bisa dijadikan tugas otomatis dengan orang dan tenggat. | Pakai tugas berulang "cocokkan mutasi" sementara ini. |
| WH-080 | Permintaan barang, harga, penagihan antar-PT | Manajer, Finance, Admin Sales | Jalan, ada catatan, ringan | Tidak bisa jadi tugas otomatis. | Daftarkan sebagai pemicu. |
| WH-083 | Konten menunggu ditinjau atau tayang | Pemasaran, Manajer | Jalan, ada catatan, ringan | Tidak menjadi tugas dengan tenggat. | Gabungkan ke Kotak Kerja. |

## Yang sudah jalan

### 1. Daftar tugas

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| WH-002 | Giliran saya: Mencari dan menyaring menurut jenis pekerjaan | Semua peran | komputer, HP | dijalankan |
| WH-003 | Tim saya: Melihat pekerjaan anak buah | Admin, Manajer, Finance | komputer, HP | dijalankan |
| WH-007 | Saya minta: Memantau tugas yang saya berikan | Pemberi tugas | komputer, HP | dijalankan |
| WH-008 | Selesai: Melihat tugas yang sudah selesai atau batal | Semua peran | komputer, HP | dijalankan |
| WH-009 | Kotak Kerja di HP: Membuka Kotak Kerja dari HP | Sales, Manajer, Sopir, QC | HP | dijalankan |

### 2. Tugas otomatis

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| WH-011 | Ambil barang: Pesanan disahkan, gudang langsung mendapat tugas | Petugas gudang | komputer, HP | dijalankan |
| WH-014 | Tagih toko: Tagihan lewat tempo menjadi tugas Sales, hilang saat lunas | Sales | komputer, HP | dijalankan |
| WH-015 | Tagih toko: Tugas terbuka lagi saat pembayarannya dibatalkan | Sales | komputer, HP | dijalankan |
| WH-018 | Labdip ditolak: Labdip atau sample ditolak menjadi tugas ulang | MD | komputer, HP | dijalankan |
| WH-019 | Perkiraan pesanan khusus mundur: Sales diminta mengabari pelanggan | Sales | komputer, HP | dibaca kodenya |
| WH-020 | Aturan sendiri: Menambah pemicu dari status dokumen | Admin | komputer | dijalankan |
| WH-024 | Ditutup manual: Menandai selesai tugas otomatis tanpa mengerjakan dokumennya | Semua | komputer, HP | dijalankan |

### 3. Tugas manual, berulang, penugasan

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| WH-026 | Tugas manual: Membuat tugas dengan prioritas, tenggat, dan daftar cek | Semua peran | komputer, HP | dijalankan |
| WH-027 | Tugas manual: Menautkan dokumen ke tugas | Pemberi tugas | komputer, HP | dijalankan |
| WH-028 | Penugasan: Menerima atau menolak tugas | Penerima | komputer, HP | dijalankan |
| WH-029 | Penugasan: Memindahkan tugas ke orang lain | Pemberi tugas | komputer, HP | dijalankan |
| WH-033 | Tugas berulang: Templat harian, mingguan, bulanan | Admin, Manajer, Finance | komputer, HP | dijalankan |
| WH-034 | Tugas PT lain: Menugaskan orang dari PT lain | Manajer | komputer, HP | dijalankan |

### 4. Kanal dan obrolan

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| WH-036 | Kanal tim: Membuat kanal menurut orang, semua, lokasi, atau peran | Admin, Manajer, Finance | komputer, HP | dijalankan |
| WH-039 | Kanal tim: Mengirim pesan, foto, PDF | Anggota kanal | komputer, HP | dijalankan |
| WH-041 | Sebut nama (@): Menyebut orang di kanal atau dokumen | Semua | komputer, HP | dijalankan |

### 5. Kabar langsung, orang, dan PT

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| WH-047 | Kabar langsung: Daftar berubah tanpa muat ulang | Semua | komputer, HP | dijalankan |
| WH-048 | Orang nonaktif: Akun Sales dinonaktifkan | Admin, Manajer | komputer, HP | dijalankan |

### 6. Papan pantau atasan

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| WH-053 | Pantau pesanan: Melihat pesanan berjalan dan siapa berikutnya | Manajer | komputer, HP | dijalankan |

### 7. Asisten AI

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| WH-056 | Ringkas obrolan: Merangkum percakapan dan mengusulkan tugas | Sales, Manajer, Finance, MD, Admin | komputer, HP | dijalankan |
| WH-057 | Ringkas obrolan: Memakai asisten di ruang gaji | Manajer | komputer, HP | dijalankan |

### 8. Modul: apakah pindah tangan jadi tugas?

| No | Aktivitas | Siapa | Di mana | Cara cek |
|---|---|---|---|---|
| WH-061 | Pesanan penjualan: Pesanan masuk, disetujui, siap diambil | Sales, Admin Sales, Manajer, Gudang | komputer, HP | dijalankan |
| WH-064 | Pembelian: PO disetujui, barang datang | Pembelian, Gudang | komputer, HP | dijalankan |
| WH-071 | Retur penjualan: ACC, periksa, putuskan uang | Sales, Manajer, Finance | komputer, HP | dijalankan |
| WH-073 | Makloon dan pewarnaan: Order dikirim, hasil kembali | MD, Gudang | komputer, HP | dijalankan |
