"""G2-fix (tinjauan akhir G2, makloon I1) — kain dasar varian = kain dasar induk sesudah MD membetulkan induk.

Generator varian menyalin kain dasar induk saat varian lahir (`base_fabric.FIELDS`), dan `article_chain_service.leluhur`
memperlakukan salinan itu sebagai "varian menimpa" (O11-1, pewarisan `product_variant_service`). Dulu `update_template`
tidak meneruskan perubahan kain dasar induk: sesudah MD membetulkan kain dasar induk (alur O11-4 "dilengkapi dulu"),
rute baru lolos (dibaca dari induk) tetapi SPK dari rencana rute itu ditolak `bukan_keluarga` di mode `block` (dibaca
dari salinan basi di varian), dan PFD lama yang salah justru lolos.

Kini perubahan kain dasar induk diteruskan ke varian yang MEWARISI-nya (salinan = kain dasar induk lama, atau kosong);
varian yang sengaja menimpa dengan kain dasar lain tetap. Dunia uji = fixture `test_G2E_rantai_artikel.dunia`.
"""
import pytest

from core_utils import now_iso
from tests_mem.test_G2E_rantai_artikel import (  # noqa: F401 — fixture modul ikut terdaftar di sini
    KSC, MODE, _bersih, artikel_baru, atur, dunia, uid)


async def _pfd_baru(db, dunia):
    """FIXTURE: PFD baru (kain dasar greige A) + satu varian."""
    tdn, dn = uid("tdn"), uid("dn")
    await db.product_templates.insert_one({"id": tdn, "name": "PFD Lurik Baru Uji", "stage": "pfd", "status": "active",
                                           "fabric_type": "woven", "gramasi": 120, "lebar": 1.5, "base_unit": "yard",
                                           "sku_prefix": f"G2FX{tdn[-4:].upper()}",
                                           "base_fabric_template_id": dunia["tga"], "created_at": now_iso()})
    await db.products.insert_one({"id": dn, "sku": f"G2FX-DN-{dn[-4:]}", "name": "PFD Lurik Baru varian", "stage": "pfd",
                                  "fabric_type": "woven", "gramasi": 120, "lebar": 1.5, "template_id": tdn,
                                  "base_unit": "yard", "base_fabric_template_id": dunia["tga"], "status": "active",
                                  "lifecycle": "produksi", "created_at": now_iso()})
    return tdn, dn


async def test_G2fix_M_I1a_induk_dibetulkan_rute_dan_spk_sepakat(klien, kepala_admin, db, dunia):
    from services import article_chain_service as chain
    tdn, dn = await _pfd_baru(db, dunia)
    t, v = await artikel_baru(db, dunia, base="tda")          # varian menyalin kain dasar induk (PFD lama)
    r = await klien.patch(f"/api/product-templates/{t}", headers=kepala_admin, json={"base_fabric_template_id": tdn})
    assert r.status_code == 200, r.text
    var = await db.products.find_one({"id": v}, {"_id": 0})
    assert (var["base_fabric_template_id"], var["base_fabric_name"]) == (tdn, "PFD Lurik Baru Uji"), var
    fam = await chain.leluhur(t, var)
    assert tdn in fam["ids"] and dunia["tga"] in fam["ids"] and dunia["tda"] not in fam["ids"], fam
    await atur(MODE, "block")
    body = {"name": "Celup baru", "steps": [
        {"kind": "makloon", "stage_code": "celup", "input_product_id": dn, "partner_id": dunia["mkC"]}]}
    r = await klien.post(f"/api/product-templates/{t}/routes", headers=kepala_admin, json=body)
    assert r.status_code == 200 and not r.json().get("warnings"), r.text
    p = await klien.get("/api/makloon-orders/plan-from-route", headers=kepala_admin, params={"product_id": v, "qty": 100})
    assert p.status_code == 200, p.text
    c = await klien.post("/api/makloon-orders/chain-check", headers=kepala_admin,
                         json={**p.json()["payload"], "entity_id": KSC})
    assert c.status_code == 200, c.text
    assert not [f for f in c.json()["findings"] if f["kind"] == "bukan_keluarga"], c.json()["findings"]
    # PFD LAMA (kain dasar yang salah) kini ditolak sebagai bukan keluarga
    lama = await chain.periksa_spk([{"seq": 1, "stage_code": "celup", "input_product_id": dunia["da"],
                                     "output_product_id": v}], final_pid=v, entity_id=KSC)
    assert any(f["kind"] == "bukan_keluarga" and f["product_id"] == dunia["da"] for f in lama["findings"]), lama


async def test_G2fix_M_I1b_varian_yang_menimpa_tetap(klien, kepala_admin, db, dunia):
    """Varian yang sengaja memakai kain dasar lain (≠ salinan induk) tidak ikut diubah; varian tanpa kain dasar ikut."""
    tdn, _ = await _pfd_baru(db, dunia)
    t, v = await artikel_baru(db, dunia, base="tda")
    timpa, kosong = uid("vtm"), uid("vks")
    for pid, base in ((timpa, dunia["tgb"]), (kosong, "")):
        await db.products.insert_one({"id": pid, "sku": f"G2FX-{pid[-5:].upper()}", "name": "varian lain",
                                      "stage": "finished", "template_id": t, "base_fabric_template_id": base,
                                      "status": "active", "created_at": now_iso()})
    r = await klien.patch(f"/api/product-templates/{t}", headers=kepala_admin, json={"base_fabric_template_id": tdn})
    assert r.status_code == 200, r.text
    got = {p["id"]: p.get("base_fabric_template_id") async for p in db.products.find({"template_id": t}, {"_id": 0})}
    assert got == {v: tdn, kosong: tdn, timpa: dunia["tgb"]}, got
    # mengosongkan kain dasar induk ikut mengosongkan varian pewaris (data belum lengkap terlihat di daftar O11-4)
    r = await klien.patch(f"/api/product-templates/{t}", headers=kepala_admin, json={"base_fabric_template_id": ""})
    assert r.status_code == 200, r.text
    got = {p["id"]: p.get("base_fabric_template_id") async for p in db.products.find({"template_id": t}, {"_id": 0})}
    assert got == {v: "", kosong: "", timpa: dunia["tgb"]}, got
