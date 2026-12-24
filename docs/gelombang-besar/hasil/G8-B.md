# G8-B — Kotak Kerja: tugas, obrolan, dan kanal dalam satu tempat
Status: perbaikan hasil tinjauan selesai, menunggu tinjauan ulang.
## Yang berubah untuk pengguna
- **Satu daftar pekerjaan.** Menu "Meja Saya" dan "Tugas Saya" dilebur menjadi **Kotak Kerja**: Giliran saya, Tim saya, Saya minta, Selesai.
  Pekerjaan yang sama hanya muncul sekali. Meja khusus (Keuangan, MD, dan lain-lain) tetap ada, tampil sebagai satu baris per antrean.
- **Tugas dari dokumen muncul sendiri** dan selesai sendiri saat pekerjaan di dokumennya selesai; dokumennya batal, tugasnya ikut batal.
  Bawaannya lima: ambil barang, ulang labdip yang ditolak, kabari pelanggan bila pesanan mundur, periksa barang retur, tagih tagihan yang lewat.
- **Tugas manual** kini punya daftar periksa, lampiran, tautan dokumen, dan jawaban terima atau tolak dengan alasan. Tugas yang ditolak kembali
  ke Giliran saya pemberinya. Tugas bisa diteruskan ke orang lain. Tugas berulang tetap ada (tab Berulang).
- **Obrolan** di setiap tugas dan di Jejak Dokumen: sebut @orang, kirim gambar atau PDF sampai 10 MB. **Kanal tim** untuk obrolan per
  lokasi, peran, atau orang terpilih.
- **Asisten** merangkum obrolan dan mengusulkan tugas; tugas baru ada setelah orangnya menekan Simpan. Mengikuti sakelar dan izin Tanya KN.
- Pengaturan → Dokumen & Notifikasi → Aturan Pengingat & Dokumen → **Tugas otomatis dari dokumen**: satu baris per pemicu (isi tugas, penerima,
  tenggat, kapan selesai, aktif), berlaku grup atau per PT. Semua status dokumen yang masih berjalan bisa dipilih sebagai pemicu baru.
- **Petugas gudang** mendapat tugas gudangnya untuk PT mana pun, bukan tugas gudang lain. Harga beli tetap tertutup baginya.
- **Barang retur** alur ringkas: tugas "Periksa barang retur" muncul begitu barangnya tiba di area QC.
## Isi teknis
- `services/tugas_otomatis.py` menyamakan tugas dengan keadaan dokumennya, dipicu kejadian dokumen (`doc_events.PENDENGAR`, di latar) dan
  sapuan 5 menit. Nomor tugas tetap per aturan, dokumen, gudang, dan putaran, jadi kejadian berulang tidak menggandakan.
- `routers/kerja.py` + `services/{kotak_kerja,obrolan,kanal,dokumen_kerja,asisten_kerja}*`. Tidak ada izin baru.
## Perbaikan sesudah tinjauan
- **Satu pekerjaan, satu kunci** (`services/kunci_kerja.py`: jenis dokumen, dokumen, jenis pekerjaan, gudang) dipakai tugas otomatis, antrean
  meja, tugas gudang, dan notifikasi giliran; hanya kunci yang sama yang digabung. Tugas manual tidak lagi menutupi pekerjaan lain pada
  dokumennya. Pekerjaan yang diambil rekan tampil sekali: "Sedang dikerjakan <nama>".
- **Obrolan dokumen mengikuti pintu dokumennya**; jenis yang belum didaftarkan tertutup, dan uji menyapu semua jenis dan peran.
  **Tugas ditutup karena bukti dokumennya**, dibaca ulang sebelum ditutup.
- **Penerima nonaktif:** tugas otomatis kembali ke timnya; tugas manual ditandai di Tim saya dan Saya minta, pemberinya dikabari sekali.
- **Perkiraan yang pulih** membatalkan tugas "mundur" yang belum dikerjakan; yang sudah ditandai dikabari mendapat tugas mengabarkan tanggal
  yang benar. **Tagihan:** kwitansi, koreksi, dan pembatalannya langsung memicu tugasnya; toko yang pernah ditagih tetap mendapat tugas baru.
- Kecil: judul utuh dan tab/tautan 44 px di HP; "Ditutup sistem"; meneruskan hanya ke orang yang boleh mengerjakannya; tugas yang ditolak
  tidak bisa ditandai selesai; kanal terarsip tidak menerima pesan; obrolan dokumen gaji tidak dikirim ke penyedia asisten.
- **Beban:** meja peran yang lama dihitung menyusul sesudah daftarnya tampil; sapuan membaca per kelompok 500, bukan per tugas.
## Bukti
- Uji unit ini 60 lulus; uji tetangga (meja, gudang, tugas, saldo toko, retur, perkiraan) 527 lulus. Di kode sebelum perbaikan 21 dari uji itu
  merah: 16 karena perilakunya, 5 karena bagian yang diuji belum ada. Layar: jest terarah 40 lulus.
- Skenario peninjau diulang di Mongo asli: SO-00107 tampil sekali dengan nama Hendra; penerima dinonaktifkan; kwitansi dibuat lalu dibatalkan
  (tugas tagih tutup dan muncul lagi tanpa menunggu sapuan); 50 jenis dokumen x 14 akun sesuai pintu dokumennya.
- Data besar (mesin berbeban 26 pada 4 inti): Kotak Kerja 0,2–1,9 detik untuk 8 akun (sampai 3,9 detik pada pembukaan pertama sesudah server
  menyala); sapuan tagihan 36 kueri, 7–11 detik (dulu 1.379 kueri, 14–34 detik). Sapuan pertama membuat 1.320 tugas dalam 149 detik, sekali saja.
- Peramban 1366 (gudang) dan HP 390 (sales, manajer): judul utuh, tab dan tautan 44 px, tanpa geser samping, tanpa galat.
- Penjaga hijau: doc_fence, pintu_status, role_gate_api, scope_guard, notification_audience, ui_baku, dan sepuluh lainnya. Merah bawaan, isinya sama
  dengan sebelum perbaikan: no_secrets, entity_label, auth_coverage, to_list_bound, ui_standard.
## Dampak ke fitur lain
- Lingkup gudang (G3-A): Kotak Kerja, obrolan tugas/dokumen, dan rincian tugas didaftarkan sebagai pintu gudang; kabar tugas tim hanya ke
  orang yang tugasnya tampil di Giliran sayanya. Penutup nominal Meja Saya kini juga berlaku di Kotak Kerja.
- Halaman awal "Meja Saya" berganti nama dan isi untuk semua peran; Admin Sales dan Admin Gudang kini juga memilikinya. `task.view` membuka
  obrolan tugas. Pemakaian asisten masuk anggaran bulanan dan batas harian Tanya KN.
- Bersama: judul jendela rincian (`DetailPopup`) terbaca utuh dan tab halaman 44 px di HP untuk semua layar.
## Keputusan yang diambil
1. "Tugas tidak pernah selesai otomatis" (G4-E) diganti: tugas dari dokumen selesai bersama dokumennya; tugas manual tetap ditandai orang.
2. Tugas otomatis yang ditutup orang tidak dibuat lagi untuk pekerjaan yang sama; yang ditutup sistem dibuat lagi bila pekerjaannya muncul lagi.
3. Saat pertama kali jalan, dokumen lama ikut dibuatkan tugas, tetapi hanya pekerjaan yang baru muncul (paling lama 1 hari) yang diberitahukan.
4. Tugas menagih jatuh ke penanggung jawab tagih, satu per toko, tanpa nominal. Bila orangnya tidak ada, tugas jatuh ke tim pemegang izin.
5. Notifikasi obrolan tidak menyalin isi pesan. Yang disebut di obrolan tugas ikut memantau tugas itu.
6. Kanal hanya terlihat anggotanya; membuat dan mengubah kanal = izin mengelola tugas berulang (`task.template_manage`).
## Belum
- Asisten baru diuji dengan penyedia tiruan; perkiraan mundur lalu pulih hanya lewat uji (data demo tidak punya contohnya). `tests_mem` penuh,
  jest penuh, dan `gate.sh` belum dijalankan (bagian penggabung).
- Meja Keuangan masih 8–23 detik di data besar (menyusul sesudah daftarnya tampil); perbaikannya di G5-D. Di luar unit: daftar "Keluar" di
  aplikasi HP gudang belum menyebut siapa yang sedang mengambil sebuah pesanan; tautan `/jejak-dokumen/…` di HP sales mendarat di Beranda.
