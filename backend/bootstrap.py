"""Bootstrap seeders & backfills (idempotent) — dipanggil saat startup (lifespan).
Diekstrak dari server.py agar server.py tetap < 800 baris (KN compliance gate).
Semua fungsi aman dijalankan berulang (idempotent)."""
from typing import Any, Dict, List, Optional

from db import db
from core_utils import hash_password, new_id, now_iso, next_doc_number, DEFAULT_ENTITY_ID
from permissions_config import DEFAULT_PERMISSIONS
from services import roll_cost_history
from services.uom_service import UOM_SEED_ROWS


# ─── Seed helpers ────────────────────────────────────────────────────────────

def _demo_on() -> bool:
    """Temuan lama #14 — data CONTOH (SDM, galeri, akun demo) hanya bila KN_DEMO_DATA=true."""
    import os
    return os.environ.get("KN_DEMO_DATA", "false").strip().lower() in ("1", "true", "yes")


def _fixture_uji_on() -> bool:
    """Kerangka uji `tests_mem` (`boot_app.py`) memasang `KN_SEED_FIXTURE_UJI=true`: ±6.000 uji memakai data contoh seed
    (produk BTK-…, pelanggan, gudang, pemasok, karyawan) sebagai fixture tanpa mode demo. Hanya berlaku di database
    TIRUAN dalam memori (mongomock) — di MongoDB sungguhan (produksi/dev) setelan ini tidak berpengaruh."""
    import os
    if os.environ.get("KN_SEED_FIXTURE_UJI", "").strip().lower() not in ("1", "true", "yes"):
        return False
    try:   # pemeriksaan sama dengan penjaga `tests_mem/conftest.pytest_sessionstart`
        from mongomock_motor import AsyncMongoMockClient
    except ImportError:   # paket uji tidak terpasang (produksi) → tidak berlaku
        return False
    import db as _dbmod
    return isinstance(getattr(_dbmod, "client", None), AsyncMongoMockClient)


def _contoh_on() -> bool:
    """KODE perbaikan (pembersihan produksi 22 Des) — data CONTOH BISNIS (gudang/produk/stok/mutasi/roll sintetis, pelanggan,
    pemasok, transaksi kas → jurnal, PR, karyawan dari akun login & karyawan contoh, mesin absensi & kehadiran contoh)
    hanya disemai bila mode demo (`_demo_on`, KN_DEMO_DATA=true). Produksi = demo MATI: koleksi bisnis yang dikosongkan
    TIDAK diisi ulang saat start. Benih konfigurasi/master (kategori, satuan, grade, bagan akun, izin, pengaturan, PT,
    struktur organisasi, shift) tetap disemai."""
    return _demo_on() or _fixture_uji_on()


_SEED_PW: list = []


def _seed_password() -> str:
    """Temuan lama #14 — sandi akun awal: KN_INITIAL_PASSWORD → 'demo12345' (mode demo) → acak (dicetak sekali di log)."""
    import os
    import secrets
    if not _SEED_PW:
        pw = (os.environ.get("KN_INITIAL_PASSWORD") or "").strip()
        if not pw:
            pw = "demo12345" if _demo_on() else secrets.token_urlsafe(12)
            if not _demo_on():
                print(f"[bootstrap] SANDI AWAL akun seed (ganti segera): {pw}")
        _SEED_PW.append(pw)
    return _SEED_PW[0]


async def seed_data() -> None:
    """Akun awal & benih konfigurasi bila koleksinya kosong. Gudang, produk, stok, mutasi, dan pelanggan CONTOH hanya mode
    demo (`_contoh_on`, KODE perbaikan pembersihan produksi)."""
    if await db.users.count_documents({}) == 0:
        await db.users.insert_many([
            {"id": "user_admin_01", "name": "Budi Santoso", "email": "admin@kainnusantara.id",
             "role": "admin", "password_hash": hash_password(_seed_password()), "status": "active", "created_at": now_iso()},
            {"id": "user_sales_01", "name": "Ayu Marketing", "email": "sales@kainnusantara.id",
             "role": "sales", "password_hash": hash_password(_seed_password()), "status": "active", "created_at": now_iso()},
            {"id": "user_manager_01", "name": "Dewi Manager", "email": "manager@kainnusantara.id",
             "role": "manager", "password_hash": hash_password(_seed_password()), "status": "active", "created_at": now_iso()},
            {"id": "user_wh_01", "name": "Eko Warehouse", "email": "warehouse@kainnusantara.id",
             "role": "warehouse", "password_hash": hash_password(_seed_password()), "status": "active", "created_at": now_iso()},
        ])

    if await db.uoms.count_documents({}) == 0:
        # FASE U — satu daftar benih (SSOT `services/uom_service.UOM_SEED_ROWS`).
        # Sebelum ini berkas ini menanam 6 baris sementara `seed_realistic` menanam 4
        # baris TANPA faktor, jadi jumlah baris master bergantung urutan restart vs
        # seed (K1). Sekarang dua-duanya membaca daftar yang sama.
        await db.uoms.insert_many([{**r, "status": "active", "created_at": now_iso()}
                                   for r in UOM_SEED_ROWS])

    if _contoh_on() and await db.warehouses.count_documents({}) == 0:   # gudang CONTOH (Jakarta/Bandung/Surabaya)
        await db.warehouses.insert_many([
            {
                "id": "wh_jakarta", "code": "WH-JKT", "name": "Gudang Jakarta Utara", "city": "Jakarta",
                "lat": -6.1751, "lng": 106.8650, "active": True, "created_at": now_iso(),
                "zones": [{"id": "zone_jkt_a", "name": "Zone A", "racks": [
                    {"id": "rack_jkt_a1", "name": "Rack A1", "bins": [
                        {"id": "bin_jkt_a1_01", "code": "A1-01", "capacity": 500},
                        {"id": "bin_jkt_a1_02", "code": "A1-02", "capacity": 500},
                    ]}
                ]}]
            },
            {
                "id": "wh_bandung", "code": "WH-BDG", "name": "Gudang Bandung Kopo", "city": "Bandung",
                "lat": -6.9175, "lng": 107.6191, "active": True, "created_at": now_iso(),
                "zones": [{"id": "zone_bdg_a", "name": "Zone A", "racks": [
                    {"id": "rack_bdg_a1", "name": "Rack A1", "bins": [
                        {"id": "bin_bdg_a1_01", "code": "A1-01", "capacity": 600},
                    ]}
                ]}]
            },
            {
                "id": "wh_surabaya", "code": "WH-SBY", "name": "Gudang Surabaya Rungkut", "city": "Surabaya",
                "lat": -7.2504, "lng": 112.7688, "active": True, "created_at": now_iso(),
                "zones": [{"id": "zone_sby_a", "name": "Zone A", "racks": [
                    {"id": "rack_sby_a1", "name": "Rack A1", "bins": [
                        {"id": "bin_sby_a1_01", "code": "A1-01", "capacity": 400},
                    ]}
                ]}]
            },
        ])

    if _contoh_on() and await db.products.count_documents({}) == 0:   # produk CONTOH (BTK-MEGA-001, …)
        _seed_products = [
            {
                "id": "prod_batik_mega", "sku": "BTK-MEGA-001",
                "name": "Batik Mega Mendung Premium", "category": "Batik", "variant": "Premium",
                "color": "Biru-Merah", "motif": "Mega Mendung", "grade": "A",
                "supplier": "Cirebon Craft", "base_unit": "yard", "price": 185000,
                "image": "https://images.unsplash.com/photo-1582142839970-2b9e04b60f65?crop=entropy&cs=srgb&fm=jpg&ixlib=rb-4.1.0&q=85",
                "status": "active", "uom_conversions": [], "batch_lot_rolls": [], "created_at": now_iso(), "updated_at": now_iso()
            },
            {
                "id": "prod_tenun_ikat", "sku": "TNI-GRGD-001",
                "name": "Tenun Ikat Garuda Premium", "category": "Tenun", "variant": "Premium",
                "color": "Emas-Coklat", "motif": "Garuda", "grade": "A",
                "supplier": "NTT Weaving Co", "base_unit": "yard", "price": 225000,
                "image": "https://images.unsplash.com/photo-1613771404784-3a5686aa2be3?crop=entropy&cs=srgb&fm=jpg&ixlib=rb-4.1.0&q=85",
                "status": "active", "uom_conversions": [], "batch_lot_rolls": [], "created_at": now_iso(), "updated_at": now_iso()
            },
            {
                "id": "prod_lurik_classic", "sku": "LRK-CLSC-001",
                "name": "Lurik Klasik Solo", "category": "Lurik", "variant": "Klasik",
                "color": "Hitam-Putih", "motif": "Garis Vertikal", "grade": "A",
                "supplier": "Solo Weave", "base_unit": "yard", "price": 95000,
                "image": "https://images.unsplash.com/photo-1558618666-fcd25c85cd64?crop=entropy&cs=srgb&fm=jpg&ixlib=rb-4.1.0&q=85",
                "status": "active", "uom_conversions": [], "batch_lot_rolls": [], "created_at": now_iso(), "updated_at": now_iso()
            },
            {
                "id": "prod_songket_palembang", "sku": "SGK-PLB-001",
                "name": "Songket Palembang Benang Emas", "category": "Songket", "variant": "Premium",
                "color": "Merah-Emas", "motif": "Bunga Cengkeh", "grade": "A+",
                "supplier": "Palembang Silk House", "base_unit": "yard", "price": 450000,
                "image": "https://images.unsplash.com/photo-1619855544858-e8e275c3b31a?crop=entropy&cs=srgb&fm=jpg&ixlib=rb-4.1.0&q=85",
                "status": "active", "uom_conversions": [], "batch_lot_rolls": [], "created_at": now_iso(), "updated_at": now_iso()
            },
            {
                "id": "prod_ulos_batak", "sku": "ULS-BTK-001",
                "name": "Ulos Batak Ragidup", "category": "Ulos", "variant": "Tradisional",
                "color": "Merah-Hitam-Putih", "motif": "Ragidup", "grade": "A",
                "supplier": "Toba Craft", "base_unit": "yard", "price": 320000,
                "image": "https://images.unsplash.com/photo-1558618666-fcd25c85cd64?crop=entropy&cs=srgb&fm=jpg&ixlib=rb-4.1.0&q=85",
                "status": "active", "uom_conversions": [], "batch_lot_rolls": [], "created_at": now_iso(), "updated_at": now_iso()
            },
        ]
        # Fase A (PS-01/02/03 · D-02/D-20/D-22) — seed WAJIB patuh domain tekstil:
        # stage & fabric_type terisi, grade nilai enum, kelengkapan GSM/lebar terpenuhi.
        # Seed lama memakai foto stok acak (bukan barang tekstil yang dinamai).
        # Jangan menyajikannya sebagai foto produk; galeri SKU menerima foto nyata.
        for item in _seed_products:
            item['image'] = ''
        await db.products.insert_many(_stamp_domain_defaults(_seed_products))

    if _contoh_on() and await db.inventory_balances.count_documents({}) == 0:   # stok & mutasi awal CONTOH
        await db.inventory_balances.insert_many([
            {"id": new_id("bal"), "product_id": "prod_batik_mega", "warehouse_id": "wh_jakarta",
             "on_hand_qty": 350, "reserved_qty": 0, "available_qty": 350, "blocked_qty": 0, "picked_qty": 0, "in_transit_qty": 0, "updated_at": now_iso()},
            {"id": new_id("bal"), "product_id": "prod_batik_mega", "warehouse_id": "wh_bandung",
             "on_hand_qty": 200, "reserved_qty": 0, "available_qty": 200, "blocked_qty": 0, "picked_qty": 0, "in_transit_qty": 0, "updated_at": now_iso()},
            {"id": new_id("bal"), "product_id": "prod_tenun_ikat", "warehouse_id": "wh_jakarta",
             "on_hand_qty": 150, "reserved_qty": 0, "available_qty": 150, "blocked_qty": 0, "picked_qty": 0, "in_transit_qty": 0, "updated_at": now_iso()},
            {"id": new_id("bal"), "product_id": "prod_tenun_ikat", "warehouse_id": "wh_surabaya",
             "on_hand_qty": 120, "reserved_qty": 0, "available_qty": 120, "blocked_qty": 0, "picked_qty": 0, "in_transit_qty": 0, "updated_at": now_iso()},
            {"id": new_id("bal"), "product_id": "prod_lurik_classic", "warehouse_id": "wh_bandung",
             "on_hand_qty": 500, "reserved_qty": 0, "available_qty": 500, "blocked_qty": 0, "picked_qty": 0, "in_transit_qty": 0, "updated_at": now_iso()},
            {"id": new_id("bal"), "product_id": "prod_lurik_classic", "warehouse_id": "wh_surabaya",
             "on_hand_qty": 300, "reserved_qty": 0, "available_qty": 300, "blocked_qty": 0, "picked_qty": 0, "in_transit_qty": 0, "updated_at": now_iso()},
            {"id": new_id("bal"), "product_id": "prod_songket_palembang", "warehouse_id": "wh_jakarta",
             "on_hand_qty": 80, "reserved_qty": 0, "available_qty": 80, "blocked_qty": 0, "picked_qty": 0, "in_transit_qty": 0, "updated_at": now_iso()},
            {"id": new_id("bal"), "product_id": "prod_ulos_batak", "warehouse_id": "wh_surabaya",
             "on_hand_qty": 60, "reserved_qty": 0, "available_qty": 60, "blocked_qty": 0, "picked_qty": 0, "in_transit_qty": 0, "updated_at": now_iso()},
        ])
        # Also seed initial movement records
        import asyncio
        movements = [
            {"id": new_id("mov"), "product_id": "prod_batik_mega", "warehouse_id": "wh_jakarta",
             "movement_type": "initial_stock", "quantity": 350, "unit": "yard",
             "batch": "BTK-2024-001", "lot": "LOT-001", "roll_id": "ROLL-001",
             "source_document": "seed", "timestamp": now_iso()},
            {"id": new_id("mov"), "product_id": "prod_batik_mega", "warehouse_id": "wh_bandung",
             "movement_type": "initial_stock", "quantity": 200, "unit": "yard",
             "batch": "BTK-2024-001", "lot": "LOT-001", "roll_id": "ROLL-002",
             "source_document": "seed", "timestamp": now_iso()},
            {"id": new_id("mov"), "product_id": "prod_tenun_ikat", "warehouse_id": "wh_jakarta",
             "movement_type": "initial_stock", "quantity": 150, "unit": "yard",
             "batch": "TNI-2024-001", "lot": "LOT-001", "roll_id": "ROLL-003",
             "source_document": "seed", "timestamp": now_iso()},
            {"id": new_id("mov"), "product_id": "prod_tenun_ikat", "warehouse_id": "wh_surabaya",
             "movement_type": "initial_stock", "quantity": 120, "unit": "yard",
             "batch": "TNI-2024-001", "lot": "LOT-002", "roll_id": "ROLL-004",
             "source_document": "seed", "timestamp": now_iso()},
            {"id": new_id("mov"), "product_id": "prod_lurik_classic", "warehouse_id": "wh_bandung",
             "movement_type": "initial_stock", "quantity": 500, "unit": "yard",
             "batch": "LRK-2024-001", "lot": "LOT-001", "roll_id": "ROLL-005",
             "source_document": "seed", "timestamp": now_iso()},
            {"id": new_id("mov"), "product_id": "prod_lurik_classic", "warehouse_id": "wh_surabaya",
             "movement_type": "initial_stock", "quantity": 300, "unit": "yard",
             "batch": "LRK-2024-001", "lot": "LOT-002", "roll_id": "ROLL-006",
             "source_document": "seed", "timestamp": now_iso()},
            {"id": new_id("mov"), "product_id": "prod_songket_palembang", "warehouse_id": "wh_jakarta",
             "movement_type": "initial_stock", "quantity": 80, "unit": "yard",
             "batch": "SGK-2024-001", "lot": "LOT-001", "roll_id": "ROLL-007",
             "source_document": "seed", "timestamp": now_iso()},
            {"id": new_id("mov"), "product_id": "prod_ulos_batak", "warehouse_id": "wh_surabaya",
             "movement_type": "initial_stock", "quantity": 60, "unit": "yard",
             "batch": "ULS-2024-001", "lot": "LOT-001", "roll_id": "ROLL-008",
             "source_document": "seed", "timestamp": now_iso()},
        ]
        await db.inventory_movements.insert_many(movements)

    if _contoh_on() and await db.customers.count_documents({}) == 0:   # pelanggan CONTOH (3 toko)
        await db.customers.insert_many([
            {
                "id": "cust_toko_kain", "code": "CUST-0001", "name": "Toko Kain Sejahtera",
                "pic_name": "Pak Hendra", "phone": "081234567890", "email": "hendra@tokokain.id",
                "type": "Retailer", "city": "Jakarta", "status": "active", "created_by": "seed", "created_at": now_iso(),
                "addresses": [{"id": "addr_001", "label": "Toko Utama", "recipient_name": "Pak Hendra",
                               "phone": "081234567890", "city": "Jakarta",
                               "address": "Jl. Mangga Besar Raya No. 45", "is_primary": True}]
            },
            {
                "id": "cust_butik_bali", "code": "CUST-0002", "name": "Butik Bali Indah",
                "pic_name": "Ibu Komang", "phone": "082345678901", "email": "komang@butikbali.id",
                "type": "Boutique", "city": "Denpasar", "status": "active", "created_by": "seed", "created_at": now_iso(),
                "addresses": [{"id": "addr_002", "label": "Butik Seminyak", "recipient_name": "Ibu Komang",
                               "phone": "082345678901", "city": "Denpasar",
                               "address": "Jl. Seminyak No. 88", "is_primary": True}]
            },
            {
                "id": "cust_moda_surabaya", "code": "CUST-0003", "name": "Moda Surabaya Fashion",
                "pic_name": "Bapak Andi", "phone": "083456789012", "email": "andi@modasby.id",
                "type": "Wholesaler", "city": "Surabaya", "status": "active", "created_by": "seed", "created_at": now_iso(),
                "addresses": [{"id": "addr_003", "label": "Gudang Pusat", "recipient_name": "Bapak Andi",
                               "phone": "083456789012", "city": "Surabaya",
                               "address": "Jl. Rungkut Industri No. 22", "is_primary": True}]
            },
        ])

    if await db.document_templates.count_documents({}) == 0:
        await db.document_templates.insert_many([
            {
                "id": "tmpl_sj_default", "document_type": "surat_jalan", "name": "Template SJ Standard",
                "header": "KAIN NUSANTARA — Enterprise Textile Warehouse",
                "footer": "Barang diterima dalam kondisi baik. Tanda tangan sebagai bukti penerimaan.",
                "columns": ["sku", "name", "qty", "unit", "batch", "lot"],
                "logo_url": "", "paper_size": "A4", "orientation": "portrait", "margin_mm": 12,
                "signature_left": "Disiapkan Oleh", "signature_right": "Diterima Oleh",
                "section_order": ["header", "customer", "items", "allocation", "signature", "footer"],
                "status": "active", "created_by": "seed", "created_at": now_iso()
            },
            {
                "id": "tmpl_inv_default", "document_type": "invoice", "name": "Template Invoice Standard",
                "header": "KAIN NUSANTARA — Invoice",
                "footer": "Pembayaran dalam 30 hari. Terima kasih atas kepercayaan Anda.",
                "columns": ["sku", "name", "qty", "unit", "price", "subtotal"],
                "logo_url": "", "paper_size": "A4", "orientation": "portrait", "margin_mm": 12,
                "signature_left": "Dibuat Oleh", "signature_right": "Disetujui Oleh",
                "section_order": ["header", "customer", "items", "signature", "footer"],
                "status": "active", "created_by": "seed", "created_at": now_iso()
            },
        ])

    if await db.permission_settings.count_documents({}) == 0:
        await db.permission_settings.insert_one(
            {"id": "default", "matrix": DEFAULT_PERMISSIONS, "updated_at": now_iso()}
        )


# ─── Fase 0: Multi-Entity + Notification Center ──────────────────────────────

PRIMARY_ENTITY_ID = "ent_ksc"
ENTITY_SCOPED_COLLECTIONS = ["sales_orders", "invoices", "purchase_orders", "customers"]


ENTITY_REBRAND_2026_09 = {
    # K-8 (keputusan pemilik 2026-09): dua entitas lama BERGANTI NAMA (bukan entitas baru),
    # kode dokumen & id dipertahankan agar nomor dokumen lama tetap sah.
    "ent_ksc":   {"legal_name": "Sukacita Textile", "short_name": "Sukacita"},
    "ent_kanda": {"legal_name": "Kanda Fabric", "short_name": "Kanda Fabric"},
}
NEW_ENTITY_CST = {
    "legal_name": "CV Cipta Sandang Textile", "short_name": "Cipta Sandang", "type": "CV",
    # NPWP placeholder — pemilik akan melengkapi di Pengaturan › Perusahaan (PT) › Profil PT.
    "npwp": "00.000.000.0-000.000", "address": "", "city": "",
    "default_tax_mode": "ppn", "doc_prefix": "CST", "phone": "", "email": "",
}


async def apply_entity_rebrand_2026_09() -> None:
    """Sekali jalan (ditandai di `migrations`): ganti nama 2 entitas lama + buat CV Cipta Sandang Textile
    lewat jalur provisioning resmi (CoA, penomoran, PKP) — bukan insert mentah."""
    flag = "entity_rebrand_2026_09"
    if await db.migrations.find_one({"id": flag}):
        return
    for eid, patch in ENTITY_REBRAND_2026_09.items():
        await db.business_entities.update_one({"id": eid}, {"$set": {**patch, "updated_at": now_iso()}})
    created_id = ""
    if not await db.business_entities.find_one({"doc_prefix": NEW_ENTITY_CST["doc_prefix"]}, {"_id": 1}):
        from services import entity_provisioning_service as _prov
        res = await _prov.provision_entity(dict(NEW_ENTITY_CST), "sistem (migrasi 2026-09)")
        created_id = res["entity"]["id"]
        # Akun admin & manajer boleh mengoperasikan entitas baru (agar bisa langsung dilengkapi).
        await db.users.update_many({"role": {"$in": ["admin", "manager"]}, "allowed_entity_ids": {"$exists": True, "$ne": []}},
                                   {"$addToSet": {"allowed_entity_ids": created_id}})
    await db.migrations.insert_one({"id": flag, "applied_at": now_iso(), "renamed": list(ENTITY_REBRAND_2026_09),
                                    "created_entity_id": created_id})



async def apply_f09_superseded_rejections_2026_10_21() -> None:
    """F-09 (keputusan owner 2026-10-21: jalankan di produksi) — sekali jalan (ditandai di `migrations`):
    SO terbuka yang terkunci penolakan harga khusus/kredit yang SUDAH diajukan ulang → entri lama
    `superseded`. Sama dengan `scripts/repair_f09_superseded_rejections.py --apply`; idempoten,
    keputusan lama tetap tersimpan, SO tidak dinaikkan otomatis (Manajer tetap menekan Setujui)."""
    flag = "f09_superseded_rejections_2026_10_21"
    if await db.migrations.find_one({"id": flag}):
        return
    from services.so_approvals import backfill_resubmitted_rejections
    res = await backfill_resubmitted_rejections(db, apply=True)
    await db.migrations.insert_one({"id": flag, "applied_at": now_iso(),
                                    "orders": [o["number"] for o in res["orders"]],
                                    "superseded": sum(o["superseded"] for o in res["orders"])})
    if res["orders"]:
        import logging
        logging.getLogger("bootstrap").info("[F-09] %d SO dibuka dari penolakan yang sudah diajukan ulang: %s", len(res["orders"]),
                    ", ".join(str(o["number"]) for o in res["orders"]))


async def apply_orphan_order_special_price_2026_10_22() -> None:
    """Cek UI UAT v3 (S4, 22 Okt 2026) — sekali jalan (ditandai di `migrations`): pengajuan harga khusus dari
    "Minta Harga Khusus" tanpa SO tersimpan lingkup "pesanan" TANPA pesanan → walau di-ACC tidak pernah dipakai
    checkout/SO. Jadikan harga langganan (perilaku baru untuk pengajuan tanpa SO). Keputusan & jejak tetap."""
    flag = "orphan_order_special_price_2026_10_22"
    if await db.migrations.find_one({"id": flag}):
        return
    q = {"scope": "order", "so_id": {"$in": ["", None]}, "status": {"$in": ["draft", "pending", "approved"]}}
    ids = [d["id"] for d in await db.price_approvals.find(q, {"_id": 0, "id": 1}).to_list(5000)]
    if ids:
        await db.price_approvals.update_many({"id": {"$in": ids}}, {"$set": {
            "scope": "standing", "scope_fixed_from": "order_tanpa_so", "updated_at": now_iso()}})
    await db.migrations.insert_one({"id": flag, "applied_at": now_iso(), "price_approvals": ids})


async def seed_entities() -> None:
    """Seed entitas legal grup Kain Nusantara (idempotent)."""
    if await db.business_entities.count_documents({}) == 0:
        await db.business_entities.insert_many([
            {"id": "ent_ksc", "legal_name": "PT Kain Suka Cita", "short_name": "KSC",
             "type": "PT", "npwp": "01.234.567.8-901.000",
             "address": "Jl. Soekarno Hatta No. 100", "city": "Bandung",
             "default_tax_mode": "ppn", "doc_prefix": "KSC", "logo_url": "",
             "is_group": False, "ownership_pct": 100.0,   # KP-T1 — tanpa isian mati; tahun buku/mata uang = registry
             "status": "active", "created_by": "seed", "created_at": now_iso(), "updated_at": now_iso()},
            {"id": "ent_kanda", "legal_name": "CV Kanda Suka", "short_name": "Kanda",
             "type": "CV", "npwp": "02.345.678.9-012.000",
             "address": "Jl. Mangga Dua Raya No. 22", "city": "Jakarta",
             "default_tax_mode": "non_ppn", "doc_prefix": "KANDA", "logo_url": "",
             "is_group": False, "ownership_pct": 100.0,   # KP-T1 — tanpa isian mati; tahun buku/mata uang = registry
             "status": "active", "created_by": "seed", "created_at": now_iso(), "updated_at": now_iso()},
        ])


async def backfill_entity_id() -> None:
    """Pastikan semua data transaksi lama punya entity_id (default entitas utama)."""
    for col in ENTITY_SCOPED_COLLECTIONS:
        await db[col].update_many({"entity_id": {"$exists": False}}, {"$set": {"entity_id": PRIMARY_ENTITY_ID}})
        await db[col].update_many({"entity_id": None}, {"$set": {"entity_id": PRIMARY_ENTITY_ID}})


async def sync_permission_modules() -> None:
    """Merge MODUL & AKSI permission baru dari DEFAULT_PERMISSIONS ke matrix
    tersimpan, non-destruktif (hanya MENAMBAH; pencabutan sekali-jalan ditangani
    `sync_permission_revocations` yang berjalan setelah ini).

    Catatan (iter_55 RCA): versi lama hanya menambah MODUL baru, sehingga AKSI
    baru pada modul yang SUDAH ADA (mis. `inventory.update`) tidak ikut → matrix
    bisa STALE & RBAC menolak aksi yang sah (warehouse/manager gagal hold/WIP).
    Kini aksi default yang hilang ikut di-merge agar fitur jalan di DB mana pun
    (tanpa perlu re-seed).

    PR-T9 — aksi bawaan baru untuk peran bawaan R ikut diterapkan ke peran kustom ber-`base_role` R bila modul
    pemilik sumber dayanya belum pernah diubah (izinnya sama persis dengan R sebelum penambahan); selain itu dicatat
    di `custom_roles.pending_defaults` untuk diikuti lewat tombol "Ikuti peran dasar"."""
    record = await db.permission_settings.find_one({"id": "default"})
    if not record:
        return
    matrix = record.get("matrix", {})
    # L01 LN-015-T06/T07 — default yang SUDAH pernah diterapkan dicatat; pencabutan oleh admin
    # tidak lagi dihidupkan kembali saat restart. Baseline pertama = default saat ini kecuali
    # sumber daya baru L01 (visibilitas atribut) yang memang harus ditambahkan sekali.
    applied = record.get("defaults_applied")
    if applied is None:
        # M41 (pemilik 16 Nov: "saya admin tapi tidak punya akses" Pusat Export) — garis dasar pertama = pasangan bawaan
        # yang SUDAH ADA di matriks tersimpan. Dulu garis dasar = seluruh bawaan kode saat itu, sehingga modul yang
        # datang bersamaan dengan garis dasar (mis. `data_export`) ditandai "sudah diterapkan" tanpa pernah masuk
        # matriks → hilang permanen untuk semua peran. Sebelum garis dasar, sinkron lama menambah ulang semua bawaan
        # tiap start, jadi pasangan yang tidak ada di matriks memang belum pernah diterapkan (bukan dicabut Admin).
        applied = {r: {m: [a for a in acts if a in ((matrix.get(r) or {}).get(m) or [])]
                       for m, acts in mods.items()}
                   for r, mods in DEFAULT_PERMISSIONS.items()}
    changed = False
    before: Dict[str, Dict[str, List[str]]] = {}      # izin peran bawaan SEBELUM penambahan jalan ini
    added: Dict[str, Dict[str, List[str]]] = {}       # peran bawaan → sumber daya → aksi bawaan baru
    for role, modules in DEFAULT_PERMISSIONS.items():
        matrix.setdefault(role, {})
        done = applied.setdefault(role, {})
        for module, actions in modules.items():
            todo = [a for a in actions if a not in (done.get(module) or [])]
            if not todo:
                continue
            before.setdefault(role, {k: list(v or []) for k, v in matrix[role].items()})
            cur = matrix[role].get(module)
            cur = list(cur) if isinstance(cur, list) else []
            matrix[role][module] = cur + [a for a in todo if a not in cur]
            done[module] = list(done.get(module) or []) + todo
            added.setdefault(role, {})[module] = list(todo)
            changed = True
    if added:
        await _follow_base_defaults(matrix, before, added)
    if changed or record.get("defaults_applied") is None:
        await db.permission_settings.update_one(
            {"id": "default"}, {"$set": {"matrix": matrix, "defaults_applied": applied, "updated_at": now_iso()}}
        )


def _module_of(resource: str) -> Optional[Dict[str, Any]]:
    from access_modules import MODULE_CATALOG
    for m in MODULE_CATALOG:
        if resource in (m.get("resources") or []):
            return m
    return None


#: GUDANG-1 — aksi baru yang TIDAK ikut peran dasarnya dengan sendirinya: diberikan migrasinya kepada yang memenuhi syarat
#: (`migrate_gudang1_harga_pokok`), selebihnya dicatat di `pending_defaults` dan diputuskan Admin.
TIDAK_IKUT_SENDIRI = frozenset({("costing", "set")})


async def _follow_base_defaults(matrix: Dict[str, Any], before: Dict[str, Dict[str, List[str]]],
                                added: Dict[str, Dict[str, List[str]]]) -> None:
    """PR-T9 — teruskan aksi bawaan baru peran bawaan ke peran kustom turunannya (satu tingkat `base_role`).

    Per modul: ikut bila izin peran kustom pada semua sumber daya modul == izin peran dasar sebelum penambahan
    (sebagai himpunan, tidak kosong); selain itu → `pending_defaults`. `matrix` diubah di tempat; dokumen
    `custom_roles` (levels, pending_defaults) ditulis di sini."""
    from access_modules import levels_of

    def _set(perms: Dict[str, Any], resources: List[str]) -> Dict[str, set]:
        return {r: set(perms.get(r) or []) for r in resources if perms.get(r)}

    customs = await db.custom_roles.find({"base_role": {"$in": list(added)}}, {"_id": 0}).to_list(500)
    for c in customs:
        cid, base = c["id"], c.get("base_role", "")
        perms = matrix.setdefault(cid, {})
        pending = {k: list(v) for k, v in (c.get("pending_defaults") or {}).items()}
        by_module: Dict[str, Dict[str, List[str]]] = {}
        for res, acts in added[base].items():
            mod = _module_of(res)
            by_module.setdefault(mod["id"] if mod else "", {})[res] = acts
        touched = False
        for mod_id, items in by_module.items():
            mod = next((m for m in [_module_of(r) for r in items] if m), None)
            res_list = list(mod.get("resources") or []) if mod else []
            base_set = _set(before.get(base, {}), res_list) if mod else {}
            follow = bool(mod) and bool(base_set) and _set(perms, res_list) == base_set
            for res, semua in items.items():
                ikut = [a for a in semua if follow and (res, a) not in TIDAK_IKUT_SENDIRI]
                for tujuan, acts in ((perms, ikut), (pending, [a for a in semua if a not in ikut])):
                    if acts:
                        cur = list(tujuan.get(res) or [])
                        tujuan[res] = cur + [a for a in acts if a not in cur]
                touched = True
        if touched:
            await db.custom_roles.update_one({"id": cid}, {"$set": {
                "levels": {k: v["level"] for k, v in levels_of(perms).items()},
                "pending_defaults": pending, "updated_at": now_iso()}})


# PR-T9 — butir migrasi izin SEKALI-JALAN (dulu blok REVOKE/RESCOPE yang berjalan pada SETIAP start dan menimpa
# perubahan Admin). Id tetap `<kind>:<role>:<resource>`; yang id-nya ada di `permission_settings.migrations_applied`
# tidak dijalankan lagi. Aturan: butir baru DITAMBAHKAN di akhir dengan id baru; butir lama tidak diubah.
# `revoke:finance:approval` sengaja tidak dipindahkan: bertentangan dengan izin bawaan Finance (`approval.view`).
PERMISSION_MIGRATIONS: List[Dict[str, Any]] = [
    # EPIC 1 / E-8 (E8.2) — modul biaya/back-office bukan untuk Sales (pemisahan tugas).
    *[{"id": f"revoke:sales:{r}", "kind": "revoke", "role": "sales", "resource": r}
      for r in ("purchase_order", "purchase_requisition", "vendor_bill", "landed_cost", "input_tax", "rfq")],
    # S#092 — Pusat Persetujuan lintas modul bukan untuk MD dan Admin Gudang (memutus di mejanya masing-masing).
    {"id": "revoke:md:approval", "kind": "revoke", "role": "md", "resource": "approval"},
    {"id": "revoke:warehouse_admin:approval", "kind": "revoke", "role": "warehouse_admin", "resource": "approval"},
    # E8.2 — pajak keluaran & uang masuk milik Finance; Sales mencatat kwitansi dari HP (Sesi 16, K-36).
    {"id": "rescope:sales:price_approval", "kind": "rescope", "role": "sales", "resource": "price_approval",
     "actions": ["view", "create", "update"]},
    {"id": "rescope:sales:tax_invoice", "kind": "rescope", "role": "sales", "resource": "tax_invoice",
     "actions": ["view"]},
    {"id": "rescope:sales:ar_receipt", "kind": "rescope", "role": "sales", "resource": "ar_receipt",
     "actions": ["view", "create"]},
    {"id": "rescope:sales:payment_plan", "kind": "rescope", "role": "sales", "resource": "payment_plan",
     "actions": ["view"]},
    # E8.10b#3 — menandai pesanan TERKIRIM: gudang maupun Admin Sales.
    {"id": "rescope:warehouse:order", "kind": "rescope", "role": "warehouse", "resource": "order",
     "actions": ["view", "deliver"]},
    # FASE F-6 — `approval.approve` dipensiunkan bersama mesin persetujuan generik; membaca antrean tetap.
    {"id": "rescope:admin:approval", "kind": "rescope", "role": "admin", "resource": "approval",
     "actions": ["view"]},
    {"id": "rescope:manager:approval", "kind": "rescope", "role": "manager", "resource": "approval",
     "actions": ["view"]},
]


def _legacy_grants() -> Dict[str, Dict[str, List[str]]]:
    """Salinan isi blok GRANT lama (berjalan pada setiap start sebelum PR-T9). Hanya dipakai garis dasar
    `ensure_permission_ledger`: semua pasangannya kini ada di DEFAULT_PERMISSIONS."""
    g: Dict[str, Dict[str, List[str]]] = {
        "sales": {"ar_receipt": ["create"]},
        "finance": {"approval": ["view"], "interco_price": ["view", "set"]},
        "md": {"interco_price": ["view", "set"], "design_request": ["release_hold"]},
        "admin": {"interco_price": ["view", "set"], "design_request": ["release_hold", "paper_check"]},
        "manager": {"design_request": ["release_hold", "paper_check"]},
        "designer": {"design_request": ["paper_check"]},
    }
    ful = ["view", "choose_route", "override_default", "realize", "cancel"]
    g["admin"]["od_fulfillment"] = list(ful)
    g["manager"]["od_fulfillment"] = list(ful)
    g["md"]["od_fulfillment"] = ful[:4]
    for r in ("sales", "sales_admin", "finance"):
        g.setdefault(r, {})["od_fulfillment"] = ["view"]
    g["admin"]["rnd"] = ["pic_decide", "override_fail"]
    g["manager"]["rnd"] = ["pic_decide", "override_fail"]
    g["md"]["rnd"] = ["pic_decide"]
    for r in ("sales", "sales_admin", "md", "designer", "finance"):
        g.setdefault(r, {})["design_ownership"] = ["view", "claim"] if r != "finance" else ["view"]
    for r in ("manager", "admin"):
        g.setdefault(r, {})["design_ownership"] = ["view", "claim", "decide"]
    for r in ("sales_admin", "manager", "admin"):
        g.setdefault(r, {})["od_pricing"] = ["view_cost", "set_price", "lock"]
    g.setdefault("md", {})["od_pricing"] = ["view_cost"]
    rpr = ["view", "create", "send", "receive", "cancel"]
    for r in ("admin", "manager", "warehouse_admin", "md"):
        g.setdefault(r, {})["repair_order"] = list(rpr)
    g.setdefault("warehouse", {})["repair_order"] = ["view", "send", "receive"]
    for r in ("finance", "qc", "md_quality"):
        g.setdefault(r, {})["repair_order"] = ["view"] if r == "finance" else ["view", "create"]
    return g


_LEGACY_GRANTS: Dict[str, Dict[str, List[str]]] = _legacy_grants()


async def ensure_locked_role_defaults() -> Dict[str, Dict[str, List[str]]]:
    """M41 — peran terkunci (Admin, `custom_role_service.LOCKED_ROLES`) SELALU memegang seluruh izin bawaannya.

    Hak akses Admin tidak bisa diubah dari layar, jadi pasangan bawaan yang tidak ada di matriks tersimpan pasti
    akibat cacat migrasi (garis dasar lama `defaults_applied`), bukan keputusan Admin. Dijalankan tiap start sesudah
    `sync_permission_revocations`; hanya MENAMBAH, menulis hanya bila ada yang hilang, dan dicatat di jejak audit."""
    from services.custom_role_service import LOCKED_ROLES
    record = await db.permission_settings.find_one({"id": "default"}, {"_id": 0, "matrix": 1, "defaults_applied": 1})
    if not record or not record.get("matrix"):
        return {}
    matrix = record["matrix"]
    applied = record.get("defaults_applied")
    added: Dict[str, Dict[str, List[str]]] = {}
    for role in sorted(LOCKED_ROLES):
        mods = DEFAULT_PERMISSIONS.get(role) or {}
        cur_role = matrix.setdefault(role, {})
        for res, acts in mods.items():
            cur = cur_role.get(res)
            cur = list(cur) if isinstance(cur, list) else []
            miss = [a for a in acts if a not in cur and "*" not in cur]
            if not miss:
                continue
            cur_role[res] = cur + miss
            added.setdefault(role, {})[res] = miss
            if applied is not None:
                done = applied.setdefault(role, {})
                done[res] = list(done.get(res) or []) + [a for a in miss if a not in (done.get(res) or [])]
    if not added:
        return {}
    patch: Dict[str, Any] = {"matrix": matrix, "updated_at": now_iso()}
    if applied is not None:
        patch["defaults_applied"] = applied
    await db.permission_settings.update_one({"id": "default"}, {"$set": patch})
    try:
        from dependencies import audit
        await audit("Sistem (perbaikan M41)", "locked_role_defaults_restored", "permission_settings", "default", added,
                    reason="Izin bawaan peran terkunci (Admin) yang hilang dari matriks tersimpan dipulihkan")
    except Exception:  # noqa: BLE001 — jejak audit tidak boleh menggagalkan start
        import logging
        logging.getLogger("bootstrap").warning("[M41] audit pemulihan izin Admin gagal dicatat")
    return added


async def ensure_permission_ledger() -> None:
    """PR-T9 — garis dasar buku catatan migrasi izin, SEKALI per instalasi (dipanggil tepat sebelum
    `sync_permission_modules`).

    Blok lama (REVOKE/RESCOPE/GRANT) sudah berjalan pada setiap start sebelumnya, jadi semua butirnya dianggap
    sudah diterapkan: id butir dicatat di `migrations_applied` dan pasangan GRANT lama digabung ke
    `defaults_applied` (supaya `sync_permission_modules` tidak menghidupkan lagi aksi yang sudah dicabut Admin).
    `matrix` tidak disentuh."""
    record = await db.permission_settings.find_one({"id": "default"},
                                                   {"_id": 0, "migrations_applied": 1, "defaults_applied": 1})
    if not record or record.get("migrations_applied") is not None:
        return
    patch: Dict[str, Any] = {"migrations_applied": [m["id"] for m in PERMISSION_MIGRATIONS]}
    applied = record.get("defaults_applied")
    if applied is not None:
        for role, mods in _LEGACY_GRANTS.items():
            done = applied.setdefault(role, {})
            for res, acts in mods.items():
                cur = list(done.get(res) or [])
                done[res] = cur + [a for a in acts if a not in cur]
        patch["defaults_applied"] = applied
    await db.permission_settings.update_one({"id": "default"}, {"$set": patch})


async def sync_permission_revocations() -> None:
    """PR-T9 — jalankan butir `PERMISSION_MIGRATIONS` yang BELUM tercatat di `migrations_applied`, sekali saja.

    Dulu blok ini mencabut/mengatur ulang/memberi izin tanpa syarat pada SETIAP start, sehingga perubahan Admin atas
    peran bawaan kembali sendiri setelah server dinyalakan ulang (PR-12). Kini: `revoke` menghapus sumber daya dari
    peran; `rescope` mengganti daftar aksi bila sumber daya ada pada peran; id butir dicatat. Start biasa tidak
    menulis apa pun."""
    record = await db.permission_settings.find_one({"id": "default"})
    if not record or record.get("migrations_applied") is None:
        return
    done = set(record.get("migrations_applied") or [])
    matrix = record.get("matrix", {})
    new_ids: List[str] = []
    changed = False
    for m in PERMISSION_MIGRATIONS:
        if m["id"] in done or m["id"] in new_ids:
            continue
        rm = matrix.get(m["role"], {})
        if m["kind"] == "revoke" and m["resource"] in rm:
            del rm[m["resource"]]
            changed = True
        elif m["kind"] == "rescope" and m["resource"] in rm and rm[m["resource"]] != list(m["actions"]):
            rm[m["resource"]] = list(m["actions"])
            changed = True
        new_ids.append(m["id"])
    if not new_ids:
        return
    update: Dict[str, Any] = {"$addToSet": {"migrations_applied": {"$each": new_ids}}}
    if changed:
        update["$set"] = {"matrix": matrix, "updated_at": now_iso()}
    await db.permission_settings.update_one({"id": "default"}, update)


#: KF-T1 — aksi yang menggantikan jalur nama peran "manager" di Pusat Pengaturan (48 kunci `roles=`).
KFT1_MANAGER_ACTIONS = (("rnd", "manage"), ("inventory", "configure"), ("goods_receipt", "configure"),
                        ("makloon", "configure"))


async def migrate_kft1_settings_permissions() -> None:
    """KF-T1 — sekali jalan: peran kustom beracuan Manajer menerima aksi pengganti jalur nama peran.

    Dulu Pusat Pengaturan mengizinkan "peran yang dikenali sebagai manajer" (`role_in`) mengubah 48 kunci, tanpa
    terlihat di layar peran. Kini wewenang itu izin biasa; supaya perilaku peran kustom beracuan Manajer yang sudah
    ada tidak berubah (K-47), keempat aksi ditambahkan sekali (tanpa `view`, jadi menu tidak ikut terbuka).
    Ditandai `system_settings{scope: "__migrations__"}.kft1_izin_pengaturan`; pencabutan Admin sesudahnya bertahan.
    Aksi yang sudah tertunda (PR-T9 `pending_defaults`) ikut dibuang dari daftar tertunda."""
    marker = {"scope": "__migrations__"}
    done = await db.system_settings.find_one(marker, {"_id": 0, "kft1_izin_pengaturan": 1})
    if done and done.get("kft1_izin_pengaturan"):
        return
    record = await db.permission_settings.find_one({"id": "default"}, {"_id": 0, "matrix": 1})
    customs = await db.custom_roles.find({"base_role": "manager"}, {"_id": 0}).to_list(500)
    if record and customs:
        matrix = record.get("matrix") or {}
        changed = False
        for c in customs:
            perms = matrix.setdefault(c["id"], {})
            for res, act in KFT1_MANAGER_ACTIONS:
                cur = list(perms.get(res) or [])
                if act not in cur:
                    perms[res] = cur + [act]
                    changed = True
            pending = {k: [a for a in v if (k, a) not in KFT1_MANAGER_ACTIONS]
                       for k, v in (c.get("pending_defaults") or {}).items()}
            if c.get("pending_defaults") is not None:
                await db.custom_roles.update_one({"id": c["id"]}, {"$set": {
                    "pending_defaults": {k: v for k, v in pending.items() if v}}})
        if changed:
            await db.permission_settings.update_one({"id": "default"},
                                                    {"$set": {"matrix": matrix, "updated_at": now_iso()}})
    await db.system_settings.update_one(marker, {"$set": {"kft1_izin_pengaturan": now_iso()}}, upsert=True)


async def migrate_gudang1_harga_pokok() -> Dict[str, Any]:
    """GUDANG-1 (U08) — sekali jalan: mengisi harga pokok roll pindah dari `product.create` ke `costing.set`.

    Peran bawaan menerimanya lewat `sync_permission_modules` (Finance dan Admin; MD tidak lagi). Peran KUSTOM hanya mendapatnya bila ia
    memegang akuntansi (`accounting.view`) DAN sudah melihat harga pokok (`costing.view`), dan salah satu: hari ini ia sudah bisa
    menyimpannya (`product.create`), atau izin harga pokoknya sama dengan peran dasarnya. Yang memegang `costing.set` tanpa memenuhi
    syarat itu (terlanjur ikut peran dasarnya) dicabut sekali. Tidak ada yang mendapat izin MELIHAT baru.

    Rencananya (beserta nama perannya) disimpan sebelum izin pertama berubah, jadi migrasi yang mati di tengah diteruskan dengan rencana
    yang sama dan jejak auditnya tetap lengkap. Ditandai `system_settings{scope: "__migrations__"}.gudang1_harga_pokok_2`;
    pemberian dan pencabutan oleh Admin sesudahnya bertahan."""
    marker, tanda = {"scope": "__migrations__"}, "gudang1_harga_pokok_2"
    kosong: Dict[str, Any] = {"meneruskan": [], "berhenti": [], "dicabut": []}
    done = await db.system_settings.find_one(marker, {"_id": 0, tanda: 1, f"{tanda}_rencana": 1}) or {}
    if done.get(tanda):
        return kosong
    rencana = done.get(f"{tanda}_rencana")
    if not rencana:
        matrix = (await db.permission_settings.find_one({"id": "default"}, {"_id": 0, "matrix": 1}) or {}).get("matrix") or {}
        rencana = {k: [] for k in kosong}
        async for c in db.custom_roles.find({}, {"_id": 0, "id": 1, "label": 1, "name": 1, "base_role": 1}):
            izin, peran = matrix.get(c["id"]) or {}, {"id": c["id"], "nama": c.get("label") or c.get("name") or c["id"]}
            biaya, dasar = set(izin.get("costing") or []), set((matrix.get(c.get("base_role") or "") or {}).get("costing") or [])
            layak = "view" in biaya and "view" in (izin.get("accounting") or [])
            dulu = "create" in (izin.get("product") or [])
            if "set" in biaya:
                rencana["meneruskan" if layak else "dicabut"].append(peran)
            elif layak and (dulu or ("set" in dasar and biaya == dasar - {"set"})):
                rencana["meneruskan"].append(peran)
            elif dulu:
                rencana["berhenti"].append(peran)
        await db.system_settings.update_one(marker, {"$set": {f"{tanda}_rencana": rencana}}, upsert=True)
    from access_modules import levels_of
    for ubah, daftar in (("$addToSet", rencana["meneruskan"]), ("$pull", rencana["dicabut"])):
        for peran in daftar:
            await db.permission_settings.update_one({"id": "default"}, {ubah: {f"matrix.{peran['id']}.costing": "set"}, "$set": {"updated_at": now_iso()}})
            izin = ((await db.permission_settings.find_one({"id": "default"}, {"_id": 0, f"matrix.{peran['id']}": 1}) or {}).get("matrix") or {}).get(peran["id"]) or {}
            await db.custom_roles.update_one({"id": peran["id"]}, {"$set": {"levels": {k: v["level"] for k, v in levels_of(izin).items()}},
                                                                   **({"$pull": {"pending_defaults.costing": "set"}} if ubah == "$addToSet" else {})})
    hasil = {k: sorted(p["nama"] for p in rencana[k]) for k in kosong}
    if any(hasil.values()) and not await db.audit_logs.find_one({"action": "permission_migrated", "entity_id": tanda}, {"_id": 1}):
        from dependencies import audit
        await audit("Sistem", "permission_migrated", "permission_settings", tanda, {"izin": "costing.set", **hasil},
                    reason="Mengisi harga pokok roll pindah ke Keuangan (U08).")
    await db.system_settings.update_one(marker, {"$set": {tanda: now_iso()}}, upsert=True)
    return hasil


async def migrate_kfin01_approval_policies() -> Dict[str, Any]:
    """K-FIN-01 (keputusan pemilik 17 Nov 2026 malam: Finance memegang akses yang sama dengan Manajer) — sekali jalan:
    baris Aturan Persetujuan TERSIMPAN (`approval_policies`, aktif, bukan "semua pemegang akses") yang menyebut Manajer
    ikut menyebut Finance (dan peran kustom ber-dasar Finance; `role_registry.setara_untuk`). Baris bawaan (belum
    tersimpan) sudah dihitung dengan aturan yang sama (`approval_policy_service._row`). Ditandai
    `system_settings{scope: "__migrations__"}.kfin01_aturan_persetujuan`; perubahan Admin sesudahnya bertahan."""
    marker = {"scope": "__migrations__"}
    done = await db.system_settings.find_one(marker, {"_id": 0, "kfin01_aturan_persetujuan": 1})
    if done and done.get("kfin01_aturan_persetujuan"):
        return {"diubah": []}
    import role_registry as reg
    # Review K-FIN-01 (R-KF-03) — migrasi ini berjalan di `run_bootstrap`, SEBELUM `server.lifespan` memuat peran kustom
    # ke registry (`custom_role_service.sync_registry`): `setara_untuk` belum mengenal peran kustom. Peran kustom
    # ber-dasar peran setara (Finance) dibaca langsung dari `custom_roles`.
    kustom = {c["id"]: c.get("base_role") or "" async for c in db.custom_roles.find({}, {"_id": 0, "id": 1,
                                                                                         "base_role": 1})}
    changed: List[str] = []
    async for row in db.approval_policies.find({"active": True, "any_holder": {"$ne": True}},
                                               {"_id": 0, "id": 1, "roles": 1}):
        roles = list(row.get("roles") or [])
        hit = {r for r, ps in reg.SETARA_PERAN.items() if set(roles) & set(ps)}
        extra = [r for r in [*reg.setara_untuk(roles), *(c for c, b in kustom.items() if b in hit)] if r not in roles]
        if not roles or not extra:
            continue
        want = set(roles) | set(extra)
        urut = [r for r in reg.role_ids() if r in want]
        urut += [r for r in [*roles, *extra] if r not in urut]
        await db.approval_policies.update_one({"id": row["id"]}, {"$set": {"roles": urut, "updated_at": now_iso()}})
        changed.append(row["id"])
    if changed:
        try:
            from dependencies import audit
            await audit("Sistem (K-FIN-01)", "approval_policies_finance_added", "approval_policies", "kfin01",
                        {"baris": changed}, reason="Keputusan pemilik 17 Nov 2026: Finance setara Manajer")
        except Exception:  # noqa: BLE001 — jejak audit tidak boleh menggagalkan start
            import logging
            logging.getLogger("bootstrap").warning("[K-FIN-01] audit aturan persetujuan gagal dicatat")
    await db.system_settings.update_one(marker, {"$set": {"kfin01_aturan_persetujuan": now_iso()}}, upsert=True)
    return {"diubah": changed}


# ─── PR-T2 (K-47) — gerbang nama peran → izin, sekali jalan ────────────────────────────────────────────────────────
PRT2_MIGRATION_ID = "prt2:gerbang-peran"
#: Baris bertanda N (nama peran saja): pasangan pengganti → peran yang hari ini lolos lewat nama (`role_in`: peran itu
#: sendiri atau peran acuannya). Admin selalu lolos dan memegang semua pasangan bawaannya.
PRT2_NAME_GATES = {
    **{("sales_force", a): ("manager",) for a in ("view", "update", "delete", "post", "assign")},
    ("credit_override", "approve"): ("manager",),
    ("costing", "view"): ("admin", "manager"),          # + COST_SAFE_ROLES (kolom biaya/HPP)
    ("manager_home", "view"): ("manager",),
    ("system_tools", "view"): ("admin", "manager"), ("system_tools", "update"): ("admin", "manager"),
    ("system_tools", "configure"): ("admin",),
    ("ai", "manage"): ("admin", "manager"), ("ai", "configure"): ("admin",),
    ("rfid_device", "configure"): ("admin",), ("rfid_device", "revoke"): ("admin", "warehouse_admin"),
}
#: Baris bertanda P+N (izin P ditambah nama peran): pasangan → (peran yang lolos lewat nama, izin P — salah satu
#: cukup; aksi "*" = aksi apa pun pada sumber daya itu). Hanya diberikan bila peran itu juga memegang P.
PRT2_PERM_NAME_GATES = [
    (("internal_request", "convert"), ("admin", "manager", "sales_admin"), (("internal_request", "view"),)),
    (("rnd", "manage_org"), ("admin", "manager"), (("rnd", "view"),)),
    (("rnd", "report"), ("admin", "manager"), (("rnd", "view"),)),
    (("color", "approve"), ("admin", "manager"), (("color", "update"),)),
    (("price_approval", "approve"), ("admin", "manager"), (("price_approval", "*"),)),
    (("goods_receipt", "configure"), ("admin", "manager"), (("goods_receipt", "approve"),)),
    (("accounting", "reopen"), ("admin",), (("accounting", "manage"),)),
    (("warehouse", "configure"), ("admin", "warehouse_admin"), (("warehouse", "update"),)),
    (("product", "retire"), ("admin", "md"), (("product", "*"), ("color", "*"))),
    (("rnd", "extend_rounds"), ("admin", "manager"), (("rnd", "*"),)),
    (("inspection", "release"), ("admin", "manager"), (("inspection", "decide"), ("md_quality", "decide"))),
    (("marketing", "approve"), ("admin", "manager"), (("marketing", "update"),)),
    (("wms", "approve"), ("admin", "manager", "warehouse_admin"), (("wms", "*"), ("transfer", "*"))),
    (("od_pricing", "unlock"), ("admin",), (("order", "update"),)),
    (("entity", "delete"), ("admin",), (("entity", "*"),)),
]
#: Nilai bawaan kunci `ai.*_roles` bila kosong (sama dengan pembacanya sebelum PR-T2).
_PRT2_AI_FALLBACK = {"ai.enabled_roles": ("admin", "manager", "sales_admin", "finance", "md", "warehouse_admin", "sales"),
                     "ai.margin_roles": ("admin", "manager"), "ai.stock_value_roles": ("admin", "manager", "finance")}


def _prt2_default_pairs(rid: str) -> Dict[str, List[str]]:
    """Pasangan bawaan PR-T2 milik peran bawaan `rid` (sumber daya baru, aksi baru, templat asisten)."""
    from permissions_config import PRT2_ACTIONS, PRT2_RESOURCES
    perms = DEFAULT_PERMISSIONS.get(rid) or {}
    out = {res: list(perms[res]) for res in [*PRT2_RESOURCES, "ai_template"] if perms.get(res)}
    for (res, act), roles in PRT2_ACTIONS.items():
        if rid in roles:
            out.setdefault(res, []).append(act)
    return out


async def migrate_role_gates_to_permissions() -> None:
    """PR-T2 (K-47) — sekali jalan (`permission_settings.migrations_applied` ∋ `prt2:gerbang-peran`): peran yang hari ini
    lolos lewat NAMA peran menerima izin penggantinya, supaya tidak ada yang kehilangan akses saat gerbang nama dicabut.

    Dipanggil sesudah `ensure_permission_ledger` dan sebelum `sync_permission_modules`. Peran bawaan dan peran kustom
    yang SUDAH ADA: baris N → menurut nama (peran atau peran acuan); baris P+N → hanya bila juga memegang P; `ai.view`
    menurut nilai `ai.enabled_roles` yang berlaku; `ai.view_margin`/`ai.view_stock_value` menurut `ai.margin_roles`/
    `ai.stock_value_roles` (nama persis); templat asisten hanya peran bawaan (nama persis) yang memegang `ai.view`;
    `sales_return.treat_cutloss` → admin, manajer, dan isi `returns.cutloss_treatment_roles` (global + per PT).
    Pasangan bawaan PR-T2 peran bawaan dicatat di `defaults_applied` (pencabutan Admin sesudahnya bertahan);
    `custom_roles.levels` dihitung ulang; `pending_defaults` untuk pasangan yang sama dibuang; satu baris jejak audit
    `role_gates_migrated` berisi pasangan yang diberikan. Peran kustom yang dibuat sesudahnya mengikuti tingkat modulnya."""
    record = await db.permission_settings.find_one({"id": "default"}, {"_id": 0})
    if not record or PRT2_MIGRATION_ID in (record.get("migrations_applied") or []):
        return
    from access_modules import levels_of
    from permissions_config import AI_TEMPLATES
    from services.config_resolver import value_of

    matrix: Dict[str, Dict[str, List[str]]] = record.get("matrix") or {}
    customs = {c["id"]: c for c in await db.custom_roles.find({}, {"_id": 0}).to_list(500)}
    targets = [*DEFAULT_PERMISSIONS, *[c for c in customs if c not in DEFAULT_PERMISSIONS]]
    granted: Dict[str, Dict[str, List[str]]] = {}

    def acuan(rid: str) -> str:
        return "" if rid in DEFAULT_PERMISSIONS else ((customs.get(rid) or {}).get("base_role") or "")

    def lolos(rid: str, roles) -> bool:   # = role_registry.role_in
        return rid in roles or (bool(acuan(rid)) and acuan(rid) in roles)

    def memegang(rid: str, alts) -> bool:
        perms = matrix.get(rid) or {}
        return any(bool(perms.get(res)) if act == "*" else act in (perms.get(res) or []) for res, act in alts)

    def beri(rid: str, res: str, act: str) -> None:
        perms = matrix.setdefault(rid, {})
        cur = list(perms.get(res) or [])
        if act not in cur:
            perms[res] = cur + [act]
            granted.setdefault(rid, {}).setdefault(res, []).append(act)

    for res, acts in _prt2_default_pairs("admin").items():   # Admin lolos semua gerbang nama; matriksnya terkunci
        for act in acts:
            beri("admin", res, act)
    for rid in targets:
        for (res, act), roles in PRT2_NAME_GATES.items():
            if lolos(rid, roles):
                beri(rid, res, act)
        for (res, act), roles, alts in PRT2_PERM_NAME_GATES:
            if lolos(rid, roles) and memegang(rid, alts):
                beri(rid, res, act)
    cut = {"admin", "manager", *(await value_of("returns.cutloss_treatment_roles") or [])}
    for eid in await db.business_entities.distinct("id"):
        cut.update(await value_of("returns.cutloss_treatment_roles", {"entity_id": eid}) or [])
    ai = {k: set(await value_of(k) or v) for k, v in _PRT2_AI_FALLBACK.items()}
    for rid in targets:
        if lolos(rid, cut) and memegang(rid, (("sales_return", "*"),)):
            beri(rid, "sales_return", "treat_cutloss")
        if lolos(rid, ai["ai.enabled_roles"]):
            beri(rid, "ai", "view")
        if rid in ai["ai.margin_roles"]:
            beri(rid, "ai", "view_margin")
        if rid in ai["ai.stock_value_roles"]:
            beri(rid, "ai", "view_stock_value")
    for rid in DEFAULT_PERMISSIONS:   # templat: nama persis, hanya peran bawaan yang bisa membuka asisten
        if rid != "admin" and "view" in ((matrix.get(rid) or {}).get("ai") or []):
            for t in AI_TEMPLATES:
                if rid in (t.get("roles") or []):
                    beri(rid, "ai_template", t["id"])

    patch: Dict[str, Any] = {}
    applied = record.get("defaults_applied")
    if applied is not None:   # None = instalasi sebelum L01: sync_permission_modules membuat garis dasar dari bawaan
        for rid in DEFAULT_PERMISSIONS:
            done = applied.setdefault(rid, {})
            for res, acts in [*_prt2_default_pairs(rid).items(), *(granted.get(rid) or {}).items()]:
                cur = list(done.get(res) or [])
                done[res] = cur + [a for a in acts if a not in cur]
        patch["defaults_applied"] = applied
    if granted:
        patch.update({"matrix": matrix, "updated_at": now_iso()})
    update: Dict[str, Any] = {"$addToSet": {"migrations_applied": PRT2_MIGRATION_ID}}
    if patch:
        update["$set"] = patch
    for cid, c in customs.items():
        if cid not in granted:
            continue
        perms = matrix.get(cid) or {}
        pending = {k: [a for a in v if a not in (granted[cid].get(k) or [])]
                   for k, v in (c.get("pending_defaults") or {}).items()}
        await db.custom_roles.update_one({"id": cid}, {"$set": {
            "levels": {k: v["level"] for k, v in levels_of(perms).items()},
            "pending_defaults": {k: v for k, v in pending.items() if v}, "updated_at": now_iso()}})
    await db.permission_settings.update_one({"id": "default"}, update)
    from dependencies import audit
    await audit("Sistem (migrasi PR-T2)", "role_gates_migrated", "permission_settings", "default", granted,
                reason="K-47 — akses yang dulu lewat nama peran kini izin yang terlihat dan bisa dicabut")


async def sync_uom_factors() -> None:
    """Selaraskan master satuan dengan daftar benih (idempotent) — FASE U.

    Dulu fungsi ini hanya menambal `factor_to_base` untuk satuan panjang dan
    menyisipkan `CM`/`INCH` bila hilang. Sekarang ia menjadi **satu jalur
    penyelarasan** untuk seluruh `UOM_SEED_ROWS`:
      * baris benih yang belum ada → dibuat (mis. `KG`, `PANEL`);
      * `aliases` yang belum ada → ditambahkan (inilah yang menyambungkan kata
        satuan di dokumen — `yard`, `kg`, `meter` — ke baris master `YRD`/`KG`/`MTR`);
      * `factor_to_base` yang hilang → diisi fisika benih;
      * `RLL` yang masih ber-`base_type="volume"` → dirapikan ke `count`
        (roll adalah HITUNGAN; `volume` tak dipakai mesin konversi mana pun).
    Nilai yang SUDAH diisi pemilik TIDAK ditimpa (master menang atas benih) —
    kecuali `base_type` `RLL` yang memang salah sejak awal.
    """
    for row in UOM_SEED_ROWS:
        code = row["code"]
        cur = await db.uoms.find_one({"code": code}, {"_id": 0})
        if not cur:
            await db.uoms.insert_one({**row, "status": "active", "created_at": now_iso()})
            continue
        patch: dict = {}
        if not cur.get("aliases"):
            patch["aliases"] = row.get("aliases", [])
        if cur.get("factor_to_base") in (None, 0):
            patch["factor_to_base"] = row.get("factor_to_base", 1.0)
        if code == "RLL" and cur.get("base_type") == "volume":
            patch["base_type"] = "count"
        if row.get("factor_per_document") and not cur.get("factor_per_document"):
            patch["factor_per_document"] = True
        if patch:
            patch["updated_at"] = now_iso()
            await db.uoms.update_one({"code": code}, {"$set": patch})


async def sync_product_uom_examples() -> None:
    """Sub-fase 1.13 — contoh konversi VARIABLE + catch-weight per produk (idempotent, demo)."""
    await db.products.update_one(
        {"id": "prod_batik_mega", "$or": [{"uom_conversions": {"$exists": False}}, {"uom_conversions": []}]},
        {"$set": {"uom_conversions": [{"from_unit": "roll", "to_unit": "yard", "factor": 50}],
                  "updated_at": now_iso()}},
    )
    # Contoh catch-weight: gramasi & lebar agar unit "kg" tersedia (kg/m = 200×1.5/1000 = 0.3).
    await db.products.update_one(
        {"id": "prod_batik_mega", "$or": [{"gramasi": {"$in": [None, 0]}}, {"lebar": {"$in": [None, 0]}}]},
        {"$set": {"gramasi": 200, "lebar": 1.5, "updated_at": now_iso()}},
    )


async def seed_initial_notifications() -> None:
    """Generate notifikasi awal dari kondisi REAL (stok menipis / reservasi)."""
    if await db.notifications.count_documents({}) == 0:
        from services.notification_service import generate_system_notifications
        await generate_system_notifications()


# ─── Fase 0.5: Roll-as-SSOT Inventory Ownership ─────────────────────────────

async def backfill_inventory_owner() -> None:
    """Pastikan balances & movements lama punya owner_entity_id (default entitas utama)."""
    await db.inventory_balances.update_many(
        {"owner_entity_id": {"$exists": False}}, {"$set": {"owner_entity_id": PRIMARY_ENTITY_ID}}
    )
    await db.inventory_balances.update_many(
        {"owner_entity_id": None}, {"$set": {"owner_entity_id": PRIMARY_ENTITY_ID}}
    )
    await db.inventory_movements.update_many(
        {"owner_entity_id": {"$exists": False}}, {"$set": {"owner_entity_id": PRIMARY_ENTITY_ID}}
    )


async def backfill_roll_dye_lot() -> None:
    """P0-4 — pastikan roll lama punya `dye_lot` (default = `lot`), `grade` (default A),
    dan `defects` (default []). Invarian roll lama tetap valid (lot tetap terisi)."""
    await db.inventory_rolls.update_many(
        {"dye_lot": {"$exists": False}}, [{"$set": {"dye_lot": "$lot"}}]
    )
    await db.inventory_rolls.update_many(
        {"$or": [{"dye_lot": None}, {"dye_lot": ""}]}, [{"$set": {"dye_lot": "$lot"}}]
    )
    await db.inventory_rolls.update_many(
        {"grade": {"$exists": False}}, {"$set": {"grade": "A"}}
    )
    await db.inventory_rolls.update_many(
        {"defects": {"$exists": False}}, {"$set": {"defects": []}}
    )
    # P0-5 — default field landed cost untuk roll lama (HPP additive)
    await db.inventory_rolls.update_many(
        {"landed_cost_total": {"$exists": False}}, {"$set": {"landed_cost_total": 0.0}}
    )
    await db.inventory_rolls.update_many(
        {"landed_cost_refs": {"$exists": False}}, {"$set": {"landed_cost_refs": []}}
    )
    await db.inventory_rolls.update_many(
        {"base_unit_cost": {"$exists": False}}, [{"$set": {"base_unit_cost": "$unit_cost"}}]
    )
    # P0-3 — default field Faktur Pajak Masukan untuk vendor_bills lama
    await db.vendor_bills.update_many(
        {"input_faktur_status": {"$exists": False}}, {"$set": {"input_faktur_status": "none"}}
    )


async def ensure_inventory_rolls() -> None:
    """Generate inventory_rolls sintetis dari balances (idempotent — KN_15 §11). KODE perbaikan (pembersihan produksi) —
    hanya mode demo: di produksi koleksi roll yang dikosongkan TIDAK diisi roll sintetis dari saldo."""
    if not _contoh_on():
        return
    from services.roll_service import generate_rolls_from_balances
    await generate_rolls_from_balances(created_by="seed")


async def ensure_config_defaults() -> None:
    """Seed pengaturan default (settings/payment_terms/approval_rules) — Fase 1A, idempotent."""
    from services.config_service import seed_config_defaults
    await seed_config_defaults()
    await _migrate_as01_value_approval()


async def _migrate_as01_value_approval() -> None:
    """AS-01 (2026-09) — sekali jalan: matikan persetujuan NILAI SO bawaan lama (50jt/200jt).

    Hanya menyentuh aturan `sales_order` yang PERSIS sama dengan bawaan lama; aturan yang
    sudah diubah pemilik tidak disentuh. Ditandai di `system_settings` supaya tidak
    mengulang bila pemilik kemudian memasang ambang lagi dengan sengaja.
    """
    marker = {"scope": "__migrations__"}
    done = await db.system_settings.find_one(marker, {"_id": 0, "as01_value_approval": 1})
    if done and done.get("as01_value_approval"):
        return
    legacy = [(0, 50000000, ""), (50000000, 200000000, "manager"), (200000000, None, "admin")]
    rules = await db.approval_rules.find({"doc_type": "sales_order", "entity_id": "all"}, {"_id": 0}).to_list(50)
    sig = sorted((float(r.get("min_amount") or 0), r.get("max_amount"), r.get("required_role") or "") for r in rules)
    if sig == sorted((float(lo), hi, role) for lo, hi, role in legacy):
        await db.approval_rules.delete_many({"doc_type": "sales_order", "entity_id": "all"})
        await db.approval_rules.insert_one({
            "id": new_id("aprule"), "doc_type": "sales_order", "entity_id": "all",
            "min_amount": 0, "max_amount": None, "required_role": "", "sort": 1, "active": True,
            "created_at": now_iso(), "updated_at": now_iso(),
            "note": "AS-01: persetujuan nilai manajer ditiadakan (keputusan pemilik 2026-09)"})
    await db.system_settings.update_one(marker, {"$set": {"as01_value_approval": now_iso()}}, upsert=True)


# ─── EPIC2: Master Kategori Produk + Snapshot SO ─────────────────────────────

CATEGORY_BASE_UNIT = {
    "Batik": "yard", "Tenun": "yard", "Lurik": "yard", "Songket": "yard",
    "Ulos": "yard", "Jumputan": "yard", "Endek": "yard",
}


async def seed_product_categories() -> None:
    """Master kategori produk (EPIC2) — idempotent.

    Bila koleksi kosong, derivasi dari kategori distinct yang sudah dipakai produk
    (free-text historis), plus daftar baku 7 kategori kain Nusantara. base_unit
    diambil dari produk perwakilan; sort_order mengikuti urutan stabil.
    """
    if await db.product_categories.count_documents({}) > 0:
        return
    distinct = [c for c in await db.products.distinct("category") if c]
    names = sorted(set(distinct) | set(CATEGORY_BASE_UNIT.keys()))
    docs = []
    for idx, name in enumerate(names):
        rep = await db.products.find_one({"category": name}, {"_id": 0, "base_unit": 1})
        base_unit = (rep or {}).get("base_unit") or CATEGORY_BASE_UNIT.get(name, "yard")
        docs.append({
            "id": new_id("cat"),
            "code": name.upper()[:24],
            "name": name,
            "base_unit": base_unit,
            "description": f"Kategori kain {name}",
            "sort_order": idx,
            "status": "active",
            "created_at": now_iso(),
            "updated_at": now_iso(),
        })
    if docs:
        await db.product_categories.insert_many(docs)


async def migrate_kode_produk_master_2026_12_22() -> None:
    """KODE (spec kode produk baru §5.1, P-1) — sekali jalan (ditandai di `migrations`): isi kode PT (`kode_produk`) dari
    nama — "Kanda" → KF, "Sukacita" → ST, "Cipta Sandang" → CS — dan kode kategori (`kode2`) WOVEN → WV, KNITTING → KN,
    PRINTING → PR. Hanya mengisi yang masih kosong; kategori lain dibiarkan kosong (diisi admin). Nama PT yang ragu
    (cocok ke beberapa PT) dilewati dan dicatat di dokumen migrasi."""
    from services import kode_produk_service as _kode
    flag = _kode.MIGRASI_ID
    if await db.migrations.find_one({"id": flag}):
        return
    hasil = await _kode.isi_awal_master()
    await db.migrations.insert_one({"id": flag, "applied_at": now_iso(), **hasil})
    if hasil["ragu"]:
        import logging
        logging.getLogger("bootstrap").warning("[KODE] kode singkat tidak diisi otomatis (ragu): %s", hasil["ragu"])


async def migrate_kode_singkat_pemasok_grup_2026_12_22() -> None:
    """KODE P-10 — SETIAP start, sebelum `sync_group_entity_suppliers` (idempoten; menulis hanya bila perlu): indeks unik
    lama `suppliers.uq_kode_singkat` dibuang, salinan pemasok grup yang kosong ikut kode identitasnya, klaim kode singkat
    per identitas (`klaim_kode_pemasok`) dibuat/dibersihkan. Jalan pertama dicatat di `migrations`; kasus ragu (satu
    identitas berkode beda-beda, satu kode dipakai beberapa identitas) dicatat di log, tidak diubah."""
    from services import kode_produk_service as _kode
    hasil = await _kode.migrasi_kode_pemasok_grup()
    if not await db.migrations.find_one({"id": _kode.MIGRASI_GRUP_ID}, {"_id": 1}):
        await db.migrations.insert_one({"id": _kode.MIGRASI_GRUP_ID, "applied_at": now_iso(), **hasil})
    if hasil["ragu"]:
        import logging
        logging.getLogger("bootstrap").warning("[KODE] kode singkat pemasok (ragu, tidak diubah): %s", hasil["ragu"])


async def lapor_artikel_kode_pendek() -> None:
    """VP-2 — SETIAP start: penanda `migrations` disamakan dengan isinya, dan keadaannya ditulis di log supaya orang yang akan memasang
    versi lama tahu semua artikel itu harus dikembalikan dulu."""
    from services import varian_pemasok_service as vps
    n = await vps.tandai_keadaan()
    if n:
        import logging
        logging.getLogger("bootstrap").warning("[varian pemasok] %s artikel berkode pendek di basis data ini. %s", n, vps.KEMBALI_KE_VERSI_LAMA)


async def backfill_incentive_rate_key() -> None:
    """KA-2 — isi `rate_key` tarif insentif lama (`kategori:<kategori>`) — idempotent; harus jalan sebelum indeks wajib."""
    from services.commission_rules import rate_key
    async for r in db.incentive_rates.find({"$or": [{"rate_key": {"$exists": False}}, {"rate_key": ""},
                                                    {"rate_key": None}]}, {"_id": 0}):
        await db.incentive_rates.update_one({"id": r["id"]}, {"$set": {"rate_key": rate_key(r)}})


def _baris(order: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Baris pesanan yang berbentuk objek (data luar kadang memuat isi lain; satu baris rusak tidak menghentikan proses awal)."""
    items = order.get("items")
    return [it for it in items if isinstance(it, dict)] if isinstance(items, list) else []


async def backfill_so_line_category() -> None:
    """Backfill snapshot kategori (+base_unit/base_quantity) ke SO line — idempotent.

    Order historis (mis. hasil seed) belum punya `category` per item. Isi dari
    produk terkait. Hanya menyentuh order yang punya minimal satu line tanpa
    `category` agar aman dijalankan berulang.

    G5-D — satuan dasar dan jumlah dasar diambil dari barangnya sendiri. Dulu hanya 2.000 barang pertama yang dikenal
    dan sisanya ditulis `yard` tanpa kategori, termasuk barang kiloan. Barang yang tidak ada di master tidak ditulis.
    """
    from services.muat_data import per_kelompok, produk_untuk
    from services.uom_service import load_fixed_factors, to_base
    faktor = await load_fixed_factors()
    kurang = {"items": {"$elemMatch": {"category": {"$exists": False}}}}
    async for kelompok in per_kelompok(db.sales_orders.find(kurang, {"_id": 0, "id": 1, "items": 1}), 500):
        products = await produk_untuk(it.get("product_id") for o in kelompok for it in _baris(o))
        for order in kelompok:
            items = order.get("items") or []
            changed = False
            for it in _baris(order):
                prod = products.get(it.get("product_id"))
                if "category" in it or not prod:   # G5-D — barang tak dikenal dibiarkan kosong, tidak ditebak
                    continue
                it["category"] = prod.get("category", "")
                satuan = it.setdefault("base_unit", prod.get("base_unit", "yard"))
                if "base_quantity" not in it:
                    try:
                        it["base_quantity"] = to_base(prod, float(it.get("quantity") or 0), it.get("unit") or satuan, faktor)
                    except Exception as exc:  # noqa: BLE001 — satuan tanpa faktor: dibiarkan kosong (pembaca memakai `quantity`)
                        print(f"[bootstrap] jumlah dasar pesanan {order['id']} dilewati: {exc}")
                changed = True
            if changed:
                await db.sales_orders.update_one({"id": order["id"]}, {"$set": {"items": items}})


# Rasio HPP per kategori (proxy biaya bila harga_pokok belum diisi). Margin realistis.
_HPP_RATIO = {"Batik": 0.66, "Tenun": 0.70, "Lurik": 0.62, "Songket": 0.72,
              "Ulos": 0.68, "Jumputan": 0.60, "Endek": 0.69}


async def backfill_costing_data() -> None:
    """EPIC3A — pastikan ada data cost untuk WAC (idempotent).

    1) products.harga_pokok kosong → isi = price × rasio kategori (proxy HPP).
    2) inventory_rolls **yang BELUM PERNAH dinilai** (`base_unit_cost` & `unit_cost`
       sama-sama tidak ada / null) → isi dari products.harga_pokok;
       unit_cost = base_unit_cost + landed_cost_total (default 0).

    INV-GL-DRIFT (akar masalah CV Kanda Suka, ditutup 2026-06)
    ---------------------------------------------------------
    Versi lama menganggap `base_unit_cost == 0` sebagai "belum terisi" dan MENGISINYA
    dari harga pokok produk pada SETIAP kali backend hidup. Nol yang SENGAJA — roll
    retur pelanggan berkondisi `damaged`, roll yang sudah dihapus-buku (`writeoff`),
    atau roll yang dinilai ulang oleh retur antar-PT — karena itu dihidupkan kembali
    menjadi Rp 90.000/unit **tanpa satu pun jurnal 1-1300**. Itulah selisih
    Rp 900.000 di buku Kanda: bukan transaksi yang lupa dijurnal, melainkan migrasi
    startup yang menaikkan nilai persediaan diam-diam. Karena tidak ada galat dan
    tidak ada layar merah, ia bertahan berbulan-bulan dan setiap true-up hanya
    menutupinya sampai backend hidup lagi.

    Sekarang yang dianggap "belum pernah dinilai" hanya field yang MEMANG TIDAK ADA
    (atau null), dan roll yang nilainya keputusan orang (`cost_basis`, `writeoff_*`,
    kondisi `damaged`) tidak pernah disentuh.
    """
    belum_dinilai = {
        "$and": [
            {"$or": [{"base_unit_cost": None}, {"base_unit_cost": {"$exists": False}}]},
            {"$or": [{"unit_cost": None}, {"unit_cost": {"$exists": False}}]},
            # Nilai yang merupakan KEPUTUSAN (dihapus-buku, retur cacat, revaluasi
            # antar-PT) bukan "data cost yang hilang" — jangan pernah ditimpa.
            {"cost_basis": {"$exists": False}},
            {"writeoff_je_id": {"$exists": False}},
            {"condition": {"$ne": "damaged"}},
        ]
    }
    from services.muat_data import per_kelompok, produk_untuk
    contoh = _contoh_on()

    def _hpp(p: Dict[str, Any]) -> float:
        hpp = float(p.get("harga_pokok") or 0)
        if hpp <= 0 and contoh:
            # S#096 — proxy HANYA untuk roll demo yang lahir tanpa PO; TIDAK lagi ditulis ke
            # products.harga_pokok (HPP produk harus datang dari PO/penerimaan nyata). G5-D — di luar mode contoh roll
            # tanpa biaya dibiarkan tanpa biaya, tidak diisi taksiran dari harga jual.
            hpp = round(float(p.get("price", 0) or 0) * _HPP_RATIO.get(p.get("category"), 0.66), -2)  # bulat ratusan
        return hpp

    cursor = db.inventory_rolls.find(
        belum_dinilai, {"_id": 0, "id": 1, "product_id": 1, "landed_cost_total": 1,
                        "roll_no": 1, "unit_cost": 1, "base_unit_cost": 1,
                        "length_remaining": 1, "owner_entity_id": 1})
    async for kelompok in per_kelompok(cursor):
        prods = await produk_untuk((r.get("product_id") for r in kelompok), ("harga_pokok", "price", "category"))
        for r in kelompok:
            base = round(_hpp(prods.get(r.get("product_id")) or {}), 4)
            if base <= 0:
                continue
            landed = float(r.get("landed_cost_total") or 0)
            await roll_cost_history.record(
                r, round(base + landed, 4), "startup_backfill", actor="sistem (migrasi startup)",
                note="roll belum pernah dinilai — HPP diisi dari harga pokok produk")
            await db.inventory_rolls.update_one(
                {"id": r["id"]},
                {"$set": {"base_unit_cost": base, "unit_cost": round(base + landed, 4),
                          "cost_basis": "proxy_demo",   # transparan: bukan biaya PO nyata
                          "cost_backfilled_at": now_iso()}})


# Rate insentif default per kategori (Rp per meter) — EPIC4.
_INCENTIVE_DEFAULT = {"Batik": 3000, "Tenun": 3500, "Lurik": 2000, "Songket": 6000,
                      "Ulos": 4500, "Jumputan": 2500, "Endek": 4000}


async def backfill_so_line_cost() -> None:
    """P2-3 — snapshot `unit_cost` (cost-at-sale) ke SO line yang belum punya. Idempotent.

    Cost-at-sale membuat margin insentif STABIL walau WAC/stok berubah kemudian.
    Prioritas: WAC saat ini (per entitas) → products.harga_pokok.
    """
    from services import costing_service
    from services.muat_data import per_kelompok, produk_untuk
    kurang = {"items": {"$elemMatch": {"unit_cost": {"$exists": False}}}}
    async for kelompok in per_kelompok(db.sales_orders.find(
            kurang, {"_id": 0, "id": 1, "items": 1, "entity_id": 1}), 500):
        products = await produk_untuk(it.get("product_id") for o in kelompok for it in _baris(o))
        per_pt: Dict[Any, set] = {}
        for o in kelompok:
            per_pt.setdefault(o.get("entity_id"), set()).update(
                it.get("product_id") for it in _baris(o) if "unit_cost" not in it and it.get("product_id") in products)
        wac = {ent: await costing_service.wac_for_products([products[p] for p in sorted(pids)], entity_id=ent)
               for ent, pids in per_pt.items()}
        for order in kelompok:
            items = order.get("items") or []
            changed = False
            for it in _baris(order):
                prod = products.get(it.get("product_id"))
                if "unit_cost" in it or not prod:   # G5-D — barang tak dikenal tidak diberi biaya 0
                    continue
                c = float((wac[order.get("entity_id")].get(prod["id"]) or {}).get("wac") or 0)
                it["unit_cost"] = round(c if c > 0 else float(prod.get("harga_pokok") or 0), 2)
                changed = True
            if changed:
                await db.sales_orders.update_one({"id": order["id"]}, {"$set": {"items": items}})


async def backfill_so_line_commission_rule(kelompok: int = 200) -> None:
    """KA-4 — potret aturan komisi (`commission_rule`, sumber "isi_awal") ke baris pesanan lama. Idempotent.

    Aturan saat itu = aturan hari ini, jadi komisi pesanan lama tidak berubah. Hanya pesanan yang punya minimal satu
    baris tanpa potret; hanya baris tanpa potret yang ditulis (`items.<i>.commission_rule`). Kategori baris =
    `commission_rules.kategori_baris` (kategori baris kosong tetap kosong = tanpa tarif kategori, seperti mesin lama).

    Tahan galat (tinjauan akhir M2): pesanan diproses per kelompok `kelompok` — produk dan artikel satu kelompok dimuat
    dengan SATU kueri masing-masing (di-cache); indeks tarif & aturan PT di-cache per PT. Satu pesanan / tarif / PT yang
    rusak hanya dicatat (peringatan log, nomor pesanan) dan dilewati — proses awal aplikasi tidak gagal; pesanan itu
    dicoba lagi saat aplikasi menyala berikutnya.
    """
    import logging
    from core_utils import now_iso
    from services import commission_rules as cr
    log = logging.getLogger("bootstrap")
    produk: Dict[str, Dict[str, Any]] = {}
    artikel: Dict[str, Optional[Dict[str, Any]]] = {}
    per_pt: Dict[Any, Any] = {}            # PT → (indeks, aturan PT) atau galat pemuatnya
    hitung = {"pesanan": 0, "dilewati": 0}

    async def _aturan_pt(ent: Any) -> Any:
        if ent not in per_pt:
            try:
                per_pt[ent] = (await cr.muat_indeks_tarif(ent), await cr.aturan_pt(ent))
            except Exception as exc:  # noqa: BLE001 — satu PT rusak tidak menghentikan proses awal
                log.warning("[KA-4] potret komisi PT %s dilewati: %s", ent, exc)
                per_pt[ent] = exc
        return per_pt[ent]

    def _belum(order: Dict[str, Any]) -> List[Any]:
        items = order.get("items")
        return [(i, it) for i, it in enumerate(items if isinstance(items, list) else [])
                if isinstance(it, dict) and not it.get("commission_rule")]   # baris bukan objek dilewati

    async def _proses(orders: List[Dict[str, Any]]) -> None:
        try:   # satu kueri produk + satu kueri artikel per kelompok (bukan per pesanan)
            baru = sorted({it.get("product_id") for o in orders for _, it in _belum(o)
                           if isinstance(it.get("product_id"), str) and it.get("product_id")} - set(produk))
            if baru:
                for p in await db.products.find({"id": {"$in": baru}}, {"_id": 0, "id": 1, "template_id": 1,
                                                                        "category": 1}).to_list(None):
                    produk[p["id"]] = p
                for pid in baru:
                    produk.setdefault(pid, {})
            tpl_baru = sorted({(produk.get(pid) or {}).get("template_id") or "" for pid in baru} - {""} - set(artikel))
            if tpl_baru:
                artikel.update(await cr._muat_artikel(tpl_baru))
                for t in tpl_baru:
                    artikel.setdefault(t, None)
        except Exception as exc:  # noqa: BLE001 — kelompok ini dicoba lagi saat aplikasi menyala berikutnya
            hitung["dilewati"] += len(orders)
            log.warning("[KA-4] potret komisi %d pesanan dilewati (produk/artikel gagal dimuat): %s", len(orders), exc)
            return
        for order in orders:
            try:
                todo = _belum(order)
                if not todo:
                    continue
                aturan = await _aturan_pt(order.get("entity_id"))
                if isinstance(aturan, Exception):
                    hitung["dilewati"] += 1
                    continue
                indeks, pt = aturan
                waktu = now_iso()
                ubah = {}
                for i, it in todo:
                    prod = (produk.get(it.get("product_id")) if isinstance(it.get("product_id"), str) else None) or {}
                    tpl = prod.get("template_id") or ""
                    tarif = cr.pilih_tarif(indeks, product_id=it.get("product_id") or "", template_id=tpl,
                                           category=cr.kategori_baris(it, prod))
                    ubah[f"items.{i}.commission_rule"] = cr.potret(tarif, pt, artikel=cr._artikel_ringkas(artikel.get(tpl)),
                                                                   sumber="isi_awal", waktu=waktu)
                await db.sales_orders.update_one({"id": order["id"]}, {"$set": ubah})
                hitung["pesanan"] += 1
            except Exception as exc:  # noqa: BLE001 — satu pesanan rusak tidak menghentikan proses awal
                hitung["dilewati"] += 1
                log.warning("[KA-4] potret komisi pesanan %s dilewati: %s", order.get("number") or order.get("id"), exc)

    antre: List[Dict[str, Any]] = []
    async for order in db.sales_orders.find({"items": {"$elemMatch": {"commission_rule": {"$exists": False}}}},
                                            {"_id": 0, "id": 1, "number": 1, "items": 1, "entity_id": 1}):
        antre.append(order)
        if len(antre) >= kelompok:
            await _proses(antre)
            antre = []
    if antre:
        await _proses(antre)
    if hitung["pesanan"] or hitung["dilewati"]:
        log.info("[KA-4] potret komisi isi awal: %d pesanan ditulis, %d dilewati", hitung["pesanan"], hitung["dilewati"])


async def _sekali(kode: str, fungsi: Any) -> None:
    """Pengisian data lama yang cukup berjalan sekali per basis data, bertanda di `migrations` (G5-D). Dulu diulang setiap
    aplikasi dinyalakan: makin lama makin lambat, dan dokumen yang masuk belakangan ikut ditulisi tebakan."""
    if await db.migrations.find_one({"id": kode}, {"_id": 1}):
        return
    await fungsi()
    await db.migrations.insert_one({"id": kode, "applied_at": now_iso()})


async def isi_ulang_jurnal() -> None:
    """Jaring jurnal saat aplikasi menyala: dokumen yang tersimpan tetapi jurnalnya belum sempat terbit.

    Yang diperiksa hanya dokumen yang dibuat sejak pemeriksaan sebelumnya (dikurangi 7 hari); pertama kali semuanya.
    Dokumen yang gagal atau bulannya terkunci tidak pernah tertinggal: ia ditandai, tampil di Posting Gagal, dan dicoba lagi
    tiap menyala. Bila ada yang gagal tanpa tempat di panel itu, batasnya tidak dimajukan. `diperiksa_sejak` = nama baru
    batas itu: basis data dari versi sebelumnya (`sejak`, maju tanpa memperhatikan yang gagal) diperiksa penuh sekali lagi.
    Pesanan tanpa surat jalan (riwayat bawaan dari luar) tidak dijurnal di sini karena nilainya sudah ada di saldo awal —
    kecuali benih data contoh pada start pertama. Isi ulang seluruh dokumen tetap ada di Jurnal & Buku Besar."""
    import logging
    from datetime import datetime, timedelta, timezone
    from services import gl_service
    log = logging.getLogger("bootstrap")
    kini = datetime.now(timezone.utc)
    lalu = await db.migrations.find_one({"id": "gl_isi_ulang"}, {"_id": 0}) or {}
    try:   # F-02 (audit 2026-09-02) — isi ulang TIDAK boleh mematikan startup (periode tertutup dsb).
        hasil = await gl_service.backfill_journals(sejak=lalu.get("diperiksa_sejak", ""), tanpa_surat_jalan=not lalu and _contoh_on())
        if hasil.get("skipped_closed") or hasil.get("errors"):
            log.warning("[gl] backfill: %d dokumen dilewati (periode tertutup), %d error",
                        len(hasil.get("skipped_closed") or []), len(hasil.get("errors") or []))
        maju = {} if hasil["tanpa_tempat"] else {"diperiksa_sejak": (kini - timedelta(days=7)).isoformat()}
        await db.migrations.update_one({"id": "gl_isi_ulang"}, {"$set": {**maju, "applied_at": kini.isoformat()}}, upsert=True)
    except Exception as exc:  # noqa: BLE001
        log.error("[gl] backfill_journals gagal: %s", exc)


async def backfill_ar_cash_postings() -> None:
    """P0-1 — pastikan tiap AR receipt (posted, kas baru>0) punya cash_transaction in.

    Idempotent: lewati bila sudah ada cash_transaction ref_type=ar_receipt utk receipt.
    Routing: tunai→kas_kecil(entitas), transfer/giro/qris→kas_besar(bank gabungan).
    """
    # PM-T3 — `ar_receipt_service._cash_routing` dihapus (kwitansi baru: jenis kas dari rekening penerimanya). Kwitansi
    # lama tanpa kas (sebelum P0-1) tetap memakai jenis dari cara bayar seperti dulu; rekeningnya diisi lewat
    # `scripts/backfill_receipt_accounts.py` (H3).
    from services.payment_method_service import is_cash
    from services.muat_data import per_kelompok
    belum: List[Dict[str, Any]] = []   # G5-D — kas dicocokkan per kelompok (dulu 5.000 kwitansi pertama, satu kueri tiap kwitansi)
    async for kelompok in per_kelompok(db.ar_receipts.find(
            # PM-T4 — kwitansi titipan tunai sales SENGAJA tanpa kas sampai setorannya diterima
            {"status": {"$ne": "void"}, "amount": {"$gt": 0.01}, "cash_holding_id": {"$in": [None, ""]}},
            {"_id": 0, "id": 1, "number": 1, "amount": 1, "method": 1, "entity_id": 1, "customer_name": 1, "receipt_date": 1})):
        ada = {c["ref_id"] async for c in db.cash_transactions.find(
            {"ref_type": "ar_receipt", "ref_id": {"$in": [r["id"] for r in kelompok]}, "status": {"$ne": "void"}},
            {"_id": 0, "ref_id": 1})}
        belum += [r for r in kelompok if r["id"] not in ada]
    for r in belum:
        amt = round(float(r.get("amount", 0) or 0), 2)
        cash_type = "kas_kecil" if await is_cash(r.get("entity_id") or "", r.get("method", "")) else "kas_besar"
        # FASE E-7 (E7.4) — backfill ikut aturan baru: kas selalu milik satu badan usaha.
        entity_id = r.get("entity_id") or DEFAULT_ENTITY_ID
        if entity_id in ("all", "", None):
            entity_id = DEFAULT_ENTITY_ID
        # FASE E-1 (E1.7) — nomor kas per badan usaha (kas grup "all" tetap deret bersama).
        number = await next_doc_number("cash_transactions", "number", "CASH-",
                                       entity_id=(None if entity_id == "all" else entity_id))
        await db.cash_transactions.insert_one({
            "id": new_id("cash"), "number": number, "cash_type": cash_type,
            "direction": "in", "amount": amt, "category": "penagihan",
            "description": f"Penerimaan {r.get('number')} — {r.get('customer_name', '')}",
            "entity_id": entity_id, "ref_type": "ar_receipt", "ref_id": r["id"],
            "txn_date": r.get("receipt_date") or now_iso(), "status": "posted",
            "created_by": "system-backfill", "created_at": now_iso(), "updated_at": now_iso(),
        })


async def backfill_epic6_pr_po_links() -> None:
    """EPIC6 — link PR→PO (`purchase_requisitions.po_id`) untuk PR yang belum ter-link.

    Idempotent + KONSERVATIF: cocokkan PR↔PO pada (entity_id, supplier, warehouse) DAN
    overlap product_id; pilih PO dgn overlap terbaik yang BELUM diklaim PR lain (1:1).
    Hanya set po_id/po_number (tidak mengubah status PR) agar tanpa efek samping.
    Memungkinkan rantai PR→PO→GRN tampil di Document Hub (EPIC6).
    """
    claimed = set()
    async for pr in db.purchase_requisitions.find({"po_id": {"$nin": ["", None]}}, {"_id": 0, "po_id": 1}):
        if pr.get("po_id"):
            claimed.add(pr["po_id"])
    unlinked = await db.purchase_requisitions.find(
        {"$or": [{"po_id": {"$in": ["", None]}}, {"po_id": {"$exists": False}}]}, {"_id": 0}
    ).to_list(None)
    if not unlinked:
        return
    # G5-D — hanya PO badan usaha & gudang yang dipunyai PR tanpa tautan, dan hanya kolom yang dibandingkan
    pos = await db.purchase_orders.find(
        {"entity_id": {"$in": list({pr.get("entity_id") for pr in unlinked})},
         "warehouse_id": {"$in": list({pr.get("warehouse_id") for pr in unlinked})}},
        {"_id": 0, "id": 1, "po_number": 1, "entity_id": 1, "supplier_id": 1, "warehouse_id": 1, "items.product_id": 1},
    ).sort("created_at", 1).to_list(None)
    for pr in unlinked:
        pr_prods = {i.get("product_id") for i in pr.get("items", []) if i.get("product_id")}
        sup = pr.get("preferred_supplier_id")
        best, best_overlap = None, 0
        for po in pos:
            if po["id"] in claimed:
                continue
            if po.get("entity_id") != pr.get("entity_id"):
                continue
            if sup and po.get("supplier_id") != sup:
                continue
            if po.get("warehouse_id") != pr.get("warehouse_id"):
                continue
            po_prods = {i.get("product_id") for i in po.get("items", []) if i.get("product_id")}
            overlap = len(pr_prods & po_prods)
            if overlap > best_overlap:
                best_overlap, best = overlap, po
        if best and best_overlap > 0:
            await db.purchase_requisitions.update_one(
                {"id": pr["id"]},
                {"$set": {"po_id": best["id"], "po_number": best.get("po_number"), "updated_at": now_iso()}},
            )
            claimed.add(best["id"])



async def seed_incentive_rates() -> None:
    """EPIC4 — rate insentif default (entity 'all' × kategori). Idempotent."""
    if await db.incentive_rates.count_documents({}) > 0:
        return
    cats = [c for c in await db.products.distinct("category") if c]
    docs = []
    for cat in sorted(set(cats) | set(_INCENTIVE_DEFAULT)):
        docs.append({
            "id": new_id("irate"), "entity_id": "all", "category": cat, "rate_key": f"kategori:{cat}",
            "incentive_unit": "yard", "per_unit_amount": float(_INCENTIVE_DEFAULT.get(cat, 2500)),
            "discount_threshold_type": "pct", "discount_threshold": 10.0,
            "discount_mechanic": "tier_factor", "discount_factor": 0.5,
            "discount_potong_rp": 0.0, "margin_cap_pct": 50.0,
            "status": "active", "created_at": now_iso(), "updated_at": now_iso(),
        })
    if docs:
        await db.incentive_rates.insert_many(docs)




# ─── Fase 3: Procurement (Supplier Master + Pengelolaan Kas) ─────────────────

async def seed_procurement() -> None:
    """Seed master supplier + contoh transaksi kas (idempotent). Backfill PO.supplier_id. KODE perbaikan (pembersihan
    produksi) — pemasok, transaksi kas (→ jurnal saat backfill), dan PR CONTOH hanya mode demo (`_contoh_on`)."""
    if _contoh_on() and await db.suppliers.count_documents({}) == 0:
        base = [
            {"name": "Cirebon Craft", "npwp": "21.111.222.3-401.000", "pic_name": "Pak Wahyu",
             "phone": "081234500001", "city": "Cirebon", "goods_type": "Batik & Kain Cap", "entity_id": "ent_ksc"},
            {"name": "NTT Weaving Co", "npwp": "22.222.333.4-402.000", "pic_name": "Ibu Agnes",
             "phone": "082345600002", "city": "Kupang", "goods_type": "Tenun Ikat", "entity_id": "ent_ksc"},
            {"name": "Solo Weave", "npwp": "23.333.444.5-403.000", "pic_name": "Pak Joko",
             "phone": "085012300003", "city": "Solo", "goods_type": "Lurik & Benang", "entity_id": "ent_ksc"},
            {"name": "Palembang Silk House", "npwp": "24.444.555.6-404.000", "pic_name": "Ibu Sri",
             "phone": "081299900004", "city": "Palembang", "goods_type": "Songket & Benang Emas", "entity_id": "ent_ksc"},
            {"name": "Toba Craft", "npwp": "", "pic_name": "Pak Sahat",
             "phone": "081377700005", "city": "Medan", "goods_type": "Ulos", "entity_id": "ent_kanda"},
        ]
        docs = []
        for i, s in enumerate(base, start=1):
            docs.append({
                "id": new_id("sup"), "code": f"SUP-{i:05d}", "name": s["name"],
                "npwp": s["npwp"], "pic_name": s["pic_name"], "phone": s["phone"],
                "email": "", "address": "", "city": s["city"], "goods_type": s["goods_type"],
                "payment_term_code": "NET30", "entity_id": s["entity_id"], "notes": "",
                "status": "active", "created_by": "seed",
                "created_at": now_iso(), "updated_at": now_iso(),
            })
        await db.suppliers.insert_many(docs)

    # Backfill purchase_orders.supplier_id by name match (idempotent)
    sup_by_name = {s["name"]: s["id"] for s in await db.suppliers.find({}, {"_id": 0, "id": 1, "name": 1}).to_list(500)}
    async for po in db.purchase_orders.find({"$or": [{"supplier_id": {"$exists": False}}, {"supplier_id": ""}]}, {"_id": 0, "id": 1, "supplier_name": 1}):
        sid = sup_by_name.get(po.get("supplier_name", ""))
        if sid:
            await db.purchase_orders.update_one({"id": po["id"]}, {"$set": {"supplier_id": sid}})

    if _contoh_on() and await db.cash_transactions.count_documents({}) == 0:   # kas CONTOH ("Setoran modal awal" …)
        examples = [
            {"cash_type": "kas_besar", "direction": "in",  "amount": 100000000, "category": "modal",
             "description": "Setoran modal awal (rekening bank badan usaha)", "entity_id": "ent_ksc"},
            {"cash_type": "kas_kecil", "direction": "in",  "amount": 10000000,  "category": "transfer",
             "description": "Top-up kas kecil PT Kain Suka Cita", "entity_id": "ent_ksc"},
            {"cash_type": "kas_kecil", "direction": "out", "amount": 1500000,   "category": "operasional",
             "description": "Biaya operasional gudang", "entity_id": "ent_ksc"},
            {"cash_type": "kas_kecil", "direction": "out", "amount": 750000,    "category": "pembelian",
             "description": "Pembelian bahan printing", "entity_id": "ent_ksc"},
            {"cash_type": "kas_kecil", "direction": "in",  "amount": 5000000,   "category": "transfer",
             "description": "Top-up kas kecil CV Kanda Suka", "entity_id": "ent_kanda"},
        ]
        docs = []
        for i, e in enumerate(examples, start=1):
            docs.append({
                "id": new_id("cash"), "number": f"CASH-{i:05d}", **e,
                "ref_type": "manual", "ref_id": "", "txn_date": now_iso(),
                "status": "posted", "created_by": "seed",
                "created_at": now_iso(), "updated_at": now_iso(),
            })
        await db.cash_transactions.insert_many(docs)

    # G1-I (X1-12) — titik/jumlah pesan bawaan tidak lagi ditulis ke barang di sini: dibaca dari pengaturan PT
    # (`services/titik_pesan.py`), supaya barang BS kiloan dan barang impor tidak ikut disarankan dibeli.

    # Depth #2a — contoh Purchase Requisition (idempotent) — hanya mode demo (memakai varian sungguhan di produksi)
    if _contoh_on() and await db.purchase_requisitions.count_documents({}) == 0:
        prods = await db.products.find({"status": "active"}, {"_id": 0}).sort("sku", 1).to_list(5)
        wh = await db.warehouses.find_one({}, {"_id": 0, "id": 1, "name": 1})
        sup = await db.suppliers.find_one({}, {"_id": 0, "id": 1, "name": 1})
        if prods and wh:
            now = now_iso()
            def _mk(num, items, status, total, source="manual", appr=False):
                return {
                    "id": new_id("pr"), "number": num, "entity_id": "ent_ksc",
                    "warehouse_id": wh["id"], "warehouse_name": wh["name"],
                    "items": items, "total_est_amount": round(total, 2),
                    "source": source, "source_ref_id": "",
                    "preferred_supplier_id": (sup or {}).get("id", ""),
                    "preferred_supplier_name": (sup or {}).get("name", ""),
                    "reason": "Restock kebutuhan produksi", "needed_by_date": "",
                    "notes": "Contoh seed", "status": status,
                    "approval_required": appr,
                    "required_approval_role": "manager" if appr else None,
                    "approval_status": "approved" if status == "approved" else ("pending" if status == "pending_approval" else "not_submitted"),
                    "po_id": "", "po_number": "",
                    "created_by": "seed",
                    "approved_by": "seed (auto)" if status == "approved" else None,
                    "approved_at": now if status == "approved" else None,
                    "rejected_by": None, "rejected_at": None, "reject_reason": None,
                    "created_at": now, "updated_at": now,
                }
            def _items(plist):
                out = []
                tot = 0.0
                for p in plist:
                    price = float(p.get("harga_pokok", 0) or p.get("price", 0) or 0)
                    qty = 500.0
                    sub = round(price * qty, 2)
                    tot += sub
                    out.append({"product_id": p["id"], "sku": p.get("sku", ""),
                                "product_name": p.get("name", ""), "description": p.get("name", ""),
                                "quantity": qty, "unit": p.get("base_unit", "yard"),
                                "est_price": price, "subtotal": sub, "note": ""})
                return out, round(tot, 2)
            it1, t1 = _items(prods[:2])
            it2, t2 = _items(prods[2:4] if len(prods) >= 4 else prods[:1])
            await db.purchase_requisitions.insert_many([
                _mk("PR-00001", it1, "approved", t1, source="reorder", appr=False),
                _mk("PR-00002", it2, "pending_approval", t2, source="manual", appr=True),
            ])



# ─── FASE H0: HRD Foundation (Employee Master + Org Units + HR Settings) ─────

# Struktur org baku per entitas: (dept_key, dept_name, [(pos_key, pos_name)...])
HR_DEPARTMENTS = [
    ("manajemen", "Manajemen", [("direktur", "Direktur"), ("manajer", "Manajer")]),
    ("penjualan", "Penjualan", [("sales_exec", "Sales Executive"), ("sales_spv", "Sales Supervisor")]),
    ("gudang", "Gudang & Operasional", [("staf_gudang", "Staf Gudang"), ("kepala_gudang", "Kepala Gudang")]),
    ("keuangan", "Keuangan & Admin", [("staf_admin", "Staf Admin"), ("akunting", "Akunting")]),
]
# Pemetaan role akun login → (dept_key, pos_key) untuk backfill karyawan.
ROLE_TO_ORG = {
    "admin": ("manajemen", "direktur"),
    "manager": ("manajemen", "manajer"),
    "sales": ("penjualan", "sales_exec"),
    "warehouse": ("gudang", "staf_gudang"),
    # Latihan Keuangan 17 Nov — dulu peran di luar daftar ini jatuh ke "Manajemen › Manajer" (akun Finance tercatat
    # sebagai Manajer). Kini Finance & Admin Sales ke departemen Keuangan & Admin; peran lain TANPA jabatan (HR mengisi).
    "finance": ("keuangan", "akunting"),
    "sales_admin": ("keuangan", "staf_admin"),
}
_HR_DEFAULT_SALARY = {"admin": 15000000, "manager": 12000000, "sales": 6000000, "warehouse": 4500000}


async def seed_hr_foundation() -> None:
    """FASE H0 — seed config HR + struktur org per entitas + backfill karyawan (idempotent)."""
    from services.hr_service import DEFAULT_HR_SETTINGS

    # 1) Config HR/Payroll (system_settings scope='hr')
    if not await db.system_settings.find_one({"scope": "hr"}):
        await db.system_settings.insert_one({
            "id": new_id("set"), "scope": "hr",
            **{k: v for k, v in DEFAULT_HR_SETTINGS.items()},
            "created_at": now_iso(), "updated_at": now_iso(),
        })

    # 2) Org units per entitas (idempotent per entitas: hanya bila entitas belum punya unit)
    entities = await db.business_entities.find(
        {"status": "active"}, {"_id": 0, "id": 1}).to_list(50)
    for ent in entities:
        eid = ent["id"]
        if await db.hr_org_units.count_documents({"entity_id": eid}):
            continue
        units = []
        for di, (dkey, dname, positions) in enumerate(HR_DEPARTMENTS, start=1):
            dept_id = f"orgu_{eid}_{dkey}"
            units.append({
                "id": dept_id, "code": f"DEPT-{di:03d}", "name": dname,
                "unit_type": "department", "parent_id": "", "head_employee_id": "",
                "description": f"Departemen {dname}", "entity_id": eid, "status": "active",
                "created_by": "seed", "created_at": now_iso(), "updated_at": now_iso(),
            })
            for pi, (pkey, pname) in enumerate(positions, start=1):
                units.append({
                    "id": f"orgu_{eid}_{dkey}_{pkey}", "code": f"POS-{di:02d}{pi:02d}",
                    "name": pname, "unit_type": "position", "parent_id": dept_id,
                    "head_employee_id": "", "description": f"Jabatan {pname}",
                    "entity_id": eid, "status": "active", "created_by": "seed",
                    "created_at": now_iso(), "updated_at": now_iso(),
                })
        if units:
            await db.hr_org_units.insert_many(units)

    # 3) Backfill hr_employees dari users (link user_id, idempotent) — KODE perbaikan (pembersihan produksi): hanya mode
    #    demo; di produksi karyawan dicatat HR (Tambah Karyawan), koleksi yang dikosongkan tidak diisi ulang saat start.
    if not _contoh_on():
        return
    # FASE E-2 (E2.6) — hanya akun AKTIF yang dibuatkan karyawan. Dulu akun yang sudah
    # dinonaktifkan tetap dibuatkan baris karyawan baru setiap bootstrap, sehingga
    # daftar karyawan HR menggelembung dengan orang yang sudah tidak ada.
    linked = set()
    async for e in db.hr_employees.find({"user_id": {"$nin": ["", None]}}, {"_id": 0, "user_id": 1}):
        linked.add(e["user_id"])
    # K-SDM-01 (pelatihan 18 Nov) — kode dari deret resmi (`next_employee_code`), bukan "jumlah karyawan + 1": kode di
    # luar deret membuat deret tertinggal sehingga "Tambah Karyawan" berikutnya bentrok indeks unik (500).
    from services.hr_service import next_employee_code
    new_emps = []
    for u in await db.users.find({"status": "active"}, {"_id": 0}).to_list(500):
        if u["id"] in linked:
            continue
        eid = u.get("home_entity_id") or PRIMARY_ENTITY_ID
        dkey, pkey = ROLE_TO_ORG.get(u.get("role", ""), ("", ""))
        dept_id, pos_id = f"orgu_{eid}_{dkey}", f"orgu_{eid}_{dkey}_{pkey}"
        if not await db.hr_org_units.find_one({"id": dept_id}, {"_id": 0, "id": 1}):
            dept_id, pos_id = "", ""
        new_emps.append({
            "id": new_id("emp"), "code": await next_employee_code(eid), "name": u.get("name", ""),
            "nik": "", "user_id": u["id"], "dob": "", "gender": "", "phone": "",
            "email": u.get("email", ""), "address": "", "department_id": dept_id,
            "position_id": pos_id, "employment_type": "tetap", "join_date": "2023-01-15",
            "status": "active", "npwp": "", "ptkp_status": "TK0",
            "bpjs_kes_enabled": True, "bpjs_kes_no": "", "bpjs_tk_enabled": True,
            "bpjs_tk_no": "", "jkk_risk_class": "II", "bank_name": "Bank BCA",
            "bank_acc_no": "", "bank_acc_name": u.get("name", ""),
            "base_salary": float(_HR_DEFAULT_SALARY.get(u.get("role", ""), 5000000)),
            "allowances": [], "photo_url": "", "entity_id": eid, "created_by": "seed",
            "created_at": now_iso(), "updated_at": now_iso(),
        })
    if new_emps:
        await db.hr_employees.insert_many(new_emps)

    # 4) Karyawan non-sistem (driver/security) untuk entitas utama (idempotent)
    if await db.hr_employees.count_documents({"user_id": ""}) == 0:
        eid = PRIMARY_ENTITY_ID
        dept_id = f"orgu_{eid}_gudang"
        if await db.hr_org_units.find_one({"id": dept_id}, {"_id": 0, "id": 1}):
            base = [
                {"name": "Slamet Riyadi", "pos": "staf_gudang", "type": "harian",
                 "salary": 4000000, "phone": "081255500011"},
                {"name": "Agus Setiawan", "pos": "staf_gudang", "type": "kontrak",
                 "salary": 3800000, "phone": "081255500022"},
            ]
            extras = []
            for s in base:
                extras.append({
                    "id": new_id("emp"), "code": await next_employee_code(eid), "name": s["name"],
                    "nik": "", "user_id": "", "dob": "", "gender": "L", "phone": s["phone"],
                    "email": "", "address": "", "department_id": dept_id,
                    "position_id": f"orgu_{eid}_gudang_staf_gudang", "employment_type": s["type"],
                    "join_date": "2024-03-01", "status": "active", "npwp": "", "ptkp_status": "TK0",
                    "bpjs_kes_enabled": True, "bpjs_kes_no": "", "bpjs_tk_enabled": True,
                    "bpjs_tk_no": "", "jkk_risk_class": "III", "bank_name": "Bank BRI",
                    "bank_acc_no": "", "bank_acc_name": s["name"], "base_salary": float(s["salary"]),
                    "allowances": [], "photo_url": "", "entity_id": eid, "created_by": "seed",
                    "created_at": now_iso(), "updated_at": now_iso(),
                })
            if extras:
                await db.hr_employees.insert_many(extras)


# ─── FASE H1: HRD Absensi (Shift + Geofence + Device + sample kehadiran) ─────

async def seed_hr_attendance_foundation() -> None:
    """FASE H1 — seed shift + geofence per entitas, device_user_id + contoh kehadiran (idempotent)."""
    from services import hr_attendance_service as att
    from datetime import timedelta

    entities = await db.business_entities.find(
        {"status": "active"}, {"_id": 0, "id": 1}).to_list(50)

    # 1) Default shift + geofence per entitas
    for ent in entities:
        eid = ent["id"]
        if not await db.hr_shifts.count_documents({"entity_id": eid}):
            await db.hr_shifts.insert_one({
                "id": new_id("shift"), "code": "SHIFT-001", "name": "Shift Reguler",
                "jam_in": "08:00", "jam_out": "17:00", "grace_late_min": 10, "break_min": 60,
                "work_days": [1, 2, 3, 4, 5], "status": "active", "entity_id": eid,
                "created_by": "seed", "created_at": now_iso(), "updated_at": now_iso(),
            })
        if not await db.hr_geofences.count_documents({"entity_id": eid}):
            await db.hr_geofences.insert_one({
                "id": new_id("geo"), "name": "Kantor Pusat", "lat": -6.917464, "lon": 107.619123,
                "radius_m": 150, "address": "Jl. Tamansari, Bandung", "status": "active",
                "entity_id": eid, "created_by": "seed",
                "created_at": now_iso(), "updated_at": now_iso(),
            })

    # 2) device_user_id + shift_id backfill ke karyawan (per entitas, enroll mulai 1001)
    for ent in entities:
        eid = ent["id"]
        shift = await db.hr_shifts.find_one(
            {"entity_id": eid, "status": "active"}, {"_id": 0, "id": 1})
        sid = shift["id"] if shift else ""
        n = 1000
        async for e in db.hr_employees.find(
                {"entity_id": eid, "device_user_id": {"$nin": ["", None]}},
                {"_id": 0, "device_user_id": 1}):
            try:
                n = max(n, int(str(e["device_user_id"])))
            except (ValueError, TypeError):
                pass
        async for e in db.hr_employees.find(
                {"entity_id": eid}, {"_id": 0, "id": 1, "device_user_id": 1, "shift_id": 1}):
            updates = {}
            if not e.get("device_user_id"):
                n += 1
                updates["device_user_id"] = str(n)
            if not e.get("shift_id") and sid:
                updates["shift_id"] = sid
            if updates:
                await db.hr_employees.update_one({"id": e["id"]}, {"$set": updates})

    # 3) Registry device fingerprint utk entitas utama (idempotent)
    # KP-T8 — token contoh disimpan sebagai hash dan tidak pernah ditampilkan; pakai "Ganti token" untuk memasang mesin.
    # KODE perbaikan (pembersihan produksi) — mesin CONTOH & kehadiran CONTOH (langkah 4) hanya mode demo.
    if not _contoh_on():
        return
    if not await db.hr_devices.count_documents({"entity_id": PRIMARY_ENTITY_ID}):
        import secrets as _secrets
        from services import secret_box
        _tok = f"at_{_secrets.token_hex(16)}"
        await db.hr_devices.insert_one({
            "id": new_id("dev"), "name": "ZKTeco K40 — Pintu Utama", "code": "ZK-K40-001",
            "location": "Lobby Kantor Pusat", "device_token_hash": secret_box.hash_token(_tok),
            "device_token_hint": _tok[-4:], "device_token_at": now_iso(), "token_rotation_required": False,
            "last_sync": "", "status": "active", "entity_id": PRIMARY_ENTITY_ID,
            "created_by": "seed", "created_at": now_iso(), "updated_at": now_iso(),
        })

    # 4) Contoh kehadiran (hanya bila koleksi kosong) — 5 hari kerja terakhir, 4 karyawan
    if await db.hr_attendance.count_documents({}) == 0:
        emps = await db.hr_employees.find(
            {"entity_id": PRIMARY_ENTITY_ID, "status": "active"},
            {"_id": 0}).sort("created_at", 1).to_list(4)
        today = att.wib_now().date()
        days, d = [], today
        while len(days) < 5:
            if d.weekday() < 5:
                days.append(d)
            d = d - timedelta(days=1)
        plan = [("08:02", "17:10"), ("08:00", "17:05"), ("08:25", "17:40"),
                ("07:58", "17:02"), ("08:15", "17:20")]
        for i, emp in enumerate(emps):
            for j, dd in enumerate(days):
                ci_t, co_t = plan[(i + j) % len(plan)]
                ds = dd.isoformat()
                method = "fingerprint" if (i % 2 == 0) else "geo"
                await att.upsert_attendance(
                    emp, ds, f"{ds}T{ci_t}:00+07:00", f"{ds}T{co_t}:00+07:00",
                    method, PRIMARY_ENTITY_ID)


# ─── FASE H2: HRD Live Tracking + Visits (seed posisi terkini + kunjungan) ───

async def seed_hr_tracking_foundation() -> None:
    """FASE H2 — seed jejak GPS terkini + contoh kunjungan (idempotent)."""
    from datetime import timedelta, datetime, timezone
    WIB = timezone(timedelta(hours=7))
    now = datetime.now(WIB)

    sales_users = [u["id"] async for u in db.users.find(
        {"role": "sales", "status": "active"}, {"_id": 0, "id": 1})]
    field_emps = await db.hr_employees.find(
        {"entity_id": PRIMARY_ENTITY_ID, "status": "active",
         "user_id": {"$in": sales_users}}, {"_id": 0}).to_list(10)
    if not field_emps:
        field_emps = await db.hr_employees.find(
            {"entity_id": PRIMARY_ENTITY_ID, "status": "active"},
            {"_id": 0}).sort("created_at", 1).to_list(2)
    if not field_emps:
        return

    base = (-6.91747, 107.61912)  # Bandung
    # 1) Field tracks (breadcrumb) — hanya bila kosong
    if await db.hr_field_tracks.count_documents({}) == 0:
        docs = []
        for ei, emp in enumerate(field_emps[:3]):
            for k in range(6):  # 6 titik, terbaru ~1 menit lalu
                ts = now - timedelta(minutes=(6 - k) + ei)
                docs.append({
                    "id": new_id("trk"), "employee_id": emp["id"],
                    "employee_name": emp.get("name", ""),
                    "lat": round(base[0] + 0.004 * ei + 0.0012 * k, 6),
                    "lon": round(base[1] + 0.004 * ei + 0.0015 * k, 6),
                    "accuracy": 12, "battery": 80 - k * 2, "ts": ts.isoformat(),
                    "entity_id": PRIMARY_ENTITY_ID, "source": "seed",
                    "created_at": now_iso(),
                })
        if docs:
            await db.hr_field_tracks.insert_many(docs)

    # 2) Visits (kunjungan) — hanya bila kosong
    if await db.hr_visits.count_documents({}) == 0:
        custs = await db.customers.find(
            {}, {"_id": 0, "id": 1, "name": 1}).limit(4).to_list(4)
        if custs:
            visits = []
            for ei, emp in enumerate(field_emps[:2]):
                for vi in range(2):
                    cust = custs[(ei * 2 + vi) % len(custs)]
                    ci = now - timedelta(hours=3 - vi, minutes=10 * vi)
                    co = ci + timedelta(minutes=35 + vi * 10)
                    visits.append({
                        "id": new_id("visit"), "employee_id": emp["id"],
                        "employee_name": emp.get("name", ""),
                        "customer_id": cust["id"], "customer_name": cust.get("name", ""),
                        "date": now.date().isoformat(),
                        "check_in": {"ts": ci.isoformat(), "lat": base[0] + 0.003 * vi,
                                     "lon": base[1] + 0.003 * vi, "photo_url": ""},
                        "check_out": {"ts": co.isoformat(), "lat": base[0], "lon": base[1]},
                        "notes": "Kunjungan rutin penawaran kain.",
                        "outcome": "order" if vi == 0 else "followup", "linked_so_id": "",
                        "status": "done",
                        "duration_min": int((co - ci).total_seconds() // 60),
                        "entity_id": PRIMARY_ENTITY_ID,
                        "created_at": now_iso(), "updated_at": now_iso(),
                    })
            if visits:
                await db.hr_visits.insert_many(visits)


async def seed_hr_leave_foundation() -> None:
    """FASE H3 — seed saldo cuti + contoh pengajuan cuti & lembur (idempotent)."""
    from datetime import datetime, timedelta, timezone
    from services import hr_leave_service as lv
    WIB = timezone(timedelta(hours=7))
    entity_id = PRIMARY_ENTITY_ID
    emps = await db.hr_employees.find(
        {"entity_id": entity_id, "status": "active"}, {"_id": 0}).sort("name", 1).to_list(200)
    if not emps:
        return
    year = datetime.now(WIB).year
    # 1) Saldo cuti untuk semua karyawan aktif (idempotent)
    for e in emps:
        if not await db.hr_leave_balances.find_one({"employee_id": e["id"], "year": year}):
            await lv.recompute_balance(e["id"], entity_id, year)
    # 2) Contoh pengajuan cuti (hanya bila belum ada sama sekali di entitas ini)
    if await db.hr_leave_requests.count_documents({"entity_id": entity_id}) == 0 and len(emps) >= 2:
        today = datetime.now(WIB).date()
        monday = today - timedelta(days=today.weekday())  # Senin minggu ini
        try:
            lvdoc = await lv.submit_leave(
                emps[0], {"leave_type": "cuti_tahunan", "date_from": monday.isoformat(),
                          "date_to": (monday + timedelta(days=1)).isoformat(),
                          "reason": "Acara keluarga"}, "system-seed")
            await lv.approve_leave(lvdoc["id"], {"name": "system-seed"})
        except Exception as e:  # pragma: no cover
            print(f"[seed_hr_leave] approved cuti skip: {e}")
        try:
            nm = monday + timedelta(days=7)  # Senin minggu depan
            await lv.submit_leave(
                emps[1], {"leave_type": "izin", "date_from": nm.isoformat(),
                          "date_to": nm.isoformat(), "reason": "Keperluan pribadi"}, "system-seed")
        except Exception as e:  # pragma: no cover
            print(f"[seed_hr_leave] pending izin skip: {e}")
    # 3) Contoh lembur approved (periode berjalan) untuk emps[0]
    if await db.hr_overtime.count_documents({"entity_id": entity_id}) == 0:
        ot_date = datetime.now(WIB).date()
        while ot_date.weekday() >= 5:  # mundur ke Jumat bila weekend
            ot_date -= timedelta(days=1)
        try:
            otdoc = await lv.submit_overtime(
                emps[0], {"date": ot_date.isoformat(), "hours": 2, "reason": "Lembur kejar pesanan"},
                "system-seed")
            await lv.approve_overtime(otdoc["id"], {"name": "system-seed"})
        except Exception as e:  # pragma: no cover
            print(f"[seed_hr_leave] overtime skip: {e}")


async def seed_hr_kpi_foundation() -> None:
    """FASE H5 — seed contoh KPI desain (idempotent) untuk 1-2 karyawan periode berjalan."""
    from datetime import datetime, timedelta, timezone
    from services import hr_kpi_service as kpi
    WIB = timezone(timedelta(hours=7))
    entity_id = PRIMARY_ENTITY_ID
    if await db.hr_kpi.count_documents({"entity_id": entity_id}) > 0:
        return
    emps = await db.hr_employees.find(
        {"entity_id": entity_id, "status": "active"}, {"_id": 0}).sort("name", 1).to_list(50)
    if not emps:
        return
    period = datetime.now(WIB).strftime("%Y-%m")
    samples = [
        {"metric": "Jumlah Desain Baru", "target": 10, "actual": 12, "weight": 2,
         "note": "Motif batik & tenun"},
        {"metric": "Kualitas Desain (skala 100)", "target": 90, "actual": 85, "weight": 1,
         "note": "Penilaian reviewer"},
        {"metric": "Produktivitas (ketepatan waktu)", "target": 100, "actual": 95, "weight": 1,
         "note": ""},
    ]
    target_emps = emps[:2] if len(emps) >= 2 else emps[:1]
    for e in target_emps:
        for s in samples:
            try:
                await kpi.submit_kpi(e, {**s, "period": period}, "system-seed")
            except Exception as ex:  # pragma: no cover
                print(f"[seed_hr_kpi] skip: {ex}")


async def seed_design_gallery_foundation() -> None:
    """FASE H5 — seed contoh motif kain (tanpa file; tags manual; ai_meta nonaktif)."""
    from services import design_gallery_service as gal
    entity_id = PRIMARY_ENTITY_ID
    # Dua contoh dasar hanya dibuat sekali; contoh "menunggu pengesahan" di bawah
    # dijaga idempotennya SENDIRI supaya ia tetap terbentuk pada basis data yang
    # galerinya sudah berisi (kalau tidak, data demo lama tak akan pernah punya satu
    # pun desain di antrean pengesahan dan langkah baru F-6.7 tak bisa dilihat).
    if await db.design_gallery.count_documents({"entity_id": entity_id}) == 0:
        await _seed_design_samples(gal, entity_id)
    await _seed_design_pending_example(gal, entity_id)


async def _seed_design_samples(gal, entity_id: str) -> None:
    samples = [
        {"title": "Batik Parang Klasik", "story": "Motif parang melambangkan kesinambungan & semangat pantang menyerah.",
         "tags": ["batik", "parang", "klasik", "cokelat"]},
        {"title": "Tenun Ikat Sumba", "story": "Tenun ikat khas Sumba dengan ragam motif kuda dan satwa.",
         "tags": ["tenun", "ikat", "sumba", "etnik"]},
    ]
    for s in samples:
        try:
            await gal.create_gallery(s, "system-seed", entity_id)
        except Exception as ex:  # pragma: no cover
            print(f"[seed_design_gallery] skip: {ex}")

async def _seed_design_pending_example(gal, entity_id: str) -> None:
    """UTANG ALUR F-6.7 — satu desain yang SUDAH DIAJUKAN.

    Supaya langkah baru "Ajukan → Sahkan/Kembalikan" bisa dilihat bekerja dan antrean
    `design_gallery` tidak kosong di data demo. Kode & BERKAS-nya nyata (PNG 1×1 asli
    lewat jalur unggah produksi) — bukan entri palsu yang membuat gambar gagal dimuat.
    """
    try:
        if await db.design_gallery.count_documents(
                {"entity_id": entity_id, "status": "pending_approval"}) == 0:
            doc = await gal.create_gallery(
                {"title": "Parang Kontemporer (menunggu pengesahan)",
                 "story": "Revisi motif parang untuk koleksi ritel — menunggu pengesahan.",
                 "tags": ["parang", "kontemporer"], "code": "DSG-PARANG-02",
                 "design_type": "motif"}, "Desainer Demo", entity_id)
            await gal.add_file(doc["id"], "parang-02.png", "image/png",
                               _demo_motif_png())
            await gal.submit_design(doc["id"], "Desainer Demo")
    except Exception as ex:  # pragma: no cover
        print(f"[seed_design_gallery] contoh 'diajukan' dilewati: {ex}")


def _demo_motif_png() -> bytes:
    """Gambar motif contoh (parang miring) yang DIBUAT, bukan diambil dari mana pun.

    Sengaja digambar 480×360 dengan pola diagonal berulang: satu piksel yang
    diperbesar kartu galeri akan tampak seperti blok warna penuh — terlihat seperti
    gambar rusak, dan pemilik akan menyimpulkan pengunggahannya gagal.
    """
    from io import BytesIO  # noqa: PLC0415
    from PIL import Image, ImageDraw  # noqa: PLC0415
    w, h = 480, 360
    img = Image.new("RGB", (w, h), (247, 243, 235))
    d = ImageDraw.Draw(img)
    for i in range(-h, w, 48):                      # sapuan diagonal (motif parang)
        d.line([(i, h), (i + h, 0)], fill=(122, 74, 48), width=14)
        d.line([(i + 22, h), (i + 22 + h, 0)], fill=(203, 168, 121), width=5)
    for gy in range(24, h, 72):                     # titik isen-isen
        for gx in range(24, w, 72):
            d.ellipse([gx - 4, gy - 4, gx + 4, gy + 4], fill=(60, 43, 33))
    buf = BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


async def seed_hr_payroll_foundation() -> None:
    """FASE H4 — contoh payroll run (idempotent) agar UI berisi data.

    DUA run dengan sengaja, sejak UTANG ALUR F-6.7 dibayar (2026-08-18):
      · bulan LALU → `approved` (slip muncul di ESS + tombol Posting GL/Bayar bisa dicoba);
      · dua bulan LALU → `pending_approval` (sudah DIAJUKAN, belum disahkan) supaya
        langkah baru "Ajukan → Sahkan/Kembalikan" bisa dilihat bekerja, dan supaya
        antrean `hr_payroll` di Pusat Persetujuan & KPI beranda tidak kosong di data demo.
    Periode BULAN INI sengaja dibiarkan kosong agar pemilik tetap bisa mencoba
    "Buat / Hitung Run" sendiri tanpa bentrok "periode sudah ada".
    """
    from datetime import datetime, timezone, timedelta
    WIB = timezone(timedelta(hours=7))
    now = datetime.now(WIB)
    first_this = now.replace(day=1)
    period = (first_this - timedelta(days=1)).strftime("%Y-%m")           # bulan lalu
    period_prev = (first_this - timedelta(days=1)).replace(day=1)
    period_prev = (period_prev - timedelta(days=1)).strftime("%Y-%m")      # dua bulan lalu
    entity_id = PRIMARY_ENTITY_ID
    if await db.hr_employees.count_documents({"entity_id": entity_id, "status": "active"}) == 0:
        return
    from services import hr_payroll_service as pay
    # (a) bulan lalu — disahkan penuh (lewat langkah "ajukan" yang kini wajib).
    if await db.hr_payroll_runs.count_documents({"entity_id": entity_id, "period": period}) == 0:
        try:
            run = await pay.create_run(entity_id, period, {"name": "system-seed"})
            await pay.submit_run(run["id"], {"name": "system-seed"})
            await pay.approve_run(run["id"], {"name": "system-seed"})
        except Exception as e:  # pragma: no cover
            print(f"[seed_hr_payroll] skip {period}: {e}")
    # (b) dua bulan lalu — berhenti di `pending_approval` (menunggu keputusan orang).
    if await db.hr_payroll_runs.count_documents({"entity_id": entity_id,
                                                 "period": period_prev}) == 0:
        try:
            run2 = await pay.create_run(entity_id, period_prev, {"name": "system-seed"})
            await pay.submit_run(run2["id"], {"name": "HR Payroll"})
        except Exception as e:  # pragma: no cover
            print(f"[seed_hr_payroll] skip {period_prev}: {e}")


async def seed_sales_extras_foundation() -> None:
    """Seed contoh Special Order (OD) & Sales Return (idempotent) agar UI tidak kosong."""
    from services.special_order_service import generate_special_order_number
    from services import approval_policy_service as _aps   # KP-T4 — ambang dari Aturan Persetujuan
    from services.return_service import next_return_number
    from datetime import datetime, timedelta, timezone
    entity_id = PRIMARY_ENTITY_ID
    now = now_iso()
    # --- Special Orders (OD) ---
    if await db.special_orders.count_documents({"entity_id": entity_id}) == 0:
        cust = await db.customers.find_one({"entity_id": entity_id}, {"_id": 0}) or await db.customers.find_one({}, {"_id": 0})
        if cust:
            from services.customer_identity import alamat_utama
            addr = alamat_utama(cust) or {}
            samples = [
                {"desc": "Kain jacquard custom motif logo perusahaan", "qty": 500, "unit": "yard", "price": 85000, "status": "draft", "umur_hari": 0},
                {"desc": "Sutra dobby warna Pantone khusus (indent 6 minggu)", "qty": 300, "unit": "yard", "price": 145000, "status": "pending_approval", "umur_hari": 9},
                {"desc": "Katun premium bordir custom seragam", "qty": 1200, "unit": "yard", "price": 42000, "status": "in_production", "umur_hari": 0},
            ]
            for s in samples:
                total = s["qty"] * s["price"]
                # UMUR TUNGGU harus TERLIHAT di data demo. Dulu ketiganya bertanggal
                # `now`, jadi Papan PO Custom di beranda pemilik selalu berbunyi
                # "hari ini" dan tak seorang pun bisa melihat — atau menguji — bahwa
                # dokumen yang menggantung 9 hari ditandai merah. Kain custom tidak
                # bisa dijual ke pelanggan lain; justru umur tunggu itulah kabar
                # terpentingnya. Jumlah dokumen TIDAK berubah (tetap 3).
                dibuat = (now if not s["umur_hari"] else
                          (datetime.now(timezone.utc)
                           - timedelta(days=s["umur_hari"])).isoformat())
                # B6 DIBAYAR (2026-08-25) — nomor dokumen dibentuk dari TANGGAL
                # DOKUMEN, bukan hari ini. Sebelumnya dokumen "berumur 9 hari"
                # bernomor `SORD-<hari-ini>-0002`: data demo tidak konsisten dengan
                # dirinya sendiri, dan pemeriksa penomoran akan mengira ada bug.
                number = await generate_special_order_number(dibuat)
                doc = {
                    "id": new_id("sord"), "number": number, "status": s["status"],
                    "type": "special_order", "customer_id": cust["id"], "customer_name": cust["name"],
                    "customer_email": cust.get("email", ""), "customer_phone": cust.get("phone", ""),
                    "shipping_address": addr,
                    "custom_item": {"description": s["desc"], "specifications": {"warna": "custom", "lebar": "1.5m"},
                                    "quantity": s["qty"], "unit": s["unit"], "target_price": s["price"], "notes": ""},
                    "total_amount": total,
                    "requires_approval": bool(await _aps.required_levels("special_order", entity_id, total)),
                    "approval_threshold": await _aps.lowest_threshold("special_order", entity_id),
                    "expected_delivery": "",
                    "entity_id": entity_id, "notes": "Contoh data demo",
                    "status_history": [{"status": s["status"], "timestamp": dibuat, "user": "system-seed"}],
                    "created_at": dibuat, "created_by": "system-seed", "updated_at": dibuat,
                }
                # B1 — dokumen yang MENUNGGU keputusan wajib menyebut kapan ia mulai
                # menunggu (field yang benar-benar dibaca `AGING_META`), bukan
                # membiarkan papan menebak dari `created_at`.
                if s["status"] == "pending_approval":
                    doc["approval_requested_at"] = dibuat
                    doc["required_approval_role"] = "manager"
                await db.special_orders.insert_one(doc)
    # --- Sales Returns ---
    if await db.sales_returns.count_documents({"entity_id": entity_id}) == 0:
        order = await db.sales_orders.find_one(
            {"entity_id": entity_id, "status": {"$in": ["shipped", "done", "confirmed"]}}, {"_id": 0}
        ) or await db.sales_orders.find_one({"entity_id": entity_id}, {"_id": 0})
        if order:
            it = (order.get("items") or [{}])[0]
            base_item = {"product_id": it.get("product_id", ""), "product_name": it.get("product_name", "Produk"),
                         "quantity_returned": 10, "unit": it.get("unit", "yard"),
                         "reason": "Cacat kain / salah warna (demo)", "condition": "rusak"}
            samples = [("retur", "draft"), ("bs", "pending_approval"), ("penggantian", "approved")]
            for rt, st in samples:
                number = await next_return_number()
                await db.sales_returns.insert_one({
                    "id": new_id("sret"), "number": number, "order_id": order["id"],
                    "order_number": order.get("number", ""), "customer_id": order.get("customer_id"),
                    "customer_name": order.get("customer_name", ""), "entity_id": entity_id,
                    "return_type": rt, "status": st, "items": [base_item], "notes": "Contoh data demo",
                    "attachments": [], "stock_adjusted": False, "created_by": "system-seed",
                    "approved_by": ("system-seed" if st == "approved" else None),
                    "approved_at": (now if st == "approved" else None),
                    "rejected_by": None, "rejected_at": None, "reject_reason": None,
                    "created_at": now, "updated_at": now,
                })


async def ensure_auth_indexes() -> None:
    """SEC-2 — TTL index sessions + index login_attempts + backfill expires_at (idempotent).
    KF-T7 (#68) — sesi pra-TTL diberi masa berlaku `keamanan.umur_sesi_jam` (dulu konstanta 24 jam)."""
    from dependencies import session_expiry
    from services.nilai_pengaturan import nilai
    from services.rnd_sample_service import ensure_revalidation_index
    await ensure_revalidation_index()
    await db.sessions.create_index("expires_at", expireAfterSeconds=0)
    await db.sessions.create_index("token")
    await db.login_attempts.create_index("identifier")
    await db.sessions.update_many(
        {"expires_at": {"$exists": False}},
        {"$set": {"expires_at": session_expiry(int(await nilai("keamanan.umur_sesi_jam")))}})


# ─── Fase A — util domain untuk data seed (PS-01/02/03) ──────────────────────
_SEED_GSM_BY_CATEGORY = {   # DEPRECATED — SSOT pindah ke domain_registry.DEFAULT_GSM_BY_CATEGORY
    "Batik": (120, 1.15), "Tenun": (210, 1.20), "Lurik": (170, 1.10),
    "Songket": (280, 1.05), "Ulos": (230, 0.90), "Jumputan": (150, 1.15),
    "Endek": (195, 1.15), "Denim": (340, 1.50),
}


def _stamp_domain_defaults(products):
    """Lengkapi field domain wajib (stage/fabric_type/grade/GSM/lebar) pada data seed.

    Delegasi ke `domain_registry.stamp_many` (SSOT R7) — seed WAJIB `strict=True`
    agar data demo tidak pernah lahir cacat domain (invarian INV-DOMAIN tetap hijau).
    """
    import domain_registry as dr
    return dr.stamp_many(products, strict=True, fill_measurements=True, source="seed")


async def run_bootstrap() -> None:
    """Jalankan seluruh seeder/backfill startup sesuai urutan (idempotent)."""
    # FIX-5 (B3a SCH-9) — index `id` LEBIH DULU: migrasi/backfill startup di bawah mencari per `id`; tanpa index itu
    # COLLSCAN per dokumen pada data produksi. Hanya koleksi yang sudah ada; diulang di `ensure_performance_indexes`.
    try:
        from indexes import ensure_id_indexes
        await ensure_id_indexes()
    except Exception as exc:  # noqa: BLE001 — index tidak boleh menggagalkan startup
        print(f"[bootstrap] ensure_id_indexes skip: {exc}")
    await seed_data()
    await seed_entities()
    await backfill_entity_id()
    # F0-A — enrich entitas + assign user ke entitas (idempotent)
    from services.entity_context_service import ensure_entity_defaults, ensure_user_entities
    await ensure_entity_defaults()
    await ensure_user_entities()
    try:   # KP-T1 — perubahan status PKP terjadwal yang sudah jatuh tempo (juga job harian `entity_tax_status_due`)
        from services.entity_lifecycle_service import apply_due_tax_status
        await apply_due_tax_status()
    except Exception as exc:  # noqa: BLE001 — jangan gagalkan startup
        import logging
        logging.getLogger("bootstrap").warning("[KP-T1] status PKP terjadwal dilewati: %s", exc)
    # K-8 (2026-09) — ganti nama Sukacita Textile / Kanda Fabric + CV Cipta Sandang Textile (sekali jalan).
    try:
        await apply_f09_superseded_rejections_2026_10_21()
    except Exception as exc:  # noqa: BLE001 — jangan gagalkan startup
        import logging
        logging.getLogger("bootstrap").warning("[F-09] perbaikan penolakan yang diajukan ulang gagal: %s", exc)
    try:
        await apply_orphan_order_special_price_2026_10_22()
    except Exception as exc:  # noqa: BLE001 — jangan gagalkan startup
        import logging
        logging.getLogger("bootstrap").warning("[UAT v3] harga khusus tanpa SO → langganan gagal: %s", exc)
    try:
        await apply_entity_rebrand_2026_09()
    except Exception as exc:  # noqa: BLE001 — jangan gagalkan startup
        import logging
        logging.getLogger("bootstrap").warning("[entity] rebrand 2026-09 dilewati: %s", exc)
    from services.komisi_kb0 import tandai_rilis as _kb0_rilis   # G2-B putaran 1 — penanda rilis aturan komisi KB-0
    await _kb0_rilis()
    await ensure_permission_ledger()   # PR-T9 — HARUS sebelum sync_permission_modules (lihat docstring)
    await migrate_role_gates_to_permissions()   # PR-T2 — sesudah buku catatan, sebelum bawaan baru diteruskan
    from services.custom_role_service import migrate_role_traits as _prt4_sifat   # PR-T4 — sifat peran, sekali jalan
    await _prt4_sifat()
    from services.custom_role_service import migrate_kpi_permission as _prt4_kpi   # PR-T4 — izin KPI sales lain
    await _prt4_kpi()
    from services.custom_role_service import migrate_commission_earner_permission as _kb0_penerima   # G2-B KB-0
    await _kb0_penerima()
    from services.custom_role_service import migrate_nominal_permission as _g3c_nominal   # G3-C — visibilitas nominal
    await _g3c_nominal()
    from services.custom_role_service import migrate_pickup_code_permission as _g2c1_kode_ambil   # G2-fix Z-I4
    await _g2c1_kode_ambil()
    from services.custom_role_service import migrate_expense_pay_permission as _g4c_bayar_biaya   # G4-C M25 a
    await _g4c_bayar_biaya()
    from services.custom_role_service import migrate_prt5_catalog as _prt5_katalog   # PR-T5 — izin mati, modul dipecah
    await _prt5_katalog()
    from services.custom_role_service import migrate_crt1_catalog as _crt1_katalog   # CR-T1 — customer.manage_credit
    await _crt1_katalog()
    from services.custom_role_service import migrate_pp02_catalog as _pp02_katalog   # PP-02 — hak milik jalan lama
    await _pp02_katalog()
    from services.custom_role_service import migrate_pk22_payroll_permission as _pk22_izin   # PK-22 — payroll.*
    await _pk22_izin()
    from services.custom_role_service import migrate_g3e1_bank_line_permission as _g3e1_izin   # G3-E1 — bank_line.*
    await _g3e1_izin()
    from services.custom_role_service import migrate_g5c_kas_kecil_permission as _g5c_izin   # G5-C — kas kecil
    await _g5c_izin()
    from services.return_qc2_migrasi import migrate_rqc_post_permission as _rqc_izin   # RQC — sales_return.post
    await _rqc_izin()
    from services.return_qc2_migrasi import migrate_rqc_salah_pesan as _rqc_alasan   # RQC-T6 — alasan salah_pesan (M4 b)
    await _rqc_alasan()
    from services.kode_produk_service import migrasi_izin_pemasok as _kode_izin   # KODE R-11 — supplier ikut origin
    await _kode_izin()
    await sync_permission_modules()
    await sync_permission_revocations()
    await ensure_locked_role_defaults()   # M41 — Admin (terkunci) selalu memegang seluruh izin bawaannya
    await migrate_kft1_settings_permissions()
    await migrate_gudang1_harga_pokok()   # GUDANG-1 (U08) — isi harga pokok roll: product.create → costing.set
    await migrate_kfin01_approval_policies()   # K-FIN-01 — Aturan Persetujuan tersimpan: Manajer → + Finance
    from services.dual_control import migrasi_sakelar_lama as _kft6_migrasi   # KF-T6 — sakelar SoD lama → kontrol.*
    await _kft6_migrasi()
    from services.special_order_phase2 import migrasi_margin_lama as _kft7_margin   # KF-T7 — margin pesanan khusus lama
    await _kft7_margin()
    await sync_uom_factors()
    try:   # M27 — BOM lama: versi + kode sistem + BOM utama per produk (idempoten)
        from services.production_service import backfill_bom_versions as _m27_bom
        await _m27_bom()
    except Exception as exc:  # noqa: BLE001 — jangan gagalkan startup
        import logging
        logging.getLogger("bootstrap").warning("[M27] versi BOM lama dilewati: %s", exc)
    await sync_product_uom_examples()
    await backfill_inventory_owner()
    await ensure_inventory_rolls()
    try:   # P2-B — baris saldo stok yang terlanjur dobel disatukan
        from services.baris_saldo import satukan_saldo_dobel
        await satukan_saldo_dobel()
    except Exception as exc:  # noqa: BLE001 — jangan gagalkan startup
        import logging
        logging.getLogger("bootstrap").warning("[P2-B] saldo dobel dilewati: %s", exc)
    await backfill_roll_dye_lot()
    await ensure_config_defaults()
    # RF-12 — API key device plaintext lama → hash + wajib rotasi (idempotent)
    from services.rfid_ingest_service import migrate_plaintext_keys
    await migrate_plaintext_keys()
    try:   # PRN-ERP B1 — printer lama tanpa `capabilities` → ["rfid"] (sekali jalan; nilai eksplisit tidak disentuh)
        from services.rfid_printer_protocol import migrate_printer_capabilities
        await migrate_printer_capabilities()
    except Exception as exc:  # noqa: BLE001 — jangan gagalkan startup
        import logging
        logging.getLogger("bootstrap").warning("[PRN-ERP] migrasi kemampuan printer dilewati: %s", exc)
    try:   # Review A–D I-3 — penanda `label_pending` untuk tag lama (sekali jalan; hanya menambah field)
        from services.rfid_print_plan import migrate_label_pending
        await migrate_label_pending()
    except Exception as exc:  # noqa: BLE001 — jangan gagalkan startup
        import logging
        try:   # review N2-4 — tag lama tanpa penanda tidak tampil di daftar "tag belum dicetak" sampai migrasi berhasil
            left = await db.rfid_tags.count_documents({"label_pending": {"$exists": False}})
        except Exception:  # noqa: BLE001
            left = "?"
        logging.getLogger("bootstrap").warning(
            "[RFID-AB] migrasi label_pending dilewati: %s — %s tag lama belum berpenanda, tidak tampil di daftar "
            "Cetak & Verifikasi sampai migrasi berhasil (restart backend)", exc, left)
    from services.cycle_count_service import backfill_scope as _cc_backfill  # RF-08
    await _cc_backfill()
    # RF-10 — sesi verifikasi cetak lama tanpa kind; RF-01 — EPC kanonik + indeks unik; IX-12 — tag yatim
    await db.rfid_verify_sessions.update_many({"kind": {"$exists": False}, "print_job_id": {"$nin": [None, ""]}},
                                              {"$set": {"kind": "print_verify"}})
    from services.rfid_service import migrate_epc_canonical, retire_orphan_tags
    _epc = await migrate_epc_canonical()
    if _epc.get("collisions"):
        import logging
        logging.getLogger(__name__).warning("RF-01 benturan EPC kanonik (tidak dimigrasi): %s", _epc["collisions"])
    await retire_orphan_tags()
    await db.rfid_reads.create_index([("device_id", 1), ("epc", 1), ("timestamp", -1)], name="dwell_lookup")
    await db.rfid_passages.create_index([("device_id", 1), ("last_at", -1)], name="device_last")
    # GN-16 — notifikasi laporan AI pribadi lama yang tersiar (recipient_role≠"") → pribadi
    await db.notifications.update_many(
        {"type": "ai_report", "recipient_user": {"$nin": [None, ""]}, "recipient_role": {"$ne": ""}},
        {"$set": {"recipient_role": ""}})
    # FASE B (D-06/D-07) — registry konversi satuan GLOBAL + kebijakan toleransi (idempoten)
    try:
        from services import uom_rules_service as _uomr
        await _uomr.ensure_defaults(actor="bootstrap")
    except Exception as exc:  # noqa: BLE001 — jangan gagalkan startup
        import logging
        logging.getLogger("bootstrap").warning("[uom] seed aturan konversi dilewati: %s", exc)
    # FASE C (D-10/D-26/D-27) — lot kelas satu: pengaturan penegakan + backfill lot
    # untuk SEMUA roll yang belum bertaut (idempoten; string lot lama dipertahankan).
    try:
        from services import lot_migration as _lotm
        _lres = await _lotm.run_all(actor="bootstrap")
        from services import lot_trace_service as _ltrace
        await _ltrace.backfill_supplier_dn()   # LN-014 — SJ supplier ke lot/roll lama
        if _lres.get("changed"):
            import logging
            logging.getLogger("bootstrap").info(
                "[lot] backfill Fase C: %s lot dibentuk, %s roll ditaut, %s movement",
                _lres.get("lots_created"), _lres.get("rolls_linked"),
                _lres.get("movements_linked"))
    except Exception as exc:  # noqa: BLE001 — jangan gagalkan startup
        import logging
        logging.getLogger("bootstrap").warning("[lot] backfill Fase C dilewati: %s", exc)
    # FASE D (D-05/D-07/D-09) — kebijakan makloon (toleransi selisih, susut default,
    # mode kontrak, peran penyetuju klaim) — idempoten, tanpa deploy untuk mengubah.
    try:
        from services import contract_service as _cs
        await _cs.ensure_defaults(actor="bootstrap")
    except Exception as exc:  # noqa: BLE001 — jangan gagalkan startup
        import logging
        logging.getLogger("bootstrap").warning("[makloon] kebijakan default dilewati: %s", exc)
    # FASE F-1 — kebijakan input SATUAN SUPPLIER saat penerimaan (idempoten, tanpa deploy).
    try:
        from services import receiving_uom_service as _rus
        await _rus.ensure_defaults(actor="bootstrap")
    except Exception as exc:  # noqa: BLE001 — jangan gagalkan startup
        import logging
        logging.getLogger("bootstrap").warning("[receiving] kebijakan satuan dilewati: %s", exc)
    await seed_procurement()
    await seed_product_categories()
    try:   # KODE — kode singkat PT & kategori untuk kode produk baru (sekali jalan, sesudah PT & kategori ada)
        await migrate_kode_produk_master_2026_12_22()
    except Exception as exc:  # noqa: BLE001 — jangan gagalkan startup
        import logging
        logging.getLogger("bootstrap").warning("[KODE] isi awal kode singkat dilewati: %s", exc)
    await backfill_so_line_category()
    await backfill_incentive_rate_key()   # KA-2 — sebelum `assert_required_indexes` (indeks unik `uq_incentive_rate_key`)
    await backfill_costing_data()
    await backfill_so_line_cost()
    await _sekali("g5d:kas_kwitansi_lama", backfill_ar_cash_postings)
    await _sekali("g5d:taut_pr_po_lama", backfill_epic6_pr_po_links)
    await seed_incentive_rates()
    # KA-4 — sesudah tarif ber-`rate_key`, biaya baris, DAN tarif bawaan (basis data baru: potret memakai tarif seed)
    await backfill_so_line_commission_rule()
    await seed_initial_notifications()
    # FASE H0 — HRD foundation (config HR + struktur org + backfill karyawan)
    await seed_hr_foundation()
    # PY-T1 (K-37) — isi awal komponen gaji tiap PT (idempoten; komponen yang sudah ada tidak diubah).
    try:
        from services import hr_pay_components as _pcomp
        await _pcomp.ensure_defaults_all()
    except Exception as exc:  # noqa: BLE001 — jangan gagalkan startup; daftar komponen PT diisi lagi saat dibaca
        import logging
        logging.getLogger("bootstrap").warning("[penggajian] isi awal komponen gaji dilewati: %s", exc)
    # FASE H1 — HRD Absensi (shift + geofence + device + contoh kehadiran)
    await seed_hr_attendance_foundation()
    # FASE H2 — HRD Live Tracking + Visits (jejak GPS + kunjungan)
    if _demo_on():   # temuan lama #14 — jejak GPS contoh
        await seed_hr_tracking_foundation()
    # FASE H3 — HRD Cuti/Izin + Lembur (saldo cuti + contoh pengajuan; sebelum payroll seed)
    if _demo_on():   # temuan lama #14 — pengajuan cuti/lembur contoh
        await seed_hr_leave_foundation()
    # EPIC7-C — bagan akun baku + auto-posting jurnal (idempotent)
    # Sesi #087 — akun demo MD & Admin Gudang (idempotent; seed lama tidak punya keduanya).
    for u in ({"id": "user_md_01", "name": "Rina Merchandiser", "email": "md@kainnusantara.id", "role": "md",
               "home_entity_id": "ent_ksc", "allowed_entity_ids": ["ent_ksc", "ent_kanda"], "division": "merchandiser"},
              {"id": "user_whadmin_01", "name": "Hendra Kepala Gudang", "email": "wh.admin@kainnusantara.id",
               "role": "warehouse_admin", "home_entity_id": "ent_ksc", "allowed_entity_ids": ["ent_ksc", "ent_kanda"],
               "division": "logistics"},
              # REVISI SAMPEL (2026-09-17) — akun demo Admin Sample (meja pesanan sample SOS-).
              {"id": "user_smpadmin_01", "name": "Yoga Admin Sample", "email": "sampleadmin@kainnusantara.id",
               "role": "sample_admin", "home_entity_id": "ent_ksc", "allowed_entity_ids": ["ent_ksc", "ent_kanda"],
               "division": "sales"}):
        if _demo_on() and not await db.users.find_one({"email": u["email"]}, {"_id": 1}):
            await db.users.insert_one({**u, "password_hash": hash_password(_seed_password()), "status": "active",
                                       "created_at": now_iso()})
    from services import gl_service
    await gl_service.seed_default_coa()
    from services import bs_karung as _bs_karung   # BSK-T3 — jenis BS kiloan bawaan (upsert per SKU)
    await _bs_karung.pastikan_jenis_bawaan()
    await isi_ulang_jurnal()
    # Digitalisasi Formulir Sukacita — kategori pengeluaran petty cash → akun COA
    from services import cash_advance_service
    await cash_advance_service.seed_expense_categories()
    # FASE H4 — HRD Payroll (contoh run periode lalu; perlu COA sudah ter-seed)
    if _demo_on():   # temuan lama #14 — run payroll, KPI, galeri & SO/retur CONTOH hanya mode demo
        await seed_hr_payroll_foundation()
        # FASE H5 — HRD KPI Design + Design Gallery (contoh data; AI nonaktif by default)
        await seed_hr_kpi_foundation()
        await seed_design_gallery_foundation()
        # Contoh Special Order (OD) + Sales Return agar UI tidak kosong
        await seed_sales_extras_foundation()
    # B1 (2026-08-25) — dokumen PO custom LAMA yang menunggu keputusan diberi
    # `approval_requested_at` dari `status_history` (bukan ditebak dari `created_at`).
    try:
        from services.special_order_service import ensure_approval_requested_at
        await ensure_approval_requested_at()
    except Exception as exc:  # noqa: BLE001 — jangan gagalkan startup
        print(f"[bootstrap] backfill approval_requested_at skip: {exc}")
    # INV-HIST-01 (2026-06) — riwayat status lot warisan (`at`/`actor`) disatukan ke
    # bentuk kanonik (`timestamp`/`user`) supaya pembaca lintas koleksi tidak menebak.
    try:
        import sys as _sys
        from pathlib import Path as _Path
        _sys.path.insert(0, str(_Path(__file__).resolve().parents[1] / "scripts"))
        from migrate_lot_status_history_keys import migrate as _migrate_lot_hist
        await _migrate_lot_hist(db)
    except Exception as exc:  # noqa: BLE001 — jangan gagalkan startup
        print(f"[bootstrap] migrasi bentuk status_history lot skip: {exc}")
    await ensure_indexes()
    # FASE F — lifecycle produk dibuat eksplisit (idempoten, tanpa mengubah perilaku)
    await backfill_product_lifecycle()
    # SEC-2 — TTL session + lockout index
    await ensure_auth_indexes()
    # P1 — index performa koleksi terpanas (non-fatal, idempotent)
    try:
        from indexes import ensure_performance_indexes
        await ensure_performance_indexes()
    except Exception as exc:  # noqa: BLE001
        print(f"[bootstrap] ensure_performance_indexes skip: {exc}")
    # PK-14 — indeks unik keuangan WAJIB: di luar try/except supaya kegagalan menggagalkan lifespan (mode `enforce`).
    from indexes import assert_required_indexes
    await assert_required_indexes()
    # F-10 — migrasi rezim PPN 12% / DPP Nilai Lain 11/12 (Coretax)
    from services.config_service import migrate_tax_regime
    await migrate_tax_regime()
    # R5.2 — jaring pengaman: pastikan CN store_credit lama punya entri ledger saldo
    try:
        from services import store_credit_service
        n = await store_credit_service.backfill_from_credit_notes()
        if n:
            print(f"[bootstrap] store_credit backfill: {n} entri issue dibuat")
    except Exception as exc:  # noqa: BLE001
        print(f"[bootstrap] store_credit backfill skip: {exc}")
    # KODE P-10 — SEBELUM sinkron pemasok grup: indeks unik lama per baris dibuang (salinan grup berkode sama), salinan yang
    # kosong ikut kode identitasnya, klaim kode singkat per identitas (setiap start, idempoten). Salinan BARU yang dibuat
    # sinkron di bawah mewarisi kode identitasnya sendiri (`sync_group_entity_suppliers`).
    try:
        await migrate_kode_singkat_pemasok_grup_2026_12_22()
        await lapor_artikel_kode_pendek()
    except Exception as exc:  # noqa: BLE001 — jangan gagalkan startup
        import logging
        logging.getLogger("bootstrap").warning("[KODE] kode singkat bersama pemasok grup dilewati: %s", exc)
    try:   # KODE perbaikan M-3 — penanda pindah varian grade yang terhenti (proses mati) diteruskan saat start
        from services.grade_variant_service import sapu_ganti_varian_macet
        _gvs = await sapu_ganti_varian_macet()
        if _gvs.get("selesai") or _gvs.get("gagal"):
            print(f"[bootstrap] KODE ganti varian grade terhenti diteruskan: {_gvs}")
    except Exception as exc:  # noqa: BLE001 — jangan gagalkan startup
        import logging
        logging.getLogger("bootstrap").warning("[KODE] penyapu ganti varian grade dilewati: %s", exc)
    try:   # GUDANG-2 — kode rak di roll yang penyelarasannya terhenti (proses mati) diteruskan saat start
        from services.location_service import sapu_kode_rak
        _skr = await sapu_kode_rak()
        if _skr.get("roll"):
            print(f"[bootstrap] kode rak di roll disamakan: {_skr}")
    except Exception as exc:  # noqa: BLE001 — jangan gagalkan startup
        import logging
        logging.getLogger("bootstrap").warning("[GUDANG-2] penyelarasan kode rak dilewati: %s", exc)
    try:   # GQ-1 — pesanan yang QC-nya sudah lulus di versi lama tidak tertahan sesudah pemasangan
        from services.qc_pesanan import siapkan_data_lama
        if _n := await siapkan_data_lama():
            print(f"[bootstrap] GQ-1 permintaan QC pesanan lama disiapkan: {_n}")
    except Exception as exc:  # noqa: BLE001 — jangan gagalkan startup; job "Barang Pending Siap" mengulangnya
        import logging
        logging.getLogger("bootstrap").warning("[GQ-1] permintaan QC pesanan lama belum disiapkan: %s", exc)
    # FASE E-7 (E7.2/E7.7) — setiap badan usaha melihat badan usaha grup LAIN sebagai
    # pemasok bertipe "Entitas grup" (jangkar navigasi + dasar pagar PO/SO). Idempotent.
    try:
        from services import group_partner_service as _grp
        _gres = await _grp.sync_group_entity_suppliers(actor_name="bootstrap")
        if any(_gres.values()):
            print(f"[bootstrap] E-7 pemasok entitas grup: {_gres}")
    except Exception as exc:  # noqa: BLE001 — jangan gagalkan startup
        print(f"[bootstrap] sync_group_entity_suppliers skip: {exc}")
    # FASE E-7 (E7.6) — dokumen retur antar-PT lama dilengkapi `pair_id` + `qty_total`.
    try:
        from services import interco_return_service as _icr
        _n = await _icr.backfill_pair_aliases()
        if _n:
            print(f"[bootstrap] E-7 alias pair_id/qty_total retur antar-PT: {_n} dokumen")
    except Exception as exc:  # noqa: BLE001
        print(f"[bootstrap] backfill_pair_aliases skip: {exc}")
    # K-1/K-2 otomatis (2026-09) — Kebersihan Data: EYD nama & nomor telepon pada data lama,
    # dicatat per-record di `data_hygiene_log` (bisa dikembalikan dari Pusat Pengaturan).
    # Dijalankan SETELAH sync pemasok entitas grup agar nama entitas yang baru diganti ikut rapi.
    try:
        from services import data_hygiene_service as _hyg
        _hres = await _hyg.run(trigger="boot", actor="sistem (boot)")
        if _hres.get("changed"):
            print(f"[bootstrap] kebersihan data: {_hres['changed']} record dirapikan {_hres['per_collection']}")
    except Exception as exc:  # noqa: BLE001
        print(f"[bootstrap] data_hygiene skip: {exc}")



async def ensure_indexes() -> None:
    """Index integritas (idempotent). F1b: cegah duplikasi SKU produk."""
    try:
        await db.products.create_index("sku", unique=True, name="uniq_sku")
    except Exception as exc:  # noqa: BLE001 — index sudah ada / data konflik
        print(f"[bootstrap] ensure_indexes products.sku skip: {exc}")
    from services.product_variant_service import ensure_indexes as catalog_indexes
    await catalog_indexes()


async def backfill_product_lifecycle() -> None:
    """FASE F (PS-12) — stempel `lifecycle` pada produk lama (IDEMPOTEN).

    Kenapa `produksi`: seluruh produk yang sudah dipakai transaksi memang SUDAH sah
    dijual/dibeli. `services/rnd_gate.py` juga memperlakukan lifecycle kosong sebagai
    `produksi`, jadi backfill ini hanya membuat datanya EKSPLISIT — tidak mengubah
    perilaku satu pun alur yang sudah berjalan (pagar #2 KN_31 §1).
    """
    try:
        res = await db.products.update_many(
            {"$or": [{"lifecycle": {"$exists": False}}, {"lifecycle": ""}, {"lifecycle": None}]},
            {"$set": {"lifecycle": "produksi"}})
        if getattr(res, "modified_count", 0):
            print(f"[bootstrap] FASE F lifecycle backfill: {res.modified_count} produk "
                  "distempel 'produksi'")
    except Exception as exc:  # noqa: BLE001 — jangan gagalkan startup
        print(f"[bootstrap] backfill_product_lifecycle skip: {exc}")
