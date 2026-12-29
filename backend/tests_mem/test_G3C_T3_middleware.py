"""G3-C T3 — satu middleware respons: harga jual SO tersamar untuk peran tanpa `nominal.harga_jual` (permintaan pemilik
29 Nov: "Admin Sales yang tidak boleh melihat nominal harga SO"), utuh dengan izin; penanda tidak bisa dikirim balik.

Peran uji = peran kustom TANPA ACUAN (02_STANDAR §6) yang memegang izin layar penuh pesanan (`order.view`), dengan dan
tanpa kelompok nominal — tidak ada acuan nama peran.
Hitungan tangan: SO 10 yard × Rp125.000 = Rp1.250.000, PPN 11% Rp137.500, total Rp1.387.500, dibayar Rp400.000.
"""
from __future__ import annotations

import json
import uuid

import pytest

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
MASK = "••••"
ANGKA = ("125000", "1250000", "137500", "1387500", "400000", "1.387.500")


async def _so(db, **extra) -> dict:
    sid = f"so_g3c_t3_{uuid.uuid4().hex[:6]}"
    so = {"id": sid, "number": f"SO-G3C3-{uuid.uuid4().hex[:12]}", "entity_id": KSC, "customer_id": "cus_g3c_t3",
          "customer_name": "Toko Nominal", "status": "approved", "order_type": "regular", "payment_status": "partial",
          "total_amount": 1250000.0, "net_subtotal": 1250000.0, "dpp": 1250000.0, "ppn_rate": 11,
          "ppn_amount": 137500.0, "grand_total": 1387500.0, "paid_total": 400000.0, "approval_amount": 1387500.0,
          "created_at": "2026-11-28T00:00:00+00:00", "updated_at": "2026-11-28T00:00:00+00:00",
          "items": [{"product_id": "p_g3c", "product_name": "Kain Nominal", "quantity": 10, "unit": "yard",
                     "price": 125000.0, "discount_percent": 0, "line_total": 1250000.0, "subtotal": 1250000.0}],
          "pending_approvals": [{"type": "nilai", "status": "pending", "amount": 1387500.0,
                                 "reason": "Nilai order Rp 1.387.500 memerlukan persetujuan."}],
          **extra}
    await db.sales_orders.insert_one(dict(so))
    return so


@pytest.fixture(scope="module")
async def tersamar(peran_tanpa_acuan, akun, sesi):
    rid = await peran_tanpa_acuan({"order": ["view"], "customer": ["view"], "product": ["view"]},
                                  label="Admin Sales Tanpa Harga Uji")
    u = await akun(rid, entitas=(KSC,))
    return await sesi(u, entitas=KSC)


@pytest.fixture(scope="module")
async def berizin(peran_tanpa_acuan, akun, sesi):
    rid = await peran_tanpa_acuan({"order": ["view"], "customer": ["view"], "product": ["view"],
                                   "nominal": ["harga_jual"]}, label="Admin Sales Berharga Uji")
    u = await akun(rid, entitas=(KSC,))
    return await sesi(u, entitas=KSC)


def _bersih(teks: str) -> None:
    for a in ANGKA:
        assert a not in teks, a


async def test_G3C_T3_U1_daftar_dan_rincian_tersamar(klien, db, tersamar):
    so = await _so(db)
    r = await klien.get("/api/sales-orders", headers=tersamar)
    assert r.status_code == 200, r.text
    assert r.headers.get("x-kn-nominal-hidden") == "harga_jual"
    row = next(o for o in r.json() if o["id"] == so["id"])
    _bersih(json.dumps(row, ensure_ascii=False))
    assert row["grand_total"] == MASK and row["items"][0]["price"] == MASK and row["paid_total"] == MASK
    assert row["items"][0]["quantity"] == 10 and row["payment_status"] == "partial" and row["ppn_rate"] == 11
    r = await klien.get(f"/api/sales-orders/{so['id']}", headers=tersamar)
    assert r.status_code == 200, r.text
    d = r.json()
    _bersih(json.dumps(d, ensure_ascii=False))
    assert d["pending_approvals"][0]["reason"] == "Nilai order Rp •••• memerlukan persetujuan."
    assert d["_nominal_hidden"] == ["harga_jual"]


async def test_G3C_T3_U2_halaman_jumlah_tetap(klien, db, tersamar):
    await _so(db)
    r = await klien.get("/api/sales-orders?page=1&page_size=5", headers=tersamar)
    assert r.status_code == 200, r.text
    j = r.json()
    assert isinstance(j["total"], int) and j["total"] >= 1, "jumlah baris (bukan uang) tetap angka"


async def test_G3C_T3_U3_ringkasan_status_dan_omzet(klien, db, tersamar):
    await _so(db, status="shipped")
    r = await klien.get("/api/sales-orders/stats/summary", headers=tersamar)
    assert r.status_code == 200, r.text
    j = r.json()
    for st in j["by_status"].values():
        assert st["grand_total"] == MASK and st["total_amount"] == MASK and isinstance(st["count"], int)
    for p in j["periods"].values():
        assert p["revenue"] == MASK and p["avg_order_value"] == MASK and isinstance(p["orders"], int)
    assert isinstance(j["total_orders"], int) and isinstance(j["pending_count"], int)


async def test_G3C_T3_U4_dasbor_orders(klien, db, tersamar):
    so = await _so(db)
    r = await klien.get("/api/dashboard", headers=tersamar)
    assert r.status_code == 200, r.text
    rows = [o for o in r.json()["orders"] if o["id"] == so["id"]]
    assert rows and rows[0]["grand_total"] == MASK
    _bersih(json.dumps(rows, ensure_ascii=False))


async def test_G3C_T3_U5_berizin_utuh_tanpa_header(klien, db, berizin, kepala_admin):
    so = await _so(db)
    for h in (berizin, kepala_admin):
        r = await klien.get(f"/api/sales-orders/{so['id']}", headers=h)
        assert r.status_code == 200, r.text
        assert "x-kn-nominal-hidden" not in r.headers
        d = r.json()
        assert d["grand_total"] == 1387500.0 and d["items"][0]["price"] == 125000.0 and "_nominal_hidden" not in d


async def test_G3C_T3_U6_penanda_dikirim_balik_ditolak(klien, tersamar, kepala_admin):
    for h in (tersamar, kepala_admin):
        r = await klien.post("/api/sales-orders/preview-allocation", headers=h,
                             json={"items": [{"product_id": "p_g3c", "quantity": 1, "price": MASK}]})
        assert r.status_code == 400, r.text
        assert "Rp ••••" in r.json()["detail"]


def test_G3C_T3_U7_satu_middleware_di_luar_idempotensi():
    import server
    names = [m.cls.__name__ for m in server.app.user_middleware]
    assert "FieldVisibilityMiddleware" not in names and "ODCostVisibilityMiddleware" not in names
    assert names.count("RedaksiResponsMiddleware") == 1
    # Starlette: daftar `user_middleware` = paling luar dulu → redaksi lebih luar daripada idempotensi
    assert names.index("RedaksiResponsMiddleware") < names.index("IdempotencyMiddleware")
