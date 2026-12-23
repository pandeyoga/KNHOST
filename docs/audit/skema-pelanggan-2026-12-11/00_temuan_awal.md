# Temuan awal (11 Des 2026, dua penelusuran read-only) — titik awal audit skema pelanggan

Permintaan pemilik (klien): nama toko/brand jelas; sales wajib isi nama toko ≠ nama PIC; tanpa nama toko tidak bisa order;
saat order cari toko → tampil sales pemilik + belanja terakhir; toko tanpa penjualan 2 bulan pindah sales/PT; pindah sales di
tengah jalan; verifikasi toko asli; laporan pergerakan toko tanpa pembelian per sales. Pemilik: "pastikan data schemanya tidak
amburadul tidak salah" lalu "tolong cek skema secara menyeluruh".

Sudah diketahui (jangan diulang, verifikasi bila perlu, fokus menambah yang belum):
- customers: `name` (label "Nama toko / pelanggan"), `pic_name`, `contacts[]` (diisi dari pic_name hanya saat buat),
  `addresses[].recipient_name` (bawaan pic_name), `tax_profile.tax_name/tax_address` (tidak dicetak di faktur pajak),
  `npwp`, `type` (3 kosakata), `segment`, `city` + 9 kunci lokasi ganda dengan alamat utama, `status`
  active|inactive|merged|blocked(lama), `entity_id` (PT pemilik data), `customer_group_id` (ditulis "" tak pernah dibaca),
  `assigned_sales_id`, `assigned_sales_name`, `sales_pic` (teks bebas), `sales_team[]{sales_id,name,role pic|co,split_pct}`,
  `credit_limit` (usang, selalu 0), `default_payment_term` (diproyeksikan tak pernah ditulis), `source_lead_id`,
  `lot_policy` vs `enforce_single_dye_lot`, `titipan_per_pt`, `shared_walk_in`.
- Server tidak mewajibkan `name` (boleh ""), tidak ada cek name≠pic_name; PATCH bisa mengosongkan name/pic_name.
- Tiga jalur buat: formulir (routers/customers.py), impor (routers/admin.py ~225-325, pic_name bawaan = name, cocokkan nama/
  kode/email dan menimpa assigned_sales_id diam-diam), konversi lead (services/crm_omnichannel_service.py ~140-195:
  name = company||name, addresses: [] → order bisa IndexError di sales_orders.py ~166-169).
- create_order (routers/sales_orders.py ~142-260) tidak cek kepemilikan/can_access_customer, tidak cek nama; entity_id SO =
  payload || customer.entity_id || PT aktif tanpa cek akses PT.
- Pemilih pelanggan (customers.py for_order ~56-66, dashboard.py ~105-108) memuat inactive/merged; tidak ada last_order.
- PATCH entity_id tanpa cek PT tujuan; POST /customers/{id}/addresses tanpa cek akses; reassign (crm.py ~100-137) alasan
  opsional, tanpa notifikasi; riwayat hanya audit_logs `customer_reassigned`.
- Sales disimpan 4 tempat (assigned_sales_id, assigned_sales_name, sales_pic, sales_team pic); enrich_customer membaca
  user_id/user_name yang tak pernah ditulis; create menerima assigned_sales_id tak dikenal.
- "Siapa sales": create/import pakai roles_in_category("sales") tanpa PT; reassign/checkout pakai sales_roster(entity)
  (services/incentive_targets.py ~73-94).
- Merge (customer_merge_service.py) memindah semua dokumen customer_id termasuk customer_balances & customer_credit_profiles
  yang punya indeks unik (customer, PT) → bisa gagal di tengah.
- Indeks customers: (entity_id,status), assigned_sales_id, customer_group_id, code (unik), segment; tanpa name/phone/npwp/
  sales_team.sales_id.
- Dokumen: ENTITY_REGISTRY.md ~1918-1957 & docs/KN_17_SALES_FORCE_CRM.md ~66-68 menyebut "record per entitas" ≠ kode.
- Faktur pajak cetak memakai customer_name pesanan, bukan tax_name.
- Glosarium KN_32: kata "toko" diganti "pelanggan" di teks pengaturan; makloon punya "Untuk toko" (toko milik sendiri?).
- Standar wajib: docs/blueprint/02_STANDAR.md (pengaturan, izin, layar, uji, D1–D8 data), migrasi = skrip --cek/--terapkan,
  dijalankan pemilik (H3).
