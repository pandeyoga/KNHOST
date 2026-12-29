"""ADAPTASI P1b — Barang Keluar Manual (BKL), backend
(`docs/superpowers/specs/2026-12-20-mode-adaptasi-inventory-design.md` §6.2, §6.8 B-3/B-4, §7).

PT uji `ent_kanda`; mode adaptasi lewat API pengaturan.

    python -m pytest backend/tests_mem/test_ADP2_barang_keluar_manual.py -n 0 -q
"""
import uuid
from typing import Any, Dict

import pytest

PT = "ent_kanda"
URL = "/api/inventory/manual-issues"


async def _mode(klien, kepala_admin, aktif: bool, pt: str = PT) -> None:
    r = await klien.put("/api/config/values", headers=kepala_admin, json={"items": [{
        "key": "inventory.mode_adaptasi", "value": aktif, "scope_type": "entity", "scope_id": pt,
        "reason": "uji Barang Keluar Manual"}]})
    assert r.status_code == 200, r.text


@pytest.fixture(scope="module")
async def h(sesi):
    return await sesi("admin@kainnusantara.id", entitas=PT)


@pytest.fixture(scope="module")
async def mode_aktif(klien, kepala_admin):
    await _mode(klien, kepala_admin, True)


async def _gudang(db) -> Dict[str, Any]:
    t = uuid.uuid4().hex[:6]
    bins = {k: f"bin_adp2_{t}_{k}" for k in ("A", "B")}
    wh = {"id": f"wh_adp2_{t}", "code": f"ADP2-{t}", "name": f"Gudang Uji BKL {t}", "roles": ["storage"],
          "sharing_mode": "shared", "entity_ids": [], "active": True, "is_active": True,
          "zones": [{"id": f"zone_adp2_{t}", "name": "Zona Z", "code": "Z", "racks": [
              {"id": f"rack_adp2_{t}", "name": "Rak R", "code": "R",
               "bins": [{"id": bid, "code": k, "name": k} for k, bid in bins.items()]}]}]}
    await db.warehouses.insert_one(dict(wh))
    return {"id": wh["id"], "bins": bins}


async def _produk(db) -> str:
    pid = f"prod_adp2_{uuid.uuid4().hex[:6]}"
    await db.products.insert_one({"id": pid, "sku": pid.upper(), "name": f"Kain {pid}", "base_unit": "meter",
                                  "grade": "A", "harga_pokok": 10000, "status": "active"})
    return pid


async def _roll(db, wh, pid, panjang: float = 50.0, *, places: int = 2, **ubah) -> Dict[str, Any]:
    from services.roll_service import create_inbound_roll
    r = await create_inbound_roll(pid, wh["id"], PT, panjang, lot="LOT 9", bin_id=wh["bins"]["A"], qty_places=places,
                                  acquired_via="manual_receipt", movement_type="manual_receipt", ref_id="bmm_uji",
                                  movement_meta={"source_doc_id": "bmm_uji", "adaptasi": True})
    if ubah:
        await db.inventory_rolls.update_one({"id": r["id"]}, {"$set": ubah})
    return await db.inventory_rolls.find_one({"id": r["id"]}, {"_id": 0})


def _isi(wh, *baris, tujuan: str = "dijual_luar", **kepala) -> Dict[str, Any]:
    return {"warehouse_id": wh["id"], "tujuan": tujuan, "recipient_name": "Toko Uji", "vehicle": "B 1234 UJ",
            "driver": "Pak Sopir", "note": kepala.pop("note", "uji BKL"),
            "lines": [{"roll_id": b[0], "qty": b[1]} if isinstance(b, tuple) else {"roll_id": b} for b in baris],
            **kepala}


async def _draf(klien, h, body) -> Dict[str, Any]:
    r = await klien.post(URL, headers=h, json=body)
    assert r.status_code == 200, r.text
    return r.json()


async def _post(klien, h, d) -> Any:
    return await klien.post(f"{URL}/{d['id']}/post", headers=h)


async def _saldo(db, wh, pid) -> float:
    b = await db.inventory_balances.find_one({"product_id": pid, "warehouse_id": wh["id"], "owner_entity_id": PT},
                                             {"_id": 0}) or {}
    return float(b.get("on_hand_qty") or 0)


async def _sigma(db, wh, pid) -> Dict[str, float]:
    """Σ mutasi (bertanda) vs Σ panjang roll fisik di segmen — dasar pemeriksaan diri laporan mutasi (tanpa SELISIH)."""
    from services.movement_catalog import status_fisik
    movs = [m async for m in db.inventory_movements.find({"product_id": pid, "warehouse_id": wh["id"]}, {"_id": 0})]
    fisik = [r async for r in db.inventory_rolls.find({"product_id": pid, "warehouse_id": wh["id"],
                                                       "status": {"$in": list(status_fisik())}}, {"_id": 0})]
    return {"mutasi": round(sum(float(m["quantity"]) for m in movs), 4),
            "fisik": round(sum(float(r["length_remaining"]) for r in fisik), 4)}


# ── mode ─────────────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_mode_mati_ditolak(klien, db, h, kepala_admin):
    await _mode(klien, kepala_admin, False)
    try:
        wh, pid = await _gudang(db), await _produk(db)
        r1 = await _roll(db, wh, pid)
        r = await klien.post(URL, headers=h, json=_isi(wh, r1["id"]))
        assert r.status_code == 403 and r.json()["detail"]["code"] == "MODE_ADAPTASI_MATI", r.text
        await db.manual_issues.insert_one({
            "id": "bkl_adp2_lama", "number": "BKL-2612-9999", "entity_id": PT, "warehouse_id": wh["id"],
            "date": "2026-12-01", "tujuan": "dijual_luar", "status": "draft", "adaptasi": True, "error": None,
            "lines": [{"line_id": "ln_1", "roll_id": r1["id"], "qty": None}], "issued": []})
        sebelum = await db.manual_issues.find_one({"id": "bkl_adp2_lama"}, {"_id": 0})
        r = await klien.post(f"{URL}/bkl_adp2_lama/post", headers=h)
        assert r.status_code == 403 and r.json()["detail"]["code"] == "MODE_ADAPTASI_MATI", r.text
        assert await db.manual_issues.find_one({"id": "bkl_adp2_lama"}, {"_id": 0}) == sebelum   # tanpa tulisan
        assert (await db.inventory_rolls.find_one({"id": r1["id"]}))["status"] == "available"
        assert (await klien.get(f"{URL}/bkl_adp2_lama", headers=h)).status_code == 200
    finally:
        await _mode(klien, kepala_admin, True)


# ── keluar utuh / internal / sebagian ────────────────────────────────────────────────────────────────────────────────
async def test_keluar_utuh_dijual_delivered(klien, db, h, mode_aktif):
    from services import roll_state as rs
    assert rs.allowed("reserved", "delivered") and not rs.allowed("delivered", "reserved")   # tabel FIX-10 + B-4
    wh, pid = await _gudang(db), await _produk(db)
    r1 = await _roll(db, wh, pid, 50)
    assert await _saldo(db, wh, pid) == 50
    jurnal = await db.journal_entries.count_documents({})
    d = await _draf(klien, h, _isi(wh, r1["id"]))
    assert d["number"].startswith("BKL-") and d["status"] == "draft" and d["adaptasi"] is True and d["petunjuk"]
    assert d["lines"][0]["tersedia"] is True and d["lines"][0]["roll_no"] == r1["roll_no"]
    assert (await db.inventory_rolls.find_one({"id": r1["id"]}))["status"] == "available"   # draf tidak memesan
    r = await _post(klien, h, d)
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["status"] == "posted" and p["posted_by"]["name"] and p["error"] is None
    assert p["issued"] == [{"roll_id": r1["id"], "roll_no": r1["roll_no"], "qty": 50.0, "unit": "meter",
                            "status_akhir": "delivered", "child_of": None}]
    assert p["parents_needing_label"] == [] and p["status_akhir"] == "delivered"
    roll = await db.inventory_rolls.find_one({"id": r1["id"]}, {"_id": 0})
    assert roll["status"] == "delivered" and roll["manual_issue"]["number"] == p["number"]
    assert [(x.get("from"), x["status"]) for x in roll["status_history"]][-2:] == [("available", "reserved"),
                                                                                  ("reserved", "delivered")]
    movs = await db.inventory_movements.find({"source_doc_id": d["id"]}, {"_id": 0}).to_list(10)
    assert len(movs) == 1
    m = movs[0]
    assert (m["movement_type"], m["quantity"], m["adaptasi"], m["roll_id"]) == ("manual_issue", -50.0, True, r1["id"])
    assert m["actor_name"] and m["source_document"] == p["number"] and m["from_bin_code"] == "A"
    assert await _saldo(db, wh, pid) == 0
    assert await db.journal_entries.count_documents({}) == jurnal   # A-1: tanpa jurnal
    s = await _sigma(db, wh, pid)
    assert s["mutasi"] == s["fisik"] == 0
    # klik ganda / kirim ulang
    r = await _post(klien, h, d)
    assert r.status_code == 409 and "diposting" in r.json()["detail"]["message"], r.text
    assert await db.inventory_movements.count_documents({"source_doc_id": d["id"]}) == 1


async def test_keluar_internal_consumed(klien, db, h, mode_aktif):
    wh, pid = await _gudang(db), await _produk(db)
    r1 = await _roll(db, wh, pid, 30)
    d = await _draf(klien, h, _isi(wh, r1["id"], tujuan="internal"))
    r = await _post(klien, h, d)
    assert r.status_code == 200, r.text
    roll = await db.inventory_rolls.find_one({"id": r1["id"]}, {"_id": 0})
    assert roll["status"] == "consumed" and roll["consumed_ref"] == d["id"]
    assert r.json()["issued"][0]["status_akhir"] == "consumed"
    assert await _saldo(db, wh, pid) == 0


async def test_keluar_sebagian_potong(klien, db, h, mode_aktif):
    wh, pid = await _gudang(db), await _produk(db)
    r1 = await _roll(db, wh, pid, 50)
    d = await _draf(klien, h, _isi(wh, (r1["id"], "20")))   # teks qty diterima (koma/titik desimal)
    r = await _post(klien, h, d)
    assert r.status_code == 200, r.text
    p = r.json()
    (x,) = p["issued"]
    assert x["child_of"] == r1["id"] and x["qty"] == 20 and x["status_akhir"] == "delivered" and x["roll_id"] != r1["id"]
    assert p["parents_needing_label"] == [r1["id"]]
    anak = await db.inventory_rolls.find_one({"id": x["roll_id"]}, {"_id": 0})
    induk = await db.inventory_rolls.find_one({"id": r1["id"]}, {"_id": 0})
    assert anak["status"] == "delivered" and anak["parent_roll_id"] == r1["id"] and anak["length_remaining"] == 20
    assert induk["status"] == "available" and induk["length_remaining"] == 30
    movs = await db.inventory_movements.find({"source_doc_id": d["id"]}, {"_id": 0}).to_list(10)
    assert [(m["roll_id"], m["quantity"]) for m in movs] == [(anak["id"], -20.0)]   # induk tanpa mutasi
    s = await _sigma(db, wh, pid)
    assert s["mutasi"] == s["fisik"] == 30   # Σ mutasi = Σ roll fisik (tanpa SELISIH)
    assert await _saldo(db, wh, pid) == 30


async def test_potong_presisi_empat_desimal(klien, db, h, mode_aktif):
    """Roll BMM disimpan 4 desimal (55 yd = 50,292 m): induk + anak = panjang asal persis (tanpa susut 2 desimal)."""
    wh, pid = await _gudang(db), await _produk(db)
    r1 = await _roll(db, wh, pid, 50.292, places=4)
    assert r1["length_remaining"] == 50.292
    d = await _draf(klien, h, _isi(wh, (r1["id"], 20)))
    r = await _post(klien, h, d)
    assert r.status_code == 200, r.text
    induk = await db.inventory_rolls.find_one({"id": r1["id"]}, {"_id": 0})
    anak = await db.inventory_rolls.find_one({"id": r.json()["issued"][0]["roll_id"]}, {"_id": 0})
    assert induk["length_remaining"] == 30.292 and induk["length_initial"] == 30.292
    assert round(induk["length_remaining"] + anak["length_remaining"], 4) == 50.292
    s = await _sigma(db, wh, pid)
    assert s["mutasi"] == s["fisik"] == 30.292


async def test_qty_sama_atau_lebih_jadi_utuh(klien, db, h, mode_aktif):
    wh, pid = await _gudang(db), await _produk(db)
    a, b = await _roll(db, wh, pid, 50), await _roll(db, wh, pid, 50)
    d = await _draf(klien, h, _isi(wh, (a["id"], 50), (b["id"], 60)))
    r = await _post(klien, h, d)
    assert r.status_code == 200, r.text
    assert [(x["roll_id"], x["qty"], x["child_of"]) for x in r.json()["issued"]] == [(a["id"], 50.0, None),
                                                                                     (b["id"], 50.0, None)]
    assert await db.inventory_rolls.count_documents({"parent_roll_id": {"$in": [a["id"], b["id"]]}}) == 0
    assert r.json()["parents_needing_label"] == []


async def test_qty_nol_negatif_400(klien, db, h, mode_aktif):
    wh, pid = await _gudang(db), await _produk(db)
    a = await _roll(db, wh, pid, 50)
    for qty in (0, -5, "0", "-1,5"):
        r = await klien.post(URL, headers=h, json=_isi(wh, (a["id"], qty)))
        assert r.status_code == 400 and r.json()["detail"]["code"] == "QTY_TIDAK_SAH", (qty, r.text)


# ── roll tidak tersedia ──────────────────────────────────────────────────────────────────────────────────────────────
async def test_roll_dicadangkan_ditolak(klien, db, h, mode_aktif):
    wh, pid = await _gudang(db), await _produk(db)
    so_id = f"so_adp2_{uuid.uuid4().hex[:8]}"
    await db.sales_orders.insert_one({"id": so_id, "number": "KND/SO-UJI-0009", "entity_id": PT, "status": "confirmed"})
    bebas = await _roll(db, wh, pid, 40)
    dipesan = await _roll(db, wh, pid, 40)
    d = await _draf(klien, h, _isi(wh, bebas["id"], dipesan["id"]))
    # roll keburu dicadangkan SO SESUDAH draf dibuat
    await db.inventory_rolls.update_one({"id": dipesan["id"]}, {"$set": {
        "status": "reserved", "reserved_ref": {"type": "sales_order", "id": so_id}}})
    g = (await klien.get(f"{URL}/{d['id']}", headers=h)).json()
    tanda = {ln["roll_id"]: (ln["tersedia"], ln["alasan_tidak_tersedia"]) for ln in g["lines"]}
    assert tanda[bebas["id"]] == (True, "") and tanda[dipesan["id"]][0] is False
    assert "KND/SO-UJI-0009" in tanda[dipesan["id"]][1]
    sebelum = await db.manual_issues.find_one({"id": d["id"]}, {"_id": 0})
    r = await _post(klien, h, d)
    assert r.status_code == 409, r.text
    assert "KND/SO-UJI-0009" in r.json()["detail"]["message"] and dipesan["roll_no"] in r.json()["detail"]["message"]
    assert (await db.inventory_rolls.find_one({"id": bebas["id"]}))["status"] == "available"   # baris lain tidak keluar
    doc = await db.manual_issues.find_one({"id": d["id"]}, {"_id": 0})
    assert doc == sebelum and doc["status"] == "draft"
    assert await db.inventory_movements.count_documents({"source_doc_id": d["id"]}) == 0


async def test_roll_bukan_available_ditolak(klien, db, h, mode_aktif):
    wh, pid = await _gudang(db), await _produk(db)
    a = await _roll(db, wh, pid, 40, status="hold")
    d = await _draf(klien, h, _isi(wh, a["id"]))
    r = await _post(klien, h, d)
    assert r.status_code == 409 and "sedang ditahan. Lepas tahanannya dulu" in r.json()["detail"]["message"], r.text   # PP-06 — satu kalimat
    assert (await db.manual_issues.find_one({"id": d["id"]}))["status"] == "draft"


async def test_lainnya_keterangan_wajib(klien, db, h, mode_aktif):
    wh, pid = await _gudang(db), await _produk(db)
    a = await _roll(db, wh, pid, 40)
    r = await klien.post(URL, headers=h, json=_isi(wh, a["id"], tujuan="lainnya", note=""))
    assert r.status_code == 400 and r.json()["detail"]["code"] == "KETERANGAN_WAJIB", r.text
    r = await klien.post(URL, headers=h, json=_isi(wh, a["id"], tujuan="tidak_ada"))
    assert r.status_code == 400 and r.json()["detail"]["code"] == "TUJUAN_TIDAK_DIKENAL", r.text
    d = await _draf(klien, h, _isi(wh, a["id"], tujuan="lainnya", note="dipinjam pameran"))
    assert d["status_akhir"] == "delivered" and d["tujuan_label"] == "Lainnya"


async def test_validasi_draf(klien, db, h, mode_aktif):
    wh, pid = await _gudang(db), await _produk(db)
    a = await _roll(db, wh, pid, 40)
    lain = await _gudang(db)
    b = await _roll(db, lain, pid, 40)
    kasus = [(_isi(wh, a["id"], a["id"]), "ROLL_GANDA"), (_isi(wh, "roll_tidak_ada"), "ROLL_TIDAK_ADA"),
             (_isi(wh, b["id"]), "ROLL_GUDANG_LAIN"), ({**_isi(wh, a["id"]), "customer_id": "cust_x"}, "PELANGGAN_TIDAK_ADA"),
             ({**_isi(wh, a["id"]), "date": "2999-01-01"}, "TANGGAL_TIDAK_SAH")]
    for body, kode in kasus:
        r = await klien.post(URL, headers=h, json=body)
        assert r.status_code == 400 and r.json()["detail"]["code"] == kode, (kode, r.text)


# ── kontrol dua orang ────────────────────────────────────────────────────────────────────────────────────────────────
async def test_kontrol_dua_orang(klien, db, kepala_admin, akun, sesi, mode_aktif):
    from services.dual_control import pesan_tolak
    kunci = "kontrol.barang_keluar_manual.min_orang"
    r = await klien.put("/api/config/values", headers=kepala_admin, json={"items": [{
        "key": kunci, "value": "2", "scope_type": "entity", "scope_id": PT, "reason": "uji BKL dua orang"}]})
    assert r.status_code == 200, r.text
    try:
        h1 = await sesi(await akun("manager", entitas=(PT,)), entitas=PT)
        h2 = await sesi(await akun("manager", entitas=(PT,)), entitas=PT)
        wh, pid = await _gudang(db), await _produk(db)
        a = await _roll(db, wh, pid, 40)
        d = await _draf(klien, h1, _isi(wh, a["id"]))
        r = await _post(klien, h1, d)
        assert r.status_code == 403 and r.json()["detail"] == pesan_tolak("barang_keluar_manual"), r.text
        assert (await db.manual_issues.find_one({"id": d["id"]}))["status"] == "draft"
        assert (await db.inventory_rolls.find_one({"id": a["id"]}))["status"] == "available"
        r = await _post(klien, h2, d)
        assert r.status_code == 200, r.text
        assert r.json()["posted_by"]["id"] != d["created_by"]["id"]
    finally:
        r = await klien.post("/api/config/values/clear", headers=kepala_admin, json={
            "key": kunci, "scope_type": "entity", "scope_id": PT, "reason": "pulihkan uji BKL"})
        assert r.status_code == 200, r.text


async def test_izin_manual_out_wajib(klien, db, h, akun, sesi, peran_tanpa_acuan, mode_aktif):
    wh, pid = await _gudang(db), await _produk(db)
    a = await _roll(db, wh, pid, 40)
    lihat = await sesi(await akun(await peran_tanpa_acuan({"inventory": ["view", "manual_in"]}), entitas=(PT,)),
                       entitas=PT)
    assert (await klien.post(URL, headers=lihat, json=_isi(wh, a["id"]))).status_code == 403
    d = await _draf(klien, h, _isi(wh, a["id"]))
    assert (await _post(klien, lihat, d)).status_code == 403
    assert (await klien.get(f"{URL}/{d['id']}", headers=lihat)).status_code == 200


# ── tag RFID ─────────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_tag_rfid_ikut_aturan_kirim(klien, db, h, mode_aktif):
    """Tag roll yang keluar diperlakukan SAMA dengan pengiriman SO: `ship_order_rolls` (kirim SJ) tidak mengubah tag,
    dan BKL juga tidak — tag tetap aktif melekat pada rollnya (gerbang menilai status roll)."""
    from services import rfid_service, roll_service
    wh, pid = await _gudang(db), await _produk(db)
    bkl_roll, so_roll = await _roll(db, wh, pid, 40), await _roll(db, wh, pid, 40)
    t_bkl = await rfid_service.encode_tag(bkl_roll["id"], [PT])
    t_so = await rfid_service.encode_tag(so_roll["id"], [PT])
    # pembanding: kirim SO
    so_id = f"so_adp2t_{uuid.uuid4().hex[:8]}"
    await db.inventory_rolls.update_one({"id": so_roll["id"]}, {"$set": {"status": "reserved",
                                                                         "reserved_ref": {"type": "sales_order",
                                                                                          "id": so_id}}})
    out = await roll_service.ship_order_rolls(so_id, pid, wh["id"], 40, roll_ids=[so_roll["id"]])
    assert out["shipped"] == 40
    tag_so = await db.rfid_tags.find_one({"id": t_so["id"]}, {"_id": 0})
    d = await _draf(klien, h, _isi(wh, bkl_roll["id"]))
    assert (await _post(klien, h, d)).status_code == 200
    tag_bkl = await db.rfid_tags.find_one({"id": t_bkl["id"]}, {"_id": 0})
    assert (tag_so["status"], tag_so["roll_id"]) == ("active", so_roll["id"])
    assert (tag_bkl["status"], tag_bkl["roll_id"]) == (tag_so["status"], bkl_roll["id"])   # perlakuan sama
    assert (await db.inventory_rolls.find_one({"id": bkl_roll["id"]}))["rfid_tag_id"] == t_bkl["id"]


async def test_roll_lookup_qr_dan_nomor(klien, db, h, mode_aktif):
    from services import rfid_service
    wh, pid = await _gudang(db), await _produk(db)
    a = await _roll(db, wh, pid, 40)
    tag = await rfid_service.encode_tag(a["id"], [PT])
    j1 = (await klien.get(f"{URL}/roll-lookup", headers=h, params={"code": a["roll_no"]})).json()   # nomor = isi QR
    j2 = (await klien.get(f"{URL}/roll-lookup", headers=h, params={"code": tag["epc"].lower()})).json()   # EPC
    assert j1["roll_id"] == j2["roll_id"] == a["id"] and j1["tersedia"] is True and j1["alasan"] == ""
    assert set(j1) >= {"roll_id", "roll_no", "product_name", "lot", "qty", "unit", "status", "tersedia", "alasan"}
    assert j1["lot"] == "LOT 9" and j1["qty"] == 40
    d = await _draf(klien, h, _isi(wh, a["id"]))
    assert (await _post(klien, h, d)).status_code == 200
    j3 = (await klien.get(f"{URL}/roll-lookup", headers=h, params={"code": a["roll_no"]})).json()
    assert j3["tersedia"] is False and "sudah keluar" in j3["alasan"]
    assert (await klien.get(f"{URL}/roll-lookup", headers=h, params={"code": "tidak-ada"})).status_code == 404


async def test_surat_jalan_html(klien, db, h, mode_aktif):
    wh, pid = await _gudang(db), await _produk(db)
    a, b = await _roll(db, wh, pid, 40), await _roll(db, wh, pid, 30)
    d = await _draf(klien, h, _isi(wh, a["id"], (b["id"], 10)))
    p = (await _post(klien, h, d)).json()
    r = await klien.get(f"/api/pdf/render/manual_issue/{d['id']}", headers=h, params={"format": "html"})
    assert r.status_code == 200, r.text[:300]
    assert p["number"] in r.text and "Daftar Kemasan" in r.text
    for x in p["issued"]:
        assert x["roll_no"] in r.text


# ── kompensasi ───────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_gagal_di_tengah_potongan_digabung(klien, db, h, mode_aktif, monkeypatch):
    """Galat sesudah reservasi & potong (sebelum roll keluar): mutasi dihapus, potongan DIGABUNG kembali ke induknya,
    roll utuh dilepas, dokumen kembali draf; posting ulang berhasil persis sekali."""
    from services import movement_service
    wh, pid = await _gudang(db), await _produk(db)
    a, b = await _roll(db, wh, pid, 50.292, places=4), await _roll(db, wh, pid, 40)
    d = await _draf(klien, h, _isi(wh, (a["id"], 20), b["id"]))
    asli, n = movement_service.record_movement, {"k": 0}

    async def _rusak_kedua(**kw):
        if kw.get("movement_type") == "manual_issue":
            n["k"] += 1
            if n["k"] == 2:
                raise RuntimeError("uji: gangguan saat menulis mutasi")
        return await asli(**kw)
    monkeypatch.setattr(movement_service, "record_movement", _rusak_kedua)
    r = await _post(klien, h, d)
    monkeypatch.setattr(movement_service, "record_movement", asli)
    assert r.status_code == 500 and r.json()["detail"]["code"] == "BKL_GAGAL_DIPOSTING", r.text
    induk = await db.inventory_rolls.find_one({"id": a["id"]}, {"_id": 0})
    assert induk["length_remaining"] == 50.292 and induk["length_initial"] == 50.292 and induk["status"] == "available"
    assert await db.inventory_rolls.count_documents({"parent_roll_id": a["id"]}) == 0   # potongan digabung, bukan yatim
    assert (await db.inventory_rolls.find_one({"id": b["id"]}))["status"] == "available"
    assert await db.inventory_movements.count_documents({"source_doc_id": d["id"]}) == 0
    doc = await db.manual_issues.find_one({"id": d["id"]}, {"_id": 0})
    assert doc["status"] == "draft" and doc["error"] and "posting_token" not in doc
    s = await _sigma(db, wh, pid)
    assert s["mutasi"] == s["fisik"] == 90.292
    r = await _post(klien, h, d)
    assert r.status_code == 200, r.text
    assert await db.inventory_movements.count_documents({"source_doc_id": d["id"]}) == 2
    s = await _sigma(db, wh, pid)
    assert s["mutasi"] == s["fisik"] == 30.292


async def test_kompensasi_roll_sudah_keluar_diselesaikan(klien, db, h, mode_aktif, monkeypatch):
    """Galat SESUDAH roll tercatat keluar: status keluar tidak dibalik — dokumen `posting_failed` menyebut rollnya,
    jawaban POSTING_TERHENTI; posting ulang langsung menyelesaikan tanpa menggandakan mutasi."""
    from services import roll_service
    wh, pid = await _gudang(db), await _produk(db)
    a = await _roll(db, wh, pid, 40)
    d = await _draf(klien, h, _isi(wh, a["id"]))
    asli, fase = roll_service.rebuild_balance, {"rusak": True}

    async def _rebuild(p, w, o):
        if fase["rusak"] and (await db.inventory_rolls.find_one({"id": a["id"]}))["status"] == "delivered":
            fase["rusak"] = False
            raise RuntimeError("uji: gangguan sesudah roll keluar")
        return await asli(p, w, o)
    monkeypatch.setattr(roll_service, "rebuild_balance", _rebuild)
    r = await _post(klien, h, d)
    monkeypatch.setattr(roll_service, "rebuild_balance", asli)
    assert r.status_code == 500 and r.json()["detail"]["code"] == "POSTING_TERHENTI", r.text
    assert a["roll_no"] in r.json()["detail"]["message"] and "Posting lagi" in r.json()["detail"]["message"]
    doc = await db.manual_issues.find_one({"id": d["id"]}, {"_id": 0})
    assert doc["status"] == "posting" and doc["posting_failed"] is True and doc["rolls_tertahan"] == [a["id"]]
    assert (await db.inventory_rolls.find_one({"id": a["id"]}))["status"] == "delivered"
    g = (await klien.get(f"{URL}/{d['id']}", headers=h)).json()
    assert "Posting lagi" in g["petunjuk_posting"]
    assert (await klien.post(f"{URL}/{d['id']}/cancel", headers=h, json={})).status_code == 409
    r = await _post(klien, h, d)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "posted" and len(r.json()["issued"]) == 1
    assert await db.inventory_movements.count_documents({"source_doc_id": d["id"]}) == 1
    assert await _saldo(db, wh, pid) == 0


async def test_draf_ubah_batal_dan_daftar(klien, db, h, kepala_admin, mode_aktif):
    wh, pid = await _gudang(db), await _produk(db)
    a, b = await _roll(db, wh, pid, 40), await _roll(db, wh, pid, 40)
    d = await _draf(klien, h, _isi(wh, a["id"]))
    r = await klien.put(f"{URL}/{d['id']}", headers=h, json=_isi(wh, a["id"], (b["id"], "12,5"), tujuan="sampel"))
    assert r.status_code == 200, r.text
    u = r.json()
    assert [ln["qty"] for ln in u["lines"]] == [None, 12.5] and u["tujuan"] == "sampel" and u["updated_by"]["name"]
    j = (await klien.get(URL, headers=h, params={"status": "draft", "warehouse_id": wh["id"]})).json()
    assert [x["id"] for x in j["items"]] == [d["id"]] and "lines" not in j["items"][0] and j["petunjuk"]
    assert j["items"][0]["warehouse_name"]
    r = await klien.post(f"{URL}/{d['id']}/cancel", headers=h, json={"reason": "batal kirim"})
    assert r.status_code == 200 and r.json()["status"] == "cancelled", r.text
    assert (await _post(klien, h, d)).status_code == 409
    assert (await klien.put(f"{URL}/{d['id']}", headers=h, json=_isi(wh, a["id"]))).status_code == 409
    # PT lain tidak melihat dokumen Kanda
    assert (await klien.get(f"{URL}/{d['id']}", headers=kepala_admin)).status_code == 404


async def test_topik_live_posting(klien):
    from services.live_topics import topics_for
    assert topics_for("/api/inventory/manual-issues/bkl_0123456789ab/post") == ["inventory", "rfid"]


# ── tinjauan putaran 1 ───────────────────────────────────────────────────────────────────────────────────────────────
class _KoleksiProksi:
    """`db.inventory_rolls` milik `roll_service` dengan kait SESUDAH `find_one` — meniru penulis lain yang menyelip di
    antara baca dan CAS (balapan sungguhan di MongoDB asli: `tests/test_bp_ADP2_balapan_keluar.py`)."""

    def __init__(self, asli, kait):
        self._asli, self._kait = asli, kait

    def __getattr__(self, nama):
        return getattr(self._asli, nama)

    async def find_one(self, *a, **kw):
        doc = await self._asli.find_one(*a, **kw)
        await self._kait(a[0] if a else kw.get("filter"), doc)
        return doc


class _DbProksi:
    def __init__(self, asli, kait):
        self._asli, self._kait = asli, kait

    def __getattr__(self, nama):
        c = getattr(self._asli, nama)
        return _KoleksiProksi(c, self._kait) if nama == "inventory_rolls" else c

    def __getitem__(self, nama):
        return getattr(self, nama)


async def _semua_panjang(db, rid) -> float:
    """Σ panjang induk + semua potongannya (status apa pun) — dasar 'potong tidak menciptakan/menghilangkan kain'."""
    rolls = [r async for r in db.inventory_rolls.find({"$or": [{"id": rid}, {"parent_roll_id": rid}]}, {"_id": 0})]
    return round(sum(float(r["length_remaining"]) for r in rolls), 4)


def _rusak_sekali_sesudah_keluar(monkeypatch, db, issue_id):
    """Gangguan SEKALI sesudah roll dokumen tercatat keluar (saldo dibangun ulang) → posting `posting_failed`."""
    from services import roll_service
    asli, fase = roll_service.rebuild_balance, {"rusak": True}

    async def _rebuild(p, w, o):
        if fase["rusak"] and await db.inventory_rolls.count_documents({"manual_issue.id": issue_id}):
            fase["rusak"] = False
            raise RuntimeError("uji: gangguan sesudah roll keluar")
        return await asli(p, w, o)
    monkeypatch.setattr(roll_service, "rebuild_balance", _rebuild)
    return lambda: monkeypatch.setattr(roll_service, "rebuild_balance", asli)


async def test_potong_bersamaan_tidak_menimpa_panjang_induk(klien, db, h, mode_aktif, monkeypatch):
    """Temuan 1 — CUT `reserve_specific_rolls`: dokumen lain memotong 10 m dari roll 50 m DI ANTARA baca dan CAS posting
    ini (potong 20). CAS menolak bacaan basi (409, dokumen kembali draf); dulu induk ditulis 50 − 20 = 30 dari bacaan
    basi sehingga potongan 10 m 'ada dua kali' (Σ kain 60 dari 50)."""
    from services import roll_service
    wh, pid = await _gudang(db), await _produk(db)
    r1 = await _roll(db, wh, pid, 50)
    d = await _draf(klien, h, _isi(wh, (r1["id"], 20)))
    asli, sekali = roll_service.db, {"ya": True}

    async def _penyelip(flt, doc):
        if sekali["ya"] and flt == {"id": r1["id"]} and (doc or {}).get("status") == "available":
            sekali["ya"] = False
            await roll_service.reserve_specific_rolls([{"roll_id": r1["id"], "take_qty": 10}],
                                                      {"type": "manual_issue", "id": "bkl_lain", "number": "BKL-LAIN"},
                                                      qty_places=4)
    monkeypatch.setattr(roll_service, "db", _DbProksi(asli, _penyelip))
    r = await _post(klien, h, d)
    monkeypatch.setattr(roll_service, "db", asli)
    assert not sekali["ya"], "penyelip tidak terpanggil"
    assert r.status_code == 409, r.text
    assert await _semua_panjang(db, r1["id"]) == 50   # tidak ada kain yang lahir dua kali
    assert (await db.inventory_rolls.find_one({"id": r1["id"]}))["length_remaining"] == 40
    doc = await db.manual_issues.find_one({"id": d["id"]}, {"_id": 0})
    assert doc["status"] == "draft" and doc["error"]
    assert await db.inventory_movements.count_documents({"source_doc_id": d["id"]}) == 0
    r = await _post(klien, h, d)   # dicoba lagi: membaca panjang terbaru
    assert r.status_code == 200, r.text
    assert (await db.inventory_rolls.find_one({"id": r1["id"]}))["length_remaining"] == 20
    assert await _semua_panjang(db, r1["id"]) == 50


async def test_lanjut_posting_tidak_memeriksa_induk_yang_sudah_dipotong(klien, db, h, mode_aktif, monkeypatch):
    """Temuan 2 — posting terhenti sesudah potongan & roll utuh keluar; induknya lalu dicadangkan SO dan pindah gudang.
    Posting ulang menyelesaikan dokumen (baris tercakup roll yang dipegang dokumen ini tidak diperiksa ulang). Dulu:
    posting 409 (induk) dan batal 409 (roll sudah keluar) → dokumen macet `posting` selamanya."""
    wh, pid = await _gudang(db), await _produk(db)
    induk, utuh = await _roll(db, wh, pid, 50), await _roll(db, wh, pid, 40)
    d = await _draf(klien, h, _isi(wh, (induk["id"], 20), utuh["id"]))
    pulihkan = _rusak_sekali_sesudah_keluar(monkeypatch, db, d["id"])
    r = await _post(klien, h, d)
    pulihkan()
    assert r.status_code == 500 and r.json()["detail"]["code"] == "POSTING_TERHENTI", r.text
    so_id, lain = f"so_adp2l_{uuid.uuid4().hex[:8]}", await _gudang(db)
    await db.sales_orders.insert_one({"id": so_id, "number": "KND/SO-UJI-0042", "entity_id": PT, "status": "confirmed"})
    await db.inventory_rolls.update_one({"id": induk["id"]}, {"$set": {
        "status": "reserved", "reserved_ref": {"type": "sales_order", "id": so_id}, "warehouse_id": lain["id"]}})
    r = await klien.post(f"{URL}/{d['id']}/cancel", headers=h, json={})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "ROLL_SUDAH_KELUAR", r.text
    r = await _post(klien, h, d)
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["status"] == "posted" and len(p["issued"]) == 2 and p["parents_needing_label"] == [induk["id"]]
    assert sorted(x["qty"] for x in p["issued"]) == [20.0, 40.0]
    i = await db.inventory_rolls.find_one({"id": induk["id"]}, {"_id": 0})
    assert (i["status"], i["reserved_ref"]["id"], i["length_remaining"]) == ("reserved", so_id, 30)   # tidak disentuh
    assert await db.inventory_movements.count_documents({"source_doc_id": d["id"]}) == 2
    r = await klien.get(f"/api/pdf/render/manual_issue/{d['id']}", headers=h, params={"format": "html"})
    assert r.status_code == 200, r.text[:300]


async def test_lanjut_sesudah_tujuan_diubah_tidak_menghapus_mutasi(klien, db, h, kepala_admin, mode_aktif, monkeypatch):
    """Temuan 5 — posting terhenti sesudah roll keluar `delivered`; pengaturan tujuan lalu diubah (dijual_luar →
    consumed). Posting ulang tetap memakai status keluar roll dokumen ini: mutasi tidak dihapus, roll tidak disentuh."""
    from services import adaptasi_service
    wh, pid = await _gudang(db), await _produk(db)
    a = await _roll(db, wh, pid, 40)
    d = await _draf(klien, h, _isi(wh, a["id"]))
    pulihkan = _rusak_sekali_sesudah_keluar(monkeypatch, db, d["id"])
    r = await _post(klien, h, d)
    pulihkan()
    assert r.status_code == 500 and r.json()["detail"]["code"] == "POSTING_TERHENTI", r.text
    mov = await db.inventory_movements.find_one({"source_doc_id": d["id"]}, {"_id": 0})
    daftar = [{**t, "status_akhir": "consumed"} if t["kode"] == "dijual_luar" else t
              for t in await adaptasi_service.tujuan_keluar(PT)]
    kunci = "inventory.tujuan_keluar_manual"
    r = await klien.put("/api/config/values", headers=kepala_admin, json={"items": [{
        "key": kunci, "value": daftar, "scope_type": "entity", "scope_id": PT, "reason": "uji BKL tujuan berubah"}]})
    assert r.status_code == 200, r.text
    try:
        r = await _post(klien, h, d)
        assert r.status_code == 200, r.text
        assert r.json()["status_akhir"] == "delivered" and r.json()["issued"][0]["status_akhir"] == "delivered"
        assert (await db.inventory_rolls.find_one({"id": a["id"]}))["status"] == "delivered"
        assert [m["id"] async for m in db.inventory_movements.find({"source_doc_id": d["id"]})] == [mov["id"]]
        s = await _sigma(db, wh, pid)
        assert s["mutasi"] == s["fisik"] == 0
    finally:
        r = await klien.post("/api/config/values/clear", headers=kepala_admin, json={
            "key": kunci, "scope_type": "entity", "scope_id": PT, "reason": "pulihkan uji BKL"})
        assert r.status_code == 200, r.text


async def test_lanjut_baris_yang_dilepas_gagal_keras(klien, db, h, mode_aktif, monkeypatch):
    """Temuan 6 — posting terputus di tengah transisi (roll A keluar, B masih dipegang); B lalu dilepas proses lain.
    Posting ulang GAGAL KERAS menyebut B — tidak ada posting pendek (dokumen tidak `posted` dengan A saja) dan mutasi B
    yang yatim dihapus (Σ mutasi = Σ fisik)."""
    from services import roll_service, roll_state
    wh, pid = await _gudang(db), await _produk(db)
    a, b = await _roll(db, wh, pid, 40), await _roll(db, wh, pid, 30)
    d = await _draf(klien, h, _isi(wh, a["id"], b["id"]))
    asli = roll_state.transition

    async def _sebagian(ids, to, **kw):
        if to == "delivered" and isinstance(ids, list) and len(ids) > 1:
            await asli(ids[:1], to, **kw)
            raise RuntimeError("uji: proses mati di tengah transisi")
        return await asli(ids, to, **kw)
    monkeypatch.setattr(roll_state, "transition", _sebagian)
    r = await _post(klien, h, d)
    monkeypatch.setattr(roll_state, "transition", asli)
    assert r.status_code == 500 and r.json()["detail"]["code"] == "POSTING_TERHENTI", r.text
    assert (await db.inventory_rolls.find_one({"id": a["id"]}))["status"] == "delivered"
    await roll_service._release_rolls_by_ref_id(d["id"])   # proses lain melepas B
    assert (await db.inventory_rolls.find_one({"id": b["id"]}))["status"] == "available"
    r = await _post(klien, h, d)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "POSTING_TERHENTI", r.text   # kode yang diterima klien
    assert b["roll_no"] in r.json()["detail"]["message"] and "tidak lagi dipegang" in r.json()["detail"]["message"]
    doc = await db.manual_issues.find_one({"id": d["id"]}, {"_id": 0})
    assert doc["status"] == "posting" and doc["posting_failed"] is True and not doc.get("issued")
    assert doc["posting_blocked"] == {"code": "BARIS_TIDAK_DIPEGANG", "rolls": [b["roll_no"]]}, doc
    assert [m["roll_id"] async for m in db.inventory_movements.find({"source_doc_id": d["id"]})] == [a["id"]]
    s = await _sigma(db, wh, pid)
    assert s["mutasi"] == s["fisik"] == 30
    # tinjauan 2 — petunjuk layar sesuai keadaan: bukan "tekan Posting lagi", tetapi hubungi admin + nomor roll
    g = (await klien.get(f"{URL}/{d['id']}", headers=h)).json()
    assert "hubungi admin" in g["petunjuk_posting"] and b["roll_no"] in g["petunjuk_posting"], g["petunjuk_posting"]
    assert "Posting lagi" not in g["petunjuk_posting"] and "MODE_ADAPTASI.md" in g["petunjuk_posting"]


async def _potongan_dipegang(db, wh, pid, issue_id, **ubah_induk):
    from services import roll_service
    induk = await _roll(db, wh, pid, 50, **ubah_induk)
    (anak,) = await roll_service.reserve_specific_rolls([{"roll_id": induk["id"], "take_qty": 20}],
                                                        {"type": "manual_issue", "id": issue_id, "number": "BKL-GABUNG"},
                                                        qty_places=4)
    return induk, await db.inventory_rolls.find_one({"id": anak["id"]}, {"_id": 0})


async def test_gabung_potongan_dipegang_dulu_sebelum_induk_ditambah(db, mode_aktif):
    """Temuan 4 — anak yang keburu bertag DI ANTARA baca dan gabung: anak dipegang (CAS) LEBIH DULU, jadi induk tidak
    ditambah dan anak tetap roll sendiri. Dulu induk sudah ditambah 20 sebelum hapus anak gagal (Σ kain 70 dari 50)."""
    from services import manual_issue_service as svc
    wh, pid = await _gudang(db), await _produk(db)
    induk, anak = await _potongan_dipegang(db, wh, pid, "bkl_uji_gabung_1")
    await db.inventory_rolls.update_one({"id": anak["id"]}, {"$set": {"rfid_tag_id": "tag_menyusul"}})
    assert await svc._gabung_ke_induk(anak, "bkl_uji_gabung_1") is False   # `anak` = bacaan basi (tanpa tag)
    assert (await db.inventory_rolls.find_one({"id": induk["id"]}))["length_remaining"] == 30
    assert await db.inventory_rolls.find_one({"id": anak["id"]})
    assert await _semua_panjang(db, induk["id"]) == 50


async def test_gabung_ditolak_bila_potongan_punya_baris_tag(db, mode_aktif):
    """Temuan 4 — potongan yang sudah punya baris `rfid_tags` (mis. `pending_print` dari tugas cetak) tidak digabung:
    menghapusnya meninggalkan tag yatim."""
    from services import manual_issue_service as svc
    wh, pid = await _gudang(db), await _produk(db)
    induk, anak = await _potongan_dipegang(db, wh, pid, "bkl_uji_gabung_2")
    await db.rfid_tags.insert_one({"id": f"tag_{uuid.uuid4().hex[:8]}", "roll_id": anak["id"], "status": "pending_print",
                                   "epc": uuid.uuid4().hex[:24].upper()})
    assert await svc._gabung_ke_induk(anak, "bkl_uji_gabung_2") is False
    assert await db.inventory_rolls.find_one({"id": anak["id"]})
    assert (await db.inventory_rolls.find_one({"id": induk["id"]}))["length_remaining"] == 30


async def test_gabung_memulihkan_berat_induk(db, mode_aktif):
    """Temuan 4 — gabung = kebalikan potong: berat, `secondary_measures.kg`, `weight_estimated`, dan
    `weight_split_children` induk kembali seperti sebelum dipotong; diulang (idempoten) tetap benar."""
    from services import manual_issue_service as svc
    wh, pid = await _gudang(db), await _produk(db)
    induk, anak = await _potongan_dipegang(db, wh, pid, "bkl_uji_gabung_3", weight_kg=10.0,
                                           secondary_measures={"kg": 10.0})
    terpotong = await db.inventory_rolls.find_one({"id": induk["id"]}, {"_id": 0})
    assert terpotong["weight_kg"] == 6 and terpotong["secondary_measures"]["kg"] == 6 and terpotong["weight_estimated"]
    assert await svc._gabung_ke_induk(anak, "bkl_uji_gabung_3") is True
    assert await svc._gabung_ke_induk(anak, "bkl_uji_gabung_3") is True   # diulang: tidak menambah dua kali
    g = await db.inventory_rolls.find_one({"id": induk["id"]}, {"_id": 0})
    assert (g["length_remaining"], g["length_initial"], g["weight_kg"], g["secondary_measures"]["kg"]) == (50, 50, 10, 10)
    assert not g.get("weight_estimated") and g.get("weight_split_children") == [] and g["merged_children"] == [anak["id"]]
    assert not await db.inventory_rolls.find_one({"id": anak["id"]})


async def test_tag_rfid_roll_terpakai_dicabut(klien, db, h, mode_aktif):
    """Temuan 7 — roll keluar `consumed` (pemakaian internal / rusak) mencabut tagnya seperti roll yang habis lewat
    opname (`stock_count_roll_service.retire_tags_of_roll`); roll `delivered` mengikuti kirim SO (tag tetap,
    `test_tag_rfid_ikut_aturan_kirim`)."""
    from services import rfid_service
    wh, pid = await _gudang(db), await _produk(db)
    a = await _roll(db, wh, pid, 40)
    tag = await rfid_service.encode_tag(a["id"], [PT])
    d = await _draf(klien, h, _isi(wh, a["id"], tujuan="rusak"))
    r = await _post(klien, h, d)
    assert r.status_code == 200, r.text
    t = await db.rfid_tags.find_one({"id": tag["id"]}, {"_id": 0})
    assert t["status"] == "retired" and d["number"] in t["retire_reason"]
    roll = await db.inventory_rolls.find_one({"id": a["id"]}, {"_id": 0})
    assert roll["status"] == "consumed" and roll["rfid_tag_id"] is None


async def test_reservasi_sekali_untuk_semua_baris(klien, db, h, mode_aktif, monkeypatch):
    """Temuan 9 — satu panggilan `reserve_specific_rolls` untuk semua baris: saldo segmen dibangun ulang sekali di
    reservasi + sekali sesudah keluar (bukan per baris)."""
    from services import roll_service
    wh, pid = await _gudang(db), await _produk(db)
    a, b, c = await _roll(db, wh, pid, 50), await _roll(db, wh, pid, 40), await _roll(db, wh, pid, 30)
    d = await _draf(klien, h, _isi(wh, (a["id"], 20), b["id"], c["id"]))
    asli_rsv, asli_rb, n = roll_service.reserve_specific_rolls, roll_service.rebuild_balance, {"rsv": 0, "rb": 0}

    async def _rsv(*a_, **kw):
        n["rsv"] += 1
        return await asli_rsv(*a_, **kw)

    async def _rb(p, w, o):
        n["rb"] += (p, w) == (pid, wh["id"])
        return await asli_rb(p, w, o)
    monkeypatch.setattr(roll_service, "reserve_specific_rolls", _rsv)
    monkeypatch.setattr(roll_service, "rebuild_balance", _rb)
    r = await _post(klien, h, d)
    monkeypatch.setattr(roll_service, "reserve_specific_rolls", asli_rsv)
    monkeypatch.setattr(roll_service, "rebuild_balance", asli_rb)
    assert r.status_code == 200, r.text
    assert n == {"rsv": 1, "rb": 2}, n
    assert len(r.json()["issued"]) == 3


async def test_baris_terakhir_kalah_potongan_baris_awal_digabung(klien, db, h, mode_aktif, monkeypatch):
    """Temuan 9 — dengan SATU panggilan reservasi, roll baris ke-3 keburu dicadangkan SO: potongan baris ke-1 DIGABUNG
    kembali ke induknya (bukan tertinggal sebagai roll yatim), roll baris ke-2 dilepas, 409 menyebut SO-nya."""
    from services import dual_control
    wh, pid = await _gudang(db), await _produk(db)
    a, b, c = await _roll(db, wh, pid, 50), await _roll(db, wh, pid, 40), await _roll(db, wh, pid, 30)
    so_id = f"so_adp2r_{uuid.uuid4().hex[:8]}"
    await db.sales_orders.insert_one({"id": so_id, "number": "KND/SO-UJI-0077", "entity_id": PT, "status": "confirmed"})
    d = await _draf(klien, h, _isi(wh, (a["id"], 20), b["id"], c["id"]))
    asli = dual_control.tolak_bila_pelaku_sama

    async def _so_menyelip(*a_, **kw):   # dipanggil `_kerja` tepat sebelum reservasi
        await db.inventory_rolls.update_one({"id": c["id"]}, {"$set": {
            "status": "reserved", "reserved_ref": {"type": "sales_order", "id": so_id}}})
        return await asli(*a_, **kw)
    monkeypatch.setattr(dual_control, "tolak_bila_pelaku_sama", _so_menyelip)
    r = await _post(klien, h, d)
    monkeypatch.setattr(dual_control, "tolak_bila_pelaku_sama", asli)
    assert r.status_code == 409 and "KND/SO-UJI-0077" in r.json()["detail"]["message"], r.text
    ia = await db.inventory_rolls.find_one({"id": a["id"]}, {"_id": 0})
    assert (ia["status"], ia["length_remaining"]) == ("available", 50)
    assert await db.inventory_rolls.count_documents({"parent_roll_id": a["id"]}) == 0
    assert (await db.inventory_rolls.find_one({"id": b["id"]}))["status"] == "available"
    assert (await db.manual_issues.find_one({"id": d["id"]}))["status"] == "draft"


async def test_roll_lookup_mode_semua_pt(klien, db, akun, sesi, mode_aktif):
    """Temuan 10 — tampilan "Semua PT": roll dicari di PT yang boleh diakses pengguna (bukan hanya PT rumah);
    roll PT di luar penugasannya tetap 404."""
    wh, pid = await _gudang(db), await _produk(db)
    a = await _roll(db, wh, pid, 40)
    asing = await _roll(db, wh, pid, 40, owner_entity_id="ent_uji_lain")
    u = await akun("manager", entitas=("ent_ksc", PT))
    semua = await sesi(u, entitas="all")
    j = await klien.get(f"{URL}/roll-lookup", headers=semua, params={"code": a["roll_no"]})
    assert j.status_code == 200 and j.json()["roll_id"] == a["id"] and j.json()["tersedia"] is True, j.text
    assert (await klien.get(f"{URL}/roll-lookup", headers=semua, params={"code": asing["roll_no"]})).status_code == 404
    ksc = await sesi(u, entitas="ent_ksc")   # PT aktif satu: tetap hanya PT itu
    assert (await klien.get(f"{URL}/roll-lookup", headers=ksc, params={"code": a["roll_no"]})).status_code == 404


def test_jenis_nomor_bkl():
    """Temuan 11 — jenis nomor berkode pendek `bkl` (pola `bkm`, `bmm`), awalan tetap `BKL-`."""
    import doc_number_kinds as dnk
    from services import doc_print_inventory as inv
    assert dnk.KINDS["bkl"]["identity_prefix"] == "BKL-" and dnk.KINDS["bkl"]["collection"] == "manual_issues"
    assert "manual_issue" not in dnk.KINDS and inv.KIND_PRINT["bkl"] == "manual_issue"


async def test_surat_jalan_memakai_templat_surat_jalan(klien, db, h, kepala_admin, mode_aktif):
    """Temuan 3 — surat jalan BKL membaca templat Surat Jalan (`shipment`, K-75 "bukan templat baru"): tidak tampil
    sebagai templat sendiri di Desainer PDF, tidak bisa disimpan sendiri, naskah & token Surat Jalan ikut tercetak;
    bisa ditandatangani seperti SJ; hanya dokumen `posted` yang dicetak."""
    from services.pdf_resolvers import DOC_REGISTRY as R
    assert R["manual_issue"]["esignable"] is True and R["manual_issue"]["template_of"] == "shipment"
    tpl = {t["doc_type"] for t in (await klien.get("/api/pdf/templates", headers=kepala_admin)).json()["data"]}
    assert "shipment" in tpl and "manual_issue" not in tpl
    r = await klien.put("/api/pdf/templates/manual_issue", headers=kepala_admin, json={"config": {"intro_text": "x"}})
    assert r.status_code == 400 and "Surat Jalan" in r.json()["detail"], r.text
    assert (await klien.delete("/api/pdf/templates/manual_issue", headers=kepala_admin)).status_code == 400
    r = await klien.put("/api/pdf/templates/shipment", headers=kepala_admin,
                        json={"config": {"intro_text": "Naskah SJ uji {{ekspedisi}} dari {{gudang_asal}}."}})
    assert r.status_code == 200, r.text
    try:
        wh, pid = await _gudang(db), await _produk(db)
        a = await _roll(db, wh, pid, 40)
        d = await _draf(klien, h, _isi(wh, a["id"]))
        r = await klien.get(f"/api/pdf/render/manual_issue/{d['id']}", headers=h, params={"format": "html"})
        assert r.status_code == 409 and "diposting" in r.text, r.text[:300]
        assert (await _post(klien, h, d)).status_code == 200
        r = await klien.get(f"/api/pdf/render/manual_issue/{d['id']}", headers=h, params={"format": "html"})
        assert r.status_code == 200, r.text[:300]
        assert "Naskah SJ uji B 1234 UJ" in r.text and "Gudang Uji BKL" in r.text and a["roll_no"] in r.text
    finally:
        assert (await klien.delete("/api/pdf/templates/shipment", headers=kepala_admin)).status_code == 200


# ── tinjauan putaran 2 ───────────────────────────────────────────────────────────────────────────────────────────────
async def test_potongan_tidak_mewarisi_jejak_gabung(db, mode_aktif):
    """Tinjauan 2 butir 2 — potongan baru tidak mewarisi `merged_children` / `merge_into` induknya (salinan dict induk):
    cucu yang mewarisinya tidak bisa digabung lagi ke induknya sendiri."""
    from services import roll_service
    wh, pid = await _gudang(db), await _produk(db)
    induk = await _roll(db, wh, pid, 50, merged_children=["roll_lama_1"], merge_into="roll_kakek")
    (anak,) = await roll_service.reserve_specific_rolls([{"roll_id": induk["id"], "take_qty": 20}],
                                                        {"type": "manual_issue", "id": "bkl_uji_waris", "number": "BKL-W"},
                                                        qty_places=4)
    a = await db.inventory_rolls.find_one({"id": anak["id"]}, {"_id": 0})
    assert "merged_children" not in a and "merge_into" not in a, a
    assert (await db.inventory_rolls.find_one({"id": induk["id"]}))["merged_children"] == ["roll_lama_1"]


async def test_gabung_batal_melepas_pegangan_basi(db, mode_aktif):
    """Tinjauan 2 butir 2 — pegangan `merge_into` sisa percobaan terputus dilepas saat gabung batal karena potongan
    keburu punya baris tag / bertag (tidak terbawa ke roll tersendiri)."""
    from services import manual_issue_service as svc
    wh, pid = await _gudang(db), await _produk(db)
    for k, tandai in enumerate(("baris_tag", "rfid_tag_id")):
        issue = f"bkl_uji_basi_{k}"
        induk, anak = await _potongan_dipegang(db, wh, pid, issue)
        await db.inventory_rolls.update_one({"id": anak["id"]}, {"$set": {"merge_into": induk["id"]}})   # sisa langkah 1
        if tandai == "baris_tag":
            await db.rfid_tags.insert_one({"id": f"tag_{uuid.uuid4().hex[:8]}", "roll_id": anak["id"],
                                           "status": "pending_print", "epc": uuid.uuid4().hex[:24].upper()})
        else:
            await db.inventory_rolls.update_one({"id": anak["id"]}, {"$set": {"rfid_tag_id": "tag_menyusul"}})
        assert await svc._gabung_ke_induk(anak, issue) is False, tandai
        a = await db.inventory_rolls.find_one({"id": anak["id"]}, {"_id": 0})
        assert a and "merge_into" not in a, (tandai, a)
        assert (await db.inventory_rolls.find_one({"id": induk["id"]}))["length_remaining"] == 30


async def test_pusat_dokumen_tidak_kekurangan_baris(klien, db, h, mode_aktif):
    """Tinjauan 2 butir 3 — Pusat Dokumen menyaring draf BKL di kueri MongoDB (bukan sesudah `limit`): draf terbaru tidak
    membuat daftar ber-`limit` kosong/pendek."""
    wh, pid = await _gudang(db), await _produk(db)
    a, b = await _roll(db, wh, pid, 40), await _roll(db, wh, pid, 40)
    sah = await _draf(klien, h, _isi(wh, a["id"]))
    assert (await _post(klien, h, sah)).status_code == 200
    draf = await _draf(klien, h, _isi(wh, b["id"]))   # paling baru, belum diposting
    j = (await klien.get("/api/pdf/documents/manual_issue", headers=h, params={"limit": 1})).json()
    assert j["count"] == 1 and j["documents"][0]["source_id"] != draf["id"], j
    assert (await db.manual_issues.find_one({"id": j["documents"][0]["source_id"]}))["status"] == "posted"


async def test_esign_draf_ditolak_sebelum_otp(klien, db, h, mode_aktif):
    """Tinjauan 2 butir 4 — permintaan tanda tangan elektronik untuk BKL yang belum diposting ditolak SEBELUM OTP terbit
    (aturan cetak yang sama, `not_printable_reason`); sesudah posting boleh."""
    wh, pid = await _gudang(db), await _produk(db)
    a = await _roll(db, wh, pid, 40)
    d = await _draf(klien, h, _isi(wh, a["id"]))
    body = {"doc_type": "manual_issue", "source_id": d["id"], "signer_name": "Penerima Uji"}
    r = await klien.post("/api/esign/request", headers=h, json=body)
    assert r.status_code == 400 and "diposting" in r.json()["detail"], r.text
    assert await db.esign_requests.count_documents({"source_id": d["id"]}) == 0
    assert (await _post(klien, h, d)).status_code == 200
    r = await klien.post("/api/esign/request", headers=h, json=body)
    assert r.status_code == 200, r.text
    assert await db.esign_requests.count_documents({"source_id": d["id"]}) == 1


async def test_token_khusus_sj_terisi_nilai_bkl(klien, db, h, kepala_admin, mode_aktif):
    """Tinjauan 2 butir 5 — token khusus Surat Jalan penjualan di naskah templat Surat Jalan terbaca benar di surat jalan
    BKL: `{{no_pesanan}}` = nomor BKL, `{{pengiriman_ke}}` = penerima (bukan kosong)."""
    r = await klien.put("/api/pdf/templates/shipment", headers=kepala_admin,
                        json={"config": {"intro_text": "Rujukan {{no_pesanan}} untuk {{pengiriman_ke}}."}})
    assert r.status_code == 200, r.text
    try:
        wh, pid = await _gudang(db), await _produk(db)
        a = await _roll(db, wh, pid, 40)
        d = await _draf(klien, h, _isi(wh, a["id"]))
        assert (await _post(klien, h, d)).status_code == 200
        r = await klien.get(f"/api/pdf/render/manual_issue/{d['id']}", headers=h, params={"format": "html"})
        assert r.status_code == 200, r.text[:300]
        assert f"Rujukan {d['number']} untuk Toko Uji." in r.text
    finally:
        assert (await klien.delete("/api/pdf/templates/shipment", headers=kepala_admin)).status_code == 200


# ── Tinjauan akhir m2 / m3 ──────────────────────────────────────────────────────────────────────────────────────────
async def test_m2_rincian_bmm_bkl_ikut_lokasi_kerja(klien, db, akun, sesi, monkeypatch, mode_aktif):
    """Rincian BMM/BKL di gudang di luar lokasi kerja petugas = 404 (pagar sama dengan daftarnya); di dalam = 200."""
    from services import location_scope

    async def _nyala():
        return True
    monkeypatch.setattr(location_scope, "enforced", _nyala)
    wh, lain = await _gudang(db), await _gudang(db)
    await db.manual_receipts.insert_one({"id": f"bmm_m2_{uuid.uuid4().hex[:6]}", "number": "BMM-M2-1", "entity_id": PT,
                                         "warehouse_id": wh["id"], "status": "draft", "lines": [], "roll_ids": [],
                                         "date": "2026-12-21"})
    await db.manual_issues.insert_one({"id": f"bkl_m2_{uuid.uuid4().hex[:6]}", "number": "BKL-M2-1", "entity_id": PT,
                                       "warehouse_id": wh["id"], "status": "draft", "lines": [], "issued": [],
                                       "date": "2026-12-21", "tujuan": "dijual_luar"})
    bmm = await db.manual_receipts.find_one({"number": "BMM-M2-1"}, {"_id": 0})
    bkl = await db.manual_issues.find_one({"number": "BKL-M2-1"}, {"_id": 0})
    petugas = await akun("warehouse", entitas=(PT,))
    for gudang, harap in (([lain["id"]], 404), ([lain["id"], wh["id"]], 200)):
        await db.users.update_one({"id": petugas["id"]}, {"$set": {"location_warehouse_ids": gudang}})
        hp = await sesi(await db.users.find_one({"id": petugas["id"]}, {"_id": 0}), entitas=PT)
        for url, d in (("/api/inventory/manual-receipts", bmm), (URL, bkl)):
            r = await klien.get(f"{url}/{d['id']}", headers=hp)
            assert r.status_code == harap, (url, gudang, r.text)
            if harap == 404:
                assert d["number"] not in r.text
            daftar = (await klien.get(url, headers=hp)).json()["items"]
            assert (d["id"] in {x["id"] for x in daftar}) is (harap == 200), (url, gudang)


async def test_m3_nomor_ikut_pilihan_per_pt(klien, db, h, kepala_admin, mode_aktif):
    """Penomoran Dokumen: format khusus PT untuk BMM/BKL berlaku pada dokumen PT itu (dulu `entity_id` tidak dikirim)."""
    for kind, awal in (("bmm", "MSK-"), ("bkl", "KLR-")):
        r = await klien.put(f"/api/doc-numbering/{kind}", headers=kepala_admin, json={
            "entity_id": PT, "prefix": awal, "width": 4, "date_token": "", "reset": "tidak", "reason": "uji m3"})
        assert r.status_code == 200, r.text
    try:
        wh, pid = await _gudang(db), await _produk(db)
        roll = await _roll(db, wh, pid)
        bkl = await _draf(klien, h, _isi(wh, roll["id"]))
        assert "KLR-" in bkl["number"] and "BKL-" not in bkl["number"], bkl["number"]
        r = await klien.post("/api/inventory/manual-receipts", headers=h, json={
            "warehouse_id": wh["id"], "supplier_name": "CV Uji", "lines": [
                {"product_id": pid, "lot": "LOT 1", "grade": "A", "unit": "yard", "lengths": [10]}]})
        assert r.status_code == 200, r.text
        assert "MSK-" in r.json()["number"] and "BMM-" not in r.json()["number"], r.json()["number"]
    finally:
        for kind in ("bmm", "bkl"):
            await klien.delete(f"/api/doc-numbering/{kind}", headers=kepala_admin, params={"entity_id": PT, "reason": "uji"})
