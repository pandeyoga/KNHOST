"""PP-12 — hutang dan nota debit selalu ke pemasok PO-nya dan sebesar yang dilihat, di MongoDB sungguhan dengan dua proses server.
    pemasok_tagihan.py [balap|mati|semua] [ulangan, bawaan 1] [potongan nama]
balap = dua perintah dilepas dengan jeda -250 … +250 ms: ganti pemasok PO x simpan draf tagihan (tidak pernah dua-duanya berhasil), pemasok menerima
retur x tagihan berharga lain, dan dua orang mencatat "pemasok menerima". mati = SIGKILL sebelum tiap tulisan lalu diteruskan; untuk draf tagihan juga
pemasoknya langsung diganti orang lain sebelum diteruskan."""
import sys
import threading
import time

from retur_tagihan import *  # noqa: F403
from retur_tagihan import JEDA, KSC, PRD, SUP, WH, buku, po, retur, setujui, tagih, terkunci, uid

LAIN = uid("sup")
mdb.suppliers.insert_one({"id": LAIN, "name": f"Pengganti {LAIN[-4:]}", "code": LAIN[-8:].upper(), "entity_id": KSC, "status": "active", "is_active": True, "created_at": hari(0)})


def balap2(nama, siap, sah, ulang):
    """`siap()` → (keadaan, kiri, kanan); `sah(keadaan, jawaban)` → "" atau sebab buruknya."""
    dua, buruk, macam = [Server(), Server()], 0, {}
    for _ in range(ulang):
        for jeda in JEDA:
            c, *kerja = siap()
            jawab, pagar = [None, None], threading.Barrier(2)

            def jalan(i, jawab=jawab, pagar=pagar, kerja=kerja, jeda=jeda):
                pagar.wait()
                time.sleep(max(0.0, -jeda if i else jeda))
                jawab[i] = dua[i](*kerja[i])
            ts = [threading.Thread(target=jalan, args=(i,)) for i in (0, 1)]
            [t.start() for t in ts]
            [t.join() for t in ts]
            kode = "/".join(str(j[0]) for j in jawab)
            macam[kode] = macam.get(kode, 0) + 1
            if sebab := sah(c, jawab) or ("kunci tertinggal" if terkunci(c) else "") or ("500" if "500" in kode else ""):
                buruk += 1
                print(f"BURUK {nama} jeda {jeda * 1000:+.0f} ms: {kode} {sebab} {pendek([j[1] for j in jawab], 400)}", flush=True)
    [s.tutup() for s in dua]
    print(f"== {nama}: {'LULUS' if not buruk else f'{buruk} BURUK'} {macam}", flush=True)
    return buruk


# ── Pemasok PO diganti ──
def belum_datang():
    c = po(100)
    mdb.purchase_orders.update_one({"id": c["po"]}, {"$set": {"status": "pending", "version": 1, "items.0.received_qty": 0}})
    mdb.wms_tasks.delete_many({"po_id": c["po"]})
    mdb.inventory_rolls.delete_many({"po_id": c["po"]})
    c["no"] = uid("INV")
    return c


def draf(c):
    m, p, b = tagih(c, 100, c["no"])
    return m, p, {**b, "submit_now": False}


def ganti(c):
    return "POST", f"/purchase-orders/{c['po']}/amend", {"reason": "ganti pemasok", "expected_version": 1, "supplier_id": LAIN}


def salah_pemasok(c):
    milik = mdb.purchase_orders.find_one({"id": c["po"]})["supplier_id"]
    return [b["bill_number"] for b in mdb.vendor_bills.find({"po_id": c["po"], "status": {"$ne": "cancelled"}}) if b["supplier_id"] != milik]


def ganti_x_draf():
    c = belum_datang()
    return c, ganti(c), draf(c)


def sah_ganti(c, jawab):
    if salah := salah_pemasok(c):
        return f"tagihan {salah} atas nama pemasok lama"
    return "" if {j[0] for j in jawab} <= {200, 400, 409} and any(j[0] == 200 for j in jawab) else "tidak ada yang berhasil"


def keadaan_po(c):
    p = mdb.purchase_orders.find_one({"id": c["po"]})
    return {"lama": p["supplier_id"] == SUP, "versi": p["version"], "kunci": terkunci(c), "salah": salah_pemasok(c),
            "tagihan": [(b["status"], b["supplier_id"] == p["supplier_id"]) for b in mdb.vendor_bills.find({"po_id": c["po"]})]}


def draf_mati_lalu_ganti():
    """Mati sebelum tulisan ke-k saat drafnya disimpan; pemasoknya langsung diganti orang lain; baru sesudahnya diteruskan."""
    c = belum_datang()
    _, r, log = bunuh(0, *draf(c))
    wajib(r, "simpan draf")
    buruk = 0
    for k in range(1, len(log) + 1):
        t0, c = kini(), belum_datang()
        bunuh(k, *draf(c))
        a = sehat()(*ganti(c))
        mundurkan(t0, {x.split(".")[0] for x in log} | {"purchase_orders", "vendor_bills"})
        nyalakan_lagi()
        b = sehat()(*ganti(c))
        z = keadaan_po(c)
        if z["salah"] or z["kunci"] or (not z["tagihan"] and z["lama"]):
            buruk += 1
            print(f"BURUK draf mati k={k} {log[k - 1]}: ganti {a[0]}, sesudah diteruskan {b[0]} {z}", flush=True)
    print(f"== draf mati lalu pemasok diganti: {len(log)} titik {'LULUS' if not buruk else f'{buruk} BURUK'}", flush=True)
    return buruk


# ── Pemasok menerima retur ──
def di_pemasok(*roll, ditagih=False):
    """Retur 20 yard lewat pemasok, disetujui 310.800 dan sudah dikirim; `ditagih` = fakturnya lalu sah @ 14.500, jadi nilainya 321.900."""
    c = po(80, *roll)
    x = wajib(post("/purchase-returns", {"po_id": c["po"], "warehouse_id": WH, "submit_now": True, "reason": "cacat", "supplier_flow": True,
                                         "items": [{"product_id": PRD, "quantity": 0, "unit": "yard", "roll_ids": c["roll"][1:], "condition": "damaged"}]}), "retur")
    c["ret"] = [x["id"]]
    wajib(call(*setujui(x["id"])), "setuju")
    wajib(post(f"/purchase-returns/{x['id']}/ship-to-supplier", {"ship_method": "own_fleet"}), "kirim")
    if ditagih:
        wajib(call(*tagihan_mahal(c)), "tagihan")
    return c


def tagihan_mahal(c):
    m, p, b = tagih(c, 100)
    b["items"][0]["price"] = 14_500
    return m, p, b


def terima(c, dilihat, tolak=""):
    return "POST", f"/purchase-returns/{c['ret'][0]}/supplier-accept", {"outcome": "ap_credit", "nilai_dilihat": dilihat,
                                                                       "rejected_rolls": [{"roll_id": tolak, "reason": "tidak cacat"}] if tolak else []}


def terima_x_tagihan():
    c = di_pemasok(20)
    return c, terima(c, 310_800), tagihan_mahal(c)


def dua_terima():
    c = di_pemasok(20, ditagih=True)
    return c, terima(c, 321_900), terima(c, 321_900)


def sah_terima(c, jawab):
    r = mdb.purchase_returns.find_one({"id": c["ret"][0]})
    if jawab[0][0] == 200 and r["grand_total"] != 310_800:
        return f"dibukukan {r['grand_total']}, yang dilihat 310.800"
    if jawab[0][0] == 200:
        return ""
    nota = mdb.journal_entries.count_documents({"source_id": r["id"], "source_type": "purchase_return"})
    lagi = sehat()(*terima(c, r["grand_total"]))   # nilai barunya dilihat, ditekan lagi
    return "" if (jawab[0][0], nota, lagi[0]) == (409, 0, 200) else f"ditolak {jawab[0][0]}, jurnal {nota}, ulang {lagi[0]} {pendek(lagi[1], 200)}"


def sah_dua(c, jawab):
    n = mdb.journal_entries.count_documents({"source_id": c["ret"][0], "source_type": "purchase_return"})
    return "" if sorted(j[0] for j in jawab)[0] == 200 and n == 1 and buku(c)[0] == round(100 * 14_500 * 1.11 - 321_900, 2) else f"jurnal {n}, buku {buku(c)}"


def keadaan_retur(c):
    r = mdb.purchase_returns.find_one({"id": c["ret"][0]})
    return {"buku": buku(c), "retur": (r["supplier_status"], r["grand_total"], r.get("gl_status"), len(r.get("supplier_rejected_rolls") or [])), "kunci": terkunci(c),
            "roll": sorted((x["status"], round(x["length_remaining"], 2)) for x in mdb.inventory_rolls.find({"po_id": c["po"]})),
            "jurnal": mdb.journal_entries.count_documents({"source_id": c["ret"][0]})}


if __name__ == "__main__":
    cara, n, saring = (sys.argv[1:] + ["semua"])[0], int((sys.argv[2:] + ["1"])[0]), (sys.argv[3:] + [""])[0]
    tok("admin")
    buruk = 0
    if cara in ("balap", "semua"):
        for nama, siap, sah in (("ganti pemasok x simpan draf tagihan", ganti_x_draf, sah_ganti), ("pemasok menerima x tagihan berharga lain", terima_x_tagihan, sah_terima),
                                ("pemasok menerima, dua orang", dua_terima, sah_dua)):
            buruk += balap2(nama, siap, sah, n) if saring in nama else 0
    if cara in ("mati", "semua"):
        for nama, siap, aksi, keadaan in (("simpan draf tagihan", belum_datang, draf, keadaan_po), ("ganti pemasok PO", belum_datang, ganti, keadaan_po),
                                          ("pemasok menerima", lambda: di_pemasok(20, ditagih=True), lambda c: terima(c, 321_900), keadaan_retur),
                                          ("pemasok menerima sebagian", lambda: di_pemasok(10, 10, ditagih=True), lambda c: terima(c, 321_900, c["roll"][2]), keadaan_retur)):
            buruk += tiap_titik(nama, siap, lambda c, f=aksi: (*f(c), {}), keadaan) if saring in nama else 0
        buruk += draf_mati_lalu_ganti() if saring in "draf mati lalu pemasok diganti" else 0
    print(f"== {'SEMUA LULUS' if not buruk else f'{buruk} BURUK'}", flush=True)
    sys.exit(bool(buruk))
