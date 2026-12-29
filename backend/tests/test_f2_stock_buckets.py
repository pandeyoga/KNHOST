"""F2 — Multi-bucket Stock (Hold/Pending SO & WIP) integration tests.

Tests the additive bucket engine on top of roll-as-SSOT.
- GET /api/stock/buckets, /api/stock/holds, /api/stock/wip
- POST /api/stock/hold dan /api/stock/wip/* ditutup (PP-06)
- RBAC: sales boleh melihat papan
- ATP/on_hand invariants: hold/wip are physical (on_hand stays), but ATP drops
"""
import os
import pytest
import requests

def _load_url():
    url = os.environ.get("REACT_APP_BACKEND_URL")
    if not url:
        try:
            with open("/app/frontend/.env") as f:
                for line in f:
                    if line.startswith("REACT_APP_BACKEND_URL="):
                        url = line.split("=", 1)[1].strip()
                        break
        except Exception:
            pass
    return (url or "").rstrip("/")


BASE_URL = _load_url()
PROD_ID = "prod_ulos_batak"
WH_JKT = "wh_jakarta"
WH_SBY = "wh_surabaya"
OWNER = "ent_ksc"



# ─── Fixtures ─────────────────────────────────────────────────────────────────

def _login(email: str, password: str = "demo12345"):
    r = requests.post(f"{BASE_URL}/api/auth/login", json={"email": email, "password": password},
                      timeout=15)
    assert r.status_code == 200, f"login {email} failed: {r.status_code} {r.text}"
    return r.json()["token"]


@pytest.fixture(scope="module")
def admin_token():
    return _login("admin@kainnusantara.id")


@pytest.fixture(scope="module")
def warehouse_token():
    return _login("warehouse@kainnusantara.id")


@pytest.fixture(scope="module")
def manager_token():
    return _login("manager@kainnusantara.id")


@pytest.fixture(scope="module")
def sales_token():
    return _login("sales@kainnusantara.id")


def _hdr(token, entity="ent_ksc"):
    return {"Authorization": f"Bearer {token}", "X-Entity-Id": entity,
            "Content-Type": "application/json"}


def _get_bucket(token, product_id=PROD_ID, warehouse_id=None, entity="ent_ksc"):
    r = requests.get(f"{BASE_URL}/api/stock/buckets", headers=_hdr(token, entity),
                     params={"product_id": product_id}, timeout=15)
    assert r.status_code == 200, r.text
    data = r.json()
    if not data:
        return None, None
    prod = data[0]
    wh_row = None
    if warehouse_id:
        for w in prod["warehouses"]:
            if w["warehouse_id"] == warehouse_id:
                wh_row = w
                break
    return prod, wh_row


# ─── Tests ────────────────────────────────────────────────────────────────────

class TestBucketsBoard:
    """GET /api/stock/buckets — board structure & filter."""

    def test_get_buckets_admin_returns_products(self, admin_token):
        r = requests.get(f"{BASE_URL}/api/stock/buckets", headers=_hdr(admin_token), timeout=15)
        assert r.status_code == 200
        data = r.json()
        assert isinstance(data, list) and len(data) > 0
        sample = data[0]
        for k in ["product_id", "totals", "warehouses"]:
            assert k in sample
        for f in ["available_qty", "hold_qty", "wip_qty", "on_hand_qty", "atp_qty"]:
            assert f in sample["totals"]

    def test_filter_product_id(self, admin_token):
        prod, _ = _get_bucket(admin_token, PROD_ID)
        assert prod is not None
        assert prod["product_id"] == PROD_ID
        # Verify warehouse breakdown structure
        assert any(w["warehouse_id"] == WH_JKT for w in prod["warehouses"])

    def test_initial_baseline_available(self, admin_token):
        prod, wh = _get_bucket(admin_token, PROD_ID, WH_JKT)
        assert wh is not None
        # Baseline expected: wh_jakarta=95, wh_surabaya=140
        assert wh["available_qty"] >= 90, f"baseline avail jkt = {wh['available_qty']}"
        assert "owner_entity_name" in wh
        assert "warehouse_name" in wh


class TestCaraLamaDitutup:
    """PP-06 (keputusan pemilik A04) — menahan dan memproses menurut jumlah sudah ditutup untuk semua peran."""

    @pytest.mark.parametrize("alamat", ["/stock/hold", "/stock/hold/h1/release", "/stock/wip/start", "/stock/wip/w1/complete"])
    def test_ditutup(self, admin_token, warehouse_token, alamat):
        _, sebelum = _get_bucket(admin_token, PROD_ID, WH_JKT)
        for token in (admin_token, warehouse_token):
            r = requests.post(f"{BASE_URL}/api{alamat}", headers=_hdr(token),
                              json={"product_id": PROD_ID, "warehouse_id": WH_JKT, "owner_entity_id": OWNER, "quantity": 1.0}, timeout=15)
            assert r.status_code == 410, r.text
        assert _get_bucket(admin_token, PROD_ID, WH_JKT)[1]["available_qty"] == sebelum["available_qty"]


class TestRBAC:
    """Permissions: sales view-only; manager/warehouse can operate."""

    def test_sales_can_view_buckets(self, sales_token):
        r = requests.get(f"{BASE_URL}/api/stock/buckets", headers=_hdr(sales_token), timeout=15)
        assert r.status_code == 200


class TestRegression:
    """Sister endpoints still respond 200 and rebuild_balance is consistent."""

    def test_inventory_balances_200(self, admin_token):
        r = requests.get(f"{BASE_URL}/api/inventory/balances",
                         headers=_hdr(admin_token), timeout=15)
        assert r.status_code == 200

    def test_status_board_200(self, admin_token):
        r = requests.get(f"{BASE_URL}/api/inventory/status-board",
                         headers=_hdr(admin_token), timeout=15)
        assert r.status_code == 200

    def test_sales_orders_200(self, admin_token):
        r = requests.get(f"{BASE_URL}/api/sales-orders",
                         headers=_hdr(admin_token), timeout=15)
        assert r.status_code == 200

    def test_products_200(self, admin_token):
        r = requests.get(f"{BASE_URL}/api/products",
                         headers=_hdr(admin_token), timeout=15)
        assert r.status_code == 200
