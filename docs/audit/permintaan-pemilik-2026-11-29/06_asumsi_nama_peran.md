# Audit sisa asumsi nama peran / kategori peran (HEAD 7dda4d1, 29 Nov 2026)

Prinsip pemilik 29 Nov: akses dan izin harus sepenuhnya bisa dikontrol dan dicustom; berhenti berasumsi "ini peran siapa".
Hanya baca; tidak ada berkas repo diubah. Jalur `backend/` dan `frontend/src/` relatif ke `/home/user/KNHOST`.
Audit lama `docs/audit/konfigurasi-peran-2026-11-13/` (PR-01..PR-16) dan unit PR-T1..T9 + KP-T4 sudah menutup banyak hal;
yang dicatat di sini hanya yang MASIH ada di HEAD.

## 0. Ringkasan

* Yang sudah bersih: `require_role` dihapus (`backend/dependencies.py:121`); `role_satisfies` tidak lagi memutus apa pun di
  backend (hanya pembanding tampilan, `backend/services/config_service.py:807`); persetujuan memakai izin + tabel
  `approval_policies` yang bisa memilih peran kustom (`backend/services/approval_policy_service.py:449-485`, `:640-686`);
  `COST_SAFE_ROLES` kini diturunkan dari izin `costing.view` (`backend/core_utils.py:420-432`); cakupan data, halaman awal,
  kategori kerja, alamat notifikasi, lintas-PT menjadi sifat peran yang bisa diubah (`backend/role_registry.py:326-345`,
  `frontend/src/features/settings/entities/RoleTraitsPanel.jsx:10,36-37`).
* Sisa: tiga akar.
  1. **Peran Admin sebagai kasus khusus** (`role == "admin"`) di jalur persetujuan, kontrol dua orang, pengaturan, notifikasi, tampilan.
  2. **Kategori kerja** (`sales/sopir/desainer/gudang/pengawas`, `role_registry.py:332`) dipakai sebagai satu sakelar untuk
     banyak perilaku tak berkaitan (komisi, pemilik pelanggan, produk eksklusif, meja kerja, filter gudang, ekspor WMS).
     Kategori memang bisa diatur Admin, tetapi bundelnya tidak bisa dipecah dan daftarnya tetap lima.
  3. **Daftar nama peran tertulis** (manager/admin/finance/sales_admin/…) di segelintir gerbang backend, ±14 gerbang layar,
     dan **±218 entri `roles: [...]`** di rancangan menu (`frontend/src/config/hubTabs.js` 155, `navStructure.js` 63).
* Tambahan: aturan K-FIN-01 "Finance setara Manajer" masih hidup sebagai kode (`SETARA_PERAN`) selain sebagai izin bawaan.
* Rank (`role_registry.py:245,271`): peran kustom mewarisi rank peran acuan, tanpa acuan rank 1. Rank hanya dipakai membentuk
  baris bawaan persetujuan dan analisis peran (jenis b/c), tidak lagi memutus.

Jenis: **(a)** gerbang keras (memblokir/mengizinkan), **(b)** bawaan/preset/penerima, **(c)** hanya tampilan.
Tanda `[T]` = (a) yang bergantung pada KATEGORI/sifat peran yang bisa diatur (pelanggaran lebih ringan, tetapi bundel
tak bisa dipecah). Tanda `[A]` = bergantung pada nama peran `admin` (jangkar sistem). `[E]` = (b) yang bisa diedit di UI.
Ukuran S (<0,5 hari) / M (1-3 hari) / L (>3 hari). Risiko = risiko regresi akses.

## 1. Tabel temuan per domain

### 1.1 Penjualan / pesanan

| ID | Area · berkas:baris | Bergantung pada | Efek bagi pengguna | Pengganti | Jenis | Ukuran | Risiko |
|---|---|---|---|---|---|---|---|
| S1 | `backend/routers/sales_orders.py:476` | kategori `sales` | Pemilih roll dimatikan hanya untuk kategori sales (`roll_pick_sales`) | izin `order.pick_roll` atau pengaturan per peran | a [T] | S | rendah |
| S2 | `sales_orders.py:787`; `customers.py:128`; `admin.py:270` | kategori `sales` | `sales_id`/pemilik pelanggan otomatis hanya untuk kategori sales; selain itu wajib pilih sales | sifat "pemilik otomatis" atau izin `customer.own` | a [T] | M | sedang |
| S3 | `backend/dependencies.py:88`; `backend/services/product_exclusivity.py:60-63,114` | kategori `sales` | Produk eksklusif dan tahap tersembunyi hanya berlaku untuk kategori sales | pengaturan "peran terbatas produk" (daftar peran) atau izin `product.view_exclusive` | a [T] | M | sedang |
| S4 | `backend/routers/home.py:51-53` | nama `admin`/`manager` + `SETARA_PERAN` | Memilih `sales_id` di Performa Saya hanya admin/manager/finance | izin `sales_force.view` / `data_scope=semua` | a | S | rendah |
| S5 | `backend/routers/internal_requests.py:34-35,44-46,59-60,77,108,149,229` | tuple tertulis `("admin","manager","sales_admin")` | Hanya 3 peran itu yang melihat semua PIN, memilih sumber, memutus. Peran kustom tanpa acuan tidak bisa | izin `internal_request.convert/decide` (matriks sudah ada, `work_desks.py:86` memakainya) | a | S | sedang |
| S6 | `frontend/src/features/sales/SalesPortal.jsx:360`; `mobile/MobileSalesHome.jsx:89`; `crm/CustomerList.jsx:52`; `crm/CustomerFormModal.jsx:46-47` | `roleIs(["sales"])`, `categoryOf==="sales"`, `roleIs(["admin","manager"])` | Tombol/daftar sales dan "semua pelanggan" mengikuti nama peran, bukan izin/`data_scope` | `can(...)` + sifat `data_scope` dari `/api/roles` | a | S | rendah |
| S7 | `backend/services/amendment_service.py:709,724` | `PRICE_EDIT_ROLES` | Hanya alamat notifikasi; keputusan tetap izin `order.approve_price_edit` | notifikasi per pemegang izin (pola `notification_audience.py`) | b | S | rendah |
| S8 | `backend/services/so_tracker_service.py:16-25,40-60,108,126` | peta `DESK_ROLES`, `roles:["sales_admin"]`, `required_approval_role` | "Tindakan saya"/`can_act` di pelacak SO dinilai dari nama peran; label "Diputuskan Manajer" tertulis | `can_act` dari izin tahap; label dari tabel kebijakan | c (+a ringan untuk `can_act`) | M | rendah |

### 1.2 Pembelian / persetujuan

| ID | Area · berkas:baris | Bergantung pada | Efek | Pengganti | Jenis | Ukuran | Risiko |
|---|---|---|---|---|---|---|---|
| P1 | `backend/services/approval_policy_service.py:480` | `role in row.roles` (id peran) | Penyetuju dipilih per jenjang di layar Aturan Persetujuan; peran kustom boleh dipilih (`:674-678`) | Sudah memadai; tambah opsi "pemegang izin tertentu" | b [E] | - | - |
| P2 | `approval_policy_service.py:49-60,189-290` (`default_rows_for`, `roles_rank_at_least`) | rank peran & nama `manager/admin/finance` | Baris BAWAAN dibentuk dari rank/nama; peran kustom tanpa acuan tak masuk baris bawaan baru | Biarkan sebagai preset; jangan dibentuk ulang diam-diam | b [E] | - | - |
| P3 | 8 pengaturan enum: `config_catalog_case.py:62`, `config_catalog_contrabon.py:72,82`, `config_catalog_finance.py:37`, `config_catalog_interco.py:83,94`, `config_catalog_payment.py:236,299` | opsi tertulis `manager`/`admin` saja | Penyetuju kasus, kontrabon, amandemen, antar-PT, denda, hapus sisa hanya bisa "Manajer" atau "Admin"; peran kustom tak bisa dipilih | opsi dari registry peran (`items="roles"`) atau langsung pakai Aturan Persetujuan | a/b (pilihan tak dapat diperluas) | M | sedang |
| P4 | `backend/services/approval_matrix_service.py:145-147` + `backend/routers/purchase_orders.py:916,947`, `backend/routers/special_orders.py:1089` | `role == "admin"` | Admin menyetujui SEMUA jenjang PO/pesanan khusus sekaligus; peran lain satu jenjang | izin `purchase_order.approve_all_levels` (bawaan admin) | a [A] | S | rendah |
| P5 | `backend/services/dual_control.py:107-111,130-131`; kunci `kontrol.admin_boleh_sendiri` (`config_catalog_kontrol.py:233-234`) | `role == "admin"` | Hanya Admin bisa "memutuskan sendiri" meski aksi dua orang; daftar "admin tetap dua orang" ada, tapi pengecualiannya tak bisa diberikan ke peran kustom | izin `kontrol.self_approve` / daftar peran pengecualian pada pengaturan | a [A] | M | sedang |
| P6 | `backend/services/notification_service.py:162-175`; `approval_reminder.py:107`; 34 titik `recipient_role="<nama>"` (mis. `penalty_service.py:446`, `payment_variance_service.py:819`, `finance_case_service.py:364`, `color_lock_service.py:99`) | alamat `manager/admin/finance/warehouse` | Notifikasi persetujuan sampai ke peran kustom hanya lewat `notify_like` (sifat peran, bisa diedit) atau acuan | alamat dari pemegang izin (`notification_audience.py`) | b [E] | L | rendah |
| P7 | FE `frontend/src/features/admin/po/POCompactPanel.jsx:33`, `PODetailPanel.jsx:92` (`roleSatisfies(role, po.required_approval_role)`), `components/NotificationCenter.jsx:8-13` (`ROLE_RANK` tertulis), `purchasing/PurchaseApprovalView.jsx:100,381` | rank/nama peran | Tombol Setujui PO / persetujuan di notifikasi muncul menurut rank, bukan tabel kebijakan; peran kustom bisa melihat tombol yang ditolak server, atau tak melihat yang diizinkan | tombol dari `can_decide` server (`GET .../check` ada: `approval_policy_service.py:622`) + `can(perms,"purchase_order","approve")` | a | M | sedang |
| P8 | `backend/services/so_approvals.py:20-22,207-208`; `backend/role_registry.py:619-631` | `ROLE_RANK` | Hanya menentukan label/`required_approval_role` turunan; tidak lagi memutus | hapus bila tak ada pembaca | c | S | rendah |
| P9 | Bidang lama `required_approval_role` di dokumen (default `"manager"`): `routers/vendor_bills.py:456,519`, `routers/landed_cost.py:181`, `bootstrap.py:1461,2020` | nama | Hanya tampilan/notifikasi; keputusan tetap tabel | berhenti ditulis | c | S | rendah |

### 1.3 Keuangan / kas

| ID | Area · berkas:baris | Bergantung pada | Efek | Pengganti | Jenis | Ukuran | Risiko |
|---|---|---|---|---|---|---|---|
| F1 | `backend/services/finance_case_service.py:416-436` | `role_in(role,(need,"admin"))`, `role != "admin"` | Menutup kasus di atas ambang hanya `need` (manager/admin) atau peran acuannya; batas pengembalian dana hanya Admin | jalur `approval_policy_service.can_decide("case...")` + izin `case.approve_large` | a [A] | M | sedang |
| F2 | `backend/services/payment_variance_service.py:759-784` (baris 781 `role != "admin"`) | `role != "admin"` untuk batas nominal `refund`/`ap_writeoff` (kunci `payment.variance_writeoff_max_amount`) | Di atas batas hanya Admin; sisanya sudah via `can_decide` | satu aturan di Aturan Persetujuan (rentang nominal) | a [A] | S | rendah |
| F3 | `backend/services/penalty_service.py:508,533,589` | `role_in(..., (appr["role"],"admin"))` | Bebaskan/ubah denda hanya manager/admin (+acuan/setara) | `can_decide("penalty.waive")` + izin | a | M | sedang |
| F4 | `backend/services/grade_service.py:17,30-34,83` | `OVERRIDE_ROLES=("admin","manager")` + `SETARA_PERAN` | Override grade tanpa inspeksi hanya admin/manager/finance. Peran kustom tanpa acuan tak bisa | izin `inventory.override_grade` | a | S | rendah |
| F5 | K-FIN-01: `backend/role_registry.py:568-587` (`SETARA_PERAN`, `setara_untuk`); `backend/permissions_config.py:1132-1140`; `backend/bootstrap.py:674-711` | `finance` ⇒ lolos semua gerbang `manager` | Finance otomatis menyamai Manajer di gerbang nama; baris Aturan Persetujuan Manajer otomatis ditambah Finance saat migrasi | Cukup izin bawaan (`KFIN01_DEFAULT_PAIRS`, b) lalu hapus `SETARA_PERAN` setelah F1-F4, P4 selesai | a (kode) + b [E] (izin) | M | sedang |
| F6 | `backend/routers/bank.py:166-170` | `role in CROSS_ENTITY_ROLES` | Dokumen kas bergrup lama hanya untuk peran lintas-PT (sifat `cross_entity`, bisa diatur) | izin `cash.view_group` atau tetap sifat | b [E] | S | rendah |
| F7 | FE `frontend/src/features/finance/amendments/AmendmentDetailPanel.jsx:129`; `marketing/Campaigns.jsx:33` (`["admin","manager","finance"].includes`) | nama peran | Tombol putus amandemen / setujui tagihan kampanye | `can(...)` + hasil `can_decide` | a | S | rendah |
| F8 | `backend/services/sample_sale_service.py:415-422`; `marketing_cost_service.py:212,227`; `so_cancel_service.py:233` | `required_approval_role:"finance"`, `recipient_role="finance"` | Notifikasi/penanda tertulis ke Finance | alamat dari pemegang izin | b | M | rendah |

### 1.4 Gudang / logistik

| ID | Area · berkas:baris | Bergantung pada | Efek | Pengganti | Jenis | Ukuran | Risiko |
|---|---|---|---|---|---|---|---|
| W1 | `backend/services/location_scope.py:32-33,69-76` | `SCOPED_CATEGORY="gudang"`, `SUPERVISOR_ROLES` tertulis | Pagar lokasi hanya untuk kategori gudang. `is_supervisor` hanya menandai tampilan `/me` (baris 132); wewenang supervisor sebenarnya `wms.approve` (`placement_rules.py:54-57`) | pagar lokasi dari pengaturan peran ("dibatasi lokasi") | a [T] / c | M | sedang |
| W2 | `backend/services/logistics_service.py:48,295-297` | `PICKUP_CODE_HIDDEN_ROLES={"warehouse","driver"}` via `role_in` | Kode pickup disembunyikan dari gudang/sopir saja; peran kustom pemverifikasi melihat kode | izin `logistics.verify_pickup` (tak pegang = kode disembunyikan) | a | S | sedang |
| W3 | `logistics_service.py:145-158`; `:758` | kategori `sopir` | Hanya akun kategori sopir bisa ditugaskan jadi sopir | izin `logistics.deliver` | a [T] | S | rendah |
| W4 | `backend/routers/warehouses.py:37,187`; `backend/services/export_engine.py:60`; `export_registry_wms.py:75` | kategori `gudang`/`pengawas` | Daftar gudang master dan set ekspor WMS ditentukan kategori | izin (`wms.view`) + sifat | a [T] | M | sedang |
| W5 | `backend/services/return_disposition_service.py:190,447,465`; `routers/outbound_picking.py:357`; `services/rfid_v2_health.py:85`; `gate_review_service.py:214`; `rfid_incident_service.py:93` | tuple peran untuk pengingat/notifikasi | Alamat tertulis `warehouse_admin/manager/finance` | `reminder_policy.py` (sudah mode "izin") dipakai konsisten | b | M | rendah |
| W6 | FE `features/wms/StockOpnameTab.jsx:32`; `features/rfid/RfidDevicesView.jsx:63`, `RfidGateMonitorView.jsx:180`, `RfidTagsView.jsx:159` (`role === "admin"`); server: izin `rfid_device.configure` hanya admin (`permissions_config.py:746`) | nama peran | Tombol RFID admin-saja walau peran kustom diberi `rfid_device.configure`; opname RFID disembunyikan khusus `manager` | `can(perms,"rfid_device","configure")` | a | S | rendah |

### 1.5 Meja kerja / menu / navigasi

| ID | Area · berkas:baris | Bergantung pada | Efek | Pengganti | Jenis | Ukuran | Risiko |
|---|---|---|---|---|---|---|---|
| D1 | `backend/services/role_desk_service.py:12-16,318-324,360-377`; `backend/routers/work_desks.py:265-271` | `DESK_BY_CATEGORY` + `role=="admin"` | Meja Saya hanya ada untuk 5 kategori + admin; antrean per jenis meja ditetapkan kode (hanya penyaring antrean memakai izin, `:326-331`). Peran tanpa kategori = 404 | meja dirakit dari antrean yang izinnya dipegang (`QUEUE_PERMISSIONS` sudah ada) | a [T] | L | sedang |
| D2 | `frontend/src/config/hubTabs.js` (155 `roles: [...]`), `navStructure.js` (63) | daftar nama peran bawaan per menu/tab | Menu peran BAWAAN tertulis; menu hanya bisa DITAMBAH lewat izin (`backend/role_registry.py:511-538` `nav_added_for`) tak berkurang lewat jalur ini | menu dari katalog modul (`access_modules.py:968-975`) untuk semua peran, `roles` jadi preset | b (tidak bisa diedit utk menu tertulis) | L | tinggi |
| D3 | `frontend/src/config/roles.js:449-461` (`roleCanSee`) dan `:200-370` (`ROLE_NAV`), `:159` (`ROLE_SETARA`) | nama peran + `inherit` peran acuan | Peran kustom ber-acuan mewarisi daftar nama acuannya; tanpa acuan murni dari izin (`ROLE_NAV[id].add`, `:545`) | tetap; lihat §5 | b | - | - |
| D4 | `backend/role_registry.py:351-370` (`HOME_CHOICES`) | 14 view tertulis | Halaman awal dipilih dari daftar tetap; yang dipilih izin harus ada | tambah pilihan dari katalog menu | b [E] | S | rendah |
| D5 | `frontend/src/features/mobile/mobileLayout.js:5,32-35`; `MobileSalesApp.jsx:36` | halaman awal (bukan nama) | Sudah berbasis sifat peran | - | c | - | - |

### 1.6 SDM / penggajian / insentif / desain

| ID | Area · berkas:baris | Bergantung pada | Efek | Pengganti | Jenis | Ukuran | Risiko |
|---|---|---|---|---|---|---|---|
| H1 | `backend/services/hr_payroll_service.py:351-352` | kategori `sales` | Komisi hanya dihitung untuk akun kategori sales | pengaturan "peran berkomisi" (daftar peran, bertanggal berlaku) | a [T] | M | tinggi (uang gaji) |
| H2 | `backend/services/incentive_targets.py:64-75`; `routers/products.py:260`; `routers/crm.py:569` | `base_or_self=="sales"` atau kategori sales | Siapa yang boleh diberi target insentif/penanggung jawab pelanggan | sama dengan H1 | a [T] | M | sedang |
| H3 | `backend/services/analytics_facts.py:58` | kategori sales | Atribusi penjual di analitik | sama | a [T] | S | rendah |
| H4 | `backend/services/design_studio_service.py:661,751-754`; `design_gallery_service.py:620,645` | kategori `desainer`; `actor.role != "admin"`; target notifikasi `("designer",)`/`("manager","admin")` | Sisi komentar desainer vs penilai dan hak hapus komentar ditentukan kategori/Admin | izin `design_request.deliver` dan `design_request.assess` | a [T][A] | M | rendah |
| H5 | FE `features/hr/VisitsView.jsx:193`; `MyDesignerKpiSection.jsx:25,30-31`; `AiIllustrationPanel.jsx:147,169-170`; `rnd/design/FeedbackThread.jsx:49` | `roleIs(["sales"])`, `["designer","md",…]` | Tab/tombol KPI, kunjungan, hapus komentar menurut nama | `can(...)`/sifat peran | a | S | rendah |
| H6 | `backend/routers/marketing.py:87`; `backend/services/ai_tools.py:391` | `role $in [admin,manager,designer,sales,sales_admin]` / `[sales,sales_admin]` | Daftar PIC kampanye dan "sales_person" di asisten tak memuat peran kustom | `roles_in_category` atau pemegang izin (pola `inspection_service.py:700-708`) | a | S | rendah |

### 1.7 Pelaporan / visibilitas biaya / lain-lain

| ID | Area · berkas:baris | Bergantung pada | Efek | Pengganti | Jenis | Ukuran | Risiko |
|---|---|---|---|---|---|---|---|
| R1 | `backend/core_utils.py:420-432`; `routers/dashboard.py:83-85`; `finance_analytics.py:61-66`; `sales_returns.py:734,886`; `export_engine.py:49` | set id peran yang diisi ulang dari matriks `costing.view` | Bukan nama peran; diturunkan dari izin (pola benar) | - | b (OK) | - | - |
| R2 | `backend/services/ai_insights.py:138`; `notification_scope.py:40-44`; `saved_view_service.py:56-57,144,168,184-219` | `role == "admin"` | Admin melihat semua insight/notifikasi; hanya Admin boleh membagikan tampilan tersimpan | izin `saved_view.share`; `notifikasi.view_all` | a [A] | M | rendah |
| R3 | `backend/routers/scheduler.py:99`; `backend/server.py:435-436` | tuple tertulis | Pratinjau ringkasan harian hanya 4 peran bawaan; langganan WebSocket default bagi admin/manager | pilihan peran dari registry; izin `hr.view` | a | S | rendah |
| R4 | `backend/services/escalation_service.py:37,107,235`; `reminder_policy.py:65-66` | `TOP_ROLES=("admin",)`, rantai bawaan peran→peran | Rantai eskalasi bisa diatur (`notif.escalation_chain`), tapi puncak = Admin tertulis | tetap sebagai preset | b [E] | S | rendah |
| R5 | `backend/services/role_reality_service.py:304,475,522,529-541` | rank, `role=="admin"` | Alat analisis "kenyataan peran"; saran saja | - | c | - | - |

### 1.8 Jangkar Admin (kandidat tetap, jelaskan sebagai keputusan)

| ID | Area · berkas:baris | Efek | Jenis |
|---|---|---|---|
| X1 | `backend/routers/config.py:57,94,153`; `routers/settings.py:30,58` | Admin selalu boleh mengubah/membaca semua pengaturan (selain itu izin `settings.*`) | a [A] |
| X2 | `backend/services/access_guard.py:18-22,36,52,87,107-109`; `services/custom_role_service.py:22,608,885`; `routers/access_roles.py:111,157,162,188`; `services/user_admin_service.py:160-165`; `services/data_scope.py:108` | Peran Admin terkunci, hanya Admin memberi peran Admin, penjaga admin terakhir, `assignable_roles` hanya diedit Admin | a [A] (anjuran tetap) |
| X3 | `frontend/src/config/roles.js:394,400,565`; `routers/auth.py:56` | `role === "admin"` ⇒ `can()` selalu benar, tidak ada penyaring menu | a [A] |

## 2. Hitungan

Dihitung dari baris tabel di atas (satu baris = satu butir; gerbang yang tersebar di beberapa berkas dihitung satu).

| Jenis | Jumlah butir |
|---|---|
| (a) gerbang keras | 33 (11 bergantung kategori/sifat `[T]`, 9 bergantung nama `admin` `[A]`) |
| (b) bawaan/preset/penerima | 12 (6 bisa diedit di UI `[E]`: P1,P2,P6,F6,D4,R4; 6 tidak/tidak penuh: S7,F8,W5,D2,D3 dan R1 yang sudah benar) |
| (c) tampilan saja | 5 |

Rincian (a): S1-S6 (6), P3,P4,P5,P7 (4), F1-F5,F7 (6), W1-W4,W6 (5), D1 (1), H1-H6 (6), R2,R3 (2), X1-X3 (3) = 33.
(b): S7,P1,P2,P6,F6,F8,W5,D2,D3,D4,R1,R4 = 12.
(c): S8,P8,P9,D5,R5 = 5. Label-saja lain tidak dihitung (`so_tracker_service.py:21-23`, `components/GuidedActionPanel.jsx:17`, `role_registry.py:44`).

Ratchet frontend yang sudah ada: `scripts/guardrails/verify_role_gate_ui.py` (baseline `scripts/guardrails/baselines/role_gate_ui.json`)
menghitung 18 baris di 14 berkas (`--list`), jadi gerbang layar sudah dibatasi tidak boleh naik. Backend belum punya ratchet setara
(Z2 `docs/blueprint/02_STANDAR.md` §3.1 melarang `role_in`/`role_satisfies` tetapi tidak dijaga mesin).

## 3. Mana yang editable di UI (untuk jenis b)

* Aturan Persetujuan: ya, per jenis dokumen, per PT, per rentang nominal; boleh memilih peran kustom mana pun
  (`approval_policy_service.py:674-678`, layar `frontend/src/features/settings/ApprovalPolicyEditor.jsx`).
* Sifat peran (cakupan data, halaman awal, kategori kerja, alamat notifikasi): ya (`RoleTraitsPanel.jsx:10`), tetapi
  kategori hanya lima pilihan tetap (`role_registry.py:332-334`).
* Lintas badan usaha per peran: ya (`custom_role_service.py:42-47`, bagian `cross_entity`).
* Izin bawaan peran bawaan: ya, bertahan setelah restart (PR-T9); izin KFIN01/MNT1 hanya "menambah" saat pemasangan
  (`permissions_config.py:832-840,1132-1140`).
* Menu peran bawaan: hanya bisa ditambah lewat izin, tidak dikurangi lewat jalur izin (`role_registry.py:511-538`);
  pengurangan lewat `hidden_views` yang diedit Admin (`custom_role_service.py:179,510`).
* NON-editable: daftar nama di `hubTabs.js`/`navStructure.js`; 8 enum penyetuju di §1.2 P3; `PICKUP_CODE_HIDDEN_ROLES`,
  `OVERRIDE_ROLES`, `TOP_ROLES`, `CROSS_ENTITY_ROLES` di `internal_requests.py`, `SETARA_PERAN`.

## 4. Rantai persetujuan (butir 4 permintaan)

Cara dinyatakan sekarang (HEAD):
1. Izin pintu: `purchase_order.approve`, `order.approve`, dst. dari `approval_kinds.py` (`perm_pairs`) — wajib dipegang
   (`approval_policy_service.py:466-471`).
2. Jenjang dan batas nominal: baris `approval_policies` (`level`, `min_amount/max_amount`, `roles` = DAFTAR ID PERAN atau
   `any_holder`) — `approval_policy_service.py:105-129`, penyetuju memutus bila `role in roles` (`:480`).
3. Isi awal dari pengaturan lama bernilai nama peran (`approval.*`, `amendment.approver_role`,
   `antar_entitas.approval_role`, dst.) lewat `default_rows_for` (`:189-290`) dan rank (`roles_rank_at_least` `:49-60`).
4. Bidang tampilan lama `required_approval_role` ("manager"/"admin") tetap ditulis di dokumen dan dipakai alamat
   notifikasi (`notification_service.py:165`, `so_tracker_service.py:48`).
5. Pengecualian Admin: lewati semua jenjang (P4) dan pengecualian dua orang (P5).

Versi berbasis izin/pengaturan yang disarankan:
* Pertahankan tabel `approval_policies`, tetapi isi `roles` menjadi **pemegang izin ber-tingkat**: jenis izin baru
  `<sumber_daya>.approve` + `limit` per peran (batas nominal tersimpan di peran, mis. "dapat menyetujui sampai Rp X"), sehingga
  jenjang = "siapa pun yang izin + batasnya mencakup nilai ini". Peran kustom langsung ikut tanpa mengubah baris kebijakan.
  Pilihan antara: (i) kolom batas per (peran, jenis) di Peran & Hak Akses, atau (ii) tetap daftar peran per jenjang tetapi
  tambah "semua pemegang izin dengan batas ≥ nilai". Rekomendasi (ii) dulu (S/M), sebab sudah 90% ada (`any_holder`).
* Ganti 8 enum penyetuju (P3) dengan referensi ke jenis dokumen di Aturan Persetujuan, atau jadikan `items="roles"`.
* "Admin menyetujui semua jenjang" (P4) → izin `<sumber>.approve_all_levels`; "diputuskan sendiri" (P5) → izin
  `kontrol.self_approve` atau daftar peran pada `kontrol.admin_boleh_sendiri`.
* Hapus `required_approval_role` dari alamat notifikasi: kirim ke pemegang izin pada jenjang berjalan
  (`who_can_decide`, `approval_policy_service.py:497-512`).

## 5. Menu dan navigasi (butir 5)

* Menu **tidak murni dari izin**; ini hibrida. Dua lapis:
  1. Statis: tiap menu/tab membawa `roles: [...]` nama peran bawaan (`hubTabs.js`, `navStructure.js`), diputus
     `roleCanSee` (`frontend/src/config/roles.js:449-461`).
  2. Dinamis dari server: katalog modul memetakan izin → id menu (`backend/access_modules.py:968-975`),
     jadi `ROLE_NAV[id].add` untuk peran kustom (`roles.js:545`), `NAV_EXTRA` untuk peran bawaan (`roles.js:523-528`),
     dan penyaring `accessBlocks` (`roles.js:406-415`).
* Peran kustom TANPA peran acuan: bisa mendapat menu apa pun murni dari izin (modul), kecuali id menu yang belum dimasukkan ke
  `MODULE_CATALOG[*].nav` atau yang bersyarat aksi (`VIEW_ACTION_REQUIREMENTS`). Menu bertanda `roles:["admin"]` saja tetap
  bisa dibuka lewat modul bila id-nya ada di katalog (komentar `hubTabs.js:387`).
* Peran kustom DENGAN acuan: mewarisi seluruh `roles` statis acuannya (`roles.js:459` `rule.inherit`), lalu dikurangi
  `hidden_views`/modul "Tidak ada". Jadi menu "terbuka kecuali dicabut", bukan "tertutup kecuali diberi" (pola yang
  menjadi akar PR-01).
* Peran bawaan: menu tertulis; izin yang ditambah Admin menambah menu (`nav_added_for`), tetapi mencabut izin tidak
  menghapus menu tertulis kecuali modul menjadi "Tidak ada".
* Meja Saya: tidak ada tanpa kategori kerja (`work_desks.py:265-271`); halaman awal pilihan terbatas 14 (`role_registry.py:351`).
* Kesimpulan: ya untuk peran tanpa acuan, tetapi dua jenis peran berlaku berbeda. Perlu satu aturan: "menu = irisan
  `roles` preset ∪ katalog izin, dan preset hanya mengisi saat pembuatan peran".

## 6. Rencana bertahap (butir 6)

Fase 0 (S, cepat, risiko rendah) — tutup yang jelas salah:
 * P7/F7/W6/H5/S6 (gerbang layar → `can(...)`): turunkan baseline `verify_role_gate_ui` ke 0 (14 berkas).
 * S4, S5, F4, W2, H6, R3 (izin sudah ada atau mudah dibuat): ganti tuple dengan izin; uji peran kustom tanpa acuan.
 * Tambahkan ratchet backend untuk `role_in(`, `reg.role_in`, `== "admin"`, `category_of(` (pola `verify_role_gate_ui.py`).

Fase 1 (M) — persetujuan:
 * P3 (8 enum) → peran bebas/Aturan Persetujuan; F1/F2/F3 → `can_decide`; P4/P5 → izin.
 * Notifikasi persetujuan ke pemegang izin jenjang (P6/F8, mulai dari jenis nilai tinggi).

Fase 2 (M-L) — pecah kategori (T):
 * Ganti sakelar kategori dengan sifat atau izin satu per satu: H1/H2 (komisi, **paling berdampak uang**), S2/S3,
   W1/W3/W4, H4. Kategori tetap ada hanya sebagai PRESET saat membuat peran.
 * D1: meja kerja dirakit dari antrean berizin (`QUEUE_PERMISSIONS`), kategori hanya memilih tata letak bawaan.

Fase 3 (L) — menu:
 * D2/D3: jadikan `roles:` hanya preset; sumber kebenaran = katalog modul; pastikan semua id menu ada di `MODULE_CATALOG`.
   Uji: sapu menu peran kustom tanpa acuan vs peran bawaan identik izinnya harus sama.

Fase 4 (S) — K-FIN-01: setelah F1-F4 dan P4 selesai, hapus `SETARA_PERAN` (`role_registry.py:568`); Finance setara Manajer
hanya sebagai izin bawaan (`KFIN01_DEFAULT_PAIRS`).

Boleh tetap sebagai preset yang bisa diedit (jenis b): izin bawaan peran bawaan, baris bawaan Aturan Persetujuan
(`default_rows_for`), sifat bawaan (`PRT4_BUILTIN_TRAITS`), rantai eskalasi bawaan (`reminder_policy.py:65`), pilihan halaman
awal. Jangkar Admin (X1-X3) boleh tetap sebagai peran terkunci "pemilik sistem" asalkan ditulis sebagai keputusan pemilik
dan semua pengecualian lain (P4, P5, R2) dipisah menjadi izin yang bisa diberikan ke peran lain.

## 7. Catatan metode dan batas

* Metode: `grep` pada `role ==`, `role_in(`, `role_satisfies`, `category_of(`, `required_approval_role`, `desk_of`,
  `*_ROLES`, `is_admin`, `"admin"`, `recipient_role=` di `backend/routers`, `backend/services`, `backend/*.py`, dan
  `roleIs(`, `.role ===`, `roleSatisfies`, `isAdmin`, `categoryOf(`, `roles:[` di `frontend/src`.
  Tidak menjalankan server; tidak menguji perilaku.
* Berkas uji, `seed_*.py`, `scripts/`, `backend_test_*` dikecualikan.
* Butir yang sudah ditutup unit PR-T1..T9 dan KP-T4 (PR-01..PR-05, PR-11) tidak dilaporkan ulang kecuali sisanya masih ada.
* Hitungan butir adalah hitungan butir kerja (gerbang logis), bukan baris kode; baris kode tertulis di kolom berkas.
