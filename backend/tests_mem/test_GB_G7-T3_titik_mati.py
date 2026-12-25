"""G7-T3 — titik mati di tiap tulisan untuk alur keuangan dan pembelian yang dulu tidak punya pelanjut, versi cepat di
database tiruan (versi `kill -9` + MongoDB asli: `scripts/uji_mati/`). Cara kerja: `test_GB_G7T_titik_mati._tiap_titik`."""
from __future__ import annotations

import pytest

from core_utils import now_iso
from pembantu_g1h import KSC, tanpa_rujukan_roll, uid
from pembantu_g6a import dunia_beli, rfq_terbuka, warna_beli
from pembantu_rqc import larik_bertapis
from test_GB_G7T_titik_mati import _tiap_titik, mesin  # noqa: F401

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module")
async def d(db):
    d = await dunia_beli(db)
    d["sup2"] = uid("sup")
    await db.suppliers.insert_one({**(await db.suppliers.find_one({"id": d["sup"]}, {"_id": 0})), "id": d["sup2"], "code": d["sup2"][-6:],
                                   "name": "Pemasok Dua G7-T3"})
    return d


@pytest.fixture(autouse=True)
def _tiruan(monkeypatch):
    tanpa_rujukan_roll(monkeypatch)
    with larik_bertapis():
        yield


async def _pr(db, d, *jumlah: float):
    from schemas import PurchaseRequisitionCreate, PurchaseRequisitionItem
    from services import purchase_requisition_service as prsvc
    pr = await prsvc.create_requisition(PurchaseRequisitionCreate(
        items=[PurchaseRequisitionItem(product_id=await warna_beli(db), description="Kain", quantity=q, unit="yard", est_price=9000,
                                       fulfillment_mode="purchase") for q in jumlah],
        warehouse_id=d["wh"], entity_id=KSC, reason="stok", source="manual"), created_by="Uji")
    await db.purchase_requisitions.update_one({"id": pr["id"]}, {"$set": {"status": "approved", "updated_at": now_iso()}})
    return await db.purchase_requisitions.find_one({"id": pr["id"]}, {"_id": 0})


async def test_pemenang_rfq_dua_pemasok(klien, kepala_admin, db, d, mesin):  # noqa: F811
    """Butir 5: PO pemasok pertama lahir lalu prosesnya mati → diteruskan sendiri, tiap pemasok tepat satu PO."""
    async def siapkan():
        pr = await _pr(db, d, 100, 40)
        baris = [{"line_id": f"L{i}", "product_id": it["product_id"], "sku": it["sku"], "product_name": "Kain", "quantity": it["quantity"],
                  "unit": "yard"} for i, it in enumerate(pr["items"], 1)]
        return {"pr": pr["id"], "rfq": (await rfq_terbuka(db, d, pr, pemasok=[d["sup"], d["sup2"]], baris=baris))["id"]}

    async def lihat(c):
        pr, rfq = await db.purchase_requisitions.find_one({"id": c["pr"]}), await db.rfqs.find_one({"id": c["rfq"]})
        pos = await db.purchase_orders.find({"source_rfq_id": c["rfq"]}).sort("total_amount", -1).to_list(None)
        ids = [p["id"] for p in pos]
        return (pr["status"], "saga_lock" in pr, [(i.get("realized_qty") or 0, len(i.get("realizations") or [])) for i in pr["items"]],
                sum(t.get("event") == "realized_po" for t in pr["timeline"]), sorted(pr.get("po_ids") or []) == sorted(ids),
                rfq["status"], "saga_lock" in rfq, (rfq.get("award") or {}).get("po_ids") in (None, ids),
                [(p["supplier_id"] == d["sup"], p["total_amount"], p["status"]) for p in pos],
                await db.wms_tasks.count_documents({"po_id": {"$in": ids}}))
    await _tiap_titik(db, klien, kepala_admin, mesin, siapkan, lambda c: (f"/api/rfqs/{c['rfq']}/award", {
        "mode": "line", "full_supplier_id": "", "line_awards": [{"line_id": "L1", "supplier_id": d["sup"], "price": 9100},
                                                                {"line_id": "L2", "supplier_id": d["sup2"], "price": 9200}]}), lihat)
