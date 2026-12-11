# Rancangan: pelanggan = toko yang jelas, kepemilikan sales bertanggal, toko tanpa belanja, verifikasi toko

Tanggal 11 Des 2026 · Status: **draf untuk persetujuan pemilik** (sesudah pemeriksaan pembangun; KP-5/KP-6 dijawab pemilik) · Dasar: audit `docs/audit/skema-pelanggan-2026-12-11/`
(A = kolom pelanggan, B = rujukan pelanggan & sales, C/D = profil data dev/produksi). Standar wajib:
`docs/blueprint/02_STANDAR.md`, aturan eksekusi `docs/blueprint/00_ATURAN_EKSEKUSI.md`. Area uang: baca
`docs/finance/AUDIT_KEUANGAN_2026-11-13.md` sebelum menyentuh piutang/jurnal/titipan/insentif.

## 1. Maksud dan alasan

Klien (pemilik usaha) meminta:
1. Nama toko / brand harus jelas di ERP.
2. Sales wajib memasukkan nama toko; nama toko dan nama PIC harus beda (contoh: toko "Michi", PIC "Christine").
3. Tanpa nama toko tidak bisa order.
4. Saat order, sales mencari nama toko/brand dulu, lalu langsung terlihat dipegang sales siapa dan belanja terakhir kapan.
5. Toko tanpa penjualan dalam jangka tertentu pindah PT atau pindah sales — caranya?
6. Pindah sales di tengah jalan — caranya?
7. Cara tahu nama toko yang dimasukkan benar toko, bukan dibuat-buat.
8. Pemilik bisa melihat pergerakan toko: dalam periode tertentu toko mana tanpa pembelian dan dipegang sales siapa.

Pemilik menambahkan: **skema data tidak boleh amburadul atau salah** — dan meminta skema dicek menyeluruh. Audit menemukan
masalah fondasi (pemilik toko di empat tempat, pindah sales mengubah angka lama, umur piutang salah bila toko pindah PT,
gabung pelanggan tidak tuntas, tanpa kunci identitas toko). Fitur klien tidak boleh dibangun di atas fondasi itu.

## 2. Keputusan pemilik (11 Des 2026)

| # | Keputusan |
|---|---|
| KP-1 | Batas hari "tanpa belanja" **bisa diatur** (pengaturan), tidak terpaku 2 bulan. |
| KP-2 | Setelah toko pindah sales, angka lama (capaian, KPI, komisi) **tetap milik sales pada waktu itu** (sejalan K-21). |
| KP-3 | "Pelanggan baru" untuk KPI/bonus = toko yang **belanja pertama** di periode, bukan sekadar dibuat. |
| KP-4 | Pemeriksaan baca-saja data produksi diizinkan (dilakukan; hasil di audit D). |
| KP-5 | Toko **hanya belanja dari PT pengelolanya**. Pindah PT = PT lama berhenti melayani; di PT baru plafon kredit & harga khusus mulai dari bawaan PT itu (pengajuan baru). |
| KP-6 | Setelah toko pindah sales, piutang **pesanan lama** tetap dihitung di angka **sales pembuat pesanan** (potret pesanan) — capaian penagihan, piutang jatuh tempo per sales, KPI, beranda — sejalan aturan tagih O1-6 yang berlaku. |

## 3. Sasaran, bukan sasaran, anti-sasaran

**Sasaran**
- Satu catatan per toko dengan identitas yang bisa dicek (nama baku, HP baku, NPWP) dan aturan yang sama di semua jalur buat.
- Satu sumber pemilik toko + riwayat kepemilikan bertanggal; semua hitungan bertanggal membaca pemilik **pada tanggal
  peristiwa** atau potret pesanan.
- Satu definisi "belanja" dipakai semua pembaca.
- Toko boleh pindah sales/PT tanpa merusak piutang, akses, harga langganan, dan angka lama.
- Delapan permintaan klien terpenuhi (§6).

**Bukan sasaran (dicatat, dikerjakan terpisah bila diminta)**
- Faktur pajak tercetak memakai "Nama di faktur pajak" (temuan pajak, area lain).
- Menyambungkan `payment_profile` (metode/DP/cicilan) ke checkout — perlu keputusan pemilik tersendiri.
- Penyatuan `lot_policy` vs `enforce_single_dye_lot` (alokasi).
- Penyatuan identitas sales di kunjungan (`hr_employees.id`) — kecuali yang dibutuhkan verifikasi toko.
- Membersihkan data latihan di produksi (keputusan pemilik terpisah).

**Anti-sasaran (gagal walau "jalan")**
- Memindah toko mengubah komisi, capaian, atau umur piutang bulan lalu.
- Data kembar per PT untuk toko yang sama.
- Sales bisa "mencuri" toko sales lain lewat order, impor, atau edit.
- Aturan baru menolak pesanan yang sedang berjalan atau mengunci operasional karena data lama belum dirapikan.

## 4. Pendekatan

| Pendekatan | Isi | Untung / rugi | Pilihan |
|---|---|---|---|
| **A. Satu catatan per toko, PT pengelola bisa pindah** | `customers.entity_id` = PT pengelola; pindah PT = ganti PT pengelola + sales lewat satu pintu; uang tetap per (pelanggan, PT pesanan) | Cocok dengan pencatatan uang sekarang (saldo, profil kredit, titipan, rekening koran sudah per pelanggan × PT); tanpa data kembar; riwayat utuh. Perlu memperbaiki tempat yang menganggap PT toko = PT dokumen (B §5.1). | **Dipilih** |
| B. Satu catatan per (toko, PT), disambung `customer_group_id` | Rancangan lama (dokumen KN_17), tidak pernah dibangun | Data kembar, riwayat terpecah, pencarian ganda, gabung lintas PT dilarang; uang sudah per (pelanggan, PT) sehingga kuncinya jadi ganda | Ditolak |
| C. Biarkan PT tetap, hanya pindah sales | Pindah PT tidak didukung | Tidak memenuhi permintaan 5 | Ditolak |

## 5. Model data sasaran

### 5.1 `customers` (satu toko)

| Field | Arti / aturan | Status |
|---|---|---|
| `name` | **Nama toko / brand**. Wajib, ≥ 2 huruf, dibakukan (EYD), ≠ `pic_name` setelah baku (abaikan huruf besar, tanda baca, spasi, kata "toko/PT/CV/UD/Bapak/Ibu/Bu/Pak"). Satu brand dengan beberapa cabang = beberapa toko. | ubah (aturan) |
| `name_key` | Turunan `name` (huruf kecil, tanpa tanda, tanpa kata sapaan/badan usaha) untuk cari & cek duplikat. Ditulis satu fungsi. | **baru** (turunan, D2) |
| `pic_name`, `phone`, `email` | **PIC toko** (orang di pihak pelanggan) — satu sumber PIC. `phone` selalu bentuk baku `62…`. | ubah (sumber tunggal) |
| `contacts[]` | Kontak tambahan; pembaca "kontak penerima" memakai satu fungsi (PIC dulu). | ubah (pembaca) |
| `npwp` + `npwp_digits` | Identitas pajak; `npwp_digits` turunan untuk cek duplikat. | **baru** turunan |
| `entity_id` | **PT pengelola** toko (bukan pemilik uang). Hanya berubah lewat pintu pindah PT. | ubah (arti + pintu) |
| `assigned_sales_id` | **Satu-satunya sumber sales pemilik.** Ditulis hanya pintu kepemilikan; wajib anggota daftar sales PT pengelola; kosong hanya untuk toko "lepas" atau pelanggan umum. | ubah |
| `assigned_sales_name` | Cache tampilan, ditulis hanya oleh pintu kepemilikan (+ penyegar bila nama pengguna berubah). | ubah (penulis tunggal) |
| `sales_team[]` | Sales pendamping + porsi. PIC tim **selalu** = `assigned_sales_id` (diturunkan pintu kepemilikan). Anggota dicek ke daftar sales PT. | ubah (invarian) |
| `owner_since` | Tanggal kepemilikan sekarang dimulai. | **baru** |
| `keep_until` | Hasil keputusan "pertahankan": toko tidak dihitung tanpa belanja sampai tanggal ini. | **baru** |
| `verification` | `{status: belum|menunggu|terverifikasi|ditolak, photo_file_id, lat, lng, accuracy_m, captured_at, captured_by_id, decided_by_id, decided_at, note}` | **baru** |
| `status` | `active | inactive | merged` (satu modul enum; `blocked` lama dimigrasi skrip yang sudah ada). Pintu `assert_customer_usable()` dipakai semua jalur tulis yang memakai pelanggan. | ubah |
| `segment` | Kosakata tertutup (Retail, Wholesale, Distributor, VIP + yang dipakai). | ubah (enum) |
| `type` | **Dihentikan** (ganda dengan `segment`, 7 nilai/3 kosakata). Skrip memetakan ke `segment`. | usang |
| `sales_pic` | **Dihentikan** (teks bebas, salinan ke-4 pemilik). Pembaca dipindah ke `assigned_sales_name`. | usang |
| `customer_group_id` | **Dihentikan** (tak pernah dibaca; pendekatan B ditolak). Indeks dibuang setelah pembaca 0. | usang |
| `default_payment_term`, `user_id`/`user_name` (baca hantu), `contact_person`, `whatsapp` (baca hantu) | Dibuang dari proyeksi/pembaca. | usang |
| `created_by_id` + `created_by_name` | Ganti `created_by` campur (id/nama/email). | ubah |
| `credit_limit` | Sudah usang (CR-T1); skrip migrasi profil kredit tetap keputusan pemilik. | tetap usang |

**Indeks baru**: `(entity_id, name_key)`, `(phone)`, `(npwp_digits)` (sebagian, bila terisi), `(entity_id, assigned_sales_id, status)`,
`sales_team.sales_id`. Buang `code_1` ganda (pertahankan `uq_code`). Tidak ada indeks unik pada nama/HP (toko dengan satu
pemilik bisa berbagi HP); duplikat ditangani lewat pengecekan (§6.7).

### 5.2 `customer_owner_history` (baru)
Satu baris per masa kepemilikan: `{id, customer_id, entity_id (PT pengelola masa itu), sales_id, valid_from, valid_to (null =
sekarang), kind (buat|pindah_sales|pindah_pt|lepas|ambil|impor|lead|isi_awal|pertahankan), reason, by_id, by_name,
ref (kasus tanpa belanja / permintaan), created_at}`. Indeks unik sebagian: satu baris terbuka per pelanggan. Fungsi
`pemilik_pada(customer_id, tanggal)` dan `riwayat_pemilik(customer_id)`. Ditulis **hanya** oleh pintu kepemilikan.

### 5.3 `customer_balances` (sudah per pelanggan × PT) — tambah turunan aktivitas
`first_order_at`, `last_order_at`, `last_order_id`, `last_order_number`, `last_shipped_at`. Disegarkan saat pesanan dibuat,
batal, kedaluwarsa, ditolak, dan saat surat jalan terbit; fungsi bangun-ulang + invarian di
`scripts/verify_data_integrity.py` (D2). Toko yang belum pernah belanja tidak punya baris; pembaca memakai `owner_since` /
`created_at` sebagai patokan.

### 5.4 Satu definisi "belanja"
**Pesanan hidup**: status di luar {cancelled, draft, expired, rejected}, `order_type ≠ sample`, bukan pengganti retur,
pelanggan bukan pelanggan umum. **Tanggal** = tanggal buku WIB dari `created_at`. Satu fungsi di backend dipakai oleh:
turunan §5.3, kartu pelanggan (LTV/statistik), `top_customers`, Tanya KN "pelanggan tidak aktif", kartu tindakan follow-up
(join lewat `customer_id`, bukan nama), profitabilitas, dan laporan pergerakan.

### 5.5 Kasus tanpa belanja `customer_dormancy_cases` (baru)
`{id, customer_id, entity_id, owner_sales_id, reference_date, days_without_order, status: terbuka|dipertahankan|dipindah|
dilepas|batal, decision {by_id, at, reason, to_sales_id, to_entity_id}, created_at}`; satu kasus terbuka per pelanggan
(indeks unik sebagian). Masuk pusat persetujuan (antrean manajer) dan meja Admin Sales.

### 5.6 Permintaan pegang toko lepas `customer_claim_requests` (baru, Tahap 2)
`{id, customer_id, entity_id, requested_by_id, reason, status: diajukan|disetujui|ditolak|dibatalkan, decided_by_id,
decided_at, created_at}`; satu terbuka per pelanggan.

## 6. Perilaku per permintaan klien

### 6.1 Nama toko / brand jelas
Label tunggal **"Nama toko / brand"** di semua form dan daftar (CRM, POS, HP sales, admin, impor, ekspor). Kata benda
entitas tetap "pelanggan" (glosarium KN_32 diperbarui: "nama toko" boleh sebagai label nama dagang pelanggan; makloon "Untuk
toko" diganti "Untuk toko sendiri" agar tidak rancu).

### 6.2 Wajib & beda dari PIC
Server menolak nama kosong/terlalu pendek dan nama = PIC (pesan: "Nama toko tidak boleh sama dengan nama PIC — isi nama
toko/brand, misalnya Toko Michi, PIC Christine."). Berlaku di **satu fungsi** `create_customer()` / `update_customer()`
yang dipanggil form, impor, konversi lead, dan skrip. Konversi lead tanpa "Toko/perusahaan" meminta nama toko dulu.

### 6.3 Tanpa nama toko tidak bisa order
Pembuatan pesanan menolak pelanggan dengan nama tidak sah (pesan mengarahkan ke "Lengkapi nama toko") dan pelanggan bukan
`active`. **PT pesanan wajib = PT pengelola toko** (KP-5; pesanan khusus, sampel berbayar, dan jalur pesanan lain ikut aturan
yang sama). **Sales hanya bisa memesan untuk toko miliknya** (atau tim pendamping, atau pelanggan umum); pengguna lain butuh
akses PT pengelola. Pelanggan umum tetap untuk penjualan kasir.

### 6.4 Cari toko → pemilik + belanja terakhir
Pemilih pelanggan (POS, checkout, HP sales) mencari **semua toko aktif yang dikelola PT aktif** lewat `name_key`/kode/kota/HP
baku (halaman di server, bukan muat 3000 lalu saring di peramban). Cek duplikat saat mendaftar mencari di **semua PT**: toko
yang sudah terdaftar di PT lain tampil "Terdaftar di PT X, dipegang Y" — jalannya pindah PT, bukan catatan baru. Tiap baris: nama toko, kota, **sales pemegang**, **belanja terakhir**
(tanggal + "x hari"), lencana status verifikasi. Toko milik sales lain tampil **terkunci** (tanpa piutang/harga); toko
lepas tampil "Lepas — ajukan pegang" (Tahap 2).
```
Toko Michi · Bandung   Dipegang: Rina   · Belanja terakhir 12 Okt 2026 (60 hr)   [terkunci]
Toko Sari  · Bandung   Milik Anda       · Belanja terakhir 2 Des 2026 (9 hr)     [Pilih]
Toko Abadi · Cimahi    Lepas            · Belanja terakhir 1 Agu 2026 (132 hr)   [Ajukan pegang]
```

### 6.5 Toko tanpa belanja
- Hari tanpa belanja = hari sejak `max(belanja terakhir lintas PT, owner_since)`. Toko dihitung "tanpa belanja" bila hari itu
  ≥ batas **dan** hari ini ≥ `keep_until` (bila ada). "Pertahankan" mengisi `keep_until` = tanggal keputusan + batas, jadi
  toko yang tetap tidak belanja muncul lagi tepat satu batas sesudah keputusan.
- Pengaturan (registry, per PT pengelola, bertanggal):
  - `pelanggan.hari_tanpa_belanja` — angka hari, bawaan 60 (KP-1).
  - `pelanggan.tindakan_tanpa_belanja` — `Hanya laporan` | `Masuk antrean keputusan manajer` | `Lepas dari sales
    otomatis`; bawaan **Hanya laporan** (perilaku sekarang, 02_STANDAR §2) — pemilik menyalakan sendiri.
  - `pelanggan.hari_pengingat_sebelum` — pengingat ke sales N hari sebelum batas; bawaan 0 = mati.
- Tugas harian (scheduler, per PT, idempoten): hitung toko melewati batas → sesuai tindakan: tidak berbuat (laporan saja),
  buka kasus (§5.5) + beri tahu manajer & sales, atau lepas otomatis (pintu kepemilikan `kind=lepas`, masuk antrean
  "Pelanggan tanpa sales").
- Keputusan manajer di kasus: **Pertahankan** (alasan wajib, `keep_until` = hari ini + batas), **Pindah sales**, **Pindah PT**
  (sales tujuan wajib di daftar sales PT tujuan), **Lepas**.

### 6.6 Pindah sales / PT di tengah jalan
Satu pintu `pindah_pengelola(customer, to_sales_id, to_entity_id?, reason, kind, by)`:
- izin `sales_force.assign` + akses PT asal dan tujuan; alasan wajib; status pelanggan harus `active`;
- tutup baris riwayat terbuka, buka baris baru, tulis `assigned_sales_id/name`, PIC `sales_team`, `owner_since`,
  `entity_id` (bila pindah PT; titipan lama ditangani `customer_deposit_service` seperti sekarang);
- beri tahu sales lama & baru; jejak audit.
Dipakai oleh tombol "Pindah Sales" (detail pelanggan), meja Admin Sales, kasus tanpa belanja, permintaan pegang, impor
(pelanggan yang sudah ada **tidak** diganti pemiliknya diam-diam: impor melaporkan selisih, perubahan pemilik lewat pintu ini),
dan konversi lead. PATCH tidak lagi menerima `entity_id`, `assigned_sales_*`, `sales_pic`.
**Angka lama** (KP-2): pesanan lama tetap milik `sales_attribution` pesanan; semua hitungan yang kini membaca pemilik sekarang
(B §3: Capaian piutang & pelanggan baru, KPI `bonus_new_customer`, komisi aturan lama, profitabilitas, beranda) dipindah ke
potret pesanan atau `pemilik_pada(tanggal)`. **Piutang per sales** (capaian penagihan & piutang jatuh tempo di insentif, KPI
piutang, beranda) dihitung **per pesanan** dengan potret `sales_attribution` (termasuk porsi tim), bukan per toko × pemilik
sekarang (KP-6); `pemilik_pada(tanggal)` dipakai hanya untuk hal yang tidak punya pesanan (mis. jumlah toko dipegang pada
tanggal). Penagihan pesanan lama tetap aturan O1-6 yang berlaku.

### 6.7 Toko asli, bukan karangan
- **Cek duplikat** saat buat/ubah/impor/lead: HP baku sama (pengaturan `pelanggan.hp_kembar`: Biarkan / Beri peringatan /
  Tolak; bawaan Beri peringatan), NPWP sama (pengaturan `pelanggan.npwp_kembar`, pilihan sama, bawaan Beri peringatan —
  cabang satu usaha biasanya berbagi NPWP), nama baku + kota mirip (peringatan). Peringatan menampilkan toko yang sudah ada +
  pemegangnya, tanpa detail uang; melanjutkan peringatan wajib alasan (tercatat).
- **Foto depan toko + titik lokasi** dari HP sales saat daftar (kamera + GPS peramban); pengaturan
  `pelanggan.wajib_foto_lokasi` (bawaan mati). Tersimpan di `verification`.
- **Persetujuan** Admin Sales / manajer (izin baru, mis. `customer.verify` sesuai kosakata aksi standar):
  `pelanggan.verifikasi_sebelum_order` (bawaan mati, bertanggal). Bila nyala, toko yang **didaftarkan sesudah tanggal
  berlaku** pengaturan dan `verification.status ≠ terverifikasi` tidak bisa dipesan (pesan jelas); toko lama tidak terkunci
  (bisa diverifikasi menyusul lewat antrean). Antrean verifikasi di pusat persetujuan.
- **Pelanggan baru (KP-3)**: KPI/bonus "pelanggan baru" = toko dengan `first_order_at` (min lintas PT) di periode, dikreditkan
  ke sales potret pesanan pertama itu. Toko tanpa belanja tidak pernah memberi bonus.

### 6.8 Laporan pergerakan pelanggan
Tab **"Pergerakan pelanggan"** di hub CRM (≤ 6 tab, 02_STANDAR §4):
- Saringan: PT, sales, periode / hari tanpa belanja (bawaan = pengaturan), status (aktif belanja / tanpa belanja / lepas /
  baru).
- Ringkasan per sales: toko dipegang, belanja dalam periode, tanpa belanja, baru (belanja pertama), dipindah masuk/keluar.
- Daftar toko: nama, kota, sales, PT, belanja terakhir, hari tanpa belanja, nilai belanja periode, status kasus.
- Riwayat pindah dalam periode (dari `customer_owner_history`).
- Ekspor CSV (lewat registry ekspor, cakupan baris sales). Tanya KN "Pelanggan tidak aktif" memakai fungsi yang sama + kolom
  sales + saringan sales.

## 7. Tahap 1 — fondasi skema (dikerjakan dulu)

| ID | Perbaikan | Sumber audit |
|---|---|---|
| F1 | Satu `create_customer()`/`update_customer()` (form, impor, lead, skrip); aturan nama, PIC, HP/NPWP baku, `name_key`, cek duplikat; PATCH bertipe (`CustomerPatch`), alamat lewat endpoint per alamat dengan tepat satu alamat utama; impor tidak menimpa pemilik/PIC/HP diam-diam dan menggeser nomor urut kode | A-K3, A-P1/P3/P4/P6, B-15 |
| F2 | Pintu kepemilikan tunggal + `customer_owner_history` + `owner_since`; invarian PIC tim = pemilik; cek daftar sales PT; hentikan `sales_pic`; PATCH tanpa field kepemilikan/PT | A-K2, A-P8/P9 |
| F3 | Hitungan bertanggal memakai potret pesanan / `pemilik_pada`; piutang per sales per pesanan (KP-6); "pelanggan baru" = belanja pertama (KP-3) | B-4, B-11, KP-2/3/6 |
| F4 | Satu definisi belanja + turunan aktivitas di `customer_balances` + pembaca disatukan | B-6, B §4 |
| F5 | PT: pesanan hanya di PT pengelola (KP-5); umur piutang & turunannya per PT pesanan (riwayat PT lama tetap di laporan PT lama); akses baca PT lama selama ada pesanan/saldo di PT itu (pola `pihak_milik_pt`); status kredit per PT; harga langganan per (pelanggan, PT); daftar tagih per PT pesanan | B-3, B-7, B-8, B §5.1, KP-5 |
| F6 | Status konsisten: `assert_customer_usable()`, pemilih/daftar menyaring, tombol Nonaktifkan admin diperbaiki, antrean "tanpa sales" menyaring merged | A-P2, B-24 |
| F7 | Gabung pelanggan menyeluruh: daftar rujukan eksplisit (koleksi × field termasuk bersarang), titipan lewat `customer_deposit_service`, saldo/profil kredit digabung bukan dipindah, rujukan jurnal tidak ditulis ulang tetapi dibaca lewat alias `merged_into` di rekening koran & buku pembantu, kunci dilepas di `finally`; pratinjau menghitung semuanya | A-K1, B-1/2/13 |
| F8 | Akses: `create_order` cek kepemilikan & akses PT; tambah alamat cek akses; ekspor pelanggan dengan cakupan baris | A, B-8 |
| F9 | Bug: konversi lead tanpa alamat → pesanan galat; nama sales di daftar pelanggan HP; pesanan memakai alamat utama | temuan awal, A-P6 |
| F10 | Dokumen: `ENTITY_REGISTRY` (customers, koleksi baru, 7 koleksi perujuk), `KN_17`, `KN_13`, `KN_32` | A-S13, B-15 |
| F11 | Skrip data (H3, `--cek` bawaan / `--terapkan`, idempoten, dijalankan pemilik): isi-awal `sales_attribution` pesanan lama, baris awal riwayat pemilik, turunan aktivitas, `name_key`/`phone`/`npwp_digits`, `type`→`segment`, `created_by_id`, laporan duplikat & toko tanpa pemilik | B-5, A-S1/S3, C, D |

## 8. Tahap 2 — fitur klien
| ID | Fitur |
|---|---|
| T1 | Label "Nama toko / brand", pesan aturan, pemilih pelanggan baru (§6.4), pembatasan order (§6.3) |
| T2 | Pengaturan + tugas harian + kasus tanpa belanja + keputusan manajer (§6.5) |
| T3 | Pindah sales/PT dari detail & meja Admin Sales lewat pintu F2, notifikasi; permintaan pegang toko lepas (§5.6) |
| T4 | Verifikasi toko: cek duplikat di UI, foto + lokasi di HP sales, antrean verifikasi, pengaturan (§6.7) |
| T5 | Tab "Pergerakan pelanggan" + ekspor + Tanya KN diselaraskan (§6.8) |

## 9. Kriteria terima (ringkas)
- Membuat pelanggan dengan nama kosong / nama = PIC ditolak di **semua** jalur (form, PATCH, impor, lead) — diuji.
- Memindah toko A→B (sales dan/atau PT) tidak mengubah: komisi & capaian periode lalu, umur piutang PT lama, rekening koran,
  akses penagih PT lama, harga langganan — diuji dengan angka hitung tangan.
- Sales tidak bisa membuat pesanan untuk toko sales lain (403) dan tidak bisa mengubah pemilik lewat PATCH/impor.
- "Belanja terakhir" sama di pemilih, kartu, laporan, Tanya KN untuk set pesanan uji yang memuat draf/batal/kedaluwarsa/sampel.
- Toko melewati batas: tiga nilai pengaturan tindakan menghasilkan perilaku masing-masing; PT lain tak terpengaruh.
- Gabung pelanggan dengan titipan, saldo dua PT, produk eksklusif, dan baris jurnal: tidak ada rujukan tertinggal, rekening koran
  utuh, uji ujung-ke-ujung.
- Skrip H3: `--cek` tidak menulis; `--terapkan` idempoten; diuji di data acuan.
- Gate & uji: tests_mem untuk aturan, tests nyata untuk indeks unik/balapan; gate `--quick` tanpa pelanggaran baru.

## 10. Yang diserahkan ke pembangun
Nama endpoint & modul, susunan layar dalam batas 02_STANDAR §4, nama izin baru sesuai kosakata aksi, urutan unit dalam tahap,
cara menyimpan foto (pola unggahan yang ada), dan rincian alias jurnal gabung (setelah membaca AUDIT_KEUANGAN).

## 11. Keputusan perancang (bisa dikoreksi pemilik)
1. Pendekatan A (satu catatan per toko, PT pengelola bisa pindah).
2. Jam tanpa belanja dihitung per toko; karena toko hanya belanja di PT pengelola (KP-5), riwayat PT lama tetap dihitung,
   dan pindah PT/sales memulai jam dari `owner_since`.
3. Satu isian nama toko/brand (tanpa kolom brand terpisah).
4. Bawaan pengaturan mengikuti 02_STANDAR (perilaku sekarang / paling longgar): tindakan = Hanya laporan; foto/lokasi &
   verifikasi sebelum order = mati (dan hanya berlaku untuk toko baru sesudah dinyalakan); HP kembar & NPWP kembar = Beri
   peringatan (cabang bisa berbagi NPWP).
5. Pelanggan umum (walk-in) tetap untuk kasir.
6. Rujukan jurnal tidak ditulis ulang saat gabung (alias), demi jejak buku.
