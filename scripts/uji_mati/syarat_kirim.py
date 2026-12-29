"""Titik mati syarat bayar (C5): pesanan yang ditahan dibayar atau diizinkan, servernya mati sebelum tugas gudangnya turun.
    syarat_kirim.py izin|tanpa_lunas|bayar|khusus|khusus_tiba|sisa|ditutup|banyak [k,k,… | n]
Sesudah server menyala lagi: semuanya terjadi (tugasnya turun tepat sekali) atau belum sama sekali; menekan lagi tidak menggandakan.

izin         tempo, pelanggan menunggak sesudah pesanan dibuat → izin kredit disetujui
tanpa_lunas  CBD belum dibayar → Finance mengizinkan kirim tanpa lunas
bayar        CBD belum dibayar → kwitansinya dicatat
khusus       pesanan khusus CBD, barangnya sudah dipesan → Finance mengizinkan kirim tanpa lunas
khusus_tiba  barang pesanan khusus CBD diterima sebelum dibayar → dipesan dan ditahan, tidak pernah separuh
sisa         60 sudah di gudang, 40 baru datang saat pelanggannya menunggak → izin kredit disetujui
ditutup      60 terkirim, 40 datang dan tertahan karena menunggak → sisanya ditutup; tunggakannya lalu dibayar: tidak ada tugas yang lahir
banyak       5 pesanan tertahan karena menunggak → tunggakannya dibayar: kwitansinya dijawab dulu, sebagian pesanannya turun di latar
"""
import os
import sys
import time
import uuid

import mati
from alur import *  # noqa: F403
from mati import kini, tiap_titik

JENIS = sys.argv[1]
ks = None if not sys.argv[2:] else [int(x) for x in sys.argv[2].split(",")] if "," in sys.argv[2] else int(sys.argv[2])
PT = "ent_ksc"


def uid(a):
    return f"{a}_c5m_{uuid.uuid4().hex[:8]}"


def toko():
    c = uid("cus")
    mdb.customers.insert_one({"id": c, "name": f"Toko {c[-4:]}", "entity_id": PT, "status": "active", "created_at": kini(), "addresses": [{
        "id": f"adr_{c}", "label": "Utama", "city": "Jakarta", "address": "Jl. Uji 5", "recipient_name": "Bu Uji", "phone": "081200000005"}]})
    return c


def barang(*panjang, p=""):
    w = mdb.warehouses.find_one({"code": "WH-JKT"})["id"]
    if not p:
        p = uid("prd")
        mdb.products.insert_one({"id": p, "sku": p.upper()[-12:], "name": f"Kain {p[-4:]}", "price": 10000, "base_unit": "meter", "status": "active", "grade": "A",
                                 "lifecycle": "produksi", "category": "uji", "harga_pokok": 4000, "fabric_type": "woven", "line_code": "printing"})
    for n in panjang:
        mdb.inventory_rolls.insert_one({
            "id": uid("roll"), "roll_no": uid("C5"), "product_id": p, "owner_entity_id": PT, "ownership_type": "internal", "warehouse_id": w, "status": "available",
            "active_movement": None, "length_remaining": float(n), "length_initial": float(n), "unit": "meter", "lot": "L-C5", "dye_lot": "L-C5", "grade": "A",
            "stage": "finished", "unit_cost": 4000, "base_unit_cost": 4000, "reserved_ref": None, "created_at": kini(), "updated_at": kini(),
            "fabric_type": "woven", "line_code": "printing"})
        mdb.inventory_balances.update_one({"product_id": p, "warehouse_id": w, "owner_entity_id": PT}, {
            "$inc": {"available_qty": float(n), "on_hand_qty": float(n)}, "$set": {"updated_at": kini()}, "$setOnInsert": {"id": uid("bal")}}, upsert=True)
    return p


def _selesai():
    return not mdb.sales_orders.count_documents({"id": {"$in": BANYAK}, "$or": [{"credit_hold": True}, {"lepas_lanjut": {"$ne": None}}, {"status": {"$ne": "confirmed"}}]})


def _tunggu_latar(asli):
    """Permintaannya sudah dijawab, pekerjaan di latarnya belum: tunggu selesai, atau sampai prosesnya mati sebelum tulisan ke-k."""
    def panggil(self, *a, **kw):
        r = asli(self, *a, **kw)
        for _ in range(400 if r[0] == 200 and a[1] == "/ar-receipts" else 0):
            if _selesai() or os.waitid(os.P_PID, self.pid, os.WEXITED | os.WNOHANG | os.WNOWAIT):
                break
            time.sleep(0.05)
        time.sleep(0.3)
        return r
    return panggil


def menunggak(c):
    """Satu tagihan lama Rp 1.000.000 yang telat 20 hari (batas bawaan 14), beserta jurnalnya."""
    tgl, oid, sj = hari(-20), uid("so"), uid("sj")
    mdb.sales_orders.insert_one({"id": oid, "number": oid, "customer_id": c, "entity_id": PT, "status": "shipped", "payment_status": "unpaid", "items": [],
                                 "grand_total": 1_000_000.0, "total_amount": 1_000_000.0, "payments": [], "payment_term_days": 0, "payment_term_code": "NET30",
                                 "created_at": f"{tgl}T01:00:00+00:00", "updated_at": f"{tgl}T01:00:00+00:00"})
    mdb.journal_entries.insert_one({"id": uid("je"), "number": f"JE-{sj}", "date": tgl, "entity_id": PT, "status": "posted", "source_type": "shipment_revenue",
                                    "source_id": sj, "ref": {"order_id": oid}, "total_debit": 1_000_000.0, "total_credit": 1_000_000.0, "lines": [
                                        {"account_code": "1-1200", "debit": 1_000_000.0, "credit": 0.0}, {"account_code": "4-1000", "debit": 0.0, "credit": 1_000_000.0}]})
    return oid


def pesan(term, *panjang, qty=100):
    c, p = toko(), barang(*panjang)
    so = wajib(post("/sales-orders", {"customer_id": c, "shipping_address_id": f"adr_{c}", "entity_id": PT, "payment_term_code": term, "delivery_date": hari(3),
                                      "allow_backorder": True, "items": [{"product_id": p, "quantity": qty, "unit": "meter"}]}), "SO")
    return {"cus": c, "prd": p, "so": so["id"], "gt": so["grand_total"], "kunci": uid("k")}


def ajukan_izin(h):
    r = wajib(post(f"/customers/{h['cus']}/credit-override", {"amount": h["gt"], "scope": "pesanan", "order_id": h["so"], "reason_code": "cr_jaminan"}), "izin")
    return {**h, "izin": r["id"]}


def siap():
    if JENIS == "banyak":
        h = pesan("NET30", 100)
        h["semua"] = [h["so"]] + [wajib(post("/sales-orders", {
            "customer_id": h["cus"], "shipping_address_id": f"adr_{h['cus']}", "entity_id": PT, "payment_term_code": "NET30", "delivery_date": hari(3),
            "items": [{"product_id": barang(100), "quantity": 100, "unit": "meter"}]}), "SO")["id"] for _ in range(4)]
        h["lama"] = menunggak(h["cus"])
        assert [konfirmasi(o)[0] for o in h["semua"]] == [409] * 5
        BANYAK[:] = h["semua"]
        return h
    if JENIS in ("sisa", "ditutup"):
        h = pesan("NET30", 60)
        wajib(konfirmasi(h["so"]), "lepas")
        if JENIS == "ditutup":
            [wajib(x, "ambil") for x in ambil(h["so"])]
            lewati_cek_muat(h["so"])
            wajib(post(f"/outbound/tasks/{tugas(h['so'])[0]['id']}/dispatch", {}), "kirim")
        h["lama"] = menunggak(h["cus"])
        barang(40, p=h["prd"])
        # barang yang tiba selagi pesanannya dikunci orang diisikan begitu kuncinya lepas (`backorder_service.isi_yang_dilepas`)
        mdb.sales_orders.update_one({"id": h["so"]}, {"$set": {"backorder_fill_retry": [h["prd"]]}})
        for _ in range(100):
            post(f"/wms/tasks/outbound-from-order/{h['so']}")
            if (mdb.sales_orders.find_one({"id": h["so"]}).get("tugas_tertahan") or {}).get("alokasi"):
                break
            time.sleep(0.1)
        if JENIS == "sisa":
            h = ajukan_izin(h)
        belum, dipesan = 1, 100
    elif JENIS == "izin":
        h = pesan("NET30", 100)
        menunggak(h["cus"])
        assert konfirmasi(h["so"])[0] == 409
        h = ajukan_izin(h)
        belum, dipesan = 0, 100
    else:
        h = pesan("CBD", 100)
        konfirmasi(h["so"])
        belum, dipesan = 0, 100
        if JENIS.startswith("khusus"):
            h["od"] = uid("od")
            mdb.sales_orders.update_one({"id": h["so"]}, {"$set": {"source_special_order_id": h["od"], "status": "reserved"}, "$unset": {"release": "", "pay_hold": ""}})
            mdb.special_orders.insert_one({"id": h["od"], "number": h["od"], "entity_id": PT, "status": "ready", "customer_id": h["cus"], "created_at": kini(),
                                           "linked_sales_order_id": h["so"], "created_by": "admin@kainnusantara.id"})
            if JENIS == "khusus":
                assert wajib(post(f"/special-orders/{h['od']}/prepare-shipment"), "siapkan")["result"]["tertahan"]
    so = mdb.sales_orders.find_one({"id": h["so"]})
    assert len(tugas(h["so"])) == belum and round(sum(a["quantity"] for a in so["allocations"])) == dipesan, (so["status"], len(tugas(h["so"])))
    return h


def aksi(h):
    if JENIS == "ditutup":
        return "POST", f"/sales-orders/{h['so']}/close-remaining", {"reason": "pelanggan tidak jadi mengambil sisanya"}, {}
    if JENIS == "banyak":
        return "POST", "/ar-receipts", {"customer_id": h["cus"], "entity_id": PT, "amount": 1_000_000, "method": "transfer", "account_id": BANK[PT],
                                        "reference_no": h["kunci"], "allocations": [{"order_id": h["lama"], "amount": 1_000_000}]}, {"key": h["kunci"], "u": "finance"}
    if "izin" in h:
        return "POST", f"/credit-overrides/{h['izin']}/decision", {"decision": "approve", "reason": "ada giro mundur"}, {"u": "manager"}
    if JENIS == "bayar":
        return "POST", "/ar-receipts", {"customer_id": h["cus"], "entity_id": PT, "amount": h["gt"], "method": "transfer", "account_id": BANK[PT],
                                        "reference_no": h["kunci"], "allocations": [{"order_id": h["so"], "amount": h["gt"]}]}, {"key": h["kunci"], "u": "finance"}
    if JENIS == "khusus_tiba":
        return "POST", f"/special-orders/{h['od']}/prepare-shipment", {}, {}
    return "POST", f"/sales-orders/{h['so']}/dispatch-payment-release", {"reason": "transfer sore ini"}, {"u": "finance"}


def lihat(h):
    if JENIS == "banyak":
        per = [(mdb.sales_orders.find_one({"id": o}), [t["quantity"] for t in tugas(o)]) for o in h["semua"]]
        return {i: (s["status"], "saga_lock" in s, bool(s.get("credit_hold")), bool(s.get("lepas_lanjut")), t) for i, (s, t) in enumerate(per)}
    if JENIS == "ditutup" and (mdb.sales_orders.find_one({"id": h["so"]}) or {}).get("closed_short") and mdb.sales_orders.find_one({"id": h["lama"]}).get("payment_status") != "paid":
        post("/ar-receipts", {"customer_id": h["cus"], "entity_id": PT, "amount": 1_000_000, "method": "transfer", "account_id": BANK[PT], "reference_no": h["kunci"],
                              "allocations": [{"order_id": h["lama"], "amount": 1_000_000}]}, key=h["kunci"], u="finance")   # tunggakannya dibayar sesudah ditutup
    so = mdb.sales_orders.find_one({"id": h["so"]})
    ov = mdb.credit_overrides.find_one({"id": h.get("izin", "-")}) or {}
    od = mdb.special_orders.find_one({"id": h.get("od", "-")}) or {}
    return {"so": (so["status"], "saga_lock" in so, bool(so.get("credit_hold")), bool(so.get("pay_hold")), bool(so.get("tugas_tertahan")), bool(so.get("lepas_lanjut"))),
            "izin": (bool(so.get("dispatch_payment_release")), ov.get("status"), round(float(ov.get("remaining_amount") or 0)), len(ov.get("used_by") or [])),
            "tugas": sorted((t["quantity"], t["status"]) for t in tugas(h["so"])),
            "kwitansi": sorted((r["status"], r.get("gl_status")) for r in mdb.ar_receipts.find({"allocations.order_id": h["so"]})),
            "khusus": (len(od.get("outbound_task_ids") or []), bool(od.get("shipping_error")), len(od.get("status_history") or []))}


BANYAK = []
if JENIS == "banyak":
    mati.Server.__call__ = _tunggu_latar(mati.Server.__call__)

if __name__ == "__main__":
    sys.exit(bool(tiap_titik("syarat bayar " + JENIS, siap, aksi, lihat, ks)))
