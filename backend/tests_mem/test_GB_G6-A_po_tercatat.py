"""G6-A — PO yang dibuat dari halaman Permintaan Pembelian (atau RFQ) untuk pesanan khusus tercatat di pesanannya.

Dulu hanya tombol realisasi di pesanan yang menulis tautan itu: lewat halaman PR pesanannya tetap "Terkonfirmasi",
penerimaan barangnya tidak pernah menandai Siap, dan surat jalannya tidak lahir."""
import pytest

from core_utils import now_iso
from pembantu_g1h import KSC, _kain, buat_dunia, pesanan, tanpa_rujukan_roll, uid

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module")
async def d(db):
    d = await buat_dunia(db)
    d["sup"] = uid("sup")
    await db.suppliers.insert_one({"id": d["sup"], "name": "Pemasok Uji G6-A", "code": "PUG6", "entity_id": KSC,
                                   "status": "active", "lead_time_days": 7, "created_at": now_iso()})
    return d


@pytest.fixture(autouse=True)
def _tanpa_roll(monkeypatch):
    tanpa_rujukan_roll(monkeypatch)


async def warna_beli(db) -> str:
    """Satu warna yang dibeli jadi dari pemasok (artikelnya bukan artikel makloon)."""
    v, tpl = uid("v"), uid("tplb")
    await db.product_templates.insert_one({"id": tpl, "name": f"Artikel beli {tpl[-4:]}", "stage": "finished", "fabric_type": "woven",
                                           "base_unit": "yard", "status": "active", "restock_source": {"mode": "supplier"},
                                           "created_at": now_iso()})
    await db.products.insert_one(_kain(v, "finished", tpl))
    return v


async def pesanan_beli(db, d):
    """Pesanan khusus satu barang; pemenang sample-nya pemasok, bukan mitra makloon."""
    od = await pesanan(db, d, {"v": await warna_beli(db), "k": "", "mitra": d["sup"], "tarif": 9000})
    await db.md_samples.update_one({"special_order_id": od["id"]}, {"$set": {
        "decision.partner_kind": "supplier", "decision.supplier_name": "Pemasok Uji G6-A", "decision.process_type": ""}})
    return od


async def _pr_siap(db, d, od):
    """PR jalur beli milik pesanan khusus, sudah disetujui, menunggu dibuatkan PO di halaman Permintaan Pembelian."""
    from services import special_order_fulfillment as ful
    pr = await ful.ensure_pr(od, (await ful.needs(od))[0], "purchase", {"name": "Uji"}, d["wh"], est_price=9000)
    await db.purchase_requisitions.update_one({"id": pr["id"]}, {"$set": {"status": "approved"}})
    return pr


async def _segar(db, od):
    return await db.special_orders.find_one({"id": od["id"]}, {"_id": 0})


async def test_po_dari_halaman_pr_tercatat_di_pesanan(klien, kepala_admin, db, d):
    od = await pesanan_beli(db, d)
    pr = await _pr_siap(db, d, od)
    r = await klien.post(f"/api/purchase-requisitions/{pr['id']}/realize-po", headers=kepala_admin,
                         json={"supplier_id": d["sup"], "expected_delivery_date": "2027-01-20"})
    assert r.status_code == 200, r.text
    po, kunci = r.json()["po"], od["items"][0]["id"]
    simpan = await db.purchase_orders.find_one({"id": po["id"]}, {"_id": 0})
    assert (simpan["special_order_id"], simpan["special_order_item_id"]) == (od["id"], kunci)
    assert simpan["exclusive_customer_id"] == d["cust"]
    kini = await _segar(db, od)
    st = kini["fulfillment"][kunci]
    assert [(x["type"], x["id"]) for x in st["docs"]] == [("po", po["id"])] and st["status"] == "realized"
    assert kini["status"] == "in_production" and kini["linked_po_id"] == po["id"]
    # tombol realisasi di pesanan sesudahnya: menemukan PO itu, tidak membuat yang kedua dan tidak mencatat dua kali
    r = await klien.post(f"/api/special-orders/{od['id']}/fulfillment/{kunci}/realize", headers=kepala_admin,
                         json={"warehouse_id": d["wh"]})
    assert r.status_code == 200, r.text
    assert await db.purchase_orders.count_documents({"special_order_id": od["id"]}) == 1
    assert len((await _segar(db, od))["fulfillment"][kunci]["docs"]) == 1


async def test_po_gabungan_dua_pesanan_tercatat_di_keduanya_dan_siap_bersama(klien, kepala_admin, db, d):
    """Satu PO untuk dua pesanan khusus: keduanya mencatat PO itu, dan keduanya menjadi Siap saat barangnya diterima."""
    from routers.purchase_orders import recompute_po_status
    a, b = await pesanan_beli(db, d), await pesanan_beli(db, d)
    prs = [await _pr_siap(db, d, od) for od in (a, b)]
    r = await klien.post("/api/purchase-requisitions/realize-many", headers=kepala_admin,
                         json={"pr_refs": [{"pr_id": p["id"]} for p in prs], "supplier_id": d["sup"]})
    assert r.status_code == 200, r.text
    po = await db.purchase_orders.find_one({"id": r.json()["po"]["id"]}, {"_id": 0})
    assert sorted(po["special_order_ids"]) == sorted([a["id"], b["id"]])
    for od in (a, b):
        kini = await _segar(db, od)
        assert kini["status"] == "in_production"
        assert [x["id"] for x in kini["fulfillment"][od["items"][0]["id"]]["docs"]] == [po["id"]]
    await db.purchase_orders.update_one({"id": po["id"]}, {"$set": {
        "items": [{**it, "received_qty": it["quantity"]} for it in po["items"]]}})
    await recompute_po_status(po["id"])
    assert [(await _segar(db, od))["status"] for od in (a, b)] == ["ready", "ready"]


async def test_po_dari_rfq_tercatat_di_pesanan(klien, kepala_admin, db, d):
    from services import rfq_service as rfq
    od = await pesanan_beli(db, d)
    pr = await _pr_siap(db, d, od)
    pid = pr["items"][0]["product_id"]
    dok = {"id": uid("rfq"), "rfq_number": "KSC/RFQ-G6A", "entity_id": KSC, "status": "open", "warehouse_id": d["wh"],
           "pr_id": pr["id"], "pr_number": pr["number"], "needed_by_date": "2027-01-20", "timeline": [],
           "items": [{"line_id": "l1", "product_id": pid, "sku": "G6A", "product_name": "Kain", "quantity": 100, "unit": "yard"}],
           "suppliers": [{"supplier_id": d["sup"], "supplier_name": "Pemasok Uji G6-A", "quote_status": "quoted",
                          "lines": [{"line_id": "l1", "price": 9100}]}], "created_at": now_iso()}
    await db.rfqs.insert_one(dict(dok))
    hasil = await rfq.award_rfq(dok, "full", d["sup"], [], {"name": "Uji", "id": "user_admin_01"})
    po = hasil["pos"][0]
    kini = await _segar(db, od)
    assert [x["id"] for x in kini["fulfillment"][od["items"][0]["id"]]["docs"]] == [po["id"]]
    assert kini["status"] == "in_production"
    assert (await db.purchase_orders.find_one({"id": po["id"]}, {"_id": 0}))["special_order_id"] == od["id"]


async def test_pr_biasa_tidak_membawa_tautan(klien, kepala_admin, db, d):
    v = await warna_beli(db)
    from schemas import PurchaseRequisitionCreate, PurchaseRequisitionItem
    from services import purchase_requisition_service as prsvc
    pr = await prsvc.create_requisition(PurchaseRequisitionCreate(
        items=[PurchaseRequisitionItem(product_id=v, description="Kain", quantity=10, unit="yard", est_price=9000,
                                       fulfillment_mode="purchase")],
        warehouse_id=d["wh"], entity_id=KSC, reason="stok", source="manual"), created_by="Uji")
    await db.purchase_requisitions.update_one({"id": pr["id"]}, {"$set": {"status": "approved"}})
    r = await klien.post(f"/api/purchase-requisitions/{pr['id']}/realize-po", headers=kepala_admin,
                         json={"supplier_id": d["sup"]})
    assert r.status_code == 200, r.text
    po = await db.purchase_orders.find_one({"id": r.json()["po"]["id"]}, {"_id": 0})
    assert not po.get("special_order_id") and "special_order_ids" not in po
