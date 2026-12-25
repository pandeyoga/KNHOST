"""G5-D — papan stok menampilkan ke sales barang yang sama dengan katalognya; kategori kerja lain tetap melihat semuanya."""
import pytest

from core_utils import now_iso

KSC = "ent_ksc"
PAPAN = "/api/inventory/status-board"
BIASA, MILIK, GREIGE, ORANG = "prod_g5dc_biasa", "prod_g5dc_milik", "prod_g5dc_greige", "prod_g5dc_orang"


@pytest.fixture(scope="module")
async def isi(aplikasi, db, akun, sesi):
    gudang = await db.warehouses.find_one({"is_active": {"$ne": False}}, {"_id": 0, "id": 1})
    if not gudang:
        gudang = {"id": "wh_g5dc"}
        await db.warehouses.insert_one({**gudang, "name": "Gudang G5DC", "is_active": True})
    sales = await akun("sales")
    dasar = {"base_unit": "yard", "status": "active", "price": 1000, "created_at": now_iso()}
    await db.products.insert_many([
        {**dasar, "id": BIASA, "sku": "G5DC-1", "name": "Cakupan Biasa"},
        {**dasar, "id": MILIK, "sku": "G5DC-2", "name": "Cakupan Milik Sendiri", "exclusivity": "sales_tertentu", "owner_sales_ids": [sales["id"]]},
        {**dasar, "id": GREIGE, "sku": "G5DC-3", "name": "Cakupan Greige", "stage": "grey"},
        {**dasar, "id": ORANG, "sku": "G5DC-4", "name": "Cakupan Milik Lain", "exclusivity": "sales_tertentu", "owner_sales_ids": ["usr_sales_lain"]}])
    await db.inventory_balances.insert_many([
        {"id": f"bal_{p}", "product_id": p, "warehouse_id": gudang["id"], "owner_entity_id": KSC, "on_hand_qty": 5.0, "available_qty": 5.0, "reserved_qty": 0.0}
        for p in (BIASA, MILIK, GREIGE, ORANG)])
    yield {**await sesi(sales), "X-Entity-Id": KSC}
    await db.products.delete_many({"id": {"$regex": "^prod_g5dc_"}})
    await db.inventory_balances.delete_many({"product_id": {"$regex": "^prod_g5dc_"}})


async def _papan(klien, kepala, **p):
    r = await klien.get(PAPAN, headers=kepala, params=p)
    assert r.status_code == 200, r.text
    return r.json()


async def _tampil(klien, kepala):
    """Barang uji yang terlihat lewat tiap bentuk papan: per halaman, daftar penuh, satu barang."""
    halaman = {r["product_id"] for r in (await _papan(klien, kepala, page=1, page_size=100, q="Cakupan"))["items"]}
    penuh = {r["product_id"] for r in await _papan(klien, kepala)} & {BIASA, MILIK, GREIGE, ORANG}
    satu = {p for p in (BIASA, MILIK, GREIGE, ORANG) if await _papan(klien, kepala, product_id=p)}
    return halaman, penuh, satu


async def test_sales_melihat_barang_katalognya_saja(isi, klien):
    katalog = (await klien.get("/api/products/katalog", headers=isi, params={"per": "barang", "page": 1, "page_size": 100, "q": "Cakupan"})).json()
    harap = {p["id"] for p in katalog["items"]}
    assert harap == {BIASA, MILIK}
    assert await _tampil(klien, isi) == (harap, harap, harap)
    for p in harap:   # setiap barang di papan bisa dibuka
        assert (await klien.get(f"/api/products/{p}", headers=isi)).status_code == 200


async def test_hitungan_tab_ikut_cakupan_dan_tidak_tercampur(isi, klien, kepala_admin):
    kepala = {**kepala_admin, "X-Entity-Id": KSC}
    semua = (await _papan(klien, kepala, ringkas=True, segar=True))["tab"][""]
    sales = (await _papan(klien, isi, ringkas=True))["tab"][""]
    assert semua - sales >= 2 and sales == (await _papan(klien, isi, page=1, page_size=1))["total"]
    assert (await _papan(klien, kepala, ringkas=True))["tab"][""] == semua


async def test_kategori_lain_tidak_berubah(isi, klien, akun, sesi):
    semua = {BIASA, MILIK, GREIGE, ORANG}
    for peran in ("admin", "warehouse", "md"):
        kepala = {**await sesi(await akun(peran)), "X-Entity-Id": KSC}
        assert await _tampil(klien, kepala) == (semua, semua, semua), peran
