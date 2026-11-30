"""G5-A putaran perbaikan 3 — M1: kekurangan kunci ulang sampai ke Finance (rencana lajur: "Finance diberi tahu").

Tautan mutasi kwitansi titipan dilepas sesudah sebagian titipannya terpakai → `kunci_ulang` hanya bisa mengunci yang masih
ada. Kekurangannya (uang yang sudah terpakai tanpa sandaran uang pasti) kini juga diberitahukan ke pemegang izin Meja
Finance di PT itu (`notification_service.create_addressed(permission=…)`, penerima dari izin, bukan nama peran), berteks
Indonesia yang menyebut pelanggan, PT, nominal kurang, dan kwitansi.

Hitung tangan: giro titipan 100.000 → cocok mutasi (siap 100.000) → pakai 60.000 → tautan dilepas → dikunci 40.000,
kurang 60.000 → satu pemberitahuan per pemegang izin "titipan_kunci_ulang_kurang" … "Rp 60.000" … nama pelanggan … PT.

    python -m pytest backend/tests_mem/test_G5A_R3_kunci_ulang_finance.py -n 0 -q -p no:cacheprovider
"""
from __future__ import annotations

import itertools
import uuid

import pytest

from core_utils import now_iso
from test_G5A_R3_lantai import invarian

pytestmark = pytest.mark.anyio

KSC = "ent_ksc"
_n = itertools.count(1)


def _id(awal: str) -> str:
    return f"{awal}_g5r3k_{uuid.uuid4().hex[:8]}"


async def test_G5A_R3_K1_kekurangan_kunci_ulang_diberitahukan_ke_finance(klien, db, kepala_admin, akun, sesi):
    from services import bank_recon_service as brs
    from services import gl_service as gl
    from services.party_card import _nama_pt
    r = await klien.post("/api/bank-accounts", headers=kepala_admin, json={
        "account_type": "bank", "bank_name": "BCA", "purposes": ["penerimaan_pelanggan"],
        "payment_method_codes": ["transfer", "giro"], "default_receiving_methods": ["transfer"], "name": "BCA G5R3K",
        "account_number": "579-000-0001", "holder_name": "PT Kain Suka Cita", "entity_id": KSC})
    assert r.status_code == 200, r.text
    T = r.json()["id"]
    fin = await akun("finance")
    hf = await sesi(fin)
    P = _id("cus")
    await db.customers.insert_one({"id": P, "name": "Toko Kunci Ulang", "entity_id": KSC, "status": "active"})  # FIXTURE
    r = await klien.post("/api/ar-receipts", headers=hf, json={
        "customer_id": P, "amount": 100_000, "method": "giro", "entity_id": KSC, "jadikan_titipan": True,
        "giro_due_date": "2026-12-31", "account_id": T, "reference_no": f"GR-G5R3K-{next(_n)}"})
    assert r.status_code == 200, r.text
    rc = r.json()
    res = await brs.import_lines(T, KSC, [{"stmt_date": now_iso()[:10], "amount": 100_000, "direction": "in",
                                          "description": f"KLIRING G5R3K {next(_n)}", "ref": "",
                                          "external_id": _id("ext")}], "uji G5-A R3")
    ln = await db.bank_statement_lines.find_one({"import_batch": res["import_batch"]}, {"_id": 0})
    r = await klien.post(f"/api/bank-reconciliation/lines/{ln['id']}/match", headers=hf, json={"txn_id": rc["cash_txn_id"]})
    assert r.status_code == 200, r.text
    so = {"id": _id("so"), "number": f"SO-G5R3K-{next(_n)}", "entity_id": KSC, "customer_id": P, "customer_name": "T",
          "status": "shipped", "grand_total": 60_000.0, "ppn_amount": 0.0, "payments": [], "paid_total": 0,
          "payment_status": "unpaid", "payment_term_code": "NET30", "items": [], "created_at": now_iso(),
          "payment_method_code": "", "receiving_account_id": "", "receiving_account": {}}
    await db.sales_orders.insert_one(dict(so))                                                          # FIXTURE
    assert await gl.post_sales_order(so)
    r = await klien.post("/api/ar-receipts", headers=hf, json={
        "customer_id": P, "amount": 0, "method": "transfer", "entity_id": KSC, "use_deposit_amount": 60_000,
        "allocations": [{"order_id": so["id"], "amount": 60_000}], "reference_no": f"TRF-G5R3K-{next(_n)}"})
    assert r.status_code == 200, r.text
    r = await klien.post(f"/api/bank-reconciliation/lines/{ln['id']}/unmatch", headers=hf)
    assert r.status_code == 200, r.text
    await invarian(db, P)
    doc = await db.ar_receipts.find_one({"id": rc["id"]}, {"_id": 0})
    assert (doc["titipan_kunci_ulang"]["dikunci"], doc["titipan_kunci_ulang"]["kurang"]) == (40_000, 60_000)
    notes = await db.notifications.find({"type": "titipan_kunci_ulang_kurang"}, {"_id": 0}).to_list(50)
    notes = [n for n in notes if rc["number"] in (n.get("body") or "")]
    assert notes, "Finance tidak diberi tahu"
    assert fin["id"] in {n.get("recipient_user") for n in notes}
    assert all(not n.get("recipient_role") for n in notes)                                 # alamat per orang (izin)
    pt = (await _nama_pt([KSC]))[KSC]
    teks = f"{notes[0]['title']} {notes[0]['body']}"
    assert "Toko Kunci Ulang" in teks and pt in teks and "Rp 60.000" in teks, teks
