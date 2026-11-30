"""G5-D T4 — hasil nyata N bulan sebagai pembanding Aturan Hasil (O12-1) + skor mitra per satuan (N10-07, N12-05).

Fixture: langkah celup yang sudah DITERIMA disisipkan langsung (fixture, bukan alur). Hitungan tangan (Pencelup, Jadi
Lurik, yard → yard, susut rencana 4 %):
  A (10 hari lalu)   bahan 1.000 yd · estimasi 960 · hasil 940 → kotor 960 ÷ 0,96 = 1.000
  B (3 bulan lalu)   bahan   500 yd · estimasi 480 · hasil 475 → kotor 500
  C (8 bulan lalu)   bahan   800 yd · estimasi 768 · hasil 700 → di luar jendela 6 bulan
  A + B: susut nyata = 1 − 1.415 ÷ 1.500 = 5,67 %; susut rencana = 1 − 1.440 ÷ 1.500 = 4 %.
  Jendela 1 bulan: hanya A → 1 − 940 ÷ 1.000 = 6 %.
  D (5 hari lalu, celup ber-kg, artikel lain) bahan 100 kg · estimasi 96 · hasil 90 → baris kg terpisah: 1 − 90 ÷ 100 = 10 %.
"""
import datetime

import pytest

from core_utils import now_iso
from g5d_bantu import KSC, aturan, buat_rantai, uid


def lalu(hari: int) -> str:
    return (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=hari)).isoformat()


def langkah(d, *, bahan, est, hasil, diterima, unit="yard", out=None, mitra="mC"):
    return {"seq": 1, "status": "received", "stage_code": "celup", "stage_label": "Celup (Dyeing)",
            "changes_stage": True, "makloon_id": d[mitra], "makloon_name": "Pencelup G5D",
            "input_product_id": d["p"], "input_unit": unit, "input_qty": bahan,
            "output_product_id": out or d["v"], "output_unit": unit, "expected_output_qty": est,
            "actual_output_qty": hasil, "shrinkage_pct": 4.0, "waste_pct": 4.0,
            "estimate": {"method": "gsm" if unit == "yard" else "same_unit"}, "received_at": diterima}


@pytest.fixture(scope="module")
async def rantai(db):
    d = await buat_rantai(db)
    d["vkg"], d["tplK"] = uid("prd"), uid("tpl")
    await db.product_templates.insert_one({"id": d["tplK"], "name": "Rajut Jadi G5D", "stage": "finished",
                                           "status": "active", "created_at": now_iso()})
    await db.products.insert_one({"id": d["vkg"], "sku": "G5D-VKG", "name": "Jadi kg", "stage": "finished",
                                  "base_unit": "kg", "template_id": d["tplK"], "status": "active"})
    spk = [langkah(d, bahan=1000, est=960, hasil=940, diterima=lalu(10)),
           langkah(d, bahan=500, est=480, hasil=475, diterima=lalu(91)),
           langkah(d, bahan=800, est=768, hasil=700, diterima=lalu(245)),
           langkah(d, bahan=100, est=96, hasil=90, diterima=lalu(5), unit="kg", out=d["vkg"])]
    for i, s in enumerate(spk):
        await db.makloon_orders.insert_one({"id": uid("mko"), "mko_number": f"KSC/MKO-G5D{i}", "entity_id": KSC,
                                            "status": "completed", "steps": [s], "created_at": now_iso()})
    # Mitra satu satuan (skor tidak berubah bentuk).
    await db.makloon_orders.insert_one({"id": uid("mko"), "mko_number": "KSC/MKO-G5D-B", "entity_id": KSC,
                                        "status": "completed", "created_at": now_iso(),
                                        "steps": [{**langkah(d, bahan=200, est=196, hasil=190, diterima=lalu(3),
                                                             mitra="mB"), "stage_code": "pfd"}]})
    return d


async def test_G5D_T4_U1_hasil_nyata_berbobot_per_satuan_dalam_jendela(klien, kepala_admin, rantai):
    d = rantai
    r = await klien.get("/api/makloon-hasil/realisasi", headers=kepala_admin, params={"stage_code": "celup"})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["bulan"] == 6
    rows = {(x["artikel_id"], x["satuan"]): x for x in j["items"]}
    yd = rows[(d["tplV"], "yard")]
    assert yd["langkah"] == 2 and yd["hasil"] == 1415 and yd["kotor"] == 1500
    assert yd["susut_rencana_pct"] == 4.0 and yd["susut_nyata_pct"] == 5.67
    kg = rows[(d["tplK"], "kg")]
    assert kg["langkah"] == 1 and kg["susut_nyata_pct"] == 10.0
    # Daftar aturan memuat pembanding yang cocok: aturan artikel × mitra = baris yard saja; aturan mitra (semua
    # artikel) mencampur yard + kg → per satuan, tanpa satu angka gabungan.
    await aturan(klien, kepala_admin, stage_code="celup", artikel_id=d["tplV"], makloon_id=d["mC"], susut_pct=4.5)
    await aturan(klien, kepala_admin, stage_code="celup", makloon_id=d["mC"], susut_pct=4)
    r = await klien.get("/api/makloon-hasil/aturan", headers=kepala_admin, params={"stage_code": "celup"})
    items = {x["tingkat"]: x for x in r.json()["items"]}
    assert items["mitra_artikel"]["pembanding"]["susut_nyata_pct"] == 5.67
    assert items["mitra_artikel"]["pembanding"]["langkah"] == 2
    campur = items["mitra_tahap"]["pembanding"]
    assert campur["susut_nyata_pct"] is None
    assert [(x["satuan"], x["susut_nyata_pct"]) for x in campur["per_satuan"]] == [("kg", 10.0), ("yard", 5.67)]


async def test_G5D_T4_U3_jendela_dari_pengaturan_pt(klien, kepala_admin, rantai):
    d = rantai
    r = await klien.put("/api/config/values", headers=kepala_admin, json={"items": [{
        "key": "makloon.realisasi_jendela_bulan", "value": 1, "scope_type": "entity", "scope_id": KSC,
        "reason": "uji G5-D"}]})
    assert r.status_code == 200, r.text
    r = await klien.get("/api/makloon-hasil/realisasi", headers=kepala_admin,
                        params={"stage_code": "celup", "artikel_id": d["tplV"]})
    j = r.json()
    assert j["bulan"] == 1 and [x["susut_nyata_pct"] for x in j["items"]] == [6.0]


async def test_G5D_T4_U2_skor_mitra_tidak_mencampur_satuan(klien, kepala_admin, rantai):
    d = rantai
    r = await klien.get(f"/api/makloons/{d['mC']}/scorecard", headers=kepala_admin)
    assert r.status_code == 200, r.text
    m = r.json()["metrics"]
    assert m["realized_yield"] is None and m["yield_attainment"] is None and m["satuan_campur"] is True
    assert [(x["satuan_bahan"], x["satuan_hasil"], x["langkah"]) for x in m["per_satuan"]] == [
        ("kg", "kg", 1), ("yard", "yard", 3)]
    yd = m["per_satuan"][1]
    assert yd["hasil_per_bahan"] == round(2115 / 2300, 4) and yd["capaian"] == round(2115 / 2208, 4)
    r = await klien.get(f"/api/makloons/{d['mB']}/scorecard", headers=kepala_admin)
    m = r.json()["metrics"]
    assert m["satuan_campur"] is False and m["realized_yield"] == 0.95 and m["yield_attainment"] == round(190 / 196, 4)
