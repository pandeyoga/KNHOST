"""Titik mati penggajian, setoran BPJS, batal kas (GJ-01…05)."""
import sys

from alur import *  # noqa: F403
from mati import tiap_titik

E_ = "ent_kanda"
THN = {"post": 2025, "bayar": 2024, "anulir": 2023, "hitung": 2022, "batal": 2021}.get(sys.argv[1] if sys.argv[1:] else "", 2020)
BULAN = iter([f"{THN}-{b:02d}" for b in range(1, 12)] * 9)   # tiap alur memakai tahunnya sendiri: bisa jalan bersamaan


def P(p, b=None, **k):
    return wajib(post(p, b, ent=E_, **k), p)


def proses(sampai):
    per = next(BULAN)
    # hanya di DB uji: proses lama periode itu disingkirkan supaya periodenya bisa dipakai lagi
    mdb.hr_payroll_runs.update_many({"entity_id": E_, "period": per}, {"$set": {"status": "void"},
                                    "$unset": {"active_key": "", "recalc_claim": "", "proses_berjalan": ""}})
    rid = P("/hr/payroll/runs", {"entity_id": E_, "period": per})["id"]
    for a in ("submit", "approve", "post-gl"):
        if a == sampai:
            break
        P(f"/hr/payroll/runs/{rid}/{a}")
    return rid


def lihat(rid):
    r = mdb.hr_payroll_runs.find_one({"id": rid})
    kas = list(mdb.cash_transactions.find({"ref_id": rid}))
    j = list(mdb.journal_entries.find({"status": {"$ne": "void"}, "$or": [{"ref.payroll_run_id": rid}, {"source_id": {"$regex": rid}},
                                                                         {"source_id": {"$in": [k["id"] for k in kas]}}]}))
    return {"st": r["status"], "slip": sorted({s["status"] for s in mdb.hr_payslips.find({"run_id": rid})}),
            "kas": [(k["status"], k.get("gl_status")) for k in kas], "j": sorted(x["source_type"] for x in j),
            "klaim": bool(r.get("recalc_claim") or r.get("proses_berjalan"))}


def gaji(ep, sampai, body):
    return tiap_titik(f"gaji {ep}", lambda: proses(sampai), lambda c: ("POST", f"/hr/payroll/runs/{c}/{ep}", body, {"ent": E_}),
                      lambda c: {k: v for k, v in lihat(c).items()})


def kas_manual():
    return P("/cash-transactions", {"cash_type": "kas_besar", "direction": "in", "amount": 123000, "category": "operasional",
                                    "description": "uji titik mati", "entity_id": E_, "txn_date": hari(0), "account_id": BANK[E_]})["id"]


def lihat_kas(i):
    k = mdb.cash_transactions.find_one({"id": i})
    return {"st": k["status"], "voiding": bool(k.get("voiding")), "j": sorted(
        (x["source_type"], x.get("reversed_by_entry_id") == "pending") for x in mdb.journal_entries.find({"source_id": i}))}


def setoran_siap(batal=False):
    """Hutang BPJS dari satu proses gaji terposting (tetap); tiap percobaan menyetor lagi sebagian kecil."""
    per = "2024-12"
    if not mdb.hr_payroll_runs.find_one({"entity_id": E_, "period": per, "status": "posted"}):
        rid = P("/hr/payroll/runs", {"entity_id": E_, "period": per})["id"]
        for a in ("submit", "approve", "post-gl"):
            P(f"/hr/payroll/runs/{rid}/{a}")
    mdb.hr_statutory_remittances.update_many({"entity_id": E_, "period": per}, {"$set": {"period": "1999-01"}})   # DB uji
    c = {"key": f"uji-{time.time()}", "b": {"kind": "bpjs", "period": per, "amount": 100000, "paid_date": "2025-01-10",
                                             "account_id": BANK[E_]}}
    if batal:
        c["id"] = P("/hr/payroll/remittances", c["b"], key=c["key"])["id"]
    return c


def lihat_setoran(c):
    d = list(mdb.hr_statutory_remittances.find({"entity_id": E_, "period": "2024-12"}))
    kas = list(mdb.cash_transactions.find({"ref_id": {"$in": [x["id"] for x in d]}}))
    return {"st": [x["status"] for x in d], "kas": [(k["status"], k.get("gl_status"), bool(k.get("voiding"))) for k in kas],
            "j": sorted(x["source_type"] for x in mdb.journal_entries.find({"source_id": {"$in": [k["id"] for k in kas]}}))}


if __name__ == "__main__":
    pilih = sys.argv[1:]
    b = 0
    if "kas" in pilih:
        b += tiap_titik("batal kas", kas_manual, lambda c: ("POST", f"/cash-transactions/{c}/void", {"reason": "uji batal kas"},
                                                            {"ent": E_}), lihat_kas)
    if "post" in pilih:
        b += gaji("post-gl", "post-gl", {})
    if "bayar" in pilih:
        b += gaji("pay", None, {"account_id": BANK[E_]})
    if "anulir" in pilih:
        b += gaji("void", None, {"reason": "uji mati anulir"})
    if "hitung" in pilih:
        b += gaji("recalculate", "submit", {})
    if "batal" in pilih:
        b += gaji("cancel", "submit", {"reason": "uji mati batal"})
    if "setor" in pilih:
        b += tiap_titik("setor BPJS", setoran_siap, lambda c: ("POST", "/hr/payroll/remittances", c["b"], {"ent": E_, "key": c["key"]}),
                        lihat_setoran)
    if "setor_batal" in pilih:
        b += tiap_titik("batal setor", lambda: setoran_siap(True), lambda c: (
            "POST", f"/hr/payroll/remittances/{c['id']}/void", {"reason": "uji batal setoran"}, {"ent": E_}), lihat_setoran)
    sys.exit(bool(b))
