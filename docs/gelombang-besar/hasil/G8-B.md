# G8-B — Kotak Kerja: tugas, obrolan, dan kanal dalam satu tempat
Status: menunggu tinjauan.
## Yang berubah untuk pengguna
- **Satu daftar pekerjaan.** Menu "Meja Saya" dan "Tugas Saya" dilebur menjadi **Kotak Kerja**: Giliran saya, Tim saya, Saya minta, Selesai.
  Pekerjaan yang sama hanya muncul sekali. Meja khusus (Keuangan, Admin Sales, MD, Gudang, Sample) tetap ada dan tampil di Kotak Kerja
  sebagai satu baris per antrean dengan tombol "Buka meja". Menandai notifikasi terbaca tidak menghilangkan pekerjaan.
- **Tugas dari dokumen muncul sendiri** dan selesai sendiri saat pekerjaan di dokumennya selesai; dokumennya batal, tugasnya ikut batal.
  Bawaannya lima: ambil barang, ulang labdip yang ditolak, kabari pelanggan bila pesanan mundur, periksa barang retur, tagih tagihan yang lewat.
- **Tugas manual** kini punya daftar periksa, lampiran, tautan dokumen, dan jawaban terima atau tolak dengan alasan. Tugas yang ditolak kembali
  ke Giliran saya pemberinya. Tugas bisa diteruskan ke orang lain. Tugas berulang tetap ada (tab Berulang).
- **Obrolan** di setiap tugas dan di Jejak Dokumen: sebut @orang, kirim gambar atau PDF sampai 10 MB. **Kanal tim** untuk obrolan per
  lokasi, peran, atau orang terpilih.
- **Asisten** merangkum obrolan dan mengusulkan tugas. Usulan hanya mengisi formulir; tugas baru ada setelah orangnya menekan Simpan.
  Tombolnya tidak tampil bila Tanya KN dimatikan, kuncinya tidak ada, atau perannya tidak memegang izin Tanya KN.
- Pengaturan → Dokumen & Notifikasi → Aturan Pengingat & Dokumen → **Tugas otomatis dari dokumen**: satu baris per pemicu (isi tugas, penerima,
  tenggat, kapan selesai, aktif), berlaku grup atau per PT. Semua status dokumen yang masih berjalan bisa dipilih sebagai pemicu baru.
- **Petugas gudang** mendapat tugas gudangnya untuk PT mana pun (sama dengan layar gudang lain), dan bisa mengambil serta mengobrolkannya.
  Tugas gudang lain dan urusan kantor PT lain tidak ikut tampil. Harga beli tetap tertutup baginya.
- **Barang retur** alur ringkas: tugas "Periksa barang retur" muncul begitu barangnya tiba di area QC, juga bila uangnya sudah selesai lebih dulu.
## Isi teknis
- `services/tugas_otomatis.py` menyamakan tugas dengan keadaan dokumennya, dipicu kejadian dokumen (`doc_events.PENDENGAR`, di latar) dan
  sapuan 5 menit. Nomor tugas tetap per aturan, dokumen, gudang, dan putaran, jadi kejadian berulang tidak menggandakan.
- `routers/kerja.py` + `services/{kotak_kerja,obrolan,kanal,dokumen_kerja,asisten_kerja}*`: pagar obrolan, berkas, dan orang yang disebut =
  pagar dokumen, tugas, atau kanalnya. Tidak ada izin baru; semuanya memakai izin `task` yang ada.
- Tambahan kecil di fondasi: `doc_events.PENDENGAR` (kosong = perilaku lama). `TodoView.jsx` dihapus, isinya pindah ke `features/kerja/`;
  alamat lama `todo-tasks` membuka Kotak Kerja.
## Bukti
- Sebelum penggabungan: uji server terkait (tugas, meja, pengaturan, asisten, kabar) 738 lulus, 2 xfail; 46 + 13 lulus sesudah perbaikan.
- Sesudah menggabung cabang kerja `6905862f`: uji unit ini + G4-E 64 lulus; lingkup gudang, meja, nominal, linimasa, retur
  307 lulus, 4 gagal. Keempatnya gagal juga di cabang kerja tanpa unit ini: dua (`test_G3A_T1`) daftar antrean yang belum memuat "Barang retur
  belum kembali" (disesuaikan di sini), dua milik unit lain (`test_G6C2_nama_field_biaya_dikenal_saringan`, `test_G3C_FX4_U5` di
  `/api/amendments/stats/summary`). Uji baru lintas PT: 7 dari 8 merah sebelum penyesuaian, hijau sesudahnya.
- Layar: jest terarah 594 lulus sesudah penggabungan. Penjaga utama hijau (doc_fence, scope_guard, atomic_claim, pintu_status, ui_baku, config_text, dan lain-lain). Merah bawaan, bukan dari
  unit ini: no_secrets, entity_label, auth_coverage, config_convention, to_list_bound, ui_standard.
- Data demo di Mongo asli: 34 tugas lahir dalam 1,9 detik dan tidak bertambah saat diulang atau dijalankan 5 kali serentak; enam permintaan
  berebut satu tugas tim, satu yang mendapat; aturan dimatikan di satu PT hanya membatalkan tugas PT itu; buka Kotak Kerja 0,2–0,7 detik.
- Peramban sebelum penggabungan (1366 dan HP 390; sales, gudang, manajer): semua tab terbuka tanpa geser samping dan tanpa galat.
## Dampak ke fitur lain
- Lingkup gudang (G3-A): Kotak Kerja, obrolan tugas/dokumen, dan rincian tugas didaftarkan sebagai pintu gudang; kabar tugas tim hanya ke
  orang yang tugasnya tampil di Giliran sayanya. Penutup nominal Meja Saya kini juga berlaku di Kotak Kerja.
- Halaman awal "Meja Saya" berganti nama dan isi untuk semua peran; Admin Sales dan Admin Gudang kini juga memilikinya. `task.view` membuka
  obrolan tugas; obrolan dokumen mengikuti `document.view` dan pagar pemilik/PT dokumennya.
- Pemakaian asisten masuk anggaran bulanan dan batas harian Tanya KN.
## Keputusan yang diambil
1. "Tugas tidak pernah selesai otomatis" (G4-E) diganti: tugas dari dokumen selesai bersama dokumennya; tugas manual tetap ditandai orang.
2. Tugas otomatis yang ditutup orang tidak dibuat lagi untuk pekerjaan yang sama; yang ditutup sistem dibuat lagi bila pekerjaannya muncul lagi.
3. Saat pertama kali jalan, dokumen lama ikut dibuatkan tugas, tetapi hanya pekerjaan yang baru muncul (paling lama 1 hari) yang diberitahukan.
4. Tugas menagih jatuh ke penanggung jawab tagih, satu per toko, tanpa nominal. Bila orangnya tidak ada, tugas jatuh ke tim pemegang izin.
5. Notifikasi obrolan tidak menyalin isi pesan. Yang disebut di obrolan tugas ikut memantau tugas itu.
6. Kanal hanya terlihat anggotanya; membuat dan mengubah kanal = izin mengelola tugas berulang (`task.template_manage`).
## Belum
- Asisten baru diuji dengan penyedia tiruan, belum dengan kunci sungguhan.
- Layar sesudah penggabungan dan lebar kolom terakhir belum dibangun ulang (jatah bangun habis). `tests_mem` penuh, jest penuh, dan `gate.sh`
  belum dijalankan (bagian penggabung).
- Di luar unit: tautan `/jejak-dokumen/…` di HP untuk sales mendarat di Beranda; tinggi tab bersama di HP 39 px (di bawah 44);
  `services/config_health.py:30` memakai jalur `/app` tetap sehingga lencana "Referensi kode salah" muncul palsu bila server jalan dari folder lain.
