"""G6-C putaran perbaikan 1, butir 1 (Critical T6/T3; ruling pemimpin) — "Batalkan pencatatan" tagihan biaya dari mutasi
menjalankan SEMUA penolakan pembatalan tagihan SEBELUM kas pembayaran dibalik, dan inti "Batalkan pembayaran" tagihan
hanya ada di satu tempat (`services/bill_payment_void_service.py`, dipakai router `vendor_bills` dan batal dari mutasi).

Diangkat dari probe peninjau `probe-c1` A (aset dari tagihan sudah disusutkan) dan B (alasan lolos huruf minimal
pengaturan tetapi kurang dari 5 karakter pembatalan tagihan). Harapan: 409/400 TANPA perubahan apa pun — kas pembayaran
tetap hidup, tagihan tetap lunas, baris mutasi tetap tertaut.
"""
import itertools
from pathlib import Path

import pytest

from pembantu import pt_uji
from services import config_resolver as resolver

pytestmark = pytest.mark.anyio
BA = "ba_g6c_p101"
BASE = "/api/bank-reconciliation/lines"
TGL = "2026-11-10"
ROOT = Path(__file__).resolve().parents[2]
_n = itertools.count(1)


@pytest.fixture(scope="module")
async def pt(aplikasi, db, kepala_admin, klien):
    eid = await pt_uji("G6CP101")
    await db.bank_accounts.insert_one({"id": BA, "name": "BCA P1", "account_type": "bank", "cash_type": "bank",
                                       "bank_name": "BCA", "entity_id": eid, "is_active": True, "status": "active",
                                       "opening_balance": 0})
    for k, v in (("tagihan_biaya.aktif", True), ("kontrol.tagihan_biaya.batas_nominal", 100_000_000)):
        await resolver.set_value(k, v, scope_type="entity", scope_id=eid, actor="uji", reason="uji G6-C P1")
    r = await klien.post("/api/expense-vendors", headers=kepala_admin, json={"name": "Dealer G6C P1"})
    assert r.status_code == 200, r.text
    return {"id": eid, "h": {**kepala_admin, "X-Entity-Id": eid}, "vid": r.json()["id"]}


async def _catat(klien, db, pt, nominal, baris):
    i = next(_n)
    lid = f"stl_g6cp101_{i}"
    await db.bank_statement_lines.insert_one({
        "id": lid, "bank_account_id": BA, "entity_id": pt["id"], "stmt_date": TGL, "amount": float(nominal),
        "direction": "out", "description": f"TRF {i}", "counterparty": "", "ref": "", "external_id": f"g6cp101-{i}",
        "status": "unmatched", "allocations": [], "matched_txn_ids": [], "suggestions": [], "match_type": "",
        "created_at": "2026-11-10T03:00:00+00:00"})
    r = await klien.post(f"{BASE}/{lid}/catat", headers=pt["h"], json={"jenis": "tagihan_biaya_baru", "tagihan": {
        "vendor_id": pt["vid"], "tax_mode": "non_ppn", "ppn_amount": 0, "lines": [baris]}})
    assert r.status_code == 200 and r.json()["hasil"] == "dicatat", r.text
    ln = await db.bank_statement_lines.find_one({"id": lid}, {"_id": 0})
    return lid, ln["dari_mutasi"]["doc_id"], ln["dari_mutasi"]["cash_txn_id"]


async def _tidak_berubah(db, lid, bid, kas_id):
    kas = await db.cash_transactions.find_one({"id": kas_id}, {"_id": 0})
    assert kas["status"] != "void" and not kas.get("void_journal_entry_id")
    assert await db.journal_entries.count_documents({"source_type": "cash_transaction_void", "source_id": kas_id}) == 0
    b = await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
    assert b["status"] == "paid" and not any(p.get("voided") for p in b["payments"]) and "saga_lock" not in b
    ln = await db.bank_statement_lines.find_one({"id": lid}, {"_id": 0})
    assert ln["status"] == "matched" and ln["dari_mutasi"]["doc_id"] == bid and ln["dari_mutasi"]["status"] == "tertaut"


async def test_G6C_P1_01_U1_aset_sudah_disusutkan_409_tanpa_perubahan(klien, db, pt):
    lid, bid, kas_id = await _catat(klien, db, pt, 12_000_000, {
        "jenis": "aset", "description": "Mobil boks", "amount": 12_000_000, "category": "Kendaraan",
        "asset_name": "Mobil boks"})
    a = await db.fin_fixed_assets.find_one({"acquisition_bill.bill_id": bid}, {"_id": 0})
    r = await klien.post("/api/fixed-assets/run-depreciation", headers=pt["h"],
                         json={"period": "2026-11", "asset_id": a["id"]})
    assert r.json()["posted"] == 1, r.text
    r = await klien.post(f"{BASE}/{lid}/catat/batal", headers=pt["h"], json={"reason": "salah dealer mobilnya"})
    assert r.status_code == 409 and "disusutkan" in r.json()["detail"], r.text
    await _tidak_berubah(db, lid, bid, kas_id)


async def test_G6C_P1_01_U2_alasan_kurang_400_tanpa_perubahan(klien, db, pt):
    lid, bid, kas_id = await _catat(klien, db, pt, 900_000, {
        "description": "Jasa servis", "expense_account_code": "6-4100", "amount": 900_000})
    await resolver.set_value("payment.alasan_min_huruf", 3, scope_type="entity", scope_id=pt["id"], actor="uji",
                             reason="uji G6-C P1 alasan")
    try:
        r = await klien.post(f"{BASE}/{lid}/catat/batal", headers=pt["h"], json={"reason": "abcd"})
    finally:
        await resolver.set_value("payment.alasan_min_huruf", 5, scope_type="entity", scope_id=pt["id"], actor="uji",
                                 reason="uji G6-C P1 alasan pulih")
    assert r.status_code == 400 and "Alasan" in r.json()["detail"], r.text
    await _tidak_berubah(db, lid, bid, kas_id)


async def test_G6C_P1_01_U3_pagar_uang_muka_409_tanpa_perubahan(klien, db, pt):
    lid, bid, kas_id = await _catat(klien, db, pt, 800_000, {
        "description": "Jasa kebersihan", "expense_account_code": "6-4100", "amount": 800_000})
    # FIXTURE — kas uang muka (lebih bayar) tagihan ini, pola pagar router `ap_advance`
    await db.cash_transactions.insert_one({"id": "cash_g6cp101_adv", "ref_type": "ap_advance", "ref_id": bid,
                                           "entity_id": pt["id"], "status": "posted", "amount": 1000.0,
                                           "direction": "out"})
    try:
        r = await klien.post(f"{BASE}/{lid}/catat/batal", headers=pt["h"], json={"reason": "salah pemasok jasa"})
        assert r.status_code == 409 and "uang muka" in r.json()["detail"], r.text
        await _tidak_berubah(db, lid, bid, kas_id)
    finally:
        await db.cash_transactions.delete_one({"id": "cash_g6cp101_adv"})
    r = await klien.post(f"{BASE}/{lid}/catat/batal", headers=pt["h"], json={"reason": "salah pemasok jasa"})
    assert r.status_code == 200, r.text
    assert (await db.vendor_bills.find_one({"id": bid}))["status"] == "cancelled"


def test_G6C_P1_01_U4_inti_batal_bayar_satu_tempat():
    """SATU layanan batal bayar tagihan (`bill_payment_void_service`): router & layanan tagihan biaya tidak menyalinnya,
    dan efek kasnya lewat klaim kas bersyarat G6-A (`kas_void_klaim`) — pembalik kas tidak ditulis ulang di layanan."""
    for rel in ("backend/routers/vendor_bills.py", "backend/services/expense_bill_service.py",
                "backend/services/bill_payment_void_service.py"):
        teks = (ROOT / rel).read_text()
        assert "post_cash_void(" not in teks and "kvk.klaim(" not in teks, rel
    inti = (ROOT / "backend/services/bill_payment_void_service.py").read_text()
    for kata in ("kvk.batalkan(", "kvk.periksa_pembalik(", "kvk.terputus(", "tanggal_pembalik(", "ap_advance",
                 "batalkan_potongan(", "dari_kontrabon(pay)"):
        assert kata in inti, kata
    router = (ROOT / "backend/routers/vendor_bills.py").read_text()
    assert "bpv.batalkan_pembayaran(" in router and "kvk." not in router and "import kas_void_klaim" not in router
    ebs = (ROOT / "backend/services/expense_bill_service.py").read_text()
    assert "bpv.jalankan(" in ebs and "bpv.periksa(" in ebs


async def test_G6C_P1_01_U5_pembalik_kas_gagal_dari_mutasi_kas_dipulihkan(klien, db, pt, monkeypatch):
    """Penyatuan dengan G6-A (`kas_void_klaim`) — batal pencatatan dari mutasi yang pembalik kasnya GAGAL: 409, kas
    dipulihkan ke status sebelum klaim (tanpa `void_klaim`), tagihan tetap lunas & tidak batal, tautan baris dipulihkan.
    Sesudah penyebabnya diperbaiki, batal yang sama berhasil dengan SATU pembalik kas."""
    from services import gl_service as gl
    lid, bid, kas_id = await _catat(klien, db, pt, 2_500_000, {
        "description": "Sewa gudang", "expense_account_code": "6-4100", "amount": 2_500_000})

    async def _gagal(txn_id, **kw):
        raise RuntimeError("akun pembalik nonaktif (tiruan)")
    monkeypatch.setattr(gl, "post_cash_void", _gagal)
    r = await klien.post(f"{BASE}/{lid}/catat/batal", headers=pt["h"], json={"reason": "salah pemasok gudang"})
    assert r.status_code == 409 and "Tidak ada yang dibatalkan" in r.json()["detail"], r.text
    await _tidak_berubah(db, lid, bid, kas_id)
    kas = await db.cash_transactions.find_one({"id": kas_id}, {"_id": 0})
    assert "void_klaim" not in kas and "status_sebelum_void" not in kas
    monkeypatch.undo()
    r = await klien.post(f"{BASE}/{lid}/catat/batal", headers=pt["h"], json={"reason": "salah pemasok gudang"})
    assert r.status_code == 200, r.text
    kas = await db.cash_transactions.find_one({"id": kas_id}, {"_id": 0})
    assert kas["status"] == "void" and "void_klaim" not in kas and kas.get("void_journal_entry_id")
    assert await db.journal_entries.count_documents({"source_type": "cash_transaction_void", "source_id": kas_id,
                                                     "status": {"$ne": "void"}}) == 1
    assert (await db.vendor_bills.find_one({"id": bid}, {"_id": 0}))["status"] == "cancelled"
