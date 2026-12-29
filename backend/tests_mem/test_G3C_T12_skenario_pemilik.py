"""G3-C — skenario pemilik ujung ke ujung (07 §5.1 gelombang 1): "Admin Sales tanpa harga" = peran kustom berdasar Admin
Sales lalu izin "Lihat harga jual & nilai penjualan" dicabut lewat editor peran (API yang sama dengan layar). Semua
nominal SO-nya jadi "Rp ••••": daftar, rincian, ringkasan status, meja, pelacak, cetak, ekspor; pekerjaan non-harga
(qty, status, meja) tetap jalan. Peran Admin Sales bawaan tidak berubah.
"""
from __future__ import annotations

import json
import uuid

import pytest

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"


async def test_G3C_skenario_admin_sales_tanpa_harga(klien, db, kepala_admin, akun, sesi):
    so = {"id": f"so_g3c_sk_{uuid.uuid4().hex[:6]}", "number": f"SO-SKN-{uuid.uuid4().hex[:12]}", "entity_id": KSC,
          "customer_id": "cus_skn", "customer_name": "Toko Skenario", "customer_city": "Solo", "status": "approved",
          "order_type": "regular", "payment_status": "pending", "grand_total": 7770000.0, "total_amount": 7000000.0,
          "dpp": 7000000.0, "ppn_rate": 11, "ppn_amount": 770000.0, "paid_total": 0.0,
          "created_at": "2026-11-29T05:00:00+00:00", "updated_at": "2026-11-29T05:00:00+00:00",
          "items": [{"product_id": "p_skn", "product_name": "Kain Skenario", "sku": "SKN-1", "quantity": 70,
                     "unit": "yard", "price": 100000.0, "line_total": 7000000.0, "subtotal": 7000000.0}]}
    await db.sales_orders.insert_one(dict(so))
    # 1) pemilik membuat peran dari Admin Sales, lalu mematikan kelompok harga jual (izin lain tetap)
    r = await klien.post("/api/access/roles", headers=kepala_admin, json={
        "label": "Admin Sales tanpa harga", "base_role": "sales_admin", "description": "skenario pemilik"})
    assert r.status_code == 200, r.text
    rid = (r.json().get("role") or r.json())["id"]
    role = (await klien.get(f"/api/access/roles/{rid}", headers=kepala_admin)).json()
    perms = {k: list(v) for k, v in role["permissions"].items()}
    assert "harga_jual" in perms["nominal"], "turunan Admin Sales mewarisi izin lihat harga jual (hari ini melihat)"
    perms["nominal"] = [a for a in perms["nominal"] if a != "harga_jual"]
    r = await klien.patch(f"/api/access/roles/{rid}", headers=kepala_admin,
                        json={"permissions": perms, "expected_version": role.get("version")})
    assert r.status_code == 200, r.text
    h = await sesi(await akun(rid, entitas=(KSC,)), entitas=KSC)
    bawaan = await sesi(await akun("sales_admin", entitas=(KSC,)), entitas=KSC)
    angka = ("7770000", "7000000", "770000", "100000", "7.770.000")

    # 2) daftar & rincian: kolom tetap, angka "••••"; qty/status tetap
    d = (await klien.get(f"/api/sales-orders/{so['id']}", headers=h)).json()
    assert d["grand_total"] == "••••" and d["items"][0]["quantity"] == 70 and d["status"] == "approved"
    assert not any(a in json.dumps(d) for a in angka)
    # 3) ringkasan status (chip) & meja Admin Sales & pelacak
    st = (await klien.get("/api/sales-orders/stats/summary", headers=h)).json()
    assert all(v["grand_total"] == "••••" for v in st["by_status"].values())
    desk = (await klien.get("/api/sales-admin/desk", headers=h)).json()
    assert not any(a in json.dumps(desk) for a in angka)
    trk = (await klien.get("/api/desks/so-tracker?desk=sales_admin", headers=h)).json()
    assert next(x for x in trk["rows"] if x["id"] == so["id"])["grand_total"] == "••••"
    # 4) cetak SO tetap boleh (M37 usul a), nominal tersamar
    html = (await klien.get(f"/api/pdf/render/sales_order/{so['id']}?format=html", headers=h)).text
    assert "Rp ••••" in html and "7.770.000" not in html and "70 yard" in html
    # 5) peran Admin Sales bawaan tidak berubah
    d0 = (await klien.get(f"/api/sales-orders/{so['id']}", headers=bawaan)).json()
    assert d0["grand_total"] == 7770000.0
    # 6) ringkasan peran menyebut kelompok tersamar
    sm = (await klien.get(f"/api/access/roles/{rid}/summary", headers=kepala_admin)).json()
    assert "Lihat harga jual & nilai penjualan" in (sm.get("summary") or sm)["nominal"]["tersamar"]
