"""Titik mati "Atur pemenuhan" di Meja Admin Sales: transaksi antar-PT dan PR lahir sebelum keputusannya tercatat di pesanan.
    rencana_pemenuhan.py pt|campur|serentak|segera|tuntas [k,k,… | banyaknya titik]
pt       = seluruh kekurangan diambil dari PT lain                      campur = stok sendiri + PT lain + beli ke pemasok dalam satu rencana
serentak = dua orang mengirim rencana yang sama, jeda -250..+250 ms     segera = dikirim ulang 4 menit sesudah mati, sebelum penyapu lewat
tuntas   = sesudah mati dan diteruskan, rollnya dipindahkan antar-PT lalu dikirim ke toko: stok dan jurnal kedua PT dicocokkan
Sesudah server menyala lagi dan permintaannya dikirim ulang: satu transaksi, satu PR, satu keputusan, satu amandemen; stok, jurnal, saldo antar-PT,
dan eliminasi kedua PT sama dengan yang tidak pernah mati."""
import re
import sys
import threading
import time
from datetime import datetime, timedelta, timezone

from alur import *  # noqa: F403
from mati import bunuh, mundurkan, nyalakan_lagi, tiap_titik
from versi_warna_utuh import LAIN, PT, antar, konfirmasi, pesan, uid, warna

MODE = sys.argv[1]
ks = ([int(x) for x in sys.argv[2].split(",")] if "," in sys.argv[2] else int(sys.argv[2])) if sys.argv[2:] else None
ANTAR = {"stock": 20, "interco": 40, "reorder": 25} if MODE == "campur" else {"interco": 60}



def siap():
    v = warna((1, PT, [40]), (1, LAIN, [60, 70]))
    pid = v[1]
    mdb.products.update_one({"id": pid}, {"$unset": {"versi_pemasok": "", "kelompok_jual": "", "variant_options": ""}})
    mdb.product_templates.update_one({"id": mdb.products.find_one({"id": pid})["template_id"]}, {"$set": {"restock_source": {"mode": "supplier"}}})
    wajib(post("/interco/prices/bulk", {"seller_entity_id": LAIN, "buyer_entity_id": PT, "items": [{"product_id": pid, "unit_price": 7000}], "notes": "uji"}), "harga")
    so = pesan([(pid, 100 if MODE != "campur" else 140)], allow_backorder=True)
    wajib(konfirmasi(so["id"]), "lepas")
    if MODE == "campur":      # barang sendiri yang baru ada sesudah pesanannya menunggu
        r = mdb.inventory_rolls.find_one({"product_id": pid, "owner_entity_id": PT})
        baru = {**{k: x for k, x in r.items() if k != "_id"}, "id": uid("roll"), "roll_no": uid("SDR"), "status": "available", "reserved_ref": None,
                "length_remaining": 20.0, "length_initial": 20.0}
        baru.pop("allocated_to", None)
        mdb.inventory_rolls.insert_one(baru)
        mdb.inventory_balances.update_one({"product_id": pid, "owner_entity_id": PT}, {"$inc": {"available_qty": 20.0, "on_hand_qty": 20.0}})
    return {"so": so["id"], "pid": pid, "akun": _akun()}


def _akun():
    return {d["id"]: round(float(d.get("outstanding") or 0), 2) for d in mdb.interco_accounts.find({"from_entity_id": {"$in": [PT, LAIN]}, "to_entity_id": {"$in": [PT, LAIN]}})}


def aksi(c):
    o = wajib(get(f"/sales-admin/orders/{c['so']}/fulfillment-plan"), "rencana")
    [ln] = o["lines"]
    baris = {"product_id": ln["product_id"], "stock_qty": ANTAR.get("stock", 0), "reorder_qty": ANTAR.get("reorder", 0),
             "interco": [{"entity_id": LAIN, "qty": ANTAR["interco"]}]}
    return "POST", f"/sales-admin/orders/{c['so']}/fulfillment-plan", {"note": "uji rencana", "lines": [baris], "dilihat": {
        ln["product_id"]: {"kurang": ln["backorder_qty"], "direncanakan": ln.get("planned_qty") or 0, "keputusan": len(o.get("decisions") or [])}}}, {
            "key": "rp" + c["so"]}


def lihat(c):
    o = mdb.sales_orders.find_one({"id": c["so"]})
    ic = list(mdb.interco_transactions.find({"source_order_id": c["so"]}))
    pasangan = sorted({x["pair_id"] for x in ic})
    je = list(mdb.journal_entries.find({"source_id": {"$regex": "|".join(map(re.escape, pasangan)) or "^$"}, "status": {"$ne": "void"}}))
    tahu = _akun()
    return {
        "pesanan": (sorted((i["quantity"], i.get("reserved_qty"), i.get("backorder_qty")) for i in o["items"]), "saga_lock" in o),
        "keputusan": [(d["scope"], [(p["mode"], p["qty"]) for p in d["parts"]], bool(d.get("ref_number"))) for d in o.get("fulfillment_decisions") or []],
        "amandemen": (mdb.doc_amendments.count_documents({"doc_id": c["so"], "reason_code": "fulfillment_decision"}), o.get("amendment_count") or 0,
                      sum(h.get("status") == "fulfillment_decision" for h in o.get("status_history") or [])),
        "permintaan": sorted((x["status"], [i["quantity"] for i in x["items"]], "saga_lock" in x) for x in mdb.internal_requests.find({"source_order_id": c["so"]})),
        "antar_pt": sorted((x["role"], x["status"], x.get("gl_status"), [i["quantity"] for i in x["items"]], x["grand_total"]) for x in ic),
        "jurnal": sorted((j["entity_id"][-4:], j["source_type"], j["total_debit"], sorted((a["account_code"], a.get("debit") or 0, a.get("credit") or 0) for a in j["lines"])) for j in je),
        "saldo_antar_pt": sorted((k, round(v - c["akun"].get(k, 0), 2)) for k, v in tahu.items() if abs(v - c["akun"].get(k, 0)) > 0.01),
        "eliminasi": mdb.intercompany_eliminations.count_documents({"source_g6_pair_id": {"$in": pasangan}}) if pasangan else 0,
        "pr": sorted((x["status"], [i["quantity"] for i in x["items"]]) for x in mdb.purchase_requisitions.find({"source_ref_id": c["so"]})),
        "pr_di_pesanan": len(o.get("restock_requests") or []),
        "stok": sorted((r["owner_entity_id"][-4:], r["length_remaining"], r["status"]) for r in mdb.inventory_rolls.find({"product_id": c["pid"]})),
        "saldo_stok": sorted((b["owner_entity_id"][-4:], b.get("available_qty"), b.get("on_hand_qty"), b.get("reserved_qty") or 0) for b in mdb.inventory_balances.find({"product_id": c["pid"]}))}


def serentak():
    acuan = siap()
    m, p, b, kw = aksi(acuan)
    wajib(call(m, p, b, **kw), "acuan")
    utuh, buruk = lihat(acuan), 0
    for jeda in (-0.25, -0.12, -0.06, -0.03, 0.0, 0.03, 0.06, 0.12, 0.25):
        c, jawab = siap(), {}
        m, p, b, _ = aksi(c)

        def kirim(siapa, tunda):
            time.sleep(max(tunda, 0))
            jawab[siapa] = call(m, p, b, u=siapa, key=f"{siapa}{c['so']}")        # noqa: B023
        ts = [threading.Thread(target=kirim, args=("admin", -jeda)), threading.Thread(target=kirim, args=("manager", jeda))]
        [t.start() for t in ts]
        [t.join() for t in ts]
        kode = sorted(r[0] for r in jawab.values())
        ok = kode == [200, 409] and lihat(c) == utuh
        buruk += not ok
        kalah = next((r[1] for r in jawab.values() if r[0] == 409), {})
        print(f"{'OK ' if ok else 'BURUK'} jeda={jeda:+.2f} {kode} {pendek((kalah.get('detail') or {}), 170)}", flush=True)
        if not ok:
            print("     ", pendek({k: (lihat(c)[k], utuh[k]) for k in utuh if lihat(c)[k] != utuh[k]}, 700), flush=True)
    print(f"== rencana serentak: {'LULUS' if not buruk else str(buruk) + ' BURUK'}")
    return buruk


def segera():
    """Orangnya tidak menunggu penyapu: 4 menit sesudah mati ditekan lagi dari layar yang dimuat ulang (kunci tekanan dan angkanya baru)."""
    c = siap()
    m, p, b, kw = aksi(c)
    _, r, log = bunuh(0, m, p, b, **kw)
    assert r[0] == 200, r
    utuh, buruk = lihat(c), 0
    for k in sorted({1 + round(i * (len(log) - 1) / 9) for i in range(10)}):
        c = siap()
        m, p, b, kw = aksi(c)
        bunuh(k, m, p, b, **kw)
        lalu = (datetime.now(timezone.utc) - timedelta(minutes=4)).isoformat()
        mdb.niat_transaksi.update_many({"doc_id": c["so"]}, {"$set": {"updated_at": lalu, "created_at": lalu}})
        mdb.internal_requests.update_many({"source_order_id": c["so"], "saga_lock": {"$exists": True}}, {"$set": {"saga_lock.started_at": lalu}})
        mdb.order_work_locks.delete_many({"_id": c["so"]})          # lepas sendiri 60 detik sesudah mati
        o = call("GET", f"/sales-admin/orders/{c['so']}/fulfillment-plan")[1]
        if o.get("decisions"):      # layarnya sudah menulis keputusannya: tidak ada yang ditekan lagi
            r1 = (200, {})
        else:
            m2, p2, b2, _ = aksi(c)
            r1 = call(m2, p2, b2, key="baru1" + c["so"])
        z = lihat(c)
        beda = {f: (z[f], utuh[f]) for f in utuh if z[f] != utuh[f] and f not in ("jurnal", "saldo_antar_pt", "eliminasi")}   # jurnalnya diteruskan penyapu
        satu = len(z["keputusan"]) <= 1 and len(z["antar_pt"]) <= 2 and len(z["permintaan"]) <= 1
        ok = satu and (not beda or r1[0] == 409)
        buruk += not ok
        print(f"{'OK ' if ok else 'BURUK'} k={k:2} {log[k - 1]:44} → {r1[0]} {pendek(r1[1].get('detail') or '', 150) if r1[0] != 200 else ''} {'utuh' if not beda else 'belum utuh ' + pendek(beda, 400)}", flush=True)
    print(f"== rencana segera: {'LULUS' if not buruk else str(buruk) + ' BURUK'}")
    return buruk


def tuntas():
    def jalani(c):
        """Tugas gudang antar-PT → rollnya pindah milik → diambil dan dikirim ke toko."""
        s = mdb.interco_transactions.find_one({"source_order_id": c["so"], "role": "seller"})
        wajib(post(f"/interco/transactions/{s['id']}/warehouse-task", {}, ent=LAIN), "tugas gudang")
        t = mdb.warehouse_transfers.find_one({"interco_pair_id": s["pair_id"]})
        wajib(post(f"/transfers/{t['id']}/approve", {"approved_by": "u", "rule_exception_reason": "uji"}, ent=LAIN), "acc gudang")
        antar(c["so"])
        ids = [r["id"] for r in mdb.inventory_rolls.find({"product_id": c["pid"]})] + [x["id"] for x in mdb.shipments.find({"order_id": c["so"]})]
        rujuk = "|".join(map(re.escape, [s["pair_id"], c["so"], *ids]))
        je = list(mdb.journal_entries.find({"source_id": {"$regex": rujuk}, "status": {"$ne": "void"}}))
        return {**lihat(c), "jurnal": sorted((j["entity_id"][-4:], j["source_type"], sorted((a["account_code"], round(a.get("debit") or 0, 2), round(a.get("credit") or 0, 2))
                                                                                        for a in j["lines"])) for j in je),
                "surat_jalan": sorted(x["qty"] for x in mdb.shipments.find({"order_id": c["so"]}))}
    c = siap()
    m, p, b, kw = aksi(c)
    _, r, log = bunuh(0, m, p, b, **kw)
    assert r[0] == 200, r
    utuh, buruk = jalani(c), 0
    print("acuan stok", utuh["stok"], "SJ", utuh["surat_jalan"], "jurnal", [(j[0], j[1], sum(a[1] for a in j[2])) for j in utuh["jurnal"]], flush=True)
    for k in ks if isinstance(ks, list) else sorted({1 + round(i * (len(log) - 1) / 5) for i in range(6)}):
        t0 = datetime.now(timezone.utc).isoformat()
        c = siap()
        m, p, b, kw = aksi(c)
        _, _, lg = bunuh(k, m, p, b, **kw)
        mundurkan(t0, {x.split(".")[0] for x in lg})
        nyalakan_lagi()
        r1 = sehat()(m, p, b, **kw)
        r1 = sehat()(m, p, b, **kw) if r1[0] == 409 and "terputus" in pendek(r1[1], 400) else r1
        z = jalani(c)
        ok = z == utuh
        buruk += not ok
        print(f"{'OK ' if ok else 'BURUK'} k={k:2} {log[k - 1]:44} → ulang {r1[0]} → {'stok dan jurnal kedua PT sama' if ok else pendek({f: (z[f], utuh[f]) for f in utuh if z[f] != utuh[f]}, 600)}", flush=True)
    print(f"== rencana tuntas: {'LULUS' if not buruk else str(buruk) + ' BURUK'}")
    return buruk


if __name__ == "__main__":
    sys.exit(bool(tuntas() if MODE == "tuntas" else serentak() if MODE == "serentak" else segera() if MODE == "segera" else tiap_titik(f"rencana {MODE}", siap, aksi, lihat, ks)))
