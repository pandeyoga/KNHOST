"""ADAPTASI P1a — posting Barang Masuk Manual SERENTAK di MongoDB ASLI (rencana "Review Focus" 1: klik ganda / kirim
ulang posting tidak boleh menggandakan roll).

Uji tiruan (`tests_mem/test_ADP1_barang_masuk_manual.py`) tidak menguji balapan; uji ini membuktikan klaim CAS draft →
posting di MongoDB asli, lewat API (backend uji sendiri atas database uji `MONGO_URL`/`DB_NAME`). Pola:
`test_bp_KB4_bersamaan.py`. Tidak untuk data nyata.

Kasus `test_posting_paralel_sekali`: 3 putaran × satu draf BMM (PT Kanda, 3 panjang roll) → 5 `POST …/post` serentak
(tanpa kunci idempotensi — yang diuji klaim dokumennya) → tepat satu 200, empat 409; roll lahir tepat 3, mutasi
`manual_receipt` tepat 3, dokumen `posted` dengan 3 `roll_ids`.

Kasus `test_ambil_alih_paralel_sekali` (perbaikan tinjauan 1): posting yang tertinggal `posting` tanpa detak lebih dari
`KLAIM_BASI_MENIT` (proses mati) → 5 `POST …/post` serentak → tepat satu mengambil alih (200), empat 409; roll tepat 3.
Posting yang masih segar tetap 409 untuk semua.

Pembersihan: roll, mutasi, saldo, lot, dokumen, produk, dan gudang uji (bertanda TAG) dihapus; pengaturan mode adaptasi
PT dikembalikan ke nilai sebelum uji.
"""
import os
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pymongo
import pytest
import requests

BASE = os.environ.get("REACT_APP_BACKEND_URL", "http://localhost:8001").rstrip("/") + "/api"
DB = pymongo.MongoClient(os.environ["MONGO_URL"])[os.environ.get("DB_NAME", "test_database")]
TAG = uuid.uuid4().hex[:8]
ENT = "ent_kanda"
URL = f"{BASE}/inventory/manual-receipts"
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
        "reason": f"uji ADP1 posting serentak {TAG}"}]})
    assert r.status_code == 200, r.text


@pytest.fixture(scope="module")
def admin():
    h = _login("admin@kainnusantara.id")
    r = requests.get(f"{BASE}/inventory/adaptasi/status", headers=h, timeout=30)
    assert r.status_code == 200, r.text
    semula = bool(r.json()["aktif"])
    # G1-I putaran 4 — mode tidak bisa dinyalakan di PT yang sudah bersaldo awal persediaan (data acuan sudah): selama
    # penyalaannya saja, saldo awal PT uji ditandai batal lalu dikembalikan.
    saldo_awal = {"entity_id": ENT, "source_type": "inventory_opening", "status": {"$ne": "void"}}
    ditandai = [j["id"] for j in DB.journal_entries.find({**saldo_awal, "reversed": {"$ne": True}}, {"id": 1})]
    DB.journal_entries.update_many({"id": {"$in": ditandai}}, {"$set": {"reversed": True}})
    try:
        _mode(h, True)
    finally:
        DB.journal_entries.update_many({"id": {"$in": ditandai}}, {"$unset": {"reversed": ""}})
    yield h
    _mode(h, semula)


@pytest.fixture(scope="module")
def data_uji():
    pid, wid = f"prod_adp1_{TAG}", f"wh_adp1_{TAG}"
    DB.products.insert_one({"id": pid, "sku": f"ADP1-{TAG}".upper(), "name": f"Kain uji ADP1 {TAG}",
                            "base_unit": "meter", "grade": "A", "harga_pokok": 0, "status": "active", "_uji_adp1": TAG})
    DB.warehouses.insert_one({"id": wid, "code": f"ADP1-{TAG}", "name": f"Gudang uji ADP1 {TAG}", "roles": ["storage"],
                              "sharing_mode": "shared", "entity_ids": [], "active": True, "is_active": True,
                              "zones": [], "_uji_adp1": TAG})
    dok = []
    yield {"pid": pid, "wid": wid, "dok": dok}
    DB.inventory_movements.delete_many({"source_doc_id": {"$in": dok}})
    DB.inventory_rolls.delete_many({"acquired.ref_id": {"$in": dok}})
    DB.inventory_lots.delete_many({"source_ref.id": {"$in": dok}})
    DB.inventory_balances.delete_many({"product_id": pid})
    DB.manual_receipts.delete_many({"id": {"$in": dok}})
    DB.products.delete_one({"id": pid})
    DB.warehouses.delete_one({"id": wid})


def _draf(admin, data_uji, n):
    r = requests.post(URL, headers=admin, timeout=60, json={
        "warehouse_id": data_uji["wid"], "supplier_name": f"Pemasok uji {TAG}", "note": f"uji ADP1 {TAG} #{n}",
        "lines": [{"product_id": data_uji["pid"], "lot": f"LOT {TAG}", "unit": "yard", "lengths": [55, 52.5, 40]}]})
    assert r.status_code == 200, r.text
    data_uji["dok"].append(r.json()["id"])
    return r.json()["id"]


def _lampau(menit):
    return (datetime.now(timezone.utc) - timedelta(minutes=menit)).isoformat()


def test_ambil_alih_paralel_sekali(admin, data_uji):
    # posting masih segar (proses lain sedang jalan) → tidak diambil alih
    segar = _draf(admin, data_uji, "segar")
    DB.manual_receipts.update_one({"id": segar}, {"$set": {"status": "posting", "posting_token": f"pst_{TAG}_segar",
                                                           "posting_started_at": _lampau(1), "posting_beat_at": _lampau(0)}})
    hasil = _serentak(*[lambda: requests.post(f"{URL}/{segar}/post", headers=admin, timeout=120) for _ in range(SERENTAK)])
    assert sorted(x.status_code for x in hasil) == [409] * SERENTAK, [x.text[:200] for x in hasil]
    assert DB.inventory_rolls.count_documents({"acquired.ref_id": segar}) == 0
    # posting basi (proses mati) → tepat satu pengambil alih
    basi = _draf(admin, data_uji, "basi")
    DB.manual_receipts.update_one({"id": basi}, {"$set": {"status": "posting", "posting_token": f"pst_{TAG}_basi",
                                                          "posting_started_at": _lampau(30), "posting_beat_at": _lampau(20)}})
    hasil = _serentak(*[lambda: requests.post(f"{URL}/{basi}/post", headers=admin, timeout=120) for _ in range(SERENTAK)])
    kode = sorted(x.status_code for x in hasil)
    rolls = DB.inventory_rolls.count_documents({"acquired.via": "manual_receipt", "acquired.ref_id": basi})
    movs = DB.inventory_movements.count_documents({"movement_type": "manual_receipt", "source_doc_id": basi})
    doc = DB.manual_receipts.find_one({"id": basi}, {"_id": 0})
    print("\nADP1 ambil alih serentak (kode, roll, mutasi, status):", kode, rolls, movs, doc["status"])
    assert kode == [200] + [409] * (SERENTAK - 1), [x.text[:200] for x in hasil]
    assert rolls == 3 and movs == 3 and doc["status"] == "posted" and len(doc["roll_ids"]) == 3, doc
    assert doc["posting_reclaimed"]["from_beat_at"] and "posting_token" not in doc


def test_posting_paralel_sekali(admin, data_uji):
    ringkas = []
    for n in range(3):
        r = requests.post(URL, headers=admin, timeout=60, json={
            "warehouse_id": data_uji["wid"], "supplier_name": f"Pemasok uji {TAG}", "note": f"uji ADP1 {TAG} #{n}",
            "lines": [{"product_id": data_uji["pid"], "lot": f"LOT {TAG}", "unit": "yard", "lengths": [55, 52.5, 40]}]})
        assert r.status_code == 200, r.text
        bmm = r.json()["id"]
        data_uji["dok"].append(bmm)
        hasil = _serentak(*[lambda: requests.post(f"{URL}/{bmm}/post", headers=admin, timeout=120)
                            for _ in range(SERENTAK)])
        kode = sorted(x.status_code for x in hasil)
        rolls = DB.inventory_rolls.count_documents({"acquired.via": "manual_receipt", "acquired.ref_id": bmm})
        movs = DB.inventory_movements.count_documents({"movement_type": "manual_receipt", "source_doc_id": bmm})
        doc = DB.manual_receipts.find_one({"id": bmm}, {"_id": 0, "status": 1, "roll_ids": 1})
        ringkas.append((n, kode, rolls, movs, doc["status"]))
        assert kode == [200] + [409] * (SERENTAK - 1), [x.text[:200] for x in hasil]
        for x in hasil:
            if x.status_code == 409:
                assert x.json()["detail"]["code"] == "SUDAH_DIPOSTING", x.text
        assert rolls == 3 and movs == 3, (rolls, movs)
        assert doc["status"] == "posted" and len(doc["roll_ids"]) == 3, doc
        # kirim ulang sesudah jawaban hilang (jaringan putus) → 409, roll tetap 3
        again = requests.post(f"{URL}/{bmm}/post", headers=admin, timeout=60)
        assert again.status_code == 409, again.text
        assert DB.inventory_rolls.count_documents({"acquired.ref_id": bmm}) == 3
    print("\nADP1 posting serentak (putaran, kode, roll, mutasi, status):", ringkas)
