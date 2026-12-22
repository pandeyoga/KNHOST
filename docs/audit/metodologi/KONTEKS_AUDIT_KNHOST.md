# Konteks audit KNHOST (draf, menunggu prompt lanjutan pemilik)

**Status: konteks sedang dikumpulkan. Audit belum dimulai.** Pemilik (22 Des 2026) menyampaikan bahwa permintaannya
akan datang dalam lebih dari satu prompt. Berkas ini menampung apa yang sudah diterima, supaya tidak hilang bila
percakapan diringkas.

## Permintaan pemilik

Pesan 22 Des 2026, disalin apa adanya:

> lakukan audit dan buat laporan lengkap untuk ditindak lanjuti membuat plan perbaikan dengan cara ini, selain itu
> lakukan audit penuh juga terhadap ui ux dan ui komponen karena saya melihat masih banyak cacat tampung dulu
> kontenksnya ini akan lebih dari satu promnt

Dari pesan itu ada tiga keluaran:

1. **Audit data penuh** dengan metode di folder ini: `metodologi-audit-data.md` dan `prompt-audit-data.md`.
   Isinya dua putaran, verifikasi adversarial, dan konsolidasi.
2. **Audit penuh UI/UX dan komponen UI.** Pemilik melihat masih banyak cacat. Metodenya belum diberikan; mungkin
   menyusul di prompt berikutnya.
3. **Laporan lengkap yang bisa ditindaklanjuti**, sebagai dasar menyusun rencana perbaikan.

## Berkas yang diterima

| Berkas | Isi |
|---|---|
| `metodologi-audit-data.md` | Metode audit dua putaran (gejala lalu sebab dan standar), rubrik severity, FMEA, templat temuan |
| `prompt-audit-data.md` | Prompt 0 (orkestrator), Prompt 1–13, dan prompt tindak lanjut T1/T2 |

Kedua berkas diunggah dua kali dengan isi identik (md5 sama). Masing-masing hanya disimpan satu salinan.

## Usulan isi placeholder

Semua butir di bawah masih usulan dan bisa dikoreksi pemilik.

| Placeholder | Usulan untuk KNHOST | Dasar |
|---|---|---|
| `{{PROYEK}}` | Kain Nusantara ERP (KNHOST): ERP distribusi dan produksi kain multi-PT (Kanda, Sukacita, …) di Indonesia. Cakupannya penjualan/POS/CRM, gudang/roll/RFID, pembelian/makloon, keuangan (GL/AR/AP/pajak/kas-bank/antar-PT/tutup buku), dan HR-gaji. | `AGENTS.md`, `CODEBASE_MAP.md` |
| `{{REPO}}` | Worktree baca-saja dari `origin/main`; per 22 Des HEAD = `302c3e9f` | `git log origin/main` |
| `{{STACK}}` | FastAPI + MongoDB 7 (motor), React (CRA/craco, Tailwind) | `backend/`, `frontend/` |
| `{{BACKEND}}` / `{{FRONTEND}}` | `backend/` (±2.270 berkas .py) / `frontend/src` (±1.250 berkas .jsx/.tsx) | hitung `git ls-tree` |
| `{{KERJA}}` | Folder di luar repo, di scratchpad sesi | aturan metodologi §3.1 |
| `{{DB_URL}}` | `mongodb://127.0.0.1:27017` (kontainer Mongo lokal) | lingkungan sesi |
| `{{DB_TERLARANG}}` | `test_database` (DB data acuan/demo lokal) dan DB produksi VPS | `AGENTS.md` |
| `{{CARA_BOOT}}` | `backend/tests/conftest.py` + startup `server:app`; data acuan lewat `scripts/dev_restore_demo.sh` / `restore_local_demo.sh --seed-only` | `docs/LOCAL_DEV.md` |
| `{{DOMAIN_1..3}}` | Tiga domain: (1) penjualan/POS/CRM/pelanggan/harga/komisi/retur/sampel; (2) keuangan GL/AR/AP/pajak/kas-bank/antar-PT/tutup buku/HR-gaji; (3) persediaan dan produksi: gudang/roll/lot/RFID/handheld, pembelian, makloon, BS | luas kode; metodologi membolehkan 2–3 subagen statis |
| `{{FITUR_RENCANA}}` | Unit `docs/blueprint/` yang belum selesai dan spek `docs/superpowers/specs/` yang belum dibangun. Daftar persisnya perlu dikonfirmasi pemilik. | `docs/blueprint/STATUS.md` |
| `{{REGULASI}}` | UU KUP dan UU HPP 7/2021 (PPN, e-Faktur), PMK faktur pajak, PSAK pendapatan dan persediaan, UU 8/1997 Dokumen Perusahaan (retensi), UU PDP 27/2022, PP 35/2021 / BPJS / PPh 21 (penggajian) | perlu dikonfirmasi pemilik/konsultan |
| `{{BAHASA}}` / `{{TANGGAL}}` | Indonesia / 2026-12-22 | |
| `{{KELUARAN}}` | `docs/audit/data-2026-12/` (gabungan di root folder itu, rincian di `rincian/`) | Prompt 0 langkah 9 |

## Fakta topologi produksi

Dibaca dari `deploy/` di `origin/main`; bisa mengubah severity.

- MongoDB 7 berjalan **standalone**, tanpa replica set. Akibatnya transaksi multi-dokumen tidak tersedia (`deploy/docker-compose.yml`).
- Backend berjalan dengan **satu proses uvicorn**, tanpa `--workers` (`deploy/Dockerfile.backend:25`).
- Semua PT ada dalam **satu DB**. Pemisah tenant adalah `entity_id` (PT) dan lingkup data per peran. Ada pula alur antar-PT (`interco_*`).

## Bahan yang sudah ada dan wajib dibaca auditor

- **Keuangan:** `docs/finance/AUDIT_KEUANGAN_2026-11-13.md` (139 temuan) beserta bukti.
- **Pengaturan dan peran:** `docs/audit/konfigurasi-peran-2026-11-13/`, `docs/audit/permintaan-pemilik-2026-11-29/` (365 temuan analisis).
- **Pelanggan:** `docs/audit/skema-pelanggan-2026-12-11/`.
- **Sales:** `docs/audit/uji-jalan-sales-2026-12-17/` (34 temuan uji jalan Sales: izin, teks, tata letak, retur, data). Saat ini baru ada di cabang `claude/nifty-carson-jjx3c8`.
- **UI/UX:**
  - standar: `docs/KN_08_UI_UX_STANDARDS.md`, `docs/UX_USABILITY_STANDARD.md`, `docs/KN_37_STANDAR_UI_GUDANG.md`, `docs/blueprint/04_POLA_UI.md`;
  - audit sebelumnya: `docs/audit/ux-2026-10-05/`, `docs/audit/ia/`, `docs/audit/2026-11-09-wms-rfid/B1-UI-MENU-PERAN.md` dan `B4-RISET-STANDAR-UI.md`, `docs/blueprint/masukan-pemilik/2026-11-17_AUDIT_POLA_UI.md`.
- **Protokol review:** `docs/reviews/README.md`, `docs/reviews/TRACKER.md`. Status `verified`/`reopened` hanya boleh ditetapkan reviewer.

## Usulan cakupan audit UI/UX dan komponen

Belum ada metode dari pemilik. Usulan ini menunggu prompt lanjutan.

1. Inventaris komponen (`frontend/src/components`, `features/*`), dengan pemakaian dan duplikasi pola yang sama.
2. Uji di layar per peran, pada tiga lebar: 360 px (HP), 768 px, dan 1366 px. Cari konten terpotong, luapan, tombol buntu, teks mentah atau berbahasa Inggris, format angka/tanggal/persen, dan pemberitahuan yang tertutup.
3. Kesesuaian dengan standar internal (KN_08, 04_POLA_UI, glosarium KN_32) dan dengan WCAG 2.2 AA: kontras, fokus, label, dan target sentuh 44 px.
4. Pengukuran otomatis, seperti alat ukur kartu katalog HP pada audit uji jalan Sales: overflow per elemen, axe-core, dan tangkapan per layar.
5. Keluaran dengan pola sama: temuan ber-ID, bukti, akar masalah (komponen bersama vs layar), peta jalan perbaikan.

## Masukan UI dari pemilik (antrean perbaikan)

> Sebagian angka dan sebab di butir UI-P01, P02, P07, P11, dan P12 dikoreksi di `../ui-2026-12/README.md` (bagian
> "Koreksi atas catatan sebelumnya").

Masukan pemilik dicatat di sini apa adanya, lalu menjadi temuan pertama audit UI. **Belum ada yang dikerjakan.**
Perbaikan dijalankan sesudah konteks lengkap. Letak kode dibaca di `origin/main` `302c3e9f`.

### UI-P01 · Kartu ringkasan angka (stat/KPI) tidak seragam

**Masukan pemilik, 22 Des:**

> kosinstensi cards lihat ada yang seperti ini ini tidak konsisten gayanya. saya lebih perfer yang pertama perbaiki

**Acuan (gaya pertama):** `masukan-ui/UI-P01a_kartu-gaya-acuan.png`, layar RFID › Lokasi.
- Ikon di kotak kecil berwarna lembut sesuai makna.
- Label dalam huruf biasa, abu.
- Angka besar di bawah label.
- Komponen: `Stat` di `frontend/src/features/rfid/rfidShared.jsx:40`.

**Gaya lain:** `masukan-ui/UI-P01b_kartu-gaya-lain.png`, ringkasan Stok (Total Stok Fisik, Tersedia, Dipesan, Stok Rendah).
- Ikon polos tanpa latar.
- Label HURUF BESAR.
- Komponen: `frontend/src/features/wms/inventory/InventorySummaryCards.jsx:30`, yang memakai kelas `.metric-card`. Huruf besar berasal dari `text-transform: uppercase` di `frontend/src/styles/components.css:219`.

**Luas masalah:**
- **12 berkas** memakai kelas `.metric-card`.
- **19 berkas** membuat komponen kartu angka sendiri (`Stat`, `StatCard`, `KPICard`, `KpiCard`, `SummaryCard`, `MetricCard`):
  - `components/`: `CoreWidgets.jsx`, `ProductQuickView.jsx`;
  - `features/home/`: `AdminHome.jsx`, `SalesHome.jsx`;
  - `features/hr/`: `EmployeesView.jsx`, `HrAnalyticsView.jsx`, `PayrollRunsView.jsx`, `VisitsView.jsx`;
  - `features/logistics/`: `FleetPanel.jsx`, `HistoryPanel.jsx`;
  - `features/purchasing/`: `CashManagementView.jsx`, `LandedCostView.jsx`;
  - lainnya: `features/admin/scheduler/SchedulerPolicy.jsx`, `features/finance/financeShared.jsx`, `features/inventory/StockAnalyticsView.jsx`, `features/manager/ManagerDashboard.jsx`, `features/marketing/Campaigns.jsx`, `features/rfid/rfidShared.jsx`, `features/wms/grn/GrnModePanel.jsx`.

**Akar masalah:** tidak ada satu komponen kartu angka bersama yang diwajibkan. Setiap fitur membuat versinya sendiri, dan kelas CSS lama `.metric-card` hidup berdampingan dengan komponen-komponen baru.

**Arah perbaikan (usulan):**
1. Buat satu komponen bersama `StatCard` dengan gaya acuan.
2. Komponen itu harus mendukung nilai multi-satuan (kg + yard), petunjuk kecil di bawah angka, keadaan memuat, dan keadaan nol.
3. Ganti semua pemakaian `.metric-card` dan ke-19 komponen lokal dengan komponen itu.
4. Tambahkan aturannya ke `docs/blueprint/04_POLA_UI.md`.
5. Pasang pemeriksaan otomatis yang menolak definisi kartu angka baru di luar komponen bersama.

### UI-P02 · Ketebalan dan warna teks tab tidak seragam

**Masukan pemilik, 22 Des:**

> konsistensi ini ada yang bold ada yang thin saya prefer yang bold

**Acuan (tebal):** `masukan-ui/UI-P02a_tab-tebal-acuan.png`, tab hub Operasi Gudang (Stok, Transfer & Opname · Barang Masuk · …).
- Komponen: `frontend/src/components/HubTabs.jsx`.
- Gaya: `.tab-bar.hub-tabs .tab-button { font-weight: 700; color: #6B6B73 }` di `frontend/src/styles/components.css:970`.

**Gaya lain (tipis):** `masukan-ui/UI-P02b_tab-tipis.png`, tab Antrean | Pantau di meja kerja.
- Komponen: `frontend/src/components/PageTabs.jsx`, dipakai `features/desks/DeskFrame.jsx`.
- Gaya: `.tab-button` dasar dengan `font-weight: 500`, di `frontend/src/styles/components.css:499`.

**Akar masalah:**
1. **Tebal ditimpa hanya untuk tab hub.** Ketebalan 700 hanya diberikan kepada tab hub. Bilah tab lain memakai gaya dasar 500, padahal pemakainya jauh lebih banyak: 43 berkas lewat `PageTabs` dan 28 berkas lain yang memakai kelas `tab-button` langsung. Hub sendiri hanya satu pemakai.
2. **Variabel warna tidak pernah didefinisikan (temuan tambahan).** Warna tab tidak aktif ditulis `color: var(--text-muted)`, tetapi `--text-muted` tidak didefinisikan di mana pun di `frontend/`. Akibatnya warnanya jatuh ke warna induk (hitam), sehingga "Pantau" tampak hitam, bukan abu. Ada 9 pemakaian `var(--text-muted)` lain yang ikut terkena.

**Arah perbaikan (usulan):**
1. Jadikan gaya hub sebagai gaya dasar `.tab-button`, yaitu ketebalan 700 dan warna tidak aktif `#6B6B73`, lalu hapus timpaan khusus hub.
2. Definisikan token `--text-muted`, atau ganti ke token yang sudah ada.
3. Pindahkan 28 pemakai `tab-button` langsung ke `PageTabs`.
4. Pasang pemeriksaan otomatis yang menolak `var(--…)` tanpa definisi.

### UI-P03 · Elemen redundan dan setengah jadi (contoh: layar Tugas Saya)

**Masukan pemilik, 22 Des:**

> redudansi dan ui elements yang sepertinya belum complete atau hanya setengah jadi tidak benar

**Bukti:** `masukan-ui/UI-P03_tugas-saya-redundan.png`. Kotak merah dari pemilik menandai judul di bilah atas, judul halaman,
pita PT, bilah saring, dan keadaan kosong. Layarnya `features/todo/TodoView.jsx` (view `todo-tasks`).

| # | Yang terlihat | Letak kode | Akar |
|---|---|---|---|
| a | **Judul ganda.** Bilah atas menulis "Tugas Saya · tugas manual & berulang", lalu halaman menulis lagi "Tugas Saya". | `config/navMeta.js:47` (judul bilah atas) dan `PageHeader` di `TodoView.jsx` | Dua sumber judul untuk satu layar. Pola ini kemungkinan berulang: `navMeta` memuat 217 judul, dan `PageHeader` dipakai di 45 berkas. Akan diukur per layar saat audit. |
| b | Remah roti "BERANDA › TUGAS SAYA › SUKACITA" tampak tertimpa atau terpotong oleh judul di bilah atas. | bilah atas aplikasi | dugaan: tinggi baris bilah atas; dicek di layar saat audit |
| c | **Pita "Angka untuk Sukacita Textile"** di layar yang tidak memuat angka. PT juga sudah tampil di pemilih kepala ("Sukacita · Admin Gudang"). | `components/EntityScopeBanner.jsx:121`, dipakai `TodoView.jsx` | Komponen ini dibuat untuk laporan keuangan dan form uang (`EntityScopeBanner.jsx:2–10`), tetapi dipakai di 37 berkas tanpa aturan kapan boleh. Pemakaian di layar tanpa angka uang akan disapu saat audit. |
| d | Tab "Tugas saya \| Saya beri" tipis dan hitam. | `PageTabs` | sama dengan UI-P02 |
| e | **Bilah saring tidak seragam:** kotak cari berlatar abu tanpa bingkai, sedangkan dua pilihan di sampingnya putih berbingkai. Tingginya juga berbeda. | `SearchInput` vs `KNSelect` di `TodoView.jsx` | Gaya kotak cari dan kotak pilihan tidak satu keluarga |
| f | **Keadaan kosong setengah jadi:** hanya teks "Tidak ada tugas." di bilah tipis, tanpa penjelasan dan tanpa ajakan seperti [Buat tugas]. | `TodoView.jsx:110` | Komponen `EmptyState` sudah ada dan dipakai di 40 berkas, tetapi tidak diwajibkan |

**Pengamatan tambahan** dari gambar yang sama, di luar tanda pemilik:
- Pemilih lokasi di bilah atas terpotong ("Lokasi: Semua lokasi — lok…").
- Teks oranye "Lokasi kerja belum diatur" berdiri tanpa tombol untuk mengaturnya.

**Akar bersama:** belum ada kerangka halaman baku yang menetapkan:
- siapa yang memegang judul (bilah atas atau halaman);
- kapan pita PT dipakai;
- bentuk bilah saring;
- keadaan memuat dan kosong.

Komponennya sudah ada, tetapi pemakaiannya tidak diwajibkan, sehingga tiap layar merakit sendiri.

**Arah perbaikan (usulan):**
1. Satu kerangka halaman, dengan judul ditulis satu kali dan bilah saring baku memakai satu keluarga kontrol.
2. `EmptyState` wajib dipakai, dengan penjelasan dan tombol aksi.
3. Aturan bahwa pita PT hanya untuk layar yang memuat angka uang atau form uang.
4. Audit UI menyapu semua layar untuk pola a–f, bukan hanya layar Tugas Saya.

### UI-P04 · Tata letak, posisi, dan latar buruk secara umum; acuan baru: UI Claude

**Masukan pemilik, 22 Des:**

> ui secara general sangat amat buruk penempantanya posisinya background dll. lebih baik anda contohkan saja ui claude sendiri

**Bukti:** `masukan-ui/UI-P04_tanya-kn-tata-letak.png`, layar Tanya KN. Yang terlihat:
- **Pita aturan mengambang di atas latar gradasi tanpa wadah:** "ARTI "PENJUALAN"", "KREDIT SALES TIM", "CHAT AI Aktif", berlabel HURUF BESAR. Sumbernya `features/tanya/TanyaRulesStrip.jsx`.
- **Navigasi kiri berupa kisi tombol 3×2** (Laporan, Tindakan, Peringatan, Riwayat, Jadwal, Biaya), di panel abu dengan tombol ciut yang mengambang.
- **Panel kanan hampir kosong.** Kartu "Belum ada kartu tindakan." (`features/tanya/TanyaActions.jsx:50`) hanya mengisi bagian atas. Sisanya ruang putih besar yang tidak berbatas jelas.
- **Tiga lapis latar berbeda dalam satu layar:** gradasi biru-hijau, panel abu, dan panel putih.
- **Bilah atas padat:** pemilih PT, pemilih lokasi yang terpotong, peringatan oranye, dan lima tombol ikon dengan ukuran ikon tidak seragam. Ikon bantuan tampak sangat kecil.

**Ukuran masalah:**

| Ukuran | Hasil | Letak / catatan |
|---|---|---|
| Latar aplikasi | Dua gradasi radial biru dan hijau di atas gradasi abu | `styles/layout.css:1–7`, `.app-shell` |
| Gradasi di seluruh CSS/JSX | 11 | |
| Warna heksa berbeda di kode antarmuka | **769** | |
| Warna heksa ditulis langsung di `className` JSX | **13.780** kali | Token warna di `styles/tokens.css` ada, tetapi sebagian besar dilewati |
| Ukuran huruf bebas `text-[Npx]` | 21 nilai berbeda | |
| Berkas gaya CSS | 10 | `components`, `config`, `fase0`, `layout`, `live`, `login`, `mobile`, `purchasing`, `standard`, `tokens` |

**Akar masalah:**
- Tidak ada sistem desain yang ditegakkan: token ada, tetapi warna, ukuran huruf, dan jarak ditulis bebas per layar.
- Kerangka aplikasi (latar, bilah atas, navigasi, panel) tumbuh per fitur tanpa satu pola tata letak.

**Arah desain yang diminta pemilik: mengikuti UI Claude.**

Yang diambil adalah **prinsipnya**, bukan merek Claude: tanpa logo, huruf berlisensi, atau warna merek yang identik. Usulan prinsip:
1. **Latar polos netral** satu warna, tanpa gradasi. Satu tingkat permukaan untuk konten, dibedakan dengan garis tipis, bukan lapisan latar yang berbeda.
2. **Kerangka sederhana.** Bilah sisi kiri berisi daftar menu teks + ikon kecil yang bisa diciutkan. Bilah atas tipis dengan sedikit tombol global; sisanya pindah ke menu akun atau bilah sisi.
3. **Konten berlebar terbatas dan rata kiri-tengah**, dengan ruang kosong yang lega. Hierarki dibangun dari ukuran dan ketebalan huruf, bukan dari kotak di dalam kotak.
4. **Satu warna aksen dipakai hemat**, untuk tombol utama, tanda aktif, dan tautan. Status ditandai dengan teks dan ikon kecil, bukan blok warna.
5. **Tepi tipis 1 px, sudut membulat sedang, bayangan minim.** Kartu tidak bertumpuk di dalam kartu.
6. **Tipografi terbatas:** 4–5 ukuran huruf dan 2 ketebalan (biasa dan tebal). Label kalimat biasa, bukan HURUF BESAR.
7. **Keadaan kosong:** satu kalimat di tengah area dan satu tombol ajakan.

**Batas penerapan:** UI Claude adalah antarmuka percakapan. Layar ERP yang padat data (tabel stok, roll, jurnal) tetap butuh pola tabel padat. Prinsip di atas berlaku untuk kerangka, latar, jarak, tipografi, warna, dan keadaan kosong. Tabel mengikuti pola tabel padat yang konsisten.

**Arah perbaikan (usulan):**
1. Tetapkan token sistem desain baru (warna netral, satu aksen, skala huruf, jarak, radius) di `tokens.css`.
2. Bangun ulang kerangka aplikasi: latar, bilah sisi, bilah atas, dan kerangka halaman (lihat UI-P03).
3. Pindahkan komponen bersama ke token: kartu (UI-P01), tab (UI-P02), kotak isian, tombol, dan tampilan kosong.
4. Pasang pemeriksaan otomatis yang menolak warna heksa dan ukuran huruf bebas yang baru (ratchet: jumlah lama hanya boleh turun).
5. Pindahkan layar per gelombang, dimulai dari layar yang paling sering dipakai.

### UI-P05 · Redundan, tidak konsisten, seperti belum selesai (contoh: layar Retur)

**Masukan pemilik, 22 Des:**

> redudansi, tidak konsisten dan seperti tidak selesai

**Bukti:** `masukan-ui/UI-P05_retur-redundan.png`, layar Retur › Retur Pelanggan. Layarnya `features/sales/SalesReturns.jsx`, di hub `returns-hub`.

| # | Yang terlihat | Letak kode | Akar |
|---|---|---|---|
| a | **Tiga nama untuk satu layar:** bilah atas "Retur Pelanggan & Barang Sisa", tab "Retur Pelanggan", kepala halaman "Retur & Barang Sisa". | `config/navMeta.js:37`; `config/hubTabs.js`; `SalesReturns.jsx:292` (`PageHeader`) | Judul ditulis di tiga tempat tanpa satu sumber (perluasan UI-P03a) |
| b | **Tab berada di atas judul halaman.** Di layar Tugas Saya, tab ada di bawah judul. | `AppViewRouter.jsx:143` merender `HubTabs` *sebelum* isi layar, lalu layar merender `PageHeader` sendiri | Dua sistem tab: `HubTabs` di 38 hub dirender di atas, `PageTabs` di dalam layar dirender di bawah judul. Urutannya terbalik antarlayar. |
| c | Remah roti "BERANDA › RETUR › RETUR PELANGGAN" tertimpa judul bilah atas. | bilah atas aplikasi | Contoh kedua sesudah UI-P03b, jadi kemungkinan besar berlaku umum |
| d | **Kartu angka berlabel HURUF BESAR dengan ikon polos.** Tiga kartu besar hanya berisi "0". | `MetricRow` di `components/ListPageParts.jsx:78` (gaya `.metric-card`) | sama dengan UI-P01. Kartu tetap tampil besar walau semua angka nol. |
| e | **Bilah saring tidak seragam:** kotak cari abu tanpa bingkai; "Semua lini" berhuruf abu, sedangkan "Semua status (0)" dan "Semua tipe" berhuruf hitam; lebar ketiganya berbeda; teks "0 retur" mengambang di ujung. | `SalesReturns.jsx:326–333`: `KNSelect` diberi timpaan gaya `!h-auto !w-auto … !px-2 !py-1.5` | Kotak pilihan diberi gaya ulang per layar: **62 dari 971** pemakaian `KNSelect` menimpa gayanya dengan `!`. Perluasan UI-P03e. |
| f | Tampilan kosong berbingkai putus-putus dengan paragraf panjang di tengah. Bentuknya berbeda dari layar Tugas Saya (teks polos). | `SalesReturns.jsx` | Tidak ada satu pola tampilan kosong (UI-P03f) |

**Akar bersama:** sama dengan UI-P03 (belum ada kerangka halaman baku), ditambah dua sistem tab dengan urutan berbeda dan kontrol yang digaya ulang per layar.

**Arah perbaikan (usulan):**
1. Satu sumber judul per layar.
2. Satu tempat tab: hub dan sub-tab dirender di posisi yang sama terhadap judul.
3. Bilah saring baku tanpa timpaan gaya per layar, dengan jumlah hasil di tempat tetap.
4. Kartu angka hanya tampil bila ada yang perlu dilihat, atau dibuat ringkas.
5. Satu pola tampilan kosong.

### UI-P06 · Format tabel berbeda-beda

**Masukan pemilik, 22 Des:**

> format table beda beda semua tidak konsisten

**Bukti:** tiga tabel dari tiga modul:
- `masukan-ui/UI-P06a_tabel-makloon.png`: pesanan makloon;
- `masukan-ui/UI-P06b_tabel-stok.png`: stok per gudang;
- `masukan-ui/UI-P06c_tabel-gudang.png`: daftar gudang.

| Unsur | Makloon (a) | Stok (b) | Gudang (c) |
|---|---|---|---|
| Kepala kolom | HURUF BESAR, hitam tebal | HURUF BESAR, abu kecil | HURUF BESAR, abu tebal lebih besar |
| Kode dokumen/barang | huruf mesin ketik (`MKO-00004`) | tautan biru | teks biasa + kode abu |
| Penanda PT | titik + teks hijau-biru | lencana ungu muda | lencana ungu berikon ("Khusus Sukacita") |
| Status | lencana abu tanpa ikon ("Draf") | lencana merah berikon ("Habis") | lencana hijau berikon ("Aktif") |
| Kolom aksi | tautan teks "Detail →" | tidak ada (kode yang diklik) | dua tombol bergaris berikon (Profil, Atur mode) |
| Latar baris | putih | seluruh baris merah muda bila habis | putih |
| Kepadatan | sedang | sedang | longgar, teks membungkus 2–3 baris |

**Ukuran masalah:**

| Hal | Hasil | Letak |
|---|---|---|
| Berkas dengan `<table>` dirakit langsung | **257** | |
| Komponen tabel bersama `ResponsiveTable` | hanya 31 berkas | |
| Kelas `.data-table` | 138 berkas | |
| Aturan dasar kepala kolom | **dua**, bertumpuk | `.data-table thead th` (`styles/components.css:757`) dan `:where(#root table thead) th` (`:895`) |
| Kepala kolom digaya ulang per tabel | 59 baris `<th>` dengan `className` sendiri (`uppercase` / `text-[…]`) | |
| Lencana status | **lima cara** | kelas `.status-pill` (171 berkas), `<StatusBadge>` (89), `<StatusPill>` (27), `<Pill>` (19), `<Badge>` (6) |
| Penanda PT | `<EntityBadge>` ada (52 berkas), tetapi ketiga tabel menampilkan tiga rupa berbeda | |
| Huruf mesin ketik `font-mono` | 258 berkas | Kode dokumen tampil berbeda antarlayar |

**Akar masalah:**
- Tidak ada satu komponen tabel baku yang menetapkan kepala kolom, sel kode, sel PT, sel status, sel angka (rata kanan + satuan), kolom aksi, penanda baris bermasalah, dan kepadatan.
- Setiap layar merakit `<table>` sendiri, lalu memilih dari lima cara lencana status.

**Arah perbaikan (usulan):**
1. **Satu komponen tabel baku**, dengan jenis sel bawaan: kode, PT, status, angka+satuan, tanggal, dan aksi.
2. **Satu gaya kepala kolom.** Ikut UI-P04: huruf kalimat biasa abu, tanpa HURUF BESAR.
3. **Satu komponen lencana status** dengan peta warna dari makna status, dan satu rupa penanda PT.
4. **Kolom aksi seragam:** satu tombol utama + menu "⋯", atau baris yang bisa diklik, dipilih satu pola.
5. **Penanda baris bermasalah memakai lencana atau ikon**, bukan mewarnai seluruh baris.
6. Pemindahan per gelombang, dengan pemeriksaan otomatis yang menolak `<table>` mentah baru (ratchet).

### UI-P07 · Layar kosong yang terlihat belum selesai

**Masukan pemilik, 22 Des:**

> kosong seperti belum selesai

> kosong

**Bukti:**
- `masukan-ui/UI-P07a_picking-trip-kosong.png`: Pengiriman › Picking & Trip.
- `masukan-ui/UI-P07b_pusat-cetak-kosong.png`: Pusat Dokumen › Cetak PDF & Label.

**(a) Pengiriman › Picking & Trip.** Kodenya `features/logistics/TripPlannerPanel.jsx`, hanya 89 baris, dipakai di `LogisticsView.jsx:158`.
- **Layar hampir kosong.** Satu panel kecil di kiri atas berisi daftar centang polos: nomor pesanan + toko + gudang. Daftar itu tanpa kolom tanggal kirim, jumlah roll/berat, atau tujuan, dan tanpa "pilih semua". Di bawahnya ada tombol mati "Susun picking list & cek (0)" tanpa petunjuk, lalu sisa layar kosong.
- **Nama tab menjanjikan "Trip", padahal tidak ada trip.** Backend `routers/logistics.py:154–171` (`/trip/candidates`, `/trip/picking-list`, `/trip/check`) hanya menghitung dan tidak menyimpan apa pun. Tidak ada dokumen trip, penugasan kendaraan atau sopir, maupun urutan antar. Hasil susun hanya bisa dicetak. Ini **fitur setengah jadi**, bukan hanya tampilan.
- **Judul bilah atas terpotong:** "Pengiriman & Pelacakan · Ekspedisi, Armada Sendiri,…". Judulnya terlalu panjang di `config/navMeta.js:225`.
- Kepala halaman "Pengiriman" berbeda dari judul bilah atas (UI-P03a). Tab berikon menjadi rupa tab ketiga (UI-P02).

**(b) Pusat Dokumen › Cetak PDF & Label.** Kodenya `features/documents/DocumentsView.jsx`, hanya 84 baris.
- **Tanpa kepala halaman.** Tab langsung di bawah bilah atas, berbeda dari layar lain.
- **Kartu "PUSAT CETAK" hanya berisi satu pita teks:** "Template dokumen … dikelola Admin di Pengaturan · 2 template aktif".
- **Kartu "Buat label cepat" selebar separuh layar,** isinya satu kotak pilih produk dan tombol mati "Buat Label Roll". Sisa layar kosong.
- **Nama tab menjanjikan "Cetak PDF", padahal tidak ada cetak PDF dokumen di sini.** Yang tersedia hanya label roll per produk.
- Kotak pilih produk memuat semua produk dalam satu daftar (`DocumentsView.jsx:42–50`, `products.map`). Bila master produk lama diimpor (puluhan ribu barang), daftar ini tidak akan bisa dipakai. **Dugaan**: perlu dicek apakah `KNSelect` punya pencarian.

**Pengamatan tambahan di bilah sisi** (gambar b):
- "BOM Produksi In-House" membungkus dua baris.
- "Gudang, Pembelian &…" terpotong.
- Judul kelompok campur aduk: KEUANGAN dan PENGATURAN berikon dan bisa dilipat, sedangkan ALAT dan AKUN berhuruf kecil polos.
- Ikon bintang ada di setiap menu.
- Batang gulir bawaan peramban tampil.

**Akar masalah:**
- **Fitur dirilis per langkah teknis.** Nama tab dan menu ditulis untuk tujuan akhir ("Trip", "Cetak PDF"), tetapi yang dibangun baru langkah pertama.
- **Tidak ada pola tata letak untuk layar berisi sedikit konten,** sehingga panel kecil diletakkan di pojok dan sisa layar dibiarkan kosong.

**Arah perbaikan (usulan):**
1. Sesuaikan nama dengan isi yang ada, atau lengkapi fiturnya. Contoh: tab "Picking" saja sampai trip dibangun, dan "Label Roll" sampai cetak PDF tersedia. Pilihan ini perlu keputusan pemilik.
2. Layar dengan satu tindakan memakai pola satu kolom di tengah, lengkap dengan penjelasan langkah berikutnya, sesuai acuan UI-P04.
3. Daftar pilih memakai tabel ringkas dengan kolom yang dibutuhkan untuk memutuskan, ditambah pilih semua dan jumlah terpilih.
4. Pilih produk memakai pencarian, bukan daftar panjang.
5. Rapikan bilah sisi: satu gaya judul kelompok, label satu baris, dan batang gulir tipis.

### UI-P08 · Jejak Dokumen: tumpang tindih dan daftar panjang

**Masukan pemilik, 22 Des:**

> ada yang tumpang tindih dan kalau dokumenya sangat banyak mau ngescroll sampai infinity ?

**Bukti:** `masukan-ui/UI-P08_jejak-dokumen-tumpang-tindih.png`, layar Pusat Dokumen › Jejak Dokumen. Kodenya `features/documents/trace/`:
`DocTraceView.jsx`, `TraceSearch.jsx`, `TraceGraph.jsx`, `traceApi.js`.

| # | Yang terlihat | Letak kode | Akar |
|---|---|---|---|
| a | **Tumpang tindih.** Lencana jenis dua baris HURUF BESAR ("RENCANA PEMBAYARAN") menimpa teks "Nilai disembunyikan". Nomor dokumen patah ke dua baris ("KSC/CASH-" / "00018"). | `DocTraceView.jsx:163`: kolom daftar dikunci **380 px** (`lg:grid-cols-[380px_1fr]`) | Kolom sempit dikunci, sedangkan isi baris (nomor + PT + jenis + nominal) tidak diatur untuk membungkus |
| b | **Panel kanan kosong selebar ±2/3 layar** selama belum ada dokumen yang dipilih, sementara daftar kiri memanjang ke bawah. | `DocTraceView.jsx:163–168` | Pola UI-P07: tidak ada isi awal atau petunjuk di panel kanan |
| c | **Gulir tanpa ujung: tidak.** Daftar dibatasi **20 dokumen terbaru** (backend `routers/documents.py:169–184`, `limit` bawaan 20, maksimum 50). Masalahnya terbalik: layar hanya berlabel "Dokumen terbaru" (`TraceSearch.jsx:59–61`), tanpa jumlah total, tanpa halaman berikutnya, tanpa saringan jenis/tanggal/PT. Dokumen ke-21 dan seterusnya hanya bisa ditemukan lewat ketikan cari. Halaman tetap terasa panjang karena 20 baris tinggi di kolom sempit. | `traceApi.js:70` (`searchDocs(q, entityId, limit = 20)`) | Daftar dibuat sebagai hasil cari, bukan daftar kerja dengan halaman dan saringan |
| d | **Nomor internal tampil sebagai nomor dokumen:** "pyp_c2f4fda8f600" (rencana pembayaran) dan "PICK-E4D27B" (tugas pengambilan). Dokumen lain memakai nomor bisnis seperti "KSC/SO-00033". | penomoran jenis dokumen | Sebagian jenis dokumen belum punya seri nomor bisnis, sehingga id internal bocor ke layar |
| e | "Nilai disembunyikan" diulang di setiap baris untuk pengguna yang tidak boleh melihat nominal. | `traceApi.js:41`, `TraceGraph.jsx:34` | Penanda per baris, bukan satu keterangan di kepala daftar |

**Arah perbaikan (usulan):**
1. Daftar memakai tabel baku (UI-P06) dengan lebar mengikuti isi, halaman bernomor atau "muat lagi", jumlah total, serta saringan jenis, tanggal, dan PT.
2. Panel kanan berisi petunjuk atau ringkasan selama belum ada pilihan, atau tata letaknya satu kolom sampai dokumen dipilih.
3. Lencana jenis satu baris dengan huruf kalimat biasa.
4. Nomor bisnis untuk semua jenis dokumen yang tampil ke pengguna. Untuk `pyp_` dan `PICK-`, perlu dicek ke modul penomoran.
5. Keterangan "nominal disembunyikan" cukup satu kali di kepala daftar.

### UI-P09 · Daftar berbentuk tabel tanpa kepala kolom (contoh: Barang Keluar)

**Masukan pemilik, 22 Des:**

> table tidak ada kepalanya

**Bukti:** `masukan-ui/UI-P09_daftar-tugas-tanpa-kepala.png`, layar Barang Keluar · Ambil & Kirim Pesanan. Kodenya
`features/wms/OutboundScanInterface.jsx:376–400`, memakai `OpsRow` dari `features/wms/OpsListParts.jsx:66`.

| # | Yang terlihat | Letak kode | Akar |
|---|---|---|---|
| a | **Tidak ada kepala kolom.** Di layar lebar, daftar terlihat seperti tabel 4 kolom (nomor+PT · toko/SKU/gudang · kemajuan · status), tetapi tidak ada judul kolom. | `OpsRow`: baris kartu (`kn-ops-row`), dipakai 4 berkas | Pola baris kartu untuk HP dipakai apa adanya di layar lebar, lalu dijadikan kisi 4 kolom tanpa kepala |
| b | **Kolom bergeser antarbaris.** Blok tengah dan batang kemajuan mulai di posisi berbeda pada tiap baris (bandingkan baris "Dibatalkan", "Terkirim", "Pengemasan"). | `features/wms/opsList.css:45–46`: `grid-template-columns: minmax(0,1.1fr) minmax(0,1.8fr) minmax(150px,1fr) auto` | **Setiap baris adalah kisi sendiri**, dan kolom status bernilai `auto`. Lebar lencana status yang berbeda ("Dibatalkan" vs "Terkirim") mengubah sisa ruang kolom `fr` di baris itu, sehingga kolom tidak sejajar. |
| c | **PT ditulis dua kali per baris:** lencana kode "KSC" / "KANDA" di depan nomor, lalu "• Sukacita" / "• Kanda Fabric". | `DocNumber` (`components/DocNumber.jsx:35`, lencana `[PT] NOMOR`) + `EntityBadge` di `OutboundScanInterface.jsx:385` | Dua komponen penanda PT dipasang berdampingan |
| d | **Arti warna batang kemajuan kacau.** Pesanan "Dibatalkan" bertanda 100% dengan batang oranye, sama dengan "Pengemasan"; "Terkirim" hijau. | baris tugas | Warna batang tidak mengikuti status |
| e | Kotak pilih "Semua gudang" berhuruf abu, sedangkan "Semua status" dan "Semua jenis" hitam. | bilah saring | sama dengan UI-P05e |

**Arah perbaikan (usulan):**
1. Di layar lebar pakai tabel baku (UI-P06) dengan kepala kolom. Baris kartu hanya untuk HP.
2. Bila baris kartu tetap dipakai di layar lebar, kolomnya dibuat dari satu kisi bersama (misalnya `subgrid` atau lebar kolom status tetap), sehingga sejajar.
3. Satu penanda PT per baris.
4. Batang kemajuan disembunyikan untuk pesanan batal, dan warnanya mengikuti peta warna status.

### UI-P10 · Remah roti terpotong di tengah kata

**Masukan pemilik, 22 Des:**

> terpotong

**Bukti:** `masukan-ui/UI-P10_remah-roti-terpotong.png`. Remah roti tertulis "BERANDA › GUDANG & LOGISTIK › OPERASI GUDANG › **B** › SUKACITA": nama tab "Barang Keluar" terpotong menjadi satu huruf "B", tanpa tanda "…".

**Letak kode:** `styles/layout.css:330–337`.
- `.crumb-trail` memakai `overflow: hidden` dan elemen terakhirnya boleh menyusut habis.
- Penanda PT (`.kicker-scope`, "SUKACITA") diberi `flex-shrink: 0`, jadi tidak pernah menyusut.

**Akar masalah:**
- **Yang dikorbankan justru bagian terpenting.** Bagian jejak menu yang paling berguna (nama tab) menyusut lebih dulu, sedangkan nama PT yang sudah tampil di pemilih PT tetap utuh.
- **Bilah atas terlalu padat.** Lima tombol, dua pemilih, dan satu peringatan menyisakan sedikit ruang untuk judul (UI-P04).
- **Dugaan terkait:** remah roti yang tampak tertimpa judul (UI-P03b, UI-P05c) berasal dari blok judul yang sama, yaitu `.topbar .breadcrumb { line-height: 1 }` di dalam `.title-block` dengan `line-height: 1.15`. Akan dicek di layar.

**Arah perbaikan (usulan):**
1. Remah roti cukup memuat grup › menu (tab aktif sudah terlihat sebagai tab), atau elemen tengah diganti "…" utuh.
2. Nama PT dikeluarkan dari remah roti.
3. Bilah atas dirampingkan sesuai UI-P04, supaya judul punya ruang.

### UI-P11 · Ringkasan "Menunggu keputusan" tidak rapi (Pusat Persetujuan)

**Masukan pemilik, 22 Des:**

> tidak rapih

**Bukti:** `masukan-ui/UI-P11_ringkasan-persetujuan-tidak-rapi.png`. Kodenya `features/approvals/ApprovalInbox.jsx:223–262`, blok `approval-inbox-backlog`.

| # | Yang terlihat | Letak kode | Akar |
|---|---|---|---|
| a | **Delapan lencana bertombol** dengan panjang berbeda-beda membungkus jadi dua baris tak rata, dan satu baris terakhir tersisa dua lencana. | `ApprovalInbox.jsx:244–262` (`flex flex-wrap gap-1.5`, label dipotong `max-w-[15rem]`) | Daftar antrean ditampilkan sebagai deretan lencana, bukan sebagai daftar atau tabel yang sejajar |
| b | **Empat ukuran huruf dalam satu kotak:** judul 12 px, keterangan 11 px, lencana 11,5 px, kosong 11,5 px. Warna heksa ditulis langsung. | `ApprovalInbox.jsx:227–241` | Tanpa skala huruf baku (UI-P04) |
| c | **Pesan membingungkan:** "Menunggu keputusan: 8" diikuti "1 di daftar bawah · 7 ditangani di layar lain". Dari 8 dokumen, hanya 1 yang bisa diputus di Pusat Persetujuan; 7 lainnya harus dibuka di layar masing-masing. | `ApprovalInbox.jsx:32` (catatan desain), `features/approvals/inboxTabs.js:40` | **Masalah desain, bukan hanya tampilan.** Pusat Persetujuan baru berperan sebagai indeks, sedangkan keputusan tersebar di layar modul. Pengguna harus berpindah layar untuk 7 dari 8 keputusan. |

**Arah perbaikan (usulan):**
1. Ringkasan antrean ditampilkan sebagai daftar atau tabel ringkas yang sejajar: jenis · jumlah · tempat memutus · [Buka].
2. Satu skala huruf.
3. **Butuh keputusan pemilik:** Pusat Persetujuan menjadi tempat memutus semua jenis keputusan (minimal setuju/tolak dengan ringkasan dokumen), atau tetap sebagai indeks dengan nama dan penjelasan yang jujur.

### UI-P12 · Tab Pusat Persetujuan dua baris dan tidak rapi

**Masukan pemilik, 22 Des:**

> tidak rapih seharusnya ada yang bisa lebih rapih penggunaan uinya

**Bukti:** `masukan-ui/UI-P12_tab-persetujuan-dua-baris.png`. Kodenya:
- `features/approvals/inboxTabs.js:11–20`, berisi 10 tab;
- `styles/components.css:491–497`, `.tab-bar { flex-wrap: wrap }`.

| # | Yang terlihat | Letak kode | Akar |
|---|---|---|---|
| a | **Sepuluh tab membungkus menjadi dua baris.** "Pembatalan Pesanan" dan "Matriks divisi" turun ke baris kedua. | `.tab-bar { flex-wrap: wrap }` (`components.css:494`) | Bilah tab dibiarkan membungkus. Tidak ada pola untuk jenis yang banyak, seperti daftar samping, pilihan berjumlah, atau gulir mendatar. |
| b | **Delapan tab berangka 0 tetap tampil sama mencolok** dengan tab yang ada isinya. | `inboxTabs.js` | Tab dibuat statis, tidak mengikuti isi antrean |
| c | **"Matriks divisi" bukan antrean keputusan,** tetapi diletakkan sejajar dengan tab antrean. | `inboxTabs.js:20` | Tampilan pengaturan/laporan dicampur dengan filter antrean |
| d | **Dua pengelompokan berbeda di satu layar.** Tab memakai jenis Pesanan Penjualan, Amandemen, PO, Harga Khusus, Retur, Stok Opname, Kredit, dan Pembatalan. Ringkasan di atasnya (UI-P11) memakai jenis PR, Retur, Sample, Pesanan khusus, Kontrabon, Cuti, Penggajian, dan Desain. **Hanya "Retur" yang sama.** Ringkasan menulis 8 menunggu, tetapi tab "Semua" berisi 1. | `inboxTabs.js` vs `ApprovalInbox.jsx:244` (`backlog.items`) | Lanjutan UI-P11c: antrean yang bisa diputus di sini dan antrean di layar lain dikelompokkan dengan kamus berbeda |
| e | Tab tipis dan hitam. | `PageTabs` | sama dengan UI-P02 |

**Arah perbaikan (usulan), mengikuti acuan UI-P04:**
1. Jenis keputusan dijadikan **daftar di sisi kiri** (seperti daftar percakapan di Claude): satu baris per jenis dengan jumlahnya. Jenis berangka 0 diredupkan atau dikelompokkan sebagai "Tidak ada antrean".
2. Satu kamus jenis untuk ringkasan dan daftar. Jumlah di ringkasan harus sama dengan isi daftar.
3. "Matriks divisi" dipindah ke tombol atau tautan terpisah di kepala halaman.
4. Bilah tab baku tidak membungkus. Bila tab melebihi lebar, pakai gulir mendatar dengan penanda, atau pindah ke daftar samping.

### UI-P13 · Penjualan Saya: tata letak sangat buruk

**Masukan pemilik, 22 Des:**

> sangat buruk

**Bukti:** `masukan-ui/UI-P13_penjualan-saya.png`, layar Penjualan › Pesanan › Penjualan Saya, dibuka akun Admin. Kodenya `features/sales/PenjualanSayaView.jsx`, 252 baris.

| # | Yang terlihat | Letak kode | Akar |
|---|---|---|---|
| a | **Tiga kartu selebar layar yang hanya berisi "0":** DIKIRIM SEBAGIAN, TERKIRIM / SELESAI, DITOLAK / DIBATALKAN. Enam kartu pertama tampil sebaris dalam kisi. | `PenjualanSayaView.jsx:135–145`: kartu 1–6 di `MetricRow` (kisi), kartu 7–9 di wadah lain `flex flex-wrap`. `.metric-card { width: 100% }` (`styles/components.css:206`) membuat setiap kartu di wadah *flex* mengisi selebar layar. | **Cacat tata letak.** Kartu ke-7 dan seterusnya ditaruh di wadah yang berbeda dari enam kartu pertama. |
| b | **Sembilan kartu status dipakai sebagai saringan.** Semuanya bernilai 0, berlabel HURUF BESAR, dan memenuhi setengah layar sebelum daftar. | `PenjualanSayaView.jsx:135–145` | Saringan status dibuat sebagai kartu angka (pola §1.5 "kartu angka harus berguna") tanpa batas jumlah kartu |
| c | **Dua bilah tab bertumpuk:** tab hub (Pesanan (SO), Penjualan Saya, Keep & Pending, …) di atas judul, lalu tab Pesanan 0 / Retur 0 / Outstanding 0 di bawahnya. Keduanya bergaris bawah biru, sehingga tingkatnya tidak terbedakan. | `AppViewRouter.jsx:143` (`HubTabs`) + `StatusTabs` (`PenjualanSayaView.jsx:133`, `showZero`) | Pola UI-P05b ditambah tab tingkat dua dengan rupa yang sama |
| d | **Judul tiga kali:** bilah atas "Penjualan Saya · pesanan, retur & outstanding", tab "Penjualan Saya", dan kepala "Penjualan Saya". | `navMeta`, `hubTabs`, `PenjualanSayaView.jsx:130` | UI-P03a / UI-P05a |
| e | Pita "Angka untuk Sukacita Textile". | `PenjualanSayaView.jsx:131` | UI-P03c |
| f | Tampilan kosong berupa satu bilah tipis: "Belum ada data untuk Anda di bagian ini." | `PenjualanSayaView.jsx:174` | UI-P03f |
| g | **"Penjualan Saya" ditampilkan untuk akun Admin,** yang tidak punya penjualan sendiri. Hasilnya layar penuh angka 0. | menu atau hak lihat | **Dugaan:** menu "saya" tampil untuk peran yang tidak memakainya. Dicek di audit izin dan menu. |
| h | Judul kelompok bilah sisi "MODUL" terpotong di bawah logo saat bilah sisi digulir. | bilah sisi | Lanjutan pengamatan bilah sisi UI-P07 |

**Arah perbaikan (usulan):**
1. Saringan status dijadikan **satu kontrol**, yaitu pilihan status berjumlah atau daftar di sisi kiri. Kartu angka hanya untuk 3–4 angka yang benar-benar dipantau, tampil satu baris.
2. Perbaiki wadah kartu (satu kisi untuk semua kartu), atau buang kartu tambahan.
3. Tab tingkat dua dibuat berbeda rupa (segmen kecil), atau digabung dengan tab hub.
4. Judul sekali, tanpa pita PT, dan tampilan kosong baku (UI-P03).
5. Sembunyikan menu "Penjualan Saya" dari peran yang tidak memegang penjualan, atau beri pilihan "lihat sebagai sales". Ini perlu keputusan pemilik.

## Keputusan yang nanti perlu pemilik

- Izin menjalankan kueri agregat baca-saja di produksi (Prompt 12). **Produksi tidak disentuh tanpa izin.**
- Daftar fitur rencana yang ikut diaudit.
- Metode atau cakupan audit UI/UX bila berbeda dari usulan di atas.
- Izin commit laporan ke repo, dan cabang tujuannya.
- Arah desain (UI-P04): warna aksen tetap biru KN atau ikut aksen hangat ala Claude; bilah atas mana yang boleh
  dipindah ke bilah sisi; urutan gelombang layar yang dipindah lebih dulu.
- Fitur setengah jadi (UI-P07): lengkapi fiturnya (trip pengiriman, cetak PDF dokumen) atau ganti nama menu sesuai isi
  yang ada sekarang.
- Pusat Persetujuan (UI-P11): tempat memutus semua jenis keputusan, atau tetap indeks yang mengarahkan ke layar modul.
