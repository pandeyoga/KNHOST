"""C4 di MongoDB ASLI — dua orang mengurus kiriman ekspedisi yang sama: mengisi resi yang berbeda, satu mengisi satu dan satu lagi mengisi semuanya sekaligus,
menandai sampai berdua, mengisi resi selagi surat jalannya dibatalkan, dan mencatat ongkirnya dengan angka berbeda. Yang kedua diberi tahu, tidak
menimpa. Juga riwayat pengiriman, yang jumlah biayanya dihitung MongoDB.

Uji HTTP terhadap server yang sedang berjalan (`REACT_APP_BACKEND_URL`) di database uji lokal (`MONGO_URL`/`DB_NAME`). Tidak untuk data nyata. Server mati di
tengah mencatat ongkir: `scripts/uji_mati/ongkir_catat.py`.
"""
import random
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
import requests

from tests.test_bp_C5_syarat_kirim_mongo import BASE, DB, ENT, SANDI, W, _bersama  # noqa: F401

PUTARAN = 12
KE = "/logistics/kiriman-ekspedisi"
WIB = timezone(timedelta(hours=7))


def _masuk(email):
    r = requests.post(f"{BASE}/auth/login", json={"email": email, "password": SANDI}, timeout=60)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}", "X-Entity-Id": ENT}


@pytest.fixture(scope="module")
def dua():
    return _masuk("wh.admin@kainnusantara.id"), _masuk("admin@kainnusantara.id")


def _kirim(h, url, isi):
    return requests.post(f"{BASE}{url}", json=isi, headers=h, timeout=60)


def _serahan(n=1, siapa="kn"):
    """FIXTURE: `n` surat jalan satu serahan yang sudah dibawa kurir sejak kemarin. → (perjalanan, [pengiriman])."""
    x, pada = uuid.uuid4().hex[:10], (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    pj, ids = f"pjl_c4_{x}", [f"lgs_c4_{x}_{i}" for i in range(n)]
    for i, d in enumerate(ids):
        so, sj = f"so_c4_{x}_{i}", f"sj_c4_{x}_{i}"
        DB.sales_orders.insert_one({"id": so, "number": f"SO-C4-{x}-{i}", "status": "shipped", "entity_id": ENT, "customer_id": "cus_c4", "customer_name": f"Toko C4 {i}", "created_at": pada, "updated_at": pada, "allocations": [],
                                    "items": [{"product_id": "prd_c4", "product_name": "Kain C4", "quantity": 50, "unit": "meter"}],
                                    "rencana_kirim": [{"id": f"rk_{so}", "cara": "kirim", "status": "final", "versi": 1, "kurir": {"jenis": "ekspedisi"}, "ongkir": {"ditanggung": siapa}, "baris": [{"line_id": "prd_c4", "qty": 50}]}]})
        DB.shipments.insert_one({"id": sj, "shipment_no": f"SJ-C4-{x}-{i}", "status": "dispatched", "entity_id": ENT, "order_id": so, "rencana_id": f"rk_{so}", "product_id": "prd_c4", "qty": 50, "unit": "meter", "warehouse_id": W, "perjalanan_id": pj, "logistics_id": d,
                                 "logistics_status": "in_transit", "rolls": [], "created_at": pada})
        DB.logistics_deliveries.insert_one({"id": d, "number": f"LG-C4-{x}-{i}", "status": "in_transit", "mode": "expedition", "entity_id": ENT, "order_id": so, "order_ids": [so], "order_number": f"SO-C4-{x}-{i}", "customer_name": f"Toko C4 {i}", "rencana_id": f"rk_{so}", "perjalanan_id": pj,
                                            "shipment_ids": [sj], "shipment_nos": [f"SJ-C4-{x}-{i}"], "tracking_no": "", "courier_name": "Ekspedisi C4", "departed_at": pada, "photos": [], "timeline": [], "positions": [], "created_at": pada, "updated_at": pada})
    DB.perjalanan_kirim.insert_one({"id": pj, "number": f"JLN-C4-{x}", "status": "berangkat", "versi": 2, "mode": "expedition", "ekspedisi_id": "", "courier_name": "Ekspedisi C4", "warehouse_id": W, "gudang_ids": [W], "tanggal": pada[:10], "entity_ids": [ENT], "jemput": [], "photos": [], "timeline": [],
                                    "vehicle_id": "", "driver_user_id": "", "created_at": pada, "updated_at": pada,
                                    "muatan": [{"id": f"mu_{d}", "order_id": f"so_c4_{x}_{i}", "order_number": f"SO-C4-{x}-{i}", "customer_name": f"Toko C4 {i}", "entity_id": ENT, "rencana_id": f"rk_so_c4_{x}_{i}", "baris": [], "urut": i + 1} for i, d in enumerate(ids)]})
    return pj, ids


def _adu(*kerja):
    """Semuanya berangkat bersamaan, masing-masing dengan jeda acak kecil. → jawabannya."""
    import time

    def jalan(f):
        time.sleep(random.uniform(0, 0.03))
        return f()
    with ThreadPoolExecutor(len(kerja)) as ex:
        return [k.result() for k in [ex.submit(jalan, f) for f in kerja]]


def _d(i):
    return DB.logistics_deliveries.find_one({"id": i}, {"_id": 0})


def _isi(*pasang):
    return {"isian": [{"id": i, "resi": r, "dilihat": ""} for i, r in pasang]}


def test_dua_orang_mengisi_resi_yang_sama(dua):
    a, b = dua
    for _ in range(PUTARAN):
        _pj, (i,) = _serahan()
        x, y = _adu(lambda: _kirim(a, f"{KE}/resi", _isi((i, "DARI-A"))), lambda: _kirim(b, f"{KE}/resi", _isi((i, "DARI-B"))))
        assert x.status_code == y.status_code == 200, (x.text, y.text)
        x, y, d = x.json(), y.json(), _d(i)
        assert len(x["tersimpan"]) + len(y["tersimpan"]) == 1, (x, y)
        menang, kalah = ("DARI-A", y) if x["tersimpan"] else ("DARI-B", x)
        assert d["tracking_no"] == menang and menang in kalah["gagal"][0]["pesan"] and [e["action"] for e in d["timeline"]] == ["resi"], (d["tracking_no"], kalah)


def test_satu_mengisi_satu_yang_lain_mengisi_semuanya(dua):
    a, b = dua
    for _ in range(PUTARAN):
        _pj, ids = _serahan(4)
        x, y = _adu(lambda: _kirim(a, f"{KE}/resi", _isi((ids[2], "SATUAN"))), lambda: _kirim(b, f"{KE}/resi", _isi(*((i, f"SEKALIGUS-{n}") for n, i in enumerate(ids)))))
        x, y, resi = x.json(), y.json(), [_d(i)["tracking_no"] for i in ids]
        assert [resi[n] for n in (0, 1, 3)] == ["SEKALIGUS-0", "SEKALIGUS-1", "SEKALIGUS-3"] and set(y["tersimpan"]) >= {ids[0], ids[1], ids[3]}, (resi, y)
        assert (resi[2] == "SATUAN") == bool(x["tersimpan"]) == (ids[2] not in y["tersimpan"]), (resi, x, y)


def test_dua_orang_menandai_sampai(dua):
    a, b = dua
    for _ in range(PUTARAN):
        pj, ids = _serahan(2)
        hari_ini = datetime.now(WIB).date().isoformat()
        for r in _adu(*(lambda h=h: _kirim(h, f"{KE}/sampai", {"ids": ids, "tanggal": hari_ini}) for h in (a, b))):
            assert r.status_code == 200 and r.json() == {"tersimpan": ids, "gagal": []}, r.text
        for i in ids:
            d = _d(i)
            assert d["status"] == "delivered" and [e.get("to_status") for e in d["timeline"]] == ["delivered"] and DB.sales_orders.find_one({"id": d["order_id"]})["status"] == "done", d["timeline"]
        assert DB.perjalanan_kirim.find_one({"id": pj})["status"] == "selesai"


def test_resi_dan_batal_surat_jalan_bersamaan(dua):
    """Kirimannya gagal, lalu satu orang membatalkan surat jalannya selagi yang lain mengisi resi: resinya tidak pernah masuk sesudah batal."""
    a, b = dua
    for _ in range(PUTARAN):
        _pj, (i,) = _serahan()
        x, _y = _adu(lambda: _kirim(a, f"{KE}/resi", _isi((i, "TELAT"))), lambda: DB.logistics_deliveries.update_one({"id": i}, {"$set": {"status": "cancelled"}, "$push": {"timeline": {"action": "batal"}}}))
        aksi = [e["action"] for e in _d(i)["timeline"]]
        assert (aksi == ["resi", "batal"] and x.json()["tersimpan"] == [i]) or (aksi == ["batal"] and "dibatalkan" in x.json()["gagal"][0]["pesan"]), (aksi, x.text)
    assert _kirim(b, f"{KE}/resi", _isi((i, "LAGI"))).json()["tersimpan"] == []


def test_dua_orang_mencatat_ongkir_dan_riwayat_membacanya(dua):
    a, b = dua
    for _ in range(PUTARAN):
        pj, ids = _serahan(2)
        r = _adu(*(lambda h=h, n=n: _kirim(h, "/logistics/ongkir", {"jenis": "perjalanan", "sumber_id": pj, "amount": n}) for h, n in ((a, 60000), (b, 80000))))
        assert sorted(x.status_code for x in r) == [200, 409], [x.text[:200] for x in r]
        menang = next(x for x in r if x.status_code == 200).json()[0]
        assert [c["amount"] for c in DB.biaya_kirim.find({"sumber.id": pj})] == [menang["amount"]] and sum(x["amount"] for x in menang["rincian"]) == menang["amount"]
    r = _kirim(a, f"{KE}/sampai", {"ids": ids, "tanggal": ""})
    assert r.status_code == 200 and r.json()["gagal"] == [], r.text
    h = requests.get(f"{BASE}/logistics/history", headers=a, params={"q": pj.replace("pjl_c4_", "LG-C4-")}, timeout=60)
    assert h.status_code == 200, h.text
    assert len(h.json()["rows"]) == 2 and h.json()["stats"]["shipping_cost_total"] == menang["amount"] == sum(x["shipping_cost"] for x in h.json()["rows"])


def test_dibayar_langsung_tidak_tercatat(dua):
    a, _b = dua
    pj, _ids = _serahan(2, siapa="pelanggan_langsung")
    r = _kirim(a, "/logistics/ongkir", {"jenis": "perjalanan", "sumber_id": pj, "amount": 60000})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "ONGKIR_LANGSUNG" and DB.biaya_kirim.count_documents({"sumber.id": pj}) == 0, r.text
