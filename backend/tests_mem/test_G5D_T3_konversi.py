"""G5-D T3 — konversi berat ↔ panjang makloon: "yard per kg" artikel opsional (O12-3, menunggu MD).

Bawaan `makloon.konversi_berat_utama = gsm_lebar` = perilaku sebelum paket ini (gramasi × lebar dulu); yard per kg hanya
bila gramasi/lebar kosong. Hitungan tangan: 100 kg benang, susut 3 % → 97 kg × 6 yd/kg = 582 yd. Dengan GSM 120 × 1,5 m
(0,164592 kg/yd): 97 ÷ 0,164592 = 589,336 yd.
"""
import pytest

from core_utils import now_iso
from g5d_bantu import KG_YD, KSC, KSC2, buat_rantai, buat_spk, dekat, uid


@pytest.fixture(scope="module")
async def rantai(db):
    d = await buat_rantai(db)
    # Greige tanpa gramasi/lebar (artikel sendiri).
    d["tplG0"], d["g0"] = uid("tpl"), uid("prd")
    await db.product_templates.insert_one({"id": d["tplG0"], "name": "Greige Tanpa GSM G5D", "stage": "grey",
                                           "status": "active", "fabric_type": "woven", "created_at": now_iso()})
    await db.products.insert_one({"id": d["g0"], "sku": f"G5D-G0-{d['t']}", "name": "G5D greige tanpa gsm",
                                  "stage": "grey", "fabric_type": "woven", "gramasi": 0, "lebar": 0,
                                  "template_id": d["tplG0"], "base_unit": "yard", "status": "active",
                                  "created_at": now_iso()})
    return d


def tenun(d, out):
    return [{"stage_code": "tenun", "process_type": "tenun", "makloon_id": d["mA"], "output_product_id": out,
             "waste_pct": 3}]


async def test_G5D_T3_U3_tanpa_keduanya_tetap_tidak_bisa_dihitung(klien, kepala_admin, rantai):
    d = rantai
    o = await buat_spk(klien, kepala_admin, d, material=d["y"], qty=100, steps=tenun(d, d["g0"]))
    st = o["steps"][0]
    assert st["estimate"]["method"] == "unknown" and st["expected_output_qty"] == 0


async def test_G5D_T3_U1_yard_per_kg_artikel_dipakai_bila_gsm_kosong(klien, kepala_admin, db, rantai):
    """Artikel lama tanpa gramasi/lebar (Master Produk hari ini mewajibkan keduanya untuk greige woven, jadi kasus ini =
    data lama; isian disisipkan sebagai fixture)."""
    d = rantai
    await db.product_templates.update_one({"id": d["tplG0"]}, {"$set": {"yard_per_kg": 6}})
    o = await buat_spk(klien, kepala_admin, d, material=d["y"], qty=100, steps=tenun(d, d["g0"]))
    st = o["steps"][0]
    assert st["estimate"]["method"] == "yard_per_kg" and dekat(st["expected_output_qty"], 582.0)
    assert st["estimate"]["konversi"]["hasil"] == "yard_per_kg"
    assert any("6 yard per kg artikel" in ln for ln in st["estimate"]["explain"]), st["estimate"]["explain"]
    # Rencana mundur dari rute memakai rumus yang sama: faktor 0,97 × 6 = 5,82 yd per kg.
    from services import makloon_order_service as mos
    from services import contract_service as cs
    from services import uom_rules_service as uomr
    fx = await mos.step_forward_estimate({**tenun(d, d["g0"])[0]}, seq=1, input_pid=d["y"], input_qty=1000,
                                         entity_id=KSC, settings=await cs.get_settings(KSC),
                                         engine=await uomr.load_engine(KSC))
    assert dekat(fx["est"]["factor"], 5.82, 1e-6)


async def test_G5D_T3_U2_gsm_didahulukan_kecuali_pengaturan_pt(klien, kepala_admin, db, rantai):
    """Greige ber-GSM + artikel yard per kg 6: bawaan = GSM (589,34 yd); PT KSC diubah ke yard per kg → 582 yd; PT lain
    tetap gramasi × lebar."""
    from services import makloon_order_service as mos
    d = rantai
    r = await klien.patch(f"/api/product-templates/{d['tplG']}", headers=kepala_admin, json={"yard_per_kg": 6})
    assert r.status_code == 200, r.text
    o = await buat_spk(klien, kepala_admin, d, material=d["y"], qty=100, steps=tenun(d, d["g"]))
    assert o["steps"][0]["estimate"]["method"] == "gsm"
    assert dekat(o["steps"][0]["expected_output_qty"], 97 / KG_YD)
    r = await klien.put("/api/config/values", headers=kepala_admin, json={"items": [{
        "key": "makloon.konversi_berat_utama", "value": "yard_per_kg", "scope_type": "entity", "scope_id": KSC,
        "reason": "uji G5-D: MD memakai angka yard per kg"}]})
    assert r.status_code == 200, r.text
    assert await mos.konversi_berat(KSC) == "yard_per_kg" and await mos.konversi_berat(KSC2) == "gsm_lebar"
    o = await buat_spk(klien, kepala_admin, d, material=d["y"], qty=100, steps=tenun(d, d["g"]))
    assert o["steps"][0]["estimate"]["method"] == "yard_per_kg" and dekat(o["steps"][0]["expected_output_qty"], 582.0)
    r = await klien.put("/api/config/values", headers=kepala_admin, json={"items": [{
        "key": "makloon.konversi_berat_utama", "value": "gsm_lebar", "scope_type": "entity", "scope_id": KSC,
        "reason": "uji G5-D: kembali ke bawaan"}]})
    assert r.status_code == 200, r.text
