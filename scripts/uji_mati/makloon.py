"""Titik mati makloon (KB-06): kirim bahan (jumlah / roll terpilih), terima hasil (kurang dari harapan / pas, order selesai).
    makloon.py kirim|roll|terima|selesai [k,k,…]"""
import sys
import time

from alur import *  # noqa: F403
from mati import tiap_titik

ks = [int(x) for x in sys.argv[2].split(",")] if sys.argv[2:] else None
PT = "ent_47fee513bc4b"
SELESAI = sys.argv[1] == "selesai"


def _id(koleksi, **q):
    return mdb[koleksi].find_one(q)["id"]


BENANG, KAIN, GD = _id("products", sku="DMO-YRN-KNT-30S"), _id("products", sku="DMO-GRY-KNT-001"), _id("warehouses", code="RCM-KNITTING")


def spk():
    """SPK 25 kg benang; stok bebasnya tepat tiga roll (10, 10, 12) supaya kirim = dua utuh + satu dibelah."""
    mdb.inventory_rolls.update_many({"product_id": BENANG, "warehouse_id": GD, "status": "available"},
                                    {"$set": {"warehouse_id": "disisihkan_uji"}})
    for i, n in enumerate((10, 10, 12)):
        wajib(post("/inventory/initial-stock", {"product_id": BENANG, "warehouse_id": GD, "owner_entity_id": PT, "lot": f"UJ{i}-{time.time_ns()}",
                                                "quantity": n, "unit": "kg"}, ent=PT), "stok awal")
    isi_harga([BENANG], "kg", 40000, PT)   # noqa: F405 — stok awal tidak lagi memuat harga
    o = wajib(post("/makloon-orders", {
        "route_reason": "uji titik mati", "mode": "process_only", "material_product_id": BENANG, "material_qty": 25, "material_unit": "kg",
        "from_warehouse_id": GD, "target_warehouse_id": GD, "entity_id": PT, "manual_material_reason": "uji", "notes": "uji",
        "steps": [{"process_type": "rajut", "stage_code": "rajut", "makloon_id": _id("makloons", name="PT Rajut Cigondewah"), "input_product_id": BENANG,
                   "output_product_id": KAIN, "input_qty": 25, "tariff_basis": "kg", "tariff_rate": 5000}]}, ent=PT), "spk")
    return {"id": o["id"], "roll": [r["id"] for r in mdb.inventory_rolls.find({"product_id": BENANG, "warehouse_id": GD, "status": "available"}).sort("length_remaining", 1)]}


def terkirim():
    c = spk()
    wajib(post(f"/makloon-orders/{c['id']}/issue", {"step_seq": 1, "from_warehouse_id": GD}, ent=PT), "kirim")
    if SELESAI:   # cadangan yang tersisa: dilepas saat order selesai
        mdb.material_reservations.update_one({"ref_id": c["id"]}, {"$set": {"status": "active", "qty": 3}})
    return c


def lihat(c):
    o = mdb.makloon_orders.find_one({"id": c["id"]})
    s = o["steps"][0]
    mv = list(mdb.inventory_movements.find({"source_document": {"$regex": "^" + c["id"]}}))
    kain = list(mdb.inventory_rolls.find({"acquired.ref_id": c["id"], "product_id": KAIN}))
    bon = [b["id"] for b in mdb.vendor_bills.find({"makloon_order_id": c["id"]})]
    return {"status": (o["status"], s["status"], "saga_lock" in o, s.get("gl_status")),
            "je": sorted((j["source_type"], j["total_debit"]) for j in mdb.journal_entries.find(
                {"$or": [{"source_id": {"$regex": c["id"]}}, {"source_id": {"$in": bon}}]})),
            "tagihan": sorted(b["grand_total"] for b in mdb.vendor_bills.find({"makloon_order_id": c["id"]})),
            "mutasi": sorted((m["movement_type"], round(m["quantity"], 2)) for m in mv),
            "bahan": sorted((r["status"], round(r["length_remaining"], 2), len(r.get("belah_tertunda") or [])) for r in mdb.inventory_rolls.find(
                {"$or": [{"id": {"$in": c["roll"]}}, {"parent_roll_id": {"$in": c["roll"]}}]})),
            "kain": sorted((r["status"], r["length_remaining"], bool(r.get("lot_id"))) for r in kain),
            "nilai": (s.get("material_value"), s.get("output_value"), s.get("actual_output_qty")),
            "cadangan": sorted((r["status"], r.get("qty"), r.get("consumed_qty")) for r in mdb.material_reservations.find({"ref_id": c["id"]})),
            "sj": mdb.makloon_shipments.count_documents({"mko_id": c["id"]}), "qc": mdb.wms_tasks.count_documents({"mko_id": c["id"]}),
            "periksa": mdb.inspections.count_documents({"ref_doc_id": c["id"]})}


if sys.argv[1] in ("kirim", "roll"):
    b = tiap_titik("kirim bahan " + sys.argv[1], spk, lambda c: ("POST", f"/makloon-orders/{c['id']}/issue", {
        "step_seq": 1, "from_warehouse_id": GD, **({"roll_ids": c["roll"][:2], "deviation_reason": "uji titik mati"} if sys.argv[1] == "roll" else {})}, {"ent": PT}), lihat, ks)
else:
    b = tiap_titik("terima hasil", terkirim, lambda c: ("POST", f"/makloon-orders/{c['id']}/receive", {
        "step_seq": 1, "actual_output_qty": 25 if SELESAI else 24, "output_warehouse_id": GD, "supplier_dn": "SJ-UJI",
        "rolls": [{"lot": "UJR1", "length": 14, "grade": "A", "dye_lot": ""}, {"lot": "UJR1", "length": 11 if SELESAI else 10, "grade": "A", "dye_lot": ""}]}, {"ent": PT}), lihat, ks)
sys.exit(bool(b))
