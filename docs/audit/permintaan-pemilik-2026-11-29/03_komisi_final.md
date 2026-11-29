# Telusur komisi — aturan baru pemilik vs sistem komisi KA (KA-1…KA-11)

Tanggal: 29 Nov 2026 · HEAD `9430461` · hanya riset, tidak ada berkas repo yang diubah.
Permintaan pemilik: *"soal komisi, ini fixnya, pelajari dulu, lalu dengan system komisi yang ada sekarang, jangan dibuat
ulang namun disesuaikan saja bagaimana apakah bisa."*

Dokumen yang dibaca dulu: rancangan `docs/superpowers/specs/2026-11-23-komisi-per-artikel-design.md`, hasil
`docs/superpowers/plans/2026-11-23-komisi-per-artikel-hasil.md`, rancangan batal/tutup sisa
`docs/superpowers/specs/2026-11-25-batal-tutup-sisa-pesanan-design.md` §5.9 dan §7 butir 13–14, perbandingan
`docs/superpowers/plans/2026-11-26-h4-perbandingan-komisi.md`, keputusan H1–H4
`docs/keputusan/2026-11-25_DAFTAR_KEPUTUSAN_TERBUKA.md:98-101`, Meja Insentif
`docs/finance/rencana-2026-11-13/05_MEJA_INSENTIF.md`.

## 0. Ringkasan

* **Bisa disesuaikan, tidak perlu dibangun ulang.** Rangka mesinnya sudah sama dengan cara pemilik berpikir: komisi =
  jumlah satuan dasar (yard/kg) × tarif Rp per satuan × pengali harga, aturannya dipotret per baris pesanan, dibayar
  menurut uang masuk per bulan, lalu masuk gaji.
* Yang **sudah ada**: tarif dasar 150/yard dan 600/kg (cukup diisi sebagai tarif kategori), hitungan pelanggan baru,
  Capaian bulanan/tahunan, Lembar Insentif untuk nominal manual.
* Yang **perlu disesuaikan**: pengali harga sekarang membaca "% di bawah harga acuan", padahal aturan (A) memakai
  "Rp selisih dari harga beli". Harga beli per baris sudah dipotret (`unit_cost`), dan rumus margin per satuan sudah ada.
* Yang **baru**: (1) tingkat tarif per pelanggan, opsional per sales, dengan tanggal berlaku; (2) lapisan bulanan:
  komisi tambahan per omzet, insentif bulanan, denda, dan bebas denda bila ada 10 toko baru; (3) pembeda sales dalam dan
  sales luar.

## 1. Isi gambar (dicek ulang terhadap gambar)

Transkripsi pemanggil **cocok**. Tambahan dan koreksi:
* (A) nama lembarnya `MARGIN KOMISI SALES DALAM`. Isi persis: yard "selisih dari harga beli Rp 1000 = 75 · 1.500 = 100 ·
  2.000 komisi normal = 150 · harga jual sama dengan harga beli = 75"; kg "margin 3.000 ke atas = 600 · margin 3.000 = 400
  · margin 2.500 ke bawah = 300".
* (B) baris Knitting tertulis "1.5 M" (bukan rentang), lalu ">= 2 M". Baris Woven "1.5 M – 1.99 M", lalu "2 M" (tanpa ≥).
  Insentif bulanan dan denda bertanda **Per Bulan**; trip bertanda **Per Tahun**.
* (C) kolom KOMISI ditulis "yard/kg", tetapi pasangan angkanya **bukan kelipatan tetap**: 100/400, 75/300, 75/400, 50/400,
  150/400. Jadi pengecualian toko butuh **dua angka** (yard dan kg), bukan satu pengali.
  * GRATIAS tertulis "50/75/300" dengan catatan "SALES NAJWA".
  * ADEVA 75/300 "SALES DINA (PER NOV 2024)". MUTEKI 75/300 "PER AGUSTUS 2024". SWEET (ELIN) BAHAN LINICA "50" (satu angka).
  * FAVORI dan FAVOR berwarna merah; artinya tidak tertulis.
  * Ada nama kembar: LEIA (baris 11: 50/400 · baris 12: 150/400), MASCOT (baris 11 dan 13), BETTINA (baris 6 dan 16).
  * Tangkapan layar bertanggal 27-11-2026.
* Lembar "BAHAN YG JUAL RUGI" dan "HARGA BAHAN YG JUAL RUGI 2026" **tidak terlihat isinya**. Bisa jadi di situlah daftar
  "harga beli" versi pemilik.

## 2. Cara sistem sekarang menghitung komisi (ujung ke ujung)

### 2.1 Pemilihan mesin
* `compute_commission` memilih strategi lewat `commission.strategy`: `per_sku` (bawaan) atau `achievement_tiered` (arsip).
  Lihat `backend/services/sales_force_service.py:201-217` dan `backend/config_catalog_core.py:389-397`.
* Strategi arsip menghitung % pencairan × jenjang capaian, ditambah `bonus_new_customer` × pelanggan baru
  (`sales_force_service.py:315-343`, `:326`). Hanya strategi ini yang pernah punya bonus pelanggan baru; `per_sku` selalu
  menulis `bonus_new_customer: 0.0` (`:755`).

### 2.2 Rumus per baris (strategi `per_sku`)
* `komisi = qty_dasar × fraksi_terbayar × tarif × pengali_harga × pengali_capaian × bobot_tim`.
  Rumusnya ada di `backend/services/commission_rules.py:329-353`.
* Hasil itu dibatasi `margin_cap_pct`% × margin baris, **hanya bila biaya diketahui**
  (`commission_rules.py:339`, `:344-347`).
* **Satuan:** `base_quantity` = jumlah dikonversi ke satuan dasar produk; `base_unit` dipotret saat pesanan dibuat
  (`backend/routers/sales_orders.py:377-379`). Data master: kategori KNITTING = kg, WOVEN = yard, PRINTING = yard
  (`backend/scripts/import_master_produk_kn.py:105-117`). Jadi tarif sudah berarti "Rp per yard" atau "Rp per kg"
  menurut produknya.
* Kunci `commission.incentive_unit` berstatus *tidak dipakai* (`config_catalog_core.py:399-410`).

### 2.3 Sumber tarif
* Urutan pencarian: **varian → artikel → kategori**, tiap tingkat "PT ini" lalu "Semua PT"
  (`commission_rules.py:187-198`, `:375-389`).
* Data tarif ada di `incentive_rates`, satu tarif per `(entity_id, rate_key)` (`backend/indexes.py:1217`).
  Isiannya: `per_unit_amount`, batas margin, diskon cara lama, serta `price_bands`/`price_source_rules` milik tarif itu
  (`backend/routers/incentive_rates.py:24-43`).
* **Tidak ada** tarif per pelanggan, per sales, per motif, atau bertanggal.
* Tarif bawaan seed: Rp 2.500/satuan per kategori (`backend/bootstrap.py:1358-1374`, peta `:1145-1146`). Ini harus diganti
  angka pemilik.

### 2.4 Pengali harga
Lihat `commission_rules.py:286-315`.
* `commission.price_basis` punya dua pilihan:
  * `diskon_baris` (bawaan; diskon baris di atas ambang → ×faktor, potong Rp, atau hangus; `:259-283`);
  * `pricelist`: selisih% = (acuan − harga bersih)/acuan (`:301-310`), lalu dicari pita `{sampai_pct, pengali}` (`:242-248`).
* Acuan diatur `insentif.harga_acuan`: harga daftar PT, harga umum, atau batas bawah (`commission_rules.py:21`,
  `backend/config_catalog_insentif.py:47-56`). Nilai acuan dipotret per baris (`sales_orders.py:124-138`, `:366`).
* **Tidak membandingkan dengan harga beli.** Harga beli hanya dipakai untuk batas margin.
* Asal harga "Harga khusus", "Harga pelanggan", atau "Pesanan khusus" bisa memakai pengali tetap. Aturan ini berlaku
  **satu PT**, bukan per persetujuan (`commission_rules.py:295-299`, `config_catalog_core.py:510-524`).
* Diskon manual baris selalu 0 (`sales_orders.py:350`), jadi basis `diskon_baris` praktis tidak pernah memotong
  (catatan KM-01 di `05_MEJA_INSENTIF.md`).

### 2.5 Potret pada pesanan
* Saat pesanan dibuat, tiap baris memotret tarif dan asalnya, basis harga, acuan, pita, aturan asal harga, diskon, dan
  batas margin ke `items[].commission_rule` (`commission_rules.py:212-232`, `:407-420`; dipanggil dari
  `sales_orders.py:396-397`).
* Mesin membaca potret ini. Baris tanpa potret memakai aturan saat dihitung, tanpa ditulis (`commission_rules.py:455-461`).
* Akibatnya **perubahan tarif hanya berlaku untuk pesanan baru** (keputusan 2.a; hasil §6 butir 4).

### 2.6 Agregasi bulanan, atribusi, waktu bayar
* Komisi diakui saat **uang masuk**: fraksi = Σ bayar bertanggal dalam periode / `grand_total`, paling besar 1
  (`sales_force_service.py:633-641`). Jadi bulan komisi = bulan bayar, bukan bulan pesanan atau kirim.
* Atribusi: pesanan ber-`sales_team` memakai `split_pct` anggota (`:612-621`). Selain itu, pelanggan yang **saat ini**
  dipegang sales itu (`:595-601`, `:623`). Pesanan baru selalu memotret `sales_team` (`sales_orders.py:749-751`).
* Hasil dikembalikan per (sales, PT, periode). "Semua PT" = jumlah per PT (`sales_force_service.py:727-765`).

### 2.7 Pengali capaian dan pembekuan bulan
* Tiga kunci: `commission.achievement_multiplier` (bawaan **mati**), `achievement_basis` (omzet bersih atau uang masuk),
  dan `achievement_tiers` (`{capaian_min_pct, pengali}`) (`config_catalog_core.py:526-548`).
* Capaian = % terhadap **target bulanan** dari pengumpul Capaian (`commission_rules.py:553-587`). Satu pengali berlaku
  untuk semua baris bulan itu (`sales_force_service.py:562`). "Semua PT" selalu ×1 (`commission_rules.py:571-572`).
* Saat akrual dibukukan, jenjang bulan itu dibekukan ke `commission_period_rules` (`commission_rules.py:816` dst.).
* **H1:** koreksi BTP-5 memakai pengali capaian **bulan penutupan** (`sales_force_service.py:661-663`; rancangan BTP §7
  butir 14). Pemilik "terima untuk sekarang, ditinjau sebelum pengali capaian dinyalakan"
  (`DAFTAR_KEPUTUSAN_TERBUKA.md:98`).

### 2.8 Koreksi batal/tutup sisa (BTP-5) dan saldo potongan
* Komisi barang yang tidak jadi dikirim dipotong di bulan peristiwa sebagai baris negatif (`hitung_koreksi`,
  `commission_rules.py:356-366`).
* Total bulan = max(0, mentah + saldo masuk). Sisa negatif dibawa ke bulan berikutnya lewat `commission_carry_balances`
  (`sales_force_service.py:727-740`; `commission_rules.py:603`, `:701-778`). Penyimpanan potongan bulanan ini bisa
  dipakai ulang untuk denda.

### 2.9 Masuk gaji
* `hr.payroll_commission_mode` punya lima pilihan: `accrue_then_settle` (bawaan), `pay_on_invoice`, `off`, `sheet`,
  `auto_and_sheet` (`backend/config_catalog_ops.py:793-807`; `backend/services/incentive_payroll.py:40-50`).
* Slip memanggil mesin per karyawan sales per PT. **Galat mesin ditelan menjadi 0** (`hr_payroll_service.py:336-361`).
* Lembar Insentif: nominal **diketik orang**; server tidak punya rumus (`backend/services/incentive_sheet_service.py:4`).
  Nominal negatif hanya untuk baris penyesuaian (`:14`, `:62`, `:130-141`). Komponen lembar per PT memakai dasar
  bulan/triwulan/tahun (`backend/services/incentive_targets.py:36`).

### 2.10 Kunci pengaturan dan nilai bawaan (registri)
| Kunci | Bawaan | Baris |
|---|---|---|
| `commission.strategy` | `per_sku` | `config_catalog_core.py:389` |
| `commission.default_margin_cap_pct` | 50 | `:412` |
| `commission.discount_threshold_type` / `_threshold` / `_mechanic` / `_factor` / `_potong_rp` | pct / 10 / tier_factor / 0,5 / 0 | `:423-475` |
| `commission.price_basis` | `diskon_baris` | `:489` |
| `commission.price_bands` | `[{sampai_pct: null, pengali: 1}]` | `:499` |
| `commission.price_source_rules` | 3 sumber, semua "ikut pita" ×1 | `:510` |
| `commission.achievement_multiplier` / `_basis` / `_tiers` | mati / omzet_bersih / `[{0, 1}]` (bertanggal) | `:526-548` |
| `insentif.dasar_omzet` / `isi_pencairan` / `pemilik_angka` / `harga_acuan` | terkirim / uang_masuk / sales_pesanan / daftar_pt | `config_catalog_insentif.py:15-56` |
| `hr.payroll_commission_mode` | `accrue_then_settle` | `config_catalog_ops.py:793` |

Semua kunci ini berlaku per global atau PT, bukan per sales. Nilai PT nyata belum diketahui dari repo (H5: diisi pemilik).

### 2.11 Sales dalam vs sales luar
**Tidak ada pembeda.**
* Sales dikenali dari peran pengguna (`hr_payroll_service.py:350-352`).
* Karyawan punya `employment_type` (tetap/kontrak/harian/borongan; `backend/schemas_hr.py:50`,
  `backend/services/hr_service.py:45`), tetapi mesin komisi tidak membacanya.
* Tidak ada kelompok bahan "rayon/ceruty/jaguard" untuk kain jadi. `yarn_material` hanya untuk benang
  (`backend/schemas.py:226`). Atribut yang ada: `category`, `fabric_type`, `motif` (Polos/Print), dan `line_code`
  (`schemas.py:263-265`, `:253`).

## 3. Harga beli: apakah ada, di mana, seberapa andal

* **Ada dan sudah dipotret per baris pesanan.** `unit_cost` per satuan dasar diisi saat pesanan dibuat: WAC saat itu,
  atau `harga_pokok` bila WAC 0 (`sales_orders.py:385-395`). Pesanan lama diisi `backfill_so_line_cost`
  (`bootstrap.py:1149`).
* Mesin memakai urutan: potret → WAC kini → `harga_pokok` → "tidak diketahui" (`sales_force_service.py:578-593`).
* **Rumus margin per satuan sudah ada**: `net_base − biaya` (`commission_rules.py:338-339`). Selisih jual − beli
  per yard/kg tinggal dipakai untuk memilih tarif.
* WAC = rata-rata `inventory_rolls.unit_cost` tertimbang sisa panjang roll hidup milik PT, sudah termasuk landed cost
  (`backend/services/costing_service.py:3-10`, `:35-44`, `:82-109`).
* `harga_pokok` produk baru = 0 dan tidak bisa diubah manual; HPP datang dari PO/penerimaan
  (`backend/routers/products.py:120`, `:173`).
* Ada juga daftar harga beli pemasok `supplier_price_lists`, tetapi dipakai untuk mengisi PO, bukan untuk penjualan
  (`backend/services/supplier_service.py:1-15`, `:91-100`).

**Keandalan untuk aturan (A):**
* Stok kosong, indent, atau roll berbiaya 0 membuat `unit_cost` = 0. Biaya lalu dibaca **saat dihitung** dari WAC kini,
  sehingga jenjang komisi bisa bergeser (`sales_force_service.py:584-593`; temuan audit IV-07
  `docs/finance/AUDIT_KEUANGAN_2026-11-13.md:214`).
* WAC memuat landed cost (ongkos). Barang antar-PT dinilai ulang ke harga beli internal
  (`backend/services/roll_cost_history.py:31`). Jadi "harga beli" di sistem ≠ harga faktur pemasok, dan bisa berbeda per PT.
* Bila PT memakai `tax.ppn_mode = included`, `line_total` = harga × qty **termasuk** PPN
  (`backend/services/config_service.py:718-727`; `config_catalog_core.py:43-52`). Sementara biaya roll neto tanpa PPN
  (`gl_service.py:2670`). Akibatnya selisih jadi terlalu besar.
* Kesimpulan: pilihan termudah adalah memakai `unit_cost` potret. Bila pemilik memakai daftar harga beli sendiri (lembar
  "HARGA BAHAN"), perlu isian baru "harga beli komisi" per artikel di pohon tarif.

## 4. Pemetaan aturan → kemampuan sekarang

Cocok: **sudah** = cukup isi data/pengaturan · **sesuaikan** = ubah kode yang ada · **baru** = bagian baru di atas mesin.

| # | Aturan pemilik | Kemampuan sekarang | Cocok | Yang diubah (berkas/kunci) | Ukuran |
|---|---|---|---|---|---|
| 1 | (B) Komisi normal 150/yard, 600/kg | Tarif kategori per satuan dasar (`commission_rules.py:187-198`); Woven=yard, Knitting=kg (`import_master_produk_kn.py:105-107`) | **sudah** | Isi tarif kategori Woven 150, Knitting 600 di Skema & Tarif (Printing?). Isi oleh pemilik (H5) | S (tanpa kode) |
| 2 | (A) Yard: selisih jual−beli 0/1.000 → 75 · 1.500 → 100 · 2.000 → 150 | Pita hanya "% di bawah harga acuan" → pengali (`commission_rules.py:301-310`); pita per tarif sudah bisa (`:230`); `unit_cost` dipotret; margin per satuan sudah dihitung (`:339`) | **sesuaikan** | Pilihan baru `commission.price_basis = selisih_beli`; pita bersatuan Rp per satuan dasar (boleh negatif) yang memberi **tarif tetap** (75/100/150), bukan hanya pengali (2/3 × 150 = 100,005); kirim biaya ke `pengali_harga`; validasi `_periksa_pita` (`:67-86`); editor pita di `frontend/src/features/incentive/RateFormModal.jsx:164-205`; simulasi; uji | M |
| 3 | (A) Kg: margin >3.000 → 600 · 3.000 → 400 · ≤2.500 → 300 | Sama dengan #2 | **sesuaikan** | Pita Rp kedua pada tarif kategori Knitting (pita per tarif sudah bisa, `commission_rules.py:230`) | ikut #2 |
| 4 | (A.4) jual = beli → 75; jual rugi | Batas margin 50% → komisi **0** bila margin ≤ 0 dan biaya diketahui (`commission_rules.py:345-347`) | **sesuaikan** | Pada basis `selisih_beli`, batas margin dimatikan (`margin_cap_pct` 0 di tarif/PT) atau dilewati; baris pita untuk margin negatif sesuai keputusan pemilik | S |
| 5 | (B) Komisi tambahan: omzet Woven 1,5–1,99 M → +25/yard, 2 M → +50; Knitting 1,5 M → +150/kg, ≥2 M → +200 | Belum ada. Capaian bisa menyaring omzet per kategori/`line_code` (`incentive_achievement.py:217-235`), tetapi **uang masuk tidak bisa dipecah per kategori** (`:46`) | **baru** | Kunci tabel baru (mis. `commission.tambahan_omzet`: lini, omzet_min, tambahan Rp/satuan); dihitung sekali per sales per bulan seperti pengali capaian (`commission_rules.py:559-587`); dibekukan bersama `commission_period_rules`; baris rincian sendiri | M–L |
| 6 | (B) Insentif bulanan revenue 1,2–1,49 M → 1 jt · 1,5–2,19 M → 1,75 jt · ≥2,2 M → 3 jt | Tidak otomatis. Lembar Insentif bisa (nominal diketik, `incentive_sheet_service.py:4`) + mode "keduanya dibayar" (`config_catalog_ops.py:798`) | **sudah (manual)** / **baru (otomatis)** | Manual: komponen lembar "Insentif Bulanan", angka dari Capaian. Otomatis: tabel jenjang Rp + baris slip + akrual | S / M |
| 7 | (B) Denda: revenue <300 jt → komisi **hangus**; 300–800 jt → potong Rp 500.000 | Tidak ada potongan Rp tetap. Pengali capaian ×0 bisa meniru "hangus", tetapi berbasis % target, bukan Rp, dan bertabrakan dengan H1. Wadah saldo potongan BTP-5 ada (`sales_force_service.py:727-740`) | **baru** | Langkah "denda bulanan" sesudah Σ baris per (sales, PT, bulan): ambang Rp dan nominal sebagai kunci tabel; potongan lebih besar dari komisi → dibawa (pakai `commission_carry_balances`) atau dinolkan; dibekukan saat akrual | M |
| 8 | (B) 10 toko baru → tidak kena potong 500 rb | Hitung pelanggan baru per sales: tanggal **dibuat** + sales penanggung jawab **saat ini** (`incentive_achievement.py:475-493`; juga `sales_force_service.py:142`), bukan "pernah beli" | **sesuaikan** | Syarat pembebas di langkah #7; definisi "toko baru" mungkin perlu "pesanan/bayar pertama" | S (dalam #7) |
| 9 | (B) Trip tahunan 15–19 M / 20–34 M / ≥35 M | Capaian periode tahun ada (`incentive_achievement.py:49`); komponen lembar "Tahunan" (`incentive_targets.py:36`) | **sudah (laporan)** | Cukup laporan atau penanda jenjang di Capaian tahunan. Bukan uang di slip, kecuali Finance memutuskan natura | S |
| 10 | (C) Tarif per toko yard/kg (100/400, 75/300, 75/400, 50/400 …), sebagian khusus sales tertentu, bertanggal | Tarif hanya varian/artikel/kategori per PT, tidak bertanggal (`commission_rules.py:131-138`, `:187-198`); potret per baris tidak per sales | **baru** | Tingkat tarif "pelanggan" (`rate_key` `pelanggan:<id>[:kategori\|artikel\|motif]`) + `sales_id` opsional + `berlaku_mulai`/`sampai`; urutan cari pelanggan(+sales) → varian → artikel → kategori; potret menyimpan kandidat lalu mesin memilih per sales; pohon tarif + Excel (`ArticleRatesTable.jsx`, `RatesExcelImport.jsx`) | L |
| 11 | (C) GRATIAS: polos 75, corak/motif 50, kg 300 | `products.motif` ada (`schemas.py:265`) | **baru (kecil)** | Kunci motif di tingkat pelanggan #10 | S (dalam #10) |
| 12 | (C) "EGI toko ABG & Roly Poly jual Primadona 17.000/17.500 komisi 100, ACC Ko Stefan"; "ELIN (khusus EMOS) semua rayon 18.500 komisi 100"; "EGI Shakila jual 15.000 komisi normal 150" | Harga khusus = persetujuan per pelanggan × **varian**, berlaku sampai, disetujui manajer (`backend/routers/price_approvals.py:91-116`); pengali sumber harga hanya satu per PT (`commission_rules.py:295-299`) | **sesuaikan** | Isian opsional "komisi Rp/satuan" pada persetujuan harga khusus (penyetuju tercatat) → dipotret ke baris dan menang atas pita. Kasus tanpa persetujuan (Shakila) = baris #10 dengan syarat harga minimum | M |
| 13 | (C) "Rayon, ceruty, jaguard — sales luar harganya 750" | Tidak ada jenis sales dan tidak ada kelompok bahan (lihat 2.11); tarif per artikel ada | **baru** | Atribut "jenis sales" (dalam/luar) di pengguna/karyawan + set tarif per jenis (atau tarif artikel bercakupan jenis sales); artikel rayon/ceruty/jaguard ditandai lewat Excel tarif | M |
| 14 | (C) "Per November 2025 semua toko di Excel ini jadi 75/400" | — | data | Pemilik memberi satu tabel **berlaku per tanggal mulai di ERP**; riwayat 2024–2025 tidak perlu dimasukkan | — |
| 15 | Jual rugi (lembar "BAHAN YG JUAL RUGI") | Batas margin → 0 (#4); tidak ada daftar bahan jual rugi | **keputusan** | Baris pita margin negatif atau pengecualian per artikel (#10/#12) | S |

## 5. Hal yang harus diputuskan pemilik

**Tabel (A)**
1. **Harga beli yang mana?**
   * HPP rata-rata roll di sistem (termasuk ongkos; antar-PT = harga internal);
   * harga PO/pemasok terakhir;
   * atau daftar "harga beli komisi" per artikel yang diisi pemilik (lembar "HARGA BAHAN …")?
   * Bila stok kosong atau indent (biaya tidak diketahui), komisi pakai tarif berapa?
2. **Rentang yard:**
   * Apakah 0–1.499 → 75, 1.500–1.999 → 100, ≥2.000 → 150?
   * Selisih 1–999 (di antara "sama" dan "1.000") ikut 75?
   * Jual rugi (selisih < 0): 0, 75, atau per kasus?
3. **Rentang kg:** "3.000 ke atas = 600" dan "3.000 = 400" bertabrakan tepat di 3.000, dan 2.501–2.999 tidak tertulis.
   Usulan: ≤2.500 → 300 · 2.501–3.000 → 400 · >3.000 → 600. Benar?
4. **Dasar harga jual:** harga bersih per yard/kg **sebelum** PPN? Penting bila PT memakai harga termasuk PPN.
5. **(A) hanya untuk sales dalam?** Sales luar memakai apa: tarif datar 150/600 tanpa tabel margin, atau aturan sendiri
   (750)?

**Tabel (B)**
6. **"M" = miliar, "JT" = juta?** Omzet dalam **rupiah**, bukan yard/kg?
7. **"Omzet" vs "Revenue":** apakah omzet = penjualan (pesanan/terkirim) dan revenue = uang masuk? Dasar bulannya: tanggal
   pesanan, kirim, atau bayar? Komisi per satuan dibayar menurut bulan uang masuk.
8. **Komisi tambahan (+25/+50, +150/+200):**
   * Berlaku untuk **seluruh** yard/kg bulan itu begitu ambang tercapai, atau hanya kelebihannya?
   * Ditambahkan ke tarif sesudah tabel margin (misal 75 + 25), atau hanya ke tarif normal?
   * Omzet woven dihitung dari woven saja? Printing masuk woven?
9. **Denda:**
   * "Hangus" = seluruh komisi bulan itu atau hanya insentif?
   * Potong 500 rb bila komisi < 500 rb: jadi 0 atau sisanya dibawa ke bulan berikutnya?
   * 10 toko baru membebaskan "hangus" juga, atau hanya potongan 500 rb?
   * 800 jt–1,2 M = normal (tanpa insentif, tanpa denda)?
10. **Toko baru:** dihitung saat pelanggan dibuat, atau harus sudah belanja/bayar di bulan itu (berapa minimal)? Toko pindahan
    sales lain dihitung?
11. **Per PT atau gabungan PT?** Ambang omzet/revenue, denda, dan insentif dihitung per sales **per PT** (seperti mesin dan
    gaji sekarang) atau dijumlah lintas PT? Bila gabungan, potongan 500 rb dibebankan ke PT mana?
12. **Trip tahunan:** hanya penanda/laporan, atau dicatat sebagai biaya/natura di gaji?

**Lembar (C)**
13. **Pengecualian toko vs tabel (A):** angka toko (mis. 75/400) **menggantikan** tabel margin, atau dipakai sebagai batas
    atas (yang lebih kecil)?
14. **Keadaan berlaku sekarang:** catatan "Per Nov 2025 semua jadi 75/400" bertabrakan dengan catatan sesudahnya ("per omset
    Maret 2026 normal 150/600") dan sebelumnya ("EGI per Okt 2025 150/600").
    * Mohon satu tabel bersih per toko × sales × yard/kg yang berlaku mulai tanggal X di ERP.
    * Arti baris merah (FAVORI/FAVOR)?
    * Nama kembar (LEIA, MASCOT, BETTINA): mana yang berlaku?
15. **"Per omset Maret 2026":** perubahan berlaku untuk **pesanan yang dibuat** sejak tanggal itu (cara sistem sekarang),
    atau untuk **omzet/bayar bulan** itu?
16. **Kasus harga khusus ("ACC Ko Stefan"):** wajib persetujuan di sistem (siapa penyetujunya)? Berlaku per artikel (semua
    warna) atau per varian? Batas waktunya kapan?
17. **"Sales luar":** artinya agen/freelance (bukan karyawan), sales luar kota, atau yang lain? "Harganya 750" = komisi
    Rp 750/yard? Untuk kg berapa? Siapa saja sales luar?
18. **Bahan jual rugi:** komisinya berapa? Mohon kirim isi lembar "BAHAN YG JUAL RUGI" dan "HARGA BAHAN YG JUAL RUGI 2026".
19. **Mulai kapan dan untuk pesanan mana?** Hanya pesanan dibuat sesudah tanggal rilis (sesuai keputusan 2.a), atau pesanan
    terbuka yang dibuat sebelumnya ikut aturan baru?

## 6. Vonis

**Bisa dengan menyesuaikan sistem KA, tanpa membangun ulang.** Yang dipakai ulang apa adanya: rumus per baris, satuan
dasar yard/kg, potret aturan per baris, pengakuan saat uang masuk, rincian per faktor, simulasi, Excel, akrual dan gaji,
saldo potongan BTP-5, Capaian.

| Paket | Isi | Ukuran |
|---|---|---|
| P0 | Isi tarif kategori 150/600; atur batas margin; mode `auto_and_sheet` bila insentif bulanan dibuat manual dulu (pemilik, H5) | S, tanpa kode |
| P1 | Basis harga baru "selisih dari harga beli" + pita Rp bertarif tetap per kategori (#2–#4, #15) | M |
| P2 | Tingkat tarif pelanggan (+sales, +motif, bertanggal) + komisi pada persetujuan harga khusus (#10–#12) | L (+M) |
| P3 | Lapisan bulanan: komisi tambahan per omzet lini, insentif bulanan, denda, pembebas 10 toko baru, penanda trip (#5–#9) | M–L |
| P4 | Jenis sales dalam/luar + set tarif per jenis (#13) | M |

Bandingan dengan KA (11 unit, 30 commit): P1 kira-kira setara KA-1+KA-3 dan P2 setara KA-2+KA-4+KA-8. Total perkiraan
**sekitar 60–80% ukuran paket KA**. Semua nilai ambang/nominal wajib berupa kunci Pusat Pengaturan, bukan konstanta
(`docs/blueprint/02_STANDAR.md` §2).

**Risiko**
* **Bulan lalu beku.** Jenjang capaian dibekukan saat akrual (`commission_rules.py:816`). Bulan final dibaca dari jurnal
  (rancangan BTP §7 butir 13). Lapisan bulanan baru (P3) harus ikut dibekukan, kalau tidak, bulan lalu bisa berubah
  mundur. Mengoreksi bulan yang sudah diakru tidak punya jalur aplikasi (hasil §6 butir 3).
* **Potret di pesanan lama.**
  * Pesanan yang sudah ada memegang potret v1 (`commission_rules.py:226`). Aturan baru hanya berlaku untuk pesanan baru,
    kecuali pemilik memutuskan potret ulang. Itu melanggar keputusan 2.a dan menulis data nyata → STOP & ASK.
  * Mesin harus memperlakukan potret v1 persis seperti sekarang (anti-tujuan "PT yang tidak disentuh tidak berubah",
    dibuktikan ulang seperti hasil §7.2 dan H4).
* **Harga beli rapuh** (bagian 3): `unit_cost` 0 → jenjang dihitung dari WAC kini dan bisa bergeser. Biaya roll 0
  (IV-07), landed cost, dan harga internal antar-PT. Sebaiknya P1 mewajibkan biaya potret dan punya aturan "biaya tidak
  diketahui".
* **H1 dan denda lewat pengali.** Bila "hangus" dibuat dengan pengali capaian ×0, koreksi BTP-5 di bulan itu ikut ×0
  (`sales_force_service.py:661-663`), jadi potongan sales hilang. Denda harus berupa langkah sendiri (P3), bukan pengali.
  H1 tetap harus ditinjau sebelum pengali capaian dinyalakan.
* **Galat ditelan.** P3 bergantung pada Capaian. Galat di jalur gaji menjadi komisi 0 tanpa pesan
  (`hr_payroll_service.py:360-361`).
* **Atribusi.** Pesanan tanpa `sales_team` mengikuti pemegang pelanggan **saat ini** (`sales_force_service.py:595-601`,
  `:623`). Pemindahan toko ("EGI per Okt 2025") bisa memindahkan komisi pesanan lama.
* **Data nyata dan sakelar PT (H5).** Tarif, pita, mode gaji, dan impor tabel toko dari Excel pemilik untuk PT nyata
  diisi pemilik atau dengan izin eksplisit (`docs/blueprint/00_ATURAN_EKSEKUSI.md` §6).
* **Kategori dan satuan data nyata.** Pastikan semua produk woven ber-`base_unit` yard (bawaan kode "meter",
  `sales_orders.py:377`) dan kategori di data nyata memang Woven/Knitting/Printing. Kalau tidak, tarif per yard salah satuan.

## 7. Usulan urutan

P0 (segera, tanpa kode) → jawab pertanyaan 1–5 dan 13–14 → P1 → P2 → jawab 6–12 → P3 → P4.
Tiap paket mengikuti putaran blueprint: rancangan singkat disetujui pemilik, uji terarah, pembanding mesin lama vs baru
di data acuan, gate sekali per gelombang.
