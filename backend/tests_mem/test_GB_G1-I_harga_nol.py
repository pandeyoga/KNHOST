"""G1-I (X1-18) — pesanan selain sample ditolak bila harga barangnya belum ada.

* U1  pesanan biasa berharga Rp0 → 400 dengan pesan yang menyebut barangnya; tanpa nomor, tanpa dokumen, tanpa reservasi.
* U2  harga PT (Daftar Harga) terisi → pesanan jadi walau harga umum masih 0; permintaan harga khusus tidak melewati aturan.
* U3  sample gratis tetap boleh Rp0.
* U4  sakelar PT "Boleh menjual dengan harga nol" → pesanan Rp0 jadi di PT itu saja.
* U5  menambah barang berharga 0 ke pesanan yang sudah ada (koreksi admin) ikut ditolak.
* U6  barang baru dari impor Excel BMM bertanda "harga jual belum ada" dan pemegang izin ubah produk diberi tahu; simpan
      produk tanpa mengisi harga tidak menghapus tandanya, mengisi harga menghapusnya.

    python -m pytest backend/tests_mem/test_GB_G1-I_harga_nol.py -n 0 -q
"""
from __future__ import annotations

from typing import Any, Dict

import pytest

from pembantu_bsk import harga_pt, produk, roll, uid
from pembantu_plg import pelanggan
from test_BMMIMPOR_impor_excel import _baris, _berkas_woven, _konfirmasi, _ok, h, siap  # noqa: F401 — fixture impor

pytestmark = pytest.mark.anyio
KSC, KANDA = "ent_ksc", "ent_kanda"
KUNCI = "sales.boleh_harga_nol"


def _isi(cus: Dict[str, Any], pid: str, qty: float = 10, **lain: Any) -> Dict[str, Any]:
    return {"customer_id": cus["id"], "shipping_address_id": f"addr_{cus['id']}", "entity_id": cus["entity_id"],
            "items": [{"product_id": pid, "quantity": qty, "unit": "yard"}], **lain}


async def _barang(db, ent: str, harga: float = 0) -> Dict[str, Any]:
    pid = await produk(db, f"Kain Tanpa Harga {uid('x')[-4:]}")
    await db.products.update_one({"id": pid}, {"$set": {"price": harga}})
    r = await roll(db, ent, length=50.0, product_id=pid)
    return {"id": pid, "roll": r["id"], "nama": (await db.products.find_one({"id": pid}))["name"]}


async def _sakelar(klien, kepala_admin, ent: str, nilai: bool) -> None:
    r = await klien.put("/api/config/values", headers=kepala_admin, json={"items": [{
        "key": KUNCI, "value": nilai, "scope_type": "entity", "scope_id": ent, "reason": "uji harga nol"}]})
    assert r.status_code == 200, r.text


async def test_G1I_X118_U1_harga_nol_ditolak(klien, db, kepala_admin):
    cus, brg = await pelanggan(db, nama="Toko Harga Satu Jaya"), await _barang(db, KSC)
    nomor = sorted(await db.number_sequences.find({}, {"_id": 0, "updated_at": 0}).to_list(None), key=str)
    r = await klien.post("/api/sales-orders", headers=kepala_admin, json=_isi(cus, brg["id"]))
    assert r.status_code == 400, r.text
    assert r.json()["detail"] == f"Harga {brg['nama']} belum ditetapkan. Minta MD mengisi harganya dulu."
    assert await db.sales_orders.count_documents({"customer_id": cus["id"]}) == 0
    assert sorted(await db.number_sequences.find({}, {"_id": 0, "updated_at": 0}).to_list(None), key=str) == nomor
    d = await db.inventory_rolls.find_one({"id": brg["roll"]}, {"_id": 0})
    assert d["status"] == "available" and not d.get("length_reservations")


async def test_G1I_X118_U2_harga_pt_dan_harga_khusus(klien, db, kepala_admin):
    cus, brg = await pelanggan(db, nama="Toko Harga Dua Jaya"), await _barang(db, KSC)
    isi = _isi(cus, brg["id"])
    isi["items"][0].update(requested_price=12_000, special_price_reason="nego awal pelanggan")
    r = await klien.post("/api/sales-orders", headers=kepala_admin, json=isi)
    assert r.status_code == 400 and "belum ditetapkan" in r.json()["detail"], r.text
    await harga_pt(db, KSC, brg["id"], 15_000)
    r = await klien.post("/api/sales-orders", headers=kepala_admin, json=_isi(cus, brg["id"]))
    assert r.status_code == 200, r.text
    assert r.json()["items"][0]["price"] == 15_000 and r.json()["total_amount"] == 150_000


async def test_G1I_X118_U3_sample_gratis_tetap_boleh(klien, db, kepala_admin):
    cus, brg = await pelanggan(db, nama="Toko Harga Tiga Jaya"), await _barang(db, KSC)
    r = await klien.post("/api/sales-orders", headers=kepala_admin, json=_isi(
        cus, brg["id"], qty=2, order_type="sample", sample_billing="free"))
    assert r.status_code == 200, r.text
    assert r.json()["items"][0]["price"] == 0


async def test_G1I_X118_U4_sakelar_per_pt(klien, db, kepala_admin, sesi):
    a, b = await pelanggan(db, nama="Toko Harga Empat Jaya"), await pelanggan(db, nama="Toko Harga Lima Jaya", ent=KANDA)
    ba, bb = await _barang(db, KSC), await _barang(db, KANDA)
    hk = await sesi("admin@kainnusantara.id", entitas=KANDA)
    await _sakelar(klien, kepala_admin, KANDA, True)
    try:
        r = await klien.post("/api/sales-orders", headers=hk, json=_isi(b, bb["id"]))
        assert r.status_code == 200, r.text
        r = await klien.post("/api/sales-orders", headers=kepala_admin, json=_isi(a, ba["id"]))
        assert r.status_code == 400, r.text
    finally:
        await _sakelar(klien, kepala_admin, KANDA, False)
    r = await klien.post("/api/sales-orders", headers=hk, json=_isi(b, bb["id"]))
    assert r.status_code == 400, r.text


async def test_G1I_X118_U5_tambah_baris_ke_pesanan_lama(klien, db, kepala_admin):
    cus, ada, baru = await pelanggan(db, nama="Toko Harga Enam Jaya"), await _barang(db, KSC, 20_000), await _barang(db, KSC)
    r = await klien.post("/api/sales-orders", headers=kepala_admin, json=_isi(cus, ada["id"]))
    assert r.status_code == 200, r.text
    from services import so_override_service as svc
    so = await db.sales_orders.find_one({"id": r.json()["id"]}, {"_id": 0})
    with pytest.raises(svc.OverrideError) as e:
        await svc._new_item(so, {"product_id": baru["id"], "quantity": 5}, {"name": "Uji"})
    assert str(e.value) == f"Harga {baru['nama']} belum ditetapkan. Minta MD mengisi harganya dulu."
    await harga_pt(db, KSC, baru["id"], 9_000)
    assert (await svc._new_item(so, {"product_id": baru["id"], "quantity": 5}, {"name": "Uji"}))["price"] == 9_000


async def test_G1I_X118_U6_barang_impor_bmm_bertanda(klien, db, h):  # noqa: F811
    isi = _berkas_woven([_baris("GAUDIN HARGA NOL", "HITAM", "PT Benang Harga Uji", [50, 60]),
                         _baris("GAUDIN HARGA NOL", "PUTIH", "PT Benang Harga Uji", [40])])
    d = await _ok(klien, h, isi)
    r = await _konfirmasi(klien, h, d["token"], {"PT Benang Harga Uji": "HGN"})
    assert r.status_code == 200, r.text
    prods = await db.products.find({"template_name": "GAUDIN HARGA NOL"}, {"_id": 0}).to_list(None)
    assert len(prods) == 2
    for p in prods:
        assert p["price"] == 0 and p["needs_review"] and any("Harga jual belum ada" in x for x in p["needs_review_reasons"])
    notes = await db.notifications.find({"type": "barang_impor_belum_ada_harga"}, {"_id": 0}).to_list(None)
    assert notes and all("2 barang" in n["title"] for n in notes) and all(n["recipient_user"] for n in notes)
    p = prods[0]
    r = await klien.patch(f"/api/products/{p['id']}", headers=h, json={"data": {"description": "diperiksa"}})
    assert r.status_code == 200, r.text
    assert any("Harga jual belum ada" in x for x in (await db.products.find_one({"id": p["id"]}))["needs_review_reasons"])
    r = await klien.patch(f"/api/products/{p['id']}", headers=h, json={"data": {"price": 17_500}})
    assert r.status_code == 200, r.text
    assert not any("Harga jual belum ada" in x
                   for x in (await db.products.find_one({"id": p["id"]}))["needs_review_reasons"])


async def test_G1I_X118_U7_dasbor_menandai_barang_berharga_pt(klien, db, sesi):
    """Kartu katalog membaca harga umum dari dasbor; harga PT ditandai supaya tidak ditulis "belum ditetapkan"."""
    ada, kosong, umum = await _barang(db, KANDA), await _barang(db, KANDA), await _barang(db, KANDA, 20_000)
    r = await klien.post("/api/pricelist", headers=await sesi("admin@kainnusantara.id", entitas=KANDA), json={
        "entity_id": KANDA, "product_id": ada["id"], "sell_price": 30_000})
    assert r.status_code == 200, r.text
    for pt, harap in ((KANDA, [True, None, None]), (KSC, [None, None, None]), ("all", [True, None, None])):
        r = await klien.get("/api/dashboard", headers=await sesi("admin@kainnusantara.id", entitas=pt))
        assert r.status_code == 200, r.text
        p = {x["id"]: x for x in r.json()["products"]}
        assert [p[b["id"]].get("harga_pt_ada") for b in (ada, kosong, umum)] == harap, pt
        assert p[ada["id"]]["price"] == 0   # angkanya tidak berubah: harga dasar tetap harga umum
