"""Titik mati realisasi permintaan pembelian menjadi PO (KB-11).   pr_po.py [k,k,…]"""
import sys

from alur import *  # noqa: F403
from mati import tiap_titik

ks = [int(x) for x in sys.argv[1].split(",")] if sys.argv[1:] else None
G = mdb.warehouses.find_one({"code": "WH-JKT"})["id"]


def siap():
    p = wajib(post("/purchase-requisitions", {"items": [{"product_id": mdb.products.find_one({"sku": SKU_PO})["id"], "quantity": 100, "unit": "yard",
                   "est_price": 14000, "qty_rolls": 2}], "warehouse_id": G, "entity_id": "ent_ksc", "reason": "uji titik mati",
                   "route_reason": "uji titik mati", "submit_now": True}), "PR")
    if p["status"] != "approved":
        wajib(post(f"/purchase-requisitions/{p['id']}/approve", {}), "setujui PR")
    return {"pr": p["id"]}


def lihat(c):
    p = mdb.purchase_requisitions.find_one({"id": c["pr"]})
    pos = list(mdb.purchase_orders.find({"pr_ids": c["pr"]}))
    ids = [x["id"] for x in pos]
    return {"pr": (p["status"], "saga_lock" in p, [(i.get("realized_qty"), [r["ref_id"] in ids for r in i.get("realizations") or []]) for i in p["items"]],
                   p.get("po_id") in ids),
            "po": [(x["status"], [i["quantity"] for i in x["items"]]) for x in pos],
            "tugas": mdb.wms_tasks.count_documents({"po_id": {"$in": ids}}),
            "kabar": mdb.notifications.count_documents({"ref": {"$in": [f"po_appr:{i}" for i in ids]}})}


SUP = mdb.suppliers.find_one({"name": PEMASOK})["id"]
sys.exit(bool(tiap_titik("PR ke PO", siap, lambda c: ("POST", "/purchase-requisitions/realize-many", {"pr_refs": [{"pr_id": c['pr']}], "supplier_id": SUP, "warehouse_id": G}, {}), lihat, ks)))
