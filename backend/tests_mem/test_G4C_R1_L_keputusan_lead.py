"""G4-C putaran perbaikan 1 — keputusan lead:

* L1 (U6, rancangan §5.13 F9) — `GET /marketing/vendor-options` = pemasok non-produk + pemasok produk yang PERNAH ditagih
  kampanye (tagihan `campaign_expense`); pemasok produk lain tidak ditawarkan.
* L2 (T1) — empat pintu pembelian yang dulu menjawab 400 (kontrak, barang pemasok, retur beli, sampel R&D) menolak pemasok
  non-produk dengan 409 berkalimat, dan retur beli lewat `po_id` (pemasok diturunkan dari PO) juga dipagari (probe P5).
"""
import pytest
from fastapi import HTTPException

from core_utils import now_iso

KSC = "ent_ksc"


@pytest.fixture(scope="module")
async def data(klien, kepala_admin, db):
    vid = (await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Agensi Iklan R1"})).json()["id"]
    await db.suppliers.insert_many([
        {"id": "sup_l_kampanye", "name": "Percetakan Lama", "entity_id": KSC, "status": "active", "created_at": now_iso()},
        {"id": "sup_l_kain", "name": "Pabrik Kain L", "entity_id": KSC, "status": "active", "created_at": now_iso()}])
    await db.vendor_bills.insert_one({"id": "vb_l_kamp", "bill_type": "campaign_expense", "supplier_id": "sup_l_kampanye",
                                      "entity_id": KSC, "status": "posted", "grand_total": 1000, "created_at": now_iso()})
    await db.purchase_orders.insert_one({"id": "po_l_atk", "supplier_id": vid, "supplier_name": "Agensi Iklan R1",
                                         "status": "completed", "entity_id": KSC, "warehouse_id": "wh_l", "items": [],
                                         "created_at": now_iso()})
    return {"vid": vid}


async def test_G4C_R1_L1_opsi_vendor_kampanye_sesuai_rancangan(klien, kepala_admin, data):
    rows = (await klien.get("/api/marketing/vendor-options", headers=kepala_admin)).json()
    ids = [r["id"] for r in rows]
    assert data["vid"] in ids and "sup_l_kampanye" in ids and "sup_l_kain" not in ids, rows
    assert ids.index(data["vid"]) < ids.index("sup_l_kampanye")           # non-produk didahulukan


def _409(e):
    return e.value.status_code == 409 and "pemasok non-produk" in str(e.value.detail)


async def test_G4C_R1_L2_empat_pintu_409(data):
    from schemas_purchasing import PurchaseReturnCreate
    from services import contract_service as cs
    from services import purchase_return_service as prt
    from services import rnd_sample_service as rss
    from services import supplier_item_service as sis
    vid = data["vid"]
    with pytest.raises(HTTPException) as e:
        await cs._partner_snapshot("purchase", vid)
    assert _409(e)
    with pytest.raises(HTTPException) as e:
        await sis._supplier_snapshot(vid)
    assert _409(e)
    with pytest.raises(HTTPException) as e:
        await prt.create_purchase_return(PurchaseReturnCreate(supplier_id=vid, items=[], warehouse_id="wh_l"), "uji")
    assert _409(e)
    with pytest.raises(HTTPException) as e:
        await rss._supplier_snapshot(vid)
    assert _409(e)


async def test_G4C_R1_L2_retur_beli_lewat_po_dipagari(klien, kepala_admin, data):
    from schemas_purchasing import PurchaseReturnCreate
    from services import purchase_return_service as prt
    with pytest.raises(HTTPException) as e:
        await prt.create_purchase_return(PurchaseReturnCreate(po_id="po_l_atk", items=[], warehouse_id="wh_l"), "uji")
    assert _409(e)
    r = await klien.post("/api/purchase-returns", headers=kepala_admin,
                         json={"po_id": "po_l_atk", "warehouse_id": "wh_l",
                               "items": [{"product_id": "prd_l", "quantity": 1}]})
    assert r.status_code == 409 and "pemasok non-produk" in r.text, r.text
