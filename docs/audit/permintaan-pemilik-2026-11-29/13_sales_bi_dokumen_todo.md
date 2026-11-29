# Penelusuran N1–N5 — capaian sales, tampilan milik sendiri, dokumen, margin BI, daftar tugas (29 Nov 2026)

Hanya riset, tidak ada kode yang diubah. Kode dibaca di `HEAD` `e116d76`. Setiap butir dicek ulang di `HEAD` sebelum
diperbaiki (aturan `AGENTS.md`).

Dasar mengikat: `docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md`.
- Jawaban G (`:28-70`) dan jawaban atas M (`:409-427`).
- Tiga prinsip pemilik (`:72-125`): wewenang hanya dari izin; setiap nilai bisnis adalah pengaturan bertanggal berlaku;
  setiap rancangan memuat peta dampak.
- Kebutuhan N1–N5 (`:429-439`).

Konteks komisi: `03_komisi_final.md`, `11_peta_dampak_komisi.md`. Urutan induk: `00_RINGKASAN_GAP.md` §(d).
Singkatan: **KB-0…KB-5** = paket komisi di `11` §5; **D-xx** = butir peta dampak `11`; **DP-xx** = temuan `10`.

## 0. Ringkasan

| N | Temuan kunci | Ukuran |
|---|---|---|
| N1 | Kartu "Capaian & Insentif Saya" sudah ada, tetapi hanya per bulan. Estimasi komisinya memakai mesin lama, yaitu per satuan **saat dibayar** dan diproyeksikan linear. Aturan baru belum dihitung: per satuan dari SO bulan berjalan (M26), tambahan omzet per kelompok, insentif revenue, penalti, dan porsi co-sales. Satu layar HP menampilkan dua angka "capaian" yang berbeda. | M (bagian KB-2) |
| N2 | Daftar pesanan, Keep & Pending, retur, dan dasbor HP sudah berpagar "milik sendiri" (`sales_ownership`). Tetapi Meja Saya sales, daftar tagih, KPI, dan umur piutang memakai **definisi pemilik yang lain**: co-sales hilang, dan pesanan lama ikut PIC baru. Daftar retur dan pesanan mengabaikan parameter urut. Tidak ada tampilan "outstanding SO saya". | M |
| N3 | **Tidak semua dokumen** bisa diatur. Editor (Desainer PDF) hanya mencakup 27 jenis di `DOC_REGISTRY`. 21 jenis dokumen bernomor tidak terdaftar, termasuk kas/bank, PD/LPJ, nota kredit, denda, dan SJ per pengiriman. Delapan cetakan memakai mesin lain. Mesin lama `document_templates` masih hidup. | M (inventaris), L (penuh) |
| N4 | Margin per produk, kategori, dan pelanggan sudah ada di tiga tempat dengan **tiga dasar biaya berbeda**. Belum ada telusur pelanggan → kategori → SKU dan belum ada definisi "rata-rata". Tanya KN menghitung biaya 0 sebagai margin 100%. | M |
| N5 | Belum ada entitas "tugas". Yang ada antrean Meja Saya (dari kode per kategori peran), "Giliran saya" (notifikasi), janji bayar, dan pengingat Tanya KN (juga notifikasi). Pembahasan sebelumnya ada untuk HP gudang ("Tugas saya") dan rutinitas harian Finance. | L |

## 1. N1 — Capaian sales, meter terhadap target, estimasi komisi aturan baru

### 1.1 Keadaan sekarang

**Target.**
- Target per (PT, sales, jenis periode, periode). Target triwulan dan tahun adalah angka tersendiri, bukan jumlah target
  bulanan (`backend/services/incentive_targets.py:1-6`).
- Daftar sales ditentukan `sales_roster` (`:79`); jenis periode komponen `month/quarter/year/free` (`:35`).
- Isi target hanya Rupiah omzet dan pencairan (`target_sales`, `target_collection`; `incentive_me.py:28`). Belum ada target
  per kelompok woven/knitting.

**Capaian (KM-T2).**
- Mendukung bulan, triwulan, tahun, dan rentang (`backend/services/incentive_achievement.py:45`).
- Pencairan hanya `kas`/`deposit`/`titipan_bank` (`:57`).
- Arti angka mengikuti versi definisi PT yang bertanggal (`backend/services/incentive_definitions.py:1-9`). Dasar omzet
  bawaannya `terkirim` (`backend/config_catalog_insentif.py:15`), sedangkan G10 meminta "nilai SO saat dibuat".

**Kartu sales `GET /incentive/me`.**
- Cukup login, dan sales tidak bisa meminta angka orang lain (`backend/routers/incentive.py:85-88`).
- Periode dipaksa **bulan** (`backend/services/incentive_me.py:39-45`), jadi tidak ada kartu tahunan untuk sales.
- Isinya:
  - capaian (target, omzet, % omzet, uang masuk, % pencairan, realisasi harga; `:48-64`);
  - lembar insentif yang sudah disahkan (`:74-86`);
  - komisi otomatis mesin lama dengan **proyeksi linear** `total / hari × jumlah hari` (`:103-118`).
- Rincian untuk sales memakai daftar putih kunci, tanpa margin dan HPP (`:89-92`; KA-10).

**Mesin komisi.**
- Strategi `per_sku` (`backend/services/sales_force_service.py:201-217`).
- Atribusi dari `sales_team` × `split_pct`; SO tanpa tim memakai pemegang pelanggan **saat ini** (`:595-627`).
- Komisi per satuan = fraksi **terbayar** dalam periode (`:633-641`), tidak dihitung dari SO yang dibuat bulan itu.
- Riwayat bisa per tahun (`:767-780`, `:63-70`).

**KPI dan papan peringkat.**
- `sales_kpi` memakai pelanggan `assigned_sales_id`, tanpa co-sales dan tanpa split (`sales_force_service.py:100-122`).
- Peringkat saya (`backend/routers/crm.py:439-446`) dan komisi (`:462-466`) dijaga `_kpi_scope` + `boleh_lihat_komisi_sales`
  (`crm.py:394-413`, `sales_force_service.py:220-230`).

**Layar.**
- HP: `MyIncentiveCard` + "Peringkat saya" + `KomisiOtomatis` (`frontend/src/features/sales/mobile/MobileCollectionTargets.jsx:160-182`).
  `KomisiOtomatis` punya **bilah meter** "Pencapaian target penagihan" dari `achievement_pct` KPI (`:205-214`), sedangkan
  kartu di atasnya menulis capaian KM-T2 sebagai teks "Rp X dari target Rp Y (Z %)"
  (`frontend/src/features/incentive/MyIncentiveCard.jsx:77-89`). **Dua angka capaian dari dua mesin** di satu layar (D-05).
- Desktop: kartu "Komisi MTD", "Proyeksi Bulan", "Capaian Target Penagihan", "Penjualan MTD"
  (`frontend/src/features/home/SalesHome.jsx:120-129`) + `MyIncentiveCard` (`:133`). Proyeksinya linear
  (`backend/services/home_service.py:73`).

### 1.2 Gap terhadap aturan baru (jawaban G11, G12, G14, M2, M26, M29)

| # | Aturan baru | Yang ada | Gap |
|---|---|---|---|
| 1 | Komisi per yard/kg dari **SO yang dibuat bulan berjalan** (M26) | Komisi per satuan diakui saat dibayar (`sales_force_service.py:633-641`) | Dasar waktu berbeda. Estimasi = Σ qty SO bulan ini × tarif jenjang selisih (KB-1) |
| 2 | Komisi tambahan per **omzet bulanan per kelompok** woven/knitting (G11) | Tidak ada kelompok; Capaian bisa disaring per kategori atau lini | Meter per kelompok terhadap ambang (1,5 M / 2 M), pengaturan bertanggal (`00` c3-11) |
| 3 | Insentif bulanan dari **revenue = bayaran masuk bulan ini**, termasuk pesanan lama (M26) | Uang masuk Capaian (`incentive_achievement.py:57`); jenis uang belum final (M28 menunggu) | Meter revenue terhadap jenjang insentif; jenis uang = satu pengaturan (D-26) |
| 4 | Penalti: revenue < 300 jt hangus; 300–800 jt potong Rp500 rb; tidak dibawa ke bulan berikutnya (G12) | Tidak ada (`03_komisi_final.md:190`) | Peringatan risiko di kartu ("kurang Rp X agar tidak hangus") |
| 5 | Co-sales: komisi mengikuti potret saat SO dibuat (M2); porsi bulanan menunggu M30 | Mesin memakai split, KPI tidak (D-05) | Kartu memisahkan "milik sendiri" dan "porsi bersama" |
| 6 | Per sales per PT (G14) | Mesin per PT; KPI bisa "all" | Kartu per PT; "Semua PT" = Σ hasil per PT (D-34) |
| 7 | Tahunan (trip, G15 = laporan pencapaian) | Capaian tahun hanya untuk pemegang `incentive.view` (`routers/incentive.py:244`) | Kartu tahunan sales + meter jenjang trip 15/20/35 M (`03_komisi_final.md:192`) |
| 8 | Estimasi yang jujur | Proyeksi linear (`incentive_me.py:115`, `home_service.py:73`) | Lapisan bertingkat tidak linear. Tampilkan "bila bulan ditutup hari ini" (hitungan pembekuan yang sama) + jarak ke jenjang berikutnya, bukan ekstrapolasi |
| 9 | Retur/batal memotong komisi di bulan kejadian (M29) | BTP-5 baris koreksi (`incentive_me.py:93-94`) | Baris koreksi dan potongan tampil di kartu sebagai komponen sendiri |

### 1.3 Peta dampak N1

| Fitur / data | Status | Perubahan | Uji |
|---|---|---|---|
| Mesin komisi lapisan bulanan (KB-2) | ikut berubah | Satu fungsi "hasil bulan" dipakai untuk estimasi berjalan dan pembekuan | Σ estimasi hari terakhir = hasil beku |
| Capaian KM-T2 + pengaturan definisi | ikut berubah | Dasar omzet "pesanan" untuk komisi tambahan; jenis uang M28 | Rekonsiliasi Capaian ↔ slip (D-38) |
| `/incentive/me`, `MyIncentiveCard` | ikut berubah | Periode `year`; komponen per lapisan; meter | Uji kartu sales tanpa harga beli |
| `/sales/commission`, `KomisiOtomatis`, `home_service` | ikut berubah | Satu angka capaian (D-05, D-36) | HP = desktop = slip |
| Peringkat / peringkat saya | ikut berubah | Omzet berporsi (D-37) | SO 50/50 |
| Rincian KA-10 | ikut berubah | Kode baris jenjang tanpa angka harga beli (D-35) | Sales melihat "Jenjang 2 · 100/yd" |
| Visibilitas nominal (M40b) | cukup diverifikasi | Komisi sendiri terlihat; komisi rekan tidak | Akun co-sales |
| Target (`sales_targets`) | cukup diverifikasi | Bila pemilik ingin target per kelompok, kolom target bertambah | — |
| Notifikasi | ikut berubah (opsional) | Peringatan "di bawah ambang penalti" per pengaturan tanggal | Jadwal |
| Gaji / slip | tidak terdampak oleh kartu | Kartu hanya membaca | — |

### 1.4 Usul
1. Tidak membangun mesin kedua. KB-2 menyediakan satu fungsi `hasil_bulan(sales, PT, periode, sampai_tanggal)`. Pembekuan
   memanggilnya di akhir bulan, kartu memanggilnya setiap hari.
2. Kartu "Capaian & Estimasi Saya", dengan pilihan Bulan / Tahun:
   - meter omzet per kelompok terhadap ambang;
   - meter revenue terhadap jenjang insentif dan batas penalti;
   - meter target manajer (bila diisi);
   - komponen komisi per baris (penjualan, tambahan, insentif, penalti, koreksi);
   - porsi co-sales.

   Semua ambang dibaca dari kunci bertanggal, bukan konstanta.
3. Izin: cukup login untuk angka sendiri (pola `LOGIN_ONLY` sekarang). Melihat sales lain memakai `order.view_sales_kpi`
   atau cakupan tim. Angka harga beli dan selisih memakai izin nominal `harga_pokok` / `incentive.view_margin`.
4. Pengaturan baru (lingkup PT, bertanggal):
   - `komisi.kelompok_omzet`;
   - `komisi.ambang_tambahan`;
   - `komisi.jenjang_insentif`;
   - `komisi.penalti`;
   - `komisi.jenjang_tahunan` (trip);
   - `komisi.tampil_estimasi` (hari ini / proyeksi).

**Ukuran:** M, dikerjakan di dalam KB-2 (D-36 "ikut berubah"). Persiapan S (kartu tahunan untuk data yang sudah ada + satu
angka capaian) bisa masuk KB-0.

### 1.5 Pertanyaan pemilik (N1)
- **N1-Q1** Meter "terhadap target" berarti target yang diisi manajer (`sales_targets`), ambang aturan komisi, atau
  keduanya? Usul: keduanya, ambang di atas.
- **N1-Q2** Estimasi ditampilkan sebagai "bila bulan ditutup hari ini" (pasti, tanpa tebakan) atau proyeksi akhir bulan?
  Usul: yang pertama + jarak ke jenjang berikutnya.
- **N1-Q3** Tahunan = Januari–Desember? Jenjang trip dihitung dari omzet atau revenue, per PT atau gabungan?
- **N1-Q4** Perlu target per kelompok woven/knitting per sales, atau cukup ambang aturan yang sama untuk semua?
- **N1-Q5** M28 (jenis uang "pembayaran SO") dan M30 (porsi co-sales) harus dijawab dulu, karena keduanya mengubah angka meter.

## 2. N2 — Tampilan sales atas miliknya sendiri

### 2.1 Arti "keep/pending" di kode

| Istilah | Definisi kode | Sumber |
|---|---|---|
| **Keep** | SO terbuka yang **belum diverifikasi Admin Sales**. Batas umurnya pengaturan `sales.keep_max_age_days` (bawaan 0); lewat batas hanya diberi tanda. | `backend/services/sales_p04_service.py:3-5`, `:18`, `:166-172`; `backend/config_catalog_core.py:298` |
| **Pending** | Sisa backorder aktif per produk | `sales_p04_service.py:5-6`, `:150-165` |
| Dalam perjalanan | Roll berkomitmen yang masih dalam transfer | `:7-8`, `:178` |
| Menunggu ACC | `waiting_approval` + sub-status nilai, kredit, harga khusus, makloon | `backend/services/so_status.py:163-170` |
| Menunggu bayar | Penanda `pay_hold` (CBD/DP) di status `approved` | `backend/services/pay_hold_service.py:16-25`; `so_status.py:182` |
| Tahan kredit | `credit_hold` | `so_status.py:181` |
| Kedaluwarsa | Lewat `sales.batas_bayar_hari` | `backend/config_catalog_nilai.py:68-75` |

Layar Keep & Pending sudah ada sebagai tab sales (`frontend/src/config/hubTabs.js:21-24`; masih bergerbang nama peran,
temuan 06). Panelnya punya tiga tab dan pencarian sisi klien (`frontend/src/features/sales_admin/KeepPendingPanel.jsx:14-18`, `:33-36`).
Server memakai pagar milik sendiri (`backend/routers/sales_p04.py:15-23`).

### 2.2 Cakupan kepemilikan — satu pintu yang belum dipakai semua

- **Pintu baku** `sales_ownership.owner_clause`: pembuat, `sales_id`, **atau anggota `sales_team`**, jadi co-sales ikut
  (`backend/services/sales_ownership.py:59-77`).
  - Wajib untuk peran bercakupan bukan "semua", atau sukarela lewat `mine=true` (`:89-99`).
  - Detail dijaga IDOR (`:115-129`).
  - Cakupan `milik_sendiri` / `tim` / `semua` adalah sifat peran, bukan nama peran (`backend/services/data_scope.py:1-12`).

**Pemakai yang konsisten:**
- daftar dan ringkasan SO (`backend/routers/sales_orders_extra.py:168`, `:206`);
- Keep & Pending;
- dasbor HP (`backend/services/sales_order_dashboard.py:35-43`);
- retur (`backend/routers/sales_returns.py:35-45`);
- laporan (`backend/routers/reporting.py:93`, `:145`, `:191`, `:296`).

**Pemakai yang menyimpang:**

| Layar | Definisi pemilik | Akibat | Sumber |
|---|---|---|---|
| Meja Saya sales | `sales_id` atau `created_by` = id/email/**nama** | Co-sales tidak melihat SO bersama; pencocokan nama bisa salah orang (KN-E01 melarangnya) | `backend/services/role_desk_service.py:180-193` (`:182`) |
| Daftar tagih / pengingat | pelanggan `assigned_sales_id` + SO ber-`sales_id`; tanpa `sales_team` | Co-sales tidak melihat tagihan SO bersama; PIC baru melihat SO lama (DP-02/DP-03) | `backend/services/customer_service.py:404-426` |
| KPI "Belum Lunas", "Lewat Jatuh Tempo" | pelanggan `assigned_sales_id` | Angka piutang = pelanggan saya saat ini, bukan SO saya | `sales_force_service.py:102-136`; `SalesHome.jsx:127-128` |
| Umur piutang | `assigned_sales_id`; layar tertutup untuk sales | Sales tidak punya umur piutang sendiri | `backend/routers/ar_aging.py:25-38`, `:44-53`; `backend/services/ar_aging_service.py:148-149` |

Jawaban **M2**: "pesanan dan komisinya tetap mengikuti keadaan saat pesanan dibuat". Ini bertentangan dengan daftar tagih
dan umur piutang, yang mengikuti PIC saat ini. Siapa yang **menagih** belum dijawab eksplisit (lihat N2-Q2).

### 2.3 Saring & urut (UX)
- Daftar pesanan ber-halaman membaca parameter `sort`, tetapi **mengabaikannya** (`_sort`). Urutannya selalu `created_at`
  menurun (`sales_orders_extra.py:177-182`; pembaca `backend/pagination.py:29-48`). Daftar retur sama
  (`sales_returns.py:77-80`).
- Daftar retur tidak punya `mine` (`sales_returns.py:49-57`), jadi peran bercakupan "semua" tidak bisa meminta "retur saya".
- HP pesanan: chip saring Semua/Aktif/Selesai/Batal + cari nomor/pelanggan, tanpa urut, tanpa Keep/Pending/menunggu bayar
  (`frontend/src/features/sales/mobile/MobileOrders.jsx:26`, `:60-69`).
- HP retur: tanpa saring, cari, urut, maupun halaman (`frontend/src/features/sales/mobile/MobileSalesNative.jsx:29-70`).
- Tidak ada tampilan **"outstanding SO saya"** (sisa per SO milik saya, termasuk co-sales) dan **"outstanding pelanggan
  saya"** dalam satu daftar yang bisa diurut menurut umur atau nilai.

### 2.4 Peta dampak N2

| Fitur | Status | Perubahan |
|---|---|---|
| `sales_ownership` | ikut berubah | Satu-satunya definisi; ditambah aturan "penanggung jawab tagih" (pengaturan per PT, DP-02) |
| Meja Saya sales | ikut berubah | Memakai `owner_clause`; antrean baru: Keep, menunggu bayar, retur saya, tagihan saya |
| Daftar tagih, pengingat, Lapor Bayar | ikut berubah | Aturan tagih yang sama; co-sales "diberi tahu" bila dipilih (DP-03) |
| KPI / beranda / HP | ikut berubah | Piutang "SO saya" dan "pelanggan saya" dipisah, dengan label |
| Umur piutang | ikut berubah | Varian milik sendiri: izin baca piutang sendiri, bukan `accounting.view` |
| Kartu pelanggan (RK1) | cukup diverifikasi | Saringan Pesanan memakai aturan yang sama (DP-02) |
| Notifikasi bayar, H-1 | ikut berubah | Penerima mengikuti aturan tagih (`10` DP-02) |
| Visibilitas nominal | ikut berubah | Sisa dan total memakai redaktor (M36d) |
| Komisi | tidak terdampak | Atribusi komisi tetap potret (M2) |

### 2.5 Usul
1. **"Penjualan Saya"** sebagai satu layar dengan tab, di menu Penjualan yang sudah ada (bukan halaman baru di luar hub):
   - Pesanan;
   - Status (Keep / Menunggu ACC / Menunggu bayar / Pending stok / Dikirim sebagian);
   - Retur;
   - Outstanding (per SO | per pelanggan).

   Versi HP memakai komponen yang sama.
2. Server: satu kueri "milik saya" (`owner_clause`) + aturan tagih. Saring status memakai `so_status` sub-status, bukan daftar
   status tertanam. Parameter `sort` dibaca dari daftar putih kolom (tanggal, nilai, umur, pelanggan).
3. Izin: pintu = izin yang sudah ada (`order.view`, `sales_return.view`). Pagar = cakupan data peran. Tidak ada cek nama peran.
4. Pengaturan: `sales.penanggung_jawab_tagih` (ikut sales pesanan / ikut PIC saat ini), `sales.co_sales_ikut_tagih`, dan batas
   Keep yang sudah ada.

**Ukuran:** M (S untuk perbaikan urut + Meja Saya memakai `owner_clause`).

### 2.6 Pertanyaan pemilik (N2)
- **N2-Q1** "Keep/pending" yang Bapak maksud: Keep = SO belum diverifikasi Admin Sales dan Pending = menunggu stok (arti
  sistem sekarang), atau "keep" = barang yang ditahan untuk pelanggan (reservasi) sampai dibayar?
- **N2-Q2** Sesudah M2: tagihan SO lama milik Ani (pelanggan pindah ke Budi) muncul di daftar tagih siapa? Co-sales melihat
  sisa tagihan SO bersama?
- **N2-Q3** Sales melihat umur piutang pelanggannya sendiri dalam Rupiah (M40b = ya)? Kepala tim melihat milik anggotanya
  (cakupan "tim")?

## 3. N3 — Apakah semua dokumen bisa diatur lewat editor dokumen?

### 3.1 Editor yang ada
- **Desainer PDF** (`pdf_templates`):
  - konfigurasi berlapis: bawaan kode → `__default__` → per jenis (`backend/services/pdf_service.py:21-52`);
  - lapisan per PT hanya untuk naskah, tempat-tanggal, tanda tangan, dan tanda air (`:73-76`);
  - token naskah: 14 token generik, misalnya nomor, tanggal, pihak, total, terbilang, rekening bank (`:56-66`);
  - yang bisa diatur: bagian dokumen hidup/mati, gaya tabel, kop, slot tanda tangan, field tambahan statis, dan
    sembunyikan baris meta (`:24-52`).
  - **Kolom dan isi baris tidak bisa diatur**: angkanya milik resolver.
  - Daftar jenis = `DOC_REGISTRY` (`:317-331`). Jenis di luar registri ditolak 404 (`backend/routers/pdf.py:230-232`).
- **Mesin lama `document_templates`** ("Kop & tata letak dasar"): header, footer, kolom, logo, khusus pesanan
  (`backend/routers/documents.py:209-245`). Dua mesin untuk satu kebutuhan (`docs/audit/konfigurasi-peran-2026-11-13/lampiran/C_konfigurasi_perusahaan.md:344`).

### 3.2 Inventaris

**Terdaftar dan bisa diedit (27, `backend/services/pdf_resolvers.py:1464-1497`):**
- Penjualan: SO, penawaran, pesanan khusus, faktur komersial, faktur pajak, kwitansi, nota retur jual.
- Pembelian: PO, PR, RFQ, tagihan pemasok, kontrabon, nota retur beli, landed cost, retur/kredit antar-PT.
- Makloon: SPK makloon, SJ kirim bahan makloon.
- Gudang: SJ transfer, stock opname, daftar ambil, daftar kemasan, SJ pengiriman, put-away, bukti terima per PO, GRN.
- Lain: SPK sampel R&D, SPK inspeksi.

**Dokumen bernomor yang tidak terdaftar (21 dari 39 jenis di `backend/services/doc_refs_service.py:132`; peta PDF `:412`):**

| Kelompok | Jenis tanpa template | Catatan |
|---|---|---|
| Kas & bank | transaksi kas/bank, Pindah Dana, pengajuan kas keluar, opname kas, PD, LPJ | Inilah "BKK/BKM" (N13). Sekarang tidak ada cetakan sama sekali |
| Piutang | nota kredit/debit, rencana pembayaran, nota denda, amandemen dokumen | Nota kredit dan denda dikirim ke pelanggan |
| Pengiriman | `shipment` (SJ **per pengiriman**) | SJ dan daftar kemasan dicetak **per SO**: semua pindaian SO digabung, nomor SJ diambil dari pengiriman pertama (`pdf_resolvers.py:895-907`, `:932-947`). Inilah inti N16 |
| Lain | kontrak pemasok, kasus keuangan, permintaan desain, perbaikan/celup ulang, spesifikasi R&D, aset tetap, jurnal, penggajian | Jurnal dan voucher aset biasanya dicetak auditor |

**Cetakan di luar editor (mesin atau gaya sendiri):**
- rekening koran pelanggan: gaya `__default__` saja (`backend/services/customer_statement_service.py:309-315`);
- jejak dokumen: `__default__` (`backend/services/trace_print_service.py:66-72`);
- slip gaji: reportlab, tata letak di kode (`backend/services/hr_payroll_pdf.py:11-14`, `:108`);
- kalender pemasaran (`backend/routers/marketing.py:400-417`);
- kartu warna (`backend/services/color_card_pdf.py:9`);
- label RFID: ZPL, editornya sendiri (`backend/services/rfid_label_template.py:1-8`);
- manifest dan rencana trip: `window.print()` dari layar (`frontend/src/features/logistics/ManifestPanel.jsx:27`,
  `TripPlannerPanel.jsx:78`);
- lembar inspeksi (`frontend/src/features/inspections/InspectSheetGrid.jsx:104`).

**Tidak ada sebagai dokumen:**
- **Proforma**. Faktur komersial dicetak dari SO, nomornya `SO-` diganti `INV-` (`pdf_resolvers.py:1204`), bukan dari
  deret nomor.
- **BKK/BKM** (N13).

### 3.3 Gap lain
- Token naskah tidak per jenis dokumen, jadi tidak ada `{{jatuh_tempo}}`, `{{no_sj}}`, `{{ekspedisi}}`. Token `{{grand_total}}`
  bisa membuka harga untuk pengguna tersamar (M37 belum diputus).
- Lapisan PT tidak bisa mengubah tata letak. Ini disengaja (KP-T6), tetapi perlu konfirmasi bila PT ingin kop atau kolom berbeda.

### 3.4 Peta dampak N3

| Fitur | Status | Perubahan |
|---|---|---|
| `DOC_REGISTRY` + resolver | ikut berubah | Jenis baru terdaftar sejak lahir (BKK/BKM N13, SJ per pengiriman N16, nota kredit, denda) |
| Desainer PDF | ikut berubah | Daftar jenis dari registri; token per jenis |
| Mesin lama `document_templates` | ikut berubah | Dipensiunkan atau dipetakan ke Desainer |
| Pusat Dokumen, Jejak (`_PDF_OF`) | ikut berubah | Tombol cetak muncul untuk jenis baru |
| Visibilitas nominal (M37) | ikut berubah | Cetak memakai redaktor; token uang menghormati kelompok |
| Penomoran dokumen | cukup diverifikasi | Faktur, proforma, BKK/BKM memakai deret nomor per PT |
| e-sign, kirim WA | cukup diverifikasi | Bendera `esignable` per jenis baru |

### 3.5 Usul
1. Satu mesin: `DOC_REGISTRY` menjadi satu-satunya daftar jenis cetak. Cetakan di luar editor dipindah bertahap: rekening
   koran dan jejak cukup didaftarkan; slip gaji ditulis ulang ke HTML.
2. Uji penjaga: setiap jenis di `doc_refs_service.DOC_TYPES` harus punya jenis PDF atau tanda "tidak dicetak" yang tertulis.
3. Token per jenis dari resolver (`tokens()` per jenis), divalidasi saat simpan.
4. Izin tetap `pdf_template.view/manage` dan `document.print`.

**Ukuran:** inventaris + penjaga S; pendaftaran jenis kas/piutang M; penyatuan mesin lama dan slip gaji L.

### 3.6 Pertanyaan pemilik (N3)
- **N3-Q1** "Bisa diedit" cukup sampai naskah, kop, tanda tangan, dan bagian hidup/mati (seperti sekarang), atau Bapak juga
  ingin mengatur **kolom** tabel (tambah/hapus/urut kolom per jenis dokumen)?
- **N3-Q2** Perlu dokumen **Proforma** sendiri (bernomor, sebelum faktur)? Faktur bernomor sendiri atau tetap mengikuti
  nomor SO?
- **N3-Q3** Dokumen mana yang wajib dicetak dulu: BKK/BKM, nota kredit, nota denda, SJ per pengiriman, slip gaji?

## 4. N4 — Margin rata-rata per pelanggan, kategori, SKU (BI & Analytics)

### 4.1 Yang ada (tiga tempat, tiga dasar biaya)

| Tempat | Dimensi | Dasar biaya | Izin | Sumber |
|---|---|---|---|---|
| **Profitabilitas & Margin** (Akuntansi › Laporan) | produk, kategori, pelanggan, sales, PT + bulanan; realisasi (terkirim) vs estimasi (pesanan) | Potret biaya roll saat kirim; bila tidak lengkap → **WAC hari ini** → `unit_cost` SO; nota kredit mengurangi | `accounting.view`; kolom HPP: `COST_SAFE_ROLES` | `backend/services/profitability_service.py:1-13`, `:31`, `:160-169`, `:208-215`; `backend/routers/finance_analytics.py:30-46` |
| **Capaian** (Insentif) | sales, pelanggan, kategori, sumber harga | Fakta kiriman; baris tanpa biaya **dikeluarkan** dari margin | `incentive.view` + `incentive.view_margin` | `incentive_achievement.py:508-526`; `routers/incentive.py:258` |
| **Tanya KN** (mesin analitik) | hingga 3 dimensi, misalnya pelanggan × kategori | `unit_cost` potret saat SO dibuat; biaya tak diketahui = 0 → **margin 100%** | `ai.view` + `ai.view_margin` | `backend/services/analytics_catalog.py:12`, `:58`, `:90-93`; `backend/services/analytics_engine.py:150-162`; `backend/services/analytics_facts.py:12`, `:140` |

**Potret `unit_cost` di SO:** WAC saat itu → `harga_pokok` master → **0 bila galat atau keduanya kosong**
(`backend/routers/sales_orders.py:386-395`).

**Layar Profitabilitas:**
- memilih satu dimensi (`frontend/src/features/finance/ProfitabilityView.jsx:40-42`, `:78`, `:210`);
- **tidak bisa ditelusuri** pelanggan → kategori → SKU;
- endpoint tidak menerima saringan pelanggan (`finance_analytics.py:31-36`).

Hub Analitik hanya berisi Ringkasan, BI SDM, dan Analitik Stok (`frontend/src/config/hubTabs.js:258-264`). Margin ada di
Akuntansi, bukan di "BI & Analytics" seperti yang Bapak sebut.

### 4.2 Risiko mutu data
1. **Biaya 0 = margin penuh** di Tanya KN (`analytics_engine.py:161-162`), sedangkan Capaian mengecualikan baris yang sama.
   Kedua layar memberi angka berbeda untuk pelanggan yang sama.
2. **WAC hari ini untuk periode lalu** bila potret roll tidak lengkap (`profitability_service.py:213-214`), sehingga margin
   bulan lalu bergeser bila dibuka ulang.
3. HPP sistem memuat ongkos dan **harga internal antar-PT** (catatan G1). Margin per PT ≠ margin grup.
4. Ada tiga definisi "biaya": potret SO, potret roll saat kirim, WAC. Ditambah satu lagi untuk komisi (harga beli G1:
   daftar harga beli rata-rata lalu HPP nyata).
5. Retur: Profitabilitas mengurangi nota kredit (`profitability_service.py:10-13`); Tanya KN tidak memakai nota kredit di
   metrik margin (`analytics_catalog.py:90-93`).
6. Satuan campuran (yard/kg): margin per satuan tidak boleh dijumlah lintas satuan (`analytics_catalog.py:84`).

### 4.3 Visibilitas
- Kolom HPP dibuang oleh `strip_cost_fields`, menurut keanggotaan peran di `COST_SAFE_ROLES`. Himpunan itu diturunkan dari
  izin `costing.view`, tetapi pemeriksaannya per id peran (`backend/core_utils.py:411-436`). Ekspor memeriksa
  `role in COST_SAFE_ROLES` (`finance_analytics.py:66`).
- Audit 07 mengusulkan kelompok `nominal.harga_pokok`, dengan `ai.view_margin` dan `incentive.view_margin` menjadi "izin
  sendiri + harga pokok" (`07_visibilitas_nominal.md:245`, `:261-264`; M41b).

### 4.4 Peta dampak N4

| Fitur | Status | Perubahan |
|---|---|---|
| `fact_sales_lines` | ikut berubah | Penanda `biaya_diketahui`; margin hanya atas baris berbiaya + cakupan % |
| Profitabilitas | ikut berubah | Telusur (pelanggan → kategori → SKU), saringan pelanggan, potret biaya beku per periode |
| Tanya KN | ikut berubah | Definisi margin sama dengan layar |
| Capaian (margin insentif) | cukup diverifikasi | Sudah mengecualikan baris tanpa biaya |
| Visibilitas nominal | ikut berubah | Kolom margin di kelompok `harga_pokok` |
| Komisi (harga beli G1) | cukup diverifikasi | Laporan menyebut dasar biaya yang dipakai; tidak dicampur |
| Konsolidasi antar-PT | ikut berubah (opsional) | Margin grup = eliminasi harga internal (`interco_margin`) |

### 4.5 Usul
Satu laporan "Margin" di hub Analitik, dengan baris telusur:
- pelanggan → kategori → SKU, dan kebalikannya;
- kolom: penjualan bersih, HPP, laba kotor, margin %, margin Rp per yard/kg, cakupan biaya %, jumlah SO;
- dasar realisasi (terkirim) dengan pilihan estimasi;
- memakai `profitability_service` sebagai satu sumber, dan Tanya KN membaca fungsi yang sama.

Pengaturan:
- `laporan.margin_dasar_biaya` (potret kirim / WAC);
- `laporan.margin_rata_rata` (tertimbang / rata-rata baris);
- ambang peringatan cakupan biaya.

**Ukuran:** M.

### 4.6 Pertanyaan pemilik (N4)
- **N4-Q1** "Margin rata-rata" = tertimbang (Σ laba ÷ Σ penjualan), rata-rata per pesanan, atau Rp per yard/kg?
  Usul: tertimbang + Rp per satuan.
- **N4-Q2** Dasarnya barang terkirim (realisasi) atau nilai pesanan?
- **N4-Q3** Biaya = HPP rata-rata nyata (sistem) atau daftar harga beli (G1, dasar komisi)? Margin grup dengan harga antar-PT
  dieliminasi?
- **N4-Q4** Siapa boleh melihat (kelompok `harga_pokok`)? Sales tidak?

## 5. N5 — Daftar tugas per staf yang bisa dikonfigurasi

### 5.1 Yang pernah dibahas (dokumen)

| Sumber | Isi | Status |
|---|---|---|
| `docs/audit/2026-11-09-wms-rfid/B4-RISET-STANDAR-UI.md:573`, `:1004` (K-B4-09) | HP gudang: satu antrean "Tugas saya" lintas jenis tugas, urut prioritas/tenggat, tombol "Tugas berikutnya" | Dirancang untuk gudang (mockup `docs/audit/2026-11-09-wms-rfid/mockup/pusat-tugas-gudang.html`); daftar tugas HP ada di `backend/services/handheld_tasks.py` |
| `docs/pelatihan/2026-11-18_keuangan/KONTEKS_CHAT.md:147-152` | Rutinitas harian Finance: pagi Perlu Tindakan, sore rekonsiliasi, akhir bulan tutup buku | Hanya materi pelatihan, bukan fitur |
| `docs/finance/rencana-2026-11-13/06_PIUTANG_LANJUT.md:32` | Pengingat H-3/H-1/H/H+1 dan tindak lanjut manual | Notifikasi + janji bayar (`collection_followups`, `backend/indexes.py:310`) |
| `docs/finance/rencana-2026-11-13/08_ASISTEN_KEUANGAN.md:132` | Asisten: "buat pengingat" | Dibangun sebagai **notifikasi** `ai_followup` (`backend/services/ai_actions.py:273-292`) |
| DPT B10, F7, L6 | Daftar periksa tutup buku; tagihan/jurnal berulang lahir draf tiap bulan; pengingat tagihan otomatis | Antrean |
| `12_gap_meja_izin_visibilitas.md:260-267` (DP-02) | Satu registri antrean berizin yang bisa dirakit untuk peran apa pun | Usul, langkah 3e |

Tidak ditemukan catatan keputusan berjudul "to-do list". Kemungkinan pembahasan "sebelumnya" terjadi di percakapan (N5-Q1).

### 5.2 Yang ada di kode
- **Meja Saya**:
  - antrean dibuat kode per kategori peran (`backend/services/role_desk_service.py:12-16`, `:318-324`, termasuk cek literal
    `role == "admin"` di `:322`);
  - disaring izin per antrean (`:17-29`, `:327-331`);
  - bentuk antrean seragam: id, label, jumlah, nilai, umur tertua (`backend/services/work_desk_service.py:122-142`).
- **"Giliran saya"** = notifikasi `type: turn` yang belum dibaca (`role_desk_service.py:45-48`). Statusnya hanya
  dibaca/belum, tanpa tenggat dan tanpa selesai.
- **Penjadwal**: registri job dengan jadwal dan on/off yang bisa diubah (`backend/services/scheduler_service.py:10`, `:104`).
  **Ringkasan harian** WA (`backend/services/digest_service.py:1-20`).
- **Tindak lanjut berserak**:
  - janji bayar (`collection_followups`);
  - tanggal tindak lanjut prospek (`backend/routers/crm_omnichannel.py:60`);
  - kunjungan sales (`backend/routers/hr_tracking.py:116`).
- **Tidak ada koleksi tugas** (pencarian `user_tasks`/`todo`/`personal_tasks` di `backend/` nihil).

### 5.3 Gap
1. Tidak ada tugas manual: buat, tugaskan, tenggat, selesai, komentar, tautan dokumen.
2. Tidak ada tugas berulang atau daftar periksa: rutinitas harian/mingguan/bulanan per pemegang izin.
3. Antrean meja tidak bisa diatur pengguna (sembunyikan, urut, sematkan). Jenis meja masih dari kategori peran, bukan dari izin
   (06-D1, 12-DP-02).
4. Pengingat Tanya KN dan "Giliran" tidak bisa ditandai selesai atau ditunda.

### 5.4 Peta dampak N5

| Fitur | Status | Perubahan |
|---|---|---|
| Meja Saya (semua varian, desktop + HP) | ikut berubah | Lajur "Tugas" di atas antrean; antrean dari registri berizin (3e) |
| Notifikasi, push, WA ringkasan | ikut berubah | Tugas jatuh tempo masuk ringkasan; tidak menggandakan "Giliran" |
| Penjadwal | ikut berubah | Satu job "lahirkan tugas berulang" (pola F7) |
| Pusat Pengaturan › Peran | ikut berubah | Izin baru; target penugasan = pemegang izin di PT/lokasi |
| Cakupan data (`tim`) | cukup diverifikasi | Atasan melihat tugas anggota tim |
| Jejak dokumen | cukup diverifikasi | Tugas menaut dokumen lewat `doc_refs` |
| Tanya KN `collection_followup` | ikut berubah | Menghasilkan tugas, bukan notifikasi saja |
| Visibilitas nominal | ikut berubah | Judul tugas otomatis tidak memuat Rupiah mentah (M42b) |
| Audit | ikut berubah | Jejak buat/tugaskan/selesai |

### 5.5 Usul (bertahap, tanpa mesin aturan umum di tahap 1)
1. **Tugas manual**: koleksi `tasks` per PT. Isian: judul, catatan, tenggat, prioritas, penerima, tautan dokumen, status
   (terbuka/selesai/batal), komentar.
2. **Tugas berulang / daftar periksa**: templat dengan jadwal (harian, mingguan, bulanan, akhir bulan) dan target
   **pemegang izin X** di PT/lokasi, bukan nama peran. Lahir lewat penjadwal yang ada. Contohnya rutinitas Finance dan
   setor harian kasir (C6).
3. **Antrean sistem** tetap di Meja Saya dari registri berizin (3e). Pengguna boleh menyembunyikan, mengurutkan, dan
   menyematkan antrean. Preferensinya per pengguna, bukan pengaturan bisnis.
4. **Tahap 2 (opsional) aturan pemicu**: kondisi dari daftar terbatas yang sudah dihitung sistem (piutang lewat X hari,
   Keep lewat batas, penalti mengancam) → tugas. Ambangnya pengaturan bertanggal. Mesin aturan bebas tidak disarankan,
   karena sebagian besar kondisi sudah berupa antrean.
5. Izin:
   - `task.create` (untuk diri sendiri);
   - `task.assign` (orang lain dalam cakupan data);
   - `task.template.manage`;
   - `task.view_team`.

   Pengaturan: tenggat bawaan, jam pengingat, kanal (in-app/WA/push), dan hari kerja.

**Ukuran:** L (tahap 1 M: manual + berulang; tahap 2 M).

### 5.6 Pertanyaan pemilik (N5)
- **N5-Q1** Contoh tugas yang Bapak bayangkan, misalnya "telepon toko X tiap Senin", "setor kas tiap sore", "cek stok
  pajangan", "tutup buku tanggal 5"? Pembahasan "sebelumnya" ada di mana?
- **N5-Q2** Siapa boleh memberi tugas kepada siapa: atasan kepada tim (cakupan "tim"), atau pemegang izin kepada siapa saja?
- **N5-Q3** Tugas selesai cukup dicentang pelaksana, atau perlu diperiksa atasan? Tugas lewat tenggat diberitahukan ke atasan?
- **N5-Q4** Tahap 1 cukup tugas manual + berulang (tanpa aturan pemicu otomatis)?

## 6. Tabel gabungan

| N | Keadaan | Gap utama | Ikut berubah (inti) | Ukuran | Bergantung | Pertanyaan penahan |
|---|---|---|---|---|---|---|
| N1 | Kartu bulanan, mesin lama, proyeksi linear | Lapisan bulanan, dasar SO bulan berjalan, tahunan, satu angka capaian | Mesin KB-2, Capaian, `/incentive/me`, HP, beranda, peringkat, KA-10 | M | KB-0, KB-1, KB-2, M28, M30 | N1-Q1, N1-Q2 |
| N2 | Pagar milik sendiri di daftar SO/retur/Keep | Meja Saya, tagih, KPI, umur memakai definisi lain; urut diabaikan; tidak ada outstanding SO saya | `sales_ownership`, Meja Saya, tagih, KPI, umur, notifikasi | M | 2b (aturan tagih), 5 (nominal) | N2-Q1, N2-Q2 |
| N3 | 27 jenis bisa diatur | 21 jenis bernomor + 8 cetakan di luar editor; mesin ganda; tanpa proforma/BKK/BKM | Registri, Desainer, Pusat Dokumen, redaktor cetak | S → L | N13, N16, M37 | N3-Q1, N3-Q2 |
| N4 | Margin di 3 tempat, 3 dasar biaya | Telusur pelanggan → SKU, definisi rata-rata, biaya 0 | Fakta, Profitabilitas, Tanya KN, nominal | M | 5 (`harga_pokok`), G1 | N4-Q1, N4-Q3 |
| N5 | Meja dari kode + notifikasi | Entitas tugas, tugas berulang, preferensi meja | Meja Saya, notifikasi, penjadwal, peran | L | 3e (meja dari izin) | N5-Q1, N5-Q2 |

## 7. Pembagian paket dan tempatnya di urutan induk (`00_RINGKASAN_GAP.md` §(d))

| Paket | Isi | Ukuran | Masuk di langkah | Alasan |
|---|---|---|---|---|
| **N1-a** | Satu angka capaian (D-05) untuk HP, beranda, dan kartu; kartu tahunan dari data Capaian yang ada | S | **2b** (KB-0) | D-05 memang butir KB-0. Tidak menunggu aturan baru |
| **N1-b** | Kartu "Capaian & Estimasi Saya": meter per kelompok/revenue/penalti, komponen, co-sales | M | **13** (KB-1 + KB-2) | D-36 "ikut berubah"; satu fungsi hasil bulan dengan pembekuan |
| **N2-a** | Meja Saya sales memakai `owner_clause`; `sort` dibaca; `mine` untuk retur | S | **1** (perbaikan cepat) | Cacat kecil yang berjalan; tidak mengubah angka uang |
| **N2-b** | Layar "Penjualan Saya" (status, retur, outstanding SO/pelanggan) + aturan tagih di semua layar | M | sesudah **6** (Kartu Bagian 1) | Butuh aturan tagih (2b) dan redaktor (5); saringan sama dengan kartu |
| **N3-a** | Inventaris + uji penjaga registri ↔ `DOC_TYPES`; token per jenis | S | **8** (paket kecil) | Tidak menunggu keputusan; mencegah jenis baru lahir tanpa cetakan |
| **N3-b** | Jenis cetak baru: BKK/BKM (N13), SJ & muatan per pengiriman (N16), nota kredit, denda | M | bersama paket N13/N16 | Dokumen baru terdaftar sejak lahir |
| **N3-c** | Pensiun mesin lama `document_templates`; slip gaji dan rekening koran ke Desainer | L | **17** (sisa) | Tidak menahan paket uang |
| **N4** | Laporan Margin bertelusur + definisi biaya seragam | M | sesudah **16** (nominal `harga_pokok`) | Kolom margin langsung di kelompok yang benar; menunggu G1/N4-Q3 |
| **N5-1** | Tugas manual + berulang + preferensi meja | M | sesudah **3e** (sejajar 9–12) | Meja harus sudah dirakit dari izin |
| **N5-2** | Aturan pemicu terbatas | M | sesudah **14** | Memakai ambang dari komisi/showroom |

Syarat §(d) berlaku untuk semua paket di atas:
- memuat peta dampak (§1.3, §2.4, §3.4, §4.4, §5.4);
- izin, bukan nama peran;
- kunci baru mengikuti konvensi langkah 4;
- isian uang terdaftar di redaktor sesudah langkah 5.

## 8. Pertanyaan teratas untuk pemilik
1. **N2-Q1** Arti "keep/pending": SO belum diverifikasi + menunggu stok (sistem sekarang), atau barang ditahan untuk
   pelanggan sampai dibayar?
2. **N1-Q1/Q2** Meter terhadap target manajer, ambang komisi, atau keduanya? Estimasi "bila ditutup hari ini" atau proyeksi?
3. **N2-Q2** Sesudah M2: tagihan SO lama muncul di daftar tagih siapa, dan co-sales melihatnya?
4. **N4-Q1/Q3** "Rata-rata" tertimbang atau per satuan? Biaya = HPP nyata atau daftar harga beli G1?
5. **N3-Q1** Editor cukup naskah/kop/tanda tangan, atau juga kolom tabel? Perlu proforma?
6. **N5-Q1/Q2** Contoh tugas dan siapa memberi tugas kepada siapa; tahap 1 tanpa aturan otomatis?
