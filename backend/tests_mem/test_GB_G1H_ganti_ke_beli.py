"""G1-H (tinjauan 2) — pemenang sample mitra makloon, tetapi barangnya diputus dibeli jadi: pesanannya tidak boleh buntu, PR
dan PO-nya tertaut ke barangnya dari pintu mana pun, dan sesudah barang diterima biayanya mengikuti harga beli.

Angka: jual Rp38.000/yard, biaya makloon saat dikunci Rp29.000 (kain dasar 20.000 + jasa 9.000), beli jadi Rp40.000."""
import pytest

from core_utils import now_iso
from pembantu_g1h import KSC, pesanan, realisasi, tanpa_rujukan_roll, uid, warna
from test_GB_G1H_jalur_biaya import _dunia, _jalur, _pemasok

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module")
async def d(db, akun):
    await akun("manager")
    d = await _dunia(db, "makloon")
    d["sup2"] = uid("sup")
    await db.suppliers.insert_one({"id": d["sup2"], "name": "Pemasok Lain", "entity_id": KSC, "status": "active",
                                   "vendor_kind": "produk", "lead_time_days": 9000, "created_at": now_iso()})
    return d


async def _kontrak_beli(db, d, v, harga=40000, sup=""):
    await db.supplier_contracts.insert_one({
        "id": uid("ctr"), "contract_number": f"KSC/SCT-{v[-6:]}", "contract_type": "purchase", "partner_kind": "supplier",
        "partner_id": sup or d["sup"], "partner_name": "Pemasok Jadi", "product_id": v, "tariff_basis": "yard", "tariff_rate": harga,
        "status": "active", "entity_id": KSC, "created_at": now_iso()})


async def _dua(klien, h, db, d, menang=("makloon", "makloon"), *, rilis="disetujui", harga=38000):
    """Pesanan khusus dua barang yang harganya terkunci dan sudah punya pesanan penjualan; kode barang belum dirilis."""
    w = [await _pemasok(db, d) if m == "supplier" else await warna(db, d) for m in menang]
    i = [uid("soi"), uid("soi")]
    od = await pesanan(db, d, w[0], kunci=False, extra={"items": [
        {"id": x, "line_no": n + 1, "description": f"Barang {n + 1}", "quantity": 100, "unit": "yard", "status": "active",
         "source_type": "new_design"} for n, x in enumerate(i)]})
    contoh = await db.md_samples.find_one({"id": od["sample_ids"][0]}, {"_id": 0})
    await db.md_samples.delete_one({"id": contoh["id"]})
    for x, ww, m in zip(i, w, menang):
        await db.md_samples.insert_one({**contoh, "id": uid("smp"), "special_order_item_id": x, "decision": {
            **contoh["decision"], "partner_kind": m, "price": ww["tarif"], "supplier_id": ww["mitra"], "supplier_name": f"Pemenang {m}",
            "contract_id": ww["k"], "product_id": ww["v"]}})
        await db.products.update_one({"id": ww["v"]}, {"$set": {"special_order_id": od["id"], "lifecycle": rilis}})
    r = await klien.post(f"/api/special-orders/{od['id']}/lock-price", headers=h, json={"item_prices": {x: harga for x in i}})
    assert r.status_code == 200, r.text
    pr, so = r.json()["pricing"], uid("so")
    await db.sales_orders.insert_one({"id": so, "number": so, "entity_id": KSC, "status": "waiting_stock", "items": [
        {"product_id": ln["product_id"], "special_order_item_id": ln["item_id"], "quantity": 100, "unit": "yard", "base_quantity": 100,
         "price": harga, "line_total": harga * 100, "special_order_price": True, "cost_price": ln["cost_price"],
         "unit_cost": ln["cost_price"]} for ln in pr["items"]], "grand_total": harga * 200, "created_at": now_iso()})
    await db.special_orders.update_one({"id": od["id"]}, {"$set": {"linked_sales_order_id": so}})
    return {**od, "so": so, "i": i, "w": w}


async def _od(db, od):
    return await db.special_orders.find_one({"id": od["id"]}, {"_id": 0})


async def _panel(klien, h, od):
    r = await klien.get(f"/api/special-orders/{od['id']}/fulfillment", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


async def _buat_pr(klien, h, od, **isi):
    return await klien.post(f"/api/special-orders/{od['id']}/create-pr", headers=h, json={"submit_now": True, **isi})


async def _setujui(db, pr_id):
    await db.purchase_requisitions.update_one({"id": pr_id}, {"$set": {"status": "approved"}})


async def _jadi_po(klien, h, d, pr_id, sup="", **isi):
    return await klien.post("/api/purchase-requisitions/realize-many", headers=h,
                            json={"pr_refs": [{"pr_id": pr_id}], "supplier_id": sup or d["sup"], "warehouse_id": d["wh"], **isi})


async def _terima(klien, h, db, d, po_id, v, qty=100):
    po = await db.purchase_orders.find_one({"id": po_id}, {"_id": 0})
    await db.purchase_orders.update_one({"id": po_id}, {"$set": {"status": "approved"}})
    tid = uid("tsk")
    await db.wms_tasks.insert_one({
        "id": tid, "flow_type": "inbound", "status": "qc_check", "po_id": po_id, "po_number": po["po_number"], "product_id": v,
        "warehouse_id": d["wh"], "entity_id": KSC, "quantity": qty, "received_qty": qty, "unit": "yard", "legacy_in_flight": True,
        "supplier_dn_number": f"SJ-{tid[-6:]}", "created_at": now_iso()})
    r = await klien.post(f"/api/inbound/tasks/{tid}/complete", headers=h, json={})
    assert r.status_code == 200, r.text
    return tid


async def test_pemenang_makloon_dialihkan_ke_beli_sampai_diterima(klien, kepala_admin, db, d, monkeypatch):
    tanpa_rujukan_roll(monkeypatch)
    od = await _dua(klien, kepala_admin, db, d)
    (a, b), (va, _vb) = od["i"], [w["v"] for w in od["w"]]
    await db.products.update_one({"id": _vb}, {"$set": {"lifecycle": "produksi"}})
    r = await realisasi(klien, kepala_admin, {**od, "items": [{"id": b}]}, d)   # barang kedua tetap makloon dan punya PR lebih dulu
    assert r.status_code == 200, r.text
    await _jalur(klien, kepala_admin, {**od, "items": [{"id": a}]}, "purchase")
    f = await _panel(klien, kepala_admin, od)
    satu, dua = f["items"]
    assert (satu["can_create_pr"], dua["can_create_pr"], f["can"]["create_pr"]) == (True, False, True)
    assert "Buat PR" in " ".join(satu["blockers"])
    await _kontrak_beli(db, d, va)
    r = await _buat_pr(klien, kepala_admin, od, item_key=a)   # kode barangnya belum dirilis R&D: tidak menahan pembelian
    assert r.status_code == 200, r.text
    pr = r.json()["pr"]
    assert [(x["product_id"], x["fulfillment_mode"], x["quantity"]) for x in pr["items"]] == [(va, "purchase", 100)]
    assert (await _buat_pr(klien, kepala_admin, od, item_key=a)).status_code == 400
    assert (await _buat_pr(klien, kepala_admin, od)).status_code == 400
    await _setujui(db, pr["id"])
    r = await _jadi_po(klien, kepala_admin, d, pr["id"])   # alasan ganti jalur sudah ditulis saat memilih beli
    assert r.status_code == 200, r.text
    po = r.json()["po"]
    assert (po["special_order_id"], po["special_order_item_key"], po["items"][0]["price"]) == (od["id"], a, 40000)
    satu = (await _panel(klien, kepala_admin, od))["items"][0]
    assert [x["number"] for x in satu["active_docs"]] == [po["po_number"]] and satu["status"] == "realized"
    kini = await _od(db, od)
    ln, lain = kini["pricing"]["items"]
    assert (ln["cost_kind"], ln["cost_price"], ln["loss"], ln["final_unit_price"]) == ("beli", 40000, True, 38000)
    assert ln["margin_actual_pct"] == pytest.approx(-5) and (lain["cost_kind"], lain["cost_price"]) == ("makloon", 29000)
    assert await db.notifications.count_documents({"ref": {"$regex": od["id"]}}) > 0   # menjadi rugi → diberitahukan

    # Harga PO dikoreksi sebelum barang datang: yang dipakai harga saat diterima.
    await db.purchase_orders.update_one({"id": po["id"]}, {"$set": {"items.0.price": 39000, "items.0.line_total": 3900000}})
    await _terima(klien, kepala_admin, db, d, po["id"], va)
    ln = (await _od(db, od))["pricing"]["items"][0]
    assert (ln["cost_price"], ln["loss"], ln["cost_at_lock"]["cost_price"]) == (39000, True, 29000)
    s1, s2 = (await db.sales_orders.find_one({"id": od["so"]}, {"_id": 0}))["items"]
    assert (s1["cost_price"], s1["unit_cost"], s1["price"]) == (39000, 39000, 38000)
    assert (s2["cost_price"], s2["unit_cost"]) == (29000, 29000)
    assert (await db.products.find_one({"id": va}, {"_id": 0}))["harga_pokok"] == 39000


async def test_insentif_dan_analitik_membaca_biaya_beli(klien, kepala_admin, db, d):
    """`unit_cost` baris ikut harga beli walau sebelumnya sudah berbeda dari harga pokok, tetapi tidak bila stoknya campuran."""
    from services import special_order_beli as beli
    for campur in (False, True):
        od = await _dua(klien, kepala_admin, db, d)
        a, va = od["i"][0], od["w"][0]["v"]
        await _jalur(klien, kepala_admin, {**od, "items": [{"id": a}]}, "purchase")
        await db.sales_orders.update_one({"id": od["so"]}, {"$set": {"items.0.unit_cost": 31000}})
        po = uid("po")
        await db.purchase_orders.insert_one({"id": po, "po_number": po, "special_order_id": od["id"], "status": "completed", "entity_id": KSC,
                                             "items": [{"product_id": va, "quantity": 100, "quantity_base": 100, "price": 40000, "received_qty": 100}]})
        await db.inventory_rolls.insert_many([
            {"id": uid("roll"), "product_id": va, "po_id": p, "unit_cost": c, "length_remaining": 50}
            for p, c in ((po, 40000), *([(uid("po"), 22000)] if campur else []))])
        await beli.samakan_biaya(od["id"], {"name": "Uji", "email": ""})
        it = (await db.sales_orders.find_one({"id": od["so"]}, {"_id": 0}))["items"][0]
        assert (it["cost_price"], it["unit_cost"]) == (40000, 31000 if campur else 40000)


async def test_kembali_ke_makloon_memakai_biaya_saat_dikunci(klien, kepala_admin, db, d):
    od = await _dua(klien, kepala_admin, db, d)
    a, va = od["i"][0], od["w"][0]["v"]
    satu = {**od, "items": [{"id": a}]}
    await _jalur(klien, kepala_admin, satu, "purchase")
    await _kontrak_beli(db, d, va)
    pr = (await _buat_pr(klien, kepala_admin, od, item_key=a)).json()["pr"]
    await _setujui(db, pr["id"])
    po = (await _jadi_po(klien, kepala_admin, d, pr["id"])).json()["po"]
    assert (await _od(db, od))["pricing"]["items"][0]["cost_price"] == 40000
    await db.purchase_orders.update_one({"id": po["id"]}, {"$set": {"status": "cancelled"}})
    await _jalur(klien, kepala_admin, satu, "makloon")
    ln = (await _od(db, od))["pricing"]["items"][0]
    assert (ln["cost_kind"], ln["cost_price"], ln["loss"]) == ("makloon", 29000, False)


async def test_pr_manual_untuk_barangnya_ikut_tertaut(klien, kepala_admin, db, d):
    od = await _dua(klien, kepala_admin, db, d)
    (a, b), (va, _vb) = od["i"], [w["v"] for w in od["w"]]
    isi = {"entity_id": KSC, "source": "manual", "warehouse_id": d["wh"], "reason": "beli jadi", "route_reason": "beli jadi", "submit_now": True,
           "items": [{"product_id": va, "quantity": 100, "unit": "yard", "est_price": 40000, "fulfillment_mode": "purchase"}]}
    r = await klien.post("/api/purchase-requisitions", headers=kepala_admin, json=isi)
    assert r.status_code == 400 and "R&D" in r.json()["detail"]   # jalurnya masih makloon: syarat rilis tetap berlaku
    await _jalur(klien, kepala_admin, {**od, "items": [{"id": a}]}, "purchase")
    r = await klien.post("/api/purchase-requisitions", headers=kepala_admin, json=isi)
    assert r.status_code == 200, r.text
    pr = r.json()
    satu, dua = (await _panel(klien, kepala_admin, od))["items"]
    assert (satu["pr"]["number"], satu["can_create_pr"], dua["can_create_pr"]) == (pr["number"], False, False)   # barang 2 menunggu rilis lewat realisasi
    r = await _buat_pr(klien, kepala_admin, od, item_key=a)
    assert r.status_code == 400 and "sudah punya PR" in r.json()["detail"]
    assert (await db.purchase_requisitions.find_one({"id": pr["id"]}, {"_id": 0}))["order_briefs"]   # catatan pesanan ikut
    await _setujui(db, pr["id"])
    await _kontrak_beli(db, d, va)
    po = (await _jadi_po(klien, kepala_admin, d, pr["id"])).json()["po"]
    kini = await _od(db, od)
    assert [x["id"] for x in kini["fulfillment"][a]["docs"]] == [po["id"]] and kini["status"] == "in_production"
    assert po["special_order_item_key"] == a and b not in kini["fulfillment"]


async def test_dihentikan_tetap_tidak_bisa_dibeli(klien, kepala_admin, db, d):
    od = await _dua(klien, kepala_admin, db, d, rilis="dihentikan")
    await _jalur(klien, kepala_admin, {**od, "items": [{"id": od["i"][0]}]}, "purchase")
    r = await _buat_pr(klien, kepala_admin, od, item_key=od["i"][0])
    assert r.status_code == 400 and "sudah dihentikan" in r.json()["detail"]   # PP-07 — kalimatnya tidak lagi menyuruh menjalankan R&D


async def test_pemasok_bukan_pemenang_lewat_halaman_pr(klien, kepala_admin, db, d):
    od = await _dua(klien, kepala_admin, db, d, ("supplier", "supplier"))
    a, va = od["i"][0], od["w"][0]["v"]
    pr = (await _buat_pr(klien, kepala_admin, od, item_key=a)).json()["pr"]
    await _setujui(db, pr["id"])
    await _kontrak_beli(db, d, va, 36000, d["sup2"])
    r = await _jadi_po(klien, kepala_admin, d, pr["id"], d["sup2"])
    assert r.status_code == 400 and "bukan pemenang" in r.json()["detail"] and "alasan" in r.json()["detail"].lower()
    assert await db.purchase_orders.count_documents({"pr_ids": pr["id"]}) == 0
    r = await _jadi_po(klien, kepala_admin, d, pr["id"], d["sup2"], supplier_reason="pemenang kehabisan benang")
    assert r.status_code == 200, r.text
    po, ingat = r.json()["po"], " ".join(r.json()["warnings"])
    assert "bukan pemenang sample" in ingat and "melewati tenggat" in ingat   # kalimat yang sama dengan panel pemenuhan
    satu = (await _panel(klien, kepala_admin, od))["items"][0]
    assert all(w in ingat for w in satu["warnings"]) and len(satu["warnings"]) == 2
    kini = await _od(db, od)
    assert po["special_order_id"] == od["id"] and kini["fulfillment"][a]["docs"][0]["id"] == po["id"]
    assert any("benang" in (h.get("note") or "") for h in kini["status_history"])
    ln = kini["pricing"]["items"][0]
    assert (ln["cost_kind"], ln["cost_price"], ln["loss"]) == ("beli", 36000, False)


async def test_pemenangnya_sendiri_tanpa_alasan_dan_tanpa_perubahan_biaya(klien, kepala_admin, db, d):
    od = await _dua(klien, kepala_admin, db, d, ("supplier", "supplier"))
    r = await _buat_pr(klien, kepala_admin, od)   # tanpa menyebut barang = semua yang belum punya PR
    assert r.status_code == 200, r.text
    prs = await db.purchase_requisitions.find({"source_ref_id": od["id"]}, {"_id": 0}).to_list(5)
    assert sorted(p["source_item_key"] for p in prs) == sorted(od["i"])
    for p in prs:
        await _setujui(db, p["id"])
    r = await klien.post("/api/purchase-requisitions/realize-many", headers=kepala_admin,
                         json={"pr_refs": [{"pr_id": p["id"]} for p in prs], "supplier_id": d["sup"]})
    assert r.status_code == 200, r.text
    po = r.json()["po"]
    assert r.json()["warnings"] == [] and sorted(po["special_order_item_keys"]) == sorted(od["i"])
    kini = await _od(db, od)
    assert all(kini["fulfillment"][x]["docs"][0]["id"] == po["id"] for x in od["i"])
    assert [(x["cost_kind"], x["cost_price"]) for x in kini["pricing"]["items"]] == [("kontrak", 40000)] * 2


async def test_satu_po_untuk_dua_pesanan_khusus(klien, kepala_admin, db, d):
    from services import special_order_fulfillment as ful
    from services.qc_service import process_qc_decision
    ods, prs = [], []
    for _ in range(2):
        w = {**await _pemasok(db, d), "jenis": "supplier"}
        od = await pesanan(db, d, w, harga=50000)
        await db.md_samples.update_one({"id": od["sample_ids"][0]}, {"$set": {"decision.partner_kind": "supplier"}})
        ods.append({**od, "v": w["v"]})
        prs.append((await _buat_pr(klien, kepala_admin, od)).json()["pr"])
        await _setujui(db, prs[-1]["id"])
    r = await klien.post("/api/purchase-requisitions/realize-many", headers=kepala_admin,
                         json={"pr_refs": [{"pr_id": p["id"]} for p in prs], "supplier_id": d["sup"]})
    assert r.status_code == 200, r.text
    po = r.json()["po"]
    assert sorted(ful.pesanan_khusus_po(po)) == sorted(o["id"] for o in ods)
    tugas = [await _terima(klien, kepala_admin, db, d, po["id"], o["v"]) for o in ods]
    assert [(await _od(db, o))["status"] for o in ods] == ["in_production"] * 2   # masih menunggu QC
    for n, t in enumerate(reversed(tugas), 1):   # barang pesanan kedua lulus lebih dulu: tidak tertahan pesanan pertama
        await process_qc_decision(await db.wms_tasks.find_one({"id": t}, {"_id": 0}), 100, 0, "", "", {"id": "u", "name": "Uji"}, accept_grade="A")
        assert [(await _od(db, o))["status"] for o in reversed(ods)] == (["ready"] * n + ["in_production"] * (2 - n))
