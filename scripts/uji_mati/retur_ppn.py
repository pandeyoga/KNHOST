"""PP-07 — PPN PO yang berganti bersamaan dengan penerimaannya, dan nilai retur beli, di MongoDB sungguhan.
    retur_ppn.py terima [putaran, bawaan 12] [ms]   revisi dasar PPN dilepas serentak dengan "Selesaikan penerimaan": satu yang menang
    retur_ppn.py lama|tanpa [mati|k,k,…]            retur PO lama yang sudah termasuk PPN | retur tanpa PO dan tanpa biaya roll:
                                                    dua penyetuju serentak, lalu (bila disebut) server mati sebelum tiap tulisan
Harapan: barang selalu dinilai menurut dasar PPN PO yang akhirnya berlaku, dan nota debit sebesar yang dibayar."""
import sys
import threading
import time
import uuid

from alur import *  # noqa: F403
from mati import tiap_titik

KSC = "ent_ksc"
WH = mdb.warehouses.find_one({"code": "WH-JKT"})
ks = None if sys.argv[2:] == ["mati"] or not sys.argv[2:] or sys.argv[1] == "terima" else [int(x) for x in sys.argv[2].split(",")]


def uid(x):
    return f"{x}_rp_{uuid.uuid4().hex[:8]}"


SUP = uid("sup")
mdb.suppliers.insert_one({"id": SUP, "name": f"Pemasok uji {SUP[-4:]}", "code": SUP[-8:].upper(), "entity_id": KSC, "status": "active", "status_pkp": "pkp", "created_at": hari(0)})


def barang():
    p = uid("prd")
    mdb.products.insert_one({"id": p, "sku": p[-8:].upper(), "name": f"Kain uji {p[-4:]}", "base_unit": "yard", "price": 95000, "grade": "A", "status": "active", "lifecycle": "produksi",
                             "stage": "finished", "created_at": hari(0)})
    return p


def serentak(*kerja, tunda=(0.0, 0.0)):
    hasil, palang = [None] * len(kerja), threading.Barrier(len(kerja))

    def jalan(i, f):
        palang.wait()
        time.sleep(tunda[i])
        hasil[i] = f()
    benang = [threading.Thread(target=jalan, args=(i, f)) for i, f in enumerate(kerja)]
    [b.start() for b in benang]
    [b.join() for b in benang]
    return hasil


# ── Penerimaan melawan revisi dasar PPN ──
def terima(putaran, ms):
    buruk, menang = 0, {"revisi": 0, "terima": 0}
    for i in range(putaran):
        p = barang()
        po = wajib(post("/purchase-orders", {"supplier_id": SUP, "warehouse_id": WH["id"], "entity_id": KSC, "price_includes_ppn": False, "expected_delivery_date": hari(3),
                                             "items": [{"product_id": p, "quantity": 100, "unit": "yard", "price": 111000, "expected_grade": "A"}]}), "PO")
        if po["status"] == "waiting_approval":
            wajib(post(f"/purchase-orders/{po['id']}/approve", {}), "setuju")
        t = pindai_terima(po, 100)
        v = mdb.purchase_orders.find_one({"id": po["id"]})["version"]
        jeda = (i // 2) * ms / 1000
        a, b = serentak(lambda: post(f"/inbound/tasks/{t}/complete", {"dye_lot": "UM", "grade": "A"}),
                        lambda: post(f"/purchase-orders/{po['id']}/amend", {"reason": "dasar PPN", "expected_version": v, "price_includes_ppn": True}),
                        tunda=(0.0, jeda) if i % 2 else (jeda, 0.0))
        if a[0] != 200:   # kalah lebih dulu: diselesaikan lagi sesudah revisinya
            a = post(f"/inbound/tasks/{t}/complete", {"dye_lot": "UM", "grade": "A"})
        kini = mdb.purchase_orders.find_one({"id": po["id"]})
        harap = 100000.0 if kini["price_includes_ppn"] else 111000.0
        biaya = {round(r.get("unit_cost") or r.get("base_unit_cost") or 0) for r in mdb.inventory_rolls.find({"grn_task_id": t})}
        je = [j["total_debit"] for j in mdb.journal_entries.find({"source_id": t, "status": {"$ne": "void"}})]
        menang["revisi" if b[0] == 200 else "terima"] += 1
        ok = a[0] == 200 and kini["price_includes_ppn"] == (b[0] == 200) and b[0] in (200, 400, 409) and biaya == {round(harap)} and je == [harap * 100]
        buruk += not ok
        print(f"{'OK ' if ok else 'BURUK'} {i + 1:2} terima {a[0]} revisi {b[0]} dasar {'termasuk' if kini['price_includes_ppn'] else 'belum'} biaya {sorted(biaya)} jurnal {je}"
              + ("" if ok else f" {str(a[1])[:200]} {str(b[1])[:200]}"), flush=True)
    print(f"== terima melawan revisi PPN: menang {menang} {'LULUS' if not buruk else str(buruk) + ' BURUK'}", flush=True)
    return buruk


# ── Retur ──
def po_lama(p, **isi):
    i = uid("po")
    mdb.purchase_orders.insert_one({"id": i, "po_number": f"KSC/PO-{i[-6:]}", "po_type": "standard", "supplier_id": SUP, "supplier_name": "Pemasok uji", "entity_id": KSC, "status": "completed",
                                    "warehouse_id": WH["id"], "amount_paid": 0.0, "returned_amount": 0.0, "created_at": hari(-20), "updated_at": hari(-20), "timeline": [], **isi})
    return i


def rol(p, panjang, **isi):
    i = uid("roll")
    mdb.inventory_rolls.insert_one({"id": i, "roll_no": i[-8:], "product_id": p, "owner_entity_id": KSC, "ownership_type": "internal", "warehouse_id": WH["id"], "status": "available", "unit": "yard",
                                    "length_initial": panjang, "length_remaining": panjang, "length_reserved": 0, "grade": "A", "supplier_id": SUP, "created_at": hari(-19), "updated_at": hari(-19), **isi})
    return i


def siap_lama():
    """111.000 sudah termasuk PPN, diskon 10%, dinilai cara lama (beserta PPN-nya): 40 yard = 3.996.000."""
    p = barang()
    po = po_lama(p, price_includes_ppn=True, ppn_mode="included", ppn_rate=11, net_subtotal=9_990_000, dpp=9_000_000, ppn_amount=990_000, total_amount=11_100_000, grand_total=9_990_000,
                 outstanding=9_990_000, items=[{"product_id": p, "sku": "X", "quantity": 100, "unit": "yard", "price": 111000, "discount_percent": 10, "received_qty": 100}])
    return {"p": p, "po": po, "nota": 3_996_000, **_retur(p, po, rol(p, 40, unit_cost=99900, po_id=po))}


def siap_tanpa():
    """Roll tanpa biaya, returnya tidak menyebut PO: harga beli terakhir 50.000 diskon 10% = 1.800.000 untuk 40 yard."""
    p = barang()
    po_lama(p, tax_mode="non_ppn", ppn_mode="excluded", items=[{"product_id": p, "sku": "X", "quantity": 100, "unit": "yard", "price": 50000, "discount_percent": 10, "received_qty": 100}])
    return {"p": p, "po": "", "nota": 1_800_000, **_retur(p, "", rol(p, 40))}


def _retur(p, po, r):
    d = wajib(post("/purchase-returns", {"supplier_id": SUP, "po_id": po, "warehouse_id": WH["id"], "entity_id": KSC, "submit_now": True, "reason": "cacat",
                                         "items": [{"product_id": p, "quantity": 0, "unit": "yard", "reason": "cacat", "roll_ids": [r]}]}), "retur")
    return {"id": d["id"], "roll": r}


def lihat(c):
    d, r = mdb.purchase_returns.find_one({"id": c["id"]}), mdb.inventory_rolls.find_one({"id": c["roll"]})
    je = list(mdb.journal_entries.find({"source_id": c["id"], "status": {"$ne": "void"}}))
    po = mdb.purchase_orders.find_one({"id": c["po"]}) or {}
    return {"retur": (d["status"], d["grand_total"] == c["nota"], bool(d.get("debit_note_number")), d.get("gl_status"), "saga_lock" in d), "roll": (r["status"], r["length_remaining"]),
            "jurnal": sorted((ln["account_code"], ln.get("debit") or 0, ln.get("credit") or 0) for j in je for ln in j["lines"]), "berapa": len(je), "po": po.get("returned_amount"),
            "mutasi": mdb.inventory_movements.count_documents({"ref_id": c["id"], "movement_type": "return_out"})}


def retur(jenis):
    siap, buruk, patokan = {"lama": siap_lama, "tanpa": siap_tanpa}[jenis], 0, None
    for i in range(4):   # dua penyetuju serentak
        c = siap()
        jawab = serentak(*[lambda: post(f"/purchase-returns/{c['id']}/approve", {"notes": "ok"})] * 2, tunda=(0.0, i * 0.02))
        z = lihat(c)
        patokan = patokan or z
        ok = z == patokan and z["retur"][:3] == ("approved", True, True) and z["berapa"] == 1 and z["mutasi"] == 1 and sorted(j[0] for j in jawab)[0] == 200
        buruk += not ok
        print(f"{'OK ' if ok else 'BURUK'} {i + 1} {[j[0] for j in jawab]} {z if not ok or not i else ''}", flush=True)
    print(f"== dua penyetuju retur {jenis}: {'LULUS' if not buruk else str(buruk) + ' BURUK'}", flush=True)
    if sys.argv[2:]:
        buruk += tiap_titik(f"retur {jenis}", siap, lambda c: ("POST", f"/purchase-returns/{c['id']}/approve", {"notes": "ok"}, {}), lihat, ks)
    return buruk


if sys.argv[1] == "terima":
    sys.exit(bool(terima(int(sys.argv[2]) if sys.argv[2:] else 12, int(sys.argv[3]) if sys.argv[3:] else 15)))
sys.exit(bool(retur(sys.argv[1])))
