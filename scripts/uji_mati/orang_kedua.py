"""PP-14 — aturan orang kedua untuk uang keluar, di MongoDB asli: `kill -9` sebelum tiap tulisan, dan dua orang bersamaan.

    orang_kedua.py mati tagihan|kontrabon|setuju [k,k,…]
    orang_kedua.py balap dua_tagihan|tagihan_kontrabon|cicil|dua_setuju|sesudah_batal [putaran]
    orang_kedua.py acak dokumen|pemasok_hari [langkah]

Satu orang ("manager") membuat dan mengesahkan dokumennya, "finance" orang keduanya. Batasnya Rp 1.000.000. Yang selalu diperiksa: uang yang
dikeluarkan orang yang mengesahkan dokumennya sendiri tidak pernah melewati batas itu, per dokumen atau per pemasok per hari."""
import random
import sys
import threading
import time

from alur import get, hari, post, wajib
from mati import Server, mdb, pendek, tiap_titik, tok
from potongan_bayar import KSC, REK, saat, tagihan, uid

JT, BATAS, SATU = 1_000_000, 1_000_000, 900_000
DIRI, REKAN = "manager", "finance"
KUNCI = {"kontrol.bayar_hutang.batas_nominal": BATAS, "kontrol.kontrabon.batas_nominal": BATAS, "kontrol.kontrabon.min_orang": "1"}


def atur(mode):
    items = [{"key": k, "value": v, "scope_type": "entity", "scope_id": KSC, "reason": "uji uang keluar"} for k, v in {**KUNCI, "kontrol.batas_dihitung": mode}.items()]
    r = tok("admin") and __import__("alur").call("PUT", "/config/values", {"items": items})
    wajib(r, "pengaturan")


def lepas():
    for k in [*KUNCI, "kontrol.batas_dihitung"]:
        post("/config/values/clear", {"key": k, "scope_type": "entity", "scope_id": KSC, "reason": "uji uang keluar"})


def aku(u=DIRI):
    return mdb.users.find_one({"email": f"{u}@kainnusantara.id"}, {"_id": 0, "id": 1, "name": 1})


def dunia(n=2, nilai=SATU, kontrabon=0, sampai="approve"):
    sup, a = uid("sup"), aku()
    mdb.suppliers.insert_one({"id": sup, "code": sup.upper(), "name": "Pemasok uji uang keluar " + sup[-6:], "entity_id": KSC, "status": "active", "created_at": saat()})
    c = {"sup": sup, "vb": [tagihan(sup, nilai) for _ in range(n)], "cb": []}
    mdb.vendor_bills.update_many({"id": {"$in": c["vb"]}}, {"$set": {"created_by": a["name"], "created_by_id": a["id"]}})
    for b in c["vb"][n - kontrabon:]:
        cb = wajib(post("/contra-bons", {"supplier_id": sup, "entity_id": KSC, "bills": [{"bill_id": b}]}, u=DIRI), "kontrabon")["id"]
        c["cb"].append(cb)
        for langkah in ("submit", "verify", "approve")[:3 if sampai == "approve" else 2]:
            wajib(post(f"/contra-bons/{cb}/{langkah}", u=DIRI), langkah)
    if sampai == "approve":
        mdb.uang_keluar_hari.delete_many({"pihak": sup, "aksi": "kontrabon"})   # yang diuji pembayarannya
    return c


def lihat(c):
    a = aku()
    kas = list(mdb.cash_transactions.find({"ref_id": {"$in": c["vb"] + c["cb"]}, "status": {"$ne": "void"}}))
    bon, cbs = list(mdb.vendor_bills.find({"id": {"$in": c["vb"]}}).sort("_id", 1)), list(mdb.contra_bons.find({"id": {"$in": c["cb"]}}).sort("_id", 1))
    return {"sendiri": sum(k["amount"] for k in kas if k.get("created_by") == a["name"]), "kas": sorted(k["amount"] for k in kas),
            "tagihan": [(b["status"], round(b["amount_paid"], 2)) for b in bon], "kontrabon": [(cb["status"], cb.get("approved_by")) for cb in cbs],
            "setuju_sendiri": sum(cb["totals"]["net_payable"] for cb in cbs if cb.get("approved_by") == a["name"]),
            "kunci": sum("saga_lock" in x for x in bon + cbs)}


def bayar(bid, jumlah=SATU):
    return f"/vendor-bills/{bid}/pay", {"amount": jumlah, "paid_at": hari(0), "bank_account_id": REK}


def bayar_cb(cb, jumlah=SATU):
    return f"/contra-bons/{cb}/pay", {"amount": jumlah, "paid_at": hari(0), "bank_account_id": REK}


MATI = {"tagihan": (lambda: dunia(1), lambda c: bayar(c["vb"][0])),
        "kontrabon": (lambda: dunia(1, kontrabon=1), lambda c: bayar_cb(c["cb"][0])),
        "setuju": (lambda: dunia(1, kontrabon=1, sampai="verify"), lambda c: (f"/contra-bons/{c['cb'][0]}/approve", {}))}


def dua_tagihan():
    c = dunia(2)
    return c, bayar(c["vb"][0]), bayar(c["vb"][1])


def tagihan_kontrabon():
    c = dunia(2, kontrabon=1)
    return c, bayar(c["vb"][0]), bayar_cb(c["cb"][0])


def cicil():
    """Satu tagihan Rp 3.000.000 dicicil dua kali bersamaan: cicilannya dijumlah, juga dengan batas per dokumen."""
    c = dunia(1, nilai=3 * JT)
    return c, bayar(c["vb"][0]), bayar(c["vb"][0])


def dua_setuju():
    c = dunia(2, kontrabon=2, sampai="verify")
    return c, (f"/contra-bons/{c['cb'][0]}/approve", {}), (f"/contra-bons/{c['cb'][1]}/approve", {})


def sesudah_batal():
    """Pembayaran pertama dibatalkan rekannya, lalu dua tagihan lain dibayar bersamaan tanpa menunggu: tepat satu yang lolos sendirian."""
    c = dunia(3)
    p = wajib(post(*bayar(c["vb"][2]), u=DIRI), "bayar")["payments"][0]["id"]
    wajib(post(f"/vendor-bills/{c['vb'][2]}/payments/{p}/void", {"notes": "salah rekening"}, u=REKAN), "batal")
    return c, bayar(c["vb"][0]), bayar(c["vb"][1])


BALAP = {f.__name__: f for f in (dua_tagihan, tagihan_kontrabon, cicil, dua_setuju, sesudah_batal)}


def balap(nama, n):
    dua, buruk, hasil = [Server(), Server()], 0, {}
    for p in range(n):
        c, *perintah = BALAP[nama]()
        jawab = [None, None]

        def kirim(i, perintah=perintah, jawab=jawab, tunda=(p % 6) * 0.012):
            time.sleep(tunda if i == p % 2 else 0)
            jawab[i] = dua[i]("POST", *perintah[i], u=DIRI, ent=KSC, key=uid("k"))
        ts = [threading.Thread(target=kirim, args=(i,)) for i in (0, 1)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        z = lihat(c)
        ok = z["sendiri"] <= BATAS and z["setuju_sendiri"] <= max(BATAS, 0 if nama == "dua_setuju" else 9e9) and z["kunci"] == 0 and 200 in [j[0] for j in jawab] \
            and all(j[0] in (200, 403, 409) for j in jawab)
        kalah = next((i for i in (0, 1) if jawab[i][0] == 403), None)
        if ok and kalah is not None:   # yang ditolak tetap bisa dikerjakan rekannya: tidak ada yang terkunci
            r = dua[0]("POST", *perintah[kalah], u=REKAN, ent=KSC, key=uid("k"))
            ok = r[0] == 200
            jawab.append(r)
        buruk += not ok
        k = str([j[0] for j in jawab if j][:3])
        hasil[k] = hasil.get(k, 0) + 1
        if not ok:
            print(f"BURUK {p + 1:2} {[j[0] for j in jawab]} {pendek(z, 700)} {pendek([j[1] for j in jawab], 500)}", flush=True)
    [s.tutup() for s in dua]
    print(f"== balap {nama}: {n} putaran, jawaban {hasil} {'LULUS' if not buruk else str(buruk) + ' BURUK'}", flush=True)
    return buruk


def acak(mode, langkah):
    """Nominal, dokumen, dan orang acak, dua permintaan sekaligus. Dihitung ulang dari kas nyata sesudah tiap langkah."""
    atur(mode)
    rnd, dua, a, buruk, tolak, n_kas, n_diri, puncak = random.Random(14), [Server(), Server()], aku(), 0, 0, 0, 0, 0
    c = {}
    for p in range(langkah):
        if p % 5 == 0:   # dunia baru: pemasok lain, tagihan lain
            if c:
                semua = [k["created_by"] for k in mdb.cash_transactions.find({"ref_id": {"$in": c["vb"]}, "status": {"$ne": "void"}})]
                n_kas, n_diri = n_kas + len(semua), n_diri + semua.count(a["name"])
            c = dunia(3, nilai=3 * JT)
        perintah = [(bayar(rnd.choice(c["vb"]), rnd.choice([100_000, 250_000, 400_000, 600_000, 900_000, 1_100_000])), rnd.choice([DIRI, DIRI, DIRI, REKAN])) for _ in (0, 1)]
        jawab = [None, None]

        def kirim(i, perintah=perintah, jawab=jawab):
            jawab[i] = dua[i]("POST", *perintah[i][0], u=perintah[i][1], ent=KSC, key=uid("k"))
        ts = [threading.Thread(target=kirim, args=(i,)) for i in (0, 1)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        tolak += sum(j[0] == 403 for j in jawab)
        kas = list(mdb.cash_transactions.find({"ref_id": {"$in": c["vb"]}, "status": {"$ne": "void"}, "created_by": a["name"]}))
        per = {}
        for k in kas:
            kunci = c["sup"] if mode == "pemasok_hari" else k["ref_id"]
            per[kunci] = per.get(kunci, 0) + k["amount"]
        puncak = max(puncak, *per.values(), 0)
        if max(per.values(), default=0) > BATAS or not all(j[0] in (200, 400, 403, 409) for j in jawab):
            buruk += 1
            print(f"BURUK {p + 1} {per} {pendek(jawab, 400)}", flush=True)
    [s.tutup() for s in dua]
    print(f"== acak {mode}: {langkah} langkah, {n_kas} pembayaran ({n_diri} oleh pengesahnya), {tolak} ditolak, "
          f"terbanyak oleh pengesahnya {puncak:,.0f} {'LULUS' if not buruk else str(buruk) + ' BURUK'}", flush=True)
    return buruk


if __name__ == "__main__":
    get("/me")
    perintah, pilih = sys.argv[1], sys.argv[2].split(",")
    try:
        if perintah == "balap":
            atur("pemasok_hari")
            buruk = sum(balap(x, int(sys.argv[3]) if sys.argv[3:] else 24) for x in pilih)
        elif perintah == "acak":
            buruk = sum(acak(x, int(sys.argv[3]) if sys.argv[3:] else 40) for x in pilih)
        else:
            atur("pemasok_hari")
            buruk = 0
            for nama in pilih:
                siap, aksi = MATI[nama]
                buruk += tiap_titik(nama, siap, lambda c, aksi=aksi: ("POST", *aksi(c), {"key": f"{nama}-{c['sup']}", "u": DIRI}), lihat,
                                    [int(x) for x in sys.argv[3].split(",")] if sys.argv[3:] else None)
    finally:
        lepas()
    sys.exit(bool(buruk))
