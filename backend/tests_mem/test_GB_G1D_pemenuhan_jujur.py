"""G1-D / SO-01 (gelombang besar) — layar pemenuhan hanya menawarkan kain yang benar-benar bisa dipakai.

Hitungan tangan (produk baru, PT ent_ksc, pesanan butuh 500 yard):
  gudang aktif: roll 300 (100 di antaranya sudah dipesan untuk dipotong) + roll 200 = 400 yard bebas;
  gudang nonaktif: 200 yard (0 yang ditawarkan); roll yang sedang dipindahkan: 70 yard (0 yang ditawarkan);
  dicadangkan untuk makloon, belum terkunci di roll: 50 yard → tersedia = 400 − 50 = 350 (dulu layar menulis 600).

    python -m pytest backend/tests_mem/test_GB_G1D_pemenuhan_jujur.py -n 0 -q
"""
from __future__ import annotations

import uuid

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio
KSC, KANDA = "ent_ksc", "ent_kanda"


async def _roll(db, pid, wid, panjang, owner=KSC, dipesan=0, pindah=False):
    rid = f"roll_{uuid.uuid4().hex[:8]}"
    await db.inventory_rolls.insert_one({
        "id": rid, "roll_no": rid[-6:].upper(), "product_id": pid, "warehouse_id": wid, "owner_entity_id": owner,
        "status": "available", "lot": "L1", "grade": "A", "unit": "yard", "length_initial": panjang,
        "length_remaining": panjang, "length_reserved": dipesan,
        "length_reservations": [{"id": "rsv1", "qty": dipesan, "status": "reserved",
                                 "ref": {"type": "sales_order", "id": "so_lain"}}] if dipesan else [],
        "active_movement": {"id": "pa1"} if pindah else None,
        "received_date": "2026-01-01", "created_at": "2026-01-01T00:00:00+00:00"})
    from services.roll_service import rebuild_balance
    await rebuild_balance(pid, wid, owner)
    return rid


@pytest.fixture(scope="module")
async def pesanan(db, aplikasi):
    pid = f"prd_{uuid.uuid4().hex[:8]}"
    await db.products.insert_one({"id": pid, "sku": pid, "name": "Kain Uji Jujur", "base_unit": "yard", "status": "active",
                                  "price": 10_000, "created_at": now_iso()})
    aktif, mati = f"wh_{uuid.uuid4().hex[:8]}", f"wh_{uuid.uuid4().hex[:8]}"
    for wid, on in ((aktif, True), (mati, False)):
        await db.warehouses.insert_one({"id": wid, "code": wid, "name": wid, "city": "Bandung", "active": on,
                                        "roles": ["storage"], "entity_ids": [KSC], "sharing_mode": "shared"})
    r = {"besar": await _roll(db, pid, aktif, 300, dipesan=100), "kecil": await _roll(db, pid, aktif, 200),
         "mati": await _roll(db, pid, mati, 200), "pindah": await _roll(db, pid, aktif, 70, pindah=True),
         "kanda_mati": await _roll(db, pid, mati, 800, owner=KANDA)}
    await db.material_reservations.insert_one({"id": f"mr_{pid}", "product_id": pid, "owner_entity_id": KSC, "qty": 50,
                                               "locked_qty": 0, "status": "active"})
    so = {"id": f"so_{pid}", "number": f"SO-{pid}", "entity_id": KSC, "customer_id": "c1", "customer_name": "Toko",
          "customer_city": "Kota Bandung", "status": "waiting_stock", "created_at": now_iso(), "allocations": [],
          "has_backorder": True,
          "items": [{"product_id": pid, "sku": pid, "product_name": "Kain Uji Jujur", "quantity": 500, "unit": "yard",
                     "base_quantity": 500, "base_unit": "yard", "reserved_qty": 0, "backorder_qty": 500}],
          "backorders": [{"id": "bo1", "product_id": pid, "product_name": "Kain Uji Jujur", "entity_id": KSC,
                          "backorder_qty": 500, "reserved_qty": 0, "requested_qty": 500, "status": "waiting_stock"}]}
    await db.sales_orders.insert_one(dict(so))
    return {"pid": pid, "aktif": aktif, "mati": mati, "so": so, **r}


async def test_panduan_pemenuhan_memakai_stok_tersedia_yang_sama(aplikasi, pesanan):
    from services import fulfillment_wizard_service as wiz
    item = (await wiz.analyze(pesanan["so"]["id"], [KSC]))["items"][0]
    assert item["own_available"] == 350
    assert [(w["warehouse_id"], w["available_qty"]) for w in item["own_warehouses"]] == [(pesanan["aktif"], 350)]
    assert item["other_entities"] == []                       # 800 yard PT lain ada di gudang nonaktif
    assert item["recommendation"] == "pengadaan" and item["qty_needed"] == 500


async def test_rencana_pemenuhan_rincian_gudang_dan_roll_sama_dengan_totalnya(aplikasi, pesanan):
    from services import fulfillment_plan_service as fps
    baris = (await fps.plan_options(pesanan["so"]))["lines"][0]
    assert baris["own_available"] == 350
    assert [(w["warehouse_id"], w["available_qty"]) for w in baris["own_by_warehouse"]] == [(pesanan["aktif"], 350)]
    assert {r["id"]: r["length_remaining"] for r in baris["own_rolls"]} == {pesanan["besar"]: 200, pesanan["kecil"]: 200}


async def test_roll_pilihan_di_gudang_nonaktif_ditolak(aplikasi, pesanan):
    from services import fulfillment_plan_service as fps
    from services.fulfillment_decision_service import FulfillmentError
    opts = await fps.plan_options(pesanan["so"])
    with pytest.raises(FulfillmentError, match="sudah tidak tersedia"):
        fps._validate([{"product_id": pesanan["pid"], "stock_qty": 100, "stock_roll_ids": [pesanan["mati"]]}], opts)


async def test_panduan_pemenuhan_menghitung_dalam_satuan_dasar(aplikasi, db, pesanan):
    """340 meter = 371,83 yard: stok 350 yard TIDAK cukup (dulu 350 ≥ 340 dianggap cukup)."""
    from services import fulfillment_wizard_service as wiz
    so = {**pesanan["so"], "id": "so_meter", "number": "SO-METER"}
    so["items"] = [{**so["items"][0], "quantity": 340, "unit": "meter", "base_quantity": 371.83}]
    await db.sales_orders.insert_one(dict(so))
    item = (await wiz.analyze("so_meter", [KSC]))["items"][0]
    assert item["qty_needed"] == 371.83 and item["unit"] == "yard" and item["recommendation"] == "pengadaan"


async def test_gudang_tujuan_pembelian_mengenali_kota_yang_ditulis_berbeda(aplikasi, db, pesanan):
    from services import fulfillment_wizard_service as wiz
    await db.warehouses.insert_one({"id": "wh_mdn", "code": "MDN", "name": "Gudang Medan", "city": "Medan", "active": True,
                                    "roles": ["storage"], "entity_ids": [KSC], "sharing_mode": "shared"})
    assert await wiz._pr_warehouse_for_so({"entity_id": KSC, "customer_city": "Kota Medan", "allocations": []}) == "wh_mdn"
