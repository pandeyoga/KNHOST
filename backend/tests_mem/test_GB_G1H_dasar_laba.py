"""G1-H (X1-04) — dasar laba pesanan khusus jalur makloon = bahan + jasa dari rencana makloon, per satuan dasar.

Dulu "harga kontrak" (ongkos celup saja) dibaca sebagai biaya barang: margin tampil 177 % padahal rugi, dan tarif borongan
Rp2.000.000/lot dibaca Rp2.000.000 per yard. Dunia uji: 1 yard bahan → 1 yard jadi, bahan Rp20.000/yard."""
import pytest

from pembantu_g1h import KSC, buat_dunia, pesanan, warna

pytestmark = pytest.mark.anyio
BAHAN = 20000


@pytest.fixture(scope="module")
async def d(db):
    d = await buat_dunia(db, harga_bahan=BAHAN)
    d["hijau"] = await warna(db, d)
    d["lot"] = await warna(db, d, tarif=2000000, dasar="lot")
    d["meter"] = await warna(db, d, dasar="meter")
    return d


async def _harga(klien, h, od, **params):
    r = await klien.get(f"/api/special-orders/{od['id']}/pricing", headers=h, params=params)
    assert r.status_code == 200, r.text
    return r.json()


def _dua_barang(d, w1, w2):
    """Pesanan dua barang (harga per barang): barang kedua = warna `w2` dengan sample-nya sendiri."""
    return {"items": [{"id": f"i1_{w1['v']}", "line_no": 1, "description": "Satu", "quantity": 100, "unit": "yard",
                       "status": "active", "source_type": "new_design"},
                      {"id": f"i2_{w2['v']}", "line_no": 2, "description": "Dua", "quantity": 50, "unit": "yard",
                       "status": "active", "source_type": "new_design"}]}


async def _sample(db, od, item_id, w):
    dasar = await db.md_samples.find_one({"id": od["sample_ids"][0]}, {"_id": 0})
    await db.md_samples.insert_one({**dasar, "id": f"smp_{item_id}", "special_order_item_id": item_id, "decision": {
        **dasar["decision"], "supplier_id": w["mitra"], "price": w["tarif"], "contract_id": w["k"], "product_id": w["v"]}})


async def test_satu_barang_bahan_tambah_jasa(klien, kepala_admin, db, d):
    od = await pesanan(db, d, d["hijau"], kunci=False)
    p = await _harga(klien, kepala_admin, od, unit_price=25000)
    assert (p["cost_price"], p["material_cost_unit"], p["service_cost_unit"]) == (29000, 20000, 9000)
    assert p["loss"] is True and p["margin_actual_pct"] == pytest.approx(-13.79, abs=0.01) and not p["cost_incomplete"]
    p = await _harga(klien, kepala_admin, od, margin_pct=10)
    assert p["basis"] == "cost_margin" and p["final_unit_price"] == 31900   # usulan = (bahan + jasa) × 1,1


async def test_borongan_dibagi_jumlah_pesanan(klien, kepala_admin, db, d):
    from services import special_order_fulfillment as ful
    od = await pesanan(db, d, d["lot"], kunci=False)
    p = await _harga(klien, kepala_admin, od, unit_price=50000)
    assert (p["cost_price"], p["service_cost_unit"], p["loss"]) == (40000, 20000, False)
    assert p["margin_actual_pct"] == 25
    pr = await ful.ensure_pr(od, (await ful.needs(od))[0], "makloon", {"name": "Uji"}, d["wh"])
    assert pr["items"][0]["est_price"] == 40000 and pr["total_est_amount"] == 4000000   # dulu Rp200.000.000


async def test_tarif_per_meter_dan_pesanan_meter(klien, kepala_admin, db, d):
    """Tarif Rp9.000/meter = Rp8.229,60/yard; pesanan 100 meter = 109,36 yard; estimasi permintaan per meter."""
    from services import special_order_fulfillment as ful
    od = await pesanan(db, d, d["meter"], unit="meter", kunci=False)
    p = await _harga(klien, kepala_admin, od, unit_price=40000)
    assert p["service_cost_unit"] == pytest.approx(8229.6, abs=1) and p["cost_price"] == pytest.approx(28229.6, abs=3)
    pr = await ful.ensure_pr(od, (await ful.needs(od))[0], "makloon", {"name": "Uji"}, d["wh"])
    assert pr["items"][0]["est_price"] == pytest.approx(28229.6 / 0.9144, abs=5)


async def test_permintaan_dari_tombol_pesanan_per_satuan_pesanan(klien, kepala_admin, db, d):
    """Biaya terkunci per yard; permintaan 100 meter memakai harga per meter, bukan angka per yard."""
    od = await pesanan(db, d, d["lot"], unit="meter")
    r = await klien.post(f"/api/special-orders/{od['id']}/create-pr", headers=kepala_admin, json={"warehouse_id": d["wh"]})
    assert r.status_code == 200, r.text
    baris = (await db.purchase_requisitions.find_one({"source_ref_id": od["id"]}, {"_id": 0}))["items"][0]
    per_yard = BAHAN + 2000000 / 109.36
    assert baris["est_price"] == pytest.approx(per_yard * 1.0936, rel=0.001)
    assert baris["subtotal"] == pytest.approx(BAHAN * 109.36 + 2000000, rel=0.001)


async def test_harga_ditulis_per_satuan_pesanan(klien, kepala_admin, db, d, monkeypatch):
    """Harga jual Rp25.000/yard untuk pesanan bermeter = Rp27.340,33/meter: riwayat dan Meja Admin Sales menulis satuan yang cocok."""
    from services import special_order_phase2 as p2
    od = await pesanan(db, d, d["lot"], unit="meter", kunci=False)
    r = await klien.get(f"/api/special-orders/{od['id']}/pricing", headers=kepala_admin)
    assert r.status_code == 200, r.text
    assert (r.json()["unit"], r.json()["base_unit"]) == ("meter", "yard")   # biaya ditulis /yard, harga jual /meter
    baris = {**od, "pricing_preview": {"cost_price": 20000, "final_unit_price": 25000, "unit": "meter", "unit_factor": 1.0936, "cost_kind": "makloon"}}

    async def _desk_rows(_scope):
        return {"acc_pelanggan": [], "kunci_harga": [baris], "siap_kirim": []}
    monkeypatch.setattr(p2, "desk_rows", _desk_rows)
    desk = (await klien.get("/api/sales-admin/desk", headers=kepala_admin)).json()
    teks = next(q for q in desk["queues"] if q["id"] == "od_kunci_harga")["rows"][0]["subtitle"]
    assert teks == "biaya Rp 21,872 → final Rp 27,340/meter"
    r = await klien.post(f"/api/special-orders/{od['id']}/lock-price", headers=kepala_admin, json={"unit_price": 60000})
    assert r.status_code == 200, r.text
    kini = await db.special_orders.find_one({"id": od["id"]}, {"_id": 0})
    per_meter = kini["pricing"]["price_per_unit"]
    assert per_meter == pytest.approx(kini["pricing"]["final_unit_price"] * 1.0936, rel=0.001)
    from core_utils import rupiah
    assert f"{rupiah(per_meter)}/meter" in kini["status_history"][-1]["note"]
    for _ in ("baru", "terkunci sebelum satuan dasarnya disimpan"):
        terkunci = (await klien.get(f"/api/special-orders/{od['id']}/pricing", headers=kepala_admin)).json()
        assert terkunci["locked"] is True and terkunci["base_unit"] == "yard"
        await db.special_orders.update_one({"id": od["id"]}, {"$unset": {"pricing.base_unit": ""}})


async def test_kunci_harga_dua_barang_menyimpan_biaya_dan_harga_pokok(klien, kepala_admin, db, d):
    a, b = await warna(db, d), await warna(db, d, tarif=1000000, dasar="lot")
    od = await pesanan(db, d, a, kunci=False, extra=_dua_barang(d, a, b))
    for it, w in zip(od["items"], (a, b)):
        await _sample(db, od, it["id"], w)
    r = await klien.post(f"/api/special-orders/{od['id']}/lock-price", headers=kepala_admin, json={
        "margin_pct": 30, "item_prices": {od["items"][0]["id"]: 25000, od["items"][1]["id"]: 45000}})
    assert r.status_code == 200, r.text
    satu, dua = r.json()["pricing"]["items"]
    assert (satu["cost_price"], satu["loss"]) == (29000, True) and (dua["cost_price"], dua["loss"]) == (40000, False)
    assert (dua["material_cost_unit"], dua["service_cost_unit"]) == (20000, 20000)
    assert (await db.products.find_one({"id": b["v"]}, {"_id": 0}))["harga_pokok"] == 40000
    n = await db.notifications.find_one({"ref": f"odloss:{od['id']}"}, {"_id": 0})
    if n:
        assert "biaya" in n["body"] and "kontrak" not in n["body"]


async def test_biaya_bahan_belum_diketahui_tidak_menampilkan_untung(klien, kepala_admin, db):
    """Harga pokok bahan kosong → laba kosong + keterangan, tanpa usulan harga; harga isian PIC tetap bisa dikunci."""
    d = await buat_dunia(db, harga_bahan=0)
    w = await warna(db, d)
    od = await pesanan(db, d, w, kunci=False)
    p = await _harga(klien, kepala_admin, od)
    assert p["cost_incomplete"] is True and "harga pokok" in p["cost_note"].lower()
    assert p["margin_actual_pct"] is None and p["comparator_unit_price"] == 0 and p["final_unit_price"] == 0
    r = await klien.post(f"/api/special-orders/{od['id']}/lock-price", headers=kepala_admin, json={})
    assert r.status_code == 400 and "harga" in r.json()["detail"].lower(), r.text
    p = await _harga(klien, kepala_admin, od, unit_price=8000)
    assert p["loss"] is True   # di bawah jasanya saja sudah pasti rugi
    r = await klien.post(f"/api/special-orders/{od['id']}/lock-price", headers=kepala_admin, json={"unit_price": 25000})
    assert r.status_code == 200, r.text
    assert not (await db.products.find_one({"id": w["v"]}, {"_id": 0})).get("harga_pokok")   # biaya separuh tidak jadi harga pokok


async def test_kontrak_pembelian_per_meter_dibaca_per_yard(klien, kepala_admin, db, d):
    w = await warna(db, d)
    await db.product_templates.update_one({"id": d["tpl"]}, {"$set": {"restock_source.mode": "supplier"}})
    try:
        await db.supplier_contracts.update_one({"id": w["k"]}, {"$set": {"contract_type": "purchase", "tariff_basis": "meter",
                                                                       "tariff_rate": 30000}})
        od = await pesanan(db, d, {**w, "tarif": 30000}, kunci=False)
        await db.md_samples.update_one({"id": od["sample_ids"][0]}, {"$set": {"decision.partner_kind": "supplier"}})
        p = await _harga(klien, kepala_admin, od, unit_price=40000)
        assert p["cost_price"] == pytest.approx(30000 * 0.9144, abs=1) and p["material_cost_unit"] is None
    finally:
        await db.product_templates.update_one({"id": d["tpl"]}, {"$set": {"restock_source.mode": "makloon"}})


async def test_rincian_biaya_tertutup_tanpa_izin():
    from services.od_pricing_service import redact_od
    bersih = redact_od({"pricing": {"cost_price": 1, "material_cost_unit": 1, "service_cost_unit": 1, "cost_note": "x",
                                    "cost_incomplete": True, "cost_kind": "makloon", "total": 5}})
    assert bersih == {"pricing": {"total": 5}}
