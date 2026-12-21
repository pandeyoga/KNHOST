"""ADAPTASI P4 (Review Focus 4) — di MongoDB ASLI: dua staf mengoreksi roll yang SAMA hampir bersamaan dengan
`expected` yang sama. Harapan tiap putaran: tepat satu 200 dan satu 409 (`ROLL_CHANGED` / `ROLL_BUSY`, membawa data roll
terbaru); tepat SATU mutasi `roll_correction`; qty akhir = koreksi yang menang; jurnal (mode adaptasi mati) tepat satu.

Uji HTTP terhadap backend yang sedang berjalan (`REACT_APP_BACKEND_URL`) di database uji lokal (`MONGO_URL`/`DB_NAME`,
mis. salinan data acuan sekali pakai). Produk & roll uji disisipkan langsung sebagai FIXTURE (produk khusus uji, jadi
saldo yang dibangun ulang hanya milik produk itu) lalu semuanya dihapus: roll, mutasi, dokumen koreksi, jurnal, audit,
saldo, produk. Tidak untuk data nyata.

    REACT_APP_BACKEND_URL=http://127.0.0.1:8093 MONGO_URL=… DB_NAME=kn_uji_adp34 \\
        python -m pytest backend/tests/test_bp_ADP6_koreksi_balapan.py -n 0 -q
"""
import os
import uuid
from concurrent.futures import ThreadPoolExecutor

import pymongo
import pytest
import requests

BASE = os.environ.get("REACT_APP_BACKEND_URL", "http://localhost:8001").rstrip("/") + "/api"
DB = pymongo.MongoClient(os.environ["MONGO_URL"])[os.environ.get("DB_NAME", "test_database")]
TAG = uuid.uuid4().hex[:8]
OWNER = "ent_ksc"
PUTARAN = 5
ROLLS = []
PRODUK = f"prd_TEST_ADP6_{TAG}"


def _login():
    r = requests.post(f"{BASE}/auth/login", json={"email": "admin@kainnusantara.id", "password": "demo12345"}, timeout=30)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}", "X-Entity-Id": OWNER}


def _roll(i: int) -> dict:
    wh = DB.warehouses.find_one({"active": {"$ne": False}}, {"_id": 0, "id": 1})
    if not DB.products.find_one({"id": PRODUK}, {"_id": 1}):
        DB.products.insert_one({"id": PRODUK, "sku": PRODUK.upper(), "name": f"Kain Uji ADP6 {TAG}", "base_unit": "meter",
                                "grade": "A", "status": "active"})
    rid = f"roll_TEST_ADP6_{TAG}_{i}"
    doc = {"id": rid, "roll_no": f"TA6-{TAG}-{i}", "product_id": PRODUK, "warehouse_id": wh["id"],
           "owner_entity_id": OWNER, "length_remaining": 55.0, "length_initial": 55.0,
           "unit": "meter", "status": "available", "bin_id": None, "bin_code": "", "grade": "A",
           "lot": f"LOT-A6-{TAG}", "dye_lot": "LOT 7", "unit_cost": 10.0, "reserved_ref": None}
    DB.inventory_rolls.insert_one(dict(doc))
    ROLLS.append(rid)
    return doc


@pytest.fixture(scope="module", autouse=True)
def bersih():
    yield
    movs = list(DB.inventory_movements.find({"roll_id": {"$in": ROLLS}}, {"_id": 0, "source_doc_id": 1}))
    DB.journal_entries.delete_many({"source_type": "cycle_count_variance",
                                    "source_id": {"$in": [m["source_doc_id"] for m in movs if m.get("source_doc_id")]}})
    DB.inventory_movements.delete_many({"roll_id": {"$in": ROLLS}})
    DB.audit_logs.delete_many({"entity_type": "inventory_roll", "entity_id": {"$in": ROLLS}})
    DB.roll_corrections.delete_many({"roll_id": {"$in": ROLLS}})
    DB.inventory_rolls.delete_many({"id": {"$in": ROLLS}})
    DB.inventory_balances.delete_many({"product_id": PRODUK})
    DB.products.delete_many({"id": PRODUK})


def test_dua_koreksi_serentak():
    h = _login()
    for i in range(PUTARAN):
        roll = _roll(i)
        exp = {"length_remaining": 55.0, "lot": "LOT 7", "grade": "A", "bin_id": None}
        url = f"{BASE}/inventory/rolls/{roll['id']}/correct"

        def kirim(qty):
            return requests.post(url, headers=h, timeout=60,
                                 json={"changes": {"qty": qty}, "reason": f"uji balapan {TAG}", "expected": exp})

        with ThreadPoolExecutor(2) as ex:
            hasil = [f.result() for f in [ex.submit(kirim, q) for q in (50, 52)]]
        kode = sorted(x.status_code for x in hasil)
        assert kode == [200, 409], [x.text[:200] for x in hasil]
        menang = next(x for x in hasil if x.status_code == 200).json()
        kalah = next(x for x in hasil if x.status_code == 409).json()["detail"]
        assert kalah["code"] in ("ROLL_CHANGED", "ROLL_BUSY") and kalah["roll"]["id"] == roll["id"], kalah
        movs = list(DB.inventory_movements.find({"roll_id": roll["id"], "movement_type": "roll_correction"}, {"_id": 0}))
        assert len(movs) == 1, movs
        akhir = DB.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0})
        assert akhir["length_remaining"] == menang["roll"]["length_remaining"] == 55 + movs[0]["quantity"]
        assert "correction_op" not in akhir, "kunci koreksi dilepas"
        assert DB.journal_entries.count_documents({"source_type": "cycle_count_variance",
                                                   "source_id": movs[0]["source_doc_id"], "status": {"$ne": "void"}}) == 1
