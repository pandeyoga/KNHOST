"""G3-E1 (RB-1) Tugas 5 — setor pajak dari baris mutasi (dokumen G1-B `tax_remittance`, keputusan pemilik O5-3).

Baris keluar + jenis pajak + masa → draf setor pajak ber-id tetap dari id baris (kunci `bank_line:<id>:setor_pajak:<g>`)
→ diposting (Dr hutang pajak / Cr bank) → baris tertaut ke kas setorannya. Akun hutang belum dipetakan → 409 tanpa
draf dan tanpa kas (H4). Batal = tautan dilepas + setoran dibatalkan (jurnal balik).
"""
import itertools

import pytest

from pembantu import pt_uji

pytestmark = pytest.mark.anyio
BA = "ba_g3e1_t5"
BASE = "/api/bank-reconciliation/lines"
AKTOR = {"id": "uji", "name": "uji G3-E1"}
_n = itertools.count(1)


@pytest.fixture(scope="module")
async def pt(aplikasi, db, kepala_admin):
    eid = await pt_uji("G3E15")
    await db.bank_accounts.insert_one({"id": BA, "name": "BCA Pajak", "account_type": "bank", "cash_type": "bank",
                                       "bank_name": "BCA", "entity_id": eid, "is_active": True, "status": "active",
                                       "opening_balance": 0})
    return {"id": eid, "h": {**kepala_admin, "X-Entity-Id": eid}}


async def _baris(db, ent, nominal, tanggal="2026-11-12") -> str:
    i = next(_n)
    lid = f"stl_g3e1t5_{i}"
    await db.bank_statement_lines.insert_one({
        "id": lid, "bank_account_id": BA, "entity_id": ent, "stmt_date": tanggal, "amount": float(nominal),
        "direction": "out", "description": f"MPN setor pajak {i}", "counterparty": "", "ref": "",
        "external_id": f"g3e1t5-{i}", "status": "unmatched", "allocations": [], "matched_txn_ids": [],
        "suggestions": [], "match_type": "", "created_at": "2026-11-12T03:00:00+00:00"})
    return lid


async def _line(db, lid):
    return await db.bank_statement_lines.find_one({"id": lid}, {"_id": 0})


async def _catat(klien, h, lid, **isi):
    return await klien.post(f"{BASE}/{lid}/catat", headers=h,
                            json={"jenis": "setor_pajak", "pajak_jenis": "ppn", "masa": "2026-10", **isi})


async def _jurnal_kas(db, kas_id):
    je = await db.journal_entries.find_one({"source_type": "cash_transaction", "source_id": kas_id,
                                            "status": {"$ne": "void"}}, {"_id": 0})
    return {(ln["account_code"], ln["debit"], ln["credit"]) for ln in (je or {}).get("lines", [])}


async def test_G3E1_T5_U1_akun_belum_dipetakan_tanpa_tulisan(klien, db, pt):
    lid = await _baris(db, pt["id"], 100_000)
    n_kas, n_stp = await db.cash_transactions.count_documents({}), await db.tax_remittances.count_documents({})
    r = await _catat(klien, pt["h"], lid)
    assert r.status_code == 409 and "Pemetaan Akun" in r.json()["detail"], r.text
    assert await db.cash_transactions.count_documents({}) == n_kas
    assert await db.tax_remittances.count_documents({}) == n_stp
    ln = await _line(db, lid)
    assert ln["status"] == "unmatched" and "saga_lock" not in ln and not ln.get("dari_mutasi")
    for isi, kode in (({"pajak_jenis": "tidak_ada"}, 400), ({"masa": "10-2026"}, 400)):
        assert (await _catat(klien, pt["h"], lid, **isi)).status_code == kode


async def test_G3E1_T5_U2_setor_ppn_terposting_dan_tertaut(klien, db, pt):
    from services import gl_mapping_service as glm
    await glm.set_mapping("pajak.hutang_ppn", pt["id"], "2-1200", "uji G3-E1 T5", AKTOR)
    lid = await _baris(db, pt["id"], 100_000)
    r = await _catat(klien, pt["h"], lid, referensi="NTPN123", note="PPN Oktober")
    assert r.status_code == 200 and r.json()["hasil"] == "dicatat", r.text
    stp = await db.tax_remittances.find({"entity_id": pt["id"], "tanggal_setor": "2026-11-12"}, {"_id": 0}).to_list(5)
    assert len(stp) == 1
    d = stp[0]
    assert (d["status"], d["jenis"], d["masa"], d["nominal"], d["account_id"], d["ntpn"]) == (
        "diposting", "ppn", "2026-10", 100_000, BA, "NTPN123")
    assert await _jurnal_kas(db, d["cash_txn_id"]) == {("2-1200", 100_000.0, 0.0), ("1-1100", 0.0, 100_000.0)}
    ln = await _line(db, lid)
    assert ln["status"] == "matched" and ln["match_type"] == "dokumen"
    assert ln["allocations"] == [{"txn_id": d["cash_txn_id"], "amount": 100_000.0}]
    assert ln["dari_mutasi"]["doc_number"] == d["number"] and ln["dari_mutasi"]["doc_type"] == "tax_remittance"
    # kirim ulang → 400 (baris tertaut), tetap satu setoran
    assert (await _catat(klien, pt["h"], lid)).status_code == 400
    assert await db.tax_remittances.count_documents({"id": d["id"]}) == 1


async def test_G3E1_T5_U3_jurnal_gagal_ulang_dari_posting_gagal(klien, db, pt, paksa_jurnal_gagal):
    lid = await _baris(db, pt["id"], 40_000)
    async with paksa_jurnal_gagal("sisip", entity_id=pt["id"], source_type="cash_transaction", kali=1):
        r = await _catat(klien, pt["h"], lid, masa="2026-11")
    assert r.status_code == 409 and "jurnalnya gagal" in r.text, r.text
    ln = await _line(db, lid)
    assert ln["status"] == "unmatched" and ln["dari_mutasi"]["status"] == "proses" and "saga_lock" not in ln
    d = await db.tax_remittances.find_one({"id": ln["dari_mutasi"]["doc_id"]}, {"_id": 0})
    assert d["status"] == "memposting" and d["gl_status"] == "failed"
    r = await klien.post(f"/api/finance/posting-failures/cash_transaction/{d['cash_txn_id']}/retry", headers=pt["h"])
    assert r.status_code == 200, r.text
    d = await db.tax_remittances.find_one({"id": d["id"]}, {"_id": 0})
    assert d["status"] == "diposting"
    ln = await _line(db, lid)
    assert ln["status"] == "matched" and ln["dari_mutasi"]["status"] == "tertaut", ln
    assert await db.cash_transactions.count_documents({"ref_type": "tax_remittance", "ref_id": d["id"]}) == 1


async def test_G3E1_T5_U4_jurnal_gagal_ulang_dari_baris(klien, db, pt, paksa_jurnal_gagal):
    lid = await _baris(db, pt["id"], 35_000)
    async with paksa_jurnal_gagal("sisip", entity_id=pt["id"], source_type="cash_transaction", kali=1):
        assert (await _catat(klien, pt["h"], lid, masa="2026-11")).status_code == 409
    r = await _catat(klien, pt["h"], lid, masa="2026-11")
    assert r.status_code == 200, r.text
    ln = await _line(db, lid)
    assert ln["status"] == "matched"
    assert await db.tax_remittances.count_documents({"id": ln["dari_mutasi"]["doc_id"]}) == 1
    # jenis/masa lain selama dokumen ada → 409 (bukan setoran kedua)
    lid2 = await _baris(db, pt["id"], 36_000)
    async with paksa_jurnal_gagal("sisip", entity_id=pt["id"], source_type="cash_transaction", kali=1):
        await _catat(klien, pt["h"], lid2, masa="2026-11")
    r = await _catat(klien, pt["h"], lid2, masa="2026-09")
    assert r.status_code == 409, r.text


async def test_G3E1_T5_U5_batal_lalu_catat_lagi(klien, db, pt):
    lid = await _baris(db, pt["id"], 55_000)
    assert (await _catat(klien, pt["h"], lid, masa="2026-11")).status_code == 200
    sid = (await _line(db, lid))["dari_mutasi"]["doc_id"]
    r = await klien.post(f"{BASE}/{lid}/catat/batal", headers=pt["h"], json={"reason": "salah masa pajak"})
    assert r.status_code == 200, r.text
    d = await db.tax_remittances.find_one({"id": sid}, {"_id": 0})
    assert d["status"] == "batal" and d["void_journal_id"]
    ln = await _line(db, lid)
    assert ln["status"] == "unmatched" and not ln.get("dari_mutasi") and ln["catat_riwayat"][-1]["doc_id"] == sid
    r = await _catat(klien, pt["h"], lid, masa="2026-10")
    assert r.status_code == 200, r.text
    baru = (await _line(db, lid))["dari_mutasi"]["doc_id"]
    assert baru != sid and (await db.tax_remittances.find_one({"id": baru}))["masa"] == "2026-10"


async def test_G3E1_T5_U6_izin(klien, db, pt, akun, sesi, peran_tanpa_acuan):
    rid = await peran_tanpa_acuan({"cash": ["view", "create"], "tax_remittance": ["view", "create"]})
    h = await sesi(await akun(rid, entitas=(pt["id"],)), entitas=pt["id"])
    lid = await _baris(db, pt["id"], 20_000)
    r = await _catat(klien, h, lid, masa="2026-11")
    assert r.status_code == 403, r.text   # tanpa `tax_remittance.post`
    rid2 = await peran_tanpa_acuan({"cash": ["view", "create"], "tax_remittance": ["view", "create", "post"]})
    h2 = await sesi(await akun(rid2, entitas=(pt["id"],)), entitas=pt["id"])
    assert (await _catat(klien, h2, lid, masa="2026-11")).status_code == 200
    r = await klien.post(f"{BASE}/{lid}/catat/batal", headers=h2, json={"reason": "uji izin batal"})
    assert r.status_code == 403, r.text   # tanpa `tax_remittance.void`


async def test_G3E1_T5_U7_lepas_lalu_batal_dari_menu_lalu_catat_lagi(klien, db, pt):
    """Lepas biasa melepas tautan saja (setoran tetap hidup); setoran dibatalkan dari menu Pajak; catat lagi dari baris
    yang sama → setoran BARU (generasi naik), bukan menolak karena id lama sudah batal."""
    lid = await _baris(db, pt["id"], 45_000)
    assert (await _catat(klien, pt["h"], lid, masa="2026-11")).status_code == 200
    sid = (await _line(db, lid))["dari_mutasi"]["doc_id"]
    r = await klien.post(f"{BASE}/{lid}/unmatch", headers=pt["h"])
    assert r.status_code == 200, r.text
    ln = await _line(db, lid)
    assert ln["status"] == "unmatched" and not ln.get("dari_mutasi")
    assert (await db.tax_remittances.find_one({"id": sid}))["status"] == "diposting"   # dokumen tetap hidup
    r = await klien.post(f"/api/tax/remittances/{sid}/void", headers=pt["h"], json={"reason": "dibatalkan dari menu"})
    assert r.status_code == 200, r.text
    r = await _catat(klien, pt["h"], lid, masa="2026-11")
    assert r.status_code == 200, r.text
    baru = (await _line(db, lid))["dari_mutasi"]["doc_id"]
    assert baru != sid and (await db.tax_remittances.find_one({"id": baru}))["status"] == "diposting"



# ── Perbaikan putaran 1 (Minor 6) — gagal di tiap langkah: periode tertutup, akun nonaktif, Manajer kosong ───────────
async def test_G3E1_T5_U8_periode_tertutup_akun_nonaktif_tanpa_tulisan(klien, db, pt):
    from pembantu import aktifkan_akun, nonaktifkan_akun, tutup_periode
    lama = await _baris(db, pt["id"], 21_000, "2026-08-14")
    n_kas, n_stp = await db.cash_transactions.count_documents({}), await db.tax_remittances.count_documents({})
    c = await tutup_periode(pt["id"], "2026-08")
    try:
        r = await _catat(klien, pt["h"], lama, masa="2026-07")
        assert r.status_code == 409, r.text
    finally:
        await db.period_closings.delete_one({"id": c["id"]})
    lid = await _baris(db, pt["id"], 22_000)
    await nonaktifkan_akun(pt["id"], "2-1200")
    try:
        r = await _catat(klien, pt["h"], lid, masa="2026-11")
        assert r.status_code == 409, r.text
    finally:
        await aktifkan_akun(pt["id"], "2-1200")
    assert await db.cash_transactions.count_documents({}) == n_kas
    assert await db.tax_remittances.count_documents({}) == n_stp
    for x in (lama, lid):
        ln = await _line(db, x)
        assert ln["status"] == "unmatched" and "saga_lock" not in ln and not ln.get("dari_mutasi")


async def test_G3E1_T5_U9_manajer_kosong_403(klien, db, pt, akun, sesi, peran_manajer_kosong):
    h = await sesi(await akun(await peran_manajer_kosong(), entitas=(pt["id"],)), entitas=pt["id"])
    lid = await _baris(db, pt["id"], 23_000)
    assert (await _catat(klien, h, lid, masa="2026-11")).status_code == 403



# ── Perbaikan putaran 2 (N-1) — dokumen mati di menunya tidak mengunci baris selamanya ───────────────────────────────
async def test_G3E1_T5_U10_draf_dibatalkan_di_menu_baris_tidak_terkunci(klien, db, pt, monkeypatch):
    from services import cash_ledger
    from services import tax_remittance_service as trm
    lid = await _baris(db, pt["id"], 123_000)
    asli = cash_ledger.create_cash
    sekali = {"n": 0}

    async def tolak_sekali(*a, **k):
        if sekali["n"] == 0:
            sekali["n"] += 1
            raise cash_ledger.CashRejected("rekening baru saja dinonaktifkan (simulasi)")
        return await asli(*a, **k)
    monkeypatch.setattr(cash_ledger, "create_cash", tolak_sekali)
    r = await _catat(klien, pt["h"], lid, masa="2026-10")
    monkeypatch.setattr(cash_ledger, "create_cash", asli)
    assert r.status_code == 409, r.text
    ln = await _line(db, lid)
    dm = ln["dari_mutasi"]
    assert dm["status"] == "proses" and (await db.tax_remittances.find_one({"id": dm["doc_id"]}))["status"] == "draf"
    # selama draf hidup baris terkunci
    r = await klien.post(f"{BASE}/{lid}/ignore", headers=pt["h"], json={"note": ""})
    assert r.status_code == 409, r.text
    # draf dibatalkan di menu Pajak → penanda baris dilepas (kait batal) → baris bebas
    await trm.batal(dm["doc_id"], {"id": "uji", "name": "uji"}, "draf keliru dibatalkan")
    ln = await _line(db, lid)
    assert not ln.get("dari_mutasi"), ln
    r = await klien.post(f"{BASE}/{lid}/ignore", headers=pt["h"], json={"note": ""})
    assert r.status_code == 200, r.text


async def test_G3E1_T5_U11_penanda_basi_pulih_sendiri(klien, db, pt):
    """Penanda baris yang menunjuk setoran yang sudah batal (mis. data sebelum kait batal) tidak mengunci: cocok/abaikan
    memulihkannya, dan Batalkan pencatatan membersihkannya tanpa 409."""
    a = await _baris(db, pt["id"], 31_000)
    b = await _baris(db, pt["id"], 32_000)
    for lid in (a, b):
        await db.tax_remittances.insert_one({"id": f"trm_basi_{lid}", "number": f"STP-BASI-{lid}", "status": "batal",
                                             "entity_id": pt["id"], "jenis": "ppn", "masa": "2026-10"})
        await db.bank_statement_lines.update_one({"id": lid}, {"$set": {"dari_mutasi": {
            "jenis": "setor_pajak", "label": "Setor pajak", "doc_type": "tax_remittance", "doc_id": f"trm_basi_{lid}",
            "doc_number": f"STP-BASI-{lid}", "status": "proses"}}})
    r = await klien.post(f"{BASE}/{a}/ignore", headers=pt["h"], json={"note": ""})
    assert r.status_code == 200, r.text
    r = await klien.post(f"{BASE}/{b}/catat/batal", headers=pt["h"], json={"reason": "buka kunci baris ini"})
    assert r.status_code == 200, r.text
    ln = await _line(db, b)
    assert ln["status"] == "unmatched" and not ln.get("dari_mutasi")
