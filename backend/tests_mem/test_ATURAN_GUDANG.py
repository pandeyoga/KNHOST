"""ATURAN-GUDANG (pemilik, 29 Des 2026) — gudang yang diatur "hanya woven" menolak barang lain di semua jalan masuk, sebelum apa pun tertulis.

Satu lokasi, empat gudang: Woven (hanya kain woven), Rajut (hanya knit), Transit, dan Bebas (tanpa aturan). Barangnya kain rajut milik ent_ksc.
Yang benar: ditolak di Woven dengan menyebut barangnya dan gudang lain yang menerimanya; diterima di Transit, Rajut, dan Bebas.
"""
from __future__ import annotations

import pytest
from fastapi import HTTPException

from core_utils import now_iso
from pembantu_bsk import grn_api
from tests_mem.pembantu_kirim import uid
from tests_mem.test_ADP1_barang_masuk_manual import _isi, _mode
from tests_mem.test_BSK2_makloon_bs import _spk
from tests_mem.test_G2F_stok_wip_mitra import rantai  # noqa: F401 — fixture
from tests_mem.test_latih_s2_amandemen_po import bahan, buat_po, terima_sebagian  # noqa: F401 — fixture

pytestmark = pytest.mark.anyio
KSC, UJI = "ent_ksc", {"id": "usr_ag", "name": "Lestari", "role": "admin"}
ATURAN = {"mode": "combined", "categories": [], "grades": [], "fabric_types": [], "template_ids": [], "owner_entity_ids": []}
HANYA_WOVEN = {**ATURAN, "fabric_types": ["woven"]}


async def _wh(db, nama: str, situs: str, fungsi: list, aturan: dict) -> str:
    wid = uid("wh")
    await db.warehouses.insert_one({
        "id": wid, "code": f"AG-{wid[-6:]}", "name": nama, "site_id": situs, "roles": fungsi, "sharing_mode": "shared", "entity_ids": [], "active": True,
        "is_active": True, "city": "Bandung", "storage_rules": aturan, "created_at": now_iso(), "zones": [{"id": f"z{wid}", "name": "A", "racks": [
            {"id": f"r{wid}", "name": "R", "bins": [{"id": f"b{wid}", "code": f"A-{wid[-4:]}"}]}]}]})
    return wid


@pytest.fixture
async def g(db):
    s = uid("site")
    await db.warehouse_sites.insert_one({"id": s, "name": "Rancamalang uji", "city": "Bandung", "is_active": True})
    kosong = {**ATURAN, "mode": "none"}
    d = {"woven": await _wh(db, "Gudang Woven AG", s, ["storage"], HANYA_WOVEN), "rajut": await _wh(db, "Gudang Rajut AG", s, ["storage"], {**ATURAN, "fabric_types": ["knit"]}),
         "transit": await _wh(db, "Gudang Transit AG", s, ["transit", "central_inbound"], HANYA_WOVEN), "bebas": await _wh(db, "Gudang Bebas AG", s, ["storage"], kosong),
         "retur": await _wh(db, "Gudang Retur AG", s, ["inspection", "return", "storage"], HANYA_WOVEN), "situs": s}
    d["pid"] = uid("prd")
    await db.products.insert_one({"id": d["pid"], "sku": d["pid"].upper(), "name": "Kain Rajut AG", "base_unit": "yard", "grade": "A", "fabric_type": "knit", "category": "Knitting",
                                  "stage": "finished", "status": "active", "is_active": True, "lifecycle": "produksi", "price": 10000, "harga_pokok": 5000, "created_at": now_iso()})
    return d


async def _roll(db, g, wid: str, status: str = "available", **k) -> str:
    rid = uid("roll")
    await db.inventory_rolls.insert_one({
        "id": rid, "roll_no": rid.upper(), "product_id": g["pid"], "owner_entity_id": KSC, "ownership_type": "internal", "warehouse_id": wid, "status": status, "grade": "A", "lot": "L1",
        "length": 50.0, "length_initial": 50.0, "length_remaining": 50.0, "length_reserved": 0.0, "unit": "yard", "unit_cost": 5000, "active_movement": None, "created_at": now_iso(),
        "updated_at": now_iso(), **k})
    return rid


def ditolak(x, *, lain: str = "Gudang Rajut AG", di: str = "Gudang Woven AG") -> None:
    """Kalimatnya menyebut barangnya, gudangnya, dan gudang lain di lokasi itu yang menerimanya."""
    isi = x.value.detail if hasattr(x, "value") else x.json()["detail"]
    pesan = isi["message"] if isinstance(isi, dict) else isi
    assert (x.value.status_code if hasattr(x, "value") else x.status_code) == 400, pesan
    assert all(k in pesan for k in ("Kain Rajut AG", di, lain)) and di not in pesan.split("sama: ")[-1], pesan


async def _isi_gudang(db, g, k: str) -> int:
    return await db.inventory_rolls.count_documents({"product_id": g["pid"], "warehouse_id": g[k]})


# ── barang dari pemasok ───────────────────────────────────────────────────────────────────
async def test_terima_po(klien, kepala_admin, db, bahan, g):  # noqa: F811
    b = {**bahan, "pid": g["pid"], "wid": g["woven"]}
    po = await buat_po(db, b, qty=100)
    with pytest.raises(AssertionError) as e:
        await terima_sebagian(klien, kepala_admin, db, b, po, 100)
    assert "GUDANG_MENOLAK_BARANG" in str(e.value) and "Gudang Transit AG" in str(e.value) and "Revisi PO" in str(e.value)
    assert await _isi_gudang(db, g, "woven") == 0
    # yang sudah mulai dihitung, atau PO yang sebagiannya sudah diterima di sana, diteruskan: gudangnya tidak bisa diganti lagi
    await db.wms_tasks.update_one({"po_id": po["id"]}, {"$set": {"scan_log": [{"id": "s1", "scan_type": "receive"}]}})
    t = await db.wms_tasks.find_one({"po_id": po["id"]})
    assert (await klien.post(f"/api/inbound/tasks/{t['id']}/complete", headers=kepala_admin, json={})).status_code == 200
    await db.purchase_orders.update_one({"id": po["id"]}, {"$set": {"items.0.received_qty": 100, "items.0.quantity": 200}})
    await terima_sebagian(klien, kepala_admin, db, b, po, 100)
    b["wid"] = g["transit"]                                                # hanya disinggahi, walau aturannya terisi
    await terima_sebagian(klien, kepala_admin, db, b, await buat_po(db, b, qty=100), 100)
    assert (await _isi_gudang(db, g, "woven"), await _isi_gudang(db, g, "transit")) == (2, 1)


async def test_kedatangan_ditolak_sebelum_dihitung(klien, kepala_admin, db, bahan, g):  # noqa: F811
    po = await buat_po(db, {**bahan, "pid": g["pid"], "wid": g["woven"]}, qty=100)
    tid = uid("tsk")
    await db.wms_tasks.insert_one({"id": tid, "flow_type": "inbound", "status": "waiting_goods", "po_id": po["id"], "po_number": po["po_number"], "product_id": g["pid"],
                                   "product_name": "Kain Rajut AG", "sku": "AG", "warehouse_id": g["woven"], "entity_id": KSC, "unit": "yard", "expected_qty": 100, "quantity": 0.0,
                                   "received_qty": 0.0, "created_at": now_iso()})
    with pytest.raises(AssertionError) as e:
        await grn_api(klien, kepala_admin, db, {"partner_type": "supplier", "partner_id": bahan["sid"], "po_ids": [po["id"]]},
                      {"declared": {"qty": 100, "unit": "yard", "rolls": 1}, "target": {"type": "po_task", "task_id": tid}}, [], dn=uid("SJ"))
    assert "NOT_READY" in str(e.value) and "Gudang Transit AG" in str(e.value)
    assert await db.goods_receipts.count_documents({"warehouse_id": g["woven"], "status": "counting"}) == 0


async def test_peringatan_dini_po(klien, db, bahan, g, sesi):  # noqa: F811
    h = await sesi("admin@kainnusantara.id", entitas=KSC)

    async def buat() -> list:
        r = await klien.post("/api/purchase-orders", headers=h, json={"supplier_id": bahan["sid"], "warehouse_id": g["woven"], "entity_id": KSC, "items": [
            {"product_id": g["pid"], "quantity": 10, "unit": "yard", "price": 1000, "expected_grade": "A"}]})
        assert r.status_code == 200, r.text
        return [w for w in r.json()["warnings"] if "tidak bisa masuk" in w]
    assert await buat() == [], "lokasi yang punya Transit: barangnya datang ke sana"
    # satu gedung untuk menerima dan menyimpan: boleh singgah selama ada gudang lain yang menyimpannya, ditolak bila memang akan tinggal di situ
    await db.warehouses.update_one({"id": g["transit"]}, {"$set": {"active": False}})
    await db.warehouses.update_one({"id": g["woven"]}, {"$set": {"roles": ["storage", "central_inbound"]}})
    assert await buat() == []
    await db.warehouses.update_many({"id": {"$in": [g["rajut"], g["bebas"]]}}, {"$set": {"active": False}})
    w, = await buat()
    assert "Kain Rajut AG tidak bisa masuk Gudang Woven AG" in w and "Belum ada gudang lain" in w, w


async def test_barang_masuk_manual_dan_stok_awal(klien, kepala_admin, db, g, sesi):
    await _mode(klien, kepala_admin, True)
    try:
        h = await sesi("admin@kainnusantara.id", entitas="ent_kanda")
        ditolak(await klien.post("/api/inventory/manual-receipts", headers=h, json=_isi({"id": g["woven"]}, g["pid"])))
        r = await klien.post("/api/inventory/manual-receipts", headers=h, json=_isi({"id": g["rajut"]}, g["pid"]))
        assert r.status_code == 200, r.text
        await db.warehouses.update_one({"id": g["rajut"]}, {"$set": {"storage_rules.fabric_types": ["woven"]}})      # aturannya dipasang sesudah drafnya ada
        r = await klien.post(f"/api/inventory/manual-receipts/{r.json()['id']}/post", headers=h)
        assert r.status_code == 400 and "Gudang Bebas AG" in r.text, r.text
    finally:
        await _mode(klien, kepala_admin, False)
    await db.warehouses.update_one({"id": g["rajut"]}, {"$set": {"storage_rules.fabric_types": ["knit"]}})
    ditolak(await klien.post("/api/inventory/initial-stock", headers=kepala_admin, json={"product_id": g["pid"], "warehouse_id": g["woven"], "quantity": 10, "unit": "yard", "lot": "L1",
                                                                                          "batch": "B1", "owner_entity_id": KSC, "grade": "A"}))
    assert await db.inventory_rolls.count_documents({"product_id": g["pid"]}) == 0


# ── makloon dan produksi ───────────────────────────────────────────────────────────────────
async def test_hasil_makloon(klien, kepala_admin, db, rantai, g):  # noqa: F811
    from services.makloon_order_service import receive_step
    await db.products.update_one({"id": rantai["g"]}, {"$set": {"fabric_type": "knit", "name": "Kain Rajut AG"}})
    mko = await _spk(klien, kepala_admin, rantai)
    with pytest.raises(HTTPException) as e:
        await receive_step(mko, 1, {"actual_output_qty": 100, "output_warehouse_id": g["woven"], "rolls": [{"lot": "L1", "length": 100}]}, actor_name="Lestari")
    ditolak(e, lain="Gudang Transit AG")
    o = await db.makloon_orders.find_one({"id": mko})
    await db.warehouses.update_one({"id": rantai["wh"]}, {"$set": {"storage_rules": HANYA_WOVEN}})
    o2 = await db.makloon_orders.find_one({"id": await _spk(klien, kepala_admin, rantai)})
    assert any("tidak bisa masuk Gudang Uji G2F" in w for w in o2["warnings"]), "peringatan dini waktu order makloonnya dibuat"
    assert o["steps"][0]["status"] == "issued" and not o.get("saga_lock"), "bahannya masih utuh di mitra"


async def test_karung_dan_produksi(db, g):
    from services import bs_karung, production_service as ps
    await db.products.update_one({"id": g["pid"]}, {"$set": {"bs_kiloan": True, "base_unit": "kg"}})
    with pytest.raises(HTTPException) as e:
        await bs_karung.terima_karung(entity_id=KSC, sumber="stok_awal", karung=[{"berat_kg": 9, "product_id": g["pid"]}], warehouse_id=g["woven"], actor=UJI, kunci=uid("k"))
    ditolak(e)
    bom = uid("bom")
    await db.mfg_boms.insert_one({"id": bom, "entity_id": KSC, "status": ps.BOM_ACTIVE, "output_product_id": g["pid"], "output_name": "Kain Rajut AG", "components": []})
    with pytest.raises(HTTPException) as e:
        await ps.create_work_order({"bom_id": bom, "planned_qty": 5, "warehouse_id": g["woven"]}, KSC, "Lestari")
    ditolak(e)
    assert await db.mfg_work_orders.count_documents({"bom_id": bom}) == 0


# ── barang yang kembali atau berpindah ────────────────────────────────────────────────────────
async def test_retur_pelanggan_ditolak_saat_dipindai(db, g):
    from services import return_journey_service as rj
    rid, sr = await _roll(db, g, g["rajut"], "delivered"), uid("sr")
    await db.sales_returns.insert_one({"id": sr, "number": sr.upper(), "entity_id": KSC, "status": "approved", "customer_name": "Toko AG", "created_at": now_iso(),
                                       "items": [{"product_id": g["pid"], "roll_ids": [rid], "roll_qtys": {rid: 50}, "quantity_returned": 50}]})
    with pytest.raises(HTTPException) as e:
        await rj.scan(sr, "received", [rid], g["woven"], "Lestari")
    ditolak(e, lain="Gudang Retur AG")
    assert not (await db.sales_returns.find_one({"id": sr})).get("journey_events")
    await rj.scan(sr, "received", [rid], g["retur"], "Lestari")              # hanya disinggahi sampai diputus
    with pytest.raises(HTTPException):
        await rj.scan(sr, "dispatched", [rid], g["retur"], "Lestari", g["woven"])
    assert (await db.inventory_rolls.find_one({"id": rid}))["warehouse_id"] == g["retur"]


async def test_pulang_ke_gudang_asal_tidak_ditahan(db, g):
    """Retur ditolak pemasok: kembali ke gudang asalnya selalu boleh, ke gudang lain mengikuti aturannya."""
    from services import purchase_return_service as prs
    rid, pr = await _roll(db, g, g["woven"], "quarantine"), uid("pr")
    await db.purchase_returns.insert_one({"id": pr, "number": pr.upper(), "entity_id": KSC, "supplier_flow": True, "supplier_status": "rejected_supplier", "status": "posted",
                                          "warehouse_id": g["woven"], "items": [{"product_id": g["pid"], "roll_ids": [rid]}], "created_at": now_iso()})
    with pytest.raises(HTTPException) as e:
        await prs.goods_back(pr, "Lestari", warehouse_id=g["retur"])
    ditolak(e, di="Gudang Retur AG")
    await prs.goods_back(pr, "Lestari", warehouse_id=g["woven"])
    assert (await db.inventory_rolls.find_one({"id": rid}))["warehouse_id"] == g["woven"]


async def test_hasil_potong_dan_pindah_gudang(klien, kepala_admin, db, g):
    rid, so, t = await _roll(db, g, g["rajut"], "reserved"), uid("so"), uid("t")
    await db.sales_orders.insert_one({"id": so, "number": so.upper(), "entity_id": KSC, "status": "confirmed", "items": [], "allocations": []})
    await db.wms_tasks.insert_one({"id": t, "task_subtype": "sample_cut", "status": "picking", "entity_id": KSC, "order_id": so, "roll_id": rid, "product_id": g["pid"],
                                   "warehouse_id": g["rajut"], "quantity": 2})
    ditolak(await klien.post(f"/api/cutting/tasks/{t}/receive", headers=kepala_admin, json={"to_warehouse_id": g["woven"]}), lain="Gudang Bebas AG")
    assert await db.warehouse_transfers.count_documents({"cutting_task_id": t}) == 0
    from services.roll_service import rebuild_balance
    rid = await _roll(db, g, g["bebas"])
    await rebuild_balance(g["pid"], g["bebas"], KSC)

    async def pindah(ke: str):
        return await klien.post("/api/transfers", headers={**kepala_admin, "X-Entity-Id": KSC, "Idempotency-Key": uid("k")}, json={
            "source_warehouse_id": g["bebas"], "dest_warehouse_id": g[ke], "items": [{"product_id": g["pid"], "qty": 50, "roll_ids": [rid]}], "note": "uji"})
    ditolak(await pindah("woven"))
    assert (await db.inventory_rolls.find_one({"id": rid}))["status"] == "available"
    r = await pindah("transit")
    assert r.status_code == 200, r.text                                      # roll yang dibawa ke Transit tidak tertahan aturannya


# ── profil gudang ─────────────────────────────────────────────────────────────────────────
async def test_profil_gudang(klien, kepala_admin, db, g):
    from services import placement_rules as pr, warehouse_profile_service as whp
    u = f"/api/warehouses/{g['bebas']}"
    r = await klien.patch(u, headers=kepala_admin, json={"data": {"storage_rules": {**ATURAN, "mode": "category"}}})
    assert r.status_code == 400 and "Semua barang" in r.text, "dulu tersimpan dan diam-diam menerima semua"
    await _roll(db, g, g["bebas"])
    assert (await klien.patch(u, headers=kepala_admin, json={"data": {"storage_rules": HANYA_WOVEN}})).status_code == 200
    j = (await klien.get(f"{u}/occupancy", headers=kepala_admin)).json()
    assert j["roll_di_luar_aturan"] == 1 and await _isi_gudang(db, g, "bebas") == 1, "yang sudah ada dilaporkan, tidak diusir"
    lama = {"id": "x", "storage_rules": {"mode": "category", "categories": []}}
    assert pr.belum_diisi(lama) and not pr.beraturan(lama) and not pr.belum_diisi({"storage_rules": HANYA_WOVEN})
    assert {w["rules"]["mode"] for w in whp.BLUEPRINT_WH} == {"none"}, "bawaan semua gudang: semua barang"
