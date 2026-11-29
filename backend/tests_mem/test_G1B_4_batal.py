"""G1-B (TAX-S) Tugas 4 — batal Setor pajak (P7): draf tanpa jurnal; diposting = jurnal balik bertanggal setor
(`docs/superpowers/plans/2026-11-29-g1-b-setor-pajak.md`).

Persiapan (FIXTURE, sisip langsung): PT uji `ent_uji_g1bv` (kode G1BV) + rekening `rek_g1bv`; jurnal uji Oktober 2026
PPN keluaran Rp 100.000 (Cr 2-1200). Pemetaan `pajak.hutang_ppn` → 2-1200 untuk PT itu dan draf/posting lewat API
(ALUR). "Hari ini" dibekukan 10 Nov 2026 10.00 WIB.

Hitungan tangan (saldo akun kewajiban dibaca bernormal kredit, `pembantu.saldo_akun`): faktur Cr 2-1200 100.000 →
100.000; setor 100.000 (10 Nov) Dr 2-1200 → 100.000 − 100.000 = 0; batal → pembalik Dr kas 100.000 / Cr 2-1200 100.000
bertanggal 10 Nov → saldo kembali 100.000; kewajiban Okt: disetor 0, sisa 100.000.
"""
import datetime

import pytest

from pembantu import jumlah, jurnal, pt_uji as _pt_uji, saldo_akun

pytestmark = pytest.mark.anyio
HARI_INI = datetime.datetime(2026, 11, 10, 3, 0, tzinfo=datetime.timezone.utc)
BASE = "/api/tax/remittances"
REK = "rek_g1bv"


@pytest.fixture(scope="module", autouse=True)
def _hari_ini():
    from services import book_date
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(book_date, "_sekarang", lambda: HARI_INI)
        yield


@pytest.fixture(scope="module")
async def pt(aplikasi, db):
    from services.entity_lifecycle_service import invalidate_status_cache
    eid = await _pt_uji("G1BV")
    invalidate_status_cache()
    await db.bank_accounts.insert_one({"id": REK, "name": "BCA G1BV", "entity_id": eid, "account_type": "bank",
                                       "cash_type": "kas_besar", "bank_name": "BCA", "account_number": "2",
                                       "is_active": True, "opening_balance": 50_000_000.0})
    await jurnal(eid, "2026-10-15", [("1-1200", 1_100_000, 0), ("4-1000", 0, 1_000_000), ("2-1200", 0, 100_000)],
                 "uji penjualan ber-PPN", "uji_g1bv_jual")
    return eid


@pytest.fixture(scope="module")
async def adm(klien, sesi, pt):
    h = await sesi("admin@kainnusantara.id", entitas=pt)
    r = await klien.put("/api/gl/account-mappings/pajak.hutang_ppn", headers=h, json={
        "entity_id": pt, "account_code": "2-1200", "reason": "uji G1-B batal"})
    assert r.status_code == 200, r.text
    return h


async def _setor(klien, h, kunci, *, posting=True, nominal=100_000):
    r = await klien.post(BASE, headers={**h, "Idempotency-Key": kunci}, json={
        "jenis": "ppn", "masa": "2026-10", "nominal": nominal, "tanggal_setor": "2026-11-10", "account_id": REK})
    assert r.status_code == 200, r.text
    d = r.json()
    if posting:
        r = await klien.post(f"{BASE}/{d['id']}/post", headers=h)
        assert r.status_code == 200 and r.json()["status"] == "diposting", r.text
        d = r.json()
    return d


async def _batal(klien, h, sid, alasan="salah ketik nominal"):
    return await klien.post(f"{BASE}/{sid}/void", headers=h, json={"reason": alasan})


async def _pembalik(db, cash_id):
    return await db.journal_entries.find({"source_type": "cash_transaction_void", "source_id": cash_id,
                                          "status": {"$ne": "void"}}, {"_id": 0}).to_list(5)


async def test_G1B_T4_U1_draf_batal_tanpa_jurnal(klien, db, adm, pt):
    d = await _setor(klien, adm, "g1bv-u1", posting=False)
    r = await _batal(klien, adm, d["id"], "ab")
    assert r.status_code == 400 and "minimal 5 huruf" in r.json()["detail"], r.text
    r = await _batal(klien, adm, d["id"])
    assert r.status_code == 200 and r.json()["status"] == "batal", r.text
    assert r.json()["void_reason"] == "salah ketik nominal" and r.json()["void_journal_id"] == ""
    assert await jumlah("cash_transactions", {"ref_id": d["id"]}) == 0
    r = await klien.post(f"{BASE}/{d['id']}/post", headers=adm)
    assert r.status_code == 409 and "Dibatalkan" in r.json()["detail"], r.text


async def test_G1B_T4_U2_diposting_batal_jurnal_balik(klien, db, adm, pt):
    d = await _setor(klien, adm, "g1bv-u2")
    assert await saldo_akun("2-1200", pt) == 0
    r = await _batal(klien, adm, d["id"])
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["status"] == "batal" and j["void_journal_id"] and j["void_journal_number"]
    kas = await db.cash_transactions.find_one({"id": d["cash_txn_id"]}, {"_id": 0})
    assert kas["status"] == "void" and kas["void_journal_entry_id"] == j["void_journal_id"]
    rev = await _pembalik(db, d["cash_txn_id"])
    assert len(rev) == 1 and rev[0]["id"] == j["void_journal_id"] and rev[0]["date"] == "2026-11-10"
    assert sorted((ln["account_code"], ln["debit"], ln["credit"]) for ln in rev[0]["lines"]) == \
        sorted([("2-1200", 0, 100_000), (kas["account_code"], 100_000, 0)])
    assert await saldo_akun("2-1200", pt) == 100_000
    r = await klien.get(f"{BASE}/outstanding", headers=adm, params={"period": "2026-10"})
    ppn = next(it for it in r.json()["items"] if it["jenis"] == "ppn")
    assert (ppn["kewajiban"], ppn["disetor"], ppn["sisa"]) == (100_000, 0, 100_000)
    r = await _batal(klien, adm, d["id"])
    assert r.status_code == 409 and "Dibatalkan" in r.json()["detail"], r.text
    assert len(await _pembalik(db, d["cash_txn_id"])) == 1


async def test_G1B_T4_U3_periode_tertutup_409(klien, db, adm, pt, paksa_jurnal_gagal):
    d = await _setor(klien, adm, "g1bv-u3")
    async with paksa_jurnal_gagal("periode", entity_id=pt, period_key="2026-11"):
        r = await _batal(klien, adm, d["id"])
    assert r.status_code == 409, r.text
    assert (await db.tax_remittances.find_one({"id": d["id"]}))["status"] == "diposting"
    assert await _pembalik(db, d["cash_txn_id"]) == []


async def test_G1B_T4_U4_pembalik_gagal_tetap_diposting_lalu_ulang(klien, db, adm, pt, paksa_jurnal_gagal):
    d = await db.tax_remittances.find_one({"entity_id": pt, "status": "diposting"}, {"_id": 0})
    async with paksa_jurnal_gagal("sisip", entity_id=pt, source_type="cash_transaction_void") as gagal:
        r = await _batal(klien, adm, d["id"])
    assert gagal and r.status_code == 409 and "Setoran tetap Diposting" in r.json()["detail"], r.text
    doc = await db.tax_remittances.find_one({"id": d["id"]}, {"_id": 0})
    assert doc["status"] == "diposting" and "void_reason" not in doc
    assert (await db.cash_transactions.find_one({"id": d["cash_txn_id"]}))["status"] != "void"
    r = await _batal(klien, adm, d["id"])
    assert r.status_code == 200 and r.json()["status"] == "batal", r.text
    assert len(await _pembalik(db, d["cash_txn_id"])) == 1


async def test_G1B_T4_U5_kas_dicocokkan_menahan_batal(klien, db, adm, pt):
    d = await _setor(klien, adm, "g1bv-u5")
    await db.cash_transactions.update_one({"id": d["cash_txn_id"]}, {"$set": {"reconciled_amount": 100_000.0}})
    r = await _batal(klien, adm, d["id"])
    assert r.status_code == 409 and "lepaskan dulu" in r.json()["detail"], r.text
    assert (await db.tax_remittances.find_one({"id": d["id"]}))["status"] == "diposting"
    await db.cash_transactions.update_one({"id": d["cash_txn_id"]}, {"$set": {"reconciled_amount": 0.0}})


async def test_G1B_T4_U6_jurnal_gagal_belum_bisa_dibatalkan(klien, db, adm, pt, paksa_jurnal_gagal):
    d = await _setor(klien, adm, "g1bv-u6", posting=False, nominal=7_000)
    async with paksa_jurnal_gagal("sisip", entity_id=pt, source_type="cash_transaction"):
        assert (await klien.post(f"{BASE}/{d['id']}/post", headers=adm)).status_code == 409
    r = await _batal(klien, adm, d["id"])
    assert r.status_code == 409 and "Posting Gagal" in r.json()["detail"], r.text


async def test_G1B_T4_U7_izin_batal(klien, db, akun, sesi, adm, pt, peran_tanpa_acuan):
    d = await _setor(klien, adm, "g1bv-u7", nominal=3_000)
    tanpa_void = await sesi(await akun(await peran_tanpa_acuan(
        {"tax_remittance": ["view", "create", "post"]}), entitas=(pt,)), entitas=pt)
    assert (await _batal(klien, tanpa_void, d["id"])).status_code == 403
    hanya_void = await sesi(await akun(await peran_tanpa_acuan({"tax_remittance": ["void"]}), entitas=(pt,)),
                            entitas=pt)
    r = await _batal(klien, hanya_void, d["id"])
    assert r.status_code == 200 and r.json()["status"] == "batal", r.text
    # Finance bawaan memegang `void` (K-FIN-01: setara Manajer).
    d2 = await _setor(klien, adm, "g1bv-u7b", nominal=2_000)
    fin = await sesi(await akun("finance", entitas=(pt,)), entitas=pt)
    r = await _batal(klien, fin, d2["id"])
    assert r.status_code == 200 and r.json()["status"] == "batal", r.text
