"""Titik mati penerimaan (UANG-05, KB-04): selesaikan tugas terima dan tutup kedatangan.
    terima.py langsung|rinci|tutup [k,k,…]
    terima.py catat [k,k,…]     server mati saat kedatangan baru dicatat (PP-07, PP-12): kedatangan yang terlanjur tersimpan terlihat dan bisa
                                dibatalkan, PO-nya tidak ikut terkunci, dan sesudah dibatalkan pemasoknya bisa diganti lagi"""
import sys

from alur import *  # noqa: F403
from mati import bunuh, kini, mundurkan, nyalakan_lagi, sehat, tiap_titik

ks = [int(x) for x in sys.argv[2].split(",")] if sys.argv[2:] else None


def lihat(c):
    po = mdb.purchase_orders.find_one({"id": c["po"]})
    ts = list(mdb.wms_tasks.find({"po_id": c["po"], "flow_type": "inbound"}))
    ids = [t["id"] for t in ts]
    rs = list(mdb.inventory_rolls.find({"grn_task_id": {"$in": ids}}))
    g = mdb.goods_receipts.find_one({"id": c.get("grn")}) or {}
    lot = list(mdb.inventory_lots.find({"id": {"$in": [r.get("lot_id") for r in rs]}}))
    return {"po": (po["status"], [(i.get("received_qty"), i.get("received_rolls")) for i in po["items"]]), "selisih": len(po.get("receipt_variances") or []),
            "tugas": sorted((t["status"], t.get("qty_rolls"), (t.get("gl_posting") or {}).get("status"), "saga_lock" in t) for t in ts),
            "jejak": sorted(len(t.get("status_history") or []) for t in ts),
            "roll": sorted((r["status"], r["length_remaining"], bool(r.get("lot_id"))) for r in rs), "nomor_unik": len({r["roll_no"] for r in rs}) == len(rs),
            "mutasi": mdb.inventory_movements.count_documents({"roll_id": {"$in": [r["id"] for r in rs]}, "movement_type": "inbound_receiving"}),
            "lot": sorted(round(sum((x.get("qty_by_status") or {}).values()), 2) if x.get("qty_by_status") else (x.get("total_qty") or 0) for x in lot),
            "je": sorted(j["total_debit"] for j in mdb.journal_entries.find({"source_id": {"$in": ids}})),
            "spk": mdb.inspections.count_documents({"task_id": {"$in": ids}}) + mdb.inspection_orders.count_documents({"task_id": {"$in": ids}}),
            "grn": (g.get("status"), "saga_lock" in g, [(x.get("posted") or {}).get("status") for x in g.get("lines") or []])}


def siap_langsung():
    po = buat_po()
    return {"po": po["id"], "t": pindai_terima(po, 100)}


def siap_grn():
    po = buat_po()
    i = kedatangan(po)
    return {"po": po["id"], "grn": i, "v": mdb.goods_receipts.find_one({"id": i})["version"]}


def catat():
    """Tiap titik dua kali: (a) pemasoknya langsung diganti orang lain, (b) petugasnya menekan "Catat kedatangan" lagi. Yang tersisa dibatalkan lewat
    pintunya, lalu pemasoknya diganti: harus berhasil. Menekan lagi melahirkan draf kedua, sama dengan menekan dua kali tanpa mati: drafnya kosong,
    tampil di daftar, dan dibatalkan petugasnya."""
    lain = mdb.suppliers.find_one({"name": {"$ne": PEMASOK}, "status": {"$in": ["active", None]}, "vendor_kind": {"$ne": "non_produk"}, "entity_id": {"$in": ["ent_ksc", "all"]}})["id"]
    asal = mdb.suppliers.find_one({"name": PEMASOK})["id"]

    def terbuka(po):
        return list(mdb.goods_receipts.find({"source.po_ids": po, "status": {"$nin": ["cancelled", "rejected", "closed"]}}, {"_id": 0}))

    def ganti(po):
        return sehat()("POST", f"/purchase-orders/{po}/amend", {"reason": "uji titik mati", "expected_version": mdb.purchase_orders.find_one({"id": po}).get("version", 1), "supplier_id": lain})

    def minta(po):
        return "POST", "/goods-receipts", {"partner_type": "supplier", "partner_id": asal, "po_ids": [po]}
    _, r, log = bunuh(0, *minta(buat_po()["id"]))
    wajib(r, "catat kedatangan")
    print(f"== catat kedatangan: {len(log)} tulisan {log}", flush=True)
    buruk = 0
    for k in ks or range(1, len(log) + 1):
        for ulang in (False, True):
            t0, po = kini(), buat_po()["id"]
            mati, _, lg = bunuh(k, *minta(po), key=f"catat-{po}")
            mundurkan(t0, {x.split(".")[0] for x in lg} | {"purchase_orders", "goods_receipts"})
            nyalakan_lagi()
            sisa, tekan = terbuka(po), None
            if ulang:
                tekan = sehat()(*minta(po), key=f"catat-{po}")
                if tekan[0] == 409:
                    tekan = sehat()(*minta(po), key=f"catat-{po}")
            buka = terbuka(po)
            daftar = wajib(sehat()("GET", "/goods-receipts"), "daftar")
            daftar = {g["id"] for g in (daftar["items"] if isinstance(daftar, dict) else daftar)}
            tertahan = ganti(po)
            batal = [sehat()("POST", f"/goods-receipts/{g['id']}/cancel", {"expected_version": g["version"], "reason": "uji titik mati"})[0] for g in terbuka(po)]
            sesudah = tertahan if tertahan[0] == 200 else ganti(po)
            dok = mdb.purchase_orders.find_one({"id": po})
            ok = (mati and len(sisa) <= 1 and (not ulang or (tekan[0] == 200 and len(buka) == 1 + len(sisa))) and {g["id"] for g in buka} <= daftar
                  and (tertahan[0] == 200) == (not buka) and (not buka or any(g["number"] in str(tertahan[1]) for g in buka))
                  and set(batal) <= {200} and sesudah[0] == 200 and dok["supplier_id"] == lain and "saga_lock" not in dok)
            buruk += not ok
            print(f"{'OK ' if ok else 'BURUK'} k={k} {log[k - 1]:34} {'ditekan lagi ' + str(tekan[0]) if ulang else 'pemasok diganti'}: tersisa {len(sisa)}, terbuka {len(buka)}, ganti {tertahan[0]}, "
                  f"batal {batal}, ganti lagi {sesudah[0]}" + ("" if ok else f" {str(tekan)[:200]} {str(tertahan[1])[:200]} {str(sesudah[1])[:200]}"), flush=True)
    print(f"== catat kedatangan: {'LULUS' if not buruk else str(buruk) + ' BURUK'}", flush=True)
    return buruk


if sys.argv[1] == "catat":
    b = catat()
elif sys.argv[1] == "langsung":
    b = tiap_titik("terima langsung", siap_langsung, lambda c: ("POST", f"/inbound/tasks/{c['t']}/complete", {"dye_lot": "UM", "grade": "A"}, {}), lihat, ks)
elif sys.argv[1] == "rinci":
    R = [{"length": 60.0, "dye_lot": "D1", "grade": "A"}, {"length": 40.0, "dye_lot": "D2", "grade": "B"}]
    b = tiap_titik("terima dua roll", siap_langsung, lambda c: ("POST", f"/inbound/tasks/{c['t']}/complete", {"rolls": R}, {}), lihat, ks)
else:
    b = tiap_titik("tutup kedatangan", siap_grn, lambda c: ("POST", f"/goods-receipts/{c['grn']}/close", {"expected_version": c["v"]}, {}), lihat, ks)
sys.exit(bool(b))
