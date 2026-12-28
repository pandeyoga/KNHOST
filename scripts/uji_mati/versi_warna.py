"""Titik mati versi warna (VP-3): pesanan yang sedang dibuat (campur, bagi kiriman, per roll), sisa yang ditawarkan versi lain, versi yang diganti
lewat hapus dan tambah, persetujuan toko yang dicabut, dan toko yang setuju lagi selagi penyatuannya menunggu manajer.
    versi_warna.py buat|bagi|roll|tawar|akal|cabut|lagi [k,k,…]
Versi 1 = 80 m, versi 2 = 45 m, toko memesan 100 m."""
import sys
import uuid

from alur import *  # noqa: F403
from mati import kini, tiap_titik

JENIS, ks = sys.argv[1], [int(x) for x in sys.argv[2].split(",")] if sys.argv[2:] else None
BUAT = ("buat", "bagi", "roll")
PT, TOKO = "ent_ksc", "cust_c0209513ccff"
SETUJU = {"approved_by": "Bu Rina (pemilik toko)"}


def uid(a):
    return f"{a}_vm_{uuid.uuid4().hex[:8]}"


def warna():
    """Satu warna dari dua pemasok, masing-masing satu roll."""
    tid, w, out = uid("tpl"), mdb.warehouses.find_one({"code": "WH-JKT"})["id"], {}
    for n, panjang in ((1, 80.0), (2, 45.0)):
        p, lot = uid("prd"), uid("LOT")
        mdb.products.insert_one({"id": p, "sku": p.upper()[-12:], "name": "Katun Versi", "price": 10000, "base_unit": "meter", "status": "active", "grade": "A",
                                 "lifecycle": "produksi", "category": "uji", "harga_pokok": 4000, "fabric_type": "woven", "line_code": "printing", "color": "MERAH",
                                 "template_id": tid, "kelompok_jual": f"{tid}:001", "versi_pemasok": n, "variant_options": {"supplier": f"sup_vm_{n}"}})
        mdb.inventory_rolls.insert_one({
            "id": uid("roll"), "roll_no": uid("VM"), "product_id": p, "owner_entity_id": PT, "ownership_type": "internal", "warehouse_id": w,
            "status": "available", "active_movement": None, "length_remaining": panjang, "length_initial": panjang, "unit": "meter", "lot": lot,
            "dye_lot": lot, "lot_id": lot, "grade": "A", "stage": "finished", "unit_cost": 4000, "base_unit_cost": 4000, "reserved_ref": None,
            "created_at": kini(), "updated_at": kini(), "fabric_type": "woven", "line_code": "printing"})
        mdb.inventory_balances.insert_one({"id": uid("bal"), "product_id": p, "warehouse_id": w, "owner_entity_id": PT, "available_qty": panjang,
                                           "on_hand_qty": panjang, "updated_at": kini()})
        out[n] = p
        if n == 2 and JENIS == "lagi":      # harganya beda: penyatuannya menunggu manajer
            mdb.products.update_one({"id": p}, {"$set": {"price": 12000}})
    return out


def isi(v, pilihan):
    c = mdb.customers.find_one({"id": TOKO})
    return {"customer_id": TOKO, "shipping_address_id": c["addresses"][0]["id"], "entity_id": PT, "payment_term_code": "NET30", "delivery_date": hari(3),
            "items": [{"product_id": v[1], "quantity": 100, "unit": "meter"}], "versi_choice": pilihan, "versi_approval": SETUJU}


def siap():
    v = warna()
    h = {"v": v, "kunci": uid("k")}
    if JENIS in BUAT:
        return h
    if JENIS == "akal":
        so = wajib(post("/sales-orders", {**isi(v, ""), "items": [{"product_id": v[1], "quantity": 40, "unit": "meter"}]}), "SO")
        h.update(so=so["id"], setuju=[])
    else:
        so = wajib(post("/sales-orders", isi(v, "split" if JENIS == "tawar" else "approved_mix")), "SO")
        wajib(konfirmasi(so["id"]), "konfirmasi")
        h.update(so=so["id"], setuju=[a["id"] for a in so.get("versi_approvals") or []])
    if JENIS == "lagi":
        j = wajib(post(f"/sales-orders/{h['so']}/versi-approval/{h['setuju'][0]}/cabut", {"reason": "Warnanya beda di toko", "keep_product_id": v[1]}), "cabut")
        assert j["status"] == "menunggu", j
    return h


def aksi(c):
    if JENIS in BUAT:
        b = isi(c["v"], {"buat": "approved_mix", "bagi": "split", "roll": ""}[JENIS])
        if JENIS == "roll":
            r = mdb.inventory_rolls.find_one({"product_id": c["v"][1]})
            b["items"] = [{"product_id": c["v"][1], "quantity": 80, "unit": "meter", "purchase_mode": "roll", "roll_lines": [{"roll_id": r["id"], "take_qty": 80}]}]
        return "POST", "/sales-orders", b, {"key": c["kunci"]}
    if JENIS == "akal":
        return "POST", f"/sales-orders/{c['so']}/changes", {"lines": [{"product_id": c["v"][1], "remove": True}], "add_items": [
            {"product_id": c["v"][2], "quantity": 40}], "versi_approval": SETUJU, "note": "uji titik mati"}, {"key": c["kunci"]}
    if JENIS == "lagi":
        return "POST", f"/sales-orders/{c['so']}/versi-approval", {"product_id": c["v"][2], "to_product_id": "", "approved_by": "Pak Joko"}, {"key": c["kunci"]}
    if JENIS == "tawar":
        return "POST", f"/sales-orders/{c['so']}/versi-approval", {"product_id": c["v"][1], "to_product_id": c["v"][2], **SETUJU}, {}
    return "POST", f"/sales-orders/{c['so']}/versi-approval/{c['setuju'][0]}/cabut", {"reason": "Warnanya beda di toko"}, {}


def lihat(c):
    nama = {p: n for n, p in c["v"].items()}
    sos = list(mdb.sales_orders.find({"items.product_id": {"$in": list(nama)}}))
    rolls = list(mdb.inventory_rolls.find({"product_id": {"$in": list(nama)}}))
    return {
        "pesanan": sorted((so["status"], "saga_lock" in so, so["grand_total"], sorted((nama[i["product_id"]], i["quantity"], i.get("reserved_qty"), i.get("backorder_qty") or 0, i.get("versi_warna"))
                                                                                     for i in so["items"])) for so in sos),
        "setuju": sorted((a["jenis"], a["versi"], bool(a.get("dicabut"))) for so in sos for a in so.get("versi_approvals") or []),
        "alokasi": sorted((nama[a["product_id"]], a["quantity"]) for so in sos for a in so.get("allocations") or []),
        "roll": sorted((nama[r["product_id"]], r["status"], round(r["length_remaining"], 2), round(sum(x["qty"] for x in r.get("length_reservations") or []), 2)) for r in rolls),
        "saldo": sorted((nama[b["product_id"]], b.get("available_qty") or 0, b.get("reserved_qty") or 0, b.get("committed_qty") or 0)
                        for b in mdb.inventory_balances.find({"product_id": {"$in": list(nama)}})),
        "tugas": sorted((nama[t["product_id"]], t["quantity"], t["status"]) for t in mdb.wms_tasks.find({"product_id": {"$in": list(nama)}, "flow_type": "outbound", "status": {"$ne": "cancelled"}})),
        "permintaan": sorted((a["status"], "saga_lock" in a) for so in sos for a in mdb.doc_amendments.find({"doc_id": so["id"]}))}


def tertahan(t):
    """Sebagian langkah yang utuh sendiri. Cabut: persetujuannya sudah dicabut, barisnya belum disatukan ("ditahan"), tombolnya ditekan lagi
    menuntaskannya. Setuju lagi: persetujuannya tercatat, permintaan penyatuannya belum ditutup; ditolak saat diputus (`penyatuan_gugur`)."""
    if JENIS == "lagi":
        return t["setuju"] == [("campur", [1, 2], False), ("campur", [1, 2], True)] and t["permintaan"] == [("pending_approval", False)]
    return JENIS == "cabut" and t["setuju"] == [("campur", [1, 2], True)] and len(t["pesanan"][0][3]) == 2 and not t["pesanan"][0][1]


if __name__ == "__main__":
    sys.exit(bool(tiap_titik("versi " + JENIS, siap, aksi, lihat, ks, bertahap=tertahan)))
