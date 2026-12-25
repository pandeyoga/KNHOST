"""P2-B butir 7 — dua proses menghitung saldo barang yang baru di satu gudang: barisnya harus tetap satu (MongoDB asli).
Juga: baris dobel peninggalan versi lama disatukan oleh langkah saat aplikasi menyala.   python saldo_dobel.py"""
import asyncio
import os
import sys
import time
import uuid

from mati import mdb

ULANG = 20


def jalan(seg, n):
    """`n` proses terpisah, mulai bersamaan."""
    ps, mulai = [], time.time() + .6
    for _ in range(n):
        p = os.fork()
        if p == 0:
            async def kerja():
                from db import db
                from services.roll_service import rebuild_balance
                await db.inventory_balances.find_one({"id": "x"})
                time.sleep(max(0, mulai - time.time()))
                await rebuild_balance(*seg)
            try:
                asyncio.run(kerja())
            finally:
                os._exit(0)
        ps.append(p)
    for p in ps:
        os.waitpid(p, 0)


def segmen():
    t = uuid.uuid4().hex[:8]
    seg = (f"prd_{t}", f"wh_{t}", "ent_ksc")
    mdb.products.insert_one({"id": seg[0], "sku": t, "base_unit": "meter"})
    mdb.inventory_rolls.insert_one({"id": f"r_{t}", "product_id": seg[0], "warehouse_id": seg[1], "owner_entity_id": seg[2],
                                    "status": "available", "length_remaining": 50.0, "unit": "meter"})
    return seg


def baris(seg):
    return [(b["on_hand_qty"], b["available_qty"]) for b in mdb.inventory_balances.find({"product_id": seg[0]})]


salah = 0
for _ in range(ULANG):
    seg = segmen()
    jalan(seg, 2)
    salah += baris(seg) != [(50.0, 50.0)]
print("dua proses, barang baru: salah", salah, "dari", ULANG)

lama = segmen()
for i in (1, 2, 3):
    mdb.inventory_balances.insert_one({"id": f"bal_{uuid.uuid4().hex[:10]}", "product_id": lama[0], "warehouse_id": lama[1], "owner_entity_id": lama[2],
                                       "on_hand_qty": 40.0 + i, "available_qty": 40.0 + i, "rebuild_ticket": 5 * i, "rebuild_applied": 5 * i})
jalan(lama, 4)
print("tiga baris lama, empat proses:", baris(lama))
salah += baris(lama) != [(50.0, 50.0)]


async def menyala():
    from services.baris_saldo import satukan_saldo_dobel
    return await satukan_saldo_dobel()

lama = segmen()
for q in (50.0, 40.0):
    mdb.inventory_balances.insert_one({"id": f"bal_{uuid.uuid4().hex[:10]}", "product_id": lama[0], "warehouse_id": lama[1], "owner_entity_id": lama[2],
                                       "on_hand_qty": q, "available_qty": q})
print("aplikasi menyala: segmen disatukan", asyncio.run(menyala()), "| sesudahnya", baris(lama))
salah += baris(lama) != [(50.0, 50.0)]
print("LULUS" if not salah else "GAGAL")
sys.exit(bool(salah))
