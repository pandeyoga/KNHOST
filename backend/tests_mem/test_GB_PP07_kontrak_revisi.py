"""PP-07 — kontrak berjumlah dihitung dari semua pintu, PO yang sudah sebagian diterima bisa direvisi dengan benar, dan dua orang bersamaan
tidak sama-sama lolos sisa kontrak. Bersamaan di MongoDB asli: `scripts/uji_mati/kontrak_tarik.py`."""
import asyncio

import pytest

from pembantu_pp07 import barang, dunia, form, ke_po, kontrak, permintaan, po_lama, uid
from pembantu_rqc import larik_bertapis

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module")
async def d(db):
    return await dunia(db)


@pytest.fixture(autouse=True)
async def _larik():
    with larik_bertapis():
        yield


async def _kontrak_jumlah(klien, h, d, pid, *, qty=1000, harga=50_000, unit="yard", **isi):
    r = await klien.post("/api/purchase-orders/blanket", headers=h, json={"supplier_id": d["sup"], "warehouse_id": d["simpan"],
                                                                         "items": [{"product_id": pid, "contract_qty": qty, "contract_price": harga, "unit": unit}], **isi})
    assert r.status_code == 200, r.text
    return r.json()["id"]


async def _terpakai(klien, h, bid):
    r = await klien.get(f"/api/purchase-orders/{bid}/blanket-status", headers=h)
    if r.status_code == 404:
        r = await klien.get(f"/api/purchase-orders/{bid}", headers=h)
    j = r.json()
    baris = (j.get("contract_items") or (j.get("blanket") or {}).get("contract_items"))[0]
    return baris["called_qty"], baris["remaining_qty"]


# ═══ kontrak berjumlah (PG-808, 809, 811) ═══════════════════════════════════════════════════════════════════════════
async def test_po_biasa_memakai_harga_dan_sisa_kontrak_berjumlah(klien, kepala_admin, db, d):
    """Kontrak per meter, PO per yard: harganya dihitung ke yard, sisanya berkurang dalam meter; dibatalkan → kembali."""
    pid = await barang(db)
    bid = await _kontrak_jumlah(klien, kepala_admin, d, pid, qty=1000, harga=60_000, unit="meter")
    r = await form(klien, kepala_admin, d, pid, qty=100, unit="yard")
    assert r.status_code == 200, r.text
    po = r.json()
    it = po["items"][0]
    assert (it["price"], it["price_source"], it["blanket_id"], it["blanket_qty"]) == (54_864, "blanket", bid, 91.44)
    assert await _terpakai(klien, kepala_admin, bid) == (91.44, 908.56)
    r = await klien.post(f"/api/purchase-orders/{bid}/call-off", headers=kepala_admin, json={"items": [{"product_id": pid, "quantity": 900}]})
    assert r.status_code == 200 and r.json()["approval_reason"] != "blanket_overcall", r.text
    assert await _terpakai(klien, kepala_admin, bid) == (991.44, 8.56)
    # melebihi sisa → boleh, dengan persetujuan
    r = await form(klien, kepala_admin, d, pid, qty=100, unit="meter")
    assert r.status_code == 200 and (r.json()["approval_required"], r.json()["approval_reason"]) == (True, "blanket_overcall"), r.text
    for x in (r.json(), po):
        assert (await klien.post(f"/api/purchase-orders/{x['id']}/cancel", headers=kepala_admin)).status_code == 200
    assert await _terpakai(klien, kepala_admin, bid) == (900, 100)


async def test_kontrak_harga_menang_atas_kontrak_berjumlah_dan_disebut(klien, kepala_admin, db, d):
    pid = await barang(db)
    await kontrak(db, d, pid, harga=45_000, per="yard")
    bid = await _kontrak_jumlah(klien, kepala_admin, d, pid)
    r = await form(klien, kepala_admin, d, pid, qty=10)
    assert r.status_code == 200 and r.json()["items"][0]["price"] == 45_000, r.text
    assert await _terpakai(klien, kepala_admin, bid) == (0, 1000)


async def test_kontrak_yang_habis_atau_lewat_tidak_dipakai(klien, kepala_admin, db, d):
    pid = await barang(db)
    bid = await _kontrak_jumlah(klien, kepala_admin, d, pid, qty=10)
    await db.purchase_orders.update_one({"id": bid}, {"$set": {"valid_until": "2020-01-01"}})
    await po_lama(db, d, pid, harga=42_000, unit="yard")
    r = await form(klien, kepala_admin, d, pid, qty=5)
    assert r.status_code == 200 and (r.json()["items"][0]["price"], r.json()["items"][0]["price_source"]) == (42_000, "last_po"), r.text


async def test_dua_orang_menarik_sisa_yang_sama(klien, kepala_admin, db, d):
    """Sisa 100: dua tarikan 80 bersamaan → satu lolos biasa, satu wajib disetujui karena lebih dari sisa."""
    pid = await barang(db)
    bid = await _kontrak_jumlah(klien, kepala_admin, d, pid, qty=100, harga=1000)
    async def tarik():
        return await klien.post(f"/api/purchase-orders/{bid}/call-off", headers=kepala_admin, json={"items": [{"product_id": pid, "quantity": 80}]})

    async def biasa():
        return await form(klien, kepala_admin, d, pid, qty=80)
    hasil = await asyncio.gather(tarik(), biasa())
    assert [r.status_code for r in hasil] == [200, 200], [r.text for r in hasil]
    lebih = [r.json() for r in hasil if r.json().get("approval_reason") == "blanket_overcall"]
    assert len(lebih) == 1 and lebih[0]["status"] == "waiting_approval", [r.json()["approval_reason"] for r in hasil]
    assert "saga_lock" not in await db.purchase_orders.find_one({"id": bid})


# ═══ PO sudah sebagian diterima (PG-227, 834, 837, 861, 863) ═════════════════════════════════════════════════════════
async def test_revisi_po_sebagian_diterima(klien, kepala_admin, db, d):
    """Baris yang sudah datang terkunci dan tetap apa adanya (walau barangnya kini dihentikan); baris yang belum datang bisa diubah,
    termasuk satuannya, dan harganya ikut satuan itu."""
    datang, belum = await barang(db), await barang(db)
    await kontrak(db, d, belum, harga=60_000, per="meter")
    r = await klien.post("/api/purchase-orders", headers=kepala_admin, json={"supplier_id": d["sup"], "ship_to_site_id": d["situs"], "items": [
        {"product_id": datang, "quantity": 100, "unit": "yard", "price": 50_000, "expected_grade": "A"}, {"product_id": belum, "quantity": 100, "unit": "yard", "expected_grade": "A"}]})
    assert r.status_code == 200 and r.json()["total_amount"] == 5_000_000 + 5_486_400, r.text
    po = r.json()
    await db.purchase_orders.update_one({"id": po["id"]}, {"$set": {"status": "partial", "approval_required": False, "items.0.received_qty": 40, "items.0.received_qty_base": 40}})
    await db.products.update_one({"id": datang}, {"$set": {"lifecycle": "dihentikan"}})
    await po_lama(db, d, datang, harga=70_000, unit="yard", hari=0)   # harga barangnya sudah berubah: tidak menyentuh baris yang terkunci

    async def ubah(a, b):
        return await klien.post(f"/api/purchase-orders/{po['id']}/amend", headers=kepala_admin, json={"reason": "ubah", "items": [
            *([{"product_id": datang, "quantity": 100, "unit": "yard", "price": 50_000, **a}] if a is not None else []), {"product_id": belum, "quantity": 100, "unit": "yard", "price": 54_864, **b}]})
    for a in ({"quantity": 30}, {"quantity": 150}, {"unit": "meter"}, {"price": 49_000}, None):
        r = await ubah(a, {})
        assert r.status_code in (400, 409) and "diterima" in str(r.json()["detail"]), (a, r.text)
    r = await ubah({}, {"quantity": 50, "unit": "meter", "price": 0})
    assert r.status_code == 200, r.text
    a, b = r.json()["items"]
    assert (a["quantity"], a["price"], a["received_qty"]) == (100, 50_000, 40)
    assert (b["quantity"], b["unit"], b["price"], b["quantity_base"]) == (50, "meter", 60_000, 54.68) and r.json()["total_amount"] == 8_000_000


async def test_revisi_barang_dihentikan_hanya_mengurangi(klien, kepala_admin, db, d):
    pid = await barang(db)
    po = (await form(klien, kepala_admin, d, pid, qty=100, price=50_000)).json()
    await db.products.update_one({"id": pid}, {"$set": {"lifecycle": "dihentikan"}})
    ubah = lambda qty: klien.post(f"/api/purchase-orders/{po['id']}/amend", headers=kepala_admin, json={"reason": "ubah", "items": [{"product_id": pid, "quantity": qty, "unit": "yard", "price": 50_000}]})  # noqa: E731
    r = await ubah(120)
    assert r.status_code == 400 and "dihentikan" in r.json()["detail"], r.text
    r = await ubah(60)
    assert r.status_code == 200 and r.json()["total_amount"] == 3_000_000, r.text


async def test_ganti_pemasok_menghitung_harga_termin_dan_pajaknya(klien, kepala_admin, db, d):
    pid = await barang(db)
    await kontrak(db, d, pid, harga=50_000, per="yard")
    await db.supplier_price_lists.insert_one({"id": uid("spl"), "supplier_id": d["sup2"], "product_id": pid, "price": 60_000, "unit": "meter", "min_qty": 0, "currency": "IDR", "status": "active"})
    po = (await form(klien, kepala_admin, d, pid, qty=100)).json()
    assert (po["items"][0]["price"], po["payment_term_code"], po["items"][0].get("contract_number", "") != "") == (50_000, "NET30", True)
    r = await klien.post(f"/api/purchase-orders/{po['id']}/amend", headers=kepala_admin, json={"reason": "pemasok lama kehabisan", "supplier_id": d["sup2"],
                                                                                            "items": [{"product_id": pid, "quantity": 100, "unit": "yard", "price": 0}]})
    assert r.status_code == 200, r.text
    baru = r.json()
    assert (baru["items"][0]["price"], baru["payment_term_code"], baru["items"][0].get("contract_number") or "") == (54_864, "NET60", "")


async def test_dua_orang_merevisi_bersamaan(klien, kepala_admin, db, d):
    pid = await barang(db)
    po = (await form(klien, kepala_admin, d, pid, qty=100, price=50_000)).json()

    async def ubah(qty):
        return await klien.post(f"/api/purchase-orders/{po['id']}/amend", headers=kepala_admin, json={"reason": f"jadi {qty}", "expected_version": po.get("version", 1),
                                                                                                "items": [{"product_id": pid, "quantity": qty, "unit": "yard", "price": 50_000}]})
    hasil = await asyncio.gather(ubah(200), ubah(300))
    kini = await db.purchase_orders.find_one({"id": po["id"]})
    menang = [r.json()["items"][0]["quantity"] for r in hasil if r.status_code == 200]
    assert menang and kini["items"][0]["quantity"] in menang and kini["total_amount"] == kini["items"][0]["quantity"] * 50_000, [r.text for r in hasil]
    assert len(kini["amendments"]) == len(menang)


# ═══ permintaan (PG-219, 220, 229, 233, 241, 866) ════════════════════════════════════════════════════════════════════
async def test_barang_yang_sudah_diminta_tidak_dibeli_dua_kali_diam_diam(klien, kepala_admin, db, d):
    pid = await barang(db)
    await kontrak(db, d, pid, harga=50_000, per="yard")
    pr = await permintaan(klien, kepala_admin, d, pid, qty=100)
    r = await form(klien, kepala_admin, d, pid, qty=100)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "PERMINTAAN_TERBUKA" and pr["number"] in r.json()["detail"]["message"], r.text
    r = await form(klien, kepala_admin, d, pid, qty=100, separate_reason="stok contoh toko baru")
    assert r.status_code == 200 and any(pr["number"] in w for w in r.json().get("warnings", [])) or "stok contoh toko baru" in str(r.json()), r.text
    lagi = await permintaan(klien, kepala_admin, d, pid, qty=10)
    assert any(pr["number"] in w for w in lagi["warnings"]), lagi["warnings"]


async def test_form_hanya_boleh_mengurangi_permintaannya(klien, kepala_admin, db, d):
    pid, asing = await barang(db), await barang(db)
    await kontrak(db, d, pid, harga=50_000, per="yard")
    pr = await permintaan(klien, kepala_admin, d, pid, qty=100)
    for items in ([{"product_id": pid, "quantity": 120}], [{"product_id": asing, "quantity": 1, "price": 1}], [{"product_id": pid, "quantity": 50, "unit": "meter"}]):
        r = await ke_po(klien, kepala_admin, d, pr, items=items)
        assert r.status_code in (400, 409), (items, r.text)
    r = await ke_po(klien, kepala_admin, d, pr, items=[{"product_id": pid, "quantity": 60}])
    assert r.status_code == 200 and r.json()["po"]["items"][0]["quantity"] == 60, r.text
    kini = await db.purchase_requisitions.find_one({"id": pr["id"]})
    assert kini["items"][0]["realized_qty"] == 60 and kini["status"] == "approved"
    r = await ke_po(klien, kepala_admin, d, pr)
    assert r.status_code == 200 and r.json()["po"]["items"][0]["quantity"] == 40, r.text


async def test_dua_orang_menjadikan_po_permintaan_yang_sama(klien, kepala_admin, db, d):
    pid = await barang(db)
    await kontrak(db, d, pid, harga=50_000, per="yard")
    pr = await permintaan(klien, kepala_admin, d, pid, qty=100)
    hasil = await asyncio.gather(*(ke_po(klien, kepala_admin, d, pr) for _ in range(2)))
    assert sorted(r.status_code for r in hasil)[0] == 200 and sum(r.status_code == 200 for r in hasil) == 1, [r.text for r in hasil]
    assert await db.purchase_orders.count_documents({"pr_ids": pr["id"]}) == 1


async def test_alamat_lama_permintaan_ke_po_sudah_tidak_ada(klien, kepala_admin, db, d):
    pid = await barang(db)
    await kontrak(db, d, pid, harga=50_000, per="yard")
    pr = await permintaan(klien, kepala_admin, d, pid)
    for alamat in ("convert-to-po", "realize-po"):
        r = await klien.post(f"/api/purchase-requisitions/{pr['id']}/{alamat}", headers=kepala_admin, json={"supplier_id": d["sup"]})
        assert r.status_code in (404, 405), (alamat, r.status_code)


# ═══ permintaan harga (PG-827, 864, 865) ═════════════════════════════════════════════════════════════════════════════
async def _rfq(klien, h, d, pid, harga=50_000, **isi):
    r = await klien.post("/api/rfqs", headers=h, json={"ship_to_site_id": d["situs"], "supplier_ids": [d["sup"]], "items": [{"product_id": pid, "quantity": 100, "unit": "yard"}], **isi})
    assert r.status_code == 200, r.text
    rfq = r.json()
    assert (await klien.post(f"/api/rfqs/{rfq['id']}/send", headers=h)).status_code == 200
    return rfq, await _tawar(klien, h, d, rfq, harga)


async def _tawar(klien, h, d, rfq, harga, **isi):
    r = await klien.post(f"/api/rfqs/{rfq['id']}/quote", headers=h, json={"supplier_id": d["sup"], "lines": [{"line_id": rfq["items"][0]["line_id"], "price": harga}], **isi})
    assert r.status_code == 200, r.text
    return next(s for s in r.json()["suppliers"] if s["supplier_id"] == d["sup"])["quoted_at"]


async def _menang(klien, h, d, rfq, **isi):
    return await klien.post(f"/api/rfqs/{rfq['id']}/award", headers=h, json={"mode": "full", "full_supplier_id": d["sup"], **isi})


async def test_penawaran_berubah_atau_lewat_dipastikan_dulu(klien, kepala_admin, db, d):
    pid = await barang(db)
    rfq, dilihat = await _rfq(klien, kepala_admin, d, pid)
    await db.rfqs.update_one({"id": rfq["id"]}, {"$set": {"suppliers.0.quoted_at": "2026-01-01T00:00:00+00:00"}})
    r = await _menang(klien, kepala_admin, d, rfq, seen={d["sup"]: dilihat})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "PENAWARAN_BERUBAH", r.text
    kini = await _tawar(klien, kepala_admin, d, rfq, 51_000, valid_until="2026-01-01")
    r = await _menang(klien, kepala_admin, d, rfq, seen={d["sup"]: kini})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "PENAWARAN_LEWAT", r.text
    r = await _menang(klien, kepala_admin, d, rfq, seen={d["sup"]: kini}, accept_expired=True)
    assert r.status_code == 200 and r.json()["pos"][0]["items"][0]["price"] == 51_000, r.text


async def test_permintaan_dibatalkan_menutup_penawarannya(klien, kepala_admin, db, d):
    pid = await barang(db)
    pr = await permintaan(klien, kepala_admin, d, pid, qty=100)
    r = await klien.post("/api/rfqs", headers=kepala_admin, json={"source": "pr", "pr_id": pr["id"], "supplier_ids": [d["sup"]]})
    assert r.status_code == 200, r.text
    r2 = await klien.post(f"/api/purchase-requisitions/{pr['id']}/cancel", headers=kepala_admin, json={"reason": "tidak jadi"})
    assert r2.status_code == 200, r2.text
    assert (await db.rfqs.find_one({"id": r.json()["id"]}))["status"] == "cancelled"


async def test_harga_menang_menjadi_daftar_harga_berlaku(klien, kepala_admin, db, d):
    """Menang lagi dengan harga dan masa berlaku lain → daftar harganya ikut, bukan baris lama yang tetap menang."""
    pid = await barang(db)
    for harga, sampai in ((50_000, "2027-06-30"), (48_000, "2027-12-31")):
        rfq, _ = await _rfq(klien, kepala_admin, d, pid, harga)
        await _tawar(klien, kepala_admin, d, rfq, harga, valid_until=sampai)
        r = await _menang(klien, kepala_admin, d, rfq, separate_reason="uji")
        assert r.status_code == 200, r.text
    aktif = [x async for x in db.supplier_price_lists.find({"supplier_id": d["sup"], "product_id": pid, "status": "active"})]
    assert [(x["price"], x["unit"], (x.get("valid_until") or "")[:10]) for x in aktif] == [(48_000, "yard", "2027-12-31")], aktif


# ═══ kartu Tanya KN (PG-205, 235, 241) ═══════════════════════════════════════════════════════════════════════════════
async def _kartu(klien, h, d, *baris):
    r = await klien.post("/api/ai/tools/propose_action", headers=h, json={"action_type": "draft_po", "reason": uid("uji"), "supplier_id": d["sup"],
                                                                        "items": [{"product_id": p, "quantity": q} for p, q in baris]})
    assert r.status_code == 200, r.text
    return r.json()["proposal_id"]


async def _setuju(klien, h, pid, d, *baris, **isi):
    return await klien.post(f"/api/ai/actions/{pid}/confirm", headers=h, json={"edits": {"pos": [{"ship_to_site_id": d["situs"], "items": [
        {"product_id": p, "quantity": q, "unit": "yard", "price": harga, "expected_grade": "A"} for p, q, harga in baris], **isi}]}})


async def test_kartu_tanya_kn_memakai_isi_form_yang_diperiksa(klien, kepala_admin, db, d):
    """Barang yang dikeluarkan di form tidak dipesan, yang ditambahkan ikut, dan harga yang tidak tampil (nol) memakai harga kartunya."""
    a, b, c = [await barang(db) for _ in range(3)]
    for p in (a, b, c):
        await kontrak(db, d, p, harga=50_000, per="yard")
    pid = await _kartu(klien, kepala_admin, d, (a, 10), (b, 20))
    r = await _setuju(klien, kepala_admin, pid, d, (a, 15, 0), (c, 5, 7_000))
    assert r.status_code == 200 and r.json()["status"] == "confirmed", r.text
    po = await db.purchase_orders.find_one({"po_number": r.json()["result"][0]})
    assert [(i["product_id"], i["quantity"], i["price"]) for i in po["items"]] == [(a, 15, 50_000), (c, 5, 7_000)]


async def test_kartu_tanya_kn_menanyakan_alasan_lalu_bisa_dilanjutkan(klien, kepala_admin, db, d, monkeypatch):
    import routers.purchase_orders as po_mod
    from fastapi import HTTPException
    pid_barang = await barang(db)
    await kontrak(db, d, pid_barang, harga=50_000, per="yard")
    pr = await permintaan(klien, kepala_admin, d, pid_barang, qty=30)
    kartu = await _kartu(klien, kepala_admin, d, (pid_barang, 10))
    r = await _setuju(klien, kepala_admin, kartu, d, (pid_barang, 10, 0))
    assert r.status_code == 409 and (r.json()["detail"]["code"], r.json()["detail"]["po_ke"]) == ("PERMINTAAN_TERBUKA", 0) and pr["number"] in r.json()["detail"]["message"], r.text
    # pintu PO-nya sendiri meminta alasan: kartunya tetap menunggu, lalu berhasil sesudah alasannya diisi
    asli, n = po_mod._create_po_core, []

    async def minta(payload, actor, **kw):
        n.append(payload.over_reason)
        if not payload.over_reason:
            raise HTTPException(status_code=409, detail={"code": "LEBIH_KEBUTUHAN", "message": "lebih 10 yard"})
        return await asli(payload, actor, **kw)
    monkeypatch.setattr(po_mod, "_create_po_core", minta)
    r = await _setuju(klien, kepala_admin, kartu, d, (pid_barang, 10, 0), separate_reason="contoh toko")
    assert r.status_code == 409 and r.json()["detail"] == {"code": "LEBIH_KEBUTUHAN", "message": "lebih 10 yard", "po_ke": 0}, r.text
    assert (await db.ai_action_proposals.find_one({"id": kartu}))["status"] == "pending"
    r = await _setuju(klien, kepala_admin, kartu, d, (pid_barang, 10, 0), separate_reason="contoh toko", over_reason="cadangan")
    assert r.status_code == 200 and r.json()["status"] == "confirmed" and n == ["", "cadangan"], r.text
    # memenuhi permintaannya dari kartu: PO-nya mengurangi permintaan itu
    kartu = await _kartu(klien, kepala_admin, d, (pid_barang, 30))
    r = await _setuju(klien, kepala_admin, kartu, d, (pid_barang, 30, 0), pr_refs=[{"pr_id": pr["id"], "line_nos": [1]}])
    assert r.status_code == 200 and r.json()["status"] == "confirmed", r.text
    assert (await db.purchase_requisitions.find_one({"id": pr["id"]}))["status"] == "converted"
