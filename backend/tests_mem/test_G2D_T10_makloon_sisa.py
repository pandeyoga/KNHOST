"""G2-D T10 (4a; audit 05-A4-1; keputusan pemilik O9-6) — batas nilai barang sisa makloon = `makloon.batas_nilai_sisa_pct`.

Dulu `wip_total * 0.95` tertulis di `makloon_order_service.receive_step`. Kini per PT (bawaan 95), dipotret di kemajuan
terima dan dicatat di langkah (`byproduct_value_cap_pct`). Kerangka SPK dari `test_MK0_makloon_cepat` (fixture `rantai`,
bahan benang 1.000 kg @ Rp 40.000 = Rp 40.000.000, kontrak tenun Rp 1.000/yd dari hasil).

Hitungan tangan (satu langkah tenun, hasil 5.000 yd, sisa benang 990 kg; sisa dinilai @ HPP bahan Rp 40.000):
  wip = bahan Rp 40.000.000 + jasa (5.000 × 1.000 = Rp 5.000.000; PPN/biaya lain tidak ada) = Rp 45.000.000;
  sisa mentah = 990 × 40.000 = Rp 39.600.000.
  bawaan 95 → batas 0,95 × 45.000.000 = 42.750.000 → sisa = Rp 39.600.000 (batas tidak mengikat; angka sama dengan rumus
  lama) · PT 50 → batas 22.500.000 → sisa = Rp 22.500.000, hasil = 45.000.000 − 22.500.000 = Rp 22.500.000.
Uji membandingkan dengan rumus di atas memakai nilai tersimpan langkah (output + sisa = wip) supaya tidak bergantung
pada rincian jasa yang tidak diuji di sini. Alur: SPK & kirim lewat API; terima lewat `receive_step` utuh.
"""
from __future__ import annotations

import pytest

from test_MK0_makloon_cepat import KSC, buat_spk, kirim, rantai, terima  # noqa: F401

pytestmark = pytest.mark.anyio


def _satu_langkah(d):
    return [{"stage_code": "tenun", "process_type": "tenun", "makloon_id": d["mA"], "contract_id": d["kA"],
             "output_product_id": d["g"]}]


async def _terima_dengan_sisa(klien, kepala_admin, db, d, sisa_kg: float) -> dict:
    from test_MK0_makloon_cepat import _filter_larik
    from services.makloon_order_service import receive_step
    o = await buat_spk(klien, kepala_admin, d, material=d["y"], qty=1000, steps=_satu_langkah(d))
    await db.makloon_orders.update_one({"id": o["id"], "steps.seq": 1},   # fixture: sisa bahan = produk benang itu
                                       {"$set": {"steps.$.byproduct_product_id": d["y"]}})
    await kirim(klien, kepala_admin, d, o["id"], 1)
    order = await db.makloon_orders.find_one({"id": o["id"]}, {"_id": 0, "target_warehouse_id": 1})
    with _filter_larik():
        await receive_step(o["id"], 1, {"actual_output_qty": 5000, "actual_byproduct_qty": sisa_kg,
                                        "output_warehouse_id": order["target_warehouse_id"],
                                        "rolls": [{"lot": f"LOT-G2DT10-{o['id'][-6:]}", "length": 5000, "grade": "A"}]},
                           actor_name="Uji G2-D T10")
    return (await db.makloon_orders.find_one({"id": o["id"]}, {"_id": 0}))["steps"][0]


async def test_T10_U1_bawaan_95_angka_sama(klien, kepala_admin, db, rantai):
    s = await _terima_dengan_sisa(klien, kepala_admin, db, rantai, 990)
    wip = round(s["output_value"] + s["byproduct_value"], 2)
    assert s["byproduct_value_cap_pct"] == 95.0
    assert s["byproduct_value"] == round(min(990 * 40_000.0, wip * 0.95), 2)   # rumus lama, persis
    assert (wip, s["byproduct_value"], s["output_value"]) == (45_000_000.0, 39_600_000.0, 5_400_000.0)


async def test_T10_U2_batas_pt_mengikat(klien, kepala_admin, db, rantai):
    from services import config_resolver as resolver
    await resolver.set_value("makloon.batas_nilai_sisa_pct", 50.0, scope_type="entity", scope_id=KSC,
                             reason="uji G2D T10 batas nilai sisa", actor="uji")
    try:
        s = await _terima_dengan_sisa(klien, kepala_admin, db, rantai, 990)
        wip = round(s["output_value"] + s["byproduct_value"], 2)
        assert s["byproduct_value_cap_pct"] == 50.0
        assert s["byproduct_value"] == round(wip * 0.5, 2) < 990 * 40_000.0
        assert s["output_value"] == round(wip - s["byproduct_value"], 2)
        assert (wip, s["byproduct_value"], s["output_value"]) == (45_000_000.0, 22_500_000.0, 22_500_000.0)
    finally:
        await resolver.set_value("makloon.batas_nilai_sisa_pct", 95.0, scope_type="entity", scope_id=KSC,
                                 reason="pulihkan uji G2D T10", actor="uji")
