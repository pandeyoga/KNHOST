"""T-31 (28 Des 2026) — kontrak pemenang sample di MongoDB ASLI: proses yang sungguh mati (`os._exit`) sesudah barangnya lahir, lalu beberapa
orang menekan ACC bersamaan. Hasilnya selalu satu barang, satu kontrak, dan sample yang terikat.

Fixture memakai pembantu uji yang sama dengan `tests_mem/test_T31_kontrak_pemenang.py`, di `DB_NAME` milik server uji, dan dihapus lagi. Tidak
untuk database nyata. Jalankan: REACT_APP_BACKEND_URL=<server uji> DB_NAME=<basis datanya> python -m pytest -n 0 tests/test_bp_T31_kontrak_mati_mongo.py
"""
import asyncio
import json
import os
import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
import requests

BELAKANG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [BELAKANG, os.path.join(BELAKANG, "tests_mem")]
from db import db  # noqa: E402

BASE = os.environ.get("REACT_APP_BACKEND_URL", "http://localhost:8001").rstrip("/") + "/api"
KSC = "ent_ksc"
ISI = {"override_reason": "uji warna tanpa uji wajib"}
#: Proses terpisah yang memutus atau meng-ACC, lalu mati di titik yang diminta.
PROSES = """
import asyncio, json, os, sys
sys.path.insert(0, %r)
from services import rnd_sample_service as rss, rnd_spec_service as specs, special_order_link as odl
from db import db
kerja, titik, dok, isi = sys.argv[1], sys.argv[2], sys.argv[3], json.loads(sys.argv[4])
asli = rss._lahirkan_kontrak
async def mati(*a, **k):
    if titik == "sesudah_kontrak":
        await asli(*a, **k)
    os._exit(9)
if titik == "sebelum_diikat":
    odl.link_for_spec = mati
else:
    rss._lahirkan_kontrak = mati
async def jalan():
    admin = await db.users.find_one({"role": "admin", "status": "active"}, {"_id": 0, "id": 1, "name": 1, "role": 1, "email": 1})
    await (rss.decide_sample(dok, isi, admin) if kerja == "putus" else specs.approve_spec(dok, isi, admin))
asyncio.run(jalan())
""" % BELAKANG


def _run(coro):
    return asyncio.get_event_loop().run_until_complete(coro)


def _sandi():
    akar = os.path.dirname(BELAKANG)
    return os.environ.get("KN_DEMO_PASS") or re.search(r"Login demo:.*?/\s*`([^`]+)`", open(os.path.join(akar, "AGENTS.md"), encoding="utf-8").read()).group(1)


async def _sapu_uji():
    """Semua yang lahir dari pembantu uji berawalan `…_g1h_`."""
    g = {"$regex": "_g1h_"}
    barang = [p["id"] async for p in db.products.find({"$or": [{"id": g}, {"template_id": g}]}, {"_id": 0, "id": 1})]
    for k, saring in {"supplier_contracts": {"$or": [{"partner_id": g}, {"product_id": {"$in": barang}}]}, "supplier_items": {"product_id": {"$in": barang}}, "md_samples": {"id": g},
                      "md_specs": {"id": g}, "product_templates": {"id": g}, "product_routes": {"$or": [{"template_id": g}, {"product_id": {"$in": barang}}]}, "makloons": {"id": g},
                      "suppliers": {"id": g}, "warehouses": {"id": g}, "customers": {"id": g}, "products": {"id": {"$in": barang}}, "color_library": {"source.sample_id": g},
                      "audit_logs": {"$or": [{"entity_id": {"$in": barang}}, {"entity_id": g}]}, "approval_matrix_log": {"doc_id": g}, "doc_events": {"doc_id": g}, "notifications": {"ref": g}}.items():
        await db[k].delete_many(saring)


@pytest.fixture(scope="module")
def d():
    from pembantu_g1h import buat_dunia
    _run(_sapu_uji())
    yield _run(buat_dunia(db))
    _run(_sapu_uji())


@pytest.fixture(scope="module")
def kirim():
    s = requests.Session()
    s.trust_env = False
    r = s.post(f"{BASE}/auth/login", json={"email": "admin@kainnusantara.id", "password": _sandi()}, timeout=60)
    assert r.status_code == 200, r.status_code
    kepala = {"X-Entity-Id": KSC, "Authorization": f"Bearer {r.json().get('token') or ''}"}

    def _kirim(jalur, isi):
        with requests.Session() as satu:
            satu.trust_env = False
            return satu.post(f"{BASE}{jalur}", headers=kepala, json=isi, timeout=120)
    return _kirim


def _satu(coll, saring):
    return _run(db[coll].find_one(saring, {"_id": 0}))


def _basi(coll, i):
    lalu = (datetime.now(timezone.utc) - timedelta(minutes=11)).isoformat()
    _run(db[coll].update_one({"id": i, "saga_lock": {"$exists": True}}, {"$set": {"saga_lock.started_at": lalu}}))


@pytest.mark.parametrize("kerja", ["acc", "putus"])
@pytest.mark.parametrize("titik", ["sebelum_diikat", "sebelum_kontrak", "sesudah_kontrak"])
def test_proses_mati_lalu_ditekan_bersamaan(kirim, d, kerja, titik):
    from test_T31_warna_labdip_varian import _isi
    s = _run(_isi(db, d, {"name": "Navy", "hex": "#1F2A44"}, varian="NVYX"))
    putus = {"supplier_id": d["a"], "reason_code": "mutu_terbaik", "price": 9000, "approve_spec": kerja == "putus", **ISI}
    if kerja == "acc":
        assert kirim(f"/rnd/samples/{s['smp']}/decide", putus).status_code == 200
    p = subprocess.run([sys.executable, "-c", PROSES, kerja, titik, s["smp"] if kerja == "putus" else s["spec"], json.dumps(putus if kerja == "putus" else ISI)],
                       cwd=BELAKANG, capture_output=True, text=True, timeout=120)
    assert p.returncode == 9, p.stderr[-800:]
    assert len(_run(db.products.find({"template_id": s["tpl"]}).to_list(9))) == 1
    alamat, isi = (f"/rnd/samples/{s['smp']}/decide", putus) if kerja == "putus" else (f"/rnd/specs/{s['spec']}/approve", ISI)
    assert kirim(alamat, isi).status_code == 409                       # belum cukup lama untuk dianggap mati
    for coll, i in (("md_samples", s["smp"]), ("md_specs", s["spec"])):
        _basi(coll, i)
    with ThreadPoolExecutor(4) as kolam:
        hasil = list(kolam.map(lambda _i: kirim(alamat, isi), range(4)))
    assert any(r.status_code == 200 for r in hasil) and {r.status_code for r in hasil} <= {200, 400, 409}, [(r.status_code, r.text[:200]) for r in hasil]
    smp, spec = _satu("md_samples", {"id": s["smp"]}), _satu("md_specs", {"id": s["spec"]})
    (barang,) = _run(db.products.find({"template_id": s["tpl"]}, {"_id": 0}).to_list(9))
    (kontrak,) = _run(db.supplier_contracts.find({"sample_ref": smp["number"], "partner_id": d["a"]}, {"_id": 0}).to_list(9))
    assert (kontrak["product_id"], smp["decision"]["contract_id"], smp["decision"]["product_id"], spec["product_id"]) == (barang["id"], kontrak["id"], barang["id"], barang["id"])
    assert smp["status"] == "decided" and "saga_lock" not in smp and "saga_lock" not in spec


def test_tombol_buat_kontrak_ditekan_bersamaan(kirim, d):
    from test_T31_warna_labdip_varian import _isi
    s = _run(_isi(db, d, {"name": "Navy", "hex": "#1F2A44"}, varian="NVYX", jenis=("handfeel",)))
    assert kirim(f"/rnd/samples/{s['smp']}/decide", {"supplier_id": d["a"], "reason_code": "mutu_terbaik", "price": 9000, **ISI}).status_code == 200
    with ThreadPoolExecutor(5) as kolam:
        hasil = list(kolam.map(lambda _i: kirim(f"/rnd/samples/{s['smp']}/contract", {}), range(5)))
    assert sorted({r.status_code for r in hasil}) in ([200], [200, 409]) and sum(r.status_code == 200 for r in hasil) == 1, [(r.status_code, r.text[:160]) for r in hasil]
    smp = _satu("md_samples", {"id": s["smp"]})
    assert len(_run(db.supplier_contracts.find({"sample_ref": smp["number"], "partner_id": d["a"]}).to_list(9))) == 1 and "saga_lock" not in smp
