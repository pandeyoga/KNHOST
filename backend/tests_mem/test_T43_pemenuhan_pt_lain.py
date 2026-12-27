"""T-43 lanjutan — pilihan "Ambil dari PT lain" di layar pemenuhan memakai rumus stok umum yang sama dengan papan stok dan Permintaan
Internal, juga untuk bagian yang bisa langsung berganti pemilik (gudang bersama): barang BS, gudang retur, dan yang disisihkan untuk toko
lain tidak ditawarkan. Baris Barang BS tetap memakai roll BS."""
from __future__ import annotations

import pytest

from core_utils import now_iso
from tests_mem.pembantu_kirim import barang, buat_dunia

pytestmark = pytest.mark.anyio
KSC, KANDA = "ent_ksc", "ent_kanda"


@pytest.fixture
async def d(db, akun, sesi, kepala_admin):
    return await buat_dunia(db, akun, sesi, kepala_admin)


async def _dunia(db, d, nama, **ubah):
    """PT Kanda: 50 bagus di gudang khususnya, dan satu roll 40 di gudang bersama yang keadaannya `ubah`."""
    from services.roll_service import rebuild_balance
    pid = await barang(db, d, nama, rol=(40,))
    r = await db.inventory_rolls.find_one({"product_id": pid}, {"_id": 0})
    bersama, khusus, retur = r["warehouse_id"], f"wh_khusus_{pid[-6:]}", f"wh_retur_{pid[-6:]}"
    dasar = {"active": True, "is_active": True, "zones": [], "created_at": now_iso()}
    await db.warehouses.insert_one({**dasar, "id": khusus, "code": khusus[-6:], "name": "Gudang Khusus", "roles": ["storage"], "sharing_mode": "dedicated", "entity_ids": [KANDA]})
    await db.warehouses.insert_one({**dasar, "id": retur, "code": retur[-6:], "name": "Gudang Retur", "roles": ["return"], "sharing_mode": "shared", "entity_ids": []})
    if ubah.pop("retur", False):
        ubah["warehouse_id"] = retur
    await db.inventory_rolls.update_one({"id": r["id"]}, {"$set": {"owner_entity_id": KANDA, **ubah}})
    await db.inventory_rolls.insert_one({**r, "id": r["id"] + "_b", "roll_no": r["roll_no"] + "B", "owner_entity_id": KANDA, "warehouse_id": khusus,
                                         "length_remaining": 50, "length_initial": 50})
    await db.inventory_balances.delete_many({"product_id": pid})
    for wh in (bersama, khusus, retur):
        await rebuild_balance(pid, wh, KANDA)
    from services import stock_figures
    getattr(stock_figures, "invalidate_warehouse_map", lambda: None)()
    return pid


def _pesanan(pid, **baris):
    return {"id": "so_uji_t43", "number": "SO-UJI", "entity_id": KSC, "customer_id": "cust_uji", "customer_name": "Toko", "items": [
        {"product_id": pid, "quantity": 30, "unit": "meter", **baris}]}


def _kurang(monkeypatch, pid):
    from services import fulfillment_decision_service as fds

    async def satu(_order):
        return [{"product_id": pid, "product_name": "Kain", "backorder_qty": 30.0, "unit": "meter", "order_id": "so_uji_t43"}]
    monkeypatch.setattr(fds, "shortages", satu)
    return fds


async def _baris(monkeypatch, pid, **baris):
    """(baris di tiga pilihan, baris di rencana) untuk PT Kanda."""
    from services import fulfillment_plan_service as fps
    fds, order = _kurang(monkeypatch, pid), _pesanan(pid, **baris)
    ops = (await fds.options(order))["options"]["interco"]
    kandidat = next(c for c in ops["candidates"] if c["entity_id"] == KANDA)
    rencana = next((o for o in (await fps.plan_options(order))["lines"][0]["other_entities"] if o["entity_id"] == KANDA), {})
    return ops["available"], kandidat["lines"][0], rencana


@pytest.mark.parametrize("keadaan", [{"grade": "BS"}, {"retur": True}, {"earmarked_for": {"type": "customer", "id": "cust_lain", "name": "Toko Lain"}}])
async def test_yang_tidak_bisa_dipesan_tidak_ditawarkan(db, d, monkeypatch, keadaan):
    pid = await _dunia(db, d, f"Katun {next(iter(keadaan))}", **keadaan)
    bisa, baris, rencana = await _baris(monkeypatch, pid)
    assert (bisa, baris["enough"], baris["available"], baris["usable_available"], baris["needs_move"]) == (False, False, 50, 0, 50), baris
    assert (rencana["available"], rencana["usable_available"], rencana["needs_move"]) == (50, 0, 50), rencana
    assert [r["id"][-2:] for r in rencana["rolls"]] == ["_b"], "daftar roll yang bisa dipilih ikut rumus yang sama"


async def test_stok_bagus_di_gudang_bersama_tetap_ditawarkan(db, d, monkeypatch):
    pid = await _dunia(db, d, "Katun Bagus")
    bisa, baris, rencana = await _baris(monkeypatch, pid)
    assert (bisa, baris["available"], baris["usable_available"], rencana["usable_available"]) == (True, 90, 40, 40), baris


async def test_baris_bs_tetap_memakai_roll_bs(db, d, monkeypatch):
    pid = await _dunia(db, d, "Katun Khusus BS", grade="BS")
    bisa, baris, rencana = await _baris(monkeypatch, pid, quality_class="bs")
    assert (bisa, baris["usable_available"], rencana["usable_available"]) == (True, 40, 40), baris
    assert [r["grade"] for r in rencana["rolls"]] == ["BS"]
