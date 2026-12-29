"""G6-C T6 (AT-2, 14-AT-12; keputusan M22, O6-5 = N7-Q5) — aset tetap lahir dari baris tagihan biaya.

Rencana `docs/superpowers/plans/2026-11-29-g6-c-tagihan-mutasi-aset.md` Tugas 6. Baris tagihan biaya berjenis:
  * `aset` — akun debit = akun aset kelompok kategori (Pemetaan Akun `aset.akun.<kelompok>`); sesudah tagihan
    terposting, satu aset `active` lahir (sumber dana "tagihan", jurnal perolehan = jurnal tagihan, tanpa jurnal kedua);
  * `aset_dp` — akun debit = `aset.dalam_penyelesaian` (tanpa bawaan, H4: belum dipetakan → ditolak tanpa tulisan);
    menambah biaya aset dalam penyelesaian (status `in_progress`, tidak disusutkan).
Membatalkan tagihan yang asetnya sudah disusutkan ditolak; yang belum → aset `cancelled`. Sumber dana "Dibeli secara
hutang" di form aset ditutup (O6-5) kecuali PT menyalakan `aset.sumber_hutang_tanpa_tagihan`.

Hitungan (U1): baris aset Kendaraan Rp 12.000.000 + baris beban 6-4100 Rp 500.000 (≤ batas dua orang dinaikkan) →
jurnal tagihan Dr 1-2200 12.000.000, Dr 6-4100 500.000 / Cr 2-1120 12.500.000; aset biaya 12.000.000, tanggal
perolehan = tanggal tagihan 2026-11-10, masa 60 bulan (bawaan kategori) → penyusutan November 200.000.
"""
from types import SimpleNamespace

import pytest

from pembantu import AKTOR_UJI, pt_uji
from services import config_resolver as resolver

pytestmark = pytest.mark.anyio
TGL = "2026-11-10"


@pytest.fixture(scope="module")
async def pt(aplikasi, db, kepala_admin, klien):
    eid = await pt_uji("G6CT6")
    for k, v in (("tagihan_biaya.aktif", True), ("kontrol.tagihan_biaya.batas_nominal", 100_000_000)):
        await resolver.set_value(k, v, scope_type="entity", scope_id=eid, actor="uji", reason="uji G6-C T6")
    r = await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Dealer Mobil G6C T6"})
    assert r.status_code == 200, r.text
    return {"id": eid, "h": {**kepala_admin, "X-Entity-Id": eid}, "vid": r.json()["id"]}


def _isi(vid, lines, tgl=TGL):
    return {"vendor_id": vid, "bill_date": tgl, "tax_mode": "non_ppn", "lines": lines}


ASET = {"jenis": "aset", "description": "Mobil boks L300", "amount": 12_000_000, "category": "Kendaraan",
        "asset_name": "Mobil boks L300", "serial_number": "MHM-123"}
BEBAN = {"description": "Biaya balik nama", "expense_account_code": "6-4100", "amount": 500_000}


async def _tagihan_posting(klien, h, vid, lines):
    # PP-15 — mobil yang sama dicatat di beberapa uji: pertanyaan "mungkin sudah dicatat" dijawab tetap.
    r = await klien.post("/api/expense-bills", headers={**h, "X-Tetap-Catat": "1"}, json=_isi(vid, lines))
    assert r.status_code == 200, r.text
    bid = r.json()["id"]
    r = await klien.post(f"/api/vendor-bills/{bid}/submit", headers=h)
    assert r.status_code == 200 and r.json()["status"] == "posted", r.text
    return bid


def _baris(je):
    return {(ln["account_code"], round(ln["debit"], 2), round(ln["credit"], 2)) for ln in je["lines"]}


async def test_G6C_T6_U1_baris_aset_diposting_aset_lahir(klien, db, pt):
    bid = await _tagihan_posting(klien, pt["h"], pt["vid"], [ASET, BEBAN])
    je = await db.journal_entries.find_one({"source_type": "vendor_bill", "source_id": bid}, {"_id": 0})
    assert _baris(je) == {("1-2200", 12_000_000, 0), ("6-4100", 500_000, 0), ("2-1120", 0, 12_500_000)}
    aset = await db.fin_fixed_assets.find({"acquisition_bill.bill_id": bid}, {"_id": 0}).to_list(5)
    assert len(aset) == 1
    a = aset[0]
    assert (a["status"], a["funding_source"], a["acquisition_cost"], a["acquisition_date"], a["gl_account_asset"],
            a["category"], a["name"], a["serial_number"], a["gl_status"]) == (
        "active", "tagihan", 12_000_000, TGL, "1-2200", "Kendaraan", "Mobil boks L300", "MHM-123", "not_required")
    assert a["acquisition_bill"]["line_no"] == 1 and "FA-" in a["number"]
    assert await db.journal_entries.count_documents({"source_type": "fixed_asset_acquisition", "source_id": a["id"]}) == 0
    b = await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
    assert b["items"][0]["jenis_baris"] == "aset" and b["aset_ids"] == [a["id"]]
    # disusutkan seperti aset lain (jurnal tagihan terbit)
    r = await klien.post("/api/fixed-assets/run-depreciation", headers=pt["h"], json={"period": "2026-11",
                                                                                     "asset_id": a["id"]})
    assert r.status_code == 200 and r.json()["posted"] == 1, r.text
    assert r.json()["assets"][0]["amount"] == 200_000


async def test_G6C_T6_U2_ajukan_ulang_tidak_menggandakan(klien, db, pt):
    from services import fixed_asset_service as fa
    bid = await _tagihan_posting(klien, pt["h"], pt["vid"], [ASET])
    b = await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
    assert await fa.lahirkan_dari_tagihan(b, AKTOR_UJI) == b["aset_ids"]
    assert await db.fin_fixed_assets.count_documents({"acquisition_bill.bill_id": bid}) == 1


async def test_G6C_T6_U3_jurnal_tagihan_gagal_aset_tidak_disusutkan(klien, db, pt, paksa_jurnal_gagal):
    async with paksa_jurnal_gagal("sisip", entity_id=pt["id"], source_type="vendor_bill", kali=1):
        bid = await _tagihan_posting(klien, pt["h"], pt["vid"], [ASET])
    assert (await db.vendor_bills.find_one({"id": bid}))["gl_status"] == "failed"
    a = await db.fin_fixed_assets.find_one({"acquisition_bill.bill_id": bid}, {"_id": 0})
    r = await klien.post("/api/fixed-assets/run-depreciation", headers=pt["h"], json={"period": "2026-11",
                                                                                     "asset_id": a["id"]})
    assert r.status_code == 200 and r.json()["posted"] == 0, r.text
    assert "belum berjurnal" in r.json()["skipped_assets"][0]["reason"]


async def test_G6C_T6_U4_baris_adp_tanpa_pemetaan_409_tanpa_tulisan(klien, db, pt):
    n = await db.vendor_bills.count_documents({})
    r = await klien.post("/api/expense-bills", headers=pt["h"], json=_isi(pt["vid"], [
        {"jenis": "aset_dp", "description": "Gudang baru tahap 1", "amount": 30_000_000, "category": "Bangunan",
         "asset_name": "Gudang Soreang"}]))
    assert r.status_code == 409 and "Pemetaan Akun" in r.json()["detail"], r.text
    assert await db.vendor_bills.count_documents({}) == n
    # kategori tidak dikenal → 400
    r = await klien.post("/api/expense-bills", headers=pt["h"], json=_isi(pt["vid"], [{**ASET, "category": "Kapal"}]))
    assert r.status_code == 400, r.text


async def test_G6C_T6_U5_batal_tagihan_aset_sudah_disusutkan_409(klien, db, pt):
    bid = await _tagihan_posting(klien, pt["h"], pt["vid"], [ASET])
    a = await db.fin_fixed_assets.find_one({"acquisition_bill.bill_id": bid}, {"_id": 0})
    r = await klien.post("/api/fixed-assets/run-depreciation", headers=pt["h"], json={"period": "2026-11",
                                                                                     "asset_id": a["id"]})
    assert r.json()["posted"] == 1, r.text
    r = await klien.post(f"/api/vendor-bills/{bid}/cancel", headers=pt["h"], json={"notes": "salah dealer mobil"})
    assert r.status_code == 409 and "disusutkan" in r.json()["detail"], r.text
    assert (await db.vendor_bills.find_one({"id": bid}))["status"] == "posted"
    assert await db.journal_entries.count_documents({"source_type": "vendor_bill_reversal", "source_id": bid}) == 0


async def test_G6C_T6_U6_sumber_hutang_ditutup(klien, db, pt):
    from services import gl_mapping_service as glm
    await glm.set_mapping("aset.sumber_hutang", pt["id"], "2-1900", "uji G6-C T6", AKTOR_UJI)
    r = await klien.get("/api/fixed-assets/meta", headers=pt["h"], params={"entity_id": pt["id"]})
    hutang = {x["value"]: x for x in r.json()["funding_sources"]}["hutang"]
    assert hutang["available"] is False and "tagihan biaya" in hutang["reason"], hutang
    n = await db.fin_fixed_assets.count_documents({})
    r = await klien.post("/api/fixed-assets", headers=pt["h"], json={
        "name": "Mesin kredit", "category": "Peralatan & Mesin", "acquisition_cost": 5_000_000,
        "acquisition_date": TGL, "useful_life_months": 48, "funding_source": "hutang", "entity_id": pt["id"]})
    assert r.status_code == 409 and "tagihan biaya" in r.json()["detail"], r.text
    assert await db.fin_fixed_assets.count_documents({}) == n
    await resolver.set_value("aset.sumber_hutang_tanpa_tagihan", True, scope_type="entity", scope_id=pt["id"],
                             actor="uji", reason="uji G6-C T6 buka")
    r = await klien.post("/api/fixed-assets", headers=pt["h"], json={
        "name": "Mesin kredit", "category": "Peralatan & Mesin", "acquisition_cost": 5_000_000,
        "acquisition_date": TGL, "useful_life_months": 48, "funding_source": "hutang", "entity_id": pt["id"]})
    assert r.status_code == 200, r.text


async def test_G6C_T6_U7_batal_tagihan_aset_batal(klien, db, pt):
    bid = await _tagihan_posting(klien, pt["h"], pt["vid"], [ASET])
    aid = (await db.fin_fixed_assets.find_one({"acquisition_bill.bill_id": bid}, {"_id": 0}))["id"]
    sebelum = (await klien.get("/api/fixed-assets/summary", headers=pt["h"])).json()
    r = await klien.post(f"/api/vendor-bills/{bid}/cancel", headers=pt["h"], json={"notes": "dealer batal kirim"})
    assert r.status_code == 200 and r.json()["status"] == "cancelled", r.text
    a = await db.fin_fixed_assets.find_one({"id": aid}, {"_id": 0})
    assert a["status"] == "cancelled"
    sesudah = (await klien.get("/api/fixed-assets/summary", headers=pt["h"])).json()
    assert round(sebelum["gross_cost"] - sesudah["gross_cost"], 2) == 12_000_000


async def test_G6C_T6_U8_baris_adp_terpetakan_menambah_adp(klien, db, pt):
    from services import gl_mapping_service as glm
    from services import gl_service as gl
    await gl.create_account(SimpleNamespace(code="1-2950", name="Aset Dalam Penyelesaian", type="asset",
                                            parent_code="1-2000", is_postable=True, description="", currency="IDR"),
                            entity_id=pt["id"])
    await glm.set_mapping("aset.dalam_penyelesaian", pt["id"], "1-2950", "uji G6-C T6 ADP", AKTOR_UJI)
    bid = await _tagihan_posting(klien, pt["h"], pt["vid"], [
        {"jenis": "aset_dp", "description": "Gudang tahap 1", "amount": 30_000_000, "category": "Bangunan",
         "asset_name": "Gudang Soreang"}])
    je = await db.journal_entries.find_one({"source_type": "vendor_bill", "source_id": bid}, {"_id": 0})
    assert _baris(je) == {("1-2950", 30_000_000, 0), ("2-1120", 0, 30_000_000)}
    adp = await db.fin_fixed_assets.find_one({"adp_contributions.bill_id": bid}, {"_id": 0})
    assert (adp["status"], adp["acquisition_cost"], adp["funding_source"], adp["funding_account"]) == (
        "in_progress", 30_000_000, "aset_dalam_penyelesaian", "1-2950")
    bid2 = await _tagihan_posting(klien, pt["h"], pt["vid"], [
        {"jenis": "aset_dp", "description": "Gudang tahap 2", "amount": 20_000_000, "adp_id": adp["id"]}])
    adp = await db.fin_fixed_assets.find_one({"id": adp["id"]}, {"_id": 0})
    assert adp["acquisition_cost"] == 50_000_000 and [c["bill_id"] for c in adp["adp_contributions"]] == [bid, bid2]
    s = (await klien.get("/api/fixed-assets/summary", headers=pt["h"])).json()
    assert s["in_progress"] >= 1 and s["in_progress_cost"] >= 50_000_000


async def test_G6C_T6_U9_meta_opsi_aset(klien, db, pt):
    """Isian form tagihan biaya memuat kategori aset PT, ADP yang masih berjalan, dan status pemetaan akun ADP."""
    m = (await klien.get("/api/expense-bills/meta", headers=pt["h"])).json()
    assert {"Kendaraan", "Bangunan"} <= {k["name"] for k in m["kategori_aset"]}
    assert m["adp_siap"] is True   # dipetakan di U8
    assert all(set(a) == {"id", "number", "name"} for a in m["adp"]) and isinstance(m["lokasi"], list)
