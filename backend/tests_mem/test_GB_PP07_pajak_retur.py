"""PP-07 — PPN mengikuti pemasoknya, terkunci sesudah barang diterima, dan nilai retur beli dari harga belinya."""
import pytest

from core_utils import now_iso
from pembantu_pp07 import ADMIN, barang, dunia, form, ke_po, kontrak, permintaan, po_lama, uid

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"


@pytest.fixture
async def d(db):
    return await dunia(db)


async def _cari(klien, h, d, pid, **q):
    r = await klien.get("/api/purchase-orders/resolve-sourcing", headers=h, params={"supplier_id": d["sup"], "product_id": pid, "qty": 100, "unit": "yard", "entity_id": KSC, **q})
    assert r.status_code == 200, r.text
    return r.json()


# ═══ PO tanpa PPN tidak pernah "sudah termasuk PPN" ══════════════════════════════════════════════════════════════════
async def test_harga_po_tanpa_ppn_tidak_dikurangi_ppn(klien, kepala_admin, db, d):
    pid = await barang(db)
    await po_lama(db, d, pid, harga=100_000, unit="yard", tax_mode="non_ppn", price_includes_ppn=True, ppn_mode="included")
    for q in ({}, {"termasuk_ppn": False}):
        assert (await _cari(klien, kepala_admin, d, pid, **q))["price"] == 100_000


async def test_tanda_ppn_dinormalkan_saat_disimpan(klien, kepala_admin, db, d):
    pid, h = await barang(db), kepala_admin
    po = (await form(klien, h, d, pid, qty=10, price=100_000, tax_mode="non_ppn", price_includes_ppn=True)).json()
    assert (po["price_includes_ppn"], po["ppn_mode"], po["ppn_amount"], po["items"][0]["price"], po["grand_total"]) == (False, "excluded", 0, 100_000, 1_000_000)
    lain = (await form(klien, h, d, await barang(db), qty=10, price=111_000, tax_mode="ppn", price_includes_ppn=True)).json()
    assert lain["price_includes_ppn"] is True
    r = await klien.post(f"/api/purchase-orders/{lain['id']}/amend", headers=h, json={"reason": "bukan PKP", "expected_version": 1, "tax_mode": "non_ppn"})
    kini = r.json()
    assert (kini["price_includes_ppn"], kini["items"][0]["price"], kini["ppn_amount"], kini["grand_total"]) == (False, 100_000, 0, 1_000_000), r.text   # sama dengan form baru
    assert any(c["field"] == "tax_mode" for c in kini["amendments"][-1]["changes"])
    k = await klien.post("/api/purchase-orders/blanket", headers=h, json={"supplier_id": d["sup"], "warehouse_id": d["transit"], "tax_mode": "non_ppn", "price_includes_ppn": True,
                         "items": [{"product_id": await barang(db), "contract_qty": 100, "unit": "yard", "contract_price": 50_000}]})
    assert k.json()["price_includes_ppn"] is False, k.text


# ═══ Status PKP pemasok ══════════════════════════════════════════════════════════════════════════════════════════════
async def test_pemasok_bukan_pkp_po_nya_tanpa_ppn_dari_semua_pintu(klien, kepala_admin, db, d):
    from routers.purchase_orders import _create_po_core
    from services import makloon_po_bahan as mpb
    h, pid = kepala_admin, await barang(db)
    await db.suppliers.update_one({"id": d["sup"]}, {"$set": {"status_pkp": "non_pkp"}})
    await kontrak(db, d, pid, harga=100_000, per="yard", price_includes_ppn=True)   # tanda yang tidak mungkin benar untuk pemasok bukan PKP
    lewat_form = (await form(klien, h, d, pid, qty=100)).json()
    pr = await permintaan(klien, h, d, pid, qty=100)
    r = await ke_po(klien, h, d, pr)
    lewat_pr = r.json()["po"]
    isian = await mpb._harga({"supplier_id": d["sup"], "material_product_id": pid, "material_unit": "yard"}, 100, KSC)   # noqa: SLF001
    lewat_makloon = await _create_po_core(await mpb._isi_po({"supplier_id": d["sup"], "material_product_id": pid, "material_unit": "yard", **isian}, qty=100,   # noqa: SLF001
                                                            entity_id=KSC, gudang=d["simpan"], catatan="uji bahan", pembuat="Uji"), ADMIN, active_entity_id=KSC)
    for po in (lewat_form, lewat_pr, lewat_makloon):
        assert (po["tax_mode"], po["items"][0]["price"], po["ppn_amount"], po["grand_total"]) == ("non_ppn", 100_000, 0, 10_000_000)
    s = await _cari(klien, h, d, pid)
    assert (s["price"], s["tax_mode"]) == (100_000, "non_ppn") and "bukan PKP" in s["tax_note"]
    # penawaran dan kontrak berjumlah bertanda "sudah termasuk PPN": harga yang disepakati tetap angkanya
    k = (await klien.post("/api/purchase-orders/blanket", headers=h, json={"supplier_id": d["sup"], "warehouse_id": d["transit"],
                          "items": [{"product_id": pid, "contract_qty": 500, "unit": "yard", "contract_price": 100_000}]})).json()
    await db.purchase_orders.update_one({"id": k["id"]}, {"$set": {"price_includes_ppn": True, "tax_mode": ""}})   # kontrak lama
    po = (await klien.post(f"/api/purchase-orders/{k['id']}/call-off", headers=h, json={"items": [{"product_id": pid, "quantity": 100, "unit": "yard"}]})).json()
    assert (po["tax_mode"], po["items"][0]["price"], po["grand_total"]) == ("non_ppn", 100_000, 10_000_000), po
    pr = await permintaan(klien, h, d, pid, qty=100)
    rfq = (await klien.post("/api/rfqs", headers=h, json={"source": "pr", "pr_id": pr["id"], "supplier_ids": [d["sup"]]})).json()
    await klien.post(f"/api/rfqs/{rfq['id']}/send", headers=h)
    r = await klien.post(f"/api/rfqs/{rfq['id']}/quote", headers=h, json={"supplier_id": d["sup"], "price_includes_ppn": True, "lines": [{"line_id": rfq["items"][0]["line_id"], "price": 100_000}]})
    assert r.json()["suppliers"][0]["price_includes_ppn"] is False, r.text
    po = (await klien.post(f"/api/rfqs/{rfq['id']}/award", headers=h, json={"mode": "full", "full_supplier_id": d["sup"]})).json()["pos"][0]
    assert (po["tax_mode"], po["items"][0]["price"], po["grand_total"]) == ("non_ppn", 100_000, 10_000_000)
    # orangnya tetap bisa memilih kena PPN, dengan peringatan
    po = (await form(klien, h, d, await barang(db), qty=10, price=50_000, tax_mode="ppn")).json()
    assert po["ppn_amount"] > 0 and any("bukan PKP" in w for w in po["warnings"])


async def test_status_kosong_ikut_po_terakhir_atau_pengaturan(klien, kepala_admin, db, d):
    h, pid = kepala_admin, await barang(db)
    s = await _cari(klien, h, d, pid)
    assert s["tax_mode"] == "" and "belum diisi" in s["tax_note"]
    po = (await form(klien, h, d, pid, qty=10, price=100_000)).json()
    assert po["ppn_amount"] == 110_000 and po["tax_mode"] == ""
    await db.purchase_orders.delete_one({"id": po["id"]})
    lama = await po_lama(db, d, pid, harga=90_000, unit="yard", tax_mode="non_ppn", ppn_mode="excluded")
    assert lama["po_number"] in (await klien.get("/api/purchase-orders/supplier-tax", headers=h, params={"supplier_id": d["sup"], "entity_id": KSC})).json()["note"]
    po = (await form(klien, h, d, pid, qty=10)).json()
    assert (po["tax_mode"], po["ppn_amount"], po["items"][0]["price"]) == ("non_ppn", 0, 90_000)
    await db.suppliers.update_one({"id": d["sup"]}, {"$set": {"status_pkp": "pkp"}})   # yang tercatat PKP tidak ikut PO lamanya
    po = (await form(klien, h, d, pid, qty=10)).json()
    assert (po["tax_mode"], po["ppn_amount"]) == ("", 99_000)


async def test_revisi_ganti_pemasok_ikut_pajak_pemasok_baru(klien, kepala_admin, db, d):
    h, pid = kepala_admin, await barang(db)
    await db.suppliers.update_one({"id": d["sup2"]}, {"$set": {"status_pkp": "non_pkp"}})
    po = (await form(klien, h, d, pid, qty=10, price=100_000)).json()
    r = await klien.post(f"/api/purchase-orders/{po['id']}/amend", headers=h, json={"reason": "ganti", "expected_version": 1, "supplier_id": d["sup2"],
                         "items": [{"product_id": pid, "quantity": 10, "unit": "yard", "price": 100_000}]})
    assert (r.json()["tax_mode"], r.json()["ppn_amount"]) == ("non_ppn", 0), r.text


async def test_status_pkp_disimpan_di_data_pemasok(klien, kepala_admin, db, d):
    r = await klien.post("/api/suppliers", headers=kepala_admin, json={"name": uid("CV Bukan PKP"), "entity_id": KSC, "status_pkp": "non_pkp"})
    assert r.status_code == 200 and r.json()["status_pkp"] == "non_pkp", r.text
    r = await klien.patch(f"/api/suppliers/{r.json()['id']}", headers=kepala_admin, json={"data": {"status_pkp": "pkp"}})
    assert r.status_code == 200 and r.json()["status_pkp"] == "pkp", r.text
    r = await klien.post("/api/suppliers", headers=kepala_admin, json={"name": uid("CV Salah"), "entity_id": KSC, "status_pkp": "entah"})
    assert r.status_code in (400, 422)


# ═══ Sesudah ada penerimaan: seluruh pilihan PPN terkunci ════════════════════════════════════════════════════════════
@pytest.mark.parametrize("ubah", [{"tax_mode": "non_ppn"}, {"price_includes_ppn": True}])
async def test_pilihan_ppn_terkunci_sesudah_diterima(klien, kepala_admin, db, d, ubah):
    h, pid = kepala_admin, await barang(db)
    po = (await form(klien, h, d, pid, qty=100, price=100_000, price_includes_ppn=False)).json()
    await db.purchase_orders.update_one({"id": po["id"]}, {"$set": {"items.0.received_qty": 40, "status": "partial"}})
    r = await klien.post(f"/api/purchase-orders/{po['id']}/amend", headers=h, json={"reason": "pajak", "expected_version": 1, **ubah})
    assert r.status_code == 400 and "sudah diterima" in r.json()["detail"], r.text
    r = await klien.post(f"/api/purchase-orders/{po['id']}/amend", headers=h, json={"reason": "catatan", "expected_version": 1, "tax_mode": "", "notes": "baru"})
    assert r.status_code == 200, r.text   # pilihan yang sama bukan perubahan


async def test_revisi_ditolak_selama_penerimaannya_diselesaikan(klien, kepala_admin, db, d):
    h, pid = kepala_admin, await barang(db)
    po = (await form(klien, h, d, pid, qty=100, price=100_000)).json()
    await db.wms_tasks.update_many({"po_id": po["id"]}, {"$set": {"saga_lock": {"action": "inbound_complete", "token": "t", "at": now_iso()}}})
    r = await klien.post(f"/api/purchase-orders/{po['id']}/amend", headers=h, json={"reason": "pajak", "expected_version": 1, "price_includes_ppn": True})
    assert r.status_code == 409 and "penerimaannya" in r.json()["detail"], r.text


# ═══ Revisi menjadi tanpa PPN: harga yang tadinya termasuk PPN sama dengan di form baru ══════════════════
async def _ubah(klien, h, po, **isi):
    return await klien.post(f"/api/purchase-orders/{po['id']}/amend", headers=h, json={"reason": "pajak pemasok", "expected_version": 1, **isi})


@pytest.mark.parametrize("cara", ["pilih_tanpa_ppn", "ganti_pemasok", "ikut_baris_terkirim", "pratinjau"])
async def test_revisi_ke_tanpa_ppn_melepas_ppn_dari_harganya(klien, kepala_admin, db, d, cara):
    """111.000 termasuk PPN 11% → 100.000 lewat revisi mana pun, seperti form baru; yang diketik saat merevisi tetap angkanya."""
    h, pid = kepala_admin, await barang(db)
    await db.suppliers.update_one({"id": d["sup2"]}, {"$set": {"status_pkp": "non_pkp"}})
    po = (await form(klien, h, d, pid, qty=10, price=111_000, tax_mode="ppn", price_includes_ppn=True)).json()
    baris = {"product_id": pid, "quantity": 10, "unit": "yard"}
    if cara == "pratinjau":
        r = await klien.get(f"/api/purchase-orders/{po['id']}/price-without-ppn", headers=h)
        assert r.status_code == 200, r.text
        assert [(x["product_id"], x["before"], x["after"]) for x in r.json()["items"]] == [(pid, 111_000, 100_000)]
        assert (await db.purchase_orders.find_one({"id": po["id"]}))["items"][0]["price"] == 111_000   # belum ada yang tersimpan
        return
    r = await _ubah(klien, h, po, **{"pilih_tanpa_ppn": {"tax_mode": "non_ppn"}, "ganti_pemasok": {"supplier_id": d["sup2"]},
                                     "ikut_baris_terkirim": {"tax_mode": "non_ppn", "items": [{**baris, "price": 111_000}]}}[cara])
    kini = r.json()
    assert (kini["tax_mode"], kini["items"][0]["price"], kini["ppn_amount"], kini["grand_total"]) == ("non_ppn", 100_000, 0, 1_000_000), r.text
    ubahan = [c for c in kini["amendments"][-1]["changes"] if c["field"] == "item_price"]
    assert [(c["from"], c["to"]) for c in ubahan] == [(111_000, 100_000)], kini["amendments"][-1]["changes"]


async def test_revisi_tanpa_ppn_harga_yang_baru_diketik_tidak_dibagi_lagi(klien, kepala_admin, db, d):
    h, pid, lain = kepala_admin, await barang(db), await barang(db)
    po = (await form(klien, h, d, pid, qty=10, price=111_000, tax_mode="ppn", price_includes_ppn=True)).json()
    r = await _ubah(klien, h, po, tax_mode="non_ppn", items=[{"product_id": pid, "quantity": 10, "unit": "yard", "price": 105_000}, {"product_id": lain, "quantity": 1, "unit": "yard", "price": 50_000}])
    assert [it["price"] for it in r.json()["items"]] == [105_000, 50_000], r.text
    po = (await form(klien, h, d, pid, qty=10, price=111_000, tax_mode="ppn", price_includes_ppn=True)).json()
    r = await _ubah(klien, h, po, tax_mode="non_ppn", items=[{"product_id": pid, "quantity": 10, "unit": "yard", "price": 111_000, "price_typed": True}])
    assert r.json()["items"][0]["price"] == 111_000, r.text   # angkanya sama, tetapi memang diketik lagi


# ═══ Pemasok terkunci sesudah ada penerimaan ══════════════════════════════════════════════════════
async def test_pemasok_tidak_bisa_diganti_sesudah_barang_diterima(klien, kepala_admin, db, d):
    h, pid = kepala_admin, await barang(db)
    po = (await form(klien, h, d, pid, qty=100, price=100_000)).json()
    await db.purchase_orders.update_one({"id": po["id"]}, {"$set": {"items.0.received_qty": 40, "status": "partial"}})
    r = await _ubah(klien, h, po, supplier_id=d["sup2"])
    pesan = r.json()["detail"]
    assert r.status_code == 400 and "sudah diterima" in pesan and "sisa" in pesan and "PO baru" in pesan, r.text
    kini = await db.purchase_orders.find_one({"id": po["id"]})
    assert (kini["supplier_id"], kini.get("version", 1)) == (d["sup"], 1)
    assert (await _ubah(klien, h, po, supplier_id=d["sup"], notes="catatan")).status_code == 200   # pemasok yang sama bukan perubahan


@pytest.mark.parametrize("cara", ["kedatangan", "pindai_lama"])
async def test_pemasok_terkunci_sejak_penerimaan_dibuka(klien, kepala_admin, db, d, cara):
    """Barangnya sedang dihitung, belum ada yang selesai diterima. Dibatalkan = kuncinya terbuka lagi."""
    h, pid = kepala_admin, await barang(db)
    po = (await form(klien, h, d, pid, qty=100, price=100_000)).json()
    tugas = await db.wms_tasks.find_one({"po_id": po["id"], "flow_type": "inbound"}, {"_id": 0})
    assert not (await klien.get(f"/api/purchase-orders/{po['id']}", headers=h)).json()["pemasok_terkunci"]
    if cara == "kedatangan":
        g = await klien.post("/api/goods-receipts", headers=h, json={"partner_type": "supplier", "partner_id": d["sup"], "po_ids": [po["id"]]})
        assert g.status_code == 200, g.text
        g, sebutan = g.json(), g.json()["number"]
    else:
        await db.inventory_rolls.insert_one({"id": uid("roll"), "roll_no": "R1", "grn_task_id": tugas["id"], "product_id": pid, "status": "receiving", "length_remaining": 40, "unit": "yard", "owner_entity_id": KSC})
        await db.wms_tasks.update_one({"id": tugas["id"]}, {"$set": {"received_qty": 40, "status": "receiving"}})
        sebutan = "gudang"
    r = await _ubah(klien, h, po, supplier_id=d["sup2"])
    assert r.status_code == 400 and sebutan in r.json()["detail"], r.text
    assert (await klien.get(f"/api/purchase-orders/{po['id']}", headers=h)).json()["pemasok_terkunci"] == r.json()["detail"]
    if cara == "kedatangan":
        r = await klien.post(f"/api/goods-receipts/{g['id']}/cancel", headers=h, json={"expected_version": g["version"], "reason": "salah surat jalan"})
        assert r.status_code == 200, r.text
    else:
        await db.inventory_rolls.delete_many({"grn_task_id": tugas["id"]})
        await db.wms_tasks.update_one({"id": tugas["id"]}, {"$set": {"received_qty": 0, "status": "waiting_goods"}})
    assert not (await klien.get(f"/api/purchase-orders/{po['id']}", headers=h)).json()["pemasok_terkunci"]
    r = await _ubah(klien, h, po, supplier_id=d["sup2"])
    assert r.status_code == 200 and r.json()["supplier_id"] == d["sup2"], r.text


# ═══ Kelebihan dari permintaannya ikut revisi ════════════════════════════════════════════════════════════════════════
async def test_kelebihan_dari_permintaan_dihitung_ulang_saat_revisi(klien, kepala_admin, db, d):
    h, pid = kepala_admin, await barang(db)
    await kontrak(db, d, pid, harga=50_000, per="yard")
    pr = await permintaan(klien, h, d, pid, qty=100)
    po = (await ke_po(klien, h, d, pr, over_reason="dijual per bal", items=[{"product_id": pid, "quantity": 130}])).json()["po"]
    assert po["items"][0]["over_request"]["qty"] == 30
    for i, (qty, lebih) in enumerate(((150, 50), (90, None), (120, 20)), 1):
        r = await klien.post(f"/api/purchase-orders/{po['id']}/amend", headers=h, json={"reason": f"revisi {i}", "expected_version": i, "items": [{"product_id": pid, "quantity": qty}]})
        assert r.status_code == 200, r.text
        assert (r.json()["items"][0].get("over_request") or {}).get("qty") == lebih, (qty, r.json()["items"][0].get("over_request"))
    assert r.json()["items"][0]["over_request"]["reason"] == "revisi 3"


async def test_harga_kontrak_dipastikan_dua_kali_satu_riwayat(klien, kepala_admin, db, d):
    h, pid = kepala_admin, await barang(db)
    k = (await klien.post("/api/purchase-orders/blanket", headers=h, json={"supplier_id": d["sup"], "warehouse_id": d["transit"],
                          "items": [{"product_id": pid, "contract_qty": 100, "unit": "yard", "contract_price": 95_000}]})).json()
    await db.purchase_orders.update_one({"id": k["id"]}, {"$unset": {"contract_items.0.harga_asal": ""}})
    for _ in range(2):
        r = await klien.post(f"/api/purchase-orders/{k['id']}/contract-prices", headers=h, json={"items": [{"product_id": pid, "contract_price": 60_000}]})
        assert r.status_code == 200 and r.json()["contract_items"][0]["contract_price"] == 60_000, r.text
    dok = await db.purchase_orders.find_one({"id": k["id"]})
    assert sum(t.get("event", t.get("status")) == "price_confirmed" or "dipastikan" in str(t.get("label")) for t in dok["timeline"]) == 1
    assert dok["contract_items"][0]["harga_dipastikan"]["harga_lama"] == 95_000


# ═══ Retur beli ══════════════════════════════════════════════════════════════════════════════════════════════════════
async def _roll(db, d, pid, panjang, **isi):
    rid = uid("roll")
    await db.inventory_rolls.insert_one({"id": rid, "roll_no": rid[-8:], "product_id": pid, "owner_entity_id": KSC, "warehouse_id": d["simpan"], "status": "available",
                                         "length_initial": panjang, "length_remaining": panjang, "length_reserved": 0, "unit": "yard", "grade": "A", "supplier_id": d["sup"],
                                         "created_at": now_iso(), **isi})
    return rid


async def _retur(klien, h, d, pid, **isi):
    baris = {k: isi.pop(k) for k in ("price", "roll_ids", "quantity") if k in isi}
    return await klien.post("/api/purchase-returns", headers=h, json={"supplier_id": d["sup"], "warehouse_id": d["simpan"], "entity_id": KSC, "reason": "cacat", "submit_now": True,
                            "items": [{"product_id": pid, "quantity": 0, "unit": "yard", "reason": "cacat", **baris}], **isi})


async def test_retur_po_lama_termasuk_ppn_tidak_menambah_ppn_dua_kali(klien, kepala_admin, db, d):
    """111.000 sudah termasuk PPN, diskon 10%: 40 yard = 3.996.000, barangnya dulu dinilai beserta PPN-nya."""
    h, pid = kepala_admin, await barang(db)
    lama = await po_lama(db, d, pid, harga=111_000, unit="yard", diskon=10, price_includes_ppn=True, ppn_mode="included", net_subtotal=999_000, ppn_amount=99_000, ppn_rate=11, dpp=900_000)
    for isi in ({"roll_ids": [await _roll(db, d, pid, 40, unit_cost=99_900, po_id=lama["id"])]}, {"quantity": 40}):
        r = await _retur(klien, h, d, pid, po_id=lama["id"], **isi)
        assert r.status_code == 200, r.text
        x = r.json()
        assert (x["items"][0]["price"], x["total_amount"], x["ppn_amount"], x["grand_total"]) == (90_000, 3_600_000, 396_000, 3_996_000)
        assert x["barang_termasuk_ppn"] is True
    # PO-nya sudah ditagih: hutang turun sebesar yang dibayar, PPN masukannya dibalik, barangnya keluar sebesar nilai bukunya
    await db.vendor_bills.insert_one({"id": uid("vb"), "po_id": lama["id"], "status": "posted", "supplier_id": d["sup"], "entity_id": KSC, "items": []})
    rid = await _roll(db, d, pid, 40, unit_cost=99_900, po_id=lama["id"])
    x = (await _retur(klien, h, d, pid, po_id=lama["id"], roll_ids=[rid])).json()
    assert (await klien.post(f"/api/purchase-returns/{x['id']}/approve", headers=h, json={"notes": "ok"})).status_code == 200
    je = await db.journal_entries.find_one({"source_type": "purchase_return", "source_id": x["id"]})
    baris = {ln["account_code"]: (ln["debit"], ln["credit"]) for ln in je["lines"]}
    assert baris["2-1100"] == (3_996_000, 0) and (0, 396_000) in baris.values() and je["total_debit"] == je["total_credit"], baris


async def test_retur_tanpa_po_dan_tanpa_biaya_memakai_harga_beli_terakhir(klien, kepala_admin, db, d):
    h, pid = kepala_admin, await barang(db, jual=95_000)
    rid = await _roll(db, d, pid, 40)
    r = await _retur(klien, h, d, pid, roll_ids=[rid])
    assert r.json()["harga_belum_diisi"] is True and r.json()["total_amount"] is None, r.text   # belum pernah dibeli: menunggu diisi, bukan harga jual
    assert (await _retur(klien, h, d, pid, roll_ids=[rid], price=42_000)).json()["items"][0]["price"] == 42_000
    lama = await po_lama(db, d, pid, harga=50_000, unit="yard", diskon=10, order_discount_percent=2)
    for isi in ({"roll_ids": [await _roll(db, d, pid, 40)]}, {"quantity": 40}):
        r = await _retur(klien, h, d, pid, **isi)
        assert r.status_code == 200, r.text
        assert (r.json()["items"][0]["price"], r.json()["total_amount"], r.json()["items"][0]["price_ref"]) == (44_100, 1_764_000, lama["po_number"])


async def test_harga_retur_terbaca_sebelum_disimpan(klien, kepala_admin, db, d, akun, sesi):
    h, pid = kepala_admin, await barang(db)
    q = {"supplier_id": d["sup"], "product_id": pid, "entity_id": KSC}
    r = await klien.get("/api/purchase-returns/price", headers=h, params=q)
    assert r.status_code == 200 and not r.json()["price"] and "belum ada" in r.json()["note"], r.text
    lama = await po_lama(db, d, pid, harga=50_000, unit="yard")
    assert (await klien.get("/api/purchase-returns/price", headers=h, params=q)).json()["price"] == 50_000
    j = (await klien.get("/api/purchase-returns/price", headers=h, params={**q, "po_id": lama["id"]})).json()
    assert (j["price"], j["source"]) == (50_000, "po")
    rid = await _roll(db, d, pid, 40, unit_cost=48_765)
    assert (await klien.get("/api/purchase-returns/price", headers=h, params={**q, "roll_ids": rid})).json()["unit_cost"] == 48_765
    gudang = await sesi(await akun("warehouse_admin"))
    for tambah in ({}, {"roll_ids": rid}):
        r = await klien.get("/api/purchase-returns/price", headers=gudang, params={**q, **tambah})
        assert "50000" not in r.text and "48765" not in r.text, r.text


async def test_retur_qc_memakai_harga_po_sesudah_diskon_tanpa_ppn(klien, kepala_admin, db, d):
    from services.qc_service import _create_qc_return
    pid = await barang(db)
    po = (await form(klien, kepala_admin, d, pid, qty=100, price=111_000, discount_percent=10, price_includes_ppn=True)).json()
    task = {"id": uid("wms"), "product_id": pid, "warehouse_id": d["transit"], "po_id": po["id"], "unit": "yard"}
    x = await _create_qc_return(task, po, 40, "cacat", "Uji")
    assert (x["items"][0]["price"], x["total_amount"], x["ppn_amount"], x["grand_total"]) == (90_000, 3_600_000, 396_000, 3_996_000)
