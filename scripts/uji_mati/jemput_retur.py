"""Titik mati perjalanan barang retur (G4-B): server mati di tengah sopir mencatat barangnya dibawa, returnya ditolak selagi terjadwal
atau di truk, atau barangnya diserahkan lagi ke pelanggan.

    jemput_retur.py dibawa|gagal|tolak_jadwal|tolak_truk|kembali [k,k,…]

Utuh = perjalanan, retur, pemegang tiap roll, dan kendaraannya menceritakan hal yang sama; surat jalan kembali tepat satu; kabar sopir
dan sales tepat satu.
"""
import base64
import sys
import uuid

from alur import *  # noqa: F403
from mati import kini, tiap_titik

APA, ks = sys.argv[1], [int(x) for x in sys.argv[2].split(",")] if sys.argv[2:] else None
FOTO = {"file": ("f.png", base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="), "image/png")}
SOPIR = {"u": "driver.mati"}
CONTOH = mdb.sales_returns.find_one({"flow": "qc2", "journey_events": {"$exists": False}, "goods_counts.at_customer": 2, "entity_id": "ent_ksc"}, {"_id": 0})
GUDANG = mdb.warehouses.find_one({"id": "wh_e2cf8776d854"}, {"_id": 0})
SOPIR_ID = "user_driver_mati"      # sopir sendiri supaya tidak bentrok dengan perjalanan di data uji
if not mdb.users.find_one({"id": SOPIR_ID}):
    mdb.users.insert_one({**mdb.users.find_one({"email": "driver@kainnusantara.id"}, {"_id": 0}), "id": SOPIR_ID, "email": "driver.mati@kainnusantara.id",
                          "name": "Sopir Uji Mati"})


def siap():
    """Retur dua tahap dua roll yang sudah disetujui, dijadwalkan dijemput truk sendiri yang sudah berangkat."""
    mdb.perjalanan_kirim.update_many({"driver_user_id": SOPIR_ID, "status": "berangkat"}, {"$set": {"status": "selesai"}})      # sisa percobaan yang rusak
    u = uuid.uuid4().hex[:10]
    rid, veh = "sr_mati_" + u, "veh_mati_" + u
    mdb.sales_returns.insert_one({**CONTOH, "id": rid, "number": f"RJ-MATI-{u[-6:]}", "status": "approved", "return_plan": {"cara": "dijemput", "date": hari(1)},
                                  "refs": [], "created_at": kini(), "updated_at": kini()})
    mdb.fleet_vehicles.insert_one({"id": veh, "entity_id": "ent_ksc", "plate": f"B {u[:6].upper()}", "type": "truck", "name": "Truk uji mati", "status": "available",
                                   "created_at": kini()})
    p = wajib(post("/logistics/perjalanan", {"mode": "own_fleet", "vehicle_id": veh, "driver_user_id": SOPIR_ID, "tanggal": hari(1), "alasan": "uji titik mati",
                                              "warehouse_id": GUDANG["id"], "muatan": [], "jemput": [rid]}), "perjalanan")
    c = {"id": rid, "p": p["id"], "veh": veh}
    wajib(post(f"/logistics/perjalanan/{p['id']}/berangkat", {}, **SOPIR), "berangkat")
    if APA in ("tolak_truk", "kembali"):
        wajib(call("POST", f"/logistics/perjalanan/{p['id']}/jemput/{rid}", {"hasil": "dibawa"}, berkas=FOTO, **SOPIR), "dibawa")
    if APA == "kembali":
        wajib(post(f"/sales-returns/{rid}/reject", {"notes": "barang tidak jadi diretur"}), "ditolak")
    return c


def pintu(c):
    url = f"/logistics/perjalanan/{c['p']}/jemput/{c['id']}"
    if APA.startswith("tolak"):
        return "POST", f"/sales-returns/{c['id']}/reject", {"notes": "barang tidak jadi diretur"}, {"u": "admin"}
    if APA == "kembali":
        return "POST", url + "/kembalikan", {"catatan": "diterima pemilik toko"}, {**SOPIR, "berkas": FOTO}
    return "POST", url, {"hasil": APA, "catatan": "Toko tutup" if APA == "gagal" else ""}, {**SOPIR, "berkas": FOTO}


def lihat(c):
    r, p = mdb.sales_returns.find_one({"id": c["id"]}), mdb.perjalanan_kirim.find_one({"id": c["p"]})
    titik = next((j for j in p["jemput"] if j["return_id"] == c["id"]), {})
    kabar = mdb.notifications.aggregate([{"$match": {"type": "posisi_retur", "ref": {"$regex": "^" + c["id"]}}}, {"$group": {"_id": "$ref", "n": {"$sum": 1}}}])
    dobel = [x["_id"] for x in kabar if x["n"] > 1]
    judul = {n["title"].replace(r["number"], "#") for n in mdb.notifications.find({"type": "posisi_retur", "ref": {"$regex": "^" + c["id"]}})}
    return {"retur": r["status"], "jemput": (r.get("jemput") or {}).get("status"), "titik": titik.get("status"), "perjalanan": p["status"], "tahap": r.get("goods_stage"),
            "kejadian": [(e["stage"], len(e["roll_ids"])) for e in r.get("journey_events") or []], "pemegang": sorted((x or {}).get("stage", "") for x in (r.get("roll_locations") or {}).values()),
            "kembali": bool(titik.get("dikembalikan_pada")), "kendaraan": mdb.fleet_vehicles.find_one({"id": c["veh"]})["status"], "sj": mdb.shipments.count_documents({"return_id": c["id"]}),
            "acara": sorted(t["aksi"] for t in p.get("timeline") or []), "kabar": sorted(judul), "kabar_dobel": dobel,
            "terhenti": mdb.niat_transaksi.count_documents({"doc_id": c["id"], "gl_status": {"$in": ["pending", "failed"]}}) if "niat_transaksi" in mdb.list_collection_names() else 0}


sys.exit(bool(tiap_titik(f"jemput_retur_{APA}", siap, pintu, lihat, ks)))
