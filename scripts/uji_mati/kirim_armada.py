"""Titik mati surat jalan per armada (G4-A): satu pesanan, dua kiriman di satu perjalanan. Server mati di tengah penerbitan
atau pembatalan; sesudah menyala lagi satu klik ulang menuntaskannya tanpa nomor, mutasi, atau jurnal ganda.

    kirim_armada.py [terbit|batal]
"""
import sys

from alur import *  # noqa: F403
from mati import tiap_titik

APA = sys.argv[1] if sys.argv[1:] and sys.argv[1] in ("terbit", "batal") else "terbit"
LOG = {"u": "wh.admin"}


def siap():
    a, b = roll_bebas(1), roll_bebas(1)
    while a[0]["product_id"] == b[0]["product_id"]:
        b = roll_bebas(1)
    isi = badan_so(a)
    isi["items"] += badan_so(b)["items"]
    isi["rencana_kirim"] = [{"cara": "kirim", "address_id": isi["shipping_address_id"], "tanggal": hari(2 + i),
                             "baris": [{"line_id": x["product_id"], "qty": x["quantity"]}]} for i, x in enumerate(isi["items"])]
    so = wajib(post("/sales-orders", isi), "SO")
    konfirmasi(so["id"])
    ambil(so["id"])
    lewati_cek_muat(so["id"])
    r = wajib(get(f"/sales-orders/{so['id']}/rencana-kirim"), "rencana")["rencana"]
    p = wajib(post("/logistics/perjalanan", {"mode": "own_fleet", "tanggal": hari(2), "alasan": "satu truk saja", "muatan": [
        {"order_id": so["id"], "rencana_id": x["id"], "versi": x["versi"]} for x in r]}, **LOG), "perjalanan")
    c = {"so": so["id"], "pjl": p["id"], "rolls": [a[0]["id"], b[0]["id"]]}
    if APA == "batal":
        wajib(post(f"/logistics/perjalanan/{p['id']}/surat-jalan", {}, **LOG), "terbit")
        c["sj"] = mdb.shipments.find_one({"order_id": so["id"]}, sort=[("created_at", 1)])["id"]
    return c


def lihat(c):
    semua = list(mdb.shipments.find({"order_id": c["so"]}))
    hidup = [s for s in semua if s.get("status") not in ("cancelled", "void")]
    je = list(mdb.journal_entries.find({"source_id": {"$in": [s["id"] for s in semua]}, "status": {"$ne": "void"}}))
    saldo = {}
    for j in je:
        for x in j["lines"]:
            saldo[x["account_code"]] = round(saldo.get(x["account_code"], 0) + (x.get("debit") or 0) - (x.get("credit") or 0), 2)
    gerak = [m for m in mdb.inventory_movements.find({"source_document": c["so"], "movement_type": {"$in": ["outbound_ship", "outbound_ship_cancelled"]}})]
    keluar = sum(abs(m["quantity"]) * (1 if m["movement_type"] == "outbound_ship" else -1) for m in gerak)
    tugas_ = list(mdb.wms_tasks.find({"order_id": c["so"], "flow_type": "outbound"}))
    return {"so": mdb.sales_orders.find_one({"id": c["so"]})["status"], "sj": len({s["shipment_no"] for s in hidup}), "baris": len(hidup),
            "sj_batal": len(semua) - len(hidup), "gl": sorted(str(s.get("gl_status")) for s in hidup),
            "roll": sorted(mdb.inventory_rolls.find_one({"id": r})["status"] for r in c["rolls"]),
            "tugas": sorted(t["status"] for t in tugas_), "kunci": any("saga_lock" in t for t in tugas_),
            "keluar_pas": round(keluar - sum(s["qty"] for s in hidup), 2), "je": sorted(j["source_type"] for j in je),
            "pengiriman": sorted(d["status"] for d in mdb.logistics_deliveries.find({"perjalanan_id": c["pjl"]})),
            "sj_di_pengiriman": sorted(len(d.get("shipment_ids") or []) for d in mdb.logistics_deliveries.find({"perjalanan_id": c["pjl"]})),
            "seimbang": abs(sum(saldo.values())) < 0.01}


def pintu(c):
    return (("POST", f"/logistics/perjalanan/{c['pjl']}/surat-jalan", {}, LOG) if APA == "terbit"
            else ("POST", f"/logistics/surat-jalan/{c['sj']}/batal", {"alasan": "Salah muat barang"}, LOG))


def satu_sj_utuh(k):
    """Terbit: surat jalan pertama sudah tuntas, yang kedua belum dimulai. Klik ulang meneruskan yang kedua."""
    return APA == "terbit" and k["sj"] == 1 and k["gl"] == ["posted"] and not k["kunci"] and k["keluar_pas"] == 0 and k["seimbang"] \
        and k["sj_di_pengiriman"] == [1]


sys.exit(bool(tiap_titik(f"armada_{APA}", siap, pintu, lihat, bertahap=satu_sj_utuh)))
