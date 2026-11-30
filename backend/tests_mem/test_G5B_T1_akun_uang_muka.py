"""G5-B T1 (VB-4; rancangan vendor biaya §5.2, §5.3 baris "Lebih bayar tagihan biaya"; keputusan F5, M20) — akun 1-1420
Uang Muka & Jaminan Vendor Biaya + SATU pembantu akun uang muka per jenis hutang + lebih bayar tagihan biaya → 1-1420.

Alur lewat API (tagihan biaya dibuat & diposting lewat `/api/expense-bills`, ≤ batas). Fixture: rekening `rek_g5b1`.
Hitungan tangan: tagihan biaya 6-4100 Rp 700.000 + PPN Rp 77.000 = Rp 777.000. Bayar Rp 800.000 dengan keputusan
"kelebihan jadi uang muka" → kas tagihan Rp 777.000 (Dr 2-1120 / Cr kas) + kas uang muka Rp 23.000 (Dr 1-1420 / Cr kas).
"""
import pytest

from core_utils import now_iso
from pembantu import AKTOR_UJI

KSC = "ent_ksc"


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin, db):
    from services import config_resolver as resolver
    await resolver.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=KSC, reason="uji G5-B T1")
    await db.bank_accounts.insert_one({"id": "rek_g5b1", "name": "Bank KSC G5B1", "entity_id": KSC,
                                       "account_type": "bank", "cash_type": "kas_besar", "is_active": True,
                                       "opening_balance": 0})
    vid = (await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Sewa Gedung G5B1"})).json()["id"]
    return {"vid": vid}


async def test_G5B_T1_U1_akun_kontrol_dan_pemisahan(aplikasi, db):
    from services import gl_mapping_registry as reg
    from services import gl_mapping_service as glm
    from services import gl_service as gl
    e = reg.require("hutang.uang_muka_vendor_biaya")
    assert (e["default"], e["control"], e["remap"]) == ("1-1420", "uang_muka_vendor_biaya", True)
    assert "uang_muka_vendor_biaya" in reg.CONTROL_LEDGERS
    assert ("hutang.uang_muka_pemasok", "hutang.uang_muka_vendor_biaya") in reg.AKUN_TERPISAH
    assert ("kas_bank.uang_muka_karyawan", "hutang.uang_muka_vendor_biaya") in reg.AKUN_TERPISAH
    await gl.seed_default_coa()
    akun = await gl.effective_accounts(["1-1420"], KSC)
    assert akun["1-1420"]["name"] == "Uang Muka & Jaminan Vendor Biaya"
    # menyatukan uang muka vendor biaya dengan uang muka pemasok produk / karyawan ditolak (konflik 2)
    for kode in ("1-1410", "1-1400"):
        with pytest.raises(ValueError) as exc:
            await glm.set_mapping("hutang.uang_muka_vendor_biaya", KSC, kode, "uji G5-B menyatukan", AKTOR_UJI)
        assert "harus di akun berbeda" in str(exc.value)


async def test_G5B_T1_U2_pembantu_akun_per_jenis_hutang(aplikasi, db):
    from schemas_finance import GLAccountCreate
    from services import gl_mapping_service as glm
    from services import gl_service as gl
    assert gl.ledger_uang_muka("biaya") == "biaya"
    assert gl.ledger_uang_muka("") == gl.ledger_uang_muka(None) == gl.ledger_uang_muka("usaha") == "usaha"
    assert await gl.akun_uang_muka_vendor(KSC, "biaya") == "1-1420"
    assert await gl.akun_uang_muka_vendor(KSC, "usaha") == await gl.akun_uang_muka_pemasok(KSC) == "1-1400"
    # PT dengan penomoran sendiri → pemetaan PT dipakai
    pt = "ent_kanda"
    await gl.create_account(GLAccountCreate(code="1-1425", name="UM Vendor Biaya G5B", type="asset",
                                            parent_code="1-1000"), entity_id=pt)
    await glm.set_mapping("hutang.uang_muka_vendor_biaya", pt, "1-1425", "uji G5-B pemetaan PT", AKTOR_UJI)
    assert await gl.akun_uang_muka_vendor(pt, "biaya") == "1-1425"
    assert await gl.akun_uang_muka_vendor(KSC, "biaya") == "1-1420"   # PT lain tidak ikut


async def test_G5B_T1_U3_lebih_bayar_tagihan_biaya_jadi_uang_muka_1420(klien, kepala_admin, db, siap):
    r = await klien.post("/api/expense-bills", headers=kepala_admin, json={
        "vendor_id": siap["vid"], "supplier_invoice_no": "INV-G5B1-1", "bill_date": now_iso()[:10],
        "lines": [{"description": "Sewa ruang arsip", "expense_account_code": "6-4100", "amount": 700000}],
        "tax_mode": "ppn", "ppn_amount": 77000})
    assert r.status_code == 200, r.text
    bid = r.json()["id"]
    r = await klien.post(f"/api/expense-bills/{bid}/submit", headers=kepala_admin)
    assert r.status_code == 200 and r.json()["status"] == "posted", r.text
    r = await klien.post(f"/api/vendor-bills/{bid}/pay", headers={**kepala_admin, "Idempotency-Key": "g5b-t1-u3"}, json={
        "amount": 800000, "paid_at": now_iso()[:10], "bank_account_id": "rek_g5b1",
        "variance": {"kind": "ap_advance", "reason_code": "supplier_advance", "note": "uji lebih bayar"}})
    assert r.status_code == 200, r.text
    kas = {t["ref_type"]: t async for t in db.cash_transactions.find({"ref_id": bid}, {"_id": 0})}
    assert set(kas) == {"vendor_bill", "ap_advance"}, kas
    assert (kas["vendor_bill"]["amount"], kas["ap_advance"]["amount"]) == (777000, 23000)
    je = await db.journal_entries.find_one({"source_type": "cash_transaction", "source_id": kas["ap_advance"]["id"]},
                                           {"_id": 0})
    assert {(ln["account_code"], ln["debit"]) for ln in je["lines"] if ln["debit"]} == {("1-1420", 23000)}
    dec = await db.payment_variance_decisions.find_one({"bill_id": bid}, {"_id": 0})
    assert dec["kind"] == "ap_advance" and dec["effect"]["account"] == "1-1420"
    sup = await db.suppliers.find_one({"id": siap["vid"]}, {"_id": 0})
    assert float(sup.get("advance_balance") or 0) == 0   # keterangan lama hanya uang muka pemasok produk


async def test_G5B_T1_U4_penjaga_akun_uang_muka_satu_pintu():
    import subprocess
    import sys
    from pathlib import Path
    root = Path(__file__).resolve().parents[2]
    out = subprocess.run([sys.executable, str(root / "scripts/guardrails/verify_akun_uang_muka_pemasok.py")],
                         capture_output=True, text=True)
    assert out.returncode == 0, out.stdout + out.stderr
