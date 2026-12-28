"""G7-T3 butir 6 — pembelian barang pesanan khusus yang tidak datang dari tombol PR memakai tautan dan batas yang sama.

Dulu PO yang diketik tidak dikenal pesanannya (barang yang sama lalu dibeli lagi lewat "Buat PR"), PO boleh dinaikkan di atas
PR-nya tanpa alasan, RFQ dari PR lama melahirkan PO berlebih diam-diam, dan order makloon dari PR manual tidak tertaut.
Pesanannya selalu 100 yard, pemenangnya pemasok `d["sup"]` seharga Rp40.000."""
import asyncio

import pytest

from pembantu_g1h import KSC, pesanan, tanpa_rujukan_roll, warna
from pembantu_g6a import baca_pr, po_hidup, rfq_terbuka, ubah_jumlah_po
from pembantu_rqc import larik_bertapis
from test_GB_G1H_ganti_ke_beli import _buat_pr, _jadi_po, _od, d  # noqa: F401
from test_GB_G1H_pr_kedua import ALASAN, _pesanan, _pr_lama, _status, _tombol
from test_GB_G1H_satu_jumlah import _barang, _tercatat

pytestmark = pytest.mark.anyio


@pytest.fixture(autouse=True)
def _tiruan(monkeypatch):
    tanpa_rujukan_roll(monkeypatch)
    with larik_bertapis():
        yield


async def _ketik(klien, h, d, v, jumlah, sup="", unit="yard", **isi):
    return await klien.post("/api/purchase-orders", headers=h, json={
        "supplier_id": sup or d["sup"], "warehouse_id": d["wh"], "entity_id": KSC, "route_reason": "beli jadi", "items": [
            {"product_id": v, "quantity": jumlah, "unit": unit, "price": 40000, "expected_grade": "A"}], **isi})


def _tolak(r, kalimat, kode="LEBIH_KEBUTUHAN"):
    assert r.status_code == 409 and r.json()["detail"]["code"] == kode and kalimat in r.json()["detail"]["message"], r.text


# ═══ PO yang diketik ═════════════════════════════════════════════════════════════════════════════════════════════════
async def test_po_diketik_tertaut_dan_terhitung(klien, kepala_admin, db, d):  # noqa: F811
    od, v = await _pesanan(klien, kepala_admin, db, d)
    r = await _ketik(klien, kepala_admin, d, v, 60)
    assert r.status_code == 200, r.text
    po, = await po_hidup(db, v)
    assert (po["special_order_id"], po["special_order_item_id"], po["exclusive_customer_id"]) == (od["id"], od["items"][0]["id"], od["customer_id"])
    kini, n = await _od(db, od), await _barang(klien, kepala_admin, od)
    assert (kini["status"], kini["linked_po_id"]) == ("in_production", po["id"]) and await _tercatat(db, od) == [60]
    assert (n["sisa_beli"], n["belum_diminta"], n["lebih"], n["can_create_pr"]) == (40, 40, 0, True)
    assert sum(po["po_number"] in (h.get("note") or "") for h in kini["status_history"]) == 1
    r = await _buat_pr(klien, kepala_admin, od)   # sisanya saja; dulu 100 yard diminta lagi
    assert r.status_code == 200 and r.json()["pr"]["items"][0]["quantity"] == 40, r.text
    _tolak(await _ketik(klien, kepala_admin, d, v, 10), "lebih 10 yard")
    _tolak(await _ketik(klien, kepala_admin, d, v, 10, over_reason="ok"), "alasan")
    r = await _ketik(klien, kepala_admin, d, v, 10, over_reason=ALASAN)
    assert r.status_code == 200 and any("lebih 10 yard" in w and ALASAN in w for w in r.json()["warnings"]), r.text
    n = await _barang(klien, kepala_admin, od)
    assert (n["lebih"], n["sisa_beli"], n["hitungan"]["izin_lebih"]) == (10, 30, 10)
    assert "belum ada alasannya" not in " ".join(n["warnings"])


async def test_pemasok_bukan_pemenang_wajib_beralasan(klien, kepala_admin, db, d):  # noqa: F811
    od, v = await _pesanan(klien, kepala_admin, db, d)
    _tolak(await _ketik(klien, kepala_admin, d, v, 100, d["sup2"]), "bukan pemenang sample", "BUKAN_PEMENANG")
    assert await po_hidup(db, v) == []
    r = await _ketik(klien, kepala_admin, d, v, 100, d["sup2"], supplier_reason="pemenang kehabisan benang")
    assert r.status_code == 200, r.text
    doc, = (await _od(db, od))["fulfillment"][od["items"][0]["id"]]["docs"]
    assert (doc["quantity"], doc["supplier_deviation"]["reason"]) == (100, "pemenang kehabisan benang")


async def test_barang_biasa_tidak_terpengaruh(klien, kepala_admin, db, d):  # noqa: F811
    from test_GB_G1H_jalur_biaya import _pemasok
    v = (await _pemasok(db, d))["v"]
    r = await _ketik(klien, kepala_admin, d, v, 5000)
    assert r.status_code == 200 and r.json()["warnings"] == [] and not r.json().get("special_order_id"), r.text


async def test_po_diketik_diubah_jumlahnya(klien, kepala_admin, db, d):  # noqa: F811
    od, v = await _pesanan(klien, kepala_admin, db, d)
    assert (await _ketik(klien, kepala_admin, d, v, 60)).status_code == 200
    po, = await po_hidup(db, v)
    assert (await ubah_jumlah_po(klien, kepala_admin, po, 90)).status_code == 200   # masih dalam kebutuhan
    n = await _barang(klien, kepala_admin, od)
    assert (await _tercatat(db, od), n["belum_diminta"], n["lebih"]) == ([90], 10, 0)
    po, = await po_hidup(db, v)
    _tolak(await ubah_jumlah_po(klien, kepala_admin, po, 130), "lebih 30 yard")
    assert (await po_hidup(db, v))[0]["items"][0]["quantity"] == 90
    r = await ubah_jumlah_po(klien, kepala_admin, po, 130, over_reason=ALASAN)
    assert r.status_code == 200, r.text
    n = await _barang(klien, kepala_admin, od)
    assert (await _tercatat(db, od), n["lebih"], n["hitungan"]["izin_lebih"]) == ([130], 30, 30)
    po, = await po_hidup(db, v)
    assert (await ubah_jumlah_po(klien, kepala_admin, po, 100)).status_code == 200   # dikurangi: izin lamanya tidak menutupi yang baru
    n = await _barang(klien, kepala_admin, od)
    assert (n["lebih"], n["sisa_beli"]) == (0, 0)
    _tolak(await _ketik(klien, kepala_admin, d, v, 20), "lebih 20 yard")


async def test_dua_orang_mengetik_bersamaan(klien, kepala_admin, db, d):  # noqa: F811
    for _ in range(4):
        od, v = await _pesanan(klien, kepala_admin, db, d)
        r = await asyncio.gather(_ketik(klien, kepala_admin, d, v, 100), _buat_pr(klien, kepala_admin, od), _ketik(klien, kepala_admin, d, v, 100))
        assert sorted(x.status_code == 200 for x in r) == [False, False, True], [x.text for x in r]
        assert not (await _od(db, od)).get("fulfillment_locks")
        assert (await _barang(klien, kepala_admin, od))["lebih"] == 0


@pytest.mark.parametrize("diketik,sisa", [(60, 40), (100, 0)])
async def test_po_tersimpan_di_sela_tombol_pr(klien, kepala_admin, db, d, monkeypatch, diketik, sisa):  # noqa: F811
    """PO-nya selesai tepat sebelum tombol Buat PR memegang barangnya: yang diminta tinggal sisanya."""
    from contextlib import asynccontextmanager

    from services import special_order_permintaan as minta
    od, v = await _pesanan(klien, kepala_admin, db, d)
    asli, sudah = minta.terkunci, []

    @asynccontextmanager
    async def sela(barang, pelaku):
        if not sudah:
            sudah.append(1)
            assert (await _ketik(klien, kepala_admin, d, v, diketik)).status_code == 200
        async with asli(barang, pelaku):
            yield
    monkeypatch.setattr(minta, "terkunci", sela)
    r = await _buat_pr(klien, kepala_admin, od)
    assert (r.status_code, r.json()["pr"]["items"][0]["quantity"] if sisa else 0) == (200 if sisa else 409, sisa), r.text
    assert (await _barang(klien, kepala_admin, od))["lebih"] == 0


# ═══ PO dinaikkan di atas PR-nya ═════════════════════════════════════════════════════════════════════════════════════
async def test_po_dari_pr_dinaikkan(klien, kepala_admin, db, d):  # noqa: F811
    """PR 60 dari 100 yard. PO-nya dinaikkan ke 100: kebutuhannya tertutup, tidak ada yang perlu diminta lagi."""
    od, v = await _pesanan(klien, kepala_admin, db, d)
    pr = await _pr_lama(db, d, v, 60)
    assert (await _jadi_po(klien, kepala_admin, d, pr)).status_code == 200
    po, = await po_hidup(db, v)
    assert (await ubah_jumlah_po(klien, kepala_admin, po, 100)).status_code == 200
    n = await _barang(klien, kepala_admin, od)
    assert (await _tercatat(db, od), n["belum_diminta"], n["sisa_beli"], n["lebih"], n["can_create_pr"]) == ([100], 0, 0, 0, False)
    po, = await po_hidup(db, v)
    _tolak(await ubah_jumlah_po(klien, kepala_admin, po, 150), "lebih 50 yard")
    assert (await ubah_jumlah_po(klien, kepala_admin, po, 150, over_reason=ALASAN)).status_code == 200
    n = await _barang(klien, kepala_admin, od)
    assert (n["lebih"], n["hitungan"]["izin_lebih"], (await baca_pr(db, pr))["items"][0]["realized_qty"]) == (50, 50, 60)


async def test_po_dikurangi_lalu_dikembalikan_bukan_pembelian_baru(klien, kepala_admin, db, d):  # noqa: F811
    od, v = await _pesanan(klien, kepala_admin, db, d)
    await _buat_pr(klien, kepala_admin, od)
    assert (await _tombol(klien, kepala_admin, od, d)).status_code == 200
    for jumlah in (60, 100):
        po, = await po_hidup(db, v)
        r = await ubah_jumlah_po(klien, kepala_admin, po, jumlah)
        assert r.status_code == 200, r.text
    n = await _barang(klien, kepala_admin, od)
    assert (await _tercatat(db, od), n["sisa_beli"], n["lebih"]) == ([100], 0, 0)


# ═══ RFQ ═════════════════════════════════════════════════════════════════════════════════════════════════════════════
async def _menang(klien, h, d, rfq, **isi):
    return await klien.post(f"/api/rfqs/{rfq['id']}/award", headers=h, json={"mode": "full", "full_supplier_id": d["sup"], **isi})


async def test_rfq_dari_pr_lama_ditahan(klien, kepala_admin, db, d):  # noqa: F811
    od, v = await _pesanan(klien, kepala_admin, db, d)
    a, b = await _pr_lama(db, d, v), await _pr_lama(db, d, v)
    rfq = await rfq_terbuka(db, d, await baca_pr(db, b))
    assert (await _jadi_po(klien, kepala_admin, d, a)).status_code == 200
    _tolak(await _menang(klien, kepala_admin, d, rfq), "lebih 100 yard")
    segar = await db.rfqs.find_one({"id": rfq["id"]}, {"_id": 0})
    assert segar["status"] == "open" and "saga_lock" not in segar and len(await po_hidup(db, v)) == 1
    r = await _menang(klien, kepala_admin, d, rfq, over_reason=ALASAN)
    assert r.status_code == 200, r.text
    n = await _barang(klien, kepala_admin, od)
    assert (n["lebih"], n["hitungan"]["izin_lebih"], [x["reason"] for x in (await baca_pr(db, b))["over_need"]]) == (100, 100, [ALASAN])
    assert sorted(await _tercatat(db, od)) == [100, 100]


async def test_rfq_tanpa_pr_tertaut(klien, kepala_admin, db, d):  # noqa: F811
    od, v = await _pesanan(klien, kepala_admin, db, d)
    p = await db.products.find_one({"id": v}, {"_id": 0})
    baris = [{"line_id": "L1", "product_id": v, "sku": p["sku"], "product_name": p["name"], "quantity": 100, "unit": "yard"}]
    # PP-07 — syarat jalurnya sama dengan PO yang diketik: barang yang biasanya dimakloon beralasan
    r = await _menang(klien, kepala_admin, d, await rfq_terbuka(db, d, None, baris=baris))
    assert r.status_code == 409 and r.json()["detail"]["code"] == "ALASAN_JALUR", r.text
    r = await _menang(klien, kepala_admin, d, await rfq_terbuka(db, d, None, baris=baris), route_reason="uji")
    assert r.status_code == 200, r.text
    po, = await po_hidup(db, v)
    assert po["special_order_id"] == od["id"] and await _tercatat(db, od) == [100]
    _tolak(await _menang(klien, kepala_admin, d, await rfq_terbuka(db, d, None, baris=baris), route_reason="uji"), "lebih 100 yard")


# ═══ Order makloon dari PR manual ════════════════════════════════════════════════════════════════════════════════════
async def test_order_makloon_dari_pr_manual_tertaut(klien, kepala_admin, db, d):  # noqa: F811
    w = await warna(db, d)
    od = await pesanan(db, d, w)
    await db.products.update_one({"id": w["v"]}, {"$set": {"special_order_id": od["id"]}})
    r = await klien.post("/api/purchase-requisitions", headers=kepala_admin, json={
        "entity_id": KSC, "source": "manual", "warehouse_id": d["wh"], "reason": "celup", "submit_now": True, "items": [
            {"product_id": w["v"], "quantity": 100, "unit": "yard", "est_price": 29000, "fulfillment_mode": "makloon"}]})
    assert r.status_code == 200, r.text
    pr = r.json()["id"]
    await _status(db, pr, "approved")
    r = await klien.post(f"/api/purchase-requisitions/{pr}/realize-makloon", headers=kepala_admin, json={"line_no": 1, "payload": {}})
    assert r.status_code == 200, r.text
    mko = await db.makloon_orders.find_one({"pr_id": pr}, {"_id": 0})
    kini, kunci = await _od(db, od), od["items"][0]["id"]
    assert (mko["special_order_id"], mko["special_order_item_id"], mko["steps"][0]["contract_id"]) == (od["id"], kunci, w["k"])
    st = kini["fulfillment"][kunci]
    assert ([x["id"] for x in st["docs"]], st["pr_id"], kini["status"], kini["linked_mko_id"]) == ([mko["id"]], pr, "in_production", mko["id"])
    n = await _barang(klien, kepala_admin, od)
    assert (n["status"], n["belum_diminta"], n["can_create_pr"]) == ("waiting_material", 0, False)   # dokumennya ada; greige-nya belum disiapkan


# ═══ Proses mati sesudah PO tersimpan ════════════════════════════════════════════════════════════════════════════════
async def test_po_yang_belum_tercatat_disusulkan_penyapu(klien, kepala_admin, db, d):  # noqa: F811
    from services import niat
    od, v = await _pesanan(klien, kepala_admin, db, d)
    assert (await _ketik(klien, kepala_admin, d, v, 60)).status_code == 200
    kunci = f"fulfillment.{od['items'][0]['id']}"
    await db.special_orders.update_one({"id": od["id"]}, {"$set": {f"{kunci}.docs": []}})
    assert (await niat.sapu())["pesanan_khusus_disamakan"] == 0   # belum 10 menit: mungkin masih berjalan
    await db.purchase_orders.update_many({"items.product_id": v}, {"$set": {"updated_at": niat.batas_basi(20)}})
    assert (await niat.sapu())["pesanan_khusus_disamakan"] == 1 and await _tercatat(db, od) == [60]
    await db.purchase_orders.update_many({"items.product_id": v}, {"$set": {"updated_at": niat.batas_basi(20)}})
    assert (await niat.sapu())["pesanan_khusus_disamakan"] == 0


async def test_po_yang_tercatat_separuh_dituntaskan_penyapu(klien, kepala_admin, db, d):  # noqa: F811
    """Mati sesudah PO tercatat di barangnya, sebelum pesanannya ikut berpindah: dituntaskan, alasan pemasoknya tetap yang ditulis orangnya."""
    from services import niat
    od, v = await _pesanan(klien, kepala_admin, db, d)
    assert (await _ketik(klien, kepala_admin, d, v, 100, d["sup2"], supplier_reason="pemenang kehabisan benang")).status_code == 200
    po, = await po_hidup(db, v)
    assert po["tautan_tuntas"] is True
    await db.special_orders.update_one({"id": od["id"]}, {"$set": {"status": "confirmed"}})
    await db.purchase_orders.update_one({"id": po["id"]}, {"$set": {"tautan_tuntas": False, "updated_at": niat.batas_basi(20)}})
    assert (await niat.sapu())["pesanan_khusus_disamakan"] == 1
    kini = await _od(db, od)
    doc, = kini["fulfillment"][od["items"][0]["id"]]["docs"]
    assert (kini["status"], doc["quantity"], doc["supplier_deviation"]["reason"]) == ("in_production", 100, "pemenang kehabisan benang")
    assert (await niat.sapu())["pesanan_khusus_disamakan"] == 0


async def test_po_diubah_membeli_lebih_lalu_ditolak(klien, kepala_admin, db, d):  # noqa: F811
    """Menolak perubahan PO mengembalikan juga hitungan di pesanan khususnya: jumlah tercatat, sisa beli, dan izin membeli lebih."""
    from test_GB_G1H_persetujuan import JT, _aturan
    await _aturan("purchase_order", (5 * JT, None))
    od, v = await _pesanan(klien, kepala_admin, db, d)
    assert (await _ketik(klien, kepala_admin, d, v, 60)).status_code == 200
    po, = await po_hidup(db, v)
    r = await ubah_jumlah_po(klien, kepala_admin, {**po, "items": [{**po["items"][0], "price": 60000}]}, 120, over_reason=ALASAN)
    assert r.status_code == 200 and r.json()["status"] == "waiting_approval" and await _tercatat(db, od) == [120], r.text
    r = await klien.post(f"/api/purchase-orders/{po['id']}/reject", headers=kepala_admin, json={"reason": "kemahalan"})
    assert r.status_code == 200 and r.json()["hasil_penolakan"] == "dikembalikan", r.text
    kini, n = await db.purchase_orders.find_one({"id": po["id"]}), await _barang(klien, kepala_admin, od)
    assert (kini["items"][0]["quantity"], kini.get("over_need") or [], kini["tautan_tuntas"]) == (60, [], True)
    assert (await _tercatat(db, od), n["sisa_beli"], n["belum_diminta"], n["lebih"]) == ([60], 40, 40, 0)
