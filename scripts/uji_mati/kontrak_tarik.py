"""PP-07 — sisa kontrak berjumlah dan permintaan beli diperebutkan dua orang, dan proses yang mati di tengah, di MongoDB sungguhan.
    kontrak_tarik.py [ulangan, bawaan 4] [mati|k,k,…]     "mati" = semua titik mati, setelah balapannya
Tiap babak dua permintaan dilepas serentak ke server yang sama. Harapan: sisa kontrak tidak pernah terlewati diam-diam (yang melebihi menunggu
persetujuan), satu permintaan menjadi satu PO, dan revisi yang kalah tidak menimpa yang menang."""
import sys
import threading
import time
import uuid

from alur import *  # noqa: F403
from mati import tiap_titik

KSC, JEDA = "ent_ksc", [0.0, 0.0]
WH = mdb.warehouses.find_one({"code": "WH-JKT"})
SITUS = WH.get("site_id") or ""


def uid(x):
    return f"{x}_kt_{uuid.uuid4().hex[:8]}"


SUP = uid("sup")
mdb.suppliers.insert_one({"id": SUP, "name": f"Pemasok uji {SUP[-4:]}", "code": SUP[-8:].upper(), "entity_id": KSC, "status": "active", "lead_time_days": 5, "created_at": hari(0)})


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


def barang():
    p = uid("prd")
    mdb.products.insert_one({"id": p, "sku": p[-8:].upper(), "name": f"Kain uji {p[-4:]}", "base_unit": "yard", "gramasi": 150, "lebar": 1.5, "price": 95000, "grade": "A", "status": "active",
                             "lifecycle": "produksi", "stage": "finished", "created_at": hari(0)})
    return p


def kontrak(jumlah=100, satuan="yard"):
    p = barang()
    b = wajib(post("/purchase-orders/blanket", {"supplier_id": SUP, "warehouse_id": WH["id"], "items": [{"product_id": p, "contract_qty": jumlah, "contract_price": 1000, "unit": satuan}]}), "kontrak")
    return {"p": p, "b": b["id"]}


def tujuan():
    return {"ship_to_site_id": SITUS} if SITUS else {"warehouse_id": WH["id"]}


def tarik(c, n):
    return lambda: post(f"/purchase-orders/{c['b']}/call-off", {"items": [{"product_id": c["p"], "quantity": n}]})


def isi_po(c, n):
    return {"supplier_id": SUP, **tujuan(), "items": [{"product_id": c["p"], "quantity": n, "unit": "yard", "expected_grade": "A"}]}


def biasa(c, n):
    return lambda: post("/purchase-orders", isi_po(c, n))


def hidup(c):
    return list(mdb.purchase_orders.find({"items.product_id": c["p"], "po_type": {"$ne": "blanket"}, "status": {"$nin": ["cancelled", "rejected"]}}))


def sisa_dijaga(kiri, kanan):
    """Sisa 100, dua kali 80: persis satu menunggu persetujuan karena melebihi sisa."""
    def babak():
        c = kontrak()
        a, b = serentak(kiri(c, 80), kanan(c, 80))
        pos = hidup(c)
        lebih = [p for p in pos if p.get("approval_reason") == "blanket_overcall" and p["status"] == "waiting_approval"]
        return a[0] == b[0] == 200 and len(pos) == 2 and len(lebih) == 1 and "saga_lock" not in mdb.purchase_orders.find_one({"id": c["b"]}), a, b
    return babak


def permintaan(c, n=100):
    p = wajib(post("/purchase-requisitions", {"items": [{"product_id": c["p"], "quantity": n, "unit": "yard"}], **tujuan(), "reason": "uji", "submit_now": True}), "PR")
    mdb.purchase_requisitions.update_one({"id": p["id"]}, {"$set": {"status": "approved", "approval_status": "approved"}})
    return p["id"]


def satu_permintaan():
    c = kontrak(1000)
    c["pr"] = permintaan(c)
    f = lambda: post("/purchase-requisitions/realize-many", {"pr_refs": [{"pr_id": c["pr"]}], "supplier_id": SUP})  # noqa: E731
    a, b = serentak(f, f)
    pr = mdb.purchase_requisitions.find_one({"id": c["pr"]})
    return sorted([a[0] == 200, b[0] == 200]) == [False, True] and len(hidup(c)) == 1 and pr["items"][0]["realized_qty"] == 100 and "saga_lock" not in pr, a, b


def dua_revisi():
    c = kontrak(1000)
    po = wajib(biasa(c, 100)(), "PO")
    f = lambda n: lambda: post(f"/purchase-orders/{po['id']}/amend", {"reason": f"jadi {n}", "expected_version": po["version"], "items": [{"product_id": c["p"], "quantity": n, "unit": "yard", "price": 1000}]})  # noqa: E731
    a, b = serentak(f(200), f(300))
    kini, menang = mdb.purchase_orders.find_one({"id": po["id"]}), [n for n, x in ((200, a), (300, b)) if x[0] == 200]
    return len(menang) == 1 and kini["items"][0]["quantity"] == menang[0] and kini["total_amount"] == menang[0] * 1000 and len(kini["amendments"]) == 1, a, b


buruk = 0
for nama, babak in (("tarik x tarik", sisa_dijaga(tarik, tarik)), ("tarik x PO biasa", sisa_dijaga(tarik, biasa)), ("PO biasa x PO biasa", sisa_dijaga(biasa, biasa)),
                    ("satu permintaan dua orang", satu_permintaan), ("dua revisi", dua_revisi)):
    menang = []
    for ke in range(int(sys.argv[1]) if sys.argv[1:] else 4):
        JEDA[:] = [0.15 if ke % 4 == 2 else 0.0, 0.15 if ke % 4 == 3 else 0.0]
        ok, a, b = babak()
        menang.append(f"{a[0]}/{b[0]}")
        if not ok:
            buruk += 1
            print(f"BURUK {nama}: {pendek(a, 400)} | {pendek(b, 400)}", flush=True)
    print(f"{nama}: {' '.join(menang)}", flush=True)


def lihat(c):
    pos = hidup(c)
    st = sehat()("GET", f"/purchase-orders/{c['b']}")[1]
    return {"po": [(p["status"], [(i["quantity"], i["price"], i.get("blanket_id") == c["b"]) for i in p["items"]], p["total_amount"]) for p in pos],
            "tugas": mdb.wms_tasks.count_documents({"po_id": {"$in": [p["id"] for p in pos]}}), "kunci": "saga_lock" in mdb.purchase_orders.find_one({"id": c["b"]}),
            "sisa": [i.get("remaining_qty") for i in st.get("contract_items") or []]}


if len(sys.argv) > 2:
    ks = None if sys.argv[2] == "mati" else [int(x) for x in sys.argv[2].split(",")]
    kunci = lambda c: {"key": "kt" + c["b"]}  # noqa: E731
    buruk += tiap_titik("tarikan kontrak", kontrak, lambda c: ("POST", f"/purchase-orders/{c['b']}/call-off", {"items": [{"product_id": c["p"], "quantity": 60}]}, kunci(c)), lihat, ks)
    buruk += tiap_titik("PO biasa memakai kontrak", kontrak, lambda c: ("POST", "/purchase-orders", isi_po(c, 60), kunci(c)), lihat, ks)
sys.exit(bool(buruk))
