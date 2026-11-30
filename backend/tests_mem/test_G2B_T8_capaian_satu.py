"""G2-B T8 (N1-a, 11-D-05) — SATU angka capaian penagihan untuk kartu "Capaian & Insentif Saya", Beranda Sales, dan HP;
kartu tahunan dari data Capaian yang ada.

Fixture (DISISIP; fakta insentif dibangun ulang pola KM-T2): sales S `ent_ksc`, pesanan 10.000.000 dibuat 2 Nov 2026,
kwitansi tunai 4.000.000 tanggal 10 Nov. Target S: November 2026 pencairan 8.000.000; tahun 2026 pencairan 40.000.000
(target tahun = angka tersendiri, KM-T1).

  U1 `GET /api/incentive/me?period=2026` → kartu tahunan: uang masuk 4.000.000 dari 40.000.000 = 10,0 %, tanpa lembar &
     komisi otomatis (kode lama: 400 "Periode harus satu bulan").
  U2 Beranda Sales November: `target.achievement_pct` = Capaian 4/8 = 50,0 %, `target.amount` = 8.000.000, sumber
     "capaian" (dulu angka KPI mesin — definisi lain).
"""
from __future__ import annotations

import pytest

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"


@pytest.fixture(scope="module")
async def f(db, akun):
    from pembantu import AKTOR_UJI
    from services import incentive_facts
    from services import incentive_targets as itg
    s = await akun("sales", entitas=(KSC,))
    await db.customers.insert_one({"id": "cus_g2bt8", "name": "Toko G2BT8", "entity_id": KSC, "status": "active",
                                   "assigned_sales_id": s["id"]})
    gt = 10_000_000
    await db.sales_orders.insert_one({
        "id": "so_g2bt8", "number": "SO/G2BT8/1", "entity_id": KSC, "customer_id": "cus_g2bt8", "status": "completed",
        "subtotal": gt, "grand_total": gt, "items": [{"product_id": "prd_g2bt8", "quantity": 100, "base_quantity": 100,
                                                       "price": 100_000, "line_total": gt, "category": "G2BT8"}],
        "payments": [{"id": "pay_g2bt8", "kind": "kas", "amount": 4_000_000, "date": "2026-11-10T03:00:00+00:00",
                      "created_at": "2026-11-10T03:00:00+00:00"}],
        "sales_attribution": [{"sales_id": s["id"], "split": 1.0}], "created_at": "2026-11-02T03:00:00+00:00"})
    await itg.save_target(KSC, {"sales_id": s["id"], "period_type": "month", "period": "2026-11",
                                "target_sales_amount": 20_000_000, "target_collection_amount": 8_000_000}, AKTOR_UJI)
    await itg.save_target(KSC, {"sales_id": s["id"], "period_type": "year", "period": "2026",
                                "target_sales_amount": 100_000_000, "target_collection_amount": 40_000_000}, AKTOR_UJI)
    await incentive_facts.rebuild()
    return {"s": s}


async def test_G2B_T8_U1_kartu_tahunan(klien, sesi, f):
    r = await klien.get("/api/incentive/me", params={"period": "2026"}, headers=await sesi(f["s"], entitas=KSC))
    assert r.status_code == 200, r.text
    j = r.json()
    assert (j["period"], j["period_type"], j["sheets"], j["auto_commission"]) == ("2026", "year", [], None)
    a = j["achievement"]
    assert (a["uang_masuk"], a["target_collection"], a["pct_pencairan"]) == (4_000_000, 40_000_000, 10.0)


async def test_G2B_T8_U2_beranda_satu_angka_capaian(f, monkeypatch):
    from services import home_service
    from services.incentive_me import capaian_saya
    monkeypatch.setattr(home_service, "_current_month", lambda: "2026-11")
    beranda = await home_service.sales_home(f["s"]["id"], KSC)
    kartu = await capaian_saya(KSC, f["s"]["id"], "2026-11")
    t = beranda["target"]
    assert (t["achievement_pct"], t["amount"], t["achievement_source"]) == (50.0, 8_000_000, "capaian")
    assert t["achievement_pct"] == kartu["pct_pencairan"]
