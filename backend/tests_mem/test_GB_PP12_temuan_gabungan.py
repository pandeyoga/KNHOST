"""PP-12 bersama PP-07, temuan tinjauan gabungan: hutang selalu ke pemasok PO-nya, tagihan barang gratis bukan hutang, diskon pesanan terkunci
sesudah barang diterima, dan retur lewat pemasok dibukukan sebesar yang dilihat."""
import pytest

from core_utils import now_iso
from pembantu_pp12 import KSC, dunia, po, uid
from test_GB_PP12_satu_nilai_retur import _roll
from test_GB_PP12_tagihan_po import tagih

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module")
async def d(klien, db, akun, sesi, kepala_admin):
    d = await dunia(klien, db, akun, sesi, kepala_admin)
    d["lain"] = uid("sup")
    await db.suppliers.insert_one({**{k: v for k, v in (await db.suppliers.find_one({"id": d["sup"]})).items() if k != "_id"}, "id": d["lain"], "name": "Pemasok pengganti PP-12",
                                   "code": d["lain"][-8:].upper()})
    return d


async def _po_belum_datang(d, qty=100, **lain):
    return await po(d, qty=qty, harga=14_000, diterima=0, status="pending", **lain)


async def _ganti(d, p, **isi):
    kini = await d["db"].purchase_orders.find_one({"id": p["id"]})
    return await d["klien"].post(f"/api/purchase-orders/{p['id']}/amend", headers=d["a"], json={
        "reason": "ganti pemasok", "expected_version": int(kini.get("version") or 1), **({"supplier_id": d["lain"]} if not isi else isi)})


async def _terima(d, p, qty=100.0):
    """Barangnya datang sesudah itu: baris PO dan jurnal terimanya."""
    from services import gl_service as gl
    from services.po_pricing import po_line_net_unit_price
    kini = await d["db"].purchase_orders.find_one({"id": p["id"]}, {"_id": 0})
    await d["db"].purchase_orders.update_one({"id": p["id"]}, {"$set": {"items.0.received_qty": qty, "status": "partial"}})
    tid = uid("tsk")
    await d["db"].wms_tasks.insert_one({"id": tid, "flow_type": "inbound", "status": "completed", "po_id": p["id"], "entity_id": KSC, "created_at": now_iso()})
    await gl.post_goods_receipt(task_id=tid, entity_id=KSC, amount=round(qty * po_line_net_unit_price(kini, line_id="L1"), 2), label=p["po_number"], po_id=p["id"])


async def _draf(d, p):
    r = await tagih(d, p, submit_now=False)
    assert r.status_code == 200 and r.json()["status"] == "draft", r.text
    return r.json()


# ═══ 1. Hutang ke pemasok yang salah ═════════════════════════════════════════════════════════════════════════════════
async def test_pemasok_po_tidak_diganti_selama_ada_tagihannya(d, db):
    """Draf tagihan milik pemasok lama: disebut nomornya dan jalan keluarnya, dan sesudah dibatalkan pemasoknya bisa diganti."""
    p = await _po_belum_datang(d)
    b = await _draf(d, p)
    r = await _ganti(d, p)
    assert r.status_code == 400 and b["bill_number"] in r.json()["detail"] and "atalkan" in r.json()["detail"], r.text
    assert b["bill_number"] in (await d["klien"].get(f"/api/purchase-orders/{p['id']}", headers=d["a"])).json()["pemasok_terkunci"]
    assert (await d["klien"].post(f"/api/vendor-bills/{b['id']}/cancel", headers=d["a"], json={"notes": "pemasoknya diganti"})).status_code == 200
    r = await _ganti(d, p)
    assert r.status_code == 200 and (await db.purchase_orders.find_one({"id": p["id"]}))["supplier_id"] == d["lain"], r.text
    await _terima(d, p)
    r = await d["klien"].post(f"/api/vendor-bills/{b['id']}/submit", headers=d["a"])
    assert r.status_code == 409 and (await tagih(d, p)).json()["supplier_id"] == d["lain"], r.text


@pytest.mark.parametrize("pintu", ["kirim", "setujui"])
async def test_tagihan_yang_pemasoknya_beda_dengan_po_tidak_menjadi_hutang(d, db, pintu):
    """Data lama, atau lolos dari kuncinya: draf 1.554.000 milik pemasok lama tidak pernah menjadi hutang, dari pintu mana pun."""
    p = await _po_belum_datang(d)
    b = await _draf(d, p)
    await db.purchase_orders.update_one({"id": p["id"]}, {"$set": {"supplier_id": d["lain"], "supplier_name": "Pemasok pengganti PP-12"}})
    await _terima(d, p)
    if pintu == "setujui":
        await db.vendor_bills.update_one({"id": b["id"]}, {"$set": {"status": "pending_approval", "approval_required": True}})
    r = await d["klien"].post(f"/api/vendor-bills/{b['id']}/{'submit' if pintu == 'kirim' else 'approve'}", headers=d["b"], json={})
    assert r.status_code == 400 and "Pemasok pengganti PP-12" in str(r.json()["detail"]) and p["po_number"] in str(r.json()["detail"]), r.text
    kini = await db.vendor_bills.find_one({"id": b["id"]})
    assert kini["status"] in ("draft", "pending_approval") and not await db.journal_entries.find_one({"source_id": b["id"]})
    lihat = (await d["klien"].get(f"/api/vendor-bills/{b['id']}", headers=d["b"])).json()
    assert lihat["match_status"] == "blocked" and "Pemasok pengganti PP-12" in str(lihat["match_exceptions"]), lihat
    assert (await d["klien"].post(f"/api/vendor-bills/{b['id']}/{'cancel' if pintu == 'kirim' else 'reject'}", headers=d["b"], json={"notes": "pemasoknya salah"})).status_code == 200


async def test_po_lama_yang_pemasoknya_baru_ditautkan_tetap_bisa_ditagih(d, db):
    """PO lama hanya punya nama; sesudah ditautkan ke datanya, tagihan yang dicatat sebelumnya tetap milik pemasok yang sama."""
    p = await po(d, qty=100, harga=14_000, supplier_id="")
    b = await _draf(d, p)
    await db.vendor_bills.update_one({"id": b["id"]}, {"$set": {"supplier_id": "", "supplier_name": "PEMASOK  PP-12"}})
    await db.purchase_orders.update_one({"id": p["id"]}, {"$set": {"supplier_id": d["sup"]}})
    r = await d["klien"].post(f"/api/vendor-bills/{b['id']}/submit", headers=d["a"])
    assert r.status_code == 200 and r.json()["status"] == "posted", r.text


async def test_retur_dan_pembayaran_lama_juga_menahan_ganti_pemasok(d, db):
    p = await _po_belum_datang(d)
    r = await d["klien"].post("/api/purchase-returns", headers=d["a"], json={"po_id": p["id"], "warehouse_id": d["wid"], "submit_now": True, "reason": "cacat",
                              "items": [{"product_id": d["pid"], "quantity": 10, "unit": "meter", "condition": "damaged"}]})
    assert r.status_code == 200, r.text
    z = await _ganti(d, p)
    assert z.status_code == 400 and r.json()["number"] in z.json()["detail"], z.text
    assert (await d["klien"].post(f"/api/purchase-returns/{r.json()['id']}/reject", headers=d["b"], json={"notes": "salah catat"})).status_code == 200
    assert (await _ganti(d, p)).status_code == 200
    q = await _po_belum_datang(d, amount_paid=500_000)   # dibayar langsung dari PO sebelum cara itu ditutup
    z = await _ganti(d, q)
    assert z.status_code == 400 and "dibayar" in z.json()["detail"], z.text


async def test_retur_yang_pemasoknya_beda_dengan_po_ditolak(d, db):
    p = await po(d, qty=100, harga=14_000)
    isi = {"po_id": p["id"], "warehouse_id": d["wid"], "submit_now": True, "reason": "cacat", "items": [{"product_id": d["pid"], "quantity": 10, "unit": "meter", "condition": "damaged"}]}
    r = await d["klien"].post("/api/purchase-returns", headers=d["a"], json={**isi, "supplier_id": d["lain"]})
    assert r.status_code == 400 and p["po_number"] in r.json()["detail"], r.text
    x = (await d["klien"].post("/api/purchase-returns", headers=d["a"], json=isi)).json()
    await _roll(d, p)
    await db.purchase_orders.update_one({"id": p["id"]}, {"$set": {"supplier_id": d["lain"], "supplier_name": "Pemasok pengganti PP-12"}})   # data lama
    r = await d["klien"].post(f"/api/purchase-returns/{x['id']}/approve", headers=d["b"], json={})
    assert r.status_code == 400 and "Pemasok pengganti PP-12" in r.json()["detail"], r.text
    assert not await db.journal_entries.find_one({"source_id": x["id"]})


async def test_selisih_tanpa_nama_barang_terbaca_utuh_di_kontrabon(d, db):
    """Tagihan lama yang pemasoknya beda dengan PO-nya: rincian di kontrabon menyebut nomor tagihan lalu sebabnya, tanpa nama barang yang kosong."""
    p = await po(d, qty=10, harga=14_000)
    b = (await tagih(d, p)).json()
    await db.purchase_orders.update_one({"id": p["id"]}, {"$set": {"supplier_id": d["lain"], "supplier_name": "Pemasok pengganti PP-12"}})
    cb = await d["klien"].post("/api/contra-bons", headers=d["a"], json={"supplier_id": d["sup"], "entity_id": KSC, "bills": [{"bill_id": b["id"]}]})
    assert cb.status_code == 200, cb.text
    await d["klien"].post(f"/api/contra-bons/{cb.json()['id']}/submit", headers=d["a"], json={})
    r = await d["klien"].post(f"/api/contra-bons/{cb.json()['id']}/verify", headers=d["b"], json={})
    assert r.status_code == 400 and f"{b['bill_number']}, PO {p['po_number']} atas nama Pemasok pengganti PP-12, bukan Pemasok PP-12" in str(r.json()["detail"]), r.text


async def test_uang_muka_tetap_milik_pemasok_yang_dibayar(d, db):
    """Uang muka dicatat untuk pemasok, tidak menunjuk PO: mengganti pemasok PO tidak memindahkannya, dan tagihan pemasok baru tidak bisa memakainya."""
    from services import supplier_advance_service as sas
    p, rek, k = await _po_belum_datang(d), uid("rek"), d["klien"]
    await db.bank_accounts.insert_one({"id": rek, "name": "Bank PP-12", "entity_id": KSC, "account_type": "bank", "cash_type": "kas_besar", "is_active": True, "opening_balance": 0})
    u = (await k.post("/api/supplier-prepayments", headers=d["a"], json={"pihak_id": d["sup"], "amount": 300_000, "alasan": "uang muka uji PP-12"})).json()["id"]
    for aksi, h, isi in (("submit", d["a"], {}), ("approve", d["b"], {}), ("pay", d["a"], {"account_id": rek, "txn_date": now_iso()[:10]})):
        r = await k.post(f"/api/supplier-prepayments/{u}/{aksi}", headers=h, json=isi)
        assert r.status_code == 200, r.text
    assert (await _ganti(d, p)).status_code == 200
    await _terima(d, p)
    r = await tagih(d, await db.purchase_orders.find_one({"id": p["id"]}, {"_id": 0}))
    assert (r.status_code, r.json()["supplier_id"], r.json()["status"]) == (200, d["lain"], "posted"), r.text
    assert (await sas.sisa_pemasok(KSC, d["sup"]), await sas.sisa_pemasok(KSC, d["lain"])) == (300_000, 0)
    from services.contra_bon_service import available_credits
    a, b = [(await available_credits(d[s], KSC))["supplier_advances"] for s in ("sup", "lain")]
    assert len(a) == 1 and b == []


# ═══ 2. Tagihan yang seluruhnya barang gratis ════════════════════════════════════════════════════════════════════════
async def test_tagihan_barang_gratis_bukan_hutang(d, db):
    from services.contra_bon_service import billable_bills
    p = await po(d, qty=100, harga=14_000, diskon=100)
    r = await tagih(d, p)
    assert r.status_code == 200 and (r.json()["status"], r.json()["grand_total"]) == ("posted", 0), r.text
    b = r.json()
    assert (b["financials"]["grand_total"], b["financials"]["outstanding"], b["financials"]["payment_status"]) == (0, 0, "paid")
    assert b["id"] not in [x["bill_id"] for x in await billable_bills(d["sup"], KSC)]
    h = (await d["klien"].get("/api/vendor-bills/payables/summary", headers=d["a"], params={"entity_id": KSC})).json()
    assert b["id"] not in [x["bill_id"] for x in h["bills"]]
    r = await d["klien"].post("/api/contra-bons", headers=d["a"], json={"supplier_id": d["sup"], "entity_id": KSC, "bills": [{"bill_id": b["id"], "applied_amount": 1_400_000}]})
    assert r.status_code in (400, 409), r.text


def test_nol_bukan_tidak_terisi():
    """Tagihan lama tanpa `grand_total` tetap terbaca dari jumlah barangnya."""
    from core_utils import total_dokumen
    from services.vendor_bill_service import bill_financials
    for dok, nilai in (({"grand_total": 0, "total_amount": 1_400_000}, 0), ({"total_amount": 1_400_000}, 1_400_000), ({"grand_total": None, "total_amount": 5}, 5), ({"grand_total": "", "total_amount": 5}, 5),
                       ({"grand_total": 7, "total_amount": 5}, 7), ({}, 0)):
        assert total_dokumen(dok) == nilai and bill_financials(dok)["outstanding"] == nilai, dok


# ═══ 3. Diskon pesanan ═══════════════════════════════════════════════════════════════════════════════════════════════
async def test_diskon_pesanan_terkunci_sesudah_barang_diterima(d, db):
    p = await po(d, qty=100, harga=14_000, diterima=40)
    await db.purchase_orders.update_one({"id": p["id"]}, {"$set": {"status": "partial"}})
    r = await _ganti(d, p, order_discount_percent=10)
    assert r.status_code == 400 and "iskon pesanan" in r.json()["detail"], r.text
    assert (await db.purchase_orders.find_one({"id": p["id"]}))["order_discount_percent"] == 0
    assert (await _ganti(d, p, order_discount_percent=0, notes="catatan")).status_code == 200   # angka yang sama bukan perubahan
    q = await _po_belum_datang(d)
    assert (await _ganti(d, q, order_discount_percent=10)).status_code == 200


@pytest.fixture()
async def tanpa_diskon():
    """→ fungsi yang mematikan sakelar "Izinkan diskon", dipanggil sesudah PO-nya disepakati; dihidupkan lagi sesudah ujinya."""
    from services import config_resolver as resolver

    async def pasang(nilai):
        for k in ("purchasing.allow_item_discount", "purchasing.allow_order_discount"):
            await resolver.set_value(k, nilai, scope_type="global", scope_id="", reason="uji PP-12", actor="uji")
    yield lambda: pasang(False)
    await pasang(True)


@pytest.mark.parametrize("diterima", [0, 40])
async def test_sakelar_diskon_tidak_menghapus_yang_sudah_disepakati(d, db, tanpa_diskon, diterima):
    """Mengubah catatan saja tidak menaikkan 1.328.670 menjadi 1.554.000, juga di PO yang belum menerima apa pun."""
    p = await po(d, qty=100, harga=14_000, diterima=diterima, diskon=5, diskon_pesanan=10, status="partial" if diterima else "pending")
    assert p["grand_total"] == 1_328_670
    await tanpa_diskon()
    isi = [{"product_id": d["pid"], "quantity": 100, "unit": "meter", "price": 14_000, "discount_percent": 5}]
    for lain in ({}, {"items": isi, "order_discount_percent": 10}):   # hanya catatan, lalu seperti kiriman form
        r = await _ganti(d, p, notes=f"catatan {len(lain)}", **lain)
        kini = await db.purchase_orders.find_one({"id": p["id"]})
        assert r.status_code == 200 and (kini["order_discount_percent"], kini["items"][0]["discount_percent"], kini["grand_total"]) == (10, 5, 1_328_670), r.text


async def test_sakelar_diskon_menolak_diskon_baru_atau_yang_diperbesar(d, db, tanpa_diskon):
    p = await _po_belum_datang(d, diskon=5, diskon_pesanan=10)
    await tanpa_diskon()
    isi = {"product_id": d["pid"], "quantity": 100, "unit": "meter", "price": 14_000}
    for kirim, kata in (({"order_discount_percent": 12}, "Diskon pesanan dimatikan"), ({"items": [{**isi, "discount_percent": 8}]}, "paling besar 5%")):
        r = await _ganti(d, p, **kirim)
        assert r.status_code == 400 and kata in r.json()["detail"], r.text
    r = await _ganti(d, p, order_discount_percent=4, items=[{**isi, "discount_percent": 0}])   # dikecilkan boleh
    kini = await db.purchase_orders.find_one({"id": p["id"]})
    assert r.status_code == 200 and (kini["order_discount_percent"], kini["items"][0]["discount_percent"]) == (4, 0), r.text


async def test_perubahan_yang_ditolak_kembali_dengan_diskon_yang_disepakati(d, tanpa_diskon):
    from services.po_penolakan import _hitung
    p = await _po_belum_datang(d, diskon=5, diskon_pesanan=10)
    await tanpa_diskon()
    assert (await _hitung(p, p["items"]))["grand_total"] == 1_328_670


# ═══ 4. Retur lewat pemasok ══════════════════════════════════════════════════════════════════════════════════════════
async def _rma(d, p, *rolls):
    from services.purchase_return_service import ship_to_supplier
    r = await d["klien"].post("/api/purchase-returns", headers=d["a"], json={"po_id": p["id"], "warehouse_id": d["wid"], "submit_now": True, "reason": "cacat", "supplier_flow": True,
                              "items": [{"product_id": d["pid"], "quantity": 0, "unit": "meter", "roll_ids": [x["id"] for x in rolls], "condition": "damaged"}]})
    assert r.status_code == 200, r.text
    x = r.json()
    assert (await d["klien"].post(f"/api/purchase-returns/{x['id']}/approve", headers=d["b"], json={})).status_code == 200
    await ship_to_supplier(x["id"], "Uji")
    return x


@pytest.mark.parametrize("sebagian", [False, True])
async def test_pemasok_menerima_dibukukan_sebesar_yang_dilihat(d, db, sebagian):
    """Disetujui 310.800; fakturnya lalu sah dengan harga lain (321.900). "Pemasok menerima" ditolak 409, nilai barunya tampil, lalu ditekan lagi."""
    p = await po(d, qty=100, harga=14_000)
    a, b = await _roll(d, p, biaya=14_000.0, ongkos=0.0, panjang=10.0), await _roll(d, p, biaya=14_000.0, ongkos=0.0, panjang=10.0)
    x = await _rma(d, p, a, b)
    assert x["grand_total"] == 310_800
    r = await tagih(d, p, [{"product_id": d["pid"], "billed_qty": 100, "price": 14_500}])
    if r.json()["status"] == "pending_approval":
        r = await d["klien"].post(f"/api/vendor-bills/{r.json()['id']}/approve", headers=d["b"], json={})
    assert r.json()["status"] == "posted", r.text
    isi = {"outcome": "ap_credit", **({"rejected_rolls": [{"roll_id": b["id"], "reason": "tidak cacat"}]} if sebagian else {})}

    async def terima(**lain):
        return await d["klien"].post(f"/api/purchase-returns/{x['id']}/supplier-accept", headers=d["b"], json={**isi, **lain})
    r = await terima(nilai_dilihat=310_800)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "angka_berubah", r.text
    kini = await db.purchase_returns.find_one({"id": x["id"]})
    assert (kini["supplier_status"], kini["grand_total"], kini["debit_note_number"], len(kini["items"][0]["roll_ids"])) == ("shipped_supplier", 321_900, "", 2)
    assert not await db.journal_entries.find_one({"source_type": "purchase_return", "source_id": x["id"]})
    r = await terima(nilai_dilihat=321_900)
    assert r.status_code == 200 and r.json()["grand_total"] == (160_950 if sebagian else 321_900), r.text


async def test_pemasok_menerima_tanpa_perubahan_sekali_tekan(d):
    p = await po(d, qty=100, harga=14_000)
    x = await _rma(d, p, await _roll(d, p, biaya=14_000.0, ongkos=0.0, panjang=20.0))
    r = await d["klien"].post(f"/api/purchase-returns/{x['id']}/supplier-accept", headers=d["b"], json={"outcome": "ap_credit"})
    assert r.status_code == 200 and r.json()["grand_total"] == 310_800, r.text
