"""Titik mati jalan-jalan yang melahirkan dokumen dulu dan mencatatnya di dokumen asal sesudahnya, di sekitar kekurangan pesanan.
    dokumen_dulu.py antrean|langsung|restock|pindah [banyaknya titik]
antrean  = permintaan antar-PT milik sales dijadikan transaksi                 langsung = transaksi antar-PT dibuat dan dikonfirmasi langsung
restock  = "Repeat/Restock" di rincian pesanan (PR)                            pindah   = pindah gudang dibuat (rollnya ditahan sejak itu)
Kiriman ulangnya memakai kunci tekanan yang sama, seperti layarnya.
restock: PR yang lahir utuh sendiri; catatannya di pesanan dan kabar ke MD menyusul saat dikirim ulang.
pindah MASIH MERAH: rollnya ditahan sebelum dokumennya lahir, dan tidak ada yang melepasnya bila servernya mati di antaranya."""
import sys

from alur import *  # noqa: F403
from mati import tiap_titik
from versi_warna_utuh import GUDANG, LAIN, PT, konfirmasi, pesan, warna

MODE = sys.argv[1]
TUJUAN = "wh_441aa26b1956"


def siap():
    v = warna((1, PT, [40]), (1, LAIN, [60, 70]))
    pid = v[1]
    mdb.products.update_one({"id": pid}, {"$unset": {"versi_pemasok": "", "kelompok_jual": "", "variant_options": ""}})
    mdb.product_templates.update_one({"id": mdb.products.find_one({"id": pid})["template_id"]}, {"$set": {"restock_source": {"mode": "supplier"}}})
    wajib(post("/interco/prices/bulk", {"seller_entity_id": LAIN, "buyer_entity_id": PT, "items": [{"product_id": pid, "unit_price": 7000}], "notes": "uji"}), "harga")
    c = {"pid": pid}
    if MODE in ("antrean", "restock"):
        so = pesan([(pid, 100)], allow_backorder=True)
        wajib(konfirmasi(so["id"]), "lepas")
        c["so"] = so["id"]
    if MODE == "antrean":
        c["pin"] = wajib(post("/internal-requests", {"items": [{"product_id": pid, "quantity": 60}], "reason": "stok kurang", "source_order_id": c["so"]}), "minta")["id"]
    return c


def aksi(c):
    kw = {"key": f"dd{MODE}{c['pid']}"}
    if MODE == "antrean":
        return "POST", f"/internal-requests/{c['pin']}/convert", {"source_entity_id": LAIN, "submit_now": True}, kw
    if MODE == "langsung":
        return "POST", "/interco/transactions", {"seller_entity_id": LAIN, "buyer_entity_id": PT, "items": [{"product_id": c["pid"], "quantity": 60}], "submit_now": True}, {**kw, "ent": LAIN}
    if MODE == "restock":
        return "POST", f"/sales-orders/{c['so']}/repeat-restock", {"items": [{"product_id": c["pid"], "quantity": 60}], "reason": "kurang"}, kw
    return "POST", "/transfers", {"source_warehouse_id": GUDANG, "dest_warehouse_id": TUJUAN, "items": [{"product_id": c["pid"], "qty": 40}], "owner_entity_id": PT}, kw


def lihat(c):
    ic = list(mdb.interco_transactions.find({"items.product_id": c["pid"]}))
    pasangan = sorted({x["pair_id"] for x in ic})
    o = mdb.sales_orders.find_one({"id": c.get("so") or "-"}) or {}
    return {"antar_pt": sorted((x["role"], x["status"], x.get("gl_status"), "saga_lock" in x) for x in ic),
            "eliminasi": mdb.intercompany_eliminations.count_documents({"source_g6_pair_id": {"$in": pasangan}}) if pasangan else 0,
            "permintaan": [(x["status"], bool(x.get("interco_pair_id")), "saga_lock" in x) for x in mdb.internal_requests.find({"id": c.get("pin") or "-"})],
            "pr": sorted(x["status"] for x in mdb.purchase_requisitions.find({"items.product_id": c["pid"]})), "pr_di_pesanan": len(o.get("restock_requests") or []),
            "pindah": sorted(x["status"] for x in mdb.warehouse_transfers.find({"items.product_id": c["pid"]})),
            "roll": sorted((r["owner_entity_id"][-4:], r["length_remaining"], r["status"], bool(r.get("reserved_ref"))) for r in mdb.inventory_rolls.find({"product_id": c["pid"]}))}


if __name__ == "__main__":
    sys.exit(bool(tiap_titik(f"dokumen dulu, {MODE}", siap, aksi, lihat, int(sys.argv[2]) if sys.argv[2:] else 8,
                             bertahap=lambda t: MODE == "restock" and bool(t["pr"]) and not t["pr_di_pesanan"])))
