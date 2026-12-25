"""G1-A T2 — 09-CC-01 (keputusan B7): pengembalian dana uang muka pemasok lewat kasus keuangan diperiksa terhadap sisa
uang muka pemasok itu DI PT KASUS (buku pembantu `supplier_advance_service`), bukan `suppliers.advance_balance` (satu
angka untuk semua PT). PT yang bukan asal uang muka ditolak.

Rencana `docs/superpowers/plans/2026-11-29-g1-a-uang-cepat.md` Task 2.

Persiapan: dua PT uji **A** (`G1A2A`) dan **B** (`G1A2B`), masing-masing rekening bank (FIXTURE, pola `test_KB4_3`).
Pemasok **S** satu kartu untuk semua PT (`entity_id: "all"`, FIXTURE, `advance_balance` 0) — bentuk yang dipaksakan
rancangan vendor biaya untuk vendor non-produk, jadi kasus PT mana pun boleh menunjuknya (`assert_case_refs`). Uang muka
lewat ALUR kasus "lebih bayar pemasok" (`uang_muka_supplier`).

Hitung tangan:
  * uang muka 500.000 di PT A → buku pembantu A = 500.000, B = 0; `advance_balance` S = 500.000 (semua PT).
  * U1: refund 300.000 di PT B → sisa B 0 < 300.000 → ditolak; asal uang muka = PT A.
  * U2: refund 300.000 di PT A → sisa A 500.000 ≥ 300.000 → diterima; buku pembantu A = 500.000 − 300.000 = 200.000.
  * U3: uang muka 400.000 di PT B (B = 400.000, A = 200.000, `advance_balance` = 600.000); refund 300.000 di PT A
        → sisa A 200.000 < 300.000 → ditolak, walau `advance_balance` 600.000 cukup.
"""
from __future__ import annotations

import pytest

from core_utils import now_iso
from pembantu import pt_uji

pytestmark = pytest.mark.anyio

SUP = "sup_g1a2"


def _h(kepala: dict, eid: str) -> dict:
    return {**kepala, "X-Entity-Id": eid}


async def _pt(db, kode: str) -> str:
    from services.entity_lifecycle_service import invalidate_status_cache
    eid = await pt_uji(kode)
    k = kode.lower()
    if not await db.bank_accounts.find_one({"id": f"rek_{k}"}):
        await db.bank_accounts.insert_one(
            {"id": f"rek_{k}", "name": f"Bank {kode}", "entity_id": eid, "account_type": "bank",
             "cash_type": "kas_besar", "is_active": True, "opening_balance": 0, "created_at": "2000-01-01T00:00:00"})
    invalidate_status_cache()
    return eid


@pytest.fixture(scope="module")
async def dunia(db, kepala_admin):
    from services import amendment_service
    await amendment_service.ensure_reasons()   # label alasan baku (`supplier_advance`)
    a = await _pt(db, "G1A2A")
    b = await _pt(db, "G1A2B")
    await db.suppliers.insert_one({"id": SUP, "name": "Pemasok G1A2", "code": "SG1A2", "entity_id": "all",
                                   "status": "active", "advance_balance": 0.0, "payment_term_code": "NET30",
                                   "created_at": now_iso()})
    return {"a": a, "b": b}


async def _kasus(klien, kepala, eid: str, aksi: str, nominal: float):
    """ALUR: kasus "lebih bayar pemasok" → uang muka / pengembalian dana. → (kasus, jawaban resolve)."""
    h = _h(kepala, eid)
    if aksi == "uang_muka_supplier":   # P1-F — uang muka hanya dari kelebihan bayar yang nyata
        from db import db as _db
        from pembantu_lebih_bayar import lebih_bayar
        await lebih_bayar(_db, SUP, eid, nominal)
    r = await klien.post("/api/finance-cases", headers=h, json={
        "case_type": "lebih_bayar_supplier", "amount": nominal, "supplier_id": SUP, "entity_id": eid,
        "source": {"kind": "manual", "label": f"uji G1A2 {aksi}"}})
    assert r.status_code == 200, r.text
    case = r.json()
    isi = {"action": aksi, "reason_code": "supplier_advance", "supplier_id": SUP, "amount": nominal}
    if aksi == "terima_refund_supplier":
        isi["account_id"] = f"rek_{eid.replace('ent_uji_', '')}"
    r = await klien.post(f"/api/finance-cases/{case['id']}/resolve", headers=h, json=isi)
    return case, r


async def _sisa(eid: str) -> float:
    from services import supplier_advance_service as sas
    sl = await sas.subledger(eid)
    return next((r["sisa"] for r in sl["baris"] if r["supplier_id"] == SUP), 0.0)


async def _jejak(db, case_id: str) -> dict:
    """Jumlah kas kasus + jurnal yang lahir darinya (jurnal kas `cash_transaction` dan jurnal `finance_case`)."""
    kas = [t["id"] async for t in db.cash_transactions.find({"ref_type": "finance_case", "ref_id": case_id},
                                                            {"_id": 0, "id": 1})]
    je = await db.journal_entries.count_documents({"status": {"$ne": "void"}, "$or": [
        {"source_type": "cash_transaction", "source_id": {"$in": kas}},
        {"source_type": "finance_case", "source_id": {"$regex": f"^{case_id}"}}]})
    return {"kas": len(kas), "jurnal": je}


async def test_G1A_T2_U0_uang_muka_di_pt_a(klien, db, kepala_admin, dunia):
    _c, r = await _kasus(klien, kepala_admin, dunia["a"], "uang_muka_supplier", 500_000)
    assert r.status_code == 200 and r.json()["status"] == "resolved", r.text
    assert (await _sisa(dunia["a"]), await _sisa(dunia["b"])) == (500_000.0, 0.0)
    sup = await db.suppliers.find_one({"id": SUP}, {"_id": 0})
    assert sup["advance_balance"] == 500_000.0


async def test_G1A_T2_U1_refund_di_pt_bukan_asal_ditolak(klien, db, kepala_admin, dunia):
    case, r = await _kasus(klien, kepala_admin, dunia["b"], "terima_refund_supplier", 300_000)
    assert r.status_code == 400, r.text
    pesan = r.json()["detail"]
    assert "Rp 300.000" in pesan and "Rp 0" in pesan and "Uji G1A2A" in pesan, pesan
    # PERIKSA gagal = tidak ada tulisan apa pun
    assert await _jejak(db, case["id"]) == {"kas": 0, "jurnal": 0}
    assert (await db.suppliers.find_one({"id": SUP}, {"_id": 0}))["advance_balance"] == 500_000.0
    fresh = await db.finance_cases.find_one({"id": case["id"]}, {"_id": 0})
    assert fresh["status"] != "resolved" and not (fresh.get("resolution_intent") or {}).get("status") == "pending"
    assert await _sisa(dunia["b"]) == 0.0


async def test_G1A_T2_U2_refund_di_pt_asal_diterima(klien, db, kepala_admin, dunia):
    case, r = await _kasus(klien, kepala_admin, dunia["a"], "terima_refund_supplier", 300_000)
    assert r.status_code == 200 and r.json()["status"] == "resolved", r.text
    assert await _jejak(db, case["id"]) == {"kas": 1, "jurnal": 1}     # hasil tunggal
    assert await _sisa(dunia["a"]) == 200_000.0
    assert (await db.suppliers.find_one({"id": SUP}, {"_id": 0}))["advance_balance"] == 200_000.0


async def test_G1A_T2_U3_sisa_per_pt_bukan_saldo_gabungan(klien, db, kepala_admin, dunia):
    _c, r = await _kasus(klien, kepala_admin, dunia["b"], "uang_muka_supplier", 400_000)
    assert r.status_code == 200, r.text
    assert (await db.suppliers.find_one({"id": SUP}, {"_id": 0}))["advance_balance"] == 600_000.0
    case, r = await _kasus(klien, kepala_admin, dunia["a"], "terima_refund_supplier", 300_000)
    assert r.status_code == 400, r.text
    assert "Rp 200.000" in r.json()["detail"], r.json()["detail"]
    assert await _jejak(db, case["id"]) == {"kas": 0, "jurnal": 0}
    # di PT B (asal 400.000) refund 300.000 boleh
    case, r = await _kasus(klien, kepala_admin, dunia["b"], "terima_refund_supplier", 300_000)
    assert r.status_code == 200, r.text
    assert (await _sisa(dunia["a"]), await _sisa(dunia["b"])) == (200_000.0, 100_000.0)


async def test_G1A_T2_U4_niat_refund_lain_yang_tertunda_ikut_mengurangi(db, dunia):
    """Kasus refund lain di PT yang sama yang niatnya masih `pending` (jurnal belum terbit) ikut mengurangi sisa — dua
    kasus tidak bisa sama-sama mengembalikan uang muka yang sama."""
    from services import supplier_advance_service as sas
    await db.finance_cases.insert_one({   # FIXTURE: kasus lain, niat refund 150.000 tertunda di PT A
        "id": "fc_g1a2_tunda", "number": "FC-G1A2-T", "entity_id": dunia["a"], "supplier_id": SUP,
        "case_type": "lebih_bayar_supplier", "status": "in_progress",
        "resolution_intent": {"status": "pending", "action": "terima_refund_supplier",
                              "payload": {"supplier_id": SUP, "amount": 150_000}}})
    try:
        assert await sas.sisa_pemasok(dunia["a"], SUP) == 50_000.0                 # 200.000 − 150.000
        assert await sas.sisa_pemasok(dunia["a"], SUP, kecuali_kasus="fc_g1a2_tunda") == 200_000.0
    finally:
        await db.finance_cases.delete_one({"id": "fc_g1a2_tunda"})


# ── 02 §1 — gagal di langkah PERIKSA (periode tertutup) → tanpa tulisan; diulang → hasil tunggal ─────────────────────
async def test_G1A_T2_U5_periode_tertutup_lalu_diulang_hasil_tunggal(klien, db, kepala_admin, dunia, paksa_jurnal_gagal):
    from services.book_date import tanggal_buku
    a = dunia["a"]
    sebelum = await _sisa(a)                       # 200.000 (U2) — refund 100.000 masih di dalam sisa
    async with paksa_jurnal_gagal("periode", entity_id=a, period_key=tanggal_buku()[:7]):
        case, r = await _kasus(klien, kepala_admin, a, "terima_refund_supplier", 100_000)
        assert r.status_code == 409, r.text
        assert await _jejak(db, case["id"]) == {"kas": 0, "jurnal": 0}
    r = await klien.post(f"/api/finance-cases/{case['id']}/resolve", headers=_h(kepala_admin, a), json={
        "action": "terima_refund_supplier", "reason_code": "supplier_advance", "supplier_id": SUP,
        "amount": 100_000, "account_id": "rek_g1a2a"})
    assert r.status_code == 200 and r.json()["status"] == "resolved", r.text
    assert await _jejak(db, case["id"]) == {"kas": 1, "jurnal": 1}
    assert await _sisa(a) == round(sebelum - 100_000, 2)
