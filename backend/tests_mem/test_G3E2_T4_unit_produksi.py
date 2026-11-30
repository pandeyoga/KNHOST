"""G3-E2 T4 — metode unit produksi: pemakaian dicatat per periode (`POST /fixed-assets/{id}/usage`), penyusutan =
tarif per satuan × pemakaian; tanpa pemakaian tercatat periode dilewati beralasan (tanpa klaim); pemakaian 0 = entri 0
tanpa jurnal, periode tetap maju; kapasitas habis = seluruh sisa; jurnal gagal → Posting Gagal → ulang → satu jurnal.

Persiapan (fixture): pemetaan `aset.sumber_hutang` → 2-1900. Aset & pemakaian lewat API (alur).
Hitungan tangan: 10.000.000, residu 1.000.000, kapasitas 90.000 jam → tarif 9.000.000 / 90.000 = 100 per jam.
"""
import pytest

from _aset_g3e2 import JT, KSC, PANEL, URL, baris, isi, jurnal, siapkan_hutang, susutkan
from pembantu import jumlah


@pytest.fixture(scope="module")
async def siap(db):
    await siapkan_hutang()
    return True


async def _mesin_up(klien, h, nama, tanggal="2024-06-03"):
    r = await klien.post(URL, headers=h, json=isi(
        name=nama, method="units_of_production", units_total=90_000, unit_label="jam", acquisition_cost=10 * JT,
        salvage_value=1 * JT, useful_life_months=60, acquisition_date=tanggal))
    assert r.status_code == 200, r.text
    return r.json()


async def _pakai(klien, h, aid, periode, qty, harap=200):
    r = await klien.post(f"{URL}/{aid}/usage", headers=h, json={"period": periode, "quantity": qty, "note": "uji"})
    assert r.status_code == harap, r.text
    return r


async def test_G3E2_T4_U1_tanpa_pemakaian_dilewati_tanpa_klaim(klien, kepala_admin, db, siap):
    a = await _mesin_up(klien, kepala_admin, "Tenun UP-1")
    assert (a["method"], a["units_total"], a["unit_label"], a["monthly_depreciation"]) == \
        ("units_of_production", 90000.0, "jam", 0.0)
    res = await susutkan(a["id"], "2024-06")
    assert res["posted"] == 0
    alasan = {x["asset_id"]: x["reason"] for x in res["skipped_assets"]}
    assert alasan[a["id"]] == "pemakaian jam periode 2024-06 belum dicatat — catat pemakaian dulu"
    f = await db.fin_fixed_assets.find_one({"id": a["id"]}, {"_id": 0})
    assert "2024-06" not in (f.get("depreciation_periods") or [])
    assert await jumlah("fin_depreciation_entries", {"asset_id": a["id"]}) == 0
    lst = (await klien.get(URL, headers=kepala_admin, params={"entity_id": KSC})).json()
    assert next(x for x in lst if x["id"] == a["id"])["next_depreciation"] == {
        "period": "2024-06", "amount": None, "needs_usage": True}


async def test_G3E2_T4_U2_pemakaian_nol_dan_kapasitas_habis(klien, kepala_admin, db, siap):
    """Jun 1.500 jam × 100 = 150.000 (Dr 6-6000 / Cr 1-2900). Jul 0 jam → entri 0 tanpa jurnal, periode maju.
    Agu 88.500 jam: kumulatif 1.500 + 88.500 = 90.000 = kapasitas → seluruh sisa 9.000.000 − 150.000 = 8.850.000;
    aset habis disusutkan (nilai buku = residu 1.000.000)."""
    a = await _mesin_up(klien, kepala_admin, "Tenun UP-2")
    await _pakai(klien, kepala_admin, a["id"], "2024-06", 1500)
    assert (await susutkan(a["id"], "2024-06"))["posted"] == 1
    assert baris((await jurnal(db, "fixed_asset_depreciation", f"{a['id']}:2024-06"))[0]) == {
        ("6-6000", 150000.0, 0.0), ("1-2900", 0.0, 150000.0)}
    e = await db.fin_depreciation_entries.find_one({"asset_id": a["id"], "period": "2024-06"}, {"_id": 0})
    assert (e["amount"], e["units"], e["method"]) == (150000.0, 1500.0, "units_of_production")
    # pemakaian periode yang sudah disusutkan tidak bisa diubah
    r = await _pakai(klien, kepala_admin, a["id"], "2024-06", 2000, harap=409)
    assert r.json()["detail"] == "Pemakaian periode 2024-06 sudah dipakai penyusutan dan tidak bisa diubah."
    await _pakai(klien, kepala_admin, a["id"], "2024-07", 0)
    res = await susutkan(a["id"], "2024-07")
    assert res["posted"] == 0 and [x["asset_id"] for x in res["recorded_zero"]] == [a["id"]]
    e = await db.fin_depreciation_entries.find_one({"asset_id": a["id"], "period": "2024-07"}, {"_id": 0})
    assert (e["amount"], e["gl_status"], e["units"]) == (0.0, "not_required", 0.0)
    assert await jurnal(db, "fixed_asset_depreciation", f"{a['id']}:2024-07") == []
    f = await db.fin_fixed_assets.find_one({"id": a["id"]}, {"_id": 0})
    assert (f["depreciated_months"], f["last_depreciation_period"], f["accumulated_depreciation"]) == (2, "2024-07",
                                                                                                    150000.0)
    await _pakai(klien, kepala_admin, a["id"], "2024-08", 88_500)
    assert (await susutkan(a["id"], "2024-08"))["posted"] == 1
    f = await db.fin_fixed_assets.find_one({"id": a["id"]}, {"_id": 0})
    assert (f["accumulated_depreciation"], f["book_value"], f["status"]) == (9 * JT, 1 * JT, "fully_depreciated")
    e = await db.fin_depreciation_entries.find_one({"asset_id": a["id"], "period": "2024-08"}, {"_id": 0})
    assert e["amount"] == 8_850_000.0
    # rincian aset: jadwal riwayat = entri; sisa umur 0 karena nilai buku sudah residu
    det = (await klien.get(f"{URL}/{a['id']}", headers=kepala_admin)).json()
    assert [r["amount"] for r in det["schedule"][:3]] == [150000.0, 0.0, 8_850_000.0]
    assert det["usage"]["2024-07"]["quantity"] == 0.0


async def test_G3E2_T4_U3_isian_pemakaian_tidak_sah(klien, kepala_admin, db, siap):
    a = await _mesin_up(klien, kepala_admin, "Tenun UP-3")
    r = await _pakai(klien, kepala_admin, a["id"], "2024-05", 10, harap=400)   # sebelum bulan mulai
    assert r.json()["detail"] == "Aset ini mulai disusutkan 2024-06; pemakaian sebelum itu tidak dicatat."
    r = await _pakai(klien, kepala_admin, a["id"], "2099-01", 10, harap=400)
    assert "belum dimulai" in r.json()["detail"]
    r = await _pakai(klien, kepala_admin, a["id"], "2024-06", -5, harap=400)
    assert r.json()["detail"] == "Pemakaian harus angka ≥ 0."
    gl = (await klien.post(URL, headers=kepala_admin, json=isi(name="Mesin GL UP-3"))).json()
    r = await _pakai(klien, kepala_admin, gl["id"], "2025-01", 10, harap=409)
    assert r.json()["detail"] == "Aset ini tidak memakai metode unit produksi."


async def test_G3E2_T4_U4_jurnal_gagal_diulang_satu_jurnal(klien, kepala_admin, db, siap, paksa_jurnal_gagal):
    a = await _mesin_up(klien, kepala_admin, "Tenun UP-4")
    await _pakai(klien, kepala_admin, a["id"], "2024-06", 1000)
    async with paksa_jurnal_gagal("sisip", entity_id=KSC, source_type="fixed_asset_depreciation"):
        res = await susutkan(a["id"], "2024-06")
    assert res["posted"] == 0 and [x["asset_id"] for x in res["failed"]] == [a["id"]]
    e = await db.fin_depreciation_entries.find_one({"asset_id": a["id"], "period": "2024-06"}, {"_id": 0})
    assert e["gl_status"] == "failed" and e["amount"] == 100000.0
    panel = (await klien.get(PANEL, headers=kepala_admin, params={"kind": "asset_depreciation"})).json()
    assert e["id"] in {x["id"] for x in panel["items"]}
    r = await klien.post(f"{PANEL}/asset_depreciation/{e['id']}/retry", headers=kepala_admin)
    assert r.status_code == 200 and r.json()["gl_status"] == "posted", r.text
    assert len(await jurnal(db, "fixed_asset_depreciation", f"{a['id']}:2024-06")) == 1
    assert (await db.fin_fixed_assets.find_one({"id": a["id"]}))["accumulated_depreciation"] == 100000.0
    # dijalankan lagi → tidak ada jurnal kedua
    assert (await susutkan(a["id"], "2024-06"))["posted"] == 0
    assert len(await jurnal(db, "fixed_asset_depreciation", f"{a['id']}:2024-06")) == 1


async def test_G3E2_T4_U5_izin_catat_pemakaian(klien, kepala_admin, akun, sesi, peran_tanpa_acuan, db, siap):
    a = await _mesin_up(klien, kepala_admin, "Tenun UP-5")
    lihat = await sesi(await akun(await peran_tanpa_acuan({"fixed_asset": ["view"]}, label="Lihat Aset G3E2")))
    r = await klien.post(f"{URL}/{a['id']}/usage", headers=lihat, json={"period": "2024-06", "quantity": 5})
    assert r.status_code == 403, r.text
    ubah = await sesi(await akun(await peran_tanpa_acuan({"fixed_asset": ["view", "update"]}, label="Ubah Aset G3E2")))
    r = await klien.post(f"{URL}/{a['id']}/usage", headers=ubah, json={"period": "2024-06", "quantity": 5})
    assert r.status_code == 200 and r.json()["usage"]["2024-06"]["quantity"] == 5.0, r.text
