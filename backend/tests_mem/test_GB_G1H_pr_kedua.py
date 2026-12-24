"""G1-H (tinjauan 4) — satu barang pesanan khusus, beberapa PR.

Dulu PR kedua untuk SKU yang sama dilewati diam-diam: pesanan 100 yard dibeli 200 atau 300 yard tanpa peringatan dan panelnya
tetap "Terealisasi, sisa 0". Membeli lebih tetap boleh, tetapi beralasan. PR manual yang memuat barang lain juga dulu ikut
batal atau ikut disetujui seluruhnya ketika hanya barang pesanannya yang diputus."""
import asyncio

import pytest

from pembantu_g1h import KSC, tanpa_rujukan_roll
from pembantu_g6a import baca_pr, po_hidup, ubah_jumlah_po
from pembantu_rqc import larik_bertapis
from test_GB_G1H_ganti_ke_beli import _buat_pr, _dua, _jadi_po, _od, _panel, d  # noqa: F401
from test_GB_G1H_jalur_biaya import _jalur, _pemasok
from test_GB_G1H_satu_jumlah import _barang, _beli, _pr_manual, _tercatat

pytestmark = pytest.mark.anyio
ALASAN = "stok cadangan pameran"
HIDUP = {"$nin": ["cancelled", "rejected"]}


@pytest.fixture(autouse=True)
def _tiruan(monkeypatch):
    tanpa_rujukan_roll(monkeypatch)
    with larik_bertapis():
        yield


async def _pr(klien, h, d, *baris, **isi):
    return await klien.post("/api/purchase-requisitions", headers=h, json={
        "entity_id": KSC, "source": "manual", "warehouse_id": d["wh"], "reason": "tambah", "route_reason": "beli jadi", "submit_now": True,
        "items": [{"product_id": v, "quantity": q, "unit": "yard", "est_price": 40000, "fulfillment_mode": "purchase"} for v, q in baris], **isi})


async def _status(db, pr_id, status):
    await db.purchase_requisitions.update_one({"id": pr_id}, {"$set": {"status": status}})


async def _tombol(klien, h, od, d, key="", **isi):
    return await klien.post(f"/api/special-orders/{od['id']}/fulfillment/{key or od['items'][0]['id']}/realize", headers=h,
                            json={"warehouse_id": d["wh"], **isi})


async def _pesanan(klien, h, db, d):
    """Pesanan 100 yard yang dimenangkan pemasok, harganya terkunci, belum ada PR."""
    od, v, pr = await _pr_manual(klien, h, db, d)
    await db.purchase_requisitions.delete_one({"id": pr})
    await db.special_orders.update_one({"id": od["id"]}, {"$unset": {"fulfillment": "", "linked_pr_id": "", "linked_pr_number": ""}})
    return od, v


async def _pr_lama(db, d, v, jumlah=100.0):
    """PR yang lahir sebelum aturan ini: tidak diperiksa dan tidak beralasan."""
    from schemas import PurchaseRequisitionCreate, PurchaseRequisitionItem
    from services import purchase_requisition_service as svc
    pr = await svc.create_requisition(PurchaseRequisitionCreate(
        items=[PurchaseRequisitionItem(product_id=v, description="Kain", quantity=jumlah, unit="yard", est_price=40000)],
        warehouse_id=d["wh"], entity_id=KSC, reason="lama", route_reason="beli jadi", source="manual"), created_by="Uji")
    await _status(db, pr["id"], "approved")
    return pr["id"]


# ═══ Beli berlebih ═══════════════════════════════════════════════════════════════════════════════════════════════════
async def test_pr_kedua_diperingatkan_dan_terhitung(klien, kepala_admin, db, d):  # noqa: F811
    od, v = await _pesanan(klien, kepala_admin, db, d)
    assert (await _buat_pr(klien, kepala_admin, od)).status_code == 200
    assert (await _tombol(klien, kepala_admin, od, d)).status_code == 200
    n = await _barang(klien, kepala_admin, od)
    assert (n["status"], n["sisa_beli"], n["lebih"]) == ("realized", 0, 0)
    r = await _pr(klien, kepala_admin, d, (v, 100))
    assert r.status_code == 409 and r.json()["detail"]["code"] == "LEBIH_KEBUTUHAN", r.text
    pesan = r.json()["detail"]["message"]
    assert od["number"] in pesan and "lebih 100 yard" in pesan and "alasan" in pesan
    assert await db.purchase_requisitions.count_documents({"items.product_id": v}) == 1
    assert (await _pr(klien, kepala_admin, d, (v, 100), over_reason="ok")).status_code == 409   # alasannya terlalu pendek
    r = await _pr(klien, kepala_admin, d, (v, 100), over_reason=ALASAN)
    assert r.status_code == 200, r.text
    n = await _barang(klien, kepala_admin, od)
    assert (n["lebih"], n["sisa_beli"], [(p["number"], p["terbuka"]) for p in n["prs"]][-1]) == (100, 0, (r.json()["number"], 100))
    ingat, = [w for w in n["warnings"] if "lebih 100 yard" in w]
    assert ALASAN in ingat
    assert any(r.json()["number"] in (h.get("note") or "") and ALASAN in h["note"] for h in (await _od(db, od))["status_history"])
    await _status(db, r.json()["id"], "approved")
    await _beli(klien, kepala_admin, d, r.json()["id"])   # alasannya sudah ditulis di PR: tidak ditanya dua kali
    n = await _barang(klien, kepala_admin, od)
    assert (await _tercatat(db, od), n["status"], n["lebih"]) == ([100, 100], "realized", 100)
    assert any("lebih 100 yard" in w and ALASAN in w for w in n["warnings"])


async def test_pr_manual_dan_buat_pr_bersamaan(klien, kepala_admin, db, d):  # noqa: F811
    for _ in range(3):
        od, v = await _pesanan(klien, kepala_admin, db, d)
        r = await asyncio.gather(_pr(klien, kepala_admin, d, (v, 100)), _buat_pr(klien, kepala_admin, od), _pr(klien, kepala_admin, d, (v, 100)))
        assert sorted(x.status_code == 200 for x in r) == [False, False, True], [x.text for x in r]
        assert await db.purchase_requisitions.count_documents({"items.product_id": v, "status": HIDUP}) == 1
        assert "fulfillment_locks" not in (await _od(db, od)) or not (await _od(db, od))["fulfillment_locks"]
        n = await _barang(klien, kepala_admin, od)
        assert (n["lebih"], len(n["prs"])) == (0, 1)


async def test_yang_sudah_diminta_ikut_dihitung(klien, kepala_admin, db, d):  # noqa: F811
    """PO dikurangi menjadi 60: sisanya masih diminta PR pertama, jadi PR baru 40 tetap berlebih."""
    od, v = await _pesanan(klien, kepala_admin, db, d)
    await _buat_pr(klien, kepala_admin, od)
    await _tombol(klien, kepala_admin, od, d)
    po, = await po_hidup(db, v)
    assert (await ubah_jumlah_po(klien, kepala_admin, po, 60)).status_code == 200
    r = await _pr(klien, kepala_admin, d, (v, 40))
    assert r.status_code == 409 and "lebih 40 yard" in r.json()["detail"]["message"], r.text
    n = await _barang(klien, kepala_admin, od)
    assert (n["sisa_beli"], n["prs"][0]["terbuka"], n["lebih"], n["can_create_pr"]) == (40, 40, 0, False)


async def test_pr_manual_sebagian_sisanya_bisa_diminta_dan_dibeli(klien, kepala_admin, db, d):  # noqa: F811
    """PR manual 60 dari 100 yard. Dulu "Buat PR" menolak dan "Beli sisa" gagal karena PR-nya sudah habis."""
    for lewat_pr in (True, False):
        od, v = await _pesanan(klien, kepala_admin, db, d)
        r = await _pr(klien, kepala_admin, d, (v, 60))
        assert r.status_code == 200, r.text
        n = await _barang(klien, kepala_admin, od)
        assert (n["can_create_pr"], n["prs"][0]["terbuka"]) == (True, 60)
        if lewat_pr:
            r = await _buat_pr(klien, kepala_admin, od)
            assert r.status_code == 200 and r.json()["pr"]["items"][0]["quantity"] == 40, r.text
            assert (await _buat_pr(klien, kepala_admin, od)).status_code == 400
        for _ in range(2):
            r = await _tombol(klien, kepala_admin, od, d)
            assert r.status_code == 200, r.text
        assert sorted(p["items"][0]["quantity"] for p in await po_hidup(db, v)) == [40, 60]
        n = await _barang(klien, kepala_admin, od)
        assert (n["status"], n["sisa_beli"], n["lebih"], len(n["prs"])) == ("realized", 0, 0, 2)


async def test_pr_lama_tanpa_alasan_ditahan_saat_menjadi_po(klien, kepala_admin, db, d):  # noqa: F811
    od, v = await _pesanan(klien, kepala_admin, db, d)
    a, b = await _pr_lama(db, d, v), await _pr_lama(db, d, v)
    n = await _barang(klien, kepala_admin, od)
    assert n["lebih"] == 100 and any("lebih 100 yard" in w for w in n["warnings"])   # terlihat sebelum dibeli
    r = await asyncio.gather(*(_jadi_po(klien, kepala_admin, d, x) for x in (a, b)))   # ditekan bersamaan
    assert sorted(x.status_code for x in r) == [200, 409], [x.text for x in r]
    sisa = b if r[0].status_code == 200 else a
    r = await _jadi_po(klien, kepala_admin, d, sisa)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "LEBIH_KEBUTUHAN", r.text
    assert len(await po_hidup(db, v)) == 1
    r = await _jadi_po(klien, kepala_admin, d, sisa, over_reason=ALASAN)
    assert r.status_code == 200 and any(ALASAN in w for w in r.json()["warnings"]), r.text
    assert (await _barang(klien, kepala_admin, od))["lebih"] == 100


async def test_dua_pr_digabung_satu_po(klien, kepala_admin, db, d):  # noqa: F811
    """PR 60 + PR 40 menjadi satu PO: di pesanannya tercatat 100, bukan jumlah PR pertama saja."""
    from services import special_order_beli as beli
    od, v = await _pesanan(klien, kepala_admin, db, d)
    ids = [(await _pr(klien, kepala_admin, d, (v, q))).json()["id"] for q in (60, 40)]
    for x in ids:
        await _status(db, x, "approved")
    r = await klien.post("/api/purchase-requisitions/realize-many", headers=kepala_admin, json={
        "pr_refs": [{"pr_id": x} for x in ids], "supplier_id": d["sup"], "supplier_reason": "pemenang sample"})
    assert r.status_code == 200, r.text
    assert await _tercatat(db, od) == [100]
    n = await _barang(klien, kepala_admin, od)
    assert (n["status"], n["sisa_beli"], n["belum_diminta"], n["lebih"], n["can_create_pr"]) == ("realized", 0, 0, 0, False)
    kunci = od["items"][0]["id"]
    await db.special_orders.update_one({"id": od["id"]}, {"$set": {f"fulfillment.{kunci}.docs.0.quantity": 60}})   # catatan lama
    n = await _barang(klien, kepala_admin, od)
    assert (n["status"], n["sisa_beli"], n["belum_diminta"]) == ("realized", 0, 0)
    po = await db.purchase_orders.find_one({"id": r.json()["po"]["id"]}, {"_id": 0})   # server mati: tiap PR diteruskan sendiri
    for x in ids:
        await beli.tautkan_po(po, "", {"name": "Uji", "email": ""}, prs=[await db.purchase_requisitions.find_one({"id": x}, {"_id": 0})])
    assert await _tercatat(db, od) == [100]
    assert (await ubah_jumlah_po(klien, kepala_admin, po, 70)).status_code == 200
    n = await _barang(klien, kepala_admin, od)
    assert (await _tercatat(db, od), n["sisa_beli"], n["diminta"], n["belum_diminta"]) == ([70], 30, 30, 0)
    r = await klien.post(f"/api/special-orders/{od['id']}/fulfillment/{kunci}/cancel", headers=kepala_admin, json={"reason": "tidak jadi dibeli"})
    assert r.status_code == 200, r.text
    assert await db.purchase_requisitions.count_documents({"items.product_id": v, "status": HIDUP}) == 0   # kedua PR-nya
    n = await _barang(klien, kepala_admin, od)
    assert (n["prs"], n["belum_diminta"]) == ([], 100)


async def test_pr_pesanan_lain_ber_sku_sama_tidak_dihitung(klien, kepala_admin, db, d):  # noqa: F811
    """Pesanan ulang memakai SKU khusus yang sama: PR pesanan pertama bukan milik pesanan kedua."""
    od, v = await _pesanan(klien, kepala_admin, db, d)
    await db.purchase_requisitions.insert_one({"id": f"pr_{v}", "number": "PR-LAIN", "status": "approved", "source": "special_order", "entity_id": KSC,
                                               "source_ref_id": "sord_lain", "source_item_key": "soi_lain", "created_at": "2026-11-01T00:00:00+00:00",
                                               "items": [{"line_no": 1, "product_id": v, "quantity": 60, "unit": "yard", "fulfillment_mode": "purchase"}]})
    n = await _barang(klien, kepala_admin, od)
    assert (n["prs"], n["belum_diminta"], n["lebih"]) == ([], 100, 0)


async def test_alasan_satu_pr_tidak_dipakai_pr_lain(klien, kepala_admin, db, d):  # noqa: F811
    """Yang beralasan hanya PR 25 yard; PR lama 100 yard tetap ditanya seluruhnya, dan PR 25 yard tidak ditanya dua kali."""
    od, v = await _pesanan(klien, kepala_admin, db, d)
    await _buat_pr(klien, kepala_admin, od)
    assert (await _tombol(klien, kepala_admin, od, d)).status_code == 200
    r = await _pr(klien, kepala_admin, d, (v, 25), over_reason=ALASAN)
    assert r.status_code == 200, r.text
    kecil, lama = r.json()["id"], await _pr_lama(db, d, v)
    await _status(db, kecil, "approved")
    ingat, = [w for w in (await _barang(klien, kepala_admin, od))["warnings"] if "lebih 125 yard" in w]
    assert ALASAN in ingat and "100 yard di antaranya belum ada alasannya" in ingat
    r = await _jadi_po(klien, kepala_admin, d, lama)
    assert r.status_code == 409 and "lebih 100 yard" in r.json()["detail"]["message"], r.text
    assert (await _jadi_po(klien, kepala_admin, d, lama, over_reason="titipan pameran")).status_code == 200
    r = await _jadi_po(klien, kepala_admin, d, kecil)
    assert r.status_code == 200, r.text
    assert not [w for w in (await _barang(klien, kepala_admin, od))["warnings"] if "belum ada alasan" in w]


async def test_jumlah_baris_dinaikkan_dengan_alasan_tidak_ditanya_lagi(klien, kepala_admin, db, d):  # noqa: F811
    od, v = await _pesanan(klien, kepala_admin, db, d)
    pr = (await _buat_pr(klien, kepala_admin, od)).json()["pr"]
    r = await klien.patch(f"/api/purchase-requisitions/{pr['id']}/lines/1", headers=kepala_admin, json={"quantity": 110, "reason": "bulatkan roll"})
    assert r.status_code == 200, r.text
    n = await _barang(klien, kepala_admin, od)
    assert n["lebih"] == 10 and any("bulatkan roll" in w for w in n["warnings"])
    await _status(db, pr["id"], "approved")
    assert (await _tombol(klien, kepala_admin, od, d)).status_code == 200
    assert [p["items"][0]["quantity"] for p in await po_hidup(db, v)] == [110]


# ═══ Barang lain di PR yang sama ═════════════════════════════════════════════════════════════════════════════════════
async def _campur(klien, h, db, d, status="approved"):
    lain = (await _pemasok(db, d))["v"]
    od, v, pr = await _pr_manual(klien, h, db, d, tambahan=((lain, 30.0, "yard"),))
    await _status(db, pr, status)
    return od, v, lain, pr


def _isi(pr):
    return [(i["product_id"], i["quantity"], i["realized_qty"]) for i in pr["items"]]


async def _batal(db, v):
    return await db.purchase_requisitions.find({"items.product_id": v, "status": "cancelled"}, {"_id": 0}).to_list(5)


async def test_ganti_jalur_hanya_melepas_barangnya(klien, kepala_admin, db, d):  # noqa: F811
    od, v, lain, pr = await _campur(klien, kepala_admin, db, d)
    await _jalur(klien, kepala_admin, od, "makloon")
    kini = await baca_pr(db, pr)
    assert (kini["status"], _isi(kini), kini["total_est_amount"]) == ("approved", [(lain, 30, 0)], 30 * 40000)
    lepas, = await _batal(db, v)
    assert _isi(lepas) == [(v, 100, 0)] and lepas["split_from"]["number"] == kini["number"]
    assert kini.get("special_order_ids") == [] and any(lepas["number"] in t["label"] for t in kini["timeline"])
    assert (await _barang(klien, kepala_admin, od))["prs"] == []
    r = await _jadi_po(klien, kepala_admin, d, pr)   # barang lainnya tetap bisa dibeli
    assert r.status_code == 200 and [i["product_id"] for i in r.json()["po"]["items"]] == [lain], r.text


async def test_batalkan_dokumen_hanya_mengeluarkan_barangnya(klien, kepala_admin, db, d):  # noqa: F811
    od, v, lain, pr = await _campur(klien, kepala_admin, db, d)
    po = await _beli(klien, kepala_admin, d, pr)
    assert sorted(i["product_id"] for i in po["items"]) == sorted([v, lain])
    r = await klien.post(f"/api/special-orders/{od['id']}/fulfillment/{od['items'][0]['id']}/cancel", headers=kepala_admin, json={"reason": "tidak jadi dibeli"})
    assert r.status_code == 200, r.text
    po = await db.purchase_orders.find_one({"id": po["id"]}, {"_id": 0})
    assert po["status"] != "cancelled" and [(i["product_id"], i["quantity"]) for i in po["items"]] == [(lain, 30)]
    kini = await baca_pr(db, pr)
    assert (kini["status"], _isi(kini)) == ("converted", [(lain, 30, 30)])
    assert len(await _batal(db, v)) == 1
    n = await _barang(klien, kepala_admin, od)
    assert (n["status"], n["active_docs"], n["prs"], n["can_create_pr"]) == ("ready", [], [], True)
    assert od["id"] not in (po.get("special_order_ids") or []) and po.get("special_order_id") != od["id"]
    assert (await _tombol(klien, kepala_admin, od, d)).status_code == 200   # dibeli ulang lewat PR baru
    assert (await _barang(klien, kepala_admin, od))["status"] == "realized"


async def test_realisasi_hanya_menyetujui_barangnya(klien, kepala_admin, db, d):  # noqa: F811
    for status in ("draft", "pending_approval"):
        od, v, lain, pr = await _campur(klien, kepala_admin, db, d, status)
        r = await _tombol(klien, kepala_admin, od, d)
        assert r.status_code == 200, r.text
        kini = await baca_pr(db, pr)
        assert (kini["status"], _isi(kini)) == (status, [(lain, 30, 0)])
        po, = await po_hidup(db, v)
        assert [i["product_id"] for i in po["items"]] == [v]
        n = await _barang(klien, kepala_admin, od)
        assert (n["status"], [p["status"] for p in n["prs"]]) == ("realized", ["converted"])
        assert await po_hidup(db, lain) == []


async def test_dua_barang_satu_pesanan_di_satu_pr(klien, kepala_admin, db, d):  # noqa: F811
    """Mengganti jalur barang pertama tidak menyentuh PR barang kedua."""
    od = await _dua(klien, kepala_admin, db, d, ("supplier", "supplier"))
    (a, b), (va, vb) = od["i"], [w["v"] for w in od["w"]]
    r = await _pr(klien, kepala_admin, d, (va, 100), (vb, 100))
    assert r.status_code == 200, r.text
    await _jalur(klien, kepala_admin, {**od, "items": [{"id": a}]}, "makloon")
    kini = await baca_pr(db, r.json()["id"])
    assert (kini["status"] != "cancelled", _isi(kini), kini["special_order_ids"]) == (True, [(vb, 100, 0)], [od["id"]])
    satu, dua = (await _panel(klien, kepala_admin, od))["items"]
    assert (satu["prs"], [p["id"] for p in dua["prs"]], dua["pr"]["id"]) == ([], [kini["id"]], kini["id"])
    await db.products.update_one({"id": vb}, {"$set": {"lifecycle": "produksi"}})
    await _status(db, kini["id"], "approved")
    assert (await _tombol(klien, kepala_admin, od, d, b)).status_code == 200
    assert [p["items"][0]["product_id"] for p in await po_hidup(db, vb)] == [vb]


async def test_ganti_jalur_membatalkan_semua_pr_barangnya(klien, kepala_admin, db, d):  # noqa: F811
    od, v = await _pesanan(klien, kepala_admin, db, d)
    await _buat_pr(klien, kepala_admin, od)
    assert (await _pr(klien, kepala_admin, d, (v, 50), over_reason=ALASAN)).status_code == 200
    await _jalur(klien, kepala_admin, od, "makloon")
    assert await db.purchase_requisitions.count_documents({"items.product_id": v, "status": HIDUP}) == 0
    assert len((await _barang(klien, kepala_admin, od))["history_docs"]) == 2
