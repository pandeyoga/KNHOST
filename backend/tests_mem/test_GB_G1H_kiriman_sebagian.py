"""G1-H (X1-07) — pesanan khusus "Dikirim" hanya bila semua barang pesanan penjualannya terkirim; sebagian = "Dikirim sebagian".

Dulu surat jalan pertama (96 dari 109,36 m) langsung menandai pesanan khusus "Dikirim", lalu "Selesai" saat diterima."""
import pytest

from core_utils import now_iso
from pembantu_g1h import KSC, uid
from test_BTP4_tutup_sisa import _kirim_sebagian, _so, _tutup, siap  # noqa: F401 — pesanan lewat jalur kirim nyata

pytestmark = pytest.mark.anyio


async def _od(db, status="ready", so_id=None):
    od = {"id": uid("od"), "number": f"SORD-{uid('x')[-5:]}", "entity_id": KSC, "status": status, "customer_name": "Uji",
          "linked_sales_order_id": so_id or uid("so"), "items": [], "status_history": [], "created_at": now_iso()}
    await db.special_orders.insert_one(dict(od))
    return od


async def _baca(db, od):
    return await db.special_orders.find_one({"id": od["id"]}, {"_id": 0})


@pytest.mark.parametrize("awal", ["ready", "in_production"])
async def test_kiriman_sebagian_lalu_penuh(klien, db, siap, monkeypatch, awal):
    od = await _od(db, awal)
    k = await _kirim_sebagian(klien, db, siap, monkeypatch, id=od["linked_sales_order_id"], satu_tugas=True,
                              qty=109.36, kirim=96.0, backorder=13.36)
    kini = await _baca(db, od)
    assert kini["status"] == awal
    p = kini["shipping_progress"]
    assert (p["shipped_qty"], p["total_qty"], p["remaining_qty"], p["unit"]) == (96, 109.36, 13.36, "meter")
    catatan = [h["note"] for h in kini["status_history"]]
    assert catatan == ["Dikirim sebagian: 96 dari 109,36 meter. Sisa 13,36 meter belum dikirim."]
    # Kejadian yang sama diproses ulang → tidak menulis riwayat kembar.
    from services import special_order_phase2 as p2
    await p2.on_shipment_dispatched(od["linked_sales_order_id"])
    assert len((await _baca(db, od))["status_history"]) == 1
    # Barang kiriman pertama diterima pelanggan → belum selesai.
    await db.logistics_deliveries.insert_one({"id": uid("dlv"), "order_id": k["so"]["id"], "status": "delivered", "shipment_ids": [k["shp"]["id"]]})
    await p2.on_delivered(k["so"]["id"])
    assert (await _baca(db, od))["status"] == awal
    # Sisa terkirim → Dikirim; penanda sebagian hilang.
    await db.sales_orders.update_one({"id": k["so"]["id"]}, {"$set": {"backorders.0.status": "fulfilled", "backorders.0.backorder_qty": 0}})
    await db.wms_tasks.insert_one({"id": uid("wt"), "flow_type": "outbound", "order_id": k["so"]["id"], "product_id": siap["pid"], "quantity": 13.36,
                                   "picked_qty": 13.36, "shipped_qty": 13.36, "status": "dispatched", "warehouse_id": siap["wid"], "entity_id": KSC})
    from services.fulfillment_status import recompute_so_status
    assert await recompute_so_status(k["so"]["id"]) == "shipped"
    await p2.on_shipment_dispatched(k["so"]["id"])
    kini = await _baca(db, od)
    assert kini["status"] == "shipped" and "shipping_progress" not in kini


async def test_sisa_ditutup_menandai_terkirim(klien, db, siap, monkeypatch):
    od = await _od(db)
    k = await _kirim_sebagian(klien, db, siap, monkeypatch, id=od["linked_sales_order_id"])
    assert (await _baca(db, od))["shipping_progress"]["remaining_qty"] == 60
    r = await _tutup(klien, siap["hs"], k["so"])
    assert r.status_code == 200, r.text
    kini = await _baca(db, od)
    assert kini["status"] == "shipped" and "shipping_progress" not in kini


async def test_data_lama_terkirim_dini_tidak_menjadi_selesai(klien, db, siap, monkeypatch):
    """Pesanan khusus yang sudah telanjur "Dikirim" tidak ikut "Selesai" selama sisa pesanannya belum dikirim."""
    from services import special_order_phase2 as p2
    od = await _od(db, "shipped")
    k = await _kirim_sebagian(klien, db, siap, monkeypatch, id=od["linked_sales_order_id"])
    await db.logistics_deliveries.insert_one({"id": uid("dlv"), "order_id": k["so"]["id"], "status": "delivered", "shipment_ids": [k["shp"]["id"]]})
    await p2.on_delivered(k["so"]["id"])
    assert (await _baca(db, od))["status"] == "shipped"
    assert (await _tutup(klien, siap["hs"], k["so"])).status_code == 200
    await p2.on_delivered(k["so"]["id"])
    assert (await _baca(db, od))["status"] == "done"


async def test_pesanan_selesai_menuntaskan_pesanan_khusus(klien, db, siap, monkeypatch):
    """Pesanan penjualan sudah Selesai sementara pesanan khususnya masih "Siap" (kiriman tidak tercatat) → ikut tuntas."""
    from services import special_order_phase2 as p2
    od = await _od(db)
    await db.sales_orders.insert_one({"id": od["linked_sales_order_id"], "number": "SO-UJI", "entity_id": KSC, "status": "done", "items": []})
    await p2.on_delivered(od["linked_sales_order_id"])
    assert (await _baca(db, od))["status"] == "done"
