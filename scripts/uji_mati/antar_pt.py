"""Titik mati antar-PT (KB-05, KB-09; P1-A: roll retur ditahan sejak disetujui, diganti, atau returnya dibatalkan).
    antar_pt.py konfirmasi|batal|lunas|gudang|retur|refund|retur_tugas|retur_ganti|retur_batal|retur_tolak [k,k,…]"""
import re
import sys

from alur import *  # noqa: F403
from mati import tiap_titik

JUAL, BELI, HARGA = "ent_47fee513bc4b", "ent_ksc", 20000


def ict(pair, coll="interco_transactions", kunci="pair_id"):
    return {d["role"]: d for d in mdb[coll].find({kunci: pair}, {"_id": 0})}


GUDANG = "wh_4a0b87e97240"
BERHARGA = False   # hanya barang yang juga dijual PT pembeli (balapan_retur: rollnya diperebutkan pesanan penjualan)


def rolls(n):
    """n roll satu produk milik penjual, panjang ≥ 20."""
    dijual = {"product_id": {"$in": mdb.entity_prices.distinct("product_id", {"entity_id": BELI})}} if BERHARGA else {}
    for g in mdb.inventory_rolls.aggregate([
            {"$match": {**dijual, "owner_entity_id": JUAL, "status": "available", "stage": "finished", "grade": "A", "warehouse_id": GUDANG,
                        "length_remaining": {"$gte": 20}, "length_reserved": {"$in": [None, 0]}, "reserved_ref": None}},
            {"$group": {"_id": "$product_id", "r": {"$push": {"id": "$id", "q": "$length_remaining"}}, "n": {"$sum": 1}}},
            {"$match": {"n": {"$gte": n}}}, {"$sample": {"size": 1}}]):
        return g["_id"], round(sum(x["q"] for x in sorted(g["r"], key=lambda x: x["q"])[:n]), 2)
    raise RuntimeError("roll penjual habis")


def transaksi(n=1, submit=True, qty=None):
    pid, q = rolls(n)
    j = wajib(post("/interco/transactions", {"seller_entity_id": JUAL, "buyer_entity_id": BELI, "items": [{"product_id": pid, "quantity": qty or q, "unit_price": HARGA}],
                                             "submit_now": submit, "override_reason": "uji titik mati harga"}, ent=JUAL), "transaksi")
    p = j.get("pair_id") or j["seller"]["pair_id"]
    return {"p": p, "s": ict(p)["seller"]["id"], "gt": ict(p)["seller"]["grand_total"], "n": n}


SETUJU = {"approved_by": "u", "rule_exception_reason": "uji titik mati"}


def bertugas(n=1, qty=None):
    c = transaksi(n, qty=qty)
    wajib(post(f"/interco/transactions/{c['s']}/warehouse-task", {}, ent=JUAL), "tugas")
    c["t"] = mdb.warehouse_transfers.find_one({"interco_pair_id": c["p"], "status": "waiting_approval"})["id"]
    c["hpp"] = round(sum(r["length_remaining"] * (r.get("unit_cost") or r.get("base_unit_cost") or 0) for r in mdb.inventory_rolls.find({"reserved_ref.id": c["t"]})), 2)
    return c


def diterima():
    c = bertugas()
    wajib(post(f"/transfers/{c['t']}/approve", SETUJU, ent=JUAL), "acc gudang")
    return c


def diretur(setuju=False):
    c = diterima()
    if setuju:
        wajib(lunasi(c), "lunas")
    it = ict(c["p"])["seller"]["items"][0]
    z = wajib(post("/interco/returns", {"interco_id": c["s"], "items": [{"product_id": it["product_id"], "quantity": it["quantity"], "roll_ids": []}],
                                        "reason": "uji titik mati retur"}, ent=BELI), "retur")
    c.update(rp=z["return_pair_id"], r=z["returner"]["id"])
    if setuju:
        wajib(post(f"/interco/returns/{c['r']}/approve", {}, u="manager", ent=JUAL), "setujui retur")
    return c


def diretur_pilih(setuju=True, tugas=False):
    """Dua roll dibeli. Yang panjang diretur sepanjang yang pendek (jadi dipotong saat ditahan), dan yang pendek bisa menggantikannya
    utuh. Bentuk akhirnya sama di tiap percobaan, berapa pun panjang rollnya."""
    c = bertugas(2)
    wajib(post(f"/transfers/{c['t']}/approve", SETUJU, ent=JUAL), "acc gudang")
    a, *_, b = sorted(mdb.inventory_rolls.find({"acquired.ref_id": c["t"]}), key=lambda r: r["length_remaining"])
    if b["length_remaining"] - a["length_remaining"] < 0.5:
        return diretur_pilih(setuju, tugas)
    c.update(barang=a["product_id"], lama=b["id"], baru=a["id"], qty=round(a["length_remaining"], 2))
    z = wajib(post("/interco/returns", {"interco_id": c["s"], "items": [{"product_id": c["barang"], "quantity": c["qty"], "roll_ids": [c["lama"]]}],
                                        "reason": "uji titik mati retur"}, ent=BELI), "retur")
    c.update(rp=z["return_pair_id"], r=z["returner"]["id"], gr=z["returner"]["grand_total"])
    if setuju:
        wajib(post(f"/interco/returns/{c['r']}/approve", {}, u="manager", ent=JUAL), "setujui retur")
    if tugas:
        c["tr"] = wajib(post(f"/interco/returns/{c['r']}/warehouse-task", {}, ent=BELI), "tugas retur")["id"]
    return c


def isi_lunas(c):
    return {"payer_entity_id": BELI, "payee_entity_id": JUAL, "transactions": [{"interco_id": c["s"]}], "method": "transfer"}


def lunasi(c):
    return post("/interco/settlements", isi_lunas(c), ent=BELI, key="ln" + c["s"])


def lihat(c):
    d = ict(c["p"])
    st = list(mdb.interco_settlements.find({"applied.interco_id": c["s"]}))
    kas = list(mdb.cash_transactions.find({"ref_id": {"$in": [x["id"] for x in st]}}))
    pola = "|".join(re.escape(x) for x in [c["p"], c.get("rp") or c["p"]] + [x["id"] for x in st + kas])
    je = list(mdb.journal_entries.find({"source_id": {"$regex": pola}, "status": {"$ne": "void"}}))
    g = c["gt"]
    gr = c.get("gr") or g   # nilai returnya, bila hanya sebagian barang yang diretur
    out = {"dok": [(x["status"], x.get("gl_status"), x.get("gl_status_cancel"), round(x["grand_total"] / g, 3), round((x.get("settled_amount") or 0) / g, 3),
                    round((x.get("returned_amount") or 0) / gr, 3), "saga_lock" in x) for x in (d["seller"], d["buyer"])],
           "lunas": sorted((x.get("kind") or "", x["status"], x.get("gl_status_payer"), x.get("gl_status_payee")) for x in st),
           "kas": sorted((k["direction"], round(k["amount"] / g, 3), k["status"]) for k in kas),
           "je": sorted((j["entity_id"][-4:], j["source_type"], "hpp" if abs(j["total_debit"] - c.get("hpp", -1)) < 1 else str(round(j["total_debit"] / (
               gr if j["source_type"] == "interco_return" else g), 2))) for j in je)}
    if c.get("t"):
        w = mdb.warehouse_transfers.find_one({"id": c["t"]})
        rl = list(mdb.inventory_rolls.find({"$or": [{"reserved_ref.id": c["t"]}, {"acquired.ref_id": c["t"]}]}))
        ids = [r["id"] for r in rl]
        out["tugas"] = (w["status"], "saga_lock" in w)
        out["roll"] = sorted({(r["owner_entity_id"][-4:], r["status"], r.get("unit_cost") == HARGA, bool((r.get("cost_basis") or {}).get("interco_pair_id"))) for r in rl})   # banyak rollnya beda tiap contoh
        mv = list(mdb.inventory_movements.find({"roll_id": {"$in": ids}, "movement_type": {"$regex": "ownership"}}))
        n = sorted((m["roll_id"], m["movement_type"], round(m["quantity"], 2)) for m in mv)
        out["mutasi"] = "tiap roll satu keluar satu masuk" if n == sorted(
            (r["id"], f"ownership_transfer_{a}", round(t * r["length_remaining"], 2)) for r in rl for a, t in (("in", 1), ("out", -1))) \
            else len(n) and "separuh"
    if c.get("rp"):
        r = ict(c["rp"], "interco_returns", "return_pair_id")
        out["retur"] = [(x["status"], x.get("gl_status"), x.get("gl_status_batal"), x.get("warehouse_transfer_status") or "", "saga_lock" in x)
                        for x in (r["returner"], r["receiver"])]
        tahan = r["returner"].get("tahanan_transfer_id") or "-"
        ditahan = list(mdb.inventory_rolls.find({"reserved_ref.id": tahan, "status": "reserved"}))
        out["ditahan"] = (r["receiver"].get("tahanan_transfer_id") or "-") == tahan and round(sum(x["length_remaining"] for x in ditahan), 2) == round(
            sum(i["quantity"] for i in r["returner"]["items"]), 2)
        out["tugas_retur"] = sorted((x["status"], "saga_lock" in x) for x in mdb.warehouse_transfers.find({"interco_return_pair_id": c["rp"]}))
    if c.get("lama"):   # roll yang dipilih, dan yang tersisa tertahan padahal bukan milik retur ini lagi
        out["roll_retur"] = [(x["status"], (x.get("reserved_ref") or {}).get("id") == tahan, x["owner_entity_id"][-4:])
                             for x in (mdb.inventory_rolls.find_one({"id": c[k]}) for k in ("lama", "baru"))]
        out.pop("mutasi", None)   # potongannya lahir tanpa mutasi pindah pemilik
        out["nyangkut"] = mdb.inventory_rolls.count_documents({"product_id": c["barang"], "acquired.ref_id": c["t"], "status": "reserved",
                                                               "reserved_ref.id": {"$ne": tahan}})
    return out


A = {
    "konfirmasi": (lambda: transaksi(submit=False, qty=10), lambda c: ("POST", f"/interco/transactions/{c['s']}/confirm", {}, {"ent": JUAL})),
    "batal": (lambda: transaksi(qty=10), lambda c: ("POST", f"/interco/transactions/{c['s']}/cancel", {"note": "uji batal mati"}, {"ent": JUAL})),
    "lunas": (lambda: transaksi(qty=10), lambda c: ("POST", "/interco/settlements", isi_lunas(c), {"ent": BELI, "key": "ln" + c["s"]})),
    "gudang": (lambda: bertugas(3), lambda c: ("POST", f"/transfers/{c['t']}/approve", SETUJU, {"ent": JUAL})),
    "retur": (diretur, lambda c: ("POST", f"/interco/returns/{c['r']}/approve", {}, {"ent": JUAL, "u": "manager"})),
    "refund": (lambda: diretur(True), lambda c: ("POST", "/interco/refunds", {"payer_entity_id": JUAL, "payee_entity_id": BELI, "transactions": [{"interco_id": c["s"]}],
                                                                              "method": "transfer"}, {"ent": JUAL, "key": "rf" + c["s"]})),
    "retur_tugas": (diretur_pilih, lambda c: ("POST", f"/interco/returns/{c['r']}/warehouse-task", {}, {"ent": BELI})),
    "retur_ganti": (lambda: diretur_pilih(tugas=True), lambda c: (
        "POST", f"/interco/returns/{c['r']}/ganti-roll", {"items": [{"product_id": c["barang"], "roll_ids": [c["baru"]]}]}, {"ent": BELI})),
    "retur_batal": (lambda: diretur_pilih(tugas=True), lambda c: ("POST", f"/interco/returns/{c['r']}/cancel", {"reason": "uji batal mati"}, {"ent": BELI})),
    "retur_tolak": (lambda: diretur_pilih(tugas=True), lambda c: (
        "POST", f"/transfers/{c['tr']}/reject", {"rejected_by": "u", "reason": "uji tolak mati"}, {"ent": BELI})),
}
if __name__ == "__main__":
    ks = [int(x) for x in sys.argv[2].split(",")] if sys.argv[2:] else None
    siap, aksi = A[sys.argv[1]]
    sys.exit(bool(tiap_titik("antar-PT " + sys.argv[1], siap, aksi, lihat, ks)))
