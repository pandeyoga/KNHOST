"""T-43 (28 Des 2026) — tanda "Ada di PT lain" di MongoDB ASLI, lewat rute yang dipakai layar komputer dan HP.

Dulu tanda ini baru menyala bila LEBIH DARI SATU PT punya stok. Kalau yang punya hanya satu PT lain dan PT yang dibuka kosong,
tandanya mati, padahal itulah saat paling dibutuhkan (CERUTY 15 A: Sukacita 0, semua PT 108, "Ada di PT lain" 0).
Aturannya: menyala bila stok TERSEDIA di PT lain lebih dari nol. Saringan, kartu angka, dan isi unduhan memakai aturan yang sama.

Fixture: barang `prod_TEST_T43_*` + rollnya, disisipkan ke `DB_NAME` milik server uji dan dihapus lagi. Tidak untuk database nyata.
Jalankan: REACT_APP_BACKEND_URL=<server uji> DB_NAME=<basis datanya> python -m pytest -n 0 tests/test_bp_T43_ada_di_pt_lain_mongo.py
"""
import asyncio
import json
import os
import re
import sys

import pytest
import requests

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from db import db  # noqa: E402

BASE = os.environ.get("REACT_APP_BACKEND_URL", "http://localhost:8001").rstrip("/") + "/api"
AWAL, SKU = "prod_TEST_T43_", "TEST-T43-"
KSC, KANDA, CST = "ent_ksc", "ent_kanda", "ent_47fee513bc4b"
WH = {KSC: "wh_jakarta", KANDA: "wh_55f4f572b0e9", CST: "wh_a00d500480f9"}
#: barang → {PT: (tersedia, dipesan)}
ISI = {
    "lain": {KANDA: (40, 0)},                                # hanya PT lain yang punya
    "dua": {KSC: (10, 0), KANDA: (40, 0), CST: (5, 0)},      # beberapa PT punya
    "kosong": {},                                            # tidak ada yang punya
    "sendiri": {KSC: (20, 0)},                               # hanya PT yang dibuka
    "dipesan": {KANDA: (0, 30)},                             # stok PT lain sudah dipesan semua
}


def _run(coro):
    return asyncio.get_event_loop().run_until_complete(coro)


def _sandi():
    akar = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    return os.environ.get("KN_DEMO_PASS") or re.search(
        r"Login demo:.*?/\s*`([^`]+)`", open(os.path.join(akar, "AGENTS.md"), encoding="utf-8").read()).group(1)


async def _sapu():
    for k in ("inventory_rolls", "inventory_balances"):
        await db[k].delete_many({"product_id": {"$regex": f"^{AWAL}"}})
    await db.products.delete_many({"id": {"$regex": f"^{AWAL}"}})


@pytest.fixture(scope="module", autouse=True)
def barang():
    async def isi():
        from services.roll_service import rebuild_balance
        await _sapu()
        contoh = await db.products.find_one({"status": "active", "category": {"$nin": [None, ""]}}, {"_id": 0}) or {}
        for nama, pt in ISI.items():
            pid = AWAL + nama
            await db.products.insert_one({**{k: contoh[k] for k in ("category", "stage", "fabric_type", "line_code") if k in contoh},
                                          "id": pid, "sku": SKU + nama.upper(), "name": f"Uji T43 {nama}", "base_unit": "yard",
                                          "status": "active", "lifecycle": "produksi", "price": 1000})
            for ent, (ada, dipesan) in pt.items():
                dasar = {"product_id": pid, "warehouse_id": WH[ent], "owner_entity_id": ent, "unit": "yard", "lot": "L-T43",
                         "created_at": "2026-12-27T00:00:00Z"}
                for status, n in (("available", ada), ("reserved", dipesan)):
                    if n:
                        await db.inventory_rolls.insert_one({**dasar, "id": f"roll_{pid}_{ent}_{status}", "roll_no": f"T43-{nama}-{ent}-{status}",
                                                             "status": status, "length_initial": n, "length_remaining": n})
                await rebuild_balance(pid, WH[ent], ent)
    _run(isi())
    yield
    _run(_sapu())


def _papan(akun, pt, **p):
    s = requests.Session()
    s.trust_env = False
    r = s.post(f"{BASE}/auth/login", json={"email": f"{akun}@kainnusantara.id", "password": _sandi()}, timeout=60)
    assert r.status_code == 200, r.status_code
    r = s.get(f"{BASE}/inventory/status-board", params=p, headers={"X-Entity-Id": pt, "Authorization": f"Bearer {r.json().get('token') or ''}"},
              timeout=120)
    assert r.status_code == 200, r.text[:300]
    return r.json()


def _tanda(rows):
    return {r["product_id"][len(AWAL):]: r["has_intercompany_opportunity"] for r in rows if r["product_id"].startswith(AWAL)}


def test_menyala_bila_pt_lain_punya_walau_hanya_satu():
    rows = _papan("admin", KSC, owner_entity_id=KSC)
    assert _tanda(rows) == {"lain": True, "dua": True, "kosong": False, "sendiri": False, "dipesan": False}
    # dari sisi PT lain: yang punya hanya Sukacita → menyala juga
    assert _tanda(_papan("admin", KANDA, owner_entity_id=KANDA)) == {
        "lain": False, "dua": True, "kosong": False, "sendiri": True, "dipesan": False}
    # tandanya selalu searah dengan angkanya, untuk semua barang
    assert not [r["sku"] for r in rows if r["has_intercompany_opportunity"] != (r["other_entities_available"] > 0)]


def test_semua_pt_dipilih_tidak_ada_pt_lain():
    assert not any(_tanda(_papan("admin", "all")).values())


def test_saringan_kartu_dan_isi_unduhan_memakai_aturan_yang_sama():
    p = {"owner_entity_id": KSC}
    semua = _papan("admin", KSC, **p)
    menyala = {r["product_id"] for r in semua if r["has_intercompany_opportunity"]}
    ringkas = _papan("admin", KSC, ringkas=True, segar=True, **p)
    assert ringkas["tab"]["interco"] == len(menyala)          # angka kartu = angka saringan (komputer dan HP)
    hal = _papan("admin", KSC, page=1, page_size=100, tab="interco", q=SKU, **p)      # daftar tersaring = yang diunduh
    assert {r["product_id"][len(AWAL):] for r in hal["items"]} == {"lain", "dua"} and hal["total"] == 2


def test_orang_satu_pt_tahu_ada_tanpa_rincian_pt_lain():
    rows = {r["product_id"][len(AWAL):]: r for r in _papan("sales", KSC) if r["product_id"].startswith(AWAL)}
    assert _tanda(rows.values()) == {"lain": True, "dua": True, "kosong": False, "sendiri": False, "dipesan": False}
    lain = rows["lain"]
    assert (lain["total_available"], lain["other_entities_available"], lain["detail_scope"]) == (0, 40, "own_entity")
    assert lain["by_entity"] == [] and [e["entity_id"] for e in rows["dua"]["by_entity"]] == [KSC]
    # isi baris barang yang hanya dimiliki PT lain sama kuncinya dengan baris lain: tidak ada isian baru yang menyebut pemiliknya
    assert set(lain) == set(rows["kosong"])
    mentah = json.dumps(list(rows.values()), ensure_ascii=False)
    nama = _run(db.business_entities.find({"id": {"$in": [KANDA, CST]}}, {"_id": 0, "short_name": 1, "legal_name": 1}).to_list(5))
    for rahasia in (KANDA, CST, WH[KANDA], WH[CST], *(v for n in nama for v in n.values() if v)):
        assert rahasia not in mentah, "rincian PT lain bocor"
