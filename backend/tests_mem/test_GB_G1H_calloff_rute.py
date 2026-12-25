"""G1-H (tinjauan 7, butir 5) — call-off yang dinaikkan melewati sisa kontrak wajib disetujui seperti call-off berlebih; rute makloon
yang tidak ditandai utama tetap dikenali; pesan menyebut nama status, bukan kodenya."""
import pytest

from pembantu_g1h import KSC, buat_dunia, uid, warna
from test_GB_G1H_ubah_po_menunggu import JT, _aturan, _batas, _daftar_harga, _ubah  # noqa: F401
from test_latih_s2_amandemen_po import bahan  # noqa: F401 — fixture

pytestmark = pytest.mark.anyio


async def _kontrak(klien, bahan, qty=100, **lain):  # noqa: F811
    r = await klien.post("/api/purchase-orders/blanket", headers=bahan["h_buat"], json={
        "supplier_id": bahan["sid"], "warehouse_id": bahan["wid"], "entity_id": KSC, "valid_from": "2026-01-01", "valid_until": "2099-12-31",
        "items": [{"product_id": bahan["pid"], "contract_qty": qty, "unit": "yard", "contract_price": 10_000}], **lain})
    assert r.status_code == 200, r.text
    return r.json()


async def _tarik(klien, bahan, induk, qty):  # noqa: F811
    r = await klien.post(f"/api/purchase-orders/{induk['id']}/call-off", headers=bahan["h_buat"], json={
        "items": [{"product_id": bahan["pid"], "quantity": qty, "unit": "yard"}], "expected_delivery_date": "2099-01-20", "route_reason": "uji"})
    assert r.status_code == 200, r.text
    return r.json()


async def _amend(klien, bahan, po, **isi):  # noqa: F811
    return await klien.post(f"/api/purchase-orders/{po['id']}/amend", headers=bahan["h_buat"], json={"reason": "Uji call-off", **isi})


async def test_call_off_dinaikkan_melewati_sisa_menunggu(klien, kepala_admin, db, bahan):  # noqa: F811
    induk = await _kontrak(klien, bahan)
    po = await _tarik(klien, bahan, induk, 60)
    assert po["status"] == "pending"
    d = await _ubah(klien, bahan, po, quantity=100)
    assert (d["status"], d["approval_reason"]) == ("pending", "")   # sisa kontrak dihitung tanpa call-off ini sendiri
    d = await _ubah(klien, bahan, po, quantity=200)
    assert (d["status"], d["approval_status"], d["approval_reason"]) == ("waiting_approval", "pending", "blanket_overcall")
    assert "minta 200, sisa 100" in d["call_off_note"] and "melewati sisa kontrak" in d["timeline"][-1]["note"]
    r = await klien.post(f"/api/purchase-orders/{po['id']}/reject", headers=kepala_admin, json={"reason": "tidak perlu"})
    assert r.status_code == 200, r.text
    kini = await db.purchase_orders.find_one({"id": po["id"]}, {"_id": 0})
    assert (kini["status"], kini["items"][0]["quantity"], kini["call_off_note"]) == ("pending", 100, "")


async def test_call_off_kedua_memperhitungkan_yang_lain(klien, db, bahan):  # noqa: F811
    induk = await _kontrak(klien, bahan)
    await _tarik(klien, bahan, induk, 70)
    po = await _tarik(klien, bahan, induk, 20)
    assert (await _ubah(klien, bahan, po, quantity=30))["status"] == "pending"
    assert (await _ubah(klien, bahan, po, quantity=31))["status"] == "waiting_approval"


async def test_call_off_naik_nilai_atau_turun(klien, db, bahan):  # noqa: F811
    induk = await _kontrak(klien, bahan)
    po = await _tarik(klien, bahan, induk, 100)
    assert (await _ubah(klien, bahan, po, notes="Titip salam"))["status"] == "pending"   # tidak ada yang naik
    await _daftar_harga(db, bahan, 12_000)
    d = await _ubah(klien, bahan, po, quantity=100, price=12_000)   # jumlahnya cukup, plafon nilainya tidak
    assert (d["status"], d["approval_reason"]) == ("waiting_approval", "blanket_overcall")
    d = await _ubah(klien, bahan, po, quantity=50)
    assert d["status"] == "waiting_approval"   # yang belum diputus tidak hilang karena diubah lagi
    assert (await _ubah(klien, bahan, po, quantity=100))["status"] == "pending"   # kembali ke isi yang berlaku


async def test_call_off_kontrak_ditutup_tidak_bisa_ditambah(klien, db, bahan):  # noqa: F811
    induk = await _kontrak(klien, bahan)
    po = await _tarik(klien, bahan, induk, 50)
    await db.purchase_orders.update_one({"id": induk["id"]}, {"$set": {"status": "closed"}})
    r = await _amend(klien, bahan, po, items=[{"product_id": bahan["pid"], "quantity": 60, "unit": "yard", "price": 10_000}])
    assert r.status_code == 400 and induk["po_number"] in r.json()["detail"] and "ditutup" in r.json()["detail"], r.text
    assert (await _ubah(klien, bahan, po, quantity=40))["status"] == "pending"


# ═══ Rute makloon yang tidak ditandai utama ═════════════════════════════════════════════════════════════════════════
@pytest.mark.parametrize("ada_utama", [False, True])
async def test_rute_makloon_bukan_utama_dikenali(db, ada_utama):
    from services import product_route_service as prs
    d = await buat_dunia(db)
    w = await warna(db, d)
    await db.product_routes.update_many({"template_id": d["tpl"]}, {"$set": {"is_primary": False}})
    if ada_utama:
        rute = await db.product_routes.find_one({"template_id": d["tpl"]}, {"_id": 0})
        await db.product_routes.insert_one({**rute, "id": uid("rute"), "name": "Beli jadi", "is_primary": True, "steps": [{"kind": "purchase", "seq": 1}]})
    out = await prs.rantai_rute(w["v"], KSC)
    assert prs.route_mode(out["route"]) == "makloon" and not out.get("reason"), out.get("reason")
    st, = (await prs.plan_makloon(w["v"], 100, KSC))["payload"]["steps"]
    assert st["makloon_id"] == w["mitra"]


# ═══ Pesan memakai nama status ══════════════════════════════════════════════════════════════════════════════════════
async def test_pesan_pr_memakai_nama_status(klien, kepala_admin, db, bahan):  # noqa: F811
    r = await klien.post("/api/purchase-requisitions", headers=kepala_admin, json={
        "entity_id": KSC, "source": "manual", "warehouse_id": bahan["wid"], "reason": "stok", "route_reason": "uji", "submit_now": True,
        "items": [{"product_id": bahan["pid"], "quantity": 1, "unit": "yard", "est_price": 100, "fulfillment_mode": "purchase"}]})
    assert r.status_code == 200, r.text
    pr = r.json()
    await db.purchase_requisitions.update_one({"id": pr["id"]}, {"$set": {"status": "converted"}})
    for aksi in ("approve", "reject", "cancel"):
        r = await klien.post(f"/api/purchase-requisitions/{pr['id']}/{aksi}", headers=kepala_admin, json={"notes": "uji", "reason": "uji"})
        assert r.status_code >= 400 and "converted" not in r.text and "jadi po" in r.text.lower(), r.text
