# Mode Adaptasi Inventory — runbook admin & pemilik

Untuk admin sistem dan pemilik. Masa adaptasi = PT memakai modul persediaan (stok roll, label RFID, C5) **sebelum**
pembelian, penjualan, dan keuangan berjalan di sistem. Selama mode adaptasi menyala untuk sebuah PT: barang masuk tanpa
PO dicatat lewat **Barang Masuk Manual (BMM)**, barang keluar tanpa SO lewat **Barang Keluar Manual (BKL)**, dan
koreksi data roll **tidak membuat jurnal**. Semua angka stok tetap bersumber dari roll.

Rujukan: spesifikasi `docs/superpowers/specs/2026-12-20-mode-adaptasi-inventory-design.md` (keputusan pemilik A-1..A-4,
keputusan pelaksana B-1..B-8 di §6.8), rencana `docs/superpowers/plans/2026-12-20-mode-adaptasi-inventory.md`.

## 1. Urutan pemasangan di produksi

1. **Deploy** versi ini (hanya atas perintah pemilik, gladi dulu di salinan produksi). Indeks baru (`manual_receipts`,
   `manual_issues`, tanggal buku mutasi) dibuat sendiri saat backend menyala.
2. **Pembersihan stok latihan (P6) — sudah dijalankan 21 Des 2026 09.50–10.00 WIB** atas persetujuan pemilik:
   46.502 roll latihan dihapus, 47 roll yang masih dirujuk transaksi latihan **ditahan**, 85 roll dijaga (laporan:
   `.superpowers/sdd/2026-12-20-mode-adaptasi-inventory/p6-laporan/prod-terapkan-2026-12-21/`). Tidak perlu diulang.
3. **Nyalakan `inventory.mode_adaptasi` PER PT, segera sesudah deploy** — Pusat Pengaturan › Stok › Kerja gudang,
   pilih PT, isi alasan. Pengaturan ini **hanya bisa per PT** (nilai "Semua PT" ditolak) supaya tidak ada PT yang ikut
   bermode tanpa jurnal tanpa sengaja.
   - Izin `inventory.manual_in`, `inventory.manual_out`, `inventory.correct_roll` sudah **diberikan saat backend
     menyala** ke peran bawaan admin, manager, finance, warehouse, dan warehouse_admin. Artinya tombol **Ubah data
     roll** langsung tersedia — **di PT yang modenya masih MATI, koreksi qty roll memposting jurnal selisih opname**
     (perilaku normal). Karena itu nyalakan mode untuk PT yang sedang adaptasi segera sesudah deploy, sebelum staf
     mulai mengoreksi roll.
   - Peran kustom tidak otomatis mendapat izin ini: tambahkan lewat Manajemen Peran bila perlu.
4. Cek: Operasi Gudang menampilkan tab **Barang Masuk Manual** dan **Barang Keluar Manual** untuk PT itu (tab hanya
   tampil bila mode PT konteks menyala dan pengguna berizin).
5. **C5 0.5.0-lab** (Info roll, Ubah data, Cetak ulang label) baru boleh dipasang sesudah server versi ini aktif —
   endpoint `/api/handheld/rolls/{id}/info|correct|reprint-label` tidak ada di versi sebelumnya.
6. Mematikan mode: Pusat Pengaturan, nilai PT itu → Tidak. Dokumen BMM/BKL lama tetap bisa dibaca; BMM/BKL baru
   tertutup. Selesaikan dulu BMM/BKL yang masih **Sedang diposting** (§6).
7. **Sesudah saldo awal persediaan PT itu dicatat, mode tidak bisa dinyalakan lagi** (kartu pengaturannya menyebut
   alasannya): penyesuaian tanpa jurnal sesudah saldo awal membuat nilai stok berbeda dari buku besar dan selisihnya
   menetap. Stok dibetulkan lewat Stock Opname biasa. Menyalakan mode juga tidak bisa dijadwalkan.

## 2. BMM untuk barang baru, Pendaftaran awal untuk stok di rak (B-1)

- **BMM hanya untuk barang yang BARU DATANG** tanpa PO (mis. kiriman pemasok selama adaptasi). Layar BMM menyatakannya.
- **Stok yang sudah ada di rak** dicatat lewat **Pendaftaran awal** (Stock Opname mode pendaftaran, jalur LILYSA) —
  bukan BMM. Mencatat stok rak lewat BMM = stok dobel.
- Satu isian **Lot** per baris = teks lot persis seperti di kain/Excel (disimpan sebagai `dye_lot`; lot ERP dibuat dari
  teks yang sama). Laporan Mutasi menampilkan dan bisa disaring dengan teks itu ("LOT 9").
- HPP per baris opsional; kosong → HPP master produk; master kosong → roll ditandai HPP kosong (lengkapi lewat Lengkapi
  HPP). Nilai persediaan dibukukan sekali saat true-up (§8).
- Sesudah **Posting**: roll lahir per panjang, tombol **Cetak N label RFID** di rincian BMM. Selama label masih antre di
  printer, roll tampil "Label menunggu cetak (PJ…)".

## 3. Ubah data roll & cetak ulang label

- Dari ERP: Stok › roll › **Jejak Barang** › **Ubah data**. Dari C5 0.5.0-lab: **Info roll** › **Ubah data**.
- Yang bisa diubah: qty, lot (teks lot persis), grade, rak, catatan; **alasan wajib** (≥ 5 huruf). Produk/SKU tidak bisa.
  Roll yang dipegang dokumen (SO, transfer, BKL draf …) atau sedang dipindah ditolak — lepas dulu dokumennya.
- Tanpa kontrol dua orang (B-3); berlaku langsung bagi pemegang `inventory.correct_roll`. Dua staf mengubah roll yang
  sama hampir bersamaan → yang kedua mendapat "Data roll sudah berubah" + data terbaru, lalu mengulang.
- Mode adaptasi PT menyala → tanpa jurnal; mode mati → selisih qty dijurnal seperti opname.
- Ubah lot memindahkan roll ke lot ERP yang sesuai; Laporan Mutasi per lot menghitungnya keluar dari lot lama dan masuk
  ke lot baru (B-8). Qty + lot sekaligus: qty dicatat di lot baru.
- Label lama tidak sesuai lagi → **Cetak ulang label** (roll ber-tag: tag DIGANTI — EPC baru, tag lama pensiun; printer RFID gudang roll harus siap), dari layar hasil Ubah data
  atau langsung dari Jejak Barang / Info roll C5. Cabut label lama, tempel label baru (chip lama sudah mati).

## 4. BKL dan surat jalan

- BKL mengambil roll **Tersedia** saja (pindai/ketik nomor roll atau "Pilih dari stok"); roll ditahan/rusak/karantina
  dilepas dulu. Qty kosong = roll utuh; qty sebagian memotong roll — sisanya tetap di gudang dan **labelnya perlu
  dicetak ulang** (rincian BKL › Label sisa perlu dicetak ulang).
- Tujuan menentukan status akhir roll: ke pihak luar (dijual di luar sistem, sampel, lainnya) → **Terkirim**;
  pemakaian internal / rusak → **Terpakai**. Daftar tujuan = pengaturan `inventory.tujuan_keluar_manual`.
- Kontrol dua orang `kontrol.barang_keluar_manual` (bawaan "1"): bila "2", pemosting harus orang lain dari pembuat /
  pengubah draf.
- Sesudah posting: **Cetak surat jalan** dari rincian BKL (templat surat jalan pengiriman yang sama).
- **BKL dari C5** (pemilik 22 Des 2026; API `/api/handheld/manual-issues*`, `services/handheld_manual_issue.py`):
  staf memisahkan roll yang keluar, memilih PT (hanya PT bermode adaptasi) + gudang + tujuan (daftar yang sama), memindai
  tumpukan dengan jangkauan **Dekat**, meninjau daftar per artikel (roll ditolak tampil merah dengan alasannya dan
  tidak ikut), lalu **Keluarkan**. Dokumen dibuat & diposting lewat BKL ERP yang sama (roll **utuh** saja, tanpa potong;
  tidak ada cetak dari C5) → nomor BKL tampil di C5. Kontrol dua orang "2" → C5 hanya menyimpan **draf**; posting oleh
  orang lain di ERP. Posting yang ditolak (roll keburu dipakai dokumen lain) membatalkan draf C5 itu otomatis. Dokumen
  dari C5 bertanda `channel: "c5"` (+ `device_code`). Izin: `inventory.manual_out` + `wms.scan`.

## 5. Catatan gerbang keluar (RFID gate) — spec §9

Roll yang keluar lewat BKL dengan tujuan ke pihak luar berstatus **Terkirim** tetapi **tag RFID-nya tetap aktif**
(mengikuti aturan pengiriman SO); tag roll yang **Terpakai** dipensiunkan. **Logika gate tidak diubah** dalam paket
ini: gate keluar U300 belum mengenali BKL sebagai dokumen keluar, sehingga roll BKL (tag aktif) yang melewati gate
keluar dinilai sebagai roll keluar tanpa dokumen pengiriman yang dikenali gate (bisa memicu alarm). Keputusan gate untuk
BKL menunggu keputusan pemilik
(`docs/rfid/KEPUTUSAN_GATE_RFID.md`). Sementara itu: bila barang BKL dikeluarkan lewat jalur gate, beri tahu petugas gate
nomor BKL-nya.


## 6. Posting BMM/BKL yang macet

BMM dan BKL memakai mesin posting yang sama. Dokumen yang berhenti di tengah posting tetap berstatus **Sedang
diposting**; rinciannya menampilkan keadaannya:

| Yang tampil | Arti | Yang dilakukan |
|---|---|---|
| "Posting sedang berjalan (aktivitas terakhir …)" | Proses masih jalan, atau terputus tanpa sempat membereskan diri | Tunggu **10 menit** tanpa aktivitas, lalu tekan **Posting** lagi. BMM: roll yang sudah dibuat dipakai lagi, tidak digandakan. |
| "Posting terhenti di tengah … tekan Posting lagi" | Sebagian sudah berlaku; sisanya bisa diselesaikan | Tekan **Posting**. Ditolak → lihat kasus di bawah. |
| "Posting terhenti: roll … tidak lagi dipegang dokumen ini … hubungi admin gudang" (BKL) | Kasus 1 (dokumen terblokir) | Kasus 1. |

Kasus umum BMM & BKL:

- **Mode adaptasi PT dimatikan di tengah posting** (ditolak `MODE_ADAPTASI_MATI`): nyalakan lagi mode untuk PT itu,
  tekan **Posting**, lalu matikan lagi bila memang harus mati (rincian Kasus 2 di bawah). Hanya bisa selama saldo awal
  persediaan PT itu belum dicatat, jadi selesaikan semua dokumen macet sebelum mencatat saldo awal.
- **Periode buku ditutup di tengah posting** (409 periode tertutup): buka sementara periode tanggal dokumen (izin
  `period.unlock`), tekan **Posting**, tutup lagi (Kasus 3 di bawah).
- BMM yang belum membuat roll apa pun dan BKL yang belum mengeluarkan roll apa pun bisa **Batal** biasa.

### BKL macet — rincian

Barang Keluar Manual (BKL, `manual_issues`) yang berhenti di tengah posting tetap berstatus **Sedang diposting**. Bila
sebagian roll sudah tercatat keluar (`delivered` / `consumed`), dokumen **tidak bisa dibatalkan** (status keluar roll
tidak dibalik) dan hanya bisa **diselesaikan dengan Posting**. Layar rincian menampilkan keadaannya di
`petunjuk_posting`; jawaban API posting yang gagal = **409 `POSTING_TERHENTI`** dengan sebab di pesannya.

Periksa dulu keadaannya di rincian dokumen:

| Yang tampil | Arti | Yang dilakukan |
|---|---|---|
| "Posting sedang berjalan (aktivitas terakhir …)" | Prosesnya masih jalan, atau terputus tanpa sempat membereskan diri | Tunggu 10 menit tanpa aktivitas, lalu tekan **Posting** lagi (atau **Batal** bila belum ada roll yang keluar). |
| "Posting terhenti di tengah … tekan Posting lagi" | Sebagian roll sudah keluar; sisanya bisa diselesaikan | Tekan **Posting**. Bila ditolak, lihat tiga kasus di bawah. |
| "Posting terhenti: roll … tidak lagi dipegang dokumen ini … hubungi admin gudang" | Kasus 1 (dokumen terblokir, `posting_blocked`) | Admin: kasus 1. Posting ulang tidak menyelesaikannya. |

### Kasus 1 — roll baris dilepas proses lain sesudah sebagian roll keluar

Tanda: petunjuk menyebut nomor roll yang "tidak lagi dipegang dokumen ini"; dokumen punya `posting_blocked`
`{code: "BARIS_TIDAK_DIPEGANG", rolls: [...]}`. Sistem sengaja **tidak** memosting dokumen sebagian (roll baris itu
tidak tercatat keluar), dan mutasi keluar roll itu dari percobaan yang terputus sudah dihapus — stok roll itu tetap
benar.

1. Catat nomor dokumen dan nomor roll dari petunjuk.
2. Cek fisik roll itu: masih di rak, atau ikut keluar bersama roll lain dokumen ini?
3. Belum ada layar untuk memperbaikinya. **Jangan ubah data langsung di database.** Eskalasi ke admin sistem dengan
   hasil cek fisik:
   - roll **ikut keluar** → perbaikan data yang ditinjau: roll dipasang kembali ke dokumen (dicadangkan dokumen itu),
     lalu dokumen diposting;
   - roll **masih di rak** → keputusan pemilik: dokumen diselesaikan tanpa baris itu atau ditutup dengan catatan. Ini
     butir terbuka (STOP & ASK), belum ada jalur baku.

### Kasus 2 — mode adaptasi PT dimatikan sesudah roll keluar

Tanda: Posting ditolak 403 `MODE_ADAPTASI_MATI` ("Mode adaptasi tidak aktif untuk PT ini").

1. Admin pengaturan menyalakan lagi `inventory.mode_adaptasi` untuk PT dokumen itu (Pusat Pengaturan), dengan alasan
   "selesaikan BKL <nomor>".
2. Pengguna berizin `inventory.manual_out` menekan **Posting** pada dokumen itu.
3. Bila memang harus mati, matikan lagi mode adaptasi sesudah semua BKL yang macet selesai.

Saldo awal persediaan PT itu sudah dicatat → mode tidak bisa dinyalakan lagi dan dokumen macet itu tidak punya jalur
baku di layar: eskalasi ke admin sistem, jangan ubah data langsung di database.

### Kasus 3 — periode buku ditutup sesudah roll keluar

Tanda: Posting ditolak 409 dengan pesan periode tertutup untuk tanggal dokumen. Mutasi keluar BKL bertanggal tanggal
dokumen, jadi periodenya harus terbuka saat posting diselesaikan.

1. Pemegang izin `period.unlock` membuka sementara periode tanggal dokumen untuk PT itu (Buka Kunci Periode).
2. Tekan **Posting** pada dokumen.
3. Tutup lagi periodenya.

### Juga

- Kontrol dua orang `kontrol.barang_keluar_manual` = "2": posting (termasuk penyelesaian) harus oleh orang lain
  dari pembuat/pengubah draf.
- Dokumen yang belum mengeluarkan roll apa pun bisa **Batal** biasa: reservasi dilepas, potongan roll digabung kembali
  ke induknya (potongan yang induknya sudah terpakai menjadi roll tersendiri berstatus Tersedia dan disebut di
  keterangan galat dokumen).

## 7. Laporan Mutasi & Kartu Stok

Operasi Gudang › Stok › tab **Mutasi**: saldo awal, masuk, keluar, saldo akhir per periode (tanggal buku WIB), per
produk/gudang/lot, dengan **pemeriksaan diri** terhadap roll (peringatan "Buku mutasi tidak lengkap" bila tidak cocok).
Saringan lot menerima kode lot ERP maupun teks lot kain ("LOT 9"). Nomor dokumen di baris (BMM, BKL, Koreksi Data Roll)
membuka dokumennya.

## 8. Catatan go-live keuangan (spec §9)

Sebelum keuangan mulai dipakai (true-up nilai persediaan = Σ roll × HPP, sekali, lewat saldo awal):

1. **Jurnal latihan** di ketiga PT harus dibersihkan dulu — pengaturan `inventory.trueup_hanya_saldo_awal` (bawaan Ya)
   menolak true-up bila PT sudah punya jurnal persediaan. Pemilik (21 Des): "jurnal latihan dibersihkan nanti sebelum
   keuangan dipakai".
2. **47 roll latihan yang ditahan** P6 (masih dirujuk transaksi latihan) dibersihkan bersama transaksi latihannya
   (keputusan pemilik 21 Des: ditahan sampai transaksi latihan bersih).
3. Lengkapi HPP roll BMM / pendaftaran yang masih kosong (Lengkapi HPP).
4. Selesaikan semua BMM/BKL yang masih **Sedang diposting**, lalu matikan `inventory.mode_adaptasi` per PT pada saat
   yang sama keuangan PT itu mulai berjalan; sesudahnya koreksi roll kembali berjurnal seperti opname. Mode yang
   dimatikan sesudah saldo awal dicatat tidak bisa dinyalakan lagi.
