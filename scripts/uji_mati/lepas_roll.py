"""Titik mati lepas roll dan gerbang ke gudang (PP-28): servernya mati di antara dua tulisan, lalu menyala lagi.
    lepas_roll.py lepas|lepas_dp|ulang|ulang_disetujui|setujui_khusus|batas|giro_batal [k,k,… | n]
Sesudah itu semuanya terjadi atau belum sama sekali; menekan lagi tidak menggandakan.

lepas            semua roll pesanan dilepas → pesanannya Pending, rollnya bebas
lepas_dp         sama, pesanan CBD yang sudah disetujui dan dibayar sebagian → tetap disetujui, batas bayarnya berhenti
ulang            pesanan Pending yang rollnya dilepas → dipesan ulang
ulang_disetujui  sama, sudah disetujui dan diperiksa → dipesan ulang lalu turun ke gudang
setujui_khusus   pesanan khusus yang barangnya sudah datang dan hanya menunggu manajer → disetujui, tugasnya turun
giro_batal       giro ditolak bank sesudah manajer memberi izin kirim → kwitansinya batal, izinnya gugur, pemberi izin dan Finance dikabari sekali
batas            batas menunggu manajer lewat → penyapu melepas rollnya, pesanannya tetap ada
"""
import collections
import sys

import mati
from alur import *  # noqa: F403
from mati import kini, tiap_titik

JENIS = sys.argv[1]
sys.argv = [sys.argv[0], "izin", *sys.argv[2:]]          # `syarat_kirim` membaca argumennya sendiri saat diimpor
import syarat_kirim as sk  # noqa: E402

ks, PT, uid = sk.ks, sk.PT, sk.uid
ISI = {"roll_ids": [], "reason": "toko minta ditunda"}


def putusan(jam=0):
    from datetime import datetime, timedelta, timezone
    return {"id": uid("soappr"), "type": "nilai", "required_role": "manager", "status": "pending", "requested_by": "Sales", "amount": 1_000_000,
            "requested_at": (datetime.now(timezone.utc) - timedelta(hours=jam)).isoformat()}


def siap():
    h = sk.pesan("CBD" if JENIS in ("lepas_dp", "giro_batal") else "NET30", 100)
    so = {"id": h["so"]}
    if JENIS == "lepas_dp":
        konfirmasi(h["so"])
        wajib(post("/ar-receipts", {"customer_id": h["cus"], "entity_id": PT, "amount": 400_000, "method": "transfer", "account_id": BANK[PT],
                                    "reference_no": h["kunci"], "allocations": [{"order_id": h["so"], "amount": 400_000}]}, key=h["kunci"], u="finance"), "uang muka")
    if JENIS == "giro_batal":
        konfirmasi(h["so"])
        mdb.bank_accounts.update_one({"id": BANK[PT]}, {"$addToSet": {"payment_method_codes": "giro"}})
        h["rc"] = wajib(post("/ar-receipts", {"customer_id": h["cus"], "entity_id": PT, "amount": 1_110_000, "method": "giro", "account_id": BANK[PT],
                                              "reference_no": h["kunci"], "giro_due_date": "2027-01-10",
                                              "allocations": [{"order_id": h["so"], "amount": 1_110_000}]}, key=h["kunci"], u="finance"), "giro")["id"]
        wajib(post(f"/sales-orders/{h['so']}/dispatch-payment-release", {"reason": "giro bank besar, toko lama"}, u="manager"), "izin")
        assert len(tugas(h["so"])) == 1
    if JENIS == "ulang_disetujui":
        mdb.sales_orders.update_one(so, {"$set": {"status": "approved", "release": {"requested": True, "by": "Admin"}, "verification": {"status": "verified"}}})
    if JENIS.startswith("ulang"):
        wajib(post(f"/sales-orders/{h['so']}/items/semua/release-rolls", ISI), "lepas")
        # `mati` memundurkan waktu kunci 11 menit; mutasi saat pesanannya dibuat harus tetap lebih tua dari kunci pengisian yang terputus
        mdb.inventory_movements.update_many({"source_document": h["so"]}, {"$set": {"timestamp": "2026-01-01T00:00:00+00:00"}})
    if JENIS == "batas":
        mdb.sales_orders.update_one(so, {"$set": {"status": "waiting_approval", "pending_approvals": [putusan(169)], "approval_required": True,
                                                  "reservation_expires_at": "2026-01-01T00:00:00+00:00"}})
    if JENIS == "setujui_khusus":
        h["od"], p = uid("od"), putusan()
        mdb.sales_orders.update_one(so, {"$set": {"source_special_order_id": h["od"], "pending_approvals": [p], "approval_required": True}})
        mdb.special_orders.insert_one({"id": h["od"], "number": h["od"], "entity_id": PT, "status": "ready", "customer_id": h["cus"], "created_at": kini(),
                                       "linked_sales_order_id": h["so"], "created_by": "admin@kainnusantara.id"})
        h["putusan"] = p["id"]
        assert wajib(post(f"/special-orders/{h['od']}/prepare-shipment"), "siapkan")["result"]["tertahan"] and not tugas(h["so"])
    return h


def aksi(h):
    if JENIS.startswith("ulang"):
        return "POST", f"/sales-orders/{h['so']}/extend-reservation", {"pesan_ulang": True}, {}
    if JENIS == "setujui_khusus":
        return "POST", f"/sales-orders/{h['so']}/approvals/{h['putusan']}/decide", {"decision": "approve", "notes": "sudah dicek"}, {"u": "manager"}
    if JENIS == "giro_batal":
        return "POST", f"/ar-receipts/{h['rc']}/void", {"reason": "giro ditolak bank"}, {}
    if JENIS == "batas":
        return "POST", "/scheduler/jobs/reservation_expiry/run", {}, {}
    return "POST", f"/sales-orders/{h['so']}/items/semua/release-rolls", ISI, {}


def gerbang(oid):
    st = wajib(get(f"/sales-orders/{oid}/dispatch-payment-gate"), "gerbang")
    return st["blocked"], st["paid"], (st["release_exceeded"] or {}).get("sebab")


def lihat(h):
    so = mdb.sales_orders.find_one({"id": h["so"]})
    rolls = list(mdb.inventory_rolls.find({"product_id": h["prd"]}))
    saldo = list(mdb.inventory_balances.find({"product_id": h["prd"]}))
    return {"so": (so["status"], so.get("sub_status"), "saga_lock" in so, bool(so.get("lepas_lanjut")), bool(so.get("tugas_tertahan")), round(float(so.get("paid_total") or 0))),
            "diminta": (bool(so.get("pesan_ulang_pada")), any(b.get("stok_sejak") for b in so["backorders"])),
            "batas": (bool(so.get("pay_hold")), bool((so.get("pay_hold") or {}).get("due_at"))),
            "isi": (sorted(a["quantity"] for a in so["allocations"]), sorted(b["backorder_qty"] for b in so["backorders"] if b.get("status") != "fulfilled"),
                    [(i["reserved_qty"], i["backorder_qty"]) for i in so["items"]]),
            "catatan": len(so.get("reservation_releases") or []), "putusan": [p["status"] for p in so.get("pending_approvals") or []],
            "roll": sorted((r["status"], r["length_remaining"], (r.get("reserved_ref") or {}).get("id") == h["so"]) for r in rolls),
            "saldo": sorted((round(b.get("available_qty") or 0), round(b.get("reserved_qty") or 0)) for b in saldo),
            # pengisian yang terputus dilepas lalu diisi lagi (`backorder_service.lanjutkan_isi`): pasangannya tercatat, jadi yang dibandingkan jumlah bersihnya
            "mutasi": round(sum(m["quantity"] * {"reservation": 1, "release_reservation": -1}.get(m["movement_type"], 0)
                                for m in mdb.inventory_movements.find({"source_document": h["so"]})), 2),
            "tugas": sorted((t["quantity"], t["status"]) for t in tugas(h["so"])),
            "giro": (gerbang(h["so"]), (mdb.ar_receipts.find_one({"id": h["rc"]}) or {}).get("status"), sorted(
                collections.Counter(n["recipient_user"] for n in mdb.notifications.find({"doc_id": h["so"], "type": "izin_giro_gugur"})).values())) if "rc" in h else None,
            "kabar": mdb.notifications.count_documents({"doc_id": h["so"], "ref": {"$regex": "^lepas_tunggu"}}) > 0}


if __name__ == "__main__":
    sys.exit(bool(tiap_titik("lepas roll " + JENIS, siap, aksi, lihat, ks)))
