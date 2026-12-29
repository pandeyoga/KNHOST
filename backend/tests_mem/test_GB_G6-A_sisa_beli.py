"""G6-A putaran 2 — jumlah yang sudah dibeli selalu sama dengan PO yang masih berlaku, dari pintu mana pun PO-nya lahir.

Dulu catatan realisasi PR ditulis sekali saat PO lahir: PO yang dikurangi atau ditutup kurang tetap terbaca "terbeli penuh"
sehingga sisanya tidak bisa dibeli, sedangkan PO hasil RFQ tidak tercatat sama sekali sehingga PO kedua bisa dibuat."""
import asyncio

import pytest

from pembantu_g1h import tanpa_rujukan_roll, uid
from pembantu_g6a import (baca_pr, beli_dari_pr, dunia_beli, pesanan_beli, po_hidup, pr_siap, rfq_terbuka, segar,
                          ubah_jumlah_po, warna_beli)
from pembantu_rqc import larik_bertapis

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module")
async def d(db):
    return await dunia_beli(db)


@pytest.fixture(autouse=True)
def _tiruan(monkeypatch):
    tanpa_rujukan_roll(monkeypatch)
    with larik_bertapis():
        yield


async def _pr_biasa(db, d, *jumlah: float, mode: str = "purchase"):
    """PR stok yang sudah disetujui, satu barang per jumlah."""
    from pembantu_g1h import KSC
    from schemas import PurchaseRequisitionCreate, PurchaseRequisitionItem
    from services import purchase_requisition_service as prsvc
    pr = await prsvc.create_requisition(PurchaseRequisitionCreate(
        items=[PurchaseRequisitionItem(product_id=await warna_beli(db), description="Kain", quantity=q, unit="yard",
                                       est_price=9000, fulfillment_mode=mode) for q in jumlah],
        warehouse_id=d["wh"], entity_id=KSC, reason="stok", source="manual"), created_by="Uji")
    await db.purchase_requisitions.update_one({"id": pr["id"]}, {"$set": {"status": "approved"}})
    return await baca_pr(db, pr["id"])


async def _keadaan(db, od, pr_id):
    """(jumlah terbeli di PR, status PR, jumlah tiap dokumen di pesanan khusus)."""
    pr = await baca_pr(db, pr_id)
    docs = (await segar(db, od))["fulfillment"][od["items"][0]["id"]]["docs"]
    return pr["items"][0]["realized_qty"], pr["status"], [x["quantity"] for x in docs]


async def _pesanan_dibeli(klien, h, db, d):
    od = await pesanan_beli(db, d)
    pr = await pr_siap(db, d, od)
    r = await beli_dari_pr(klien, h, d, pr["id"])
    assert r.status_code == 200, r.text
    return od, pr, r.json()["po"]


async def _tombol(klien, h, od, d):
    return await klien.post(f"/api/special-orders/{od['id']}/fulfillment/{od['items'][0]['id']}/realize", headers=h,
                            json={"warehouse_id": d["wh"]})


async def _panel(klien, h, od):
    r = await klien.get(f"/api/special-orders/{od['id']}/fulfillment", headers=h)
    assert r.status_code == 200, r.text
    return r.json()["items"][0]


# ═══ PO dikurangi / dinaikkan lagi ═══════════════════════════════════════════════════════════════════════════════════
async def test_po_dikurangi_sisanya_dibeli_lewat_tombol_pesanan(klien, kepala_admin, db, d):
    od, pr, po = await _pesanan_dibeli(klien, kepala_admin, db, d)
    assert await _keadaan(db, od, pr["id"]) == (100, "converted", [100])
    r = await ubah_jumlah_po(klien, kepala_admin, po, 60)
    assert r.status_code == 200, r.text
    assert await _keadaan(db, od, pr["id"]) == (60, "approved", [60])
    n = await _panel(klien, kepala_admin, od)
    assert (n["status"], n["sisa_beli"]) == ("partial", 40)
    r = await _tombol(klien, kepala_admin, od, d)
    assert r.status_code == 200, r.text
    pos = await po_hidup(db, po["items"][0]["product_id"])
    assert [p["items"][0]["quantity"] for p in pos] == [60, 40]
    assert await _keadaan(db, od, pr["id"]) == (100, "converted", [60, 40])
    n = await _panel(klien, kepala_admin, od)
    assert (n["status"], n["sisa_beli"]) == ("realized", 0)
    # diulang: tidak ada yang tersisa, tidak ada PO ketiga
    r = await _tombol(klien, kepala_admin, od, d)
    assert r.status_code == 200 and r.json()["result"].get("skipped"), r.text
    assert len(await po_hidup(db, po["items"][0]["product_id"])) == 2


async def test_po_dikurangi_sisanya_dibeli_lewat_halaman_pr(klien, kepala_admin, db, d):
    od, pr, po = await _pesanan_dibeli(klien, kepala_admin, db, d)
    assert (await ubah_jumlah_po(klien, kepala_admin, po, 60)).status_code == 200
    r = await beli_dari_pr(klien, kepala_admin, d, pr["id"])
    assert r.status_code == 200, r.text
    assert r.json()["po"]["items"][0]["quantity"] == 40
    assert await _keadaan(db, od, pr["id"]) == (100, "converted", [60, 40])
    r = await beli_dari_pr(klien, kepala_admin, d, pr["id"])
    assert r.status_code == 400 and len(await po_hidup(db, po["items"][0]["product_id"])) == 2


async def test_po_dinaikkan_lagi_tidak_melebihi_kebutuhannya(klien, kepala_admin, db, d):
    od, pr, po = await _pesanan_dibeli(klien, kepala_admin, db, d)
    for jumlah, tercatat in ((60, 60), (80, 80), (130, 100), (60, 60)):
        assert (await ubah_jumlah_po(klien, kepala_admin, po, jumlah)).status_code == 200
        assert (await _keadaan(db, od, pr["id"]))[0] == tercatat, jumlah
    assert (await beli_dari_pr(klien, kepala_admin, d, pr["id"])).status_code == 200   # sisa 40 dibeli
    assert (await ubah_jumlah_po(klien, kepala_admin, po, 100)).status_code == 200     # PO pertama naik lagi: 40 kelebihan
    assert await _keadaan(db, od, pr["id"]) == (100, "converted", [60, 40])


async def test_ulangi_otomatis_tidak_membeli_sisa(klien, kepala_admin, db, d):
    """Pengulangan pengadaan otomatis hanya untuk barang yang belum punya dokumen; sisa dibeli atas keputusan orang."""
    from services import special_order_fulfillment as ful
    od, _pr, po = await _pesanan_dibeli(klien, kepala_admin, db, d)
    assert (await ubah_jumlah_po(klien, kepala_admin, po, 60)).status_code == 200
    await ful.realize_all(await segar(db, od), {"name": "Uji", "id": "user_admin_01", "role": "admin"}, d["wh"])
    assert [p["items"][0]["quantity"] for p in await po_hidup(db, po["items"][0]["product_id"])] == [60]


async def test_po_dikurangi_sebelum_aturan_ini_tetap_bisa_dibeli_sisanya(klien, kepala_admin, db, d):
    """Data lama: PO sudah 60 tetapi PR dan pesanannya masih mencatat 100."""
    od, pr, po = await _pesanan_dibeli(klien, kepala_admin, db, d)
    await db.purchase_orders.update_one({"id": po["id"]}, {"$set": {"items": [{**po["items"][0], "quantity": 60}]}})
    n = await _panel(klien, kepala_admin, od)
    assert (n["status"], n["sisa_beli"]) == ("partial", 40)
    r = await _tombol(klien, kepala_admin, od, d)
    assert r.status_code == 200, r.text
    assert await _keadaan(db, od, pr["id"]) == (100, "converted", [60, 40])


async def test_po_gabungan_dikurangi_membuka_permintaan_terakhir(klien, kepala_admin, db, d):
    """Satu PO untuk dua PR barang yang sama: jumlah yang tersisa dilayani berurutan."""
    from pembantu_g1h import KSC
    a = await _pr_biasa(db, d, 50)
    b = {**a, "id": uid("pr"), "number": f"KSC/PR-{uid('n')[-8:]}"}
    await db.purchase_requisitions.insert_one(dict(b))
    assert b["entity_id"] == KSC
    r = await klien.post("/api/purchase-requisitions/realize-many", headers=kepala_admin,
                         json={"pr_refs": [{"pr_id": a["id"]}, {"pr_id": b["id"]}], "supplier_id": d["sup"]})
    assert r.status_code == 200, r.text
    po = r.json()["po"]
    assert po["items"][0]["quantity"] == 100
    r = await ubah_jumlah_po(klien, kepala_admin, po, 60)
    assert r.status_code == 200, r.text
    keadaan = [((p := await baca_pr(db, x))["items"][0]["realized_qty"], p["status"]) for x in (a["id"], b["id"])]
    assert keadaan == [(50, "converted"), (10, "approved")]


# ═══ PO ditutup kurang, dibatalkan, ditolak ══════════════════════════════════════════════════════════════════════════
async def test_po_ditutup_kurang_membuka_sisanya(klien, kepala_admin, db, d):
    od, pr, po = await _pesanan_dibeli(klien, kepala_admin, db, d)
    await db.purchase_orders.update_one({"id": po["id"]}, {"$set": {
        "status": "partial", "items": [{**po["items"][0], "received_qty": 60}]}})
    r = await klien.post(f"/api/purchase-orders/{po['id']}/close", headers=kepala_admin, json={"reason": "pemasok kehabisan"})
    assert r.status_code == 200, r.text
    assert await _keadaan(db, od, pr["id"]) == (60, "approved", [60])
    r = await _tombol(klien, kepala_admin, od, d)
    assert r.status_code == 200, r.text
    baru = (await po_hidup(db, po["items"][0]["product_id"]))[-1]
    assert baru["id"] != po["id"] and baru["items"][0]["quantity"] == 40


async def test_po_ditutup_kurang_tanpa_penerimaan_membuka_semuanya(klien, kepala_admin, db, d):
    od, pr, po = await _pesanan_dibeli(klien, kepala_admin, db, d)
    r = await klien.post(f"/api/purchase-orders/{po['id']}/close", headers=kepala_admin, json={"reason": "tidak jadi dikirim"})
    assert r.status_code == 200, r.text
    assert await _keadaan(db, od, pr["id"]) == (0, "approved", [0])
    assert (await _panel(klien, kepala_admin, od))["sisa_beli"] == 100


async def test_po_batal_membuka_permintaan_dan_dibeli_ulang(klien, kepala_admin, db, d):
    od, pr, po = await _pesanan_dibeli(klien, kepala_admin, db, d)
    r = await klien.post(f"/api/purchase-orders/{po['id']}/cancel", headers=kepala_admin)
    assert r.status_code == 200, r.text
    kini = await baca_pr(db, pr["id"])
    assert (kini["items"][0]["realized_qty"], kini["status"], kini["po_ids"]) == (0, "approved", [])
    assert (await _panel(klien, kepala_admin, od))["status"] == "ready"
    r = await _tombol(klien, kepala_admin, od, d)
    assert r.status_code == 200, r.text
    assert [p["items"][0]["quantity"] for p in await po_hidup(db, po["items"][0]["product_id"])] == [100]


# ═══ PO dari RFQ ═════════════════════════════════════════════════════════════════════════════════════════════════════
async def _menangkan(klien, h, rfq, d, mode="full", awards=()):
    return await klien.post(f"/api/rfqs/{rfq['id']}/award", headers=h, json={
        "mode": mode, "full_supplier_id": d["sup"] if mode == "full" else "", "line_awards": list(awards)})


async def test_po_dari_rfq_tercatat_sebagai_realisasi(klien, kepala_admin, db, d):
    od = await pesanan_beli(db, d)
    pr = await pr_siap(db, d, od)
    r = await _menangkan(klien, kepala_admin, await rfq_terbuka(db, d, pr), d)
    assert r.status_code == 200, r.text
    po = r.json()["pos"][0]
    kini = await baca_pr(db, pr["id"])
    assert (kini["items"][0]["realized_qty"], kini["status"], kini["po_ids"]) == (100, "converted", [po["id"]])
    assert kini["po_number"] == po["po_number"] and "saga_lock" not in kini
    assert await _keadaan(db, od, pr["id"]) == (100, "converted", [100])
    # PO kedua: lewat halaman PR, tombol pesanan, maupun RFQ lain
    assert (await beli_dari_pr(klien, kepala_admin, d, pr["id"])).status_code == 400
    assert (await _tombol(klien, kepala_admin, od, d)).json()["result"].get("skipped")
    r = await _menangkan(klien, kepala_admin, await rfq_terbuka(db, d, pr), d)
    assert r.status_code == 409 and po["po_number"] in str(r.json()["detail"]), r.text
    assert len(await po_hidup(db, po["items"][0]["product_id"])) == 1
    # PO-nya dikurangi: sisanya terbuka seperti PO biasa
    assert (await ubah_jumlah_po(klien, kepala_admin, po, 60)).status_code == 200
    assert await _keadaan(db, od, pr["id"]) == (60, "approved", [60])
    assert (await klien.post(f"/api/purchase-orders/{po['id']}/cancel", headers=kepala_admin)).status_code == 200
    kini = await baca_pr(db, pr["id"])
    assert (kini["items"][0]["realized_qty"], kini["status"], kini["po_ids"], kini["po_id"]) == (0, "approved", [], "")


async def test_rfq_per_baris_dua_pemasok_dua_po_tercatat(klien, kepala_admin, db, d):
    sup2 = uid("sup")
    await db.suppliers.insert_one({**(await db.suppliers.find_one({"id": d["sup"]}, {"_id": 0})), "id": sup2,
                                   "code": sup2[-6:], "name": "Pemasok Dua G6-A"})
    pr = await _pr_biasa(db, d, 100, 40)
    baris = [{"line_id": f"L{i}", "product_id": it["product_id"], "sku": it["sku"], "product_name": "Kain",
              "quantity": it["quantity"], "unit": "yard"} for i, it in enumerate(pr["items"], 1)]
    rfq = await rfq_terbuka(db, d, pr, pemasok=[d["sup"], sup2], baris=baris)
    r = await _menangkan(klien, kepala_admin, rfq, d, "line", [
        {"line_id": "L1", "supplier_id": d["sup"], "price": 9100}, {"line_id": "L2", "supplier_id": sup2, "price": 9100}])
    assert r.status_code == 200, r.text
    kini = await baca_pr(db, pr["id"])
    assert [it["realized_qty"] for it in kini["items"]] == [100, 40] and kini["status"] == "converted"
    assert sorted(kini["po_ids"]) == sorted(p["id"] for p in r.json()["pos"])


async def test_rfq_gagal_di_tengah_po_yang_sudah_lahir_tetap_tercatat(klien, kepala_admin, db, d, monkeypatch):
    """PO pemasok pertama lahir, PO kedua gagal: yang pertama tercatat, permintaannya tidak tersandera, sisanya bisa dibeli."""
    from services import rfq_service as rfqs
    sup2 = uid("sup")
    await db.suppliers.insert_one({**(await db.suppliers.find_one({"id": d["sup"]}, {"_id": 0})), "id": sup2,
                                   "code": sup2[-6:], "name": "Pemasok Dua G6-A"})
    pr = await _pr_biasa(db, d, 100, 40)
    baris = [{"line_id": f"L{i}", "product_id": it["product_id"], "sku": it["sku"], "product_name": "Kain",
              "quantity": it["quantity"], "unit": "yard"} for i, it in enumerate(pr["items"], 1)]
    rfq = await rfq_terbuka(db, d, pr, pemasok=[d["sup"], sup2], baris=baris)
    asli = rfqs._create_po_from_lines

    async def macet(sid, *a, **k):
        if sid == sup2:
            raise RuntimeError("putus")
        return await asli(sid, *a, **k)
    monkeypatch.setattr(rfqs, "_create_po_from_lines", macet)
    r = await _menangkan(klien, kepala_admin, rfq, d, "line", [
        {"line_id": "L1", "supplier_id": d["sup"], "price": 9100}, {"line_id": "L2", "supplier_id": sup2, "price": 9100}])
    assert r.status_code == 500
    kini = await baca_pr(db, pr["id"])
    assert [it["realized_qty"] for it in kini["items"]] == [100, 0] and kini["status"] == "approved" and "saga_lock" not in kini
    r = await beli_dari_pr(klien, kepala_admin, d, pr["id"])
    assert r.status_code == 200, r.text
    assert [it["realized_qty"] for it in (await baca_pr(db, pr["id"]))["items"]] == [100, 40]


async def test_rfq_dari_permintaan_memakai_sisanya(klien, kepala_admin, db, d):
    """PR yang sudah dibeli sebagian: RFQ menawarkan sisanya; baris jalur makloon tidak ikut ditenderkan."""
    pr = await _pr_biasa(db, d, 100, 30)
    await db.purchase_requisitions.update_one({"id": pr["id"]}, {"$set": {"items.1.fulfillment_mode": "makloon"}})
    r = await beli_dari_pr(klien, kepala_admin, d, pr["id"])
    assert r.status_code == 200, r.text
    r2 = await ubah_jumlah_po(klien, kepala_admin, r.json()["po"], 60)
    assert r2.status_code == 200, r2.text
    r = await klien.post("/api/rfqs", headers=kepala_admin, json={
        "source": "pr", "pr_id": pr["id"], "warehouse_id": d["wh"], "supplier_ids": [d["sup"]]})
    assert r.status_code == 200, r.text
    assert [(it["product_id"], it["quantity"], it["pr_line_no"]) for it in r.json()["items"]] == [
        (pr["items"][0]["product_id"], 40, 1)]


async def test_rfq_yang_jumlahnya_sudah_dibeli_ditolak_dan_bisa_dibatalkan(klien, kepala_admin, db, d):
    pr = await _pr_biasa(db, d, 100)
    rfq = await rfq_terbuka(db, d, pr)
    r = await beli_dari_pr(klien, kepala_admin, d, pr["id"])
    po = r.json()["po"]
    r = await _menangkan(klien, kepala_admin, rfq, d)
    assert r.status_code == 409 and po["po_number"] in str(r.json()["detail"]), r.text
    kini = await db.rfqs.find_one({"id": rfq["id"]}, {"_id": 0})
    assert kini["status"] == "open" and "saga_lock" not in kini
    assert "saga_lock" not in await baca_pr(db, pr["id"])
    assert len(await po_hidup(db, po["items"][0]["product_id"])) == 1


async def test_po_rfq_lama_tanpa_catatan_tidak_melahirkan_po_kedua(klien, kepala_admin, db, d):
    """Data lama: PR sudah "Jadi PO" dari RFQ, baris PR-nya masih tercatat 0."""
    pr = await _pr_biasa(db, d, 100)
    r = await _menangkan(klien, kepala_admin, await rfq_terbuka(db, d, pr), d)
    po = r.json()["pos"][0]
    await db.purchase_requisitions.update_one({"id": pr["id"]}, {"$set": {
        "status": "converted", "po_id": po["id"], "po_number": po["po_number"], "items": pr["items"]},
        "$unset": {"po_ids": "", "realization": "", "realization_status": ""}})
    r = await beli_dari_pr(klien, kepala_admin, d, pr["id"])
    assert r.status_code == 400, r.text
    assert (await baca_pr(db, pr["id"]))["items"][0]["realized_qty"] == 100
    assert len(await po_hidup(db, po["items"][0]["product_id"])) == 1


# ═══ Bersamaan ═══════════════════════════════════════════════════════════════════════════════════════════════════════
async def test_sisa_dibeli_dua_orang_bersamaan(klien, kepala_admin, db, d):
    od, pr, po = await _pesanan_dibeli(klien, kepala_admin, db, d)
    assert (await ubah_jumlah_po(klien, kepala_admin, po, 60)).status_code == 200
    hasil = await asyncio.gather(_tombol(klien, kepala_admin, od, d), beli_dari_pr(klien, kepala_admin, d, pr["id"]),
                                 _tombol(klien, kepala_admin, od, d), beli_dari_pr(klien, kepala_admin, d, pr["id"]))
    assert all(r.status_code in (200, 400, 409) for r in hasil), [r.text[:200] for r in hasil]
    assert [p["items"][0]["quantity"] for p in await po_hidup(db, po["items"][0]["product_id"])] == [60, 40]
    assert await _keadaan(db, od, pr["id"]) == (100, "converted", [60, 40])


async def test_pr_yang_berubah_sebelum_terkunci_tidak_dibeli_dua_kali(klien, kepala_admin, db, d, monkeypatch):
    """Orang kedua membaca PR sebelum orang pertama selesai; status PR tetap Disetujui karena baris lain masih terbuka."""
    from services import harga_beli
    pr = await _pr_biasa(db, d, 100, 40)
    asli, sudah = harga_beli.cari, []   # PP-07 — titik selanya sama: saat harga barisnya dicari

    async def sela(**kw):
        if not sudah:
            sudah.append(1)
            r = await beli_dari_pr(klien, kepala_admin, d, pr["id"], line_nos=[1])
            assert r.status_code == 200, r.text
        return await asli(**kw)
    monkeypatch.setattr(harga_beli, "cari", sela)
    r = await beli_dari_pr(klien, kepala_admin, d, pr["id"], line_nos=[1])
    assert r.status_code == 409, r.text
    kini = await baca_pr(db, pr["id"])
    assert (kini["items"][0]["realized_qty"], kini["status"]) == (100, "approved") and "saga_lock" not in kini
    assert len(await po_hidup(db, pr["items"][0]["product_id"])) == 1


async def test_po_dikurangi_saat_permintaannya_sedang_dibeli(klien, kepala_admin, db, d):
    """Pengurangan menunggu realisasi yang sedang berjalan, tidak menimpanya."""
    pr = await _pr_biasa(db, d, 100, 40)
    po = (await beli_dari_pr(klien, kepala_admin, d, pr["id"], line_nos=[1])).json()["po"]
    ubah, beli = await asyncio.gather(ubah_jumlah_po(klien, kepala_admin, po, 60),
                                      beli_dari_pr(klien, kepala_admin, d, pr["id"], line_nos=[2]))
    assert (ubah.status_code, beli.status_code) == (200, 200), (ubah.text, beli.text)
    kini = await baca_pr(db, pr["id"])
    assert [it["realized_qty"] for it in kini["items"]] == [60, 40] and kini["status"] == "approved"


async def test_po_dikurangi_selagi_realisasinya_terhenti_lalu_dilanjutkan(klien, kepala_admin, db, d, monkeypatch):
    """Prosesnya mati sesudah PO lahir. PO-nya dikurangi ke 60 sebelum realisasi itu dilanjutkan: yang dicatat 60, bukan jatah
    semula, dan sisanya terbuka lagi."""
    from services import niat
    from services import pr_sourcing_service as src

    class Mati(BaseException):
        """Bukan `Exception`: kunci PR-nya tertinggal, seperti proses yang benar-benar mati."""

    async def mati(*_a, **_k):
        raise Mati()
    od = await pesanan_beli(db, d)
    pr = await pr_siap(db, d, od)
    with monkeypatch.context() as m:
        m.setattr(src, "_save_realization", mati)
        with pytest.raises(BaseException):   # noqa: B017 — bentuknya tergantung lapisan server
            await beli_dari_pr(klien, kepala_admin, d, pr["id"])
    po = (await po_hidup(db, pr["items"][0]["product_id"]))[0]
    assert "saga_lock" in await baca_pr(db, pr["id"])
    r = await ubah_jumlah_po(klien, kepala_admin, po, 60)
    assert r.status_code == 200, r.text
    await db.purchase_requisitions.update_one({"id": pr["id"]}, {"$set": {"saga_lock.started_at": "2026-01-01T00:00:00+00:00"}})
    hasil = await niat.lanjutkan_kunci("purchase_requisitions", pr["id"])
    assert (hasil["items"][0]["realized_qty"], hasil["status"]) == (60, "approved")
    assert await _keadaan(db, od, pr["id"]) == (60, "approved", [60])
    r = await _tombol(klien, kepala_admin, od, d)
    assert r.status_code == 200, r.text
    assert await _keadaan(db, od, pr["id"]) == (100, "converted", [60, 40])


async def test_rfq_sisa_dimenangkan_bersamaan_dengan_tombol_pesanan(klien, kepala_admin, db, d, monkeypatch):
    """Tombol pesanan menemukan PO RFQ yang belum sempat tercatat di PR-nya: dokumen di pesanan memakai jumlah PO itu.
    G7-T3 — selama pemenang ditetapkan barangnya terkunci, jadi tombolnya diminta menunggu; sela itu hanya tersisa bila
    kuncinya sudah lepas sendiri (prosesnya mati atau berjalan lebih dari 2 menit)."""
    from services import pr_sourcing_service as src
    od, pr, po = await _pesanan_dibeli(klien, kepala_admin, db, d)
    assert (await ubah_jumlah_po(klien, kepala_admin, po, 60)).status_code == 200
    rfq, asli, tombol = await rfq_terbuka(db, d, pr, 40), src.catat_po_rfq, []

    async def sela(*a, **kw):
        if not tombol:
            tombol.append(await _tombol(klien, kepala_admin, od, d))
            await db.special_orders.update_one({"id": od["id"]}, {"$unset": {"fulfillment_locks": ""}})
            tombol.append(await _tombol(klien, kepala_admin, od, d))
        return await asli(*a, **kw)
    monkeypatch.setattr(src, "catat_po_rfq", sela)
    r = await _menangkan(klien, kepala_admin, rfq, d)
    assert [r.status_code, *(t.status_code for t in tombol)] == [200, 409, 200], (r.text, tombol[0].text, tombol[1].text)
    assert await _keadaan(db, od, pr["id"]) == (100, "converted", [60, 40])
    assert [p["items"][0]["quantity"] for p in await po_hidup(db, po["items"][0]["product_id"])] == [60, 40]


# ═══ PO lain milik PR yang sama berubah selagi kuncinya tertahan ═════════════════════════════════════════════════════
class Mati(BaseException):
    """Bukan `Exception`: kunci PR-nya tertinggal, seperti proses yang benar-benar mati."""


async def _beli_lalu_mati(klien, h, d, pr_id, monkeypatch, **isi):
    from services import pr_sourcing_service as src

    async def mati(*_a, **_k):
        raise Mati()
    with monkeypatch.context() as m:
        m.setattr(src, "_save_realization", mati)
        with pytest.raises(BaseException):   # noqa: B017 — bentuknya tergantung lapisan server
            await beli_dari_pr(klien, h, d, pr_id, **isi)


async def _lanjutkan(db, pr_id):
    from services import niat
    await db.purchase_requisitions.update_one({"id": pr_id}, {"$set": {"saga_lock.started_at": "2026-01-01T00:00:00+00:00"}})
    return await niat.lanjutkan_kunci("purchase_requisitions", pr_id)


@pytest.fixture
def tanpa_menunggu(monkeypatch):
    """Penantian kunci tetap berjalan, tanpa jeda dua detiknya."""
    from services import atomic_claim

    async def langsung(_detik):
        await asyncio.sleep(0)
    monkeypatch.setattr(atomic_claim, "_jeda", langsung)


async def test_po_pertama_dikurangi_selagi_pembelian_sisanya_terhenti(klien, kepala_admin, db, d, monkeypatch, tanpa_menunggu):
    """PO1 60, pembelian sisa 40 mati, PO1 diubah ke 50, dilanjutkan: 90 dari 100, masih kurang 10."""
    od, pr, po = await _pesanan_dibeli(klien, kepala_admin, db, d)
    assert (await ubah_jumlah_po(klien, kepala_admin, po, 60)).status_code == 200
    await _beli_lalu_mati(klien, kepala_admin, d, pr["id"], monkeypatch)
    r = await ubah_jumlah_po(klien, kepala_admin, (await po_hidup(db, po["items"][0]["product_id"]))[0], 50)
    assert r.status_code == 200, r.text
    hasil = await _lanjutkan(db, pr["id"])
    assert (hasil["items"][0]["realized_qty"], hasil["status"]) == (90, "approved")
    assert await _keadaan(db, od, pr["id"]) == (90, "approved", [50, 40])
    n = await _panel(klien, kepala_admin, od)
    assert (n["status"], n["sisa_beli"]) == ("partial", 10)
    assert (await _tombol(klien, kepala_admin, od, d)).status_code == 200
    assert await _keadaan(db, od, pr["id"]) == (100, "converted", [50, 40, 10])


async def test_po_baris_lain_dikurangi_selagi_permintaannya_terhenti(klien, kepala_admin, db, d, monkeypatch, tanpa_menunggu):
    pr = await _pr_biasa(db, d, 100, 40)
    po = (await beli_dari_pr(klien, kepala_admin, d, pr["id"], line_nos=[1])).json()["po"]
    await _beli_lalu_mati(klien, kepala_admin, d, pr["id"], monkeypatch, line_nos=[2])
    assert (await ubah_jumlah_po(klien, kepala_admin, po, 60)).status_code == 200
    kini = await _lanjutkan(db, pr["id"])
    assert ([it["realized_qty"] for it in kini["items"]], kini["status"]) == ([60, 40], "approved")


async def test_po_dikurangi_selagi_rfq_sisanya_lama_dicatat(klien, kepala_admin, db, d, monkeypatch, tanpa_menunggu):
    """Tanpa proses mati: pencatatan RFQ lebih lama daripada kesabaran penyamaan PO pertama."""
    from services import pr_sourcing_service as src
    od, pr, po = await _pesanan_dibeli(klien, kepala_admin, db, d)
    assert (await ubah_jumlah_po(klien, kepala_admin, po, 60)).status_code == 200
    rfq, asli, ubah = await rfq_terbuka(db, d, pr, 40), src.catat_po_rfq, []

    async def lama(*a, **kw):
        if not ubah:
            ubah.append(await ubah_jumlah_po(klien, kepala_admin, (await po_hidup(db, po["items"][0]["product_id"]))[0], 50))
        return await asli(*a, **kw)
    monkeypatch.setattr(src, "catat_po_rfq", lama)
    r = await _menangkan(klien, kepala_admin, rfq, d)
    assert (r.status_code, ubah[0].status_code) == (200, 200), (r.text, ubah[0].text)
    assert await _keadaan(db, od, pr["id"]) == (90, "approved", [50, 40])


async def test_penyapu_berkala_menyamakan_po_yang_belum_tercatat(klien, kepala_admin, db, d, monkeypatch):
    """Prosesnya mati di antara perubahan PO dan pencatatannya: tidak ada kunci yang tertinggal, penyapu yang menemukannya."""
    from core_utils import now_iso
    from services import niat
    od, pr, po = await _pesanan_dibeli(klien, kepala_admin, db, d)
    await db.purchase_orders.update_one({"id": po["id"]}, {"$set": {"items": [{**po["items"][0], "quantity": 60}],
                                                                   "updated_at": now_iso()}})
    batal = (await _pesanan_dibeli(klien, kepala_admin, db, d))[1:]
    await db.purchase_orders.update_one({"id": batal[1]["id"]}, {"$set": {"status": "cancelled", "updated_at": now_iso()}})
    await niat.sapu()
    assert await _keadaan(db, od, pr["id"]) == (60, "approved", [60])
    kini = await baca_pr(db, batal[0]["id"])
    assert (kini["items"][0]["realized_qty"], kini["status"]) == (0, "approved")
    sebelum = await baca_pr(db, pr["id"])
    assert (await niat.sapu())["realisasi_disamakan"] == 0 and await baca_pr(db, pr["id"]) == sebelum


async def test_menunggu_kunci_yang_lepas_di_antara_dua_bacaan(db, d, monkeypatch, tanpa_menunggu):
    """Kunci orang lain lepas tepat sesudah percobaan mengunci gagal: dokumennya tidak berubah, jadi dicoba lagi. Status yang
    benar-benar berubah dan dokumen yang hilang tetap ditolak."""
    from fastapi import HTTPException

    from services import atomic_claim as ac
    pr = await _pr_biasa(db, d, 10)
    lain = await ac.claim("purchase_requisitions", pr["id"], "uji_lain")
    sudah = []

    class Koleksi:
        def __init__(self, nama):
            self.asli = db[nama]

        def __getattr__(self, nama):
            return getattr(self.asli, nama)

        async def find_one(self, *a, **kw):
            if not sudah:
                sudah.append(1)
                await ac.release("purchase_requisitions", pr["id"], lain["saga_lock"]["token"])
            return await self.asli.find_one(*a, **kw)
    monkeypatch.setattr(ac, "db", type("Db", (), {"__getitem__": lambda _s, nama: Koleksi(nama)})())
    got = await ac.claim_tunggu("purchase_requisitions", pr["id"], "uji", precondition={"status": "approved"})
    assert sudah and got["saga_lock"]["action"] == "uji"
    await ac.release("purchase_requisitions", pr["id"])
    for doc_id, syarat in ((pr["id"], {"status": "draft"}), (uid("pr"), {})):
        with pytest.raises(HTTPException) as e:
            await ac.claim_tunggu("purchase_requisitions", doc_id, "uji", precondition=syarat)
        assert e.value.detail["code"] == "STATE_CHANGED"
