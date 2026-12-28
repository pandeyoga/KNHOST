"""G1-D / SO-01 (gelombang besar) — layar pemenuhan hanya menawarkan kain yang benar-benar bisa dipakai.

Hitungan tangan (produk baru, PT ent_ksc, pesanan butuh 500 yard):
  gudang aktif: roll 300 (100 di antaranya sudah dipesan untuk dipotong) + roll 200 = 400 yard bebas;
  gudang nonaktif: 200 yard (0 yang ditawarkan); roll yang sedang dipindahkan: 70 yard (0 yang ditawarkan);
  dicadangkan untuk makloon, belum terkunci di roll: 50 yard → tersedia = 400 − 50 = 350 (dulu layar menulis 600).

    python -m pytest backend/tests_mem/test_GB_G1D_pemenuhan_jujur.py -n 0 -q
"""
from __future__ import annotations

import uuid

import pytest

from core_utils import now_iso

pytestmark = pytest.mark.anyio
KSC, KANDA = "ent_ksc", "ent_kanda"


async def _roll(db, pid, wid, panjang, owner=KSC, dipesan=0, pindah=False):
    rid = f"roll_{uuid.uuid4().hex[:8]}"
    await db.inventory_rolls.insert_one({
        "id": rid, "roll_no": rid[-6:].upper(), "product_id": pid, "warehouse_id": wid, "owner_entity_id": owner,
        "status": "available", "lot": "L1", "grade": "A", "unit": "yard", "length_initial": panjang,
        "length_remaining": panjang, "length_reserved": dipesan,
        "length_reservations": [{"id": "rsv1", "qty": dipesan, "status": "reserved",
                                 "ref": {"type": "sales_order", "id": "so_lain"}}] if dipesan else [],
        "active_movement": {"id": "pa1"} if pindah else None,
        "received_date": "2026-01-01", "created_at": "2026-01-01T00:00:00+00:00"})
    from services.roll_service import rebuild_balance
    await rebuild_balance(pid, wid, owner)
    return rid


@pytest.fixture(scope="module")
async def pesanan(db, aplikasi):
    pid = f"prd_{uuid.uuid4().hex[:8]}"
    await db.products.insert_one({"id": pid, "sku": pid, "name": "Kain Uji Jujur", "base_unit": "yard", "status": "active",
                                  "price": 10_000, "created_at": now_iso()})
    aktif, mati = f"wh_{uuid.uuid4().hex[:8]}", f"wh_{uuid.uuid4().hex[:8]}"
    for wid, on in ((aktif, True), (mati, False)):
        await db.warehouses.insert_one({"id": wid, "code": wid, "name": wid, "city": "Bandung", "active": on,
                                        "roles": ["storage"], "entity_ids": [KSC], "sharing_mode": "shared"})
    r = {"besar": await _roll(db, pid, aktif, 300, dipesan=100), "kecil": await _roll(db, pid, aktif, 200),
         "mati": await _roll(db, pid, mati, 200), "pindah": await _roll(db, pid, aktif, 70, pindah=True),
         "kanda_mati": await _roll(db, pid, mati, 800, owner=KANDA)}
    await db.material_reservations.insert_one({"id": f"mr_{pid}", "product_id": pid, "owner_entity_id": KSC, "qty": 50,
                                               "locked_qty": 0, "status": "active"})
    so = {"id": f"so_{pid}", "number": f"SO-{pid}", "entity_id": KSC, "customer_id": "c1", "customer_name": "Toko",
          "customer_city": "Kota Bandung", "status": "waiting_stock", "created_at": now_iso(), "allocations": [],
          "has_backorder": True,
          "items": [{"product_id": pid, "sku": pid, "product_name": "Kain Uji Jujur", "quantity": 500, "unit": "yard",
                     "base_quantity": 500, "base_unit": "yard", "reserved_qty": 0, "backorder_qty": 500}],
          "backorders": [{"id": "bo1", "product_id": pid, "product_name": "Kain Uji Jujur", "entity_id": KSC,
                          "backorder_qty": 500, "reserved_qty": 0, "requested_qty": 500, "status": "waiting_stock"}]}
    await db.sales_orders.insert_one(dict(so))
    return {"pid": pid, "aktif": aktif, "mati": mati, "so": so, **r}


async def test_panduan_pemenuhan_memakai_stok_tersedia_yang_sama(aplikasi, pesanan):
    from services import fulfillment_wizard_service as wiz
    item = (await wiz.analyze(pesanan["so"]["id"], [KSC]))["items"][0]
    assert item["own_available"] == 350
    assert [(w["warehouse_id"], w["available_qty"]) for w in item["own_warehouses"]] == [(pesanan["aktif"], 350)]
    assert item["other_entities"] == []                       # 800 yard PT lain ada di gudang nonaktif
    assert item["recommendation"] == "pengadaan" and item["qty_needed"] == 500


async def test_rencana_pemenuhan_rincian_gudang_dan_roll_sama_dengan_totalnya(aplikasi, pesanan):
    from services import fulfillment_plan_service as fps
    baris = (await fps.plan_options(pesanan["so"]))["lines"][0]
    assert baris["own_available"] == 350
    assert [(w["warehouse_id"], w["available_qty"]) for w in baris["own_by_warehouse"]] == [(pesanan["aktif"], 350)]
    assert {r["id"]: r["length_remaining"] for r in baris["own_rolls"]} == {pesanan["besar"]: 200, pesanan["kecil"]: 200}


async def test_roll_pilihan_di_gudang_nonaktif_ditolak(aplikasi, pesanan):
    from services import fulfillment_plan_service as fps
    from services.fulfillment_decision_service import FulfillmentError
    opts = await fps.plan_options(pesanan["so"])
    with pytest.raises(FulfillmentError, match="sudah tidak tersedia"):
        fps._validate([{"product_id": pesanan["pid"], "stock_qty": 100, "stock_roll_ids": [pesanan["mati"]]}], opts)


async def test_panduan_pemenuhan_menghitung_dalam_satuan_dasar(aplikasi, db, pesanan):
    """340 meter = 371,83 yard: stok 350 yard TIDAK cukup (dulu 350 ≥ 340 dianggap cukup)."""
    from services import fulfillment_wizard_service as wiz
    so = {**pesanan["so"], "id": "so_meter", "number": "SO-METER"}
    so["items"] = [{**so["items"][0], "quantity": 340, "unit": "meter", "base_quantity": 371.83}]
    await db.sales_orders.insert_one(dict(so))
    item = (await wiz.analyze("so_meter", [KSC]))["items"][0]
    assert item["qty_needed"] == 371.83 and item["unit"] == "yard" and item["recommendation"] == "pengadaan"


async def test_gudang_tujuan_pembelian_mengenali_kota_yang_ditulis_berbeda(aplikasi, db, pesanan):
    from services import fulfillment_wizard_service as wiz
    await db.warehouses.insert_one({"id": "wh_mdn", "code": "MDN", "name": "Gudang Medan", "city": "Medan", "active": True,
                                    "roles": ["storage"], "entity_ids": [KSC], "sharing_mode": "shared"})
    assert await wiz._pr_warehouse_for_so({"entity_id": KSC, "customer_city": "Kota Medan", "allocations": []}) == "wh_mdn"


# ── tinjauan butir 3: angka yang ditawarkan = angka yang didapat ────────────────────────────────────────────────────
# Pesanan 100 yard belum dapat apa-apa. Stok sesudahnya: 40 yard biasa + 50 yard yang keadaannya berbeda-beda.
@pytest.fixture(scope="module")
async def gudang_lain(db, aplikasi):
    """Gudang Retur di kota yang sama dan gudang di kota lain (Cirebon)."""
    sid = f"site_{uuid.uuid4().hex[:8]}"
    await db.warehouse_sites.insert_one({"id": sid, "name": "Harjamukti", "city": "Cirebon", "city_code": "32.74"})
    out = {"retur": f"wh_{uuid.uuid4().hex[:8]}", "cirebon": f"wh_{uuid.uuid4().hex[:8]}", "site": sid}
    await db.warehouses.insert_one({"id": out["retur"], "code": out["retur"], "name": "Gudang Retur Uji", "city": "Bandung",
                                    "active": True, "roles": ["return"]})
    await db.warehouses.insert_one({"id": out["cirebon"], "code": out["cirebon"], "name": "Gudang Cirebon Uji",
                                    "city": "Cirebon", "site_id": sid, "active": True, "roles": ["storage"]})
    yield out
    await db.warehouses.delete_many({"id": {"$in": [out["retur"], out["cirebon"]]}})
    await db.warehouse_sites.delete_one({"id": sid})


async def _menunggu(klien, db, sesi, aturan="allow_mixed", **lain):
    from test_GB_G1D_lot import _kain, _masuk, _pesan, _so, _toko
    h = await sesi("admin@kainnusantara.id")
    pid = await _kain(db)
    so = await _so(db, await _pesan(klien, h, await _toko(db, aturan), pid, 100, allow_backorder=True,
                                    **lain))
    assert so["backorders"][0]["backorder_qty"] == 100
    biasa = await _masuk(db, pid, "A", 40)
    return h, pid, so, biasa


async def _ubah(db, roll, **isi):
    from services.roll_service import rebuild_balance
    await db.inventory_rolls.update_one({"id": roll["id"]}, {"$set": isi})
    await rebuild_balance(roll["product_id"], roll["warehouse_id"], KSC)
    if isi.get("warehouse_id"):
        await rebuild_balance(roll["product_id"], isi["warehouse_id"], KSC)


KEADAAN = {
    "biasa": (lambda g, so: {}, 90, ""),
    "gudang_retur": (lambda g, so: {"warehouse_id": g["retur"]}, 40, "retur"),
    "untuk_pesanan_lain": (lambda g, so: {"earmarked_for": {"type": "order", "id": "so_lain", "name": "SO-LAIN"}}, 40, "disisihkan"),
    "untuk_pesanan_ini": (lambda g, so: {"earmarked_for": {"type": "order", "id": so["id"], "name": so["number"]}}, 90, ""),
    "sedang_dipindah": (lambda g, so: {"active_movement": {"type": "putaway", "id": "x"}}, 40, "dipindah"),
    "grade_bs": (lambda g, so: {"grade": "BS"}, 40, "BS"),
    "tertahan": (lambda g, so: {"status": "hold"}, 40, "ditahan"),
}


@pytest.mark.parametrize("keadaan", list(KEADAAN))
async def test_yang_ditawarkan_layar_pemenuhan_sama_dengan_yang_didapat(klien, db, sesi, gudang_lain, keadaan):
    from test_GB_G1D_lot import _masuk
    ubah, harap, sebab = KEADAAN[keadaan]
    h, pid, so, _biasa = await _menunggu(klien, db, sesi)
    r50 = await _masuk(db, pid, "A", 50)
    await _ubah(db, r50, **ubah(gudang_lain, so))
    alamat = f"/api/sales-admin/orders/{so['id']}/fulfillment-plan"
    ln = (await klien.get(alamat, headers=h)).json()["lines"][0]
    assert ln["own_available"] == harap, ln
    assert round(sum(w["available_qty"] for w in ln["own_by_warehouse"]), 2) == harap
    assert round(sum(r["length_remaining"] for r in ln["own_rolls"]), 2) == harap
    if sebab:       # rollnya ditunjuk orang: ditolak dengan sebab yang benar, bukan "muat ulang"
        r = await klien.post(alamat, headers=h, json={"lines": [{"product_id": pid, "stock_qty": 50, "stock_roll_ids": [r50["id"]]}]})
        assert r.status_code >= 400 and sebab in r.text and r50["roll_no"] in r.text, r.text
    r = await klien.post(alamat, headers=h, json={"lines": [{"product_id": pid, "stock_qty": harap}],
                                                  "dilihat": {pid: {"kurang": ln["backorder_qty"], "direncanakan": ln["planned_qty"]}}})
    assert r.status_code == 200, r.text
    akhir = await db.sales_orders.find_one({"id": so["id"]}, {"_id": 0})
    assert sum(a["quantity"] for a in akhir["allocations"]) == harap


async def test_panduan_pemenuhan_memakai_kelayakan_yang_sama(klien, db, sesi, gudang_lain):
    from services import fulfillment_wizard_service as wiz
    from test_GB_G1D_lot import _masuk
    _h, pid, so, _biasa = await _menunggu(klien, db, sesi)
    await _ubah(db, await _masuk(db, pid, "A", 60), warehouse_id=gudang_lain["retur"])
    item = (await wiz.analyze(so["id"], [KSC]))["items"][0]
    assert item["own_available"] == 40 and item["recommendation"] != "alokasi_stok"


async def test_sebab_penolakan_toko_wajib_satu_lot(klien, db, sesi, gudang_lain):
    """Lot A 40 biasa + A 60 di Gudang Retur: kurangnya karena stok, bukan karena lot."""
    from test_GB_G1D_lot import _masuk
    h, pid, so, _biasa = await _menunggu(klien, db, sesi, "strict_single")
    await _ubah(db, await _masuk(db, pid, "A", 60), warehouse_id=gudang_lain["retur"])
    alamat = f"/api/sales-admin/orders/{so['id']}/fulfillment-plan"
    ln = (await klien.get(alamat, headers=h)).json()["lines"][0]
    assert (ln["own_available"], ln["own_lot"]) == (40, {"usable_qty": 40, "blocked_qty": 0, "can_record": True})
    r = await klien.post(alamat, headers=h, json={"lines": [{"product_id": pid, "stock_qty": 100}]})
    assert r.status_code >= 400 and "hanya 40" in r.text and "wajib satu lot" not in r.text, r.text
    await _masuk(db, pid, "B", 30)
    r = await klien.post(alamat, headers=h, json={"lines": [{"product_id": pid, "stock_qty": 70}]})
    assert r.status_code >= 400 and "wajib satu lot" in r.text and "40" in r.text, r.text


async def test_layar_pemenuhan_ambil_sendiri_hanya_menawarkan_kota_itu(klien, db, sesi, gudang_lain):
    """Kota pesanan Cirebon: 40 yard di sana, 60 yard di kota lain."""
    from test_GB_G1D_lot import _masuk
    h, pid, so, biasa = await _menunggu(klien, db, sesi, fulfillment_city="Cirebon")
    await _ubah(db, biasa, warehouse_id=gudang_lain["cirebon"])
    r60 = await _masuk(db, pid, "A", 60)
    alamat = f"/api/sales-admin/orders/{so['id']}/fulfillment-plan"
    assert (await klien.get(alamat, headers=h)).json()["lines"][0]["own_available"] == 100         # dikirim: kota lain ikut
    await db.sales_orders.update_one({"id": so["id"]}, {"$set": {"fulfillment_method": "ambil"}})
    ln = (await klien.get(alamat, headers=h)).json()["lines"][0]
    assert ln["own_available"] == 40 and [x["qty"] for x in ln["stock_elsewhere"]] == [60]
    assert "Ambil sendiri hanya dari Cirebon" in ln["city_note"], ln
    r = await klien.post(alamat, headers=h, json={"lines": [{"product_id": pid, "stock_qty": 60, "stock_roll_ids": [r60["id"]]}]})
    assert r.status_code >= 400 and "mengambil sendiri di Cirebon" in r.text, r.text
