"""G1-H (tinjauan 1) — biaya barang mengikuti pemenang sample barang itu, bukan jalur bawaan artikelnya, dan ikut dihitung
ulang bila jalur yang dipakai berbeda dari jalur saat harganya dikunci.

Temuan peninjau: pemenang pemasok Rp40.000/yard pada artikel berjalur bawaan makloon tampil biaya Rp20.731 dan laba +20 %,
padahal rugi. Dunia uji: kain dasar Rp20.000/yard, 1 yard dasar → 1 yard jadi, kontrak umum pencelup Rp15.000/yard
(makloon tanpa kontrak warna = Rp35.000), kontrak pemenang makloon Rp9.000/yard (= Rp29.000), pemasok Rp40.000/yard."""
import pytest

from core_utils import now_iso
from pembantu_g1h import KSC, buat_dunia, pesanan, realisasi, tanpa_rujukan_roll, uid, warna

pytestmark = pytest.mark.anyio


async def _pemasok(db, d, *, harga=40000, dasar="yard", base="yard"):
    """Warna yang sample-nya dimenangkan pemasok barang jadi: produk + kontrak pembelian."""
    v, k = uid("v"), uid("ctr")
    contoh = await db.products.find_one({"id": d["contoh"]["v"]}, {"_id": 0})
    await db.products.insert_one({**contoh, "id": v, "sku": f"G1H-{v[-8:].upper()}", "name": f"Kain {v[-4:]}", "base_unit": base,
                                  "harga_pokok": 0, "price": 0})
    await db.supplier_contracts.insert_one({
        "id": k, "contract_number": f"KSC/SCT-{k[-6:]}", "contract_type": "purchase", "partner_kind": "supplier",
        "partner_id": d["sup"], "partner_name": "Pemasok Jadi", "product_id": v, "tariff_basis": dasar, "tariff_rate": harga,
        "status": "active", "entity_id": KSC, "created_at": now_iso()})
    return {"v": v, "k": k, "mitra": d["sup"], "tarif": harga, "jenis": "supplier"}


async def _dunia(db, bawaan):
    d = await buat_dunia(db, harga_bahan=20000)
    d["sup"] = uid("sup")
    await db.suppliers.insert_one({"id": d["sup"], "name": "Pemasok Jadi", "entity_id": KSC, "status": "active",
                                   "vendor_kind": "produk", "created_at": now_iso()})
    d["contoh"] = await warna(db, d)   # rute utama artikel lahir dari warna ini
    await db.supplier_contracts.insert_one({
        "id": uid("ctr"), "contract_number": "KSC/SCT-UMUM", "contract_type": "makloon", "partner_kind": "makloon",
        "partner_id": d["a"], "process_type": "celup", "product_id": "", "tariff_basis": "yard", "tariff_rate": 15000,
        "tariff_qty_source": "output", "status": "active", "entity_id": KSC, "created_at": now_iso()})
    await db.product_templates.update_one({"id": d["tpl"]}, {"$set": {"restock_source.mode": bawaan}})
    return d


@pytest.fixture(scope="module")
async def dunia(db, akun):
    await akun("manager")
    return {"makloon": await _dunia(db, "makloon"), "supplier": await _dunia(db, "supplier")}


async def _pesanan(db, d, menang, **kw):
    w = await _pemasok(db, d) if menang == "supplier" else {**await warna(db, d), "jenis": "makloon"}
    od = await pesanan(db, d, w, kunci=False, **kw)
    await db.md_samples.update_one({"id": od["sample_ids"][0]}, {"$set": {"decision.partner_kind": w["jenis"]}})
    return od, w


async def _jalur(klien, h, od, jalur):
    r = await klien.post(f"/api/special-orders/{od['id']}/fulfillment/{od['items'][0]['id']}/route", headers=h,
                         json={"route": jalur, "reason": "uji jalur"})
    assert r.status_code == 200, r.text


async def _harga(klien, h, od, **params):
    r = await klien.get(f"/api/special-orders/{od['id']}/pricing", headers=h, params=params)
    assert r.status_code == 200, r.text
    return r.json()


async def _kunci(klien, h, od, harga):
    r = await klien.post(f"/api/special-orders/{od['id']}/lock-price", headers=h, json={"unit_price": harga})
    assert r.status_code == 200, r.text


async def _so(db, od, w, harga):
    """Pesanan penjualan hasil konversi: baris memotret biaya dari harga terkunci, `unit_cost` dari harga pokok SKU."""
    pr = (await db.special_orders.find_one({"id": od["id"]}, {"_id": 0}))["pricing"]
    pokok = (await db.products.find_one({"id": w["v"]}, {"_id": 0})).get("harga_pokok") or 0
    so = uid("so")
    await db.sales_orders.insert_one({"id": so, "number": so, "entity_id": KSC, "status": "waiting_stock", "items": [
        {"product_id": w["v"], "quantity": 100, "unit": "yard", "base_quantity": 100, "price": harga, "line_total": harga * 100,
         "special_order_price": True, "cost_price": pr["cost_price"], "unit_cost": pokok}],
        "grand_total": harga * 100, "created_at": now_iso()})
    await db.special_orders.update_one({"id": od["id"]}, {"$set": {"linked_sales_order_id": so}})
    return so


#: (bawaan artikel, pemenang, jalur dipilih) → (jenis biaya, biaya per yard, lengkap)
BIAYA = {
    ("makloon", "supplier", None): ("kontrak", 40000, True),
    ("makloon", "supplier", "purchase"): ("kontrak", 40000, True),
    ("makloon", "supplier", "makloon"): ("makloon", 35000, True),
    ("makloon", "makloon", None): ("makloon", 29000, True),
    ("makloon", "makloon", "makloon"): ("makloon", 29000, True),
    ("makloon", "makloon", "purchase"): ("kontrak", 0, False),       # kontraknya ongkos jasa, bukan harga barang
    ("supplier", "supplier", None): ("kontrak", 40000, True),
    ("supplier", "supplier", "purchase"): ("kontrak", 40000, True),
    ("supplier", "supplier", "makloon"): ("makloon", 35000, True),
    ("supplier", "makloon", None): ("makloon", 29000, True),
    ("supplier", "makloon", "makloon"): ("makloon", 29000, True),
    ("supplier", "makloon", "purchase"): ("kontrak", 0, False),
}


def _cek(p, harap):
    assert (p["cost_kind"], p["cost_price"], not p["cost_incomplete"]) == harap, (p["cost_kind"], p["cost_price"], p.get("cost_note"))
    assert bool(p["cost_note"]) is not harap[2]
    if harap[2]:
        assert p["margin_actual_pct"] == pytest.approx((p["final_unit_price"] / harap[1] - 1) * 100, abs=0.01)
        assert p["loss"] is (p["final_unit_price"] < harap[1])
    else:
        assert p["margin_actual_pct"] is None


@pytest.mark.parametrize("bawaan,menang,jalur", list(BIAYA))
async def test_biaya_mengikuti_pemenang_dan_jalur_sebelum_kunci(klien, kepala_admin, db, dunia, bawaan, menang, jalur):
    od, w = await _pesanan(db, dunia[bawaan], menang)
    if jalur:
        await _jalur(klien, kepala_admin, od, jalur)
    harap = BIAYA[(bawaan, menang, jalur)]
    _cek(await _harga(klien, kepala_admin, od, unit_price=38000), harap)
    await _kunci(klien, kepala_admin, od, 38000)
    _cek((await db.special_orders.find_one({"id": od["id"]}, {"_id": 0}))["pricing"], harap)
    pokok = (await db.products.find_one({"id": w["v"]}, {"_id": 0})).get("harga_pokok") or 0
    assert pokok == (harap[1] if harap[2] else 0)


@pytest.mark.parametrize("bawaan", ["makloon", "supplier"])
@pytest.mark.parametrize("menang", ["supplier", "makloon"])
@pytest.mark.parametrize("jalur", ["purchase", "makloon"])
async def test_jalur_dipilih_sesudah_kunci(klien, kepala_admin, db, dunia, bawaan, menang, jalur):
    """Biaya, laba, harga pokok SKU, dan baris pesanan penjualan ikut jalurnya; harga jual tetap; rugi diberitahukan."""
    od, w = await _pesanan(db, dunia[bawaan], menang)
    await _kunci(klien, kepala_admin, od, 38000)
    so = await _so(db, od, w, 38000)
    awal, harap = BIAYA[(bawaan, menang, None)], BIAYA[(bawaan, menang, jalur)]
    await db.notifications.delete_many({"ref": {"$regex": od["id"]}})
    await _jalur(klien, kepala_admin, od, jalur)
    kini = await db.special_orders.find_one({"id": od["id"]}, {"_id": 0})
    p = kini["pricing"]
    _cek(p, harap)
    assert (p["final_unit_price"], p["total"], kini["total_amount"]) == (38000, 3800000, 3800000)   # harga jual tetap
    baris = (await db.sales_orders.find_one({"id": so}, {"_id": 0}))["items"][0]
    assert (baris["price"], baris["cost_price"]) == (38000, harap[1])
    pokok = (await db.products.find_one({"id": w["v"]}, {"_id": 0})).get("harga_pokok") or 0
    assert pokok == (harap[1] if harap[2] else awal[1]) == baris["unit_cost"]
    berubah = harap[0] != awal[0]
    assert any("dihitung ulang" in (h.get("note") or "") for h in kini["status_history"]) is berubah
    rugi = await db.notifications.count_documents({"ref": {"$regex": od["id"]}, "type": "special_order_price_loss"})
    assert bool(rugi) is (berubah and harap[2] and harap[1] > 38000)


async def test_kembali_ke_jalur_semula_memakai_biaya_saat_dikunci(klien, kepala_admin, db, dunia):
    od, w = await _pesanan(db, dunia["makloon"], "supplier")
    await _jalur(klien, kepala_admin, od, "makloon")
    await _kunci(klien, kepala_admin, od, 38000)   # biaya 35.000: untung
    for jalur, biaya in (("purchase", 40000), ("makloon", 35000)):
        await _jalur(klien, kepala_admin, od, jalur)
        p = await _harga(klien, kepala_admin, od)
        assert (p["cost_price"], p["loss"], p["final_unit_price"]) == (biaya, biaya > 38000, 38000)
        assert (await db.products.find_one({"id": w["v"]}, {"_id": 0}))["harga_pokok"] == biaya
    n = await db.notifications.find({"ref": {"$regex": od["id"]}}, {"_id": 0}).to_list(20)
    assert n and all("Dikunci" not in x["body"] and "alur" in x["body"] for x in n)   # sebabnya ganti jalur, bukan kunci harga


async def test_dua_barang_hanya_barang_yang_jalurnya_berubah(klien, kepala_admin, db, dunia):
    d = dunia["makloon"]
    w1, w2 = await _pemasok(db, d), await _pemasok(db, d, harga=39000)
    i1, i2 = uid("soi"), uid("soi")
    od = await pesanan(db, d, w1, kunci=False, extra={"items": [
        {"id": i, "line_no": n, "description": f"Barang {n}", "quantity": 100, "unit": "yard", "status": "active",
         "source_type": "new_design"} for n, i in ((1, i1), (2, i2))]})
    contoh = await db.md_samples.find_one({"id": od["sample_ids"][0]}, {"_id": 0})
    await db.md_samples.delete_one({"id": contoh["id"]})
    for i, w in ((i1, w1), (i2, w2)):
        await db.md_samples.insert_one({**contoh, "id": uid("smp"), "special_order_item_id": i, "decision": {
            **contoh["decision"], "partner_kind": "supplier", "price": w["tarif"], "contract_id": w["k"], "product_id": w["v"]}})
    r = await klien.post(f"/api/special-orders/{od['id']}/lock-price", headers=kepala_admin, json={"item_prices": {i1: 38000, i2: 38000}})
    assert r.status_code == 200, r.text
    assert [x["cost_price"] for x in r.json()["pricing"]["items"]] == [40000, 39000]
    r = await klien.post(f"/api/special-orders/{od['id']}/fulfillment/{i2}/route", headers=kepala_admin,
                         json={"route": "makloon", "reason": "uji"})
    assert r.status_code == 200, r.text
    satu, dua = (await db.special_orders.find_one({"id": od["id"]}, {"_id": 0}))["pricing"]["items"]
    assert (satu["cost_price"], satu["loss"], dua["cost_price"], dua["loss"]) == (40000, True, 35000, False)
    assert (satu["total"], dua["total"]) == (3800000, 3800000)


async def test_realisasi_tanpa_memilih_jalur_mengikuti_pemenang(klien, kepala_admin, db, dunia, monkeypatch):
    """Artikel bawaan makloon, pemenangnya pemasok: tombol realisasi membuat PO ke pemenang dengan harga kontraknya."""
    tanpa_rujukan_roll(monkeypatch)
    d = dunia["makloon"]
    od, w = await _pesanan(db, d, "supplier")
    await _kunci(klien, kepala_admin, od, 50000)
    f = (await klien.get(f"/api/special-orders/{od['id']}/fulfillment", headers=kepala_admin)).json()["items"][0]
    assert (f["effective_route"], f["source_mode"], f["route_from"]) == ("purchase", "makloon", "pemenang")
    r = await realisasi(klien, kepala_admin, od, d)
    assert r.status_code == 200, r.text
    po = await db.purchase_orders.find_one({"special_order_id": od["id"]}, {"_id": 0})
    assert (po["supplier_id"], po["items"][0]["price"], po["total_amount"]) == (d["sup"], 40000, 4000000)
    assert await db.makloon_orders.count_documents({"special_order_id": od["id"]}) == 0
    st = (await db.special_orders.find_one({"id": od["id"]}, {"_id": 0}))["fulfillment"][od["items"][0]["id"]]
    assert st["route"] == "purchase" and "pemenang" in st["reason"].lower()


async def test_memilih_jalur_lain_dari_pemenang_butuh_alasan(klien, kepala_admin, db, dunia):
    od, _w = await _pesanan(db, dunia["makloon"], "supplier")
    url = f"/api/special-orders/{od['id']}/fulfillment/{od['items'][0]['id']}/route"
    r = await klien.post(url, headers=kepala_admin, json={"route": "makloon", "reason": ""})
    assert r.status_code == 400 and "pemenang" in r.json()["detail"].lower(), r.text
    r = await klien.post(url, headers=kepala_admin, json={"route": "purchase", "reason": ""})
    assert r.status_code == 200 and r.json()["state"]["deviation"] is False, r.text


async def test_beli_dari_pemenang_makloon_dijelaskan(klien, kepala_admin, db, dunia):
    """Pemenangnya mitra makloon, jalurnya beli: tidak ada pemasok maupun harga beli — disebut, bukan ditebak Rp9.000."""
    od, _w = await _pesanan(db, dunia["makloon"], "makloon")
    await _jalur(klien, kepala_admin, od, "purchase")
    await _kunci(klien, kepala_admin, od, 38000)
    f = (await klien.get(f"/api/special-orders/{od['id']}/fulfillment", headers=kepala_admin)).json()["items"][0]
    assert any("makloon" in b and "pemasok" in b for b in f["blockers"]), f["blockers"]


async def test_keputusan_lama_tanpa_jenis_mitra_dibaca_dari_kontraknya(klien, kepala_admin, db, dunia):
    od, _w = await _pesanan(db, dunia["makloon"], "supplier")
    await db.md_samples.update_one({"id": od["sample_ids"][0]}, {"$unset": {"decision.partner_kind": ""}})
    p = await _harga(klien, kepala_admin, od, unit_price=50000)
    assert (p["cost_kind"], p["cost_price"]) == ("kontrak", 40000)


async def test_harga_po_sama_persis_dengan_kontrak_bila_satuannya_sama(klien, kepala_admin, db, dunia, monkeypatch):
    """Rp45.250/kg untuk pesanan ber-kg pada barang ber-yard: dulu bolak-balik lewat yard jadi Rp45.250,02."""
    from services import special_order_fulfillment as ful
    tanpa_rujukan_roll(monkeypatch)
    d = dunia["makloon"]
    w = await _pemasok(db, d, harga=45250, dasar="kg")
    od = await pesanan(db, d, w, qty=40, unit="kg", kunci=False)
    await db.md_samples.update_one({"id": od["sample_ids"][0]}, {"$set": {"decision.partner_kind": "supplier"}})
    n = (await ful.needs(od))[0]
    assert await ful._cost_in_unit({**n, "route": "purchase"}, "kg", KSC) == 45250   # noqa: SLF001
    await _kunci(klien, kepala_admin, od, 90000)
    r = await realisasi(klien, kepala_admin, od, d)
    assert r.status_code == 200, r.text
    po = await db.purchase_orders.find_one({"special_order_id": od["id"]}, {"_id": 0})
    assert (po["items"][0]["unit"], po["items"][0]["price"], po["total_amount"]) == ("kg", 45250, 1810000)


async def test_satuan_tanpa_konversi_ditandai_belum_lengkap(klien, kepala_admin, db, dunia):
    """Pesanan 5 roll tanpa aturan "1 roll = … yard": dulu dihitung 5 yard dan biayanya dianggap lengkap."""
    d = dunia["makloon"]
    for menang in ("makloon", "supplier"):
        od, _w = await _pesanan(db, d, menang, qty=5, unit="roll")
        p = await _harga(klien, kepala_admin, od, unit_price=2000000)
        if menang == "makloon":
            assert p["cost_incomplete"] is True and "roll" in p["cost_note"] and p["margin_actual_pct"] is None
        r = await klien.post(f"/api/special-orders/{od['id']}/lock-price", headers=kepala_admin, json={"unit_price": 2000000})
        assert r.status_code == 400 and "roll" in r.json()["detail"], r.text


async def test_kontrak_per_roll_tanpa_konversi_ditandai(klien, kepala_admin, db, dunia):
    d = dunia["makloon"]
    w = await _pemasok(db, d, harga=2000000, dasar="roll")
    od = await pesanan(db, d, w, kunci=False)
    await db.md_samples.update_one({"id": od["sample_ids"][0]}, {"$set": {"decision.partner_kind": "supplier"}})
    p = await _harga(klien, kepala_admin, od, unit_price=50000)
    assert p["cost_incomplete"] is True and "roll" in p["cost_note"] and p["cost_price"] == 0 and p["loss"] is False
