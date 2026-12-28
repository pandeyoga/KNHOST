"""Harga pokok roll diisi Keuangan, sebelum atau di tengah pekerjaan barangnya (GUDANG-1): stok = buku pada setiap langkah.
    harga_pokok.py kirim|retur|antar_pt|turun_mutu|pindah_gudang|perbaikan|potong|koreksi|tambah_stok|semua

Di MongoDB asli, lewat API sungguhan. Tidak ada titik mati: yang dibandingkan selisih "nilai roll dikurangi buku besar" sesudah tiap langkah.
Titik mati pengisiannya sendiri ada di `backend/tests/test_bp_GUDANG1_mongo.py`.

kirim         harga diisi → dipesan, dikirim → isian dibatalkan (yang sudah keluar tetap memakai harga itu)
retur         harga diisi → dikirim → diretur, diselesaikan, dilepas dari karantina; dan retur roll yang terkirim tanpa harga lalu diisi
antar_pt      harga diisi di PT penjual → dijual dan diterima PT pembeli → diretur
turun_mutu    harga diisi → roll turun ke BS (nilainya diturunkan) → isian dibatalkan
pindah_gudang roll di perjalanan saat harganya diisi → diterima gudang tujuan
perbaikan     diperbaiki sebelum berharga → harga diisi → dibatalkan → diperbaiki lagi sesudah berharga
potong        potongan pesanan dan pengisian harga ditekan bersamaan, banyak roll
koreksi       panjang roll diukur ulang bersamaan dengan pengisian harga, banyak roll
tambah_stok   stok awal barang yang data barangnya sudah berharga
"""
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import alur
from alur import *  # noqa: F403
from alur import BANK, call, get, mdb, pendek, post, roll_bebas, wajib

PT, HARGA = "ent_ksc", 12_345.67
KOSONG = {"unit_cost": None, "base_unit_cost": None, "cost_missing": True}
salah = []


def selisih(ent=PT):
    r = wajib(get("/gl/inventory-reconciliation", ent=ent), "rekonsiliasi")
    return next(x["difference"] for x in r["rows"] if x["entity_id"] == ent)


class Langkah:
    """`cek(nama)`: selisih PT-PT ini masih sama dengan saat mulai."""

    def __init__(self, judul, *pts):
        self.judul, self.awal = judul, {p: selisih(p) for p in pts or (PT,)}

    def cek(self, nama):
        geser = {p: round(selisih(p) - a, 2) for p, a in self.awal.items()}
        ok = all(abs(g) < 1 for g in geser.values())
        print(f"  {'ok   ' if ok else 'SALAH'} {self.judul}: {nama}", "" if ok else geser, flush=True)
        if not ok:
            salah.append((self.judul, nama, geser))


def isi(rolls, harga=HARGA, ent=PT):
    j = alur.isi_harga([r["product_id"] for r in rolls], rolls[0]["unit"], harga, ent)
    assert j["roll"] == len(rolls), (j["roll"], len(rolls), j["dilewati"])
    return j["dokumen"][0]["id"]


def batal(did, ent=PT):
    return wajib(post(f"/finance/harga-pokok/{did}/batal", {"alasan": "uji alur"}, u="finance", ent=ent, key=uuid.uuid4().hex), "batal")["batal"]


def tanpa_harga(n=1, ent=PT, rolls=None):
    """n roll satu barang yang harganya belum ada. Nilainya dikosongkan langsung, jadi selisih dasarnya dibaca sesudah ini."""
    while not rolls:   # barang yang belum punya roll tanpa harga lain, supaya jumlah yang diisi pasti
        rolls = roll_bebas(n, ent, 20)
        if any(r["acquired"]["via"] != "initial" for r in rolls) or mdb.inventory_rolls.count_documents({"product_id": rolls[0]["product_id"], "owner_entity_id": ent, "$or": [{"unit_cost": {"$in": [None, 0]}}, {"cost_missing": True}]}):
            rolls = None
    mdb.inventory_rolls.update_many({"id": {"$in": [r["id"] for r in rolls]}}, {"$set": KOSONG, "$unset": {"repair_history": ""}})
    return rolls


def pesan(rolls, ent=PT):
    so = wajib(post("/sales-orders", alur.badan_so(rolls, ent=ent), ent=ent), "pesanan")
    alur.konfirmasi(so["id"], ent)
    alur.ambil(so["id"], ent)
    alur.lewati_cek_muat(so["id"], ent)
    return so["id"]


def kirimkan(oid, ent=PT):
    wajib(post(f"/outbound/tasks/{alur.tugas(oid)[0]['id']}/dispatch", {}, ent=ent), "kirim")


def kirim():
    rolls = tanpa_harga(2)
    L = Langkah("kirim")
    did = isi(rolls)
    L.cek("harga diisi")
    so = pesan(rolls[:1])
    L.cek("dipesan dan diambil")
    kirimkan(so)
    L.cek("dikirim")
    b = batal(did)
    assert (b["jumlah_roll"], b["keluar"]) == (1, round(rolls[0]["length_remaining"], 2)), b
    L.cek("isian dibatalkan, satu roll sudah terkirim")


def _retur(so, cust="cust_c0209513ccff"):
    """Retur sampai barangnya lepas dari karantina. → id retur."""
    import base64
    png = base64.b64encode(base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")).decode()
    o = mdb.sales_orders.find_one({"id": so})
    wajib(post("/ar-receipts", {"customer_id": cust, "entity_id": PT, "amount": o["grand_total"], "method": "transfer", "account_id": BANK[PT],
                                "reference_no": f"R{so}", "allocations": [{"order_id": so, "amount": o["grand_total"]}]}), "bayar")
    f = wajib(get(f"/sales-returns-form/pesanan/{so}"), "form")
    sebab = next(x["value"] for x in f["reasons"] if not x["butuh_catatan"])
    r = wajib(post("/sales-returns-form", {
        "order_id": so, "wish": "nota_kredit", "return_plan": {"cara": "dikirim_toko", "address_id": f["address_id"]}, "notes": "uji alur",
        "photos": [{"name": "f.png", "type": "image/png", "data": png}] * max(f["photo_min"], 1),
        "items": [{"roll_id": x["roll_id"], "quantity": x["remaining"], "reason": sebab} for x in f["rolls"]]}), "ajukan")
    ids = [x["roll_id"] for x in f["rolls"]]
    wajib(post(f"/sales-returns/{r['id']}/approve", {"notes": "ok", "ack_flags": True, "ack_note": "sudah diperiksa"}, u="manager"), "setujui")
    mdb.sales_returns.update_one({"id": r["id"]}, {"$set": {"flow": "qc2"}})   # pintu ambil dan terimanya; penyelesaiannya alur lama
    wajib(post(f"/sales-returns/{r['id']}/qc2/pickup", {"codes": ids, "holder_type": "armada", "holder_name": "Uji"}), "ambil")
    wajib(post(f"/sales-returns/{r['id']}/journey/scan", {"stage": "received", "codes": ids, "warehouse_id": "wh_9ddf05153a65"}), "terima")
    items = mdb.sales_returns.find_one({"id": r["id"]})["items"]
    for it in items:
        it["inspection"] = {"grade": "A", "roll_results": {i: {"grade": "A", "actual_qty": q, "condition": "ok"} for i, q in it["roll_qtys"].items()}}
    mdb.sales_returns.update_one({"id": r["id"]}, {"$set": {"status": "inspected", "items": items}, "$unset": {"flow": ""}})
    return r["id"], ids


def _selesaikan(rid, ids):
    wajib(post(f"/sales-returns/{rid}/roll-settlement", {"rolls": [{"roll_id": i, "outcome": "refund"} for i in ids], "decision_note": "uji",
                                                        "refund_account_id": BANK[PT]}, u="finance"), "selesaikan")


def _lepas(rid):
    wajib(post(f"/sales-returns/{rid}/quarantine/release", {"decisions": [], "notes": "uji"}, u="manager"), "lepas karantina")


def retur():
    rolls = tanpa_harga(1)
    L = Langkah("retur")
    isi(rolls)
    so = pesan(rolls)
    kirimkan(so)
    L.cek("harga diisi, dikirim")
    rid, ids = _retur(so)
    L.cek("barang retur diterima gudang")
    _selesaikan(rid, ids)
    L.cek("uangnya diselesaikan")
    _lepas(rid)
    L.cek("lepas dari karantina")
    x = mdb.inventory_rolls.find_one({"return_id": rid})
    assert x["status"] == "available" and abs(x["unit_cost"] - HARGA) < 0.01, (x["status"], x["unit_cost"])
    # terkirim saat belum berharga, kembali, lalu diisi
    rolls = tanpa_harga(1)
    L = Langkah("retur tanpa harga")
    so = pesan(rolls)
    kirimkan(so)
    rid, ids = _retur(so)
    r = post("/finance/harga-pokok", {"kelompok": [{"product_ids": [rolls[0]["product_id"]], "satuan": rolls[0]["unit"], "nama": "uji", "harga": 1}]}, u="finance",
             ent=PT, key=uuid.uuid4().hex)
    assert r[1]["roll"] == 0, "roll yang returnya belum diputus tidak boleh diisi"
    _selesaikan(rid, ids)
    _lepas(rid)
    L.cek("diretur dan dilepas")
    isi([{**rolls[0], "id": ids[0]}])
    L.cek("diisi sesudah returnya diputus")


def antar_pt():
    import antar_pt as ap
    asli = ap.rolls

    def rolls(n):
        pid, q = asli(n)
        k = sorted(mdb.inventory_rolls.find({"product_id": pid, "owner_entity_id": ap.JUAL, "status": "available", "stage": "finished", "grade": "A",
                                             "warehouse_id": ap.GUDANG, "length_remaining": {"$gte": 20}, "length_reserved": {"$in": [None, 0]}, "reserved_ref": None}),
                   key=lambda r: r["length_remaining"])
        tanpa_harga(rolls=k)
        dasar["L"] = Langkah("antar-PT", ap.JUAL, ap.BELI)
        isi(k, ent=ap.JUAL)
        dasar["L"].cek("harga diisi di PT penjual")
        return pid, q
    dasar = {}
    ap.rolls = rolls
    c = ap.bertugas(1)
    L = dasar["L"]
    L.cek("dipesan PT pembeli")
    wajib(post(f"/transfers/{c['t']}/approve", ap.SETUJU, ent=ap.JUAL), "acc gudang")
    L.cek("diterima PT pembeli")
    r = mdb.inventory_rolls.find_one({"acquired.ref_id": c["t"]})
    assert (r["unit_cost"], r["cost_missing"]) == (ap.HARGA, False), (r["unit_cost"], r.get("cost_missing"))
    it = ap.ict(c["p"])["seller"]["items"][0]
    z = wajib(post("/interco/returns", {"interco_id": c["s"], "items": [{"product_id": it["product_id"], "quantity": it["quantity"], "roll_ids": []}],
                                        "reason": "uji alur retur"}, ent=ap.BELI), "retur antar-PT")
    rid = z["returner"]["id"]
    wajib(post(f"/interco/returns/{rid}/approve", {}, u="manager", ent=ap.JUAL), "setujui")
    t = wajib(post(f"/interco/returns/{rid}/warehouse-task", {}, ent=ap.BELI), "tugas")["id"]
    wajib(post(f"/transfers/{t}/approve", ap.SETUJU, ent=ap.BELI), "acc gudang retur")
    L.cek("diretur ke PT penjual")
    assert abs(mdb.inventory_rolls.find_one({"id": r["id"]})["unit_cost"] - HARGA) < 0.01


def turun_mutu():
    rolls = tanpa_harga(2)
    L = Langkah("turun mutu")
    did = isi(rolls)
    wajib(post(f"/inventory/rolls/{rolls[0]['id']}/grade-override", {"grade": "BS", "reason": "uji alur turun mutu"}), "turun mutu")
    L.cek("satu roll turun ke BS")
    print("       nilai per satuan sekarang", mdb.inventory_rolls.find_one({"id": rolls[0]["id"]})["unit_cost"])
    batal(did)
    L.cek("isian dibatalkan")


def pindah_gudang():
    rolls = tanpa_harga(1)
    L = Langkah("pindah gudang")
    r = rolls[0]
    tujuan = next(w["id"] for w in mdb.warehouses.find({"sharing_mode": {"$ne": "dedicated"}, "id": {"$ne": r["warehouse_id"]}, "active": {"$ne": False}, "roles": {"$ne": "return"}}))
    t = wajib(post("/transfers", {"source_warehouse_id": r["warehouse_id"], "dest_warehouse_id": tujuan, "owner_entity_id": PT,
                                  "items": [{"product_id": r["product_id"], "qty": r["length_remaining"], "roll_ids": [r["id"]]}]}), "pindah")["id"]
    wajib(post(f"/transfers/{t}/approve", {"approved_by": "u", "rule_exception_reason": "uji alur"}), "setujui")
    for st in ("picking", "staging", "dispatched"):
        if mdb.warehouse_transfers.find_one({"id": t})["status"] not in ("dispatched", "in_transit"):
            post(f"/transfers/{t}/status", {"status": st, "updated_by": "u"})
    kini = mdb.inventory_rolls.find_one({"id": r["id"]})
    assert kini["status"] == "in_transit_transfer", kini["status"]
    isi(rolls)
    L.cek("harga diisi saat rollnya di jalan")
    wajib(post(f"/transfers/{t}/receive", {"lines": [{"roll_id": r["id"], "outcome": "received"}], "rule_exception_reason": "uji alur"}), "terima")
    L.cek("diterima gudang tujuan")
    kini = mdb.inventory_rolls.find_one({"id": r["id"]})
    assert (kini["warehouse_id"], kini["unit_cost"]) == (tujuan, HARGA), (kini["warehouse_id"], kini["unit_cost"])


def _perbaiki(r, ongkos):
    ro = wajib(post("/repair-orders", {"kind": "perbaikan", "partner_type": "internal", "roll_ids": [r["id"]], "lines": [{"roll_id": r["id"]}], "reason": "uji alur",
                                       "cost": {"basis": "lumpsum", "rate": ongkos}}), "perbaikan")
    wajib(post(f"/repair-orders/{ro['id']}/send", {}), "kirim perbaikan")
    wajib(post(f"/repair-orders/{ro['id']}/receive", {"lines": [{"roll_id": r["id"], "qty_out": r["length_remaining"], "grade": "A"}], "actual_cost": ongkos}), "terima")


def perbaikan():
    rolls = tanpa_harga(2)
    L = Langkah("perbaikan")
    _perbaiki(rolls[0], 100_000)
    L.cek("diperbaiki sebelum berharga")
    did = isi(rolls, 10_000)
    L.cek("harga diisi di atas ongkosnya")
    q = rolls[0]["length_remaining"]
    assert abs(mdb.inventory_rolls.find_one({"id": rolls[0]["id"]})["unit_cost"] - (10_000 + 100_000 / q)) < 0.001
    batal(did)
    L.cek("dibatalkan")
    isi(rolls, 9_000)
    _perbaiki(rolls[0], 50_000)
    L.cek("diisi ulang, lalu diperbaiki lagi")


def potong(n=24):
    for jeda in (0.0, 0.03, 0.08, 0.15, 0.3):
        t = uuid.uuid4().hex[:6]
        pid, oid = f"prod_uji_{t}", f"so_uji_{t}"
        mdb.products.insert_one({"id": pid, "name": f"Kain {t}", "sku": f"UJ-{t}".upper(), "base_unit": "yard", "status": "active", "harga_pokok": 0})
        mdb.sales_orders.insert_one({"id": oid, "number": f"UJ/{t}", "entity_id": PT, "status": "confirmed", "items": [], "created_at": "2026-12-28T00:00:00+00:00"})
        ids = [f"roll_uji_{t}_{i:03d}" for i in range(n)]
        mdb.inventory_rolls.insert_many([{
            "id": r, "roll_no": f"UJ-{t}-{i:03d}", "product_id": pid, "owner_entity_id": PT, "warehouse_id": "wh_jakarta", "status": "available",
            "length_initial": 100.0, "length_remaining": 100.0, "unit": "yard", "grade": "A", **KOSONG, "acquired": {"via": "initial", "ref_id": "manual"},
            "created_at": "2026-01-02T00:00:00+00:00", "updated_at": "2026-01-02T00:00:00+00:00", "length_reserved": 30.0,
            "length_reservations": [{"id": f"rsv_{t}{i}", "qty": 30.0, "ref": {"type": "sales_order", "id": oid}, "status": "reserved"}]} for i, r in enumerate(ids)])
        L = Langkah(f"potong bersamaan (jeda {jeda})")
        with ThreadPoolExecutor(12) as ex:
            q = ex.submit(post, "/finance/harga-pokok", {"kelompok": [{"product_ids": [pid], "satuan": "yard", "nama": "uji", "harga": 10_000}]}, u="finance", ent=PT, key=t)
            time.sleep(jeda)
            f = [ex.submit(post, f"/inventory/rolls/{r}/reservations/rsv_{t}{i}/cut", {"actual_length": 28, "waste": 2, "waste_reason": "ujung kotor sekali"}) for i, r in enumerate(ids)]
            h = [x.result() for x in f]
            s, j = q.result()
        assert {x[0] for x in h} == {200} and s == 200, ({x[0] for x in h}, s, pendek(next((x[1] for x in h if x[0] != 200), j)))
        semua = list(mdb.inventory_rolls.find({"product_id": pid}))
        belum = sum(1 for r in semua if not r["unit_cost"])
        L.cek(f"{len(semua)} roll, {belum} potongan lahir sebelum harganya diisi")
        if belum:
            wajib(post("/finance/harga-pokok", {"kelompok": [{"product_ids": [pid], "satuan": "yard", "nama": "uji", "harga": 10_000}]}, u="finance", ent=PT, key=t + "b"), "isi sisanya")
            L.cek("sisanya diisi")
        for d in mdb.pengisian_harga_pokok.find({"product_ids": pid}, {"id": 1}):
            batal(d["id"])
        L.cek("semua dibatalkan, potongannya ikut")
        assert mdb.inventory_rolls.count_documents({"product_id": pid, "unit_cost": {"$gt": 0}}) == 0


def koreksi(n=16):
    """Panjang diukur ulang (kurang, lebih, habis) bersamaan dengan pengisian harga."""
    for jeda in (0.0, 0.05, 0.12, 0.25):
        t = uuid.uuid4().hex[:6]
        pid = f"prod_uji_{t}"
        mdb.products.insert_one({"id": pid, "name": f"Kain {t}", "sku": f"UJ-{t}".upper(), "base_unit": "yard", "status": "active", "harga_pokok": 0})
        ids = [f"roll_uji_{t}_{i:03d}" for i in range(n)]
        mdb.inventory_rolls.insert_many([{
            "id": r, "roll_no": f"UJ-{t}-{i:03d}", "product_id": pid, "owner_entity_id": PT, "warehouse_id": "wh_jakarta", "status": "available",
            "length_initial": 100.0, "length_remaining": 100.0, "unit": "yard", "grade": "A", "lot": "L", "bin_id": None, **KOSONG,
            "acquired": {"via": "initial", "ref_id": "manual"}, "created_at": "2026-01-02T00:00:00+00:00", "updated_at": "2026-01-02T00:00:00+00:00"} for i, r in enumerate(ids)])
        L = Langkah(f"koreksi bersamaan (jeda {jeda})")
        with ThreadPoolExecutor(9) as ex:
            q = ex.submit(post, "/finance/harga-pokok", {"kelompok": [{"product_ids": [pid], "satuan": "yard", "nama": "uji", "harga": 10_000}]}, u="finance", ent=PT, key=t)
            time.sleep(jeda)
            f = [ex.submit(post, f"/inventory/rolls/{r}/correct", {"reason": "uji diukur ulang", "changes": {"qty": (60, 105, 0)[i % 3]}, "expected": {
                "length_remaining": 100.0, "lot": "L", "grade": "A", "bin_id": None}}) for i, r in enumerate(ids)]
            h = [x.result() for x in f]
            s, j = q.result()
        assert {x[0] for x in h} == {200} and s == 200, ({x[0] for x in h}, s, pendek(next((x[1] for x in h if x[0] != 200), j)))
        L.cek(f"{n} roll dikoreksi, {j['roll']} roll diisi")


def tambah_stok():
    r = tanpa_harga(1)[0]
    mdb.inventory_rolls.update_one({"id": r["id"]}, {"$set": {k: r[k] for k in ("unit_cost", "base_unit_cost")} | {"cost_missing": False}})
    p = mdb.products.find_one({"id": r["product_id"]})
    mdb.products.update_one({"id": p["id"]}, {"$set": {"cost_price": 5_000}})
    L = Langkah("tambah stok")
    b = {"product_id": p["id"], "warehouse_id": r["warehouse_id"], "quantity": 10, "unit": p["base_unit"], "owner_entity_id": PT, "lot": "UJI", "grade": "A"}
    rid = wajib(post("/inventory/initial-stock", b), "stok awal")["roll_id"]
    L.cek("stok awal barang yang data barangnya berharga")
    assert post("/inventory/initial-stock", {**b, "unit_cost": 7_000})[0] == 400
    isi([{**r, "id": rid}])
    L.cek("diisi Keuangan")


ALUR = {f.__name__: f for f in (kirim, retur, antar_pt, turun_mutu, pindah_gudang, perbaikan, potong, koreksi, tambah_stok)}
if __name__ == "__main__":
    for nama in (ALUR if sys.argv[1:] in ([], ["semua"]) else sys.argv[1:]):
        try:
            ALUR[nama]()
        except (AssertionError, RuntimeError) as exc:
            print(f"  SALAH {nama}: {str(exc)[:600]}", flush=True)
            salah.append((nama, "berhenti", str(exc)[:200]))
    print("SEMUA COCOK" if not salah else f"{len(salah)} SALAH")
    sys.exit(bool(salah))
