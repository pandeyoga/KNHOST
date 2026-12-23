"""Review A–D I-1 — balapan cetak di MongoDB ASLI: dua `POST /rfid/print-jobs` bersamaan (dua thread, dimulai serentak
lewat `threading.Barrier`, tanpa jeda buatan) untuk roll yang sama tidak pernah mengantrekan satu tag di dua job terbuka
(= dua chip ber-EPC sama). 10 putaran roll ber-tag yang chip-nya belum terbukti + 3 putaran roll tanpa tag.
Review ulang N-1: job besar dibuat bersamaan dengan job kecil untuk salah satu rollnya yang LANGSUNG ditandai tercetak
(chip/label terbukti di sela pembuatan job besar) — tag itu tidak pernah ada di job terkonfirmasi DAN job terbuka lain.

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
    for r in res:   # review N2-5 — roll yang kalah DILEWATI dengan sebab terlihat (bukan 400 menggagalkan seluruh job)
        if r.status_code == 200:
            body = r.json()
            got = {i["roll_id"] for i in body.get("items") or []} | {s["roll_id"] for s in body.get("skipped") or []
                                                                     if s.get("roll_id") in roll_ids}
            assert got == set(roll_ids), body.get("skipped")
            assert all(s.get("reason") for s in body.get("skipped") or [])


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


def _bulk_tagged(n):
    rows, tags = [], []
    for _ in range(n):
        _N["n"] += 1
        rid, tid = f"roll_TEST_RACE_{TAG}_{_N['n']}", f"rtag_TEST_RACE_{TAG}_{_N['n']}"
        epc = ("E2" + uuid.uuid4().hex[:22]).upper()
        rows.append({"id": rid, "roll_no": f"RC{TAG[:4]}-{_N['n']:05d}".upper(), "warehouse_id": WH, "status": "available",
                     "owner_entity_id": STATE["ent"], "product_id": STATE["product_id"], "length_remaining": 30.0,
                     "length_initial": 30.0, "unit": "yard", "lot": f"LOT-{TAG[:4]}", "grade": "A", "rfid_tag_id": tid,
                     "rfid_epc": epc, "tracking_mode": "rfid"})
        tags.append({"id": tid, "epc": epc, "status": "active", "roll_id": rid, "owner_entity_id": STATE["ent"],
                     "warehouse_id": WH, "encoded_at": "2026-12-20T00:00:00+00:00", "epc_source": "system",
                     "label_pending": True})
    DB.inventory_rolls.insert_many(rows)
    DB.rfid_tags.insert_many(tags)
    return [r["id"] for r in rows]


@pytest.mark.parametrize("putaran", range(3))
def test_balapan_n1_job_besar_vs_job_kecil_langsung_terkonfirmasi(putaran):
    rolls = _bulk_tagged(150)
    target = rolls[-1]                               # roll terakhir: dipesan job besar paling akhir (jendela terlebar)
    gate = threading.Barrier(2)
    out = {}
    sb, sa = requests.Session(), requests.Session()

    def besar():
        gate.wait()
        out["b"] = sb.post(f"{API}/rfid/print-jobs", headers=_h(), json={"roll_ids": rolls, "kind": "rfid_tag"}, timeout=300)

    def kecil():
        gate.wait()
        r = sa.post(f"{API}/rfid/print-jobs", headers=_h(), json={"roll_ids": [target], "kind": "rfid_tag"}, timeout=120)
        out["a"] = r
        if r.status_code == 200:   # gudang uji tanpa printer → tandai tercetak (izin persetujuan) = label terkonfirmasi
            out["am"] = sa.post(f"{API}/rfid/print-jobs/{r.json()['id']}/mark-printed", headers=_h(),
                                json={"reason": "uji balapan N-1"}, timeout=120)
    ts = [threading.Thread(target=besar), threading.Thread(target=kecil)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(320)
    assert out["b"].status_code in (200, 409), out["b"].text[:300]
    tid = DB.inventory_rolls.find_one({"id": target})["rfid_tag_id"]
    confirmed = DB.rfid_print_jobs.count_documents({"items": {"$elemMatch": {"tag_id": tid, "status": "confirmed"}}})
    opened = DB.rfid_print_jobs.count_documents({"items": {"$elemMatch": {"tag_id": tid, "status": {"$in": OPEN}}}})
    assert confirmed + opened == 1, (confirmed, opened, out["a"].status_code, (out.get("am") or out["a"]).text[:200])
    skip = [x.get("code") for x in (out["b"].json().get("skipped") or [])] if out["b"].status_code == 200 else []
    print(f"\n[N-1] job kecil {out['a'].status_code} · tandai {getattr(out.get('am'), 'status_code', '-')} · job besar "
          f"{out['b'].status_code} · dilewati {skip}")
    for rid in rolls[:-1]:   # roll lain: tepat satu label di antrean
        t = DB.inventory_rolls.find_one({"id": rid})["rfid_tag_id"]
        assert len(_open_jobs_with_tag(t)) == 1, rid
