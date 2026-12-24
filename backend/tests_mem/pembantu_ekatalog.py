"""Data bersama uji E-katalog (G8-A): dua artikel berkode baru dan lama, harga per pelanggan, stok, dan PO berjalan."""
from __future__ import annotations

import uuid

KSC = "ent_ksc"
PEMASOK = "PT Rahasia Pemasok Majalaya"
#: Teks/angka yang TIDAK BOLEH pernah ada di jawaban server untuk umum.
TERLARANG = {
    "nama pemasok": PEMASOK,
    "id pemasok": "sup_rahasia_g8a",
    "harga modal": "31777",
    "harga modal berpemisah": "31.777",
    "biaya rata-rata": "31888",
    "kode asli baru": "KF-WV26000071-L-RHS",
    "segmen pemasok": "RHS",
    "kode asli lama": "KNWVN0071-I-NAVY",
    "kode pelanggan pada kode lama": "ZQ",
    "kode lama": "WI7071",
    "id produk": "prd_g8a",
    "id artikel": "ptpl_g8a",
    "stok": "4321",
    "stok berpemisah": "4.321",
    "jumlah datang": "8765",
    "nomor PO": "PO-G8A",
    "pelanggan tujuan": "Toko Tujuan Ekatalog",
    "id pelanggan": "cus_g8a",
    "pelanggan lain": "Toko Saingan Ekatalog",
    "harga pelanggan lain": "29.123",
    "harga pelanggan lain polos": "29123",
    "harga umum": "52.000",
    "keterangan dalam": "beli dari gudang belakang",
}


def _produk(akhiran: str, **kw) -> dict:
    d = {"id": f"prd_g8a_{akhiran}", "category": "Woven", "status": "active", "stage": "finished", "base_unit": "yard",
         "price": 52_000, "harga_pokok": 31_777, "cost_price": 31_888, "supplier": PEMASOK, "supplier_id": "sup_rahasia_g8a",
         "supplier_name": PEMASOK, "description": "beli dari gudang belakang", "grade": "A", "gramasi": 205, "lebar": 1.5,
         "media": [], "created_at": "2026-12-01T00:00:00+00:00", "updated_at": "2026-12-01T00:00:00+00:00"}
    d.update(kw)
    return d


async def siapkan(db, akun) -> dict:
    """Isi database uji: sales Ani & Budi, pelanggan tujuan milik Ani, pelanggan lain, barang, harga, stok, PO."""
    ani, budi = await akun("sales"), await akun("sales")
    await db.users.update_one({"id": ani["id"]}, {"$set": {"name": "Ani Sales", "phone": "6281211112222"}})
    ani.update(name="Ani Sales", phone="6281211112222")
    tujuan = {"id": "cus_g8a_tujuan", "code": "ZQ", "name": "Toko Tujuan Ekatalog", "entity_id": KSC, "status": "active",
              "assigned_sales_id": ani["id"], "phone": "6281299990000"}
    lain = {"id": "cus_g8a_lain", "code": "ZL", "name": "Toko Saingan Ekatalog", "entity_id": KSC, "status": "active",
            "assigned_sales_id": budi["id"], "phone": "6281299991111"}
    await db.customers.insert_many([dict(tujuan), dict(lain)])
    await db.suppliers.insert_one({"id": "sup_rahasia_g8a", "name": PEMASOK, "status": "active", "kode_singkat": "RHS"})
    baru = {"template_id": "ptpl_g8a_baru", "template_name": "RAYON SALUR"}
    lama = {"template_id": "ptpl_g8a_lama", "template_name": "TWILL BANGKOK", "category": "Knitting", "base_unit": "kg"}
    barang = [
        _produk("hitam", **baru, sku="KF-WV26000071-L-RHS-001-A", name="RAYON SALUR HITAM", color_name="HITAM",
                color_hex="#111111"),
        _produk("putih", **baru, sku="KF-WV26000071-L-RHS-002-A", name="RAYON SALUR PUTIH", color_name="PUTIH"),
        _produk("merah", **baru, sku="KF-WV26000071-L-RHS-003-A", name="RAYON SALUR MERAH", color_name="MERAH"),
        # mutu selain A tidak ikut katalog
        _produk("hitam_b", **baru, sku="KF-WV26000071-L-RHS-001-B", name="RAYON SALUR HITAM B", color_name="HITAM", grade="B",
                price=20_000),
        _produk("navy_a", **lama, sku="KNWVN0071-I-NAVY-XA-ZQ-XA", legacy_sku="WI7071", name="TWILL BANGKOK NAVY A LOT A",
                color_name="NAVY", variant_attrs={"color": "NAVY", "grade": "A", "lot": "LOT A"}),
        _produk("navy_b", **lama, sku="KNWVN0071-I-NAVY-XA-ZQ-XB", name="TWILL BANGKOK NAVY A LOT B", color_name="NAVY",
                price=48_000, variant_attrs={"color": "NAVY", "grade": "A", "lot": "LOT B"}),
        # milik khusus pelanggan lain
        _produk("khusus", template_id="ptpl_g8a_khusus", template_name="LABEL SAINGAN", sku="KF-WV26000072-L-RHS-001-A",
                name="LABEL SAINGAN HIJAU", color_name="HIJAU", exclusive_customer_id="cus_g8a_lain"),
        _produk("greige", template_id="ptpl_g8a_greige", template_name="GREIGE MENTAH", sku="KF-WV26000073-L-RHS",
                name="GREIGE MENTAH", stage="grey"),
        _produk("bs", sku="BSK-G8A", name="BS KILOAN CAMPUR", bs_kiloan=True, price=0),
        _produk("mati", template_id="ptpl_g8a_mati", template_name="SUDAH MATI", sku="KF-WV26000074-L-RHS-001-A",
                name="SUDAH MATI", status="inactive"),
    ]
    await db.products.insert_many([dict(p) for p in barang])
    await db.customer_prices.insert_many([
        {"id": "cp_g8a_1", "entity_id": KSC, "customer_id": tujuan["id"], "product_id": "prd_g8a_hitam", "sell_price": 47_500,
         "status": "active", "created_at": "2026-12-01T00:00:00+00:00"},
        {"id": "cp_g8a_2", "entity_id": KSC, "customer_id": lain["id"], "product_id": "prd_g8a_hitam", "sell_price": 29_123,
         "status": "active", "created_at": "2026-12-01T00:00:00+00:00"}])
    wh = await db.warehouses.find_one({"status": {"$ne": "inactive"}}, {"_id": 0, "id": 1})
    await db.inventory_balances.insert_one(
        {"id": f"bal_g8a_{uuid.uuid4().hex[:6]}", "product_id": "prd_g8a_hitam", "warehouse_id": wh["id"],
         "owner_entity_id": KSC, "available_qty": 4321, "roll_count": 40, "on_hand_roll_count": 40})
    await db.purchase_orders.insert_many([
        {"id": "po_g8a_1", "po_number": "PO-G8A-0001", "entity_id": KSC, "status": "sent", "supplier_name": PEMASOK,
         "expected_delivery_date": "2099-03-15", "items": [{"product_id": "prd_g8a_putih", "quantity": 8765}]},
        # terikat pesanan pelanggan lain → bukan barang yang bisa ditawarkan
        {"id": "po_g8a_2", "po_number": "PO-G8A-0002", "entity_id": KSC, "status": "sent", "supplier_name": PEMASOK,
         "expected_delivery_date": "2099-05-15", "source_so_ids": ["so_lain"],
         "items": [{"product_id": "prd_g8a_merah", "quantity": 8765}]}])
    return {"ani": ani, "budi": budi, "tujuan": tujuan, "lain": lain}


def isian(**kw) -> dict:
    d = {"judul": "Koleksi Januari", "catatan": "Bahan siap kirim.", "customer_id": "", "dengan_harga": False,
         "kontak_nama": "Ani", "kontak_wa": "0812-1111-2222",
         "barang": [{"artikel": "ptpl_g8a_baru"}, {"artikel": "ptpl_g8a_lama"}], "bagian": [], "kategori": []}
    d.update(kw)
    return d


def token_dari(j: dict) -> str:
    return j["tautan"].rsplit("/", 1)[-1]
