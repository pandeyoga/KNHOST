"""G2-B perbaikan putaran 1 — uji reproduksi peninjau b2 (b2-C1) dijadikan uji resmi: akrual DIULANG di bulan KB-0 tetap
tidak memasukkan sales yang tidak bisa dibayar (dulu versi turun 1 → 0 sesudah akrual pertama karena final cadangan
PT·bulan, lalu sales itu dihitung aturan lama dan diakru). Merah di `7473c57`. Fixture = `test_G2B_T6_penerima.py`.
"""
from __future__ import annotations

from typing import Any, Dict

import pytest

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
GT = 200 * 50_000


async def _pesanan(db, kode: str, sid: str, bayar: str = "2026-11-10T03:00:00+00:00",
                   dibuat: str = "2026-11-02T03:00:00+00:00") -> None:
    await db.customers.insert_one({"id": f"cus_g2bt6_{kode}", "name": f"Toko G2BT6 {kode}", "entity_id": KSC,
                                   "status": "active", "assigned_sales_id": sid})
    await db.sales_orders.insert_one({
        "id": f"so_g2bt6_{kode}", "number": f"SO/G2BT6/{kode.upper()}", "entity_id": KSC,
        "customer_id": f"cus_g2bt6_{kode}", "status": "completed", "subtotal": GT, "grand_total": GT,
        "items": [{"product_id": "prd_g2bt6", "sku": "G2BT6", "product_name": "Kain G2BT6", "category": "G2BT6",
                   "quantity": 200, "base_quantity": 200, "unit": "meter", "base_unit": "meter", "price": 50_000,
                   "line_total": GT, "discount_percent": 0, "unit_cost": 0}],
        "payments": [{"id": f"pay_g2bt6_{kode}", "kind": "kas", "amount": GT, "date": bayar, "created_at": bayar}],
        "sales_attribution": [{"sales_id": sid, "split": 1.0}], "created_at": dibuat})


async def _karyawan(db, user: Dict[str, Any], kode: str) -> Dict[str, Any]:
    emp = {"id": f"emp_g2bt6_{kode}", "code": f"EMP-G2BT6-{kode.upper()}", "name": user["name"], "entity_id": KSC,
           "user_id": user["id"], "status": "active", "base_salary": 5_000_000, "allowances": [], "ptkp_status": "TK0",
           "bpjs_kes_enabled": False, "bpjs_tk_enabled": False, "join_date": "2025-01-01",
           "created_at": "2025-01-01T00:00:00+00:00"}
    await db.hr_employees.insert_one(dict(emp))
    return emp


@pytest.fixture(scope="module")
async def f(db, akun, klien, kepala_admin, peran_tanpa_acuan):
    await db.incentive_rates.insert_one({"id": "rate_g2bt6", "entity_id": KSC, "category": "G2BT6",
                                         "per_unit_amount": 500.0, "margin_cap_pct": 0.0, "status": "active"})
    u: Dict[str, Dict[str, Any]] = {}
    u["kustom"] = await akun(await peran_tanpa_acuan({"commission_earner": ["receive"]}), entitas=(KSC,))
    r = await klien.post("/api/access/roles", headers=kepala_admin, json={
        "label": "Sales Tanpa Izin G2BT6", "base_role": "", "permissions": {"order": ["view"]},
        "description": "peran uji", "traits": {"kategori_kerja": "sales"}})
    assert r.status_code == 200, r.text
    u["kategori"] = await akun((r.json().get("role") or r.json())["id"], entitas=(KSC,))
    u["digaji"] = await akun("sales", entitas=(KSC,))
    u["tanpa_karyawan"] = await akun("sales", entitas=(KSC,))
    u["lama"] = await akun("sales", entitas=(KSC,))
    emp = {}
    for k in ("kustom", "kategori", "digaji"):
        emp[k] = await _karyawan(db, u[k], k)
    for k in ("kustom", "kategori", "digaji", "tanpa_karyawan"):
        await _pesanan(db, k, u[k]["id"])
    await _pesanan(db, "lama", u["lama"]["id"], bayar="2026-10-10T03:00:00+00:00", dibuat="2026-10-02T03:00:00+00:00")
    await db.commission_carry_balances.insert_one({
        "id": "cmsb_g2bt6_lama", "entity_id": KSC, "sales_id": u["lama"]["id"], "period": "2026-10", "carry_out": 0.0,
        "total": 100_000.0, "journal_id": "", "finalized_at": "2026-11-01T02:00:00+00:00"})
    return {"u": u, "emp": emp}


async def test_RV_akrual_ulang_tetap_tanpa_penerima_tak_terbayar(f, db):
    """Tinjauan: akrual pertama Nov (bulan KB-0) melewati sales tanpa karyawan; akrual DIULANG (koreksi) di bulan yang
    sama — apakah sales itu tetap dilewati?"""
    from services import gl_service as gl
    from services.commission_rules import penilai_versi
    sid = f["u"]["tanpa_karyawan"]["id"]
    v0 = await penilai_versi(sid, KSC)(KSC, "2026-11")
    _t1, r1 = await gl.incentive_accrual_rincian(KSC, "2026-11")
    entry = await gl.post_incentive_accrual(KSC, "2026-11", "uji", date="2026-11-30T10:00:00+00:00")
    v1 = await penilai_versi(sid, KSC)(KSC, "2026-11")
    _t2, r2 = await gl.incentive_accrual_rincian(KSC, "2026-11")
    print("versi sebelum", v0, "sesudah akrual", v1, "jurnal", bool(entry))
    print("rincian1", sorted((r["sales_id"][-6:], r["total"]) for r in r1))
    print("rincian2", sorted((r["sales_id"][-6:], r["total"]) for r in r2))
    assert sid not in {r["sales_id"] for r in r1}
    assert sid not in {r["sales_id"] for r in r2}, "akrual ulang memasukkan sales yang tidak bisa dibayar"
