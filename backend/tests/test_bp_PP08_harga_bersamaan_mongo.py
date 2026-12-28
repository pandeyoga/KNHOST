"""PP-08 di MongoDB ASLI — harga diganti selagi pesanan dibuat, dan dua orang menetapkan harga bersamaan.

Yang harus selalu benar, berapa pun jedanya: pesanan yang jadi memakai harga yang dilihat pemesannya atau ditolak `HARGA_BERUBAH`; tidak pernah harga lain
diam-diam. Sesudah dua penetapan bersamaan hanya satu harga PT yang terbuka, dan pesanan berikutnya memakai harga itu.

Uji HTTP terhadap server yang sedang berjalan (`REACT_APP_BACKEND_URL`), menyiapkan barang dan tokonya sendiri di database uji lokal (`MONGO_URL`/`DB_NAME`).
Tidak untuk database berisi data nyata.
"""
import os
import re
import threading
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pymongo
import pytest
import requests

BASE = os.environ.get("REACT_APP_BACKEND_URL", "http://localhost:8001").rstrip("/") + "/api"
DB = pymongo.MongoClient(os.environ["MONGO_URL"])[os.environ.get("DB_NAME", "test_database")]
ENT, W = "ent_ksc", "wh_jakarta"
JEDA = (-200, -90, -40, -15, 0, 15, 40, 90, 200)
SANDI = re.search(r"admin@kainnusantara\.id` / `([^`]+)`", (Path(__file__).resolve().parents[2] / "AGENTS.md").read_text(encoding="utf-8")).group(1)


def _uid(a):
    return f"{a}_pp8_{uuid.uuid4().hex[:8]}"


def _kini():
    return datetime.now(timezone.utc).isoformat()


@pytest.fixture(scope="module")
def h():
    r = requests.post(f"{BASE}/auth/login", json={"email": "admin@kainnusantara.id", "password": SANDI}, timeout=60)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}", "X-Entity-Id": ENT}


def _post(h, jalan, js):
    return requests.post(f"{BASE}{jalan}", json=js, headers={**h, "Idempotency-Key": uuid.uuid4().hex}, timeout=120)


@pytest.fixture
def toko():
    cid, aid = _uid("cus"), _uid("addr")
    DB.customers.insert_one({"id": cid, "name": f"Toko {cid[-4:]}", "code": cid.upper()[-10:], "entity_id": ENT, "status": "active", "is_active": True, "phone": "6281200000001",
                             "city": "Bandung", "created_at": _kini(), "payment_profile": {"allowed_methods": ["tempo"], "default_method": "tempo", "term_days": 14},
                             "addresses": [{"id": aid, "label": "Utama", "recipient_name": "Bu Ani", "phone": "6281200000001", "address": "Jl. Uji 1", "city": "Bandung"}]})
    return {"customer_id": cid, "shipping_address_id": aid, "entity_id": ENT}


def _barang(harga=20_000):
    p = _uid("prd")
    DB.products.insert_one({"id": p, "sku": p.upper()[-12:], "name": f"Kain {p[-4:]}", "price": harga, "base_unit": "meter", "status": "active", "grade": "A", "lifecycle": "produksi",
                            "category": "uji", "harga_pokok": 4_000, "fabric_type": "woven", "line_code": "printing", "created_at": _kini()})
    DB.inventory_rolls.insert_one({"id": _uid("roll"), "roll_no": _uid("PP8"), "product_id": p, "owner_entity_id": ENT, "ownership_type": "internal", "warehouse_id": W,
                                   "status": "available", "active_movement": None, "length_remaining": 5_000.0, "length_initial": 5_000.0, "unit": "meter", "lot": "L", "dye_lot": "L", "grade": "A",
                                   "stage": "finished", "unit_cost": 4_000, "base_unit_cost": 4_000, "reserved_ref": None, "created_at": _kini(), "updated_at": _kini()})
    DB.inventory_balances.insert_one({"id": _uid("bal"), "product_id": p, "warehouse_id": W, "owner_entity_id": ENT, "available_qty": 5_000.0, "on_hand_qty": 5_000.0, "updated_at": _kini()})
    return p


def _bersama(a, b, jeda_ms):
    hasil = [None, None]

    def jalan(i, fn, tunggu):
        time.sleep(tunggu / 1000)
        hasil[i] = fn()
    t = [threading.Thread(target=jalan, args=(0, a, max(0, -jeda_ms))), threading.Thread(target=jalan, args=(1, b, max(0, jeda_ms)))]
    [x.start() for x in t], [x.join() for x in t]
    return hasil


def _harga(h, p, nilai, **lain):
    return _post(h, "/pricelist", {"product_id": p, "entity_id": ENT, "sell_price": nilai, **lain})


def _pesan(h, toko, p, dilihat):
    return _post(h, "/sales-orders", {**toko, "items": [{"product_id": p, "quantity": 10, "unit": "meter", "harga_dilihat": dilihat}]})


def test_harga_diganti_selagi_pesanan_dibuat(h, toko):
    jadi, tolak = 0, 0
    for jeda in JEDA:
        p = _barang()
        r, hg = _bersama(lambda p=p: _pesan(h, toko, p, 20_000), lambda p=p: _harga(h, p, 26_000), jeda)
        assert hg.status_code == 200, hg.text
        if r.status_code == 200:
            so = DB.sales_orders.find_one({"id": r.json()["id"]})
            assert (so["items"][0]["price"], so["net_subtotal"], so["payment_term_code"]) == (20_000, 200_000, "NET14"), (jeda, so["items"][0])
            jadi += 1
        else:
            d = r.json()["detail"]
            assert r.status_code == 409 and d["code"] == "HARGA_BERUBAH" and d["items"][0]["baru"] == 26_000, (jeda, r.text)
            assert DB.sales_orders.count_documents({"items.product_id": p}) == 0
            r = _pesan(h, toko, p, 26_000)
            assert r.status_code == 200 and r.json()["items"][0]["price"] == 26_000, r.text
            tolak += 1
    assert jadi and tolak, (jadi, tolak)


def test_harga_yang_sudah_jadi_pesanan_tidak_ikut(h, toko):
    p = _barang()
    so = _pesan(h, toko, p, 20_000).json()
    dulu = DB.sales_orders.find_one({"id": so["id"]})
    assert _harga(h, p, 27_000, semua_pt=True).status_code == 200
    assert DB.sales_orders.find_one({"id": so["id"]}) == dulu


def test_dua_orang_menetapkan_harga_bersamaan(h, toko):
    for jeda in JEDA:
        p = _barang()
        assert _harga(h, p, 21_000).status_code == 200
        a, b = _bersama(lambda p=p: _harga(h, p, 23_000, dilihat={"sell_price": 21_000}), lambda p=p: _harga(h, p, 24_000, semua_pt=True, dilihat={"sell_price": 21_000}), jeda)
        assert 200 in (a.status_code, b.status_code) and {a.status_code, b.status_code} <= {200, 409}, (jeda, a.text, b.text)
        r = requests.get(f"{BASE}/pricelist/tiap-pt", params={"product_id": p}, headers=h, timeout=60).json()
        ksc = next(x["price"] for x in r["pt"] if x["entity_id"] == ENT)
        buka = list(DB.entity_prices.find({"product_id": p, "entity_id": ENT, "status": "active", "valid_until": {"$in": ["", None]}}))
        assert len(buka) == 1 and buka[0]["sell_price"] == ksc, (jeda, ksc, [(x["sell_price"], x.get("valid_until")) for x in buka])
        r = _pesan(h, toko, p, ksc)
        assert r.status_code == 200 and r.json()["items"][0]["price"] == ksc, r.text


def _lihat(h, p):
    d = requests.get(f"{BASE}/pricelist/tiap-pt", params={"product_id": p}, headers=h, timeout=60).json()
    return {x["entity_id"]: x["price"] for x in d["pt"]}, {"sell_price": next(x["price"] for x in d["pt"] if x["entity_id"] == ENT), "penanda": {x["entity_id"]: x["penanda"] for x in d["pt"]}}


def test_dua_orang_memakai_semua_pt_bersamaan(h):
    """Tepat satu yang tersimpan, yang lain diberi tahu, dan tidak ada PT yang memakai harga orang yang kalah."""
    for jeda in JEDA:
        p = _barang()
        assert _harga(h, p, 21_000).status_code == 200
        _, lihat = _lihat(h, p)
        a, b = _bersama(lambda p=p, d=lihat: _harga(h, p, 23_000, semua_pt=True, dilihat=d), lambda p=p, d=lihat: _harga(h, p, 24_000, semua_pt=True, dilihat=d), jeda)
        assert sorted((a.status_code, b.status_code)) == [200, 409], (jeda, a.text, b.text)
        menang = 23_000 if a.status_code == 200 else 24_000
        assert set(_lihat(h, p)[0].values()) == {menang} and DB.products.find_one({"id": p})["price"] == menang, jeda


def test_dua_orang_mengimpor_harga_bersamaan(h):
    for jeda in JEDA:
        p = _barang()
        sku = DB.products.find_one({"id": p})["sku"]

        def impor(harga, sku=sku, **isi):
            return _post(h, "/pricelist/import", {"entity_id": ENT, "csv_text": f"sku;harga\n{sku};{harga}", **isi})
        pra = [impor(x, pratinjau=True).json()["dilihat"] for x in (23_000, 24_000)]
        a, b = _bersama(lambda: impor(23_000, dilihat=pra[0]), lambda: impor(24_000, dilihat=pra[1]), jeda)
        a, b = a.json(), b.json()
        assert sorted((a["applied"], b["applied"])) == [0, 1], (jeda, a, b)
        kalah, menang = (a, 24_000) if a["applied"] == 0 else (b, 23_000)
        assert "diganti" in kalah["errors"][0] and _lihat(h, p)[0][ENT] == menang, (jeda, kalah)


def test_dua_orang_mengganti_termin_pesanan_khusus(h, toko):
    r = _post(h, "/special-orders", {"customer_id": toko["customer_id"], "entity_id": ENT, "title": "Motif", "expected_delivery": "2031-01-01",
                                     "custom_item": {"description": "Kain motif", "quantity": 10, "unit": "yard", "target_price": 30_000}})
    assert r.status_code == 200 and r.json()["payment_term_code"] == "NET14", r.text
    od, kini = r.json()["id"], "NET14"

    def ganti(kode):
        return requests.put(f"{BASE}/special-orders/{od}/syarat-bayar", json={"payment_term_code": kode, "dilihat": {"payment_term_code": kini}}, headers=h, timeout=60)
    for jeda in (-40, 0, 0, 40):
        a, b = _bersama(lambda: ganti("CBD"), lambda: ganti("NET30"), jeda)
        assert sorted((a.status_code, b.status_code)) == [200, 409], (jeda, a.text, b.text)
        tersimpan = DB.special_orders.find_one({"id": od})["payment_term_code"]
        assert tersimpan == ("CBD" if a.status_code == 200 else "NET30")
        assert requests.put(f"{BASE}/special-orders/{od}/syarat-bayar", json={"payment_term_code": "", "dilihat": {"payment_term_code": tersimpan}}, headers=h, timeout=60).status_code == 200
