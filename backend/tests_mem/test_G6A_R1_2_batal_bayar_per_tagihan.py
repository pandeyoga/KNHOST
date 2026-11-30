"""G6-A putaran perbaikan 1 butir 2 (putusan pemimpin) — batal bayar PER TAGIHAN (`void_vendor_bill_payment`) memakai
klaim kas bersyarat `kas_void_klaim`, seperti batal bayar kontrabon (T3).

Dulu: tagihan diklaim DAN langsung dibuka (`amount_paid` turun, status `posted`) lalu pembalik kas diterbitkan tanpa
`try`, lalu kas ditulis `void` tanpa syarat. Probe a1 P3: pembalik gagal → 500, tagihan sudah terbuka, kas masih
`posted`, tanpa pembalik (buku pembantu hutang ≠ buku besar). Probe a1 P4: pencocok mutasi bank (CAS `status != void`)
yang datang di sela pembalik menempel → kas `void` padahal `reconciled_amount` 700.000.

Sekarang: PERIKSA (periode + baris pembalik) → klaim saga TAGIHAN berprasyarat pembayaran belum batal → kas diklaim
bersyarat → pembalik tahan-gagal → kas selesai → tagihan dibuka bersyarat token kunci (+ kunci dicabut). Pembalik gagal →
kas dipulihkan, tagihan TIDAK dibuka, kunci dilepas, 409 — ulangi sesudah penyebabnya diperbaiki.

Hitungan: tagihan biaya Rp 700.000 dibayar lunas Rp 700.000 (Dr 2-1120 / Cr Bank). Batal berhasil → satu pembalik
(Dr Bank 700.000 / Cr 2-1120 700.000), `amount_paid` 0, saldo 2-1120 tagihan = 700.000 (buku besar) = sisa tagihan.
"""
import pytest

from core_utils import now_iso
from g4fix_kontrabon_bantu import BARIS, REK, siapkan

SIMPAN: dict = {}


@pytest.fixture(scope="module")
async def siap(klien, db, kepala_admin):
    SIMPAN.clear()
    SIMPAN.update(await siapkan(klien, db, kepala_admin, "G6A-R1-2"))
    SIMPAN["n"] = 0
    return SIMPAN


async def _lunas(klien, s):
    s["n"] += 1
    h = s["h"]
    r = await klien.post("/api/expense-bills", headers=h, json={
        "vendor_id": s["vid"], "supplier_invoice_no": f"INV-G6A-R12-{s['n']}", "bill_date": now_iso()[:10],
        "lines": BARIS, "tax_mode": "non_ppn"})
    assert r.status_code == 200, r.text
    r = await klien.post(f"/api/expense-bills/{r.json()['id']}/submit", headers=h)
    assert r.status_code == 200 and r.json()["status"] == "posted", r.text
    bid = r.json()["id"]
    r = await klien.post(f"/api/vendor-bills/{bid}/pay", headers={**h, "Idempotency-Key": f"g6a-r12-{bid}"},
                         json={"amount": 700000, "paid_at": now_iso()[:10], "bank_account_id": REK, "method": "transfer"})
    assert r.status_code == 200, r.text
    return bid, r.json()["payments"][-1]


async def _batal(klien, s, bid, pid):
    return await klien.post(f"/api/vendor-bills/{bid}/payments/{pid}/void", headers=s["h"],
                            json={"notes": "salah rekening bayar"})


async def _pembalik(db, kas_id):
    return await db.journal_entries.count_documents({"source_type": "cash_transaction_void", "source_id": kas_id,
                                                     "status": {"$ne": "void"}})


async def _tidak_berubah(db, bid, pay):
    b = await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
    assert b["status"] == "paid" and b["amount_paid"] == 700_000 and "saga_lock" not in b, b.get("saga_lock")
    assert not next(p for p in b["payments"] if p["id"] == pay["id"]).get("voided")
    kas = await db.cash_transactions.find_one({"id": pay["cash_txn_id"]}, {"_id": 0})
    assert kas["status"] == "posted" and "void_klaim" not in kas and "status_sebelum_void" not in kas
    assert await _pembalik(db, kas["id"]) == 0


async def test_G6A_R1_2_U1_pembalik_gagal_tagihan_tidak_dibuka(klien, db, siap, monkeypatch):
    """Probe a1 P3 — pembalik kas gagal → 409; tagihan tetap lunas, kas tetap `posted`, tanpa pembalik, kunci dilepas."""
    from services import gl_service as gl
    bid, pay = await _lunas(klien, siap)

    async def _gagal(txn_id, **kw):
        raise RuntimeError("akun pembalik nonaktif (tiruan)")
    monkeypatch.setattr(gl, "post_cash_void", _gagal)
    r = await _batal(klien, siap, bid, pay["id"])
    assert r.status_code == 409, r.text
    assert "Tidak ada yang dibatalkan" in r.json()["detail"]
    await _tidak_berubah(db, bid, pay)
    monkeypatch.undo()
    r = await _batal(klien, siap, bid, pay["id"])   # penyebab diperbaiki → ulangi berhasil
    assert r.status_code == 200, r.text
    b = await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
    assert b["status"] == "posted" and b["amount_paid"] == 0 and "saga_lock" not in b
    assert await _pembalik(db, pay["cash_txn_id"]) == 1


async def test_G6A_R1_2_U2_pencocokan_di_sela_pembalik_gagal(klien, db, siap, monkeypatch):
    """Probe a1 P4 — pencocok mutasi bank di sela pembalik tidak menempel; buku pembantu = buku besar sesudahnya."""
    from services import gl_service as gl
    bid, pay = await _lunas(klien, siap)
    asli = gl.post_cash_void
    hasil = {}

    async def _cocok(txn_id, **kw):
        res = await db.cash_transactions.update_one({"id": txn_id, "status": {"$ne": "void"}},
                                                    {"$inc": {"reconciled_amount": 700_000}})
        hasil["cocok"] = res.modified_count
        return await asli(txn_id, **kw)
    monkeypatch.setattr(gl, "post_cash_void", _cocok)
    r = await _batal(klien, siap, bid, pay["id"])
    assert r.status_code == 200, r.text
    assert hasil["cocok"] == 0, "pencocok mutasi menempel ke kas yang sedang dibatalkan"
    kas = await db.cash_transactions.find_one({"id": pay["cash_txn_id"]}, {"_id": 0})
    assert kas["status"] == "void" and not float(kas.get("reconciled_amount") or 0)
    assert "void_klaim" not in kas and kas.get("void_journal_entry_id")
    assert await _pembalik(db, kas["id"]) == 1
    b = await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
    assert b["status"] == "posted" and b["amount_paid"] == 0 and "saga_lock" not in b
    # Buku besar 2-1120 untuk tagihan ini: Cr 700.000 (tagihan) − Dr 700.000 (bayar) + Cr 700.000 (pembalik) = 700.000.
    saldo = 0.0
    async for je in db.journal_entries.find({"status": {"$ne": "void"}, "$or": [
            {"source_id": bid}, {"source_id": kas["id"]}]}, {"_id": 0, "lines": 1}):
        for ln in je["lines"]:
            if ln["account_code"] == "2-1120":
                saldo += float(ln.get("credit") or 0) - float(ln.get("debit") or 0)
    assert round(saldo, 2) == b["grand_total"] - b["amount_paid"] == 700_000


async def test_G6A_R1_2_U3_kas_tercocok_ditolak_tanpa_tulisan(klien, db, siap):
    bid, pay = await _lunas(klien, siap)
    await db.cash_transactions.update_one({"id": pay["cash_txn_id"]}, {"$set": {"reconciled_amount": 700_000}})
    r = await _batal(klien, siap, bid, pay["id"])
    assert r.status_code == 409 and "mutasi bank" in r.json()["detail"], r.text
    b = await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
    assert b["amount_paid"] == 700_000 and "saga_lock" not in b
    kas = await db.cash_transactions.find_one({"id": pay["cash_txn_id"]}, {"_id": 0})
    assert kas["status"] == "posted" and "void_klaim" not in kas
    await db.cash_transactions.update_one({"id": pay["cash_txn_id"]}, {"$set": {"reconciled_amount": 0}})


async def test_G6A_R1_2_U4_pembatalan_terputus_diteruskan(klien, db, siap):
    """Kas tertinggal `void` + `void_klaim` tanpa pembalik, tagihan belum dibuka (proses mati sesudah klaim kas) → batal
    ulang menerbitkan SATU pembalik lalu membuka tagihan."""
    bid, pay = await _lunas(klien, siap)
    await db.cash_transactions.update_one({"id": pay["cash_txn_id"]}, {"$set": {
        "status": "void", "void_klaim": "tok_mati", "status_sebelum_void": "posted"}})
    r = await _batal(klien, siap, bid, pay["id"])
    assert r.status_code == 200, r.text
    kas = await db.cash_transactions.find_one({"id": pay["cash_txn_id"]}, {"_id": 0})
    assert kas["status"] == "void" and "void_klaim" not in kas
    assert await _pembalik(db, kas["id"]) == 1
    assert (await db.vendor_bills.find_one({"id": bid}, {"_id": 0}))["amount_paid"] == 0


async def test_G6A_R1_2_U5_terputus_lalu_pembalik_gagal_kas_dipulihkan(klien, db, siap, monkeypatch):
    """Pembatalan terputus, lalu pembalik GAGAL lagi saat diulang (probe a1 P2 untuk pintu per tagihan) → belum ada
    pembalik sama sekali, jadi kas dipulihkan ke status sebelum klaim; tagihan tidak dibuka; 409."""
    from services import gl_service as gl
    bid, pay = await _lunas(klien, siap)
    await db.cash_transactions.update_one({"id": pay["cash_txn_id"]}, {"$set": {
        "status": "void", "void_klaim": "tok_mati", "status_sebelum_void": "posted"}})

    async def _gagal(txn_id, **kw):
        raise RuntimeError("akun pembalik nonaktif (tiruan)")
    monkeypatch.setattr(gl, "post_cash_void", _gagal)
    r = await _batal(klien, siap, bid, pay["id"])
    assert r.status_code == 409, r.text
    await _tidak_berubah(db, bid, pay)


async def test_G6A_R1_2_U6_tagihan_sedang_diproses_ditolak(klien, db, siap):
    """Tagihan berkunci saga (mis. pembayaran lain sedang berjalan) → 409 sebelum kas disentuh."""
    bid, pay = await _lunas(klien, siap)
    await db.vendor_bills.update_one({"id": bid}, {"$set": {"saga_lock": {
        "action": "ap_pay_vendor_bill", "by": "orang lain", "started_at": now_iso(), "token": "lk_lain"}}})
    r = await _batal(klien, siap, bid, pay["id"])
    assert r.status_code == 409, r.text
    kas = await db.cash_transactions.find_one({"id": pay["cash_txn_id"]}, {"_id": 0})
    assert kas["status"] == "posted" and "void_klaim" not in kas
    assert await _pembalik(db, kas["id"]) == 0
    b = await db.vendor_bills.find_one({"id": bid}, {"_id": 0})
    assert b["amount_paid"] == 700_000 and b["saga_lock"]["token"] == "lk_lain"
    await db.vendor_bills.update_one({"id": bid}, {"$unset": {"saga_lock": ""}})
