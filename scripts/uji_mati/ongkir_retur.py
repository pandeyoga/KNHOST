"""Titik mati ongkir retur (G4-B): server mati di tengah mengubah ongkir, memindahkannya ke PT lain, atau menolak returnya.

    ongkir_retur.py ubah|pindah|tolak [k,k,…]

Ongkir Rp 50.000 menjadi Rp 60.000 (ubah), menjadi Rp 60.000 di Kanda (pindah), atau dibatalkan karena returnya ditolak (tolak).
Utuh = beban bersihnya tepat, satu jurnal berlaku (tolak: tidak ada), returnya menunjuk jurnal itu, dan kas yang keluar persis satu per jurnal yang
berlaku, dari rekening kas kecil PT pembebannya (PP-15).
"""
import sys
import uuid

from alur import *  # noqa: F403
from mati import kini, tiap_titik

APA, ks = sys.argv[1], [int(x) for x in sys.argv[2].split(",")] if sys.argv[2:] else None
FIN = {"u": "finance"}
SO = mdb.sales_orders.find_one({"entity_id": "ent_ksc", "customer_id": {"$nin": [None, ""]}}, sort=[("created_at", -1)])


#: PT bisa punya beberapa rekening kas kecil, jadi rekeningnya dipilih.
REK = {pt: mdb.bank_accounts.find_one({"entity_id": pt, "cash_type": "kas_kecil", "is_active": True}, sort=[("id", 1)])["id"] for pt in ("ent_ksc", "ent_kanda")}


def isi(nominal, pt="ent_ksc"):
    return {"costs": [{"type": "customer_return", "mode": "third_party", "bearer": "company", "amount": nominal, "charged_entity_id": pt, "pay_account_id": REK[pt]}]}


def siap():
    """Retur gaya lama yang sudah disetujui dan belum dijemput, ongkirnya sudah dicatat Rp 50.000."""
    rid = "sr_mati_" + uuid.uuid4().hex[:10]
    mdb.sales_returns.insert_one({"id": rid, "number": f"RJ-MATI-{rid[-6:]}", "entity_id": "ent_ksc", "status": "approved", "order_id": SO["id"],
                                  "order_number": SO.get("number", ""), "customer_id": SO["customer_id"], "customer_name": SO.get("customer_name", ""),
                                  "items": [], "created_at": kini(), "updated_at": kini()})
    wajib(call("PUT", f"/sales-returns/{rid}/logistics", isi(50000), **FIN), "ongkir awal")
    return {"id": rid}


def pintu(c):
    if APA == "tolak":
        return "POST", f"/sales-returns/{c['id']}/reject", {"notes": "barang tidak jadi diretur"}, {"u": "admin"}
    return "PUT", f"/sales-returns/{c['id']}/logistics", isi(60000, "ent_kanda" if APA == "pindah" else "ent_ksc"), FIN


def lihat(c):
    je = list(mdb.journal_entries.find({"ref.return_id": c["id"], "status": {"$ne": "void"}}))
    dibalik = {(x.get("ref") or {}).get("reverses_entry_id") for x in je}
    beban = {}
    for x in je:
        beban[x["entity_id"]] = round(beban.get(x["entity_id"], 0) + sum(ln["debit"] - ln["credit"] for ln in x["lines"] if ln["account_code"][0] in "56"), 2)
    berlaku = [x["id"] for x in je if x["source_type"] == "return_logistics" and x["id"] not in dibalik]
    kas = {k["ref_id"]: (k["entity_id"], k["account_id"], k["amount"]) for k in mdb.cash_transactions.find(
        {"ref_type": "return_logistics", "ref_id": {"$in": [x["id"] for x in je]}, "status": {"$ne": "void"}})}
    harus = {x["id"]: (x["entity_id"], REK[x["entity_id"]], round(sum(ln["credit"] for ln in x["lines"]), 2)) for x in je if x["id"] in berlaku}
    d = mdb.sales_returns.find_one({"id": c["id"]})
    lc = d.get("logistics_costs") or {}
    return {"beban": {k: v for k, v in beban.items() if v}, "berlaku": len(berlaku), "kas": sorted(k[2] for k in kas.values()), "kas_cocok": kas == harus, "dibatalkan": bool(lc.get("dibatalkan")),
            "tertaut": bool(lc.get("dibatalkan")) or [x.get("journal_entry_id") for x in lc.get("costs") or []] == berlaku,
            "tanda": all(bool(x.get("reversed")) == (x["id"] in dibalik) for x in je if x["source_type"] == "return_logistics"),
            "status": d["status"], "terhenti": mdb.niat_transaksi.count_documents({"doc_id": c["id"], "gl_status": {"$in": ["pending", "failed"]}})}


sys.exit(bool(tiap_titik(f"ongkir_retur_{APA}", siap, pintu, lihat, ks)))
