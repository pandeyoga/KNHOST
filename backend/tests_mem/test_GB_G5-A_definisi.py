"""G5-A — satu definisi angka penjualan (keputusan pemilik #2): Pesanan = nilai pesanan tanpa PPN dan tanpa pesanan batal.

Fixture (ent_ksc, semua bertanggal hari ini WIB; toko milik satu sales):
  A  grand 1.110.000, PPN 110.000, confirmed            → 1.000.000
  B  grand 2.220.000, PPN 220.000, waiting_approval     → 2.000.000 (sudah dipesan, belum disetujui: tetap Pesanan)
  C  grand 555.000,   PPN 55.000,  shipped              →   500.000
  D  grand 9.990.000, PPN 990.000, cancelled            → tidak dihitung
  E  draft / F expired / G rejected, masing-masing 1 jt → tidak dihitung
  H  sample 300.000                                     → tidak dihitung
  I  pengganti retur 700.000                            → tidak dihitung
Hitung tangan: Pesanan = 3.500.000 dari 3 pesanan; rata-rata 1.166.666,67.
"""
from __future__ import annotations

import pytest

from pembantu_plg import pelanggan, pesanan

KSC = "ent_ksc"
HARAP, JUMLAH = 3_500_000, 3


def _item(total):
    return [{"product_id": "prd_g5a", "sku": "G5A", "product_name": "Kain G5A", "category": "Woven", "line_code": "woven",
             "quantity": 10, "base_quantity": 10, "unit": "yard", "base_unit": "yard", "price": total / 10,
             "line_total": total, "unit_cost": 0}]


@pytest.fixture(scope="module")
async def uji(db, akun):
    from core_utils import now_iso
    await db.sales_orders.delete_many({})   # pesanan contoh seed tidak ikut dihitung
    s = await akun("sales", entitas=(KSC,))
    toko = await pelanggan(db, nama="Toko G5A", sales_id=s["id"])
    kini = now_iso()

    async def so(status, dpp, ppn=0.0, **kw):
        return await pesanan(db, toko, status=status, total=dpp + ppn, ppn_amount=float(ppn), created_at=kini,
                             items=_item(dpp), **kw)
    await so("confirmed", 1_000_000, 110_000)
    await so("waiting_approval", 2_000_000, 220_000)
    await so("shipped", 500_000, 55_000)
    await so("cancelled", 9_000_000, 990_000)
    for st in ("draft", "expired", "rejected"):
        await so(st, 1_000_000)
    await so("confirmed", 300_000, order_type="sample")
    await so("confirmed", 700_000, replacement_for_return={"return_id": "ret_x"})
    from services import analytics_facts
    await analytics_facts.rebuild_facts()
    return {"sales": s, "toko": toko}


async def test_G5A_definisi_langsung(db, uji):
    from services import definisi_penjualan as d
    assert await d.total_pesanan({"entity_id": KSC}) == {"jumlah": JUMLAH, "nilai": HARAP}
    per = await d.nilai_per_pelanggan({"entity_id": KSC})
    assert [(r["customer_id"], r["jumlah"], r["nilai"]) for r in per] == [(uji["toko"]["id"], JUMLAH, HARAP)]
    docs = await db.sales_orders.find({}, {"_id": 0}).to_list(None)
    assert round(sum(d.nilai_pesanan(o) for o in docs if d.dihitung(o)), 2) == HARAP   # padanan Python = kueri


async def test_G5A_semua_layar_sama(klien, db, uji, kepala_admin):
    """Ringkasan manajer, statistik daftar pesanan, kecepatan, pelanggan teratas, kartu pelanggan, beranda, dan dasbor."""
    async def ambil(url):
        r = await klien.get(url, headers=kepala_admin)
        assert r.status_code == 200, f"{url}: {r.status_code} {r.text[:200]}"
        return r.json()
    assert (await ambil("/api/reports/summary"))["monthly_revenue"] == HARAP
    p = (await ambil("/api/sales-orders/stats/summary"))["periods"]["7d"]
    assert (p["revenue"], p["fulfilled_count"], p["avg_order_value"]) == (HARAP, JUMLAH, 1_166_666.67)
    assert p["top_customers"][0]["revenue"] == HARAP
    assert (await ambil("/api/reports/order-velocity?days=7"))["total_revenue"] == HARAP
    assert (await ambil("/api/reports/top-customers"))[0]["total_revenue"] == HARAP
    st = (await ambil(f"/api/customers/{uji['toko']['id']}/360"))["stats"]
    assert (st["lifetime_value"], st["total_orders"], st["cancelled_orders"]) == (HARAP, JUMLAH, 6)
    home = (await ambil("/api/home/admin"))["sales"]
    assert (home["today"], home["today_orders"], home["mtd"]) == (HARAP, JUMLAH, HARAP)
    k = (await ambil("/api/penjualan/ringkasan?periode=hari_ini&banding=tidak"))["kartu"]
    assert (k["pesanan"]["nilai"], k["jumlah_pesanan"]["angka"], k["rata_rata"]["nilai"]) == (HARAP, JUMLAH, 1_166_666.67)
    assert k["pelanggan_aktif"]["angka"] == 1


async def test_G5A_dasbor_hp_lama_dan_tanya_kn(klien, db, uji, sesi):
    h = await sesi(uji["sales"])
    d = (await klien.get("/api/sales/order-dashboard", headers=h)).json()
    assert d["revenue_this_month"] == HARAP and d["top_customers"][0]["amount"] == HARAP
    from services import analytics_catalog, analytics_engine as eng
    from services.analytics_time import resolve_period
    sc = eng.Scope(user={"id": "x", "role": "admin"}, entity_ids=[KSC], sales_only=None, line_q={}, policy={})
    assert "net_sales" in analytics_catalog.METRICS
    r = await eng._src_fact(["net_sales", "orders_count"], [], None, resolve_period("today"), [], sc, [], False)
    assert r[()] == {"net_sales": HARAP, "orders_count": JUMLAH}


async def test_G5A_nilai_kpi_tidak_berubah(db, uji):
    """KPI sales tetap memakai dasarnya sendiri (nilai pesanan termasuk PPN, sample ikut) — hanya namanya dibetulkan."""
    from services import sales_force_service as sf
    from services.analytics_time import now_wib
    kpi = await sf.sales_kpi(uji["sales"]["id"], now_wib().strftime("%Y-%m"), KSC)
    assert kpi["total_sales"] == 1_110_000 + 2_220_000 + 555_000 + 300_000   # pengganti retur sudah tidak ikut sejak PLG


async def test_G5A_pesanan_terbuka_tanya_kn_lengkap(db, uji):
    """Daftar kerja "Pesanan terbuka" (Tanya KN dan ringkasan pengiriman) = semua pesanan yang masih harus dikerjakan, termasuk
    sample dan pengganti retur yang memang tidak dihitung sebagai angka Pesanan."""
    from entity_scope import EntityContext
    from services import ai_tools
    u = await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0})
    ctx = EntityContext(user=u, active_entity_id=KSC, allowed_entity_ids=[KSC])
    buka = {o["number"] async for o in db.sales_orders.find({"entity_id": KSC, "status": {"$in": [
        "confirmed", "approved", "reserved", "waiting_stock", "partially_shipped"]}}, {"_id": 0, "number": 1})}
    assert len(buka) == 3                                            # A, sample H, pengganti retur I
    r = await ai_tools.list_records({"record_type": "open_orders", "limit": 50, "filters": [], "period": None}, u, ctx)
    assert {x["number"] for x in r["rows"]} == buka
    # daftar "Pesanan penjualan" tetap sama dengan angka Pesanan
    r = await ai_tools.list_records({"record_type": "sales_orders", "limit": 50, "filters": [], "period": None}, u, ctx)
    assert len(r["rows"]) == JUMLAH and round(sum(x["net_sales"] for x in r["rows"]), 2) == HARAP


async def test_G5A_beranda_nominal_tersembunyi(klien, uji, akun, sesi, peran_tanpa_acuan):
    """Beranda untuk peran yang nominal jualnya disembunyikan: angka penjualan dan uang masuk tersamar, hitungan tetap ada."""
    h = await sesi(await akun(await peran_tanpa_acuan({"manager_home": ["view"], "nominal": []}), entitas=(KSC,)))
    r = await klien.get("/api/home/admin", headers=h)
    assert r.status_code == 200, r.text
    d = r.json()["sales"]
    assert (d["today_orders"], d["mtd_orders"]) == (JUMLAH, JUMLAH)
    assert not [k for k in ("today", "mtd", "collected_mtd") if isinstance(d.get(k), (int, float))], d
    assert str(HARAP) not in r.text
