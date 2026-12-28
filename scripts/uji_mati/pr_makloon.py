"""Titik mati realisasi baris permintaan pembelian menjadi order makloon (KB-11), dan batalnya order itu.
    pr_makloon.py [batal] [k,k,…]"""
import sys
import time

from alur import *  # noqa: F403
from mati import tiap_titik

BATAL = "batal" in sys.argv[1:]
arg = [x for x in sys.argv[1:] if x != "batal"]
ks = [int(x) for x in arg[0].split(",")] if arg else None
PT = "ent_47fee513bc4b"


def _id(koleksi, **q):
    return mdb[koleksi].find_one(q)["id"]


BENANG, KAIN, GD = _id("products", sku="DMO-YRN-KNT-30S"), _id("products", sku="DMO-GRY-KNT-001"), _id("warehouses", code="RCM-KNITTING")
ORDER = {"route_reason": "uji titik mati", "mode": "process_only", "material_product_id": BENANG, "material_qty": 25, "material_unit": "kg",
         "from_warehouse_id": GD, "target_warehouse_id": GD, "entity_id": PT, "manual_material_reason": "uji", "notes": "uji",
         "steps": [{"process_type": "rajut", "stage_code": "rajut", "makloon_id": _id("makloons", name="PT Rajut Cigondewah"),
                    "input_product_id": BENANG, "output_product_id": KAIN, "input_qty": 25, "tariff_basis": "kg", "tariff_rate": 5000}]}


def siap():
    """Stok bebas benangnya tepat tiga roll (10, 10, 12): cadangan 24,99 kg mengunci dua utuh dan sebagian yang ketiga."""
    mdb.inventory_rolls.update_many({"product_id": BENANG, "status": "available"}, {"$set": {"warehouse_id": "disisihkan_uji"}})
    for i, n in enumerate((10, 10, 12)):
        wajib(post("/inventory/initial-stock", {"product_id": BENANG, "warehouse_id": GD, "owner_entity_id": PT, "lot": f"UJ{i}-{time.time_ns()}",
                                                "quantity": n, "unit": "kg"}, ent=PT), "stok awal")
    isi_harga([BENANG], "kg", 40000, PT)   # noqa: F405 — stok awal tidak lagi memuat harga
    p = wajib(post("/purchase-requisitions", {"items": [{"product_id": KAIN, "quantity": 24, "unit": "kg", "est_price": 45000, "qty_rolls": 1,
                   "fulfillment_mode": "makloon"}], "warehouse_id": GD, "entity_id": PT, "reason": "uji titik mati",
                   "route_reason": "uji titik mati", "submit_now": True}, ent=PT), "PR")
    if p["status"] != "approved":
        wajib(post(f"/purchase-requisitions/{p['id']}/approve", {}, ent=PT), "setujui PR")
    c = {"pr": p["id"]}
    if BATAL:
        wajib(post(*_buat(c)[1:3], ent=PT), "realisasi")
        c["mko"] = _id("makloon_orders", pr_id=c["pr"])
    return c


def _buat(c):
    return "POST", f"/purchase-requisitions/{c['pr']}/realize-makloon", {"line_no": 1, "payload": ORDER}, {"ent": PT}


def _batal(c):
    return "POST", f"/makloon-orders/{c['mko']}/cancel", {"reason": "uji titik mati"}, {"ent": PT}


def lihat(c):
    p = mdb.purchase_requisitions.find_one({"id": c["pr"]})
    os_ = list(mdb.makloon_orders.find({"pr_id": c["pr"]}))
    ids = [x["id"] for x in os_]
    return {"pr": (p["status"], "saga_lock" in p, [(i.get("realized_qty") or 0, [(r["ref_id"] in ids, bool(r.get("voided"))) for r in i.get("realizations") or []]) for i in p["items"]]),
            "order": [(o["status"], "saga_lock" in o, o["material_qty"], [s["status"] for s in o["steps"]]) for o in os_],
            "cadangan": sorted((r["status"], r.get("qty"), r.get("locked_qty")) for r in mdb.material_reservations.find({"ref_id": {"$in": ids}})),
            "kunci": sorted((round(s["qty"], 2), s["status"]) for r in mdb.inventory_rolls.find({"length_reservations.ref.mko_id": {"$in": ids}})
                            for s in r["length_reservations"] if s["ref"].get("mko_id") in ids),
            "kejadian": mdb.doc_events.count_documents({"doc_id": {"$in": ids}})}


sys.exit(bool(tiap_titik("batal order makloon asal PR" if BATAL else "PR ke makloon", siap, _batal if BATAL else _buat, lihat, ks)))
