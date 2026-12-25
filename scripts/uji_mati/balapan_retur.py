"""P1-A (IC1) — dua orang bersamaan pada retur antar-PT, di MongoDB sungguhan: satu roll hanya punya satu nasib.
    balapan_retur.py [ulangan, bawaan 4]
Tiap babak: dua permintaan dilepas serentak ke server yang sama, lalu keadaannya dicocokkan dengan siapa yang menang. Babak genap
memberi salah satunya awalan pendek (`JEDA`), supaya kedua urutan pemenang ikut diuji."""
import sys
import threading
import time

import antar_pt as ap
from alur import *  # noqa: F403

ap.BERHARGA, ap.GUDANG = True, "wh_ba26a6c240bc"   # di gudang ini ada barang penjual yang juga dijual PT pembeli
JUAL, BELI = ap.JUAL, ap.BELI


JEDA = [0.0, 0.0]


def serentak(*kerja):
    """Semua dilepas dari satu palang. → jawaban menurut urutan `kerja`."""
    hasil, palang = [None] * len(kerja), threading.Barrier(len(kerja))

    def jalan(i, f):
        palang.wait()
        time.sleep(JEDA[i])
        hasil[i] = f()
    benang = [threading.Thread(target=jalan, args=(i, f)) for i, f in enumerate(kerja)]
    [b.start() for b in benang]
    [b.join() for b in benang]
    return hasil


def roll(i):
    return mdb.inventory_rolls.find_one({"id": i}, {"_id": 0})


def retur(c):
    return ap.ict(c["rp"], "interco_returns", "return_pair_id")["returner"]


def ditahan(c):
    """Roll yang ditahan retur ini, dan jumlahnya persis yang diretur."""
    d = retur(c)
    rs = list(mdb.inventory_rolls.find({"reserved_ref.id": d.get("tahanan_transfer_id") or "-", "status": "reserved"}))
    return {r["id"] for r in rs}, round(sum(r["length_remaining"] for r in rs), 2) == round(sum(i["quantity"] for i in d["items"]), 2)


def jurnal(c):
    return sorted(j["source_id"].split(":", 1)[1] for j in mdb.journal_entries.find(
        {"source_type": "interco_return", "source_id": {"$regex": f"^{c['rp']}:"}, "status": {"$ne": "void"}}))


def pesan(i):
    return lambda: post("/sales-orders", badan_so([roll(i)], ent=BELI), ent=BELI)


def jual_setuju():
    c = ap.diretur_pilih(setuju=False)
    # roll pendek diretur utuh, supaya yang diperebutkan persis satu roll
    wajib(post(f"/interco/returns/{c['r']}/ganti-roll", {"items": [{"product_id": c["barang"], "roll_ids": [c["baru"]]}]}, ent=BELI), "ganti roll draf")
    so, st = serentak(pesan(c["baru"]), lambda: post(f"/interco/returns/{c['r']}/approve", {}, u="manager", ent=JUAL))
    r, d = roll(c["baru"]), retur(c)
    if st[0] == 200:
        ids, pas = ditahan(c)
        return so[0] != 200 and d["status"] == "approved" and ids == {c["baru"]} and pas and jurnal(c) == ["buyer", "seller"], so, st
    return so[0] == 200 and st[0] == 409 and d["status"] == "draft" and jurnal(c) == [] and (r.get("reserved_ref") or {}).get("id") == so[1]["id"], so, st


def jual_ganti():
    c = ap.diretur_pilih(tugas=True)
    so, gt = serentak(pesan(c["baru"]), lambda: post(f"/interco/returns/{c['r']}/ganti-roll", {"items": [{"product_id": c["barang"], "roll_ids": [c["baru"]]}]}, ent=BELI))
    ids, pas = ditahan(c)
    hidup = mdb.warehouse_transfers.count_documents({"id": c["tr"], "status": "waiting_approval"})
    if gt[0] == 200:
        return so[0] != 200 and ids == {c["baru"]} and pas and not hidup, so, gt
    return so[0] == 200 and gt[0] == 409 and c["baru"] not in ids and pas and hidup == 1, so, gt


def batal_kirim():
    c = ap.diretur_pilih(tugas=True)
    b, k = serentak(lambda: post(f"/interco/returns/{c['r']}/cancel", {"reason": "uji balapan batal"}, ent=BELI),
                    lambda: post(f"/transfers/{c['tr']}/approve", ap.SETUJU, ent=BELI))
    d, t = retur(c), mdb.warehouse_transfers.find_one({"id": c["tr"]})
    asal = ap.ict(c["p"])["seller"]
    if b[0] == 200:
        return (k[0] != 200 and d["status"] == "cancelled" and t["status"] == "cancelled" and not asal["returned_amount"]
                and jurnal(c) == ["buyer", "buyer:reversal", "seller", "seller:reversal"]
                and not mdb.inventory_rolls.count_documents({"reserved_ref.id": c["tr"]})), b, k
    return k[0] == 200 and d["status"] == "completed" and t["status"] == "completed" and "buyer:reversal" not in jurnal(c), b, k


def batal_refund():
    c = ap.diretur(True)
    c["r"], c["rp"] = retur(c)["id"], c["rp"]
    b, f = serentak(lambda: post(f"/interco/returns/{c['r']}/cancel", {"reason": "uji balapan batal"}, ent=BELI),
                    lambda: post("/interco/refunds", {"payer_entity_id": JUAL, "payee_entity_id": BELI, "transactions": [{"interco_id": c["s"]}],
                                                      "method": "transfer"}, ent=JUAL, key="bl" + c["s"]))
    d, asal = retur(c), ap.ict(c["p"])
    dibayar = {round(x.get("refund_paid") or 0, 2) for x in asal.values()}
    if b[0] == 200:
        return f[0] != 200 and d["status"] == "cancelled" and dibayar == {0} and asal["seller"]["status"] == "settled", b, f
    return f[0] == 200 and d["status"] == "approved" and dibayar == {round(d["grand_total"], 2)}, b, f


buruk = 0
for nama, babak, lambat in (("jual x setuju", jual_setuju, 1), ("jual x ganti roll", jual_ganti, 1), ("batal x kirim", batal_kirim, 1),
                            ("batal x kembalikan dana", batal_refund, 0)):   # `lambat` = yang biasanya menang
    menang = []
    for ke in range(int(sys.argv[1]) if sys.argv[1:] else 4):
        JEDA[:] = [0.0, 0.0]
        JEDA[lambat] = 0.6 if ke % 2 else 0.0
        ok, a, b = babak()
        menang.append(f"{a[0]}/{b[0]}")
        if not ok:
            buruk += 1
            print(f"BURUK {nama}: {pendek(a, 400)} | {pendek(b, 400)}", flush=True)
    kunci = sum(mdb[k].count_documents({"saga_lock.action": {"$regex": "^interco"}}) for k in ("interco_returns", "interco_transactions"))
    print(f"{nama}: {' '.join(menang)} · kunci tertinggal {kunci}", flush=True)
sys.exit(bool(buruk))
