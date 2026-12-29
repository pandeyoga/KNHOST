"""PP-03 dan ALUR-KIRIM — muatan yang besar, dan pindah gudang yang hanya sebagian dimuat, di MongoDB asli.

    python truk.py seribu [jumlah]  pesanan 1.000 roll dari Gudang Woven: dipindai, dibawa ke Transit, tiba, dibagi tiga pengiriman, lalu berangkat.
                                    Isi surat jalan = isi truk, dan lama tiap langkahnya
    python truk.py pindah           pindah gudang yang hanya sebagian dimuat, dimatikan di tiap titik tulis

Kiriman yang mati di tengah, ditekan dua orang, dibatalkan orang lain, atau isinya berubah selagi berangkat: `kirim_transit.py`.
Surat jalan dibatalkan dan yang gagal dikirim ulang: `kirim_armada.py`. DB wajib berawalan `uji_`.
"""
import random
import sys
import time
import uuid

from alur import *  # noqa: F403
from mati import tiap_titik

APA = sys.argv[1] if len(sys.argv) > 1 else "seribu"
acak = random.Random(31)
BURUK = []


def cek(benar, apa, rinci=""):
    print(("OK    " if benar else "BURUK ") + apa + ("" if benar else f"  → {pendek(rinci, 600)}"), flush=True)
    if not benar:
        BURUK.append(apa)


def di_sj(pjl):
    return [x["roll_id"] for s in mdb.shipments.find({"perjalanan_id": pjl, "status": {"$ne": "cancelled"}}) for x in s["rolls"]]


def seribu(n):
    """FIXTURE: `n` roll satu barang di Gudang Woven; sisanya lewat API."""
    contoh = roll_bebas(1)[0]
    w = mdb.warehouses.find_one({"code": "RCM-WOVEN"})["id"]
    lahir, baru = uuid.uuid4().hex[:6], []
    asal = {k: v for k, v in contoh.items() if k not in ("_id", "rfid_tag_id", "epc", "bin_id", "bin_code")}
    for i in range(n):
        p = round(40 + acak.random() * 20, 2)
        baru.append({**asal, "id": f"roll_{lahir}_{i}", "roll_no": f"RL-U{lahir}-{i:04d}", "length_remaining": p, "length_initial": p, "length": p, "status": "available", "reserved_ref": None,
                     "warehouse_id": w})
    mdb.inventory_rolls.insert_many([dict(x) for x in baru])
    ids, bagian = {r["id"] for r in baru}, [baru[i::3] for i in range(3)]
    t0 = time.time()

    def langkah(nama, batas):
        nonlocal t0
        lama, t0 = time.time() - t0, time.time()
        cek(lama < batas, f"{nama}: {lama:.1f} detik (batas {batas})")
    so = wajib(post("/sales-orders", badan_so(baru)), "SO")["id"]
    wajib(konfirmasi(so), "konfirmasi")
    langkah(f"pesanan {n} roll", 180)
    alamat = f"/picking-list/{w}/{so}/-"
    for r in baru:
        wajib(post(f"{alamat}/pindai", {"kode": r["roll_no"]}), "pindai")
    langkah("semua roll dipindai satu per satu dari picking list", 1500)
    bawa = wajib(get(alamat), "picking list")["aksi"]["bawa"]["roll_ids"]
    cek(set(bawa) == ids, "semuanya boleh dibawa", len(bawa))
    b = wajib(post(f"{alamat}/bawa", {"roll_ids": bawa}), "bawa")["bawaan"]
    langkah("bawa ke Transit", 60)
    wajib(post(f"/bawaan/{b['id']}/tiba", {"jumlah": n}), "tiba")
    langkah("sudah tiba di Transit", 60)
    k, = siap_dimuat(so)
    cek({x["roll_id"] for x in k["rolls"]} == ids and k["lengkap"], "semuanya siap dimuat", len(k["rolls"]))
    langkah("daftar Siap dimuat", 20)
    pjl = []
    for isi in bagian:
        k, = siap_dimuat(so)      # nomor versinya berubah sesudah tiap pengiriman
        p = buat_pengiriman([{**k, "rolls": [{"roll_id": r["id"]} for r in isi]}])
        cek(p["muatan"][0]["surat"]["roll"] == len(isi) and not p["muatan"][0]["surat"]["berlaku"], f"surat jalan {p['muatan'][0]['surat']['nomor']} bernomor untuk {len(isi)} roll, belum berlaku", p["muatan"][0]["surat"])
        pjl.append(p)
        langkah("  buat pengiriman", 60)
    for p in pjl:
        izinkan(p)
    langkah("izin tiga truk", 60)
    for p, isi in zip(pjl, bagian):
        wajib(berangkatkan(p), "berangkat")
        sj = list(mdb.shipments.find({"perjalanan_id": p["id"]}))
        cek(sorted(di_sj(p["id"])) == sorted(r["id"] for r in isi) and [s["shipment_no"] for s in sj] == [p["muatan"][0]["surat"]["nomor"]], f"surat jalan {sj[0]['shipment_no']} berisi {len(isi)} roll yang dimuat")
        langkah("  berangkat", 60)
    cek(mdb.sales_orders.find_one({"id": so})["status"] == "shipped" and mdb.inventory_rolls.count_documents({"id": {"$in": list(ids)}, "status": "in_transit_sales"}) == n, "pesanannya terkirim semua")
    gerak = sum(abs(m["quantity"]) for m in mdb.inventory_movements.find({"source_document": so, "movement_type": "outbound_ship"}))
    cek(abs(gerak - sum(r["length_remaining"] for r in baru)) < 0.02, "jumlah mutasi keluar = jumlah surat jalan", gerak)
    s = mdb.shipments.find_one({"perjalanan_id": pjl[0]["id"]})
    x = call("GET", f"/pdf/render/shipment/{s['id']}", params={"format": "html"})
    cek(x[0] == 200 and all(r["roll_no"] in str(x[1]) for r in bagian[0]) and bagian[1][0]["roll_no"] not in str(x[1]), "daftar kemasan menyebut semua roll truk ini saja")
    langkah("cetak surat jalan", 60)


def pindah():
    def siap():
        rs = roll_bebas(3)
        tujuan = mdb.warehouses.find_one({"id": {"$ne": rs[0]["warehouse_id"]}, "sharing_mode": {"$ne": "dedicated"}, "is_active": {"$ne": False}, "active": {"$ne": False}})
        t = wajib(post("/transfers", {"source_warehouse_id": rs[0]["warehouse_id"], "dest_warehouse_id": tujuan["id"], "owner_entity_id": "ent_ksc",
                                      "items": [{"product_id": rs[0]["product_id"], "qty": 0, "roll_ids": [r["id"] for r in rs]}]}), "transfer")
        wajib(post(f"/transfers/{t['id']}/approve", {"approved_by": "uji"}, u="manager"), "setuju")
        for s in ("picking", "staging"):
            wajib(post(f"/transfers/{t['id']}/status", {"status": s}), s)
        wajib(post(f"/transfers/{t['id']}/muat", {"tambah": [r["id"] for r in rs[:2]], "cara": "pindai"}), "muat")
        return {"t": t["id"], "rolls": [r["id"] for r in rs], "pid": rs[0]["product_id"], "g": rs[0]["warehouse_id"]}

    def lihat(c):
        t = mdb.warehouse_transfers.find_one({"id": c["t"]})
        rs = [mdb.inventory_rolls.find_one({"id": r}) for r in c["rolls"]]
        b = mdb.inventory_balances.find_one({"product_id": c["pid"], "warehouse_id": c["g"], "owner_entity_id": "ent_ksc"}) or {}
        nyata = sum(r["length_remaining"] for r in mdb.inventory_rolls.find({"product_id": c["pid"], "warehouse_id": c["g"], "owner_entity_id": "ent_ksc", "status": "available"}))
        return {"status": t["status"], "roll": [r["status"] for r in rs], "lepas": [not (r.get("reserved_ref") or r.get("transfer_ref")) for r in rs], "di_dokumen": sum(len(i["rolls"]) for i in t["items"]),
                "tertinggal": len(t.get("tertinggal") or []), "kunci": "saga_lock" in t, "saldo_pas": abs((b.get("available_qty") or 0) - nyata) < 0.02,
                "mutasi": mdb.inventory_movements.count_documents({"source_document": f"transfer_{t['code']}"})}
    BURUK.extend(["pindah"] * tiap_titik("pindah_sebagian", siap, lambda c: ("POST", f"/transfers/{c['t']}/status", {"status": "dispatched", "roll_ids": c["rolls"][:2], "setuju_kurang": True}, {}), lihat))


{"seribu": lambda: seribu(int(sys.argv[2]) if len(sys.argv) > 2 else 1000), "pindah": pindah}[APA]()
print("== truk", APA, "LULUS" if not BURUK else f"{len(BURUK)} BURUK", flush=True)
sys.exit(bool(BURUK))
