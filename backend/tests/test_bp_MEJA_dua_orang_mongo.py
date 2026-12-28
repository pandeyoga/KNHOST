"""Meja Peran (T-08, U13 · INV-MEJA-01) di MongoDB ASLI: dua orang mengerjakan pekerjaan yang sama dari meja, pada saat yang sama.

Yang hanya bisa dibuktikan di sini: dua (dan enam) "Periksa & lepas ke gudang" bersamaan atas pesanan yang sama melepasnya tepat sekali
(satu tugas gudang per barang), yang kalah mendapat penolakan yang bisa dibaca, antrean di meja keduanya berkurang satu, dan angkanya tetap
sama dengan Pusat Persetujuan.

MEJA-PERAN temuan 1b: keputusan pemenuhan yang sama (kunci permintaan sama, atau dua layar dengan angka yang sama) bersamaan dan
berurutan = tepat satu transaksi antar-PT. Uji itu memakai pesanan kurang stok di data contoh dan meninggalkan satu transaksi antar-PT 5
satuan di database uji.

Fixture: pesanan `so_TEST_MEJA_*` di `DB_NAME` milik server uji, dihapus lagi. Tidak untuk database nyata.
Jalankan: REACT_APP_BACKEND_URL=<server uji> DB_NAME=<basis datanya> python -m pytest -n 0 tests/test_bp_MEJA_dua_orang_mongo.py
"""
import asyncio
import copy
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest
import requests

BELAKANG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BELAKANG)
from db import db  # noqa: E402

BASE = os.environ.get("REACT_APP_BACKEND_URL", "http://localhost:8001").rstrip("/") + "/api"
PT = {"X-Entity-Id": "ent_ksc"}


def _run(coro):
    return asyncio.get_event_loop().run_until_complete(coro)


def _sandi():
    return os.environ.get("KN_DEMO_PASS") or re.search(
        r"Login demo:.*?/\s*`([^`]+)`", open(os.path.join(os.path.dirname(BELAKANG), "AGENTS.md"), encoding="utf-8").read()).group(1)


def _masuk(email):
    r = requests.post(f"{BASE}/auth/login", json={"email": email, "password": _sandi()}, timeout=60)
    assert r.status_code == 200, r.text
    return {**PT, "Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture(scope="module")
def dua_orang():
    return _masuk("salesadmin@kainnusantara.id"), _masuk("manager@kainnusantara.id")


async def _sapu():
    ids = [o["id"] async for o in db.sales_orders.find({"id": {"$regex": "^so_TEST_MEJA_"}}, {"_id": 0, "id": 1})]
    await db.wms_tasks.delete_many({"order_id": {"$in": ids}})
    await db.sales_orders.delete_many({"id": {"$in": ids}})


@pytest.fixture()
def pesanan():
    """Salinan pesanan contoh yang siap dilepas (alamat, syarat bayar, dan barangnya lengkap)."""
    _run(_sapu())

    async def buat():
        asal = await db.sales_orders.find_one({"entity_id": "ent_ksc", "status": "reserved", "order_type": {"$ne": "sample"}, "verification.status": "verified",
                                               "release.requested": {"$ne": True}, "pending_approvals.status": {"$ne": "pending"}, "has_backorder": {"$ne": True}}, {"_id": 0})
        assert asal, "data contoh tidak punya pesanan yang siap dilepas"
        d = copy.deepcopy(asal)
        d.update(id="so_TEST_MEJA_1", number="KSC/SO-TESTMEJA1", created_at=(datetime.now(timezone.utc) - timedelta(days=400)).isoformat(), pending_approvals=[], status_history=[])
        for k in ("release", "verification", "pay_hold", "fulfillment_method_lock"):
            d.pop(k, None)
        await db.sales_orders.insert_one(d)
        return d["id"], len(d.get("items") or [])
    yield _run(buat())
    _run(_sapu())


def _antrean(h):
    d = requests.get(f"{BASE}/sales-admin/desk", headers=h, timeout=120).json()
    return next(q for q in d["queues"] if q["id"] == "perlu_verifikasi")


def _pusat(h):
    d = requests.get(f"{BASE}/approvals/backlog", headers=h, timeout=120).json()
    return next(x for x in d["all_items"] if x["key"] == "so_verify")["count"]


@pytest.mark.parametrize("berapa", [2, 6])
def test_dilepas_tepat_sekali(dua_orang, pesanan, berapa):
    sid, barang = pesanan
    a, b = dua_orang
    awal = _antrean(a)
    assert awal["rows"][0]["ref_id"] == sid            # paling lama menunggu = paling atas
    assert awal["count"] == _antrean(b)["count"] == _pusat(b)

    def lepas(i):
        return requests.post(f"{BASE}/sales-orders/{sid}/review-release", headers=dua_orang[i % 2], json={"note": "", "hold": False}, timeout=120)
    with ThreadPoolExecutor(berapa) as ex:
        hasil = list(ex.map(lepas, range(berapa)))
    kode = sorted(r.status_code for r in hasil)
    assert kode[0] == 200 and all(k in (200, 409) for k in kode), [(r.status_code, r.text[:200]) for r in hasil]
    for r in hasil:
        if r.status_code == 409:
            assert r.json().get("detail"), r.text       # penolakannya berkalimat

    async def nyata():
        return (await db.sales_orders.find_one({"id": sid}, {"_id": 0, "status": 1}))["status"], await db.wms_tasks.count_documents({"order_id": sid, "flow_type": "outbound"})
    status, tugas = _run(nyata())
    assert status == "confirmed" and tugas == barang, (status, tugas, barang)
    sesudah = _antrean(a)
    assert sesudah["count"] == awal["count"] - 1 == _antrean(b)["count"] == _pusat(b)
    assert sid not in [r["ref_id"] for r in sesudah["rows"]]


# ── temuan 1b: ambil dari PT lain ────────────────────────────────────────────────────────────────────────────────────────
@pytest.fixture()
def kurang_stok(dua_orang):
    """(alamat, isi kiriman) untuk pesanan yang kekurangannya bisa diambil dari PT lain. Gudang Kanda dibuat gudang bersama selama uji."""
    h = dua_orang[1]
    _run(db.warehouses.update_one({"id": "wh_55f4f572b0e9", "sharing_mode": "dedicated"}, {"$set": {"sharing_mode": "shared"}}))
    try:
        yield _cari_kurang(h)
    finally:
        _run(db.warehouses.update_one({"id": "wh_55f4f572b0e9"}, {"$set": {"sharing_mode": "dedicated"}}))


def _cari_kurang(h):
    for r in next(q for q in requests.get(f"{BASE}/sales-admin/desk", headers=h, timeout=120).json()["queues"] if q["id"] == "perlu_dipenuhi")["rows"]:
        alamat = f"{BASE}/sales-admin/orders/{r['ref_id']}/fulfillment-plan"
        opts = requests.get(alamat, headers=h, timeout=120).json()
        for ln in opts.get("lines") or []:
            o = next((o for o in ln["other_entities"] if o.get("price_ready") is not False and o["usable_available"] >= 20), None)
            if o:
                return alamat, r["ref_id"], {"note": "uji kembar", "lines": [{"product_id": ln["product_id"], "interco": [{"entity_id": o["entity_id"], "qty": 5}]}],
                                             "dilihat": {ln["product_id"]: {"kurang": ln["backorder_qty"], "direncanakan": ln["planned_qty"], "keputusan": len(opts["decisions"])}}}
    pytest.skip("data contoh tidak punya kekurangan yang bisa diambil dari PT lain")


def _transaksi(order_id):
    async def hitung():
        return (await db.internal_requests.count_documents({"source_order_id": order_id, "status": {"$ne": "cancelled"}}),
                len((await db.sales_orders.find_one({"id": order_id}, {"_id": 0, "fulfillment_decisions": 1})).get("fulfillment_decisions") or []))
    return _run(hitung())


@pytest.mark.parametrize("cara", ["kunci_sama", "dua_layar"])
def test_pemenuhan_kembar_satu_transaksi(dua_orang, kurang_stok, cara):
    alamat, oid, isi = kurang_stok
    awal = _transaksi(oid)
    tanda = datetime.now(timezone.utc).isoformat()

    def kirim(i):
        kunci = f"uji-kembar-{tanda}" if cara == "kunci_sama" else f"uji-kembar-{tanda}-{i}"
        return requests.post(alamat, headers={**dua_orang[1], "Idempotency-Key": kunci}, json=isi, timeout=120)
    with ThreadPoolExecutor(3) as ex:
        hasil = list(ex.map(kirim, range(3)))
    kode = sorted(r.status_code for r in hasil)
    assert kode[0] == 200 and all(k in (200, 409) for k in kode), [(r.status_code, r.text[:300]) for r in hasil]
    if cara == "dua_layar":
        assert kode == [200, 409, 409]
        assert all("sejak layar ini dibuka" in r.text for r in hasil if r.status_code == 409), [r.text[:300] for r in hasil]
    assert _transaksi(oid) == (awal[0] + 1, awal[1] + 1)
    r = kirim(0) if cara == "kunci_sama" else kirim(99)          # berurutan, sesudah semuanya selesai
    assert (r.status_code, r.headers.get("X-Idempotent-Replay")) == ((200, "true") if cara == "kunci_sama" else (409, None)), r.text[:300]
    assert _transaksi(oid) == (awal[0] + 1, awal[1] + 1)
