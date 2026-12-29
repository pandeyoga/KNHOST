"""G1-C T3 (07-G2) — `orders[]` di `/api/dashboard` disaring biaya seperti jalur pesanan lain.

Baris pesanan membawa `unit_cost`/`margin_pct` (kunci HPP, `COST_FIELDS`) dan baris hasil pesanan khusus membawa
`cost_price` (biaya kontrak OD). Peran tanpa `costing.view` tidak menerima yang pertama; peran tanpa
`od_pricing.view_cost` tidak menerima yang kedua. Admin menerima semuanya.
"""
from __future__ import annotations

import json
import uuid

import pytest

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"


async def _so(db, sales_id: str) -> dict:
    so = {"id": f"so_g1c_t3_{uuid.uuid4().hex[:6]}", "number": f"SO-G1C3-{uuid.uuid4().hex[:12]}", "entity_id": KSC,
          "customer_id": "cus_g1c_t3", "customer_name": "Toko Dasbor", "status": "approved", "order_type": "regular",
          "sales_id": sales_id, "created_by": sales_id, "grand_total": 1000000.0, "total_amount": 900000.0,
          "created_at": "2026-11-20T00:00:00+00:00", "updated_at": "2026-11-20T00:00:00+00:00",
          "items": [{"product_id": "p1", "product_name": "Kain Biasa", "quantity": 10, "price": 50000.0,
                     "unit_cost": 31000.0, "margin_pct": 38.0},
                    {"product_id": "p2", "product_name": "Kain OD", "quantity": 5, "price": 80000.0,
                     "special_order_price": True, "cost_price": 48000.0, "margin_pct": 40.0, "unit_cost": 48000.0}]}
    await db.sales_orders.insert_one(dict(so))
    return so


def _kunci(obj, ke=None):
    ke = set() if ke is None else ke
    if isinstance(obj, dict):
        for k, v in obj.items():
            ke.add(k)
            _kunci(v, ke)
    elif isinstance(obj, list):
        for v in obj:
            _kunci(v, ke)
    return ke


async def test_sales_tidak_menerima_biaya_di_pesanan_dasbor(klien, db, sesi, akun):
    u = await akun("sales")
    so = await _so(db, u["id"])
    r = await klien.get("/api/dashboard", headers=await sesi(u))
    assert r.status_code == 200, r.text
    ords = [o for o in r.json()["orders"] if o["id"] == so["id"]]
    assert ords, "pesanan miliknya tetap tampil"
    ke = _kunci(ords)
    assert not (ke & {"unit_cost", "margin_pct", "cost_price"}), sorted(ke & {"unit_cost", "margin_pct", "cost_price"})
    assert "48000" not in json.dumps(ords) and "31000" not in json.dumps(ords)
    assert ords[0]["items"][0]["price"] == 50000.0     # harga jual tetap


async def test_admin_menerima_biaya_di_pesanan_dasbor(klien, db, kepala_admin, akun):
    u = await akun("sales")
    so = await _so(db, u["id"])
    r = await klien.get("/api/dashboard", headers=kepala_admin)
    assert r.status_code == 200, r.text
    ords = [o for o in r.json()["orders"] if o["id"] == so["id"]]
    assert ords, r.text[:300]
    it = ords[0]["items"]
    assert it[0]["unit_cost"] == 31000.0
    assert it[1]["cost_price"] == 48000.0
