"""G6-C T7 (AT-2, 14-AT-12) — aset dalam penyelesaian (ADP) diselesaikan menjadi aset.

Rencana `docs/superpowers/plans/2026-11-29-g6-c-tagihan-mutasi-aset.md` Tugas 7. `POST /api/fixed-assets/{id}/selesaikan`
(izin `fixed_asset.update`): PERIKSA (status ADP, biaya > 0, tanggal ≥ kontribusi terakhir, akun aset kelompok, periode,
baris jurnal) → aset `active` bertanggal perolehan = tanggal selesai → jurnal perolehan Dr aset kelompok / Cr ADP lewat
pintu tahan-gagal (`post_acquisition_gl`, akun ADP dipakai apa adanya).

Hitungan: dua tagihan baris ADP Bangunan Rp 30.000.000 (2026-11-05) + Rp 20.000.000 (2026-11-10) → ADP 50.000.000.
Selesai 2026-11-20 → Dr 1-2400 50.000.000 / Cr 1-2950 50.000.000; masa 60 bulan (bawaan kategori), bulan perolehan
penuh → penyusutan November 50.000.000 / 60 = 833.333,33.
"""
from types import SimpleNamespace

import pytest

from pembantu import AKTOR_UJI, buka_periode, pt_uji, tutup_periode
from services import config_resolver as resolver

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module")
async def pt(aplikasi, db, kepala_admin, klien):
    from services import gl_mapping_service as glm
    from services import gl_service as gl
    eid = await pt_uji("G6CT7")
    for k, v in (("tagihan_biaya.aktif", True), ("kontrol.tagihan_biaya.batas_nominal", 100_000_000)):
        await resolver.set_value(k, v, scope_type="entity", scope_id=eid, actor="uji", reason="uji G6-C T7")
    await gl.create_account(SimpleNamespace(code="1-2950", name="Aset Dalam Penyelesaian", type="asset",
                                            parent_code="1-2000", is_postable=True, description="", currency="IDR"),
                            entity_id=eid)
    await glm.set_mapping("aset.dalam_penyelesaian", eid, "1-2950", "uji G6-C T7", AKTOR_UJI)
    r = await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Kontraktor G6C T7"})
    assert r.status_code == 200, r.text
    return {"id": eid, "h": {**kepala_admin, "X-Entity-Id": eid}, "vid": r.json()["id"]}


async def _tagihan(klien, pt, baris, tgl):
    # PP-15 — vendor dan nilai yang sama dipakai beberapa uji: pertanyaan "mungkin sudah dicatat" dijawab tetap.
    r = await klien.post("/api/expense-bills", headers={**pt["h"], "X-Tetap-Catat": "1"}, json={
        "vendor_id": pt["vid"], "bill_date": tgl, "tax_mode": "non_ppn", "lines": [baris]})
    assert r.status_code == 200, r.text
    r = await klien.post(f"/api/vendor-bills/{r.json()['id']}/submit", headers=pt["h"])
    assert r.status_code == 200 and r.json()["status"] == "posted", r.text
    return r.json()


async def _adp(klien, db, pt, nama):
    b1 = await _tagihan(klien, pt, {"jenis": "aset_dp", "description": f"{nama} tahap 1", "amount": 30_000_000,
                                    "category": "Bangunan", "asset_name": nama}, "2026-11-05")
    aid = b1["aset_ids"][0]
    await _tagihan(klien, pt, {"jenis": "aset_dp", "description": f"{nama} tahap 2", "amount": 20_000_000,
                               "adp_id": aid}, "2026-11-10")
    return aid


def _baris(je):
    return {(ln["account_code"], round(ln["debit"], 2), round(ln["credit"], 2)) for ln in je["lines"]}


async def test_G6C_T7_U1_selesai_jurnal_dan_disusutkan(klien, db, pt):
    aid = await _adp(klien, db, pt, "Gudang Soreang")
    r = await klien.post("/api/fixed-assets/run-depreciation", headers=pt["h"], json={"period": "2026-11",
                                                                                     "asset_id": aid})
    assert r.status_code == 200 and r.json()["posted"] == 0, r.text   # ADP belum disusutkan
    r = await klien.post(f"/api/fixed-assets/{aid}/selesaikan", headers=pt["h"], json={"date": "2026-11-20"})
    assert r.status_code == 200, r.text
    a = await db.fin_fixed_assets.find_one({"id": aid}, {"_id": 0})
    assert (a["status"], a["acquisition_date"], a["acquisition_cost"], a["gl_status"], a["gl_account_asset"]) == (
        "active", "2026-11-20", 50_000_000, "posted", "1-2400")
    je = await db.journal_entries.find_one({"source_type": "fixed_asset_acquisition", "source_id": aid}, {"_id": 0})
    assert _baris(je) == {("1-2400", 50_000_000, 0), ("1-2950", 0, 50_000_000)} and je["date"][:10] == "2026-11-20"
    r = await klien.post("/api/fixed-assets/run-depreciation", headers=pt["h"], json={"period": "2026-11",
                                                                                     "asset_id": aid})
    assert r.json()["posted"] == 1 and r.json()["assets"][0]["amount"] == 833_333.33, r.text
    # selesai dua kali → 409
    r = await klien.post(f"/api/fixed-assets/{aid}/selesaikan", headers=pt["h"], json={"date": "2026-11-21"})
    assert r.status_code == 409, r.text


async def test_G6C_T7_U2_periode_tertutup_409_tanpa_perubahan(klien, db, pt):
    aid = await _adp(klien, db, pt, "Gudang Banjaran")
    tutup = await tutup_periode(pt["id"], "2026-12")
    try:
        r = await klien.post(f"/api/fixed-assets/{aid}/selesaikan", headers=pt["h"], json={"date": "2026-12-03"})
        assert r.status_code == 409, r.text
    finally:
        await buka_periode(tutup["id"])
    a = await db.fin_fixed_assets.find_one({"id": aid}, {"_id": 0})
    assert a["status"] == "in_progress"
    assert await db.journal_entries.count_documents({"source_type": "fixed_asset_acquisition", "source_id": aid}) == 0


async def test_G6C_T7_U3_tanggal_sebelum_biaya_terakhir_400(klien, db, pt):
    aid = await _adp(klien, db, pt, "Gudang Cimahi")
    r = await klien.post(f"/api/fixed-assets/{aid}/selesaikan", headers=pt["h"], json={"date": "2026-11-07"})
    assert r.status_code == 400 and "2026-11-10" in r.json()["detail"], r.text


async def test_G6C_T7_U4_adp_tidak_bisa_dilepas_atau_dipindah(klien, db, pt):
    aid = await _adp(klien, db, pt, "Gudang Garut")
    r = await klien.post(f"/api/fixed-assets/{aid}/dispose", headers=pt["h"], json={"proceeds": 0})
    assert r.status_code == 409 and "penyelesaian" in r.json()["detail"], r.text


async def test_G6C_T7_U5_izin(klien, db, pt, akun, sesi, peran_tanpa_acuan, peran_manajer_kosong):
    aid = await _adp(klien, db, pt, "Gudang Tasik")
    kosong = await sesi(await akun(await peran_manajer_kosong(), entitas=(pt["id"],)), entitas=pt["id"])
    r = await klien.post(f"/api/fixed-assets/{aid}/selesaikan", headers=kosong, json={"date": "2026-11-20"})
    assert r.status_code == 403, r.text
    rid = await peran_tanpa_acuan({"fixed_asset": ["view", "update"]}, label="G6C T7 aset")
    h = await sesi(await akun(rid, entitas=(pt["id"],)), entitas=pt["id"])
    r = await klien.post(f"/api/fixed-assets/{aid}/selesaikan", headers=h, json={"date": "2026-11-20"})
    assert r.status_code == 200, r.text
