"""G4-C T7 (VB-2, rancangan vendor biaya §5.5; keputusan M25 a, §11.9, §11.13) — bayar, kontrabon, selisih bayar untuk
jenis Hutang Biaya.

Alur lewat API (tagihan biaya diposting lewat `/api/expense-bills/{id}/submit`, ≤ batas). Fixture disisipkan langsung:
rekening `rek_t7`, satu tagihan lama tanpa potret (`vb_t7_usaha`, Hutang Usaha) dari pemasok yang sama.
Hitungan tangan: tagihan biaya Rp 777.000 (DPP 700.000 + PPN 77.000); bayar sebagian Rp 277.000 → Dr 2-1120 277.000 /
Cr kas; sisa 500.000; bayar Rp 600.000 → lebih bayar 100.000 → ditolak.
"""
import pytest

from core_utils import now_iso
from pembantu import jumlah
from services import config_resolver as resolver

KSC = "ent_ksc"
BARIS = [{"description": "Kertas & tinta", "expense_account_code": "6-4100", "amount": 400000},
         {"description": "Kurir dokumen", "expense_account_code": "6-4500", "amount": 300000}]


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin, db):
    from services import amendment_service as ams
    await ams.ensure_reasons()   # taksonomi alasan G-1 (denda keterlambatan pemasok untuk potongan kontrabon)
    await resolver.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=KSC, reason="uji G4-C T7")
    await db.bank_accounts.insert_one({"id": "rek_t7", "name": "Bank KSC T7", "entity_id": KSC, "account_type": "bank",
                                       "cash_type": "kas_besar", "is_active": True, "opening_balance": 0})
    vid = (await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Kurir T7"})).json()["id"]

    async def tagihan(inv):
        r = await klien.post("/api/expense-bills", headers=kepala_admin, json={
            "vendor_id": vid, "supplier_invoice_no": inv, "bill_date": now_iso()[:10], "lines": BARIS,
            "tax_mode": "ppn", "ppn_amount": 77000})
        assert r.status_code == 200, r.text
        r = await klien.post(f"/api/expense-bills/{r.json()['id']}/submit", headers=kepala_admin)
        assert r.status_code == 200 and r.json()["status"] == "posted", r.text
        return r.json()["id"]
    await db.vendor_bills.insert_one({"id": "vb_t7_usaha", "bill_number": "VB-T7-U", "entity_id": KSC, "status": "posted",
                                      "supplier_id": vid, "supplier_name": "Kurir T7", "grand_total": 300000,
                                      "amount_paid": 0, "payments": [], "po_id": "", "bill_date": "2026-11-01",
                                      "bill_type": "campaign_expense", "created_at": now_iso()})
    return {"vid": vid, "b1": await tagihan("INV-T7-1"), "b2": await tagihan("INV-T7-2"), "tagihan": tagihan}


def _bayar(n):
    return {"amount": n, "paid_at": now_iso()[:10], "bank_account_id": "rek_t7"}


async def _h(akun, sesi, peran_tanpa_acuan, izin, label):
    return await sesi(await akun(await peran_tanpa_acuan(izin, label=label)))


async def test_G4C_T7_U4_izin_bayar_per_jenis_hutang(klien, akun, sesi, peran_tanpa_acuan, db, siap):
    h_produk = await _h(akun, sesi, peran_tanpa_acuan, {"vendor_bill": ["view", "pay"]}, "Bayar Pemasok T7")
    r = await klien.post(f"/api/vendor-bills/{siap['b1']}/pay", headers=h_produk, json=_bayar(277000))
    assert r.status_code == 403 and "tagihan biaya" in r.text, r.text
    h_biaya = await _h(akun, sesi, peran_tanpa_acuan, {"expense_bill": ["view", "pay"]}, "Bayar Biaya T7")
    r = await klien.post(f"/api/vendor-bills/vb_t7_usaha/pay", headers=h_biaya, json=_bayar(1000))
    assert r.status_code == 403 and "tagihan pemasok" in r.text, r.text   # jenis usaha tetap izin vendor_bill.pay
    hh = {**h_biaya, "Idempotency-Key": "g4c-t7-k1"}
    r1 = await klien.post(f"/api/vendor-bills/{siap['b1']}/pay", headers=hh, json=_bayar(277000))
    r2 = await klien.post(f"/api/vendor-bills/{siap['b1']}/pay", headers=hh, json=_bayar(277000))
    assert r1.status_code == 200 and r2.status_code == 200, (r1.text, r2.text)
    kas = await db.cash_transactions.find({"ref_id": siap["b1"], "status": {"$ne": "void"}}, {"_id": 0}).to_list(10)
    assert len(kas) == 1 and kas[0]["amount"] == 277000                     # kunci sama → satu kas
    je = await db.journal_entries.find_one({"source_type": "cash_transaction", "source_id": kas[0]["id"]}, {"_id": 0})
    assert {(ln["account_code"], ln["debit"]) for ln in je["lines"] if ln["debit"]} == {("2-1120", 277000)}
    r = await klien.post(f"/api/vendor-bills/{siap['b1']}/pay", headers=h_biaya, json=_bayar(600000))
    # G5-B T1 (VB-4) — lebih bayar tagihan biaya kini sama dengan tagihan lain: tanpa keputusan "jadi uang muka" ditolak
    # (dengan keputusan itu → uang muka vendor biaya 1-1420, `test_G5B_T1_akun_uang_muka.py` U3).
    assert r.status_code == 400 and "melebihi sisa hutang" in r.text, r.text
    assert await jumlah("cash_transactions", {"ref_id": siap["b1"]}) == 1    # lebih bayar → tanpa kas


async def test_G4C_T7_U5_kontrabon_satu_jenis_dan_potongan(klien, kepala_admin, akun, sesi, peran_tanpa_acuan, db, siap):
    r = await klien.post("/api/contra-bons", headers=kepala_admin, json={
        "supplier_id": siap["vid"], "entity_id": KSC, "bills": [{"bill_id": siap["b2"]}, {"bill_id": "vb_t7_usaha"}]})
    assert r.status_code == 400 and "kontrabon terpisah" in r.text, r.text
    r = await klien.post("/api/contra-bons", headers=kepala_admin, json={
        "supplier_id": siap["vid"], "entity_id": KSC, "bills": [{"bill_id": siap["b2"]}]})
    assert r.status_code == 200, r.text
    cb = r.json()
    assert cb["ap_ledger"] == "biaya"
    for kind in ("purchase_return", "match_variance"):
        r = await klien.post(f"/api/contra-bons/{cb['id']}/deductions", headers=kepala_admin,
                             json={"kind": kind, "ref_id": "x", "bill_id": siap["b2"], "amount": 1000,
                                   "reason_code": "cb_qty_shortfall"})
        assert r.status_code == 400 and "tidak berlaku untuk kontrabon tagihan biaya" in r.text, (kind, r.text)
    # G5-B T6 (VB-4) — potongan uang muka kini berlaku untuk kontrabon Hutang Biaya (kolam 1-1420); dokumen sumber yang
    # tidak ada tetap ditolak (`test_G5B_T6_kontrabon.py` U2 menguji yang sah).
    r = await klien.post(f"/api/contra-bons/{cb['id']}/deductions", headers=kepala_admin,
                         json={"kind": "supplier_advance", "ref_id": "x", "amount": 1000})
    assert r.status_code == 400 and "tidak tersedia" in r.text, r.text
    r = await klien.post(f"/api/contra-bons/{cb['id']}/deductions", headers=kepala_admin,
                         json={"kind": "supplier_penalty", "amount": 27000, "reason_code": "cb_supplier_late"})
    assert r.status_code == 200, r.text
    await db.contra_bons.update_one({"id": cb["id"]}, {"$set": {"status": "approved"}})
    h_cb = await _h(akun, sesi, peran_tanpa_acuan, {"contra_bon": ["view", "pay"]}, "Bayar Kontrabon T7")
    r = await klien.post(f"/api/contra-bons/{cb['id']}/pay", headers=h_cb, json=_bayar(750000))
    assert r.status_code == 403 and "tagihan biaya" in r.text, r.text
    h_cb2 = await _h(akun, sesi, peran_tanpa_acuan, {"contra_bon": ["view", "pay"], "expense_bill": ["pay"]},
                     "Bayar Kontrabon Biaya T7")
    # 777.000 − potongan denda 27.000 = 750.000 dibayar kas
    r = await klien.post(f"/api/contra-bons/{cb['id']}/pay", headers=h_cb2, json=_bayar(750000))
    assert r.status_code == 200, r.text
    kas = await db.cash_transactions.find_one({"ref_type": "contra_bon", "ref_id": cb["id"]}, {"_id": 0})
    je = await db.journal_entries.find_one({"source_type": "cash_transaction", "source_id": kas["id"]}, {"_id": 0})
    assert ("2-1120", 750000) in {(ln["account_code"], ln["debit"]) for ln in je["lines"]}
    ded = await db.journal_entries.find_one({"source_type": "contra_bon_deduction"}, {"_id": 0},
                                            sort=[("created_at", -1)])
    assert ("2-1120", 27000) in {(ln["account_code"], ln["debit"]) for ln in ded["lines"]}
    assert (await db.vendor_bills.find_one({"id": siap["b2"]}))["status"] == "paid"


async def test_G4C_T7_selisih_dan_kasus_uang_muka_ditolak(db, siap):
    from services import finance_case_actions as fca
    from services import payment_variance_service as pvs
    bill = await db.vendor_bills.find_one({"id": siap["b1"]}, {"_id": 0})
    # G5-B T1 (VB-4) — keputusan "jadi uang muka" untuk tagihan biaya tidak lagi ditolak oleh pagar jenis hutang (akunnya
    # 1-1420); tanpa label alasan tetap ditolak seperti keputusan selisih lain.
    with pytest.raises(pvs.VarianceError) as e:
        await pvs.decide_bill(bill, {"direction": pvs.DIR_OVER, "entity_id": KSC, "delta": 1000, "policy": {}},
                              {"kind": "ap_advance"}, {"id": "u", "name": "Uji"})
    assert "uang muka pemasok non-produk" not in str(e.value) and "Label alasan" in str(e.value)
    with pytest.raises(fca.CaseActionError) as e:
        await fca._cek_uang_muka_supplier({"supplier_id": siap["vid"], "entity_id": KSC}, {"amount": 1000})
    assert "pemasok non-produk" in str(e.value)


async def test_G4C_T7_migrasi_izin_bayar_sekali(klien, kepala_admin, peran_tanpa_acuan, db):
    from services import custom_role_service as crs
    rid = await peran_tanpa_acuan({"vendor_bill": ["view", "pay"]}, label="Kasir Hutang Lama T7")
    rec = await db.permission_settings.find_one({"id": "default"}, {"_id": 0})
    assert crs.BAYAR_BIAYA_MIGRATION_ID in rec["migrations_applied"]        # sudah berjalan saat menyala (basis baru)
    await db.permission_settings.update_one({"id": "default"},
                                            {"$pull": {"migrations_applied": crs.BAYAR_BIAYA_MIGRATION_ID}})
    assert rid in await crs.rencana_izin_bayar_biaya()
    hasil = await crs.migrate_expense_pay_permission()
    assert rid in hasil["diberi"]
    rec = await db.permission_settings.find_one({"id": "default"}, {"_id": 0})
    assert "pay" in rec["matrix"][rid]["expense_bill"]
    # dicabut sesudahnya → migrasi tidak memberi ulang (sekali jalan)
    await db.permission_settings.update_one({"id": "default"}, {"$set": {f"matrix.{rid}.expense_bill": []}})
    assert (await crs.migrate_expense_pay_permission())["diberi"] == []
    rec = await db.permission_settings.find_one({"id": "default"}, {"_id": 0})
    assert rec["matrix"][rid]["expense_bill"] == []
