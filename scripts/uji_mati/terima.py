"""Titik mati penerimaan (UANG-05, KB-04): selesaikan tugas terima dan tutup kedatangan.
    terima.py langsung|rinci|tutup [k,k,…]
    terima.py catat [k,k,…]     server mati saat kedatangan baru dicatat (PP-07, PP-12): kedatangan yang terlanjur tersimpan terlihat dan bisa
                                dibatalkan, PO-nya tidak ikut terkunci, dan sesudah dibatalkan pemasoknya bisa diganti lagi
    terima.py sama [n]          BM-1: dua petugas mencatat roll surat jalan yang sama bersamaan dari dua proses server (bawaan 9 jeda, -60..+60 ms), keduanya
                                mengukur atau yang kedua memindai label; dan server mati di tiap titik lalu ditekan lagi, juga sesudah roll lain dicatat
    terima.py satukan           BM-1: satu roll yang tercatat dua (label dan ukuran) disatukan, server mati di tiap titik, lalu kedatangannya ditutup"""
import sys
import threading
import time

from alur import *  # noqa: F403
from mati import Server, bunuh, kini, mundurkan, nyalakan_lagi, sehat, tiap_titik

ks = [int(x) for x in sys.argv[2].split(",")] if sys.argv[2:] and sys.argv[1] != "sama" else None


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


def sama():
    """Roll nomor 1 di surat jalan dicatat dua kali. Yang kedua ditolak dengan sebabnya; jumlah terhitungnya tetap satu roll."""
    def siap():
        po = buat_po()
        i = kedatangan(po, hitung=False)
        return i, tugas_masuk(po["id"])["id"]

    def minta(i, panjang=60, nomor=1):
        return "POST", f"/goods-receipts/{i}/lines/1/rolls", {"length": panjang, "length_unit": "yard", "lot": "L1", "grade": "A", "expected_seq": nomor}

    def label(i, **jawaban):      # jawaban: "Roll yang tadi" atau "Roll lain"
        return "POST", f"/goods-receipts/{i}/lines/1/scan-label", {**jawaban, "raw": "", "manual": {"supplier_roll_no": f"H{i[-8:]}", "declared_length": 60, "length_unit": "yard", "lot": ""}}

    def berlabel(i):
        r = [x.get("supplier_roll_no") for x in mdb.inventory_rolls.find({"grn_id": i})]
        return [] if r == [f"H{i[-8:]}"] else [f"label {r}"]

    def salah(i, t, yard=60):
        n = 1 if yard in (60, 59.5) else 2
        rolls = list(mdb.inventory_rolls.find({"grn_id": i}))
        ln, tugas = mdb.goods_receipts.find_one({"id": i})["lines"][0], mdb.wms_tasks.find_one({"id": t})
        yatim = [x["id"] for x in mdb.rfid_tags.find({"status": "active", "roll_id": {"$nin": [r["id"] for r in rolls]}, "created_at": {"$gt": mulai}}) if not mdb.inventory_rolls.find_one({"id": x["roll_id"]})]
        return [x for x, ya in ((f"{len(rolls)} roll", len(rolls) != n), (f"terhitung {ln['counted']}", ln["counted"]["rolls"] != n), (f"tugas {tugas['received_qty']}", tugas["received_qty"] != yard),
                                ("roll tanpa tag", not all(r.get("rfid_tag_id") for r in rolls)), (f"tag tanpa roll {yatim}", bool(yatim))) if ya]
    mulai = kini()
    dua, buruk, macam = [Server(), Server()], 0, {}
    n = int(sys.argv[2]) if sys.argv[2:] else 9
    for d, dari_label in [(round(-0.06 + 0.12 * x / max(n - 1, 1), 3), y) for y in (False, True) for x in range(n)]:
        (i, t), hasil = siap(), {}

        def kirim(k, tunda, hasil=hasil, i=i, dari_label=dari_label):      # dari_label: petugas kedua memindai label pemasoknya
            time.sleep(max(tunda, 0))
            hasil[k] = dua[k](*(label(i) if k and dari_label else minta(i)), key=f"sama-{i}-{k}")
        ts = [threading.Thread(target=kirim, args=(0, -d)), threading.Thread(target=kirim, args=(1, d))]
        [x.start() for x in ts]
        [x.join() for x in ts]
        kode = (("label, " if dari_label else "") + "urut", hasil[0][0], hasil[1][0])
        s = salah(i, t) + ([] if sorted(kode[1:]) == [200, 409] else [f"jawaban {kode}"])
        if dari_label and kode[1:] == (200, 409) and not s:      # komputer lebih dulu: ditanya, lalu dua orang bersamaan menjawab "Roll yang tadi"
            tanya = dua[1](*label(i), key=f"tanya-{i}")
            tadi, jawab = ((tanya[1].get("detail") or {}).get("roll") or {}).get("id"), {}
            js = [threading.Thread(target=lambda k: jawab.__setitem__(k, dua[k](*label(i, roll_tadi=tadi), key=f"jawab-{i}-{k}")), args=(k,)) for k in (0, 1)]
            [x.start() for x in js]
            [x.join() for x in js]
            s = salah(i, t) + berlabel(i) + ([] if tadi and sorted(x[0] for x in jawab.values()) == [200, 409] else [f"jawaban {[x[0] for x in jawab.values()]} {str(tanya)[:160]}"])
            kode = (*kode, "dijawab dua orang")
        macam[kode], buruk = macam.get(kode, 0) + 1, buruk + bool(s)
        if s:
            print(f"BURUK dua petugas jeda={d:+.3f} {kode} {s}", flush=True)
    [x.tutup() for x in dua]
    print(f"== dua petugas {2 * n} kali: {macam} {'LULUS' if not buruk else str(buruk) + ' BURUK'}", flush=True)
    i, t = siap()
    _, r, log = bunuh(0, *minta(i))
    wajib(r, "catat roll")
    print(f"== catat roll: {len(log)} tulisan {log}", flush=True)
    for k in range(1, len(log) + 1):
        for dulu in (False, True):      # True = roll nomor 2 dicatat dulu selagi kunci nomor 1 belum lepas
            i, t = siap()
            t0 = kini()
            mati, _, _ = bunuh(k, *minta(i), key=f"mati-{i}")
            lain = sehat()(*minta(i, 40, 2), key=f"lain-{i}")[0] if dulu else 200
            mundurkan(t0)      # kunci rollnya lepas sendiri 60 detik sesudah servernya mati
            nyalakan_lagi()
            lagi = sehat()(*minta(i), key=f"lagi-{i}")
            s = salah(i, t, 100 if dulu else 60) + ([] if mati and lain == 200 and lagi[0] in (200, 409) else [f"mati {mati}, nomor 2 {lain}, tekan lagi {lagi[0]}"])
            s += [] if lagi[0] == 200 or "RL-" in str(lagi[1]) else [f"nomor rollnya tidak disebut: {str(lagi[1])[:120]}"]
            buruk += bool(s)
            print(f"{'OK ' if not s else 'BURUK'} k={k} {log[k - 1]:34} {'nomor 2 dulu, ' if dulu else ''}ditekan lagi {lagi[0]} {s or ''}", flush=True)
    tanpa = lambda i, **jawaban: ("POST", f"/goods-receipts/{i}/lines/1/rolls", {"length": 59.5, "length_unit": "yard", "lot": "", "grade": "A", **jawaban})      # noqa: E731 — diukur tanpa memilih nomornya
    dua, macam = [Server(), Server()], {}
    for d in [round(-0.06 + 0.12 * x / max(n - 1, 1), 3) for x in range(n)]:      # satu orang memindai labelnya, satu lagi mengukur roll yang sama, bersamaan
        (i, t), hasil = siap(), {}

        def barengan(k, tunda, hasil=hasil, i=i):
            time.sleep(max(tunda, 0))
            hasil[k] = dua[k](*(tanpa(i) if k else label(i)), key=f"balik-{i}-{k}")
        ts = [threading.Thread(target=barengan, args=(0, -d)), threading.Thread(target=barengan, args=(1, d))]
        [x.start() for x in ts]
        [x.join() for x in ts]
        k = 1 if hasil[1][0] == 409 else 0      # yang ditanya menjawab "Roll yang tadi", ditekan dua kali bersamaan
        tadi = ((hasil[k][1].get("detail") or {}).get("roll") or {}).get("id")
        jawab, minta_lagi = {}, (tanpa if k else label)
        js = [threading.Thread(target=lambda x: jawab.__setitem__(x, dua[x](*minta_lagi(i, roll_tadi=tadi), key=f"balikjawab-{i}-{x}")), args=(x,)) for x in (0, 1)]
        [x.start() for x in js]
        [x.join() for x in js]
        kode = (hasil[0][0], hasil[1][0], *sorted(x[0] for x in jawab.values()))
        s = salah(i, t, 59.5) + berlabel(i) + ([] if tadi and kode[2:] == (200, 409) else [f"jawaban {kode} {str(hasil[k])[:160]}"])
        macam[kode], buruk = macam.get(kode, 0) + 1, buruk + bool(s)
        if s:
            print(f"BURUK label dan ukur jeda={d:+.3f} {kode} {s}", flush=True)
    [x.tutup() for x in dua]
    print(f"== label dan ukur bersamaan {n} kali: {macam}", flush=True)
    i, t = siap()
    tadi = wajib(sehat()(*label(i), key=f"label-{i}"), "label")["roll"]["id"]
    _, r, log = bunuh(0, *tanpa(i, roll_tadi=tadi))
    wajib(r, "pakai ukuran")
    for k in range(1, len(log) + 2):
        i, t = siap()
        tadi, t0 = wajib(sehat()(*label(i), key=f"label-{i}"), "label")["roll"]["id"], kini()
        mati, _, _ = bunuh(k, *tanpa(i, roll_tadi=tadi), key=f"mati-{i}")
        mundurkan(t0)
        nyalakan_lagi()
        lagi = sehat()(*tanpa(i, roll_tadi=tadi), key=f"lagi-{i}")
        tutup = post(f"/goods-receipts/{i}/finish-count", {"expected_version": mdb.goods_receipts.find_one({"id": i})["version"]})      # menyelesaikan yang tertunda
        s = salah(i, t, 59.5) + berlabel(i) + ([] if mati and lagi[0] in (200, 409) and tutup[0] == 200 else [f"mati {mati}, jawab lagi {str(lagi)[:160]}, selesai {tutup[0]}"])
        buruk += bool(s)
        print(f"{'OK ' if not s else 'BURUK'} k={k} hasil ukur untuk roll yang tadi, dijawab lagi {lagi[0]} {s or ''}", flush=True)
    i, t = siap()
    tadi = wajib(sehat()(*minta(i), key=f"ukur-{i}"), "ukur")["roll"]["id"]
    _, r, log = bunuh(0, *label(i, roll_tadi=tadi))
    wajib(r, "lekatkan label")
    for k in range(1, len(log) + 2):      # tulisan kunci tekan-ulang tidak ikut di daftarnya, jadi titiknya satu lebih banyak
        i, t = siap()
        tadi, t0 = wajib(sehat()(*minta(i), key=f"ukur-{i}"), "ukur")["roll"]["id"], kini()
        mati, _, _ = bunuh(k, *label(i, roll_tadi=tadi), key=f"mati-{i}")
        mundurkan(t0)
        mdb.supplier_roll_claims.update_many({"at": {"$gt": t0}}, {"$set": {"at": "2000-01-01T00:00:00+00:00"}})      # pegangan nomor label lepas sendiri sesudah 60 detik
        nyalakan_lagi()
        lagi = sehat()(*label(i, roll_tadi=tadi), key=f"lagi-{i}")
        s = salah(i, t) + berlabel(i) + ([] if mati and lagi[0] in (200, 409) else [f"mati {mati}, jawab lagi {lagi}"])
        buruk += bool(s)
        print(f"{'OK ' if not s else 'BURUK'} k={k} roll yang tadi, dijawab lagi {lagi[0]} {s or ''}", flush=True)
    print(f"== roll yang sama: {'LULUS' if not buruk else str(buruk) + ' BURUK'}", flush=True)
    return buruk


def satukan():
    """Satu roll tercatat dua (label 60, diukur 58) disatukan; server mati di tiap titik, lalu ditekan lagi atau dibereskan lewat Selesai hitung."""
    def siap():
        i = kedatangan(buat_po(), hitung=False)
        a = wajib(post(f"/goods-receipts/{i}/lines/1/scan-label", {"raw": "", "manual": {"supplier_roll_no": f"S{i[-8:]}", "declared_length": 60, "length_unit": "yard", "lot": ""}}), "label")["roll"]["id"]
        b = wajib(post(f"/goods-receipts/{i}/lines/1/rolls", {"length": 58, "length_unit": "yard", "lot": "", "grade": "A"}), "ukur")["roll"]["id"]
        return i, ("POST", f"/goods-receipts/{i}/lines/1/rolls", {"roll_tadi": a, "satukan_dari": b})
    i, minta = siap()
    _, r, log = bunuh(0, *minta)
    wajib(r, "satukan")
    buruk = sisa = 0
    for k in range(1, len(log) + 2):
        i, minta = siap()
        t0 = kini()
        mati, _, _ = bunuh(k, *minta, key=f"satu-{i}")
        mundurkan(t0)
        nyalakan_lagi()
        lagi = sehat()(*minta, key=f"lagi-{i}")
        tutup = post(f"/goods-receipts/{i}/finish-count", {"expected_version": mdb.goods_receipts.find_one({"id": i})["version"], "roll_di_lantai": 1})
        g, rolls = mdb.goods_receipts.find_one({"id": i}), list(mdb.inventory_rolls.find({"grn_id": i}))
        tugas = mdb.wms_tasks.find_one({"id": g["lines"][0]["target"]["task_id"]})
        isi = [(x["length_remaining"], x.get("supplier_roll_no")) for x in rolls], g["lines"][0]["counted"]["qty"], round(tugas["received_qty"], 2)
        po, sebelum = mdb.purchase_orders.find_one({"id": tugas["po_id"]}), isi[2]
        for d in g.get("discrepancies") or []:
            if d.get("blocking"):
                post(f"/goods-receipts/{i}/discrepancies/{d['key']}/resolve", {"expected_version": mdb.goods_receipts.find_one({"id": i})["version"], "action": "accept_note", "reason": "Kiriman kurang, diterima"})
        beres = post(f"/goods-receipts/{i}/close", {"expected_version": mdb.goods_receipts.find_one({"id": i})["version"]})
        rolls, tugas, po = list(mdb.inventory_rolls.find({"grn_id": i})), mdb.wms_tasks.find_one({"id": tugas["id"]}), mdb.purchase_orders.find_one({"id": po["id"]})
        isi = ([(x["length_remaining"], x.get("supplier_roll_no")) for x in rolls], isi[1], round(tugas["received_qty"], 2), round(po["items"][0]["received_qty"], 2))
        baik = (isi[0], isi[1], isi[3]) == ([(58.0, f"S{i[-8:]}")], 58.0, 58.0) and mati and lagi[0] in (200, 409) and tutup[0] == 200 and beres[0] == 200
        sisa += isi[2] != 58.0      # stok, kedatangan, dan PO benar; jumlah di tugasnya tertinggal bila server mati di dalam "Batalkan roll" (sudah begitu sebelum Satukan ada)
        buruk += not baik
        print(f"{'OK ' if baik else 'BURUK'} k={k} satukan, ditekan lagi {lagi[0]}, selesai hitung {tutup[0]}, ditutup {beres[0]}, jumlah di tugas {sebelum} {'' if baik else (isi, str(lagi)[:160], str(beres)[:300])}", flush=True)
    print(f"== satukan: {len(log)} tulisan, {'LULUS' if not buruk else str(buruk) + ' BURUK'}; jumlah di tugas tertinggal di {sisa} titik", flush=True)
    return buruk


if sys.argv[1] == "catat":
    b = catat()
elif sys.argv[1] == "sama":
    b = sama()
elif sys.argv[1] == "satukan":
    b = satukan()
elif sys.argv[1] == "langsung":
    b = tiap_titik("terima langsung", siap_langsung, lambda c: ("POST", f"/inbound/tasks/{c['t']}/complete", {"dye_lot": "UM", "grade": "A"}, {}), lihat, ks)
elif sys.argv[1] == "rinci":
    R = [{"length": 60.0, "dye_lot": "D1", "grade": "A"}, {"length": 40.0, "dye_lot": "D2", "grade": "B"}]
    b = tiap_titik("terima dua roll", siap_langsung, lambda c: ("POST", f"/inbound/tasks/{c['t']}/complete", {"rolls": R}, {}), lihat, ks)
else:
    b = tiap_titik("tutup kedatangan", siap_grn, lambda c: ("POST", f"/goods-receipts/{c['grn']}/close", {"expected_version": c["v"]}, {}), lihat, ks)
sys.exit(bool(b))
