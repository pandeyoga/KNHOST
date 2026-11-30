"""G2-B T5 (11-D-01, D-08; keputusan pemilik M31) — tim sales pesanan berizin; anggota wajib penerima komisi aktif di PT
pesanan; checkout menolak anggota nonaktif (juga tim warisan pelanggan); batas anggota dari pengaturan PT.

Alur: `POST /api/sales-orders` (pola `test_KA4_potret_pesanan.py`, produk & harga PT DISISIP).
  U1 Sales A (tanpa `order.set_sales_team`) mengirim tim A 50 / B 50 untuk pelanggan milik A → tim = tim pelanggan
     [A 100] (kode lama: isian dipakai, B mendapat 50 %).
  U2 Admin (berizin) mengirim tim A 60 / B 40 → tim isian dipakai.
  U3 anggota isian nonaktif / bukan penerima komisi / tidak ditugaskan di PT → 400 berkalimat.
  U4 pelanggan yang PIC-nya sudah nonaktif → checkout 400 menunjuk penetapan sales (dulu pesanan mewarisi PIC nonaktif).
  U5 `GET /api/sales-team/rules` → batas anggota = pengaturan PT (3 sesudah diubah); `can_set_team` per pelaku.
  U6 izin: peran kustom tanpa acuan ber-`order.set_sales_team` → tim isian dipakai; Manajer Kosong → 403.
"""
from __future__ import annotations

from typing import Any, Dict, List

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio

KSC, KANDA = "ent_ksc", "ent_kanda"


def _pelanggan(cid: str, pic: Dict[str, Any]) -> Dict[str, Any]:
    return {"id": cid, "code": cid.upper(), "name": f"Toko {cid}", "entity_id": KSC, "status": "active",
            "credit_limit": 0, "assigned_sales_id": pic["id"], "assigned_sales_name": pic["name"],
            "sales_team": [{"sales_id": pic["id"], "name": pic["name"], "role": "pic", "split_pct": 100.0}],
            "addresses": [{"id": f"addr_{cid}", "label": "Toko", "recipient_name": "Bu Rina", "phone": "6281200000000",
                           "city": "Bandung", "address": "Jl. Uji No. 1", "is_primary": True}],
            "created_at": now_iso()}


@pytest.fixture(scope="module")
async def f(db, akun):
    u = {k: await akun("sales", entitas=(KSC,)) for k in ("a", "b", "x", "keluar")}
    u["kanda"] = await akun("sales", entitas=(KANDA,))
    await db.users.update_many({"id": {"$in": [u["x"]["id"], u["keluar"]["id"]]}}, {"$set": {"status": "inactive"}})
    await db.customers.insert_many([_pelanggan("cus_g2bt5_a", u["a"]), _pelanggan("cus_g2bt5_keluar", u["keluar"])])
    await db.products.insert_one({"id": "prd_g2bt5", "sku": "G2BT5", "name": "Kain G2BT5", "category": "G2BT5",
                                  "base_unit": "yard", "price": 60_000, "status": "active", "is_active": True,
                                  "lifecycle": "produksi", "created_at": now_iso()})
    await db.entity_prices.insert_one({"id": "ep_g2bt5", "entity_id": KSC, "product_id": "prd_g2bt5", "sell_price": 55_000,
                                       "status": "active", "is_listed": True, "valid_from": "2026-01-01",
                                       "created_at": now_iso()})
    return {"u": u}


def _tim(*anggota) -> List[Dict[str, Any]]:
    return [{"sales_id": a["id"], "name": a["name"], "role": "pic" if i == 0 else "co", "split_pct": pct}
            for i, (a, pct) in enumerate(anggota)]


async def _pesan(klien, h, cust: str, team: List[Dict[str, Any]]):
    return await klien.post("/api/sales-orders", headers={**h, "X-Entity-Id": KSC}, json={
        "customer_id": cust, "shipping_address_id": "", "entity_id": KSC, "allow_backorder": True,
        "items": [{"product_id": "prd_g2bt5", "quantity": 10, "unit": "yard"}], "sales_team": team})


def _anggota(so: Dict[str, Any]) -> List[tuple]:
    return [(m["sales_id"], m["split_pct"]) for m in so["sales_team"]]


async def test_G2B_T5_U1_tanpa_izin_tim_pelanggan(klien, db, sesi, f):
    a, b = f["u"]["a"], f["u"]["b"]
    r = await _pesan(klien, await sesi(a, entitas=KSC), "cus_g2bt5_a", _tim((a, 50.0), (b, 50.0)))
    assert r.status_code == 200, r.text
    so = await db.sales_orders.find_one({"id": r.json()["id"]})
    assert _anggota(so) == [(a["id"], 100.0)]


async def test_G2B_T5_U2_berizin_tim_isian(klien, db, kepala_admin, f):
    a, b = f["u"]["a"], f["u"]["b"]
    r = await _pesan(klien, kepala_admin, "cus_g2bt5_a", _tim((a, 60.0), (b, 40.0)))
    assert r.status_code == 200, r.text
    so = await db.sales_orders.find_one({"id": r.json()["id"]})
    assert _anggota(so) == [(a["id"], 60.0), (b["id"], 40.0)]


async def test_G2B_T5_U3_anggota_isian_diperiksa(klien, db, kepala_admin, f):
    a = f["u"]["a"]
    adm = await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0})
    sebelum = await db.sales_orders.count_documents({})
    for lain, kata in ((f["u"]["x"], "sudah nonaktif"), (adm, "bukan penerima komisi"),
                       (f["u"]["kanda"], "tidak ditugaskan di PT")):
        r = await _pesan(klien, kepala_admin, "cus_g2bt5_a", _tim((a, 50.0), (lain, 50.0)))
        assert r.status_code == 400 and kata in r.json()["detail"], r.text
    assert await db.sales_orders.count_documents({}) == sebelum   # ditolak sebelum pesanan lahir


async def test_G2B_T5_U4_pic_pelanggan_nonaktif_ditolak(klien, kepala_admin, f):
    r = await _pesan(klien, kepala_admin, "cus_g2bt5_keluar", [])
    assert r.status_code == 400, r.text
    assert "sudah nonaktif" in r.json()["detail"] and "Pelanggan tanpa sales aktif" in r.json()["detail"]


async def test_G2B_T5_U5_aturan_dari_pengaturan(klien, sesi, kepala_admin, f):
    from services import config_resolver as resolver
    r = await klien.get("/api/sales-team/rules", headers={**kepala_admin, "X-Entity-Id": KSC})
    assert r.status_code == 200 and r.json() == {"max_members": 2, "can_set_team": True}, r.text
    await resolver.set_value("sales.group_sales_max_members", 3, scope_type="entity", scope_id=KSC, actor="uji",
                             reason="uji G2-B T5")
    try:
        r = await klien.get("/api/sales-team/rules", headers={**(await sesi(f["u"]["a"], entitas=KSC))})
        assert r.status_code == 200 and r.json() == {"max_members": 3, "can_set_team": False}, r.text
    finally:
        await resolver.set_value("sales.group_sales_max_members", 2, scope_type="entity", scope_id=KSC, actor="uji",
                                 reason="uji G2-B T5 pulih")


async def test_G2B_T5_U6_izin_peran_kustom(klien, db, akun, sesi, peran_tanpa_acuan, peran_manajer_kosong, f):
    a, b = f["u"]["a"], f["u"]["b"]
    rid = await peran_tanpa_acuan({"order": ["view", "create", "set_sales_team"], "customer": ["view"],
                                   "product": ["view"]})
    u = await akun(rid, entitas=(KSC,))
    r = await _pesan(klien, await sesi(u, entitas=KSC), "cus_g2bt5_a", _tim((a, 70.0), (b, 30.0)))
    assert r.status_code == 200, r.text
    so = await db.sales_orders.find_one({"id": r.json()["id"]})
    assert _anggota(so) == [(a["id"], 70.0), (b["id"], 30.0)]
    kosong = await akun(await peran_manajer_kosong(), entitas=(KSC,))
    r = await klien.get("/api/sales-team/rules", headers=await sesi(kosong, entitas=KSC))
    assert r.status_code == 403
