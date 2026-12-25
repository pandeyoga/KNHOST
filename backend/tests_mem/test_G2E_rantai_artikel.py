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
            "lifecycle": "produksi", "harga_pokok": 20_000, "created_at": now_iso()})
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


async def test_G2E_T1_U2_izin_menyimpang_dikenal_katalog():
    from access_modules import ACTION_LABEL, full_actions
    from permissions_config import DEFAULT_PERMISSIONS as D
    assert "deviate_route" in full_actions("makloon_order")
    # Admin & Manajer (pengawas yang hari ini memutus klaim makloon); Finance ikut lewat K-FIN-01 (setara Manajer).
    for peran in ("admin", "manager", "finance"):
        assert "deviate_route" in D[peran]["makloon_order"], peran
    for peran in ("sales", "warehouse", "warehouse_admin", "md"):
        assert "deviate_route" not in (D.get(peran, {}).get("makloon_order") or [])
    assert ACTION_LABEL["makloon_order.deviate_route"].startswith("Menyimpang dari rute")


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


# ═══ Task 2 — Rute Produk: R11 bersambung, R12 sekeluarga, R13 hasil milik artikel ═══════════════════════════════════

async def artikel_baru(db, dunia, *, base="tda", alts=(), nama="Jadi Uji Rute"):
    """Fixture: induk jadi baru (kain dasar `base`, pengganti `alts`) + satu varian — satu artikel per uji (rute pertama =
    utama, jadi uji tidak saling memengaruhi)."""
    t, v = uid("tjr"), uid("vjr")
    await db.product_templates.insert_one({
        "id": t, "name": f"{nama} {t[-4:]}", "stage": "finished", "fabric_type": "woven", "status": "active",
        "gramasi": 120, "lebar": 1.5, "base_unit": "yard", "sku_prefix": f"G2EJ{t[-4:].upper()}",
        "base_fabric_template_id": dunia[base] if base else "",
        "base_fabric_alt_template_ids": [dunia[a] for a in alts], "created_at": now_iso()})
    await db.products.insert_one({
        "id": v, "sku": f"G2EJ-{v[-5:].upper()}", "name": f"{nama} varian", "stage": "finished", "fabric_type": "woven",
        "gramasi": 120, "lebar": 1.5, "template_id": t, "base_unit": "yard",
        "base_fabric_template_id": dunia[base] if base else "", "status": "active", "lifecycle": "produksi",
        "created_at": now_iso()})
    return t, v


def rute_celup(d, *, greige="ga", pfd_hasil="da", pfd_bahan_celup=None, hasil_akhir=None, nama="Celup Lurik"):
    """Greige → PFD @ pretreat → celup @ pencelup → jadi."""
    langkah2 = {"kind": "makloon", "stage_code": "celup", "partner_id": d["mkC"]}
    if pfd_bahan_celup is not None:
        langkah2["input_product_id"] = d[pfd_bahan_celup]
    if hasil_akhir:
        langkah2["output_product_id"] = d[hasil_akhir]
    langkah1 = {"kind": "makloon", "stage_code": "pfd", "input_product_id": d[greige], "partner_id": d["mkP"]}
    if pfd_hasil:
        langkah1["output_product_id"] = d[pfd_hasil]
    return {"name": nama, "steps": [langkah1, langkah2]}


async def test_G2E_T2_U1_block_greige_bukan_keluarga_ditolak(klien, kepala_admin, db, dunia):
    t, _ = await artikel_baru(db, dunia)
    r = await klien.post(f"/api/product-templates/{t}/routes", headers=kepala_admin, json=rute_celup(dunia, greige="gb"))
    assert r.status_code == 200, r.text            # mode bawaan `off` — sama dengan hari ini
    assert r.json()["warnings"] == []
    await atur(MODE, "block")
    t2, _ = await artikel_baru(db, dunia)
    r = await klien.post(f"/api/product-templates/{t2}/routes", headers=kepala_admin, json=rute_celup(dunia, greige="gb"))
    assert r.status_code == 400, r.text
    d = r.json()["detail"]
    assert "Greige Polos Uji" in d and "bukan kain dasar atau kain dasar pengganti terdaftar" in d


async def test_G2E_T2_U2_R11_hasil_langkah_terisi_dari_bahan_berikutnya(klien, kepala_admin, db, dunia):
    """Layar Rute hanya mengisi BAHAN langkah makloon. Dulu hasil langkah 1 kosong → rencana SPK "Rute belum menyebut
    hasil langkah 1". Kini hasil langkah n = bahan langkah n+1 (semua mode, hanya melengkapi isian kosong)."""
    t, v = await artikel_baru(db, dunia)
    r = await klien.post(f"/api/product-templates/{t}/routes", headers=kepala_admin,
                         json=rute_celup(dunia, pfd_hasil=None, pfd_bahan_celup="da"))
    assert r.status_code == 200, r.text
    st = r.json()["steps"]
    assert st[0]["output_product_id"] == dunia["da"] and st[1]["input_product_id"] == dunia["da"]
    assert st[0]["output_product_label"].startswith("G2E-DA-")
    p = await klien.get("/api/makloon-orders/plan-from-route", headers=kepala_admin, params={"product_id": v, "qty": 100})
    assert p.status_code == 200 and p.json()["ready"] is True, p.text
    assert [s["output_product_id"] for s in p.json()["payload"]["steps"]] == [dunia["da"], v]


async def test_G2E_T2_U3_R11_hasil_beda_dengan_bahan_berikutnya(klien, kepala_admin, db, dunia):
    body = rute_celup(dunia, pfd_hasil="da", pfd_bahan_celup="da2")
    t, _ = await artikel_baru(db, dunia)
    r = await klien.post(f"/api/product-templates/{t}/routes", headers=kepala_admin, json=body)
    assert r.status_code == 200 and r.json()["warnings"] == [], r.text          # off
    await atur(MODE, "warn")
    t, _ = await artikel_baru(db, dunia)
    r = await klien.post(f"/api/product-templates/{t}/routes", headers=kepala_admin, json=body)
    assert r.status_code == 200, r.text
    assert any("tidak sama dengan hasil langkah 1" in w for w in r.json()["warnings"]), r.json()["warnings"]
    await atur(MODE, "block")
    t, _ = await artikel_baru(db, dunia)
    r = await klien.post(f"/api/product-templates/{t}/routes", headers=kepala_admin, json=body)
    assert r.status_code == 400 and "tidak sama dengan hasil langkah 1" in r.json()["detail"], r.text


async def test_G2E_T2_U4_R13_hasil_akhir_artikel_lain_ditolak(klien, kepala_admin, db, dunia):
    await atur(MODE, "block")
    t, _ = await artikel_baru(db, dunia)
    r = await klien.post(f"/api/product-templates/{t}/routes", headers=kepala_admin,
                         json=rute_celup(dunia, hasil_akhir="jb"))
    assert r.status_code == 400, r.text
    assert "bukan varian artikel ini" in r.json()["detail"]


async def test_G2E_T2_U5_pengganti_terdaftar_lolos_satu_benang_tidak(klien, kepala_admin, db, dunia):
    await atur(MODE, "block")
    t, _ = await artikel_baru(db, dunia, alts=("tga2",))
    r = await klien.post(f"/api/product-templates/{t}/routes", headers=kepala_admin, json=rute_celup(dunia, greige="ga2"))
    assert r.status_code == 200, r.text
    assert r.json()["warnings"] == []
    # Greige Polos dan Greige Lurik sama-sama dari Benang 30s — tetap bukan keluarga jadi ini (O11-1).
    t2, _ = await artikel_baru(db, dunia, alts=("tga2",))
    r = await klien.post(f"/api/product-templates/{t2}/routes", headers=kepala_admin, json=rute_celup(dunia, greige="gb"))
    assert r.status_code == 400, r.text


async def test_G2E_T2_U6_kain_dasar_kosong_tidak_menolak(klien, kepala_admin, db, dunia):
    await atur(MODE, "block")
    t, _ = await artikel_baru(db, dunia, base="")
    r = await klien.post(f"/api/product-templates/{t}/routes", headers=kepala_admin, json=rute_celup(dunia, greige="gb"))
    assert r.status_code == 200, r.text       # keluarga belum bisa diperiksa → masuk daftar "Data rantai artikel"


async def test_G2E_T2_U7_pembuat_rute_awal_melewati_usulan_tidak_sekeluarga(db, dunia):
    from scripts import mpt1_rute_awal as skrip
    await atur(MODE, "block")
    t, v = await artikel_baru(db, dunia)
    await db.process_recipes.insert_many([
        {"id": uid("rcp"), "name": "RA pfd salah", "process_type": "pre_treatment", "input_product_id": dunia["gb"],
         "input_stage": "grey", "output_product_id": dunia["da2"], "output_stage": "pfd",
         "default_makloon_id": dunia["mkP"], "entity_id": KSC, "status": "active"},
        {"id": uid("rcp"), "name": "RA celup", "process_type": "celup", "input_product_id": dunia["da2"],
         "input_stage": "pfd", "output_product_id": v, "output_stage": "finished", "default_makloon_id": dunia["mkC"],
         "entity_id": KSC, "status": "active"}])
    hasil = await skrip.jalankan(apply=True, entity_id=KSC, template_ids=[t])
    assert hasil["ditolak_aturan"] >= 1 and hasil["dibuat"] == 0, hasil
    assert await db.product_routes.count_documents({"template_id": t}) == 0


async def test_G2E_T2_U8_rnd_mitra_makloon_bahan_kain_dasar_lolos(db, dunia):
    """MP-T3 `ensure_rnd_makloon_route` di mode block: bahan = varian kain dasar spesifikasi → rute lahir dengan bahan."""
    from services import product_route_service as svc
    await atur(MODE, "block")
    t, v = await artikel_baru(db, dunia)
    rte = await svc.ensure_rnd_makloon_route(v, dunia["mkC"], "", "celup", KSC, "Uji", {"id": "smp", "number": "S-1"})
    assert rte and rte["steps"][0]["input_product_id"] == dunia["da"]


# ═══ Task 3 — SPK: ikut rute terdaftar & keluarga; menyimpang = alasan + izin, tercatat ════════════════════════════

async def artikel_berute(klien, kepala_admin, db, dunia, **kw):
    """Fixture artikel baru + rute utama lewat API (MP-T1): greige A → PFD @ pretreat → celup @ pencelup → jadi."""
    t, v = await artikel_baru(db, dunia, **kw)
    r = await klien.post(f"/api/product-templates/{t}/routes", headers=kepala_admin, json=rute_celup(dunia))
    assert r.status_code == 200, r.text
    return t, v, r.json()["id"]


def spk_celup(d, hasil, *, bahan="ga", mitra_celup="mkC", **extra):
    return {"mode": "process_only", "material_product_id": d[bahan], "material_qty": 100, "material_unit": "yard",
            "from_warehouse_id": d["wh"], "manual_material_reason": "uji G2-E", "purpose": {"kind": "stok"},
            "steps": [{"stage_code": "pfd", "process_type": "pre_treatment", "makloon_id": d["mkP"],
                       "output_product_id": d["da"]},
                      {"stage_code": "celup", "process_type": "celup", "makloon_id": d[mitra_celup],
                       "output_product_id": hasil}], **extra}


async def _peran(peran_tanpa_acuan, akun, sesi, izin, label):
    return await sesi(await akun(await peran_tanpa_acuan(izin, label=label)))


async def test_G2E_T3_U1_block_greige_b_tanpa_alasan_409(klien, kepala_admin, db, dunia):
    _, v, _ = await artikel_berute(klien, kepala_admin, db, dunia)
    await atur(MODE, "block")
    r = await klien.post("/api/makloon-orders", headers=kepala_admin, json=spk_celup(dunia, v, bahan="gb"))
    assert r.status_code == 409, r.text
    d = r.json()["detail"]
    assert "bukan kain dasar atau kain dasar pengganti terdaftar" in d and "tulis alasan" in d
    assert not await db.makloon_orders.find_one({"final_output_product_id": v}, {"_id": 1})


async def test_G2E_T3_U2_alasan_tanpa_izin_403(klien, kepala_admin, db, dunia, peran_tanpa_acuan, akun, sesi):
    _, v, _ = await artikel_berute(klien, kepala_admin, db, dunia)
    await atur(MODE, "block")
    h = await _peran(peran_tanpa_acuan, akun, sesi, {"makloon_order": ["view", "create"]}, "Buat SPK G2E")
    r = await klien.post("/api/makloon-orders", headers=h,
                         json=spk_celup(dunia, v, bahan="gb", route_reason="greige lurik habis"))
    assert r.status_code == 403, r.text
    d = r.json()["detail"]
    assert "Menyimpang dari rute artikel" in d and "deviate_route" not in d


async def test_G2E_T3_U3_alasan_dan_izin_tercatat(klien, kepala_admin, db, dunia, peran_tanpa_acuan, akun, sesi):
    _, v, _ = await artikel_berute(klien, kepala_admin, db, dunia)
    await atur(MODE, "block")
    h = await _peran(peran_tanpa_acuan, akun, sesi, {"makloon_order": ["view", "create", "deviate_route"]},
                     "Buat SPK Menyimpang G2E")
    r = await klien.post("/api/makloon-orders", headers=h,
                         json=spk_celup(dunia, v, bahan="gb", route_reason="greige lurik habis, pakai polos"))
    assert r.status_code == 200, r.text
    o = r.json()
    cc = o["chain_check"]
    assert cc["mode"] == "block" and [f["kind"] for f in cc["findings"]] == ["bukan_keluarga"]
    assert cc["deviation"]["reason"] == "greige lurik habis, pakai polos" and cc["deviation"]["by"]
    assert any(t["event"] == "route_deviation" and "greige lurik habis" in t["note"] for t in o["timeline"])
    jejak = await db.audit_logs.find_one({"action": "makloon_route_deviation", "entity_id": o["id"]}, {"_id": 0})
    assert jejak and jejak["after"]["reason"] == "greige lurik habis, pakai polos"


async def test_G2E_T3_U4_spk_dari_rencana_rute_dan_dari_tengah_rute_lolos(klien, kepala_admin, db, dunia):
    _, v, rid = await artikel_berute(klien, kepala_admin, db, dunia)
    await atur(MODE, "block")
    p = await klien.get("/api/makloon-orders/plan-from-route", headers=kepala_admin, params={"product_id": v, "qty": 95})
    assert p.status_code == 200 and p.json()["ready"] is True, p.text
    body = {**p.json()["payload"], "from_warehouse_id": dunia["wh"], "manual_material_reason": "uji G2-E",
            "purpose": {"kind": "stok"}}
    r = await klien.post("/api/makloon-orders", headers=kepala_admin, json=body)
    assert r.status_code == 200, r.text
    cc = r.json()["chain_check"]
    assert cc["findings"] == [] and cc["route_id"] == rid and cc["deviation"] is None
    # SPK mulai dari PFD di stok (ekor rute: celup saja) — mengikuti rute.
    r = await klien.post("/api/makloon-orders", headers=kepala_admin, json={
        "mode": "process_only", "material_product_id": dunia["da"], "material_qty": 50, "material_unit": "yard",
        "from_warehouse_id": dunia["wh"], "manual_material_reason": "uji G2-E", "purpose": {"kind": "stok"},
        "steps": [{"stage_code": "celup", "process_type": "celup", "makloon_id": dunia["mkC"], "output_product_id": v}]})
    assert r.status_code == 200, r.text
    assert r.json()["chain_check"]["findings"] == []


async def test_G2E_T3_U5_warn_mencatat_off_seperti_dulu(klien, kepala_admin, db, dunia):
    _, v, _ = await artikel_berute(klien, kepala_admin, db, dunia)
    r = await klien.post("/api/makloon-orders", headers=kepala_admin, json=spk_celup(dunia, v, bahan="gb"))
    assert r.status_code == 200, r.text
    assert "chain_check" not in r.json()                               # off — bentuk dokumen sama dengan hari ini
    assert not any("kain dasar" in w for w in r.json()["warnings"])
    await atur(MODE, "warn")
    r = await klien.post("/api/makloon-orders", headers=kepala_admin, json=spk_celup(dunia, v, bahan="gb"))
    assert r.status_code == 200, r.text
    o = r.json()
    assert o["chain_check"]["mode"] == "warn" and o["chain_check"]["findings"][0]["kind"] == "bukan_keluarga"
    assert any("bukan kain dasar atau kain dasar pengganti terdaftar" in w for w in o["warnings"])
    assert o["chain_check"]["deviation"] is None


async def test_G2E_T3_U6_tanpa_rute_dan_urutan_beda_rute(klien, kepala_admin, db, dunia):
    from services import article_chain_service as chain
    _, v_tanpa = await artikel_baru(db, dunia)
    await atur(MODE, "warn")
    r = await klien.post("/api/makloon-orders", headers=kepala_admin, json=spk_celup(dunia, v_tanpa))
    assert r.status_code == 200, r.text
    assert [f["kind"] for f in r.json()["chain_check"]["findings"]] == ["tanpa_rute"]
    _, v, _ = await artikel_berute(klien, kepala_admin, db, dunia)
    r = await klien.post("/api/makloon-orders", headers=kepala_admin, json={
        "mode": "process_only", "material_product_id": dunia["y"], "material_qty": 20, "material_unit": "kg",
        "from_warehouse_id": dunia["wh"], "manual_material_reason": "uji G2-E", "purpose": {"kind": "stok"},
        "steps": [{"stage_code": "tenun", "process_type": "tenun", "makloon_id": dunia["mkT"],
                   "output_product_id": dunia["ga"]},
                  {"stage_code": "pfd", "process_type": "pre_treatment", "makloon_id": dunia["mkP"],
                   "output_product_id": dunia["da"]},
                  {"stage_code": "celup", "process_type": "celup", "makloon_id": dunia["mkC"],
                   "output_product_id": v}]})
    assert r.status_code == 200, r.text
    f = r.json()["chain_check"]["findings"]
    assert [x["kind"] for x in f] == ["beda_rute"] and "tidak sama dengan rute terdaftar" in f[0]["message"]
    assert set(chain.MENYIMPANG) >= {x["kind"] for x in f}


async def test_G2E_T3_U7_pengganti_lolos_mitra_beda_keterangan(klien, kepala_admin, db, dunia):
    _, v, _ = await artikel_berute(klien, kepala_admin, db, dunia, alts=("tga2",))
    mk2 = uid("mkC2")
    await db.makloons.insert_one({"id": mk2, "name": "Pencelup Lain G2E", "process_types": ["celup"],
                                  "entity_id": KSC, "status": "active"})
    dunia_lain = {**dunia, "mkC2": mk2}
    await atur(MODE, "block")
    r = await klien.post("/api/makloon-orders", headers=kepala_admin,
                         json=spk_celup(dunia_lain, v, bahan="ga2", mitra_celup="mkC2"))
    assert r.status_code == 200, r.text
    cc = r.json()["chain_check"]
    assert cc["findings"] == [] and cc["deviation"] is None
    assert [i["kind"] for i in cc["info"]] == ["mitra_beda"] and "Pencelup Uji G2E" in cc["info"][0]["message"]


async def test_G2E_T3_U8_tolak_produk_tanpa_tahap(klien, kepala_admin, db, dunia):
    _, v, _ = await artikel_berute(klien, kepala_admin, db, dunia)
    g0 = uid("g0")
    await db.products.insert_one({"id": g0, "sku": "G2E-G0", "name": "Greige lama tanpa tahap", "stage": "",
                                  "template_id": dunia["tga"], "base_unit": "yard", "gramasi": 120, "lebar": 1.5,
                                  "status": "active", "harga_pokok": 20000})
    d = {**dunia, "g0": g0}
    r = await klien.post("/api/makloon-orders", headers=kepala_admin, json=spk_celup(d, v, bahan="g0"))
    assert r.status_code == 200, r.text                     # mati (bawaan) — lolos seperti hari ini
    await atur(TANPA_TAHAP, True)
    r = await klien.post("/api/makloon-orders", headers=kepala_admin, json=spk_celup(d, v, bahan="g0"))
    assert r.status_code == 400, r.text
    assert "G2E-G0" in r.json()["detail"] and "belum bertahap" in r.json()["detail"]


async def test_G2E_T3_U9_pt_lain_tidak_ikut(klien, kepala_admin, db, dunia):
    _, v, _ = await artikel_berute(klien, kepala_admin, db, dunia)
    await atur(MODE, "block", entity_id=KSC)
    r = await klien.post("/api/makloon-orders", headers=kepala_admin,
                         json=spk_celup(dunia, v, bahan="gb", entity_id=LAIN))
    assert r.status_code == 200, r.text
    assert r.json()["entity_id"] == LAIN and "chain_check" not in r.json()


async def test_G2E_T3_U10_realisasi_pr_membawa_izin_dan_alasan(klien, kepala_admin, db, dunia, monkeypatch):
    """Fixture: reservasi bahan PR → SPK diganti no-op — mongomock tidak mendukung array filters yang dipakai
    `material_reservation_service.transfer_to_mko` (bukan bagian yang diuji; jalurnya di MongoDB asli tidak berubah)."""
    from services import material_reservation_service as mres

    async def _tanpa_reservasi(*_a, **_k):
        return None
    for fn in ("reserve_for_pr", "transfer_to_mko", "reserve_for_mko"):
        monkeypatch.setattr(mres, fn, _tanpa_reservasi)
    t, v = await artikel_baru(db, dunia)
    rc = uid("rcp")
    await db.process_recipes.insert_one({"id": rc, "name": "PFD Lurik G2E", "process_type": "pre_treatment",
                                         "input_product_id": dunia["ga"], "input_stage": "grey",
                                         "output_product_id": dunia["da"], "output_stage": "pfd", "waste_pct": 0,
                                         "default_makloon_id": dunia["mkP"], "entity_id": KSC, "status": "active"})
    body_rute = rute_celup(dunia)
    body_rute["steps"][0]["recipe_id"] = rc        # realisasi otomatis tanpa Wizard butuh resep (DEC-07, aturan lama)
    r = await klien.post(f"/api/product-templates/{t}/routes", headers=kepala_admin, json=body_rute)
    assert r.status_code == 200, r.text
    await atur(MODE, "block")
    pr = uid("pr")
    await db.purchase_requisitions.insert_one({"id": pr, "number": f"KSC/PR-{pr[-4:]}", "entity_id": KSC,
                                               "warehouse_id": dunia["wh"], "status": "approved",
                                               "items": [{"line_no": 1, "product_id": v, "quantity": 95,
                                                          "unit": "yard", "fulfillment_mode": "makloon"},
                                                         {"line_no": 2, "product_id": v, "quantity": 40,
                                                          "unit": "yard", "fulfillment_mode": "makloon"}],
                                               "created_at": now_iso()})
    # Baris 1 — payload kosong = rencana rute (Pesanan Khusus memakai jalur yang sama): mengikuti rute.
    r = await klien.post(f"/api/purchase-requisitions/{pr}/realize-makloon", headers=kepala_admin,
                         json={"line_no": 1, "payload": {}})
    assert r.status_code == 200, r.text
    assert r.json()["makloon_order"]["chain_check"]["findings"] == []
    # Baris 2 — Wizard dari PR dengan greige B: alasan dari payload, izin dari aktor (Admin).
    body = spk_celup(dunia, v, bahan="gb", route_reason="greige lurik kosong")
    r = await klien.post(f"/api/purchase-requisitions/{pr}/realize-makloon", headers=kepala_admin,
                         json={"line_no": 2, "payload": {k: x for k, x in body.items() if k != "purpose"}})
    assert r.status_code == 200, r.text
    assert r.json()["makloon_order"]["chain_check"]["deviation"]["reason"] == "greige lurik kosong"


# ═══ Task 4 — pratinjau Wizard, daftar "Data rantai artikel", skrip lapor (H3) ═════════════════════════════════════

async def test_G2E_T4_U1_pratinjau_rantai_tanpa_menulis(klien, kepala_admin, db, dunia):
    _, v, rid = await artikel_berute(klien, kepala_admin, db, dunia)
    sebelum = await db.makloon_orders.count_documents({})
    await atur(MODE, "block")
    r = await klien.post("/api/makloon-orders/chain-check", headers=kepala_admin, json=spk_celup(dunia, v, bahan="gb"))
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["mode"] == "block" and [f["kind"] for f in j["findings"]] == ["bukan_keluarga"]
    assert j["needs_reason"] is True and j["can_deviate"] is True and j["needs_permission"] is False
    r = await klien.post("/api/makloon-orders/chain-check", headers=kepala_admin, json=spk_celup(dunia, v))
    assert r.status_code == 200 and r.json()["findings"] == [] and r.json()["route"]["id"] == rid, r.text
    assert r.json()["needs_reason"] is False
    assert await db.makloon_orders.count_documents({}) == sebelum
    # Mode off: temuan tetap dihitung (layar menampilkan data belum lengkap sebagai catatan), tidak ada yang diwajibkan.
    await atur(MODE, "off")
    r = await klien.post("/api/makloon-orders/chain-check", headers=kepala_admin, json=spk_celup(dunia, v, bahan="gb"))
    assert r.json()["mode"] == "off" and r.json()["findings"] and r.json()["needs_reason"] is False


async def test_G2E_T4_U2_daftar_data_rantai_belum_lengkap(klien, kepala_admin, db, dunia):
    # Fixture: (a) produk tanpa tahap; (b) induk jadi tanpa kain dasar yang dibuat lewat makloon (sumber restock makloon)
    # dan belum punya rute; (c) rute yang tidak sesuai kain dasar (disimpan saat mode off).
    p0 = uid("p0")
    await db.products.insert_one({"id": p0, "sku": "G2E-TANPA-TAHAP", "name": "Kain lama tanpa tahap", "stage": "",
                                  "status": "active", "template_id": ""})
    tb, _ = await artikel_baru(db, dunia, base="", nama="Jadi Tanpa Kain Dasar")
    await db.product_templates.update_one({"id": tb}, {"$set": {"restock_source": {"mode": "makloon"}}})
    ts, _ = await artikel_baru(db, dunia, nama="Jadi Rute Salah")
    r = await klien.post(f"/api/product-templates/{ts}/routes", headers=kepala_admin,
                         json=rute_celup(dunia, greige="gb", nama="Rute greige polos"))
    assert r.status_code == 200, r.text
    rid = r.json()["id"]
    j = (await klien.get("/api/product-routes/chain-gaps", headers=kepala_admin, params={"kind": "tanpa_tahap"})).json()
    hitung = {k["kind"]: k["count"] for k in j["kinds"]}
    assert set(hitung) == {"tanpa_tahap", "tanpa_kain_dasar", "tanpa_rute", "rute_tidak_sesuai"}
    assert j["kind"] == "tanpa_tahap" and j["total"] == hitung["tanpa_tahap"] >= 1
    semua = []
    off = 0
    while True:   # berhalaman — tidak dipotong diam-diam
        page = (await klien.get("/api/product-routes/chain-gaps", headers=kepala_admin,
                                params={"kind": "tanpa_tahap", "limit": 2, "offset": off})).json()
        semua += page["items"]
        off += 2
        if off >= page["total"]:
            break
    assert "G2E-TANPA-TAHAP" in {x["sku"] for x in semua} and len(semua) == j["total"]
    j = (await klien.get("/api/product-routes/chain-gaps", headers=kepala_admin,
                         params={"kind": "tanpa_kain_dasar", "limit": 500})).json()
    baris = next(x for x in j["items"] if x["template_id"] == tb)
    assert "sumber restock makloon" in baris["alasan"]
    j = (await klien.get("/api/product-routes/chain-gaps", headers=kepala_admin,
                         params={"kind": "tanpa_rute", "limit": 500})).json()
    assert tb in {x["template_id"] for x in j["items"]}
    j = (await klien.get("/api/product-routes/chain-gaps", headers=kepala_admin,
                         params={"kind": "rute_tidak_sesuai", "limit": 500})).json()
    baris = next(x for x in j["items"] if x["route_id"] == rid)
    assert baris["template_id"] == ts and any("bukan kain dasar" in m for m in baris["messages"])


async def test_G2E_T4_U3_daftar_berizin_lihat_produk(klien, akun, sesi, peran_tanpa_acuan, peran_manajer_kosong):
    boleh = await _peran(peran_tanpa_acuan, akun, sesi, {"product": ["view"]}, "Lihat Produk G2E")
    kosong = await sesi(await akun(await peran_manajer_kosong()))
    assert (await klien.get("/api/product-routes/chain-gaps", headers=boleh)).status_code == 200
    assert (await klien.get("/api/product-routes/chain-gaps", headers=kosong)).status_code == 403
    r = await klien.get("/api/product-routes/chain-gaps", headers=boleh, params={"kind": "ngawur"})
    assert r.status_code == 400


async def test_G2E_T4_U4_skrip_lapor_tidak_menulis(klien, kepala_admin, db, dunia):
    import importlib.util
    from pathlib import Path
    _, v, _ = await artikel_berute(klien, kepala_admin, db, dunia)
    r = await klien.post("/api/makloon-orders", headers=kepala_admin, json=spk_celup(dunia, v, bahan="gb"))
    assert r.status_code == 200, r.text                         # lahir saat mode off (data lama)
    mko = r.json()["mko_number"]
    await db.makloon_orders.update_one({"id": r.json()["id"]}, {"$set": {"status": "in_process"}})
    akar = Path(__file__).resolve().parents[2]
    spec = importlib.util.spec_from_file_location("cek_mk3", akar / "scripts" / "cek_data_2026_11_29_mk3_rantai_artikel.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    sebelum = {c: await db[c].count_documents({}) for c in ("makloon_orders", "product_routes", "products",
                                                            "product_templates", "audit_logs")}
    hasil = await mod.lapor(entity_id=KSC)
    pt = hasil["per_pt"][KSC]
    assert pt["spk_berjalan_diperiksa"] >= 1 and pt["tanpa_tahap"] >= 0
    langgar = {x["mko_number"]: x for x in pt["spk_berjalan_melanggar"]}
    assert mko in langgar and "bukan_keluarga" in langgar[mko]["kinds"]
    assert {c: await db[c].count_documents({}) for c in sebelum} == sebelum
