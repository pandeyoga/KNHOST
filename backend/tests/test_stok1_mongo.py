"""STOK-1 — angka yang sama lewat server menyala dan MongoDB asli: papan, jendela barang, daftar roll, pohon rak, unduhan. Hanya membaca.

    DB_NAME=<uji> REACT_APP_BACKEND_URL=http://127.0.0.1:<port> python -m pytest tests/test_stok1_mongo.py -q -n 0
"""
import os
import re
from pathlib import Path

import pytest
import requests

BASE = os.environ.get("REACT_APP_BACKEND_URL", "http://127.0.0.1:8001").rstrip("/") + "/api"
KARTU = ("tersedia", "dipesan", "keep", "disisihkan", "di_jalan", "ke_transit")


@pytest.fixture(scope="module")
def adm():
    sandi = re.search(r"/ `([^`]+)`", (Path(__file__).resolve().parents[2] / "AGENTS.md").read_text(encoding="utf-8").split("Login demo:")[1]).group(1)
    r = requests.post(f"{BASE}/auth/login", json={"email": "admin@kainnusantara.id", "password": sandi}, timeout=60)
    if r.status_code != 200:
        pytest.skip("akun contoh tidak ada di basis data ini")
    return {"Authorization": f"Bearer {r.json()['token']}", "X-Entity-Id": "ent_ksc"}


def ambil(h, jalur, **p):
    r = requests.get(f"{BASE}{jalur}", headers=h, params=p, timeout=180)
    assert r.status_code == 200, (jalur, r.text[:300])
    return r.json()


@pytest.fixture(scope="module")
def papan(adm):
    return ambil(adm, "/inventory/status-board", owner_entity_id="ent_ksc", page=1, page_size=25)["items"]


def test_jumlah_kartu_sama_dengan_daftar_rollnya(adm, papan):
    for r in papan[:8]:
        for k in KARTU:
            d = ambil(adm, "/inventory/rolls", scope="stok", product_id=r["product_id"], owner_entity_id="ent_ksc", keadaan=k, page=1, page_size=1)
            assert d["total"] == r["kartu"][k]["rolls"], (r["sku"], k)


def test_jendela_sama_dengan_papan(adm, papan):
    for r in papan:
        d = ambil(adm, f"/stock/figures/{r['product_id']}", entity_id="ent_ksc", sales=0)
        assert (d["kartu"], d["siap"], d["di_gudang"]) == (r["kartu"], r["siap"], r["di_gudang"]), r["sku"]
        assert sum(g["tersedia"]["rolls"] for g in d["gudang"]) == r["kartu"]["tersedia"]["rolls"], r["sku"]


def test_ringkasan_sama_dengan_jumlah_barisnya(adm):
    semua = ambil(adm, "/inventory/status-board", owner_entity_id="ent_ksc")
    ringkas = ambil(adm, "/inventory/status-board", owner_entity_id="ent_ksc", ringkas=True, segar=True)
    for k in KARTU:
        assert ringkas["kartu"][k]["rolls"] == sum(r["kartu"][k]["rolls"] or 0 for r in semua), k
    di_gudang = sum(ringkas["kartu"][k]["rolls"] for k in KARTU[:4]) + sum(v["rolls"] or 0 for v in ringkas["sisa"].values())
    assert di_gudang == ringkas["di_gudang"]["rolls"] == sum(r["di_gudang"]["rolls"] for r in semua)


def test_lokasi_rak_memakai_tersedia_yang_sama(adm):
    """Kecuali cadangan makloon yang rollnya belum dipilih: panjang itu tidak punya rak, jadi di pohon rak masih Tersedia."""
    papan, per, makloon = ambil(adm, "/inventory/status-board", owner_entity_id="ent_ksc"), {}, {}
    for r in papan:
        makloon[r["unit"]] = makloon.get(r["unit"], 0.0) + (r["sisa"].get("makloon") or {"qty": 0})["qty"]
        for w in (w for e in r["by_entity"] if e["entity_id"] == "ent_ksc" for w in e["by_warehouse"]):
            per[(w["warehouse_id"], r["unit"])] = per.get((w["warehouse_id"], r["unit"]), 0.0) + w["available"]
    lebih = {}
    for g in ambil(adm, "/warehouses"):
        for satuan, u in ambil(adm, f"/warehouses/{g['id']}/stock-tree", owner="ent_ksc")["tree"]["by_unit"].items():
            assert abs(sum(v for k, v in u.items() if k != "total") - u["total"]) < 1
            if any((g["id"], s) in per for s in (satuan,)):
                lebih[satuan] = lebih.get(satuan, 0.0) + u["available"] - per[(g["id"], satuan)]
    for satuan, n in lebih.items():
        assert -1 < n < makloon.get(satuan, 0.0) + 1, (satuan, n, makloon.get(satuan))


def test_unduhan_per_gudang_memuat_yang_di_jalan_dan_akan_datang(adm):
    """Barang yang di gudang tujuannya belum pernah ada belum punya baris saldo; unduhannya tetap berjumlah sama dengan layar, untuk setiap PT."""
    diperiksa = 0
    for pt in [e["id"] for e in ambil(adm, "/auth/context")["entities"]]:
        h = {**adm, "X-Entity-Id": pt}
        semua = [r for r in ambil(h, "/inventory/status-board", owner_entity_id=pt) if (r["kartu"]["di_jalan"]["rolls"] or 0) > 0 or r["kartu"]["akan_datang"]["qty"] > 0]
        for r in semua[:12]:
            j = requests.post(f"{BASE}/export-center/preview", headers=h, timeout=120, json={
                "dataset": "inventory_balances", "limit": 50, "filter": {"field": "product_id", "op": "eq", "value": r["product_id"]},
                "columns": ["product_id", "warehouse_id", "on_hand_rolls", "roll_count", "in_transit_rolls", "in_transit_qty", "incoming_qty", "siap_dijanjikan_barang"]})
            assert j.status_code == 200, j.text[:300]
            baris = [x for x in j.json()["rows"] if x["product_id"] == r["product_id"]]
            jumlah = lambda k: round(sum(float(x[k] or 0) for x in baris), 2)   # noqa: E731, B023
            assert (jumlah("on_hand_rolls"), jumlah("roll_count"), jumlah("in_transit_rolls")) == (
                r["di_gudang"]["rolls"], r["kartu"]["tersedia"]["rolls"], r["kartu"]["di_jalan"]["rolls"]), (pt, r["sku"])
            assert abs(jumlah("incoming_qty") - r["kartu"]["akan_datang"]["qty"]) < 0.02 and {x["siap_dijanjikan_barang"] for x in baris} == {r["siap"]["qty"]}, (pt, r["sku"])
            diperiksa += 1
    assert diperiksa, "data contohnya tidak punya barang di jalan"
