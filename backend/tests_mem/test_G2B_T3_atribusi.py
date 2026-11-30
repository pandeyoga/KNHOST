"""G2-B T3 (11-D-05, D-09, D-19, D-31; keputusan pemilik M2, M30, M33) — satu pemilik angka (potret atribusi pesanan)
untuk mesin komisi, KPI, dan papan peringkat; satu aturan walk-in/house account untuk mesin dan Capaian; penerima
komisi = izin penanda `commission_earner.receive`.

Fixture: tarif kategori `G2BT3` Rp 500/m tanpa batas margin (DISISIP); pesanan 200 m @ 50.000 = 10.000.000, komisi
penuh 200 × 500 = 100.000. Pesanan U1/U2/U4 DISISIP; pesanan walk-in U3 lewat API `POST /api/sales-orders` (alur).

Hitung tangan:
  U1 SO tim A 50 % (PIC) / B 50 %, pelanggan milik A, lunas Nov → komisi A 50.000, B 50.000 (sama dengan mesin lama).
     KPI: A total_sales 5 jt & uang masuk 5 jt; B 5 jt & 5 jt (KPI lama: A 10 jt, B 0). Peringkat: A = B = 5 jt.
  U2 pelanggan pindah dari D ke C sesudah SO tanpa tim dibuat D (potret [D]); lunas Nov → komisi D 100.000, C 0
     (mesin lama: C 100.000, D 0). KPI D 10 jt.
  U3 walk-in (pelanggan `shared_walk_in`, tanpa sales): dibuat sales S (penerima komisi) → `sales_id` = S, potret [S];
     lunas → komisi S 100.000 = omzet & uang masuk S di Capaian. Dibuat Admin (bukan penerima) → potret "Tanpa sales":
     tidak berkomisi untuk siapa pun; Capaian tidak memberi siapa pun. Peran kustom tanpa acuan ber-izin penerima →
     `sales_id` = dirinya.
  U4 bulan FINAL (Okt, catatan tanpa versi): SO tanpa tim potret [D], pelanggan kini milik C, lunas Okt → aturan lama:
     C 100.000, D 0 (bulan final tidak berubah).
  U5 izin: peran kustom tanpa acuan ber-`commission_earner.receive` → masuk `sales_roster`; Manajer Kosong tidak;
     migrasi `kb0:izin-penerima-komisi` memberi izin ke peran kustom berkategori sales.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
GT = 200 * 50_000
NOV = "2026-11-10T03:00:00+00:00"


def _items() -> List[Dict[str, Any]]:
    return [{"product_id": "prd_g2bt3", "sku": "G2BT3", "product_name": "Kain G2BT3", "category": "G2BT3",
             "quantity": 200, "base_quantity": 200, "unit": "meter", "base_unit": "meter", "price": 50_000,
             "line_total": GT, "discount_percent": 0, "unit_cost": 0}]


async def _pesanan(db, so_id: str, cust: str, *, team: Optional[List[Dict[str, Any]]] = None,
                   potret: Optional[List[Dict[str, Any]]] = None, bayar: str = NOV,
                   dibuat: str = "2026-11-02T03:00:00+00:00") -> None:
    doc = {"id": so_id, "number": f"SO/G2BT3/{so_id[-4:].upper()}", "entity_id": KSC, "customer_id": cust,
           "status": "completed", "items": _items(), "subtotal": GT, "grand_total": GT,
           "payments": [{"id": f"pay_{so_id}", "kind": "kas", "amount": GT, "date": bayar, "created_at": bayar}],
           "created_at": dibuat}
    if team:
        doc["sales_team"] = team
    if potret is not None:
        doc["sales_attribution"] = potret
    await db.sales_orders.insert_one(doc)


async def _pelanggan(db, cid: str, owner: str = "", **lain) -> None:
    await db.customers.insert_one({"id": cid, "code": cid.upper(), "name": f"Toko {cid}", "entity_id": KSC,
                                   "status": "active", "assigned_sales_id": owner, "credit_limit": 0,
                                   "addresses": [{"id": f"addr_{cid}", "label": "Toko", "recipient_name": "Bu Rina",
                                                  "phone": "6281200000000", "city": "Bandung", "address": "Jl. Uji 1",
                                                  "is_primary": True}],
                                   "created_at": now_iso(), **lain})


@pytest.fixture(scope="module")
async def f(db, akun):
    u = {k: await akun("sales", entitas=(KSC,)) for k in ("a", "b", "c", "d", "c4", "d4", "s")}
    await db.incentive_rates.insert_one({"id": "rate_g2bt3", "entity_id": KSC, "category": "G2BT3",
                                         "per_unit_amount": 500.0, "margin_cap_pct": 0.0, "status": "active"})
    await _pelanggan(db, "cus_g2bt3_u1", u["a"]["id"])
    await _pesanan(db, "so_g2bt3_u1", "cus_g2bt3_u1",
                   team=[{"sales_id": u["a"]["id"], "role": "pic", "split_pct": 50.0},
                         {"sales_id": u["b"]["id"], "role": "co", "split_pct": 50.0}],
                   potret=[{"sales_id": u["a"]["id"], "split": 0.5}, {"sales_id": u["b"]["id"], "split": 0.5}])
    await _pelanggan(db, "cus_g2bt3_u2", u["c"]["id"])   # sudah pindah ke C
    await _pesanan(db, "so_g2bt3_u2", "cus_g2bt3_u2", potret=[{"sales_id": u["d"]["id"], "split": 1.0}])
    await _pelanggan(db, "cus_g2bt3_u4", u["c4"]["id"])
    await _pesanan(db, "so_g2bt3_u4", "cus_g2bt3_u4", potret=[{"sales_id": u["d4"]["id"], "split": 1.0}],
                   bayar="2026-10-10T03:00:00+00:00", dibuat="2026-10-02T03:00:00+00:00")
    for k in ("c4", "d4"):
        await db.commission_carry_balances.insert_one({
            "id": f"cmsb_g2bt3_{k}", "entity_id": KSC, "sales_id": u[k]["id"], "period": "2026-10", "carry_out": 0.0,
            "total": 0.0, "journal_id": "", "finalized_at": "2026-11-01T02:00:00+00:00"})
    # walk-in + produk untuk alur API
    await _pelanggan(db, "cus_g2bt3_walkin", "", shared_walk_in=True)
    await db.products.insert_one({"id": "prd_g2bt3_api", "sku": "G2BT3-API", "name": "Kain G2BT3 API",
                                  "category": "G2BT3", "base_unit": "meter", "price": 60_000, "status": "active",
                                  "is_active": True, "lifecycle": "produksi", "created_at": now_iso()})
    await db.entity_prices.insert_one({"id": "ep_g2bt3", "entity_id": KSC, "product_id": "prd_g2bt3_api",
                                       "sell_price": 50_000, "status": "active", "is_listed": True,
                                       "valid_from": "2026-01-01", "created_at": now_iso()})
    return {"u": u}


async def _komisi(sid: str, period: str = "2026-11") -> float:
    from services import sales_force_service as sf
    return (await sf.compute_commission(sid, period, KSC))["total_incentive"]


async def test_G2B_T3_U1_kpi_dan_peringkat_berporsi(f):
    from services import sales_force_service as sf
    a, b = f["u"]["a"]["id"], f["u"]["b"]["id"]
    assert (await _komisi(a), await _komisi(b)) == (50_000, 50_000)
    ka, kb = await sf.sales_kpi(a, "2026-11", KSC), await sf.sales_kpi(b, "2026-11", KSC)
    assert (ka["total_sales"], ka["total_collected"], kb["total_sales"], kb["total_collected"]) == (
        5_000_000, 5_000_000, 5_000_000, 5_000_000)
    papan = {r["sales_id"]: r for r in await sf.leaderboard("2026-11", KSC)}
    assert papan[a]["total_sales"] == papan[b]["total_sales"] == 5_000_000


async def test_G2B_T3_U2_potret_menang_atas_pemilik_pelanggan_kini(f):
    from services import sales_force_service as sf
    c, d = f["u"]["c"]["id"], f["u"]["d"]["id"]
    assert (await _komisi(d), await _komisi(c)) == (100_000, 0)
    assert (await sf.sales_kpi(d, "2026-11", KSC))["total_sales"] == 10_000_000
    assert (await sf.sales_kpi(c, "2026-11", KSC))["total_sales"] == 0


async def test_G2B_T3_U4_bulan_final_aturan_lama(f):
    c4, d4 = f["u"]["c4"]["id"], f["u"]["d4"]["id"]
    assert (await _komisi(c4, "2026-10"), await _komisi(d4, "2026-10")) == (100_000, 0)


async def _walkin(klien, h) -> Dict[str, Any]:
    r = await klien.post("/api/sales-orders", headers={**h, "X-Entity-Id": KSC}, json={
        "customer_id": "cus_g2bt3_walkin", "shipping_address_id": "", "entity_id": KSC, "allow_backorder": True,
        "items": [{"product_id": "prd_g2bt3_api", "quantity": 200, "unit": "meter"}]})
    assert r.status_code == 200, r.text
    return r.json()


async def _lunasi(db, so_id: str) -> Dict[str, Any]:
    so = await db.sales_orders.find_one({"id": so_id}, {"_id": 0})
    gt = float(so["grand_total"])
    await db.sales_orders.update_one({"id": so_id}, {"$set": {"status": "completed", "payments": [
        {"id": f"pay_{so_id}", "kind": "kas", "amount": gt, "date": NOV, "created_at": NOV}]}})
    return so


async def test_G2B_T3_U3_walkin_milik_sales_pembuat_atau_tanpa_sales(klien, db, sesi, kepala_admin, f):
    from services import incentive_facts
    from services.incentive_me import capaian_saya
    s = f["u"]["s"]
    so = await _lunasi(db, (await _walkin(klien, await sesi(s, entitas=KSC)))["id"])
    assert so["sales_id"] == s["id"] and so["sales_attribution"] == [{"sales_id": s["id"], "split": 1.0}]
    adm = await _lunasi(db, (await _walkin(klien, kepala_admin))["id"])
    assert adm["sales_id"] is None and adm["sales_attribution"] == [{"sales_id": "", "split": 1.0}]
    # mesin: S hanya mendapat pesanan buatannya (200 m × 500 dari harga 50.000)
    assert await _komisi(s["id"]) == 100_000
    # Capaian: uang masuk S = pesanan S saja; pesanan Admin tidak milik siapa pun
    await incentive_facts.rebuild()
    assert (await capaian_saya(KSC, s["id"], "2026-11"))["uang_masuk"] == int(so["grand_total"])
    owners = {r.get("sales_id") async for r in db.fact_collections.find({"so_id": adm["id"]})}
    assert owners == {""}


async def test_G2B_T3_U3b_peran_kustom_berizin_penerima(klien, db, akun, sesi, peran_tanpa_acuan):
    rid = await peran_tanpa_acuan({"order": ["view", "create"], "customer": ["view"], "product": ["view"],
                                   "commission_earner": ["receive"]})
    u = await akun(rid, entitas=(KSC,))
    so = (await _walkin(klien, await sesi(u, entitas=KSC)))
    doc = await db.sales_orders.find_one({"id": so["id"]}, {"_id": 0, "sales_id": 1})
    assert doc["sales_id"] == u["id"]


async def test_G2B_T3_U5_roster_dari_izin_dan_migrasi(klien, db, akun, kepala_admin, peran_tanpa_acuan,
                                                     peran_manajer_kosong):
    from services.incentive_targets import sales_roster
    from services import custom_role_service as crs
    berizin = await akun(await peran_tanpa_acuan({"commission_earner": ["receive"]}), entitas=(KSC,))
    kosong = await akun(await peran_manajer_kosong(), entitas=(KSC,))
    ids = {r["id"] for r in await sales_roster(KSC)}
    assert berizin["id"] in ids and kosong["id"] not in ids
    # migrasi sekali: peran kustom berkategori sales tanpa izin → diberi
    r = await klien.post("/api/access/roles", headers=kepala_admin, json={
        "label": "Sales Lapangan Uji", "base_role": "", "permissions": {"order": ["view"]},
        "description": "peran uji", "traits": {"kategori_kerja": "sales"}})
    assert r.status_code == 200, r.text
    rid = (r.json().get("role") or r.json())["id"]
    import role_registry as reg
    # putaran 1 (M9) — dulu `pytest.skip` diam-diam; kini migrasi memuat registri dulu (b1-C2), jadi wajib terklasifikasi
    assert reg.category_of(rid) == "sales", reg.category_of(rid)
    await db.permission_settings.update_one({"id": "default"},
                                            {"$pull": {"migrations_applied": crs.KB0_EARNER_MIGRATION_ID}})
    hasil = await crs.migrate_commission_earner_permission()
    assert rid in hasil["diberi"]
    m = (await db.permission_settings.find_one({"id": "default"}))["matrix"]
    assert "receive" in m[rid]["commission_earner"]
    assert (await crs.migrate_commission_earner_permission())["diberi"] == []   # sekali jalan
