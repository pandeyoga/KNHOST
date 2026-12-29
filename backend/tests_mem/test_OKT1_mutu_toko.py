"""LN-012 / PG-001 — batas mutu terendah toko dipakai di semua cara roll masuk ke pesanan: dibuat, diubah, dipilih, dan diisi belakangan.

Dulu batasnya hanya diperiksa di Ganti roll, jadi toko yang meminta A tetap mendapat roll B saat pesanannya dibuat."""
from __future__ import annotations

import asyncio

import pytest

from tests_mem import pembantu_kirim as pk
from tests_mem.pembantu_kirim import KSC, so_kini

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module")
async def d(db, akun, sesi, kepala_admin):
    return await pk.buat_dunia(db, akun, sesi, kepala_admin)


@pytest.fixture
async def toko(klien, db, d, kepala_admin):
    """Toko yang mutu terendahnya A, dan toko lain tanpa aturan."""
    from tests_mem.pembantu_plg import pelanggan
    t = await pelanggan(db, nama=f"Toko Mutu {pk.uid('t')[-4:]}", ent=KSC, sales_id=d["sales"]["id"], npwp="82.613.905.4-441.000")
    await atur(klien, d, t["id"], "A")
    return {"id": t["id"], "a": t["addresses"][0]["id"]}


async def atur(klien, d, toko: str, minimum: str, catatan: str = ""):
    r = await klien.put(f"/api/customers/{toko}/grade-rules", headers=d["adm"],
                        json={"min_grade": minimum, "preferred_grades": [], "accept_bs": False, "note": catatan})
    assert r.status_code == 200, r.text
    return r.json()


async def kain(db, d, nama: str, mutu: str) -> str:
    """Satu huruf = satu roll 50 meter bermutu itu, urut dari yang paling lama."""
    pid = await pk.barang(db, d, nama, rol=[50] * len(mutu))
    rolls = await db.inventory_rolls.find({"product_id": pid}, {"_id": 0, "id": 1}).sort("roll_no", 1).to_list(None)
    for i, (r, g) in enumerate(zip(rolls, mutu)):
        await db.inventory_rolls.update_one({"id": r["id"]}, {"$set": {"grade": g, "created_at": f"2026-01-0{i + 1}T00:00:00+00:00"}})
    return pid


async def roll(db, pid: str, mutu: str) -> str:
    return (await db.inventory_rolls.find_one({"product_id": pid, "grade": mutu}, {"_id": 0, "id": 1}))["id"]


async def dipegang(db, oid: str):
    return sorted([r["grade"] async for r in db.inventory_rolls.find({"$or": [{"reserved_ref.id": oid}, {"length_reservations.ref.id": oid}]},
                                                                    {"_id": 0, "grade": 1})])


async def buat(klien, d, toko, pid: str, jumlah: float, **baris):
    return await klien.post("/api/sales-orders", headers=d["h_sales"], json={
        "customer_id": toko["id"], "shipping_address_id": toko["a"], "entity_id": KSC, "payment_term_code": "NET30", "allow_backorder": True,
        "items": [{"product_id": pid, "quantity": jumlah, "unit": "meter", **baris}]})


async def test_pesanan_dibuat_menunggu_dan_menulis_sebabnya(klien, db, d, toko):
    pid = await kain(db, d, "Hanya B", "B")
    r = await buat(klien, d, toko, pid, 50)
    assert r.status_code == 200, r.text
    so = await so_kini(db, r.json()["id"])
    assert await dipegang(db, so["id"]) == [] and so["status"] == "waiting_stock"
    assert [(b["backorder_qty"], b["mutu_tahan"]["qty"]) for b in so["backorders"]] == [(50, 50)]


async def test_pratinjau_tidak_menjanjikan_yang_akan_ditahan(klien, db, d, toko):
    from services.roll_service import rebuild_balance
    pid = await kain(db, d, "Pratinjau", "B")
    await rebuild_balance(pid, d["wid"], KSC)
    isi = {"entity_id": KSC, "customer_id": toko["id"], "items": [{"product_id": pid, "quantity": 50, "unit": "meter"}]}
    x = (await klien.post("/api/sales-orders/preview-allocation", headers=d["h_sales"], json=isi)).json()["lines"][0]
    assert (x["own_available"], x["mutu_tahan_qty"]) == (0, 50), x
    x = (await klien.post("/api/sales-orders/preview-allocation", headers=d["h_sales"], json={**isi, "customer_id": d["toko"][KSC]["id"]})).json()["lines"][0]
    assert (x["own_available"], x["mutu_tahan_qty"]) == (50, 0), x


async def test_yang_memenuhi_dipakai_dulu_sisanya_menunggu(klien, db, d, toko):
    pid = await kain(db, d, "B lalu A", "BA")
    so = await so_kini(db, (await buat(klien, d, toko, pid, 80)).json()["id"])
    assert await dipegang(db, so["id"]) == ["A"]
    assert [(b["backorder_qty"], b["mutu_tahan"]["qty"]) for b in so["backorders"]] == [(30, 30)]


async def test_toko_tanpa_batas_dan_kurang_biasa_tidak_berubah(klien, db, d, toko):
    lain = d["toko"][KSC]
    pid = await kain(db, d, "Bebas", "B")
    so = await so_kini(db, (await buat(klien, d, lain, pid, 80)).json()["id"])
    assert await dipegang(db, so["id"]) == ["B"] and "mutu_tahan" not in so["backorders"][0]
    pid = await kain(db, d, "Kurang biasa", "A")
    so = await so_kini(db, (await buat(klien, d, toko, pid, 80)).json()["id"])
    assert await dipegang(db, so["id"]) == ["A"] and "mutu_tahan" not in so["backorders"][0]


async def test_roll_pilihan_di_bawah_batas_ditolak_tanpa_menyebut_mutunya_ke_sales(klien, db, d, toko):
    pid = await kain(db, d, "Pilih Sendiri", "BA")
    rb, ra = await roll(db, pid, "B"), await roll(db, pid, "A")
    r = await buat(klien, d, toko, pid, 50, purchase_mode="roll", roll_lines=[{"roll_id": rb, "take_qty": 50}])
    assert r.status_code == 409 and r.json()["detail"]["code"] == "GRADE_DITOLAK", r.text
    pesan = r.json()["detail"]["message"]
    assert "batas mutu toko ini" in pesan and "Grade" not in pesan and "(A)" not in pesan, pesan
    r = await buat(klien, d, toko, pid, 50, purchase_mode="roll", roll_lines=[{"roll_id": ra, "take_qty": 50}])
    assert r.status_code == 200, r.text
    r = await klien.get("/api/inventory/rolls/available", headers=d["h_sales"], params={"product_id": pid, "entity_id": KSC, "customer_id": toko["id"]})
    assert [x["id"] for x in r.json()["items"] if x.get("di_bawah_batas")] == [rb], r.text


async def test_pesanan_ditambah_tidak_mengambil_yang_di_bawah_batas(klien, db, d, toko):
    from services import so_override_service as mesin
    pid = await kain(db, d, "Ditambah", "AB")
    oid = (await buat(klien, d, toko, pid, 50)).json()["id"]
    await mesin.apply(oid, {"lines": [{"product_id": pid, "quantity": 90}], "reason": "toko menambah pesanan"},
                               {"id": "u_adm", "name": "Admin", "role": "admin"}, can_loosen_term=True)
    so = await so_kini(db, oid)
    assert await dipegang(db, oid) == ["A"]
    assert [(b["backorder_qty"], b["mutu_tahan"]["qty"]) for b in so["backorders"]] == [(40, 40)]


async def test_barang_tiba_dilewati_dan_antrean_berikutnya_dilayani(klien, db, d, toko):
    from services.backorder_service import auto_fulfill_backorders
    pid = await kain(db, d, "Antrean", "A")
    await db.inventory_rolls.update_many({"product_id": pid}, {"$set": {"status": "hold"}})
    satu = (await buat(klien, d, toko, pid, 50)).json()["id"]
    dua = (await buat(klien, d, d["toko"][KSC], pid, 50)).json()["id"]
    await db.inventory_rolls.update_many({"product_id": pid}, {"$set": {"status": "available", "grade": "B"}})
    await auto_fulfill_backorders(pid, KSC)
    assert await dipegang(db, satu) == [] and await dipegang(db, dua) == ["B"]


async def test_penuhi_dari_stok_menolak_roll_di_bawah_batas(klien, db, d, toko):
    pid = await kain(db, d, "Penuhi", "B")
    oid, rb = (await buat(klien, d, toko, pid, 50)).json()["id"], await roll(db, pid, "B")
    r = await klien.post(f"/api/sales-admin/orders/{oid}/fulfillment-plan", headers=d["adm"],
                         json={"lines": [{"product_id": pid, "stock_qty": 50, "stock_roll_ids": [rb]}]})
    assert r.status_code == 400 and "batas mutu toko ini" in r.text, r.text
    assert await dipegang(db, oid) == []


async def test_batas_dilonggarkan_dengan_alasan_mengisi_yang_menunggu(klien, db, d, toko):
    pid = await kain(db, d, "Longgar", "B")
    oid = (await buat(klien, d, toko, pid, 50)).json()["id"]
    await atur(klien, d, toko["id"], "B", "Pemilik toko setuju B untuk musim ini")
    aturan = await db.customer_grade_rules.find_one({"customer_id": toko["id"]})
    assert aturan["history"][-1]["note"] == "Pemilik toko setuju B untuk musim ini"
    so = await so_kini(db, oid)
    assert await dipegang(db, oid) == ["B"] and so["status"] == "reserved" and "mutu_tahan" not in so["backorders"][0]


async def test_pesanan_lama_dan_pengganti_retur_tidak_diubah(klien, db, d, toko):
    from services import alokasi_pesanan as ap
    await atur(klien, d, toko["id"], "")
    pid = await kain(db, d, "Lama", "BB")
    oid = (await buat(klien, d, toko, pid, 50)).json()["id"]
    await atur(klien, d, toko["id"], "A")
    assert await dipegang(db, oid) == ["B"]
    await pk.konfirmasi(klien, d, oid)   # roll yang sudah dipegang tidak diperiksa ulang
    ctx = await ap.dari_pesanan({"id": "so_pengganti", "entity_id": KSC, "customer_id": toko["id"], "items": [{"product_id": pid, "required_grade": "B"}]})
    assert [r["grade"] for r in (await ap.stok_layak(ctx, pid, 50))["rolls"]] == ["B"]   # mutunya = yang dulu dijual


async def test_dua_toko_bersamaan_tetap_menurut_batasnya(klien, db, d, toko):
    pid = await kain(db, d, "Berebut", "BABA")
    a, b = await asyncio.gather(buat(klien, d, toko, pid, 100), buat(klien, d, d["toko"][KSC], pid, 100))
    assert a.status_code == b.status_code == 200, (a.text, b.text)
    assert "B" not in await dipegang(db, a.json()["id"])
    semua = await dipegang(db, a.json()["id"]) + await dipegang(db, b.json()["id"])
    assert len(semua) <= 4 and await db.inventory_rolls.count_documents({"product_id": pid}) == 4
