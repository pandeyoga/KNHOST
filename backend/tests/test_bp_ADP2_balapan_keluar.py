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
3. `test_dua_bkl_potong_roll_sama` (tinjauan 1 temuan 1) — dua dokumen BKL memotong SATU roll 50 m (20 dan 10) serentak:
   dua posting di satu event loop dalam proses uji (layanan sungguhan, MongoDB asli) sehingga baca dan CAS potong saling
   menyelip. Σ panjang induk + potongan selalu 50; CAS yang membaca panjang basi kalah 409 (dokumen kembali draf, tanpa
   mutasi) dan berhasil saat diulang.
4. `test_so_panjang_vs_bkl_potong` (tinjauan 1 temuan 12) — reservasi PANJANG SO lewat jalur alokasi SO sungguhan
   (`roll_service.reserve_specific_rolls` ref `sales_order` → `_reserve_length`) serentak dengan posting BKL yang memotong
   roll yang sama, ditunda bertingkat. Tidak muat berdua → tepat satu menang; muat berdua → SO selalu menang. Selalu:
   Σ panjang tetap, panjang dipesan ≤ sisa fisik induk, BKL yang kalah 409 menyebut SO dan kembali draf tanpa mutasi.

Pembersihan: roll, mutasi, saldo, dokumen, pesanan, produk, dan gudang uji (bertanda TAG) dihapus; mode adaptasi PT
dikembalikan ke nilai sebelum uji.
"""
import asyncio
import os
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import pymongo
import pytest
import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from _shared_loop import run  # noqa: E402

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


def _aktor():
    u = DB.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0, "id": 1, "name": 1, "role": 1})
    assert u, "akun admin tidak ada di database uji"
    return u


def _kain(rid):
    """Σ panjang induk + semua potongannya (status apa pun): potong tidak boleh menciptakan / menghilangkan kain."""
    return round(sum(float(r["length_remaining"]) for r in DB.inventory_rolls.find(
        {"$or": [{"id": rid}, {"parent_roll_id": rid}]}, {"_id": 0, "length_remaining": 1})), 4)


def _kode(x):
    return 200 if isinstance(x, (dict, list)) else getattr(x, "status_code", repr(x))


def test_dua_bkl_potong_roll_sama(admin, data_uji):
    from services import manual_issue_service as svc
    aktor, ringkas = _aktor(), []
    for n in range(10):
        rid = _roll(data_uji, 50.0)
        a, b = _draf(admin, data_uji, [(rid, 20)]), _draf(admin, data_uji, [(rid, 10)])

        async def _dua():
            return await asyncio.gather(svc.post(a, aktor), svc.post(b, aktor), return_exceptions=True)
        kode = [_kode(x) for x in run(_dua())]
        sesaat = (DB.inventory_rolls.find_one({"id": rid}, {"_id": 0})["length_remaining"], _kain(rid))
        assert sesaat[1] == 50, (n, kode, sesaat)   # tidak ada kain yang lahir dua kali
        for doc_id, k in zip((a, b), kode):
            doc = DB.manual_issues.find_one({"id": doc_id}, {"_id": 0})
            movs = DB.inventory_movements.count_documents({"source_doc_id": doc_id})
            if k == 200:
                assert doc["status"] == "posted" and movs == 1, doc
            else:
                assert k == 409 and doc["status"] == "draft" and movs == 0, (k, doc)
                assert _kode(run(svc.post(doc_id, aktor))) == 200   # diulang: membaca panjang terbaru
        induk = DB.inventory_rolls.find_one({"id": rid}, {"_id": 0})
        anak = sorted(r["length_remaining"] for r in DB.inventory_rolls.find({"parent_roll_id": rid}, {"_id": 0}))
        assert induk["length_remaining"] == 20 and anak == [10, 20] and _kain(rid) == 50, (induk, anak)
        ringkas.append((n, kode, sesaat[0]))
    print("\nADP2 dua BKL potong satu roll (putaran, kode [20 m, 10 m], induk sesudah serentak):", ringkas)


def test_so_panjang_vs_bkl_potong(admin, data_uji):
    from services import manual_issue_service as svc
    from services import roll_service
    aktor, ringkas = _aktor(), []
    # rapat di sekitar titik silang (SO jatuh sebelum periksa BKL, di antara periksa dan CAS potong, dan sesudahnya)
    tunda = [t for t in (0, 0.03, 0.045, 0.05, 0.055, 0.06, 0.065, 0.07, 0.08, 0.12) for _ in (0, 1)]
    for n, t in enumerate(tunda):
        rid = _roll(data_uji, 50.0)
        so_id, so_no = f"so_adp2p_{TAG}_{n}", f"KND/SO-ADP2P-{TAG}-{n}"
        DB.sales_orders.insert_one({"id": so_id, "number": so_no, "entity_id": ENT, "status": "confirmed"})
        data_uji["so"].append(so_id)
        ambil = 40.0 if n % 2 == 0 else 15.0   # 40: tidak muat bersama potong 20 · 15: muat
        bkl = _draf(admin, data_uji, [(rid, 20)])

        async def _so():
            await asyncio.sleep(t)
            return await roll_service.reserve_specific_rolls([{"roll_id": rid, "take_qty": ambil}],
                                                              {"type": "sales_order", "id": so_id},
                                                              product_id=data_uji["pid"])

        async def _dua():
            return await asyncio.gather(svc.post(bkl, aktor), _so(), return_exceptions=True)
        h_bkl, h_so = run(_dua())
        bkl_menang, so_menang = isinstance(h_bkl, dict), isinstance(h_so, list)
        induk = DB.inventory_rolls.find_one({"id": rid}, {"_id": 0})
        anak = list(DB.inventory_rolls.find({"parent_roll_id": rid}, {"_id": 0}))
        doc = DB.manual_issues.find_one({"id": bkl}, {"_id": 0})
        movs = DB.inventory_movements.count_documents({"source_doc_id": bkl})
        rsv = [x for x in induk.get("length_reservations") or [] if (x.get("ref") or {}).get("id") == so_id]
        # kolom akhir: BKL kalah di "periksa" (sebelum klaim, dokumen tak ditulis) atau sesudah "klaim" (CAS potong kalah →
        # kompensasi → draf + error)
        ringkas.append((n, ambil, t, _kode(h_bkl), _kode(h_so),
                        "-" if bkl_menang else "klaim" if doc.get("error") else "periksa"))
        assert _kain(rid) == 50, (n, induk, anak)
        assert float(induk.get("length_reserved") or 0) <= float(induk["length_remaining"]) + 1e-6, induk
        if so_menang:
            assert [x["qty"] for x in rsv] == [ambil], induk
        else:
            assert not rsv, induk
        if bkl_menang:
            assert doc["status"] == "posted" and movs == 1 and induk["length_remaining"] == 30
            assert [(x["status"], x["length_remaining"]) for x in anak] == [("delivered", 20)]
        else:
            assert getattr(h_bkl, "status_code", None) == 409 and doc["status"] == "draft" and movs == 0, (h_bkl, doc)
            assert so_no in str(h_bkl.detail), h_bkl.detail
            assert not anak and induk["length_remaining"] == 50
        if ambil == 40.0:
            assert bkl_menang != so_menang, ringkas[-1]   # tepat satu menang
        else:
            assert so_menang, ringkas[-1]                 # muat berdua: SO tidak pernah kalah karena potong BKL
    print("\nADP2 SO panjang vs BKL potong (putaran, qty SO, tunda SO, kode BKL, kode SO, BKL kalah di):", ringkas)
