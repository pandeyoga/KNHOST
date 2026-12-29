"""LN-051 — lembar pemeriksaan menyebut barang, kode, warna KN, warna pemasok, dan stok TIAP roll (dulu hanya nomor roll, dan artikel roll pertama)."""
import pytest

from core_utils import now_iso
from tests_mem import pembantu_kirim as pk
from tests_mem.pembantu_kirim import KSC, uid

pytestmark = pytest.mark.anyio


async def test_tiap_roll_punya_barang_warna_dan_stoknya_sendiri(klien, db, akun, sesi, kepala_admin):
    d = await pk.buat_dunia(db, akun, sesi, kepala_admin)
    navy, merah = await pk.barang(db, d, "Katun Navy", rol=[50]), await pk.barang(db, d, "Katun Merah", rol=[40])
    await db.products.update_one({"id": navy}, {"$set": {"color": "Navy", "color_code": "NV"}})
    await db.products.update_one({"id": merah}, {"$set": {"color": "Merah"}})
    a, b = uid("sup"), uid("sup")
    po = uid("po")
    await db.purchase_orders.insert_one({"id": po, "po_number": po, "supplier_id": a, "entity_id": KSC, "status": "completed", "created_at": now_iso()})
    await db.supplier_items.insert_many([{"id": uid("si"), "product_id": navy, "supplier_id": s, "supplier_color": w, "supplier_color_code": k, "status": "active", "entity_id": KSC}
                                         for s, w, k in ((a, "Biru tua", "BL17"), (b, "Dongker", "DK9"))])
    r1, r2 = await db.inventory_rolls.find_one({"product_id": navy}), await db.inventory_rolls.find_one({"product_id": merah})
    await db.inventory_rolls.update_one({"id": r1["id"]}, {"$set": {"po_id": po, "length_remaining": 48.5}})   # sudah dipotong contoh 1,5
    spk = {"id": uid("ins"), "number": "INS-OKT1", "kind": "qc_4point", "entity_id": KSC, "status": "in_progress", "created_at": now_iso(), "warehouse_id": d["wid"],
           "lines": [{"id": "l1", "roll_id": r1["id"], "roll_no": r1["roll_no"], "product_id": navy, "article": "Katun Navy", "quantity": 50, "unit": "meter"},
                     {"id": "l2", "roll_id": r2["id"], "roll_no": r2["roll_no"], "product_id": merah, "article": "Katun Merah", "quantity": 40, "unit": "meter"}]}
    await db.inspections.insert_one(dict(spk))
    r = await klien.get(f"/api/inspections/{spk['id']}/identitas-roll", headers={**kepala_admin, "X-Entity-Id": KSC})
    assert r.status_code == 200, r.text
    x = r.json()["lines"]
    assert (x["l1"]["article"], x["l1"]["color"], x["l1"]["supplier_color"], x["l1"]["quantity"], x["l1"]["unit"]) == ("Katun Navy", "NV Navy", "BL17 Biru tua", 48.5, "meter")
    assert (x["l2"]["article"], x["l2"]["color"], x["l2"]["supplier_color"], x["l2"]["quantity"]) == ("Katun Merah", "Merah", "", 40)
    assert x["l1"]["sku"] and x["l1"]["sku"] != x["l2"]["sku"]
    await db.inspections.update_one({"id": spk["id"]}, {"$set": {"supplier_id": b}})   # SPK penerimaan: pemasok suratnya sendiri
    r = await klien.get(f"/api/inspections/{spk['id']}/identitas-roll", headers={**kepala_admin, "X-Entity-Id": KSC})
    assert r.json()["lines"]["l1"]["supplier_color"] == "DK9 Dongker"
