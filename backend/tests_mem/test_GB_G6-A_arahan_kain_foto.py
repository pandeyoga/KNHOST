"""G6-A putaran 2 — isi pesanan khusus yang sampai ke pembuatnya: arahan (tercetak) dan catatan internal (tidak pernah
tercetak), kain mengikuti kain dasarnya, foto acuan warna di surat labdip, dan kategori desain yang tidak ditebak."""
import base64
import io

import pytest
from PIL import Image

from pembantu_g1h import KSC, uid
from pembantu_g6a import beli_dari_pr, dunia_beli, pesanan_beli, pr_siap
from pembantu_plg import pelanggan
from pembantu_rqc import larik_bertapis
from services import pdf_resolvers as cetak

pytestmark = pytest.mark.anyio
ARAHAN = "warna sedikit lebih tua dari contohnya"
INTERNAL = "pelanggan minta diskon, jangan sampai ke pemasok"


@pytest.fixture(autouse=True)
def simpanan(tmp_path, monkeypatch):
    from services import storage_service
    monkeypatch.setattr(storage_service, "STORAGE_DIR", tmp_path)
    with larik_bertapis():
        yield tmp_path


@pytest.fixture(scope="module")
async def d(db):
    d = await dunia_beli(db)
    d["cus"] = await pelanggan(db, nama="Toko Arahan G6A")
    d["rajut"], d["polos"] = uid("tplr"), uid("tplp")
    dasar = {"stage": "finished", "base_unit": "meter", "status": "active", "created_at": "2026-01-01T00:00:00+00:00"}
    await db.product_templates.insert_many([
        {**dasar, "id": d["rajut"], "name": "Rayon Spandek", "fabric_type": "knit", "gramasi": 230, "lebar": 1.75},
        {**dasar, "id": d["polos"], "name": "Induk belum lengkap", "fabric_type": "", "gramasi": None, "lebar": None}])
    return d


async def _pesan(klien, h, d, butir=None, **kw):
    isi = {"source_type": "customer_reference", "description": "Kain uji", "request_types": ["labdip"], "quantity": 100,
           "unit": "meter", "color_targets": [{"name": "Navy", "hex": "#1A2B3C"}], **(butir or {})}
    r = await klien.post("/api/special-orders", headers=h, json={
        "customer_id": d["cus"]["id"], "entity_id": KSC, "title": "Uji", "expected_delivery": "2027-06-30",
        "submit_for_approval": True, "items": [isi], **kw})
    assert r.status_code == 200, r.text
    return r.json()


async def _setujui(klien, h, od_id):
    r = await klien.post(f"/api/special-orders/{od_id}/approve", headers=h, json={"notes": ""})
    assert r.status_code == 200 and not r.json().get("routing_errors"), r.text


async def _sample(db, od):
    return await db.md_samples.find_one({"special_order_id": od["id"]}, {"_id": 0})


async def _foto(klien, h, od, nama="contoh.png", sisi=(1600, 900), item=""):
    buf = io.BytesIO()
    Image.new("RGB", sisi, "#7A1F2B").save(buf, "PNG")
    r = await klien.post(f"/api/special-orders/{od['id']}/references", headers=h, files={"file": (nama, buf.getvalue(), "image/png")},
                         data={"item_id": item})
    assert r.status_code == 200, r.text
    return r.json()


def _semua_teks(surat) -> str:
    return str({k: v for k, v in surat.items() if k != "images"})


# ═══ 1. Arahan untuk pembuat ═════════════════════════════════════════════════════════════════════════════════════════
async def test_arahan_sampai_ke_desain_rnd_dan_surat_catatan_internal_tidak_tercetak(klien, db, kepala_admin, d):
    od = await _pesan(klien, kepala_admin, d, {"request_types": ["printing", "labdip"]}, arahan=ARAHAN, notes=INTERNAL)
    assert (od["arahan"], od["notes"]) == (ARAHAN, INTERNAL)
    await _setujui(klien, kepala_admin, od["id"])
    dsr = await db.design_requests.find_one({"special_order_id": od["id"]}, {"_id": 0})
    smp = await _sample(db, od)
    spek = await db.md_specs.find_one({"id": smp["spec_id"]}, {"_id": 0})
    for teks in (dsr["brief"], smp["brief"], spek["notes"]):
        assert f"Arahan untuk pembuat: {ARAHAN}" in teks and f"Catatan internal: {INTERNAL}" in teks, teks
    surat = await cetak.resolve_md_sample_work_order(smp, db)
    assert ARAHAN in surat["notes"] and INTERNAL not in _semua_teks(surat)
    # Dokumen pesanan khusus ikut ditandatangani pelanggan: arahannya tercetak, catatan internalnya tidak.
    surat = await cetak.resolve_special_order(await db.special_orders.find_one({"id": od["id"]}, {"_id": 0}), db)
    assert ARAHAN in _semua_teks(surat) and INTERNAL not in _semua_teks(surat)


async def test_catatan_pesanan_lama_tetap_internal(klien, db, kepala_admin, d):
    """Pesanan sebelum ada kotak arahan: `notes`-nya tidak pernah pindah menjadi arahan dan tidak tercetak."""
    od = await _pesan(klien, kepala_admin, d, notes=INTERNAL)
    await db.special_orders.update_one({"id": od["id"]}, {"$unset": {"arahan": ""}})
    await _setujui(klien, kepala_admin, od["id"])
    smp = await _sample(db, od)
    assert INTERNAL in smp["brief"] and "Arahan untuk pembuat" not in smp["brief"]
    assert INTERNAL not in _semua_teks(await cetak.resolve_md_sample_work_order(smp, db))
    assert INTERNAL not in _semua_teks(await cetak.resolve_special_order(await db.special_orders.find_one({"id": od["id"]}, {"_id": 0}), db))


async def test_arahan_tercetak_di_po_dan_spk_makloon(klien, db, kepala_admin, d):
    od = await pesanan_beli(db, d)
    await db.special_orders.update_one({"id": od["id"]}, {"$set": {"arahan": ARAHAN, "notes": INTERNAL}})
    pr = await pr_siap(db, d, {**od, "arahan": ARAHAN, "notes": INTERNAL})
    r = await beli_dari_pr(klien, kepala_admin, d, pr["id"])
    assert r.status_code == 200, r.text
    po = await db.purchase_orders.find_one({"pr_id": pr["id"]}, {"_id": 0})
    surat = _semua_teks(await cetak.resolve_purchase_order(po, db))
    assert ARAHAN in surat and INTERNAL not in surat
    spk = {"id": uid("mko"), "mko_number": "KSC/MKO-1", "steps": [], "order_briefs": po["order_briefs"], "notes": "kirim bertahap"}
    surat = await cetak.resolve_makloon_spk(spk, db)
    assert ARAHAN in _semua_teks(surat) and INTERNAL not in _semua_teks(surat) and "kirim bertahap" in surat["notes"]


async def test_arahan_ikut_pesanan_ubah_motif(klien, db, kepala_admin, d):
    art = {"id": uid("dsg"), "code": f"G6A-{uid('x')[-4:]}", "title": "Kawung", "status": "approved", "version": 1, "approved_version": 1,
           "entity_id": KSC, "files": [], "created_at": "2026-01-01T00:00:00+00:00"}
    await db.design_gallery.insert_one(dict(art))
    od = await _pesan(klien, kepala_admin, d, {"source_type": "approved_artwork", "source_design_id": art["id"],
                                               "request_types": ["printing"], "color_targets": []}, submit_for_approval=False, arahan=ARAHAN)
    r = await klien.patch(f"/api/special-orders/{od['id']}", headers=kepala_admin, json={"arahan": "diganti lewat cara lama"})
    assert r.status_code == 410, r.text   # PP-02: tidak ada tombolnya
    r = await klien.post(f"/api/special-orders/{od['id']}/redesign", headers=kepala_admin, json={
        "item_id": od["items"][0]["id"], "reason": "motif diperbesar"})
    assert r.status_code == 200 and r.json()["arahan"] == ARAHAN, r.text


# ═══ 2. Kain mengikuti kain dasarnya ═════════════════════════════════════════════════════════════════════════════════
async def test_kain_dasar_rajut_sampai_ke_spesifikasi_dan_surat(klien, db, kepala_admin, d):
    """Induknya rajut 230 gsm lebar 1,75 m → spesifikasi R&D dan surat menulis rajut, 230 gsm, 175 cm."""
    od = await _pesan(klien, kepala_admin, d, {"source_type": "parent_product", "source_template_id": d["rajut"]})
    it = od["items"][0]
    assert (it["fabric_type"], it["gramasi"], it["lebar"]) == ("knit", 230, 175)
    await _setujui(klien, kepala_admin, od["id"])
    smp = await _sample(db, od)
    spek = await db.md_specs.find_one({"id": smp["spec_id"]}, {"_id": 0})
    assert (spek["target"]["fabric_type"], spek["target"]["gramasi"], spek["target"]["lebar"]) == ("knit", 230, 175)
    assert "Knit (rajut)" in smp["brief"] and "230 gsm" in smp["brief"] and "175 cm" in smp["brief"]
    surat = _semua_teks(await cetak.resolve_md_sample_work_order(smp, db))
    assert "knit" in surat.lower() and "woven" not in surat.lower() and "230" in surat and "175" in surat, surat


async def test_isian_kain_hanya_melengkapi_induk_yang_kosong(klien, db, kepala_admin, d):
    beda = {"fabric_type": "woven", "gramasi": 99, "lebar": 90}
    od = await _pesan(klien, kepala_admin, d, {"source_type": "parent_product", "source_template_id": d["rajut"], **beda})
    assert [od["items"][0][k] for k in beda] == ["knit", 230, 175]   # data induk yang terisi tidak bisa ditimpa dari form pesanan
    od = await _pesan(klien, kepala_admin, d, {"source_type": "parent_product", "source_template_id": d["polos"], **beda})
    assert [od["items"][0][k] for k in beda] == ["woven", 99, 90]


async def test_pesanan_lama_berkain_dasar_ikut_induknya(klien, db, kepala_admin, d):
    """Pesanan yang sudah tersimpan tanpa isian kain tetap mengambil kain dasarnya saat diteruskan ke R&D."""
    od = await _pesan(klien, kepala_admin, d, {"source_type": "parent_product", "source_template_id": d["rajut"]})
    await db.special_orders.update_one({"id": od["id"]}, {"$set": {"items.0.fabric_type": "", "items.0.gramasi": None, "items.0.lebar": None}})
    await _setujui(klien, kepala_admin, od["id"])
    spek = await db.md_specs.find_one({"id": (await _sample(db, od))["spec_id"]}, {"_id": 0})
    assert (spek["target"]["fabric_type"], spek["target"]["gramasi"], spek["target"]["lebar"]) == ("knit", 230, 175)


async def test_jenis_kain_belum_diketahui_tidak_ditulis_woven_di_surat(klien, db, kepala_admin, d):
    od = await _pesan(klien, kepala_admin, d)
    await _setujui(klien, kepala_admin, od["id"])
    smp = await _sample(db, od)
    surat = _semua_teks(await cetak.resolve_md_sample_work_order(smp, db)).lower()
    assert "woven" not in surat and "belum ditentukan" in surat, surat
    # R&D mengisi jenisnya → surat ikut
    from services import rnd_spec_service as spec
    await spec.patch_spec(smp["spec_id"], {"target": {"fabric_type": "knit"}}, "Uji")
    assert "knit" in _semua_teks(await cetak.resolve_md_sample_work_order(smp, db)).lower()


# ═══ 3. Foto acuan warna di surat labdip ═════════════════════════════════════════════════════════════════════════════
async def test_foto_acuan_ikut_di_surat_labdip(klien, db, kepala_admin, d):
    od = await _pesan(klien, kepala_admin, d, {"color_targets": [{"name": "Merah seperti foto"}]})
    await _foto(klien, kepala_admin, od, "Pak Budi 08123.png")
    await _setujui(klien, kepala_admin, od["id"])
    surat = await cetak.resolve_md_sample_work_order(await _sample(db, od), db)
    (gambar,) = surat["images"]
    jenis, isi = gambar["src"].split(";base64,")
    with Image.open(io.BytesIO(base64.b64decode(isi))) as im:
        assert jenis.startswith("data:image/") and max(im.size) <= 1200 and im.size[0] > im.size[1]
    assert "warna" in gambar["caption"].lower() and "Budi" not in gambar["caption"]   # nama berkas pelanggan tidak ikut keluar
    assert surat["swatches"] == []   # tanpa kotak putih kosong di samping fotonya


async def test_foto_tidak_terbaca_suratnya_tetap_terbit_dan_menyebutnya(klien, db, kepala_admin, d, simpanan):
    od = await _pesan(klien, kepala_admin, d, {"color_targets": [{"name": "Merah seperti foto"}]})
    await _foto(klien, kepala_admin, od)
    await _setujui(klien, kepala_admin, od["id"])
    for f in simpanan.rglob("*"):
        if f.is_file():
            f.unlink()
    surat = await cetak.resolve_md_sample_work_order(await _sample(db, od), db)
    assert surat["images"] == [] and "foto contohnya belum terbaca" in _semua_teks(surat).lower()


async def test_labdip_berkode_pantone_tidak_membawa_foto(klien, db, kepala_admin, d):
    od = await _pesan(klien, kepala_admin, d, {"color_targets": [{"name": "Navy", "pantone_code": "19-4052 TCX"}]})
    await _foto(klien, kepala_admin, od)
    await _setujui(klien, kepala_admin, od["id"])
    assert (await cetak.resolve_md_sample_work_order(await _sample(db, od), db))["images"] == []


# ═══ 9. Kategori desain ══════════════════════════════════════════════════════════════════════════════════════════════
async def test_kategori_desain_tidak_ditebak(klien, db, kepala_admin, d):
    """Dulu selalu kategori pertama di daftar. Kosong = tim desain yang menentukan; yang dipilih tetap ikut."""
    from services import design_studio_service as studio
    motif, gaya = (await studio.list_categories("pattern"))[-1]["code"], (await studio.list_categories("design"))[-1]["code"]
    for isi, harap in (({}, ("", "")), ({"pattern_category_code": motif, "design_category_code": gaya}, (motif, gaya))):
        od = await _pesan(klien, kepala_admin, d, {"request_types": ["printing"]}, **isi)
        await _setujui(klien, kepala_admin, od["id"])
        dsr = await db.design_requests.find_one({"special_order_id": od["id"]}, {"_id": 0})
        assert (dsr["category_code"], dsr["design_category_code"]) == harap
