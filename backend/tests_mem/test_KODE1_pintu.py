"""KODE Task 1 — satu pintu pembuat kode produk biasa (spec `docs/superpowers/specs/2026-12-22-kode-produk-baru-design.md`
§5.2–§5.4, ruling R-12/R-14): induk baru, generate varian, `POST /api/products`, impor CSV master.

* Induk baru WAJIB `pt_pendaftar`, `category`, `asal` (lokal/impor → disimpan di field `origin` supaya visibilitas asal yang
  sudah ada menyembunyikannya dari sales), `supplier_id`; `sku_prefix` = `kode_artikel_baru(...)`.
* Varian induk baru: `sku = kode_varian(sku_prefix, nomor_warna, grade)`; nomor warna urut per artikel, sama untuk semua
  grade satu warna, tidak pernah dipakai ulang (penghitung `nomor_warna_terakhir` di induk).
* Induk format lama (`KNWVN0012`, `TMP-…`) tetap seperti sekarang sampai diganti kodenya (Task 4).

Tiap uji berdiri sendiri: ruang nomor (PT, kategori) dipisah per uji lewat kategori uji ber-`kode2` berbeda.
"""
import io
import re

import pytest

from services.book_date import tanggal_buku

KANDA, KSC = "ent_kanda", "ent_ksc"
SUP_ABC, SUP_XYZ, SUP_KOSONG = "sup_k1_abc", "sup_k1_xyz", "sup_k1_kosong"
YY = tanggal_buku()[2:4]
#: nama kategori → kode2 (satu ruang nomor per uji)
KATEGORI = {
    "K1 Induk": "IN", "K1 Prefix": "PF", "K1 Warna": "WR", "K1 Grade": "GR", "K1 Sumbu": "SB", "K1 Kurang": "KR",
    "K1 Pratinjau": "PJ", "K1 Produk": "PD", "K1 Impor": "IM", "K1 Identitas": "ID", "K1 Bentrok": "BT",
    "K1 Impor Akses": "IA", "K1 Impor Periksa": "IP", "K1 Kunci": "KC", "K1 Tanpa Kode": "",
}


@pytest.fixture(scope="module")
async def master(db):
    for i, (nama, kode) in enumerate(KATEGORI.items()):
        await db.product_categories.insert_one({"id": f"cat_k1_{i}", "code": nama.upper(), "name": nama, "kode2": kode,
                                                "base_unit": "meter", "status": "active", "sort_order": 90 + i})
    await db.suppliers.insert_many([
        {"id": SUP_ABC, "code": "SUP-K1001", "name": "Pemasok ABC K1", "kode_singkat": "ABC", "status": "active"},
        {"id": SUP_XYZ, "code": "SUP-K1002", "name": "Pemasok XYZ K1", "kode_singkat": "XYZ", "status": "active"},
        {"id": SUP_KOSONG, "code": "SUP-K1003", "name": "Pemasok Belum Berkode K1", "status": "active"},
    ])
    pt = {e["id"]: e.get("kode_produk") async for e in db.business_entities.find({}, {"_id": 0})}
    assert pt[KANDA] == "KF" and pt[KSC] == "ST", pt
    return pt


def _galat(r):
    d = r.json().get("detail")
    return d.get("code") if isinstance(d, dict) else d


def _pesan(r):
    d = r.json().get("detail")
    return d.get("message", "") if isinstance(d, dict) else str(d)


def _warna(*labels):
    return {"key": "color", "label": "Warna", "options": [{"label": x} for x in labels]}


def _grade(*labels):
    return {"key": "grade", "label": "Grade", "options": [{"label": x, "code": x} for x in labels]}


def induk(kategori, **kw):
    body = {"name": f"Kain {kategori}", "category": kategori, "fabric_type": "woven", "stage": "finished",
            "gramasi": 120, "lebar": 1.5, "base_unit": "meter", "base_price": 50000,
            "pt_pendaftar": KANDA, "asal": "lokal", "supplier_id": SUP_ABC, "axes": [_warna("Merah")]}
    body.update(kw)
    return body


async def _urut(db, pt, kat):
    seq = await db.number_sequences.find_one({"entity_id": pt, "doc_type": f"ARTIKEL:{kat}{YY}"}, {"_id": 0})
    return int(seq["last_no"]) if seq else 0


async def _buat(klien, hdr, body):
    r = await klien.post("/api/product-templates", headers=hdr, json=body)
    assert r.status_code == 200, r.text
    return r.json()


async def _generate(klien, hdr, tid, axes=None):
    r = await klien.post(f"/api/product-templates/{tid}/generate-variants", headers=hdr,
                         json={} if axes is None else {"axes": axes})
    assert r.status_code == 200, r.text
    return r.json()


async def test_induk_baru_dapat_kode(klien, kepala_admin, db, master):
    tpl = await _buat(klien, kepala_admin, induk("K1 Induk", supplier="Teks Lama"))
    assert tpl["sku_prefix"] == f"KF-IN{YY}000001-L-ABC", tpl
    assert (tpl["pt_pendaftar"], tpl["supplier_id"], tpl["origin"]) == (KANDA, SUP_ABC, "lokal")
    assert tpl["supplier"] == "Pemasok ABC K1", "teks pemasok diisi nama master (kompatibel)"
    assert "asal" not in tpl, "asal disimpan di field origin (tersembunyi dari sales lewat visibilitas origin)"
    assert await _urut(db, KANDA, "IN") == 1
    simpan = await db.product_templates.find_one({"id": tpl["id"]}, {"_id": 0})
    assert simpan["sku_prefix"] == tpl["sku_prefix"] and "asal" not in simpan
    # Induk kedua di PT + kategori sama → nomor berikutnya; PT lain → deret sendiri; asal impor → I.
    tpl2 = await _buat(klien, kepala_admin, induk("K1 Induk", asal="Impor", supplier_id=SUP_XYZ))
    assert tpl2["sku_prefix"] == f"KF-IN{YY}000002-I-XYZ"
    tpl3 = await _buat(klien, kepala_admin, induk("K1 Induk", pt_pendaftar=KSC))
    assert tpl3["sku_prefix"] == f"ST-IN{YY}000001-L-ABC"
    # Isian lain tetap bisa diubah; isian pembentuk kode terkunci (lihat `test_identitas_kode_induk_terkunci`).
    r = await klien.patch(f"/api/product-templates/{tpl['id']}", headers=kepala_admin, json={"name": "Kain K1 Induk 2"})
    assert r.status_code == 200 and r.json()["sku_prefix"] == f"KF-IN{YY}000001-L-ABC", r.text


async def test_identitas_kode_induk_terkunci(klien, kepala_admin, db, master):
    """PT/kategori/asal/pemasok = isi kode artikel → induk berkode baru tidak bisa diganti (pemasok lain = artikel lain);
    nilai yang sama (beda huruf besar) bukan perubahan; induk format lama tetap boleh diisi."""
    tpl = await _buat(klien, kepala_admin, induk("K1 Kunci", axes=[_warna("Merah")]))
    await _generate(klien, kepala_admin, tpl["id"])
    for isian in ({"pt_pendaftar": KSC}, {"category": "K1 Induk"}, {"asal": "impor"}, {"supplier_id": SUP_XYZ},
                  {"supplier_id": ""}):
        r = await klien.patch(f"/api/product-templates/{tpl['id']}", headers=kepala_admin, json={**isian, "name": "X"})
        assert r.status_code == 409 and _galat(r) == "IDENTITAS_KODE_TERKUNCI", (isian, r.text)
        assert _pesan(r) == ("Kode artikel memuat PT/kategori/asal/pemasok — buat induk baru untuk barang dari "
                             "pemasok lain"), _pesan(r)
    simpan = await db.product_templates.find_one({"id": tpl["id"]}, {"_id": 0})
    assert (simpan["name"], simpan["pt_pendaftar"], simpan["category"], simpan["origin"], simpan["supplier_id"]) == \
        (tpl["name"], KANDA, "K1 Kunci", "lokal", SUP_ABC), simpan
    # Formulir mengirim ulang nilai yang sama (kategori beda huruf besar, asal "Lokal") + teks pemasok lama → bukan
    # perubahan; teks pemasok tetap nama master.
    r = await klien.patch(f"/api/product-templates/{tpl['id']}", headers=kepala_admin, json={
        "pt_pendaftar": KANDA, "category": "k1 kunci", "asal": "Lokal", "supplier_id": SUP_ABC, "supplier": "Internal",
        "sku_prefix": tpl["sku_prefix"], "description": "boleh"})
    assert r.status_code == 200, r.text
    assert (r.json()["category"], r.json()["origin"], r.json()["supplier"], r.json()["description"]) == \
        ("K1 Kunci", "lokal", "Pemasok ABC K1", "boleh")
    var = await db.products.find_one({"template_id": tpl["id"]}, {"_id": 0})
    assert (var["supplier_id"], var["origin"], var["category"]) == (SUP_ABC, "lokal", "K1 Kunci")
    # Induk format lama: pemasok/asal/PT boleh diisi (bahan alat ganti kode).
    await db.product_templates.insert_one({"id": "tpl_k1_lama_kunci", "name": "Lama Kunci", "sku_prefix": "KNWVN0066",
                                           "stage": "finished", "fabric_type": "woven", "gramasi": 120, "lebar": 1.5,
                                           "status": "active", "axes": [], "created_at": "2026-01-01T00:00:00+00:00"})
    r = await klien.patch("/api/product-templates/tpl_k1_lama_kunci", headers=kepala_admin,
                          json={"supplier_id": SUP_XYZ, "asal": "impor", "pt_pendaftar": KSC})
    assert r.status_code == 200, r.text
    assert (r.json()["supplier_id"], r.json()["supplier"], r.json()["origin"], r.json()["pt_pendaftar"]) == \
        (SUP_XYZ, "Pemasok XYZ K1", "impor", KSC)


async def test_sku_prefix_klien_ditolak(klien, kepala_admin, db, master):
    r = await klien.post("/api/product-templates", headers=kepala_admin,
                         json=induk("K1 Prefix", sku_prefix="KNWVN0099"))
    assert r.status_code == 400 and _galat(r) == "KODE_OTOMATIS", r.text
    assert await _urut(db, KANDA, "PF") == 0, "ditolak sebelum nomor dikonsumsi"
    assert not await db.product_templates.find_one({"sku_prefix": "KNWVN0099"})
    # Isian sama dengan pratinjau = bukan isian berbeda → diterima (kode tetap dibuat sistem).
    p = await klien.get("/api/product-templates/kode-pratinjau", headers=kepala_admin,
                        params={"pt": KANDA, "kategori": "K1 Prefix", "asal": "lokal", "supplier_id": SUP_ABC})
    assert p.status_code == 200 and p.json()["kode"] == f"KF-PF{YY}000001-L-ABC", p.text
    tpl = await _buat(klien, kepala_admin, induk("K1 Prefix", sku_prefix=p.json()["kode"].lower()))
    assert tpl["sku_prefix"] == f"KF-PF{YY}000001-L-ABC"
    # Kode artikel tidak bisa diubah lewat PATCH; nilai sama = bukan perubahan.
    r = await klien.patch(f"/api/product-templates/{tpl['id']}", headers=kepala_admin, json={"sku_prefix": "KF-X1"})
    assert r.status_code == 400 and _galat(r) == "KODE_TETAP", r.text
    r = await klien.patch(f"/api/product-templates/{tpl['id']}", headers=kepala_admin,
                          json={"sku_prefix": tpl["sku_prefix"], "description": "tetap"})
    assert r.status_code == 200 and r.json()["sku_prefix"] == tpl["sku_prefix"], r.text
    # Generate varian dengan prefix lain ditolak.
    r = await klien.post(f"/api/product-templates/{tpl['id']}/generate-variants", headers=kepala_admin,
                         json={"sku_prefix": "LAIN"})
    assert r.status_code == 400 and _galat(r) == "KODE_TETAP", r.text
    # Induk format lama tidak bisa "menyamar" sebagai kode format baru (nomor urut dilewati).
    await db.product_templates.insert_one({"id": "tpl_k1_lama_pf", "name": "Lama PF", "sku_prefix": "KNWVN0098",
                                           "status": "active", "axes": [], "created_at": "2026-01-01T00:00:00+00:00"})
    r = await klien.patch("/api/product-templates/tpl_k1_lama_pf", headers=kepala_admin,
                          json={"sku_prefix": f"KF-PF{YY}000009-L-ABC"})
    assert r.status_code == 400 and _galat(r) == "KODE_OTOMATIS", r.text


async def test_varian_warna_urut(klien, kepala_admin, db, master, sesi):
    tpl = await _buat(klien, kepala_admin, induk("K1 Warna", axes=[_warna("Merah", "Biru", "Hijau")]))
    art = tpl["sku_prefix"]
    assert art == f"KF-WR{YY}000001-L-ABC"
    res = await _generate(klien, kepala_admin, tpl["id"])
    assert res["created"] == 3
    hasil = {v["variant_attrs"]["color"]: (v["sku"], v["nomor_warna"]) for v in res["variants"]}
    assert hasil == {"Merah": (f"{art}-001-A", 1), "Biru": (f"{art}-002-A", 2), "Hijau": (f"{art}-003-A", 3)}, hasil
    simpan = await db.products.find_one({"sku": f"{art}-002-A"}, {"_id": 0})
    assert simpan["nomor_warna"] == 2 and simpan["template_id"] == tpl["id"]
    assert (simpan["supplier_id"], simpan["supplier"], simpan["origin"]) == (SUP_ABC, "Pemasok ABC K1", "lokal")
    # Generate ulang: kombinasi yang sudah ada dilewati, nomor tidak bergeser.
    again = await _generate(klien, kepala_admin, tpl["id"])
    assert (again["created"], again["skipped"]) == (0, 3)
    # Hapus (nonaktifkan) warna 2, lalu tambah warna → 004 (nomor tidak dipakai ulang).
    r = await klien.delete(f"/api/products/{simpan['id']}", headers=kepala_admin)
    assert r.status_code == 200, r.text
    axes = [_warna("Merah", "Biru", "Hijau", "Kuning")]
    r = await klien.patch(f"/api/product-templates/{tpl['id']}", headers=kepala_admin, json={"axes": axes})
    assert r.status_code == 200, r.text
    baru = await _generate(klien, kepala_admin, tpl["id"])
    assert [(v["sku"], v["nomor_warna"]) for v in baru["variants"]] == [(f"{art}-004-A", 4)], baru
    # Varian nomor terbesar terhapus dari database → nomor tetap tidak dipakai ulang (penghitung di induk).
    await db.products.delete_one({"sku": f"{art}-004-A"})
    axes = [_warna("Merah", "Biru", "Hijau", "Kuning", "Ungu")]
    r = await klien.patch(f"/api/product-templates/{tpl['id']}", headers=kepala_admin, json={"axes": axes})
    assert r.status_code == 200, r.text
    ungu = await _generate(klien, kepala_admin, tpl["id"], axes=[_warna("Ungu")])
    assert [v["sku"] for v in ungu["variants"]] == [f"{art}-005-A"], ungu
    # Sales: kode tersamar, asal & pemasok tidak terkirim (induk maupun varian).
    sales = await sesi("sales@kainnusantara.id")
    r = await klien.get(f"/api/product-templates/{tpl['id']}", headers=sales)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["sku_prefix"] == f"KF-WR{YY}000001-•-•••", body["sku_prefix"]
    teks = r.text
    for bocor in ("Pemasok ABC", SUP_ABC, "-L-ABC", "lokal"):
        assert bocor not in teks, bocor
    assert all(re.fullmatch(rf"KF-WR{YY}000001-•-•••-\d{{3}}-••", v["sku"]) for v in body["variants"]), body["variants"]


async def test_varian_grade_b_akhiran(klien, kepala_admin, db, master):
    tpl = await _buat(klien, kepala_admin, induk("K1 Grade", axes=[_warna("Merah", "Biru"), _grade("A", "B")]))
    art = tpl["sku_prefix"]
    res = await _generate(klien, kepala_admin, tpl["id"])
    got = sorted((v["variant_attrs"]["color"], v["grade"], v["sku"], v["nomor_warna"]) for v in res["variants"])
    assert got == sorted([("Merah", "A", f"{art}-001-A", 1), ("Merah", "B", f"{art}-001-B", 1),
                          ("Biru", "A", f"{art}-002-A", 2), ("Biru", "B", f"{art}-002-B", 2)]), got
    # Grade baru untuk warna yang sudah ada → nomor warnanya tetap (stabil per warna); warna baru → nomor baru.
    r = await klien.patch(f"/api/product-templates/{tpl['id']}", headers=kepala_admin,
                          json={"axes": [_warna("Merah", "Biru", "Hitam"), _grade("A", "B", "BS")]})
    assert r.status_code == 200, r.text
    res = await _generate(klien, kepala_admin, tpl["id"], axes=[_warna("Merah", "Hitam"), _grade("BS")])
    assert sorted(v["sku"] for v in res["variants"]) == [f"{art}-001-BS", f"{art}-003-BS"], res["variants"]
    # Varian satuan lewat POST /products: grade A warna Hitam ikut nomor 003, tanpa akhiran.
    r = await klien.post("/api/products", headers=kepala_admin, json={
        "name": "Kain Hitam A", "template_id": tpl["id"], "variant_options": {"color": "HITAM", "grade": "A"},
        "fabric_type": "woven", "stage": "finished", "gramasi": 120, "lebar": 1.5, "base_unit": "meter",
        "category": "K1 Grade", "price": 10})
    assert r.status_code == 200 and (r.json()["sku"], r.json()["nomor_warna"]) == (f"{art}-003-A", 3), r.text


async def test_sumbu_lain_ditolak(klien, kepala_admin, db, master):
    lebar = {"key": "lebar", "label": "Lebar", "options": [{"label": "150", "code": "150"}]}
    r = await klien.post("/api/product-templates", headers=kepala_admin,
                         json=induk("K1 Sumbu", axes=[_warna("Merah"), lebar]))
    assert r.status_code == 400 and _galat(r) == "SUMBU_TIDAK_DIDUKUNG", r.text
    assert "lebar" in _pesan(r).lower()
    assert await _urut(db, KANDA, "SB") == 0
    for lain in ("origin", "customer", "lot"):
        r = await klien.post("/api/product-templates", headers=kepala_admin,
                             json=induk("K1 Sumbu", axes=[{"key": lain, "label": lain, "options": [{"label": "X1"}]}]))
        assert r.status_code == 400 and _galat(r) == "SUMBU_TIDAK_DIDUKUNG", (lain, r.text)
    tpl = await _buat(klien, kepala_admin, induk("K1 Sumbu", axes=[_warna("Merah")]))
    r = await klien.patch(f"/api/product-templates/{tpl['id']}", headers=kepala_admin,
                          json={"axes": [_warna("Merah"), lebar]})
    assert r.status_code == 400 and _galat(r) == "SUMBU_TIDAK_DIDUKUNG", r.text
    # Induk tanpa sumbu sama sekali boleh: satu varian -001.
    t0 = await _buat(klien, kepala_admin, induk("K1 Sumbu", axes=[]))
    r = await klien.post("/api/products", headers=kepala_admin, json={
        "name": "Kain polos", "template_id": t0["id"], "fabric_type": "woven", "stage": "finished", "gramasi": 120,
        "lebar": 1.5, "base_unit": "meter", "category": "K1 Sumbu"})
    assert r.status_code == 200 and r.json()["sku"] == f"{t0['sku_prefix']}-001-A", r.text


async def test_induk_lama_tetap_jalan(klien, kepala_admin, db, master):
    axes = [{"key": "origin", "label": "Asal", "options": [{"code": "L", "label": "Lokal", "value": "lokal"}]},
            {"key": "color", "label": "Warna", "options": [{"code": "NVY", "label": "Navy"}]},
            {"key": "grade", "label": "Grade", "options": [{"code": "A", "label": "A"}, {"code": "B", "label": "B"}]}]
    await db.product_templates.insert_one({
        "id": "tpl_k1_lama", "name": "Rivera Lama", "sku_prefix": "KNWVN0012", "category": "Tenun", "stage": "finished",
        "fabric_type": "woven", "gramasi": 120, "lebar": 1.5, "base_unit": "meter", "supplier": "Internal",
        "status": "active", "axes": axes, "created_at": "2026-01-01T00:00:00+00:00",
        "updated_at": "2026-01-01T00:00:00+00:00"})
    res = await _generate(klien, kepala_admin, "tpl_k1_lama")
    assert sorted(v["sku"] for v in res["variants"]) == ["KNWVN0012-L-NVY-A", "KNWVN0012-L-NVY-B"], res
    assert all("nomor_warna" not in v for v in res["variants"])
    # PATCH induk lama tetap seperti sekarang (tanpa isian wajib kode baru).
    r = await klien.patch("/api/product-templates/tpl_k1_lama", headers=kepala_admin, json={"name": "Rivera Lama 2"})
    assert r.status_code == 200 and r.json()["sku_prefix"] == "KNWVN0012", r.text
    # SKU baru di induk lama: kode diketik seperti sekarang.
    await db.product_templates.insert_one({
        "id": "tpl_k1_tmp", "name": "Lilysa Tmp", "sku_prefix": "TMP-SY6T", "stage": "finished", "fabric_type": "woven",
        "gramasi": 120, "lebar": 1.5, "status": "active", "axes": [], "created_at": "2026-01-01T00:00:00+00:00"})
    r = await klien.post("/api/products", headers=kepala_admin, json={
        "sku": "TMP-SY6T-2HITAM-A", "name": "Lilysa Hitam", "template_id": "tpl_k1_tmp", "fabric_type": "woven",
        "stage": "finished", "gramasi": 120, "lebar": 1.5})
    assert r.status_code == 200 and r.json()["sku"] == "TMP-SY6T-2HITAM-A", r.text
    r = await klien.post("/api/products", headers=kepala_admin, json={
        "name": "Lilysa tanpa kode", "template_id": "tpl_k1_tmp", "fabric_type": "woven", "stage": "finished",
        "gramasi": 120, "lebar": 1.5, "color": "Putih"})
    assert r.status_code == 400 and "SKU" in _pesan(r), r.text


async def test_kurang_kode_pemasok_400(klien, kepala_admin, db, master):
    r = await klien.post("/api/product-templates", headers=kepala_admin,
                         json=induk("K1 Kurang", supplier_id=SUP_KOSONG))
    assert r.status_code == 400 and _galat(r) == "KODE_BELUM_LENGKAP", r.text
    assert "pemasok" in _pesan(r).lower() and "Pemasok Belum Berkode K1" in _pesan(r), _pesan(r)
    assert [k["bagian"] for k in r.json()["detail"]["kurang"]] == ["pemasok"]
    assert await _urut(db, KANDA, "KR") == 0, "isian kurang tidak mengonsumsi nomor"
    # Semua kekurangan sekaligus: PT kosong, kategori tanpa kode2, asal kosong, pemasok tidak dipilih.
    r = await klien.post("/api/product-templates", headers=kepala_admin,
                         json=induk("K1 Tanpa Kode", pt_pendaftar="", asal="", supplier_id=""))
    assert r.status_code == 400 and _galat(r) == "KODE_BELUM_LENGKAP", r.text
    assert [k["bagian"] for k in r.json()["detail"]["kurang"]] == ["pt", "kategori", "asal", "pemasok"], r.json()
    assert not await db.product_templates.find_one({"category": "K1 Kurang"})


async def test_pratinjau_tidak_mengonsumsi(klien, kepala_admin, db, master, sesi):
    q = {"pt": KSC, "kategori": "K1 Pratinjau", "asal": "impor", "supplier_id": SUP_XYZ}
    for _ in range(2):
        r = await klien.get("/api/product-templates/kode-pratinjau", headers=kepala_admin, params=q)
        assert r.status_code == 200, r.text
        assert r.json() == {"kode": f"ST-PJ{YY}000001-I-XYZ", "lengkap": True, "kurang": []}
    assert await _urut(db, KSC, "PJ") == 0
    tpl = await _buat(klien, kepala_admin, induk("K1 Pratinjau", pt_pendaftar=KSC, asal="impor", supplier_id=SUP_XYZ))
    assert tpl["sku_prefix"] == f"ST-PJ{YY}000001-I-XYZ"
    r = await klien.get("/api/product-templates/kode-pratinjau", headers=kepala_admin, params=q)
    assert r.json()["kode"] == f"ST-PJ{YY}000002-I-XYZ"
    # Isian kurang → lengkap false + daftar kurang (tanpa 400; layar menampilkannya).
    r = await klien.get("/api/product-templates/kode-pratinjau", headers=kepala_admin,
                        params={**q, "supplier_id": SUP_KOSONG})
    assert r.status_code == 200 and r.json()["lengkap"] is False and r.json()["kode"] == "", r.text
    assert [k["bagian"] for k in r.json()["kurang"]] == ["pemasok"] and "pemasok" in r.json()["kurang"][0]["pesan"]
    # Izin sama dengan membuat induk (`product.create`): sales tidak.
    r = await klien.get("/api/product-templates/kode-pratinjau", headers=await sesi("sales@kainnusantara.id"), params=q)
    assert r.status_code == 403, r.text


async def test_post_products_tanpa_induk_400(klien, kepala_admin, db, master):
    r = await klien.post("/api/products", headers=kepala_admin, json={
        "sku": "BEBAS-001", "name": "Produk tanpa induk", "fabric_type": "woven", "stage": "finished", "gramasi": 120,
        "lebar": 1.5})
    assert r.status_code == 400 and "Buat induk artikel dulu" in _pesan(r), r.text
    assert not await db.products.find_one({"sku": "BEBAS-001"})
    tpl = await _buat(klien, kepala_admin, induk("K1 Produk", axes=[_warna("Merah", "Biru")]))
    body = {"name": "Kain Biru", "template_id": tpl["id"], "variant_options": {"color": "BIRU"}, "fabric_type": "woven",
            "stage": "finished", "gramasi": 120, "lebar": 1.5, "base_unit": "meter", "category": "K1 Produk",
            "price": 20000}
    # SKU diketik untuk induk berkode baru → ditolak (dibuat sistem).
    r = await klien.post("/api/products", headers=kepala_admin, json={**body, "sku": "KETIK-SENDIRI"})
    assert r.status_code == 400 and _galat(r) == "KODE_OTOMATIS", r.text
    r = await klien.post("/api/products", headers=kepala_admin, json=body)
    assert r.status_code == 200, r.text
    assert (r.json()["sku"], r.json()["nomor_warna"]) == (f"{tpl['sku_prefix']}-001-A", 1)
    assert (r.json()["supplier_id"], r.json()["origin"]) == (SUP_ABC, "lokal")
    r = await klien.post("/api/products", headers=kepala_admin, json={**body, "variant_options": {"color": "MERAH"},
                                                                       "name": "Kain Merah"})
    assert r.status_code == 200 and r.json()["sku"] == f"{tpl['sku_prefix']}-002-A", r.text
    # Kombinasi yang sama → 409 (bukan SKU kedua), nomor warna tidak terbakar.
    r = await klien.post("/api/products", headers=kepala_admin, json=body)
    assert r.status_code == 409, r.text
    assert (await db.product_templates.find_one({"id": tpl["id"]}))["nomor_warna_terakhir"] == 2


async def test_identitas_varian_berkode_baru_dikunci(klien, kepala_admin, db, master):
    tpl = await _buat(klien, kepala_admin, induk("K1 Identitas", axes=[_warna("Merah", "Biru")]))
    res = await _generate(klien, kepala_admin, tpl["id"], axes=[_warna("Merah")])
    v = res["variants"][0]
    # Warna varian berkode baru tidak bisa diganti (kode -001 = Merah selamanya); isian lain boleh.
    r = await klien.patch(f"/api/products/{v['id']}", headers=kepala_admin, json={"data": {"color": "Biru"}})
    assert r.status_code == 409 and _galat(r) == "IDENTITAS_VARIAN_TETAP", r.text
    r = await klien.patch(f"/api/products/{v['id']}", headers=kepala_admin, json={"data": {"description": "Kain merah"}})
    assert r.status_code == 200 and r.json()["sku"] == v["sku"] and r.json()["nomor_warna"] == 1, r.text
    # SKU lama tidak bisa ditautkan ke induk berkode baru (keluarga berkode baru hanya berisi kode dari sistem).
    await db.product_templates.insert_one({"id": "tpl_k1_lama_id", "name": "Lama ID", "sku_prefix": "KNWVN0077",
                                           "stage": "finished", "fabric_type": "woven", "status": "active", "axes": [],
                                           "created_at": "2026-01-01T00:00:00+00:00"})
    await db.products.insert_one({"id": "prod_k1_lama_id", "sku": "KNWVN0077-MRH", "name": "Lama MRH",
                                  "template_id": "tpl_k1_lama_id", "stage": "finished", "fabric_type": "woven",
                                  "gramasi": 120, "lebar": 1.5, "status": "active", "color": "Biru",
                                  "updated_at": "2026-01-01T00:00:00+00:00", "created_at": "2026-01-01T00:00:00+00:00"})
    r = await klien.patch("/api/products/prod_k1_lama_id", headers=kepala_admin,
                          json={"data": {"template_id": tpl["id"], "variant_options": {"color": "BIRU"},
                                         "variant_attrs": {}}})
    assert r.status_code == 400 and _galat(r) == "KODE_INDUK_BEDA", r.text


async def test_sku_bentrok_coba_nomor_berikut(klien, kepala_admin, db, master, monkeypatch):
    """SKU susunan sudah dimiliki produk lain (sisipan di luar jalur ini di antara benih & tulis — dipaksa lewat benih basi)
    → indeks `uniq_sku` menolak → penyusun mencoba nomor warna berikutnya; bukan 409, bukan SKU ganda."""
    from services import kode_produk_service as kps
    tpl = await _buat(klien, kepala_admin, induk("K1 Bentrok", axes=[_warna("Merah", "Biru", "Hijau")]))
    art = tpl["sku_prefix"]
    await db.products.insert_many([{"id": "prod_k1_asing1", "sku": f"{art}-001-A", "name": "Asing 1"},
                                   {"id": "prod_k1_asing2", "sku": f"{art}-002-A", "name": "Asing 2"}])
    asli, basi = kps.nomor_warna_berikut, {"sisa": 2}

    async def benih_basi(template_id):
        if basi["sisa"]:
            basi["sisa"] -= 1
            return 1
        return await asli(template_id)
    monkeypatch.setattr(kps, "nomor_warna_berikut", benih_basi)
    # Generate: -001-A bentrok, -002-A bentrok, percobaan ketiga (benih dari SKU yang ada) → -003-A.
    res = await _generate(klien, kepala_admin, tpl["id"], axes=[_warna("Merah")])
    assert [v["sku"] for v in res["variants"]] == [f"{art}-003-A"], res["variants"]
    assert await db.products.count_documents({"template_id": tpl["id"]}) == 1
    # Satu varian (POST /products): penghitung 3 → -004 dimiliki produk asing → -005.
    await db.products.insert_one({"id": "prod_k1_asing4", "sku": f"{art}-004-A", "name": "Asing 4"})
    basi["sisa"] = 1
    r = await klien.post("/api/products", headers=kepala_admin, json={
        "name": "Kain Biru", "template_id": tpl["id"], "variant_options": {"color": "BIRU"}, "fabric_type": "woven",
        "stage": "finished", "gramasi": 120, "lebar": 1.5, "base_unit": "meter", "category": "K1 Bentrok"})
    assert r.status_code == 200 and r.json()["sku"] == f"{art}-005-A", r.text
    assert await db.products.count_documents({"sku": {"$regex": f"^{art}-"}}) == 5
    # Kombinasi yang memang sudah ada tetap 409 (bukan dicoba ulang).
    r = await klien.post("/api/products", headers=kepala_admin, json={
        "name": "Kain Biru 2", "template_id": tpl["id"], "variant_options": {"color": "BIRU"}, "fabric_type": "woven",
        "stage": "finished", "gramasi": 120, "lebar": 1.5, "base_unit": "meter", "category": "K1 Bentrok"})
    assert r.status_code == 409, r.text


def _csv(rows):
    kolom = sorted({k for r in rows for k in r})
    out = io.StringIO()
    out.write(",".join(kolom) + "\n")
    for r in rows:
        out.write(",".join(str(r.get(k, "")) for k in kolom) + "\n")
    return out.getvalue().encode("utf-8")


async def _impor(klien, hdr, rows, dry_run=False):
    r = await klien.post("/api/master-data/import-products", headers=hdr, params={"dry_run": dry_run},
                         files={"file": ("produk.csv", _csv(rows), "text/csv")})
    assert r.status_code == 200, r.text
    return r.json()


async def test_impor_csv_baris_baru_dapat_kode(klien, kepala_admin, db, master):
    dasar = {"category": "K1 Impor", "stage": "finished", "fabric_type": "woven", "gramasi": "120", "lebar": "1.5",
             "base_unit": "meter", "price": "45000"}
    await db.product_templates.insert_one({"id": "tpl_k1_imp_lama", "name": "Impor Lama", "sku_prefix": "KNWVN0055",
                                           "stage": "finished", "fabric_type": "woven", "status": "active",
                                           "axes": [], "created_at": "2026-01-01T00:00:00+00:00"})
    # Induk yang sudah diganti kodenya (bentuk hasil Task 4; ruang nomor CS/IM, tidak memengaruhi benih KF & ST).
    await db.product_templates.insert_one({"id": "tpl_k1_imp_ganti", "name": "Sudah Diganti",
                                           "sku_prefix": f"CS-IM{YY}000777-L-ABC", "stage": "finished",
                                           "fabric_type": "woven", "status": "active",
                                           "axes": [{"key": "color", "label": "Warna", "options": [
                                               {"code": "HIJAU", "label": "Hijau", "value": "", "hex": ""}]}],
                                           "created_at": "2026-01-01T00:00:00+00:00"})
    await db.products.insert_many([
        {"id": "prod_k1_imp_ada", "sku": "KNWVN0055-NVY", "name": "Ada", "template_id": "tpl_k1_imp_lama",
         "stage": "finished", "fabric_type": "woven", "gramasi": 120, "lebar": 1.5, "status": "active", "price": 1,
         "updated_at": "2026-01-01T00:00:00+00:00", "created_at": "2026-01-01T00:00:00+00:00"},
        {"id": "prod_k1_imp_lama", "sku": f"CS-IM{YY}000777-L-ABC-001", "kode_lama": ["TMP-K1LAMA-A"],
         "name": "Sudah diganti kode", "template_id": "tpl_k1_imp_ganti", "stage": "finished", "fabric_type": "woven",
         "gramasi": 120, "lebar": 1.5, "status": "active", "price": 1, "color": "Hijau", "grade": "A",
         "variant_attrs": {"color": "Hijau"}, "variant_options": {"color": "HIJAU"}, "nomor_warna": 1,
         "updated_at": "2026-01-01T00:00:00+00:00", "created_at": "2026-01-01T00:00:00+00:00"},
    ])
    rows = [
        {**dasar, "name": "Rayon Impor Merah", "color": "Merah", "pt": "KF", "asal": "impor", "pemasok": "ABC"},
        {**dasar, "name": "Katun Biru", "color": "Biru", "pt": "ST", "asal": "L", "pemasok": "SUP-K1002",
         "induk": "Katun K1"},
        {**dasar, "name": "Katun Kuning", "color": "Kuning", "pt": "ST", "asal": "L", "pemasok": "SUP-K1002",
         "induk": "Katun K1", "grade": "B"},
        {**dasar, "name": "Ada diperbarui", "sku": "KNWVN0055-NVY", "price": "99000"},
        {**dasar, "name": "Lewat kode lama", "sku": "TMP-K1LAMA-A", "price": "77000"},
        {**dasar, "name": "SKU ngarang", "sku": "NGARANG-01"},
        {**dasar, "name": "Pemasok tanpa kode", "color": "Putih", "pt": "KF", "asal": "lokal", "pemasok": "SUP-K1003"},
        {**dasar, "name": "Tanpa PT", "color": "Putih", "asal": "lokal", "pemasok": "ABC"},
    ]
    # Uji kering: tidak menulis, tidak mengonsumsi nomor.
    kering = await _impor(klien, kepala_admin, rows, dry_run=True)
    assert (kering["created"], kering["updated"], len(kering["errors"])) == (3, 2, 3), kering
    assert await _urut(db, KANDA, "IM") == 0 and await _urut(db, KSC, "IM") == 0
    assert not await db.products.find_one({"name": "Katun Biru"})

    hasil = await _impor(klien, kepala_admin, rows)
    assert (hasil["created"], hasil["updated"]) == (3, 2), hasil
    galat = " | ".join(hasil["errors"])
    assert "Baris 7" in galat and "NGARANG-01" in galat, galat
    assert "Baris 8" in galat and "pemasok" in galat.lower(), galat
    assert "Baris 9" in galat and "PT" in galat, galat
    rayon = await db.products.find_one({"name": "Rayon Impor Merah"}, {"_id": 0})
    assert rayon["sku"] == f"KF-IM{YY}000001-I-ABC-001-A" and rayon["nomor_warna"] == 1, rayon
    tpl = await db.product_templates.find_one({"id": rayon["template_id"]}, {"_id": 0})
    assert (tpl["sku_prefix"], tpl["pt_pendaftar"], tpl["origin"], tpl["supplier_id"]) == \
        (f"KF-IM{YY}000001-I-ABC", KANDA, "impor", SUP_ABC)
    # Baris ber-`induk` sama → satu artikel, warna urut; grade B berakhiran.
    biru = await db.products.find_one({"name": "Katun Biru"}, {"_id": 0})
    kuning = await db.products.find_one({"name": "Katun Kuning"}, {"_id": 0})
    assert biru["template_id"] == kuning["template_id"]
    assert (biru["sku"], kuning["sku"]) == (f"ST-IM{YY}000001-L-XYZ-001-A", f"ST-IM{YY}000001-L-XYZ-002-B"), (biru, kuning)
    assert (await db.product_templates.find_one({"id": biru["template_id"]}))["name"] == "Katun K1"
    # Baris ber-SKU lama / kode lama memperbarui produk itu; SKU tidak berubah.
    ada = await db.products.find_one({"id": "prod_k1_imp_ada"}, {"_id": 0})
    assert (ada["sku"], ada["name"], ada["price"]) == ("KNWVN0055-NVY", "Ada diperbarui", 1.0), ada   # PP-08 (A13): impor barang tidak mengganti harga yang ada
    lama = await db.products.find_one({"id": "prod_k1_imp_lama"}, {"_id": 0})
    assert (lama["sku"], lama["price"], lama["color"]) == (f"CS-IM{YY}000777-L-ABC-001", 1.0, "Hijau"), lama
    assert not await db.products.find_one({"sku": {"$in": ["NGARANG-01", "TMP-K1LAMA-A"]}})
    assert {k["sku"] for k in hasil["kode_baru"]} == {rayon["sku"], biru["sku"], kuning["sku"]}, hasil["kode_baru"]


DASAR_IMPOR = {"stage": "finished", "fabric_type": "woven", "gramasi": "120", "lebar": "1.5", "base_unit": "meter",
               "price": "45000"}


async def test_impor_ke_induk_ada_cek_akses(klien, kepala_admin, db, master, akun, sesi):
    """Baris impor ber-`induk` = kode artikel yang ada → cek akses SAMA dengan POST /products (induk terlihat & boleh
    dikelola: eksklusivitas, lini). Hanya baris yang lolos pemeriksaan dihitung/dibuat (uji kering = sungguhan)."""
    tpl = await _buat(klien, kepala_admin, induk("K1 Impor Akses", axes=[_warna("Merah", "Biru")]))
    art = tpl["sku_prefix"]
    await db.product_templates.update_one({"id": tpl["id"]}, {"$set": {"line_code": "woven"}})
    rows = [{**DASAR_IMPOR, "category": "K1 Impor Akses", "name": "Ke induk Merah", "color": "Merah", "induk": art},
            {**DASAR_IMPOR, "category": "K1 Impor Akses", "name": "Ke induk Hijau", "color": "Hijau", "induk": art}]
    # Akun pengimpor berpagar lini knit → induk lini woven tidak boleh disentuh: semua baris galat, tidak ada varian.
    u = await akun("admin", email="k1.lini.knit@uji.id")
    await db.users.update_one({"id": u["id"]}, {"$set": {"allowed_line_codes": ["knit"]}})
    hasil = await _impor(klien, await sesi(u), rows)
    assert hasil["created"] == 0 and len(hasil["errors"]) == 2, hasil
    assert all("tidak ditemukan" in e or "lini" in e for e in hasil["errors"]), hasil["errors"]
    assert not await db.products.count_documents({"template_id": tpl["id"]})
    # Admin tanpa pagar: uji kering menghitung hanya baris yang lolos (Hijau bukan pilihan warna induk).
    kering = await _impor(klien, kepala_admin, rows, dry_run=True)
    assert (kering["created"], len(kering["errors"])) == (1, 1), kering
    assert "Baris 3" in kering["errors"][0] and "Warna" in kering["errors"][0], kering["errors"]
    hasil = await _impor(klien, kepala_admin, rows)
    assert hasil["created"] == 1 and [k["sku"] for k in hasil["kode_baru"]] == [f"{art}-001-A"], hasil


async def test_impor_periksa_baris_sebelum_induk_dibuat(klien, kepala_admin, db, master, monkeypatch):
    """Baris satu kelompok diperiksa SEBELUM induk dibuat: induk baru hanya lahir bila ≥1 baris akan tersimpan (nomor
    artikel tidak terbakar untuk induk kosong); sumbu induk hanya dari baris yang lolos; uji kering = hasil sungguhan."""
    await db.color_library.insert_one({"id": "clr_k1_eks", "code": "EXK1", "name": "Merah Eksklusif",
                                       "exclusive_customer_id": "cust_k1_lain", "exclusive_customer_name": "Toko Lain"})
    kat = {**DASAR_IMPOR, "category": "K1 Impor Periksa", "pt": "KF", "asal": "lokal", "pemasok": "ABC"}
    rows = [
        {**kat, "name": "Grup Merah", "color": "Merah", "induk": "Grup Periksa"},
        {**kat, "name": "Grup Hijau greige", "color": "Hijau", "induk": "Grup Periksa", "stage": "grey"},
        {**kat, "name": "Grup Merah lagi", "color": "Merah", "induk": "Grup Periksa"},
        {**kat, "name": "Grup Ungu B", "color": "Ungu", "grade": "B", "induk": "Grup Periksa"},
        {**kat, "name": "Hanya terkunci", "color": "Merah Eksklusif", "color_code": "EXK1", "induk": "Grup Gagal"},
    ]
    kering = await _impor(klien, kepala_admin, rows, dry_run=True)
    assert kering["created"] == 2, kering
    galat = " | ".join(kering["errors"])
    assert all(f"Baris {n}" in galat for n in (3, 4, 6)) and "Baris 2" not in galat and "Baris 5" not in galat, galat
    assert await _urut(db, KANDA, "IP") == 0, "uji kering tidak mengonsumsi nomor"

    hasil = await _impor(klien, kepala_admin, rows)
    assert hasil["created"] == 2 and len(hasil["errors"]) == 3, hasil
    galat = " | ".join(hasil["errors"])
    assert "stage" in galat and "ganda" in galat and "eksklusif" in galat, galat
    # Satu induk saja (Grup Periksa); "Grup Gagal" tidak lahir → hanya satu nomor dikonsumsi.
    assert await _urut(db, KANDA, "IP") == 1
    assert not await db.product_templates.find_one({"name": "Grup Gagal"})
    tpl = await db.product_templates.find_one({"name": "Grup Periksa"}, {"_id": 0})
    sumbu = {a["key"]: [o["label"] for o in a["options"]] for a in tpl["axes"]}
    assert sumbu == {"color": ["Merah", "Ungu"], "grade": ["A", "B"]}, sumbu
    assert sorted(k["sku"] for k in hasil["kode_baru"]) == [f"KF-IP{YY}000001-L-ABC-001-A",
                                                             f"KF-IP{YY}000001-L-ABC-002-B"], hasil["kode_baru"]

    # Gagal SESUDAH diperiksa (mis. tulis ditolak) → induk kosong dibatalkan, tidak ditinggal.
    from fastapi import HTTPException
    from services import product_variant_service as pvs

    async def tolak(*a, **k):
        raise HTTPException(409, "uji: simpan ditolak")
    monkeypatch.setattr(pvs, "save_product", tolak)
    hasil = await _impor(klien, kepala_admin, [{**kat, "name": "Batal", "color": "Biru"}])
    assert hasil["created"] == 0 and "uji: simpan ditolak" in hasil["errors"][0], hasil
    assert hasil["induk_dibatalkan"] == [f"KF-IP{YY}000002-L-ABC"], hasil
    assert not await db.product_templates.find_one({"sku_prefix": f"KF-IP{YY}000002-L-ABC"})
