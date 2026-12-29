"""G3-C T5 — kelompok harga pokok = syarat tambahan izin biaya lama (keputusan pemilik M41 b: "tetap terpisah,
ditambah syarat 'harga pokok'"), ditegakkan di satu tempat (`dependencies.has_permission`, `COST_SAFE_ROLES`, izin
efektif `/auth/me`). Peran uji = kustom TANPA ACUAN; peran bawaan tidak berubah (preset memberi `harga_pokok` ke semua
pemegang izin biaya — T1).
"""
from __future__ import annotations

import uuid

import pytest

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"


async def _so(db) -> dict:
    so = {"id": f"so_g3c_t5_{uuid.uuid4().hex[:6]}", "number": f"SO-G3C5-{uuid.uuid4().hex[:12]}", "entity_id": KSC,
          "customer_id": "cus_g3c_t5", "customer_name": "Toko Pokok", "status": "approved", "order_type": "regular",
          "grand_total": 500000.0, "created_at": "2026-11-27T00:00:00+00:00",
          "items": [{"product_id": "p", "quantity": 5, "price": 100000.0, "unit_cost": 61000.0, "margin_pct": 39.0}]}
    await db.sales_orders.insert_one(dict(so))
    return so


async def _sesi(peran_tanpa_acuan, akun, sesi, izin, label):
    rid = await peran_tanpa_acuan(izin, label=label)
    return rid, await sesi(await akun(rid, entitas=(KSC,)), entitas=KSC)


async def test_G3C_T5_U1_biaya_tanpa_harga_pokok_ditolak(klien, db, peran_tanpa_acuan, akun, sesi):
    so = await _so(db)
    rid, h = await _sesi(peran_tanpa_acuan, akun, sesi,
                         {"order": ["view"], "costing": ["view"], "od_pricing": ["view_cost"],
                          "nominal": ["harga_jual"]}, "Biaya Tanpa Pokok Uji")
    r = await klien.get("/api/costing/wac", headers=h)
    assert r.status_code == 403, r.text
    d = (await klien.get(f"/api/sales-orders/{so['id']}", headers=h)).json()
    assert "unit_cost" not in d["items"][0] and "margin_pct" not in d["items"][0]    # strip_cost_fields
    assert d["items"][0]["price"] == 100000.0                                         # harga jual tetap
    me = (await klien.get("/api/auth/me", headers=h)).json()
    perms = me.get("permissions") or {}
    assert "view" not in (perms.get("costing") or []) and "view_cost" not in (perms.get("od_pricing") or [])
    from core_utils import COST_SAFE_ROLES
    assert rid not in COST_SAFE_ROLES


async def test_G3C_T5_U2_biaya_dengan_harga_pokok_seperti_hari_ini(klien, db, peran_tanpa_acuan, akun, sesi):
    so = await _so(db)
    rid, h = await _sesi(peran_tanpa_acuan, akun, sesi,
                         {"order": ["view"], "costing": ["view"], "nominal": ["harga_jual", "harga_pokok"]},
                         "Biaya Dengan Pokok Uji")
    r = await klien.get("/api/costing/wac", headers=h)
    assert r.status_code == 200, r.text
    d = (await klien.get(f"/api/sales-orders/{so['id']}", headers=h)).json()
    assert d["items"][0]["unit_cost"] == 61000.0
    me = (await klien.get("/api/auth/me", headers=h)).json()
    assert "view" in (me["permissions"].get("costing") or [])


async def test_G3C_T5_U3_peran_bawaan_tidak_berubah(klien, sesi):
    from core_utils import COST_SAFE_ROLES
    assert {"admin", "manager", "finance"} <= COST_SAFE_ROLES and "sales_admin" not in COST_SAFE_ROLES
    from dependencies import has_permission
    for role, pair, harap in (("sales_admin", ("od_pricing", "view_cost"), True), ("md", ("od_pricing", "view_cost"), True),
                              ("manager", ("costing", "view"), True), ("sales", ("costing", "view"), False),
                              ("finance", ("ai", "view_margin"), True)):
        assert await has_permission({"role": role}, *pair) is harap, (role, pair)


def test_G3C_T5_U4_izin_efektif_murni():
    from nominal_registry import izin_efektif
    perms = {"costing": ["view"], "ai": ["view", "view_margin"], "order": ["view"]}
    assert izin_efektif(perms) == {"costing": [], "ai": ["view"], "order": ["view"]}
    perms["nominal"] = ["harga_pokok"]
    assert izin_efektif(perms)["costing"] == ["view"]
