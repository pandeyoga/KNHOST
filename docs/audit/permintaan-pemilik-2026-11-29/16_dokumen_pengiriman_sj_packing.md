# 16 — Surat jalan, packing list, dan muatan per pengiriman (N16)

Riset saja, tanpa mengubah kode. Diperiksa pada cabang `claude/nifty-carson-jjx3c8` di `e116d76`. Setiap klaim kode
menyebut path:baris.

**Permintaan pemilik (29 Nov), dikutip:**
> "logic pencetakan surat jalan, packing list dan muatan per pengiriman (definisikan, misal SO 1000 roll total, ada packing
> list lalu tidak mungkin itu dikirimkan oleh satu mobil atau satu kali/satu hari pengiriman maka setiap pengiriman ada
> dokumen yang memang apa yang dimuat, tidak mungkin dokumennya hanya SJ total ini malah sulit di crosscheck atau di track,
> jadi dokumen ada beberapa lampir) ← logicnya seperti ini, coba pahami jangan sampai keliru."

Dicatat sebagai N16 di `docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md:450`.

Bahan lain yang dibaca:
- audit dokumen cetak terdahulu `docs/pelatihan/2026-11-18_keuangan/LAPORAN_AUDIT.md`:
  - P-01, roll tercetak dua kali (`:101`);
  - **P-10, "Satu SJ per pesanan, bukan per pengiriman — pengiriman bertahap tercetak gabungan", status C (rancangan)**
    (`:112`);
  - K-48, faktur per pesanan pada kirim bertahap (`:362`);
- keputusan K-75 "semua barang keluar wajib surat jalan yang memuat packing list" (`docs/blueprint/01_KEPUTUSAN.md:143`);
- unit MP-T5. Laporannya mencatat "SJ penjualan sudah memuat daftar roll … (tidak diubah)"
  (`docs/reviews/2026-11-13/hasil/MP-T5.md:62`). SJ makloon sengaja dibuat "per pengiriman langkah (bukan per truk)" (`:94`);
- rancangan kartu pihak, bagian SJ (`docs/superpowers/specs/2026-11-29-kartu-pihak-design.md:48-49,108-116`);
- keputusan gate K-RFID-10 (`docs/rfid/KEPUTUSAN_GATE_RFID.md:126`).

---

## 0. Ringkasan

1. **Data pengiriman sudah per keberangkatan.**
   - Setiap kali gudang menekan "Kirim", sistem mencatat roll yang benar-benar keluar dan memberinya satu nomor SJ baru
     (`backend/services/shipment_service.py:101-122`).
   - Beberapa barang yang dikirim bersama memakai satu nomor (`:173-192`).
2. **Cetakannya tidak per keberangkatan.**
   - "Surat Jalan Pengiriman" dan "Daftar Kemasan" di Pusat Dokumen dicetak per SO, bukan per nomor SJ
     (`backend/services/pdf_resolvers.py:1481-1482`).
   - SJ memuat **semua roll yang pernah diambil** untuk SO itu dan memakai nomor SJ pertama (`:932-949`).
   - Daftar Kemasan bernomor SO dan hanya berisi rekap per barang, tanpa nomor roll (`:895-916`).
   - Inilah keluhan pemilik: satu SJ total.
3. **Truk sudah punya dokumennya sendiri.** Pengiriman Logistik bernomor `LG-` memiliki manifest per truk yang memuat roll
   aktual (`backend/services/trip_service.py:114-141`). Manifest itu hanya dicetak lewat cetak layar peramban
   (`frontend/src/features/logistics/ManifestPanel.jsx:27`), bukan dokumen resmi.
4. **Cek muat RFID handheld belum per truk.** Cek itu membandingkan bacaan dengan **seluruh** roll SO di gudang itu
   (`backend/services/loading_check_service.py:48-55`). Akibatnya, truk yang hanya membawa sebagian pesanan terbaca
   "kurang". Gate otomatis sudah menilai per dokumen SJ (`backend/services/gate_txn_service.py:655-661`).
5. **Bukti terima (POD) per truk utuh, bukan per roll.**
   - Tidak ada jalur menolak sebagian roll di pintu pelanggan (`backend/services/logistics_service.py:619-631`).
   - Barang dari kiriman gagal tidak bisa dikembalikan ke stok. Satu-satunya jalur adalah jadwal ulang (`:36`).
6. **Tagihan sudah per SJ, faktur komersial masih per SO.**
   - Jatuh tempo, kode bayar, dan (opsional) faktur pajak sudah per nomor SJ.
   - Faktur Komersial per SO, dengan tabel tagihan per SJ (`backend/services/pdf_resolvers.py:1176-1224`).

---

## 1. Model hari ini, ujung ke ujung

### 1.1 Rantai dokumen

| Tahap | Koleksi / satuan | Apa yang terjadi | Bukti |
|---|---|---|---|
| Pesanan | `sales_orders`, satu per pesanan | Barang, harga, termin, satu alamat kirim per SO | `backend/services/logistics_service.py:178-182,236-238` (alamat diambil dari SO) |
| Tugas gudang | `wms_tasks`, satu per baris SO × gudang | `quantity`, `picked_qty`, `shipped_qty`, `scan_log[]` | `backend/services/shipment_service.py:56-61` |
| Ambil (pick) | `scan_log` jenis `pick`, satu baris per roll | Roll yang dipindai menjadi "siap kirim" | `backend/services/shipment_service.py:31-39` |
| Cek muat RFID (opsional) | `rfid_verify_sessions` kind `loading_check`, per SO × gudang | Bacaan handheld dibandingkan dengan semua roll SO di gudang itu | `backend/services/loading_check_service.py:23-29,48-55`; bawaan `optional` `:193-195` |
| Kirim (dispatch) | `shipments`, satu per **barang** per keberangkatan | Roll pindah ke `in_transit_sales`; nomor `SJ-`; `rolls[]` persis | `backend/services/shipment_service.py:88-122`; `backend/services/roll_service.py:1646-1698` |
| Jurnal & tagihan | Jurnal `shipment_revenue` per dokumen; baris tagihan per **nomor** SJ | Pendapatan = porsi qty baris; jatuh tempo = tanggal SJ + termin | `backend/services/shipment_service.py:153-169`; `backend/services/gl_service.py:1817-1827`; `backend/services/billing_schedule_service.py:9-16` |
| Logistik | `logistics_deliveries` `LG-`, satu per truk/ekspedisi/ambil sendiri | Mengangkut ≥ 1 dokumen SJ, boleh beberapa SO satu PT | `backend/services/logistics_service.py:1-8,162-226` |
| Muat → berangkat | Status LG `prepared → loaded → in_transit` | Foto muat wajib; plat & sopir atau resi wajib | `backend/services/logistics_service.py:605-618` |
| Gate OUT (gudang bergate) | Sesi dokumen per **dokumen** `shipments` | Roll dokumen = harapan; bukti lintasan `gate_exits[]` | `backend/services/gate_txn_service.py:17-18,195-211,655-661` |
| POD | Status LG `delivered` | Foto POD + nama penerima; berlaku untuk semua SJ di LG | `backend/services/logistics_service.py:619-631,656-657` |
| Roll diterima | Per SJ yang sudah ber-POD | `in_transit_sales → delivered` walau SO belum selesai | `backend/services/so_delivery_service.py:61-70`; `backend/services/roll_service.py:1714-1730` |
| SO selesai | Semua SJ aktif ber-POD | SO `shipped → done` otomatis | `backend/services/so_delivery_service.py:22-58` |
| Faktur pajak | Pengaturan PT `tax.pemicu_faktur` | `pesanan` (bawaan) atau `surat_jalan` (draf per nomor SJ) | `backend/services/tax_invoice_service.py:701-714` |
| Kode bayar | Satu kode per baris tagihan | Baris SJ mendapat `pay_code` sendiri | `backend/services/payment_code_service.py:9-14,247-251` |
| Fakta komisi | `fact_shipment_sales` per SJ × baris × sales | "Omzet terkirim" per SJ | `backend/services/incentive_facts.py:6-10` |

### 1.2 Arti satu dokumen `shipments`

- **Isi satu dokumen.** Satu dokumen mencatat **satu barang dari satu tugas** dalam satu keberangkatan
  (`backend/services/shipment_service.py:101-118`). Isiannya:
  - `shipment_no` (nomor SJ);
  - `batch_id`;
  - `order_id`;
  - `task_id`;
  - gudang dan produk;
  - `qty` dan `qty_rolls`;
  - `rolls[]` berisi `roll_id`, `lot`, `length`, `unit`, dan biaya roll (`backend/services/roll_service.py:1696-1698`).
- **Satu nomor untuk banyak barang.** "Kirim semua tugas … di gudang ini — 1 Surat Jalan" memberi semua barang satu
  `shipment_no` dan satu `batch_id` (`backend/services/shipment_service.py:173-192`;
  `frontend/src/features/wms/OutboundScanInterface.jsx:598`).
- **Nomor terpisah per barang.** "Kirim"/"Kirim Sebagian" per baris membuat nomor SJ sendiri untuk setiap barang
  (`frontend/src/features/wms/OutboundScanInterface.jsx:223-224`).
- **Roll yang ikut dipilih menurut urutan pindai.** Roll yang ikut adalah roll yang **dipindai saat ambil**, menurut
  urutan pindainya. Panjang roll utuh dicocokkan dengan qty kirim (`backend/services/roll_service.py:1646-1667`).
  Pengguna menentukan **jumlah**, bukan roll mana yang ikut.
- **Tidak ada jalur membatalkan atau merevisi SJ.**
  - Status `cancelled`/`void` hanya ada sebagai penyaring (`backend/services/so_delivery_service.py:19`).
  - Pencarian `shipments.update…cancel|void` tidak menemukan penulisnya.
- **Belum ada konsep "rencana muatan".** Perencana trip hanya membuat daftar ambil multi-SO dan cek kesiapan; tidak ada yang
  disimpan (`backend/services/trip_service.py:49-112`). Catatannya sendiri berbunyi "SJ terbit per SO per keberangkatan
  saat dispatch" (`:92`).

### 1.3 Contoh: satu SO 1.000 roll dikirim 4 truk dalam 2 hari (perilaku hari ini)

`SO-00500` milik PT KSC berisi kain A 600 roll dan kain B 400 roll, semuanya di gudang Soreang. Setiap trip, gudang
memindai sekitar 250 roll lalu menekan "Kirim semua tugas … 1 Surat Jalan".

| | Trip 1 (Senin pagi) | Trip 2 (Senin sore) | Trip 3 (Selasa) | Trip 4 (Selasa) |
|---|---|---|---|---|
| Nomor SJ (data) | KSC/SJ-00101 | KSC/SJ-00102 | KSC/SJ-00103 | KSC/SJ-00104 |
| Dokumen `shipments` | 2 (A, B) | 2 | 2 | 2 |
| Roll di `rolls[]` | ±250, persis | ±250, persis | ±250, persis | ±250, persis |
| Pengiriman Logistik | LG-0040 (truk D 1234) | LG-0041 | LG-0042 | LG-0043 |
| Manifest LG (cetak layar) | roll trip 1 | roll trip 2 | roll trip 3 | roll trip 4 |
| Baris tagihan + kode bayar | 1 | 1 | 1 | 1 |

Cetakan yang tersedia untuk SO ini:
- **"Surat Jalan Pengiriman" (Pusat Dokumen).**
  - Hanya ada satu dokumen, bernomor KSC/SJ-00101 dan bertanggal trip 1 (`backend/services/pdf_resolvers.py:945-952`).
  - Isinya semua roll yang sudah dipindai ambil untuk SO itu: ±1.000 roll setelah trip 4. Kalau dicetak saat trip 1,
    roll yang sudah diambil tetapi belum naik truk ikut tercetak.
  - Penyebabnya, sumber baris adalah `scan_log` semua tugas SO tanpa saring nomor SJ atau status tugas
    (`backend/services/pdf_resolvers.py:804-829`).
  - Tanda tangan elektronik terikat pada SO + hash isi (`backend/services/pdf_service.py:709-713`). SJ yang ditandatangani
    sesudah trip 1 menjadi "versi baru" begitu trip 2 dipindai.
- **"Daftar Kemasan".**
  - Satu dokumen bernomor **nomor SO** (`backend/services/pdf_resolvers.py:909`).
  - Isinya rekap per barang (jumlah roll + total) tanpa nomor roll, lot, atau grade (`:897-904,918-919`).
  - "No. Surat Jalan" diambil dari dokumen `shipments` mana saja tanpa urutan (`:907,915`).
- **Tombol truk per baris di rincian pesanan** (HTML lama `/shipments/{id}/surat-jalan`,
  `frontend/src/features/orders/OrderDetailPanel.jsx:157-158,479-500`).
  - Satu lembar per **dokumen**, sehingga ada 8 lembar: SJ-00101 A, SJ-00101 B, dan seterusnya.
  - Rollnya benar, tetapi satu barang per lembar.
  - Kop tertanam "Kain Nusantara" dan tanggalnya tanggal cetak (`backend/routers/outbound_picking_extra.py:29-93`).
- **"Lihat Surat Jalan" di layar Ambil & Kirim** (HTML lama `/outbound/so/{id}/surat-jalan`,
  `frontend/src/features/wms/OutboundScanInterface.jsx:313-317`).
  - Nomor yang tercetak adalah nomor SO.
  - Jumlahnya diambil dari qty tugas (pesanan), bukan qty terkirim (`backend/routers/outbound_picking_extra.py:149,255`).
  - Ada label "bagian n dari N" per gudang (`:193`) dan **"Total keseluruhan order: Rp…"** (`:194,296`).
- **Tombol lama "Surat Jalan"** (`frontend/src/features/orders/OrderDetailPanel.jsx:761`) memakai barang SO beserta harga dan
  subtotal (`backend/services/inventory_service.py:306-312`).

Jadi **data** sudah memisahkan empat trip, tetapi **dokumen resmi** menggabungkannya. Lembar per trip yang benar hanya ada
di jalur HTML lama, dan itu pun dipecah per barang.

### 1.4 Kirim sebagian, backorder, tutup sisa

- **Kirim sebagian:** qty kirim ≤ yang sudah diambil, roll utuh saja (`backend/services/shipment_service.py:56-71`;
  `frontend/src/features/wms/OutboundScanInterface.jsx:574`). Dokumen diberi `is_partial` (`shipment_service.py:115`).
- **Backorder:** sisa yang belum teralokasi ikut dihitung. Contohnya, SO 1.000 dengan 800 terkirim tetap berstatus "Dikirim
  sebagian" (`backend/services/fulfillment_status.py:47-50`).
- **Tutup sisa (BTP-4):**
  - tugas terbuka ditutup;
  - roll sisa dilepas;
  - baris SO turun ke jumlah terkirim;
  - nilai baru = yang sudah dibukukan per SJ (`backend/services/so_close_remaining_service.py:1-20`).
  - Cetakan SJ per SO tetap memuat roll yang pernah diambil lalu dilepas, karena tugas `cancelled` tidak disaring
    (`backend/services/pdf_resolvers.py:810-813`).

---

## 2. Dokumen cetak yang ada

| Dokumen | Satuan sumber | Nomor tercetak | Baris | Roll ID / lot / grade / berat | Nominal | Bukti |
|---|---|---|---|---|---|---|
| Surat Pengambilan Barang | SO | Nomor SO | Per roll dipindai | Roll, lot, bin; tanpa grade | — | `backend/services/pdf_resolvers.py:865-892` |
| Daftar Kemasan (packing list) | SO | Nomor SO | **Per barang** (jumlah roll) | Tidak ada | — | `backend/services/pdf_resolvers.py:895-929` |
| Surat Jalan Pengiriman | SO | SJ pertama (atau `SJ-<nomor SO>`) | Per roll dipindai, semua trip | Roll; tanpa lot/grade/berat | — | `backend/services/pdf_resolvers.py:855-862,932-971` |
| SJ per dokumen (HTML lama) | Dokumen `shipments` (1 barang) | Nomor SJ | Per roll terkirim | Roll, lot, panjang | — | `backend/routers/outbound_picking_extra.py:29-93` |
| SJ per gudang (HTML lama) | SO × gudang | Nomor SO | Per tugas (qty pesanan) | Tidak ada | **Total order Rp** | `backend/routers/outbound_picking_extra.py:96-318` |
| Tombol lama "Surat Jalan" | SO | — | Barang SO | Tidak ada | **Harga, subtotal** | `backend/services/inventory_service.py:272-312` |
| Manifest armada | LG (truk) | Nomor LG | Per SO → per SJ → roll | Roll, lot, panjang | — | `backend/services/trip_service.py:114-141`; cetak layar `ManifestPanel.jsx:27` |
| SJ kirim bahan makloon | Pengiriman langkah SPK | `SJM-` | Per roll | Roll, lot, panjang, grade | — | `docs/reviews/2026-11-13/hasil/MP-T5.md:50-58` |
| Faktur Komersial | SO | `INV-<nomor SO>` | Barang SO (pesanan) + tabel tagihan per SJ | — | Ya | `backend/services/pdf_resolvers.py:1176-1224` |
| Faktur Pajak | `tax_invoices` | Nomor faktur | Per SO atau per SJ (pengaturan) | — | Ya | `backend/services/tax_invoice_service.py:701-714` |

**Tidak ada sama sekali:**
- lampiran, misalnya "Lampiran 1/3";
- muatan per truk sebagai PDF resmi;
- berat (kg) terpisah dari qty;
- grade roll di SJ atau packing list;
- jenis pratinjau `shipment` di DocLink (`docs/superpowers/specs/2026-11-29-kartu-pihak-design.md:116`).

Penomoran SJ (`sj`) dan LG (`lg`) sudah bisa diatur lewat tabel Penomoran Dokumen (`backend/doc_number_kinds.py:49,116`;
`backend/core_utils.py:22-38`). Belum ada jenis "nomor turunan/akhiran" untuk SJ.

### 2.1 Satu truk, banyak SO atau pelanggan

- **Boleh, asal satu PT.**
  - Satu LG boleh mengangkut SJ dari beberapa SO, dan setiap SO tetap memakai SJ-nya sendiri
    (`backend/services/logistics_service.py:177`).
  - SJ milik PT lain ditolak (`:170-171`).
  - Pesanan ambil sendiri tidak boleh digabung (`:183-184`).
- **Manifest dikelompokkan per SO,** lalu per SJ (`backend/services/trip_service.py:121-135`). Teks layar sudah menyebut
  "tiap pesanan tetap memakai Surat Jalannya sendiri; manifest memuat semuanya"
  (`frontend/src/features/logistics/DeliveryCreateModal.jsx:120`).
- **Satu nomor SJ bisa terbelah ke dua truk.**
  - Pemilihan dan validasi dilakukan per dokumen (barang), bukan per nomor (`logistics_service.py:163-176`).
  - Layar hanya memilihkan dokumen bernomor sama di awal (`DeliveryCreateModal.jsx:35`). Pengguna bisa menghapus centangnya.
  - Akibatnya, kain A SJ-00101 bisa naik truk 1 dan kain B SJ-00101 naik truk 2, padahal kertas SJ-nya satu.
- **Nomor SJ di LG tertulis berulang,** satu kali per dokumen (`logistics_service.py:225`). Layar sopir menampilkan
  "SJ SJ-00101, SJ-00101" (`frontend/src/features/logistics/DriverTodayPanel.jsx:66`).

---

## 3. Cross-check dan pelacakan

### 3.1 Saat muat

- **Cek muat handheld (FASE R4).**
  - Roll yang diharapkan = semua roll SO di gudang itu yang masih dipegang: `reserved`, `committed`, `picked`, `packed`
    (`backend/services/loading_check_service.py:48-55`; `backend/services/roll_service.py:241`).
  - Truk yang membawa 250 dari 1.000 roll akan menghasilkan "missing 750". Dispatch ditolak kecuali ada override berizin
    (`backend/services/loading_check_service.py:336-362`).
  - Hasil cek disimpan **per SO × gudang**, bukan per trip (`:41-45`).
  - Penjaga RF-06 hanya memeriksa bahwa roll siap kirim sama dengan manifest saat cek (`:363-370`).
- **Gate OUT** (gudang bermode gate):
  - sesi per dokumen `shipments`, dengan roll harapan = `rolls[]` dokumen itu
    (`backend/services/gate_txn_service.py:655-661`);
  - jadi sudah per keberangkatan, tetapi **per barang**, bukan per nomor SJ.
  - Hati-hati istilah: "trip" pada K-RFID-10 berarti **lintasan stacker** melewati gate untuk satu dokumen
    (`docs/rfid/KEPUTUSAN_GATE_RFID.md:126`), bukan truk.
- **Logistik "Dimuat"** mewajibkan foto muat (`backend/services/logistics_service.py:605-607`). Foto tidak dicocokkan dengan
  daftar roll.

### 3.2 Saat terima di pelanggan

- **POD per LG.**
  - Isinya satu foto, satu nama penerima, dan satu catatan untuk semua SJ di truk itu
    (`backend/services/logistics_service.py:619-631`).
  - Semua SJ di LG langsung `delivered` (`:656-657`), lalu roll SJ ber-POD diterima
    (`backend/services/so_delivery_service.py:61-70`).
- **Tidak ada penerimaan per roll.**
  - Tidak ada "diterima 248, ditolak 2 (basah)".
  - Tidak ada tanda tangan atau cap pelanggan per SJ di sistem; hanya foto.
- **Kiriman gagal** hanya bisa dijadwalkan ulang (`failed → prepared`, `backend/services/logistics_service.py:36`).
  - Roll tetap `in_transit_sales`.
  - Pencarian transisi keluar dari `in_transit_sales` hanya menemukan:
    - batal kirim di tengah proses (`backend/services/roll_service.py:1682`);
    - diterima (`:1730,1750`).
  - Belum ada jalur mengembalikan roll ke stok gudang.

### 3.3 Sesudah terima

- Retur jual sudah per roll dan tahu nomor SJ asal setiap roll (`backend/services/return_rolls_service.py:37-50`).
- Faktur rujukan retur dicari dari SJ asal roll (`backend/services/tax_invoice_service.py:725-726`).

### 3.4 Ke penagihan dan uang

- Baris tagihan lahir per **nomor** SJ: nilai = Σ piutang jurnal semua dokumen bernomor itu; jatuh tempo = tanggal SJ +
  termin (`backend/services/billing_schedule_service.py:9-16,421-435`; keputusan K-16 `docs/blueprint/01_KEPUTUSAN.md:49`).
- Kode bayar dibuat per baris tagihan, jadi per SJ (`backend/services/payment_code_service.py:247-275`).
- Faktur pajak per SJ hanya berlaku bila PT memilih pemicu `surat_jalan` (`backend/services/tax_invoice_service.py:701-714`;
  K-32 `docs/blueprint/01_KEPUTUSAN.md:70`).
- Faktur Komersial per SO memuat:
  - barang **pesanan**, bukan barang terkirim;
  - tabel "Jatuh Tempo & Sisa Tagihan" per SJ (`backend/services/pdf_resolvers.py:1176-1201`).
  - Daftar roll per SJ tidak tercetak.
- Nilai pendapatan per SJ = porsi qty × nilai baris. SJ penutup mengambil sisanya
  (`backend/services/gl_service.py:1817-1839`).

### 3.5 Yang belum ada agar setiap trip punya SJ dan packing list sendiri

1. Cetakan resmi (Pusat Dokumen, kop PT, tanda tangan elektronik) **per nomor SJ** yang memuat roll persis di truk.
2. Packing list per SJ dengan nomor roll, lot, panjang/berat, dan grade, plus nomor lampiran.
3. Aturan "satu nomor SJ = satu truk".
4. Manifest truk sebagai dokumen resmi yang bernomor dan bertanda tangan.
5. Cek muat per muatan: harapan = roll yang dipindai untuk trip ini, bukan seluruh SO.
6. POD per SJ atau per roll, termasuk penolakan di pintu.
7. Jalur mengembalikan roll dari kiriman gagal.
8. Revisi atau pembatalan SJ yang tercatat.
9. Rujukan SJ ↔ baris SO ↔ baris tagihan ↔ faktur yang bisa dibuka satu klik.

---

## 4. Logika yang benar — usulan untuk dikonfirmasi pemilik

### 4.1 Istilah

| Istilah | Arti | Sudah ada di sistem? |
|---|---|---|
| **Pesanan (SO)** | Seluruh pesanan pelanggan, misalnya 1.000 roll | Ya |
| **Daftar alokasi** ("packing list induk", opsional) | Semua roll yang dipesankan untuk SO beserta status per roll (di gudang / di truk / diterima) | Datanya ada (alokasi roll); cetakannya belum |
| **Muatan** (= pengiriman, = trip) | Satu kali barang **satu SO, dari satu gudang, naik satu kendaraan**. Satu muatan = **satu SJ** | Datanya hampir ada (nomor SJ + `batch_id`) |
| **Surat Jalan (SJ)** | Dokumen hukum untuk satu muatan: nomor sendiri, pelanggan, alamat, kendaraan/sopir, rujukan SO, "pengiriman ke-n" | Nomor ada; cetakan per nomor belum |
| **Packing list SJ** (lampiran SJ) | Daftar **persis** roll di muatan itu: no roll, lot, warna, grade, panjang/berat; total roll & qty; bisa beberapa lembar ("Lampiran 1/3") | Belum |
| **Manifest kendaraan** | Satu lembar per truk: semua SJ (bisa beberapa SO/pelanggan) + jumlah roll per SJ; ditandatangani gudang & sopir | Datanya ada (LG + manifest); dokumen resmi belum |
| **Bukti terima** | Per SJ: penerima, waktu, foto, roll diterima/ditolak | Per truk, tanpa roll |

### 4.2 Contoh yang sama dengan logika usulan

SO-00500 (1.000 roll) dikirim 4 truk. Truk ke-3 juga membawa SO-00512 milik pelanggan lain.

| Truk (manifest) | SJ | Isi SJ (packing list terlampir) | Status SJ |
|---|---|---|---|
| LG-0040, D 1234, sopir Asep | KSC/SJ-00101 · SO-00500 · kiriman ke-1 | 250 roll (A 150, B 100), Lampiran 1–3 | Diterima |
| LG-0041 | KSC/SJ-00102 · SO-00500 · ke-2 | 250 roll | Diterima, 2 roll ditolak |
| LG-0042 | KSC/SJ-00103 · SO-00500 · ke-3 **dan** KSC/SJ-00104 · SO-00512 | 250 roll + 40 roll | Dalam perjalanan |
| LG-0043 | KSC/SJ-00105 · SO-00500 · ke-4 | 250 roll | Disiapkan |

- **Rekap Pengiriman SO-00500:** 1.000 dipesan · 750 terkirim · 498 diterima · 2 ditolak · 250 belum berangkat.
- **Faktur:** satu faktur per SO dengan daftar SJ dan nilainya (seperti tabel tagihan hari ini), **atau** faktur per SJ.
  Lihat pertanyaan T5.

### 4.3 Pilihan penomoran

| Opsi | Contoh | Kelebihan | Kekurangan |
|---|---|---|---|
| **A. Nomor SJ mandiri** per muatan + baris "Pengiriman ke-2 · SO-00500" (usul) | KSC/SJ-00102 | Sesuai mesin nomor (`backend/doc_number_kinds.py:49`), baris tagihan, faktur pajak, dan retur yang sudah per nomor SJ; tidak ada nomor ganda | Kaitan antar-SJ dibaca dari isinya, bukan dari nomornya |
| **B. Nomor induk + akhiran** | KSC/SJ-00101/1, /2, /3 | Kaitan satu SO langsung terlihat | Mesin nomor belum punya akhiran (nomor turunan lewat jalur lama, `backend/core_utils.py:41-45`); "dari berapa" baru diketahui di akhir; SJ untuk beberapa SO di satu truk menjadi rancu |
| **C. Nomor SO + akhiran** | SO-00500/SJ-2 | Mudah dicari dari SO | Bukan deret SJ resmi; bertabrakan dengan penomoran per PT |

**Lampiran:** nomor halaman packing list di dalam SJ ("Lampiran 2 dari 3 · SJ-00102 · roll 101–200"), bukan nomor
dokumen baru.

### 4.4 Kasus khusus

- **Muat sebagian (truk penuh).**
  - SJ hanya berisi roll yang **dipindai naik**.
  - Roll lain tetap teralokasi untuk SO dan menunggu muatan berikutnya.
  - Cek muat membandingkan dengan isi muatan, bukan dengan seluruh SO.
- **Tukar roll sebelum SJ terbit:** pindai ulang; tidak ada dokumen yang berubah.
- **Tukar roll sesudah SJ terbit, sebelum berangkat:**
  - SJ **direvisi** (versi 2, alasan wajib) atau dibatalkan lalu diterbitkan nomor baru;
  - tanda tangan lama gugur;
  - isi SJ tidak pernah berubah diam-diam.
- **Bongkar muatan** (`loaded → prepared` sudah ada, `backend/services/logistics_service.py:33`): bila roll berubah, berlaku
  aturan revisi di atas.
- **Ditolak di pintu (sebagian):**
  - POD per SJ mencatat roll diterima/ditolak beserta alasan;
  - roll yang ditolak naik kembali ke truk dengan "Bukti Barang Kembali" yang merujuk SJ;
  - tagihan SJ dikoreksi (nota kredit atau tagihan dari jumlah diterima — pertanyaan T6).
- **Gagal kirim total:** dijadwal ulang dengan SJ yang sama, atau barang kembali ke gudang (roll `in_transit` → stok) dan SJ
  dibatalkan.
- **Satu truk, beberapa SO/pelanggan:** setiap SO mendapat SJ sendiri, dan truknya mendapat satu manifest. Aturan ini sudah
  ada (§2.1).
- **Ambil sendiri:** SJ per pengambilan. Alur kode pickup tetap berlaku (`backend/services/logistics_service.py:681-711`).

---

## 5. Gap terhadap logika itu, dan peta dampak

| # | Area | Gap | Bukti | Ukuran |
|---|---|---|---|---|
| G1 | Cetak SJ | Jenis `delivery_note` bersumber `sales_orders`; semua roll pick; nomor SJ pertama | `backend/services/pdf_resolvers.py:932-971,1482`; `backend/routers/pdf.py:120-133` | M |
| G2 | Cetak packing list | Per SO, nomor SO, rekap per barang tanpa roll; nomor SJ tanpa urutan | `backend/services/pdf_resolvers.py:895-929` | S |
| G3 | Tiga jalur SJ lama | HTML per dokumen (kop tertanam), HTML per gudang (nominal, qty pesanan), tombol lama (harga) | `backend/routers/outbound_picking_extra.py:29-318`; `backend/services/inventory_service.py:306-312`; K-24 `docs/pelatihan/2026-11-18_keuangan/LAPORAN_AUDIT.md:330` | S (pensiun) |
| G4 | Tanda tangan elektronik | Terikat SO; SJ trip 1 menjadi "versi baru" saat trip 2 | `backend/services/pdf_service.py:709-713` | ikut G1 |
| G5 | Ambil & Kirim | Tidak ada "muatan" sebelum kirim; kirim per baris memecah satu truk menjadi beberapa nomor SJ; roll ikut menurut urutan pindai | `backend/services/shipment_service.py:173-192`; `backend/services/roll_service.py:1646-1667` | M |
| G6 | Cek muat RFID | Harapan = seluruh roll SO × gudang; hasil per SO × gudang | `backend/services/loading_check_service.py:41-55,307-370` | M (STOP & ASK RFID) |
| G7 | Gate OUT | Sesi per dokumen barang, bukan per nomor SJ | `backend/services/gate_txn_service.py:655-661` | S (STOP & ASK RFID) |
| G8 | Logistik | Satu nomor SJ bisa terbelah ke dua truk; nomor ganda di daftar | `backend/services/logistics_service.py:163-176,225`; `DriverTodayPanel.jsx:66` | S |
| G9 | Manifest | Cetak layar, tanpa nomor dokumen, kop, atau tanda tangan | `frontend/src/features/logistics/ManifestPanel.jsx:27` | S |
| G10 | POD | Per truk; tanpa roll diterima/ditolak | `backend/services/logistics_service.py:619-631` | M–L |
| G11 | Gagal kirim / retur di pintu | Roll tidak bisa kembali ke stok dari `in_transit_sales` | `backend/services/logistics_service.py:36`; `backend/services/roll_service.py:1682,1730,1750` | M |
| G12 | Revisi/batal SJ | Tidak ada penulis status `cancelled`/`void` | `backend/services/so_delivery_service.py:19` (penyaring saja) | M |
| G13 | Meja Gudang / Pelacak SO | Baris per dokumen barang, bukan per nomor SJ | `backend/services/work_desk_service.py:1221-1224`; `backend/services/order_journey_service.py:67-72` | S |
| G14 | Faktur komersial | Barang = pesanan, bukan terkirim; tanpa daftar roll per SJ | `backend/services/pdf_resolvers.py:1177-1184` | S–M |
| G15 | Kartu pelanggan | Rancangan mengelompokkan per (PT, nomor SJ), tetapi SJ belum bisa dibuka (tanpa jenis pratinjau) | `docs/superpowers/specs/2026-11-29-kartu-pihak-design.md:114-116,236` | ikut G1 |
| G16 | Nominal | `GET /shipments` memberi `rolls[].unit_cost/extended_cost` kepada pemegang `wms.view`; dua cetakan lama memuat Rupiah | `backend/routers/outbound_picking_extra.py:16-26`; `backend/services/roll_service.py:1698`; `outbound_picking_extra.py:194,296` | S |
| G17 | Editor naskah (N3) | Jenis dokumen baru (SJ per muatan, manifest) harus masuk registri agar bisa diatur di Desainer PDF; jalur HTML lama tidak bisa diatur | `backend/services/pdf_resolvers.py:1464-1497`; `backend/routers/pdf.py:235-292` | ikut G1/G9 |

**Dampak lintas fitur:**
- **Gudang:** Ambil & Kirim, cek muat, gate.
- **Logistik:** LG, layar sopir, manifest.
- **Meja Gudang dan Pelacak SO:** baris per nomor SJ.
- **Tagihan:** sudah per nomor SJ, tidak berubah. Dampak hanya terjadi bila SJ bisa direvisi atau dibatalkan; jurnal SJ
  balik harus ikut (`backend/services/shipment_service.py:153-169`).
- **Faktur pajak per SJ:** dibuat dari isi SJ, sehingga revisi SJ = revisi draf faktur
  (`backend/services/tax_invoice_service.py:701-714`).
- **Kode bayar F1:** per baris tagihan SJ. Bila tagihan SJ dikoreksi karena roll ditolak, kode dan nominalnya berubah
  (`backend/services/payment_code_service.py:247-275`).
- **Komisi:**
  - Pemilik menetapkan omzet = nilai SO saat dibuat dan revenue = yang dibayar
    (`docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md:34`).
  - Fakta "omzet terkirim" per SJ tetap ada untuk insentif lama (`backend/services/incentive_facts.py:6-10`).
  - Penolakan di pintu harus menurunkan omzet terkirim dan revenue lewat nota kredit, seperti retur.
- **Kartu pelanggan:** daftar SJ di kartu pihak (E2) sebaiknya memakai dokumen SJ per muatan yang sama.
- **Visibilitas nominal (07, M37):** SJ dan packing list **tanpa harga**, sehingga aman dicetak siapa pun. Jalur lama yang
  berharga dipensiunkan.
- **Pelatihan:** materi SJ dan packing list di `docs/pelatihan/2026-11-18_keuangan/src/dokumen_cetak.json:17-28` perlu
  diperbarui.

---

## 6. Usulan paket, ukuran, dan pertanyaan pemilik

### 6.1 Paket

1. **SJ-1 — Cetakan per muatan (M, tidak menunggu RFID).**
   - Jenis dokumen baru di registri bersumber nomor SJ (gabungan dokumen `shipments` bernomor sama):
     - kop PT;
     - pelanggan dan alamat;
     - kendaraan/sopir dari LG;
     - "Pengiriman ke-n · SO";
     - total roll dan qty;
     - tanda tangan elektronik per nomor SJ.
   - Packing list per SJ sebagai lampiran (no roll, lot, warna, grade, panjang; nomor halaman "Lampiran x/y").
   - Cetakan tingkat SO berubah menjadi **"Rekap Pengiriman"**: daftar SJ dan sisa, bukan SJ.
   - Tiga jalur HTML lama dipensiunkan, dengan persetujuan (K-24).
   - Uji: SO dengan 2 muatan menghasilkan 2 cetakan dengan roll yang tidak bertumpang.
2. **SJ-2 — Muatan sebagai satuan (M).**
   - Satu nomor SJ hanya boleh naik satu truk.
   - Nomor SJ unik di LG dan di layar sopir.
   - Manifest truk menjadi dokumen resmi (nomor LG, tanda tangan gudang dan sopir).
   - Meja Gudang dan Pelacak SO menampilkan satu baris per nomor SJ.
   - Kirim dari layar Ambil & Kirim menawarkan "satu muatan" (semua barang yang dipindai untuk truk ini → satu SJ).
3. **SJ-3 — Cek muat per muatan (M, STOP & ASK RFID).** Harapan = roll yang dipindai untuk muatan ini, dan hasil disimpan
   per muatan. Menyentuh `loading_check_service` dan gate, jadi wajib membaca `docs/rfid/KEPUTUSAN_GATE_RFID.md` dulu.
4. **SJ-4 — Terima per SJ/roll, tolak di pintu, gagal kirim (L).**
   - POD per SJ dengan roll diterima/ditolak.
   - "Bukti Barang Kembali" dan roll kembali ke stok.
   - Koreksi tagihan, kode bayar, faktur pajak, dan komisi lewat nota kredit.
   - Revisi/batal SJ beserta jurnal balik.
5. **SJ-5 — Faktur dan kartu (S).**
   - Faktur Komersial memuat daftar SJ (nomor, tanggal, roll, qty).
   - Opsi cetak "Tagihan per SJ".
   - SJ bisa dibuka dari kartu pelanggan dan DocLink.

Urutan usulan: SJ-1 → SJ-2 → SJ-5 → SJ-3 → SJ-4. SJ-1 dan SJ-2 sudah menjawab inti permintaan, yaitu satu truk punya
satu SJ dan satu packing list yang persis.

### 6.2 Pertanyaan pemilik

| No | Pertanyaan | Contoh | Usul |
|---|---|---|---|
| T1 | Satu SJ = satu SO × satu truk? | Truk membawa SO-500 dan SO-512 → 2 SJ + 1 manifest | Ya |
| T2 | Satu SO dari dua gudang di truk yang sama: satu SJ atau dua? | Soreang + Rancamalang dalam satu truk | Dua SJ (gudang asal berbeda) |
| T3 | Penomoran: opsi A (nomor mandiri + "pengiriman ke-n"), B (SJ-00101/1, /2), atau C? | §4.3 | A |
| T4 | Packing list: lampiran SJ (halaman "Lampiran x/y") atau dokumen terpisah bernomor sendiri? Kolom wajib apa (no roll, lot, warna, grade, panjang, berat kg)? | 250 roll ≈ 3 lembar | Lampiran SJ; grade + berat bila ada datanya |
| T5 | Faktur: per SO dengan daftar SJ (hari ini), per SJ, atau rekap periodik per pelanggan? | 4 SJ → 1 faktur atau 4 faktur | Per SO + daftar SJ; per SJ sebagai opsi PT |
| T6 | Roll ditolak di pintu: tagihan SJ dibuat dari jumlah diterima, atau SJ penuh lalu nota kredit? | 250 dikirim, 2 basah | Nota kredit (jejak jelas; jurnal SJ tidak diubah) |
| T7 | Tukar roll sesudah SJ terbit: revisi SJ (versi 2) atau batal + nomor baru? Siapa yang boleh (izin)? | Roll 117 diganti roll 140 | Revisi berversi, izin baru, alasan wajib |
| T8 | Perlu "packing list induk" per SO (alokasi + status per roll)? | 1.000 roll: 498 diterima, 250 di jalan… | Ya, sebagai "Rekap Pengiriman" |
| T9 | Cek muat RFID per truk wajib, atau cukup gate per SJ? | Gudang tanpa gate | Per truk; sesuaikan dengan keputusan gate |
| T10 | Kiriman gagal: SJ tetap dan dijadwal ulang, atau barang kembali ke gudang dan SJ batal? | Hujan, jalan putus | Pengguna memilih saat menandai gagal |
| T11 | Cetakan SJ lama (HTML, berharga) dipensiunkan? | §2 baris 4–6 | Ya |

**Batas riset:**
- Kode tidak dijalankan.
- Contoh §1.3 diturunkan dari kode, bukan dari uji data.
- Bagian RFID (G6, G7, SJ-3) wajib STOP & ASK sesuai AGENTS.md sebelum dibangun.
