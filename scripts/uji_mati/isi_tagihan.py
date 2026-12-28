"""PP-12 — tagihan pemasok dicatat dua orang bersamaan, dan proses yang mati di antara tagihan dan jurnalnya, di MongoDB sungguhan.
    isi_tagihan.py [ulangan, bawaan 4] [mati|k,k,…]     "mati" = semua titik mati, setelah balapannya
Tiap babak dua permintaan dilepas serentak ke server yang sama. Harapan: satu nomor faktur satu tagihan (huruf dan tanda baca tidak membedakan),
barang yang sama tidak ditagih dua kali, faktur untuk beberapa PO tidak saling menunggu, dan tidak ada kunci yang tertinggal."""
import sys
import threading
import time
import uuid

from alur import *  # noqa: F403
from mati import tiap_titik

KSC, JEDA = "ent_ksc", [0.0, 0.0]


def uid(x):
    return f"{x}_it_{uuid.uuid4().hex[:8]}"


SUP, VEN, PRD, WH, CMP = uid("sup"), uid("ven"), uid("prd"), uid("wh"), uid("cmp")
_dasar = {"entity_id": KSC, "status": "active", "is_active": True, "npwp": "01.234.567.8-999.000", "created_at": hari(0)}
mdb.suppliers.insert_one({"id": SUP, "name": f"Pemasok {SUP[-4:]}", "code": SUP[-8:].upper(), **_dasar})
mdb.suppliers.insert_one({"id": VEN, "name": f"Vendor {VEN[-4:]}", "code": VEN[-8:].upper(), **_dasar, "entity_id": "all", "vendor_kind": "non_produk"})
mdb.products.insert_one({"id": PRD, "sku": PRD[-8:].upper(), "name": "Kain uji", "base_unit": "meter", "status": "active", "created_at": hari(0)})
mdb.warehouses.insert_one({"id": WH, "code": WH[-6:].upper(), "name": "Gudang uji", "roles": ["storage"], "entity_ids": [], "active": True, "is_active": True})
mdb.mkt_campaigns.insert_one({"id": CMP, "name": "Kampanye uji", "entity_id": KSC, "status": "active", "budget": 0, "created_at": hari(0)})
wajib(call("PUT", "/config/values", {"items": [{"key": "tagihan_biaya.aktif", "value": True, "scope_type": "entity", "scope_id": KSC, "reason": "uji"}]}), "sakelar")


def serentak(*kerja):
    hasil, palang = [None] * len(kerja), threading.Barrier(len(kerja))

    def jalan(i, f):
        palang.wait()
        time.sleep(JEDA[i])
        hasil[i] = f()
    benang = [threading.Thread(target=jalan, args=(i, f)) for i, f in enumerate(kerja)]
    [b.start() for b in benang]
    [b.join() for b in benang]
    return hasil


def po(diterima=100, harga=10_000):
    i, n = uid("po"), diterima * harga
    mdb.purchase_orders.insert_one({"id": i, "po_number": i.upper(), "entity_id": KSC, "status": "approved", "supplier_id": SUP, "supplier_name": "Pemasok",
                                    "warehouse_id": WH, "tax_mode": "", "ppn_mode": "excluded", "order_discount_percent": 0, "ppn_amount": round(n * .11, 2),
                                    "grand_total": round(n * 1.11, 2), "total_amount": n, "created_at": hari(0),
                                    "items": [{"line_id": "L1", "product_id": PRD, "sku": "UJI", "product_name": "Kain uji", "unit": "meter", "quantity": diterima,
                                               "price": harga, "line_total": n, "received_qty": diterima}]})
    return i


def isi(pos, nomor, qty=100):
    return {"po_id": pos[0], "supplier_invoice_no": nomor, "submit_now": True, "items": [{"product_id": PRD, "po_id": p, "billed_qty": qty} for p in pos]}


def tagih(pos, nomor, qty=100):
    return lambda: post("/vendor-bills", isi(pos, nomor, qty))


def beres(pos):
    """Kunci lepas, dan yang ditagih tidak melebihi yang diterima di tiap PO."""
    for p in pos:
        d = mdb.purchase_orders.find_one({"id": p})
        n = sum(i["billed_qty"] for b in mdb.vendor_bills.find({"po_ids": p, "status": {"$in": ["posted", "pending_approval"]}}) for i in b["items"] if i["po_id"] == p)
        if "saga_lock" in d or n > d["items"][0]["received_qty"]:
            return False
    return True


def satu_menang(a, b):
    return sorted([a[0], b[0]]) == [200, 409]


def nomor_sama_dua_po():
    p, no = [po(), po()], uid("INV").upper()
    a, b = serentak(tagih(p[:1], no), tagih(p[1:], no.lower().replace("_", "/")))
    return satu_menang(a, b) and mdb.vendor_bills.count_documents({"po_ids": {"$in": p}}) == 1 and beres(p), a, b


def sisa_sama():
    p = [po()]
    a, b = serentak(tagih(p, uid("A"), 80), tagih(p, uid("B"), 80))
    return [a[0], b[0]].count(200) == 1 and beres(p), a, b


def dua_faktur_bersilang():
    p = [po(), po()]
    a, b = serentak(tagih(p, uid("A"), 60), tagih(p[::-1], uid("B"), 60))
    return [a[0], b[0]].count(200) == 1 and beres(p), a, b


def selisih_dipecah():
    """Lima faktur @ +5 % (Rp 250.000 tiap faktur) atas satu PO; dua terakhir serentak (yang kalah cepat mengulang). Batasnya Rp 1.000.000 per PO: tepat satu yang menunggu."""
    p = po(300, 100_000)

    def naik(no):
        return lambda: post("/vendor-bills", {**isi([p], no), "items": [{"product_id": PRD, "po_id": p, "billed_qty": 50, "price": 105_000}]})
    for _ in range(3):
        wajib(naik(uid("P"))(), "faktur pecahan")
    na, nb = uid("P"), uid("P")
    a, b = serentak(naik(na), naik(nb))
    a, b = (naik(na)() if a[0] == 409 else a), (naik(nb)() if b[0] == 409 else b)   # "sedang diproses": diulang orangnya
    return [a[0], b[0]] == [200, 200] and sorted([a[1]["status"], b[1]["status"]]) == ["pending_approval", "posted"] and beres([p]), a, b


def biaya(no):
    return lambda: post("/expense-bills", {"vendor_id": VEN, "supplier_invoice_no": no, "lines": [{"description": "Uji", "expense_account_code": "6-4100", "amount": 1000}]})


def kampanye(no):
    return lambda: post(f"/marketing/campaigns/{CMP}/vendor-bills", {"supplier_id": VEN, "supplier_invoice_no": no, "description": "Uji iklan", "amount": 1000})


def nomor_sama(kiri, kanan, koleksi="vendor_bills"):
    def babak():
        no = uid("LINTAS").upper()
        a, b = serentak(kiri(no), kanan(no.lower().replace("_", "-")))
        return satu_menang(a, b) and mdb[koleksi].count_documents({"nomor_kunci": no.replace("_", "")}) == 1, a, b
    return babak


def biaya_masuk(no):
    p = po()
    mdb.inventory_rolls.insert_one({"id": uid("roll"), "roll_no": uid("LC"), "product_id": PRD, "status": "available", "length_initial": 100, "length_remaining": 100,
                                    "unit_cost": 10_000, "base_unit_cost": 10_000, "unit": "meter", "owner_entity_id": KSC, "warehouse_id": WH, "acquired": {"ref_id": p}})
    return lambda: post("/landed-costs", {"po_ids": [p], "supplier_id": VEN, "supplier_invoice_no": no, "ppn_amount": 110, "cost_lines": [{"amount": 1000}]})


def unduhan_per_po():
    """Unduhan Pesanan Pembelian (agregasi MongoDB) dan ringkasan di PO membagi faktur gabungan dengan angka yang sama."""
    p = [po(), po(harga=9_999), po(diterima=33, harga=1_234)]
    b = wajib(post("/vendor-bills", {**isi(p, uid("G")), "items": [{"product_id": PRD, "po_id": i, "billed_qty": q} for i, q in zip(p, (100, 100, 33))]}), "faktur tiga PO")
    baris = wajib(post("/export-center/preview", {"dataset": "purchase_orders", "columns": ["po_number", "billed_total", "outstanding"], "limit": 10,
                                                "filter": {"op": "and", "items": [{"field": "po_number", "cmp": "in", "value": [i.upper() for i in p]}]}}), "unduhan")["rows"]
    unduh = {r["po_number"].lower(): (r["billed_total"], r["outstanding"]) for r in baris}
    ringkas = {i: mdb.purchase_orders.find_one({"id": i})["billed_total"] for i in p}
    ok = all(abs(unduh[i][0] - ringkas[i]) <= 0.011 and unduh[i][0] == unduh[i][1] for i in p) and round(sum(ringkas.values()), 2) == b["grand_total"]
    print(f"unduhan per PO: {'sama' if ok else f'BURUK {unduh} {ringkas}'}", flush=True)
    return not ok


buruk = unduhan_per_po()
for nama, babak in (("nomor sama, dua PO", nomor_sama_dua_po), ("sisa barang yang sama", sisa_sama), ("dua faktur bersilang di dua PO", dua_faktur_bersilang),
                    ("selisih dipecah ke banyak faktur", selisih_dipecah),
                    ("nomor sama, biaya x kampanye", nomor_sama(biaya, kampanye)), ("nomor sama, biaya masuk", nomor_sama(biaya_masuk, biaya_masuk, "landed_cost_vouchers"))):
    menang = []
    for ke in range(int(sys.argv[1]) if sys.argv[1:] else 4):
        JEDA[:] = [0.05 if ke % 4 == 2 else 0.0, 0.05 if ke % 4 == 3 else 0.0]
        ok, a, b = babak()
        menang.append(f"{a[0]}/{b[0]}")
        if not ok:
            buruk += 1
            print(f"BURUK {nama}: {pendek(a, 400)} | {pendek(b, 400)}", flush=True)
    print(f"{nama}: {' '.join(menang)}", flush=True)


def buku(ids):
    out = {}
    for je in mdb.journal_entries.find({"source_id": {"$in": ids}, "status": {"$ne": "void"}}):
        for ln in je["lines"]:
            k = f"{je['source_type']} {ln['account_code']}"
            out[k] = round(out.get(k, 0) + (ln.get("debit") or 0) - (ln.get("credit") or 0), 2)
    return dict(sorted(out.items()))


def lihat_po(c):
    bs = list(mdb.vendor_bills.find({"supplier_invoice_no": c["no"]}))
    return {"tagihan": [(b["status"], b["grand_total"], b.get("gl_status"), "saga_lock" in b) for b in bs], "buku": buku([b["id"] for b in bs]),
            "po": [(p.get("billed_total"), "saga_lock" in p) for p in (mdb.purchase_orders.find_one({"id": i}) for i in c["pos"])]}


def siap_kampanye():
    b = wajib(post(f"/marketing/campaigns/{CMP}/vendor-bills", {"supplier_id": VEN, "supplier_invoice_no": uid("K"), "description": "Uji iklan", "amount": 1_000_000,
                                                              "ppn_amount": 110_000, "bill_date": hari(-40)[:10]}), "kampanye")
    mdb.vendor_bills.update_one({"id": b["id"]}, {"$set": {"created_by_id": "orang_lain"}})
    return b


def siap_menunggu():
    """Tagihan PO yang harganya di luar batas, menunggu orang lain."""
    p = po()
    b = wajib(post("/vendor-bills", {**isi([p], uid("W")), "items": [{"product_id": PRD, "po_id": p, "billed_qty": 100, "price": 20_000}]}), "menunggu")
    mdb.vendor_bills.update_one({"id": b["id"]}, {"$set": {"created_by_id": "orang_lain"}})
    return {**b, "po": p}


def lihat_satu(c):
    b = mdb.vendor_bills.find_one({"id": c["id"]})
    je = [j["date"] for j in mdb.journal_entries.find({"source_id": c["id"], "status": {"$ne": "void"}})]
    p = mdb.purchase_orders.find_one({"id": c.get("po")}) or {}
    return {"tagihan": (b["status"], b.get("gl_status"), "saga_lock" in b), "buku": buku([c["id"]]), "tanggal": je, "po": (p.get("billed_total"), "saga_lock" in p)}


if len(sys.argv) > 2:
    ks = None if sys.argv[2] == "mati" else [int(x) for x in sys.argv[2].split(",")]
    buruk += tiap_titik("faktur untuk dua PO", lambda: {"pos": [po(), po()], "no": uid("M")}, lambda c: ("POST", "/vendor-bills", isi(c["pos"], c["no"]), {"key": "it" + c["no"]}), lihat_po, ks)
    buruk += tiap_titik("setujui tagihan PO", siap_menunggu, lambda c: ("POST", f"/vendor-bills/{c['id']}/approve", {}, {"key": "itw" + c["id"]}), lihat_satu, ks)
    buruk += tiap_titik("setujui tagihan kampanye", siap_kampanye, lambda c: ("POST", f"/vendor-bills/{c['id']}/approve", {}, {"key": "itk" + c["id"]}), lihat_satu, ks)
sys.exit(bool(buruk))
