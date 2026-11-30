"""G6-C putaran perbaikan 1, butir 3 (Important T2) — kait "bayar dari mutasi" yang gagal SESUDAH tagihan terposting
tercatat di linimasa tagihan, tampil di Posting Gagal, dan bisa diulang dari sana (jalur ulang = kait yang sama, kunci
niat tetap dari baris → tidak menggandakan kas).

Diangkat dari probe peninjau `probe-c1` C: tagihan dari mutasi disetujui saat rekening mutasi nonaktif → bayar-kait gagal
→ linimasa tagihan berakhir di `posted` tanpa catatan apa pun, tidak ada entri Posting Gagal.
"""
import itertools

import pytest

from pembantu import pt_uji
from services import config_resolver as resolver

pytestmark = pytest.mark.anyio
BA = "ba_g6c_p103"
BASE = "/api/bank-reconciliation/lines"
PG = "/api/finance/posting-failures"
JENIS = "vendor_bill_bayar_mutasi"
TGL = "2026-11-10"
_n = itertools.count(1)


@pytest.fixture(scope="module")
async def pt(aplikasi, db, kepala_admin, klien, akun, sesi, peran_tanpa_acuan):
    eid = await pt_uji("G6CP103")
    await db.bank_accounts.insert_one({"id": BA, "name": "BCA P3", "account_type": "bank", "cash_type": "bank",
                                       "bank_name": "BCA", "entity_id": eid, "is_active": True, "status": "active",
                                       "opening_balance": 0})
    await resolver.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=eid, actor="uji",
                             reason="uji G6-C P3")
    r = await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Sewa Ruko G6C P3"})
    assert r.status_code == 200, r.text
    rid = await peran_tanpa_acuan({"cash": ["view"], "expense_bill": ["view", "create", "update", "approve", "reject",
                                                                      "pay"]}, label="G6C P3 staf")
    ua, uc = await akun(rid, entitas=(eid,)), await akun(rid, entitas=(eid,))
    return {"id": eid, "vid": r.json()["id"], "h": {**kepala_admin, "X-Entity-Id": eid},
            "a": await sesi(ua, entitas=eid), "c": await sesi(uc, entitas=eid)}


def _isi(vid, nominal=3_000_000):
    return {"jenis": "tagihan_biaya_baru", "tagihan": {
        "vendor_id": vid, "tax_mode": "non_ppn", "ppn_amount": 0,
        "lines": [{"description": "Sewa ruko", "expense_account_code": "6-4100", "amount": nominal}]}}


async def _baris(db, ent, nominal=3_000_000):
    i = next(_n)
    lid = f"stl_g6cp103_{i}"
    await db.bank_statement_lines.insert_one({
        "id": lid, "bank_account_id": BA, "entity_id": ent, "stmt_date": TGL, "amount": float(nominal),
        "direction": "out", "description": f"SEWA RUKO {i}", "counterparty": "", "ref": "", "external_id": f"p103-{i}",
        "status": "unmatched", "allocations": [], "matched_txn_ids": [], "suggestions": [], "match_type": "",
        "created_at": "2026-11-10T03:00:00+00:00"})
    return lid


async def _rekening(db, aktif):
    await db.bank_accounts.update_one({"id": BA}, {"$set": {"is_active": aktif,
                                                            "status": "active" if aktif else "inactive"}})


async def test_G6C_P1_03_U1_kait_gagal_tercatat_dan_diulang(klien, db, pt):
    lid = await _baris(db, pt["id"])
    r = await klien.post(f"{BASE}/{lid}/catat", headers=pt["a"], json=_isi(pt["vid"]))
    assert r.status_code == 200 and r.json()["hasil"] == "diajukan", r.text
    bid = (await db.bank_statement_lines.find_one({"id": lid}))["dari_mutasi"]["doc_id"]
    await _rekening(db, False)
    try:
        r = await klien.post(f"/api/expense-bills/{bid}/approve", headers=pt["c"])
        assert r.status_code == 200 and r.json()["status"] == "posted", r.text
    finally:
        await _rekening(db, True)
    b = await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
    # linimasa tagihan memuat kegagalannya (bukan hanya penanda baris)
    akhir = b["timeline"][-1]
    assert akhir["event"] == "payment_from_line_failed", b["timeline"][-2:]
    assert akhir["note"] and "Posting Gagal" in akhir["note"], akhir
    assert b["dari_mutasi"]["bayar_status"] == "failed" and b["dari_mutasi"]["bayar_error"]
    # tampil di Posting Gagal
    r = await klien.get(PG, headers=pt["h"], params={"kind": JENIS})
    assert r.status_code == 200, r.text
    baris = [x for x in r.json()["items"] if x["id"] == bid]
    assert baris and baris[0]["amount"] == 3_000_000 and baris[0]["link"].get("number"), r.json()
    assert r.json()["counts"][JENIS] >= 1
    # ulang dari Posting Gagal: rekening kini aktif → dibayar dari baris, baris tertaut, tanda gagal hilang
    r = await klien.post(f"{PG}/{JENIS}/{bid}/retry", headers=pt["h"])
    assert r.status_code == 200, r.text
    b = await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
    assert b["status"] == "paid" and b["dari_mutasi"]["bayar_status"] == "done", b.get("dari_mutasi")
    ln = await db.bank_statement_lines.find_one({"id": lid}, {"_id": 0})
    assert ln["status"] == "matched" and "saga_lock" not in ln
    assert await db.cash_transactions.count_documents({"ref_id": bid, "status": {"$ne": "void"}}) == 1
    r = await klien.get(PG, headers=pt["h"], params={"kind": JENIS})
    assert not [x for x in r.json()["items"] if x["id"] == bid]
    # ulang kedua → dokumen sudah tidak gagal (404), kas tidak bertambah
    r = await klien.post(f"{PG}/{JENIS}/{bid}/retry", headers=pt["h"])
    assert r.status_code == 404, r.text
    assert await db.cash_transactions.count_documents({"ref_id": bid, "status": {"$ne": "void"}}) == 1


async def test_G6C_P1_03_U2_ulang_masih_gagal_409_tanpa_kas(klien, db, pt):
    lid = await _baris(db, pt["id"])
    r = await klien.post(f"{BASE}/{lid}/catat", headers=pt["a"], json=_isi(pt["vid"]))
    assert r.status_code == 200 and r.json()["hasil"] == "diajukan", r.text
    bid = (await db.bank_statement_lines.find_one({"id": lid}))["dari_mutasi"]["doc_id"]
    await _rekening(db, False)
    try:
        r = await klien.post(f"/api/expense-bills/{bid}/approve", headers=pt["c"])
        assert r.status_code == 200, r.text
        r = await klien.post(f"{PG}/{JENIS}/{bid}/retry", headers=pt["h"])
        assert r.status_code == 409 and "Posting masih gagal" in r.json()["detail"], r.text
    finally:
        await _rekening(db, True)
    b = await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
    assert b["status"] == "posted" and b["dari_mutasi"]["bayar_status"] == "failed"
    assert await db.cash_transactions.count_documents({"ref_id": bid}) == 0
    ln = await db.bank_statement_lines.find_one({"id": lid}, {"_id": 0})
    assert ln["status"] == "unmatched" and "saga_lock" not in ln
    # dibatalkan dari baris → tidak lagi di Posting Gagal
    r = await klien.post(f"{BASE}/{lid}/catat/batal", headers=pt["a"], json={"reason": "salah pemasok, catat ulang"})
    assert r.status_code == 200, r.text
    r = await klien.get(PG, headers=pt["h"], params={"kind": JENIS})
    assert not [x for x in r.json()["items"] if x["id"] == bid]
