"""G2-fix (tinjauan akhir G2, makloon Minor 3 & 6).

* Minor 6 — `POST /makloon-wip/{id}/steps/{seq}/progress` dulu mengembalikan rincian SPK penuh (`material_value`,
  `costing`, nilai langkah) kepada pemegang `makloon_order.update` tanpa `costing.view`, padahal daftar posisi
  menyembunyikan nilainya. Kini jawaban = ringkasan langkah tanpa angka uang.
* Minor 3 — kunci G2-E/G2-F `makloon.rantai_artikel`, `makloon.tolak_produk_tanpa_tahap`,
  `makloon.peringatan_sebelum_tenggat_hari` menulis `bertanggal=` (+ izin, lingkup) dan keluar dari garis dasar
  INV-CFG-KONV; juga kunci G2-C1 `kontrol.satu_pemegang_boleh_sendiri` & `kontrol.selisih_kas.batas_nominal`.
"""
import json
from pathlib import Path

import pytest

from tests_mem.test_G2F_stok_wip_mitra import (  # noqa: F401 — fixture modul ikut terdaftar di sini
    KSC, buat_spk, kirim, langkah_ke, rantai, tiga_langkah)

ROOT = Path(__file__).resolve().parents[2]
UANG = {"material_value", "service_value", "output_value", "output_unit_cost", "absorbed_service_value",
        "byproduct_value", "costing", "tariff", "aux_cost", "unit_cost", "total_cost", "forecast"}


def _kunci_semua(x, out=None):
    out = set() if out is None else out
    if isinstance(x, dict):
        for k, v in x.items():
            out.add(k)
            _kunci_semua(v, out)
    elif isinstance(x, list):
        for v in x:
            _kunci_semua(v, out)
    return out


async def test_G2fix_M_m6_catat_progres_tanpa_nilai_uang(klien, kepala_admin, db, rantai, akun, sesi,
                                                       peran_tanpa_acuan):
    d = rantai
    o = await buat_spk(klien, kepala_admin, d, material=d["y"], qty=100.0, steps=tiga_langkah(d))
    await kirim(klien, kepala_admin, d, o["id"], 1)
    rid = await peran_tanpa_acuan({"makloon_order": ["view", "update"]}, label="Pencatat Progres G2-fix")
    h = await sesi(await akun(rid))
    r = await klien.post(f"/api/makloon-wip/{o['id']}/steps/1/progress", headers=h,
                         json={"progress_pct": 40, "note": "uji G2-fix"})
    assert r.status_code == 200, r.text
    j = r.json()
    assert not (_kunci_semua(j) & UANG), sorted(_kunci_semua(j) & UANG)
    s1 = langkah_ke(j, 1)
    assert (j["mko_id"], j["mko_number"], s1["progress_pct"], len(s1["progress_notes"])) == (
        o["id"], o["mko_number"], 40, 1), j


def test_G2fix_M_m3_kunci_baru_menulis_bertanggal_dan_keluar_garis_dasar():
    import config_registry as reg
    dasar = json.loads((ROOT / "scripts" / "guardrails" / "data" / "konvensi_kunci_lama.json").read_text())["kunci"]
    for k in ("makloon.rantai_artikel", "makloon.tolak_produk_tanpa_tahap", "makloon.peringatan_sebelum_tenggat_hari",
              "kontrol.satu_pemegang_boleh_sendiri", "kontrol.selisih_kas.batas_nominal"):
        assert {"permission", "scopes", "bertanggal"} <= set(reg.eksplisit(k)), (k, reg.eksplisit(k))
        assert reg.require(k)["bertanggal"] is False, k
        assert k not in dasar, k
