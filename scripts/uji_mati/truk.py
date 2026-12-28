"""PP-03 — satu truk, satu daftar roll, satu surat jalan, di MongoDB asli dengan DUA server (dua proses) sekaligus.

    python truk.py bersamaan        satu pesanan, tiga truk: dua orang memuat bersamaan (juga roll yang sama ke dua truk), tiga truk
                                    diterbitkan bersamaan dan diklik dua kali, roll ditambah tepat saat surat jalannya terbit
    python truk.py seribu [jumlah]  pesanan 1.000 roll dalam tiga truk: isi surat jalan = isi truk, dan lama tiap langkahnya
    python truk.py pindah           pindah gudang yang hanya sebagian dimuat, dimatikan di tiap titik tulis
    python truk.py pembatal [apa] [dari] [sampai]
                                    server mati di tiap titik tulis penerbitan surat jalan, lalu orang lain langsung membatalkan pesanan,
                                    membatalkan pindaian, menutup sisa, atau membatalkan truknya: stok, mutasi, jurnal, dan tagihan pas

Server mati di antara surat jalan dan stok: `kirim_armada.py truk`. DB wajib berawalan `uji_`.
"""
import collections
import random
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

from alur import *  # noqa: F403
from mati import Server, bunuh, tiap_titik, tok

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


{"bersamaan": bersamaan, "pembatal": lambda: [pembatal(x, int(sys.argv[3]) if len(sys.argv) > 3 else 1, int(sys.argv[4]) if len(sys.argv) > 4 else 99)
                                              for x in ([sys.argv[2]] if len(sys.argv) > 2 and sys.argv[2] != "semua" else PEMBATAL)], "seribu": lambda: seribu(int(sys.argv[2]) if len(sys.argv) > 2 else 1000), "pindah": pindah}[APA]()
print("== truk", APA, "LULUS" if not BURUK else f"{len(BURUK)} BURUK", flush=True)
sys.exit(bool(BURUK))
