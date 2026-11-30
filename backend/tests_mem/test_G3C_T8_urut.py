"""G3-C T8 — urutan menurut nilai tidak membocorkan peringkat yang disamarkan (07 §3.2-4; G1 parkir M3).

* Daftar SO `?sort=-grand_total` untuk peran tanpa `nominal.harga_jual` → urutan bawaan (terbaru dulu), bukan nilai.
* Ringkasan "pelanggan teratas" diurut jumlah pesanan, bukan omzet.
* Analitik stok tanpa izin nilai: baris tidak diurut menurut nilai (kelas → qty).
Hitungan tangan: tiga SO dibuat urut waktu A (lama, Rp9 jt) → B (Rp1 jt) → C (baru, Rp5 jt). Urut nilai = A, C, B;
urut bawaan (terbaru dulu) = C, B, A.
"""
from __future__ import annotations

import uuid

import pytest

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"


async def _tiga(db, tag: str, cust: str = "", status: str = "approved"):
    out = []
    for i, (nilai, jam) in enumerate(((9_000_000.0, "01"), (1_000_000.0, "02"), (5_000_000.0, "03"))):
        so = {"id": f"so_{tag}_{i}_{uuid.uuid4().hex[:4]}", "number": f"SO-{tag}-{i}", "entity_id": KSC,
              "customer_id": cust or f"cus_{tag}_{i}", "customer_name": f"Toko {tag} {i}", "status": status,
              "order_type": "regular", "grand_total": nilai, "total_amount": nilai,
              "created_at": f"2026-11-29T{jam}:00:00+00:00", "updated_at": f"2026-11-29T{jam}:00:00+00:00",
              "items": [{"product_id": "p", "quantity": 1, "price": nilai, "line_total": nilai}]}
        await db.sales_orders.insert_one(dict(so))
        out.append(so)
    return out


async def _h(peran_tanpa_acuan, akun, sesi, izin, label):
    return await sesi(await akun(await peran_tanpa_acuan(izin, label=label), entitas=(KSC,)), entitas=KSC)


async def test_G3C_T8_U1_urut_nilai_diabaikan_bila_tersamar(klien, db, peran_tanpa_acuan, akun, sesi):
    a, b, c = await _tiga(db, "urut")
    tag = {a["id"]: "A", b["id"]: "B", c["id"]: "C"}
    tersamar = await _h(peran_tanpa_acuan, akun, sesi, {"order": ["view"]}, "Urut Tanpa Harga Uji")
    berizin = await _h(peran_tanpa_acuan, akun, sesi, {"order": ["view"], "nominal": ["harga_jual"]}, "Urut Berharga Uji")

    async def urutan(h):
        r = await klien.get("/api/sales-orders?page=1&page_size=50&sort=-grand_total&q=SO-urut", headers=h)
        assert r.status_code == 200, r.text
        return "".join(tag[x["id"]] for x in r.json()["items"] if x["id"] in tag)
    assert await urutan(berizin) == "ACB"     # urut nilai untuk pemegang izin (perilaku hari ini)
    assert await urutan(tersamar) == "CBA"    # urutan bawaan: tidak membuka peringkat nilai


async def test_G3C_T8_U2_pelanggan_teratas_urut_jumlah(klien, db, peran_tanpa_acuan, akun, sesi):
    await _tiga(db, "top", status="shipped")
    extra = {"id": f"so_top_x_{uuid.uuid4().hex[:4]}", "number": "SO-top-x", "entity_id": KSC,
             "customer_id": "cus_top_1", "customer_name": "Toko top 1", "status": "shipped", "order_type": "regular",
             "grand_total": 10.0, "total_amount": 10.0, "created_at": "2026-11-29T04:00:00+00:00", "items": []}
    await db.sales_orders.insert_one(dict(extra))
    h = await _h(peran_tanpa_acuan, akun, sesi, {"order": ["view"]}, "Teratas Tanpa Harga Uji")
    from datetime import datetime, timezone
    if datetime.now(timezone.utc).isoformat() > "2026-12-06":   # di luar jendela 7 hari data uji
        pytest.skip("G3C-T8 — data uji bertanggal 29 Nov di luar jendela 7 hari")
    top = (await klien.get("/api/sales-orders/stats/summary", headers=h)).json()["periods"]["7d"]["top_customers"]
    mine = [t for t in top if str(t["customer_id"]).startswith("cus_top_")]
    assert mine and mine[0]["customer_id"] == "cus_top_1" and mine[0]["count"] == 2   # 2 pesanan (Rp1 jt + Rp10)
    assert all(t["revenue"] == "••••" for t in top)


def test_G3C_T8_U3_analitik_stok_tanpa_nilai_tidak_urut_nilai():
    from services.stock_analytics_service import redact_values
    res = {"rows": [{"sku": "B", "classification": "dead", "on_hand_qty": 5, "value": 900},
                    {"sku": "A", "classification": "dead", "on_hand_qty": 50, "value": 10},
                    {"sku": "C", "classification": "best", "on_hand_qty": 1, "value": 5000}],
           "summary": {}}
    rows = redact_values(res)["rows"]
    assert [r["sku"] for r in rows] == ["A", "B", "C"] and all("value" not in r for r in rows)
