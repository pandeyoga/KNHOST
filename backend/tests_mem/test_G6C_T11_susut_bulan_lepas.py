"""G6-C T11 (AT-2, 14-AT-16) — penyusutan s.d. bulan pelepasan dijalankan otomatis sebelum aset dilepas.

Rencana `docs/superpowers/plans/2026-11-29-g6-c-tagihan-mutasi-aset.md` Tugas 11. Pengaturan
`aset.susutkan_bulan_pelepasan` (bawaan ya = keputusan AT-2; lapisan PT). Menyala: HANYA bulan lepas itu sendiri
(periode harapan aset = periode tanggal lepas) disusutkan dulu lewat `run_depreciation` yang sama (idempoten, bertanggal
akhir periode, Posting Gagal), SESUDAH semua pemeriksaan pelepasan dan periodenya lolos — periode tertinggal SEBELUM bulan
lepas (putaran perbaikan 1, keputusan AT-2 + brief) / periode tertutup / bulan depan → 409 tanpa tulisan apa pun.
Mati: perilaku lama (bulan lepas tidak disusutkan).

Hitungan: Mesin 12.000.000, 12 bulan garis lurus (1.000.000/bulan), mulai Agustus 2026.
  U1: tersusut Agu–Sep (2.000.000), lepas 15 Okt tanpa hasil → Oktober disusutkan dulu → akumulasi 3.000.000 →
      Dr 1-2900 3.000.000 · Dr 6-9500 9.000.000 / Cr 1-2100 12.000.000.
  U2: sakelar mati → Dr 1-2900 2.000.000 · Dr 6-9500 10.000.000 / Cr 1-2100 12.000.000.
  U3: tersusut Agu saja, lepas 15 Okt → 409 "jalankan penyusutan bulan 2026-09 dulu" tanpa tulisan; sesudah September
      dijalankan (pemegang izin jalankan penyusutan), Lepas menyusutkan Oktober otomatis → akumulasi 3.000.000.
"""
import itertools

import pytest

from pembantu import AKTOR_UJI, buka_periode, buka_sumber_hutang, pt_uji, tutup_periode
from services import config_resolver as resolver

pytestmark = pytest.mark.anyio
URL = "/api/fixed-assets"
JT = 1_000_000
_n = itertools.count(1)


@pytest.fixture(scope="module")
async def pt(aplikasi, db, kepala_admin):
    from services import gl_mapping_service as glm
    eid = await pt_uji("G6CT11")
    await glm.set_mapping("aset.sumber_hutang", eid, "2-1900", "uji G6-C T11", AKTOR_UJI)
    await buka_sumber_hutang(eid)
    return {"id": eid, "h": {**kepala_admin, "X-Entity-Id": eid}}


async def _aset(klien, pt, bulan):
    r = await klien.post(URL, headers=pt["h"], json={
        "name": f"Mesin T11-{next(_n)}", "category": "Peralatan & Mesin", "acquisition_cost": 12 * JT,
        "acquisition_date": "2026-08-05", "useful_life_months": 12, "salvage_value": 0, "funding_source": "hutang",
        "entity_id": pt["id"]})
    assert r.status_code == 200, r.text
    aid = r.json()["id"]
    for p in bulan:
        r = await klien.post(f"{URL}/run-depreciation", headers=pt["h"], json={"period": p, "asset_id": aid})
        assert r.json()["posted"] == 1, r.text
    return aid


async def _jurnal(db, aid):
    je = await db.journal_entries.find_one({"source_type": "fixed_asset_disposal", "source_id": aid,
                                            "status": {"$ne": "void"}}, {"_id": 0})
    return {(ln["account_code"], round(ln["debit"], 2), round(ln["credit"], 2)) for ln in (je or {}).get("lines", [])}


async def _periode(db, aid):
    return sorted([e["period"] async for e in db.fin_depreciation_entries.find({"asset_id": aid}, {"_id": 0})])


def test_G6C_T11_U0_kunci_terdaftar():
    import config_registry as registry
    e = registry.require("aset.susutkan_bulan_pelepasan")
    assert (e["default"], e["type"], tuple(e["scopes"]), e["bertanggal"]) == (True, "bool", ("global", "entity"), False)


async def test_G6C_T11_U1_bulan_lepas_disusutkan_dulu(klien, db, pt):
    aid = await _aset(klien, pt, ["2026-08", "2026-09"])
    r = await klien.post(f"{URL}/{aid}/dispose", headers=pt["h"], json={"proceeds": 0, "date": "2026-10-15"})
    assert r.status_code == 200, r.text
    assert await _periode(db, aid) == ["2026-08", "2026-09", "2026-10"]
    assert await _jurnal(db, aid) == {("1-2900", 3 * JT, 0), ("6-9500", 9 * JT, 0), ("1-2100", 0, 12 * JT)}
    assert r.json()["disposal"]["susut_otomatis"] == ["2026-10"]


async def test_G6C_T11_U2_sakelar_mati_perilaku_lama(klien, db, pt):
    await resolver.set_value("aset.susutkan_bulan_pelepasan", False, scope_type="entity", scope_id=pt["id"],
                             actor="uji", reason="uji G6-C T11 mati")
    try:
        aid = await _aset(klien, pt, ["2026-08", "2026-09"])
        r = await klien.post(f"{URL}/{aid}/dispose", headers=pt["h"], json={"proceeds": 0, "date": "2026-10-15"})
        assert r.status_code == 200, r.text
    finally:
        await resolver.set_value("aset.susutkan_bulan_pelepasan", True, scope_type="entity", scope_id=pt["id"],
                                 actor="uji", reason="uji G6-C T11 nyala")
    assert await _periode(db, aid) == ["2026-08", "2026-09"]
    assert await _jurnal(db, aid) == {("1-2900", 2 * JT, 0), ("6-9500", 10 * JT, 0), ("1-2100", 0, 12 * JT)}


async def test_G6C_T11_U3_periode_tertinggal_409_tanpa_tulisan(klien, db, pt):
    aid = await _aset(klien, pt, ["2026-08"])
    n_je = await db.journal_entries.count_documents({})
    r = await klien.post(f"{URL}/{aid}/dispose", headers=pt["h"], json={"proceeds": 0, "date": "2026-10-15"})
    assert r.status_code == 409, r.text
    assert "jalankan penyusutan bulan 2026-09" in r.json()["detail"], r.text
    assert await _periode(db, aid) == ["2026-08"] and await db.journal_entries.count_documents({}) == n_je
    a = await db.fin_fixed_assets.find_one({"id": aid}, {"_id": 0})
    assert a["status"] == "active" and a["accumulated_depreciation"] == 1 * JT and "disposal_intent" not in a
    # tunggakan dijalankan lewat pintu penyusutan biasa; bulan lepas tetap otomatis
    r = await klien.post(f"{URL}/run-depreciation", headers=pt["h"], json={"period": "2026-09", "asset_id": aid})
    assert r.json()["posted"] == 1, r.text
    r = await klien.post(f"{URL}/{aid}/dispose", headers=pt["h"], json={"proceeds": 0, "date": "2026-10-15"})
    assert r.status_code == 200, r.text
    assert await _periode(db, aid) == ["2026-08", "2026-09", "2026-10"]
    assert r.json()["disposal"]["susut_otomatis"] == ["2026-10"]
    assert await _jurnal(db, aid) == {("1-2900", 3 * JT, 0), ("6-9500", 9 * JT, 0), ("1-2100", 0, 12 * JT)}


async def test_G6C_T11_U6_unit_produksi_tanpa_pemakaian_bulan_lepas_409(klien, db, pt):
    r = await klien.post(URL, headers=pt["h"], json={
        "name": f"Mesin T11-{next(_n)}", "category": "Peralatan & Mesin", "acquisition_cost": 12 * JT,
        "acquisition_date": "2026-08-05", "useful_life_months": 12, "salvage_value": 0, "funding_source": "hutang",
        "entity_id": pt["id"], "method": "units_of_production", "units_total": 1200, "unit_label": "jam"})
    aid = r.json()["id"]
    for p in ("2026-08", "2026-09"):
        assert (await klien.post(f"{URL}/{aid}/usage", headers=pt["h"],
                                 json={"period": p, "quantity": 100})).status_code == 200
        assert (await klien.post(f"{URL}/run-depreciation", headers=pt["h"],
                                 json={"period": p, "asset_id": aid})).json()["posted"] == 1
    r = await klien.post(f"{URL}/{aid}/dispose", headers=pt["h"], json={"proceeds": 0, "date": "2026-10-15"})
    assert r.status_code == 409 and "pemakaian jam" in r.json()["detail"] and "2026-10" in r.json()["detail"], r.text
    assert await _periode(db, aid) == ["2026-08", "2026-09"]


async def test_G6C_T11_U4_periode_tertutup_409_tanpa_tulisan(klien, db, pt):
    aid = await _aset(klien, pt, ["2026-08"])
    tutup = await tutup_periode(pt["id"], "2026-09")
    try:
        r = await klien.post(f"{URL}/{aid}/dispose", headers=pt["h"], json={"proceeds": 0, "date": "2026-10-15"})
        assert r.status_code == 409, r.text
    finally:
        await buka_periode(tutup["id"])
    assert await _periode(db, aid) == ["2026-08"]
    a = await db.fin_fixed_assets.find_one({"id": aid}, {"_id": 0})
    assert a["status"] == "active" and a["accumulated_depreciation"] == 1 * JT


async def test_G6C_T11_U5_tanggal_lepas_bulan_depan_409(klien, db, pt):
    from services.book_date import tanggal_buku
    from services import depreciation_methods as dm
    aid = await _aset(klien, pt, ["2026-08"])
    depan = dm.add_months(tanggal_buku()[:7], 1) + "-10"
    r = await klien.post(f"{URL}/{aid}/dispose", headers=pt["h"], json={"proceeds": 0, "date": depan})
    assert r.status_code == 409, r.text
    assert await _periode(db, aid) == ["2026-08"]
