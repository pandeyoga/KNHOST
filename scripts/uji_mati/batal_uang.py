"""PP-41 — membatalkan uang yang sudah tercatat, di MongoDB asli: `kill -9` sebelum tiap tulisan, dan dua orang bersamaan.

    batal_uang.py mati <jenis|semua> [paling banyak sekian titik per jenis]
    batal_uang.py maju pelunasan_kurang_kas|pd_kembali_utuh        (dua pintu catat yang baru)
    batal_uang.py balap <nama|semua> [putaran]

Skenarionya sama dengan uji `backend/tests_mem/test_GB_PP41_batal_uang.py` (`pembantu_pp41.SKENARIO`). Utuh = jurnal per akun, kas per rekening,
dan angka dokumennya persis seperti sebelum uangnya dicatat; tidak pernah separuh, tidak pernah dua kali."""
import os
import sys
import threading
import time

from alur import call, post, wajib
from mati import AKAR, Server, kini, mdb, pendek, tiap_titik, tok

sys.path.insert(0, os.path.join(AKAR, "backend", "tests_mem"))
from pembantu_pp41 import ANGKA, JENIS_DARI, KANDA, KSC, REK, REK_B, SKENARIO, ambil, hari, rekening, uid  # noqa: E402

for r in rekening():
    mdb.bank_accounts.update_one({"id": r["id"]}, {"$setOnInsert": r}, upsert=True)
tok("admin")
KUNCI_DOK = {"landed_cost_vouchers", "supplier_prepayments", "reimbursement_claims", "cash_deposits", "cash_advances", "cash_advance_settlements", "hr_payroll_runs", "cash_counts", "penalties",
             "fin_fixed_assets", "interco_settlements", "interco_loans", "interco_charges"}


def potret():
    n = {}
    for x in mdb.journal_entries.aggregate([{"$match": {"status": {"$ne": "void"}}}, {"$unwind": "$lines"}, {"$group": {
            "_id": {"e": "$entity_id", "a": "$lines.account_code"}, "n": {"$sum": {"$subtract": [{"$ifNull": ["$lines.debit", 0]}, {"$ifNull": ["$lines.credit", 0]}]}}}}]):
        n[f"{x['_id'].get('e')} {x['_id'].get('a')}"] = round(float(x["n"]), 2)
    for k in mdb.cash_transactions.find({"status": {"$ne": "void"}, "account_id": {"$in": [REK, REK_B]}}, {"direction": 1, "amount": 1, "account_id": 1}):
        n["kas " + k["account_id"]] = round(n.get("kas " + k["account_id"], 0) + k["amount"] * (1 if k["direction"] == "in" else -1), 2)
    return n


def jalan(nama, sampai_akhir=True):
    """Jalankan skenarionya. `sampai_akhir=False` = berhenti di langkah terakhir (uangnya belum dicatat)."""
    g, balas, c = SKENARIO[nama](), None, {"nama": nama, "sisip": []}
    if nama == "saling_hapus_antar_pt":   # yang dihapus lebih dulu piutang tertua: sisa putaran sebelumnya dibuang
        mdb.interco_transactions.delete_many({"id": {"$regex": "^ic_pp41_"}})
    while True:
        try:
            x = g.send(balas)
        except StopIteration as s:
            c["id"], c["butir"] = s.value
            return c
        balas = None
        if x[0] == "sisip":
            mdb[x[1]].insert_one(dict(x[2]))
            c["sisip"].append((x[1], x[2]["id"]))
        elif x[0] == "ubah":
            mdb[x[1]].update_many(x[2], x[3])
        elif x[0] == "potret":
            c["awal"] = potret()
        elif x[0] == "atur":
            wajib(post("/config/values/clear", {"key": x[1], "scope_type": "entity", "scope_id": KANDA, "reason": "uji PP-41"}) if x[2] is None else
                  call("PUT", "/config/values", {"items": [{"key": x[1], "value": x[2], "scope_type": "entity", "scope_id": KANDA, "reason": "uji PP-41"}]}), "atur")
        elif not sampai_akhir and "awal" in c:
            c["bayar"], c["id"] = x, c["sisip"][0][1]
            return c
        else:
            balas = wajib(post(x[1][4:], x[2], ent=x[3], key=uid("k"), h2={"X-Tetap-Catat": "1"}), x[1])


def jenis(nama):
    from services.pembatalan_dokumen import JENIS
    return JENIS[JENIS_DARI.get(nama, nama)]


def pintu(c):
    j = jenis(c["nama"])
    d = mdb[j.coll].find_one({"id": c["id"]})
    return "POST", f"/pembatalan/{JENIS_DARI.get(c['nama'], c['nama'])}/{c['id']}?butir={c['butir']}", {"alasan": "salah rekening tujuan"}, \
        {"u": "admin", "ent": j.pembayar(d) if j.pembayar else d["entity_id"]}


def terkait(c):
    """Semua dokumen skenario ini: yang disisipkan, dokumen utamanya, dan pasangannya."""
    d = mdb[jenis(c["nama"]).coll].find_one({"id": c["id"]}) or {}
    out = [*c["sisip"], (jenis(c["nama"]).coll, c["id"])]
    out += [("cash_advances", d["cash_advance_id"])] if d.get("cash_advance_id") else []
    out += [("interco_loans", x["id"]) for x in mdb.interco_loans.find({"pair_id": d["pair_id"]})] if d.get("pair_id") else []
    return sorted(set(out))


def lihat(c):
    kini_, awal = potret(), c["awal"]
    dok = {}
    for coll, did in terkait(c):
        if coll in ANGKA:
            dok.setdefault(f"{coll}:{'/'.join(ANGKA[coll])}", []).append([str(ambil(mdb[coll].find_one({"id": did}) or {}, k)) for k in ANGKA[coll] if k not in ("deposit_ids", "settlement_ids", "refund_ids", "landed_cost_refs", "settling_stl_id")])
    dok = {k: sorted(v) for k, v in dok.items()}
    kas = [x["id"] for x in mdb.cash_transactions.find({"voiding": True})]
    pesan = mdb.uang_muka_pemakaian.count_documents({"dokumen_id": c["id"], "status": "dipesan"})
    return {"selisih": {k: round(kini_.get(k, 0) - awal.get(k, 0), 2) for k in {*kini_, *awal} if abs(kini_.get(k, 0) - awal.get(k, 0)) > 0.004}, "dok": dok, "kas_tertahan": len(kas), "pesan": pesan,
            "kunci": sum("saga_lock" in (mdb[coll].find_one({"id": did}) or {}) for coll, did in terkait(c) if coll in KUNCI_DOK)}


# ── balapan ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def _batal(c):
    m, p, b, kw = pintu(c)
    return m, p, b, kw


def _baris_mutasi(c):
    k = mdb.cash_transactions.find_one({"id": c["kas"]})
    i = uid("bsl")
    mdb.bank_statement_lines.insert_one({"id": i, "statement_id": "bst_pp41", "bank_account_id": k["account_id"], "account_id": k["account_id"], "entity_id": k["entity_id"], "stmt_date": hari(), "date": hari(), "description": "TRF " + i, "amount": k["amount"],
                                         "direction": k["direction"], "status": "unmatched", "matched_txn_ids": [], "allocations": [], "matched_amount": 0, "created_at": kini()})
    return "POST", f"/bank-reconciliation/lines/{i}/match", {"txn_id": k["id"]}, {"u": "admin", "ent": k["entity_id"]}


def _kas(c):
    d = mdb[jenis(c["nama"]).coll].find_one({"id": c["id"]})
    ids = []

    def cari(x):
        for k, v in x.items() if isinstance(x, dict) else enumerate(x) if isinstance(x, list) else ():
            if k in ("cash_txn_id", "cash_id", "acquisition_cash_txn_id"):
                ids.append(v)
            cari(v)
    cari(d)
    return next(i for i in reversed(ids) if mdb.cash_transactions.find_one({"id": i, "status": {"$ne": "void"}}))


def cocok(nama):
    def buat():
        c = jalan(nama)
        c["kas"] = _kas(c)
        return c, _batal(c), _baris_mutasi(c)

    def sah(c, jawab, z):
        k = mdb.cash_transactions.find_one({"id": c["kas"]})
        batal, tercocok = k["status"] == "void", float(k.get("reconciled_amount") or 0) > 0
        return batal != tercocok and (jawab[0][0] == 200) == batal and (not z["selisih"]) == batal
    return buat, sah


def lawan(nama, isi, tuntas):
    """Pembatalan lawan pemakaian. `isi(c)` = permintaan lawannya; `tuntas(c)` = benar bila hasilnya salah satu saja."""
    def buat():
        c = jalan(nama)
        return c, _batal(c), isi(c)
    return buat, lambda c, jawab, z: tuntas(c, jawab, z)


def satu_menang(c, jawab, z):
    return [j[0] for j in jawab].count(200) == 1


BALAP = {
    **{f"cocok_{n}": cocok(n) for n in ("bayar_uang_muka", "bayar_biaya_masuk", "bayar_gaji", "bayar_denda", "terima_setoran", "cair_pd", "bayar_reimbursement", "perolehan_aset")},
    "dua_batal": lawan("bayar_denda", _batal, lambda c, j, z: not z["selisih"] and [x[0] for x in j].count(200) >= 1),
    "dua_batal_pinjaman": lawan("angsur_pinjaman", _batal, lambda c, j, z: not z["selisih"] and [x[0] for x in j].count(200) >= 1),
    "uang_muka_kembali": lawan("bayar_uang_muka", lambda c: ("POST", f"/supplier-prepayments/{c['id']}/return", {"amount": 500000, "account_id": REK, "txn_date": hari()}, {"u": "admin", "ent": KSC}), satu_menang),
    "biaya_masuk_bayar": lawan("biaya_masuk", lambda c: ("POST", f"/landed-costs/{c['id']}/pay", {"amount": 1000000, "account_id": REK, "paid_at": hari()}, {"u": "admin", "ent": KSC}), satu_menang),
    "pinjaman_angsur": lawan("cair_pinjaman", lambda c: ("POST", f"/interco/loans/{c['id']}/repay", {"amount": 1000000}, {"u": "admin", "ent": KSC}), satu_menang),
    "aset_lepas": lawan("perolehan_aset", lambda c: ("POST", f"/fixed-assets/{c['id']}/dispose", {"disposal_date": hari(), "proceeds": 0, "reason": "rusak berat", "notes": "rusak"}, {"u": "admin", "ent": KSC}), satu_menang),
    "aset_pindah": lawan("perolehan_aset", lambda c: ("POST", f"/fixed-assets/{c['id']}/transfer", {"to_entity_id": KANDA, "reason": "dipakai Kanda"}, {"u": "admin", "ent": KSC}), satu_menang),
    "pd_kembali": lawan("cair_pd", lambda c: ("POST", f"/cash-advances/{c['id']}/kembali-utuh", {"cash_type": "kas_besar", "account_id": REK}, {"u": "admin", "ent": KSC}), satu_menang),
    "gaji_bayar_lagi": lawan("bayar_gaji", lambda c: ("POST", f"/hr/payroll/runs/{c['id']}/pay", {"account_id": REK, "paid_date": hari()}, {"u": "admin", "ent": KSC}),
                             lambda c, j, z: j[0][0] == 200 and (not z["selisih"]) == (mdb.hr_payroll_runs.find_one({"id": c["id"]})["status"] == "posted")),
}


def _lpj_sisa():
    """LPJ yang bersisa: batalkan LPJ lawan terima sisanya."""
    c = jalan("terima_sisa_lpj", sampai_akhir=False)
    s = mdb.cash_advance_settlements.find_one({"cash_advance_id": c["id"], "status": "posted_to_gl"})["id"]
    c.update(id=s, butir="", nama="lpj")
    return c, _batal(c), ("POST", c["bayar"][1][4:], c["bayar"][2], {"u": "admin", "ent": KSC})


def _pd_lpj():
    """Uang muka yang LPJ-nya menunggu disetujui: LPJ itu disetujui lawan ditolak-lalu-dibatalkan tidak diuji; yang diuji batal cair lawan setujui LPJ."""
    c = jalan("lpj", sampai_akhir=False)
    s = mdb.cash_advance_settlements.find_one({"cash_advance_id": c["id"], "status": "submitted"})["id"]
    c.update(butir="", nama="cair_pd")
    return c, _batal(c), ("POST", f"/cash-advance-settlements/{s}/approve", {}, {"u": "admin", "ent": KSC})


def _dana_kembali():
    """Sebagian barangnya diretur sesudah lunas: pelunasannya dibatalkan lawan kelebihan bayarnya dikembalikan."""
    c = jalan("pelunasan_antar_pt")
    c["pair"] = mdb.interco_settlements.find_one({"id": c["id"]})["applied"][0]["pair_id"]
    mdb.interco_transactions.update_many({"pair_id": c["pair"]}, {"$set": {"returned_amount": 5_000_000}})
    return c, _batal(c), ("POST", "/interco/refunds", {"payer_entity_id": KSC, "payee_entity_id": KANDA, "transactions": [{"interco_id": f"{c['pair']}_s"}], "settle_date": hari(),
                                                       "bank_account_id": REK}, {"u": "admin", "ent": KSC})


def _dana_sah(c, jawab, z):
    t = list(mdb.interco_transactions.find({"pair_id": c["pair"]}))
    batal, kembali = jawab[0][0] == 200, jawab[1][0] == 200
    return not (batal and kembali) and all((x["settled_amount"] == 0) == batal and bool(x.get("refund_paid")) == kembali and not x.get("batal_pelunasan") for x in t)


def _lpj_baru(utuh=False):
    """Uang mukanya dibatalkan (atau dikembalikan utuh) lawan LPJ-nya dibuat."""
    def buat():
        c = jalan("cair_pd")
        satu = ("POST", f"/cash-advances/{c['id']}/kembali-utuh", {"cash_type": "kas_besar", "account_id": REK}, {"u": "admin", "ent": KSC}) if utuh else _batal(c)
        return c, satu, ("POST", "/cash-advance-settlements", {"cash_advance_id": c["id"], "periode": hari()[:7], "expense_lines": [
            {"date": hari(), "description": "bensin", "category": "operasional", "amount": 5000}]}, {"u": "admin", "ent": KSC})
    return buat


def _lpj_sah(c, jawab, z):
    n = mdb.cash_advance_settlements.count_documents({"cash_advance_id": c["id"]})
    return not (jawab[0][0] == 200 and jawab[1][0] == 200) and n == (jawab[1][0] == 200)


def _denda_sah(c, jawab, z):
    """Lunas hanya bila terbayarnya cukup, dan putusan bebas yang berhasil tidak tertimpa pembatalan bayar."""
    p = mdb.penalties.find_one({"id": c["id"]})
    hidup = sum(x["amount"] for x in p["payments"] if not x.get("voided"))
    if p["status"] == "waived":
        return jawab[1][0] == 200 and p["amount"] == p["paid_amount"] == hidup
    return p["paid_amount"] == hidup and (p["status"] == "paid") == (hidup >= p["amount"]) and not (p["status"] == "issued" and p.get("waived_amount"))


BALAP["denda_bebas"] = lawan("bayar_denda", lambda c: ("POST", f"/penalties/{c['id']}/waive", {"reason_code": "penalty_waiver", "note": "langganan lama"}, {"u": "admin", "ent": KSC}), _denda_sah)
BALAP["denda_lunas"] = lawan("bayar_denda", lambda c: ("POST", f"/penalties/{c['id']}/pay", {"amount": 40000, "account_id": REK}, {"u": "admin", "ent": KSC}), _denda_sah)
BALAP["dana_kembali"] = (_dana_kembali, _dana_sah)
BALAP["lpj_dibuat"] = (_lpj_baru(), _lpj_sah)
BALAP["lpj_dibuat_utuh"] = (_lpj_baru(True), _lpj_sah)
BALAP["lpj_sisa"] = (_lpj_sisa, satu_menang)
BALAP["pd_lpj"] = (_pd_lpj, lambda c, j, z: j[0][0] == 409 and j[1][0] == 200)


def balap(nama, n):
    buat, sah = BALAP[nama]
    dua, buruk, hasil = [Server(), Server()], 0, {}
    for p in range(n):
        c, *perintah = buat()
        jawab = [None, None]

        def kirim(i, perintah=perintah, jawab=jawab, tunda=(p % 8) * 0.008):
            time.sleep(tunda if i == p % 2 else 0)
            m, rute, isi, kw = perintah[i]
            jawab[i] = dua[i](m, rute, isi, key=uid("k"), **kw)
        ts = [threading.Thread(target=kirim, args=(i,)) for i in (0, 1)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        z = lihat(c)
        ok = z["kunci"] == 0 and z["kas_tertahan"] == 0 and z["pesan"] == 0 and all(j[0] in (200, 400, 409) for j in jawab) and sah(c, jawab, z)
        buruk += not ok
        k = str([j[0] for j in jawab])
        hasil[k] = hasil.get(k, 0) + 1
        if not ok:
            print(f"BURUK {p + 1:2} {[(j[0], pendek(j[1], 260)) for j in jawab]}\n      {pendek(z, 900)}", flush=True)
            mdb.cash_transactions.update_many({"voiding": True}, {"$unset": {"voiding": "", "voiding_niat": ""}})
    [s.tutup() for s in dua]
    print(f"== balap {nama}: {n} putaran, jawaban {hasil} {'LULUS' if not buruk else str(buruk) + ' BURUK'}", flush=True)
    return buruk


if __name__ == "__main__":
    apa, nama, arg = sys.argv[1], sys.argv[2], int(sys.argv[3]) if sys.argv[3:] else 0
    if apa == "balap":
        sys.exit(sum(balap(x, arg or 24) for x in (BALAP if nama == "semua" else nama.split(","))))
    if apa == "maju":
        sys.exit(tiap_titik("catat " + nama, lambda: jalan(nama, False), lambda c: ("POST", c["bayar"][1][4:], c["bayar"][2], {"u": "admin", "ent": c["bayar"][3], "key": c.setdefault("k", uid("k"))}), lihat,
                            ks=arg or None))
    buruk = 0
    for x in (SKENARIO if nama == "semua" else nama.split(",")):
        buruk += tiap_titik("batal " + x, lambda x=x: jalan(x), pintu, lihat, ks=arg or None)
    print("== semua:", "BURUK" if buruk else "LULUS", flush=True)
    sys.exit(buruk)
