"""T-43 (28 Des 2026) — tanda "Ada di PT lain" di MongoDB ASLI, lewat rute yang dipakai layar komputer dan HP.

Dulu tanda ini baru menyala bila LEBIH DARI SATU PT punya stok. Kalau yang punya hanya satu PT lain dan PT yang dibuka kosong,
tandanya mati, padahal itulah saat paling dibutuhkan (CERUTY 15 A: Sukacita 0, semua PT 108, "Ada di PT lain" 0).
Aturannya: menyala bila di PT lain ada stok yang BISA DIPESAN (rumus yang sama dengan angka sales, `stok_sales`): barang BS, roll di
draf perbaikan, gudang retur, dan yang disisihkan untuk toko lain tidak dihitung. Saringan, kartu angka, isi unduhan, dan pemeriksaan stok
Permintaan Internal memakai rumus itu juga.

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
WH = {KSC: "wh_jakarta", KANDA: "wh_55f4f572b0e9", CST: "wh_4a0b87e97240"}
#: barang → {PT: (tersedia, dipesan)}
ISI = {
    "lain": {KANDA: (40, 0)},                                # hanya PT lain yang punya
    "dua": {KSC: (10, 0), KANDA: (40, 0), CST: (5, 0)},      # beberapa PT punya
    "kosong": {},                                            # tidak ada yang punya
    "sendiri": {KSC: (20, 0)},                               # hanya PT yang dibuka
    "dipesan": {KANDA: (0, 30)},                             # stok PT lain sudah dipesan semua
    "bs": {KANDA: (25, 0)},                                  # PT lain hanya punya grade BS
    "perbaikan": {KANDA: (35, 0)},                           # rollnya tertulis di draf perbaikan
    "campur": {KANDA: (50, 0), CST: (15, 0)},                # Kanda: 50 bagus dan 20 BS
    "khusus": {CST: (12, 0)},                                # disisihkan untuk toko lain
}
#: Barang yang bisa dipesan dari PT lain, dilihat dari Sukacita → jumlahnya.
BISA = {"lain": 40, "dua": 45, "campur": 65}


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
    await db.repair_orders.delete_many({"id": {"$regex": f"^{AWAL}"}})
    await db.internal_requests.delete_many({"items.product_id": {"$regex": f"^{AWAL}"}})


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
                if nama == "campur" and ent == KANDA:
                    await db.inventory_rolls.insert_one({**dasar, "id": f"roll_{pid}_bs", "roll_no": "T43-campur-bs", "status": "available", "grade": "BS",
                                                         "length_initial": 20, "length_remaining": 20})
                ubah = {"bs": {"grade": "BS"}, "khusus": {"earmarked_for": {"type": "customer", "id": "cust_T43", "name": "Toko Lain"}}}.get(nama)
                if ubah:
                    await db.inventory_rolls.update_many({"product_id": pid}, {"$set": ubah})
                await rebuild_balance(pid, WH[ent], ent)
        await db.repair_orders.insert_one({"id": f"{AWAL}ro", "number": "RO-T43", "status": "draft", "entity_id": KANDA, "created_at": "2026-12-27T00:00:00Z",
                                           "lines": [{"roll_id": f"roll_{AWAL}perbaikan_{KANDA}_available"}]})
    _run(isi())
    yield
    _run(_sapu())


def _minta(akun, pt, jalur, metode="get", **p):
    s = requests.Session()
    s.trust_env = False
    r = s.post(f"{BASE}/auth/login", json={"email": f"{akun}@kainnusantara.id", "password": _sandi()}, timeout=60)
    assert r.status_code == 200, r.status_code
    kepala = {"X-Entity-Id": pt, "Authorization": f"Bearer {r.json().get('token') or ''}"}
    return s.request(metode, f"{BASE}{jalur}", headers=kepala, timeout=120, **({"params": p} if metode == "get" else {"json": p}))


def _papan(akun, pt, **p):
    r = _minta(akun, pt, "/inventory/status-board", **p)
    assert r.status_code == 200, r.text[:300]
    return r.json()


def _tanda(rows):
    return {r["product_id"][len(AWAL):]: r["has_intercompany_opportunity"] for r in rows if r["product_id"].startswith(AWAL)}


def _isi(rows):
    return {r["product_id"][len(AWAL):]: r for r in rows if r["product_id"].startswith(AWAL)}


def _menyala(*nama):
    return {n: n in nama for n in ISI}


def test_menyala_bila_pt_lain_punya_walau_hanya_satu():
    rows = _papan("admin", KSC, owner_entity_id=KSC)
    assert _tanda(rows) == _menyala(*BISA)
    # dari sisi PT lain: yang punya hanya Sukacita → menyala juga
    assert _tanda(_papan("admin", KANDA, owner_entity_id=KANDA)) == _menyala("dua", "sendiri", "campur")
    # tandanya selalu searah dengan angkanya, untuk semua barang
    assert not [r["sku"] for r in rows if r["has_intercompany_opportunity"] != (r["other_entities_available"] > 0)]


def test_bs_dan_draf_perbaikan_tidak_dihitung():
    isi = _isi(_papan("admin", KSC, owner_entity_id=KSC))
    assert {n: r["other_entities_available"] for n, r in isi.items()} == {n: BISA.get(n, 0) for n in ISI}


def test_angkanya_sama_dengan_angka_sales_untuk_semua_barang():
    """Satu rumus: untuk setiap barang di data uji, papan = `stok_sales` (yang membagikan roll satu per satu) = Permintaan Internal."""
    from services import internal_request_service as irs, stok_sales
    rows = [r for r in _papan("admin", KSC, owner_entity_id=KSC) if r["global_total"]["available"] - r["total_available"] > 0.01]
    assert len(rows) >= 100, "data acuan belum ada"

    async def banding():
        beda = []
        for r in rows:
            sales = sum([(await stok_sales._tersedia(r["product_id"], pt, ""))["available"] for pt in (KANDA, CST)])
            minta = (await irs.availability(r["product_id"], KSC))["other_entities_available"]
            if max(abs(sales - r["other_entities_available"]), abs(minta - r["other_entities_available"])) > 0.02:
                beda.append((r["sku"], r["other_entities_available"], sales, minta))
        return beda
    assert _run(banding()) == []


def test_permintaan_internal_menolak_barang_yang_hanya_bs_atau_di_draf():
    def ajukan(nama, qty):
        return _minta("sales", KSC, "/internal-requests", "post", items=[{"product_id": AWAL + nama, "quantity": qty}], reason="toko menunggu kain")
    for nama in ("bs", "perbaikan", "khusus", "dipesan"):
        r = ajukan(nama, 5)
        assert r.status_code in (400, 409, 422) and "tidak ada stok" in r.text, (nama, r.status_code, r.text[:200])
    assert _minta("sales", KSC, f"/internal-requests-availability/{AWAL}campur").json()["other_entities_available"] == 65
    r = ajukan("campur", 5)
    assert r.status_code == 200, r.text[:300]


def test_pemilik_disebut_hanya_kepada_yang_berhak():
    admin = _isi(_papan("admin", KSC, owner_entity_id=KSC))
    assert [(p["entity_id"], p["available"]) for p in admin["campur"]["pt_lain"]] == [(KANDA, 50), (CST, 15)] and admin["bs"]["pt_lain"] == []
    assert all(p["entity_name"] for p in admin["campur"]["pt_lain"]) and _isi(_papan("admin", "all"))["campur"]["pt_lain"] == []
    assert all("pt_lain" not in r or r["pt_lain"] == [] for r in _isi(_papan("sales", KSC)).values())     # satu PT: hanya angka gabungan
    md = _isi(_papan("md", KSC, owner_entity_id=KSC))                                                    # ditugaskan di tiga PT, bukan peran lintas PT
    assert md["campur"]["detail_scope"] == "own_entity" and [p["entity_id"] for p in md["campur"]["pt_lain"]] == [KANDA, CST]


def test_semua_pt_dipilih_tidak_ada_pt_lain():
    assert not any(_tanda(_papan("admin", "all")).values())


def test_saringan_kartu_dan_isi_unduhan_memakai_aturan_yang_sama():
    p = {"owner_entity_id": KSC}
    semua = _papan("admin", KSC, **p)
    menyala = {r["product_id"] for r in semua if r["has_intercompany_opportunity"]}
    ringkas = _papan("admin", KSC, ringkas=True, segar=True, **p)
    assert ringkas["tab"]["interco"] == len(menyala)          # angka kartu = angka saringan (komputer dan HP)
    hal = _papan("admin", KSC, page=1, page_size=100, tab="interco", q=SKU, **p)      # daftar tersaring = yang diunduh
    assert {r["product_id"][len(AWAL):] for r in hal["items"]} == set(BISA) and hal["total"] == len(BISA)


def test_orang_satu_pt_tahu_ada_tanpa_rincian_pt_lain():
    rows = {r["product_id"][len(AWAL):]: r for r in _papan("sales", KSC) if r["product_id"].startswith(AWAL)}
    assert _tanda(rows.values()) == _menyala(*BISA)
    lain = rows["lain"]
    assert (lain["total_available"], lain["other_entities_available"], lain["detail_scope"]) == (0, 40, "own_entity")
    assert lain["by_entity"] == [] and [e["entity_id"] for e in rows["dua"]["by_entity"]] == [KSC]
    # isi baris barang yang hanya dimiliki PT lain sama kuncinya dengan baris lain: tidak ada isian baru yang menyebut pemiliknya
    assert set(lain) == set(rows["kosong"])
    mentah = json.dumps(list(rows.values()), ensure_ascii=False)
    nama = _run(db.business_entities.find({"id": {"$in": [KANDA, CST]}}, {"_id": 0, "short_name": 1, "legal_name": 1}).to_list(5))
    for rahasia in (KANDA, CST, WH[KANDA], WH[CST], *(v for n in nama for v in n.values() if v)):
        assert rahasia not in mentah, "rincian PT lain bocor"
