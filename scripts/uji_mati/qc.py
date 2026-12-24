"""Titik mati keputusan QC penerimaan (KB-12): terima sebagian, sisanya ditolak (retur pemasok | rusak).
Pakai: qc.py retur|rusak [k,k,…]"""
import sys

from alur import *  # noqa: F403
from mati import tiap_titik

ks = [int(x) for x in sys.argv[2].split(",")] if sys.argv[2:] else None
RETUR = sys.argv[1] == "retur"


def siap():
    po = buat_po()
    t = pindai_terima(po, 100)
    wajib(post(f"/inbound/tasks/{t}/complete", {"rolls": [{"length": 60.0, "dye_lot": "D1", "grade": "A"},
                                                         {"length": 40.0, "dye_lot": "D1", "grade": "A"}]}), "terima")
    mdb.inspections.update_many({"task_id": t}, {"$set": {"status": "cancelled"}})
    mdb.wms_tasks.update_one({"id": t}, {"$set": {"qc_plan": {"mode": "none"}}})
    return {"t": t, "po": po["id"]}


def lihat(c):
    t = mdb.wms_tasks.find_one({"id": c["t"]})
    asal = [r["id"] for r in mdb.inventory_rolls.find({"grn_task_id": c["t"]})]
    rs = list(mdb.inventory_rolls.find({"$or": [{"id": {"$in": asal}}, {"parent_roll_id": {"$in": asal}}]}))
    rb = list(mdb.purchase_returns.find({"po_id": c["po"]}))
    seg = {(r["product_id"], r["warehouse_id"], r["owner_entity_id"]) for r in rs}
    timpang = 0
    for p, w, e in seg:
        b = mdb.inventory_balances.find_one({"product_id": p, "warehouse_id": w, "owner_entity_id": e}) or {}
        ada = sum(r["length_remaining"] for r in mdb.inventory_rolls.find({"product_id": p, "warehouse_id": w, "owner_entity_id": e,
                                                                         "status": "available"}))
        timpang += abs((b.get("available") or 0) + (b.get("reserved") or 0) - ada) > 0.05
    return {"tugas": (t["status"], t.get("qc_status"), t.get("qc_accept_qty"), t.get("qc_reject_qty"), "saga_lock" in t,
                      len(t.get("qc_decisions") or [])),
            "roll": sorted((r["status"], r["length_remaining"], r.get("grade"), len(r.get("grade_history") or []),
                            bool(r.get("belah_tertunda"))) for r in rs),
            "mutasi": sorted((m["movement_type"], round(m["quantity"], 2)) for m in mdb.inventory_movements.find(
                {"roll_id": {"$in": [r["id"] for r in rs]}, "movement_type": {"$regex": "^qc_"}})),
            "retur": [(r["status"], r["grand_total"], (r.get("remedy") or {}).get("choice")) for r in rb], "timpang": timpang}


def aksi(c):
    return ("POST", f"/inbound/tasks/{c['t']}/qc-decision",
            {"accept_qty": 70, "reject_qty": 30, "reject_disposition": "return" if RETUR else "damaged",
             "reason": "kain sobek di tepi", "accept_grade": "B", "return_remedy": "bill_cut",
             "return_remedy_reason": "potong tagihan saja"}, {})


sys.exit(bool(tiap_titik("keputusan QC " + sys.argv[1], siap, aksi, lihat, ks)))
