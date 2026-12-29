DEFAULT_PERMISSIONS = {
    "admin": {
        "field_visibility": ["grade", "lot", "origin"],   # L01 LN-012 — lihat atribut stok
        "goods_receipt": ["view", "create", "count", "review", "close", "approve", "configure"],   # GRN Fase 2 — Kedatangan Barang (§4.7)
        "marketing": ["view", "create", "update", "approve", "delete"],
        "product": ["view", "create", "update", "delete", "import", "export"],
        "product_route": ["update"],   # MP-T1 (K-73) — Kelola Rute Produk
        "color": ["view", "create", "update", "delete", "approve"],
        "makloon": ["view", "create", "update", "delete", "configure"],   # KF-T1 — "configure" = ubah pengaturan modul ini di Pusat Pengaturan
        "makloon_order": ["view", "create", "issue", "receive", "cancel", "claim", "claim_approve", "forward"],
        "supplier_contract": ["view", "create", "update", "delete"],
        "supplier_item": ["view", "create", "update", "delete", "import"],
        "process_recipe": ["view", "create", "update", "delete"],
        "production": ["view", "manage_bom", "create", "release", "complete", "cancel"],
        "scheduler": ["view", "run", "configure"],
        "customer": ["view", "create", "update", "delete", "import", "export"],
        "warehouse": ["view", "create", "update", "delete", "import", "export"],
        "uom": ["view", "create", "update", "delete", "import", "export"],
        "template": ["view", "create", "update", "delete", "print", "import", "export"],
        "order": ["view", "create", "update", "delete", "approve", "confirm", "print",
                  "deliver", "verify", "exact_cut", "override", "cancel", "approve_price_edit", "approve_cancel"],
        "sample_order": ["view", "create", "approve_payment", "confirm", "cancel", "cutting_config", "cutting_receive"],
        "wms": ["view", "create", "update", "scan", "dispatch", "print", "approve", "untagged_override"],
        "document": ["view", "create", "print"],
        "user": ["view", "create", "update", "delete"],
        "permission": ["view", "update"],
        # FASE E-0 (E0.3) — jejak audit punya resource izin SENDIRI. Sebelumnya
        # digerbang `product.view` sehingga sales & gudang membaca jejak SELURUH grup (L7).
        "audit": ["view"],
        # FASE E-0 (E0.8f) — sisi UANG antar-PT dipisah dari sisi BARANG.
        # `interco` (view/ship/receive) = aliran barang → boleh gudang.
        # `interco_finance` = saldo pasangan PT, pelunasan, laporan margin, penagihan
        #   → HANYA admin/manager (L20: gudang sebelumnya bisa membacanya).
        "interco_finance": ["view"],
        # FIX-3a — `approve_value`: langkah 2 pendaftaran awal (nilai & jurnal, sesudah hitungan disetujui gudang).
        "inventory": ["view", "create", "update", "cycle_count", "approve_count", "approve_value", "pegging", "configure"],   # KF-T1 — "configure" = ubah pengaturan modul ini di Pusat Pengaturan
        "reports": ["view", "export"],
        "label": ["view", "generate"],
        "transfer": ["view", "create", "update", "approve", "reject", "complete", "cancel"],
        "entity": ["view", "create", "update", "delete"],
        "price_approval": ["view", "create", "update", "delete", "approve", "reject"],
        "tax_invoice": ["view", "create", "update", "replace", "cancel", "print"],
        "sales_return": ["view", "create", "update", "approve", "reject", "policy"],
        # FASE F-6 — `approval.approve` DICABUT: satu-satunya endpoint yang memeriksanya
        # (`POST /approval-requests/{id}/approve|reject`) dipensiunkan karena mesin
        # persetujuan generiknya tak pernah punya produsen. Keputusan nyata dijaga izin
        # dokumennya masing-masing (`order.approve`, `transfer.approve`, dst).
        "approval": ["view"],
        "settings": ["view", "manage"],
        # FASE G-1 — amandemen dokumen finansial (koreksi ber-alasan & ber-persetujuan)
        "finance_amendment": ["propose", "approve", "admin"],
        # FASE G-2 — rencana pembayaran fleksibel + denda sebagai dokumen
        "payment_plan": ["view", "create", "update", "void"],
        "penalty": ["view", "issue", "waive", "adjust", "pay"],
        # FASE G-3 — keputusan selisih pembayaran (lebih/kurang bayar)
        "payment_variance": ["view", "decide"],
        # FASE G-9 — pusat kasus keuangan (uang nyangkut: salah transfer, dobel, giro ditolak)
        "finance_case": ["view", "create", "resolve", "admin"],
        # FASE G-7 — kontrabon: siklus tukar faktur supplier (gabung faktur, potongan, bayar)
        "contra_bon": ["view", "create", "update", "verify", "approve", "pay"],
        # FASE G-6 — transaksi antar-PT (jual-beli) + settlement/netting (admin: semua aksi)
        # FASE G-6b — `return` (retur antar-PT) & `tax` (faktur pajak internal).
        "interco": ["view", "create", "update", "approve", "ship", "receive", "invoice",
                    "cancel", "settle", "return", "tax"],
        # 2026-10 — penetap HARGA INTERNAL antar-PT (keputusan pemilik: MD, Finance, Admin).
        "interco_price": ["view", "set"],
        # FASE E-7 (E7d) — Permintaan Internal: admin menindak antrean (jadikan
        # transaksi antar-PT / tolak dengan alasan).
        "internal_request": ["view", "create", "cancel", "reject", "convert"],
        # FASE D — PERMINTAAN DESAIN (`<ENT>/DSR-#####`): penugasan desain,
        # serah artwork, dan keputusan ACC/revisi ber-alasan.
        "design_request": ["view", "create", "update", "assign", "deliver",
                           "decide", "cancel", "report"],
        # FASE I — INSPEKSI & QC SEBAGAI DOKUMEN (`<ENT>/INS-#####`): SPK petugas,
        # hasil warna & handfeel dibanding sample yang di-ACC, lalu keputusan.
        "inspection": ["view", "create", "assign", "inspect", "decide", "reopen"],
        # FASE F — R&D & Desain (spesifikasi · labdip/proofing · pattern · rilis produk)
        # `hold` (2026-09) — menahan desain yang sudah ACC agar tidak masuk proofing R&D.
        "rnd": ["view", "create", "submit", "assess", "decide", "manage", "hold"],
        "supplier": ["view", "create", "update", "delete"],
        # PK-17 — `configure` = membuat/mengubah rekening kas & bank (dulu ikut `create` pencatat transaksi).
        "cash": ["view", "create", "delete", "configure"],
        "fixed_asset": ["view", "create", "update", "run", "dispose"],
        "budget": ["view", "create", "update", "delete", "configure"],
        "purchase_order": ["view", "create", "update", "approve", "reject", "create_bahan"],   # MP-T5c (K-77)
        "purchase_return": ["view", "create", "update", "approve", "reject"],
        "purchase_requisition": ["view", "create", "update", "approve", "reject"],
        "vendor_bill": ["view", "create", "update", "approve", "reject", "pay"],
        "landed_cost": ["view", "create", "update", "approve", "reject", "pay"],
        "input_tax": ["view", "create", "cancel"],
        "rfq": ["view", "create", "update", "award"],
        "ar_receipt": ["view", "create", "void"],
        "accounting": ["view", "create", "void", "manage"],
        # FASE G-5 — buka periode tertutup: usul/setujui (unlock) + posting mundur (backdate).
        "period": ["unlock", "backdate"],
        "pricelist": ["view", "manage"],
        "hr": ["view", "create", "update", "delete", "view_pii", "manage_org", "manage_settings", "manage_attendance", "manage_payroll"],
        "cash_advance": ["view", "create", "update", "submit", "approve", "reject", "disburse"],
        "cash_settlement": ["view", "create", "update", "submit", "approve", "reject", "manage"],
        "vehicle_log": ["view", "create", "update", "delete"],
        "pdf_template": ["view", "manage"],
        "esign": ["view", "sign", "manage"],
        "document_delivery": ["view", "send", "manage"],
        "logistics": ["view", "manage", "update"],   # FB-02
    },
    "sales": {
        "sales_pov": ["commercial"],   # L01 LN-012 — POV komersial: grade selalu tersembunyi
        "marketing": ["view", "create", "update"],
        "product": ["view"],
        # FASE F — sales boleh MENGAJUKAN permintaan sample untuk pelanggan
        # (mis. minta labdip warna khusus), tetapi tidak menilai/memutus.
        "rnd": ["view", "create"],
        "color": ["view", "create"],
        # Fase D — sales HANYA view (traceability & recall output makloon).
        # Tarif/kontrak mitra (supplier_contract) TETAP tertutup: data komersial.
        "makloon": ["view"],
        "makloon_order": ["view"],
        "customer": ["view", "create", "update"],
        "warehouse": ["view"],
        "uom": ["view"],
        "template": ["view"],
        "order": ["view", "create", "update", "print", "cancel"],
        "sample_order": ["view", "create", "cancel"],
        # FASE G-1 — sales boleh MENGAJUKAN koreksi (bukan menyetujui).
        "finance_amendment": ["propose"],
        "payment_plan": ["view"],
        "penalty": ["view"],
        # FASE E-8 (E8.2) — keputusan SELISIH BAYAR (lebih/kurang bayar) pindah ke
        # peran `finance`. Sales yang menagih tidak boleh sekaligus memutus selisihnya.
        "payment_variance": ["view"],
        # FASE G-9 — sales boleh MELAPORKAN kasus (mis. pelanggan bilang sudah transfer) &
        # melihat perkembangannya, tetapi TIDAK boleh menutup kasus uang.
        "finance_case": ["view", "create"],
        "document": ["view", "create", "print"],
        "inventory": ["view"],
        "price_approval": ["view", "create", "update"],
        # FASE E-8 (E8.2) — PEMISAHAN TUGAS (keputusan pemilik E8.10b#2). Yang mencatat
        # UANG MASUK (kwitansi AR) dan menerbitkan FAKTUR PAJAK adalah peran `finance`,
        # bukan orang yang juga membuat pesanan & menyepakati harga. Sales tetap boleh
        # MELIHAT (dia yang ditanya pelanggan "faktur saya sudah keluar belum?"),
        # tetapi tidak lagi menerbitkan faktur pajak.
        "tax_invoice": ["view"],
        "sales_return": ["view", "create", "update"],
        # Sales mencatat kwitansi dari HP (keputusan Sesi 16, K-36); `void` dan keputusan selisih tetap Finance.
        "ar_receipt": ["view", "create"],
        "pricelist": ["view"],
        "cash_advance": ["view", "create", "update", "submit"],
        "cash_settlement": ["view", "create", "update", "submit"],
        "vehicle_log": ["view", "create"],
        "esign": ["view", "sign"],
        "document_delivery": ["view", "send"],
        "logistics": ["view"],   # FB-02 — sales membaca pelacakan, tidak mengubah
        # FASE E-7 (E7d) — jalur yang hilang untuk sales: papan stok memberi isyarat
        # "tersedia di badan usaha lain", tetapi seluruh menu Antar Entitas 403 untuk
        # sales. Sales boleh MENGAJUKAN permintaan & membatalkan miliknya; yang
        # menjadikannya transaksi antar-PT tetap admin/manajer (E-8: `sales_admin`).
        "internal_request": ["view", "create", "cancel"],
    },
    "manager": {
        "field_visibility": ["grade", "lot", "origin"],   # L01 LN-012 — lihat atribut stok
        "goods_receipt": ["view", "review", "close", "approve", "configure"],   # GRN Fase 2 — Kedatangan Barang (§4.7)
        "logistics": ["view"],   # Integrasi FIX-1 (B1b UI-47) — manajer memantau pengiriman (baca saja), menu Pengiriman berfungsi
        "marketing": ["view", "create", "update", "approve", "delete"],
        "product": ["view", "export"],
        "product_route": ["update"],   # MP-T1 (K-73) — Kelola Rute Produk
        # FASE F — manager: menilai spesifikasi, memutus pemenang sample, mengubah kebijakan R&D, hold desain ACC
        "rnd": ["view", "create", "submit", "assess", "decide", "manage", "hold"],
        "color": ["view", "create", "update", "delete", "approve"],
        "makloon": ["view", "create", "update", "delete", "configure"],   # KF-T1 — "configure" = ubah pengaturan modul ini di Pusat Pengaturan
        "makloon_order": ["view", "create", "issue", "receive", "cancel", "claim", "claim_approve", "forward"],
        "supplier_contract": ["view", "create", "update", "delete"],
        "supplier_item": ["view", "create", "update", "delete", "import"],
        "process_recipe": ["view", "create", "update", "delete"],
        "production": ["view", "manage_bom", "create", "release", "complete", "cancel"],
        "scheduler": ["view", "run"],
        "customer": ["view", "create", "update", "export"],
        "warehouse": ["view", "create", "update", "export"],
        "uom": ["view"],
        "template": ["view"],
        "order": ["view", "create", "update", "approve", "confirm", "print", "deliver", "verify", "exact_cut",
                  "override", "cancel", "approve_price_edit", "approve_cancel"],
        "sample_order": ["view", "create", "approve_payment", "confirm", "cancel", "cutting_config", "cutting_receive"],
        "wms": ["view", "create", "update", "scan", "dispatch", "print", "approve", "untagged_override"],
        "document": ["view", "create", "print"],
        "inventory": ["view", "cycle_count", "approve_count", "approve_value", "update", "pegging", "configure"],   # KF-T1 — "configure" = ubah pengaturan modul ini di Pusat Pengaturan
        "reports": ["view", "export"],
        "label": ["view", "generate"],
        "transfer": ["view", "create", "approve", "reject", "complete"],
        "entity": ["view"],
        "price_approval": ["view", "create", "update", "approve", "reject"],
        "tax_invoice": ["view", "create", "update", "replace", "cancel", "print"],
        "sales_return": ["view", "create", "update", "approve", "reject", "policy"],
        # FASE F-6 — `approval.approve` DICABUT: satu-satunya endpoint yang memeriksanya
        # (`POST /approval-requests/{id}/approve|reject`) dipensiunkan karena mesin
        # persetujuan generiknya tak pernah punya produsen. Keputusan nyata dijaga izin
        # dokumennya masing-masing (`order.approve`, `transfer.approve`, dst).
        "approval": ["view"],
        "settings": ["view"],
        # FASE E-0 (E0.8f) — manajer ikut memegang sisi UANG antar-PT.
        "interco_finance": ["view"],
        "finance_amendment": ["propose", "approve"],
        "payment_plan": ["view", "create", "update", "void"],
        "penalty": ["view", "issue", "waive", "adjust", "pay"],
        # FASE G-3 — keputusan selisih pembayaran (lebih/kurang bayar)
        "payment_variance": ["view", "decide"],
        # FASE G-9 — manager adalah penyetuju bawaan penyelesaian kasus keuangan
        # (ambang & batas nominalnya diatur `case.require_approval_above` / `case.refund_max_amount`).
        "finance_case": ["view", "create", "resolve"],
        # FASE G-7 — manager membuat, memverifikasi & menyetujui kontrabon. Kontrabon di atas
        # `contra_bon.approval_threshold_rupiah` tetap butuh admin (dijaga service, bukan matrix).
        "contra_bon": ["view", "create", "update", "verify", "approve", "pay"],
        # FASE G-6 — manager: buat/kirim/terima/faktur transaksi antar-PT + settlement
        # (ambang bernilai besar tetap butuh admin, dijaga service).
        # FASE G-6b — manager boleh mengajukan retur & menerbitkan faktur pajak internal.
        "interco": ["view", "create", "update", "approve", "ship", "receive", "invoice",
                    "cancel", "settle", "return", "tax"],
        # FASE E-7 (E7d) — manajer menindak antrean permintaan internal.
        "internal_request": ["view", "create", "cancel", "reject", "convert"],
        # FASE D — PERMINTAAN DESAIN (`<ENT>/DSR-#####`): penugasan desain,
        # serah artwork, dan keputusan ACC/revisi ber-alasan.
        "design_request": ["view", "create", "update", "assign", "deliver",
                           "decide", "cancel", "report"],
        # FASE I — INSPEKSI & QC SEBAGAI DOKUMEN: manajer menugaskan, memutuskan, dan
        # **satu-satunya** yang boleh melepas tahanan barang (keputusan pemilik #5).
        "inspection": ["view", "create", "assign", "inspect", "decide", "reopen"],
        "supplier": ["view", "create", "update", "delete"],
        # PK-17 — `configure` = membuat/mengubah rekening kas & bank (dulu ikut `create` pencatat transaksi).
        "cash": ["view", "create", "delete", "configure"],
        "fixed_asset": ["view", "create", "update", "run", "dispose"],
        "budget": ["view", "create", "update", "delete"],
        "purchase_order": ["view", "create", "update", "approve", "reject"],
        "purchase_return": ["view", "create", "update", "approve", "reject"],
        "purchase_requisition": ["view", "create", "update", "approve", "reject"],
        "vendor_bill": ["view", "create", "update", "approve", "reject", "pay"],
        "landed_cost": ["view", "create", "update", "approve", "reject", "pay"],
        "input_tax": ["view", "create", "cancel"],
        "rfq": ["view", "create", "update", "award"],
        "ar_receipt": ["view", "create", "void"],
        "accounting": ["view", "create", "void", "manage"],
        # FASE G-5 — manager ikut boleh usul/setujui unlock & posting mundur (dual-control).
        "period": ["unlock", "backdate"],
        "pricelist": ["view", "manage"],
        "hr": ["view", "create", "update", "delete", "view_pii", "manage_org", "manage_attendance", "manage_payroll"],
        "cash_advance": ["view", "create", "update", "submit", "approve", "reject"],
        "cash_settlement": ["view", "create", "update", "submit", "approve", "reject", "manage"],
        "vehicle_log": ["view", "create", "update", "delete"],
        "pdf_template": ["view", "manage"],
        "esign": ["view", "sign", "manage"],
        "document_delivery": ["view", "send", "manage"],
        # AUDIT SALES vs ADMIN SALES / PERAN (2026-08-15) — manajer HANYA-BACA daftar akun.
        # Bukti: layar "Karyawan" (`hr-employees`, menu resmi manajer) mengambil
        # `GET /users` untuk kolom **akun tertaut** (FASE E-2: akun ditaut ke karyawan).
        # Manajer tidak punya `user.view` sehingga panggilan itu 403 lalu ditelan
        # `.catch(() => ({data: []}))` → kolomnya kosong TANPA satu pun pesan: manajer
        # menyimpulkan "karyawan ini belum punya akun" padahal punya.
        # MEMBUAT/mengubah/menghapus akun tetap milik admin (create/update/delete TIDAK diberi).
        "user": ["view"],
    },
    # ═══════════════════════════════════════════════════════════════════════════
    # FASE E-8 (E8.1b) — DUA PERAN BARU. Sampai E-7 orang yang mengurus keseluruhan
    # pesanan harus dijadikan `sales` (tak bisa Konfirmasi SO) atau `manager` (ikut
    # dapat kuasa tutup buku, payroll, bayar tagihan supplier, hapus master).
    # Registry peran: `backend/role_registry.py`.
    # ═══════════════════════════════════════════════════════════════════════════
    "sales_admin": {
        "field_visibility": ["grade", "lot", "origin"],   # L01 LN-012 — lihat atribut stok
        "marketing": ["view", "create", "update"],
        # ADMIN SALES — pemilik alur pesanan end-to-end: validasi → keputusan
        # pemenuhan (stok sendiri · ambil dari PT lain · reorder supplier) →
        # konfirmasi → dokumen → memproses retur.
        # TIDAK punya: tax_invoice · ar_receipt · payment_variance.decide · cash ·
        # accounting · vendor_bill (sisi uang & pajak tetap `finance`/manager/admin).
        # REVISI SAMPEL — pesanan sample BUKAN meja ini (hanya lihat).
        "sample_order": ["view"],
        "product": ["view"],
        "color": ["view"],
        "customer": ["view", "create", "update"],
        "warehouse": ["view"],
        "uom": ["view"],
        "template": ["view"],
        "pricelist": ["view"],
        "reports": ["view"],
        # `confirm` = wewenang yang dulu memaksa orang ini dijadikan manajer.
        # `deliver` = menandai pesanan terkirim (keputusan pemilik E8.10b#3:
        # boleh gudang MAUPUN Admin Sales; dicabut dari sales).
        # `verify` (E8.13) = VERIFIKASI ADMINISTRATIF — kelengkapan alamat/syarat bayar/
        # PPN/NPWP. SENGAJA dipisah dari `approve` (nilai · kredit · harga khusus) yang
        # tetap milik manajer: dulu satu-satunya gerbang adalah persetujuan nilai,
        # sehingga pemeriksaan rutin ikut menumpuk di meja manajer dan tidak ada catatan
        # siapa yang sudah memeriksa kelengkapannya.
        "order": ["view", "create", "update", "confirm", "print", "deliver", "verify", "exact_cut",
                  "override", "cancel"],
        "document": ["view", "create", "print"],
        # `pegging` (menahan roll untuk pelanggan/pesanan tertentu) = KEPUTUSAN
        # PEMENUHAN, dicabut dari `sales` di E8.2 dan diberikan ke peran ini.
        "inventory": ["view", "pegging"],
        "wms": ["view"],                       # memantau progres gudang, tanpa aksi
        "price_approval": ["view", "create", "update"],   # approve → manajer
        "sales_return": ["view", "create", "update"],     # approve → manajer
        "purchase_requisition": ["view", "create", "update"],  # reorder ke supplier
        # Antar-PT: boleh membuat & menagihkan; `settle`/`cancel` tetap manajer.
        "interco": ["view", "create", "update", "invoice"],
        # E8.8 — antrean Permintaan Internal (PIN) memang milik Admin Sales.
        "internal_request": ["view", "create", "cancel", "reject", "convert"],
        # FASE D — Admin Sales MEMINTA desain dari pesanan pelanggannya
        # (keputusan ACC tetap manajer/admin).
        "design_request": ["view", "create"],
        # FASE I — Admin Sales MEMANTAU inspeksi retur pelanggannya (tanpa aksi):
        # pertanyaan pelanggan "barang saya sudah diperiksa belum?" dijawab di sini.
        "inspection": ["view"],
        "transfer": ["view", "create"],        # approve → manajer/gudang
        "approval": ["view"],                  # melihat antrean, tanpa menyetujui
        "finance_amendment": ["propose"],
        "payment_plan": ["view", "create", "update"],   # void/pembebasan → manajer
        "penalty": ["view"],
        "finance_case": ["view", "create"],
        "esign": ["view", "sign"],
        "document_delivery": ["view", "send"],
        "logistics": ["view", "manage", "update"],   # FB-02 — manajer
        "cash_advance": ["view", "create", "update", "submit"],
        "cash_settlement": ["view", "create", "update", "submit"],
        "vehicle_log": ["view", "create"],
        "rnd": ["view"],
        "makloon_order": ["view"],
        # ─── HANYA-LIHAT, ditambah setelah AUDIT SALES vs ADMIN SALES ──────────
        # (`scripts/audit_sales_roles_ux.py`, sesi 2026-08-15). Empat izin di bawah
        # BUKAN pelebaran wewenang: semuanya `view` saja, dan semuanya menutup
        # LAYAR MATI yang terbukti — menu/tab yang memang diberikan ke peran ini
        # tetapi datanya 403 sehingga pengguna menabrak dinding tanpa penjelasan.
        #
        # `supplier`/`supplier_item` — keputusan pemilik E8.10b#4 memberi Admin Sales
        #   kuasa penuh "reorder ke supplier" (membuat PR). Tanpa membaca daftar
        #   pemasok & item pemasok, pemilih pemasok di formulir PR kosong dan
        #   `preferred_supplier_id` tak bisa diisi — kuasa yang diberikan di atas
        #   kertas tidak bisa dipakai di layar.
        # `tax_invoice` — panel detail pesanan (layar utama peran ini) membaca
        #   `GET /tax-invoices?order_id=…` untuk menunjukkan faktur pajaknya SUDAH
        #   terbit atau belum. Peran `sales` sudah punya `view`; tanpa ini Admin
        #   Sales melihat "belum ada faktur" padahal ada — kegagalan SENYAP
        #   (kesalahan gagal ditampilkan; `.catch` mengubah 403 jadi daftar kosong).
        #   MENERBITKAN faktur tetap milik `finance` (tidak ada `create` di sini).
        # `ar_receipt` — panel riwayat uang masuk di Worklist Penagihan. `sales`
        #   pun sudah boleh MELIHAT. CATATAN: sejak Sesi 16, `bootstrap.GRANT`
        #   menambahkan `ar_receipt.create` untuk `sales` (kwitansi dari HP) di matriks
        #   DB — `void` & keputusan selisih tetap milik `finance`.
        "supplier": ["view"],
        "supplier_item": ["view"],
        "tax_invoice": ["view"],
        "ar_receipt": ["view"],
    },
    "finance": {
        "field_visibility": ["grade", "lot", "origin"],   # L01 LN-012 — lihat atribut stok
        # FIX-3a (keputusan koordinator, persetujuan dua langkah) — Finance menyetujui NILAI & JURNAL pendaftaran awal
        # gedung sesudah gudang menyetujui hitungan. Hanya aksi itu (+ membaca sesi pendaftaran); tidak ada izin stok lain.
        "inventory": ["approve_value"],
        "goods_receipt": ["view"],   # GRN Fase 2 — Kedatangan Barang (§4.7)
        # REVISI SAMPEL — Finance menyetujui PEMBAYARAN sample berbayar (bersama Admin Sample).
        "sample_order": ["view", "approve_payment"],
        # KASIR / FINANCE — sisi UANG MASUK & PAJAK KELUARAN.
        # CATATAN: sisi HUTANG (vendor_bill.pay, contra_bon, landed_cost) TETAP
        # manajer/admin sampai pemilik memutuskan sebaliknya — jangan diperluas sendiri.
        # MN-T1 — pemilik memutuskan K-17: lihat + bayar tagihan & kontrabon ditambahkan blok MN-T1 di akhir berkas
        # (landed cost tetap manajer/admin).
        # PK-38 (K-17, keputusan pemilik) — `contra_bon` view + pay ditambahkan di blok PK-38 di bawah.
        "product": ["view"],
        "customer": ["view"],
        "template": ["view"],
        "pricelist": ["view"],
        "reports": ["view"],
        # FASE U (dua satuan) — KOSAKATA SATUAN, HANYA-LIHAT. Bukan tambalan:
        # FASE U menaruh `<QtyDual/>` ("12 roll · 540 yard") di hampir SEMUA tabel,
        # termasuk yang memang wilayah finance — faktur pajak, piutang, nota kredit,
        # kwitansi. Sejak INV-UOM-02 aturan D melarang daftar satuan DIKETIK di
        # layar, kata satuan hanya boleh datang dari server
        # (`GET /api/uom-conversions/catalog`, `require_permission("uom","view")`).
        # Bukti terukur 2026-08-20 tanpa izin ini: `audit_sales_roles_ux` memerah
        # "PANEL MATI finance → /uom-conversions/catalog" karena layar
        # *Pelanggan & CRM* — menu RESMI finance untuk menagih (`roles.js`) — memuat
        # `IncentiveRatesEditor` yang memanggil katalog itu lewat `useUomConversions`.
        # HANYA `view`: menambah/mengubah baris satuan tetap milik admin.
        "uom": ["view"],
        "order": ["view", "print", "approve_price_edit", "approve_cancel"],   # 2026-10 — setujui harga/diskon override; BTP-1 — setujui batal & tutup sisa
        "document": ["view", "print"],
        "sales_return": ["view"],
        # LN-140 — finance PT pemasok wajib melihat retur antar-PT & nilainya (Meja retur internal).
        "interco": ["view"],
        "interco_finance": ["view"],
        "ar_receipt": ["view", "create"],      # void → manajer
        "tax_invoice": ["view", "create", "update", "replace", "print"],   # cancel → manajer
        "payment_variance": ["view", "decide"],  # batas nominal tetap dijaga config
        # Papan antrean persetujuan (`/approvals/backlog`) — finance memutus selisih bayar &
        # menyetujui pembayaran sample, jadi ia harus MELIHAT antreannya (tanpa menyetujui SO).
        "approval": ["view"],
        "penalty": ["view", "issue"],          # waive/adjust → manajer
        "payment_plan": ["view", "update"],
        "cash": ["view", "create", "configure"],   # PK-17 — `configure` = kelola rekening kas & bank
        "accounting": ["view"],
        "finance_case": ["view", "create"],
        "finance_amendment": ["propose"],
        # 2026-09 (sesi #075) — antrean "Hutang supplier jatuh tempo" di Meja Finance menaut ke
        # layar PO. HANYA-LIHAT: bayar/kontrabon/landed cost tetap manajer/admin (lihat catatan atas).
        "purchase_order": ["view"],
        "esign": ["view", "sign"],
        "document_delivery": ["view", "send"],
        "logistics": ["view"],   # FB-02 — admin sales memantau
        "cash_advance": ["view", "create", "update", "submit"],
        "cash_settlement": ["view", "create", "update", "submit"],
        # AUDIT SALES vs ADMIN SALES / PERAN (2026-08-15) — Finance HANYA-BACA master supplier.
        # Bukti: "Kasus Keuangan" (`finance-cases`) adalah menu RESMI peran ini, dan
        # `FinanceCasesView.loadRefs()` mengambil `/suppliers` di dalam SATU `Promise.all`
        # bersama playbook, alasan, kebijakan, pelanggan, dan rekening. Tanpa izin ini
        # panggilan itu 403 → **seluruh** `Promise.all` gagal → playbook/pelanggan/
        # rekening kosong dan layar disambut bilah merah, padahal semua data lainnya
        # boleh dibaca. Nama lawan-transaksi memang dibutuhkan: kasus uang bisa
        # menyangkut supplier ("supplier bilang sudah kami bayar").
        # SISI HUTANG TETAP TERTUTUP: `vendor_bill`, `contra_bon`, `landed_cost` TIDAK
        # diberikan (keputusan pemilik E8.1b) — ini hanya master nama, read-only.
        "supplier": ["view"],
        "interco_price": ["view", "set"],   # 2026-10 — penetap harga internal antar-PT
        # KP-T4 (K-47) — Finance SUDAH menyetujui/menolak tagihan vendor KAMPANYE lewat nama peran (pintu itu dulu
        # tanpa izin). Kini izin + Aturan Persetujuan: `vendor_bill.approve|reject` dibutuhkan pintunya, dan baris
        # Aturan Persetujuan membatasi Finance ke jenis `vendor_bill.kampanye` saja (tagihan pemasok biasa ≥ Manajer).
        # Tanpa `view` → menu hutang tetap tertutup.
        "vendor_bill": ["approve", "reject"],
    },
    "warehouse": {
        "field_visibility": ["grade", "lot", "origin"],   # L01 LN-012 — lihat atribut stok
        "goods_receipt": ["view", "create", "count"],   # GRN Fase 2 — Kedatangan Barang (§4.7)
        "product": ["view"],
        # FASE I — petugas Bagian Inspect: MENGISI hasil (cacat · warna · handfeel).
        # `decide`/`assign` TIDAK diberikan: keputusan terima/tolak dan pelepasan
        # tahanan warna adalah wewenang manajer (keputusan pemilik #5).
        "inspection": ["view", "inspect"],
        # FASE F — warehouse: melihat permintaan sample & MENGELUARKAN bahan sample
        # dari roll (mutasi stok `sample_issue`).
        "rnd": ["view", "submit"],
        "color": ["view"],
        "makloon": ["view"],
        "makloon_order": ["view", "issue", "receive", "claim"],
        "supplier_contract": ["view"],
        "supplier_item": ["view"],
        "process_recipe": ["view"],
        "production": ["view", "create", "release", "complete"],
        "warehouse": ["view", "create", "update"],
        "uom": ["view"],
        "template": ["view"],
        "order": ["view", "deliver"],
        "wms": ["view", "create", "update", "scan", "dispatch", "print"],
        "document": ["view", "create", "print"],
        "inventory": ["view", "cycle_count", "update", "pegging"],
        "label": ["view", "generate"],
        "transfer": ["view", "create", "update"],
        "purchase_order": ["view"],
        "purchase_return": ["view", "create"],
        "purchase_requisition": ["view", "create", "update"],
        # PK-17 (IA-02) — `vendor_bill`, `landed_cost`, `input_tax` (lihat) DICABUT dari bawaan: tidak ada menu gudang
        # untuknya (tab Hutang Pemasok gudang hanya Kontrabon). Matriks tersimpan: `scripts/apply_pk17_role_cleanup.py`.
        # FASE G-7 — gudang IKUT MELIHAT kontrabon: dialah yang tahu barang mana sudah
        # diterima tapi fakturnya belum datang ("GR belum ditagih"). Tidak boleh mengubah uang.
        "contra_bon": ["view"],
        # FASE G-6 — gudang ikut melihat transaksi antar-PT (barang fisik lewat mereka)
        # + boleh menandai ship/receive (aliran barang), tanpa mengubah uang.
        "interco": ["view", "ship", "receive"],
        "rfq": ["view", "create", "update"],
        "vehicle_log": ["view", "create", "update"],
        "esign": ["view", "sign"],
        "document_delivery": ["view", "send"],
        "logistics": ["view", "manage", "update"],   # FB-02 — gudang membuat & mengurus pengiriman
        # AUDIT SALES vs ADMIN SALES / PERAN (2026-08-15) — gudang HANYA-BACA master supplier.
        # Bukti: peran ini SUDAH punya `rfq.create`, `purchase_requisition.create`,
        # `purchase_return.create`, `supplier_contract.view`, `supplier_item.view` —
        # tetapi TIDAK `supplier.view`. Akibatnya di 4 layar resminya (Permintaan
        # Pembelian · RFQ · Retur Beli · Kontrabon) daftar supplier 403 lalu ditelan
        # `.catch(() => ({data: []}))`: dropdown "Supplier" KOSONG tanpa pesan, jadi
        # formulir yang boleh mereka isi tak bisa diselesaikan. Membuat/mengubah master
        # supplier tetap manajer/admin.
        "supplier": ["view"],
    },
    # ═══════════════════════════════════════════════════════════════════════════
    # FASE D (2026-08-20) — PERAN KE-7: **DESAINER**. Keputusan pemilik: desainer
    # menjadi peran ber-AKUN supaya alur "Rina mengunggah artwork-nya sendiri"
    # nyata, bukan diwakilkan admin. Wilayahnya SENGAJA sempit — hanya pekerjaan
    # desain miliknya + galeri karya. Ia tidak menyentuh pesanan, uang, stok,
    # master, maupun keputusan ACC atas karyanya sendiri (pemisahan tugas: yang
    # menilai adalah atasan, seperti aturan KPI Desainer di PS-18).
    # Registry peran: `backend/role_registry.py`; menu: `frontend/src/config/roles.js`.
    # ═══════════════════════════════════════════════════════════════════════════
    "designer": {
        "field_visibility": ["grade", "lot", "origin"],   # L01 LN-012 — lihat atribut stok
        "marketing": ["view", "create", "update"],
        # Permintaan desain: melihat TUGASNYA (pagar kepemilikan di router),
        # menandai mulai dikerjakan, dan menyerahkan artwork. TIDAK boleh
        # `assign`/`decide`/`cancel`.
        "design_request": ["view", "deliver"],
        # Galeri desain & pattern = tempat karyanya hidup. `rnd.view` membuka
        # layar Galeri/Desain; menulis entri galeri lewat pagar `design_request.deliver`
        # (lihat `routers/design_gallery._perm_manage`).
        "rnd": ["view"],
        "product": ["view"],
        # Warna target permintaan diambil dari Pustaka Warna (PantoneFinder).
        "color": ["view"],
        # Catatan sengaja: Profil Saya (ESS) TIDAK butuh izin modul — endpoint
        # "milik saya" (`/hr/employees/me`, `/hr/attendance/me`, `/rnd/reports/my-kpi`)
        # digerbang `current_user`, karena setiap orang berhak melihat datanya sendiri.
    },
    # FB-02 (2026-09-02) — PERAN KE-8: SOPIR / KURIR. Wilayah sempit: modul Logistik saja —
    # memotret muat & bukti terima, mencatat posisi, menandai tahapan. TIDAK membuat pengiriman
    # (itu gudang), tidak menyentuh pesanan/stok/uang.
    # Sesi #087 — MD / Merchandiser: pengembangan produk. TANPA uang, TANPA gudang.
    "md": {
        "field_visibility": ["grade", "lot", "origin"],   # L01 LN-012 — lihat atribut stok
        # FIX-6 (keputusan pemilik 10 Nov 2026) — MD boleh MENGUNDUH lembar perbaikan master / ekspor produk
        # (`product.export`; PREP-A K-OPN-06). `sync_permission_modules` menambahkannya ke matriks tersimpan saat start.
        "product": ["view", "create", "update", "export"],
        "product_route": ["update"],   # MP-T1 (K-73) — Kelola Rute Produk
        "pricelist": ["view", "manage"],
        "price_approval": ["view", "create", "update"],
        "uom": ["view"], "template": ["view"],
        "customer": ["view"],
        "order": ["view"],
        "design_request": ["view", "create", "update", "decide", "assign"],
        "rnd": ["view", "create", "submit", "assess", "decide", "manage"],
        "color": ["view", "create", "update"],
        "supplier": ["view"], "supplier_item": ["view"], "supplier_contract": ["view"],
        "purchase_requisition": ["view", "create", "update"],
        "purchase_order": ["view", "create_bahan"],   # MP-T5c (K-77) — MD membeli bahan greige/PFD/PFP
        "makloon_order": ["view", "forward"],   # MP-T4a (K-66) — MD mencatat kain diteruskan antar-mitra
        "rfq": ["view", "create", "update"],
        "makloon": ["view"], "process_recipe": ["view", "create", "update"],
        "inspection": ["view"],
        "inventory": ["view"],
        "document": ["view", "create", "print"],
        "interco_price": ["view", "set"],   # 2026-10 — penetap harga internal antar-PT
    },
    # Sesi #087 — Admin Gudang: semua wewenang `warehouse` + memimpin (tugaskan SPK,
    # putuskan inspeksi, setujui opname & transfer, kelola logistik). TANPA uang.
    "warehouse_admin": {
        "field_visibility": ["grade", "lot", "origin"],   # L01 LN-012 — lihat atribut stok
        "goods_receipt": ["view", "create", "count", "review", "close", "approve"],   # GRN Fase 2 — Kedatangan Barang (§4.7)
        "product": ["view"],
        "inspection": ["view", "create", "assign", "inspect", "decide", "reopen"],
        "rnd": ["view", "submit"],
        "color": ["view"],
        "makloon": ["view"], "makloon_order": ["view", "issue", "receive", "claim"],
        "supplier": ["view"],  # S#089 — layar PO memuat daftar pemasok (tanpa ini 403 noise)
        "supplier_contract": ["view"], "supplier_item": ["view"], "process_recipe": ["view"],
        "production": ["view", "create", "release", "complete"],
        "warehouse": ["view", "create", "update"],
        "uom": ["view"], "template": ["view"],
        "order": ["view", "deliver"],
        "wms": ["view", "create", "update", "scan", "dispatch", "print", "approve", "untagged_override"],
        "document": ["view", "create", "print"],
        "inventory": ["view", "create", "cycle_count", "approve_count", "update", "pegging"],
        "label": ["view", "generate"],
        "transfer": ["view", "create", "update", "approve", "reject", "complete", "cancel"],
        "purchase_order": ["view"],
        "purchase_return": ["view", "create"],
        "purchase_requisition": ["view", "create", "update"],
        "contra_bon": ["view"],   # PK-17 — vendor_bill/landed_cost/input_tax dicabut dari bawaan (lihat `warehouse`)
        "interco": ["view", "ship", "receive"],
        "rfq": ["view"],
        "vehicle_log": ["view", "create", "update"],
        "esign": ["view", "sign"],
        "document_delivery": ["view", "send"],
        "logistics": ["view", "manage", "update"],
    },
    "driver": {
        "field_visibility": ["grade", "lot", "origin"],   # L01 LN-012 — lihat atribut stok
        "logistics": ["view", "update"],
    },
    # REVISI SAMPEL (2026-09-17) — ADMIN SAMPEL: pemilik alur pesanan sample (SOS-).
    # Menyetujui pembayaran sample berbayar (bersama finance), meneruskan ke gudang
    # (confirm), memantau potong/kirim. TIDAK menyentuh SO roll biasa selain melihat.
    "sample_admin": {
        "field_visibility": ["grade", "lot", "origin"],   # L01 LN-012 — lihat atribut stok
        "product": ["view"],
        "color": ["view"],
        "customer": ["view"],
        "warehouse": ["view"],
        "uom": ["view"],
        "template": ["view"],
        "pricelist": ["view"],
        "order": ["view", "update", "confirm", "print"],
        "sample_order": ["view", "create", "approve_payment", "confirm", "cancel", "cutting_receive"],
        "document": ["view", "create", "print"],
        "inventory": ["view"],
        "wms": ["view"],
        "logistics": ["view"],
    },
}

# P05 IMP-16 (DEC-06, keputusan pemilik 2026-10-12) — MD Quality (warna & handfeel vs sample ACC
# pada penerimaan PO & hasil makloon; lepas/tolak tahanan) dan QC (cacat 4-point, grade, random
# check) sebagai hak akses sendiri. Sementara keduanya melekat ke MD; Admin Gudang tetap ber-QC;
# manajer tetap bisa melepas tahanan sebagai cadangan.
_MDQ_ACTIONS = ["view", "inspect", "decide"]
_QC_ACTIONS = ["view", "inspect", "random_check", "release"]
for _role, _mods in {
    "admin": {"md_quality": _MDQ_ACTIONS, "qc": _QC_ACTIONS},
    "md": {"md_quality": _MDQ_ACTIONS, "qc": _QC_ACTIONS, "warehouse": ["view"]},
    "manager": {"md_quality": ["view", "decide"], "qc": ["view", "release"]},
    "warehouse_admin": {"md_quality": ["view"], "qc": _QC_ACTIONS},
    "warehouse": {"qc": ["view", "inspect"]},
}.items():
    for _m, _a in _mods.items():
        DEFAULT_PERMISSIONS[_role][_m] = sorted(set(DEFAULT_PERMISSIONS[_role].get(_m, [])) | set(_a),
                                                key=lambda a: (a != "view", a))
_QUALITY_BASE = {"inspection": ["view"], "product": ["view"], "color": ["view"], "rnd": ["view"],
                 "inventory": ["view"], "warehouse": ["view"], "supplier": ["view"],
                 "document": ["view", "print"]}
DEFAULT_PERMISSIONS["md_quality"] = {**_QUALITY_BASE, "md_quality": list(_MDQ_ACTIONS)}
# UAT 24 Okt (P1-K1) — kepemilikan desain: klaim diajukan sales/Admin Sales/MD, diputus Manajer.
for _role, _acts in {"sales": ["view", "claim"], "sales_admin": ["view", "claim"], "md": ["view", "claim"],
                     "designer": ["view", "claim"], "finance": ["view"],
                     "manager": ["view", "claim", "decide"], "admin": ["view", "claim", "decide"]}.items():
    if _role in DEFAULT_PERMISSIONS:
        DEFAULT_PERMISSIONS[_role]["design_ownership"] = list(_acts)
DEFAULT_PERMISSIONS["qc"] = {**_QUALITY_BASE, "qc": list(_QC_ACTIONS)}
for _role in ("md_quality", "qc"):
    DEFAULT_PERMISSIONS[_role]["field_visibility"] = ["grade", "lot", "origin"]
# L01 — susut/hilang bahan di mitra: catat & setujui dipisah (owner 2026-10-16).
DEFAULT_PERMISSIONS["admin"]["makloon_order"] += ["record_loss", "approve_loss"]
for _role, _acts in {"manager": ["record_loss", "approve_loss"], "md": ["record_loss"]}.items():
    _cur = DEFAULT_PERMISSIONS[_role].setdefault("makloon_order", ["view"])
    _cur += [x for x in _acts if x not in _cur]
# L01 LN-012 — master grade: hak lihat/tambah/ubah/aktif-nonaktif terpisah.
DEFAULT_PERMISSIONS["admin"]["grade_master"] = ["view", "create", "update", "activate"]
for _role in ("manager", "md", "sales_admin", "warehouse_admin", "md_quality", "qc"):
    DEFAULT_PERMISSIONS[_role]["grade_master"] = ["view"]

# L01 — aksi yang SAH tetapi sengaja tidak dimiliki Admin (katalog aksi = admin + ini).
# L03 LN-030 — lepas HOLD desain = PIC Designer berwenang (bukan setiap pemegang `rnd.hold`).
for _role in ("admin", "manager", "md"):
    DEFAULT_PERMISSIONS[_role]["design_request"] = list(DEFAULT_PERMISSIONS[_role]["design_request"]) + ["release_hold"]
# L03 LN-031 — checklist print paper per ronde (Designer; admin/manager untuk koreksi).
for _role in ("admin", "manager", "designer"):
    DEFAULT_PERMISSIONS[_role]["design_request"] = list(DEFAULT_PERMISSIONS[_role]["design_request"]) + ["paper_check"]
# L03 LN-033 — pemenuhan Pesanan Khusus per item: pilih jalur, menyimpang dari default master,
# realisasi PR→PO/MKO, dan pembatalan adalah hak terpisah (tidak sama dengan rilis master / kunci harga).
DEFAULT_PERMISSIONS["admin"]["od_fulfillment"] = ["view", "choose_route", "override_default", "realize", "cancel"]
DEFAULT_PERMISSIONS["manager"]["od_fulfillment"] = ["view", "choose_route", "override_default", "realize", "cancel"]
DEFAULT_PERMISSIONS["md"]["od_fulfillment"] = ["view", "choose_route", "override_default", "realize"]
for _role in ("sales", "sales_admin", "finance"):
    DEFAULT_PERMISSIONS[_role]["od_fulfillment"] = ["view"]
# UAT 24 Okt (P2-K1/P2.5) — harga Pesanan Khusus: kunci & harga PIC (Admin Sales/Manajer/Admin), biaya kontrak terlihat
# hanya oleh pemegang view_cost (tambah MD). Sales melihat harga final saja dan mengajukan nego lewat harga khusus SO.
# UAT 24 Okt (P7) — menu Perbaikan.
for _role, _acts in {"admin": ["view", "create", "send", "receive", "cancel"], "manager": ["view", "create", "send", "receive", "cancel"],
                     "warehouse_admin": ["view", "create", "send", "receive", "cancel"], "md": ["view", "create", "send", "receive", "cancel"],
                     "warehouse": ["view", "send", "receive"], "finance": ["view"], "qc": ["view", "create"],
                     "md_quality": ["view", "create"]}.items():
    if _role in DEFAULT_PERMISSIONS:
        DEFAULT_PERMISSIONS[_role]["repair_order"] = list(_acts)
for _role, _acts in {"sales_admin": ["view_cost", "set_price", "lock"], "manager": ["view_cost", "set_price", "lock"],
                     "admin": ["view_cost", "set_price", "lock"], "md": ["view_cost"]}.items():
    if _role in DEFAULT_PERMISSIONS:
        DEFAULT_PERMISSIONS[_role]["od_pricing"] = list(_acts)
# L03 LN-034 — keputusan PIC atas uji ulang gagal & override eksplisit (terpisah dari ACC teknis/kontrak).
DEFAULT_PERMISSIONS["admin"]["rnd"] = list(DEFAULT_PERMISSIONS["admin"]["rnd"]) + ["pic_decide", "override_fail"]
# LN-015-T03 — ACC teknis per jenis uji; `assess`/`decide` umum tetap mencakup semua jenis.
RND_TYPED_ACTIONS = [f"{a}_{t}" for a in ("assess", "decide") for t in ("labdip", "handfeel", "proofing")]
DEFAULT_PERMISSIONS["admin"]["rnd"] = list(DEFAULT_PERMISSIONS["admin"]["rnd"]) + RND_TYPED_ACTIONS
DEFAULT_PERMISSIONS["manager"]["rnd"] = list(DEFAULT_PERMISSIONS["manager"]["rnd"]) + ["pic_decide", "override_fail"]
DEFAULT_PERMISSIONS["md"]["rnd"] = list(DEFAULT_PERMISSIONS["md"]["rnd"]) + ["pic_decide"]
# L11 LN-110/LN-113 — Pusat Export: lihat dataset/preview vs membuat & mengunduh file dipisah.
# Isi dataset tetap dijaga izin modul sumbernya, scope entitas/lokasi dan visibilitas field.
for _role in ("admin", "manager", "finance", "sales_admin", "sales", "md", "warehouse_admin", "designer"):
    DEFAULT_PERMISSIONS[_role]["data_export"] = ["view", "export"]
# FIX-4 (K-B4-07 · K-B3b-04) — petugas gudang boleh mengunduh daftar gudang (Excel/CSV). Isi dibatasi DAFTAR PUTIH
# dataset gudang di mesin export (`export_registry_wms.WAREHOUSE_ROLE_DATASETS`) + izin modul sumber + lokasi kerja.
DEFAULT_PERMISSIONS["warehouse"]["data_export"] = ["view", "export"]
# L09 LN-092 — cutloss: MD mencatat qty cacat saat QC; nilai cutloss/diskon diputus Finance (KLR-01/02/06/07).
for _role, _acts in {"admin": ["record_cutloss", "decide_compensation"], "manager": ["record_cutloss", "decide_compensation"],
                     "finance": ["decide_compensation"], "md": ["record_cutloss"], "md_quality": ["record_cutloss"]}.items():
    _cur = DEFAULT_PERMISSIONS[_role].setdefault("sales_return", ["view"])
    DEFAULT_PERMISSIONS[_role]["sales_return"] = list(_cur) + [x for x in _acts if x not in _cur]
# GL-01/GL-08 — Pemetaan Akun: Finance boleh mengubah tanpa persetujuan kedua (berlaku untuk jurnal baru).
for _role, _acts in {"admin": ["view", "update"], "finance": ["view", "update"], "manager": ["view"]}.items():
    DEFAULT_PERMISSIONS[_role]["gl_mapping"] = _acts
# GL-04 — Finance memilih akun pembayaran ongkir retur (kas/bank/hutang ekspedisi).
for _role in ("admin", "finance", "manager"):
    _cur = DEFAULT_PERMISSIONS[_role].setdefault("sales_return", ["view"])
    DEFAULT_PERMISSIONS[_role]["sales_return"] = list(_cur) + [x for x in ["post_logistics"] if x not in _cur]
# CUT-01/CUT-02 — proses pemecahan roll cutloss (siapa yang memilih BS/Dibuang diatur di Pusat Pengaturan).
for _role in ("admin", "manager", "md", "md_quality"):
    _cur = DEFAULT_PERMISSIONS[_role].setdefault("sales_return", ["view"])
    DEFAULT_PERMISSIONS[_role]["sales_return"] = list(_cur) + [x for x in ["split_cutloss"] if x not in _cur]
# Permintaan pemilik 23 Okt — terima/tolak PER ROLL retur (mis. tolak roll yang sudah dipotong). Bawaan Manajer,
# Admin & Admin Sales; dapat diberikan ke peran kustom lewat matriks akses.
for _role in ("admin", "manager", "sales_admin"):
    _cur = DEFAULT_PERMISSIONS[_role].setdefault("sales_return", ["view"])
    DEFAULT_PERMISSIONS[_role]["sales_return"] = list(_cur) + [x for x in ["decide_rolls"] if x not in _cur]
# … diteruskan ke retur ke SUPPLIER & retur ANTAR-PT: bawaan pemegang ACC-nya (Admin & Manajer), dapat diatur.
for _role in ("admin", "manager"):
    for _mod in ("purchase_return", "interco"):
        _cur = DEFAULT_PERMISSIONS[_role].setdefault(_mod, ["view"])
        DEFAULT_PERMISSIONS[_role][_mod] = list(_cur) + [x for x in ["decide_rolls"] if x not in _cur]
EXTRA_ACTIONS = {"sales_pov": ["commercial"]}
# Keputusan owner 2026-10-21 — nota kredit otomatis dari batal item Pesanan Khusus pada SO terbit: ditinjau
# (dikoreksi / diterbitkan / dibatalkan) pemegang izin ini; bawaan Finance, Manager, Admin — dapat diatur di matriks.
for _role in ("admin", "manager", "finance"):
    _cur = DEFAULT_PERMISSIONS[_role].setdefault("finance_amendment", [])
    DEFAULT_PERMISSIONS[_role]["finance_amendment"] = list(_cur) + [x for x in ("review_credit_note",) if x not in _cur]
# F-10 (keputusan owner Q-02, 2026-10-21) — pengecualian kirim untuk SO bertermin CBD/DP yang belum dibayar sesuai
# termin: alasan wajib & teraudit. Bawaan Finance, Manager, Admin — dapat diatur per peran di Peran & Hak Akses.
for _role in ("admin", "manager", "finance"):
    _cur = DEFAULT_PERMISSIONS[_role].setdefault("order", ["view"])
    DEFAULT_PERMISSIONS[_role]["order"] = list(_cur) + [x for x in ("release_unpaid",) if x not in _cur]
# PK-45 (K-33) — pesanan penjualan tanpa PPN (`tax_override: "non_ppn"`) butuh `order.tax_override` + alasan.
# Bawaan dapat diatur per peran di Peran & Hak Akses; tersalin sekali ke matriks tersimpan (sync_permission_modules).
# CR-T1 — `customer.manage_credit` (jalur sementara PK-45 `PUT /api/customers/{id}/credit`) DICABUT: plafon & blokir
# kini lewat pengajuan profil kredit (`credit_profile.*`, blok CR-T1 di bawah; `CRT1_REMOVED_PAIRS`).
for _role, _pairs in {"admin": (("order", "tax_override"),),
                      "manager": (("order", "tax_override"),)}.items():
    for _res, _act in _pairs:
        _cur = DEFAULT_PERMISSIONS[_role].setdefault(_res, ["view"])
        DEFAULT_PERMISSIONS[_role][_res] = list(_cur) + [x for x in (_act,) if x not in _cur]
# PK-38 (IA-12, K-17) — membayar hutang = pemegang izin bayar (bawaan Finance dan Manajer). Finance menerima
# `contra_bon` view + pay (BUKAN verify/approve): bayar kontrabon kini bisa dipegang orang yang berbeda dari
# penyetujunya. Tersalin sekali ke matriks tersimpan (sync_permission_modules); bisa dicabut di Peran & Hak Akses.
_cur = DEFAULT_PERMISSIONS["finance"].setdefault("contra_bon", [])
DEFAULT_PERMISSIONS["finance"]["contra_bon"] = list(_cur) + [x for x in ("view", "pay") if x not in _cur]
# PK-30 (IC-10) — harga per baris, mode harga, dan mode PPN antar-PT yang berbeda dari kontrak & pengaturan PT penjual
# hanya untuk pemegang `interco.override_terms` (+ alasan). Bawaan Admin & Manajer (pemegang `interco.approve`); Admin
# Sales yang dulu bisa mengetik harga sendiri kini butuh izin ini. Tersalin sekali ke matriks tersimpan
# (sync_permission_modules); dapat diatur di Peran & Hak Akses.
PK30_OVERRIDE_TERMS_ROLES = ("admin", "manager")
for _role in PK30_OVERRIDE_TERMS_ROLES:
    _cur = DEFAULT_PERMISSIONS[_role].setdefault("interco", ["view"])
    DEFAULT_PERMISSIONS[_role]["interco"] = list(_cur) + [x for x in ("override_terms",) if x not in _cur]

# ═══════════════════════════════════════════════════════════════════════════
# PR-T2 (K-47) — wewenang yang dulu ditentukan NAMA PERAN (`require_role`, daftar peran di handler) kini izin biasa:
# tampil dan bisa dicabut di layar Peran & Hak Akses, dan bisa diberikan ke peran kustom tanpa peran acuan.
# Penerima bawaan = siapa yang hari ini lolos lewat nama peran (tabel "Izin dan peran", docs/blueprint/unit/PR-T2.md).
# Instalasi lama menerima pasangan ini sekali lewat `bootstrap.migrate_role_gates_to_permissions`.
# ═══════════════════════════════════════════════════════════════════════════
_PRT2_AI_VIEW = ("admin", "manager", "sales_admin", "finance", "md", "warehouse_admin", "sales")   # = ai.enabled_roles bawaan
PRT2_RESOURCES = {
    "sales_force": {"admin": ["view", "update", "delete", "post", "assign"],
                    "manager": ["view", "update", "delete", "post", "assign"]},
    "credit_override": {"admin": ["approve"], "manager": ["approve"]},
    "costing": {"admin": ["view"], "manager": ["view"]},
    "manager_home": {"admin": ["view"], "manager": ["view"]},
    "system_tools": {"admin": ["view", "update", "configure"], "manager": ["view", "update"]},
    "rfid_device": {"admin": ["configure", "revoke"], "warehouse_admin": ["revoke"]},
    "ai": {r: (["view"] + (["view_margin"] if r in ("admin", "manager") else [])
               + (["view_stock_value"] if r in ("admin", "manager", "finance") else [])
               + (["manage"] if r in ("admin", "manager") else []) + (["configure"] if r == "admin" else []))
           for r in _PRT2_AI_VIEW},
}
#: Aksi baru pada sumber daya lama → peran penerima bawaan.
PRT2_ACTIONS = {
    ("rnd", "manage_org"): ("admin", "manager"), ("rnd", "report"): ("admin", "manager"),
    ("rnd", "extend_rounds"): ("admin", "manager"),
    ("goods_receipt", "configure"): ("admin", "manager"),   # sudah ada sejak KF-T1 (mode surat jalan supplier)
    ("warehouse", "configure"): ("admin", "warehouse_admin"),
    ("accounting", "reopen"): ("admin",),
    ("inspection", "release"): ("admin", "manager"),
    ("product", "retire"): ("admin", "md"),
    ("sales_return", "treat_cutloss"): ("admin", "manager", "md", "md_quality"),
    ("od_pricing", "unlock"): ("admin",),
}
for _res, _by_role in PRT2_RESOURCES.items():
    for _role, _acts in _by_role.items():
        DEFAULT_PERMISSIONS[_role][_res] = list(_acts)
for (_res, _act), _roles in PRT2_ACTIONS.items():
    for _role in _roles:
        _cur = list(DEFAULT_PERMISSIONS[_role].get(_res) or [])
        DEFAULT_PERMISSIONS[_role][_res] = _cur + [_act] if _act not in _cur else _cur
# Templat laporan Tanya KN: satu aksi per templat (id templat). Sumber nilai bawaan = field `roles` di JSON templat;
# hanya peran yang bisa membuka asisten (`ai.view`) yang menerimanya. Admin: semua templat.
import json as _json  # noqa: E402 — dipakai blok PR-T2 saja
from pathlib import Path as _Path  # noqa: E402

AI_TEMPLATES = _json.loads((_Path(__file__).resolve().parent / "data" / "ai" / "templates_laporan_v1.json")
                           .read_text(encoding="utf-8"))["templates"]
AI_TEMPLATE_IDS = [t["id"] for t in AI_TEMPLATES]
DEFAULT_PERMISSIONS["admin"]["ai_template"] = list(AI_TEMPLATE_IDS)
for _role, _mods in DEFAULT_PERMISSIONS.items():
    if _role != "admin" and "view" in (_mods.get("ai") or []):
        _ids = [t["id"] for t in AI_TEMPLATES if _role in (t.get("roles") or [])]
        if _ids:
            _mods["ai_template"] = _ids

# ═══════════════════════════════════════════════════════════════════════════
# PR-T4 — melihat KPI & komisi sales LAIN (`routers/crm._kpi_scope`): dulu daftar nama peran admin/manajer/admin
# sales/finance, kini izin `order.view_sales_kpi` (modul Pesanan Penjualan). Instalasi lama menerimanya sekali lewat
# `custom_role_service.migrate_kpi_permission` (`prt4:izin-kpi-sales`) — juga peran kustom berdasar keempatnya.
# ═══════════════════════════════════════════════════════════════════════════
PRT4_KPI_ROLES = ("admin", "manager", "sales_admin", "finance")
for _role in PRT4_KPI_ROLES:
    _cur = list(DEFAULT_PERMISSIONS[_role].get("order") or [])
    DEFAULT_PERMISSIONS[_role]["order"] = _cur + [x for x in ("view_sales_kpi",) if x not in _cur]

# ═══════════════════════════════════════════════════════════════════════════
# PR-T5 (PR-07) — pasangan izin yang TIDAK diperiksa server di mana pun (tidak ada pemeriksa literal maupun dinamis) dan
# tidak dipakai layar untuk keputusan yang ditegakkan server: dihapus dari katalog supaya setiap tombol izin di layar
# peran berakibat nyata (`docs/blueprint/unit/PR-T5.md` tabel 1). Cetak dijaga `document.print`, unduhan dijaga
# `data_export.export`, ubah transaksi antar-PT dijaga `interco.create`, tombol "Tambah Stok" memakai `product.create`
# (izin yang memang diperiksa `POST /api/inventory/initial-stock`). Matriks tersimpan dibersihkan sekali lewat migrasi
# `prt5:katalog` (`services/custom_role_service.migrate_prt5_catalog`). Penjaga: `scripts/guardrails/
# verify_permission_checked.py` (INV-PERM-01) — pasangan baru wajib punya pemeriksa.
# ═══════════════════════════════════════════════════════════════════════════
PRT5_REMOVED_PAIRS = (
    ("esign", "manage"), ("finance_case", "admin"), ("interco", "update"), ("inventory", "create"),
    ("order", "print"), ("tax_invoice", "print"), ("template", "print"),
    ("template", "import"), ("template", "export"), ("uom", "import"), ("uom", "export"),
    ("transfer", "complete"), ("reports", "export"), ("sales_pov", "commercial"),
)
#: Sumber daya yang dihapus seluruhnya (modul "Profil POV Sales Komersial" tidak pernah dibaca kode mana pun).
PRT5_REMOVED_RESOURCES = ("sales_pov",)
for _mods in DEFAULT_PERMISSIONS.values():
    for _res, _act in PRT5_REMOVED_PAIRS:
        if _act in (_mods.get(_res) or []):
            _mods[_res] = [a for a in _mods[_res] if a != _act]
            if not _mods[_res]:
                del _mods[_res]
    for _res in PRT5_REMOVED_RESOURCES:
        _mods.pop(_res, None)
for _res in PRT5_REMOVED_RESOURCES:
    EXTRA_ACTIONS.pop(_res, None)

# ═══════════════════════════════════════════════════════════════════════════
# MN-T1 (K-09, K-17) — izin bawaan peran Finance untuk menu Keuangan yang baru (docs/blueprint/unit/MN-T1.md, tabel
# "Izin bawaan peran Finance"). HANYA MENAMBAH: Hutang dilihat dan dibayar oleh pemegang izin bayar (bawaan Finance dan
# Manajer, K-17), mencairkan uang muka juga Finance dan Manajer (K-17; dulu hanya Admin). Rekonsiliasi Bank (K-09: ya —
# `cash.view/create`) dan Buku Besar lihat saja (K-09 — `accounting.view`) sudah dipegang. Instalasi lama menerima
# pasangan baru sekali lewat `bootstrap.sync_permission_modules` (`defaults_applied`, PR-T9); pencabutan Admin sesudahnya
# bertahan. PK-24/PK-38 memuat baris yang sama ("lewati bila sudah ada") — blok ini idempoten.
# ═══════════════════════════════════════════════════════════════════════════
MNT1_DEFAULT_PAIRS = {
    "finance": {"vendor_bill": ("view", "pay"), "contra_bon": ("view", "pay"), "cash_advance": ("disburse",)},
    "manager": {"cash_advance": ("disburse",)},
}
for _role, _mods in MNT1_DEFAULT_PAIRS.items():
    for _res, _acts in _mods.items():
        _cur = list(DEFAULT_PERMISSIONS[_role].get(_res) or [])
        if "view" in _acts and "view" not in _cur:
            _cur.insert(0, "view")
        DEFAULT_PERMISSIONS[_role][_res] = _cur + [a for a in _acts if a not in _cur]

# ═══════════════════════════════════════════════════════════════════════════
# KP-T8 (KP-32, K-47) — kunci integrasi dijaga izinnya sendiri `integration.manage` (dulu `hr.manage_settings`, yang juga
# menjaga pengaturan SDM). Bawaan: Admin — satu-satunya peran bawaan pemegang `hr.manage_settings`, jadi tidak ada yang
# kehilangan akses. Instalasi lama menerima pasangan ini sekali lewat `bootstrap.sync_permission_modules`
# (`defaults_applied`, PR-T9); peran kustom/bawaan lain yang memegang `hr.manage_settings` diberi `integration.manage`
# oleh `scripts/migrate_kpt8_rahasia.py` (dijalankan pemilik — H3).
# ═══════════════════════════════════════════════════════════════════════════
KPT8_DEFAULT_PAIRS = {"admin": {"integration": ("manage",)}}
for _role, _mods in KPT8_DEFAULT_PAIRS.items():
    for _res, _acts in _mods.items():
        _cur = list(DEFAULT_PERMISSIONS[_role].get(_res) or [])
        DEFAULT_PERMISSIONS[_role][_res] = _cur + [a for a in _acts if a not in _cur]

# ═══════════════════════════════════════════════════════════════════════════
# PM-T1 (K-34) — menyetujui perubahan rekening kas/bank yang menunggu orang kedua (`kontrol.ubah_rekening`):
# `cash.approve`, bawaan Admin dan Manajer (`POST /api/bank-account-changes/{id}/decision`). Mengelola daftar cara bayar
# memakai `cash.configure` yang sudah ada (PK-17: kelola rekening kas & bank — Admin, Manajer, Finance). Instalasi lama
# menerima pasangan baru sekali lewat `bootstrap.sync_permission_modules` (`defaults_applied`, PR-T9).
# ═══════════════════════════════════════════════════════════════════════════
PMT1_DEFAULT_PAIRS = {"admin": {"cash": ("approve",)}, "manager": {"cash": ("approve",)}}
for _role, _mods in PMT1_DEFAULT_PAIRS.items():
    for _res, _acts in _mods.items():
        _cur = list(DEFAULT_PERMISSIONS[_role].get(_res) or [])
        DEFAULT_PERMISSIONS[_role][_res] = _cur + [a for a in _acts if a not in _cur]

# ═══════════════════════════════════════════════════════════════════════════
# CR-T1 (K-27, K-28, K-29) — profil kredit per pelanggan per PT, diubah hanya lewat pengajuan
# (`docs/blueprint/unit/CR-T1.md`, tabel "Izin dan peran"). Sumber daya baru `credit_profile` (modul "Uang Masuk, Piutang
# & Faktur Pajak"): `view` melihat plafon/status kredit & riwayatnya, `update` mengajukan perubahan, `approve` memutus
# pengajuan dan mengubah plafon bawaan PT (`ar.default_credit_limit`). Sales mengajukan, tidak memutus (K-28); Finance
# mengajukan (ASUMSI unit, `06` §3.7). Instalasi lama menerima pasangan baru sekali lewat
# `bootstrap.sync_permission_modules` (`defaults_applied`, PR-T9).
# `customer.manage_credit` (PK-45) dicabut dari katalog: matriks tersimpan dibersihkan sekali lewat migrasi
# `crt1:izin-kredit` (`services/custom_role_service.migrate_crt1_catalog`) — tanpa itu editor peran menolak simpan
# ("aksi tidak berlaku") untuk peran yang masih menyimpannya.
# ═══════════════════════════════════════════════════════════════════════════
CRT1_DEFAULT_PAIRS = {
    "admin": {"credit_profile": ("view", "update", "approve")},
    "manager": {"credit_profile": ("view", "update", "approve")},
    "finance": {"credit_profile": ("view", "update")},
    "sales_admin": {"credit_profile": ("view", "update")},
    "sales": {"credit_profile": ("view", "update")},
}
for _role, _mods in CRT1_DEFAULT_PAIRS.items():
    for _res, _acts in _mods.items():
        _cur = list(DEFAULT_PERMISSIONS[_role].get(_res) or [])
        DEFAULT_PERMISSIONS[_role][_res] = _cur + [a for a in _acts if a not in _cur]
CRT1_REMOVED_PAIRS = (("customer", "manage_credit"),)
for _mods in DEFAULT_PERMISSIONS.values():
    for _res, _act in CRT1_REMOVED_PAIRS:
        if _act in (_mods.get(_res) or []):
            _mods[_res] = [a for a in _mods[_res] if a != _act]
# PP-02 — hak yang satu-satunya pemeriksanya adalah alamat lama yang sudah ditutup (hapus satuan, hapus pesanan khusus).
# Tidak ada tombol yang memakainya. `hr.manage_settings` juga tidak diperiksa alamat mana pun lagi, tetapi disimpan: pemindahan KP-T8 yang
# dijalankan pemilik (H3) masih membacanya untuk memberi `integration.manage`. Matriks tersimpan dibersihkan sekali (`pp02:jalan-lama`), sama seperti CR-T1.
PP02_REMOVED_PAIRS = (("uom", "delete"), ("order", "delete"))
for _mods in DEFAULT_PERMISSIONS.values():
    for _res, _act in PP02_REMOVED_PAIRS:
        if _act in (_mods.get(_res) or []):
            _mods[_res] = [a for a in _mods[_res] if a != _act]
# ALUR-KIRIM — satu-satunya pemeriksanya "Buat tugas ambil" dengan tangan, yang sudah ditutup: tugas ambil lahir sendiri begitu pesanannya dilepas.
# Tidak ada tombol yang memakainya. Matriks tersimpan dibersihkan sekali (`alur-kirim:jalan-lama`).
ALUR_KIRIM_REMOVED_PAIRS = (("wms", "create"),)
for _mods in DEFAULT_PERMISSIONS.values():
    for _res, _act in ALUR_KIRIM_REMOVED_PAIRS:
        if _act in (_mods.get(_res) or []):
            _mods[_res] = [a for a in _mods[_res] if a != _act]

# ═══════════════════════════════════════════════════════════════════════════
# AG-T2 (K-45) — Asisten Keuangan: bertanya soal jurnal, laporan, piutang, hutang, kas, periode, antar-PT, pajak, dan
# anggaran lewat Tanya KN (`docs/blueprint/unit/AG-T2.md`, tabel "Izin dan peran"). Sumber daya baru `ai_finance` (modul
# "Asisten Tanya KN"). Izin saja belum cukup: sakelar per akun `users.ai_finance.enabled` (bawaan mati, dinyalakan
# pemegang `ai.configure`). Instalasi lama menerima pasangan baru sekali lewat `bootstrap.sync_permission_modules`.
# ═══════════════════════════════════════════════════════════════════════════
AGT2_DEFAULT_PAIRS = {
    "admin": {"ai_finance": ("view",)},
    "manager": {"ai_finance": ("view",)},
    "finance": {"ai_finance": ("view",)},
}
for _role, _mods in AGT2_DEFAULT_PAIRS.items():
    for _res, _acts in _mods.items():
        _cur = list(DEFAULT_PERMISSIONS[_role].get(_res) or [])
        DEFAULT_PERMISSIONS[_role][_res] = _cur + [a for a in _acts if a not in _cur]

# ═══════════════════════════════════════════════════════════════════════════
# AG-T3 (K-44, K-45) — kartu tindakan asisten: `ai_finance.create` ("Siapkan dan setujui tindakan") dituntut kartu
# golongan B (kwitansi, pencocokan bank, alokasi titipan, ulang jurnal gagal) bersama sakelar akun
# `users.ai_finance.classes` dan pengaturan PT `ai.tindakan_uang_masuk` (bawaan mati). Bawaan Admin, Manajer, Finance.
# Instalasi lama menerima pasangan baru sekali lewat `bootstrap.sync_permission_modules` (`defaults_applied`, PR-T9).
# ═══════════════════════════════════════════════════════════════════════════
AGT3_DEFAULT_PAIRS = {
    "admin": {"ai_finance": ("create",)},
    "manager": {"ai_finance": ("create",)},
    "finance": {"ai_finance": ("create",)},
}
for _role, _mods in AGT3_DEFAULT_PAIRS.items():
    for _res, _acts in _mods.items():
        _cur = list(DEFAULT_PERMISSIONS[_role].get(_res) or [])
        DEFAULT_PERMISSIONS[_role][_res] = _cur + [a for a in _acts if a not in _cur]

# ═══════════════════════════════════════════════════════════════════════════
# AG-T5 (K-17, K-44) — kartu tindakan golongan C lewat asisten: `ai_finance.pay` (bayar tagihan pemasok, bayar
# kontrabon, kas manual; Admin, Manajer, Finance — K-17), `ai_finance.post` (serah-terima b: jurnal manual dan balik
# jurnal; Admin, Manajer — peran finance tidak memegang `accounting.create`) dan `ai_finance.approve` (menyetujui kartu
# golongan C sebagai orang kedua; Admin, Manajer). Tanpa sakelar akun `C` (`users.ai_finance.classes`) dan pengaturan PT
# `ai.tindakan_uang_keluar` (bawaan mati, H5) izin ini belum berakibat apa pun. Instalasi lama menerima pasangan baru
# sekali lewat `bootstrap.sync_permission_modules` (`defaults_applied`, PR-T9).
# ═══════════════════════════════════════════════════════════════════════════
AGT5_DEFAULT_PAIRS = {
    "admin": {"ai_finance": ("pay", "post", "approve")},
    "manager": {"ai_finance": ("pay", "post", "approve")},
    "finance": {"ai_finance": ("pay",)},
}
for _role, _mods in AGT5_DEFAULT_PAIRS.items():
    for _res, _acts in _mods.items():
        _cur = list(DEFAULT_PERMISSIONS[_role].get(_res) or [])
        DEFAULT_PERMISSIONS[_role][_res] = _cur + [a for a in _acts if a not in _cur]

# ═══════════════════════════════════════════════════════════════════════════
# PK-24 (IA-05, K-17) — kas kecil: `cash_settlement.pay` (baru) = membayar hutang reimburse karyawan dan menerima
# pengembalian sisa uang muka (`POST /api/cash-advance-settlements/{id}/pay-reimburse` | `/return-remainder`; dulu bayar
# reimburse dijaga `accounting.create`). Bawaan Admin, Manajer, Finance. Mencairkan uang muka (`cash_advance.disburse`)
# untuk Manajer dan Finance sudah dipasang blok MN-T1 (K-17) — baris di bawah idempoten ("lewati bila sudah ada").
# Instalasi lama menerima pasangan baru sekali lewat `bootstrap.sync_permission_modules` (`defaults_applied`, PR-T9).
# ═══════════════════════════════════════════════════════════════════════════
PK24_DEFAULT_PAIRS = {
    "admin": {"cash_settlement": ("pay",)},
    "manager": {"cash_settlement": ("pay",), "cash_advance": ("disburse",)},
    "finance": {"cash_settlement": ("pay",), "cash_advance": ("disburse",)},
}
for _role, _mods in PK24_DEFAULT_PAIRS.items():
    for _res, _acts in _mods.items():
        _cur = list(DEFAULT_PERMISSIONS[_role].get(_res) or [])
        DEFAULT_PERMISSIONS[_role][_res] = _cur + [a for a in _acts if a not in _cur]

# ═══════════════════════════════════════════════════════════════════════════
# PK-22 (FY-09, K-41) — menyiapkan, mengesahkan, memposting, mem-void, dan membayar gaji = lima izin terpisah
# (`docs/blueprint/unit/PK-22.md`, tabel "Izin dan peran"). Sumber daya baru `payroll` (modul "SDM & Penggajian"):
# `create` buat/hitung ulang/ajukan/batalkan draf, `approve` sahkan/kembalikan/batalkan yang diajukan, `post` jurnal gaji,
# `void` membalik gaji yang sudah diposting, `pay` membayar gaji dan menyetor BPJS/PPh 21. Pemegangnya sama dengan
# pemegang `hr.manage_payroll` hari ini (Admin, Manajer); `hr.manage_payroll` tetap menjaga pengaturan gaji. Instalasi lama
# menerima pasangan baru sekali lewat `bootstrap.sync_permission_modules` (`defaults_applied`, PR-T9); peran lain yang
# memegang `hr.manage_payroll` diberi kelima pasangan sekali lewat migrasi `pk22:izin-penggajian`
# (`services/custom_role_service.migrate_pk22_payroll_permission`).
# ═══════════════════════════════════════════════════════════════════════════
PK22_PAYROLL_ACTIONS = ("create", "approve", "post", "void", "pay")
PK22_DEFAULT_PAIRS = {
    "admin": {"payroll": PK22_PAYROLL_ACTIONS},
    "manager": {"payroll": PK22_PAYROLL_ACTIONS},
}
for _role, _mods in PK22_DEFAULT_PAIRS.items():
    for _res, _acts in _mods.items():
        _cur = list(DEFAULT_PERMISSIONS[_role].get(_res) or [])
        DEFAULT_PERMISSIONS[_role][_res] = _cur + [a for a in _acts if a not in _cur]

# ═══════════════════════════════════════════════════════════════════════════
# KM-T1 (KM-04, keputusan K-19 … K-24) — Meja Insentif: data dasar insentif per PT (`docs/blueprint/unit/KM-T1.md`, bagian
# "Izin dan peran"). Sumber daya baru `incentive` (modul "Kinerja & Insentif"): `view` melihat target, komponen, definisi
# angka, dan pencocokan angka; `configure` mengatur target, komponen, dan membangun ulang fakta. Pemegang `configure` =
# yang hari ini boleh mengatur target (Admin, Manajer); Finance melihat saja. Aksi lain ditambahkan unit yang memeriksanya
# (KM-T2 … KM-T4). Instalasi lama menerima pasangan baru sekali lewat `bootstrap.sync_permission_modules`
# (`defaults_applied`, PR-T9).
# ═══════════════════════════════════════════════════════════════════════════
KMT1_DEFAULT_PAIRS = {
    "admin": {"incentive": ("view", "configure")},
    "manager": {"incentive": ("view", "configure")},
    "finance": {"incentive": ("view",)},
}
for _role, _mods in KMT1_DEFAULT_PAIRS.items():
    for _res, _acts in _mods.items():
        _cur = list(DEFAULT_PERMISSIONS[_role].get(_res) or [])
        DEFAULT_PERMISSIONS[_role][_res] = _cur + [a for a in _acts if a not in _cur]

# ═══════════════════════════════════════════════════════════════════════════
# PM-T4 (PM-06, K-36) — titipan tunai sales (`docs/blueprint/unit/PM-T4.md`, tabel "Izin dan peran"). Sumber daya baru
# `cash_holding` (modul akses "Kas, Bank & Kasus Keuangan"): `view` melihat titipan tunai (milik sendiri; semua bila juga
# memegang `approve`), `create` mengajukan (dan membatalkan) setoran titipan sendiri, `approve` menerima atau menolak
# setoran. Sales tetap mencatat kwitansi seperti hari ini (K-36); titipannya sendiri yang ia lihat dan setor.
# Instalasi lama menerima pasangan baru sekali lewat `bootstrap.sync_permission_modules` (`defaults_applied`, PR-T9).
# ═══════════════════════════════════════════════════════════════════════════
PMT4_DEFAULT_PAIRS = {
    "admin": {"cash_holding": ("view", "create", "approve")},
    "manager": {"cash_holding": ("view", "create", "approve")},
    "finance": {"cash_holding": ("view", "approve")},
    "sales": {"cash_holding": ("view", "create")},
    "sales_admin": {"cash_holding": ("view",)},
}
for _role, _mods in PMT4_DEFAULT_PAIRS.items():
    for _res, _acts in _mods.items():
        _cur = list(DEFAULT_PERMISSIONS[_role].get(_res) or [])
        DEFAULT_PERMISSIONS[_role][_res] = _cur + [a for a in _acts if a not in _cur]

# ═══════════════════════════════════════════════════════════════════════════
# KM-T2 — Capaian (`docs/blueprint/unit/KM-T2.md`, bagian "Izin dan peran"): aksi baru `incentive.view_margin`
# ("Lihat margin") membuka kolom margin di tiga endpoint Capaian (tabel, telusur, ekspor). Bawaan Admin & Manajer (yang
# hari ini melihat HPP); Finance melihat Capaian tanpa margin. Instalasi lama menerima pasangan baru sekali lewat
# `bootstrap.sync_permission_modules` (`defaults_applied`, PR-T9).
# ═══════════════════════════════════════════════════════════════════════════
KMT2_DEFAULT_PAIRS = {
    "admin": {"incentive": ("view_margin",)},
    "manager": {"incentive": ("view_margin",)},
}
for _role, _mods in KMT2_DEFAULT_PAIRS.items():
    for _res, _acts in _mods.items():
        _cur = list(DEFAULT_PERMISSIONS[_role].get(_res) or [])
        DEFAULT_PERMISSIONS[_role][_res] = _cur + [a for a in _acts if a not in _cur]

# ═══════════════════════════════════════════════════════════════════════════
# CR-T3 (CR-04, K-28) — izin kredit (`docs/blueprint/unit/CR-T3.md`, tabel "Izin dan peran"). Sumber daya
# `credit_override` (lahir PR-T2 dengan `approve`; modul "Pengawasan Tim Sales & Kredit") menerima dua aksi: `view`
# melihat izin kredit & penolakan gerbang (dulu `customer.view`), `create` mengajukan izin (dulu `order.create`).
# Penerima bawaan = pemegang izin lama hari ini (setara akses; `customer.view` hari ini juga dipegang MD dan Admin
# Sample — ikut menerima `view` supaya tidak ada akses yang hilang). `approve` (Admin, Manajer) tidak diubah.
# Instalasi lama menerima pasangan baru sekali lewat `bootstrap.sync_permission_modules` (`defaults_applied`, PR-T9).
# ═══════════════════════════════════════════════════════════════════════════
CRT3_DEFAULT_PAIRS = {
    "admin": {"credit_override": ("view", "create")},
    "manager": {"credit_override": ("view", "create")},
    "sales": {"credit_override": ("view", "create")},
    "sales_admin": {"credit_override": ("view", "create")},
    "finance": {"credit_override": ("view",)},
    "md": {"credit_override": ("view",)},
    "sample_admin": {"credit_override": ("view",)},
}
for _role, _mods in CRT3_DEFAULT_PAIRS.items():
    for _res, _acts in _mods.items():
        _cur = list(DEFAULT_PERMISSIONS[_role].get(_res) or [])
        DEFAULT_PERMISSIONS[_role][_res] = _cur + [a for a in _acts if a not in _cur]

# ═══════════════════════════════════════════════════════════════════════════
# PY-T4 (PY-11, K-41) — Finance membayar gaji dan menyetor BPJS/PPh 21 (`docs/blueprint/unit/PY-T4.md`, tabel "Izin
# dan peran"): `payroll.pay` bawaan Finance. Finance TIDAK mendapat `hr.view` — rekening bayar, antrean bayar, daftar
# transfer, dan kewajiban setoran dibuka dengan `payroll.pay` saja; karyawan, slip rinci, dan komponen tetap tertutup.
# Admin & Manajer tetap memegang kelima izin `payroll.*` (blok PK-22). Instalasi lama menerima pasangan baru sekali
# lewat `bootstrap.sync_permission_modules` (`defaults_applied`, PR-T9).
# ═══════════════════════════════════════════════════════════════════════════
PYT4_DEFAULT_PAIRS = {
    "finance": {"payroll": ("pay",)},
}
for _role, _mods in PYT4_DEFAULT_PAIRS.items():
    for _res, _acts in _mods.items():
        _cur = list(DEFAULT_PERMISSIONS[_role].get(_res) or [])
        DEFAULT_PERMISSIONS[_role][_res] = _cur + [a for a in _acts if a not in _cur]

# ═══════════════════════════════════════════════════════════════════════════
# KM-T3 — Lembar Insentif (`docs/blueprint/unit/KM-T3.md`, tabel "Izin dan peran"): `incentive.prepare` ("Siapkan lembar
# insentif": buat lembar, ketik nominal, segarkan angka dasar, ajukan, batalkan draf) dan `incentive.approve` ("Sahkan
# lembar insentif": sahkan — boleh mengoreksi nominal dengan catatan — atau kembalikan). Penyiap & pemutus juga boleh
# membaca lembar (`routers/incentive.py` `BACA_LEMBAR`). Instalasi lama menerima pasangan baru sekali lewat
# `bootstrap.sync_permission_modules` (`defaults_applied`, PR-T9).
# ═══════════════════════════════════════════════════════════════════════════
KMT3_DEFAULT_PAIRS = {
    "admin": {"incentive": ("prepare", "approve")},
    "manager": {"incentive": ("prepare", "approve")},
    "sales_admin": {"incentive": ("prepare",)},
    "finance": {"incentive": ("prepare",)},
}
for _role, _mods in KMT3_DEFAULT_PAIRS.items():
    for _res, _acts in _mods.items():
        _cur = list(DEFAULT_PERMISSIONS[_role].get(_res) or [])
        DEFAULT_PERMISSIONS[_role][_res] = _cur + [a for a in _acts if a not in _cur]

# ═══════════════════════════════════════════════════════════════════════════
# G2-B (paket komisi KB-0; 11-D-09, D-31, D-08; keputusan pemilik M33) — izin PENANDA penerima komisi: sumber daya baru
# `commission_earner` (modul sakelar "Penerima komisi penjualan", tanpa menu), aksi `receive`. Satu penentu "berkomisi"
# untuk daftar sales (`incentive_targets.sales_roster`), slip gaji (`hr_payroll_service._commission_for`), akrual, tim
# pesanan, dan atribusi walk-in (`sales_orders.create_order`) — dulu kategori peran `sales`.
# Menyimpang dari `02_STANDAR.md` §3.2 butir 1: Admin TIDAK menerima pasangan ini (izin penanda, bukan wewenang; Admin
# bukan penerima komisi hari ini). `access_modules.full_actions` membaca `EXTRA_ACTIONS`. Instalasi lama: peran bawaan
# `sales` menerimanya lewat `bootstrap.sync_permission_modules`; peran (bawaan & kustom) yang hari ini berkategori sales
# menerimanya sekali lewat `custom_role_service.migrate_commission_earner_permission` (`kb0:izin-penerima-komisi`).
# ═══════════════════════════════════════════════════════════════════════════
G2B_COMMISSION_EARNER = ("commission_earner", "receive")
EXTRA_ACTIONS["commission_earner"] = ["receive"]
DEFAULT_PERMISSIONS["sales"]["commission_earner"] = ["receive"]
# G2-B (11-D-01; keputusan pemilik M31) — `order.set_sales_team` ("Atur tim sales pesanan"): menambah co-sales dan
# mengubah porsi saat checkout (`sales_order_helpers.tim_pesanan`); tanpa izin ini tim = tim pelanggan. Bawaan Admin,
# Manajer, Admin Sales (pengawas penjualan) — Sales tidak (menutup "memasukkan diri 50 % ke pesanan pelanggan orang
# lain"). Instalasi lama menerima pasangan baru sekali lewat `bootstrap.sync_permission_modules` (PR-T9).
G2B_DEFAULT_PAIRS = {r: {"order": ("set_sales_team",)} for r in ("admin", "manager", "sales_admin")}
for _role, _mods in G2B_DEFAULT_PAIRS.items():
    for _res, _acts in _mods.items():
        _cur = list(DEFAULT_PERMISSIONS[_role].get(_res) or [])
        DEFAULT_PERMISSIONS[_role][_res] = _cur + [a for a in _acts if a not in _cur]

# ═══════════════════════════════════════════════════════════════════════════
# K-SDM-01 (keputusan pemilik 17 Nov 2026: "SDM/HR itu dipegang finance juga") — Finance mengerjakan SDM & penggajian:
# data karyawan (lihat, tambah, ubah, data pribadi/gaji), kehadiran (presensi, cuti, lembur, kalender libur, shift),
# komponen & aturan gaji (`hr.manage_payroll`), dan MENYIAPKAN serta MEMPOSTING proses gaji (`payroll.create`,
# `payroll.post`) di samping membayar & menyetor (`payroll.pay`, PY-T4). Pemisahan tugas tetap: MENGESAHKAN dan
# MEMBATALKAN gaji (`payroll.approve`, `payroll.void` — termasuk sahkan masukan gaji & perubahan kompensasi), menonaktifkan
# karyawan (`hr.delete`), struktur organisasi (`hr.manage_org`), dan pengaturan SDM umum (`hr.manage_settings`) tetap
# Manajer/Admin. Instalasi lama menerima pasangan baru sekali lewat `bootstrap.sync_permission_modules`
# (`defaults_applied`, PR-T9) — pencabutan Admin sesudahnya bertahan; peran kustom ber-dasar Finance mengikuti bila modul
# SDM-nya belum diubah (selain itu "Ikuti peran dasar").
# ═══════════════════════════════════════════════════════════════════════════
KSDM01_DEFAULT_PAIRS = {
    "finance": {"hr": ("view", "create", "update", "view_pii", "manage_attendance", "manage_payroll"),
                "payroll": ("create", "post", "pay")},
}
for _role, _mods in KSDM01_DEFAULT_PAIRS.items():
    for _res, _acts in _mods.items():
        _cur = list(DEFAULT_PERMISSIONS[_role].get(_res) or [])
        DEFAULT_PERMISSIONS[_role][_res] = _cur + [a for a in _acts if a not in _cur]

# A2/A3 (pelatihan 18 Nov) — MD Quality (SPK penerimaan) dan QC (SPK inspeksi retur) membuka layar SPK; panel tanda
# tangan elektronik memanggil `GET /esign/signatures/…` (izin `esign.view`) dan ditolak 403 (layar tetap jalan, tetapi
# galat tercatat). Hanya lihat.
A2_DEFAULT_PAIRS = {"md_quality": {"esign": ("view",)}, "qc": {"esign": ("view",)}}
for _role, _mods in A2_DEFAULT_PAIRS.items():
    for _res, _acts in _mods.items():
        _cur = list(DEFAULT_PERMISSIONS[_role].get(_res) or [])
        DEFAULT_PERMISSIONS[_role][_res] = _cur + [a for a in _acts if a not in _cur]

# G2-F (O10-2, pemilik 29 Nov) — catat progres mitra & janji kirim baru di langkah yang kainnya sedang di mitra
# (`POST /api/makloon-wip/{id}/steps/{seq}/progress`); juga penerima bawaan pengingat tenggat makloon
# (`reminder_policy` "makloon_tenggat"). MD dan Admin Gudang (keputusan), Admin & Manajer (pemegang semua aksi makloon);
# Finance ikut lewat K-FIN-01 (setara Manajer) di blok terakhir. Tanpa jurnal.
G2F_DEFAULT_PAIRS = {r: {"makloon_order": ("update",)} for r in ("admin", "manager", "md", "warehouse_admin")}
for _role, _mods in G2F_DEFAULT_PAIRS.items():
    for _res, _acts in _mods.items():
        _cur = list(DEFAULT_PERMISSIONS[_role].get(_res) or [])
        DEFAULT_PERMISSIONS[_role][_res] = _cur + [a for a in _acts if a not in _cur]

# ═══════════════════════════════════════════════════════════════════════════
# G2-E (MK-3, keputusan pemilik O11-3) — SPK makloon yang menyimpang dari rantai artikel (bahan di luar keluarga kain
# dasar, tahap di luar rute terdaftar, data rantai belum lengkap) saat `makloon.rantai_artikel` = `block`: wajib alasan
# DAN izin `makloon_order.deviate_route`. Penerima bawaan = pengawas yang hari ini memutus klaim makloon
# (`makloon_order.claim_approve`): Admin dan Manajer (Finance ikut lewat K-FIN-01 di bawah). Instalasi lama menerima
# pasangan baru sekali lewat `bootstrap.sync_permission_modules` (`defaults_applied`, PR-T9).
# ═══════════════════════════════════════════════════════════════════════════
G2E_DEFAULT_PAIRS = {r: {"makloon_order": ("deviate_route",)} for r in ("admin", "manager")}
for _role, _mods in G2E_DEFAULT_PAIRS.items():
    for _res, _acts in _mods.items():
        _cur = list(DEFAULT_PERMISSIONS[_role].get(_res) or [])
        DEFAULT_PERMISSIONS[_role][_res] = _cur + [a for a in _acts if a not in _cur]

# ═══════════════════════════════════════════════════════════════════════════
# G5-D (MK-5; audit 15 §5.3, O12-2) — "Lihat perkiraan hasil" (`makloon_estimate.view`): Perkiraan Hasil Jadi (stok ·
# kain di mitra · PO bahan belum datang → jadi A), terpisah dari `makloon_order.create` (dulu satu-satunya jalan ke
# rencana dari rute). Bawaan = semua peran bawaan yang hari ini melihat Order Makloon (`makloon_order.view`) — paling
# tidak membatasi (00 §4.1); Finance lewat K-FIN-01 di bawah. HPP per satuan jadi tetap disamarkan tanpa
# `nominal.harga_pokok` (O12-4). Instalasi lama menerima pasangan baru sekali lewat `bootstrap.sync_permission_modules`.
# ═══════════════════════════════════════════════════════════════════════════
G5D_DEFAULT_PAIRS = {r: {"makloon_estimate": ("view",)}
                     for r in ("admin", "manager", "sales", "sales_admin", "warehouse", "warehouse_admin", "md")}
for _role, _mods in G5D_DEFAULT_PAIRS.items():
    for _res, _acts in _mods.items():
        _cur = list(DEFAULT_PERMISSIONS[_role].get(_res) or [])
        DEFAULT_PERMISSIONS[_role][_res] = _cur + [a for a in _acts if a not in _cur]

# ═══════════════════════════════════════════════════════════════════════════
# G2-C1 Fase 0 (audit `docs/audit/permintaan-pemilik-2026-11-29/06_asumsi_nama_peran.md` §6; prinsip pemilik 29 Nov
# "stop asumsi ini role siapa") — dua gerbang nama peran di backend menjadi izin, bawaan = siapa yang lolos hari ini:
#   * F4 `inventory.override_grade` — koreksi grade roll tanpa inspeksi (dulu `grade_service.OVERRIDE_ROLES` admin,
#     manager + Finance lewat `SETARA_PERAN`; Finance menerimanya lewat K-FIN-01 di bawah). Admin Gudang memegang
#     `wms.approve` (pintu lama endpoint) tetapi ditolak layanan → tetap tidak.
#   * W2 `logistics.view_pickup_code` — melihat kode ambil sendiri (dulu disembunyikan dari peran gudang & sopir lewat
#     `logistics_service.PICKUP_CODE_HIDDEN_ROLES`): semua pemegang `logistics.view` bawaan kecuali Gudang dan Sopir.
#     Peran kustom tanpa izin ini melihat kode tersembunyi (pemverifikasi mencocokkan kode yang DISEBUT pengambil).
# Instalasi lama menerima pasangan baru sekali lewat `bootstrap.sync_permission_modules` (`defaults_applied`, PR-T9);
# peran kustom ber-dasar peran itu mengikuti bila modulnya belum diubah (selain itu "Ikuti peran dasar").
# G2-fix (tinjauan akhir izin Important 4) — peran tersimpan lain yang hari ini melihat kode ambil (Tanpa Acuan, modul
# Logistik diubah) menerimanya sekali lewat `custom_role_service.migrate_pickup_code_permission`.
# ═══════════════════════════════════════════════════════════════════════════
G2C1_KODE_AMBIL = ("logistics", "view_pickup_code")
G2C1_FASE0_PAIRS = {
    "admin": {"inventory": ("override_grade",), "logistics": ("view_pickup_code",)},
    "manager": {"inventory": ("override_grade",), "logistics": ("view_pickup_code",)},
    "sales": {"logistics": ("view_pickup_code",)},
    "sales_admin": {"logistics": ("view_pickup_code",)},
    "warehouse_admin": {"logistics": ("view_pickup_code",)},
    "sample_admin": {"logistics": ("view_pickup_code",)},
}
for _role, _mods in G2C1_FASE0_PAIRS.items():
    for _res, _acts in _mods.items():
        _cur = list(DEFAULT_PERMISSIONS[_role].get(_res) or [])
        DEFAULT_PERMISSIONS[_role][_res] = _cur + [a for a in _acts if a not in _cur]

# ═══════════════════════════════════════════════════════════════════════════
# G2-C1 (keputusan pemilik M7 b, 29 Nov: "berupa izin per aksi, dengan bawaan di peran Admin, dan bisa ditambahkan ke
# peran lain") — izin MEMUTUSKAN DOKUMEN SENDIRI per aksi kontrol dua orang (`config_catalog_kontrol.KONTROL_AKSI`;
# pembaca satu: `services/dual_control.periksa`). Sumber daya `putus_sendiri`, satu aksi per aksi kontrol; menggantikan
# pengecualian nama peran Admin (audit 06 P5). Daftar aksi dari `kontrol_aksi.py` (data murni; katalog kontrol memuat
# registry Pusat Pengaturan, yang sendiri mengimpor berkas ini) — aksi kontrol baru otomatis mendapat izinnya.
# Bawaan hanya Admin (Manajer tidak → Finance tidak ikut lewat K-FIN-01). Instalasi lama menerima pasangan baru sekali
# lewat `bootstrap.sync_permission_modules` (`defaults_applied`, PR-T9) = perilaku hari ini (Admin boleh memutus
# sendiri, `kontrol.admin_boleh_sendiri`).
# ═══════════════════════════════════════════════════════════════════════════
from kontrol_aksi import KONTROL_AKSI as _KONTROL_AKSI  # noqa: E402 — data murni (tanpa registry Pusat Pengaturan)
PUTUS_SENDIRI_AKSI = tuple(_a["aksi"] for _a in _KONTROL_AKSI)
G2C1_DEFAULT_PAIRS = {"admin": {"putus_sendiri": PUTUS_SENDIRI_AKSI}}
for _role, _mods in G2C1_DEFAULT_PAIRS.items():
    for _res, _acts in _mods.items():
        _cur = list(DEFAULT_PERMISSIONS[_role].get(_res) or [])
        DEFAULT_PERMISSIONS[_role][_res] = _cur + [a for a in _acts if a not in _cur]

# ═══════════════════════════════════════════════════════════════════════════
# G3-C (permintaan pemilik 29 Nov; keputusan M36–M42) — VISIBILITAS NOMINAL. Sumber daya baru `nominal` (modul sakelar
# "Visibilitas Nominal"), satu aksi positif per kelompok yang DITEGAKKAN (`nominal_registry.AKTIF`: `harga_jual`,
# `harga_pokok`). Tanpa aksi kelompok, angka kelompok itu tampil "Rp ••••" (kolom tetap ada) di layar, API, cetak, WA,
# ekspor, dan Tanya KN (`services/nominal.py`). `harga_pokok` juga syarat tambahan izin biaya lama (M41 b,
# `nominal_registry.PRASYARAT`). Penerima bawaan = siapa yang HARI INI melihat angka itu (`nominal_registry.SUMBER`;
# M40: hari pertama tidak ada yang berubah); Admin memegang semua sumber → semua kelompok, eksplisit (12-DP-07; uji
# `test_G3C_T1` U1 memerah bila tidak). Instalasi lama menerima pasangan
# sekali lewat `custom_role_service.migrate_nominal_permission` (`g3c:izin-nominal`, aturan sumber yang sama atas
# matriks tersimpan — termasuk peran kustom). Blok di atas K-FIN-01: Finance ikut Manajer.
# ═══════════════════════════════════════════════════════════════════════════
from nominal_registry import kelompok_awal as _nominal_awal  # noqa: E402 — data murni
G3C_NOMINAL_PAIRS = {_role: {"nominal": _acts} for _role, _mods in DEFAULT_PERMISSIONS.items()
                     if (_acts := _nominal_awal(_mods))}
for _role, _mods in G3C_NOMINAL_PAIRS.items():
    for _res, _acts in _mods.items():
        _cur = list(DEFAULT_PERMISSIONS[_role].get(_res) or [])
        DEFAULT_PERMISSIONS[_role][_res] = _cur + [a for a in _acts if a not in _cur]

# G3-E1 (RB-1, permintaan pemilik N6) — "Catat dari mutasi" di Rekonsiliasi Bank. Sumber daya baru `bank_line` (modul
# "Kas, Bank & Kasus Keuangan"): `post` = mencatat biaya bank, bunga, biaya berakun pilihan, pendapatan lain, dan prive
# langsung dari baris mutasi (kas + jurnal + tautan) dan membatalkannya (jurnal balik) — terpisah dari `cash.create`
# (mencocokkan) supaya membebankan uang bisa diatur sendiri (usulan audit 14 §1.5 butir 4). Penerima bawaan = pemegang
# `cash.create` hari ini (Admin, Manajer, Finance — K-FIN-01); peran kustom/bawaan yang matriksnya memegang `cash.create`
# diberi pasangan ini sekali lewat migrasi `g3e1:izin-catat-mutasi` (`services/custom_role_service`, keputusan M44:
# perilaku hari pertama sama). Instalasi lama menerima pasangan bawaan lewat `bootstrap.sync_permission_modules`.
# ═══════════════════════════════════════════════════════════════════════════
# `approve` (Tugas 3) = menyetujui/menolak pengajuan pencatatan di atas batas orang kedua (`kontrol.catat_mutasi`);
# penerima bawaan = pemegang `cash.approve` hari ini (Admin, Manajer; Finance lewat K-FIN-01), migrasi yang sama.
G3E1_DEFAULT_PAIRS = {r: {"bank_line": ("post", "approve")} for r in ("admin", "manager", "finance")}
for _role, _mods in G3E1_DEFAULT_PAIRS.items():
    for _res, _acts in _mods.items():
        _cur = list(DEFAULT_PERMISSIONS[_role].get(_res) or [])
        DEFAULT_PERMISSIONS[_role][_res] = _cur + [a for a in _acts if a not in _cur]

# ═══════════════════════════════════════════════════════════════════════════
# G4-E (N5-1, permintaan pemilik 29 Nov; keputusan O4-2 "pemegang izin beri tugas, dengan cakupan") — TUGAS manual &
# berulang (modul akses "Tugas Saya", menu `todo-tasks`, antrean `tugas_saya` Meja Saya). Sumber daya baru `task`:
#   * `view`            — melihat & menyelesaikan tugas yang DITUGASKAN KEPADA saya atau yang saya buat, memberi komentar;
#   * `create`          — membuat tugas untuk DIRI SENDIRI;
#   * `assign`          — menugaskan ke ORANG LAIN di PT yang sama (tugas baru atau menugaskan ulang);
#   * `view_team`       — melihat tugas orang lain dalam cakupan data peran (milik sendiri / tim / semua);
#   * `template_manage` — mengelola templat tugas berulang (jadwal, penerima akun atau pemegang izin).
# Bawaan: SEMUA peran bawaan memegang `view` + `create` (daftar tugas pribadi tiap staf); Admin dan Manajer memegang semua
# aksi (Finance setara Manajer lewat K-FIN-01 di bawah). Peran lain tidak menugaskan orang lain sampai Admin
# mengaturnya di Peran & Hak Akses. Instalasi lama menerima pasangan baru sekali lewat `bootstrap.sync_permission_modules`
# (`defaults_applied`, PR-T9).
# ═══════════════════════════════════════════════════════════════════════════
G4E_TASK_ACTIONS = ("view", "create", "assign", "view_team", "template_manage")
G4E_DEFAULT_PAIRS = {r: {"task": ("view", "create")} for r in DEFAULT_PERMISSIONS}
for _r in ("admin", "manager"):
    G4E_DEFAULT_PAIRS[_r] = {"task": G4E_TASK_ACTIONS}
for _role, _mods in G4E_DEFAULT_PAIRS.items():
    for _res, _acts in _mods.items():
        _cur = list(DEFAULT_PERMISSIONS[_role].get(_res) or [])
        DEFAULT_PERMISSIONS[_role][_res] = _cur + [a for a in _acts if a not in _cur]

# ═══════════════════════════════════════════════════════════════════════════
# G4-C (VB-1; keputusan pemilik F2/F3, 29 Nov; prinsip "wewenang hanya izin") — VENDOR NON-PRODUK (vendor biaya: ATK,
# sewa, listrik, jasa) di master `suppliers` (`vendor_kind="non_produk"`). Sumber daya baru `vendor_biaya` (modul
# "Vendor & Tagihan Biaya", tab Keuangan › Hutang › Vendor Non-produk): `view` daftar & rincian (baris non-produk di
# `/suppliers` hanya bagi pemegang izin ini), `create`/`update`/`delete` (nonaktifkan) vendor; ubah jenis satu pemasok
# butuh `supplier.update` + `vendor_biaya.update`. Penerima bawaan = pengelola master pemasok hari ini (Admin, Manajer);
# Finance ikut lewat K-FIN-01 di bawah (F3). MD, gudang, sales tidak mendapat apa-apa. Instalasi lama menerima pasangan
# baru sekali lewat `bootstrap.sync_permission_modules` (`defaults_applied`, PR-T9); peran kustom ber-dasar peran itu
# mengikuti bila modulnya belum diubah (M45).
# ═══════════════════════════════════════════════════════════════════════════
G4C_VENDOR_BIAYA_ACTIONS = ("view", "create", "update", "delete")
G4C_VB1_DEFAULT_PAIRS = {r: {"vendor_biaya": G4C_VENDOR_BIAYA_ACTIONS} for r in ("admin", "manager")}
for _role, _mods in G4C_VB1_DEFAULT_PAIRS.items():
    for _res, _acts in _mods.items():
        _cur = list(DEFAULT_PERMISSIONS[_role].get(_res) or [])
        DEFAULT_PERMISSIONS[_role][_res] = _cur + [a for a in _acts if a not in _cur]

# G4-C (VB-2; keputusan pemilik F3, M25 a) — TAGIHAN BIAYA (vendor non-produk, tanpa PO, Hutang Biaya). Sumber daya baru
# `expense_bill` (modul "Vendor & Tagihan Biaya"): `view` tagihan biaya (daftar, rincian, lampiran), `create` membuat
# draf, `update` mengubah draf / lampiran / mengajukan / membatalkan, `approve`/`reject` memutus tagihan yang menunggu
# (Aturan Persetujuan `vendor_bill.biaya` + kontrol dua orang `kontrol.tagihan_biaya.*`), `pay` membayar tagihan dan
# kontrabon berjenis Hutang Biaya (keputusan pemilik M25 a: izin bayar terpisah per jenis hutang; pemegang izin bayar hari
# ini — `vendor_bill.pay` — otomatis mendapat keduanya: peran bawaan lewat blok ini/K-FIN-01, peran tersimpan lewat migrasi
# sekali jalan `custom_role_service.migrate_expense_pay_permission`).
# Penerima bawaan = Admin, Manajer (Finance lewat K-FIN-01); MD, gudang, sales tidak.
G4C_EXPENSE_BILL_ACTIONS = ("view", "create", "update", "approve", "reject", "pay")
#: (sumber, tujuan) migrasi M25 a — pemegang `vendor_bill.pay` tersimpan diberi `expense_bill.pay`.
G4C_BAYAR_BIAYA = (("vendor_bill", "pay"), ("expense_bill", "pay"))
G4C_VB2_DEFAULT_PAIRS = {r: {"expense_bill": G4C_EXPENSE_BILL_ACTIONS} for r in ("admin", "manager")}
for _role, _mods in G4C_VB2_DEFAULT_PAIRS.items():
    for _res, _acts in _mods.items():
        _cur = list(DEFAULT_PERMISSIONS[_role].get(_res) or [])
        DEFAULT_PERMISSIONS[_role][_res] = _cur + [a for a in _acts if a not in _cur]

# G5-C (KK-1, permintaan pemilik N8/N14; keputusan O7-1) — PENGELUARAN KAS KECIL berkategori (modul akses "Kas Kecil",
# layar Kas & Bank › Kas Kecil › Pengeluaran). Sumber daya baru `petty_expense`:
#   * `view`   — melihat daftar & rincian pengeluaran kas kecil PT;
#   * `create` — membuat draf, mengunggah bukti, dan mencatat (kas keluar kas kecil + jurnal beban kategori);
#   * `approve` — menyetujui / menolak pengeluaran di atas batas orang kedua (`kontrol.pengeluaran_kas_kecil`);
#   * `void`   — membatalkan draf orang lain dan menganulir pengeluaran yang sudah dicatat (jurnal balik).
# Penerima bawaan = pemegang izin kas manual hari ini (Admin, Manajer; Finance lewat K-FIN-01 di bawah). Peran
# kustom/bawaan yang matriksnya memegang izin kas lama (`cash.view/create/approve/delete`) diberi pasangan barunya sekali lewat
# migrasi `g5c:izin-kas-kecil` (`services/custom_role_service`, keputusan M44: perilaku hari pertama sama).
# ═══════════════════════════════════════════════════════════════════════════
G5C_PETTY_EXPENSE_ACTIONS = ("view", "create", "approve", "void")
# G5-C (KK-1, O7-5) — KLAIM REIMBURSEMENT KARYAWAN tanpa uang muka (modul "Kas Kecil", bagian Reimbursement). Sumber daya
# baru `reimbursement`: `view` (tanpa approve/pay/void hanya klaim sendiri) · `create` (draf, bukti, ajukan) · `approve`
# (setujui → jurnal beban / hutang reimburse; tolak) · `pay` (bayar hutang klaim jalur Finance) · `void` (batal klaim
# orang lain, anulir klaim disetujui yang belum dibayar). Bawaan: Admin & Manajer semua aksi (Finance lewat K-FIN-01);
# peran bawaan yang hari ini membuat LPJ kas kecil (`cash_settlement.create`) → `view` + `create` (karyawan mengajukan
# klaimnya). Migrasi `g5c:izin-kas-kecil` memberi pasangan dari izin LPJ lama (`cash_settlement.*`, M44).
G5C_REIMBURSEMENT_ACTIONS = ("view", "create", "approve", "pay", "void")
# G5-C (BK-1, O7-3/O7-4) — BUKTI KAS KELUAR/MASUK (modul "Kas, Bank & Kasus Keuangan", tanpa menu sendiri: bagian Bukti
# kas di Transaksi Kas, tombol di Rekonsiliasi Bank & rincian jurnal). Sumber daya baru `cash_voucher`: `view` (lihat &
# cetak bersama `document.print`) · `create` (buat per transaksi / gabung / dari mutasi) · `void` (batalkan bukti).
# Bawaan: Admin & Manajer (Finance lewat K-FIN-01); migrasi dari `cash.view/create/delete` (M44).
G5C_CASH_VOUCHER_ACTIONS = ("view", "create", "void")
G5C_DEFAULT_PAIRS = {r: {"petty_expense": G5C_PETTY_EXPENSE_ACTIONS, "reimbursement": G5C_REIMBURSEMENT_ACTIONS,
                         "cash_voucher": G5C_CASH_VOUCHER_ACTIONS}
                     for r in ("admin", "manager")}
for _r, _mods in DEFAULT_PERMISSIONS.items():
    if _r not in G5C_DEFAULT_PAIRS and _r != "finance" and "create" in (_mods.get("cash_settlement") or []):
        G5C_DEFAULT_PAIRS[_r] = {"reimbursement": ("view", "create")}
for _role, _mods in G5C_DEFAULT_PAIRS.items():
    for _res, _acts in _mods.items():
        _cur = list(DEFAULT_PERMISSIONS[_role].get(_res) or [])
        DEFAULT_PERMISSIONS[_role][_res] = _cur + [a for a in _acts if a not in _cur]

# G5-B (E7; keputusan pemilik E7, M25 a) — UANG MUKA PEMASOK tanpa PO/tagihan (`supplier_prepayments`, UMP-). Sumber daya
# baru `supplier_prepayment` (modul "Hutang Supplier & Kontrabon") untuk jenis hutang USAHA (pemasok produk & mitra
# makloon): `view` daftar/rincian/lampiran, `create` buat/ubah/ajukan/batal, `approve`/`reject` memutus (Aturan
# Persetujuan `supplier_prepayment` + kontrol dua orang `kontrol.uang_muka_pemasok_langsung.*`), `pay` membayar dan
# mencatat pengembalian. UMP ke pemasok non-produk memakai `expense_bill.*` yang sudah ada (izin per jenis hutang).
# Penerima bawaan = Admin, Manajer (Finance lewat K-FIN-01); MD, gudang, sales tidak. Peran kustom ber-dasar
# Finance/Manajer mengikuti bila modulnya belum diubah (M45, `bootstrap.sync_permission_modules`).
G5B_UMP_ACTIONS = ("view", "create", "approve", "reject", "pay")
G5B_UMP_DEFAULT_PAIRS = {r: {"supplier_prepayment": G5B_UMP_ACTIONS} for r in ("admin", "manager")}
for _role, _mods in G5B_UMP_DEFAULT_PAIRS.items():
    for _res, _acts in _mods.items():
        _cur = list(DEFAULT_PERMISSIONS[_role].get(_res) or [])
        DEFAULT_PERMISSIONS[_role][_res] = _cur + [a for a in _acts if a not in _cur]

# ═══════════════════════════════════════════════════════════════════════════
# K-FIN-01 (keputusan pemilik 17 Nov 2026 malam, kata-kata asli: "untuk sekarang finance juga memiliki akses yang sama
# dengan manager dan jangan dipisah") — izin bawaan peran Finance = izin bawaan peran Manajer (SEMUA sumber daya & aksi),
# ditambah izin bawaan Finance sendiri yang tidak dimiliki Manajer (keputusan pemilik sebelumnya: `gl_mapping.update`
# GL-01/GL-08, `interco_price.view/set` 2026-10). Menggantikan pembagian K-SDM-01 (Finance kini juga mengesahkan dan
# menganulir gaji, menghapus karyawan, struktur organisasi, dst. — seperti Manajer). Kontrol dua orang per PENGGUNA
# (`services/dual_control.py`, `kontrol.<aksi>.min_orang`) tidak berubah.
# BLOK INI HARUS TETAP PALING AKHIR: dibentuk dari DEFAULT_PERMISSIONS["manager"] sesudah semua blok pasangan, jadi
# pasangan bawaan Manajer yang ditambahkan blok di atas ikut ke Finance. Blok pasangan baru ditaruh DI ATAS blok ini
# (uji `tests_mem/test_KFIN01_finance_setara_manajer.py` U1 memerah bila Manajer punya pasangan yang Finance tidak).
# Instalasi lama menerima pasangan baru sekali lewat `bootstrap.sync_permission_modules` (`defaults_applied`, PR-T9);
# pencabutan Admin sesudahnya bertahan; peran kustom ber-dasar Finance mengikuti bila modulnya belum diubah.
# ═══════════════════════════════════════════════════════════════════════════
KFIN01_SETARA = ("finance", "manager")   # (peran penerima, peran acuan)
_fin, _mgr = (DEFAULT_PERMISSIONS[r] for r in KFIN01_SETARA)
#: Pasangan bawaan Manajer yang belum dipegang Finance (dihitung sekali di sini; dipakai uji & laporan).
KFIN01_DEFAULT_PAIRS = {KFIN01_SETARA[0]: {_res: tuple(a for a in _acts if a not in (_fin.get(_res) or []))
                                           for _res, _acts in _mgr.items()
                                           if any(a not in (_fin.get(_res) or []) for a in _acts)}}
for _res, _acts in KFIN01_DEFAULT_PAIRS[KFIN01_SETARA[0]].items():
    _fin[_res] = list(_fin.get(_res) or []) + list(_acts)

# ═══════════════════════════════════════════════════════════════════════════
# LB-T1 — Lapor Bayar CBD & DP (`docs/superpowers/specs/2026-11-25-lapor-bayar-cbd-design.md`). Sumber daya baru
# `payment_report` (modul akses "Uang Masuk, Piutang & Faktur Pajak"): `create` melaporkan sudah bayar (sales, admin
# sales, finance, admin, manajer); `decide` menerima atau menolak laporan lalu mencatat uang masuk (finance, admin,
# manajer). Sales tidak memutus laporannya sendiri. Instalasi lama menerima pasangan baru sekali lewat
# `bootstrap.sync_permission_modules` (`defaults_applied`, PR-T9).
# ═══════════════════════════════════════════════════════════════════════════
LBT1_DEFAULT_PAIRS = {
    "admin": {"payment_report": ("create", "decide")},
    "manager": {"payment_report": ("create", "decide")},
    "finance": {"payment_report": ("create", "decide")},
    "sales": {"payment_report": ("create",)},
    "sales_admin": {"payment_report": ("create",)},
}
for _role, _mods in LBT1_DEFAULT_PAIRS.items():
    for _res, _acts in _mods.items():
        _cur = list(DEFAULT_PERMISSIONS[_role].get(_res) or [])
        DEFAULT_PERMISSIONS[_role][_res] = _cur + [a for a in _acts if a not in _cur]

# ═══════════════════════════════════════════════════════════════════════════
# G1-B (TAX-S, 14-RB-04; keputusan pemilik O5-3) — dokumen Setor pajak (PPN, PPh 23, PPh 4(2)). Sumber daya baru
# `tax_remittance` (modul akses "Uang Masuk, Piutang & Faktur Pajak", tab Pajak › PPN & PPh): `view` melihat setoran &
# kewajiban per masa; `create` membuat/mengubah draf, NTPN, lampiran; `post` memposting (kas keluar + jurnal Dr hutang
# pajak / Cr kas-bank); `void` membatalkan (draf tanpa jurnal; diposting = jurnal balik). Penerima bawaan = yang hari
# ini mencatat dan menjurnal pajak di Pusat Pajak (`accounting.manage`): Admin, Manajer, dan Finance (K-FIN-01: Finance
# setara Manajer — semua aksi). `post` dan `void` masuk bersama endpointnya (Tugas 3 dan 4; INV-PERM-01). Instalasi lama
# menerima pasangan baru sekali lewat `bootstrap.sync_permission_modules`
# (`defaults_applied`, PR-T9).
# ═══════════════════════════════════════════════════════════════════════════
G1B_TAX_REMITTANCE_ACTIONS = ("view", "create", "post", "void")
G1B_DEFAULT_PAIRS = {r: {"tax_remittance": G1B_TAX_REMITTANCE_ACTIONS} for r in ("admin", "manager", "finance")}
for _role, _mods in G1B_DEFAULT_PAIRS.items():
    for _res, _acts in _mods.items():
        _cur = list(DEFAULT_PERMISSIONS[_role].get(_res) or [])
        DEFAULT_PERMISSIONS[_role][_res] = _cur + [a for a in _acts if a not in _cur]

# ═══════════════════════════════════════════════════════════════════════════
# PLB-T9 (spec §6.7) — izin memutus verifikasi toko `customer.verify` (foto depan toko + lokasi; kontrol dua orang
# `customer_verify`). Penerima bawaan = Admin, Manajer, Admin Sales (spec §6.7) dan Finance (K-FIN-01: setara Manajer). Instalasi lama menerima
# pasangan baru sekali lewat `bootstrap.sync_permission_modules` (`defaults_applied`, PR-T9).
# ═══════════════════════════════════════════════════════════════════════════
PLB9_DEFAULT_PAIRS = {r: {"customer": ("verify",)} for r in ("admin", "manager", "sales_admin", "finance")}
for _role, _mods in PLB9_DEFAULT_PAIRS.items():
    for _res, _acts in _mods.items():
        _cur = list(DEFAULT_PERMISSIONS[_role].get(_res) or [])
        DEFAULT_PERMISSIONS[_role][_res] = _cur + [a for a in _acts if a not in _cur]

# ═══════════════════════════════════════════════════════════════════════════
# GRG (spec `docs/superpowers/specs/2026-12-16-greige-keluar-per-yard-design.md` §6.3) — izin menyetujui kiriman bahan
# makloon di luar toleransi `makloon_order.approve_issue_deviation` (pengaturan `makloon.toleransi_kirim_pct`). Aksi di
# luar kosakata baku: `makloon_order.approve` akan terbaca "menyetujui SPK" (pola `approve_loss`). Penerima bawaan =
# Admin, Manajer, dan Finance (K-FIN-01: setara Manajer; ditulis eksplisit karena blok ini sesudah blok K-FIN-01).
# Instalasi lama menerima pasangan baru sekali lewat `bootstrap.sync_permission_modules` (`defaults_applied`, PR-T9).
# ═══════════════════════════════════════════════════════════════════════════
GRG_DEFAULT_PAIRS = {r: {"makloon_order": ("approve_issue_deviation",)} for r in ("admin", "manager", "finance")}
for _role, _mods in GRG_DEFAULT_PAIRS.items():
    for _res, _acts in _mods.items():
        _cur = list(DEFAULT_PERMISSIONS[_role].get(_res) or [])
        DEFAULT_PERMISSIONS[_role][_res] = _cur + [a for a in _acts if a not in _cur]

# ═══════════════════════════════════════════════════════════════════════════
# BSK-T3 (spec §12) — sumber daya baru `bs` (modul akses "Barang BS"): `view` melihat Stok BS & karung per SPK; `create`
# menerima karung; `configure` mengelola jenis BS kiloan. `bs.approve` datang bersama endpoint pemeriksanya (BSK-T4).
# Finance ditulis eksplisit (K-FIN-01: setara Manajer). Instalasi lama menerima pasangan baru sekali lewat
# `bootstrap.sync_permission_modules` (`defaults_applied`, PR-T9).
# ═══════════════════════════════════════════════════════════════════════════
BSK3_DEFAULT_PAIRS = {
    "admin": {"bs": ("view", "create", "configure")},
    "manager": {"bs": ("view", "create", "configure")},
    "finance": {"bs": ("view", "create", "configure")},
    "warehouse": {"bs": ("view", "create")},
    "warehouse_admin": {"bs": ("view", "create")},
    "sales": {"bs": ("view",)},
    "sales_admin": {"bs": ("view",)},
}
for _role, _mods in BSK3_DEFAULT_PAIRS.items():
    for _res, _acts in _mods.items():
        _cur = list(DEFAULT_PERMISSIONS[_role].get(_res) or [])
        DEFAULT_PERMISSIONS[_role][_res] = _cur + [a for a in _acts if a not in _cur]

# ═══════════════════════════════════════════════════════════════════════════
# BSK-T4 (spec §12) — `bs.approve`: menurunkan nilai BS yang masih bernilai (`POST /api/bs/turunkan-nilai`); kelak juga
# menerima BS dari PO dan memutus penghapusan BS. Datang bersama endpoint pemeriksanya. Finance ditulis eksplisit
# (K-FIN-01: setara Manajer). Instalasi lama menerima pasangan baru sekali lewat `bootstrap.sync_permission_modules`
# (`defaults_applied`, PR-T9).
# ═══════════════════════════════════════════════════════════════════════════
BSK4_DEFAULT_PAIRS = {r: {"bs": ("approve",)} for r in ("admin", "manager", "finance")}
for _role, _mods in BSK4_DEFAULT_PAIRS.items():
    for _res, _acts in _mods.items():
        _cur = list(DEFAULT_PERMISSIONS[_role].get(_res) or [])
        DEFAULT_PERMISSIONS[_role][_res] = _cur + [a for a in _acts if a not in _cur]

# ═══════════════════════════════════════════════════════════════════════════
# RQC (retur QC dua tahap, spec §9; keputusan pemilik RQ-2/RQ-3, P5) — izin `sales_return.post`: memproses uang retur ke
# pelanggan (nota kredit, refund, saldo) untuk retur alur pemeriksaan dua tahap (`flow="qc2"`) sebelum QC Rancamalang,
# menandai roll hilang, dan memeriksa draf klaim pemasok. Retur alur lama tetap memakai `sales_return.approve`.
# Penerima bawaan = Admin, Manajer, dan Finance (K-FIN-01: setara Manajer — ditulis eksplisit, pola PLB-T9). Peran
# tersimpan (bawaan yang diubah maupun kustom) pemegang `sales_return.approve` menerimanya sekali lewat migrasi
# `rqc:izin-proses-uang-retur` (`services/return_qc2_migrasi.py`, dipanggil bootstrap sebelum
# `sync_permission_modules`; hari pertama sama).
# ═══════════════════════════════════════════════════════════════════════════
RQC_DEFAULT_PAIRS = {r: {"sales_return": ("post",)} for r in ("admin", "manager", "finance")}
for _role, _mods in RQC_DEFAULT_PAIRS.items():
    for _res, _acts in _mods.items():
        _cur = list(DEFAULT_PERMISSIONS[_role].get(_res) or [])
        DEFAULT_PERMISSIONS[_role][_res] = _cur + [a for a in _acts if a not in _cur]

# ═══════════════════════════════════════════════════════════════════════════
# ADAPTASI (spec `docs/superpowers/specs/2026-12-20-mode-adaptasi-inventory-design.md` §6.2, §6.5, §7) — tiga izin
# mode adaptasi persediaan: `inventory.manual_in` (Barang Masuk Manual), `inventory.manual_out` (Barang Keluar Manual),
# `inventory.correct_roll` (Ubah data roll dari ERP/C5). Penerima bawaan = peran yang hari ini memegang
# `inventory.update` (Admin, Manajer, Finance lewat K-FIN-01, Gudang, Admin Gudang) — ditulis eksplisit karena blok ini
# sesudah blok K-FIN-01. Pemeriksa: `GET /api/inventory/adaptasi/status` (bendera izin) dan endpoint BMM/BKM/koreksi.
# Instalasi lama menerima pasangan baru sekali lewat `bootstrap.sync_permission_modules` (`defaults_applied`, PR-T9).
# ═══════════════════════════════════════════════════════════════════════════
ADP_IZIN = ("manual_in", "manual_out", "correct_roll")
ADP_DEFAULT_PAIRS = {r: {"inventory": ADP_IZIN} for r in ("admin", "manager", "finance", "warehouse", "warehouse_admin")}
for _role, _mods in ADP_DEFAULT_PAIRS.items():
    for _res, _acts in _mods.items():
        _cur = list(DEFAULT_PERMISSIONS[_role].get(_res) or [])
        DEFAULT_PERMISSIONS[_role][_res] = _cur + [a for a in _acts if a not in _cur]

# ═══════════════════════════════════════════════════════════════════════════
# KODE (kode produk baru, spec `docs/superpowers/specs/2026-12-22-kode-produk-baru-design.md` §5.5, ruling R-11; P-4) —
# kunci visibilitas baru `field_visibility.supplier` (pemasok barang di data produk/katalog: isian `supplier`/
# `supplier_id` dan segmen pemasok kode produk `KF-WV26000001-L-•••`). Bawaan: SEMUA peran kecuali sales (tidak
# bergantung `origin`). Pemeriksa: `services/field_visibility.hidden_for`. Peran tersimpan (bawaan yang diubah maupun
# kustom, kecuali sales dan peran kustom beracuan sales) menerimanya sekali lewat migrasi `kode:visibilitas-pemasok`
# (`services/kode_produk_service.migrasi_izin_pemasok`, dipanggil bootstrap sebelum `sync_permission_modules`).
# ═══════════════════════════════════════════════════════════════════════════
KODE_TANPA_PEMASOK = ("sales",)
KODE_DEFAULT_PAIRS = {r: {"field_visibility": ("supplier",)} for r in DEFAULT_PERMISSIONS if r not in KODE_TANPA_PEMASOK}
# STOK-1 (W10, 29 Des 2026) — `field_visibility.rak`: melihat rak dan gudang tempat roll. Penerima bawaannya sama: semua peran kecuali sales, yang
# melihat kotanya saja (`services/keadaan_roll.UNTUK_SALES`). Peran tersimpan: `services/kode_produk_service.migrasi_izin_rak`.
STOK1_DEFAULT_PAIRS = {r: {"field_visibility": ("rak",)} for r in KODE_DEFAULT_PAIRS}
for _role, _mods in (*KODE_DEFAULT_PAIRS.items(), *STOK1_DEFAULT_PAIRS.items()):
    for _res, _acts in _mods.items():
        _cur = list(DEFAULT_PERMISSIONS[_role].get(_res) or [])
        DEFAULT_PERMISSIONS[_role][_res] = _cur + [a for a in _acts if a not in _cur]

# ═══════════════════════════════════════════════════════════════════════════
# G8-A — E-KATALOG (tautan umum & PDF pilihan barang untuk pelanggan). Sumber daya baru `ekatalog` (modul akses "E-katalog",
# tab Pelanggan › E-katalog):
#   * `view`   — melihat katalog dalam cakupan data peran (milik sendiri / tim / semua), jejak dibuka, dan PDF-nya;
#   * `create` — menyusun katalog baru dan mendapat tautannya (dengan harga hanya bila juga memegang `nominal.harga_jual`);
#   * `update` — memperbarui isi (tautan tetap, masa berlaku mulai lagi) dan mencabut tautan.
# Bawaan: Admin, Manajer, Admin Sales, Sales, dan Finance (K-FIN-01: setara Manajer — ditulis eksplisit karena blok ini
# sesudah blok K-FIN-01). Instalasi lama menerima pasangan baru sekali lewat `bootstrap.sync_permission_modules`
# (`defaults_applied`, PR-T9).
# ═══════════════════════════════════════════════════════════════════════════
G8A_DEFAULT_PAIRS = {r: {"ekatalog": ("view", "create", "update")} for r in ("admin", "manager", "finance", "sales_admin",
                                                                             "sales")}
for _role, _mods in G8A_DEFAULT_PAIRS.items():
    for _res, _acts in _mods.items():
        _cur = list(DEFAULT_PERMISSIONS[_role].get(_res) or [])
        DEFAULT_PERMISSIONS[_role][_res] = _cur + [a for a in _acts if a not in _cur]

# ═══════════════════════════════════════════════════════════════════════════
# Gelombang besar G5-A — Dasbor Penjualan (`/api/penjualan/*`): `sales_dashboard.view` melihat angka penjualan dalam
# cakupan data perannya, `sales_dashboard.export` mengunduh laporannya. Penerima bawaan = peran yang hari ini melihat angka
# penjualan: Admin, Manajer, Finance (K-FIN-01: setara Manajer, ditulis eksplisit), Sales, Admin Sales. Sales hanya melihat
# bagiannya sendiri (`data_scope`). Instalasi lama menerima pasangan baru sekali lewat
# `bootstrap.sync_permission_modules` (`defaults_applied`, PR-T9).
# ═══════════════════════════════════════════════════════════════════════════
G5A_DEFAULT_PAIRS = {r: {"sales_dashboard": ("view", "export")}
                     for r in ("admin", "manager", "finance", "sales", "sales_admin")}
for _role, _mods in G5A_DEFAULT_PAIRS.items():
    for _res, _acts in _mods.items():
        _cur = list(DEFAULT_PERMISSIONS[_role].get(_res) or [])
        DEFAULT_PERMISSIONS[_role][_res] = _cur + [a for a in _acts if a not in _cur]

# ═══════════════════════════════════════════════════════════════════════════
# Gelombang besar G5-B (S5) — SOROTAN ETALASE (`/api/etalase/*`): `etalase.view` melihat susunan bagian sorotan PT-nya,
# `etalase.update` membuat, mengubah, mengurutkan, mematikan, dan menghapusnya. Penerima bawaan: MD dan Manajer (+ Admin;
# Finance setara Manajer, K-FIN-01, ditulis eksplisit). Hasilnya di kasir dibaca lewat `order.view`. Instalasi lama menerima
# pasangan baru sekali lewat `bootstrap.sync_permission_modules` (`defaults_applied`, PR-T9).
# ═══════════════════════════════════════════════════════════════════════════
G5B_DEFAULT_PAIRS = {r: {"etalase": ("view", "update")} for r in ("admin", "manager", "finance", "md")}
for _role, _mods in G5B_DEFAULT_PAIRS.items():
    for _res, _acts in _mods.items():
        _cur = list(DEFAULT_PERMISSIONS[_role].get(_res) or [])
        DEFAULT_PERMISSIONS[_role][_res] = _cur + [a for a in _acts if a not in _cur]

# ═══════════════════════════════════════════════════════════════════════════
# GUDANG-1 (T-36, U08) — MENGISI HARGA POKOK roll yang belum berharga (`/api/finance/harga-pokok`, Buku Besar › Harga Pokok Stok).
# Dulu ikut `product.create`, jadi MD dan Admin yang mengisinya dari layar gudang. Kini aksi sendiri di sumber daya `costing`:
# `set` untuk Finance, dan Admin sebagai cadangan. Melihat daftarnya tetap `costing.view`. Peran kustom: `bootstrap.migrate_gudang1_
# harga_pokok`. Instalasi lama menerima pasangan baru sekali lewat `bootstrap.sync_permission_modules` (`defaults_applied`, PR-T9).
# ═══════════════════════════════════════════════════════════════════════════
GUDANG1_DEFAULT_PAIRS = {r: {"costing": ("set",)} for r in ("admin", "finance")}
for _role, _mods in GUDANG1_DEFAULT_PAIRS.items():
    for _res, _acts in _mods.items():
        _cur = list(DEFAULT_PERMISSIONS[_role].get(_res) or [])
        DEFAULT_PERMISSIONS[_role][_res] = _cur + [a for a in _acts if a not in _cur]
