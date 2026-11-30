"""G3-E2 T6 — pindah antar-PT membawa metode (aset pengganti meneruskan metode, tarif, sisa kapasitas; akun akumulasi/
beban dari kelompok PT penerima) dan pengingat penyusutan memakai perkiraan mesin.

Persiapan (fixture): pemetaan `aset.sumber_hutang` → 2-1900 di kedua PT; jam dibekukan 15 Jan 2030. Aset & pindah lewat
API (alur). Akun 1-2910 dibuat sebagai fixture untuk pemetaan kelompok di PT penerima.
"""
import datetime as _dt
from types import SimpleNamespace

import pytest

from _aset_g3e2 import JT, KANDA, KSC, URL, isi, periode, siapkan_hutang, susutkan
from pembantu import AKTOR_UJI


@pytest.fixture(scope="module")
async def siap(db):
    await siapkan_hutang()
    from services import gl_service as gl
    await gl.create_account(SimpleNamespace(code="1-2910", name="Akumulasi Penyusutan Kendaraan", type="asset",
                                            parent_code="1-2000", is_postable=True, currency="IDR", description=""))
    return True


@pytest.fixture(autouse=True)
def jam_2030(monkeypatch):
    from services import book_date
    monkeypatch.setattr(book_date, "_sekarang", lambda: _dt.datetime(2030, 1, 15, 3, 0, tzinfo=_dt.timezone.utc))


async def _buat(klien, h, **kw):
    r = await klien.post(URL, headers=h, json=isi(**kw))
    assert r.status_code == 200, r.text
    return r.json()


async def _pindah(klien, h, aid, tanggal="2025-01-05"):
    r = await klien.post(f"{URL}/{aid}/transfer", headers=h,
                         json={"to_entity_id": KANDA, "reason": "dipakai produksi Kanda", "transfer_date": tanggal})
    assert r.status_code == 200, r.text
    return r.json()["new_asset"]


async def test_G3E2_T6_U1_pengingat_perkiraan_dari_mesin(klien, kepala_admin, db, siap, monkeypatch):
    """Dua aset aktif belum disusutkan Des 2029 (bulan lalu): garis lurus 12 jt/48 = 250.000 dan SMG 12 jt/48 =
    500.000 → perkiraan Rp 750.000; satu aset unit produksi tanpa pemakaian disebut menunggu pemakaian."""
    from services import alert_service as alerts
    for nama, m in (("GL pengingat", "straight_line"), ("SMG pengingat", "double_declining")):
        await _buat(klien, kepala_admin, name=nama, method=m, acquisition_date="2029-12-02")
    await _buat(klien, kepala_admin, name="UP pengingat", method="units_of_production", units_total=1000,
                acquisition_date="2029-12-02")
    tangkap = {}

    async def _notify(rid, eid, **kw):
        tangkap.update(kw)
        return [{"id": "n1"}]
    monkeypatch.setattr(alerts, "_period_prev_month", lambda: "2029-12")
    monkeypatch.setattr(alerts.policy, "notify", _notify)
    res = await alerts.job_depreciation_due()
    assert res["detail"] == "3 aset menunggu periode 2029-12"
    assert tangkap["body"] == ("3 aset aktif menunggu penyusutan (estimasi Rp 750.000); 1 aset unit produksi menunggu "
                               "pemakaian dicatat. Buka Kas & Aset → Aset Tetap → Jalankan Penyusutan Bulanan.")


async def test_G3E2_T6_U2_pindah_smg_sigma_dua_pt(klien, kepala_admin, db, siap):
    """SMG 12.000.000 / 48 bulan, 12 bulan di KSC (Σ 6.000.000) → pindah ke KANDA 5 Jan 2025 dengan nilai buku
    6.000.000. Aset pengganti: SMG, umur sisa 36 bulan, tarif 24/36 → bulan 1 = 6.000.000 × (2/3) / 12 = 333.333,33.
    Disusutkan 36 bulan di KANDA: Σ 6.000.000. Σ dua PT = 12.000.000 = perolehan − residu."""
    a = await _buat(klien, kepala_admin, name="Mesin SMG pindah", method="double_declining", acquisition_date="2024-01-10")
    for i in range(12):
        assert (await susutkan(a["id"], periode("2024-01", i)))["posted"] == 1
    b = await _pindah(klien, kepala_admin, a["id"])
    assert (b["method"], b["useful_life_months"], b["acquisition_cost"], b["monthly_depreciation"]) == \
        ("double_declining", 36, 6 * JT, 333333.33)
    assert (b["depreciation_start_period"], b["gl_account_acc_dep"], b["account_group"]) == ("2025-01", "1-2900",
                                                                                            "peralatan_mesin")
    for i in range(36):
        assert (await susutkan(b["id"], periode("2025-01", i), KANDA))["posted"] == 1
    kirim = await db.fin_depreciation_entries.find({"asset_id": a["id"]}, {"_id": 0}).to_list(100)
    terima = await db.fin_depreciation_entries.find({"asset_id": b["id"]}, {"_id": 0}).to_list(100)
    assert round(sum(e["amount"] for e in kirim), 2) == 6 * JT and round(sum(e["amount"] for e in terima), 2) == 6 * JT
    assert round(sum(e["amount"] for e in kirim + terima), 2) == 12 * JT


async def test_G3E2_T6_U3_pindah_unit_produksi_sisa_kapasitas(klien, kepala_admin, db, siap):
    """Unit produksi 10 jt, residu 1 jt, 90.000 jam; Jun 2024 dipakai 30.000 jam → 3.000.000. Pindah: pengganti
    unit produksi berkapasitas sisa 60.000 jam, basis 7.000.000, residu 1.000.000 → tarif 6.000.000 / 60.000 = 100."""
    a = await _buat(klien, kepala_admin, name="Tenun pindah", method="units_of_production", units_total=90_000,
                    unit_label="jam", acquisition_cost=10 * JT, salvage_value=1 * JT, useful_life_months=60,
                    acquisition_date="2024-06-03")
    r = await klien.post(f"{URL}/{a['id']}/usage", headers=kepala_admin, json={"period": "2024-06", "quantity": 30_000})
    assert r.status_code == 200, r.text
    assert (await susutkan(a["id"], "2024-06"))["posted"] == 1
    b = await _pindah(klien, kepala_admin, a["id"], tanggal="2024-07-02")
    assert (b["method"], b["units_total"], b["unit_label"], b["acquisition_cost"], b["salvage_value"]) == \
        ("units_of_production", 60_000.0, "jam", 7 * JT, 1 * JT)
    r = await klien.post(f"{URL}/{b['id']}/usage", headers={**kepala_admin, "X-Entity-Id": KANDA},
                         json={"period": "2024-07", "quantity": 1_000})
    assert r.status_code == 200, r.text
    assert (await susutkan(b["id"], "2024-07", KANDA))["posted"] == 1
    assert (await db.fin_depreciation_entries.find_one({"asset_id": b["id"], "period": "2024-07"}))["amount"] == 100000.0


async def test_G3E2_T6_U4_akun_kelompok_pt_penerima(klien, kepala_admin, db, siap):
    """KANDA memetakan akumulasi kelompok Kendaraan ke 1-2910 → aset pengganti Kendaraan di KANDA berakun 1-2910."""
    from services import gl_mapping_service as glm
    await glm.set_mapping("aset.akumulasi.kendaraan", KANDA, "1-2910", "uji G3-E2 penerima", AKTOR_UJI)
    try:
        a = await _buat(klien, kepala_admin, name="Mobil pindah", category="Kendaraan", acquisition_date="2024-01-10")
        assert (await susutkan(a["id"], "2024-01"))["posted"] == 1
        b = await _pindah(klien, kepala_admin, a["id"], tanggal="2024-02-02")
        assert (b["gl_account_acc_dep"], b["gl_accounts_fixed"], b["category"]) == ("1-2910", ["1-2910"], "Kendaraan")
    finally:
        await glm.reset_mapping("aset.akumulasi.kendaraan", KANDA, "pulihkan uji G3-E2", AKTOR_UJI)
