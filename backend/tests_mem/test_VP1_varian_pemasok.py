"""VP-1 — satu artikel, pemasok berbeda = varian berbeda (U01, U04, V1; `docs/gelombang-besar/SPEK_VARIAN_PEMASOK.md` §1, §5).

Artikel berkode pendek (`KF-VA26000001`), kode varian tetap lengkap. Sakelar `katalog.pemasok_kedua` per PT: di sini menyala untuk
Kanda (KF) dan mati untuk Sukacita (ST), jadi kedua keadaan diuji berdampingan.

    python -m pytest backend/tests_mem/test_VP1_varian_pemasok.py -n 0 -q
"""
import uuid
from typing import Any, Dict

import pytest

from pembantu import AKTOR_UJI
from services.book_date import tanggal_buku

pytestmark = pytest.mark.anyio

KF, ST = "ent_kanda", "ent_ksc"
GST, SRT, GZF, BLM = "sup_vp1_gst", "sup_vp1_srt", "sup_vp1_gzf", "sup_vp1_blm"
NAMA_PEMASOK = ("Gistex", "Suritex", "Guangzhou")
YY = tanggal_buku()[2:4]


@pytest.fixture(scope="module")
async def master(db):
    for i, (nama, kode) in enumerate({"VP1 A": "VA", "VP1 B": "VB", "VP1 C": "VC", "VP1 D": "VD", "VP1 E": "VE", "VP1 F": "VF",
                                      "Woven VP1": "VG"}.items()):
        await db.product_categories.insert_one({"id": f"cat_vp1_{i}", "code": nama.upper(), "name": nama, "kode2": kode,
                                                "base_unit": "meter", "status": "active", "sort_order": 80 + i})
    await db.suppliers.insert_many([
        {"id": GST, "code": "SUP-V1001", "name": "Gistex", "kode_singkat": "GST", "status": "active", "origin_type": "local", "entity_id": "all"},
        {"id": SRT, "code": "SUP-V1002", "name": "Suritex", "kode_singkat": "SRT", "status": "active", "origin_type": "local", "entity_id": "all"},
        {"id": GZF, "code": "SUP-V1003", "name": "Guangzhou Fashion", "kode_singkat": "GZF", "status": "active", "origin_type": "import",
         "entity_id": "all"},
        {"id": BLM, "code": "SUP-V1004", "name": "Belum Berkode", "status": "active", "origin_type": "local", "entity_id": "all"}])
    await db.system_settings.update_one({"scope": KF}, {"$set": {"katalog.pemasok_kedua": True}}, upsert=True)
    return True


def _galat(r):
    d = r.json().get("detail")
    return d.get("code") if isinstance(d, dict) else d


def _warna(*labels):
    return {"key": "color", "label": "Warna", "options": [{"label": x} for x in labels]}


def _grade(*labels):
    return {"key": "grade", "label": "Grade", "options": [{"label": x, "code": x} for x in labels]}


def _isi(kategori: str, **kw) -> Dict[str, Any]:
    return {"name": f"CERUTY {uuid.uuid4().hex[:4]}", "category": kategori, "fabric_type": "woven", "stage": "finished", "gramasi": 120,
            "lebar": 1.5, "base_unit": "meter", "base_price": 50000, "pt_pendaftar": KF, "axes": [_warna("HITAM", "MAUVE"), _grade("A")],
            **kw}


async def _artikel(klien, h, kategori: str, **kw) -> Dict[str, Any]:
    r = await klien.post("/api/product-templates", headers=h, json=_isi(kategori, **kw))
    assert r.status_code == 200, r.text
    return r.json()


async def _varian(klien, h, tid: str, **isi) -> Dict[str, Dict[str, Any]]:
    r = await klien.post(f"/api/product-templates/{tid}/generate-variants", headers=h, json=isi)
    assert r.status_code == 200, r.text
    return {v["sku"]: v for v in r.json()["variants"]}


async def _pastikan(tid, warna, mutu, sup, **kw):
    from services import varian_pemasok_service as vps
    return await vps.pastikan(tid, warna, mutu, sup, actor=AKTOR_UJI, entity_id=KF, **kw)


# ─── satu artikel, dua pemasok ───────────────────────────────────────────────────────────────────────────────────────

async def test_dua_pemasok_warna_sama_di_satu_artikel(klien, kepala_admin, db, master):
    tpl = await _artikel(klien, kepala_admin, "VP1 A")
    assert tpl["sku_prefix"] == f"KF-VA{YY}000001", "kode artikel tanpa asal dan pemasok"
    assert not {"supplier_id", "supplier", "origin"} & set(tpl), "pemasok dan asal bukan isian artikel lagi"
    gst = await _varian(klien, kepala_admin, tpl["id"], supplier_id=GST)
    assert sorted(gst) == [f"KF-VA{YY}000001-L-GST-001-A", f"KF-VA{YY}000001-L-GST-002-A"]
    hasil = await _pastikan(tpl["id"], "HITAM", "A", SRT)
    srt = hasil["produk"]
    assert hasil["dibuat"] and srt["sku"] == f"KF-VA{YY}000001-L-SRT-001-A", "nomor warna 001 = warna yang sama di semua pemasok"
    # Pemasok impor di artikel yang sama: asalnya sendiri.
    gzf = (await _pastikan(tpl["id"], "HITAM", "A", GZF))["produk"]
    assert gzf["sku"] == f"KF-VA{YY}000001-I-GZF-001-A" and gzf["origin"] == "impor"
    a = gst[f"KF-VA{YY}000001-L-GST-001-A"]
    assert {a["kelompok_jual"], srt["kelompok_jual"], gzf["kelompok_jual"]} == {f"{tpl['id']}:001:A"}, "satu kelompok jual"
    assert [x["versi_pemasok"] for x in (a, srt, gzf)] == [1, 2, 3]
    assert len({x["variant_key"] for x in (a, srt, gzf)}) == 3
    # Sudah ada → dipakai, tidak dibuat dua kali.
    lagi = await _pastikan(tpl["id"], "HITAM", "A", SRT)
    assert not lagi["dibuat"] and lagi["produk"]["id"] == srt["id"]
    art = await db.product_templates.find_one({"id": tpl["id"]}, {"_id": 0})
    assert [(e["identitas"], e["kode"], e["asal"], e["nomor"]) for e in art["pemasok"]] == \
        [(GST, "GST", "lokal", 1), (SRT, "SRT", "lokal", 2), (GZF, "GZF", "impor", 3)]


async def test_nama_dan_label_tidak_memuat_pemasok(klien, kepala_admin, db, master):
    tpl = await _artikel(klien, kepala_admin, "VP1 A")
    await _varian(klien, kepala_admin, tpl["id"], supplier_id=GST)
    await _pastikan(tpl["id"], "MAUVE", "A", SRT)
    async for p in db.products.find({"template_id": tpl["id"]}, {"_id": 0}):
        teks = f"{p['name']} {p['variant_label']} {p.get('variant')} {p['variant_attrs']}"
        assert not any(n.lower() in teks.lower() for n in (*NAMA_PEMASOK, "GST", "SRT", GST, SRT)), teks
        assert "supplier" not in p["variant_attrs"]


async def test_harga_versi_baru_disalin_dan_ditandai(klien, kepala_admin, db, master):
    tpl = await _artikel(klien, kepala_admin, "VP1 A", base_price=0)
    gst = await _varian(klien, kepala_admin, tpl["id"], supplier_id=GST, base_price=61500)
    srt = (await _pastikan(tpl["id"], "MAUVE", "A", SRT))["produk"]
    assert srt["price"] == 61500, "tidak lahir berharga nol"
    assert srt["needs_review"] and "Harga jual disalin dari" in srt["needs_review_reasons"][0], srt["needs_review_reasons"]
    assert not any(v["needs_review_reasons"] and "disalin" in v["needs_review_reasons"][0] for v in gst.values())


async def test_warna_baru_dan_nama_yang_sudah_dipakai(klien, kepala_admin, db, master):
    """"43" milik Suritex bukan "43" milik Gistex: orang yang memilih, tidak dicocokkan dari namanya."""
    tpl = await _artikel(klien, kepala_admin, "VP1 A", axes=[_warna("HITAM", "43"), _grade("A")])
    await _varian(klien, kepala_admin, tpl["id"], supplier_id=GST)
    with pytest.raises(Exception) as e:
        await _pastikan(tpl["id"], {"label": "43"}, "A", SRT)
    assert e.value.status_code == 409 and e.value.detail["code"] == "NAMA_WARNA_DIPAKAI" and e.value.detail["warna"] == "43"
    with pytest.raises(Exception) as e:   # nama warna dibaca sales dan pelanggan
        await _pastikan(tpl["id"], {"label": "43 Suritex"}, "A", SRT)
    assert e.value.detail["code"] == "NAMA_WARNA_MEMUAT_PEMASOK"
    baru = (await _pastikan(tpl["id"], {"label": "43 tua"}, "A", SRT))["produk"]
    assert baru["sku"].endswith("-L-SRT-003-A"), "warna baru = nomor berikutnya di artikel itu, bukan nomor pertama pemasoknya"
    lagi = (await _pastikan(tpl["id"], "HITAM", "A", SRT))["produk"]
    assert lagi["sku"].endswith("-L-SRT-001-A")


async def test_nomor_warna_berikut_di_artikel_pendek(klien, kepala_admin, db, master):
    """Nomor warna dibaca dari semua pemasok artikel itu, juga bila penghitung di artikelnya hilang."""
    from services import kode_produk_service as kps
    tpl = await _artikel(klien, kepala_admin, "VP1 A", axes=[_warna("HITAM", "MAUVE", "NAVY"), _grade("A")])
    await _varian(klien, kepala_admin, tpl["id"], supplier_id=GST, axes=[{**tpl["axes"][0], "options": tpl["axes"][0]["options"][:2]}, tpl["axes"][1]])
    await db.product_templates.update_one({"id": tpl["id"]}, {"$set": {"nomor_warna_terakhir": 0}})
    assert await kps.nomor_warna_berikut(tpl["id"]) == 3
    assert (await _pastikan(tpl["id"], "NAVY", "A", SRT))["produk"]["sku"].endswith("-L-SRT-003-A")


# ─── mutu ────────────────────────────────────────────────────────────────────────────────────────────────────────────

async def test_roll_gistex_turun_mutu_tidak_masuk_b_suritex(klien, kepala_admin, db, master):
    from services import grade_variant_service as gvs
    from services.roll_service import create_inbound_roll
    tpl = await _artikel(klien, kepala_admin, "VP1 B")
    gst = await _varian(klien, kepala_admin, tpl["id"], supplier_id=GST)
    a = gst[f"KF-VB{YY}000001-L-GST-001-A"]
    b_srt = (await _pastikan(tpl["id"], "HITAM", "B", SRT))["produk"]     # B milik Suritex sudah ada lebih dulu
    assert b_srt["sku"] == f"KF-VB{YY}000001-L-SRT-001-B"
    roll = await create_inbound_roll(a["id"], "wh_vp1", KF, 40.0, lot="L1", dye_lot="L1", unit_cost=1000.0)
    rencana = await gvs.siapkan(await db.inventory_rolls.find_one({"id": roll["id"]}, {"_id": 0}), "B", actor=AKTOR_UJI)
    ke = rencana["ke"]
    assert ke["id"] != b_srt["id"], "roll Gistex tidak boleh pindah ke barang Suritex"
    assert ke["sku"] == f"KF-VB{YY}000001-L-GST-001-B"
    assert ke["supplier_id"] == GST and ke["versi_pemasok"] == 1 and ke["kelompok_jual"] == f"{tpl['id']}:001:B"
    assert ke["variant_options"]["supplier"] == GST


# ─── kode tidak diminta diketik ──────────────────────────────────────────────────────────────────────────────────────

async def test_artikel_pendek_tidak_meminta_kode_diketik(klien, kepala_admin, db, master):
    from services.rnd_spec_service import kode_sku_acc
    tpl = await _artikel(klien, kepala_admin, "VP1 C")
    assert (await kode_sku_acc({"template_id": tpl["id"]}))["mode"] == "otomatis"
    isi = {"name": f"{tpl['name']} HITAM A", "template_id": tpl["id"], "variant_options": {"color": "HITAM", "grade": "A"}, "fabric_type": "woven",
           "stage": "finished", "base_unit": "meter", "gramasi": 120, "lebar": 1.5, "category": tpl["category"], "price": 1000}
    r = await klien.post("/api/products", headers=kepala_admin, json=isi)
    assert r.status_code == 400 and _galat(r) == "PEMASOK_WAJIB", r.text
    r = await klien.post("/api/products", headers=kepala_admin, json={**isi, "supplier_id": BLM})
    assert r.status_code == 400 and _galat(r) == "KODE_BELUM_LENGKAP", r.text
    assert (await db.product_templates.find_one({"id": tpl["id"]}))["pemasok"] == [], "penolakan tidak mendaftarkan pemasok"
    r = await klien.post("/api/products", headers=kepala_admin, json={**isi, "supplier_id": GST})
    assert r.status_code == 200 and r.json()["sku"] == f"{tpl['sku_prefix']}-L-GST-001-A", r.text
    assert "asal" not in r.json()
    r = await klien.post("/api/products", headers=kepala_admin, json={**isi, "supplier_id": GST})
    assert r.status_code == 409, "kombinasi pemasok yang sama tetap ganda"
    # Satu pemasok saja → tidak ditanya lagi.
    r = await klien.post("/api/products", headers=kepala_admin, json={**isi, "variant_options": {"color": "MAUVE", "grade": "A"}})
    assert r.status_code == 200 and r.json()["sku"] == f"{tpl['sku_prefix']}-L-GST-002-A", r.text


async def test_pratinjau_kode(klien, kepala_admin, db, master):
    r = await klien.get("/api/product-templates/kode-pratinjau", headers=kepala_admin, params={"pt": KF, "kategori": "VP1 D"})
    assert r.json() == {"kode": f"KF-VD{YY}000001", "lengkap": True, "kurang": [], "pemasok_varian": True}, r.text
    # PT yang sakelarnya mati: jawabannya sama persis dengan sebelumnya.
    r = await klien.get("/api/product-templates/kode-pratinjau", headers=kepala_admin,
                        params={"pt": ST, "kategori": "VP1 D", "asal": "lokal", "supplier_id": GST})
    assert r.json() == {"kode": f"ST-VD{YY}000001-L-GST", "lengkap": True, "kurang": []}, r.text


# ─── sakelar mati ────────────────────────────────────────────────────────────────────────────────────────────────────

async def test_sakelar_mati_artikel_baru_tetap_kode_panjang(klien, kepala_admin, db, master):
    r = await klien.post("/api/product-templates", headers=kepala_admin, json=_isi("VP1 D", pt_pendaftar=ST))
    assert r.status_code == 400 and _galat(r) == "KODE_BELUM_LENGKAP", "asal dan pemasok tetap wajib"
    tpl = await _artikel(klien, kepala_admin, "VP1 D", pt_pendaftar=ST, asal="lokal", supplier_id=GST)
    assert tpl["sku_prefix"] == f"ST-VD{YY}000001-L-GST" and tpl["supplier_id"] == GST and "pemasok" not in tpl and "kode_baru" not in tpl
    v = await _varian(klien, kepala_admin, tpl["id"])
    for p in v.values():
        assert not {"kelompok_jual", "versi_pemasok"} & set(p) and "supplier" not in p["variant_options"], p
    r = await klien.post(f"/api/product-templates/{tpl['id']}/generate-variants", headers=kepala_admin, json={"supplier_id": SRT})
    assert r.status_code == 409 and _galat(r) == "PEMASOK_KEDUA_BELUM_DIBUKA", r.text
    with pytest.raises(Exception) as e:
        await _pastikan(tpl["id"], "HITAM", "A", SRT)
    assert e.value.detail["code"] == "ARTIKEL_KODE_PANJANG"


async def test_sakelar_mati_artikel_pendek_hanya_satu_pemasok(klien, kepala_admin, db, master):
    """Sesudah dipindahkan (VP-2) tetapi sebelum sakelarnya dinyalakan: artikel berkode pendek dengan satu pemasok."""
    tpl = await _artikel(klien, kepala_admin, "VP1 E")
    await _varian(klien, kepala_admin, tpl["id"], supplier_id=GST, axes=[{**tpl["axes"][0], "options": tpl["axes"][0]["options"][:1]}, tpl["axes"][1]])
    await db.product_templates.update_one({"id": tpl["id"]}, {"$set": {"pt_pendaftar": ST}})
    r = await klien.post(f"/api/product-templates/{tpl['id']}/generate-variants", headers=kepala_admin, json={"supplier_id": SRT})
    assert r.status_code == 409 and _galat(r) == "PEMASOK_KEDUA_BELUM_DIBUKA", r.text
    v = await _varian(klien, kepala_admin, tpl["id"])   # warna berikutnya, pemasok yang sama, tanpa ditanya
    assert list(v) == [f"{tpl['sku_prefix']}-L-GST-002-A"]


async def test_pemasok_yang_tercatat_tanpa_varian_bukan_pemasok_pertama(klien, kepala_admin, db, master):
    """Server mati sesudah pemasoknya tercatat, sebelum variannya ditulis: tidak mengunci artikel ke pemasok yang tidak punya barang."""
    tpl = await _artikel(klien, kepala_admin, "VP1 E")
    e = {"identitas": SRT, "supplier_id": SRT, "nama": "Suritex", "kode": "SRT", "asal": "lokal", "nomor": 1, "awalan": f"{tpl['sku_prefix']}-L-SRT",
         "sejak": "2026-12-28T00:00:00+00:00"}
    await db.product_templates.update_one({"id": tpl["id"]}, {"$set": {"pt_pendaftar": ST, "pemasok": [e]}})
    v = await _varian(klien, kepala_admin, tpl["id"], supplier_id=GST)
    assert {p["versi_pemasok"] for p in v.values()} == {2}
    from services import varian_pemasok_service as vps
    assert await vps.periksa_data() == []


# ─── pemasok varian tidak ikut berubah ───────────────────────────────────────────────────────────────────────────────

async def test_simpan_barang_tidak_menghapus_atau_mengganti_pemasok(klien, kepala_admin, db, master):
    tpl = await _artikel(klien, kepala_admin, "VP1 F")
    p = list((await _varian(klien, kepala_admin, tpl["id"], supplier_id=GST)).values())[0]
    kunci = p["variant_key"]
    url = f"/api/products/{p['id']}"
    r = await klien.patch(url, headers=kepala_admin, json={"data": {"variant_options": {"color": "HITAM", "grade": "A"}, "description": "x"}})
    assert r.status_code == 200, r.text
    simpan = await db.products.find_one({"id": p["id"]}, {"_id": 0})
    assert (simpan["variant_options"]["supplier"], simpan["variant_key"], simpan["description"]) == (GST, kunci, "x")
    for isi in ({"supplier": "Suritex"}, {"origin": "impor"}, {"variant_options": {"color": "HITAM", "grade": "A", "supplier": SRT}}):
        r = await klien.patch(url, headers=kepala_admin, json={"data": isi})
        assert r.status_code == 409 and _galat(r) == "IDENTITAS_VARIAN_TETAP", (isi, r.text)
    # Isian artikel: PT & kategori terkunci; pemasok & asal bukan isian artikel.
    for isi in ({"supplier_id": SRT}, {"asal": "impor"}, {"pt_pendaftar": ST}):
        r = await klien.patch(f"/api/product-templates/{tpl['id']}", headers=kepala_admin, json=isi)
        assert r.status_code == 409 and _galat(r) == "IDENTITAS_KODE_TERKUNCI", (isi, r.text)
    r = await klien.patch(f"/api/product-templates/{tpl['id']}", headers=kepala_admin, json={"supplier_id": GST, "asal": "lokal", "name": "CERUTY X"})
    assert r.status_code == 200, r.text


async def test_lima_puluh_satu_warna(klien, kepala_admin, db, master):
    banyak = [_warna(*[f"W{i}" for i in range(51)]), _grade("A")]
    tpl = await _artikel(klien, kepala_admin, "VP1 F", axes=banyak)
    assert len(tpl["axes"][0]["options"]) == 51
    r = await klien.post("/api/product-templates", headers=kepala_admin, json=_isi("VP1 F", pt_pendaftar=ST, asal="lokal", supplier_id=GST, axes=banyak))
    assert r.status_code == 400 and "1–50" in str(_galat(r)), r.text


# ─── yang terlihat sales ─────────────────────────────────────────────────────────────────────────────────────────────

async def test_sales_tidak_melihat_pemasok(klien, kepala_admin, akun, sesi, db, master):
    tpl = await _artikel(klien, kepala_admin, "VP1 F")
    await _varian(klien, kepala_admin, tpl["id"], supplier_id=GST)
    await _pastikan(tpl["id"], "HITAM", "A", SRT)
    h = await sesi(await akun("sales", entitas=(KF,)), entitas=KF)
    for url in (f"/api/product-templates/{tpl['id']}", "/api/product-templates", f"/api/products?template_id={tpl['id']}", "/api/products"):
        r = await klien.get(url, headers=h)
        assert r.status_code == 200, r.text
        for n in (*NAMA_PEMASOK, "GST-", "SRT-", GST, SRT, '"pemasok"', "identitas"):
            assert n not in r.text, (url, n)
    art = (await klien.get(f"/api/product-templates/{tpl['id']}", headers=h)).json()
    assert art["sku_prefix"] == tpl["sku_prefix"], "kode artikel pendek tidak punya bagian rahasia"
    assert {v["sku"] for v in art["variants"]} >= {f"{tpl['sku_prefix']}-•-•••-001-••"}


# ─── pembaca lain ────────────────────────────────────────────────────────────────────────────────────────────────────

async def test_peringatan_beda_pemasok_dibaca_dari_varian(klien, kepala_admin, db, master):
    from services import kode_produk_service as kps
    tpl = await _artikel(klien, kepala_admin, "VP1 F")
    a = list((await _varian(klien, kepala_admin, tpl["id"], supplier_id=GST)).values())[0]
    b = (await _pastikan(tpl["id"], "HITAM", "A", SRT))["produk"]
    p = await kps.peringatan_pemasok_beda(SRT, [{"product_id": a["id"]}, {"product_id": b["id"]}])
    assert [(x["produk"], x["pemasok_artikel"], x["pemasok_artikel_id"]) for x in p] == [(a["sku"], "Gistex", GST)]


async def test_daftar_artikel_menurut_pemasok_dan_kode_lama(klien, kepala_admin, db, master):
    tpl = await _artikel(klien, kepala_admin, "VP1 F")
    await _varian(klien, kepala_admin, tpl["id"], supplier_id=GZF)
    r = await klien.get("/api/product-templates", headers=kepala_admin, params={"supplier_id": GZF})
    assert tpl["id"] in [t["id"] for t in r.json()]
    await db.product_templates.update_one({"id": tpl["id"]}, {"$set": {"kode_lama": [f"{tpl['sku_prefix']}-I-GZF"]}})
    r = await klien.get("/api/product-templates", headers=kepala_admin, params={"search": f"{tpl['sku_prefix']}-I-GZF"})
    assert [t["id"] for t in r.json()] == [tpl["id"]], "kode artikel sebelum dipendekkan tetap menemukan artikelnya"


async def test_artikel_pendek_tetap_ketemu_lewat_kode_pemasoknya(klien, kepala_admin, akun, sesi, db, master):
    """"GST" dan kode artikel yang dulu tetap menemukan artikel Gistex sesudah kodenya dipendekkan. Sales tetap tidak bisa memakai kotak cari untuk menebak pemasok."""
    tpl = await _artikel(klien, kepala_admin, "VP1 A")
    await _varian(klien, kepala_admin, tpl["id"], supplier_id=GST)
    penuh = f"{tpl['sku_prefix']}-L-GST"
    assert (await db.product_templates.find_one({"id": tpl["id"]}))["pemasok"][0]["awalan"] == penuh
    await db.product_templates.update_one({"id": tpl["id"]}, {"$set": {"kode_lama": [penuh]}})
    sales = await sesi(await akun("sales", entitas=(KF,)), entitas=KF)

    async def cari(h, teks):
        r = await klien.get("/api/product-templates", headers=h, params={"search": teks})
        assert r.status_code == 200, r.text
        return tpl["id"] in {t["id"] for t in (r.json() if isinstance(r.json(), list) else r.json()["items"])}
    for teks in ("GST", "-L-GST", penuh, penuh.lower(), f'"{penuh}"', tpl["sku_prefix"]):
        assert await cari(kepala_admin, teks), teks
    assert not await cari(kepala_admin, "SRT")
    assert await cari(sales, tpl["sku_prefix"])
    for teks in ("GST", "-L-GST", "-L-", penuh, penuh.lower(), f'"{penuh}"', f" {penuh} "):
        assert not await cari(sales, teks), teks


async def test_nomor_urut_artikel_membaca_kode_pendek(db, master):
    from services import kode_produk_service as kps
    await db.product_templates.insert_one({"id": "tpl_vp1_urut", "sku_prefix": f"KF-VZ{YY}000041", "kode_baru": True, "pemasok": []})
    assert await kps._urut_terbesar("KF", "VZ", YY) == 41


async def test_impor_csv_dua_pemasok_satu_artikel(klien, kepala_admin, db, master):
    nama = f"CERUTY CSV {uuid.uuid4().hex[:4]}"
    kepala = "sku,name,category,color,grade,stage,fabric_type,gramasi,lebar,base_unit,price,pt,asal,pemasok,induk\n"
    baris = [f",{nama} HITAM,VP1 F,HITAM,A,finished,woven,120,1.5,meter,1000,KF,lokal,{s},{nama}\n" for s in ("GST", "SRT")]
    for kering in ("true", "false"):
        r = await klien.post(f"/api/master-data/import-products?dry_run={kering}", headers=kepala_admin,
                             files={"file": ("p.csv", (kepala + "".join(baris)).encode(), "text/csv")})
        assert r.status_code == 200 and r.json()["created"] == 2 and not r.json()["errors"], r.text
    tpl = await db.product_templates.find_one({"name": nama}, {"_id": 0})
    assert sorted([p["sku"] async for p in db.products.find({"template_id": tpl["id"]})]) == \
        [f"{tpl['sku_prefix']}-L-GST-001-A", f"{tpl['sku_prefix']}-L-SRT-001-A"]
