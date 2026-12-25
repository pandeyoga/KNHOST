"""G5-B putaran perbaikan 2 — butir 1 (NB-R5, Important): pemindai invarian kontrabon INV-CB-04
`contra_bon_scan.deduction_refs_reused` (dipakai gate `verify_data_integrity` L4-CB) mengikuti aturan uang muka per
NOMINAL (R1.5): nota debit tetap SEKALI per dokumen; uang muka (`supplier_advance`: kas lebih bayar, Uang Muka Pemasok
`ump_…`, kasus `fcs_…`) boleh dipotong di beberapa kontrabon selama Σ potongan kontrabon aktif + Σ pemakaian hidup bersumber
dokumen itu ≤ nilai sumbernya. Pelanggaran = Σ > sumber.

Fixture disisipkan langsung: pemasok `sup_r21*`, rekening `rek_r21`, tagihan terposting `vb_r21*`, dan (U2) kontrabon
buatan bermuatan potongan berlebih + nota debit `pr_r21` di dua kontrabon buatan (data rusak buatan, langsung ke basis
data). UMP, kasus, dan kontrabon sah lewat API.
Hitungan tangan: UMP 1.000.000; CB-1 600.000 + CB-2 400.000 = 1.000.000 → bersih. Kontrabon buatan +100.000 dan +1.200.000
→ Σ 2.300.000 > 1.000.000 → merah. Kasus uang muka 300.000 dipotong 300.000 → bersih.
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


async def test_G5B_R2_1_U1_ump_sah_di_dua_kontrabon_bersih(klien, kepala_admin, db, siap):
    from services import contra_bon_scan as scan
    await _cb_potong(klien, kepala_admin, db, "vb_r21_a", "sup_r21", siap["ump"], 600_000)
    await _cb_potong(klien, kepala_admin, db, "vb_r21_b", "sup_r21", siap["ump"], 400_000)
    assert [x for x in await scan.deduction_refs_reused() if x["ref_id"] == siap["ump"]] == []


async def test_G5B_R2_1_U2_pemakaian_lebih_tetap_merah_dan_nota_debit_sekali(db, siap):
    from services import contra_bon_scan as scan
    dasar = {"entity_id": KSC, "supplier_id": "sup_r21", "status": "submitted", "bills": [], "created_at": now_iso()}
    await db.contra_bons.insert_many([
        {**dasar, "id": "cb_r21_lebih", "number": "KSC/CB-R21L", "deductions": [
            {"id": "d1", "kind": "supplier_advance", "ref_id": siap["ump"], "amount": 100_000}]},
        {**dasar, "id": "cb_r21_tunggal", "number": "KSC/CB-R21T", "deductions": [
            {"id": "d2", "kind": "supplier_advance", "ref_id": siap["ump"], "amount": 1_200_000}]},
        {**dasar, "id": "cb_r21_nd1", "number": "KSC/CB-R21N1", "deductions": [
            {"id": "d3", "kind": "purchase_return", "ref_id": "pr_r21", "amount": 10_000}]},
        {**dasar, "id": "cb_r21_nd2", "number": "KSC/CB-R21N2", "deductions": [
            {"id": "d4", "kind": "purchase_return", "ref_id": "pr_r21", "amount": 10_000}]}])
    try:
        reuse = {x["ref_id"]: x for x in await scan.deduction_refs_reused()}
        assert siap["ump"] in reuse and "melebihi" in reuse[siap["ump"]]["reason"], reuse
        assert reuse[siap["ump"]]["total"] == 2_300_000 and reuse[siap["ump"]]["sumber"] == JT
        assert "pr_r21" in reuse and "KSC/CB-R21N1" in reuse["pr_r21"]["contra_bons"]
    finally:
        await db.contra_bons.delete_many({"id": {"$in": ["cb_r21_lebih", "cb_r21_tunggal", "cb_r21_nd1",
                                                         "cb_r21_nd2"]}})


async def test_G5B_R2_1_U3_pemakaian_bayar_tagihan_ikut_dijumlah(klien, kepala_admin, db, siap):
    """UMP sup_r21 sudah habis oleh CB-1 + CB-2; satu pemakaian hidup buatan 50.000 bersumber UMP itu → Σ 1.050.000 >
    1.000.000 → merah (pemakaian bayar tagihan/faktur makloon ikut dijumlah)."""
    from services import contra_bon_scan as scan
    await db.uang_muka_pemakaian.insert_one({"id": "ump_pakai_r21", "entity_id": KSC, "pihak_id": "sup_r21",
                                            "ledger": "usaha", "pintu": "bayar_tagihan", "nominal": 50_000,
                                            "status": "diterapkan",
                                            "sumber": [{"jenis": "ump", "id": siap["ump"], "nominal": 50_000}]})
    try:
        reuse = {x["ref_id"]: x for x in await scan.deduction_refs_reused()}
        assert siap["ump"] in reuse and reuse[siap["ump"]]["total"] == 1_050_000, reuse
    finally:
        await db.uang_muka_pemakaian.delete_one({"id": "ump_pakai_r21"})
    assert [x for x in await scan.deduction_refs_reused() if x["ref_id"] == siap["ump"]] == []


async def test_G5B_R2_1_U4_kasus_di_kontrabon_bersih(klien, kepala_admin, db, siap):
    from services import contra_bon_scan as scan
    from pembantu_lebih_bayar import lebih_bayar   # P1-F — uang muka hanya dari kelebihan bayar yang nyata
    await lebih_bayar(db, "sup_r21k", KSC, 300_000)
    r = await klien.post("/api/finance-cases", headers=kepala_admin, json={
        "case_type": "lebih_bayar_supplier", "amount": 300_000, "supplier_id": "sup_r21k", "entity_id": KSC,
        "source": {"kind": "manual", "label": "uji pemindai"}})
    case = r.json()
    r = await klien.post(f"/api/finance-cases/{case['id']}/resolve", headers=kepala_admin, json={
        "action": "uang_muka_supplier", "reason_code": "supplier_advance", "supplier_id": "sup_r21k",
        "amount": 300_000})
    assert r.status_code == 200, r.text
    await _cb_potong(klien, kepala_admin, db, "vb_r21_k", "sup_r21k", case["id"], 300_000)
    assert [x for x in await scan.deduction_refs_reused() if x["ref_id"] == case["id"]] == []
