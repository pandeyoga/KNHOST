"""Titik mati pembatalan pesanan yang rollnya sudah diambil gudang (SKM-01).   batal_pesanan.py [k,k,…]"""
import sys

from alur import *  # noqa: F403
from mati import WAKTU, tiap_titik

WAKTU.append("cancel_request.deciding.at")

ks = [int(x) for x in sys.argv[1].split(",")] if sys.argv[1:] else None


def siap():
    so, rs = buat_so(2)
    konfirmasi(so["id"])
    ambil(so["id"])
    return {"so": so["id"], "r": [r["id"] for r in rs]}


def lihat(c):
    so = mdb.sales_orders.find_one({"id": c["so"]})
    rl = list(mdb.inventory_rolls.find({"id": {"$in": c["r"]}}))
    return {"so": (so["status"], "saga_lock" in so), "tugas": sorted({t["status"] for t in tugas(c["so"])}),
            "roll": sorted({(r["status"], bool(r.get("reserved_ref")), r.get("length_reserved") or 0) for r in rl})}


sys.exit(bool(tiap_titik("batal pesanan", siap, lambda c: ("POST", f"/sales-orders/{c['so']}/cancel", {"reason": "uji titik mati batal"}, {}), lihat, ks)))
