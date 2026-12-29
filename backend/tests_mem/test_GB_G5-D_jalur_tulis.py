"""G5-D — dokumen untuk barang ke-2.001 dan seterusnya tetap bernama dan diterima.

Dulu beberapa layanan memuat 2.000 barang pertama saja lalu mencari barang dokumennya di situ: tugas ambil terbit tanpa
nama, permintaan beli dan permintaan penawaran ditolak "Produk tidak ditemukan"."""
from types import SimpleNamespace

import pytest

from core_utils import new_id, now_iso

BANYAK = 2300
AKHIR = "prd_g5d_02299"


@pytest.fixture(scope="module")
async def banyak_barang(aplikasi, db):
    await db.products.insert_many([{
        "id": f"prd_g5d_{i:05d}", "sku": f"G5D-{i:05d}", "name": f"Kain Uji {i:05d}", "category": "Katun",
        "base_unit": "kg" if i == BANYAK - 1 else "yard", "price": 50000, "harga_pokok": 30000,
        "status": "active", "stage": "sales", "created_at": now_iso()} for i in range(BANYAK)])
    return AKHIR


async def test_tugas_ambil_bernama_untuk_barang_paling_akhir(banyak_barang, db):
    from services.fulfillment_status import create_outbound_tasks_for_order
    wh = await db.warehouses.find_one({}, {"_id": 0, "id": 1})
    oid = new_id("so")
    await db.sales_orders.insert_one({
        "id": oid, "number": "SO-G5D-1", "entity_id": "ent_ksc", "status": "confirmed", "customer_name": "Toko Uji",
        "items": [{"product_id": AKHIR, "quantity": 10, "unit": "kg"}],
        "allocations": [{"id": "al1", "product_id": AKHIR, "warehouse_id": wh["id"], "quantity": 10}]})
    tugas = await create_outbound_tasks_for_order(oid, "Uji")
    assert [(t["sku"], t["product_name"], t["unit"]) for t in tugas] == [("G5D-02299", "Kain Uji 02299", "kg")]


async def test_permintaan_beli_dan_penawaran_menerima_barang_paling_akhir(banyak_barang):
    from services.purchase_requisition_service import _enrich_items
    from services.rfq_service import build_items_from_products
    baris, _ = await _enrich_items([SimpleNamespace(product_id=AKHIR, quantity=5, unit="kg", est_price=0)], "ent_ksc")
    assert (baris[0]["sku"], baris[0]["unit"]) == ("G5D-02299", "kg")
    assert (await build_items_from_products([{"product_id": AKHIR, "quantity": 5}]))[0]["product_name"] == "Kain Uji 02299"
    with pytest.raises(ValueError):   # barang yang memang tidak ada tetap ditolak
        await build_items_from_products([{"product_id": "prd_tidak_ada", "quantity": 5}])


async def test_papan_dan_daftar_roll_bernama(banyak_barang, db, klien, kepala_admin):
    wh = await db.warehouses.find_one({}, {"_id": 0, "id": 1})
    await db.inventory_rolls.insert_one({
        "id": "roll_g5d", "roll_no": "RL-G5D", "product_id": AKHIR, "warehouse_id": wh["id"], "owner_entity_id": "ent_ksc",
        "status": "available", "length_initial": 25, "length_remaining": 25, "unit": "kg", "created_at": now_iso()})
    papan = (await klien.get("/api/inventory/status-board", headers=kepala_admin, params={"product_id": AKHIR})).json()
    assert papan[0]["product_name"] == "Kain Uji 02299"
    from services.costing_service import wac_all
    assert AKHIR in {r["product_id"] for r in await wac_all("ent_ksc")}


async def test_isi_kategori_pesanan_lama_memakai_satuan_barangnya(banyak_barang, db):
    import bootstrap
    await db.sales_orders.insert_many([
        {"id": "so_g5d_kg", "number": "SO-LAMA-KG", "entity_id": "ent_ksc", "status": "done",
         "items": [{"product_id": AKHIR, "quantity": 12.5, "unit": "kg"}]},
        {"id": "so_g5d_mtr", "number": "SO-LAMA-M", "entity_id": "ent_ksc", "status": "done",
         "items": [{"product_id": "prd_g5d_02298", "quantity": 100, "unit": "meter"}]},
        {"id": "so_g5d_asing", "number": "SO-LAMA-X", "entity_id": "ent_ksc", "status": "done",
         "items": [{"product_id": "prd_tidak_ada", "quantity": 7, "unit": "kg"}]}])
    await bootstrap.backfill_so_line_category()
    await bootstrap.backfill_so_line_cost()
    kg = (await db.sales_orders.find_one({"id": "so_g5d_kg"}))["items"][0]
    assert (kg["base_unit"], kg["base_quantity"], kg["category"], kg["unit_cost"]) == ("kg", 12.5, "Katun", 30000)
    mtr = (await db.sales_orders.find_one({"id": "so_g5d_mtr"}))["items"][0]
    assert mtr["base_unit"] == "yard" and mtr["base_quantity"] == pytest.approx(109.36, abs=0.02)
    asing = (await db.sales_orders.find_one({"id": "so_g5d_asing"}))["items"][0]   # tidak ditebak
    assert "base_unit" not in asing and "category" not in asing and "unit_cost" not in asing
