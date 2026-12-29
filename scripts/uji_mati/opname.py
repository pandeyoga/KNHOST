"""Titik mati dan balapan menyetujui opname (G7-T2 butir 1), dua PT di satu gudang uji.
    opname.py roll [k,k,…]             server mati sebelum tulisan ke-k persetujuan
    opname.py balap roll [n]           dua proses server: setujui bersamaan dengan setujui, hitung ulang, atau tolak
    opname.py dua [n]                  dua opname atas roll yang sama disetujui bersamaan: stok dan jurnalnya berubah satu kali
    opname.py pindai [n]               roll diminta dihitung lagi: kiriman lama dari HP bersamaan dengan pindaian baru, lalu dua pindaian baru
`roll` = panjang beda sekaligus beda rak (dihitung bulan lalu, C17), roll habis, roll hilang, roll temuan, kode yang belum diisi (pindah ke opname
hitung ulang), roll yang sebagian dipesan dan diukur kurang dari pesanannya, dan roll yang berangkat sesudah dihitung.
Opname per barang sudah ditutup (PP-18, A03); penerusan yang terlanjur dimulai diuji `tests_mem/test_GB_G3-A_p2_opname.py`."""
import itertools
import sys
import threading
from datetime import datetime, timedelta, timezone

from alur import call, post, wajib
from mati import Server, kini, mdb, neraca, pendek, tiap_titik, tok

KSC, KANDA = "ent_ksc", "ent_kanda"
MODAL = 10000.0
LALU = (datetime.now(timezone.utc).replace(day=1) - timedelta(days=1)).replace(hour=5).isoformat()      # bulan lalu, belum ditutup
_no = itertools.count(mdb.warehouses.count_documents({"id": {"$regex": "^wh_mati_"}}) + 1)


def tempat():
    """Gudang uji baru (dua rak) dan satu barang baru: "seluruh gudang" = barang percobaan ini saja."""
    n = next(_no)
    wh, prod = f"wh_mati_{n}", f"prod_mati_{n}"
    mdb.warehouses.insert_one({"id": wh, "name": f"Gudang Mati {n}", "code": f"WH-M{n}", "active": True, "is_test": True, "sharing_mode": "shared",
                               "entity_ids": [], "city": "Bandung", "zones": [{"id": f"z{n}", "name": "Zona", "racks": [{"id": f"r{n}", "name": "Rak", "levels": [
                                   {"id": f"l{n}", "name": "1", "bins": [{"id": f"b{n}_1", "code": f"M{n}-01"}, {"id": f"b{n}_2", "code": f"M{n}-02"}]}]}]}]})
    mdb.products.insert_one({"id": prod, "sku": prod.upper(), "name": f"Kain Mati {n}", "base_unit": "meter", "unit": "meter", "harga_pokok": MODAL,
                             "price": 25000, "active": True, "status": "active"})
    return {"n": n, "wh": wh, "prod": prod, "bin": [f"b{n}_1", f"b{n}_2"], "roll": {}}


def roll(c, nama, pt, panjang):
    rid = f"roll_mt{c['n']}_{nama}"
    mdb.rfid_tags.insert_one({"id": f"tag_{rid}", "epc": f"E2MT{c['n']:08d}{nama}", "status": "active", "roll_id": rid})
    mdb.inventory_rolls.insert_one({
        "id": rid, "roll_no": rid.upper(), "product_id": c["prod"], "lot": "LOT-M", "owner_entity_id": pt, "entity_id": pt, "warehouse_id": c["wh"],
        "bin_id": c["bin"][0], "status": "available", "grade": "A", "length_initial": panjang, "length_remaining": panjang, "length_reserved": 0.0,
        "unit": "meter", "unit_cost": MODAL, "base_unit_cost": MODAL, "rfid_tag_id": f"tag_{rid}", "rfid_epc": f"E2MT{c['n']:08d}{nama}",
        "created_at": kini(), "updated_at": kini()})
    c["roll"][nama] = rid


def buka(c):
    c["sid"] = wajib(post("/cycle-count/sessions", {"warehouse_id": c["wh"], "name": f"Opname mati {c['n']}"}), "buat")["id"]
    return f"/cycle-count/sessions/{c['sid']}"


def siap_roll(kirim=True):
    c = tempat()
    for nama, pt, p in (("cocok", KSC, 50.0), ("beda", KSC, 50.0), ("habis", KANDA, 20.0), ("hilang", KSC, 25.0), ("belum", KANDA, 35.0), ("pesan", KSC, 30.0), ("pergi", KANDA, 22.0)):
        roll(c, nama, pt, p)
    c["so"] = f"so_mt{c['n']}"
    mdb.sales_orders.insert_one({"id": c["so"], "number": f"SO-MT{c['n']}", "status": "reserved", "entity_id": KSC, "customer_name": "Toko Uji", "sales_id": mdb.users.find_one({"role": "sales"})["id"]})
    mdb.inventory_rolls.update_one({"id": c["roll"]["pesan"]}, {"$set": {"length_reserved": 10.0, "length_reservations": [
        {"id": f"rs{c['n']}", "qty": 10.0, "ref": {"type": "sales_order", "id": c["so"], "number": f"SO-MT{c['n']}"}}]}})
    j = buka(c)
    wajib(post(f"{j}/roll-scope", {"node_id": ""}), "potret")
    for nama, rak, ukur in (("cocok", 0, 50.0), ("beda", 1, 46.0), ("habis", 0, 0), ("pesan", 0, 5.0), ("pergi", 0, 20.0)):
        wajib(post(f"{j}/roll-scans", {"code": c["roll"][nama].upper(), "bin_id": c["bin"][rak], "measured_qty": ukur}), "pindai")
    wajib(post(f"{j}/roll-missing-recount", {"roll_id": c["roll"]["hilang"]}), "cari")
    s = wajib(post(f"{j}/roll-scans", {"code": f"TEMU-{c['n']}", "bin_id": c["bin"][0], "measured_qty": 12.0}), "temuan")["scan"]
    wajib(post(f"{j}/roll-scans/{s['id']}/temuan", {"product_id": c["prod"], "owner_entity_id": KANDA, "qty": 12.0}), "isi temuan")
    wajib(post(f"{j}/roll-scans", {"code": f"ASING-{c['n']}", "bin_id": c["bin"][0]}), "kode asing")
    mdb.cycle_count_sessions.update_one({"id": c["sid"], "roll_count.scans.roll_id": c["roll"]["beda"]}, {"$set": {"roll_count.scans.$.at": LALU, "roll_count.scans.$.dibuat_at": LALU}})
    if kirim:
        wajib(post(f"{j}/submit"), "kirim")
    mdb.inventory_rolls.update_one({"id": c["roll"]["pergi"]}, {"$set": {"status": "delivered"}})
    return c


def lihat(c):
    s = mdb.cycle_count_sessions.find_one({"id": c["sid"]})
    rs = list(mdb.inventory_rolls.find({"product_id": c["prod"]}))
    timpang = 0
    for pt in (KSC, KANDA):
        b = mdb.inventory_balances.find_one({"product_id": c["prod"], "warehouse_id": c["wh"], "owner_entity_id": pt})
        ada = sum(r["length_remaining"] for r in rs if r["owner_entity_id"] == pt and r["status"] == "available")
        timpang += bool(b) and abs((b.get("on_hand_qty") or 0) - ada) > 0.01
    anak = mdb.cycle_count_sessions.find_one({"parent_session_id": c["sid"]}) or {}
    return {"sesi": (s["status"], "saga_lock" in s, "terhenti" in s, len(s.get("status_history") or [])),
            "roll": sorted((r["id"].split("_")[-1] if r["id"] in c["roll"].values() else "baru", r["owner_entity_id"], r["length_remaining"], r["status"],
                            str(r.get("bin_id") or "").split("_")[-1], bool(r.get("count_op") or r.get("opname_potong"))) for r in rs),
            "tag": sorted(t["roll_id"].split("_")[-1] for t in mdb.rfid_tags.find({"roll_id": {"$in": list(c["roll"].values())}, "status": "active"})),
            "kabar": mdb.notifications.count_documents({"ref": {"$regex": f"^opname_roll:{c.get('so')}"}}),
            "nasib": sorted((x.get("adjustment") or {}).get("status") or "" for x in (s.get("roll_count") or {}).get("scans") or []),
            "mutasi": sorted((m["movement_type"], m["owner_entity_id"], m["quantity"], str(m.get("book_date"))[:7] == LALU[:7]) for m in mdb.inventory_movements.find({"product_id": c["prod"]})),
            "jurnal": sorted((j["entity_id"], j["total_debit"], j["date"][:7] == LALU[:7]) for j in mdb.journal_entries.find(
                {"source_type": "cycle_count_variance", "source_id": {"$regex": "^" + c["sid"]}, "status": {"$ne": "void"}})),
            "timpang": timpang, "lot": mdb.inventory_lots.count_documents({"product_id": c["prod"]}),
            "lanjutan": (len((anak.get("roll_count") or {}).get("expected") or []), len((anak.get("roll_count") or {}).get("scans") or []))}


SIAP = {"roll": siap_roll}


def aksi(c):
    return "POST", f"/cycle-count/sessions/{c['sid']}/approve", {"reason": "hasil hitung sudah diperiksa"}, {}


def balap(jenis, n):
    """Persetujuan bertemu perintah lain pada sesi yang sama: stok berubah tepat sekali, atau belum sama sekali."""
    tok("admin")
    dua, buruk = [Server(), Server()], 0
    c = SIAP[jenis]()
    awal = lihat(c)
    wajib(dua[0](*aksi(c)[:3]), "patokan")
    utuh = lihat(c)
    lawan = {"setujui": lambda c: aksi(c)[1:3], "hitung ulang": lambda c: (f"/cycle-count/sessions/{c['sid']}/reopen", {}),
             "tolak": lambda c: (f"/cycle-count/sessions/{c['sid']}/reject", {"reason": "hitung lagi semuanya"}),
             }
    for nama, isi in lawan.items():
        macam = {}
        for _ in range(n):
            c, jawab, pagar = SIAP[jenis](), [None, None], threading.Barrier(2)

            def satu(i, minta, jawab=jawab, pagar=pagar):
                pagar.wait()
                jawab[i] = dua[i]("POST", *minta)
            ts = [threading.Thread(target=satu, args=x) for x in ((0, aksi(c)[1:3]), (1, isi(c)))]
            [t.start() for t in ts]
            [t.join() for t in ts]
            z, kode = lihat(c), tuple(j[0] for j in jawab)
            stok = {k: v for k, v in z.items() if k != "sesi"}
            ok = z == utuh or (kode[0] != 200 and stok == {k: v for k, v in awal.items() if k != "sesi"} and not z["sesi"][1])
            macam[kode] = macam.get(kode, 0) + 1
            buruk += not ok
            if not ok:
                print("BURUK", nama, kode, pendek({k: (z[k], utuh[k]) for k in z if z[k] != utuh[k]}, 700), pendek([j[1] for j in jawab], 300), flush=True)
        print(f"== balap {jenis} lawan {nama}: {macam}", flush=True)
    [s.tutup() for s in dua]
    print(f"== balap {jenis}: {'LULUS' if not buruk else str(buruk) + ' BURUK'}", flush=True)
    return buruk


def dua_opname(n):
    """PG-914 — dua regu menghitung roll yang sama, keduanya disetujui bersamaan: yang kedua diminta menghitung lagi, bukan membetulkan dua kali."""
    tok("admin")
    dua, buruk, macam = [Server(), Server()], 0, {}
    for _ in range(n):
        c = tempat()
        roll(c, "a", KSC, 50.0)
        roll(c, "h", KSC, 25.0)
        sesi, pagar, jawab = [], threading.Barrier(2), [None, None]
        for _k in (0, 1):
            j = buka(c)
            wajib(post(f"{j}/roll-scope", {"node_id": ""}), "potret")
            wajib(post(f"{j}/roll-scans", {"code": c["roll"]["a"].upper(), "bin_id": c["bin"][0], "measured_qty": 46}), "pindai")
            wajib(post(f"{j}/roll-missing-recount", {"roll_id": c["roll"]["h"]}), "cari")
            wajib(post(f"{j}/submit"), "kirim")
            sesi.append(j)

        def satu(i, sesi=sesi, jawab=jawab, pagar=pagar):
            pagar.wait()
            jawab[i] = dua[i]("POST", f"{sesi[i]}/approve", {"reason": "hasil hitung sudah diperiksa"})
        ts = [threading.Thread(target=satu, args=(i,)) for i in (0, 1)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        a, h = (mdb.inventory_rolls.find_one({"id": c["roll"][k]}) for k in "ah")
        ids = [j.split("/")[-1] for j in sesi]
        js = sorted(j["total_debit"] for j in mdb.journal_entries.find({"source_type": "cycle_count_variance", "source_id": {"$regex": "|".join(ids)}, "status": {"$ne": "void"}}))
        mut = sorted(m["quantity"] for m in mdb.inventory_movements.find({"product_id": c["prod"]}))
        b = mdb.inventory_balances.find_one({"product_id": c["prod"], "warehouse_id": c["wh"], "owner_entity_id": KSC})
        ok = (a["length_remaining"], h["status"], b["on_hand_qty"]) == (46.0, "consumed", 46.0) and js == [4 * MODAL, 25 * MODAL] and mut == [-25.0, -4.0]
        kode = tuple(sorted((x[0], str((x[1] or {}).get("status"))) for x in jawab))
        macam[kode] = macam.get(kode, 0) + 1
        buruk += not ok
        if not ok:
            print("BURUK dua opname", pendek((a["length_remaining"], h["status"], b["on_hand_qty"], js, mut), 400), pendek([x[1] for x in jawab], 500), flush=True)
    [s.tutup() for s in dua]
    print(f"== dua opname: {macam} {'LULUS' if not buruk else str(buruk) + ' BURUK'}", flush=True)
    return buruk


def pindai(n):
    """Baris yang diminta dihitung lagi hanya diisi pindaian yang dibuat sesudah diminta, dan tidak ada hitungan yang hilang; stoknya belum tersentuh."""
    tok("admin")
    dua, buruk = [Server(), Server()], 0
    for nama, lama in (("kiriman lama", True), ("pindaian baru", False)):
        macam = {}
        for _ in range(n):
            c = tempat()
            roll(c, "a", KSC, 50.0)
            j, pagar, jawab = buka(c), threading.Barrier(2), [None, None]
            isi = {"code": c["roll"]["a"].upper(), "bin_id": c["bin"][0]}
            wajib(post(f"{j}/roll-scope", {"node_id": ""}), "potret")
            wajib(post(f"{j}/roll-scans", {**isi, "measured_qty": 48}), "pindai")
            mdb.inventory_rolls.update_one({"id": c["roll"]["a"]}, {"$set": {"length_remaining": 40.0, "updated_at": kini()}})
            assert wajib(post(f"{j}/roll-finalize", {"reason": "hasil hitung sudah diperiksa"}), "minta hitung lagi")["recount"]
            kepala = {"X-Idempotency-Auto": "true", "X-Antre-Detik": "3600"} if lama else {}

            def satu(i, ukur, h, j=j, isi=isi, jawab=jawab, pagar=pagar):
                pagar.wait()
                jawab[i] = dua[i]("POST", f"{j}/roll-scans", {**isi, "measured_qty": ukur}, h2=h)
            ts = [threading.Thread(target=satu, args=x) for x in ((0, 48 if lama else 39.0, kepala), (1, 39.5, {}))]
            [t.start() for t in ts]
            [t.join() for t in ts]
            baris = mdb.cycle_count_sessions.find_one({"id": c["sid"]})["roll_count"]["scans"]
            masuk = [i for i in (0, 1) if jawab[i][0] == 200 and not jawab[i][1].get("duplicate")]
            # PP-18 (PG-930) — dua pindaian baru yang berbeda: yang belakangan dipakai, yang lebih dulu tinggal di riwayatnya
            semua = [baris[0]["measured_qty"], *(x["measured_qty"] for x in baris[0].get("riwayat") or [])]
            ok = len(baris) == 1 and masuk and "adjustment" not in baris[0] and baris[0]["measured_qty"] in [(39.0, 39.5)[i] for i in masuk] \
                and (masuk == [1] if lama else {39.0, 39.5} <= set(semua) if len(masuk) == 2 else True) and mdb.inventory_rolls.find_one({"id": c["roll"]["a"]})["length_remaining"] == 40.0
            kode = tuple((x[0], bool(x[1].get("duplicate"))) for x in jawab)
            macam[kode] = macam.get(kode, 0) + 1
            buruk += not ok
            if not ok:
                print("BURUK", nama, pendek(jawab, 500), pendek(baris, 500), flush=True)
        print(f"== pindai bersamaan dengan {nama}: {macam}", flush=True)
    [s.tutup() for s in dua]
    print(f"== pindai: {'LULUS' if not buruk else str(buruk) + ' BURUK'}", flush=True)
    return buruk


if __name__ == "__main__":
    if sys.argv[1] == "dua":
        sys.exit(bool(dua_opname(int(sys.argv[2]) if sys.argv[2:] else 6)))
    if sys.argv[1] == "pindai":
        sys.exit(bool(pindai(int(sys.argv[2]) if sys.argv[2:] else 6)))
    if sys.argv[1] == "balap":
        sys.exit(bool(balap(sys.argv[2], int(sys.argv[3]) if sys.argv[3:] else 6)))
    hasil = tiap_titik("setujui opname per " + sys.argv[1], SIAP[sys.argv[1]], aksi, lihat, [int(x) for x in sys.argv[2].split(",")] if sys.argv[2:] else None)
    [neraca(p) for p in (KSC, KANDA)]
    sys.exit(bool(hasil))
