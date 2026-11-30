"""G6-C putaran perbaikan 1, butir 8 (Important T10) — kelanjutan aset yang dilepas sebagian.

U1 (probe `probe-c2` P2) — unit produksi: kapasitas sisa ikut dipotong porsinya, tarif per unit tetap.
  Mesin 12.000.000 / 1.200 jam (10.000 per jam), Jan & Feb masing-masing 100 jam (akumulasi 2.000.000). Lepas 50 % pada
  28 Feb tanpa hasil → biaya 6.000.000, akumulasi 1.000.000, nilai buku 5.000.000; kapasitas sisa separuh mesin
  (1.200 − 200) × 50 % = 500 jam → `units_total` = 200 + 500 = 700. Maret 50 jam → 5.000.000 / 500 × 50 = 500.000
  (dulu 250.000 karena kapasitas tetap 1.200).
U2 (probe `probe-c2` P3) — jadwal penyusutan memakai biaya & akumulasi yang konsisten dengan riwayat: sebelum lepas =
  biaya awal 12 jt (Jan–Mar 1 jt/bulan, nilai buku Maret 9 jt), mulai April = sisa sesudah lepas (biaya 6 jt, akumulasi
  1,5 jt) → April–Desember 500.000/bulan, nilai buku Desember 0 (dulu habis September: 3 jt − 6 × 500.000).
"""
import itertools

import pytest

from pembantu import AKTOR_UJI, buka_sumber_hutang, pt_uji

pytestmark = pytest.mark.anyio
BA = "ba_g6c_p108"
URL = "/api/fixed-assets"
JT = 1_000_000
_n = itertools.count(1)


@pytest.fixture(scope="module")
async def pt(aplikasi, db, kepala_admin):
    from services import gl_mapping_service as glm
    eid = await pt_uji("G6CP108")
    await glm.set_mapping("aset.sumber_hutang", eid, "2-1900", "uji G6-C P8", AKTOR_UJI)
    await buka_sumber_hutang(eid)
    await db.bank_accounts.insert_one({"id": BA, "name": "BCA P8", "account_type": "bank", "cash_type": "bank",
                                       "bank_name": "BCA", "entity_id": eid, "is_active": True, "status": "active",
                                       "opening_balance": 0})
    return {"id": eid, "h": {**kepala_admin, "X-Entity-Id": eid}}


async def _aset(klien, pt, **kw):
    r = await klien.post(URL, headers=pt["h"], json={
        "name": f"Mesin P8-{next(_n)}", "category": "Peralatan & Mesin", "acquisition_cost": 12 * JT,
        "acquisition_date": "2026-01-05", "useful_life_months": 12, "salvage_value": 0, "funding_source": "hutang",
        "entity_id": pt["id"], **kw})
    assert r.status_code == 200, r.text
    return r.json()["id"]


async def _susut(klien, pt, aid, bulan, jam=None):
    if jam is not None:
        r = await klien.post(f"{URL}/{aid}/usage", headers=pt["h"], json={"period": bulan, "quantity": jam})
        assert r.status_code == 200, r.text
    r = await klien.post(f"{URL}/run-depreciation", headers=pt["h"], json={"period": bulan, "asset_id": aid})
    assert r.json()["posted"] == 1, r.text
    return r.json()


async def test_G6C_P1_08_U1_unit_produksi_kapasitas_ikut_dipotong(klien, db, pt):
    aid = await _aset(klien, pt, method="units_of_production", units_total=1200, unit_label="jam")
    for m in ("2026-01", "2026-02"):
        await _susut(klien, pt, aid, m, jam=100)
    r = await klien.post(f"{URL}/{aid}/dispose", headers=pt["h"], json={"proceeds": 0, "date": "2026-02-28",
                                                                       "portion_pct": 50})
    assert r.status_code == 200, r.text
    a = await db.fin_fixed_assets.find_one({"id": aid}, {"_id": 0})
    assert (a["acquisition_cost"], a["accumulated_depreciation"], a["units_total"]) == (6 * JT, 1 * JT, 700)
    assert a["estimate_changes"][-1]["after"]["units_total"] == 700
    await _susut(klien, pt, aid, "2026-03", jam=50)
    e = await db.fin_depreciation_entries.find_one({"asset_id": aid, "period": "2026-03"}, {"_id": 0})
    assert e["amount"] == 500_000, e


async def test_G6C_P1_08_U2_jadwal_sesudah_lepas_sebagian(klien, db, pt):
    from services import fixed_asset_service as svc
    aid = await _aset(klien, pt)
    for m in (1, 2, 3):
        await _susut(klien, pt, aid, f"2026-{m:02d}")
    r = await klien.post(f"{URL}/{aid}/dispose", headers=pt["h"], json={
        "proceeds": 4 * JT, "date": "2026-03-31", "payment": "kas", "bank_account_id": BA, "buyer_name": "Bengkel B",
        "portion_pct": 50})
    assert r.status_code == 200, r.text
    a = await db.fin_fixed_assets.find_one({"id": aid}, {"_id": 0})
    ents = await db.fin_depreciation_entries.find({"asset_id": aid}, {"_id": 0}).to_list(50)
    rows = {x["period"]: x for x in svc.depreciation_schedule(a, ents)}
    assert [rows[f"2026-{m:02d}"]["book_value"] for m in (1, 2, 3)] == [11 * JT, 10 * JT, 9 * JT]
    assert [rows[f"2026-{m:02d}"]["amount"] for m in range(4, 13)] == [500_000] * 9
    assert rows["2026-04"]["accumulated"] == 2 * JT and rows["2026-04"]["book_value"] == 4 * JT
    assert rows["2026-12"]["book_value"] == 0
    # jadwal = angka posting: April yang diposting sama dengan proyeksinya
    await _susut(klien, pt, aid, "2026-04")
    e = await db.fin_depreciation_entries.find_one({"asset_id": aid, "period": "2026-04"}, {"_id": 0})
    assert e["amount"] == rows["2026-04"]["amount"]
