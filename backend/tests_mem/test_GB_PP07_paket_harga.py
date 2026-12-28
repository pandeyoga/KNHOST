"""PP-07 — harga, satuan, diskon, dan dasar PPN-nya selalu satu paket dari satu sumber, di semua pintu PO; dan aturan yang dilonggarkan pemilik
(membeli lebih dengan alasan, barang yang sudah diminta cukup diperingatkan)."""
import pytest

from pembantu_pp07 import KSC, barang, dunia, form, ke_po, kontrak, permintaan, po_lama, uid
from pembantu_rqc import larik_bertapis
from test_GB_PP07_pintu_po import PINTU

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module")
async def d(db):
    return await dunia(db)


@pytest.fixture(autouse=True)
async def _pajak_dan_larik(monkeypatch):
    """PT pengusaha kena pajak, PPN efektif 11%, harga bawaan belum termasuk PPN: 111.000 termasuk = 100.000 belum."""
    from services import tax_config_service as tcs

    async def aturan(entity_id, at=None):
        return {"ppn_rate": 11.0, "ppn_mode": "excluded", "is_pkp": True, "dpp_nilai_lain": False, "dpp_pembilang": 11, "dpp_penyebut": 12, "pembulatan_satuan": "dua_desimal",
                "kode_transaksi_diizinkan": [], "kode_transaksi_bawaan": "", "kode_transaksi_lain": "", "sources": {}}
    asli = tcs.tax_settings

    async def pasti(entity_id, at=None):
        return {**await asli(entity_id, at), **{k: v for k, v in (await aturan(entity_id)).items() if not k.startswith(("kode", "sources"))}}
    monkeypatch.setattr(tcs, "tax_settings", pasti)
    with larik_bertapis():
        yield


async def _terakhir(db, d, *, sup=None, harga=111_000.0, diskon=10.0, **isi):
    """Barang yang terakhir dibeli 111.000 sudah termasuk PPN, diskon 10%: 90.000 bersih sebelum PPN."""
    pid = await barang(db)
    await po_lama(db, d, pid, harga=harga, unit="yard", diskon=diskon, sup=sup or d["sup"], **{"price_includes_ppn": True, "ppn_mode": "included", **isi})
    return pid


def baris(po, pid):
    it = next(i for i in po["items"] if i["product_id"] == pid)
    return it["price"], it["discount_percent"], po["price_includes_ppn"]


# ═══ 3, 4: satu paket di semua pintu ═════════════════════════════════════════════════════════════════════════════════
@pytest.mark.parametrize("pintu", [p for p in PINTU if p != "penawaran"])
async def test_diskon_dan_dasar_ppn_ikut_harganya_di_semua_pintu(klien, kepala_admin, db, d, pintu):
    pid = await _terakhir(db, d)
    po = await PINTU[pintu](klien, kepala_admin, db, d, pid, 100, "yard")
    assert po["grand_total"] == 9_990_000, (pintu, baris(po, pid), po["grand_total"])   # 100 x 90.000 + PPN 11%
    assert po["price_includes_ppn"] in (True, False) and po["ppn_mode"] == ("included" if po["price_includes_ppn"] else "excluded")
    harus = {"tarikan": (99_900, 0, True), "revisi": (100_000, 10, False)}   # kontrak tidak punya kolom diskon; PO yang direvisi belum termasuk PPN
    assert baris(po, pid) == harus.get(pintu, (111_000, 10, True)), pintu


async def test_po_lama_tanpa_tanda_ppn_dibaca_dari_hitungan_pajaknya(klien, kepala_admin, db, d):
    pid = await _terakhir(db, d, price_includes_ppn=None)
    assert baris((await form(klien, kepala_admin, d, pid, qty=100)).json(), pid) == (111_000, 10, True)
    pid = await _terakhir(db, d, price_includes_ppn=None, ppn_mode=None)   # tidak ada keterangan apa pun: pengaturan PT
    assert baris((await form(klien, kepala_admin, d, pid, qty=100)).json(), pid) == (111_000, 10, False)


async def test_dua_sumber_berbeda_dasar_disamakan_nilainya(klien, kepala_admin, db, d):
    """Satu PO hanya punya satu jawaban PPN: yang lain dihitung ke sana dan disebut, tidak ditolak dan tidak diam-diam."""
    a, b = await _terakhir(db, d), await barang(db)
    await kontrak(db, d, b, harga=50_000, per="yard")
    r = await klien.post("/api/purchase-orders", headers=kepala_admin, json={"supplier_id": d["sup"], "ship_to_site_id": d["situs"], "entity_id": KSC, "items": [
        {"product_id": p, "quantity": 100, "unit": "yard", "expected_grade": "A"} for p in (a, b)]})
    assert r.status_code == 200, r.text
    po = r.json()
    assert (baris(po, a), baris(po, b)) == ((100_000, 10, False), (50_000, 0, False)) and any("PPN" in w for w in po["warnings"]), po["warnings"]
    assert po["grand_total"] == round((9_000_000 + 5_000_000) * 1.11, 2)


async def test_form_meminta_harga_di_dasar_ppn_yang_dipilih(klien, kepala_admin, db, d):
    pid = await _terakhir(db, d)
    for pilih, harga in ((None, 111_000), (True, 111_000), (False, 100_000)):
        r = (await klien.get("/api/purchase-orders/resolve-sourcing", headers=kepala_admin, params={
            "supplier_id": d["sup"], "product_id": pid, "qty": 100, "unit": "yard", **({"termasuk_ppn": pilih} if pilih is not None else {})})).json()
        assert (r["price"], r["discount_percent"], r["price_includes_ppn"]) == (harga, 10, pilih is not False), r
    r = await form(klien, kepala_admin, d, pid, qty=100, price_includes_ppn=False)
    assert baris(r.json(), pid) == (100_000, 10, False)


async def test_diskon_mati_di_pengaturan_masuk_ke_harganya(klien, kepala_admin, db, d, monkeypatch):
    from services import config_service as cfg, harga_beli
    asli = cfg.get_effective_settings

    async def tanpa_diskon(entity_id=None):
        s = await asli(entity_id)
        return {**s, "purchasing": {**(s.get("purchasing") or {}), "allow_item_discount": False}}
    monkeypatch.setattr(cfg, "get_effective_settings", tanpa_diskon)
    pid = await _terakhir(db, d)
    src = await harga_beli.cari(supplier_id=d["sup"], product_id=pid, qty=1, unit="yard", entity_id=KSC)
    assert (src["price"], src["discount_percent"]) == (99_900, 0)


# ═══ 2: ganti pemasok ════════════════════════════════════════════════════════════════════════════════════════════════
async def test_ganti_pemasok_melepas_diskon_dan_ppn_pemasok_lama(klien, kepala_admin, db, d):
    """Hanya pemasoknya yang diganti: harga, diskon, dan PPN pemasok lama dicari ulang; yang diketik orang tetap."""
    a, b = await _terakhir(db, d), await barang(db)
    await kontrak(db, d, a, harga=80_000, per="yard", partner_id=d["sup2"])
    r = await klien.post("/api/purchase-orders", headers=kepala_admin, json={"supplier_id": d["sup"], "ship_to_site_id": d["situs"], "entity_id": KSC, "items": [
        {"product_id": a, "quantity": 100, "unit": "yard", "expected_grade": "A"}, {"product_id": b, "quantity": 10, "unit": "yard", "price": 7_000, "discount_percent": 5, "expected_grade": "A"}]})
    assert r.status_code == 200, r.text
    r = await klien.post(f"/api/purchase-orders/{r.json()['id']}/amend", headers=kepala_admin, json={"reason": "pemasok lama kehabisan", "supplier_id": d["sup2"]})
    assert r.status_code == 200, r.text
    ppn = r.json()["price_includes_ppn"]
    assert baris(r.json(), a) == (88_800 if ppn else 80_000, 0, ppn) and baris(r.json(), b)[:2] == (7_000, 5)


async def test_revisi_menyimpan_dasar_ppn_dan_menghitung_barang_tambahan(klien, kepala_admin, db, d):
    a, b = await _terakhir(db, d), await barang(db)
    await kontrak(db, d, b, harga=50_000, per="yard")
    po = (await form(klien, kepala_admin, d, a, qty=100)).json()
    await db.purchase_orders.update_one({"id": po["id"]}, {"$unset": {"price_includes_ppn": ""}})   # PO lama tanpa tanda
    lama = {"product_id": a, "quantity": 100, "unit": "yard", "price": 111_000, "discount_percent": 10}
    r = await klien.post(f"/api/purchase-orders/{po['id']}/amend", headers=kepala_admin, json={"reason": "tambah barang", "items": [lama, {"product_id": b, "quantity": 100, "unit": "yard"}]})
    assert r.status_code == 200, r.text
    assert (baris(r.json(), a), baris(r.json(), b)) == ((111_000, 10, True), (55_500, 0, True)) and r.json()["grand_total"] == 9_990_000 + 5_550_000
    assert "price_includes_ppn" not in [c["field"] for c in r.json()["amendments"][-1]["changes"]]   # tidak ada yang berubah
    await db.purchase_orders.update_one({"id": po["id"], "items.product_id": a}, {"$set": {"items.$.received_qty": 10, "status": "partial"}})
    r = await klien.post(f"/api/purchase-orders/{po['id']}/amend", headers=kepala_admin, json={"reason": "ganti ppn", "price_includes_ppn": False})
    assert r.status_code == 400 and "sudah diterima" in r.json()["detail"], r.text


# ═══ sumbernya ikut menyimpan dasar PPN ══════════════════════════════════════════════════════════════════════════════
async def test_penawaran_membawa_dasar_ppn_ke_po_dan_daftar_harga(klien, kepala_admin, db, d):
    pid = await barang(db)
    h = kepala_admin
    rfq = (await klien.post("/api/rfqs", headers=h, json={"ship_to_site_id": d["situs"], "supplier_ids": [d["sup"], d["sup2"]], "items": [{"product_id": pid, "quantity": 100, "unit": "yard"}]})).json()
    assert (await klien.post(f"/api/rfqs/{rfq['id']}/send", headers=h)).status_code == 200
    lid = rfq["items"][0]["line_id"]
    for sup, harga, ppn in ((d["sup"], 105_000, True), (d["sup2"], 100_000, False)):   # 105.000 termasuk PPN lebih murah dari 100.000 belum
        r = await klien.post(f"/api/rfqs/{rfq['id']}/quote", headers=h, json={"supplier_id": sup, "price_includes_ppn": ppn, "lines": [{"line_id": lid, "price": harga}]})
        assert r.status_code == 200, r.text
    c = (await klien.get(f"/api/rfqs/{rfq['id']}/compare", headers=h)).json()
    assert (c["recommended_full_supplier_id"], c["lowest_per_line"][lid]) == (d["sup"], {"supplier_id": d["sup"], "price": 105_000}), c
    r = await klien.post(f"/api/rfqs/{rfq['id']}/award", headers=h, json={"mode": "full", "full_supplier_id": d["sup"]})
    assert r.status_code == 200, r.text
    po = r.json()["pos"][0]
    assert (baris(po, pid), po["grand_total"]) == ((105_000, 0, True), 10_500_000)
    daftar = await db.supplier_price_lists.find_one({"supplier_id": d["sup"], "product_id": pid})
    assert (daftar["price"], daftar["price_includes_ppn"]) == (105_000, True)


async def test_kontrak_dan_daftar_harga_mencatat_dasar_ppn_nya_sejak_dibuat(klien, kepala_admin, db, d):
    """Tidak disebut = pengaturan PT saat itu, ditulis pasti: pengaturan yang berubah belakangan tidak mengubah arti harga lama."""
    h = kepala_admin
    for alamat, isi, ubah in (
            ("/api/supplier-contracts", {"contract_type": "purchase", "partner_id": d["sup"], "tariff_basis": "yard", "tariff_rate": 50_000, "entity_id": KSC}, "/api/supplier-contracts/{}"),
            (f"/api/suppliers/{d['sup']}/price-list", {"price": 50_000, "unit": "yard"}, "/api/supplier-price-list/{}")):
        for kirim, simpan in ((None, False), (True, True)):
            r = await klien.post(alamat, headers=h, json={**isi, "product_id": await barang(db), **({"price_includes_ppn": kirim} if kirim is not None else {})})
            assert r.status_code == 200 and r.json()["price_includes_ppn"] is simpan, (alamat, r.text)
        badan = {"price_includes_ppn": False}
        r = await klien.patch(ubah.format(r.json()["id"]), headers=h, json={"data": badan} if "price-list" in alamat else badan)
        assert r.status_code == 200 and r.json()["price_includes_ppn"] is False, r.text


async def test_barang_pemasok_menyimpan_diskon_dan_dasar_ppn_harga_terakhirnya(klien, kepala_admin, db, d):
    from services import supplier_item_service as sis
    pid = await _terakhir(db, d)
    await db.supplier_items.insert_one({"id": uid("sit"), "supplier_id": d["sup"], "product_id": pid, "supplier_sku": uid("KD"), "status": "active", "supplier_uom": "yard", "entity_id": KSC})
    assert (await form(klien, kepala_admin, d, pid, qty=5)).status_code == 200
    r = await db.supplier_items.find_one({"product_id": pid})
    assert (r["last_price"], r["last_price_discount_percent"], r["last_price_includes_ppn"]) == (111_000, 10, True)
    await sis.patch_item(r["id"], {"last_price": "95000"}, actor="Uji", dilihat={"last_price": 111_000})
    r = await db.supplier_items.find_one({"product_id": pid})
    assert (r["last_price"], r["last_price_discount_percent"], r["last_price_includes_ppn"]) == (95_000, 0, None)


async def test_nilai_penerimaan_dan_faktur_po_termasuk_ppn_sama(klien, kepala_admin, db, d):
    """Harga neto baris = tanpa PPN dan sesudah diskon: nilai barang diterima sama dengan yang dihapus fakturnya. PO lama tetap cara lamanya."""
    from services.po_pricing import po_line_net_unit_price
    pid = await _terakhir(db, d)
    po = (await form(klien, kepala_admin, d, pid, qty=100)).json()
    assert po_line_net_unit_price(po, product_id=pid) == 90_000
    assert po_line_net_unit_price({k: v for k, v in po.items() if k != "nilai_tanpa_ppn"}, product_id=pid) == 99_900
    from services.vendor_bill_service import grir_fields
    g = await grir_fields({"po_id": po["id"], "items": [{"product_id": pid, "billed_qty": 100}], "grand_total": po["grand_total"], "ppn_amount": po["ppn_amount"]})
    assert (g["grir_amount"], g["price_variance_amount"]) == (9_000_000, 0)


async def test_tagihan_pemasok_sebesar_po_nya(klien, kepala_admin, db, d):
    """Dulu tagihan mengambil harga PO tanpa diskonnya lalu menambah PPN sekali lagi: PO 9.990.000 ditagih 12.321.000."""
    pid = await _terakhir(db, d)
    po = (await form(klien, kepala_admin, d, pid, qty=100, order_discount_percent=0)).json()
    await db.purchase_orders.update_one({"id": po["id"], "items.product_id": pid}, {"$set": {"items.$.received_qty": 100, "status": "completed"}})
    c = (await klien.get(f"/api/purchase-orders/{po['id']}/billing-context", headers=kepala_admin)).json()
    assert (c["items"][0]["po_price"], c["items"][0]["discount_percent"], c["price_includes_ppn"], c["order_discount_percent"]) == (111_000, 10, True, 0)
    r = await klien.post("/api/vendor-bills", headers=kepala_admin, json={"po_id": po["id"], "supplier_invoice_no": uid("INV"), "items": [{"product_id": pid, "billed_qty": 100, "price": 111_000}]})
    assert r.status_code == 200, r.text
    b = r.json()
    assert (b["grand_total"], b["ppn_amount"], b["match_status"]) == (po["grand_total"], po["ppn_amount"], "matched"), b
    from services.vendor_bill_service import evaluate_match
    kini = await db.purchase_orders.find_one({"id": po["id"]}, {"_id": 0})
    for diskon, hasil in ((10, "matched"), (0, "warning")):   # faktur yang melupakan diskonnya = selisih harga, bukan cocok
        m = evaluate_match(kini, [{"product_id": pid, "quantity": 10, "billed_qty": 10, "price": 111_000, "discount_percent": diskon}], "received", {}, 0, 5)
        assert m["match_status"] == hasil, m


# ═══ 1: jumlah kosong bukan jumlah penuh ═════════════════════════════════════════════════════════════════════════════
@pytest.mark.parametrize("isi", [{"quantity": 0}, {"quantity": ""}, {"quantity": None}])
async def test_jumlah_kosong_ditolak_bukan_seluruh_permintaan(klien, kepala_admin, db, d, isi):
    pid = await barang(db)
    await kontrak(db, d, pid, harga=50_000, per="yard")
    pr = await permintaan(klien, kepala_admin, d, pid, qty=100)
    r = await ke_po(klien, kepala_admin, d, pr, items=[{"product_id": pid, **isi}])
    assert r.status_code == 400 and "Isi jumlah" in r.json()["detail"], r.text
    r = await form(klien, kepala_admin, d, pid, qty=isi["quantity"])
    assert r.status_code == 400 and "lebih dari 0" in r.json()["detail"], r.text
    r = await ke_po(klien, kepala_admin, d, pr, items=[{"product_id": pid, "price": 51_000}])   # tidak dikirim = seluruh sisanya
    assert r.status_code == 200 and r.json()["po"]["items"][0]["quantity"] == 100, r.text


async def test_kartu_tanya_kn_jumlah_kosong_ditanyakan(klien, kepala_admin, db, d):
    from test_GB_PP07_kontrak_revisi import _kartu
    a, b = await _terakhir(db, d), await _terakhir(db, d)
    kartu = await _kartu(klien, kepala_admin, d, (a, 10), (b, 20))

    async def setuju(*jumlah):
        return await klien.post(f"/api/ai/actions/{kartu}/confirm", headers=kepala_admin, json={"edits": {"pos": [{"ship_to_site_id": d["situs"], "items": [{"quantity": q} for q in jumlah]}]}})
    for kosong in ("", None):
        r = await setuju(kosong, 5)
        assert r.status_code == 400 and "Isi jumlah" in r.json()["detail"], r.text
    r = await setuju(0, 5)   # nol = memang tidak dipesan
    assert r.status_code == 200 and r.json()["status"] == "confirmed", r.text
    po = await db.purchase_orders.find_one({"po_number": r.json()["result"][0]})
    assert [(i["product_id"], i["quantity"]) for i in po["items"]] == [(b, 5)] and baris(po, b) == (111_000, 10, True)


async def test_kartu_tanya_kn_harga_tak_tampil_dicari_lagi_menurut_formnya(klien, kepala_admin, db, d):
    """Pembuka yang tidak melihat harga mengganti satuan dan pilihan PPN: harga kartu tidak ditempelkan ke satuan dan dasar yang lain."""
    from test_GB_PP07_kontrak_revisi import _kartu
    pid = await _terakhir(db, d)
    kartu = await _kartu(klien, kepala_admin, d, (pid, 10))
    r = await klien.post(f"/api/ai/actions/{kartu}/confirm", headers=kepala_admin, json={"edits": {"pos": [{"ship_to_site_id": d["situs"], "price_includes_ppn": False, "items": [
        {"product_id": pid, "quantity": 10, "unit": "meter", "price": 0, "expected_grade": "A"}]}]}})
    assert r.status_code == 200 and r.json()["status"] == "confirmed", r.text
    po = await db.purchase_orders.find_one({"po_number": r.json()["result"][0]})
    assert baris(po, pid)[1:] == (10, False) and abs(baris(po, pid)[0] - 109_361.33) < 0.5, baris(po, pid)


# ═══ 5: kontrak lama berisi harga jual ═══════════════════════════════════════════════════════════════════════════════
async def test_kontrak_lama_berharga_jual_tidak_dipakai_sampai_dipastikan(klien, kepala_admin, db, d):
    h, pid = kepala_admin, await barang(db, jual=95_000)
    r = await klien.post("/api/purchase-orders/blanket", headers=h, json={"supplier_id": d["sup"], "warehouse_id": d["simpan"], "items": [{"product_id": pid, "contract_qty": 100, "contract_price": 95_000}]})
    bid = r.json()["id"]
    await db.purchase_orders.update_one({"id": bid}, {"$unset": {"contract_items.0.harga_asal": ""}})   # kontrak yang lahir sebelum asal harganya dicatat
    src = (await klien.get("/api/purchase-orders/resolve-sourcing", headers=h, params={"supplier_id": d["sup"], "product_id": pid, "qty": 10})).json()
    assert src["price"] == 0 and "harga jual" in src["note"], src
    assert (await form(klien, h, d, pid)).status_code == 400
    r = await klien.post(f"/api/purchase-orders/{bid}/call-off", headers=h, json={"items": [{"product_id": pid, "quantity": 10}]})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "HARGA_KONTRAK_RAGU", r.text
    daftar = (await klien.get("/api/purchase-orders/blanket", headers=h, params={"page": 1, "page_size": 100, "harga_ragu": True})).json()
    assert bid in [b["id"] for b in daftar["items"]] and daftar["harga_ragu"] >= 1
    r = await klien.post(f"/api/purchase-orders/{bid}/contract-prices", headers=h, json={"items": [{"product_id": pid, "contract_price": 60_000}]})
    assert r.status_code == 200 and (r.json()["contract_items"][0]["contract_price"], r.json()["contract_value_cap"]) == (60_000, 6_000_000), r.text
    po = (await form(klien, h, d, pid, qty=10)).json()
    assert (po["items"][0]["price"], po["items"][0]["price_source"]) == (60_000, "blanket")
    daftar = (await klien.get("/api/purchase-orders/blanket", headers=h, params={"page": 1, "page_size": 100, "harga_ragu": True})).json()
    assert bid not in [b["id"] for b in daftar["items"]]


async def test_tarikan_lama_berharga_jual_bukan_harga_terakhir(klien, kepala_admin, db, d):
    """PO yang dulu ditarik dari kontrak berisi harga jual: harganya tidak menjadi harga beli PO berikutnya, juga lewat Barang Pemasok."""
    from services import supplier_item_service as sis
    pid = await barang(db, jual=95_000)
    await po_lama(db, d, pid, harga=95_000, unit="yard", po_type="call_off")
    await db.supplier_items.insert_one({"id": uid("sit"), "supplier_id": d["sup"], "product_id": pid, "supplier_sku": uid("KD"), "status": "active", "supplier_uom": "yard", "entity_id": KSC,
                                        "last_price": 95_000, "last_price_po_id": "po_lama"})
    src = (await klien.get("/api/purchase-orders/resolve-sourcing", headers=kepala_admin, params={"supplier_id": d["sup"], "product_id": pid, "qty": 10})).json()
    assert src["price"] == 0 and "harga jual" in src["note"], src
    await sis.segarkan_harga_terakhir(d["sup"], [pid])
    assert (await db.supplier_items.find_one({"product_id": pid}))["last_price"] == 0
    assert (await form(klien, kepala_admin, d, pid, qty=10, price=95_000)).status_code == 200   # diketik orang: dipastikan
    src = (await klien.get("/api/purchase-orders/resolve-sourcing", headers=kepala_admin, params={"supplier_id": d["sup"], "product_id": pid, "qty": 10})).json()
    assert (src["price"], src["source"]) == (95_000, "last_po")


# ═══ 6: MD membeli bahan ═════════════════════════════════════════════════════════════════════════════════════════════
async def test_pembeli_bahan_mendapat_harga_bahannya_saja(klien, akun, sesi, db, d):
    h = await sesi(await akun("md"))
    bahan, jadi = await barang(db, stage="grey"), await barang(db)
    for p in (bahan, jadi):
        await kontrak(db, d, p, harga=30_000, per="yard")

    async def tanya(p):
        return await klien.get("/api/purchase-orders/resolve-sourcing", headers=h, params={"supplier_id": d["sup"], "product_id": p, "qty": 10})
    r = await tanya(bahan)
    assert r.status_code == 200 and r.json()["source"] == "contract", r.text
    r = await tanya(jadi)
    assert r.status_code == 403 and "hanya untuk pembelian bahan" in str(r.json()["detail"]), r.text


# ═══ 7: bulan anggaran ═══════════════════════════════════════════════════════════════════════════════════════════════
async def test_tanggal_datang_kosong_tidak_menggeser_bulan_anggaran(klien, kepala_admin, db, d):
    from services.book_date import tanggal_buku
    from services.budget_service import tanggal_anggaran
    pid = await barang(db)
    await kontrak(db, d, pid, harga=50_000, per="yard", lead_time_days=90)
    po = (await form(klien, kepala_admin, d, pid, expected_delivery_date="")).json()
    assert po["expected_delivery_date"] > tanggal_buku() and tanggal_anggaran(po) == tanggal_buku()
    assert tanggal_anggaran((await form(klien, kepala_admin, d, pid, expected_delivery_date="2027-05-10")).json()) == "2027-05-10"
    pr = await permintaan(klien, kepala_admin, d, pid, qty=30)
    assert tanggal_anggaran((await ke_po(klien, kepala_admin, d, pr, items=[{"product_id": pid, "quantity": 10}])).json()["po"]) == "2027-03-01"   # tidak dikirim: tanggal permintaannya
    assert tanggal_anggaran((await ke_po(klien, kepala_admin, d, pr, expected_delivery_date="")).json()["po"]) == tanggal_buku()
    r = await klien.post(f"/api/purchase-orders/{po['id']}/amend", headers=kepala_admin, json={"reason": "mundur", "expected_delivery_date": "2027-06-15"})
    assert tanggal_anggaran(r.json()) == "2027-06-15"


# ═══ 8, 10: permintaan dan barang lain dalam satu PO, membeli lebih dengan alasan ════════════════════════════════════
async def test_barang_di_luar_permintaan_ikut_di_po_yang_sama(klien, kepala_admin, db, d):
    diminta, lain = await barang(db), await barang(db)
    for p in (diminta, lain):
        await kontrak(db, d, p, harga=50_000, per="yard")
    pr = await permintaan(klien, kepala_admin, d, diminta, qty=100)
    r = await ke_po(klien, kepala_admin, d, pr, items=[{"product_id": diminta, "quantity": 60}, {"product_id": lain, "quantity": 7, "unit": "yard", "expected_grade": "A"}])
    assert r.status_code == 200, r.text
    po = r.json()["po"]
    assert {i["product_id"]: (i["quantity"], i["price"], bool(i["pr_allocations"])) for i in po["items"]} == {diminta: (60, 50_000, True), lain: (7, 50_000, False)}
    assert (await db.purchase_requisitions.find_one({"id": pr["id"]}))["items"][0]["realized_qty"] == 60
    r = await ke_po(klien, kepala_admin, d, pr, items=[{"product_id": diminta, "quantity": 40}, {"product_id": lain, "quantity": 0, "unit": "yard", "expected_grade": "A"}])
    assert r.status_code == 400 and "lebih dari 0" in r.json()["detail"], r.text


async def test_membeli_lebih_dari_permintaan_dengan_alasan_dan_tercatat(klien, kepala_admin, db, d):
    pid = await barang(db)
    await kontrak(db, d, pid, harga=50_000, per="yard")
    pr = await permintaan(klien, kepala_admin, d, pid, qty=100)
    r = await ke_po(klien, kepala_admin, d, pr, items=[{"product_id": pid, "quantity": 120}])
    assert r.status_code == 409 and r.json()["detail"]["code"] == "LEBIH_PERMINTAAN" and "lebih 20 yard" in r.json()["detail"]["message"], r.text
    r = await ke_po(klien, kepala_admin, d, pr, items=[{"product_id": pid, "quantity": 120}], over_reason="satu bal utuh")
    assert r.status_code == 200, r.text
    po = r.json()["po"]
    it = po["items"][0]
    assert (it["quantity"], [a["qty"] for a in it["pr_allocations"]], it["over_request"]["qty"], it["over_request"]["reason"]) == (120, [100], 20, "satu bal utuh")
    kini = await db.purchase_requisitions.find_one({"id": pr["id"]})
    assert (kini["items"][0]["realized_qty"], kini["status"]) == (100, "converted")
    assert any("satu bal utuh" in str(t) for t in kini["timeline"]) and any("satu bal utuh" in str(t) for t in po["timeline"])


async def test_penawaran_atas_permintaan_yang_sudah_dibeli_boleh_dengan_alasan(klien, kepala_admin, db, d):
    h, pid = kepala_admin, await barang(db)
    await kontrak(db, d, pid, harga=50_000, per="yard")
    pr = await permintaan(klien, h, d, pid, qty=100)
    rfq = (await klien.post("/api/rfqs", headers=h, json={"source": "pr", "pr_id": pr["id"], "supplier_ids": [d["sup"]]})).json()
    await klien.post(f"/api/rfqs/{rfq['id']}/send", headers=h)
    await klien.post(f"/api/rfqs/{rfq['id']}/quote", headers=h, json={"supplier_id": d["sup"], "lines": [{"line_id": rfq["items"][0]["line_id"], "price": 48_000}]})
    assert (await ke_po(klien, h, d, pr, items=[{"product_id": pid, "quantity": 70}])).status_code == 200   # sebagian keburu dibeli lewat PO lain
    menang = {"mode": "full", "full_supplier_id": d["sup"]}
    r = await klien.post(f"/api/rfqs/{rfq['id']}/award", headers=h, json=menang)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "LEBIH_PERMINTAAN" and "sisanya 30 dari 100" in r.json()["detail"]["message"], r.text
    r = await klien.post(f"/api/rfqs/{rfq['id']}/award", headers=h, json={**menang, "over_reason": "sekalian stok toko"})
    assert r.status_code == 200, r.text
    it = r.json()["pos"][0]["items"][0]
    assert (it["quantity"], it["over_request"]["qty"], it["over_request"]["reason"]) == (100, 70, "sekalian stok toko")
    kini = await db.purchase_requisitions.find_one({"id": pr["id"]})
    assert (kini["items"][0]["realized_qty"], kini["status"]) == (100, "converted")


# ═══ 9, 10: barang yang sudah diminta cukup diperingatkan ════════════════════════════════════════════════════════════
async def test_barang_yang_sudah_diminta_diperingatkan_tidak_ditahan(klien, kepala_admin, db, d):
    from test_GB_PP07_kontrak_revisi import _kartu, _menang, _rfq, _setuju
    h, pid, lain = kepala_admin, await barang(db), await barang(db)
    for p in (pid, lain):
        await kontrak(db, d, p, harga=50_000, per="yard")
    pr = await permintaan(klien, h, d, pid, qty=100)

    def disebut(po):
        return any(pr["number"] in w for w in po.get("warnings") or po.get("purchase_warnings") or [])
    r = await form(klien, h, d, pid, qty=10)
    assert r.status_code == 200 and disebut(r.json()), r.text
    rfq, _ = await _rfq(klien, h, d, pid)
    r = await _menang(klien, h, d, rfq)
    assert r.status_code == 200 and disebut(r.json()["pos"][0]), r.text
    kartu = await _kartu(klien, h, d, (pid, 10))
    r = await _setuju(klien, h, kartu, d, (pid, 10, 0))
    assert r.status_code == 200 and r.json()["status"] == "confirmed", r.text
    # revisi: barang yang ditambah atau dinaikkan
    po = (await form(klien, h, d, lain, qty=5)).json()
    isi = [{"product_id": lain, "quantity": 5, "unit": "yard"}]
    r = await klien.post(f"/api/purchase-orders/{po['id']}/amend", headers=h, json={"reason": "tambah", "items": [*isi, {"product_id": pid, "quantity": 10, "unit": "yard"}]})
    assert r.status_code == 200 and disebut(r.json()), r.text
    r = await klien.post(f"/api/purchase-orders/{po['id']}/amend", headers=h, json={"reason": "catatan saja", "notes": "x"})
    assert r.status_code == 200 and not disebut(r.json()), r.text
    # PO dari permintaannya sendiri tidak memperingatkan permintaan itu
    dari = (await ke_po(klien, h, d, pr)).json()
    assert not any(pr["number"] in w for w in dari["warnings"])
