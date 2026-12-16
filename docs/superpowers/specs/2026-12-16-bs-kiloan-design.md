# Rancangan: BS kiloan — barang sortir dari makloon, regrading, dan PO; karung; penjualan BS; penghapusan

Tanggal: 16 Des 2026. Keputusan bisnis: pemilik, 16 Des 2026 ("ya setuju semua dengan saran anda";
`.superpowers/sdd/2026-12-16-retur-greige-bs/konteks-keputusan.md` bagian C). Rancangan teknis dan keputusan perancang
(§18) dari perancang, berdasar kode di `db0c7fd7`. Rencana kerja: `docs/superpowers/plans/2026-12-16-bs-kiloan.md`.

Dua topik lain dirancang paralel dan **bukan** isi dokumen ini: retur QC dua tahap (`return_*`, QC Bandung, cutloss retur)
dan greige keluar per yard (kirim/issue makloon, handheld). Sambungan ke keduanya ada di §16.

---

## 1. Maksud dan alasan

Klien bertanya: barang BS dari makloon datang kiloan, campur, sebagian laku dan sebagian tidak — di sistem dianggap
apa? Hari ini ERP tidak punya jawaban yang utuh:

- **Roll BS hasil makloon memikul biaya penuh.** Semua roll satu penerimaan mendapat biaya per panjang yang sama
  (`makloon_order_service.receive_step`, `out_uc`). Biaya kain bagus jadi terlalu murah, dan BS terlihat bernilai padahal
  dijual murah atau dibuang.
- **BS kiloan tidak punya wadah.** Tidak ada karung, berat, atau label untuk potongan campur. Barangnya hanya ada di
  gudang, tidak di buku.
- **Penjualan BS tidak terpisah.** Pendapatan BS masuk 4-1000 bersama kain biasa, ikut menghitung insentif sales, dan
  roll BS bisa ikut terambil otomatis ke pesanan reguler (alokasi otomatis tidak menyaring grade).
- **BS yang tidak laku tidak punya jalan keluar.** Akun 5-9500 hanya tersambung ke retur.
- **"BS" bermakna ganda.** Di kode dan enum, BS = **Barang Sortir** (grade terendah, `domain_registry.GRADES`). Di
  beberapa dokumen lama (KN_15, KN_16) dan percakapan, BS dipakai untuk **barang sisa** (sisa bahan makloon,
  `byproduct`, lot `SISA-…`). Itu dua barang yang berbeda, dengan nilai berbeda.

**Makna yang dipakai sesudah rancangan ini:**

| Istilah | Arti | Nilai di buku |
|---|---|---|
| **BS (barang sortir)** | Kain mutu terendah hasil sortir, grade `BS`. Bisa berbentuk roll atau karung kiloan | Lihat §7 |
| **BS kiloan** | BS berupa potongan/campuran, disimpan per **karung**, dihitung **kg** | Selalu 0 |
| **Barang sisa** | Sisa bahan masuk makloon (benang/greige) yang kembali; produk sendiri, lot `SISA-…` | Harga bahan, paling tinggi `makloon.batas_nilai_sisa_pct` % WIP (tidak berubah) |
| **Turun mutu** | Roll yang sudah punya harga pokok diturunkan jadi BS | Selisih nilai → beban penurunan mutu |

Kode lama tidak diganti nama. Teks layar baru selalu menulis "BS (barang sortir)" pada penyebutan pertama, dan
glosarium KN_32 mencatat keempat istilah.

## 2. Keputusan pemilik (16 Des 2026)

1. Nilai BS saat diterima = **0**; semua biaya makloon dibebankan ke kain yang bagus.
2. Uang jual BS = **penjualan**, akun **"Penjualan BS" terpisah**; nota dan piutang seperti biasa.
3. Penjualan BS **tidak** dihitung untuk insentif sales.
4. BS tidak laku **dibuang dengan persetujuan manajer**; nilai 0 → tanpa beban.
5. Pembeli BS (termasuk pengepul) **didaftarkan sebagai pelanggan** dan ditandai **"terima BS"**; aturan Tahap 1–2
   pelanggan (wajib nama toko) tetap berlaku.
6. BS yang masih berbentuk **roll tetap roll** (dijual per yard, seperti sekarang). **Potongan dan campuran = kiloan.**
7. BS kiloan disimpan **per karung**, berlabel **QR atau RFID**, dengan **berat kg**; boleh campur atau per jenis.
8. Roll yang sudah punya harga pokok (dari PO, retur, regrade) lalu jadi BS → selisih nilai dicatat **beban penurunan
   mutu** saat diturunkan.
9. BS dari **PO**: bawaan **diklaim ke pemasok**; diterima hanya dengan persetujuan.
10. Sumber BS: hasil makloon, retur (QC Bandung), regrading di gudang, PO.

Wewenang lewat **izin**, nilai aturan lewat **pengaturan** (`docs/blueprint/02_STANDAR.md` §2–§3).

## 3. Sasaran, bukan sasaran, anti-sasaran

**Sasaran**

- S1. Roll BS hasil makloon lahir bernilai 0; seluruh WIP langkah itu menjadi nilai roll non-BS.
- S2. Karung BS kiloan: nomor, label QR (RFID opsional), berat kg, jenis atau campur, asal, PT, lokasi, status.
- S3. Empat sumber masuk: makloon (roll dan karung), regrading gudang (roll atau karung), PO (klaim atau terima dengan
  persetujuan), retur (lewat jalur retur; Stok BS hanya membacanya).
- S4. Turun mutu barang bernilai → beban penurunan mutu, lewat satu pintu yang tahan-gagal.
- S5. Pesanan BS: pelanggan "terima BS"; roll BS per yard, karung per kg dijual utuh; pendapatan ke akun Penjualan BS
  lewat pemetaan akun; HPP = nilai barang (0 untuk BS bernilai 0); tidak menghitung insentif.
- S6. Penghapusan BS dengan persetujuan; nilai 0 tanpa jurnal; masih bernilai → beban penghapusan yang sudah ada.
- S7. Satu tab layar "Barang BS" untuk stok, terima karung, cetak label, turun mutu, jual, dan hapus.
- S8. Aman dipasang di produksi: tanpa migrasi data roll, tanpa mengubah angka lama.

**Bukan sasaran**

- Mengubah alur retur (QC Bandung, cutloss, nilai retur, nota kredit) dan alur kirim greige/handheld.
- Mengubah nilai "barang sisa" makloon (`makloon.batas_nilai_sisa_pct`).
- Menurunkan nilai roll BS lama secara otomatis; itu keputusan Finance per roll (§7.2, §15).
- Menimbang ulang karung di luar stok opname yang ada.
- Memotong sebagian roll menjadi kiloan (potong dulu dengan alur potong yang ada, lalu turunkan potongannya).
- Mengimpor hasil timbang dari alat; berat diketik petugas.
- Mengubah logika gerbang RFID atau aplikasi C5.

**Anti-sasaran (tugas gagal bila terjadi)**

- Angka bulan lalu berubah: jurnal lama, insentif bulan final, lembar insentif tersahkan.
- Nilai WIP makloon hilang: Σ nilai roll hasil ≠ WIP yang dikeluarkan.
- Satu kejadian menghasilkan dua jurnal, dua karung, atau dua penghapusan (kirim ulang, klik ganda, proses mati).
- Roll BS terambil ke pesanan reguler, atau BS terjual tanpa pelanggan "terima BS".
- Pesanan atau penerimaan yang sedang berjalan terkunci karena aturan baru.

## 4. Fakta kode (cek ulang di HEAD sebelum mengubah)

Dari konteks §C (dicek ulang di `db0c7fd7`) ditambah temuan perancang:

| # | Fakta | Tempat |
|---|---|---|
| F1 | Biaya per panjang yang sama untuk semua roll hasil; roll terakhir menampung pembulatan | `makloon_order_service.py:1866-1898` (`cost_qty`, `out_uc`, `_uc`) |
| F2 | Kiriman per kiriman menilai roll dengan cara yang sama | `makloon_kiriman_service.py:291-313` (`uc`) |
| F3 | Nilai penutup langkah / selisih faktur / klaim dibagi per panjang ke roll hasil, termasuk roll BS | `makloon_ap_service.bagi_nilai` (`:79`) |
| F4 | `create_inbound_roll` memakai grade master produk bila field `grade` ada (termasuk kosong → "A"); grade per roll dari baris terima makloon bisa tertimpa | `roll_service.py:2381` (`_norm_grade(prod.get("grade", grade))`) |
| F5 | `create_inbound_roll(unit_cost=None)` = harga pokok produk; nilai 0 harus dikirim eksplisit `unit_cost=0.0` (hasil: `unit_cost` None, `base_unit_cost` 0) | `roll_service.py:2359, 2386-2387` |
| F6 | Alokasi otomatis pesanan tidak menyaring grade; roll BS di gudang biasa bisa terambil ke pesanan reguler | `roll_service._available_rolls_for_order` `:1014`, `allocate_and_reserve_rolls` `:1279` |
| F7 | `grade_block_reason`: roll BS boleh masuk baris reguler bila pelanggan `accept_bs` | `sales_p04_service.py:242-246` |
| F8 | `quality_class` baris pesanan hanya dibaca, tidak pernah ditulis server; `SalesOrderItemIn` tidak punya field mutu | `sales_p04_service.py:287, 334`; `schemas.py:496` |
| F9 | Pendapatan satu akun `ACC_PENDAPATAN`; sisa surat jalan penutup dihitung dari kredit 4-1000 saja | `gl_service.py:2131-2176, 2237-2283, 1934-1946` |
| F10 | Pembaca akun pendapatan penjualan: INV-KM-1 insentif, rekonsiliasi profitabilitas, faktur pajak per surat jalan | `incentive_facts.py:533`, `profitability_service.py:315`, `tax_invoice_service.py:531` |
| F11 | Insentif membaca tiga fakta (terkirim, pencairan, baris pesanan); komisi membaca pesanan | `incentive_achievement._kumpulkan` `:313`; `sales_force_service._compute_commission_per_sku` `:737` |
| F12 | HPP surat jalan dari potret roll, roll berbiaya 0 ikut apa adanya (IV-07 sudah diperbaiki); HPP 0 → tidak ada jurnal HPP | `gl_service.post_shipment_cogs` `:2179` |
| F13 | Laporan "roll berbiaya 0" (IV-07) akan memuat semua BS bernilai 0 bila tidak dikecualikan | `gl_service.zero_cost_rolls` `:5548` |
| F14 | WAC hanya membagi roll berbiaya > 0; roll BS bernilai 0 tidak menurunkan WAC | `costing_service._wac_result` `:152` |
| F15 | Semua perubahan status roll lewat `roll_state.transition` (CAS + jejak); `available→hold→consumed/available`, `available→quarantine→returned_supplier` sah | `roll_state.py` `ROLL_TRANSITIONS` |
| F16 | Pintu grade `grade_service.set_roll_grade`; QC kedatangan menulis grade langsung | `grade_service.py:68`; `qc_service.py:484, 497` |
| F17 | Selisih penerimaan barang (GRN) punya jenis, aksi, dan pemblokir; aksi digandakan di layar | `goods_receipt_close_service.py:18-27, 44-126, 172-200`; `frontend/src/features/wms/grn/grnApi.js:20-27` |
| F18 | Label RFID 70×22 dan label QR membaca dokumen roll; teks "Roll <nomor>"; pindai QR lewat `GET /rfid/lookup` | `rfid_label_template.py:160-169`; `rfid_print_service.py:102-125`; `routers/rfid.py:136` |
| F19 | Tag roll dipensiunkan lewat `receiving_roll_service.retire_roll_tag`; gerbang OUT: roll `consumed` bertag hidup = merah | `receiving_roll_service.py:393`; `gate_evaluator.py:323` |
| F20 | Akun templat baru lahir lewat `seed_default_coa` saat start (idempoten) | `gl_service.py:425`; `bootstrap.py:2268` |
| F21 | Jurnal dokumen wajib lewat `post_durable` dan terdaftar di `posting_registry.KINDS` (penjaga INV-POST-01) | `scripts/guardrails/verify_posting_coverage.py` |

## 5. Pendekatan

1. **Karung = roll berbentuk karung.** Karung disimpan di `inventory_rolls` dengan `bentuk: "karung"`, satuan kg,
   produk "jenis BS kiloan". Label, pindai QR, stok, alokasi, surat jalan, HPP, opname, dan gerbang langsung berlaku
   tanpa jalur kedua.
2. **Satu modul nilai BS** (`services/bs_nilai.py`): aturan membagi nilai hasil makloon dan satu pintu "turun mutu"
   (dokumen `bs_penurunan_nilai`, jurnal tahan-gagal). Semua jalur yang menjadikan barang bernilai sebagai BS memakai
   pintu ini.
3. **Pesanan BS** = pesanan biasa ber-`quality_class: "bs"`. Seluruh barisnya BS. Pendapatan, insentif, dan komisi
   dibaca per pesanan, sehingga satu penanda cukup.
4. **Akun lewat pemetaan.** Dua kebutuhan baru di `gl_mapping_registry`, dua akun templat baru.
5. **Kode bersama hanya mendapat blok `# BSK`** atau baris pemasangan. Logika ada di modul baru `services/bs_*.py`.

## 6. Model data

### 6.1 Karung BS kiloan (`inventory_rolls`, `bentuk: "karung"`)

| Field | Isi |
|---|---|
| `roll_no` | Nomor karung `KRG-00001` (`next_roll_no(prefix="KRG")`) |
| `bentuk` | `"karung"` (baru; tanpa field = roll) |
| `product_id` | Produk jenis BS kiloan (§6.3); "BS Kiloan Campur" untuk campuran |
| `grade` | `"BS"` |
| `unit` | `"kg"`; `length_initial` = `length_remaining` = berat kg |
| `weight_kg`, `secondary_measures.kg` | Berat kg (sama) |
| `unit_cost` / `base_unit_cost` | `None` / `0` (lahir lewat `unit_cost=0.0`) |
| `bs_nilai` | `{alasan: "karung", pada}` — penanda "bernilai 0 dengan sengaja" |
| `bs_asal` | `{sumber, ref_type, ref_id, ref_number, step_seq, roll_asal: [nomor roll]}`; `sumber` ∈ `makloon`, `regrade`, `stok_awal` |
| `owner_entity_id`, `warehouse_id`, `bin_id` | PT dan lokasi |
| `status` | Status roll biasa: `available`, `reserved`, `committed`, `in_transit_sales`, `delivered`, `hold` (menunggu penghapusan), `consumed` (dihapus/opname) |
| `rfid_tag_id` | Bila label RFID dicetak lewat antrean cetak yang ada; bawaan label QR |
| `catatan` | Bebas |

Karung **tidak pernah dipotong**. Berat dikoreksi lewat stok opname yang ada.

### 6.2 Penanda pada roll BS

- `bs_nilai: {alasan, pada, ref, doc_id}`. `alasan` ∈ `makloon` (lahir 0 dari makloon), `karung`, `turun_mutu`
  (sesudah penurunan nilai). Penanda dipakai `zero_cost_rolls` untuk mengecualikan, dan oleh `makloon_ap_service.bagi_nilai`
  untuk melewati roll BS makloon.
- `bs_po: {keputusan: "klaim"|"terima", grn_id, po_id, oleh, pada, alasan}` — roll BS dari PO (§7.3).
- **BS bernilai** = roll ber-grade BS, sisa > 0, nilai > 0, tanpa `bs_nilai`, dan bukan `bs_po.keputusan == "klaim"`.
  Daftar ini adalah jaring pengaman untuk BS lama dan jalur yang tidak berkait (§7.2).

### 6.3 Jenis BS kiloan (`products`)

Produk biasa dengan `bs_kiloan: true`, `base_unit: "kg"`, `grade: "BS"`, `stage: "remnant"`, `lifecycle: "produksi"`,
kategori "BS Kiloan", dibuat lewat jalur non-form (`domain_registry.stamp_domain_defaults(strict=True)`).
"BS Kiloan Campur" (SKU `BSK-CAMPUR`) dipastikan ada saat start (upsert per SKU). Jenis lain dibuat lewat layar (izin
`bs.configure`). Harga per kg = Daftar Harga PT yang ada.

### 6.4 `bs_penurunan_nilai` (baru)

Satu dokumen per (roll × kejadian). `id` = `kunci` = `bpn_` + sha1(`roll_id|sumber|ref_id`)[:16].

`{id, kunci, entity_id, roll_id, roll_no, product_id, qty, unit, unit_cost_sebelum, base_unit_cost_sebelum,
nilai_sebelum, pct, nilai_sesudah, selisih, sumber, ref{type,id,number}, alasan, status: pending|done,
gl_status: pending|posted|failed|not_required, gl_error, journal_entry_id, created_by, created_at, updated_at}`

`sumber` ∈ `regrade` (turun ke roll BS), `kiloan` (roll jadi karung), `po` (BS dari PO diterima), `qc` (QC kedatangan),
`grade` (koreksi grade lewat pintu grade), `manual` (Finance menurunkan BS bernilai).

### 6.5 `bs_penghapusan` (baru)

`{id, number: "HBS-…", entity_id, status: menunggu|disetujui|ditolak|selesai, alasan,
items: [{roll_id, roll_no, bentuk, product_id, qty, unit, nilai, status_sebelum}], total_nilai, kontrol_potret,
diajukan_oleh{id,name}, diajukan_pada, diputus_oleh, diputus_pada, alasan_putusan, gl_status, gl_error,
journal_entry_ids, created_at, updated_at}`

### 6.6 Pesanan (`sales_orders`)

`quality_class: "bs"` di pesanan dan di setiap baris (field baris sudah dibaca `sales_p04_service`). Tanpa field =
pesanan reguler (semua pesanan lama).

### 6.7 Enum (`domain_registry`, blok `# BSK`)

- `GRADE_CHANGE_SOURCES` += `regrade_bs` ("Turun ke BS di gudang", wajib alasan).
- `BS_SUMBER`: `makloon` "Hasil makloon", `regrade` "Turun mutu di gudang", `po` "Dari PO pemasok", `retur` "Dari
  retur pelanggan", `stok_awal` "Stok BS lama".
- `BENTUK_STOK`: `roll` "Roll", `karung` "Karung (kiloan)".
- Keduanya didaftarkan ke katalog enum (`GET /api/enums`).

## 7. BS masuk — empat sumber

### 7.1 Hasil makloon

**Roll BS.** Baris terima (layar Terima Hasil dan penerimaan barang) sudah membawa grade per roll. Bila pengaturan
`inventory.bs_makloon_nilai_nol` aktif pada tanggal terima (dipotret di kemajuan terima, seperti `batas_sisa_pct`):

- `bs_nilai.bagi_nilai_hasil` membagi nilai hasil (WIP − barang sisa) per panjang **hanya ke roll non-BS**; roll BS
  lahir `unit_cost=0.0` dan `bs_nilai.alasan = "makloon"`. Σ nilai roll = nilai hasil, sampai sen.
- Jurnal terima tidak berubah: Dr Persediaan / Cr WIP sebesar WIP (nilai roll BS 0 tidak mengurangi jurnal).
- `output_unit_cost` langkah = nilai ÷ panjang roll non-BS. Langkah mencatat `bs_nilai_nol: {roll_ids, panjang}`.
- **Semua roll satu penerimaan BS** (tidak ada kain bagus untuk menampung biaya) → cara lama: roll BS memikul nilai,
  tanpa penanda. Roll itu muncul sebagai "BS bernilai" untuk diturunkan Finance (§7.2).
- Kiriman per kiriman memakai fungsi yang sama per kiriman.
- Nilai penutup langkah, selisih faktur, dan klaim (`makloon_ap_service.bagi_nilai`) melewati roll ber-`bs_nilai.alasan
  = "makloon"`, kecuali semua roll begitu.
- Grade `BS` di baris terima selalu tersimpan di roll (F4); grade lain mengikuti perilaku lama.

**Karung BS kiloan.** Petugas mencatat di layar Barang BS › Terima karung: pilih SPK (makloon order PT itu, tidak batal),
langkah (opsional), gudang, lalu baris karung (berat kg, jenis). Karung lahir `available`, bernilai 0, `bs_asal.sumber =
"makloon"`. **Tidak ada jurnal** dan tidak menyentuh WIP atau qty hasil, karena nilainya 0. Biaya makloon otomatis tetap di
kain bagus. Selisih hasil (susut, klaim otomatis) tetap dinilai aturan yang ada; berat BS kiloan tidak menambah qty hasil.

### 7.2 Regrading di gudang dan jalur grade lain

Layar Barang BS › **Turunkan ke BS** (izin `bs.create`): pindai/pilih roll (status `available`, `hold`, `damaged`,
`blocked`, `quarantine`; tidak dipesan, tidak sedang dipindah), alasan wajib, lalu pilih hasil:

- **Tetap roll BS**: grade → BS lewat `grade_service.set_roll_grade(source="regrade_bs")`, lalu
  `bs_nilai.turunkan_nilai` ke `inventory.bs_nilai_sisa_pct` % nilai buku (bawaan 0).
- **Jadi kiloan (karung)**: roll (seluruh sisanya) diturunkan nilainya ke 0, berpindah `→ consumed` (sisa 0, mutasi
  `bs_jadi_kiloan`), lalu karung baru dibuat dari berat yang ditimbang (`bs_asal.sumber = "regrade"`, `roll_asal` = nomor
  roll). Beberapa roll boleh menjadi satu atau beberapa karung.

**Pintu turun mutu** `bs_nilai.turunkan_nilai` (kontrak posting `02_STANDAR` §1):

1. PERIKSA: izin pemanggil, PT roll, periode buku hari ini terbuka (`preflight_entry` dengan baris jurnalnya), akun aktif.
2. NIAT: dokumen `bs_penurunan_nilai` ber-id tetap, status `pending`.
3. EFEK: nilai roll diturunkan dengan CAS pada `unit_cost` lama; `roll_cost_history.record`; penanda `bs_nilai`.
4. JURNAL: `post_durable` → `gl_service.post_bs_penurunan_mutu`: Dr `persediaan.penurunan_mutu` / Cr persediaan
   sebesar `selisih`.
5. SELESAI: `status: done`. Ulang dengan id yang sama meneruskan dari langkah tercatat; tidak ada jurnal ganda.

**Mode kait.** Pemanggil yang perubahannya sudah terjadi lebih dulu memakai `ketat=False`: pada galat PERIKSA, dokumen
dicatat `gl_status: failed` **tanpa** mengubah nilai roll. Pemanggilnya adalah pintu grade (sumber `grade`, kecuali
`quarantine_release` milik retur) dan QC kedatangan (sumber `qc`). Panel Posting Gagal mengulangnya sesudah periode
dibuka. Mode ketat (layar) menolak 409 tanpa menulis apa pun.

**BS bernilai.** Stok BS punya saringan "Masih bernilai" (§6.2). Tombol **Turunkan nilai** (izin `bs.approve`)
memanggil pintu dengan sumber `manual`. Ini menampung roll BS lama sebelum fitur ini, sisa potong yang aturan
`cutting.remnant_grade` jadikan BS, dan retur yang nilainya belum turun.

### 7.3 Dari PO

**Bawaan: diklaim ke pemasok.**

- **Penerimaan barang (GRN).** Baris PO yang punya roll terhitung grade BS memunculkan selisih baru `bs_po` (pemblokir):
  "{n} roll BS dari pemasok ({nomor}) — bawaan diklaim ke pemasok; terima sebagai BS butuh persetujuan." Aksi:
  - `claim_supplier` ("Klaim ke pemasok", aksi yang ada): klaim tercatat di baris, pemberitahuan Manajer seperti
    sekarang. Sesudah tutup GRN, roll BS baris itu dipindah `available → quarantine` (bila belum) dengan
    `bs_po.keputusan = "klaim"`. Roll itu tidak bisa dijual, dan Retur ke Supplier yang ada mengambilnya dari karantina.
    Tidak ada jurnal baru (nilai kembali lewat nota debit retur beli).
  - `accept_bs` ("Terima sebagai BS", baru): izin `bs.approve`, alasan wajib. Sesudah tutup GRN, roll BS ditandai
    `bs_po.keputusan = "terima"` lalu turun mutu sumber `po`: Dr 5-9600 / Cr Persediaan sebesar selisih harga PO dan
    nilai BS.
- **QC kedatangan PO.** Keputusan terima ber-grade BS (grade terima atau grade per roll) pada tugas ber-PO butuh izin
  `bs.approve` dan alasan; tanpa izin 403 `BS_PO_PERLU_PERSETUJUAN`. Sesudah terima, roll BS ditandai `bs_po.terima`
  dan turun mutu sumber `qc` (mode kait). Tolak + "retur ke pemasok" (alur yang ada) = klaim.
- QC kedatangan **makloon** yang memberi grade BS = turun mutu sumber `qc` (tanpa gerbang izin; bukan PO).

### 7.4 Dari retur

Milik topik retur. Roll retur yang berakhir grade BS (QC Bandung, cutloss "masuk BS") otomatis tampil di Stok BS karena
grade-nya BS. Bila nilainya belum turun, roll itu masuk saringan "Masih bernilai". Topik retur **boleh** memanggil
`bs_nilai.turunkan_nilai(..., sumber="retur")`, tetapi tidak wajib. Rancangan ini tidak mengubah berkas `return_*`.

### 7.5 Stok BS lama di gudang

- Karung fisik yang sudah ada didaftarkan lewat Terima karung, sumber `stok_awal` (nilai 0, tanpa jurnal).
- Roll BS lama tetap seperti adanya. Yang masih bernilai muncul di "Masih bernilai".

## 8. Penjualan BS

- **Pelanggan.** Pembeli didaftarkan sebagai pelanggan biasa (CRM, aturan nama toko Tahap 1–2), lalu ditandai
  "Pelanggan menerima BS" di aturan grade pelanggan (`customer_grade_rules.accept_bs`, layar Admin Sales yang ada).
- **Pesanan BS.** `POST /api/sales-orders` dengan `quality_class: "bs"`, dari layar Barang BS › Jual BS atau oleh klien
  API lain. Pemeriksaan server (`bs_penjualan.periksa_pesanan_bs`), sebelum nomor diambil:
  - pelanggan wajib `accept_bs` → 409 `PELANGGAN_BELUM_TERIMA_BS`;
  - baris produk BS kiloan wajib `purchase_mode: "roll"` dengan karung terpilih, masing-masing **utuh** (`take_qty` 0 atau
    = berat) → 400 `KARUNG_WAJIB_DIPILIH` / 422 `KARUNG_DIJUAL_UTUH`;
  - baris roll BS: per yard seperti sekarang (mode jumlah atau pilih roll); alokasi hanya roll grade BS;
  - harga dari Daftar Harga PT (per kg untuk kiloan; roll BS = harga produknya, harga khusus lewat persetujuan harga yang
    ada); harga 0 → 409 `HARGA_BS_KOSONG`;
  - karung/roll ber-`bs_po.klaim` atau sedang menunggu penghapusan tidak tersedia (status `quarantine`/`hold`).
  - Pengaturan `allocation.roll_pick_sales` tidak berlaku untuk pesanan BS, karena karung wajib dipilih.
- **Pesanan reguler.** Produk BS kiloan → 409 `BS_HANYA_PESANAN_BS`. Roll BS tidak pernah teralokasi: alokasi otomatis
  menyaring grade BS, dan Ganti Roll / pilih roll menolak "BS dijual lewat Pesanan BS" walau pelanggan `accept_bs`.
  Pesanan yang sudah memegang roll BS tidak disentuh.
- **Alur sesudahnya** sama dengan pesanan biasa: persetujuan nilai/kredit, ambil, surat jalan, kwitansi, tunai di kasir
  (cara bayar pesanan), Order Pengambilan.
- **Pendapatan.** `gl_service.post_shipment_revenue` dan `post_sales_order` memakai `account_key
  "penjualan.pendapatan_bs"` untuk pesanan BS. Sisa surat jalan penutup dihitung dari akun pesanan itu (`known_codes`).
  Pembaca akun pendapatan penjualan (F10) membaca gabungan kedua akun.
- **HPP** = potret nilai roll di surat jalan (F12): karung dan BS bernilai 0 → tanpa jurnal HPP; BS bernilai → HPP
  sebesar nilainya.
- **Insentif.** Pesanan BS dikecualikan utuh dari komisi (`_compute_commission_per_sku`) dan Capaian (omzet, pencairan,
  baris pesanan) selama `insentif.hitung_penjualan_bs` = mati (bawaan). Fakta insentif tidak diubah; INV-KM-1 menghitung
  kedua akun pendapatan, jadi tetap seimbang. Pesanan lama tidak punya penanda, jadi tidak berubah.

## 9. Penghapusan BS

1. **Ajukan** (izin `bs.create`): pilih roll/karung BS (status `available` atau `damaged`, tidak dipesan), alasan wajib.
   Dokumen `HBS-…` berstatus `menunggu`. Barangnya berpindah `→ hold`, sehingga tidak bisa dijual.
   `kontrol_potret = dual_control.potret_keputusan("hapus_bs", PT, total_nilai)`.
2. **Putuskan** (izin `bs.approve`; kontrol `hapus_bs` bawaan satu orang). Pada saat ini juga ada antrean Pusat
   Persetujuan "Penghapusan BS menunggu persetujuan".
   - **Setujui:** periksa periode (bila ada nilai) → tiap barang `hold → consumed`, sisa 0, mutasi `bs_dihapus`, tag RFID
     dipensiunkan (`retire_roll_tag`, alasan `bs_dihapus`). Nilai 0 → tanpa jurnal (`gl_status: not_required`). Masih
     bernilai → `post_durable` → `gl_service.post_bs_penghapusan`: Dr `persediaan.penghapusan` (5-9500) / Cr
     persediaan, satu jurnal per dokumen.
   - **Tolak** (alasan wajib): barang kembali ke `status_sebelum`.
3. Diputus dua kali → 409 `PENGHAPUSAN_SUDAH_DIPUTUS`.

SOP (dicatat di laporan hasil): label RFID karung/roll dilepas sebelum barang keluar gudang untuk dibuang. Tag yang
dipensiunkan tidak lagi menunjuk barang; bacaan di gerbang OUT dinilai aturan gerbang yang ada.

## 10. Jurnal per langkah

| Langkah | Jurnal | Akun (kebutuhan pemetaan) |
|---|---|---|
| Terima hasil makloon berisi roll BS (pengaturan aktif) | Tidak ada jurnal tambahan; Dr Persediaan / Cr WIP = WIP (seperti sekarang). Nilai seluruhnya di roll non-BS | `persediaan.persediaan`, `makloon.wip_subcon` |
| Terima karung BS kiloan (makloon / stok lama) | Tidak ada | — |
| Turun mutu → roll BS | Dr Beban penurunan mutu / Cr Persediaan = nilai buku × (100 − pct) % | `persediaan.penurunan_mutu` (baru, 5-9600) |
| Turun mutu → karung | Dr Beban penurunan mutu / Cr Persediaan = seluruh nilai buku roll; karung lahir 0 | sama |
| BS dari PO diterima dengan persetujuan | Penerimaan biasa (Dr Persediaan / Cr GR/IR, harga PO), lalu turun mutu | sama |
| BS dari PO diklaim | Tidak ada di sini; Retur ke Supplier yang ada menerbitkan nota debit | — |
| Jual BS — surat jalan | Dr Piutang / Cr **Penjualan BS** / Cr PPN Keluaran; HPP Dr HPP / Cr Persediaan = nilai roll (0 → tidak ada) | `penjualan.pendapatan_bs` (baru, 4-1100) |
| Jual BS tunai tanpa surat jalan (jalur per pesanan) | Dr Kas / Cr Penjualan BS / Cr PPN | sama |
| Pembayaran | Kwitansi biasa | — |
| Penghapusan disetujui | Nilai 0: tidak ada. Bernilai: Dr Beban penghapusan / Cr Persediaan | `persediaan.penghapusan` (5-9500, ada) |

Semua jurnal bertanggal `book_date.tanggal_buku` hari kejadian. `source_type`: `bs_penurunan_mutu` (source_id = id
dokumen penurunan nilai) dan `bs_penghapusan` (source_id = id dokumen penghapusan). Keduanya terdaftar di
`posting_registry.KINDS` (panel Posting Gagal + jalur ulang) dan jenis dokumen Jejak Dokumen (`doc_refs_service`).

**Akun baru** (blok `# BSK`): templat `DEFAULT_COA` `("4-1100", "Penjualan BS", "income", "4-0000", True)` dan
`("5-9600", "Beban Penurunan Mutu Persediaan", "expense", "5-0000", True)`. Kebutuhan pemetaan `penjualan.pendapatan_bs`
(bawaan 4-1100, `remap=False`, jenis income) dan `persediaan.penurunan_mutu` (bawaan 5-9600, `remap=False`, jenis expense).
Keduanya bukan akun kontrol, dan bisa dipetakan per PT di Pemetaan Akun.

## 11. Pengaturan (baru)

Katalog baru `backend/config_catalog_bs.py`. Sub-judul baru "Barang BS (sortir)" (`bs`) di kelompok `stok`, ditambahkan
lewat blok `# BSK` di `config_registry.GROUPS` sebelum `SECTION_IDS` dibentuk. Teks lulus `verify_config_text`: tanpa
"jurnal", "default", "SKU"; pakai "dicatat di pembukuan".

| Kunci | Jenis | Bawaan | Lingkup | Izin | `bertanggal` | Label | Pembaca |
|---|---|---|---|---|---|---|---|
| `inventory.bs_makloon_nilai_nol` | bool | `True` (keputusan pemilik 1) | global, PT | `accounting.configure` | True | Roll BS hasil makloon dinilai nol | `services/bs_nilai.py:makloon_nilai_nol` |
| `inventory.bs_nilai_sisa_pct` | pct 0–100, satuan % | `0` | global, PT | `accounting.configure` | True | Nilai roll sesudah turun ke BS (%) | `services/bs_nilai.py:nilai_sisa_pct` |
| `insentif.hitung_penjualan_bs` | bool | `False` (keputusan pemilik 3) | global, PT | `incentive.configure` | False | Penjualan BS ikut dihitung insentif | `services/bs_penjualan.py:hitung_penjualan_bs` |

Ketiganya `risk="high"`, `requires_reason=True`. `insentif.hitung_penjualan_bs` di kelompok `penjualan`, sub-judul
`komisi` (kunci ke-14). `help` `bs_nilai_sisa_pct` menulis "0 = seluruh nilai roll dibebankan saat turun ke BS; karung
BS kiloan selalu bernilai 0".

Kontrol dua orang (KF-T6): aksi baru `hapus_bs` "Penghapusan barang BS" (kelompok C, awal "1", bernominal, bagian Gudang
& produksi), titik `services/bs_penghapusan.py:putuskan`, izin pemutus `bs.approve`. Lahir kunci
`kontrol.hapus_bs.min_orang` dan `kontrol.hapus_bs.batas_nominal`, serta izin `putus_sendiri.hapus_bs`.

## 12. Izin, modul akses, antrean

Sumber daya baru `bs`, modul akses baru "Barang BS" (kelompok Gudang; nav `gudang`, `stock-atp`, `stock-bs`;
`VIEW_RESOURCE_OVERRIDES["stock-bs"] = ["bs"]`). Label sumber daya "Barang BS". Aksi berisiko: `bs.approve` ("menyetujui
penghapusan BS, menerima BS dari PO, dan menurunkan nilai barang — membebankan nilai persediaan").

| Izin | Untuk | Bawaan |
|---|---|---|
| `bs.view` | Stok BS, daftar penghapusan, karung per SPK | admin, manager, finance, warehouse, warehouse_admin, sales, sales_admin |
| `bs.create` | Terima karung, turunkan ke BS, ajukan hapus | admin, manager, finance, warehouse, warehouse_admin |
| `bs.approve` | Setujui/tolak hapus, terima BS dari PO (GRN & QC), turunkan nilai BS bernilai | admin, manager, finance |
| `bs.configure` | Jenis BS kiloan | admin, manager, finance |

- Jual BS = `order.create` (izin pesanan yang ada).
- Nilai buku di Stok BS hanya tampil bagi pemegang `costing.view`.
- Instalasi lama menerima pasangan baru sekali lewat `bootstrap.sync_permission_modules`.
- Antrean Pusat Persetujuan baru `bs_hapus` (satu baris `QUEUES` + jenis `bs_penghapusan` di `approval_kinds`, izin
  `bs.approve`, nominal `total_nilai`) → INV-APPR-01 tetap lulus.
- POST `/api/bs/` masuk `IDEMPOTENT_PREFIXES`.

## 13. Layar

Satu tab **"Barang BS"** (`stock-bs`) di hub **Stok & ATP** (`stock-atp`, tab ke-6, batas L3). Isinya chip bagian
(`FilterChips`, pola Kas Kecil) **Stok BS · Penghapusan**:

- **Stok BS:** daftar berhalaman + unduh CSV (`PaginationBar` + `exportConfig`).
  - Saringan: bentuk (Semua/Roll/Karung), keadaan (Tersedia · Dipesan · Menunggu hapus · Diklaim ke pemasok · Masih
    bernilai), jenis/produk, gudang, cari nomor.
  - Kolom: Nomor, Bentuk, Barang/jenis, Jumlah (kg atau yard/meter), Gudang, Asal (sumber + nomor dokumen), Keadaan,
    Umur (hari), Nilai (hanya `costing.view`).
  - Tombol atas: **Terima karung** (pop-up baku: sumber SPK/stok lama, gudang, baris karung berat + jenis; sesudah simpan
    langsung menawarkan cetak label QR/antrean printer lewat `RollLabelActions`) dan **Turunkan ke BS** (pop-up: pindai/
    pilih roll, alasan, hasil roll/karung, baris karung).
  - Aksi pilihan: **Cetak label**, **Jual BS**, **Ajukan hapus**, **Turunkan nilai** (baris "Masih bernilai",
    `bs.approve`).
  - Label karung: QR berisi nomor karung, teks "Karung KRG-… · 25,5 kg · BS Kiloan Campur".
- **Jual BS** (pop-up baku, izin `order.create`): PT, pelanggan (pemilih toko; galat server bila belum "terima BS"),
  barang terpilih (karung utuh; roll BS per yard dengan jumlah atau utuh), harga dari Daftar Harga (tampil per kg/yard),
  cara bayar, kirim/ambil + tanggal. Konfirmasi menyebut nominal dan PT (N5), lalu membuka pesanan yang terbentuk.
- **Penghapusan:** daftar `HBS-…` berhalaman + CSV, saringan status; rincian barang; tombol Setujui/Tolak (`bs.approve`,
  alasan saat tolak).
- **Layar lain yang tersentuh:**
  - selisih penerimaan barang (aksi `bs_po`: "Klaim ke pemasok" / "Terima sebagai BS");
  - kartu aturan grade pelanggan (teks "Pelanggan menerima BS — boleh membeli lewat Pesanan BS");
  - label QR/RFID ("Karung" menggantikan "Roll" untuk karung).
- Semua teks Bahasa Indonesia sehari-hari. Banner PT; tombol buat mati saat "Semua PT"; status memuat/galat/kosong
  dibedakan.

## 14. Kode galat baru

Bentuk `HTTPException(status, detail={"code", "message", …})`; layar membaca dengan `apiErrorText`.

| Kode | HTTP | Teks |
|---|---|---|
| `SPK_BATAL` | 409 | `SPK {nomor} sudah dibatalkan — BS kiloan tidak bisa dicatat ke SPK ini.` |
| `BERAT_WAJIB` | 400 | `Isi berat setiap karung (kg, lebih dari 0).` |
| `JENIS_BS_TIDAK_DIKENAL` | 400 | `Jenis BS kiloan tidak dikenal. Pilih dari daftar jenis.` |
| `JENIS_BS_ADA` | 409 | `Jenis BS kiloan {nama} sudah ada.` |
| `ROLL_DIPESAN` | 409 | `Roll {nomor} sedang dipesan atau dipindah — lepas dulu sebelum diproses.` |
| `SUDAH_BS` | 409 | `Roll {nomor} sudah BS.` |
| `BUKAN_BS` | 409 | `{nomor} bukan barang BS — turunkan ke BS dulu.` |
| `TIDAK_BERNILAI` | 409 | `{nomor} sudah tidak bernilai — tidak ada yang diturunkan.` |
| `PELANGGAN_BELUM_TERIMA_BS` | 409 | `Pelanggan {nama} belum ditandai menerima BS. Tandai di aturan grade pelanggan (Admin Sales) dulu.` |
| `BS_HANYA_PESANAN_BS` | 409 | `{produk} adalah BS kiloan — jual lewat Pesanan BS.` |
| `KARUNG_WAJIB_DIPILIH` | 400 | `Pilih karungnya — BS kiloan dijual per karung.` |
| `KARUNG_DIJUAL_UTUH` | 422 | `Karung {nomor} dijual utuh ({berat} kg) — tidak bisa diambil sebagian.` |
| `HARGA_BS_KOSONG` | 409 | `Harga {produk} belum diisi di Daftar Harga {PT}.` |
| `BS_PO_PERLU_PERSETUJUAN` | 403 | `Roll BS dari PO bawaan diklaim ke pemasok. Menerima sebagai BS butuh akses 'Barang BS' (setujui).` |
| `PENGHAPUSAN_SUDAH_DIPUTUS` | 409 | `Pengajuan ini sudah diputus oleh {nama}. Muat ulang daftar.` |
| `BARANG_BERUBAH` | 409 | `{nomor} sudah berubah (dijual, dipindah, atau diproses) — muat ulang.` |

`ALASAN_WAJIB` (400) memakai teks yang ada. Pesan 403 lain memakai `denied()` baku (Z6).

## 15. Migrasi, indeks, dan peluncuran aman

- **Tanpa migrasi data roll/pesanan/jurnal.** Field baru absen = perilaku lama. Roll BS lama tidak diturunkan otomatis.
- **Saat start (idempoten):** `seed_default_coa` menambah 4-1100 dan 5-9600 bila belum ada; `bs_karung.pastikan_jenis_bawaan()`
  upsert "BS Kiloan Campur" per SKU; `sync_permission_modules` memberi pasangan izin sekali.
- **Indeks** (blok `# BSK` di `backend/indexes.py`, nama tetap, dibuat online):
  - `inventory_rolls` `ix_bs_stok` `(owner_entity_id, grade, status)`;
  - `inventory_rolls` `ix_bs_asal_ref` `(bs_asal.ref_id)` parsial `{bs_asal.ref_id: {$exists: true}}`;
  - `bs_penurunan_nilai` `uq_bpn_id` unik `id`, `(entity_id, gl_status)`;
  - `bs_penghapusan` `uq_hbs_id` unik `id`, `uq_hbs_number` unik `(entity_id, number)`, `(entity_id, status, created_at)`.

  Indeks unik wajib menambah suku hitungan di `test_PK14_indeks_wajib.py` (pola `BSK_INDEKS`).
- **Sakelar kembali ke cara lama:** `inventory.bs_makloon_nilai_nol` mati (makloon), `insentif.hitung_penjualan_bs`
  aktif (insentif). Pesanan BS tidak punya sakelar karena tanpa penanda perilaku lama tetap.
- **Langkah pemilik/Finance sesudah deploy** (dicatat di laporan hasil):
  - isi harga per kg BS kiloan di Daftar Harga PT;
  - tandai pelanggan/pengepul "menerima BS";
  - cek Pemetaan Akun 4-1100/5-9600 per PT;
  - tinjau "Masih bernilai" lalu turunkan nilai bila setuju;
  - SOP lepas label RFID sebelum dibuang.

## 16. Batas wilayah dan sambungan

- **Retur.** Tidak ada perubahan pada `return_*`. Roll retur ber-grade BS tampil di Stok BS. `set_roll_grade` sumber
  `quarantine_release` tidak memicu turun mutu (retur punya impairment sendiri). `bs_nilai.turunkan_nilai(..., sumber="retur")`
  tersedia bila topik retur ingin memakainya. Retur dan nota koreksi atas pesanan BS tetap mendebit 4-1000 (§19).
- **Greige.** Tidak menyentuh `issue_step`, `makloon_issue_rolls`, handheld. `receive_step` dan
  `makloon_kiriman_service.terima_per_kiriman` (penerimaan) milik topik ini, hanya di blok pembagian nilai dan grade lahir.
- **Berkas bersama:** `permissions_config`, `access_modules`, `config_registry`, `gl_mapping_registry`, `gl_service`
  (`DEFAULT_COA`, dua `post_*` baru, baris pemasangan pendapatan), `indexes`, `domain_registry`, `posting_registry`,
  `approval_kinds`, `approval_backlog_service` (`QUEUES`), `kontrol_aksi`, `config_catalog_kontrol`, `idempotency`,
  `hubTabs.js`. Hanya blok `# BSK` atau baris pemasangan; tidak menyunting baris yang ada kecuali tertulis di rencana
  (`grade_block_reason`, `allowed_actions`).

## 17. Kriteria terima

1. SPK satu langkah: WIP Rp 45.000.000, roll A 3.000 + A 1.000 + BS 1.000 yd → roll A Rp 11.250/yd, BS Rp 0;
   jurnal Dr 1-1300 / Cr 1-1350 Rp 45.000.000; pengaturan mati → semua Rp 9.000/yd.
2. Terima 3 karung dari SPK → 3 karung `KRG-…` kg, bernilai 0, tanpa jurnal; kirim ulang → tetap 3.
3. Turunkan roll A Rp 2.000.000 ke roll BS (pct 0) → jurnal Dr 5-9600 / Cr 1-1300 Rp 2.000.000; ulang → satu jurnal;
   periode tertutup → 409 tanpa tulisan.
4. GRN PO dengan roll BS tidak bisa ditutup sebelum diputus. Klaim → roll karantina bertanda klaim, tanpa jurnal baru.
   Terima tanpa `bs.approve` → 403; dengan izin → turun mutu.
5. Pesanan BS pelanggan "terima BS" berisi 2 karung (25,5 + 30 kg @ Rp 4.000) → surat jalan: Dr 1-1200 / Cr 4-1100
   Rp 222.000 (tanpa PPN), tanpa jurnal HPP. Pesanan reguler tidak pernah memegang roll BS.
6. Pesanan BS lunas → komisi 0 dan Capaian tidak bertambah; INV-KM-1 bulan itu seimbang.
7. Penghapusan 2 karung disetujui Manajer → barang `consumed`, tag pensiun, tanpa jurnal; roll bernilai Rp 100.000 →
   Dr 5-9500 / Cr 1-1300 Rp 100.000 satu kali.
8. Gate statik: 0 pelanggaran baru (page_tabs, list_export, config_text, config_convention, posting_coverage,
   approval_queues, roll_status_writer).

## 18. Keputusan perancang (bisa dikoreksi pemilik)

| # | Apa | Alasan | Biaya bila salah |
|---|---|---|---|
| R1 | Karung disimpan sebagai `inventory_rolls` ber-`bentuk: "karung"` (satuan kg, produk jenis BS), bukan koleksi baru | Label QR/RFID, pindai, stok, alokasi, surat jalan, HPP, opname, dan gerbang langsung jalan; satu sumber stok | Laporan "jumlah roll" ikut menghitung karung (terpisah per produk/satuan, jadi terbaca). Memisah ke koleksi sendiri nanti = migrasi besar |
| R2 | Jenis kiloan = produk master `bs_kiloan`; "Campur" dibuat otomatis | Harga per kg lewat Daftar Harga; baris pesanan biasa | Master produk bertambah beberapa baris |
| R3 | Karung dari makloon dicatat di layar BS, terpisah dari Terima Hasil/GRN | Nilai 0 tidak menyentuh WIP; alur terima hasil yang padat (saga, kiriman) tidak berubah | Petugas melakukan dua langkah; karung tidak ikut cek selisih surat jalan |
| R4 | Bila semua roll satu penerimaan BS, roll BS memikul nilai (cara lama) dan tampil "Masih bernilai" | Tidak ada kain bagus untuk menampung biaya; jalur jurnal makloon tidak diubah | Finance harus menurunkan manual; laba periode bisa tertunda bila lupa |
| R5 | BS yang ketahuan sesudah roll dinilai (QC kedatangan, regrade, koreksi grade, PO diterima) = turun mutu ke beban, tidak disebar ulang ke roll bagus | Satu aturan, satu pintu; sebar ulang butuh semua roll satu penerimaan masih utuh | BS makloon yang baru ketahuan di QC tercatat sebagai beban penurunan mutu, bukan HPP kain bagus (laba total sama, beda pos) |
| R6 | Nilai roll BS sesudah turun = pengaturan % nilai buku, bawaan 0; karung selalu 0 | Selaras keputusan "nilai BS = 0"; HPP jual BS = 0, hasil jual seluruhnya Penjualan BS | Beban diakui lebih awal dibanding menilai sebesar harga jual bersih |
| R7 | Pesanan BS = pesanan utuh (`quality_class: "bs"`), tidak dicampur barang reguler | Pendapatan, insentif, pencairan, komisi dibaca per pesanan; baris pesanan per produk tidak bisa dua mutu | Pelanggan yang beli reguler + BS mendapat dua pesanan/tagihan |
| R8 | Roll BS tidak lagi teralokasi ke pesanan reguler walau pelanggan `accept_bs` | Tanpa ini BS bocor ke 4-1000 dan insentif | Pelanggan yang dulu menerima BS di pesanan reguler kini memakai Pesanan BS |
| R9 | Karung dijual utuh; koreksi berat lewat opname | Karung tidak bisa dipotong secara fisik | Pembeli yang ingin setengah karung → petugas memecah lewat Turunkan ke BS (hasil karung) dulu |
| R10 | Kode akun 4-1100 "Penjualan BS" dan 5-9600 "Beban Penurunan Mutu Persediaan" (templat, bisa dipetakan per PT) | Pemilik memutuskan "akun terpisah"; pola sama dengan 2-1120 (F1 hutang biaya) | Finance memetakan ulang; jurnal lama tetap terbaca (`known_codes`) |
| R11 | Insentif dikecualikan per pesanan BS di mesin komisi dan Capaian; fakta insentif tidak diubah | Rekonsiliasi INV-KM-1/2 tidak terganggu; pesanan lama tidak berubah mundur | Tampilan fakta mentah masih memuat pesanan BS (benar secara buku, dikecualikan saat dihitung) |
| R12 | BS dari PO lewat selisih GRN `bs_po` (pemblokir) + gerbang QC; klaim = roll karantina bertanda, diretur lewat Retur ke Supplier yang ada | Memakai kerangka selisih & retur beli yang ada; "persetujuan" = izin `bs.approve` | Pemasok yang memberi potongan harga (bukan ambil barang) tetap butuh langkah Finance di luar layar ini |
| R13 | Penghapusan dua langkah + kontrol dua orang `hapus_bs` (bawaan satu orang) + antrean Pusat Persetujuan | "Persetujuan manajer" = izin `bs.approve`; standar 2.3 wajib potret untuk aksi baru | Manajer yang mengajukan sendiri boleh menyetujui sendiri selama pengaturan 1 orang |
| R14 | Grade `BS` dari baris terima makloon selalu dihormati; grade lain tetap tertimpa master (perilaku lama) | Nilai 0 bergantung pada grade BS; memperbaiki semua grade bisa mengubah SKU per grade yang sengaja | Grade B dari baris terima pada produk ber-grade master tetap tertimpa (temuan lama, tidak diperbaiki di sini) |
| R15 | Pintu grade memicu turun mutu otomatis (mode kait), kecuali sumber retur | Satu aturan untuk QC/koreksi; retur punya impairment sendiri | Grade naik dari BS tidak memulihkan nilai (konservatif) |
| R16 | Label karung bawaan QR; RFID opsional lewat antrean cetak yang sama | Karung murah, sering dibuka/dipindah; HP membaca QR | Karung tanpa chip tidak terbaca gerbang RFID (dicek dokumen surat jalan) |
| R17 | Satu tab "Barang BS" di hub Stok & ATP (tab ke-6) dengan chip | Batas L3; BS urusan gudang + penjualan | Hub Stok & ATP penuh; fitur gudang berikutnya harus berupa chip |

## 19. Keterbatasan dan yang ditunda

- Retur penjualan dan nota koreksi atas pesanan BS tetap mendebit Pendapatan Penjualan (4-1000). Akibatnya pembagian
  4-1000 / 4-1100 sedikit meleset untuk BS yang diretur; insentif tetap benar karena pesanan BS dikecualikan utuh.
  Dijalankan sesudah topik retur mendarat (ganti akun lewat `bs_penjualan.akun_pendapatan(order)`).
- Tanya KN / analitik pendapatan membaca 4-1000 (`analytics_catalog.REVENUE_ACCOUNT`), sehingga Penjualan BS tidak
  ikut. Dicatat di KN_32 dan laporan hasil.
- Lencana "Pesanan BS" di daftar pesanan, aplikasi sales HP, dan impor hasil timbang ditunda.
- Retur LN-091 memakai 5-9500 untuk turun grade retur. Penyatuan ke `persediaan.penurunan_mutu` diserahkan ke topik
  retur.
- Landed cost yang datang sesudah BS PO diturunkan nilainya tetap dibagi per panjang (IV-01, aturan yang ada).
