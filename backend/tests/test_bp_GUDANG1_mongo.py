"""GUDANG-1 (U08, T-41) di MongoDB ASLI: harga pokok banyak roll diisi dua orang bersamaan, server dihentikan paksa di tengah 300 roll,
dibatalkan sesudah sebagian terjual; dan berkas unduhan dari menu gudang = layarnya.

Uji HTTP terhadap server yang sedang berjalan (`REACT_APP_BACKEND_URL`), membaca dan menyiapkan roll di database uji lokal
(`MONGO_URL`/`DB_NAME`). Tidak untuk database berisi data nyata. Roll, barang, dan isiannya dihapus di akhir; jurnalnya dibalik.
"""
import os
import signal
import subprocess
import sys
import textwrap
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pymongo
import pytest
import requests

BASE = os.environ.get("REACT_APP_BACKEND_URL", "http://localhost:8001").rstrip("/") + "/api"
DB = pymongo.MongoClient(os.environ["MONGO_URL"])[os.environ.get("DB_NAME", "test_database")]
ENT = "ent_ksc"
URL = f"{BASE}/finance/harga-pokok"
BACKEND = Path(__file__).resolve().parents[1]


def _masuk(email):
    r = requests.post(f"{BASE}/auth/login", json={"email": email, "password": "demo12345"}, timeout=60)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}", "X-Entity-Id": ENT}


@pytest.fixture(scope="module")
def admin():
    return _masuk("admin@kainnusantara.id")


@pytest.fixture(scope="module")
def finance():
    return _masuk("finance@kainnusantara.id")


@pytest.fixture
def kain():
    """Barang uji beserta `n` roll stok awal tanpa harga pokok; semuanya dihapus sesudahnya."""
    dibuat = []

    def _buat(n, sisa=25.0):
        pid = f"prod_ujihpk_{uuid.uuid4().hex[:8]}"
        DB.products.insert_one({"id": pid, "name": f"Kain Uji {pid[-4:]}", "sku": pid.upper(), "base_unit": "yard", "status": "active", "harga_pokok": 0})
        DB.inventory_rolls.insert_many([{
            "id": f"roll_{pid[-8:]}_{i:04d}", "roll_no": f"UJI-{pid[-4:]}-{i:04d}", "product_id": pid, "owner_entity_id": ENT, "warehouse_id": "wh_jakarta",
            "status": "available", "length_initial": sisa, "length_remaining": sisa, "unit": "yard", "grade": "A", "unit_cost": None, "base_unit_cost": 0,
            "cost_missing": True, "acquired": {"via": "initial", "ref_id": "manual"}, "created_at": "2026-01-02T00:00:00+00:00"} for i in range(n)])
        dibuat.append(pid)
        return pid
    yield _buat
    for pid in dibuat:
        DB.inventory_rolls.delete_many({"product_id": pid})
        DB.products.delete_one({"id": pid})
        DB.pengisian_harga_pokok.delete_many({"product_ids": pid})
        DB.roll_cost_history.delete_many({"roll_id": {"$regex": f"^roll_{pid[-8:]}_"}})


def _isi(h, pid, harga, kunci=""):
    return requests.post(URL, headers={**h, "Idempotency-Key": kunci or uuid.uuid4().hex}, timeout=120,
                         json={"kelompok": [{"product_ids": [pid], "satuan": "yard", "nama": "Kain uji", "harga": harga}]})


def _batal(h, did, alasan="uji selesai"):
    return requests.post(f"{URL}/{did}/batal", headers={**h, "Idempotency-Key": uuid.uuid4().hex}, json={"alasan": alasan}, timeout=120)


def _selisih(h):
    r = requests.get(f"{BASE}/gl/inventory-reconciliation", headers=h, timeout=120)
    assert r.status_code == 200, r.text
    return next(x["difference"] for x in r.json()["rows"] if x["entity_id"] == ENT)


def _jurnal(did, jenis="inventory_opening_cost"):
    return list(DB.journal_entries.find({"source_type": jenis, "source_id": did, "status": {"$ne": "void"}}))


def test_dua_orang_bersamaan(admin, finance, kain):
    pid, awal = kain(200), _selisih(admin)
    with ThreadPoolExecutor(4) as ex:
        hasil = [f.result() for f in [ex.submit(_isi, h, pid, harga) for h, harga in ((admin, 10_000), (finance, 20_000), (admin, 30_000), (finance, 40_000))]]
    assert {r.status_code for r in hasil} <= {200, 409}, [r.text for r in hasil]
    menang = [r.json() for r in hasil if r.status_code == 200 and r.json()["roll"]]
    assert len(menang) == 1 and menang[0]["roll"] == 200, [r.text[:200] for r in hasil]
    did = menang[0]["dokumen"][0]["id"]
    assert len(DB.inventory_rolls.distinct("unit_cost", {"product_id": pid})) == 1
    assert len(_jurnal(did)) == 1 and abs(_selisih(admin) - awal) < 1
    # kiriman ulang yang sama (jaringan putus) = isian yang sama
    k = uuid.uuid4().hex
    pid2 = kain(20)
    with ThreadPoolExecutor(3) as ex:
        ulang = [f.result() for f in [ex.submit(_isi, admin, pid2, 5_000, k) for _ in range(3)]]
    assert any(r.status_code == 200 for r in ulang) and {r.status_code for r in ulang} <= {200, 409}
    did2 = _isi(admin, pid2, 5_000, k).json()["dokumen"][0]["id"]
    assert DB.pengisian_harga_pokok.count_documents({"product_ids": pid2}) == 1 and len(_jurnal(did2)) == 1
    for d in (did, did2):
        assert _batal(finance, d).json()["status"] == "batal"
    assert abs(_selisih(admin) - awal) < 1


def test_server_dihentikan_paksa_di_tengah_banyak_roll(admin, finance, kain):
    pid, awal = kain(300), _selisih(admin)
    skrip = textwrap.dedent(f"""
        import asyncio, sys
        sys.path.insert(0, {str(BACKEND)!r})
        async def main():
            from services import harga_pokok_roll as hpr
            from db import db
            hpr.POTONG = 20
            asli = type(db.inventory_rolls).bulk_write
            async def lambat(self, *a, **k):
                r = await asli(self, *a, **k)
                await asyncio.sleep(0.3)
                return r
            type(db.inventory_rolls).bulk_write = lambat
            await hpr.isi({ENT!r}, [{{"product_ids": [{pid!r}], "satuan": "yard", "nama": "Kain uji", "harga": 7000}}], dilihat_pada="", kunci="uji-mati-{pid}",
                          actor={{"id": "uji", "name": "Uji mati"}})
        asyncio.run(main())
    """)
    anak = subprocess.Popen([sys.executable, "-c", skrip], cwd=str(BACKEND), env=os.environ.copy())
    batas = time.time() + 60
    while time.time() < batas and anak.poll() is None and DB.inventory_rolls.count_documents({"product_id": pid, "unit_cost": 7000}) < 60:
        time.sleep(0.02)
    anak.send_signal(signal.SIGKILL)
    anak.wait()
    terisi = DB.inventory_rolls.count_documents({"product_id": pid, "unit_cost": 7000})
    assert 60 <= terisi < 300, terisi
    doc = DB.pengisian_harga_pokok.find_one({"product_ids": pid})
    assert doc["status"] == "proses" and not _jurnal(doc["id"])
    # orang lain membuka lagi sesudah kuncinya lepas sendiri (60 detik) dan mengetik harga lain: isian yang terhenti dituntaskan dulu
    for _ in range(12):
        r = _isi(finance, pid, 9_000)
        if r.status_code != 409:
            break
        time.sleep(7)
    assert r.status_code == 200 and r.json()["roll"] == 0, r.text
    assert DB.inventory_rolls.distinct("unit_cost", {"product_id": pid}) == [7000]
    doc = DB.pengisian_harga_pokok.find_one({"id": doc["id"]})
    assert (doc["status"], doc["jumlah_roll"], doc["nilai"]) == ("selesai", 300, 300 * 25 * 7000.0)
    assert len(_jurnal(doc["id"])) == 1 and abs(_selisih(admin) - awal) < 1
    assert DB.roll_cost_history.count_documents({"ref_id": doc["id"]}) == 300
    # sebagian terjual sesudah diisi, lalu dibatalkan: yang dibalik hanya sisanya
    DB.inventory_rolls.update_many({"product_id": pid, "roll_no": {"$regex": "-00[0-4]"}}, {"$set": {"length_remaining": 10.0}})
    b = _batal(admin, doc["id"]).json()
    assert (b["status"], b["batal"]["jumlah_roll"], b["batal"]["nilai"]) == ("batal", 300, (50 * 10 + 250 * 25) * 7000.0), b
    assert _jurnal(doc["id"], "inventory_opening_cost_reversal")[0]["total_debit"] == b["batal"]["nilai"]
    # 50 roll × 15 yd dikurangi langsung di database tanpa jurnal kiriman: jurnal penyeimbang supaya database uji kembali seperti semula
    sisa = 50 * 15 * 7000.0
    assert abs(_selisih(admin) - (awal - sisa)) < 1
    j = requests.post(f"{BASE}/gl/journal", headers=admin, timeout=60, json={"date": doc["tanggal"], "description": "penyeimbang uji GUDANG-1", "lines": [
        {"account_code": "5-1000", "debit": sisa, "credit": 0}, {"account_code": "1-1300", "debit": 0, "credit": sisa}]})
    if j.status_code != 200:
        DB.journal_entries.insert_one({"id": f"je_uji_{pid[-8:]}", "number": f"UJI/{pid[-8:]}", "entity_id": ENT, "date": doc["tanggal"], "status": "posted", "source_type": "uji",
                                       "source_id": pid, "total_debit": sisa, "total_credit": sisa, "lines": [
                                           {"account_code": "5-1000", "debit": sisa, "credit": 0.0}, {"account_code": "1-1300", "debit": 0.0, "credit": sisa}]})
    assert abs(_selisih(admin) - awal) < 1


def test_unduhan_menu_gudang_sama_dengan_layar(admin):
    """Berkas CSV sungguhan dari menu gudang memuat roll yang sama banyaknya dengan layarnya, dari semua PT, tanpa kolom harga pokok."""
    lokasi = DB.inventory_rolls.aggregate([{"$match": {"status": "available"}}, {"$group": {"_id": "$warehouse_id", "n": {"$sum": 1}}}, {"$sort": {"n": -1}}])
    gudang = next(x["_id"] for x in lokasi if x["_id"] and x["n"] < 5000)
    for pt, saring in (("all", ""), (ENT, ""), ("ent_kanda", ":ent_kanda")):
        h = {**admin, "X-Entity-Id": pt, "X-Lingkup-Kerja": f"gudang{saring}", "X-Location-Scope": f"wh:{gudang}"}
        layar = requests.get(f"{BASE}/inventory/rolls", headers=h, params={"page": 1, "page_size": 1}, timeout=60).json()["total"]
        r = requests.post(f"{BASE}/export-center/quick", headers=h, json={"dataset": "inventory_rolls", "format": "csv", "label": "roll"}, timeout=120)
        assert r.status_code == 200, r.text[:300]
        baris = [b for b in r.content.decode("utf-8-sig").splitlines() if b.strip()]
        assert "HPP" not in baris[0]
        assert int(r.headers["X-Export-Rows"]) == len(baris) - 1 == layar, (pt, saring, layar, len(baris))


# ── sesudah ditinjau: butir 1, 2, 5, 12 (alur barang lengkapnya di `scripts/uji_mati/harga_pokok.py`) ──
def _pesan_potong(pid, rolls, qty=30.0):
    so = f"so_{pid}"
    DB.sales_orders.insert_one({"id": so, "number": so, "entity_id": ENT, "status": "confirmed", "items": [], "created_at": "2026-12-28T00:00:00+00:00"})
    for r in rolls:
        DB.inventory_rolls.update_one({"id": r}, {"$set": {"length_reserved": qty, "length_reservations": [
            {"id": f"rsv_{r}", "qty": qty, "ref": {"type": "sales_order", "id": so}, "status": "reserved"}]}})


def _potong(h, rid):
    return requests.post(f"{BASE}/inventory/rolls/{rid}/reservations/rsv_{rid}/cut", headers={**h, "Idempotency-Key": uuid.uuid4().hex}, timeout=120,
                         json={"actual_length": 28, "waste": 2, "waste_reason": "ujung kotor sekali"})


@pytest.mark.parametrize("jeda", [0.0, 0.06, 0.15])
def test_potong_dan_isi_bersamaan_lalu_dibatalkan(admin, finance, kain, jeda):
    pid, awal = kain(20, sisa=100.0), _selisih(admin)
    ids = [r["id"] for r in DB.inventory_rolls.find({"product_id": pid}, {"id": 1})]
    _pesan_potong(pid, ids)
    try:
        with ThreadPoolExecutor(10) as ex:
            isi = ex.submit(_isi, finance, pid, 10_000)
            time.sleep(jeda)
            potong = [f.result() for f in [ex.submit(_potong, admin, r) for r in ids]]
            isi = isi.result()
        assert isi.status_code == 200 and {r.status_code for r in potong} == {200}, (isi.text, [r.text[:200] for r in potong if r.status_code != 200][:2])
        assert abs(_selisih(admin) - awal) < 1
        _isi(finance, pid, 10_000)      # potongan yang lahir sebelum harganya diisi masih di daftar
        assert DB.inventory_rolls.distinct("unit_cost", {"product_id": pid}) == [10_000] and abs(_selisih(admin) - awal) < 1
        for d in DB.pengisian_harga_pokok.find({"product_ids": pid}, {"id": 1}):
            assert _batal(finance, d["id"]).json()["status"] == "batal"
        assert DB.inventory_rolls.distinct("unit_cost", {"product_id": pid}) == [None] and abs(_selisih(admin) - awal) < 1
    finally:
        DB.sales_orders.delete_one({"id": f"so_{pid}"})


def test_ongkos_perbaikan_lalu_harganya(admin, finance, kain):
    pid, awal = kain(2, sisa=100.0), _selisih(admin)
    a, _b = [r["id"] for r in DB.inventory_rolls.find({"product_id": pid}, {"id": 1})]

    def kirim(jalur, badan):
        r = requests.post(f"{BASE}{jalur}", headers={**admin, "Idempotency-Key": uuid.uuid4().hex}, json=badan, timeout=120)
        assert r.status_code == 200, r.text
        return r.json()
    ro = kirim("/repair-orders", {"kind": "perbaikan", "partner_type": "internal", "roll_ids": [a], "lines": [{"roll_id": a}], "reason": "uji",
                                  "cost": {"basis": "lumpsum", "rate": 100_000}})["id"]
    kirim(f"/repair-orders/{ro}/send", {})
    kirim(f"/repair-orders/{ro}/receive", {"lines": [{"roll_id": a, "qty_out": 100, "grade": "A"}], "actual_cost": 100_000})
    d = _isi(finance, pid, 10_000).json()
    assert (d["nilai"], d["dokumen"][0]["ongkos"]) == (2_000_000, 100_000) and abs(_selisih(admin) - awal) < 1
    assert sum(r["length_remaining"] * r["unit_cost"] for r in DB.inventory_rolls.find({"product_id": pid})) == 2_100_000
    assert _batal(finance, d["dokumen"][0]["id"]).json()["batal"]["nilai"] == 2_000_000 and abs(_selisih(admin) - awal) < 1


def test_tambah_stok_tanpa_harga(admin, kain):
    pid, awal = kain(1), _selisih(admin)
    DB.products.update_one({"id": pid}, {"$set": {"cost_price": 5_000, "standard_cost": 5_000}})
    r = requests.post(f"{BASE}/inventory/initial-stock", headers={**admin, "Idempotency-Key": uuid.uuid4().hex}, timeout=120, json={
        "product_id": pid, "warehouse_id": "wh_jakarta", "quantity": 10, "unit": "yard", "lot": "UJI", "grade": "A", "owner_entity_id": ENT})
    assert r.status_code == 200, r.text
    assert DB.inventory_rolls.find_one({"id": r.json()["roll_id"]})["cost_missing"] is True and abs(_selisih(admin) - awal) < 1
