"""P1-C (D1, U1) — revisi PO dari layar yang sudah usang ditolak dengan menyebut perubahannya, dan jejak satuannya ikut jumlah baru.

Dulu dua orang membuka revisi PO yang sama: harga nego yang disimpan lebih dulu kembali ke harga lama saat yang kedua mengubah
jumlah, tanpa pesan apa pun. Jejak konversi satuan tetap memuat jumlah sebelum revisi."""
import asyncio

import pytest

from core_utils import now_iso
from test_latih_s2_amandemen_po import KSC, bahan, buat_po  # noqa: F401 — `bahan` = fixture

pytestmark = pytest.mark.anyio


async def _revisi(klien, bahan, po, h=None, **isi):  # noqa: F811
    baris = {k: isi.pop(k) for k in ("quantity", "price", "unit") if k in isi}
    if baris:
        isi["items"] = [{"product_id": bahan["pid"], "quantity": 1000, "unit": "yard", "price": 10_000, **baris}]
    return await klien.post(f"/api/purchase-orders/{po['id']}/amend", headers=h or bahan["h_buat"], json={"reason": "Uji revisi", **isi})


async def _po(db, po):
    return await db.purchase_orders.find_one({"id": po["id"]}, {"_id": 0})


async def test_revisi_dari_layar_usang_ditolak(klien, kepala_admin, db, bahan):  # noqa: F811
    po = await buat_po(db, bahan)
    r = await _revisi(klien, bahan, po, price=9_000, notes="Hasil nego", expected_version=1)
    assert r.status_code == 200, r.text
    r = await _revisi(klien, bahan, po, kepala_admin, quantity=1200, expected_version=1)
    assert r.status_code == 409, r.text
    d = r.json()["detail"]
    assert d["code"] == "ISIAN_USANG" and bahan["pembuat"]["name"] in d["message"] and "WIB" in d["message"]
    assert {"item_price", "notes"} <= {x["field"] for x in d["isian"]} and "Harga" in d["message"] and "Catatan" in d["message"]
    assert "9.000" not in d["message"] and "9000" not in d["message"]   # nilainya dibaca layar lewat pintu yang menyamarkan harga
    kini = await _po(db, po)
    assert (kini["version"], kini["items"][0]["price"], kini["items"][0]["quantity"], kini["notes"]) == (2, 9_000, 1000, "Hasil nego")
    # sesudah layarnya memuat isi terbaru
    r = await _revisi(klien, bahan, po, kepala_admin, quantity=1200, price=9_000, expected_version=2)
    assert r.status_code == 200, r.text
    kini = await _po(db, po)
    assert (kini["version"], kini["items"][0]["price"], kini["items"][0]["quantity"], kini["notes"]) == (3, 9_000, 1200, "Hasil nego")


async def test_dua_orang_bersamaan_satu_yang_tersimpan(klien, kepala_admin, db, bahan):  # noqa: F811
    po = await buat_po(db, bahan)
    hasil = await asyncio.gather(_revisi(klien, bahan, po, price=9_000, expected_version=1),
                                 _revisi(klien, bahan, po, kepala_admin, quantity=1200, expected_version=1))
    assert sorted(r.status_code for r in hasil) == [200, 409], [r.text for r in hasil]
    assert (await _po(db, po))["version"] == 2


async def test_layar_lama_tanpa_penanda(klien, db, bahan):  # noqa: F811
    po = await buat_po(db, bahan)
    assert (await _revisi(klien, bahan, po, price=9_000)).status_code == 200   # belum pernah direvisi: tidak ada yang tertimpa
    r = await _revisi(klien, bahan, po, quantity=1200)   # harga 10.000 dari layar lama
    assert r.status_code == 409 and r.json()["detail"]["code"] == "PENANDA_KURANG" and "Harga" in r.json()["detail"]["message"], r.text
    assert (await _po(db, po))["items"][0]["price"] == 9_000
    assert (await _revisi(klien, bahan, po, quantity=1200, price=9_000)).status_code == 200   # harganya sama: diterima
    assert (await _revisi(klien, bahan, po, notes="Titip salam")).status_code == 200


async def test_harga_yang_tidak_dikirim_tidak_berubah(klien, db, bahan):  # noqa: F811
    """Harga yang tidak tampil bagi perevisinya tidak ikut dikirim layar; dulu diganti daftar harga pemasok."""
    po = await buat_po(db, bahan)
    await db.purchase_orders.update_one({"id": po["id"]}, {"$set": {"items.0.discount_percent": 5}})
    r = await klien.post(f"/api/purchase-orders/{po['id']}/amend", headers=bahan["h_buat"], json={
        "reason": "Jumlah saja", "expected_version": 1, "items": [{"product_id": bahan["pid"], "quantity": 1100, "unit": "yard"}]})
    assert r.status_code == 200, r.text
    b = (await _po(db, po))["items"][0]
    assert (b["quantity"], b["price"], b["discount_percent"]) == (1100, 10_000, 5)


async def test_jejak_satuan_ikut_jumlah_baru(klien, db, bahan):  # noqa: F811
    po = await buat_po(db, bahan)
    await db.products.update_one({"id": bahan["pid"]}, {"$set": {"base_unit": "meter"}})
    await db.purchase_orders.update_one({"id": po["id"]}, {"$set": {
        "items.0.base_unit": "meter", "items.0.quantity_base": 914.4,
        "items.0.uom_trail": {"doc_uom": "yard", "doc_qty": 1000, "base_uom": "meter", "base_qty": 914.4, "factor": 0.9144}}})
    try:
        for v, isi, dok, dasar in ((1, {"quantity": 1200}, ("yard", 1200), 1097.28), (2, {"quantity": 500, "unit": "meter"}, ("meter", 500), 500)):
            r = await _revisi(klien, bahan, po, expected_version=v, **isi)
            assert r.status_code == 200, r.text
            b = (await _po(db, po))["items"][0]
            t = b["uom_trail"]
            assert (t["doc_uom"], t["doc_qty"], t["base_uom"], t["base_qty"], b["quantity_base"]) == (*dok, "meter", dasar, dasar), t
        # aturan satuannya tidak ada: baris baru tidak diam-diam dihitung satu banding satu
        r = await _revisi(klien, bahan, po, expected_version=3, unit="peti")
        assert r.status_code == 400, r.text
    finally:
        await db.products.update_one({"id": bahan["pid"]}, {"$set": {"base_unit": "yard"}})


async def test_satuan_lama_tanpa_aturan_tetap_bisa_direvisi(klien, db, bahan):  # noqa: F811
    po = await buat_po(db, bahan)
    await db.purchase_orders.update_one({"id": po["id"]}, {"$set": {"items.0.unit": "peti", "items.0.quantity": 10, "items.0.quantity_base": 250}})
    r = await _revisi(klien, bahan, po, expected_version=1, unit="peti", quantity=20)
    assert r.status_code == 200, r.text
    b = (await _po(db, po))["items"][0]
    assert (b["quantity_base"], b["uom_trail"]["doc_qty"], b["uom_trail"]["base_qty"]) == (500, 20, 500), b
