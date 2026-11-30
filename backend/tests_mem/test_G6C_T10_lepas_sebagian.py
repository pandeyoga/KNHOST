"""G6-C T10 (AT-2, 14-AT-11 "pelepasan sebagian") — sebagian aset dilepas; sisanya tetap disusutkan.

Rencana `docs/superpowers/plans/2026-11-29-g6-c-tagihan-mutasi-aset.md` Tugas 10. `portion_pct` (0 < p < 100): biaya,
akumulasi, dan nilai sisa yang dilepas = p % (dibulatkan sen); jurnal ber-`source_id` `<aset>:lepas:<n>` (P4: satu
jurnal per kejadian); aset tetap aktif dengan nilai sisanya dan ruas estimasi baru (basis = nilai buku sisa, umur sisa).

Hitungan: Mesin 12.000.000, umur 12 bulan garis lurus (1.000.000/bulan), disusutkan Jan–Mar 2026 → akumulasi 3.000.000.
Lepas 50 % pada 31 Mar 2026, dijual tunai 4.000.000 ke rekening BA:
  porsi biaya 6.000.000, porsi akumulasi 1.500.000, nilai buku porsi 4.500.000 → rugi 500.000;
  Dr 1-2900 1.500.000 · Dr 1-1100 4.000.000 · Dr 6-9500 500.000 / Cr 1-2100 6.000.000.
Sisa aset: biaya 6.000.000, akumulasi 1.500.000, nilai buku 4.500.000, 9 bulan lagi → April 4.500.000 / 9 = 500.000.
Sisa dilepas seluruhnya 30 Apr tanpa hasil: akumulasi 2.000.000 → Dr 1-2900 2.000.000 · Dr 6-9500 4.000.000 / Cr 1-2100
6.000.000.
"""
import pytest

from pembantu import AKTOR_UJI, buka_sumber_hutang, pt_uji

pytestmark = pytest.mark.anyio
BA = "ba_g6c_t10"
URL = "/api/fixed-assets"
JT = 1_000_000


@pytest.fixture(scope="module")
async def pt(aplikasi, db, kepala_admin):
    from services import gl_mapping_service as glm
    eid = await pt_uji("G6CT10")
    await glm.set_mapping("aset.sumber_hutang", eid, "2-1900", "uji G6-C T10", AKTOR_UJI)
    await buka_sumber_hutang(eid)
    await db.bank_accounts.insert_one({"id": BA, "name": "BCA Aset T10", "account_type": "bank", "cash_type": "bank",
                                       "bank_name": "BCA", "entity_id": eid, "is_active": True, "status": "active",
                                       "opening_balance": 0})
    return {"id": eid, "h": {**kepala_admin, "X-Entity-Id": eid}}


async def _aset(klien, pt, nama):
    r = await klien.post(URL, headers=pt["h"], json={
        "name": nama, "category": "Peralatan & Mesin", "acquisition_cost": 12 * JT, "acquisition_date": "2026-01-05",
        "useful_life_months": 12, "salvage_value": 0, "funding_source": "hutang", "entity_id": pt["id"]})
    assert r.status_code == 200, r.text
    aid = r.json()["id"]
    for m in (1, 2, 3):
        r = await klien.post(f"{URL}/run-depreciation", headers=pt["h"], json={"period": f"2026-{m:02d}",
                                                                               "asset_id": aid})
        assert r.json()["posted"] == 1, r.text
    return aid


async def _jurnal(db, sid):
    je = await db.journal_entries.find_one({"source_type": "fixed_asset_disposal", "source_id": sid,
                                            "status": {"$ne": "void"}}, {"_id": 0})
    return {(ln["account_code"], round(ln["debit"], 2), round(ln["credit"], 2)) for ln in (je or {}).get("lines", [])}


async def test_G6C_T10_U1_lepas_setengah_lalu_sisanya(klien, db, pt):
    aid = await _aset(klien, pt, "Mesin T10 U1")
    r = await klien.post(f"{URL}/{aid}/dispose", headers=pt["h"], json={
        "proceeds": 4 * JT, "date": "2026-03-31", "payment": "kas", "bank_account_id": BA, "buyer_name": "Bengkel B",
        "portion_pct": 50})
    assert r.status_code == 200, r.text
    assert await _jurnal(db, f"{aid}:lepas:1") == {("1-2900", 1_500_000, 0), ("1-1100", 4 * JT, 0),
                                                    ("6-9500", 500_000, 0), ("1-2100", 0, 6 * JT)}
    a = await db.fin_fixed_assets.find_one({"id": aid}, {"_id": 0})
    assert (a["status"], a["acquisition_cost"], a["accumulated_depreciation"], a["book_value"]) == (
        "active", 6 * JT, 1_500_000, 4_500_000)
    assert len(a["disposals"]) == 1 and a["disposals"][0]["portion_pct"] == 50 and a["disposals"][0]["gain_loss"] == -500_000
    assert a["estimate_changes"][-1]["sebab"] == "lepas_sebagian"
    kas = await db.cash_transactions.find({"ref_type": "fixed_asset_disposal", "ref_id": aid}, {"_id": 0}).to_list(5)
    assert len(kas) == 1 and kas[0]["amount"] == 4 * JT
    r = await klien.post(f"{URL}/run-depreciation", headers=pt["h"], json={"period": "2026-04", "asset_id": aid})
    assert r.json()["posted"] == 1 and r.json()["assets"][0]["amount"] == 500_000, r.text
    r = await klien.post(f"{URL}/{aid}/dispose", headers=pt["h"], json={"proceeds": 0, "date": "2026-04-30"})
    assert r.status_code == 200 and r.json()["status"] == "disposed", r.text
    assert await _jurnal(db, aid) == {("1-2900", 2 * JT, 0), ("6-9500", 4 * JT, 0), ("1-2100", 0, 6 * JT)}


async def test_G6C_T10_U2_porsi_tidak_sah_400(klien, db, pt):
    aid = await _aset(klien, pt, "Mesin T10 U2")
    for p in (0, -5, 120):
        r = await klien.post(f"{URL}/{aid}/dispose", headers=pt["h"], json={"proceeds": 0, "date": "2026-03-31",
                                                                            "portion_pct": p})
        assert r.status_code == 400, (p, r.text)
    r = await klien.post(f"{URL}/{aid}/dispose", headers=pt["h"], json={
        "proceeds": 1 * JT, "date": "2026-03-31", "payment": "piutang", "buyer_name": "PT Pembeli", "portion_pct": 30})
    assert r.status_code == 400, r.text
    a = await db.fin_fixed_assets.find_one({"id": aid}, {"_id": 0})
    assert a["status"] == "active" and a["acquisition_cost"] == 12 * JT
