"""Titik mati putusan barang kurang di gudang (G6-B putaran 4): menurunkan jumlah tugas ambil yang bermasalah.
    barang_kurang.py utuh|potong|sebagian|harga [k,k,…]
utuh      pesanan berfaktur, satu roll cadangan dilepas utuh          potong  sebagian roll masih dibutuhkan → jadi reservasi potong
sebagian  satu roll sudah diambil, sisanya ditutup                     harga   harganya sudah dikoreksi lewat nota sebelum barangnya kurang
Satu per satu: penyapu tiap percobaan ikut meneruskan pekerjaan uji lain di DB yang sama, jadi bacaannya bisa separuh jalan."""
import sys

JENIS, ks = sys.argv[1], [int(x) for x in sys.argv[2].split(",")] if sys.argv[2:] else None
sys.argv[1:] = ["disiapkan"]   # penyiapan barang dan pembacaan keadaan dipinjam dari titik mati koreksi pesanan

import koreksi_pesanan as kp  # noqa: E402
from alur import *  # noqa: E402,F403
from mati import tiap_titik  # noqa: E402

JUMLAH = {"utuh": 150, "potong": 120, "sebagian": None, "harga": 100}[JENIS]


def siap():
    merah = kp.barang("Katun Merah", 10000)
    c = mdb.customers.find_one({"id": "cust_c0209513ccff"})
    oid = wajib(post("/sales-orders", {
        "customer_id": c["id"], "shipping_address_id": c["addresses"][0]["id"], "entity_id": kp.PT, "payment_term_code": "NET30",
        "items": [{"product_id": merah, "quantity": 200, "unit": "meter"}], "delivery_date": hari(3)}), "SO")["id"]
    wajib(konfirmasi(oid), "konfirmasi")
    wajib(post(f"/sales-orders/{oid}/tax-invoice", {}), "faktur")
    t = tugas(oid)[0]
    post(f"/outbound/tasks/{t['id']}/release", {})   # yang belum terjadwal sudah bisa diambil
    if JENIS in ("sebagian", "harga"):
        r = mdb.inventory_rolls.find_one({"reserved_ref.id": oid})
        wajib(post(f"/outbound/tasks/{t['id']}/scan-pick", {}, params={"roll_id": r["roll_no"]}), "ambil")
    if JENIS == "harga":
        a = wajib(post(f"/sales-orders/{oid}/changes", {"lines": [{"product_id": merah, "price": 12000}], "note": "uji titik mati"}), "harga")
        if a["status"] == "pending_approval":
            a = wajib(post(f"/amendments/{a['id']}/decision", {"action": "approve", "note": "uji titik mati"}, u="manager"), "setuju")
        assert a["method"] == "debit_note", pendek(a, 400)
    wajib(post(f"/outbound/tasks/{t['id']}/escalate", {}, params={"reason": "barang kurang di rak"}), "kendala")
    return {"so": oid, "kain": {"merah": merah}, "tugas": t["id"]}


def lihat(c):
    t = mdb.wms_tasks.find_one({"id": c["tugas"]})
    so = mdb.sales_orders.find_one({"id": c["so"]})
    rl = list(mdb.inventory_rolls.find({"product_id": c["kain"]["merah"]}))
    return {**kp.lihat(c), "putusan": (t["escalation"]["status"], "saga_lock" in t, t["quantity"], t["status"]),
            "potong": sorted((r["length_remaining"], x["qty"]) for r in rl for x in r.get("length_reservations") or []),
            "tautan_potong": sorted(x.get("length") or 0 for a in so.get("allocations") or [] for x in a.get("rolls") or [] if x.get("pending_cut")),
            "mutasi": sorted(m["quantity"] for m in mdb.inventory_movements.find(
                {"source_document": c["so"], "movement_type": "release_reservation"})),
            "riwayat": sum(x.get("event") == "qty_adjusted" for x in so.get("timeline") or [])}


def aksi(c):
    isi = {"close_remainder": "true"} if JUMLAH is None else {"adjusted_qty": JUMLAH}
    return "POST", f"/outbound/tasks/{c['tugas']}/resolve-escalation", {}, {"params": {**isi, "resolution_notes": "stok rak kurang"}}


if __name__ == "__main__":
    sys.exit(bool(tiap_titik("barang kurang " + JENIS, siap, aksi, lihat, ks)))
