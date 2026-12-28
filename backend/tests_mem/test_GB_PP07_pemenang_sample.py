"""PP-07 — PO pesanan khusus memakai harga kontrak pemenang sample beserta diskon dan dasar PPN kontrak itu, bukan diskon dari PO lain ke
pemasok yang sama; dan membeli di atas sisa permintaannya tercatat di pesanannya."""
import pytest

from pembantu_pp07 import uid
from pembantu_g1h import KSC, tanpa_rujukan_roll
from pembantu_rqc import larik_bertapis
from test_GB_G1H_ganti_ke_beli import d  # noqa: F401
from test_GB_G1H_persetujuan import _pesanan, _po, _realisasi

pytestmark = pytest.mark.anyio


@pytest.fixture(autouse=True)
def _tiruan(monkeypatch):
    tanpa_rujukan_roll(monkeypatch)
    with larik_bertapis():
        yield


async def _po_lama_berdiskon(db, d, pid):  # noqa: F811
    await db.purchase_orders.insert_one({"id": uid("po"), "po_number": uid("KSC/PO"), "po_type": "standard", "supplier_id": d["sup"], "entity_id": KSC, "status": "completed",
                                         "price_includes_ppn": True, "ppn_mode": "included", "created_at": "2026-12-01T00:00:00+00:00",
                                         "items": [{"product_id": pid, "quantity": 10, "unit": "yard", "price": 50_000, "discount_percent": 10}]})


@pytest.mark.parametrize("ppn", [None, True])
async def test_harga_pemenang_tidak_dipotong_diskon_po_lama(klien, kepala_admin, db, d, ppn):  # noqa: F811
    from services.harga_beli import aturan
    od, w = await _pesanan(db, d, qty=100)
    await db.supplier_contracts.update_many({"product_id": w["v"], "id": {"$ne": w["k"]}}, {"$set": {"status": "ended"}})   # tinggal PO lama yang diketahui
    await _po_lama_berdiskon(db, d, w["v"])
    if ppn is not None:
        await db.supplier_contracts.update_one({"id": w["k"]}, {"$set": {"price_includes_ppn": ppn}})
    r = await _realisasi(klien, kepala_admin, od, d)
    assert r.status_code == 200, r.text
    po = await _po(db, od)
    it = po["items"][0]
    bawaan = (await aturan(KSC))["termasuk_ppn"]
    assert (it["price"], it["discount_percent"], it["price_source"], it["contract_id"], po["price_includes_ppn"]) == (
        48_000, 0, "special_order_contract", w["k"], bawaan if ppn is None else ppn)
    assert po["net_subtotal"] == 4_800_000


async def test_membeli_di_atas_permintaan_pesanan_khusus_tercatat_di_pesanannya(klien, kepala_admin, db, d):  # noqa: F811
    """Permintaan 100 yard dibeli 130 dengan alasan: pesanannya mencatat 130 dibeli dan lebih 30 beralasan, bukan 100."""
    from services import special_order_permintaan as minta
    od, w = await _pesanan(db, d, qty=100)
    await db.products.update_one({"id": w["v"]}, {"$set": {"special_order_id": od["id"]}})
    h = kepala_admin
    r = await klien.post("/api/purchase-requisitions", headers=h, json={"entity_id": KSC, "warehouse_id": d["wh"], "reason": "uji", "route_reason": "beli jadi", "submit_now": True,
                                                                      "items": [{"product_id": w["v"], "quantity": 100, "unit": "yard", "est_price": 48_000}]})
    assert r.status_code == 200, r.text
    pr = r.json()
    await db.purchase_requisitions.update_one({"id": pr["id"]}, {"$set": {"status": "approved"}})
    isi = {"pr_refs": [{"pr_id": pr["id"]}], "supplier_id": d["sup"], "warehouse_id": d["wh"], "items": [{"product_id": w["v"], "quantity": 130, "price": 48_000}]}
    r = await klien.post("/api/purchase-requisitions/realize-many", headers=h, json=isi)
    assert r.status_code == 409, r.text
    r = await klien.post("/api/purchase-requisitions/realize-many", headers=h, json={**isi, "over_reason": "satu bal utuh"})
    assert r.status_code == 200, r.text
    po = r.json()["po"]
    assert sum(x["lebih"] for x in po.get("over_need") or []) == 30 and po["items"][0]["over_request"]["qty"] == 30
    n = next(x for x in await minta.nilai(await db.special_orders.find_one({"id": od["id"]}, {"_id": 0})) if x["product_id"] == w["v"])
    assert (n["hitungan"]["dibeli"], n["hitungan"]["izin_lebih"], n["lebih"]) == (130, 30, 30), n["hitungan"]
