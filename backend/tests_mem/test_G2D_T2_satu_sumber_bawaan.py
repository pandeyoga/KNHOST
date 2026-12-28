"""G2-D T2 (4b; audit 05-A5-1, 05-A5-2, 14-PY-08) — bawaan pengaturan grup dan HR hanya di registry.

Dulu `services/config_service.py` (`DEFAULT_GLOBAL_SETTINGS`, 70 daun) dan `services/hr_service.py`
(`DEFAULT_HR_SETTINGS`: BPJS, PTKP, lembur, …) menulis ulang nilai yang juga ada di registry. Kini keduanya dibangun dari
daftar JALUR + `config_registry.default_of`. Uji pembukti "angka sama": hasil bangun = potret literal lama
(`data/potret_bawaan_sebelum_G2D.json`, diambil di BASIS 99bf0e7 sebelum perubahan). Tarif tidak berubah (H4).

Fixture sisip: dokumen `system_settings{scope:"global"|"hr"}` dihapus lalu dipulihkan (U4, U5).
"""
from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

import config_registry as registry
from services import config_service, hr_service

pytestmark = pytest.mark.anyio

BACKEND = Path(__file__).resolve().parents[1]
POTRET = json.loads((BACKEND / "tests_mem" / "data" / "potret_bawaan_sebelum_G2D.json").read_text(encoding="utf-8"))


def _assign_modul(berkas: str, nama: str) -> bool:
    pohon = ast.parse((BACKEND / berkas).read_text(encoding="utf-8"))
    for n in pohon.body:
        targets = n.targets if isinstance(n, ast.Assign) else [n.target] if isinstance(n, ast.AnnAssign) else []
        if any(isinstance(t, ast.Name) and t.id == nama for t in targets):
            return True
    return False


def test_T2_U1_bawaan_grup_sama_dengan_potret_literal():
    # 70 daun (68 sama dengan registry + `tax.pph_items` + `approval.extra_levels` yang diselaraskan U3).
    # Kunci baru sesudah potret, bukan nilai lama yang berubah: `ui.menu_produksi_sendiri` (U04, 28 Des 2026).
    assert config_service.bawaan_global() == POTRET["global"]
    assert config_service.DEFAULT_GLOBAL_SETTINGS == POTRET["global"]   # nama lama tetap ada (bootstrap, audit wiring)


def test_T2_U2_bawaan_hr_sama_dengan_potret_literal():
    # BPJS kes 1/4 %, plafon 12.000.000, JHT 2/3,7, JP 1/2, plafon JP 10.042.300, JKM 0,3, JKK I–V, PTKP TK0 54 jt …
    # K3 72 jt, lembur 1,5 × / 173 jam — tidak berubah, hanya dibaca dari registry.
    assert hr_service.bawaan_hr() == POTRET["hr"]
    from services.hr_service import DEFAULT_HR_SETTINGS   # pemanggil lama (bootstrap.seed_hr_foundation)
    assert DEFAULT_HR_SETTINGS == POTRET["hr"]


def test_T2_U3_registry_menyimpan_nilai_yang_berlaku_hari_ini():
    # Dua bawaan registry yang dulu berbeda dari literal (literal itulah yang disemai & digabung mesin):
    assert registry.default_of("tax.pph_items") == POTRET["global"]["tax"]["pph_items"]
    assert registry.default_of("approval.extra_levels") == POTRET["global"]["approval"]["extra_levels"]


def test_T2_U4_tidak_ada_literal_kedua_di_kode():
    assert not _assign_modul("services/config_service.py", "DEFAULT_GLOBAL_SETTINGS")
    assert not _assign_modul("services/hr_service.py", "DEFAULT_HR_SETTINGS")
    hr = (BACKEND / "services/hr_service.py").read_text(encoding="utf-8")
    for angka in ("10042300", "54000000", "72000000", "kes_rate_employer\": 4.0"):
        assert angka not in hr, angka
    assert "pph_final_pp23" not in (BACKEND / "services/config_service.py").read_text(encoding="utf-8")


def test_T2_U5_registry_satu_satunya_sumber(monkeypatch):
    # Mengubah bawaan registry (hanya di proses uji) langsung mengubah bawaan grup & HR — tidak ada salinan lain.
    monkeypatch.setitem(registry.require("hr.overtime.multiplier"), "default", 2.0)
    monkeypatch.setitem(registry.require("returns.customer_window_days"), "default", 30)
    assert hr_service.bawaan_hr()["overtime"]["multiplier"] == 2.0
    assert config_service.bawaan_global()["returns"]["customer_window_days"] == 30


async def test_T2_U6_semai_dan_pembaca_lama_memakai_bawaan(db):
    lama_g = await db.system_settings.find_one({"scope": "global"}, {"_id": 0})
    lama_h = await db.system_settings.find_one({"scope": "hr"}, {"_id": 0})
    try:
        await db.system_settings.delete_many({"scope": {"$in": ["global", "hr"]}})
        g = await config_service.get_global_settings()        # menyemai ulang dari bawaan
        for k, v in POTRET["global"].items():
            assert g[k] == v, k
        eff = await config_service.get_effective_settings()
        assert eff["tax"]["pph_items"] == POTRET["global"]["tax"]["pph_items"]
        assert eff["approval"]["extra_levels"] == POTRET["global"]["approval"]["extra_levels"]
        h = await hr_service.get_hr_settings()
        assert {k: h[k] for k in POTRET["hr"]} == POTRET["hr"]
    finally:
        await db.system_settings.delete_many({"scope": {"$in": ["global", "hr"]}})
        for d in (lama_g, lama_h):
            if d:
                await db.system_settings.insert_one(dict(d))
