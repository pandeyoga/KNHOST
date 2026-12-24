"""Titik mati uang muka karyawan & kas kecil (GJ-07, KB-10).
    kas_kecil.py cair|lpj|sisa|reimburse|anulir [k,k,…]"""
import sys

from alur import *  # noqa: F403
from mati import tiap_titik

E_, KAS = "ent_kanda", "bank_c0b7f90f6511"
ks = [int(x) for x in sys.argv[2].split(",")] if sys.argv[2:] else None
ALASAN = {"reason": "uji titik mati", "alasan": "uji titik mati"}


def P(p, b=None, **k):
    return wajib(post(p, b, ent=E_, **k), p)


def AKUN():
    return {"cash_type": "kas_kecil", "txn_date": hari(0), "account_id": KAS}


def lpj(belanja, setuju=False, cair=True):
    """Uang muka 10.000 cair, pertanggungjawaban `belanja` diajukan (dan disetujui)."""
    # DB uji: uang muka putaran sebelumnya tidak boleh menahan pengajuan baru (batas satu uang muka per orang)
    mdb.cash_advances.update_many({}, {"$set": {"status": "cancelled"}})
    # … dan bukan "uang yang sama sesudah prosesnya terhenti" (`services/uang_dobel`)
    mdb.cash_advances.update_many({"disbursement.disbursed_at": {"$gt": "2020"}}, {"$set": {"disbursement.disbursed_at": "2019-01-01"}})
    i = P("/cash-advances", {"entity_id": E_, "divisi": "Umum", "kegiatan": "uji titik mati", "period_from": hari(0), "period_to": hari(1),
                             "tanggal_pengajuan": hari(0), "payment_method": "cash",
                             "lines": [{"description": "biaya jalan", "qty": 1, "satuan": "ls", "unit_price": 10000}]})["id"]
    P(f"/cash-advances/{i}/submit")
    for _ in range(4):
        if mdb.cash_advances.find_one({"id": i})["status"] == "approved":
            break
        P(f"/cash-advances/{i}/approve")
    if not cair:
        return {"pd": i}
    P(f"/cash-advances/{i}/disburse", AKUN())
    s = P("/cash-advance-settlements", {"cash_advance_id": i, "divisi": "Umum", "periode": hari(0)[:7], "dibuat_oleh": "uji", "expense_lines": [
        {"date": hari(0), "description": "uji", "category": "petty_cash_lain", "amount": belanja}]})["id"]
    P(f"/cash-advance-settlements/{s}/submit")
    if setuju:
        P(f"/cash-advance-settlements/{s}/approve")
    return {"pd": i, "lpj": s}


def pengeluaran():
    i = P("/kas-kecil/pengeluaran", {"tanggal": hari(0), "account_id": KAS, "category": "petty_cash_lain", "uraian": "uji alat tulis", "amount": 1000})["id"]
    P(f"/kas-kecil/pengeluaran/{i}/catat")
    return {"pe": i}


def lihat(c):
    ids = list(c.values())
    kas = list(mdb.cash_transactions.find({"ref_id": {"$in": ids}}))
    je = list(mdb.journal_entries.find({"source_id": {"$in": ids + [k["id"] for k in kas]}, "status": {"$ne": "void"}}))
    out = {"kas": sorted((k["direction"], k["amount"], k["status"], bool(k.get("voiding"))) for k in kas),
           "je": sorted((j["source_type"], j["total_debit"]) for j in je)}
    if c.get("pe"):
        d = mdb.petty_expenses.find_one({"id": c["pe"]})
        return {**out, "pe": (d["status"], "saga_lock" in d)}
    p = mdb.cash_advances.find_one({"id": c["pd"]})
    if "lpj" not in c:
        return {**out, "pd": (p["status"], "saga_lock" in p, bool(p.get("disbursement")))}
    d = mdb.cash_advance_settlements.find_one({"id": c["lpj"]})
    return {**out, "lpj": (d["status"], d.get("gl_status"), (d.get("sisa_dikembalikan") or {}).get("status"), (d.get("hutang_reimburse") or {}).get("status")),
            "pd": p["status"]}


A = {
    "cair": (lambda: lpj(0, cair=False), lambda c: ("POST", f"/cash-advances/{c['pd']}/disburse", AKUN(), {"ent": E_})),
    "lpj": (lambda: lpj(8000), lambda c: ("POST", f"/cash-advance-settlements/{c['lpj']}/approve", {}, {"ent": E_})),
    "sisa": (lambda: lpj(8000, True), lambda c: ("POST", f"/cash-advance-settlements/{c['lpj']}/return-remainder", AKUN(), {"ent": E_, "key": "ss" + c["lpj"]})),
    "reimburse": (lambda: lpj(13000, True), lambda c: ("POST", f"/cash-advance-settlements/{c['lpj']}/pay-reimburse", AKUN(), {"ent": E_, "key": "rb" + c["lpj"]})),
    "anulir": (pengeluaran, lambda c: ("POST", f"/kas-kecil/pengeluaran/{c['pe']}/anulir", ALASAN, {"ent": E_})),
}
siap, aksi = A[sys.argv[1]]
sys.exit(bool(tiap_titik("kas kecil " + sys.argv[1], siap, aksi, lihat, ks)))
