"""G2-D T1 (4c, 08-IZ-08) — konvensi kunci Pusat Pengaturan: setiap kunci BARU menyebut izin pengubah, lingkup, dan
bertanggal atau tidak; penjaga INV-CFG-KONV menolak kunci baru yang mengandalkan bawaan diam-diam.

Statik (registry dimuat di proses uji) — tanpa HTTP. Garis dasar = kunci registry di BASIS `99bf0e7` yang belum menulis
ketiganya (`scripts/guardrails/data/konvensi_kunci_lama.json`); garis dasar hanya boleh menyusut.
"""
from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path

import config_registry as registry

ROOT = Path(__file__).resolve().parents[2]
PENJAGA = ROOT / "scripts" / "guardrails" / "verify_config_convention.py"


def _penjaga():
    spec = importlib.util.spec_from_file_location("verify_config_convention_g2d", PENJAGA)
    mod = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(PENJAGA.parent))
    spec.loader.exec_module(mod)
    return mod


def test_T1_U1_registry_mencatat_bidang_eksplisit():
    assert registry.KONVENSI == ("permission", "scopes", "bertanggal")
    # `kas.pd_terbuka_maks` (Kas & Bank 4) menulis permission + scopes, tidak menulis bertanggal.
    assert registry.eksplisit("kas.pd_terbuka_maks") >= {"permission", "scopes"}
    # PK-46 — kunci PPh 21 bertanggal menulis bertanggal=True.
    bertanggal = [e["key"] for e in registry.all_entries() if e["bertanggal"]]
    assert bertanggal and all("bertanggal" in registry.eksplisit(k) for k in bertanggal)
    # Kunci tak dikenal → KeyError (salah ketik ketahuan).
    try:
        registry.eksplisit("tidak.ada")
    except KeyError:
        pass
    else:
        raise AssertionError("kunci tak dikenal harus KeyError")


def test_T1_U2_kunci_baru_tanpa_konvensi_ditolak():
    g = _penjaga()
    # Kunci baru (tidak di garis dasar) yang tidak menulis izin → pelanggaran; menulis ketiganya → lolos.
    hasil = g.periksa({"x.baru": frozenset({"scopes", "bertanggal"}), "x.lengkap": frozenset(registry.KONVENSI)},
                      garis_dasar={})
    assert [k for k, _ in hasil] == ["x.baru"]
    assert "izin pengubah" in hasil[0][1]
    # Kunci lama di garis dasar boleh tetap kurang bidang yang tercatat; bila kurang bidang LAIN → pelanggaran.
    assert g.periksa({"x.lama": frozenset({"scopes"})}, garis_dasar={"x.lama": ["permission", "bertanggal"]}) == []
    hasil = g.periksa({"x.lama": frozenset()}, garis_dasar={"x.lama": ["permission", "bertanggal"]})
    assert [k for k, _ in hasil] == ["x.lama"] and "lingkup" in hasil[0][1]


def test_T1_U3_registry_nol_pelanggaran_dan_self_test():
    g = _penjaga()
    assert g.periksa(g.muat(), g.garis_dasar()) == []
    assert g.self_test() == 0


def test_T1_U4_garis_dasar_hanya_menyusut():
    g = _penjaga()
    dasar = g.garis_dasar()
    # Hitungan: 536 kunci di BASIS 99bf0e7; tiap butir garis dasar = kunci yang masih ada dan masih kurang bidang itu.
    assert dasar and len(dasar) <= 536
    usang = g.usang(g.muat(), dasar)
    assert usang == [], usang[:10]


def test_T1_U5_kunci_baru_G2D_menulis_ketiganya():
    dasar = _penjaga().garis_dasar()
    baru = [k for k in registry.keys() if k not in dasar]
    assert baru, "garis dasar memuat semua kunci — penjaga tidak menilai apa pun"
    for k in baru:
        assert registry.eksplisit(k) == frozenset(registry.KONVENSI), k


def test_T1_U6_penjaga_terdaftar_di_gate_statik():
    gate = (ROOT / "scripts" / "gate.sh").read_text(encoding="utf-8")
    assert "python scripts/guardrails/verify_config_convention.py --self-test" in gate
    assert re.search(r'"[^"]*INV-CFG-KONV[^"]*\|python scripts/guardrails/verify_config_convention.py"', gate)
    data = json.loads((ROOT / "scripts" / "guardrails" / "data" / "konvensi_kunci_lama.json").read_text("utf-8"))
    assert data["basis"] == "99bf0e7"
