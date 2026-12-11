# D — Profil data pelanggan PRODUKSI (baca-saja, 11 Des 2026 17:04 WIB)

Izin pemilik 11 Des ("ya"). Skrip baca-saja (find/aggregate/count) dijalankan sekali di kontainer `kn-backend` VPS, DB `kainnusantara`.
Keluaran hanya angka + kode pelanggan (tanpa nama, HP, email). Catatan: produksi masih berisi data demo Okt + data latihan.

```
DB kainnusantara waktu 2026-12-11T10:04:49

== customers 14
status {'active': 14}
entity {'ent_ksc': 10, 'ent_kanda': 2, 'ent_6ebaa8f9768c': 2}
type {'Retailer': 1, 'Boutique': 1, 'Wholesaler': 1, 'Distributor': 2, 'Wholesale': 3, 'Retail': 5, 'VIP': 1}
segment {None: 3, 'Distributor': 2, 'Wholesale': 3, 'Retail': 5, 'VIP': 1}
cakupan kunci (ada di n dari 14 ): {'deposit_balance': 1, 'titipan_per_pt': 1, 'titipan_rev': 1, 'updated_at': 1, 'hygiene_applied_at': 3, 'training_peserta': 3, 'training_batch': 6, 'training_role': 6, 'country': 11, 'country_code': 11, 'province': 11, 'province_code': 11, 'city_code': 11, 'district': 11, 'district_code': 11, 'postal_code': 11, 'location_status': 11, 'npwp': 11, 'credit_limit': 11, 'sales_pic': 11, 'enforce_single_dye_lot': 11, 'lot_policy': 11, 'allocation_policy': 11, 'assigned_sales_id': 11, 'assigned_sales_name': 11, 'sales_team': 11, 'segment': 11, 'tags': 11, 'contacts': 11, 'payment_profile': 11, 'customer_group_id': 11, 'id': 14, 'code': 14, 'name': 14, 'pic_name': 14, 'phone': 14, 'email': 14, 'type': 14, 'city': 14, 'status': 14, 'created_by': 14, 'created_at': 14, 'addresses': 14, 'entity_id': 14}
pelanggan latihan 6
shared_walk_in 0
name kosong 0
pic kosong 0
name==pic (baku) 0 []
pic termuat di name 2 ['CUST-0009', 'CUST-0010']
HP kembar: grup 0 pelanggan 0 []
HP kosong 0
nama kembar se-PT: grup 0 []
nama sama di >1 PT 0

== pemilik: tanpa assigned_sales_id 3 ['CUST-0001', 'CUST-0002', 'CUST-0003']
tanpa PIC sales_team 3 | assigned≠PIC 0 [] | pemilik tak dikenal 0 [] | pemilik nonaktif 0 [] | sales_pic≠assigned_sales_name 0

== alamat: kosong 0 | >1 utama 0 [] | tanpa utama 0
credit_limit>0 5 | customer_group_id isi 0
kode tak baku 0 [] | kode kembar 0
nomor urut None | kode maks 14

== sales_orders
total 37 status {'shipped': 7, 'done': 17, 'confirmed': 3, 'picked': 2, 'expired': 4, 'partially_picked': 1, 'waiting_stock': 3}
tanpa sales_attribution 14
customer_id yatim 0 | ke merged 0 | PT pesanan≠PT pelanggan 0 | nama potret≠nama kini 0 | sales_id≠pemilik kini 8
umur belanja terakhir (pelanggan aktif): {'0-30': 7, 'belum pernah': 3, '61-90': 4}

== crm_leads 0 {} | tanpa company 0 | converted 0
indeks customers ['_id_', 'kn_entity_id_1__status_1', 'kn_assigned_sales_id_1', 'kn_customer_group_id_1', 'kn_code_1', 'kn_segment_1', 'uq_code', 'uq_id']
```

## Bacaan
- Bentuk masalah sama dengan dev: 3 pelanggan lama tanpa pemilik (CUST-0001..0003) tetapi 8 pesanan punya sales ≠ pemilik kini; `type` 7 nilai / 3 kosakata; `segment` kosong di 3; 6 pelanggan latihan.
- 14 dari 37 pesanan tanpa potret `sales_attribution` → wajib isi-awal sebelum pindah sales pertama (keputusan pemilik #2).
- `credit_limit` > 0 masih ada di 5 pelanggan (field usang CR-T1; skrip migrasi profil kredit belum dijalankan di produksi).
- Tidak ada duplikat HP/nama, nama kosong, atau nama = PIC saat ini — aturan baru tidak menolak data yang ada; 2 pelanggan nama tokonya memuat nama PIC (boleh).
- Umur belanja terakhir: 7 pelanggan ≤ 30 hari, 4 pelanggan 61–90 hari, 3 belum pernah belanja.
