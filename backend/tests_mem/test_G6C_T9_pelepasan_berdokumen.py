"""G6-C T9 (AT-2, 14-AT-11; `02` §1 P5/P9) — pelepasan aset berdokumen: pembeli, kas BERREKENING atau piutang
pelepasan, PPN keluaran; laba/rugi dari Pemetaan Akun.

Rencana `docs/superpowers/plans/2026-11-29-g6-c-tagihan-mutasi-aset.md` Tugas 9. Menggantikan "hasil jual ke akun kas
lama tanpa dokumen kas" (`gl_service.py` `kas_belum_tertaut`): hasil > 0 wajib memilih cara terima — `kas` (rekening
wajib; kas masuk lewat pembuat kas satu pintu, jurnalnya milik pelepasan) atau `piutang` (akun `aset.piutang_pelepasan`,
tanpa bawaan H4; pelunasan = kas masuk Dr kas / Cr piutang pelepasan, boleh sebagian).

Hitungan (U1): Mesin biaya 10.000.000, umur 25 bulan garis lurus (400.000/bulan), disusutkan Jan–Okt 2026 →
akumulasi 4.000.000, nilai buku 6.000.000. Dijual 31 Okt 2026 DPP 7.000.000 + PPN (12 % × DPP nilai lain 11/12 = 11 %)
770.000 = 7.770.000 ke rekening BA →
  Dr 1-2900 4.000.000 · Dr 1-1100 7.770.000 / Cr 1-2100 10.000.000 · Cr 2-1200 770.000 · Cr 4-9100 1.000.000.
"""
import itertools
from types import SimpleNamespace

import pytest

from pembantu import AKTOR_UJI, buka_sumber_hutang, pt_uji

pytestmark = pytest.mark.anyio
BA = "ba_g6c_t9"
URL = "/api/fixed-assets"
JT = 1_000_000
_n = itertools.count(1)


@pytest.fixture(scope="module")
async def pt(aplikasi, db, kepala_admin):
    from services import gl_mapping_service as glm
    eid = await pt_uji("G6CT9")
    await glm.set_mapping("aset.sumber_hutang", eid, "2-1900", "uji G6-C T9", AKTOR_UJI)
    await buka_sumber_hutang(eid)
    await db.bank_accounts.insert_one({"id": BA, "name": "BCA Aset", "account_type": "bank", "cash_type": "bank",
                                       "bank_name": "BCA", "entity_id": eid, "is_active": True, "status": "active",
                                       "opening_balance": 0})
    return {"id": eid, "h": {**kepala_admin, "X-Entity-Id": eid}}


async def _aset_tersusut(klien, pt, bulan=10):
    """Aset 10 jt / 25 bulan, disusutkan `bulan` kali mulai Jan 2026 (400.000 per bulan)."""
    r = await klien.post(URL, headers=pt["h"], json={
        "name": f"Mesin T9-{next(_n)}", "category": "Peralatan & Mesin", "acquisition_cost": 10 * JT,
        "acquisition_date": "2026-01-05", "useful_life_months": 25, "salvage_value": 0, "funding_source": "hutang",
        "entity_id": pt["id"]})
    assert r.status_code == 200, r.text
    aid = r.json()["id"]
    for m in range(1, bulan + 1):
        r = await klien.post(f"{URL}/run-depreciation", headers=pt["h"], json={"period": f"2026-{m:02d}",
                                                                               "asset_id": aid})
        assert r.status_code == 200 and r.json()["posted"] == 1, r.text
    return aid


async def _jurnal(db, source_id):
    je = await db.journal_entries.find_one({"source_type": "fixed_asset_disposal", "source_id": source_id,
                                            "status": {"$ne": "void"}}, {"_id": 0})
    return {(ln["account_code"], round(ln["debit"], 2), round(ln["credit"], 2)) for ln in (je or {}).get("lines", [])}


async def test_G6C_T9_U1_jual_tunai_berekening_ppn(klien, db, pt):
    aid = await _aset_tersusut(klien, pt)
    r = await klien.post(f"{URL}/{aid}/dispose", headers=pt["h"], json={
        "proceeds": 7 * JT, "date": "2026-10-31", "buyer_name": "CV Mesin Bekas", "payment": "kas",
        "bank_account_id": BA, "tax_mode": "ppn", "note": "dijual"})
    assert r.status_code == 200, r.text
    d = r.json()["disposal"]
    assert (d["proceeds"], d["ppn_amount"], d["total_received"], d["gain_loss"], d["buyer_name"], d["payment"]) == (
        7 * JT, 770_000, 7_770_000, 1 * JT, "CV Mesin Bekas", "kas")
    assert await _jurnal(db, aid) == {("1-2900", 4 * JT, 0), ("1-1100", 7_770_000, 0), ("1-2100", 0, 10 * JT),
                                      ("2-1200", 0, 770_000), ("4-9100", 0, 1 * JT)}
    kas = await db.cash_transactions.find({"ref_type": "fixed_asset_disposal", "ref_id": aid}, {"_id": 0}).to_list(5)
    assert len(kas) == 1 and (kas[0]["direction"], kas[0]["amount"], kas[0]["account_id"]) == ("in", 7_770_000, BA)
    assert d["cash_txn_id"] == kas[0]["id"] and kas[0]["gl_status"] == "not_required"
    je = await db.journal_entries.find_one({"source_type": "fixed_asset_disposal", "source_id": aid}, {"_id": 0})
    assert not (je.get("ref") or {}).get("kas_belum_tertaut")


async def test_G6C_T9_U2_hasil_tanpa_cara_terima_atau_rekening_400_tanpa_tulisan(klien, db, pt):
    aid = await _aset_tersusut(klien, pt, bulan=1)
    n_kas = await db.cash_transactions.count_documents({})
    for isi in ({"proceeds": 2 * JT}, {"proceeds": 2 * JT, "payment": "kas", "buyer_name": "Pembeli"},
                {"proceeds": 2 * JT, "payment": "kas", "bank_account_id": BA}):
        r = await klien.post(f"{URL}/{aid}/dispose", headers=pt["h"], json={**isi, "date": "2026-01-31"})
        assert r.status_code == 400, (isi, r.text)
    a = await db.fin_fixed_assets.find_one({"id": aid}, {"_id": 0})
    assert a["status"] == "active" and await db.cash_transactions.count_documents({}) == n_kas


async def test_G6C_T9_U3_piutang_belum_dipetakan_409(klien, db, pt):
    aid = await _aset_tersusut(klien, pt, bulan=1)
    r = await klien.post(f"{URL}/{aid}/dispose", headers=pt["h"], json={
        "proceeds": 2 * JT, "date": "2026-01-31", "payment": "piutang", "buyer_name": "PT Pembeli"})
    assert r.status_code == 409 and "Pemetaan Akun" in r.json()["detail"], r.text
    assert (await db.fin_fixed_assets.find_one({"id": aid}))["status"] == "active"


async def test_G6C_T9_U4_piutang_lalu_dilunasi_sebagian(klien, db, pt):
    from services import gl_mapping_service as glm
    from services import gl_service as gl
    await gl.create_account(SimpleNamespace(code="1-1295", name="Piutang Pelepasan Aset", type="asset",
                                            parent_code="1-1000", is_postable=True, description="", currency="IDR"),
                            entity_id=pt["id"])
    await glm.set_mapping("aset.piutang_pelepasan", pt["id"], "1-1295", "uji G6-C T9", AKTOR_UJI)
    aid = await _aset_tersusut(klien, pt)
    r = await klien.post(f"{URL}/{aid}/dispose", headers=pt["h"], json={
        "proceeds": 7 * JT, "date": "2026-10-31", "payment": "piutang", "buyer_name": "PT Pembeli Mesin"})
    assert r.status_code == 200, r.text
    assert await _jurnal(db, aid) == {("1-2900", 4 * JT, 0), ("1-1295", 7 * JT, 0), ("1-2100", 0, 10 * JT),
                                      ("4-9100", 0, 1 * JT)}
    assert r.json()["disposal"]["receivable_outstanding"] == 7 * JT
    r = await klien.post(f"{URL}/{aid}/disposal/terima", headers=pt["h"],
                         json={"amount": 3 * JT, "bank_account_id": BA, "date": "2026-11-05"})
    assert r.status_code == 200, r.text
    assert r.json()["disposal"]["receivable_outstanding"] == 4 * JT
    kas = await db.cash_transactions.find_one({"ref_type": "fixed_asset_disposal_receipt", "ref_id": aid}, {"_id": 0})
    je = await db.journal_entries.find_one({"source_type": "cash_transaction", "source_id": kas["id"]}, {"_id": 0})
    assert {(ln["account_code"], ln["debit"], ln["credit"]) for ln in je["lines"]} == {
        ("1-1100", 3 * JT, 0.0), ("1-1295", 0.0, 3 * JT)}
    r = await klien.post(f"{URL}/{aid}/disposal/terima", headers=pt["h"],
                         json={"amount": 5 * JT, "bank_account_id": BA, "date": "2026-11-06"})
    assert r.status_code == 400 and "sisa" in r.json()["detail"], r.text


async def test_G6C_T9_U5_tanpa_hasil_rumus_lama(klien, db, pt):
    aid = await _aset_tersusut(klien, pt, bulan=2)
    r = await klien.post(f"{URL}/{aid}/dispose", headers=pt["h"], json={"proceeds": 0, "date": "2026-02-28"})
    assert r.status_code == 200, r.text
    assert await _jurnal(db, aid) == {("1-2900", 800_000, 0), ("6-9500", 9_200_000, 0), ("1-2100", 0, 10 * JT)}
    assert await db.cash_transactions.count_documents({"ref_id": aid, "ref_type": "fixed_asset_disposal"}) == 0


async def test_G6C_T9_U6_jurnal_gagal_kas_tidak_yatim_ulang_posting_gagal(klien, db, pt, paksa_jurnal_gagal):
    aid = await _aset_tersusut(klien, pt, bulan=3)
    async with paksa_jurnal_gagal("sisip", entity_id=pt["id"], source_type="fixed_asset_disposal", kali=1):
        r = await klien.post(f"{URL}/{aid}/dispose", headers=pt["h"], json={
            "proceeds": 5 * JT, "date": "2026-03-31", "payment": "kas", "bank_account_id": BA, "buyer_name": "Toko A"})
    assert r.status_code == 409, r.text
    a = await db.fin_fixed_assets.find_one({"id": aid}, {"_id": 0})
    assert a["status"] == "disposing" and a["disposal_gl_status"] == "failed"
    assert await db.cash_transactions.count_documents({"ref_type": "fixed_asset_disposal", "ref_id": aid}) == 1
    r = await klien.post(f"/api/finance/posting-failures/fixed_asset_disposal/{aid}/retry", headers=pt["h"])
    assert r.status_code == 200, r.text
    a = await db.fin_fixed_assets.find_one({"id": aid}, {"_id": 0})
    assert a["status"] == "disposed" and a["disposal"]["total_received"] == 5 * JT
    assert await db.cash_transactions.count_documents({"ref_type": "fixed_asset_disposal", "ref_id": aid}) == 1
    # Dr akumulasi 1.200.000 + Dr kas 5.000.000 / Cr aset 10.000.000 → rugi 3.800.000
    assert await _jurnal(db, aid) == {("1-2900", 1_200_000, 0), ("1-1100", 5 * JT, 0), ("6-9500", 3_800_000, 0),
                                      ("1-2100", 0, 10 * JT)}


def test_G6C_T9_U7_nominal_aset_terdaftar():
    """Isian uang baru pelepasan berdokumen & ADP terdaftar di registri nominal (kelompok aset tetap)."""
    import nominal_registry as nr
    for k in ("proceeds", "ppn_amount", "gain_loss", "total_received", "receivable", "received",
              "receivable_outstanding", "in_progress_cost"):
        assert k in nr.KUNCI_ASET_TETAP, k
