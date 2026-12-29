"""Meja gelombang 3 · Tugas 3 — `GET /api/sample-orders/{id}` (baca satu pesanan sample, izin `sample_order.view`)."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

import pytest

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"


def _id(awal: str) -> str:
    return f"{awal}_g3s_{uuid.uuid4().hex[:8]}"


async def _sos(db, **lebih) -> dict:
    doc = {"id": _id("sos"), "number": f"SOS-G3-{uuid.uuid4().hex[:12]}", "entity_id": KSC, "order_type": "sample",
           "sample_billing": "paid", "status": "waiting_approval", "customer_name": "Toko Sample G3",
           "grand_total": 10_000.0, "paid_total": 0.0,
           "items": [{"product_name": "Katun", "quantity": 1, "unit": "yard", "unit_cost": 777.0}],
           "created_at": datetime.now(timezone.utc).isoformat(), **lebih}
    await db.sales_orders.insert_one(dict(doc))
    return doc


async def _pembaca(akun, sesi, peran_tanpa_acuan, izin=None):
    rid = await peran_tanpa_acuan(izin or {"sample_order": ["view"]}, label=f"Pembaca Sample G3 {uuid.uuid4().hex[:4]}")
    return await sesi(await akun(rid))


async def test_baca_satu_pesanan_sample_dengan_sample_order_view(klien, db, akun, sesi, peran_tanpa_acuan):
    so = await _sos(db)
    h = await _pembaca(akun, sesi, peran_tanpa_acuan)
    # peran ini tidak punya order.view → jalur lama GET /sales-orders/{id} ditolak, jalur baru terbuka
    assert (await klien.get(f"/api/sales-orders/{so['id']}", headers=h)).status_code == 403
    r = await klien.get(f"/api/sample-orders/{so['id']}", headers=h)
    assert r.status_code == 200, r.text
    j = r.json()
    assert (j["id"], j["number"], j["order_type"]) == (so["id"], so["number"], "sample")


async def test_tanpa_sample_order_view_403(klien, db, akun, sesi, peran_tanpa_acuan):
    so = await _sos(db)
    h = await _pembaca(akun, sesi, peran_tanpa_acuan, {"order": ["view"]})
    assert (await klien.get(f"/api/sample-orders/{so['id']}", headers=h)).status_code == 403


async def test_tidak_ada_404(klien, kepala_admin):
    assert (await klien.get("/api/sample-orders/sos_tidak_ada", headers=kepala_admin)).status_code == 404


async def test_bukan_sample_400(klien, db, kepala_admin):
    so = await _sos(db, order_type="regular", number="SO-G3-BIASA")
    r = await klien.get(f"/api/sample-orders/{so['id']}", headers=kepala_admin)
    assert r.status_code == 400
    assert "bukan pesanan sample" in r.text


async def test_pt_lain_ditolak(klien, db, akun, sesi, peran_tanpa_acuan):
    so = await _sos(db, entity_id="ent_lain_g3")
    h = await _pembaca(akun, sesi, peran_tanpa_acuan)
    assert (await klien.get(f"/api/sample-orders/{so['id']}", headers=h)).status_code in (403, 404)


async def test_rute_statis_tidak_tertelan(klien, kepala_admin):
    for jalur in ("/api/sample-orders/desk", "/api/sample-orders/stats/summary", "/api/sample-orders/limits",
                  "/api/sample-orders/kinds"):
        r = await klien.get(jalur, headers=kepala_admin)
        assert r.status_code == 200, (jalur, r.text)


async def test_biaya_disembunyikan_untuk_peran_tanpa_biaya(klien, db, akun, sesi, peran_tanpa_acuan, kepala_admin):
    so = await _sos(db)
    h = await _pembaca(akun, sesi, peran_tanpa_acuan)
    j = (await klien.get(f"/api/sample-orders/{so['id']}", headers=h)).json()
    assert "unit_cost" not in j["items"][0]
    sama = (await klien.get(f"/api/sample-orders/{so['id']}", headers=kepala_admin)).json()
    assert sama["items"][0].get("unit_cost") == 777.0   # pemegang costing.view tetap melihat


async def test_sales_hanya_membuka_miliknya(klien, db, akun, sesi):
    pemilik = await akun("sales")
    lain = await akun("sales")
    so = await _sos(db, sales_id=pemilik["id"], sales_name=pemilik["name"], created_by=pemilik["id"])
    assert (await klien.get(f"/api/sample-orders/{so['id']}", headers=await sesi(pemilik))).status_code == 200
    r = await klien.get(f"/api/sample-orders/{so['id']}", headers=await sesi(lain))
    assert r.status_code == 403, r.text


async def test_baris_meja_sample_membawa_status_untuk_aksi_batal(klien, db, kepala_admin):
    so = await _sos(db)
    desk = (await klien.get("/api/sample-orders/desk", headers=kepala_admin)).json()
    baris = next(x for q in desk["queues"] if q["id"] == "bayar_sampel" for x in q["rows"] if x["ref_id"] == so["id"])
    assert baris["status"] == "waiting_approval"
