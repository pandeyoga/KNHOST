"""G4-C putaran perbaikan 2 — murah: butir panel Referensi (`doc_refs_service.refs_of`) yang menunjuk tagihan/kontrabon
membawa `ap_ledger` target, supaya samaran nominal & tombol buka per JENIS hutang (Hutang Biaya → `expense_bill.view`).
Dulu butir tanpa `ap_ledger` → selalu dinilai dengan izin `vendor_bill.view` (pemegang lihat tagihan pemasok saja bisa
membuka tagihan biaya; pemegang lihat tagihan biaya saja tersamar)."""
from core_utils import now_iso

KSC = "ent_ksc"


async def _siapkan(db):
    if await db.vendor_bills.find_one({"id": "vb_r2_refs_u"}):
        return
    await db.vendor_bills.insert_one({"id": "vb_r2_refs_b", "bill_number": "VB-R2-REFS-B", "entity_id": KSC,
                                      "status": "posted", "bill_type": "expense", "ap_ledger": "biaya",
                                      "supplier_id": "sup_x", "grand_total": 550000, "created_at": now_iso()})
    await db.vendor_bills.insert_one({"id": "vb_r2_refs_u", "bill_number": "VB-R2-REFS-U", "entity_id": KSC,
                                      "status": "posted", "supplier_id": "sup_y", "grand_total": 300000,
                                      "created_at": now_iso(),
                                      "refs": [{"doc_type": "vendor_bill", "doc_id": "vb_r2_refs_b", "rel": "related"}]})


async def _butir(perms):
    from services import doc_refs_service as refs
    res = await refs.refs_of("vendor_bill", "vb_r2_refs_u", viewer_perms=perms)
    return next(r for r in res["refs"] if r["doc_id"] == "vb_r2_refs_b")


async def test_G4C_R2_butir_rujukan_tagihan_biaya_per_jenis(db):
    await _siapkan(db)
    b = await _butir({"vendor_bill": ["view"]})
    assert b["ap_ledger"] == "biaya" and b.get("amount_hidden") is True and b.get("can_open") is False, b
    b = await _butir({"expense_bill": ["view"]})
    assert b["ap_ledger"] == "biaya" and not b.get("amount_hidden"), b
    b = await _butir(None)   # pemanggil sistem: tanpa penyaringan
    assert not b.get("amount_hidden"), b
