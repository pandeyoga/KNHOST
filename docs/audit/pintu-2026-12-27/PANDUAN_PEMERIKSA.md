# Panduan pemeriksa: audit pintu ganda

Baca berkas ini sampai habis sebelum mulai. Semua angka cakupan dihitung skrip dari keluaranmu, jadi satu baris yang hilang = belum selesai.

## 1. Yang dicari

**Pekerjaan** = satu kejadian usaha dengan hasil akhir yang jelas: "barang datang dari pemasok", "membatalkan pesanan", "mencatat uang masuk".
**Pintu** = setiap cara menyelesaikan atau mengubah hasil pekerjaan itu: layar komputer, layar HP, alat pindai, jendela di layar lain, kartu Tanya KN,
Kotak Kerja, Pusat Persetujuan, impor berkas, tugas terjadwal, rute server tanpa layar, akibat samping dokumen lain.

| Jenis (`jenis`) | Artinya |
|---|---|
| `hasil_beda` | Lewat pintu A dan B, keadaan akhirnya berbeda: stok, uang, jurnal, status, dokumen turunan, kabar ke orang lain |
| `aturan_beda` | Syarat, batas, persetujuan, kunci periode, atau pengaman klik ganda ada di satu pintu, tidak ada atau berbeda di pintu lain |
| `batal_beda` | Pembatalan atau koreksi lewat satu pintu tidak mengembalikan semua yang ditulis pintu lain |
| `tidak_saling_tahu` | Pekerjaan yang diubah di satu pintu tidak terlihat atau tidak ikut berubah di pintu lain |
| `cara_lama` | Cara lama masih bisa dipakai sesudah ada cara baru, termasuk rute server yang tidak dipakai layar mana pun |
| `angka_beda` | Angka dengan nama yang sama dihitung dengan rumus, saringan, atau batas yang berbeda |
| `aturan_kembar` | Aturan atau rumus yang sama ditulis di dua tempat atau lebih; hari ini masih sama (bahaya laten) |
| `isian_ulang` | Isian yang sama diminta lagi, atau isian satu pekerjaan tersebar di layar yang berjauhan |
| `pintu_buntu` | Pintu yang tidak bisa menyelesaikan pekerjaannya, atau sesudahnya tidak menunjukkan langkah berikut |
| `nama_beda` | Pekerjaan, status, atau angka yang sama memakai nama berbeda sehingga orang tidak tahu itu hal yang sama |

## 2. Membedakan yang wajar dan yang merusak

Jawab berurutan untuk setiap pekerjaan yang pintunya lebih dari satu, tulis hasilnya di `nilai`:

1. Hasil usahanya memang berbeda → itu dua pekerjaan. Pisahkan, jangan dilaporkan.
2. Semua pintu berakhir di **satu fungsi layanan** yang memeriksa seluruh aturan → `wajar`. Banyak tombol ke satu pintu itu baik.
3. Aturannya ditulis lebih dari sekali tetapi isinya masih sama → `laten`.
4. Beda, dan bedanya tertulis sebagai keputusan (komentar kode dengan alasan, `memory/INVARIANTS.md`, `docs/blueprint/01_KEPUTUSAN.md`) → `disengaja`, sebut sumbernya.
5. Hasil akhir atau aturannya berbeda tanpa keputusan tertulis → `merusak`.
6. Kamu tidak bisa memastikan mana yang seharusnya → `tanya_pemilik`, tulis pertanyaannya dengan kata sehari-hari.

Pekerjaan yang memang hanya punya satu pintu bernilai `satu_pintu`.

Duplikasi kode yang tidak menyentuh aturan, angka, atau isian bukan temuan.

## 3. Tabel pembanding

Untuk tiap pekerjaan dengan ≥2 pintu, bandingkan baris ini di setiap pintu. Isi `beda` hanya dengan baris yang benar-benar berbeda, tetapi periksa semuanya:
izin dan lingkup PT/gudang · status awal yang diterima · syarat tiap isian · nilai bawaan · batas dan toleransi · persetujuan · perpindahan status · stok ·
jurnal, piutang, hutang · kunci bulan tertutup · penomoran · catatan siapa/kapan · kabar ke orang lain · klik ganda dan kirim ulang · dua orang bersamaan ·
cara batal · cetakan, unduhan, dan laporan yang ikut berubah.

Aturan sering berada di lapisan dalam. **Telusuri sampai tulisan ke basis data** sebelum menyatakan "tidak ada". Tempat aturan yang sering terlewat:
`backend/dependencies.py`, `entity_scope.py`, `idempotency.py`, `services/owner_scope.py`, `services/lingkup_gudang.py`, `services/pintu_status.py`,
`services/atomic_claim.py`, `services/saga_lock.py`, `services/book_date.py`, dan skema pydantic.

## 4. Aturan kerja

* **Hanya membaca kode aplikasi.** Jangan mengubah berkas di luar folder keluaranmu, jangan commit, jangan push, jangan menyentuh server atau basis data
  selain jalur ujimu (bila diberi).
* **Jangan membaca temuan lama** selama memetakan: `docs/gelombang-besar/`, `docs/audit/` selain folder ini, `docs/reviews/`, `docs/finance/`, dan berkas
  hasil pemeriksa lain. Hasilmu dipakai untuk mengukur berapa yang terlewat, jadi harus murni dari kode.
* Setiap temuan punya bukti `berkas:baris` yang kamu buka sendiri. Tanpa bukti, jangan ditulis.
* **Daftar induk bisa salah.** `dipanggil_dari` kosong belum tentu tanpa pemakai (alamat bisa dirakit saat berjalan), dan yang terisi belum tentu dipakai (fungsinya
  bisa dikirim ke layar tetapi tidak pernah dipanggil). Cari dengan tangan sebelum menulis `tanpa_pemakai`, dan sebut koreksinya di ringkasanmu.
* Baca hemat: buka fungsi yang perlu saja, bukan seluruh berkas; kelompokkan beberapa pembacaan dalam satu panggilan.
* Tidak yakin = tulis `yakin: "rendah"` dan apa yang belum kamu periksa. Jangan menebak dan jangan membulatkan.
* **Tulis hasil sedikit demi sedikit** (tiap satu router selesai), supaya tidak hilang bila terputus. Jalankan pemeriksa format sebelum selesai.
* Celah izin atau kebocoran data (orang tanpa hak bisa melihat atau mengubah) **jangan** ditulis di folder repo. Tulis ke berkas akses yang disebut di
  tugasmu; di keluaran biasa cukup pakai `jenis: "aturan_beda"` tanpa merinci celahnya bila memang juga menyangkut pintu ganda.
* Jangan menulis kata sandi, token, atau nama akun pemilik.
* Bahasa Indonesia yang sederhana. Tulis seperti menjelaskan ke pemilik toko, bukan ke pemrogram; istilah teknis hanya di `bukti`.

## 5. Keluaran gelombang A (memetakan)

Satu baris JSON per catatan, di folder keluaranmu. Contoh isinya:

`<P>.aksi.jsonl`, **satu baris untuk setiap id di `aksi` dan `job` paketmu**
```json
{"id":"A0665","pekerjaan":"perjalanan.berangkatkan","kelas":"pintu","ket":"Truk berangkat; menerbitkan surat jalan bila belum","layar":["logistics","hp:gudang/Muat"]}
```
`kelas`: `pintu` (menyelesaikan atau mengubah hasil pekerjaan) · `langkah` (bagian dari pekerjaan, mis. unggah foto, simpan draf) · `baca` (POST yang hanya
membaca atau menghitung) · `teknis` (perawatan sistem) · `tanpa_pemakai` (tidak ada layar, alat, atau integrasi yang memanggilnya; sebut cara kamu memeriksanya).

`<P>.layar.jsonl`, satu baris untuk setiap id di `layar`
```json
{"id":"logistics","pekerjaan":["perjalanan.susun","kiriman.buat","ongkir.isi"],"ket":"Tujuh tab; tombol Buat pengiriman ada di semua tab"}
```

`<P>.pekerjaan.jsonl`, satu baris per pekerjaan yang pintunya ada di paketmu
```json
{"id":"kiriman.buat","nama":"Mengirim barang ke pelanggan","pintu":[{"nama":"Tombol Buat pengiriman","layar":"logistics","aksi":["A0601"],"inti":"logistics_service.buat"},{"nama":"Susun perjalanan","layar":"logistics","aksi":["A0660"],"inti":"perjalanan_service.susun"}],"nilai":"merusak","beda":[{"baris":"jadwal kendaraan","isi":"Hanya Susun perjalanan yang memesan kendaraan","bukti":["backend/services/logistics_service.py:210","backend/services/perjalanan_service.py:88"]}],"pintu_usulan":"Susun perjalanan","alasan":"Satu-satunya yang mengenal isi tiap mobil","jalur_gagal":{"batal":"…","sebagian":"…","ubah_belakangan":"…","bersamaan":"…","mati_di_tengah":"…","bulan_tutup":"…","data_lama":"…"}}
```
`inti` = fungsi layanan tempat aturannya ditegakkan. `jalur_gagal` wajib untuk pekerjaan dengan ≥2 pintu: satu kalimat apa yang terjadi, atau `"belum tahu"`.

`<P>.angka.jsonl`, satu baris per id di `baca` (angka yang dihitung server) dan per angka yang dihitung ulang di layar
```json
{"id":"B0412","nama":"Piutang jatuh tempo","rumus":"sisa faktur, tanggal jatuh tempo < hari ini WIB, tanpa kontrabon","fungsi":"ar_aging_service.hitung","tampil_di":["ar-aging","finance-desk"],"kembar_dengan":["B0533"],"beda":"B0533 memakai tanggal UTC","bukti":["backend/services/ar_aging_service.py:40"]}
```
Rute yang ternyata hanya daftar atau hitungan halaman: `{"id":"B0413","nama":"-","ket":"daftar biasa"}`.

`<P>.isian.jsonl`, isian yang diminta lebih dari sekali atau tersebar
```json
{"isian":"Nomor surat jalan pemasok","pekerjaan":"barang_datang.terima","diminta_di":["Kedatangan baru","Tagihan pemasok"],"sudah_diketahui_sejak":"Kedatangan baru","masalah":"Diketik ulang di tagihan, tidak dicocokkan","bukti":["…"]}
```

`<P>.temuan.jsonl`, satu baris per temuan
```json
{"kunci":"kiriman.buat|A0601~A0660|hasil_beda","pekerjaan":"kiriman.buat","jenis":"hasil_beda","berat":"berat","judul":"Kiriman dari tombol Buat pengiriman tidak masuk jadwal kendaraan","pintu":["Tombol Buat pengiriman","Susun perjalanan"],"seharusnya":"…","terjadi":"…","akibat":"…","bukti":["berkas:baris"],"uji":"Langkah singkat membuktikannya lewat dua pintu","yakin":"tinggi"}
```
`berat`: `berat` = uang, stok, pajak, atau barang yang dikirim jadi salah, atau pekerjaan buntu, pada pengaturan bawaan atau pengaturan yang wajar dipakai ·
`sedang` = angka atau status membingungkan, kerja berulang, atau akibat berat yang hanya muncul pada pengaturan khusus (sebut pengaturannya) · `ringan`.
`kunci` = `pekerjaan|pintu~pintu|jenis`; bila sudah dipakai, tambah `:katakunci` di belakangnya. Pintu tanpa id (cetakan, akibat otomatis, gerbang) ditulis dengan
nama pendek, mis. `cetak_sj`.

`<P>.lintas.jsonl`, pekerjaan milik modul lain yang menulis data yang sama atau bergantung padanya
```json
{"pekerjaan":"pesanan.ubah","modul_lain":"P02","hubungan":"Ubah pesanan mengganti cara kirim tanpa mengeluarkan barang dari truk","bukti":["…"]}
```

**Pekerjaan yang pintunya terbagi ke beberapa modul:** tulis utuh di paketmu (termasuk pintu di modul lain yang kamu temukan) bila paketmu punya sedikitnya satu
pintunya, dan isi `"modul_lain":["P10"]`. Penggabungan dikerjakan belakangan oleh skrip dan satu penormal; jangan menunggu paket lain.
**Aksi yang menyelesaikan dua pekerjaan** (mis. menutup kedatangan PO dan makloon): tulis yang utama di `pekerjaan`, sisanya di `"juga":["…"]`.
**Dua cara yang dipilih lewat pengaturan** belum berarti `disengaja`; yang disengaja adalah beda hasilnya, dan itu harus tertulis sebagai keputusan.
**Bukti "tidak ada"**: tulis tempat aturannya seharusnya dipanggil, mis. `backend/services/x.py:120 (tidak memanggil pastikan_bulan_buka)`.
**Angka yang dihitung ulang di layar** diberi id `L-<P>-1`, `L-<P>-2`, dan seterusnya. POST yang hanya membaca atau mencatat biaya bacanya berkelas `baca`.

**Nama pekerjaan** = `objek.kerja`, huruf kecil dengan garis bawah, dari `daftar/kosakata.json`. Bila tidak ada yang cocok, buat sendiri dengan pola yang sama dan
tandai di baris pekerjaannya `"istilah_baru":true` (hanya bila kata objek atau kata kerjanya tidak ada di kosakata). Pakai nama kejadian usahanya, bukan nama layar atau rute.

## 6. Selesai bila

1. `python $AUDIT/alat/status.py A <P>` menulis `LENGKAP`.
2. Kamu sudah membaca ulang setiap temuan `berat` dan mencoba membantahnya sekali.
3. Kamu mengembalikan ringkasan **paling banyak 25 baris**: jumlah pekerjaan, jumlah yang pintunya ganda, temuan berat (satu baris masing-masing), hal yang
   tidak bisa dipastikan, dan bagian daftar induk yang menurutmu salah atau kurang.

## 7. Pintu di luar layar komputer

Cari pintu di semua tempat ini, bukan hanya di menu.

| Pintu | Berkas masuk | Yang bisa dilakukan |
| --- | --- | --- |
| HP dan PWA | `frontend/src/features/mobile/MobileAppSwitch.jsx` memilih `MobileWarehouseApp`, `MobileQualityApp`, `MobileDriverApp`, `MobileOpsApp`, `sales/mobile/MobileSalesApp.jsx`, `MobileMdApp.jsx`; `public/sw.js`, `manifest.json` | hampir semua kerja harian; form sebagian sama, sebagian versi sendiri |
| Kiriman HP tanpa sinyal | `utils/offlineQueue.js`, `services/apiClient.js`, `utils/fotoTitipan.js`, `features/mobile/antrean/` | menulis belakangan dengan isi lama |
| Alat pindai C72 | `routers/handheld.py`, `services/handheld_core.py:34` (sembilan jenis tugas), `middleware/c72-app/` | terima putaway, terima transfer, cek muat, potong sample, opname RFID, daftar awal, ubah data roll, barang keluar manual, tulis tag |
| Reader gerbang U300 | `routers/rfid_v2.py`, `rfid_v2_ops.py`, `rfid_v2_review.py`, `middleware/u300-agent/` | mengesahkan barang lewat, menutup transaksi gudang, mengunci gerbang |
| Printer label | `routers/rfid_printers.py`, `routers/label_printer.py`, `middleware/printer-connector/`, dan cetak peramban `utils/rollLabels.js` | label, ganti tag |
| Tanya KN | `routers/ai_analytics.py`, `ai_assist.py`, `ai_finance_packs.py`; kartu di `services/ai_cards.py:678` dan `ai_actions.py` | 12 kartu uang dan penagihan, draf PO, pengingat; menjawab angka |
| Kotak Kerja dan obrolan | `routers/kerja.py`, `todo.py`, `services/kotak_kerja_service.py`, `kunci_kerja.py` | mengambil, meneruskan, menutup pekerjaan |
| Meja per peran | `routers/work_desks.py`, `services/work_desk_service.py`, `role_desk_service.py`, `features/desks/`, `sales_admin/` | memutus langsung dari baris antrean |
| Pusat Persetujuan | `features/approvals/`, `routers/approvals_matrix.py`, `services/approval_backlog_service.py` | memutus lebih dari 40 jenis |
| Lonceng dan push | `routers/notifications.py`, `push.py`, `services/turn_notification_service.py:31` | membuka dokumen; menyetujui tagihan langsung dari kabar (`App.js:168`) |
| Halaman publik | `routers/ekatalog_publik.py`, `routers/esign.py:95` | membaca e-katalog, memeriksa tanda tangan |
| Impor berkas | `routers/admin.py:293`, `:352`, `:376`; `manual_receipt_import.py`, `customer_prices.py:217`, `pricelist.py:75`, `incentive_rates.py:169`, `bank_reconciliation.py:258`, `client_dataset.py`, `master_governance.py`, `hr_attendance.py:578` | menulis master dan transaksi massal |
| Unduhan dan cetakan | `routers/export_center.py`, `pdf.py`, `documents.py`, `services/samar_berkas.py`, `cetak_pdf.py` | angka keluar dari aplikasi |
| Tugas terjadwal | `services/scheduler_service.py:165` (59 tugas) | kedaluwarsa reservasi, denda, penyusutan, draf berulang, kasus, tugas otomatis, terapkan jadwal |
| Pelanjut sesudah server mati | `services/niat.py`, `saga_lock_watch.py`, `routers/saga_locks.py` | meneruskan aksi setengah jalan |
| WhatsApp | `routers/deliveries.py:43`, `services/wa/`, `services/wa_connection.py`, tautan `wa.me` di `utils/docLink.js` dan empat layar | mengirim dokumen dan pengingat |
| Mesin absen | `routers/hr_attendance.py:597` | mencatat hadir |
| Seed, migrasi, skrip | `backend/bootstrap.py` (79 tulisan saat server menyala), `seed_realistic.py`, `backend/scripts/`, `scripts/fix_data_*`, `migrate_*` | menulis langsung ke basis data |

## 8. Ganda yang sudah diputuskan pemilik

Bukan temuan. Laporkan hanya bila isinya ternyata menyimpang dari keputusan ini.

| Yang tampak ganda | Mengapa sah | Sumber |
|---|---|---|
| Kartu Tanya KN untuk kwitansi, bayar, kas, jurnal | Memanggil alamat layar yang sama, dengan sesi dan PT orangnya | `backend/services/ai_cards.py:678`, `backend/services/ai_actions.py:11` |
| Sapuan RFID di samping opname | Tetap laporan, tidak mengubah stok | `docs/gelombang-besar/KEPUTUSAN.md:24` |
| Dua angka penjualan: Pesanan dan Terkirim | Dua nama untuk dua hal | `docs/gelombang-besar/KEPUTUSAN.md:8` |
| Dua angka stok (lokal, grup), tiga untuk sales | Satu service, rincian saat diklik | `docs/audit/2026-11-09-wms-rfid/KEPUTUSAN-KOORDINATOR.md:22`, `docs/gelombang-besar/KEPUTUSAN.md:41` |
| KPI sales memakai nilai termasuk PPN | Aturan sendiri; tetap perlu nama yang jelas di layar | `scripts/guardrails/verify_definisi_penjualan.py:42` |
| Bayar tagihan langsung dan lewat kontrabon | Satu service `ap_payment_service`, wajib kunci di semua pintu | `docs/blueprint/01_KEPUTUSAN.md:121` |
| Kwitansi oleh sales di HP dan oleh Finance | Keputusan pemilik | `docs/blueprint/01_KEPUTUSAN.md:74` |
| Komisi otomatis dan Lembar Insentif | Beralih per PT | `docs/blueprint/01_KEPUTUSAN.md:60` |
| Jasa makloon jadi hutang saat faktur atau saat terima | Sakelar per PT | `docs/blueprint/01_KEPUTUSAN.md:148`, `:150` |
| Faktur pajak per pesanan, surat jalan, atau uang muka | Pengaturan; menunggu konsultan pajak | `docs/blueprint/01_KEPUTUSAN.md:70` |
| SKU dari Pesanan Khusus dan impor boleh belum lengkap | Ditandai "perlu dilengkapi" dan tidak bisa dijual | `docs/blueprint/01_KEPUTUSAN.md:124` |
| R&D Produk Baru dan Uji Ulang | Dua tujuan berbeda, diminta pemilik | `docs/uat/2026-10-21/ANALISIS_TEMUAN_UAT_23OKT.md:503` |
| Resep makloon dan BOM produksi sendiri | Nama diperjelas, langkahnya disatukan di Rute Produk | `docs/uat/2026-10-21/hasil/audit-ui-2/rencana-fase3.md:557`, `docs/blueprint/01_KEPUTUSAN.md:133` |
| Retur alur lama untuk retur lama | Hidup sampai tidak ada retur lama terbuka | `docs/superpowers/plans/2026-12-16-retur-qc-dua-tahap-hasil.md:260` |
| Barang Masuk Manual, Keluar Manual, Pendaftaran awal | Hanya masa penyesuaian; tertutup sesudah saldo awal | `docs/operasional/MODE_ADAPTASI.md:33`, `:39` |
| Ubah data roll dari ERP dan dari C5 | Service yang sama | `docs/operasional/MODE_ADAPTASI.md:51` |
| Satu kendaraan kirim dua PT menghasilkan kedatangan per PT | Keputusan pemilik | `docs/audit/2026-11-09-wms-rfid/KEPUTUSAN-KOORDINATOR.md:73` |
| Setiap pengaturan tampil di layar bidangnya dan di Semua pengaturan | Disengaja; kuncinya satu | `docs/audit/konfigurasi-peran-2026-11-13/lampiran/A_pengaturan_ux.md:79` |
| Alamat layar lama yang membuka layar baru | Tautan, bukan layar | `frontend/src/config/viewAliases.js:1` |
| Rute lama `/override`, `/amendments`, `/design-gallery/{id}/approve` | Diteruskan ke pintu yang sama | `docs/gelombang-besar/hasil/G6-B.md:46`, `backend/routers/design_gallery.py:463` |
| Rute yang selalu menjawab "sudah pindah" (410) | Pintu mati: aturan persetujuan, `PUT /settings`, simulasi bayar, transfer antar-PT lama, tandai cocok manual, ubah kredit pelanggan | `routers/{approval_rules,settings,invoices,transfers,bank,customers}.py` |
| Unduh di daftar dan di Pusat Export | Satu mesin ekspor; kolom bawaan yang berbeda dari layar tetap temuan (GD-141) | `docs/audit/2026-11-09-wms-rfid/KEPUTUSAN-KOORDINATOR.md:55` |
| Lembar inspeksi dan layar gerbang bertabel sendiri | Meniru kertas dan layar jarak jauh | `docs/gelombang-besar/hasil/G7-L9.md:27` |
| Slip gaji dan harga pelanggan berstatus menunggu | Cermin dokumen induknya, tidak dihitung dua kali | `scripts/guardrails/verify_approval_queues.py:355` |
