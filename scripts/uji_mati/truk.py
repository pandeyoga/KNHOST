"""PP-03 — satu truk, satu daftar roll, satu surat jalan, di MongoDB asli dengan DUA server (dua proses) sekaligus.

    python truk.py bersamaan        satu pesanan, tiga truk: dua orang memuat bersamaan (juga roll yang sama ke dua truk), tiga truk
                                    diterbitkan bersamaan dan diklik dua kali, roll ditambah tepat saat surat jalannya terbit
    python truk.py seribu [jumlah]  pesanan 1.000 roll dalam tiga truk: isi surat jalan = isi truk, dan lama tiap langkahnya
    python truk.py pindah           pindah gudang yang hanya sebagian dimuat, dimatikan di tiap titik tulis

Server mati di antara surat jalan dan stok: `kirim_armada.py truk`. DB wajib berawalan `uji_`.
"""
import collections
import random
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

from alur import *  # noqa: F403
from mati import Server, tiap_titik, tok

from services.roll_service import SHIPPABLE_STATUSES as SIAP  # noqa: E402

APA = sys.argv[1] if len(sys.argv) > 1 else "bersamaan"
acak = random.Random(31)
BURUK = []


def cek(benar, apa, rinci=""):
    print(("OK    " if benar else "BURUK ") + apa + ("" if benar else f"  → {pendek(rinci, 600)}"), flush=True)
    if not benar:
        BURUK.append(apa)


def muat(srv, so, gudang, pjl, tambah, u="warehouse", **kw):
    return srv("POST", f"/outbound/so/{so}/loading-check/rolls", {"warehouse_id": gudang, "perjalanan_id": pjl, "tambah": tambah, "cara": "pindai", **kw}, u=u)


def daftar(pjl):
    """Roll di daftar truk ini sekarang."""
    p = mdb.perjalanan_kirim.find_one({"id": pjl})
    return [x["roll_id"] for m in p["muatan"] for isi in (m.get("roll") or {}).values() for x in isi]


def di_sj(pjl):
    return [x["roll_id"] for s in mdb.shipments.find({"perjalanan_id": pjl, "status": {"$ne": "cancelled"}}) for x in s["rolls"]]


def tiga_truk(rolls):
    """Pesanan satu barang dibagi rata ke tiga truk menurut jumlahnya. → (pesanan, gudang, id truk, isi yang direncanakan tiap truk)."""
    isi = badan_so(rolls)
    so = wajib(post("/sales-orders", isi), "SO")
    wajib(konfirmasi(so["id"]), "konfirmasi")
    bagian = [rolls[i::3] for i in range(3)]
    pid, gudang = rolls[0]["product_id"], rolls[0]["warehouse_id"]
    pjl = [susun_truk(so["id"], baris=[{"line_id": pid, "qty": round(sum(r["length_remaining"] for r in b), 2)}]) for b in bagian]
    return so["id"], gudang, pjl, bagian


def bersamaan():
    for putaran in range(3):
        rolls = roll_bebas(12)
        so, gudang, pjl, bagian = tiga_truk(rolls)
        ambil(so)
        srv = [Server(), Server()]
        for u in ("warehouse", "wh.admin", "manager"):
            tok(u)
        # 1 · dua orang memindai roll yang sama ke truk yang berbeda pada saat yang sama
        rebutan = [r["id"] for r in rolls]
        with ThreadPoolExecutor(12) as ex:
            kerja = [ex.submit(muat, srv[i % 2], so, gudang, pjl[(j + i) % 2], [rid], "warehouse" if i % 2 else "wh.admin") for j, rid in enumerate(rebutan[:6]) for i in range(2)]
            jawab = [k.result() for k in kerja]
        semua = [x for p in pjl for x in daftar(p)]
        cek(len(semua) == len(set(semua)) == 6 and all(j[0] == 200 for j in jawab), f"[{putaran}] roll yang direbut dua truk hanya ada di satu truk", (len(semua), [j[0] for j in jawab]))
        cek(sum(len(j[1]["ditambah"]) for j in jawab) == 6, f"[{putaran}] yang kalah diberi tahu rollnya sudah di truk mana", [j[1].get("ditolak") for j in jawab])
        # 2 · mulai dari nol, dua orang mengisi truk yang sama bersamaan
        for p in pjl:
            wajib(post(f"/outbound/so/{so}/loading-check/rolls", {"warehouse_id": gudang, "perjalanan_id": p, "kosongkan": True}), "kosongkan")
        with ThreadPoolExecutor(12) as ex:
            kerja = [ex.submit(muat, srv[i % 2], so, gudang, pjl[t], [r["id"]], "warehouse" if i % 2 else "wh.admin") for t, b in enumerate(bagian) for i, r in enumerate(b)]
            gagal = [k.result() for k in kerja if k.result()[0] != 200 or k.result()[1]["ditolak"]]
        cek(not gagal and all(sorted(daftar(p)) == sorted(r["id"] for r in b) for p, b in zip(pjl, bagian)), f"[{putaran}] dua orang mengisi tiga truk bersamaan: tidak ada pindaian yang hilang", gagal)
        for p, b in zip(pjl, bagian):
            wajib(post(f"/outbound/so/{so}/loading-check/override", {"reason": "uji dua orang tanpa tag RFID dicek manual", "warehouse_id": gudang, "perjalanan_id": p,
                                                                        "roll_ids": [r["id"] for r in b]}, u="manager"), "izin")
        # 3 · dua cek muat ditekan bersamaan untuk truk ketiga = satu sesi
        with ThreadPoolExecutor(4) as ex:
            sesi = [k.result() for k in [ex.submit(srv[i % 2], "POST", f"/outbound/so/{so}/loading-check/start", None, "wh.admin", params={"warehouse_id": gudang, "perjalanan_id": pjl[2]}) for i in range(4)]]
        cek(len({s[1].get("id") for s in sesi}) == 1 and mdb.rfid_verify_sessions.count_documents({"order_id": so, "kind": "loading_check", "status": "open"}) == 1,
            f"[{putaran}] cek muat yang ditekan bersamaan = satu sesi", [s[0] for s in sesi])
        wajib(post(f"/outbound/loading-check/{sesi[0][1]['id']}/cancel", {"reason": "uji selesai"}, u="wh.admin"), "batal cek")
        # 4 · truk pertama dan kedua diterbitkan bersamaan, masing-masing diklik dua kali dari dua server; truk ketiga (besok) tidak
        #     ditekan. Pada saat yang sama orang lain mencoba memindahkan satu roll truk pertama.
        badan = {p: {"roll_ids": [r["id"] for r in b]} for p, b in zip(pjl, bagian)}

        def terbitkan(i, p):
            return srv[i % 2]("POST", f"/outbound/so/{so}/dispatch-batch", badan[p], u="warehouse" if i % 2 else "wh.admin", params={"warehouse_id": gudang, "perjalanan_id": p})
        with ThreadPoolExecutor(8) as ex:
            kerja = [ex.submit(terbitkan, i, p) for p in pjl[:2] for i in range(2)]
            ganggu = ex.submit(muat, srv[1], so, gudang, pjl[0], [], "wh.admin", lepas=[bagian[0][0]["id"]])
            jawab = [k.result() for k in kerja]
            g = ganggu.result()
        berhasil = [p for p in pjl[:2] if di_sj(p)]
        for p, b in zip(pjl[:2], bagian[:2]):
            if p in berhasil:
                cek(sorted(di_sj(p)) == sorted(daftar(p)) == sorted(r["id"] for r in b), f"[{putaran}] isi surat jalan = isi truk", (di_sj(p), daftar(p)))
        cek(pjl[1] in berhasil and (pjl[0] in berhasil or g[0] == 200), f"[{putaran}] truk yang isinya tidak diganggu pasti terbit", ([j[0] for j in jawab], g))
        for p in berhasil:
            cek(len({s["shipment_no"] for s in mdb.shipments.find({"perjalanan_id": p})}) == 1 and mdb.logistics_deliveries.count_documents({"perjalanan_id": p}) == 1,
                f"[{putaran}] klik dua kali dari dua server = satu surat jalan, satu pengiriman")
        if pjl[0] not in berhasil:      # roll itu dilepas lebih dulu: penekan tombol diminta memeriksa lagi, tidak ada yang keluar
            cek(all(j[0] == 409 for j, p in zip(jawab, [pjl[0], pjl[0], pjl[1], pjl[1]]) if p == pjl[0]), f"[{putaran}] isi truk berubah saat ditekan → diminta diperiksa lagi", jawab)
        besok = collections.Counter(mdb.inventory_rolls.find_one({"id": r["id"]})["status"] for r in bagian[2])
        cek(not di_sj(pjl[2]) and not set(besok) - set(SIAP), f"[{putaran}] truk besok tidak ikut terbit", dict(besok))
        keluar = {r["id"] for r in mdb.inventory_rolls.find({"id": {"$in": rebutan}, "status": "in_transit_sales"})}
        cek(keluar == {x for p in pjl for x in di_sj(p)}, f"[{putaran}] stok yang keluar = roll di surat jalan", len(keluar))
        gerak = sum(abs(m["quantity"]) for m in mdb.inventory_movements.find({"source_document": so, "movement_type": "outbound_ship"}))
        cek(abs(gerak - sum(s["qty"] for s in mdb.shipments.find({"order_id": so}))) < 0.02, f"[{putaran}] jumlah mutasi keluar = jumlah surat jalan", gerak)
        for s in srv:
            s.tutup()


def seribu(n):
    """FIXTURE: `n` roll satu barang di satu gudang; sisanya lewat API."""
    contoh = roll_bebas(1)[0]
    lahir, baru = uuid.uuid4().hex[:6], []
    asal = {k: v for k, v in contoh.items() if k not in ("_id", "rfid_tag_id", "epc")}
    for i in range(n):
        p = round(40 + acak.random() * 20, 2)
        baru.append({**asal, "id": f"roll_{lahir}_{i}", "roll_no": f"RL-U{lahir}-{i:04d}", "length_remaining": p, "length_initial": p, "length": p, "status": "available", "reserved_ref": None})
    mdb.inventory_rolls.insert_many([dict(x) for x in baru])
    t0 = time.time()

    def langkah(nama, batas):
        nonlocal t0
        lama, t0 = time.time() - t0, time.time()
        cek(lama < batas, f"{nama}: {lama:.1f} detik (batas {batas})")
    so, gudang, pjl, bagian = tiga_truk(baru)
    langkah(f"pesanan {n} roll, tiga truk", 180)
    t = tugas(so)[0]
    post(f"/outbound/tasks/{t['id']}/release", {})
    for r in baru:
        x = call("POST", f"/outbound/tasks/{t['id']}/scan-pick", {}, params={"roll_id": r["id"]})
        if x[0] != 200:
            raise SystemExit(pendek(x))
    langkah("semua roll dipindai satu per satu", 1500)
    for p, b in zip(pjl, bagian):
        x = wajib(muat(sehat(), so, gudang, p, [r["id"] for r in b], kosongkan=True), "muat")
        cek(len(x["ditambah"]) == len(b), "roll truk ini tercatat", x["ditolak"][:3])
    langkah("tiga daftar roll", 60)
    for p, b in zip(pjl, bagian):
        wajib(post(f"/outbound/so/{so}/loading-check/override", {"reason": "uji seribu roll tanpa tag RFID", "warehouse_id": gudang, "perjalanan_id": p, "roll_ids": [r["id"] for r in b]}, u="manager"), "izin")
    langkah("izin tiga truk", 60)
    for p, b in zip(pjl, bagian):
        h = wajib(call("POST", f"/outbound/so/{so}/dispatch-batch", {"roll_ids": [r["id"] for r in b]}, u="warehouse", params={"warehouse_id": gudang, "perjalanan_id": p}), "terbit")
        cek(sorted(di_sj(p)) == sorted(r["id"] for r in b) and h["lines"] == 1, f"surat jalan {h['shipment_no']} berisi {len(b)} roll yang dimuat")
        langkah("  surat jalan terbit", 60)
    cek(mdb.sales_orders.find_one({"id": so})["status"] == "shipped", "pesanannya terkirim semua")
    s = mdb.shipments.find_one({"perjalanan_id": pjl[0]})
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


{"bersamaan": bersamaan, "seribu": lambda: seribu(int(sys.argv[2]) if len(sys.argv) > 2 else 1000), "pindah": pindah}[APA]()
print("== truk", APA, "LULUS" if not BURUK else f"{len(BURUK)} BURUK", flush=True)
sys.exit(bool(BURUK))
