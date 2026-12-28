"""Iteration 124: AUTH-05 permission matrix optimistic concurrency + GN-15 settings resolver smoke."""
import os
import copy
import threading
import requests
import pytest

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "").rstrip("/")
ENTITY = "ent_ksc"
ADMIN_EMAIL = "admin@kainnusantara.id"
ADMIN_PASSWORD = "demo12345"


@pytest.fixture(scope="module")
def admin_session():
    s = requests.Session()
    s.headers.update({"Content-Type": "application/json", "X-Entity-Id": ENTITY})
    r = s.post(f"{BASE_URL}/api/auth/login",
               json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD})
    assert r.status_code == 200, f"login failed: {r.status_code} {r.text}"
    data = r.json()
    token = data.get("token") or data.get("access_token")
    if token:
        s.headers["Authorization"] = f"Bearer {token}"
    return s


PERAN = "warehouse"   # peran bawaan yang haknya diubah-ubah lalu dikembalikan


@pytest.fixture(scope="module")
def original_matrix(admin_session):
    """Hak peran `PERAN` sebelum uji; dikembalikan sesudahnya lewat pintu yang sama."""
    awal = admin_session.get(f"{BASE_URL}/api/access/roles/{PERAN}")
    assert awal.status_code == 200, awal.text
    izin = copy.deepcopy(admin_session.get(f"{BASE_URL}/api/permissions").json()["matrix"][PERAN])
    yield izin, awal.json()["version"]
    kembali = admin_session.patch(f"{BASE_URL}/api/access/roles/{PERAN}", json={"permissions": izin})
    assert kembali.status_code == 200, f"restore failed: {kembali.text}"


def _ubah(izin, tambah):
    """Salinan izin dengan satu izin yang tidak ada di sana, supaya simpanannya benar-benar mengubah."""
    baru = copy.deepcopy(izin)
    baru["uom"] = sorted({"view", tambah})
    return baru


# --- AUTH-05 tests ---

def test_get_permissions_shape(admin_session):
    r = admin_session.get(f"{BASE_URL}/api/permissions")
    assert r.status_code == 200
    data = r.json()
    assert "matrix" in data and isinstance(data["matrix"], dict)
    assert "version" in data and isinstance(data["version"], int)


def test_cara_lama_ditutup_tidak_menulis(admin_session, original_matrix):
    """PP-02: seluruh matriks tidak lagi ditimpa sekaligus; hak diubah per peran di layar Peran & Hak Akses."""
    sebelum = admin_session.get(f"{BASE_URL}/api/permissions").json()
    r = admin_session.put(f"{BASE_URL}/api/permissions", json={"matrix": {}, "version": sebelum["version"]})
    assert r.status_code == 410 and "Peran & Hak Akses" in r.json()["detail"], r.text
    assert admin_session.get(f"{BASE_URL}/api/permissions").json()["matrix"] == sebelum["matrix"]


def test_simpan_dengan_versi_sekarang_mengganti_versi(admin_session, original_matrix):
    izin, _ = original_matrix
    v = admin_session.get(f"{BASE_URL}/api/access/roles/{PERAN}").json()["version"]
    r = admin_session.patch(f"{BASE_URL}/api/access/roles/{PERAN}", json={"permissions": _ubah(izin, "create"), "expected_version": v})
    assert r.status_code == 200, r.text
    r = admin_session.patch(f"{BASE_URL}/api/access/roles/{PERAN}", json={"permissions": _ubah(izin, "update"), "expected_version": r.json()["version"]})
    assert r.status_code == 200, r.text
    assert admin_session.get(f"{BASE_URL}/api/access/roles/{PERAN}").json()["version"] == r.json()["version"]
    assert "update" in admin_session.get(f"{BASE_URL}/api/permissions").json()["matrix"][PERAN]["uom"]


def test_versi_lama_ditolak_409(admin_session, original_matrix):
    izin, _ = original_matrix
    r = admin_session.patch(f"{BASE_URL}/api/access/roles/{PERAN}", json={"permissions": izin, "expected_version": "versi-lama"})
    assert r.status_code == 409, r.text
    assert "baru saja diubah" in str(r.json().get("detail", "")).lower(), r.text


def test_dua_admin_bersamaan_hanya_satu_yang_berlaku(admin_session, original_matrix):
    izin, _ = original_matrix
    for _i in range(3):
        assert admin_session.patch(f"{BASE_URL}/api/access/roles/{PERAN}", json={"permissions": izin}).status_code == 200
        v = admin_session.get(f"{BASE_URL}/api/access/roles/{PERAN}").json()["version"]
        results = []

        def do_put(tambah):
            s = requests.Session()
            s.headers.update(admin_session.headers)
            results.append(s.patch(f"{BASE_URL}/api/access/roles/{PERAN}",
                                   json={"permissions": _ubah(izin, tambah), "expected_version": v}).status_code)

        threads = [threading.Thread(target=do_put, args=(t,)) for t in ("update", "create")]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        assert sorted(results) == [200, 409], f"got {results}"


# --- GN-15 settings resolver smoke ---

@pytest.mark.parametrize("path", [
    "/api/lots/settings",
    "/api/uom-conversions/settings",
    "/api/receiving/uom-settings",
    "/api/supplier-contracts/policy",
])
def test_gn15_settings_endpoints_ok(admin_session, path):
    r = admin_session.get(f"{BASE_URL}{path}")
    assert r.status_code == 200, f"{path} -> {r.status_code} {r.text[:200]}"
    assert isinstance(r.json(), dict)


def test_tanya_kn_analytics_smoke(admin_session):
    # analytics catalog endpoint
    for p in ["/api/analytics/catalog", "/api/tanya-kn/catalog"]:
        r = admin_session.get(f"{BASE_URL}{p}")
        if r.status_code == 404:
            continue
        assert r.status_code in (200, 403), f"{p} -> {r.status_code} {r.text[:200]}"
        return
    pytest.skip("no analytics catalog endpoint found")
