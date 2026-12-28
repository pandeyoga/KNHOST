"""Titik mati kwitansi & pesanan (UANG-07, UANG-08).
    kwitansi.py terima|sisa|titipan|batal|pesanan [k,k,…]"""
import sys
import time

from alur import *  # noqa: F403
from mati import tiap_titik

ks = [int(x) for x in sys.argv[2].split(",")] if sys.argv[2:] else None
CUST, PT = "cust_c0209513ccff", "ent_ksc"
UBAH = {"terima": 0, "sisa": 1000, "titipan": 0}


def _saldo():
    c = mdb.customers.find_one({"id": CUST})
    return round(float(c.get("deposit_balance") or 0), 2), round(float((c.get("titipan_per_pt") or {}).get(PT, 0) or 0), 2)


def pesanan():
    r = roll_bebas(1)
    so = wajib(post("/sales-orders", badan_so(r)), "so")
    wajib(post(f"/sales-orders/{so['id']}/review-release", {}), "lepas ke gudang") if so.get("status") == "approved" else None
    return {"so": so["id"], "gt": round(float(so["grand_total"]), 2), "roll": r[0]["id"], "awal": _saldo(), "t": time.time_ns(), "je0": mdb.journal_entries.count_documents({})}


def titip():
    c = pesanan()
    wajib(post("/ar-receipts", {"customer_id": CUST, "entity_id": PT, "amount": 5000, "method": "transfer", "account_id": BANK[PT], "reference_no": f"T{c['t']}",
                                "jadikan_titipan": True, "allocations": []}), "titip")
    # titipan dari transfer belum terverifikasi masuk ember menunggu; uji butuh titipan siap
    c["awal"] = _saldo()
    return c


def dibayar():
    c = pesanan()
    c["rc"] = wajib(post("/ar-receipts", isi(c, 1000)), "bayar")["id"]
    return c


def isi(c, lebih=0, pakai=0):
    return {"customer_id": CUST, "entity_id": PT, "amount": round(c["gt"] + lebih - pakai, 2), "use_deposit_amount": pakai, "method": "transfer", "account_id": BANK[PT],
            "reference_no": f"R{c['t']}", "allocations": [{"order_id": c["so"], "amount": c["gt"]}]}


def lihat(c):
    so = mdb.sales_orders.find_one({"id": c["so"]})
    rc = list(mdb.ar_receipts.find({"allocations.order_id": c["so"]}))
    ids = [r["id"] for r in rc]
    kas = list(mdb.cash_transactions.find({"ref_type": "ar_receipt", "ref_id": {"$in": ids}}))
    je = list(mdb.journal_entries.find({"$or": [{"source_id": {"$in": ids + [k["id"] for k in kas]}}, {"reversal_of": {"$in": [k.get("journal_entry_id") for k in kas]}}]}))
    s = _saldo()
    return {"so": (so.get("payment_status"), round((so.get("paid_total") or 0) / c["gt"], 4), len(so.get("payments") or [])),
            "rencana": [(x.get("status"), round((x.get("paid_amount") or 0) / c["gt"], 4)) for p in mdb.payment_plans.find({"doc_id": c["so"]}) for x in p.get("lines") or []],
            "kwitansi": sorted((r["status"], r.get("effects_done"), r.get("gl_status"), r.get("void_gl_status"), "saga_lock" in r, (r.get("variance") or {}).get("decision_kind")) for r in rc),
            "kas": sorted((k["status"], round(k["amount"] / c["gt"], 2)) for k in kas), "je": sorted(j["source_type"] for j in je),
            "imbang": all(abs(j["total_debit"] - j["total_credit"]) < 0.01 for j in je), "titipan": [round(a - b, 2) for a, b in zip(s, c["awal"])]}


if sys.argv[1] == "pesanan":
    def siap():
        r = roll_bebas(2)
        return {"r": [x["id"] for x in r], "b": badan_so(r), "pj": sorted(round(x["length_remaining"], 2) for x in r)}

    def lihat_so(c):
        rs = list(mdb.inventory_rolls.find({"id": {"$in": c["r"]}}))
        ref = {(r.get("reserved_ref") or {}).get("id") for r in rs} - {None}
        semua = mdb.sales_orders.count_documents({"allocations.roll_ids": {"$in": c["r"]}}) if False else len(ref)
        yatim = [i for i in ref if not mdb.sales_orders.find_one({"id": i})]
        return {"roll": sorted(r["status"] for r in rs), "pj": sorted(round(r["length_remaining"], 2) for r in rs) == c["pj"], "pesanan": semua, "yatim": len(yatim),
                "so": sorted(o["status"] for o in mdb.sales_orders.find({"id": {"$in": list(ref)}}))}

    b = tiap_titik("pesanan", siap, lambda c: ("POST", "/sales-orders", c["b"], {}), lihat_so, ks)
elif sys.argv[1] == "batal":
    b = tiap_titik("batal kwitansi", dibayar, lambda c: ("POST", f"/ar-receipts/{c['rc']}/void", {"reason": "uji titik mati"}, {}), lihat, ks)
elif sys.argv[1] == "titipan":
    b = tiap_titik("kwitansi pakai titipan", titip, lambda c: ("POST", "/ar-receipts", isi(c, 0, 1000), {"key": f"k{c['t']}"}), lihat, ks)
else:
    b = tiap_titik("kwitansi", pesanan, lambda c: ("POST", "/ar-receipts", isi(c, UBAH[sys.argv[1]]), {"key": f"k{c['t']}"}), lihat, ks)
sys.exit(bool(b))
