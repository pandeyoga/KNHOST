"""Tinjauan akhir G6 — kursi tutup M-1 (ledger G6-C M1): kas hasil pelepasan aset tidak boleh yatim bila proses mati di
antara kas tersimpan dan penanda niat.

Dulu `fixed_asset_service.dispose_asset` membuat kas (`cash_ledger.create_cash`) LALU menulis
`disposal_intent.cash_txn_id`. Proses mati di celah itu → aset `disposing` tanpa penanda: (a) tidak tampil di Posting
Gagal; (b) sesudah klaim basi, Lepas berikutnya mengambil alih (mis. hasil 0) → jurnal pelepasan tanpa baris kas, kas
Rp 5 jt `posted` tanpa jurnal mana pun (buku kas ≠ buku besar, senyap).

Sekarang id kas TETAP (`cash_ledger.cash_id("fixed_asset_disposal", aset, "in", seq)`) ditulis ke niat dalam tulisan
klaim `disposing` (niat sebelum efek); kas dibuat di id itu; ulang dari Posting Gagal memastikan kas yang SAMA ada
(idempoten per id) sebelum jurnal. Lepas baru hanya mengambil alih klaim basi yang kasnya belum tersimpan.

Diangkat dari probe peninjau `probe-tutup/test_pt_m1_kas_pelepasan.py` (M1a, M1b) + dua keadaan tambahan (mati sebelum
kas tersimpan; niat lama tanpa penanda).

Hitungan (sama dengan G6-C P1_06): aset 12 jt / 12 bulan, disusutkan Jan–Mar (akumulasi 3 jt). Dijual 5 jt ke rekening
bank 31 Mar → Dr 1-2900 3.000.000 · Dr 1-1100 5.000.000 · Dr 6-9500 4.000.000 / Cr 1-2100 12.000.000.
"""
import itertools

import pytest

from pembantu import AKTOR_UJI, buka_sumber_hutang, pt_uji
from services import config_resolver as resolver

pytestmark = pytest.mark.anyio
BA = "ba_g6fix_m1"
URL = "/api/fixed-assets"
PG = "/api/finance/posting-failures"
JT = 1_000_000
BASI = "2000-01-01T00:00:00+00:00"
JURNAL_JUAL = {("1-2900", 3 * JT, 0), ("1-1100", 5 * JT, 0), ("6-9500", 4 * JT, 0), ("1-2100", 0, 12 * JT)}
_n = itertools.count(1)


class Mati(BaseException):
    """Proses mati (bukan `Exception`: tidak ditangkap jalur galat biasa)."""


@pytest.fixture(scope="module")
async def pt(aplikasi, db, kepala_admin):
    from services import gl_mapping_service as glm
    eid = await pt_uji("G6FXM1")
    await glm.set_mapping("aset.sumber_hutang", eid, "2-1900", "uji G6-fix M1", AKTOR_UJI)
    await buka_sumber_hutang(eid)
    await db.bank_accounts.insert_one({"id": BA, "name": "BCA M1", "account_type": "bank", "cash_type": "bank",
                                       "bank_name": "BCA", "entity_id": eid, "is_active": True, "status": "active",
                                       "opening_balance": 0})   # FIXTURE rekening
    await resolver.set_value("aset.susutkan_bulan_pelepasan", False, scope_type="entity", scope_id=eid, actor="uji",
                             reason="uji G6-fix M1")
    return {"id": eid, "h": {**kepala_admin, "X-Entity-Id": eid}}


async def _aset(klien, pt):
    r = await klien.post(URL, headers=pt["h"], json={
        "name": f"Mesin M1-{next(_n)}", "category": "Peralatan & Mesin", "acquisition_cost": 12 * JT,
        "acquisition_date": "2026-01-05", "useful_life_months": 12, "salvage_value": 0, "funding_source": "hutang",
        "entity_id": pt["id"]})
    assert r.status_code == 200, r.text
    aid = r.json()["id"]
    for m in (1, 2, 3):
        r = await klien.post(f"{URL}/run-depreciation", headers=pt["h"], json={"period": f"2026-{m:02d}",
                                                                               "asset_id": aid})
        assert r.json()["posted"] == 1, r.text
    return aid


async def _jual_lalu_mati(aid, *, sesudah_kas: bool):
    """Lepas jual 5 jt ke rekening; proses mati tepat SESUDAH kas tersimpan (atau tepat SEBELUM kas dibuat)."""
    from services import cash_ledger
    from services import fixed_asset_service as fas
    asli = cash_ledger.create_cash

    async def _mati(**kw):
        if sesudah_kas:
            await asli(**kw)
        raise Mati()
    cash_ledger.create_cash = _mati
    try:
        with pytest.raises(Mati):
            await fas.dispose_asset(aid, 5 * JT, {"name": "Uji"}, "2026-03-31",
                                    dokumen={"payment": "kas", "bank_account_id": BA, "buyer_name": "Toko A"})
    finally:
        cash_ledger.create_cash = asli


def _id_kas(aid: str) -> str:
    from services import cash_ledger
    return cash_ledger.cash_id("fixed_asset_disposal", aid, "in", "")


async def _jurnal(db, aid):
    je = await db.journal_entries.find_one({"source_type": "fixed_asset_disposal", "source_id": aid,
                                            "status": {"$ne": "void"}}, {"_id": 0})
    return je or {}, {(ln["account_code"], round(ln["debit"], 2), round(ln["credit"], 2))
                      for ln in (je or {}).get("lines", [])}


async def _di_posting_gagal(klien, pt, aid) -> bool:
    r = await klien.get(PG, headers=pt["h"], params={"kind": "fixed_asset_disposal"})
    assert r.status_code == 200, r.text
    return any(x["id"] == aid for x in r.json()["items"])


async def _ulang_selesai_satu_kas(klien, db, pt, aid):
    r = await klien.post(f"{PG}/fixed_asset_disposal/{aid}/retry", headers=pt["h"])
    assert r.status_code == 200, r.text
    a = await db.fin_fixed_assets.find_one({"id": aid}, {"_id": 0})
    assert a["status"] == "disposed" and a["disposal"]["cash_txn_id"] == _id_kas(aid)
    je, baris = await _jurnal(db, aid)
    assert baris == JURNAL_JUAL, baris
    kas = await db.cash_transactions.find({"ref_type": "fixed_asset_disposal", "ref_id": aid}, {"_id": 0}).to_list(5)
    assert [(k["id"], k["amount"], k["status"]) for k in kas] == [(_id_kas(aid), 5 * JT, "posted")], kas
    assert kas[0]["journal_entry_id"] == je["id"]          # kas tertaut ke jurnal induknya (bukan yatim)
    assert not await _di_posting_gagal(klien, pt, aid)


async def test_G6fix_M1_U1_mati_sesudah_kas_terlihat_di_posting_gagal(klien, db, pt):
    """Probe M1a — penanda id kas sudah ada di niat sebelum kas dibuat → baris Pelepasan Aset di Posting Gagal."""
    aid = await _aset(klien, pt)
    await _jual_lalu_mati(aid, sesudah_kas=True)
    kas = await db.cash_transactions.find_one({"ref_type": "fixed_asset_disposal", "ref_id": aid}, {"_id": 0})
    assert kas and (kas["id"], kas["status"], kas["amount"]) == (_id_kas(aid), "posted", 5 * JT)
    a = await db.fin_fixed_assets.find_one({"id": aid}, {"_id": 0})
    assert a["status"] == "disposing" and a["disposal_intent"]["cash_txn_id"] == kas["id"]
    assert await _di_posting_gagal(klien, pt, aid)


async def test_G6fix_M1_U2_lepas_ulang_sesudah_basi_tidak_meninggalkan_kas_yatim(klien, db, pt):
    """Probe M1b — klaim basi + kas tersimpan: Lepas baru (hasil 0) TIDAK mengambil alih (409 ke Posting Gagal, tanpa
    jurnal); Ulang menyelesaikan dengan kas yang SAMA (satu kas, tertaut ke jurnal pelepasan berbaris kas)."""
    aid = await _aset(klien, pt)
    await _jual_lalu_mati(aid, sesudah_kas=True)
    await db.fin_fixed_assets.update_one({"id": aid}, {"$set": {"disposal_intent.at": BASI}})
    niat = (await db.fin_fixed_assets.find_one({"id": aid}, {"_id": 0}))["disposal_intent"]
    r = await klien.post(f"{URL}/{aid}/dispose", headers=pt["h"], json={"proceeds": 0, "date": "2026-03-31"})
    assert r.status_code == 409 and "Posting Gagal" in r.json()["detail"], r.text
    a = await db.fin_fixed_assets.find_one({"id": aid}, {"_id": 0})
    assert a["status"] == "disposing" and a["disposal_intent"] == niat    # niat tidak ditimpa
    assert (await _jurnal(db, aid))[1] == set()
    await _ulang_selesai_satu_kas(klien, db, pt, aid)


async def test_G6fix_M1_U3_mati_sebelum_kas_ulang_membuat_kas_di_id_niat(klien, db, pt):
    """Proses mati sesudah klaim, SEBELUM kas tersimpan: niat sudah memuat id kas → tampil di Posting Gagal; Ulang
    membuat kas di id itu lalu menjurnal (satu kas). Tanpa kas tersimpan, klaim basi tetap boleh diambil alih Lepas."""
    aid = await _aset(klien, pt)
    await _jual_lalu_mati(aid, sesudah_kas=False)
    assert await db.cash_transactions.count_documents({"ref_type": "fixed_asset_disposal", "ref_id": aid}) == 0
    a = await db.fin_fixed_assets.find_one({"id": aid}, {"_id": 0})
    assert a["status"] == "disposing" and a["disposal_intent"]["cash_txn_id"] == _id_kas(aid)
    assert await _di_posting_gagal(klien, pt, aid)
    r = await klien.post(f"{PG}/fixed_asset_disposal/{aid}/retry", headers=pt["h"])
    assert r.status_code == 409 and "sedang diproses" in r.json()["detail"], r.text   # klaim masih segar
    await db.fin_fixed_assets.update_one({"id": aid}, {"$set": {"disposal_intent.at": BASI}})
    await _ulang_selesai_satu_kas(klien, db, pt, aid)

    # Keadaan yang sama, tetapi diselesaikan lewat Lepas baru (klaim basi tanpa kas tersimpan = tanpa efek)
    aid = await _aset(klien, pt)
    await _jual_lalu_mati(aid, sesudah_kas=False)
    await db.fin_fixed_assets.update_one({"id": aid}, {"$set": {"disposal_intent.at": BASI}})
    r = await klien.post(f"{URL}/{aid}/dispose", headers=pt["h"], json={"proceeds": 0, "date": "2026-03-31"})
    assert r.status_code == 200 and r.json()["status"] == "disposed", r.text
    assert await db.cash_transactions.count_documents({"ref_type": "fixed_asset_disposal", "ref_id": aid}) == 0
    assert (await _jurnal(db, aid))[1] == {("1-2900", 3 * JT, 0), ("6-9500", 9 * JT, 0), ("1-2100", 0, 12 * JT)}


async def test_G6fix_M1_U4_niat_lama_tanpa_penanda_ditandai_lalu_diulang(klien, db, pt):
    """Data lama (penanda ditulis SESUDAH kas, proses mati di celah): niat `payment=kas` tanpa `cash_txn_id`, kas di id
    tetap tersimpan. Lepas baru mengenali kas itu → 409, penanda ditulis ke niat (tampil di Posting Gagal) → Ulang."""
    aid = await _aset(klien, pt)
    await _jual_lalu_mati(aid, sesudah_kas=True)
    await db.fin_fixed_assets.update_one({"id": aid}, {"$set": {"disposal_intent.at": BASI},   # FIXTURE niat lama
                                                       "$unset": {"disposal_intent.cash_txn_id": ""}})
    assert not await _di_posting_gagal(klien, pt, aid)
    r = await klien.post(f"{URL}/{aid}/dispose", headers=pt["h"], json={"proceeds": 0, "date": "2026-03-31"})
    assert r.status_code == 409 and "Posting Gagal" in r.json()["detail"], r.text
    a = await db.fin_fixed_assets.find_one({"id": aid}, {"_id": 0})
    assert a["status"] == "disposing" and a["disposal_intent"]["cash_txn_id"] == _id_kas(aid)
    assert await _di_posting_gagal(klien, pt, aid)
    await _ulang_selesai_satu_kas(klien, db, pt, aid)
