# Rancangan: Retur QC dua tahap — pemeriksaan awal sales, putusan, Finance, kiriman, QC Rancamalang, klaim pemasok

Tanggal 16 Des 2026 (disusun 17 Des) · Status: **keputusan bisnis sudah diambil pemilik 16 Des 2026** ("ya setuju semua
dengan saran anda"); isi rancangan teknis = keputusan perancang (§14). Sumber kebenaran keputusan:
`.superpowers/sdd/2026-12-16-retur-greige-bs/konteks-keputusan.md` bagian A dan D. Standar wajib: `docs/blueprint/02_STANDAR.md`.
Area uang: `docs/finance/AUDIT_KEUANGAN_2026-11-13.md` (IV-02, IV-08, FX-12, IA-12, GL-02, P10). Rencana kerja:
`docs/superpowers/plans/2026-12-16-retur-qc-dua-tahap.md`.

## 1. Maksud dan alasan

Klien: "QC jangan formalitas di sistem — penempatannya yang digeser. QC awal (hangtag, foto, label RFID) → boleh retur atau
tidak → Finance memproses sisi pelanggan → kirim ke Bandung → QC cacat → Finance ke pemasok."

Hari ini kode memaksa urutan sebaliknya: retur disetujui → barang dipindai masuk → QC 4-point → baru uang pelanggan
(`return_service.py` docstring `approve_return`, guard `/settle` butuh `inspected`, keputusan lama **LN-081-T02**). Barang
retur masuk karantina bernilai nol sampai penyelesaian (**D5**, 10 Nov). Akibatnya pelanggan menunggu QC Bandung untuk
uangnya, dan hasil QC (urusan pemasok/nasib barang) tercampur dengan angka pelanggan.

Rancangan ini memisah dua urusan:

| Urusan | Ditentukan oleh | Kapan final |
|---|---|---|
| Uang pelanggan (nota kredit, potong piutang, refund, saldo) | pemeriksaan awal sales + putusan pemegang izin | saat Finance memproses, **tidak berubah oleh QC Bandung** |
| Nasib barang (stok A/B/BS, dipotong, dibuang) + klaim pemasok/makloon | QC Rancamalang | per roll, sesudah barang tiba |

## 2. Keputusan pemilik yang dijalankan (ringkas)

| Kode | Keputusan (konteks A) |
|---|---|
| RQ-1 | Pemeriksaan awal oleh **sales** di toko atau gudang terdekat: pindai **QR nomor roll** di label 70×22 mm pakai kamera HP (bisa diketik bila QR rusak); ERP mencocokkan roll pernah dikirim ke pelanggan ini; **foto wajib**; cek hangtag. Hangtag hilang ATAU label hilang/rusak → boleh lanjut hanya dengan persetujuan (pemutus melihat tandanya). |
| RQ-2 | Yang memutus boleh retur **bukan sales**: bawaan Manajer + Finance (+ Admin); Admin Sales tetap terima/tolak **per roll**. Semua lewat izin. |
| RQ-3 | Finance memproses sisi pelanggan **langsung sesudah disetujui**, tanpa menunggu QC Bandung. Roll utuh = panjang di Surat Jalan; roll dipotong = perkiraan sisa panjang dari sales yang disetujui pemutus. Hasil QC Bandung tidak mengubah angka pelanggan; kesalahan pelanggan yang ditemukan Bandung dicatat di data pelanggan saja. Retur ditolak → barang dikembalikan ke pelanggan, penolakan dicatat. |
| RQ-4 | Semua retur dikirim ke Rancamalang (Bandung), langsung dari toko atau lewat gudang terdekat. |
| RQ-5 | QC cacat di Rancamalang menentukan nasib barang (stok A/B/BS, dipotong, dibuang) dan draf klaim pemasok/makloon yang dicek Finance. Hasil QC diinput petugas lewat form yang ada (impor mesin = nanti). |
| RQ-6 | Membalik LN-081-T02 dan D5: barang retur **bernilai sejak nota kredit terbit**; nilainya baru diturunkan bila QC memberi grade B/BS. |
| RQ-3a | Pindai "diambil dari pelanggan"; sejak itu **pemegang barang** tercatat (sales / ekspedisi / armada KN) sampai pindai tiba di Rancamalang (dan di gudang terdekat bila lewat). |
| RQ-3b | **Tanda terima retur** untuk pelanggan saat barang diambil, dari HP sales (cetak atau WA). |
| RQ-3c | Penanggung ongkir menurut alasan retur: cacat / salah kirim dari kita → KN; alasan pelanggan (mis. salah pesan) → pelanggan. |
| RQ-3d | Ongkir tanggungan pelanggan **dipotong dari pengembalian**; ditagih terpisah hanya bila pengembalian tidak cukup. |
| RQ-3e | Ongkir ikut draf klaim pemasok bila QC menyatakan cacat dari pemasok/makloon. |
| RQ-3f | Satu dokumen kiriman memuat banyak retur (**manifes**); biaya dibagi menurut **jumlah roll**. |
| RQ-3g | Ongkos jalan sales (bensin/tol) = biaya operasional biasa, tidak dicatat per retur. |

## 3. Sasaran, bukan sasaran, anti-sasaran

**Sasaran**
- Retur baru berjalan: pemeriksaan awal (HP) → putusan (izin) → uang pelanggan (Finance) → pemegang barang & kiriman →
  QC Rancamalang → nasib barang → draf klaim.
- Nilai persediaan barang retur benar sepanjang waktu: buku besar persediaan = nilai roll (INV-GL-DRIFT tetap hijau),
  termasuk saat barang masih di perjalanan.
- Satu dokumen kiriman untuk banyak retur, biaya terbagi per roll, penanggung menurut alasan.
- Retur yang **sedang berjalan** saat rilis selesai di alur lama tanpa perubahan perilaku.

**Bukan sasaran (dicatat, dikerjakan terpisah bila diminta)**
- Impor file mesin QC per yard (format belum diketahui).
- Posting otomatis klaim makloon (hari ini tidak ada jalur klaim retur ke makloon; draf + tandai diteruskan manual).
- Nota debit/retur beli tanpa barang untuk roll yang dibuang (diteruskan manual dari draf).
- Tagihan ongkir otomatis ke piutang pelanggan (dibuat Finance lewat nota debit yang sudah ada; ERP hanya mengantre).
- Memisah izin penyelesaian retur **alur lama** (IA-12) — alur lama mati sendiri saat returnya habis.
- Karung BS kiloan, regrading gudang, akun Penjualan BS, BS dari PO/makloon (topik BS); kirim makloon, `makloon_issue_rolls`,
  tugas handheld C5 (topik greige).

**Anti-sasaran (gagal walau "jalan")**
- Hasil QC Bandung mengubah nota kredit, piutang, refund, atau saldo pelanggan.
- Buku besar persediaan ≠ Σ nilai roll pada satu saat pun (barang di perjalanan sesudah nota kredit ikut terhitung di akun
  transit, bukan hilang dari buku).
- Retur lama (tanpa penanda alur) tiba-tiba boleh diselesaikan sebelum QC, atau sebaliknya ditolak di langkah yang dulu sah.
- Sales bisa memutus boleh retur atau memproses uang.
- Ongkir pelanggan dipotong dua kali, atau dipotong sesudah uangnya dibayar.
- Roll yang sama ada di dua kiriman terbuka; roll pelanggan lain lolos pemeriksaan awal (dan nama pelanggan lain bocor).

## 4. Pendekatan

| Pendekatan | Isi | Untung / rugi | Pilihan |
|---|---|---|---|
| **A. Penanda alur di dokumen yang sama** | `sales_returns.flow = "qc2"` untuk retur baru. Status dokumen = sisi pelanggan (memakai kosakata status yang ada: `approved` → `refund_settled`/`credit_settled`/`nego_settled`/`settled`); urusan barang di field terpisah `goods_stage` + lokasi per roll. Mesin penyelesaian per roll, karantina retur, SPK QC, impairment, cutloss dipakai ulang dengan cabang `qc2`. | Pembaca lain (insentif, nota kredit, laporan, stok "akan datang") tetap membaca status yang sama artinya: "uang pelanggan selesai". Retur lama tidak tersentuh. Rugi: dua alur hidup berdampingan sampai retur lama habis. | **Dipilih** |
| B. Status baru berderet (`credited`, `qc_bandung`, `closed`) | Satu garis status panjang | Semua pembaca status selesai (insentif G2B-T4, lencana, laporan) harus diubah; risiko angka komisi | Ditolak |
| C. Ubah alur lama untuk semua retur | Retur berjalan dimigrasi | Retur yang sudah diterima bernilai nol/di tengah QC harus ditebak; melanggar "jangan merusak retur lama" | Ditolak |

## 5. Alur baru

### 5.1 Garis besar

```
HP sales                    Pemutus (izin)        Finance (izin)            Pemegang / gudang          Rancamalang
pemeriksaan awal ──ajukan──▶ boleh retur? ──ya──▶ proses uang pelanggan
(pindai QR, foto,           (lihat tanda           (nota kredit, potong                 ▲
 hangtag, perkiraan         hangtag/label;          piutang, refund, saldo;              │ kapan saja sesudah diajukan
 panjang terpotong)         setujui perkiraan)      potong ongkir pelanggan)              │
        │                        │tidak                                      ambil dari pelanggan (tanda terima)
        │                        ▼                                           → gudang terdekat (opsional)
        │                 ditolak → kembalikan                               → kiriman/manifes ──▶ tiba (pindai)
        │                 barang ke pelanggan                                                     ▼
        │                                                                           QC per yard (SPK) → nasib barang
        │                                                                           → draf klaim pemasok/makloon (Finance)
        └── temuan "kesalahan pelanggan" dari QC → catatan di data pelanggan (tanpa mengubah uang)
```

### 5.2 Status dokumen `sales_returns.status` untuk `flow = "qc2"` (sisi pelanggan)

Tabel transisi alur qc2 = `return_state.TRANSITIONS_QC2` (tabel lama `TRANSITIONS` tidak berubah):

| Dari | Ke | Langkah |
|---|---|---|
| `draft` | `pending_approval`, `cancelled` | sales mengajukan pemeriksaan awal / membuang draf |
| `pending_approval` | `approved`, `rejected`, `draft`, `cancelled` | putusan boleh retur |
| `approved` | `refund_settled`, `credit_settled`, `nego_settled`, `settled`, `rejected`, `cancelled` | Finance memproses semua roll (seragam → status lama per keluarga; campuran → `settled`); pemutus masih bisa menolak/membatalkan sebelum Finance |
| `refund_settled` / `credit_settled` / `nego_settled` / `settled` | `approved` | **pembalikan** penyelesaian (uang dibatalkan, retur tetap disetujui; Finance mengulang) |
| `rejected`, `cancelled` | — | akhir |

Lama → baru:

| Status | Alur lama | Alur qc2 |
|---|---|---|
| `approved` | disetujui, menunggu barang & QC | boleh retur, **menunggu Finance** |
| `inspecting` / `inspected` | QC berjalan / selesai, menunggu uang | **tidak dipakai** (QC tercatat di `goods_stage` + SPK) |
| `*_settled`, `settled` | akhir: uang selesai, barang sudah QC | uang pelanggan selesai; barang bisa masih berjalan (`goods_stage`) |
| `*_settled` → `cancelled` | pembalikan | tidak dipakai (pembalikan → `approved`) |

### 5.3 Tahap barang `goods_stage` (hanya qc2) dan lokasi per roll

Lokasi per roll tetap di `roll_locations[roll_id].stage` (satu penulis: `return_journey_service.scan`), dengan tahap baru:

| `roll_locations.stage` | Arti | Ditulis oleh pindai |
|---|---|---|
| (kosong) | masih di pelanggan | — |
| `with_holder` (**baru**) | dipegang orang: `holder = {type: sales/armada/ekspedisi, name, user_id, manifest_id}` | `picked_up` (AMB) · `handover` (SRH, kiriman berangkat dari toko/pemegang) |
| `received` / `arrived` | di gudang KN (`is_qc_area` = Gedung Retur RCM atau tidak) | `received` (TRM) · `arrived` (TBA) |
| `in_transit` | dalam kiriman antar-gudang | `dispatched` (SJ) |
| `returned_to_customer` (**baru** sebagai hasil pindai) | dikembalikan ke pelanggan | `returned` (KMB) |
| `lost` (**baru**) | hilang di perjalanan (sesudah nota kredit) | `lost` (HLG) |

`goods_stage` dokumen = tahap roll **paling belakang** di antara roll yang ditunggu (roll klaim dikurangi roll yang
diputus Finance "Diskon" — barangnya tidak kembali), urutan: `at_customer` < `with_holder` < `at_warehouse` <
`in_transit` < `at_qc` < `qc_done` < `done`. Roll akhir (`done` = nasib diterapkan, `lost`, `returned_to_customer`,
`not_returning`) diabaikan bila masih ada roll belum akhir; semua akhir → `done` bila ada yang `done`, selain itu jenis
akhirnya. Retur `rejected`/`cancelled` tanpa barang dipegang KN = selesai. Disimpan (untuk saringan meja) dan selalu ditulis
ulang oleh satu fungsi `return_qc2_flow.refresh_goods_stage`; invarian D2 membandingkan simpanan dengan hitungan.

Label layar: `at_customer` "Masih di pelanggan" · `with_holder` "Dibawa {pemegang}" · `at_warehouse` "Di gudang {nama}" ·
`in_transit` "Dalam kiriman ke Rancamalang" · `at_qc` "Tiba di Rancamalang — menunggu QC" · `qc_done` "Sudah QC — menunggu
nasib barang" · `done` "Tuntas" · `returned_to_customer` "Dikembalikan ke pelanggan" · `not_returning` "Barang tidak kembali
(diskon)" · `lost` "Hilang di perjalanan".

### 5.4 Siapa dan izin per langkah

| Langkah | Izin (server) | Bawaan peran |
|---|---|---|
| Pemeriksaan awal: pindai, foto, hangtag, perkiraan, ajukan | `sales_return.create` (buat) + `sales_return.update` (foto, ajukan) | Sales, Admin Sales, Admin, Manajer, Finance |
| Ambil dari pelanggan, tanda terima, kembalikan ke pelanggan | `sales_return.update` **atau** `wms.scan` | Sales, Admin Sales, Gudang, Admin Gudang, Admin, Manajer, Finance |
| Putus boleh retur / tolak / setujui perkiraan panjang | `sales_return.approve` / `sales_return.reject` | Admin, Manajer, Finance (K-FIN-01) |
| Terima/tolak per roll | `sales_return.decide_rolls` | Admin, Manajer, Admin Sales, Finance |
| Proses uang pelanggan | **`sales_return.post` (baru)** | Admin, Manajer, Finance + sekali jalan: setiap peran tersimpan pemegang `sales_return.approve` |
| Kiriman: buat, isi roll, berangkatkan, terima di Rancamalang | `sales_return.update` atau `wms.scan` | seperti baris "ambil" |
| Biaya kiriman & akun bayar | `sales_return.post_logistics` | Admin, Manajer, Finance |
| Isi hasil QC (SPK QC retur) | izin SPK yang sudah ada (`routers/inspections.py`) | QC, Gudang, MD Quality, … |
| Terapkan nasib barang (stok/potong/buang) | `sales_return.treat_cutloss` | Admin, Manajer, MD, MD Quality, Finance |
| Tandai roll hilang | `sales_return.post` | seperti "proses uang" |
| Periksa / teruskan / batalkan draf klaim | `sales_return.post` (+ `purchase_return.create` untuk retur beli) | Admin, Manajer, Finance |
| Lihat temuan retur di kartu pelanggan | `customer.view` + akses toko | yang boleh melihat toko |

### 5.5 Rincian langkah

**(1) Pemeriksaan awal (HP sales).** Sales memilih toko dan tempat (di toko / di gudang terdekat), alasan keluhan
(master `complaint_reasons`), lalu memindai QR tiap roll. Isi QR = nomor roll (`rfid_label_template.layout`); teks tercetak
"Roll <nomor>" bisa diketik. Server mencari roll, lalu Surat Jalan tidak batal berisi roll itu yang pesanannya milik toko
ini. Roll pelanggan lain → ditolak **tanpa menyebut** pelanggan lain. Per roll: hangtag ada/tidak, label baik/rusak
(dipilih manual dari daftar SJ = label hilang), dipotong pelanggan → **perkiraan sisa panjang** (0 < x ≤ panjang SJ), foto
(minimal sesuai pengaturan, bawaan 1). Roll dikelompokkan per pesanan → satu retur per pesanan (aturan lama: retur per
SO), semuanya `flow="qc2"` dan berbagi `precheck.session_id`. Klaim per roll (`roll_qtys`) = panjang SJ (utuh) atau
perkiraan (dipotong), lewat validasi yang sama `return_rolls_service.assert_shipped_items`. Ajukan → server memeriksa
kelengkapan per roll (sudah dipindai/dipilih, foto ≥ minimal, perkiraan bila dipotong). Retur yang dibuat dari form web
juga `qc2` dan kena pemeriksaan kelengkapan yang sama (roll pilihan web = "dipilih manual").

**(2) Putusan.** Pemegang `sales_return.approve` melihat foto, tanda hangtag/label, perkiraan. Ada roll bertanda →
wajib centang "Sudah saya periksa" + catatan (≥ 5 huruf) — disimpan sebagai `approval_ack`. Perkiraan panjang roll
dipotong boleh diubah pemutus (0 < x ≤ panjang SJ; riwayat `estimate_history`). Pemegang `decide_rolls` tetap menolak roll
tertentu (jalur lama). Kontrol dua orang `kontrol.retur_penjualan` (pembuat ≠ penyetuju) tetap. SPK QC retur tetap
terbit otomatis saat disetujui (dipakai Rancamalang). Penanggung ongkir dipotret saat diajukan dan **dikunci** saat
disetujui. Ditolak → roll karantina retur yang sudah dipindai dibalik (jalur lama `return_intake_service.reverse`), dan
bila KN memegang barangnya, meja menampilkan "Kembalikan ke pelanggan" sampai pindai `returned`.

**(3) Finance — sisi pelanggan.** Memakai layar & mesin penyelesaian per roll yang ada (`return_roll_settlement_service`)
dengan cabang qc2:
- pilihan per roll: Pengembalian Dana, Store Credit, Tukar Barang (barang kembali) dan Diskon (nominal Finance, barang
  tetap di pelanggan). Cutloss dan Tolak klaim tidak ditawarkan (cutloss bergantung QC; tolak = putusan langkah 2);
- qty = klaim yang disetujui (panjang SJ / perkiraan), bukan hasil QC; nilai = harga neto efektif SO asal (PK-32), PPN
  rasio SO asal; potong sisa tagihan SO asal lebih dulu (LN-091, `returns.bill_first`);
- **nilai persediaan sejak nota kredit**: biaya per roll = potret biaya Surat Jalan (`return_unit_cost`, PK-27). Roll
  yang sudah ada di gudang KN (karantina retur bernilai nol hasil pindai) langsung dinilai (Dr Persediaan). Roll yang
  belum ada di gudang KN dicatat **Persediaan retur dalam perjalanan** (akun baru, §7) + baris `return_transit_values`;
- ongkir tanggungan pelanggan yang sudah tercatat (manifes berbiaya) **dipotong** dari pengembalian: dari refund tunai dulu,
  lalu saldo, lalu potong piutang; sisanya (pengembalian tidak cukup) → antrean "Ongkir pelanggan perlu ditagih";
- catatan kondisi hangtag/potong (KLR-08) **tidak** diminta lagi di Finance — sudah diputus di langkah 2;
- pembalikan penyelesaian (koreksi Finance) dibolehkan selama belum ada roll yang diberi nasib QC; status kembali
  `approved`, nilai roll kembali nol, jurnal pendaratan transit dibalik.

**(4) Pemegang & kiriman.** Pindai "diambil dari pelanggan" (sales / armada KN / ekspedisi) → tanda terima (cetak / WA,
dicatat salurannya). Dari pemegang: diterima di gudang terdekat (karantina retur) **atau** naik kiriman. Kiriman
(`return_manifests`, nomor `KRT-`): asal = toko (pemegang/di pelanggan) atau gudang; tujuan = gudang area QC (Gedung Retur
RCM); banyak retur, banyak roll; satu roll hanya di satu kiriman terbuka. Berangkat → roll di gudang = `dispatched`,
roll di pemegang/di pelanggan = `handover` ke ekspedisi/armada. Tiba → pindai di Rancamalang (`received` atau `arrived`).
Biaya kiriman diisi Finance (`post_logistics`), dijurnal sekali per kiriman, dibagi per roll ke tiap retur; bagian retur
ber-penanggung pelanggan menjadi `ongkir_pelanggan` (dipotong di langkah 3 bila uang belum diproses, selain itu antre
ditagih); bagian KN menjadi bahan draf klaim (langkah 7).

**(5) Tiba & nilai.** Pindai pertama roll di gudang KN membuat karantina retur (jalur D5). Bila roll itu sudah punya nilai
transit terbuka → langsung dinilai pada biaya transitnya dan jurnal Dr Persediaan / Cr Persediaan retur dalam perjalanan.
Pindah gudang (gudang terdekat → RCM) memindah roll karantina retur yang sudah bernilai juga (qc2 saja). Roll tidak pernah
tiba sesudah nota kredit → "Tandai hilang" (alasan wajib) → nilai transit dihapus ke beban penghapusan persediaan.

**(6) QC Rancamalang.** SPK QC retur (form 4-point yang ada) per roll; baris hanya bisa diisi bila roll sudah di area QC
(`is_qc_area`). Tambahan isian baris qc2: usulan nasib (`stok` dengan grade / `potong` dengan rentang cacat dari–sampai
yard + perlakuan potongan BS/dibuang / `buang`), penyebab (`pemasok`, `makloon`, `pelanggan`, `pengiriman`, `tidak_cacat`,
`tidak_diketahui`), catatan temuan pelanggan (wajib bila penyebab `pelanggan`). Status retur tidak berubah; menutup SPK
menulis ringkasan dan `goods_stage`. Baris roll "Diskon" dikecualikan.

**(7) Nasib barang & klaim.** "Terapkan nasib" per roll (`treat_cutloss`), hanya sesudah uang pelanggan diproses (roll
bernilai) dan baris SPK roll itu terisi: (a) selisih panjang QC vs nilai → koreksi qty + jurnal; (b) `stok` → lepas
karantina ke tersedia dengan grade QC, penurunan nilai lewat **mekanisme impairment retur yang ada**
(`return_grade_impairment.record`, faktor `returns.grade_price_factors`) dibanding grade saat dijual, lalu pengarahan
gudang yang ada; (c) `potong` → pecah roll lewat `return_cutloss_split_service` (potongan baik **masuk stok**, bukan
dikirim ke pelanggan; potongan cacat BS = roll grade BS + impairment, atau dibuang); (d) `buang` → hapus-buku (jalur
write-off yang ada). Penyebab `pelanggan` → `customer_return_findings` (kartu pelanggan; uang tidak berubah). Penyebab
`pemasok`/`makloon` → draf klaim (`return_supplier_claims`, nomor `KRP-`) per (retur, pihak): pihak diusulkan dari asal
roll (pemasok/PO di roll; lot hasil makloon → mitra tahap terakhir `inspection_service.makloon_vendor`), nilai = qty ×
harga beli PO bila ada (selain itu nilai buku sebelum penurunan), + bagian ongkir KN per roll dari kiriman. Finance
memeriksa (boleh ubah nilai baris), lalu: pemasok → **Buat retur beli** (`purchase_return_service.create_from_sales_return`
yang ada); makloon / roll dibuang / pemasok kedua dalam satu retur → **Tandai diteruskan manual** (rujukan wajib); atau batal.

## 6. Data

### 6.1 `sales_returns` — field baru (qc2 saja kecuali disebut)

| Field | Isi |
|---|---|
| `flow` | `"qc2"` untuk retur yang dibuat saat `returns.alur_dua_tahap` nyala untuk PT-nya (semua jalur buat). Tidak ada / kosong = alur lama. Tidak pernah diubah. |
| `precheck` | `{session_id, place: toko/gudang, warehouse_id, by_id, by_name, at}` |
| `items[].roll_details[rid]` | tambahan: `scan_method` (`qr`/`ketik`/`pilih`), `label_missing`, `est_length` (null = utuh), `shipped_qty` (potret panjang SJ). `hangtag_missing`, `cut_by_customer` yang ada dipakai. |
| `ongkir_bearer` | `kn` / `pelanggan`, potret dari master alasan; `ongkir_bearer_locked: true` sejak disetujui (D3) |
| `approval_ack` | `{flags: [{roll_id, roll_no, hangtag_missing, label_missing}], note, by, by_id, at}` |
| `estimate_history[]` | `{roll_id, from, to, by, at, note}` saat pemutus mengubah perkiraan |
| `roll_locations[rid]` | tahap baru `with_holder` (+ `holder`), `returned_to_customer`, `lost` |
| `manifest_rolls[rid]` | `{manifest_id, number}` selama roll di kiriman terbuka (kunci CAS satu roll satu kiriman) |
| `goods_stage`, `goods_counts` | turunan §5.3 (penulis tunggal + invarian) |
| `ongkir_pelanggan[]` | `{id, manifest_id, manifest_number, amount, status: terbuka/dipotong/perlu_ditagih/ditagih, settlement_id, billed_ref, at}` |
| `receipt_log[]` | `{receipt_no, channel: cetak/wa, by, at}` |
| `qc2_summary` | ringkasan saat SPK ditutup `{inspection_number, rolls_done, at}` |

### 6.2 Koleksi baru

| Koleksi | Isi | Indeks |
|---|---|---|
| `return_transit_values` | satu baris per (retur, roll, penyelesaian): `{id, return_id, return_number, entity_id, settlement_id, roll_id, roll_no, item_index, product_id, qty, unit, unit_cost, base_unit_cost, amount, status: open/landed/lost/reversed, landed_roll_id, landed_warehouse_id, landed_at, gl_status, gl_error, journal_entry_id, loss_gl_status, loss_gl_error, loss_journal_entry_id, created_at}` — **buku pembantu akun transit** | unik wajib `(return_id, roll_id, settlement_id)`; `(entity_id, status)` |
| `return_manifests` | §5.5(4): `{id, number, entity_id, status: draft/dispatched/partially_arrived/arrived/cancelled, origin{kind, warehouse_id, customer_id}, destination_warehouse_id, mode: own_fleet/third_party, carrier, tracking_no, driver, vehicle, rolls[{roll_id, roll_no, return_id, return_number, customer_id, arrived_at}], cost{amount, vat_amount, pay_account_code, rev, set_by, set_at}, allocations[{return_id, return_number, rolls, amount, bearer}], gl_status, gl_error, journal_entry_id, …}` | nomor unik (`UNIQUE_DOC_NUMBER_FIELDS`); `(entity_id, status, created_at)`; `rolls.return_id` |
| `return_roll_fates` | satu baris per (retur, roll): hasil QC terpotret, nasib, grade, rentang potong, penyebab, temuan, qty dinilai vs qty QC, nilai koreksi qty, impairment, write-off, langkah `steps{adjust, value, split}`, `adjust_gl_status`, `writeoff_gl_status`, status `pending/done/failed` | unik wajib `(return_id, roll_id)` |
| `return_supplier_claims` | `{id, number, entity_id, return_id, return_number, party_type: pemasok/makloon/belum_diketahui, party_id, party_name, po_id, makloon_order_id, lines[{roll_id, roll_no, product_id, qty, unit, unit_price, amount, basis, defect_summary, fate}], ongkir_amount, total, status: draf/diperiksa/diteruskan/dibatalkan, aktif, checked_by/at, forwarded{kind: retur_beli/manual, purchase_return_id, reference, by, at}, cancel_reason}` | unik wajib `(return_id, party_type, party_id)` parsial `{aktif: true}`; nomor unik; `(entity_id, status)` |
| `customer_return_findings` | `{id, customer_id, entity_id, return_id, return_number, roll_id, roll_no, note, qty_claim, qty_qc, by, at}` | unik wajib `(return_id, roll_id)`; `(customer_id, at)` |

Indeks `sales_returns`: tambah `(flow, goods_stage, entity_id)`.

### 6.3 Master & pemetaan

- `complaint_reasons` + benih `domain_registry.COMPLAINT_REASONS`: field baru `ongkir_ditanggung` (`kn`/`pelanggan`).
  Kode tanpa field = `kn`. Kode baru `salah_pesan` "Salah pesan (alasan pelanggan)" → `pelanggan`, `claimable=False`,
  `needs_inspection=False` (disisip sekali di lapisan global bila belum ada).
- Bagan akun: `1-1320` "Persediaan Retur Dalam Perjalanan" (aset, induk 1-1000) di `DEFAULT_COA`.
- Pemetaan akun: `retur.persediaan_perjalanan` bawaan `1-1320`, `remap=False`, buku pembantu kontrol baru
  `persediaan_retur_perjalanan` (dokumen: "Retur Penjualan") — jurnal manual ke akun ini ditolak (P10: modul retur pemilik
  buku pembantunya = `return_transit_values`).
- Nomor dokumen: jenis `krt` (`KRT-`, kiriman retur) dan `krp` (`KRP-`, klaim retur pemasok) di `doc_number_kinds.py`.

## 7. Jurnal per langkah

Semua lewat `gl_service` + pemetaan akun (kode di bawah = bawaan) dan `post_durable` (gagal → `gl_status=failed`, tampil
di panel Posting Gagal, ulang idempoten).

| Langkah | Jurnal | `source_type` / `source_id` |
|---|---|---|
| Pemeriksaan awal, putusan, ambil, tanda terima, kiriman tanpa biaya | — | — |
| Finance (nota kredit per penyelesaian) | Dr Penjualan (DPP) · Dr PPN Keluaran / Cr Piutang (potong tagihan SO) · Cr Kas refund · Cr Saldo kredit 2-1450 · **Cr Pendapatan penggantian ongkir** (`retur.ongkir_pendapatan`, potongan ongkir) ; Dr Persediaan 1-1300 (roll sudah di gudang KN) · **Dr Persediaan retur dalam perjalanan 1-1320** (roll belum di gudang KN) / Cr HPP 5-1000 | `sales_return` / `<retur>:<penyelesaian>` (yang ada, + dua baris) |
| Roll tiba pertama kali di gudang KN sesudah nota kredit | Dr 1-1300 / Cr 1-1320 sebesar nilai transit roll | `return_transit_landing` / id transit |
| Roll ditandai hilang | Dr Beban penghapusan persediaan 5-9500 / Cr 1-1320 | `return_transit_loss` / id transit |
| Biaya kiriman (Finance) | Dr Beban ongkir retur 6-4500 (+ Dr PPN masukan bila `returns.logistics_vat_enabled`) / Cr akun bayar pilihan Finance (atau `retur.ongkir_pembayaran`); ubah = balik + baru | `return_manifest` / `<kiriman>:<rev>` |
| Koreksi panjang hasil QC (saat nasib diterapkan) | kurang: Dr 5-9500 / Cr 1-1300 ; lebih: Dr 1-1300 / Cr 5-9500 (selisih qty × biaya satuan roll) | `return_qc_qty_adjust` / id nasib |
| Nasib `stok` grade B/BS (atau grade lain lebih rendah) | Dr 5-9500 / Cr 1-1300 (yang ada) | `return_grade_impairment` / `<retur>:<roll>` |
| Nasib `buang` | Dr 5-9500 / Cr 1-1300 (yang ada) | `inventory_writeoff` / roll |
| Nasib `potong` | potongan dibuang: Dr `retur.cutloss_dibuang` / Cr 1-1300; potongan BS: reklas bila `retur.cutloss_bs` ≠ persediaan (yang ada) + impairment BS | `return_cutloss` / … (yang ada) |
| Draf klaim | — ; retur beli yang dibuat dari klaim memakai jurnal retur beli yang ada | `purchase_return` |
| Pembalikan penyelesaian qc2 | jurnal nota kredit dibalik (yang ada) + jurnal pendaratan transit roll penyelesaian itu dibalik | `reverse_document` |

**Contoh hitung tangan** (dipakai uji): SO lunas, PPN efektif 11 %, harga neto 50.000/yd, potret HPP SJ 30.000/yd, harga
daftar 50.000/yd. Retur R1 utuh 100 yd (sudah dipindai diterima di gudang terdekat sebelum Finance), R2 dipotong, perkiraan
50 yd (di tangan sales). Finance: Store Credit.
- DPP = 150 × 50.000 = 7.500.000; PPN = 825.000; nota kredit 8.325.000 → Cr 2-1450 8.325.000.
- HPP balik 150 × 30.000 = 4.500.000: Dr 1-1300 3.000.000 (R1) + Dr 1-1320 1.500.000 (R2) / Cr 5-1000 4.500.000.
- R2 tiba RCM: Dr 1-1300 1.500.000 / Cr 1-1320 1.500.000.
- Kiriman KRT dari gudang terdekat: R1 + 2 roll retur B (alasan `salah_pesan`, 2 × 10 yd, SO lunas, nota kredit
  20 × 50.000 + PPN 11 % = 1.110.000); biaya 300.000 tanpa PPN → Dr 6-4500 300.000 / Cr akun bayar 300.000; per roll
  100.000 → retur ini 100.000 (KN), retur B 200.000 (pelanggan). Retur B belum diproses Finance, Store Credit → Cr 2-1450
  910.000 + Cr 4-9000 200.000 (Dr 4-1000 1.000.000 + Dr 2-1200 110.000).
- QC: R1 grade B, 100 yd → penurunan 50.000 × (100 − 70) % = 15.000/yd ≤ buku 30.000 → 1.500.000 (Dr 5-9500 / Cr 1-1300).
  R2 terukur 48 yd → kurang 2 × 30.000 = 60.000 (Dr 5-9500 / Cr 1-1300); nasib potong 40–48 yd BS: potongan baik 40 yd
  stok grade A, potongan BS 8 yd → 50.000 × 90 % = 45.000 > buku 30.000 → dibatasi 30.000/yd → 240.000.
- Angka pelanggan tidak berubah oleh QC (saldo tetap 8.325.000).

## 8. Pengaturan baru

Kelompok `retur-koreksi`, sub-judul **baru** `retur-qc` "Retur: pemeriksaan & kiriman" (sub-judul `retur` sudah 12 kunci;
batas 14). Satu baris `_S("retur-qc", …)` ditambah di `config_registry.GROUPS` kelompok `retur-koreksi`.

| Kunci | Jenis | Bawaan | Lingkup | Izin ubah | Bertanggal | Label |
|---|---|---|---|---|---|---|
| `returns.alur_dua_tahap` | bool | **False** | `("global","entity")` | `("sales_return","policy")` | False | `Retur baru memakai pemeriksaan dua tahap` |
| `returns.pemeriksaan_foto_min_per_roll` | int, 0–10, `unit="foto"` | 1 | `("global","entity")` | `("sales_return","policy")` | False | `Foto minimal per roll saat pemeriksaan awal` |
| `returns.ongkir_pelanggan_potong_retur` | bool | True | `("global","entity")` | `("sales_return","policy")` | False | `Ongkir pelanggan dipotong dari nilai retur` |

- `returns.alur_dua_tahap` dibaca **sekali saat retur dibuat** (penanda `flow` dipotret di dokumen; mengubah sakelar tidak
  memindah retur yang sudah ada). Bawaan mati = perilaku hari ini (`02_STANDAR` §2.1) supaya 64 berkas uji alur lama tetap
  sah; **menyalakannya (global) adalah langkah rilis** yang sudah diputus pemilik (RQ-1…RQ-6) dan ditulis di berkas hasil
  sebagai langkah deploy wajib. `help`: "Nyala: retur baru diperiksa sales di HP (pindai QR, foto, hangtag), diputus
  pemegang izin, uangnya diproses Finance sebelum QC Rancamalang. Mati: alur lama (uang sesudah QC)."
- `returns.pemeriksaan_foto_min_per_roll` `help`: "0 = foto tidak wajib (tidak disarankan; keputusan pemilik 16 Des: foto
  wajib)". Bawaan 1 = keputusan pemilik RQ-1.
- `returns.ongkir_pelanggan_potong_retur` `help`: "Mati = ongkir tanggungan pelanggan langsung masuk antrean ditagih
  terpisah". Bawaan nyala = keputusan pemilik RQ-3d.
- Nilai `returns.grade_price_factors`, `returns.bill_first`, `returns.logistics_vat_enabled`, `returns.evidence_required_*`
  yang ada tetap berlaku untuk qc2.

## 9. Izin baru / berubah

- **Baru** `sales_return.post` — label "Proses uang retur ke pelanggan (nota kredit, refund, saldo) dan periksa klaim
  pemasok". Bawaan Admin, Manajer, Finance (blok `# RQC` menulis Finance eksplisit, pola PLB-T9). Migrasi sekali jalan
  `rqc:izin-proses-uang-retur`: setiap peran tersimpan (bawaan yang diubah maupun kustom) yang memegang
  `sales_return.approve` diberi `post` (hari pertama sama). Diperiksa di endpoint penyelesaian per roll **untuk retur
  qc2** (retur lama tetap `approve`), tandai hilang, klaim.
- Tidak berubah: `approve`/`reject` (putusan), `decide_rolls`, `post_logistics`, `treat_cutloss`, `create`/`update`.
- Tidak ada izin yang dicabut.

## 10. Layar

### 10.1 HP sales (`frontend/src/features/sales/mobile`)
- **Retur → Buat retur** membuka **Pemeriksaan awal** (bukan lagi form desktop): pilih toko (`MobileTokoPicker`), tempat,
  alasan (label menyebut "Ongkir ditanggung KN/pelanggan"); tombol kamera memindai QR (BarcodeDetector; tanpa dukungan →
  isian "Ketik nomor roll"); kartu roll: barang, pesanan, SJ, panjang SJ; sakelar Hangtag ada · Label baik · Dipotong
  pelanggan (→ isian perkiraan); foto (kamera) dengan hitungan "1/1 foto"; tombol Ajukan mati dengan alasan tertulis
  sampai lengkap. Hasil: daftar retur per pesanan + tombol **Bawa barang sekarang** / **Barang tetap di toko**.
- **Ambil barang** (dari detail retur): pilih pemegang (Saya / Armada KN / Ekspedisi + nama/resi), pindai roll →
  **Tanda terima**: nomor, toko, roll + panjang/perkiraan, pemegang, waktu WIB; tombol **Cetak** (tampilan cetak) dan
  **Kirim WA** (`wa.me/<HP toko>?text=…`), salurannya dicatat.
- Detail retur HP menampilkan `goods_stage` dan, bila retur ditolak dan barang dipegang, tombol **Kembalikan ke pelanggan**.

### 10.2 Web
- **Persetujuan** (dialog Pusat Persetujuan + detail retur): ringkasan pemeriksaan awal (foto per roll, tanda
  hangtag/label, perkiraan), centang "Sudah saya periksa" + catatan bila ada tanda, isian perkiraan per roll dipotong.
- **Finance**: dialog penyelesaian per roll yang ada; untuk qc2 tombol memakai `sales_return.post`, keterangan dasar
  "Panjang Surat Jalan / perkiraan disetujui", baris pembagian "Dipotong ongkir retur (ditanggung pelanggan)".
- **Retur** (hub `returns`) memakai `PageTabs`: **Retur** · **Kiriman ke Rancamalang** · **Klaim pemasok** (tab tampil
  menurut izin). Kiriman: daftar berhalaman + CSV; dialog buat/isi roll (pindai)/berangkat/terima/biaya (konfirmasi
  menyebut nominal & PT, N5). Klaim: daftar + dialog periksa/teruskan/batal.
- **Detail retur qc2**: pil `goods_stage`, lokasi & pemegang per roll, panel **Nasib barang** (hasil QC per roll, usulan,
  tombol Terapkan nasib; Tandai hilang untuk roll belum tiba sesudah nota kredit).
- **SPK QC retur** (form baris yang ada): isian tambahan qc2 (usulan nasib, rentang potong, perlakuan, penyebab, temuan).
- **Kartu pelanggan**: daftar kecil "Temuan QC retur".
- Daftar retur: kolom/lencana "Barang: <tahap>" untuk qc2; status `*_settled` qc2 berlabel "Uang pelanggan selesai".

## 11. Transisi & migrasi data (retur yang sedang berjalan di produksi)

| # | Aturan |
|---|---|
| M1 | Retur **tanpa `flow`** (semua yang ada saat rilis, termasuk draf) = alur lama sampai selesai: ACC → SPK → QC → settle, izin `approve`, karantina nol sampai settle (D5). **Tidak ada penulisan ulang dokumen retur lama.** Semua cabang baru dijaga `is_qc2(ret)`. |
| M2 | Sesudah `returns.alur_dua_tahap` dinyalakan (langkah rilis, global), semua retur baru PT itu = `flow="qc2"` (form web, HP, skrip lewat `create_return`). D8: jalur lama tidak menerima retur baru PT yang sakelarnya nyala; tanggal mati jalur lama = saat sakelar nyala di semua PT dan `count(sales_returns {flow ≠ "qc2", status ∉ akhir}) = 0` — dicatat di berkas hasil untuk unit pembersih (yang juga memindah uji alur lama). |
| M3 | Endpoint lama yang maknanya berbeda menolak retur qc2 dengan 409 `ALUR_QC2_JALUR_LAIN` (teks menunjuk langkah pengganti): `/settle`, `/settle-preview`, `/inspect/start`, `/inspect/complete`, `/quarantine/release`, `/return-shipment`, `/milestone`; biaya logistik per retur jenis `customer_return`/`qc_trip` untuk qc2 ditolak di `return_logistics_service.save` (pakai kiriman); `replacement_shipping` tetap. |
| M4 | Bootstrap idempoten, tidak gagal karena data lama: (a) bagan akun 1-1320 lewat `seed_default_coa` (hanya tambah); (b) sisip `salah_pesan` ke `complaint_reasons` global bila belum ada (baris lain tidak diubah; tanpa `ongkir_ditanggung` = `kn`); (c) migrasi izin `rqc:izin-proses-uang-retur` (penanda `permission_settings.migrations_applied`); (d) indeks: semua indeks unik baru ada di **koleksi baru** (tidak mungkin kembar di data lama); indeks non-unik `sales_returns (flow, goods_stage, entity_id)` aman. |
| M5 | Lencana, insentif (G2B-T4), nota kredit, laporan stok "akan datang" membaca status/nota yang sama artinya → tidak ada migrasi. Stok "akan datang" ditambah roll qc2 sudah dinota-kredit yang belum diterima (bukan lagi hanya `approved`). |
| M6 | Uji regresi wajib: retur lama `approved` tetap butuh QC sebelum `/settle`, dan `/roll-settlement` retur lama tetap izin `approve`. |

## 12. Kode galat baru (bentuk `HTTPException(status, detail={"code", "message", …})`, teks persis)

| Kode | HTTP | Pesan |
|---|---|---|
| `ROLL_TIDAK_DIKENAL` | 404 | `Kode {kode} bukan nomor roll yang dikenal. Ketik nomor yang tercetak sesudah kata "Roll" di label.` |
| `ROLL_BUKAN_PELANGGAN_INI` | 409 | `Roll {roll} tidak pernah dikirim ke {toko}. Periksa labelnya atau pilih toko yang benar.` |
| `ROLL_SUDAH_DIKLAIM` | 409 | `Roll {roll} sudah diklaim di retur {nomor}.` |
| `QC2_BUTUH_ROLL` | 400 | `Retur alur baru harus menunjuk roll yang dikirim. Pilih roll dari Surat Jalan.` |
| `ALUR_QC2_MATI` | 409 | `Pemeriksaan dua tahap belum dinyalakan untuk PT ini. Pakai form retur biasa.` |
| `PERIKSA_AWAL_BELUM_LENGKAP` | 400 | `Roll {roll}: {kurang}. Lengkapi pemeriksaan awal dulu.` (`kurang` ∈ `belum dipindai atau dipilih` · `foto kurang (ada {n}, minimal {min})` · `perkiraan panjang sisa belum diisi`) |
| `PERKIRAAN_DI_LUAR_BATAS` | 400 | `Perkiraan panjang {roll} harus lebih dari 0 dan tidak lebih dari {maks} {satuan} (panjang di Surat Jalan).` |
| `TANDA_BELUM_DIPERIKSA` | 400 | `Ada roll tanpa hangtag atau label ({rolls}). Centang "Sudah saya periksa" dan tulis catatan sebelum menyetujui.` |
| `ALUR_QC2_JALUR_LAIN` | 409 | `Retur {nomor} memakai alur pemeriksaan dua tahap: {petunjuk}` |
| `BUKAN_ALUR_QC2` | 409 | `Retur {nomor} memakai alur lama — langkah ini hanya untuk retur pemeriksaan dua tahap.` |
| `BARANG_TIDAK_DI_TEMPAT` | 409 | `Roll {roll} tidak berada di {tempat} — pindai di lokasi asal.` |
| `ROLL_SUDAH_DI_KIRIMAN` | 409 | `Roll {roll} sudah masuk kiriman {nomor}.` |
| `TUJUAN_BUKAN_AREA_QC` | 400 | `Gudang tujuan harus area QC retur (Gedung Retur Rancamalang).` |
| `KIRIMAN_TIDAK_BISA_DIUBAH` | 409 | `Kiriman {nomor} sudah {status} — roll tidak bisa ditambah/dihapus.` |
| `BELUM_TIBA_DI_QC` | 409 | `Roll {roll} belum tiba di area QC Rancamalang.` |
| `ROLL_TIDAK_KEMBALI` | 409 | `Roll {roll} diputus Diskon — barangnya tidak kembali, tidak di-QC.` |
| `UANG_PELANGGAN_BELUM_DIPROSES` | 409 | `Nasib barang baru bisa diterapkan sesudah Finance memproses uang pelanggan untuk roll {roll}.` |
| `HASIL_QC_BELUM_ADA` | 409 | `Roll {roll} belum diperiksa di SPK QC retur.` |
| `NASIB_SUDAH_DITERAPKAN` | 409 | `Nasib roll {roll} sudah diterapkan ({nasib}).` |
| `HILANG_BELUM_BISA` | 409 | `Roll {roll} belum punya nilai dalam perjalanan — proses uang pelanggan dulu, atau roll sudah tiba.` |
| `PEMBALIKAN_SUDAH_ADA_NASIB` | 409 | `Penyelesaian tidak bisa dibalik otomatis: roll {roll} sudah diberi nasib QC. Koreksi lewat jurnal.` |
| `KLAIM_SUDAH_DIPUTUS` | 409 | `Klaim {nomor} sudah {status}.` |
| `ALASAN_WAJIB` | 400 | teks yang ada (catatan pemeriksaan tanda, tandai hilang, batal klaim, batal kiriman) |

## 13. Kriteria terima

- Retur lama: perilaku lama utuh (M6, diuji).
- Pemeriksaan awal: roll pelanggan lain ditolak tanpa nama pelanggan lain; foto kurang / perkiraan kosong / roll belum
  dipindai → tidak bisa diajukan; dikelompokkan per SO.
- Putusan: roll bertanda butuh centang + catatan; perkiraan bisa diubah dalam batas; sales tanpa `approve` → 403.
- Finance sebelum QC: angka nota kredit = contoh §7; akun HPP terbagi persediaan vs transit sesuai lokasi roll saat
  stok ditulis; `inventory_reconciliation` sinkron dan invarian transit (Σ `open` = saldo 1-1320 per PT) lulus di setiap
  langkah contoh §7.
- Ongkir: pembagian per roll pas sampai sen (Σ bagian = biaya); potongan hanya sekali; tidak cukup → antre ditagih.
- QC tidak mengubah nota kredit/saldo pelanggan; impairment & koreksi panjang = contoh §7.
- Draf klaim terbentuk per pihak, berisi bagian ongkir KN; diteruskan ke retur beli memakai fungsi yang ada.
- Standar §1 kontrak posting untuk tiap jurnal baru (periode tertutup → tanpa tulisan; jurnal dipaksa gagal → `failed`;
  ulang → satu jurnal).
- Penjaga statik lulus tanpa pelanggaran baru (atomic claim, posting coverage, roll status writer, izin, pengaturan,
  idempotensi, tab, ekspor daftar, kas satu pintu).

## 14. Keputusan perancang (bisa dikoreksi pemilik)

| # | Keputusan | Alasan | Biaya bila salah |
|---|---|---|---|
| P1 | Penanda `flow="qc2"` pada dokumen yang sama; status dokumen tetap kosakata lama untuk sisi pelanggan; urusan barang di `goods_stage` | Pembaca uang (insentif, nota, laporan) tidak berubah; retur lama aman | Dua alur hidup sementara; layar perlu dua label. Mengganti ke status baru kelak = migrasi pembaca status |
| P2 | Semua retur baru (termasuk dari form web) qc2 begitu sakelar `returns.alur_dua_tahap` nyala; sakelar bawaan mati dan dinyalakan sebagai langkah rilis; retur lama tidak dimigrasi | D8 + "jangan merusak retur lama"; 64 berkas uji alur lama tetap sah; bisa dinyalakan per PT | Bila langkah rilis terlewat, retur baru tetap alur lama sampai sakelar dinyalakan (dicek di daftar periksa pasca-deploy) |
| P3 | Akun baru 1-1320 "Persediaan Retur Dalam Perjalanan" (bawaan pemetaan, bisa diubah Finance) | Nota kredit menilai barang yang belum di gudang; tanpa akun transit, 1-1300 > nilai roll (INV-GL-DRIFT merah) atau status roll baru yang ikut ATP | Bila pemilik ingin langsung 1-1300: hapus pemetaan + ubah status roll (lebih berisiko) |
| P4 | Nilai roll = potret biaya SJ × qty klaim disetujui; selisih panjang QC dijurnal ke 5-9500 saat nasib diterapkan, biaya satuan tetap | QC tidak boleh mengubah angka pelanggan; kerugian/kelebihan ukur terlihat sebagai beban, tidak menggelembungkan biaya satuan | Bila diinginkan sebar ulang biaya: margin penjualan ulang berbeda |
| P5 | Izin baru `sales_return.post` untuk Finance qc2 + migrasi ke pemegang `approve` | Klien memisah "boleh retur" dan "Finance"; IA-12; hari pertama sama | Pemilik perlu mencabut `post` dari Manajer bila ingin benar-benar terpisah |
| P6 | Pilihan Finance qc2: refund / store credit / tukar / diskon; tanpa cutloss & tolak klaim | Cutloss butuh QC; tolak = putusan langkah 2 | Kasus "pelanggan simpan bagian baik" dicatat sebagai roll dipotong dengan perkiraan sisa |
| P7 | QC Rancamalang boleh diisi sebelum Finance; nasib barang hanya sesudah roll bernilai | Gudang tidak menunggu Finance; impairment butuh nilai | Roll tertahan karantina bila Finance lambat (terlihat di meja Finance) |
| P8 | Tandai hilang hanya sesudah nota kredit (ada nilai transit) | Sebelum nota tidak ada nilai KN; Finance tetap memutus uang pelanggan | Barang hilang sebelum nota tidak tercatat beban sampai Finance memproses |
| P9 | Ongkir sesudah uang diproses → antrean "perlu ditagih" (Finance membuat nota debit yang ada), bukan jurnal piutang otomatis | P10: modul retur bukan pemilik buku pembantu piutang; jurnal 1-1200 tanpa dokumen membuat piutang ≠ buku pembantu | Langkah manual Finance untuk kasus jarang |
| P10 | Bagian ongkir KN masuk klaim hanya untuk roll yang diklaim (per roll) | 3e + hindari menagih pemasok ongkir yang dibayar pelanggan | Klaim ongkir lebih kecil dari biaya kiriman penuh |
| P11 | Pembagian sen sisa ke retur dengan roll terbanyak (seri → id retur terkecil) | Σ bagian = biaya (D5) | Selisih satu sen pada satu retur |
| P12 | Satu alasan keluhan per sesi pemeriksaan (semua retur sesi itu) | Penanggung ongkir per retur; HP sederhana | Alasan campuran → dua sesi |
| P13 | Klaim pemasok kedua dalam satu retur, roll dibuang, dan makloon → "teruskan manual" | `create_from_sales_return` hanya satu retur beli per retur jual dan butuh roll di stok; makloon belum punya jalur | Finance mengerjakan manual kasus itu |
| P14 | Pembalikan penyelesaian qc2 → status `approved` (bukan `cancelled`) dan diblokir sesudah ada nasib QC | Barang sudah di tangan KN; pembatalan retur = tolak/batal terpisah | Koreksi sesudah nasib → jurnal manual |
| P15 | Endpoint koleksi baru berawalan `/api/sales-returns-…` (`-precheck`, `-manifests`, `-claims`, `-findings`) | Ikut `IDEMPOTENT_PREFIXES` tanpa mengubah daftar; tidak tertangkap rute `/sales-returns/{return_id}` | Nama jalur kurang rapi |
| P16 | Pengaturan baru bawaan = keputusan pemilik (foto 1, potong ongkir nyala) | Keputusan pemilik eksplisit, bukan aturan lama | Bila pemilik ingin longgar, ubah di Pusat Pengaturan |
| P17 | Roll dipotong: klaim = perkiraan; roll fisik yang masuk = roll anak bernomor induk (jalur intake yang ada) | Identitas roll konsisten dengan LN-082 | — |
| P18 | Usulan pihak klaim dari asal roll; tanpa asal → `belum_diketahui`, Finance memilih | Tidak menebak pemasok (pola greige "jangan menebak") | Finance mengisi manual |

## 15. Batas wilayah dengan topik paralel

- Topik **BS** memegang karung BS kiloan, regrading gudang, akun Penjualan BS, BS dari PO/makloon. Retur qc2 menghasilkan BS
  hanya sebagai **roll grade BS** lewat jalur yang ada (cutloss/release) dan tidak membuat karung.
- Topik **greige** memegang `makloon_issue_rolls`, kirim makloon, `handheld_core`, `loading_check_service`, aplikasi C5. Retur
  qc2 hanya **membaca** `makloon_orders` (pihak klaim) dan tidak menyentuh berkas itu.
- Berkas bersama mendapat blok baru bertanda `# RQC` di akhir bagian yang relevan (tanpa menyunting baris yang ada, kecuali
  yang disebut eksplisit di rencana): `permissions_config.py`, `access_modules.py`, `config_catalog_ops.py`,
  `config_registry.py` (satu sub-judul),
  `gl_mapping_registry.py`, `gl_service.py`, `posting_registry.py`, `indexes.py`, `domain_registry.py`,
  `doc_number_kinds.py`, `bootstrap.py`, `server.py`, `schemas.py`, `desk_queue_access.py`, `scripts/verify_contract.py`,
  `scripts/verify_data_integrity.py`, `scripts/guardrails/verify_atomic_claim.py`.
