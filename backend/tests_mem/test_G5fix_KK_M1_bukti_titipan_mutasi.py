"""Perbaikan tinjauan akhir G5 (kursi kas kecil M-1) — Bukti Kas Masuk dari Rekonsiliasi Bank untuk baris TITIPAN DANA.

Baris mutasi masuk yang dititipkan (`status: holding`) punya kas masuk sungguhan (`holding.cash_txn_id`, kas
`bank_statement_line` seq `holding`), tetapi `GET/POST /api/bukti-kas/mutasi/{line_id}` dulu hanya membaca baris
`matched` + `allocations[].txn_id` → 409 "belum dicocokkan" dan tombol Bukti kas tidak tampil (O7-4: bukti juga untuk
baris yang dicatat di Rekonsiliasi). Kini baris titipan mendapat BKM seperti baris lain; titipan yang dibatalkan (kas
batal, baris kembali `unmatched`) → 409 lagi. PT uji sendiri `ent_uji_g5fxkm`.
"""
import pytest

from services.book_date import tanggal_buku

pytestmark = pytest.mark.anyio
BASE = "/api/bukti-kas"
BANK = "ba_g5fxkm_bank"
HARI = tanggal_buku()


@pytest.fixture(scope="module")
async def pt(aplikasi, db, kepala_admin):
    from pembantu import pt_uji
    eid = await pt_uji("G5FXKM")
    await db.bank_accounts.insert_one({"id": BANK, "name": "BCA G5FXKM", "account_type": "bank", "cash_type": "kas_besar",
                                       "entity_id": eid, "is_active": True, "status": "active",
                                       "opening_balance": 1_000_000})
    return {"id": eid, "h": {**kepala_admin, "X-Entity-Id": eid}}


async def _baris_masuk(db, pt, lid, amount):
    await db.bank_statement_lines.insert_one({
        "id": lid, "bank_account_id": BANK, "entity_id": pt["id"], "stmt_date": HARI, "amount": float(amount),
        "direction": "in", "description": "transfer tanpa berita", "counterparty": "", "ref": "", "external_id": lid,
        "status": "unmatched", "allocations": [], "matched_txn_ids": [], "suggestions": [], "match_type": "",
        "created_at": "2026-11-10T03:00:00+00:00"})
    return lid


async def test_M1_titipan_dana_mendapat_bkm_dari_rekonsiliasi(klien, db, pt):
    lid = await _baris_masuk(db, pt, "stl_g5fxkm_1", 350_000)
    r = await klien.post(f"/api/bank-reconciliation/lines/{lid}/holding", headers=pt["h"], json={"note": "belum dikenal"})
    assert r.status_code == 200 and r.json()["status"] == "holding", r.text
    kas_id = r.json()["holding"]["cash_txn_id"]
    j = (await klien.get(f"{BASE}/mutasi/{lid}", headers=pt["h"])).json()
    assert j["status"] == "holding" and j["bisa_buat"] is True and j["bukti"] == [], j
    assert [k["cash_id"] for k in j["kas_belum"]] == [kas_id], j
    r = await klien.post(f"{BASE}/mutasi/{lid}", headers=pt["h"])
    assert r.status_code == 200, r.text
    j = r.json()
    assert len(j["bukti"]) == 1 and j["bisa_buat"] is False, j
    b = j["bukti"][0]
    assert (b["jenis"], b["direction"], b["total"], b["sumber"]) == ("bkm", "in", 350_000, f"mutasi:{lid}"), b
    kas = await db.cash_transactions.find_one({"id": kas_id}, {"_id": 0})
    assert kas["bukti_kas_id"] == b["id"]
    # klik ulang = bukti yang sama
    r = await klien.post(f"{BASE}/mutasi/{lid}", headers=pt["h"])
    assert r.status_code == 200 and [x["id"] for x in r.json()["bukti"]] == [b["id"]]
    assert await db.cash_vouchers.count_documents({"sumber": f"mutasi:{lid}"}) == 1


async def test_M1_titipan_dibatalkan_tanpa_kas_untuk_bukti(klien, db, pt):
    lid = await _baris_masuk(db, pt, "stl_g5fxkm_2", 125_000)
    r = await klien.post(f"/api/bank-reconciliation/lines/{lid}/holding", headers=pt["h"], json={"note": ""})
    assert r.status_code == 200, r.text
    r = await klien.post(f"/api/bank-reconciliation/lines/{lid}/holding/cancel", headers=pt["h"])
    assert r.status_code == 200 and r.json()["status"] == "unmatched", r.text
    j = (await klien.get(f"{BASE}/mutasi/{lid}", headers=pt["h"])).json()
    assert j["bisa_buat"] is False and j["kas_belum"] == [] and j["bukti"] == [], j
    r = await klien.post(f"{BASE}/mutasi/{lid}", headers=pt["h"])
    assert r.status_code == 409 and "belum dicocokkan" in r.json()["detail"], r.text
