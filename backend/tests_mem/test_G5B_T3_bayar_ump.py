"""G5-B T3 (E7 + VB-4; kontrak posting `02` §1) — bayar Uang Muka Pemasok: kas keluar + jurnal Dr akun uang muka per jenis
hutang / Cr kas.

Alur lewat API. Fixture disisipkan langsung (dicatat sebagai fixture): pemasok produk `sup_g5b3`, rekening `rek_g5b3`
(KSC) dan `rek_g5b3_lain` (PT lain), baris mutasi bank.
Hitungan tangan:
* UMP produk Rp 2.000.000 di KSC (PT belum pindah saldo uang muka pemasok) → Dr 1-1400 2.000.000 / Cr kas rekening
  2.000.000; `advance_balance` pemasok +2.000.000.
* Jaminan sewa (pemasok non-produk) Rp 3.000.000 → Dr 1-1420 3.000.000 / Cr kas.
"""
import pytest

from core_utils import now_iso
from pembantu import jumlah
from services import config_resolver as resolver

KSC = "ent_ksc"
JT = 1_000_000


@pytest.fixture(scope="module")
async def siap(klien, kepala_admin, db):
    await resolver.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=KSC, reason="uji G5-B T3")
    await db.suppliers.insert_one({"id": "sup_g5b3", "code": "SUP-G5B3", "name": "Pabrik Benang G5B3",
                                   "entity_id": KSC, "status": "active", "advance_balance": 0})
    for rid, ent in (("rek_g5b3", KSC), ("rek_g5b3_lain", "ent_kanda")):
        await db.bank_accounts.insert_one({"id": rid, "name": f"Bank {rid}", "entity_id": ent, "account_type": "bank",
                                           "cash_type": "kas_besar", "is_active": True, "opening_balance": 0})
    vid = (await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Sewa Gudang G5B3"})).json()["id"]
    return {"vid": vid}


async def _disetujui(klien, h, pihak_id, amount=2 * JT, **kw):
    r = await klien.post("/api/supplier-prepayments", headers=h, json={
        "pihak_jenis": "pemasok", "pihak_id": pihak_id, "amount": amount, "alasan": "DP pesanan benang", **kw})
    assert r.status_code == 200, r.text
    uid = r.json()["id"]
    assert (await klien.post(f"/api/supplier-prepayments/{uid}/submit", headers=h)).status_code == 200
    r = await klien.post(f"/api/supplier-prepayments/{uid}/approve", headers=h)
    assert r.status_code == 200 and r.json()["status"] == "approved", r.text
    return uid


def _bayar(rek="rek_g5b3", **kw):
    return {"account_id": rek, "txn_date": now_iso()[:10], "method": "transfer", **kw}


async def _jurnal_kas(db, kas_id):
    return await db.journal_entries.find_one({"source_type": "cash_transaction", "source_id": kas_id,
                                              "status": {"$ne": "void"}}, {"_id": 0})


async def test_G5B_T3_U1_bayar_ump_produk_dr_uang_muka_pemasok(klien, kepala_admin, db, siap):
    uid = await _disetujui(klien, kepala_admin, "sup_g5b3")
    r = await klien.post(f"/api/supplier-prepayments/{uid}/pay", headers=kepala_admin, json=_bayar())
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["status"] == "paid" and d["akun_kode"] == "1-1400" and d["gl_status"] == "posted"
    kas = await db.cash_transactions.find_one({"ref_type": "supplier_prepayment", "ref_id": uid}, {"_id": 0})
    assert kas["direction"] == "out" and kas["amount"] == 2 * JT and kas["entity_id"] == KSC
    je = await _jurnal_kas(db, kas["id"])
    assert {(ln["account_code"], ln["debit"]) for ln in je["lines"] if ln["debit"]} == {("1-1400", 2 * JT)}
    assert sum(ln["credit"] for ln in je["lines"]) == 2 * JT
    assert (await db.suppliers.find_one({"id": "sup_g5b3"}))["advance_balance"] == 2 * JT
    # kirim ulang → dokumen yang sama, satu kas
    r = await klien.post(f"/api/supplier-prepayments/{uid}/pay", headers=kepala_admin, json=_bayar())
    assert r.status_code == 200 and r.json().get("replayed") is True, r.text
    assert await jumlah("cash_transactions", {"ref_type": "supplier_prepayment", "ref_id": uid}) == 1
    assert (await db.suppliers.find_one({"id": "sup_g5b3"}))["advance_balance"] == 2 * JT


async def test_G5B_T3_U2_bayar_jaminan_non_produk_dr_1420(klien, kepala_admin, db, siap):
    uid = await _disetujui(klien, kepala_admin, siap["vid"], amount=3 * JT, jenis="jaminan")
    r = await klien.post(f"/api/supplier-prepayments/{uid}/pay", headers=kepala_admin, json=_bayar())
    assert r.status_code == 200 and r.json()["akun_kode"] == "1-1420", r.text
    kas = await db.cash_transactions.find_one({"ref_type": "supplier_prepayment", "ref_id": uid}, {"_id": 0})
    je = await _jurnal_kas(db, kas["id"])
    assert {(ln["account_code"], ln["debit"]) for ln in je["lines"] if ln["debit"]} == {("1-1420", 3 * JT)}


async def test_G5B_T3_U3_periksa_gagal_tanpa_tulisan(klien, kepala_admin, db, siap, paksa_jurnal_gagal):
    uid = await _disetujui(klien, kepala_admin, "sup_g5b3", amount=JT)
    # rekening PT lain
    r = await klien.post(f"/api/supplier-prepayments/{uid}/pay", headers=kepala_admin, json=_bayar("rek_g5b3_lain"))
    assert r.status_code == 409 and "bukan rekening aktif" in r.text, r.text
    # periode tertutup
    async with paksa_jurnal_gagal("periode", entity_id=KSC, period_key=now_iso()[:7]):
        r = await klien.post(f"/api/supplier-prepayments/{uid}/pay", headers=kepala_admin, json=_bayar())
        assert r.status_code == 409, r.text
    # akun uang muka nonaktif → PERIKSA jurnal menolak
    async with paksa_jurnal_gagal("akun", entity_id=KSC, kode_akun="1-1400"):
        r = await klien.post(f"/api/supplier-prepayments/{uid}/pay", headers=kepala_admin, json=_bayar())
        assert r.status_code == 409 and "Tidak ada yang berubah" in r.text, r.text
    assert await jumlah("cash_transactions", {"ref_id": uid}) == 0
    d = await db.supplier_prepayments.find_one({"id": uid}, {"_id": 0})
    assert d["status"] == "approved" and "saga_lock" not in d
    # belum disetujui → tidak bisa dibayar
    r = await klien.post("/api/supplier-prepayments", headers=kepala_admin, json={
        "pihak_id": "sup_g5b3", "amount": JT, "alasan": "draf saja belum diajukan"})
    r = await klien.post(f"/api/supplier-prepayments/{r.json()['id']}/pay", headers=kepala_admin, json=_bayar())
    assert r.status_code == 409 and "disetujui" in r.text, r.text


async def test_G5B_T3_U4_jurnal_gagal_lalu_ulang_satu_kas_satu_jurnal(klien, kepala_admin, db, siap,
                                                                       paksa_jurnal_gagal):
    uid = await _disetujui(klien, kepala_admin, "sup_g5b3", amount=1_500_000)
    async with paksa_jurnal_gagal("sisip", entity_id=KSC, source_type="cash_transaction"):
        r = await klien.post(f"/api/supplier-prepayments/{uid}/pay", headers=kepala_admin, json=_bayar())
    assert r.status_code == 200 and "Posting Gagal" in r.json().get("warning", ""), r.text
    assert r.json()["status"] == "paid" and r.json()["gl_status"] == "failed"
    kas = await db.cash_transactions.find_one({"ref_type": "supplier_prepayment", "ref_id": uid}, {"_id": 0})
    assert kas["gl_status"] == "failed" and not await _jurnal_kas(db, kas["id"])
    r = await klien.post(f"/api/finance/posting-failures/cash_transaction/{kas['id']}/retry", headers=kepala_admin)
    assert r.status_code == 200, r.text
    r = await klien.get(f"/api/supplier-prepayments/{uid}", headers=kepala_admin)
    assert r.json()["gl_status"] == "posted"
    assert await jumlah("cash_transactions", {"ref_type": "supplier_prepayment", "ref_id": uid}) == 1
    assert await jumlah("journal_entries", {"source_type": "cash_transaction", "source_id": kas["id"]}) == 1


async def test_G5B_T3_U5_izin_bayar_per_jenis_hutang(klien, kepala_admin, akun, sesi, peran_tanpa_acuan,
                                                     peran_manajer_kosong, db, siap):
    u_usaha = await _disetujui(klien, kepala_admin, "sup_g5b3", amount=500_000)
    u_biaya = await _disetujui(klien, kepala_admin, siap["vid"], amount=400_000)
    h = await sesi(await akun(await peran_tanpa_acuan({"supplier_prepayment": ["view", "pay"]}, label="Bayar UMP")))
    r = await klien.post(f"/api/supplier-prepayments/{u_biaya}/pay", headers=h, json=_bayar())
    assert r.status_code == 403 and "pemasok non-produk" in r.text, r.text
    r = await klien.post(f"/api/supplier-prepayments/{u_usaha}/pay", headers=h, json=_bayar())
    assert r.status_code == 200 and r.json()["status"] == "paid", r.text
    hk = await sesi(await akun(await peran_manajer_kosong()))
    r = await klien.post(f"/api/supplier-prepayments/{u_biaya}/pay", headers=hk, json=_bayar())
    assert r.status_code == 403, r.text


async def test_G5B_T3_U6_bayar_dari_mutasi_mengklaim_baris(klien, kepala_admin, db, siap):
    uid = await _disetujui(klien, kepala_admin, "sup_g5b3", amount=750_000)
    base = {"bank_account_id": "rek_g5b3", "entity_id": KSC, "stmt_date": now_iso()[:10], "direction": "out",
            "description": "TRF DP BENANG", "counterparty": "", "ref": "", "status": "unmatched", "allocations": [],
            "matched_txn_ids": [], "suggestions": [], "match_type": "", "created_at": now_iso()}
    await db.bank_statement_lines.insert_one({**base, "id": "stl_g5b3_beda", "amount": 700_000.0,
                                              "external_id": "g5b3-1"})
    r = await klien.post(f"/api/supplier-prepayments/{uid}/pay", headers=kepala_admin,
                         json=_bayar(bank_line_id="stl_g5b3_beda"))
    assert r.status_code == 400 and "sama dengan nominal mutasi" in r.text, r.text
    assert await jumlah("cash_transactions", {"ref_id": uid}) == 0
    await db.bank_statement_lines.insert_one({**base, "id": "stl_g5b3", "amount": 750_000.0, "external_id": "g5b3-2"})
    r = await klien.post(f"/api/supplier-prepayments/{uid}/pay", headers=kepala_admin, json=_bayar(bank_line_id="stl_g5b3"))
    assert r.status_code == 200 and r.json()["status"] == "paid" and not r.json().get("bank_line_error"), r.text
    kas = await db.cash_transactions.find_one({"ref_type": "supplier_prepayment", "ref_id": uid}, {"_id": 0})
    ln = await db.bank_statement_lines.find_one({"id": "stl_g5b3"}, {"_id": 0})
    assert ln["status"] == "matched" and kas["id"] in (ln.get("matched_txn_ids") or [ln.get("matched_txn_id")])
    assert not ln.get("match_lock")
