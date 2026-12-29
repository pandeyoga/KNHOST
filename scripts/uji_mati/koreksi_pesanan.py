"""Titik mati koreksi pesanan (G6-B): menyetujui perubahan, perubahan yang langsung berlaku, dan batal satu barang.
    koreksi_pesanan.py naik|tukar|disiapkan|terkirim|langsung|baris|sebagian|roll|kirim_sebagian [k,k,…]
PP-27: `sebagian` = dua kiriman, satu roll kiriman pertama sudah diambil, kiriman kedua dikurangi, linen dihapus, biru ditambah; `roll` = barang per
roll, satu roll sudah diambil, satu dilepas dan satu ditambah; `kirim_sebagian` = merah sudah dikirim, linen dikurangi.
Satu per satu: penyapu tiap percobaan ikut meneruskan pekerjaan uji lain di DB yang sama, jadi bacaannya bisa separuh jalan."""
import sys
import uuid

from alur import *  # noqa: F403
from mati import WAKTU, kini, tiap_titik

WAKTU.append("decided_at")
JENIS, ks = sys.argv[1], [int(x) for x in sys.argv[2].split(",")] if sys.argv[2:] else None
PT = "ent_ksc"
OD = []   # pesanan khusus uji: sesudah tombol Batal ditekan lagi, itemnya wajib ikut batal


def uid(a):
    return f"{a}_km_{uuid.uuid4().hex[:8]}"


def barang(nama, harga):
    """Barang baru beserta empat roll 50 m satu lot, supaya tiap percobaan tidak menyentuh stok percobaan lain."""
    p, lot, w = uid("prd"), uid("LOT"), mdb.warehouses.find_one({"code": "WH-JKT"})["id"]
    mdb.products.insert_one({"id": p, "sku": p.upper()[-12:], "name": nama, "price": harga, "base_unit": "meter", "status": "active",
                             "lifecycle": "produksi", "category": "uji", "harga_pokok": 4000, "fabric_type": "woven", "line_code": "printing"})
    mdb.inventory_rolls.insert_many([{
        "id": uid("roll"), "roll_no": uid("KM"), "product_id": p, "owner_entity_id": PT, "ownership_type": "internal", "warehouse_id": w,
        "status": "available", "active_movement": None, "length_remaining": 50.0, "length_initial": 50.0, "unit": "meter", "lot": lot,
        "dye_lot": lot, "lot_id": lot, "grade": "A", "stage": "finished", "unit_cost": 4000, "base_unit_cost": 4000, "reserved_ref": None,
        "created_at": kini(), "updated_at": kini(), "fabric_type": "woven", "line_code": "printing"} for _ in range(4)])
    mdb.inventory_balances.insert_one({"id": uid("bal"), "product_id": p, "warehouse_id": w, "owner_entity_id": PT, "available_qty": 200.0,
                                       "on_hand_qty": 200.0, "updated_at": kini()})
    return p


UBAH = {
    "naik": lambda k: {"lines": [{"product_id": k["merah"], "quantity": 150}]},
    "tukar": lambda k: {"lines": [{"product_id": k["merah"], "quantity": 50}, {"product_id": k["linen"], "remove": True}],
                        "add_items": [{"product_id": k["biru"], "quantity": 100}]},
    "disiapkan": lambda k: {"lines": [{"product_id": k["merah"], "price": 9000}]},
    "langsung": lambda k: {"lines": [{"product_id": k["merah"], "quantity": 96}]}}   # di bawah ambang dampak: tidak menunggu
UBAH["terkirim"] = UBAH["disiapkan"]
UBAH["kirim_sebagian"] = lambda k: {"lines": [{"product_id": k["linen"], "quantity": 20}]}


def isi_ubah(h):
    k = h["kain"]
    if JENIS == "sebagian":
        return {"lines": [{"product_id": k["merah"], "quantity": 70, "kiriman": {h["kiriman"][1]: 20}}, {"product_id": k["linen"], "remove": True}],
                "add_items": [{"product_id": k["biru"], "quantity": 60}]}
    if JENIS == "roll":
        bebas = [r for r in h["dipegang"] if r != h["diambil"]]
        lain = mdb.inventory_rolls.find_one({"product_id": k["merah"], "status": "available"})["id"]
        return {"lines": [{"product_id": k["merah"], "roll_lepas": bebas[:1], "roll_tambah": [lain]}]}
    return UBAH[JENIS](k)


def pindai(oid, produk, semua=False):
    """Pindai satu roll (atau semuanya) dari tugas pertama barang itu → id rollnya."""
    so, r = mdb.sales_orders.find_one({"id": oid}), ""
    t = next(x for x in tugas(oid) if x["product_id"] == produk)
    for e in next(a for a in so["allocations"] if a["id"] == t["allocation_id"])["rolls"][:None if semua else 1]:
        r = e["roll_id"]
        x = post(f"/outbound/tasks/{t['id']}/scan-pick?roll_id={r}", {})
        assert x[0] == 200, pendek(x[1])
    return r, t["id"]


def siap():
    k = {"merah": barang("Katun Merah", 10000), "linen": barang("Linen Polos", 15000), "biru": barang("Katun Biru", 10000)}
    c = mdb.customers.find_one({"id": "cust_c0209513ccff"})
    isi = [{"product_id": k["merah"], "quantity": 100, "unit": "meter"}, {"product_id": k["linen"], "quantity": 50, "unit": "meter"}]
    if JENIS == "roll":
        rolls = [r["id"] for r in mdb.inventory_rolls.find({"product_id": k["merah"]})][:3]
        isi = [{"product_id": k["merah"], "quantity": 150, "unit": "meter", "purchase_mode": "roll", "roll_lines": [{"roll_id": x, "take_qty": 50} for x in rolls]}]
    so = wajib(post("/sales-orders", {
        "customer_id": c["id"], "shipping_address_id": c["addresses"][0]["id"], "entity_id": PT, "payment_term_code": "NET30", "items": isi,
        "delivery_date": hari(3)}), "SO")
    oid = so["id"]
    wajib(konfirmasi(oid), "konfirmasi")
    if JENIS == "naik":
        wajib(post("/ar-receipts", {"customer_id": c["id"], "entity_id": PT, "amount": 500000, "method": "transfer", "account_id": BANK[PT],
                                    "reference_no": uid("R"), "allocations": [{"order_id": oid, "amount": 500000}]}), "uang muka")
    if JENIS in ("naik", "baris"):
        wajib(post(f"/sales-orders/{oid}/tax-invoice", {}), "faktur")
    if JENIS in ("disiapkan", "terkirim"):
        ambil(oid)
    if JENIS == "terkirim":
        lewati_cek_muat(oid)
        for t in tugas(oid):
            wajib(post(f"/outbound/tasks/{t['id']}/dispatch", {}), "kirim")
    h = {"so": oid, "kain": k}
    if JENIS == "sebagian":
        wajib(call("PUT", f"/sales-orders/{oid}/rencana-kirim", {"versi": 0, "alasan": "dua truk", "rencana": [
            {"cara": "kirim", "address_id": c["addresses"][0]["id"], "tanggal": hari(3 + n), "baris": b} for n, b in enumerate((
                [{"line_id": k["merah"], "qty": 50}, {"line_id": k["linen"], "qty": 50}], [{"line_id": k["merah"], "qty": 50}]))]}), "dua kiriman")
        h["kiriman"] = [r["id"] for r in mdb.sales_orders.find_one({"id": oid})["rencana_kirim"]]
        pindai(oid, k["merah"])
    if JENIS == "roll":
        h.update(dipegang=rolls, diambil=pindai(oid, k["merah"])[0])
    if JENIS == "kirim_sebagian":
        _r, tid = pindai(oid, k["merah"], semua=True)
        lewati_cek_muat(oid)
        wajib(post(f"/outbound/tasks/{tid}/dispatch", {}), "kirim")
    if JENIS == "baris":
        mdb.sales_orders.update_one({"id": oid, "items.product_id": k["linen"]}, {"$set": {"items.$.special_order_item_id": "odi_" + oid}})
        od = {"id": uid("od"), "number": uid("OD"), "status": "in_fulfillment", "entity_id": PT, "customer_id": c["id"], "linked_sales_order_id": oid,
              "created_at": kini(), "updated_at": kini(), "items": [
                  {"id": "odi_" + oid, "status": "active", "product_id": k["linen"], "quantity": 50, "unit": "meter"},
                  {"id": "odj_" + oid, "status": "active", "product_id": k["merah"], "quantity": 100, "unit": "meter"}]}
        mdb.special_orders.insert_one(od)
        h["od"] = od["id"]
        OD.append(od["id"])
    elif JENIS != "langsung":
        a = wajib(post(f"/sales-orders/{oid}/changes", {**isi_ubah(h), "note": "uji titik mati"}), "ajukan")
        assert a["status"] == "pending_approval", pendek(a)
        h["amd"] = a["id"]
    return h


def lihat(c):
    oid, nama = c["so"], {v: k for k, v in c["kain"].items()}
    so = mdb.sales_orders.find_one({"id": oid})
    pegang, saldo = {}, {}
    for p, n in nama.items():
        rl = list(mdb.inventory_rolls.find({"product_id": p}))
        pegang[n] = (sorted((r["status"], round(r["length_remaining"], 2)) for r in rl if (r.get("reserved_ref") or {}).get("id") == oid),
                     round(sum(r["length_remaining"] for r in rl), 2))
        saldo[n] = sorted((b.get("available_qty") or 0, b.get("reserved_qty") or 0, b.get("committed_qty") or 0)
                          for b in mdb.inventory_balances.find({"product_id": p}))
    sj = [s["id"] for s in mdb.shipments.find({"order_id": oid})]
    je = list(mdb.journal_entries.find({"status": {"$ne": "void"}, "$or": [{"ref.order_id": oid}, {"source_id": {"$in": [oid, *sj]}}]}))
    plan = mdb.payment_plans.find_one({"doc_id": oid, "status": {"$nin": ["cancelled", "superseded", "void"]}}) or {}
    return {
        "permintaan": sorted((a["status"], "saga_lock" in a, a.get("warning") or "") for a in mdb.doc_amendments.find({"doc_id": oid})),
        "so": (so["status"], "saga_lock" in so, so["grand_total"], so.get("payment_status"), so.get("amendment_count") or 0,
               len(so.get("payments") or []), len(so.get("line_cancellations") or [])),
        "baris": sorted((nama[i["product_id"]], i["quantity"], i["price"], i.get("reserved_qty"), i.get("backorder_qty") or 0) for i in so["items"]),
        "alokasi": sorted((nama[a["product_id"]], a["quantity"]) for a in so.get("allocations") or []),
        "roll": pegang, "saldo": saldo, "tugas": sorted((nama[t["product_id"]], t["quantity"], t["status"]) for t in tugas(oid) if t["status"] != "cancelled"),
        "nota": sorted((n["kind"], n["status"], n["gross_amount"]) for n in mdb.credit_notes.find({"order_id": oid, "status": {"$ne": "void"}})),
        "jadwal": sorted((x["amount"], x.get("status")) for x in plan.get("lines") or []),
        "kiriman": [(r.get("status") or "", sorted((nama[b["line_id"]], b["qty"]) for b in r["baris"])) for r in so.get("rencana_kirim") or []],
        "tugas_status": sorted((nama[t["product_id"]], t["status"], t.get("picked_qty") or 0) for t in tugas(oid)),
        "jurnal": sorted((j["source_type"], j["total_debit"]) for j in je)}


def aksi(c):
    if JENIS == "baris":
        return "POST", f"/special-orders/{c['od']}/items/odi_{c['so']}/cancel", {"reason": "uji titik mati batal"}, {}
    if JENIS == "langsung":
        return "POST", f"/sales-orders/{c['so']}/changes", {**UBAH[JENIS](c["kain"]), "note": "uji titik mati"}, {"key": "k" + c["so"]}
    return "POST", f"/amendments/{c['amd']}/decision", {"action": "approve", "note": "uji titik mati"}, {"u": "manager"}


def sakelar(nilai):
    wajib(call("PUT", "/config/values", {"items": [{"key": "amendment.perubahan_nilai_wajib_setuju", "value": nilai, "scope_type": "global",
                                                    "scope_id": "", "reason": "uji titik mati"}]}), "sakelar")


if __name__ == "__main__":
    if JENIS == "langsung":   # pengaturan berlaku untuk seluruh DB uji: jangan dijalankan bersamaan dengan jenis lain
        sakelar(False)
    try:
        if JENIS == "langsung":
            c = siap()
            a = wajib(post(f"/sales-orders/{c['so']}/changes", {**UBAH[JENIS](c["kain"]), "note": "uji titik mati"}), "langsung")
            assert a["status"] == "auto_applied", "perubahannya menunggu, jadi jalur langsung tidak teruji: " + pendek(a)
        buruk = tiap_titik("koreksi " + JENIS, siap, aksi, lihat, ks)
    finally:
        if JENIS == "langsung":
            sakelar(True)
    sisa = [x["number"] for x in mdb.special_orders.find({"id": {"$in": OD}}) if [i["status"] for i in x["items"]] != ["cancelled", "active"]]
    print("item pesanan khusus belum ikut batal:", sisa) if OD else None
    sys.exit(bool(buruk or sisa))
