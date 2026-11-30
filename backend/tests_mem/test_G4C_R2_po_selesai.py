"""G4-C putaran perbaikan 2 — regresi T2c: penahan ubah jenis pemasok menganggap PO SELESAI semua status tertutup,
termasuk `closed` (Blanket PO yang ditutup, `blanket_po_service.close_blanket`) dan `closed_short`. Konstanta diambil
dari lapisan layanan (`supplier_service.PO_SELESAI`), bukan diimpor dari `routers/`. Diangkat dari probe C3-P5.
"""
from pathlib import Path

from core_utils import now_iso

KSC = "ent_ksc"


async def test_G4C_R2_blanket_po_ditutup_tidak_menahan_ubah_jenis(db):
    from services import expense_vendor_service as evs
    await db.suppliers.insert_one({"id": "sup_r2_bl", "code": "SUP-R2BL", "name": "Ekspedisi Blanket R2",
                                   "entity_id": KSC, "status": "active", "created_at": now_iso()})
    for i, st in enumerate(("closed", "closed_short", "completed", "cancelled", "rejected")):
        await db.purchase_orders.insert_one({"id": f"po_r2_bl_{i}", "po_type": "blanket" if st == "closed" else "",
                                             "supplier_id": "sup_r2_bl", "entity_id": KSC, "status": st,
                                             "created_at": now_iso()})
    p = await evs.penahan_ubah_jenis(await db.suppliers.find_one({"id": "sup_r2_bl"}, {"_id": 0}), "non_produk")
    assert not [x for x in p if x["jenis"] == "po"], p
    await db.purchase_orders.insert_one({"id": "po_r2_bl_jalan", "supplier_id": "sup_r2_bl", "entity_id": KSC,
                                         "status": "approved", "created_at": now_iso()})
    p = await evs.penahan_ubah_jenis(await db.suppliers.find_one({"id": "sup_r2_bl"}, {"_id": 0}), "non_produk")
    assert [x["jumlah"] for x in p if x["jenis"] == "po"] == [1]


def test_G4C_R2_konstanta_dari_lapisan_layanan():
    src = (Path(__file__).resolve().parents[1] / "services" / "expense_vendor_service.py").read_text(encoding="utf-8")
    assert "from routers.purchase_orders" not in src   # konstanta status PO dari lapisan layanan
