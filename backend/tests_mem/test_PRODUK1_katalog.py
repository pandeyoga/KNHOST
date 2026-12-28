"""PRODUK-1 (T-11 s.d. T-17) — sisi server layar Produk & Varian dan Harga per Pelanggan.

* Catatan kerja pendaftaran (nama berkas, batch, pemasok, "PERKIRAAN") bukan keterangan produk: tidak tampil di artikel, varian, dan daftar
  barang; hanya yang boleh mengubah produk melihatnya sebagai catatan. Data lama tidak diubah saat dibaca, dan mengisi keterangan baru tidak
  ditolak sebagai "sudah diubah orang lain".
* Harga per Pelanggan terbuka berisi pelanggan yang sudah punya harga sendiri, dengan hitungan yang sama seperti kartu di layar pelanggannya.

    python -m pytest backend/tests_mem/test_PRODUK1_katalog.py -n 0 -q
"""
import pytest

from services import catatan_artikel as ca

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"
LAMA = ("Barang baru opname Gudang Woven PT Cipta Sandang batch 2 (berkas Persiapan_Barang_Baru_CST_Woven.xlsx), pemasok Gistex. Didaftarkan skrip atas "
        "perintah pemilik 22 Des 2026. Lebar 1.48 m & gramasi 160 g/m² PERKIRAAN (belum diukur; wajib untuk kain jadi woven) — lengkapi di Master "
        "Produk. Harga jual & HPP belum diisi. [BARANG-BARU-CST-B2]")
CAP = {"status": "active", "created_at": "2026-01-01T00:00:00+00:00", "updated_at": "2026-01-01T00:00:00+00:00"}


def test_memisahkan_catatan_dan_ukuran_perkiraan():
    d = ca.pisahkan({"description": LAMA, "gramasi": 160.0, "lebar": 1.48})
    assert d["description"] == "" and d["catatan_kerja"].startswith("Barang baru opname") and d["perkiraan"] == ["gramasi", "lebar"]
    assert ca.pisahkan({"description": LAMA, "gramasi": 172, "lebar": 1.48})["perkiraan"] == ["lebar"], "yang sudah diukur tidak bertanda lagi"
    biasa = ca.pisahkan({"description": "Kain ringan dan jatuh untuk gamis.", "gramasi": 160, "lebar": 1.48})
    assert biasa == {"description": "Kain ringan dan jatuh untuk gamis.", "catatan_kerja": "", "perkiraan": []}
    baru = ca.pisahkan({"description": "", "catatan_kerja": "Didaftarkan …", "perkiraan": {"lebar": 1.48}, "gramasi": 160, "lebar": 1.48})
    assert baru["perkiraan"] == ["lebar"]
    assert ca.susun_simpanan({"description": "Kain lembut"}, {"description": "baru"}) == {}
    assert ca.susun_simpanan({"description": LAMA}, {"name": "x"}) == {}


@pytest.fixture(scope="module")
async def ceruty(db):
    dasar = {"category": "Woven", "fabric_type": "woven", "stage": "finished", "motif": "Polos", "base_unit": "yard", "gramasi": 160, "lebar": 1.48,
             "supplier": "Gistex", "description": LAMA, **CAP}
    await db.product_templates.insert_one({"id": "ptpl_p1", "name": "CERUTY UJI", "sku_prefix": "CT-WV26000009-L-GST", "base_price": 0, "axes": [
        {"key": "color", "label": "Warna", "options": [{"code": "43", "label": "43", "value": "", "hex": ""}]}], **dasar})
    await db.products.insert_one({"id": "prod_p1", "sku": "CT-WV26000009-L-GST-008-A", "name": "CERUTY UJI 43", "template_id": "ptpl_p1", "price": 0, "color": "43", "grade": "A",
                                  "variant_attrs": {"color": "43"}, "variant_options": {"color": "43"}, "lifecycle": "produksi", "media": [], **dasar})
    return True


async def test_catatan_kerja_tidak_tampil_sebagai_keterangan(klien, akun, sesi, ceruty):
    md, sales = await sesi(await akun("md")), await sesi("sales@kainnusantara.id")
    a = (await klien.get("/api/product-templates/ptpl_p1", headers=md)).json()
    assert a["description"] == "" and a["catatan_kerja"].startswith("Barang baru opname") and a["perkiraan"] == ["gramasi", "lebar"]
    assert a["variants"][0]["description"] == ""
    s = (await klien.get("/api/product-templates/ptpl_p1", headers=sales)).json()
    daftar = (await klien.get("/api/products?ids=prod_p1", headers=sales)).text
    assert s["description"] == "" and "catatan_kerja" not in s and "catatan_kerja" not in s["variants"][0]
    for teks in (str(s), daftar):
        assert "Gistex" not in teks and "opname" not in teks and "PERKIRAAN" not in teks


async def test_atribut_pembeda_mengikuti_hak_lihat(klien, akun, sesi, db):
    """Daftar pilihan varian di artikelnya memakai hak yang sama dengan variannya, di rincian maupun di daftar."""
    sumbu = [{"key": "color", "label": "Warna", "options": [{"code": "43", "label": "43", "value": "", "hex": ""}]},
             {"key": "grade", "label": "Grade", "options": [{"code": "A", "label": "A", "value": "A", "hex": ""}]}]
    dasar = {"category": "Woven", "fabric_type": "woven", "stage": "finished", "base_unit": "yard", **CAP}
    await db.product_templates.insert_one({"id": "ptpl_p2", "name": "SUMBU UJI", "sku_prefix": "SUMBUUJI1", "base_price": 0, "axes": sumbu, **dasar})
    await db.products.insert_one({"id": "prod_p2", "sku": "SUMBUUJI1-43-A", "name": "SUMBU UJI 43 A", "template_id": "ptpl_p2", "price": 0, "color": "43", "grade": "A",
                                  "variant_attrs": {"color": "43", "grade": "A"}, "variant_options": {"color": "43", "grade": "A"}, "lifecycle": "produksi", "media": [], **dasar})
    for siapa, terlihat in ((await sesi(await akun("md")), ["color", "grade"]), (await sesi("sales@kainnusantara.id"), ["color"])):
        satu = (await klien.get("/api/product-templates/ptpl_p2", headers=siapa)).json()
        daftar = (await klien.get("/api/product-templates?search=SUMBU", headers=siapa)).json()
        daftar = daftar["items"] if isinstance(daftar, dict) else daftar
        assert [a["key"] for a in satu["axes"]] == terlihat
        assert [[a["key"] for a in t["axes"]] for t in daftar if t["id"] == "ptpl_p2"] == [terlihat]


async def test_menulis_keterangan_baru_memindahkan_catatannya(klien, akun, sesi, ceruty, db):
    md = await sesi(await akun("md"))
    r = await klien.patch("/api/product-templates/ptpl_p1", headers=md, json={"description": "Ringan dan jatuh.", "dilihat": {"description": ""}})
    assert r.status_code == 200, r.text
    t = await db.product_templates.find_one({"id": "ptpl_p1"})
    assert t["description"] == "Ringan dan jatuh." and t["catatan_kerja"] == LAMA and t["perkiraan"] == {"lebar": 1.48, "gramasi": 160.0}
    a = (await klien.get("/api/product-templates/ptpl_p1", headers=md)).json()
    assert a["description"] == "Ringan dan jatuh." and a["catatan_kerja"] == LAMA and a["perkiraan"] == ["gramasi", "lebar"]
    # Variannya mewarisi kalimat yang sama; keterangannya juga bisa diisi dan catatannya tidak hilang.
    r = await klien.patch("/api/products/prod_p1", headers=md, json={"data": {"description": "Warna 43."}, "dilihat": {"description": ""}})
    assert r.status_code == 200, r.text
    v = await db.products.find_one({"id": "prod_p1"})
    assert v["description"] == "Warna 43." and v["catatan_kerja"] == LAMA
    # Orang lain sudah mengubahnya sejak layar dibuka: tetap ditolak.
    r = await klien.patch("/api/product-templates/ptpl_p1", headers=md, json={"description": "Punya saya", "dilihat": {"description": ""}})
    assert r.status_code == 409


async def test_isian_layar_tidak_bisa_menulis_catatan_kerja(klien, akun, sesi, ceruty, db):
    md = await sesi(await akun("md"))
    await klien.patch("/api/products/prod_p1", headers=md, json={"data": {"motif": "Garis"}, "dilihat": {"motif": "Polos"}})
    await klien.patch("/api/product-templates/ptpl_p1", headers=md, json={"catatan_kerja": "diganti", "motif": "Garis", "dilihat": {"motif": "Polos"}})
    assert (await db.product_templates.find_one({"id": "ptpl_p1"}))["catatan_kerja"] == LAMA


@pytest.fixture(scope="module")
async def harga(db, ceruty):
    for i in ("a", "b", "mati"):
        await db.products.insert_one({"id": f"prod_h{i}", "sku": f"HP-{i}", "name": f"Kain {i}", "base_unit": "yard", "price": 50000, "stage": "finished", "category": "Woven", "lifecycle": "produksi",
                                      **CAP, "status": "inactive" if i == "mati" else "active"})
    await db.customers.insert_many([{"id": f"cust_h{i}", "name": n, "city": k, "entity_id": KSC, "assigned_sales_id": s, **CAP} for i, n, k, s in (
        ("1", "Toko Melati", "Bandung", "usr_lain"), ("2", "Toko Kenanga", "Solo", "usr_lain"), ("3", "Toko Tanpa Harga", "Solo", "usr_lain"))])
    p = {"entity_id": KSC, "is_listed": True, "valid_from": "2026-01-01T00:00:00+00:00", "valid_until": "", "sell_price": 45000, **CAP}
    await db.customer_prices.insert_many([
        {"id": "h1", "customer_id": "cust_h1", "customer_name": "Toko Melati", "product_id": "prod_ha", **p, "updated_at": "2026-05-01T00:00:00+00:00"},
        {"id": "h2", "customer_id": "cust_h1", "product_id": "prod_ha", **p, "created_at": "2026-02-01T00:00:00+00:00"},          # barang yang sama, harga lebih lama
        {"id": "h3", "customer_id": "cust_h1", "product_id": "prod_hb", **p, "status": "pending_approval"},
        {"id": "h4", "customer_id": "cust_h1", "product_id": "prod_hmati", **p},                                                      # barang nonaktif
        {"id": "h5", "customer_id": "cust_h2", "product_id": "prod_ha", **p, "valid_from": "2099-01-01T00:00:00+00:00", "updated_at": "2026-06-01T00:00:00+00:00"},   # terjadwal
        {"id": "h6", "customer_id": "cust_h3", "product_id": "prod_ha", **p, "status": "inactive"},
        {"id": "h7", "customer_id": "cust_h3", "product_id": "prod_ha", **p, "entity_id": "ent_kanda"}])
    await db.price_approvals.insert_one({"id": "pa1", "entity_id": KSC, "customer_id": "cust_h1", "product_id": "prod_hb", "status": "approved", "scope": "standing", "requested_price": 40000,
                                         "valid_from": "2026-01-01", "valid_until": "", "created_at": "2026-01-01T00:00:00+00:00"})
    return True


async def test_harga_per_pelanggan_terbuka_berisi(klien, sesi, harga):
    h = await sesi("admin@kainnusantara.id")
    r = (await klien.get("/api/customer-prices/pelanggan?page=1&page_size=10", headers=h)).json()
    assert [(x["name"], x["berlaku"], x["menunggu"], x["terjadwal"], x["khusus"]) for x in r["items"]] == [("Toko Kenanga", 0, 0, 1, 0), ("Toko Melati", 1, 1, 0, 1)]
    assert (r["total"], r["has_more"], r["items"][1]["city"]) == (2, False, "Bandung")
    assert [x["name"] for x in (await klien.get("/api/customer-prices/pelanggan?q=bandung", headers=h)).json()["items"]] == ["Toko Melati"]
    # Satu angka, satu rumus: sama dengan kartu di layar pelanggannya.
    g = (await klien.get("/api/customer-prices?customer_id=cust_h1&page=1&page_size=5", headers=h)).json()
    assert (g["with_customer_price"], g["pending_count"], g["with_special_price"]) == (1, 1, 1)


async def test_sales_hanya_melihat_pelanggannya(klien, sesi, harga, db):
    s = await sesi("sales@kainnusantara.id")
    assert (await klien.get("/api/customer-prices/pelanggan", headers=s)).json()["items"] == []
    u = await db.users.find_one({"email": "sales@kainnusantara.id"})
    await db.customers.update_one({"id": "cust_h1"}, {"$set": {"assigned_sales_id": u["id"]}})
    assert [x["name"] for x in (await klien.get("/api/customer-prices/pelanggan", headers=s)).json()["items"]] == ["Toko Melati"]
    assert (await klien.get("/api/customer-prices/pelanggan", headers={k: v for k, v in s.items() if k != "Authorization"})).status_code == 401
