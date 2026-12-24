"""G5-B / S16 — titik warna barang diturunkan dari Pustaka Warna saat dibaca, dan "Cocokkan warna" untuk sisanya.

    python -m pytest "backend/tests_mem/test_GB_G5-B_warna.py" -n 0 -q
"""
from __future__ import annotations

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio


def _w(cid, code, name, hx, **lain):
    return {"id": cid, "code": code, "name": name, "hex": hx, "system": "KN", "family": "Netral", "status": "active",
            "created_at": now_iso(), **lain}


PUSTAKA = [
    _w("col_navy", "KN-BLU-01", "Navy", "1F2A44"), _w("col_hitam", "KN-BLK-01", "Hitam", "#101010"),
    _w("col_abu", "KN-GRY-02", "Abu Tua", "5A5F66"),
    _w("col_abu_mp", "KNM-ABU-TUA", "Abu Tua", "9A9A9A", family="Master Produk"),
    _w("col_aztec", "KNM-AZTEC", "Aztec", "B8B2A7", family="Master Produk"),   # hex pengganti, bukan warna aslinya
    _w("col_mint", "TCX-13-0117", "Green Ash", "A0DAA9", factory_name="Mint Lama"),
    _w("col_mati", "KN-RED-09", "Merah Mati", "AA0000", status="inactive"),
    _w("col_khusus", "KN-RED-01", "Merah Toko", "CC0000", exclusive_customer_id="cus_x"),
]


@pytest.fixture(scope="module")
async def dunia(db, aplikasi):
    await db.color_library.delete_many({})
    await db.color_library.insert_many([dict(x) for x in PUSTAKA])
    await db.products.delete_many({})
    dasar = {"base_unit": "yard", "status": "active", "stage": "production", "price": 1_000, "created_at": now_iso()}
    await db.products.insert_many([
        {**dasar, "id": f"prd_w{i}", "sku": f"W-{i}", "name": f"Kain {warna}", "color": warna, "color_code": kode, "color_hex": ""}
        for i, (warna, kode) in enumerate([("NAVY", "01"), ("Navy 2", "02"), ("Navy 2", "03"), ("Aztec", "HTMX"), ("14", "14"), ("Black", "")])])


async def test_urutan_sumber_warna(dunia):
    from services import warna_varian as wv
    pus = await wv.pustaka()

    def hx(**p):
        r = wv.warna_varian(p, pus)
        return r["hex"], r["sumber"]
    assert hx(color="Navy", color_hex="#abcdef") == ("#ABCDEF", "barang")
    assert hx(color="Hitam", color_ref={"id": "col_navy"}) == ("#1F2A44", "pustaka")
    assert hx(color="apa saja", color_code="kn-blk-01") == ("#101010", "pustaka")
    assert hx(color="  navy ") == ("#1F2A44", "nama") and hx(color="mint-lama") == ("#A0DAA9", "nama")
    assert hx(color="Abu Tua") == ("#5A5F66", "nama"), "warna pilihan didahulukan daripada warna hasil impor barang"
    # hex pengganti, warna nonaktif, warna khusus pelanggan lain, dan nomor polos: tidak ditebak
    for nama in ("Aztec", "Merah Mati", "Merah Toko", "14", "", None):
        assert hx(color=nama) == ("", ""), nama
    assert hx(color="Merah Toko", exclusive_customer_id="cus_x") == ("#CC0000", "nama")


async def test_dihitung_saat_dibaca_tanpa_menulis_barang(klien, sesi, akun, dunia, db):
    r = await klien.get("/api/products", headers=await sesi(await akun("sales")))
    p = {x["id"]: x for x in r.json()}
    assert p["prd_w0"]["warna_hex"] == "#1F2A44" and p["prd_w0"]["color_hex"] == ""
    assert p["prd_w3"]["warna_hex"] == "" and p["prd_w4"]["warna_hex"] == ""
    assert await db.products.count_documents({"color_hex": {"$nin": ["", None]}}) == 0
    assert await db.products.count_documents({"warna_hex": {"$exists": True}}) == 0


async def test_cocokkan_warna(klien, sesi, akun, dunia, db):
    md = await sesi(await akun("md"))
    j = (await klien.get("/api/color-library/pencocokan", headers=md)).json()
    per = {x["nama"]: x for x in j["items"]}
    assert set(per) == {"Navy 2", "Aztec", "14", "Black"} and per["Navy 2"]["jumlah_barang"] == 2
    assert j["ringkas"] == {"cocok": 1, "belum": 4}
    assert per["Navy 2"]["saran"][0]["id"] == "col_navy" and per["Black"]["saran"][0]["id"] == "col_hitam"
    assert per["14"]["saran"] == []
    assert all(s["id"] not in ("col_mati", "col_khusus", "col_aztec") for x in j["items"] for s in x["saran"])
    r = await klien.post("/api/color-library/pencocokan", headers=md, json={"nama": "Navy 2", "color_id": "col_navy"})
    assert r.status_code == 200, r.text
    p = {x["id"]: x for x in (await klien.get("/api/products", headers=md)).json()}
    assert p["prd_w1"]["warna_hex"] == p["prd_w2"]["warna_hex"] == "#1F2A44"
    # diubah: pindah ke warna lain, tidak tinggal di dua warna
    await klien.post("/api/color-library/pencocokan", headers=md, json={"nama": "navy  2", "color_id": "col_hitam"})
    assert [c["id"] async for c in db.color_library.find({"nama_barang": "navy 2"})] == ["col_hitam"]
    j = (await klien.get("/api/color-library/pencocokan", headers=md, params={"tampil": "cocok"})).json()
    baris = next(x for x in j["items"] if x["nama"] == "Navy 2")
    assert baris["sumber"] == "dicocokkan" and baris["warna"]["id"] == "col_hitam"
    # dilepas lagi
    r = await klien.post("/api/color-library/pencocokan", headers=md, json={"nama": "Navy 2", "color_id": ""})
    assert r.status_code == 200 and await db.color_library.count_documents({"nama_barang": "navy 2"}) == 0


async def test_cocokkan_ditolak(klien, sesi, akun, dunia):
    md = await sesi(await akun("md"))
    for isi, kode in (({"nama": "Navy 2", "color_id": "tidak_ada"}, 404), ({"nama": " ", "color_id": "col_navy"}, 400),
                      ({"nama": "Navy 2", "color_id": "col_khusus"}, 400)):
        assert (await klien.post("/api/color-library/pencocokan", headers=md, json=isi)).status_code == kode, isi


async def test_izin_cocokkan(klien, sesi, akun, dunia, peran_tanpa_acuan):
    lihat = await sesi(await akun(await peran_tanpa_acuan({"color": ["view"]})))
    ubah = await sesi(await akun(await peran_tanpa_acuan({"color": ["view", "update"]})))
    tanpa = await sesi(await akun(await peran_tanpa_acuan({"product": ["view"]})))
    isi = {"nama": "Navy 2", "color_id": "col_navy"}
    assert (await klien.get("/api/color-library/pencocokan", headers=lihat)).status_code == 200
    assert (await klien.post("/api/color-library/pencocokan", headers=lihat, json=isi)).status_code == 403
    assert (await klien.post("/api/color-library/pencocokan", headers=ubah, json=isi)).status_code == 200
    assert (await klien.get("/api/color-library/pencocokan", headers=tanpa)).status_code == 403


async def test_deretan_etalase_membawa_warna(klien, sesi, akun, dunia, db):
    await db.sales_orders.delete_many({})
    await db.sales_orders.insert_one({"id": "so_w", "entity_id": "ent_ksc", "status": "confirmed", "created_at": now_iso(),
                                      "items": [{"product_id": "prd_w0", "quantity": 1, "base_quantity": 1}]})
    r = await klien.get("/api/pos/sections", headers=await sesi(await akun("sales")))
    x = r.json()["bagian"][0]["barang"][0]
    assert x["color"] == "NAVY" and x["warna_hex"] == "#1F2A44"


async def test_nomor_warna_dicocokkan_per_artikel(klien, sesi, akun, dunia, db):
    """Nomor "14" di dua artikel adalah dua warna berbeda: cocokannya tidak boleh menular ke artikel lain."""
    md = await sesi(await akun("md"))
    dasar = {"base_unit": "yard", "status": "active", "stage": "production", "price": 1_000, "created_at": now_iso(), "color_hex": ""}
    await db.products.insert_many([
        {**dasar, "id": f"prd_n{i}", "sku": f"N-{i}", "name": f"{artikel} {nomor}", "color": nomor, "color_code": nomor,
         "template_id": f"ptpl_{artikel}", "template_name": artikel}
        for i, (artikel, nomor) in enumerate([("ALICE", "14A"), ("ALICE", "14A"), ("HIKARI", "14A"), ("HIKARI", "A - 1")])])
    try:
        baris = [x for x in (await klien.get("/api/color-library/pencocokan", headers=md)).json()["items"] if x["nama"] == "14A"]
        assert sorted((x["artikel_nama"], x["jumlah_barang"]) for x in baris) == [("ALICE", 2), ("HIKARI", 1)]
        r = await klien.post("/api/color-library/pencocokan", headers=md, json={"nama": "14A", "color_id": "col_navy"})
        assert r.status_code == 400 and "artikel" in r.json()["detail"], r.text
        alice = next(x for x in baris if x["artikel_nama"] == "ALICE")
        r = await klien.post("/api/color-library/pencocokan", headers=md,
                             json={"nama": "14A", "artikel": alice["artikel"], "color_id": "col_navy"})
        assert r.status_code == 200, r.text
        p = {x["id"]: x["warna_hex"] for x in (await klien.get("/api/products", headers=md)).json()}
        assert (p["prd_n0"], p["prd_n1"], p["prd_n2"]) == ("#1F2A44", "#1F2A44", "")
        r = await klien.post("/api/color-library/pencocokan", headers=md, json={"nama": "14A", "artikel": alice["artikel"], "color_id": ""})
        assert r.status_code == 200, r.text
        p = {x["id"]: x["warna_hex"] for x in (await klien.get("/api/products", headers=md)).json()}
        assert p["prd_n0"] == ""
    finally:
        await db.products.delete_many({"id": {"$regex": "^prd_n"}})
