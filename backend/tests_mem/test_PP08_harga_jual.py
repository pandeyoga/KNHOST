"""PP-08 — harga yang disimpan adalah harga yang dipakai: ganti harga dari tiap pintu pada hari yang sama, lalu harga di pesanan mengikutinya."""
from __future__ import annotations

from datetime import timedelta

import pytest

from core_utils import now_iso
from pembantu_bsk import gudang, roll, uid
from pembantu_plg import pelanggan
from services import customer_price_service as cps, price_approval_service as pas, pricelist_service as pls
from services.book_date import hari_ini

pytestmark = pytest.mark.anyio
KSC, KANDA = "ent_ksc", "ent_kanda"
HARI = hari_ini().isoformat()


def _tgl(n: int) -> str:
    return (hari_ini() + timedelta(days=n)).isoformat()


@pytest.fixture
async def dunia(klien, db, kepala_admin, akun, sesi):
    """Satu barang berstok berharga PT 40.000 sejak sebulan lalu, satu toko, dan pembantu mengganti harga dari tiap pintu."""
    pid, sales = uid("prd"), await akun("sales", entitas=(KSC,))
    await db.products.insert_one({"id": pid, "sku": f"PP8-{pid[-6:]}".upper(), "name": f"Kain {pid[-4:]}", "price": 40_000.0, "harga_pokok": 10_000.0,
                                  "base_unit": "yard", "status": "active", "stage": "finished", "fabric_type": "woven", "gramasi": 150, "lebar": 1.5,
                                  "lifecycle": "produksi", "created_at": now_iso()})
    lama = {"product_id": pid, "status": "active", "is_listed": True, "sell_price": 40_000.0, "valid_from": f"{_tgl(-30)}T02:00:00+00:00", "valid_until": "",
            "created_at": f"{_tgl(-30)}T02:00:00+00:00", "updated_at": f"{_tgl(-30)}T02:00:00+00:00", "note": ""}
    await db.entity_prices.insert_many([{**lama, "id": f"epr_{e}_{pid}", "entity_id": e} for e in await pls.pt_aktif()])
    await roll(db, KSC, length=900.0, product_id=pid, unit_cost=10_000.0)
    cus = await pelanggan(db, nama=f"Toko {pid[-4:]}", sales_id=sales["id"])
    manajer = await sesi((await akun("manager", entitas=(KSC,)))["email"], entitas=KSC)

    class Dunia:
        barang, sales_akun, h, hm = pid, sales, kepala_admin, manajer

        async def pt(self, harga, **isi):
            return await klien.post("/api/pricelist", headers=kepala_admin, json={"product_id": pid, "sell_price": harga, "entity_id": KSC, "valid_from": HARI, **isi})

        async def impor_pt(self, harga, **isi):
            sku = (await db.products.find_one({"id": pid}))["sku"]
            return await klien.post("/api/pricelist/import", headers=kepala_admin, json={"entity_id": KSC, "csv_text": f"sku;harga\n{sku};{harga}", **isi})

        async def toko(self, harga, **isi):
            return await klien.post("/api/customer-prices", headers=kepala_admin, json={
                "customer_id": cus["id"], "product_id": pid, "sell_price": harga, "entity_id": KSC, "valid_from": HARI, **isi})

        async def setujui(self, pra):
            return await klien.post(f"/api/price-approvals/{pra}/approve", headers=manajer, json={"decision_notes": "uji"})

        async def khusus(self, harga, minimum=0.0, **isi):
            """Harga khusus seterusnya dari jalur lama yang masih berlaku."""
            d = pas.build_doc(customer=cus, product={"id": pid, "name": "Kain", "base_unit": "yard"}, entity_id=KSC, requested_price=harga,
                              requester=sales, status="approved", min_quantity=minimum)
            d.update(decided_at=now_iso(), **isi)
            await pas.insert(d)
            return d

        def isi(self, qty=10, unit="yard", **baris):
            return {"customer_id": cus["id"], "shipping_address_id": f"addr_{cus['id']}", "entity_id": KSC,
                    "items": [{"product_id": pid, "quantity": qty, "unit": unit, **baris}]}

        async def pesan(self, qty=10, unit="yard", **baris):
            return await klien.post("/api/sales-orders", headers=kepala_admin, json=self.isi(qty, unit, **baris))

        async def klien_pesan(self, isi):
            return await klien.post("/api/sales-orders", headers=kepala_admin, json=isi)

        async def harga_pesanan(self, qty=10, **baris):
            r = await self.pesan(qty, **baris)
            assert r.status_code == 200, r.text
            return r.json()["items"][0]["price"]
    d = Dunia()
    d.cus = cus
    return d


# ─── PG-072, 073, 108 — hari yang sama ───────────────────────────────────────────────────────────────────────────────
async def test_ganti_dari_tiap_pintu_pada_hari_yang_sama(dunia, klien, db):
    r = await dunia.impor_pt("41000")
    assert r.status_code == 200 and r.json()["applied"] == 1, r.text
    assert await dunia.harga_pesanan() == 41_000
    assert (await dunia.pt(42_000)).status_code == 200            # form menulis tanggal saja; impor tadi menulis jamnya
    assert await dunia.harga_pesanan() == 42_000
    r = await dunia.pt(43_000, semua_pt=True)
    assert r.status_code == 200 and r.json()["harga_umum_berubah"], r.text
    assert await dunia.harga_pesanan() == 43_000 and (await db.products.find_one({"id": dunia.barang}))["price"] == 43_000
    assert (await dunia.impor_pt("44000")).json()["applied"] == 1
    assert await dunia.harga_pesanan() == 44_000
    terbuka = await db.entity_prices.find({"product_id": dunia.barang, "entity_id": KSC, "status": "active", "valid_until": ""}).to_list(None)
    assert [x["sell_price"] for x in terbuka] == [44_000], "tepat satu harga yang masih terbuka"


async def test_hari_yang_sama_yang_ditetapkan_terakhir_menang(db):
    """PG-072, PG-073 dengan stempel tetap: disetujui 10.00 WIB, lalu diketik di form (tersimpan 00.00) dan sebaliknya; hari dihitung WIB."""
    from services import harga_masa as hm
    setuju = {"id": "a", "status": "active", "sell_price": 1, "valid_from": "2026-12-28T03:00:00+00:00", "approved_at": "2026-12-28T03:00:00+00:00", "created_at": "2026-12-27T02:00:00+00:00", "valid_until": ""}
    form = {"id": "b", "status": "active", "sell_price": 2, "valid_from": "2026-12-28T00:00:00+00:00", "created_at": "2026-12-28T05:00:00+00:00", "valid_until": ""}
    assert hm.pilih([setuju, form])["id"] == "b" and hm.pilih([{**form, "created_at": "2026-12-28T01:00:00+00:00"}, setuju])["id"] == "a"
    malam = {**setuju, "id": "c", "valid_from": "2026-12-27T18:30:00+00:00", "approved_at": "2026-12-27T18:30:00+00:00"}   # 01.30 WIB tanggal 28
    assert hm.hari_buku(malam["valid_from"]) == "2026-12-28" and hm.pilih([malam, {**form, "valid_from": "2026-12-27T00:00:00+00:00"}])["id"] == "c"
    await db.entity_prices.insert_many([dict(setuju), dict(form)])
    try:
        assert await hm.tutup_yang_lama("entity_prices", [setuju], form) == 1
        lama = await db.entity_prices.find_one({"id": "a"})
        assert (lama["valid_until"], lama["ditutup_oleh"], lama["valid_until_semula"]) == (form["valid_from"], "b", "")
        assert await hm.buka_yang_ditutup("entity_prices", form) == 1
        lama = await db.entity_prices.find_one({"id": "a"})
        assert lama["valid_until"] == "" and "ditutup_oleh" not in lama
    finally:
        await db.entity_prices.delete_many({"id": {"$in": ["a", "b"]}})


async def test_harga_toko_dari_form_sesudah_disetujui_hari_yang_sama(dunia, klien, db):
    r = await dunia.toko(20_000)
    assert r.json()["approval_required"], r.text
    assert (await dunia.setujui(r.json()["price_approval_id"])).status_code == 200
    assert await dunia.harga_pesanan() == 20_000
    r = await dunia.toko(45_000)
    assert r.status_code == 200 and not r.json()["approval_required"], r.text
    assert await dunia.harga_pesanan() == 45_000
    assert await db.customer_prices.count_documents({"product_id": dunia.barang, "status": "active", "valid_until": ""}) == 1


# ─── PG-764, 084, 083 — satu pintu harga barang ──────────────────────────────────────────────────────────────────────
async def test_kartu_barang_tidak_mengganti_harga(dunia, klien, db):
    alamat = f"/api/products/{dunia.barang}"
    r = await klien.patch(alamat, headers=dunia.h, json={"data": {"price": 55_000}, "dilihat": {"price": 40_000}})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "HARGA_LEWAT_DAFTAR" and "Harga per PT" in r.json()["detail"]["message"], r.text
    r = await klien.patch(alamat, headers=dunia.h, json={"data": {"price": 40_000, "description": "kain baru"}})   # layar lama mengirim harga apa adanya
    assert r.status_code == 200 and r.json()["description"] == "kain baru", r.text
    sku = (await db.products.find_one({"id": dunia.barang}))["sku"]
    r = await klien.post("/api/master-data/import-products", headers=dunia.h, files={"file": ("p.csv", f"sku,price,category\n{sku},77000,Polos\n".encode(), "text/csv")})
    assert r.status_code == 200 and r.json()["harga_berubah"] == 0, r.text
    assert any(x["kolom"] == "Harga jual" and "Harga per PT" in x["alasan"] for x in r.json()["diabaikan"]), r.text
    d = await db.products.find_one({"id": dunia.barang})
    assert (d["price"], d["category"]) == (40_000, "Polos")


async def test_semua_pt_sekaligus(dunia, klien, db):
    r = await klien.get("/api/pricelist/tiap-pt", headers=dunia.h, params={"product_id": dunia.barang})
    assert r.status_code == 200 and {x["price"] for x in r.json()["pt"]} == {40_000} and len(r.json()["pt"]) == len(await pls.pt_aktif()), r.text
    r = (await dunia.pt(47_000, semua_pt=True)).json()
    assert len(r["berubah"]) == len(await pls.pt_aktif()) and r["harga_umum_lama"] == 40_000
    for e in await pls.pt_aktif():
        assert (await pls.resolve_sell_price(e, dunia.barang, {}))["price"] == 47_000, e
    ulang = (await dunia.pt(47_000, semua_pt=True)).json()
    assert ulang["berubah"] == [] and len(ulang["tetap"]) == len(await pls.pt_aktif()), "diulang sesudah terputus: tidak menumpuk"
    r = (await dunia.pt(48_000, semua_pt=True, valid_from=_tgl(3))).json()
    assert not r["harga_umum_berubah"] and (await db.products.find_one({"id": dunia.barang}))["price"] == 47_000, "terjadwal: harga umum belum berubah"
    assert await dunia.harga_pesanan() == 47_000


async def test_semua_pt_hanya_yang_boleh_diatur(dunia, klien, db, peran_tanpa_acuan, akun, sesi):
    peran = await peran_tanpa_acuan({"pricelist": ["view", "manage"], "product": ["view"]})
    h = await sesi((await akun(peran, entitas=(KSC,)))["email"], entitas=KSC)
    r = await klien.post("/api/pricelist", headers=h, json={"product_id": dunia.barang, "sell_price": 49_000, "entity_id": KSC, "semua_pt": True})
    assert r.status_code == 200 and [x["entity_id"] for x in r.json()["berubah"]] == [KSC] and not r.json()["harga_umum_berubah"], r.text
    assert (await pls.resolve_sell_price(KANDA, dunia.barang, {}))["price"] == 40_000


# ─── PG-036, 040, 014 ────────────────────────────────────────────────────────────────────────────────────────────────
async def test_harga_khusus_sama_di_checkout_dan_tambah_barang(dunia, klien, db):
    pra = await dunia.khusus(30_000, minimum=50)
    assert await dunia.harga_pesanan(10) == 40_000, "di bawah jumlah minimum"
    r = await dunia.pesan(60)
    it = r.json()["items"][0]
    assert (it["price"], it["price_approval_id"], it["normal_price"], it["price_source"]) == (30_000, pra["id"], 40_000, "special_approval"), it
    from services import so_override_service as mesin
    lain = uid("prd")
    await db.products.insert_one({"id": lain, "sku": lain, "name": "Lain", "price": 9_000, "base_unit": "yard", "status": "active", "created_at": now_iso()})
    so = {"id": "so_x", "entity_id": KSC, "customer_id": dunia.cus["id"], "items": [{"product_id": lain}]}
    baru = await mesin._new_item(so, {"product_id": dunia.barang, "quantity": 60}, {"name": "Uji"})
    assert (baru["price"], baru["price_approval_id"]) == (30_000, pra["id"])
    assert (await mesin._new_item(so, {"product_id": dunia.barang, "quantity": 5}, {"name": "Uji"}))["price"] == 40_000


async def test_harga_khusus_ikut_satuan(dunia, klien):
    await dunia.khusus(30_000)
    r = await dunia.pesan(10, "meter")
    assert r.status_code == 200, r.text
    assert r.json()["items"][0]["price"] == pytest.approx(30_000 / 0.9144, abs=2), "per meter = harga per yard dikali isinya"


async def test_pembanding_harga_khusus_harga_yang_dibayar_toko(dunia, klien, db):
    assert (await dunia.toko(39_999, note="langganan")).status_code == 200
    await db.customer_prices.update_many({"customer_id": dunia.cus["id"]}, {"$set": {"status": "active"}})
    r = await klien.get("/api/price-approvals/hint", headers=dunia.h, params={"product_id": dunia.barang, "price": 35_000, "entity_id": KSC, "customer_id": dunia.cus["id"]})
    assert r.status_code == 200 and r.json()["list_price"] == 39_999, r.text


# ─── PG-087, 088 — satu harga tetap per toko ─────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("harga", [45_000, 20_000])
async def test_harga_toko_baru_menggantikan_harga_khusus(dunia, klien, db, harga):
    lama = await dunia.khusus(30_000)
    r = (await dunia.toko(harga)).json()
    if r["approval_required"]:
        assert await dunia.harga_pesanan() == 30_000, "belum disetujui: yang lama tetap dipakai"
        assert (await dunia.setujui(r["price_approval_id"])).json()["customer_price_effect"]["status"] == "active"
    assert (await db.price_approvals.find_one({"id": lama["id"]}))["status"] == "superseded"
    assert await dunia.harga_pesanan() == harga
    assert await db.notifications.count_documents({"type": "price_approval_superseded", "recipient_user": dunia.sales_akun["id"]}) >= 1
    r = await klien.delete(f"/api/customer-prices/{r['id']}", headers=dunia.h)    # PG-771 — salah ketik: yang lama kembali
    assert r.status_code == 200 and r.json()["berikutnya"] == {"price": 30_000, "source": "special_approval"}, r.text
    assert await dunia.harga_pesanan() == 30_000


async def test_harga_toko_terjadwal_harga_khusus_sampai_sehari_sebelumnya(dunia, db):
    lama = await dunia.khusus(30_000)
    assert (await dunia.toko(45_000, valid_from=_tgl(5))).status_code == 200
    assert (await db.price_approvals.find_one({"id": lama["id"]}))["valid_until"] == f"{_tgl(4)}T23:59:59+00:00"
    p = await db.products.find_one({"id": dunia.barang}, {"_id": 0})

    async def pada(n):
        return (await cps.resolve_one(KSC, dunia.cus["id"], dunia.barang, p, f"{_tgl(n)}T18:00:00+00:00" if n else None, include_special=True))["price"]
    assert (await pada(0), await pada(3), await pada(4)) == (30_000, 30_000, 45_000), "18.00 UTC hari ke-4 = pukul 01.00 WIB hari ke-5"


async def test_harga_seterusnya_diajukan_dari_harga_per_pelanggan(dunia, klien, db, sesi):
    r = await klien.post("/api/price-approvals", headers=dunia.h, json={"customer_id": dunia.cus["id"], "product_id": dunia.barang, "requested_price": 35_000, "entity_id": KSC})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "LEWAT_HARGA_PELANGGAN", r.text
    hs = await sesi(dunia.sales_akun["email"], entitas=KSC)
    isi = {"customer_id": dunia.cus["id"], "product_id": dunia.barang, "sell_price": 45_000, "entity_id": KSC}
    r = await klien.post("/api/customer-prices", headers=hs, json=isi)
    assert r.status_code == 400 and "Alasan" in r.json()["detail"], r.text
    r = await klien.post("/api/customer-prices", headers=hs, json={**isi, "note": "toko langganan lama"})
    assert r.status_code == 200 and r.json()["approval_required"] and r.json()["status"] == "pending_approval", r.text
    pra = r.json()["price_approval_id"]
    assert (await db.price_approvals.find_one({"id": pra}))["status"] == "draft", "masuk antrean sesudah buktinya dilampirkan"
    r = await klien.post(f"/api/price-approvals/{pra}/submit", headers=hs)
    assert r.status_code == 400 and r.json()["detail"]["code"] == "EVIDENCE_REQUIRED", r.text
    await db.price_approvals.update_one({"id": pra}, {"$set": {"attachments": [{"id": "a", "is_deleted": False}]}})
    assert (await klien.post(f"/api/price-approvals/{pra}/submit", headers=hs)).status_code == 200
    assert (await dunia.setujui(pra)).status_code == 200
    assert await dunia.harga_pesanan() == 45_000
    cp = (await db.customer_prices.find_one({"price_approval_id": pra}))["id"]
    r = await klien.delete(f"/api/customer-prices/{cp}", headers=hs)
    assert r.status_code == 403, "yang sudah berlaku hanya dinonaktifkan pemegang izinnya"


async def test_harga_toko_dinonaktifkan_pengajuannya_ikut_diakhiri(dunia, klien, db):
    r = (await dunia.toko(20_000)).json()
    await dunia.setujui(r["price_approval_id"])
    await klien.delete(f"/api/customer-prices/{r['id']}", headers=dunia.h)
    assert (await db.price_approvals.find_one({"id": r["price_approval_id"]}))["status"] == "revoked", "PG-107"


# ─── PG-771, 769 ─────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_harga_pt_salah_dimatikan_yang_lama_kembali(dunia, klien, db):
    a, b = (await dunia.pt(400_000)).json(), (await dunia.pt(41_000)).json()
    assert (await klien.delete(f"/api/pricelist/{a['id']}", headers=dunia.h)).status_code == 200    # bukan yang berlaku: harga sekarang tetap
    assert await dunia.harga_pesanan() == 41_000
    r = await klien.delete(f"/api/pricelist/{b['id']}", headers=dunia.h)
    assert r.json()["berikutnya"]["price"] == 40_000 and await dunia.harga_pesanan() == 40_000, r.text


async def test_impor_salah_kolom_disorot_dan_bisa_dibatalkan(dunia, klien, db):
    r = await dunia.impor_pt("150", pratinjau=True)
    assert r.status_code == 200 and r.json()["jumlah_tak_wajar"] == 1 and r.json()["jumlah_di_bawah_modal"] == 1, r.text
    assert await dunia.harga_pesanan() == 40_000, "pratinjau tidak menulis"
    r = await dunia.impor_pt("150")
    assert r.status_code == 409 and r.json()["detail"]["code"] == "HARGA_TAK_WAJAR" and r.json()["detail"]["tak_wajar"][0]["lama"] == 40_000, r.text
    r = await dunia.impor_pt("150", tetap_lanjut=True)
    assert r.json()["applied"] == 0 and "di bawah harga pokok" in r.json()["errors"][0], r.text
    r = (await dunia.impor_pt("150", tetap_lanjut=True, alasan="obral akhir tahun")).json()
    assert r["applied"] == 1 and await dunia.harga_pesanan() == 150
    impor = (await klien.get("/api/pricelist/impor", headers=dunia.h, params={"entity_id": KSC})).json()["items"][0]
    assert impor["impor_id"] == r["impor_id"] and impor["jumlah"] == 1
    r = await klien.delete(f"/api/pricelist/{impor['price_id']}", headers=dunia.h, params={"satu_impor": True})
    assert r.status_code == 200 and r.json()["dibatalkan"] == 1 and await dunia.harga_pesanan() == 40_000, r.text


# ─── PG-090 (C16) ────────────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("semua", [False, True])
async def test_di_bawah_harga_pokok_minta_alasan(dunia, db, semua):
    r = await dunia.pt(9_000, semua_pt=semua)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "DI_BAWAH_MODAL" and "10.000" not in r.text, r.text
    assert await dunia.harga_pesanan() == 40_000
    assert (await dunia.pt(9_000, semua_pt=semua, alasan="obral sisa warna")).status_code == 200
    d = await db.entity_prices.find_one({"product_id": dunia.barang, "entity_id": KSC, "sell_price": 9_000})
    assert d["alasan_di_bawah_modal"] == "obral sisa warna" and await dunia.harga_pesanan() == 9_000


# ─── PG-772 ──────────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_harga_pt_diturunkan_sebentar_tidak_meloloskan_harga_toko(dunia, klien, db):
    assert (await dunia.pt(20_000)).status_code == 200
    r = (await dunia.toko(21_000)).json()
    assert r["approval_required"] and "baru saja turun" in r["guard_verdict"]["summary"], r
    await klien.put("/api/config/values", headers=dunia.h, json={"items": [{"key": "pricelist.ingat_harga_pt_hari", "value": 0, "scope_type": "global", "reason": "uji"}]})
    try:
        assert not (await dunia.toko(21_500)).json()["approval_required"], "0 = tidak dilihat"
    finally:
        await klien.put("/api/config/values", headers=dunia.h, json={"items": [{"key": "pricelist.ingat_harga_pt_hari", "value": 7, "scope_type": "global", "reason": "uji"}]})


# ─── PG-770 ──────────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_harga_berubah_sejak_keranjang_dibuka(dunia, db):
    await dunia.pt(45_000)
    n = await db.sales_orders.count_documents({})
    r = await dunia.pesan(harga_dilihat=40_000)
    d = r.json()["detail"]
    assert r.status_code == 409 and d["code"] == "HARGA_BERUBAH" and (d["items"][0]["lama"], d["items"][0]["baru"]) == (40_000, 45_000), r.text
    assert await db.sales_orders.count_documents({}) == n and not await db.inventory_rolls.find_one({"product_id": dunia.barang, "length_reservations": {"$nin": [None, []]}})
    assert (await dunia.pesan(harga_dilihat=45_000)).json()["items"][0]["price"] == 45_000
    khusus = await dunia.khusus(30_000, valid_until=f"{_tgl(-1)}T23:59:59+00:00")
    r = await dunia.pesan(price_approval_id=khusus["id"], harga_dilihat=30_000)
    assert r.status_code == 409 and r.json()["detail"]["items"][0]["khusus_berakhir"], "dulu ditolak tanpa jalan"


# ─── PG-082, 085 ─────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_varian_grade_menunggu_harga(dunia, klien, db):
    from services.rnd_gate import HARGA_GRADE_PENANDA, menunggu_harga_grade
    alasan = f"Varian grade B {HARGA_GRADE_PENANDA}"
    await db.products.update_one({"id": dunia.barang}, {"$set": {"dibuat_dari": {"sebab": "ganti_grade_roll"}, "needs_review": True, "needs_review_reasons": [alasan]}})
    await db.entity_prices.delete_many({"product_id": dunia.barang})
    r = await klien.patch(f"/api/products/{dunia.barang}", headers=dunia.h, json={"data": {"reorder_point": 25}, "dilihat": {"reorder_point": 0}})
    assert r.status_code == 200 and menunggu_harga_grade(await db.products.find_one({"id": dunia.barang})), r.text
    assert (await dunia.pesan()).status_code == 400
    assert (await dunia.pt(25_000)).status_code == 200                      # satu PT: hanya PT itu yang bisa memesannya
    assert await dunia.harga_pesanan() == 25_000 and menunggu_harga_grade(await db.products.find_one({"id": dunia.barang}))
    katalog = (await klien.get("/api/products", headers=dunia.h, params={"orderable_only": True, "ids": dunia.barang})).json()
    assert [p["id"] for p in (katalog if isinstance(katalog, list) else katalog["items"])] == [dunia.barang]
    assert (await dunia.pt(26_000, semua_pt=True)).status_code == 200
    assert not menunggu_harga_grade(await db.products.find_one({"id": dunia.barang}))


# ─── PG-074, 757 ─────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_gabung_sku_membawa_harga_toko(dunia, db):
    from services import master_cleanup_refs as refs, master_cleanup_service as mcs
    await dunia.toko(45_000)
    await dunia.khusus(30_000, valid_until=f"{_tgl(9)}T23:59:59+00:00")
    lain = await pelanggan(db, nama="Toko Kedua")
    baru = {"id": uid("prd"), "sku": "PP8-GANTI", "name": "Kain Pengganti", "price": 41_000.0, "base_unit": "yard", "status": "active"}
    await db.products.insert_one(dict(baru))
    punya = {"entity_id": KSC, "customer_id": lain["id"], "status": "active", "valid_from": f"{HARI}T00:00:00+00:00", "valid_until": ""}
    await db.customer_prices.insert_many([{**punya, "id": uid("cpr"), "product_id": p, "sell_price": h} for p, h in ((dunia.barang, 33_000.0), (baru["id"], 34_000.0))])
    assert set((await refs.harga_toko([dunia.barang]))[dunia.barang]) == {(KSC, dunia.cus["id"]), (KSC, lain["id"])}
    salinan = await mcs._salin_harga(dunia.barang, baru, "mcb_uji", harga_pt=False)
    p = {"id": baru["id"], "price": 41_000.0}
    assert (await cps.resolve_one(KSC, dunia.cus["id"], baru["id"], p, include_special=True))["price"] == 30_000
    assert (await cps.resolve_one(KSC, lain["id"], baru["id"], p))["price"] == 34_000, "yang sudah punya harga sendiri tidak ditimpa"
    assert await db.entity_prices.count_documents({"product_id": baru["id"]}) == 0, "harga PT barang pengganti tidak berubah"
    await mcs._hapus_salinan(salinan, "mcb_uji")
    assert (await cps.resolve_one(KSC, dunia.cus["id"], baru["id"], p, include_special=True))["price"] == 41_000


async def test_gabung_toko_menyebut_bentrok_harga_khusus(dunia, db):
    from services import customer_merge_service as cms
    await dunia.khusus(23_000)
    lain = await pelanggan(db, nama="Toko Kembar")
    d = pas.build_doc(customer=lain, product={"id": dunia.barang, "name": "Kain", "base_unit": "yard"}, entity_id=KSC, requested_price=21_000, requester={}, status="approved")
    await pas.insert(d)
    pv = await cms.preview(await db.customers.find_one({"id": lain["id"]}, {"_id": 0}), await db.customers.find_one({"id": dunia.cus["id"]}, {"_id": 0}))
    assert not pv["can_merge"] and pv["harga_bentrok"][0] == {"product_id": dunia.barang, "entity_id": KSC, "nama": "Kain", "sumber": 21_000, "target": 23_000}, pv
    assert any("21.000" in h and "23.000" in h for h in pv["hambatan"])


# ─── PG-086, 105, 766, 767, 768 ──────────────────────────────────────────────────────────────────────────────────────
async def test_pembaca_lain_memakai_harga_pt_dan_toko(dunia, klien, db):
    await dunia.pt(50_000)
    from services import costing_service as cs, od_pricing_service as odp
    baris = next(r for r in await cs.wac_all(KSC) if r["product_id"] == dunia.barang)
    assert baris["price"] == 50_000, "PG-086"
    r = await klien.post("/api/labels/generate", headers=dunia.h, json={"product_id": dunia.barang, "warehouse_id": await gudang(db, KSC), "format": "escpos"})
    pt = await db.business_entities.find_one({"id": KSC})
    assert "50.000" in r.json()["content"] and (pt.get("short_name") or pt["legal_name"]).upper()[:20] in r.json()["content"] and "Lokasi" in r.json()["content"], r.text
    await dunia.khusus(30_000)
    item = {"source_product_id": dunia.barang, "quantity": 10, "unit": "yard"}
    await db.products.update_one({"id": dunia.barang}, {"$set": {"grade": "A"}})
    par = await odp.parent_price({"entity_id": KSC, "customer_id": dunia.cus["id"]}, item, None, {})
    assert (par["ref_price"], par["price_source"]) == (30_000, "special_approval"), "PG-767"
    r = await klien.get("/api/sample-quote", headers=dunia.h, params={"product_id": dunia.barang, "length": 2, "customer_id": dunia.cus["id"], "entity_id": KSC})
    assert r.status_code == 200 and r.json()["price_per_unit"] == 30_000, r.text
    r = await klien.post("/api/sales-orders", headers=dunia.h, json={**dunia.isi(2), "order_type": "sample", "sample_billing": "paid"})
    assert r.status_code == 200 and r.json()["items"][0]["price"] == 30_000, r.text


async def test_rentang_harga_artikel(dunia, db, klien):
    tid = uid("tpl")
    await db.product_templates.insert_one({"id": tid, "name": "Artikel PP8", "status": "active", "axes": [], "created_at": now_iso()})
    for h, st in ((0, "active"), (30_000, "active"), (50_000, "active"), (10, "inactive")):
        i = uid("prd")
        await db.products.insert_one({"id": i, "sku": i, "name": i, "price": h, "status": st, "template_id": tid, "base_unit": "yard", "created_at": now_iso()})
    t = next(x for x in (await klien.get("/api/product-templates", headers=dunia.h, params={"search": "Artikel PP8"})).json() if x["id"] == tid)
    assert (t["price_min"], t["price_max"]) == (30_000, 50_000)
