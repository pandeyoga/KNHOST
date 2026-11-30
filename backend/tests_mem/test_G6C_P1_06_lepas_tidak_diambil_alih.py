"""G6-C putaran perbaikan 1, butir 6 (Critical T9) — pelepasan yang niatnya sudah punya efek (kas hasil sudah lahir,
`disposal_intent.cash_txn_id`) atau jurnalnya gagal TIDAK diambil alih Lepas berikutnya walau klaimnya basi: 409 yang
mengarah ke Posting Gagal, lalu ulang dari sana menyelesaikannya dengan niat yang SAMA (kas yang sama, rekening yang
sama). Klaim basi TANPA efek (proses mati sebelum kas/jurnal) tetap boleh diambil alih.

Diangkat dari probe peninjau `probe-c2` P1: jual 5 jt ke rekening A, jurnal dipaksa gagal (409, `disposing`), klaim dibuat
basi, Lepas lagi `proceeds=0` → dulu 200, aset `disposed` dengan jurnal tanpa kas; kas 5 jt `posted` tanpa jurnal (yatim).

Hitungan: aset 12 jt / 12 bulan, disusutkan Jan–Mar (akumulasi 3 jt). Dijual 5 jt tunai 31 Mar →
Dr 1-2900 3.000.000 · Dr 1-1100 5.000.000 · Dr 6-9500 4.000.000 / Cr 1-2100 12.000.000.
"""
import itertools

import pytest

from pembantu import AKTOR_UJI, buka_sumber_hutang, pt_uji

pytestmark = pytest.mark.anyio
BA = "ba_g6c_p106"
URL = "/api/fixed-assets"
PG = "/api/finance/posting-failures"
JT = 1_000_000
BASI = "2000-01-01T00:00:00+00:00"
_n = itertools.count(1)


@pytest.fixture(scope="module")
async def pt(aplikasi, db, kepala_admin):
    from services import gl_mapping_service as glm
    eid = await pt_uji("G6CP106")
    await glm.set_mapping("aset.sumber_hutang", eid, "2-1900", "uji G6-C P6", AKTOR_UJI)
    await buka_sumber_hutang(eid)
    await db.bank_accounts.insert_one({"id": BA, "name": "BCA P6", "account_type": "bank", "cash_type": "bank",
                                       "bank_name": "BCA", "entity_id": eid, "is_active": True, "status": "active",
                                       "opening_balance": 0})
    return {"id": eid, "h": {**kepala_admin, "X-Entity-Id": eid}}


async def _aset(klien, pt):
    r = await klien.post(URL, headers=pt["h"], json={
        "name": f"Mesin P6-{next(_n)}", "category": "Peralatan & Mesin", "acquisition_cost": 12 * JT,
        "acquisition_date": "2026-01-05", "useful_life_months": 12, "salvage_value": 0, "funding_source": "hutang",
        "entity_id": pt["id"]})
    assert r.status_code == 200, r.text
    aid = r.json()["id"]
    for m in (1, 2, 3):
        r = await klien.post(f"{URL}/run-depreciation", headers=pt["h"], json={"period": f"2026-{m:02d}",
                                                                               "asset_id": aid})
        assert r.json()["posted"] == 1, r.text
    return aid


async def _jual_jurnal_gagal(klien, db, pt, paksa_jurnal_gagal, aid):
    async with paksa_jurnal_gagal("sisip", entity_id=pt["id"], source_type="fixed_asset_disposal", kali=1):
        r = await klien.post(f"{URL}/{aid}/dispose", headers=pt["h"], json={
            "proceeds": 5 * JT, "date": "2026-03-31", "payment": "kas", "bank_account_id": BA, "buyer_name": "Toko A"})
    assert r.status_code == 409, r.text
    a = await db.fin_fixed_assets.find_one({"id": aid}, {"_id": 0})
    assert a["status"] == "disposing" and a["disposal_intent"].get("cash_txn_id")
    return a["disposal_intent"]["cash_txn_id"]


async def _jurnal(db, aid):
    je = await db.journal_entries.find_one({"source_type": "fixed_asset_disposal", "source_id": aid,
                                            "status": {"$ne": "void"}}, {"_id": 0})
    return {(ln["account_code"], round(ln["debit"], 2), round(ln["credit"], 2)) for ln in (je or {}).get("lines", [])}


async def _lepas_lagi_ditolak(klien, db, pt, aid, kas_lama):
    niat = (await db.fin_fixed_assets.find_one({"id": aid}, {"_id": 0}))["disposal_intent"]
    for isi in ({"proceeds": 0, "date": "2026-03-31"},
                {"proceeds": 5 * JT, "date": "2026-03-31", "payment": "kas", "bank_account_id": BA, "buyer_name": "B"}):
        r = await klien.post(f"{URL}/{aid}/dispose", headers=pt["h"], json=isi)
        assert r.status_code == 409 and "Posting Gagal" in r.json()["detail"], r.text
    a = await db.fin_fixed_assets.find_one({"id": aid}, {"_id": 0})
    assert a["status"] == "disposing" and a["disposal_intent"] == niat   # niat tidak ditimpa
    assert await _jurnal(db, aid) == set()
    assert await db.cash_transactions.count_documents({"ref_type": "fixed_asset_disposal", "ref_id": aid}) == 1
    r = await klien.get(PG, headers=pt["h"], params={"kind": "fixed_asset_disposal"})
    assert [x for x in r.json()["items"] if x["id"] == aid], r.json()


async def _ulang_selesai(klien, db, pt, aid, kas_lama):
    r = await klien.post(f"{PG}/fixed_asset_disposal/{aid}/retry", headers=pt["h"])
    assert r.status_code == 200, r.text
    a = await db.fin_fixed_assets.find_one({"id": aid}, {"_id": 0})
    assert a["status"] == "disposed" and a["disposal"]["total_received"] == 5 * JT
    assert await _jurnal(db, aid) == {("1-2900", 3 * JT, 0), ("1-1100", 5 * JT, 0), ("6-9500", 4 * JT, 0),
                                      ("1-2100", 0, 12 * JT)}
    kas = await db.cash_transactions.find({"ref_type": "fixed_asset_disposal", "ref_id": aid}, {"_id": 0}).to_list(5)
    assert [k["id"] for k in kas] == [kas_lama] and kas[0]["status"] != "void"


async def test_G6C_P1_06_U1_jurnal_gagal_klaim_basi_tidak_diambil_alih(klien, db, pt, paksa_jurnal_gagal):
    aid = await _aset(klien, pt)
    kas_lama = await _jual_jurnal_gagal(klien, db, pt, paksa_jurnal_gagal, aid)
    await db.fin_fixed_assets.update_one({"id": aid}, {"$set": {"disposal_intent.at": BASI}})
    await _lepas_lagi_ditolak(klien, db, pt, aid, kas_lama)
    await _ulang_selesai(klien, db, pt, aid, kas_lama)


async def test_G6C_P1_06_U2_proses_mati_sesudah_kas_sebelum_jurnal(klien, db, pt, paksa_jurnal_gagal):
    """Keadaan proses mati di antara kas lahir dan jurnal: `disposal_gl_status` masih `pending` + `cash_txn_id`."""
    aid = await _aset(klien, pt)
    kas_lama = await _jual_jurnal_gagal(klien, db, pt, paksa_jurnal_gagal, aid)
    await db.fin_fixed_assets.update_one({"id": aid}, {   # FIXTURE — keadaan sesudah proses mati
        "$set": {"disposal_intent.at": BASI, "disposal_gl_status": "pending"},
        "$unset": {"disposal_gl_error": "", "disposal_gl_failed_at": ""}})
    await _lepas_lagi_ditolak(klien, db, pt, aid, kas_lama)
    await _ulang_selesai(klien, db, pt, aid, kas_lama)


async def test_G6C_P1_06_U3_klaim_basi_tanpa_efek_tetap_diambil_alih(klien, db, pt):
    aid = await _aset(klien, pt)
    await db.fin_fixed_assets.update_one({"id": aid}, {"$set": {   # FIXTURE — proses mati sebelum kas & jurnal
        "status": "disposing", "disposal_gl_status": "pending",
        "disposal_intent": {"prev_status": "active", "proceeds": 0, "date": "2026-03-31", "at": BASI,
                            "payment": "tanpa", "source_id": aid}}})
    r = await klien.get(PG, headers=pt["h"], params={"kind": "fixed_asset_disposal"})
    assert not [x for x in r.json()["items"] if x["id"] == aid]
    r = await klien.post(f"{URL}/{aid}/dispose", headers=pt["h"], json={"proceeds": 0, "date": "2026-03-31"})
    assert r.status_code == 200, r.text
    assert (await db.fin_fixed_assets.find_one({"id": aid}, {"_id": 0}))["status"] == "disposed"
    assert await _jurnal(db, aid) == {("1-2900", 3 * JT, 0), ("6-9500", 9 * JT, 0), ("1-2100", 0, 12 * JT)}


async def test_G6C_P1_06_U4_ulang_pending_yang_masih_segar_ditolak(klien, db, pt, paksa_jurnal_gagal):
    """Baris `pending` + kas yang klaimnya masih segar = proses lain mungkin sedang menjurnal: ulang ditolak (tanpa
    jurnal ganda); sesudah basi baru bisa diulang."""
    aid = await _aset(klien, pt)
    kas_lama = await _jual_jurnal_gagal(klien, db, pt, paksa_jurnal_gagal, aid)
    from core_utils import now_iso
    await db.fin_fixed_assets.update_one({"id": aid}, {"$set": {"disposal_intent.at": now_iso(),
                                                                "disposal_gl_status": "pending"}})
    r = await klien.post(f"{PG}/fixed_asset_disposal/{aid}/retry", headers=pt["h"])
    assert r.status_code == 409 and "sedang diproses" in r.json()["detail"], r.text
    assert await _jurnal(db, aid) == set()
    await db.fin_fixed_assets.update_one({"id": aid}, {"$set": {"disposal_intent.at": BASI}})
    await _ulang_selesai(klien, db, pt, aid, kas_lama)
