"""G2-B T1 (08-DP-C5, `02_STANDAR.md` §5 D4) — mesin komisi, KPI sales, dan beranda sales membaca pelanggan dan pesanan
tanpa potong diam-diam (dulu `to_list(2000)` pelanggan dan `to_list(8000)` pesanan per sales).

Database tiruan (`mongomock-motor`) mengabaikan batas `to_list(n)`, jadi pemotongan tidak bisa dibuktikan merah lewat
data di lingkungan B. Bukti merah = penjaga statik U1 (merah di `a75ae29`); U2 memastikan hitungan tetap utuh untuk
pelanggan banyak (fixture kecil: 30 pelanggan, pesanan di pelanggan terakhir → komisi 1.000 × 500 = 500.000).
Pemotongan nyata hanya bisa diuji di MongoDB asli: "belum teruji" di lingkungan A.
"""
from __future__ import annotations

import inspect

import pytest

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
JUMLAH = 30


def test_G2B_T1_U1_tidak_ada_to_list_berbatas_di_jalur_komisi():
    """Penjaga statik: pembaca jalur komisi sales tidak memakai `to_list(<angka>)` untuk pelanggan/pesanan."""
    from services import home_service, sales_force_service as sf
    for fn in (sf.sales_kpi, sf._compute_commission_per_sku, home_service.sales_home):
        src = inspect.getsource(fn)
        assert ".to_list(2000)" not in src and ".to_list(8000)" not in src, fn.__name__


@pytest.fixture(scope="module")
async def f(db, akun):
    sales = await akun("sales", entitas=(KSC,))
    await db.customers.insert_many([
        {"id": f"cus_g2bt1_{i:04d}", "name": f"Toko G2BT1 {i}", "entity_id": KSC, "status": "active",
         "assigned_sales_id": sales["id"], "created_at": "2026-01-01T00:00:00+00:00"} for i in range(JUMLAH)])
    await db.incentive_rates.insert_one({"id": "rate_g2bt1", "entity_id": KSC, "category": "G2BT1", "per_unit_amount": 500.0,
                                         "margin_cap_pct": 0.0, "status": "active"})
    gt = 1000 * 50_000
    await db.sales_orders.insert_one({
        "id": "so_g2bt1", "number": "SO/G2BT1/0001", "entity_id": KSC, "customer_id": f"cus_g2bt1_{JUMLAH - 1:04d}",
        "status": "completed", "subtotal": gt, "grand_total": gt,
        "items": [{"product_id": "prd_g2bt1", "sku": "G2BT1", "product_name": "Kain G2BT1", "category": "G2BT1",
                   "quantity": 1000, "base_quantity": 1000, "unit": "meter", "base_unit": "meter", "price": 50_000,
                   "line_total": gt, "discount_percent": 0, "unit_cost": 0}],
        "payments": [{"amount": gt, "created_at": "2026-11-10T03:00:00+00:00"}],
        "created_at": "2026-11-02T03:00:00+00:00"})
    return {"sales": sales}


async def test_G2B_T1_U2_mesin_dan_kpi_utuh(f):
    from services import sales_force_service as sf
    hasil = await sf.compute_commission(f["sales"]["id"], "2026-11", KSC)
    assert hasil["total_incentive"] == 500_000
    kpi = await sf.sales_kpi(f["sales"]["id"], "2026-11", KSC)
    assert (kpi["customers_count"], kpi["total_sales"]) == (JUMLAH, 50_000_000)
