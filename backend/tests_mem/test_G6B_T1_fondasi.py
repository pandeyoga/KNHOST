"""G6-B T1 (MK-2; laporan 15 §2.5-2/5/6, keputusan O9-2, O9-4, O9-5, O9-7) — fondasi: dua kunci pemetaan akun TANPA
bawaan (H4: akunnya tidak disebut keputusan → Finance memetakan), tiga pengaturan makloon per PT, dan bukti N9-10
(selisih harga benang di faktur PO tetap ke akun selisih pembelian — O9-7 "tetap seperti sekarang").
"""
import uuid

import pytest
from fastapi import HTTPException

from core_utils import now_iso

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"
ADMIN = {"name": "Uji G6-B", "id": "u_g6b"}


@pytest.fixture(autouse=True)
async def _bagan_akun(db):
    from services import gl_service as gl
    await gl.seed_default_coa()


async def test_G6B_T1_U1_kunci_pemetaan_tanpa_bawaan():
    from services import gl_mapping_service as glm
    from services import makloon_ap_service as ap
    for key in ("makloon.selisih_harga_jasa", "makloon.beban_susut_abnormal"):
        assert await glm.account_for(key, KSC) == ""
        with pytest.raises(HTTPException) as e:
            await ap.akun_wajib(key, KSC)
        assert e.value.status_code == 409
        assert "belum dipetakan" in e.value.detail and "Pemetaan Akun" in e.value.detail
    await glm.set_mapping("makloon.selisih_harga_jasa", KSC, "6-4000", "uji G6-B T1", ADMIN)
    try:
        assert await ap.akun_wajib("makloon.selisih_harga_jasa", KSC) == "6-4000"
        assert await glm.account_for("makloon.selisih_harga_jasa", "ent_lain") == ""   # PT lain tidak ikut
    finally:
        await glm.reset_mapping("makloon.selisih_harga_jasa", KSC, "pulihkan uji G6-B", ADMIN)


async def test_G6B_T1_U2_tiga_pengaturan_bawaan():
    import config_registry as reg
    from services.config_resolver import value_of
    harap = {"makloon.toleransi_selisih_faktur_pct": (0.0, True),
             "makloon.susut_di_atas_toleransi": ("ke_hpp", True),
             "makloon.posting_kiriman_sebagian": ("ditahan", False)}
    for key, (bawaan, bertanggal) in harap.items():
        e = reg.require(key)
        assert await value_of(key, {"entity_id": KSC}) == bawaan
        assert bool(e.get("bertanggal")) is bertanggal, key
        assert tuple(e["permission"]) == ("settings", "manage"), key
        assert tuple(e["scopes"]) == ("global", "entity"), key
        assert {"permission", "scopes", "bertanggal"} <= set(reg.eksplisit(key)), key


async def test_G6B_T1_U3_lapisan_pt_dan_nilai_tak_sah(klien, kepala_admin):
    from services import config_resolver as resolver
    put = {"items": [{"key": "makloon.susut_di_atas_toleransi", "value": "ke_beban", "scope_type": "entity",
                      "scope_id": KSC, "reason": "uji G6-B T1 lapisan PT"}]}
    r = await klien.put("/api/config/values", headers=kepala_admin, json=put)
    assert r.status_code == 200, r.text
    try:
        assert await resolver.value_of("makloon.susut_di_atas_toleransi", {"entity_id": KSC}) == "ke_beban"
        assert await resolver.value_of("makloon.susut_di_atas_toleransi", {"entity_id": "ent_kanda"}) == "ke_hpp"
        put["items"][0]["value"] = "x"
        r = await klien.put("/api/config/values", headers=kepala_admin, json=put)
        assert r.status_code == 400, r.text
        put["items"][0].update({"key": "makloon.toleransi_selisih_faktur_pct", "value": 50})
        r = await klien.put("/api/config/values", headers=kepala_admin, json=put)
        assert r.status_code == 400, r.text
    finally:
        await resolver.clear_layer("makloon.susut_di_atas_toleransi", scope_type="entity", scope_id=KSC, actor="uji",
                                   reason="pulihkan uji G6-B T1")


async def test_G6B_T1_U4_pemetaan_hanya_jenis_yang_sah():
    from services import gl_mapping_service as glm
    with pytest.raises(ValueError):   # 1-1300 = aset (persediaan) → bukan beban/pendapatan
        await glm.set_mapping("makloon.selisih_harga_jasa", KSC, "1-1300", "uji G6-B T1 jenis", ADMIN)
    with pytest.raises(ValueError):   # 4-9200 = pendapatan → beban susut hanya menerima akun beban
        await glm.set_mapping("makloon.beban_susut_abnormal", KSC, "4-9200", "uji G6-B T1 jenis", ADMIN)


async def test_G6B_T1_U6_N9_10_selisih_harga_benang_tetap_ke_akun_selisih(db):
    """O9-7 (tetap seperti sekarang) — bukti: faktur PO benang 1.100.000 atas GR/IR 1.000.000 (selisih 100.000) saat
    benangnya sudah di mitra: jurnal Dr 2-1150 1.000.000 + Dr akun selisih 100.000 / Cr 2-1100 1.100.000; biaya roll benang
    yang berstatus `subcon` tidak berubah (40.000)."""
    from services import gl_mapping_service as glm
    from services import gl_service as gl
    t = uuid.uuid4().hex[:6]
    rid, bid = f"roll_g6b_{t}", f"vb_g6b_{t}"
    await db.inventory_rolls.insert_one({"id": rid, "status": "subcon", "owner_entity_id": KSC, "unit_cost": 40_000.0,
                                         "length_remaining": 25.0, "bucket_ref": {"id": f"mko_g6b_{t}:1"}})
    await glm.set_mapping("pembelian.selisih_harga", KSC, "6-4000", "uji G6-B N9-10", ADMIN)
    try:
        je = await gl.post_vendor_bill({"id": bid, "bill_number": f"VB-{t}", "status": "posted", "entity_id": KSC,
                                        "po_id": f"po_{t}", "grand_total": 1_100_000.0, "ppn_amount": 0.0,
                                        "grir_amount": 1_000_000.0, "price_variance_amount": 100_000.0,
                                        "bill_date": now_iso(), "supplier_name": "Pemasok Benang"})
    finally:
        await glm.reset_mapping("pembelian.selisih_harga", KSC, "pulihkan uji G6-B N9-10", ADMIN)
    rows = {}
    for ln in je["lines"]:
        d, c = rows.get(ln["account_code"], (0.0, 0.0))
        rows[ln["account_code"]] = (d + float(ln.get("debit") or 0), c + float(ln.get("credit") or 0))
    assert rows == {"2-1150": (1_000_000.0, 0.0), "6-4000": (100_000.0, 0.0), "2-1100": (0.0, 1_100_000.0)}
    assert (await db.inventory_rolls.find_one({"id": rid}, {"_id": 0}))["unit_cost"] == 40_000.0
