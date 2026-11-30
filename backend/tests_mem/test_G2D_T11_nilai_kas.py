"""G2-D T11 (c7-6; audit 09-NL-05, 09-NL-06; keputusan pemilik M9 b) — nilai kas.

(a) Batas PD terbuka (`kas.pd_terbuka_maks`) satu angka GRUP — uji perilaku lengkap di `test_KB4_2_pd.py` U3/U16
    (diperbarui dengan komentar M9 b); di sini: lingkup & pembaca.
(b) Batas TOTAL kas keluar manual per hari (`kontrol.kas_keluar_manual.batas_harian`, bawaan 0 = mati):
    PT uji, batas per transaksi bawaan Rp 1.000.000 ("di atas" = lebih dari).
      bawaan 0 → kas Rp 600.000 + Rp 600.000 + Rp 600.000 (total Rp 1.800.000) → ketiganya langsung (perilaku lama);
      batas harian Rp 1.000.000 → kas 1 Rp 600.000 langsung (600.000 ≤ 1.000.000); kas 2 Rp 600.000 → total
      1.200.000 > 1.000.000 → pengajuan PKK, potret sebab `batas_harian`; kas batal tidak dihitung; PT lain tidak kena.
Alur lewat API `POST /api/cash-transactions`; rekening & PT uji = fixture.
"""
from __future__ import annotations

import itertools

import pytest

import config_registry as registry
from pembantu import AKTOR_UJI, pt_uji

pytestmark = pytest.mark.anyio
_urut = itertools.count(1)
K_HARIAN = "kontrol.kas_keluar_manual.batas_harian"


async def _pt_kas(klien, akun, sesi, peran_tanpa_acuan):
    from schemas_finance import BankAccountCreate
    from services import bank_service
    from services.entity_lifecycle_service import invalidate_status_cache
    eid = await pt_uji(f"G2DT11{next(_urut)}")
    rek = await bank_service.create_account(BankAccountCreate(name=f"BCA {eid}", account_type="bank", entity_id=eid,
                                                              opening_balance=50_000_000), AKTOR_UJI)
    invalidate_status_cache()
    rid = await peran_tanpa_acuan({"cash": ["view", "create"]}, label=f"G2D T11 Kas {eid}")
    u = await akun(rid, entitas=(eid,))
    return {"id": eid, "rek": rek["id"], "h": await sesi(u, entitas=eid)}


async def _kas(klien, pt, nominal):
    return await klien.post("/api/cash-transactions", headers=pt["h"], json={
        "cash_type": "kas_besar", "direction": "out", "amount": nominal, "category": "operasional",
        "description": f"uji G2D T11 {nominal}", "account_id": pt["rek"]})


async def _atur(key, nilai, eid):
    from services import config_resolver as resolver
    await resolver.set_value(key, nilai, scope_type="entity", scope_id=eid, reason="uji G2D T11", actor="uji")


def test_T11_U1_pd_satu_angka_grup():
    e = registry.require("kas.pd_terbuka_maks")
    assert (e["scopes"], e["default"]) == (["global"], 1)
    assert "gabungan semua PT" in e["help"]


async def test_T11_U2_bawaan_batas_harian_mati(klien, akun, sesi, peran_tanpa_acuan):
    assert registry.default_of(K_HARIAN) == 0
    pt = await _pt_kas(klien, akun, sesi, peran_tanpa_acuan)
    for _ in range(3):
        r = await _kas(klien, pt, 600_000)
        assert r.status_code == 200, r.text


async def test_T11_U3_batas_harian_menjadi_pengajuan(klien, db, akun, sesi, peran_tanpa_acuan):
    from services.cash_out_request_service import lewat_batas_harian
    pt = await _pt_kas(klien, akun, sesi, peran_tanpa_acuan)
    lain = await _pt_kas(klien, akun, sesi, peran_tanpa_acuan)
    await _atur(K_HARIAN, 1_000_000, pt["id"])
    r = await _kas(klien, pt, 600_000)
    assert r.status_code == 200, r.text
    kas1 = r.json()
    r = await _kas(klien, pt, 600_000)                         # total 1.200.000 > 1.000.000
    assert r.status_code == 202, r.text
    kp = r.json()["request"]["kontrol_potret"]
    assert (kp["aksi"], kp["dua_orang"], kp["sebab"], kp["nominal"]) == ("kas_keluar_manual", True, "batas_harian",
                                                                         600_000.0)
    # PT lain tidak ikut (bawaan 0).
    for _ in range(2):
        assert (await _kas(klien, lain, 600_000)).status_code == 200
    # Kas batal tidak dihitung: batalkan kas 1 → total 0 + 600.000 ≤ 1.000.000.
    await db.cash_transactions.update_one({"id": kas1["id"]}, {"$set": {"status": "void"}})   # fixture
    assert await lewat_batas_harian(pt["id"], 600_000) is False
    assert await lewat_batas_harian(pt["id"], 1_000_001) is True


async def test_T11_U4_skrip_lapor_isian_pt_pd(db):
    """Skrip mode lapor (H3): isian lapisan PT `kas.pd_terbuka_maks` yang tersimpan sebelum G2-D disebut, tidak ditulis."""
    import importlib.util
    from pathlib import Path
    p = Path(__file__).resolve().parents[2] / "scripts" / "blueprint" / "lapor_pd_terbuka_grup.py"
    spec = importlib.util.spec_from_file_location("lapor_pd_terbuka_grup", p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    await db.config_values.insert_one({"id": "cfgv_g2dt11", "key": "kas.pd_terbuka_maks", "value": 3,   # fixture lama
                                       "scope_type": "entity", "scope_id": "ent_kanda", "effective_from": "",
                                       "created_at": "2026-11-01T00:00:00+00:00"})
    sebelum = await db.config_values.count_documents({})
    hasil = await mod.lapor()
    assert hasil["nilai_grup"] == 1
    assert {"entity_id": "ent_kanda", "sumber": "config_values", "nilai": 3} in hasil["isian_pt"]
    assert await db.config_values.count_documents({}) == sebelum
