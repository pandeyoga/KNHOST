"""PP-03 — satu truk, satu daftar roll, satu surat jalan, di MongoDB asli dengan DUA server (dua proses) sekaligus.

    python truk.py bersamaan        satu pesanan, tiga truk: dua orang memuat bersamaan (juga roll yang sama ke dua truk), tiga truk
                                    diterbitkan bersamaan dan diklik dua kali, roll ditambah tepat saat surat jalannya terbit
    python truk.py seribu [jumlah]  pesanan 1.000 roll dalam tiga truk: isi surat jalan = isi truk, dan lama tiap langkahnya
    python truk.py pindah           pindah gudang yang hanya sebagian dimuat, dimatikan di tiap titik tulis
    python truk.py pembatal [apa] [dari] [sampai]
                                    server mati di tiap titik tulis penerbitan surat jalan, lalu orang lain langsung membatalkan pesanan,
                                    membatalkan pindaian, menutup sisa, atau membatalkan truknya: stok, mutasi, jurnal, dan tagihan pas
    python truk.py berubah [apa] [mati|beku] [dari] [sampai]
                                    isi rollnya berubah tepat selagi tombol Kirim berjalan (opname, opname per roll, ditahan, turun mutu,
                                    koreksi panjang, dipotong), servernya mati atau hanya membeku: Lanjutkan dan batal tidak pernah buntu
    python truk.py ikut [bersamaan|mati|susulan] [dari] [sampai]
                                    truk dan sopir yang sama = satu perjalanan: dua orang menekan Kirim bersamaan, dan server mati di tiap
                                    titik tulis selagi pesanan kedua (atau sisa pesanan yang sama) ikut perjalanan yang sudah ada

Server mati di antara surat jalan dan stok: `kirim_armada.py truk`. DB wajib berawalan `uji_`.
"""
import collections
import random
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

from alur import *  # noqa: F403
from mati import Server, bekukan, bunuh, kini, tiap_titik, tok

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


# ── server mati saat terbit, lalu dibatalkan orang lain ────────────────────────────────────────────────────────────────
def siap_batal():
    """Barang A empat roll dan barang B satu roll. Truk membawa dua roll A dan B; satu roll A lagi sudah diambil, satu masih di rak."""
    a, b = roll_bebas(4), roll_bebas(1)
    while a[0]["product_id"] == b[0]["product_id"] or a[0]["warehouse_id"] != b[0]["warehouse_id"]:
        a, b = roll_bebas(4), roll_bebas(1)
    isi = badan_so(a)
    isi["items"] += badan_so(b)["items"]
    so = wajib(post("/sales-orders", isi), "SO")["id"]
    wajib(konfirmasi(so), "konfirmasi")
    per = {t["product_id"]: t for t in tugas(so)}
    for r in [*a[:3], *b]:
        post(f"/outbound/tasks/{per[r['product_id']]['id']}/release", {})
        wajib(call("POST", f"/outbound/tasks/{per[r['product_id']]['id']}/scan-pick", {}, params={"roll_id": r["roll_no"]}), "ambil")
    pj, gudang, naik = susun_truk(so), a[0]["warehouse_id"], [r["id"] for r in [*a[:2], *b]]
    wajib(muat(sehat(), so, gudang, pj, naik), "muat")
    wajib(post(f"/outbound/so/{so}/loading-check/override", {"reason": "uji pembatal tanpa tag RFID", "warehouse_id": gudang, "perjalanan_id": pj, "roll_ids": naik}, u="manager"), "izin")
    return {"so": so, "pj": pj, "g": gudang, "naik": naik, "a": a, "b": b, "tugas": per[a[0]["product_id"]]["id"], "pid": [a[0]["product_id"], b[0]["product_id"]]}


PEMBATAL = {
    "pesanan": lambda c: post(f"/sales-orders/{c['so']}/cancel", {"reason": "toko batal beli"}),
    "pindaian": lambda c: post(f"/outbound/tasks/{c['tugas']}/scan-pick/batal", {"roll_id": c["naik"][0], "alasan": "salah ambil roll"}, u="warehouse"),
    "sisa": lambda c: post(f"/sales-orders/{c['so']}/close-remaining", {"reason": "sisanya tidak jadi"}),
    "truk": lambda c: post(f"/logistics/perjalanan/{c['pj']}/batal", {"alasan": "truknya mogok di jalan"}, **LOG)}


def janggal(c):
    """Yang tidak pas antara surat jalan, stok, mutasi, jurnal, dan tagihannya; [] = semuanya pas."""
    so, out = mdb.sales_orders.find_one({"id": c["so"]}), []
    hidup = list(mdb.shipments.find({"order_id": c["so"], "status": {"$nin": ["cancelled", "void"]}}))
    di = sorted(x["roll_id"] for s in hidup for x in s["rolls"])
    keluar = sorted(r["id"] for r in mdb.inventory_rolls.find({"id": {"$in": [r["id"] for r in c["a"] + c["b"]]}, "status": "in_transit_sales"}))
    jumlah = round(sum(s["qty"] for s in hidup), 2)
    if di != keluar:
        out.append(f"roll keluar {len(keluar)}, di surat jalan {len(di)}")
    if di and di != sorted(c["naik"]):
        out.append("isi surat jalan bukan isi truknya")
    gerak = {i: sum(-m["quantity"] for m in mdb.inventory_movements.find({"source_document": c["so"], "roll_id": i, "movement_type": {"$in": ["outbound_ship", "outbound_ship_cancelled"]}})) for i in
             [r["id"] for r in c["a"] + c["b"]]}
    if abs(sum(gerak.values()) - jumlah) > 0.02 or {i for i, q in gerak.items() if q > 0.01} != set(di):
        out.append(f"mutasi {sum(gerak.values()):.2f}, surat jalan {jumlah}")
    if abs(sum(float(t.get("shipped_qty") or 0) for t in tugas(c["so"])) - jumlah) > 0.02:
        out.append("jumlah terkirim di tugas gudang")
    je = [j for j in mdb.journal_entries.find({"source_type": "shipment_revenue", "source_id": {"$in": [s["id"] for s in hidup]}, "status": {"$ne": "void"}, "reversed": {"$ne": True}})]
    if any(s.get("gl_status") != "posted" for s in hidup) or len(je) != len(hidup):
        out.append(f"jurnal {[s.get('gl_status') for s in hidup]} {len(je)}")
    piutang = round(sum((x.get("debit") or 0) for j in je for x in j["lines"]), 2)
    baris = [x for p in mdb.payment_plans.find({"doc_id": c["so"], "status": "active"}) for x in p["lines"] if x.get("source_type") == "shipment"]
    tagihan = round(sum(x["amount"] for x in baris), 2)
    if {x["source_id"] for x in baris} != {s["shipment_no"] for s in hidup} or abs(piutang - tagihan) > 1:
        out.append(f"piutang di jurnal {piutang}, tagihan {tagihan}")
    if so["status"] == "cancelled" and (hidup or mdb.inventory_rolls.count_documents({"reserved_ref.id": c["so"]})):
        out.append("pesanan batal masih memegang roll")
    for pid in c["pid"]:
        rs = list(mdb.inventory_rolls.find({"product_id": pid, "warehouse_id": c["g"], "owner_entity_id": "ent_ksc"}))
        b = mdb.inventory_balances.find_one({"product_id": pid, "warehouse_id": c["g"], "owner_entity_id": "ent_ksc"}) or {}
        bebas = sum(r["length_remaining"] - float(r.get("length_reserved") or 0) for r in rs if r["status"] == "available")      # sebagian panjangnya bisa dipesan orang lain
        if abs((b.get("available_qty") or 0) - bebas) > 0.05:
            out.append(f"saldo bebas {b.get('available_qty')} roll bebas {bebas:.2f}")
    if any("saga_lock" in t for t in tugas(c["so"])) or mdb.niat_transaksi.count_documents({"isi.order_id": c["so"], "gl_status": {"$in": ["pending", "failed"]}}):
        out.append("masih ada yang menggantung")
    return out


def pembatal(apa, dari, sampai):
    def pintu(c):
        return "POST", f"/outbound/so/{c['so']}/dispatch-batch", {"roll_ids": c["naik"]}, {"u": "warehouse", "params": {"warehouse_id": c["g"], "perjalanan_id": c["pj"]}}
    for k in range(dari, sampai + 1):
        c = siap_batal()
        m, p, b, kw = pintu(c)
        mati, _r, log = bunuh(k, m, p, b, **kw)
        if not mati:
            cek(not janggal(c), f"{apa}: tanpa mati, {len(log)} tulisan", janggal(c))
            break
        # kunci pesanan lepas sendiri 60 detik sesudah servernya mati; selain itu tidak ada yang dimajukan: pembatalnya datang seketika
        mdb.order_work_locks.delete_many({"_id": c["so"]})
        layar = wajib(get(f"/outbound/so/{c['so']}/loading-check", params={"warehouse_id": c["g"], "perjalanan_id": c["pj"]}), "layar")
        buntu = not layar["rolls"] and not layar.get("terhenti") and not layar["sj_terbit"]
        y = PEMBATAL[apa](c)
        satu = janggal(c)
        mdb.idempotency_keys.delete_many({"status": "in_progress"})
        z = post(p.removeprefix("/api"), b, **kw)
        dua = janggal(c)
        hidup = mdb.shipments.count_documents({"order_id": c["so"], "status": {"$ne": "cancelled"}})
        cek(not satu and not dua and not buntu and (hidup == 2 or y[0] == 200), f"{apa} k={k:2} mati di {log[-1]:46} → {apa} {y[0]} → Kirim lagi {z[0]}, {hidup} baris surat jalan",
            {"sesudah pembatal": satu, "sesudah kirim lagi": dua, "layar buntu": buntu, "pembatal": y[1] if y[0] != 200 else "", "kirim": z[1] if z[0] != 200 else ""})


# ── isi rollnya berubah selagi tombol Kirim berjalan ───────────────────────────────────────────────────────────────────
TRUK = {"mode": "own_fleet", "vehicle_plate": "D 1234 UJ", "driver_name": "Pak Uji"}


def barang_baru(*panjang, gudang=None):
    """Barang baru dengan roll sepanjang ini, bertag, di gudang Jakarta: opnamenya tidak menyentuh barang lain."""
    n = uuid.uuid4().hex[:8]
    p, w, lot = f"prd_ub_{n}", gudang or mdb.warehouses.find_one({"code": "WH-JKT"})["id"], f"KSC/LOT-UB-{n}"
    mdb.products.insert_one({"id": p, "sku": f"UB-{n}".upper(), "name": f"Kain Berubah {n}", "price": 50000.0, "base_unit": "meter", "status": "active", "lifecycle": "produksi", "category": "uji",
                             "harga_pokok": 4000, "fabric_type": "woven", "line_code": "printing"})
    rs = [{"id": f"roll_ub_{n}_{i}", "roll_no": f"RL-UB{n}-{i}".upper(), "product_id": p, "owner_entity_id": "ent_ksc", "ownership_type": "internal", "warehouse_id": w, "status": "available",
           "active_movement": None, "length_remaining": x, "length_initial": x, "unit": "meter", "lot": lot, "dye_lot": lot, "lot_id": lot, "grade": "A", "stage": "finished", "unit_cost": 4000,
           "base_unit_cost": 4000, "reserved_ref": None, "created_at": kini(), "updated_at": kini(), "fabric_type": "woven", "line_code": "printing", "rfid_tag_id": f"tag_ub_{n}_{i}"} for i, x in enumerate(panjang)]
    mdb.rfid_tags.insert_many([{"id": r["rfid_tag_id"], "epc": f"E2{uuid.uuid4().hex[:22]}".upper(), "status": "active", "roll_id": r["id"], "roll_no": r["roll_no"], "product_id": p,
                                "owner_entity_id": "ent_ksc", "created_at": kini()} for r in rs])
    mdb.inventory_rolls.insert_many([dict(r) for r in rs])
    mdb.inventory_balances.insert_one({"id": f"bal_ub_{n}", "product_id": p, "warehouse_id": w, "owner_entity_id": "ent_ksc", "available_qty": sum(panjang), "on_hand_qty": sum(panjang), "updated_at": kini()})
    return p, w, rs


def opname_menunggu(c, jumlah):
    """Opname barang A yang tinggal disetujui → persetujuannya."""
    s = wajib(post("/cycle-count/sessions", {"warehouse_id": c["g"], "name": "Opname selagi kirim"}), "sesi")["id"]
    it = wajib(post(f"/cycle-count/sessions/{s}/items", {"product_id": c["pid"][0], "owner_entity_id": "ent_ksc"}), "barang")
    wajib(call("PATCH", f"/cycle-count/sessions/{s}/items/{it['id']}", {"actual_qty": jumlah}), "hitung")
    wajib(post(f"/cycle-count/sessions/{s}/submit"), "kirim")
    return lambda: post(f"/cycle-count/sessions/{s}/approve", {}, u="manager")


def ukur_ulang(c, panjang):
    """Opname per roll: petugas mengukur roll pertama barang A `panjang` meter → persetujuannya. Hanya rak uji yang dihitung."""
    r = c["a"][0]
    s = wajib(post("/cycle-count/sessions", {"warehouse_id": c["g"], "name": "Ukur selagi kirim"}), "sesi")["id"]
    wajib(post(f"/cycle-count/sessions/{s}/roll-scope", {"node_id": c["zona"]}), "lingkup")
    for x in c["a"] + c["b"]:
        wajib(post(f"/cycle-count/sessions/{s}/roll-scans", {"code": x["roll_no"], "bin_id": c["rak"], "measured_qty": panjang if x is r else x["length_remaining"]}), "ukur")
    wajib(post(f"/cycle-count/sessions/{s}/submit"), "kirim")
    return lambda: post(f"/cycle-count/sessions/{s}/approve", {"reason": "hasil ukur sudah diperiksa"}, u="manager")


def koreksi(c):
    r = c["a"][0]
    return lambda: post(f"/inventory/rolls/{r['id']}/correct", {"reason": "salah ukur", "changes": {"qty": 41.0}, "expected": {"length_remaining": 50.0, "lot": r["lot"], "grade": "A", "bin_id": c["rak"] or None}})


def potong(c):
    x = mdb.inventory_rolls.find_one({"id": c["potong"]})["length_reservations"][0]
    return lambda: post(f"/inventory/rolls/{c['potong']}/reservations/{x['id']}/cut", {"actual_length": 20.0})


UBAHAN = {"opname": lambda c: opname_menunggu(c, 95.0), "opname_habis": lambda c: opname_menunggu(c, 50.0), "ukur_pendek": lambda c: ukur_ulang(c, 46.0), "ukur_panjang": lambda c: ukur_ulang(c, 52.0),
          "ditahan": lambda c: lambda: post(f"/inventory/rolls/{c['a'][0]['id']}/hold", {"reason": "kena air banyak sekali"}, u="wh.admin"),
          "mutu": lambda c: lambda: post(f"/inventory/rolls/{c['a'][0]['id']}/grade-override", {"grade": "B", "reason": "warnanya belang"}), "koreksi": koreksi, "potong": potong}


def siap_berubah(apa):
    """Barang A dua roll 50 dan barang B satu roll 30, semuanya sudah diambil dan belum punya truk. `potong`: barang C 20 dari roll 50."""
    pa, g, a = barang_baru(50.0, 50.0)
    pb, _, b = barang_baru(30.0, gudang=g)
    c = {"g": g, "a": a, "b": b, "pid": [pa, pb], "naik": [r["id"] for r in a + b], "rak": ""}
    if apa in ("ukur_pendek", "ukur_panjang", "koreksi"):
        n = uuid.uuid4().hex[:8]
        c["rak"], c["zona"] = f"bin_ub_{n}", f"zona_ub_{n}"
        mdb.warehouses.update_one({"id": g}, {"$push": {"zones": {"id": c["zona"], "name": f"Uji {n}", "racks": [{"id": f"rak_ub_{n}", "name": "Rak", "levels": [
            {"id": f"lv_ub_{n}", "name": "1", "bins": [{"id": c["rak"], "code": n[:6].upper()}]}]}]}}})
        mdb.inventory_rolls.update_many({"id": {"$in": c["naik"]}}, {"$set": {"bin_id": c["rak"], "bin_code": c["rak"][-6:].upper()}})
    items = [{"product_id": p, "quantity": q, "unit": "meter"} for p, q in ((pa, 100), (pb, 30))]
    if apa == "potong":
        pc, _, x = barang_baru(50.0, gudang=g)
        c["potong"] = x[0]["id"]
        items.append({"product_id": pc, "quantity": 20, "unit": "meter"})
    isi = {**badan_so(a), "items": items, "allow_backorder": True, "delivery_date": hari(0)}
    c["so"] = wajib(post("/sales-orders", isi), "SO")["id"]
    wajib(konfirmasi(c["so"]), "konfirmasi")
    for t in tugas(c["so"]):
        if t["product_id"] in c["pid"]:
            post(f"/outbound/tasks/{t['id']}/release", {})
            for r in a + b:
                if r["product_id"] == t["product_id"]:
                    wajib(call("POST", f"/outbound/tasks/{t['id']}/scan-pick", {}, params={"roll_id": r["roll_no"]}, u="warehouse"), "ambil")
    return c


def kirim_tombol(c, rolls, pj="", truk=None):
    return ("POST", f"/outbound/so/{c['so']}/dispatch-batch", {"roll_ids": rolls, **({} if pj else {"truk": truk or TRUK})},
            {"u": "warehouse", "params": {"warehouse_id": c["g"], "perjalanan_id": pj}})


def berubah(apa, cara, dari, sampai):
    for k in range(dari, sampai + 1):
        c = siap_berubah(apa)
        sela, (m, p, b, kw) = UBAHAN[apa](c), kirim_tombol(c, c["naik"])
        if cara == "beku":
            kena, y, z, log = bekukan(k, sela, m, p, b, **kw)
        else:
            kena, z, log = bunuh(k, m, p, b, **kw)
            y = None
            if kena:      # kunci pesanan dan truknya lepas sendiri 60 detik sesudah servernya mati
                mdb.order_work_locks.delete_many({"_id": {"$in": [c["so"], *mdb.order_work_locks.distinct("_id", {"_id": {"$regex": "^truk:"}})]}})
                y = sela()
        if not kena:
            c["naik"] = di_pesanan(c)
            cek(z[0] == 200 and not janggal(c), f"{apa} {cara}: tanpa gangguan, {len(log)} tulisan", (z[1], janggal(c)))
            break
        x, langkah, satu = z, [f"ubah {y[0]}", f"kirim {z[0]}"], janggal_isi(c) if cara == "beku" else []
        if k % 2 and not di_pesanan(c):      # orang lain membatalkan pesanannya: tidak boleh tertahan
            x = post(f"/sales-orders/{c['so']}/cancel", {"reason": "toko batal beli"})
            langkah.append(f"batal {x[0]}")
            jadi = x[0] == 200 or bool(di_pesanan(c))
        else:      # tombolnya ditekan lagi, dari yang tampil di layar
            jadi = False
            for _ in range(3):
                st = wajib(get(f"/outbound/so/{c['so']}/loading-check", params={"warehouse_id": c["g"]}, u="warehouse"), "layar")
                sisa = st["terhenti"]["roll_ids"] if st.get("terhenti") else [r for r in st["centang"] if r not in {d["roll_id"] for d in st["ditolak"] if not d["izin"]}]
                if not sisa:
                    jadi = bool(di_pesanan(c)) or not st["rolls"] or len(st["ditolak"]) >= len(st["rolls"])
                    break
                m, p, b, kw = kirim_tombol(c, sisa, (st.get("terhenti") or {}).get("perjalanan_id", ""))
                x = post(p, b, **kw)
                langkah.append(f"{'lanjut' if st.get('terhenti') else 'kirim'} {x[0]}{' ' + x[1]['detail']['code'] if x[0] != 200 and isinstance(x[1].get('detail'), dict) else ''}")
                jadi = x[0] == 200
                if not jadi and "ROLL_MEMANJANG" in langkah[-1]:      # diukur lebih panjang daripada pesanannya: pemuatnya melepas centangnya
                    x = post(p, {**b, "roll_ids": [r for r in sisa if r != c["a"][0]["id"]]}, **kw)
                    langkah.append(f"tanpa roll itu {x[0]}")
                    jadi = x[0] == 200
                if jadi and not st.get("terhenti"):
                    break
        akhir = janggal_isi(c)
        cek(jadi and not satu and not akhir, f"{apa} {cara} k={k:2} di {log[-1]:44} → {', '.join(langkah)}, {len(di_pesanan(c))} roll di surat jalan",
            {"langsung": satu, "akhir": akhir, "ubah": y[1] if y[0] != 200 else "", "kirim": z[1] if z[0] != 200 else "", "terakhir": x[1] if x[0] != 200 else ""})


# ── truk yang sama = satu perjalanan ───────────────────────────────────────────────────────────────────────────────────
def plat_baru():
    return {**TRUK, "vehicle_plate": f"D {uuid.uuid4().hex[:10].upper()}"}


def perjalanan(truk):
    return list(mdb.perjalanan_kirim.find({"vehicle_plate": truk["vehicle_plate"], "status": {"$ne": "batal"}}))


def ikut_bersamaan(dari, sampai):
    for putaran in range(5):
        truk, isi = plat_baru(), [siap_berubah("") for _ in range(4)]
        srv = [Server(), Server()]
        minta = [(c, c["naik"]) for c in isi[:3]] + [(isi[3], c_) for c_ in ([isi[3]["a"][0]["id"]], [isi[3]["a"][1]["id"], isi[3]["b"][0]["id"]])]      # pesanan keempat: dua orang, isi berbeda
        with ThreadPoolExecutor(5) as ex:
            jawab = [k.result() for k in [ex.submit(lambda i, c, r: srv[i % 2](*kirim_tombol(c, r, truk=truk)[:3], **kirim_tombol(c, r, truk=truk)[3]), i, c, r) for i, (c, r) in enumerate(minta)]]
        for s in srv:
            s.tutup()
        p = perjalanan(truk)
        cek([j[0] for j in jawab] == [200] * 5, f"[{putaran}] lima tekanan bersamaan untuk truk yang sama semuanya terbit", [j[1] for j in jawab if j[0] != 200])
        cek(len(p) == 1 and sorted(m["order_id"] for m in p[0]["muatan"]) == sorted(c["so"] for c in isi), f"[{putaran}] satu perjalanan membawa keempat pesanannya", [(x["number"], len(x["muatan"])) for x in p])
        cek(not any(janggal_isi(c) for c in isi) and all(len(di_pesanan(c)) == 3 for c in isi), f"[{putaran}] surat jalan, stok, dan uangnya pas", [janggal_isi(c) for c in isi])
        mdb.perjalanan_kirim.update_one({"id": p[0]["id"]}, {"$set": {"photos": [{"id": "ft", "kind": "load", "filename": "x.png", "at": kini(), "by": "u", "path": "x"}]}})
        x = post(f"/logistics/perjalanan/{p[0]['id']}/berangkat", {}, **LOG)
        cek(x[0] == 200 and mdb.logistics_deliveries.count_documents({"perjalanan_id": p[0]["id"], "status": "in_transit"}) == 5, f"[{putaran}] truknya berangkat sekali dengan semuanya", x[1])


def ikut_mati(dari, sampai, susulan=False):
    for k in range(dari, sampai + 1):
        truk, c = plat_baru(), siap_berubah("")
        awal = c["naik"][:1] if susulan else None
        tuan = c if susulan else siap_berubah("")
        m, p, b, kw = kirim_tombol(tuan, awal or tuan["naik"], truk=truk)
        wajib(post(p, b, **kw), "tuan rumah")
        semula, = perjalanan(truk)
        rolls = [r for r in c["naik"] if r not in (awal or [])]
        m, p, b, kw = kirim_tombol(c, rolls, truk=truk)
        mati, z, log = bunuh(k, m, p, b, **kw)
        if not mati:
            cek(z[0] == 200 and len(perjalanan(truk)) == 1 and not janggal_isi(c), f"ikut{' susulan' if susulan else ''}: tanpa mati, {len(log)} tulisan", z[1])
            break
        mdb.order_work_locks.delete_many({})
        mdb.idempotency_keys.delete_many({"status": "in_progress"})
        if k % 2 and not susulan:
            x = post(f"/sales-orders/{c['so']}/cancel", {"reason": "toko batal beli"})
            apa = "batal"
            jadi = x[0] == 200 or len(di_pesanan(c)) == 3
        else:
            st = wajib(get(f"/outbound/so/{c['so']}/loading-check", params={"warehouse_id": c["g"]}, u="warehouse"), "layar")
            _m, p, b, kw = kirim_tombol(c, st["terhenti"]["roll_ids"] if st.get("terhenti") else rolls, (st.get("terhenti") or {}).get("perjalanan_id", ""), truk)
            x = post(p, b, **kw) if len(di_pesanan(c)) < 3 or st.get("terhenti") else (200, "sudah terbit")
            apa, jadi = "lanjut" if st.get("terhenti") else "kirim", x[0] == 200 and len(di_pesanan(c)) == 3
        ada = perjalanan(truk)
        muat = [m["order_id"] for m in ada[0]["muatan"]] if ada else []
        benar = [tuan["so"]] if susulan or not di_pesanan(c) else [tuan["so"], c["so"]]
        utuh = di_pesanan(c) and not susulan or susulan or {**ada[0], "timeline": 0, "versi": 0, "updated_at": 0, "diubah_oleh": 0} == {**semula, "timeline": 0, "versi": 0, "updated_at": 0, "diubah_oleh": 0}
        cek(jadi and len(ada) == 1 and muat == benar and utuh and not janggal_isi(c) and not janggal_isi(tuan), f"ikut{' susulan' if susulan else ''} k={k:2} mati di {log[-1]:44} → {apa} {x[0]}, {len(muat)} kiriman di satu perjalanan",
            {"jawab": x[1] if x[0] != 200 else "", "perjalanan": [(y["number"], [m["order_number"] for m in y["muatan"]]) for y in ada], "utuh": bool(utuh), "janggal": janggal_isi(c)})


def di_pesanan(c):
    return [x["roll_id"] for s in mdb.shipments.find({"order_id": c["so"], "status": {"$nin": ["cancelled", "void"]}}) for x in s["rolls"]]


def janggal_isi(c):
    """`janggal`, dengan isi surat jalan yang boleh lain dari rencananya dan panjang tiap rollnya sama dengan stoknya."""
    c = {**c, "naik": sorted(di_pesanan(c))}
    out = janggal(c)
    for s in mdb.shipments.find({"order_id": c["so"], "status": {"$nin": ["cancelled", "void"]}}):
        for x in s["rolls"]:
            r = mdb.inventory_rolls.find_one({"id": x["roll_id"]})
            if abs(r["length_remaining"] - x["length"]) > 0.005:
                out.append(f"{r['roll_no']} {r['length_remaining']} di stok, {x['length']} di surat jalan")
    return out


_DARI, _SAMPAI = (int(sys.argv[3]) if len(sys.argv) > 3 and sys.argv[3].isdigit() else 1), (int(sys.argv[4]) if len(sys.argv) > 4 and sys.argv[4].isdigit() else 99)
IKUT = {"bersamaan": ikut_bersamaan, "mati": ikut_mati, "susulan": lambda a, b: ikut_mati(a, b, susulan=True)}
{"bersamaan": bersamaan, "ikut": lambda: [IKUT[x](_DARI, _SAMPAI) for x in ([sys.argv[2]] if len(sys.argv) > 2 and sys.argv[2] != "semua" else IKUT)], "berubah": lambda: [berubah(x, y, int(sys.argv[4]) if len(sys.argv) > 4 else 1, int(sys.argv[5]) if len(sys.argv) > 5 else 99)
                                             for x in ([sys.argv[2]] if len(sys.argv) > 2 and sys.argv[2] != "semua" else UBAHAN)
                                             for y in ([sys.argv[3]] if len(sys.argv) > 3 and sys.argv[3] != "semua" else ("beku", "mati"))],
  "pembatal": lambda: [pembatal(x, int(sys.argv[3]) if len(sys.argv) > 3 else 1, int(sys.argv[4]) if len(sys.argv) > 4 else 99)
                                              for x in ([sys.argv[2]] if len(sys.argv) > 2 and sys.argv[2] != "semua" else PEMBATAL)], "seribu": lambda: seribu(int(sys.argv[2]) if len(sys.argv) > 2 else 1000), "pindah": pindah}[APA]()
print("== truk", APA, "LULUS" if not BURUK else f"{len(BURUK)} BURUK", flush=True)
sys.exit(bool(BURUK))
