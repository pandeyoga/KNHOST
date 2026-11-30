"""G6-C putaran perbaikan 1, butir 7 (Important T9).

U1 — pelunasan piutang pelepasan aset (kas ber-`ref_type="fixed_asset_disposal_receipt"`, jurnal `cash_transaction`
Dr kas / Cr piutang pelepasan) masuk arus kas INVESTASI (RP-06, PSAK 2: penerimaan dari penjualan aset tetap = investasi,
termasuk yang diterima belakangan) — dulu jatuh ke OPERASI lewat akun lawan 1-1xxx.
U2 — (uji U7 brief) kas pelepasan dan kas pelunasannya bisa dibuatkan bukti kas masuk (BKM) dengan label jenisnya.
U3 — bawaan cara terima mengikuti brief: hasil > 0 tanpa `payment` = `kas` (rekening tetap wajib).

Hitungan: Mesin 10 jt / 25 bulan, disusutkan Jan–Okt (akumulasi 4 jt). Dijual 31 Okt 7 jt secara piutang
(Dr 1-2900 4 jt · Dr 1-1295 7 jt / Cr 1-2100 10 jt · Cr 4-9100 1 jt, tanpa kas). Pelunasan 5 Nov 3 jt ke BCA →
arus kas November: investasi +3.000.000 (baris 1-1295), operasi tanpa 1-1295.
"""
import itertools
from types import SimpleNamespace

import pytest

from pembantu import AKTOR_UJI, buka_sumber_hutang, pt_uji

pytestmark = pytest.mark.anyio
BA = "ba_g6c_p107"
URL = "/api/fixed-assets"
JT = 1_000_000
_n = itertools.count(1)


@pytest.fixture(scope="module")
async def pt(aplikasi, db, kepala_admin):
    from services import gl_mapping_service as glm
    from services import gl_service as gl
    eid = await pt_uji("G6CP107")
    await glm.set_mapping("aset.sumber_hutang", eid, "2-1900", "uji G6-C P7", AKTOR_UJI)
    await buka_sumber_hutang(eid)
    await db.bank_accounts.insert_one({"id": BA, "name": "BCA P7", "account_type": "bank", "cash_type": "bank",
                                       "bank_name": "BCA", "entity_id": eid, "is_active": True, "status": "active",
                                       "opening_balance": 0})
    await gl.create_account(SimpleNamespace(code="1-1295", name="Piutang Pelepasan Aset", type="asset",
                                            parent_code="1-1000", is_postable=True, description="", currency="IDR"),
                            entity_id=eid)
    await glm.set_mapping("aset.piutang_pelepasan", eid, "1-1295", "uji G6-C P7", AKTOR_UJI)
    return {"id": eid, "h": {**kepala_admin, "X-Entity-Id": eid}}


async def _aset_tersusut(klien, pt, bulan=10):
    r = await klien.post(URL, headers=pt["h"], json={
        "name": f"Mesin P7-{next(_n)}", "category": "Peralatan & Mesin", "acquisition_cost": 10 * JT,
        "acquisition_date": "2026-01-05", "useful_life_months": 25, "salvage_value": 0, "funding_source": "hutang",
        "entity_id": pt["id"]})
    assert r.status_code == 200, r.text
    aid = r.json()["id"]
    for m in range(1, bulan + 1):
        r = await klien.post(f"{URL}/run-depreciation", headers=pt["h"], json={"period": f"2026-{m:02d}",
                                                                               "asset_id": aid})
        assert r.json()["posted"] == 1, r.text
    return aid


async def _jual_piutang_lalu_lunas(klien, db, pt):
    aid = await _aset_tersusut(klien, pt)
    r = await klien.post(f"{URL}/{aid}/dispose", headers=pt["h"], json={
        "proceeds": 7 * JT, "date": "2026-10-31", "payment": "piutang", "buyer_name": "PT Pembeli Mesin"})
    assert r.status_code == 200, r.text
    r = await klien.post(f"{URL}/{aid}/disposal/terima", headers=pt["h"],
                         json={"amount": 3 * JT, "bank_account_id": BA, "date": "2026-11-05"})
    assert r.status_code == 200, r.text
    kas = await db.cash_transactions.find_one({"ref_type": "fixed_asset_disposal_receipt", "ref_id": aid}, {"_id": 0})
    return aid, kas


async def test_G6C_P1_07_U1_pelunasan_piutang_pelepasan_arus_investasi(klien, db, pt):
    from services import cash_flow_service as cf
    await _jual_piutang_lalu_lunas(klien, db, pt)
    r = await cf.cash_flow_statement("2026-11-01", "2026-11-30", {"entity_id": pt["id"]})
    inv = {ln["code"]: ln["amount"] for ln in r["investing"]["lines"]}
    ops = {ln["code"]: ln["amount"] for ln in r["operating"]["working_capital"]}
    assert inv.get("1-1295") == 3 * JT and r["investing"]["total"] == 3 * JT, r["investing"]
    assert "1-1295" not in ops and r["reconciled"] is True, r["operating"]
    # Oktober (penjualan secara piutang, tanpa kas) tidak menghasilkan arus investasi dari pelepasan ini
    r = await cf.cash_flow_statement("2026-10-01", "2026-10-31", {"entity_id": pt["id"]})
    assert r["investing"]["total"] == 0, r["investing"]


async def test_G6C_P1_07_U2_kas_pelepasan_dan_pelunasan_bisa_dibukti_kas(klien, db, pt):
    aid = await _aset_tersusut(klien, pt, bulan=2)
    r = await klien.post(f"{URL}/{aid}/dispose", headers=pt["h"], json={
        "proceeds": 5 * JT, "date": "2026-02-28", "payment": "kas", "bank_account_id": BA, "buyer_name": "Toko A"})
    assert r.status_code == 200, r.text
    kas_jual = await db.cash_transactions.find_one({"ref_type": "fixed_asset_disposal", "ref_id": aid}, {"_id": 0})
    _, kas_lunas = await _jual_piutang_lalu_lunas(klien, db, pt)
    for kas, label in ((kas_jual, "pelepasan aset tetap"), (kas_lunas, "pelunasan pelepasan aset")):
        r = await klien.post("/api/bukti-kas", headers=pt["h"], json={"cash_ids": [kas["id"]]})
        assert r.status_code == 200, r.text
        b = r.json()
        assert b["judul"] == "Bukti Kas Masuk" and "BKM-" in b["number"], b
        assert b["items"][0]["ref_label"] == label and b["items"][0]["amount"] == kas["amount"], b["items"]


async def test_G6C_P1_07_U3_bawaan_cara_terima_kas(klien, db, pt):
    aid = await _aset_tersusut(klien, pt, bulan=1)
    r = await klien.post(f"{URL}/{aid}/dispose", headers=pt["h"], json={
        "proceeds": 2 * JT, "date": "2026-01-31", "bank_account_id": BA, "buyer_name": "Toko B"})
    assert r.status_code == 200, r.text
    assert r.json()["disposal"]["payment"] == "kas" and r.json()["disposal"]["cash_txn_id"]
    # tanpa rekening tetap ditolak tanpa tulisan
    aid = await _aset_tersusut(klien, pt, bulan=1)
    r = await klien.post(f"{URL}/{aid}/dispose", headers=pt["h"], json={
        "proceeds": 2 * JT, "date": "2026-01-31", "buyer_name": "Toko B"})
    assert r.status_code == 400 and "rekening" in r.json()["detail"].lower(), r.text
    assert (await db.fin_fixed_assets.find_one({"id": aid}, {"_id": 0}))["status"] == "active"
