"""G5-B putaran perbaikan 1 — butir 5 (tinjauan T6 I6-2): sisa Uang Muka Pemasok sesudah kontrabon pertama bisa dipakai
kontrabon berikutnya — penjaga uang muka per NOMINAL (sisa sumber dari `uang_muka_tersedia` + kunci kolam), bukan "satu
dokumen sekali". Nota debit tetap sekali per dokumen; satu sumber tetap tidak boleh dua kali di kontrabon yang sama.

Fixture disisipkan langsung: pemasok `sup_r15`, rekening `rek_r15`, tagihan terposting `vb_r15_*`. UMP & kontrabon lewat API.
Hitungan tangan: UMP 1.000.000; CB-1 memotong 600.000 → tersedia 400.000; CB-2 ditawari 400.000 dan memotong 400.000;
potongan 1 lagi di CB-3 → ditolak (sisa 0).
"""
import pytest

from core_utils import now_iso

KSC = "ent_ksc"
JT = 1_000_000


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin, db):
    from services import amendment_service as ams
    await ams.ensure_reasons()
    await db.bank_accounts.insert_one({"id": "rek_r15", "name": "Bank R15", "entity_id": KSC, "account_type": "bank",
                                       "cash_type": "kas_besar", "is_active": True, "opening_balance": 0})
    await db.suppliers.insert_one({"id": "sup_r15", "code": "SUP-R15", "name": "Pemasok R15", "entity_id": KSC,
                                   "status": "active", "payment_term_code": "NET30"})
    r = await klien.post("/api/supplier-prepayments", headers=kepala_admin, json={
        "pihak_id": "sup_r15", "amount": JT, "alasan": "uji kontrabon kedua"})
    uid = r.json()["id"]
    await klien.post(f"/api/supplier-prepayments/{uid}/submit", headers=kepala_admin)
    await klien.post(f"/api/supplier-prepayments/{uid}/approve", headers=kepala_admin)
    r = await klien.post(f"/api/supplier-prepayments/{uid}/pay", headers=kepala_admin,
                         json={"account_id": "rek_r15", "txn_date": now_iso()[:10]})
    assert r.status_code == 200, r.text
    for bid in ("vb_r15_a", "vb_r15_b", "vb_r15_c"):
        await db.vendor_bills.insert_one({"id": bid, "bill_number": bid.upper(), "entity_id": KSC, "status": "posted",
                                          "supplier_id": "sup_r15", "supplier_name": "Pemasok R15",
                                          "grand_total": 700_000, "amount_paid": 0, "payments": [], "po_id": "",
                                          "bill_date": now_iso()[:10], "bill_type": "", "created_at": now_iso()})
    return {"ump": uid}


async def _cb(klien, h, bid):
    r = await klien.post("/api/contra-bons", headers=h, json={"supplier_id": "sup_r15", "entity_id": KSC,
                                                              "bills": [{"bill_id": bid}]})
    assert r.status_code == 200, r.text
    return r.json()["id"]


async def _potong(klien, h, cb, ref, amount):
    return await klien.post(f"/api/contra-bons/{cb}/deductions", headers=h, json={
        "kind": "supplier_advance", "ref_id": ref, "amount": amount})


async def test_G5B_R1_5_U1_sisa_ump_dipakai_kontrabon_kedua(klien, kepala_admin, db, siap):
    cb1 = await _cb(klien, kepala_admin, "vb_r15_a")
    r = await _potong(klien, kepala_admin, cb1, siap["ump"], 600_000)
    assert r.status_code == 200, r.text
    r = await _potong(klien, kepala_admin, cb1, siap["ump"], 100_000)   # sumber sama di kontrabon yang sama → tolak
    assert r.status_code == 400 and "kontrabon ini" in r.text, r.text
    cb2 = await _cb(klien, kepala_admin, "vb_r15_b")
    r = await klien.get("/api/contra-bons/prepare", headers=kepala_admin,
                        params={"supplier_id": "sup_r15", "entity_id": KSC})
    assert [(a["ref_id"], a["amount"]) for a in r.json()["credits"]["supplier_advances"]] == [(siap["ump"], 400_000)]
    r = await _potong(klien, kepala_admin, cb2, siap["ump"], 400_000)
    assert r.status_code == 200, r.text
    cb3 = await _cb(klien, kepala_admin, "vb_r15_c")
    r = await _potong(klien, kepala_admin, cb3, siap["ump"], 1)
    assert r.status_code == 400, r.text
    from services import supplier_advance_service as sas
    assert (await sas.uang_muka_tersedia(KSC, "sup_r15", "usaha"))["tersedia"] == 0


async def test_G5B_R1_5_U2_ump_habis_dipotong_tagihan_tidak_ditawarkan(klien, kepala_admin, db, siap):
    """Minor M6-1 (probe P6, sudah hijau — dikunci jadi uji): UMP yang dipotong saat bayar tagihan hanya ditawarkan
    sisanya di kontrabon; habis → tidak ditawarkan. UMP 500.000; tagihan 300.000 dibayar kas 0 → sisa 200.000."""
    await db.suppliers.insert_one({"id": "sup_r15b", "code": "SUP-R15B", "name": "Pemasok R15B", "entity_id": KSC,
                                   "status": "active", "payment_term_code": "NET30"})
    r = await klien.post("/api/supplier-prepayments", headers=kepala_admin, json={
        "pihak_id": "sup_r15b", "amount": 500_000, "alasan": "uji tawaran kontrabon"})
    uid = r.json()["id"]
    await klien.post(f"/api/supplier-prepayments/{uid}/submit", headers=kepala_admin)
    await klien.post(f"/api/supplier-prepayments/{uid}/approve", headers=kepala_admin)
    await klien.post(f"/api/supplier-prepayments/{uid}/pay", headers=kepala_admin,
                     json={"account_id": "rek_r15", "txn_date": now_iso()[:10]})
    for bid, total in (("vb_r15b_a", 300_000), ("vb_r15b_b", 900_000)):
        await db.vendor_bills.insert_one({"id": bid, "bill_number": bid.upper(), "entity_id": KSC, "status": "posted",
                                          "supplier_id": "sup_r15b", "supplier_name": "Pemasok R15B",
                                          "grand_total": total, "amount_paid": 0, "payments": [], "po_id": "",
                                          "bill_date": now_iso()[:10], "bill_type": "", "created_at": now_iso()})

    async def tawaran():
        r = await klien.get("/api/contra-bons/prepare", headers=kepala_admin,
                            params={"supplier_id": "sup_r15b", "entity_id": KSC})
        return [(a["ref_id"], a["amount"]) for a in r.json()["credits"]["supplier_advances"]]
    r = await klien.post("/api/vendor-bills/vb_r15b_a/pay", headers={**kepala_admin, "Idempotency-Key": "r15b-a"},
                         json={"amount": 0, "paid_at": now_iso()[:10], "bank_account_id": "rek_r15"})
    assert r.status_code == 200, r.text
    assert await tawaran() == [(uid, 200_000)]
    r = await klien.post("/api/vendor-bills/vb_r15b_b/pay", headers={**kepala_admin, "Idempotency-Key": "r15b-b"},
                         json={"amount": 0, "paid_at": now_iso()[:10], "bank_account_id": "rek_r15"})
    assert r.status_code == 200, r.text
    assert await tawaran() == []
