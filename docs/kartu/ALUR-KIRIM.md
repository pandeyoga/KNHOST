# Kartu pekerjaan: Barang pesanan dari rak sampai berangkat

> Paket C1 dan C2 (persetujuan alur pemilik 29 Des 2026). Contoh pemilik: Rancamalang (Gudang Woven, Gudang Knitting, Gedung Transit) dan Soreang (satu
> gudang untuk semua jenis). Menggantikan alur kirim di kartu `PP-03.md`; isi truk, cek muat, pindah gudang, dan bahan makloon di kartu itu tetap berlaku.

## 1. Pekerjaannya
id: `barang_bawaan.kirim`, `barang_bawaan.batal` (dua pekerjaan baru), `surat_jalan.terbitkan`, `kiriman.buat`, `ambil_sendiri.selesaikan`, `perjalanan.berangkatkan`,
`barang_keluar.ambil` (pintunya diganti).
Kejadian usahanya: tiap gudang mengambil barang bagiannya, membawanya ke Transit, lalu Transit mengirimnya ke pelanggan sekali jalan.

## 2. Sudah ada?
Perintah yang dijalankan: `python scripts/guardrails/verify_pintu_pekerjaan.py --cari "transit"` dan `--cari "picking list"`
Yang ditemukan dan mengapa bukan pekerjaan yang sama: `pindah_gudang.ajukan` memindah stok atas permintaan orang dan perlu disetujui; barang bawaan sudah milik
satu pesanan, asal dan tujuannya ditentukan `jalur_kirim`, dan berhenti sendiri bila pesanannya batal. Mesinnya sama, jadi tidak ada koleksi baru:
dokumennya `warehouse_transfers` berjenis `bawa_transit`, penerimaannya `transfer_receipt_service`, daftar ambilnya `trip_service.picking_list`.

## 3. Pintu resminya
Fungsi di server:
* `services/jalur_kirim.py`: gudang ini lewat Transit atau mengirim langsung. Otomatis: ada gedung Transit di lokasi yang sama = lewat Transit; bisa diubah di
  data gudang (`jalur_kirim`, `gudang_transit_id`).
* `services/picking_list.py`: satu daftar per gudang per kiriman pesanan. Tidak menyimpan apa pun.
* `services/bawa_transit.py`: `bawa`, `tiba`, `batal`, `kembali`. Tugas gudangnya pindah ke Transit saat barangnya tiba.
* `services/siap_dimuat.py`: yang sudah di tempat muatnya, beserta kelengkapan per gudang asal dan sebabnya bila ditahan.
* `services/perjalanan_service.py`: `simpan` (Buat pengiriman, memberi nomor surat jalan), `berangkat`, `serahkan`, `keluarkan_muatan`.
* `services/terbit_sj.py:berlakukan`: semua surat jalan satu truk berlaku bersama, dari beberapa pesanan dan PT. Hanya dipanggil langkah di atas.
Layar yang mengisi formulirnya:
* Barang Keluar (`features/wms/outbound/BarangKeluar.jsx`, `PickingListRinci.jsx`) dan Keluar di HP (`mobile/gudang/Keluar.jsx`, `Ambil.jsx`): picking list dan Bawa
  ke Transit. Isinya satu, `features/wms/alur/usePickingList.js`.
* Pengiriman, tab Siap dimuat (`features/logistics/SiapDimuat.jsx`): barang tiba dan Buat pengiriman. Satu-satunya tempat pengiriman barang pesanan dibuat; isian yang sama
  dipakai jendela Ubah (`rencana/isianPengiriman.jsx`).
* Rincian pengiriman (`rencana/PerjalananRinci.jsx`) dan Muat di HP (`mobile/gudang/Muat.jsx`): satu tombol yang ditentukan server (`tombol`), lewat `rencana/berangkat.jsx`.

### Jumlah pintunya, sebelum dan sesudah
"Pintu" di sini = alamat server yang bisa melakukannya. Beberapa tombol boleh menuju satu pintu; aturannya tetap satu.

| Pekerjaan | Sebelum | Sesudah |
|---|---|---|
| Menerbitkan surat jalan | **4**: Kirim di komputer dan Berangkatkan di HP (`dispatch-batch`), Kirim satu barang (`tasks/…/dispatch`), Terbitkan di rincian perjalanan (`perjalanan/…/surat-jalan`), Serahkan (`surat-jalan/…/terbit`). Ditambah satu alamat tanpa tombol, "maju satu tahap" | **2**: Berangkat atau Diserahkan ke kurir (`perjalanan/…/berangkat`), dan Serahkan dengan kode (`perjalanan/…/serahkan`). Keduanya memakai satu fungsi, `terbit_sj.berlakukan` |
| Membuat pengiriman | **3**: Buat pengiriman untuk surat jalan yang sudah terbit (`deliveries`), Susun perjalanan (`perjalanan`), dan Serahkan, yang membuatnya sendiri | **1**: Buat pengiriman dari Siap dimuat (`perjalanan`). Meja Admin Gudang membuka isian yang sama |
| Mengambil roll | **1**: `tasks/…/scan-pick`, dipanggil komputer, HP, isian darurat, dan antrean tanpa sinyal | **1**: alamat yang sama. Aturan layarnya juga satu, `features/wms/alur/usePickingList.js` |

"Terbitkan surat jalan" di gudang bergerbang (Soreang) bukan pintu ketiga: itu tekan pertama dari Berangkat, di alamat yang sama.
Dua alamat lama tanpa tombol, `wms/tasks/outbound-from-order/…` (membuat tugas ambil) dan `wms/tasks/…/advance` (maju satu tahap), juga sudah ditutup. Tugas ambil turun
sendiri saat pesanannya dilepas ke gudang; tahap tugas mengikuti pekerjaannya. Fungsi pembuat tugasnya (`fulfillment_status.lahirkan_tugas`) tetap dipakai penyapu syarat
bayar, pesanan khusus, dan pesanan contoh.

## 4. Siapa lagi yang memanggil
* Komputer dan HP gudang: rute yang sama. Alat pindai C5: menerima bawaan lewat daftar terima pindah gudang; cek muat hanya di tempat muatnya.
* Gerbang RFID: membaca dokumen bawaan dan surat jalan seperti pindah gudang dan pengiriman; logikanya tidak diubah.
* Lonceng: Transit diberi tahu saat barang dibawa, gudang asal saat dikembalikan, logistik saat kirimannya lengkap, keuangan saat izinnya diminta.
* Pusat Persetujuan, Tanya KN, impor: tidak ada. Tugas otomatis: penyapu niat meneruskan yang servernya mati.

## 5. Yang ikut berubah
* Dibawa dan tiba: gudang roll, mutasi pindah, saldo dua gudang. Jumlah per PT, nilai, jurnal, dan pesanannya tidak berubah.
* Berangkat atau Serahkan: stok keluar, jurnal penjualan dan harga pokok, tagihan, pengiriman, dan status pesanan, untuk semua kiriman di truk itu atau tidak satu pun.
* Buat pengiriman: hanya nomor surat jalan. Stok, uang, dan pesanan belum berubah.
* Pesanan dibatalkan: yang masih di gudang asal bebas, yang di jalan ditunggu kembali di gudang asal, yang di Transit bebas dan dibuatkan draf perintah simpan,
  yang sudah di pengiriman dikeluarkan dan nomornya batal.
* Cetakan: picking list per gudang, surat bawaan, dan surat jalan bernomor yang bisa dicetak sebelum truknya jalan.

## 6. Cara membatalkannya
Lewat: `barang_bawaan.batal` (Batalkan, lalu Sudah kembali), Keluarkan kiriman dari pengiriman, Batalkan pengiriman, `surat_jalan.batal` sebelum truknya jalan.
Yang dikembalikan: gudang roll, tugas gudang, alokasi, mutasi, saldo. Sesudah berangkat: gagal kirim atau retur, seperti sebelumnya.

## 7. Cara lama yang ditutup di perubahan yang sama
* `POST /outbound/so/{id}/dispatch-batch` (Kirim di komputer, Berangkatkan di HP) dan `POST /outbound/so/{id}/kabari-logistik`.
* `POST /logistics/perjalanan/{id}/surat-jalan` dan `POST /logistics/surat-jalan/{id}/terbit`.
* `POST /logistics/deliveries` (Buat pengiriman untuk surat jalan yang sudah terbit).
* `POST /wms/tasks/outbound-from-order/{id}` (membuat tugas ambil dengan tangan) dan `POST /wms/tasks/{id}/advance` (maju satu tahap).
* `POST /transfers` untuk barang pesanan yang tujuannya Transit gudang asalnya: ditolak dengan petunjuk Bawa ke Transit. Ke gudang lain tetap bisa.
Alamat di atas, selain Pindah Gudang, menjawab 410 beserta jalan barunya (`backend/alamat_ditutup.py`), jadi antrean HP lama tidak hilang. Pemeriksa: `scripts/guardrails/verify_alur_kirim.py`.

## 8. Angka yang terpengaruh
Lencana `outbound` di HP gudang = picking list yang belum selesai; `pengiriman` = bawaan yang ditunggu ditambah kiriman yang siap dimuat. Antrean Meja Gudang
"Surat jalan belum diangkut" menjadi "Barang siap dimuat". Uji: `tests_mem/test_ALUR_hp_meja.py`.

## 9. Jalur tidak lancar
* Dibatalkan, baru sebagian, diubah belakangan: `tests_mem/test_ALUR_bawa_transit.py`, `tests_mem/test_ALUR_berangkat.py`.
* Dua orang bersamaan dan server mati di tiap titik tulis, MongoDB asli: `scripts/uji_mati/kirim_transit.py` (`bawa`, `tiba`, `lepas`, `berangkat`, `soreang`, `serahkan`).
* Syarat bayar dinilai lagi untuk semua barang yang berangkat, juga yang suratnya sudah berlaku (Soreang, tekan kedua) dan yang dikirim ulang sesudah gagal.
* Uang yang sudah diserahkan toko tetapi belum dihitung (belum cocok dengan mutasi bank, giro belum cair, tunai masih di sales) disebut di kalimat tahannya,
  tanpa angka.
* Tidak dipesan lagi selagi dibawa (pesanan batal, sisanya ditutup, satu barang dibatalkan): yang di jalan pulang ke gudang asalnya, gerbang tidak meluluskannya, dan
  gudang asal dikabari. Yang sudah di Transit masuk draf Perintah simpan. Bila di bawaan yang sama masih ada barang yang dipesan, bawaannya jalan terus.
* Data lama: surat jalan yang belum diangkut tampil di Siap dimuat dan ikut pengiriman tanpa dicatat dua kali; perjalanan berisi roll dari versi sebelumnya
  mendapat nomor saat diberangkatkan. Truk versi lama yang dimuat di gudang penyimpanan boleh jalan dari sana (surat jalannya berlaku dulu bila gudangnya
  bergerbang), atau rollnya dibawa: truk, sopir, dan pilihan rollnya ikut pindah ke Transit.
* Roll yang sudah di Transit: pindaiannya tidak bisa dibatalkan, karena di sana tidak ada picking list. Jalannya Ganti roll, atau keluarkan dari pengirimannya.
* Bulan sudah ditutup: ditolak di muka untuk seluruh isi truk.

Uji lama yang disesuaikan (yang dituntut akibatnya, pintunya yang diganti):
* `scripts/uji_mati/kirim.py` dihapus: satu pesanan satu truk, dimatikan di tiap titik tulis, sekarang bagian dari `kirim_transit.py berangkat`.
* `scripts/uji_mati/kirim_armada.py` tinggal `batal` dan `ulang` (surat jalan yang gagal kirim dibatalkan atau dibawa truk lain), lewat pintu baru. `terbit`, `truk`,
  dan `tombol` dihapus: pintunya (terbit terpisah, satu tombol Kirim yang menyusun truk sendiri) sudah tidak ada; keberangkatannya diuji `kirim_transit.py berangkat`.
* `scripts/uji_mati/truk.py` tinggal `pindah` dan `seribu` (1.000 roll, sekarang dari picking list sampai tiga truk berangkat dari Transit). Yang dihapus:
  `bersamaan` (diganti `kirim_transit.py berangkat bersamaan`), `pembatal` (diganti `berangkat mati`, yang bergantian ditekan lagi, dibatalkan orang lain, atau
  diteruskan penyapu), `berubah` (diganti `berangkat beku`, yang menguji roll ditahan dan roll memendek), dan `ikut` (pesanan tidak lagi ikut truk orang lain sendiri; satu truk dibuat sekali di Buat pengiriman).
  Dua orang bersamaan pada barang yang sama (pindaian dibatalkan, sisa ditutup, truk dibatalkan, opname, turun mutu, roll ditahan, dipotong, dan roll yang sama untuk dua
  truk) diuji `backend/tests/test_bp_ALUR_kirim_mongo.py`. Belum ada penggantinya: server mati saat berangkat, lalu orang lain membatalkan
  pindaian, menutup sisa, atau membatalkan truknya.
* `backend/tests/kirim_muatan.py` ditulis ulang ke pintu baru. Berkas uji HTTP di `backend/tests` yang masih menekan alamat lama belum disesuaikan (tidak dijalankan gate):
  `test_f06_pod_closes_so.py`, `test_fb02_logistics.py`,
  `test_iter288_logistics_gps.py`, `test_iter289_driver_today.py`, `test_iter291_audit_probes.py`, `test_iter293_audit_backlog.py`, `test_iter295_role_desks_bridge.py`,
  `test_iter318_dispatch_logistics.py`, `test_l07_trip_manifest.py`, `test_l07_trip_regression.py`. Begitu juga `backend/test_audit_temuan_poc.py`,
  `scripts/audit/b2b_flows.py`, dan `scripts/audit/b3b_api_probe.py`: langkahnya yang berubah, bukan hanya alamatnya.
* `koreksi_pesanan.py`, `baris_kembar.py`, `harga_pokok.py`, `syarat_kirim.py`, dan `versi_warna_utuh.py` menyiapkan barang terkirimnya lewat `alur.terbit`, bukan lagi
  `POST /outbound/tasks/{id}/dispatch` yang sudah ditutup.
* `tutup_sisa.py` dan `ongkir_tagih.py` menekan Berangkat di pengirimannya. Izin muat tanpa cek RFID berlaku untuk satu truk, jadi `alur.terbit` memberikannya sesudah
  pengirimannya dibuat (`alur.izinkan`).

## 10. Yang belum pasti
Diputuskan sendiri dan bisa diubah pemilik:
1. Gudang bergerbang yang mengirim langsung (Soreang): surat jalannya diterbitkan dulu di dalam gudang, supaya gerbangnya hijau, lalu Berangkat. Dua tekan.
   Gudang tanpa gerbang dan Transit: satu tekan.
2. Surat jalan yang sudah dicetak lalu isinya diganti: nomornya tetap, cetakannya menulis "Cetakan ke-2". Kirimannya dikeluarkan: nomornya batal dan tidak
   dipakai lagi.
3. Barang yang diambil pelanggan atau kurirnya dibuatkan pengiriman juga, dengan kode enam huruf. Kodenya yang membuktikan orangnya benar.
4. Bawaan dibatalkan saat barangnya sudah di jalan: tetap tercatat di jalan sampai gudang asal menekan Sudah kembali.
5. Resi dari ekspedisi menyusul sesudah Diserahkan ke kurir, per surat jalan (`C4.md`). Foto muat truk sendiri tetap wajib.
6. Transit tidak menilai aturan simpan (jenis kain, kapasitas) untuk barang yang hanya singgah.
7. Yang menekan Berangkat adalah petugas gudang tempat muatnya atau admin logistik, bukan sopir.
8. Akun gudang yang punya gudang tugas hanya melihat gudangnya, tanpa bergantung pengaturan. Yang belum punya gudang tugas masih melihat semua.
   Ini termasuk membaca pesanan: rincian, cetakan, dan daftarnya tidak menampilkan pesanan yang seluruh barangnya di gudang lain, dan penolakannya menyebut
   gudangnya. Pesanan yang barangnya belum di gudang mana pun tetap terlihat. Mengerjakan truk yang juga memuat pesanan gudang lain tidak dihalangi
   (`lingkup_gudang.pagari_baca_pesanan` hanya dipasang di pintu baca).

Dari sisi layar, juga bisa diubah:
9. Barang tiba dicatat di Pengiriman, tab Siap dimuat (komputer) dan Pengiriman, Barang tiba (HP). Barang Keluar hanya untuk gudang penyimpanan.
10. Pengiriman dibuat di komputer. HP menampilkan yang siap dimuat dan yang masih ditunggu, lalu memuat dan memberangkatkan.
11. Petugas yang semua gudang tugasnya Transit mendapat tab Pengiriman di HP sebagai ganti tab Keluar.
12. Sopir melihat isi truk dan bisa memfoto muatan. Ia menekan Berangkat hanya untuk truk yang cuma menjemput retur.
13. Pengiriman yang dibuat sebelum versi ini tampil di bawah tabel Pengiriman berjalan sampai selesai.
14. Ambil alih ada di menu "…" picking list, hanya bagi pemegang `wms.approve`, dengan alasan.

Belum dibuat: pengingat surat jalan yang sudah dicetak lebih dari sehari tetapi truknya belum berangkat dan C6. Kiriman lewat ekspedisi sesudah diserahkan ke kurir: kartu `C4.md`.
Titik sambung untuk perubahan pesanan (PP-27): `bawa_transit.sesudah_lepas` (dipanggil `roll_service` di ujung tiap pelepasan roll), `perjalanan_service.keluarkan_pesanan`, dan `bawa_transit.keadaan_roll`.
