"""GUDANG-2 (T-40) di MongoDB ASLI, lewat server yang sedang berjalan: banyak orang menaruh ke tempat terakhir, kotak dihapus tepat saat roll ditaruh, dua orang
mengubah susunan bersamaan, roll yang sama ditaruh dua orang, dan server dihentikan paksa di tengah menaruh.

Uji HTTP terhadap `REACT_APP_BACKEND_URL`; membaca dan menyiapkan gudang serta rollnya di database uji lokal (`MONGO_URL`/`DB_NAME`). Tidak untuk database berisi
data nyata. Gudang, barang, roll, dan mutasinya dihapus di akhir.
"""
import copy
import os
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
BACKEND = Path(__file__).resolve().parents[1]


def _masuk(email):
    r = requests.post(f"{BASE}/auth/login", json={"email": email, "password": "demo12345"}, timeout=60)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}", "X-Entity-Id": "all", "X-Lingkup-Kerja": "gudang"}


@pytest.fixture(scope="module")
def admin():
    return _masuk("admin@kainnusantara.id")


@pytest.fixture(scope="module")
def kepala():
    return _masuk("wh.admin@kainnusantara.id")


@pytest.fixture
def gudang():
    t = uuid.uuid4().hex[:8]
    wh, pid = f"wh_g2_{t}", f"prod_g2_{t}"
    kotak = [{"id": f"k{i}_{t}", "code": f"K{i}-{t}".upper(), "capacity_rolls": c} for i, c in enumerate((3, None, None, None))]
    DB.warehouses.insert_one({"id": wh, "name": f"Gudang Uji {t}", "code": t.upper(), "city": "Bandung", "active": True, "sharing_mode": "shared", "entity_ids": [],
                              "zones": [{"id": f"z_{t}", "name": "Zona A", "racks": [{"id": f"r_{t}", "name": "Rak A1", "levels": [{"id": f"l_{t}", "name": "Tingkat 1", "bins": kotak}]}]}]})
    DB.products.insert_one({"id": pid, "name": f"Kain Uji {t}", "sku": pid.upper(), "base_unit": "yard", "status": "active"})
    DB.inventory_rolls.insert_many([{
        "id": f"rl_{t}_{i:02d}", "roll_no": f"G2-{t}-{i:02d}", "product_id": pid, "owner_entity_id": "ent_kanda" if i % 2 else "ent_ksc", "warehouse_id": wh, "status": "available", "lot": "L1",
        "length_initial": 25.0, "length_remaining": 25.0, "unit": "yard", "grade": "A", "bin_id": None, "bin_code": "", "created_at": "2026-12-28T00:00:00+00:00"} for i in range(20)])
    yield {"id": wh, "kotak": [k["id"] for k in kotak], "roll": [f"rl_{t}_{i:02d}" for i in range(20)]}
    for k in ("inventory_rolls", "inventory_movements"):
        DB[k].delete_many({"product_id": pid})
    DB.products.delete_one({"id": pid})
    DB.warehouses.delete_one({"id": wh})
    DB.location_migrations.delete_many({"warehouse_id": wh})
    DB.bin_locks.delete_many({"bin_id": {"$in": [k["id"] for k in kotak]}})


def _taruh(h, roll, kotak, **isi):
    return requests.post(f"{BASE}/inventory/putaway", headers=h, json={"roll_id": roll, "bin_id": kotak, **isi}, timeout=60)


def _isi(kotak):
    return DB.inventory_rolls.count_documents({"bin_id": kotak})


def _mutasi(roll=None, kotak=None):
    return DB.inventory_movements.count_documents({"movement_type": "putaway", **({"roll_id": roll} if roll else {}), **({"to_bin_id": kotak} if kotak else {})})


def test_delapan_orang_ke_tiga_tempat_terakhir(admin, kepala, gudang):
    k = gudang["kotak"][0]
    with ThreadPoolExecutor(8) as ex:
        h = [f.result() for f in [ex.submit(_taruh, (admin, kepala)[i % 2], gudang["roll"][i], k) for i in range(8)]]
    kode = [r.status_code for r in h]
    assert kode.count(200) == 3 == _isi(k) == _mutasi(kotak=k), [r.text[:160] for r in h]
    assert set(kode) == {200, 409}
    # yang kalah karena menunggu terlalu lama boleh mencoba lagi, tetapi tetap tidak muat
    assert all(r.json()["detail"]["code"] == "BIN_CAPACITY_FULL" for r in [_taruh(admin, gudang["roll"][i], k) for i in range(8) if kode[i] != 200])
    assert DB.bin_locks.count_documents({"bin_id": k}) == 0


def test_roll_yang_sama_ditaruh_dua_orang(admin, kepala, gudang):
    r = gudang["roll"][0]
    with ThreadPoolExecutor(2) as ex:
        h = [f.result() for f in [ex.submit(_taruh, o, r, k, seen_bin_id="") for o, k in ((admin, gudang["kotak"][1]), (kepala, gudang["kotak"][2]))]]
    assert sorted(x.status_code for x in h) == [200, 409], [x.text[:160] for x in h]
    assert _mutasi(roll=r) == 1
    menang = next(x.json() for x in h if x.status_code == 200)
    assert DB.inventory_rolls.find_one({"id": r})["bin_id"] == menang["bin_id"]
    # tombol ditekan dua kali: tetap satu tempat
    with ThreadPoolExecutor(3) as ex:
        [f.result() for f in [ex.submit(_taruh, admin, r, menang["bin_id"], seen_bin_id=menang["bin_id"]) for _ in range(3)]]
    assert DB.inventory_rolls.find_one({"id": r})["bin_id"] == menang["bin_id"]


def test_kotak_dihapus_tepat_saat_roll_ditaruh(admin, kepala, gudang):
    """Diulang: kapan pun urutannya, tidak ada roll di alamat yang sudah tidak ada."""
    for n in range(6):
        w = DB.warehouses.find_one({"id": gudang["id"]}, {"_id": 0})
        k = f"kx{n}_{gudang['id']}"
        z = w["zones"]
        z[0]["racks"][0]["levels"][0]["bins"].append({"id": k, "code": f"X{n}"})
        DB.warehouses.update_one({"id": gudang["id"]}, {"$set": {"zones": z}, "$inc": {"zones_rev": 1}})
        tanpa = copy.deepcopy(z)
        tanpa[0]["racks"][0]["levels"][0]["bins"] = [b for b in tanpa[0]["racks"][0]["levels"][0]["bins"] if b["id"] != k]
        rev = (w.get("zones_rev") or 0) + 1
        with ThreadPoolExecutor(3) as ex:
            taruh = [ex.submit(_taruh, kepala, gudang["roll"][10 + n], k)]
            time.sleep(0.004 * n)
            hapus = ex.submit(requests.put, f"{BASE}/warehouses/{gudang['id']}/structure", headers=admin, json={"zones": tanpa, "rev": rev}, timeout=60)
            taruh, hapus = taruh[0].result(), hapus.result()
        ada = any(b["id"] == k for b in DB.warehouses.find_one({"id": gudang["id"]})["zones"][0]["racks"][0]["levels"][0]["bins"])
        assert (taruh.status_code == 200) == ada == bool(_isi(k)), (n, taruh.text[:160], hapus.text[:160])
        assert (hapus.status_code == 200) != ada


def test_lima_orang_menambah_rak_bersamaan(admin, kepala, gudang):
    """Nomor susunan yang sama: satu yang masuk, yang lain diberi tahu. Sesudah membaca ulang semuanya masuk dan tidak ada yang hilang."""
    url = f"{BASE}/warehouses/{gudang['id']}"

    def tambah(i, tunggu_habis=False):
        h = (admin, kepala)[i % 2]
        for _ in range(20):
            d = requests.get(f"{url}/locations", headers=h, timeout=60).json()
            z = d["zones"]
            z[0]["racks"].append({"id": f"rb{i}_{gudang['id']}", "name": f"Rak B{i}", "levels": [{"id": f"lb{i}_{gudang['id']}", "name": "Tingkat 1", "bins": [{"id": f"kb{i}_{gudang['id']}", "code": f"B{i}"}]}]})
            r = requests.put(f"{url}/structure", headers=h, json={"zones": z, "rev": d["rev"]}, timeout=60)
            if r.status_code == 200:
                return 200
            assert r.status_code == 409 and r.json()["detail"]["code"] == "SUSUNAN_BERUBAH", r.text
        return 409
    with ThreadPoolExecutor(5) as ex:
        assert [f.result() for f in [ex.submit(tambah, i) for i in range(5)]] == [200] * 5
    assert sorted(r["name"] for r in DB.warehouses.find_one({"id": gudang["id"]})["zones"][0]["racks"]) == ["Rak A1", *[f"Rak B{i}" for i in range(5)]]


def test_server_mati_di_tengah_menaruh(admin, gudang):
    """Prosesnya dimatikan sesudah kotaknya terkunci, sebelum rollnya ditulis: rollnya tetap di tempat semula, dan kotaknya terbuka sendiri."""
    k, r = gudang["kotak"][1], gudang["roll"][5]
    skrip = textwrap.dedent(f"""
        import asyncio, os, sys
        sys.path.insert(0, {str(BACKEND)!r})
        async def main():
            from services import location_service as ls, placement_rules as pr
            asli = pr.acquire_bin_lock
            async def mati(*a, **k):
                await asli(*a, **k)
                os._exit(9)
            pr.acquire_bin_lock = mati
            await ls.putaway_roll({r!r}, {k!r}, actor={{"id": "uji", "name": "Uji mati"}})
        asyncio.run(main())
    """)
    assert subprocess.run([sys.executable, "-c", skrip], cwd=str(BACKEND), env=os.environ.copy(), timeout=90).returncode == 9
    assert DB.inventory_rolls.find_one({"id": r})["bin_id"] is None and _mutasi(roll=r) == 0
    batas, h = time.time() + 30, _taruh(admin, r, k)
    while h.status_code == 409 and time.time() < batas:
        assert "sedang diisi petugas lain" in h.text
        time.sleep(1)
        h = _taruh(admin, r, k)
    assert h.status_code == 200, h.text
    assert DB.inventory_rolls.find_one({"id": r})["bin_id"] == k and _mutasi(roll=r) == 1


def test_roll_yang_dikirim_saat_ditaruh(admin, gudang):
    """Roll yang keburu dikirim tidak bisa ditaruh; yang ditaruh tidak menghidupkannya kembali."""
    for n, r in enumerate(gudang["roll"][:6]):
        def kirim():
            time.sleep(0.003 * n)
            DB.inventory_rolls.update_one({"id": r}, {"$set": {"status": "in_transit_sales"}})
        with ThreadPoolExecutor(2) as ex:
            a, b = ex.submit(_taruh, admin, r, gudang["kotak"][3]), ex.submit(kirim)
            a, b = a.result(), b.result()
        d = DB.inventory_rolls.find_one({"id": r})
        assert d["status"] == "in_transit_sales"
        assert _mutasi(roll=r) == (1 if a.status_code == 200 else 0), a.text
        assert _taruh(admin, r, gudang["kotak"][2]).status_code in (400, 409)


def _ganti_kode(h, wh, ubah):
    """Seperti jendela Ubah rak: susunan terbaru dibaca, kodenya diganti, dikirim beserta nomornya; ditolak karena nomornya lama = dibaca lagi."""
    url = f"{BASE}/warehouses/{wh}"
    for _ in range(20):
        d = requests.get(f"{url}/locations", headers=h, timeout=60).json()
        for b in (b for z in d["zones"] for rk in z["racks"] for lv in rk["levels"] for b in lv["bins"]):
            b["code"] = ubah.get(b["id"], b["code"])
        r = requests.put(f"{url}/structure", headers=h, json={"zones": d["zones"], "rev": d["rev"]}, timeout=60)
        if r.status_code != 409:
            return r.status_code
    return 409


def _kode_cocok(wh):
    """Kode di setiap roll = kode raknya di susunan sekarang."""
    w = DB.warehouses.find_one({"id": wh})
    kode = {b["id"]: b["code"] for z in w["zones"] for rk in z["racks"] for lv in rk["levels"] for b in lv["bins"]}
    return [(r["id"], r.get("bin_code"), kode.get(r["bin_id"])) for r in DB.inventory_rolls.find({"warehouse_id": wh, "bin_id": {"$nin": [None, ""]}}) if r.get("bin_code") != kode.get(r["bin_id"])]


def test_kode_rak_diganti_saat_roll_ditaruh_dan_dua_orang_mengganti(admin, kepala, gudang):
    k1, k2 = gudang["kotak"][1], gudang["kotak"][2]
    for r in gudang["roll"][:6]:
        assert _taruh(admin, r, k1).status_code == 200
    for n in range(4):   # menaruh dan mengganti kode bersamaan, urutannya bergeser tiap kali
        with ThreadPoolExecutor(6) as ex:
            t = [ex.submit(_taruh, (admin, kepala)[i % 2], r, k1) for i, r in enumerate(gudang["roll"][6 + 3 * n:9 + 3 * n])]
            time.sleep(0.003 * n)
            g = [ex.submit(_ganti_kode, admin, gudang["id"], {k1: f"G-{n}7"}), ex.submit(_ganti_kode, kepala, gudang["id"], {k2: f"H-{n}8"})]
            assert {x.result() for x in g} == {200}
            assert {x.result().status_code for x in t} <= {200, 409}
        assert _kode_cocok(gudang["id"]) == [], n
    w = DB.warehouses.find_one({"id": gudang["id"]})
    assert w["kode_rak_rev"] == w["zones_rev"]
    assert {b["code"] for b in w["zones"][0]["racks"][0]["levels"][0]["bins"]} >= {"G-37", "H-38"}


@pytest.mark.parametrize("titik", ["sesudah_susunan", "di_tengah_roll"])
def test_server_mati_saat_kode_rak_diganti(admin, gudang, titik):
    """Dimatikan sesudah susunannya tersimpan tetapi sebelum (atau di tengah) kode di rollnya disamakan: diteruskan saat server menyala, sekali saja."""
    k1, k2 = gudang["kotak"][1], gudang["kotak"][2]
    for i, r in enumerate(gudang["roll"][:10]):
        assert _taruh(admin, r, (k1, k2)[i % 2]).status_code == 200
    skrip = textwrap.dedent(f"""
        import asyncio, os, sys
        sys.path.insert(0, {str(BACKEND)!r})
        async def main():
            from db import db
            from services import location_service as ls
            if {titik!r} == "sesudah_susunan":
                async def mati(*_a, **_k):
                    os._exit(9)
                ls.selaraskan_kode_rak = mati
            else:
                asli = type(db.inventory_rolls).bulk_write
                async def separuh(self, ops, **k):
                    await asli(self, ops[:1], **k)
                    os._exit(9)
                type(db.inventory_rolls).bulk_write = separuh
            w = await db.warehouses.find_one({{"id": {gudang["id"]!r}}}, {{"_id": 0}})
            for b in w["zones"][0]["racks"][0]["levels"][0]["bins"]:
                b["code"] = {{ {k1!r}: "G-77", {k2!r}: "H-88" }}.get(b["id"], b["code"])
            await ls.save_warehouse_structure(w["id"], w["zones"], actor_name="uji", rev=w.get("zones_rev") or 0)
        asyncio.run(main())
    """)
    assert subprocess.run([sys.executable, "-c", skrip], cwd=str(BACKEND), env=os.environ.copy(), timeout=90).returncode == 9
    beda = _kode_cocok(gudang["id"])
    assert len(beda) == (10 if titik == "sesudah_susunan" else 5), beda
    lanjut = "import asyncio, sys; sys.path.insert(0, %r)\nfrom services.location_service import sapu_kode_rak\nprint(asyncio.run(sapu_kode_rak()))" % str(BACKEND)
    out = subprocess.run([sys.executable, "-c", lanjut], cwd=str(BACKEND), env=os.environ.copy(), timeout=90, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr[-500:]
    assert _kode_cocok(gudang["id"]) == []
    ulang = subprocess.run([sys.executable, "-c", lanjut], cwd=str(BACKEND), env=os.environ.copy(), timeout=90, capture_output=True, text=True)
    assert "'gudang': 0" in ulang.stdout, ulang.stdout   # yang sudah sama tidak dikerjakan lagi


def test_rak_yang_sama_diganti_dua_kali_selagi_diselaraskan(admin, gudang):
    """Simpanan kedua mengembalikan kodenya selagi simpanan pertama masih mengganti kode di rollnya, dan yang pertama menulis paling akhir: kodenya tetap yang terbaru."""
    k1 = gudang["kotak"][1]
    for r in gudang["roll"][:8]:
        assert _taruh(admin, r, k1).status_code == 200
    skrip = textwrap.dedent(f"""
        import asyncio, sys
        sys.path.insert(0, {str(BACKEND)!r})
        async def main():
            from db import db
            from services import location_service as ls
            async def simpan(kode):
                w = await db.warehouses.find_one({{"id": {gudang["id"]!r}}}, {{"_id": 0}})
                b = next(b for b in w["zones"][0]["racks"][0]["levels"][0]["bins"] if b["id"] == {k1!r})
                lama, b["code"] = b["code"], kode or b["code"]
                await ls.save_warehouse_structure(w["id"], w["zones"], actor_name="uji", rev=w.get("zones_rev") or 0)
                return lama
            sampai, boleh, asli, n = asyncio.Event(), asyncio.Event(), ls._ganti_kode, 0
            async def tertahan(jejak, **k):
                nonlocal n
                n += 1
                if n == 1:   # simpanan pertama berhenti tepat sebelum menulis kode di rollnya
                    sampai.set()
                    await boleh.wait()
                return await asli(jejak, **k)
            ls._ganti_kode = tertahan
            asal = (await db.inventory_rolls.find_one({{"bin_id": {k1!r}}}))["bin_code"]
            satu = asyncio.create_task(simpan("G-77"))
            await sampai.wait()
            await simpan(asal)
            boleh.set()
            await satu
            w = await db.warehouses.find_one({{"id": {gudang["id"]!r}}})
            assert w["kode_rak_rev"] == w["zones_rev"] == 2, (w.get("kode_rak_rev"), w["zones_rev"])
        asyncio.run(main())
    """)
    out = subprocess.run([sys.executable, "-c", skrip], cwd=str(BACKEND), env=os.environ.copy(), timeout=90, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr[-800:]
    assert _kode_cocok(gudang["id"]) == []
    jejak = [(j["kode_lama"], j["kode_baru"], j["jumlah"]) for j in DB.location_migrations.find({"warehouse_id": gudang["id"], "jenis": "kode_rak"}).sort("putaran", 1)]
    asal = DB.inventory_rolls.find_one({"id": gudang["roll"][0]})["bin_code"]
    assert jejak == [(asal, "G-77", 8), ("G-77", asal, 8)]
    with ThreadPoolExecutor(4) as ex:   # lewat server, banyak simpanan bertumpuk di rak yang sama
        assert {x.result() for x in [ex.submit(_ganti_kode, admin, gudang["id"], {k1: f"H-{n % 3}"}) for n in range(12)]} == {200}
    assert _kode_cocok(gudang["id"]) == []


def test_unduhan_belum_punya_rak_sama_dengan_layar(admin, gudang):
    DB.inventory_rolls.update_many({"id": {"$in": gudang["roll"][:3]}}, {"$set": {"status": "delivered"}})
    DB.inventory_rolls.update_many({"id": {"$in": gudang["roll"][3:5]}}, {"$set": {"grn_id": "grn_uji_g2"}})
    for asal, harus in (("", 17), ("grn_uji_g2", 2)):
        r = requests.post(f"{BASE}/export-center/quick", headers=admin, timeout=120, json={
            "dataset": "inventory_rolls", "format": "csv", "label": "belum-punya-rak", "screen_filter": "roll_di_gudang" + (f":{asal}" if asal else ""),
            "filter": {"op": "and", "items": [{"field": "warehouse_id", "cmp": "eq", "value": gudang["id"]}, {"field": "bin_id", "cmp": "empty"}]}})
        assert r.status_code == 200, r.text[:300]
        assert r.content.decode("utf-8-sig").count("G2-") == harus
