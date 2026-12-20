"""Review A–D I-1 — balapan cetak di MongoDB ASLI: dua `POST /rfid/print-jobs` bersamaan (dua thread, dimulai serentak
lewat `threading.Barrier`, tanpa jeda buatan) untuk roll yang sama tidak pernah mengantrekan satu tag di dua job terbuka
(= dua chip ber-EPC sama). 10 putaran roll ber-tag yang chip-nya belum terbukti + 3 putaran roll tanpa tag.

HTTP nyata ke backend yang berjalan + Mongo langsung untuk menyiapkan/memeriksa data (pola `test_prep_f_printer.py`).
Data uji bertanda TEST_RACE_<tag> — dibersihkan di akhir.
  cd /app/backend && python -m pytest -q -p no:cacheprovider -n0 tests/test_rfid_abcd_balapan_cetak.py
"""
import os
import threading
import uuid

import pytest
import requests
from pymongo import MongoClient

BASE = (os.environ.get("REACT_APP_BACKEND_URL") or "http://localhost:8001").rstrip("/")
API = f"{BASE}/api"
DB = MongoClient(os.environ.get("MONGO_URL", "mongodb://localhost:27017"))[os.environ.get("DB_NAME", "test_database")]
TAG = uuid.uuid4().hex[:8]
WH = f"wh_TEST_RACE_{TAG}"
OPEN = ["pending", "started", "unknown"]
STATE = {}
_N = {"n": 0}


def _login(email):
    for pw in ("demo12345", "demo1234"):
        r = requests.post(f"{API}/auth/login", json={"email": email, "password": pw}, timeout=30)
        if r.status_code == 200:
            return r.json()["token"]
    pytest.skip(f"login {email} gagal")


def _h():
    return {"Authorization": f"Bearer {STATE['admin']}", "X-Entity-Id": STATE["ent"]}


@pytest.fixture(scope="module", autouse=True)
def seed():
    try:
        requests.get(f"{API}/health", timeout=10)
    except requests.RequestException:
        pytest.skip("backend tidak berjalan")
    prod = DB.products.find_one({"status": {"$ne": "inactive"}, "sku": {"$exists": True}}, {"_id": 0, "id": 1})
    src = DB.inventory_rolls.find_one({"status": "available"}, {"_id": 0, "owner_entity_id": 1})
    STATE.update(product_id=prod["id"], ent=src["owner_entity_id"])
    DB.warehouses.insert_one({"id": WH, "name": f"Gudang Uji Balapan {TAG}", "code": f"RC{TAG[:6]}",
                              "roles": ["storage"], "sharing_mode": "shared", "active": True})
    STATE["admin"] = _login("admin@kainnusantara.id")
    yield
    rolls = [r["id"] for r in DB.inventory_rolls.find({"warehouse_id": WH}, {"id": 1})]
    jobs = [j["id"] for j in DB.rfid_print_jobs.find({"warehouse_id": WH}, {"id": 1})]
    DB.rfid_print_jobs.delete_many({"id": {"$in": jobs}})
    DB.rfid_tags.delete_many({"roll_id": {"$in": rolls}})
    DB.rfid_tag_events.delete_many({"roll_id": {"$in": rolls}})
    DB.roll_label_prints.delete_many({"roll_id": {"$in": rolls}})
    DB.inventory_rolls.delete_many({"id": {"$in": rolls}})
    DB.warehouses.delete_many({"id": WH})
    DB.audit_logs.delete_many({"entity_id": {"$in": jobs}, "action": "rfid_print_job_created"})


def _roll(tagged: bool):
    _N["n"] += 1
    rid = f"roll_TEST_RACE_{TAG}_{_N['n']}"
    DB.inventory_rolls.insert_one({"id": rid, "roll_no": f"RC{TAG[:4]}-{_N['n']:04d}".upper(), "warehouse_id": WH,
                                   "status": "available", "owner_entity_id": STATE["ent"],
                                   "product_id": STATE["product_id"], "length_remaining": 30.0, "length_initial": 30.0,
                                   "unit": "yard", "lot": f"LOT-{TAG[:4]}", "grade": "A"})
    if tagged:   # tag otomatis penerimaan: EPC sistem, aktif, chip belum terbukti (Paket B: "EPC yang ada ditulis")
        tid, epc = f"rtag_TEST_RACE_{TAG}_{_N['n']}", ("E2" + uuid.uuid4().hex[:22]).upper()
        DB.rfid_tags.insert_one({"id": tid, "epc": epc, "status": "active", "roll_id": rid, "owner_entity_id": STATE["ent"],
                                 "warehouse_id": WH, "encoded_at": "2026-12-20T00:00:00+00:00", "epc_source": "system"})
        DB.inventory_rolls.update_one({"id": rid}, {"$set": {"rfid_tag_id": tid, "rfid_epc": epc, "tracking_mode": "rfid"}})
    return rid


def _race(roll_ids, n_threads=2):
    gate = threading.Barrier(n_threads)
    out = [None] * n_threads
    s = [requests.Session() for _ in range(n_threads)]

    def go(i):
        gate.wait()
        out[i] = s[i].post(f"{API}/rfid/print-jobs", headers=_h(), json={"roll_ids": roll_ids, "kind": "rfid_tag"},
                           timeout=120)
    ts = [threading.Thread(target=go, args=(i,)) for i in range(n_threads)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(150)
    return out


def _open_jobs_with_tag(tag_id):
    return list(DB.rfid_print_jobs.find({"items": {"$elemMatch": {"tag_id": tag_id, "status": {"$in": OPEN}}}},
                                        {"_id": 0, "id": 1, "job_number": 1}))


def _assert_round(roll_ids, res):
    codes = sorted(r.status_code for r in res)
    assert all(c in (200, 409) for c in codes), [(r.status_code, r.text[:200]) for r in res]
    assert 200 in codes, [(r.status_code, r.text[:200]) for r in res]
    for rid in roll_ids:
        live = list(DB.rfid_tags.find({"roll_id": rid, "status": {"$in": ["active", "pending_print"]}}, {"_id": 0, "id": 1}))
        assert len(live) == 1, (rid, live)                             # satu identitas hidup per roll
        jobs = _open_jobs_with_tag(live[0]["id"])
        assert len(jobs) == 1, (rid, jobs)                             # tag itu hanya di SATU job terbuka
        roll = DB.inventory_rolls.find_one({"id": rid}, {"_id": 0, "rfid_tag_id": 1})
        assert roll["rfid_tag_id"] == live[0]["id"]
    total = sum(len(r.json().get("items") or []) for r in res if r.status_code == 200)
    assert total == len(roll_ids), total                               # tiap roll tepat satu label di antrean


@pytest.mark.parametrize("putaran", range(10))
def test_balapan_roll_bertag_satu_job_per_tag(putaran):
    rolls = [_roll(True) for _ in range(3)]
    res = _race(rolls)
    _assert_round(rolls, res)
    for rid in rolls:   # reservasi tag menunjuk job pemenang yang memuat tag itu
        t = DB.rfid_tags.find_one({"roll_id": rid, "status": "active"}, {"_id": 0, "id": 1, "print_job_id": 1})
        assert t["print_job_id"] == _open_jobs_with_tag(t["id"])[0]["id"]


@pytest.mark.parametrize("putaran", range(3))
def test_balapan_roll_tanpa_tag_satu_tag_satu_job(putaran):
    rolls = [_roll(False) for _ in range(3)]
    res = _race(rolls)
    _assert_round(rolls, res)
    orphan = DB.rfid_tags.count_documents({"roll_id": {"$in": rolls}, "status": "pending_print",
                                           "id": {"$nin": [DB.inventory_rolls.find_one({"id": r})["rfid_tag_id"]
                                                           for r in rolls]}})
    assert orphan == 0                                                 # tag yatim dari permintaan yang kalah dicabut
