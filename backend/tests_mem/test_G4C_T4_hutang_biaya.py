"""G4-C T4 (VB-2, rancangan vendor biaya §5.2–§5.3; keputusan F1) — akun Hutang Biaya + satu pembantu akun hutang.

Fixture (disisipkan langsung): tagihan biaya `vb_t4_biaya` KSC berpotret `ap_ledger=biaya`, dua baris + PPN; tagihan
kampanye lama `vb_t4_usaha` tanpa potret; kontrabon biaya `cb_t4_biaya`. Hitungan tangan di tiap uji.
"""
import pytest

from core_utils import now_iso
from pembantu import AKTOR_UJI, saldo_akun
from services import gl_service as gl
from services import gl_mapping_service as glm

KSC, KANDA = "ent_ksc", "ent_kanda"


def tagihan_biaya(bid, ent=KSC):
    # Baris: 6-4100 ATK 400.000 + 6-4500 ekspedisi 300.000 = DPP 700.000; PPN 11 % (faktur) 77.000; total 777.000.
    return {"id": bid, "bill_number": bid.upper(), "bill_type": "expense", "ap_ledger": "biaya", "entity_id": ent,
            "status": "posted", "supplier_id": "sup_t4", "supplier_name": "Vendor Biaya T4", "po_id": "",
            "bill_date": "2026-11-10", "posted_at": "2026-11-20T03:00:00+00:00",
            "items": [{"product_id": "", "description": "Kertas & tinta", "expense_account_code": "6-4100",
                       "line_total": 400000, "subtotal": 400000},
                      {"product_id": "", "description": "Kurir dokumen", "expense_account_code": "6-4500",
                       "line_total": 300000, "subtotal": 300000}],
            "total_amount": 700000, "dpp": 700000, "ppn_amount": 77000, "grand_total": 777000, "amount_paid": 0,
            "payments": [], "created_at": now_iso()}


def baris(je):
    return {(ln["account_code"], round(ln["debit"], 2), round(ln["credit"], 2)) for ln in je["lines"]}


@pytest.fixture(scope="module")
async def data(db):
    await gl.seed_default_coa()
    await db.bank_accounts.insert_one({"id": "rek_t4", "name": "Bank KSC T4", "entity_id": KSC, "account_type": "bank",
                                       "cash_type": "kas_besar", "is_active": True, "opening_balance": 0})
    await db.contra_bons.insert_one({"id": "cb_t4_biaya", "number": "CB-T4", "entity_id": KSC, "supplier_id": "sup_t4",
                                     "ap_ledger": "biaya", "status": "approved", "bills": [], "deductions": [],
                                     "created_at": now_iso()})
    return True


async def test_G4C_T4_U1_jurnal_tagihan_biaya(db, data):
    b = tagihan_biaya("vb_t4_biaya")
    await db.vendor_bills.insert_one(dict(b))
    je = await gl.post_vendor_bill(b)
    # Dr 6-4100 400.000, Dr 6-4500 300.000, Dr 1-1500 77.000 / Cr 2-1120 777.000 — bertanggal TANGGAL TAGIHAN.
    assert baris(je) == {("6-4100", 400000, 0), ("6-4500", 300000, 0), ("1-1500", 77000, 0), ("2-1120", 0, 777000)}
    assert je["date"][:10] == "2026-11-10"
    assert round(await saldo_akun("2-1120", KSC), 2) == 777000
    assert gl.akun_hutang_dokumen(b) == "2-1120" and gl.akun_hutang_dokumen({}) == "2-1100"


async def test_G4C_T4_U2_tagihan_tanpa_potret_tetap_hutang_usaha(db, data):
    b = {"id": "vb_t4_usaha", "bill_number": "VB-T4-U", "bill_type": "campaign_expense", "entity_id": KSC,
         "status": "posted", "expense_account_code": "6-4700", "ppn_amount": 0, "grand_total": 500000,
         "supplier_name": "Vendor Kampanye", "po_id": "", "bill_date": "2026-11-11", "created_at": now_iso()}
    await db.vendor_bills.insert_one(dict(b))
    je = await gl.post_vendor_bill(b)
    assert baris(je) == {("6-4700", 500000, 0), ("2-1100", 0, 500000)}


async def test_G4C_T4_U3_pemetaan_per_pt(db, data):
    if not await db.gl_accounts.find_one({"code": "2-1125"}):
        await db.gl_accounts.insert_one({"id": "gla_t4", "code": "2-1125", "name": "Hutang Biaya KSC",
                                         "type": "liability", "normal_balance": "credit", "parent_code": "2-1000",
                                         "is_postable": True, "is_active": True, "entity_id": KSC})
    await glm.set_mapping("hutang.biaya", KSC, "2-1125", "uji pemetaan per PT", AKTOR_UJI)
    try:
        b = tagihan_biaya("vb_t4_peta")
        await db.vendor_bills.insert_one(dict(b))
        je = await gl.post_vendor_bill(b)
        assert ("2-1125", 0, 777000) in baris(je)
        bk = tagihan_biaya("vb_t4_kanda", KANDA)
        await db.vendor_bills.insert_one(dict(bk))
        assert ("2-1120", 0, 777000) in baris(await gl.post_vendor_bill(bk))   # PT lain tidak ikut
        assert "2-1125" in await glm.known_codes("hutang.biaya", KSC)
    finally:
        await glm.reset_mapping("hutang.biaya", KSC, "uji selesai", AKTOR_UJI)


async def test_G4C_T4_U4_lawan_kas_bayar_mengikuti_potret(db, data):
    from services import cash_ledger
    kas = await cash_ledger.create_cash(entity_id=KSC, direction="out", amount=277000, ref_type="vendor_bill",
                                        ref_id="vb_t4_biaya", account_id="rek_t4", txn_date="2026-11-21T03:00:00",
                                        category="pembelian", actor="uji")
    je = await db.journal_entries.find_one({"source_type": "cash_transaction", "source_id": kas["id"]}, {"_id": 0})
    assert ("2-1120", 277000, 0) in baris(je)      # Dr Hutang Biaya / Cr kas
    kas2 = await cash_ledger.create_cash(entity_id=KSC, direction="out", amount=100000, ref_type="contra_bon",
                                         ref_id="cb_t4_biaya", account_id="rek_t4", txn_date="2026-11-21T03:00:00",
                                         category="pembelian", actor="uji")
    je2 = await db.journal_entries.find_one({"source_type": "cash_transaction", "source_id": kas2["id"]}, {"_id": 0})
    assert ("2-1120", 100000, 0) in baris(je2)
    kas3 = await cash_ledger.create_cash(entity_id=KSC, direction="out", amount=50000, ref_type="vendor_bill",
                                         ref_id="vb_t4_usaha", account_id="rek_t4", txn_date="2026-11-21T03:00:00",
                                         category="pembelian", actor="uji")
    je3 = await db.journal_entries.find_one({"source_type": "cash_transaction", "source_id": kas3["id"]}, {"_id": 0})
    assert ("2-1100", 50000, 0) in baris(je3)     # tagihan tanpa potret tetap Hutang Usaha
    with pytest.raises(ValueError):
        gl.cash_contra_account({"ref_type": "vendor_bill", "direction": "out"})   # hanya lewat _lawan_kas_keluar


async def test_G4C_T4_U5_ringkasan_pt_memuat_hutang_biaya(data):
    # 777.000 (U1) − 277.000 (bayar) − 100.000 (kontrabon) = 400.000 di 2-1120 KSC; 2-1125 (U3) ikut lewat riwayat pemetaan.
    fin = await gl._entity_financials(KSC)
    assert "ap_biaya" in fin and round(fin["ap_biaya"], 2) == round(400000 + 777000, 2)
    assert "ap_biaya" in gl._CONS_SUM_FIELDS


async def test_G4C_T4_U6_akun_kontrol_dan_akun_terpisah(data):
    from fastapi import HTTPException
    with pytest.raises((HTTPException, gl.JournalValidationError, ValueError)) as e:
        await gl.assert_no_control_accounts(["2-1120"], KSC, aksi="jurnal_manual")
    assert "hutang biaya" in str(getattr(e.value, "detail", e.value)).lower()
    with pytest.raises(ValueError):
        await glm.set_mapping("pembelian.hutang", KANDA, "2-1120", "uji akun terpisah", AKTOR_UJI)


async def test_G4C_T4_U7_potongan_hapus_sisa_dan_pembalik(db, data):
    from services import posting_registry as preg
    je = await gl.post_contra_bon_deduction(cb_id="cb_t4_biaya", deduction_id="d1", entity_id=KSC,
                                            kind="other_agreed", amount=25000, label="CB-T4", date="2026-11-21")
    assert baris(je) == {("2-1120", 25000, 0), ("4-9000", 0, 25000)}
    d = {"id": "pvd_t4", "kind": "ap_writeoff", "entity_id": KSC, "bill_id": "vb_t4_biaya", "amount": 1500,
         "decided_by": "uji"}
    je = await preg.post_variance_decision(d)
    assert baris(je) == {("2-1120", 1500, 0), ("4-9000", 0, 1500)}
    rev = await preg.post_variance_decision_reversal(d)
    assert baris(rev) == {("4-9000", 1500, 0), ("2-1120", 0, 1500)}
