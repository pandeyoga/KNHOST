"""PLG-T2 — di MongoDB ASLI (lingkungan A): satu masa kepemilikan TERBUKA per toko.

U1: dua `POST /api/customers/{id}/reassign` BERSAMAAN untuk toko yang sama ke dua sales berbeda. Tiap putaran:
* `[200, 409]` — keduanya membaca potret yang sama; tulisan bersyarat (pemilik + PT + `owner_since` lama) memilih satu.
  Hitungan: toko baru tanpa pemilik & riwayat → isi_awal "" tertutup + satu baris pindah terbuka = 2 baris;
* `[200, 200]` — yang kedua membaca SESUDAH CAS yang pertama (pindah berurutan, bukan bentrok): isi_awal "" + dua baris
  pindah berurutan `valid_from` = 3 baris; riwayat yang tulisannya saling menyela dirapikan (perbaikan tinjauan 1).
Selalu: tepat satu baris `terbuka=True`, sama dengan pemegang + PT di `customers`; tiap baris tertutup berakhir tepat di
`valid_from` baris sesudahnya.

U2: indeks unik wajib `uq_owner_history_open` (`customer_id`, parsial `{terbuka: True}`) terpasang dan menolak baris
terbuka kedua yang disisip langsung.

Uji HTTP terhadap backend yang sedang berjalan (`REACT_APP_BACKEND_URL`; nyalakan ulang dulu sesudah PLG-T2). Toko uji
disisip langsung (`cus_plg2a_<tanda>`); sales tujuan = dua sales pertama daftar sales KSC (`GET /api/sales-users`).
Semua toko uji, baris riwayatnya, dan notifikasinya dihapus di akhir (jejak audit dibiarkan — catatan tambah-saja).
Tidak untuk database berisi data nyata.
"""
import datetime
import os
import threading
import uuid

import pymongo
import pytest
import requests
from pymongo.errors import DuplicateKeyError

BASE = os.environ.get("REACT_APP_BACKEND_URL", "http://localhost:8001").rstrip("/") + "/api"
DB = pymongo.MongoClient(os.environ["MONGO_URL"])[os.environ.get("DB_NAME", "test_database")]
TAG = uuid.uuid4().hex[:8]
AWAL = f"cus_plg2a_{TAG}"
KSC = "ent_ksc"
PUTARAN = 5


def _login():
    r = requests.post(f"{BASE}/auth/login", timeout=30,
                      json={"email": "admin@kainnusantara.id", "password": "demo12345"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}", "X-Entity-Id": KSC}


def _toko(i: int) -> str:
    cid = f"{AWAL}_{i}"
    now = datetime.datetime.now(datetime.timezone.utc).isoformat()
    DB.customers.insert_one({"id": cid, "code": f"PLG2A-{TAG}-{i}".upper(), "name": f"Toko Uji PLG2 {TAG} {i}",
                             "entity_id": KSC, "status": "active", "assigned_sales_id": "", "assigned_sales_name": "",
                             "sales_team": [], "deposit_balance": 0.0, "payment_profile": {}, "created_at": now,
                             "updated_at": now})
    return cid


@pytest.fixture()
def siap():
    h = _login()
    r = requests.get(f"{BASE}/sales-users", headers=h, params={"entity_id": KSC}, timeout=30)
    assert r.status_code == 200, r.text
    sales = [u["id"] for u in r.json()]
    assert len(sales) >= 2, f"butuh ≥ 2 sales aktif di daftar sales {KSC}: {sales}"
    yield h, sales[:2]
    ids = [c["id"] for c in DB.customers.find({"id": {"$regex": f"^{AWAL}_"}}, {"_id": 0, "id": 1})]
    DB.customer_owner_history.delete_many({"customer_id": {"$regex": f"^{AWAL}_"}})
    DB.notifications.delete_many({"type": "customer_owner_changed", "ref": {"$regex": f"^{AWAL}_"}})
    DB.customers.delete_many({"id": {"$in": ids}})


def test_PLG2_A_U2_indeks_wajib_terpasang():
    ix = DB.customer_owner_history.index_information().get("uq_owner_history_open")
    assert ix and ix.get("unique"), ix
    assert [k for k, _ in ix["key"]] == ["customer_id"]
    assert ix.get("partialFilterExpression") == {"terbuka": True}
    cid = f"{AWAL}_indeks"
    baris = {"customer_id": cid, "sales_id": "x", "terbuka": True, "valid_from": "2026-12-01T00:00:00+00:00"}
    try:
        DB.customer_owner_history.insert_one({**baris, "id": f"coh_plg2a_{TAG}_1"})
        with pytest.raises(DuplicateKeyError):
            DB.customer_owner_history.insert_one({**baris, "id": f"coh_plg2a_{TAG}_2"})
        # baris tertutup tidak ikut indeks → boleh banyak
        DB.customer_owner_history.insert_one({**baris, "id": f"coh_plg2a_{TAG}_3", "terbuka": False})
    finally:
        DB.customer_owner_history.delete_many({"customer_id": cid})


def test_PLG2_A_U1_dua_pindah_bersamaan_satu_terbuka(siap):
    h, (s1, s2) = siap
    benturan = []
    for putaran in range(PUTARAN):   # ulangi supaya benturan benar-benar terjadi
        cid = _toko(putaran)
        hasil = {}
        palang = threading.Barrier(2)

        def _pindah(sid, cid=cid, palang=palang):
            palang.wait()
            x = requests.post(f"{BASE}/customers/{cid}/reassign", headers=h, timeout=60,
                              json={"assigned_sales_id": sid, "reason": f"uji PLG-T2 bersamaan {TAG}"})
            hasil[sid] = (x.status_code, x.json())

        ts = [threading.Thread(target=_pindah, args=(sid,)) for sid in (s1, s2)]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        kode = sorted(v[0] for v in hasil.values())
        assert kode in ([200, 409], [200, 200]), (putaran, hasil)
        benturan.append(kode == [200, 409])
        if kode == [200, 409]:
            kalah = next(v[1] for v in hasil.values() if v[0] == 409)
            assert kalah["detail"]["code"] == "GANTI_BERSAING", kalah
        menang = [sid for sid, v in hasil.items() if v[0] == 200]
        rows = sorted(DB.customer_owner_history.find({"customer_id": cid}, {"_id": 0}),
                      key=lambda b: (b["valid_from"], bool(b.get("terbuka"))))
        terbuka = [b for b in rows if b.get("terbuka")]
        assert len(terbuka) == 1 and terbuka[0] is rows[-1], (putaran, rows)
        c = DB.customers.find_one({"id": cid}, {"_id": 0, "assigned_sales_id": 1, "entity_id": 1})
        assert (c["assigned_sales_id"], c["entity_id"]) == (terbuka[0]["sales_id"], terbuka[0]["entity_id"]), \
            (putaran, c, terbuka)
        assert rows[0]["kind"] == "isi_awal" and rows[0]["sales_id"] == "", (putaran, rows)
        pindah = [b["sales_id"] for b in rows[1:]]
        assert len(pindah) == len(menang) and set(pindah) == set(menang), (putaran, rows, hasil)
        for a, b in zip(rows, rows[1:]):   # rantai utuh: tiap masa berakhir tepat saat masa berikutnya mulai
            assert a["terbuka"] is False and a["valid_to"] == b["valid_from"], (putaran, rows)
    print(f"benturan [200, 409] pada {sum(benturan)} dari {PUTARAN} putaran")
