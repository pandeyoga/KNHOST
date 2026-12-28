"""PP-12 — tagihan dari PO: yang disepakati di PO ikut, barang yang belum datang tidak menjadi hutang, dan selisihnya dilihat orang.

PG-517 (diskon, harga termasuk PPN), 533 (belum diterima), 534 (termin PO), 1117 (satu faktur beberapa PO), 1119 (NPWP terbaru), 1120 (beda kecil dan
besar), 1131 (PT = PT PO-nya), 1133 (kiriman ditolak tanpa sisa), 1352 (dua harga satu barang), 1109 (selisih di semua pintu keputusan), 528/C12."""
import pytest

from pembantu import tutup_periode, buka_periode
from pembantu_pp12 import GRIR, KANDA, KSC, cocokkan, dokumen, dunia, hari, hutang, po, spk, uid
from services import config_resolver as resolver

pytestmark = pytest.mark.anyio


@pytest.fixture(scope="module")
async def d(klien, db, akun, sesi, kepala_admin):
    return await dunia(klien, db, akun, sesi, kepala_admin)


async def tagih(d, p, baris=None, **isi):
    p = p if isinstance(p, list) else [p]
    baris = baris or [{"product_id": d["pid"], "po_id": x["id"], "billed_qty": x["items"][0]["quantity"]} for x in p]
    return await d["klien"].post("/api/vendor-bills", headers=isi.pop("h", d["a"]), json={
        "po_id": p[0]["id"], "supplier_invoice_no": uid("INV"), "bill_date": hari(-1), "submit_now": True, "items": baris, **isi})


async def sisa_grir(po_id):
    from services.vendor_bill_service import grir_by_po
    return (await grir_by_po(KSC, po_id)).get(po_id, {}).get("balance", 0.0)


# ── yang disepakati di PO ikut (PG-517, PG-534, PG-1119) ─────────────────────────────────────────────────────────────
@pytest.mark.parametrize("nama,isi_po,total,ppn", [
    ("diskon barang", {"diskon": 10}, 9_990_000, 990_000),
    ("diskon pesanan", {"diskon_pesanan": 10}, 9_990_000, 990_000),
    ("keduanya", {"diskon": 10, "diskon_pesanan": 5}, 9_490_500, 940_500),
    ("harga termasuk PPN", {"termasuk_ppn": True}, 10_000_000, 990_990.99),
    ("tanpa PPN", {"tax_mode": "non_ppn"}, 10_000_000, 0),
])
async def test_tagihan_tanpa_mengubah_apa_pun_sama_dengan_po(d, db, nama, isi_po, total, ppn):
    p = await po(d, **isi_po)
    assert p["grand_total"] == total   # persiapan: PO-nya sendiri
    r = await tagih(d, p)
    assert r.status_code == 200 and r.json()["status"] == "posted", r.text
    b = r.json()
    assert (b["grand_total"], b["ppn_amount"], b["match_status"], b["match_exceptions"]) == (total, ppn, "matched", [])
    h = await hutang(db, b["id"])
    assert (h["hutang"], h["ppn"], round(h["lawan"], 2)) == (total, ppn, round(total - ppn, 2))
    assert abs(await sisa_grir(p["id"])) <= 0.01   # Barang Belum Ditagih PO itu habis (harga pokok roll dibulatkan 4 desimal)


async def test_po_lama_harga_termasuk_ppn_tidak_dituduh_berselisih(d, db):
    """Barang PO lama ini diterima dengan nilai termasuk PPN. Fakturnya cocok (dulu "harga menyimpang -9,91%"), dan Barang Belum Ditagih
    dihapus sebesar saat diterima, beserta PPN-nya; PPN itu bukan selisih harga."""
    p = await po(d, termasuk_ppn=True, nilai_tanpa_ppn=False)
    r = await tagih(d, p)
    assert r.status_code == 200 and (r.json()["status"], r.json()["grand_total"], r.json()["match_exceptions"]) == ("posted", 10_000_000, []), r.text
    assert (r.json()["grir_amount"], r.json()["ppn_di_barang"], r.json()["price_variance_amount"]) == (10_000_000, 990_990.99, 0)
    assert await sisa_grir(p["id"]) == 0   # dulu tersisa sebesar PPN-nya


async def test_diskon_yang_tidak_diberikan_pemasok_terlihat_sebagai_selisih(d):
    p = await po(d, diskon=10)
    r = await tagih(d, p, [{"product_id": d["pid"], "billed_qty": 1000, "discount_percent": 0}])
    assert r.status_code == 200 and r.json()["status"] == "pending_approval", r.text
    assert "Harga bersih Rp 10.000 menyimpang +11,11% dari harga PO Rp 9.000" in r.json()["selisih_teks"]


async def test_sakelar_diskon_pembelian_tidak_menghapus_diskon_yang_sudah_disepakati(d):
    p = await po(d, diskon=10)
    await resolver.set_value("purchasing.allow_item_discount", False, scope_type="entity", scope_id=KSC, reason="uji PP-12", actor="uji")
    try:
        r = await tagih(d, p)
        assert r.status_code == 200 and r.json()["grand_total"] == 9_990_000, r.text
    finally:
        await resolver.clear_layer("purchasing.allow_item_discount", scope_type="entity", scope_id=KSC, actor="uji", reason="pulihkan uji PP-12")


async def test_termin_po_dan_npwp_terbaru(d, db):
    p = await po(d, payment_term_code="KHUSUS60", payment_term={"code": "KHUSUS60", "net_days": 60}, supplier_npwp="")
    r = await tagih(d, p)
    assert r.status_code == 200, r.text
    assert r.json()["due_date"] == hari(59) and r.json()["supplier_npwp"] == "01.234.567.8-999.000"


# ── barang yang belum datang (PG-533) ────────────────────────────────────────────────────────────────────────────────
async def test_barang_belum_diterima_tidak_menjadi_hutang(d, db):
    p, no = await po(d, diterima=0), uid("INV")
    for mode in ("received", "ordered"):   # pilihan lama "jumlah dipesan" tidak berlaku lagi
        r = await tagih(d, p, supplier_invoice_no=no, match_mode=mode)
        assert r.status_code == 400 and "belum diterima gudang" in r.json()["detail"] and "Uang Muka Pemasok" in r.json()["detail"], r.text
    assert not await db.vendor_bills.count_documents({"po_id": p["id"]})
    r = await tagih(d, p, supplier_invoice_no=no, submit_now=False)   # boleh dicatat lebih dulu sebagai draf
    assert r.status_code == 200 and (r.json()["status"], r.json()["match_status"]) == ("draft", "blocked"), r.text
    bid = r.json()["id"]
    r = await d["klien"].post(f"/api/vendor-bills/{bid}/submit", headers=d["a"], json={})
    assert r.status_code == 400 and "sesudah barangnya diterima" in r.json()["detail"], r.text
    assert (await d["klien"].post(f"/api/vendor-bills/{bid}/pay", headers=d["a"], json={"amount": 1, "bank_account_id": "x"})).status_code >= 400
    await db.purchase_orders.update_one({"id": p["id"]}, {"$set": {"items.0.received_qty": 1000}})   # barangnya datang
    r = await d["klien"].post(f"/api/vendor-bills/{bid}/submit", headers=d["a"], json={})
    assert r.status_code == 200 and r.json()["status"] == "posted", r.text


async def test_sebagian_diterima_ditagih_sebagian(d):
    p = await po(d, diterima=400)
    r = await tagih(d, p, [{"product_id": d["pid"], "billed_qty": 500}])
    assert r.status_code == 400 and "lebih tagih" in r.json()["detail"], r.text
    r = await tagih(d, p, [{"product_id": d["pid"], "billed_qty": 400}])
    assert r.status_code == 200 and r.json()["status"] == "posted", r.text


# ── beda kecil, beda besar: barang dan jasa sama (PG-1120) ───────────────────────────────────────────────────────────
@pytest.mark.parametrize("faktur,keadaan", [
    (10_000_001, "posted"),            # Rp 1
    (10_040_000, "posted"),            # receh: Rp 40.000 ≤ Rp 50.000
    (10_400_000, "posted"),            # 4 % ≤ 5 % dan Rp 400.000 ≤ Rp 1.000.000
    (9_600_000, "posted"),             # lebih murah, di dalam batas
    (10_600_000, "pending_approval"),  # 6 % > 5 %
    (9_300_000, "pending_approval"),
])
async def test_beda_diperlakukan_sama_untuk_barang_dan_jasa(d, db, faktur, keadaan):
    await resolver.set_value("makloon.toleransi_selisih_faktur_pct", 5, scope_type="entity", scope_id=KSC, reason="uji PP-12", actor="uji")
    try:
        p = await po(d, qty=1, harga=10_000_000)
        r = await tagih(d, p, [{"product_id": d["pid"], "billed_qty": 1, "price": faktur}], tax_mode="non_ppn")
        assert r.status_code == 200 and r.json()["status"] == keadaan, r.text
        mko, bill = await spk(d, 10_000_000)
        r2, _ = await cocokkan(d, {"nomor": uid("J"), "tanggal": hari(), "dpp": faktur, "ppn": 0, "alasan": "uji selisih"}, mko, bill)
        assert r2.status_code == 200, r2.text
        assert r2.json()["status"] == {"posted": "posted", "pending_approval": "menunggu_persetujuan"}[keadaan]
        if keadaan == "posted":   # hutangnya sebesar fakturnya, di kedua cara
            assert (await hutang(db, r.json()["id"]))["hutang"] == (await hutang(db, bill))["hutang"] == faktur
    finally:
        await resolver.clear_layer("makloon.toleransi_selisih_faktur_pct", scope_type="entity", scope_id=KSC, actor="uji", reason="pulihkan uji PP-12")


async def test_persennya_kecil_tetapi_rupiahnya_besar_menunggu(d, db):
    """Cerita audit: PO 6.000 yard Rp 27.500, faktur Rp 28.500 (3,6 %) = Rp 6.000.000 dulu disahkan pembuatnya sendiri."""
    p = await po(d, qty=6000, harga=27_500)
    r = await tagih(d, p, [{"product_id": d["pid"], "billed_qty": 6000, "price": 28_500}])
    assert r.status_code == 200 and r.json()["status"] == "pending_approval", r.text
    assert "Selisih harga seluruh tagihan Rp 6.000.000, di atas batas Rp 1.000.000" in r.json()["selisih_teks"]
    baris = await d["klien"].get("/api/approvals/queue-board/vendor_bill", headers=d["b"], params={"limit": 200})   # PG-1109
    x = next(q for q in baris.json()["rows"] if q["id"] == r.json()["id"])
    assert "Rp 6.000.000" in x["peringatan"] and x["note"].startswith(x["peringatan"])
    assert not await db.journal_entries.count_documents({"source_id": r.json()["id"]})
    r = await d["klien"].post(f"/api/vendor-bills/{r.json()['id']}/approve", headers=d["b"], json={})
    assert r.status_code == 200 and r.json()["status"] == "posted", r.text


async def test_selisih_dipecah_ke_banyak_baris_tetap_terlihat(d):
    """40 baris @ Rp 45.000 (masing-masing di bawah "receh") = Rp 1.800.000: dijumlah per tagihan."""
    baris = [{**(await po(d, qty=1, harga=1_000_000))["items"][0], "line_id": f"L{i}", "quantity": 1, "received_qty": 1} for i in range(1, 3)]
    p = await po(d, qty=1, harga=1_000_000)
    from db import db
    items = [{**baris[0], "line_id": f"L{i}"} for i in range(1, 41)]
    await db.purchase_orders.update_one({"id": p["id"]}, {"$set": {"items": items}})
    r = await tagih(d, p, [{"product_id": d["pid"], "po_line_id": f"L{i}", "billed_qty": 1, "price": 1_045_000} for i in range(1, 41)])
    assert r.status_code == 200 and r.json()["status"] == "pending_approval" and "Rp 1.800.000" in r.json()["selisih_teks"], r.text


async def test_cocok_disahkan_satu_orang_berapa_pun_nilainya(d):
    r = await tagih(d, await po(d, qty=100_000, harga=50_000))   # C12 — Rp 5,55 miliar
    assert r.status_code == 200 and (r.json()["status"], r.json()["grand_total"]) == ("posted", 5_550_000_000), r.text


# ── satu faktur beberapa PO, satu barang dua harga (PG-1117, PG-1352) ────────────────────────────────────────────────
async def test_satu_faktur_untuk_dua_po(d, db):
    p1, p2 = await po(d, diskon_pesanan=10), await po(d, qty=500, diterima=500)
    r = await tagih(d, [p1, p2])
    assert r.status_code == 200 and r.json()["status"] == "posted", r.text
    b = r.json()
    assert b["po_ids"] == [p1["id"], p2["id"]] and p2["po_number"] in b["po_number"]
    assert b["grand_total"] == 15_540_000   # (9.000.000 + 5.000.000) × 1,11
    assert (abs(await sisa_grir(p1["id"])), abs(await sisa_grir(p2["id"]))) == (0, 0)   # tiap PO habis sendiri-sendiri
    je = await db.journal_entries.find_one({"source_id": b["id"], "source_type": "vendor_bill"})
    assert {ln.get("po_id"): ln["debit"] for ln in je["lines"] if ln["account_code"] == GRIR} == {p1["id"]: 9_000_000, p2["id"]: 5_000_000}
    for p, nilai in ((p1, 9_990_000), (p2, 5_550_000)):
        q = await db.purchase_orders.find_one({"id": p["id"]}, {"_id": 0})
        assert (q["billed_total"], q["bill_count"]) == (nilai, 1)
        ctx = (await d["klien"].get(f"/api/purchase-orders/{p['id']}/billing-context", headers=d["a"])).json()
        assert ctx["items"][0]["billable_received"] == 0
        r2 = await tagih(d, p, [{"product_id": d["pid"], "billed_qty": 10}])   # sisanya nol, dari PO mana pun
        assert r2.status_code == 400, r2.text
    r = await d["klien"].post(f"/api/vendor-bills/{b['id']}/cancel", headers=d["a"], json={"notes": "uji batal"})
    assert r.status_code == 200, r.text
    for p, q in ((p1, 9_000_000), (p2, 5_000_000)):
        assert await sisa_grir(p["id"]) == q
        assert (await db.purchase_orders.find_one({"id": p["id"]}))["billed_total"] == 0


async def test_dua_po_yang_tidak_boleh_digabung(d, db):
    sup2 = uid("sup")
    await db.suppliers.insert_one({**(await db.suppliers.find_one({"id": d["sup"]}, {"_id": 0})), "id": sup2, "name": "Pemasok lain"})
    p = await po(d)
    for lain, kata in ((await po(d, supplier=sup2), "satu pemasok"), (await po(d, termasuk_ppn=True), "termasuk PPN"),
                       (await po(d, tax_mode="non_ppn"), "ber-PPN")):
        r = await tagih(d, [p, lain])
        assert r.status_code == 400 and kata in r.json()["detail"], r.text


async def test_satu_barang_dua_harga(d, db):
    """10 dari 80 roll mendapat potongan: dua baris dari baris PO yang sama, sisa PO tetap dihitung sekali."""
    p = await po(d, qty=800, harga=10_000)
    r = await tagih(d, p, [{"product_id": d["pid"], "billed_qty": 700}, {"product_id": d["pid"], "billed_qty": 100, "price": 9_700}])
    assert r.status_code == 200 and (r.json()["status"], r.json()["net_subtotal"]) == ("posted", 7_970_000), r.text
    p = await po(d, qty=800)
    r = await tagih(d, p, [{"product_id": d["pid"], "billed_qty": 700}, {"product_id": d["pid"], "billed_qty": 200, "price": 9_700}])
    assert r.status_code == 400 and "lebih tagih" in r.json()["detail"], r.text


async def test_satuan_faktur_beda_dari_po(d, db):
    """PO 1.000 yard Rp 9.144; faktur menulis 914,4 meter Rp 10.000: nilainya menurut faktur, jumlahnya cocok."""
    p = await po(d, qty=1000, harga=9_144, unit="yard")
    r = await tagih(d, p, [{"product_id": d["pid"], "billed_qty": 914.4, "unit": "meter", "price": 10_000}])
    assert r.status_code == 200 and r.json()["status"] == "posted", r.text
    it = r.json()["items"][0]
    assert (it["unit"], it["quantity"], it["po_unit"], it["billed_qty"], it["subtotal"]) == ("meter", 914.4, "yard", 1000, 9_144_000)
    r = await tagih(d, p, [{"product_id": d["pid"], "billed_qty": 1, "unit": "karung"}])
    assert r.status_code == 400 and "tidak bisa diubah" in r.json()["detail"], r.text


# ── PT, bulan ditutup, yang ditolak tidak meninggalkan apa pun (PG-1131, PG-1133) ────────────────────────────────────
async def test_pt_tagihan_mengikuti_po(d, db):
    r = await tagih(d, await po(d), entity_id=KANDA)
    assert r.status_code == 400 and "mengikuti PO" in r.json()["detail"], r.text
    p = await po(d, ent=KANDA)
    r = await tagih(d, p)
    assert r.status_code in (403, 404), r.text
    assert not await db.vendor_bills.count_documents({"po_id": p["id"]})


async def test_ditolak_karena_bulan_ditutup_lalu_dikirim_ulang(d, db):
    p, no = await po(d), uid("INV")
    c = await tutup_periode(KSC, hari()[:7])
    try:
        r = await tagih(d, p, supplier_invoice_no=no)
        assert r.status_code == 409 and "sudah ditutup" in str(r.json()["detail"]), r.text
        assert not await db.vendor_bills.count_documents({"supplier_invoice_no": no})
    finally:
        await buka_periode(c["id"])
    r = await tagih(d, p, supplier_invoice_no=no)
    assert r.status_code == 200 and r.json()["status"] == "posted", r.text


# ── tagihan lama ─────────────────────────────────────────────────────────────────────────────────────────────────────
async def test_draf_lama_dicocokkan_dengan_aturan_baru_saat_dikirim(d, db):
    """Draf dari sebelum aturan ini (diskon PO hilang, dicocokkan ke jumlah dipesan) tidak lolos diam-diam."""
    p = await po(d, diskon=10)
    lama = {"id": uid("vb"), "bill_number": uid("VB"), "po_id": p["id"], "po_number": p["po_number"], "supplier_id": d["sup"], "supplier_name": "x",
            "entity_id": KSC, "status": "draft", "match_mode": "ordered", "bill_date": hari(-1), "supplier_invoice_no": uid("L"), "grand_total": 11_100_000,
            "total_amount": 10_000_000, "net_subtotal": 10_000_000, "dpp": 9_166_666.67, "ppn_amount": 1_100_000, "ppn_mode": "excluded", "amount_paid": 0,
            "items": [{"product_id": d["pid"], "quantity": 1000, "billed_qty": 1000, "price": 10_000, "subtotal": 10_000_000, "line_total": 10_000_000,
                       "po_line_id": "L1"}], "timeline": []}
    await db.vendor_bills.insert_one(dict(lama))
    r = await d["klien"].post(f"/api/vendor-bills/{lama['id']}/submit", headers=d["a"], json={})
    assert r.status_code == 200 and r.json()["status"] == "pending_approval" and "+11,11%" in r.json()["selisih_teks"], r.text


async def test_tagihan_lama_yang_sudah_terposting_tidak_berubah(d, db):
    """Tagihan lama yang salah pun dibiarkan: hanya dibaca. Uangnya, statusnya, dan jurnalnya sama sesudah semua pembaca dan tagihan baru lewat."""
    p = await po(d, qty=2000, diterima=2000)
    lama = {"id": uid("vb"), "bill_number": uid("VB"), "po_id": p["id"], "po_number": p["po_number"], "supplier_id": d["sup"], "supplier_name": "x",
            "entity_id": KSC, "status": "posted", "match_mode": "ordered", "match_status": "matched", "bill_date": "2020-01-01", "due_date": "",
            "supplier_invoice_no": uid("L"), "grand_total": 11_100_000, "total_amount": 10_000_000, "ppn_amount": 1_100_000, "amount_paid": 0,
            "gl_status": "posted", "items": [{"product_id": d["pid"], "quantity": 1000, "billed_qty": 1000, "price": 10_000, "subtotal": 10_000_000}]}
    await db.vendor_bills.insert_one(dict(lama))
    r = await tagih(d, p, [{"product_id": d["pid"], "billed_qty": 1000}])
    assert r.status_code == 200 and r.json()["status"] == "posted", r.text
    assert (await tagih(d, p, [{"product_id": d["pid"], "billed_qty": 100}])).status_code == 400   # yang lama ikut mengurangi sisa
    for rute in (f"/api/vendor-bills/{lama['id']}", "/api/vendor-bills", "/api/vendor-bills/payables/summary", "/api/vendor-bills/payables/by-supplier"):
        assert (await d["klien"].get(rute, headers=d["a"])).status_code == 200, rute
    assert await dokumen(db, lama["id"]) == lama and not await db.journal_entries.count_documents({"source_id": lama["id"]})


async def test_kontrabon_memakai_pencocokan_yang_sama(d, db):
    """PG-533 — faktur dua baris barang yang sama dulu dibandingkan dengan baris terakhir PO-nya saja."""
    from services import contra_bon_service as cbs
    p = await po(d, qty=100)
    await db.purchase_orders.update_one({"id": p["id"]}, {"$set": {"items": [p["items"][0], {**p["items"][0], "line_id": "L2", "quantity": 5, "received_qty": 5}]}})
    r = await tagih(d, p, [{"product_id": d["pid"], "po_line_id": "L1", "billed_qty": 100}])
    assert r.status_code == 200, r.text
    m = await cbs._bill_match(await dokumen(db, r.json()["id"]), await cbs.policy(KSC))
    assert m["status"] == "matched" and m["exceptions"] == []
