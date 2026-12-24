"""G5-D — papan stok sehalaman = potongan papan lengkap; kain dasar lolos dan surat jalan menunggu dihitung sekaligus."""
import pytest

from core_utils import now_iso

KSC = "ent_ksc"


@pytest.fixture(scope="module")
async def isi(aplikasi, db):
    gudang = await db.warehouses.find_one({}, {"_id": 0, "id": 1})
    if not gudang:
        gudang = {"id": "wh_g5d"}
        await db.warehouses.insert_one({**gudang, "name": "Gudang Uji", "is_active": True})
    await db.products.insert_many([{
        "id": f"prd_pap_{i:02d}", "sku": f"PAPN-{i:02d}", "name": f"Kain Papan {i:02d}", "base_unit": "kg" if i % 3 == 0 else "yard",
        "status": "active", "price": 1000} for i in range(40)])
    await db.inventory_rolls.insert_many([{
        "id": f"rol_pap_{i:02d}", "roll_no": f"RP-{i:02d}", "product_id": f"prd_pap_{i:02d}", "status": "available", "length_remaining": 50.0,
        "length_initial": 50.0, "unit": "kg" if i % 3 == 0 else "yard", "owner_entity_id": KSC, "warehouse_id": gudang["id"],
        "created_at": now_iso()} for i in range(0, 40, 2)])
    await db.inventory_balances.insert_many([{
        "id": f"bal_pap_{i:02d}", "product_id": f"prd_pap_{i:02d}", "warehouse_id": gudang["id"], "owner_entity_id": KSC,
        "on_hand": 50.0, "available": 50.0, "reserved": 0.0} for i in range(0, 40, 2)])


async def _papan(klien, h, **p):
    r = await klien.get("/api/inventory/status-board", headers=h, params=p)
    assert r.status_code == 200, r.text
    return r.json()


async def test_papan_stok_sehalaman_sama_dengan_papan_lengkap(isi, klien, kepala_admin):
    semua = await _papan(klien, kepala_admin)
    milik = [r for r in semua if r["sku"].startswith("PAPN-")]
    hal = await _papan(klien, kepala_admin, page=2, page_size=15, q="papn-")
    assert hal["total"] == len(milik) == 40 and hal["items"] == milik[15:30]
    ringkas = await _papan(klien, kepala_admin, ringkas=True, segar=True)
    tab = ringkas["tab"]
    habis = [r for r in semua if r["stock_figures"]["local"]["state"] == "habis"]
    assert tab[""] == len(semua) and tab["empty"] == len(habis) >= 20      # hitungan tab tidak ikut pencarian
    kosong = await _papan(klien, kepala_admin, page=1, page_size=200, q="PAPN-", tab="empty")
    assert [r["product_id"] for r in kosong["items"]] == [r["product_id"] for r in habis if r["sku"].startswith("PAPN-")]
    for satuan in ("kg", "yard"):
        assert ringkas["atp"].get(satuan, 0) == round(sum(r["total_atp"] for r in semua if r["unit"] == satuan), 2)


async def test_membuka_papan_stok_hanya_menghitung_barang_di_halaman_itu(isi, klien, kepala_admin, monkeypatch):
    """Dulu 25 baris pertama menunggu hitungan semua barang (35.740 barang di data besar)."""
    from routers import inventory as rute
    asli, diminta = rute._status_board, []

    async def catat(*a, **k):
        rows = await asli(*a, **k)
        diminta.append(len(rows))
        return rows
    monkeypatch.setattr(rute, "_status_board", catat)
    hal = await _papan(klien, kepala_admin, page=1, page_size=10)
    assert len(hal["items"]) == 10 and hal["total"] > 40 and diminta == [10]
    assert (await _papan(klien, kepala_admin, page=1, page_size=10, q="tidak ada barang ini"))["items"] == []
    diminta.clear()
    a = await _papan(klien, kepala_admin, ringkas=True, segar=True)
    b = await _papan(klien, kepala_admin, ringkas=True)
    assert a == b and len(diminta) == 1      # angka tab disimpan sebentar, dan Muat ulang (`segar`) menghitung baru


async def test_kain_dasar_lolos_sama_dengan_aturan_satu_per_satu(aplikasi, db):
    from services import rnd_flow_service as f
    await db.product_templates.insert_many([{"id": f"tpl_dsr_{k}", "name": k, "status": "active"} for k in ("jalan", "acc", "belum", "konsep")])
    await db.products.insert_many([{"id": "prd_dsr_1", "sku": "DSR1", "template_id": "tpl_dsr_jalan", "lifecycle": "produksi"},
                                   {"id": "prd_dsr_2", "sku": "DSR2", "template_id": "tpl_dsr_konsep", "lifecycle": "konsep"}])
    await db.md_specs.insert_many([{"id": "spec_dsr_1", "template_id": "tpl_dsr_acc"}, {"id": "spec_dsr_2", "template_id": "tpl_dsr_belum"}])
    await db.md_samples.insert_many([{"id": "smp_dsr_1", "spec_id": "spec_dsr_1", "sample_types": ["labdip"], "rounds": [{"result": "acc"}]},
                                     {"id": "smp_dsr_2", "spec_id": "spec_dsr_2", "sample_types": ["handfeel"], "status": "requested"}])
    hasil = {t["id"] for t in await f.passed_base_fabrics()}
    semua = [t["id"] async for t in db.product_templates.find({"status": "active"}, {"_id": 0, "id": 1})]
    assert hasil == {i for i in semua if await f.base_fabric_passed(i)}
    assert {"tpl_dsr_jalan", "tpl_dsr_acc"} <= hasil and not {"tpl_dsr_belum", "tpl_dsr_konsep"} & hasil


async def test_surat_jalan_menunggu_dihitung_per_nomor(aplikasi, db):
    from services import logistics_service as lg
    await db.sales_orders.insert_one({"id": "so_pap", "customer_name": "Toko Papan", "fulfillment_method": "ambil", "pickup_date": "2026-12-30"})
    await db.shipments.insert_many([{"id": f"shp_pap_{i}", "entity_id": "ent_pap", "order_id": "so_pap", "shipment_no": f"SJ-PAP-{i // 2}",
                                     "product_id": "p", "qty": 1, "status": "dispatched", "created_at": now_iso()} for i in range(6)]
                                   + [{"id": "shp_pap_x", "entity_id": "ent_pap", "order_id": "tidak_ada", "status": "dispatched", "created_at": now_iso()},
                                      {"id": "shp_pap_y", "entity_id": "ent_pap", "shipment_no": "SJ-PAP-9", "logistics_id": "dlv_1", "created_at": now_iso()}])
    daftar = await lg.unassigned_shipments({"entity_id": "ent_pap"})
    assert len(daftar) == await lg.jumlah_belum_diangkut({"entity_id": "ent_pap"}) == 4
    ambil = next(r for r in daftar if r["shipment_no"] == "SJ-PAP-0")
    assert (ambil["customer_name"], ambil["suggested_mode"], ambil["pickup_date"]) == ("Toko Papan", "self_pickup", "2026-12-30")
