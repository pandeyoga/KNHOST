# Audit A — Skema koleksi `customers` (matriks field lengkap)

* Tanggal: 11 Des 2026 · HEAD `deb145de` · baca-saja (tidak ada kode diubah, tidak ada kueri ke database).
* Dasar: `temuan-awal.md` (tidak diulang kecuali ada bukti tambahan/koreksi), `ENTITY_REGISTRY.md` §customers
  (baris 1918–1957), `docs/blueprint/02_STANDAR.md` §5 (D1–D9) dan §7.
* Metode: semua `insert/update/find_one_and_update/$set/$inc/$push/$unset` ke `customers` di `backend/` dan `scripts/`
  (non-tes) + penulis generik `db[koleksi]` yang bisa menyentuh `customers` + pembaca backend (`.get()`, proyeksi,
  kueri) + pembaca frontend (`frontend/src`). Uji (`tests/`, `tests_mem/`, `backend_test_*`) tidak dihitung sebagai
  penulis/pembaca.
* Label: **BARU** = tidak ada di temuan awal · **DIKETAHUI+** = sudah diketahui, di sini ditambah bukti/koreksi.

## 0. Ringkasan

Verdict per baris matriks (§1; kunci lokasi tingkat atas dihitung satu baris, begitu juga `tax_profile.*`, `hygiene_*`,
`training_*`, dan sub-kunci `payment_profile` selain `term_days`):

| Verdict | Jumlah | Baris |
|---|---|---|
| OK | 18 | `id`, `entity_id`, `enforce_single_dye_lot`, `lot_policy`, `tags`, `payment_profile.term_days`, `created_at`, `addresses[].id`, `addresses[].label`, `addresses[].address`, `tax_profile.*`, `titipan_per_pt`, `titipan_rev`, `titipan_menunggu`, `titipan_pemetaan`, `saga_lock`, `hygiene_*`, `training_*` |
| DUPLICATE | 12 | `pic_name`, `phone`, `email`, `type`, `city`, kunci lokasi tingkat atas, `credit_limit`, `sales_pic`, `contacts[]`, `addresses[].recipient_name`, `addresses[].phone`, lokasi di `addresses[]` |
| DRIFT-RISK | 3 | `assigned_sales_name`, `sales_team[]`, `deposit_balance` |
| INCONSISTENT | 9 | `code`, `name`, `segment`, `npwp`, `assigned_sales_id`, `status`, `created_by`, `updated_at`, `addresses[].is_primary` |
| DEAD | 9 | `sales_team[].user_id/user_name`, `payment_profile.{allowed_methods, default_method, dp_percent, installment_count, installment_interval_days}`, `default_payment_term`, `customer_group_id`, `source_lead_id`, `merged_at/merged_by/merge_reason`, `merged_customers[]`, `contact_person`, `whatsapp` |
| UNDOCUMENTED | 5 | `location_status`, `allocation_policy`, `shared_walk_in`, `merged_into`, `merge_lock` |

Temuan terberat yang **BARU**: penggabungan pelanggan meninggalkan titipan, baris jurnal per pihak, produk eksklusif,
dan aturan khusus pelanggan pada pelanggan sumber yang sudah `merged` (§7 K1); kepemilikan punya dua sumber yang dibaca
berbeda dan dua jalur tulis memecahnya (§7 K2); impor mencocokkan nama mentah sementara perapian boot menulis ulang nama
sehingga impor ulang melahirkan duplikat (§7 K3); kode impor bebas tidak menggeser deret nomor sehingga `POST /customers`
kelak 500 (§7 P1); tombol "Nonaktifkan" di Impor/Ekspor & Status memanggil `DELETE /api/customers/{id}` yang tidak ada (§3).

---

## 1. Matriks field

Kolom: **Penulis** (file:baris) · **Pembaca** (contoh, file:baris; FE = `frontend/src/...`) · **Tipe/nilai/wajib/validasi**
· **Idx** (indeks) · **Reg** (tercatat di blok customers `ENTITY_REGISTRY.md`: Y = ya, E = di tempat lain di registry,
T = tidak) · **Verdict**.

Singkatan penulis: **C** = `routers/customers.py:101-202` (buat), **P** = `routers/customers.py:221-309` (PATCH),
**A** = `routers/customers.py:325-339` (tambah alamat), **R** = `routers/crm.py:100-137` (reassign), **M** =
`services/customer_merge_service.py:65-99` (gabung), **I** = `routers/admin.py:203-326` (impor), **L** =
`services/crm_omnichannel_service.py:140-195` (konversi lead), **B** = `bootstrap.py:200-226`, **S** =
`seed_realistic.py:860-934`, **U** = `backend/scripts/uat24_f0_data.py:31-73`, **H** = `services/data_hygiene_service.py`,
**T** = `services/customer_deposit_service.py`, **K** = `scripts/komisi/skenario_kb0.py:63-66`.

### 1a. Identitas & jejak

| Field | Penulis | Pembaca | Tipe · nilai · wajib · validasi | Idx | Reg | Verdict — catatan |
|---|---|---|---|---|---|---|
| `id` | C:155 `new_id("cust")`; I:310; L:165; U:62; B/S id tetap (`cust_toko_kain`); K `cus_kb0_*` | semua jalur `{"id":…}`; `_id` tidak pernah dipakai (selalu diproyeksi keluar) | str `cust_`+12 hex (`core_utils.py:172`) | `uq_id` unik parsial (`indexes.py:641`, `:774`) | Y | **OK** — `id`/`_id` konsisten. Awalan bisa berbeda di data skrip (`cus_kb0_`). |
| `code` | C:124 (`next_doc_number`, atomik `$inc`); L:163; U:60; I:239/310 (**kode bebas dari CSV, di-upper**); B/S hard-coded `CUST-0001..5`; K **tanpa kode** | FE `CustomerList.jsx:167`, `PosStartGate.jsx:55`; `customer_statement_service.py:115`; `color_card_pdf.py:75`; `routers/documents.py:421`; impor cocok `admin.py:257,263` | str `CUST-NNNN` (`doc_number_kinds.py:160`, deret **bersama** lintas PT, `locked`) | `code_1` + `uq_code` unik parsial (`indexes.py:404`, `:599`, `:922-931`) — dua indeks pada field sama | Y | **INCONSISTENT** — sumber/format beda per jalur; kode impor tidak menggeser `number_sequences` (deret disemai sekali, `doc_numbering_service.py:176-185`) → bentrok `uq_code` kelak (§4, §7 P1). **BARU** |
| `created_by` | C:187 nama aktor; I:315 nama; L:182 nama; B `"seed"`; S `"user_admin_01"` (**id**); U `"uat24_f0_data"` | tidak ditemukan pembaca bermakna | str — campur nama/ID/label skrip; tidak ada `created_by_id` | — | Y | **INCONSISTENT** — identitas pembuat tidak bisa dipakai untuk "toko milik siapa sejak kapan". **BARU** |
| `created_at` | C:188; I:316; L:183; U; B/S (`ago()`) | urut daftar `customers.py:75,82,89`; pelanggan baru `incentive_achievement.py:488-497`; antrean `work_desk_service.py:431` | str ISO UTC | — | Y | **OK** |
| `updated_at` | P:275; A:333; R:131; M:94/97; T (semua `ubah`); H:195; I:305 (hanya cabang ubah); U | proyeksi `crm.py:128` saja | str ISO | — | T | **INCONSISTENT** — tidak ditulis saat buat (C, I-buat, L, B, S). **BARU** |

### 1b. Nama & kontak (nama toko, PIC)

| Field | Penulis | Pembaca | Tipe · nilai · wajib · validasi | Idx | Reg | Verdict — catatan |
|---|---|---|---|---|---|---|
| `name` | C:157 `nama_usaha`; P:245-246 `nama_usaha`; I:235/304/312 **mentah**; L:167 `company‖name‖"Pelanggan Baru"` **mentah**; B/S/U/K mentah; H boot (`data_hygiene_service.py:17,68-90`) menulis ulang `nama_usaha` | snapshot `customer_name` SO `sales_orders.py:703`; cari `customers.py:71`; urut `:65`; impor cocok `admin.py:257-258`; skrip mencari per nama `seed_demo_transaksi_kn.py:60`, `latih_keuangan/konteks.py:93`, `seed_demo_lengkap_kn.py:271`, `uat24_f0_data.py:36`; cek badan usaha grup `customers.py:111,279-283` | str; skema wajib tapi boleh `""` (diketahui) | **tidak ada** | Y | **INCONSISTENT** — normalisasi tergantung jalur; dipakai sebagai kunci identitas oleh impor & skrip padahal tidak unik dan berubah diam-diam oleh perapian boot (§4, §7 K3). DIKETAHUI+ |
| `pic_name` | C:158 `nama_orang`; P:247-248; I:252/304/312 (bawaan = `name` bila kolom tak ada); L:168 `lead.name`; U `""`; H boot | dokumen cetak `inventory_service.py:377,391`; FE `Customer360Panel.jsx:291`, `AdminView.jsx:191`; cari `customers.py:71` | str; wajib di C (`:114`), tidak di P/I/L/U | — | Y | **DUPLICATE** — salinan di `contacts[0].name` dan `addresses[].recipient_name` (diketahui). Tambahan: impor-ubah menimpa PIC asli dengan nama toko bila kolom `pic_name` tidak ada (`admin.py:252,304`). DIKETAHUI+ |
| `phone` | C:159 (`PhoneStr` → `62…`, `schemas.py:92`); P:249-253 `phone_id`; I:253 **mentah**; L:169 **mentah** (`strip` saja); B/S `08…`; U `""`; H boot `phone_id` | `logistics_service.py:120` (cadangan sesudah `contacts`); `delivery_service.py:173` (utama, sebelum `contacts`); `special_orders.py:278`; FE `Customer360Panel.jsx:291`; cari `customers.py:71` | str; wajib di C (`:116`) | — | Y | **DUPLICATE** — salinan di `contacts[0].phone`/`addresses[].phone`; format campur `62…`/`08…` sampai boot berikutnya → cari "0812…" tidak menemukan data `62812…`. **BARU** (bagian format) |
| `email` | C:160; P; I:254/312; L:170; B/S | `lot_trace_service.py:185`; `special_orders.py:277`; impor cocok `admin.py:258` (peka huruf besar) | str; **tanpa validasi format/huruf kecil di semua jalur** | — | Y | **DUPLICATE** — salinan di `contacts[0].email` hanya saat buat. **BARU** (validasi) |
| `contacts[]` `{name, role, phone, email, is_primary}` | C:150-153 (dari `pic_name` **mentah**, bukan hasil `nama_orang`); P (diizinkan, FE tidak mengirim); M:91 `$push` kontak sumber (bisa dua `is_primary`); S:927-929; U `[]`; L `[]`; H boot | `logistics_service.py:116-117` (kontak utama **didahulukan**); `delivery_service.py:175-178` (**cadangan** sesudah `phone`/`whatsapp`); FE `Customer360Panel.jsx:287-291` (tampil kontak dulu, `pic_name` hanya bila kosong) | list; `ContactInfo` (`schemas_crm.py:11-17`) hanya saat buat; PATCH tak bertipe | — | Y | **DUPLICATE** — sesudah PIC diubah lewat form, kartu 360 & surat jalan tetap memakai kontak lama; dua pembaca memakai urutan prioritas berlawanan. DIKETAHUI+ |
| `sales_pic` | C:169 (`assigned_name ‖ payload.sales_pic`); P:233 (teks bebas); R:131; L:178; S:922; U:40 | hanya cadangan tampilan FE `AdminView.jsx:194` | str bebas | — | Y | **DUPLICATE** dari `assigned_sales_name` (diketahui). |
| `contact_person` | **tidak ada penulis** | `lot_trace_service.py:185-191` | — | — | T | **DEAD** (dibaca, tidak pernah ditulis; seharusnya `pic_name`). **BARU** |
| `whatsapp` | **tidak ada penulis** | `delivery_service.py:173` | — | — | T | **DEAD** (dibaca, tidak pernah ditulis). **BARU** |

### 1c. Klasifikasi

| Field | Penulis | Pembaca | Tipe · nilai · wajib · validasi | Idx | Reg | Verdict — catatan |
|---|---|---|---|---|---|---|
| `type` | C:161 (FE mengirim `type = segment`, `CustomerFormModal.jsx:208`); P (diizinkan, FE tidak mengirim); I:314 (bebas dari CSV, bawaan `Retail`); L:171 `"umum"`; U `"Walk-in"`; B/S `Retailer/Boutique/Wholesaler`; demo/latihan `Wholesale` | **hanya ekspor**: `export_registry.py:37,92` ("Tipe pelanggan"), `admin.py:438` | str tanpa enum; ≥6 kosakata nyata | — | Y (enum lama) | **DUPLICATE** dari `segment` sejak form D-05, dan INCONSISTENT kosakata; setelah PATCH segmen, `type` tertinggal. DIKETAHUI+ |
| `segment` | C:181 (`segment‖type‖"Retail"`); P (tanpa enum); S:923; U `"Umum"`; L **tidak ditulis** | saring `customers.py:50`; `analytics_facts.py:121`; `ai_tools.py:52`; FE `CustomerList.jsx:169` | str; FE membatasi 4 nilai (`CustomerFormModal.jsx:19`), server tidak | `segment_1` | Y | **INCONSISTENT** — nilai di luar enum (`Umum`) dan kosong (lead). **BARU** |
| `tags` | C:182 (`List[str]`); P (tak bertipe); S:924; U | FE `Customer360Panel.jsx:321-323`, form `:86` | list[str] | — | Y | **OK** (PATCH tak bertipe — lihat §2). |

### 1d. Lokasi

| Field | Penulis | Pembaca | Tipe · nilai · wajib · validasi | Idx | Reg | Verdict — catatan |
|---|---|---|---|---|---|---|
| `city` | C:162 lalu ditimpa `normalize_location` (`:163`, `wilayah_service.py:130-205`); P:254-255; I:250/305/315 **mentah**; L `""`; H:195 | `sales_orders.py:375` (alamat dulu) vs `:704` (pelanggan dulu) — urutan berlawanan; `sales_orders_extra.py:127` (`addresses[0]` dulu); `analytics_facts.py:120`; FE `CustomerList.jsx:167` | str; wajib bila tanpa kode wilayah | — | Y | **DUPLICATE** dengan `addresses[primary].city` (diketahui). Urutan baca yang berlawanan **BARU**. |
| `country, country_code, province, province_code, city_code, district, district_code, postal_code` | C:163; P:254-255; H:194-195 (`fix_location`); U (`country*` saja); I/L/B/S **tidak** | `data_hygiene_service.py:151-183`; form FE `pickLoc` `CustomerFormModal.jsx:17-18,84` | str; diperiksa `normalize_location` (400 bila tak konsisten) | — | T | **DUPLICATE** dengan kunci yang sama di alamat utama (diketahui); tidak tercatat di registry. |
| `location_status` (tingkat atas & `addresses[]`) | keluaran `normalize_location` (`wilayah_service.py:204`) di C/P/A/H | `data_hygiene_service.py:154,171` | `verified·partial·unverified·foreign` | — | T | **UNDOCUMENTED**. **BARU** |
| `addresses[].id` | C:190 (`CustomerAddress`, `schemas.py:71`); A; I:317; B/S tetap | `sales_orders.py:167`; `special_orders.py:224`; FE `customerCreateAction.js:15,31` | str `addr_…` | — | Y | **OK** — tapi PATCH menimpa seluruh larik tanpa memeriksa `id` (§2). |
| `addresses[].label` | C (bawaan "Alamat Utama"); A; I; U | FE, `inventory_service.py:377` | str | — | Y | **OK** |
| `addresses[].recipient_name` | C:191 (`payload.pic_name` **mentah**); A:329 `nama_orang`; I:318; U `"Pelanggan umum"`; H boot | `inventory_service.py:378,391`; `logistics_service.py:114` (via snapshot SO) | str wajib di model | — | Y | **DUPLICATE** dari `pic_name` (diketahui); saat buat tidak dinormalisasi padahal `pic_name` dinormalisasi. |
| `addresses[].phone` | C (`PhoneStr`); A (`PhoneStr`); P **mentah**; I mentah; H boot | snapshot SO → `logistics_service.py:114` | str | — | Y | **DUPLICATE** dari `phone`. |
| `addresses[].city` + kunci lokasi alamat | C:190-193; A:330; P:257; H:196-199 (hanya alamat utama) | `tax_config_service.py:258-262`; `sales_orders.py:375,706` | str | — | Y (tanpa kunci lokasi) | **DUPLICATE** dengan tingkat atas. |
| `addresses[].address` | C:192 (≥3 huruf, `:118`); A; P (tanpa cek); I:319 (boleh kosong); U | `tax_config_service.py:262`; `inventory_service.py:379`; ekspor `admin.py:436` | str | — | Y | **OK** (cek panjang hanya di C). |
| `addresses[].is_primary` | C `True`; A (bebas, bisa jadi utama kedua — `MobileSalesFlows.jsx:78`); P bebas; M:87-91 (`$push` alamat sumber termasuk `is_primary: true`) | `tax_config_service.py:259`; ekspor `admin.py:436`; `data_hygiene_service.py:197`; FE `CustomerFormModal.jsx:72`, `customerCreateAction.js:15` — **tetapi** alamat bawaan SO = `addresses[0]` (`sales_orders.py:168`, `sales_orders_extra.py:127`) | bool | — | Y | **INCONSISTENT** — tidak ada aturan "tepat satu utama"; pembuat pesanan memakai urutan, bukan bendera. **BARU** |

### 1e. Pajak

| Field | Penulis | Pembaca | Tipe · nilai · wajib · validasi | Idx | Reg | Verdict — catatan |
|---|---|---|---|---|---|---|
| `npwp` | C:164 & P:274 (`periksa_npwp`, `tax_config_service.py:220-223`: hanya angka/tanda; disimpan **apa adanya** dengan titik/strip); I:313 **tanpa cek**; L/B/U `""`/tidak | `so_verify_service.py:136-138`; `work_desk_service.py:625-627`; `tax_invoice_service.py:220-222,851`; `tax_config_service.py:270`; pencocokan grup `group_partner_service.py:59-66,198-203` (dibandingkan digit) | str | — | Y | **INCONSISTENT** — bentuk tersimpan tidak baku (tak bisa dipakai cek duplikat); `so_verify`/meja kerja hanya melihat `npwp`, mengabaikan `tax_profile.id_type = nik`. **BARU** |
| `tax_profile.{id_type, nik, tax_name, tax_address, is_pkp, kode_transaksi, always_tax_invoice}` | C:165 & P:274 (`periksa_profil_pajak`, `tax_config_service.py:225-256`, field asing dibuang); I/L/B/S/U **tidak ditulis** | `tax_config_service.py:177-180` (kode), `:265-279` (`customer_tax`); checkout `customers.py:65` (`always_tax_invoice`); FE `CustomerTaxSection` | objek bertipe ketat | — | E (`ENTITY_REGISTRY.md:5307`) | **OK** — `tax_name/tax_address` tidak dicetak sudah diketahui. |

### 1f. Kredit & cara bayar

| Field | Penulis | Pembaca | Tipe · nilai · wajib · validasi | Idx | Reg | Verdict — catatan |
|---|---|---|---|---|---|---|
| `credit_limit` | C:168 selalu 0; L:175 0; U 0; **S:925 50–200 jt**; latihan/demo lewat API (jadi 0 + pengajuan) | `credit_profile_service.py:140-141` (cadangan `data_lama` sampai penanda migrasi), `:660`; proyeksi `ar_aging_service.py:156` | float | — | Y (usang) | **DUPLICATE** dari `customer_credit_profiles` sampai migrasi H3; data acuan `seed_realistic` masih melahirkan nilai > 0. DIKETAHUI+ |
| `credit` (objek) | **tidak disimpan** — dihitung `customer_service.py:225-241` | FE `CustomerList.jsx:158-177` | turunan | — | Y (seolah field) | — (bukan field; drift dokumen §6) |
| `payment_profile.term_days` | C:149,184 (`PaymentProfile`, `schemas_crm.py:20-27`); P (tak bertipe); S:930-932; U; latihan | `report_basis.py:93-117` (`hari_termin` langkah 3, cadangan); `billing_schedule_service.py:115,345`; `cashflow_forecast_service.py:74`; `ar_aging_service.py:158`; FE `Customer360Panel.jsx:299` | int ≥0 | — | Y | **OK** — satu-satunya sub-kunci yang dibaca mesin. |
| `payment_profile.{allowed_methods, default_method, dp_percent, installment_count, installment_interval_days}` | sama dengan di atas; latihan menulis `default_method: "transfer"` (`latih_keuangan/d_hutang.py:45`, di luar kosakata) | **hanya FE**: form `CustomerFormModal.jsx:80-92,193-198` dan tampilan 360 `:280-299`; mesin pesanan memakai `finance.default_payment_term_code` PT (`sales_orders.py:427-428`) | list/str/float/int | — | Y (bentuk `installment:{count,interval_days}` — beda) | **DEAD** untuk mesin: tidak membatasi dan tidak mengisi termin/DP pesanan. **BARU** |
| `default_payment_term` | **tidak ada penulis** | proyeksi `customers.py:63` (pemilih pesanan) | — | — | T | **DEAD** (diketahui). |

### 1g. Kepemilikan sales

| Field | Penulis | Pembaca | Tipe · nilai · wajib · validasi | Idx | Reg | Verdict — catatan |
|---|---|---|---|---|---|---|
| `assigned_sales_id` | C:127-147,178 (sales = pembuat, **kecuali** `sales_team` berisi PIC lain → ditimpa `:142-147`); R:130; I:298; L:176 (`lead.owner_id`, tanpa cek); S:920; U:40; K | cakupan `customer_service.py:336,364` (pemilik ∪ tim ∪ walk-in); **hanya pemilik**: `customer_service.py:423` (daftar tagih), `ar_aging_service.py:155,374,489`, `incentive_achievement.py:327,497`, `penanggung_tagih.py:47-64`, `analytics_engine.py:59`, `home_service.py:76`, `sales_force_service.py:105,803`, `ai_tools.py:64,147,443`, `ai_actions.py:104`; `approval_backlog_service.py:907` (pemilik ∪ tim) | str FK users; "WAJIB" di dokumen, tidak di L/B/K | `assigned_sales_id_1` | Y | **INCONSISTENT** — definisi "pelanggan milik sales" berbeda antar pembaca (§7 K2). **BARU** |
| `assigned_sales_name` | C:179; R:130; I:298; L:177; S:921; U:40 | `customer_service.py:100,228-238`; `profitability_service.py:180`; ekspor `admin.py:435`; FE `CustomerList.jsx:170` | str salinan `users.name` | — | Y | **DRIFT-RISK** — tidak diperbarui saat nama pengguna berubah (tak ada penulis lain); `enrich_customer` hanya mengisi bila kosong. **BARU** |
| `sales_team[]` `{sales_id, name, role: pic·co, split_pct}` | C:140-148,180; P:259-273; R:120-131 (PIC diganti, porsi dibulatkan 4 desimal vs 2 di `normalize_sales_team`); I:299; U:40; L/B/S **tidak** | `customer_service.py:95` (SO mewarisi), `:336,365`; `sales_order_helpers.tim_pesanan`; `work_desk_service.py:425-434`; `approval_backlog_service.py:907`; FE `CustomerSalesTeam` | list; `normalize_sales_team` (`customer_service.py:45-83`): ≤ `sales.group_sales_max_members`, Σ100, 1 PIC; **id anggota tidak dicek ke users/roster** | **tidak ada** `sales_team.sales_id` (diketahui) | T | **DRIFT-RISK** — PIC adalah salinan `assigned_sales_id`; PATCH pada pelanggan tanpa pemilik menulis PIC tanpa `assigned_sales_id` (`customers.py:259-273`: validasi hanya `if aid and team`). **BARU** |
| `sales_team[].user_id / user_name` | **tidak ada penulis** | `customer_service.py:235-237` | — | — | T | **DEAD** (diketahui). |
| `shared_walk_in` | **hanya** `uat24_f0_data.py:65` (skrip UAT) dan skenario `skenario_kb0.py:166,218` | `customer_service.py:336,364`; `work_desk_service.py:424`; FE `PosStartGate.jsx:39,55`; proyeksi `customers.py:63` | bool | — | T | **UNDOCUMENTED** — tidak ada API/layar untuk membuat atau mencabutnya; PATCH tidak mengizinkan. **BARU** |
| `customer_group_id` | C:185 `""`; P (bebas); S:926 | **tidak ada** | str | `customer_group_id_1` | Y | **DEAD** (diketahui). |
| `source_lead_id` | L:181 | tidak ada (hanya skrip probe `probe_sesi8_ratchet.py:55` menghapus) | str | — | T | **DEAD** + tidak tercatat. **BARU** |

### 1h. Alokasi stok

| Field | Penulis | Pembaca | Tipe · nilai · wajib · validasi | Idx | Reg | Verdict — catatan |
|---|---|---|---|---|---|---|
| `lot_policy` | C:175 (`""` = ikut pengaturan); P (tanpa enum); U | `config_service.py:803-806` | `""·prefer_single·strict_single·allow_mixed` | — | Y (bawaan ditulis `prefer_single`) | **OK** — `""` berarti `allocation.lot_mode` PT, bukan selalu `prefer_single` (label FE `crmUtils.jsx:67` mengunci teks). |
| `enforce_single_dye_lot` | C:174 bool; P (tipe apa pun); U | `config_service.py:808` | bool | — | Y | **OK** (tumpang-tindih dengan `lot_policy` diketahui). |
| `allocation_policy` | C:176 `{}`; P (dict bebas); U `{}` | `config_service.py:800-801` (`_sanitize_alloc` — menimpa pengaturan PT) | dict | — | T | **UNDOCUMENTED** — jalur penimpaan tersembunyi (tak ada layar), padahal KF-T5 menyatakan lapisan pelanggan dicabut (`config_catalog_core.py:988,1045`). **BARU** |

### 1i. Status & penggabungan

| Field | Penulis | Pembaca | Tipe · nilai · wajib · validasi | Idx | Reg | Verdict — catatan |
|---|---|---|---|---|---|---|
| `status` | C:186 `active`; P:242-243 (`active↔inactive` saja); M:96 `merged`; migrasi `credit_profile_service.py:683` `blocked→active`; I/L/B/S/U/K `active` | `sales_orders.py:155-160`; `customer_merge_service.py:47-49`; `credit_profile_service.py:141,456`; `work_desk_service.py:424` (**`"nonaktif"`** — tak pernah ditulis); FE `CustomerFormModal.jsx:22,147,325`, `Customer360Panel.jsx:245`, `CustomerMergeSection.jsx:17`, `AdminView.jsx:47` | `active·inactive·merged·blocked(lama)` | `(entity_id, status)` | Y | **INCONSISTENT** — §3. DIKETAHUI+ |
| `merged_into` | M:96 | `sales_orders.py:157` (pesan galat) | str id | — | T (registry hanya untuk lot) | **UNDOCUMENTED**. **BARU** |
| `merged_at`, `merged_by`, `merge_reason` | M:96-97 | tidak ada | str | — | T | **DEAD** (salinan isi `audit_logs customer_merged`). **BARU** |
| `merged_customers[]` `{id, code, name, at, by, reason}` | M:92-93 (pada target) | tidak ada | list | — | T | **DEAD**. **BARU** |
| `merge_lock` | M:71-72 (`$set`), dilepas hanya di jalur sukses `:97` | M:71 | str ISO | — | T | **UNDOCUMENTED** — tidak tampil di layar Kunci Saga (beda dengan `saga_lock`) dan tidak dilepas bila gabung gagal di tengah → pelanggan sumber terkunci selamanya. **BARU** |

### 1j. Titipan pelanggan (buku per PT)

| Field | Penulis | Pembaca | Tipe | Idx | Reg | Verdict — catatan |
|---|---|---|---|---|---|---|
| `deposit_balance` | T:160,179,198,209 (`$inc`); **S:2308-2309 `$inc` tanpa `titipan_rev`/buku PT** | `customer_deposit_service.py:80-82`; `ar_aging_service.py:156`; `payment_variance_service.py:489`; `ar_receipt_service.py:371` | float (cermin Σ PT + titipan lama) | — | E (`ENTITY_REGISTRY.md:65`) | **DRIFT-RISK** — cermin turunan; D2 menuntut invarian di `verify_data_integrity.py`, tidak ditemukan (yang ada di `subledger_check_service.py:221`). |
| `titipan_per_pt.{PT}` | T:163,203,205,235; `titipan_per_pt.py:177,210` | `customer_deposit_service.py:75-76`; `ar_aging_service.py:156` | float | — | E | **OK** |
| `titipan_rev` | T (setiap tulis); skrip `titipan_per_pt.py` | CAS T:209,461,498,553 | int | — | E | **OK** |
| `titipan_menunggu.{PT}.{kwitansi}.{nominal, sebab, sejak, nomor, sumber, uang_muka.{SO}}` | T:170-177,208,457-462,488-498,545-553 | T:248-250 | objek | — | E | **OK** |
| `titipan_pemetaan[]` `{at, oleh, pt, amount, sebab, pt_baru, sidik}` | T:235 (via PATCH ganti PT); `titipan_per_pt.py:177`; `$pop` `:211` | `titipan_per_pt.py:196-204` | list | — | E | **OK** |

### 1k. Penanda teknis

| Field | Penulis | Pembaca | Verdict — catatan |
|---|---|---|---|
| `saga_lock` `{action, by, started_at, token}` | `atomic_claim.py:27-29` via `store_credit_service.py:200-211` | `routers/saga_locks.py:18,141` | **OK** (terlihat & bisa dilepas). |
| `hygiene_applied_at`, `hygiene_locked`, `hygiene_reverted_at` | `data_hygiene_service.py:79-80,100-103,113` | `:74,120,135` | **OK** (mekanisme lintas koleksi). |
| `training_batch`, `training_peserta`, `training_role` | `latih_keuangan/konteks.py:105-108` | skrip pembersih latihan | **OK** (penanda skrip). |

---

## 2. Jalur tulis vs invarian jalur buat utama

Invarian jalur utama `POST /api/customers` (`customers.py:101-202`):
**I1** izin `customer.create` · **I2** PT tujuan boleh diakses (`:104-107`) · **I3** bukan badan usaha grup (`:111`) ·
**I4** `pic_name` wajib (`:114`) · **I5** HP wajib & sah (`PhoneStr`, `:116`) · **I6** alamat ≥ 3 huruf (`:118`) ·
**I7** NPWP & `tax_profile` diperiksa (`:121-123`) · **I8** kode atomik (`:124`) · **I9** pemilik wajib (`:127-132`) ·
**I10** tim sales sah (≤ maks, Σ100, 1 PIC) (`:140-148`) · **I11** EYD `name`/`pic_name` (`:157-158`) · **I12** lokasi
dinormalisasi (`:163,193`) · **I13** `contacts[0]` & `addresses[0]` dibentuk (`:150-153,189-194`) · **I14** plafon 0 +
pengajuan (`:168,199-200`) · **I15** jejak `customer_created` (`:197`) · **I16** field lengkap (`segment, tags,
payment_profile, lot_policy, enforce_single_dye_lot, allocation_policy, customer_group_id, sales_team, status`).

Celah di jalur utama sendiri (**BARU** kecuali disebut): `name` boleh `""` (diketahui); id pemilik/anggota tim tidak
dicek ke users/roster PT (diketahui sebagian — tambahan: **sales pembuat bisa menjadikan sales lain PIC** lewat
`sales_team`, `:142-147`, padahal komentar `:125` "sales pembuat SELALU jadi pemilik"); tanpa cek duplikat
nama/HP/NPWP; `recipient_name` alamat & `contacts[0].name` memakai `pic_name` mentah; `email` tanpa validasi;
`updated_at` tidak diisi; `type = segment` dari FE; `CustomerCreate.created_by` (`schemas.py:112`) diterima lalu
diabaikan; `insert_one` tanpa tangkapan `DuplicateKeyError` (tak ada penangan global) → 500 bila `uq_code` bentrok.

| Jalur | Field yang ditulis | Invarian yang dilewati / masalah |
|---|---|---|
| **PATCH** `customers.py:221-309` | daftar `:232-238` + `status` (`:242`) + `updated_at`; `entity_id` memicu `titipan_*` (`:286-295`) | I4/I5/I6 (bisa dikosongkan — diketahui); `addresses` **mengganti seluruh larik tanpa skema** (id hilang, `phone`/`recipient_name` tidak dinormalisasi, `is_primary` ganda, balapan dengan `POST /addresses` → tulisan hilang) **BARU**; `contacts`, `tags`, `payment_profile` (melewati model `PaymentProfile`), `allocation_policy`, `customer_group_id`, `lot_policy`, `type`, `segment`, `enforce_single_dye_lot` tak bertipe **BARU**; `sales_team` hanya butuh `customer.update` (sales bisa mengubah porsi insentif sendiri & menambah anggota yang lalu ditolak checkout `sales_order_helpers.tim_pesanan`) **BARU**; pelanggan tanpa pemilik: PIC tim ditulis tanpa `assigned_sales_id` **BARU**; FE selalu mengirim `sales_team` → bila `sales.group_sales_max_members` diturunkan, suntingan apa pun (mis. HP) gagal 400 **BARU**; `entity_id` tanpa cek PT tujuan (diketahui); `contacts`/`addresses[primary]` tidak ikut saat `pic_name`/`phone` berubah (diketahui). |
| **Tambah alamat** `customers.py:325-339` | `$push addresses`, `updated_at` | tanpa `can_access_customer`/PT (diketahui); `is_primary: true` tidak melepas utama lama **BARU**; pelanggan `merged`/`inactive` tetap bisa ditambah alamat **BARU**. |
| **Reassign** `crm.py:100-137` | `assigned_sales_id`, `assigned_sales_name`, `sales_pic`, `updated_at`, `sales_team` (PIC diganti) | tanpa `guard_doc`/cek PT aktor atas pelanggan (pemegang `sales_force.assign` PT A bisa memindah pelanggan PT B bila tahu id) **BARU**; tanpa cek `status` (pelanggan `merged` bisa dipindah) **BARU**; alasan opsional & tanpa notifikasi (diketahui); tanpa riwayat kepemilikan bertanggal → KPI "pelanggan baru" (`incentive_achievement.py:483-498`) dan penanggung tagih (`penanggung_tagih.py:64`) ikut pindah surut **BARU**. |
| **Gabung** `customer_merge_service.py:65-99` | target: `$push addresses/contacts/merged_customers`; sumber: `status=merged`, `merged_*`, `merge_lock`; koleksi lain: `customer_id`, `merged_from_customer_id` | hanya memindah field **`customer_id` tingkat atas** (`:79-80`). Tidak dipindah (**BARU**): titipan sumber (`deposit_balance`, `titipan_per_pt`, `titipan_menunggu`) → uang pelanggan tertinggal di pelanggan `merged`; baris jurnal `lines[].party_id` (`gl_service.py:4260`) → rekening koran (`customer_statement_service.py:84-95`) & buku pembantu per pihak tetap ke sumber; `products.exclusive_customer_id`/`exclusive_allow_customer_ids` (`special_order_phase2.py:905-920`) → target **ditolak** membeli produk eksklusif miliknya; `config_values.scope_id` aturan khusus pelanggan (`config_scoped_rules.py:4,30`); `color_library.exclusive_customer_id`; `design_gallery.owner_customer_id`. Saldo tersimpan tidak disegarkan. `merge_lock` tak dilepas bila gagal (diketahui: indeks unik `customer_balances`/`customer_credit_profiles` bisa menggagalkan di tengah). Alamat sumber ber-`is_primary` ikut → dua utama; kontak digabung tanpa dedup. |
| **Impor** `admin.py:203-326` — buat | `id, code (bebas), entity_id, name, pic_name, phone, email, npwp, type, city, status, created_by, created_at, assigned_sales_*, sales_team, addresses[0]` | I3 ✓, I2 ✓ (PT aktif). Dilewati: I5 (HP mentah, tanpa validasi), I7 (NPWP tanpa `periksa_npwp`), I6 (alamat boleh kosong), I11 (EYD), I12 (lokasi), I13 (`contacts` tidak dibuat), I15 (hanya jejak massal `customers_imported`), I16 (`segment, tags, payment_profile, lot_policy, enforce_single_dye_lot, allocation_policy, customer_group_id, tax_profile, updated_at` tidak ada); kode bebas tak menggeser deret (§4). **BARU** |
| **Impor** — ubah (cocok) | `name, pic_name, phone, city, updated_at` + pemilik | cocok `$or [{code},{name}]` atau `{name}/{email}` tanpa saring `status` → pelanggan `merged` ikut tertimpa; bila kode menunjuk A dan nama menunjuk B, `find_one` memilih acak **BARU**; `pic_name` bawaan = nama toko & `phone ""` menimpa data baik **BARU**; `addresses`/`contacts` tidak ikut → salinan langsung menyimpang **BARU**; pemilik ditimpa diam-diam (diketahui); cocok nama mentah vs nama yang sudah dirapikan boot → tidak cocok → **duplikat** (§4) **BARU**. |
| **Konversi lead** `crm_omnichannel_service.py:140-195` | `id, code, name, pic_name, phone, email, type="umum", city="", entity_id, status, credit_limit, assigned_sales_*, sales_pic, addresses=[], contacts=[], source_lead_id, created_by, created_at` | dilewati: I3 (grup), I4/I5/I6, I7, I9 (pemilik = `lead.owner_id` tanpa cek sales/roster/PT), I10 (`sales_team` tidak ditulis), I11, I12, I13, I15 (jejak hanya `lead_converted`, `crm_omnichannel.py:158`), I16 (`segment` dll. tidak ada). `addresses: []` → `IndexError` pesanan (diketahui). Nama cadangan `"Pelanggan Baru"` melahirkan nama kembar. Cabang "pelanggan yang ada" (`:147-153`) tidak memeriksa `status`/`can_access_customer`. **BARU** (kecuali alamat) |
| **Titipan** `customer_deposit_service.py:146-214, 221-235, 436-462, 472-505, 518-560` | `deposit_balance, titipan_per_pt, titipan_rev, titipan_menunggu, titipan_pemetaan, updated_at` | penulis tunggal yang rapi (CAS `titipan_rev`); satu-satunya pengecualian: `seed_realistic.py:2308-2309` `$inc deposit_balance` langsung. Tidak dipanggil oleh gabung (lihat atas). |
| **Migrasi kredit** `credit_profile_service.py:650-689` (`scripts/migrate_credit_profiles.py`) | `status: blocked→active`, `updated_at` | sesuai H3; `credit_limit` tidak dihapus (D8 menunggu CR-T3). |
| **Kebersihan data** `data_hygiene_service.py` | boot/`run`: `name, pic_name, phone, addresses, contacts, hygiene_applied_at`; `revert`: field + `hygiene_locked`; `fix_location`: kunci lokasi + `addresses` utama | `revert` menulis **seluruh larik** `addresses`/`contacts` versi lama (`:100-103`) → alamat yang ditambah sesudahnya hilang **BARU**; perapian boot mengubah `name` tanpa `audit_logs` (hanya `data_hygiene_log`) dan memutus pencocokan impor (§4) **BARU**. |
| **Kunci saga** `store_credit_service.py:200-211` | `saga_lock` | OK. |
| **Bootstrap** `bootstrap.py:200-226` + `backfill_entity_id` `:352-356` | 3 pelanggan: tanpa `entity_id` (lalu diisi `ent_ksc`), tanpa pemilik/tim/segmen/`payment_profile`/`contacts`; `type` kosakata lama; HP `08…` | I9, I10, I16 dilewati (data acuan kosong). |
| **seed_realistic** `:860-934, 2308, 2370-2375` | 5 pelanggan + perkayaan CRM; `credit_limit` > 0; `created_by` = id; `deposit_balance` `$inc`; `entity_id` dipindah ke Kanda (`cust_moda_surabaya`) tanpa menyesuaikan sales | I10 (`sales_team` tidak ada), I14 (plafon di pelanggan), PT sales vs PT pelanggan tidak dicek. |
| **uat24_f0_data** `backend/scripts/uat24_f0_data.py:31-73` | pemilik/tim pelanggan tertentu (tanpa jejak `customer_reassigned`); pelanggan walk-in per PT (`pic_name ""`, `phone ""`, `type "Walk-in"`, `segment "Umum"`, `shared_walk_in`) | I4/I5 dilanggar; satu-satunya pencipta `shared_walk_in`. |
| **Skrip lain** | `titipan_per_pt.py:175-211` (rapi, CAS); `latih_keuangan/*` & `seed_demo_lengkap_kn.py:274` lewat API + `konteks.tag`; `skenario_kb0.py:63-66` sisip langsung tanpa `code`/alamat; `probe_sesi17.py:109`, `probe_sesi8_ratchet.py:55` hapus keras (skrip uji) | skrip mencari pelanggan **per nama** (`find_one({"name": …})`). |

---

## 3. Siklus status

| Nilai | Ditulis oleh | Transisi masuk → keluar |
|---|---|---|
| `active` | C, I, L, B, S, U, K; PATCH; migrasi kredit | lahir → `inactive` (PATCH) · → `merged` (gabung, sebagai sumber) |
| `inactive` | PATCH saja (`customers.py:242-243`) | ↔ `active` (PATCH; tombol "Aktifkan" `AdminView.jsx:466` = PATCH) |
| `merged` | gabung (`customer_merge_service.py:96`) | terminal; PATCH mengabaikan (`customers.py:242`) |
| `blocked` | tidak ada penulis hidup (data lama) | → `active` hanya lewat migrasi kredit (`credit_profile_service.py:683`); PATCH tidak bisa menonaktifkannya (status lama di luar `_STATUS_PELANGGAN`) |
| `nonaktif` | **tidak ada** | hanya dibaca `work_desk_service.py:424` |

Ditegakkan: `create_order` menolak `merged` & `inactive` (`sales_orders.py:155-160`); gabung menolak sumber `merged`
dan target `merged/inactive` (`customer_merge_service.py:47-50`); pengajuan kredit menolak `merged`
(`credit_profile_service.py:456`); FE menyembunyikan tombol gabung (`Customer360Panel.jsx:245`, `CustomerMergeSection.jsx:17`).

Diabaikan (**BARU** kecuali disebut):
* Daftar pelanggan tidak punya saringan/penanda status (`customers.py:43-98`, FE `CustomerList.jsx:160-177`); pemilih
  pesanan (`for_order`) bahkan **tidak memproyeksikan `status`** (`customers.py:61-65`) sehingga layar tidak bisa
  membedakan `merged`/`inactive` (pemilih memuat keduanya — diketahui).
* Pesanan khusus (`special_orders.py:216-218`), pengajuan harga khusus (`price_approvals.py:239-241`), permintaan desain
  (`design_request_service.py:274`), tambah alamat, reassign, impor-ubah, konversi lead ke pelanggan yang ada: tidak
  memeriksa status.
* Antrean "pelanggan tanpa sales" (`work_desk_service.py:421-431`) memasukkan pelanggan `merged`.
* KPI "pelanggan baru" menghitung pelanggan `merged` juga (`incentive_achievement.py:488`).
* **Tombol "Nonaktifkan"** di Pelanggan › Impor/Ekspor & Status (`hubTabs.js:38`, `AppViewRouter.jsx:155`,
  `AdminView.jsx:467`) memanggil `axios.delete(`${API}/customers/${id}`)` (`hooks/useAppActions.js:590`); rute
  `DELETE /api/customers/{id}` **tidak ada** di backend (hanya GET/POST/PATCH/PUT di `routers/customers.py`) → 405,
  layar menampilkan "Gagal menonaktifkan…". Penonaktifan hanya berjalan lewat form CRM (PATCH).

---

## 4. Identitas & keunikan

| Kunci | Unik? | Bukti | Catatan |
|---|---|---|---|
| `id` | Ya (DB) | `uq_id` unik parsial `indexes.py:641,774` | kunci teknis; konsisten (tak ada pemakaian `_id`). |
| `code` | Ya, lintas semua PT (DB) | `uq_code` `indexes.py:599,922-931` | dibuat `next_doc_number` (`core_utils.py:22-60`): `find_one_and_update $inc` → aman balapan. **Risiko**: kode impor bebas (`admin.py:239,310`) tidak menaikkan `number_sequences`; deret disemai sekali dari kode tertinggi (`doc_numbering_service.py:176-185`), jadi kode impor yang lebih tinggi dari deret akan dibangkitkan lagi suatu hari → `insert_one` C/L/U gagal `DuplicateKeyError` (500, tak ada penangan). Dokumen tanpa kode (skrip KB0) lolos karena indeks parsial. |
| `name` | Tidak | tak ada indeks | dipakai sebagai kunci oleh impor (`admin.py:257-258`, cocok persis & peka huruf besar dalam PT) dan skrip seed/latihan. Perapian boot (`bootstrap.py:2354-2355` → `data_hygiene_service.run`) menulis ulang `name` lewat `nama_usaha` ("TOKO ABC" → "Toko ABC"), sehingga **impor ulang berkas asli tidak cocok lagi dan membuat pelanggan kembar**. |
| `phone` | Tidak | tak ada indeks | bentuk campur `62…`/`08…` sampai boot; tidak ada cek "HP sudah dipakai toko lain". |
| `npwp` | Tidak | tak ada indeks | disimpan apa adanya (titik/strip); hanya pencocokan badan usaha grup yang membandingkan digit (`group_partner_service.py:59-61,198-203`). |
| `email` | Tidak | — | impor mencocokkan email persis (peka huruf besar). |
| (nama + PT) / (HP + PT) | Tidak | — | tidak ada pemeriksaan kemiripan di C, I, L; satu-satunya jalan keluar adalah gabung manual (yang bermasalah, §2). |

Kesimpulan: hari ini **toko hanya dikenali oleh `id`/`code` buatan sistem**. Tidak ada kunci bisnis (nama baku, HP baku,
NPWP digit) dan tidak ada indeks atau pemeriksaan untuk mencegah satu toko didaftarkan dua kali (di PT yang sama atau
lintas PT).

---

## 5. Normalisasi

Fungsi: `nama_usaha`, `nama_orang`, `phone_id`, `PhoneStr` (`services/text_normalize.py:24-88`); `normalize_location`
(`services/wilayah_service.py:130-205`); `periksa_npwp`, `periksa_profil_pajak` (`services/tax_config_service.py:220-256`);
`_digits`/`_norm_name` (`services/group_partner_service.py:59-66`, hanya untuk cek grup). FE: `namaUsaha`/`namaOrang`
saat `onBlur` (`CustomerFormModal.jsx:303,350`).

| Field | C (buat) | P (PATCH) | A (alamat) | I (impor) | L (lead) | B/S/U (seed/skrip) | H (boot) |
|---|---|---|---|---|---|---|---|
| `name` | `nama_usaha` | `nama_usaha` | — | mentah | mentah | mentah | `nama_usaha` |
| `pic_name` | `nama_orang` | `nama_orang` | — | mentah | mentah | mentah | `nama_orang` |
| `phone` | `PhoneStr` | `phone_id` | — | mentah | mentah | `08…` | `phone_id` (yang gagal dibiarkan) |
| `email` | — | — | — | — | — | — | — |
| `npwp` | `periksa_npwp` (tidak dibakukan) | sama | — | — | — | — | — |
| `addresses[].recipient_name` | **mentah** | mentah | `nama_orang` | mentah | — | mentah | `nama_orang` |
| `addresses[].phone` | `PhoneStr` | **mentah** | `PhoneStr` | mentah | — | mentah | `phone_id` |
| `contacts[].name` | **mentah** (`pic_name` sebelum EYD) | mentah | — | — | — | mentah | `nama_orang` |
| `contacts[].phone` | `PhoneStr` | mentah | — | — | — | mentah | `phone_id` |
| lokasi | `normalize_location` | `normalize_location` | `normalize_location` | — | — | sebagian | `fix_location` (manual) |
| `segment`/`type` | — | — | — | — | — | — | — |

Akibat: data "bersih" bergantung pada boot berikutnya (perapian boot tidak menyentuh `email`, `npwp`, lokasi);
perapian mengubah kunci yang dipakai impor; dokumen yang dikunci `hygiene_locked` tetap mentah selamanya.

---

## 6. Drift dokumen

| # | Dokumen | Yang tertulis | Kenyataan di kode |
|---|---|---|---|
| D-1 | `ENTITY_REGISTRY.md:1931` | `type enum Retailer · Wholesaler · Boutique` | FE mengirim `type = segment`; ≥6 kosakata (§1c); hanya dibaca ekspor. |
| D-2 | `ENTITY_REGISTRY.md:1934` | `addresses [{id, label, recipient_name, phone, city, address, is_primary}]` | + `country … postal_code`, `location_status`. |
| D-3 | `ENTITY_REGISTRY.md:1933` vs `:1951-1952` | `status active · inactive` di atas, lalu `blocked`/`merged` di bawah (blok tidak konsisten dengan dirinya) | nilai nyata `active·inactive·merged·blocked(lama)`; `nonaktif` dibaca `work_desk_service.py:424`. |
| D-4 | `ENTITY_REGISTRY.md:1940,1957` | `assigned_sales_id WAJIB`; "role=sales hanya customer assigned_sales_id == dirinya" | lead/bootstrap/skrip boleh kosong; cakupan nyata = pemilik ∪ anggota tim ∪ walk-in, dan cakupan "tim" (`own_customer_clause`, `customer_service.py:331-336`). |
| D-5 | `ENTITY_REGISTRY.md:1946-1947` | `payment_profile {…, installment:{count, interval_days}}` | datar `installment_count`, `installment_interval_days`; hanya `term_days` dibaca mesin. |
| D-6 | `ENTITY_REGISTRY.md:1948-1949` | `credit` sebagai Key Field | turunan saat baca, tidak disimpan. |
| D-7 | `ENTITY_REGISTRY.md:1944` | `lot_policy` bawaan `prefer_single` | tersimpan `""` = ikut `allocation.lot_mode` PT. |
| D-8 | `ENTITY_REGISTRY.md` blok customers | — | tidak mencatat: `allocation_policy`, kunci lokasi, `location_status`, `sales_team`, `shared_walk_in`, `source_lead_id`, `merged_into`/`merged_*`/`merged_customers`/`merge_lock`, `updated_at`, `deposit_balance`/`titipan_*` (ada di baris 65 & 5540 tapi tidak dirujuk dari blok), `tax_profile` (ada di 5307), `saga_lock`, `hygiene_*`. |
| D-9 | `ENTITY_REGISTRY.md:26,1923` | Komponen `CustomerPanel.jsx`, `AdminView.jsx (tab Customer)` | `components/CustomerPanel.jsx` tidak diimpor di mana pun (mati); layar nyata: `features/crm/CustomerFormModal.jsx`, `CustomerList.jsx`, `Customer360Panel.jsx`; `AdminView` hanya untuk Impor/Ekspor & Status. |
| D-10 | `docs/KN_17_SALES_FORCE_CRM.md:44` | "EXISTING: … `address` …" | tidak ada `address` tingkat atas tersimpan (hanya input `CustomerCreate.address` → `addresses[0]`). |
| D-11 | `KN_17:55-56` | `status active · inactive · blocked`; `notes text` | `blocked` usang, `merged` tak disebut; `notes` tidak pernah ditulis/dibaca. |
| D-12 | `KN_17:80` | row-level "difilter `assigned_sales_id == current_user.id`" | lihat D-4. |
| D-13 | `KN_17:92-98` | `installment` objek; "Di SO, payment terms aktual bisa override default (dalam batas `allowed_methods`)" | `allowed_methods` tidak pernah ditegakkan; SO memakai `finance.default_payment_term_code` PT (`sales_orders.py:427-428`). |
| D-14 | `KN_17:111-114` | status kredit dari `credit_limit` pelanggan | plafon dari `customer_credit_profiles` (CR-T1). |
| D-15 | `docs/KN_13_NAVIGATION_MAP.md:195-204` | Admin › Customers: "Search & Filter (Type, City)", "Type (Retailer/Wholesaler/Boutique)", "Soft Delete" | daftar disaring segmen/status kredit/sales; form tanpa Tipe; tidak ada rute hapus (tombol Nonaktifkan rusak, §3); menu nyata CRM & Pelanggan + Impor/Ekspor & Status. Baris 37 "Customer Panel (Dropdown)" — komponen mati. |
| D-16 | `docs/KN_32_GLOSARIUM_BAHASA_ANTARMUKA.md:275` | "toko" termasuk kata yang dihindari (pakai "pelanggan") | label form memakai "Nama toko / pelanggan", "Alamat toko", "Email toko", "Nama PIC toko", "No. HP / WhatsApp PIC toko" (`CustomerFormModal.jsx:302-353`); glosarium sendiri memakai "nama toko" di baris 407. Perlu keputusan istilah sebelum desain "nama toko". |
| D-17 | `services/export_registry.py:35-37,92` | kolom "Tipe pelanggan" | mengekspor kosakata campur (D-1). |

---

## 7. Daftar masalah berprioritas

### Kritis

| # | Masalah | Arah perbaikan |
|---|---|---|
| K1 | **Gabung pelanggan tidak menyeluruh** (**BARU**): hanya `customer_id` tingkat atas dipindah; titipan sumber tertinggal di pelanggan `merged`, baris jurnal `party_id` tetap ke sumber (rekening koran & buku pembantu terbelah), produk eksklusif sumber menolak target, aturan khusus pelanggan/warna/desain tetap ke sumber; `merge_lock` tidak dilepas saat gagal (+ indeks unik saldo/profil — diketahui). | Peta FK pelanggan tertulis (koleksi × field, termasuk array/nested & `party_id`) + titipan dipindah lewat `customer_deposit_service` dengan jurnal reklas, atau tolak gabung bila ada titipan/jurnal; profil kredit/saldo digabung, bukan dipindah; kunci dilepas di `finally`; uji gabung end-to-end. |
| K2 | **Kepemilikan dua sumber yang dibaca berbeda** (**BARU**): `assigned_sales_id` vs PIC `sales_team`; cakupan pakai pemilik ∪ tim ∪ walk-in, sedangkan tagih/umur piutang/insentif/analitik/beranda pakai pemilik saja; PATCH menulis PIC tanpa pemilik; sales pembuat bisa menjadikan orang lain PIC; anggota tim tidak dicek ke roster PT. | Satu field pemilik (`assigned_sales_id`) yang ditulis satu fungsi (buat/reassign) dengan cek `sales_roster(PT)`; `sales_team` hanya pendamping+porsi (PIC diturunkan); satu fungsi "pelanggan milik X" dipakai semua pembaca; riwayat kepemilikan bertanggal (`customer_owner_history`) untuk pindah sales/PT dan atribusi KPI. |
| K3 | **Tidak ada kunci identitas bisnis toko** (DIKETAHUI+ **BARU** bagian impor): tak ada nama/HP/NPWP baku atau indeks; impor mencocokkan nama mentah sementara perapian boot mengubah nama → impor ulang = duplikat; NPWP disimpan apa adanya; nama cadangan lead "Pelanggan Baru". | Simpan kunci baku (`name_key` huruf kecil tanpa tanda, `phone` selalu `62…`, `npwp_digits`) di semua jalur lewat satu fungsi; indeks `(entity_id, name_key)`, `(entity_id, phone)`, `npwp_digits`; peringatan kemungkinan duplikat di buat/impor/lead; impor mencocokkan kunci baku. |

### Penting

| # | Masalah | Arah perbaikan |
|---|---|---|
| P1 | Kode impor bebas tidak menggeser deret `CUST-` → `POST /customers`/lead kelak 500 `DuplicateKeyError` (**BARU**). | Impor menolak/merapikan kode ke format deret dan menaikkan `number_sequences` ke maks; tangkap `DuplicateKeyError` → ambil nomor lagi. |
| P2 | Status: tombol Nonaktifkan memanggil rute `DELETE` yang tidak ada; `nonaktif` dibaca tapi tak ditulis; `blocked` lama tak bisa diubah PATCH; `for_order` tak memproyeksi `status`; OD/harga khusus/desain/alamat/reassign/impor menerima `merged`/`inactive` (**BARU**, sebagian diketahui). | Enum status satu modul + `assert_customer_usable()` di semua jalur tulis; tombol admin memakai PATCH; daftar/pemilih menyaring & menandai status; migrasi `blocked` → `active` (sudah ada skrip H3). |
| P3 | Jalur buat selain form (impor, lead, skrip seed/UAT) melewati I3–I16: tanpa EYD/validasi HP/NPWP/lokasi/kontak/segmen/profil bayar/jejak; impor-ubah menimpa PIC/HP dan bisa menimpa pelanggan `merged` atau salah pelanggan (**BARU**). | Satu `customer_service.create_customer()` & `update_customer()` yang dipanggil router, impor, lead, dan skrip; impor-ubah hanya mengisi kolom yang ada nilainya dan menyaring `status`. |
| P4 | PATCH tak bertipe untuk struktur bersarang (`addresses` ganti-semua, `contacts`, `payment_profile`, `allocation_policy`, `tags`, kosakata `type/segment/lot_policy`) dan `sales_team` hanya butuh `customer.update` (**BARU**). | Model `CustomerPatch` bertipe; alamat lewat endpoint per-alamat (tambah/ubah/jadikan utama/hapus) dengan versi; tim sales lewat izin tersendiri dan cek roster. |
| P5 | Salinan kontak menyimpang (`pic_name/phone/email` vs `contacts[0]` vs `addresses[].recipient_name/phone`) dan pembaca memakai urutan berlawanan: logistik kontak dulu (`logistics_service.py:110-121`), WA HP dulu (`delivery_service.py:166-178`), kartu 360 kontak dulu (DIKETAHUI+). | Satu sumber PIC (mis. `contacts[]` dengan tepat satu utama, `pic_name/phone` turunan atau dihapus); satu fungsi "kontak penerima". |
| P6 | Alamat utama tidak terjaga: bisa >1 `is_primary` (alamat HP, gabung), pesanan memakai `addresses[0]` (`sales_orders.py:168`, `sales_orders_extra.py:127`), urutan kota berlawanan (`sales_orders.py:375` vs `:704`), lokasi ganda tingkat atas, `revert` kebersihan menimpa larik (**BARU**). | Invarian "tepat satu utama" ditegakkan server; satu fungsi `alamat_utama()` dipakai SO/pajak/cetak; hapus kunci lokasi tingkat atas (turunan alamat utama); revert per-elemen. |
| P7 | `payment_profile` hampir mati: hanya `term_days` dibaca (cadangan); metode/DP/cicilan tampil di form & kartu seolah berlaku (**BARU**). | Putuskan: sambungkan ke checkout (bawaan termin/DP + batas metode) atau buang dari form/skema; selaraskan dengan master Syarat Bayar (kode termin per pelanggan). |
| P8 | Nama sales tersalin tanpa pemeliharaan (`assigned_sales_name`, `sales_pic`, `sales_team[].name`); pembacaan `user_id/user_name` mati (DIKETAHUI+). | Simpan id saja, nama dibaca saat tampil; hapus `sales_pic`. |
| P9 | Reassign tanpa pagar PT/status dan tanpa riwayat bertanggal; KPI pelanggan baru & penanggung tagih ikut pindah surut (**BARU** bagian pagar & atribusi). | `guard_doc` + cek status; alasan wajib (diketahui); catat `customer_owner_history` dan pakai pemilik-pada-tanggal di insentif. |

### Kecil

| # | Masalah | Arah perbaikan |
|---|---|---|
| S1 | `type` duplikat `segment`, kosakata campur, hanya diekspor. | Hapus `type` (migrasi ke `segment` atau buang), atau jadikan kosakata tertutup terpisah bila memang beda arti. |
| S2 | `segment` tanpa enum di server (`Umum`, kosong dari lead). | Validasi enum di server; lead mengisi bawaan. |
| S3 | `created_by` nama/id/label campur; `updated_at` tak diisi saat buat. | `created_by_id` + `created_by_name`; isi `updated_at` = `created_at`. |
| S4 | Field mati: `default_payment_term` (proyeksi), `customer_group_id` (+ indeks), `source_lead_id`, `merged_at/by/reason`, `merged_customers[]`; pembacaan hantu `contact_person` (`lot_trace_service.py:185`), `whatsapp` (`delivery_service.py:173`). | Hapus atau pakai; perbaiki dua pembaca hantu ke `pic_name`/`phone`. |
| S5 | `allocation_policy` penimpa tersembunyi tanpa layar. | Cabut dari PATCH & pembaca (sejalan KF-T5) atau dokumentasikan. |
| S6 | `shared_walk_in` hanya bisa dibuat skrip UAT; tak tercatat. | Endpoint/pengaturan "pelanggan umum per PT" + registry. |
| S7 | Daftar terpotong diam-diam (D4): daftar 500 (`customers.py:89`), `for_order` 3000 (`:65`), dasbor 1000 (`dashboard.py:106-108`), ekspor 20000 (`admin.py:430-431`), saring kredit 2000 (`:75`). | Halaman/saringan di kueri. |
| S8 | Ekspor pelanggan tanpa cakupan baris sales (`admin.py:426-446`) dan memuat `merged`. | `scope_query` + saring status. |
| S9 | `email` tanpa validasi/huruf kecil; HP bentuk campur memengaruhi pencarian. | Baku-kan di fungsi tunggal; cari HP dengan bentuk baku. |
| S10 | NPWP vs NIK: `so_verify_service.py:136-138` & `work_desk_service.py:625-627` hanya melihat `npwp`. | Pakai `tax_config_service.customer_tax` sebagai satu pembaca identitas pajak. |
| S11 | Dua indeks pada `code` (`code_1` + `uq_code`). | Buang yang non-unik. |
| S12 | Label FE "Bawaan (utamakan satu lot)" mengunci teks padahal ikut pengaturan PT. | Tampilkan nilai pengaturan yang berlaku. |
| S13 | Drift dokumen D-1…D-17 (§6). | Perbarui `ENTITY_REGISTRY` blok customers, `KN_17` §2–§5, `KN_13` §Customers, putuskan istilah "toko" di `KN_32` (02_STANDAR §7). |

---

## Lampiran — batas audit

* Tidak ada kueri ke database: sebaran nilai nyata (`type`, `segment`, `status`, HP `08…`, duplikat nama) belum
  dihitung — layak dijalankan dengan skrip `--cek` sebelum migrasi (H3).
* Pembaca frontend dikumpulkan dengan pencarian pola (`customer.*`, `data.*` di komponen CRM/POS/HP); pembaca lewat
  nama variabel lain mungkin terlewat, tetapi semua jalur tulis frontend (`POST/PATCH` pelanggan, alamat, reassign,
  gabung, impor, hapus) sudah diperiksa.
* Uji (`backend/tests*`, `backend_test_*`) tidak dihitung sebagai penulis.
