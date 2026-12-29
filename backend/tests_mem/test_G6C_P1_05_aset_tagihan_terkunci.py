"""G6-C putaran perbaikan 1, butir 5 (Important T6).

U1 — aset yang lahir dari baris tagihan biaya terkunci dari perubahan biaya, akun aset, dan tanggal perolehan (setara
FN-12): jurnal perolehannya = jurnal tagihan (Dr akun aset sebesar baris), jadi kuncinya membaca jurnal tagihan itu.
Diangkat dari probe peninjau `probe-c1` D: PATCH {acquisition_cost 15 jt, gl_account_asset 1-2400} → dulu 200, register
15 jt di 1-2400 sementara jurnal tagihan tetap Dr 1-2200 12 jt.

U2 — kait melahirkan aset yang gagal sesudah tagihan terposting tercatat di tagihan (`aset_status: failed` + linimasa),
tampil di Posting Gagal (`vendor_bill_aset`), dan diulang dari sana (`lahirkan_dari_tagihan` idempoten).
"""
import pytest

from pembantu import pt_uji
from services import config_resolver as resolver

pytestmark = pytest.mark.anyio
TGL = "2026-11-10"
PG = "/api/finance/posting-failures"
JENIS = "vendor_bill_aset"
ASET = {"jenis": "aset", "description": "Mobil boks", "amount": 12_000_000, "category": "Kendaraan",
        "asset_name": "Mobil boks P5"}


@pytest.fixture(scope="module")
async def pt(aplikasi, db, kepala_admin, klien):
    eid = await pt_uji("G6CP105")
    for k, v in (("tagihan_biaya.aktif", True), ("kontrol.tagihan_biaya.batas_nominal", 100_000_000)):
        await resolver.set_value(k, v, scope_type="entity", scope_id=eid, actor="uji", reason="uji G6-C P5")
    r = await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Dealer Mobil G6C P5"})
    assert r.status_code == 200, r.text
    return {"id": eid, "h": {**kepala_admin, "X-Entity-Id": eid}, "vid": r.json()["id"]}


async def _tagihan_posting(klien, pt):
    # PP-15 — mobil yang sama dicatat di beberapa uji: pertanyaan "mungkin sudah dicatat" dijawab tetap.
    r = await klien.post("/api/expense-bills", headers={**pt["h"], "X-Tetap-Catat": "1"}, json={
        "vendor_id": pt["vid"], "bill_date": TGL, "tax_mode": "non_ppn", "lines": [ASET]})
    assert r.status_code == 200, r.text
    bid = r.json()["id"]
    r = await klien.post(f"/api/vendor-bills/{bid}/submit", headers=pt["h"])
    assert r.status_code == 200 and r.json()["status"] == "posted", r.text
    return bid


async def test_G6C_P1_05_U1_aset_dari_tagihan_terkunci(klien, db, pt):
    bid = await _tagihan_posting(klien, pt)
    a = await db.fin_fixed_assets.find_one({"acquisition_bill.bill_id": bid}, {"_id": 0})
    assert (a["acquisition_cost"], a["gl_account_asset"], a["acquisition_date"]) == (12_000_000, "1-2200", TGL)
    for ubah in ({"acquisition_cost": 15_000_000}, {"gl_account_asset": "1-2400"}, {"acquisition_date": "2026-11-01"},
                 {"acquisition_cost": 15_000_000, "gl_account_asset": "1-2400"}):
        r = await klien.patch(f"/api/fixed-assets/{a['id']}", headers=pt["h"], json=ubah)
        assert r.status_code in (400, 409), (ubah, r.text)
        assert "tagihan" in r.json()["detail"], r.text
    a2 = await db.fin_fixed_assets.find_one({"id": a["id"]}, {"_id": 0})
    assert (a2["acquisition_cost"], a2["gl_account_asset"], a2["acquisition_date"]) == (12_000_000, "1-2200", TGL)
    # keterangan tetap bebas; nilai sama dengan yang tersimpan bukan perubahan
    r = await klien.patch(f"/api/fixed-assets/{a['id']}", headers=pt["h"], json={
        "name": "Mobil boks P5 (biru)", "acquisition_cost": 12_000_000})
    assert r.status_code == 200 and r.json()["name"] == "Mobil boks P5 (biru)", r.text


async def test_G6C_P1_05_U2_kait_aset_gagal_masuk_posting_gagal(klien, db, pt, monkeypatch):
    from services import fixed_asset_service as fa
    asli = fa.lahirkan_dari_tagihan

    async def gagal(bill, actor):
        raise RuntimeError("uji: register aset sedang tidak bisa ditulis")
    monkeypatch.setattr(fa, "lahirkan_dari_tagihan", gagal)
    bid = await _tagihan_posting(klien, pt)
    assert await db.fin_fixed_assets.count_documents({"acquisition_bill.bill_id": bid}) == 0
    b = await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
    assert b["aset_status"] == "failed" and "register aset" in b["aset_error"], b.get("aset_status")
    assert b["timeline"][-1]["event"] == "asset_failed" and "Posting Gagal" in b["timeline"][-1]["note"]
    r = await klien.get(PG, headers=pt["h"], params={"kind": JENIS})
    assert r.status_code == 200, r.text
    baris = [x for x in r.json()["items"] if x["id"] == bid]
    assert baris and baris[0]["amount"] == 12_000_000 and "register aset" in baris[0]["error"], r.json()
    # masih gagal → 409, tetap di panel
    r = await klien.post(f"{PG}/{JENIS}/{bid}/retry", headers=pt["h"])
    assert r.status_code == 409 and "Posting masih gagal" in r.json()["detail"], r.text
    monkeypatch.setattr(fa, "lahirkan_dari_tagihan", asli)
    r = await klien.post(f"{PG}/{JENIS}/{bid}/retry", headers=pt["h"])
    assert r.status_code == 200, r.text
    aset = await db.fin_fixed_assets.find({"acquisition_bill.bill_id": bid}, {"_id": 0}).to_list(5)
    assert len(aset) == 1 and aset[0]["acquisition_cost"] == 12_000_000
    b = await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
    assert b["aset_status"] == "done" and b["aset_ids"] == [aset[0]["id"]] and not b.get("aset_error")
    r = await klien.get(PG, headers=pt["h"], params={"kind": JENIS})
    assert not [x for x in r.json()["items"] if x["id"] == bid]
    # ulang lagi → tidak ada lagi yang gagal (404); aset tidak berganda
    r = await klien.post(f"{PG}/{JENIS}/{bid}/retry", headers=pt["h"])
    assert r.status_code == 404, r.text
    assert await db.fin_fixed_assets.count_documents({"acquisition_bill.bill_id": bid}) == 1


async def test_G6C_P1_05_U3_tagihan_tanpa_baris_aset_tanpa_tanda(klien, db, pt):
    r = await klien.post("/api/expense-bills", headers=pt["h"], json={
        "vendor_id": pt["vid"], "bill_date": TGL, "tax_mode": "non_ppn",
        "lines": [{"description": "Sewa", "expense_account_code": "6-4100", "amount": 1_000_000}]})
    bid = r.json()["id"]
    r = await klien.post(f"/api/vendor-bills/{bid}/submit", headers=pt["h"])
    assert r.status_code == 200, r.text
    assert "aset_status" not in await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
