"""Titik mati uang muka pemasok (KB-08).   uang_muka.py bayar|kembali|hangus [k,k,…]"""
import sys

from alur import *  # noqa: F403
from mati import tiap_titik

ks = [int(x) for x in sys.argv[2].split(",")] if sys.argv[2:] else None
NOM = 70000


def ump(sampai="paid", jenis="uang_muka"):
    # DB uji: yang dibayar di putaran sebelumnya bukan "uang yang sama sesudah prosesnya terhenti" (`services/uang_dobel`)
    mdb.supplier_prepayments.update_many({"pembayaran.paid_at": {"$gt": "2020"}}, {"$set": {"pembayaran.paid_at": "2019-01-01"}})
    s = mdb.suppliers.find_one({"name": "Bengkel Jaya Motor" if jenis == "jaminan" else PEMASOK})   # jaminan: pemasok jasa
    i = wajib(post("/supplier-prepayments", {"pihak_jenis": "pemasok", "pihak_id": s["id"], "jenis": jenis, "amount": NOM, "alasan": "uji titik mati"}), "ump")["id"]
    wajib(post(f"/supplier-prepayments/{i}/submit"), "ajukan")
    z = post(f"/supplier-prepayments/{i}/approve", u="manager")
    if z[0] != 200:
        wajib(post(f"/supplier-prepayments/{i}/approve"), "setujui")
    if sampai == "paid":
        wajib(post(f"/supplier-prepayments/{i}/pay", {"account_id": BANK["ent_ksc"], "method": "transfer"}), "bayar")
    return {"id": i, "awal": mdb.suppliers.find_one({"id": s["id"]}).get("advance_balance") or 0, "sup": s["id"]}


def lihat(c):
    d = mdb.supplier_prepayments.find_one({"id": c["id"]})
    pk = list(mdb.uang_muka_pemakaian.find({"sumber.id": c["id"]}))
    kas = list(mdb.cash_transactions.find({"ref_id": {"$in": [c["id"]] + [p["id"] for p in pk]}}))
    return {"status": d["status"], "kunci": "saga_lock" in d, "bayar": bool(d.get("pembayaran")), "gl": d.get("gl_status"),
            "pakai": sorted((p["pintu"], p["nominal"], p["status"], p["gl_status"]) for p in pk),
            "kas": sorted((k["direction"], k["amount"], k["gl_status"]) for k in kas),
            "je": sorted(j["source_type"] for j in jes(source_id={"$in": [k["id"] for k in kas] + [p["id"] for p in pk]})),
            "ket": round((mdb.suppliers.find_one({"id": c["sup"]}).get("advance_balance") or 0) - c["awal"], 2),
            "jejak": [t.get("status") or t.get("event") for t in d.get("timeline") or []][-1:]}


B = {"account_id": BANK["ent_ksc"], "method": "transfer"}
if sys.argv[1] == "bayar":
    b = tiap_titik("bayar uang muka", lambda: ump("approved"), lambda c: ("POST", f"/supplier-prepayments/{c['id']}/pay", B, {}), lihat, ks)
elif sys.argv[1] == "kembali":
    b = tiap_titik("uang muka kembali", ump, lambda c: ("POST", f"/supplier-prepayments/{c['id']}/return", {"amount": NOM, "account_id": BANK["ent_ksc"], "notes": "uji"},
                                                        {"key": "kb" + c["id"]}), lihat, ks)
else:
    akun = mdb.gl_accounts.find_one({"code": {"$regex": "^6-"}, "is_active": True, "is_postable": True})
    b = tiap_titik("jaminan hangus", lambda: ump(jenis="jaminan"), lambda c: ("POST", f"/supplier-prepayments/{c['id']}/forfeit",
                   {"amount": NOM, "akun_beban": akun["code"], "alasan": "uji titik mati"}, {"key": "hg" + c["id"]}), lihat, ks)
sys.exit(bool(b))
