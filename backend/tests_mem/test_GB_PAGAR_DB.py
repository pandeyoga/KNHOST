"""Penghapusan dokumen uang menyapu tautan baliknya: kwitansi yang gagal lahir tidak tertinggal di Relasi Dokumen pesanannya."""
import pytest
from pembantu_g7t3 import dunia_uang, ku  # noqa: F401

pytestmark = pytest.mark.anyio


async def _pesanan(db):
    cus, so = ku.uid("cus"), ku.uid("so")
    await db.customers.insert_one({"id": cus, "name": "Toko Hantu", "entity_id": ku.KSC, "status": "active", "deposit_balance": 0.0})
    await db.sales_orders.insert_one({"id": so, "number": so.upper(), "entity_id": ku.KSC, "customer_id": cus, "customer_name": "Toko Hantu", "grand_total": 600_000,
                                      "status": "confirmed", "payments": [], "paid_total": 0.0, "created_at": ku.kini()})
    return cus, so


async def _tautan_hantu(db, so):
    """Tautan pesanan ke kwitansi yang tidak ada lagi."""
    refs = [r for r in (await db.sales_orders.find_one({"id": so})).get("refs") or [] if r.get("doc_type") == "ar_receipt"]
    return [r for r in refs if not await db.ar_receipts.find_one({"id": r.get("doc_id") or r.get("id")}, {"_id": 1})], refs


@pytest.mark.parametrize("gagal", [True, False])
async def test_kwitansi_gagal_lahir_tidak_meninggalkan_tautan(klien, kepala_admin, db, dunia_uang, monkeypatch, gagal):  # noqa: F811
    """Kwitansinya sudah tertaut ke pesanannya saat kasnya gagal ditulis: kwitansinya dihapus, tautannya ikut hilang."""
    from fastapi import HTTPException

    from services import ar_receipt_service as ars
    cus, so = await _pesanan(db)

    async def macet(*_a, **_k):
        raise HTTPException(status_code=409, detail="kas gagal ditulis")
    if gagal:
        monkeypatch.setattr(ars, "_post_cash_in", macet)
    r = await klien.post("/api/ar-receipts", headers={**kepala_admin, "X-Entity-Id": ku.KSC}, json={
        "customer_id": cus, "entity_id": ku.KSC, "amount": 600_000, "method": "transfer", "account_id": dunia_uang["BANK"], "reference_no": ku.uid("R"),
        "allocations": [{"order_id": so, "amount": 600_000}]})
    hantu, semua = await _tautan_hantu(db, so)
    assert r.status_code == (409 if gagal else 200), r.text
    assert (len(semua), hantu) == ((0, []) if gagal else (1, [])), semua


@pytest.mark.parametrize("dibatalkan", [False, True])
async def test_setor_ppn_bukan_selisih_ppn_keluaran(db, dunia_uang, dibatalkan):  # noqa: F811
    """Menyetor PPN mengurangi hutang pajaknya, bukan PPN keluaran masa itu: pencocokannya tidak ikut berselisih, juga bila setorannya dibatalkan."""
    from services.book_date import tanggal_buku
    from services import tax_invoice_service as tis
    masa, kas = tanggal_buku()[:7], ku.uid("cash")
    awal = await tis.output_reconciliation(ku.KSC, masa)
    akun = awal["accounts"][0]
    await db.cash_transactions.insert_one({"id": kas, "entity_id": ku.KSC, "ref_type": "tax_remittance", "ref_id": ku.uid("trm"), "status": "void" if dibatalkan else "posted"})

    def jurnal(sumber, d, k):
        return {"id": ku.uid("je"), "number": ku.uid("JE"), "entity_id": ku.KSC, "status": "posted", "date": f"{masa}-01", "source_type": sumber, "source_id": kas,
                "lines": [{"account_code": akun, "debit": d, "credit": k}, {"account_code": "1-1100", "debit": k, "credit": d}]}
    await db.journal_entries.insert_one(jurnal("cash_transaction", 1_926_375.0, 0.0))
    if dibatalkan:
        await db.journal_entries.insert_one(jurnal("cash_transaction_void", 0.0, 1_926_375.0))
    r = await tis.output_reconciliation(ku.KSC, masa)
    assert (r["gl_ppn"], r["difference"], r["unexplained"], r["unexplained_journals"]) == (
        awal["gl_ppn"], awal["difference"], awal["unexplained"], awal["unexplained_journals"])
    # kas keluar lain yang menyentuh akun PPN keluaran tetap terlihat sebagai selisih
    await db.cash_transactions.update_one({"id": kas}, {"$set": {"ref_type": "manual"}})
    if not dibatalkan:
        assert (await tis.output_reconciliation(ku.KSC, masa))["unexplained"] == round(awal["unexplained"] - 1_926_375.0, 2)
