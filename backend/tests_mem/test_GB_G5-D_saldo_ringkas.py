"""G5-D — layar Stok menerima kolom yang dibacanya saja; angkanya sama persis dengan daftar lengkap."""
import json

import pytest

KSC = "ent_ksc"
SALDO = "/api/inventory/balances"
WAJIB = ("id", "sku", "product_name", "base_unit", "product_id", "warehouse_id", "warehouse_name", "warehouse_city",
         "owner_entity_id", "owner_entity_name", "on_hand_qty", "reserved_qty", "available_qty")
LAIN = ("committed_qty", "picked_qty", "packed_qty", "hold_qty", "quarantine_qty", "blocked_qty", "damaged_qty", "wip_qty",
        "subcon_qty", "on_hand_roll_count", "roll_count")


@pytest.fixture(scope="module")
async def isi(aplikasi, db):
    gudang = await db.warehouses.find_one({"is_active": {"$ne": False}}, {"_id": 0, "id": 1})
    if not gudang:
        gudang = {"id": "wh_g5ds"}
        await db.warehouses.insert_one({**gudang, "name": "Gudang G5DS", "is_active": True})
    await db.products.insert_many([{"id": f"prod_g5ds_{n}", "sku": f"G5DS-{n}", "name": f"Kain Saldo {n}", "base_unit": "kg", "status": "active"} for n in range(12)])
    nol = {k: 0.0 for k in ("in_transit_qty", "in_transit_sales_qty", "in_transit_transfer_qty", "in_transit_inbound_qty", "makloon_locked_qty", *LAIN)}
    await db.inventory_balances.insert_many([
        {**nol, "id": f"bal_g5ds_{n}", "product_id": f"prod_g5ds_{n}", "warehouse_id": gudang["id"], "owner_entity_id": KSC, "on_hand_qty": 100.0 + n,
         "available_qty": 90.0 + n, "reserved_qty": 10.0, "hold_qty": 1.5 if n % 4 == 0 else 0.0, "on_hand_roll_count": n, "roll_count": n,
         "roll_counts": {k: n for k in nol}, "updated_at": "2026-12-01T00:00:00+00:00"} for n in range(12)])
    yield
    await db.products.delete_many({"id": {"$regex": "^prod_g5ds_"}})
    await db.inventory_balances.delete_many({"id": {"$regex": "^bal_g5ds_"}})


async def test_kolom_layar_sama_angkanya_dan_jauh_lebih_kecil(isi, klien, kepala_admin):
    kepala = {**kepala_admin, "X-Entity-Id": KSC}
    penuh = await klien.get(SALDO, headers=kepala, params={"owner_entity_id": KSC})
    layar = await klien.get(SALDO, headers=kepala, params={"owner_entity_id": KSC, "ringkas": 1})
    assert penuh.status_code == layar.status_code == 200, layar.text
    a, b = ({r["id"]: r for r in x.json()} for x in (penuh, layar))
    assert set(a) == set(b) and sum(k.startswith("bal_g5ds_") for k in b) == 12
    assert penuh.headers["x-total-count"] == layar.headers["x-total-count"]
    for i, r in b.items():
        assert {k: r.get(k) for k in WAJIB} == {k: a[i].get(k) for k in WAJIB}
        assert {k: r.get(k) or 0 for k in LAIN} == {k: a[i].get(k) or 0 for k in LAIN}   # yang nol tidak dikirim
        assert (r.get("supplier_codes") or []) == (a[i].get("supplier_codes") or [])
    uji = [r for i, r in b.items() if i.startswith("bal_g5ds_")]
    assert len(json.dumps(uji)) / len(uji) < 480   # 2.000 baris tetap di bawah 1 MB
    assert "roll_counts" in a["bal_g5ds_1"]          # pemanggil lama tetap menerima daftar lengkap
