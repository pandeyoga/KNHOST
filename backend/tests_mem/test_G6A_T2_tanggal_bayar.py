"""G6-A T2 (butir parkir tinjauan akhir G4) — tagihan biaya tidak bisa dibayar sebelum tanggal tagihannya.

Tagihan biaya dijurnal pada TANGGAL TAGIHAN dan tanggal itu boleh maju (perbaikan G4 I-2). Dulu tagihan sewa bertanggal
14 Januari yang dicatat & dibayar 30 November menghasilkan Dr Hutang Biaya 2-1120 di November sebelum Cr-nya ada (saldo
debit hutang sampai Januari). Pilihan (dicatat di laporan): **tanggal bayar ≥ tanggal tagihan** — bukan "tanggal tagihan ≤
hari ini", supaya tanggal tagihan maju yang sudah disetujui tetap bisa dicatat; yang ditolak hanya bayar yang mendahului
hutangnya. Berlaku untuk tagihan biaya (`bill_type="expense"`), langsung maupun lewat kontrabon; sejak G1-I (X1-08) juga tagihan
usaha dan jasa makloon, dinilai dari tanggal jurnal hutangnya (`services/tanggal_hutang.py`).

Hitungan: tagihan Rp 700.000 bertanggal H+20 → bayar hari ini ditolak 409 (tanpa niat bayar/kas/jurnal); bayar bertanggal
H+20 → Dr 2-1120 700.000 / Cr Bank 700.000 pada H+20.
"""
import datetime
import itertools

import pytest

from core_utils import now_iso
from services import config_resolver as resolver

pytestmark = pytest.mark.anyio
KSC = "ent_ksc"
REK = "rek_g6a_t2"
BARIS = [{"description": "Sewa ruang Desember", "expense_account_code": "6-4100", "amount": 700000}]
_n = itertools.count(1)
SIMPAN: dict = {}


def _hari(delta: int) -> str:
    return (datetime.date.fromisoformat(now_iso()[:10]) + datetime.timedelta(days=delta)).isoformat()


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin, db):
    if SIMPAN:
        return SIMPAN
    from services import contra_bon_service as cbs
    await resolver.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=KSC, reason="uji G6-A T2")
    r = await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Sewa G6A T2"})
    assert r.status_code == 200, r.text
    await db.bank_accounts.insert_one({"id": REK, "name": "Bank G6A T2", "entity_id": KSC, "account_type": "bank",
                                       "cash_type": "kas_besar", "is_active": True, "opening_balance": 0})
    await cbs.reasons()
    SIMPAN.update(vid=r.json()["id"], h={**kepala_admin, "X-Entity-Id": KSC})
    return SIMPAN


async def _terposting(klien, s, tgl: str) -> str:
    r = await klien.post("/api/expense-bills", headers=s["h"], json={
        "vendor_id": s["vid"], "supplier_invoice_no": f"INV-G6A-T2-{next(_n)}", "bill_date": tgl, "lines": BARIS,
        "tax_mode": "non_ppn"})
    assert r.status_code == 200, r.text
    r = await klien.post(f"/api/expense-bills/{r.json()['id']}/submit", headers=s["h"])
    assert r.status_code == 200 and r.json()["status"] == "posted", r.text
    return r.json()["id"]


async def _bayar(klien, h, bid, paid_at):
    return await klien.post(f"/api/vendor-bills/{bid}/pay", headers={**h, "Idempotency-Key": f"g6a-t2-{bid}-{paid_at}"},
                            json={"amount": 700000, "paid_at": paid_at, "bank_account_id": REK, "method": "transfer"})


async def test_G6A_T2_U1_bayar_sebelum_tanggal_tagihan_ditolak(klien, db, siap):
    maju = _hari(20)
    bid = await _terposting(klien, siap, maju)
    r = await _bayar(klien, siap["h"], bid, now_iso()[:10])
    assert r.status_code == 409, r.text
    d = str(r.json().get("detail"))
    assert "mendahului" in d and maju in d, d
    assert await db.ap_payment_intents.count_documents({"target_id": bid}) == 0
    assert await db.cash_transactions.count_documents({"ref_id": bid}) == 0
    b = await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
    assert float(b.get("amount_paid") or 0) == 0 and "saga_lock" not in b


async def test_G6A_T2_U2_bayar_pada_tanggal_tagihan_boleh(klien, db, siap):
    maju = _hari(25)
    bid = await _terposting(klien, siap, maju)
    r = await _bayar(klien, siap["h"], bid, maju)
    assert r.status_code == 200, r.text
    kas = await db.cash_transactions.find_one({"ref_type": "vendor_bill", "ref_id": bid}, {"_id": 0})
    assert str(kas["txn_date"])[:10] == maju
    je = await db.journal_entries.find_one({"source_type": "cash_transaction", "source_id": kas["id"]}, {"_id": 0})
    assert str(je["date"])[:10] == maju
    assert any(ln["account_code"] == "2-1120" and ln["debit"] == 700000 for ln in je["lines"])


async def test_G6A_T2_U3_kontrabon_berisi_tagihan_maju_ditolak(klien, db, siap):
    maju = _hari(30)
    bid = await _terposting(klien, siap, maju)
    r = await klien.post("/api/contra-bons", headers=siap["h"], json={
        "supplier_id": siap["vid"], "entity_id": KSC, "bills": [{"bill_id": bid}]})
    assert r.status_code == 200, r.text
    cb = r.json()
    await db.contra_bons.update_one({"id": cb["id"]}, {"$set": {"status": "approved"}})
    r = await klien.post(f"/api/contra-bons/{cb['id']}/pay", headers={**siap["h"], "Idempotency-Key": f"g6a-t2-{cb['id']}"},
                         json={"amount": 700000, "paid_at": now_iso()[:10], "bank_account_id": REK, "method": "transfer"})
    assert r.status_code == 409, r.text
    assert "mendahului" in str(r.json().get("detail"))
    assert await db.cash_transactions.count_documents({"ref_id": cb["id"]}) == 0
    assert (await db.contra_bons.find_one({"id": cb["id"]}, {"_id": 0}))["status"] == "approved"


async def test_G6A_T2_U4_tagihan_usaha_dinilai_dari_tanggal_dibukukan(klien, db, siap):
    """G1-I (temuan X1-08) — dulu tagihan pemasok produk sengaja tidak dinilai (jurnalnya bertanggal saat diposting), jadi
    bisa dibayar mundur sebelum hutangnya ada. Kini dinilai terhadap tanggal dibukukan, bukan tanggal tagihannya (H+3)."""
    from services.book_date import tanggal_buku
    bid, sup = "vb_g6a_t2_usaha", "sup_g6a_t2_usaha"
    await db.suppliers.insert_one({"id": sup, "name": "Pemasok Produk T2", "entity_id": KSC, "status": "active"})
    await db.vendor_bills.insert_one({
        "id": bid, "bill_number": "VB-G6A-T2-U", "entity_id": KSC, "status": "posted", "supplier_id": sup,
        "supplier_name": "Pemasok Produk T2", "grand_total": 700000.0, "amount_paid": 0.0, "payments": [], "po_id": "",
        "bill_date": _hari(3), "posted_at": now_iso(), "created_at": now_iso()})
    r = await _bayar(klien, siap["h"], bid, _hari(-1))
    assert r.status_code == 409 and "mendahului" in r.text, r.text
    r = await _bayar(klien, siap["h"], bid, tanggal_buku())
    assert r.status_code == 200, r.text


async def test_G6A_T2_U5_jurnal_potongan_kontrabon_bertanggal_bayar(klien, db, siap):
    """Putaran perbaikan 1 (probe a1 P1) — potongan berjurnal kontrabon dibukukan pada TANGGAL BAYAR, bukan hari ini.

    Tagihan biaya Rp 700.000 bertanggal H+30, denda pemasok Rp 50.000 → bayar Rp 650.000 bertanggal H+30. Dulu Dr 2-1120
    50.000 / Cr 4-9300 50.000 bertanggal hari ini (mendahului Cr 2-1120 700.000 milik tagihan). Kini ketiga jurnal (tagihan,
    kas, potongan) bertanggal H+30."""
    maju = _hari(30)
    bid = await _terposting(klien, siap, maju)
    r = await klien.post("/api/contra-bons", headers=siap["h"], json={
        "supplier_id": siap["vid"], "entity_id": KSC, "bills": [{"bill_id": bid}]})
    assert r.status_code == 200, r.text
    cb = r.json()
    r = await klien.post(f"/api/contra-bons/{cb['id']}/deductions", headers=siap["h"],
                         json={"kind": "supplier_penalty", "amount": 50_000, "reason_code": "cb_supplier_late"})
    assert r.status_code == 200, r.text
    await db.contra_bons.update_one({"id": cb["id"]}, {"$set": {"status": "approved"}})
    r = await klien.post(f"/api/contra-bons/{cb['id']}/pay",
                         headers={**siap["h"], "Idempotency-Key": f"g6a-t2-u5-{cb['id']}"},
                         json={"amount": 650_000, "paid_at": maju, "bank_account_id": REK, "method": "transfer"})
    assert r.status_code == 200, r.text
    jd = [j async for j in db.journal_entries.find({"source_type": "contra_bon_deduction",
                                                     "source_id": {"$regex": cb["id"]}}, {"_id": 0})]
    assert len(jd) == 1
    assert str(jd[0]["date"])[:10] == maju, jd[0]["date"]
    assert ("2-1120", 50000.0, 0) in {(ln["account_code"], ln["debit"], ln["credit"]) for ln in jd[0]["lines"]}
    kas = await db.cash_transactions.find_one({"ref_type": "contra_bon", "ref_id": cb["id"]}, {"_id": 0, "id": 1})
    jk = await db.journal_entries.find_one({"source_type": "cash_transaction", "source_id": kas["id"]}, {"_id": 0})
    assert str(jk["date"])[:10] == maju
