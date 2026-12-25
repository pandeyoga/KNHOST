"""G7-T3 — "Siap" pesanan khusus mengikuti keadaan rollnya: hasil makloon atau PO yang diterima tanpa QC tetapi rollnya sedang
ditahan belum tersedia; begitu tahanannya lepas, pesanannya bergerak sendiri."""
import pytest

from core_utils import now_iso
from pembantu_g1h import KSC, uid
from test_BTP4_tutup_sisa import siap  # noqa: F401
from test_GB_G1H_siap_semua_barang import _dua_barang, _po
from test_GB_G1H_tutup_sisa import _od

pytestmark = pytest.mark.anyio
AKTOR = {"id": "u1", "name": "Gudang"}


async def _roll(db, dokumen, pid, panjang, via="subcon_receipt", **isi):
    i = uid("roll")
    await db.inventory_rolls.insert_one({
        "id": i, "roll_no": i.upper(), "product_id": pid, "owner_entity_id": KSC, "warehouse_id": uid("wh"), "status": "available", "lot": "L1", "unit": "meter",
        "length_initial": panjang, "length_remaining": panjang, "grade": "A", "acquired": {"via": via, "ref_id": dokumen}, "status_history": [], "created_at": now_iso(), **isi})
    return i


async def _mko(db, od, barang, hasil):
    i = uid("mko")
    await db.makloon_orders.insert_one({
        "id": i, "mko_number": i.upper(), "entity_id": KSC, "status": "completed", "special_order_id": od["id"], "special_order_item_key": barang[0],
        "final_output_product_id": barang[1], "steps": [{"seq": 1, "status": "received", "actual_output_qty": hasil, "output_product_id": barang[1]}], "created_at": now_iso()})
    return i


@pytest.mark.parametrize("dari", ["makloon", "po"])
async def test_roll_ditahan_menahan_siap_sampai_dilepas(db, siap, dari):
    from services import roll_hold_service as rh, special_order_phase2 as p2
    od, a, b = await _dua_barang(db, cadangan={1: 60.0})
    if dari == "makloon":
        dok = await _mko(db, od, a, 100.0)
        r = await _roll(db, dok, a[1], 100.0)
        await _roll(db, dok, a[1], 5.0, via="subcon_receipt_byproduct", status="blocked")   # barang sisa bukan hasil pesanan
    else:
        dok = await _po(db, od, a, diterima=0.0)
        r = await _roll(db, dok, a[1], 100.0, via="inbound")
    await rh.pasang(r, rh.GUDANG, "Kain bernoda", AKTOR)
    if dari == "makloon":
        await p2.sesudah_mko_selesai(await db.makloon_orders.find_one({"id": dok}, {"_id": 0}), "Sistem (MKO diterima)")
    else:
        from routers.purchase_orders import recompute_po_status
        await db.purchase_orders.update_one({"id": dok}, {"$set": {"items.0.received_qty": 100.0}})
        await recompute_po_status(dok)
    assert (await _od(db, od))["status"] == "in_production"
    await rh.lepas(r, [rh.GUDANG], "Sudah dibersihkan", AKTOR)
    assert (await _od(db, od))["status"] == "ready"


async def test_roll_yang_tidak_ditahan_langsung_siap(db, siap):
    from services import special_order_phase2 as p2
    od, a, _b = await _dua_barang(db, cadangan={1: 60.0})
    dok = await _mko(db, od, a, 100.0)
    await _roll(db, dok, a[1], 100.0)
    await p2.sesudah_mko_selesai(await db.makloon_orders.find_one({"id": dok}, {"_id": 0}), "Sistem (MKO diterima)")
    assert (await _od(db, od))["status"] == "ready"


async def test_tolak_qc_yang_diteruskan_membuka_klaim_sekali(db):
    """Keputusan QC yang prosesnya mati sesudah klaimnya terbuka diteruskan penyapu: penolakannya tetap satu baris; keputusan QC
    berikutnya di tugas yang sama tetap menambah barisnya sendiri."""
    from services import makloon_claim_service as mclaim
    i = uid("mko")
    await db.makloon_orders.insert_one({"id": i, "mko_number": i, "entity_id": KSC, "status": "completed", "timeline": [], "created_at": now_iso(),
                                        "steps": [{"seq": 1, "status": "received", "makloon_id": "m1", "actual_output_qty": 90, "expected_output_qty": 100}]})
    for putusan in (0, 0, 1):
        await mclaim.open_from_qc(i, 1, rejected_qty=12.5, unit="yard", reason="belang", task_id="tsk1", putusan=putusan, actor="QC")
    o = await db.makloon_orders.find_one({"id": i}, {"_id": 0})
    assert [x["putusan"] for x in o["steps"][0]["claim"]["qc_rejects"]] == [0, 1] and "saga_lock" not in o
