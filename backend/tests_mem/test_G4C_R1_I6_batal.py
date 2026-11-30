"""G4-C putaran perbaikan 1 — I6-1 (+M6-4): batal tagihan biaya terposting memeriksa baris pembalik SEBELUM klaim saga dan
membukukan pembalik lewat pintu tahan-gagal (`post_durable(..., field="void_gl_status", raise_on_fail=True)`).

Diangkat dari probe peninjau P4 & P5 (`probe-c2`). Hitungan tangan: tagihan Rp 777.000 (6-4100 400.000, 6-4500 300.000,
PPN 77.000) → pembalik Dr 2-1120 777.000 / Cr 6-4100 400.000, Cr 6-4500 300.000, Cr 1-1500 77.000.
"""
import json
from pathlib import Path

import pytest

from core_utils import now_iso
from pembantu import aktifkan_akun, jumlah, nonaktifkan_akun
from services import config_resolver as resolver

KSC = "ent_ksc"
REPO = Path(__file__).resolve().parents[2]
BARIS = [{"description": "Kertas & tinta", "expense_account_code": "6-4100", "amount": 400000},
         {"description": "Kurir dokumen", "expense_account_code": "6-4500", "amount": 300000}]


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin):
    await resolver.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=KSC, reason="uji G4-C R1")
    vid = (await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Kurir R1 I6"})).json()["id"]

    async def posting(inv):
        r = await klien.post("/api/expense-bills", headers=kepala_admin, json={
            "vendor_id": vid, "supplier_invoice_no": inv, "bill_date": now_iso()[:10], "lines": BARIS,
            "tax_mode": "ppn", "ppn_amount": 77000})
        assert r.status_code == 200, r.text
        return r.json()["id"]
    return {"vid": vid, "draf": posting}


async def _ajukan(klien, h, bid):
    r = await klien.post(f"/api/expense-bills/{bid}/submit", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def _batal(klien, h, bid):
    return klien.post(f"/api/expense-bills/{bid}/cancel", headers=h, json={"notes": "faktur ganda"})


async def test_G4C_R1_I6_P5_akun_nonaktif_ditolak_sebelum_klaim(klien, kepala_admin, db, siap):
    bid = await siap["draf"]("INV-R1-I6-1")
    assert (await _ajukan(klien, kepala_admin, bid))["gl_status"] == "posted"
    await nonaktifkan_akun(KSC, "6-4500")
    try:
        r = await _batal(klien, kepala_admin, bid)
    finally:
        await aktifkan_akun(KSC, "6-4500")
    assert r.status_code == 409 and "pembalik" in r.text and "6-4500" in r.text, r.text
    b = await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
    assert b["status"] == "posted" and "saga_lock" not in b and "void_gl_status" not in b
    r = await _batal(klien, kepala_admin, bid)            # akun aktif lagi → batal ulang tanpa Admin melepas kunci
    assert r.status_code == 200 and r.json()["status"] == "cancelled", r.text
    b = await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
    assert b["void_gl_status"] == "posted" and b["void_journal_entry_id"] and "saga_lock" not in b
    je = await db.journal_entries.find_one({"source_type": "vendor_bill_reversal", "source_id": bid}, {"_id": 0})
    assert {(ln["account_code"], ln["debit"], ln["credit"]) for ln in je["lines"]} == {
        ("2-1120", 777000, 0), ("6-4100", 0, 400000), ("6-4500", 0, 300000), ("1-1500", 0, 77000)}


async def test_G4C_R1_I6_pembalik_gagal_tercatat_tanpa_kunci_tertinggal(klien, kepala_admin, db, siap,
                                                                        paksa_jurnal_gagal):
    bid = await siap["draf"]("INV-R1-I6-2")
    assert (await _ajukan(klien, kepala_admin, bid))["gl_status"] == "posted"
    async with paksa_jurnal_gagal("sisip", entity_id=KSC, source_type="vendor_bill_reversal"):
        r = await _batal(klien, kepala_admin, bid)
    assert r.status_code == 409 and "tetap terposting" in r.text, r.text
    b = await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
    assert b["status"] == "posted" and b["void_gl_status"] == "failed" and "saga_lock" not in b
    assert await jumlah("journal_entries", {"source_type": "vendor_bill_reversal", "source_id": bid}) == 0
    r = await _batal(klien, kepala_admin, bid)
    assert r.status_code == 200 and r.json()["status"] == "cancelled", r.text
    assert await jumlah("journal_entries", {"source_type": "vendor_bill_reversal", "source_id": bid}) == 1


async def test_G4C_R1_M6_4_batal_jurnal_asal_gagal_keluar_dari_posting_gagal(klien, kepala_admin, db, siap,
                                                                             paksa_jurnal_gagal):
    from services import posting_registry as pr
    bid = await siap["draf"]("INV-R1-I6-3")
    async with paksa_jurnal_gagal("sisip", entity_id=KSC, source_type="vendor_bill"):
        assert (await _ajukan(klien, kepala_admin, bid))["gl_status"] == "failed"
    r = await _batal(klien, kepala_admin, bid)
    assert r.status_code == 200 and r.json()["status"] == "cancelled", r.text
    b = await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
    assert b["gl_status"] == "not_required" and b["void_gl_status"] == "not_required"
    assert await db.vendor_bills.count_documents({"id": bid, **pr.KINDS["vendor_bill"]["failed_query"]}) == 0


def test_G4C_R1_I6_garis_dasar_posting_tanpa_baris_g4c():
    base = json.loads((REPO / "scripts/guardrails/baselines/posting_coverage.json").read_text(encoding="utf-8"))
    assert not [p for p in base["panggilan"] if "expense_bill_service" in p["lokasi"]]
