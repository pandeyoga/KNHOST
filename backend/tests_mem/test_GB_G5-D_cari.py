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
