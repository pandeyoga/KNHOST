"""PP-27 di MongoDB ASLI — dua orang bersamaan di sekitar mengubah pesanan: gudang memindai melawan permintaan diajukan, disetujui, ditolak, dan
ditarik; dua permintaan sekaligus; dua manajer; truk berangkat dan roll dikirim ke gudang lain melawan persetujuan; dan roll potong yang mengecil. Stok, tugas gudang, dan nilai pesanan selalu cocok, dan
roll yang sudah diambil tidak pernah dilepas.

Uji HTTP terhadap server yang sedang berjalan (`REACT_APP_BACKEND_URL`) di database uji lokal (`MONGO_URL`/`DB_NAME`). Tidak untuk data nyata.
Titik mati tiap tulisan: `scripts/uji_mati/koreksi_pesanan.py sebagian|roll|kirim_sebagian`.
"""
import requests

from tests.test_bp_C5_syarat_kirim_mongo import BASE, DB, ENT, W, _bersama, _kini, _post, _so, _tugas, _uid, u  # noqa: F401

JEDA = (-250, -80, -20, 0, 20, 80, 250)


def _barang(rolls=(50.0, 50.0, 50.0, 50.0)):
    p = _uid("prd")
    DB.products.insert_one({"id": p, "sku": p.upper()[-12:], "name": f"Kain {p[-4:]}", "price": 10000, "base_unit": "meter", "status": "active", "grade": "A",
                            "lifecycle": "produksi", "category": "uji", "harga_pokok": 4000, "fabric_type": "woven", "line_code": "printing"})
    DB.inventory_rolls.insert_many([{
        "id": _uid("roll"), "roll_no": _uid("P27"), "product_id": p, "owner_entity_id": ENT, "ownership_type": "internal", "warehouse_id": W, "status": "available",
        "active_movement": None, "length_remaining": n, "length_initial": n, "unit": "meter", "lot": "L", "dye_lot": "L", "grade": "A", "stage": "finished",
        "unit_cost": 4000, "base_unit_cost": 4000, "reserved_ref": None, "created_at": _kini(), "updated_at": _kini(), "fabric_type": "woven", "line_code": "printing"}
        for n in rolls])
    DB.inventory_balances.insert_one({"id": _uid("bal"), "product_id": p, "warehouse_id": W, "owner_entity_id": ENT, "available_qty": sum(rolls), "on_hand_qty": sum(rolls),
                                      "updated_at": _kini()})
    return p


def _pesan(u):  # noqa: F811
    """Merah 100 dan linen 100, sudah di gudang. → (pesanan, merah, linen)."""
    c, a, b = _uid("cus"), _barang(), _barang()
    DB.customers.insert_one({"id": c, "name": f"Toko {c[-4:]}", "entity_id": ENT, "status": "active", "created_at": _kini(), "addresses": [{
        "id": f"adr_{c}", "label": "Utama", "city": "Jakarta", "address": "Jl. Uji 5", "recipient_name": "Bu Uji", "phone": "081200000005"}]})
    r = _post(u["adm"], "/sales-orders", {"customer_id": c, "shipping_address_id": f"adr_{c}", "entity_id": ENT, "payment_term_code": "NET30",
                                          "items": [{"product_id": p, "quantity": 100, "unit": "meter"} for p in (a, b)]})
    assert r.status_code == 200, r.text
    oid = r.json()["id"]
    r = _post(u["adm"], f"/sales-orders/{oid}/review-release", {"note": "uji PP-27"})
    if _so(oid)["status"] != "confirmed":
        _post(u["mgr"], f"/sales-orders/{oid}/approve", {"note": "ok"})
        r = _post(u["adm"], f"/sales-orders/{oid}/review-release", {"note": "uji PP-27"})
    assert _so(oid)["status"] == "confirmed", r.text
    return oid, a, b


def _ajukan(u, oid, pid, jumlah, h="adm"):  # noqa: F811
    return _post(u[h], f"/sales-orders/{oid}/changes", {"lines": [{"product_id": pid, "quantity": jumlah}], "note": "toko minta"})


def _putus(u, amd, aksi="approve", h="mgr"):  # noqa: F811
    return _post(u[h], f"/amendments/{amd}/decision", {"action": aksi, "note": "uji"})


def _pindai(u, oid, pid):  # noqa: F811
    """Pindai satu roll barang itu yang belum diambil."""
    t = next(x for x in _tugas(oid) if x["product_id"] == pid)
    sudah = {e.get("roll_id") for e in t.get("scan_log") or []}
    r = next(e["roll_id"] for a in _so(oid)["allocations"] if a["id"] == t["allocation_id"] for e in a["rolls"] if e["roll_id"] not in sudah)
    return requests.post(f"{BASE}/outbound/tasks/{t['id']}/scan-pick", params={"roll_id": r}, headers=u["adm"], timeout=60)


def _cocok(oid, tanda=""):
    """Tiap barang: dipegang + dikirim = dialokasikan = tugasnya; dipegang + ditunggu = dipesan; roll yang sudah diambil masih dipegang."""
    so = _so(oid)
    assert (so.get("saga_lock") or {}).get("action", "backorder_fill") == "backorder_fill", (tanda, so.get("saga_lock"))
    tugas = _tugas(oid)
    for it in so["items"]:
        p = it["product_id"]
        pegang = sum(r["length_remaining"] for r in DB.inventory_rolls.find({"reserved_ref.id": oid, "product_id": p})) + sum(
            x["qty"] for r in DB.inventory_rolls.find({"length_reservations.ref.id": oid, "product_id": p}) for x in r["length_reservations"] if x["ref"]["id"] == oid)
        alok = sum(a["quantity"] for a in so["allocations"] if a["product_id"] == p)
        tgs = sum(t["quantity"] for t in tugas if t["product_id"] == p)
        assert round(pegang, 2) == round(alok, 2) == round(tgs, 2) == round(it["reserved_qty"], 2), (tanda, p, pegang, alok, tgs, it["reserved_qty"])
        assert round(it["reserved_qty"] + (it.get("backorder_qty") or 0), 2) == it["base_quantity"], (tanda, it)
        assert sum(r["length_remaining"] for r in DB.inventory_rolls.find({"product_id": p})) == 200, tanda
    for t in tugas:
        assert t["picked_qty"] <= t["quantity"] + 0.01, (tanda, t["picked_qty"], t["quantity"])
        for e in t.get("scan_log") or []:
            r = DB.inventory_rolls.find_one({"id": e["roll_id"]})
            assert (r.get("reserved_ref") or {}).get("id") == oid, (tanda, "roll yang sudah diambil lepas", r["roll_no"])
    assert round(so["net_subtotal"]) == round(sum(i["quantity"] * i["price"] for i in so["items"])), tanda
    return so


def _jumlah(so, pid):
    return next((i["quantity"] for i in so["items"] if i["product_id"] == pid), 0)


def _setujui(u, oid, pid, jumlah):  # noqa: F811
    r = _ajukan(u, oid, pid, jumlah)
    assert r.status_code == 200, r.text
    if r.json()["status"] == "pending_approval":
        r = _putus(u, r.json()["id"])
        assert r.status_code == 200, r.text
    return _cocok(oid, jumlah)


def _potong(oid, pid):
    """Panjang yang dicadangkan pesanan ini di roll yang belum dipotong."""
    return sorted(x["qty"] for r in DB.inventory_rolls.find({"length_reservations.ref.id": oid, "product_id": pid}) for x in r["length_reservations"] if x["ref"]["id"] == oid)


def test_roll_potong_diperkecil_dan_diperbesar(u):  # noqa: F811
    """Cadangan potong mengikuti jumlahnya (`$mergeObjects`, tidak dikenal basis uji ringan). Cadangan pesanan lain di roll yang sama tetap."""
    oid, a, _b = _pesan(u)
    so = _setujui(u, oid, a, 70)
    assert _jumlah(so, a) == 70 and _potong(oid, a) == [20]
    induk = DB.inventory_rolls.find_one({"length_reservations.ref.id": oid, "product_id": a})["id"]
    lain = {"id": _uid("rsv"), "ref": {"type": "sales_order", "id": "so_lain_pp27"}, "qty": 15.0, "status": "reserved", "created_at": _kini()}
    DB.inventory_rolls.update_one({"id": induk}, {"$push": {"length_reservations": lain}, "$inc": {"length_reserved": 15.0}})
    for jumlah, potong in ((60, [10]), (55, [5]), (50, []), (62, [12])):
        _setujui(u, oid, a, jumlah)
        assert _potong(oid, a) == potong, (jumlah, _potong(oid, a))
        r = DB.inventory_rolls.find_one({"id": induk})
        assert [x for x in r["length_reservations"] if x["ref"]["id"] != oid] == [lain], (jumlah, "cadangan pesanan lain berubah")
        assert round(r["length_reserved"], 2) == round(sum(x["qty"] for x in r["length_reservations"]), 2), (jumlah, r["length_reserved"])
    assert _pindai(u, oid, a).status_code == 200           # roll utuhnya sudah diambil: hanya potongannya yang masih bisa mengecil
    _setujui(u, oid, a, 54)
    assert _potong(oid, a) == [4]


def test_dikirim_antar_gudang_lawan_disetujui(u):  # noqa: F811
    """Satu roll berangkat ke gudang lain selagi pengurangannya disetujui: pesanan tidak pernah memegang lebih dari yang dipesan."""
    tujuan = _uid("wh")
    DB.warehouses.insert_one({"id": tujuan, "code": tujuan[-6:], "name": "Gudang Uji Tujuan", "active": True, "is_active": True, "city": "Bandung", "zones": [], "roles": ["storage"],
                              "sharing_mode": "shared", "entity_ids": []})
    lihat = set()
    for jeda in JEDA:
        oid, a, _b = _pesan(u)
        roll = DB.inventory_rolls.find_one({"reserved_ref.id": oid, "product_id": a})["id"]
        r = _post(u["adm"], "/transfers", {"source_warehouse_id": W, "dest_warehouse_id": tujuan, "owner_entity_id": ENT, "sales_order_id": oid,
                                           "items": [{"product_id": a, "qty": 0, "roll_ids": [roll]}]})
        assert r.status_code == 200, r.text
        t = r.json()["id"]
        r = _post(u["mgr"], f"/transfers/{t}/approve", {"approved_by": "u"})
        for x in ("picking", "staging"):
            assert r.status_code == 200, r.text
            r = _post(u["adm"], f"/transfers/{t}/status", {"status": x, "updated_by": "u"})
        amd = _ajukan(u, oid, a, 60).json()["id"]
        r, k = _bersama(jeda, lambda: _putus(u, amd), lambda: _post(u["adm"], f"/transfers/{t}/status", {"status": "dispatched", "updated_by": "u"}))
        assert r.status_code == 200 and k.status_code in (200, 409), (jeda, r.text[:200], k.text[:200])
        assert _jumlah(_cocok(oid, jeda), a) == 60, jeda
        lihat.add(DB.inventory_rolls.find_one({"id": roll})["status"])
    assert "in_transit_transfer" in lihat, lihat


def test_pindai_lawan_permintaan_diajukan(u):  # noqa: F811
    """Diajukan lebih dulu: pindainya ditolak sampai diputus. Dipindai lebih dulu: rollnya tetap, dan permintaannya tetap hidup."""
    lihat = set()
    for jeda in JEDA:
        oid, a, _b = _pesan(u)
        p, r = _bersama(jeda, lambda: _pindai(u, oid, a), lambda: _ajukan(u, oid, a, 60))
        assert p.status_code in (200, 409) and r.status_code == 200, (jeda, p.text[:200], r.text[:200])
        amd = r.json()
        assert DB.doc_amendments.find_one({"id": amd["id"]})["status"] == "pending_approval", jeda
        lihat.add(p.status_code)
        assert _pindai(u, oid, a).status_code == 409, (jeda, "selama menunggu tidak ada lagi yang diambil")
        assert _putus(u, amd["id"]).status_code == 200, jeda
        so = _cocok(oid, jeda)
        assert _jumlah(so, a) == 60, jeda
    assert lihat == {200, 409}, lihat


def test_pindai_lawan_disetujui(u):  # noqa: F811
    """Barang lain dipindai selagi pengurangannya disetujui: keduanya berlaku. Barang yang sama: ditolak sampai putusannya selesai."""
    for jeda in JEDA:
        oid, a, b = _pesan(u)
        amd = _ajukan(u, oid, a, 40).json()["id"]
        r, p = _bersama(jeda, lambda: _putus(u, amd), lambda: _pindai(u, oid, b if jeda % 40 else a))
        assert r.status_code == 200 and p.status_code in (200, 400, 409), (jeda, r.text[:200], p.text[:200])
        assert _jumlah(_cocok(oid, jeda), a) == 40, jeda


def test_disetujui_lawan_ditarik(u):  # noqa: F811
    lihat = set()
    for jeda in JEDA:
        oid, a, _b = _pesan(u)
        amd = _ajukan(u, oid, a, 40).json()["id"]
        r, t = _bersama(jeda, lambda: _putus(u, amd), lambda: _post(u["adm"], f"/amendments/{amd}/tarik", {"note": "tidak jadi"}))
        assert (r.status_code == 200) != (t.status_code == 200), (jeda, r.text[:200], t.text[:200])
        so, akhir = _cocok(oid, jeda), DB.doc_amendments.find_one({"id": amd})["status"]
        assert (_jumlah(so, a), akhir) == ((40, "applied") if r.status_code == 200 else (100, "withdrawn")), jeda
        lihat.add(akhir)
    assert lihat == {"applied", "withdrawn"}, lihat


def test_dua_permintaan_dan_dua_pemutus(u):  # noqa: F811
    """Dua orang mengajukan bersamaan: satu yang bertahan. Dua orang menyetujuinya bersamaan: berlaku sekali."""
    for jeda in JEDA:
        oid, a, b = _pesan(u)
        x, y = _bersama(jeda, lambda: _ajukan(u, oid, a, 40), lambda: _ajukan(u, oid, b, 60, "mgr"))
        jadi = [r for r in (x, y) if r.status_code == 200]
        assert len(jadi) == 1 and all(r.status_code in (200, 409) for r in (x, y)), (jeda, x.text[:200], y.text[:200])
        amd = jadi[0].json()["id"]
        pemutus = "mgr" if jadi[0] is x else "adm"
        m, n = _bersama(jeda, lambda: _putus(u, amd, h=pemutus), lambda: _putus(u, amd, h=pemutus))
        assert sorted(r.status_code == 200 for r in (m, n)) == [False, True] or m.status_code == n.status_code == 200, (jeda, m.text[:200], n.text[:200])
        so = _cocok(oid, jeda)
        assert so["amendment_count"] == 1 and (_jumlah(so, a), _jumlah(so, b)) == ((40, 100) if jadi[0] is x else (100, 60)), jeda


def test_dikirim_lawan_disetujui(u):  # noqa: F811
    """Merah berangkat selagi pengurangan linen disetujui: nilai yang ditagih akhirnya sama dengan nilai pesanan."""
    for jeda in JEDA[1:-1]:
        oid, a, b = _pesan(u)
        for _ in range(2):
            assert _pindai(u, oid, a).status_code == 200
        r = _post(u["mgr"], f"/outbound/so/{oid}/loading-check/override", {"reason": "uji tanpa tag dicek manual"})
        assert r.status_code == 200, r.text
        amd = _ajukan(u, oid, b, 50).json()["id"]
        t = next(x for x in _tugas(oid) if x["product_id"] == a)
        d, r = _bersama(jeda, lambda: _post(u["adm"], f"/outbound/tasks/{t['id']}/dispatch"), lambda: _putus(u, amd))
        assert d.status_code == 200 and r.status_code == 200, (jeda, d.text[:200], r.text[:200])
        so = _so(oid)
        assert so["status"] == "partially_shipped" and _jumlah(so, b) == 50, (jeda, so["status"])
        assert _pindai(u, oid, b).status_code == 200
        _post(u["mgr"], f"/outbound/so/{oid}/loading-check/override", {"reason": "uji tanpa tag dicek manual"})
        t = next(x for x in _tugas(oid) if x["product_id"] == b)
        assert _post(u["adm"], f"/outbound/tasks/{t['id']}/dispatch").status_code == 200, jeda
        so = _so(oid)
        sj = [s["id"] for s in DB.shipments.find({"order_id": oid})]
        buku = sum(j["total_debit"] for j in DB.journal_entries.find({"source_type": "shipment_revenue", "source_id": {"$in": sj}, "status": {"$ne": "void"}}))
        assert so["status"] == "shipped" and round(buku) == round(so["grand_total"]), (jeda, so["status"], buku, so["grand_total"])
