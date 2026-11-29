"""G2-B T6 (11-D-31, D-08) — penerima komisi ditentukan izin penanda `commission_earner.receive` (bukan kategori peran
`sales`); akrual hanya untuk penerima yang BISA dibayar (karyawan digaji PT·bulan itu dan berizin); antrean "Pelanggan
tanpa sales aktif" memuat pelanggan milik sales nonaktif.

Fixture (DISISIP): tarif kategori `G2BT6` Rp 500/m; pesanan 200 m @ 50.000 lunas 10 Nov 2026 per sales → komisi
200 × 500 = 100.000. Karyawan (`hr_employees.user_id`) pola `test_KMT4_insentif_gaji.py`.

  P1 slip: peran kustom TANPA acuan ber-izin penerima + karyawan → `_commission_for` = 100.000 (kode lama: {} karena
     kategorinya bukan sales). Peran kustom berkategori sales TANPA izin → {} (kode lama: 100.000).
  P2 akrual November (bulan KB-0): sales ber-karyawan diakru 100.000; sales TANPA karyawan (tidak bisa digaji) tidak
     masuk rincian (kode lama: diakru 100.000, tidak pernah dibayar). Σ akrual = Σ yang bisa dibayar.
  P3 akrual bulan FINAL beraturan lama (Okt, catatan tanpa versi): sales tanpa karyawan tetap di rincian (bulan lama
     tidak berubah).
  P4 antrean Meja Admin Sales: pelanggan yang sales-nya nonaktif → baris "sales nonaktif".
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


async def test_G2B_T6_P1_slip_mengikuti_izin(f):
    from services import hr_payroll_service as hps
    hasil = await hps._commission_for(f["emp"]["kustom"], "2026-11", KSC)
    assert hasil.get("total") == 100_000 and hasil.get("versi_aturan") == 1
    assert await hps._commission_for(f["emp"]["kategori"], "2026-11", KSC) == {}


async def test_G2B_T6_P2_akrual_hanya_penerima_yang_bisa_dibayar(f):
    from services.gl_service import incentive_accrual_rincian
    _total, rincian = await incentive_accrual_rincian(KSC, "2026-11")
    per = {r["sales_id"]: r["total"] for r in rincian}
    assert per.get(f["u"]["digaji"]["id"]) == 100_000
    assert per.get(f["u"]["kustom"]["id"]) == 100_000
    assert f["u"]["tanpa_karyawan"]["id"] not in per
    assert f["u"]["kategori"]["id"] not in per


async def test_G2B_T6_P3_bulan_final_lama_tetap(f):
    from services.gl_service import incentive_accrual_rincian
    _total, rincian = await incentive_accrual_rincian(KSC, "2026-10")
    per = {r["sales_id"]: r["total"] for r in rincian}
    assert per.get(f["u"]["lama"]["id"]) == 100_000


async def test_G2B_T6_P4_antrean_pelanggan_sales_nonaktif(db, akun):
    from services import work_desk_service as wds
    keluar = await akun("sales", entitas=(KSC,))
    await db.users.update_one({"id": keluar["id"]}, {"$set": {"status": "inactive"}})
    await db.customers.insert_one({"id": "cus_g2bt6_keluar", "code": "G2BT6-K", "name": "Toko Sales Keluar",
                                   "entity_id": KSC, "status": "active", "assigned_sales_id": keluar["id"],
                                   "created_at": "2026-11-01T00:00:00+00:00"})
    adm = await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0})
    hasil = await wds.sales_admin_desk(adm, {"entity_id": KSC}, [KSC])
    antre = next(q for q in hasil["queues"] if q["id"] == "pelanggan_tanpa_sales")
    assert antre["label"] == "Pelanggan tanpa sales aktif"
    baris = next(r for r in antre["rows"] if r["ref_id"] == "cus_g2bt6_keluar")
    assert baris["badge"] == "sales nonaktif" and "nonaktif" in baris["subtitle"]
