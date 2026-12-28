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


IMPOR = ("Didaftarkan dari impor Excel Barang Masuk Manual (BMM_Des.xlsx), pemasok PT. Gistex Tbk. Lebar 1.48 m & gramasi 160 g/m² PERKIRAAN (belum diukur; "
         "wajib untuk kain jadi) — lengkapi di Master Produk. Harga jual belum diisi.")
SEMENTARA = ("PRODUK SEMENTARA dari opname gudang 18 Des 2026 (berkas pemilik Opname _batch1.xlsx, sheet Woven, PT Kanda). Kode TMP-ABCD ACAK atas perintah pemilik "
             "('pakai kode random dulu') — akan direvisi. Lebar 1.5 m & gramasi 150 g/m² PERKIRAAN (belum diukur; wajib untuk kain jadi woven) — lengkapi di Master "
             "Produk. Harga pokok belum diketahui. [OPNAME-LILYSA-2026-12-18]")


@pytest.mark.parametrize("catatan", [LAMA, IMPOR, IMPOR.replace(" Lebar 1.48 m & gramasi 160 g/m² PERKIRAAN (belum diukur; wajib untuk kain jadi) — lengkapi di Master Produk.", ""), SEMENTARA])
def test_tulisan_orang_di_sekitar_kalimat_otomatis_tetap_keterangan(catatan):
    belakang = ca.pisahkan({"description": catatan + " Jatuh dan tidak menerawang. Cocok untuk gamis."})
    assert (belakang["description"], belakang["catatan_kerja"]) == ("Jatuh dan tidak menerawang. Cocok untuk gamis.", catatan)
    depan = ca.pisahkan({"description": "Kain lembut.\n" + catatan})
    assert (depan["description"], depan["catatan_kerja"]) == ("Kain lembut.", catatan)
    # Menyimpan keterangan memindahkan catatannya saja; catatan yang sudah ada tidak hilang.
    pindah = ca.susun_simpanan({"description": catatan + " Jatuh."}, {"description": "Jatuh dan tebal."})
    assert pindah["catatan_kerja"] == catatan and "description" not in pindah
    # Layar atau alat lama yang mengirim kalimatnya kembali: tetap terpisah.
    assert ca.susun_simpanan({"description": ""}, {"description": catatan + " Jatuh."})["description"] == "Jatuh."


def test_kalimat_otomatis_yang_terpotong_ditahan_seluruhnya():
    potong = ca.pisahkan({"description": LAMA[:140]})
    assert potong["description"] == "" and potong["catatan_kerja"] == LAMA[:140]


def test_ukuran_yang_dinyatakan_sudah_diukur_tidak_bertanda_lagi_walau_nilainya_sama():
    assert ca.pisahkan({"description": LAMA, "perkiraan": {}, "gramasi": 160, "lebar": 1.48})["perkiraan"] == []
    assert ca.pisahkan({"description": LAMA, "perkiraan": {"lebar": 1.48}, "gramasi": 160, "lebar": 1.48})["perkiraan"] == ["lebar"]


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


async def test_daftar_artikel_menyebut_stok_dan_jumlah_varian_yang_sama_dengan_rinciannya(klien, akun, sesi, ceruty, db):
    dasar = {"category": "Woven", "fabric_type": "woven", "stage": "finished", **CAP}
    await db.product_templates.insert_one({"id": "ptpl_p4", "name": "STOK UJI", "sku_prefix": "STOKUJI01", "base_price": 0, "base_unit": "yard", "axes": [], **dasar})
    await db.warehouse_sites.insert_one({"id": "site_p4", "name": "Site P4", "city": "Bandung"})
    await db.warehouses.insert_one({"id": "wh_p4", "name": "Gudang P4", "code": "WP4", "site_id": "site_p4", "entity_id": "ent_lain", "active": True})
    for i, (warna, mutu, unit, q, n) in enumerate([("43", "A", "yard", 100, 2), ("43", "B", "yard", 50.5, 1), ("39", "A", "yard", 0, 0), ("39", "B", "kg", 7, 1)]):
        await db.products.insert_one({"id": f"prod_p4{i}", "sku": f"STOKUJI01-{warna}-{mutu}", "name": f"STOK UJI {warna} {mutu}", "template_id": "ptpl_p4", "price": 0, "color": warna, "grade": mutu, "base_unit": unit,
                                      "variant_attrs": {"color": warna, "grade": mutu}, "variant_options": {"color": warna, "grade": mutu}, "lifecycle": "produksi", "media": [], **dasar})
        await db.inventory_balances.insert_one({"id": f"bal_p4{i}", "product_id": f"prod_p4{i}", "warehouse_id": "wh_p4", "owner_entity_id": "ent_lain", "available_qty": q, "on_hand_qty": q, "roll_count": n, "on_hand_roll_count": n, **CAP})
    md, sales = await sesi(await akun("md")), await sesi("sales@kainnusantara.id")
    for siapa, baris in ((md, 4), (sales, 2)):
        t = [x for x in (await klien.get("/api/product-templates?search=STOK UJI&paginate=true&stok=true", headers=siapa)).json()["items"] if x["id"] == "ptpl_p4"][0]
        assert t["stok"] == {"roll": 4, "jumlah": {"yard": 150.5, "kg": 7}} and t["variant_count"] == baris
    t = (await klien.get("/api/product-templates?search=STOK UJI&paginate=true", headers=md)).json()["items"][0]
    assert "stok" not in t, "stok hanya dihitung bila diminta"


async def test_menyatakan_sudah_diukur(klien, akun, sesi, ceruty, db):
    """Hasil ukurnya kebetulan sama dengan angka bawaan: orang menyatakannya, tandanya lepas, nilainya tetap."""
    md, sales = await sesi(await akun("md")), await sesi("sales@kainnusantara.id")
    assert (await klien.patch("/api/product-templates/ptpl_p1", headers=sales, json={"sudah_diukur": ["gramasi"]})).status_code == 403
    r = await klien.patch("/api/product-templates/ptpl_p1", headers=md, json={"sudah_diukur": ["gramasi"]})
    assert r.status_code == 200, r.text
    a = (await klien.get("/api/product-templates/ptpl_p1", headers=md)).json()
    assert a["perkiraan"] == ["lebar"] and a["gramasi"] == 160
    assert (await klien.patch("/api/product-templates/ptpl_p1", headers=md, json={"sudah_diukur": ["harga"]})).status_code in (400, 422)


async def test_stok_milik_pt_tidak_ikut_batas_kota(klien, sesi, ceruty, db):
    """Sales yang bekerja di satu kota: ringkasan artikel menyebut milik PT-nya di semua gudang, terpisah dari yang di kotanya."""
    sales = await db.users.find_one({"email": "sales@kainnusantara.id"})
    await db.warehouse_sites.insert_many([{"id": "site_p1a", "name": "Bandung P1", "city": "Bandung"}, {"id": "site_p1b", "name": "Solo P1", "city": "Solo"}])
    await db.warehouses.insert_one({"id": "wh_p1b", "name": "Gudang Solo P1", "code": "WP1B", "site_id": "site_p1b", "entity_id": KSC, "active": True})
    await db.inventory_balances.insert_one({"id": "bal_p1", "product_id": "prod_p1", "warehouse_id": "wh_p1b", "owner_entity_id": KSC, "available_qty": 150, "on_hand_qty": 150, "roll_count": 3,
                                            "on_hand_roll_count": 3, **CAP})
    from services import stock_figures as sf
    await db.users.update_one({"id": sales["id"]}, {"$set": {"location_site_ids": ["site_p1a"]}, "$unset": {"pos_site_id": "", "pos_city": ""}})
    for nama in ("_WH_CACHE", "_wh_cache"):
        getattr(sf, nama, {}).clear()
    r = (await klien.get("/api/product-templates/ptpl_p1/summary", headers=await sesi("sales@kainnusantara.id"))).json()
    f = r["variants"][0]["stock_figures"]
    assert (f["global"]["rolls"], f["local"]["rolls"]) == (3, 0), f
    assert (f["own"]["rolls"], f["own"]["qty"]) == (3, 150)
    assert r["scope"]["site_ids"] == ["site_p1a"]


async def test_kasir_dan_rincian_stok_tidak_memuat_catatan_pendaftaran(klien, akun, sesi, ceruty, db):
    """Dua alamat yang mengirim dokumen barang: kalimat lama di `description`, dan `catatan_kerja` sesudah keterangannya ditulis orang."""
    sales = await sesi("sales@kainnusantara.id")
    await db.products.insert_one({"id": "prod_p3", "sku": "CT-WV26000009-L-GST-009-A", "name": "CERUTY UJI 44", "template_id": "ptpl_p1", "price": 1000, "color": "44", "grade": "A", "category": "Woven",
                                  "variant_attrs": {"color": "44"}, "base_unit": "yard", "lifecycle": "produksi", "media": [], "description": LAMA, "perkiraan": {"lebar": 1.48}, **CAP})
    for pid in ("prod_p1", "prod_p3"):
        for alamat in (f"/api/products/katalog?ids={pid}", f"/api/products/{pid}/stock-breakdown", f"/api/products/{pid}"):
            j = await klien.get(alamat, headers=sales)
            if j.status_code == 405 or (j.status_code == 404 and alamat.endswith(pid)):
                continue
            assert j.status_code == 200, (alamat, j.text[:200])
            assert not [x for x in ("catatan_kerja", "opname Gudang", "PERKIRAAN", "BARANG-BARU") if x in j.text], alamat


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
