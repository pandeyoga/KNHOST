"""G3-B T7 — lingkup lokasi di Pusat Pengaturan: global → PT → lokasi (rencana
`docs/superpowers/plans/2026-11-29-g3-b-bertanggal-lokasi.md`; keputusan M13 (c); audit 29 Nov 10-NL-02).

Nilai lokasi milik PASANGAN (PT, lokasi kerja `warehouse_sites`): lokasi dipakai bersama beberapa PT, jadi nilai
"Soreang" PT KSC tidak mengubah PT Kanda di Soreang. `scope_id` = "<PT>|<lokasi>"; konteks baca `{entity_id,
location_id}`. Mekanisme diuji dengan kunci contoh `kas.opname_kas_besar_hari` yang DIBERI lapisan lokasi di dalam uji
(monkeypatch, dipulihkan); kunci nyata pertama ada di T8.

Fixture: lokasi `site_g3b_t7` disisipkan langsung. Alur (API): `PUT /api/config/values`, `POST /api/config/values/clear`,
`GET /api/config/effective?scope=location`, `GET /api/config/layers`, `GET /api/config/history`.

Hitungan: grup 10 hari, PT KSC 7 hari, KSC di lokasi uji 3 hari →
  (KSC, lokasi) 3 · KSC tanpa lokasi 7 · (Kanda, lokasi yang sama) 10 · lokasi tanpa PT 10.
"""
from __future__ import annotations

import pytest

import config_registry as registry
from services import config_resolver as resolver

pytestmark = pytest.mark.anyio

KSC, KANDA = "ent_ksc", "ent_kanda"
KUNCI = "kas.opname_kas_besar_hari"
SITE = "site_g3b_t7"
SID = f"{KSC}|{SITE}"


@pytest.fixture
def berlokasi(monkeypatch):
    monkeypatch.setitem(registry.require(KUNCI), "scopes", ["global", "entity", "location"])


@pytest.fixture(scope="module")
async def lokasi(db):
    await db.warehouse_sites.insert_one({"id": SITE, "name": "Soreang Uji", "city": "Bandung"})
    return SITE


def _isi(value, scope_type, scope_id, reason="uji G3-B lokasi"):
    return {"items": [{"key": KUNCI, "value": value, "scope_type": scope_type, "scope_id": scope_id,
                       "reason": reason}]}


async def _bersihkan(db) -> None:
    await db.config_values.delete_many({"key": KUNCI})


def test_G3B_T7_U0_registry_lapisan_lokasi():
    assert registry.SCOPE_LEVELS[:3] == ["global", "entity", "location"]
    assert resolver.LAYER_ORDER.index("entity") < resolver.LAYER_ORDER.index("location") \
        < resolver.LAYER_ORDER.index("customer")
    assert resolver.LAYER_LABEL["location"] == "Khusus lokasi"
    assert resolver.lokasi_scope_id(KSC, SITE) == SID and resolver.urai_lokasi(SID) == (KSC, SITE)
    with pytest.raises(ValueError, match="lokasi"):
        registry.E("g3b.lokasi_tanpa_pt", group="bank-kasus", section="opname-kas", label="Uji lokasi", help="Uji.",
                   impact="Uji.", type="int", default=1, min=1, max=2, unit="hari", consumers=("x.py:y",),
                   permission=("settings", "manage"), scopes=("global", "location"), bertanggal=False)
    assert registry.get("g3b.lokasi_tanpa_pt") is None


async def test_G3B_T7_U1_lokasi_menimpa_pt_menimpa_grup(aplikasi, db, berlokasi, lokasi):
    await _bersihkan(db)
    try:
        await resolver.set_value(KUNCI, 10, reason="uji")
        await resolver.set_value(KUNCI, 7, scope_type="entity", scope_id=KSC, reason="uji")
        await resolver.set_value(KUNCI, 3, scope_type="location", scope_id=SID, reason="uji")
        res = await resolver.resolve(KUNCI, {"entity_id": KSC, "location_id": SITE})
        assert (res["value"], res["source_layer"], res["source_label"]) == (3, "location", "Khusus lokasi")
        assert (await resolver.resolve(KUNCI, {"entity_id": KSC}))["value"] == 7
        assert (await resolver.resolve(KUNCI, {"entity_id": KANDA, "location_id": SITE}))["value"] == 10
        assert (await resolver.resolve(KUNCI, {"location_id": SITE}))["value"] == 10
        assert await resolver.nilai_pada(KUNCI, {"entity_id": KSC, "location_id": SITE}) == 3
        # tulis lokasi tanpa pasangan PT|lokasi → ditolak
        with pytest.raises(resolver.ConfigWriteError, match="lokasi"):
            await resolver.set_value(KUNCI, 2, scope_type="location", scope_id=SITE, reason="uji")
    finally:
        await _bersihkan(db)


async def test_G3B_T7_U2_tulis_lewat_api_dan_penjaga(klien, kepala_admin, db, berlokasi, lokasi, akun, sesi,
                                                     peran_tanpa_acuan):
    await _bersihkan(db)
    try:
        r = await klien.put("/api/config/values", headers=kepala_admin, json=_isi(3, "location", SID))
        assert r.status_code == 200, r.text
        r = await klien.put("/api/config/values", headers=kepala_admin,
                            json=_isi(3, "location", f"{KSC}|site_tidak_ada"))
        assert r.status_code == 404, r.text
        r = await klien.put("/api/config/values", headers=kepala_admin, json=_isi(3, "location", SITE))
        assert r.status_code == 400, r.text
        # kunci yang pembacanya tidak membedakan lokasi → 400 "tidak bisa dibedakan per lokasi"
        r = await klien.put("/api/config/values", headers=kepala_admin, json={"items": [{
            "key": "ar.aging_buckets", "value": [30, 60, 90], "scope_type": "location", "scope_id": SID,
            "reason": "uji"}]})
        assert r.status_code == 400 and "per lokasi" in r.text, r.text
        # pengubah yang hanya ditugaskan di PT KSC tidak boleh menulis nilai lokasi untuk PT Kanda
        rid = await peran_tanpa_acuan({"settings": ["view", "manage"]}, label="Pengatur Lokasi G3B")
        h = await sesi(await akun(rid, entitas=(KSC,)))
        r = await klien.put("/api/config/values", headers=h, json=_isi(4, "location", f"{KANDA}|{SITE}"))
        assert r.status_code == 403, r.text
        r = await klien.put("/api/config/values", headers=h, json=_isi(4, "location", SID))
        assert r.status_code == 200, r.text
    finally:
        await _bersihkan(db)


async def test_G3B_T7_U3_layar_efektif_daftar_riwayat_cabut(klien, kepala_admin, db, berlokasi, lokasi):
    await _bersihkan(db)
    try:
        for isi in (_isi(7, "entity", KSC), _isi(3, "location", SID)):
            r = await klien.put("/api/config/values", headers=kepala_admin, json=isi)
            assert r.status_code == 200, r.text
        r = await klien.get("/api/config/effective", headers=kepala_admin,
                            params={"scope": "location", "entity_id": KSC, "location_id": SITE, "q": "opname"})
        assert r.status_code == 200, r.text
        item = next(i for i in r.json()["items"] if i["key"] == KUNCI)
        assert (item["layer_value"], item["inherited_value"]) == (3, 7)
        r = await klien.get("/api/config/effective", headers=kepala_admin,
                            params={"scope": "location", "location_id": SITE, "q": "opname"})
        assert r.status_code == 400, r.text                                         # lokasi tanpa PT
        r = await klien.get("/api/config/layers", headers=kepala_admin,
                            params={"key": KUNCI, "scope_type": "location"})
        assert r.status_code == 200, r.text
        rows = r.json()["rows"]
        assert [(x["scope_id"], x["value"]) for x in rows] == [(SID, 3)]
        assert "Soreang Uji" in rows[0]["scope_label"] and SITE not in rows[0]["scope_label"]
        r = await klien.get("/api/config/history", headers=kepala_admin, params={"key": KUNCI})
        lok = [x for x in r.json()["rows"] if x["scope_type"] == "location"]
        assert lok and "Soreang Uji" in lok[0]["scope_label"]
        r = await klien.get("/api/config/explain", headers=kepala_admin,
                            params={"key": KUNCI, "entity_id": KSC, "location_id": SITE})
        assert r.status_code == 200 and r.json()["value"] == 3, r.text
        r = await klien.post("/api/config/values/clear", headers=kepala_admin,
                             json={"key": KUNCI, "scope_type": "location", "scope_id": SID, "reason": "uji cabut"})
        assert r.status_code == 200, r.text
        assert (await resolver.resolve(KUNCI, {"entity_id": KSC, "location_id": SITE}))["value"] == 7
    finally:
        await _bersihkan(db)
