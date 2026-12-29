"""P2-B butir 9 — angka "cukup atau tidak" sama dengan yang didapat saat pesanan disimpan. Roll yang sudah ditulis di draf perbaikan
tidak dibagikan ke pesanan, tetapi pratinjaunya dulu tetap menghitungnya: "stok cukup, bisa langsung direservasi", lalu simpannya
ditolak tanpa menyebut sebabnya."""
from __future__ import annotations

import pytest

from tests_mem.pembantu_kirim import barang, buat, buat_dunia

pytestmark = pytest.mark.anyio


@pytest.fixture
async def d(db, akun, sesi, kepala_admin):
    return await buat_dunia(db, akun, sesi, kepala_admin)


async def _kain(db, d, nama):
    from services.roll_service import rebuild_balance
    pid = await barang(db, d, nama, rol=(50, 40, 30))
    rolls = await db.inventory_rolls.find({"product_id": pid}, {"_id": 0}).sort("length_remaining", -1).to_list(9)
    await rebuild_balance(pid, rolls[0]["warehouse_id"], "ent_ksc")
    return pid, rolls


async def _draf(klien, d, *rolls):
    r = await klien.post("/api/repair-orders", headers=d["adm"], json={"kind": "perbaikan", "roll_ids": [x["id"] for x in rolls], "notes": "noda oli"})
    assert r.status_code == 200, r.text
    return r.json()


async def _pratinjau(klien, d, pid, qty):
    r = await klien.post("/api/sales-orders/preview-allocation", headers=d["adm"],
                         json={"items": [{"product_id": pid, "quantity": qty, "unit": "meter"}], "entity_id": "ent_ksc"})
    assert r.status_code == 200, r.text
    return r.json()["lines"][0]


async def test_pratinjau_sama_dengan_simpan_dan_menyebut_drafnya(klien, db, d):
    pid, rolls = await _kain(db, d, "Katun Noda")
    assert (await _pratinjau(klien, d, pid, 100))["own_available"] == 120
    ro = await _draf(klien, d, rolls[0])
    x = await _pratinjau(klien, d, pid, 100)
    assert (x["own_available"], x["breakdown"]["from_stock"], x["breakdown"]["backorder"]) == (70, 70, 30), x
    assert ro["number"] in x["explanation"], x
    r = await buat(klien, d, [(pid, 100)])
    assert r.status_code == 409 and "70" in r.text and ro["number"] in r.text, r.text
    x = await _pratinjau(klien, d, pid, 60)          # cukup tanpa roll itu: drafnya tidak perlu disebut
    assert x["primary_mode"] == "from_stock" and ro["number"] not in x["explanation"]
    r = await buat(klien, d, [(pid, 60)])
    assert r.status_code == 200, r.text


async def test_roll_bs_di_draf_tidak_dikurangkan_dua_kali(klien, db, d):
    pid, rolls = await _kain(db, d, "Katun BS Noda")
    await _draf(klien, d, rolls[0])
    await db.inventory_rolls.update_one({"id": rolls[0]["id"]}, {"$set": {"grade": "BS"}})
    assert (await _pratinjau(klien, d, pid, 100))["own_available"] == 70


async def test_layar_pesanan_yang_menunggu_memakai_angka_yang_sama(klien, db, d):
    """Isi ulang, verifikasi, pengingat "barang sudah ada", dan sumber dari PT lain: roll di draf perbaikan bukan stok yang siap."""
    from services import alert_ops_service, fulfillment_decision_service, internal_request_service, so_verify_service
    pid, rolls = await _kain(db, d, "Katun Tunggu")
    await _draf(klien, d, rolls[0])
    assert await alert_ops_service._available_qty(pid, "ent_ksc") == 70
    assert (await internal_request_service.availability(pid, "ent_ksc"))["own_available"] == 70
    assert (await fulfillment_decision_service._usable_stock_by_entity([pid], "ent_ksc"))[("ent_ksc", pid)] == 70
    v = await so_verify_service.order_preview({"entity_id": "ent_ksc", "items": [{"product_id": pid, "quantity": 100}]})
    b = next(v[k] for k in v if isinstance(v[k], list) and v[k] and "stock_ok" in v[k][0])[0]
    assert (b["available_qty"], b["stock_ok"]) == (70, False)
    from services.stock_figures import available_by_owner
    assert (await available_by_owner([pid]))[(pid, "ent_ksc")]["qty"] == 70     # STOK-1 — Tersedia satu arti: roll di draf perbaikan tidak bisa dipesan
