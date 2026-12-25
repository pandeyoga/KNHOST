"""Titik mati uang retur jual (G6-C).
    retur.py uang|uang_lama|balik|balik_lama|lama|gudang|tiba|tolak|kembali|ganti|pajak|ketemu [k,k,…]     dilanjutkan penyapu, lalu dikirim ulang
    retur.py lengkapi|basi [k,k,…]                                   langsung ditekan "Lengkapi" sesudah server menyala lagi

uang      = retur dua tahap, dua roll dari pesanan yang dibayar sebagian: potong tagihan + tunai + saldo
uang_lama = penyelesaian per roll retur alur lama (barangnya sudah di gudang)       lama = "Selesaikan" retur gaya lama
gudang    = pindai diterima sesudah uangnya diproses                                balik = pembalikan uangnya
tiba      = pindai tiba di gudang lain                                              kembali = pindai dikembalikan ke pelanggan
tolak     = "Tolak" sesudah barangnya diterima gudang
ganti     = "Buat pesanan pengganti" untuk roll yang diputus Tukar
pajak     = pembalikan uang retur yang nota kreditnya punya draf dokumen pajak dan potongan ongkirnya sudah berubah biaya
ketemu    = "Batalkan hilang" untuk roll yang ditandai hilang sesudah uangnya diproses
basi      = server mati di k, lalu retur LAIN dari pesanan yang sama memakai sisa tagihannya, baru "Lengkapi" ditekan
"""
import base64
import sys

from alur import *  # noqa: F403
from mati import nyalakan_lagi, tiap_titik

ks = [int(x) for x in sys.argv[2].split(",")] if sys.argv[2:] else None
MODE, PT, CUST = sys.argv[1], "ent_ksc", "cust_c0209513ccff"
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")
FOTO = [{"name": "f.png", "type": "image/png", "data": base64.b64encode(PNG).decode()}]


def pesanan(n=2, bagian=0.6):
    so, _ = kirim(n)
    n = round(so["grand_total"] * bagian, 2)
    wajib(post("/ar-receipts", {"customer_id": CUST, "entity_id": PT, "amount": n, "method": "transfer", "account_id": BANK[PT],
                                "reference_no": f"R{so['id']}", "allocations": [{"order_id": so["id"], "amount": n}]}), "bayar")
    return so["id"]


def ajukan(so, ke=(0, 1)):
    f = wajib(get(f"/sales-returns-form/pesanan/{so}"), "form")
    sebab = next(x["value"] for x in f["reasons"] if not x["butuh_catatan"])
    rs = [f["rolls"][i] for i in ke]
    r = wajib(post("/sales-returns-form", {
        "order_id": so, "wish": "nota_kredit", "return_plan": {"cara": "dikirim_toko", "address_id": f["address_id"]}, "notes": "uji titik mati",
        "photos": FOTO * max(f["photo_min"], 1), "items": [{"roll_id": x["roll_id"], "quantity": x["remaining"], "reason": sebab} for x in rs]}), "ajukan")
    wajib(post(f"/sales-returns/{r['id']}/approve", {"notes": "ok", "ack_flags": True, "ack_note": "sudah diperiksa"}, u="manager"), "setujui")
    return {"so": so, "id": r["id"], "roll": [x["roll_id"] for x in rs]}


def jadi_lama(c, terima=True):
    """Retur yang sama sebagai data alur lama: tanpa `flow`, sudah diterima dan diperiksa gudang."""
    if terima:
        wajib(post(f"/sales-returns/{c['id']}/qc2/pickup", {"codes": c["roll"], "holder_type": "armada", "holder_name": "Uji"}), "ambil")
        wajib(post(f"/sales-returns/{c['id']}/journey/scan", {"stage": "received", "codes": c["roll"], "warehouse_id": "wh_9ddf05153a65"}), "terima")
    items = mdb.sales_returns.find_one({"id": c["id"]})["items"]
    for it in items:
        it["inspection"] = {"grade": "A", "roll_results": {i: {"grade": "A", "actual_qty": q, "condition": "ok"} for i, q in it["roll_qtys"].items()}}
    mdb.sales_returns.update_one({"id": c["id"]}, {"$set": {"status": "inspected", "items": items}, "$unset": {"flow": ""}})
    return c


def uang(c, hasil=("refund", "store_credit")):
    return ("POST", f"/sales-returns/{c['id']}/roll-settlement", {
        "rolls": [{"roll_id": r, "outcome": h} for r, h in zip(c["roll"], hasil)], "decision_note": "uji", "refund_account_id": BANK[PT]},
        {"u": "finance" if MODE != "uang_lama" else "admin"})


def beres(c, a):
    m, p, b, kw = a
    wajib(call(m, p, b, **kw), "proses uang")
    return c


def lihat(c):
    """Keadaan yang sebanding antar percobaan (rollnya berbeda-beda, jadi nominalnya dibandingkan antar buku)."""
    d = mdb.sales_returns.find_one({"id": c["id"]})
    ref = {"$in": [c["id"]] + [f"{c['id']}:{e['id']}" for e in (d.get("settlements") or []) + (d.get("settlements_reversed") or [])]}
    so = mdb.sales_orders.find_one({"id": c["so"]})
    rs = list(mdb.inventory_rolls.find({"$or": [{"id": {"$in": c["roll"]}}, {"return_id": c["id"]}, {"return_intake.return_id": c["id"]}]}))
    klaim = {i: it["roll_qtys"][i] for it in d["items"] for i in it.get("roll_ids") or []}
    timpang = 0
    for p, w, e in {(r["product_id"], r["warehouse_id"], r["owner_entity_id"]) for r in rs}:
        b = mdb.inventory_balances.find_one({"product_id": p, "warehouse_id": w, "owner_entity_id": e}) or {}
        for status in ("available", "quarantine"):
            ada = sum(r["length_remaining"] - (r.get("length_reserved") or 0) for r in mdb.inventory_rolls.find({
                "product_id": p, "warehouse_id": w, "owner_entity_id": e, "status": status}))
            timpang += abs(b.get(f"{status}_qty", 0) - ada) > 0.05
    cn = list(mdb.credit_notes.find({"return_id": c["id"], "status": {"$ne": "void"}}))
    tr = list(mdb.return_transit_values.find({"return_id": c["id"]}))
    kas = [x["amount"] for x in mdb.cash_transactions.find({"ref_id": ref, "status": {"$ne": "void"}})]
    saldo = [x["amount"] for x in mdb.store_credit_ledger.find({"ref_id": ref, "type": "issue", "status": {"$ne": "void"}})]
    potong, nota = sum(x.get("ar_applied") or 0 for x in cn), sum(x["gross_amount"] for x in cn)
    je = jes(source_id={"$in": ref["$in"] + [t["id"] for t in tr]})
    darat = sum(j["total_debit"] for j in je if j["source_type"] == "return_transit_landing")
    return {"retur": (d["status"], "saga_lock" in d, d.get("goods_stage"), len(d.get("roll_outcomes") or {}), [e["status"] for e in d.get("settlements") or []],
                      bool(d.get("settlement_pending")), len(d.get("settlements_reversed") or []), abs((d.get("credit_note_amount") or 0) - nota) < 0.02),
            "nota": [(x["status"], x["gl_status"]) for x in cn], "bagi": abs(nota - potong - sum(kas) - sum(saldo)) < 0.02,
            "uang": (len(kas), len(saldo), len(so["payments"]), round((so["grand_total"] - (so.get("paid_total") or 0)) / so["grand_total"], 2),
                     abs((so.get("paid_total") or 0) - sum(p["amount"] for p in so["payments"])) < 0.02),
            "je": sorted(j["source_type"] for j in je), "darat": abs(darat - sum(t["amount"] for t in tr if t["status"] == "landed")) < 0.02 or not c.get("darat"),
            "transit": sorted((t["status"], t.get("value_state") or "", t.get("gl_status") or "", bool(t.get("gl_error"))) for t in tr),
            "roll": sorted((r["status"], r["length_remaining"] == klaim.get((r.get("return_intake") or {}).get("source_roll_id") or r["id"]),
                            (r.get("unit_cost") or 0) > 0, (r.get("return_intake") or {}).get("state") or "",
                            bool(r.get("returned_identity")), len(r.get("return_history") or [])) for r in rs),
            "mutasi": sorted(m["movement_type"] for m in mdb.inventory_movements.find({"ref_id": c["id"]})), "timpang": timpang,
            "pelanggan_terkunci": "saga_lock" in mdb.customers.find_one({"id": d["customer_id"]})}


def batas():
    from services.niat import batas_basi
    return batas_basi(11)


def lengkapi(c):
    """Orangnya membuka layar lagi: penyelesaian yang belum tuntas → "Lengkapi", belum ada → kirim ulang."""
    semua = mdb.sales_returns.find_one({"id": c["id"]}).get("settlements") or []
    ev = [e for e in semua if e["status"] != "done"]
    if semua and not ev:
        # Uangnya sudah tuntas dan layarnya tidak menawarkan apa pun; kunci yang tersisa dilepas penyapu 10 menit kemudian.
        mdb.sales_returns.update_one({"id": c["id"], "saga_lock": {"$exists": True}}, {"$set": {"saga_lock.started_at": batas()}})
        nyalakan_lagi()
        return 200, {}
    if ev:
        return call("POST", f"/sales-returns/{c['id']}/roll-settlement/{ev[0]['id']}/complete", {"refund_account_id": BANK[PT]}, u="finance")
    m, p, b, kw = uang(c)
    return call(m, p, b, **kw)


LAMPAU = "2000-01-01T00:00:00+00:00"


def lepas_giliran():
    """Pengganti menunggu 60 detik: kunci pesanan milik server yang mati kedaluwarsa."""
    mdb.order_work_locks.update_many({}, {"$set": {"sampai": LAMPAU}})


def cocok(so, awal):
    """Sisa tagihan = jadwal = buku piutang; nota = potong + tunai + saldo."""
    o = mdb.sales_orders.find_one({"id": so})
    rs = [r["id"] for r in mdb.sales_returns.find({"order_id": so})]
    cn = list(mdb.credit_notes.find({"return_id": {"$in": rs}, "status": {"$ne": "void"}}))
    pola = {"$regex": "^(" + "|".join(rs) + ")"}
    kas = sum(x["amount"] for x in mdb.cash_transactions.find({"ref_id": pola, "status": {"$ne": "void"}}))
    saldo = sum(x["amount"] for x in mdb.store_credit_ledger.find({"ref_id": pola, "type": "issue", "status": {"$ne": "void"}}))
    potong = sum(x.get("ar_applied") or 0 for x in cn)
    piutang = sum((ln.get("debit") or 0) - (ln.get("credit") or 0) for j in jes(source_id=pola) for ln in j["lines"] if ln["account_code"] == "1-1200")
    sisa = o["grand_total"] - sum(p["amount"] for p in o["payments"])
    nota = sum(x["gross_amount"] for x in cn)
    return (abs(nota - potong - kas - saldo) < 0.02 and abs(piutang + potong) < 0.02 and sisa > -0.01 and abs(awal - sisa - potong) < 0.02,
            {"nota": round(nota), "potong": round(potong), "tunai": round(kas), "saldo": round(saldo), "piutang": round(piutang), "sisa": round(sisa)})


def langsung(basi):
    """→ jumlah titik yang salah."""
    c = ajukan(pesanan(), (0,) if basi else (0, 1))
    _, r, log = bunuh(0, *uang(c)[:3], **uang(c)[3])
    if r[0] != 200:
        raise SystemExit(f"dasar gagal {r[0]} {pendek(r[1], 400)}")
    utuh, buruk = lihat(c), 0
    print(f"== {MODE}: {len(log)} tulisan", flush=True)
    for k in ks or range(1, len(log) + 1):
        so = pesanan()
        c = ajukan(so, (0,) if basi else (0, 1))
        lain = ajukan(so, (0,)) if basi else None   # roll yang sudah diajukan tidak ditawarkan lagi
        o = mdb.sales_orders.find_one({"id": so})
        awal = o["grand_total"] - sum(p["amount"] for p in o["payments"])
        m, p, b, kw = uang(c)
        mati, r, _ = bunuh(k, m, p, b, **kw)
        lepas_giliran()
        z1 = beres(lain, uang(lain)) and 200 if basi else ""
        z = lengkapi(c)
        benar, angka = cocok(so, awal)
        x = lihat(c)
        ok = mati and z[0] == 200 and benar and (basi or x == utuh)
        buruk += not ok
        print(f"{'OK ' if ok else 'BURUK'} k={k:2} {log[k - 1] if k <= len(log) else '':46} {z1} Lengkapi {z[0]} {angka}", flush=True)
        if not ok:
            print("    ", pendek(z[1], 400), pendek({f: (x.get(f), utuh.get(f)) for f in utuh if x.get(f) != utuh.get(f)}, 900) if not basi else "", flush=True)
    print(f"== {MODE}: {'LULUS' if not buruk else str(buruk) + ' BURUK'}", flush=True)
    return buruk


def gudang():
    c = beres(*(lambda c: (c, uang(c)))(ajukan(pesanan())))
    wajib(post(f"/sales-returns/{c['id']}/qc2/pickup", {"codes": c["roll"], "holder_type": "armada", "holder_name": "Uji"}), "ambil")
    return c


RCM, GDJ = "wh_9ddf05153a65", "wh_4a0b87e97240"


def pindai(c, stage, **kw):
    return ("POST", f"/sales-returns/{c['id']}/journey/scan", {"stage": stage, "codes": c["roll"], "warehouse_id": RCM, **kw}, {})


def di_jalan():
    c = gudang()
    beres(c, pindai(c, "received"))
    return beres(c, pindai(c, "dispatched", to_warehouse_id=GDJ, carrier="Uji"))


def di_gudang():
    c = ajukan(pesanan())
    wajib(post(f"/sales-returns/{c['id']}/qc2/pickup", {"codes": c["roll"], "holder_type": "armada", "holder_name": "Uji"}), "ambil")
    return beres(c, pindai(c, "received"))


def tolak(c):
    return ("POST", f"/sales-returns/{c['id']}/reject", {"notes": "ditolak untuk uji"}, {})


def ditolak():
    """Data lama: servernya dulu mati sesudah retur ditolak, sebelum karantinanya dibalik, dan tidak ada niat yang mencatatnya;
    rollnya baru lepas saat dipindai dikembalikan."""
    c = di_gudang()
    for k in range(2, 16):
        m, p, body, kw = tolak(c)
        bunuh(k, m, p, body, **kw)
        lepas_giliran()
        if mdb.sales_returns.find_one({"id": c["id"]})["status"] == "rejected":
            break
    if mdb.inventory_rolls.count_documents({"return_intake.return_id": c["id"], "status": "quarantine"}) != 2:
        sys.exit("persiapan: karantinanya sudah terlanjur dibalik")
    mdb.niat_transaksi.delete_many({"doc_id": c["id"], "gl_status": {"$in": ["pending", "failed"]}})
    return c


def tukar():
    while True:   # pengganti dihitung dalam yard: barang kiloan tanpa konversi yard memang belum bisa dibuatkan
        so = pesanan(bagian=1)
        if mdb.products.find_one({"id": mdb.sales_orders.find_one({"id": so})["items"][0]["product_id"]})["base_unit"] == "yard":
            break
    c = ajukan(so, (0,))
    return beres(c, uang(c, ("exchange",)))


def ganti(c):
    o = wajib(get(f"/sales-returns/{c['id']}/replacement"), "kewajiban")["obligation"]
    return ("POST", f"/sales-returns/{c['id']}/replacement-order",
            {"items": [{"product_id": x["product_id"], "qty_yard": x["qty_yard"]} for x in o]}, {})


def berpajak():
    """Faktur pesanannya terbit dulu; ongkir 100.000 ditanggung pelanggan dan dipotong, lalu biayanya dibetulkan jadi 60.000."""
    mdb.customers.update_one({"id": CUST}, {"$set": {"npwp": "0012345678901000", "tax_profile": {"tax_address": "Jl. Uji 1, Bandung"}}})
    c = ajukan(pesanan())
    wajib(post(f"/sales-orders/{c['so']}/tax-invoice", {}), "faktur")
    mdb.sales_returns.update_one({"id": c["id"]}, {"$set": {"ongkir_bearer": "pelanggan"}})
    m = wajib(post("/sales-returns-manifests", {"origin": {"kind": "toko", "customer_id": CUST}, "destination_warehouse_id": RCM,
                                                "mode": "third_party", "carrier": "Uji", "tracking_no": "R1"}), "kiriman")["id"]
    wajib(post(f"/sales-returns-manifests/{m}/rolls", {"codes": [mdb.inventory_rolls.find_one({"id": r})["roll_no"] for r in c["roll"]]}), "isi")
    wajib(post(f"/sales-returns-manifests/{m}/dispatch", {}), "berangkat")
    for n in (100_000, 60_000):
        wajib(call("PUT", f"/sales-returns-manifests/{m}/cost", {"amount": n, "pay_account_code": ""}), "biaya")
        if n == 100_000:
            beres(c, uang(c))
    return c


def lihat_pajak(c):
    d = mdb.sales_returns.find_one({"id": c["id"]})
    return {**lihat(c), "pajak": sorted((f["status"], "active_key" in f) for f in mdb.tax_invoices.find({"order_id": c["so"], "doc_kind": "retur"})),
            "ongkir": sorted((e["status"], e["amount"]) for e in d.get("ongkir_pelanggan") or [])}


def hilang():
    c = beres(*(lambda c: (c, uang(c)))(ajukan(pesanan())))
    wajib(post(f"/sales-returns/{c['id']}/qc2/rolls/{c['roll'][0]}/lost", {"reason": "hilang di ekspedisi"}), "hilang")
    return c


def lihat_hilang(c):
    d = mdb.sales_returns.find_one({"id": c["id"]})
    return {**lihat(c), "lokasi": [(d.get("roll_locations") or {}).get(r, {}).get("stage") for r in c["roll"]],
            "pindai": [e["stage"] for e in d.get("journey_events") or []]}


def lihat_ganti(c):
    d = mdb.sales_returns.find_one({"id": c["id"]})
    so = list(mdb.sales_orders.find({"replacement_for_return.return_id": c["id"]}))
    milik = [o["id"] for o in so]
    return {**lihat(c), "pengganti": [(o["status"], o["payment_status"], len(o.get("payments") or []), abs(o["grand_total"] - d["credit_note_amount"]) < 1) for o in so],
            "tercatat": (d.get("exchange_pending"), len(d.get("replacement_orders") or []), d.get("replacement_order_id") in milik),
            # stok yang dipegang (roll utuh + potongan yang belum dipotong) = jumlah pesanannya, satu kali
            "dipesan": abs(sum(r["length_remaining"] for r in mdb.inventory_rolls.find({"reserved_ref.id": {"$in": milik}}))
                           + sum(x["qty"] for r in mdb.inventory_rolls.find({"length_reservations.ref.id": {"$in": milik}})
                                 for x in r["length_reservations"] if x["ref"]["id"] in milik)
                           - sum(i["quantity"] for o in so for i in o["items"])) < 0.05,
            "tebus": sorted(x["status"] for x in mdb.store_credit_redemptions.find({"ref_id": c["id"]})),
            "niat": mdb.niat_transaksi.count_documents({"isi.pengganti_retur": c["id"], "gl_status": {"$in": ["pending", "failed"]}})}


BALIK = lambda c: ("POST", f"/sales-returns/{c['id']}/reverse", {"notes": "uji titik mati"}, {"u": "admin"})  # noqa: E731
LAMA = lambda c: ("POST", f"/sales-returns/{c['id']}/settle", {"outcome": "refund", "refund_account_id": BANK[PT], "decision_note": "uji"}, {})  # noqa: E731
ALUR = {
    "uang": (lambda: ajukan(pesanan()), uang),
    "uang_lama": (lambda: jadi_lama(ajukan(pesanan())), uang),
    "balik": (lambda: beres(*(lambda c: (c, uang(c)))(ajukan(pesanan()))), BALIK),
    "lama": (lambda: jadi_lama(ajukan(pesanan())), LAMA),
    "balik_lama": (lambda: beres(*(lambda c: (c, LAMA(c)))(jadi_lama(ajukan(pesanan())))), BALIK),
    "gudang": (gudang, lambda c: pindai(c, "received")),
    "tiba": (di_jalan, lambda c: pindai(c, "arrived", warehouse_id=GDJ)),
    "tolak": (di_gudang, tolak),
    "kembali": (ditolak, lambda c: pindai(c, "returned", note="uji titik mati")),
    "ganti": (tukar, ganti),
    "pajak": (berpajak, BALIK),
    "ketemu": (hilang, lambda c: ("POST", f"/sales-returns/{c['id']}/qc2/rolls/{c['roll'][0]}/found", {"reason": "ketemu di gudang"}, {})),
}
if MODE in ("lengkapi", "basi"):
    sys.exit(bool(langsung(MODE == "basi")))
sys.exit(bool(tiap_titik("retur " + MODE, *ALUR[MODE], {"ganti": lihat_ganti, "pajak": lihat_pajak, "ketemu": lihat_hilang}.get(MODE, lihat), ks)))
