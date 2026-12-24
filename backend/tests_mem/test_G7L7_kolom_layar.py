"""G7-L7 — kolom tambahan untuk layar: satuan pada laporan gudang, nomor yang terbaca pada jejak dokumen.

Angka lama (stok, kapasitas, persen terpakai) tidak berubah; yang bertambah hanya satuan per produk dan stok per satuan.
"""
from __future__ import annotations

import pytest

from db import db
from services import doc_refs_service as refs

pytestmark = pytest.mark.anyio


async def _isi_gudang():
    await db.warehouses.insert_one({"id": "wh_g7l7", "name": "Gudang Uji G7L7", "city": "Bandung",
                                    "zones": [{"racks": [{"bins": [{"capacity_rolls": 0, "capacity": 1000}]}]}]})
    await db.products.insert_many([
        {"id": "prd_g7l7_y", "name": "Kain yard", "sku": "G7Y", "base_unit": "yard", "price": 1000},
        {"id": "prd_g7l7_k", "name": "Kain kilo", "sku": "G7K", "base_unit": "kg", "price": 2000}])
    await db.inventory_balances.insert_many([
        {"id": f"bal_g7l7_{i}", "entity_id": "ent_ksc", "owner_entity_id": "ent_ksc", "warehouse_id": "wh_g7l7", "product_id": p,
         "on_hand_qty": q, "available_qty": q, "reserved_qty": 0} for i, (p, q) in enumerate(
            [("prd_g7l7_y", 120.5), ("prd_g7l7_k", 30.0)])])


async def test_stok_gudang_ditulis_per_satuan(klien, kepala_admin):
    await _isi_gudang()
    r = await klien.get("/api/reports/warehouse-utilization", headers=kepala_admin)
    assert r.status_code == 200, r.text
    g = next(x for x in r.json() if x["warehouse_id"] == "wh_g7l7")
    assert g["on_hand_by_unit"] == {"yard": 120.5, "kg": 30.0}
    assert g["on_hand_qty"] == 150.5          # angka lama tetap

    r = await klien.get("/api/reports/stock-aging?days_threshold=0", headers=kepala_admin)
    assert r.status_code == 200, r.text
    satuan = {x["product_id"]: x["unit"] for x in r.json() if x["warehouse_id"] == "wh_g7l7"}
    assert satuan == {"prd_g7l7_y": "yard", "prd_g7l7_k": "kg"}


@pytest.mark.parametrize("jenis,dok,nomor", [
    ("sales_order", {"id": "so_x", "number": "KSC/SO-1"}, "KSC/SO-1"),
    ("cycle_count", {"id": "cc_x", "name": "Opname akhir bulan"}, "Opname akhir bulan"),
    ("payment_plan", {"id": "pp_x", "doc_number": "KSC/PO-9"}, "KSC/PO-9"),
    ("cycle_count", {"id": "cc_y"}, "cc_y"),
])
def test_nomor_jejak_terbaca(jenis, dok, nomor):
    assert refs.number_of(jenis, dok) == nomor
