"""G1-C T6 (12-IZ-08 + N2-a) — kepemilikan di Meja Saya lewat id (satu pintu `sales_ownership.owner_clause`), pengurutan `sort`
di daftar pesanan/retur, dan `mine` untuk retur.

Aturan yang dikunci:
* pencocokan nama tampilan dihapus: dua akun bernama sama tidak saling melihat; dokumen yang hanya menyimpan nama
  (`created_by` = nama) tidak ikut;
* co-sales (`sales_team`) melihat pesanan bersama di Meja Saya — definisi sama dengan daftar pesanan;
* keputusan M2: pesanan mengikuti keadaan SAAT DIBUAT — pelanggan yang kemudian dipindah ke PIC baru tidak membawa
  pesanan lama ke PIC baru (`sales_id` pesanan tidak berubah);
* sopir: kiriman hanya yang `driver_id`-nya dia atau pengiriman yang ditugaskan kepadanya (bukan kecocokan nama).
"""
from __future__ import annotations

import uuid

import pytest

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
SKRG = "2026-11-28T00:00:00+00:00"


def _so(**kw) -> dict:
    d = {"id": f"so_g1c_t6_{uuid.uuid4().hex[:6]}", "number": f"SO-G1C6-{uuid.uuid4().hex[:12]}", "entity_id": KSC,
         "customer_name": "Toko Milik", "order_type": "regular", "status": "waiting_approval", "grand_total": 1000.0,
         "created_at": SKRG, "updated_at": SKRG}
    d.update(kw)
    return d


def _ids(desk, qid):
    return {r["ref_id"] for q in desk["queues"] if q["id"] == qid for r in q["rows"]}


async def _meja(klien, sesi, u):
    r = await klien.get("/api/desks/me", headers=await sesi(u))
    assert r.status_code == 200, r.text
    return r.json()


async def test_dua_sales_bernama_sama_tidak_saling_melihat(klien, db, sesi, akun):
    a, b = await akun("sales"), await akun("sales")
    await db.users.update_many({"id": {"$in": [a["id"], b["id"]]}}, {"$set": {"name": "Budi Sama"}})
    a["name"] = b["name"] = "Budi Sama"
    so_a = _so(sales_id=a["id"], created_by=a["id"])
    so_b = _so(sales_id=b["id"], created_by=b["id"])
    so_nama = _so(created_by="Budi Sama")           # jejak hanya nama tampilan (data lama)
    for o in (so_a, so_b, so_nama):
        await db.sales_orders.insert_one(dict(o))
    ids_a = _ids(await _meja(klien, sesi, a), "so_menunggu")
    ids_b = _ids(await _meja(klien, sesi, b), "so_menunggu")
    assert ids_a == {so_a["id"]} and ids_b == {so_b["id"]}


async def test_co_sales_melihat_pesanan_bersama_dan_pic_baru_tidak_membawa_pesanan_lama(klien, db, sesi, akun):
    ani, budi, cici = await akun("sales"), await akun("sales"), await akun("sales")
    bersama = _so(sales_id=ani["id"], created_by=ani["id"],
                  sales_team=[{"sales_id": budi["id"], "sales_name": "Budi", "share_pct": 30}])
    await db.sales_orders.insert_one(dict(bersama))
    # pelanggan dipindah ke Cici (PIC baru) SESUDAH pesanan dibuat — pesanan tetap milik Ani/Budi (M2)
    await db.customers.insert_one({"id": "cus_g1c_t6", "name": "Toko Pindah", "entity_id": KSC, "assigned_sales_id": cici["id"]})
    assert bersama["id"] in _ids(await _meja(klien, sesi, ani), "so_menunggu")
    assert bersama["id"] in _ids(await _meja(klien, sesi, budi), "so_menunggu")      # co-sales (dulu hilang)
    assert bersama["id"] not in _ids(await _meja(klien, sesi, cici), "so_menunggu")  # PIC baru tidak ikut


async def test_meja_saya_sama_dengan_daftar_pesanan(klien, db, sesi, akun):
    """Satu definisi: id pesanan di Meja Saya (menunggu) ⊆ daftar `/sales-orders` milik orang yang sama."""
    u, lain = await akun("sales"), await akun("sales")
    mine = _so(sales_id=u["id"], created_by=lain["id"])      # dibuat Admin Sales atas nama sales
    bukan = _so(sales_id=lain["id"], created_by=lain["id"])
    for o in (mine, bukan):
        await db.sales_orders.insert_one(dict(o))
    meja = _ids(await _meja(klien, sesi, u), "so_menunggu")
    daftar = {o["id"] for o in (await klien.get("/api/sales-orders", headers=await sesi(u))).json()}
    assert mine["id"] in meja and bukan["id"] not in meja
    assert meja <= daftar


async def test_sopir_hanya_kiriman_berid(klien, db, sesi, akun):
    sopir, rekan = await akun("driver"), await akun("driver")
    await db.users.update_many({"id": {"$in": [sopir["id"], rekan["id"]]}}, {"$set": {"name": "Joko Sama"}})
    sopir["name"] = rekan["name"] = "Joko Sama"
    dasar = {"entity_id": KSC, "status": "dispatched", "logistics_status": "on_the_way", "customer_name": "Toko Kirim",
             "created_at": SKRG}
    milik = {"id": f"shp_g1c_{uuid.uuid4().hex[:6]}", "number": "SJ-G1C-1", "driver_id": sopir["id"], **dasar}
    rekan_sj = {"id": f"shp_g1c_{uuid.uuid4().hex[:6]}", "number": "SJ-G1C-2", "driver_id": rekan["id"], **dasar}
    nama_saja = {"id": f"shp_g1c_{uuid.uuid4().hex[:6]}", "number": "SJ-G1C-3", "driver_name": "Joko Sama", **dasar}
    for s in (milik, rekan_sj, nama_saja):
        await db.shipments.insert_one(dict(s))
    assert _ids(await _meja(klien, sesi, sopir), "kiriman") == {milik["id"]}
    assert _ids(await _meja(klien, sesi, rekan), "kiriman") == {rekan_sj["id"]}


# ── sort & mine ──────────────────────────────────────────────────────────────
async def test_parse_sort_daftar_putih():
    from pagination import parse_sort
    izin = {"created_at", "number", "customer_name"}
    assert parse_sort("", izin) == ("created_at", -1)
    assert parse_sort("number", izin) == ("number", 1)
    assert parse_sort("-number", izin) == ("number", -1)
    assert parse_sort("customer_name:desc", izin) == ("customer_name", -1)
    assert parse_sort("password_hash", izin) == ("created_at", -1)       # di luar daftar putih → bawaan


async def test_daftar_pesanan_membaca_sort(klien, db, kepala_admin):
    k = uuid.uuid4().hex[:5]
    for i, nama in enumerate(("Cahaya", "Anggun", "Bunga")):
        await db.sales_orders.insert_one(_so(number=f"ZS-{k}-{i}", customer_name=f"{nama} {k}", status="approved",
                                             created_at=f"2026-11-2{i}T00:00:00+00:00"))
    async def nama(sort):
        r = await klien.get(f"/api/sales-orders?page=1&page_size=50&q={k}&sort={sort}", headers=kepala_admin)
        assert r.status_code == 200, r.text
        return [o["customer_name"].split()[0] for o in r.json()["items"]]
    assert await nama("customer_name") == ["Anggun", "Bunga", "Cahaya"]
    assert await nama("-customer_name") == ["Cahaya", "Bunga", "Anggun"]
    assert await nama("") == ["Bunga", "Anggun", "Cahaya"]              # bawaan: terbaru dulu (created_at menurun)


async def test_daftar_retur_membaca_sort_dan_mine(klien, db, kepala_admin, sesi, akun):
    adm = await db.users.find_one({"email": "admin@kainnusantara.id"}, {"_id": 0})
    k = uuid.uuid4().hex[:5]
    so_saya = _so(created_by=adm["id"], sales_id=adm["id"], status="approved")
    so_lain = _so(created_by="usr_lain_g1c", sales_id="usr_lain_g1c", status="approved")
    for o in (so_saya, so_lain):
        await db.sales_orders.insert_one(dict(o))
    for i, (nama, so) in enumerate((("Cahaya", so_saya), ("Anggun", so_lain), ("Bunga", so_saya))):
        await db.sales_returns.insert_one({"id": f"ret_g1c_{k}_{i}", "number": f"RJ-{k}-{i}", "entity_id": KSC,
                                           "status": "pending_approval", "customer_name": f"{nama} {k}", "order_id": so["id"],
                                           "items": [], "created_at": f"2026-11-2{i}T00:00:00+00:00"})
    async def ambil(qs):
        r = await klien.get(f"/api/sales-returns?page=1&page_size=50&q={k}&{qs}", headers=kepala_admin)
        assert r.status_code == 200, r.text
        return [o["customer_name"].split()[0] for o in r.json()["items"]]
    assert await ambil("sort=customer_name") == ["Anggun", "Bunga", "Cahaya"]
    assert await ambil("sort=-customer_name") == ["Cahaya", "Bunga", "Anggun"]
    assert sorted(await ambil("mine=true")) == ["Bunga", "Cahaya"]           # hanya retur atas pesanan milik admin
    assert sorted(await ambil("")) == ["Anggun", "Bunga", "Cahaya"]          # tanpa `mine`: peran "semua" melihat semuanya
    # hitungan tab memakai saringan yang sama
    r = await klien.get("/api/sales-returns/status-counts?mine=true", headers=kepala_admin)
    assert r.json()["all"] >= 2 and r.json().get("pending_approval", 0) >= 2
