# Kartu pekerjaan: Temuan contoh pemilik di layar (cari di server, roll PT lain, rincian pesanan, HP gudang)

> Contoh pemilik dijalankan di layar pada 29 Des 2026 (tiga gudang, tiga pesanan). Kartu ini mencatat temuan yang bukan bagian cek muat, tag, dan gerbang.
> Tidak ada pekerjaan, izin, atau pengaturan baru; hanya cara mencari, menampilkan, dan menghitung.

## 1. Aturan yang dipakai
* **Kotak cari di atas daftar yang dimuat sebagian disaring server.** Yang sudah dimuat boleh disaring sambil mengetik, tetapi jawabannya selalu dari semua baris.
  Satu saringan untuk roll dan tag: `routers/rfid.py:_cari_roll` (nomor roll, lot bagi yang boleh melihatnya, barang), ditambah dokumen asal
  (`rfid_print_plan.roll_dokumen`), kode tag, dan rak.
* **Kalimat kosong saat mencari** tidak boleh tentang seluruh daftar. "Belum ada …" dan "Semua … sudah …" diganti "Tidak ada … yang cocok", di satu tempat:
  `components/ResponsiveTable.jsx`.
* **Roll PT lain di pemilih roll tetap ditawarkan** karena aturannya memang usulan: tidak dicadangkan dan tidak dipindahkan sendiri, Admin Sales yang memutuskan
  (`sales_order_helpers.reserve_roll_mode_item`). Letaknya di bawah milik PT pesanannya, dalam kelompok sendiri. Urutannya di
  `roll_service.list_available_rolls(penjual, lokasi)`: PT pesanan, lokasi kerja akunnya, lalu yang tertua.
* **Tugas ambil yang barangnya pindah ke Transit** berstatus `cancelled` di datanya, dengan `dibawa_ke` terisi. Labelnya "Dibawa ke Transit", dari
  `doc_status_registry.label_khusus`. Yang benar-benar dibatalkan tetap "Dibatalkan".
* **Satu surat jalan dihitung satu**, walau disimpan satu baris per barang.
* **Tagihan pesanan tanpa rencana** dibaca dari pembaca jatuh tempo yang sama dengan umur piutang (`billing_schedule_service.lines_for_orders`).

## 2. Keputusan yang bisa diubah pemilik
* Nama PT pemilik roll hanya tampil bagi yang memutuskan pemenuhan (izin `order.override`) atau yang ditugaskan di PT itu, mengikuti INV-STOK-PT-01. Sales lain
  membaca "Milik PT lain di grup" dan jumlahnya.
* Lencana Keluar di HP tidak menghitung yang sedang dibawa ke Transit; yang menunggu keputusan tetap dihitung.
* "Alatnya belum dipasang" = belum ada alat yang pernah melapor sendiri. Detak dari mode simulasi tidak dihitung. Keputusan gerbang tidak membacanya.

## 3. Yang masih menyaring di layar
Potong (sampai 500 tugas terbuka), tugas terhenti (500), opname (100 terbaru), jenis transfer, gudang di Barang Masuk, dan perangkat RFID. Batasnya disebut di layar.

## 4. Uji
`tests_mem/test_COBA2_cari_daftar.py`, `tests_mem/test_COBA2_rincian_pesanan.py`, `tests_mem/test_ALUR_hp_meja.py`; layar: `coba2Layar`, `cariServer`,
`rollPickerPt`.
