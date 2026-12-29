"""Pindah gudang dari dibuat sampai selesai (PINDAH-1), lewat API sungguhan.
    pindah_gudang.py mati  [langkah …] [n]     server mati sebelum tiap tulisan (paling banyak n titik per langkah), menyala lagi, ditekan lagi
    pindah_gudang.py balap [langkah …]         dua orang menekan yang sama, jeda -250..+250 ms, lalu ditekan sekali lagi
    pindah_gudang.py dipakai                   pembuatan yang terhenti sesudah pindahannya dipakai orang: penyapu, Batalkan proses, dan kirim ulang
    pindah_gudang.py batal [langkah …]         pesanan pemilik rollnya dibatalkan atau dilepas di tiap tahap, lalu pindahannya diteruskan sampai selesai
Langkah: buat buat_pilih buat_pesanan buat_dua_pt setujui kirim terima terima_pesanan sebagian rusak hilang kembalikan kembalikan_pesanan tolak batal
batal_pesanan batal_jalan pulang lepas_tertahan lepas_di_jalan tiba_juga gagal_urung batalkan
Sesudah tiap percobaan diperiksa: jumlah dan nilai stok per PT tetap, saldo tiap gudang = rollnya, tidak ada roll yang ditahan pindahan yang tidak
ada atau sudah selesai, mutasinya seimbang, dan tidak ada jurnal."""
import sys
import threading
import time

from alur import *  # noqa: F403
from mati import bunuh, kini, mundurkan, nyalakan_lagi, tiap_titik
from versi_warna_utuh import GUDANG, LAIN, PT, konfirmasi, pesan, uid, warna

ASAL, TUJUAN = GUDANG, "wh_441aa26b1956"
MODE, sisa_arg = sys.argv[1], sys.argv[2:]
N = next((int(x) for x in sisa_arg if x.isdigit()), 14)
PILIH = [x for x in sisa_arg if not x.isdigit()]
MATI_PINDAH = ("completed", "rejected", "cancelled", "returned")
HIDUP = ("reserved", "committed", "in_transit_transfer")


def rolls(c, **q):
    return list(mdb.inventory_rolls.find({"product_id": c["pid"], **q}).sort([("length_remaining", 1), ("roll_no", 1)]))


def isi_buat(c, **k):
    return {"source_warehouse_id": ASAL, "dest_warehouse_id": TUJUAN, "items": [{"product_id": c["pid"], "qty": 0 if k.get("roll") else 60,
            **({"roll_ids": k["roll"]} if k.get("roll") else {})}], "owner_entity_id": "" if k.get("dua") else PT, **({"sales_order_id": c["so"]} if k.get("so") else {}), "notes": "uji"}


def bahan(pesanan=False, dua=False, lepas=True):
    v = warna((1, PT, [30, 30, 40]), *([(1, LAIN, [25])] if dua else []))
    c = {"pid": v[1], "so": "", "jurnal": mdb.journal_entries.count_documents({})}
    if pesanan:
        so = pesan([(v[1], 60)])      # memakai dua roll 30
        if lepas:
            wajib(konfirmasi(so["id"]), "lepas")
        c["so"] = so["id"]
    c["awal"] = jumlah(c)
    return c


def jumlah(c):
    out = {}
    for r in rolls(c):
        q, n = out.get(r["owner_entity_id"], (0, 0))
        out[r["owner_entity_id"]] = (round(q + r["length_remaining"], 2), round(n + r["length_remaining"] * (r.get("unit_cost") or 0), 2))
    return out


def dibuat(**k):
    """→ pindahan yang menunggu persetujuan; `so` = roll pesanan ikut, `campur` = ditambah satu roll bebas, `lepas` False = pesanannya belum dilepas."""
    c = bahan(pesanan=bool(k.get("so")), lepas=k.get("lepas", True))
    kw = {"so": True, "roll": [r["id"] for r in rolls(c) if k.get("campur") or r["status"] in ("reserved", "committed")]} if k.get("so") else {}
    c["t"] = wajib(post("/transfers", isi_buat(c, **kw)), "buat")["id"]
    return c


def status(c, *ke):
    for s in ke:
        wajib(post(f"/transfers/{c['t']}/approve", {"approved_by": "u"}) if s == "approved" else post(f"/transfers/{c['t']}/status", {"status": s, "updated_by": "u"}), s)
    return c


def di_jalan(**k):
    return status(dibuat(**k), "approved", "picking", "staging", "dispatched")


def ikut(c):
    return [x["roll_id"] for i in mdb.warehouse_transfers.find_one({"id": c["t"]})["items"] for x in i["rolls"]]


def terima(c, n=None, outcome="received"):
    return "POST", f"/transfers/{c['t']}/receive", {"lines": [{"roll_id": r, "outcome": outcome, "note": "sobek di ujung" if outcome == "damaged" else ""} for r in ikut(c)[:n]]}


def dilaporkan(**k):
    c = di_jalan(**k)
    wajib(post(f"/transfers/{c['t']}/receive", terima(c, 1)[2]), "terima satu")
    c["exc"] = wajib(post(f"/transfers/{c['t']}/exceptions", {"kind": "missing", "roll_id": ikut(c)[1], "reason": "tidak ada di truk"}), "lapor")["exception"]["id"]
    return c


def hapus(alasan):
    return lambda c: ("DELETE", f"/transfers/{c['t']}?reason={alasan}", None)


def buat(**k):
    return lambda c: ("POST", "/transfers", isi_buat(c, **{**k, "roll": k["roll"](c)} if k.get("roll") else k))


def pulang():
    c = di_jalan()
    m, p, b = hapus("tidak+jadi+dikirim")(c)
    wajib(call(m, p, b), "batal di jalan")
    return c


def yatim():
    """Roll yang ditinggalkan server mati di cara lama: ditahan pindahan yang tidak pernah ada."""
    c = bahan()
    ids = [r["id"] for r in rolls(c)][:2]
    mdb.inventory_rolls.update_many({"id": {"$in": ids}}, {"$set": {"status": "reserved", "reserved_ref": {"type": "wh_transfer", "id": f"trn_yatim_{c['pid']}"},
                                                                    "updated_at": "2026-01-01T00:00:00+00:00"}})
    s = mdb.inventory_balances.find_one({"product_id": c["pid"], "warehouse_id": ASAL, "owner_entity_id": PT})
    mdb.inventory_balances.update_one({"_id": s["_id"]}, {"$set": {"available_qty": 40, "reserved_qty": 60}})
    return c


def di_jalan_selesai():
    """Dokumennya tercatat selesai padahal rollnya masih di jalan."""
    c = di_jalan()
    mdb.warehouse_transfers.update_one({"id": c["t"]}, {"$set": {"status": "completed"}})
    return c


def bagian_dua_mustahil():
    """Dua PT; roll PT kedua sudah ditahan mutu, jadi pembuatannya ditolak sesudah pindahan PT pertama lahir."""
    c = bahan(dua=True)
    mdb.inventory_rolls.update_many({"product_id": c["pid"], "owner_entity_id": LAIN}, {"$set": {"status": "quarantine"}})
    mdb.inventory_balances.update_many({"product_id": c["pid"], "owner_entity_id": LAIN}, {"$set": {"available_qty": 0}})
    return c


def terhenti(*tahap, terima_satu=False, mustahil=True):
    """Pembuatan dua PT yang servernya mati sesudah pindahan PT pertama lahir; orang lalu menjalankannya sampai `tahap`."""
    ada, s = None, kini()
    while not ada:                      # PT mana yang lahir dulu mengikuti urutan rollnya: dicari sampai PT yang dijalankan admin
        c = bahan(dua=True)
        m, p, b, kw = aksi("buat_dua_pt")(c)
        bunuh(10, m, p, b, **kw)
        ada = mdb.warehouse_transfers.count_documents({"items.product_id": c["pid"]}) == 1 and mdb.warehouse_transfers.find_one({"items.product_id": c["pid"], "entity_id": PT})
    c["t"] = mdb.warehouse_transfers.find_one({"items.product_id": c["pid"]})["id"]
    c["niat"] = mdb.niat_transaksi.find_one({"jenis": "buat_pindah", "doc_id": c["t"]})["id"]
    status(c, *tahap)
    if terima_satu:
        wajib(post(f"/transfers/{c['t']}/receive", terima(c, 1)[2]), "terima satu")
    if mustahil:
        t = mdb.warehouse_transfers.find_one({"id": c["t"]})
        mdb.inventory_rolls.update_many({"product_id": c["pid"], "status": "available", "owner_entity_id": {"$ne": t["entity_id"]}}, {"$set": {"status": "quarantine"}})
    mundurkan(s, ["niat_transaksi", "inventory_rolls", "idempotency_keys"])
    c["kirim"] = (m, p, b, kw)
    return c


def dipakai():
    """Pembuatan yang terhenti, pindahannya sudah dipakai orang: penyapu, Batalkan proses, dan kirim ulang tidak menyentuh yang sudah berjalan."""
    buruk = 0
    tahap = {"baru lahir": (), "disetujui": ("approved",), "dikirim": ("approved", "picking", "staging", "dispatched"), "diterima sebagian": ("approved", "picking", "staging", "dispatched")}
    for nama, ke in tahap.items():
        for apa in ("penyapu", "batalkan", "kirim lagi"):
            if PILIH and nama not in PILIH and apa not in PILIH:
                continue
            c = terhenti(*ke, terima_satu=nama == "diterima sebagian")
            dulu = mdb.warehouse_transfers.find_one({"id": c["t"]})["status"]
            if apa == "penyapu":
                h = pendek(nyalakan_lagi(), 160)
            elif apa == "batalkan":
                r = post(f"/finance/posting-failures/niat_transaksi/{c['niat']}/batalkan", {})
                h = (r[0], pendek(r[1].get("detail") or "", 230))
                if r[0] == 409:           # tetap menunggu: penyapu yang menuntaskannya
                    nyalakan_lagi()
            else:
                m, p, b, kw = c["kirim"]
                h = [(x[0], pendek(x[1].get("detail") or x[1].get("code"), 200)) for x in (call(m, p, b, **kw), call(m, p, b, **kw), call(m, p, b, **kw))]
            z, t = lihat(c), mdb.warehouse_transfers.find_one({"id": c["t"]})
            harap = "cancelled" if not ke else dulu
            ok = not z["menggantung"] and t["status"] == harap and not z["niat"] and len(z["pindahan"]) == 1
            buruk += not ok
            print(f"{'OK ' if ok else 'BURUK'} {nama} → {apa}: {h}\n      {dulu} → {t['status']} roll {[x[1:5] for x in z['roll']]} niat {z['niat']} {z['menggantung']}", flush=True)
    if not PILIH or "urung" in PILIH:       # ditolak di tengah: pengurungannya sendiri yang mati di tiap tulisan
        c = bagian_dua_mustahil()
        m, p, b, kw = aksi("buat_dua_pt")(c)
        _, r, log = bunuh(0, m, p, b, **kw)
        print(f"urung tanpa mati: {r[0]} {pendek(r[1].get('detail'), 200)} {lihat(c)['menggantung']} {len(log)} tulisan")
        for k in range(1, len(log) + 1):
            s, c = kini(), bagian_dua_mustahil()
            m, p, b, kw = aksi("buat_dua_pt")(c)
            bunuh(k, m, p, b, **kw)
            mundurkan(s, ["niat_transaksi", "inventory_rolls", "idempotency_keys", "warehouse_transfers"])
            nyalakan_lagi()
            z = lihat(c)
            r = [call(m, p, b, **kw)[0] for _ in range(2)]
            y = lihat(c)
            ok = all(not x["menggantung"] and not x["niat"] and not [t for t in x["pindahan"] if t[0] != "cancelled"] and not [q for q in x["roll"] if q[3] == "reserved"] for x in (z, y))
            buruk += not ok
            print(f"{'OK ' if ok else 'BURUK'} urung k={k} {log[k - 1]} → {[t[0] for t in z['pindahan']]} {z['menggantung']} dikirim lagi {r} {[t[0] for t in y['pindahan']]} {y['menggantung']} {y['niat']}", flush=True)
    print(f"== terhenti lalu dipakai: {'LULUS' if not buruk else str(buruk) + ' BURUK'}")
    return buruk


LANGKAH = {
    "buat": (bahan, buat()),
    "buat_pilih": (bahan, buat(roll=lambda c: [r["id"] for r in rolls(c)][:2])),
    "buat_pesanan": (lambda: bahan(True), buat(so=True, roll=lambda c: [r["id"] for r in rolls(c, status={"$in": ["reserved", "committed"]})])),
    "buat_dua_pt": (lambda: bahan(dua=True), buat(dua=True, roll=lambda c: [r["id"] for r in rolls(c)])),
    "setujui": (dibuat, lambda c: ("POST", f"/transfers/{c['t']}/approve", {"approved_by": "u"})),
    "kirim": (lambda: status(dibuat(so=True), "approved", "picking", "staging"), lambda c: ("POST", f"/transfers/{c['t']}/status", {"status": "dispatched", "updated_by": "u"})),
    "terima": (di_jalan, terima),
    "terima_pesanan": (lambda: di_jalan(so=True), terima),
    "sebagian": (lambda: di_jalan(so=True), lambda c: terima(c, 1)),
    "rusak": (di_jalan, lambda c: terima(c, 1, "damaged")),
    "hilang": (di_jalan, lambda c: ("POST", f"/transfers/{c['t']}/exceptions", {"kind": "missing", "roll_id": ikut(c)[0], "reason": "tidak ada di truk"})),
    "kembalikan": (dilaporkan, lambda c: ("POST", f"/transfers/{c['t']}/exceptions/{c['exc']}/resolve", {"action": "return_to_source", "reason": "ketemu di gudang asal"})),
    "kembalikan_pesanan": (lambda: dilaporkan(so=True), lambda c: LANGKAH["kembalikan"][1](c)),
    "tiba_juga": (lambda: dilaporkan(so=True), terima),      # dilaporkan tidak tiba, lalu ternyata tiba
    "tolak": (dibuat, lambda c: ("POST", f"/transfers/{c['t']}/reject", {"rejected_by": "u", "reason": "belum perlu"})),
    "batal": (lambda: status(dibuat(), "approved", "picking"), hapus("salah+gudang")),
    "batal_pesanan": (lambda: status(dibuat(so=True), "approved"), hapus("salah+gudang")),
    "batal_jalan": (di_jalan, hapus("tidak+jadi+dikirim")),
    "pulang": (pulang, terima),
    "batalkan": (lambda: terhenti(), lambda c: ("POST", f"/finance/posting-failures/niat_transaksi/{c['niat']}/batalkan", {})),
    "lepas_di_jalan": (di_jalan_selesai, lambda c: ("POST", "/transfers/roll-tertahan/lepas", {"roll_ids": ikut(c), "reason": "terlihat di rak asal"})),
    "lepas_tertahan": (yatim, lambda c: ("POST", "/transfers/roll-tertahan/lepas", {"roll_ids": [r["id"] for r in rolls(c)][:2], "reason": "masih di rak"})),
}


def aksi(nama):
    def f(c):
        m, p, b = LANGKAH[nama][1](c)
        return m, p, b, {"key": f"pg{nama}{c['pid']}", **({"u": "whadmin"} if nama == "buat_dua_pt" else {})}      # petugas gudang lintas PT
    return f


def lihat(c):
    ts = list(mdb.warehouse_transfers.find({"items.product_id": c["pid"]}))
    so = mdb.sales_orders.find_one({"id": c["so"] or "-"}) or {}
    g = {ASAL: "asal", TUJUAN: "tujuan"}
    return {
        "pindahan": sorted((t["status"], sum(len(i.get("rolls") or []) for i in t["items"]), sum(x.get("result") in ("received", "damaged", "hold") for e in t.get("receipt_events") or [] for x in e["results"]),
                            sorted((e["kind"], e["status"]) for e in t.get("exceptions") or []), "saga_lock" in t) for t in ts),
        "roll": sorted((r["owner_entity_id"][-4:], g[r["warehouse_id"]], r["length_remaining"], r["status"], (r.get("reserved_ref") or {}).get("type") or "",
                        bool(r.get("transfer_ref"))) for r in rolls(c)),
        "saldo": sorted((g[b["warehouse_id"]], b["owner_entity_id"][-4:], *(round(b.get(k) or 0, 2) for k in ("available_qty", "reserved_qty", "committed_qty", "in_transit_qty", "on_hand_qty")))
                        for b in mdb.inventory_balances.find({"product_id": c["pid"]}) if any(b.get(k) for k in ("available_qty", "reserved_qty", "committed_qty", "in_transit_qty", "on_hand_qty"))),
        "mutasi": sorted((m["movement_type"], g[m["warehouse_id"]], m["quantity"]) for m in mdb.inventory_movements.find({"product_id": c["pid"], "movement_type": {"$regex": "^transfer"}})),
        "alokasi": sorted((g[a["warehouse_id"]], a["quantity"], len(a.get("rolls") or [])) for a in so.get("allocations") or []),
        "tugas": sorted((g[x["warehouse_id"]], x["quantity"], x["status"]) for x in mdb.wms_tasks.find({"order_id": c["so"] or "-", "status": {"$ne": "cancelled"}})),
        "niat": sorted(n["gl_status"] for n in mdb.niat_transaksi.find({"doc_id": {"$in": [t["id"] for t in ts] + [c.get("t") or "-"]}, "gl_status": {"$in": ["pending", "failed"]}})),
        "menggantung": periksa(c)}


def periksa(c):
    """Aturan yang harus selalu benar, apa pun yang terjadi di tengahnya. → [pelanggaran]"""
    b = []
    if jumlah(c) != c["awal"]:
        b.append(f"jumlah atau nilai stok per PT berubah: {c['awal']} → {jumlah(c)}")
    for r in rolls(c):
        for ref in (r.get("reserved_ref") or {}, r.get("transfer_ref") or {}):
            if ref.get("type") == "wh_transfer":
                t = mdb.warehouse_transfers.find_one({"id": ref["id"]})
                if not t or t["status"] in MATI_PINDAH:
                    b.append(f"roll {r['length_remaining']} {r['status']} ditahan pindahan {'yang tidak ada' if not t else t['status']}")
        if r["status"] == "in_transit_transfer" and not any((r.get(k) or {}).get("type") == "wh_transfer" for k in ("reserved_ref", "transfer_ref")):
            b.append(f"roll {r['length_remaining']} di jalan tanpa pindahan")
        if (r.get("reserved_ref") or {}).get("type") == "sales_order":
            so = mdb.sales_orders.find_one({"id": r["reserved_ref"]["id"]})
            if so["status"] == "cancelled":
                b.append(f"roll {r['length_remaining']} {r['status']} masih dipegang pesanan batal")
            elif so["status"] in ("confirmed", "picking") and r["status"] == "reserved":
                b.append(f"roll {r['length_remaining']} pesanan yang sudah dilepas turun menjadi reserved")
    b += _isi_dokumen(c)
    for w in (ASAL, TUJUAN):
        for pt in c["awal"]:
            di = rolls(c, warehouse_id=w, owner_entity_id=pt)
            s = mdb.inventory_balances.find_one({"product_id": c["pid"], "warehouse_id": w, "owner_entity_id": pt}) or {}
            for st, k in (("available", "available_qty"), ("committed", "committed_qty")):
                n = round(sum(r["length_remaining"] - float(r.get("length_reserved") or 0) for r in di if r["status"] == st), 2)
                if abs(n - float(s.get(k) or 0)) > 0.01:
                    b.append(f"saldo {k} {'asal' if w == ASAL else 'tujuan'} {s.get(k) or 0}, rollnya {n}")
    if mdb.journal_entries.count_documents({"source_id": {"$regex": f"{c.get('t') or c['pid']}"}}):
        b.append("ada jurnal")
    return b


def _isi_dokumen(c):
    """Roll yang tertulis di pindahan memang ada di tempat yang dikatakan statusnya, dan yang di jalan bermutasi keluar sekali."""
    b, satu = [], {r["id"]: r for r in rolls(c)}
    for t in mdb.warehouse_transfers.find({"items.product_id": c["pid"]}):
        for x in (x for i in t["items"] for x in i.get("rolls") or []):
            r = satu.get(x["roll_id"])
            if not r:
                continue
            tiba, pulang = (r.get("last_transfer") or {}).get("ref_id") == t["id"], (r.get("returned_from_transfer") or {}).get("ref_id") == t["id"]
            memegang = t["id"] in ((r.get("reserved_ref") or {}).get("id"), (r.get("transfer_ref") or {}).get("id"))
            jalan = r["status"] == "in_transit_transfer" and memegang
            benar = {"waiting_approval": memegang, "approved": memegang, "picking": memegang, "staging": memegang, "dispatched": jalan or pulang,
                     "returning": jalan or tiba, "partially_received": jalan or tiba or pulang, "completed": tiba or pulang, "returned": pulang}.get(t["status"], not jalan)
            if not benar and not (t["status"] in ("waiting_approval", "approved", "picking", "staging") and t.get("sales_order_id")):    # pesanannya boleh batal sebelum dikirim
                b.append(f"{t['status']}: roll {x['length']} tidak di tempatnya ({r['status']})")
            keluar, balik = ([m for m in mdb.inventory_movements.find({"roll_id": x["roll_id"], "movement_type": j}) if t["id"] in m["id"] or t["code"] in str(m["source_document"])]
                             for j in ("transfer_out", "transfer_cancelled"))
            if len(keluar) != (jalan or tiba or pulang) and t["status"] not in ("returning", "cancelled") or len(balik) != bool(pulang):
                b.append(f"{t['status']}: roll {x['length']} mutasi keluar {len(keluar)}, balik {len(balik)}")
    return b


def mati():
    buruk = 0
    for nama in PILIH or LANGKAH:
        c = LANGKAH[nama][0]()
        m, p, b, kw = aksi(nama)(c)
        r, z = call(m, p, b, **kw), lihat(c)
        if r[0] != 200 or z["menggantung"]:      # tanpa mati pun sudah harus benar
            print(f"BURUK {nama} tanpa mati: {r[0]} {'' if r[0] == 200 else pendek(r[1], 200)} {z['menggantung']}", flush=True)
            buruk += 1
        buruk += bool(tiap_titik(f"pindah {nama}", LANGKAH[nama][0], aksi(nama), lihat, N))
    return buruk


def balap():
    buruk = 0
    for nama in PILIH or LANGKAH:
        c = LANGKAH[nama][0]()
        m, p, b, kw = aksi(nama)(c)
        r = call(m, p, b, **kw)
        if r[0] != 200:
            print(f"BURUK balap {nama}: dasar gagal {r[0]} {pendek(r[1], 300)}", flush=True)
            buruk += 1
            continue
        utuh = lihat(c)
        for jeda in (-0.25, -0.06, -0.02, 0.0, 0.02, 0.06, 0.25):
            c, h = LANGKAH[nama][0](), {}
            m, p, b, _ = aksi(nama)(c)

            def kirim(i, u, tunda):
                time.sleep(max(tunda, 0))
                h[i] = call(m, p, b, u=kw.get("u") or u, key=f"{'sama' if nama.startswith('buat') else i}{c['pid']}")    # noqa: B023
            ts = [threading.Thread(target=kirim, args=(0, "admin", -jeda)), threading.Thread(target=kirim, args=(1, "admin", jeda))]
            [t.start() for t in ts]
            [t.join() for t in ts]
            h[2] = call(m, p, b, u=kw.get("u") or "admin", key=f"{'sama' if nama.startswith('buat') else 'tiga'}{c['pid']}")
            z = lihat(c)
            ok = z == utuh and 200 in (h[0][0], h[1][0]) and all(x[0] < 500 for x in h.values())
            buruk += not ok
            if not ok:
                print(f"BURUK {nama} jeda={jeda:+.2f} {[x[0] for x in h.values()]} {pendek({k: (z[k], utuh[k]) for k in utuh if z[k] != utuh[k]}, 500)}", flush=True)
        print(f"== balap {nama}: jawaban {[x[0] for x in h.values()]}, pelanggaran {utuh['menggantung']}", flush=True)
        buruk += bool(utuh["menggantung"])
    print(f"== balap: {'LULUS' if not buruk else str(buruk) + ' BURUK'}")
    return buruk


def selesaikan(c):
    """Pindahannya diteruskan orang gudang sampai selesai, menuruti yang dikatakan layarnya. → jawaban tiap tombol, status akhir"""
    h = []
    for _ in range(7):
        t = mdb.warehouse_transfers.find_one({"id": c["t"]})
        lanjut = {"waiting_approval": "approved", "approved": "picking", "picking": "staging", "staging": "dispatched"}.get(t["status"])
        if t["status"] in ("dispatched", "partially_received", "returning"):
            r = post(f"/transfers/{c['t']}/receive", terima(c)[2])
            h.append((t["status"], r[0], [x["result"] for x in r[1].get("results") or []] if r[0] == 200 else pendek(r[1], 160)))
            if r[0] != 200 or not [x for x in r[1]["results"] if x["result"] == "received"]:
                break
            continue
        if not lanjut:
            break
        r = post(f"/transfers/{c['t']}/approve", {"approved_by": "u"}) if lanjut == "approved" else post(f"/transfers/{c['t']}/status", {"status": lanjut, "updated_by": "u"})
        h.append((lanjut, r[0], "" if r[0] == 200 else (r[1].get("detail") or {}).get("message") or pendek(r[1], 160)))
        if r[0] == 409 and "Batalkan pindahannya" in pendek(r[1], 400):
            r = call("DELETE", f"/transfers/{c['t']}?reason=pesanannya+batal")
            h.append(("batalkan", r[0], ""))
        elif r[0] != 200:
            break
    return h, mdb.warehouse_transfers.find_one({"id": c["t"]})["status"]


def _kejadian(c, apa):
    if apa == "tukar":      # Admin Sales mengganti satu roll pesanan yang sedang ikut pindah
        a, b_, bebas = [q for q in rolls(c) if q["length_remaining"] == 30] + [q for q in rolls(c) if q["length_remaining"] == 40]
        a = next((q for q in (a, b_) if q["status"] != "in_transit_transfer"), a)      # yang sudah tiba dipertahankan
        r = post(f"/sales-orders/{c['so']}/items/{c['pid']}/reallocate", {"roll_lines": [{"roll_id": a["id"], "take_qty": 30}, {"roll_id": bebas["id"], "take_qty": 30}]})
    elif apa == "lepas semua roll":      # pesanannya tetap ada sebagai Pending (PP-28)
        r = post(f"/sales-orders/{c['so']}/items/semua/release-rolls", {"roll_ids": [], "reason": "toko menunda"}, key="l" + c["so"])
    else:
        r = post(f"/sales-orders/{c['so']}/cancel", {"reason": "toko batal pesan"}, key="b" + c["so"])
    return r[0], pendek(r[1].get("detail") or "", 200) if r[0] != 200 else mdb.sales_orders.find_one({"id": c["so"]})["status"]


def batal():
    buruk = 0
    tahap = {"waiting_approval": (), "approved": ("approved",), "staging": ("approved", "picking", "staging"), "dispatched": ("approved", "picking", "staging", "dispatched"), "diterima sebagian": ("approved", "picking", "staging", "dispatched")}
    for apa, k in (("batal", {"so": True}), ("batal, ada roll lain", {"so": True, "campur": True}), ("tukar", {"so": True, "lepas": False}), ("lepas semua roll", {"so": True, "lepas": False})):
        for nama, ke in tahap.items():
            if PILIH and nama not in PILIH and apa.split(",")[0] not in PILIH:
                continue
            c = status(dibuat(**k), *ke)
            if nama == "diterima sebagian":
                wajib(post(f"/transfers/{c['t']}/receive", terima(c, 1)[2]), "terima satu")
            r = _kejadian(c, apa.split(",")[0])
            a = lihat(c)
            h, akhir = selesaikan(c)
            z = lihat(c)
            ada = sum(x[1] == "tujuan" for x in z["roll"])
            isi_benar = akhir == "cancelled" and not ada or akhir == "completed" and ada == len(ikut(c))      # "Selesai" = sebanyak itu yang pindah
            boleh = r[0] == 200 or apa == "tukar" and r[0] == 409
            so = mdb.sales_orders.find_one({"id": c["so"]})      # yang dipegang pesanannya = yang tertulis di alokasinya, tidak lebih dari pesanannya
            pegang = sum(q["length_remaining"] for q in rolls(c) if (q.get("reserved_ref") or {}).get("id") == c["so"])
            pegang += sum(x["qty"] for q in rolls(c) for x in q.get("length_reservations") or [] if x["ref"]["id"] == c["so"])      # yang belum dipotong
            isi_benar = isi_benar and abs(pegang - (sum(a["quantity"] for a in so.get("allocations") or []) if so["status"] != "cancelled" else 0)) < 0.01 and pegang <= 60
            ok = boleh and not z["menggantung"] and isi_benar and not z["niat"]
            buruk += not ok
            print(f"{'OK ' if ok else 'BURUK'} {apa} saat {nama}: {r}\n      sesudah: roll {[x[1:] for x in a['roll']]} {a['menggantung']}\n      diteruskan: {h} → {akhir}\n      akhir: roll {[x[1:] for x in z['roll']]} "
                  f"alokasi {z['alokasi']} {z['menggantung']}", flush=True)
    print(f"== pesanannya berubah di tengah: {'LULUS' if not buruk else str(buruk) + ' BURUK'}")
    return buruk


if __name__ == "__main__":
    sys.exit(bool({"mati": mati, "balap": balap, "batal": batal, "dipakai": dipakai}[MODE]()))
