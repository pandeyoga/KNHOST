"""Satu roll satu pemegang (PP-06), lewat API sungguhan.
    pemegang_roll.py balap [pintu …] [n]    tiap pasangan pintu berebut satu roll yang sama dari dua proses server, jeda -250..+250 ms (n jeda; 9 = -60..+300 ms untuk pintu yang lama berpikir sebelum
                                            mengambil rollnya, yaitu pesanan)
    pemegang_roll.py urut  [pintu …]        pasangan yang sama satu sesudah yang lain: kalimat penolakannya dicetak
    pemegang_roll.py qc                     dua petugas QC dengan SPK masing-masing atas satu roll
    pemegang_roll.py mati  [langkah …] [n]  server mati sebelum tiap tulisan, menyala lagi, ditekan lagi
Pintu: pesanan pesanan_roll sisihkan tahan perbaikan retur_beli pindah makloon produksi bs karung contoh hapus_bs opname lot mutu
Langkah: produksi retur_ajukan retur_tolak perbaikan_qc lot_pisah tahan_pesanan lepas_lama tahan lepas gagal_qc hapus_ajukan hapus_tolak bs_hapus karung perbaikan_mutu
Sesudah tiap percobaan diperiksa: paling banyak satu pemegang (penilaian yang sama dengan `cek_data_2026_12_29_roll_dua_pemegang.py`), yang dijawab
berhasil memang memegang rollnya, jumlah dan nilai stok per PT tetap, dan saldo gudang = rollnya."""
import importlib.util
import itertools
import sys
import threading
import time
from pathlib import Path

from alur import *  # noqa: F403
from mati import Server, kini, pendek, tiap_titik
from versi_warna_utuh import GUDANG, PT, TOKO, konfirmasi, pesan, uid, warna

MODE, sisa_arg = sys.argv[1], sys.argv[2:]
N = next((int(x) for x in sisa_arg if x.isdigit()), 0)
PILIH = [x for x in sisa_arg if not x.isdigit()]
TUJUAN = "wh_441aa26b1956"
ALASAN = "Sobek di pinggir, dilihat di rak"
_s = importlib.util.spec_from_file_location("cek_roll", Path(__file__).resolve().parents[1] / "cek_data_2026_12_29_roll_dua_pemegang.py")
cek = importlib.util.module_from_spec(_s)
_s.loader.exec_module(cek)
TOKO_LAIN = mdb.customers.find_one({"id": {"$ne": TOKO}, "entity_id": PT, "status": "active"}) or mdb.customers.find_one({"id": {"$ne": TOKO}, "status": "active"})
PEMASOK = mdb.suppliers.find_one({"status": "active", "kind": {"$nin": ["service", "non_product"]}})


def bahan(panjang=(50,), jadi=False):
    pid = warna((1, PT, list(panjang)))[1]
    for lot in mdb.inventory_rolls.distinct("lot_id", {"product_id": pid}):
        isi = [r["length_remaining"] for r in mdb.inventory_rolls.find({"lot_id": lot})]
        mdb.inventory_lots.insert_one({
            "roll_count": len(isi), "active_roll_count": len(isi), "qty_initial": sum(isi), "qty_remaining": sum(isi), "qty_available": sum(isi), "status_breakdown": {"available": sum(isi)},
            "id": lot, "lot_number": lot, "product_id": pid, "owner_entity_id": PT, "warehouse_id": GUDANG, "source": "manual", "lot_status": "released",
                                       "dye_lot": lot, "parent_lot_ids": [], "child_lot_ids": [], "legacy_lot_codes": [], "created_at": kini(), "updated_at": kini()})
    c = {"pid": pid, "roll": [r["id"] for r in mdb.inventory_rolls.find({"product_id": pid}).sort("length_remaining", -1)], "dok": {}, "jadi": ""}
    if jadi:
        c["jadi"] = warna((1, PT, []))[1]
    c["awal"] = jumlah(c)
    return c


def jumlah(c):
    q = n = 0
    for r in mdb.inventory_rolls.find({"product_id": {"$in": [c["pid"], c["jadi"] or "-"]}}):
        q, n = q + r["length_remaining"], n + r["length_remaining"] * (r.get("unit_cost") or 0)
    return round(q, 2), round(n, 1)


# ── pintu: penyiapan (dokumennya sudah ada) → permintaan yang berebut rollnya ───────────────────────────────────────
def p_pesanan(c):
    t = mdb.customers.find_one({"id": TOKO})
    return "POST", "/sales-orders", {"customer_id": TOKO, "shipping_address_id": t["addresses"][0]["id"], "entity_id": PT, "payment_term_code": "NET30", "delivery_date": hari(3),
                                     "allow_backorder": False, "items": [{"product_id": c["pid"], "quantity": 50, "unit": "yard"}]}


def p_pesanan_roll(c):
    m, p, b = p_pesanan(c)
    b["items"][0].update({"purchase_mode": "roll", "roll_lines": [{"roll_id": c["roll"][0], "take_qty": 50}], "qty_rolls": 1})
    return m, p, b


def p_perbaikan(c):
    c["dok"]["perbaikan"] = d = wajib(post("/repair-orders", {"kind": "perbaikan", "partner_type": "internal", "roll_ids": [c["roll"][0]], "notes": "uji"}), "perbaikan")
    return "POST", f"/repair-orders/{d['id']}/send", {}


def isi_retur(c, ids=None):
    ids = ids or [c["roll"][0]]
    return {"supplier_id": PEMASOK["id"], "warehouse_id": GUDANG, "entity_id": PT, "submit_now": True, "supplier_flow": True, "reason": "Kain cacat", "items": [
        {"product_id": c["pid"], "quantity": 50 * len(ids), "unit": "yard", "price": 4000, "reason": "cacat", "roll_ids": ids}]}


def p_makloon(c):
    mk = mdb.makloons.find_one({"status": "active"}) or mdb.makloons.find_one({})
    keluar = warna((1, PT, []))[1]
    mdb.product_templates.update_many({"id": {"$in": mdb.products.distinct("template_id", {"id": {"$in": [c["pid"], keluar]}})}}, {"$set": {"restock_source": {"mode": "both"}}})
    d = wajib(post("/makloon-orders", {
        "route_reason": "uji", "mode": "process_only", "material_product_id": c["pid"], "material_qty": 50, "material_unit": "yard", "from_warehouse_id": GUDANG,
        "target_warehouse_id": GUDANG, "entity_id": PT, "manual_material_reason": "uji", "notes": "uji", "steps": [{
            "process_type": "celup", "stage_code": "celup", "makloon_id": mk["id"], "input_product_id": c["pid"], "output_product_id": keluar, "input_qty": 50,
            "tariff_basis": "yard", "tariff_rate": 500}]}), "makloon")
    mdb.material_reservations.update_many({"ref_id": d["id"]}, {"$set": {"status": "released"}})      # cadangannya bukan yang diuji: rollnya masih bebas
    mdb.inventory_rolls.update_one({"id": c["roll"][0]}, {"$set": {"length_reservations": [], "length_reserved": 0}})
    mdb.inventory_balances.update_one({"product_id": c["pid"], "warehouse_id": GUDANG}, {"$set": {"available_qty": 50.0, "reserved_qty": 0}})
    c["dok"]["makloon"] = d
    return "POST", f"/makloon-orders/{d['id']}/issue", {"step_seq": 1, "from_warehouse_id": GUDANG, "roll_ids": [c["roll"][0]], "deviation_reason": "uji"}


def wo(c, rencana=50):
    c["jadi"] = c["jadi"] or warna((1, PT, []))[1]
    c["wo"] = uid("wo")
    mdb.mfg_work_orders.insert_one({
        "id": c["wo"], "wo_number": c["wo"].upper(), "entity_id": PT, "warehouse_id": GUDANG, "status": "released", "planned_qty": rencana, "output_product_id": c["jadi"],
        "output_name": "Kain jadi", "output_unit": "yard", "overhead_per_unit": 0, "created_at": kini(),
        "bom_components": [{"material_product_id": c["pid"], "sku": "BHN", "name": "Bahan", "unit": "yard", "qty_per_unit": 1}]})
    return c


def p_produksi(c):
    wo(c)
    return "POST", f"/production/work-orders/{c['wo']}/complete", {"hasil": [50], "bahan": [{"material_product_id": c["pid"], "roll_ids": [c["roll"][0]]}]}


def p_opname(c):
    """Roll yang tidak ketemu saat opname; yang diperebutkan adalah persetujuannya. Potret opnamenya dipersempit ke barang percobaan ini."""
    d = wajib(post("/cycle-count/sessions", {"warehouse_id": GUDANG, "name": uid("opn")}), "opname")
    j = f"/cycle-count/sessions/{d['id']}"
    rs = [mdb.inventory_rolls.find_one({"id": r}) for r in c["roll"]]
    mdb.cycle_count_sessions.update_one({"id": d["id"]}, {"$set": {"mode": "roll", "roll_count": {
        "node_id": "", "node_label": "Barang percobaan", "bin_ids": [], "snapshot_at": kini(), "owners": None, "scans": [], "duplicates": 0,
        "expected": [{"roll_id": r["id"], "roll_no": r.get("roll_no"), "product_id": r["product_id"], "owner_entity_id": r["owner_entity_id"], "bin_id": r.get("bin_id"),
                      "qty": r["length_remaining"], "unit": r.get("unit"), "status": r["status"]} for r in rs],
        "missing_recounts": {r["id"]: {"by": "Uji", "at": kini(), "note": ""} for r in rs}}}})
    wajib(post(f"{j}/submit"), "kirim")
    c["dok"]["opname"] = d
    return "POST", f"{j}/approve", {"reason": ALASAN}


def _toko(c):
    """Toko yang berbeda tiap kali: dua penyisihan pada roll yang sama memang berebut."""
    c["toko"] = c.get("toko", 0) + 1
    return (TOKO_LAIN["id"], TOKO)[(c["toko"] - 1) % 2]


def p_lot(c):
    d = wajib(post("/lots", {"product_id": c["pid"], "owner_entity_id": PT, "warehouse_id": GUDANG, "note": "lot uji"}), "lot")
    c["dok"]["lot"] = d
    return "POST", f"/lots/{d['id']}/rolls", {"roll_ids": [c["roll"][0]], "reason": "Shade lebih tua"}


def p_contoh(c):
    """Memotong contoh 2 yard: rollnya berkurang dan tetap di gudang."""
    so, t = uid("so"), uid("tsk")
    mdb.sales_orders.insert_one({
        "id": so, "number": f"SO/{so}", "entity_id": PT, "customer_id": TOKO, "customer_name": "Toko", "status": "confirmed", "has_sample": True, "sample_billing": "paid",
        "sample_payment_status": "approved", "sample_payment_approved_amount": 100000, "tax_override": "non_ppn", "total_amount": 100000.0, "grand_total": 100000.0,
        "items": [{"product_id": c["pid"], "quantity": 2, "unit": "yard", "base_quantity": 2, "base_unit": "yard", "is_sample": True, "price": 50000.0, "unit_price": 50000.0,
                   "subtotal": 100000.0}], "allocations": [], "backorders": [], "timeline": [], "pending_approvals": [], "payments": [], "created_at": kini()})
    mdb.wms_tasks.insert_one({
        "id": t, "flow_type": "outbound", "source_type": "sales_order", "task_subtype": "sample_cut", "status": "created", "order_id": so, "order_number": so, "product_id": c["pid"],
        "quantity": 2, "picked_qty": 0.0, "shipped_qty": 0.0, "unit": "yard", "entity_id": PT, "warehouse_id": GUDANG, "scan_log": [], "created_at": kini()})
    return "POST", f"/outbound/tasks/{t}/cut-sample", {"roll_id": c["roll"][0], "actual_length": 2}


def p_hapus_bs(c, kunci=""):
    mdb.inventory_rolls.update_many({"id": {"$in": c["roll"]}}, {"$set": {"grade": "BS"}})
    return "POST", "/bs/penghapusan", {"roll_ids": c["roll"], "alasan": ALASAN, "entity_id": PT, "kunci": kunci or uid("k")}


def p_karung(c, kunci=""):
    jenis = mdb.products.find_one({"sku": "BSK-CAMPUR"})
    return "POST", "/bs/turunkan", {"roll_ids": [c["roll"][0]], "hasil": "karung", "alasan": ALASAN, "kunci": kunci or uid("k"), "warehouse_id": GUDANG, "karung": [{"berat_kg": 12, "product_id": jenis["id"]}]}


PINTU = {
    "karung": p_karung, "contoh": p_contoh, "hapus_bs": p_hapus_bs,
    "mutu": lambda c: ("POST", f"/inventory/rolls/{c['roll'][0]}/grade-override", {"grade": "B", "reason": ALASAN}),      # PP-17
    "pesanan": p_pesanan, "pesanan_roll": p_pesanan_roll, "perbaikan": p_perbaikan, "makloon": p_makloon, "produksi": p_produksi, "opname": p_opname, "lot": p_lot,
    "sisihkan": lambda c: ("POST", f"/inventory/rolls/{c['roll'][0]}/earmark", {"ref_type": "customer", "ref_id": _toko(c), "note": "uji"}),
    "tahan": lambda c: ("POST", f"/inventory/rolls/{c['roll'][0]}/hold", {"reason": ALASAN}),
    "retur_beli": lambda c: ("POST", "/purchase-returns", isi_retur(c)),
    "pindah": lambda c: ("POST", "/transfers", {"source_warehouse_id": GUDANG, "dest_warehouse_id": TUJUAN, "items": [{"product_id": c["pid"], "qty": 0, "roll_ids": [c["roll"][0]]}],
                                                "owner_entity_id": PT, "notes": "uji"}),
    "bs": lambda c: ("POST", "/bs/turunkan", {"roll_ids": [c["roll"][0]], "hasil": "roll", "alasan": ALASAN, "kunci": uid("k")}),
}
#: Bukan pemegang: mencatat keadaan rollnya, jadi boleh berhasil bersama pemegang lain selama hasilnya tetap satu pemegang.
MENCATAT = {"tahan", "lot", "bs", "contoh", "mutu"}


def pemegang(c):
    r = mdb.inventory_rolls.find_one({"id": c["roll"][0]}, {"_id": 0})
    so = {x["id"]: x.get("customer_id") or "" for x in mdb.sales_orders.find({"items.product_id": c["pid"]}, {"id": 1, "customer_id": 1})}
    return r, [(g, [p["jenis"] for p in isi]) for g, isi in cek.nilai(r, so, {})]


def retur_pas(c):
    """Retur beli tidak lebih panjang dari roll yang ditahannya, dan nilainya sebesar itu."""
    d = mdb.purchase_returns.find_one({"items.product_id": c["pid"], "status": "pending_approval"}) or {"items": []}
    r = mdb.inventory_rolls.find_one({"id": c["roll"][0]})
    return all(i["quantity"] <= r["length_remaining"] + 0.01 and abs(i["subtotal"] - i["quantity"] * i["price"]) < 1 for i in d["items"])


def memegang(c, pintu, jawab):
    """Yang dijawab berhasil memang mendapat rollnya, atau pesanannya sudah memberi tahu bahwa barangnya menunggu."""
    r = mdb.inventory_rolls.find_one({"id": c["roll"][0]})
    ref = (r.get("reserved_ref") or {}).get("id")
    if pintu in ("pesanan", "pesanan_roll"):
        so = mdb.sales_orders.find_one({"id": jawab.get("id")}) or {}
        return ref == so.get("id") or not sum(a.get("quantity") or 0 for a in so.get("allocations") or [])
    return {"sisihkan": lambda: bool((r.get("earmarked_for") or {}).get("id")) or r["status"] != "available", "perbaikan": lambda: bool(r.get("repair_open")),
            "retur_beli": lambda: (r.get("supplier_return_ref") or {}).get("id") == jawab.get("id"), "pindah": lambda: (r.get("reserved_ref") or {}).get("type") == "wh_transfer",
            "makloon": lambda: r["status"] == "subcon", "produksi": lambda: r["status"] == "consumed", "opname": lambda: r["length_remaining"] == 0,
            "karung": lambda: r["status"] == "consumed" and not r.get("unit_cost"), "hapus_bs": lambda: bool(r.get("bs_hapus_id")),
            }.get(pintu, lambda: True)()


def salah(c, hasil):
    """`hasil` = {pintu: (kode, jawaban)} → pelanggaran."""
    b, (r, bentrok) = [], pemegang(c)
    # opname yang selesai tanpa mengeluarkan rollnya (dipegang dokumen lain, sudah berubah, atau diminta dihitung lagi) tidak mengambilnya
    keluar = lambda j: any((m.get("adjustment") or {}).get("status") == "applied" for m in j.get("missing") or [])  # noqa: E731
    jadi = [p for p, h in hasil.items() if h[0] in (200, 201) and (p.split("#")[0] != "opname" or keluar(h[1]))]
    b += [f"{g}: {j}" for g, j in bentrok]
    siapa = [p.split("#")[0] for p in jadi]
    if len([p for p in siapa if p not in MENCATAT]) > 1 and not (set(siapa) == {"sisihkan", "pindah"} and (r.get("earmarked_for") or {}).get("id")):   # sisihan ikut pindah gudang
        b.append(f"dua pemegang berhasil: {jadi}")
    b += [f"{p} dijawab berhasil tetapi tidak memegang rollnya" for p in jadi if not memegang(c, p.split("#")[0], hasil[p][1])]
    b += [f"{p} galat server {pendek(h[1], 200)}" for p, h in hasil.items() if h[0] >= 500 or h[0] == 0]
    q, n = jumlah(c)
    harap = (0.0, 0.0) if {"opname", "karung"} & set(siapa) else c["awal"]
    if {"karung", "contoh"} <= set(siapa):
        harap = (2.0, n)               # potongan contohnya tetap ada
    if {"bs", "contoh"} & set(siapa):
        harap = (harap[0], n)          # menurunkan ke BS memang menurunkan nilainya, dengan jurnalnya sendiri; potongan contoh membawa nilainya
    pegang = next((h.get("at", "") for h in reversed(r.get("status_history") or []) if h.get("status") in ("reserved", "subcon", "wip")), "")
    if "mutu" in siapa and pegang and (r.get("grade_history") or [{}])[-1].get("changed_at", "") > pegang:
        b.append("mutunya dikoreksi sesudah rollnya dipegang dokumen lain")
    if r.get("bs_hapus_id") and r.get("grade") != "BS":
        b.append("diajukan hapus padahal bukan BS lagi")
    if "retur_beli" in siapa and not retur_pas(c):
        b.append("retur beli lebih panjang dari roll yang ditahannya")
    if (q, n) != harap:
        b.append(f"jumlah atau nilai {c['awal']} → {(q, n)}")
    s = mdb.inventory_balances.find_one({"product_id": r["product_id"], "warehouse_id": GUDANG, "owner_entity_id": PT}) or {}
    bebas = 0 if r["status"] != "available" else r["length_remaining"] - float(r.get("length_reserved") or 0)
    if "contoh" in siapa:
        bebas = sum(x["length_remaining"] for x in mdb.inventory_rolls.find({"product_id": r["product_id"], "status": "available"}))
    if abs(float(s.get("available_qty") or 0) - bebas) > 0.01:
        b.append(f"saldo tersedia {s.get('available_qty')} padahal rollnya {bebas}")
    return b


def pasangan():
    nama = [p for p in PINTU if not PILIH or p in PILIH or len(PILIH) == 1]
    return [x for x in itertools.combinations_with_replacement(nama, 2) if (not PILIH or (set(x) <= set(PILIH) if len(PILIH) > 1 else PILIH[0] in x))
            and not (x[0] == x[1] and x[0] in ("lot", "bs"))]


def siap(a, b):
    c = bahan()
    return c, PINTU[a](c), PINTU[b](c)


def urut():
    buruk = 0
    for a, b in pasangan():
        for x, y in {(a, b), (b, a)}:
            c, *_ = [bahan()]
            kerja = {x: PINTU[x](c)}
            kerja[y if y != x else y + "#2"] = PINTU[y](c)
            hasil = {}
            for nama, (m, p, isi) in kerja.items():
                hasil[nama] = call(m, p, isi, key=uid("k"))
            m = salah(c, hasil)
            buruk += bool(m)
            k = list(hasil.values())[1]
            print(f"{'BURUK' if m else 'OK '} {x} lalu {y}: {[h[0] for h in hasil.values()]} {m or ''} {[pendek(h[1].get('detail') if isinstance(h[1], dict) else h[1], 230) for h in hasil.values() if h[0] not in (200, 201)] or ''}", flush=True)
    print(f"== urut: {'LULUS' if not buruk else str(buruk) + ' BURUK'}")
    return buruk


def balap():
    get("/")      # server penyiap dan masuknya dinyalakan di benang utama: anak `fork` ikut mati bersama benang yang melahirkannya
    buruk, dua = 0, [Server(), Server()]
    jeda = {0: (-0.25, -0.06, -0.02, 0.0, 0.02, 0.06, 0.25), 3: (-0.02, 0.0, 0.02), 5: (-0.06, -0.02, 0.0, 0.02, 0.06), 9: (-0.06, 0.0, 0.04, 0.08, 0.12, 0.16, 0.2, 0.25, 0.3)}.get(N, (0.0,) * N)
    for a, b in pasangan():
        macam, jelek = {}, 0
        for d in jeda:
            c, ka, kb = siap(a, b)
            hasil, na, nb = {}, a, b if b != a else b + "#2"

            def kirim(i, nama, isi, tunda, hasil=hasil):
                time.sleep(max(tunda, 0))
                hasil[nama] = dua[i](*isi, key=uid("k"))
            ts = [threading.Thread(target=kirim, args=(0, na, ka, -d)), threading.Thread(target=kirim, args=(1, nb, kb, d))]
            [t.start() for t in ts]
            [t.join() for t in ts]
            m = salah(c, hasil)
            kode = tuple(hasil[x][0] for x in (na, nb))
            macam[kode] = macam.get(kode, 0) + 1
            jelek += bool(m)
            if m:
                print(f"BURUK {a} × {b} jeda={d:+.2f} {kode} {m} {[pendek(h[1], 160) for h in hasil.values() if h[0] not in (200, 201)]}", flush=True)
        buruk += jelek
        print(f"{'BURUK' if jelek else 'OK '} {a} × {b}: {macam}", flush=True)
    [s.tutup() for s in dua]
    print(f"== balap {len(pasangan())} pasangan: {'LULUS' if not buruk else str(buruk) + ' BURUK'}")
    return buruk


# ── tahanan QC per SPK: dua petugas, dua SPK, satu roll ─────────────────────────────────────────────────────────
def spk_isi(c, k, putus):
    d = c["spk2"][k]
    kini_ = mdb.inspections.find_one({"id": d["id"]})["lines"][0]
    return "POST", f"/inspections/{d['id']}/lines/{kini_['id']}/inspect", {
        "decision": putus, "part": "qc", "remark": "Banyak lubang jarum", "inspect_length_yard": 50, "width_actual": 58, "gsm_actual": 180, "defects": [], "grade": "A",
        "seen": [x for x in (kini_.get("qc_at"), kini_.get("md_quality_at")) if x]}


def lepas_a(c):
    a = c["spk2"][0]
    return "POST", f"/inspections/{a['id']}/lines/{a['lines'][0]['id']}/release-hold", {"reason": "Sudah dilihat ulang, kainnya baik"}


#: SPK A sudah ditutup gagal, SPK B menyusul. nama: (hasil B sebelumnya, perbuatan orang pertama, orang kedua, SPK yang akhirnya menahan)
QC2 = {
    "tahanan A dilepas × B tolak": ("", lepas_a, lambda c: spk_isi(c, 1, "tolak"), [1]),
    "tahanan A dilepas × B dikoreksi lulus": ("tolak", lepas_a, lambda c: spk_isi(c, 1, "terima"), []),
    "gudang menahan juga × B dikoreksi lulus": ("tolak", PINTU["tahan"], lambda c: spk_isi(c, 1, "terima"), [0]),
}


def qc():
    get("/")
    buruk, dua = 0, [Server(), Server()]
    for nama, (awal, satu_, dua_, tahan) in QC2.items():
        for d in (-0.25, -0.06, -0.02, 0.0, 0.02, 0.06, 0.25):
            c = bahan()
            c["spk2"] = []
            for k, putus in enumerate(("tolak", awal)):
                c["spk2"].append(wajib(post("/inspections/qc-4point", {"roll_ids": [c["roll"][0]]}), "spk"))
                call("POST", f"/inspections/{c['spk2'][k]['id']}/start", {})
                if putus:
                    wajib(call(*spk_isi(c, k, putus)), "isi")
                if k == 0:
                    wajib(post(f"/inspections/{c['spk2'][0]['id']}/finish", {"decision": "tolak", "remark": "Banyak lubang jarum di seluruh roll"}), "tutup")
            hasil, kerja = {}, (satu_(c), dua_(c))

            def kirim(i, tunda, hasil=hasil, kerja=kerja):
                time.sleep(max(tunda, 0))
                hasil[i] = dua[i](*kerja[i], key=uid("k"))
            ts = [threading.Thread(target=kirim, args=(0, -d)), threading.Thread(target=kirim, args=(1, d))]
            [t.start() for t in ts]
            [t.join() for t in ts]
            from services import roll_hold_service as rh
            r = mdb.inventory_rolls.find_one({"id": c["roll"][0]})
            ada = sorted(x.get("spk") for x in rh.per_spk(rh.aktif(r).get(rh.QC)))
            baris = [mdb.inspections.find_one({"id": s["id"]})["lines"][0].get("hold") is True for s in c["spk2"]]
            ok = hasil[1][0] == 200 and hasil[0][0] in ((200, 400) if satu_ is PINTU["tahan"] else (200,)) and ada == sorted(c["spk2"][k]["number"] for k in tahan) and baris == [k in tahan for k in (0, 1)] \
                and r["status"] == ("blocked" if tahan else "available")
            buruk += not ok
            if not ok:
                print(f"BURUK {nama} jeda={d:+.2f} {[(h[0], pendek(h[1].get('detail') if isinstance(h[1], dict) else h[1], 160)) for h in hasil.values()]} {r['status']} {ada} {baris}", flush=True)
        print(f"selesai: {nama}", flush=True)
    [s.tutup() for s in dua]
    print(f"== tahanan QC per SPK: {'LULUS' if not buruk else str(buruk) + ' BURUK'}")
    return buruk


# ── titik mati ──────────────────────────────────────────────────────────────────────────────────────────────────────
def lihat(c):
    ids = [c["pid"], c["jadi"] or "-"]
    r_ = list(mdb.inventory_rolls.find({"product_id": {"$in": ids}}))
    so = mdb.sales_orders.find_one({"items.product_id": c["pid"]}) or {}
    return {"roll": sorted((r["product_id"] == c["pid"], r["length_remaining"], r["status"], round(r.get("unit_cost") or 0, 2), sorted(p["jenis"] for p in _catatan(r)), r.get("lot_id") in c["awal_lot"])
                           for r in r_),
            "bentrok": [cek.nilai(r, {}, {}) for r in r_ if cek.nilai(r, {}, {})], "jumlah": jumlah(c),
            "saldo": sorted((b["product_id"] == c["pid"], *(round(b.get(k) or 0, 2) for k in ("available_qty", "quarantine_qty", "blocked_qty", "reserved_qty", "on_hand_qty")))
                            for b in mdb.inventory_balances.find({"product_id": {"$in": ids}})),
            "mutasi": _mutasi(ids),
            "wo": [(w["status"], w.get("produced_qty"), len(w.get("produced_roll_ids") or []), bool((w.get("qc") or {}).get("task_id")), "saga_lock" in w) for w in mdb.mfg_work_orders.find({"id": c.get("wo") or "-"})],
            "qc": [(t["status"], t["quantity"], mdb.inspections.count_documents({"task_id": t["id"]})) for t in mdb.wms_tasks.find({"product_id": {"$in": ids}, "flow_type": "inbound"})],
            "retur": sorted((p["status"], "saga_lock" in p) for p in mdb.purchase_returns.find({"items.product_id": c["pid"]})),
            "perbaikan": sorted((p["status"], "saga_lock" in p) for p in mdb.repair_orders.find({"lines.product_id": c["pid"]})),
            "lot": sorted((x["product_id"] == c["pid"], x.get("roll_count"), round(x.get("qty_remaining") or 0, 2)) for x in mdb.inventory_lots.find({"product_id": {"$in": ids}}) if x.get("roll_count")),
            "pesanan": (so.get("status"), sum(a["quantity"] for a in so.get("allocations") or []), sum(b.get("backorder_qty") or 0 for b in so.get("backorders") or []), "saga_lock" in so),
            "mutu": sorted((r["product_id"] == c["pid"], r.get("grade") or "", len(r.get("grade_history") or [])) for r in r_),
            "tahanan": sorted((r["product_id"] == c["pid"], sorted(r.get("tahanan_aktif") or [])) for r in r_),
            "spk": [(x["status"], [(ln.get("decision"), ln.get("hold"), ln.get("qc4_result")) for ln in x["lines"]]) for x in mdb.inspections.find({"id": (c.get("spk") or {}).get("id") or "-"})],
            "karung": [(k["length_remaining"], k.get("bentuk"), k["status"]) for k in mdb.inventory_rolls.find({"id": {"$regex": f"^krg_krg{c['pid']}_"}})],
            "turun": sorted((d["selisih"], d["gl_status"], mdb.journal_entries.count_documents({"source_id": d["id"]})) for d in mdb.bs_penurunan_nilai.find({"roll_id": {"$in": c["roll"]}})),
            "usulan": [(d["status"], [i.get("hasil") for i in d["items"]]) for d in mdb.bs_penghapusan.find({"items.product_id": c["pid"]})]}


def _mutasi(ids):
    """Yang diambil, dikembalikan, lalu diambil lagi sesudah mati saling meniadakan (bahan produksi, cadangan pesanan): dibandingkan jumlah bersihnya."""
    out, bersih = [], {"production_consume": 0.0, "reservation": 0.0}
    for m in mdb.inventory_movements.find({"product_id": {"$in": ids}}):
        j, n = m["movement_type"], m["quantity"]
        if j.startswith("production_consume"):
            bersih["production_consume"] += n
        elif j in ("reservation", "release_reservation"):
            bersih["reservation"] += n if j == "reservation" else -n
        else:
            out.append((j, round(n, 2)))
    return sorted(out) + [(k, round(v, 2)) for k, v in bersih.items()]


def _catatan(r):
    from services import pemegang_roll
    return pemegang_roll.catatan(r)


def dgn_lot(c):
    c["awal_lot"] = {r["lot_id"] for r in mdb.inventory_rolls.find({"product_id": c["pid"]})}
    return c


def siap_retur_tolak():
    c = dgn_lot(bahan((50, 50)))
    c["ret"] = wajib(post("/purchase-returns", isi_retur(c, c["roll"])), "retur")["id"]
    return c


def siap_perbaikan_qc():
    c = dgn_lot(bahan())
    mdb.inventory_rolls.update_one({"id": c["roll"][0]}, {"$set": {"status": "quarantine", "qc_task_id": uid("wms")}})
    m, p, b = p_perbaikan(c)
    wajib(call(m, p, b), "kirim")
    return c


def siap_perbaikan():
    c = dgn_lot(bahan())
    wajib(call(*p_perbaikan(c)), "kirim")
    return c


def siap_lot():
    c = dgn_lot(bahan((50, 30)))
    d = wajib(post("/lots", {"product_id": c["pid"], "owner_entity_id": PT, "warehouse_id": GUDANG, "note": "lot uji", "roll_ids": c["roll"]}), "lot")
    c["lot"] = d["id"]
    return c


def siap_dipesan():
    c = dgn_lot(bahan((50, 50)))
    so = pesan([(c["pid"], 50)])
    wajib(konfirmasi(so["id"]), "lepas")
    r = mdb.inventory_rolls.find_one({"reserved_ref.id": so["id"]})
    c["roll"] = [r["id"]] + [x for x in c["roll"] if x != r["id"]]
    return c


def siap_lama():
    c = dgn_lot(bahan())
    mdb.inventory_rolls.update_one({"id": c["roll"][0]}, {"$set": {"status": "wip", "bucket_ref": {"type": "wip", "id": uid("wip"), "note": "jahit"}}})
    mdb.inventory_balances.update_one({"product_id": c["pid"]}, {"$set": {"available_qty": 0, "wip_qty": 50.0}})
    return c


def siap_tahan():
    c = dgn_lot(bahan())
    wajib(post(f"/inventory/rolls/{c['roll'][0]}/hold", {"reason": ALASAN}), "tahan")
    return c


def siap_spk():
    c = dgn_lot(bahan())
    c["spk"] = wajib(post("/inspections/qc-4point", {"roll_ids": [c["roll"][0]]}), "spk")
    call("POST", f"/inspections/{c['spk']['id']}/start", {})
    return c


def a_tolak(c):
    return "POST", f"/inspections/{c['spk']['id']}/lines/{c['spk']['lines'][0]['id']}/inspect", {
        "decision": "tolak", "part": "qc", "remark": "Banyak lubang jarum", "inspect_length_yard": 50, "width_actual": 58, "gsm_actual": 180, "defects": [], "grade": "A",
        "seen": [x for x in [mdb.inspections.find_one({"id": c["spk"]["id"]})["lines"][0].get("qc_at")] if x]}


def siap_hapus(ajukan=False):
    c = dgn_lot(bahan((50, 30)))
    m, p, b = p_hapus_bs(c)
    c["awal"] = jumlah(c)
    if ajukan:
        c["hbs"] = wajib(call(m, p, b), "ajukan")["id"]
    return c


LANGKAH = {
    "tahan": (lambda: dgn_lot(bahan()), lambda c: ("POST", f"/inventory/rolls/{c['roll'][0]}/hold", {"reason": ALASAN})),
    "lepas": (siap_tahan, lambda c: ("POST", f"/inventory/rolls/{c['roll'][0]}/release", {"note": "Sudah dilihat, kainnya baik"})),
    "gagal_qc": (siap_spk, a_tolak),
    "karung": (lambda: dgn_lot(bahan()), lambda c: p_karung(c, "krg" + c["pid"])),
    "hapus_ajukan": (siap_hapus, lambda c: p_hapus_bs(c, "hbs" + c["pid"])),
    "hapus_tolak": (lambda: siap_hapus(True), lambda c: ("POST", f"/bs/penghapusan/{c['hbs']}/putuskan", {"setuju": False, "alasan": ALASAN})),
    "bs_hapus": (lambda: siap_hapus(True), lambda c: ("POST", f"/bs/penghapusan/{c['hbs']}/putuskan", {"setuju": True, "alasan": ALASAN})),
    "produksi": (lambda: wo(dgn_lot(bahan((50, 30, 40), jadi=True)), 60), lambda c: ("POST", f"/production/work-orders/{c['wo']}/complete", {
        "hasil": [40, 15], "bahan": [{"material_product_id": c["pid"], "roll_ids": [c["roll"][1], c["roll"][0]]}]})),
    "retur_ajukan": (lambda: dgn_lot(bahan((50, 50))), lambda c: ("POST", "/purchase-returns", isi_retur(c, c["roll"]))),
    "retur_tolak": (siap_retur_tolak, lambda c: ("POST", f"/purchase-returns/{c['ret']}/reject", {"reason": "Pemasok menolak", "notes": "Pemasok menolak"})),
    "perbaikan_qc": (siap_perbaikan_qc, lambda c: ("POST", f"/repair-orders/{c['dok']['perbaikan']['id']}/receive", {"lines": [{"roll_id": c["roll"][0], "qty_out": 48}], "actual_cost": 0})),
    "perbaikan_mutu": (siap_perbaikan, lambda c: ("POST", f"/repair-orders/{c['dok']['perbaikan']['id']}/receive", {
        "lines": [{"roll_id": c["roll"][0], "qty_out": 48, "grade": "BS"}], "actual_cost": 0})),
    "lot_pisah": (siap_lot, lambda c: ("POST", f"/lots/{c['lot']}/split", {"roll_ids": [c["roll"][0]], "reason": "Shade lebih tua"})),
    "tahan_pesanan": (siap_dipesan, lambda c: ("POST", f"/inventory/rolls/{c['roll'][0]}/hold", {"reason": ALASAN})),
    "lepas_lama": (siap_lama, lambda c: ("POST", f"/inventory/rolls/{c['roll'][0]}/release", {"note": "Sudah selesai dijahit, kainnya utuh"})),
}


def mati():
    buruk = 0
    for nama in PILIH or LANGKAH:
        def aksi(c, nama=nama):
            m, p, b = LANGKAH[nama][1](c)
            return m, p, b, {"key": f"pp06{nama}{c['pid']}"}
        buruk += bool(tiap_titik(f"pemegang {nama}", LANGKAH[nama][0], aksi, lihat, N or 14))
    return buruk


if __name__ == "__main__":
    sys.exit(bool({"balap": balap, "urut": urut, "mati": mati, "qc": qc}[MODE]()))
