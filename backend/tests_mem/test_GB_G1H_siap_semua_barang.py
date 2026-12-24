"""G1-H putaran 3 — "Siap" hanya bila SEMUA barang yang tidak batal dan tidak ditutup sudah tersedia cukup.

Dulu yang dinilai hanya dokumen yang ada: pesanan dua barang yang baru punya satu PO menjadi "Siap" begitu PO itu diterima,
padahal barang keduanya belum dipesan ke siapa pun. Sekalian: eskalasi gudang tanpa kiriman, dan batal item saat pesanan
penjualannya "Dikonfirmasi"."""
import pytest

from core_utils import now_iso
from pembantu_g1h import KSC, uid
from test_BTP4_tutup_sisa import HARGA, _so, siap  # noqa: F401
from test_GB_G1H_tutup_sisa import _baris, _batal, _dua, _od, _pesanan_khusus

pytestmark = pytest.mark.anyio


async def _dua_barang(db, *, so=True, cadangan=None, jumlah=(100.0, 60.0)):
    """Pesanan khusus dua barang dalam produksi. `cadangan` = {urutan: jumlah yang sudah dicadangkan dari stok}."""
    a, b = uid("it"), uid("it")
    pa, pb = uid("prd"), uid("prd")
    await db.products.insert_many([{"id": p, "name": f"Kain {p[-4:]}", "sku": p[-6:], "base_unit": "meter", "harga_pokok": 60_000, "price": HARGA,
                                    "is_active": True, "lifecycle": "produksi"} for p in (pa, pb)])
    od = await _pesanan_khusus(db, [(a, jumlah[0]), (b, jumlah[1])], status="in_production")
    if so:
        await db.sales_orders.insert_one({
            "id": od["linked_sales_order_id"], "number": uid("SO"), "entity_id": KSC, "status": "confirmed", "source_special_order_id": od["id"],
            "items": [_baris(pa, jumlah[0], a), _baris(pb, jumlah[1], b)], "grand_total": 1.0, "created_at": now_iso(),
            "allocations": [{"id": uid("al"), "product_id": (pa, pb)[i], "quantity": q} for i, q in (cadangan or {}).items()]})
    else:
        await db.special_orders.update_one({"id": od["id"]}, {"$unset": {"linked_sales_order_id": ""}})
        await db.md_samples.insert_many([{"id": uid("smp"), "number": uid("SMP"), "special_order_id": od["id"], "special_order_item_id": i, "status": "decided",
                                          "decision": {"product_id": p, "partner_kind": "supplier", "price": 1.0}, "created_at": now_iso()}
                                         for i, p in ((a, pa), (b, pb))])
    return od, (a, pa), (b, pb)


async def _po(db, od, barang, *, diterima, dipesan=100.0, status="pending", **baris):
    from routers.purchase_orders import recompute_po_status
    item, pid = barang
    did = uid("po")
    await db.purchase_orders.insert_one({"id": did, "po_number": did, "entity_id": KSC, "status": status, "special_order_id": od["id"], "special_order_item_key": item,
                                         "items": [{"product_id": pid, "quantity": dipesan, "unit": "meter", "received_qty": diterima, **baris}], "created_at": now_iso()})
    await recompute_po_status(did)
    return did


@pytest.mark.parametrize("so", [True, False])
async def test_barang_tanpa_dokumen_menahan_siap(db, siap, so):
    od, a, b = await _dua_barang(db, so=so)
    await _po(db, od, a, diterima=100.0)
    assert (await _od(db, od))["status"] == "in_production"   # barang kedua belum dipesan ke siapa pun
    await _po(db, od, b, diterima=30.0, dipesan=60.0)
    assert (await _od(db, od))["status"] == "in_production"
    await _po(db, od, b, diterima=30.0, dipesan=30.0)          # PO susulan; yang pertama masih terbuka
    assert (await _od(db, od))["status"] == "in_production"
    from routers.purchase_orders import recompute_po_status
    po = await db.purchase_orders.find_one({"special_order_id": od["id"], "status": "partial"})
    await db.purchase_orders.update_one({"id": po["id"]}, {"$set": {"items.0.received_qty": 60.0}})
    await recompute_po_status(po["id"])
    assert (await _od(db, od))["status"] == "ready"


async def test_barang_kedua_sudah_dicadangkan_dari_stok(db, siap):
    od, a, _b = await _dua_barang(db, cadangan={1: 60.0})
    await _po(db, od, a, diterima=100.0)
    assert (await _od(db, od))["status"] == "ready"


async def test_dicadangkan_kurang_belum_siap(db, siap):
    od, a, _b = await _dua_barang(db, cadangan={1: 40.0})
    await _po(db, od, a, diterima=100.0)
    assert (await _od(db, od))["status"] == "in_production"


async def test_po_ditutup_kurang_belum_siap_tetapi_toleransi_terima_cukup(db, siap):
    from services import special_order_phase2 as p2
    od, a, _b = await _dua_barang(db, cadangan={1: 60.0})
    did = await _po(db, od, a, diterima=50.0, status="closed_short")
    assert not await p2.mark_ready_if_all_received(od["id"]) and (await _od(db, od))["status"] == "in_production"
    await db.purchase_orders.update_one({"id": did}, {"$set": {"items.0.received_qty": 98.5}})   # toleransi terima 2 %
    assert await p2.mark_ready_if_all_received(od["id"])


async def test_barang_menunggu_atau_ditolak_qc_belum_tersedia(db, siap):
    """Diterima 100 m tetapi masih di karantina: gudang belum bisa mengambilnya, jadi pesanannya belum "Siap"."""
    from services import special_order_phase2 as p2
    od, a, _b = await _dua_barang(db, cadangan={1: 60.0})
    did, tid, roll = uid("po"), uid("wt"), uid("roll")
    await db.wms_tasks.insert_one({"id": tid, "flow_type": "inbound", "po_id": did, "product_id": a[1], "status": "qc_pending"})
    await db.inventory_rolls.insert_one({"id": roll, "product_id": a[1], "qc_task_id": tid, "status": "quarantine", "length_remaining": 100.0})
    await db.purchase_orders.insert_one({"id": did, "po_number": did, "entity_id": KSC, "status": "completed", "special_order_id": od["id"], "special_order_item_key": a[0],
                                         "items": [{"product_id": a[1], "quantity": 100.0, "unit": "meter", "received_qty": 100.0}], "created_at": now_iso()})
    assert not await p2.mark_ready_if_all_received(od["id"])
    await db.inventory_rolls.update_one({"id": roll}, {"$set": {"status": "blocked"}})   # ditahan
    assert not await p2.mark_ready_if_all_received(od["id"])
    await db.inventory_rolls.update_one({"id": roll}, {"$set": {"status": "available", "length_remaining": 60.0}})   # 40 m ditolak
    await db.wms_tasks.update_one({"id": tid}, {"$set": {"status": "completed", "qc_reject_qty": 40.0}})
    assert not await p2.mark_ready_if_all_received(od["id"])
    await db.wms_tasks.update_one({"id": tid}, {"$set": {"qc_reject_qty": 0.0}})
    assert await p2.mark_ready_if_all_received(od["id"])


async def test_po_bersatuan_lain_dinilai_dalam_satuan_dasar(db, siap):
    """PO 60 yard = 54,86 meter untuk kebutuhan 60 meter → belum cukup."""
    od, _a, b = await _dua_barang(db, cadangan={0: 100.0})
    await _po(db, od, b, diterima=60.0, dipesan=60.0, unit="yard", quantity_base=54.86)
    assert (await _od(db, od))["status"] == "in_production"


async def test_yang_kurang_dibatalkan_atau_ditutup(klien, db, siap, kepala_admin):
    od, a, b = await _dua_barang(db)
    await _po(db, od, a, diterima=100.0)
    r = await _batal(klien, kepala_admin, od, b[0])
    assert r.status_code == 200, r.text
    assert (await _od(db, od))["status"] == "ready"
    od, a, b = await _dua_barang(db)
    await db.special_orders.update_one({"id": od["id"]}, {"$set": {"closed_short": {"qty": 60.0, "unit": "meter", "lines": [{"item_id": b[0], "product_id": b[1], "qty": 60.0}]}}})
    await _po(db, od, a, diterima=100.0)
    assert (await _od(db, od))["status"] == "ready"


async def test_tandai_siap_dengan_tangan_memakai_syarat_yang_sama(klien, db, siap, kepala_admin):
    od, a, b = await _dua_barang(db)
    await _po(db, od, a, diterima=100.0)
    await db.special_orders.update_one({"id": od["id"]}, {"$set": {"request_types": ["labdip"]}})
    r = await klien.post(f"/api/special-orders/{od['id']}/status", headers=kepala_admin, json={"status": "ready"})
    assert r.status_code == 400 and "Kain 2" in r.text and "Kain 1" not in r.text, r.text


async def test_batal_item_saat_dikonfirmasi_menyegarkan_jumlah(klien, db, siap, kepala_admin):
    od, a, b = await _dua_barang(db)
    sid = od["linked_sales_order_id"]
    await db.wms_tasks.insert_many([{"id": uid("wt"), "flow_type": "outbound", "order_id": sid, "product_id": p, "quantity": q, "picked_qty": 0.0, "shipped_qty": 0.0,
                                     "status": "created", "warehouse_id": siap["wid"], "entity_id": KSC} for p, q in ((a[1], 100.0), (b[1], 60.0))])
    await db.sales_orders.update_one({"id": sid}, {"$set": {"fulfillment": {"total_qty": 160.0, "remaining_qty": 160.0, "picked_qty": 0, "shipped_qty": 0}}})
    assert (await _batal(klien, kepala_admin, od, b[0])).status_code == 200
    so = await _so(db, {"id": sid})
    assert so["status"] == "confirmed" and (so["fulfillment"]["total_qty"], so["fulfillment"]["remaining_qty"]) == (100, 100)


async def test_eskalasi_tanpa_kiriman_tidak_menulis_ditutup(klien, db, siap, monkeypatch):
    """Barang B belum terkirim; gudang hanya menemukan 30 dari 54,68 m. Jumlahnya disesuaikan, pesanannya masih berjalan."""
    od, k, _a, b, _roll, tugas = await _dua(klien, db, siap, monkeypatch)
    await db.wms_tasks.update_one({"id": tugas}, {"$set": {"status": "escalated", "escalation": {"status": "open", "prev_status": "created", "reason": "stok kurang"}}})
    r = await klien.post(f"/api/outbound/tasks/{tugas}/resolve-escalation", headers=siap["h"], params={"adjusted_qty": 30, "resolution_notes": "Stok hanya 30"})
    assert r.status_code == 200, r.text
    assert next(i for i in (await _so(db, k["so"]))["items"] if i.get("special_order_item_id") == b)["base_quantity"] == 30
    kini = await _od(db, od)
    assert "closed_short" not in kini and not [h for h in kini["status_history"] if "ditutup" in (h.get("note") or "").lower()]
    n = (await klien.get(f"/api/special-orders/{od['id']}", headers=siap["h"])).json()["nilai"]
    baris = next(x for x in n["baris"] if x["item_id"] == b)
    assert (baris["quantity"], baris["keterangan"]) == (30, "Semula 54,68 meter") and n["grand_total_before"] == 18_208_440
