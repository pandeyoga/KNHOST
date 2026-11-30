"""G4-C putaran perbaikan 1 — I7-1 / I8-1: pintu niat bayar `/api/ap-payments/*` per JENIS hutang (M25 a).

Jalur layar form Bayar (`apPayment.jsx`): `GET /ap-payments/accounts` + `GET /ap-payments/pending` lalu
`POST /vendor-bills/{id}/pay`. Peran `expense_bill: [view, pay]` saja membayar tagihan biaya dari layar; peran
`vendor_bill: [view, pay]` saja tidak melihat (404) / tidak membayar (403) tagihan biaya — dan sebaliknya untuk tagihan
pemasok produk. Diangkat dari probe peninjau P2 (`probe-c2`). Tagihan biaya Rp 777.000 dibayar Rp 277.000.
"""
import pytest

from core_utils import now_iso
from services import config_resolver as resolver

KSC = "ent_ksc"
BARIS = [{"description": "Kertas & tinta", "expense_account_code": "6-4100", "amount": 400000},
         {"description": "Kurir dokumen", "expense_account_code": "6-4500", "amount": 300000}]


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin, akun, sesi, peran_tanpa_acuan, db):
    await resolver.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=KSC, reason="uji G4-C R1")
    await db.bank_accounts.insert_one({"id": "rek_r1i7", "name": "Bank KSC R1", "entity_id": KSC, "account_type": "bank",
                                       "cash_type": "kas_besar", "is_active": True, "opening_balance": 0})
    vid = (await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Kurir R1 I7"})).json()["id"]
    r = await klien.post("/api/expense-bills", headers=kepala_admin, json={
        "vendor_id": vid, "supplier_invoice_no": "INV-R1-I7", "bill_date": now_iso()[:10], "lines": BARIS,
        "tax_mode": "ppn", "ppn_amount": 77000})
    bid = r.json()["id"]
    assert (await klien.post(f"/api/expense-bills/{bid}/submit", headers=kepala_admin)).json()["status"] == "posted"
    await db.vendor_bills.insert_one({"id": "vb_r1i7_usaha", "bill_number": "VB-R1I7-U", "entity_id": KSC,
                                      "status": "posted", "supplier_id": "sup_r1i7", "supplier_name": "Pemasok Kain",
                                      "grand_total": 300000, "amount_paid": 0, "payments": [], "po_id": "",
                                      "bill_date": now_iso()[:10], "created_at": now_iso()})

    async def h(izin, label):
        return await sesi(await akun(await peran_tanpa_acuan(izin, label=label)))
    return {"bid": bid, "h_biaya": await h({"expense_bill": ["view", "pay"]}, "Kasir Biaya R1"),
            "h_usaha": await h({"vendor_bill": ["view", "pay"]}, "Kasir Usaha R1")}


def _p(bid):
    return {"kind": "vendor_bill", "target_id": bid}


async def test_G4C_R1_I7_form_bayar_tagihan_biaya_peran_expense_bill_saja(klien, db, siap):
    h = siap["h_biaya"]
    r = await klien.get("/api/ap-payments/accounts", headers=h, params=_p(siap["bid"]))
    assert r.status_code == 200 and "rek_r1i7" in {a["id"] for a in r.json()}, r.text
    r = await klien.get("/api/ap-payments/pending", headers=h, params=_p(siap["bid"]))
    assert r.status_code == 200 and r.json() is None, r.text
    r = await klien.post(f"/api/vendor-bills/{siap['bid']}/pay", headers={**h, "Idempotency-Key": "r1i7-1"}, json={
        "amount": 277000, "paid_at": now_iso()[:10], "bank_account_id": "rek_r1i7"})
    assert r.status_code == 200, r.text
    # tagihan pemasok produk: bukan wewenangnya
    r = await klien.get("/api/ap-payments/accounts", headers=h, params=_p("vb_r1i7_usaha"))
    assert r.status_code == 403 and "tagihan pemasok" in r.text, r.text
    r = await klien.get("/api/ap-payments/pending", headers=h, params=_p("vb_r1i7_usaha"))
    assert r.status_code == 404, r.text


async def test_G4C_R1_I7_peran_vendor_bill_saja_tidak_menyentuh_tagihan_biaya(klien, db, siap):
    h = siap["h_usaha"]
    r = await klien.get("/api/ap-payments/accounts", headers=h, params=_p(siap["bid"]))
    assert r.status_code == 403 and "tagihan biaya" in r.text, r.text
    r = await klien.get("/api/ap-payments/pending", headers=h, params=_p(siap["bid"]))
    assert r.status_code == 404, r.text                                    # sama dengan rincian: keberadaan tidak bocor
    assert (await klien.get("/api/ap-payments/accounts", headers=h, params=_p("vb_r1i7_usaha"))).status_code == 200


async def test_G4C_R1_I7_lanjut_batal_niat_per_jenis(klien, db, siap):
    from services import ap_payment_service as aps
    await db[aps.COLL].insert_one({"id": "api_r1i7", "kind": "vendor_bill", "target_id": siap["bid"],
                                   "entity_id": KSC, "status": "done", "step": "journal", "allocations": []})
    for jalur in ("resume", "cancel"):
        r = await klien.post(f"/api/ap-payments/api_r1i7/{jalur}", headers=siap["h_usaha"], json={"reason": "uji batal"})
        assert r.status_code == 403 and "tagihan biaya" in r.text, (jalur, r.text)
        r = await klien.post(f"/api/ap-payments/api_r1i7/{jalur}", headers=siap["h_biaya"], json={"reason": "uji batal"})
        assert r.status_code == 409, (jalur, r.text)                       # lolos izin; niat sudah selesai


async def test_G4C_R1_I7_kontrabon_biaya_butuh_izin_bayar_biaya(klien, kepala_admin, akun, sesi, peran_tanpa_acuan,
                                                               db, siap):
    await db.contra_bons.insert_one({"id": "cb_r1i7", "number": "CB-R1I7", "entity_id": KSC, "status": "approved",
                                     "ap_ledger": "biaya", "supplier_id": "x", "bills": [], "created_at": now_iso()})
    h_cb = await sesi(await akun(await peran_tanpa_acuan({"contra_bon": ["view", "pay"]}, label="Kasir CB R1")))
    prm = {"kind": "contra_bon", "target_id": "cb_r1i7"}
    r = await klien.get("/api/ap-payments/accounts", headers=h_cb, params=prm)
    assert r.status_code == 403 and "tagihan biaya" in r.text, r.text
    h_cb2 = await sesi(await akun(await peran_tanpa_acuan({"contra_bon": ["view", "pay"], "expense_bill": ["pay"]},
                                                          label="Kasir CB Biaya R1")))
    assert (await klien.get("/api/ap-payments/accounts", headers=h_cb2, params=prm)).status_code == 200
    assert (await klien.get("/api/ap-payments/pending", headers=h_cb, params=prm)).status_code == 200
