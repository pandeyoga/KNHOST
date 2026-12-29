"""G5-D — satu aturan cari barang: setiap daftar mencari kode dan nama seperti TERLIHAT pelaku, sama dengan katalog."""
import pytest

from core_utils import now_iso

KSC = "ent_ksc"
#: Barang uji: bagian kode dan akhiran mutu yang disembunyikan dari peran tertentu.
RAHASIA = ("-QZP-", "QZP-003", "-I-QZP", "Samaran BS")
TERLIHAT = ("KF-WV21000077", "samaran", "Kain Samaran", "ungu tua")


@pytest.fixture(scope="module")
async def isi(aplikasi, db):
    gudang = await db.warehouses.find_one({}, {"_id": 0, "id": 1})
    if not gudang:
        gudang = {"id": "wh_g5d_cari"}
        await db.warehouses.insert_one({**gudang, "name": "Gudang Uji", "is_active": True})
    await db.warehouses.update_one({"id": gudang["id"]}, {"$set": {"name": "Gudang Uji Samping"}})
    await db.product_templates.insert_one({
        "id": "ptpl_g5d_cari", "name": "Kain Samaran", "sku_prefix": "KF-WV21000077-I-QZP", "status": "active", "created_at": now_iso()})
    await db.products.insert_one({
        "id": "prod_g5d_cari", "sku": "KF-WV21000077-I-QZP-003-BS", "name": "Kain Samaran BS", "grade": "BS", "base_unit": "yard",
        "color": "Ungu Tua", "status": "active", "price": 1000, "template_id": "ptpl_g5d_cari", "template_name": "Kain Samaran",
        "variant_attrs": {"grade": "BS", "origin": "I"}, "created_at": now_iso()})
    await db.inventory_balances.insert_one({
        "id": "bal_g5d_cari", "product_id": "prod_g5d_cari", "warehouse_id": gudang["id"], "owner_entity_id": KSC,
        "on_hand_qty": 5.0, "available_qty": 5.0, "reserved_qty": 0.0})


#: jalur → (parameter kata cari, parameter lain)
DAFTAR = {
    "/api/products/katalog": ("q", {"page": 1}),
    "/api/products": ("q", {"page": 1}),
    "/api/inventory/status-board": ("q", {"page": 1}),
    "/api/reports/stock-aging": ("q", {"page": 1, "days_threshold": 0}),
    "/api/costing/wac": ("q", {"page": 1}),
    "/api/product-templates": ("search", {"paginate": True}),
}


async def _ada(klien, kepala, jalur, kata):
    nama, lain = DAFTAR[jalur]
    r = await klien.get(jalur, headers=kepala, params={**lain, nama: kata})
    assert r.status_code == 200, (jalur, r.text)
    d = r.json()
    return any((x.get("id") or x.get("product_id")) in ("prod_g5d_cari", "ptpl_g5d_cari") for x in d["items"])


async def test_bagian_kode_yang_disamarkan_tidak_bisa_dicari(isi, klien, akun, sesi, peran_tanpa_acuan):
    """Peran yang melihat kode tersamar tidak menemukan barang lewat bagian yang disamarkan, di daftar mana pun."""
    peran = await peran_tanpa_acuan({"product": ["view"], "reports": ["view"], "costing": ["view"], "nominal": ["harga_pokok", "harga_jual"]})
    kepala = await sesi(await akun(peran))
    salah = []
    for jalur in DAFTAR:
        for kata in RAHASIA:
            if await _ada(klien, kepala, jalur, kata):
                salah.append((jalur, kata, "ditemukan"))
        for kata in TERLIHAT[:3]:
            if not await _ada(klien, kepala, jalur, kata):
                salah.append((jalur, kata, "tidak ditemukan"))
    assert not salah, salah


async def test_peran_yang_melihat_kode_utuh_tetap_bisa_mencarinya(isi, klien, kepala_admin):
    salah = [(j, k) for j in DAFTAR for k in RAHASIA[:3] + TERLIHAT[:3]
             if not (j == "/api/product-templates" and k in RAHASIA[:2])      # kode induk berhenti di pemasok
             and not await _ada(klien, kepala_admin, j, k)]
    assert not salah, salah


async def test_papan_stok_dan_katalog_menemukan_barang_yang_sama(isi, klien, akun, sesi):
    """Sales: jumlah hasil papan stok = jumlah hasil katalog untuk kata yang sama (termasuk nama warna)."""
    kepala = await sesi(await akun("sales"))
    for kata in RAHASIA + TERLIHAT:
        a = (await klien.get("/api/inventory/status-board", headers=kepala, params={"page": 1, "q": kata})).json()["total"]
        b = (await klien.get("/api/products/katalog", headers=kepala, params={"page": 1, "q": kata, "tergantikan": True})).json()["total"]
        assert a == b, (kata, a, b)
    assert not await _ada(klien, kepala, "/api/product-templates", "QZP")


async def test_stok_mengendap_tetap_dicari_lewat_nama_gudang(isi, klien, kepala_admin):
    assert await _ada(klien, kepala_admin, "/api/reports/stock-aging", "Uji Samping")


async def test_contoh_barang_di_cocokkan_warna_memakai_nama_yang_terlihat(isi, klien, akun, sesi, peran_tanpa_acuan, kepala_admin):
    async def ambil(kepala, q):
        r = await klien.get("/api/color-library/pencocokan", headers=kepala, params={"page": 1, "q": q})
        assert r.status_code == 200, r.text
        return r.json()["items"]
    kepala = await sesi(await akun(await peran_tanpa_acuan({"color": ["view"]})))
    assert await ambil(kepala, "Samaran BS") == []
    assert [x["contoh"] for x in await ambil(kepala, "Kain Samaran")] == [["Kain Samaran"]]
    assert [x["contoh"] for x in await ambil(kepala_admin, "Samaran BS")] == [["Kain Samaran BS"]]


# ── kode dan nama barang versi pemasok ─────────────────────────────────────────────────────────────────────────────
VERSI_PEMASOK = ("SPKG-7781", "Nama Versi Pabrik Uji")


async def test_barang_versi_pemasok_hanya_untuk_yang_boleh_melihat_pemasok(isi, klien, db, akun, sesi, kepala_admin, peran_tanpa_acuan):
    """Peran tanpa hak melihat pemasok tidak menerima kode/nama barang di pemasok dan tidak bisa mencarinya; yang berhak
    tetap menerima dan menemukan barangnya."""
    await db.supplier_items.insert_one({
        "id": "si_g5d_cari", "product_id": "prod_g5d_cari", "supplier_id": "sup_g5d_cari", "supplier_name": "Pabrik Uji G5D",
        "supplier_sku": VERSI_PEMASOK[0], "supplier_item_name": VERSI_PEMASOK[1], "supplier_color": "Purple", "status": "active"})
    await db.products.update_one({"id": "prod_g5d_cari"}, {"$set": {
        "supplier_colors": [{"supplier_id": "sup_g5d_cari", "supplier_name": "Pabrik Uji G5D", "supplier_color_name": "Ungu Pabrik"}],
        "rnd_supplier": {"id": "sup_g5d_cari", "name": "Pabrik Uji G5D", "contract_number": "KTR-1", "price": 900}}})
    sales = await sesi(await akun("sales"))
    tanpa_pemasok = await sesi(await akun(await peran_tanpa_acuan(
        {"product": ["view"], "inventory": ["view"], "field_visibility": ["grade", "lot", "origin", "rak"]})))
    assert (await klien.get("/api/inventory/balances", headers=sales, params={"product_id": "prod_g5d_cari"})).status_code == 403   # STOK-1 — saldo per gudang
    jalur = [("/api/products/prod_g5d_cari", {}), ("/api/product-templates/ptpl_g5d_cari", {}),
             ("/api/products", {"page": 1, "q": "samaran"}), ("/api/products/katalog", {"page": 1, "q": "samaran"}),
             ("/api/inventory/balances", {"product_id": "prod_g5d_cari"})]
    for alamat, isian in jalur:
        for kepala, boleh in (((sales, False),) if "balances" not in alamat else ()) + ((tanpa_pemasok, False), (kepala_admin, True)):
            r = await klien.get(alamat, headers=kepala, params=isian)
            assert r.status_code == 200 and "KF-WV21000077" in r.text, (alamat, r.text)
            for teks in VERSI_PEMASOK if alamat != "/api/products/prod_g5d_cari" else ("Pabrik Uji G5D",):
                assert (teks in r.text) is boleh, (alamat, teks, boleh)
            assert boleh or ("Pabrik Uji G5D" not in r.text and "Ungu Pabrik" not in r.text), alamat
    for alamat in ("/api/products", "/api/products/katalog", "/api/inventory/status-board"):
        for teks in VERSI_PEMASOK:
            assert not await _ada(klien, sales, alamat, teks) and not await _ada(klien, tanpa_pemasok, alamat, teks), (alamat, teks)
            assert await _ada(klien, kepala_admin, alamat, teks), (alamat, teks)


async def test_unduhan_barang_mengikuti_yang_terlihat(isi, klien, db, akun, sesi, kepala_admin, peran_tanpa_acuan):
    """Unduhan daftar barang dan katalog benang: kode, nama, dan kolom pemasoknya sama dengan yang terlihat di layar."""
    await db.products.insert_one({
        "id": "prod_g5d_benang", "sku": "KF-BN21000078-L-QZP-001-BS", "name": "Benang Samaran BS", "grade": "BS", "stage": "yarn",
        "base_unit": "kg", "supplier": "Pabrik Uji G5D", "status": "active", "variant_attrs": {"grade": "BS"}, "created_at": now_iso()})
    await db.supplier_items.insert_one({
        "id": "si_g5d_benang", "product_id": "prod_g5d_benang", "supplier_id": "sup_g5d_cari", "supplier_name": "Pabrik Uji G5D",
        "supplier_sku": "SPKG-7782", "supplier_item_name": VERSI_PEMASOK[1], "status": "active"})
    kepala = await sesi(await akun(await peran_tanpa_acuan({"product": ["view", "export"]})))
    for alamat in ("/api/master-data/export-products", "/api/master-data/export-yarn"):
        r = await klien.get(alamat, headers=kepala)
        assert r.status_code == 200 and "KF-BN21000078-" in r.text and "Benang Samaran" in r.text, r.text[:300]
        for teks in ("QZP", "Samaran BS", "Pabrik Uji G5D", "supplier", "SPKG-7782", VERSI_PEMASOK[1]):
            assert teks not in r.text, (alamat, teks)
        r = await klien.get(alamat, headers=kepala_admin)
        assert "KF-BN21000078-L-QZP-001-BS" in r.text and "Pabrik Uji G5D" in r.text
    assert "SPKG-7782" in r.text
