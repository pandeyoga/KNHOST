# Gap C — Meja kerja, menu, alat izin, pratinjau, gerbang (29 Nov 2026)

Riset saja; tidak ada berkas repo yang diubah. HEAD `ad01b07` (`main`). Jalur `backend/`, `frontend/src/`, `scripts/`,
`docs/` relatif ke `/home/user/KNHOST`. Server tidak dijalankan; semua klaim dari membaca kode.

Dasar yang mengikat:
- `docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md`: tiga "Prinsip pemilik" (wewenang hanya dari izin; nilai bisnis
  adalah pengaturan; peta dampak wajib) dan jawaban C1–C8 (showroom, kasir memegang uang, kasir hanya lokasinya).
- Permintaan baru: nominal disamarkan per peran kustom ("••••"); daftar dan kolom tetap tampil.

Agar tidak berulang, berkas ini **merujuk** ke audit yang sudah ada:
- audit 06 (`docs/audit/permintaan-pemilik-2026-11-29/06_asumsi_nama_peran.md`): D1–D5, P4, P6, P7, S8, W1, X3;
- audit 05 (`…/05_nilai_aturan_tertanam.md`): A2-9, A2-10;
- audit 07 (`…/07_visibilitas_nominal.md`, peta field uang dari agen lain): G1–G4, §3.2 butir 1–12, §4, §5, P1–P16.

Isi di bawah ini hanya yang belum tercakup ketiganya, atau yang khas meja, pratinjau, kartu, dan alat peran.

Skala: **T** = tinggi (wewenang atau uang bocor, atau fitur peran kustom mati), **S** = sedang, **R** = rendah.

---

## 1. G-IZIN — meja, menu, dan aksi yang tidak mengikuti izin

Rujukan, tidak diulang: Meja Saya per kategori dan 404 (**D1**); menu `roles:[...]` (**D2/D3**); halaman awal (**D4**);
alamat notifikasi per nama (**P6**); tombol PO menurut rank (**P7**); `can_act` Pelacak SO (**S8**).

**IZ-01 (T) — Seluruh Meja Keuangan berpintu satu izin yang tidak berkaitan dengan sebagian besar antreannya.**
- Pintu `payment_variance.decide` ada di server (`backend/routers/work_desks.py:248`), menu
  (`backend/access_modules.py:887-889`), dan layar (`frontend/src/features/finance/FinanceDesk.jsx:198`).
- Padahal tiap kelompok punya izin sendiri (`FinanceDesk.jsx:73-114`): faktur pajak `tax_invoice.create` (:83), denda
  `penalty.issue` (:95), opname kas `cash.create` (:104), LPJ `cash_advance.view` (:110).
- Akibat: peran kustom "Kasir", "Pajak", atau "Penagih" tanpa izin memutus selisih tidak punya meja; Meja Saya juga
  tertutup bagi mereka (D1).
- Rekomendasi: pintu = salah satu izin kelompok; server menyaring antrean per izin dengan satu tabel (pola
  `QUEUE_PERMISSIONS`, `backend/services/role_desk_service.py:18-31`, dan `_queue_allowed` :327); layar membaca tabel itu
  dari server, tidak menulis ulang `PERLU_TINDAKAN`.

**IZ-02 (T) — Meja Admin Sales dan Meja Keuangan mengirim antrean yang tidak boleh dilihat; saringan hanya di layar.**
- Meja Keuangan: hanya `lapor_bayar` dan `mutasi_berkode` yang disaring izin di server
  (`backend/services/work_desk_service.py:579,612`). Antrean lain terkirim ke setiap pemegang pintu, termasuk nilai retur,
  saldo buku opname, nominal PD, dan denda. Kelompoknya hanya disembunyikan di layar (`FinanceDesk.jsx:146-157`).
- Meja Admin Sales tidak menyaring apa pun (`work_desk_service.py:202-460`; pintu `order.confirm`, `work_desks.py:100`).
- Akibat: isi antrean terbaca lewat DevTools/API. Penyamaran nominal di layar tidak menolong antrean yang tetap ada di
  muatan. Ini kasus meja yang konkret dari audit 07 §3.2 butir 1.
- Rekomendasi: saring antrean di server lebih dulu (IZ-01), lalu samarkan baris yang tersisa (NM-01).

**IZ-03 (S) — Aksi lama "di tempat" Meja Admin Sales tidak dipagari izin.**
- `verify`, `fulfill`, `release`, dan `print` dijalankan tanpa `can(...)`
  (`frontend/src/features/sales_admin/SalesAdminDesk.jsx:38,131-134`).
- Server menuntut `order.verify` plus pintu Aturan Persetujuan `so_verify` (`backend/routers/work_desks.py:116-118`), dan
  `internal_request.convert` untuk dialog pemenuhan (`work_desks.py:85-91,133-135,172-174`).
- Akibat: peran kustom ber-`order.confirm` tanpa kedua izin itu membuka dialog yang langsung 403.
- Rekomendasi: pindahkan ke `frontend/src/features/sales_admin/deskRowActions.js` (pola gelombang 2: aksi ditukar menurut
  izin; tanpa izin → pindah layar).

**IZ-04 (S) — Putus di tempat untuk PO, retur, dan harga khusus hanya memeriksa izin modul di layar.**
- SO sudah benar: `approval_id` hanya dikirim bila `approval_policy_service.can_decide` lolos
  (`backend/services/role_desk_service.py:104-137`).
- PO, retur, dan harga cukup lolos `can(perms, ...CAN_DECIDE[kind])`
  (`frontend/src/features/desks/roleDeskActions.js:150-161`). Baris `po_acc` dan `retur_acc` dibangun tanpa pemeriksaan
  jenjang (`role_desk_service.py:156-165`).
- Akibat: pemegang `purchase_order.approve` yang berada di luar baris jenjang mendapat dialog keputusan, lalu ditolak.
  Ini sisi meja dari P4/P7.
- Rekomendasi: server menulis `can_decide` per baris untuk semua antrean persetujuan, memakai pemeriksa yang sama dengan
  SO. Pembaca kebijakan bersinggah sudah ada (`singgah_kebijakan`).

**IZ-05 (S) — Penerima "Giliran saya" menyingkirkan pemegang izin berkategori `pengawas`.**
- Aturannya ada di `backend/services/turn_notification_service.py:66-82`; antrean "Giliran saya" dibangun dari notifikasi
  ini (`role_desk_service.py:44-91`). Ini gerbang kategori [T] yang belum ada di audit 06.
- Akibat: peran kustom berkategori pengawas yang sebenarnya pelaksana (mis. Kepala Showroom yang juga kasir) tidak
  pernah menerima giliran pelaksana.
- Rekomendasi: jadikan sifat peran ("terima giliran pelaksana") atau pengaturan per aturan giliran.

**IZ-06 (S) — Pratinjau hanya memeriksa izin; server juga memagari cakupan data.**
- Pemeriksaan di layar: registri `frontend/src/features/documents/preview/docPreviewRegistry.js:236-241` dan panel
  `frontend/src/features/desks/DeskDocPanel.jsx:56`.
- Pemeriksaan di server: SO memeriksa pemilik (`backend/routers/sales_orders.py:849-857` →
  `backend/services/sales_ownership.py:115-129`, menurut sifat `data_scope`).
- Hanya satu antrean yang dikecualikan, dan itu ditulis tangan: `queue:desain_bebas`
  (`frontend/src/features/desks/deskPanels.js:68`).
- Akibat: peran kustom `data_scope=sendiri`, atau yang berpagar lokasi, membuka baris Giliran/Pelacak milik orang lain →
  pop-up `ErrorNotice` 403. Sapuan tidak menangkap ini (SW-04).
- Rekomendasi: server menulis `can_preview` per baris memakai aturan cakupan endpoint baca. Cadangannya: 403 cakupan
  jatuh ke `GenericPanel`.

**IZ-07 (R) — Teks "Bukan wewenang meja ini" mengandaikan peran.**
- `not_my_desk` ditulis per meja (`work_desk_service.py:456,899-901,1121,1357`), sehingga salah bagi peran kustom.
- Rekomendasi: turunkan dari pasangan izin yang tidak dipegang.

**IZ-08 (R) — "Pesanan saya" dan "Kiriman" dicocokkan lewat nama tampilan.**
- Lihat `role_desk_service.py:182` (`created_by == name`) dan `:304` (`driver_name == name`). Aturan milik bersama
  `sales_ownership.owns` (`sales_ownership.py:122`) tidak dipakai.
- Akibat: dua akun bernama sama saling melihat. Ini penting bila nominal "hanya milik sendiri" (audit 07 P10).
- Rekomendasi: satu definisi milik.
---

## 2. G-SWEEP — peran kustom saat ini tidak bisa diverifikasi

**SW-01 (T) — Sapuan "semua peran" hanya mencakup 7 dari 13 peran bawaan.**
- `AKUN` (`scripts/audit_sales_roles_ux.py:86-95`) memuat sales, sales_admin, finance, warehouse, manager, admin, designer.
  Matriks (`backend/permissions_config.py`, `DEFAULT_PERMISSIONS`) punya 13 peran.
- Tidak tersapu: `md`, `md_quality`, `qc`, `sample_admin`, `warehouse_admin`, `driver` (pemilik Meja MD/Gudang/Sample).
- Gate tetap memberi label "SEMUA peran" (`scripts/gate.sh:723`). Baris `("*","/md/desk")` dibenarkan dengan "menu peran
  md" (`audit_sales_roles_ux.py:301`), padahal md tidak pernah disapu.
- Rekomendasi: `AKUN` diturunkan dari registri peran dan akun seed, dan peran tanpa akun membuat sapuan merah.

**SW-02 (T) — Menu dihitung statis dari daftar nama peran.**
- `visible_views` membaca `roles:[...]` hub dan `ROLE_NAV` (`audit_sales_roles_ux.py:326-383`), lalu masuk dengan akun demo
  (:502-509).
- Yang tidak dibaca: katalog modul (`backend/access_modules.py`: `nav`, `VIEW_ACTION_REQUIREMENTS` :885-897) dan
  `hidden_views`/`view_resources`/`view_actions` dari `/auth/me` (`backend/routers/auth.py:54-58`).
- Akibat: peran kustom, baik tanpa acuan maupun berpacuan lalu dicabut, tidak bisa disapu.

**SW-03 (T) — `TERGATED_DI_KODE` memaafkan per (layar, path), bukan per izin; sebagian alasannya usang.**
- Cara kerja: kunci di `audit_sales_roles_ux.py:114-311`, dibaca `gated_reason` (:314-317). Satu baris memaafkan endpoint
  itu untuk semua peran. Isinya 70 baris: 24 `my-desk`, 12 `purchasing`, 4 berkunci `*`.
- Contoh usang:
  - 10 baris `purchasing` (mis. :270) beralasan `user.role === 'finance'`. Kode kini memakai `can(purchase_order.create)`
    (`frontend/src/features/admin/PurchaseOrderManagement.jsx:136-143`). Peran kustom ber-`purchase_order.create` tanpa
    izin gudang/makloon/kontrak akan mendapat dropdown mati, dan itu ikut dimaafkan.
  - `("customers-crm","/incentive-rates")` dan `"/sales/leaderboard"` (:182-185) beralasan `isManager`. Keduanya tidak
    lagi dipanggil di `frontend/src/features/crm/` (grep nol).
  - `("*","/finance/desk")` (:204) beralasan "hanya dibuka peran finance", padahal pintunya izin (IZ-01).
- Tidak ada pemeriksa baris usang.
- Rekomendasi: nilai baris berupa data yang bisa diperiksa mesin (`{"pagar": [("purchase_order","create")], "butuh":
  [("warehouse","view")], "alamat": "berkas:baris"}`). Sapuan sintetis (SW-08) memerahkan peran yang memegang `pagar` tanpa
  `butuh`; baris tanpa pemanggil, atau yang `alamat`-nya tidak lagi memuat `can(` yang disebut, juga merah.

**SW-04 (S) — Path berparameter tidak diketuk; tuan rumah global tidak terpetakan ke layar.**
- Path berisi `${` dilewati (`audit_sales_roles_ux.py:479`).
- `PartyCardHost` dan `DocPreviewHost` dipasang global (`frontend/src/AppViewRouter.jsx:477`;
  `frontend/src/features/documents/preview/DocPreviewModal.jsx:56-60`), di luar cabang `activeView` yang dibaca
  `view_to_file` (:386-421).
- Akibat: pemuat pratinjau (`docLoaders.js`), kartu pihak (`/customers/{id}/card/*`), dan rincian baris meja tidak pernah
  disapu. IZ-06 lolos karena ini.

**SW-05 (S) — Penutupan impor hanya 2 tingkat.**
- `closure(files, depth=2)` (`audit_sales_roles_ux.py:433`).
- Rantai panel meja lebih dalam: `RoleDesk` → `DeskQueueCard` → `DeskRowDetail` → `deskPanels` → `DeskDocPanel` →
  `useDocStack` → registri → `bodies/*`.
- Rekomendasi: penutupan transitif penuh, ditambah daftar berkas infrastruktur yang dikecualikan.

**SW-06 (S) — Uji pengunci sapuan memakai himpunan izin tulisan tangan.**
- Empat himpunan saja (sales, desainer, gudang, manajer) di
  `frontend/src/features/__tests__/mejaG3SapuanPagar.test.js:64-74`.
- Polanya benar (render, klik semua, nol panggilan terlarang), tetapi tidak menjelajah kombinasi izin.

**SW-07 (R) — Pratinjau peran di editor tidak memuat meja maupun nominal.**
- `preview_role` hanya mengembalikan `turn_alerts`, `screens`, `levels`, `summary`, dan `nav_added`
  (`backend/services/custom_role_service.py:816-840`).
- Yang tidak terlihat oleh Admin saat menyusun peran: antrean Meja Saya yang akan tampil, "peran ini tidak punya meja"
  (404, D1), endpoint yang akan 403, dan kelompok nominal yang tersamar.

**SW-08 — Usulan: sapuan peran kustom sintetis.**
1. **Pembangkit peran** (dev/uji saja, dibungkus `run_with_restore`, `scripts/guardrails/_common.py`). Per `--seed`, buat N
   peran lewat `POST /api/access/roles`: (a) satu modul per peran untuk tiap tingkat `levels_available`; (b) semua modul
   kecuali satu; (c) subset acak 3–8 modul; (d) sifat acak (`data_scope`, kategori kosong/lima, lintas PT, lokasi);
   (e) "Tanpa Acuan" dan "Manajer Kosong"; (f) kombinasi `nominal.*` tersamar (audit 07 §4.1).
2. **Menu dari server**: `screens` pratinjau peran (`custom_role_service.py:839`) ditambah `/auth/me`.
3. **Ketuk**: GET literal; GET berparameter dengan id contoh per `ref_type` dari meja peran itu sendiri; endpoint pratinjau
   tiap baris yang `canPreview`-nya benar (harus 200, menangkap IZ-06); bagian kartu sesuai `sections_allowed`.
4. **Penilaian**: 403 pada layar/panel yang terlihat = merah, kecuali baris SW-03 yang `pagar`-nya tidak dipegang. Untuk
   peran tersamar, kunci uang berisi angka atau `Rp\s?\d` di `subtitle/body/detail` = merah (lanjutan audit 07 §5.8).
5. **Jest berbasis sifat**: `mejaG3SapuanPagar` diberi generator izin acak. Mock axios menjawab 403 menurut peta endpoint →
   izin yang sudah dibangun sapuan (`perm_to_endpoints`, `audit_sales_roles_ux.py:547`, diekspor ke JSON). Dirender:
   `RoleDesk` (me/md/warehouse_admin), `SalesAdminDesk`, `FinanceDesk`, `DocPreviewModal` per `docType`, `PartyCardHost`.
   Lulus bila nol panggilan berjawab 403 dan nol `ErrorNotice`.
6. **Biaya**: satu putaran latar per gelombang (`docs/blueprint/03_LINGKUNGAN_UJI.md` §6); seed dicatat agar bisa diulang.

---

## 3. G-NOMINAL — meja, pratinjau, kartu, HP

Inventaris field dan jalur bocor umum (teks Rupiah, urutan, `formatCurrency` Rp 0, PDF, notifikasi, HP) sudah ada di audit
07 §2–§3. Yang berikut adalah titik kait dan celah khas domain ini.

**NM-01 (T) — Semua meja memakai pembangun `_row`/`_queue`, tetapi `value` tidak menyebut kelompok nominalnya.**
- Pembangunnya ada di `backend/services/work_desk_service.py:106-145`; `role_desk_service.py:10` mengimpornya; total
  dijumlah dari baris (:135-136).
- Audit 07 §5.1 memetakan kelompok lewat `ref_type`. Di meja itu tidak cukup:
  - `ref_type: customer` punya dua arti (`deskPanels.js:7-10`);
  - `retur_acc` mencampur retur jual dan beli, artinya `harga_jual` dan `harga_beli` (`role_desk_service.py:160-165`);
  - opname kas `ref_type: bank_account` bernilai saldo buku (`work_desk_service.py:852-856`);
  - harga khusus bernilai harga satuan (`role_desk_service.py:174`).
- Rekomendasi: `_row(value_family=...)` wajib, dijaga ratchet; `_queue` menyamarkan sebelum menjumlah dan hanya mengirim
  total bila semua baris terlihat, ditambah `value_masked` agar layar mematikan urut nilai; di titik yang sama, saring
  antrean menurut izin (IZ-01/02).

**NM-02 (T) — Model nominal tidak punya kelompok "kas & bank".**
- Kelompok audit 07 §4.1 (jual, pokok, beli, piutang, hutang, komisi, laporan) tidak memuat saldo buku opname
  (`work_desk_service.py:856`), nominal PD (:880), maupun pratinjau Pindah Dana/Opname/Kas Keluar
  (`docPreviewRegistry.js:121-159`).
- Kasir showroom (C3/C6) memegang kas, tetapi mungkin tidak boleh melihat harga SO, atau sebaliknya.
- Rekomendasi: kelompok `nominal.kas_bank`, atau keputusan tegas kas termasuk kelompok mana (Q2).

**NM-03 (T) — Antrean "jumlah" tetap membawa nilai uang di muatan.**
- `sampel_saya` memakai `value_kind="count"`, tetapi barisnya `_so_rows` dengan `value = grand_total`
  (`role_desk_service.py:94-98,191`). Layar menyembunyikannya (`frontend/src/features/desks/GenericDeskPanel.jsx:15`).
- Rekomendasi: antrean `count` dan `qty` tidak mengirim nilai uang.

**NM-04 (S) — Nominal di subjudul meja yang belum ada di audit 07.**
- Dua subjudul belum dicatat:
  - harga normal → diminta (`role_desk_service.py:171-173`);
  - "kontrak Rp … → final Rp …" (`work_desk_service.py:425`), lihat CC-01.
- Pencarian kartu meja ikut menyaring `subtitle` (`frontend/src/features/sales_admin/DeskQueueCard.jsx:134-135`), jadi
  angka bisa dicari meski nilainya disamarkan.
- Rekomendasi: subjudul disusun dari potongan berkelompok `[{teks}, {nominal, kelompok}]`; teks cari hanya dari potongan
  yang terlihat.

**NM-05 (S) — Rendering uang meja tersebar dan aritmetikanya ditulis ulang di banyak tempat.**
- Desktop: `DeskQueueCard.jsx:67-72,184-191`; `GenericDeskPanel.jsx:12-18`; total dijumlah ulang di layar
  (`FinanceDesk.jsx:176`); `frontend/src/features/sales_admin/SoTrackerCard.jsx:26,141,153`.
- HP: `frontend/src/features/sales/mobile/MobileSalesAdminDesk.jsx:37-38,79-83`; ubin "Nilai antrean" (:189,208);
  `MobileMdViews.jsx:69,288-303,434`.
- Rekomendasi: satu `DeskValue` dan satu `queueTotal()` untuk desktop dan HP; ratchet melarang
  `formatCurrency(Number(row.value)` baru.

**NM-06 (S) — Isi pratinjau memformat uang sendiri.**
- 16 dari 21 berkas `bodies/*` memanggil `formatCurrency` langsung; terbanyak `SalesOrderPreview` dan
  `FundTransferPreview` (10 kali).
- `PreviewLines`/`PreviewTotals` (`frontend/src/features/documents/preview/previewParts.jsx:25-67`) tidak tahu mana uang.
- Rekomendasi: kolom `money: "<kelompok>"` di bagian bersama; penjaga melarang `formatCurrency` di `bodies/*` di luar
  bagian bersama.

**NM-07 (S) — Kartu pihak memakai mekanisme ketiga, dan rencana kartu menambah yang keempat.**
- K-18 mengosongkan bagian tanpa izin menjadi `None` (`backend/services/party_card.py:46-49,63-80`).
- Rencana kartu memakai `amount_visible`/`price_visible` dari izin modul
  (`docs/superpowers/plans/2026-11-29-kartu-pihak-bagian-1.md:107-120`), dan layarnya menampilkan kolom Sisa, Nilai
  tagihan, dan Harga **hanya bila** bendera itu benar (:228-235). Kolomnya hilang, bukan "••••".
- Rekomendasi:
  - satu redaktor nominal (audit 07 §5.2);
  - K-18 tetap untuk bagian yang tidak boleh dibuka sama sekali;
  - angka di bagian yang terbuka disamarkan per kelompok.

**NM-08 (S) — Persetujuan dari meja vs nominal.**
- Dialog keputusan di meja memuat `amount` (`roleDeskActions.js:67-71`); antrean Pusat Persetujuan juga
  (`backend/services/approval_backlog_service.py:543-546`).
- Bila audit 07 P7 diputus "penyetuju wajib melihat", editor peran harus mencegah `*.approve` tanpa `nominal.<kelompok>`,
  atau memperingatkannya di pratinjau peran (SW-07).

---

## 4. G-DAMPAK — fitur yang akan patah atau tidak konsisten

**DP-01 (T) — Vendor biaya bertabrakan dengan Pusat Persetujuan, Meja Keuangan, dan pratinjau.**
- Rancangan menaruh tagihan biaya di `vendor_bills` (`bill_type="expense"`), memakai izin `expense_bill.approve`, dan
  menyatakan "tidak ada antrean baru" (`docs/superpowers/specs/2026-11-29-vendor-biaya-design.md:220,343`).
- Di HEAD, antrean `vendor_bill` menghitung semua `vendor_bills` yang `pending_approval`
  (`backend/services/approval_backlog_service.py:139-140`), dan tombol Setujui-nya memakai `vendor_bill.approve` (:638-640).
- Akibatnya dua arah: pemegang `vendor_bill.approve` (pembelian/MD) melihat tagihan biaya dan menekan tombol yang berujung
  403, melanggar tujuan "MD tidak mendapat apa-apa" (:298); pemegang `expense_bill.approve` saja tidak mendapat tombol.
- Masalah yang sama ada di kelompok "Hutang jatuh tempo" Meja Keuangan (`FinanceDesk.jsx:87-89`), papan `/home/finance`
  (`backend/services/home_service.py:280`), dan pratinjau `vendor_bill` (`docPreviewRegistry.js:59-65`). Pratinjau itu
  berizin tunggal, padahal rancangan memakai `require_any_permission(vendor_bill.view, expense_bill.view)` (:296), dan
  isinya mengandaikan PO dan barang.
- Rekomendasi: antrean `expense_bill` sendiri dan `bill_type ≠ expense` di `vendor_bill`; `ACTION_META` baru dan
  `DOOR_QUEUE` (`scripts/guardrails/verify_approval_queues.py`); izin pratinjau berbentuk larik dan `Body` bercabang;
  kelompok meja "Tagihan biaya menunggu".

**DP-02 (T) — Kasir showroom tidak punya meja, dan antrean kas tidak mengenal lokasi.**
- Kasir tidak punya pintu meja: Meja Saya butuh salah satu dari lima kategori, tanpa "kasir" (D1); Meja Keuangan butuh
  `payment_variance.decide` (IZ-01).
- Opname kas dihitung per PT (`work_desk_service.py:844-866`, `cash_count_service.jatuh_tempo(entity_ids)`), padahal C8
  meminta kasir hanya melihat lokasinya. Pagar lokasi hanya ada untuk kategori gudang (W1).
- Antrean yang dibutuhkan jawaban C3/C5/C6 belum ada: setor harian, saldo melewati batas, modal kembalian, kwitansi tunai
  showroom, kas kecil dan LPJ showroom, belanja kecil.
- Rekomendasi: satu registri antrean berizin yang bisa dirakit untuk peran apa pun (D1 Fase 2); sifat "lokasi kerja"
  berlaku untuk semua peran (tidak terkunci di kategori gudang) dan dipakai `_queue`; batas diambil dari pengaturan.

**DP-03 (S) — "Buka layar penuh" tidak memeriksa apakah layar tujuan boleh dibuka.**
- Tidak ada `canOpen` di `DocPreviewModal.jsx:24,43-48`, `frontend/src/features/desks/RoleDesk.jsx:296,340`, dan
  `SalesAdminDesk.jsx:108-111`.
- `openDocument` sendiri tidak memeriksa akses (`frontend/src/hooks/useAppNavigation.js:95-113`). Hanya Meja Keuangan yang
  memakai `canOpen` (`FinanceDesk.jsx:152,200`).
- Penjaga `scripts/guardrails/verify_desk_targets.py:18-31` hanya membaca `workDeskApi.js`, sehingga target `full` di
  registri (`docPreviewRegistry.js:117,126,137-158`) tidak diperiksa.
- Rekomendasi: saring `full(doc)` dan `rowLink` dengan `canOpen(view)`, dan perluas penjaganya ke registri.

**DP-04 (S) — Bagian kartu baru tidak akan terlihat oleh sapuan.**
- Step 4 Tugas 7 (`kartu-pihak-bagian-1.md:333-336`) berharap sapuan melaporkan `/customers/*/card/*`. Itu tidak terjadi,
  karena:
  - path berparameter dilewati dan kartu dipasang global (SW-04);
  - contoh kunci `("crm", …)` bukan id layar (router: `customers-crm`).
- Hasilnya nol laporan, yang terbaca sebagai hijau palsu.
- Rekomendasi: bukti izin kartu = pytest U7 ditambah cermin jest U15; Step 4 dinyatakan tidak berlaku untuk path
  berparameter sampai SW-08 ada; perbaiki kunci contoh.

**DP-05 (S) — Jenis dokumen baru belum ada di registri pratinjau.**
- Belum punya pratinjau maupun baris `DESK_DOC_OF` (`deskPanels.js:18-52`): tagihan biaya, UMP uang muka pemasok
  (`docs/superpowers/specs/2026-11-29-kartu-pihak-design.md:169-173`), templat berulang, GRN di kartu pemasok, dan baris
  LPJ `ref_type: cash_advance` (`work_desk_service.py:877`).
- Rekomendasi: penjaga "setiap `ref_type` dari `_row` punya entri pratinjau, atau dikecualikan dengan alasan".

**DP-06 (S) — Fase 3 menu audit 06 (D2/D3) akan mematahkan sapuan dan pratinjau menu.**
- Sapuan mem-parse `roles:` (`audit_sales_roles_ux.py:326-336`). Pratinjau menu editor mencerminkan `nav_for_levels` di
  layar (`frontend/src/features/settings/entities/RoleMenuPreview.jsx:17-28`).
- Rekomendasi: alihkan keduanya ke `screens` server (SW-02) **sebelum** Fase 3.

**DP-07 (S) — Nominal belum tersambung ke editor peran dan migrasi.**
- Pratinjau dan Ringkasan peran perlu menyebut kelompok yang tersamar (SW-07).
- Admin: `can()` di layar selalu benar (X3, `frontend/src/config/roles.js:394,400`), tetapi redaktor server membaca matriks
  (`backend/services/field_visibility.py:64-71`). Matriks Admin wajib memegang semua `nominal.*` secara eksplisit, seperti
  `field_visibility` (`backend/permissions_config.py:3`); kalau tidak, Admin melihat "••••".

**DP-08 (R) — Pelacak SO menghitung sisa sendiri.**
- Sisa dihitung dari `grand_total − paid_total` (`backend/services/so_tracker_service.py:36-38,139`). Bila `piutang` nyala
  dan `harga_jual` mati, sisa membuka total (audit 07 P4).
- Rekomendasi: ikut aturan rantai yang sama.

---

## 5. G-BARU — kebutuhan 29 Nov yang belum punya rancangan

- **BR-01 (T) — Visibilitas nominal.** Riset sudah ada (audit 07); rancangannya belum. Yang wajib masuk dari domain ini:
  - NM-01 sampai NM-04 (kelompok baris, kas & bank, antrean jumlah, subjudul berpotongan);
  - NM-05/06 (komponen bersama meja, HP, pratinjau);
  - IZ-02 (saring antrean di server);
  - DP-07 (editor peran dan Admin);
  - SW-08 (uji peran tersamar).
- **BR-02 (T) — Menu penuh berbasis izin (audit 06 §6 Fase 3).** Belum ada rancangan. Peta dampaknya harus memuat:
  - sapuan (DP-06) dan pratinjau menu;
  - `hidden_views`;
  - halaman awal (D4) dan Meja Saya tanpa kategori (D1);
  - "Buka layar penuh" (DP-03);
  - `verify_access_catalog_nav.py`.
- **BR-03 (T) — Uji peran kustom sintetis.** Belum ada; ringkasnya di SW-08. Perlu kontrak bersama: peta endpoint → izin
  diekspor sekali, lalu dipakai sapuan, jest, dan pratinjau peran.
- **BR-04 (S) — "Peta dampak" belum ada di dua rencana berjalan.** Grep "Peta dampak" nol hasil di rencana kartu-pihak,
  spek kartu-pihak, dan spek vendor biaya. Spek vendor biaya punya §10 Risiko, bukan peta per fitur.

---

## 6. G-CACAT — cacat di kode meja/pratinjau yang sudah terpasang

**CC-01 (T) — Harga kontrak (HPP) pesanan khusus bocor lewat Meja Admin Sales.**
- Subjudul `od_kunci_harga` menulis `cost_price` sebagai teks (`backend/services/work_desk_service.py:425`).
- Tiga lapis pengaman tidak menangkapnya:
  - pemfilter biaya OD hanya untuk awalan `/api/special-orders` dan `/api/sales-orders`
    (`backend/services/od_pricing_service.py:292-294,343-347`);
  - `cost_price` tidak ada di `COST_FIELDS` (`backend/core_utils.py:411-416`);
  - pintu meja hanya `order.confirm` (`work_desks.py:100`).
- Pemegang `order.confirm` tanpa `od_pricing.view_cost` ikut melihat: preset `sample_admin` (dicek di
  `DEFAULT_PERMISSIONS`) dan peran kustom mana pun.
- Rekomendasi: biaya hanya disebut bila `od_pricing.view_cost` dipegang, atau lewat potongan berkelompok `harga_pokok`
  (NM-04); tambah uji regresi.

**CC-02 (S) — Total antrean menjumlah besaran yang tidak sebanding.**
- `harga_khusus` menjumlah harga satuan lintas produk (`role_desk_service.py:174`, lalu `_queue` :136).
- `retur_acc` menjumlah retur jual dan retur beli (`role_desk_service.py:160-165`).
- Ubin HP "Nilai antrean" (`MobileSalesAdminDesk.jsx:189,208`) menjumlah total SO, piutang SO yang sama (dobel), retur,
  perkiraan permintaan internal, dan lintas PT. Desktop sudah membuang kartu angka (`RoleDesk.jsx:6-10`).
- Rekomendasi: jenis "harga satuan" tanpa total; ubin HP dibuang.

**CC-03 (S) — `null` tampil "Rp 0" di kartu meja, tetapi disembunyikan di pop-up.**
- Kartu memakai `Number(row.value)||0` (`DeskQueueCard.jsx:71`); pop-up melewati nilai kosong (`GenericDeskPanel.jsx:13`).
- Ini menghalangi penyamaran dengan `null` (kasus khusus audit 07 §5.4).

**CC-04 (S) — Aksi tanpa pagar di Meja Admin Sales berujung 403.** Lihat IZ-03.

**CC-05 (R) — Nilai tertanam di domain meja yang belum ada di audit 05.**
- Jendela "Ditolak/dibatalkan (7 hari)" (`role_desk_service.py:185`).
- Warna umur ≥7 hari merah dan ≥3 hari jingga (`DeskQueueCard.jsx:74-79`).
- "Jatuh tempo 7 hari" kartu pemasok (`backend/services/party_card.py:51`, ditandai "bukan aturan" padahal menentukan angka).
- Melengkapi A2-9/A2-10. Rekomendasi: kunci `desk.*` per PT.

**CC-06 (R) — Kepemilikan lewat nama tampilan.** Lihat IZ-08.

---

## (a) Tabel prioritas

| # | ID | Jenis | Kep. | Ringkas | Ukuran |
|---|---|---|---|---|---|
| 1 | CC-01 | CACAT | T | HPP pesanan khusus bocor di subjudul Meja Admin Sales | S |
| 2 | IZ-02 | IZIN | T | Meja Admin Sales/Keuangan mengirim antrean tak berizin | M |
| 3 | IZ-01 | IZIN | T | Meja Keuangan berpintu `payment_variance.decide` untuk semua antrean | M |
| 4 | SW-03 | SWEEP | T | Daftar maaf berlaku untuk semua peran; ≥13 baris beralasan usang | M |
| 5 | SW-01/02 | SWEEP | T | Sapuan 7/13 peran bawaan, nol peran kustom, menu statis | M |
| 6 | DP-01 | DAMPAK | T | Tagihan biaya masuk antrean `vendor_bill` berizin salah | M |
| 7 | DP-02 | DAMPAK | T | Kasir showroom tanpa meja; antrean kas tanpa lokasi | L |
| 8 | NM-01/02 | NOMINAL | T | Baris meja tanpa kelompok nominal; kelompok kas & bank tidak ada | M |
| 9 | BR-03/SW-08 | BARU | T | Uji peran kustom sintetis | L |
| 10 | NM-03/04 | NOMINAL | T/S | Antrean jumlah membawa uang; nominal di subjudul dan pencarian | S |
| 11 | IZ-06/SW-04 | IZIN/SWEEP | S | Pratinjau 403 cakupan; path berparameter tidak disapu | M |
| 12 | IZ-03 | IZIN | S | verify/fulfill tanpa pagar izin | S |
| 13 | IZ-04 | IZIN | S | Putus PO/retur/harga tanpa `can_decide` server | M |
| 14 | DP-03 | DAMPAK | S | "Buka layar penuh" tanpa `canOpen` | S |
| 15 | IZ-05 | IZIN | S | Giliran membuang kategori pengawas | S |
| 16 | NM-05/06/07 | NOMINAL | S | Rendering uang berulang; K-18 dan `*_visible` menyembunyikan kolom | M |
| 17 | DP-04/05/06 | DAMPAK | S | Kartu vs sapuan; registri pratinjau; Fase menu vs sapuan | S–M |
| 18 | DP-07/NM-08 | DAMPAK | S | Editor peran, Admin eksplisit, persetujuan tanpa nominal | M |
| 19 | BR-01/02/04 | BARU | T/S | Rancangan nominal dan menu penuh belum ada; peta dampak absen | M |
| 20 | CC-02/03/05, IZ-07/08 | CACAT/IZIN | R–S | Total tak sebanding, Rp 0 vs kosong, nilai tertanam, teks peran, milik-nama | S |

## (b) Perubahan wajib pada pekerjaan yang DIRENCANAKAN

**Kartu-pihak Bagian 1** (`docs/superpowers/plans/2026-11-29-kartu-pihak-bagian-1.md`; berkas belum di-commit dan sedang
disunting, nomor baris per 29 Nov sore):
1. Tambah **Peta dampak**, minimal memuat nominal (NM-07), sapuan (DP-04), pratinjau "+n barang", HP 390 px, peran tanpa
   acuan, dan kartu yang dibuka dari baris meja (`CustomerCardLink`).
2. Ganti `amount_visible`/`price_visible` (:107-120) dan kolom "hanya bila" (:228-235) dengan redaktor nominal. Kolom Harga,
   Subtotal, Sisa, Nilai tagihan, `grand_total`, dan `paid` tetap tampil, berisi "Rp ••••" bila kelompoknya
   (`harga_jual`/`piutang`) tidak dipegang. U7 ditambah kasus "`order.view` tanpa `nominal.harga_jual` → penanda"; `q` tidak
   boleh mencari kolom harga.
3. Rantai nominal (audit 07 §3.2 butir 2): `paid`/`outstanding` ikut tersamar bila `harga_jual` mati, kecuali diputus lain.
4. Step 4 (:333-336): ganti harapan sapuan dengan cermin U15 ditambah putaran berparameter SW-08. Perbaiki kunci `("crm", …)`
   menjadi `customers-crm`. Jangan menambah baris berkunci layar untuk kartu yang dipasang global.
5. Fixture `peran_tanpa_acuan`/`peran_manajer_kosong` (:124) ditambah varian `data_scope=sendiri` (bukti IZ-06).

**Vendor biaya** (`docs/superpowers/specs/2026-11-29-vendor-biaya-design.md` §5.4, §5.9, §5.11):
1. Ganti "tidak ada antrean baru" (:343) dengan antrean `expense_bill`: masuk `QUEUES` dan `ACTION_META`
   (`expense_bill.approve`), `vendor_bill` disaring `bill_type ≠ expense`, `DOOR_QUEUE` diperbarui (DP-01).
2. Meja Keuangan: kelompok "Tagihan biaya menunggu" (`expense_bill.view|approve`). Pintu meja tidak boleh tetap
   `payment_variance.decide` saja, karena "Staf Biaya" kustom tidak akan punya meja (IZ-01).
3. Pratinjau: `vendor_bill.perm` berbentuk larik `[["vendor_bill","view"],["expense_bill","view"]]`; `VendorBillPreview`
   bercabang untuk `bill_type="expense"` (uraian dan akun, tanpa PO/GRN); `full` ke tab Vendor Non-produk, disaring
   `canOpen` (DP-03).
4. Saringan "MD tidak melihat vendor biaya" (§5.13) diperluas ke semua pembaca `vendor_bills` tanpa `jenis`: papan
   `/home/finance` (`home_service.py:280`), antrean persetujuan, Meja Keuangan, dan bagian `tagihan` kartu pemasok
   (`party_card.py`).
5. Uji §5.9 butir 4 ("MD → 403") dibaca sebagai "peran tanpa `expense_bill.*` → 403/tidak terlihat", ditambah peran
   sintetis (SW-08).
6. Nominal tagihan biaya masuk kelompok `hutang`. Kartu vendor non-produk dan templat berulang memakai redaktor yang sama.
7. Tambah Peta dampak (BR-04).

**Fase audit 06 dan paket showroom:** sapuan beralih ke menu server sebelum Fase 3 (DP-06). Showroom memakai registri
antrean berizin dan sifat lokasi kerja, bukan kategori baru (DP-02).

## (c) Pertanyaan pemilik — hanya yang baru (tidak ada di audit 07 P1–P16 atau daftar 29 Nov)

- **Q1.** Kasir showroom: perlu **meja sendiri per lokasi** ("Meja Kasir": setor harian, opname, saldo lewat batas, belanja
  kecil), atau antrean itu cukup muncul di Meja Saya siapa pun yang memegang izin kasnya?
  - Usul: antrean berizin di Meja Saya.
  - Jawaban ini menentukan apakah DP-02 menambah satu meja atau mengubah cara meja dirakit.
- **Q2.** Angka **kas & bank** (saldo kasir/kas kecil, opname, pindah dana, PD) jadi kelompok nominal sendiri, atau ikut
  "laporan keuangan"?
  - Contoh kebutuhannya: kasir melihat saldo kas tetapi tidak melihat harga SO.
  - Usul: kelompok sendiri.
- **Q3.** Peran tanpa izin memutus selisih bayar, tetapi berizin kwitansi, pajak, atau denda: boleh membuka **Meja
  Keuangan** dengan antreannya sendiri saja?
  - Usul: ya.
  - Ini mengubah pintu meja yang berlaku sejak Sesi 16.
- **Q4.** Bila layar tujuan tidak boleh dibuka: tombol "Buka layar penuh" **disembunyikan**, atau tampil mati dengan
  keterangan "tidak ada akses"?
  - Usul: disembunyikan.
- **Q5.** Pemeriksaan peran kustom otomatis (SW-08) dijalankan **hanya di data acuan dev**, dengan peran/akun sementara yang
  dihapus sesudahnya, dan **tidak pernah di VPS**?
  - Usul: ya.
  - Pemeriksaan baca-saja atas peran nyata di VPS adalah skrip lain, bila diinginkan.
