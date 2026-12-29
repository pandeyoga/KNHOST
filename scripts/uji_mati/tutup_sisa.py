"""Titik mati dan balapan menutup sisa pesanan, dan batal satu barang pesanan khusus yang sudah diambil gudang (G7-T2 butir 3).
    tutup_sisa.py koreksi|lunas|barang|barang_lunas [k,k,…]   server mati sebelum tulisan ke-k
    tutup_sisa.py balap [n]                      dua proses server: tutup sisa bersamaan dengan kirim, pindai-ambil, atau tutup sisa lagi
koreksi  4 roll dipesan, 2 terkirim, harganya lalu dikoreksi lewat nota, 1 sudah diambil, 1 masih di rak
lunas    sama tanpa koreksi, dibayar lunas di muka: kelebihannya jadi titipan pelanggan
barang   batal satu barang: 1 roll utuh sudah diambil + panjang yang dicadangkan di roll yang belum dipotong. Yang diteruskan sendiri
         ialah pesanan penjualan dan stoknya ("sebagian utuh"); barang di pesanan khususnya ikut batal saat Batalkan ditekan lagi
barang_lunas  sama, dibayar lunas di muka: nota kreditnya menunggu Finance, kelebihan uangnya jadi titipan pelanggan
Satu per satu: penyapu tiap percobaan ikut meneruskan pekerjaan uji lain di DB yang sama, jadi bacaannya bisa separuh jalan."""
import sys
import threading

JENIS, sisa_arg = sys.argv[1], sys.argv[2:]
sys.argv[1:] = ["disiapkan"]   # penyiapan barang dan pembacaan keadaan dipinjam dari titik mati koreksi pesanan

import koreksi_pesanan as kp  # noqa: E402
from alur import *  # noqa: E402,F403
from mati import WAKTU, Server, tiap_titik, tok  # noqa: E402

WAKTU.append("cancel_request.deciding.at")


def pelanggan(cus=None):
    """Pelanggan sendiri tiap percobaan: titipannya tidak bercampur dengan percobaan lain."""
    c = mdb.customers.find_one({"id": "cust_c0209513ccff"}, {"_id": 0})
    baru = {**c, "id": kp.uid("cust"), "code": kp.uid("C"), "name": kp.uid("Toko Tutup Sisa"), "deposit_balance": 0.0}
    baru.pop("saga_lock", None)
    mdb.customers.insert_one(dict(baru))
    return baru


def pindai(t, r):
    return post(f"/outbound/tasks/{t['id']}/scan-pick", {}, params={"roll_id": r["roll_no"]})


def pesan(items, c, **k):
    so = wajib(post("/sales-orders", {
        "customer_id": c["id"], "shipping_address_id": c["addresses"][0]["id"], "entity_id": kp.PT, "payment_term_code": "NET30",
        "items": items, "delivery_date": hari(3), **k}), "SO")
    wajib(konfirmasi(so["id"]), "konfirmasi")
    return so["id"]


def lunasi(oid, c):
    nilai = mdb.sales_orders.find_one({"id": oid})["grand_total"]
    wajib(post("/ar-receipts", {"customer_id": c["id"], "entity_id": kp.PT, "amount": nilai, "method": "transfer", "account_id": BANK[kp.PT],
                                "reference_no": kp.uid("R"), "allocations": [{"order_id": oid, "amount": nilai}]}), "lunas")


def siap():
    merah, c = kp.barang("Katun Merah", 10000), pelanggan()
    oid = pesan([{"product_id": merah, "quantity": 200, "unit": "meter"}], c)
    if JENIS == "lunas":
        lunasi(oid, c)
    t = tugas(oid)[0]
    post(f"/outbound/tasks/{t['id']}/release", {})
    rolls = list(mdb.inventory_rolls.find({"reserved_ref.id": oid}).sort("id", 1))
    [wajib(pindai(t, r), "ambil") for r in rolls[:2]]
    lewati_cek_muat(oid)
    terbit(oid)
    if JENIS == "koreksi":
        a = wajib(post(f"/sales-orders/{oid}/changes", {"lines": [{"product_id": merah, "price": 9000}], "note": "uji titik mati"}), "harga")
        if a["status"] == "pending_approval":
            wajib(post(f"/amendments/{a['id']}/decision", {"action": "approve", "note": "uji titik mati"}, u="manager"), "setuju")
        assert mdb.credit_notes.find_one({"order_id": oid, "source": "amendment"}), "harganya tidak dikoreksi lewat nota"
    wajib(pindai(t, rolls[2]), "ambil lagi")
    lewati_cek_muat(oid)
    assert mdb.sales_orders.find_one({"id": oid})["status"] == "partially_shipped"
    return {"so": oid, "kain": {"merah": merah}, "roll": [r["id"] for r in rolls], "cus": c["id"], "tugas": t["id"]}


def siap_barang():
    merah, linen, c = kp.barang("Katun Merah", 10000), kp.barang("Linen Polos", 15000), pelanggan()
    oid = pesan([{"product_id": merah, "quantity": 100, "unit": "meter"}, {"product_id": linen, "quantity": 70, "unit": "meter"}], c)
    if JENIS == "barang_lunas":
        lunasi(oid, c)
    mdb.sales_orders.update_one({"id": oid, "items.product_id": linen}, {"$set": {"items.$.special_order_item_id": "odi_" + oid}})
    od = {"id": kp.uid("od"), "number": kp.uid("OD"), "status": "in_fulfillment", "entity_id": kp.PT, "customer_id": c["id"], "linked_sales_order_id": oid,
          "created_at": kp.kini(), "updated_at": kp.kini(), "items": [
              {"id": "odi_" + oid, "status": "active", "product_id": linen, "quantity": 70, "unit": "meter"},
              {"id": "odj_" + oid, "status": "active", "product_id": merah, "quantity": 100, "unit": "meter"}]}
    mdb.special_orders.insert_one(od)
    t = next(x for x in tugas(oid) if x["product_id"] == linen)
    post(f"/outbound/tasks/{t['id']}/release", {})
    mdb.inventory_rolls.update_many({"product_id": linen}, {"$set": {"bin_id": "bin_uji", "bin_code": "U-1"}})
    r = mdb.inventory_rolls.find_one({"reserved_ref.id": oid, "product_id": linen})
    wajib(pindai(t, r), "ambil")
    assert mdb.inventory_rolls.find_one({"length_reservations.ref.id": oid, "product_id": linen}), "tidak ada cadangan potong"
    return {"so": oid, "kain": {"merah": merah, "linen": linen}, "cus": c["id"], "od": od["id"], "tugas": t["id"],
            "roll": sorted(x["id"] for x in mdb.inventory_rolls.find({"product_id": linen}))}


def lihat(c):
    so = mdb.sales_orders.find_one({"id": c["so"]})
    cs = so.get("closed_short") or {}
    rl = [mdb.inventory_rolls.find_one({"id": r}) for r in c["roll"]]
    od = mdb.special_orders.find_one({"id": c.get("od")}) or {}
    return {**kp.lihat(c), "tutup": [cs.get(k) for k in ("grand_total_before", "grand_total_after", "remaining_value", "excess_to_deposit")],
            "dasar_komisi": (cs.get("commission_basis") or {}).get("grand_total"), "paid": round(so.get("paid_total") or 0, 2),
            "permintaan_batal": [r["status"] for r in so.get("cancel_requests") or []],
            "kejadian": sum(x.get("event") == "remaining_closed" for x in so.get("timeline") or []),
            "semua_tugas": sorted((t["quantity"], t["status"], "saga_lock" in t) for t in tugas(c["so"])),
            "rak": sorted((r["status"], bool(r.get("reserved_ref")), bool(r.get("bin_id")), bool(r.get("return_to_rack")), r.get("length_reserved") or 0) for r in rl),
            "mutasi": sorted(m["quantity"] for m in mdb.inventory_movements.find({"source_document": c["so"], "movement_type": "release_reservation"})),
            "saldo_stok": sorted((n, b.get("available_qty") or 0, b.get("reserved_qty") or 0, b.get("committed_qty") or 0, b.get("picked_qty") or 0)
                                 for n, p in c["kain"].items() for b in mdb.inventory_balances.find({"product_id": p})),
            "titipan": round(mdb.customers.find_one({"id": c["cus"]}).get("deposit_balance") or 0, 2), "od": [i["status"] for i in od.get("items") or []]}


def aksi(c):
    if JENIS.startswith("barang"):
        return "POST", f"/special-orders/{c['od']}/items/odi_{c['so']}/cancel", {"reason": "uji titik mati batal"}, {}
    return "POST", f"/sales-orders/{c['so']}/close-remaining", {"reason": "toko cukup sebagian"}, {}


def beres_barang(t):
    """Pesanan penjualan dan stok barang yang dibatalkan sudah tuntas: tidak ada roll, cadangan, tugas, atau kunci yang tersisa."""
    return t["so"][1] is False and t["so"][6] == 1 and [b[0] for b in t["baris"]] == ["merah"] and not t["roll"]["linen"][0] \
        and not any(x[4] for x in t["rak"]) and [x[3] for x in t["rak"]].count(True) == 1 and len(t["mutasi"]) == 2 \
        and all(s[2:] == (0, 0, 0) for s in t["saldo_stok"] if s[0] == "linen") and len(t["tugas"]) == 1 \
        and (JENIS == "barang" or t["paid"] == t["so"][2] and t["titipan"] > 0)


def balap(n):
    """Tutup sisa bertemu perintah lain pada pesanan yang sama. Yang keluar = yang ditagih, tidak ada roll yang tertinggal dipesan."""
    global JENIS
    JENIS, buruk, dua = "koreksi", 0, [Server(), Server()]
    tok("admin")
    def kirim_sisa(c):
        mdb.perjalanan_kirim.update_many({"muatan.order_id": c["so"], "status": "disusun"}, {"$set": {"status": "selesai"}})
        p = susun_truk(c["so"])
        return f"/outbound/so/{c['so']}/dispatch-batch", {"roll_ids": [x["id"] for m in isi_truk(p)["muatan"] for x in [{"id": i} for i in m["roll_ids"]]]}, {
            "warehouse_id": mdb.wms_tasks.find_one({"id": c["tugas"]})["warehouse_id"], "perjalanan_id": p}
    lawan = {"kirim": kirim_sisa,
             "pindai-ambil": lambda c: (f"/outbound/tasks/{c['tugas']}/scan-pick", {}, {"roll_id": mdb.inventory_rolls.find_one({"id": c["roll"][3]})["roll_no"]}),
             "tutup sisa": lambda c: (*aksi(c)[1:3], None)}
    for nama, isi in lawan.items():
        macam = {}
        for _ in range(n):
            c, jawab, pagar = siap(), [None, None], threading.Barrier(2)

            def satu(i, minta, jawab=jawab, pagar=pagar):
                pagar.wait()
                jawab[i] = dua[i]("POST", minta[0], minta[1], params=minta[2])
            ts = [threading.Thread(target=satu, args=x) for x in ((0, (*aksi(c)[1:3], None)), (1, isi(c)))]
            [t.start() for t in ts]
            [t.join() for t in ts]
            kode = tuple(j[0] for j in jawab)
            if jawab[0][0] != 200 and nama != "tutup sisa":   # kalah lebih dulu: pesanannya masih bisa ditutup sesudahnya
                kode += (post(aksi(c)[1], aksi(c)[2])[0],)
            so, keluar = mdb.sales_orders.find_one({"id": c["so"]}), 0.0
            for r in mdb.inventory_rolls.find({"id": {"$in": c["roll"]}}):
                keluar += r["length_remaining"] if r["status"] in ("in_transit_sales", "sold", "delivered") else 0
            kirim = sum(t.get("shipped_qty") or 0 for t in tugas(c["so"]))
            sj = [s["id"] for s in mdb.shipments.find({"order_id": c["so"]})]
            buku = sum(j["total_debit"] for j in mdb.journal_entries.find({"source_type": "shipment_revenue", "source_id": {"$in": sj}, "status": {"$ne": "void"}}))
            nota = sum((-1 if x["kind"] == "credit_note" else 1) * x["gross_amount"] for x in mdb.credit_notes.find({"order_id": c["so"], "status": {"$ne": "void"}}))
            ok = 200 in kode and keluar == kirim == sum(i["base_quantity"] for i in so["items"]) and "saga_lock" not in so and so["status"] == "shipped" \
                and not mdb.inventory_rolls.find_one({"$or": [{"reserved_ref.id": c["so"], "status": {"$nin": ["in_transit_sales", "sold", "delivered"]}},
                                                              {"length_reservations.ref.id": c["so"]}]}) \
                and not mdb.wms_tasks.find_one({"order_id": c["so"], "$or": [{"saga_lock": {"$exists": True}}, {"status": {"$nin": ["dispatched", "cancelled"]}}]}) \
                and abs(so["grand_total"] + nota - kirim * 9000 * 1.11) < 1 and len([x for x in so.get("timeline") or [] if x["event"] == "remaining_closed"]) == 1
            macam[(*kode, kirim)] = macam.get((*kode, kirim), 0) + 1
            buruk += not ok
            if not ok:
                print("BURUK", nama, kode, pendek({"so": so["status"], "keluar": keluar, "kirim": kirim, "buku": buku, "total": so["grand_total"], "nota": nota}, 500),
                      pendek([j[1] for j in jawab], 400), pendek(lihat(c), 900), flush=True)
        print(f"== balap tutup sisa lawan {nama}: {macam}", flush=True)
    [s.tutup() for s in dua]
    print(f"== balap: {'LULUS' if not buruk else str(buruk) + ' BURUK'}", flush=True)
    return buruk


if __name__ == "__main__":
    if JENIS == "balap":
        sys.exit(bool(balap(int(sisa_arg[0]) if sisa_arg else 6)))
    ks = [int(x) for x in sisa_arg[0].split(",")] if sisa_arg else None
    sys.exit(bool(tiap_titik("tutup sisa " + JENIS, siap_barang if JENIS.startswith("barang") else siap, aksi, lihat, ks,
                             bertahap=(lambda t: t["od"][0] == "active" and beres_barang(t)) if JENIS.startswith("barang") else None)))
