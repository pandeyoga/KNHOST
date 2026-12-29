"""G6-C T2 (RB-2; keputusan F6, O5-1, O0-1, G2-D potret) — tagihan biaya dari mutasi menghormati kontrol dua orang.

Rencana `docs/superpowers/plans/2026-11-29-g6-c-tagihan-mutasi-aset.md` Tugas 2. Di atas batas
`kontrol.tagihan_biaya.batas_nominal` (bawaan Rp 1.000.000) tagihan dari mutasi MENUNGGU orang kedua: tidak ada kas,
baris mutasi DITAHAN (penanda `dari_mutasi` menunggu persetujuan). Disetujui orang lain → tagihan diposting, lalu
dibayar dari baris yang sama (pembayar tercatat = pengaju) dan baris tertaut. Ditolak → draf, baris tetap ditahan;
dibatalkan di layar tagihan → baris bebas dan generasi naik.

Peran uji Tanpa Acuan {cash: view, expense_bill: view, create, update, approve, reject, pay}; akun A (pengaju) dan C
(orang kedua) — dua pemegang izin setuju di PT itu, jadi aturan O0-1 menuntut orang kedua. Mutasi Rp 3.000.000:
  jurnal tagihan Dr 6-4100 3.000.000 / Cr 2-1120 3.000.000; kas bayar Dr 2-1120 / Cr 1-1100 3.000.000.
"""
import itertools

import pytest

from pembantu import pt_uji
from services import config_resolver as resolver

pytestmark = pytest.mark.anyio
BA = "ba_g6c_t2"
BASE = "/api/bank-reconciliation/lines"
TGL = "2026-11-12"
_n = itertools.count(1)


@pytest.fixture(scope="module")
async def pt(aplikasi, db, kepala_admin, klien, akun, sesi, peran_tanpa_acuan):
    eid = await pt_uji("G6CT2")
    await db.bank_accounts.insert_one({"id": BA, "name": "BCA Biaya T2", "account_type": "bank", "cash_type": "bank",
                                       "bank_name": "BCA", "entity_id": eid, "is_active": True, "status": "active",
                                       "opening_balance": 0})
    await resolver.set_value("tagihan_biaya.aktif", True, scope_type="entity", scope_id=eid, actor="uji",
                             reason="uji G6-C T2")
    r = await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Listrik G6C T2"})
    assert r.status_code == 200, r.text
    rid = await peran_tanpa_acuan({"cash": ["view"], "expense_bill": ["view", "create", "update", "approve", "reject",
                                                                      "pay"]}, label="G6C T2 staf tagihan biaya")
    ua, uc = await akun(rid, entitas=(eid,)), await akun(rid, entitas=(eid,))
    return {"id": eid, "vid": r.json()["id"], "a": await sesi(ua, entitas=eid), "c": await sesi(uc, entitas=eid),
            "nama_a": ua["name"]}


async def _baris(db, ent, nominal=3_000_000) -> str:
    i = next(_n)
    lid = f"stl_g6ct2_{i}"
    await db.bank_statement_lines.insert_one({
        "id": lid, "bank_account_id": BA, "entity_id": ent, "stmt_date": TGL, "amount": float(nominal),
        "direction": "out", "description": f"PLN {i}", "counterparty": "", "ref": "", "external_id": f"g6ct2-{i}",
        "status": "unmatched", "allocations": [], "matched_txn_ids": [], "suggestions": [], "match_type": "",
        "created_at": "2026-11-12T03:00:00+00:00"})
    return lid


def _isi(vid, nominal=3_000_000):
    return {"jenis": "tagihan_biaya_baru", "tagihan": {
        "vendor_id": vid, "tax_mode": "non_ppn", "ppn_amount": 0,
        "lines": [{"description": "Listrik kantor", "expense_account_code": "6-4100", "amount": nominal}]}}


async def _line(db, lid):
    return await db.bank_statement_lines.find_one({"id": lid}, {"_id": 0})


async def _ajukan(klien, db, pt):
    lid = await _baris(db, pt["id"])
    r = await klien.post(f"{BASE}/{lid}/catat", headers=pt["a"], json=_isi(pt["vid"]))
    assert r.status_code == 200 and r.json()["hasil"] == "diajukan", r.text
    return lid, (await _line(db, lid))["dari_mutasi"]["doc_id"]


async def test_G6C_T2_U1_di_atas_batas_diajukan_tanpa_kas(klien, db, pt):
    lid, bid = await _ajukan(klien, db, pt)
    b = await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
    assert b["status"] == "pending_approval" and b["kontrol_potret"]["dua_orang"] is True
    assert await db.cash_transactions.count_documents({"ref_id": bid}) == 0
    assert await db.journal_entries.count_documents({"source_id": bid}) == 0
    ln = await _line(db, lid)
    assert ln["status"] == "unmatched" and ln["dari_mutasi"]["status"] == "menunggu_persetujuan"
    assert "saga_lock" not in ln


async def test_G6C_T2_U2_disetujui_orang_lain_dibayar_dan_tertaut(klien, db, pt):
    lid, bid = await _ajukan(klien, db, pt)
    r = await klien.post(f"/api/expense-bills/{bid}/approve", headers=pt["c"])
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "paid", r.json()["status"]
    b = await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
    kas = await db.cash_transactions.find({"ref_id": bid, "status": {"$ne": "void"}}, {"_id": 0}).to_list(5)
    assert len(kas) == 1 and kas[0]["amount"] == 3_000_000 and kas[0]["account_id"] == BA
    assert [p["paid_by"] for p in b["payments"]] == [pt["nama_a"]]
    ln = await _line(db, lid)
    assert ln["status"] == "matched" and ln["dari_mutasi"]["status"] == "tertaut"
    assert ln["allocations"] == [{"txn_id": kas[0]["id"], "amount": 3_000_000.0}]


async def test_G6C_T2_U3_pengaju_tidak_bisa_menyetujui(klien, db, pt):
    lid, bid = await _ajukan(klien, db, pt)
    r = await klien.post(f"/api/expense-bills/{bid}/approve", headers=pt["a"])
    assert r.status_code == 403, r.text
    assert (await _line(db, lid))["status"] == "unmatched"


async def test_G6C_T2_U4_ditolak_lalu_diajukan_ulang_dari_layar_tagihan(klien, db, pt):
    lid, bid = await _ajukan(klien, db, pt)
    r = await klien.post(f"/api/vendor-bills/{bid}/reject", headers=pt["c"], json={"notes": "nomor faktur kurang"})
    assert r.status_code == 200 and r.json()["status"] == "draft", r.text
    ln = await _line(db, lid)
    assert ln["status"] == "unmatched" and ln["dari_mutasi"]["doc_id"] == bid
    # total tagihan dari mutasi tidak boleh berubah dari nominal mutasi
    isi = _isi(pt["vid"], nominal=2_500_000)["tagihan"]
    r = await klien.patch(f"/api/expense-bills/{bid}", headers=pt["a"], json=isi)
    assert r.status_code == 400 and "nominal mutasi" in r.json()["detail"], r.text
    await resolver.set_value("kontrol.tagihan_biaya.batas_nominal", 5_000_000, scope_type="entity",
                             scope_id=pt["id"], actor="uji", reason="uji G6-C T2 batas")
    try:
        r = await klien.post(f"/api/vendor-bills/{bid}/submit", headers=pt["a"])
        assert r.status_code == 200 and r.json()["status"] == "paid", r.text
    finally:
        await resolver.set_value("kontrol.tagihan_biaya.batas_nominal", 1_000_000, scope_type="entity",
                                 scope_id=pt["id"], actor="uji", reason="uji G6-C T2 batas pulih")
    ln = await _line(db, lid)
    assert ln["status"] == "matched" and ln["match_type"] == "dokumen"
    assert await db.cash_transactions.count_documents({"ref_id": bid, "status": {"$ne": "void"}}) == 1


async def test_G6C_T2_U5_dibatalkan_di_layar_tagihan_baris_bebas(klien, db, pt):
    lid, bid = await _ajukan(klien, db, pt)
    r = await klien.post(f"/api/vendor-bills/{bid}/cancel", headers=pt["a"], json={"notes": "salah pemasok"})
    assert r.status_code == 200 and r.json()["status"] == "cancelled", r.text
    ln = await _line(db, lid)
    assert ln["status"] == "unmatched" and not ln.get("dari_mutasi") and ln["catat_generasi"] == 1
    r = await klien.post(f"{BASE}/{lid}/catat", headers=pt["a"], json=_isi(pt["vid"]))
    assert r.status_code == 200, r.text
    baru = (await _line(db, lid))["dari_mutasi"]["doc_id"]
    assert baru != bid


async def test_G6C_T2_U6_baris_ditahan_tidak_bisa_dibayar_lewat_bayar_pemasok(klien, db, pt, kepala_admin):
    lid, _bid = await _ajukan(klien, db, pt)
    h = {**kepala_admin, "X-Entity-Id": pt["id"]}
    # PP-15 — memang tagihan lain yang nilainya sama dengan yang dari mutasi: pertanyaannya dijawab tetap.
    r = await klien.post("/api/expense-bills", headers={**h, "X-Tetap-Catat": "1"}, json={
        "vendor_id": pt["vid"], "bill_date": TGL, "tax_mode": "non_ppn",
        "lines": [{"description": "Listrik gudang", "expense_account_code": "6-4100", "amount": 3_000_000}]})
    assert r.status_code == 200, r.text
    lain = r.json()["id"]
    r = await klien.post(f"/api/vendor-bills/{lain}/submit", headers=h)
    assert r.status_code == 200, r.text
    if r.json()["status"] == "pending_approval":   # admin memegang izin putus sendiri
        assert (await klien.post(f"/api/expense-bills/{lain}/approve", headers=h)).status_code == 200
    r = await klien.post(f"/api/vendor-bills/{lain}/pay", headers={**h, "Idempotency-Key": "g6ct2-u6"}, json={
        "amount": 3_000_000, "paid_at": TGL, "bank_account_id": BA, "method": "transfer", "bank_line_id": lid})
    assert r.status_code == 409, r.text
    assert await db.cash_transactions.count_documents({"ref_id": lain}) == 0
