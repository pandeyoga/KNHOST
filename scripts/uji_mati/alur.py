"""Langkah penyiapan data untuk uji titik mati (lewat API sungguhan)."""
import datetime as D
import random
import time

from mati import bunuh, mdb, neraca, pendek, sehat  # noqa: F401

BANK = {"ent_ksc": "bank_5d384c1ddb6a", "ent_kanda": "bank_8a41c1ae89bf", "ent_47fee513bc4b": "bank_8801e1b04567"}
_acak = random.Random(time.time())
_terpakai = set()


def call(m, p, b=None, **k):
    return sehat()(m, p, b, **k)


def get(p, **k):
    return call("GET", p, **k)


def post(p, b=None, **k):
    return call("POST", p, b if b is not None else {}, **k)


def wajib(hasil, apa=""):
    if hasil[0] not in (200, 201):
        raise RuntimeError((apa, hasil[0], pendek(hasil[1], 500)))
    return hasil[1]


def hari(n):
    return (D.datetime.now(D.timezone(D.timedelta(hours=7))) + D.timedelta(days=n)).strftime("%Y-%m-%d")


def jes(**q):
    return list(mdb.journal_entries.find({**q, "status": {"$ne": "void"}}, {"_id": 0}))


def roll_bebas(n, ent="ent_ksc", minlen=5):
    q = {"owner_entity_id": ent, "status": "available", "grade": "A", "stage": "finished", "reserved_ref": None, "earmarked_for": None,
         "length_reserved": {"$in": [None, 0]}, "length_remaining": {"$gte": minlen}, "warehouse_id": {"$nin": [None, ""]},
         "product_id": {"$in": [x["product_id"] for x in mdb.entity_prices.find({"entity_id": ent}, {"product_id": 1})]}}
    kelompok = list(mdb.inventory_rolls.aggregate([
        {"$match": q}, {"$group": {"_id": {"p": "$product_id", "w": "$warehouse_id", "l": "$lot_id"},
                                   "ids": {"$push": "$id"}, "n": {"$sum": 1}}}, {"$match": {"n": {"$gte": n}}},
        {"$limit": 300}]))
    _acak.shuffle(kelompok)
    for g in kelompok:
        ids = [i for i in g["ids"] if i not in _terpakai][:n]
        if len(ids) == n:
            _terpakai.update(ids)
            return list(mdb.inventory_rolls.find({"id": {"$in": ids}}, {"_id": 0}))
    raise RuntimeError("roll bebas habis")


def isi_harga(pids, satuan, harga, ent="ent_ksc"):
    """Keuangan mengisi harga pokok semua roll barang ini yang belum berharga → jawaban `/finance/harga-pokok`."""
    return wajib(post("/finance/harga-pokok", {"kelompok": [{"product_ids": sorted(set(pids)), "satuan": satuan, "nama": "uji", "harga": harga}]},
                      u="finance", ent=ent, key=f"hpk{time.time_ns()}"), "isi harga pokok")


def badan_so(rolls, cust="cust_c0209513ccff", term="NET30", ent="ent_ksc", **k):
    c = mdb.customers.find_one({"id": cust})
    p = mdb.products.find_one({"id": rolls[0]["product_id"]})
    return {"customer_id": cust, "shipping_address_id": (c.get("addresses") or [{}])[0].get("id", ""),
            "items": [{"product_id": p["id"], "quantity": round(sum(r["length_remaining"] for r in rolls), 2),
                       "unit": p["base_unit"], "purchase_mode": "roll",
                       "roll_lines": [{"roll_id": r["id"], "take_qty": r["length_remaining"]} for r in rolls],
                       "qty_rolls": len(rolls)}],
            "entity_id": ent, "payment_term_code": term, "allow_backorder": False, "confirm_mixed_lot": True,
            "delivery_date": hari(3), **k}


def buat_so(n=1, ent="ent_ksc", **k):
    rs = roll_bebas(n, ent)
    return wajib(post("/sales-orders", badan_so(rs, ent=ent, **k), ent=ent), "SO"), rs


def konfirmasi(oid, ent="ent_ksc"):
    post(f"/sales-orders/{oid}/review-release", {"note": "ok", "hold": True}, u="salesadmin" if ent == "ent_ksc" else "admin", ent=ent)
    so = mdb.sales_orders.find_one({"id": oid}, {"_id": 0})
    if so.get("approval_required") or so["status"] in ("waiting_approval", "pending_approval"):
        post(f"/sales-orders/{oid}/submit-for-approval", {}, ent=ent)
        post(f"/sales-orders/{oid}/approve", {"note": "ok"}, u="manager", ent=ent)
    return post(f"/sales-orders/{oid}/review-release", {}, ent=ent)


def tugas(oid):
    return list(mdb.wms_tasks.find({"order_id": oid, "flow_type": "outbound"}, {"_id": 0}))


def ambil(oid, ent="ent_ksc"):
    out = []
    for t in tugas(oid):
        post(f"/outbound/tasks/{t['id']}/release", {}, ent=ent)
        for r in mdb.inventory_rolls.find({"reserved_ref.id": oid, "product_id": t["product_id"],
                                           "warehouse_id": t["warehouse_id"]}):
            out.append(call("POST", f"/outbound/tasks/{t['id']}/scan-pick", {}, ent=ent,
                            params={"roll_id": r.get("roll_no") or r["id"]}))
    return out


def lewati_cek_muat(oid, ent="ent_ksc"):
    """Izin berangkat tanpa cek, diberikan per gudang dan per kiriman seperti dari layar (izin tanpa gudang tidak berlaku untuk pesanan
    yang dipecah)."""
    r = [x["id"] for x in mdb.sales_orders.find_one({"id": oid}).get("rencana_kirim") or [] if x.get("status") != "batal"]
    hasil = [post(f"/outbound/so/{oid}/loading-check/override", {"reason": "uji titik mati tanpa tag RFID dicek manual", "warehouse_id": w, "rencana_id": k}, u="manager", ent=ent)
             for w in sorted({t["warehouse_id"] for t in tugas(oid)}) for k in (r if len(r) > 1 else [""])]
    return next((h for h in hasil if h[0] == 200), hasil[-1])


LOG = {"u": "wh.admin"}


def susun_truk(oid, ent="ent_ksc", baris=None, rencana_id="", **kw):
    """Perjalanan untuk satu kiriman pesanan ini (kendaraan menyusul). → id perjalanan."""
    r = next(x for x in wajib(get(f"/sales-orders/{oid}/rencana-kirim", ent=ent), "rencana")["rencana"] if not rencana_id or x["id"] == rencana_id)
    tgl = max(str(r.get("tanggal") or ""), hari(0))
    p = wajib(post("/logistics/perjalanan", {"mode": "own_fleet", "tanggal": tgl, "alasan": "ikut truk uji", "muatan": [
        {"order_id": oid, "rencana_id": r["id"], "versi": r["versi"], **({"baris": baris} if baris else {})}], **kw}, ent=ent, **LOG), "perjalanan")
    return p["id"]


def ke_tempat_muat(oid, ent="ent_ksc"):
    """Barang yang sudah diambil dibawa ke Transit dan diterima di sana, bila gudangnya lewat Transit. Yang langsung tetap di tempatnya."""
    for w in sorted({t["warehouse_id"] for t in tugas(oid) if not t.get("asal_bawaan") and t["status"] not in ("cancelled", "dispatched")}):
        for r in [x["id"] for x in mdb.sales_orders.find_one({"id": oid}).get("rencana_kirim") or [] if x.get("status") != "batal"] or ["-"]:
            x = get(f"/picking-list/{w}/{oid}/{r}", ent=ent)
            bawa = ((x[1].get("aksi") or {}).get("bawa") or {}).get("roll_ids") if x[0] == 200 else None
            if bawa:
                b = wajib(post(f"/picking-list/{w}/{oid}/{r}/bawa", {"roll_ids": bawa}, ent=ent), "bawa")["bawaan"]
                wajib(post(f"/bawaan/{b['id']}/tiba", {"jumlah": len(bawa)}, ent=ent), "tiba")


def siap_dimuat(oid, ent="ent_ksc"):
    """Baris Siap dimuat pesanan ini, masing-masing dengan `tempat` muatnya."""
    no = mdb.sales_orders.find_one({"id": oid})["number"]
    return [{**k, "tempat": t["warehouse_id"], "lewat_gerbang": t["lewat_gerbang"]} for t in wajib(get("/logistics/siap-dimuat", params={"cari": no}, ent=ent, **LOG), "siap dimuat")["tempat"]
            for k in t["kiriman"] if k["order_id"] == oid and not k["surat_lama"]]


def muatan(k, ids=None):
    return {"order_id": k["order_id"], "rencana_id": k["rencana_id"], "versi": k["versi"], "roll_ids": ids or [r["roll_id"] for r in k["rolls"]]}


def buat_pengiriman(baris, ent="ent_ksc", **kw):
    """Buat pengiriman untuk baris-baris Siap dimuat ini, berikut foto muatnya. → rincinya."""
    n = f"{_acak.randrange(10 ** 6):06d}"
    p = wajib(post("/logistics/perjalanan", {"mode": "own_fleet", "vehicle_plate": f"D {n[:4]} UJ{n[4:]}", "driver_name": f"Pak Uji {n}", "tanggal": hari(0), "alasan": "ikut truk uji",
                                             "warehouse_id": baris[0]["tempat"], "muatan": [muatan(k) for k in baris], **kw}, ent=ent, **LOG), "buat pengiriman")
    mdb.perjalanan_kirim.update_one({"id": p["id"]}, {"$set": {"photos": [{"id": "foto_uji", "kind": "load", "filename": "muat.jpg", "at": hari(0), "by": "uji", "path": "uji"}]}})
    return p


def izinkan(p, ent="ent_ksc"):
    """Roll uji tidak bertag: manajer mengizinkan muatan truk ini tanpa cek. Izinnya untuk truk ini saja, jadi diberikan sesudah pengirimannya dibuat."""
    for m in p["muatan"]:
        wajib(post(f"/outbound/so/{m['order_id']}/loading-check/override", {"reason": "uji titik mati tanpa tag RFID dicek manual", "warehouse_id": p["warehouse_id"], "rencana_id": m["rencana_id"],
                                                                            "perjalanan_id": p["id"], "roll_ids": [r["roll_id"] for r in m["rolls"]]}, u="manager", ent=ent), "izin muat")
    return p


def berangkatkan(p, ent="ent_ksc", srv=None):
    """Tekan tombol utamanya sampai truknya jalan (dua kali di gudang langsung yang bergerbang). → jawaban terakhir."""
    x = (0, {})
    for tahap in (["surat_jalan"] if p["lewat_gerbang"] else []) + ["berangkat"]:
        x = (srv or sehat())("POST", f"/logistics/perjalanan/{p['id']}/berangkat", {"tahap": tahap}, ent=ent, **LOG)
        if x[0] != 200:
            return x
    return x


def terbit(oid, ent="ent_ksc"):
    """Kirim semua kiriman pesanan ini yang barangnya sudah diambil: tiap kiriman satu pengiriman."""
    ke_tempat_muat(oid, ent)
    for k in siap_dimuat(oid, ent):
        wajib(berangkatkan(izinkan(buat_pengiriman([k], ent), ent), ent), "berangkat")


def siap_kirim(n=1, **k):
    """→ (pesanan, roll, tugas) yang tinggal dikirim."""
    so, rs = buat_so(n, **k)
    ent = k.get("ent", "ent_ksc")
    konfirmasi(so["id"], ent)
    ambil(so["id"], ent)
    lewati_cek_muat(so["id"], ent)
    return mdb.sales_orders.find_one({"id": so["id"]}, {"_id": 0}), rs, tugas(so["id"])[0]


def kirim(n=1, **k):
    so, rs, t = siap_kirim(n, **k)
    terbit(so["id"], k.get("ent", "ent_ksc"))
    return mdb.sales_orders.find_one({"id": so["id"]}, {"_id": 0}), rs


# ── pembelian ──
PEMASOK, SKU_PO = "CV Grey Mandiri Majalaya", "DMO-GRY-WVN-001"
_n = [int(time.time()) % 100000]


def buat_po(qty=100, price=14000, ent="ent_ksc"):
    pr, sp = mdb.products.find_one({"sku": SKU_PO}), mdb.suppliers.find_one({"name": PEMASOK})
    w = mdb.warehouses.find_one({"code": "WH-JKT"})
    po = wajib(post("/purchase-orders", {
        "supplier_id": sp["id"], "supplier_name": sp["name"], "warehouse_id": w["id"], "entity_id": ent, "tax_mode": "ppn",
        "expected_delivery_date": hari(3), "items": [{"product_id": pr["id"], "quantity": qty, "unit": "yard",
                                                      "price": price, "expected_grade": "A"}]}, ent=ent), "PO")
    if po["status"] in ("waiting_approval", "pending_approval"):
        post(f"/purchase-orders/{po['id']}/approve", {}, ent=ent)
    return mdb.purchase_orders.find_one({"id": po["id"]}, {"_id": 0})


def tugas_masuk(po_id):
    return mdb.wms_tasks.find_one({"po_id": po_id, "flow_type": "inbound", "status": {"$nin": ["completed", "done", "cancelled"]}},
                                  {"_id": 0}, sort=[("created_at", -1)])


def pindai_terima(po, qty, ent="ent_ksc"):
    t = tugas_masuk(po["id"])
    _n[0] += 1
    wajib(post(f"/inbound/tasks/{t['id']}/scan-receive", {"product_id": t["product_id"], "actual_qty": qty, "batch": "U",
          "lot": "UM" + po["id"][-5:], "grade": "A", "roll_id": f"UM-{po['id'][-5:]}-{_n[0]}"}, ent=ent), "pindai")
    return t["id"]


def kedatangan(po, panjang=(60, 40), hitung=True):
    """→ id kedatangan yang tinggal ditutup; `hitung=False` = siap dihitung, isi per rollnya dari surat jalan."""
    def V(i):
        return mdb.goods_receipts.find_one({"id": i})["version"]
    sp = mdb.suppliers.find_one({"name": PEMASOK})
    i = wajib(post("/goods-receipts", {"partner_type": "supplier", "partner_id": sp["id"], "warehouse_id": "", "po_ids": [po["id"]]}), "GRN")["id"]
    wajib(post(f"/goods-receipts/{i}/manual-entry", {"expected_version": V(i)}), "manual")
    wajib(call("PATCH", f"/goods-receipts/{i}/dn", {"expected_version": V(i), "number": f"SJ-UM-{i[-8:]}", "date": hari(0)}), "sj")
    wajib(post(f"/goods-receipts/{i}/lines", {
        "expected_version": V(i), "decision": "accept", "description": "uji", "target": {"type": "po_task", "task_id": tugas_masuk(po["id"])["id"]},
        "declared": {"qty": sum(panjang), "unit": "yard", "rolls": len(panjang), "lot": "L" + i[-5:], "grade": "A"}}), "baris")
    for ln in mdb.goods_receipts.find_one({"id": i})["lines"]:
        if not ln.get("verified"):
            call("PATCH", f"/goods-receipts/{i}/lines/{ln['line_no']}", {"expected_version": V(i), "verified": True})
    if not hitung:
        wajib(call("PATCH", f"/goods-receipts/{i}/lines/1", {"expected_version": V(i), "expected_rolls": [{"length": p, "length_unit": "yard"} for p in panjang]}), "isi per roll")
    wajib(post(f"/goods-receipts/{i}/start-count", {"expected_version": V(i)}), "hitung")
    if not hitung:
        return i
    for p in panjang:
        wajib(post(f"/goods-receipts/{i}/lines/1/rolls", {"length": p, "length_unit": "yard", "lot": "L" + i[-5:], "grade": "A"}), "ukur")
    wajib(post(f"/goods-receipts/{i}/finish-count", {"expected_version": V(i)}), "selesai hitung")
    return i
