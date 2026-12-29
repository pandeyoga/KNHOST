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
