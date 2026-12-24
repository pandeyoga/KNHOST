"""G1-H (X1-03) — kebutuhan makloon dihitung dalam satuan dasar barang, bukan angka di dokumen.

Pesanan 100 meter untuk barang ber-yard = 109,36 yard. Dulu bahan dihitung untuk 100 yard, lalu permintaannya dianggap lunas."""
import pytest

from pembantu_g1h import KSC, buat_dunia, pesanan, realisasi, spk_pesanan, tanpa_rujukan_roll, warna

pytestmark = pytest.mark.anyio


@pytest.fixture(autouse=True)
def _tanpa_roll(monkeypatch):
    tanpa_rujukan_roll(monkeypatch)


@pytest.fixture(scope="module")
async def d(db):
    d = await buat_dunia(db)
    d["w"] = await warna(db, d)
    return d


async def test_seratus_meter_dihitung_sebagai_yard(klien, kepala_admin, db, d):
    od = await pesanan(db, d, d["w"], unit="meter")
    assert (await realisasi(klien, kepala_admin, od, d)).status_code == 200
    mko, = await spk_pesanan(db, od)
    assert mko["final_output_unit"] == "yard"
    assert mko["forecast"]["expected_finished_qty"] == pytest.approx(109.36, abs=0.02)
    assert mko["material_qty"] == pytest.approx(109.36, abs=0.02)      # kain dasar & jadi sama gramasi/lebar, tanpa susut
    pr = await db.purchase_requisitions.find_one({"id": mko["pr_id"]}, {"_id": 0})
    assert (pr["items"][0]["realized_qty"], pr["items"][0]["unit"], pr["realization_status"]) == (100, "meter", "realized")
    r = await klien.get(f"/api/special-orders/{od['id']}/fulfillment", headers=kepala_admin)
    n = r.json()["items"][0]
    assert (n["quantity"], n["unit"], n["quantity_base"], n["base_unit"]) == (100, "meter", 109.36, "yard")
    assert not n["warnings"], n["warnings"]


async def test_order_untuk_sebagian_tidak_melunasi_permintaan(klien, kepala_admin, db, d):
    """Order makloon untuk 54,68 yard = 50 dari 100 meter: sisa 50 meter tetap terbuka dan disebut di pemenuhan."""
    from services import special_order_fulfillment as ful
    od = await pesanan(db, d, d["w"], unit="meter")
    pr = await ful.ensure_pr(od, (await ful.needs(od))[0], "makloon", {"name": "Uji"}, d["wh"])
    await db.purchase_requisitions.update_one({"id": pr["id"]}, {"$set": {"status": "approved"}})
    isi = (await klien.get(f"/api/purchase-requisitions/{pr['id']}/makloon-prefill?line_no=1", headers=kepala_admin)).json()
    assert (isi["target_output_qty"], isi["target_output_unit"]) == (109.36, "yard")
    r = await klien.post(f"/api/purchase-requisitions/{pr['id']}/realize-makloon", headers=kepala_admin,
                         json={"line_no": 1, "payload": {**isi["payload"], "material_qty": 54.68,
                                                         "manual_material_reason": "bertahap"}})
    assert r.status_code == 200, r.text
    baris = r.json()["pr"]["items"][0]
    assert baris["realized_qty"] == pytest.approx(50, abs=0.02) and r.json()["pr"]["realization_status"] == "partially_realized"
    w, = (await ful.progress(await db.special_orders.find_one({"id": od["id"]}, {"_id": 0})))["items"][0]["warnings"]
    assert "yard" in w and "109.36" in w
    sisa = (await klien.get(f"/api/purchase-requisitions/{pr['id']}/makloon-prefill?line_no=1", headers=kepala_admin)).json()
    assert sisa["target_output_qty"] == pytest.approx(54.68, abs=0.03)


async def test_cadangan_bahan_permintaan_ikut_satuan_dasar(db, d):
    from services import material_reservation_service as mres, special_order_fulfillment as ful
    od = await pesanan(db, d, d["w"], unit="meter")
    pr = await ful.ensure_pr(od, (await ful.needs(od))[0], "makloon", {"name": "Uji"}, d["wh"])
    await db.purchase_requisitions.update_one({"id": pr["id"]}, {"$set": {"status": "approved"}})
    await mres.reserve_for_pr(pr["id"], "Uji")
    res = await db.material_reservations.find_one({"pr_id": pr["id"]}, {"_id": 0})
    assert res["required_qty"] == pytest.approx(109.36, abs=0.02) and res["target_output_qty"] == 109.36


async def test_saran_beli_ulang_menjumlah_permintaan_dalam_satuan_dasar(db, d):
    from services.purchase_requisition_service import reorder_suggestions
    w = await warna(db, d)
    await db.products.update_one({"id": w["v"]}, {"$set": {"reorder_point": 500}})
    await db.purchase_requisitions.insert_many([
        {"id": f"pr_a_{w['v']}", "number": "PR-A", "entity_id": KSC, "status": "approved", "items": [
            {"product_id": w["v"], "quantity": 100, "unit": "meter", "base_unit": "yard", "quantity_base": 109.36}]},
        {"id": f"pr_b_{w['v']}", "number": "PR-B", "entity_id": KSC, "status": "approved", "items": [   # PR lama tanpa satuan dasar
            {"product_id": w["v"], "quantity": 100, "unit": "meter"}]}])
    baris = next(r for r in (await reorder_suggestions(KSC))["items"] if r["product_id"] == w["v"])
    assert baris["on_request"] == pytest.approx(218.72, abs=0.01)


async def test_saran_beli_ulang_tidak_menghitung_dua_kali_yang_sudah_jadi_po(db, d):
    """PR 100 yard yang 60 yard-nya sudah menjadi PO: 40 diminta + 60 dipesan, bukan 100 + 60."""
    from services.purchase_requisition_service import reorder_suggestions
    w = await warna(db, d)
    po = {"type": "purchase_order", "ref_id": f"po_{w['v']}", "qty": 60}
    await db.products.update_one({"id": w["v"]}, {"$set": {"reorder_point": 150}})
    await db.purchase_requisitions.insert_many([
        {"id": f"pr_{n}_{w['v']}", "number": f"PR-{n}", "entity_id": KSC, "status": "approved", "items": [
            {"product_id": w["v"], "quantity": q, "unit": "yard", "realized_qty": 60, "realizations": rz}]}
        for n, q, rz in ((1, 100, [po, {**po, "ref_id": "po_batal", "voided": True}]), (2, 60, [po]))])
    await db.purchase_orders.insert_one({"id": f"po_{w['v']}", "entity_id": KSC, "status": "pending", "items": [
        {"product_id": w["v"], "quantity": 60, "unit": "yard", "received_qty": 0}]})
    baris = next(r for r in (await reorder_suggestions(KSC))["items"] if r["product_id"] == w["v"])
    assert (baris["on_request"], baris["on_order"], baris["projected"], baris["existing_prs"]) == (40, 60, 100, ["PR-1"])
    await db.purchase_requisitions.insert_one({"id": f"pr_3_{w['v']}", "number": "PR-3", "entity_id": KSC, "status": "approved", "items": [
        {"product_id": w["v"], "quantity": 10, "unit": "yard", "realized_qty": 10, "realizations": [{"type": "makloon_order", "ref_id": "mko_x", "qty": 10}]}]})
    baris = next(r for r in (await reorder_suggestions(KSC))["items"] if r["product_id"] == w["v"])
    assert baris["on_request"] == 50   # order makloon tidak terbaca di "sedang dipesan"


async def test_jumlah_dasar_satu_pembantu(db, d):
    from services import uom_rules_service as uomr
    yard = {"id": "x", "base_unit": "yard"}
    assert await uomr.jumlah_dasar({"quantity": 100, "unit": "yard"}, yard) == 100
    assert await uomr.jumlah_dasar({"quantity": 100, "unit": "meter"}, yard) == 109.36
    simpan = {"quantity": 100, "unit": "roll", "base_unit": "yard", "quantity_base": 5000}   # faktor yang sudah tercatat menang
    assert await uomr.jumlah_dasar(simpan, yard) == 5000 and await uomr.jumlah_dasar(simpan, yard, 50) == 2500
    with pytest.raises(uomr.UomRuleError):
        await uomr.jumlah_dasar({"quantity": 1, "unit": "roll"}, yard)
