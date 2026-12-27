"""G1-H × G6-A — jumlah yang sudah dibeli punya satu sumber (catatan realisasi di PR), juga untuk PR manual yang barangnya
SKU pesanan khusus: PO dikurangi, ditutup, batal, atau lahir dari penawaran → catatan di pesanannya ikut."""
import pytest

from pembantu_g1h import KSC, pesanan, tanpa_rujukan_roll, uid
from pembantu_g6a import baca_pr, po_hidup, rfq_terbuka, ubah_jumlah_po
from pembantu_rqc import larik_bertapis
from test_GB_G1H_ganti_ke_beli import _kontrak_beli, d  # noqa: F401
from test_GB_G1H_jalur_biaya import _pemasok

pytestmark = pytest.mark.anyio
ALASAN = "pemenang kehabisan benang"


@pytest.fixture(autouse=True)
def _tiruan(monkeypatch):
    tanpa_rujukan_roll(monkeypatch)
    with larik_bertapis():
        yield


async def _pr_manual(klien, h, db, d, *, tambahan=(), qty=100.0, unit="yard"):
    """Pesanan khusus 100 yard yang pemenangnya pemasok; PR-nya diketik sendiri di Permintaan Pembelian dan sudah disetujui."""
    w = await _pemasok(db, d)
    od = await pesanan(db, d, w, harga=50000)
    await db.md_samples.update_one({"id": od["sample_ids"][0]}, {"$set": {"decision.partner_kind": "supplier"}})
    await db.products.update_one({"id": w["v"]}, {"$set": {"special_order_id": od["id"]}})
    r = await klien.post("/api/purchase-requisitions", headers=h, json={
        "entity_id": KSC, "source": "manual", "warehouse_id": d["wh"], "reason": "beli jadi", "route_reason": "beli jadi",
        "submit_now": True, "items": [
            {"product_id": v, "quantity": q, "unit": u, "est_price": 40000, "fulfillment_mode": "purchase"}
            for v, q, u in ((w["v"], qty, unit), *tambahan)]})
    assert r.status_code == 200, r.text
    await db.purchase_requisitions.update_one({"id": r.json()["id"]}, {"$set": {"status": "approved"}})
    return od, w["v"], r.json()["id"]


async def _beli(klien, h, d, pr_id, sup="", line_nos=None, **isi):
    r = await klien.post("/api/purchase-requisitions/realize-many", headers=h,
                         json={"pr_refs": [{"pr_id": pr_id, "line_nos": line_nos or []}], "supplier_id": sup or d["sup"], "warehouse_id": d["wh"], **isi})
    assert r.status_code == 200, r.text
    return r.json()["po"]


async def _barang(klien, h, od):
    r = await klien.get(f"/api/special-orders/{od['id']}/fulfillment", headers=h)
    assert r.status_code == 200, r.text
    return r.json()["items"][0]


async def _tercatat(db, od):
    od = await db.special_orders.find_one({"id": od["id"]}, {"_id": 0})
    return [x["quantity"] for x in od["fulfillment"][od["items"][0]["id"]]["docs"]]


async def test_pr_manual_po_dikurangi_sisanya_dari_pemenang(klien, kepala_admin, db, d):  # noqa: F811
    """Barang lain di PR yang sama tidak ikut dihitung, tidak ikut dibeli dari tombol di pesanan, dan peringatan pemasok lain di
    PO pertama tidak hilang ketika sisanya dibeli dari pemenang."""
    lain = (await _pemasok(db, d))["v"]
    od, v, pr = await _pr_manual(klien, kepala_admin, db, d, tambahan=((lain, 30.0, "yard"),))
    for x in (v, lain):
        await _kontrak_beli(db, d, x, 36000, d["sup2"])
    po = await _beli(klien, kepala_admin, d, pr, d["sup2"], line_nos=[1], supplier_reason=ALASAN)
    assert await _tercatat(db, od) == [100]
    r = await ubah_jumlah_po(klien, kepala_admin, po, 60)
    assert r.status_code == 200, r.text
    n = await _barang(klien, kepala_admin, od)
    assert (await _tercatat(db, od), n["status"], n["sisa_beli"]) == ([60], "partial", 40)
    r = await klien.post(f"/api/special-orders/{od['id']}/fulfillment/{od['items'][0]['id']}/realize", headers=kepala_admin,
                         json={"warehouse_id": d["wh"]})
    assert r.status_code == 200, r.text
    pos = await po_hidup(db, v)
    assert [(p["supplier_id"], [i["quantity"] for i in p["items"]]) for p in pos] == [(d["sup2"], [60]), (d["sup"], [40])]
    n = await _barang(klien, kepala_admin, od)
    assert (await _tercatat(db, od), n["status"], n["sisa_beli"]) == ([60, 40], "realized", 0)
    assert [w for w in n["warnings"] if "bukan pemenang" in w] == [
        f"{po['po_number']} memakai pemasok yang bukan pemenang sample. Alasan: {ALASAN}"]
    assert [it["realized_qty"] for it in (await baca_pr(db, pr))["items"]] == [100, 0]
    # Biaya = rata-rata tertimbang jumlah yang masih berlaku: 60 × 36.000 + 40 × 40.000.
    assert (await db.special_orders.find_one({"id": od["id"]}))["pricing"]["cost_price"] == 37600
    r = await klien.post(f"/api/purchase-orders/{pos[1]['id']}/cancel", headers=kepala_admin, json={"reason": "tidak jadi dibeli"})
    assert r.status_code == 200, r.text
    assert await _tercatat(db, od) == [60, 0] and (await _barang(klien, kepala_admin, od))["sisa_beli"] == 40
    assert (await db.special_orders.find_one({"id": od["id"]}))["pricing"]["cost_price"] == 36000


async def test_pr_manual_satuan_lain_dicatat_dalam_satuan_pesanan(klien, kepala_admin, db, d):  # noqa: F811
    od, _v, pr = await _pr_manual(klien, kepala_admin, db, d, qty=91.44, unit="meter")
    po = await _beli(klien, kepala_admin, d, pr)
    assert await _tercatat(db, od) == [pytest.approx(100, abs=0.01)]
    assert (await _barang(klien, kepala_admin, od))["status"] == "realized"
    assert (await ubah_jumlah_po(klien, kepala_admin, po, 45.72)).status_code == 200
    n = await _barang(klien, kepala_admin, od)
    assert (n["status"], n["sisa_beli"]) == ("partial", pytest.approx(50, abs=0.01))


async def test_po_batal_lalu_dimenangkan_lewat_penawaran(klien, kepala_admin, db, d):  # noqa: F811
    """PR manual: PO batal → jumlahnya nol di pesanan; PO dari pemenang penawaran tertaut dengan jumlah dan alasannya."""
    from services import rfq_service
    od, v, pr = await _pr_manual(klien, kepala_admin, db, d)
    po = await _beli(klien, kepala_admin, d, pr)
    r = await klien.post(f"/api/purchase-orders/{po['id']}/cancel", headers=kepala_admin, json={"reason": "tidak jadi dibeli"})
    assert r.status_code == 200, r.text
    assert await _tercatat(db, od) == [0]
    rfq = await rfq_terbuka(db, d, await baca_pr(db, pr), pemasok=[d["sup2"]])
    await rfq_service.award_rfq(rfq, "full", d["sup2"], [], {"name": "Uji", "id": "user_admin_01", "role": "admin", "email": "uji"})
    baru, = await po_hidup(db, v)
    assert (baru["special_order_id"], baru["special_order_item_key"], await _tercatat(db, od)) == (od["id"], od["items"][0]["id"], [0, 100])
    n = await _barang(klien, kepala_admin, od)
    assert [x["number"] for x in n["active_docs"]] == [baru["po_number"]] and n["status"] == "realized"
    assert any(rfq["rfq_number"] in w and "bukan pemenang" in w for w in n["warnings"])


async def test_barang_yang_ditunggu_langsung_terikat_ke_po(klien, kepala_admin, db, d):  # noqa: F811
    """Titipan G5-C: PO yang lahir sesudah pesanan penjualannya disimpan tidak lagi tertulis "perkiraan"."""
    od, v, pr = await _pr_manual(klien, kepala_admin, db, d)
    so = uid("so")
    await db.sales_orders.insert_one({"id": so, "number": so, "entity_id": KSC, "status": "waiting_stock", "has_backorder": True,
                                      "items": [{"product_id": v, "quantity": 100, "unit": "yard", "special_order_price": True}],
                                      "backorders": [{"id": uid("bo"), "product_id": v, "backorder_qty": 100.0, "status": "waiting"}],
                                      "created_at": "2026-12-01T00:00:00+00:00"})
    await db.special_orders.update_one({"id": od["id"]}, {"$set": {"linked_sales_order_id": so}})

    async def terikat():
        b = (await db.sales_orders.find_one({"id": so}))["backorders"][0]
        return [(k["doc_id"], k["qty"]) for k in b.get("kedatangan") or []]
    po = await _beli(klien, kepala_admin, d, pr)
    assert await terikat() == [(po["id"], 100)]
    assert (await ubah_jumlah_po(klien, kepala_admin, po, 60)).status_code == 200
    assert await terikat() == [(po["id"], 60)]


async def test_tahap_kirim_selesai_saat_pesanan_dikirim(db, d):  # noqa: F811
    """Dulu tahap Kirim menunggu "Selesai" (pelanggan menerima), jadi pesanan yang sudah dikirim terbaca terlambat."""
    from services import special_order_perkiraan as svc
    w = await _pemasok(db, d)
    od = await pesanan(db, d, w, status="shipped", extra={
        "expected_delivery": "2026-01-05", "status_history": [{"status": "ready", "timestamp": "2026-01-02T03:00:00+00:00"},
                                                              {"status": "shipped", "timestamp": "2026-01-04T03:00:00+00:00"}]})
    j = await svc.hitung(od)
    kirim = j["barang"][0]["tahap"][-1]
    assert (kirim["tahap"], kirim["keadaan"], kirim["perkiraan"], j["terlambat"]) == ("kirim", "selesai", "2026-01-04", False)
    await db.special_orders.update_one({"id": od["id"]}, {"$set": {"perkiraan": {"tanggal": "2026-01-03", "mundur": {"dari": "2026-01-02", "ke": "2026-01-03"}}}})
    ringkas = await svc.segarkan(od["id"])   # dikirim lewat dari perkiraan: bukan "mundur" lagi, sales tidak dikabari
    assert (ringkas["mundur"], ringkas["terlambat"], await db.notifications.count_documents({"ref": {"$regex": od["id"]}})) == ({}, False, 0)
    belum = await svc.hitung({**od, "status": "ready", "status_history": od["status_history"][:1]})
    assert belum["barang"][0]["tahap"][-1]["keadaan"] == "berjalan" and belum["terlambat"]
