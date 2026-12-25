"""P1-B S-10 — roll yang sudah ditulis di draf perbaikan bertanda di setiap pemilih roll dan tidak disarankan sendiri untuk sample.
Rollnya tetap Tersedia sampai perbaikannya dikirim (aturan lama), jadi orang masih boleh memilihnya dengan sadar."""
from __future__ import annotations

import pytest

from tests_mem.pembantu_kirim import barang, buat, buat_dunia


@pytest.fixture
async def d(db, akun, sesi, kepala_admin):
    return await buat_dunia(db, akun, sesi, kepala_admin)


async def roll(db, pid):
    return await db.inventory_rolls.find({"product_id": pid}, {"_id": 0}).sort("roll_no", 1).to_list(20)


async def draf(klien, d, *rolls, batal=False):
    r = await klien.post("/api/repair-orders", headers=d["adm"], json={"kind": "perbaikan", "roll_ids": [x["id"] for x in rolls], "notes": "noda oli"})
    assert r.status_code == 200, r.text
    if batal:
        x = await klien.post(f"/api/repair-orders/{r.json()['id']}/cancel", headers=d["adm"], json={"reason": "salah pilih roll"})
        assert x.status_code == 200, x.text
    return r.json()


async def test_pemilih_roll_pesanan_menandai_roll_di_draf_perbaikan(klien, db, d):
    pid = await barang(db, d, "Katun Noda", rol=(50, 40, 30))
    a, b, c = await roll(db, pid)
    ro = await draf(klien, d, a)
    await draf(klien, d, b, batal=True)                    # drafnya batal: tidak bertanda lagi
    r = await klien.get("/api/inventory/rolls/available", headers=d["adm"], params={"product_id": pid, "entity_id": "ent_ksc"})
    tanda = {x["id"]: x.get("di_perbaikan") for x in r.json()["items"]}
    assert tanda == {a["id"]: {"number": ro["number"]}, b["id"]: None, c["id"]: None}
    assert r.json()["total"] == 3                          # tetap boleh dipilih orang sampai dikirim
    r = await klien.post("/api/sales-orders/preview-roll-reconcile", headers=d["adm"], json={"items": [{"product_id": pid, "quantity": 120}], "entity_id": "ent_ksc"})
    isi = {x["roll_id"]: x.get("di_perbaikan") for o in r.json()[0]["options"].values() for x in o["snapshot"]}
    assert isi.get(a["id"], {"number": ro["number"]}) == {"number": ro["number"]} and not isi.get(c["id"])


async def test_ganti_roll_dan_pemenuhan_menandai_roll_di_draf_perbaikan(klien, db, d):
    pid = await barang(db, d, "Katun Ganti", rol=(50, 40, 30))
    so = (await buat(klien, d, [(pid, 40)])).json()
    bebas = [x for x in await roll(db, pid) if x["status"] == "available" and not x.get("length_reserved")]
    ro = await draf(klien, d, bebas[0])
    r = await klien.get(f"/api/sales-orders/{so['id']}/items/{pid}/roll-candidates", headers=d["adm"])
    assert {x["id"]: (x["di_perbaikan"] or {}).get("number") for x in r.json()["items"]}[bebas[0]["id"]] == ro["number"]
    from services.fulfillment_plan_service import _rolls_for
    assert {x["id"]: (x["di_perbaikan"] or {}).get("number") for x in await _rolls_for(pid, "ent_ksc")}[bebas[0]["id"]] == ro["number"]


async def test_nomor_perbaikan_pt_lain_tidak_disebut(klien, db, d):
    from services.repair_order_service import tandai_draf
    pid = await barang(db, d, "Katun PT", rol=(50,))
    a, = await roll(db, pid)
    ro = await draf(klien, d, a)
    baris = [{"id": a["id"], "owner_entity_id": "ent_ksc"}]
    assert (await tandai_draf(baris, terlihat=["ent_kanda"]))[0]["di_perbaikan"] == {"number": ""}
    assert (await tandai_draf(baris, terlihat=["ent_ksc"]))[0]["di_perbaikan"] == {"number": ro["number"]}


async def test_saran_roll_sample_melewati_draf_perbaikan(klien, db, d):
    from services.sample_sale_service import annotate_sample_line, suggest_roll
    pid = await barang(db, d, "Katun Sample", rol=(50, 40))
    await db.inventory_rolls.update_many({"product_id": pid}, {"$set": {"created_at": "2026-01-02"}})
    a, b = await roll(db, pid)
    await db.inventory_rolls.update_one({"id": a["id"]}, {"$set": {"created_at": "2026-01-01"}})
    assert (await suggest_roll(pid, 2, ["ent_ksc"]))["id"] == a["id"]          # tertua dulu
    await draf(klien, d, a)
    assert (await suggest_roll(pid, 2, ["ent_ksc"]))["id"] == b["id"]
    await draf(klien, d, b)
    assert await suggest_roll(pid, 2, ["ent_ksc"]) is None
    # PT lain punya kain yang sama: pesanannya tidak dialihkan ke pembelian antar-PT, karena kain sendiri masih ada
    await db.warehouses.update_one({"id": d["wid"]}, {"$set": {"kind": "gudang"}})
    c = {**b, "id": "roll_lain_" + b["id"], "roll_no": "R-LAIN", "owner_entity_id": "ent_kanda"}
    c.pop("_id", None)
    await db.inventory_rolls.insert_one(dict(c))
    item = {"product_id": pid, "base_quantity": 2, "sample_kind": "standard", "cut_warehouse_id": d["wid"]}
    await annotate_sample_line(item, "ent_ksc")
    assert item["sample_cut_status"] == "requested" and not item["suggested_roll_id"]
