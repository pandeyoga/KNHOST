"""G5-B putaran perbaikan 2 — butir 2 (OS-1): `contra_bon_scan.deduction_over_source` mengenali sumber uang muka
kontrabon dari kas lebih bayar, Uang Muka Pemasok dibayar (`ump_…`), atau kasus uang muka (`fcs_…`) — tidak lagi "dokumen
potongan sudah tidak ada" untuk UMP/kasus. Sumber yang memang tidak ada tetap merah; potongan > sumber tetap merah.

Fixture: sama dengan `test_G5B_R2_1_pindai_kontrabon.py` (pemasok `sup_r21*`, rekening `rek_r21`, tagihan `vb_r22*`,
kontrabon buatan langsung ke basis data). Hitungan tangan: UMP 1.000.000 dipotong 600.000 → bersih; potongan tunggal
1.200.000 > 1.000.000 → "melebihi"; kasus 300.000 dipotong 300.000 → bersih.
"""
import pytest

from core_utils import now_iso

KSC = "ent_ksc"
JT = 1_000_000
REK = "rek_r21"


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin, db):
    from services import amendment_service as ams
    await ams.ensure_reasons()
    await db.bank_accounts.insert_one({"id": REK, "name": "Bank R21", "entity_id": KSC, "account_type": "bank",
                                       "cash_type": "kas_besar", "is_active": True, "opening_balance": 0})
    for sid in ("sup_r21", "sup_r21k"):
        await db.suppliers.insert_one({"id": sid, "code": sid.upper(), "name": f"Pemasok {sid}", "entity_id": KSC,
                                       "status": "active", "advance_balance": 0.0, "payment_term_code": "NET30"})
    r = await klien.post("/api/supplier-prepayments", headers=kepala_admin, json={
        "pihak_id": "sup_r21", "amount": JT, "alasan": "uji pemindai kontrabon"})
    uid = r.json()["id"]
    await klien.post(f"/api/supplier-prepayments/{uid}/submit", headers=kepala_admin)
    await klien.post(f"/api/supplier-prepayments/{uid}/approve", headers=kepala_admin)
    r = await klien.post(f"/api/supplier-prepayments/{uid}/pay", headers=kepala_admin,
                         json={"account_id": REK, "txn_date": now_iso()[:10]})
    assert r.status_code == 200, r.text
    return {"ump": uid}


async def _bill(db, bid, sup, total=700_000):
    await db.vendor_bills.insert_one({"id": bid, "bill_number": bid.upper(), "entity_id": KSC, "status": "posted",
                                      "supplier_id": sup, "supplier_name": f"Pemasok {sup}", "grand_total": total,
                                      "amount_paid": 0, "payments": [], "po_id": "", "bill_date": now_iso()[:10],
                                      "bill_type": "", "created_at": now_iso()})


async def _cb_potong(klien, h, db, bid, sup, ref, amount):
    await _bill(db, bid, sup)
    cb = (await klien.post("/api/contra-bons", headers=h, json={
        "supplier_id": sup, "entity_id": KSC, "bills": [{"bill_id": bid}]})).json()["id"]
    r = await klien.post(f"/api/contra-bons/{cb}/deductions", headers=h, json={
        "kind": "supplier_advance", "ref_id": ref, "amount": amount})
    assert r.status_code == 200, r.text
    return cb


async def test_G5B_R2_2_U1_ump_dan_kasus_dikenali(klien, kepala_admin, db, siap):
    from services import contra_bon_scan as scan
    await _cb_potong(klien, kepala_admin, db, "vb_r22_a", "sup_r21", siap["ump"], 600_000)
    assert [x for x in await scan.deduction_over_source() if x.get("ref_id") == siap["ump"]] == []
    from pembantu_lebih_bayar import lebih_bayar   # P1-F — uang muka hanya dari kelebihan bayar yang nyata
    await lebih_bayar(db, "sup_r21k", KSC, 300_000)
    r = await klien.post("/api/finance-cases", headers=kepala_admin, json={
        "case_type": "lebih_bayar_supplier", "amount": 300_000, "supplier_id": "sup_r21k", "entity_id": KSC,
        "source": {"kind": "manual", "label": "uji pemindai sumber"}})
    case = r.json()
    r = await klien.post(f"/api/finance-cases/{case['id']}/resolve", headers=kepala_admin, json={
        "action": "uang_muka_supplier", "reason_code": "supplier_advance", "supplier_id": "sup_r21k",
        "amount": 300_000})
    assert r.status_code == 200, r.text
    await _cb_potong(klien, kepala_admin, db, "vb_r22_k", "sup_r21k", case["id"], 300_000)
    assert [x for x in await scan.deduction_over_source() if x.get("ref_id") == case["id"]] == []


async def test_G5B_R2_2_U2_melebihi_sumber_dan_sumber_hilang_tetap_merah(db, siap):
    from services import contra_bon_scan as scan
    dasar = {"entity_id": KSC, "supplier_id": "sup_r21", "status": "submitted", "bills": [], "created_at": now_iso()}
    await db.contra_bons.insert_many([
        {**dasar, "id": "cb_r22_tunggal", "number": "KSC/CB-R22T", "deductions": [
            {"id": "d2", "kind": "supplier_advance", "ref_id": siap["ump"], "amount": 1_200_000}]},
        {**dasar, "id": "cb_r22_hilang", "number": "KSC/CB-R22H", "deductions": [
            {"id": "d5", "kind": "supplier_advance", "ref_id": "ump_tidak_ada", "amount": 1_000}]}])
    try:
        bad = {x["number"]: x for x in await scan.deduction_over_source()
               if x.get("number") in ("KSC/CB-R22T", "KSC/CB-R22H")}
        assert bad["KSC/CB-R22T"]["reason"] == "potongan melebihi nilai dokumen sumber", bad
        assert bad["KSC/CB-R22T"]["cap"] == JT
        assert bad["KSC/CB-R22H"]["reason"] == "dokumen potongan sudah tidak ada", bad
    finally:
        await db.contra_bons.delete_many({"id": {"$in": ["cb_r22_tunggal", "cb_r22_hilang"]}})
