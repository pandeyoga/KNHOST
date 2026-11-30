"""G4-C putaran perbaikan 1 — M7-1 (murah): izin PINTU kartu asisten bayar (orang kedua) per JENIS hutang (M25 a).

Kartu `vendor_bill_pay` atas tagihan biaya → orang kedua wajib memegang `expense_bill.pay` (bukan `vendor_bill.pay`);
`contra_bon_pay` atas kontrabon berjenis biaya → `contra_bon.pay` + `expense_bill.pay`. Kartu lain tidak berubah.
"""
KSC = "ent_ksc"


async def test_G4C_R1_M7_pintu_kartu_per_jenis(db):
    from services import ai_cards as ac
    await db.vendor_bills.insert_many([
        {"id": "vb_m7_biaya", "bill_type": "expense", "ap_ledger": "biaya", "entity_id": KSC},
        {"id": "vb_m7_usaha", "entity_id": KSC}])
    await db.contra_bons.insert_many([{"id": "cb_m7_biaya", "ap_ledger": "biaya", "entity_id": KSC},
                                      {"id": "cb_m7_usaha", "entity_id": KSC}])
    bayar = ac.REGISTRY["vendor_bill_pay"]
    assert await ac.pintu_kartu(bayar, {"args": {"bill_id": "vb_m7_biaya"}}) == [("expense_bill", "pay")]
    assert await ac.pintu_kartu(bayar, {"args": {"bill_id": "vb_m7_usaha"}}) == [("vendor_bill", "pay")]
    kb = ac.REGISTRY["contra_bon_pay"]
    assert await ac.pintu_kartu(kb, {"args": {"cb_id": "cb_m7_biaya"}}) == [("contra_bon", "pay"), ("expense_bill", "pay")]
    assert await ac.pintu_kartu(kb, {"args": {"cb_id": "cb_m7_usaha"}}) == [("contra_bon", "pay")]
    assert await ac.pintu_kartu(ac.REGISTRY["cash_manual"], {"args": {}}) == [("cash", "create")]
