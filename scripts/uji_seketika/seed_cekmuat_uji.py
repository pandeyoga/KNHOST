"""Seed / bersihkan SO uji cek muat untuk C5 (DB dev lokal SAJA). Semua dokumen ber-id mengandung UJI_HH.

  python seed_cekmuat_uji.py seed   → SO-UJI-HH-01 (3 roll: 2 tag nyata di meja + 1 tag fiktif) + 1 roll asing milik SO lain
  python seed_cekmuat_uji.py clean  → hapus semua dokumen UJI_HH (+ sesi cek muat & penanda yang merujuk SO uji)
"""
import os
import sys
from datetime import datetime, timezone

from pymongo import MongoClient

DBN = os.environ.get("DB_NAME", "")
if DBN != "test_database":
    sys.exit(f"DB_NAME={DBN!r} bukan DB dev uji — ditolak.")
DB = MongoClient(os.environ.get("MONGO_URL", "mongodb://localhost:27017"))[DBN]
ENT = "ent_ksc"
WH = DB.warehouses.find_one({"code": "RCM-WOVEN"})["id"]
PROD = DB.products.find_one({"name": "LYFLEX ACTIVE BEIGE A"}) or DB.products.find_one({})
NOW = datetime.now(timezone.utc).isoformat()
SO, SO_X = "so_UJI_HH_01", "so_UJI_HH_LAIN"
REAL_A, REAL_B, FOREIGN = "E2806894000040168D43084E", "E2806894000050168D43084F", "E2806894000050174354A636"
FAKE = "E2806894000099990000FFFF"


def roll(i, epc, reserved_so, status):
    rid, tid = f"roll_UJI_HH_{i}", f"tag_UJI_HH_{i}"
    DB.rfid_tags.insert_one({"id": tid, "epc": epc, "roll_id": rid, "status": "active", "warehouse_id": WH, "owner_entity_id": ENT,
                             "product_id": PROD["id"], "product_name": PROD.get("name"), "sku": PROD.get("sku"),
                             "roll_no": f"RL-UJI-{i}", "created_at": NOW})
    DB.inventory_rolls.insert_one({
        "id": rid, "roll_no": f"RL-UJI-{i}", "product_id": PROD["id"], "warehouse_id": WH, "owner_entity_id": ENT,
        "status": status, "length_remaining": 25.5 + i, "length_initial": 25.5 + i, "unit": PROD.get("base_unit") or "meter",
        "grade": "A", "lot": "L-UJI", "rfid_tag_id": tid, "bin_id": None, "bin_code": f"W-UJI-{i}", "active_movement": None,
        "length_reserved": 0, "length_reservations": [], "created_at": NOW,
        "reserved_ref": {"type": "sales_order", "id": reserved_so} if reserved_so else None,
        "journey": {"stage": "tag_verified", "verified_tag_id": tid, "routing": "store", "updated_at": NOW}})


def seed():
    clean(quiet=True)
    for sid, no, cust in ((SO, "SO-UJI-HH-01", "Toko Uji Handheld"), (SO_X, "SO-UJI-HH-LAIN", "Pelanggan Lain (uji)")):
        DB.sales_orders.insert_one({"id": sid, "number": no, "status": "in_progress", "entity_id": ENT, "customer_name": cust,
                                    "delivery_date": NOW[:10], "created_at": NOW, "uji_handheld": True})
    roll(1, REAL_A, SO, "picked")
    roll(2, REAL_B, SO, "picked")
    roll(3, FAKE, SO, "picked")
    roll(4, FOREIGN, SO_X, "picked")
    DB.wms_tasks.insert_one({"id": "wms_UJI_HH_01", "flow_type": "outbound", "order_id": SO, "order_number": "SO-UJI-HH-01",
                             "warehouse_id": WH, "entity_id": ENT, "status": "packing", "product_name": PROD.get("name"),
                             "customer_name": "Toko Uji Handheld", "created_at": NOW})
    print("seed ok: SO-UJI-HH-01 di", WH)


def clean(quiet=False):
    n = {}
    n["sesi"] = DB.rfid_verify_sessions.delete_many({"order_id": {"$in": [SO, SO_X]}}).deleted_count
    n["penanda"] = DB.handheld_presence.delete_many({"doc_id": {"$regex": "^so_UJI_HH"}}).deleted_count
    n["permintaan"] = DB.handheld_requests.delete_many({"$or": [{"doc_id": {"$regex": "^so_UJI_HH"}},
                                                                 {"body.doc_id": {"$regex": "^so_UJI_HH"}}]}).deleted_count
    for c in ("sales_orders", "inventory_rolls", "rfid_tags", "wms_tasks"):
        n[c] = DB[c].delete_many({"id": {"$regex": "UJI_HH"}}).deleted_count
    if not quiet:
        print("bersih:", n)


{"seed": seed, "clean": clean}[sys.argv[1]]()
