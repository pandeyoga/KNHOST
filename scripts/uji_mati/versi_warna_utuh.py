"""Versi warna (VP-3) dari pesanan sampai barangnya berpindah tangan, lewat API sungguhan; `mati` = server dimatikan di tiap tulisan pembuatan
pengganti dan pengambilan dari PT lain.
    versi_warna_utuh.py retur|titip [mati [k,k,…]]
retur = pesanan campur dua versi dikirim, dua rollnya diretur dan ditukar, pesanan penggantinya dikirim
titip = versi 1 kurang, sisanya diambil dari PT lain sampai rollnya pindah milik dan ikut berangkat; versi 2 yang banyak tidak pernah terpakai"""
import base64
import sys
import uuid

from alur import *  # noqa: F403
from mati import kini, tiap_titik

MODE, MATI = sys.argv[1], "mati" in sys.argv[2:]
ks = [int(x) for x in sys.argv[3].split(",")] if MATI and len(sys.argv) > 3 else None
PT, LAIN, TOKO, GUDANG = "ent_ksc", "ent_47fee513bc4b", "cust_c0209513ccff", "wh_4a0b87e97240"
PNG = base64.b64encode(base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")).decode()


def uid(a):
    return f"{a}_vu_{uuid.uuid4().hex[:8]}"


def warna(*roll):
    """`roll` = (versi, PT pemilik, [panjang]). → {versi: barang}"""
    tid, out = uid("tpl"), {}
    mdb.product_templates.insert_one({"id": tid, "name": "Katun Versi", "status": "active", "axes": []})
    for n, milik, panjang in roll:
        if n not in out:
            p = out[n] = uid("prd")
            mdb.products.insert_one({"id": p, "sku": p.upper()[-12:], "name": "Katun Versi MERAH A", "price": 10000, "base_unit": "yard", "status": "active", "grade": "A",
                                     "lifecycle": "produksi", "category": "uji", "harga_pokok": 4000, "fabric_type": "woven", "line_code": "printing", "color": "MERAH",
                                     "template_id": tid, "kelompok_jual": f"{tid}:001", "versi_pemasok": n, "variant_options": {"supplier": f"sup_vu_{n}"}})
        lot = uid("LOT")
        for x in panjang:
            mdb.inventory_rolls.insert_one({
                "id": uid("roll"), "roll_no": uid("VU"), "product_id": out[n], "owner_entity_id": milik, "ownership_type": "internal", "warehouse_id": GUDANG,
                "status": "available", "active_movement": None, "length_remaining": float(x), "length_initial": float(x), "unit": "yard", "lot": lot,
                "dye_lot": lot, "lot_id": lot, "grade": "A", "stage": "finished", "unit_cost": 4000, "base_unit_cost": 4000, "reserved_ref": None,
                "created_at": kini(), "updated_at": kini(), "fabric_type": "woven", "line_code": "printing"})
        mdb.inventory_balances.insert_one({"id": uid("bal"), "product_id": out[n], "warehouse_id": GUDANG, "owner_entity_id": milik, "available_qty": float(sum(panjang)),
                                           "on_hand_qty": float(sum(panjang)), "updated_at": kini()})
    return out


def pesan(items, **k):
    c = mdb.customers.find_one({"id": TOKO})
    return wajib(post("/sales-orders", {"customer_id": TOKO, "shipping_address_id": c["addresses"][0]["id"], "entity_id": PT, "payment_term_code": "NET30",
                                        "delivery_date": hari(3), "items": [{"product_id": p, "quantity": q, "unit": "yard"} for p, q in items], **k}), "SO")


def sj(oid, v):
    nama = {p: n for n, p in v.items()}
    return sorted((nama[s["product_id"]], s["qty"]) for s in mdb.shipments.find({"order_id": oid, "status": {"$nin": ["cancelled", "void", "batal"]}}))


def berangkat(oid):
    wajib(konfirmasi(oid), "lepas")
    antar(oid)


def antar(oid):
    dipakai = set()      # satu warna bisa punya dua tugas (stok sendiri dan yang datang dari PT lain): tiap roll dipindai di satu tugas
    for t in tugas(oid):
        perlu = t["quantity"]
        for r in wajib(get(f"/outbound/tasks/{t['id']}/pick-list"), "daftar ambil")["rolls"]:
            n = mdb.inventory_rolls.find_one({"id": r["id"]})["length_remaining"]
            if r["id"] not in dipakai and n <= perlu + 0.01:
                wajib(call("POST", f"/outbound/tasks/{t['id']}/scan-pick", {}, params={"roll_id": r["id"]}), "pindai")
                dipakai.add(r["id"])
                perlu -= n
    lewati_cek_muat(oid)
    for t in tugas(oid):
        if t["status"] not in ("dispatched", "cancelled"):
            wajib(post(f"/outbound/tasks/{t['id']}/dispatch", {}), "kirim")


# ── retur sampai pengganti ──
def diretur():
    v = warna((1, PT, [50, 50]), (2, PT, [40, 40]))
    so = pesan([(v[1], 50), (v[2], 40)], versi_choice="approved_mix", versi_approval={"approved_by": "Bu Rina (pemilik toko)"})
    berangkat(so["id"])
    assert sj(so["id"], v) == [(1, 50), (2, 40)], sj(so["id"], v)
    wajib(post("/ar-receipts", {"customer_id": TOKO, "entity_id": PT, "amount": so["grand_total"], "method": "transfer", "account_id": BANK[PT], "reference_no": uid("R"),
                                "allocations": [{"order_id": so["id"], "amount": so["grand_total"]}]}), "bayar")
    f = wajib(get(f"/sales-returns-form/pesanan/{so['id']}"), "form")
    sebab = next(x["value"] for x in f["reasons"] if not x["butuh_catatan"])
    r = wajib(post("/sales-returns-form", {
        "order_id": so["id"], "wish": "nota_kredit", "return_plan": {"cara": "dikirim_toko", "address_id": f["address_id"]}, "notes": "warnanya beda",
        "photos": [{"name": "f.png", "type": "image/png", "data": PNG}] * max(f["photo_min"], 1),
        "items": [{"roll_id": x["roll_id"], "quantity": x["remaining"], "reason": sebab} for x in f["rolls"]]}), "ajukan")
    wajib(post(f"/sales-returns/{r['id']}/approve", {"notes": "ok", "ack_flags": True, "ack_note": "sudah diperiksa"}, u="manager"), "setujui")
    kode = [x["roll_id"] for x in f["rolls"]]
    wajib(post(f"/sales-returns/{r['id']}/qc2/pickup", {"codes": kode, "holder_type": "armada", "holder_name": "Uji"}), "jemput")
    wajib(post(f"/sales-returns/{r['id']}/journey/scan", {"stage": "received", "codes": kode, "warehouse_id": GUDANG}), "terima")
    wajib(post(f"/sales-returns/{r['id']}/roll-settlement", {"rolls": [{"roll_id": x["roll_id"], "outcome": "exchange"} for x in f["rolls"]], "decision_note": "uji",
                                                             "refund_account_id": BANK[PT]}, u="finance"), "uang")
    return {"v": v, "so": so["id"], "id": r["id"]}


def ganti(c):
    o = wajib(get(f"/sales-returns/{c['id']}/replacement"), "kewajiban")["obligation"]
    return "POST", f"/sales-returns/{c['id']}/replacement-order", {"items": [{"product_id": x["product_id"], "qty_yard": x["qty_yard"]} for x in o]}, {}


def lihat_ganti(c):
    nama = {p: n for n, p in c["v"].items()}
    so = list(mdb.sales_orders.find({"replacement_for_return.return_id": c["id"]}))
    d = mdb.sales_returns.find_one({"id": c["id"]})
    return {"pengganti": [(sorted((nama[i["product_id"]], i["quantity"], i["reserved_qty"], i.get("versi_warna")) for i in x["items"]),
                           [(a["jenis"], a["versi"], a["approved_by"], a["source"]) for a in x.get("versi_approvals") or []]) for x in so],
            "retur": (bool(d.get("exchange_pending")), "saga_lock" in d, len(d.get("replacement_orders") or [])),
            "roll": sorted((nama[r["product_id"]], r["length_remaining"], r["status"]) for r in mdb.inventory_rolls.find(
                {"product_id": {"$in": list(nama)}, "status": {"$in": ["available", "reserved", "committed"]}}))}


# ── titip dari PT lain sampai barangnya pindah ──
def kurang():
    v = warna((1, PT, [40]), (2, PT, [80, 80]), (1, LAIN, [60, 70]))
    wajib(post("/interco/prices/bulk", {"seller_entity_id": LAIN, "buyer_entity_id": PT, "items": [{"product_id": v[1], "unit_price": 7000}], "notes": "uji versi warna"}), "harga antar-PT")
    so = pesan([(v[1], 100)], versi_choice="split")
    wajib(konfirmasi(so["id"]), "lepas")
    return {"v": v, "so": so["id"]}


def dari_pt_lain(c):
    """Rencana pemenuhan persis yang dikirim layarnya: angka yang sedang tampil (`dilihat`) dan kunci tekanannya."""
    o = wajib(get(f"/sales-admin/orders/{c['so']}/fulfillment-plan"), "rencana")
    assert [x["product_id"] for x in o["lines"]] == [c["v"][1]], "yang kurang versi 1, bukan versi 2 yang stoknya banyak"
    [ln] = o["lines"]
    return "POST", f"/sales-admin/orders/{c['so']}/fulfillment-plan", {
        "note": "uji versi warna", "lines": [{"product_id": ln["product_id"], "interco": [{"entity_id": LAIN, "qty": ln["backorder_qty"]}]}],
        "dilihat": {ln["product_id"]: {"kurang": ln["backorder_qty"], "direncanakan": ln.get("planned_qty") or 0, "keputusan": len(o.get("decisions") or [])}}}, {
            "key": "tp" + c["so"]}


def lihat_titip(c):
    nama = {p: n for n, p in c["v"].items()}
    o = mdb.sales_orders.find_one({"id": c["so"]})
    ic = list(mdb.interco_transactions.find({"source_order_id": c["so"]}))
    return {"pesanan": (o["status"], sorted((nama[i["product_id"]], i["quantity"], i.get("reserved_qty"), i.get("backorder_qty"), i.get("intercompany_pending_qty") or 0) for i in o["items"])),
            "antar_pt": sorted((x["role"], x["status"], [(nama[i["product_id"]], i["quantity"]) for i in x["items"]]) for x in ic), "kunci": "saga_lock" in o,
            "roll": sorted((nama[r["product_id"]], r["owner_entity_id"][-4:], r["length_remaining"], r["status"]) for r in mdb.inventory_rolls.find({"product_id": {"$in": list(nama)}}))}


def jalani_retur():
    c = diretur()
    m, p, b, kw = ganti(c)
    wajib(call(m, p, b, **kw), "pengganti")
    x = lihat_ganti(c)
    print("pengganti", pendek(x, 600))
    assert x["pengganti"] == [([(1, 50.0, 50.0, 1), (2, 40.0, 40.0, 2)], [("campur", [1, 2], "Bu Rina (pemilik toko)", "lanjutan")])], x
    o = mdb.sales_orders.find_one({"replacement_for_return.return_id": c["id"]})
    v = wajib(get(f"/sales-orders/{o['id']}/versi"), "panel")
    assert not v["held"], "persetujuan toko diwarisi, jadi tidak ditahan"
    berangkat(o["id"])
    print("SJ pengganti", sj(o["id"], c["v"]))
    assert sj(o["id"], c["v"]) == [(1, 50), (2, 40)]


def jalani_titip():
    c = kurang()
    m, p, b, kw = dari_pt_lain(c)
    print("keputusan", pendek(wajib(call(m, p, b, **kw), "putuskan"), 260))
    s = mdb.interco_transactions.find_one({"source_order_id": c["so"], "role": "seller"})
    for langkah in ("submit", "approve", "confirm"):
        if mdb.interco_transactions.find_one({"id": s["id"]})["status"] in ("draft", "submitted", "waiting_approval", "pending_approval"):
            print(" ", langkah, *(lambda r: (r[0], pendek(r[1], 140) if r[0] != 200 else ""))(post(f"/interco/transactions/{s['id']}/{langkah}", {}, u="manager", ent=LAIN)))
    t = wajib(post(f"/interco/transactions/{s['id']}/warehouse-task", {}, ent=LAIN), "tugas gudang")
    wt = mdb.warehouse_transfers.find_one({"interco_pair_id": s["pair_id"]})
    wajib(post(f"/transfers/{wt['id']}/approve", {"approved_by": "u", "rule_exception_reason": "uji versi warna"}, ent=LAIN), "acc gudang")
    print("sesudah pindah", pendek(lihat_titip(c), 700), bool(t))
    x = lihat_titip(c)
    assert (1, 100.0, 100.0, 0.0, 0) in x["pesanan"][1] or (1, 100.0, 100.0, 0, 0) in x["pesanan"][1], x
    assert not [r for r in x["roll"] if r[0] == 2 and r[3] != "available"], "versi 2 tidak pernah tersentuh"
    antar(c["so"])
    print("SJ", sj(c["so"], c["v"]))
    assert sj(c["so"], c["v"]) == [(1, 40), (1, 60)] or sj(c["so"], c["v"]) == [(1, 100)], sj(c["so"], c["v"])


if __name__ == "__main__":
    if MODE == "retur":
        wajib(call("PUT", "/config/values", {"items": [{"key": "returns.alur_dua_tahap", "value": True, "scope_type": "entity", "scope_id": PT, "reason": "uji versi warna"}]}), "alur retur")
    if MATI:
        siap, aksi, lihat = (diretur, ganti, lihat_ganti) if MODE == "retur" else (kurang, dari_pt_lain, lihat_titip)
        sys.exit(bool(tiap_titik(f"versi {MODE}", siap, aksi, lihat, ks or 12)))
    jalani_retur() if MODE == "retur" else jalani_titip()
    print(f"== versi {MODE}: LULUS")
