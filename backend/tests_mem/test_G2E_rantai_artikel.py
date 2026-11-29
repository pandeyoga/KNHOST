"""G2-E (MK-3) — rantai artikel teratur: benang A → greige A → PFD/PFP A → jadi A.

Keputusan pemilik 29 Nov (§O11, `docs/keputusan/2026-11-29_DAFTAR_PERTANYAAN_TERBUKA.md`):
  * O11-1 — "A yang sama" = satu keluarga lewat isian kain dasar di master (jadi ← PFD/PFP ← greige ← benang).
  * O11-2 — satu greige boleh menjadi beberapa artikel jadi; satu artikel jadi boleh punya greige pengganti, asal
    terdaftar di master (isian baru "kain dasar pengganti" di induk).
  * O11-3 — SPK yang menyimpang dari rute boleh dengan alasan + izin khusus (`makloon_order.deviate_route`), tercatat.
  * O11-4 — produk lama tanpa tahap/kain dasar dilengkapi MD dulu; sistem menyiapkan daftar yang belum lengkap.

Dunia uji (fixture, disisipkan langsung): benang Y (kg) ← greige A, greige B, greige A2 (ketiganya kain dasar Y);
PFD A (kain dasar greige A); jadi A (kain dasar PFD A, kain dasar pengganti greige A2 — diisi lewat API induk). Tahap dari
Master Tahapan Proses (benih): tenun = benang→greige, pfd = greige→PFD, celup = PFD→jadi.
"""
import uuid

import pytest

from core_utils import now_iso

KSC = "ent_ksc"
LAIN = "ent_kanda"
MODE = "makloon.rantai_artikel"
TANPA_TAHAP = "makloon.tolak_produk_tanpa_tahap"


def uid(awalan: str) -> str:
    return f"{awalan}_g2e_{uuid.uuid4().hex[:8]}"


async def atur(key, value, entity_id=KSC):
    from services import config_resolver
    await config_resolver.set_value(key, value, scope_type="entity", scope_id=entity_id, actor="uji G2-E",
                                    reason="uji G2-E")


async def pulihkan():
    from services import config_resolver
    reg = __import__("config_registry")
    for k in (MODE, TANPA_TAHAP):
        for ent in (KSC, LAIN):
            await config_resolver.set_value(k, reg.require(k)["default"], scope_type="entity", scope_id=ent,
                                            actor="uji G2-E", reason="pulihkan")


@pytest.fixture(autouse=True)
async def _bersih():
    yield
    await pulihkan()


@pytest.fixture(scope="module")
async def dunia(db, klien, kepala_admin):
    ids = {k: uid(k) for k in ("ty", "tga", "tgb", "tga2", "tda", "tja", "tjb",
                               "y", "ga", "gb", "ga2", "da", "da2", "ja", "jb", "mkT", "mkP", "mkC", "wh")}
    await db.warehouses.insert_one({"id": ids["wh"], "code": f"G2E-{ids['wh'][-4:]}", "name": "Gudang Uji G2-E",
                                    "roles": ["storage"], "sharing_mode": "shared", "entity_ids": [], "active": True,
                                    "is_active": True, "zones": [], "created_at": now_iso()})
    induk = [("ty", "Benang 30s Uji", "yarn", ""), ("tga", "Greige Lurik Uji", "grey", "ty"),
             ("tgb", "Greige Polos Uji", "grey", "ty"), ("tga2", "Greige Lurik Super Uji", "grey", "ty"),
             ("tda", "PFD Lurik Uji", "pfd", "tga"), ("tja", "Jadi Lurik Merah Uji", "finished", "tda"),
             ("tjb", "Jadi Polos Biru Uji", "finished", "")]
    for k, nama, stage, base in induk:
        await db.product_templates.insert_one({
            "id": ids[k], "name": nama, "stage": stage, "fabric_type": "woven", "status": "active", "gramasi": 120,
            "lebar": 1.5, "yarn_count": "30" if stage == "yarn" else "", "yarn_count_system": "Ne" if stage == "yarn" else "",
            "sku_prefix": f"G2E{k.upper()}", "base_unit": "kg" if stage == "yarn" else "yard",
            "base_fabric_template_id": ids[base] if base else "", "base_fabric_name": "", "created_at": now_iso()})
    varian = [("y", "ty", "yarn", "kg"), ("ga", "tga", "grey", "yard"), ("gb", "tgb", "grey", "yard"),
              ("ga2", "tga2", "grey", "yard"), ("da", "tda", "pfd", "yard"), ("da2", "tda", "pfd", "yard"),
              ("ja", "tja", "finished", "yard"),
              ("jb", "tjb", "finished", "yard")]
    for k, t, stage, unit in varian:
        tpl = await db.product_templates.find_one({"id": ids[t]}, {"_id": 0})
        await db.products.insert_one({
            "id": ids[k], "sku": f"G2E-{k.upper()}-{ids[k][-4:]}", "name": f"{tpl['name']} varian", "stage": stage,
            "fabric_type": "woven", "gramasi": 120, "lebar": 1.5, "template_id": ids[t], "base_unit": unit,
            "base_fabric_template_id": tpl.get("base_fabric_template_id", ""), "status": "active",
            "lifecycle": "produksi", "created_at": now_iso()})
    await db.makloons.insert_many([
        {"id": ids["mkT"], "name": "Penenun Uji G2E", "process_types": ["tenun"], "entity_id": KSC, "status": "active"},
        {"id": ids["mkP"], "name": "Pretreat Uji G2E", "process_types": ["pre_treatment"], "entity_id": KSC,
         "status": "active"},
        {"id": ids["mkC"], "name": "Pencelup Uji G2E", "process_types": ["celup"], "entity_id": KSC,
         "status": "active"}])
    # O11-2 — greige pengganti jadi A didaftarkan lewat API induk (master), bukan disisipkan.
    r = await klien.patch(f"/api/product-templates/{ids['tja']}", headers=kepala_admin,
                          json={"base_fabric_alt_template_ids": [ids["tga2"]]})
    assert r.status_code == 200, r.text
    return ids


# ═══ Task 1 — fondasi: pengaturan, izin, kain dasar pengganti, pembaca keluarga ═══════════════════════════════════════

async def test_G2E_T1_U1_dua_kunci_terdaftar_bawaan_hari_ini(klien, kepala_admin):
    import config_registry as reg
    from services import config_resolver
    m, t = reg.require(MODE), reg.require(TANPA_TAHAP)
    assert (m["type"], m["default"], [o["value"] for o in m["options"]]) == ("enum", "off", ["off", "warn", "block"])
    assert (t["type"], t["default"]) == ("bool", False)
    assert tuple(m["permission"]) == ("makloon", "configure") == tuple(t["permission"])
    # Putaran t1_config: global → terbaca; lapisan PT hanya PT itu; nilai tak sah → 400.
    r = await klien.put("/api/config/values", headers=kepala_admin, json={"items": [
        {"key": MODE, "value": "warn", "scope_type": "global", "scope_id": "", "reason": "uji G2-E global"}]})
    assert r.status_code == 200, r.text
    try:
        assert await config_resolver.value_of(MODE, {"entity_id": LAIN}) == "warn"
    finally:
        await config_resolver.set_value(MODE, "off", scope_type="global", actor="uji", reason="pulihkan")
    r = await klien.put("/api/config/values", headers=kepala_admin, json={"items": [
        {"key": MODE, "value": "block", "scope_type": "entity", "scope_id": KSC, "reason": "uji G2-E PT"}]})
    assert r.status_code == 200, r.text
    assert await config_resolver.value_of(MODE, {"entity_id": KSC}) == "block"
    assert await config_resolver.value_of(MODE, {"entity_id": LAIN}) == "off"
    r = await klien.put("/api/config/values", headers=kepala_admin, json={"items": [
        {"key": MODE, "value": "galak", "scope_type": "entity", "scope_id": KSC, "reason": "uji G2-E salah"}]})
    assert r.status_code == 400, r.text


async def test_G2E_T1_U3_leluhur_transitif_dengan_pengganti(dunia):
    from services import article_chain_service as chain
    out = await chain.leluhur(dunia["tja"])
    assert out["filled"] is True
    assert out["ids"] == {dunia["tda"], dunia["tga"], dunia["ty"], dunia["tga2"]}
    assert dunia["tgb"] not in out["ids"]      # greige B satu benang dengan greige A, tetapi bukan keluarga jadi A
    kosong = await chain.leluhur(dunia["tjb"])
    assert kosong == {"ids": set(), "filled": False}


async def test_G2E_T1_U3b_leluhur_siklus_tidak_berulang(db):
    from services import article_chain_service as chain
    a, b = uid("tsa"), uid("tsb")
    await db.product_templates.insert_many([
        {"id": a, "name": "Siklus A", "stage": "grey", "status": "active", "base_fabric_template_id": b},
        {"id": b, "name": "Siklus B", "stage": "grey", "status": "active", "base_fabric_template_id": a}])
    out = await chain.leluhur(a)
    assert out["ids"] == {a, b}


async def test_G2E_T1_U4_induk_menyimpan_kain_dasar_pengganti(klien, kepala_admin, db, dunia):
    tpl = await db.product_templates.find_one({"id": dunia["tja"]}, {"_id": 0})
    assert tpl["base_fabric_alt_template_ids"] == [dunia["tga2"]]
    assert tpl["base_fabric_alts"] == [{"template_id": dunia["tga2"], "name": "Greige Lurik Super Uji",
                                        "sku_prefix": "G2ETGA2"}]
    for ids, pesan in (([dunia["tja"]], "induk itu sendiri"), ([dunia["tda"]], "sudah menjadi kain dasar utama"),
                       (["tidak_ada"], "tidak ditemukan")):
        r = await klien.patch(f"/api/product-templates/{dunia['tja']}", headers=kepala_admin,
                              json={"base_fabric_alt_template_ids": ids})
        assert r.status_code == 400, r.text
        assert pesan in r.json()["detail"]
    arsip = uid("tarc")
    await db.product_templates.insert_one({"id": arsip, "name": "Greige Arsip", "stage": "grey", "status": "archived"})
    r = await klien.patch(f"/api/product-templates/{dunia['tja']}", headers=kepala_admin,
                          json={"base_fabric_alt_template_ids": [arsip]})
    assert r.status_code == 400 and "diarsipkan" in r.json()["detail"]
    assert (await db.product_templates.find_one({"id": dunia["tja"]}, {"_id": 0}))["base_fabric_alt_template_ids"] == \
        [dunia["tga2"]]


async def test_G2E_T1_U5_ubah_induk_tanpa_isian_pengganti_tidak_menghapus(klien, kepala_admin, db, dunia):
    r = await klien.patch(f"/api/product-templates/{dunia['tja']}", headers=kepala_admin,
                          json={"description": "uji G2-E"})
    assert r.status_code == 200, r.text
    assert r.json()["base_fabric_alt_template_ids"] == [dunia["tga2"]]
    t = uid("tclr")
    await db.product_templates.insert_one({"id": t, "name": "Jadi Kosongkan", "stage": "finished", "status": "active",
                                           "fabric_type": "woven", "gramasi": 120, "lebar": 1.5,
                                           "base_fabric_alt_template_ids": [dunia["tga2"]],
                                           "base_fabric_alts": [{"template_id": dunia["tga2"]}]})
    r = await klien.patch(f"/api/product-templates/{t}", headers=kepala_admin, json={"base_fabric_alt_template_ids": []})
    assert r.status_code == 200, r.text
    assert r.json()["base_fabric_alt_template_ids"] == [] and r.json()["base_fabric_alts"] == []


async def test_G2E_T1_U6_kain_dasar_varian_menimpa_pengganti_dari_induk(db, dunia):
    from services import article_chain_service as chain
    v = uid("vov")
    await db.products.insert_one({"id": v, "sku": "G2E-VOV", "name": "Jadi A varian khusus", "stage": "finished",
                                  "template_id": dunia["tja"], "base_fabric_template_id": dunia["tgb"],
                                  "status": "active"})
    prod = await db.products.find_one({"id": v}, {"_id": 0})
    out = await chain.leluhur(dunia["tja"], product=prod)
    assert dunia["tgb"] in out["ids"] and dunia["tga2"] in out["ids"]   # kain dasar varian + pengganti induk
    assert dunia["tda"] not in out["ids"]                                 # kain dasar induk ditimpa varian
