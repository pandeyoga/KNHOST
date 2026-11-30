"""G3-E2 T3 — metode per aset (bawaan kategori, bisa ditimpa), jadwal & penyusutan memakai mesin, aturan bulan pertama
per PT (`aset.bulan_pertama`, `aset.batas_tanggal_bulan_pertama`), pratinjau jadwal.

Persiapan (fixture): pemetaan `aset.sumber_hutang` → 2-1900 di kedua PT. Aset dibuat lewat API (alur); satu aset lama
disisipkan langsung (fixture) untuk membuktikan perilaku lama tidak berubah. Hitungan tangan di docstring tiap uji.
"""
import pytest

from _aset_g3e2 import (JT, KANDA, KSC, URL, baris, cabut_pengaturan, isi, jurnal, periode, siapkan_hutang,
                        simpan_pengaturan, susutkan)
from core_utils import now_iso
from pembantu import jumlah


@pytest.fixture(scope="module")
async def siap(db):
    await siapkan_hutang()
    return True


def _kategori(**ubah):
    import config_registry as registry
    rows = [dict(r) for r in registry.require("aset.kategori")["default"]]
    for nama, kol in ubah.items():
        for r in rows:
            if r["nama"] == nama:
                r.update(kol)
    return rows


async def _buat(klien, h, **kw):
    r = await klien.post(URL, headers=h, json=isi(**kw))
    assert r.status_code == 200, r.text
    return r.json()


# ── saldo menurun ganda lewat API ───────────────────────────────────────────────────────────────────────────────────
async def test_G3E2_T3_U1_smg_lewat_api(klien, kepala_admin, db, siap):
    """SMG 12.000.000 / 48 bulan (tarif 50 %): bulan 1–12 = 500.000 (Dr 6-6000 / Cr 1-2900), bulan 13 = 6.000.000 ×
    50 % / 12 = 250.000. Akumulasi sesudah 13 bulan = 6.250.000, nilai buku 5.750.000."""
    a = await _buat(klien, kepala_admin, name="Mesin SMG", method="double_declining", acquisition_date="2024-01-10")
    assert (a["method"], a["depreciation_start_period"], a["monthly_depreciation"]) == ("double_declining", "2024-01",
                                                                                       500000.0)
    for i in range(13):
        assert (await susutkan(a["id"], periode("2024-01", i)))["posted"] == 1
    assert baris((await jurnal(db, "fixed_asset_depreciation", f"{a['id']}:2024-01"))[0]) == {
        ("6-6000", 500000.0, 0.0), ("1-2900", 0.0, 500000.0)}
    e13 = await db.fin_depreciation_entries.find_one({"asset_id": a["id"], "period": "2025-01"}, {"_id": 0})
    assert (e13["amount"], e13["method"]) == (250000.0, "double_declining")
    f = await db.fin_fixed_assets.find_one({"id": a["id"]}, {"_id": 0})
    assert (f["accumulated_depreciation"], f["book_value"], f["depreciated_months"]) == (6_250_000.0, 5_750_000.0, 13)
    det = (await klien.get(f"{URL}/{a['id']}", headers=kepala_admin)).json()
    assert det["schedule"][12]["amount"] == 250000.0 and det["schedule"][12]["posted"] is True
    assert det["schedule"][13]["posted"] is False and det["schedule"][13]["amount"] == 250000.0
    assert round(sum(r["amount"] for r in det["schedule"]), 2) == 12 * JT
    assert det["method_label"] == "Saldo menurun ganda"


async def test_G3E2_T3_U2_jat_dengan_residu(klien, kepala_admin, db, siap):
    """JAT 10.000.000, residu 1.000.000, 48 bulan: bulan 1 = 9.000.000 × 4/10 / 12 = 300.000."""
    a = await _buat(klien, kepala_admin, name="Mesin JAT", method="sum_of_years", acquisition_cost=10 * JT,
                    salvage_value=1 * JT, acquisition_date="2024-02-03")
    assert (await susutkan(a["id"], "2024-02"))["posted"] == 1
    assert baris((await jurnal(db, "fixed_asset_depreciation", f"{a['id']}:2024-02"))[0]) == {
        ("6-6000", 300000.0, 0.0), ("1-2900", 0.0, 300000.0)}


# ── bawaan kategori dan timpa per aset ──────────────────────────────────────────────────────────────────────────────
async def test_G3E2_T3_U3_bawaan_kategori_dan_timpa(klien, kepala_admin, db, siap):
    """KSC: kategori Kendaraan = SMG 96 bulan, residu 10 %. Aset tanpa isian metode/umur/residu → SMG 96 bulan, residu
    10 % × 200.000.000 = 20.000.000, asal "kategori". Aset kedua menimpa metode garis lurus → asal "aset"; potret
    kebijakan kategori tetap SMG."""
    await simpan_pengaturan(klien, kepala_admin, "aset.kategori",
                            _kategori(Kendaraan={"metode": "double_declining", "masa_bulan": 96, "residu_pct": 10}),
                            "entity", KSC)
    try:
        isian = isi(name="Mobil A", category="Kendaraan", acquisition_cost=200 * JT)
        for k in ("useful_life_months", "salvage_value"):
            isian.pop(k)
        r = await klien.post(URL, headers=kepala_admin, json=isian)
        assert r.status_code == 200, r.text
        a = r.json()
        assert (a["method"], a["useful_life_months"], a["salvage_value"], a["method_source"]) == \
            ("double_declining", 96, 20 * JT, "kategori")
        b = await _buat(klien, kepala_admin, name="Mobil B", category="Kendaraan", method="straight_line",
                        useful_life_months=60)
        assert (b["method"], b["method_source"], b["category_policy"]["metode"]) == ("straight_line", "aset",
                                                                                     "double_declining")
        # PT lain: kategori Kendaraan tetap garis lurus 60 bulan
        isian["entity_id"] = KANDA
        c = (await klien.post(URL, headers=kepala_admin, json=isian)).json()
        assert (c["method"], c["useful_life_months"], c["salvage_value"]) == ("straight_line", 60, 0.0)
    finally:
        await cabut_pengaturan(klien, kepala_admin, "aset.kategori", KSC)


async def test_G3E2_T3_U4_isian_metode_tidak_sah(klien, kepala_admin, db, siap):
    n_aset, n_je = await jumlah("fin_fixed_assets", {}), await jumlah("journal_entries", {})
    r = await klien.post(URL, headers=kepala_admin, json=isi(name="SM tanpa tarif", method="declining_balance"))
    assert r.status_code == 400 and r.json()["detail"] == "Isi tarif saldo menurun (1–100% per tahun).", r.text
    r = await klien.post(URL, headers=kepala_admin, json=isi(name="UP tanpa kapasitas", method="units_of_production"))
    assert r.status_code == 400 and r.json()["detail"] == "Isi kapasitas total untuk metode unit produksi.", r.text
    r = await klien.post(URL, headers=kepala_admin, json=isi(name="Metode aneh", method="garis"))
    assert r.status_code == 400 and r.json()["detail"].startswith("Metode penyusutan tidak dikenal"), r.text
    assert (await jumlah("fin_fixed_assets", {}), await jumlah("journal_entries", {})) == (n_aset, n_je)
    a = await _buat(klien, kepala_admin, name="SM 25", method="declining_balance", declining_rate_pct=25,
                    acquisition_cost=10 * JT, useful_life_months=96, acquisition_date="2024-03-01")
    # 10.000.000 × 25 % / 12 = 208.333,33
    assert (a["declining_rate_pct"], a["monthly_depreciation"]) == (25.0, 208333.33)


# ── aturan bulan pertama per PT ─────────────────────────────────────────────────────────────────────────────────────
async def test_G3E2_T3_U5_putaran_t1_config_bulan_pertama(klien, kepala_admin, siap):
    import config_registry as registry
    from services.config_resolver import value_of
    e = registry.require("aset.bulan_pertama")
    assert (e["type"], e["default"], e["scopes"], e["permission"]) == ("enum", "bulan_perolehan", ["global", "entity"],
                                                                       ["accounting", "manage"])
    assert [o["value"] for o in e["options"]] == ["bulan_perolehan", "bulan_berikutnya", "batas_tanggal"]
    b = registry.require("aset.batas_tanggal_bulan_pertama")
    assert (b["type"], b["default"], b["min"], b["max"]) == ("int", 15, 1, 28)
    await simpan_pengaturan(klien, kepala_admin, "aset.bulan_pertama", "bulan_berikutnya", "entity", KANDA)
    assert await value_of("aset.bulan_pertama", {"entity_id": KANDA}) == "bulan_berikutnya"
    assert await value_of("aset.bulan_pertama", {"entity_id": KSC}) == "bulan_perolehan"
    await simpan_pengaturan(klien, kepala_admin, "aset.bulan_pertama", "tiap_tanggal", harap=400)
    await simpan_pengaturan(klien, kepala_admin, "aset.batas_tanggal_bulan_pertama", 31, harap=400)
    await cabut_pengaturan(klien, kepala_admin, "aset.bulan_pertama", KANDA)


async def test_G3E2_T3_U6_bulan_pertama_bulan_berikutnya_hanya_pt_itu(klien, kepala_admin, db, siap):
    """KSC `bulan_berikutnya`: perolehan 20 Sep 2025 → mulai Okt 2025 (Sep dilewati, Okt dijurnal 250.000 bertanggal
    31 Okt). KANDA bawaan: perolehan sama → mulai Sep 2025."""
    await simpan_pengaturan(klien, kepala_admin, "aset.bulan_pertama", "bulan_berikutnya", "entity", KSC)
    try:
        a = await _buat(klien, kepala_admin, name="Mesin Okt", acquisition_date="2025-09-20")
        k = await _buat(klien, kepala_admin, name="Mesin Sep K", acquisition_date="2025-09-20", entity_id=KANDA)
    finally:
        await cabut_pengaturan(klien, kepala_admin, "aset.bulan_pertama", KSC)
    assert (a["depreciation_start_period"], a["first_month_rule"]["rule"]) == ("2025-10", "bulan_berikutnya")
    assert k["depreciation_start_period"] == "2025-09"
    assert (await susutkan(a["id"], "2025-09"))["posted"] == 0
    assert await jumlah("fin_depreciation_entries", {"asset_id": a["id"]}) == 0
    assert (await susutkan(a["id"], "2025-10"))["posted"] == 1
    je = (await jurnal(db, "fixed_asset_depreciation", f"{a['id']}:2025-10"))[0]
    assert je["date"][:10] == "2025-10-31" and baris(je) == {("6-6000", 250000.0, 0.0), ("1-2900", 0.0, 250000.0)}
    assert (await susutkan(k["id"], "2025-09"))["posted"] == 1
    det = (await klien.get(f"{URL}/{a['id']}", headers=kepala_admin)).json()
    assert det["schedule"][0]["period"] == "2025-10" and len(det["schedule"]) == 48


async def test_G3E2_T3_U7_batas_tanggal(klien, kepala_admin, db, siap):
    """`batas_tanggal` batas 15: beli 15 Sep → mulai Sep; beli 16 Sep → mulai Okt. Batas 20: beli 16 Sep → Sep."""
    await simpan_pengaturan(klien, kepala_admin, "aset.bulan_pertama", "batas_tanggal", "entity", KSC)
    try:
        a = await _buat(klien, kepala_admin, name="B15", acquisition_date="2025-09-15")
        b = await _buat(klien, kepala_admin, name="B16", acquisition_date="2025-09-16")
        await simpan_pengaturan(klien, kepala_admin, "aset.batas_tanggal_bulan_pertama", 20, "entity", KSC)
        c = await _buat(klien, kepala_admin, name="B16-20", acquisition_date="2025-09-16")
    finally:
        await cabut_pengaturan(klien, kepala_admin, "aset.batas_tanggal_bulan_pertama", KSC)
        await cabut_pengaturan(klien, kepala_admin, "aset.bulan_pertama", KSC)
    assert (a["depreciation_start_period"], b["depreciation_start_period"], c["depreciation_start_period"]) == \
        ("2025-09", "2025-10", "2025-09")
    assert c["first_month_rule"] == {"rule": "batas_tanggal", "cutoff_day": 20}


# ── aset lama tanpa field baru: perilaku lama ───────────────────────────────────────────────────────────────────────
async def test_G3E2_T3_U8_aset_lama_garis_lurus_bulan_perolehan(klien, kepala_admin, db, siap):
    """Fixture (sisip langsung): aset lama tanpa metode/bulan mulai, 2.400.000 / 24 bulan, perolehan 20 Agu 2025 →
    garis lurus 100.000 mulai Agu 2025 (perilaku lama), walau KSC kini memakai `bulan_berikutnya`."""
    from services import gl_service as gl
    await db.fin_fixed_assets.insert_one({
        "id": "fa_g3e2_lama", "number": "FA-G3E2-L", "name": "Mesin lama", "category": "Peralatan & Mesin",
        "acquisition_cost": 2_400_000, "acquisition_date": "2025-08-20", "useful_life_months": 24, "salvage_value": 0,
        "entity_id": KSC, "gl_account_asset": "1-2100", "gl_account_dep_exp": "6-6000", "gl_account_acc_dep": "1-2900",
        "monthly_depreciation": 100000.0, "accumulated_depreciation": 0.0, "book_value": 2_400_000,
        "depreciated_months": 0, "status": "active", "gl_status": "posted", "created_at": now_iso()})
    await gl.post_asset_acquisition(asset_id="fa_g3e2_lama", entity_id=KSC, amount=2_400_000, asset_acc="1-2100",
                                    label="FA-G3E2-L", date="2025-08-20")
    await simpan_pengaturan(klien, kepala_admin, "aset.bulan_pertama", "bulan_berikutnya", "entity", KSC)
    try:
        assert (await susutkan("fa_g3e2_lama", "2025-08"))["posted"] == 1
    finally:
        await cabut_pengaturan(klien, kepala_admin, "aset.bulan_pertama", KSC)
    e = await db.fin_depreciation_entries.find_one({"asset_id": "fa_g3e2_lama"}, {"_id": 0})
    assert (e["period"], e["amount"]) == ("2025-08", 100000.0)
    lst = (await klien.get(URL, headers=kepala_admin, params={"entity_id": KSC})).json()
    lama = next(x for x in lst if x["id"] == "fa_g3e2_lama")
    assert lama["next_depreciation"] == {"period": "2025-09", "amount": 100000.0, "needs_usage": False}
    assert lama["method_label"] == "Garis lurus"


# ── pratinjau = jadwal aset yang dibuat ─────────────────────────────────────────────────────────────────────────────
async def test_G3E2_T3_U9_pratinjau_sama_dengan_jadwal(klien, kepala_admin, db, siap):
    param = {"entity_id": KSC, "category": "Peralatan & Mesin", "acquisition_cost": 10 * JT,
             "acquisition_date": "2024-05-07", "useful_life_months": 96, "salvage_value": 0,
             "method": "declining_balance", "declining_rate_pct": 25}
    r = await klien.get(f"{URL}/schedule-preview", headers=kepala_admin, params=param)
    assert r.status_code == 200, r.text
    p = r.json()
    assert (p["start_period"], p["first_amount"], p["error"]) == ("2024-05", 208333.33, "")
    # tahun pertama 12 × 208.333,33 = 2.499.999,96
    assert p["first_year_total"] == 2_499_999.96 and len(p["rows"]) == 96
    a = await _buat(klien, kepala_admin, name="SM pratinjau", method="declining_balance", declining_rate_pct=25,
                    acquisition_cost=10 * JT, useful_life_months=96, acquisition_date="2024-05-07")
    det = (await klien.get(f"{URL}/{a['id']}", headers=kepala_admin)).json()
    assert [x["amount"] for x in det["schedule"]] == [x["amount"] for x in p["rows"]]
    bad = await klien.get(f"{URL}/schedule-preview", headers=kepala_admin,
                          params={**param, "declining_rate_pct": 0})
    assert bad.status_code == 200 and bad.json()["error"] == "Isi tarif saldo menurun (1–100% per tahun)."
    assert await jumlah("fin_fixed_assets", {"name": "SM pratinjau"}) == 1   # pratinjau tidak menulis
