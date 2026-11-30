"""G6-C putaran perbaikan 1, butir 4 (Important T2, wewenang) — kas & jurnal dari mutasi hanya terbit atas nama aktor
yang memegang izin bayar tagihan biaya DAN izin catat mutasi (`bank_line_booking_service.IZIN["tagihan_biaya_baru"]`).
Pengaju (ulang) tanpa izin itu → tagihan berhenti di "disetujui, menunggu bayar dari mutasi"; pemegang izin
menyelesaikannya dari Rekonsiliasi (Catat dari mutasi di baris yang sama).

Diangkat dari probe peninjau `probe-c1` E: peran {expense_bill: view, create, update} mengajukan ulang tagihan dari mutasi
yang ditolak → dulu 200 `paid`, `payments[0].paid_by` = pengguna tanpa izin bayar, baris `matched`.
"""
import itertools

import pytest

from pembantu import pt_uji
from services import config_resolver as resolver

pytestmark = pytest.mark.anyio
BA = "ba_g6c_p104"
BASE = "/api/bank-reconciliation/lines"
TGL = "2026-11-10"
_n = itertools.count(1)


@pytest.fixture(scope="module")
async def pt(aplikasi, db, kepala_admin, klien, akun, sesi, peran_tanpa_acuan):
    eid = await pt_uji("G6CP104")
    await db.bank_accounts.insert_one({"id": BA, "name": "BCA P4", "account_type": "bank", "cash_type": "bank",
                                       "bank_name": "BCA", "entity_id": eid, "is_active": True, "status": "active",
                                       "opening_balance": 0})
    await resolver.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=eid, actor="uji",
                             reason="uji G6-C P4")
    r = await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Sewa Ruko G6C P4"})
    assert r.status_code == 200, r.text
    penuh = await peran_tanpa_acuan({"cash": ["view"], "expense_bill": ["view", "create", "update", "approve", "reject",
                                                                        "pay"]}, label="G6C P4 penuh")
    tanpa = await peran_tanpa_acuan({"expense_bill": ["view", "create", "update"]}, label="G6C P4 tanpa bayar")
    ua, uc, ub = (await akun(penuh, entitas=(eid,)), await akun(penuh, entitas=(eid,)),
                  await akun(tanpa, entitas=(eid,)))
    return {"id": eid, "vid": r.json()["id"], "h": {**kepala_admin, "X-Entity-Id": eid}, "tanpa": tanpa,
            "ua": ua, "uc": uc, "ub": ub, "a": await sesi(ua, entitas=eid), "c": await sesi(uc, entitas=eid),
            "b": await sesi(ub, entitas=eid)}


async def _batas(eid, nominal):
    await resolver.set_value("kontrol.tagihan_biaya.batas_nominal", nominal, scope_type="entity", scope_id=eid,
                             actor="uji", reason="uji G6-C P4")


def _isi(vid, nominal=3_000_000):
    return {"jenis": "tagihan_biaya_baru", "tagihan": {
        "vendor_id": vid, "tax_mode": "non_ppn", "ppn_amount": 0,
        "lines": [{"description": "Sewa ruko", "expense_account_code": "6-4100", "amount": nominal}]}}


async def _baris(db, ent, nominal=3_000_000):
    i = next(_n)
    lid = f"stl_g6cp104_{i}"
    await db.bank_statement_lines.insert_one({
        "id": lid, "bank_account_id": BA, "entity_id": ent, "stmt_date": TGL, "amount": float(nominal),
        "direction": "out", "description": f"SEWA RUKO {i}", "counterparty": "", "ref": "", "external_id": f"p104-{i}",
        "status": "unmatched", "allocations": [], "matched_txn_ids": [], "suggestions": [], "match_type": "",
        "created_at": "2026-11-10T03:00:00+00:00"})
    return lid


async def _menunggu_pembayar(db, klien, pt, lid, bid):
    b = await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
    assert b["status"] == "posted" and not b.get("payments"), b.get("payments")
    assert b["dari_mutasi"]["bayar_status"] == "menunggu_pembayar", b["dari_mutasi"]
    assert b["timeline"][-1]["event"] == "payment_from_line_waiting", b["timeline"][-2:]
    assert "Rekonsiliasi" in b["timeline"][-1]["note"]
    assert await db.cash_transactions.count_documents({"ref_id": bid}) == 0
    ln = await db.bank_statement_lines.find_one({"id": lid}, {"_id": 0})
    assert ln["status"] == "unmatched" and ln["dari_mutasi"]["status"] == "proses", ln.get("dari_mutasi")
    assert ln["dari_mutasi"].get("menunggu_bayar") is True
    # bukan kegagalan jurnal → tidak di Posting Gagal; baris tetap tertahan dari pencocokan lain
    r = await klien.get("/api/finance/posting-failures", headers=pt["h"], params={"kind": "vendor_bill_bayar_mutasi"})
    assert not [x for x in r.json()["items"] if x["id"] == bid]
    from services import bank_recon_service as brs
    assert "menunggu dibayar" in await brs.alasan_tertahan(ln)


async def _diselesaikan(db, klien, pt, lid, bid, sesi_pemegang, nama):
    r = await klien.post(f"{BASE}/{lid}/catat", headers=sesi_pemegang, json=_isi(pt["vid"]))
    assert r.status_code == 200 and r.json()["hasil"] == "dicatat", r.text
    b = await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
    assert b["status"] == "paid" and [p["paid_by"] for p in b["payments"]] == [nama]
    assert b["dari_mutasi"]["bayar_status"] == "done"
    ln = await db.bank_statement_lines.find_one({"id": lid}, {"_id": 0})
    assert ln["status"] == "matched" and not ln["dari_mutasi"].get("menunggu_bayar")


async def test_G6C_P1_04_U1_ajukan_ulang_tanpa_izin_bayar_berhenti(klien, db, pt):
    await _batas(pt["id"], 1_000_000)
    lid = await _baris(db, pt["id"])
    r = await klien.post(f"{BASE}/{lid}/catat", headers=pt["a"], json=_isi(pt["vid"]))
    assert r.status_code == 200 and r.json()["hasil"] == "diajukan", r.text
    bid = (await db.bank_statement_lines.find_one({"id": lid}))["dari_mutasi"]["doc_id"]
    r = await klien.post(f"/api/expense-bills/{bid}/reject", headers=pt["c"], json={"notes": "nomor faktur kurang"})
    assert r.status_code == 200, r.text
    await _batas(pt["id"], 5_000_000)
    r = await klien.post(f"/api/expense-bills/{bid}/submit", headers=pt["b"])
    assert r.status_code == 200 and r.json()["status"] == "posted", r.text
    await _menunggu_pembayar(db, klien, pt, lid, bid)
    # pengaju tanpa izin bayar tidak bisa menyelesaikannya dari baris
    r = await klien.post(f"{BASE}/{lid}/catat", headers=pt["b"], json=_isi(pt["vid"]))
    assert r.status_code == 403, r.text
    await _diselesaikan(db, klien, pt, lid, bid, pt["a"], pt["ua"]["name"])


async def test_G6C_P1_04_U2_pengaju_kehilangan_izin_sebelum_disetujui(klien, db, pt):
    await _batas(pt["id"], 1_000_000)
    lid = await _baris(db, pt["id"])
    r = await klien.post(f"{BASE}/{lid}/catat", headers=pt["a"], json=_isi(pt["vid"]))
    assert r.status_code == 200 and r.json()["hasil"] == "diajukan", r.text
    bid = (await db.bank_statement_lines.find_one({"id": lid}))["dari_mutasi"]["doc_id"]
    peran_lama = (await db.users.find_one({"id": pt["ua"]["id"]}))["role"]
    await db.users.update_one({"id": pt["ua"]["id"]}, {"$set": {"role": pt["tanpa"]}})
    try:
        r = await klien.post(f"/api/expense-bills/{bid}/approve", headers=pt["c"])
        assert r.status_code == 200 and r.json()["status"] == "posted", r.text
    finally:
        await db.users.update_one({"id": pt["ua"]["id"]}, {"$set": {"role": peran_lama}})
    await _menunggu_pembayar(db, klien, pt, lid, bid)
    await _diselesaikan(db, klien, pt, lid, bid, pt["c"], pt["uc"]["name"])
