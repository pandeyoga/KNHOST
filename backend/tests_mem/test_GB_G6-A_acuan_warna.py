"""G6-A — labdip dikirim ke pemasok bila ada ACUAN WARNA (Pantone, Pustaka, kode warna, atau foto), bukan wajib Pantone;
dan pesanan ubah motif membawa foto pesanan asalnya."""
import uuid

import pytest

from core_utils import now_iso
from pembantu_g1h import KSC, buat_dunia, uid
from pembantu_rqc import larik_bertapis

pytestmark = pytest.mark.anyio
PNG = b"\x89PNG\r\n\x1a\n" + b"foto uji G6-A"


@pytest.fixture(autouse=True)
def simpanan(tmp_path, monkeypatch):
    from services import storage_service
    monkeypatch.setattr(storage_service, "STORAGE_DIR", tmp_path)
    with larik_bertapis():
        yield tmp_path


@pytest.fixture(scope="module")
async def d(db):
    return await buat_dunia(db)


async def _sample(db, warna, **kw):
    smp = uid("smp")
    await db.md_samples.insert_one({
        "id": smp, "number": f"KSC/SMP-{smp[-4:]}", "title": "Labdip uji", "entity_id": KSC, "status": "draft",
        "sample_types": ["labdip"], "unit": "yard", "color_target": warna, "customer_id": "x", "participants": [], "rounds": [],
        "timeline": [], "created_at": now_iso(), **kw})
    return smp


async def _kirim(klien, h, smp, d):
    return await klien.post(f"/api/rnd/samples/{smp}/send", headers=h, json={"supplier_ids": [d["a"]]})


@pytest.mark.parametrize("warna", [
    {"color_id": "", "name": "Jingga", "hex": "#E65100", "pantone_code": "", "new_color": True},   # pemilih warna
    {"color_id": "", "name": "Navy", "hex": "", "pantone_code": "19-4052 TCX", "new_color": True},
], ids=["kode-warna", "pantone"])
async def test_labdip_terkirim_dengan_acuan_warna_bebas(klien, kepala_admin, db, d, warna):
    r = await _kirim(klien, kepala_admin, await _sample(db, warna), d)
    assert r.status_code == 200, r.text


async def test_labdip_terkirim_dengan_warna_pustaka_tanpa_pantone(klien, kepala_admin, db, d):
    c = {"id": uid("col"), "code": f"KN-{uuid.uuid4().hex[:5].upper()}", "name": "Hijau", "hex": "#2E7D32", "status": "active",
         "pantone_code": ""}
    await db.color_library.insert_one(dict(c))
    r = await _kirim(klien, kepala_admin, await _sample(db, {"color_id": c["id"], "code": c["code"]}), d)
    assert r.status_code == 200, r.text


async def test_labdip_terkirim_dengan_foto_pesanan_saja(klien, kepala_admin, db, d):
    foto = {"id": "f1", "filename": "swatch.png", "content_type": "image/png", "path": "x"}
    pola = {**foto, "filename": "pola.pdf", "content_type": "application/pdf"}
    tanpa_warna = {"color_id": "", "name": "Merah seperti foto", "hex": "", "pantone_code": ""}
    r = await _kirim(klien, kepala_admin, await _sample(db, tanpa_warna, order_briefs=[{"references": [foto]}]), d)
    assert r.status_code == 200, r.text
    r = await _kirim(klien, kepala_admin, await _sample(db, tanpa_warna, order_briefs=[{"references": [pola]}]), d)
    assert r.status_code == 400   # berkas PDF bukan foto warna


async def test_labdip_tanpa_acuan_warna_ditolak(klien, kepala_admin, db, d):
    r = await _kirim(klien, kepala_admin, await _sample(db, {"color_id": "", "name": "Merah tua", "hex": "", "pantone_code": ""}), d)
    assert r.status_code == 400 and "acuan warna" in r.json()["detail"] and "Pustaka" in r.json()["detail"], r.text


async def test_ubah_motif_membawa_foto_pesanan_asal(klien, kepala_admin, db, d):
    """Foto pesanan + foto barang yang diubah ikut (berkas yang sama); foto barang lain tidak."""
    from pembantu_plg import pelanggan
    cus = await pelanggan(db, nama="Toko Ubah Motif G6A")
    art = {"id": uid("dsg"), "code": "G6A-ART", "title": "Kawung", "status": "approved", "version": 1, "approved_version": 1,
           "entity_id": KSC, "files": [], "created_at": now_iso()}
    await db.design_gallery.insert_one(dict(art))
    butir = {"source_type": "approved_artwork", "source_design_id": art["id"], "request_types": ["printing"], "quantity": 10,
             "unit": "meter"}
    r = await klien.post("/api/special-orders", headers=kepala_admin, json={
        "customer_id": cus["id"], "entity_id": KSC, "title": "Kawung", "expected_delivery": "2027-06-30",
        "items": [{**butir, "description": "Satu", "source_template_id": d["tpl"]}, {**butir, "description": "Dua"}]})
    assert r.status_code == 200, r.text
    od = r.json()
    assert [i["source_template_id"] for i in od["items"]] == [d["tpl"], ""]   # motif jadi di atas kain dasar yang dipilih
    path = []
    for data in ({}, {"item_id": od["items"][0]["id"]}, {"item_id": od["items"][1]["id"]}):
        f = await klien.post(f"/api/special-orders/{od['id']}/references", headers=kepala_admin,
                             files={"file": ("swatch.png", PNG, "image/png")}, data=data)
        assert f.status_code == 200, f.text
        path.append(f.json()["path"])
    await db.special_orders.update_one({"id": od["id"]}, {"$set": {"status": "confirmed"}})
    r = await klien.post(f"/api/special-orders/{od['id']}/redesign", headers=kepala_admin,
                         json={"item_id": od["items"][0]["id"], "reason": "garis lebih tipis"})
    assert r.status_code == 200, r.text
    baru = await db.special_orders.find_one({"id": r.json()["id"]}, {"_id": 0})
    assert [x["path"] for x in baru["references"]] == path[:2]
    assert {x["item_id"] for x in baru["references"]} == {"", baru["items"][0]["id"]}
    assert baru["items"][0]["source_template_id"] == d["tpl"]   # yang berubah motifnya, bukan kainnya
    r = await klien.get(f"/api/special-orders/{baru['id']}/references/{baru['references'][0]['id']}", headers=kepala_admin)
    assert (r.status_code, r.content) == (200, PNG)
