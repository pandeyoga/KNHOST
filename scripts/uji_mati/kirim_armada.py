"""Titik mati surat jalan yang tidak jadi sampai (G4-A, ALUR-KIRIM): server mati di tengah, sesudah menyala lagi satu klik ulang menuntaskannya
tanpa nomor, mutasi, atau jurnal ganda.
`batal`: truknya membawa dua kiriman satu pesanan dan keduanya gagal; surat jalan salah satunya dibatalkan, barangnya kembali ke gudang. Yang lain utuh.
`ulang`: surat jalan yang gagal kirim berangkat lagi dengan kendaraan lain. Server mati di tengah keberangkatan; uang dan stok tidak
bergerak, dan menekan Berangkat sekali lagi menuntaskannya dengan satu pengiriman baru.
Keberangkatan pertamanya sendiri, dari satu sampai beberapa pesanan: `kirim_transit.py berangkat`.

    kirim_armada.py [batal|ulang] [titik pertama]
"""
import sys

from alur import *  # noqa: F403
from mati import tiap_titik

APA = sys.argv[1] if sys.argv[1:] and sys.argv[1] in ("batal", "ulang") else "batal"
DARI = int(sys.argv[2]) if sys.argv[2:] else 1       # ekornya saja: tulisan ke-DARI sampai habis


def ekspedisi(resi):
    eks = mdb.ekspedisi.find_one({"aktif": {"$ne": False}}) or wajib(post("/logistics/ekspedisi", {"nama": "Ekspedisi Uji Mati"}, **LOG), "ekspedisi")
    return {"mode": "expedition", "ekspedisi_id": eks["id"], "tracking_no": resi, "vehicle_plate": "", "driver_name": "", "alasan": "lewat ekspedisi"}


def gagal_kirim(rolls):
    """Pesanan ini diserahkan ke kurir (tiap barang satu kiriman), lalu semua kirimannya gagal. → (pesanan, pengiriman)."""
    isi = badan_so(rolls[0])
    for x in rolls[1:]:
        isi["items"] += badan_so(x)["items"]
    if len(rolls) > 1:
        isi["rencana_kirim"] = [{"cara": "kirim", "address_id": isi["shipping_address_id"], "tanggal": hari(2 + i),
                                 "baris": [{"line_id": x["product_id"], "qty": x["quantity"]}]} for i, x in enumerate(isi["items"])]
    so = wajib(post("/sales-orders", isi), "SO")["id"]
    wajib(konfirmasi(so), "konfirmasi")
    ambil(so)
    ke_tempat_muat(so)
    p = izinkan(buat_pengiriman(siap_dimuat(so), **ekspedisi("RESI-1")))
    if len(p["muatan"]) != len(rolls):
        raise RuntimeError(("muatan", len(p["muatan"])))
    wajib(berangkatkan(p), "berangkat")
    for d in list(mdb.logistics_deliveries.find({"perjalanan_id": p["id"]})):
        wajib(post(f"/logistics/deliveries/{d['id']}/transition", {"to": "failed", "reason": "Toko tutup"}, **LOG), "gagal")
    return so, p["id"]


def siap():
    if APA == "ulang":
        a = roll_bebas(1)
        so, satu = gagal_kirim([a])
        r = wajib(get(f"/sales-orders/{so}/rencana-kirim"), "rencana")["rencana"][0]
        # yang gagal dibawa lagi menurut surat jalannya: tidak ada roll yang dipilih
        p = wajib(post("/logistics/perjalanan", {**ekspedisi("RESI-2"), "tanggal": hari(3), "muatan": [{"order_id": so, "rencana_id": r["id"], "versi": r["versi"]}]}, **LOG), "perjalanan")
        return {"so": so, "satu": satu, "pjl": p["id"], "rolls": [a[0]["id"]]}
    a, b = roll_bebas(1), roll_bebas(1)
    while a[0]["product_id"] == b[0]["product_id"] or a[0]["warehouse_id"] != b[0]["warehouse_id"]:
        a, b = roll_bebas(1), roll_bebas(1)
    so, p = gagal_kirim([a, b])
    return {"so": so, "pjl": p, "rolls": [a[0]["id"], b[0]["id"]], "sj": mdb.shipments.find_one({"order_id": so}, sort=[("created_at", 1), ("shipment_no", 1)])["id"]}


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
    tugas_ = list(mdb.wms_tasks.find({"order_id": c["so"], "flow_type": "outbound", "status": {"$ne": "cancelled"}}))      # yang batal = sisa pindah tugas ke Transit, bila gudangnya lewat sana
    truk = {}
    if APA == "ulang":
        lama = mdb.logistics_deliveries.find_one({"perjalanan_id": c["satu"]})
        truk = {"lama": (lama["status"], bool(lama.get("digantikan"))), "perjalanan": [mdb.perjalanan_kirim.find_one({"id": x})["status"] for x in (c["satu"], c["pjl"])],
                "sj_ikut_baru": all(s.get("perjalanan_id") == c["pjl"] and s.get("logistics_status") == "in_transit" for s in hidup)}
    return {**truk, "so": mdb.sales_orders.find_one({"id": c["so"]})["status"], "sj": len({s["shipment_no"] for s in hidup}), "baris": len(hidup),
            "sj_batal": len(semua) - len(hidup), "gl": sorted(str(s.get("gl_status")) for s in hidup),
            "roll": sorted(mdb.inventory_rolls.find_one({"id": r})["status"] for r in c["rolls"]),
            "tugas": sorted(t["status"] for t in tugas_), "kunci": any("saga_lock" in t for t in tugas_),
            "keluar_pas": round(keluar - sum(s["qty"] for s in hidup), 2), "je": sorted(j["source_type"] for j in je),
            "pengiriman": sorted(d["status"] for d in mdb.logistics_deliveries.find({"perjalanan_id": c["pjl"]})),
            "sj_di_pengiriman": sorted(len(d.get("shipment_ids") or []) for d in mdb.logistics_deliveries.find({"perjalanan_id": c["pjl"]})),
            "gudang_asal": bool((mdb.perjalanan_kirim.find_one({"id": c["pjl"]}) or {}).get("warehouse_id")),
            "seimbang": abs(sum(saldo.values())) < 0.01}


def pintu(c):
    if APA == "ulang":
        return "POST", f"/logistics/perjalanan/{c['pjl']}/berangkat", {"tahap": "berangkat"}, LOG
    return "POST", f"/logistics/surat-jalan/{c['sj']}/batal", {"alasan": "Salah muat barang"}, LOG


def pindah_separuh(k):
    """Ulang: pemindahannya belum selesai, tetapi surat jalan, stok, dan jurnalnya tetap satu dan utuh."""
    return APA == "ulang" and k["sj"] == 1 and k["sj_batal"] == 0 and k["gl"] == ["posted"] and k["keluar_pas"] == 0 and k["seimbang"] and len(k["pengiriman"]) <= 1 \
        and k["lama"][0] == "failed"


sys.exit(bool(tiap_titik(f"armada_{APA}", siap, pintu, lihat, ks=range(DARI, 1000), bertahap=pindah_separuh)))
