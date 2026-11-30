"""Tinjauan akhir G6 — kursi tutup M-4: batal bayar per tagihan (`bill_payment_void_service.jalankan`) menulis
`payment_status` dari `vendor_bill_service.bill_financials` sesudah pembayaran dibatalkan, bukan selalu "unpaid".

Hitungan: tagihan biaya Rp 700.000 dibayar dua kali (400.000 + 300.000) → lunas. Batal yang 300.000 → `amount_paid`
400.000, sisa 300.000 → `payment_status` "partial" (dulu "unpaid" walau masih ada pembayaran sah). Batal yang 400.000 →
`amount_paid` 0 → "unpaid". Fixture: pola `g4fix_kontrabon_bantu.siapkan` (tagihan biaya PT KSC, rekening `rek_g4nb`).
"""
import pytest

from core_utils import now_iso
from g4fix_kontrabon_bantu import BARIS, REK, siapkan

pytestmark = pytest.mark.anyio


async def test_G6fix_M4_U1_batal_satu_dari_dua_pembayaran_status_sebagian(klien, db, kepala_admin):
    s = await siapkan(klien, db, kepala_admin, "G6FX-M4")
    h = s["h"]
    r = await klien.post("/api/expense-bills", headers=h, json={
        "vendor_id": s["vid"], "supplier_invoice_no": "INV-G6FX-M4", "bill_date": now_iso()[:10], "lines": BARIS,
        "tax_mode": "non_ppn"})
    assert r.status_code == 200, r.text
    r = await klien.post(f"/api/expense-bills/{r.json()['id']}/submit", headers=h)
    assert r.status_code == 200 and r.json()["status"] == "posted", r.text
    bid = r.json()["id"]
    bayar = []
    for i, nominal in enumerate((400_000, 300_000)):
        r = await klien.post(f"/api/vendor-bills/{bid}/pay", headers={**h, "Idempotency-Key": f"g6fx-m4-{bid}-{i}"},
                             json={"amount": nominal, "paid_at": now_iso()[:10], "bank_account_id": REK,
                                   "method": "transfer"})
        assert r.status_code == 200, r.text
        bayar.append(r.json()["payments"][-1])
    b = await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
    assert (b["status"], b["amount_paid"]) == ("paid", 700_000), b   # `payment_status` tersimpan tidak dirawat jalur bayar
    r = await klien.post(f"/api/vendor-bills/{bid}/payments/{bayar[1]['id']}/void", headers=h,
                         json={"notes": "salah nominal"})
    assert r.status_code == 200, r.text
    b = await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
    assert (b["status"], b["amount_paid"], b["payment_status"]) == ("posted", 400_000, "partial"), b
    r = await klien.post(f"/api/vendor-bills/{bid}/payments/{bayar[0]['id']}/void", headers=h,
                         json={"notes": "salah rekening"})
    assert r.status_code == 200, r.text
    b = await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
    assert (b["status"], b["amount_paid"], b["payment_status"]) == ("posted", 0, "unpaid"), b
