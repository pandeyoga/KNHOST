"""Kotak cari daftar panjang disaring server di semua baris, bukan hanya di baris yang sudah termuat. FIXTURE, bukan alur."""
from __future__ import annotations

import uuid

import pytest

from core_utils import now_iso
from pembantu_prn import larik_tapis

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"


@pytest.fixture(scope="module")
async def isi(db, akun, sesi, aplikasi):
    t = uuid.uuid4().hex[:6].upper()
    wh = f"wh_cari_{t}"
    await db.warehouses.insert_one({"id": wh, "name": f"Gudang {t}", "code": f"C{t}", "status": "active", "created_at": now_iso()})
    await db.products.insert_one({"id": f"p_{t}", "sku": f"KLR-{t}", "name": f"Kain Lerak {t}", "status": "active", "created_at": now_iso()})
    await db.purchase_orders.insert_one({"id": f"po_{t}", "po_number": f"KSC/PO-{t}", "entity_id": KSC, "created_at": now_iso()})
    dasar = {"owner_entity_id": KSC, "warehouse_id": wh, "product_id": "p_lain", "status": "available", "length_initial": 50.0, "length_remaining": 50.0,
             "unit": "yard", "lot": "L-1"}
    await db.inventory_rolls.insert_many([
        {**dasar, "id": f"r{i}_{t}", "roll_no": f"RL-{t}-{i:02d}", "created_at": f"2026-12-0{i + 1}T00:00:00+00:00", **x}
        for i, x in enumerate([{}, {}, {"product_id": f"p_{t}"}, {"po_id": f"po_{t}"}, {"rfid_tag_id": f"tag_{t}", "bin_code": f"RAK-{t}"},
                               {"rfid_tag_id": f"tag2_{t}"}])])
    await db.rfid_tags.insert_many([
        {"id": f"tag_{t}", "epc": f"E280{t}".ljust(24, "0"), "roll_id": f"r4_{t}", "roll_no": f"RL-{t}-04", "lot": "L-1", "product_id": "p_lain", "owner_entity_id": KSC,
         "warehouse_id": wh, "status": "active", "label_pending": True, "encoded_at": "2026-12-01T00:00:00+00:00"},
        {"id": f"tag2_{t}", "epc": f"E281{t}".ljust(24, "0"), "roll_id": f"r5_{t}", "roll_no": f"RL-{t}-05", "lot": "L-1", "product_id": f"p_{t}", "owner_entity_id": KSC,
         "warehouse_id": wh, "status": "active", "label_pending": True, "encoded_at": "2026-12-02T00:00:00+00:00"}])
    return {"t": t, "wh": wh, "h": await sesi(await akun("admin"))}


async def _roll(klien, isi, jalan, kunci, q, **lain):
    r = await klien.get(f"/api/rfid/{jalan}", params={"warehouse_id": isi["wh"], "q": q, "limit": 1, **lain}, headers={**isi["h"], "X-Entity-Id": KSC})
    assert r.status_code == 200, r.text
    return [x["roll_no"].rsplit("-", 1)[1] for x in r.json()[kunci]], r.json()


@pytest.mark.parametrize("kata,harap", [("RL-{t}-01", "01"), ("lerak {t}", "02"), ("PO-{t}", "03")])
async def test_belum_bertag_dicari_menurut_roll_barang_dan_dokumen(klien, isi, kata, harap):
    rolls, isi_ = await _roll(klien, isi, "untagged-rolls", "rolls", kata.format(**isi))
    assert rolls == [harap] and isi_["total"] == 1


async def test_tag_kandidat_cetak_dan_lokasi_dicari_di_server(klien, isi):
    t = isi["t"]
    for jalan, kunci in (("tags", "tags"), ("print-candidates", "rolls"), ("locations", "items")):
        assert (await _roll(klien, isi, jalan, kunci, f"RL-{t}-04"))[0] == ["04"], jalan      # yang terbaru (05) memenuhi batas satu baris
        assert (await _roll(klien, isi, jalan, kunci, f"lerak {t}"))[0] == ["05"], jalan
        assert (await _roll(klien, isi, jalan, kunci, "tidak ada yang begini"))[0] == [], jalan
    assert (await _roll(klien, isi, "tags", "tags", f"E280{t}"))[0] == ["04"]
    assert (await _roll(klien, isi, "locations", "items", f"RAK-{t}"))[0] == ["04"]            # rak yang tercatat di rollnya
    assert (await _roll(klien, isi, "locations", "items", f"RAK-{t}"))[1]["total"] == 1


async def test_transfer_dan_pesanan_sample_dicari_di_server(klien, db, isi):
    t, h = isi["t"], {**isi["h"], "X-Entity-Id": KSC}
    await db.warehouse_transfers.insert_many([
        {"id": f"tr{i}_{t}", "code": f"TRF-{t}-{i}", "entity_id": KSC, "source_entity_id": KSC, "dest_entity_id": KSC, "source_warehouse_id": isi["wh"] if i == 0 else "wh_x",
         "dest_warehouse_id": "wh_y", "status": "draft", "items": [{"product_id": f"p_{t}" if i == 1 else "p_lain", "quantity": 1}], "created_at": f"2026-12-0{i + 1}T00:00:00+00:00"}
        for i in range(3)])
    await db.sales_orders.insert_many([
        {"id": f"smp{i}_{t}", "number": f"SMP-{t}-{i}", "order_type": "sample", "entity_id": KSC, "status": "draft", "customer_name": f"Toko {t} {i}",
         "items": [{"product_id": f"p_{t}" if i == 1 else "p_lain", "quantity": 1}], "created_at": f"2026-12-0{i + 1}T00:00:00+00:00"} for i in range(3)])

    async def cari(jalan, kolom, kata, kunci):
        r = await klien.get(f"/api/{jalan}", params={kolom: kata, "limit": 1}, headers=h)
        assert r.status_code == 200, r.text
        return [x[kunci] for x in r.json()], r.headers["X-Total-Count"]
    assert await cari("transfers", "q", f"TRF-{t}-0", "code") == ([f"TRF-{t}-0"], "1")
    assert await cari("transfers", "q", f"Gudang {t}", "code") == ([f"TRF-{t}-0"], "1")
    assert await cari("transfers", "q", f"lerak {t}", "code") == ([f"TRF-{t}-1"], "1")
    assert await cari("sample-orders", "cari", f"Toko {t} 0", "number") == ([f"SMP-{t}-0"], "1")
    assert await cari("sample-orders", "cari", f"lerak {t}", "number") == ([f"SMP-{t}-1"], "1")


async def test_pemilih_roll_mendahulukan_pt_dan_lokasi_pesanannya(klien, db, akun, sesi, isi):
    """Roll PT lain hanya usulan, jadi letaknya di bawah milik PT pesanannya; angkanya disebut terpisah."""
    t = isi["t"]
    p, dekat, jauh = f"p_pilih_{t}", f"wh_dekat_{t}", f"wh_jauh_{t}"
    await db.products.insert_one({"id": p, "sku": f"PLH-{t}", "name": "Kain Pilih", "base_unit": "yard", "status": "active", "created_at": now_iso()})
    await db.warehouses.insert_many([{"id": w, "name": w, "code": w.upper(), "city": "Bandung", "site_id": f"site_{w}", "status": "active", "created_at": now_iso()}
                                     for w in (dekat, jauh)])
    await db.inventory_rolls.insert_many([
        {"id": f"{x}_{t}", "roll_no": f"{x}-{t}", "product_id": p, "owner_entity_id": pt, "warehouse_id": wh, "status": "available", "lot": lot,
         "length_initial": 50.0, "length_remaining": 50.0, "unit": "yard", "active_movement": None, "created_at": now_iso()}
        for x, pt, wh, lot in (("lain1", "ent_kanda", jauh, "A1"), ("jauh", KSC, jauh, "A2"), ("dekat", KSC, dekat, "A3"), ("lain2", "ent_kanda", dekat, "A0"))])
    await db.inventory_balances.insert_many([{"id": f"bal_{w}_{pt}", "product_id": p, "warehouse_id": w, "owner_entity_id": pt, "available_qty": 50.0, "roll_count": 1}
                                             for w in (dekat, jauh) for pt in (KSC, "ent_kanda")])
    orang = await akun("sales")
    await db.users.update_one({"id": orang["id"]}, {"$set": {"location_site_ids": [f"site_{dekat}"]}})
    with larik_tapis():
        r = await klien.get("/api/inventory/rolls/available", params={"product_id": p, "entity_id": KSC, "all_entities": True, "limit": 3},
                            headers={**await sesi(orang), "X-Entity-Id": KSC})
    assert r.status_code == 200, r.text
    d = r.json()
    assert [x["roll_no"].split("-")[0] for x in d["items"]] == ["dekat", "jauh", "lain2"] and d["total"] == 4
    assert [x["is_cross_entity"] for x in d["items"]] == [False, False, True]
    assert (d["milik"]["roll"], d["milik"]["tersedia"], d["milik"]["jumlah"]) == (2, 100, {KSC: 2, "ent_kanda": 2})


@pytest.mark.parametrize("isi_,harap", [
    ({"last_heartbeat": None, "created_at": "2026-12-29T01:00:00+00:00"}, False),
    ({"last_heartbeat": "2026-12-29T01:00:00+00:00", "heartbeat_source": "simulated", "created_at": "2026-12-29T01:00:01+00:00"}, False),
    ({"last_heartbeat": "2026-12-29T03:00:00+00:00", "heartbeat_source": "simulated", "created_at": "2026-12-29T01:00:01+00:00"}, True),      # alatnya datang belakangan
    ({"last_heartbeat": "2026-12-29T01:00:00+00:00", "created_at": "2026-12-29T01:00:01+00:00"}, True),
    ({"heartbeat_source": "simulated", "v2_telemetry_at": "2026-12-29T01:00:00+00:00"}, True)])
def test_alat_gerbang_belum_dipasang_dibedakan_dari_mati(isi_, harap):
    from services.rfid_service import terpasang
    assert terpasang(isi_) is harap
