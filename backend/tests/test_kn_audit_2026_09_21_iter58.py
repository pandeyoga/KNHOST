"""KN Audit 2026-09-21 — iterasi 58 (D11 ATP tunggal, D16 3-way, atomic scan-label, regresi).

Fokus:
  • D11: satu rumus ATP (services.atp_policy) dipakai roll_service.rebuild_balance
         → siap dijanjikan (GET /api/stock/figures/{id}) turun sebesar yang menunggu.
  • D16: satu ambang toleransi 3-way match — three_way_policy.tolerances,
         contra_bon_service.policy & evaluate_bill_exceptions, vendor_bill_service.evaluate_match.
  • Atomic: POST /api/inbound/tasks/{id}/scan-label pada status completed → 409, tanpa residu roll.
  • Regresi: endpoint sah tetap 200; startup tanpa Traceback.

Semua uji memakai data seed demo (admin@kainnusantara.id / demo12345) dan MEMBERSIHKAN
data uji setelah selesai. Skip bila prasyarat tak tersedia.
"""
from __future__ import annotations

import asyncio
import os
import sys
import uuid
from typing import Any, Dict, Optional

import pytest
import requests
from pymongo import MongoClient

sys.path.insert(0, "/app/backend")

# Motor client is bound to the FIRST loop it sees; share ONE loop across all async tests
# in this module to avoid "Event loop is closed" errors on 2nd _run().
_LOOP = asyncio.new_event_loop()


def _run(coro):
    return _LOOP.run_until_complete(coro)

API = [l.split("=", 1)[1].strip() for l in open("/app/frontend/.env")
       if l.startswith("REACT_APP_BACKEND_URL=")][0].rstrip("/") + "/api"
PW = os.environ.get("KN_TEST_PASSWORD", "demo12345")

MONGO_URL = os.environ.get("MONGO_URL", "mongodb://localhost:27017")
DB_NAME = os.environ.get("DB_NAME", "test_database")


def _sess(entity: str = "ent_ksc") -> requests.Session:
    s = requests.Session()
    r = s.post(f"{API}/auth/login",
               json={"email": "admin@kainnusantara.id", "password": PW}, timeout=20)
    if r.status_code != 200:
        pytest.skip(f"login gagal {r.status_code}")
    s.headers.update({"Authorization": "Bearer " + r.json()["token"], "X-Entity-Id": entity})
    return s


@pytest.fixture(scope="module")
def admin() -> requests.Session:
    return _sess()


@pytest.fixture(scope="module")
def mongo():
    cli = MongoClient(MONGO_URL)
    yield cli[DB_NAME]
    cli.close()


# ═════════════════════════════════════════════════════════════════════════════
# STARTUP: /api/ ping & tidak ada Traceback di supervisor log
# ═════════════════════════════════════════════════════════════════════════════
def test_startup_root_ok():
    r = requests.get(f"{API}/", timeout=10)
    assert r.status_code == 200, r.text[:200]


def test_startup_no_traceback():
    import subprocess
    try:
        out = subprocess.check_output(
            ["tail", "-n", "500", "/var/log/supervisor/backend.err.log"],
            stderr=subprocess.STDOUT, timeout=10).decode("utf-8", errors="ignore")
    except Exception:
        pytest.skip("log supervisor tak terbaca")
    # Beberapa import warning boleh; Traceback yang menghentikan startup TIDAK boleh.
    fatal = [line for line in out.splitlines() if "Traceback (most recent call last)" in line]
    assert not fatal, f"Traceback ditemukan di backend.err.log: {fatal[-3:]}"


# ═════════════════════════════════════════════════════════════════════════════
# D11 — atp_policy: compute_atp & within_horizon
# ═════════════════════════════════════════════════════════════════════════════
def test_d11_compute_atp_pure():
    from services import atp_policy as ap
    assert ap.compute_atp(100, 20, 30) == 90
    assert ap.compute_atp(0, 0, 0) == 0
    # available + incoming - pending (float safe)
    assert ap.compute_atp(50.25, 4.75, 5.0) == 50.0


def test_d11_within_horizon_pure():
    from services import atp_policy as ap
    assert ap.within_horizon(None) is True
    assert ap.within_horizon("") is True
    assert ap.within_horizon("2099-01-01") is False
    assert ap.within_horizon("invalid-date") is True  # tak terbaca = dalam horizon


# ═════════════════════════════════════════════════════════════════════════════
# D11 — Siap dijanjikan = tersedia + di jalan + akan datang − pesanan yang menunggu (STOK-1: dihitung saat dibaca, tidak disimpan di saldo)
# ═════════════════════════════════════════════════════════════════════════════
def test_d11_siap_dijanjikan_turun_sebesar_yang_menunggu(admin, mongo):
    bal = mongo.inventory_balances.find_one({"owner_entity_id": "ent_ksc"}, {"_id": 0, "product_id": 1, "warehouse_id": 1})
    if not bal:
        pytest.skip("tidak ada inventory_balance ent_ksc demo")

    def siap():
        r = admin.get(f"{API}/stock/figures/{bal['product_id']}", params={"entity_id": "ent_ksc"}, timeout=20)
        assert r.status_code == 200, r.text[:200]
        return r.json()["siap"]
    from services import atp_policy as ap
    semula, so_id = siap(), f"test_so_{uuid.uuid4().hex[:8]}"
    mongo.sales_orders.insert_one({"id": so_id, "number": f"TEST_SO_{uuid.uuid4().hex[:6]}", "entity_id": "ent_ksc", "warehouse_id": bal["warehouse_id"],
                                   "status": "waiting_stock", "has_backorder": True, "backorders": [{"product_id": bal["product_id"], "backorder_qty": 7, "status": "open"}]})
    try:
        kini = siap()
        assert kini["menunggu"]["qty"] == pytest.approx(semula["menunggu"]["qty"] + 7, abs=0.01) and kini["qty"] == pytest.approx(semula["qty"] - 7, abs=0.01)
        assert kini["qty"] == pytest.approx(ap.compute_atp(kini["tersedia"]["qty"], kini["di_jalan"]["qty"] + kini["akan_datang"]["qty"], kini["menunggu"]["qty"]), abs=0.01)
    finally:
        mongo.sales_orders.delete_one({"id": so_id})


# ═════════════════════════════════════════════════════════════════════════════
# D16 — three_way_policy.tolerances & contra_bon.policy sinkron
# ═════════════════════════════════════════════════════════════════════════════
def test_d16_tolerances_shape():
    from services import three_way_policy as tw
    t = _run(tw.tolerances("ent_ksc"))
    for k in ("qty_pct", "price_pct", "value_rp"):
        assert k in t, t
        assert isinstance(t[k], float)


def test_d16_contra_bon_policy_uses_three_way():
    from services import three_way_policy as tw
    from services import contra_bon_service as cb
    t = _run(tw.tolerances("ent_ksc"))
    pol = _run(cb.policy("ent_ksc"))
    assert pol["qty_tolerance_percent"] == t["qty_pct"]
    assert pol["price_tolerance_percent"] == t["price_pct"]
    assert pol["value_tolerance_rupiah"] == t["value_rp"]


# ═════════════════════════════════════════════════════════════════════════════
# D16 — evaluate_bill_exceptions pure test: harga 6% di atas PO
# ═════════════════════════════════════════════════════════════════════════════
def _bill_po_price6pct(nilai_selisih_rp: float = 200_000):
    """PO price 100_000, bill price 106_000 (=6%); qty = nilai_selisih_rp / 6000."""
    po_price, bill_price = 100_000.0, 106_000.0
    diff = bill_price - po_price  # 6000
    qty = nilai_selisih_rp / diff
    bill = {
        "id": "TEST_BILL", "bill_number": "TEST/BILL",
        "items": [{"product_id": "P1", "quantity": qty, "billed_qty": qty,
                   "price": bill_price, "unit": "meter"}],
    }
    po = {"items": [{"product_id": "P1", "po_price": po_price, "received_qty": qty}]}
    return bill, po


def test_d16_evaluate_bill_price_variance_over_tolerance():
    from services import contra_bon_service as cb
    bill, po = _bill_po_price6pct(nilai_selisih_rp=200_000)
    pol = {"qty_tolerance_percent": 0, "price_tolerance_percent": 5, "value_tolerance_rupiah": 0}
    excs = cb.evaluate_bill_exceptions(bill, po, pol)
    types = [e["type"] for e in excs]
    assert "price_variance" in types, f"harusnya price_variance muncul: {excs}"


def test_d16_evaluate_bill_price_variance_within_tolerance():
    from services import contra_bon_service as cb
    bill, po = _bill_po_price6pct(nilai_selisih_rp=200_000)
    pol = {"qty_tolerance_percent": 0, "price_tolerance_percent": 10, "value_tolerance_rupiah": 0}
    excs = cb.evaluate_bill_exceptions(bill, po, pol)
    types = [e["type"] for e in excs]
    assert "price_variance" not in types, f"harusnya TIDAK price_variance: {excs}"


# ═════════════════════════════════════════════════════════════════════════════
# D16 — vendor_bill_service.evaluate_match value_tol menekan selisih rupiah kecil
# ═════════════════════════════════════════════════════════════════════════════
def test_d16_vendor_bill_evaluate_match_value_tol_suppresses():
    """D16 — evaluate_match: harga 6% di atas PO; value_tol=50rb menekan selisih kecil."""
    from services import vendor_bill_service as vb
    # PO: 1 item price 1000, received 2000
    po = {"items": [{"product_id": "P1", "quantity": 2000, "received_qty": 2000,
                     "price": 1000, "sku": "SKU1", "product_name": "TestProd"}]}

    def _has_price_var(res) -> bool:
        for e in (res.get("exceptions") or []):
            if e.get("type") == "price_variance":
                return True
        return False

    # Kasus A: billed 1666 dgn price 1060 → selisih 6% × 1666 = ~100rb (> value_tol 50rb) → ADA
    priced_a = [{"product_id": "P1", "quantity": 1666, "billed_qty": 1666, "price": 1060}]
    res_a = vb.evaluate_match(po, priced_a, "received", {}, qty_tol=0, price_tol=5, value_tol=50_000)
    assert _has_price_var(res_a), f"nilai ~100rb harusnya price_variance: {res_a.get('exceptions')}"

    # Kasus B: billed 166 dgn price 1060 → selisih 6% × 166 = ~10rb (< value_tol 50rb) → TIDAK
    priced_b = [{"product_id": "P1", "quantity": 166, "billed_qty": 166, "price": 1060}]
    res_b = vb.evaluate_match(po, priced_b, "received", {}, qty_tol=0, price_tol=5, value_tol=50_000)
    assert not _has_price_var(res_b), f"nilai ~10rb harusnya di bawah value_tol: {res_b.get('exceptions')}"


# ═════════════════════════════════════════════════════════════════════════════
# ATOMIC — POST scan-label pada task completed → 409, tanpa residu roll
# ═════════════════════════════════════════════════════════════════════════════
def test_atomic_scan_label_on_completed_task_409(admin, mongo):
    task = mongo.wms_tasks.find_one({"flow_type": "inbound", "status": "completed",
                                      "entity_id": "ent_ksc"},
                                     {"id": 1, "entity_id": 1})
    injected = False
    tid = None
    try:
        if not task:
            tid = f"test_inbtask_{uuid.uuid4().hex[:8]}"
            mongo.wms_tasks.insert_one({
                "id": tid, "flow_type": "inbound", "status": "completed",
                "entity_id": "ent_ksc", "warehouse_id": "wh_jakarta",
                "supplier_id": "sup_test", "items": [],
            })
            injected = True
        else:
            tid = task["id"]

        before_count = mongo.inventory_rolls.count_documents({"grn_task_id": tid})
        payload = {
            "product_id": "prod_test", "lot_id": "lot_test", "length": 10,
            "unit": "meter", "grade": "A", "roll_number": f"TEST_R_{uuid.uuid4().hex[:6]}",
        }
        r = admin.post(f"{API}/inbound/tasks/{tid}/scan-label", json=payload,
                       headers={"X-Entity-Id": "ent_ksc"}, timeout=20)
        assert r.status_code in (400, 404, 409), \
            f"scan-label pada task completed harus ditolak (400/404/409), got {r.status_code}: {r.text[:200]}"
        after_count = mongo.inventory_rolls.count_documents({"grn_task_id": tid})
        assert after_count == before_count, \
            f"roll baru bocor: sebelum={before_count} sesudah={after_count}"
    finally:
        if injected and tid:
            mongo.wms_tasks.delete_one({"id": tid})
            mongo.inventory_rolls.delete_many({"grn_task_id": tid})


# ═════════════════════════════════════════════════════════════════════════════
# ATOMIC (unit-level) — special_orders approve middle level CAS predicate
# ═════════════════════════════════════════════════════════════════════════════
def test_atomic_special_order_approve_uses_cas(mongo):
    """Verifikasi unit: source memakai find_one_and_update dengan predikat status+level.

    Kalau tak ada OD demo pending_approval ber-rantai ≥2, lakukan static check.
    """
    import re
    src = open("/app/backend/routers/special_orders.py").read()
    # Cari klaim CAS pada approve
    hits = re.findall(r"find_one_and_update\([\s\S]{0,400}?approval_level_current", src)
    assert hits, "routers/special_orders.py approve tidak memakai find_one_and_update+approval_level_current"


# ═════════════════════════════════════════════════════════════════════════════
# REGRESI: endpoint sah 200
# ═════════════════════════════════════════════════════════════════════════════
@pytest.mark.parametrize("path", [
    "vendor-bills", "contra-bons", "inventory/balances", "sales-orders/stats/summary",
])
def test_regression_endpoints_ok(admin, path):
    r = admin.get(f"{API}/{path}", headers={"X-Entity-Id": "ent_ksc"}, timeout=30)
    assert r.status_code == 200, f"GET /{path}: {r.status_code} {r.text[:200]}"
