"""G3-E2 perbaikan putaran 1 (tinjauan `e2-review-report.md`).

I-1 — dua masukan nominal penyusutan bisa berubah di antara aset dibaca dan periode diklaim: pemakaian periode (unit
produksi, `record_usage`) dan isian penyusutan sebelum penyusutan pertama (PATCH masa manfaat/nilai sisa/metode). Keduanya
kini menaikkan `estimate_rev`, jadi klaim yang membaca keadaan lama kalah (aset dilewati, tanpa entri) dan run berikutnya
memakai angka baru. Balapan disimulasikan seperti T5 U7: penulis dijalankan di pemeriksa entri terbuka yang dipanggil
tepat sebelum klaim.

m1 — lima kunci `aset.*` menulis `bertanggal=`, `permission=` (tuple) dan `scopes=` (INV-CFG-KONV).
m3 — cek integritas FA-3/FA-4 membaca akun akumulasi & akun aset dari pemetaan per kelompok (+ akun yang dipotret aset),
bukan hanya 1-2900 / 1-2100…1-2400.

Persiapan (fixture): pemetaan `aset.sumber_hutang` → 2-1900; akun 1-2910 & 1-2210 dibuat sebagai fixture; jam dibekukan
15 Jan 2030 (periode lampau boleh disusutkan). Aset lewat API (alur).
"""
import ast
import datetime as _dt
import importlib
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from _aset_g3e2 import JT, KSC, URL, isi, siapkan_hutang, susutkan
from pembantu import AKTOR_UJI

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
async def siap(db):
    await siapkan_hutang()
    from services import gl_service as gl
    for kode, nama in (("1-2910", "Akumulasi Penyusutan Kendaraan"), ("1-2210", "Kendaraan Operasional")):
        await gl.create_account(SimpleNamespace(code=kode, name=nama, type="asset", parent_code="1-2000",
                                                is_postable=True, currency="IDR", description=""))
    return True


@pytest.fixture(autouse=True)
def jam_2030(monkeypatch):
    from services import book_date
    monkeypatch.setattr(book_date, "_sekarang", lambda: _dt.datetime(2030, 1, 15, 3, 0, tzinfo=_dt.timezone.utc))


def _sela_sekali(monkeypatch, penulis):
    """Jalankan `penulis()` satu kali tepat sebelum klaim penyusutan (sesudah aset dibaca run)."""
    from services import fixed_asset_service as fas
    asli = fas._open_depreciation
    sudah = {"x": False}

    async def _sela(aid, exclude_period=""):
        if not sudah["x"]:
            sudah["x"] = True
            await penulis()
        return await asli(aid, exclude_period)
    monkeypatch.setattr(fas, "_open_depreciation", _sela)


# ── I-1 (a) — pemakaian periode diubah di antara baca dan klaim ─────────────────────────────────────────────────────
async def test_G3E2_R1_U1_pemakaian_berubah_sebelum_klaim(klien, kepala_admin, db, siap, monkeypatch):
    """Unit produksi 10 jt, residu 1 jt, 90.000 jam (100 per jam). Jun 2024 dicatat 1.000 jam; run membaca aset, lalu
    sebelum klaim pemakaian Jun diubah 2.000 jam → klaim kalah, tanpa entri. Run berikutnya: 2.000 × 100 = 200.000 dan
    entri mencatat 2.000 jam (bukan 1.000 / 100.000 dari salinan lama)."""
    from services import fixed_asset_service as fas
    r = await klien.post(URL, headers=kepala_admin, json=isi(
        name="Tenun R1", method="units_of_production", units_total=90_000, unit_label="jam", acquisition_cost=10 * JT,
        salvage_value=1 * JT, useful_life_months=60, acquisition_date="2024-06-03"))
    aid = r.json()["id"]
    await fas.record_usage(aid, "2024-06", 1000, AKTOR_UJI)
    rev0 = (await db.fin_fixed_assets.find_one({"id": aid}))["estimate_rev"]
    _sela_sekali(monkeypatch, lambda: fas.record_usage(aid, "2024-06", 2000, AKTOR_UJI))
    res = await susutkan(aid, "2024-06")
    assert res["posted"] == 0
    assert await db.fin_depreciation_entries.find_one({"asset_id": aid, "period": "2024-06"}) is None
    assert (await db.fin_fixed_assets.find_one({"id": aid}))["estimate_rev"] == rev0 + 1
    assert (await susutkan(aid, "2024-06"))["posted"] == 1
    e = await db.fin_depreciation_entries.find_one({"asset_id": aid, "period": "2024-06"}, {"_id": 0})
    assert (e["amount"], e["units"]) == (200000.0, 2000.0)


# ── I-1 (b) — isian penyusutan diubah (PATCH) sebelum penyusutan pertama, di antara baca dan klaim ───────────────────
async def test_G3E2_R1_U2_patch_sebelum_klaim_pertama(klien, kepala_admin, db, siap, monkeypatch):
    """Garis lurus 12 jt / 48 bulan belum pernah disusutkan; sebelum klaim Jan 2024 masa manfaat di-PATCH 60 bulan →
    klaim kalah. Run berikutnya: 12.000.000 / 60 = 200.000 (bukan 250.000 dari salinan lama)."""
    from services import fixed_asset_service as fas
    a = (await klien.post(URL, headers=kepala_admin, json=isi(name="Mesin R1 PATCH", acquisition_date="2024-01-10"))).json()
    _sela_sekali(monkeypatch, lambda: fas.update_asset(a["id"], {"useful_life_months": 60}))
    assert (await susutkan(a["id"], "2024-01"))["posted"] == 0
    assert await db.fin_depreciation_entries.find_one({"asset_id": a["id"]}) is None
    assert (await susutkan(a["id"], "2024-01"))["posted"] == 1
    e = await db.fin_depreciation_entries.find_one({"asset_id": a["id"], "period": "2024-01"}, {"_id": 0})
    assert e["amount"] == 200000.0


async def test_G3E2_R1_U3_patch_metode_sebelum_klaim_pertama(klien, kepala_admin, db, siap, monkeypatch):
    """Garis lurus 12 jt / 48 → PATCH metode saldo menurun ganda sebelum klaim pertama: run berikutnya 500.000."""
    from services import fixed_asset_service as fas
    a = (await klien.post(URL, headers=kepala_admin, json=isi(name="Mesin R1 metode", acquisition_date="2024-01-10"))).json()
    _sela_sekali(monkeypatch, lambda: fas.update_asset(a["id"], {"method": "double_declining"}))
    assert (await susutkan(a["id"], "2024-01"))["posted"] == 0
    assert (await susutkan(a["id"], "2024-01"))["posted"] == 1
    e = await db.fin_depreciation_entries.find_one({"asset_id": a["id"], "period": "2024-01"}, {"_id": 0})
    assert (e["amount"], e["method"]) == (500000.0, "double_declining")
    f = await db.fin_fixed_assets.find_one({"id": a["id"]}, {"_id": 0})
    assert f["method_source"] == "aset"   # bawaan kategori garis lurus → ditimpa


async def test_G3E2_R1_U4_patch_tanpa_isian_nominal_tidak_menaikkan_revisi(klien, kepala_admin, db, siap):
    a = (await klien.post(URL, headers=kepala_admin, json=isi(name="Mesin R1 nama", acquisition_date="2024-01-10"))).json()
    r = await klien.patch(f"{URL}/{a['id']}", headers=kepala_admin, json={"name": "Mesin R1 nama baru", "notes": "x"})
    assert r.status_code == 200, r.text
    assert (await db.fin_fixed_assets.find_one({"id": a["id"]}))["estimate_rev"] == 0


# ── m1 — konvensi kunci (INV-CFG-KONV) ──────────────────────────────────────────────────────────────────────────────
def test_G3E2_R1_U5_kunci_aset_menulis_konvensi():
    pohon = ast.parse((ROOT / "backend/config_catalog_aset.py").read_text())
    panggilan = [n for n in ast.walk(pohon) if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "E"]
    # G6-C (AT-2) — + `aset.sumber_hutang_tanpa_tagihan` (O6-5) dan `aset.susutkan_bulan_pelepasan` (14-AT-16); semua
    # tetap menulis tiga bidang konvensi.
    assert len(panggilan) == 5 + 2
    for n in panggilan:
        kw = {k.arg for k in n.keywords}
        assert {"bertanggal", "permission", "scopes"} <= kw, (n.args[0].value, kw)
    import config_registry as registry
    for k in ("aset.kategori", "aset.bulan_pertama", "aset.batas_tanggal_bulan_pertama", "aset.penyusutan_otomatis",
              "aset.tanggal_penyusutan_otomatis"):
        assert registry.require(k)["bertanggal"] is False


# ── m3 — FA-3/FA-4 membaca akun pemetaan per kelompok ───────────────────────────────────────────────────────────────
async def test_G3E2_R1_U6_integritas_fa3_fa4_akun_kelompok(klien, kepala_admin, db, siap, capsys):
    """KSC memetakan akun aset Kendaraan → 1-2210 dan akumulasi Kendaraan → 1-2910. Mobil 12 jt disusutkan Jan 2024
    (Dr 6-6000 / Cr 1-2910 250.000). FA-3 (Σ akumulasi aktif = saldo kredit akun akumulasi) dan FA-4 (Σ perolehan aktif =
    saldo debit akun aset) tetap lulus walau akunnya bukan 1-2900 / 1-2200."""
    from services import gl_mapping_service as glm
    await glm.set_mapping("aset.akun.kendaraan", KSC, "1-2210", "uji G3-E2 R1 aset", AKTOR_UJI)
    await glm.set_mapping("aset.akumulasi.kendaraan", KSC, "1-2910", "uji G3-E2 R1 akumulasi", AKTOR_UJI)
    try:
        r = await klien.post(URL, headers=kepala_admin, json=isi(name="Mobil R1", category="Kendaraan",
                                                                 acquisition_date="2024-01-10"))
        a = r.json()
        assert (a["gl_account_asset"], a["gl_account_acc_dep"]) == ("1-2210", "1-2910")
        assert (await susutkan(a["id"], "2024-01"))["posted"] == 1
    finally:
        await glm.reset_mapping("aset.akun.kendaraan", KSC, "pulihkan uji G3-E2", AKTOR_UJI)
        await glm.reset_mapping("aset.akumulasi.kendaraan", KSC, "pulihkan uji G3-E2", AKTOR_UJI)
    sys.path.insert(0, str(ROOT / "scripts"))
    vdi = importlib.import_module("verify_data_integrity")
    capsys.readouterr()
    await vdi.layer_fixed_asset_invariants(db)
    keluar = re.sub(r"\x1b\[[0-9;]*m", "", capsys.readouterr().out)
    baris = {k: [ln.strip() for ln in keluar.splitlines() if f"{k}:" in ln] for k in ("FA-3", "FA-4")}
    assert all(len(v) == 1 and v[0].startswith("[PASS]") for v in baris.values()), keluar
