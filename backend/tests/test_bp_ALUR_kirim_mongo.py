"""ALUR-KIRIM di MongoDB ASLI — truknya diberangkatkan bersamaan dengan pekerjaan orang lain pada barang yang sama: pindaian dibatalkan, sisa
pesanan ditutup, truknya dibatalkan, rollnya diukur ulang (opname), turun mutu, atau dipotong; dan dua orang memilih roll yang sama untuk dua truk.
Siapa pun yang menang, roll yang keluar = isi surat jalan = mutasi, dan jurnal, tagihan, saldo, serta tugas gudangnya ikut.

Tiap pasangan `PUTARAN` kali, masing-masing dengan satu jeda acak. Uji HTTP terhadap server yang sedang berjalan (`REACT_APP_BACKEND_URL`) di database
uji lokal (`MONGO_URL`/`DB_NAME`). Tidak untuk data nyata. Mengulang urutan jeda yang sama: `KN_ACAK=<angka di pesan galatnya>`.
Titik mati tiap tulisan: `scripts/uji_mati/kirim_transit.py`.
"""
import os
import random
import time
import uuid

import pytest
import requests

from tests.kirim_muatan import buat_truk, tekan_utama
from tests.test_bp_C5_syarat_kirim_mongo import BASE, DB, ENT, SANDI, W, _bersama, _kini, _post, _so, _tugas, _uid, u  # noqa: F401

PUTARAN = 10
BENIH = int(os.environ.get("KN_ACAK") or time.time())
KELUAR = ("in_transit_sales", "delivered", "sold")


@pytest.fixture(scope="module")
def wh(u):  # noqa: F811
    r = requests.post(f"{BASE}/auth/login", json={"email": "wh.admin@kainnusantara.id", "password": SANDI}, timeout=60)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}", "X-Entity-Id": ENT}


def _jeda(nama):
    """Jeda acak (ms) orang kedua, satu untuk tiap putaran."""
    acak = random.Random(f"{BENIH}:{nama}")
    return [round(acak.uniform(-300, 300)) for _ in range(PUTARAN)]


def _barang(*panjang):
    """Barang baru dengan roll bertag di gudang yang mengirim langsung. → id barangnya."""
    p, n = _uid("prd"), uuid.uuid4().hex[:8]
    DB.products.insert_one({"id": p, "sku": p.upper()[-12:], "name": f"Kain {p[-4:]}", "price": 10000, "base_unit": "meter", "status": "active", "grade": "A",
                            "lifecycle": "produksi", "category": "uji", "harga_pokok": 4000, "fabric_type": "woven", "line_code": "printing"})
    rolls = [{"id": f"roll_akm_{n}_{i}", "roll_no": f"AKM{n}-{i}".upper(), "product_id": p, "owner_entity_id": ENT, "ownership_type": "internal", "warehouse_id": W, "status": "available",
              "active_movement": None, "length_remaining": x, "length_initial": x, "unit": "meter", "lot": "L", "dye_lot": "L", "grade": "A", "stage": "finished", "unit_cost": 4000,
              "base_unit_cost": 4000, "reserved_ref": None, "created_at": _kini(), "updated_at": _kini(), "fabric_type": "woven", "line_code": "printing", "rfid_tag_id": f"tag_akm_{n}_{i}"}
             for i, x in enumerate(panjang)]
    DB.rfid_tags.insert_many([{"id": r["rfid_tag_id"], "epc": f"E2{uuid.uuid4().hex[:22]}".upper(), "status": "active", "roll_id": r["id"], "roll_no": r["roll_no"], "product_id": p,
                               "owner_entity_id": ENT, "created_at": _kini()} for r in rolls])
    DB.inventory_rolls.insert_many([dict(r) for r in rolls])
    DB.inventory_balances.insert_one({"id": _uid("bal"), "product_id": p, "warehouse_id": W, "owner_entity_id": ENT, "available_qty": sum(panjang), "on_hand_qty": sum(panjang),
                                      "updated_at": _kini()})
    return p


def _rolls(p):
    return list(DB.inventory_rolls.find({"product_id": p}, {"_id": 0}).sort("id", 1))


def _pesan(u, *isi):  # noqa: F811
    """Pesanan tempo yang sudah di gudang; `isi` = (barang, jumlah). → id pesanannya."""
    c = _uid("cus")
    DB.customers.insert_one({"id": c, "name": f"Toko {c[-4:]}", "entity_id": ENT, "status": "active", "created_at": _kini(), "addresses": [{
        "id": f"adr_{c}", "label": "Utama", "city": "Jakarta", "address": "Jl. Uji 5", "recipient_name": "Bu Uji", "phone": "081200000005"}]})
    r = _post(u["adm"], "/sales-orders", {"customer_id": c, "shipping_address_id": f"adr_{c}", "entity_id": ENT, "payment_term_code": "NET30",
                                          "items": [{"product_id": p, "quantity": q, "unit": "meter"} for p, q in isi]})
    assert r.status_code == 200, r.text
    oid = r.json()["id"]
    r = _post(u["adm"], f"/sales-orders/{oid}/review-release", {"note": "uji ALUR-KIRIM"})
    if _so(oid)["status"] != "confirmed":
        _post(u["mgr"], f"/sales-orders/{oid}/approve", {"note": "ok"})
        r = _post(u["adm"], f"/sales-orders/{oid}/review-release", {"note": "uji ALUR-KIRIM"})
    assert _so(oid)["status"] == "confirmed", r.text
    return oid


def _ambil(u, oid, p, *rid):  # noqa: F811
    """Pindai roll-roll ini. → id tugasnya."""
    t = next(x for x in _tugas(oid) if x["product_id"] == p)
    for i in rid:
        r = requests.post(f"{BASE}/outbound/tasks/{t['id']}/scan-pick", params={"roll_id": i}, headers=u["adm"], timeout=60)
        assert r.status_code == 200, r.text
    return t["id"]


def _truk(u, oid):  # noqa: F811
    tolak, p = buat_truk(BASE, u["adm"], oid, W)
    assert p, tolak.text[:300]
    return p


def _siap(u, *panjang):  # noqa: F811
    """Satu pesanan satu barang, semua rollnya sudah diambil dan masuk satu truk. → (pesanan, barang, id roll, truk, id tugas)."""
    p = _barang(*panjang)
    oid = _pesan(u, (p, sum(panjang)))
    ids = [r["id"] for r in _rolls(p)]
    t = _ambil(u, oid, p, *ids)
    return oid, p, ids, _truk(u, oid), t


def _keluar(oid):
    return [x["roll_id"] for s in DB.shipments.find({"order_id": oid, "status": {"$nin": ["cancelled", "void"]}}) for x in s["rolls"]]


def _janggal(oid, *barang):
    """Yang tidak pas antara surat jalan, roll, mutasi, tugas, jurnal, tagihan, dan saldo satu pesanan. [] = semuanya pas."""
    for _ in range(20):      # pekerjaan susulan sesudah jawabannya terkirim
        if not DB.niat_transaksi.count_documents({"gl_status": {"$in": ["pending", "failed"]}, "$or": [{"isi.order_ids": oid}, {"isi.order_id": oid}]}):
            break
        time.sleep(0.25)
    out, so = [], _so(oid)
    sj = list(DB.shipments.find({"order_id": oid, "status": {"$nin": ["cancelled", "void"]}}))
    rolls = {r["id"]: r for p in barang for r in _rolls(p)}
    di, jumlah = sorted(_keluar(oid)), round(sum(s["qty"] for s in sj), 2)
    keluar = sorted(i for i, r in rolls.items() if r["status"] in KELUAR)
    if di != keluar or len(di) != len(set(di)):
        out.append(f"roll keluar {keluar}, di surat jalan {di}")
    if abs(sum(rolls[i]["length_remaining"] for i in di) - jumlah) > 0.02 or any(abs(x["length"] - rolls[x["roll_id"]]["length_remaining"]) > 0.005 for s in sj for x in s["rolls"]):
        out.append(f"panjang di surat jalan {jumlah}, di stok {[rolls[i]['length_remaining'] for i in di]}")
    gerak = sum(-m["quantity"] for m in DB.inventory_movements.find({"source_document": oid, "movement_type": {"$in": ["outbound_ship", "outbound_ship_cancelled"]}}))
    if abs(gerak - jumlah) > 0.02:
        out.append(f"mutasi keluar {gerak:.2f}, surat jalan {jumlah}")
    tugas = _tugas(oid)
    if abs(sum(float(t.get("shipped_qty") or 0) for t in tugas) - jumlah) > 0.02:
        out.append(f"tugas {[(t['status'], t['quantity'], t['picked_qty'], t['shipped_qty']) for t in tugas]}, surat jalan {jumlah}")
    je = list(DB.journal_entries.find({"source_type": "shipment_revenue", "source_id": {"$in": [s["id"] for s in sj]}, "status": {"$ne": "void"}, "reversed": {"$ne": True}}))
    if any(s.get("gl_status") != "posted" for s in sj) or len(je) != len(sj):
        out.append(f"jurnal {[s.get('gl_status') for s in sj]} {len(je)}")
    baris = [x for p in DB.payment_plans.find({"doc_id": oid, "status": "active"}) for x in p["lines"] if x.get("source_type") == "shipment"]
    piutang = sum(x.get("debit") or 0 for j in je for x in j["lines"])
    if {x["source_id"] for x in baris} != {s["shipment_no"] for s in sj} or abs(piutang - sum(x["amount"] for x in baris)) > 1:
        out.append(f"piutang di jurnal {piutang}, tagihan {[(x['source_id'], x['amount']) for x in baris]}")
    for p in barang:
        nyata = round(sum(r["length_remaining"] for r in rolls.values() if r["product_id"] == p and r["status"] not in KELUAR), 2)
        saldo = round(sum(b.get("on_hand_qty") or 0 for b in DB.inventory_balances.find({"product_id": p})), 2)
        if saldo != nyata:
            out.append(f"saldo {saldo}, roll di gudang {nyata}")
    if "saga_lock" in so or any("saga_lock" in t for t in tugas) or DB.niat_transaksi.count_documents({"gl_status": {"$in": ["pending", "failed"]}, "$or": [{"isi.order_ids": oid}, {"isi.order_id": oid}]}):
        out.append(f"masih ada yang menggantung {so.get('saga_lock')}")
    return out


def _adu(u, nama, siap, lawan, periksa):  # noqa: F811
    """`siap()` → dunia; Berangkat (dengan roll yang tampil di layarnya, `naik` atau semua `rolls`) melawan `lawan(dunia)`; `periksa(dunia, jawaban Berangkat,
    jawaban lawan)`. → hasil tiap putaran."""
    hasil = []
    for jeda in _jeda(nama):
        c = siap()
        berangkat = (lambda c=c: _post(u["adm"], f"/logistics/perjalanan/{c['truk']['id']}/berangkat", {"tahap": "berangkat", "roll_ids": c.get("naik", c["rolls"])}))
        a, b = _bersama(jeda, berangkat, lambda c=c: lawan(c))
        tanda = f"KN_ACAK={BENIH} {nama} jeda {jeda}: berangkat {a.status_code} {a.text[:200] if a.status_code != 200 else ''}, lawan {b.status_code} {b.text[:200] if b.status_code != 200 else ''}"
        assert a.status_code in (200, 409) and b.status_code in (200, 400, 409), tanda
        assert (a.status_code == 200) == (_status_truk(c) == "berangkat") == (c.get("naik", c["rolls"])[0] in _keluar(c["so"])), (tanda, _status_truk(c))      # jawabannya sesuai kejadiannya
        assert not _janggal(c["so"], *c["barang"]), (tanda, _janggal(c["so"], *c["barang"]))
        periksa(c, a, b, tanda)
        assert not _janggal(c["so"], *c["barang"]), (tanda, _janggal(c["so"], *c["barang"]))
        hasil.append((a.status_code, b.status_code))
    print(nama, sorted((x, hasil.count(x)) for x in set(hasil)), flush=True)
    return hasil


def _status_truk(c):
    return DB.perjalanan_kirim.find_one({"id": c["truk"]["id"]})["status"]


def _susul(u, c, tanda):  # noqa: F811
    """Yang belum berangkat tidak buntu: tombolnya ditekan lagi dengan isi truk yang sekarang."""
    r = _post(u["adm"], f"/logistics/perjalanan/{c['truk']['id']}/berangkat", {"tahap": "berangkat", "setuju_kurang": True})
    assert r.status_code == 200 and _status_truk(c) == "berangkat", (tanda, r.text[:300])


def test_berangkat_lawan_pindaian_dibatalkan(u):  # noqa: F811
    def siap():
        oid, p, ids, truk, t = _siap(u, 50.0, 40.0)
        return {"so": oid, "barang": [p], "rolls": ids, "truk": truk, "tugas": t}

    def periksa(c, a, b, tanda):
        assert sorted((a.status_code, b.status_code)) == [200, 409], tanda      # yang ditekan tidak pernah berangkat dengan isi yang lain dari layarnya
        if a.status_code != 200:
            assert not _keluar(c["so"]) and _status_truk(c) == "disusun", tanda
            _susul(u, c, tanda)
        assert sorted(_keluar(c["so"])) == (c["rolls"][1:] if b.status_code == 200 else c["rolls"]), tanda
        r, dipindai = DB.inventory_rolls.find_one({"id": c["rolls"][0]}), [e.get("roll_id") for t in _tugas(c["so"]) for e in t["scan_log"] if e["scan_type"] == "pick"]
        assert r["reserved_ref"]["id"] == c["so"] and (r["status"], r["id"] in dipindai) == (("committed", False) if b.status_code == 200 else ("in_transit_sales", True)), (tanda, r["status"])
    _adu(u, "pindaian", siap, lambda c: _post(u["adm"], f"/outbound/tasks/{c['tugas']}/scan-pick/batal", {"roll_id": c["rolls"][0], "alasan": "salah ambil roll"}), periksa)


def test_berangkat_lawan_sisa_ditutup(u):  # noqa: F811
    """Roll pertama sudah terkirim, roll kedua di truk, roll ketiga masih di rak: yang ditagih sama dengan yang dikirim."""
    def siap():
        p = _barang(50.0, 40.0, 30.0)
        oid, ids = _pesan(u, (p, 120)), [r["id"] for r in _rolls(p)]
        _ambil(u, oid, p, ids[0])
        assert tekan_utama(BASE, u["adm"], _truk(u, oid)).status_code == 200
        _ambil(u, oid, p, ids[1])
        return {"so": oid, "barang": [p], "rolls": ids, "naik": ids[1:2], "truk": _truk(u, oid)}

    def tutup(c):
        return _post(u["adm"], f"/sales-orders/{c['so']}/close-remaining", {"reason": "toko cukup sebagian"})

    def periksa(c, a, b, tanda):
        if b.status_code != 200:      # kalah lebih dulu: sisanya tetap bisa ditutup sesudahnya
            r = tutup(c)
            assert r.status_code == 200, (tanda, r.text[:300])
        so = _so(c["so"])
        dikirim = 90 if a.status_code == 200 else 50
        assert len(_keluar(c["so"])) == (2 if a.status_code == 200 else 1) and sum(i["base_quantity"] for i in so["items"]) == dikirim and so["status"] == "shipped", (tanda, so["status"])
        buku = sum(j["total_debit"] for j in DB.journal_entries.find({"source_type": "shipment_revenue", "source_id": {"$in": [s["id"] for s in DB.shipments.find({"order_id": c["so"]})]},
                                                                      "status": {"$ne": "void"}}))
        assert abs(buku - so["grand_total"]) < 1, (tanda, buku, so["grand_total"])
        assert {r["status"] for r in _rolls(c["barang"][0]) if r["id"] not in _keluar(c["so"])} == {"available"} and not DB.inventory_rolls.count_documents(
            {"reserved_ref.id": c["so"], "status": {"$nin": list(KELUAR)}}), tanda
    _adu(u, "sisa", siap, tutup, periksa)


def test_berangkat_lawan_truk_dibatalkan(u):  # noqa: F811
    def siap():
        oid, p, ids, truk, _t = _siap(u, 50.0, 40.0)
        return {"so": oid, "barang": [p], "rolls": ids, "truk": truk}

    def periksa(c, a, b, tanda):
        assert sorted((a.status_code, b.status_code)) == [200, 409], tanda
        assert (_status_truk(c), len(_keluar(c["so"]))) == (("berangkat", 2) if a.status_code == 200 else ("batal", 0)), tanda
        if a.status_code != 200:      # barangnya kembali Siap dimuat dan bisa naik truk lain
            assert {r["status"] for r in _rolls(c["barang"][0])} == {"committed"} and tekan_utama(BASE, u["adm"], _truk(u, c["so"])).status_code == 200, tanda
    _adu(u, "truk", siap, lambda c: _post(u["adm"], f"/logistics/perjalanan/{c['truk']['id']}/batal", {"alasan": "truknya mogok di jalan"}), periksa)


def _opname(u, p, rolls, panjang):  # noqa: F811
    """Opname per roll di rak uji sendiri: roll pertama terukur `panjang`. → id sesinya, tinggal disetujui."""
    n = uuid.uuid4().hex[:8]
    zona, rak = f"zona_akm_{n}", f"bin_akm_{n}"
    DB.warehouses.update_one({"id": W}, {"$push": {"zones": {"id": zona, "name": f"Uji {n}", "racks": [{"id": f"rak_akm_{n}", "name": "Rak", "levels": [
        {"id": f"lv_akm_{n}", "name": "1", "bins": [{"id": rak, "code": n[:6].upper()}]}]}]}}})
    DB.inventory_rolls.update_many({"product_id": p}, {"$set": {"bin_id": rak, "bin_code": n[:6].upper()}})
    s = _post(u["adm"], "/cycle-count/sessions", {"warehouse_id": W, "name": f"Ukur selagi berangkat {n}"})
    assert s.status_code == 200, s.text
    s = s.json()["id"]
    r = _post(u["adm"], f"/cycle-count/sessions/{s}/roll-scope", {"node_id": zona})
    assert r.status_code == 200, r.text
    for i, x in enumerate(rolls):
        r = _post(u["adm"], f"/cycle-count/sessions/{s}/roll-scans", {"code": x["roll_no"], "bin_id": rak, "measured_qty": panjang if i == 0 else x["length_remaining"]})
        assert r.status_code == 200, r.text
    r = _post(u["adm"], f"/cycle-count/sessions/{s}/submit")
    assert r.status_code == 200, r.text
    return s


def test_berangkat_lawan_opname(u):  # noqa: F811
    """Roll yang terukur 46 dari 50: surat jalannya menulis panjang yang tercatat di stok, 50 bila berangkat lebih dulu atau 46 bila opnamenya."""
    def siap():
        oid, p, ids, truk, _t = _siap(u, 50.0, 40.0)
        return {"so": oid, "barang": [p], "rolls": ids, "truk": truk, "sesi": _opname(u, p, _rolls(p), 46.0)}

    def periksa(c, a, b, tanda):
        if a.status_code != 200:
            _susul(u, c, tanda)
        assert sorted(_keluar(c["so"])) == c["rolls"], tanda
        assert round(sum(s["qty"] for s in DB.shipments.find({"order_id": c["so"]})), 2) in ((86, 90) if b.status_code == 200 else (90,)), tanda
    _adu(u, "opname", siap, lambda c: _post(u["mgr"], f"/cycle-count/sessions/{c['sesi']}/approve", {"reason": "hasil ukur sudah diperiksa"}), periksa)


def test_berangkat_lawan_turun_mutu(u):  # noqa: F811
    """Mutu roll yang dipegang pesanan tidak bisa diturunkan, sebelum maupun sesudah berangkat; truknya tidak ikut tertahan karenanya."""
    def siap():
        oid, p, ids, truk, _t = _siap(u, 50.0, 40.0)
        return {"so": oid, "barang": [p], "rolls": ids, "truk": truk}

    def periksa(c, a, b, tanda):
        assert (a.status_code, b.status_code, b.json()["detail"]["code"]) == (200, 409, "GRADE_ROLL_DIPEGANG"), tanda
        assert {r["grade"] for r in _rolls(c["barang"][0])} == {"A"}, tanda
    _adu(u, "mutu", siap, lambda c: _post(u["adm"], f"/inventory/rolls/{c['rolls'][0]}/grade-override", {"grade": "B", "reason": "warnanya belang"}), periksa)


def test_berangkat_lawan_roll_ditahan(u):  # noqa: F811
    """Yang bisa dilakukan pada roll cacat yang sudah dipesan: menahannya. Tahanan yang masuk lebih dulu menahan seluruh truk."""
    def siap():
        oid, p, ids, truk, _t = _siap(u, 50.0, 40.0)
        return {"so": oid, "barang": [p], "rolls": ids, "truk": truk}

    def periksa(c, a, b, tanda):
        if a.status_code != 200:
            assert b.status_code == 200 and a.json()["detail"]["code"] in ("KIRIMAN_DITAHAN", "ROLL_DITOLAK", "ROLL_DIKEMBALIKAN") and _status_truk(c) == "disusun", tanda
            r = _post(u["adm"], f"/outbound/so/{c['so']}/roll/{c['rolls'][0]}/izin-kirim", {"reason": "toko tetap mau menerimanya"})
            assert r.status_code == 200, (tanda, r.text[:300])
            _susul(u, c, tanda)
        assert sorted(_keluar(c["so"])) == c["rolls"], tanda
    _adu(u, "ditahan", siap, lambda c: _post(u["adm"], f"/inventory/rolls/{c['rolls'][0]}/hold", {"reason": "kena air banyak sekali"}), periksa)


def test_berangkat_lawan_potong(u):  # noqa: F811
    """Barang pertama di truk; barang kedua pesanan yang sama, 20 dari roll 50, sedang dipotong."""
    def siap():
        p, q = _barang(50.0, 40.0), _barang(50.0)
        oid, ids = _pesan(u, (p, 90), (q, 20)), [r["id"] for r in _rolls(p)]
        _ambil(u, oid, p, *ids)
        roll, = _rolls(q)
        return {"so": oid, "barang": [p, q], "rolls": ids, "truk": _truk(u, oid), "potong": roll["id"], "cadangan": roll["length_reservations"][0]["id"]}

    def potong(c):
        return _post(u["adm"], f"/inventory/rolls/{c['potong']}/reservations/{c['cadangan']}/cut", {"actual_length": 20.0})

    def periksa(c, a, b, tanda):
        if a.status_code != 200:
            _susul(u, c, tanda)
        if b.status_code != 200:
            r = potong(c)
            assert r.status_code == 200, (tanda, r.text[:300])
        assert sorted(_keluar(c["so"])) == c["rolls"], tanda
        assert sorted((r["length_remaining"], (r.get("reserved_ref") or {}).get("id")) for r in _rolls(c["barang"][1])) == [(20.0, c["so"]), (30.0, None)], tanda
        t = next(x for x in _tugas(c["so"]) if x["product_id"] == c["barang"][1])
        assert t["quantity"] == 20 and not t["shipped_qty"], (tanda, t["quantity"])
    _adu(u, "potong", siap, potong, periksa)


def test_dua_orang_memilih_roll_yang_sama_untuk_dua_truk(u, wh):  # noqa: F811
    """Truk pertama memilih roll 1 dan 2, truk kedua roll 2 dan 3: roll 2 hanya di satu truk, yang kalah diberi tahu, dan tidak ada yang tertinggal."""
    menang = []
    for jeda in _jeda("roll sama"):
        p = _barang(50.0, 40.0, 30.0)
        oid, ids = _pesan(u, (p, 120)), [r["id"] for r in _rolls(p)]
        _ambil(u, oid, p, *ids)
        k = next(k for t in requests.get(f"{BASE}/logistics/siap-dimuat", headers=u["adm"], timeout=60).json()["tempat"] for k in t["kiriman"] if k["order_id"] == oid)

        def buat(h, plat, roll, k=k):
            return _post(h, "/logistics/perjalanan", {"mode": "own_fleet", "vehicle_plate": plat, "driver_name": "Pak Uji", "warehouse_id": W, "tanggal": k["tanggal"], "alasan": "ikut truk uji",
                                                      "muatan": [{"order_id": oid, "rencana_id": k["rencana_id"], "versi": k["versi"], "roll_ids": roll}]})
        plat = [f"B {uuid.uuid4().hex[:6].upper()} A", f"B {uuid.uuid4().hex[:6].upper()} B"]
        a, b = _bersama(jeda, lambda: buat(u["adm"], plat[0], ids[:2]), lambda: buat(wh, plat[1], ids[1:]))
        tanda = f"KN_ACAK={BENIH} jeda {jeda}: {a.status_code} {a.text[:200] if a.status_code != 200 else ''} | {b.status_code} {b.text[:200] if b.status_code != 200 else ''}"
        assert sorted((a.status_code, b.status_code)) == [200, 409], tanda
        truk = [t for t in DB.perjalanan_kirim.find({"muatan.order_id": oid, "status": {"$ne": "batal"}})]
        di = [x["roll_id"] for t in truk for m in t["muatan"] for isi in (m.get("roll") or {}).values() for x in isi]
        assert len(truk) == 1 and sorted(di) == (ids[:2] if a.status_code == 200 else ids[1:]), (tanda, di)
        menang.append(0 if a.status_code == 200 else 1)
        sisa = ids[2:] if a.status_code == 200 else ids[:1]      # yang kalah memuat ulang: rollnya yang tersisa masih bisa dipilih
        k = next(k for t in requests.get(f"{BASE}/logistics/siap-dimuat", headers=u["adm"], timeout=60).json()["tempat"] for k in t["kiriman"] if k["order_id"] == oid)
        assert [r["roll_id"] for r in k["rolls"]] == sisa, tanda
        r = buat(wh, plat[1], sisa, k)
        assert r.status_code == 200, (tanda, r.text[:300])
        for t in (truk[0]["id"], r.json()["id"]):
            DB.perjalanan_kirim.update_one({"id": t}, {"$set": {"photos": [{"id": "f", "kind": "load", "filename": "m.png", "at": _kini(), "by": "uji", "path": "x"}]}})
            x = _post(wh, f"/logistics/perjalanan/{t}/berangkat", {"tahap": "berangkat"})
            assert x.status_code == 200, (tanda, x.text[:300])
        assert sorted(_keluar(oid)) == ids and _so(oid)["status"] == "shipped" and not _janggal(oid, p), (tanda, _janggal(oid, p))
    print("roll sama: menang", menang, flush=True)
