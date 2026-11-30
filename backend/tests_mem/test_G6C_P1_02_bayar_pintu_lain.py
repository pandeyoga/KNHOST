"""G6-C putaran perbaikan 1, butir 2 (Important T1) — tagihan biaya yang lahir dari baris mutasi ("dibayar dari mutasi
ini") TIDAK bisa dibayar lewat Bayar pemasok dari sumber lain; 409 menunjuk mutasinya. Catat ulang memberi pesan yang
tepat menurut keadaan tagihannya.

Diangkat dari probe peninjau `probe-c1` C: tagihan dari mutasi (di atas batas dua orang) disetujui saat rekening mutasi
nonaktif → bayar-dari-mutasi gagal → tagihan `posted` belum dibayar. Dulu Bayar pemasok dari rekening lain → 200 `paid`
dan baris mutasi tertahan selamanya.
"""
import itertools

import pytest

from pembantu import pt_uji
from services import config_resolver as resolver

pytestmark = pytest.mark.anyio
BA, BB = "ba_g6c_p102", "ba_g6c_p102_lain"
BASE = "/api/bank-reconciliation/lines"
TGL = "2026-11-10"
_n = itertools.count(1)


@pytest.fixture(scope="module")
async def pt(aplikasi, db, kepala_admin, klien, akun, sesi, peran_tanpa_acuan):
    eid = await pt_uji("G6CP102")
    for bid, nama in ((BA, "BCA P2"), (BB, "Mandiri P2")):
        await db.bank_accounts.insert_one({"id": bid, "name": nama, "account_type": "bank", "cash_type": "bank",
                                           "bank_name": nama, "entity_id": eid, "is_active": True, "status": "active",
                                           "opening_balance": 0})
    await resolver.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=eid, actor="uji",
                             reason="uji G6-C P2")
    r = await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Sewa Ruko G6C P2"})
    assert r.status_code == 200, r.text
    rid = await peran_tanpa_acuan({"cash": ["view"], "expense_bill": ["view", "create", "update", "approve", "reject",
                                                                      "pay"]}, label="G6C P2 staf")
    ua, uc = await akun(rid, entitas=(eid,)), await akun(rid, entitas=(eid,))
    return {"id": eid, "vid": r.json()["id"], "h": {**kepala_admin, "X-Entity-Id": eid},
            "a": await sesi(ua, entitas=eid), "c": await sesi(uc, entitas=eid)}


def _isi(vid, nominal=3_000_000):
    return {"jenis": "tagihan_biaya_baru", "tagihan": {
        "vendor_id": vid, "tax_mode": "non_ppn", "ppn_amount": 0,
        "lines": [{"description": "Sewa ruko", "expense_account_code": "6-4100", "amount": nominal}]}}


async def _baris(db, ent, nominal=3_000_000):
    i = next(_n)
    lid = f"stl_g6cp102_{i}"
    await db.bank_statement_lines.insert_one({
        "id": lid, "bank_account_id": BA, "entity_id": ent, "stmt_date": TGL, "amount": float(nominal),
        "direction": "out", "description": f"SEWA RUKO {i}", "counterparty": "", "ref": "", "external_id": f"p102-{i}",
        "status": "unmatched", "allocations": [], "matched_txn_ids": [], "suggestions": [], "match_type": "",
        "created_at": "2026-11-10T03:00:00+00:00"})
    return lid


async def _tagihan_terposting_belum_bayar(klien, db, pt):
    lid = await _baris(db, pt["id"])
    r = await klien.post(f"{BASE}/{lid}/catat", headers=pt["a"], json=_isi(pt["vid"]))
    assert r.status_code == 200 and r.json()["hasil"] == "diajukan", r.text
    bid = (await db.bank_statement_lines.find_one({"id": lid}))["dari_mutasi"]["doc_id"]
    await db.bank_accounts.update_one({"id": BA}, {"$set": {"is_active": False, "status": "inactive"}})
    try:
        r = await klien.post(f"/api/expense-bills/{bid}/approve", headers=pt["c"])
        assert r.status_code == 200 and r.json()["status"] == "posted", r.text
    finally:
        await db.bank_accounts.update_one({"id": BA}, {"$set": {"is_active": True, "status": "active"}})
    return lid, bid


async def test_G6C_P1_02_U1_bayar_dari_sumber_lain_ditolak(klien, db, pt):
    lid, bid = await _tagihan_terposting_belum_bayar(klien, db, pt)
    r = await klien.post(f"/api/vendor-bills/{bid}/pay", headers={**pt["h"], "Idempotency-Key": "g6cp102-u1"}, json={
        "amount": 3_000_000, "paid_at": TGL, "bank_account_id": BB, "method": "transfer"})
    assert r.status_code == 409, r.text
    d = str(r.json()["detail"])
    assert "mutasi" in d and "Rekonsiliasi" in d, d
    assert await db.cash_transactions.count_documents({"ref_id": bid}) == 0
    # dari baris mutasinya sendiri (Catat dari mutasi) tetap bisa
    r = await klien.post(f"{BASE}/{lid}/catat", headers=pt["a"], json=_isi(pt["vid"]))
    assert r.status_code == 200 and r.json()["hasil"] == "dicatat", r.text
    b = await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
    assert b["status"] == "paid" and (await db.bank_statement_lines.find_one({"id": lid}))["status"] == "matched"


async def test_G6C_P1_02_U2_pesan_catat_ulang_tepat(klien, db, pt):
    lid, bid = await _tagihan_terposting_belum_bayar(klien, db, pt)
    # FIXTURE — keadaan data lama: tagihan sudah lunas dari pembayaran lain (bukan dari baris ini)
    await db.vendor_bills.update_one({"id": bid}, {"$set": {"status": "paid", "amount_paid": 3_000_000.0,
                                                            "payments": [{"id": "pay_lain", "amount": 3_000_000.0,
                                                                          "payment_intent_id": "apint_lain"}]}})
    r = await klien.post(f"{BASE}/{lid}/catat", headers=pt["a"], json=_isi(pt["vid"]))
    assert r.status_code == 409, r.text
    d = r.json()["detail"]
    assert "sumber lain" in d and "belum terposting" not in d, d
