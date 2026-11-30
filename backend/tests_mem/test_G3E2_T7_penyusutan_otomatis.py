"""G3-E2 T7 — penyusutan otomatis per PT (keputusan O6-4): job penjadwal `depreciation_auto` harian; PT yang menyalakan
`aset.penyusutan_otomatis` (bawaan mati) disusutkan untuk BULAN LALU mulai tanggal `aset.tanggal_penyusutan_otomatis`
(bawaan 1), lewat `run_depreciation` yang sama dengan tombol (idempoten per aset × periode, bertanggal akhir periode,
periode tertutup ditolak sebelum klaim, jurnal gagal → Posting Gagal).

Persiapan (fixture): pemetaan `aset.sumber_hutang` → 2-1900; aset garis lurus 12.000.000 / 48 = 250.000 per bulan,
perolehan 5 Okt 2026, satu di KSC dan satu di KANDA (lewat API). Jam dibekukan per uji (WIB = UTC+7).
"""
import datetime as _dt

import pytest

from _aset_g3e2 import KANDA, KSC, PANEL, URL, cabut_pengaturan, isi, jurnal, siapkan_hutang, simpan_pengaturan
from pembantu import jumlah, tutup_periode

SIMPAN: dict = {}


def _jam(monkeypatch, y, m, d):
    from services import book_date
    monkeypatch.setattr(book_date, "_sekarang", lambda: _dt.datetime(y, m, d, 3, 0, tzinfo=_dt.timezone.utc))


@pytest.fixture(scope="module")
async def aset(klien, kepala_admin, db):
    await siapkan_hutang()
    out = {}
    for pt in (KSC, KANDA):
        r = await klien.post(URL, headers=kepala_admin, json=isi(name=f"Mesin otomatis {pt}", entity_id=pt,
                                                                 acquisition_date="2026-10-05"))
        assert r.status_code == 200, r.text
        out[pt] = r.json()["id"]
    return out


async def _jalan():
    from services import fixed_asset_service as fas
    return await fas.job_depreciation_auto()


async def test_G3E2_T7_U1_putaran_t1_config(klien, kepala_admin, aset):
    import config_registry as registry
    from services.config_resolver import value_of
    e = registry.require("aset.penyusutan_otomatis")
    assert (e["type"], e["default"], e["scopes"], e["permission"]) == ("bool", False, ["global", "entity"],
                                                                       ["accounting", "manage"])
    t = registry.require("aset.tanggal_penyusutan_otomatis")
    assert (t["type"], t["default"], t["min"], t["max"], t["unit"]) == ("int", 1, 1, 28, "tanggal")
    await simpan_pengaturan(klien, kepala_admin, "aset.penyusutan_otomatis", True, "entity", KANDA)
    assert await value_of("aset.penyusutan_otomatis", {"entity_id": KANDA}) is True
    assert await value_of("aset.penyusutan_otomatis", {"entity_id": KSC}) is False
    await simpan_pengaturan(klien, kepala_admin, "aset.penyusutan_otomatis", "bukan-bool", harap=400)
    await simpan_pengaturan(klien, kepala_admin, "aset.tanggal_penyusutan_otomatis", 0, harap=400)
    await cabut_pengaturan(klien, kepala_admin, "aset.penyusutan_otomatis", KANDA)


async def test_G3E2_T7_U2_bawaan_mati_tidak_ada_entri(db, aset, monkeypatch):
    _jam(monkeypatch, 2026, 11, 1)
    res = await _jalan()
    assert res["created"] == 0 and res["detail"] == "Tidak ada PT yang menyalakan penyusutan otomatis."
    assert await jumlah("fin_depreciation_entries", {}) == 0


async def test_G3E2_T7_U3_menyala_satu_pt_bulan_lalu_akhir_periode(klien, kepala_admin, db, aset, monkeypatch):
    """KSC menyala, 1 Nov 2026 → penyusutan Okt 2026 KSC 250.000 bertanggal 31 Okt; KANDA (mati) tidak. Jalan lagi
    (tiap hari) → tidak ada jurnal kedua."""
    await simpan_pengaturan(klien, kepala_admin, "aset.penyusutan_otomatis", True, "entity", KSC)
    _jam(monkeypatch, 2026, 11, 1)
    res = await _jalan()
    assert res["created"] == 1, res
    assert "1 aset dijurnal" in res["detail"], res
    e = await db.fin_depreciation_entries.find_one({"asset_id": aset[KSC], "period": "2026-10"}, {"_id": 0})
    assert (e["amount"], e["gl_status"], e["created_by"], e["journal_date"]) == (250000.0, "posted",
                                                                                "Penyusutan otomatis", "2026-10-31")
    je = await jurnal(db, "fixed_asset_depreciation", f"{aset[KSC]}:2026-10")
    assert len(je) == 1 and je[0]["date"][:10] == "2026-10-31"
    assert await jumlah("fin_depreciation_entries", {"asset_id": aset[KANDA]}) == 0
    _jam(monkeypatch, 2026, 11, 2)
    res = await _jalan()
    assert res["created"] == 0
    assert len(await jurnal(db, "fixed_asset_depreciation", f"{aset[KSC]}:2026-10")) == 1


async def test_G3E2_T7_U4_tanggal_jalan(klien, kepala_admin, db, aset, monkeypatch):
    """KANDA menyala dengan tanggal jalan 5: 3 Nov → belum jalan (menunggu tanggal 5); 5 Nov → Okt 2026 KANDA 250.000
    bertanggal 31 Okt. 5 Des → bulan lalu = Nov untuk kedua PT (KSC tanggal 1, KANDA tanggal 5) → 2 jurnal."""
    await simpan_pengaturan(klien, kepala_admin, "aset.penyusutan_otomatis", True, "entity", KANDA)
    await simpan_pengaturan(klien, kepala_admin, "aset.tanggal_penyusutan_otomatis", 5, "entity", KANDA)
    _jam(monkeypatch, 2026, 11, 3)
    res = await _jalan()
    assert "menunggu tanggal 5" in res["detail"]
    assert await jumlah("fin_depreciation_entries", {"asset_id": aset[KANDA]}) == 0
    _jam(monkeypatch, 2026, 11, 5)
    res = await _jalan()
    e = await db.fin_depreciation_entries.find_one({"asset_id": aset[KANDA], "period": "2026-10"}, {"_id": 0})
    assert e["amount"] == 250000.0 and e["journal_date"] == "2026-10-31"
    _jam(monkeypatch, 2026, 12, 5)
    res = await _jalan()   # Des: bulan lalu = Nov untuk kedua PT
    assert res["created"] == 2, res
    await cabut_pengaturan(klien, kepala_admin, "aset.tanggal_penyusutan_otomatis", KANDA)


async def test_G3E2_T7_U5_periode_tertutup_ditolak_pt_lain_jalan(klien, kepala_admin, db, aset, monkeypatch):
    """Jan 2027: KSC menutup Des 2026 → KSC dilaporkan ditolak tanpa klaim; KANDA tetap disusutkan."""
    c = await tutup_periode(KSC, "2026-12")
    _jam(monkeypatch, 2027, 1, 1)
    try:
        res = await _jalan()
    finally:
        await db.period_closings.delete_one({"id": c["id"]})
    assert "2026-12 ditutup" in res["detail"], res
    f = await db.fin_fixed_assets.find_one({"id": aset[KSC]}, {"_id": 0})
    assert "2026-12" not in (f.get("depreciation_periods") or [])
    assert await db.fin_depreciation_entries.find_one({"asset_id": aset[KSC], "period": "2026-12"}) is None
    assert (await db.fin_depreciation_entries.find_one({"asset_id": aset[KANDA], "period": "2026-12"}))["amount"] == \
        250000.0


async def test_G3E2_T7_U6_jurnal_gagal_posting_gagal_lalu_ulang(klien, kepala_admin, db, aset, monkeypatch,
                                                                paksa_jurnal_gagal):
    _jam(monkeypatch, 2027, 1, 2)   # KSC Des 2026 kini terbuka; dipaksa gagal
    async with paksa_jurnal_gagal("sisip", entity_id=KSC, source_type="fixed_asset_depreciation"):
        res = await _jalan()
    assert "1 gagal" in res["detail"], res
    e = await db.fin_depreciation_entries.find_one({"asset_id": aset[KSC], "period": "2026-12"}, {"_id": 0})
    assert e["gl_status"] == "failed"
    panel = (await klien.get(PANEL, headers=kepala_admin, params={"kind": "asset_depreciation"})).json()
    assert e["id"] in {x["id"] for x in panel["items"]}
    r = await klien.post(f"{PANEL}/asset_depreciation/{e['id']}/retry", headers=kepala_admin)
    assert r.status_code == 200 and r.json()["gl_status"] == "posted", r.text
    _jam(monkeypatch, 2027, 1, 3)
    await _jalan()
    assert len(await jurnal(db, "fixed_asset_depreciation", f"{aset[KSC]}:2026-12")) == 1
    await cabut_pengaturan(klien, kepala_admin, "aset.penyusutan_otomatis", KSC, KANDA)


async def test_G3E2_T7_U7_terdaftar_di_penjadwal(db, aset, monkeypatch):
    from services import scheduler_service as sch
    job = sch.JOB_MAP["depreciation_auto"]
    assert (job["kind"], job["hour"], job["minute"], job["link"]) == ("daily", 1, 20, "fixed-assets")
    assert sch.JOB_THRESHOLDS["depreciation_auto"] == ("aset.tanggal_penyusutan_otomatis",)
    _jam(monkeypatch, 2027, 2, 1)
    doc = await sch.run_job("depreciation_auto", trigger="manual", actor="uji")
    assert doc["status"] == "success" and doc["detail"] == "Tidak ada PT yang menyalakan penyusutan otomatis."
