"""G1-H (X1-01) — tombol realisasi pesanan khusus jalur makloon melahirkan order makloon yang tertaut ke pesanannya.

Dulu: rute hasil keputusan R&D tidak punya resep, jadi realisasi selalu ditolak "isi alasan qty bahan manual" padahal
jumlah bahannya dihitung sistem dari rute; dan order makloon yang dibuat lewat permintaan pembelian tidak tertaut.
"""
import asyncio

import pytest

from pembantu_g1h import buat_dunia, pesanan, realisasi, spk_pesanan, tanpa_rujukan_roll, warna

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module")
async def d(db):
    return await buat_dunia(db)


@pytest.fixture(autouse=True)
def _tanpa_roll(monkeypatch):
    tanpa_rujukan_roll(monkeypatch)


async def _pr(db, od):
    return await db.purchase_requisitions.find_one({"source_ref_id": od["id"]}, {"_id": 0}, sort=[("created_at", -1)])


async def test_realisasi_melahirkan_order_makloon_dengan_alasan_jumlah_bahan(klien, kepala_admin, db, d):
    w = await warna(db, d)
    od = await pesanan(db, d, w)
    r = await realisasi(klien, kepala_admin, od, d)
    assert r.status_code == 200, r.text
    mko, = await spk_pesanan(db, od)
    assert mko["material_basis"] == "manual" and "rute" in mko["manual_material_reason"].lower()
    assert (mko["special_order_number"], mko["special_order_item_id"]) == (od["number"], od["items"][0]["id"])
    segar = await db.special_orders.find_one({"id": od["id"]}, {"_id": 0})
    st = segar["fulfillment"][od["items"][0]["id"]]
    assert [x["id"] for x in st["docs"]] == [mko["id"]] and st["status"] == "realized"
    assert segar["status"] == "in_production" and segar["linked_mko_id"] == mko["id"]


async def test_realisasi_ulang_menemukan_order_makloon_yang_sama(klien, kepala_admin, db, d):
    od = await pesanan(db, d, await warna(db, d))
    assert (await realisasi(klien, kepala_admin, od, d)).status_code == 200
    # catatan dokumen di pesanan hilang (proses mati di tengah) → realisasi ulang menemukan order yang sudah ada
    kunci = od["items"][0]["id"]
    await db.special_orders.update_one({"id": od["id"]}, {"$set": {f"fulfillment.{kunci}.docs": []}})
    r = await realisasi(klien, kepala_admin, od, d)
    assert r.status_code == 200, r.text
    assert len(await spk_pesanan(db, od)) == 1
    segar = await db.special_orders.find_one({"id": od["id"]}, {"_id": 0})
    assert len(segar["fulfillment"][kunci]["docs"]) == 1


async def test_lewat_permintaan_pembelian_tetap_tertaut(klien, kepala_admin, db, d):
    """PR pesanan khusus direalisasi dari halaman PR (isi wizard) → order makloon tertaut & pesanan ikut bergerak."""
    from services import special_order_fulfillment as ful
    w = await warna(db, d)
    od = await pesanan(db, d, w)
    n = (await ful.needs(od))[0]
    pr = await ful.ensure_pr(od, n, "makloon", {"name": "Uji"}, d["wh"])
    await db.purchase_requisitions.update_one({"id": pr["id"]}, {"$set": {"status": "approved"}})
    pre = await klien.get(f"/api/purchase-requisitions/{pr['id']}/makloon-prefill", headers=kepala_admin,
                          params={"line_no": 1})
    assert pre.status_code == 200, pre.text
    isi = pre.json()["payload"]
    assert "rute" in isi["manual_material_reason"].lower()   # wizard terisi, tidak meminta alasan lagi
    r = await klien.post(f"/api/purchase-requisitions/{pr['id']}/realize-makloon", headers=kepala_admin,
                         json={"line_no": 1, "payload": isi})
    assert r.status_code == 200, r.text
    mko = await db.makloon_orders.find_one({"id": r.json()["makloon_order"]["id"]}, {"_id": 0})
    assert mko["special_order_id"] == od["id"] and mko["special_order_item_id"] == od["items"][0]["id"]
    segar = await db.special_orders.find_one({"id": od["id"]}, {"_id": 0})
    assert segar["status"] == "in_production"
    assert [x["id"] for x in segar["fulfillment"][od["items"][0]["id"]]["docs"]] == [mko["id"]]
    r = await realisasi(klien, kepala_admin, segar, d)   # tombol realisasi sesudahnya: sudah ada, bukan galat
    assert r.status_code == 200, r.text
    assert len(await spk_pesanan(db, od)) == 1


async def test_dua_realisasi_bersamaan_satu_order(klien, kepala_admin, db, d):
    from services import special_order_fulfillment as ful
    od = await pesanan(db, d, await warna(db, d))
    pr = await ful.ensure_pr(od, (await ful.needs(od))[0], "makloon", {"name": "Uji"}, d["wh"])
    await db.purchase_requisitions.update_one({"id": pr["id"]}, {"$set": {"status": "approved"}})
    kirim = lambda: klien.post(f"/api/purchase-requisitions/{pr['id']}/realize-makloon", headers=kepala_admin,  # noqa: E731
                               json={"line_no": 1, "payload": {}})
    hasil = await asyncio.gather(kirim(), kirim(), realisasi(klien, kepala_admin, od, d))
    assert await db.makloon_orders.count_documents({"pr_id": pr["id"]}) == 1, [x.text[:200] for x in hasil]
    assert "saga_lock" not in await db.purchase_requisitions.find_one({"id": pr["id"]}, {"_id": 0})


async def test_order_makloon_batal_membuka_lagi_permintaannya(klien, kepala_admin, db, d):
    """Dibatalkan dari halaman Order Makloon → baris permintaan terbuka lagi, realisasi ulang melahirkan order baru."""
    od = await pesanan(db, d, await warna(db, d))
    assert (await realisasi(klien, kepala_admin, od, d)).status_code == 200
    lama, = await spk_pesanan(db, od)
    r = await klien.post(f"/api/makloon-orders/{lama['id']}/cancel", headers=kepala_admin,
                         json={"reason": "salah jadwal mitra"})
    assert r.status_code == 200, r.text
    pr = await _pr(db, od)
    assert pr["items"][0]["realized_qty"] == 0 and pr["status"] == "approved" and pr["makloon_order_ids"] == []
    r = await realisasi(klien, kepala_admin, od, d)
    assert r.status_code == 200, r.text
    hidup = [m for m in await spk_pesanan(db, od) if m["status"] != "cancelled"]
    assert len(hidup) == 1 and hidup[0]["id"] != lama["id"]
    kini = await db.special_orders.find_one({"id": od["id"]}, {"_id": 0})   # tautan utama pesanan ikut pindah dari yang batal
    assert (kini["linked_mko_id"], kini["linked_mko_number"]) == (hidup[0]["id"], hidup[0]["mko_number"])


async def test_jumlah_bahan_isian_orang_tetap_wajib_beralasan(klien, kepala_admin, db, d):
    """Aturan lama tetap: jumlah bahan yang diketik orang tanpa resep dan tanpa alasan ditolak."""
    w = await warna(db, d)
    r = await klien.post("/api/makloon-orders", headers=kepala_admin, json={
        "mode": "process_only", "material_product_id": d["m"], "material_qty": 100, "material_unit": "yard",
        "from_warehouse_id": d["wh"], "purpose": {"kind": "stok"},
        "steps": [{"stage_code": "celup", "process_type": "celup", "makloon_id": d["a"], "output_product_id": w["v"]}]})
    assert r.status_code == 422, r.text


async def test_rute_belum_lengkap_disebut_apa_yang_kurang(klien, kepala_admin, db, d):
    """Rute ada tetapi bahan masuknya kosong → pesannya menunjuk rute itu, bukan menyuruh membuat resep."""
    w = await warna(db, d)
    od = await pesanan(db, d, w)
    await db.product_routes.update_many({"template_id": d["tpl"]}, {"$set": {"steps.0.input_product_id": ""}})
    try:
        r = await realisasi(klien, kepala_admin, od, d)
        assert r.status_code == 400, r.text   # tinjauan 5: ditolak sebelum PR lahir, bukan 200 "data master kurang"
        assert await db.purchase_requisitions.count_documents({"source_ref_id": od["id"]}) == 0
        galat = r.json()["detail"]
        assert "Rute belum menyebut bahan masuk" in galat and "Resep Proses" not in galat
    finally:
        await db.product_routes.update_many({"template_id": d["tpl"]}, {"$set": {"steps.0.input_product_id": d["m"]}})
