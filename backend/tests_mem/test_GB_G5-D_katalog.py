"""G5-D — barang ke-501 dan toko ke-501 bisa ditemukan; dasbor kecil; daftar terpotong selalu diberi tanda."""
import json

import pytest

from core_utils import now_iso

BANYAK = 620
KSC = "ent_ksc"


@pytest.fixture(scope="module")
async def isi(aplikasi, db):
    await db.product_templates.insert_one({"id": "tpl_g5d", "name": "Induk Uji G5D", "code": "G5DT"})
    await db.products.insert_many([{
        "id": f"prd_kat_{i:04d}", "sku": f"KATG-{i:04d}", "name": f"Kain Katalog {i:04d}", "category": "Uji Besar" if i % 2 else "Uji Genap",
        "base_unit": "kg" if i == BANYAK - 1 else "yard", "price": 0 if i == 5 else 1000 + i, "status": "inactive" if i == 7 else "active",
        "color": f"Warna {i % 5}", "stage": None if i == 3 else "finished", "created_at": f"2020-01-01T00:{i // 60:02d}:{i % 60:02d}+00:00",
        **({"template_id": "tpl_g5d"} if i in (10, 11, 12) else {})} for i in range(BANYAK)])
    await db.customers.insert_many([{
        "id": f"cus_g5d_{i:04d}", "name": f"Toko Uji {i:04d}", "code": f"TU{i:04d}", "entity_id": KSC, "status": "inactive" if i == 4 else "active",
        "created_at": f"2020-01-01T00:{i // 60:02d}:{i % 60:02d}+00:00"} for i in range(BANYAK)])
    return f"prd_kat_{BANYAK - 1:04d}"


async def test_dasbor_tidak_mengirim_daftar_barang(isi, klien, kepala_admin):
    r = await klien.get("/api/dashboard", headers=kepala_admin)
    d = r.json()
    assert r.status_code == 200 and d["products"] == [] and d["metrics"]["products"] >= BANYAK
    assert len(d["customers"]) <= 120 and len(r.content) < 1024 * 1024


async def test_katalog_berhalaman_mencakup_semua_barang(isi, klien, kepala_admin):
    dilihat, hal = [], 1
    while True:
        r = (await klien.get("/api/products/katalog", headers=kepala_admin,
                             params={"q": "KATG-", "per": "barang", "page": hal, "page_size": 200})).json()
        dilihat += [p["id"] for p in r["items"]]
        if not r["has_more"]:
            break
        hal += 1
    assert r["total"] == BANYAK and len(dilihat) == len(set(dilihat)) == BANYAK
    p = r["items"][-1]
    assert {"entity_available_qty", "price", "sku"} <= set(p)


async def test_katalog_per_induk_dan_saringan(isi, klien, kepala_admin):
    async def cari(**p):
        return (await klien.get("/api/products/katalog", headers=kepala_admin, params={"q": "KATG-", "page_size": 200, **p})).json()
    r = await cari()
    assert (r["total"], r["total_varian"]) == (BANYAK - 2, BANYAK)   # tiga varian satu induk = satu kartu
    r = await cari(category="Uji Besar", per="barang")
    assert r["total"] == BANYAK // 2 and {p["category"] for p in r["items"]} == {"Uji Besar"}
    r = await cari(per="barang", harga_max=1001)
    assert {p["id"] for p in r["items"]} == {"prd_kat_0000", "prd_kat_0001", "prd_kat_0005"}
    r = await cari(per="barang", sort="price_desc", page_size=2)
    assert [p["id"] for p in r["items"]] == [isi, f"prd_kat_{BANYAK - 2:04d}"]
    r = await cari(per="barang", stok="ada")
    assert r["total"] == 0
    f = (await klien.get("/api/products/katalog/saringan", headers=kepala_admin)).json()
    assert {"Uji Besar", "Uji Genap"} <= set(f["categories"]) and "Warna 3" in f["colors"]


async def test_pemilih_barang_menemukan_barang_paling_akhir(isi, klien, kepala_admin):
    r = await klien.get("/api/products", headers=kepala_admin)
    assert len(r.json()) == 500 and r.headers["x-truncated"] == "1" and int(r.headers["x-total-count"]) >= BANYAK
    r = (await klien.get("/api/products", headers=kepala_admin, params={"q": "KATG-0619", "page": 1, "page_size": 30})).json()
    assert [p["id"] for p in r["items"]] == [isi] and r["items"][0]["base_unit"] == "kg"
    r = (await klien.get("/api/products", headers=kepala_admin, params={"ids": f"{isi},prd_kat_0001", "page": 1})).json()
    assert {p["id"] for p in r["items"]} == {isi, "prd_kat_0001"} and r["total"] == 2
    r = (await klien.get("/api/products", headers=kepala_admin, params={"induk": "tpl_g5d", "page": 1})).json()
    assert [p["id"] for p in r["items"]] == ["prd_kat_0010", "prd_kat_0011", "prd_kat_0012"] and r["items"][0]["template_name"] == "Induk Uji G5D"
    r = (await klien.get("/api/products", headers=kepala_admin, params={"q": "KATG-0007", "aktif": True, "page": 1})).json()
    assert r["items"] == []
    r = (await klien.get("/api/products", headers=kepala_admin, params={"q": "KATG-0003", "stage": "finished", "page": 1})).json()
    assert [p["id"] for p in r["items"]] == ["prd_kat_0003"]   # data lama tanpa tahap = kain jadi


async def test_saringan_sah_dipesan_sama_dengan_aturannya(isi, db):
    from services import rnd_gate
    contoh = [{"id": f"o{i}", "sku": f"G5DO-{i}", "g5d_o": 1, **d} for i, d in enumerate([
        {"status": "active"}, {}, {"status": "inactive"}, {"status": "active", "lifecycle": "production"}, {"status": "active", "lifecycle": " Active "},
        {"status": "active", "lifecycle": "sampling"}, {"status": "active", "lifecycle": ""}, {"status": "active", "lifecycle": "discontinued"},
        {"status": "active", "dibuat_dari": {"sebab": rnd_gate.SEBAB_VARIAN_GRADE}, "needs_review": True,
         "needs_review_reasons": [f"x {rnd_gate.HARGA_GRADE_PENANDA} y"]}])]
    await db.products.insert_many([dict(c) for c in contoh])
    try:
        lolos = {p["id"] async for p in db.products.find({"$and": [{"g5d_o": 1}, rnd_gate.kueri_orderable()]}, {"id": 1})}
        assert lolos == {c["id"] for c in contoh if rnd_gate.is_orderable(c)}
    finally:
        await db.products.delete_many({"g5d_o": 1})


async def test_toko_paling_akhir_bisa_dicari_dan_daftar_terpotong_bertanda(isi, klien, kepala_admin):
    r = await klien.get("/api/customers", headers=kepala_admin, params={"with_credit": False})
    assert len(r.json()) == 500 and r.headers["x-truncated"] == "1" and int(r.headers["x-total-count"]) >= BANYAK
    for tambahan, ada in (({}, True), ({"for_order": True}, False)):   # nonaktif: ada di daftar biasa, tidak di pemilih pesanan
        r = (await klien.get("/api/customers", headers=kepala_admin, params={"with_credit": False, "q": "TU0004", "page": 1, **tambahan})).json()
        assert [c["id"] for c in r["items"]] == (["cus_g5d_0004"] if ada else [])
    r = (await klien.get("/api/customers", headers=kepala_admin, params={"for_order": True, "q": "Toko Uji 0619", "page": 1, "page_size": 30})).json()
    assert [c["id"] for c in r["items"]] == ["cus_g5d_0619"] and r["total"] == 1
    r = (await klien.get("/api/customers", headers=kepala_admin, params={"with_credit": False, "ids": "cus_g5d_0001,cus_g5d_0619"})).json()
    assert {c["id"] for c in r} == {"cus_g5d_0001", "cus_g5d_0619"}


async def test_sales_tidak_menemukan_barang_lewat_kode_yang_disamarkan(isi, klien, db, akun, sesi):
    """Pencarian halaman server tidak boleh membocorkan bagian kode yang disembunyikan dari peran itu."""
    await db.products.insert_one({"id": "prd_kat_samar", "sku": "ZZG5-I-PMSKRHS-01", "name": "Kain Samar", "status": "active",
                                  "created_at": now_iso()})
    try:
        kepala = await sesi(await akun("sales"))
        for jalur in ("/api/products", "/api/products/katalog"):
            r = (await klien.get(jalur, headers=kepala, params={"q": "Kain Samar", "page": 1, "page_size": 20})).json()
            terlihat = next(p["sku"] for p in r["items"] if p["id"] == "prd_kat_samar")
            if "PMSKRHS" not in terlihat:
                r = (await klien.get(jalur, headers=kepala, params={"q": "PMSKRHS", "page": 1, "page_size": 20})).json()
                assert "prd_kat_samar" not in json.dumps(r)
    finally:
        await db.products.delete_one({"id": "prd_kat_samar"})


async def test_margin_katalog_per_halaman_sama_dengan_seluruhnya(isi, klien, kepala_admin):
    async def ambil(**p):
        return (await klien.get("/api/costing/wac", headers=kepala_admin, params=p)).json()
    semua = [r for r in await ambil() if r["sku"].startswith("KATG-")]
    hal = await ambil(page=2, page_size=100, q="KATG-")
    assert hal["total"] == len(semua) == BANYAK - 1 and hal["items"] == semua[100:200]
    r = await ambil(ringkas=True, segar=True)
    lengkap = await ambil()
    persen = [x["margin_pct"] for x in lengkap if x["margin_pct"] is not None]
    assert (r["products"], r["tanpa"], r["rendah"]) == (
        len(lengkap), sum(x["source"] == "none" for x in lengkap), sum(p < 15 for p in persen))
    assert {"Uji Besar", "Uji Genap"} <= set(r["kategori"])
    assert (await ambil(page=1, masalah="tanpa", kategori="Uji Besar", q="KATG-"))["total"] == sum(
        x["source"] == "none" and x["category"] == "Uji Besar" for x in semua)


async def test_cocokkan_warna_per_halaman_dan_dicari(isi, klien, kepala_admin):
    async def ambil(**p):
        return (await klien.get("/api/color-library/pencocokan", headers=kepala_admin, params=p)).json()
    semua = await ambil()
    hal = await ambil(page=1, page_size=2)
    assert hal["items"] == semua["items"][:2] and hal["total"] == len(semua["items"]) and hal["ringkas"] == semua["ringkas"]
    cari = await ambil(page=1, q="warna 3")
    assert [x["nama"].lower() for x in cari["items"]] == ["warna 3"] and cari["ringkas"] == semua["ringkas"]


async def test_ekatalog_memuat_barang_paling_akhir_berikut_isi_lengkapnya(isi, klien, kepala_admin, db):
    from services import ekatalog_barang as eb
    aktor = {"id": "user_uji", "role": "admin"}
    ringkas = {p["id"]: p for p in await eb.daftar_tawar(aktor)}
    assert isi in ringkas and "price" not in ringkas[isi]                     # daftar awal ringkas, tanpa batas jumlah
    [(artikel, _, varian)] = await eb.pilih_artikel(aktor, KSC, "", {"barang": [{"artikel": "tpl_g5d", "warna": []}]})
    assert artikel == "tpl_g5d" and [(v["id"], v["price"]) for v in varian] == [(f"prd_kat_{i:04d}", 1000 + i) for i in (10, 11, 12)]
