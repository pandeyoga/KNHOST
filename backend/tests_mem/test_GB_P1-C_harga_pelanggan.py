"""P1-C (tinjauan R2-5) — impor harga pelanggan dan persetujuannya tidak memakai data basi: berkas yang sama diimpor ulang tidak menumpuk
pengajuan, dan pengajuan lama yang disetujui belakangan tidak menimpa harga yang lebih baru."""
import asyncio

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio
KSC, TOKO, KAIN = "ent_ksc", "cust_hp", "prod_hp"
CAP = {"entity_id": KSC, "status": "active", "created_at": "2026-01-01T00:00:00+00:00", "updated_at": "2026-01-01T00:00:00+00:00"}


class Toko:
    def __init__(self, klien, db, h1, h2):
        self.klien, self.db, self.h1, self.h2 = klien, db, h1, h2

    async def impor(self, *baris):
        r = await self.klien.post("/api/customer-prices/import", headers=self.h1, json={
            "customer_id": TOKO, "entity_id": KSC, "csv_text": "\n".join(["sku;nama;harga;berlaku_dari;berlaku_sampai;catatan", *baris])})
        assert r.status_code == 200, r.text
        return r.json()

    async def tetapkan(self, harga):
        r = await self.klien.post("/api/customer-prices", headers=self.h1, json={
            "customer_id": TOKO, "product_id": KAIN, "entity_id": KSC, "sell_price": harga})
        assert r.status_code == 200, r.text
        return r.json()

    async def menunggu(self):
        return await self.db.price_approvals.find({"customer_id": TOKO, "status": "pending"}, {"_id": 0}).sort("created_at", 1).to_list(50)

    async def putus(self, i, kata="approve"):
        return await self.klien.post(f"/api/price-approvals/{i}/{kata}", headers=self.h2, json={"decision_notes": "uji"})

    async def berlaku(self):
        from services import customer_price_service as cps
        return (await cps.resolve_one(KSC, TOKO, KAIN))["customer_price"]


@pytest.fixture
async def toko(klien, db, akun, sesi):
    for koleksi in ("customer_prices", "price_approvals"):
        await db[koleksi].delete_many({"customer_id": TOKO})
    await db.entity_prices.delete_many({"product_id": KAIN})
    await db.customers.replace_one({"id": TOKO}, {"id": TOKO, "name": "Toko Harga", **CAP}, upsert=True)
    await db.products.replace_one({"id": KAIN}, {
        "id": KAIN, "sku": "HRG-1", "name": "Kain Harga", "stage": "finished", "base_unit": "meter", "price": 60_000.0, "lifecycle": "produksi", **CAP}, upsert=True)
    await db.entity_prices.insert_one({"id": "epr_hp", "product_id": KAIN, "sku": "HRG-1", "product_name": "Kain Harga", "sell_price": 60_000.0,
                                       "valid_from": "2026-01-01T00:00:00+00:00", "valid_until": "", "is_listed": True, "note": "", **CAP})
    a, b = await akun("admin", entitas=[KSC]), await akun("admin", entitas=[KSC])
    return Toko(klien, db, await sesi(a["email"], entitas=KSC), await sesi(b["email"], entitas=KSC))


async def test_berkas_yang_sama_diimpor_ulang_tidak_menumpuk_pengajuan(toko):
    r = await toko.impor("HRG-1;x;40.500;;;kontrak")
    assert (r["pending"], r["sudah_diajukan"]) == (1, 0)
    for _ in range(2):
        r = await toko.impor("HRG-1;x;40.500;;;kontrak")
        assert (r["pending"], r["applied"], r["sudah_diajukan"], r["skipped"]) == (0, 0, 1, 0)
        assert "HRG-1" in r["errors"][0] and "sudah diajukan" in r["errors"][0]
    assert len(await toko.menunggu()) == 1


@pytest.mark.parametrize("baris", ["HRG-1;x;41.000;;;kontrak", "HRG-1;x;40.500;;31/12/2027;kontrak", "HRG-1;x;40.500;;;alasan lain"])
async def test_baris_yang_berbeda_tetap_diajukan(toko, baris):
    await toko.impor("HRG-1;x;40.500;;;kontrak")
    assert (await toko.impor(baris))["pending"] == 1
    assert len(await toko.menunggu()) == 2


async def test_dua_impor_bersamaan_satu_pengajuan(toko):
    hasil = await asyncio.gather(*(toko.impor("HRG-1;x;40.500;;;") for _ in range(3)))
    assert sorted(r["pending"] for r in hasil) == [0, 0, 1]
    assert len(await toko.menunggu()) == 1


async def test_pengajuan_lama_tidak_menimpa_harga_yang_lebih_baru(toko):
    await toko.tetapkan(62_000)
    await toko.impor("HRG-1;x;43.333;;;")
    await toko.impor("HRG-1;x;40.500;;;")
    lama, baru = await toko.menunggu()
    assert (await toko.putus(baru["id"])).status_code == 200
    r = await toko.putus(lama["id"])
    assert r.status_code == 409, r.text
    for kata in ("Rp 62.000", "Rp 40.500", "Rp 43.333"):   # harga saat diajukan, harga sekarang, harga yang diajukan
        assert kata in r.json()["detail"]
    assert await toko.berlaku() == 40_500
    assert [x["id"] for x in await toko.menunggu()] == [lama["id"]]                 # belum diputus: masih bisa ditolak
    assert (await toko.putus(lama["id"], "reject")).status_code == 200


async def test_yang_sudah_basi_tidak_menghalangi_pengajuan_baru(toko):
    await toko.impor("HRG-1;x;43.333;;;")
    await toko.tetapkan(62_000)
    assert (await toko.impor("HRG-1;x;43.333;;;"))["pending"] == 1
    basi, segar = await toko.menunggu()
    assert (await toko.putus(basi["id"])).status_code == 409
    assert (await toko.putus(segar["id"])).status_code == 200
    assert await toko.berlaku() == 43_333


async def test_harga_yang_diubah_atau_dinonaktifkan_sesudah_diajukan(toko):
    awal = await toko.tetapkan(62_000)
    await toko.impor("HRG-1;x;43.333;;;")
    [p] = await toko.menunggu()
    r = await toko.klien.patch(f"/api/customer-prices/{awal['id']}", headers=toko.h1, json={"sell_price": 65_000, "dilihat": {"sell_price": 62_000}})
    assert r.status_code == 200, r.text
    r = await toko.putus(p["id"])
    assert r.status_code == 409 and "Rp 62.000" in r.json()["detail"] and "Rp 65.000" in r.json()["detail"]
    assert (await toko.klien.delete(f"/api/customer-prices/{awal['id']}", headers=toko.h1)).status_code == 200
    r = await toko.putus(p["id"])
    assert r.status_code == 409 and "tidak ada harga pelanggan" in r.json()["detail"]


async def test_yang_tidak_diubah_siapa_pun_tetap_bisa_disetujui(toko):
    """Harga lama yang habis masa berlakunya sendiri, atau catatannya saja yang diubah, bukan perubahan harga."""
    awal = await toko.tetapkan(62_000)
    await toko.impor("HRG-1;x;43.333;;;")
    [p] = await toko.menunggu()
    await toko.klien.patch(f"/api/customer-prices/{awal['id']}", headers=toko.h1, json={"note": "catatan"})
    await toko.db.customer_prices.update_one({"id": awal["id"]}, {"$set": {"valid_until": now_iso()}})
    assert (await toko.putus(p["id"])).status_code == 200
    assert await toko.berlaku() == 43_333


async def test_pengajuan_dari_sebelum_perubahan_ini(toko):
    """Pengajuan lama tidak menyimpan harga saat diajukan: dinilai dari kapan harga yang berlaku mulai dipakai."""
    await toko.tetapkan(62_000)
    await toko.impor("HRG-1;x;43.333;;;")
    await toko.db.customer_prices.update_many({"customer_id": TOKO}, {"$unset": {"harga_saat_diajukan": ""}})
    [p] = await toko.menunggu()
    await toko.tetapkan(64_000)
    r = await toko.putus(p["id"])
    assert r.status_code == 409 and "Rp 62.000" in r.json()["detail"] and "Rp 64.000" in r.json()["detail"]


async def test_dua_pengajuan_disetujui_bersamaan_satu_yang_masuk(toko):
    await toko.impor("HRG-1;x;43.333;;;")
    await toko.impor("HRG-1;x;40.500;;;")
    hasil = await asyncio.gather(*(toko.putus(x["id"]) for x in await toko.menunggu()))
    assert sorted(r.status_code for r in hasil) == [200, 409]
    assert await toko.berlaku() == next(r.json()["requested_price"] for r in hasil if r.status_code == 200)
