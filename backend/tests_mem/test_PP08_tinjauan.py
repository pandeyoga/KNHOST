"""Tinjauan PP-08 dan PP-10: gabung SKU, jumlah minimum di semua pembaca harga, syarat toko yang berubah sejak dilihat, dan dua orang yang mengganti
harga semua PT bersamaan. Yang dibandingkan harga hasil akhir dari pintunya, bukan isi koleksinya."""
from __future__ import annotations

import asyncio

import pytest

from pembantu_bsk import produk, roll, uid
from test_PP08_harga_jual import HARI, KANDA, KSC, _tgl, dunia  # noqa: F401 — fixture

pytestmark = pytest.mark.anyio


# ─── 1. Gabung SKU ───────────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("asal,tujuan", [("khusus", "toko"), ("toko", "khusus"), ("khusus", "khusus"), ("toko", "toko")])
async def test_gabung_sku_memakai_harga_di_sku_pengganti(dunia, db, klien, asal, tujuan):  # noqa: F811
    from core_utils import now_iso
    from services import master_cleanup_service as mcs
    baru = await produk(db, "Kain Pengganti")
    await db.products.update_one({"id": baru}, {"$set": {"price": 50_000.0, "status": "active", "lifecycle": "produksi"}})
    await roll(db, KSC, length=500.0, product_id=baru)
    dasar = {"entity_id": KSC, "customer_id": dunia.cus["id"], "status": "active", "valid_from": f"{HARI}T00:00:00+00:00", "valid_until": "", "created_at": now_iso()}
    for pid, cara, harga in ((dunia.barang, asal, 18_000.0), (baru, tujuan, 45_000.0)):
        if cara == "toko":
            await db.customer_prices.insert_one({**dasar, "id": uid("cpr"), "product_id": pid, "sell_price": harga})
        else:
            d = await dunia.khusus(harga)
            await db.price_approvals.update_one({"id": d["id"]}, {"$set": {"product_id": pid}})

    async def harga_dipesan():
        r = await klien.post("/api/sales-orders", headers=dunia.h, json={**dunia.isi(), "items": [{"product_id": baru, "quantity": 5, "unit": "yard"}]})
        assert r.status_code == 200, r.text
        return r.json()["items"][0]["price"]
    assert await harga_dipesan() == 45_000
    p = await db.products.find_one({"id": baru}, {"_id": 0})
    salinan = await mcs._salin_harga(dunia.barang, p, "mcb_uji", harga_pt=False)
    assert await harga_dipesan() == 45_000, f"{asal} di SKU asal tidak mengalahkan {tujuan} di SKU pengganti"
    await mcs._hapus_salinan(salinan, "mcb_uji")
    assert await harga_dipesan() == 45_000


# ─── 2 dan 5. Satu hitungan: jumlah minimum, satuan, dan pembulatan ──────────────────────────────────────────────────
async def test_harga_jual_bs_melihat_jumlahnya(dunia, db, klien):  # noqa: F811
    bs = await produk(db, "Kain BS", grade="BS")
    await db.products.update_one({"id": bs}, {"$set": {"price": 5_000.0, "status": "active", "lifecycle": "produksi"}})
    await db.customer_grade_rules.insert_one({"id": uid("cgr"), "customer_id": dunia.cus["id"], "accept_bs": True})
    d = await dunia.khusus(3_000, minimum=100)
    await db.price_approvals.update_one({"id": d["id"]}, {"$set": {"product_id": bs}})
    for panjang, harga in ((20.0, 5_000), (120.0, 3_000)):
        r1 = await roll(db, KSC, grade="BS", length=panjang, product_id=bs)
        h = (await klien.get("/api/bs/harga", headers=dunia.h, params={"customer_id": dunia.cus["id"], "product_ids": bs, "jumlah": panjang, "satuan": "yard", "entity_id": KSC})).json()
        assert h["harga"][bs]["harga"] == harga, (panjang, h)
        r = await klien.post("/api/sales-orders", headers=dunia.h, json={**dunia.isi(), "quality_class": "bs", "items": [{
            "product_id": bs, "quantity": panjang, "unit": "yard", "purchase_mode": "roll", "roll_lines": [{"roll_id": r1["id"], "take_qty": 0}], "rounding_choice": "exact_whole",
            "target_quantity": panjang, "harga_dilihat": h["harga"][bs]["harga"]}]})
        assert r.status_code == 200 and r.json()["items"][0]["price"] == harga, r.text
    h = (await klien.get("/api/bs/harga", headers=dunia.h, params={"customer_id": dunia.cus["id"], "product_ids": bs, "entity_id": KSC})).json()
    assert h["harga"][bs]["harga"] == 5_000, "tanpa jumlah: yang bersyarat tidak dijanjikan"


@pytest.mark.parametrize("qty,unit", [(10, "yard"), (99, "yard"), (100, "yard"), (91, "meter"), (92, "meter"), (7, "meter")])
async def test_harga_keranjang_sama_dengan_harga_pesanan(dunia, klien, qty, unit):  # noqa: F811
    await dunia.toko(39_999)
    await dunia.khusus(35_001, minimum=100)
    q = (await klien.get("/api/customer-prices/quote", headers=dunia.h, params={
        "customer_id": dunia.cus["id"], "product_ids": dunia.barang, "entity_id": KSC, "quantities": qty, "units": unit})).json()["prices"][dunia.barang]
    r = await dunia.pesan(qty, unit, harga_dilihat=q["harga_satuan"])
    assert r.status_code == 200, r.text
    b = r.json()["items"][0]
    assert b["price"] == q["harga_satuan"] and (b["price_source"] == "special_approval") is (q["source"] == "special_approval"), (b, q)
    assert (q["source"] == "special_approval") or q["khusus_menunggu"] == {"harga": 35_001, "min_quantity": 100}, "yang belum cukup jumlahnya disebut"


async def test_beda_yang_tidak_terlihat_tidak_ditanyakan(dunia):  # noqa: F811
    """Rp 43.745 di layar dan Rp 43.745 di server, beda satu sen dari pembulatan faktornya."""
    r = await dunia.pesan(10, "meter")
    harga = r.json()["items"][0]["price"]
    assert (await dunia.pesan(10, "meter", harga_dilihat=round(harga + 0.01, 2))).status_code == 200
    r = await dunia.pesan(10, "meter", harga_dilihat=harga + 5)
    assert r.status_code == 409
    h = r.json()["detail"]["items"][0]
    from core_utils import rupiah
    assert rupiah(h["lama"]) != rupiah(h["baru"])


# ─── 4. Syarat toko berubah sejak dilihat ────────────────────────────────────────────────────────────────────────────
async def test_termin_dan_ppn_yang_berubah_ditanyakan_sekali(dunia, db):  # noqa: F811
    await db.business_entities.update_one({"id": KSC}, {"$set": {"default_tax_mode": "ppn"}})
    cid = dunia.cus["id"]
    await db.customers.update_one({"id": cid}, {"$set": {"payment_profile": {"allowed_methods": ["tempo"], "default_method": "tempo", "term_days": 14},
                                                         "tax_profile": {"tanpa_ppn": True, "tanpa_ppn_alasan": "kawasan berikat"}}})
    lihat = {"payment_term_code": "NET14", "tanpa_ppn": True}

    async def pesan(dilihat, **lain):
        isi = {**dunia.isi(harga_dilihat=lain.pop("harga", 40_000)), **({"syarat_dilihat": dilihat} if dilihat else {}), **lain}
        return await dunia.klien_pesan(isi)
    r = await pesan(lihat)
    assert r.status_code == 200 and (r.json()["payment_term_code"], r.json()["grand_total"]) == ("NET14", 400_000), r.text
    # kartu tokonya diubah selagi pesanannya antre
    await db.customers.update_one({"id": cid}, {"$set": {"payment_profile.default_method": "tunai", "payment_profile.allowed_methods": ["tunai"], "tax_profile": {}}})
    n = await db.sales_orders.count_documents({"customer_id": cid})
    r = await pesan(lihat)
    d = r.json()["detail"]
    assert r.status_code == 409 and d["code"] == "SYARAT_BERUBAH" and d["syarat"]["payment_term_code"] == "CASH" and d["syarat"]["tanpa_ppn"] is False, r.text
    assert "termin" in d["message"].lower() and "PPN" in d["message"] and await db.sales_orders.count_documents({"customer_id": cid}) == n
    # harga dan syarat berubah bersamaan: satu pertanyaan yang memuat keduanya
    await dunia.toko(42_000)
    r = await pesan(lihat)
    d = r.json()["detail"]
    assert r.status_code == 409 and d["code"] == "HARGA_BERUBAH" and d["items"][0]["baru"] == 42_000 and d["syarat"]["payment_term_code"] == "CASH", r.text
    r = await pesan({"payment_term_code": "CASH", "tanpa_ppn": False}, harga=42_000)
    assert r.status_code == 200 and r.json()["payment_term_code"] == "CASH" and r.json()["ppn_amount"] > 0, r.text
    # pilihan orangnya sendiri bukan perubahan, dan antrean lama tanpa penanda tetap jalan
    assert (await pesan({"payment_term_code": "NET30", "tanpa_ppn": False}, harga=42_000, payment_term_code="NET30")).status_code == 200
    assert (await pesan(None, harga=42_000)).status_code == 200


# ─── 6. Dua orang, semua PT atau impor ───────────────────────────────────────────────────────────────────────────────
async def _tiap_pt(klien, h, pid):
    d = (await klien.get("/api/pricelist/tiap-pt", headers=h, params={"product_id": pid})).json()
    return {x["entity_id"]: x["price"] for x in d["pt"]}, {"sell_price": next(x["price"] for x in d["pt"] if x["entity_id"] == KSC),
                                                           "penanda": {x["entity_id"]: x["penanda"] for x in d["pt"]}}, d["global_price"]


async def test_dua_orang_semua_pt_yang_kalah_diberi_tahu(dunia, klien):  # noqa: F811
    _, dilihat, _ = await _tiap_pt(klien, dunia.h, dunia.barang)
    a, b = await asyncio.gather(dunia.pt(47_000, semua_pt=True, dilihat=dilihat), dunia.pt(48_000, semua_pt=True, dilihat=dilihat))
    assert sorted((a.status_code, b.status_code)) == [200, 409], (a.text, b.text)
    kalah, menang = (a, 48_000) if a.status_code == 409 else (b, 47_000)
    assert kalah.json()["detail"]["code"] == "ISIAN_USANG" and kalah.json()["detail"]["terkini"]["sell_price"] == menang, kalah.text
    kini, baru, umum = await _tiap_pt(klien, dunia.h, dunia.barang)
    assert set(kini.values()) == {menang} and umum == menang and kalah.json()["detail"]["terkini"]["penanda"] == baru["penanda"], "tidak ada yang tertulis separuh"
    # diulang sesudah terputus (PT yang sudah berharga sama) bukan bentrok
    r = await dunia.pt(menang, semua_pt=True, dilihat=dilihat)
    assert r.status_code == 200 and r.json()["berubah"] == [], r.text
    # sesudah melihat yang terbaru, simpanannya diterima
    assert (await dunia.pt(49_000, semua_pt=True, dilihat=kalah.json()["detail"]["terkini"])).status_code == 200


@pytest.mark.parametrize("terjadwal", [False, True])
async def test_semua_pt_melihat_perubahan_di_pt_lain(dunia, klien, terjadwal):  # noqa: F811
    lama, dilihat, _ = await _tiap_pt(klien, dunia.h, dunia.barang)
    besok = {"valid_from": _tgl(3)} if terjadwal else {}
    assert (await dunia.pt(52_000, entity_id=KANDA, **besok)).status_code == 200
    r = await dunia.pt(47_000, semua_pt=True, dilihat=dilihat, **besok)
    assert r.status_code == 409 and "Kanda" in r.json()["detail"]["message"] and r.json()["detail"]["terkini"][f"harga_{KANDA}"] == 52_000, r.text
    assert ("mulai" in r.json()["detail"]["message"]) is terjadwal
    assert (await _tiap_pt(klien, dunia.h, dunia.barang))[0] == {**lama, **({} if terjadwal else {KANDA: 52_000})}
    # harga satu PT memakai giliran dan penanda yang sama
    assert (await dunia.pt(53_000, entity_id=KANDA, dilihat=dilihat, **besok)).status_code == 409


async def test_dua_impor_bersamaan_yang_kalah_diberi_tahu(dunia):  # noqa: F811
    pra = [(await dunia.impor_pt(h, pratinjau=True)).json() for h in (45_000, 46_000)]
    a, b = await asyncio.gather(*(dunia.impor_pt(h, dilihat=p["dilihat"]) for h, p in zip((45_000, 46_000), pra)))
    a, b = a.json(), b.json()
    assert a["applied"] + b["applied"] == 1, (a, b)
    kalah, menang = (a, 46_000) if a["applied"] == 0 else (b, 45_000)
    assert "diganti" in kalah["errors"][0] and await dunia.harga_pesanan() == menang, kalah
    assert "dilihat" not in kalah


# ─── 7. Harga bertanggal akhir ───────────────────────────────────────────────────────────────────────────────────────
async def test_harga_sesudah_tanggal_akhir_disebut(dunia, klien, db):  # noqa: F811
    await db.products.update_one({"id": dunia.barang}, {"$set": {"price": 39_000.0}})

    async def sesudah(**isi):
        d = (await klien.get("/api/pricelist/tiap-pt", headers=dunia.h, params={"product_id": dunia.barang, "mulai": HARI, "sampai": _tgl(5), **isi})).json()
        return {x["entity_id"]: (x["sesudah"]["price"], x["sesudah"]["source"]) for x in d["pt"]}[KSC]
    assert await sesudah() == (39_000, "global"), "harga PT sebelumnya sudah ditutup, jadi harga umum"
    r = await dunia.pt(35_000, valid_until=_tgl(5))
    assert r.status_code == 200 and (r.json()["sesudah"]["price"], r.json()["sesudah"]["source"]) == (39_000, "global"), r.text
    from services import pricelist_service as pls
    p = await db.products.find_one({"id": dunia.barang}, {"_id": 0})
    assert (await pls.resolve_sell_price(KSC, dunia.barang, p, f"{_tgl(6)}T05:00:00+00:00"))["price"] == 39_000, "yang disebut sama dengan yang nanti dipakai"
    # harga terjadwal sesudahnya yang dipakai
    assert (await dunia.pt(42_000, valid_from=_tgl(4))).status_code == 200
    assert await sesudah() == (42_000, "entity")
