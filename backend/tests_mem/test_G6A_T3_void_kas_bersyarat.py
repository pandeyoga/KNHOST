"""G6-A T3 (butir parkir tinjauan akhir G4, sisa NB-3) — batal bayar kontrabon mengklaim kas SECARA BERSYARAT sebelum
jurnal pembalik.

Dulu kas dibaca ulang di bawah klaim saga kontrabon, lalu pembalik diterbitkan, lalu kas ditulis `void` TANPA syarat.
Pencocok mutasi bank (`bank_recon_service`, CAS `status != void`) tidak memakai kunci saga kontrabon, jadi kas yang
tercocok SELAMA pembalik diterbitkan tetap di-void → mutasi bank menunjuk kas batal, buku bank ≠ rekening koran.

Sekarang (`services/kas_void_klaim.py`): satu tulisan bersyarat `status` sama dengan yang dibaca, belum void, dan
`reconciled_amount` tidak > 0 → `status: void` + `void_klaim` (token) SEBELUM pembalik; pencocok yang datang sesudahnya
gagal. Pembalik gagal → kas dipulihkan ke status semula (tanpa penanda) dan kunci kontrabon dilepas (409). Kas `void`
yang masih membawa `void_klaim` (pembatalan terputus) diteruskan: pembalik diterbitkan (idempoten), bukan dilewati
seperti kas void lama (data X-1).
"""
import pytest

from g4fix_kontrabon_bantu import batal_bayar, kontrabon_biaya_lunas, siapkan

SIMPAN: dict = {}


@pytest.fixture(scope="module")
async def siap(klien, db, kepala_admin):
    SIMPAN.clear()
    SIMPAN.update(await siapkan(klien, db, kepala_admin, "G6A-T3"))
    return SIMPAN


async def _pembalik(db, kas_id):
    return await db.journal_entries.count_documents({"source_type": "cash_transaction_void", "source_id": kas_id,
                                                     "status": {"$ne": "void"}})


async def test_G6A_T3_U1_pencocokan_di_sela_pembalik_gagal(klien, db, siap, monkeypatch):
    from services import gl_service as gl
    cb, ids, pay = await kontrabon_biaya_lunas(klien, db, siap)
    asli = gl.post_cash_void
    hasil = {}

    async def _cocok_saat_membalik(txn_id, **kw):
        # Pencocok mutasi bank: klaim kapasitas bersyarat `status != void` (bank_recon_service, PK-21).
        res = await db.cash_transactions.update_one({"id": txn_id, "status": {"$ne": "void"}},
                                                    {"$inc": {"reconciled_amount": 1_400_000}})
        hasil["cocok"] = res.modified_count
        return await asli(txn_id, **kw)
    monkeypatch.setattr(gl, "post_cash_void", _cocok_saat_membalik)
    r = await batal_bayar(klien, siap["h"], cb["id"], pay["id"])
    assert r.status_code == 200, r.text
    assert hasil["cocok"] == 0, "pencocok mutasi berhasil menempel ke kas yang sedang dibatalkan"
    kas = await db.cash_transactions.find_one({"id": pay["cash_txn_id"]}, {"_id": 0})
    assert kas["status"] == "void" and not float(kas.get("reconciled_amount") or 0)
    assert "void_klaim" not in kas and "status_sebelum_void" not in kas
    assert await _pembalik(db, kas["id"]) == 1


async def test_G6A_T3_U2_pembalik_gagal_kas_dipulihkan(klien, db, siap, monkeypatch):
    from services import gl_service as gl
    cb, ids, pay = await kontrabon_biaya_lunas(klien, db, siap)

    async def _gagal(txn_id, **kw):
        raise RuntimeError("akun pembalik nonaktif (tiruan)")
    monkeypatch.setattr(gl, "post_cash_void", _gagal)
    r = await batal_bayar(klien, siap["h"], cb["id"], pay["id"])
    assert r.status_code == 409, r.text
    kas = await db.cash_transactions.find_one({"id": pay["cash_txn_id"]}, {"_id": 0})
    assert kas["status"] == "posted" and "void_klaim" not in kas and "status_sebelum_void" not in kas
    assert await _pembalik(db, kas["id"]) == 0
    c = await db.contra_bons.find_one({"id": cb["id"]}, {"_id": 0})
    assert c["status"] == "paid" and "saga_lock" not in c and not c["payments"][0].get("voided")
    for i in ids:
        assert (await db.vendor_bills.find_one({"id": i}, {"_id": 0}))["amount_paid"] == 700_000


async def test_G6A_T3_U3_pembatalan_terputus_diteruskan_dengan_pembalik(klien, db, siap):
    """Kas tertinggal `void` + `void_klaim` tanpa pembalik (proses mati sesudah klaim kas) → batal bayar ulang menerbitkan
    SATU pembalik dan merapikan kontrabon & tagihan."""
    cb, ids, pay = await kontrabon_biaya_lunas(klien, db, siap)
    await db.cash_transactions.update_one({"id": pay["cash_txn_id"]}, {"$set": {
        "status": "void", "void_klaim": "tok_mati", "status_sebelum_void": "posted"}})
    r = await batal_bayar(klien, siap["h"], cb["id"], pay["id"])
    assert r.status_code == 200, r.text
    kas = await db.cash_transactions.find_one({"id": pay["cash_txn_id"]}, {"_id": 0})
    assert kas["status"] == "void" and "void_klaim" not in kas
    assert await _pembalik(db, kas["id"]) == 1
    for i in ids:
        assert (await db.vendor_bills.find_one({"id": i}, {"_id": 0}))["amount_paid"] == 0
