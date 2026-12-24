"""G1-I putaran 2 (K2) — pendaftaran awal di PT mode adaptasi: mutasinya bertanda `adaptasi`, sama dengan opname.

Tiga kejadian dalam satu kelompok: roll baru 40 yd, roll lama 50 → 45 yd (dipakai ulang), roll lama 30 yd tidak terdaftar
ulang (dihapus). Nilai 40×20.000 − 5×20.000 − 30×20.000 = 100.000; PT biasa berjurnal, PT mode adaptasi tidak.
"""
from __future__ import annotations

import pytest

from core_utils import now_iso
from pembantu_bsk import gudang, produk, roll, uid

pytestmark = pytest.mark.anyio
KSC, KANDA = "ent_ksc", "ent_kanda"


@pytest.fixture(scope="module")
async def adaptasi_kanda(aplikasi):
    from services import config_resolver
    await config_resolver.set_value("inventory.mode_adaptasi", True, scope_type="entity", scope_id=KANDA,
                                    reason="uji G1-I mode adaptasi", actor="uji")


@pytest.mark.parametrize("ent", [KANDA, KSC])
async def test_P2_K2_mutasi_pendaftaran_awal_bertanda(db, adaptasi_kanda, monkeypatch, ent):
    from services import initial_registration_approve as ira
    pid, wid, sid = await produk(db, f"Kain Daftar {uid('x')[-4:]}"), await gudang(db, ent), uid("reg")
    lama, hilang = await roll(db, ent, length=50, product_id=pid), await roll(db, ent, length=30, product_id=pid)
    for r in (lama, hilang):
        await db.inventory_rolls.update_one({"id": r["id"]}, {"$set": {"bin_id": "bin_a", "bin_code": "A1"}})
        r["bin_id"] = "bin_a"
    sesi = {"id": sid, "number": sid, "name": sid, "warehouse_id": wid, "kind": "initial_registration",
            "status": "pending_approval", "created_at": now_iso(), "registration": {}}
    await db.cycle_count_sessions.insert_one(dict(sesi))
    baris = [{"id": uid("ln"), "session_id": sid, "status": "draft", "product_id": pid, "owner_entity_id": ent, "bin_id": "bin_a",
              "bin_code": "A1", "epc": uid("E"), "epc_display": "E", "lot": "", **x}
             for x in ({"qty": 40}, {"qty": 45, "reuse_roll": lama})]
    await db[ira.LINES].insert_many([{k: v for k, v in b.items() if k != "reuse_roll"} for b in baris])

    async def _tag(*a, **k):
        return {"ok": True, "tag_id": "tag_uji"}
    monkeypatch.setattr(ira, "link_tag", _tag)
    g = {"key": uid("g"), "sku": "SKU", "product_id": pid, "owner_entity_id": ent, "unit_cost": 20_000.0, "lines": baris,
         "old": [lama, hilang], "missing": [hilang]}
    h = await ira.apply_group(sesi, g, "uji", False)
    assert (h["status"], h["new_rolls"], h["reused_rolls"], h["written_off"], h["value"]) == ("applied", 1, 1, 1, 100_000.0), h
    m = {x["movement_type"]: x async for x in db.inventory_movements.find({"product_id": pid}, {"_id": 0})}
    assert {k: x["quantity"] for k, x in m.items()} == {
        "initial_registration": 40, "cycle_count_adjustment": -5, "cycle_count_write_off": -30}
    assert {k: bool(x.get("adaptasi")) for k, x in m.items()} == {k: ent == KANDA for k in m}
    n = await db.journal_entries.count_documents({"source_id": {"$regex": f"^{sid}"}})
    assert n == (0 if ent == KANDA else 1)
