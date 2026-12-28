"""PP-13 — bayar pemasok dengan nota debit dan uang muka, di MongoDB asli: `kill -9` sebelum tiap tulisan, dan dua orang bersamaan.

    potongan_bayar.py bayar|kontrabon|receh|tarik_tagihan|tarik_nota|tarik_muka [k,k,…]
    potongan_bayar.py balap dua_tagihan|tagihan_kontrabon|dua_kontrabon|tarik_bayar|tarik_lalu_bayar|tarik_lalu_setuju|tanpa_nominal [putaran]

Dunianya dibuat sendiri tiap putaran: tagihan Rp 2.000.000, nota debit Rp 400.000, uang muka Rp 1.000.000 → kas Rp 600.000. Yang selalu
diperiksa: hutang di buku besar = sisa tagihan dikurangi nota yang belum dipakai, dan tidak ada nota atau uang muka yang terpakai lebih."""
import sys
import threading
import time
import uuid

from alur import BANK, get, hari, post, wajib
from mati import Server, mdb, neraca, pendek, tiap_titik, tok

KSC, REK, JT = "ent_ksc", BANK["ent_ksc"], 1_000_000
NOTA, MUKA, NILAI, KAS = 400_000, JT, 2 * JT, 600_000
HUTANG, UANG_MUKA = "2-1100", ("1-1400", "1-1410")


def uid(x):
    return f"{x}_pb_{uuid.uuid4().hex[:10]}"


def saat():
    return hari(0) + "T03:00:00+00:00"


def jurnal(tipe, sid, *baris):
    mdb.journal_entries.insert_one({"id": uid("je"), "number": uid("JE").upper(), "entity_id": KSC, "status": "posted", "source_type": tipe, "source_id": sid, "date": saat(),
                                    "created_at": saat(), "lines": [{"account_code": a, "debit": d, "credit": k} for a, d, k in baris]})


def tagihan(sup, nilai=NILAI):
    b = uid("vb")
    mdb.vendor_bills.insert_one({"id": b, "bill_number": b.upper(), "entity_id": KSC, "status": "posted", "supplier_id": sup, "supplier_name": "Pemasok uji potongan",
                                 "grand_total": nilai, "amount_paid": 0, "payments": [], "timeline": [], "po_id": "", "bill_date": hari(-20), "due_date": hari(10),
                                 "bill_type": "", "created_at": saat()})
    jurnal("vendor_bill", b, ("2-1150", nilai, 0), (HUTANG, 0, nilai))
    return b


def dunia(tagihan_ke=1, muka=True, nilai=NILAI):
    sup, ret = uid("sup"), uid("ret")
    mdb.suppliers.insert_one({"id": sup, "code": sup.upper(), "name": "Pemasok uji potongan " + sup[-6:], "entity_id": KSC, "status": "active", "created_at": saat()})
    mdb.purchase_returns.insert_one({"id": ret, "number": ret.upper(), "debit_note_number": "DN" + ret[-8:].upper(), "entity_id": KSC, "supplier_id": sup, "status": "approved",
                                     "supplier_outcome": "ap_credit", "ap_basis": "hutang", "grand_total": NOTA, "total_amount": NOTA, "approved_at": hari(-5), "created_at": saat()})
    jurnal("purchase_return", ret, (HUTANG, NOTA, 0), ("1-1300", 0, NOTA))
    c = {"sup": sup, "ret": ret, "vb": [tagihan(sup, nilai) for _ in range(tagihan_ke)], "ump": "", "cb": []}
    if muka:
        c["ump"] = wajib(post("/supplier-prepayments", {"pihak_id": sup, "amount": MUKA, "alasan": "uji potongan bayar"}), "ump")["id"]
        wajib(post(f"/supplier-prepayments/{c['ump']}/submit"), "ajukan")
        wajib(post(f"/supplier-prepayments/{c['ump']}/approve"), "setujui")
        wajib(post(f"/supplier-prepayments/{c['ump']}/pay", {"account_id": REK, "txn_date": hari(-10)}), "bayar uang muka")
        mdb.supplier_prepayments.update_many({"pembayaran.paid_at": {"$gt": "2020"}}, {"$set": {"pembayaran.paid_at": "2019-01-01"}})
    return c


def kontrabon(c, *bids, potongan=(), sampai="approve"):
    cb = wajib(post("/contra-bons", {"supplier_id": c["sup"], "entity_id": KSC, "bills": [{"bill_id": b} for b in bids]}), "kontrabon")["id"]
    c["cb"].append(cb)
    for jenis, ref in potongan:
        wajib(post(f"/contra-bons/{cb}/deductions", {"kind": jenis, "ref_id": ref}), "potongan")
    for langkah in ("submit", "verify", "approve") if sampai == "approve" else ():
        wajib(post(f"/contra-bons/{cb}/{langkah}"), langkah)
    return cb


def lihat(c):
    bon = list(mdb.vendor_bills.find({"id": {"$in": c["vb"]}}).sort("_id", 1))
    cbs = list(mdb.contra_bons.find({"id": {"$in": c["cb"]}}))
    kas = list(mdb.cash_transactions.find({"ref_id": {"$in": c["vb"] + c["cb"]}, "status": {"$ne": "void"}}))
    muka, nota = list(mdb.uang_muka_pemakaian.find({"pihak_id": c["sup"], "status": {"$ne": "batal"}})), list(mdb.nota_debit_pemakaian.find({"supplier_id": c["sup"], "status": {"$ne": "batal"}}))
    ded = [(cb, d) for cb in cbs for d in cb.get("deductions") or [] if cb["status"] != "cancelled"]
    dipakai_nota = sum(p["nominal"] for p in nota) + sum(d["amount"] for _c, d in ded if d["kind"] == "purchase_return")
    dipakai_muka = sum(p["nominal"] for p in muka) + sum(d["amount"] for _c, d in ded if d["kind"] == "supplier_advance")
    asal = c["vb"] + [c["ret"], c["ump"]] + [k["id"] for k in kas] + [p["id"] for p in mdb.uang_muka_pemakaian.find({"pihak_id": c["sup"]})] + [
        f"{cb['id']}:{d['id']}" for cb in cbs for d in (cb.get("deductions") or []) + (cb.get("deductions_ditarik") or [])]
    putusan = [p["id"] for p in mdb.payment_variance_decisions.find({"bill_id": {"$in": c["vb"]}})]
    kode = 0.0
    for je in mdb.journal_entries.find({"source_id": {"$in": asal + putusan}, "status": {"$ne": "void"}}):
        kode += sum((ln.get("credit") or 0) - (ln.get("debit") or 0) for ln in je["lines"] if ln["account_code"] == HUTANG)
    sisa = sum(b["grand_total"] - b["amount_paid"] - (b.get("ap_variance_closed") or 0) for b in bon)
    diterapkan = sum(p["nominal"] for p in nota if p["status"] == "diterapkan") + sum(d["amount"] for _c, d in ded if d["kind"] == "purchase_return" and d.get("applied_at"))
    lewat = sum(max(0.0, round(cb["totals"]["paid_total"] - (cb.get("approved_net") or 0), 2)) for cb in cbs if cb.get("approved_at"))   # kas melebihi yang disetujui
    return {"lewat_setuju": lewat, "tagihan": [(b["status"], round(b["amount_paid"], 2), b.get("ap_variance_closed") or 0, sorted((p["method"], p["amount"], bool(p.get("voided"))) for p in b["payments"])) for b in bon],
            "kontrabon": [(cb["status"], cb["totals"]["outstanding"], len(cb.get("deductions") or []), len(cb.get("deductions_ditarik") or [])) for cb in cbs],
            "kas": sorted((k["amount"], k.get("gl_status")) for k in kas), "nota": dipakai_nota, "muka": dipakai_muka,
            "kunci": sum("saga_lock" in d for d in bon + cbs) + mdb.purchase_returns.count_documents({"id": c["ret"], "saga_lock": {"$exists": True}}),
            "buku_beda": round(kode - (sisa - (NOTA - diterapkan)), 2)}


def bayar(bid, **isi):
    return f"/vendor-bills/{bid}/pay", {"amount": KAS, "paid_at": hari(0), "bank_account_id": REK, **isi}


def bayar_cb(cb, **isi):
    return f"/contra-bons/{cb}/pay", {"paid_at": hari(0), "bank_account_id": REK, **isi}


def siap_cb(**k):
    c = dunia()
    kontrabon(c, *c["vb"], **k)
    return c


def siap_tarik(jenis):
    c = dunia()
    cb = kontrabon(c, *c["vb"], potongan=[("purchase_return", c["ret"]), ("supplier_advance", c["ump"])])
    wajib(post(*bayar_cb(cb)), "bayar kontrabon")
    c["ded"] = next(d["id"] for d in mdb.contra_bons.find_one({"id": cb})["deductions"] if d["kind"] == jenis)
    return c


def siap_tarik_tagihan():
    c = dunia()
    wajib(post(*bayar(c["vb"][0])), "bayar")
    c["pay"] = next(p["id"] for p in mdb.vendor_bills.find_one({"id": c["vb"][0]})["payments"] if p["method"] == "nota_debit:deduction")
    return c


def siap_receh():
    c = dunia(2, muka=False, nilai=JT)
    mdb.purchase_returns.update_one({"id": c["ret"]}, {"$set": {"approved_at": hari(30)}})   # notanya belum berlaku: yang diuji hanya recehnya
    kontrabon(c, *c["vb"])
    return c


def tarik(c):
    return f"/contra-bons/{c['cb'][0]}/deductions/{c['ded']}/tarik", {"note": "pemasok menolak returnya"}


def siap_naik():
    """Bersih Rp 600.000 disetujui, Rp 200.000 sudah dibayar; uang mukanya ditarik → bersih Rp 1.600.000, menunggu disetujui lagi."""
    c = dunia()
    cb = kontrabon(c, *c["vb"], potongan=[("purchase_return", c["ret"]), ("supplier_advance", c["ump"])])
    wajib(post(*bayar_cb(cb, amount=200_000)), "bayar sebagian")
    c["ded"] = next(d["id"] for d in mdb.contra_bons.find_one({"id": cb})["deductions"] if d["kind"] == "supplier_advance")
    return c


MATI = {
    "bayar": (dunia, lambda c: bayar(c["vb"][0])),
    "kontrabon": (siap_cb, lambda c: bayar_cb(c["cb"][0])),
    "receh": (siap_receh, lambda c: bayar_cb(c["cb"][0], amount=NILAI - 2_000)),
    "tarik_tagihan": (siap_tarik_tagihan, lambda c: (f"/vendor-bills/{c['vb'][0]}/payments/{c['pay']}/void", {"notes": "salah potong nota"})),
    "tarik_nota": (lambda: siap_tarik("purchase_return"), tarik),
    "tarik_muka": (lambda: siap_tarik("supplier_advance"), tarik),
    "tarik_naik": (siap_naik, tarik),
}


def dua_tagihan():
    c = dunia(2)
    return c, bayar(c["vb"][0]), bayar(c["vb"][1])


def tagihan_kontrabon():
    c = dunia(2)
    cb = kontrabon(c, c["vb"][1])
    return c, bayar(c["vb"][0]), bayar_cb(cb, amount=KAS)


def dua_kontrabon():
    c = dunia(2)
    a, b = kontrabon(c, c["vb"][0]), kontrabon(c, c["vb"][1])
    return c, bayar_cb(a, amount=KAS), bayar_cb(b, amount=KAS)


def tarik_bayar():
    """Satu orang menarik potongannya selagi yang lain memotong nota yang sama di tagihan baru."""
    c = siap_tarik("purchase_return")
    c["vb"].append(tagihan(c["sup"]))
    return c, tarik(c), bayar(c["vb"][1], amount=NILAI - NOTA)


def tarik_lalu_bayar():
    """Potongannya ditarik selagi orang lain membayar sisanya: kas yang keluar tidak pernah melebihi nilai yang disetujui."""
    c = siap_naik()
    return c, tarik(c), bayar_cb(c["cb"][0], amount=400_000, potongan_uang_muka=0, alasan_potongan="dibayar tunai saja")


def tarik_lalu_setuju():
    """Dua potongan ditarik bersamaan dengan persetujuan ulangnya: yang disetujui selalu nilai yang terlihat."""
    c = siap_naik()
    wajib(post(*tarik(c)), "tarik uang muka")
    c["ded"] = next(d["id"] for d in mdb.contra_bons.find_one({"id": c["cb"][0]})["deductions"] if d["kind"] == "purchase_return")
    return c, tarik(c), (f"/contra-bons/{c['cb'][0]}/approve", {})


def tanpa_nominal():
    """Kontrabon dibayar tanpa nominal selagi notanya dipakai tagihan lain: 409, atau lunas; tidak pernah bayar sebagian diam-diam."""
    c = dunia(2)
    return c, bayar(c["vb"][0]), bayar_cb(kontrabon(c, c["vb"][1]))


BALAP = {f.__name__: f for f in (dua_tagihan, tagihan_kontrabon, dua_kontrabon, tarik_bayar, tarik_lalu_bayar, tarik_lalu_setuju, tanpa_nominal)}


def balap(nama, n):
    dua, buruk, hasil = [Server(), Server()], 0, {}
    tok("admin")
    for p in range(n):
        c, *perintah = BALAP[nama]()
        jawab = [None, None]

        def kirim(i, perintah=perintah, jawab=jawab, tunda=(p % 6) * 0.012):
            time.sleep(tunda if i == p % 2 else 0)
            jawab[i] = dua[i]("POST", *perintah[i], ent=KSC, key=uid("k"))
        ts = [threading.Thread(target=kirim, args=(i,)) for i in (0, 1)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        z = lihat(c)
        kas_seharusnya = sum(x[1] for x in z["tagihan"]) - sum(m[1] for x in z["tagihan"] for m in x[3] if "deduction" in m[0] and not m[2])
        separuh = nama == "tanpa_nominal" and jawab[1][0] == 200 and z["kontrabon"][0][0] != "paid"
        ok = (not separuh and z["lewat_setuju"] == 0 and z["nota"] <= NOTA and z["muka"] <= MUKA and z["buku_beda"] == 0 and z["kunci"] == 0 and 200 in [j[0] for j in jawab]
              and all(j[0] in (200, 400, 409) for j in jawab) and round(sum(k[0] for k in z["kas"]), 2) == round(kas_seharusnya, 2))
        buruk += not ok
        k = str(sorted(j[0] for j in jawab))
        hasil[k] = hasil.get(k, 0) + 1
        if not ok:
            print(f"BURUK {p + 1:2} {[j[0] for j in jawab]} {pendek(z, 900)} {pendek([j[1] for j in jawab], 500)}", flush=True)
    [s.tutup() for s in dua]
    neraca(KSC)
    print(f"== balap {nama}: {n} putaran, jawaban {hasil} {'LULUS' if not buruk else str(buruk) + ' BURUK'}", flush=True)
    return buruk


if __name__ == "__main__":
    get("/me")
    if sys.argv[1] == "balap":
        sys.exit(bool(sum(balap(x, int(sys.argv[3]) if sys.argv[3:] else 24) for x in sys.argv[2].split(","))))
    buruk = 0
    for nama in sys.argv[1].split(","):
        siap, aksi = MATI[nama]
        buruk += tiap_titik(nama, siap, lambda c, aksi=aksi: ("POST", *aksi(c), {"key": f"{nama}-{c['sup']}"}), lihat,
                            [int(x) for x in sys.argv[2].split(",")] if sys.argv[2:] else None)
    neraca(KSC)
    sys.exit(bool(buruk))
