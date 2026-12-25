"""P2-A butir 1 — retur beli sebelum dan sesudah barangnya ditagih, dan nota debitnya di kontrabon.

Dulu retur ber-PO yang terjadi sebelum tagihannya dibuat sudah mengurangi jumlah yang boleh ditagih, tetapi nota debitnya masih ditawarkan
sebagai potongan kontrabon: pemasok kurang dibayar sebesar nota itu. Retur tanpa PO mendebit akun barang belum ditagih, padahal tidak ada
tagihan yang berkurang karenanya: hutang dan akun itu sama-sama tersisa."""
from __future__ import annotations

import importlib
from collections import Counter

import pytest

from core_utils import now_iso

_rb = importlib.import_module("tests_mem.test_GB_G7-T2_retur_beli")
_benih = _rb._benih
pytestmark = pytest.mark.anyio
KSC, HUTANG, GRIR = "ent_ksc", "2-1100", "2-1150"


async def _setujui(klien, h, c):
    r = await klien.post(f"/api/purchase-returns/{c['ret']}/approve", headers=h, json={})
    assert r.status_code == 200, r.text
    return r.json()


async def _tagihan(db, c, nilai: float) -> str:
    """Tagihan pemasok yang sudah sah untuk PO contoh, berikut jurnal hutangnya."""
    vb = f"vb_{c['t']}"
    await db.vendor_bills.insert_one({
        "id": vb, "bill_number": f"VB/{c['t']}", "bill_type": "purchase", "po_id": c["po"], "po_number": f"PO-{c['t']}", "status": "posted",
        "entity_id": KSC, "supplier_id": c["sup"], "supplier_name": f"Pabrik {c['t']}", "grand_total": nilai, "subtotal": nilai, "amount_paid": 0.0,
        "payment_status": "unpaid", "match_status": "matched", "items": [], "due_date": "2027-01-10", "bill_date": "2026-12-20", "created_at": now_iso()})
    return vb


async def _kontrabon(klien, h, c, vb) -> str:
    from services import contra_bon_service as cbs
    await cbs.reasons()   # daftar alasan potongan
    r = await klien.post("/api/contra-bons", headers=h, json={"supplier_id": c["sup"], "entity_id": KSC, "bills": [{"bill_id": vb}]})
    assert r.status_code == 200, r.text
    return r.json()["id"]


async def _akun(db, rid) -> dict:
    n = Counter()
    async for j in db.journal_entries.find({"source_id": rid, "status": {"$ne": "void"}}):
        for ln in j["lines"]:
            n[ln["account_code"]] += (ln.get("debit") or 0) - (ln.get("credit") or 0)
    return dict(n)


async def test_retur_sebelum_ditagih_tidak_ditawarkan_dan_ditolak(klien, kepala_admin, db):
    from services import contra_bon_scan as cbn
    from services import contra_bon_service as cbs
    c = await _benih(db, ret={"qty": 50.0})
    ret = await _setujui(klien, kepala_admin, c)
    assert ret["ap_basis"] == "gr_ir"
    cb = await _kontrabon(klien, kepala_admin, c, await _tagihan(db, c, 555_000))
    assert (await cbs.available_credits(c["sup"], KSC))["purchase_returns"] == []
    r = await klien.post(f"/api/contra-bons/{cb}/deductions", headers=kepala_admin, json={"kind": "purchase_return", "ref_id": c["ret"]})
    assert r.status_code == 400 and ret["number"] in r.text and "sebelum tagihan" in r.text and "Tidak perlu dipotong" in r.text, r.text
    doc = await db.contra_bons.find_one({"id": cb})
    assert doc["deductions"] == [] and "saga_lock" not in (await db.purchase_returns.find_one({"id": c["ret"]}))
    # kontrabon lama yang terlanjur memotongnya terlihat di pemeriksa data (tidak dibetulkan otomatis)
    assert not [b for b in await cbn.deduction_over_source() if b["number"] == doc["number"]]
    await db.contra_bons.update_one({"id": cb}, {"$set": {"deductions": [
        {"id": "d1", "kind": "purchase_return", "ref_id": c["ret"], "amount": 555_000}]}})
    (b,) = [b for b in await cbn.deduction_over_source() if b["number"] == doc["number"]]
    assert "sebelum ditagih" in b["reason"]
    await db.contra_bons.delete_one({"id": cb})


async def test_retur_sesudah_ditagih_tetap_ditawarkan_seharga_nota_ber_ppn(klien, kepala_admin, db):
    from services import contra_bon_scan as cbn
    from services import contra_bon_service as cbs
    c = await _benih(db, ret={"qty": 50.0})
    vb = await _tagihan(db, c, 1_110_000)
    assert (await _setujui(klien, kepala_admin, c))["ap_basis"] == "hutang"
    (dn,) = (await cbs.available_credits(c["sup"], KSC))["purchase_returns"]
    assert dn["amount"] == 555_000
    cb = await _kontrabon(klien, kepala_admin, c, vb)
    r = await klien.post(f"/api/contra-bons/{cb}/deductions", headers=kepala_admin, json={"kind": "purchase_return", "ref_id": c["ret"]})
    assert r.status_code == 200 and r.json()["totals"]["net_payable"] == 555_000, r.text
    assert not [b for b in await cbn.deduction_over_source() if b.get("ref") and b["number"] == r.json()["number"]]   # PPN-nya sah
    await db.contra_bons.delete_one({"id": cb})


async def test_retur_tanpa_po_mengurangi_hutang_dan_bisa_dipotong(klien, kepala_admin, db):
    from services import contra_bon_service as cbs
    c = await _benih(db, ret={"qty": 50.0, "po_id": "", "po_number": "", "ppn_rate": 0, "ppn_amount": 0.0, "grand_total": 500_000.0})
    assert (await _setujui(klien, kepala_admin, c))["ap_basis"] == "hutang"
    akun = await _akun(db, c["ret"])
    assert akun[HUTANG] == 500_000 and not akun.get(GRIR), akun
    (dn,) = (await cbs.available_credits(c["sup"], KSC))["purchase_returns"]
    assert dn["amount"] == 500_000


async def test_retur_lama_tanpa_dasar_tersimpan(klien, kepala_admin, db):
    """Retur lama tidak menyimpan dasarnya: dibaca dari jurnalnya, dengan aturan yang sama dengan jumlah yang boleh ditagih. Retur lama
    tanpa PO tetap ditawarkan walau jurnalnya dulu mendebit akun barang belum ditagih: nilainya memang belum pernah dikurangkan."""
    from services import contra_bon_service as cbs
    from services.vendor_bill_service import returned_unbilled_map
    c = await _benih(db, ret={"qty": 50.0})
    await _setujui(klien, kepala_admin, c)
    await db.purchase_returns.update_one({"id": c["ret"]}, {"$unset": {"ap_basis": ""}})
    assert sum((await returned_unbilled_map(c["po"])).values()) == 50.0
    assert (await cbs.available_credits(c["sup"], KSC))["purchase_returns"] == []
    await db.purchase_returns.update_one({"id": c["ret"]}, {"$set": {"po_id": ""}})
    assert [x["ref_id"] for x in (await cbs.available_credits(c["sup"], KSC))["purchase_returns"]] == [c["ret"]]
