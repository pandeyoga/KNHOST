"""PP-12 — retur ke pemasok bersamaan dengan tagihan, retur lain, dan pembatalannya, dan server yang mati di tengah pembukuannya, di MongoDB
sungguhan dengan dua proses server.
    retur_tagihan.py [balap|mati|sela|semua] [ulangan, bawaan 1] [potongan nama]
balap = dua perintah dilepas dengan jeda -250 … +250 ms; yang ditolak 409 ("sedang diproses", atau nilainya sudah lain dari yang
dilihat) ditekan lagi orangnya. Hasilnya harus salah satu dari dua urutan
yang sah. mati = SIGKILL sebelum tiap tulisan, lalu diteruskan. sela = mati, lalu orang lain menagih PO yang sama sebelum diteruskan."""
import sys
import threading
import time
import uuid

from alur import *  # noqa: F403
from mati import Server, bunuh, kini, mundurkan, nyalakan_lagi, pendek, sehat, tiap_titik, tok

KSC, HARGA, JEDA = "ent_ksc", 14_000, (-0.25, -0.12, -0.05, -0.02, -0.008, 0.0, 0.008, 0.02, 0.05, 0.12, 0.25)


def uid(x):
    return f"{x}_rt_{uuid.uuid4().hex[:8]}"


SUP, PRD, WH = uid("sup"), uid("prd"), uid("wh")
mdb.suppliers.insert_one({"id": SUP, "name": f"Pemasok {SUP[-4:]}", "code": SUP[-8:].upper(), "entity_id": KSC, "status": "active", "is_active": True, "created_at": hari(0)})
mdb.products.insert_one({"id": PRD, "sku": PRD[-8:].upper(), "name": "Kain uji", "base_unit": "yard", "status": "active", "created_at": hari(0)})
mdb.warehouses.insert_one({"id": WH, "code": WH[-6:].upper(), "name": "Gudang uji", "roles": ["storage"], "entity_ids": [], "active": True, "is_active": True})


def po(*roll):
    """PO @ Rp 14.000 + PPN 11 %, sudah diterima dalam roll sepanjang `roll`; jurnal terimanya ikut."""
    i, q = uid("po"), sum(roll)
    n, tsk = q * HARGA, uid("tsk")
    mdb.purchase_orders.insert_one({"id": i, "po_number": i.upper(), "entity_id": KSC, "status": "completed", "supplier_id": SUP, "supplier_name": "Pemasok", "warehouse_id": WH,
                                    "tax_mode": "", "ppn_mode": "excluded", "order_discount_percent": 0, "ppn_amount": round(n * .11, 2), "net_subtotal": n, "grand_total": round(n * 1.11, 2),
                                    "total_amount": n, "nilai_tanpa_ppn": True, "created_at": hari(0),
                                    "items": [{"line_id": "L1", "product_id": PRD, "sku": "UJI", "product_name": "Kain uji", "unit": "yard", "quantity": q, "price": HARGA, "line_total": n, "received_qty": q}]})
    mdb.wms_tasks.insert_one({"id": tsk, "flow_type": "inbound", "status": "completed", "po_id": i, "entity_id": KSC, "created_at": hari(-1)})
    mdb.journal_entries.insert_one({"id": uid("je"), "number": uid("JE"), "entity_id": KSC, "status": "posted", "source_type": "goods_receipt", "source_id": tsk, "ref": {"po_id": i}, "date": hari(0),
                                    "created_at": kini(), "total_debit": n, "total_credit": n, "lines": [{"account_code": "1-1300", "debit": n, "credit": 0}, {"account_code": "2-1150", "debit": 0, "credit": n}]})
    rolls = [uid("roll") for _ in roll]
    mdb.inventory_rolls.insert_many([{"id": r, "roll_no": r.upper(), "product_id": PRD, "status": "available", "length_initial": p, "length_remaining": p, "length_reserved": 0, "unit": "yard",
                                      "unit_cost": HARGA, "base_unit_cost": HARGA, "owner_entity_id": KSC, "entity_id": KSC, "warehouse_id": WH, "po_id": i, "grade": "A", "stage": "finished",
                                      "acquired": {"ref_id": i}, "created_at": hari(0)} for r, p in zip(rolls, roll)])
    return {"po": i, "roll": rolls}


def tagih(c, qty, no=""):
    return "POST", "/vendor-bills", {"po_id": c["po"], "supplier_invoice_no": no or uid("INV"), "submit_now": True, "items": [{"product_id": PRD, "po_id": c["po"], "billed_qty": qty}]}


def retur(c, qty, ke=0):
    x = wajib(post("/purchase-returns", {"po_id": c["po"], "warehouse_id": WH, "submit_now": True, "reason": "cacat",
                                         "items": [{"product_id": PRD, "quantity": qty, "unit": "yard", "roll_ids": [c["roll"][ke]], "condition": "damaged"}]}), "retur")
    c.setdefault("ret", []).append(x["id"])
    return x["id"]


def setujui(rid):
    return "POST", f"/purchase-returns/{rid}/approve", {}


def buku(c):
    """(hutang, Barang Belum Ditagih) PO ini dari buku besar, saldo kredit."""
    ids = [d["id"] for k in ("wms_tasks", "vendor_bills", "purchase_returns") for d in mdb[k].find({"po_id": c["po"]}, {"id": 1})]
    out = {"2-1100": 0.0, "2-1150": 0.0}
    for je in mdb.journal_entries.find({"source_id": {"$in": ids}, "status": {"$ne": "void"}}):
        for ln in je["lines"]:
            if ln["account_code"] in out:
                out[ln["account_code"]] += (ln.get("credit") or 0) - (ln.get("debit") or 0)
    return tuple(round(v, 2) for v in out.values())


def terkunci(c):
    return [k for k in ("purchase_orders", "purchase_returns", "vendor_bills") for _ in mdb[k].find({("id" if k == "purchase_orders" else "po_id"): c["po"], "saga_lock": {"$exists": True}}, {"id": 1})]


def tagih_sisanya(c):
    """Orangnya membuka form lagi: tagihannya terisi sebesar yang masih boleh ditagih."""
    sisa = wajib(call("GET", f"/purchase-orders/{c['po']}/billing-context"), "form tagihan")["items"][0]["billable_received"]
    if sisa > 0:
        wajib(call(*tagih(c, sisa)), "tagihan sisa")


def balap(nama, siap, sah, ulang, tuntas=None):
    """`siap()` → (keadaan, perintah kiri, perintah kanan). Yang kalah karena "sedang diproses" ditekan lagi; `tuntas(keadaan)` = langkah
    orangnya sesudah itu."""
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
            for i in (0, 1):
                for _ in range(3):   # "sedang diproses", atau nilainya sudah lain dari yang dilihat (PP-12): nilai barunya dilihat, ditekan lagi
                    if str(jawab[i][0]).endswith("409"):
                        jawab[i] = (f"{jawab[i][0]}>{sehat()(*kerja[i])[0]}", jawab[i][1])
            if tuntas:
                tuntas(c)
            z, kode = buku(c), "/".join(str(j[0]) for j in jawab)
            macam[(kode, z)] = macam.get((kode, z), 0) + 1
            if z not in sah or terkunci(c) or "500" in kode:
                buruk += 1
                print(f"BURUK {nama} jeda {jeda * 1000:+.0f} ms: {kode} hutang, belum ditagih = {z}; sah {sah}; kunci tertinggal {terkunci(c)} {pendek([j[1] for j in jawab], 300) if '500' in kode else ''}", flush=True)
    [s.tutup() for s in dua]
    print(f"== {nama}: {'LULUS' if not buruk else f'{buruk} BURUK'} {macam}", flush=True)
    return buruk


def _ditagih(*roll, qty=None):
    c = po(*roll)
    c["bill"] = wajib(call(*tagih(c, qty or sum(roll))), "tagihan")["id"]
    return c


def retur_x_tagihan():
    c = po(100)
    return c, setujui(retur(c, 10)), tagih(c, 100)


def retur_40_x_tagihan(kiri_tagihan=False):
    def f():
        c = po(60, 40)
        a, b = setujui(retur(c, 40, 1)), tagih(c, 100)
        return (c, b, a) if kiri_tagihan else (c, a, b)
    return f


def retur_x_retur():
    c = _ditagih(60, 60, qty=100)   # 20 yard belum ditagih
    a, b = retur(c, 60), retur(c, 60, 1)
    return c, setujui(a), setujui(b)


def retur_x_batal_tagihan():
    c = _ditagih(100)
    return c, setujui(retur(c, 10)), ("POST", f"/vendor-bills/{c['bill']}/cancel", {"notes": "salah catat"})


def batal_retur_x_retur():
    c = _ditagih(60, 60, qty=100)
    a, b = retur(c, 60), retur(c, 60, 1)
    wajib(call(*setujui(a)), "retur pertama")
    return c, ("POST", f"/purchase-returns/{a}/reverse", {"reason": "salah"}), setujui(b)


def batal_retur_x_tagihan():
    c = po(100)
    a = retur(c, 10)
    wajib(call(*setujui(a)), "retur pertama")
    return c, ("POST", f"/purchase-returns/{a}/reverse", {"reason": "salah"}), tagih(c, 100)


def setujui_dua_orang():
    """Harga di luar batas, menunggu; lalu 10 yard diretur: tidak boleh menjadi hutang, siapa pun yang menekan."""
    c = po(100)
    m, p, b = tagih(c, 100)
    b["items"][0]["price"] = 16_000
    x = wajib(call(m, p, b), "menunggu")
    mdb.vendor_bills.update_one({"id": x["id"]}, {"$set": {"created_by_id": "orang_lain"}})
    wajib(call(*setujui(retur(c, 10))), "retur")
    s = ("POST", f"/vendor-bills/{x['id']}/approve", {})
    return c, s, s


def keadaan(c):
    rs = [mdb.purchase_returns.find_one({"id": i}) for i in c.get("ret", [])]
    bs = list(mdb.vendor_bills.find({"po_id": c["po"]}))
    return {"buku": buku(c), "retur": [(r["status"], r.get("grand_total"), r.get("ap_basis"), r.get("gl_status"), bool(r.get("reversed"))) for r in rs],
            "tagihan": [(b["status"], b.get("gl_status"), b.get("void_gl_status")) for b in bs], "kunci": terkunci(c),
            "roll": sorted(round(x["length_remaining"], 2) for x in mdb.inventory_rolls.find({"po_id": c["po"], "status": {"$ne": "returned_supplier"}})),
            "jurnal": mdb.journal_entries.count_documents({"source_id": {"$in": [*c.get("ret", []), *(b["id"] for b in bs)]}})}


def _siap(*roll, qty=None, retur_=0, setuju=False):
    def f():
        c = _ditagih(*roll, qty=qty) if qty else po(*roll)
        retur(c, retur_)
        if setuju:
            wajib(call(*setujui(c["ret"][0])), "retur")
        return c
    return f


TITIK = {   # nama → (siapkan, perintah)
    "bukukan retur yang sebagian belum ditagih": (_siap(100, qty=60, retur_=100), lambda c: (*setujui(c["ret"][0]), {})),
    "bukukan retur sebagian roll, sudah ditagih": (_siap(100, qty=100, retur_=30), lambda c: (*setujui(c["ret"][0]), {})),
    "bukukan retur yang belum ditagih": (_siap(100, retur_=10), lambda c: (*setujui(c["ret"][0]), {})),
    "batalkan retur": (_siap(100, qty=60, retur_=100, setuju=True), lambda c: ("POST", f"/purchase-returns/{c['ret'][0]}/reverse", {"reason": "salah"}, {})),
    "batalkan tagihan": (_siap(100, qty=100, retur_=10), lambda c: ("POST", f"/vendor-bills/{c['bill']}/cancel", {"notes": "salah"}, {})),
}


def sela(nama, siap, aksi, tagihan, sah):
    """Mati sebelum tulisan ke-k; orang lain langsung menagih PO itu; baru sesudahnya diteruskan dan yang ditolak menekan lagi."""
    c = siap()
    _, r, log = bunuh(0, *aksi(c)[:3])
    wajib(r, nama)
    buruk = 0
    for k in range(1, len(log) + 1):
        t0, c = kini(), siap()
        bunuh(k, *aksi(c)[:3])
        no = uid("SELA")
        a = sehat()(*tagih(c, tagihan, no))
        mundurkan(t0, {x.split(".")[0] for x in log} | {"purchase_orders", "purchase_returns", "vendor_bills"})
        nyalakan_lagi()
        b = sehat()(*aksi(c)[:3])
        t = sehat()(*tagih(c, tagihan, no)) if a[0] == 409 else a
        z = buku(c)
        if z not in sah or terkunci(c):
            buruk += 1
            print(f"BURUK {nama} k={k} {log[k - 1]}: tagihan {a[0]}>{t[0]}, ulang {b[0]}; buku {z}, sah {sah}, kunci {terkunci(c)}", flush=True)
    print(f"== sela {nama}: {len(log)} titik {'LULUS' if not buruk else f'{buruk} BURUK'}", flush=True)
    return buruk


if __name__ == "__main__":
    cara, n, saring = (sys.argv[1:] + ["semua"])[0], int((sys.argv[2:] + ["1"])[0]), (sys.argv[3:] + [""])[0]
    tok("admin")
    N, PENUH = HARGA * 1.11, 1_554_000.0
    buruk = 0
    if cara in ("balap", "semua"):
        SISA = {(round(60 * HARGA * 1.11, 2), 0.0)}
        for nama, siap, sah, *tuntas in (
                ("retur 40 x tagihan 100, sisanya ditagih", retur_40_x_tagihan(), SISA, tagih_sisanya),
                ("tagihan 100 x retur 40, sisanya ditagih", retur_40_x_tagihan(True), SISA, tagih_sisanya),
                ("retur x tagihan", retur_x_tagihan, {(1_398_600.0, 0.0), (0.0, 1_260_000.0)}),
                ("retur x retur", retur_x_retur, {(0.0, 0.0)}),
                ("retur x batal tagihan", retur_x_batal_tagihan, {(-155_400.0, 1_400_000.0), (0.0, 1_260_000.0)}),
                ("batal retur x retur", batal_retur_x_retur, {(621_600.0, 280_000.0), (932_400.0, 0.0)}),
                ("batal retur x tagihan", batal_retur_x_tagihan, {(PENUH, 0.0), (0.0, 1_400_000.0)}),
                ("setujui tagihan yang melebihi, dua orang", setujui_dua_orang, {(0.0, 1_260_000.0)})):
            buruk += balap(nama, siap, sah, n, *tuntas) if saring in nama else 0
    if cara in ("mati", "semua"):
        for nama, (siap, aksi) in TITIK.items():
            buruk += tiap_titik(nama, siap, lambda c, f=aksi: (*f(c)[:3], {}), keadaan) if saring in nama else 0
    if cara in ("sela", "semua"):
        buruk += sela("bukukan retur 10 x tagihan 100", _siap(100, retur_=10), TITIK["bukukan retur yang belum ditagih"][1], 100, {(1_398_600.0, 0.0), (0.0, 1_260_000.0)})
        buruk += sela("batalkan retur 10 x tagihan 100", _siap(100, retur_=10, setuju=True), TITIK["batalkan retur"][1], 100, {(PENUH, 0.0), (0.0, 1_400_000.0)})
    print(f"== {'SEMUA LULUS' if not buruk else f'{buruk} BURUK'}", flush=True)
    sys.exit(bool(buruk))
