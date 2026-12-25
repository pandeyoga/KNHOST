"""G7-T3 butir 7 dan 8 — penerimaan bertahap atas PO yang sama: baris riwayat hanya lahir bila status PO benar-benar berpindah."""
from __future__ import annotations

import pytest

from core_utils import now_iso
from pembantu_bsk import uid

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"


async def _po(db):
    pid, wid, po = uid("prd"), uid("wh"), uid("po")
    await db.products.insert_one({"id": pid, "name": "Kain Uji", "sku": f"SKU-{pid}", "base_unit": "meter", "harga_pokok": 10_000,
                                  "price": 15_000, "is_active": True})
    await db.warehouses.insert_one({"id": wid, "name": "Gudang Uji", "entity_id": KSC, "is_active": True})
    await db.purchase_orders.insert_one({
        "id": po, "po_number": f"PO/{po[-6:]}", "entity_id": KSC, "status": "pending", "supplier_id": "s", "supplier_name": "S",
        "warehouse_id": wid, "tax_mode": "non_ppn", "total_amount": 1e6, "grand_total": 1e6, "created_at": now_iso(),
        "items": [{"line_id": "L1", "product_id": pid, "unit": "meter", "quantity": 100.0, "price": 10_000, "line_total": 1e6,
                   "received_qty": 0.0}]})
    return po, pid, wid


async def _terima(klien, h, db, po, pid, wid, qty):
    tid = uid("tsk")
    await db.wms_tasks.insert_one({
        "id": tid, "flow_type": "inbound", "status": "qc_check", "po_id": po, "po_number": f"PO/{po[-6:]}", "product_id": pid,
        "warehouse_id": wid, "entity_id": KSC, "quantity": qty, "received_qty": qty, "unit": "meter", "legacy_in_flight": True,
        "supplier_dn_number": f"SJ-{tid[-6:]}", "created_at": now_iso()})
    r = await klien.post(f"/api/inbound/tasks/{tid}/complete", headers=h, json={})
    assert r.status_code == 200, r.text
    d = await db.purchase_orders.find_one({"id": po}, {"_id": 0, "status": 1, "items.received_qty": 1})
    ev = await db.doc_events.find({"doc_id": po}, {"_id": 0, "from": 1, "to": 1, "dari": 1, "ke": 1}).to_list(None)
    return d["status"], d["items"][0]["received_qty"], len(ev)


async def test_penerimaan_berikutnya_tidak_menambah_baris_riwayat(klien, kepala_admin, db):
    po = await _po(db)
    st, qty, awal = await _terima(klien, kepala_admin, db, *po, 40)
    assert (st, qty) == ("partial", 40) and awal
    assert await _terima(klien, kepala_admin, db, *po, 20) == ("partial", 60, awal)
    assert await _terima(klien, kepala_admin, db, *po, 20) == ("partial", 80, awal)
    assert await _terima(klien, kepala_admin, db, *po, 20) == ("completed", 100, awal + 1)


@pytest.mark.parametrize("disela,akhir", [
    ({"status": "cancelled"}, "cancelled"),                 # dibatalkan orang lain
    ({"status": "waiting_approval"}, "waiting_approval"),   # diubah, menunggu persetujuan lagi
    ({"items.0.received_qty": 100.0}, "completed"),         # penerimaan lain melengkapi
    ({"items.0.quantity": 40.0}, "completed"),              # jumlah pesanannya diturunkan
])
async def test_po_berubah_di_sela_hitungan_status(db, monkeypatch, disela, akhir):
    """Status dari jumlah diterima hanya ditulis di atas isi yang dihitung; isinya berubah di sela → dihitung ulang."""
    from routers import purchase_orders as rpo
    po, *_ = await _po(db)
    await db.purchase_orders.update_one({"id": po}, {"$set": {"items.0.received_qty": 40.0}})
    asli, sekali = rpo.get_effective_settings, [disela]

    async def atur(*a, **k):
        if sekali:
            await db.purchase_orders.update_one({"id": po}, {"$set": sekali.pop()})
        return await asli(*a, **k)
    monkeypatch.setattr(rpo, "get_effective_settings", atur)
    await rpo.recompute_po_status(po)
    assert (await db.purchase_orders.find_one({"id": po}))["status"] == akhir
