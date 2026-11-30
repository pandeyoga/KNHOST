"""G2-D T9 (4a; audit 05-A5-3) — cadangan `or N` di pembaca pengaturan diganti bawaan registry (`02_STANDAR` §2.2).

Sembilan titik: `rnd_sample_service` (2×), `special_order_routing`, `rnd_kpi_service.weights`,
`period_unlock_service.request_unlock`, `interco_service.list_accounts`, `bank_recon_service.load_cfg`,
`finance_case_service.policy`, `ai_insights.scan`. Semua kunci itu ber-`min` ≥ 1 (0 tidak bisa disimpan) kecuali
`periode.max_days_after_close` (0 = tanpa batas, `_cfg_int` sudah tidak mengubah 0) dan
`antar_entitas.settlement_reminder_days` (bantuan kunci: "Isi 0 dibaca sistem sebagai 30 hari" — tetap, kini = bawaan).

U1 statik: literal cadangan lama hilang. U2 perilaku: nilai kosong (`value_of` → None) → bawaan registry; bawaan registry
diubah di proses uji → cadangan ikut (tidak ada angka kedua). Angka sama: bawaan registry = angka literal lama.
"""
from __future__ import annotations

from pathlib import Path

import pytest

import config_registry as registry

pytestmark = pytest.mark.anyio
BACKEND = Path(__file__).resolve().parents[1]

LAMA = {
    "services/rnd_sample_service.py": ['get("round_sla_days") or 7'],
    "services/special_order_routing.py": ['get("round_sla_days") or 7', "sla = 7"],
    "services/rnd_kpi_service.py": ['get("sla_escalate_admin_days") or 3', 'get("round_sla_days") or 7'],
    "services/period_unlock_service.py": ['"periode.max_days_after_close", entity_id, 7)'],
    "services/interco_service.py": ['settlement_reminder_days") or 30)'],
    "services/bank_recon_service.py": ['get("rule_learn_after") or 3', 'get("holding_max_age_days") or 7'],
    "services/finance_case_service.py": ['get("duplicate_window_days") or 7', 'get("sla_hours") or 24',
                                         'get("sla_hours_high") or 8'],
    "services/ai_insights.py": ['anomaly_drop_pct") or 30', 'anomaly_cover_days") or 14'],
}
#: Bawaan registry = angka cadangan lama (angka sama).
BAWAAN = {"rnd.round_sla_days": 7, "rnd.sla_escalate_admin_days": 3, "periode.max_days_after_close": 7,
          "antar_entitas.settlement_reminder_days": 30, "bank.rule_learn_after": 3, "bank.holding_max_age_days": 7,
          "case.duplicate_window_days": 7, "case.sla_hours": 24, "case.sla_hours_high": 8, "ai.anomaly_drop_pct": 30,
          "ai.anomaly_cover_days": 14}


def test_T9_U1_literal_cadangan_lama_hilang_dan_bawaan_sama():
    for berkas, pola in LAMA.items():
        teks = (BACKEND / berkas).read_text(encoding="utf-8")
        for p in pola:
            assert p not in teks, (berkas, p)
    for k, v in BAWAAN.items():
        assert registry.default_of(k) == v, k


async def test_T9_U2_nilai_kosong_memakai_bawaan_registry(monkeypatch):
    from services import bank_recon_service, finance_case_service, rnd_gate, rnd_kpi_service

    async def kosong(*_a, **_k):
        return None

    async def pol_kosong(*_a, **_k):
        return {}

    monkeypatch.setattr(rnd_gate, "policy", pol_kosong)
    monkeypatch.setattr(bank_recon_service, "value_of", kosong)
    monkeypatch.setattr(finance_case_service, "value_of", kosong)
    w = await rnd_kpi_service.weights("ent_ksc")
    assert (w["escalate_admin_days"], w["round_sla_days"]) == (3, 7)
    b = await bank_recon_service.load_cfg("ent_ksc")
    assert (b["learn_after"], b["holding_max_age_days"]) == (3, 7)
    c = await finance_case_service.policy("ent_ksc")
    assert (c["dup_window_days"], c["sla_hours"], c["sla_hours_high"]) == (7, 24, 8)
    # Bawaan registry diubah (hanya di proses uji) → cadangan ikut: tidak ada angka kedua di kode.
    for k, v in (("rnd.round_sla_days", 11), ("bank.holding_max_age_days", 12), ("case.duplicate_window_days", 13)):
        monkeypatch.setitem(registry.require(k), "default", v)
    assert (await rnd_kpi_service.weights("ent_ksc"))["round_sla_days"] == 11
    assert (await bank_recon_service.load_cfg("ent_ksc"))["holding_max_age_days"] == 12
    assert (await finance_case_service.policy("ent_ksc"))["dup_window_days"] == 13
