"""G3-E1 (RB-1) Tugas 6 — setoran PPh 21 / BPJS dari baris mutasi (dokumen penggajian PK-22 `hr_statutory_remittances`).

Baris keluar + jenis (BPJS / PPh 21) + masa → setoran ber-id tetap dari id baris → kas keluar Dr hutang PPh 21/BPJS /
Cr bank → baris tertaut. Melebihi sisa kewajiban masa → 400 tanpa tulisan. Batal = tautan dilepas + setoran dibatalkan.
"""
import itertools

import pytest

from pembantu import pt_uji

pytestmark = pytest.mark.anyio
BA = "ba_g3e1_t6"
BASE = "/api/bank-reconciliation/lines"
_n = itertools.count(1)


@pytest.fixture(scope="module")
async def pt(aplikasi, db, kepala_admin):
    eid = await pt_uji("G3E16")
    await db.bank_accounts.insert_one({"id": BA, "name": "BCA Gaji", "account_type": "bank", "cash_type": "bank",
                                       "bank_name": "BCA", "entity_id": eid, "is_active": True, "status": "active",
                                       "opening_balance": 0})
    await db.hr_payroll_runs.insert_one({"id": "pr_g3e16_okt", "entity_id": eid, "period": "2026-10",
                                         "status": "posted", "totals": {"pph21": 300_000, "bpjs_emp": 100_000,
                                                                        "bpjs_er": 200_000}})
    return {"id": eid, "h": {**kepala_admin, "X-Entity-Id": eid}}


async def _baris(db, ent, nominal) -> str:
    i = next(_n)
    lid = f"stl_g3e1t6_{i}"
    await db.bank_statement_lines.insert_one({
        "id": lid, "bank_account_id": BA, "entity_id": ent, "stmt_date": "2026-11-10", "amount": float(nominal),
        "direction": "out", "description": f"setor kewajiban gaji {i}", "counterparty": "", "ref": "",
        "external_id": f"g3e1t6-{i}", "status": "unmatched", "allocations": [], "matched_txn_ids": [],
        "suggestions": [], "match_type": "", "created_at": "2026-11-10T03:00:00+00:00"})
    return lid


async def _line(db, lid):
    return await db.bank_statement_lines.find_one({"id": lid}, {"_id": 0})


async def _catat(klien, h, lid, **isi):
    return await klien.post(f"{BASE}/{lid}/catat", headers=h,
                            json={"jenis": "setor_gaji", "gaji_jenis": "pph21", "masa": "2026-10", **isi})


async def test_G3E1_T6_U1_setor_pph21_tertaut(klien, db, pt):
    lid = await _baris(db, pt["id"], 300_000)
    r = await _catat(klien, pt["h"], lid, referensi="BPN-01")
    assert r.status_code == 200 and r.json()["hasil"] == "dicatat", r.text
    ln = await _line(db, lid)
    d = await db.hr_statutory_remittances.find_one({"id": ln["dari_mutasi"]["doc_id"]}, {"_id": 0})
    assert (d["status"], d["kind"], d["period"], d["amount"], d["paid_date"], d["account_id"], d["reference"]) == (
        "done", "pph21", "2026-10", 300_000, "2026-11-10", BA, "BPN-01")
    je = await db.journal_entries.find_one({"source_type": "cash_transaction", "source_id": d["cash_txn_id"],
                                            "status": {"$ne": "void"}}, {"_id": 0})
    assert {(x["account_code"], x["debit"], x["credit"]) for x in je["lines"]} == {
        ("2-1800", 300_000.0, 0.0), ("1-1100", 0.0, 300_000.0)}
    assert ln["status"] == "matched" and ln["allocations"] == [{"txn_id": d["cash_txn_id"], "amount": 300_000.0}]


async def test_G3E1_T6_U2_melebihi_sisa_tanpa_tulisan(klien, db, pt):
    lid = await _baris(db, pt["id"], 350_000)
    n = await db.hr_statutory_remittances.count_documents({})
    r = await _catat(klien, pt["h"], lid, gaji_jenis="bpjs")
    assert r.status_code == 400 and "melebihi sisa" in r.json()["detail"], r.text
    for isi in ({"gaji_jenis": "thr"}, {"masa": "Okt"}):
        assert (await _catat(klien, pt["h"], lid, **isi)).status_code == 400
    assert await db.hr_statutory_remittances.count_documents({}) == n
    assert "saga_lock" not in await _line(db, lid)


async def test_G3E1_T6_U3_batal(klien, db, pt):
    lid = await _baris(db, pt["id"], 250_000)
    assert (await _catat(klien, pt["h"], lid, gaji_jenis="bpjs")).status_code == 200
    rid = (await _line(db, lid))["dari_mutasi"]["doc_id"]
    r = await klien.post(f"{BASE}/{lid}/catat/batal", headers=pt["h"], json={"reason": "salah jenis setoran"})
    assert r.status_code == 200, r.text
    d = await db.hr_statutory_remittances.find_one({"id": rid}, {"_id": 0})
    assert d["status"] == "void" and d["void_journal_id"]
    ln = await _line(db, lid)
    assert ln["status"] == "unmatched" and not ln.get("dari_mutasi")


async def test_G3E1_T6_U5_jurnal_gagal_lalu_ulang_dari_baris(klien, db, pt, paksa_jurnal_gagal):
    lid = await _baris(db, pt["id"], 50_000)
    async with paksa_jurnal_gagal("sisip", entity_id=pt["id"], source_type="cash_transaction", kali=1):
        r = await _catat(klien, pt["h"], lid, gaji_jenis="bpjs")
    assert r.status_code == 409 and "jurnalnya gagal" in r.text, r.text
    ln = await _line(db, lid)
    assert ln["status"] == "unmatched" and ln["dari_mutasi"]["status"] == "proses"
    rid = ln["dari_mutasi"]["doc_id"]
    assert (await db.hr_statutory_remittances.find_one({"id": rid}))["gl_status"] == "failed"
    r = await _catat(klien, pt["h"], lid, gaji_jenis="bpjs")
    assert r.status_code == 200, r.text
    d = await db.hr_statutory_remittances.find_one({"id": rid}, {"_id": 0})
    assert d["status"] == "done" and (await _line(db, lid))["status"] == "matched"
    assert await db.cash_transactions.count_documents({"ref_type": "statutory_remittance", "ref_id": rid}) == 1


async def test_G3E1_T6_U4_izin_payroll_pay(klien, db, pt, akun, sesi, peran_tanpa_acuan):
    rid = await peran_tanpa_acuan({"cash": ["view", "create"]})
    h = await sesi(await akun(rid, entitas=(pt["id"],)), entitas=pt["id"])
    lid = await _baris(db, pt["id"], 10_000)
    assert (await _catat(klien, h, lid, gaji_jenis="bpjs")).status_code == 403
    rid2 = await peran_tanpa_acuan({"cash": ["view", "create"], "payroll": ["pay"]})
    h2 = await sesi(await akun(rid2, entitas=(pt["id"],)), entitas=pt["id"])
    assert (await _catat(klien, h2, lid, gaji_jenis="bpjs")).status_code == 200



# ── Perbaikan putaran 1 (Minor 6) — gagal di tiap langkah + ulang dari Posting Gagal + Manajer kosong ────────────────
async def test_G3E1_T6_U6_periode_tertutup_akun_nonaktif_tanpa_tulisan(klien, db, pt):
    from pembantu import aktifkan_akun, nonaktifkan_akun, tutup_periode
    lid = await _baris(db, pt["id"], 10_000)
    n = await db.hr_statutory_remittances.count_documents({})
    c = await tutup_periode(pt["id"], "2026-11")
    try:
        assert (await _catat(klien, pt["h"], lid, gaji_jenis="bpjs")).status_code == 409
    finally:
        await db.period_closings.delete_one({"id": c["id"]})
    await nonaktifkan_akun(pt["id"], "2-1700")
    try:
        assert (await _catat(klien, pt["h"], lid, gaji_jenis="bpjs")).status_code == 400
    finally:
        await aktifkan_akun(pt["id"], "2-1700")
    assert await db.hr_statutory_remittances.count_documents({}) == n
    ln = await _line(db, lid)
    assert ln["status"] == "unmatched" and "saga_lock" not in ln and not ln.get("dari_mutasi")


async def test_G3E1_T6_U7_ulang_dari_posting_gagal_menautkan(klien, db, pt, paksa_jurnal_gagal):
    lid = await _baris(db, pt["id"], 9_000)
    async with paksa_jurnal_gagal("sisip", entity_id=pt["id"], source_type="cash_transaction", kali=1):
        assert (await _catat(klien, pt["h"], lid, gaji_jenis="bpjs")).status_code == 409
    rid = (await _line(db, lid))["dari_mutasi"]["doc_id"]
    kas = await db.cash_transactions.find_one({"ref_type": "statutory_remittance", "ref_id": rid}, {"_id": 0})
    r = await klien.post(f"/api/finance/posting-failures/cash_transaction/{kas['id']}/retry", headers=pt["h"])
    assert r.status_code == 200, r.text
    assert (await db.hr_statutory_remittances.find_one({"id": rid}))["status"] == "done"
    ln = await _line(db, lid)
    assert ln["status"] == "matched" and ln["dari_mutasi"]["status"] == "tertaut"


async def test_G3E1_T6_U8_manajer_kosong_403(klien, db, pt, akun, sesi, peran_manajer_kosong):
    h = await sesi(await akun(await peran_manajer_kosong(), entitas=(pt["id"],)), entitas=pt["id"])
    lid = await _baris(db, pt["id"], 8_000)
    assert (await _catat(klien, h, lid, gaji_jenis="bpjs")).status_code == 403



# ── Perbaikan putaran 2 (N-1) — setoran gaji yang di-void di menunya melepas penanda baris ────────────────────────────
async def test_G3E1_T6_U9_void_di_menu_melepas_penanda(klien, db, pt):
    from services import hr_remittance_service as hrr
    doc = await hrr.create_remittance(pt["id"], {"kind": "bpjs", "period": "2026-10", "amount": 1_000,
                                                 "paid_date": "2026-11-10", "account_id": BA, "cash_type": "kas_besar"},
                                      {"id": "uji", "name": "uji"}, idem_key="uji-g3e1-t6-u9")
    lid = await _baris(db, pt["id"], 1_000)
    await db.bank_statement_lines.update_one({"id": lid}, {"$set": {"dari_mutasi": {
        "jenis": "setor_gaji", "label": "Setoran gaji", "doc_type": "statutory_remittance", "doc_id": doc["id"],
        "doc_number": doc["number"], "status": "proses"}}})
    assert (await klien.post(f"{BASE}/{lid}/ignore", headers=pt["h"], json={"note": ""})).status_code == 409
    await hrr.void_remittance(doc["id"], {"id": "uji", "name": "uji"}, "salah catat setoran")
    assert not (await _line(db, lid)).get("dari_mutasi")
    assert (await klien.post(f"{BASE}/{lid}/ignore", headers=pt["h"], json={"note": ""})).status_code == 200
