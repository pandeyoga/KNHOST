"""G6-C T3 (RB-2; `02` §1 P7) — Batalkan pencatatan tagihan biaya dari mutasi.

Rencana `docs/superpowers/plans/2026-11-29-g6-c-tagihan-mutasi-aset.md` Tugas 3. `POST …/catat/batal`:
  * tagihan sudah dibayar dari mutasi → tautan dilepas, pembayaran dibatalkan (kas void + jurnal balik kas), tagihan
    dibatalkan (jurnal balik tagihan), baris kembali belum cocok dan generasinya naik;
  * tagihan menunggu orang kedua → tagihan dibatalkan, baris bebas.
Hitungan (U1): tagihan Rp 900.000 → Dr 6-4100 / Cr 2-1120; bayar Dr 2-1120 / Cr 1-1100; pembalik keduanya →
saldo 2-1120, 1-1100, dan 6-4100 PT uji kembali 0. PT uji `ent_uji_g6ct3` (tanpa transaksi lain).
"""
import itertools

import pytest

from pembantu import buka_periode, pt_uji, saldo_akun, tutup_periode
from services import config_resolver as resolver

pytestmark = pytest.mark.anyio
BA = "ba_g6c_t3"
BASE = "/api/bank-reconciliation/lines"
TGL = "2026-11-12"
_n = itertools.count(1)


@pytest.fixture(scope="module")
async def pt(aplikasi, db, kepala_admin, klien):
    eid = await pt_uji("G6CT3")
    await db.bank_accounts.insert_one({"id": BA, "name": "BCA Biaya T3", "account_type": "bank", "cash_type": "bank",
                                       "bank_name": "BCA", "entity_id": eid, "is_active": True, "status": "active",
                                       "opening_balance": 0})
    await resolver.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=eid, actor="uji",
                             reason="uji G6-C T3")
    r = await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Jasa Kebersihan G6C T3"})
    assert r.status_code == 200, r.text
    return {"id": eid, "h": {**kepala_admin, "X-Entity-Id": eid}, "vid": r.json()["id"]}


async def _baris(db, ent, nominal=900_000) -> str:
    i = next(_n)
    lid = f"stl_g6ct3_{i}"
    await db.bank_statement_lines.insert_one({
        "id": lid, "bank_account_id": BA, "entity_id": ent, "stmt_date": TGL, "amount": float(nominal),
        "direction": "out", "description": f"JASA KEBERSIHAN {i}", "counterparty": "", "ref": "",
        "external_id": f"g6ct3-{i}", "status": "unmatched", "allocations": [], "matched_txn_ids": [],
        "suggestions": [], "match_type": "", "created_at": "2026-11-12T03:00:00+00:00"})
    return lid


def _isi(vid, nominal=900_000):
    return {"jenis": "tagihan_biaya_baru", "tagihan": {
        "vendor_id": vid, "tax_mode": "non_ppn", "ppn_amount": 0,
        "lines": [{"description": "Jasa kebersihan", "expense_account_code": "6-4100", "amount": nominal}]}}


async def _line(db, lid):
    return await db.bank_statement_lines.find_one({"id": lid}, {"_id": 0})


async def test_G6C_T3_U1_lunas_dibatalkan_semua_dibalik(klien, db, pt):
    lid = await _baris(db, pt["id"])
    assert (await klien.post(f"{BASE}/{lid}/catat", headers=pt["h"], json=_isi(pt["vid"]))).status_code == 200
    ln = await _line(db, lid)
    bid, kas_id = ln["dari_mutasi"]["doc_id"], ln["dari_mutasi"]["cash_txn_id"]
    r = await klien.post(f"{BASE}/{lid}/catat/batal", headers=pt["h"], json={"reason": "salah pemasok tagihan"})
    assert r.status_code == 200, r.text
    b = await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
    assert b["status"] == "cancelled" and b["amount_paid"] == 0 and b["payments"][0]["voided"] is True
    kas = await db.cash_transactions.find_one({"id": kas_id}, {"_id": 0})
    assert kas["status"] == "void" and kas["void_journal_entry_id"]
    assert await db.journal_entries.count_documents({"source_type": "vendor_bill_reversal", "source_id": bid}) == 1
    for kode in ("2-1120", "1-1100", "6-4100"):
        assert round(await saldo_akun(kode, pt["id"]), 2) == 0, kode
    ln = await _line(db, lid)
    assert ln["status"] == "unmatched" and not ln.get("dari_mutasi") and ln["catat_riwayat"][-1]["doc_id"] == bid
    r = await klien.post(f"{BASE}/{lid}/catat", headers=pt["h"], json=_isi(pt["vid"]))
    assert r.status_code == 200, r.text
    assert (await _line(db, lid))["dari_mutasi"]["doc_id"] != bid


async def test_G6C_T3_U2_menunggu_dibatalkan(klien, db, pt):
    lid = await _baris(db, pt["id"], nominal=2_000_000)
    r = await klien.post(f"{BASE}/{lid}/catat", headers=pt["h"], json=_isi(pt["vid"], nominal=2_000_000))
    assert r.status_code == 200 and r.json()["hasil"] == "diajukan", r.text
    bid = (await _line(db, lid))["dari_mutasi"]["doc_id"]
    r = await klien.post(f"{BASE}/{lid}/catat/batal", headers=pt["h"], json={"reason": "tidak jadi diajukan"})
    assert r.status_code == 200, r.text
    assert (await db.vendor_bills.find_one({"id": bid}))["status"] == "cancelled"
    ln = await _line(db, lid)
    assert ln["status"] == "unmatched" and not ln.get("dari_mutasi")


async def test_G6C_T3_U3_izin_batal(klien, db, pt, akun, sesi, peran_tanpa_acuan):
    lid = await _baris(db, pt["id"])
    assert (await klien.post(f"{BASE}/{lid}/catat", headers=pt["h"], json=_isi(pt["vid"]))).status_code == 200
    rid = await peran_tanpa_acuan({"cash": ["view"], "expense_bill": ["view", "create", "update"]},
                                  label="G6C T3 tanpa bayar")
    h = await sesi(await akun(rid, entitas=(pt["id"],)), entitas=pt["id"])
    r = await klien.post(f"{BASE}/{lid}/catat/batal", headers=h, json={"reason": "uji izin batal"})
    assert r.status_code == 403, r.text
    assert (await _line(db, lid))["status"] == "matched"
    rid = await peran_tanpa_acuan({"cash": ["view"], "expense_bill": ["view", "create", "update", "pay"]},
                                  label="G6C T3 tagihan biaya")
    h = await sesi(await akun(rid, entitas=(pt["id"],)), entitas=pt["id"])
    r = await klien.post(f"{BASE}/{lid}/catat/batal", headers=h, json={"reason": "uji izin batal lengkap"})
    assert r.status_code == 200, r.text


async def test_G6C_T3_U4_periode_tertutup_409_tautan_tetap(klien, db, pt):
    lid = await _baris(db, pt["id"])
    assert (await klien.post(f"{BASE}/{lid}/catat", headers=pt["h"], json=_isi(pt["vid"]))).status_code == 200
    bid = (await _line(db, lid))["dari_mutasi"]["doc_id"]
    tutup = await tutup_periode(pt["id"], "2026-11")
    try:
        r = await klien.post(f"{BASE}/{lid}/catat/batal", headers=pt["h"], json={"reason": "periode sudah ditutup"})
        assert r.status_code == 409, r.text
    finally:
        await buka_periode(tutup["id"])
    assert (await _line(db, lid))["status"] == "matched"
    assert (await db.vendor_bills.find_one({"id": bid}))["status"] == "paid"
