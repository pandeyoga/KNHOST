"""G5-B / S5 — bagian sorotan etalase bernama, dan harga berlaku di setiap deretan.

Yang diuji: susunan per PT, urutan bagian dan barang, mulai–selesai, aktif/mati; Terlaris bawaan yang bisa dimatikan;
tanda "unggulan" lama tampil sebagai bagian "Sorotan" tanpa menulis data; harga pelanggan di semua deretan; izin.

    python -m pytest "backend/tests_mem/test_GB_G5-B_sorotan.py" -n 0 -q
"""
from __future__ import annotations

from datetime import timedelta

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio
KSC, KANDA = "ent_ksc", "ent_kanda"
A, B, C, D, KHUSUS = (f"prd_sor_{x}" for x in "abcdk")
CUS = "cus_sor"


def _hari(n=0):
    from datetime import date
    from services.book_date import tanggal_buku
    return (date.fromisoformat(tanggal_buku()) + timedelta(days=n)).isoformat()


@pytest.fixture(scope="module")
async def dunia(db, akun, aplikasi):
    dasar = {"base_unit": "yard", "status": "active", "stage": "production", "price": 50_000, "created_at": now_iso()}
    await db.products.delete_many({})
    await db.sales_orders.delete_many({})
    await db.products.insert_many([
        {**dasar, "id": A, "sku": "SOR-A", "name": "Rayon A", "color": "Navy"},
        {**dasar, "id": B, "sku": "SOR-B", "name": "Rayon B"},
        {**dasar, "id": C, "sku": "SOR-C", "name": "Rayon C"},
        {**dasar, "id": D, "sku": "SOR-D", "name": "Rayon D", "status": "inactive"},
        {**dasar, "id": KHUSUS, "sku": "SOR-K", "name": "Rayon Khusus", "exclusive_customer_id": "cus_lain"}])
    sales, md = await akun("sales"), await akun("md")
    await db.customers.insert_one({"id": CUS, "name": "Toko Sorot", "entity_id": KSC, "entity_ids": [KSC], "status": "active",
                                   "assigned_sales_id": sales["id"], "assigned_sales_name": sales["name"],
                                   "sales_id": sales["id"], "created_at": now_iso()})
    await db.customer_prices.insert_one({"id": "cp_sor", "entity_id": KSC, "customer_id": CUS, "product_id": A,
                                         "sell_price": 42_000, "status": "active", "valid_from": "2026-01-01", "valid_until": "",
                                         "created_at": now_iso()})
    await db.sales_orders.insert_many([
        {"id": f"so_sor_{i}", "number": f"SO-{i}", "entity_id": KSC, "status": "confirmed", "created_at": now_iso(),
         "order_type": jenis, "replacement_for_return": ganti,
         "items": [{"product_id": pid, "quantity": 10, "base_quantity": 10, "line_total": 500_000}]}
        for i, (pid, jenis, ganti) in enumerate([(A, "regular", None), (A, "regular", None), (B, "regular", None),
                                                 (C, "sample", None), (C, "sample", None), (C, "sample", None),
                                                 (C, "regular", "ret_1")])])
    return {"sales": sales, "md": md}


async def _sales(klien, h, **p):
    r = await klien.get("/api/pos/sections", headers=h, params=p)
    assert r.status_code == 200, r.text
    return r.json()["bagian"]


async def _bikin(klien, h, kode=200, **isi):
    r = await klien.post("/api/etalase/bagian", headers=h, json={"nama": "Produk fokus", "barang": [{"product_id": A}], **isi})
    assert r.status_code == kode, r.text
    return r.json()


def _ringkas(bagian):
    return [(b["nama"], [x["product_id"] for x in b["barang"]]) for b in bagian]


async def test_bawaan_hanya_terlaris(klien, sesi, dunia):
    """Belum ada bagian buatan: hanya Produk Terlaris. Sample dan pengganti retur tidak dihitung (C tidak ikut)."""
    b = await _sales(klien, await sesi(dunia["sales"]))
    assert _ringkas(b) == [("Produk Terlaris", [A, B])] and b[0]["jenis"] == "terlaris"


async def test_susun_urut_dan_jadwal(klien, sesi, dunia):
    md, sales = await sesi(dunia["md"]), await sesi(dunia["sales"])
    fokus = await _bikin(klien, md, barang=[{"product_id": B, "catatan": "Stok baru"}, {"product_id": A}, {"product_id": D}, {"product_id": KHUSUS}])
    baru = await _bikin(klien, md, nama="Baru datang", barang=[{"product_id": C}])
    await _bikin(klien, md, nama="Promo akhir tahun", barang=[{"product_id": C}], mulai=_hari(1), selesai=_hari(5))
    await _bikin(klien, md, nama="Promo lewat", barang=[{"product_id": C}], mulai=_hari(-9), selesai=_hari(-1))
    await _bikin(klien, md, nama="Dimatikan", barang=[{"product_id": C}], aktif=False)
    # nonaktif & khusus pelanggan lain tidak ditawarkan; belum mulai, sudah lewat, dan mati tidak tampil
    assert _ringkas(await _sales(klien, sales)) == [("Produk fokus", [B, A]), ("Baru datang", [C]), ("Produk Terlaris", [A, B])]
    kelola = (await klien.get("/api/etalase/bagian", headers=md)).json()["bagian"]
    assert {b["nama"]: b["keadaan"] for b in kelola} == {
        "Produk fokus": "tampil", "Baru datang": "tampil", "Promo akhir tahun": "terjadwal", "Promo lewat": "selesai",
        "Dimatikan": "mati", "Produk Terlaris": "tampil"}
    ket = {x["product_id"]: x["tidak_tampil"] for x in next(b for b in kelola if b["id"] == fokus["id"])["barang"]}
    assert ket[A] == "" and ket[D] and ket[KHUSUS]
    ids = [b["id"] for b in kelola]
    terlaris = next(b["id"] for b in kelola if b["jenis"] == "terlaris")
    r = await klien.put("/api/etalase/urutan", headers=md, json={"ids": [terlaris, baru["id"], *[i for i in ids if i not in (terlaris, baru["id"])]]})
    assert r.status_code == 200, r.text
    assert [n for n, _ in _ringkas(await _sales(klien, sales))] == ["Produk Terlaris", "Baru datang", "Produk fokus"]


async def test_per_pt(klien, sesi, akun, dunia):
    lain = await akun("sales", entitas=(KANDA,))
    assert all(b["nama"] != "Produk fokus" for b in await _sales(klien, await sesi(lain, entitas=KANDA)))


async def test_ubah_dan_hapus(klien, sesi, dunia, db):
    md = await sesi(dunia["md"])
    x = await _bikin(klien, md, nama="Sementara")
    r = await klien.put(f"/api/etalase/bagian/{x['id']}", headers=md, json={"nama": "Sementara 2", "barang": [{"product_id": B}, {"product_id": B}]})
    assert r.status_code == 200 and r.json()["nama"] == "Sementara 2" and len(r.json()["barang"]) == 1
    assert (await klien.delete(f"/api/etalase/bagian/{x['id']}", headers=md)).status_code == 200
    assert (await klien.put(f"/api/etalase/bagian/{x['id']}", headers=md, json={"nama": "x"})).status_code == 404
    jejak = [a["action"] async for a in db.audit_logs.find({"entity_id": x["id"]}, {"_id": 0, "action": 1}).sort("created_at", 1)]
    assert jejak == ["etalase_bagian_dibuat", "etalase_bagian_diubah", "etalase_bagian_dihapus"]


async def test_isian_diperiksa(klien, sesi, dunia):
    md = await sesi(dunia["md"])
    assert "Nama" in (await _bikin(klien, md, 400, nama="  "))["detail"]
    assert "sudah ada" in (await _bikin(klien, md, 400, nama="produk FOKUS"))["detail"]
    assert "sebelum" in (await _bikin(klien, md, 400, nama="Terbalik", mulai=_hari(3), selesai=_hari(1)))["detail"]
    assert "tidak ditemukan" in (await _bikin(klien, md, 400, nama="Asing", barang=[{"product_id": "tidak_ada"}]))["detail"]


async def test_terlaris_bisa_dimatikan(klien, sesi, dunia):
    md, sales = await sesi(dunia["md"]), await sesi(dunia["sales"])
    t = next(b for b in (await klien.get("/api/etalase/bagian", headers=md)).json()["bagian"] if b["jenis"] == "terlaris")
    r = await klien.put(f"/api/etalase/bagian/{t['id']}", headers=md, json={"aktif": False})
    assert r.status_code == 200, r.text
    assert all(b["jenis"] != "terlaris" for b in await _sales(klien, sales))
    assert (await klien.get("/api/pos/best-sellers", headers=sales)).json() == [], "satu sakelar dengan Pengaturan"
    assert (await klien.delete(f"/api/etalase/bagian/{t['id']}", headers=md)).status_code == 400
    await klien.put(f"/api/etalase/bagian/{t['id']}", headers=md, json={"aktif": True})
    assert any(b["jenis"] == "terlaris" for b in await _sales(klien, sales))


async def test_unggulan_lama_menjadi_bagian_sorotan(klien, sesi, dunia, db):
    """Tanda lama di barang tampil sebagai bagian "Sorotan" (urutan, label, dan tanggalnya terbawa) tanpa menulis apa pun;
    begitu bagiannya diubah, susunan PT itu berdiri sendiri."""
    md, sales = await sesi(dunia["md"]), await sesi(dunia["sales"])
    await db.products.update_one({"id": C}, {"$set": {"is_featured": True, "featured_rank": 1, "featured_note": "Promo"}})
    await db.products.update_one({"id": A}, {"$set": {"is_featured": True, "featured_rank": 2, "featured_until": _hari(-1)}})
    await db.products.update_one({"id": B}, {"$set": {"is_featured": True, "featured_rank": 3, "featured_until": _hari(2)}})
    sebelum = await db.etalase_bagian.count_documents({})
    try:
        b = next(x for x in await _sales(klien, sales) if x["nama"] == "Sorotan")
        assert [(x["product_id"], x["catatan"]) for x in b["barang"]] == [(C, "Promo"), (B, "")]
        assert await db.etalase_bagian.count_documents({}) == sebelum
        lama = next(x for x in (await klien.get("/api/etalase/bagian", headers=md)).json()["bagian"] if x["jenis"] == "sorotan")
        r = await klien.put(f"/api/etalase/bagian/{lama['id']}", headers=md, json={"nama": "Pilihan MD", "barang": [{"product_id": A}]})
        assert r.status_code == 200, r.text
        nama = {x["nama"]: [i["product_id"] for i in x["barang"]] for x in await _sales(klien, sales)}
        assert nama["Pilihan MD"] == [A] and "Sorotan" not in nama
    finally:
        await db.products.update_many({}, {"$unset": {"is_featured": "", "featured_rank": "", "featured_until": "", "featured_note": ""}})


async def test_harga_berlaku_di_setiap_deretan(klien, sesi, dunia):
    """Pelanggan punya harga 42.000 untuk barang A; tanpa pelanggan tetap harga PT 50.000."""
    h = await sesi(dunia["sales"])
    for b in await _sales(klien, h, customer_id=CUS):
        for x in b["barang"]:
            assert x["harga"]["price"] == (42_000 if x["product_id"] == A else 50_000), (b["nama"], x)
            assert x["price"] == 50_000
    r = (await klien.get("/api/pos/best-sellers", headers=h, params={"customer_id": CUS})).json()
    assert {x["product_id"]: x["harga"]["price"] for x in r} == {A: 42_000, B: 50_000}
    assert all(x["harga"]["price"] == 50_000 for x in (await klien.get("/api/pos/best-sellers", headers=h)).json())
    r = await klien.get("/api/pos/frequently-bought-together", headers=h, params={"product_id": B, "customer_id": CUS})
    assert r.status_code == 200


async def test_pelanggan_orang_lain_ditolak(klien, sesi, akun, dunia):
    r = await klien.get("/api/pos/sections", headers=await sesi(await akun("sales")), params={"customer_id": CUS})
    assert r.status_code in (403, 404), r.text


async def test_barang_masuk_bagian_dari_layar_barang(klien, sesi, dunia):
    md = await sesi(dunia["md"])
    r = await klien.get(f"/api/etalase/barang/{C}", headers=md)
    pilihan = {b["nama"]: b for b in r.json()["bagian"]}
    assert pilihan["Baru datang"]["termasuk"] and not pilihan["Produk fokus"]["termasuk"] and "Produk Terlaris" not in pilihan
    r = await klien.put(f"/api/etalase/barang/{C}", headers=md, json={"bagian": [pilihan["Produk fokus"]["id"]]})
    assert r.status_code == 200, r.text
    sesudah = {b["nama"]: b["termasuk"] for b in r.json()["bagian"]}
    assert sesudah["Produk fokus"] is True and sesudah["Baru datang"] is False


async def test_izin(klien, sesi, akun, dunia, peran_tanpa_acuan, peran_manajer_kosong):
    async def kode(u, metode, url, **kw):
        return (await klien.request(metode, url, headers=await sesi(u), **kw)).status_code
    baru = {"json": {"nama": "Uji izin", "barang": []}}
    boleh = await akun(await peran_tanpa_acuan({"etalase": ["view", "update"], "product": ["view"]}))
    assert await kode(boleh, "GET", "/api/etalase/bagian") == 200
    assert await kode(boleh, "POST", "/api/etalase/bagian", **baru) == 200
    lihat = await akun(await peran_tanpa_acuan({"etalase": ["view"]}))
    assert await kode(lihat, "GET", "/api/etalase/bagian") == 200
    assert await kode(lihat, "POST", "/api/etalase/bagian", **baru) == 403
    kosong = await akun(await peran_manajer_kosong())
    for u in (dunia["sales"], kosong):
        assert await kode(u, "GET", "/api/etalase/bagian") == 403
        assert await kode(u, "POST", "/api/etalase/bagian", **baru) == 403
        assert await kode(u, "PUT", "/api/etalase/urutan", json={"ids": []}) == 403
    assert await kode(kosong, "GET", "/api/pos/sections") == 403
    manajer = await akun("manager")
    assert await kode(manajer, "GET", "/api/etalase/bagian") == 200


async def test_ekatalog_memakai_bagian_yang_tampil(klien, sesi, dunia):
    from services.ekatalog_barang import sumber_bagian
    ids = await sumber_bagian("unggulan", KSC, "")
    assert ids[:1] and A in ids and len(ids) == len(set(ids))
    assert await sumber_bagian("unggulan", KANDA, "") == []
