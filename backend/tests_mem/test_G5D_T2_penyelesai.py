"""G5-D T2 — satu penyelesai susut/yield/sisa (urutan sumber = pengaturan) untuk SPK, rencana mundur rute, pratinjau Wizard.

Rencana: docs/superpowers/plans/2026-11-29-g5-d-rumus-makloon.md (presedensi bawaan: kontrak ber-artikel > aturan mitra ×
artikel > kontrak umum > aturan mitra > aturan artikel > aturan tahap > resep > susut standar PT; isian langkah selalu
pertama). Hitungan tangan tenun: 100 kg benang, susut s → berat efektif 100 × (1 − s) kg ÷ 0,164592 kg/yd greige
(GSM 120 × lebar 1,5 m × 0,9144) = hasil yd.
"""
import pytest

from g5d_bantu import KG_YD, KSC, KSC2, aturan, buat_rantai, buat_spk, dekat, hari, kontrak, langkah_tenun, rute_jadi
from pembantu_batas import order_tanpa_batas


@pytest.fixture(scope="module")
async def rantai(db):
    return await buat_rantai(db)


def pemilih_lama(s, rcp, contract, settings):
    """Salinan `resolve_shrink_yield` di BASIS 4b17b80 (G1-D) — acuan "bawaan = perilaku hari ini"."""
    from core_utils import parse_decimal
    if s.get("waste_pct") not in (None, ""):
        shrink, src = parse_decimal(s.get("waste_pct")), "input langkah"
    elif contract and parse_decimal(contract.get("shrinkage_pct")) > 0:
        shrink, src = parse_decimal(contract.get("shrinkage_pct")), f"kontrak {contract.get('contract_number')}"
    elif rcp.get("waste_pct") not in (None, ""):
        shrink, src = parse_decimal(rcp.get("waste_pct")), "resep proses"
    else:
        shrink, src = parse_decimal(settings.get("default_shrinkage_pct")), "kebijakan global"
    yf = parse_decimal(s.get("yield_factor"))
    if yf <= 0 and contract:
        yf = parse_decimal(contract.get("yield_factor"))
    byp = parse_decimal(s.get("byproduct_pct")) or parse_decimal(rcp.get("byproduct_pct")) \
        or (parse_decimal(contract.get("byproduct_pct")) if contract else 0)
    return {"shrink": shrink, "shrink_src": src, "yield_factor": yf, "byproduct_pct": byp}


async def test_G5D_T2_U1_tabel_kosong_sama_dengan_perilaku_lama():
    """Tabel kasus (langkah × kontrak × resep × kebijakan) — pemilih baru dengan urutan bawaan registri dan tanpa aturan
    = pemilih lama, angka dan sumbernya."""
    from services import makloon_order_service as mos
    urutan = await mos.urutan_sumber_hasil(KSC)
    assert urutan == list(mos.SUMBER_HASIL)
    kontrak_isi = {"contract_number": "SCT-1", "shrinkage_pct": 4, "yield_factor": 0.9, "byproduct_pct": 2}
    kontrak_nol = {"contract_number": "SCT-0", "shrinkage_pct": 0, "yield_factor": 0, "byproduct_pct": 0}
    kontrak_art = {**kontrak_isi, "product_id": "prd_x", "contract_number": "SCT-A"}
    resep = {"waste_pct": 3, "byproduct_pct": 1.5}
    kasus = []
    for s in ({}, {"waste_pct": 6}, {"waste_pct": 0}, {"yield_factor": 1.1, "byproduct_pct": 5}):
        for k in (None, kontrak_isi, kontrak_nol, kontrak_art):
            for r in ({}, resep, {"waste_pct": ""}):
                kasus.append((s, r, k))
    for s, r, k in kasus:
        lama = pemilih_lama(s, r, k, {"default_shrinkage_pct": 1.25})
        baru = mos.resolve_shrink_yield(s, r, k, {"default_shrinkage_pct": 1.25}, aturan={}, urutan=urutan)
        assert {x: baru[x] for x in lama} == lama, (s, r, k, baru)


async def test_G5D_T2_U2_presedensi_bawaan_per_tahap_artikel_mitra(klien, kepala_admin, db, rantai):
    """Tenun greige Lurik oleh Penenun A — tiap tingkat yang lebih spesifik ditambahkan menimpa yang di bawahnya;
    Penenun lain tetap memakai aturan artikel."""
    d = rantai

    async def susut_spk(mitra="mA"):
        o = await buat_spk(klien, kepala_admin, d, material=d["y"], qty=100, steps=[langkah_tenun(d, mitra)])
        st = o["steps"][0]
        return st

    async def periksa(pct, tingkat, mitra="mA"):
        st = await susut_spk(mitra)
        assert st["shrinkage_pct"] == pct, (tingkat, st["shrinkage_source"])
        assert st["hasil_sumber"]["susut"]["tingkat"] == tingkat
        assert st["hasil_sumber"]["tanggal"] == hari()
        assert dekat(st["expected_output_qty"], 100 * (1 - pct / 100) / KG_YD), st["expected_output_qty"]
        return st

    st = await periksa(0.0, "kebijakan")                                     # tanpa aturan: susut standar PT 0 %
    assert st["shrinkage_source"] == "kebijakan global"
    await aturan(klien, kepala_admin, stage_code="tenun", susut_pct=2)
    st = await periksa(2.0, "tahap")                                         # 100 × 0,98 ÷ 0,164592 = 595,41 yd
    assert st["shrinkage_source"].startswith("aturan hasil Tenun") and "semua artikel" in st["shrinkage_source"]
    await aturan(klien, kepala_admin, stage_code="tenun", artikel_id=d["tplG"], susut_pct=3)
    st = await periksa(3.0, "artikel_tahap")                                 # 97 ÷ 0,164592 = 589,34 yd
    assert "Greige Lurik" in st["shrinkage_source"]
    await aturan(klien, kepala_admin, stage_code="tenun", makloon_id=d["mA"], susut_pct=4)
    await periksa(4.0, "mitra_tahap")
    await kontrak(db, d, "kA", mitra="mA", proses="tenun", susut=5)
    st = await periksa(5.0, "kontrak")                                       # kontrak mitra menimpa tabel (O12-1)
    assert st["shrinkage_source"] == f"kontrak KSC/SCT-kA-{d['t']}"
    await aturan(klien, kepala_admin, stage_code="tenun", artikel_id=d["tplG"], makloon_id=d["mA"], susut_pct=6)
    st = await periksa(6.0, "mitra_artikel")                                 # aturan mitra × artikel > kontrak umum
    rule_id = st["hasil_sumber"]["susut"]["rule_id"]
    assert rule_id and (await db.makloon_yield_rules.find_one({"id": rule_id}))["susut_pct"] == 6
    await kontrak(db, d, "kAg", mitra="mA", proses="tenun", susut=7, produk=d["g"])
    await periksa(7.0, "kontrak_artikel")                                    # kontrak yang menyebut barang hasil
    await periksa(3.0, "artikel_tahap", mitra="mA2")                         # mitra lain: aturan artikel


async def test_G5D_T2_U2b_sisa_dan_hasil_per_satuan_dari_aturan(klien, kepala_admin, db, rantai):
    """Aturan memuat barang sisa 2,5 % dan hasil per satuan 5,8 yd/kg (alasan) → estimasi memakai yield (bukan GSM):
    100 kg × 5,8 × (1 − 0,01) = 574,2 yd; sisa 2,5 kg. Tercatat sumbernya."""
    d = rantai
    await aturan(klien, kepala_admin, stage_code="tenun", artikel_id=d["tplG2"], susut_pct=1, sisa_pct=2.5,
                 yield_factor=5.8, alasan="angka penenun lama, gramasi belum dicek")
    o = await buat_spk(klien, kepala_admin, d, material=d["y"], qty=100,
                       steps=[{**langkah_tenun(d, "mA2"), "output_product_id": d["g2"]}])
    st = o["steps"][0]
    assert st["estimate"]["method"] == "yield_override" and dekat(st["expected_output_qty"], 574.2)
    assert st["byproduct_pct"] == 2.5 and dekat(st["expected_byproduct_qty"], 2.5)
    assert st["hasil_sumber"]["yield"]["tingkat"] == st["hasil_sumber"]["sisa"]["tingkat"] == "artikel_tahap"
    assert "gramasi belum dicek" in st["estimate"]["yield_reason"]


async def test_G5D_T2_U4_spk_memotret_aturan_pada_tanggalnya(klien, kepala_admin, db, rantai):
    """PFD Lurik di Pretreat (kontrak umum 2 %): aturan mitra × artikel 1 % sejak hari ini menimpa kontrak → SPK susut 1 %.
    Versi 9 % sejak besok: SPK tidak berubah, pembaca pada besok = 9. Versi 8 % hari ini (menggantikan): SPK baru 8 %,
    SPK lama tetap 1 %; estimasi ulang beruntun SPK lama (hasil tenun 500 yd) memakai potret 1 %: 500 × 0,99 = 495 yd."""
    from services import makloon_order_service as mos
    d = rantai
    await aturan(klien, kepala_admin, stage_code="pfd", artikel_id=d["tplP"], makloon_id=d["mB"], susut_pct=1)
    langkah = [langkah_tenun(d, "mA2"),
               {"stage_code": "pfd", "process_type": "pre_treatment", "makloon_id": d["mB"], "contract_id": d["kB"],
                "output_product_id": d["p"]}]
    lama = await buat_spk(klien, kepala_admin, d, material=d["y"], qty=100, steps=langkah)
    assert lama["steps"][1]["shrinkage_pct"] == 1.0
    await aturan(klien, kepala_admin, stage_code="pfd", artikel_id=d["tplP"], makloon_id=d["mB"], susut_pct=9,
                 berlaku_dari=hari(1))
    par = await mos.resolve_hasil({}, {}, None, {}, entity_id=KSC, stage_code="pfd", out_pid=d["p"],
                                  makloon_id=d["mB"], tanggal=hari(1))
    assert par["shrink"] == 9 and par["sumber"]["susut"]["berlaku_dari"] == hari(1)
    await aturan(klien, kepala_admin, stage_code="pfd", artikel_id=d["tplP"], makloon_id=d["mB"], susut_pct=8)
    baru = await buat_spk(klien, kepala_admin, d, material=d["y"], qty=100, steps=langkah)
    assert baru["steps"][1]["shrinkage_pct"] == 8.0
    doc = await db.makloon_orders.find_one({"id": lama["id"]}, {"_id": 0})
    assert doc["steps"][1]["shrinkage_pct"] == 1.0
    await mos._reestimate_next(doc, 1, 500.0)
    assert doc["steps"][1]["shrinkage_pct"] == 1.0 and dekat(doc["steps"][1]["expected_output_qty"], 495.0)


async def test_G5D_T2_U5_rencana_rute_dan_pratinjau_memakai_aturan_yang_sama(klien, kepala_admin, db, rantai):
    """Celup Jadi Lurik di Pencelup: kontrak umum 4 %, aturan mitra × artikel 6 % → rencana rute, SPK dari rencana, dan
    pratinjau Wizard semuanya 6 %; estimasi SPK dari rencana ≥ target 1.000 yd. Pratinjau dengan resep (tanpa kontrak &
    aturan) memakai susut resep — dulu "kebijakan global"."""
    d = rantai
    await rute_jadi(klien, kepala_admin, d)
    await aturan(klien, kepala_admin, stage_code="celup", artikel_id=d["tplV"], makloon_id=d["mC"], susut_pct=6)
    r = await klien.get("/api/makloon-orders/plan-from-route", headers=kepala_admin,
                        params={"product_id": d["v"], "qty": 1000})
    assert r.status_code == 200, r.text
    plan = r.json()
    assert plan["qty_ready"], plan
    assert any("susut 6%" in ln and "aturan hasil Celup" in ln for ln in plan["explain"]), plan["explain"]
    from g5d_bantu import roll
    await roll(db, d, d["y"], plan["payload"]["material_qty"])
    await order_tanpa_batas()
    r = await klien.post("/api/makloon-orders", headers=kepala_admin, json={
        **plan["payload"], "from_warehouse_id": d["wh"], "target_warehouse_id": d["wh"],
        "manual_material_reason": "uji G5-D rencana", "purpose": {"kind": "stok"}})
    assert r.status_code == 200, r.text
    spk = r.json()
    assert spk["steps"][2]["shrinkage_pct"] == 6.0
    assert 1000 <= spk["forecast"]["expected_finished_qty"] <= 1000.2
    r = await klien.post("/api/makloon-orders/estimate", headers=kepala_admin, json={
        "input_product_id": d["p"], "output_product_id": d["v"], "makloon_id": d["mC"], "stage_code": "celup",
        "input_qty": 100})
    assert r.status_code == 200, r.text
    pv = r.json()
    assert pv["shrinkage_pct"] == 6.0 and pv["shrinkage_source"] == spk["steps"][2]["shrinkage_source"]
    assert pv["hasil_sumber"]["susut"]["tingkat"] == "mitra_artikel"
    rid = "rcp_g5d_" + d["t"]
    await db.process_recipes.insert_one({"id": rid, "entity_id": KSC, "name": "Rajut G5D", "process_type": "rajut",
                                         "waste_pct": 3.5, "byproduct_pct": 0, "status": "active"})
    r = await klien.post("/api/makloon-orders/estimate", headers=kepala_admin, json={
        "input_product_id": d["y"], "output_product_id": d["g"], "stage_code": "rajut", "recipe_id": rid,
        "input_qty": 100})
    assert r.status_code == 200, r.text
    assert r.json()["shrinkage_pct"] == 3.5 and r.json()["shrinkage_source"] == "resep proses"


async def test_G5D_T2_U3_urutan_diubah_per_pt(klien, kepala_admin, db, rantai):
    """Urutan PT KSC diubah: aturan tahap paling atas → SPK tenun Penenun A memakai aturan tahap 2 % walau ada kontrak
    ber-artikel 7 % dan aturan mitra × artikel 6 % (U2). PT lain tetap urutan bawaan."""
    from services import makloon_order_service as mos
    d = rantai
    baru = ["tahap", "kontrak_artikel", "mitra_artikel", "kontrak", "mitra_tahap", "artikel_tahap", "resep"]
    r = await klien.put("/api/config/values", headers=kepala_admin, json={"items": [{
        "key": "makloon.urutan_sumber_hasil", "value": baru, "scope_type": "entity", "scope_id": KSC,
        "reason": "uji G5-D: aturan tahap didahulukan"}]})
    assert r.status_code == 200, r.text
    assert await mos.urutan_sumber_hasil(KSC) == baru
    assert await mos.urutan_sumber_hasil(KSC2) == list(mos.SUMBER_HASIL)
    o = await buat_spk(klien, kepala_admin, d, material=d["y"], qty=100, steps=[langkah_tenun(d)])
    assert o["steps"][0]["shrinkage_pct"] == 2.0 and o["steps"][0]["hasil_sumber"]["susut"]["tingkat"] == "tahap"
    r = await klien.put("/api/config/values", headers=kepala_admin, json={"items": [{
        "key": "makloon.urutan_sumber_hasil", "value": ["kontrak", "tahap", "sembarang"], "scope_type": "entity",
        "scope_id": KSC, "reason": "uji nilai tak sah"}]})
    assert r.status_code == 400, r.text
