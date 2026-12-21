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
    assert r.status_code == 409 and "lepas tahan dulu" in r.json()["detail"]["message"], r.text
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
