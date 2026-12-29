"""Titik mati pesanan yang memuat barang yang sama di DUA baris (P1-G): melepas roll, roll yang dilepas pesanan lain mengisi
Pending, dan mengirim.
    baris_kembar.py lepas|pending|kirim [n]    paling banyak n titik (bawaan 6), tersebar rata
Yang dibandingkan angka tiap baris, bukan jumlah per barang; `selisih` wajib 0: dicadangkan + Pending = pesanan baris itu, daftar Pending
dan alokasi menunjuk baris yang sama, dan panjang yang dipegang roll = alokasinya."""
import sys
import uuid

from alur import *  # noqa: F403
from mati import kini, tiap_titik

JENIS, N, PT = sys.argv[1], int(sys.argv[2]) if sys.argv[2:] else 6, "ent_ksc"
HARGA = (50000.0, 90000.0)


def uid(a):
    return f"{a}_bk_{uuid.uuid4().hex[:8]}"


def barang(panjang):
    p, lot, w = uid("prd"), uid("LOT"), mdb.warehouses.find_one({"code": "WH-JKT"})["id"]
    mdb.products.insert_one({"id": p, "sku": p.upper()[-12:], "name": "Katun Kembar", "price": HARGA[0], "base_unit": "meter", "status": "active",
                             "lifecycle": "produksi", "category": "uji", "harga_pokok": 4000, "fabric_type": "woven", "line_code": "printing"})
    mdb.inventory_rolls.insert_many([{
        "id": uid("roll"), "roll_no": uid("BK"), "product_id": p, "owner_entity_id": PT, "ownership_type": "internal", "warehouse_id": w,
        "status": "available", "active_movement": None, "length_remaining": n, "length_initial": n, "unit": "meter", "lot": lot,
        "dye_lot": lot, "lot_id": lot, "grade": "A", "stage": "finished", "unit_cost": 4000, "base_unit_cost": 4000, "reserved_ref": None,
        "created_at": kini(), "updated_at": kini(), "fabric_type": "woven", "line_code": "printing"} for n in panjang])
    mdb.inventory_balances.insert_one({"id": uid("bal"), "product_id": p, "warehouse_id": w, "owner_entity_id": PT, "available_qty": sum(panjang),
                                       "on_hand_qty": sum(panjang), "updated_at": kini()})
    return p


def pesan(p, *jumlah):
    c = mdb.customers.find_one({"id": "cust_c0209513ccff"})
    return wajib(post("/sales-orders", {
        "customer_id": c["id"], "shipping_address_id": c["addresses"][0]["id"], "entity_id": PT, "payment_term_code": "NET30",
        "items": [{"product_id": p, "quantity": n, "unit": "meter"} for n in jumlah], "allow_backorder": True, "confirm_mixed_lot": True,
        "delivery_date": hari(3)}), "SO")["id"]


def pegang(p, oid):
    return list(mdb.inventory_rolls.find({"product_id": p, "$or": [{"reserved_ref.id": oid}, {"length_reservations.ref.id": oid}]}).sort("length_remaining", 1))


def siap():
    if JENIS == "lepas":
        p = barang([60.0, 50.0, 40.0])
        o = pesan(p, 60, 80)
        rolls = pegang(p, o)
        assert len(rolls) == 3, len(rolls)
        return {"kain": p, "so": o, "rolls": [r["id"] for r in rolls[:2]]}
    if JENIS == "pending":
        p = barang([100.0])   # satu roll habis dibagi ke dua baris, baris kedua masih Pending 50
        lama = pesan(p, 100)
        return {"kain": p, "so": pesan(p, 60, 90), "lama": lama, "rolls": [r["id"] for r in pegang(p, lama)]}
    p = barang([60.0, 40.0])
    o = pesan(p, 60, 40)
    so = mdb.sales_orders.find_one({"id": o})
    for i, h in zip(so["items"], HARGA):
        i.update(price=h, subtotal=h * i["quantity"], line_total=h * i["quantity"])
    n = sum(i["line_total"] for i in so["items"])
    mdb.sales_orders.update_one({"id": o}, {"$set": {"items": so["items"], **dict.fromkeys(("total_amount", "subtotal", "net_subtotal", "net_amount", "dpp"), n),
                                                    "ppn_amount": round(n * 0.11, 2), "grand_total": round(n * 1.11, 2)}})
    wajib(konfirmasi(o), "konfirmasi")
    ambil(o)
    lewati_cek_muat(o)
    baris_dua = next(a["id"] for a in mdb.sales_orders.find_one({"id": o})["allocations"] if a["line_id"].endswith("#2"))
    return {"kain": p, "so": o, "tugas": next(t["id"] for t in tugas(o) if t["allocation_id"] == baris_dua)}


def lihat(c):
    so, p = mdb.sales_orders.find_one({"id": c["so"]}), c["kain"]
    alok, buka = so.get("allocations") or [], [b for b in so.get("backorders") or [] if b.get("status") != "fulfilled"]
    baris, selisih = [], 0.0
    for lid, i in zip((p, p + "#2"), so["items"]):
        r, k = float(i.get("reserved_qty") or 0), float(i.get("backorder_qty") or 0)
        baris.append((r, k, i.get("shipped_qty") or 0))
        selisih += abs(r + k - i["base_quantity"]) + abs(sum(a["quantity"] for a in alok if a.get("line_id") == lid) - r)
        selisih += abs(sum(b["backorder_qty"] for b in buka if b.get("line_id") == lid) - k)
    dipegang = sum(r["length_remaining"] if (r.get("reserved_ref") or {}).get("id") == c["so"] else
                   sum(x["qty"] for x in r["length_reservations"] if x["ref"]["id"] == c["so"]) for r in pegang(p, c["so"]))
    sj = list(mdb.shipments.find({"order_id": c["so"], "status": {"$nin": ["cancelled", "void"]}}))
    lama = mdb.sales_orders.find_one({"id": c.get("lama")}) or {}
    return {"so": (so["status"], "saga_lock" in so), "baris": baris, "selisih": round(selisih + abs(dipegang - sum(a["quantity"] for a in alok)), 2),
            "roll": sorted((r["status"], r["length_remaining"], round(r.get("length_reserved") or 0, 2)) for r in mdb.inventory_rolls.find({"product_id": p})),
            "saldo": sorted((b.get("available_qty") or 0, b.get("reserved_qty") or 0) for b in mdb.inventory_balances.find({"product_id": p})),
            "lama": (lama.get("status"), "saga_lock" in lama), "sj": sorted((s["qty"], s.get("gl_status")) for s in sj),
            "jurnal": sorted((j["source_type"], j["total_debit"]) for j in jes(source_id={"$in": [s["id"] for s in sj]}))}


def aksi(c):
    if JENIS == "lepas":
        return "POST", f"/sales-orders/{c['so']}/items/{c['kain']}/release-rolls", {"roll_ids": c["rolls"], "reason": "uji titik mati"}, {"key": "k" + c["so"]}
    if JENIS == "pending":
        return "POST", f"/sales-orders/{c['lama']}/items/{c['kain']}/release-rolls", {
            "roll_ids": c["rolls"], "reason": "uji titik mati", "untuk_pesanan": c["so"]}, {"key": "k" + c["so"]}
    t = mdb.wms_tasks.find_one({"id": c["tugas"]})
    pjl = c.get("pjl") or c.setdefault("pjl", susun_truk(c["so"]))
    roll = [e["roll_id"] for e in t["scan_log"] if e["scan_type"] == "pick"]
    return "POST", f"/outbound/so/{c['so']}/dispatch-batch", {"roll_ids": roll}, {"params": {"warehouse_id": t["warehouse_id"], "perjalanan_id": pjl}}


if __name__ == "__main__":
    dasar = []

    def lihat_utuh(c):
        x = lihat(c)
        dasar.append(x["selisih"])
        return x
    buruk = tiap_titik("baris kembar " + JENIS, siap, aksi, lihat_utuh, N)
    print("selisih per baris pada keadaan utuh:", dasar[1])
    sys.exit(bool(buruk or dasar[1]))
