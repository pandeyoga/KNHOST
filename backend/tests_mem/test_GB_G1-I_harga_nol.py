"""G1-I (X1-18) — pesanan selain sample ditolak bila harga barangnya belum ada.

* U1  pesanan biasa berharga Rp0 → 400 dengan pesan yang menyebut barangnya; tanpa nomor, tanpa dokumen, tanpa reservasi.
* U2  harga PT (Daftar Harga) terisi → pesanan jadi walau harga umum masih 0; permintaan harga khusus tidak melewati aturan.
* U3  sample gratis tetap boleh Rp0.
* U4  sakelar PT "Boleh menjual dengan harga nol" → pesanan Rp0 jadi di PT itu saja.
* U5  menambah barang berharga 0 ke pesanan yang sudah ada (koreksi admin) ikut ditolak.
* U8  sample BERBAYAR Rp0 ditolak sebelum nomor diambil (sample gratis tetap boleh; harga diketik → jadi).
* U9  diskon (baris, pesanan, atau gabungan) yang membuat harga akhir Rp0 ditolak di amandemen dan koreksi admin, dengan
      sakelar diskon mati maupun menyala; usulan lama yang masih menunggu ikut ditolak saat disetujui.
* U11 harga khusus dibulatkan ke sen sebelum diperiksa: 0,004 = Rp0, ditolak di semua pintunya.
* U6  barang baru dari impor Excel BMM bertanda "harga jual belum ada" dan pemegang izin ubah produk diberi tahu; simpan
      produk tanpa mengisi harga tidak menghapus tandanya, menetapkan harganya di Harga per PT menghapusnya.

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
    r = await klien.patch(f"/api/products/{p['id']}", headers=h, json={"data": {"price": 17_500}, "dilihat": {"price": 0}})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "HARGA_LEWAT_DAFTAR", r.text   # A13 (28 Des 2026): lewat Harga per PT
    r = await klien.post("/api/pricelist", headers=h, json={"product_id": p["id"], "entity_id": KSC, "sell_price": 17_500})
    assert r.status_code == 200, r.text
    assert not any("Harga jual belum ada" in x
                   for x in (await db.products.find_one({"id": p["id"]}))["needs_review_reasons"])


async def test_G1I_X118_U7_dasbor_menandai_barang_berharga_pt(klien, db, sesi):
    """Kartu katalog membaca harga umum; harga PT ditandai supaya tidak ditulis "belum ditetapkan" (G5-D: dari katalog
    per halaman, dulu dari dasbor)."""
    ada, kosong, umum = await _barang(db, KANDA), await _barang(db, KANDA), await _barang(db, KANDA, 20_000)
    r = await klien.post("/api/pricelist", headers=await sesi("admin@kainnusantara.id", entitas=KANDA), json={
        "entity_id": KANDA, "product_id": ada["id"], "sell_price": 30_000})
    assert r.status_code == 200, r.text
    for pt, harap in ((KANDA, [True, None, None]), (KSC, [None, None, None]), ("all", [True, None, None])):
        r = await klien.get("/api/products/katalog", headers=await sesi("admin@kainnusantara.id", entitas=pt),
                            params={"per": "barang", "ids": ",".join(b["id"] for b in (ada, kosong, umum))})
        assert r.status_code == 200, r.text
        p = {x["id"]: x for x in r.json()["items"]}
        assert [p[b["id"]].get("harga_pt_ada") for b in (ada, kosong, umum)] == harap, pt
        assert p[ada["id"]]["price"] == 0   # angkanya tidak berubah: harga dasar tetap harga umum


async def test_G1I_X118_U8_sample_berbayar_harga_nol_ditolak(klien, db, kepala_admin):
    cus, brg = await pelanggan(db, nama="Toko Harga Tujuh Jaya"), await _barang(db, KSC)
    isi = _isi(cus, brg["id"], qty=2, order_type="sample", sample_billing="paid")
    nomor = sorted(await db.number_sequences.find({}, {"_id": 0, "updated_at": 0}).to_list(None), key=str)
    r = await klien.post("/api/sales-orders", headers=kepala_admin, json=isi)
    assert r.status_code == 400, r.text
    assert r.json()["detail"] == f"Harga sample {brg['nama']} belum ada. Isi harga sample, atau pilih sample gratis."
    assert await db.sales_orders.count_documents({"customer_id": cus["id"]}) == 0
    assert sorted(await db.number_sequences.find({}, {"_id": 0, "updated_at": 0}).to_list(None), key=str) == nomor
    isi["items"][0]["sample_price"] = 7_000
    r = await klien.post("/api/sales-orders", headers=kepala_admin, json=isi)
    assert r.status_code == 200, r.text
    assert r.json()["items"][0]["price"] == 7_000
    # Harga sample berbayar tidak bisa dinolkan belakangan lewat amandemen.
    from services import amendment_service as amd
    for ubah, diskon in (([{"product_id": brg["id"], "field": "price", "to": 0}], None), ([], 100)):
        with pytest.raises(amd.AmendmentError) as e:
            await amd.preview("sales_order", r.json()["id"], ubah, "", diskon)
        assert "menjadi Rp0" in str(e.value)


@pytest.mark.parametrize("harga", [0, 0.004])
async def test_G1I_X118_U11_harga_khusus_kurang_dari_satu_sen_ditolak(klien, db, kepala_admin, sesi, harga):
    """Harga khusus dibulatkan ke sen dulu, baru diperiksa: 0,004 = Rp0 di keempat pintunya (baris pesanan, checkout,
    pengajuan harga khusus, dan ubah pengajuan). Permintaan lama yang telanjur tersimpan ditolak saat disetujui."""
    cus, brg = await pelanggan(db, nama=f"Toko Harga {uid('u')[-5:]}"), await _barang(db, KSC, 20_000)
    r = await klien.post("/api/sales-orders", headers=kepala_admin, json=_isi(cus, brg["id"]))
    assert r.status_code == 200, r.text
    so, tolak = r.json()["id"], "Harga khusus harus lebih dari 0."

    async def nego(nilai: float):
        return await klien.post(f"/api/sales-orders/{so}/request-special-price", headers=kepala_admin,
                                json={"product_id": brg["id"], "requested_price": nilai, "reason": "uji nego"})
    r = await nego(harga)
    assert (r.status_code, r.json().get("detail")) == (400, tolak), r.text
    # checkout: ditolak sebelum pesanannya jadi (0 = tidak meminta harga khusus, ditolak skema)
    n = await db.sales_orders.count_documents({"customer_id": cus["id"]})
    isi = _isi(cus, brg["id"])
    isi["items"][0].update({"requested_price": harga, "special_price_reason": "uji checkout"})
    r = await klien.post("/api/sales-orders", headers=kepala_admin, json=isi)
    assert r.status_code == (400 if harga else 422), r.text
    assert await db.sales_orders.count_documents({"customer_id": cus["id"]}) == n
    # pengajuan untuk pesanan ini dan ubahannya; harga seterusnya pindah ke Harga per Pelanggan (A14, 28 Des 2026)
    r = await klien.post("/api/customer-prices", headers=kepala_admin, json={"customer_id": cus["id"], "product_id": brg["id"], "entity_id": KSC, "sell_price": harga})
    assert r.status_code == 400, r.text
    await db.price_approvals.insert_one({"id": uid("apv"), "customer_id": cus["id"], "product_id": brg["id"], "entity_id": KSC, "requested_price": 15_000.0, "normal_price": 20_000.0,
                                         "status": "draft", "attachments": [], "created_at": "2026-12-28"})
    aid = (await db.price_approvals.find_one({"customer_id": cus["id"], "status": "draft"}))["id"]
    r = await klien.patch(f"/api/price-approvals/{aid}", headers=kepala_admin,
                          json={"data": {"requested_price": harga}})
    assert (r.status_code, r.json().get("detail")) == (400, tolak), r.text
    # permintaan yang tersimpan sebelum aturan ini
    r = await nego(18_000.004)
    assert r.status_code == 200, r.text
    antre = (await db.sales_orders.find_one({"id": so}))["pending_approvals"]
    (p,) = [x for x in antre if x["type"] == "special_price"]
    assert p["requested_price"] == 18_000
    await db.sales_orders.update_one({"id": so, "pending_approvals.id": p["id"]},
                                     {"$set": {"pending_approvals.$.requested_price": harga}})
    r = await klien.post(f"/api/sales-orders/{so}/approvals/{p['id']}/decide", json={"decision": "approve"},
                         headers=await sesi("manager@kainnusantara.id"))
    assert (r.status_code, r.json().get("detail")) == (400, tolak), r.text
    d = await db.sales_orders.find_one({"id": so}, {"_id": 0})
    assert d["items"][0]["price"] == 20_000 and d["pending_approvals"][0]["status"] == "pending"


@pytest.mark.parametrize("menyala", [False, True], ids=["sakelar_mati", "sakelar_menyala"])
async def test_G1I_X118_U9_diskon_sampai_nol_ditolak(klien, db, kepala_admin, menyala):
    from services import amendment_service as amd
    cus, brg = await pelanggan(db, nama=f"Toko Harga {uid('u')[-5:]}"), await _barang(db, KSC, 20_000)
    r = await klien.post("/api/sales-orders", headers=kepala_admin, json=_isi(cus, brg["id"]))
    assert r.status_code == 200, r.text
    so = r.json()["id"]

    async def sakelar(nilai: bool) -> None:
        x = await klien.put("/api/config/values", headers=kepala_admin, json={"items": [
            {"key": k, "value": nilai, "scope_type": "entity", "scope_id": KSC, "reason": "uji harga akhir nol"}
            for k in ("sales.allow_item_discount", "sales.allow_order_discount")]})
        assert x.status_code == 200, x.text

    def baris(persen: float):
        return [{"product_id": brg["id"], "field": "discount_percent", "to": persen}]
    if menyala:
        await sakelar(True)
    try:
        for ubah, diskon in ((baris(100), None), ([], 100), (baris(99.99999), None), (baris(99.9), 99.99)):
            with pytest.raises(amd.AmendmentError) as e:
                await amd.preview("sales_order", so, ubah, "", diskon)
            assert str(e.value) == (f"Harga akhir {brg['nama']} menjadi Rp0. Barang tidak bisa dijual Rp0: "
                                    "kurangi diskonnya."), (ubah, diskon)
        r = await klien.post(f"/api/sales-orders/{so}/changes", headers=kepala_admin, json={
            "note": "uji diskon penuh", "lines": [{"product_id": brg["id"], "discount_percent": 100}]})
        assert r.status_code == 400 and "menjadi Rp0" in r.text, r.text
        assert await db.doc_amendments.count_documents({"doc_id": so}) == 0
        if menyala:
            assert (await amd.preview("sales_order", so, baris(50), "", None))["impact"]["delta"] < 0
    finally:
        if menyala:
            await sakelar(False)


@pytest.mark.parametrize("jalur", ["permintaan", "koreksi"])
async def test_G1I_X118_U10_usulan_lama_diskon_penuh_ditolak_saat_disetujui(klien, db, kepala_admin, jalur):
    """Usulan yang tersimpan sebelum aturan ini tidak lolos lewat persetujuan; baris yang memang Rp0 tidak menahan.
    G6-B: usul harga dari koreksi admin kini `permintaan_perubahan_service.ajukan`; koreksi (`propose`) yang disimpan
    sebelum satu pintu itu ikut diuji."""
    from services import amendment_service as amd
    from services import permintaan_perubahan_service as pps
    cus, brg = await pelanggan(db, nama=f"Toko Harga {uid('s')[-5:]}"), await _barang(db, KSC, 20_000)
    r = await klien.post("/api/sales-orders", headers=kepala_admin, json=_isi(cus, brg["id"]))
    assert r.status_code == 200, r.text
    so = r.json()["id"]
    aktor = {"id": "usr_uji_pengusul", "name": "Pengusul Uji", "role": "sales_admin"}
    pemutus = {"id": "usr_admin", "name": "Pemutus Uji", "role": "admin"}
    pesanan = await db.sales_orders.find_one({"id": so}, {"_id": 0})
    if jalur == "permintaan":
        d = await pps.ajukan(pesanan, {"lines": [{"product_id": brg["id"], "price": 10_000}], "note": "uji"}, aktor)
        lama = {"payload.permintaan.lines": [{"product_id": brg["id"], "discount_percent": 100}]}
    else:
        d = await amd.propose("sales_order", so, "price_correction", [
            {"product_id": brg["id"], "field": "price", "to": 10_000}], aktor, note="uji", wajib_setuju=True)
        lama = {}
    assert d["status"] == "pending_approval"
    await db.doc_amendments.update_one({"id": d["id"]}, {"$set": {**lama, "changes": [{**d["changes"][0],
        "field": "discount_percent", "from": 0, "to": 100}]}})
    with pytest.raises(amd.AmendmentError) as e:
        await amd.decide(d["id"], "approve", pemutus)
    assert "menjadi Rp0" in str(e.value)
    assert (await db.doc_amendments.find_one({"id": d["id"]}))["status"] == "pending_approval"
    kini = await db.sales_orders.find_one({"id": so}, {"_id": 0})
    assert (kini["items"], kini["grand_total"]) == (pesanan["items"], pesanan["grand_total"])
    await amd.decide(d["id"], "reject", pemutus)
    await db.sales_orders.update_one({"id": so}, {"$set": {"items.0.price": 0}})   # baris lama yang memang Rp0
    order = await db.sales_orders.find_one({"id": so}, {"_id": 0})
    from services.harga_pesanan import alasan_harga_akhir_nol
    assert alasan_harga_akhir_nol(order["items"], 0, [{**order["items"][0], "quantity": 5}], 0) == ""
    r = await pps.pratinjau(order, {"lines": [{"product_id": brg["id"], "quantity": 5}]}, aktor)
    assert r["after"]["grand_total"] == 0
