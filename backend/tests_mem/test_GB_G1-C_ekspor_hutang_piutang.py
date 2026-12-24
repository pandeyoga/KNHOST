"""G1-C — angka hutang/piutang di unduhan = sisa resmi.

* Pesanan Pembelian: ditagih, dibayar, sisa hutang, dan status bayar dihitung dari TAGIHAN PO itu
  (`vendor_bill_service.bill_financials`, tagihan yang sudah diakui), bukan dari kolom pesanan yang tidak pernah diisi.
* Analitik Penjualan: pesanan batal/kedaluwarsa tidak punya sisa tagihan; pembayaran apa pun yang tercatat di pesanan
  mengurangi sisa (`credit_note_service.outstanding`).
"""
import pytest

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
T = "2026-12-20T03:00:00+00:00"


async def _baris(klien, h, dataset, kolom, awalan):
    r = await klien.post("/api/export-center/preview", headers=h, json={"dataset": dataset, "columns": kolom, "limit": 200})
    assert r.status_code == 200, r.text
    return {x[kolom[0]]: x for x in r.json()["rows"] if str(x.get(kolom[0]) or "").startswith(awalan)}


async def test_ekspor_po_sama_dengan_jumlah_tagihannya(klien, kepala_admin, db):
    po = {"entity_id": KSC, "status": "completed", "supplier_name": "Pemasok G1C", "created_at": T, "amount_paid": 0,
          "payment_status": "unpaid", "grand_total": 2000.0, "outstanding": 2000.0}
    await db.purchase_orders.insert_many([{**po, "id": f"g1c_po_{k}", "po_number": f"G1C/PO-{k}"}
                                          for k in ("tanpa", "sebagian", "lunas", "belum")])
    vb = {"entity_id": KSC, "created_at": T, "supplier_name": "Pemasok G1C"}
    await db.vendor_bills.insert_many([
        {**vb, "id": "g1c_vb1", "po_id": "g1c_po_sebagian", "status": "posted", "grand_total": 1000.0, "amount_paid": 400.0},
        {**vb, "id": "g1c_vb2", "po_id": "g1c_po_sebagian", "status": "paid", "grand_total": 300.0, "amount_paid": 300.0},
        {**vb, "id": "g1c_vb3", "po_id": "g1c_po_sebagian", "status": "cancelled", "grand_total": 9000.0, "amount_paid": 0.0},
        {**vb, "id": "g1c_vb4", "po_id": "g1c_po_sebagian", "status": "draft", "grand_total": 9000.0, "amount_paid": 0.0},
        {**vb, "id": "g1c_vb5", "po_id": "g1c_po_lunas", "status": "posted", "grand_total": 2000.0, "amount_paid": 1990.0,
         "ap_variance_closed": 10.0},
        {**vb, "id": "g1c_vb6", "po_id": "g1c_po_belum", "status": "posted", "total_amount": 500.0}])
    b = await _baris(klien, {**kepala_admin, "X-Entity-Id": KSC}, "purchase_orders",
                     ["po_number", "grand_total", "billed_total", "amount_paid", "outstanding", "payment_status"], "G1C/PO-")

    def angka(k):
        x = b[f"G1C/PO-{k}"]
        return x["billed_total"], x["amount_paid"], x["outstanding"]
    assert angka("tanpa") == (0, 0, 0)
    assert angka("sebagian") == (1300, 700, 600)
    assert angka("lunas") == (2000, 1990, 0)
    assert angka("belum") == (500, 0, 500)
    st = {k.rsplit("-", 1)[1]: str(v["payment_status"]).lower() for k, v in b.items()}
    assert st["tanpa"] in ("unbilled", "belum ditagih") and st["lunas"] in ("paid", "lunas")
    assert st["sebagian"] in ("partial", "dibayar sebagian") and st["belum"] in ("unpaid", "belum dibayar")
    # rumusnya = rumus resmi tagihan
    from services.vendor_bill_service import bill_financials
    sisa = 0.0
    async for v in db.vendor_bills.find({"po_id": "g1c_po_sebagian", "status": {"$in": ["posted", "paid"]}}):
        sisa += bill_financials(v)["outstanding"]
    assert b["G1C/PO-sebagian"]["outstanding"] == sisa
    # ringkasan hutang per PO memakai angka yang sama
    r = await klien.get("/api/purchase-orders/payables/summary", headers={**kepala_admin, "X-Entity-Id": KSC})
    assert r.status_code == 200, r.text
    j = r.json()
    baris = next(v for v in j.values() if isinstance(v, list) and v and "po_number" in v[0])
    assert {x["po_number"]: x["outstanding"] for x in baris if x["po_number"].startswith("G1C/PO-")} == {
        "G1C/PO-sebagian": 600, "G1C/PO-belum": 500}


async def test_sisa_tagihan_penjualan_sama_dengan_sisa_resmi(db):
    """Tahap `_sisa_tagihan_stage` dijalankan sendiri: `$lookup` ber-`let` dataset ini tidak didukung DB tiruan."""
    so = {"entity_id": KSC, "customer_id": "g1c_cus_x", "customer_name": "Toko X", "created_at": T, "items": [],
          "order_type": "regular", "payment_term_code": "net_30"}
    dok = [
        {**so, "id": "g1c_s_batal", "number": "G1C/S-batal", "status": "cancelled", "grand_total": 1000.0},
        {**so, "id": "g1c_s_hidup", "number": "G1C/S-hidup", "status": "approved", "grand_total": 1000.0,
         "payments": [{"amount": 250.0, "method": "transfer"}]},
        {**so, "id": "g1c_s_nota", "number": "G1C/S-nota", "status": "delivered", "grand_total": 1000.0,
         "extra_billing_lines": [{"gross": 100.0}], "payments": [{"amount": 1100.0, "method": "transfer"}]}]
    await db.sales_orders.insert_many([dict(d) for d in dok])
    from services.export_registry_more import FIN_STAGES, _sisa_tagihan_stage
    assert _sisa_tagihan_stage() in FIN_STAGES
    b = {x["number"]: x async for x in db.sales_orders.aggregate([
        {"$match": {"id": {"$in": [d["id"] for d in dok]}}}, _sisa_tagihan_stage()])}
    assert {k.rsplit("-", 1)[1]: v["open_amount"] for k, v in b.items()} == {"batal": 0, "hidup": 750, "nota": 0}
    from services.credit_note_service import outstanding
    assert b["G1C/S-hidup"]["open_amount"] == outstanding(dok[1])
