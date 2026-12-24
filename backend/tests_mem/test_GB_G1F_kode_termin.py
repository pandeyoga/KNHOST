"""G1-F (SSOT-10) — kode termin yang dipakai tidak bisa diganti; pesanan memotret hari terminnya.

Hitung tangan: pesanan NET60 yang dikirim 1 Des 2026 jatuh tempo 30 Jan 2027 (60 hari), walau master kemudian diubah
(dulu, sesudah kode diganti, jatuh tempo diam-diam memakai cadangan 30 hari).
"""
from __future__ import annotations

import uuid

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio

KSC, KANDA = "ent_ksc", "ent_kanda"


def _id(a):
    return f"{a}_g1ft_{uuid.uuid4().hex[:8]}"


async def _termin(db, hari=60, ent="all", kode=None, **x):
    t = {"id": _id("pterm"), "entity_id": ent, "code": kode or f"T{uuid.uuid4().hex[:6].upper()}", "name": "Tempo uji",
         "type": "credit", "net_days": hari, "dp_percent": 0, "installment_count": 0, "sort": 99, "active": True,
         "created_at": now_iso(), **x}
    await db.payment_terms.insert_one(dict(t))
    return t


async def _ubah(klien, h, t, ent="all", **data):
    return await klien.patch(f"/api/payment-terms/{t['id']}", json={"data": data}, headers={**h, "X-Entity-Id": ent})


async def test_SSOT10_kode_dipakai_ditolak_dengan_jumlah(klien, db, kepala_admin):
    t = await _termin(db)
    for _ in range(2):
        await db.sales_orders.insert_one({"id": _id("so"), "entity_id": KSC, "payment_term_code": t["code"]})
    await db.suppliers.insert_one({"id": _id("sup"), "code": _id("S"), "entity_id": KSC, "payment_term_code": t["code"]})
    await db.customer_credit_profiles.insert_one({"id": _id("ccp"), "customer_id": _id("cus"), "entity_id": KSC,
                                                  "allowed_term_codes": ["CBD", t["code"]]})
    r = await _ubah(klien, kepala_admin, t, code="LAIN" + t["code"])
    assert r.status_code == 409, r.text
    for kata in ("2 pesanan penjualan", "1 pemasok", "1 profil kredit pelanggan"):
        assert kata in r.json()["detail"], r.json()
    assert (await db.payment_terms.find_one({"id": t["id"]}))["code"] == t["code"]
    r = await _ubah(klien, kepala_admin, t, name="Tempo dua bulan", code=t["code"])   # nama tetap bisa diganti
    assert r.status_code == 200, r.text


async def test_SSOT10_kode_belum_dipakai_boleh_diganti(klien, db, kepala_admin):
    t = await _termin(db)
    assert (await _ubah(klien, kepala_admin, t, code=t["code"] + "B")).status_code == 200


async def test_SSOT10_baris_khusus_pt_dihitung_pt_itu(klien, db, kepala_admin):
    """KANDA punya baris khusus: pesanan KANDA memakai baris itu, pesanan KSC memakai baris global."""
    g = await _termin(db)
    k = await _termin(db, 45, KANDA, g["code"])
    await db.sales_orders.insert_one({"id": _id("so"), "entity_id": KANDA, "payment_term_code": g["code"]})
    r = await _ubah(klien, kepala_admin, k, ent=KANDA, code=k["code"] + "X")
    assert r.status_code == 409 and "1 pesanan penjualan" in r.json()["detail"], r.text
    assert (await _ubah(klien, kepala_admin, g, code=g["code"] + "Y")).status_code == 200   # tidak ada pemakai global


async def test_SSOT10_baris_khusus_tanpa_global_tidak_dihapus_bila_dipakai(klien, db, kepala_admin):
    k = await _termin(db, 45, KANDA)
    h = {**kepala_admin, "X-Entity-Id": KANDA}
    await db.sales_orders.insert_one({"id": _id("so"), "entity_id": KANDA, "payment_term_code": k["code"]})
    r = await klien.delete(f"/api/payment-terms/{k['id']}", headers=h)
    assert r.status_code == 409 and "1 pesanan penjualan" in r.json()["detail"], r.text
    assert await db.payment_terms.find_one({"id": k["id"]})


async def test_SSOT10_termin_bawaan_tidak_dinonaktifkan(klien, db, kepala_admin):
    from services.config_service import default_payment_term_code
    kode = await default_payment_term_code("")
    t = await db.payment_terms.find_one({"code": kode, "entity_id": "all"}, {"_id": 0})
    r = await klien.delete(f"/api/payment-terms/{t['id']}", headers={**kepala_admin, "X-Entity-Id": "all"})
    assert r.status_code == 409 and "Termin bawaan" in r.json()["detail"], r.text
    r = await _ubah(klien, kepala_admin, t, code="X" + kode)
    assert r.status_code == 409 and "Termin bawaan" in r.json()["detail"], r.text


@pytest.fixture(scope="module")
async def toko(db, akun):
    s = await akun("sales", entitas=(KSC,))
    cid, pid = _id("cus"), _id("prd")
    await db.products.insert_one({"id": pid, "sku": pid.upper(), "name": "Kain uji termin", "category": "Uji",
                                  "base_unit": "yard", "price": 60_000, "status": "active", "is_active": True,
                                  "lifecycle": "produksi", "created_at": now_iso()})
    await db.customers.insert_one({
        "id": cid, "code": cid.upper(), "name": "Toko termin", "entity_id": KSC, "status": "active", "credit_limit": 0,
        "pic_name": "Bu Rina", "phone": "6281200000000", "assigned_sales_id": s["id"], "assigned_sales_name": s["name"],
        "sales_team": [{"sales_id": s["id"], "name": s["name"], "role": "pic", "split_pct": 100.0}],
        "addresses": [{"id": f"addr_{cid}", "label": "Toko", "recipient_name": "Bu Rina", "phone": "6281200000000",
                       "city": "Bandung", "address": "Jl. Uji No. 1", "is_primary": True}], "created_at": now_iso()})
    await db.entity_prices.insert_one({"id": _id("ep"), "entity_id": KSC, "product_id": pid, "sell_price": 55_000,
                                       "status": "active", "is_listed": True, "valid_from": "2026-01-01",
                                       "created_at": now_iso()})
    return {"cus": cid, "prd": pid}


async def _pesan(klien, h, toko, kode):
    return await klien.post("/api/sales-orders", headers={**h, "X-Entity-Id": KSC}, json={
        "customer_id": toko["cus"], "shipping_address_id": "", "entity_id": KSC, "allow_backorder": True,
        "payment_term_code": kode, "items": [{"product_id": toko["prd"], "quantity": 10, "unit": "yard"}]})


async def test_SSOT10_pesanan_memotret_hari_dan_menolak_kode_asing(klien, db, kepala_admin, toko):
    from services import report_basis as rb
    t = await _termin(db, 60)
    r = await _pesan(klien, kepala_admin, toko, t["code"])
    assert r.status_code == 200, r.text
    so = await db.sales_orders.find_one({"id": r.json()["id"]}, {"_id": 0})
    assert so["payment_term_days"] == 60 and so["payment_term_name"] == "Tempo uji"
    await db.payment_terms.update_one({"id": t["id"]}, {"$set": {"net_days": 14}})   # master diubah sesudah pesanan
    hari = rb.hari_termin({}, so, await rb.peta_termin([so]))
    assert (hari, rb.jatuh_tempo("2026-12-01", hari)) == (60, "2027-01-30")
    r = await _pesan(klien, kepala_admin, toko, "TIDAKADA9")
    assert r.status_code == 400 and "TIDAKADA9" in r.text, r.text


async def test_SSOT10_ganti_termin_pesanan_ikut_memotret_hari(klien, db, kepala_admin, toko):
    from services import so_override_service as sov
    a, b = await _termin(db, 60), await _termin(db, 7)
    so = (await _pesan(klien, kepala_admin, toko, a["code"])).json()
    patch, _ = await sov._header(await db.sales_orders.find_one({"id": so["id"]}, {"_id": 0}),
                                 {"payment_term_code": b["code"]}, can_loosen_term=True)
    assert patch["payment_term_days"] == 7
