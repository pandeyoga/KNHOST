"""Titik mati pengiriman (UANG-06): roll keluar, surat jalan, jurnal, dan tagihan."""
import sys

from alur import *  # noqa: F403
from mati import tiap_titik

N = int(sys.argv[2]) if sys.argv[2:] else 1


def selisih_saldo(roll_ids):
    """Σ |stok fisik roll − saldo tersimpan| di gudang/produk roll-roll ini."""
    kunci = {(r["product_id"], r["warehouse_id"], r["owner_entity_id"]) for r in mdb.inventory_rolls.find({"id": {"$in": roll_ids}})}
    d = 0
    for p, w, o in kunci:
        q = {"product_id": p, "warehouse_id": w, "owner_entity_id": o}
        for st in (["available"], ["reserved", "committed", "picked", "packed"], ["in_transit_sales"]):
            n = sum(x["length_remaining"] for x in mdb.inventory_rolls.find({**q, "status": {"$in": st}}))
            d += {"available": n - ((mdb.inventory_balances.find_one(q) or {}).get("available_qty") or 0)}.get(st[0], 0)
    return round(d, 2)


def siap():
    so, rolls, t = siap_kirim(N)
    ids = [r["id"] for r in rolls]
    return {"so": so["id"], "rolls": ids, "tugas": t["id"], "gudang": t["warehouse_id"], "pjl": susun_truk(so["id"]), "selisih": selisih_saldo(ids)}


def lihat(c):
    so = mdb.sales_orders.find_one({"id": c["so"]})
    shp = list(mdb.shipments.find({"order_id": c["so"]}))
    t = mdb.wms_tasks.find_one({"id": c["tugas"]})
    je = list(mdb.journal_entries.find({"source_id": {"$in": [s["id"] for s in shp] + [c["so"]]}, "status": {"$ne": "void"}}))
    seimbang = all(abs(sum((x.get("debit") or 0) - (x.get("credit") or 0) for x in j["lines"])) < 0.01 for j in je)
    return {"so": so["status"], "sj": len(shp), "sj_gl": [s.get("gl_status") for s in shp], "tagih": [s.get("billing_status") for s in shp],
            "tugas": t["status"], "kunci": "saga_lock" in t, "terkirim": round((t.get("shipped_qty") or 0) / t["quantity"], 2),
            "roll": sorted(r["status"] for r in mdb.inventory_rolls.find({"id": {"$in": c["rolls"]}})),
            "mutasi": mdb.inventory_movements.count_documents({"source_document": c["so"], "movement_type": "outbound_ship"}),
            "je": sorted(j["source_type"] for j in je), "seimbang": seimbang,
            "saldo_geser": round(selisih_saldo(c["rolls"]) - c["selisih"], 2),
            "rencana": [(x.get("billing_status"), bool(x.get("lines"))) for x in mdb.payment_plans.find({"doc_id": c["so"]})]}


def pintu(c):
    return "POST", f"/outbound/so/{c['so']}/dispatch-batch", {"roll_ids": c["rolls"]}, {"params": {"warehouse_id": c["gudang"], "perjalanan_id": c["pjl"]}}


sys.exit(bool(tiap_titik("kirim", siap, pintu, lihat)))
