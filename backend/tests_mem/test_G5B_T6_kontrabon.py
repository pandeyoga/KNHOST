"""G5-B T6 (E7 + VB-4; rancangan kartu pihak Bagian 3 "kontrabon", vendor biaya §5.5) — kontrabon memakai uang muka per
jenis hutang: Uang Muka Pemasok (UMP) ditawarkan, kontrabon Hutang Biaya memotong uang muka vendor biaya 1-1420, jaminan
tidak ditawarkan, uang muka yang sudah dipotong tagihan tidak ditawarkan lagi, kunci kolam.

Alur lewat API. Fixture disisipkan langsung (dicatat sebagai fixture): pemasok produk `sup_g5b6`, rekening, tagihan usaha
terposting `vb_g5b6_*`.
Hitungan tangan:
* Produk: UMP Rp 1.000.000 dibayar; tagihan Rp 700.000 di kontrabon; potongan uang muka 600.000 → kas kontrabon 100.000;
  jurnal potongan Dr 2-1100 600.000 / Cr 1-1400 600.000; sisa UMP 400.000.
* Biaya: tagihan biaya Rp 777.000 (700.000 + PPN 77.000); UMP biaya 500.000 + jaminan 300.000; potongan uang muka 500.000
  → Dr 2-1120 500.000 / Cr 1-1420 500.000; kas 277.000; jaminan tetap 300.000.
"""
import pytest

from core_utils import now_iso
from services import config_resolver as resolver

KSC = "ent_ksc"
JT = 1_000_000


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin, db):
    from services import amendment_service as ams
    await ams.ensure_reasons()
    await resolver.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=KSC, reason="uji G5-B T6")
    await db.suppliers.insert_one({"id": "sup_g5b6", "code": "SUP-G5B6", "name": "Pabrik Benang G5B6",
                                   "entity_id": KSC, "status": "active"})
    await db.bank_accounts.insert_one({"id": "rek_g5b6", "name": "Bank G5B6", "entity_id": KSC, "account_type": "bank",
                                       "cash_type": "kas_besar", "is_active": True, "opening_balance": 0})
    vid = (await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Jasa Kebersihan G5B6"})).json()["id"]

    async def ump(pihak, amount, jenis="uang_muka"):
        r = await klien.post("/api/supplier-prepayments", headers=kepala_admin, json={
            "pihak_id": pihak, "amount": amount, "jenis": jenis, "alasan": "uji kontrabon uang muka"})
        uid = r.json()["id"]
        await klien.post(f"/api/supplier-prepayments/{uid}/submit", headers=kepala_admin)
        await klien.post(f"/api/supplier-prepayments/{uid}/approve", headers=kepala_admin)
        r = await klien.post(f"/api/supplier-prepayments/{uid}/pay", headers=kepala_admin,
                             json={"account_id": "rek_g5b6", "txn_date": now_iso()[:10]})
        assert r.status_code == 200, r.text
        return uid
    return {"vid": vid, "ump": ump, "ump_produk": await ump("sup_g5b6", JT)}


async def _bayar_cb(klien, h, db, cb_id, amount):
    await db.contra_bons.update_one({"id": cb_id}, {"$set": {"status": "approved"}})   # fixture: lewati verifikasi
    return await klien.post(f"/api/contra-bons/{cb_id}/pay", headers=h,
                            json={"amount": amount, "paid_at": now_iso()[:10], "bank_account_id": "rek_g5b6"})


async def test_G5B_T6_U1_kontrabon_usaha_memotong_ump(klien, kepala_admin, db, siap):
    await db.vendor_bills.insert_one({"id": "vb_g5b6_a", "bill_number": "VB-G5B6-A", "entity_id": KSC, "status": "posted",
                                      "supplier_id": "sup_g5b6", "supplier_name": "Pabrik Benang G5B6",
                                      "grand_total": 700_000, "amount_paid": 0, "payments": [], "po_id": "",
                                      "bill_date": now_iso()[:10], "bill_type": "", "created_at": now_iso()})
    r = await klien.get("/api/contra-bons/prepare", headers=kepala_admin,
                        params={"supplier_id": "sup_g5b6", "entity_id": KSC})
    assert r.status_code == 200, r.text
    adv = r.json()["credits"]["supplier_advances"]
    assert [(a["ref_id"], a["amount"], a["ap_ledger"]) for a in adv] == [(siap["ump_produk"], JT, "usaha")]
    r = await klien.post("/api/contra-bons", headers=kepala_admin, json={
        "supplier_id": "sup_g5b6", "entity_id": KSC, "bills": [{"bill_id": "vb_g5b6_a"}]})
    assert r.status_code == 200, r.text
    cb = r.json()
    r = await klien.post(f"/api/contra-bons/{cb['id']}/deductions", headers=kepala_admin, json={
        "kind": "supplier_advance", "ref_id": siap["ump_produk"], "amount": 600_000})
    assert r.status_code == 200, r.text
    from services import supplier_advance_service as sas
    assert (await sas.uang_muka_tersedia(KSC, "sup_g5b6", "usaha"))["tersedia"] == 400_000   # dipesan kontrabon
    r = await _bayar_cb(klien, kepala_admin, db, cb["id"], 100_000)
    assert r.status_code == 200, r.text
    je = await db.journal_entries.find_one({"source_type": "contra_bon_deduction"}, {"_id": 0}, sort=[("created_at", -1)])
    assert {(ln["account_code"], ln["debit"], ln["credit"]) for ln in je["lines"]} == {
        ("2-1100", 600_000, 0), ("1-1400", 0, 600_000)}
    baris = next(x for x in (await sas.subledger(KSC))["baris"] if x["supplier_id"] == "sup_g5b6")
    assert (baris["dari_ump"], baris["dipotong_terjurnal"], baris["sisa"]) == (JT, 600_000, 400_000)
    u = await db.supplier_prepayments.find_one({"id": siap["ump_produk"]}, {"_id": 0})
    assert await sas.sisa_jaminan(u) == 400_000


async def test_G5B_T6_U2_kontrabon_biaya_memotong_1420_tanpa_jaminan(klien, kepala_admin, db, siap):
    u_um = await siap["ump"](siap["vid"], 500_000)
    await siap["ump"](siap["vid"], 300_000, "jaminan")
    r = await klien.post("/api/expense-bills", headers=kepala_admin, json={
        "vendor_id": siap["vid"], "supplier_invoice_no": "INV-G5B6-1", "bill_date": now_iso()[:10],
        "lines": [{"description": "Jasa kebersihan bulanan", "expense_account_code": "6-4100", "amount": 700000}],
        "tax_mode": "ppn", "ppn_amount": 77000})
    bid = r.json()["id"]
    assert (await klien.post(f"/api/expense-bills/{bid}/submit", headers=kepala_admin)).json()["status"] == "posted"
    r = await klien.post("/api/contra-bons", headers=kepala_admin, json={
        "supplier_id": siap["vid"], "entity_id": KSC, "bills": [{"bill_id": bid}]})
    cb = r.json()
    assert cb["ap_ledger"] == "biaya"
    r = await klien.get("/api/contra-bons/prepare", headers=kepala_admin,
                        params={"supplier_id": siap["vid"], "entity_id": KSC})
    adv = r.json()["credits"]["supplier_advances"]
    assert [(a["ref_id"], a["amount"], a["ap_ledger"]) for a in adv] == [(u_um, 500_000, "biaya")]   # tanpa jaminan
    r = await klien.post(f"/api/contra-bons/{cb['id']}/deductions", headers=kepala_admin, json={
        "kind": "supplier_advance", "ref_id": u_um, "amount": 500_000})
    assert r.status_code == 200, r.text
    r = await _bayar_cb(klien, kepala_admin, db, cb["id"], 277_000)
    assert r.status_code == 200, r.text
    je = await db.journal_entries.find_one({"source_type": "contra_bon_deduction",
                                            "source_id": {"$regex": f"^{cb['id']}:"}}, {"_id": 0})
    assert {(ln["account_code"], ln["debit"], ln["credit"]) for ln in je["lines"]} == {
        ("2-1120", 500_000, 0), ("1-1420", 0, 500_000)}
    from services import supplier_advance_service as sas
    assert _baris_biaya(await sas.subledger(KSC, "biaya"), siap["vid"])["sisa"] == 300_000   # jaminan saja tersisa


def _baris_biaya(sl, sid):
    return next(x for x in sl["baris"] if x["supplier_id"] == sid)


async def test_G5B_T6_U3_kunci_kolam_berubah_potongan_dicabut(klien, kepala_admin, db, siap, monkeypatch):
    from services import supplier_advance_service as sas
    await db.vendor_bills.insert_one({"id": "vb_g5b6_b", "bill_number": "VB-G5B6-B", "entity_id": KSC, "status": "posted",
                                      "supplier_id": "sup_g5b6", "supplier_name": "Pabrik Benang G5B6",
                                      "grand_total": 300_000, "amount_paid": 0, "payments": [], "po_id": "",
                                      "bill_date": now_iso()[:10], "bill_type": "", "created_at": now_iso()})
    u2 = await siap["ump"]("sup_g5b6", 200_000)
    cb = (await klien.post("/api/contra-bons", headers=kepala_admin, json={
        "supplier_id": "sup_g5b6", "entity_id": KSC, "bills": [{"bill_id": "vb_g5b6_b"}]})).json()

    async def _kalah(*a, **kw):
        return False
    monkeypatch.setattr(sas, "naikkan_versi", _kalah)
    r = await klien.post(f"/api/contra-bons/{cb['id']}/deductions", headers=kepala_admin, json={
        "kind": "supplier_advance", "ref_id": u2, "amount": 200_000})
    monkeypatch.undo()
    assert r.status_code == 409 and "Muat ulang" in r.text, r.text
    fresh = await db.contra_bons.find_one({"id": cb["id"]}, {"_id": 0})
    assert not [d for d in fresh.get("deductions") or [] if d.get("kind") == "supplier_advance"]
