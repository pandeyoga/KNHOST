"""VP-3 — sembilan temuan tinjauan 28 Des dan harga per warna. Tiap uji menyebut nomor temuannya.

    python -m pytest backend/tests_mem/test_VP3_temuan_tinjauan.py -n 0 -q
"""
from __future__ import annotations

import pytest

import pembantu_kirim as pk
from pembantu_bsk import harga_pt, uid
from pembantu_kirim import KSC, konfirmasi, so_kini, tugas
from pembantu_vp3 import SETUJU, isi, pegang, warna_dunia

pytestmark = pytest.mark.anyio
CAMPUR = {"versi_choice": "approved_mix", "versi_approval": SETUJU}


@pytest.fixture(scope="module")
async def d(db, akun, sesi, kepala_admin):
    return await pk.buat_dunia(db, akun, sesi, kepala_admin)


async def _buat(klien, db, d, *items, status=200, **kw):
    """`items` = (barang, jumlah[, isian baris lain])."""
    t = d["toko"][KSC]
    r = await klien.post("/api/sales-orders", headers=d["h_sales"], json={
        "customer_id": t["id"], "shipping_address_id": t["a"], "entity_id": KSC, "payment_term_code": "NET30",
        "items": [{"product_id": p, "quantity": q, "unit": "meter", **(x[0] if x else {})} for p, q, *x in items], **kw})
    assert r.status_code == status, r.text
    return await so_kini(db, r.json()["id"]) if status == 200 else r.json()["detail"]


async def _kirim(klien, h, jalan, status=200, **body):
    r = await klien.post(f"/api/{jalan}", headers=h, json=body)
    assert r.status_code == status, r.text
    return r.json() if status == 200 else r.json()["detail"]


async def _ubah(klien, d, o, status=200, **body):
    return await _kirim(klien, d["h_sales"], f"sales-orders/{o['id']}/changes", status, note="uji temuan tinjauan", **body)


async def _setujui(klien, d, j):
    if j["status"] == "pending_approval":
        await _kirim(klien, d["adm"], f"amendments/{j['id']}/decision", action="approve", note="boleh")


async def _cabut(klien, d, o, **kw):
    return await _kirim(klien, d["h_sales"], f"sales-orders/{o['id']}/versi-approval/{o['versi_approvals'][0]['id']}/cabut", reason="warnanya beda", **kw)


async def _beda_harga(db, pid, harga):
    await db.products.update_one({"id": pid}, {"$set": {"price": harga}})
    await db.entity_prices.update_many({"product_id": pid}, {"$set": {"sell_price": harga}})


# ── 1. roll pilihan diambil orang lain ──────────────────────────────────────────────────────────────────────────────
async def test_1_roll_pilihan_yang_sudah_diambil_menyebut_sebabnya(klien, db, d):
    a, b = await warna_dunia(db, d, v1=[30, 30, 30], v2=40)
    rol = await db.inventory_rolls.find({"product_id": a}).sort("roll_no", 1).to_list(None)
    per_roll = (a, 60, {"purchase_mode": "roll", "roll_lines": [{"roll_id": r["id"], "take_qty": 30} for r in rol[:2]]})
    await db.inventory_rolls.update_one({"id": rol[0]["id"]}, {"$set": {"status": "reserved", "reserved_ref": {"type": "sales_order", "id": "so_lain"}}})
    await db.inventory_rolls.update_one({"id": rol[2]["id"]}, {"$set": {"status": "reserved", "reserved_ref": {"type": "sales_order", "id": "so_lain"}}})
    for kw in ({}, {"versi_choice": "split"}, {"versi_choice": "wait"}, CAMPUR, {**CAMPUR, "allow_backorder": True}):
        g = await _buat(klien, db, d, per_roll, status=409, **kw)
        assert g["code"] == "ROLL_PILIHAN_DITOLAK" and rol[0]["roll_no"] in g["message"] and "Hapus Katun Pelangi" in g["message"], g
        assert "versi 1 ada 30 meter dan versi 2 ada 40 meter" in g["message"], "orangnya langsung tahu yang tersisa"
        # antrean HP tidak punya keranjang: jawabannya harus ada di sana, dan sebabnya tidak menyebut keranjang
        [op] = g["options"]
        assert op["key"] == "roll_lain" and op["product_id"] == a and rol[0]["roll_no"] in op["sebab"] and "keranjang" not in op["sebab"] + op["help"], op
    assert not await db.inventory_rolls.count_documents({"product_id": {"$in": [a, b]}, "status": "reserved", "reserved_ref.id": {"$ne": "so_lain"}})
    o = await _buat(klien, db, d, (a, 30, {"purchase_mode": "roll", "roll_lines": [{"roll_id": rol[1]["id"], "take_qty": 30}]}))
    assert isi(o) == [(a, 30, 30, 0)], "sesudah rollnya dipilih lagi, pesanannya jadi"
    g = await _buat(klien, db, d, (a, 60), status=409)
    assert g["code"] == "VERSI_TIDAK_CUKUP" and "roll_lain" not in [x["key"] for x in g["options"]], "roll lain yang kurang ditanya seperti pesanan jumlah biasa"


# ── 2. persetujuan dinilai dari keadaan akhir ───────────────────────────────────────────────────────────────────────
async def test_2_ganti_versi_dengan_nama_lain_tetap_minta_persetujuan(klien, db, d):
    a, b = await warna_dunia(db, d, v1=[40, 10], v2=[40, 10])   # roll utuh: mongomock tidak menjalankan pelepasan sebagian panjang
    o = await _buat(klien, db, d, (a, 40))
    akal = {"lines": [{"product_id": a, "remove": True}], "add_items": [{"product_id": b, "quantity": 40}]}
    for _ in range(3):
        g = await _ubah(klien, d, o, 409, **akal)
        assert g["code"] == "VERSI_PERLU_SETUJU" and "pindah dari versi 1 ke versi 2" in g["message"]
    # dua langkah: warnanya dikeluarkan dulu, versi lain dimasukkan belakangan
    (c,) = await warna_dunia(db, d, "Linen Polos", v1=40)
    await _setujui(klien, d, await _ubah(klien, d, o, lines=[{"product_id": a, "remove": True}], add_items=[{"product_id": c, "quantity": 40}]))
    assert [i[0] for i in isi(await so_kini(db, o["id"]))] == [c]
    g = await _ubah(klien, d, o, 409, add_items=[{"product_id": b, "quantity": 10}])
    assert g["code"] == "VERSI_PERLU_SETUJU" and "pindah dari versi 1 ke versi 2" in g["message"], "versi yang terakhir disepakati toko diingat"
    await _setujui(klien, d, await _ubah(klien, d, o, add_items=[{"product_id": a, "quantity": 10}]))
    assert sorted(i[0] for i in isi(await so_kini(db, o["id"]))) == sorted([a, c]), "versi yang semula boleh masuk lagi tanpa ditanya"


async def test_2_versi_yang_dipertahankan_toko_tidak_bisa_ditukar_diam_diam(klien, db, d):
    a, b = await warna_dunia(db, d, v1=80, v2=80)
    await _beda_harga(db, b, 12_000)                    # harganya beda: penyatuannya menunggu manajer, barisnya masih dua
    o = await _buat(klien, db, d, (a, 40), (b, 40), **CAMPUR)
    j = await _cabut(klien, d, o, keep_product_id=a)
    assert j["status"] == "menunggu", j
    amd = await db.doc_amendments.find_one({"doc_id": o["id"], "status": "pending_approval"})
    await _kirim(klien, d["adm"], f"amendments/{amd['id']}/decision", action="reject", note="belum boleh")
    g = await _ubah(klien, d, o, 409, lines=[{"product_id": a, "remove": True}])
    assert g["code"] == "VERSI_PERLU_SETUJU" and "pindah dari versi 1 ke versi 2" in g["message"], "toko mempertahankan versi 1"


# ── 3. campur, dua versi pun belum cukup ────────────────────────────────────────────────────────────────────────────
async def test_3_campur_yang_menjanjikan_pending_benar_benar_pending(klien, db, d):
    a, b = await warna_dunia(db, d, v1=30, v2=20)
    g = await _buat(klien, db, d, (a, 60), status=409)
    assert "sisanya Pending" in next(o["help"] for o in g["options"] if o["key"] == "approved_mix")
    o = await _buat(klien, db, d, (a, 60), **CAMPUR)
    assert round(sum(i["reserved_qty"] for i in o["items"]), 2) == 50 and round(sum(i["backorder_qty"] for i in o["items"]), 2) == 10 and len(o["items"]) == 2


async def test_3_yang_hanya_dijual_dari_stok_tidak_ditawari_pending(klien, db, d):
    a, b = await warna_dunia(db, d, v1=30, v2=20)
    await db.products.update_many({"id": {"$in": [a, b]}}, {"$set": {"exclusive_customer_id": "cus_label", "exclusive_allow_customer_ids": [d["toko"][KSC]["id"]]}})
    g = await _buat(klien, db, d, (a, 60), status=409)
    assert g["options"] == [] and "Kurangi jumlahnya" in g["message"], g
    g = await _buat(klien, db, d, (a, 45), status=409)
    assert [o["key"] for o in g["options"]] == ["approved_mix"], "yang masih cukup bila digabung tetap boleh, asal tokonya setuju"


# ── 4. toko setuju lagi ─────────────────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("mati", [False, True])
async def test_4_setuju_lagi_menggugurkan_penyatuan_yang_menunggu(klien, db, d, monkeypatch, mati):
    from services import permintaan_perubahan_service as pps
    a, b = await warna_dunia(db, d, v1=80, v2=80)
    await _beda_harga(db, b, 12_000)
    o = await _buat(klien, db, d, (a, 40), (b, 40), **CAMPUR)
    assert (await _cabut(klien, d, o, keep_product_id=a))["status"] == "menunggu"
    amd = await db.doc_amendments.find_one({"doc_id": o["id"], "status": "pending_approval"})
    if mati:                                            # servernya mati sesudah persetujuannya tercatat, sebelum permintaannya ditutup
        async def tidak(*_a, **_k):
            return 0
        monkeypatch.setattr(pps, "tutup_penyatuan", tidak)
    await _kirim(klien, d["h_sales"], f"sales-orders/{o['id']}/versi-approval", product_id=b, to_product_id="", approved_by="Pak Joko")
    assert (await db.doc_amendments.find_one({"id": amd["id"]}))["status"] == ("pending_approval" if mati else "rejected")
    for _ in range(2):
        r = await klien.post(f"/api/amendments/{amd['id']}/decision", headers=d["adm"], json={"action": "approve", "note": "boleh"})
        assert r.status_code == 409 and "Pak Joko (toko) sudah setuju lagi" in r.text, r.text
    assert sorted(i[0] for i in isi(await so_kini(db, o["id"]))) == sorted([a, b]) and await pegang(db, o["id"]) == {a: 40, b: 40}


# ── 5. satuan lain dan kiriman yang dipecah ─────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("pesan, bagi", [(550, (200, 350)), (601.37, (100.11, 200.22, 301.04)), (333.33, (333.33,))])
async def test_5_jumlah_dan_kirimannya_tepat_sesudah_dibagi_server(pesan, bagi):
    from types import SimpleNamespace as N
    from schemas import SalesOrderItemIn
    from schemas_kirim import RencanaKirimIn
    from services import versi_warna as vw
    from services.uom_service import to_base
    prods = {p: {"id": p, "base_unit": "yard", "versi_pemasok": n, "kelompok_jual": "t:001", "grade": "A", "name": "KAIN"} for n, p in ((1, "p1"), (2, "p2"))}
    faktor = {("meter", "yard"): 1.0936132983}
    try:
        to_base(prods["p1"], 1.0, "meter", faktor)
    except Exception:  # noqa: BLE001 — bentuk petanya milik uom_service
        from services.uom_service import load_fixed_factors
        faktor = await load_fixed_factors()
    g = vw.Kelompok("t:001|A", {1: (prods["p1"],), 2: (prods["p2"],)})
    dasar = to_base(prods["p1"], pesan, "meter", faktor)
    target = {"p1": round(dasar * 0.61, 2), "p2": round(dasar - round(dasar * 0.61, 2), 2)}
    stok = {"p1": vw._Stok(target["p1"], 0, "9999"), "p2": vw._Stok(target["p2"] + 90, 0, "9999")}
    m = vw._Masalah(g, "VERSI_TIDAK_CUKUP", stok, {"p1": dasar}, {}, 1)
    p = N(items=[SalesOrderItemIn(product_id="p1", quantity=pesan, unit="meter")], rencana_kirim=[
        RencanaKirimIn(cara="kirim", baris=[{"line_id": "p1", "qty": n}]) for n in bagi])
    vw._susun_ulang(p, m, target, faktor)
    jumlah = {i.product_id: i.quantity for i in p.items}
    assert round(sum(jumlah.values()), 2) == pesan, "toko tidak kehilangan atau kelebihan 0,01"
    for pid, q in jumlah.items():
        assert round(sum(b.qty for r in p.rencana_kirim for b in r.baris if b.line_id == pid), 2) == q
    assert [round(sum(b.qty for b in r.baris), 1) for r in p.rencana_kirim] == [round(n, 1) for n in bagi]


# ── 6. harga yang berubah karena versinya ───────────────────────────────────────────────────────────────────────────
async def test_6_harga_yang_berbeda_disebut_sebelum_memilih(klien, db, d):
    a, b = await warna_dunia(db, d, v1=30, v2=80)
    await _beda_harga(db, b, 12_000)
    g = await _buat(klien, db, d, (a, 50), status=409)
    kata = "Harganya berbeda: versi 1 Rp 10.000, versi 2 Rp 12.000 per meter."
    bantu = {o["key"]: o["help"] for o in g["options"]}
    assert kata in g["message"] and kata in bantu["ganti"] and kata in bantu["approved_mix"] and "Harganya" not in bantu["split"], g
    await _beda_harga(db, b, 10_000)
    assert "Harganya" not in (await _buat(klien, db, d, (a, 50), status=409))["message"], "harga sama tidak disebut"


# ── 9. ringan ───────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_9_kalimat_cabut_sesuai_yang_terjadi_dan_riwayat_tanpa_mutu(klien, db, d):
    a, b = await warna_dunia(db, d, "Katun Mutu AZ", v1=200, v2=80)
    await db.products.update_many({"id": {"$in": [a, b]}}, {"$set": {"grade": "AZ"}})
    o = await _buat(klien, db, d, (a, 40), (b, 40), **CAMPUR)
    j = await _cabut(klien, d, o, keep_product_id=a)
    assert j["message"].endswith("jumlahnya dicadangkan dari versi 1."), j
    p = await _buat(klien, db, d, (a, 40))
    j = await _ubah(klien, d, p, lines=[{"product_id": a, "replace_with": b}], versi_approval=SETUJU)
    (c,) = [x for x in j["changes"] if x["field"] == "replace"]
    assert (c["from"], c["to"]) == ("Katun Mutu (versi 1)", "Katun Mutu (versi 2)"), c


async def test_9_versi_yang_ditahan_tidak_bisa_dipindai(klien, db, d):
    """PP-27 — yang ditahan hanya versi yang sebagian rollnya sudah diambil; versi yang belum disentuh langsung disatukan (uji berikutnya)."""
    a, b = await warna_dunia(db, d, v1=80, v2=[20, 20])
    o = await _buat(klien, db, d, (a, 80), (b, 40), **CAMPUR)
    await konfirmasi(klien, d, o["id"])
    t = {x["product_id"]: x for x in await tugas(db, o["id"])}
    rol = [r["id"] async for r in db.inventory_rolls.find({"product_id": b})]
    pindai = lambda r: klien.post(f"/api/outbound/tasks/{t[b]['id']}/scan-pick", headers=d["h_gdg"], params={"roll_id": r})  # noqa: E731
    assert (await pindai(rol[0])).status_code == 200
    assert (await _cabut(klien, d, o, keep_product_id=a))["status"] == "tertahan"
    for _ in range(2):
        r = await pindai(rol[1])
        assert r.status_code == 409 and r.json()["detail"]["code"] == "VERSI_DITAHAN" and "Biarkan di rak, siapkan versi 1 saja" in r.text, r.text
        r = await klien.post(f"/api/wms/tasks/{t[b]['id']}/advance", headers=d["h_gdg"])
        assert r.status_code == 409 and "VERSI_DITAHAN" in r.text, r.text


async def test_9_versi_yang_belum_disentuh_disatukan_walau_versi_lain_sudah_diambil(klien, db, d):
    """PP-27 (PG-721) — dulu satu roll versi 1 yang dipindai mengunci juga versi 2 yang masih di rak: orangnya disuruh menunggu semuanya dikirim."""
    a, b = await warna_dunia(db, d, v1=80, v2=40)
    o = await _buat(klien, db, d, (a, 80), (b, 40), **CAMPUR)
    await konfirmasi(klien, d, o["id"])
    ta = next(x for x in await tugas(db, o["id"]) if x["product_id"] == a)
    rol = (await db.inventory_rolls.find_one({"product_id": a}))["id"]
    assert (await klien.post(f"/api/outbound/tasks/{ta['id']}/scan-pick", headers=d["h_gdg"], params={"roll_id": rol})).status_code == 200
    j = await _cabut(klien, d, o, keep_product_id=a)
    assert j["status"] == "berlaku" and "40" in j["message"], j
    kini = await db.sales_orders.find_one({"id": o["id"]})
    assert [(i["product_id"], i["quantity"], i["backorder_qty"]) for i in kini["items"]] == [(a, 120, 40)]
    assert not await db.inventory_rolls.count_documents({"product_id": b, "reserved_ref.id": o["id"]})
    assert [(t["product_id"], t["quantity"]) for t in await tugas(db, o["id"]) if t["status"] != "cancelled"] == [(a, 80)]


# ── harga dibaca per warna ──────────────────────────────────────────────────────────────────────────────────────────
async def _pelanggan(db, d, pid, harga):
    await db.customer_prices.insert_one({"id": uid("cpr"), "entity_id": KSC, "customer_id": d["toko"][KSC]["id"], "product_id": pid, "sell_price": harga, "status": "active",
                                         "is_listed": True, "valid_from": "2026-01-01T00:00:00+00:00", "created_at": "2026-01-01T00:00:00+00:00"})


async def test_harga_toko_dan_harga_pt_berlaku_untuk_warnanya_kecuali_diisi_khusus(klien, db, d):
    from services import customer_price_service as cps, pricelist_service as ep
    a, b = await warna_dunia(db, d, v1=80, v2=80)
    await harga_pt(db, KSC, a, 10_000)
    await db.products.update_one({"id": b}, {"$set": {"price": 5_000}})
    peta = {p["id"]: p async for p in db.products.find({"id": {"$in": [a, b]}}, {"_id": 0})}

    async def harga():
        h = await cps.resolve_many(KSC, d["toko"][KSC]["id"], [a, b], peta, include_special=True)
        return h[a]["price"], h[b]["price"], h[b]["source"]
    assert await harga() == (10_000, 10_000, "entity"), "harga PT versi 1 berlaku untuk versi 2"
    assert (await ep.resolve_sell_price(KSC, b, peta[b]))["price"] == 10_000
    await _pelanggan(db, d, a, 9_000)
    assert await harga() == (9_000, 9_000, "customer"), "harga toko versi 1 berlaku untuk versi 2"
    o = await _buat(klien, db, d, (b, 10))
    assert o["items"][0]["price"] == 9_000, "pesanannya memakai harga yang sama dengan layar"
    # layar pengatur harga: isian versi 2 tetap kosong, harga yang dipakai menyebut asalnya
    r = next(x for x in (await cps.grid(KSC, d["toko"][KSC]["id"]))["rows"] if x["product_id"] == b)
    assert (r["customer_price"], r["entity_price"], r["has_customer_price"], r["effective_price"], r["ikut_versi"], r["record_id"]) == (None, None, False, 9_000, 1, "")
    r = next(x for x in (await ep.daftar_harga(KSC))["rows"] if x["product_id"] == b)
    assert (r["entity_price"], r["effective_price"], r["ikut_versi"], r["has_entity_price"]) == (None, 10_000, 1, False)
    await _pelanggan(db, d, b, 9_500)
    assert await harga() == (9_000, 9_500, "customer"), "diisi khusus untuk versi 2"
    await harga_pt(db, KSC, b, 11_000)
    await db.customer_prices.delete_many({"product_id": {"$in": [a, b]}})
    assert await harga() == (10_000, 11_000, "entity")


async def test_harga_khusus_disetujui_berlaku_untuk_warnanya(klien, db, d):
    a, b = await warna_dunia(db, d, v1=30, v2=80)
    await db.price_approvals.insert_one({"id": "pa_vp3", "entity_id": KSC, "customer_id": d["toko"][KSC]["id"], "product_id": a, "requested_price": 8_000, "status": "approved",
                                         "scope": "standing", "min_quantity": 50, "decided_at": "2026-01-01T00:00:00+00:00", "created_at": "2026-01-01T00:00:00+00:00"})
    # jumlah minimumnya dihitung dari seluruh warna, bukan tiap versi
    o = await _buat(klien, db, d, (a, 60, {"price_approval_id": "pa_vp3"}), **CAMPUR)
    assert [(i["product_id"], i["quantity"], i["price"]) for i in o["items"]] == [(a, 30, 8_000), (b, 30, 8_000)]


async def test_satu_pemasok_tidak_meminjam_harga_siapa_pun(db, d):
    from services import pricelist_service as ep
    (a,), (c,) = await warna_dunia(db, d, v1=10), await warna_dunia(db, d, "Linen Polos", v1=10)
    await db.entity_prices.delete_many({"product_id": a})
    await db.products.update_one({"id": a}, {"$set": {"price": 7_000}})
    h = await ep.resolve_many(KSC, [a, c], {a: {"price": 7_000}, c: {"price": 1}})
    assert h[a] == {"price": 7_000.0, "source": "global", "record_id": None}
