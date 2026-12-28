"""T-31 — barang yang lahir dari labdip berwarna sama dengan labdipnya.

Dulu labdip "Biru Dongker" bisa di-ACC menjadi varian "Hitam" (jawabannya 200): barang di katalog bernama Hitam, padahal warna yang
diuji dan dibayar biru. Sekarang ditolak dengan menyebut kedua warnanya, sebelum kontrak lahir, dan bisa langsung dibetulkan.
Yang tetap sah: kode warnanya beda tetapi nama atau Pantone-nya sama, labdip tanpa nama warna, dan spesifikasi tanpa labdip."""
import pytest

from core_utils import now_iso
from pembantu_g1h import KSC, buat_dunia, uid

pytestmark = pytest.mark.anyio
SUMBU = [{"key": "color", "label": "Warna", "options": [{"code": "HTM", "label": "Hitam", "value": "HTM"},
                                                        {"code": "NVYX", "label": "Navy", "value": ""}]}]


@pytest.fixture(scope="module")
async def d(db):
    return await buat_dunia(db)


async def _isi(db, d, warna, *, varian="HTM", jenis=("labdip",), status="in_progress", induk=True, **spek):
    tpl, spec, smp = uid("tpl"), uid("spec"), uid("smp")
    nama = {"HTM": "Hitam", "NVYX": "Navy"}
    await db.product_templates.insert_one({"id": tpl, "name": f"Artikel {tpl[-4:]}", "stage": "finished", "fabric_type": "woven", "base_unit": "yard",
                                           "status": "active", "axes": SUMBU, "created_at": now_iso()})
    await db.md_specs.insert_one({
        "id": spec, "number": f"KSC/SPEC-{spec[-4:]}", "title": "Kain uji", "status": "draft", "entity_id": KSC, "base_unit": "yard", "timeline": [],
        "sku_hint": f"T31-{spec[-6:].upper()}", "target": {"fabric_type": "woven", "stage": "finished", "gramasi": 150, "lebar": 150},
        **({"template_id": tpl, "variant_options": {"color": varian}, "variant_attrs": {"color": nama[varian]}} if induk else {}),
        "color_target": warna, "created_at": now_iso(), **spek})
    snap = {"supplier_id": d["a"], "supplier_name": "Pencelup A", "partner_kind": "makloon"}
    await db.md_samples.insert_one({
        "id": smp, "number": f"KSC/SMP-{smp[-4:]}", "title": "Labdip uji", "entity_id": KSC, "status": status, "sample_types": list(jenis), "spec_id": spec,
        "unit": "yard", "timeline": [], "color_target": warna, "participants": [{**snap, "status": "invited", "rounds": 1}],
        "rounds": [{"id": uid("rnd"), "round_no": 1, **snap, "type_code": jenis[0], "status": "assessed", "result": "acc", "score": 90}], "created_at": now_iso()})
    return {"tpl": tpl, "spec": spec, "smp": smp}


async def _putus(klien, h, s, d, acc=True):
    return await klien.post(f"/api/rnd/samples/{s['smp']}/decide", headers=h, json={
        "supplier_id": d["a"], "reason_code": "mutu_terbaik", "price": 9000, "note": "pemenang", "approve_spec": acc, "override_reason": "uji warna tanpa uji wajib"})


async def _acc(klien, h, s):
    return await klien.post(f"/api/rnd/specs/{s['spec']}/approve", headers=h, json={"override_reason": "uji warna tanpa uji wajib"})


async def _barang(db, s):
    return await db.products.find({"template_id": s["tpl"]}, {"_id": 0}).to_list(10)


async def _pustaka(db, nama, pantone=""):
    c = {"id": uid("clr"), "code": f"KN-{uid('x')[-4:].upper()}-01", "name": nama, "hex": "#1F2A44", "pantone_code": pantone, "status": "active", "system": "KN"}
    await db.color_library.insert_one(dict(c))
    return c


BIRU = {"name": "Biru Dongker", "hex": "#1F2A44"}


def _menyebut_keduanya(r):
    return r.status_code == 400 and "Biru Dongker" in r.json()["detail"] and "Hitam" in r.json()["detail"]


async def test_pemenang_sekaligus_acc_ditolak_sebelum_kontrak_lahir(klien, kepala_admin, db, d):
    s = await _isi(db, d, BIRU)
    r = await _putus(klien, kepala_admin, s, d)
    assert _menyebut_keduanya(r) and "Belum ada yang disimpan" in r.json()["detail"], r.text
    smp = await db.md_samples.find_one({"id": s["smp"]}, {"_id": 0})
    assert smp["status"] == "in_progress" and "saga_lock" not in smp
    assert await db.supplier_contracts.count_documents({"sample_ref": smp["number"]}) == 0 and await _barang(db, s) == []


async def test_acc_terpisah_ditolak_lalu_varian_dibetulkan_dari_warna_labdip(klien, kepala_admin, db, d):
    s = await _isi(db, d, BIRU)
    assert (await _putus(klien, kepala_admin, s, d, acc=False)).status_code == 200
    warna = (await db.md_samples.find_one({"id": s["smp"]}, {"_id": 0}))["color_target"]      # lahir di Pustaka Warna saat labdip di-ACC
    r = await _acc(klien, kepala_admin, s)
    assert _menyebut_keduanya(r), r.text
    assert await _barang(db, s) == [] and (await db.md_specs.find_one({"id": s["spec"]}, {"_id": 0}))["status"] == "review"
    rinci = (await klien.get(f"/api/rnd/specs/{s['spec']}", headers=kepala_admin)).json()
    assert "Biru Dongker" in rinci["kode_sku"]["warna_beda"]                                   # layar ACC tahu sebelum ditekan
    smp = (await klien.get(f"/api/rnd/samples/{s['smp']}", headers=kepala_admin)).json()
    assert "Biru Dongker" in smp["master_data"]["kode_sku"]["warna_beda"]
    r = await klien.patch(f"/api/rnd/specs/{s['spec']}", headers=kepala_admin, json={
        "variant_options": {"color": "BIRU"}, "variant_attrs": {"color": warna["name"]},
        "new_axis_values": {"color": {"code": "BIRU", "label": warna["name"], "value": warna["code"], "hex": warna["hex"]}}})
    assert r.status_code == 200, r.text
    assert not (await klien.get(f"/api/rnd/specs/{s['spec']}", headers=kepala_admin)).json()["kode_sku"].get("warna_beda")
    r = await _acc(klien, kepala_admin, s)
    assert r.status_code == 200, r.text
    (p,) = await _barang(db, s)
    assert (p["color_name"], p["color_id"]) == ("Biru Dongker", warna["color_id"])


async def test_induk_dikosongkan_dulu_lalu_dipilih_sesudah_labdip_acc(klien, kepala_admin, db, d):
    """Jalan yang disebut form Buat sample untuk warna yang benar-benar baru."""
    s = await _isi(db, d, BIRU, induk=False)
    assert (await _putus(klien, kepala_admin, s, d, acc=False)).status_code == 200
    warna = (await db.md_samples.find_one({"id": s["smp"]}, {"_id": 0}))["color_target"]
    r = await klien.patch(f"/api/rnd/specs/{s['spec']}", headers=kepala_admin, json={
        "template_id": s["tpl"], "variant_options": {"color": "BIRU"}, "variant_attrs": {"color": warna["name"]}, "color_target": {"color_id": warna["color_id"]},
        "new_axis_values": {"color": {"code": "BIRU", "label": warna["name"], "value": warna["code"], "hex": warna["hex"]}}})
    assert r.status_code == 200, r.text
    assert (await _acc(klien, kepala_admin, s)).status_code == 200
    assert [p["color_name"] for p in await _barang(db, s)] == ["Biru Dongker"]


async def test_warna_pustaka_yang_berbeda_juga_ditolak(klien, kepala_admin, db, d):
    c = await _pustaka(db, "Biru Dongker")
    s = await _isi(db, d, {"color_id": c["id"], "code": c["code"], "name": c["name"], "hex": c["hex"]})
    r = await _putus(klien, kepala_admin, s, d)
    assert _menyebut_keduanya(r) and c["code"] in r.json()["detail"], r.text


@pytest.mark.parametrize("kasus", ["nama_sama", "nama_sama_pustaka", "pantone_sama", "tanpa_nama", "tanpa_labdip", "labdip_batal"])
async def test_alur_sah_tidak_ikut_tertolak(klien, kepala_admin, db, d, kasus):
    warna, isi = {"name": " navy ", "hex": "#1F2A44"}, {"varian": "NVYX"}
    if kasus == "nama_sama_pustaka":
        c = await _pustaka(db, "NAVY"); warna = {"color_id": c["id"], "code": c["code"], "name": c["name"], "hex": c["hex"]}
    elif kasus == "pantone_sama":            # labdip bernama lain, tetapi Pantone-nya milik warna pilihan itu di Pustaka
        kode = f"19-{4000 + len(uid('p')) + int(uid('q')[-3:], 16) % 900} TCX"
        await _pustaka(db, "Navy", kode); warna = {"name": "Biru tua pelanggan", "pantone_code": kode}
    elif kasus == "tanpa_nama":              # labdip dari foto: hanya contoh warna, tidak ada nama untuk dibandingkan
        warna, isi = {"hex": "#101010"}, {}
    elif kasus == "tanpa_labdip":
        warna, isi = BIRU, {"jenis": ("handfeel",)}
    s = await _isi(db, d, warna, **isi)
    if kasus == "labdip_batal":              # labdip lama yang dibatalkan tidak lagi menentukan warnanya
        await db.md_samples.insert_one({"id": uid("smp"), "number": "KSC/SMP-BTL", "entity_id": KSC, "status": "cancelled", "sample_types": ["labdip"],
                                        "spec_id": s["spec"], "color_target": BIRU, "created_at": now_iso()})
    r = await _putus(klien, kepala_admin, s, d)
    assert r.status_code == 200 and not r.json()["decision"].get("master_error"), r.text
    assert len(await _barang(db, s)) == 1


async def test_menyimpan_varian_senama_dengan_warna_pustaka_diterima(klien, kepala_admin, db, d):
    """Aturan yang sama saat menyimpan spesifikasi: dulu kode yang berbeda saja sudah ditolak walau warnanya sama."""
    c = await _pustaka(db, "Navy")
    warna = {"color_id": c["id"], "code": c["code"], "name": c["name"], "hex": c["hex"]}
    s = await _isi(db, d, warna, varian="NVYX")
    r = await klien.patch(f"/api/rnd/specs/{s['spec']}", headers=kepala_admin, json={"notes": "sama warnanya"})
    assert r.status_code == 200, r.text
    r = await klien.patch(f"/api/rnd/specs/{s['spec']}", headers=kepala_admin, json={"variant_options": {"color": "HTM"}, "variant_attrs": {"color": "Hitam"}})
    assert r.status_code == 400 and "Navy" in r.json()["detail"] and "Hitam" in r.json()["detail"], r.text
