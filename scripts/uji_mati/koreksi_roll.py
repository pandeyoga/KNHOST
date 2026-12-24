"""Titik mati ubah data roll: panjang, lot, dan rak (KB-15).   koreksi_roll.py qty|habis [k,k,…]"""
import sys

from alur import *  # noqa: F403
from mati import tiap_titik

ks = [int(x) for x in sys.argv[2].split(",")] if sys.argv[2:] else None
BARU = {"qty": 41.0, "habis": 0}[sys.argv[1]]
CONTOH = mdb.inventory_rolls.find_one({"status": "available", "owner_entity_id": "ent_ksc", "unit_cost": {"$gt": 0}, "active_movement": None,
                                       "bin_id": {"$nin": [None, ""]}})


def siap():
    i = f"roll_mati_{len(list(mdb.inventory_rolls.find({'id': {'$regex': '^roll_mati_'}}, {'_id': 1}))):04d}"
    r = {k: v for k, v in CONTOH.items() if k not in ("_id", "correction_op", "correction_seq", "rfid_tag_id", "reserved_ref")}
    mdb.inventory_rolls.insert_one({**r, "id": i, "roll_no": i.upper(), "length_initial": 50.0, "length_remaining": 50.0, "status": "available"})
    return {"roll": i}


def lihat(c):
    r = mdb.inventory_rolls.find_one({"id": c["roll"]})
    ks_ = [x["id"] for x in mdb.roll_corrections.find({"roll_id": c["roll"], "status": {"$ne": "failed"}})]
    return {"roll": (r["length_remaining"], r["status"], bool((r.get("correction_op") or {}).get("qty"))),
            "koreksi": sorted(x["status"] for x in mdb.roll_corrections.find({"id": {"$in": ks_}})),
            "mutasi": [m["quantity"] for m in mdb.inventory_movements.find({"roll_id": c["roll"]})],
            "je": [j["total_debit"] for j in mdb.journal_entries.find({"source_id": {"$in": ks_}, "status": {"$ne": "void"}})]}


def aksi(c):
    r = mdb.inventory_rolls.find_one({"id": c["roll"]})
    return ("POST", f"/inventory/rolls/{c['roll']}/correct", {"reason": "uji titik mati", "changes": {"qty": BARU}, "expected": {
        "length_remaining": 50.0, "lot": r.get("dye_lot") or r.get("lot"), "grade": r.get("grade"), "bin_id": r.get("bin_id")}}, {})


sys.exit(bool(tiap_titik("koreksi roll " + sys.argv[1], siap, aksi, lihat, ks)))
