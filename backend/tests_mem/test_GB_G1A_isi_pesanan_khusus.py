"""G1-A — isi pesanan khusus (catatan, spesifikasi, warna, jumlah, tenggat, foto) sampai UTUH ke penerimanya:
permintaan desain, spesifikasi & sample R&D (labdip/handfeel/proofing/revisi), PR → PO, dan order makloon.

Dulu: dari empat catatan sales hanya "catatan referensi" yang tiba, warna permintaan desain selalu kosong (`[]`), dan foto
tidak ikut pada pesanan ber-item. Kini satu penyusun (`special_order_brief.susun_brief`) dipakai semua jalur.
"""
from __future__ import annotations

import uuid
from typing import Any, Dict, List

import pytest

from core_utils import now_iso
from pembantu_plg import pelanggan
from pembantu_rqc import larik_bertapis

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
KANDA = "ent_kanda"
PNG = b"\x89PNG\r\n\x1a\n" + b"foto uji G1-A"
PDF = b"%PDF-1.4 contoh pola G1-A"
CATATAN = {"warna": "navy kebiruan, lebih gelap dari contoh", "spek": "pegangan lembut tanpa kilap",
           "ref": "swatch fisik diterima 19 Sep", "pesan": "kirim bertahap dua kali"}
WARNA_BEBAS = {"name": "Merah Kirmizi", "hex": "#a11d2c", "pantone_code": "19-1763 tcx", "note": "cocokkan ke swatch"}


def uid(awalan: str) -> str:
    return f"{awalan}_g1a_{uuid.uuid4().hex[:8]}"


@pytest.fixture(autouse=True)
def simpanan(tmp_path, monkeypatch):
    from services import storage_service
    monkeypatch.setattr(storage_service, "STORAGE_DIR", tmp_path)
    with larik_bertapis():   # posisi `$` di `$addToSet` belum didukung DB tiruan (di MongoDB asli jalan apa adanya)
        yield tmp_path


@pytest.fixture(scope="module")
async def dunia(db, aplikasi) -> Dict[str, Any]:
    warna = {"id": uid("col"), "code": f"KN-G1A-{uuid.uuid4().hex[:4].upper()}", "name": "Biru Dongker", "hex": "#1A2B3C",
             "system": "KN", "status": "active", "pantone_code": "19-4052 TCX"}
    await db.color_library.insert_one(dict(warna))
    tpl = {"id": uid("tpl"), "name": "Kain Seragam G1A", "axes": [], "is_active": True}
    await db.product_templates.insert_one(dict(tpl))
    return {"warna": warna, "tpl": tpl, "cus": await pelanggan(db, nama="Toko Utuh G1A")}


def _isi_dasar(d: Dict[str, Any], **kw: Any) -> Dict[str, Any]:
    return {"customer_id": d["cus"]["id"], "entity_id": KSC, "title": "Seragam navy kawung",
            "detail_level": "full", "reference_notes": CATATAN["ref"], "notes": CATATAN["pesan"],
            "expected_delivery": "2027-06-30", "submit_for_approval": True, **kw}


def _spek(**kw: Any) -> Dict[str, Any]:
    return {"fabric_type": "woven", "gramasi": 135, "lebar": 150, "color_new_note": CATATAN["warna"],
            "sku_hint": "NVY-KWG", "notes": CATATAN["spek"], **kw}


def _item(d: Dict[str, Any], jenis: List[str], **kw: Any) -> Dict[str, Any]:
    return {"source_type": "customer_reference", "description": "Kain motif kawung", "request_types": jenis,
            "quantity": 120, "unit": "meter", "target_price": 45_000, "notes": "tepi kain polos", **kw}


async def _buat(klien, h, isi: Dict[str, Any]) -> Dict[str, Any]:
    r = await klien.post("/api/special-orders", headers=h, json=isi)
    assert r.status_code == 200, r.text
    return r.json()


async def _foto(klien, h, od_id: str, nama: str, isi: bytes = PNG, tipe: str = "image/png", **data: str) -> Dict[str, Any]:
    r = await klien.post(f"/api/special-orders/{od_id}/references", headers=h, files={"file": (nama, isi, tipe)}, data=data)
    assert r.status_code == 200, r.text
    return r.json()


async def _setujui(klien, h, od_id: str) -> Dict[str, Any]:
    r = await klien.post(f"/api/special-orders/{od_id}/approve", headers=h, json={"notes": ""})
    assert r.status_code == 200, r.text
    od = r.json()
    assert not od.get("routing_errors"), od["routing_errors"]
    return od


async def _dsr(db, od_id: str) -> List[Dict[str, Any]]:
    return await db.design_requests.find({"special_order_id": od_id}, {"_id": 0}).to_list(20)


async def _sample(db, od_id: str) -> List[Dict[str, Any]]:
    return await db.md_samples.find({"special_order_id": od_id}, {"_id": 0}).to_list(20)


def _semua_catatan(teks: str, *, tambahan: str = "") -> None:
    """Tiap catatan sales tiba, sekali saja, dengan judulnya."""
    for judul, isi in (("Catatan warna baru", CATATAN["warna"]), ("Catatan spesifikasi", CATATAN["spek"]),
                       ("Catatan referensi", CATATAN["ref"]), ("Catatan internal", CATATAN["pesan"])):
        assert f"{judul}: {isi}" in teks, (judul, teks)
        assert teks.count(isi) == 1, (judul, teks)
    if tambahan:
        assert f"Catatan item: {tambahan}" in teks, teks
    assert "135 gsm" in teks and "150 cm" in teks, teks
    assert "120 meter" in teks and "30 Jun 2027" in teks, teks


def _foto_pesanan(dok: Dict[str, Any]) -> List[Dict[str, Any]]:
    return [f for b in dok.get("order_briefs") or [] for f in b.get("references") or []]


# ═══ Jalur item → Permintaan Desain ══════════════════════════════════════════════════════════════════════════════════
async def test_item_printing_isi_utuh_di_permintaan_desain(klien, db, kepala_admin, dunia):
    od = await _buat(klien, kepala_admin, _isi_dasar(dunia, spec=_spek(), items=[
        _item(dunia, ["printing"], color_targets=[{"color_id": dunia["warna"]["id"]}, WARNA_BEBAS]),
        _item(dunia, ["printing"], description="Kain motif parang", notes="", color_id=dunia["warna"]["id"])]))
    i1, i2 = od["items"]
    # tersimpan di pesanan: warna Pustaka teresolusi, warna bebas dirapikan
    assert [c["name"] for c in i1["color_targets"]] == ["Biru Dongker", "Merah Kirmizi"]
    assert i1["color_targets"][1] == {"color_id": "", "code": "", "name": "Merah Kirmizi", "hex": "#A11D2C",
                                      "pantone_code": "19-1763 TCX", "family": "", "new_color": True,
                                      "note": "cocokkan ke swatch"}
    assert i1["color_id"] == dunia["warna"]["id"]
    kepala = await _foto(klien, kepala_admin, od["id"], "swatch.png", caption="Swatch navy")
    khusus = await _foto(klien, kepala_admin, od["id"], "motif1.png", item_id=i1["id"])
    pdf = await _foto(klien, kepala_admin, od["id"], "pola.pdf", PDF, "application/pdf")
    await _setujui(klien, kepala_admin, od["id"])

    dsr = {r["special_order_item_id"]: r for r in await _dsr(db, od["id"])}
    assert set(dsr) == {i1["id"], i2["id"]}
    d1, d2 = dsr[i1["id"]], dsr[i2["id"]]
    _semua_catatan(d1["brief"], tambahan="tepi kain polos")
    _semua_catatan(d2["brief"])
    assert d1["brief"].splitlines()[0].endswith("item 1: Kain motif kawung")
    # warna: Pustaka + bebas (dulu `[]`)
    w1 = {c["name"]: c for c in d1["color_targets"]}
    assert w1["Biru Dongker"]["code"] == dunia["warna"]["code"] and w1["Biru Dongker"]["hex"] == "#1A2B3C"
    assert (w1["Merah Kirmizi"]["hex"], w1["Merah Kirmizi"]["pantone_code"], w1["Merah Kirmizi"]["note"]) == (
        "#A11D2C", "19-1763 TCX", "cocokkan ke swatch")
    assert [c["color_id"] for c in d2["color_targets"]] == [dunia["warna"]["id"]]
    # foto: kepala + milik item itu, rujukan berkas yang SAMA (bukan salinan)
    assert [f["path"] for f in d1["references"]] == [kepala["path"], khusus["path"], pdf["path"]]
    assert [f["path"] for f in d2["references"]] == [kepala["path"], pdf["path"]]
    r = await klien.get(f"/api/design-requests/{d1['id']}/references/{d1['references'][0]['id']}", headers=kepala_admin)
    assert (r.status_code, r.content) == (200, PNG)


async def test_kepala_isi_utuh_di_permintaan_desain(klien, db, kepala_admin, dunia):
    od = await _buat(klien, kepala_admin, _isi_dasar(
        dunia, request_types=["printing"], spec=_spek(color_targets=[WARNA_BEBAS], color_id=dunia["warna"]["id"]),
        custom_item={"description": "Kain motif kawung", "quantity": 120, "unit": "meter", "target_price": 45_000,
                     "specifications": {"ukuran motif": "12 cm"}, "notes": "tepi kain polos"}))
    f = await _foto(klien, kepala_admin, od["id"], "swatch.png")
    await _setujui(klien, kepala_admin, od["id"])
    (d,) = await _dsr(db, od["id"])
    _semua_catatan(d["brief"], tambahan="tepi kain polos")
    assert "Ukuran motif: 12 cm" in d["brief"]
    assert [c["name"] for c in d["color_targets"]] == ["Biru Dongker", "Merah Kirmizi"]
    assert [x["path"] for x in d["references"]] == [f["path"]]


# ═══ Jalur item/kepala → R&D (spesifikasi + sample) ══════════════════════════════════════════════════════════════════
@pytest.mark.parametrize("bebas", [False, True], ids=["pustaka", "bebas"])
@pytest.mark.parametrize("ber_item", [True, False], ids=["item", "kepala"])
async def test_labdip_isi_utuh_di_spesifikasi_dan_sample(klien, db, kepala_admin, dunia, ber_item, bebas):
    warna = [WARNA_BEBAS] if bebas else [{"color_id": dunia["warna"]["id"], "note": "ikuti pustaka"}]
    if ber_item:
        od = await _buat(klien, kepala_admin, _isi_dasar(dunia, spec=_spek(), items=[
            _item(dunia, ["labdip"], color_targets=warna)]))
    else:
        od = await _buat(klien, kepala_admin, _isi_dasar(
            dunia, request_types=["labdip"], spec=_spek(color_targets=warna),
            custom_item={"description": "Kain motif kawung", "quantity": 120, "unit": "meter", "target_price": 45_000,
                         "notes": "tepi kain polos"}))
    f = await _foto(klien, kepala_admin, od["id"], "swatch.png")
    await _setujui(klien, kepala_admin, od["id"])
    (s,) = await _sample(db, od["id"])
    spec = await db.md_specs.find_one({"id": s["spec_id"]}, {"_id": 0})
    _semua_catatan(s["brief"], tambahan="tepi kain polos")
    _semua_catatan(spec["notes"], tambahan="tepi kain polos")
    for ct in (s["color_target"], spec["color_target"]):
        if bebas:
            assert (ct["color_id"], ct["name"], ct["hex"], ct["pantone_code"], ct["note"]) == (
                "", "Merah Kirmizi", "#A11D2C", "19-1763 TCX", "cocokkan ke swatch")
        else:
            assert (ct["color_id"], ct["code"], ct["note"]) == (dunia["warna"]["id"], dunia["warna"]["code"], "ikuti pustaka")
    assert [x["path"] for x in _foto_pesanan(s)] == [f["path"]]
    r = await klien.get(f"/api/rnd/samples/{s['id']}/order-references/{f['id']}", headers=kepala_admin)
    assert (r.status_code, r.content) == (200, PNG)


async def test_proofing_dari_artwork_dan_revisi_pelanggan_isi_utuh(klien, db, kepala_admin, dunia):
    from services import special_order_phase2 as p2
    art = {"id": uid("dsg"), "code": "G1A-ART", "title": "Kawung lama", "status": "approved", "version": 1,
           "approved_version": 1, "entity_id": KSC, "files": [], "created_at": now_iso()}
    await db.design_gallery.insert_one(dict(art))
    od = await _buat(klien, kepala_admin, _isi_dasar(dunia, spec=_spek(), items=[
        _item(dunia, ["printing"], source_type="approved_artwork", source_design_id=art["id"], color_targets=[WARNA_BEBAS])]))
    f = await _foto(klien, kepala_admin, od["id"], "swatch.png")
    await _setujui(klien, kepala_admin, od["id"])
    (s,) = await _sample(db, od["id"])
    assert s["sample_types"] == ["proofing"] and s["design_id"] == art["id"]
    _semua_catatan(s["brief"], tambahan="tepi kain polos")
    assert s["color_target"]["name"] == "Merah Kirmizi"
    assert [x["path"] for x in _foto_pesanan(s)] == [f["path"]]
    # revisi pelanggan: sample baru membawa isi yang sama + catatan revisinya
    od = await db.special_orders.find_one({"id": od["id"]}, {"_id": 0})
    baru = await p2._spawn_revision_sample(od, {"name": "Uji", "id": "user_admin_01"}, KSC, "garis lebih tipis",
                                           {"sample": {**s}})
    baru = await db.md_samples.find_one({"id": baru["id"]}, {"_id": 0})
    _semua_catatan(baru["brief"], tambahan="tepi kain polos")
    assert "garis lebih tipis" in baru["brief"].splitlines()[0]
    assert baru["color_target"]["name"] == "Merah Kirmizi"
    assert [x["path"] for x in _foto_pesanan(baru)] == [f["path"]]


async def test_proofing_otomatis_saat_desain_disetujui_isi_utuh(klien, db, kepala_admin, dunia):
    from services import special_order_phase2 as p2
    od = await _buat(klien, kepala_admin, _isi_dasar(dunia, spec=_spek(), items=[
        _item(dunia, ["printing"], color_targets=[WARNA_BEBAS])]))
    f = await _foto(klien, kepala_admin, od["id"], "swatch.png")
    await _setujui(klien, kepala_admin, od["id"])
    (d,) = await _dsr(db, od["id"])
    art = {"id": uid("dsg"), "code": "G1A-BARU", "title": "Kawung baru", "status": "approved", "version": 1,
           "approved_version": 1, "entity_id": KSC, "request_id": d["id"], "files": [], "created_at": now_iso()}
    await db.design_gallery.insert_one(dict(art))
    s = await p2.on_design_approved(art, {"name": "Uji", "id": "user_admin_01"})
    s = await db.md_samples.find_one({"id": s["id"]}, {"_id": 0})
    _semua_catatan(s["brief"], tambahan="tepi kain polos")
    assert s["color_target"]["name"] == "Merah Kirmizi"
    assert [x["path"] for x in _foto_pesanan(s)] == [f["path"]]


async def test_surat_kerja_supplier_tidak_memuat_catatan_pesanan(klien, db, kepala_admin, dunia):
    """Catatan pesanan (urusan kirim/komersial dengan pelanggan) hanya untuk orang dalam; catatan teknis ikut tercetak."""
    from services.pdf_resolvers import resolve_md_sample_work_order
    od = await _buat(klien, kepala_admin, _isi_dasar(dunia, spec=_spek(), items=[_item(dunia, ["labdip"], color_targets=[WARNA_BEBAS])]))
    await _setujui(klien, kepala_admin, od["id"])
    (s,) = await _sample(db, od["id"])
    surat = await resolve_md_sample_work_order(s, db)
    assert CATATAN["spek"] in surat["notes"] and CATATAN["warna"] in surat["notes"]
    assert CATATAN["pesan"] not in surat["notes"] and "Catatan internal" not in surat["notes"]


# ═══ Rute ulang & foto menyusul ══════════════════════════════════════════════════════════════════════════════════════
async def test_rute_ulang_dan_foto_menyusul_tidak_menggandakan(klien, db, kepala_admin, dunia):
    od = await _buat(klien, kepala_admin, _isi_dasar(dunia, spec=_spek(), items=[
        _item(dunia, ["printing", "labdip"], color_targets=[WARNA_BEBAS]), _item(dunia, ["printing"], description="Kedua")]))
    await _foto(klien, kepala_admin, od["id"], "awal.png")
    await _setujui(klien, kepala_admin, od["id"])
    # foto menyusul sampai ke SEMUA penerima (dulu hanya permintaan desain pertama); foto item hanya ke itemnya
    susul = await _foto(klien, kepala_admin, od["id"], "susul.png")
    khusus = await _foto(klien, kepala_admin, od["id"], "khusus2.png", item_id=od["items"][1]["id"])
    for _ in range(2):
        r = await klien.post(f"/api/special-orders/{od['id']}/route", headers=kepala_admin)
        assert r.status_code == 200, r.text
    dsr = {d["special_order_item_id"]: d for d in await _dsr(db, od["id"])}
    (s,) = await _sample(db, od["id"])
    assert len(dsr) == 2 and await db.md_specs.count_documents({"id": s["spec_id"]}) == 1
    nama = lambda fs: [f["filename"] for f in fs]   # noqa: E731
    assert nama(dsr[od["items"][0]["id"]]["references"]) == ["awal.png", "susul.png"]
    assert nama(dsr[od["items"][1]["id"]]["references"]) == ["awal.png", "susul.png", "khusus2.png"]
    assert nama(_foto_pesanan(s)) == ["awal.png", "susul.png"]
    assert dsr[od["items"][1]["id"]]["references"][-1]["path"] == khusus["path"] != susul["path"]
    r = await klien.post(f"/api/special-orders/{od['id']}/references", headers=kepala_admin,
                         files={"file": ("x.png", PNG, "image/png")}, data={"item_id": "soi_tidak_ada"})
    assert r.status_code == 400 and "Item" in r.json()["detail"], r.text


async def test_galat_penerusan_hilang_sesudah_rute_ulang_berhasil(klien, db, kepala_admin, dunia, monkeypatch):
    from services import special_order_routing as routing
    od = await _buat(klien, kepala_admin, _isi_dasar(dunia, items=[_item(dunia, ["printing"])]))

    async def gagal(*_a, **_k):
        raise RuntimeError("sedang terganggu")
    with monkeypatch.context() as m:
        m.setattr(routing, "_buat_permintaan_desain", gagal)
        r = await klien.post(f"/api/special-orders/{od['id']}/approve", headers=kepala_admin, json={"notes": ""})
        assert r.status_code == 200, r.text
    od = await db.special_orders.find_one({"id": od["id"]}, {"_id": 0})
    assert "sedang terganggu" in od["routing_errors"][0]
    r = await klien.post(f"/api/special-orders/{od['id']}/route", headers=kepala_admin)
    assert r.status_code == 200, r.text
    od = await db.special_orders.find_one({"id": od["id"]}, {"_id": 0})
    assert od["routing_errors"] == [] and len(await _dsr(db, od["id"])) == 1


async def test_foto_menyusul_ikut_ke_desain_yang_sudah_dibuat(klien, db, kepala_admin, dunia):
    od = await _buat(klien, kepala_admin, _isi_dasar(dunia, spec=_spek(), items=[_item(dunia, ["printing"])]))
    await _setujui(klien, kepala_admin, od["id"])
    (d,) = await _dsr(db, od["id"])
    art = {"id": uid("dsg"), "code": "G1A-JLN", "title": "Berjalan", "status": "draft", "version": 1, "entity_id": KSC,
           "request_id": d["id"], "files": [], "created_at": now_iso()}
    await db.design_gallery.insert_one(dict(art))
    await db.design_requests.update_one({"id": d["id"]}, {"$set": {"gallery_ids": [art["id"]], "status": "in_progress"}})
    await _foto(klien, kepala_admin, od["id"], "susul.png")
    g = await db.design_gallery.find_one({"id": art["id"]}, {"_id": 0})
    assert [x["filename"] for x in g["files"]] == ["susul.png"]


# ═══ Pengadaan: PR → PO dan order makloon ════════════════════════════════════════════════════════════════════════════
async def _produk(db, nama: str, **kw: Any) -> str:
    pid = uid("prd")
    await db.products.insert_one({"id": pid, "sku": pid.upper(), "name": nama, "base_unit": "meter", "unit": "meter",
                                  "stage": "finished", "status": "active", "is_active": True,
                                  "price": 0, "harga_pokok": 0, "variant_attrs": {}, **kw})
    return pid


async def _pr_dari_pesanan(klien, db, h, dunia, rute: str, pid: str) -> tuple:
    from services import special_order_fulfillment as ful
    od = await _buat(klien, h, _isi_dasar(dunia, spec=_spek(), items=[_item(dunia, ["labdip"], color_targets=[WARNA_BEBAS])]))
    f = await _foto(klien, h, od["id"], "swatch.png")
    await _setujui(klien, h, od["id"])
    od = await db.special_orders.find_one({"id": od["id"]}, {"_id": 0})
    it = od["items"][0]
    n = {"key": it["id"], "item_id": it["id"], "line_no": 1, "description": it["description"], "quantity": 120.0, "unit": "meter",
         "product_id": pid, "product_sku": "", "supplier_id": "", "cost_price": 40_000, "contract_number": "KTR-1",
         "sample_number": "SMP-1", "state": {"reason": "uji jalur"}}
    aktor = {"id": "user_admin_01", "name": "Budi Santoso", "role": "admin"}
    wh = await db.warehouses.find_one({"entity_id": KSC}, {"_id": 0, "id": 1}) or await db.warehouses.find_one({}, {"_id": 0, "id": 1})
    pr = await ful.ensure_pr(od, n, rute, aktor, wh["id"])
    lagi = await ful.ensure_pr(od, n, rute, aktor, wh["id"])
    assert lagi["id"] == pr["id"]
    await db.purchase_requisitions.update_one({"id": pr["id"]}, {"$set": {"status": "approved"}})
    return od, await db.purchase_requisitions.find_one({"id": pr["id"]}, {"_id": 0}), f, wh["id"], aktor


def _periksa_isi_pengadaan(dok: Dict[str, Any], od: Dict[str, Any], foto: Dict[str, Any]) -> None:
    (b,) = dok["order_briefs"]
    assert (b["special_order_number"], b["special_order_item_id"], b["quantity"], b["unit"], b["target_date"]) == (
        od["number"], od["items"][0]["id"], 120, "meter", "2027-06-30")
    assert {n["label"]: n["text"] for n in b["notes"]} == {
        "Catatan warna baru": CATATAN["warna"], "Catatan spesifikasi": CATATAN["spek"], "Catatan referensi": CATATAN["ref"],
        "Catatan item": "tepi kain polos", "Catatan internal": CATATAN["pesan"]}
    assert {x["label"]: x["value"] for x in b["specs"]}["Gramasi"] == "135 gsm"
    assert [(c["name"], c["pantone_code"]) for c in b["colors"]] == [("Merah Kirmizi", "19-1763 TCX")]
    assert [x["path"] for x in b["references"]] == [foto["path"]]
    assert "45000" not in str(b) and "45.000" not in str(b)   # harga target tidak ikut ke bagian pembelian


async def test_isi_utuh_di_pr_dan_po(klien, db, kepala_admin, dunia):
    from services import pr_sourcing_service as srcg
    pid = await _produk(db, "Kain hasil G1A")
    sup = uid("sup")
    await db.suppliers.insert_one({"id": sup, "code": sup.upper(), "name": "Supplier G1A", "status": "active", "is_active": True})
    od, pr, f, wh, aktor = await _pr_dari_pesanan(klien, db, kepala_admin, dunia, "purchase", pid)
    _periksa_isi_pengadaan(pr, od, f)
    po = (await srcg.realize_to_po(pr["id"], supplier_id=sup, actor=aktor, warehouse_id=wh))["po"]
    po = await db.purchase_orders.find_one({"id": po["id"]}, {"_id": 0})
    _periksa_isi_pengadaan(po, od, f)
    # foto menyusul ikut ke PR & PO yang sudah ada; berkasnya bisa dibuka dari sana
    await _foto(klien, kepala_admin, od["id"], "susul.png")
    for jalur, kol, i in (("purchase-requisitions", "purchase_requisitions", pr["id"]), ("purchase-orders", "purchase_orders", po["id"])):
        dok = await db[kol].find_one({"id": i}, {"_id": 0})
        assert [x["filename"] for x in _foto_pesanan(dok)] == ["swatch.png", "susul.png"], kol
        r = await klien.get(f"/api/{jalur}/{i}/order-references/{f['id']}", headers=kepala_admin)
        assert (r.status_code, r.content) == (200, PNG), (kol, r.text)
        assert (await klien.get(f"/api/{jalur}/{i}/order-references/tidak_ada", headers=kepala_admin)).status_code == 404


async def test_isi_utuh_di_order_makloon(klien, db, kepala_admin, dunia, monkeypatch):
    from services import makloon_roll_lock
    from services import pr_sourcing_service as srcg

    async def tanpa_roll(*_a, **_k):   # saringan larik `update_many` belum didukung DB tiruan; di uji ini tidak ada roll terkunci
        return None
    monkeypatch.setattr(makloon_roll_lock, "update_refs", tanpa_roll)
    bahan = await _produk(db, "Greige G1A", stage="greige", harga_pokok=20_000)
    hasil = await _produk(db, "Kain makloon G1A")
    mitra = uid("mkl")
    await db.makloons.insert_one({"id": mitra, "name": "Mitra G1A", "status": "active", "is_active": True})
    await db.process_recipes.insert_one({"id": uid("rcp"), "name": "Celup G1A", "process_type": "dyeing", "status": "active",
                                         "entity_id": KSC, "input_product_id": bahan, "output_product_id": hasil,
                                         "yield_factor": 1, "waste_pct": 0, "default_makloon_id": mitra})
    od, pr, f, _wh, aktor = await _pr_dari_pesanan(klien, db, kepala_admin, dunia, "makloon", hasil)
    _periksa_isi_pengadaan(pr, od, f)
    mko = (await srcg.realize_to_makloon(pr["id"], 1, {}, aktor))["makloon_order"]
    mko = await db.makloon_orders.find_one({"id": mko["id"]}, {"_id": 0})
    _periksa_isi_pengadaan(mko, od, f)
    r = await klien.get(f"/api/makloon-orders/{mko['id']}/order-references/{f['id']}", headers=kepala_admin)
    assert (r.status_code, r.content) == (200, PNG), r.text


# ═══ Aturan warna & badan usaha ══════════════════════════════════════════════════════════════════════════════════════
@pytest.mark.parametrize("warna, kata", [
    ({"name": "Merah", "hex": "#12"}, "Hex"), ({"name": "Merah", "pantone_code": "abc"}, "Pantone"),
    ({"note": "merah saja"}, "nama"), ({"color_id": "col_tidak_ada"}, "Pustaka")])
async def test_warna_tidak_sah_ditolak_dengan_kalimat_jelas(klien, kepala_admin, dunia, warna, kata):
    r = await klien.post("/api/special-orders", headers=kepala_admin,
                         json=_isi_dasar(dunia, items=[_item(dunia, ["printing"], color_targets=[warna])]))
    assert r.status_code == 400 and kata in r.json()["detail"] and "Item 1" in r.json()["detail"], r.text


async def test_labdip_satu_warna_per_item(klien, kepala_admin, dunia):
    r = await klien.post("/api/special-orders", headers=kepala_admin, json=_isi_dasar(dunia, items=[
        _item(dunia, ["labdip"], color_targets=[{"color_id": dunia["warna"]["id"]}, WARNA_BEBAS])]))
    assert r.status_code == 400 and "satu warna" in r.json()["detail"], r.text


async def test_ubah_motif_membawa_warna_bebas(klien, db, kepala_admin, dunia):
    art = {"id": uid("dsg"), "code": "G1A-RED", "title": "Lama", "status": "approved", "version": 1, "approved_version": 1,
           "entity_id": KSC, "files": [], "created_at": now_iso()}
    await db.design_gallery.insert_one(dict(art))
    od = await _buat(klien, kepala_admin, _isi_dasar(dunia, spec=_spek(), items=[
        _item(dunia, ["printing"], source_type="approved_artwork", source_design_id=art["id"], color_targets=[WARNA_BEBAS])]))
    await _setujui(klien, kepala_admin, od["id"])
    r = await klien.post(f"/api/special-orders/{od['id']}/redesign", headers=kepala_admin, json={"reason": "motif diperbesar"})
    assert r.status_code == 200, r.text
    baru = r.json()
    assert baru["items"][0]["color_targets"][0]["name"] == "Merah Kirmizi"
    r = await klien.post(f"/api/special-orders/{baru['id']}/submit", headers=kepala_admin)
    assert r.status_code == 200, r.text
    await _setujui(klien, kepala_admin, baru["id"])
    (d,) = await _dsr(db, baru["id"])
    assert d["brief"].startswith("REDESIGN dari G1A-RED") and d["brief"].count("motif diperbesar") == 1
    assert d["color_targets"][0]["name"] == "Merah Kirmizi"


async def test_foto_mengikuti_badan_usaha_pesanan(klien, db, kepala_admin, akun, sesi, dunia):
    od = await _buat(klien, kepala_admin, _isi_dasar(dunia, items=[_item(dunia, ["printing"])]))
    f = await _foto(klien, kepala_admin, od["id"], "swatch.png")
    await _setujui(klien, kepala_admin, od["id"])
    h = await sesi(await akun("sales", entitas=(KANDA,)), entitas=KANDA)
    r = await klien.get(f"/api/special-orders/{od['id']}/references/{f['id']}", headers=h)
    assert r.status_code == 404, r.text
    r = await klien.post(f"/api/special-orders/{od['id']}/references", headers=h, files={"file": ("x.png", PNG, "image/png")})
    assert r.status_code == 404, r.text
    assert len((await db.special_orders.find_one({"id": od["id"]}))["references"]) == 1


async def test_permintaan_desain_langsung_dengan_id_pustaka_saja_tidak_hilang(klien, db, kepala_admin, dunia):
    r = await klien.post("/api/design-requests", headers=kepala_admin, json={
        "source": "internal", "brief": "Motif uji langsung", "color_targets": [{"color_id": dunia["warna"]["id"]}, WARNA_BEBAS]})
    assert r.status_code == 200, r.text
    assert [(c["name"], c["hex"]) for c in r.json()["color_targets"]] == [("Biru Dongker", "#1A2B3C"), ("Merah Kirmizi", "#A11D2C")]
