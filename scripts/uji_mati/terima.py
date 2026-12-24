"""Titik mati penerimaan (UANG-05, KB-04): selesaikan tugas terima dan tutup kedatangan."""
import sys

from alur import *  # noqa: F403
from mati import tiap_titik

ks = [int(x) for x in sys.argv[2].split(",")] if sys.argv[2:] else None


def lihat(c):
    po = mdb.purchase_orders.find_one({"id": c["po"]})
    ts = list(mdb.wms_tasks.find({"po_id": c["po"], "flow_type": "inbound"}))
    ids = [t["id"] for t in ts]
    rs = list(mdb.inventory_rolls.find({"grn_task_id": {"$in": ids}}))
    g = mdb.goods_receipts.find_one({"id": c.get("grn")}) or {}
    lot = list(mdb.inventory_lots.find({"id": {"$in": [r.get("lot_id") for r in rs]}}))
    return {"po": (po["status"], [(i.get("received_qty"), i.get("received_rolls")) for i in po["items"]]), "selisih": len(po.get("receipt_variances") or []),
            "tugas": sorted((t["status"], t.get("qty_rolls"), (t.get("gl_posting") or {}).get("status"), "saga_lock" in t) for t in ts),
            "jejak": sorted(len(t.get("status_history") or []) for t in ts),
            "roll": sorted((r["status"], r["length_remaining"], bool(r.get("lot_id"))) for r in rs), "nomor_unik": len({r["roll_no"] for r in rs}) == len(rs),
            "mutasi": mdb.inventory_movements.count_documents({"roll_id": {"$in": [r["id"] for r in rs]}, "movement_type": "inbound_receiving"}),
            "lot": sorted(round(sum((x.get("qty_by_status") or {}).values()), 2) if x.get("qty_by_status") else (x.get("total_qty") or 0) for x in lot),
            "je": sorted(j["total_debit"] for j in mdb.journal_entries.find({"source_id": {"$in": ids}})),
            "spk": mdb.inspections.count_documents({"task_id": {"$in": ids}}) + mdb.inspection_orders.count_documents({"task_id": {"$in": ids}}),
            "grn": (g.get("status"), "saga_lock" in g, [(x.get("posted") or {}).get("status") for x in g.get("lines") or []])}


def siap_langsung():
    po = buat_po()
    return {"po": po["id"], "t": pindai_terima(po, 100)}


def siap_grn():
    po = buat_po()
    i = kedatangan(po)
    return {"po": po["id"], "grn": i, "v": mdb.goods_receipts.find_one({"id": i})["version"]}


if sys.argv[1] == "langsung":
    b = tiap_titik("terima langsung", siap_langsung, lambda c: ("POST", f"/inbound/tasks/{c['t']}/complete", {"dye_lot": "UM", "grade": "A"}, {}), lihat, ks)
elif sys.argv[1] == "rinci":
    R = [{"length": 60.0, "dye_lot": "D1", "grade": "A"}, {"length": 40.0, "dye_lot": "D2", "grade": "B"}]
    b = tiap_titik("terima dua roll", siap_langsung, lambda c: ("POST", f"/inbound/tasks/{c['t']}/complete", {"rolls": R}, {}), lihat, ks)
else:
    b = tiap_titik("tutup kedatangan", siap_grn, lambda c: ("POST", f"/goods-receipts/{c['grn']}/close", {"expected_version": c["v"]}, {}), lihat, ks)
sys.exit(bool(b))
