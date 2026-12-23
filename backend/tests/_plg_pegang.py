"""PLG Tahap 1 (R-T14c) — pembantu uji lingkungan A: jadikan sales tertentu PEMEGANG sebuah toko lewat pintu resmi.

Aturan baru (spec §6.3): pesanan hanya boleh dibuat oleh sales pemegang toko. Uji yang memesan sebagai akun `sales` untuk
toko data acuan (mis. `cust_toko_kain`, tanpa pemegang) menetapkan pemegangnya di awal lewat `POST /customers/{id}/reassign`
(aturan tidak dilemahkan; hanya fixture yang mengikuti). Idempoten: sudah dipegang sales itu → tidak melakukan apa-apa.
"""
import os

import requests

API = os.environ.get("REACT_APP_BACKEND_URL", "http://localhost:8001").rstrip("/") + "/api"
SANDI = "demo12345"


def _login(email: str, entity: str = "ent_ksc"):
    r = requests.post(f"{API}/auth/login", json={"email": email, "password": SANDI}, timeout=20)
    assert r.status_code == 200, f"login {email}: {r.text}"
    j = r.json()
    s = requests.Session()
    s.headers.update({"Authorization": f"Bearer {j['token']}", "X-Entity-Id": entity})
    return s, (j.get("user") or {})


def pegang(customer_id: str, sales_email: str = "sales@kainnusantara.id", entity: str = "ent_ksc") -> str:
    """Pastikan `sales_email` pemegang `customer_id`; mengembalikan id sales itu."""
    _, u = _login(sales_email, entity)
    sales_id = u["id"]
    adm, _ = _login("admin@kainnusantara.id", entity)
    c = adm.get(f"{API}/customers/{customer_id}/360", timeout=30)
    assert c.status_code == 200, c.text
    if (c.json().get("assigned_sales_id") or "") == sales_id:
        return sales_id
    r = adm.post(f"{API}/customers/{customer_id}/reassign", timeout=30,
                 json={"assigned_sales_id": sales_id, "reason": "Uji env A: pemegang toko uji"})
    assert r.status_code == 200, r.text
    return sales_id
