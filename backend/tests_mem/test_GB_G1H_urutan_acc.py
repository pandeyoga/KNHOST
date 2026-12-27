"""G1-H (X1-05) — memilih pemenang sekaligus ACC spesifikasi: semua diperiksa dulu, baru kontrak lahir dan sample terkunci.

Dulu satuan spesifikasi yang berbeda dari induknya menolak di tengah jalan: kontrak sudah aktif, sample terkunci (409)."""
import pytest

from core_utils import now_iso
from pembantu_g1h import KSC, buat_dunia, uid

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module")
async def d(db):
    return await buat_dunia(db)


async def _sample(db, d, *, satuan="yard", sku=True):
    """Spesifikasi draf (induk ber-yard) + labdip yang sudah ACC di pencelup A."""
    tpl, spec, smp = uid("tpl"), uid("spec"), uid("smp")
    await db.product_templates.insert_one({"id": tpl, "name": f"Artikel {tpl[-4:]}", "stage": "finished", "fabric_type": "woven",
                                           "base_unit": "yard", "status": "active", "created_at": now_iso()})
    await db.md_specs.insert_one({"id": spec, "number": f"KSC/SPEC-{spec[-4:]}", "title": "Kain uji", "status": "draft",
                                  "template_id": tpl, "entity_id": KSC, "base_unit": satuan, "timeline": [],
                                  **({"sku_hint": f"G1H-{spec[-6:].upper()}"} if sku else {}),
                                  "target": {"fabric_type": "woven", "stage": "finished", "gramasi": 150, "lebar": 150},
                                  "created_at": now_iso()})
    snap = {"supplier_id": d["a"], "supplier_name": "Pencelup A", "partner_kind": "makloon"}
    await db.md_samples.insert_one({
        "id": smp, "number": f"KSC/SMP-{smp[-4:]}", "title": "Labdip uji", "entity_id": KSC, "status": "in_progress",
        "sample_types": ["labdip"], "spec_id": spec, "unit": satuan, "timeline": [], "participants": [{**snap, "status": "invited", "rounds": 1}],
        "rounds": [{"id": uid("rnd"), "round_no": 1, **snap, "type_code": "labdip", "status": "assessed", "result": "acc", "score": 90}],
        "created_at": now_iso()})
    return {"tpl": tpl, "spec": spec, "smp": smp}


async def _putus(klien, h, s, d, **extra):
    return await klien.post(f"/api/rnd/samples/{s['smp']}/decide", headers=h, json={
        "supplier_id": d["a"], "reason_code": "mutu_terbaik", "price": 9000, "note": "pemenang", "approve_spec": True,
        "override_reason": "uji urutan tanpa uji wajib", **extra})


async def _keadaan(db, s):
    smp = await db.md_samples.find_one({"id": s["smp"]}, {"_id": 0})
    return {"status": smp["status"], "terkunci": "saga_lock" in smp, "warna": smp.get("color_target"),
            "kontrak": await db.supplier_contracts.count_documents({"sample_ref": smp["number"]}),
            "spec": (await db.md_specs.find_one({"id": s["spec"]}, {"_id": 0}))["status"],
            "produk": await db.products.count_documents({"template_id": s["tpl"]})}


BELUM = {"status": "in_progress", "terkunci": False, "warna": None, "kontrak": 0, "spec": "draft", "produk": 0}


async def test_satuan_beda_ditolak_sebelum_apa_pun_tersimpan(klien, kepala_admin, db, d):
    s = await _sample(db, d, satuan="meter")
    r = await _putus(klien, kepala_admin, s, d)
    assert r.status_code == 400, r.text
    pesan = r.json()["detail"]
    assert "Satuan" in pesan and "meter" in pesan and "yard" in pesan and "base_unit" not in pesan
    assert await _keadaan(db, s) == BELUM
    await db.md_specs.update_one({"id": s["spec"]}, {"$set": {"base_unit": "yard"}})   # diperbaiki → langsung bisa diputus
    r = await _putus(klien, kepala_admin, s, d)
    assert r.status_code == 200, r.text
    sesudah = await _keadaan(db, s)
    assert (sesudah["status"], sesudah["terkunci"], sesudah["kontrak"], sesudah["spec"], sesudah["produk"]) == \
        ("decided", False, 1, "approved", 1)


async def test_kombinasi_warna_sudah_ada_ditolak_di_muka(klien, kepala_admin, db, d):
    s = await _sample(db, d)
    hitam = {"variant_attrs": {"color": "Hitam"}, "variant_options": {"color": "HTM"}}
    await db.product_templates.update_one({"id": s["tpl"]}, {"$set": {"axes": [
        {"key": "color", "label": "Warna", "options": [{"code": "HTM", "label": "Hitam", "value": "HTM"}]}]}})
    await db.md_specs.update_one({"id": s["spec"]}, {"$set": hitam})
    await db.products.insert_one({"id": uid("v"), "sku": f"ADA-{s['tpl'][-5:]}", "name": "Sudah ada", "template_id": s["tpl"],
                                  "stage": "finished", "base_unit": "yard", "status": "active", "created_at": now_iso(), **hitam})
    r = await _putus(klien, kepala_admin, s, d)
    assert r.status_code == 409 and "Kombinasi" in r.text, r.text
    assert await _keadaan(db, s) == {**BELUM, "produk": 1}


@pytest.mark.parametrize("bentrok", ["sku", "kode_lama"])
async def test_sku_bentrok_ditolak_di_muka(klien, kepala_admin, db, d, bentrok):
    """Dulu 200: pemenang tercatat dan kontrak aktif, tetapi barangnya tidak pernah lahir."""
    s = await _sample(db, d)
    sku = f"PAKAI-{s['spec'][-6:].upper()}"
    await db.products.insert_one({"id": uid("v"), "name": "Produk lain", "stage": "finished", "base_unit": "yard", "status": "active",
                                  "created_at": now_iso(), **({"sku": sku} if bentrok == "sku" else {"sku": uid("BARU"), "kode_lama": [sku]})})
    r = await _putus(klien, kepala_admin, s, d, product_sku=sku)
    assert r.status_code == 400 and sku in r.json()["detail"] and "Belum ada yang disimpan" in r.json()["detail"], r.text
    assert await _keadaan(db, s) == BELUM
    r = await _putus(klien, kepala_admin, s, d, product_sku=f"{sku}-2")   # kode lain → langsung bisa diputus
    assert r.status_code == 200 and not r.json()["decision"].get("master_error"), r.text
    assert (await _keadaan(db, s))["produk"] == 1


async def test_kontrak_gagal_melepas_kunci(klien, kepala_admin, db, d):
    s = await _sample(db, d)
    r = await _putus(klien, kepala_admin, s, d, valid_to="2020-01-01")   # masa berlaku kontrak sudah lewat
    assert r.status_code == 400, r.text
    assert await _keadaan(db, s) == BELUM


async def test_spesifikasi_belum_lengkap_tetap_mencatat_pemenang(klien, kepala_admin, db, d):
    """Perilaku lama yang disengaja: kekurangan data spesifikasi tidak membatalkan keputusan pemenang; alasannya tercatat."""
    s = await _sample(db, d, sku=False)
    r = await _putus(klien, kepala_admin, s, d)
    assert r.status_code == 200, r.text
    dec = (await db.md_samples.find_one({"id": s["smp"]}, {"_id": 0}))["decision"]
    assert "Kode SKU" in dec["master_error"] and "contract_pending" in dec      # T-31: kontraknya menunggu barangnya
    assert (await _keadaan(db, s))["kontrak"] == 0


async def test_acc_gagal_sesudah_pemeriksaan_tidak_mengunci_sample(klien, kepala_admin, db, d, monkeypatch):
    """Keadaan berubah di antara pemeriksaan dan ACC: pemenangnya tetap tercatat utuh dan alasannya disimpan; kontraknya
    menunggu barangnya lahir (T-31), jadi tidak ada kontrak tanpa barang."""
    from fastapi import HTTPException
    from services import rnd_spec_service as specs
    s = await _sample(db, d)

    async def gagal(*_a, **_k):
        raise HTTPException(409, "Induk produk sudah diarsipkan.")
    monkeypatch.setattr(specs, "approve_spec", gagal)
    r = await _putus(klien, kepala_admin, s, d)
    assert r.status_code == 200, r.text
    k = await _keadaan(db, s)
    assert (k["status"], k["terkunci"], k["kontrak"]) == ("decided", False, 0)
    assert "diarsipkan" in (await db.md_samples.find_one({"id": s["smp"]}, {"_id": 0}))["decision"]["master_error"]


async def test_nilai_warna_baru_diperiksa_tanpa_menambah_ke_induk(klien, kepala_admin, db, d):
    s = await _sample(db, d, satuan="meter")
    await db.product_templates.update_one({"id": s["tpl"]}, {"$set": {"axes": [
        {"key": "color", "label": "Warna", "options": [{"code": "HTM", "label": "Hitam", "value": "HTM"}]}]}})
    await db.md_specs.update_one({"id": s["spec"]}, {"$set": {
        "new_axis_values": {"color": {"code": "UNG", "label": "Ungu"}}, "variant_options": {"color": "UNG"}, "variant_attrs": {"color": "Ungu"}}})
    assert (await _putus(klien, kepala_admin, s, d)).status_code == 400
    tpl = await db.product_templates.find_one({"id": s["tpl"]}, {"_id": 0})
    assert [o["code"] for o in tpl["axes"][0]["options"]] == ["HTM"]
    await db.md_specs.update_one({"id": s["spec"]}, {"$set": {"base_unit": "yard"}})
    r = await _putus(klien, kepala_admin, s, d)
    assert r.status_code == 200 and not r.json()["decision"].get("master_error"), r.text
    tpl = await db.product_templates.find_one({"id": s["tpl"]}, {"_id": 0})
    assert [o["code"] for o in tpl["axes"][0]["options"]] == ["HTM", "UNG"]


async def test_warna_labdip_bertaut_pantone_ikut_diperiksa(klien, kepala_admin, db, d):
    """Warna bebas di labdip menjadi warna Pustaka ber-Pantone sama; pemeriksaan memakai nama yang akan dipakai itu."""
    s = await _sample(db, d)
    pantone = f"19-{s['tpl'][-4:]} TCX".upper()
    await db.color_library.insert_one({"id": uid("col"), "code": f"KN-{s['tpl'][-4:]}", "name": "Merah Bata", "hex": "#8B3A2B",
                                       "pantone_code": pantone, "status": "active"})
    await db.product_templates.update_one({"id": s["tpl"]}, {"$set": {"axes": [
        {"key": "color", "label": "Warna", "options": [{"code": "MBT", "label": "Merah Bata", "value": "MBT"}]}]}})
    await db.md_samples.update_one({"id": s["smp"]}, {"$set": {"color_target": {"name": "merah tua", "hex": "#8B3A2A", "pantone_code": pantone}}})
    r = await _putus(klien, kepala_admin, s, d)
    assert r.status_code == 200 and not r.json()["decision"].get("master_error"), r.text
    p = await db.products.find_one({"template_id": s["tpl"]}, {"_id": 0})
    assert p["color_name"] == "Merah Bata"
