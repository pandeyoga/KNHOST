"""ALUR-KIRIM di MongoDB asli: tiga kejadian yang memindahkan stok atau uang, masing-masing dimatikan di tiap titik tulis dan ditekan dua orang
sekaligus dari dua server.

    python kirim_transit.py bawa      [mati|bersamaan] [dari] [sampai] [tiap]     Bawa ke Transit
    python kirim_transit.py tiba      [mati|bersamaan] [dari] [sampai]     Sudah tiba
    python kirim_transit.py lepas     [mati] [dari] [sampai] [tiap]        pesanan dibatalkan, atau sisanya ditutup, selagi sebagian barangnya masih dibawa
    python kirim_transit.py berangkat [mati|beku|bersamaan] [dari] [sampai]
                                      satu truk, tiga pesanan, dua PT. Mati lalu bergantian: tombolnya ditekan lagi, orang lain membatalkan
                                      salah satu pesanannya, atau penyapu yang meneruskan. Beku: roll ditahan atau diopname di selanya
    python kirim_transit.py soreang   [mati] [dari] [sampai]               gudang bergerbang tanpa Transit: surat jalan dulu, lalu berangkat;
                                      servernya dimatikan di tiap titik tulis kedua tahap itu
    python kirim_transit.py serahkan  [mati|bersamaan] [dari] [sampai]     Diambil pelanggan dengan kode
    python kirim_transit.py berangkat titik                                daftar tulisannya saja, untuk membandingkan dua versi kode

Harapannya selalu sama: semua pesanan di truk keluar atau tidak satu pun; roll, mutasi, saldo, jurnal, dan tagihannya pas; tidak ada yang buntu.
"""
import sys
import uuid
from concurrent.futures import ThreadPoolExecutor

from alur import *  # noqa: F403
from mati import Server, bekukan, bunuh, kini, mundurkan, nyalakan_lagi, sehat, tok

ARG = sys.argv[1:] + [""] * 5
LANGKAH = int(ARG[4] or 1)      # tiap titik ke berapa
BURUK = []
KSC, CST = "ent_ksc", "ent_47fee513bc4b"
G = {w["code"]: w["id"] for w in mdb.warehouses.find({"code": {"$regex": "^(RCM|SRG)"}})}


def cek(benar, apa, rinci=""):
    print(("OK    " if benar else "BURUK ") + apa + ("" if benar else f"  → {pendek(rinci, 900)}"), flush=True)
    if not benar:
        BURUK.append(apa)


# ── data: barang baru bertag di gudangnya sendiri, jadi saldonya bisa dihitung persis ───────────────────────────────
def barang_baru(gudang, *panjang, ent=KSC):
    n = uuid.uuid4().hex[:8]
    p, lot = f"prd_tr_{n}", f"LOT-TR-{n}"
    mdb.products.insert_one({"id": p, "sku": f"TR-{n}".upper(), "name": f"Kain Transit {n}", "price": 50000.0, "base_unit": "meter", "status": "active", "lifecycle": "produksi", "category": "uji",
                             "harga_pokok": 4000, "fabric_type": "woven", "line_code": "printing"})
    rs = [{"id": f"roll_tr_{n}_{i}", "roll_no": f"RL-TR{n}-{i}".upper(), "product_id": p, "owner_entity_id": ent, "ownership_type": "internal", "warehouse_id": G[gudang], "status": "available",
           "active_movement": None, "length_remaining": x, "length_initial": x, "unit": "meter", "lot": lot, "dye_lot": lot, "lot_id": lot, "grade": "A", "stage": "finished", "unit_cost": 4000,
           "base_unit_cost": 4000, "reserved_ref": None, "created_at": kini(), "updated_at": kini(), "fabric_type": "woven", "line_code": "printing", "rfid_tag_id": f"tag_tr_{n}_{i}"} for i, x in enumerate(panjang)]
    mdb.rfid_tags.insert_many([{"id": r["rfid_tag_id"], "epc": f"E2{uuid.uuid4().hex[:22]}".upper(), "status": "active", "roll_id": r["id"], "roll_no": r["roll_no"], "product_id": p, "owner_entity_id": ent,
                                "created_at": kini()} for r in rs])
    mdb.inventory_rolls.insert_many([dict(r) for r in rs])
    mdb.inventory_balances.insert_one({"id": f"bal_tr_{n}", "product_id": p, "warehouse_id": G[gudang], "owner_entity_id": ent, "available_qty": sum(panjang), "on_hand_qty": sum(panjang), "updated_at": kini()})
    return rs


def toko_baru(ent):
    """Pelanggan PT ini tanpa tagihan lama: salinan pelanggan yang aktif, jadi batas kreditnya tidak menahan uji."""
    c = mdb.customers.find_one({"entity_id": ent, "status": "active", "addresses.0": {"$exists": True}}, {"_id": 0})
    n = uuid.uuid4().hex[:8]
    mdb.customers.insert_one({**c, "id": f"cust_tr_{n}", "code": f"TR-{n}".upper(), "name": f"Toko Transit {n}", "credit_limit": 10 ** 12})
    return f"cust_tr_{n}"


TOKO = {KSC: "cust_c0209513ccff", CST: toko_baru(CST)}


def pesanan(*barang, ent=KSC):
    """Pesanan yang semua rollnya sudah dipindai di gudangnya masing-masing. → {so, ent, rolls}."""
    c = mdb.customers.find_one({"id": TOKO[ent]})
    so = wajib(post("/sales-orders", {"customer_id": c["id"], "shipping_address_id": c["addresses"][0]["id"], "entity_id": ent, "payment_term_code": "NET30", "allow_backorder": False,
                                      "delivery_date": hari(0), "items": [{"product_id": rs[0]["product_id"], "quantity": sum(r["length_remaining"] for r in rs), "unit": "meter"} for rs in barang]}, ent=ent), "SO")
    wajib(konfirmasi(so["id"], ent), "konfirmasi")
    x = [j for j in ambil(so["id"], ent) if j[0] != 200]
    if x:
        raise RuntimeError(("ambil", x[:2]))
    return {"so": so["id"], "ent": ent, "rolls": [r["id"] for rs in barang for r in rs], "barang": [rs[0]["product_id"] for rs in barang]}


def tiba_semua(*cs):
    for c in cs:
        ke_tempat_muat(c["so"], c["ent"])


# ── yang harus selalu benar ─────────────────────────────────────────────────────────────────────────────────────────
def ganjil(c):
    """Yang tidak pas pada satu pesanan antara surat jalan, roll, alokasi, tugas, mutasi, saldo, jurnal, dan tagihan. [] = semuanya pas."""
    out, so = [], mdb.sales_orders.find_one({"id": c["so"]})
    sj = list(mdb.shipments.find({"order_id": c["so"], "status": {"$nin": ["cancelled", "void"]}}))
    rolls = {r["id"]: r for r in mdb.inventory_rolls.find({"id": {"$in": c["rolls"]}})}
    di, jumlah = sorted(x["roll_id"] for s in sj for x in s["rolls"]), round(sum(s["qty"] for s in sj), 2)
    keluar = sorted(i for i, r in rolls.items() if r["status"] == "in_transit_sales")
    if di != keluar or len(di) != len(set(di)):
        out.append(f"roll keluar {len(keluar)}, di surat jalan {len(di)}")
    if di and len({s["shipment_no"] for s in sj}) != 1:
        out.append(f"nomor {sorted({s['shipment_no'] for s in sj})}")
    gerak = sum(-m["quantity"] for m in mdb.inventory_movements.find({"source_document": c["so"], "roll_id": {"$in": c["rolls"]}, "movement_type": {"$in": ["outbound_ship", "outbound_ship_cancelled"]}}))
    if abs(gerak - jumlah) > 0.02:
        out.append(f"mutasi keluar {gerak:.2f}, surat jalan {jumlah}")
    ts = [t for t in tugas(c["so"]) if t["status"] != "cancelled"]
    if so["status"] != "cancelled":
        total = round(sum(mdb.inventory_rolls.find_one({"id": i})["length_remaining"] for i in c["rolls"]), 2)
        if abs(sum(t["quantity"] for t in ts) - c.get("pesan", total)) > 0.02 or abs(sum(t["shipped_qty"] for t in ts) - jumlah) > 0.02:
            out.append(f"tugas {[(t['warehouse_id'][-4:], t['status'], t['quantity'], t['picked_qty'], t['shipped_qty']) for t in ts]} pesanan {c.get('pesan', total)}")
        pindai = [e["roll_id"] for t in ts for e in t["scan_log"] if e["scan_type"] == "pick"]
        if len(pindai) != len(set(pindai)):
            out.append("roll tercatat diambil di dua tugas")
        for a in so["allocations"]:
            salah = [x["roll_id"] for x in a["rolls"] if rolls.get(x["roll_id"]) and rolls[x["roll_id"]]["warehouse_id"] != a["warehouse_id"]]
            if salah:
                out.append(f"alokasi di {a['warehouse_id'][-4:]}, rollnya di tempat lain")
    elif sj or mdb.inventory_rolls.count_documents({"reserved_ref.id": c["so"]}):
        out.append("pesanan batal masih memegang roll")
    je = list(mdb.journal_entries.find({"source_type": "shipment_revenue", "source_id": {"$in": [s["id"] for s in sj]}, "status": {"$ne": "void"}, "reversed": {"$ne": True}}))
    if any(s.get("gl_status") != "posted" for s in sj) or len(je) != len(sj):
        out.append(f"jurnal {[s.get('gl_status') for s in sj]} {len(je)}")
    baris = [x for p in mdb.payment_plans.find({"doc_id": c["so"], "status": "active"}) for x in p["lines"] if x.get("source_type") == "shipment"]
    if {x["source_id"] for x in baris} != {s["shipment_no"] for s in sj}:
        out.append(f"tagihan {[x['source_id'] for x in baris]}")
    for pid in c["barang"]:
        per = {}
        for r in mdb.inventory_rolls.find({"product_id": pid}):
            if r["status"] not in ("in_transit_sales", "in_transit_transfer", "delivered"):
                per[r["warehouse_id"]] = round(per.get(r["warehouse_id"], 0) + r["length_remaining"], 2)
        saldo = {b["warehouse_id"]: round(b.get("on_hand_qty") or 0, 2) for b in mdb.inventory_balances.find({"product_id": pid}) if b.get("on_hand_qty")}
        if saldo != per:
            out.append(f"saldo {saldo} roll {per}")
    if any("saga_lock" in t for t in tugas(c["so"])) or mdb.niat_transaksi.count_documents({"gl_status": {"$in": ["pending", "failed"]}, "$or": [{"isi.order_ids": c["so"]}, {"isi.order_id": c["so"]}]}):
        out.append("masih ada yang menggantung")
    return out


def lepas_kunci():
    """Kunci pesanan dan truknya lepas sendiri 60 detik sesudah servernya mati; di sini tidak ditunggu. Selain itu tidak ada yang dimajukan."""
    mdb.order_work_locks.delete_many({})
    mdb.idempotency_keys.delete_many({"status": "in_progress"})


# ── Bawa ke Transit dan Sudah tiba ──────────────────────────────────────────────────────────────────────────────────
def siap_bawa():
    c = pesanan(barang_baru("RCM-WOVEN", 50.0, 51.0, 52.0), barang_baru("RCM-KNITTING", 30.0))
    c["w"] = c["rolls"][:3]
    return c


def aksi_bawa(c):
    return "POST", f"/picking-list/{G['RCM-WOVEN']}/{c['so']}/-/bawa", {"roll_ids": c["w"]}, {}


def dok(c):
    return list(mdb.warehouse_transfers.find({"sales_order_id": c["so"], "jenis": "bawa_transit", "status": {"$ne": "cancelled"}}))


def bawa_mati(dari, sampai):
    for k in range(dari, sampai + 1, LANGKAH):
        c = siap_bawa()
        m, p, b, kw = aksi_bawa(c)
        mati, r, log = bunuh(k, m, p, b, **kw)
        if not mati:
            cek(r[0] == 200 and len(dok(c)) == 1 and not ganjil(c), f"bawa: tanpa mati, {len(log)} tulisan", (r[1] if r[0] != 200 else "", ganjil(c)))
            break
        lepas_kunci()
        cara = ("tekan lagi", "pesanan dibatalkan", "penyapu")[k % 3]
        if cara == "penyapu":
            mundurkan(kini()[:10], {x.split(".")[0] for x in log})
            nyalakan_lagi()
        elif cara == "pesanan dibatalkan":
            y = post(f"/sales-orders/{c['so']}/cancel", {"reason": "toko batal beli"})
            for t in dok(c):
                if t["status"] == "returning":
                    y = post(f"/bawaan/{t['id']}/kembali", {"jumlah": len([r for r in c["w"] if mdb.inventory_rolls.find_one({"id": r})["status"] == "in_transit_transfer"])})
            bebas = mdb.inventory_rolls.count_documents({"id": {"$in": c["rolls"]}, "status": "available", "reserved_ref": None})
            cek(y[0] == 200 and bebas == 4 and not ganjil(c), f"bawa k={k:2} mati di {log[-1]:46} → {cara}", (y[1] if y[0] != 200 else "", bebas, ganjil(c)))
            continue
        y = post(p, b, **kw)
        jalan = [mdb.inventory_rolls.find_one({"id": i})["status"] for i in c["w"]]
        hidup = [t for t in dok(c) if t["status"] == "dispatched"]
        cek(y[0] == 200 and jalan == ["in_transit_transfer"] * 3 and len(hidup) == 1 and len(hidup[0]["items"][0]["rolls"]) == 3 and not ganjil(c), f"bawa k={k:2} mati di {log[-1]:46} → {cara} {y[0]}", (y[1] if y[0] != 200 else "", jalan, len(hidup), ganjil(c)))


def bawa_bersamaan(dari, sampai):
    srv = [Server(), Server()]
    for i in range(6):
        c = siap_bawa()
        m, p, b, kw = aksi_bawa(c)
        with ThreadPoolExecutor(4) as ex:
            ks = [ex.submit(srv[0], m, p, b, **kw), ex.submit(srv[1], m, p, b, "wh.admin"), ex.submit(srv[0], "POST", p, {"roll_ids": c["w"][:1]})]
            if i % 2:
                ks.append(ex.submit(srv[1], "POST", f"/sales-orders/{c['so']}/cancel", {"reason": "toko batal beli"}))
            j = [k.result() for k in ks]
        isi = [x["roll_id"] for t in dok(c) for it in t["items"] for x in it["rolls"]]
        batal = mdb.sales_orders.find_one({"id": c["so"]})["status"] == "cancelled"
        jadi = [i for x, ids in zip(j, (c["w"], c["w"], c["w"][:1])) if x[0] == 200 for i in ids]      # yang kalah ditolak seluruhnya, bukan sebagian
        cek(len(isi) == len(set(isi)) and (batal or isi and set(isi) <= set(jadi)) and not ganjil(c), f"bawa bersamaan [{i}] {[x[0] for x in j]}{' (dibatalkan)' if batal else ''}: tiap roll di satu dokumen", (isi, ganjil(c)))


def siap_tiba():
    c = siap_bawa()
    m, p, b, kw = aksi_bawa(c)
    c["b"] = wajib(post(p, b, **kw), "bawa")["bawaan"]["id"]
    return c


def tiba_mati(dari, sampai):
    for k in range(dari, sampai + 1, LANGKAH):
        c = siap_tiba()
        p, b = f"/bawaan/{c['b']}/tiba", {"jumlah": 3}
        mati, r, log = bunuh(k, "POST", p, b)
        if not mati:
            cek(r[0] == 200 and not ganjil(c), f"tiba: tanpa mati, {len(log)} tulisan", (r[1] if r[0] != 200 else "", ganjil(c)))
            break
        lepas_kunci()
        if k % 2:
            mundurkan(kini()[:10], {x.split(".")[0] for x in log})
            nyalakan_lagi()
        y = post(p, {"roll_ids": c["w"]})
        if y[0] == 409:
            y = post(p, {"roll_ids": c["w"]})
        t = [t for t in tugas(c["so"]) if t["warehouse_id"] == G["RCM-TRANSIT"] and t["status"] != "cancelled"]
        k_ = siap_dimuat(c["so"])
        cek(y[0] == 200 and y[1]["status"] == "selesai" and len(t) == 1 and len(t[0]["scan_log"]) == 3 and len(k_) == 1 and k_[0]["siap"]["roll"] == 3 and not ganjil(c),
            f"tiba k={k:2} mati di {log[-1]:46} → {'penyapu' if k % 2 else 'tekan lagi'} {y[0]}", (y[1] if y[0] != 200 else y[1]["status"], len(t), len(k_), ganjil(c)))


def tiba_bersamaan(dari, sampai):
    srv = [Server(), Server()]
    for i in range(6):
        c = siap_tiba()
        p = f"/bawaan/{c['b']}/tiba"
        with ThreadPoolExecutor(4) as ex:
            ks = [ex.submit(srv[0], "POST", p, {"jumlah": 3}), ex.submit(srv[1], "POST", p, {"roll_ids": c["w"][:2]}, "wh.admin"),
                  ex.submit(srv[1], "POST", f"/bawaan/{c['b']}/batal", {"alasan": "salah gudang"}) if i % 2 else ex.submit(srv[0], "POST", f"/sales-orders/{c['so']}/cancel", {"reason": "toko batal beli"})]
            j = [k.result() for k in ks]
        cek(not ganjil(c), f"tiba bersamaan [{i}] {[x[0] for x in j]}", (ganjil(c), [x[1] for x in j if x[0] != 200]))


# ── Tidak dipesan lagi selagi sebagian masih dibawa ─────────────────────────────────────────────────────────────────
def siap_lepas(cara):
    """Tiga roll Woven dibawa, satu sudah tiba. `tutup`: roll Knitting-nya sudah berangkat lebih dulu, jadi sisanya bisa ditutup."""
    c = siap_bawa()
    if cara == "tutup":
        ke_transit_ = post(f"/picking-list/{G['RCM-KNITTING']}/{c['so']}/-/bawa", {"roll_ids": c["rolls"][3:]})
        wajib(post(f"/bawaan/{wajib(ke_transit_, 'bawa knitting')['bawaan']['id']}/tiba", {"jumlah": 1}), "tiba knitting")
        berangkatkan(izinkan(buat_pengiriman(siap_dimuat(c["so"]))))
        c["pesan"] = 30.0
    m, p, b, kw = aksi_bawa(c)
    c["b"] = wajib(post(p, b, **kw), "bawa")["bawaan"]["id"]
    wajib(post(f"/bawaan/{c['b']}/tiba", {"roll_ids": c["w"][:1]}), "tiba sebagian")
    return c


def lepas_mati(dari, sampai):
    for cara, ujung in (("batal", "cancel"), ("tutup", "close-remaining")):
        for k in range(dari, sampai + 1, LANGKAH):
            c = siap_lepas(cara)
            p, b = f"/sales-orders/{c['so']}/{ujung}", {"reason": "toko cukup segini saja"}
            mati, r, log = bunuh(k, "POST", p, b)
            lepas_kunci()
            if mati:
                mundurkan(kini()[:10], {x.split(".")[0] for x in log})
                nyalakan_lagi()
            y = post(p, b) if mati else r      # sudah selesai → ditolak dengan kalimatnya, bukan dikerjakan dua kali
            so = mdb.sales_orders.find_one({"id": c["so"]})
            t = mdb.warehouse_transfers.find_one({"id": c["b"]})
            draf = [x["roll_id"] for q in mdb.putaway_orders.find({"items.roll_id": {"$in": c["w"]}, "status": {"$ne": "cancelled"}}) for x in q["items"] if x["roll_id"] in c["w"]]
            z = post(f"/bawaan/{c['b']}/kembali", {"jumlah": 2})
            bebas = mdb.inventory_rolls.count_documents({"id": {"$in": c["w"]}, "status": "available", "reserved_ref": None})
            jadi = so["status"] == "cancelled" if cara == "batal" else bool(so.get("closed_short"))
            cek(jadi and t["status"] == "returning" and draf == c["w"][:1] and z[0] == 200 and bebas == 3 and not ganjil(c),
                f"lepas {cara} k={k:3} {'mati di ' + log[-1] if mati else f'tanpa mati, {len(log)} tulisan'} → {y[0]}", (y[1] if y[0] != 200 else "", so["status"], t["status"], len(draf), z[0], bebas, ganjil(c)))
            if not mati:
                break


# ── Berangkat: satu truk, tiga pesanan, dua PT ──────────────────────────────────────────────────────────────────────
def siap_truk():
    cs = [pesanan(barang_baru("RCM-WOVEN", 50.0, 51.0), barang_baru("RCM-KNITTING", 30.0)), pesanan(barang_baru("RCM-KNITTING", 40.0)), pesanan(barang_baru("RCM-WOVEN", 45.0, ent=CST), ent=CST)]
    tiba_semua(*cs)
    p = buat_pengiriman([siap_dimuat(c["so"], c["ent"])[0] for c in cs])
    return {"cs": cs, "p": p["id"], "surat": [m["surat"]["nomor"] for m in p["muatan"]]}


def aksi_truk(c):
    return "POST", f"/logistics/perjalanan/{c['p']}/berangkat", {"tahap": "berangkat"}, dict(LOG)


def truk_pas(c, harus=None):
    """Semua pesanan di truk keluar bersama atau tidak satu pun, dan perjalanannya sesuai. `harus` = pesanan yang wajib keluar."""
    out = [f"pesanan {i + 1}: {x}" for i, y in enumerate(c["cs"]) for x in ganjil(y)]
    keluar = [mdb.shipments.count_documents({"order_id": y["so"], "status": {"$ne": "cancelled"}}) > 0 for y in c["cs"]]
    p = mdb.perjalanan_kirim.find_one({"id": c["p"]})
    if harus is not None and keluar != harus:
        out.append(f"keluar {keluar}, seharusnya {harus}")
    di = [y["so"] in {m["order_id"] for m in p["muatan"]} for y in c["cs"]]
    if [k for k, d in zip(keluar, di) if d] not in ([True] * sum(di), [False] * sum(di)):
        out.append(f"keluar sebagian {keluar}")
    if any(keluar) != (p["status"] == "berangkat"):
        out.append(f"truk {p['status']}, keluar {keluar}")
    kirim = list(mdb.logistics_deliveries.find({"perjalanan_id": c["p"], "status": {"$ne": "cancelled"}}))
    if len(kirim) != sum(keluar) or any(d["status"] != "in_transit" for d in kirim):
        out.append(f"pengiriman {[d['status'] for d in kirim]}")
    return out


def berangkat_mati(dari, sampai):
    for k in range(dari, sampai + 1, LANGKAH):
        c = siap_truk()
        m, p, b, kw = aksi_truk(c)
        mati, r, log = bunuh(k, m, p, b, **kw)
        if not mati:
            cek(r[0] == 200 and not truk_pas(c, [True] * 3), f"berangkat: tanpa mati, {len(log)} tulisan", (r[1] if r[0] != 200 else "", truk_pas(c, [True] * 3)))
            break
        lepas_kunci()
        cara, harus = ("tekan lagi", "satu pesanan dibatalkan", "penyapu")[k % 3], [True] * 3
        if cara == "penyapu":
            mundurkan(kini()[:10], {x.split(".")[0] for x in log})
            nyalakan_lagi()
        elif cara == "satu pesanan dibatalkan":
            y = post(f"/sales-orders/{c['cs'][1]['so']}/cancel", {"reason": "toko batal beli"})
            if y[0] == 200:
                harus = [True, False, True]
            elif not all(mdb.shipments.count_documents({"order_id": x["so"]}) for x in c["cs"]):
                cek(False, f"berangkat k={k:2} mati di {log[-1]:46} → pembatal tertahan", y[1])
                continue
        y = post(p, b, **kw)
        z = truk_pas(c, harus)
        cek(y[0] == 200 and not z, f"berangkat k={k:3} mati di {log[-1]:46} → {cara} {y[0]}", (y[1] if y[0] != 200 else "", z))


def berangkat_beku(dari, sampai):
    """Roll pesanan ketiga ditahan, atau pesanan kedua dibatalkan, tepat selagi truknya sedang diberangkatkan server yang membeku."""
    for k in range(dari, sampai + 1, LANGKAH):
        c = siap_truk()
        rid = c["cs"][2]["rolls"][0]
        sela = (lambda: post(f"/inventory/rolls/{rid}/hold", {"reason": "kena air banyak sekali"}, u="wh.admin", ent=CST)) if k % 2 else (lambda: mdb.inventory_rolls.update_one({"id": rid}, {"$set": {"length_remaining": 44.0}}))
        m, p, b, kw = aksi_truk(c)
        beku, _y, r, log = bekukan(k, sela, m, p, b, **kw)
        if not beku:
            cek(r[0] == 200 and not truk_pas(c), f"berangkat beku: tanpa beku, {len(log)} tulisan", truk_pas(c))
            break
        lepas_kunci()
        if r[0] != 200:      # tidak jadi: kirimannya dikeluarkan, truknya tetap bisa jalan; atau rollnya hanya memendek
            y = post(p, b, **kw)
            if y[0] != 200:
                mu = next(m["id"] for m in mdb.perjalanan_kirim.find_one({"id": c["p"]})["muatan"] if m["order_id"] == c["cs"][2]["so"])
                wajib(post(f"/logistics/perjalanan/{c['p']}/muatan/{mu}/keluarkan", {"alasan": "rollnya ditahan"}, **LOG), "keluarkan")
                y = post(p, b, **kw)
            r = y
        c["cs"][2]["pesan"] = 45.0
        z = [x for x in truk_pas(c) if "saldo" not in x or k % 2]
        cek(r[0] == 200 and not z, f"berangkat beku k={k:3} di {log[-1]:46} → {'ditahan' if k % 2 else 'memendek'} → {r[0]}", (r[1] if r[0] != 200 else "", z))


def berangkat_bersamaan(dari, sampai):
    srv = [Server(), Server()]
    for i in range(6):
        c = siap_truk()
        m, p, b, kw = aksi_truk(c)
        with ThreadPoolExecutor(5) as ex:
            ks = [ex.submit(srv[0], m, p, b, **kw), ex.submit(srv[1], m, p, b, "admin")]
            if i % 3 == 1:
                ks.append(ex.submit(srv[1], "POST", f"/sales-orders/{c['cs'][1]['so']}/cancel", {"reason": "toko batal beli"}))
            if i % 3 == 2:
                mu = mdb.perjalanan_kirim.find_one({"id": c["p"]})["muatan"][2]["id"]
                ks.append(ex.submit(srv[0], "POST", f"/logistics/perjalanan/{c['p']}/muatan/{mu}/keluarkan", {"alasan": "tidak jadi ikut"}, "admin"))
            j = [k.result() for k in ks]
        if mdb.perjalanan_kirim.find_one({"id": c["p"]})["status"] == "disusun":
            j.append(post(p, b, **kw))
        z = truk_pas(c)
        cek(not z and mdb.perjalanan_kirim.find_one({"id": c["p"]})["status"] == "berangkat", f"berangkat bersamaan [{i}] {[x[0] for x in j]}: semua pesanan sekali", (z, [x[1] for x in j if x[0] != 200]))


def berangkat_titik(dari, sampai):
    c = siap_truk()
    m, p, b, kw = aksi_truk(c)
    _mati, r, log = bunuh(0, m, p, b, **kw)
    print("\n".join(f"TITIK {i} {x}" for i, x in enumerate(log, 1)), flush=True)
    cek(r[0] == 200, f"{len(log)} tulisan", r[1])


# ── Soreang: gudang bergerbang yang mengirim langsung, dua tahap ────────────────────────────────────────────────────
def siap_soreang(tahap):
    mdb.warehouses.update_one({"id": G["SRG-01"]}, {"$set": {"gate_config.has_gate": True, "gate_config.confirm_mode": "gate", "gate_config.pairs": [
        {"name": "Pintu 1", "in_device_id": "", "out_device_id": "dev_uji_srg", "layout": "terpisah"}]}})
    cs = [pesanan(barang_baru("SRG-01", 50.0, 51.0), barang_baru("SRG-01", 30.0)), pesanan(barang_baru("SRG-01", 40.0))]
    p = buat_pengiriman([siap_dimuat(c["so"])[0] for c in cs])
    if not p["lewat_gerbang"]:
        raise RuntimeError("SRG-01 seharusnya bergerbang")
    c = {"cs": cs, "p": p["id"]}
    if tahap == "berangkat":
        m, a, b, kw = aksi_truk(c)
        wajib(post(a, {"tahap": "surat_jalan"}, **kw), "surat jalan")
    return c


def soreang_mati(dari, sampai):
    for tahap in ("surat_jalan", "berangkat"):
        for k in range(dari, sampai + 1, LANGKAH):
            c = siap_soreang(tahap)
            m, p, _b, kw = aksi_truk(c)
            mati, r, log = bunuh(k, m, p, {"tahap": tahap}, **kw)
            lepas_kunci()
            cara, harus, y = "tekan lagi", [True, True], (200, "")
            if mati and k % 3 == 2:
                cara = "penyapu"
                mundurkan(kini()[:10], {x.split(".")[0] for x in log})
                nyalakan_lagi()
            elif mati and k % 3 == 1:
                cara = "satu pesanan dibatalkan"
                if post(f"/sales-orders/{c['cs'][1]['so']}/cancel", {"reason": "toko batal beli"})[0] == 200:
                    harus = [True, False]
            for t in ("surat_jalan", "berangkat"):      # sampai truknya jalan, apa pun yang sudah jadi
                y = post(p, {"tahap": t}, **kw) if y[0] == 200 else y
            z = truk_pas(c, harus)
            cek(y[0] == 200 and not z, f"soreang {tahap} k={k:3} {'mati di ' + log[-1] if mati else 'tanpa mati'} → {cara} {y[0]}", (y[1] if y[0] != 200 else "", z))
            if not mati:
                break


# ── Serahkan dengan kode ────────────────────────────────────────────────────────────────────────────────────────────
def siap_serah():
    c = pesanan(barang_baru("RCM-WOVEN", 50.0, 51.0))
    tiba_semua(c)
    p = buat_pengiriman([siap_dimuat(c["so"])[0]], mode="diambil", vehicle_plate="", driver_name="")
    return {"cs": [c], "p": p["id"], "kode": mdb.perjalanan_kirim.find_one({"id": p["id"]})["kode_ambil"]}


def aksi_serah(c):
    return "POST", f"/logistics/perjalanan/{c['p']}/serahkan", {"kode": c["kode"], "nama_pengambil": "Pak Joko"}, dict(LOG)


def serah_pas(c):
    x = c["cs"][0]
    p, d = mdb.perjalanan_kirim.find_one({"id": c["p"]}), list(mdb.logistics_deliveries.find({"perjalanan_id": c["p"]}))
    rolls = {r["status"] for r in mdb.inventory_rolls.find({"id": {"$in": x["rolls"]}})}
    sj = list(mdb.shipments.find({"order_id": x["so"]}))
    out = [y for y in ganjil(x) if "roll keluar" not in y]      # sesudah diserahkan rollnya tidak lagi di jalan
    if p["status"] != "selesai" or [y["status"] for y in d] != ["delivered"] or len(sj) != 1 or not rolls <= {"in_transit_sales", "delivered", "sold", "consumed"}:
        out.append(f"{p['status']} {[y['status'] for y in d]} {len(sj)} {rolls}")
    return out


def serahkan_mati(dari, sampai):
    for k in range(dari, sampai + 1, LANGKAH):
        c = siap_serah()
        m, p, b, kw = aksi_serah(c)
        mati, r, log = bunuh(k, m, p, b, **kw)
        if not mati:
            cek(r[0] == 200 and not serah_pas(c), f"serahkan: tanpa mati, {len(log)} tulisan", (r[1] if r[0] != 200 else "", serah_pas(c)))
            break
        lepas_kunci()
        if k % 2:
            mundurkan(kini()[:10], {x.split(".")[0] for x in log})
            nyalakan_lagi()
        y = post(p, b, **kw)
        cek(y[0] == 200 and not serah_pas(c), f"serahkan k={k:3} mati di {log[-1]:46} → {'penyapu' if k % 2 else 'tekan lagi'} {y[0]}", (y[1] if y[0] != 200 else "", serah_pas(c)))


def serahkan_bersamaan(dari, sampai):
    srv = [Server(), Server()]
    for i in range(6):
        c = siap_serah()
        m, p, b, kw = aksi_serah(c)
        with ThreadPoolExecutor(4) as ex:
            ks = [ex.submit(srv[0], m, p, b, **kw), ex.submit(srv[1], m, p, b, "admin"), ex.submit(srv[0], m, p, {**b, "kode": "SALAH9"}, "admin")]
            j = [k.result() for k in ks]
        cek(not serah_pas(c), f"serahkan bersamaan [{i}] {[x[0] for x in j]}", (serah_pas(c), [x[1] for x in j if x[0] != 200]))


if __name__ == "__main__":
    DARI, SAMPAI = int(ARG[2] or 1), int(ARG[3] or 999)
    for u in ("admin", "wh.admin", "manager", "warehouse"):
        tok(u)
    sehat()
    for apa in [ARG[0]] if ARG[0] and ARG[0] != "semua" else ("bawa", "tiba", "lepas", "berangkat", "soreang", "serahkan"):
        for cara in [ARG[1]] if ARG[1] else ("mati", "beku", "bersamaan"):
            kerja = globals().get(f"{apa}_{cara}")
            if kerja:
                kerja(DARI, SAMPAI)
    print(f"== kirim_transit {' '.join(x for x in ARG if x)}: {'LULUS' if not BURUK else f'{len(BURUK)} BURUK'}", flush=True)
    sys.exit(bool(BURUK))
