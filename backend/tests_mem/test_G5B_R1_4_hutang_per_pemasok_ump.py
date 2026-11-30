"""G5-B putaran perbaikan 1 — butir 4 (tinjauan T6 I6-1): Hutang per Pemasok memakai kontrak `available_credits` yang
baru — satu pembaca dengan kontrabon. Dulu `ap_party_service._credits` menyaring uang muka lewat pemilik KAS
(`cash_transactions`), sehingga UMP (`ump_…`) dan kasus (`fcs_…`) selalu terbuang: kontrabon menawarkan 1.000.000 tetapi
Hutang per Pemasok menulis 0 (probe P1).

Fixture disisipkan langsung: pemasok `sup_r14`, rekening `rek_r14`, tagihan terposting `vb_r14` (KSC). UMP lewat API.
Hitungan tangan: UMP 1.000.000 dibayar di KSC → kontrabon menawarkan 1.000.000 = baris KSC Hutang per Pemasok 1.000.000;
PT Kanda 0.
"""
import pytest

from core_utils import now_iso

KSC, KANDA = "ent_ksc", "ent_kanda"
JT = 1_000_000


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin, db):
    await db.bank_accounts.insert_one({"id": "rek_r14", "name": "Bank R14", "entity_id": KSC, "account_type": "bank",
                                       "cash_type": "kas_besar", "is_active": True, "opening_balance": 0})
    await db.suppliers.insert_one({"id": "sup_r14", "code": "SUP-R14", "name": "Pemasok R14", "entity_id": KSC,
                                   "status": "active", "payment_term_code": "NET30"})
    r = await klien.post("/api/supplier-prepayments", headers=kepala_admin, json={
        "pihak_id": "sup_r14", "amount": JT, "alasan": "uji hutang per pemasok"})
    uid = r.json()["id"]
    await klien.post(f"/api/supplier-prepayments/{uid}/submit", headers=kepala_admin)
    await klien.post(f"/api/supplier-prepayments/{uid}/approve", headers=kepala_admin)
    r = await klien.post(f"/api/supplier-prepayments/{uid}/pay", headers=kepala_admin,
                         json={"account_id": "rek_r14", "txn_date": now_iso()[:10]})
    assert r.status_code == 200, r.text
    await db.vendor_bills.insert_one({"id": "vb_r14", "bill_number": "VB-R14", "entity_id": KSC, "status": "posted",
                                      "supplier_id": "sup_r14", "supplier_name": "Pemasok R14", "grand_total": 700_000,
                                      "amount_paid": 0, "payments": [], "po_id": "", "bill_date": now_iso()[:10],
                                      "bill_type": "", "created_at": now_iso()})
    return {"ump": uid}


async def test_G5B_R1_4_U1_angka_hutang_per_pemasok_sama_dengan_tawaran_kontrabon(klien, kepala_admin, db, siap):
    from services import ap_party_service as aps
    from services import contra_bon_service as cbs
    ditawarkan = sum(a["amount"] for a in (await cbs.available_credits("sup_r14", KSC))["supplier_advances"])
    hp = await aps._credits("sup_r14", KSC)
    assert (ditawarkan, hp["advance"], hp["advance_count"]) == (JT, JT, 1), hp
    assert [x["ref_id"] for x in hp["items"]] == [siap["ump"]]
    r = await klien.get("/api/vendor-bills/payables/by-supplier", headers=kepala_admin, params={"entity_id": KSC})
    baris = next(x for x in r.json()["rows"] if x["supplier_id"] == "sup_r14")
    assert baris["advance"] == JT
    d = (await klien.get("/api/vendor-bills/payables/by-supplier/sup_r14", headers=kepala_admin,
                         params={"entity_id": KSC})).json()
    assert [(c["ref_id"], c["amount"], c["entity_id"]) for c in d["credits"]] == [(siap["ump"], JT, KSC)]
    assert (await aps._credits("sup_r14", KANDA))["advance"] == 0.0
