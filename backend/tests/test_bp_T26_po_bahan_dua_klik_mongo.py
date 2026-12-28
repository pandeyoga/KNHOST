"""T-26 lanjutan (28 Des 2026) — PO bahan order makloon di MongoDB ASLI: banyak klik bersamaan, dan proses yang sungguh mati.

Yang hanya bisa dibuktikan di sini: enam permintaan "Buat PO bahan" pada saat yang sama tidak pernah melahirkan dua PO, juga sesudah PO
sebelumnya dibatalkan; satu PO tidak pernah tertaut ke dua order; dan proses yang dimatikan (`os._exit`) sesudah ordernya tersimpan, sebelum
atau sesudah PO-nya tertulis, diteruskan menjadi tepat satu PO. Ekspor server juga dibaca di sini.

Fixture: barang, pemasok, dan order berawalan `TEST_T26` di `DB_NAME` milik server uji, dihapus lagi. Tidak untuk database nyata.
Jalankan: REACT_APP_BACKEND_URL=<server uji> DB_NAME=<basis datanya> python -m pytest -n 0 tests/test_bp_T26_po_bahan_dua_klik_mongo.py
"""
import asyncio
import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
import requests

BELAKANG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BELAKANG)
from db import db  # noqa: E402

BASE = os.environ.get("REACT_APP_BACKEND_URL", "http://localhost:8001").rstrip("/") + "/api"
KSC, WH = "ent_ksc", "wh_jakarta"
SUP, BAHAN, JADI = "sup_TEST_T26", "prod_TEST_T26_m", "prod_TEST_T26_v"
#: Proses terpisah yang membuat order lalu mati di titik yang diminta, tanpa sempat membereskan apa pun.
PROSES = """
import asyncio, json, os, sys
sys.path.insert(0, %r)
from services import makloon_order_service as mos, makloon_po_bahan as mpb
isi, titik = json.loads(sys.argv[1]), sys.argv[2]
asli = mpb.buat
async def mati(*a, **k):
    if titik == "sesudah_po":
        await asli(*a, **k)
    os._exit(9)
mpb.buat = mati
asyncio.run(mos.create_makloon_order(isi, entity_id="ent_ksc", actor_name="Uji T26"))
""" % BELAKANG


def _run(coro):
    return asyncio.get_event_loop().run_until_complete(coro)


def _sandi():
    akar = os.path.dirname(BELAKANG)
    return os.environ.get("KN_DEMO_PASS") or re.search(
        r"Login demo:.*?/\s*`([^`]+)`", open(os.path.join(akar, "AGENTS.md"), encoding="utf-8").read()).group(1)


async def _sapu_uji():
    po = [x["id"] async for x in db.purchase_orders.find({"items.product_id": BAHAN}, {"_id": 0, "id": 1})]
    mko = [x["id"] async for x in db.makloon_orders.find({"material_product_id": BAHAN}, {"_id": 0, "id": 1})]
    for k, kunci in (("wms_tasks", "po_id"), ("inbound_tasks", "po_id"), ("todo_tasks", "doc_ref.id"), ("notifications", "entity_ref.id"), ("audit_logs", "entity_id")):
        await db[k].delete_many({kunci: {"$in": po + mko}})
    await db.wms_tasks.delete_many({"product_id": BAHAN})
    await db.notifications.delete_many({"body": {"$regex": "Uji T26"}})
    await db.doc_events.delete_many({"$or": [{"doc_id": {"$in": po + mko}}, {"actor.name": "Uji T26"}]})
    await db.audit_logs.delete_many({"after.supplier_id": SUP})
    await db.purchase_orders.delete_many({"id": {"$in": po}})
    await db.makloon_orders.delete_many({"id": {"$in": mko}})
    await db.products.delete_many({"id": {"$in": [BAHAN, JADI]}})
    await db.suppliers.delete_many({"id": {"$in": [SUP, SUP + "_b"]}})


@pytest.fixture(scope="module", autouse=True)
def dunia():
    async def isi():
        await _sapu_uji()
        now = datetime.now(timezone.utc).isoformat()
        dasar = {"fabric_type": "woven", "gramasi": 150, "lebar": 1.5, "base_unit": "yard", "status": "active", "lifecycle": "produksi", "price": 90000,
                 "harga_pokok": 20000, "created_at": now}
        await db.products.insert_one({**dasar, "id": BAHAN, "sku": "TEST-T26-M", "name": "Uji T26 bahan", "stage": "pfd"})
        await db.products.insert_one({**dasar, "id": JADI, "sku": "TEST-T26-V", "name": "Uji T26 jadi", "stage": "finished"})
        for i in (SUP, SUP + "_b"):
            await db.suppliers.insert_one({"id": i, "name": "Uji T26 Pemasok", "entity_id": KSC, "status": "active", "kind": "goods", "created_at": now})
    _run(isi())
    yield
    _run(_sapu_uji())


@pytest.fixture(scope="module")
def kirim():
    s = requests.Session()
    s.trust_env = False
    r = s.post(f"{BASE}/auth/login", json={"email": "admin@kainnusantara.id", "password": _sandi()}, timeout=60)
    assert r.status_code == 200, r.status_code
    kepala = {"X-Entity-Id": KSC, "Authorization": f"Bearer {r.json().get('token') or ''}"}

    def _kirim(jalur, **isi):
        with requests.Session() as satu:
            satu.trust_env = False
            return satu.post(f"{BASE}{jalur}", headers=kepala, json=isi, timeout=120)
    return _kirim


def _isi(**lain):
    return {"mode": "buy_process", "entity_id": KSC, "material_product_id": BAHAN, "material_qty": 10, "material_unit": "yard", "from_warehouse_id": WH,
            "target_warehouse_id": WH, "supplier_id": SUP, "supplier_name": "Uji T26 Pemasok", "material_price": 1000, "purpose": {"kind": "stok"},
            "manual_material_reason": "uji", "route_reason": "uji T26 rute", "steps": [{"stage_code": "celup", "process_type": "celup", "output_product_id": JADI}], **lain}


def _po():
    return _run(db.purchase_orders.find({"items.product_id": BAHAN}, {"_id": 0}).to_list(50))


def _order(oid):
    return _run(db.makloon_orders.find_one({"id": oid}, {"_id": 0}))


def _serentak(kirim, oid, n=6):
    with ThreadPoolExecutor(n) as kolam:
        return list(kolam.map(lambda _i: kirim(f"/makloon-orders/{oid}/material-po"), range(n)))


def _tertaut(oid):
    """PO milik order ini saja; harus tepat satu dan tertaut dua arah."""
    milik = [p for p in _po() if p.get("makloon_order_id") == oid or oid in (p.get("notes") or "")]
    kini = _order(oid)
    assert len(milik) == 1 and (kini["po_id"], kini["po_number"]) == (milik[0]["id"], milik[0]["po_number"]) and milik[0]["makloon_order_id"] == oid, (kini, milik)
    assert "saga_lock" not in kini
    return milik[0]


def test_order_baru_langsung_bertaut_satu_po(kirim):
    r = kirim("/makloon-orders", **_isi())
    assert r.status_code == 200, r.text
    assert r.json()["po_bahan_belum"] is None and _tertaut(r.json()["id"])["items"][0]["price"] == 1000


def test_isian_yang_salah_tidak_menyimpan_apa_pun(kirim):
    async def hitung():
        return await db.makloon_orders.count_documents({"material_product_id": BAHAN}), len(await db.purchase_orders.find({"items.product_id": BAHAN}).to_list(50))
    awal = _run(hitung())
    for ubah, kata in (({"material_price": 0, "supplier_id": SUP + "_b"}, "Harga beli"),   # pemasok yang belum punya riwayat PO
                        ({"supplier_id": "sup_tidak_ada", "supplier_name": ""}, "PO bahannya tidak bisa dibuat"),
                       ({"from_warehouse_id": ""}, "PO bahannya tidak bisa dibuat")):
        r = kirim("/makloon-orders", **_isi(**ubah))
        assert 400 <= r.status_code < 500 and kata in r.json()["detail"], (ubah, r.text)
    assert _run(hitung()) == awal


def test_enam_klik_bersamaan_hanya_satu_po(kirim):
    oid = kirim("/makloon-orders", **_isi()).json()["id"]
    _run(db.purchase_orders.delete_many({"makloon_order_id": oid}))
    _run(db.makloon_orders.update_one({"id": oid}, {"$set": {"po_id": "", "po_number": "", "po_bahan.gagal": "uji"}}))
    hasil = _serentak(kirim, oid)
    assert {r.status_code for r in hasil} <= {200, 409} and any(r.status_code == 200 for r in hasil), [(r.status_code, r.text[:200]) for r in hasil]
    _tertaut(oid)


@pytest.mark.parametrize("titik,sudah", [("sebelum_po", 0), ("sesudah_po", 1)])
def test_proses_mati_di_antara_order_dan_po_nya(kirim, titik, sudah):
    sebelum = {x["id"] for x in _run(db.makloon_orders.find({"material_product_id": BAHAN}, {"_id": 0, "id": 1}).to_list(50))}
    p = subprocess.run([sys.executable, "-c", PROSES, json.dumps(_isi()), titik], cwd=BELAKANG, capture_output=True, text=True, timeout=120)
    assert p.returncode == 9, p.stderr[-800:]
    (oid,) = {x["id"] for x in _run(db.makloon_orders.find({"material_product_id": BAHAN}, {"_id": 0, "id": 1}).to_list(50))} - sebelum
    kini = _order(oid)
    assert kini["saga_lock"]["action"] == "mko_po_bahan" and not kini["po_id"] and sum(oid in (x.get("notes") or "") for x in _po()) == sudah
    assert kirim(f"/makloon-orders/{oid}/material-po").status_code == 409                 # belum cukup lama untuk dianggap mati
    lalu = (datetime.now(timezone.utc) - timedelta(minutes=11)).isoformat()
    _run(db.makloon_orders.update_one({"id": oid}, {"$set": {"saga_lock.started_at": lalu}}))
    hasil = _serentak(kirim, oid)
    assert {r.status_code for r in hasil} <= {200, 409} and any(r.status_code == 200 for r in hasil), [(r.status_code, r.text[:200]) for r in hasil]
    _tertaut(oid)


def test_enam_klik_sesudah_po_nya_dibatalkan_hanya_satu_po_baru(kirim):
    oid = kirim("/makloon-orders", **_isi()).json()["id"]
    lama = _order(oid)["po_id"]
    _run(db.purchase_orders.update_one({"id": lama}, {"$set": {"status": "cancelled"}}))
    hasil = _serentak(kirim, oid)
    assert {r.status_code for r in hasil} <= {200, 409} and any(r.status_code == 200 for r in hasil), [(r.status_code, r.text[:200]) for r in hasil]
    hidup = [p for p in _po() if p.get("makloon_order_id") == oid and p["status"] != "cancelled"]
    kini = _order(oid)
    assert len(hidup) == 1 and kini["po_id"] == hidup[0]["id"] and [x["id"] for x in kini["po_bahan_lama"]] == [lama]


def test_satu_po_tidak_pernah_tertaut_ke_dua_order(kirim):
    order = []
    for _ in range(3):
        oid = kirim("/makloon-orders", **_isi()).json()["id"]
        _run(db.purchase_orders.delete_many({"makloon_order_id": oid}))
        _run(db.makloon_orders.update_one({"id": oid}, {"$set": {"po_id": "", "po_number": ""}, "$unset": {"po_bahan": ""}}))
        order.append(oid)
    r = kirim("/purchase-orders", supplier_id=SUP, entity_id=KSC, warehouse_id=WH, route_reason="uji T26 rute",
              items=[{"product_id": BAHAN, "quantity": 10, "unit": "yard", "price": 1000, "expected_grade": "A"}])
    assert r.status_code == 200, r.text
    po = r.json()["id"]
    with ThreadPoolExecutor(6) as kolam:
        hasil = list(kolam.map(lambda o: kirim(f"/makloon-orders/{o}/material-po", po_id=po), order * 2))
    assert {x.status_code for x in hasil} <= {200, 409}, [(x.status_code, x.text[:200]) for x in hasil]
    pemilik = [o for o in order if _order(o)["po_id"] == po]
    assert len(pemilik) == 1 and _run(db.purchase_orders.find_one({"id": po}))["makloon_order_id"] == pemilik[0]
    assert all("saga_lock" not in _order(o) for o in order)


def test_ekspor_server_tidak_memuat_isian_pembelian(kirim):
    kirim("/makloon-orders", **_isi(material_price=21777))
    r = kirim("/export-center/quick", dataset="makloon_orders", format="csv")
    assert r.status_code == 200 and "MKO-" in r.text, (r.status_code, r.text[:200])
    assert "Uji T26 Pemasok" not in r.text and "21777" not in r.text and SUP not in r.text


def test_harga_kosong_memakai_harga_po_terakhir(kirim):
    kirim("/makloon-orders", **_isi(material_price=1234))
    r = kirim("/makloon-orders", **_isi(material_price=0))
    assert r.status_code == 200 and _tertaut(r.json()["id"])["items"][0]["price"] == 1234, r.text[:300]


def test_po_order_batal_hanya_berpindah_ke_satu_pengganti(kirim):
    asal = kirim("/makloon-orders", **_isi()).json()["id"]
    po = _order(asal)["po_id"]
    assert kirim(f"/makloon-orders/{asal}/cancel", reason="mitra berhenti").status_code == 200
    with ThreadPoolExecutor(5) as kolam:      # lima order pengganti lahir bersamaan, semuanya memilih PO yang sama
        hasil = list(kolam.map(lambda _i: kirim("/makloon-orders", **_isi(material_po_id=po)), range(5)))
    assert {r.status_code for r in hasil} <= {200, 409}, [(r.status_code, r.text[:200]) for r in hasil]
    lahir = [_order(r.json()["id"]) for r in hasil if r.status_code == 200]
    dapat = [o for o in lahir if o["po_id"] == po]
    kini = _run(db.purchase_orders.find_one({"id": po}))
    assert len(dapat) == 1 and kini["makloon_order_id"] == dapat[0]["id"] and [x["id"] for x in kini["makloon_order_asal"]] == [asal]
    assert all(not o["po_id"] and o["po_bahan"]["gagal"] and "saga_lock" not in o for o in lahir if o["id"] != dapat[0]["id"])      # yang kalah bertanda, tidak membeli diam-diam
    assert sum(t["note"].startswith(f"PO bahan {kini['po_number']} dipakai {dapat[0]['mko_number']}") for t in _order(asal)["timeline"]) == 1
