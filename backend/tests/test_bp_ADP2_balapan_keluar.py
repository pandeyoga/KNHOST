"""ADAPTASI P1b — Barang Keluar Manual (BKL) BERSAMAAN di MongoDB ASLI (rencana "Review Focus" 1 dan 2).

Uji tiruan (`tests_mem/test_ADP2_barang_keluar_manual.py`) tidak menguji balapan; uji ini membuktikan klaim di MongoDB
asli lewat API (backend uji sendiri atas database uji `MONGO_URL`/`DB_NAME`). Pola: `test_bp_ADP1_posting_ganda.py`.
Tidak untuk data nyata.

Kasus:
1. `test_bkm_vs_so` — 10 putaran × satu roll segar: posting BKL dan reservasi SO atas roll yang sama SERENTAK. Reservasi
   SO = tulisan CAS yang sama dengan `roll_service._reserve_single_roll` (status `available` + tanpa reservasi panjang +
   tanpa perpindahan → `reserved`, `reserved_ref` SO), ditunda 0–250 ms bertingkat per putaran supaya jatuh di depan,
   di tengah (antara periksa dan reservasi BKL), dan di belakang posting. Tiap putaran tepat satu menang; roll tidak
   pernah `delivered` sambil tercadang SO; BKL yang kalah 409 menyebut nomor SO dan dokumennya tetap draf tanpa mutasi.
2. `test_posting_ganda` — 5 `POST …/post` serentak atas satu draf (2 roll, satu sebagian) → tepat satu 200; roll keluar
   sekali, mutasi `manual_issue` tepat 2, potongan tepat 1.

Pembersihan: roll, mutasi, saldo, dokumen, pesanan, produk, dan gudang uji (bertanda TAG) dihapus; mode adaptasi PT
dikembalikan ke nilai sebelum uji.
"""
import os
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import pymongo
import pytest
import requests

BASE = os.environ.get("REACT_APP_BACKEND_URL", "http://localhost:8001").rstrip("/") + "/api"
DB = pymongo.MongoClient(os.environ["MONGO_URL"])[os.environ.get("DB_NAME", "test_database")]
TAG = uuid.uuid4().hex[:8]
ENT = "ent_kanda"
URL = f"{BASE}/inventory/manual-issues"
SERENTAK = 5


def _login(email, ent=ENT):
    r = requests.post(f"{BASE}/auth/login", json={"email": email, "password": "demo12345"}, timeout=30)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}", "X-Entity-Id": ent}


def _serentak(*fns):
    gerbang = threading.Barrier(len(fns))

    def jalan(fn):
        gerbang.wait(timeout=30)
        return fn()
    with ThreadPoolExecutor(len(fns)) as ex:
        return [f.result() for f in [ex.submit(jalan, fn) for fn in fns]]


def _mode(h, aktif):
    r = requests.put(f"{BASE}/config/values", headers=h, timeout=60, json={"items": [{
        "key": "inventory.mode_adaptasi", "value": aktif, "scope_type": "entity", "scope_id": ENT,
        "reason": f"uji ADP2 balapan keluar {TAG}"}]})
    assert r.status_code == 200, r.text


@pytest.fixture(scope="module")
def admin():
    h = _login("admin@kainnusantara.id")
    r = requests.get(f"{BASE}/inventory/adaptasi/status", headers=h, timeout=30)
    assert r.status_code == 200, r.text
    semula = bool(r.json()["aktif"])
    _mode(h, True)
    yield h
    _mode(h, semula)


@pytest.fixture(scope="module")
def data_uji():
    pid, wid = f"prod_adp2_{TAG}", f"wh_adp2_{TAG}"
    DB.products.insert_one({"id": pid, "sku": f"ADP2-{TAG}".upper(), "name": f"Kain uji ADP2 {TAG}",
                            "base_unit": "meter", "grade": "A", "harga_pokok": 0, "status": "active", "_uji_adp2": TAG})
    DB.warehouses.insert_one({"id": wid, "code": f"ADP2-{TAG}", "name": f"Gudang uji ADP2 {TAG}", "roles": ["storage"],
                              "sharing_mode": "shared", "entity_ids": [], "active": True, "is_active": True,
                              "zones": [], "_uji_adp2": TAG})
    data = {"pid": pid, "wid": wid, "dok": [], "rolls": [], "so": []}
    yield data
    DB.inventory_movements.delete_many({"$or": [{"source_doc_id": {"$in": data["dok"]}},
                                                {"roll_id": {"$in": data["rolls"]}}]})
    DB.inventory_rolls.delete_many({"$or": [{"id": {"$in": data["rolls"]}}, {"parent_roll_id": {"$in": data["rolls"]}}]})
    DB.inventory_balances.delete_many({"product_id": pid})
    DB.manual_issues.delete_many({"id": {"$in": data["dok"]}})
    DB.sales_orders.delete_many({"id": {"$in": data["so"]}})
    DB.products.delete_one({"id": pid})
    DB.warehouses.delete_one({"id": wid})


def _roll(data, panjang=40.0):
    rid = f"roll_adp2_{TAG}_{len(data['rolls'])}"
    DB.inventory_rolls.insert_one({
        "id": rid, "roll_no": f"RL-ADP2-{TAG}-{len(data['rolls'])}", "product_id": data["pid"], "owner_entity_id": ENT,
        "warehouse_id": data["wid"], "bin_id": None, "lot": f"LOT {TAG}", "dye_lot": f"LOT {TAG}", "unit": "meter",
        "length_initial": panjang, "length_remaining": panjang, "status": "available", "grade": "A",
        "reserved_ref": None, "active_movement": None, "earmarked_for": None, "rfid_tag_id": None,
        "acquired": {"via": "manual_receipt", "ref_id": f"bmm_{TAG}"}, "created_at": "2026-12-21T00:00:00+00:00"})
    data["rolls"].append(rid)
    return rid


def _draf(admin, data, baris):
    r = requests.post(URL, headers=admin, timeout=60, json={
        "warehouse_id": data["wid"], "tujuan": "dijual_luar", "recipient_name": f"Toko uji {TAG}",
        "lines": [{"roll_id": rid, "qty": qty} for rid, qty in baris]})
    assert r.status_code == 200, r.text
    data["dok"].append(r.json()["id"])
    return r.json()["id"]


def _pesan_so(rid, so_id, tunda=0.0):
    """Tulisan CAS reservasi SO (= `roll_service._reserve_single_roll` lewat `roll_state.transition`)."""
    if tunda:
        time.sleep(tunda)
    return DB.inventory_rolls.find_one_and_update(
        {"id": rid, "status": "available", "length_reserved": {"$not": {"$gt": 0}}, "active_movement": None},
        {"$set": {"status": "reserved", "reserved_ref": {"type": "sales_order", "id": so_id}, "earmarked_for": None}})


def test_bkm_vs_so(admin, data_uji):
    ringkas = []
    tunda = (0, 0.03, 0.05, 0.06, 0.065, 0.07, 0.075, 0.08, 0.1, 0.25)   # rapat di sekitar titik silang posting
    for n in range(10):
        rid = _roll(data_uji)
        so_id, so_no = f"so_adp2_{TAG}_{n}", f"KND/SO-ADP2-{TAG}-{n}"
        DB.sales_orders.insert_one({"id": so_id, "number": so_no, "entity_id": ENT, "status": "confirmed"})
        data_uji["so"].append(so_id)
        bkl = _draf(admin, data_uji, [(rid, None)])
        hasil_post, hasil_so = _serentak(lambda: requests.post(f"{URL}/{bkl}/post", headers=admin, timeout=120),
                                         lambda: _pesan_so(rid, so_id, tunda[n]))
        roll = DB.inventory_rolls.find_one({"id": rid}, {"_id": 0})
        doc = DB.manual_issues.find_one({"id": bkl}, {"_id": 0})
        movs = DB.inventory_movements.count_documents({"source_doc_id": bkl, "movement_type": "manual_issue"})
        bkl_menang, so_menang = hasil_post.status_code == 200, hasil_so is not None
        ringkas.append((n, hasil_post.status_code, so_menang, roll["status"], (roll.get("reserved_ref") or {}).get("type"),
                        "klaim" if doc.get("error") else "periksa" if not bkl_menang else "-"))
        assert bkl_menang != so_menang, (hasil_post.text[:300], roll)   # tepat satu menang
        if bkl_menang:
            assert roll["status"] == "delivered" and roll["reserved_ref"]["type"] == "manual_issue" and movs == 1
            assert doc["status"] == "posted"
        else:
            assert roll["status"] == "reserved" and roll["reserved_ref"]["type"] == "sales_order" and movs == 0
            assert hasil_post.status_code == 409 and so_no in hasil_post.text, hasil_post.text
            assert doc["status"] == "draft"
        # tidak pernah keluar sambil tercadang SO
        assert not (roll["status"] == "delivered" and (roll.get("reserved_ref") or {}).get("type") == "sales_order")
    # kolom akhir: BKL kalah di "periksa" (sebelum klaim, dokumen tak ditulis) atau sesudah "klaim" (reservasi kalah,
    # kompensasi → draf + error)
    print("\nADP2 BKL vs SO (putaran, kode BKL, SO menang, status roll, pemegang, kalah di):", ringkas)


def test_posting_ganda(admin, data_uji):
    utuh, sebagian = _roll(data_uji, 40.0), _roll(data_uji, 50.0)
    bkl = _draf(admin, data_uji, [(utuh, None), (sebagian, 20)])
    hasil = _serentak(*[lambda: requests.post(f"{URL}/{bkl}/post", headers=admin, timeout=120) for _ in range(SERENTAK)])
    kode = sorted(x.status_code for x in hasil)
    movs = DB.inventory_movements.count_documents({"source_doc_id": bkl, "movement_type": "manual_issue"})
    anak = DB.inventory_rolls.count_documents({"parent_roll_id": sebagian})
    doc = DB.manual_issues.find_one({"id": bkl}, {"_id": 0})
    induk = DB.inventory_rolls.find_one({"id": sebagian}, {"_id": 0})
    print("\nADP2 posting serentak (kode, mutasi, anak, status):", kode, movs, anak, doc["status"])
    assert kode == [200] + [409] * (SERENTAK - 1), [x.text[:200] for x in hasil]
    assert movs == 2 and anak == 1 and doc["status"] == "posted" and len(doc["issued"]) == 2, doc
    assert induk["status"] == "available" and induk["length_remaining"] == 30
    again = requests.post(f"{URL}/{bkl}/post", headers=admin, timeout=60)
    assert again.status_code == 409, again.text
    assert DB.inventory_movements.count_documents({"source_doc_id": bkl}) == 2
