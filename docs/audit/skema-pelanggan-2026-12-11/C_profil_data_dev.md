# Audit C — Profil data pelanggan (DB dev `test_database`, hanya baca)

Tanggal: 11 Des 2026. Sumber: kueri baca-saja lewat `kn-dev-backend-1` (skrip di scratchpad `data-profil/p1.py`, `p2.py`).
Basis: 15 `customers`, 47 `sales_orders` dengan `customer_id` (49 total pesanan menurut ringkasan), 0 `crm_leads`, 27 `users`, 3 `business_entities`.
Nomor telepon/email tidak ditulis penuh. Ini data acuan dev — hasil kecil dan sangat seragam (data demo + 7 pelanggan latihan), jadi
masalah di bawah adalah **bentuk data yang bisa muncul**, bukan prevalensi produksi.

## 1. Cakupan field `customers` (N=15)

Dokumen tidak seragam: **3 pelanggan seed lama (CUST-0001..0003) kekurangan 20+ kunci** yang ada di 12 lainnya.

| Kelompok field | Kondisi |
|---|---|
| Terisi semua 15 | id, code, name, pic_name, phone, type, city, status, entity_id, addresses, created_at, created_by |
| Hilang di 3 seed | assigned_sales_id, assigned_sales_name, sales_pic, sales_team, contacts, segment, credit_limit, country/_code, province/_code, city_code, location_status, enforce_single_dye_lot, payment_profile, lot_policy, customer_group_id, npwp, tags, district/_code, postal_code, allocation_policy |
| Ada tapi kosong di 12 | customer_group_id `""` (12), lot_policy `""` (12), npwp `""` (12), district/district_code/postal_code `""` (12), tags `[]` (12), allocation_policy `{}` (12), email `""` (12; hanya 3 terisi), city_code `""` (2) |
| Tak pernah ada | `shared_walk_in` (0 dari 15), `default_payment_term` (0), `tax_profile` (0), `source_lead_id` (0), `titipan_per_pt` (0) |
| Hanya data latihan | training_batch/peserta/role (7) — kolom sisa pelatihan 18 Nov di dokumen pelanggan |
| `hygiene_applied_at` | hanya di 3 seed (jejak skrip pembersihan lama) |

Varian tipe: tidak ada campuran tipe per field (semua string/list/dict/bool/int konsisten). `credit_limit` int `0` di 12, tak ada di 3 (benar-benar usang).

Sub-kunci: `addresses[]` 15 dokumen, tiap alamat 1 buah; 12 beralamat lengkap (kunci lokasi), 3 seed hanya kunci dasar. `contacts[]` ada di 12 (tiap 1 kontak, email kosong), **tidak ada di 3 seed**. `sales_team[]` di 12: tiap satu `role=pic`, `split_pct=100`.

## 2. Himpunan nilai enum

| Field | Nilai (jumlah) |
|---|---|
| status | `active` (15). Tidak ada inactive/merged/blocked |
| type | Wholesale 8, Distributor 2, Retailer 1, Boutique 1, Wholesaler 1, Retail 1, VIP 1 — **7 nilai, 3 kosakata tercampur** ("Wholesale" vs "Wholesaler", "Retail" vs "Retailer") |
| segment | Wholesale 8, Distributor 2, Retail 1, VIP 1, (tak ada) 3. Untuk 12 pelanggan `segment` == `type` persis (duplikasi); 3 seed punya type tanpa segment |
| lot_policy | `""` (12), tak ada (3). Tak ada nilai bermakna; `enforce_single_dye_lot=False` (12) |
| entity_id | ent_ksc 11, ent_kanda 2, ent_917dd5f845cf 2 — semua valid terhadap `business_entities` |
| shared_walk_in | tak ada di 15 pelanggan |
| city | Kota Bandung 9, Jakarta 3, Denpasar 1, Surabaya 1, **Kabupaten Bandung 1** (campur bentuk "Kota X"/"X") |
| customer_group_id | `""` 12, tak ada 3 |
| kode | `CUST-NNNN` berurutan, unik, format seragam |

## 3. Nama, PIC, duplikat

| Cek | Hasil |
|---|---|
| name kosong | 0 |
| name == pic_name (spasi/huruf besar kecil; kata toko/pt/cv/ud dibuang) | 0 |
| pic_name termuat di dalam name | 0 |
| Telepon dobel (digit ternormalisasi) | 0 |
| Nama dobel dalam PT yang sama / lintas PT | 0 / 0 |
| Satu PIC memegang >1 toko | 1 kasus: "Bu Peserta 88" untuk CUST-0014 dan CUST-0015 (sah, tapi aturan "toko ≠ PIC" tak menangkapnya) |
| Pola nama aneh | 7 nama berawalan "Latihan NN · ..." (sisa pelatihan 18 Nov) — mencemari pencarian toko; "PT Fashion Ibukota" memuat badan hukum di nama |
| Nama toko berbentuk panggilan ("Pak/Bu/Ko") | hanya di pic_name (Pak Hendra, Bu Lina, Ko Ahong...). pic_name tidak dipisah dari sapaan |

Catatan: karena seluruh nama sudah berbeda dari PIC di data ini, aturan "nama toko ≠ PIC" tidak akan menolak data yang ada; tetapi impor lama (pic_name bawaan = name) bisa menghasilkan pelanggaran baru.

## 4. Pemilik / sales

Roster penerima komisi (`sales_roster`, dijalankan nyata): ent_ksc = {Bima Saputra `user_55416a148502`, Ayu Marketing `user_sales_01`}; ent_kanda = {Citra Lestari}; ent_917dd5f845cf = {Dimas Prakoso}.

| Cek | Hasil |
|---|---|
| Pelanggan **tanpa pemilik** (assigned_sales_id kosong/tak ada) | **3** — CUST-0001 Toko Kain Sejahtera, CUST-0002 Butik Bali Indah, CUST-0003 Moda Surabaya Fashion (seed lama, semua ent_ksc) |
| Pemilik tak ada di `users` / nonaktif | 0 / 0 |
| Pemilik bukan di roster PT pelanggan | 0 |
| assigned_sales_id vs sales_team pic vs sales_pic vs assigned_sales_name tak sepakat | 0 (keempat sepakat di 12 pelanggan) |
| Nama sales di pelanggan beda dari nama user sekarang | 0 |
| Split sales_team != 100 | 0 |

Sebaran pemilik: Ayu Marketing 7 (CUST-0009..0015), Bima 1, Citra 2, Dimas 2, tanpa pemilik 3. Empat salinan sales konsisten hanya karena semuanya ditulis bersama; risiko drift tetap ada tetapi belum terwujud di data ini.
Pelanggan tanpa pemilik **sudah punya pesanan**: CUST-0001 (1 pesanan, `sales_id=user_sales_01`) dan CUST-0002 (1 pesanan, `sales_id=user_sales_01`) → itulah 2 dari 47 pesanan yang `sales_id` != pemilik pelanggan (45 sama). Artinya "sales pemilik toko" dan "sales yang menjual" sudah bisa berbeda.

## 5. Alamat & lokasi

| Cek | Hasil |
|---|---|
| addresses kosong | 0 |
| Alamat primer != 1 | 0 (semua tepat 1) |
| city pelanggan != city alamat primer | 0 |
| recipient_name alamat primer != pic_name | 0 (semua sama = salinan pic_name) |
| telepon alamat != telepon pelanggan | 0 |
| contacts[0].name != pic_name | 0 di 12; `contacts` tidak ada di 3 seed |
| Alamat tanpa kecamatan/kode pos | 12 dari 12 yang berkunci lokasi: `district`, `district_code`, `postal_code` selalu kosong |
| `city_code` kosong | 2 |

Seluruh pelanggan hanya satu alamat — skenario multi-alamat/recipient berbeda belum teruji oleh data.

## 6. Kredit, blokir, kelompok

credit_limit 0 di 12, tak ada di 3 (tak ada yang non-nol). Status blocked/merged: 0. `customer_group_id` bermakna: 0. `payment_profile` ada di 12 (tempo NET30), tak ada di 3 seed.

## 7. Referensi ke pelanggan

Koleksi yang membawa `customer_id` (diketahui lewat sampel): sales_orders 47, fact_sales_lines 53, fact_shipment_sales 43, payment_plans 43, payment_codes 43, fact_collections 35, ar_receipts 33, fact_ar_daily 33, customer_balances 15, credit_profile_requests 12, inspections 8 (customer_id kosong semua), sales_returns 3, special_orders 3, bank_statement_lines 2, hr_visits 2, bank_match_rules 2 (kosong), finance_cases 1 (kosong).

| Cek | Hasil |
|---|---|
| customer_id menunjuk pelanggan tak ada | 0 di semua koleksi |
| menunjuk pelanggan `merged` | 0 (tak ada merged) |
| entity_id dokumen != entity_id pelanggan | 0 di semua koleksi |
| `customer_name` snapshot pesanan != nama pelanggan sekarang | 0 (belum ada rename) |
| `customer_id` kosong string | inspections 8, bank_match_rules 2, finance_cases 1 (kolom opsional; wajar tetapi bukan referensi valid) |

Dengan data ini integritas referensial bersih; risiko baru muncul setelah ada rename/pindah PT/merge (snapshot nama, entity_id SO, balances unik per (pelanggan, PT)).

## 8. "Belanja terakhir" per pelanggan (pesanan)

Status pesanan yang ada: done 38, expired 4, shipped 2, confirmed 2, in_progress 2, picked 1 — **tidak ada draft/cancelled** di data. Semua pesanan bertanggal **18 Nov 2026** (23 hari lalu), jadi tak ada toko yang melewati ambang "2 bulan tanpa penjualan".

| Pelanggan | Jml pesanan | Terakhir (semua) | Terakhir (kecuali draft/cancelled) | Terakhir terkirim (`delivered_at`) | Status |
|---|---|---|---|---|---|
| CUST-0001 Toko Kain Sejahtera | 1 | 2026-11-18 | 2026-11-18 | 2026-11-18 | done |
| CUST-0002 Butik Bali Indah | 1 | 2026-11-18 | 2026-11-18 | tidak ada | confirmed |
| CUST-0003 Moda Surabaya Fashion | 0 | - | - | - | - |
| CUST-0004 Konveksi Maju Bersama | 1 | 2026-11-18 | 2026-11-18 | tidak ada | shipped |
| CUST-0005 CV Garmen Soreang Jaya | 1 | 2026-11-18 | 2026-11-18 | tidak ada | **expired** |
| CUST-0006 Toko Tekstil Pasar Baru | 5 | 2026-11-18 | 2026-11-18 | 2026-11-18 | expired 3, confirmed 1, done 1 |
| CUST-0007 PT Fashion Ibukota | 1 | 2026-11-18 | 2026-11-18 | tidak ada | shipped |
| CUST-0008 Konveksi Tanah Abang Makmur | 1 | 2026-11-18 | 2026-11-18 | tidak ada | picked |
| CUST-0009..0013 (Latihan 61/62/85/86/87) | 6 tiap toko | 2026-11-18 | 2026-11-18 | 2026-11-18 | done 6 |
| CUST-0014 Latihan 88 Toko Kain | 0 | - | - | - | - |
| CUST-0015 Latihan 88 Toko Rekon | 6 | 2026-11-18 | 2026-11-18 | 2026-11-18 | done 6 |

Pelajaran untuk definisi "belanja terakhir":
* Mengecualikan hanya draft/cancelled **tidak cukup**: status `expired` (reservasi kedaluwarsa, 4 pesanan) tetap dihitung, sehingga CUST-0005 tampak "belanja 18 Nov" padahal satu-satunya pesanannya expired dan tak pernah terkirim.
* Tanggal pesanan (`created_at`) vs tanggal kirim (`delivered_at`) berbeda hasilnya: 6 pelanggan yang pesanannya masih confirmed/shipped/picked tidak punya `delivered_at`.
* 2 pelanggan tidak pernah punya pesanan (CUST-0003, CUST-0014) — tampilan harus punya keadaan "belum pernah belanja"; untuk laporan "tanpa penjualan 2 bulan" perlu memakai `created_at` pelanggan sebagai pembanding agar toko baru tidak langsung dianggap mati.
* Semua pesanan tiap toko dibuat oleh satu sales; data belum menguji toko yang berganti sales.

## 9. crm_leads

Koleksi `crm_leads` **tidak ada / 0 dokumen** (tidak ada koleksi bernama lead/crm sama sekali di DB dev). Stage, lead terkonversi, dan company kosong: tidak dapat diprofil. Jalur konversi lead (name = company||name, addresses: []) tidak tercermin di data; tidak ada pelanggan dengan `source_lead_id`.

## 10. Ringkasan masalah data terpenting

1. 3 pelanggan seed (CUST-0001..0003) tanpa pemilik sales dan tanpa 20+ kunci (contacts, sales_team, segment, payment_profile, lokasi) — dokumen skema tidak seragam; 2 di antaranya sudah punya pesanan atas `sales_id` yang bukan pemilik.
2. Kosakata `type` tercampur (7 nilai: Wholesale/Wholesaler, Retail/Retailer, Boutique, VIP, Distributor) dan `segment` menduplikasi `type` pada 12 dari 15.
3. Kunci mati/duplikat: `credit_limit` (0 atau hilang), `customer_group_id` (`""`), `lot_policy` (`""`), `default_payment_term`, `tax_profile`, `shared_walk_in`, `source_lead_id` tidak pernah terisi.
4. Empat salinan sales (id, nama, sales_pic, sales_team) konsisten sekarang, tetapi tak ada yang menjaga sinkron saat reassign.
5. Kolom lokasi `district`, `district_code`, `postal_code` kosong di semua pelanggan; `city` tercampur ("Kota Bandung" vs "Kabupaten Bandung" vs "Jakarta").
6. `recipient_name` alamat dan `contacts[0]` selalu salinan pic_name; satu PIC bisa memegang dua toko (CUST-0014/0015).
7. 7 nama pelanggan berawalan "Latihan NN ·" dan kolom `training_*` di dokumen pelanggan — sisa pelatihan yang mencemari pemilih toko.
8. "Belanja terakhir": status `expired` (4 pesanan) bukan draft/cancelled sehingga lolos filter; perlu daftar status penjualan sungguhan atau `delivered_at`; 2 pelanggan tanpa pesanan sama sekali.
9. Referensi bersih: 0 yatim, 0 merged, 0 beda PT, 0 snapshot nama beda — tetapi belum pernah diuji rename/pindah PT/merge; `crm_leads` kosong sehingga jalur konversi tak tervalidasi.
10. Semua pesanan bertanggal 18 Nov dan semua toko aktif; tak ada data untuk menguji ambang "2 bulan", blokir, merged, atau pindah sales.
